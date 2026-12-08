# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Universal, zero-hardcoded-URL Mod Subscription Resolver & Safe Downloader.

Compliance & Security Design ("Empty Browser" Principle):
  - Ships with ZERO built-in or hardcoded third-party game/mod URLs or IDs.
  - Supports user-supplied subscription URLs across three standard generic formats:
      1. Standard JSON Feed (`feed.json` with `packs` or `mods` list)
      2. GameBanana public URLs (Game Hub `/games/<id>`, Mod Category `/mods/cats/<id>`,
         or single Mod `/mods/<id>`) via public `apiv11` JSON endpoints
      3. Direct archive URLs (`https://.../*.zip`, `*.yyhpack`, `*.yyhchar`)
  - Strictly enforces HTTPS (plus localhost for development tests), size limits,
    Zip-Slip path traversal protection, executable/script rejection, ROM image rejection,
    and optional MD5/SHA-256 integrity checks before installing into `hd_packs/` or `char_mods/`.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

USER_AGENT = "YYH-AI-ModHub/1.0 (+https://github.com/hellojiaru/yyh-ai)"
DEFAULT_TIMEOUT = 18
MAX_FEED_BYTES = 4 * 1024 * 1024       # 4 MB max for JSON feeds
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024  # 512 MB max per mod download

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


