# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Universal, zero-hardcoded-URL Mod Subscription Resolver & Resumable Downloader.

Compliance & Security Design ("Empty Browser" Principle):
  - Ships with ZERO built-in or hardcoded third-party game/mod URLs or IDs.
  - Supports user-supplied subscription URLs across three standard generic formats:
      1. Standard JSON Feed (`feed.json` with `packs` or `mods` list, plus optional `mirrors`)
      2. GameBanana public URLs (Game Hub `/games/<id>`, Mod Category `/mods/cats/<id>`,
         or single Mod `/mods/<id>`) via public `apiv11` JSON endpoints (concurrent + TTL cached)
      3. Direct archive URLs (`https://.../*.zip`, `*.yyhpack`, `*.yyhchar`, `*.yyhstage`)
  - Resilient Transfer Engine:
      - HTTP `Range` resumable download (with `If-Range` ETag/Last-Modified safety & `416` handling)
      - Automatic exponential-backoff retries with forward-progress preservation
      - Multi-mirror automatic failover (`download_url` + `mirrors` fallback chain)
      - Optional cross-attempt `.part` cache so manual retries continue where downloads stopped
      - Optional user-configured HTTP/HTTPS proxy (defaults to system proxy when empty)
  - Strict Security Defense:
      - HTTPS-only enforcement (including across HTTP redirects; localhost allowed for local dev/tests)
      - 512 MB size cap, disk-verified MD5/SHA-256 checksums, Zip-Slip path traversal protection,
        executable/script rejection, and commercial ROM header rejection.
