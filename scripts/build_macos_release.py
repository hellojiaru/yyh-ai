#!/usr/bin/env python3
# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Build & stage a compliant macOS (Apple Silicon arm64 / Intel x64) release of YYH-AI.

Usage on macOS:
  1. Quick native compile + dev launch check:
       python3 scripts/build_macos_release.py --compile-only

  2. Full portable macOS release folder + .zip (requires bundled relocatable python runtime or --skip-runtime):
       python3 scripts/build_macos_release.py --version 3.3.0 --python-runtime /path/to/python312-macos-arm64
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _run(cmd: list[str], cwd: Path = ROOT) -> None:
    print(f"+ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd), check=True)


def _copy_tree_filtered(src: Path, dst: Path, *, skip_names: set[str] | None = None, skip_rel_prefixes: tuple[str, ...] = ()) -> None:
    skip_names = skip_names or set()
    for p in src.rglob("*"):
        rel = p.relative_to(src).as_posix()
        parts = rel.split("/")
        if any(seg in skip_names for seg in parts):
            continue
        if any(rel.lower().startswith(pref) for pref in skip_rel_prefixes):
            continue
        target = dst / rel
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif p.is_symlink():
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                target.unlink()
            os.symlink(os.readlink(p), target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)


def _stage_managed_release_files(dist_dir: Path) -> None:
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    # 1. Core runtime directories (zero ROM / zero user projects / zero Windows BizHawk!)
    common_skip = {"__pycache__", ".DS_Store", ".git"}

    # scripts/ (launcher + runtime modules only)
    scripts_dst = dist_dir / "scripts"
    scripts_dst.mkdir(parents=True, exist_ok=True)
    for fname in (
        "launcher_api.py",
        "launcher_help.py",
        "mod_subscriptions.py",
        "multi_ai_runtime.py",
        "multiplayer_config.py",
        "netplay_client.py",
        "platform_runtime.py",
        "play_vs_ai.py",
        "updater.py",
        "updater_crypto.py",
        "vanilla_rom_assets.py",
    ):
        src = ROOT / "scripts" / fname
        if src.is_file():
            shutil.copy2(src, scripts_dst / fname)

    # Zero-PyTorch ONNX inference core + models
    core_src = ROOT / "release_build" / "core"
    if core_src.is_dir():
        _copy_tree_filtered(core_src, dist_dir / "core", skip_names=common_skip)
    models_src = ROOT / "release_build" / "models"
    if not models_src.is_dir():
        models_src = ROOT / "models"
    if models_src.is_dir():
        (dist_dir / "models").mkdir(parents=True, exist_ok=True)
        for m in sorted(models_src.glob("*.onnx")):
            shutil.copy2(m, dist_dir / "models" / m.name)

    # Studios (excluding local projects/, third-party exports/, and preview_shots/)
    for studio in ("character_studio", "hd_studio", "stage_studio"):
        src = ROOT / studio
        if src.is_dir():
            _copy_tree_filtered(
                src,
                dist_dir / studio,
                skip_names=common_skip | {".studio_meta", ".studio_write.lock"},
                skip_rel_prefixes=("projects/", "exports/", "preview_shots/", ".studio_meta/"),
            )
    # Copy only verified clean showcase .yyhchar exports if present
    exports_src = ROOT / "character_studio" / "exports"
    if exports_src.is_dir():
        exports_dst = dist_dir / "character_studio" / "exports"
        exports_dst.mkdir(parents=True, exist_ok=True)
        for fn in (
            "azure_fang.yyhchar",
            "cen_xian.yyhchar",
            "crimson_fist.yyhchar",
            "lu_zhao.yyhchar",
            "mod_toguro_100pct.yyhchar",
            "mod_yusuke_awakened.yyhchar",
        ):
            fp = exports_src / fn
            if fp.is_file():
                shutil.copy2(fp, exports_dst / fn)

    # Online server (client helpers / optional LAN host, excluding data/)
    if (ROOT / "online_server").is_dir():
        _copy_tree_filtered(
            ROOT / "online_server",
            dist_dir / "online_server",
            skip_names=common_skip,
            skip_rel_prefixes=("data/",),
        )

    # Agent skills
    if (ROOT / ".agents" / "skills").is_dir():
        _copy_tree_filtered(ROOT / ".agents" / "skills", dist_dir / ".agents" / "skills", skip_names=common_skip)

    # hd_client macOS native dylibs + safe assets
    hd_bin_dst = dist_dir / "hd_client" / "bin"
    hd_bin_dst.mkdir(parents=True, exist_ok=True)
    for lib_name in ("libyyh_hd.dylib", "libgenesis_plus_gx_hd.dylib", "libSDL2.dylib"):
        lib_p = ROOT / "hd_client" / "bin" / lib_name
        if not lib_p.is_file():
            raise FileNotFoundError(f"Missing macOS native library: {lib_p} (run build_core.py & build_client.py first)")
        shutil.copy2(lib_p, hd_bin_dst / lib_name)

    hd_assets_dst = dist_dir / "hd_client" / "assets"
    hd_assets_dst.mkdir(parents=True, exist_ok=True)
    for asset_name in ("yyh_icon.png", "yyh_icon.ico"):
        ap = ROOT / "hd_client" / "assets" / asset_name
        if ap.is_file():
            shutil.copy2(ap, hd_assets_dst / asset_name)
    if (ROOT / "hd_client" / "README.md").is_file():
        shutil.copy2(ROOT / "hd_client" / "README.md", dist_dir / "hd_client" / "README.md")

    # Electron client (including macOS node_modules/electron, excluding design mockup variants/)
    _copy_tree_filtered(
        ROOT / "electron_client",
        dist_dir / "electron_client",
        skip_names=common_skip,
        skip_rel_prefixes=("assets/variants/",),
    )

    # Root docs + macOS launcher
    for doc_src, doc_name in (
        (ROOT / "release_build" / "docs_root" / "README.md", "README.md"),
        (ROOT / "release_build" / "docs_root" / "README_CN.md", "README_CN.md"),
        (ROOT / "release_build" / "docs_root" / "LICENSE", "LICENSE"),
        (ROOT / "release_build" / "docs_root" / "THIRD_PARTY_LICENSES.md", "THIRD_PARTY_LICENSES.md"),
    ):
        if doc_src.is_file():
            shutil.copy2(doc_src, dist_dir / doc_name)

    cmd_src = ROOT / "Launch_YYH_AI_macOS.command"
    cmd_dst = dist_dir / "Launch_YYH_AI_macOS.command"
    shutil.copy2(cmd_src, cmd_dst)
    cmd_dst.chmod(cmd_dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # Empty user directories
    for empty_dir in ("roms", "replays", "hd_packs", "char_mods", "stage_mods"):
        (dist_dir / empty_dir).mkdir(parents=True, exist_ok=True)


def _ad_hoc_sign_tree(dist_dir: Path) -> None:
    if sys.platform != "darwin" or not shutil.which("codesign"):
        return
    for dylib in (dist_dir / "hd_client" / "bin").glob("*.dylib"):
        _run(["codesign", "--force", "--sign", "-", str(dylib)])
    rt_dir = dist_dir / "runtime"
    if rt_dir.is_dir():
        for bin_p in sorted(rt_dir.rglob("*")):
            if bin_p.is_symlink() or not bin_p.is_file():
                continue
            if bin_p.suffix in (".dylib", ".so") or bin_p.name in ("python3", "python3.12"):
                _run(["codesign", "--force", "--sign", "-", str(bin_p)])


def main() -> int:
    ap = argparse.ArgumentParser(description="Build & stage YYH-AI macOS native release")
    ap.add_argument("--compile-only", action="store_true", help="Only compile libgenesis_plus_gx_hd.dylib & libyyh_hd.dylib")
    ap.add_argument("--skip-compile", action="store_true", help="Skip C compilation (reuse existing hd_client/bin/*.dylib)")
    ap.add_argument("--version", default="3.3.0", help="Release version string")
    ap.add_argument("--python-runtime", default="", help="Optional relocatable macOS Python 3.12 runtime dir to bundle as runtime/")
    ap.add_argument("--zip", action="store_true", help="Also build distributable ZIP archive")
    args = ap.parse_args()

    if sys.platform != "darwin":
        print("[ERROR] scripts/build_macos_release.py must be executed on macOS.", file=sys.stderr)
        return 1

    if not args.skip_compile:
        _run([sys.executable, str(ROOT / "hd_client" / "build_core.py")])
        _run([sys.executable, str(ROOT / "hd_client" / "build_client.py")])

    if args.compile_only:
        print("[OK] Compiled native macOS libraries in hd_client/bin/.")
        return 0

    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    dist_name = f"YYH-AI-v{args.version}-macOS-{arch}"
    dist_dir = ROOT / "release_build" / "dist" / dist_name
    _stage_managed_release_files(dist_dir)

    if args.python_runtime:
        rt_src = Path(args.python_runtime).resolve()
        if not rt_src.is_dir():
            raise FileNotFoundError(f"--python-runtime not found: {rt_src}")
        _copy_tree_filtered(rt_src, dist_dir / "runtime")

    _ad_hoc_sign_tree(dist_dir)

    # Enforce strict zero-ROM / zero-IP / zero-custom-exe compliance gate
    import build_update_release as bur  # noqa: E402

    violations = bur._compliance_scan_dist(dist_dir)
    if violations:
        print("[ERROR] Compliance Gate FAILED:", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1
    print(f"[OK] Compliance Gate PASSED: {dist_dir}")

    if args.zip:
        zip_path = ROOT / "release_build" / f"{dist_name}.zip"
        if zip_path.exists():
            zip_path.unlink()
        # Use system ditto/zip on macOS to preserve symlinks & POSIX executable permissions inside Electron.app!
        if shutil.which("ditto"):
            _run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(dist_dir), str(zip_path)])
        else:
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(dist_dir.rglob("*")):
                    if p.is_file():
                        zf.write(p, f"{dist_name}/{p.relative_to(dist_dir).as_posix()}")
        print(f"[OK] Packaged macOS archive: {zip_path} ({zip_path.stat().st_size / 1048576:.2f} MB)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
