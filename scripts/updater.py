"""Two-Tier Incremental Online Updater & Bilingual Tk Dialog for YYH-AI Live Launcher.

Architecture & Security Design:
  - Pure Python 3.12 standard library (ZERO custom .exe binaries, ZERO third-party crypto deps).
  - Multi-source failover chain:
        1. User custom mirror URL (optional override in user_settings.json)
        2. Cloudflare R2 custom-domain CDN (primary global + Mainland China fast path)
        3. Previously learned Ed25519-signed mirrors from manifest
        4. GitHub Releases (authoritative fallback)
  - Mandatory RFC 8032 Ed25519 manifest signature verification (`updater_crypto.py`) +
    per-file SHA-256 verification + anti-downgrade SemVer gate.
  - Two-tier incremental payload:
        * Tier A: Small `core_patch.zip` (~0.6-1.5 MB: scripts, studio, lua, yyh_hd.dll, docs)
        * Tier B: Per-file SHA-256 diffed `large_files` (ONNX models, GPGX/SDL2 DLLs) with
                  HTTP Range resumable download (skips unchanged 11-19 MB models completely!)
  - Hardcoded protected user-data guard: NEVER modifies `user_settings.json`, `roms/`,
    `replays/`, `captures/`, `hd_packs/`, `char_mods/`, or `character_studio/projects/`.
  - Atomic staged apply with automatic full rollback on any I/O failure + mutex-safe restart.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:
    from updater_crypto import compute_key_id, verify_manifest_signature
except ImportError:
    from scripts.updater_crypto import compute_key_id, verify_manifest_signature  # type: ignore[no-redef]


# ---- Updater Configuration (Author-configurable before building release) ----
BASE_RUNTIME_VERSION = "3.0"
GITHUB_REPO = "hellojiaru/yyh-ai"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
USER_AGENT = f"YYH-AI-Updater/1.0 (+https://github.com/{GITHUB_REPO})"

# Primary Cloudflare R2 custom domain (e.g. "https://updates.yourdomain.com").
# Leave empty "" until your R2 custom domain is bound; the client will automatically
# use GitHub Releases as fallback and will also adopt signed `mirrors` from manifests!
DEFAULT_R2_BASE_URL = "https://updates.yyh-ai.com"

# Embedded Ed25519 public key (64 hex chars = 32 bytes).
# Managed by `python scripts/build_update_release.py init-key --write-pubkey`.
DEFAULT_PUBLIC_KEY_HEX = "8e8e530eb625c62af8d445d6d13df39176a5b18886057ad81c0a735f2004cac9"

AUTO_CHECK_INTERVAL_SEC = 12 * 3600  # Silent background check cooldown (12h)
MANIFEST_TIMEOUT_SEC = 10
DOWNLOAD_TIMEOUT_SEC = 25
MAX_MANIFEST_BYTES = 2 * 1024 * 1024        # 2 MB
MAX_SINGLE_ASSET_BYTES = 256 * 1024 * 1024  # 256 MB

# ---- Strict Path Governance (User Data Protection & IP/Security Compliance) -
PROTECTED_USER_PREFIXES = (
    "roms/",
    "replays/",
    "captures/",
    "hd_packs/",
    "char_mods/",
    "stage_mods/",
    "character_studio/projects/",
    "hd_studio/projects/",
    "stage_studio/projects/",
    "online_server/data/",
    "electron_client/node_modules/",
    "logs/",
    "states/",
    "release_keys/",
    "_update_staging/",
    "_update_backup/",
    "runtime/",
    "emulator/",
    "hd_client/assets/stages/",
    "hd_client/assets/portraits/",
    "analysis/",
    "yyh/",
    "new_character/",
    "baidupan/",
    "launch_pack/",
    ".git/",
)

PROTECTED_USER_FILES = frozenset({
    "user_settings.json",
    ".gitignore",
    ".gitattributes",
    "requirements.txt",
})

ALLOWED_ROOT_FILES = frozenset({
    "运行启动器.bat",
    "Launch_YYH_AI.bat",
    "启动_统一客户端.bat",
    "启动_经典启动器_Tk.bat",
    "启动_角色工坊.bat",
    "启动_高清工坊.bat",
    "启动_地图工坊.bat",
    "README.md",
    "README_CN.md",
    "LICENSE",
    "THIRD_PARTY_LICENSES.md",
})

ALLOWED_HD_ASSET_FILES = frozenset({
    "hd_client/README.md",
    "hd_client/assets/yyh_icon.ico",
    "hd_client/assets/yyh_icon.png",
})

ALLOWED_MANAGED_PREFIXES = (
    "scripts/",
    "core/",
    "lua/",
    "models/",
    "hd_client/bin/",
    "character_studio/",
    "hd_studio/",
    "stage_studio/",
    "electron_client/",
    "online_server/",
    ".agents/skills/",
)

# Zero custom .exe policy + zero commercial ROM/savestate policy
FORBIDDEN_EXTS_GLOBAL = frozenset({
    ".exe", ".msi", ".msp", ".com", ".scr", ".pif", ".cpl", ".hta",
    ".lnk", ".reg", ".inf", ".sys", ".drv", ".ocx", ".ps1", ".vbs",
    ".vbe", ".wsf", ".wsh", ".jar", ".apk", ".sh", ".so", ".dylib",
    ".gen", ".smd", ".rom", ".iso", ".cue", ".chd", ".sfc", ".smc",
    ".nes", ".gba", ".nds", ".bin", ".state", ".gpgxstate", ".sav",
    ".yyhpatch", ".key",
})

ALLOWED_DLL_NAMES = frozenset({
    "yyh_hd.dll",
    "genesis_plus_gx_hd.dll",
    "sdl2.dll",
})

_SEMVER_RE = re.compile(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+].*)?$")


# ---- Data Structures --------------------------------------------------------

@dataclass(frozen=True)
class UpdateSource:
    name: str
    kind: str       # "r2" | "github" | "direct_manifest"
    base_url: str   # For r2: https://updates.example.com ; github: repo ; direct: manifest URL

    def manifest_url(self) -> str:
        if self.kind == "github":
            return f"https://github.com/{self.base_url}/releases/latest/download/update_manifest.json"
        if self.kind == "direct_manifest":
            return self.base_url
        return f"{self.base_url.rstrip('/')}/latest/update_manifest.json"

    def asset_urls(self, tag: str, asset_name: str) -> list[str]:
        safe_tag = urllib.parse.quote(tag.strip(), safe="")
        safe_asset = urllib.parse.quote(asset_name.strip(), safe="")
        if self.kind == "github":
            return [f"https://github.com/{self.base_url}/releases/download/{safe_tag}/{safe_asset}"]
        if self.kind == "direct_manifest":
            parent = self.base_url.rsplit("/", 1)[0]
            # Support both flat test directories and structured releases/<tag>/<asset>
            return [
                f"{parent}/releases/{safe_tag}/{safe_asset}",
                f"{parent}/{safe_asset}",
            ]
        base = self.base_url.rstrip("/")
        return [f"{base}/releases/{safe_tag}/{safe_asset}"]


@dataclass
class LargeFileEntry:
    path: str
    asset: str
    tag: str
    size: int
    sha256: str


@dataclass
class UpdatePlan:
    current_version: str
    target_version: str
    target_tag: str
    release_date: str
    min_base_version: str
    full_package_url: str
    is_newer: bool
    is_downgrade: bool
    requires_full_package: bool
    signature_info: str
    source_used: UpdateSource
    manifest: dict[str, Any]
    changelog_zh: list[str]
    changelog_en: list[str]
    download_core: bool
    core_asset: str
    core_tag: str
    core_size: int
    core_sha256: str
    core_changed_count: int
    download_large_files: list[LargeFileEntry] = field(default_factory=list)
    skipped_large_files: list[LargeFileEntry] = field(default_factory=list)
    removals: list[str] = field(default_factory=list)

    @property
    def total_download_bytes(self) -> int:
        total = self.core_size if self.download_core else 0
        for lf in self.download_large_files:
            total += lf.size
        return total

    @property
    def saved_bytes(self) -> int:
        return sum(lf.size for lf in self.skipped_large_files)


class UpdateCancelledError(RuntimeError):
    """Raised when the user cancels an in-progress update download."""


# ---- Helpers: SemVer, Security, Compliance & Hashing ------------------------

def parse_semver(ver: str) -> tuple[int, int, int]:
    m = _SEMVER_RE.match(str(ver or "").strip())
    if not m:
        return (0, 0, 0)
    return (
        int(m.group(1) or 0),
        int(m.group(2) or 0),
        int(m.group(3) or 0),
    )


def format_bytes(n: int | float) -> str:
    val = float(max(0, n))
    if val >= 1024 * 1024 * 1024:
        return f"{val / (1024 ** 3):.2f} GB"
    if val >= 1024 * 1024:
        return f"{val / (1024 ** 2):.2f} MB"
    if val >= 1024:
        return f"{val / 1024:.1f} KB"
    return f"{int(val)} B"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def looks_like_md_rom_bytes(head: bytes, total_size: int = 0) -> bool:
    """Detect Sega Mega Drive / Genesis ROM signatures (including SMD interleaved)."""
    if len(head) >= 0x110:
        hdr = head[0x100:0x110]
        if any(sig in hdr for sig in (b"SEGA MEGA DRIVE", b"SEGA GENESIS", b"SEGA 32X", b"SEGA EVERDRIVE")):
            return True
    if len(head) >= 0x210:
        hdr2 = head[0x200:0x210]
        if any(sig in hdr2 for sig in (b"SEGA MEGA DRIVE", b"SEGA GENESIS")):
            return True
    if len(head) >= 10 and head[8:10] == b"\xaa\xbb" and total_size >= 512 * 1024:
        return True
    return False


def validate_update_url(url: str) -> str:
    """Strictly allow HTTPS URLs (plus localhost/127.0.0.1 HTTP for local tests)."""
    u = str(url or "").strip()
    if not u:
        raise ValueError("URL cannot be empty.")
    parsed = urllib.parse.urlparse(u)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https" and host:
        return u
    if scheme == "http" and host in ("127.0.0.1", "localhost"):
        return u
    raise ValueError(f"Only https:// URLs are allowed for updates (got: {u!r}).")


def normalize_rel_path(rel_path: str) -> str:
    raw = str(rel_path or "").strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    return raw


def validate_managed_rel_path(rel_path: str) -> str:
    """Validate that `rel_path` is strictly an allowed managed client file path.

    Blocks Zip-Slip traversal, absolute/drive paths, protected user data directories,
    custom executables, commercial ROMs, and copyrighted art directories.
    Returns normalized forward-slash relative path on success; raises ValueError otherwise.
    """
    norm = normalize_rel_path(rel_path)
    if not norm or norm.startswith("/") or norm.endswith("/"):
        raise ValueError(f"Invalid managed path: {rel_path!r}")
    if ":" in norm or "\x00" in norm:
        raise ValueError(f"Illegal drive or null byte in path: {rel_path!r}")

    parts = norm.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"Path traversal rejected: {rel_path!r}")
    if any(p.lower() == "__pycache__" for p in parts):
        raise ValueError(f"__pycache__ path rejected: {rel_path!r}")

    low = norm.lower()
    if low in PROTECTED_USER_FILES:
        raise ValueError(f"Protected user file cannot be modified by updater: {norm}")
    for pref in PROTECTED_USER_PREFIXES:
        if low.startswith(pref):
            raise ValueError(f"Protected user/system directory cannot be modified: {norm}")

    ext = Path(low).suffix
    if ext in FORBIDDEN_EXTS_GLOBAL:
        raise ValueError(f"Forbidden file extension in update package: {norm}")

    if norm in ALLOWED_ROOT_FILES:
        return norm
    if norm in ALLOWED_HD_ASSET_FILES:
        return norm

    # Check allowed managed directories and per-directory rules
    if not any(low.startswith(pref) for pref in ALLOWED_MANAGED_PREFIXES):
        raise ValueError(f"Path outside allowed managed client directories: {norm}")

    if ext == ".bat":
        raise ValueError(f".bat scripts are only allowed for root launchers: {norm}")

    if ext == ".dll":
        if not low.startswith("hd_client/bin/") or Path(low).name not in ALLOWED_DLL_NAMES:
            raise ValueError(f"Untrusted DLL path rejected: {norm}")

    if ext == ".js" and not (
        low.startswith("character_studio/web/")
        or low.startswith("hd_studio/web/")
        or low.startswith("stage_studio/web/")
        or low.startswith("electron_client/")
    ):
        raise ValueError(f".js files are only allowed inside studio web/ or electron_client/: {norm}")

    return norm


def is_dev_workspace(root: Path) -> bool:
    """Detect whether `root` is the author's local source/development checkout."""
    if (root / ".git").exists():
        return True
    if (root / "yyh").is_dir() and (root / "release_build").is_dir():
        return True
    return False