"""
from __future__ import annotations

import collections
import concurrent.futures
import ctypes
import gzip
import hashlib
import html
import http.client
import io
import json
import os
import re
import shutil
import socket
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

USER_AGENT = "YYH-AI-ModHub/2.0 (+https://github.com/hellojiaru/yyh-ai)"
DEFAULT_TIMEOUT = 18
DOWNLOAD_TIMEOUT = 30
MAX_FEED_BYTES = 4 * 1024 * 1024       # 4 MB max for JSON feeds
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024  # 512 MB max per mod download
GB_CACHE_TTL_SEC = 300.0               # 5-minute TTL cache for GameBanana profiles
GB_CACHE_MAX_ENTRIES = 160
GB_MAX_WORKERS = 6
PART_STALE_AGE_SEC = 24 * 3600         # Auto-prune abandoned .part files older than 24h

# Strict security denylist / allowlist for extracted mod contents
FORBIDDEN_EXTS = {
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse",
    ".wsf", ".wsh", ".msi", ".msp", ".com", ".scr", ".pif", ".cpl", ".hta",
    ".py", ".pyw", ".pyc", ".sh", ".bash", ".zsh", ".so", ".dylib", ".jar",
    ".lnk", ".reg", ".inf", ".sys", ".drv", ".ocx", ".apk",
}
ROM_FORBIDDEN_EXTS = {".gen", ".smd", ".rom", ".iso", ".cue", ".chd", ".sfc", ".smc", ".nes", ".gba", ".nds"}
ALLOWED_HD_PACK_EXTS = {".json", ".png", ".jpg", ".jpeg", ".webp", ".txt", ".bin"}
ALLOWED_CHAR_MOD_EXTS = {".json", ".png", ".wav", ".bin", ".txt", ".yyhchar"}
ALLOWED_STAGE_MOD_EXTS = {".json", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".txt", ".yyhstage"}

_GB_MOD_RE = re.compile(r"^https?://(?:www\.)?gamebanana\.com/mods/(\d+)(?:/|\?|#|$)", re.IGNORECASE)
_GB_CAT_RE = re.compile(r"^https?://(?:www\.)?gamebanana\.com/mods/cats/(\d+)(?:/|\?|#|$)", re.IGNORECASE)
_GB_GAME_RE = re.compile(
    r"^https?://(?:www\.)?gamebanana\.com/(?:games|mods/games)/(\d+)(?:/|\?|#|$)", re.IGNORECASE
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(?:(\d+)-(\d+)|\*)/(\d+|\*)$", re.IGNORECASE)

_GB_CACHE_LOCK = threading.Lock()
_GB_JSON_CACHE: dict[str, tuple[float, Any]] = {}


class DownloadCancelledError(RuntimeError):
    """Raised when a user cancels an active subscription download."""


class ArchiveSecurityError(ValueError):
    """Raised when an archive violates security or ROM compliance rules (never bypassed by failover)."""


def clear_feed_cache() -> None:
    """Clear the in-memory GameBanana API TTL cache."""
    with _GB_CACHE_LOCK:
        _GB_JSON_CACHE.clear()


def _strip_html(text: str, max_len: int = 220) -> str:
    clean = html.unescape(_HTML_TAG_RE.sub(" ", str(text or "")))
    clean = re.sub(r"\s+", " ", clean).strip()
    if len(clean) > max_len:
        return clean[: max_len - 1].rstrip() + "…"
    return clean


def validate_subscription_url(url: str) -> str:
    """Validate and normalize a user-supplied subscription/mod URL."""
    u = str(url or "").strip()
    if not u:
        raise ValueError("订阅链接不能为空 / Subscription URL cannot be empty.")
    if any(ch.isspace() for ch in u):
        raise ValueError("无效的链接（包含空白字符） / Invalid URL containing whitespace.")
    parsed = urllib.parse.urlparse(u)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https":
        if not host:
            raise ValueError("无效的 HTTPS 链接 / Invalid HTTPS URL.")
        return u
    if scheme == "http" and host in ("127.0.0.1", "localhost"):
        return u
    raise ValueError("安全限制：仅支持 https:// 开头的订阅或资源链接 / Security: only https:// URLs are allowed.")


def normalize_proxy_url(proxy_url: str | None) -> str:
    """Validate and normalize an optional HTTP/HTTPS proxy address (empty string = system default)."""
    raw = str(proxy_url or "").strip()
    if not raw:
        return ""
    if any(ch.isspace() for ch in raw):
        raise ValueError("代理地址不能包含空格 / Proxy URL cannot contain whitespace.")
    if "://" not in raw:
        raw = f"http://{raw}"
    parsed = urllib.parse.urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme.startswith("socks"):
        raise ValueError(
            "内置下载器暂不支持 SOCKS 协议，请填写代理软件的 HTTP 端口（例如 http://127.0.0.1:7890）"
            " / Please use the HTTP proxy port (e.g. http://127.0.0.1:7890)."
        )
    if scheme not in ("http", "https"):
        raise ValueError("代理地址仅支持 http:// 或 https:// 协议 / Proxy URL must use http:// or https://.")
    if not parsed.hostname:
        raise ValueError("无效的代理主机名 / Invalid proxy hostname.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("无效的代理端口号 / Invalid proxy port.") from exc
    if port is not None and not (1 <= port <= 65535):
        raise ValueError("代理端口必须在 1–65535 之间 / Proxy port must be 1–65535.")
    return raw


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Ensure every HTTP redirect stays strictly within allowed subscription URL schemes."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        resolved = urllib.parse.urljoin(req.full_url, str(newurl or "").strip())
        validate_subscription_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def _is_ssl_cert_error(exc: Exception) -> bool:
    if isinstance(exc, ssl.SSLCertVerificationError):
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, ssl.SSLCertVerificationError):
        return True
    return False


def _sync_windows_root_ca_for_url(url: str, *, proxy_url: str = "", timeout_ms: int = 8000) -> bool:
    """On fresh Windows PCs, Python's OpenSSL reads a minimal pre-populated ROOT store (~19 CAs)
    and never triggers Windows Auto-Root Update (AuthRoot CTL) for newer legitimate CAs (e.g.
    Sectigo/SSL2BUY on files.gamebanana.com).

    Running a strict WinHTTP HEAD handshake asks Windows Schannel itself to validate the chain
    against Microsoft's official Trusted Root Program CTL; if valid, Windows populates the missing
    official Root CA into the local ROOT store so a subsequent strict OpenSSL retry succeeds.
    Untrusted / self-signed / MITM certificates are rejected by WinHTTP and never trusted.
    """
    if sys.platform != "win32":
        return False
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    host = parsed.hostname
    port = int(parsed.port or 443)
    path_q = parsed.path or "/"
    if parsed.query:
        path_q = f"{path_q}?{parsed.query}"

    norm_proxy = ""
    if proxy_url:
        try:
            p = urllib.parse.urlparse(normalize_proxy_url(proxy_url))
            if p.hostname:
                norm_proxy = f"{p.hostname}:{p.port}" if p.port else p.hostname
        except ValueError:
            norm_proxy = ""

    try:
        winhttp = ctypes.windll.winhttp
        w_open = winhttp.WinHttpOpen
        w_open.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
        w_open.restype = ctypes.c_void_p

        w_timeouts = winhttp.WinHttpSetTimeouts
        w_timeouts.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        w_timeouts.restype = ctypes.c_int

        w_connect = winhttp.WinHttpConnect
        w_connect.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint16, ctypes.c_uint32]
        w_connect.restype = ctypes.c_void_p

        w_open_req = winhttp.WinHttpOpenRequest
        w_open_req.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
            ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32,
        ]
        w_open_req.restype = ctypes.c_void_p

        w_send = winhttp.WinHttpSendRequest
        w_send.argtypes = [
            ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t,
        ]
        w_send.restype = ctypes.c_int

        w_recv = winhttp.WinHttpReceiveResponse
        w_recv.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        w_recv.restype = ctypes.c_int

        w_close = winhttp.WinHttpCloseHandle
        w_close.argtypes = [ctypes.c_void_p]
        w_close.restype = ctypes.c_int

        h_sess = None
        h_conn = None
        h_req = None
        try:
            if norm_proxy:
                h_sess = w_open(USER_AGENT, 3, norm_proxy, None, 0)  # WINHTTP_ACCESS_TYPE_NAMED_PROXY
            else:
                h_sess = w_open(USER_AGENT, 4, None, None, 0)  # WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY
                if not h_sess:
                    h_sess = w_open(USER_AGENT, 0, None, None, 0)  # WINHTTP_ACCESS_TYPE_DEFAULT_PROXY
            if not h_sess:
                return False
            w_timeouts(h_sess, timeout_ms, timeout_ms, timeout_ms, timeout_ms)
            h_conn = w_connect(h_sess, host, port, 0)
            if not h_conn:
                return False
            h_req = w_open_req(h_conn, "HEAD", path_q, None, None, None, 0x00800000)  # WINHTTP_FLAG_SECURE
            if not h_req:
                return False
            if not w_send(h_req, None, 0, None, 0, 0, 0):
                return False
            return bool(w_recv(h_req, None))
        finally:
            if h_req:
                w_close(h_req)
            if h_conn:
                w_close(h_conn)
            if h_sess:
                w_close(h_sess)
    except Exception:
        return False


def _build_opener(proxy_url: str = "") -> urllib.request.OpenerDirector:
    norm_proxy = normalize_proxy_url(proxy_url)
    ctx = ssl.create_default_context()
    handlers: list[Any] = [urllib.request.HTTPSHandler(context=ctx), _SafeRedirectHandler()]
    if norm_proxy:
        handlers.insert(0, urllib.request.ProxyHandler({"http": norm_proxy, "https": norm_proxy}))
    return urllib.request.build_opener(*handlers)


def _is_retryable_http_code(code: int) -> bool:
    return int(code) in (408, 425, 429, 500, 502, 503, 504)


def _format_network_error(exc: Exception, url: str = "") -> str:
    host = ""
    if url:
        try:
            host = (urllib.parse.urlparse(url).hostname or "").strip()
        except Exception:
            host = ""
    prefix = f"[{host}] " if host else ""
    if isinstance(exc, urllib.error.HTTPError):
        return f"{prefix}HTTP {exc.code} {exc.reason or ''}".strip()
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return f"{prefix}连接或读取超时"
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower():
            return f"{prefix}连接或读取超时"
        return f"{prefix}网络错误：{reason}"
    if isinstance(exc, http.client.IncompleteRead):
        return f"{prefix}传输中断（已接收部分数据）"
    return f"{prefix}{exc}"


def _sleep_cancellable(seconds: float, cancel_check: Callable[[], bool] | None = None) -> None:
    deadline = time.monotonic() + max(0.0, float(seconds))
    while True:
        if cancel_check and cancel_check():
            raise DownloadCancelledError("下载已取消 / Download cancelled.")
        rem = deadline - time.monotonic()
        if rem <= 0:
            return
        time.sleep(min(0.1, rem))


def _dedupe_valid_urls(urls: list[str] | tuple[str, ...]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in urls:
        u = str(raw or "").strip()
        if not u:
            continue
        try:
            clean = validate_subscription_url(u)
        except ValueError:
            continue
        if clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def _extract_mirror_urls(entry: dict[str, Any]) -> list[str]:
    raw_list: list[Any] = []
    for key in ("mirrors", "mirror_urls", "fallback_urls"):
        val = entry.get(key)
        if isinstance(val, list):
            raw_list.extend(val)
        elif isinstance(val, str) and val.strip():
            raw_list.append(val.strip())
    urls: list[str] = []
    for item in raw_list:
        if isinstance(item, str):
            urls.append(item)
        elif isinstance(item, dict):
            u = item.get("url") or item.get("download_url") or ""
            if u:
                urls.append(str(u))
    return _dedupe_valid_urls(urls)


def _read_json_response_bytes(resp: Any, max_bytes: int) -> bytes:
    encoding = str(resp.headers.get("Content-Encoding") or "").lower()
    raw = resp.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("订阅数据超过 4 MB 上限 / Feed payload exceeds 4 MB limit.")
    if "gzip" in encoding:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            data = gz.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("订阅数据解压后超过 4 MB 上限 / Decompressed feed payload exceeds 4 MB limit.")
        return data
    return raw


def _http_get_json(
    url: str,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    proxy_url: str = "",
    max_retries: int = 2,
) -> Any:
    clean_url = validate_subscription_url(url)
    opener = _build_opener(proxy_url)
    win_root_synced = False
    last_exc: Exception | None = None
    attempts = max(1, int(max_retries) + 1)
    for attempt in range(attempts):
        req = urllib.request.Request(
            clean_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain;q=0.9, */*;q=0.8",
                "Accept-Encoding": "gzip",
            },
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = _read_json_response_bytes(resp, MAX_FEED_BYTES)
                return json.loads(raw.decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as he:
            last_exc = he
            if not _is_retryable_http_code(he.code) or attempt + 1 >= attempts:
                raise
        except (ValueError, json.JSONDecodeError):
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout, http.client.HTTPException, OSError) as exc:
            last_exc = exc
            if not win_root_synced and _is_ssl_cert_error(exc):
                win_root_synced = True
                if _sync_windows_root_ca_for_url(clean_url, proxy_url=proxy_url):
                    opener = _build_opener(proxy_url)
                    continue
            if attempt + 1 >= attempts:
                raise
        time.sleep(0.55 * (2**attempt))
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("JSON 请求失败 / Failed to fetch JSON.")


def _http_get_json_cached(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT,
    proxy_url: str = "",
    force_refresh: bool = False,
) -> Any:
    cache_key = f"{normalize_proxy_url(proxy_url)}|{url}"
    now = time.monotonic()
    if not force_refresh:
        with _GB_CACHE_LOCK:
            hit = _GB_JSON_CACHE.get(cache_key)
            if hit is not None and (now - hit[0]) < GB_CACHE_TTL_SEC:
                return hit[1]
    data = _http_get_json(url, timeout=timeout, proxy_url=proxy_url)
    with _GB_CACHE_LOCK:
        if len(_GB_JSON_CACHE) >= GB_CACHE_MAX_ENTRIES:
            oldest_key = min(_GB_JSON_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _GB_JSON_CACHE.pop(oldest_key, None)
        _GB_JSON_CACHE[cache_key] = (time.monotonic(), data)
    return data


def _infer_kind_from_text(text: str, filename: str = "") -> str:
    low = f"{text} {filename}".lower()
    if filename.lower().endswith(".yyhstage") or "yyhstage" in low:
        return "stage_mod"
    if filename.lower().endswith(".yyhchar") or "yyhchar" in low:
        return "char_mod"
    if any(k in low for k in ("stage mod", "custom stage", "arena mod", "地图mod", "地图模组", "自定义地图", "新地图")):
        return "stage_mod"
    if any(k in low for k in ("character", "fighter", "char mod", "角色", "人物", "新角色")):
        if not any(k in low for k in ("stage", "texture", "portrait", "l3", "l4", "高清", "舞台", "材质")):
            return "char_mod"
    if any(k in low for k in ("texture", "stage", "portrait", "hd-2d", "hd ", "l3", "l4", "高清", "舞台", "材质", "头像")):
        return "hd_pack"
    return "auto"


def _pick_gb_primary_file(files: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(files, list):
        return None
    valid: list[dict[str, Any]] = []
    for f in files:
        if not isinstance(f, dict):
            continue
        dl = str(f.get("_sDownloadUrl") or "").strip()
        fname = str(f.get("_sFile") or "").strip()
        if not dl:
            continue
        if str(f.get("_sAnalysisResult") or "").lower() in ("infected", "fail"):
            continue
        ext = Path(fname).suffix.lower()
        if ext in FORBIDDEN_EXTS or ext in ROM_FORBIDDEN_EXTS:
            continue
        valid.append(f)
    if not valid:
        return None
    for f in valid:
        fname = str(f.get("_sFile") or "").lower()
        if fname.endswith((".yyhchar", ".yyhstage", ".yyhpack", ".zip")):
            return f
    return valid[0]


def _gb_mod_profile_to_item(prof: dict[str, Any], source_url: str) -> dict[str, Any] | None:
    if not isinstance(prof, dict):
        return None
    if prof.get("_bIsTrashed") or prof.get("_bIsWithheld"):
        return None
    files = prof.get("_aFiles") or []
    primary = _pick_gb_primary_file(files)
    if primary is None:
        return None
    mod_id = str(prof.get("_idRow") or "").strip()
    name = str(prof.get("_sName") or f"Mod #{mod_id}").strip()
    version = str(prof.get("_sVersion") or "1.0").strip()
    submitter = prof.get("_aSubmitter") if isinstance(prof.get("_aSubmitter"), dict) else {}
    author = str(submitter.get("_sName") or "Community").strip()
    cat = prof.get("_aCategory") if isinstance(prof.get("_aCategory"), dict) else {}
    cat_name = str(cat.get("_sName") or "").strip()
    game = prof.get("_aGame") if isinstance(prof.get("_aGame"), dict) else {}
    game_name = str(game.get("_sName") or "").strip()
    fname = str(primary.get("_sFile") or "").strip()
    size_bytes = int(primary.get("_nFilesize") or 0)
    dl_url = str(primary.get("_sDownloadUrl") or "").strip()
    md5_hex = str(primary.get("_sMd5Checksum") or "").strip().lower()
    profile_url = str(prof.get("_sProfileUrl") or f"https://gamebanana.com/mods/{mod_id}").strip()
    summary = _strip_html(prof.get("_sText") or primary.get("_sDescription") or "")
    kind = _infer_kind_from_text(f"{name} {cat_name}", fname)

    thumb_url = ""
    pmedia = prof.get("_aPreviewMedia") if isinstance(prof.get("_aPreviewMedia"), dict) else {}
    pimgs = pmedia.get("_aImages") if isinstance(pmedia.get("_aImages"), list) else []
    if pimgs and isinstance(pimgs[0], dict):
        base_u = str(pimgs[0].get("_sBaseUrl") or "").rstrip("/")
        f_img = str(pimgs[0].get("_sFile220") or pimgs[0].get("_sFile530") or pimgs[0].get("_sFile") or "").lstrip("/")
        if base_u and f_img:
            thumb_url = f"{base_u}/{f_img}"

    all_files = []
    for f in files:
        if not isinstance(f, dict) or not f.get("_sDownloadUrl"):
            continue
        ext = Path(str(f.get("_sFile") or "")).suffix.lower()
        if ext in FORBIDDEN_EXTS or ext in ROM_FORBIDDEN_EXTS:
            continue
        all_files.append({
            "filename": str(f.get("_sFile") or ""),
            "download_url": str(f.get("_sDownloadUrl") or ""),
            "mirrors": [],
            "size_bytes": int(f.get("_nFilesize") or 0),
            "md5": str(f.get("_sMd5Checksum") or "").strip().lower(),
            "sha256": "",
            "description": _strip_html(f.get("_sDescription") or "", 100),
        })

    return {
        "uid": f"gb_mod_{mod_id}",
        "pack_id_hint": "",
        "name": name,
        "version": version,
        "author": author,
        "category": cat_name or game_name or "GameBanana",
        "kind": kind,
        "summary": summary,
        "thumb": thumb_url,
        "filename": fname,
        "size_bytes": size_bytes,
        "download_url": dl_url,
        "mirrors": [],
        "md5": md5_hex,
        "sha256": "",
        "page_url": profile_url,
        "source_url": source_url,
        "host": "gamebanana.com",
        "files": all_files,
    }


def _fetch_gb_records_as_items(
    records: list[dict[str, Any]],
    source_url: str,
    *,
    max_items: int = 24,
    timeout: int = DEFAULT_TIMEOUT,
    proxy_url: str = "",
    force_refresh: bool = False,
) -> list[dict[str, Any]]:
    mod_ids: list[str] = []
    seen_ids: set[str] = set()
    for rec in records:
        if len(mod_ids) >= max_items:
            break
        if not isinstance(rec, dict):
            continue
        if rec.get("_sModelName") not in ("Mod", None, ""):
            continue
        if rec.get("_bHasFiles") is False:
            continue
        mid = str(rec.get("_idRow") or "").strip()
        if not mid or mid in seen_ids:
            continue
        seen_ids.add(mid)
        mod_ids.append(mid)

    if not mod_ids:
        return []

    def _load_one(mid: str) -> tuple[str, dict[str, Any] | None, Exception | None]:
        url = f"https://gamebanana.com/apiv11/Mod/{mid}/ProfilePage"
        try:
            prof = _http_get_json_cached(url, timeout=timeout, proxy_url=proxy_url, force_refresh=force_refresh)
            return mid, _gb_mod_profile_to_item(prof, source_url), None
        except Exception as exc:
            return mid, None, exc

    items_by_id: dict[str, dict[str, Any]] = {}
    errors: list[Exception] = []
    workers = max(1, min(GB_MAX_WORKERS, len(mod_ids)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for mid, item, exc in pool.map(_load_one, mod_ids):
            if item is not None:
                items_by_id[mid] = item
            elif exc is not None:
                errors.append(exc)

    ordered = [items_by_id[mid] for mid in mod_ids if mid in items_by_id]
    if not ordered and errors:
        raise RuntimeError(
            f"GameBanana 详情拉取超时或失败（{len(errors)}/{len(mod_ids)}）：{_format_network_error(errors[0], source_url)}。"
            "建议配置本地代理，或改用国内 feed.json 镜像源。"
        )
    return ordered


def fetch_subscription_feed(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT,
    proxy_url: str = "",
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Resolve a user-supplied subscription URL into a normalized list of downloadable mod items.

    Returns:
        {
            "url": normalized_url,
            "source_name": display title of the feed/source,
            "source_type": "gb_game" | "gb_category" | "gb_mod" | "json_feed" | "direct_archive",
            "host": hostname,
            "items": [ {uid, name, version, author, category, kind, summary, thumb, filename,
                        size_bytes, download_url, mirrors, md5, sha256, page_url, source_url, host, ...} ],
        }
    """
    norm_url = validate_subscription_url(url)
    norm_proxy = normalize_proxy_url(proxy_url)
    parsed = urllib.parse.urlparse(norm_url)
    host = (parsed.hostname or "").lower()

    # 1. GameBanana Single Mod URL
    m_mod = _GB_MOD_RE.match(norm_url)
    if m_mod:
        mod_id = m_mod.group(1)
        prof = _http_get_json_cached(
            f"https://gamebanana.com/apiv11/Mod/{mod_id}/ProfilePage",
            timeout=timeout,
            proxy_url=norm_proxy,
            force_refresh=force_refresh,
        )
        item = _gb_mod_profile_to_item(prof, norm_url)
        items = [item] if item is not None else []
        game_name = ""
        if isinstance(prof, dict) and isinstance(prof.get("_aGame"), dict):
            game_name = str(prof["_aGame"].get("_sName") or "")
        src_name = item["name"] if item else f"GameBanana Mod #{mod_id}"
        if game_name and item:
            src_name = f"GB · {item['name'][:36]}"
        return {
            "url": norm_url,
            "source_name": src_name,
            "source_type": "gb_mod",
            "host": host,
            "items": items,
        }

    # 2. GameBanana Category URL
    m_cat = _GB_CAT_RE.match(norm_url)
    if m_cat:
        cat_id = m_cat.group(1)
        api_url = (
            f"https://gamebanana.com/apiv11/Mod/Index?_nPerpage=25"
            f"&_aFilters%5BGeneric_Category%5D={cat_id}"
        )
        data = _http_get_json(api_url, timeout=timeout, proxy_url=norm_proxy)
        records = data.get("_aRecords") if isinstance(data, dict) else []
        items = _fetch_gb_records_as_items(
            records or [],
            norm_url,
            timeout=timeout,
            proxy_url=norm_proxy,
            force_refresh=force_refresh,
        )
        cat_label = items[0]["category"] if items else f"Category #{cat_id}"
        return {
            "url": norm_url,
            "source_name": f"GB · {cat_label}",
            "source_type": "gb_category",
            "host": host,
            "items": items,
        }

    # 3. GameBanana Game Hub URL
    m_game = _GB_GAME_RE.match(norm_url)
    if m_game:
        game_id = m_game.group(1)
        subfeed_url = f"https://gamebanana.com/apiv11/Game/{game_id}/Subfeed?_nPage=1"
        gmeta_url = f"https://gamebanana.com/apiv11/Game/{game_id}/ProfilePage"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_sub = pool.submit(_http_get_json, subfeed_url, timeout, proxy_url=norm_proxy)
            f_meta = pool.submit(
                _http_get_json_cached,
                gmeta_url,
                timeout=timeout,
                proxy_url=norm_proxy,
                force_refresh=force_refresh,
            )
            data = f_sub.result()
            try:
                gmeta = f_meta.result()
            except Exception:
                gmeta = None
        records = data.get("_aRecords") if isinstance(data, dict) else []
        items = _fetch_gb_records_as_items(
            records or [],
            norm_url,
            timeout=timeout,
            proxy_url=norm_proxy,
            force_refresh=force_refresh,
        )
        src_name = f"GB Game #{game_id}"
        if isinstance(gmeta, dict) and gmeta.get("_sName"):
            src_name = f"GB · {gmeta['_sName']}"
        return {
            "url": norm_url,
            "source_name": src_name,
            "source_type": "gb_game",
            "host": host,
            "items": items,
        }

    # 4. Direct Archive URL (.zip / .yyhpack / .yyhchar / .yyhstage)
    path_low = (parsed.path or "").lower()
    if path_low.endswith((".zip", ".yyhpack", ".yyhchar", ".yyhstage")):
        fname = Path(urllib.parse.unquote(parsed.path)).name or "remote_mod.zip"
        if fname.lower().endswith(".yyhstage"):
            kind = "stage_mod"
        elif fname.lower().endswith(".yyhchar"):
            kind = "char_mod"
        else:
            kind = _infer_kind_from_text(fname, fname)
        item = {
            "uid": f"direct_{hashlib.sha1(norm_url.encode('utf-8')).hexdigest()[:12]}",
            "pack_id_hint": Path(fname).stem,
            "name": Path(fname).stem,
            "version": "1.0",
            "author": host or "Direct Link",
            "category": "Direct Archive",
            "kind": kind,
            "summary": norm_url,
            "thumb": "",
            "filename": fname,
            "size_bytes": 0,
            "download_url": norm_url,
            "mirrors": [],
            "md5": "",
            "sha256": "",
            "page_url": norm_url,
            "source_url": norm_url,
            "host": host,
            "files": [],
        }
        return {
            "url": norm_url,
            "source_name": f"{host} · {fname}",
            "source_type": "direct_archive",
            "host": host,
            "items": [item],
        }

    # 5. Generic Standard JSON Feed (`feed.json`)
    data = _http_get_json(norm_url, timeout=timeout, proxy_url=norm_proxy)
    if not isinstance(data, dict):
        raise ValueError("订阅源 JSON 格式无效（顶层必须为对象）/ Invalid JSON feed root.")
    raw_list = data.get("packs") if isinstance(data.get("packs"), list) else data.get("mods")
    if not isinstance(raw_list, list):
        raise ValueError("订阅源 JSON 缺少 'packs' 或 'mods' 列表 / JSON feed missing 'packs' or 'mods' list.")

    src_name = str(data.get("source_name") or data.get("name") or host or "Community Feed").strip()
    items = []
    for idx, entry in enumerate(raw_list):
        if not isinstance(entry, dict):
            continue
        primary_raw = str(entry.get("download_url") or entry.get("url") or "").strip()
        extra_mirrors = _extract_mirror_urls(entry)
        candidates = _dedupe_valid_urls(([primary_raw] if primary_raw else []) + extra_mirrors)
        if not candidates:
            continue
        dl_url = candidates[0]
        mirrors = candidates[1:]

        raw_type = str(entry.get("type") or entry.get("kind") or "auto").strip().lower()
        if raw_type in ("stage_mod", "map", "map_mod", "arena", "yyhstage"):
            kind = "stage_mod"
        elif raw_type in ("texture", "texture_pack", "hd", "hd_pack", "stage", "l3", "l4"):
            kind = "hd_pack"
        elif raw_type in ("char", "char_mod", "character", "fighter", "yyhchar"):
            kind = "char_mod"
        else:
            kind = _infer_kind_from_text(str(entry.get("name") or ""), dl_url)

        thumb_url = ""
        raw_thumb = str(entry.get("thumb") or entry.get("thumbnail") or entry.get("icon") or "").strip()
        if raw_thumb:
            try:
                thumb_url = validate_subscription_url(raw_thumb)
            except ValueError:
                thumb_url = ""

        page_url = norm_url
        raw_page = str(entry.get("page_url") or entry.get("homepage") or "").strip()
        if raw_page:
            try:
                page_url = validate_subscription_url(raw_page)
            except ValueError:
                page_url = norm_url

        eid = str(entry.get("id") or f"feed_{idx}_{hashlib.sha1(dl_url.encode('utf-8')).hexdigest()[:8]}")
        fname = str(entry.get("filename") or Path(urllib.parse.unquote(urllib.parse.urlparse(dl_url).path)).name or f"{eid}.zip")

        entry_files: list[dict[str, Any]] = []
        if isinstance(entry.get("files"), list):
            for f in entry["files"]:
                if not isinstance(f, dict):
                    continue
                f_primary = str(f.get("download_url") or f.get("url") or "").strip()
                f_cands = _dedupe_valid_urls(([f_primary] if f_primary else []) + _extract_mirror_urls(f))
                if not f_cands:
                    continue
                entry_files.append({
                    "filename": str(f.get("filename") or f.get("name") or Path(urllib.parse.urlparse(f_cands[0]).path).name),
                    "download_url": f_cands[0],
                    "mirrors": f_cands[1:],
                    "size_bytes": int(f.get("size_bytes") or 0),
                    "md5": str(f.get("md5") or "").strip().lower(),
                    "sha256": str(f.get("sha256") or "").strip().lower(),
                    "description": _strip_html(f.get("description") or "", 100),
                })

        items.append({
            "uid": f"feed_{eid}",
            "pack_id_hint": str(entry.get("id") or ""),
            "name": str(entry.get("name") or eid),
            "version": str(entry.get("version") or "1.0"),
            "author": str(entry.get("author") or src_name),
            "category": str(
                entry.get("category")
                or ("HD Pack" if kind == "hd_pack" else ("Char Mod" if kind == "char_mod" else ("Stage Mod" if kind == "stage_mod" else "Mod")))
            ),
            "kind": kind,
            "summary": _strip_html(entry.get("summary") or entry.get("description") or ""),
            "thumb": thumb_url,
            "filename": fname,
            "size_bytes": int(entry.get("size_bytes") or 0),
            "download_url": dl_url,
            "mirrors": mirrors,
            "md5": str(entry.get("md5") or "").strip().lower(),
            "sha256": str(entry.get("sha256") or "").strip().lower(),
            "page_url": page_url,
            "source_url": norm_url,
            "host": urllib.parse.urlparse(dl_url).hostname or host,
            "files": entry_files,
        })
    return {
        "url": norm_url,
        "source_name": src_name,
        "source_type": "json_feed",
        "host": host,
        "items": items,
    }


