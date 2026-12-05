# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Compliant Mod Verification Wrapper (Zero Modified ROMs Written to Disk).

Legacy imports of `compile_project_to_rom` are transparently redirected to
`mod_patcher.build_runtime_mod_patch_from_project`, which strictly verifies the player's
official ROM and validates the runtime memory patch WITHOUT writing any `.md` ROM file!
"""
from __future__ import annotations

from typing import Any

from .mod_patcher import build_runtime_mod_patch_from_project


def compile_project_to_rom(pid: str, base_rom_path: str | None = None) -> dict[str, Any]:
    """Verify Mod hardware budgets & runtime soft-patch integrity (ZERO modified `.md` ROM written to disk)."""
    _, report = build_runtime_mod_patch_from_project(pid, out_patch_path=None, base_rom_path=base_rom_path)
    return report
