"""Author Release Packaging, Compliance Gate & Ed25519 Signing Tool for YYH-AI Online Updater.

Subcommands:
  init-key    Generate an Ed25519 signing keypair in `release_keys/` (gitignored) and embed pubkey.
  set-source  Update `DEFAULT_R2_BASE_URL` in `scripts/updater.py` with your Cloudflare R2 domain.
  build       Package `core_patch.zip` + SHA-256 diffed `large_files` + Ed25519-signed manifest,
              enforcing the IP/ROM Compliance Gate and outputting ready-to-upload R2 & GitHub trees.
  verify      Verify a signed `update_manifest.json` and its assets offline.

Examples:
  python scripts/build_update_release.py init-key --write-pubkey
  python scripts/build_update_release.py set-source --r2-url https://updates.yourdomain.com
  python scripts/build_update_release.py build \\
      --dist-dir release_build/dist/YYH-AI-v2.1.0-Windows-x64 \\
      --version 2.1.0 \\
      --r2-url https://updates.yourdomain.com \\
      --notes-zh "新增 V2.7 抗远程 AI；修复多手柄热插拔问题" \\
      --notes-en "Added V2.7 anti-zoner AI; fixed multi-gamepad hotplug"
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import updater  # noqa: E402
import updater_crypto as ec  # noqa: E402

DEFAULT_KEY_FILE = ROOT / "release_keys" / "ed25519_signing_key.json"
UPDATER_PY_PATH = SCRIPTS_DIR / "updater.py"

# Files that are ALWAYS placed in Tier B (`large_files`) so unchanged 11-19 MB models
# and heavy native DLLs are skipped by SHA-256 diff on client machines.
ALWAYS_LARGE_EXACT = frozenset({
    "hd_client/bin/genesis_plus_gx_hd.dll",
    "hd_client/bin/SDL2.dll",
    "hd_client/bin/libgenesis_plus_gx_hd.dylib",
    "hd_client/bin/libSDL2.dylib",
})
ALWAYS_LARGE_EXTS = frozenset({".onnx"})

# Directories inside a packaged dist/ folder that belong to the base runtime or user data
SKIP_DIST_TOP_DIRS = frozenset({
    "runtime",
    "emulator",
    "roms",
    "replays",
    "captures",
    "hd_packs",
    "char_mods",
    "stage_mods",
    "logs",
    "states",
    "_update_staging",
    "_update_backup",
    "__pycache__",
})


def _replace_python_string_const(py_path: Path, const_name: str, new_value: str) -> None:
    text = py_path.read_text(encoding="utf-8")
    pattern = re.compile(rf'^({re.escape(const_name)}\s*=\s*)"[^"]*"', re.MULTILINE)
    if not pattern.search(text):
        raise RuntimeError(f"Could not find constant {const_name!r} in {py_path}")
    escaped = new_value.replace("\\", "\\\\").replace('"', '\\"')
    updated = pattern.sub(rf'\1"{escaped}"', text, count=1)
    py_path.write_text(updated, encoding="utf-8")


def _extract_python_string_const(py_path: Path, const_name: str) -> str:
    text = py_path.read_text(encoding="utf-8")
    m = re.search(rf'^{re.escape(const_name)}\s*=\s*"([^"]*)"', text, re.MULTILINE)
    return m.group(1) if m else ""


def cmd_init_key(args: argparse.Namespace) -> int:
    key_path = Path(args.key_file).resolve()
    if key_path.exists() and not args.force:
        print(
            f"[ABORT] Signing key already exists: {key_path}\n"
            "Pass --force ONLY if you intentionally want to rotate/overwrite your keypair "
            "(rotating invalidates signatures for older clients!).",
            file=sys.stderr,
        )
        return 1

    seed, pub = ec.generate_keypair()
    kid = ec.compute_key_id(pub)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "alg": "Ed25519",
        "key_id": kid,
        "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "seed_hex": seed.hex(),
        "public_key_hex": pub.hex(),
        "warning": "KEEP THIS FILE PRIVATE AND BACKED UP OFFLINE. NEVER COMMIT TO GIT!",
    }
    key_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Generated Ed25519 signing keypair:")
    print(f"     Private key file : {key_path}  (GITIGNORED — back up securely offline!)")
    print(f"     Key ID           : {kid}")
    print(f"     Public key (hex) : {pub.hex()}")

    if args.write_pubkey:
        _replace_python_string_const(UPDATER_PY_PATH, "DEFAULT_PUBLIC_KEY_HEX", pub.hex())
        print(f"[OK] Embedded DEFAULT_PUBLIC_KEY_HEX into {UPDATER_PY_PATH}")
    return 0


def cmd_set_source(args: argparse.Namespace) -> int:
    r2_url = str(args.r2_url or "").strip().rstrip("/")
    if r2_url:
        r2_url = updater.validate_update_url(r2_url).rstrip("/")
    _replace_python_string_const(UPDATER_PY_PATH, "DEFAULT_R2_BASE_URL", r2_url)
    print(f"[OK] Updated DEFAULT_R2_BASE_URL in {UPDATER_PY_PATH} -> {r2_url!r}")
    return 0


def _compliance_scan_dist(dist_dir: Path) -> list[str]:
    """Enforce docs/IP_COMPLIANCE_AND_ARCHITECTURE_GUIDE.md Release Gate on dist_dir."""
    violations: list[str] = []
    for p in dist_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(dist_dir).as_posix()
        low = rel.lower()
        top = low.split("/", 1)[0]
        if top in ("runtime", "emulator"):
            continue
        if low.startswith("electron_client/node_modules/"):
            continue
        if low.startswith("hd_client/assets/stages/") or low.startswith("hd_client/assets/portraits/"):
            violations.append(f"Copyrighted art asset forbidden in release: {rel}")
        if (
            low.startswith("character_studio/projects/")
            or low.startswith("hd_studio/projects/")
            or low.startswith("stage_studio/projects/")
            or low.startswith("online_server/data/")
            or "/.studio_meta/" in f"/{low}"
            or low.endswith("/.studio_write.lock")
            or low == ".studio_write.lock"
        ):
            violations.append(f"Local project or private runtime data should not ship in dist: {rel}")
        if "kof_terry" in low:
            violations.append(f"Third-party IP asset forbidden in release: {rel}")
        if low.startswith("release_keys/") or low.endswith(".ed25519.key"):
            violations.append(f"PRIVATE KEY LEAK DETECTED: {rel}")
        if Path(low).suffix in (".state", ".gpgxstate", ".gen", ".smd", ".rom"):
            violations.append(f"Forbidden ROM/savestate file in dist: {rel}")
        if Path(low).suffix == ".exe":
            violations.append(f"Custom .exe violates zero-custom-exe policy: {rel}")
        if Path(low).suffix == ".lnk":
            violations.append(f"Local .lnk shortcut must not ship in portable ZIP/update (auto-generated on client launch): {rel}")
        # Scan header for Sega Mega Drive ROM bytes (catches .md / .bin / renamed ROMs)
        if p.stat().st_size >= 512 * 1024:
            with p.open("rb") as f:
                head = f.read(1024)
            if updater.looks_like_md_rom_bytes(head, p.stat().st_size):
                violations.append(f"Mega Drive commercial ROM signature detected: {rel}")
    return violations


def _load_notes(inline: str | None, file_path: str | None) -> list[str]:
    if file_path:
        raw = Path(file_path).read_text(encoding="utf-8")
        return [line.strip() for line in raw.splitlines() if line.strip()]
    if inline:
        # Allow `;` or `；` or newline separation on CLI
        parts = re.split(r"[\r\n]+|(?<!\\)[;；]", inline)
        return [p.replace("\\;", ";").strip() for p in parts if p.strip()]
    return []


def _collect_managed_files(dist_dir: Path, large_threshold_bytes: int) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    """Split dist_dir's managed files into `(core_files, large_files)` deterministically."""
    core_files: list[tuple[str, Path]] = []
    large_files: list[tuple[str, Path]] = []

    for p in sorted(dist_dir.rglob("*"), key=lambda x: x.relative_to(dist_dir).as_posix().lower()):
        if not p.is_file():
            continue
        rel = p.relative_to(dist_dir).as_posix()
        parts = rel.split("/")
        if parts[0].lower() in SKIP_DIST_TOP_DIRS:
            continue
        if any(seg.lower() in ("__pycache__", ".studio_meta") for seg in parts) or rel.lower().endswith((".pyc", ".studio_write.lock")):
            continue
        if rel.lower() in updater.PROTECTED_USER_FILES:
            continue
        if (
            rel.lower().startswith("character_studio/projects/")
            or rel.lower().startswith("hd_studio/projects/")
            or rel.lower().startswith("stage_studio/projects/")
            or rel.lower().startswith("online_server/data/")
            or rel.lower().startswith("electron_client/node_modules/")
        ):
            continue

        # Validate every managed file against the exact same allowlist the client enforces!
        norm_rel = updater.validate_managed_rel_path(rel)
        size = p.stat().st_size
        is_large = (
            norm_rel in ALWAYS_LARGE_EXACT
            or Path(norm_rel).suffix.lower() in ALWAYS_LARGE_EXTS
            or size >= large_threshold_bytes
        )
        if is_large:
            large_files.append((norm_rel, p))
        else:
            core_files.append((norm_rel, p))

    return core_files, large_files