def _check_archive_security_and_classify(zip_path: Path) -> tuple[str, bytes | None]:
    """Inspect a ZIP / .yyhchar / .yyhstage archive BEFORE installing.

    Security checks:
      - Rejects Zip-Slip path traversal or absolute paths.
      - Rejects ALL executable / script files (`.exe`, `.dll`, `.bat`, `.py`, etc.).
      - Rejects ALL commercial ROM image files (`.gen`, `.smd`, `.rom`, `.md` != README.md,
        or `.bin` containing Sega Mega Drive header `SEGA MEGA DRIVE` / `SEGA GENESIS`).
    Auto-classification:
      - Returns `("stage_mod", raw_yyhstage_bytes)` if archive has `stage.json` or wraps `.yyhstage`.
      - Returns `("char_mod", raw_yyhchar_bytes)` if archive is a `.yyhchar` (has `character.json`)
        or wraps a single `.yyhchar` file inside a `.zip`.
      - Returns `("hd_pack", None)` if archive contains valid HD Pack layout
        (`stages/`, `portraits/`, or `fighters/*_l4_meta.bin`).
    """
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = [m for m in zf.infolist() if m.filename and not m.filename.startswith("__MACOSX/")]
        if not members:
            raise ValueError("压缩包为空 / Archive is empty.")

        has_char_json = False
        has_stage_json = False
        embedded_yyhchars: list[zipfile.ZipInfo] = []
        embedded_yyhstages: list[zipfile.ZipInfo] = []
        has_hd_assets = False

        for m in members:
            raw_name = m.filename.replace("\\", "/")
            if raw_name.startswith("/") or (len(raw_name) >= 2 and raw_name[1] == ":"):
                raise ArchiveSecurityError(f"安全拦截：非法绝对路径 ({m.filename})")
            parts = [seg for seg in raw_name.split("/") if seg and seg != "."]
            if any(seg == ".." for seg in parts):
                raise ArchiveSecurityError(f"安全拦截：路径穿越风险 ({m.filename})")
            if m.is_dir() or not parts:
                continue

            fname_low = parts[-1].lower()
            ext = Path(fname_low).suffix.lower()
            if ext in FORBIDDEN_EXTS:
                raise ArchiveSecurityError(f"安全拦截：禁止包含可执行程序或脚本文件 ({m.filename})")
            if ext in ROM_FORBIDDEN_EXTS or (ext == ".md" and fname_low != "readme.md"):
                raise ArchiveSecurityError(f"合规拦截：扩展包中严禁包含 ROM 镜像文件 ({m.filename})")

            if ext == ".bin" and m.file_size >= 512:
                # Inspect header bytes to reject disguised Mega Drive ROMs while allowing L4/voice banks
                with zf.open(m, "r") as bf:
                    hdr = bf.read(512)
                if b"SEGA MEGA DRIVE" in hdr or b"SEGA GENESIS" in hdr:
                    raise ArchiveSecurityError(f"合规拦截：检测到疑似 MD ROM 镜像文件 ({m.filename})")

            if fname_low == "character.json" and len(parts) <= 2:
                has_char_json = True
            elif fname_low == "stage.json" and len(parts) <= 2:
                has_stage_json = True
            elif ext == ".yyhchar":
                embedded_yyhchars.append(m)
            elif ext == ".yyhstage":
                embedded_yyhstages.append(m)
            elif any(seg.lower() in ("stages", "portraits", "fighters", "custom_fighters") for seg in parts[:-1]):
                if fname_low.endswith((".png", ".jpg", ".jpeg", ".webp", "_l4_meta.bin", "_l4_atlas.png", "l4_meta.bin", "l4_atlas.png")):
                    has_hd_assets = True

        if has_stage_json:
            return "stage_mod", zip_path.read_bytes()

        if len(embedded_yyhstages) == 1 and not has_char_json and not has_hd_assets:
            inner_bytes = zf.read(embedded_yyhstages[0])
            with tempfile.NamedTemporaryFile(suffix=".yyhstage", delete=False) as tf:
                tf.write(inner_bytes)
                tmp_p = Path(tf.name)
            try:
                inner_kind, validated_bytes = _check_archive_security_and_classify(tmp_p)
                if inner_kind == "stage_mod" and validated_bytes is not None:
                    return "stage_mod", validated_bytes
            finally:
                tmp_p.unlink(missing_ok=True)

        if has_char_json:
            return "char_mod", zip_path.read_bytes()

        if len(embedded_yyhchars) == 1 and not has_hd_assets:
            inner_bytes = zf.read(embedded_yyhchars[0])
            # Recursively validate embedded .yyhchar
            with tempfile.NamedTemporaryFile(suffix=".yyhchar", delete=False) as tf:
                tf.write(inner_bytes)
                tmp_p = Path(tf.name)
            try:
                inner_kind, validated_bytes = _check_archive_security_and_classify(tmp_p)
                if inner_kind == "char_mod" and validated_bytes is not None:
                    return "char_mod", validated_bytes
            finally:
                tmp_p.unlink(missing_ok=True)

        if has_hd_assets:
            return "hd_pack", None

        raise ValueError(
            "未识别为有效的高清扩展包、角色 Mod 或地图 Mod。\n"
            "高清包需包含 stages/、portraits/ 或 fighters/*_l4_meta.bin；角色 Mod 需包含 character.json 或 .yyhchar；地图 Mod 需包含 stage.json 或 .yyhstage。"
        )


