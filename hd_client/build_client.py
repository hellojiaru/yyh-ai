# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Build Win64 C11/OpenGL 3.3 client hd_client/bin/yyh_hd.dll with MSVC 2022 and bundle SDL2.dll.

Pure DLL architecture (zero custom .exe!): hosted cleanly inside official signed Python 3.12 (runtime/pythonw.exe)
via ctypes, avoiding Windows SmartScreen / unsigned-EXE antivirus friction while keeping its own isolated OS process.
"""
from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys

HD_ROOT = pathlib.Path(__file__).resolve().parent
ROOT = HD_ROOT.parent
BUILD_DIR = HD_ROOT / "build_client"
BIN_DIR = HD_ROOT / "bin"
OUT_DLL = BIN_DIR / "yyh_hd.dll"


def find_vcvars64() -> pathlib.Path:
    candidates = [
        pathlib.Path(r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"),
        pathlib.Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"),
        pathlib.Path(r"C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat"),
        pathlib.Path(r"C:\Program Files\Microsoft Visual Studio\2022\Enterprise\VC\Auxiliary\Build\vcvars64.bat"),
    ]
    vswhere = pathlib.Path(r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe")
    if vswhere.exists():
        res = subprocess.run(
            [str(vswhere), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
            capture_output=True, text=True,
        )
        inst = res.stdout.strip()
        if inst:
            candidates.insert(0, pathlib.Path(inst) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat")
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("Visual Studio 2022 C++ Build Tools (vcvars64.bat) not found.")


VCVARS = find_vcvars64()


def main() -> None:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    # Copy bundled SDL2.dll from emulator/dll/SDL2.dll if not present
    sdl_src = ROOT / "emulator" / "dll" / "SDL2.dll"
    sdl_dst = BIN_DIR / "SDL2.dll"
    if sdl_src.exists():
        if not sdl_dst.exists() or sdl_dst.stat().st_size != sdl_src.stat().st_size:
            shutil.copy2(sdl_src, sdl_dst)
            print(f"Copied {sdl_src.name} -> {sdl_dst}")
    else:
        print("WARNING: emulator/dll/SDL2.dll not found!")

    # Pure-ASCII relative paths from hd_client/ so MSVC/RC never trip over Chinese directory names!
    # Build as a pure Win64 DLL (yyh_hd.dll) with embedded icon resource 101 — zero custom .exe!
    bat = BUILD_DIR / "build_yyh_hd.bat"
    bat.write_text(
        "@echo off\r\n"
        f'call "{VCVARS}" >nul\r\n'
        'rc /nologo /i "." /fo "build_client\\\\yyh_hd.res" "src\\\\yyh_hd.rc"\r\n'
        'if errorlevel 1 exit /b %errorlevel%\r\n'
        'cl /nologo /O2 /MD /LD /W3 /TC /std:c11 /utf-8 /DYYH_BUILD_DLL '
        '/Fo"build_client\\\\" /Fe"bin\\\\yyh_hd.dll" '
        '"src\\\\yyh_hd.c" '
        '/link "build_client\\\\yyh_hd.res" /IMPLIB:"build_client\\\\yyh_hd.lib" '
        'opengl32.lib user32.lib gdi32.lib winmm.lib ws2_32.lib kernel32.lib\r\n',
        encoding="ascii",
    )

    print("Compiling src/yyh_hd.c -> bin/yyh_hd.dll ...")
    res = subprocess.run(["cmd", "/c", r"build_client\build_yyh_hd.bat"], cwd=str(HD_ROOT), capture_output=True, text=True)
    if res.stdout:
        print(res.stdout)
    if res.stderr:
        print(res.stderr)
    if res.returncode != 0:
        sys.exit(res.returncode)

    # Remove legacy yyh_hd.exe & unnecessary .exp/.lib linker artifacts from bin/ so only 3 clean DLLs remain!
    for stale in ("yyh_hd.exe", "yyh_hd.exp", "yyh_hd.lib", "genesis_plus_gx_hd.exp", "genesis_plus_gx_hd.lib"):
        p = BIN_DIR / stale
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    print(f"SUCCESS! Built {OUT_DLL} ({OUT_DLL.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
