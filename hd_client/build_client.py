# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Build C11/OpenGL 3.3 HD-2D client shared library and bundle SDL2.

- Windows x64 : MSVC 2022 -> hd_client/bin/yyh_hd.dll (+ SDL2.dll)
- macOS arm64 : Clang     -> hd_client/bin/libyyh_hd.dylib (+ libSDL2.dylib, ad-hoc codesigned)
- Linux       : cc/clang  -> hd_client/bin/libyyh_hd.so

Pure shared-library architecture (zero custom .exe!): hosted cleanly inside official Python 3.12 via ctypes.
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

HD_ROOT = pathlib.Path(__file__).resolve().parent
ROOT = HD_ROOT.parent
BUILD_DIR = HD_ROOT / "build_client"
BIN_DIR = HD_ROOT / "bin"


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


def _build_windows() -> None:
    out_dll = BIN_DIR / "yyh_hd.dll"
    vcvars = find_vcvars64()
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    # Ensure SDL2.dll is present in hd_client/bin/ (seed from local emulator/ only if missing)
    sdl_src = ROOT / "emulator" / "dll" / "SDL2.dll"
    sdl_dst = BIN_DIR / "SDL2.dll"
    if not sdl_dst.exists():
        if sdl_src.exists():
            shutil.copy2(sdl_src, sdl_dst)
            print(f"Copied {sdl_src.name} -> {sdl_dst}")
        else:
            print("WARNING: hd_client/bin/SDL2.dll not found!")

    # Pure-ASCII relative paths from hd_client/ so MSVC/RC never trip over Chinese directory names!
    # Build as a pure Win64 DLL (yyh_hd.dll) with embedded icon resource 101 — zero custom .exe!
    bat = BUILD_DIR / "build_yyh_hd.bat"
    bat.write_text(
        "@echo off\r\n"
        f'call "{vcvars}" >nul\r\n'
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
    print(f"SUCCESS! Built {out_dll} ({out_dll.stat().st_size:,} bytes)")


def _find_macos_sdl2() -> pathlib.Path | None:
    env_p = os.environ.get("YYH_SDL2_DYLIB", "").strip()
    cands: list[pathlib.Path] = []
    if env_p:
        cands.append(pathlib.Path(env_p))
    if shutil.which("brew"):
        try:
            r = subprocess.run(["brew", "--prefix", "sdl2"], capture_output=True, text=True, timeout=5)
            pref = r.stdout.strip()
            if pref:
                cands.append(pathlib.Path(pref) / "lib" / "libSDL2-2.0.0.dylib")
                cands.append(pathlib.Path(pref) / "lib" / "libSDL2.dylib")
        except Exception:
            pass
    cands += [
        pathlib.Path("/opt/homebrew/opt/sdl2/lib/libSDL2-2.0.0.dylib"),
        pathlib.Path("/opt/homebrew/lib/libSDL2.dylib"),
        pathlib.Path("/usr/local/opt/sdl2/lib/libSDL2-2.0.0.dylib"),
        pathlib.Path("/usr/local/lib/libSDL2.dylib"),
        BIN_DIR / "libSDL2.dylib",
    ]
    # Also auto-discover official pysdl2-dll wheel if installed in current Python environment (zero Homebrew needed!)
    try:
        import sdl2dll  # type: ignore

        dll_dir = pathlib.Path(sdl2dll.get_dllpath())
        cands.insert(0, dll_dir / "SDL2.framework" / "Versions" / "A" / "SDL2")
        cands.insert(1, dll_dir / "libSDL2.dylib")
    except Exception:
        pass
    for c in cands:
        if c.exists():
            return c.resolve()
    return None


def _build_darwin() -> None:
    out_dylib = BIN_DIR / "libyyh_hd.dylib"
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    # Bundle relocatable libSDL2.dylib alongside libyyh_hd.dylib
    sdl_src = _find_macos_sdl2()
    sdl_dst = BIN_DIR / "libSDL2.dylib"
    if sdl_src is not None:
        if sdl_src != sdl_dst.resolve():
            shutil.copy2(sdl_src, sdl_dst)
            subprocess.run(["chmod", "u+w", str(sdl_dst)], check=False)
            if shutil.which("install_name_tool"):
                subprocess.run(["install_name_tool", "-id", "@loader_path/libSDL2.dylib", str(sdl_dst)], check=False)
            if shutil.which("codesign"):
                subprocess.run(["codesign", "--force", "--sign", "-", str(sdl_dst)], check=True)
            print(f"Bundled {sdl_src} -> {sdl_dst}")
    else:
        print("WARNING: libSDL2.dylib not found! Install via `brew install sdl2` or set YYH_SDL2_DYLIB.")

    cc = os.environ.get("CC") or shutil.which("clang") or "clang"
    min_ver = os.environ.get("MACOSX_DEPLOYMENT_TARGET", "12.0")
    cmd = [
        cc,
        "-O2",
        "-std=c11",
        "-fPIC",
        "-DYYH_BUILD_DLL",
        f"-mmacosx-version-min={min_ver}",
        "-Wall",
        "-Wno-unused-function",
        "-Wno-deprecated-declarations",
        "-dynamiclib",
        "-install_name", "@loader_path/libyyh_hd.dylib",
        "-o", str(out_dylib),
        str(HD_ROOT / "src" / "yyh_hd.c"),
        "-framework", "OpenGL",
        "-lm",
    ]
    arch = os.environ.get("YYH_MACOS_ARCH", "").strip()
    if arch:
        cmd.insert(1, "-arch")
        cmd.insert(2, arch)

    print(f"Compiling src/yyh_hd.c -> {out_dylib.name} ...")
    res = subprocess.run(cmd, cwd=str(HD_ROOT), capture_output=True, text=True)
    if res.stdout:
        print(res.stdout)
    if res.stderr:
        print(res.stderr)
    if res.returncode != 0:
        sys.exit(res.returncode)

    if shutil.which("codesign"):
        subprocess.run(["codesign", "--force", "--sign", "-", str(out_dylib)], check=True)
    print(f"SUCCESS! Built {out_dylib} ({out_dylib.stat().st_size:,} bytes)")


def _build_linux() -> None:
    out_so = BIN_DIR / "libyyh_hd.so"
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    cc = os.environ.get("CC") or shutil.which("clang") or shutil.which("gcc") or "cc"
    cmd = [
        cc,
        "-O2",
        "-std=c11",
        "-fPIC",
        "-DYYH_BUILD_DLL",
        "-D_GNU_SOURCE",
        "-Wall",
        "-Wno-unused-function",
        "-shared",
        "-o", str(out_so),
        str(HD_ROOT / "src" / "yyh_hd.c"),
        "-lGL",
        "-ldl",
        "-lm",
    ]
    print(f"Compiling src/yyh_hd.c -> {out_so.name} ...")
    res = subprocess.run(cmd, cwd=str(HD_ROOT), capture_output=True, text=True)
    if res.stdout:
        print(res.stdout)
    if res.stderr:
        print(res.stderr)
    if res.returncode != 0:
        sys.exit(res.returncode)
    print(f"SUCCESS! Built {out_so} ({out_so.stat().st_size:,} bytes)")


def main() -> None:
    if sys.platform == "win32":
        _build_windows()
    elif sys.platform == "darwin":
        _build_darwin()
    else:
        _build_linux()


if __name__ == "__main__":
    main()