def _parse_content_range(header_val: str) -> tuple[int | None, int | None, int | None]:
    m = _CONTENT_RANGE_RE.match(str(header_val or "").strip())
    if not m:
        return None, None, None
    start = int(m.group(1)) if m.group(1) is not None else None
    end = int(m.group(2)) if m.group(2) is not None else None
    total = int(m.group(3)) if (m.group(3) is not None and m.group(3) != "*") else None
    return start, end, total


def _hash_file(path: Path) -> tuple[str, str]:
    h_md5 = hashlib.md5()
    h_sha256 = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(131072)
            if not chunk:
                break
            h_md5.update(chunk)
            h_sha256.update(chunk)
    return h_md5.hexdigest().lower(), h_sha256.hexdigest().lower()


def _prune_stale_parts(cache_dir: Path) -> None:
    try:
        now = time.time()
        for p in cache_dir.glob("mod_*.part"):
            try:
                if now - p.stat().st_mtime > PART_STALE_AGE_SEC:
                    p.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass


def _download_single_url_resumable(
    url: str,
    part_path: Path,
    *,
    opener: urllib.request.OpenerDirector,
    mirror_idx: int,
    mirror_total: int,
    progress_cb: Callable[[int, int], None] | None = None,
    status_cb: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    timeout: int = DOWNLOAD_TIMEOUT,
    max_retries: int = 3,
    proxy_url: str = "",
) -> None:
    """Download `url` into `part_path` with HTTP Range resume, retries, and live speed/ETA."""
    host = (urllib.parse.urlparse(url).hostname or "").strip()
    max_stagnant = max(1, int(max_retries))
    max_total_attempts = max_stagnant + 5
    stagnant_failures = 0
    attempt = 0
    win_root_synced = False
    if_range_token = ""
    speed_window: collections.deque[tuple[float, int]] = collections.deque()

    def _emit_status(stage: str, **extra: Any) -> None:
        if status_cb is None:
            return
        payload: dict[str, Any] = {
            "stage": stage,
            "url": url,
            "host": host,
            "mirror_idx": mirror_idx,
            "mirror_total": mirror_total,
            "attempt": max(1, attempt),
            "max_attempts": max_stagnant,
        }
        payload.update(extra)
        try:
            status_cb(payload)
        except Exception:
            pass

    while attempt < max_total_attempts:
        attempt += 1
        if cancel_check and cancel_check():
            part_path.unlink(missing_ok=True)
            raise DownloadCancelledError("下载已取消 / Download cancelled.")

        existing = part_path.stat().st_size if part_path.exists() else 0
        if existing > MAX_ARCHIVE_BYTES:
            part_path.unlink(missing_ok=True)
            existing = 0

        headers = {
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        }
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"
            if if_range_token:
                headers["If-Range"] = if_range_token

        _emit_status(
            "connecting" if attempt == 1 else "retrying",
            resumed=(existing > 0),
            speed_bps=0,
            eta_sec=-1,
            message=(
                f"断点续传 ({existing / 1048576:.1f} MB) · {host}"
                if existing > 0
                else f"正在连接 {host}"
            ),
        )

        req = urllib.request.Request(url, headers=headers)
        bytes_gained = 0
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200) or 200)
                cl_hdr = str(resp.headers.get("Content-Length") or "").strip()
                cl_val = int(cl_hdr) if cl_hdr.isdigit() else 0

                etag = str(resp.headers.get("ETag") or "").strip()
                last_mod = str(resp.headers.get("Last-Modified") or "").strip()
                if etag and not etag.startswith("W/"):
                    if_range_token = etag
                elif last_mod and not if_range_token:
                    if_range_token = last_mod

                if existing > 0 and status == 206:
                    cr_start, _cr_end, cr_total = _parse_content_range(str(resp.headers.get("Content-Range") or ""))
                    if cr_start != existing:
                        # Server returned unexpected range; restart cleanly from byte 0
                        part_path.unlink(missing_ok=True)
                        if_range_token = ""
                        continue
                    total_bytes = cr_total if cr_total is not None else (existing + cl_val if cl_val > 0 else 0)
                    mode = "ab"
                    resumed = True
                else:
                    # Fresh download or server ignored Range
                    existing = 0
                    total_bytes = cl_val if cl_val > 0 else 0
                    mode = "wb"
                    resumed = False

                if total_bytes > MAX_ARCHIVE_BYTES:
                    part_path.unlink(missing_ok=True)
                    raise ValueError(f"文件体积超过安全上限 ({total_bytes / (1024 * 1024):.1f} MB > 512 MB)")

                downloaded = existing
                speed_window.clear()
                now0 = time.monotonic()
                speed_window.append((now0, downloaded))
                last_emit = 0.0

                if progress_cb:
                    progress_cb(downloaded, total_bytes)
                _emit_status(
                    "downloading",
                    resumed=resumed,
                    speed_bps=0,
                    eta_sec=-1,
                    message=f"断点续传中 · {host}" if resumed else f"下载中 · {host}",
                )

                with part_path.open(mode) as dst:
                    while True:
                        if cancel_check and cancel_check():
                            raise DownloadCancelledError("下载已取消 / Download cancelled.")
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        n = len(chunk)
                        downloaded += n
                        bytes_gained += n
                        if downloaded > MAX_ARCHIVE_BYTES:
                            raise ValueError("下载体积超过 512 MB 安全上限 / Download exceeded 512 MB limit.")
                        if total_bytes > 0 and downloaded > total_bytes:
                            raise ValueError(
                                f"下载流超出预期体积 ({downloaded} > {total_bytes}) / Stream exceeded Content-Length."
                            )
                        dst.write(chunk)

                        now = time.monotonic()
                        speed_window.append((now, downloaded))
                        while len(speed_window) > 2 and (now - speed_window[0][0]) > 2.5:
                            speed_window.popleft()

                        if (now - last_emit) >= 0.12 or (total_bytes > 0 and downloaded >= total_bytes):
                            last_emit = now
                            dt = now - speed_window[0][0]
                            db = downloaded - speed_window[0][1]
                            speed_bps = int(db / dt) if dt > 0.05 and db > 0 else 0
                            eta_sec = (
                                int((total_bytes - downloaded) / speed_bps)
                                if (total_bytes > downloaded and speed_bps > 0)
                                else -1
                            )
                            if progress_cb:
                                progress_cb(downloaded, total_bytes)
                            _emit_status(
                                "downloading",
                                resumed=resumed,
                                speed_bps=speed_bps,
                                eta_sec=eta_sec,
                                message=f"断点续传中 · {host}" if resumed else f"下载中 · {host}",
                            )

                # Detect silent premature EOF when Content-Length was known
                if total_bytes > 0 and downloaded < total_bytes:
                    raise http.client.IncompleteRead(b"", expected=(total_bytes - downloaded))

                if progress_cb:
                    progress_cb(downloaded, total_bytes or downloaded)
                return

        except DownloadCancelledError:
            part_path.unlink(missing_ok=True)
            raise
        except urllib.error.HTTPError as he:
            if he.code == 416 and existing > 0:
                _s, _e, cr_total = _parse_content_range(str(he.headers.get("Content-Range") or ""))
                if cr_total is not None and cr_total == existing:
                    if progress_cb:
                        progress_cb(existing, existing)
                    return
                part_path.unlink(missing_ok=True)
                if_range_token = ""
                stagnant_failures += 1
                if stagnant_failures >= max_stagnant:
                    raise
                continue
            if not _is_retryable_http_code(he.code):
                raise
            stagnant_failures += 1
            if stagnant_failures >= max_stagnant or attempt >= max_total_attempts:
                raise
            wait_s = min(6.0, 0.8 * (2 ** (stagnant_failures - 1)))
            _emit_status(
                "retrying",
                resumed=(part_path.exists() and part_path.stat().st_size > 0),
                speed_bps=0,
                eta_sec=-1,
                message=f"HTTP {he.code}，{wait_s:.1f}s 后断点重试 ({stagnant_failures}/{max_stagnant})",
            )
            _sleep_cancellable(wait_s, cancel_check)
        except ValueError:
            part_path.unlink(missing_ok=True)
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout, http.client.HTTPException, OSError) as exc:
            if not win_root_synced and _is_ssl_cert_error(exc):
                win_root_synced = True
                if _sync_windows_root_ca_for_url(url, proxy_url=proxy_url):
                    opener = _build_opener(proxy_url)
                    continue
            if bytes_gained > 0:
                # We made genuine progress before the socket dropped — reset stagnant counter and resume!
                stagnant_failures = 0
            else:
                stagnant_failures += 1
            if stagnant_failures >= max_stagnant or attempt >= max_total_attempts:
                raise
            wait_s = min(6.0, 0.8 * (2 ** max(0, stagnant_failures - 1)))
            _emit_status(
                "retrying",
                resumed=(part_path.exists() and part_path.stat().st_size > 0),
                speed_bps=0,
                eta_sec=-1,
                message=f"{_format_network_error(exc, url)}，{wait_s:.1f}s 后自动续传",
            )
            _sleep_cancellable(wait_s, cancel_check)

    raise RuntimeError(f"[{host}] 超过最大重试次数")