def _http_get_json(url: str, timeout: int = DEFAULT_TIMEOUT) -> Any:
    validate_subscription_url(url)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain;q=0.9, */*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(MAX_FEED_BYTES + 1)
        if len(raw) > MAX_FEED_BYTES:
            raise ValueError("订阅数据超过 4 MB 上限 / Feed payload exceeds 4 MB limit.")
        return json.loads(raw.decode("utf-8", errors="replace"))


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
            "size_bytes": int(f.get("_nFilesize") or 0),
            "md5": str(f.get("_sMd5Checksum") or "").strip().lower(),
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
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for rec in records:
        if len(items) >= max_items:
            break
        if not isinstance(rec, dict):
            continue
        if rec.get("_sModelName") not in ("Mod", None, ""):
            continue
        if rec.get("_bHasFiles") is False:
            continue
        mid = rec.get("_idRow")
        if not mid:
            continue
        try:
            prof = _http_get_json(f"https://gamebanana.com/apiv11/Mod/{mid}/ProfilePage", timeout=timeout)
            item = _gb_mod_profile_to_item(prof, source_url)
            if item is not None:
                items.append(item)
        except Exception:
            continue
    return items


def fetch_subscription_feed(url: str, *, timeout: int = DEFAULT_TIMEOUT) -> dict[str, Any]:
    """Resolve a user-supplied subscription URL into a normalized list of downloadable mod items.

    Returns:
        {
            "url": normalized_url,
            "source_name": display title of the feed/source,
            "source_type": "gb_game" | "gb_category" | "gb_mod" | "json_feed" | "direct_archive",
            "host": hostname,
            "items": [ {uid, name, version, author, category, kind, summary, filename,
                        size_bytes, download_url, md5, sha256, page_url, source_url, host, ...} ],
        }
    """
    norm_url = validate_subscription_url(url)
    parsed = urllib.parse.urlparse(norm_url)
    host = (parsed.hostname or "").lower()

    # 1. GameBanana Single Mod URL
    m_mod = _GB_MOD_RE.match(norm_url)
    if m_mod:
        mod_id = m_mod.group(1)
        prof = _http_get_json(f"https://gamebanana.com/apiv11/Mod/{mod_id}/ProfilePage", timeout=timeout)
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
        data = _http_get_json(api_url, timeout=timeout)
        records = data.get("_aRecords") if isinstance(data, dict) else []
        items = _fetch_gb_records_as_items(records or [], norm_url, timeout=timeout)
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
        api_url = f"https://gamebanana.com/apiv11/Game/{game_id}/Subfeed?_nPage=1"
        data = _http_get_json(api_url, timeout=timeout)
        records = data.get("_aRecords") if isinstance(data, dict) else []
        items = _fetch_gb_records_as_items(records or [], norm_url, timeout=timeout)
        src_name = f"GB Game #{game_id}"
        if items:
            try:
                gmeta = _http_get_json(f"https://gamebanana.com/apiv11/Game/{game_id}/ProfilePage", timeout=timeout)
                if isinstance(gmeta, dict) and gmeta.get("_sName"):
                    src_name = f"GB · {gmeta['_sName']}"
            except Exception:
                pass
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
            "filename": fname,
            "size_bytes": 0,
            "download_url": norm_url,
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
    data = _http_get_json(norm_url, timeout=timeout)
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
        dl_url = str(entry.get("download_url") or entry.get("url") or "").strip()
        if not dl_url:
            continue
        try:
            dl_url = validate_subscription_url(dl_url)
        except ValueError:
            continue
        raw_type = str(entry.get("type") or entry.get("kind") or "auto").strip().lower()
        if raw_type in ("stage_mod", "map", "map_mod", "arena", "yyhstage"):
            kind = "stage_mod"
        elif raw_type in ("texture", "texture_pack", "hd", "hd_pack", "stage", "l3", "l4"):
            kind = "hd_pack"
        elif raw_type in ("char", "char_mod", "character", "fighter", "yyhchar"):
            kind = "char_mod"
        else:
            kind = _infer_kind_from_text(str(entry.get("name") or ""), dl_url)
        eid = str(entry.get("id") or f"feed_{idx}_{hashlib.sha1(dl_url.encode('utf-8')).hexdigest()[:8]}")
        fname = str(entry.get("filename") or Path(urllib.parse.urlparse(dl_url).path).name or f"{eid}.zip")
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
            "filename": fname,
            "size_bytes": int(entry.get("size_bytes") or 0),
            "download_url": dl_url,
            "md5": str(entry.get("md5") or "").strip().lower(),
            "sha256": str(entry.get("sha256") or "").strip().lower(),
            "page_url": str(entry.get("page_url") or entry.get("homepage") or norm_url),
            "source_url": norm_url,
            "host": urllib.parse.urlparse(dl_url).hostname or host,
            "files": [],
        })
    return {
        "url": norm_url,
        "source_name": src_name,
        "source_type": "json_feed",
        "host": host,
        "items": items,
    }


def _check_archive_security_and_classify(zip_path: Path) -> tuple[str, bytes | None]:
    """Inspect a ZIP / .yyhchar archive BEFORE installing.

    Security checks:
      - Rejects Zip-Slip path traversal or absolute paths.
      - Rejects ALL executable / script files (`.exe`, `.dll`, `.bat`, `.py`, etc.).
      - Rejects ALL commercial ROM image files (`.gen`, `.smd`, `.rom`, `.md` != README.md,
        or `.bin` containing Sega Mega Drive header `SEGA MEGA DRIVE` / `SEGA GENESIS`).
    Auto-classification:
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
                raise ValueError(f"安全拦截：非法绝对路径 ({m.filename})")
            parts = [seg for seg in raw_name.split("/") if seg and seg != "."]
            if any(seg == ".." for seg in parts):
                raise ValueError(f"安全拦截：路径穿越风险 ({m.filename})")
            if m.is_dir() or not parts:
                continue

            fname_low = parts[-1].lower()
            ext = Path(fname_low).suffix.lower()
            if ext in FORBIDDEN_EXTS:
                raise ValueError(f"安全拦截：禁止包含可执行程序或脚本文件 ({m.filename})")
            if ext in ROM_FORBIDDEN_EXTS or (ext == ".md" and fname_low != "readme.md"):
                raise ValueError(f"合规拦截：扩展包中严禁包含 ROM 镜像文件 ({m.filename})")

            if ext == ".bin" and m.file_size >= 512:
                # Inspect header bytes to reject disguised Mega Drive ROMs while allowing L4/voice banks
                with zf.open(m, "r") as bf:
                    hdr = bf.read(512)
                if b"SEGA MEGA DRIVE" in hdr or b"SEGA GENESIS" in hdr:
                    raise ValueError(f"合规拦截：检测到疑似 MD ROM 镜像文件 ({m.filename})")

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


def download_and_inspect_mod_archive(
    download_url: str,
    *,
    expected_md5: str = "",
    expected_sha256: str = "",
    progress_cb: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    timeout: int = 30,
) -> tuple[Path, str, bytes | None]:
    """Stream-download a remote mod archive safely to a temp file, verify checksums & security.

    Returns `(temp_file_path, detected_kind, optional_yyhchar_bytes)`.
    Caller is responsible for deleting `temp_file_path` after importing.
    """
    dl_url = validate_subscription_url(download_url)
    req = urllib.request.Request(dl_url, headers={"User-Agent": USER_AGENT})
    h_md5 = hashlib.md5()
    h_sha256 = hashlib.sha256()

    tmp_fd, tmp_name = tempfile.mkstemp(prefix="yyh_mod_dl_", suffix=".zip")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(tmp_fd, "wb") as dst:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                total_hdr = resp.headers.get("Content-Length")
                total_bytes = int(total_hdr) if (total_hdr and total_hdr.isdigit()) else 0
                if total_bytes > MAX_ARCHIVE_BYTES:
                    raise ValueError(f"文件体积超过安全上限 ({total_bytes / (1024 * 1024):.1f} MB > 512 MB)")
                downloaded = 0
                if progress_cb:
                    progress_cb(0, total_bytes)
                while True:
                    if cancel_check and cancel_check():
                        raise RuntimeError("下载已取消 / Download cancelled.")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_ARCHIVE_BYTES:
                        raise ValueError("下载体积超过 512 MB 安全上限 / Download exceeded 512 MB limit.")
                    dst.write(chunk)
                    h_md5.update(chunk)
                    h_sha256.update(chunk)
                    if progress_cb:
                        progress_cb(downloaded, total_bytes)

        if expected_md5:
            got_md5 = h_md5.hexdigest().lower()
            if got_md5 != expected_md5.strip().lower():
                raise ValueError(f"MD5 校验失败：期望 {expected_md5[:12]}…，实际 {got_md5[:12]}…")
        if expected_sha256:
            got_sha = h_sha256.hexdigest().lower()
            if got_sha != expected_sha256.strip().lower():
                raise ValueError(f"SHA-256 校验失败：期望 {expected_sha256[:12]}…，实际 {got_sha[:12]}…")

        kind, char_bytes = _check_archive_security_and_classify(tmp_path)
        return tmp_path, kind, char_bytes
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def inspect_local_mod_archive(file_path: Path) -> tuple[str, bytes | None]:
    """Validate and auto-classify a local `.zip` / `.yyhpack` / `.yyhchar` mod file."""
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
