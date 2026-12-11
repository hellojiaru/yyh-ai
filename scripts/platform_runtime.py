# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Cross-platform native library, runtime, font, and tool path helpers (Windows / macOS / Linux)."""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import sys
from pathlib import Path


def is_windows() -> bool:
    return sys.platform == "win32"


def is_macos() -> bool:
    return sys.platform == "darwin"


def platform_tag() -> str:
    """Canonical release platform slug: windows-x64, macos-arm64, macos-x64, linux-x64."""
    mach = (platform.machine() or "").lower()
    if sys.platform == "win32":
        arch = "arm64" if mach in ("arm64", "aarch64") else "x64"
        return f"windows-{arch}"
    if sys.platform == "darwin":
        arch = "arm64" if mach in ("arm64", "aarch64") else "x64"
        return f"macos-{arch}"
    arch = "arm64" if mach in ("arm64", "aarch64") else "x64"
    return f"linux-{arch}"


def hd_client_lib_name() -> str:
    if sys.platform == "win32":
        return "yyh_hd.dll"
    if sys.platform == "darwin":
        return "libyyh_hd.dylib"
    return "libyyh_hd.so"


def gpgx_core_lib_name() -> str:
    if sys.platform == "win32":
        return "genesis_plus_gx_hd.dll"
    if sys.platform == "darwin":
        return "libgenesis_plus_gx_hd.dylib"
    return "libgenesis_plus_gx_hd.so"


def sdl2_lib_name() -> str:
    if sys.platform == "win32":
        return "SDL2.dll"
    if sys.platform == "darwin":
        return "libSDL2.dylib"
    return "libSDL2-2.0.so.0"


def resolve_hd_client_lib(repo_root: Path) -> Path:
    return repo_root / "hd_client" / "bin" / hd_client_lib_name()


def resolve_gpgx_core_lib(repo_root: Path) -> Path:
    return repo_root / "hd_client" / "bin" / gpgx_core_lib_name()


def resolve_host_python() -> str:
    py_cur = Path(sys.executable)
    if sys.platform == "win32":
        py_w = py_cur.with_name("pythonw.exe")
        if py_w.is_file():
            return str(py_w)
    return str(py_cur)


def load_cdll(lib_path: Path) -> ctypes.CDLL:
    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        os.add_dll_directory(str(lib_path.parent))
    return ctypes.CDLL(str(lib_path))


def cjk_font_candidates() -> tuple[str, ...]:
    if sys.platform == "win32":
        return (
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\msgothic.ttc",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        )
    if sys.platform == "darwin":
        return (
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        )
    return (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    )


def find_ffmpeg(repo_root: Path) -> str | None:
    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for cand in (
        repo_root / "runtime" / exe_name,
        repo_root / "runtime" / "bin" / exe_name,
        repo_root / "tools" / exe_name,
        repo_root / "bin" / exe_name,
    ):
        if cand.is_file():
            return str(cand)
    hit = shutil.which("ffmpeg")
    if hit:
        return hit
    if sys.platform == "darwin":
        for brew_p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
            if Path(brew_p).is_file():
                return brew_p
    try:
        import imageio_ffmpeg  # type: ignore

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return None
