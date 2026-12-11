# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Build hooked Genesis Plus GX shared library with live VDP & M68K RAM export.

- Windows x64 : MSVC 2022 -> hd_client/bin/genesis_plus_gx_hd.dll
- macOS arm64 : Clang     -> hd_client/bin/libgenesis_plus_gx_hd.dylib (ad-hoc codesigned)
- Linux       : cc/clang  -> hd_client/bin/libgenesis_plus_gx_hd.so
"""
from __future__ import annotations

import concurrent.futures
import os
import pathlib
import shutil
import subprocess
import sys

HD_ROOT = pathlib.Path(__file__).resolve().parent
ROOT = HD_ROOT.parent
GPGX = HD_ROOT / "third_party" / "Genesis-Plus-GX"
HOOK = HD_ROOT / "core_hook" / "yyh_vdp_export.c"
BUILD_DIR = HD_ROOT / "build_core"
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


def _collect_sources_and_includes() -> tuple[list[pathlib.Path], list[pathlib.Path]]:
    src_dirs = [
        GPGX / "core",
        GPGX / "core" / "z80",
        GPGX / "core" / "m68k",
        GPGX / "core" / "ntsc",
        GPGX / "core" / "sound",
        GPGX / "core" / "sound" / "minimp3",
        GPGX / "core" / "sound" / "tremor",
        GPGX / "core" / "input_hw",
        GPGX / "core" / "cd_hw",
        GPGX / "core" / "cart_hw",
        GPGX / "core" / "cart_hw" / "svp",
    ]
    libretro_comm = GPGX / "libretro" / "libretro-common"
    zlib_dir = GPGX / "libretro" / "deps" / "zlib-1.2.11"

    wrapped_skip = {
        GPGX / "core" / "input_hw" / "gamepad.c",
        GPGX / "core" / "input_hw" / "teamplayer.c",
        GPGX / "core" / "sound" / "sound.c",
    }
    sources: list[pathlib.Path] = []
    for d in src_dirs:
        if d.is_dir():
            for p in sorted(d.glob("*.c")):
                if p not in wrapped_skip:
                    sources.append(p)

    extra_c = [
        libretro_comm / "streams" / "file_stream.c",
        libretro_comm / "streams" / "file_stream_transforms.c",
        libretro_comm / "compat" / "fopen_utf8.c",
        libretro_comm / "compat" / "compat_snprintf.c",
        libretro_comm / "compat" / "compat_strl.c",
        libretro_comm / "compat" / "compat_strcasestr.c",
        libretro_comm / "compat" / "compat_posix_string.c",
        libretro_comm / "encodings" / "encoding_utf.c",
        libretro_comm / "file" / "file_path.c",
        libretro_comm / "file" / "retro_dirent.c",
        libretro_comm / "lists" / "string_list.c",
        libretro_comm / "lists" / "dir_list.c",
        libretro_comm / "memmap" / "memalign.c",
        libretro_comm / "string" / "stdstring.c",
        libretro_comm / "vfs" / "vfs_implementation.c",
        zlib_dir / "adler32.c",
        zlib_dir / "crc32.c",
        zlib_dir / "inffast.c",
        zlib_dir / "inflate.c",
        zlib_dir / "inftrees.c",
        zlib_dir / "zutil.c",
        GPGX / "libretro" / "libretro.c",
        HOOK,
        HD_ROOT / "core_hook" / "yyh_gamepad_wrap.c",
        HD_ROOT / "core_hook" / "yyh_teamplayer_wrap.c",
        HD_ROOT / "core_hook" / "yyh_sound_wrap.c",
    ]
    for f in extra_c:
        if f.exists():
            sources.append(f)
        else:
            print("WARNING missing:", f)

    inc_dirs = src_dirs + [
        GPGX / "libretro",
        libretro_comm / "include",
        zlib_dir,
    ]
    return sources, inc_dirs


def _build_windows(sources: list[pathlib.Path], inc_dirs: list[pathlib.Path]) -> None:
    out_dll = BIN_DIR / "genesis_plus_gx_hd.dll"
    vcvars = find_vcvars64()
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    defines = [
        "USE_16BPP_RENDERING",
        "FRONTEND_SUPPORTS_RGB565",
        "LSB_FIRST",
        "BYTE_ORDER=LITTLE_ENDIAN",
        "__LIBRETRO__",
        "USE_LIBRETRO_VFS",
        "USE_LIBTREMOR",
        "HAVE_ZLIB",
        "USE_PER_SOUND_CHANNELS_CONFIG",
        "M68K_OVERCLOCK_SHIFT=20",
        "Z80_OVERCLOCK_SHIFT=20",
        "HAVE_YM3438_CORE",
        "HAVE_OPLL_CORE",
        "MAXROMSIZE=10485760",
        '"INLINE=static __inline"',
        "_CRT_SECURE_NO_WARNINGS",
        "NDEBUG",
    ]

    seen_names: dict[str, int] = {}
    objs: list[pathlib.Path] = []
    hd_root = ROOT / "hd_client"
    rel = lambda p: str(p.relative_to(hd_root))

    common_flags = ["/nologo", "/O2", "/MD", "/W0", "/TC"]
    common_flags += [f'/I"{rel(d)}"' for d in inc_dirs]
    common_flags += [f'/D{df}' for df in defines]
    flags_str = " ".join(common_flags)

    batch_files = []
    single_files = []
    for s in sources:
        stem = s.stem.lower()
        seen_names[stem] = seen_names.get(stem, 0) + 1
    used_counts: dict[str, int] = {}
    for s in sources:
        stem = s.stem.lower()
        is_gpgx_system = (s == GPGX / "core" / "system.c")
        is_gpgx_libretro = (s == GPGX / "libretro" / "libretro.c")
        if seen_names[stem] == 1 and not is_gpgx_system and not is_gpgx_libretro:
            batch_files.append(s)
            objs.append(BUILD_DIR / f"{s.stem}.obj")
        else:
            idx = used_counts.get(stem, 0)
            used_counts[stem] = idx + 1
            obj = BUILD_DIR / f"{s.stem}_{idx}.obj"
            extra = ""
            if is_gpgx_system:
                extra = " /Drender_line=yyh_wrap_render_line"
            elif is_gpgx_libretro:
                extra = " /Dstate_save=yyh_wrap_state_save /Dstate_load=yyh_wrap_state_load"
            single_files.append((s, obj, extra))
            objs.append(obj)

    rsp_compile = BUILD_DIR / "compile_batch.rsp"
    rsp_compile.write_text(
        f'/c /MP {flags_str} /Fo"{rel(BUILD_DIR)}\\\\" ' + " ".join(f'"{rel(s)}"' for s in batch_files),
        encoding="ascii",
    )

    rsp_link = BUILD_DIR / "link.rsp"
    rsp_link.write_text(
        f'/nologo /DLL /OUT:"{rel(out_dll)}" /IMPLIB:"{rel(BUILD_DIR / "genesis_plus_gx_hd.lib")}" '
        + " ".join(f'"{rel(o)}"' for o in objs)
        + " user32.lib kernel32.lib",
        encoding="ascii",
    )

    bat_lines = [
        "@echo off",
        f'call "{vcvars}" >nul',
        f'cl @"{rel(rsp_compile)}" || exit /b 1',
    ]
    for s, obj, extra in single_files:
        bat_lines.append(f'cl /c {flags_str}{extra} /Fo"{rel(obj)}" "{rel(s)}" || exit /b 1')
    bat_lines.append(f'link @"{rel(rsp_link)}" || exit /b 1')

    bat = BUILD_DIR / "do_build.bat"
    bat.write_text("\r\n".join(bat_lines) + "\r\n", encoding="ascii")
    print(f"Compiling {len(sources)} C files ({len(batch_files)} parallel + {len(single_files)} unique) -> {out_dll.name} ...")
    res = subprocess.run(["cmd", "/c", rel(bat)], cwd=str(hd_root), capture_output=True, text=True)
    if res.stdout:
        print(res.stdout[-2000:])
    if res.stderr:
        print(res.stderr[-2000:])
    if res.returncode != 0:
        sys.exit(res.returncode)
    print(f"SUCCESS! Built {out_dll} ({out_dll.stat().st_size:,} bytes)")


def _build_posix(sources: list[pathlib.Path], inc_dirs: list[pathlib.Path]) -> None:
    is_mac = (sys.platform == "darwin")
    out_lib = BIN_DIR / ("libgenesis_plus_gx_hd.dylib" if is_mac else "libgenesis_plus_gx_hd.so")
    obj_dir = BUILD_DIR / ("macos" if is_mac else "linux")
    obj_dir.mkdir(parents=True, exist_ok=True)
    BIN_DIR.mkdir(parents=True, exist_ok=True)

    cc = os.environ.get("CC") or (shutil.which("clang") if is_mac else (shutil.which("clang") or shutil.which("gcc") or "cc"))
    if not cc:
        raise FileNotFoundError("C compiler (clang / gcc) not found.")

    defines = [
        "USE_16BPP_RENDERING",
        "FRONTEND_SUPPORTS_RGB565",
        "LSB_FIRST",
        "__LIBRETRO__",
        "USE_LIBRETRO_VFS",
        "USE_LIBTREMOR",
        "HAVE_ZLIB",
        "USE_PER_SOUND_CHANNELS_CONFIG",
        "M68K_OVERCLOCK_SHIFT=20",
        "Z80_OVERCLOCK_SHIFT=20",
        "HAVE_YM3438_CORE",
        "HAVE_OPLL_CORE",
        "MAXROMSIZE=10485760",
        "INLINE=static inline",
        "NDEBUG",
    ]
    if is_mac:
        defines.append("BYTE_ORDER=LITTLE_ENDIAN")
    else:
        defines.append("_GNU_SOURCE")

    tremor_dir = GPGX / "core" / "sound" / "tremor"
    inc_flags: list[str] = []
    for d in inc_dirs:
        # On case-insensitive macOS APFS, `-I.../tremor` shadows Apple SDK `<Block.h>` via `tremor/block.h`!
        # `-iquote` resolves `#include "block.h"` inside tremor without hijacking `#include <Block.h>`.
        if is_mac and d == tremor_dir:
            inc_flags += ["-iquote", str(d)]
        else:
            inc_flags.append(f"-I{d}")

    base_flags = [
        cc, "-O2", "-fPIC", "-fno-strict-aliasing", "-w",
        *inc_flags,
        *(f"-D{df}" for df in defines),
    ]
    if is_mac:
        arch = os.environ.get("YYH_MACOS_ARCH", "").strip()
        if arch:
            base_flags += ["-arch", arch]
        min_ver = os.environ.get("MACOSX_DEPLOYMENT_TARGET", "12.0")
        base_flags += [f"-mmacosx-version-min={min_ver}"]

    tasks: list[tuple[pathlib.Path, pathlib.Path, list[str]]] = []
    objs: list[pathlib.Path] = []
    for idx, s in enumerate(sources):
        obj = obj_dir / f"{idx:03d}_{s.stem}.o"
        extra: list[str] = []
        if s == GPGX / "core" / "system.c":
            extra.append("-Drender_line=yyh_wrap_render_line")
        elif s == GPGX / "libretro" / "libretro.c":
            extra += ["-Dstate_save=yyh_wrap_state_save", "-Dstate_load=yyh_wrap_state_load"]
        tasks.append((s, obj, extra))
        objs.append(obj)

    def _compile_one(item: tuple[pathlib.Path, pathlib.Path, list[str]]) -> tuple[pathlib.Path, int, str]:
        src, obj, extra = item
        cmd = [*base_flags, *extra, "-c", str(src), "-o", str(obj)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return src, r.returncode, (r.stdout or "") + (r.stderr or "")

    workers = max(2, min(os.cpu_count() or 4, 16))
    print(f"Compiling {len(sources)} C files with {cc} ({workers} threads) -> {out_lib.name} ...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for src, rc, out in pool.map(_compile_one, tasks):
            if rc != 0:
                print(f"[ERROR] Failed compiling {src}:\n{out}", file=sys.stderr)
                sys.exit(rc)

    link_cmd = [cc]
    if is_mac:
        arch = os.environ.get("YYH_MACOS_ARCH", "").strip()
        if arch:
            link_cmd += ["-arch", arch]
        min_ver = os.environ.get("MACOSX_DEPLOYMENT_TARGET", "12.0")
        link_cmd += [
            f"-mmacosx-version-min={min_ver}",
            "-dynamiclib",
            f"-install_name", f"@loader_path/{out_lib.name}",
            "-Wl,-undefined,error",
        ]
    else:
        link_cmd += ["-shared"]

    link_cmd += ["-o", str(out_lib), *(str(o) for o in objs), "-lm"]
    res = subprocess.run(link_cmd, capture_output=True, text=True)
    if res.stdout:
        print(res.stdout[-2000:])
    if res.stderr:
        print(res.stderr[-2000:])
    if res.returncode != 0:
        sys.exit(res.returncode)

    if is_mac and shutil.which("codesign"):
        subprocess.run(["codesign", "--force", "--sign", "-", str(out_lib)], check=True)
    print(f"SUCCESS! Built {out_lib} ({out_lib.stat().st_size:,} bytes)")


def main() -> None:
    sources, inc_dirs = _collect_sources_and_includes()
    if sys.platform == "win32":
        _build_windows(sources, inc_dirs)
    else:
        _build_posix(sources, inc_dirs)


if __name__ == "__main__":
    main()