def download_and_inspect_mod_archive(
    download_url: str,
    *,
    mirror_urls: list[str] | tuple[str, ...] | None = None,
    expected_md5: str = "",
    expected_sha256: str = "",
    progress_cb: Callable[[int, int], None] | None = None,
    status_cb: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    timeout: int = DOWNLOAD_TIMEOUT,
    max_retries: int = 3,
    proxy_url: str = "",
    resume_cache_dir: Path | None = None,
) -> tuple[Path, str, bytes | None]:
    """Stream-download a remote mod archive with Range resume, retries & mirror failover, then verify security.

    Returns `(temp_file_path, detected_kind, optional_yyhchar_or_yyhstage_bytes)`.
    Caller is responsible for deleting `temp_file_path` after importing.
    """
    primary_url = validate_subscription_url(download_url)
    candidates = _dedupe_valid_urls([primary_url, *(mirror_urls or [])])
    opener = _build_opener(proxy_url)

    cache_dir: Path | None = None
    if resume_cache_dir is not None:
        cache_dir = Path(resume_cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        _prune_stale_parts(cache_dir)

    mirror_errors: list[str] = []
    mirror_total = len(candidates)

    for mirror_idx, cand_url in enumerate(candidates, start=1):
        if cancel_check and cancel_check():
            raise DownloadCancelledError("下载已取消 / Download cancelled.")

        owned_temp_part = False
        if cache_dir is not None:
            part_key = hashlib.sha256(
                f"{cand_url}|{expected_md5.strip().lower()}|{expected_sha256.strip().lower()}".encode("utf-8")
            ).hexdigest()[:20]
            part_path = cache_dir / f"mod_{part_key}.part"
        else:
            fd, raw_name = tempfile.mkstemp(prefix="yyh_mod_part_", suffix=".part")
            os.close(fd)
            part_path = Path(raw_name)
            part_path.unlink(missing_ok=True)
            owned_temp_part = True

        try:
            _download_single_url_resumable(
                cand_url,
                part_path,
                opener=opener,
                mirror_idx=mirror_idx,
                mirror_total=mirror_total,
                progress_cb=progress_cb,
                status_cb=status_cb,
                cancel_check=cancel_check,
                timeout=timeout,
                max_retries=max_retries,
                proxy_url=proxy_url,
            )

            if status_cb is not None:
                try:
                    status_cb({
                        "stage": "verifying",
                        "url": cand_url,
                        "host": (urllib.parse.urlparse(cand_url).hostname or "").strip(),
                        "mirror_idx": mirror_idx,
                        "mirror_total": mirror_total,
                        "attempt": 1,
                        "max_attempts": max(1, int(max_retries)),
                        "resumed": False,
                        "speed_bps": 0,
                        "eta_sec": 0,
                        "message": "正在校验完整性与安全边界...",
                    })
                except Exception:
                    pass

            if expected_md5 or expected_sha256:
                got_md5, got_sha = _hash_file(part_path)
                if expected_md5 and got_md5 != expected_md5.strip().lower():
                    part_path.unlink(missing_ok=True)
                    raise ValueError(f"MD5 校验失败：期望 {expected_md5[:12]}…，实际 {got_md5[:12]}…")
                if expected_sha256 and got_sha != expected_sha256.strip().lower():
                    part_path.unlink(missing_ok=True)
                    raise ValueError(f"SHA-256 校验失败：期望 {expected_sha256[:12]}…，实际 {got_sha[:12]}…")

            kind, mod_bytes = _check_archive_security_and_classify(part_path)

            # Deliver as a clean temporary .zip file and clear the resume .part slot
            out_fd, out_name = tempfile.mkstemp(prefix="yyh_mod_dl_", suffix=".zip")
            os.close(out_fd)
            out_path = Path(out_name)
            try:
                shutil.move(str(part_path), str(out_path))
            except Exception:
                out_path.unlink(missing_ok=True)
                raise
            return out_path, kind, mod_bytes

        except DownloadCancelledError:
            part_path.unlink(missing_ok=True)
            raise
        except ArchiveSecurityError:
            part_path.unlink(missing_ok=True)
            raise
        except zipfile.BadZipFile:
            part_path.unlink(missing_ok=True)
            mirror_errors.append(f"{_format_network_error(ValueError('压缩包损坏或返回了非压缩包页面'), cand_url)}")
            if mirror_idx >= mirror_total:
                raise ValueError(
                    "下载的文件不是有效压缩包（可能源站返回了错误页或需要登录）。"
                    f"详情：{'; '.join(mirror_errors)}"
                )
        except ValueError as ve:
            # Checksum / size / unrecognized mod format: delete corrupt .part and try fallback mirror if any
            part_path.unlink(missing_ok=True)
            mirror_errors.append(_format_network_error(ve, cand_url))
            if mirror_idx >= mirror_total:
                if mirror_total == 1:
                    raise
                raise ValueError(f"全部 {mirror_total} 个下载源均校验失败：{'; '.join(mirror_errors)}") from ve
        except Exception as exc:
            # Keep .part in resume_cache_dir on transient network error so next user retry resumes!
            if owned_temp_part:
                part_path.unlink(missing_ok=True)
            mirror_errors.append(_format_network_error(exc, cand_url))
            if mirror_idx < mirror_total and status_cb is not None:
                next_host = (urllib.parse.urlparse(candidates[mirror_idx]).hostname or "").strip()
                try:
                    status_cb({
                        "stage": "failover",
                        "url": candidates[mirror_idx],
                        "host": next_host,
                        "mirror_idx": mirror_idx + 1,
                        "mirror_total": mirror_total,
                        "attempt": 1,
                        "max_attempts": max(1, int(max_retries)),
                        "resumed": False,
                        "speed_bps": 0,
                        "eta_sec": -1,
                        "message": f"当前源失败，自动切换备用镜像 {mirror_idx + 1}/{mirror_total} ({next_host})",
                    })
                except Exception:
                    pass

    hint = "（已保留断点缓存，可点击重试继续下载，或在上方配置本地代理 / 改用浏览器下载后本地导入）"
    if mirror_total > 1:
        raise RuntimeError(f"全部 {mirror_total} 个镜像均下载失败：{'；'.join(mirror_errors)} {hint}")
    raise RuntimeError(f"下载失败：{mirror_errors[0] if mirror_errors else '网络错误'} {hint}")


def inspect_local_mod_archive(file_path: Path) -> tuple[str, bytes | None]:
    """Validate and auto-classify a local `.zip` / `.yyhpack` / `.yyhchar` / `.yyhstage` mod file."""
    return _check_archive_security_and_classify(Path(file_path))


def normalize_saved_subscriptions(raw: Any) -> list[dict[str, str]]:
    """Normalize persisted `mod_subscriptions` list from user_settings.json (defaults to empty)."""
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, str):
            url = item.strip()
            name = ""
        elif isinstance(item, dict):
            url = str(item.get("url") or "").strip()
            name = str(item.get("name") or "").strip()
        else:
            continue
        if not url or url in seen:
            continue
        try:
            url = validate_subscription_url(url)
        except ValueError:
            continue
        seen.add(url)
        out.append({"url": url, "name": name})
    return out