def _build_deterministic_zip(entries: list[tuple[str, Path]], out_zip: Path) -> dict[str, str]:
    """Create reproducible ZIP archive and return `{rel_path: sha256}` map."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    managed_hashes: dict[str, str] = {}
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel, src in sorted(entries, key=lambda x: x[0]):
            data = src.read_bytes()
            managed_hashes[rel] = updater.sha256_file(src)
            zi = zipfile.ZipInfo(filename=rel, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)
    return managed_hashes


def cmd_build(args: argparse.Namespace) -> int:
    dist_dir = Path(args.dist_dir).resolve()
    if not dist_dir.is_dir():
        print(f"[ERROR] dist_dir does not exist: {dist_dir}", file=sys.stderr)
        return 1

    # 1. Load signing key
    key_path = Path(args.key_file).resolve()
    if not key_path.is_file():
        print(
            f"[ERROR] Signing key not found: {key_path}\n"
            "Run `python scripts/build_update_release.py init-key --write-pubkey` first.",
            file=sys.stderr,
        )
        return 1
    key_data = json.loads(key_path.read_text(encoding="utf-8"))
    seed_hex = str(key_data["seed_hex"]).strip()
    pub_hex = ec.public_key_from_seed(bytes.fromhex(seed_hex)).hex()

    # 2. Compliance gate scan
    if (dist_dir / "emulator").exists():
        print(
            "[WARN] Legacy BizHawk directory `emulator/` found inside dist_dir; "
            "it is excluded from OTA updates and should be omitted from full release ZIPs (~48 MB savings).",
            file=sys.stderr,
        )
    violations = _compliance_scan_dist(dist_dir)
    if violations:
        print("[BLOCKED] Compliance Gate FAILED! Refusing to build update release:", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 2

    # 3. Verify updater modules & embedded public key inside dist_dir
    dist_updater = dist_dir / "scripts" / "updater.py"
    dist_crypto = dist_dir / "scripts" / "updater_crypto.py"
    if not dist_updater.is_file() or not dist_crypto.is_file():
        print(
            f"[ERROR] {dist_dir} is missing scripts/updater.py or scripts/updater_crypto.py!\n"
            "Make sure your release dist includes both updater modules before packaging.",
            file=sys.stderr,
        )
        return 1
    dist_pubkey = _extract_python_string_const(dist_updater, "DEFAULT_PUBLIC_KEY_HEX").strip().lower()
    if dist_pubkey != pub_hex.lower():
        if args.sync_dist_pubkey:
            _replace_python_string_const(dist_updater, "DEFAULT_PUBLIC_KEY_HEX", pub_hex)
            print(f"[INFO] Synced DEFAULT_PUBLIC_KEY_HEX into {dist_updater}")
        else:
            print(
                f"[ERROR] Public key mismatch in {dist_updater}!\n"
                f"  dist pubkey    : {dist_pubkey or '(empty)'}\n"
                f"  signing pubkey : {pub_hex}\n"
                "Embed the matching key first or pass --sync-dist-pubkey.",
                file=sys.stderr,
            )
            return 1

    # 4. Determine version & tag
    version = str(args.version or "").strip()
    if not version:
        dist_launcher = dist_dir / "scripts" / "play_vs_ai.py"
        if dist_launcher.is_file():
            version = _extract_python_string_const(dist_launcher, "LAUNCHER_VERSION").strip()
    if not version or updater.parse_semver(version) == (0, 0, 0):
        print(f"[ERROR] Could not determine valid SemVer version (got {version!r}). Pass --version X.Y.Z.", file=sys.stderr)
        return 1
    tag = str(args.tag or f"v{version}").strip()
    release_date = str(args.release_date or _dt.date.today().isoformat()).strip()

    # Optional previous manifest for large-file tag reuse (zero redundant model re-uploads!)
    prev_large_by_sha: dict[tuple[str, str], dict[str, Any]] = {}
    if args.prev_manifest:
        prev_m = json.loads(Path(args.prev_manifest).read_text(encoding="utf-8"))
        for lf in (prev_m.get("large_files") or []):
            if isinstance(lf, dict):
                prev_large_by_sha[(str(lf.get("path") or ""), str(lf.get("sha256") or "").lower())] = lf

    # 5. Collect and split managed files
    large_threshold_bytes = int(float(args.large_threshold_mb) * 1024 * 1024)
    core_files, large_files = _collect_managed_files(dist_dir, large_threshold_bytes)

    plat = str(getattr(args, "platform", "windows-x64") or "windows-x64").strip().lower()
    is_win_default = (plat == "windows-x64")

    out_dir = Path(args.out_dir or (ROOT / "release_build" / "update_out" / (tag if is_win_default else f"{tag}-{plat}"))).resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    gh_dir = out_dir / "github_assets"
    r2_dir = out_dir / "r2_site"
    r2_rel_dir = r2_dir / "releases" / tag
    r2_latest_dir = (r2_dir / "latest") if is_win_default else (r2_dir / "latest" / plat)
    gh_dir.mkdir(parents=True, exist_ok=True)
    r2_rel_dir.mkdir(parents=True, exist_ok=True)
    r2_latest_dir.mkdir(parents=True, exist_ok=True)

    core_asset_name = f"yyh-ai-{tag}-core.zip" if is_win_default else f"yyh-ai-{tag}-{plat}-core.zip"
    manifest_gh_name = "update_manifest.json" if is_win_default else f"update_manifest_{plat}.json"
    core_zip_path = gh_dir / core_asset_name
    managed_hashes = _build_deterministic_zip(core_files, core_zip_path)
    core_size = core_zip_path.stat().st_size
    core_sha = updater.sha256_file(core_zip_path)
    shutil.copy2(core_zip_path, r2_rel_dir / core_asset_name)

    # 6. Process Tier B large files
    large_entries: list[dict[str, Any]] = []
    reused_count = 0
    uploaded_large_count = 0
    for rel, src_p in large_files:
        f_sha = updater.sha256_file(src_p)
        f_size = src_p.stat().st_size
        prev_hit = prev_large_by_sha.get((rel, f_sha))
        if prev_hit is not None and not args.include_all_large:
            f_tag = str(prev_hit.get("tag") or tag)
            f_asset = str(prev_hit.get("asset") or src_p.name)
            reused_count += 1
        else:
            f_tag = tag
            # Flatten asset filename cleanly (prefix parent if duplicate basenames ever occur)
            f_asset = src_p.name
            if (gh_dir / f_asset).exists():
                f_asset = rel.replace("/", "__")
            shutil.copy2(src_p, gh_dir / f_asset)
            shutil.copy2(src_p, r2_rel_dir / f_asset)
            uploaded_large_count += 1

        large_entries.append({
            "path": rel,
            "asset": f_asset,
            "tag": f_tag,
            "size": f_size,
            "sha256": f_sha,
        })

    # 7. Build mirrors list (Cloudflare R2 primary + GitHub Releases fallback)
    mirrors: list[dict[str, str]] = []
    r2_url = str(args.r2_url or _extract_python_string_const(dist_updater, "DEFAULT_R2_BASE_URL")).strip().rstrip("/")
    if r2_url:
        r2_url = updater.validate_update_url(r2_url).rstrip("/")
        mirrors.append({
            "name": "Cloudflare R2 CDN",
            "type": "r2",
            "base_url": r2_url,
        })
    mirrors.append({
        "name": "GitHub Releases",
        "type": "github",
        "base_url": updater.GITHUB_REPO,
    })

    notes_zh = _load_notes(args.notes_zh, args.notes_zh_file)
    notes_en = _load_notes(args.notes_en, args.notes_en_file)
    removals = [
        updater.validate_managed_rel_path(x.strip(), for_removal=True)
        for x in (args.removals or "").split(",")
        if x.strip()
    ]

    manifest_unsigned: dict[str, Any] = {
        "schema_version": 1,
        "version": version,
        "tag": tag,
        "release_date": release_date,
        "min_base_version": str(args.min_base_version or updater.BASE_RUNTIME_VERSION).strip(),
        "full_package_url": str(
            args.full_package_url or f"https://github.com/{updater.GITHUB_REPO}/releases/tag/{tag}"
        ).strip(),
        "mirrors": mirrors,
        "changelog_zh": notes_zh,
        "changelog_en": notes_en,
        "core_bundle": {
            "asset": core_asset_name,
            "tag": tag,
            "size": core_size,
            "sha256": core_sha,
            "managed_files": managed_hashes,
        },
        "large_files": large_entries,
        "removals": removals,
    }

    manifest_signed = ec.sign_manifest(manifest_unsigned, seed_hex)
    ok_sig, sig_msg = ec.verify_manifest_signature(manifest_signed, pub_hex)
    if not ok_sig:
        print(f"[ERROR] Self-verification of signed manifest failed: {sig_msg}", file=sys.stderr)
        return 1

    manifest_json_txt = json.dumps(manifest_signed, ensure_ascii=False, indent=2) + "\n"
    (out_dir / "update_manifest.json").write_text(manifest_json_txt, encoding="utf-8")
    (gh_dir / manifest_gh_name).write_text(manifest_json_txt, encoding="utf-8")
    (r2_latest_dir / "update_manifest.json").write_text(manifest_json_txt, encoding="utf-8")
    (r2_rel_dir / manifest_gh_name).write_text(manifest_json_txt, encoding="utf-8")

    # Summary & ready-to-run publish commands
    r2_bucket = str(args.r2_bucket or "<your-r2-bucket>").strip()
    print("=" * 72)
    print(f"[OK] Built & Signed Online Update Release: {tag} (v{version})")
    print("=" * 72)
    print(f"  Compliance Gate   : PASSED (0 ROM / 0 savestate / 0 IP art / 0 custom .exe)")
    print(f"  Signature         : {sig_msg}")
    print(f"  Core Patch ZIP    : {core_asset_name} ({updater.format_bytes(core_size)}, {len(core_files)} files)")
    print(f"  Large Files       : {len(large_entries)} total ({uploaded_large_count} new/changed, {reused_count} reused from prev tag)")
    print(f"  Mirrors in Signed : " + " -> ".join(f"{m['name']} ({m['base_url']})" for m in mirrors))
    print(f"  Output Directory  : {out_dir}")
    print()
    print("--- Step 1: Upload to Cloudflare R2 (Primary CDN) ---")
    print("  # Option A (rclone — recommended, syncs releases + latest/update_manifest.json):")
    print(f'  rclone copy "{r2_dir}\\releases" r2:{r2_bucket}/releases --progress')
    print(f'  rclone copyto "{r2_latest_dir}\\update_manifest.json" r2:{r2_bucket}/latest/update_manifest.json --header-upload "Cache-Control: no-cache, max-age=60"')
    print()
    print("  # Option B (Cloudflare Wrangler CLI):")
    print(f'  wrangler r2 object put {r2_bucket}/releases/{tag}/{core_asset_name} --file "{r2_rel_dir}\\{core_asset_name}" --remote')
    for lf in large_entries:
        if lf["tag"] == tag:
            a = lf["asset"]
            print(f'  wrangler r2 object put {r2_bucket}/releases/{tag}/{a} --file "{r2_rel_dir}\\{a}" --remote')
    print(f'  wrangler r2 object put {r2_bucket}/latest/update_manifest.json --file "{r2_latest_dir}\\update_manifest.json" --content-type application/json --cache-control "no-cache, max-age=60" --remote')
    print()
    print("--- Step 2: Upload to GitHub Releases (Authoritative Fallback) ---")
    print(f'  gh release upload {tag} "{gh_dir}\\*" --repo {updater.GITHUB_REPO} --clobber')
    print("=" * 72)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    m_path = Path(args.manifest).resolve()
    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    pub_hex = str(args.pubkey or updater.DEFAULT_PUBLIC_KEY_HEX).strip()
    if not pub_hex and Path(args.key_file).is_file():
        pub_hex = str(json.loads(Path(args.key_file).read_text(encoding="utf-8")).get("public_key_hex") or "").strip()

    ok, msg = ec.verify_manifest_signature(manifest, pub_hex)
    if not ok:
        print(f"[FAIL] {msg}", file=sys.stderr)
        return 1
    print(f"[OK] Signature valid: {msg}")
    print(f"     Version: v{manifest.get('version')} ({manifest.get('tag')}) | min_base: {manifest.get('min_base_version')}")

    assets_dir = Path(args.assets_dir).resolve() if args.assets_dir else m_path.parent
    core = manifest.get("core_bundle") or {}
    if core.get("asset"):
        c_path = assets_dir / core["asset"]
        if c_path.is_file():
            got = updater.sha256_file(c_path).lower()
            exp = str(core.get("sha256") or "").lower()
            if got != exp:
                print(f"[FAIL] Core zip SHA-256 mismatch: {got} != {exp}", file=sys.stderr)
                return 1
            print(f"[OK] Core zip verified: {core['asset']} ({updater.format_bytes(c_path.stat().st_size)})")
        else:
            print(f"[WARN] Core zip not found next to manifest: {c_path}")

    for lf in (manifest.get("large_files") or []):
        if not isinstance(lf, dict):
            continue
        p = assets_dir / str(lf.get("asset") or "")
        if p.is_file():
            got = updater.sha256_file(p).lower()
            exp = str(lf.get("sha256") or "").lower()
            if got != exp:
                print(f"[FAIL] Large file SHA-256 mismatch for {lf['path']}: {got} != {exp}", file=sys.stderr)
                return 1
            print(f"[OK] Large file verified: {lf['path']} ({updater.format_bytes(p.stat().st_size)})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="YYH-AI Online Update Release Builder & Ed25519 Signer")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_key = sub.add_parser("init-key", help="Generate Ed25519 release signing keypair")
    p_key.add_argument("--key-file", default=str(DEFAULT_KEY_FILE))
    p_key.add_argument("--write-pubkey", action="store_true", help="Embed public key into scripts/updater.py")
    p_key.add_argument("--force", action="store_true", help="Overwrite existing private key")
    p_key.set_defaults(func=cmd_init_key)

    p_src = sub.add_parser("set-source", help="Set DEFAULT_R2_BASE_URL in scripts/updater.py")
    p_src.add_argument("--r2-url", required=True, help="Cloudflare R2 custom domain URL (or empty string to clear)")
    p_src.set_defaults(func=cmd_set_source)

    p_bld = sub.add_parser("build", help="Build incremental core patch, diff large files, and sign manifest")
    p_bld.add_argument("--dist-dir", required=True, help="Path to packaged dist folder (e.g. YYH-AI-vX.Y.Z-Windows-x64 or -macOS-arm64)")
    p_bld.add_argument("--platform", default="windows-x64", help="Target platform slug: windows-x64 (default) or macos-arm64 / macos-x64")
    p_bld.add_argument("--version", default="", help="SemVer version (auto-detected from play_vs_ai.py if omitted)")
    p_bld.add_argument("--tag", default="", help="Release tag (default: v<version>)")
    p_bld.add_argument("--release-date", default="", help="YYYY-MM-DD (default: today)")
    p_bld.add_argument("--min-base-version", default=updater.BASE_RUNTIME_VERSION)
    p_bld.add_argument("--full-package-url", default="")
    p_bld.add_argument("--r2-url", default="", help="Cloudflare R2 custom domain URL to embed in signed mirrors")
    p_bld.add_argument("--r2-bucket", default="yyh-ai-updates", help="R2 bucket name for printed upload commands")
    p_bld.add_argument("--notes-zh", default="", help="Chinese release notes (semicolon or newline separated)")
    p_bld.add_argument("--notes-zh-file", default="", help="Path to UTF-8 Chinese changelog file")
    p_bld.add_argument("--notes-en", default="", help="English release notes (semicolon or newline separated)")
    p_bld.add_argument("--notes-en-file", default="", help="Path to UTF-8 English changelog file")
    p_bld.add_argument("--prev-manifest", default="", help="Previous update_manifest.json to reuse unchanged large-file tags")
    p_bld.add_argument("--include-all-large", action="store_true", help="Include all large files in output even if unchanged")
    p_bld.add_argument("--removals", default="", help="Comma-separated managed relative paths to remove on client")
    p_bld.add_argument("--large-threshold-mb", type=float, default=2.0)
    p_bld.add_argument("--key-file", default=str(DEFAULT_KEY_FILE))
    p_bld.add_argument("--out-dir", default="")
    p_bld.add_argument("--sync-dist-pubkey", action="store_true", help="Write matching public key into dist_dir/scripts/updater.py")
    p_bld.set_defaults(func=cmd_build)

    p_ver = sub.add_parser("verify", help="Verify signed update_manifest.json and assets offline")
    p_ver.add_argument("--manifest", required=True)
    p_ver.add_argument("--assets-dir", default="")
    p_ver.add_argument("--pubkey", default="")
    p_ver.add_argument("--key-file", default=str(DEFAULT_KEY_FILE))
    p_ver.set_defaults(func=cmd_verify)

    args = ap.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