def normalize_update_settings(raw: Any) -> dict[str, Any]:
    """Normalize the `update` sub-dict stored in `user_settings.json`."""
    d = raw if isinstance(raw, dict) else {}
    learned: list[dict[str, str]] = []
    for item in (d.get("learned_mirrors") or []):
        if not isinstance(item, dict):
            continue
        url = str(item.get("base_url") or "").strip()
        kind = str(item.get("type") or "r2").strip().lower()
        name = str(item.get("name") or "Mirror").strip()[:64]
        if kind not in ("r2", "github", "direct_manifest"):
            continue
        if kind in ("r2", "direct_manifest"):
            try:
                url = validate_update_url(url)
            except ValueError:
                continue
        if url:
            learned.append({"name": name, "type": kind, "base_url": url})
    return {
        "auto_check": bool(d.get("auto_check", True)),
        "skipped_version": str(d.get("skipped_version") or "").strip(),
        "custom_mirror_url": str(d.get("custom_mirror_url") or "").strip(),
        "last_check_ts": float(d.get("last_check_ts") or 0.0),
        "learned_mirrors": learned[:6],
    }


def merge_learned_mirrors(upd_cfg: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of normalized `upd_cfg` with verified signed mirrors from `manifest` merged in."""
    out = normalize_update_settings(upd_cfg)
    signed_mirrors = manifest.get("mirrors") if isinstance(manifest, dict) else None
    if not isinstance(signed_mirrors, list) or not signed_mirrors:
        return out
    combined = list(signed_mirrors) + list(out.get("learned_mirrors") or [])
    norm_list = normalize_update_settings({"learned_mirrors": combined})["learned_mirrors"]
    dedup: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in norm_list:
        key = (item["type"], item["base_url"].rstrip("/").lower())
        if key not in seen:
            seen.add(key)
            dedup.append(item)
    out["learned_mirrors"] = dedup[:6]
    return out


def _source_from_url_string(url: str, name: str = "Custom Mirror") -> UpdateSource:
    clean = validate_update_url(url).rstrip("/")
    parsed = urllib.parse.urlparse(clean)
    if parsed.path.lower().endswith(".json"):
        return UpdateSource(name=name, kind="direct_manifest", base_url=clean)
    return UpdateSource(name=name, kind="r2", base_url=clean)


def build_source_chain(
    update_settings: dict[str, Any] | None = None,
    *,
    default_r2_url: str = DEFAULT_R2_BASE_URL,
    github_repo: str = GITHUB_REPO,
    manifest_mirrors: list[dict[str, Any]] | None = None,
    prefer_source: UpdateSource | None = None,
) -> list[UpdateSource]:
    """Construct deduplicated prioritized list of update sources."""
    cfg = normalize_update_settings(update_settings)
    candidates: list[UpdateSource] = []

    if prefer_source is not None:
        candidates.append(prefer_source)

    custom_url = cfg.get("custom_mirror_url", "").strip()
    if custom_url:
        try:
            candidates.append(_source_from_url_string(custom_url, name="Custom Mirror"))
        except ValueError:
            pass

    if manifest_mirrors:
        for m in manifest_mirrors:
            if not isinstance(m, dict):
                continue
            m_type = str(m.get("type") or "r2").strip().lower()
            m_url = str(m.get("base_url") or "").strip()
            m_name = str(m.get("name") or "Cloudflare R2").strip()[:64]
            if m_type == "github" and m_url:
                candidates.append(UpdateSource(name=m_name, kind="github", base_url=m_url))
            elif m_type in ("r2", "direct_manifest") and m_url:
                try:
                    candidates.append(UpdateSource(name=m_name, kind=m_type, base_url=validate_update_url(m_url).rstrip("/")))
                except ValueError:
                    pass

    r2 = str(default_r2_url or "").strip()
    if r2:
        try:
            candidates.append(
                UpdateSource(
                    name="Cloudflare R2 CDN",
                    kind="r2",
                    base_url=validate_update_url(r2).rstrip("/"),
                )
            )
        except ValueError:
            pass

    for lm in cfg.get("learned_mirrors") or []:
        m_type = str(lm.get("type") or "r2")
        m_url = str(lm.get("base_url") or "")
        m_name = str(lm.get("name") or "Signed Mirror")
        if m_type == "github" and m_url:
            candidates.append(UpdateSource(name=m_name, kind="github", base_url=m_url))
        elif m_type in ("r2", "direct_manifest") and m_url:
            try:
                candidates.append(UpdateSource(name=m_name, kind=m_type, base_url=validate_update_url(m_url).rstrip("/")))
            except ValueError:
                pass

    if github_repo:
        candidates.append(UpdateSource(name="GitHub Releases", kind="github", base_url=github_repo))

    seen: set[str] = set()
    out: list[UpdateSource] = []
    for src in candidates:
        key = src.manifest_url().lower()
        if key not in seen:
            seen.add(key)
            out.append(src)
    return out


# ---- Networking: Manifest Fetch & Resumable Asset Downloader ----------------

def _ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def fetch_verified_manifest(
    sources: list[UpdateSource],
    *,
    public_key_hex: str = DEFAULT_PUBLIC_KEY_HEX,
    timeout: int = MANIFEST_TIMEOUT_SEC,
) -> tuple[dict[str, Any], UpdateSource, str]:
    """Try each source in order until a valid, Ed25519-signed manifest is fetched.

    Returns `(manifest_dict, source_used, signature_info)`.
    Raises `RuntimeError` summarizing all source failures if every source fails.
    """
    if not sources:
        raise RuntimeError("No update sources configured.")
    errors: list[str] = []
    ctx = _ssl_context()

    for src in sources:
        url = src.manifest_url()
        try:
            validate_update_url(url)
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                    "Cache-Control": "no-cache",
                    "Pragma": "no-cache",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                raw = resp.read(MAX_MANIFEST_BYTES + 1)
                if len(raw) > MAX_MANIFEST_BYTES:
                    raise ValueError("Manifest exceeds 2 MB limit.")
            manifest = json.loads(raw.decode("utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("Manifest root must be a JSON object.")
            if int(manifest.get("schema_version") or 0) != 1:
                raise ValueError(f"Unsupported manifest schema_version: {manifest.get('schema_version')!r}")

            ok, sig_msg = verify_manifest_signature(manifest, public_key_hex)
            if not ok:
                raise ValueError(f"Security rejection: {sig_msg}")
            return manifest, src, sig_msg
        except Exception as exc:
            errors.append(f"[{src.name}] {exc}")

    raise RuntimeError("All update sources failed:\n" + "\n".join(errors))


def plan_update(
    root: Path,
    current_version: str,
    manifest: dict[str, Any],
    source_used: UpdateSource,
    signature_info: str,
    *,
    base_runtime_version: str = BASE_RUNTIME_VERSION,
) -> UpdatePlan:
    """Compute exact two-tier incremental update plan against local client files."""
    target_ver = str(manifest.get("version") or "").strip()
    if not target_ver or parse_semver(target_ver) == (0, 0, 0):
        raise ValueError(f"Manifest has invalid version: {target_ver!r}")
    target_tag = str(manifest.get("tag") or f"v{target_ver}").strip()
    release_date = str(manifest.get("release_date") or "").strip()
    min_base = str(manifest.get("min_base_version") or base_runtime_version).strip()
    full_url = str(manifest.get("full_package_url") or RELEASES_PAGE_URL).strip()
    try:
        full_url = validate_update_url(full_url)
    except ValueError:
        full_url = RELEASES_PAGE_URL

    cur_t = parse_semver(current_version)
    tgt_t = parse_semver(target_ver)
    is_newer = tgt_t > cur_t
    is_downgrade = tgt_t < cur_t
    requires_full = parse_semver(min_base) > parse_semver(base_runtime_version)

    # Tier A: Core Bundle
    core_obj = manifest.get("core_bundle") if isinstance(manifest.get("core_bundle"), dict) else {}
    core_asset = str(core_obj.get("asset") or "").strip()
    core_tag = str(core_obj.get("tag") or target_tag).strip()
    core_size = int(core_obj.get("size") or 0)
    core_sha = str(core_obj.get("sha256") or "").strip().lower()
    managed_map = core_obj.get("managed_files") if isinstance(core_obj.get("managed_files"), dict) else {}

    core_changed_count = 0
    if managed_map:
        for rel_raw, exp_sha in managed_map.items():
            rel = validate_managed_rel_path(str(rel_raw))
            local_p = root / Path(rel)
            if not local_p.is_file():
                core_changed_count += 1
            else:
                if sha256_file(local_p).lower() != str(exp_sha or "").strip().lower():
                    core_changed_count += 1
    else:
        core_changed_count = 1 if (core_asset and is_newer) else 0

    download_core = bool(core_asset and core_sha and (core_changed_count > 0))

    # Tier B: Large Files (ONNX models, GPGX/SDL2 DLLs) — SHA-256 diffed!
    dl_large: list[LargeFileEntry] = []
    skip_large: list[LargeFileEntry] = []
    seen_large_paths: set[str] = set()
    for raw_item in (manifest.get("large_files") or []):
        if not isinstance(raw_item, dict):
            continue
        rel = validate_managed_rel_path(str(raw_item.get("path") or ""))
        if rel.lower() in seen_large_paths:
            continue
        seen_large_paths.add(rel.lower())
        entry = LargeFileEntry(
            path=rel,
            asset=str(raw_item.get("asset") or Path(rel).name).strip(),
            tag=str(raw_item.get("tag") or target_tag).strip(),
            size=max(0, int(raw_item.get("size") or 0)),
            sha256=str(raw_item.get("sha256") or "").strip().lower(),
        )
        if not entry.asset or len(entry.sha256) != 64:
            raise ValueError(f"Malformed large_files entry for {rel}")
        local_p = root / Path(rel)
        if local_p.is_file() and (entry.size == 0 or local_p.stat().st_size == entry.size):
            if sha256_file(local_p).lower() == entry.sha256:
                skip_large.append(entry)
                continue
        dl_large.append(entry)

    # Validated removals (strictly managed files only)
    removals: list[str] = []
    for raw_rm in (manifest.get("removals") or []):
        rel_rm = validate_managed_rel_path(str(raw_rm))
        if (root / Path(rel_rm)).is_file():
            removals.append(rel_rm)

    def _norm_notes(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        if isinstance(val, str) and val.strip():
            return [line.strip() for line in val.splitlines() if line.strip()]
        return []

    return UpdatePlan(
        current_version=current_version,
        target_version=target_ver,
        target_tag=target_tag,
        release_date=release_date,
        min_base_version=min_base,
        full_package_url=full_url,
        is_newer=is_newer,
        is_downgrade=is_downgrade,
        requires_full_package=requires_full,
        signature_info=signature_info,
        source_used=source_used,
        manifest=manifest,
        changelog_zh=_norm_notes(manifest.get("changelog_zh")),
        changelog_en=_norm_notes(manifest.get("changelog_en")),
        download_core=download_core,
        core_asset=core_asset,
        core_tag=core_tag,
        core_size=core_size,
        core_sha256=core_sha,
        core_changed_count=core_changed_count,
        download_large_files=dl_large,
        skipped_large_files=skip_large,
        removals=removals,
    )


def _download_single_url_resumable(
    url: str,
    part_path: Path,
    expected_size: int,
    *,
    timeout: int = DOWNLOAD_TIMEOUT_SEC,
    on_chunk: Callable[[int], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Download `url` to `part_path` with HTTP Range resume support."""
    validate_update_url(url)
    part_path.parent.mkdir(parents=True, exist_ok=True)
    ctx = _ssl_context()

    existing = part_path.stat().st_size if part_path.exists() else 0
    if expected_size > 0 and existing > expected_size:
        part_path.unlink(missing_ok=True)
        existing = 0
    if expected_size > 0 and existing == expected_size:
        if on_chunk is not None:
            on_chunk(existing)
        return

    for attempt in range(2):
        if cancel_event is not None and cancel_event.is_set():
            raise UpdateCancelledError("Download cancelled by user.")

        headers = {"User-Agent": USER_AGENT}
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"

        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                status = getattr(resp, "status", 200)
                if existing > 0 and status == 206:
                    cr = str(resp.headers.get("Content-Range") or "")
                    if not cr.startswith(f"bytes {existing}-"):
                        # Server returned unexpected range; restart from byte 0
                        existing = 0
                        part_path.unlink(missing_ok=True)
                        continue
                    mode = "ab"
                    if on_chunk is not None:
                        on_chunk(existing)
                else:
                    # Server ignored Range or fresh download
                    if existing > 0:
                        existing = 0
                    mode = "wb"

                written = existing
                with part_path.open(mode) as out_f:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise UpdateCancelledError("Download cancelled by user.")
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > MAX_SINGLE_ASSET_BYTES:
                            raise ValueError("Downloaded asset exceeds 256 MB safety limit.")
                        if expected_size > 0 and written > expected_size:
                            raise ValueError(
                                f"Downloaded stream exceeded expected size ({written} > {expected_size})."
                            )
                        out_f.write(chunk)
                        if on_chunk is not None:
                            on_chunk(len(chunk))
            return
        except urllib.error.HTTPError as he:
            if he.code == 416 and existing > 0 and attempt == 0:
                part_path.unlink(missing_ok=True)
                existing = 0
                continue
            raise


def download_asset_with_failover(
    sources: list[UpdateSource],
    tag: str,
    asset_name: str,
    expected_sha256: str,
    expected_size: int,
    dest_path: Path,
    *,
    on_progress: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> UpdateSource:
    """Download an asset across `sources` with resume + SHA-256 verification + failover.

    `on_progress(delta_bytes_for_this_file, active_source_name)` is called incrementally;
    if a file fails over to another source and restarts, `on_progress` receives negative delta
    so callers keep accurate aggregate progress.
    """
    exp_sha = expected_sha256.strip().lower()
    if dest_path.is_file():
        if (expected_size == 0 or dest_path.stat().st_size == expected_size) and sha256_file(dest_path).lower() == exp_sha:
            if on_progress is not None:
                on_progress(dest_path.stat().st_size, "Local Cache")
            return sources[0]
        dest_path.unlink(missing_ok=True)

    part_path = dest_path.with_name(dest_path.name + ".part")
    if part_path.is_file() and expected_size > 0 and part_path.stat().st_size == expected_size:
        if sha256_file(part_path).lower() == exp_sha:
            os.replace(part_path, dest_path)
            if on_progress is not None:
                on_progress(expected_size, "Local Cache")
            return sources[0]
        part_path.unlink(missing_ok=True)
    errors: list[str] = []

    for src in sources:
        for url in src.asset_urls(tag, asset_name):
            if cancel_event is not None and cancel_event.is_set():
                raise UpdateCancelledError("Download cancelled by user.")
            reported_bytes = 0

            def _chunk_cb(n: int) -> None:
                nonlocal reported_bytes
                reported_bytes += n
                if on_progress is not None:
                    on_progress(n, src.name)

            try:
                _download_single_url_resumable(
                    url,
                    part_path,
                    expected_size,
                    on_chunk=_chunk_cb,
                    cancel_event=cancel_event,
                )
                actual_size = part_path.stat().st_size
                if expected_size > 0 and actual_size != expected_size:
                    raise ValueError(f"Size mismatch ({actual_size} != {expected_size})")
                actual_sha = sha256_file(part_path).lower()
                if actual_sha != exp_sha:
                    raise ValueError(f"SHA-256 mismatch ({actual_sha[:12]} != {exp_sha[:12]})")
                os.replace(part_path, dest_path)
                return src
            except UpdateCancelledError:
                raise
            except Exception as exc:
                # Roll back progress counter if we retry another mirror; delete corrupt .part on hash/size mismatch
                if reported_bytes > 0 and on_progress is not None:
                    on_progress(-reported_bytes, src.name)
                if "SHA-256" in str(exc) or "Size mismatch" in str(exc) or "exceeded" in str(exc):
                    part_path.unlink(missing_ok=True)
                errors.append(f"[{src.name}] {url}: {exc}")

    raise RuntimeError(f"Failed to download {asset_name}:\n" + "\n".join(errors))


# ---- Atomic Staged Apply & Automatic Rollback -------------------------------

def _check_dll_write_locks(root: Path, rel_paths: list[str]) -> list[str]:
    """Probe target DLL files to detect whether a running battle process locks them."""
    locked: list[str] = []
    for rel in rel_paths:
        if not rel.lower().endswith(".dll"):
            continue
        p = root / Path(rel)
        if not p.is_file():
            continue
        try:
            with p.open("r+b"):
                pass
        except OSError:
            locked.append(rel)
    return locked


def _extract_and_verify_core_zip(
    zip_path: Path,
    extract_dir: Path,
    managed_hashes: dict[str, str] | None = None,
) -> dict[str, Path]:
    """Safely extract `core_patch.zip`, validating every path, ROM signature & hash."""
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)
    extracted: dict[str, Path] = {}
    exp_map = {normalize_rel_path(k): str(v).strip().lower() for k, v in (managed_hashes or {}).items()}

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            # Reject symlinks inside zip (Unix mode 0o120000)
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError(f"Symlink entry rejected in update zip: {info.filename!r}")
            rel = validate_managed_rel_path(info.filename)
            if info.file_size > MAX_SINGLE_ASSET_BYTES:
                raise ValueError(f"Entry too large in core zip: {rel}")

            out_path = (extract_dir / Path(rel)).resolve()
            if not str(out_path).startswith(str(extract_dir.resolve())):
                raise ValueError(f"Zip-Slip path escape rejected: {info.filename!r}")
            out_path.parent.mkdir(parents=True, exist_ok=True)

            h = hashlib.sha256()
            head = bytearray()
            total = 0
            with zf.open(info, "r") as src_f, out_path.open("wb") as dst_f:
                while True:
                    buf = src_f.read(65536)
                    if not buf:
                        break
                    if len(head) < 1024:
                        head.extend(buf[: 1024 - len(head)])
                    total += len(buf)
                    h.update(buf)
                    dst_f.write(buf)

            if looks_like_md_rom_bytes(bytes(head), total):
                raise ValueError(f"Compliance block: Mega Drive ROM binary detected in update ({rel})!")

            if rel.lower().endswith(".md") and total > 1024 * 1024:
                raise ValueError(f"Unexpected oversized .md file rejected: {rel}")

            if exp_map and rel in exp_map:
                got_sha = h.hexdigest().lower()
                if got_sha != exp_map[rel]:
                    raise ValueError(f"Core file hash mismatch for {rel}: {got_sha[:12]} != {exp_map[rel][:12]}")

            extracted[rel] = out_path

    return extracted


def _clear_stale_pycache(
    root: Path,
    dirs: tuple[str, ...] = ("scripts", "core", "character_studio", "hd_studio", "stage_studio", "online_server"),
) -> None:
    for dname in dirs:
        base = root / dname
        if not base.is_dir():
            continue
        for pyc_dir in base.rglob("__pycache__"):
            if pyc_dir.is_dir():
                shutil.rmtree(pyc_dir, ignore_errors=True)


def _prune_old_backups(backup_root: Path, keep: int = 1) -> None:
    if not backup_root.is_dir():
        return
    dirs = sorted(
        [p for p in backup_root.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in dirs[keep:]:
        shutil.rmtree(old, ignore_errors=True)


def download_and_apply_update(
    root: Path,
    plan: UpdatePlan,
    sources: list[UpdateSource],
    *,
    allow_dev_overwrite: bool = False,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_event: threading.Event | None = None,
    _inject_apply_error_after: int | None = None,
) -> dict[str, Any]:
    """Download all needed delta files, verify integrity, apply atomically with auto-rollback.

    Returns summary dict `{"version": ..., "updated_files": ..., "removed_files": ..., "backup_dir": ...}`.
    """
    if plan.is_downgrade:
        raise RuntimeError(
            f"Anti-downgrade protection: target v{plan.target_version} is older than current v{plan.current_version}."
        )
    if plan.requires_full_package:
        raise RuntimeError(
            f"Base runtime v{plan.min_base_version} is required (current base v{BASE_RUNTIME_VERSION}). "
            "Please download the new full portable package."
        )
    if is_dev_workspace(root) and not allow_dev_overwrite:
        raise RuntimeError(
            "Dev workspace protection: refusing to overwrite a local source checkout (.git / yyh+release_build)."
        )

    staging_dir = root / "_update_staging" / f"v{plan.target_version}"
    staging_dir.mkdir(parents=True, exist_ok=True)
    total_bytes = max(1, plan.total_download_bytes)
    done_bytes = 0
    t_start = time.monotonic()
    ema_speed = 0.0
    last_t = t_start
    last_b = 0

    def _emit(stage: str, file_label: str = "", src_name: str = "") -> None:
        nonlocal ema_speed, last_t, last_b
        now = time.monotonic()
        dt = now - last_t
        if dt >= 0.2:
            inst = max(0.0, (done_bytes - last_b) / dt)
            ema_speed = inst if ema_speed <= 0.0 else (0.35 * inst + 0.65 * ema_speed)
            last_t = now
            last_b = done_bytes
        if on_progress is not None:
            on_progress({
                "stage": stage,
                "done_bytes": max(0, min(done_bytes, total_bytes)),
                "total_bytes": total_bytes,
                "speed_bps": ema_speed,
                "file_label": file_label,
                "source_name": src_name,
            })

    # Prioritize the source that served the manifest, then any signed manifest mirrors, then remaining sources
    effective_sources: list[UpdateSource] = []
    seen_urls: set[str] = set()

    def _add_src(src: UpdateSource) -> None:
        key = src.manifest_url().lower()
        if key not in seen_urls:
            seen_urls.add(key)
            effective_sources.append(src)

    _add_src(plan.source_used)
    manifest_mirrors = plan.manifest.get("mirrors") if isinstance(plan.manifest.get("mirrors"), list) else []
    for m_src in build_source_chain(
        {},
        default_r2_url="",
        github_repo="",
        manifest_mirrors=manifest_mirrors,
    ):
        _add_src(m_src)
    for s in sources:
        _add_src(s)

    # ---- Phase 1: Download & verify all required assets into _update_staging ----
    staged_core_zip: Path | None = None
    if plan.download_core:
        staged_core_zip = staging_dir / plan.core_asset
        _emit("downloading", plan.core_asset, effective_sources[0].name)

        def _core_prog(delta: int, sname: str) -> None:
            nonlocal done_bytes
            done_bytes = max(0, done_bytes + delta)
            _emit("downloading", plan.core_asset, sname)

        download_asset_with_failover(
            effective_sources,
            plan.core_tag,
            plan.core_asset,
            plan.core_sha256,
            plan.core_size,
            staged_core_zip,
            on_progress=_core_prog,
            cancel_event=cancel_event,
        )

    staged_large: dict[str, Path] = {}
    for lf in plan.download_large_files:
        safe_fname = f"large_{lf.sha256[:12]}_{Path(lf.asset).name}"
        dst = staging_dir / safe_fname
        _emit("downloading", lf.path, effective_sources[0].name)

        def _lf_prog(delta: int, sname: str, _lbl: str = lf.path) -> None:
            nonlocal done_bytes
            done_bytes = max(0, done_bytes + delta)
            _emit("downloading", _lbl, sname)

        download_asset_with_failover(
            effective_sources,
            lf.tag,
            lf.asset,
            lf.sha256,
            lf.size,
            dst,
            on_progress=_lf_prog,
            cancel_event=cancel_event,
        )
        # Compliance ROM header scan on downloaded large files as well
        with dst.open("rb") as f_chk:
            if looks_like_md_rom_bytes(f_chk.read(1024), dst.stat().st_size):
                dst.unlink(missing_ok=True)
                raise ValueError(f"Compliance block: ROM binary detected in {lf.path}!")
        staged_large[lf.path] = dst

    # ---- Phase 2: Extract & verify core bundle before touching live files ----
    _emit("verifying", "Extracting & verifying files...", "")
    file_map: dict[str, Path] = {}
    if staged_core_zip is not None:
        core_obj = plan.manifest.get("core_bundle") or {}
        managed_hashes = core_obj.get("managed_files") if isinstance(core_obj, dict) else None
        extracted = _extract_and_verify_core_zip(
            staged_core_zip,
            staging_dir / "extracted_core",
            managed_hashes=managed_hashes if isinstance(managed_hashes, dict) else None,
        )
        file_map.update(extracted)

    for rel, path in staged_large.items():
        file_map[validate_managed_rel_path(rel)] = path

    validated_removals = [validate_managed_rel_path(r) for r in plan.removals]

    # Pre-flight Windows DLL write lock probe
    locked_dlls = _check_dll_write_locks(root, list(file_map.keys()) + validated_removals)
    if locked_dlls:
        raise PermissionError(
            "Files are currently locked by a running battle or emulator window: "
            + ", ".join(locked_dlls)
        )

    # ---- Phase 3: Backup existing files + Atomic apply with automatic rollback ----
    _emit("applying", "Backing up & applying update...", "")
    backup_root = root / "_update_backup"
    backup_dir = backup_root / f"v{plan.current_version}_{int(time.time())}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    backed_up_rel: list[str] = []
    created_new_rel: list[str] = []
    applied_count = 0

    try:
        # Step 3a: Back up every existing file that will be overwritten or removed
        targets_to_backup = set(file_map.keys()) | set(validated_removals)
        for rel in sorted(targets_to_backup):
            live_p = root / Path(rel)
            if live_p.is_file():
                bkp_p = backup_dir / Path(rel)
                bkp_p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(live_p, bkp_p)
                backed_up_rel.append(rel)

        # Step 3b: Apply every staged file via sibling temp + os.replace
        for idx, (rel, src_p) in enumerate(sorted(file_map.items())):
            if _inject_apply_error_after is not None and idx >= _inject_apply_error_after:
                raise OSError("Injected I/O error for rollback verification test.")
            live_p = root / Path(rel)
            existed = live_p.is_file()
            live_p.parent.mkdir(parents=True, exist_ok=True)
            tmp_p = live_p.with_name(f".{live_p.name}.yyh_upd_tmp")
            shutil.copy2(src_p, tmp_p)
            os.replace(tmp_p, live_p)
            if not existed:
                created_new_rel.append(rel)
            applied_count += 1

        # Step 3c: Remove deprecated managed files
        removed_count = 0
        for rel in validated_removals:
            live_p = root / Path(rel)
            if live_p.is_file():
                live_p.unlink()
                removed_count += 1
    except Exception as apply_exc:
        # AUTOMATIC ROLLBACK! Restore every backed-up file and remove newly created files
        for rel in created_new_rel:
            try:
                (root / Path(rel)).unlink(missing_ok=True)
            except Exception:
                pass
        for rel in backed_up_rel:
            try:
                bkp_p = backup_dir / Path(rel)
                live_p = root / Path(rel)
                if bkp_p.is_file():
                    live_p.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(bkp_p, live_p)
            except Exception:
                pass
        raise RuntimeError(f"Update apply failed and was safely rolled back: {apply_exc}") from apply_exc

    # ---- Phase 4: Clean caches & staging ----
    _clear_stale_pycache(root)
    shutil.rmtree(staging_dir, ignore_errors=True)
    # Remove empty parent _update_staging if clean
    try:
        stg_parent = root / "_update_staging"
        if stg_parent.is_dir() and not any(stg_parent.iterdir()):
            stg_parent.rmdir()
    except Exception:
        pass
    _prune_old_backups(backup_root, keep=1)
    _emit("done", f"v{plan.target_version}", "")

    return {
        "version": plan.target_version,
        "updated_files": applied_count,
        "removed_files": removed_count,
        "backup_dir": str(backup_dir),
    }


def spawn_restarted_launcher(root: Path, lang: str, old_pid: int) -> None:
    """Spawn a fresh launcher instance (pure Python, zero custom .exe) after releasing mutex."""
    launcher_py = root / "scripts" / "play_vs_ai.py"
    py_exe = Path(sys.executable)
    # Prefer pythonw.exe on Windows to avoid flashing a console window
    if sys.platform == "win32" and py_exe.name.lower() == "python.exe":
        cand = py_exe.with_name("pythonw.exe")
        if cand.is_file():
            py_exe = cand
    cmd = [
        str(py_exe),
        str(launcher_py),
        "--lang",
        ("en" if lang == "en" else "zh"),
        "--post-update-wait",
        str(int(old_pid)),
    ]
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
    subprocess.Popen(
        cmd,
        cwd=str(root),
        close_fds=True,
        creationflags=creationflags,
    )


def spawn_restarted_electron_launcher(root: Path, old_pid: int, lang: str = "zh") -> None:
    """Spawn a detached helper that waits for the old Electron PID to exit, then relaunches Electron 3.0."""
    elec_exe = root / "electron_client" / "node_modules" / "electron" / "dist" / "electron.exe"
    elec_app = root / "electron_client"
    if not elec_exe.is_file():
        spawn_restarted_launcher(root, lang=lang, old_pid=old_pid)
        return
    py_exe = Path(sys.executable)
    if sys.platform == "win32" and py_exe.name.lower() == "python.exe":
        cand = py_exe.with_name("pythonw.exe")
        if cand.is_file():
            py_exe = cand
    helper_code = (
        "import ctypes, os, subprocess, sys, time; "
        "pid = int(sys.argv[1]); exe = sys.argv[2]; app = sys.argv[3]; "
        "extra = sys.argv[4:]; "
        "k32 = ctypes.windll.kernel32 if sys.platform == 'win32' else None; "
        "t0 = time.monotonic()\n"
        "while pid > 0 and time.monotonic() - t0 < 15.0:\n"
        "    alive = False\n"
        "    if k32:\n"
        "        h = k32.OpenProcess(0x1000, False, pid)\n"
        "        if h:\n"
        "            code = ctypes.c_ulong(0)\n"
        "            alive = bool(k32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259)\n"
        "            k32.CloseHandle(h)\n"
        "    if not alive:\n"
        "        break\n"
        "    time.sleep(0.2)\n"
        "time.sleep(0.35)\n"
        "flags = 0x00000008 | 0x00000200 if sys.platform == 'win32' else 0\n"
        "subprocess.Popen([exe, app, *extra], cwd=app, close_fds=True, creationflags=flags)\n"
    )
    extra_args = ["--lang", "en"] if lang == "en" else []
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
    subprocess.Popen(
        [str(py_exe), "-c", helper_code, str(int(old_pid)), str(elec_exe), str(elec_app), *extra_args],
        cwd=str(root),
        close_fds=True,
        creationflags=creationflags,
    )


# ---- Bilingual Tkinter Online Update Dialog ---------------------------------

def open_update_dialog(
    parent: Any,
    *,
    root_dir: Path,
    current_version: str,
    lang: str,
    update_settings: dict[str, Any],
    on_save_update_settings: Callable[[dict[str, Any]], None],
    is_busy_cb: Callable[[], bool],
    on_restart_after_update: Callable[[str], None],
    cached_plan: UpdatePlan | None = None,
    on_plan_updated: Callable[[UpdatePlan | None], None] | None = None,
    apply_icon_cb: Callable[[Any], None] | None = None,
    public_key_hex: str = DEFAULT_PUBLIC_KEY_HEX,
    default_r2_url: str = DEFAULT_R2_BASE_URL,
) -> Any:
    """Open the bilingual dark-theme Online Update & Release Notes dialog."""
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import messagebox, ttk
    import webbrowser

    is_en = (lang == "en")
    BG = "#0e1420"
    HDR_BG = "#141d2f"
    CARD = "#162033"
    CARD2 = "#1f2c44"
    BORDER = "#2a3956"
    FG = "#eef3ff"
    MUTED = "#94a3b8"
    ACCENT = "#2563eb"
    ACCENT_HI = "#60a5fa"
    GOLD = "#f59e0b"
    GREEN = "#22c55e"
    GREEN_BG = "#102a22"
    GREEN_BD = "#1f6f50"
    YELLOW_BG = "#2e2411"
    YELLOW_BD = "#a16207"
    RED = "#ef4444"
    RED_BG = "#33161e"
    RED_BD = "#991b1b"

    dlg = tk.Toplevel(parent)
    dlg.title("Online Update Center" if is_en else "客户端在线更新中心")
    dlg.configure(bg=BG)
    dlg.transient(parent)
    dlg.grab_set()
    dlg.resizable(True, True)
    if apply_icon_cb is not None:
        dlg.after(15, lambda: apply_icon_cb(dlg))

    fam = "Segoe UI" if is_en else "Microsoft YaHei UI"
    f_title = tkfont.Font(root=dlg, family=fam, size=12, weight="bold")
    f_bold = tkfont.Font(root=dlg, family=fam, size=9, weight="bold")
    f_body = tkfont.Font(root=dlg, family=fam, size=9)
    f_small = tkfont.Font(root=dlg, family=fam, size=8)

    state: dict[str, Any] = {
        "plan": cached_plan,
        "busy": False,
        "cancel_event": threading.Event(),
        "settings": normalize_update_settings(update_settings),
    }
    dev_mode = is_dev_workspace(root_dir)

    # Header
    hdr = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=12)
    hdr.pack(fill="x", side="top")
    tk.Label(
        hdr,
        text=("⬆ Online Update Center" if is_en else "⬆ 客户端在线更新中心"),
        font=f_title,
        bg=HDR_BG,
        fg=FG,
    ).pack(side="left")

    ver_pill = tk.Label(
        hdr,
        text=(f"Current v{current_version}" if is_en else f"当前版本 v{current_version}"),
        font=f_small,
        bg="#1b2d4b",
        fg=ACCENT_HI,
        padx=8,
        pady=3,
        highlightbackground=BORDER,
        highlightthickness=1,
    )
    ver_pill.pack(side="right")

    if dev_mode:
        tk.Label(
            hdr,
            text=("DEV CHECKOUT (Read-Only)" if is_en else "开发工作区（防误覆盖保护）"),
            font=f_small,
            bg=YELLOW_BG,
            fg=GOLD,
            padx=8,
            pady=3,
            highlightbackground=YELLOW_BD,
            highlightthickness=1,
        ).pack(side="right", padx=(0, 8))

    # Body container
    body = tk.Frame(dlg, bg=BG, padx=16, pady=12)
    body.pack(fill="both", expand=True)

    # Status Banner Card
    banner_frame = tk.Frame(body, bg=CARD, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
    banner_frame.pack(fill="x", pady=(0, 10))

    banner_title_var = tk.StringVar(
        value=("Checking update sources..." if is_en else "正在检查更新源...")
    )
    banner_sub_var = tk.StringVar(value="")
    banner_title_lbl = tk.Label(
        banner_frame, textvariable=banner_title_var, font=f_bold, bg=CARD, fg=FG, anchor="w", justify="left"
    )
    banner_title_lbl.pack(fill="x")
    banner_sub_lbl = tk.Label(
        banner_frame, textvariable=banner_sub_var, font=f_small, bg=CARD, fg=MUTED, anchor="w", justify="left", wraplength=580
    )
    banner_sub_lbl.pack(fill="x", pady=(3, 0))

    # Changelog Box
    tk.Label(
        body,
        text=("Release Notes & Delta Summary" if is_en else "更新内容与增量下载清单"),
        font=f_bold,
        bg=BG,
        fg=ACCENT_HI,
        anchor="w",
    ).pack(fill="x", pady=(0, 4))

    notes_wrap = tk.Frame(body, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
    notes_wrap.pack(fill="both", expand=True, pady=(0, 10))
    notes_txt = tk.Text(
        notes_wrap,
        height=10,
        wrap="word",
        bg=CARD,
        fg=FG,
        font=f_body,
        bd=0,
        padx=10,
        pady=8,
        insertbackground=FG,
        highlightthickness=0,
    )
    notes_scroll = ttk.Scrollbar(notes_wrap, orient="vertical", command=notes_txt.yview)
    notes_txt.configure(yscrollcommand=notes_scroll.set)
    notes_scroll.pack(side="right", fill="y")
    notes_txt.pack(side="left", fill="both", expand=True)
    notes_txt.configure(state="disabled")

    # Progress Bar Section
    prog_frame = tk.Frame(body, bg=CARD2, padx=10, pady=8, highlightbackground=BORDER, highlightthickness=1)
    prog_frame.pack(fill="x", pady=(0, 10))
    prog_var = tk.DoubleVar(value=0.0)
    prog_label_var = tk.StringVar(value=("Ready" if is_en else "就绪"))
    tk.Label(
        prog_frame, textvariable=prog_label_var, font=f_small, bg=CARD2, fg=FG, anchor="w"
    ).pack(fill="x", pady=(0, 4))
    prog_bar = ttk.Progressbar(prog_frame, orient="horizontal", mode="determinate", maximum=100.0, variable=prog_var)
    prog_bar.pack(fill="x")

    # Source & Auto-Check Settings Card
    cfg_frame = tk.Frame(body, bg=CARD, padx=10, pady=8, highlightbackground=BORDER, highlightthickness=1)
    cfg_frame.pack(fill="x", pady=(0, 4))

    auto_chk_var = tk.BooleanVar(value=bool(state["settings"].get("auto_check", True)))
    mirror_var = tk.StringVar(value=str(state["settings"].get("custom_mirror_url") or ""))

    top_cfg = tk.Frame(cfg_frame, bg=CARD)
    top_cfg.pack(fill="x")
    tk.Checkbutton(
        top_cfg,
        text=("Auto-check on startup (silent)" if is_en else "启动时后台静默检查更新"),
        variable=auto_chk_var,
        font=f_small,
        bg=CARD,
        fg=FG,
        selectcolor=CARD2,
        activebackground=CARD,
        activeforeground=FG,
        cursor="hand2",
        command=lambda: _persist_cfg(),
    ).pack(side="left")

    src_chain_lbl_var = tk.StringVar(value="")
    tk.Label(
        top_cfg, textvariable=src_chain_lbl_var, font=f_small, bg=CARD, fg=MUTED, anchor="e"
    ).pack(side="right")

    mirror_row = tk.Frame(cfg_frame, bg=CARD)
    mirror_row.pack(fill="x", pady=(6, 0))
    tk.Label(
        mirror_row,
        text=("Custom Mirror URL (optional):" if is_en else "自定义镜像/R2 地址（可选）："),
        font=f_small,
        bg=CARD,
        fg=MUTED,
    ).pack(side="left", padx=(0, 6))
    mirror_entry = tk.Entry(
        mirror_row,
        textvariable=mirror_var,
        font=f_small,
        bg=CARD2,
        fg=FG,
        insertbackground=FG,
        relief="flat",
        highlightbackground=BORDER,
        highlightthickness=1,
    )
    mirror_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

    # Footer Buttons
    foot = tk.Frame(dlg, bg=HDR_BG, padx=16, pady=10)
    foot.pack(fill="x", side="bottom")

    btn_recheck = tk.Button(
        foot,
        text=("🔄 Check Now" if is_en else "🔄 重新检查"),
        font=f_small,
        bg="#243452",
        fg=FG,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=10,
        pady=5,
        cursor="hand2",
    )
    btn_recheck.pack(side="left")

    btn_manual = tk.Button(
        foot,
        text=("🌐 Manual Download" if is_en else "🌐 手动下载完整包"),
        font=f_small,
        bg="#243452",
        fg=FG,
        activebackground=ACCENT,
        activeforeground="white",
        relief="flat",
        padx=10,
        pady=5,
        cursor="hand2",
    )
    btn_manual.pack(side="left", padx=(8, 0))

    btn_skip = tk.Button(
        foot,
        text=("Skip Version" if is_en else "忽略此版本"),
        font=f_small,
        bg="#2d3b54",
        fg=MUTED,
        relief="flat",
        padx=10,
        pady=5,
        cursor="hand2",
    )
    btn_skip.pack(side="left", padx=(8, 0))

    btn_close = tk.Button(
        foot,
        text=("Close" if is_en else "关闭"),
        font=f_small,
        bg="#2d3b54",
        fg=FG,
        relief="flat",
        padx=12,
        pady=5,
        cursor="hand2",
    )
    btn_close.pack(side="right")

    btn_action = tk.Button(
        foot,
        text=("⬆ Update & Restart" if is_en else "⬆ 立即更新并重启"),
        font=f_bold,
        bg=ACCENT,
        fg="white",
        activebackground="#1d4ed8",
        activeforeground="white",
        relief="flat",
        padx=14,
        pady=5,
        cursor="hand2",
        state="disabled",
    )
    btn_action.pack(side="right", padx=(0, 8))

    def _set_notes(lines: list[str]) -> None:
        notes_txt.configure(state="normal")
        notes_txt.delete("1.0", "end")
        notes_txt.insert("1.0", "\n".join(lines))
        notes_txt.configure(state="disabled")

    def _set_banner(bg: str, bd: str, title: str, sub: str, title_fg: str = FG) -> None:
        banner_frame.configure(bg=bg, highlightbackground=bd)
        banner_title_lbl.configure(bg=bg, fg=title_fg)
        banner_sub_lbl.configure(bg=bg)
        banner_title_var.set(title)
        banner_sub_var.set(sub)

    def _refresh_source_summary() -> list[UpdateSource]:
        srcs = build_source_chain(
            state["settings"],
            default_r2_url=default_r2_url,
            github_repo=GITHUB_REPO,
        )
        names = " → ".join(s.name for s in srcs)
        src_chain_lbl_var.set(("Sources: " if is_en else "更新链路：") + names)
        return srcs

    def _persist_cfg() -> None:
        state["settings"]["auto_check"] = bool(auto_chk_var.get())
        raw_m = mirror_var.get().strip()
        if raw_m:
            try:
                raw_m = validate_update_url(raw_m)
            except ValueError as exc:
                messagebox.showwarning(
                    ("Invalid Mirror URL" if is_en else "镜像地址格式无效"),
                    str(exc),
                    parent=dlg,
                )
                return
        state["settings"]["custom_mirror_url"] = raw_m
        on_save_update_settings(dict(state["settings"]))
        _refresh_source_summary()

    def _render_plan(plan: UpdatePlan) -> None:
        state["plan"] = plan
        if on_plan_updated is not None:
            on_plan_updated(plan)

        # Persist signed mirrors learned from manifest for future resilience
        signed_mirrors = plan.manifest.get("mirrors")
        if isinstance(signed_mirrors, list) and signed_mirrors:
            norm_m = normalize_update_settings({"learned_mirrors": signed_mirrors})["learned_mirrors"]
            if norm_m != state["settings"].get("learned_mirrors"):
                state["settings"]["learned_mirrors"] = norm_m
                on_save_update_settings(dict(state["settings"]))
                _refresh_source_summary()

        notes = plan.changelog_en if is_en else plan.changelog_zh
        if not notes:
            notes = plan.changelog_zh or plan.changelog_en or [
                ("No release notes provided." if is_en else "（本次发布未附详细更新日志）")
            ]

        lines: list[str] = []
        if plan.release_date:
            lines.append(
                f"{'Release' if is_en else '发布版本'}: v{plan.target_version} ({plan.release_date})  |  🔒 {plan.signature_info}"
            )
            lines.append("-" * 62)
        for item in notes:
            lines.append(item if item.startswith(("•", "-", "*", "1.", "2.", "3.")) else f"• {item}")

        lines.append("")
        lines.append("-" * 62)
        if plan.is_newer and not plan.requires_full_package:
            dl_mb = format_bytes(plan.total_download_bytes)
            saved_mb = format_bytes(plan.saved_bytes)
            if is_en:
                lines.append(f"Delta Download Plan: {dl_mb} total (skipped {len(plan.skipped_large_files)} unchanged large files, saving {saved_mb})")
                if plan.download_core:
                    lines.append(f"  + Core patch ({plan.core_asset}): {format_bytes(plan.core_size)} ({plan.core_changed_count} changed files)")
                for lf in plan.download_large_files:
                    lines.append(f"  + Large file ({lf.path}): {format_bytes(lf.size)}")
                for sk in plan.skipped_large_files:
                    lines.append(f"  = Unchanged (skipped): {sk.path} ({format_bytes(sk.size)})")
                lines.append("Protected user data (never touched): user_settings.json, roms/, replays/, captures/, hd_packs/, char_mods/, character_studio/projects/")
            else:
                lines.append(f"智能增量下载方案：本次仅需下载 {dl_mb}（已跳过 {len(plan.skipped_large_files)} 个未变更大文件，节省 {saved_mb} 流量）")
                if plan.download_core:
                    lines.append(f"  + 核心热更包 ({plan.core_asset})：{format_bytes(plan.core_size)}（涉及 {plan.core_changed_count} 个受管文件）")
                for lf in plan.download_large_files:
                    lines.append(f"  + 新增/变更大文件 ({lf.path})：{format_bytes(lf.size)}")
                for sk in plan.skipped_large_files:
                    lines.append(f"  = 本地一致已跳过：{sk.path}（{format_bytes(sk.size)}）")
                lines.append("用户数据绝对保护（绝不覆盖）：user_settings.json、roms/、replays/、captures/、hd_packs/、char_mods/、character_studio/projects/")

        _set_notes(lines)

        if plan.requires_full_package:
            _set_banner(
                YELLOW_BG,
                YELLOW_BD,
                (
                    f"New Version v{plan.target_version} Requires Full Portable Package"
                    if is_en
                    else f"发现新版本 v{plan.target_version}（需下载新版完整包）"
                ),
                (
                    f"This release upgrades the Python/Emulator base to v{plan.min_base_version} (current v{BASE_RUNTIME_VERSION}). "
                    "Please click [Manual Download] to get the new portable zip; your roms/ and replays/ can be copied right over."
                    if is_en
                    else f"该版本升级了底层运行库/模拟器底座至 v{plan.min_base_version}（当前底座 v{BASE_RUNTIME_VERSION}），无法热覆盖。"
                    "请点击左下角【手动下载完整包】获取新包，旧目录的 roms/ 与 replays/ 直接复制即可保留。"
                ),
                title_fg=GOLD,
            )
            btn_action.configure(state="disabled")
            btn_skip.configure(state="normal")
        elif plan.is_newer:
            _set_banner(
                GREEN_BG,
                GREEN_BD,
                (
                    f"Update Available: v{plan.current_version}  →  v{plan.target_version}"
                    if is_en
                    else f"发现可用更新：v{plan.current_version}  →  v{plan.target_version}"
                ),
                (
                    f"Verified via {plan.source_used.name} ({plan.signature_info}) · Download size: {format_bytes(plan.total_download_bytes)}"
                    if is_en
                    else f"来源：{plan.source_used.name}（🔒 {plan.signature_info}） · 本次增量需下载 {format_bytes(plan.total_download_bytes)}"
                ),
                title_fg=GREEN,
            )
            btn_action.configure(
                state="normal",
                text=("⬆ Update & Restart" if is_en else "⬆ 立即更新并重启"),
                bg=ACCENT,
            )
            btn_skip.configure(state="normal")
        else:
            _set_banner(
                GREEN_BG,
                GREEN_BD,
                (
                    f"You're Up to Date! (v{plan.current_version})"
                    if is_en
                    else f"当前已是最新版本！（v{plan.current_version}）"
                ),
                (
                    f"Latest published version: v{plan.target_version} via {plan.source_used.name} ({plan.signature_info})"
                    if is_en
                    else f"线上最新版本：v{plan.target_version} · 已通过 {plan.source_used.name} 核验（🔒 {plan.signature_info}）"
                ),
                title_fg=GREEN,
            )
            btn_action.configure(state="disabled")
            btn_skip.configure(state="disabled")

        prog_var.set(0.0)
        prog_label_var.set("Ready" if is_en else "就绪")

    def _run_check() -> None:
        if state["busy"]:
            return
        _persist_cfg()
        srcs = _refresh_source_summary()
        state["busy"] = True
        btn_recheck.configure(state="disabled")
        btn_action.configure(state="disabled")
        btn_skip.configure(state="disabled")
        _set_banner(
            CARD,
            BORDER,
            ("Checking update sources..." if is_en else "正在连接更新源并校验签名..."),
            (" → ".join(s.name for s in srcs)),
            title_fg=ACCENT_HI,
        )
        prog_bar.configure(mode="indeterminate")
        prog_bar.start(12)
        prog_label_var.set("Connecting..." if is_en else "正在获取最新清单...")

        def _worker() -> None:
            try:
                manifest, src_used, sig_info = fetch_verified_manifest(
                    srcs,
                    public_key_hex=public_key_hex,
                )
                plan = plan_update(root_dir, current_version, manifest, src_used, sig_info)
                state["settings"]["last_check_ts"] = time.time()

                def _ok() -> None:
                    if not dlg.winfo_exists():
                        return
                    prog_bar.stop()
                    prog_bar.configure(mode="determinate")
                    state["busy"] = False
                    btn_recheck.configure(state="normal")
                    on_save_update_settings(dict(state["settings"]))
                    _render_plan(plan)

                dlg.after(0, _ok)
            except Exception as exc:
                err_txt = str(exc)

                def _fail() -> None:
                    if not dlg.winfo_exists():
                        return
                    prog_bar.stop()
                    prog_bar.configure(mode="determinate")
                    prog_var.set(0.0)
                    state["busy"] = False
                    btn_recheck.configure(state="normal")
                    _set_banner(
                        RED_BG,
                        RED_BD,
                        ("Failed to Check Updates" if is_en else "检查更新失败"),
                        (
                            "Unable to fetch a signed update manifest from any source. You can configure a mirror below or open the Releases page manually."
                            if is_en
                            else "未能从任何更新源获取到有效签名清单。你可以在下方填写国内加速镜像，或点击「手动下载完整包」。"
                        ),
                        title_fg=RED,
                    )
                    _set_notes([err_txt])
                    prog_label_var.set("Check failed" if is_en else "检查失败")

                dlg.after(0, _fail)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_or_cancel_install() -> None:
        if state["busy"]:
            state["cancel_event"].set()
            prog_label_var.set("Cancelling..." if is_en else "正在取消下载...")
            return

        plan: UpdatePlan | None = state.get("plan")
        if plan is None or not plan.is_newer or plan.requires_full_package:
            return

        if dev_mode:
            messagebox.showwarning(
                ("Dev Workspace Protection" if is_en else "开发工作区保护"),
                (
                    "Detected local source checkout (.git / yyh + release_build).\n"
                    "In-place overwriting is disabled here to protect your source code.\n"
                    "Test real updates inside a packaged release_build/dist/ folder."
                    if is_en
                    else "检测到当前位于本地源码开发工作区（存在 .git 或 yyh/ + release_build/）。\n"
                    "为防止误覆盖你的开发源码，客户端已自动拦截原地写入。\n"
                    "如需实测覆盖更新，请在解压出的便携版目录中运行。"
                ),
                parent=dlg,
            )
            return

        if is_busy_cb():
            messagebox.showwarning(
                ("Close Active Battle First" if is_en else "请先结束当前对局 / 回放"),
                (
                    "A live battle or replay window is currently running and may lock hd_client DLLs.\n"
                    "Please stop the active session first, then click Update again."
                    if is_en
                    else "检测到有正在运行的实战窗口或回放窗口，可能占用 hd_client 核心 DLL 文件。\n"
                    "请先关闭游戏/回放窗口，再点击「立即更新并重启」。"
                ),
                parent=dlg,
            )
            return

        state["busy"] = True
        state["cancel_event"].clear()
        btn_recheck.configure(state="disabled")
        btn_skip.configure(state="disabled")
        btn_close.configure(state="disabled")
        btn_action.configure(
            state="normal",
            text=("Cancel Download" if is_en else "取消下载"),
            bg="#991b1b",
        )
        prog_bar.configure(mode="determinate")
        prog_var.set(0.0)

        srcs = _refresh_source_summary()

        def _on_prog(info: dict[str, Any]) -> None:
            def _ui() -> None:
                if not dlg.winfo_exists():
                    return
                stage = info.get("stage", "")
                done = int(info.get("done_bytes", 0))
                total = max(1, int(info.get("total_bytes", 1)))
                pct = min(100.0, done * 100.0 / total)
                spd = float(info.get("speed_bps", 0.0))
                flbl = str(info.get("file_label") or "")
                sname = str(info.get("source_name") or "")
                prog_var.set(pct)
                if stage == "downloading":
                    spd_s = f"{format_bytes(spd)}/s" if spd > 0 else "--"
                    prog_label_var.set(
                        f"[{sname}] {flbl} — {format_bytes(done)} / {format_bytes(total)} ({pct:.1f}% · {spd_s})"
                    )
                elif stage == "verifying":
                    btn_action.configure(state="disabled")
                    prog_label_var.set("Verifying SHA-256 & extracting..." if is_en else "正在校验 SHA-256 并解包...")
                elif stage == "applying":
                    btn_action.configure(state="disabled")
                    prog_label_var.set("Backing up & applying atomically..." if is_en else "正在备份旧文件并原子替换...")

            dlg.after(0, _ui)

        def _worker() -> None:
            try:
                res = download_and_apply_update(
                    root_dir,
                    plan,
                    srcs,
                    allow_dev_overwrite=False,
                    on_progress=_on_prog,
                    cancel_event=state["cancel_event"],
                )

                def _done() -> None:
                    if not dlg.winfo_exists():
                        return
                    state["busy"] = False
                    prog_var.set(100.0)
                    prog_label_var.set(
                        f"Updated to v{res['version']}! Restarting..."
                        if is_en
                        else f"已成功更新至 v{res['version']}！正在重启启动器..."
                    )
                    # Clear skipped_version on successful update
                    state["settings"]["skipped_version"] = ""
                    on_save_update_settings(dict(state["settings"]))
                    messagebox.showinfo(
                        ("Update Complete" if is_en else "更新完成"),
                        (
                            f"Successfully updated to v{res['version']} ({res['updated_files']} files updated).\n"
                            "The launcher will now restart automatically."
                            if is_en
                            else f"已成功更新至 v{res['version']}（共更新 {res['updated_files']} 个受管文件，你的 ROM / 录像 / Mods 完好保留）。\n"
                            "点击确定后将自动重启启动器！"
                        ),
                        parent=dlg,
                    )
                    dlg.destroy()
                    on_restart_after_update(str(res["version"]))

                dlg.after(0, _done)
            except UpdateCancelledError:
                def _cancelled() -> None:
                    if not dlg.winfo_exists():
                        return
                    state["busy"] = False
                    btn_recheck.configure(state="normal")
                    btn_close.configure(state="normal")
                    btn_skip.configure(state="normal")
                    btn_action.configure(
                        state="normal",
                        text=("⬆ Resume Update" if is_en else "⬆ 继续断点续传更新"),
                        bg=ACCENT,
                    )
                    prog_label_var.set(
                        "Download paused (partial file kept for resume)."
                        if is_en
                        else "已取消下载（已保留临时进度，下次点击可断点续传）。"
                    )

                dlg.after(0, _cancelled)
            except Exception as exc:
                err_s = str(exc)

                def _err() -> None:
                    if not dlg.winfo_exists():
                        return
                    state["busy"] = False
                    btn_recheck.configure(state="normal")
                    btn_close.configure(state="normal")
                    btn_skip.configure(state="normal")
                    btn_action.configure(
                        state="normal",
                        text=("⬆ Retry Update" if is_en else "⬆ 重试更新"),
                        bg=ACCENT,
                    )
                    prog_label_var.set("Update failed" if is_en else "更新失败（已自动回滚保护）")
                    messagebox.showerror(
                        ("Update Failed" if is_en else "更新失败"),
                        err_s,
                        parent=dlg,
                    )

                dlg.after(0, _err)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_skip() -> None:
        plan = state.get("plan")
        if plan is not None and plan.is_newer:
            state["settings"]["skipped_version"] = plan.target_version
            on_save_update_settings(dict(state["settings"]))
            if on_plan_updated is not None:
                on_plan_updated(plan)
            dlg.destroy()

    def _on_manual() -> None:
        plan = state.get("plan")
        url = plan.full_package_url if plan is not None else RELEASES_PAGE_URL
        webbrowser.open(url)

    def _on_close() -> None:
        if state["busy"]:
            return
        _persist_cfg()
        dlg.destroy()

    btn_recheck.configure(command=_run_check)
    btn_action.configure(command=_start_or_cancel_install)
    btn_skip.configure(command=_on_skip)
    btn_manual.configure(command=_on_manual)
    btn_close.configure(command=_on_close)
    dlg.protocol("WM_DELETE_WINDOW", _on_close)
    dlg.bind("<Escape>", lambda _e: _on_close())

    _refresh_source_summary()

    # Size and center over parent
    dlg.update_idletasks()
    sw, sh = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
    dw = min(sw - 60, 680)
    dh = min(sh - 80, 560)
    try:
        px = parent.winfo_rootx() + (parent.winfo_width() - dw) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - dh) // 2
    except Exception:
        px, py = (sw - dw) // 2, (sh - dh) // 2
    dlg.geometry(f"{dw}x{dh}+{max(20, min(sw - dw - 20, px))}+{max(20, min(sh - dh - 40, py))}")
    dlg.minsize(560, 460)

    if cached_plan is not None:
        _render_plan(cached_plan)
    else:
        dlg.after(60, _run_check)

    return dlg
