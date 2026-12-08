"""YYH HD Pack Studio — Visual HD-2D / L4 Fighter / L3 Stage & Portrait IDE + Agent REST API.

100% Zero-Asset Copyright-Compliant Architecture:
  - Ships ZERO bundled copyrighted game art, stages, portraits, or ROM bytes.
  - Decodes vanilla 1x pixel references strictly on demand in volatile RAM from the user's own
    verified official Mega Drive ROM.
  - Supports BOTH:
      1. All 11 Official Vanilla Fighters (L4 True-HD, 1P..4P skins) + 8 Dual-Plane Stages + 11 Portraits
      2. ANY Custom `.yyhchar` / Character Studio Fighter (independent dynamic-slot L4 HD + HD Portrait!)
      3. Secondary Editing / Remixing of any existing `.yyhpack` / `hd_packs/` pack with Full OR
         Lightweight Incremental Patch Pack export!
"""
from __future__ import annotations

from pathlib import Path

__version__ = "1.1.0"

STUDIO_DIR = Path(__file__).resolve().parent
REPO_DIR = STUDIO_DIR.parent
PROJECTS_DIR = STUDIO_DIR / "projects"
HD_PACKS_DIR = REPO_DIR / "hd_packs"
CHAR_MODS_DIR = REPO_DIR / "char_mods"
CHAR_STUDIO_PROJECTS_DIR = REPO_DIR / "character_studio" / "projects"
