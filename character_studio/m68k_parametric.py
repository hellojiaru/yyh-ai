"""Data-Driven Parametric Motorola 68000 Special-Move Engine Compiler.

Eliminates hand-written 68000 assembly for community creators!
Compiles clean JSON skill-primitive parameters (rush speed, projectile speed, diagonal rain angles,
sky-pillar warning & tracking, teleport distance & clones, fusion heal HP/SP, super levitation & volley)
directly into verified Mega Drive 68000 machine code at 0x002B9000 (<= 4 KB).
"""
from __future__ import annotations

import struct
from typing import Any

# Free ROM layout shared across ALL verified official MD ROMs (Japan 71CEAC6F, Brazil FE3FB8EE, CN 3AFFA6CC):
# 0x002B8000..0x002E7FFF is 100% unused 0xFF padding in every official release (zero overlap!)
META_TABLE_ADDR = 0x002B8000       # 16 KB (0x2B8000..0x2BBFFF)
ANIM_TABLE_ADDR = 0x002BC000       # 12 KB (0x2BC000..0x2BEFFF)
HBOX_TABLE_ADDR = 0x002BF000       #  8 KB (0x2BF000..0x2C0FFF) — Editable Fighter Hitbox Table
ENGINE_BASE = 0x002C1000           #  4 KB (0x2C1000..0x2C1FFF) — Parametric 68000 Skill Engine
FX_META_ADDR = 0x002C2000          #  4 KB (0x2C2000..0x2C2FFF)
FX_ANIM_ADDR = 0x002C3000          #  4 KB (0x2C3000..0x2C3FFF)
FX_HBOX_ADDR = 0x002C4000          #  4 KB (0x2C4000..0x2C4FFF)
FX_BANK_ADDR = 0x002C8000          # 64 KB (0x2C8000..0x2D7FFF)
VOICE_BANK_ADDR = 0x002E0000       # 32 KB (0x2E0000..0x2E7FFF) — 64KB-aligned Z80 Bank 0x2E00

# Verified Treasure 68000 engine routines (Japan MD ROM CRC32 71CEAC6F)
FN_FIGHTER_EXIT = 0x00015AFC
FN_TO_NEUTRAL = 0x00018440
FN_RESET_ANIM = 0x00019C1C
FN_FX_ANIM_TICK = 0x00019C96
FN_DRAW_SPRITE = 0x0001EB40
FN_CHECK_COLLIDE = 0x000156F0
FN_OBJ_RENDER_RET = 0x00001580
FN_OBJ_DESTROY = 0x00003556
FN_DASH_SPARK = 0x00020202

# FX animation IDs inside extended FX table (0x002BB000)
FX_ANIM_ARROW = 2
FX_ANIM_SIGIL = 72
FX_ANIM_PILLAR = 73
FX_ANIM_DIAG = 74
FX_ANIM_CLONE_CAST = 75
FX_ANIM_HEAL_PILLAR = 76
FX_ANIM_CLONE_DASH = 77
FX_ANIM_CLAW_WAVE = 78
FX_ANIM_BLINK_BOLT = 79
FX_ANIM_IMPACT_BURST = 80
FX_ANIM_PILLAR_VIS = 81


def default_skills_config() -> dict[str, Any]:
    """Default parametric skill configuration (100% original v7 parametric template)."""
    return {
        "rush_combo": {
            "enabled": True,
            "name": "疾风连击拳 (连打 A/B)",
            "input": "连按 A / B",
            "dash_speed": 3.25,
            "spawn_wave": True,
            "wave_speed": 5.25,
            "wave_damage": 6,
            "sparks": True,
        },
        "ground_projectile": {
            "enabled": True,
            "name": "高速气功矢 (236+B)",
            "input": "↓↘→ + B",
            "speed_mode": "1.5x",  # "1.0x", "1.5x", "2.0x"
            "muzzle_flash": True,
            "startup_ticks": 1,
        },
        "air_barrage": {
            "enabled": True,
            "name": "空中斜下弹雨 (空 236+B)",
            "input": "空中 ↓↘→ + B",
            "bolt_count": 3,  # 1, 2, or 3
            "bolt1_vx": 5.5,
            "bolt1_vy": 4.25,
            "bolt2_vx": 4.25,
            "bolt2_vy": 4.75,
            "bolt3_vx": 3.0,
            "bolt3_vy": 5.25,
            "bolt_damage": 12,
        },
        "sky_strike": {
            "enabled": True,
            "name": "苍穹光柱坠击 (22+B)",
            "input": "↓↓ + B",
            "track_enemy": True,
            "fixed_offset_x": 96,
            "warning_frames": 10,
            "pillar_damage": 18,
            "antenna_flash": True,
        },
        "blink_clones": {
            "enabled": True,
            "name": "残影瞬身阵 (236+A)",
            "input": "↓↘→ + A",
            "teleport_behind_dist": 52,
            "spawn_clones": True,
            "clone1_delay": 14,
            "clone2_delay": 17,
            "arrow_speed": 7.0,
        },
        "fusion_heal": {
            "enabled": True,
            "name": "归元合体·再生 (22+A)",
            "input": "↓↓ + A",
            "heal_hp": 26,
            "spirit_cost": 24,
            "clone_merge_dist": 72,
            "burst_damage": 10,
        },
        "super_storm": {
            "enabled": True,
            "name": "★ 极光风暴阵 (626+A)",
            "input": "→↓↘ + A (满气/残血)",
            "levitate_height": 24,
            "wave1_clones": True,
            "wave2_volley": True,
            "volley_speed": 7.25,
        },
    }


def _f1616(val: float) -> int:
    """Convert float px/frame to signed 16.16 fixed-point uint32."""
    clamped = max(-16.0, min(16.0, float(val)))
    return int(round(clamped * 65536.0)) & 0xFFFFFFFF


class M68KAsm:
    """Minimal, self-contained symbolic Motorola 68000 big-endian assembler."""

    def __init__(self, base: int) -> None:
        self.base = base
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, str, str]] = []

    @property
    def pc(self) -> int:
        return self.base + len(self.buf)

    def label(self, name: str) -> None:
        assert name not in self.labels, f"Duplicate label {name}"
        self.labels[name] = self.pc

    def emit(self, *words: int) -> None:
        for w in words:
            self.buf.extend(struct.pack(">H", w & 0xFFFF))

    def emit_l(self, val: int) -> None:
        self.buf.extend(struct.pack(">I", val & 0xFFFFFFFF))

    def emit_hex(self, h: str) -> None:
        self.buf.extend(bytes.fromhex(h))

    def _branch(self, op_hi: int, target: str) -> None:
        self.emit(op_hi)
        pos = len(self.buf)
        self.emit(0)
        self.fixups.append((pos, "rel16", target))

    def bra(self, target: str) -> None: self._branch(0x6000, target)
    def bsr(self, target: str) -> None: self._branch(0x6100, target)
    def bne(self, target: str) -> None: self._branch(0x6600, target)
    def beq(self, target: str) -> None: self._branch(0x6700, target)
    def bge(self, target: str) -> None: self._branch(0x6C00, target)
    def blt(self, target: str) -> None: self._branch(0x6D00, target)
    def bgt(self, target: str) -> None: self._branch(0x6E00, target)
    def ble(self, target: str) -> None: self._branch(0x6F00, target)
    def bmi(self, target: str) -> None: self._branch(0x6B00, target)

    def jmp_abs(self, addr: int) -> None:
        self.emit(0x4EF9)
        self.emit_l(addr)

    def jsr_abs(self, addr: int) -> None:
        self.emit(0x4EB9)
        self.emit_l(addr)

    def jmp_lbl(self, target: str) -> None:
        self.emit(0x4EF9)
        pos = len(self.buf)
        self.emit_l(0)
        self.fixups.append((pos, "abs32", target))

    def move_l_lbl_to_d(self, target: str, dreg: int) -> None:
        self.emit(0x203C | (dreg << 9))
        pos = len(self.buf)
        self.emit_l(0)
        self.fixups.append((pos, "abs32", target))

    def move_l_imm_d(self, val: int, dreg: int) -> None:
        self.emit(0x203C | (dreg << 9))
        self.emit_l(val)

    def move_w_imm_d(self, val: int, dreg: int) -> None:
        self.emit(0x303C | (dreg << 9), val & 0xFFFF)

    def rts(self) -> None: self.emit(0x4E75)
    def movem_save(self, mask: int) -> None: self.emit(0x48E7, mask)
    def movem_rest(self, mask: int) -> None: self.emit(0x4CDF, mask)
    def cmpi_w_a5(self, imm: int, disp: int) -> None: self.emit(0x0C6D, imm & 0xFFFF, disp & 0xFFFF)
    def cmpi_b_a5(self, imm: int, disp: int) -> None: self.emit(0x0C2D, imm & 0xFF, disp & 0xFFFF)
    def move_b_imm_a5(self, imm: int, disp: int) -> None: self.emit(0x1B7C, imm & 0xFF, disp & 0xFFFF)
    def move_w_imm_a5(self, imm: int, disp: int) -> None: self.emit(0x3B7C, imm & 0xFFFF, disp & 0xFFFF)
    def move_l_imm_a5(self, imm: int, disp: int) -> None: self.emit(0x2B7C); self.emit_l(imm); self.emit(disp & 0xFFFF)
    def move_l_imm_a1(self, imm: int, disp: int) -> None: self.emit(0x237C); self.emit_l(imm); self.emit(disp & 0xFFFF)
    def move_w_imm_a1(self, imm: int, disp: int) -> None: self.emit(0x337C, imm & 0xFFFF, disp & 0xFFFF)
    def move_b_imm_a1(self, imm: int, disp: int) -> None: self.emit(0x137C, imm & 0xFF, disp & 0xFFFF)
    def clr_w_a5(self, disp: int) -> None: self.emit(0x426D, disp & 0xFFFF)
    def clr_l_a5(self, disp: int) -> None: self.emit(0x42AD, disp & 0xFFFF)
    def clr_b_a5(self, disp: int) -> None: self.emit(0x422D, disp & 0xFFFF)
    def clr_w_a1(self, disp: int) -> None: self.emit(0x4269, disp & 0xFFFF)
    def clr_l_a1(self, disp: int) -> None: self.emit(0x42A9, disp & 0xFFFF)
    def clr_b_a1(self, disp: int) -> None: self.emit(0x4229, disp & 0xFFFF)

    def link(self) -> tuple[bytes, dict[str, int]]:
        for pos, kind, lbl in self.fixups:
            assert lbl in self.labels, f"Unresolved label {lbl}"
            tgt = self.labels[lbl]
            if kind == "rel16":
                disp = tgt - (self.base + pos)
                assert -32768 <= disp <= 32767, f"Branch out of range to {lbl}: {disp}"
                struct.pack_into(">h", self.buf, pos, disp)
            elif kind == "abs32":
                struct.pack_into(">I", self.buf, pos, tgt)
        return bytes(self.buf), dict(self.labels)


def assemble_parametric_m68k_engine(skills: dict[str, Any] | None = None) -> tuple[bytes, dict[str, int]]:
    """Compile the character's JSON skill configuration into verified 68000 machine code @ 0x002B9000."""
    cfg = default_skills_config()
    if skills:
        for k, v in skills.items():
            if k in cfg and isinstance(v, dict):
                cfg[k].update(v)

    rush = cfg["rush_combo"]
    proj = cfg["ground_projectile"]
    air = cfg["air_barrage"]
    sky = cfg["sky_strike"]
    blink = cfg["blink_clones"]
    heal = cfg["fusion_heal"]
    sup = cfg["super_storm"]

    a = M68KAsm(ENGINE_BASE)

    # 1. FX Bank Hook (called from 0x013170, 0x012CCE, 0x0134FC)
    a.label("hook_fx_bank")
    a.move_l_imm_a5(0x00240000, 0x20)
    a.emit_hex("20 0D 02 80 FF FF FC 00 20 40")
    a.emit_hex("0C 68 00 14 00 20")
    a.bne("hfx_ret")
    a.move_l_imm_a5(FX_BANK_ADDR, 0x20)
    a.move_l_imm_a5(FX_META_ADDR, 0x1C)
    a.move_l_imm_a5(FX_ANIM_ADDR, 0x50)
    a.move_l_imm_a5(FX_HBOX_ADDR, 0x8C)
    sm = str(proj.get("speed_mode", "1.5x"))
    if proj.get("enabled", True) and sm in ("1.5x", "2.0x"):
        a.emit_hex("20 2D 00 10")
        a.beq("hfx_ret")
        if sm == "1.5x":
            a.emit_hex("E2 80")  # ASR.L #1, D0
        a.emit_hex("D1 AD 00 10")  # ADD.L D0, $10(A5)
    a.label("hfx_ret")
    a.rts()

    # 2. Helper: find_enemy -> A2
    a.label("find_enemy")
    a.emit_hex("24 7C 00 FF 84 00 70 03")
    a.label("fe_loop")
    a.emit_hex("B5 CD")
    a.beq("fe_next")
    a.emit_hex("4A 6A 00 04")
    a.beq("fe_next")
    a.emit_hex("4A 6A 00 78")
    a.ble("fe_next")
    a.emit_hex("12 2D 00 6E B2 2A 00 6E")
    a.bne("fe_found")
    a.label("fe_next")
    a.emit_hex("D5 FC 00 00 04 00")
    a._branch(0x51C8, "fe_loop")
    a.emit_hex("95 CA")
    a.label("fe_found")
    a.rts()

    # 3. Helper: clamp_x_d0
    a.label("clamp_x_d0")
    a.emit_hex("32 38 A0 12 04 41 01 24 B0 41")
    a.bge("cx_chk_hi")
    a.emit_hex("30 01")
    a.label("cx_chk_hi")
    a.emit_hex("06 41 01 08 B0 41")
    a.ble("cx_done")
    a.emit_hex("30 01")
    a.label("cx_done")
    a.rts()

    # 4. Helper: spawn_mod_obj
    a.label("spawn_mod_obj")
    a.movem_save(0xC000)
    a.emit_hex("22 4D D2 C0")
    a.clr_w_a1(0x06)
    for disp in (0x28, 0x2C, 0x30, 0x34, 0x38, 0x4C, 0x54):
        a.clr_l_a1(disp)
    for disp in (0x3C, 0x4A):
        a.clr_w_a1(disp)
    for disp in (0x59, 0x60, 0x64, 0x69, 0x6A, 0x6D, 0x77):
        a.clr_b_a1(disp)
    a.emit_hex("23 41 00 00")
    a.move_w_imm_a1(0x0100, 0x04)
    a.move_w_imm_a1(0x0002, 0x06)
    a.move_b_imm_a1(0xFF, 0x76)
    a.emit_hex("13 6D 00 6E 00 6E 13 6D 00 70 00 70 52 29 00 70")
    a.move_l_imm_a1(FX_META_ADDR, 0x1C)
    a.move_l_imm_a1(FX_BANK_ADDR, 0x20)
    a.move_l_imm_a1(FX_ANIM_ADDR, 0x50)
    a.move_l_imm_a1(FX_HBOX_ADDR, 0x8C)
    a.emit_hex("32 2D 00 24 02 41 67 FF 48 40 D2 40 48 40 82 78 A0 3E 33 41 00 24")
    a.emit_hex("33 6D 00 9C 00 9C 33 42 00 40")
    a.clr_w_a1(0x42)
    a.emit_hex("33 43 00 44")
    a.clr_w_a1(0x46)
    a.emit_hex("23 44 00 10 23 45 00 14")
    a.emit_hex("13 46 00 5F 32 06 E0 49 13 41 00 61 4A 01")
    a.beq("sp_no_hflip")
    a.emit_hex("00 69 08 00 00 24")
    a.label("sp_no_hflip")
    a.emit_hex("33 6D 00 3E 00 3E 13 6D 00 26 00 26 59 29 00 26")
    a.move_l_imm_a1(0xFFFFFFFF, 0x94)
    a.move_b_imm_a1(0x08, 0x5A)
    a.move_b_imm_a1(0xFF, 0x5B)
    a.move_w_imm_a1(0x00FF, 0x78)
    a.emit_hex("33 47 00 48")
    a.movem_rest(0x0003)
    a.rts()

    # 5. Sub-Object: sub_obj_once_fx
    a.label("sub_obj_once_fx")
    a.emit_hex("4A 38 F5 50")
    a.bmi("once_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("once_draw")
    a.emit_hex("20 2D 00 10 D1 AD 00 40 20 2D 00 14 D1 AD 00 44")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("once_draw")
    a.jmp_abs(FN_OBJ_DESTROY)
    a.label("once_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    # 6. Sub-Object: sub_obj_diag_bolt
    a.label("sub_obj_diag_bolt")
    a.emit_hex("4A 38 F5 50")
    a.bmi("diag_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("diag_draw")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.emit_hex("08 2D 00 00 00 89")
    a.bne("diag_kill")
    a.emit_hex("20 2D 00 10 D1 AD 00 40 20 2D 00 14 D1 AD 00 44")
    a.emit_hex("30 2D 00 9C B0 6D 00 44")
    a.ble("diag_ground_splash")
    a.emit_hex("30 2D 00 40 32 38 A0 12 04 41 01 60 B0 41")
    a.blt("diag_kill")
    a.emit_hex("06 41 01 80 B0 41")
    a.bgt("diag_kill")
    a.label("diag_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)
    a.label("diag_ground_splash")
    a.emit_hex("4A AD 00 14")
    a.ble("diag_kill")
    a.emit_hex("30 2D 00 9C 04 40 00 08 3B 40 00 44")
    a.clr_w_a5(0x46)
    a.clr_l_a5(0x10)
    a.clr_l_a5(0x14)
    a.move_b_imm_a5(FX_ANIM_IMPACT_BURST, 0x5F)
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.move_l_lbl_to_d("sub_obj_once_fx", 0)
    a.emit_hex("2B 40 00 00")
    a.jmp_lbl("sub_obj_once_fx")
    a.label("diag_kill")
    a.jmp_abs(FN_OBJ_DESTROY)

    # 7. Sub-Object: sub_obj_sky_pillar
    a.label("sub_obj_sky_pillar")
    a.emit_hex("4A 38 F5 50")
    a.bmi("pil_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("pil_draw")
    a.emit_hex("30 2D 00 48")
    a.bmi("pil_phase1")
    a.beq("pil_trigger_strike")
    a.emit_hex("53 6D 00 48")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.bra("pil_draw")
    a.label("pil_trigger_strike")
    a.move_w_imm_a5(0xFFFF, 0x48)
    a.emit_hex("04 6D 00 30 00 24")
    a.move_b_imm_a5(FX_ANIM_PILLAR, 0x5F)
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.movem_save(0xFFE0)
    a.emit_hex("2F 0D 20 0D 02 80 FF FF FC 00 34 2D 00 40 36 2D 00 44 2A 40")
    a.emit_hex("04 43 00 3E 20 3C 00 50 02 00")
    a.move_l_lbl_to_d("sub_obj_once_fx", 1)
    a.emit_hex("78 00 7A 00 3C 3C 00 51 7E 00")
    a.bsr("spawn_mod_obj")
    a.emit_hex("06 43 00 36 20 3C 00 70 03 00 3C 3C 00 50")
    a.bsr("spawn_mod_obj")
    a.emit_hex("2A 5F")
    a.movem_rest(0x07FF)
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.bra("pil_draw")
    a.label("pil_phase1")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("pil_draw")
    a.jmp_abs(FN_OBJ_DESTROY)
    a.label("pil_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)

    # 8. Sub-Object: sub_obj_mod_clone
    a.label("sub_obj_mod_clone")
    a.emit_hex("4A 38 F5 50")
    a.bmi("cln_draw")
    a.emit_hex("4A 38 F5 5A")
    a.bne("cln_draw")
    a.emit_hex("30 2D 00 48")
    a.ble("cln_transform")
    a.emit_hex("53 6D 00 48")
    a.emit_hex("20 2D 00 10 D1 AD 00 40 20 2D 00 14 D1 AD 00 44")
    a.emit_hex("30 2D 00 40")
    a.bsr("clamp_x_d0")
    a.emit_hex("3B 40 00 40 30 2D 00 9C B0 6D 00 44")
    a.bge("cln_y_ok")
    a.emit_hex("3B 6D 00 9C 00 44")
    a.clr_w_a5(0x46)
    a.label("cln_y_ok")
    a.cmpi_w_a5(0, 0x4A)
    a.bne("cln_tick")
    a.emit_hex("20 2D 00 10 E6 80 91 AD 00 10 20 2D 00 14 E6 80 91 AD 00 14")
    a.label("cln_tick")
    a.clr_b_a5(0x6A)
    a.jsr_abs(FN_FX_ANIM_TICK)
    a.cmpi_b_a5(1, 0x60)
    a.bne("cln_draw")
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.label("cln_draw")
    a.emit_hex("20 0D E0 88 D0 6D 00 48 02 40 00 03")
    a.beq("cln_skip_draw")
    a.jsr_abs(FN_DRAW_SPRITE)
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)
    a.label("cln_skip_draw")
    a.jsr_abs(FN_CHECK_COLLIDE)
    a.jmp_abs(FN_OBJ_RENDER_RET)
    a.label("cln_transform")
    a.cmpi_w_a5(1, 0x4A)
    a.beq("cln_vanish")
    a.emit_hex("06 6D 00 30 00 24 04 6D 00 22 00 44")
    a.emit_hex("2B 6D 00 4C 00 10 2B 6D 00 54 00 14")
    a.emit_hex("0C AD 00 02 00 00 00 14")
    a.bge("cln_use_diag")
    a.move_b_imm_a5(FX_ANIM_ARROW, 0x5F)
    a.bra("cln_finish_xfm")
    a.label("cln_use_diag")
    a.move_b_imm_a5(FX_ANIM_DIAG, 0x5F)
    a.label("cln_finish_xfm")
    a.clr_b_a5(0x59)
    a.move_b_imm_a5(0xFF, 0x5B)
    a.clr_b_a5(0x60)
    a.move_l_lbl_to_d("sub_obj_diag_bolt", 0)
    a.emit_hex("2B 40 00 00")
    a.jmp_lbl("sub_obj_diag_bolt")
    a.label("cln_vanish")
    a.jmp_abs(FN_OBJ_DESTROY)

    # 9. Fighter Hook 1: mod_st15 (Rush Combo: parametric dash_speed, wave_speed, toggles)
    a.label("mod_st15")
    a.emit_hex("2B 6D 00 9C 00 44")
    a.cmpi_w_a5(0x0014, 0x20)
    a.bne("st15_orig")
    if rush.get("enabled", True):
        a.movem_save(0xFFE0)
        dash_fx = _f1616(rush.get("dash_speed", 3.25))
        if dash_fx != 0:
            a.move_l_imm_d(dash_fx, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq("st15_add_x")
            a.emit_hex("44 80")
            a.label("st15_add_x")
            a.emit_hex("D1 AD 00 40 30 2D 00 40")
            a.bsr("clamp_x_d0")
            a.emit_hex("3B 40 00 40")
        if rush.get("spawn_wave", True):
            a.cmpi_b_a5(0, 0x5B)
            a.bne("st15_chk_spark")
            a.emit_hex("08 2D 00 00 00 59")
            a.beq("st15_chk_spark")
            a.emit_hex("4A 6D 01 04")
            a.bne("st15_chk_spark")
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 1C")
            a.move_l_imm_d(_f1616(rush.get("wave_speed", 5.25)), 4)
            a.cmpi_b_a5(0, 0x61)
            a.beq("st15_w_r")
            a.emit_hex("44 84 04 42 00 18")
            a.bra("st15_w_go")
            a.label("st15_w_r")
            a.emit_hex("06 42 00 18")
            a.label("st15_w_go")
            a.emit_hex("7A 00 7C 00 1C 2D 00 61 E1 4E 00 46 00 4E")
            a.emit_hex("20 3C 00 40 01 00")
            a.move_l_lbl_to_d("sub_obj_once_fx", 1)
            a.emit_hex("7E 00")
            a.bsr("spawn_mod_obj")
        a.label("st15_chk_spark")
        if rush.get("sparks", True):
            a.emit_hex("10 2D 00 5B 02 40 00 03")
            a.bne("st15_done")
            a.jsr_abs(FN_DASH_SPARK)
        a.label("st15_done")
        a.movem_rest(0x07FF)
    a.label("st15_orig")
    a.jmp_abs(0x01A2F8)

    # 10. Fighter Hook 2: mod_st17 (236+B Projectile / 236+A Blink + Clones)
    a.label("mod_st17")
    a.cmpi_w_a5(0x0014, 0x20)
    a.bne("st17_orig")
    if blink.get("enabled", True):
        a.cmpi_b_a5(2, 0x4C)
        a.beq("st17_blink_entry")

    if proj.get("enabled", True) and proj.get("muzzle_flash", True):
        a.cmpi_b_a5(1, 0x59)
        a.bne("st17_orig")
        a.cmpi_b_a5(0, 0x5B)
        a.bne("st17_orig")
        a.movem_save(0xFFE0)
        a.emit_hex("34 2D 00 40")
        a.cmpi_b_a5(0, 0x61)
        a.beq("st17_b_r")
        a.emit_hex("04 42 00 18")
        a.bra("st17_b_go")
        a.label("st17_b_r")
        a.emit_hex("06 42 00 18")
        a.label("st17_b_go")
        a.emit_hex("36 2D 00 9C 04 43 00 26 20 3C 00 70 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00 3C 3C 00 50 7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
    a.bra("st17_orig")

    if blink.get("enabled", True):
        a.label("st17_blink_entry")
        a.cmpi_b_a5(0xA5, 0x5F)
        a.beq("st17_blink_run")
        a.move_b_imm_a5(0xA5, 0x5F)
        a.jsr_abs(FN_RESET_ANIM)
        a.movem_save(0xFFE0)
        a.emit_hex("34 2D 00 40 36 2D 00 9C 20 3C 00 40 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00 3C 3C 00 4F 7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.jmp_abs(FN_FIGHTER_EXIT)

        a.label("st17_blink_run")
        a.cmpi_b_a5(1, 0x60)
        a.bne("st17_chk_f1")
        a.jsr_abs(FN_TO_NEUTRAL)
        a.jmp_abs(FN_FIGHTER_EXIT)

        a.label("st17_chk_f1")
        a.cmpi_b_a5(1, 0x59)
        a.bne("st17_done")
        a.cmpi_b_a5(0, 0x5B)
        a.bne("st17_done")

        a.movem_save(0xFFE0)
        a.emit_hex("11 FC 00 0B A0 30")
        if blink.get("spawn_clones", True):
            c1_dly = max(4, min(40, int(blink.get("clone1_delay", 14))))
            c2_dly = max(4, min(40, int(blink.get("clone2_delay", 17))))
            arr_spd = _f1616(blink.get("arrow_speed", 7.0))
            diag_vx = _f1616(float(blink.get("arrow_speed", 7.0)) * 0.75)

            a.emit_hex("34 2D 00 40 36 2D 00 9C")
            a.emit_hex("7C 00 1C 2D 00 61 E1 4E 00 46 00 4B")
            a.emit_hex("20 3C 00 40 01 00")
            a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
            a.emit_hex("28 3C FF FC 80 00")
            a.cmpi_b_a5(0, 0x61)
            a.beq("st17_c1_vx")
            a.emit_hex("44 84")
            a.label("st17_c1_vx")
            a.emit_hex("7A 00")
            a.move_w_imm_d(c1_dly, 7)
            a.bsr("spawn_mod_obj")
            a.move_l_imm_d(arr_spd, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq("st17_c1_dir")
            a.emit_hex("44 80")
            a.label("st17_c1_dir")
            a.emit_hex("23 40 00 4C")
            a.clr_l_a1(0x54)

            a.emit_hex("20 3C 00 40 02 00 28 3C 00 02 80 00")
            a.cmpi_b_a5(0, 0x61)
            a.beq("st17_c2_vx")
            a.emit_hex("44 84")
            a.label("st17_c2_vx")
            a.emit_hex("2A 3C FF F8 C0 00")
            a.move_w_imm_d(c2_dly, 7)
            a.bsr("spawn_mod_obj")
            a.move_l_imm_d(diag_vx, 0)
            a.cmpi_b_a5(0, 0x61)
            a.beq("st17_c2_dir")
            a.emit_hex("44 80")
            a.label("st17_c2_dir")
            a.emit_hex("23 40 00 4C")
            a.move_l_imm_a1(0x0003C000, 0x54)

        tp_dist = max(16, min(140, int(blink.get("teleport_behind_dist", 52))))
        a.bsr("find_enemy")
        a.emit_hex("20 0A")
        a.beq("st17_tp_done")
        a.emit_hex("30 2A 00 40 B0 6D 00 40")
        a.blt("st17_enemy_left")
        a.emit(0x0640, tp_dist)  # ADDI.W #tp_dist, D0
        a.bsr("clamp_x_d0")
        a.emit_hex("3B 40 00 40")
        a.clr_w_a5(0x42)
        a.move_b_imm_a5(1, 0x61)
        a.emit_hex("00 6D 08 00 00 24")
        a.bra("st17_tp_flash")
        a.label("st17_enemy_left")
        a.emit(0x0440, tp_dist)  # SUBI.W #tp_dist, D0
        a.bsr("clamp_x_d0")
        a.emit_hex("3B 40 00 40")
        a.clr_w_a5(0x42)
        a.move_b_imm_a5(0, 0x61)
        a.emit_hex("02 6D F7 FF 00 24")
        a.label("st17_tp_flash")
        a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 24 20 3C 00 70 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00 3C 3C 00 50 7E 00")
        a.bsr("spawn_mod_obj")
        a.label("st17_tp_done")
        a.movem_rest(0x07FF)
        a.label("st17_done")
        a.jmp_abs(FN_FIGHTER_EXIT)

    a.label("st17_orig")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01A436)

    # 11. Fighter Hook 3: mod_st22 (Air 236+B Parametric 1..3 Diagonal Bolts)
    a.label("mod_st22")
    a.cmpi_w_a5(0x0014, 0x20)
    a.bne("st22_orig")
    if air.get("enabled", True):
        a.cmpi_b_a5(1, 0x60)
        a.bne("st22_chk_fire")
        a.jmp_abs(0x01B13E)
        a.label("st22_chk_fire")
        a.cmpi_b_a5(3, 0x59)
        a.bne("st22_exit")
        bc = max(1, min(3, int(air.get("bolt_count", 3))))
        a.cmpi_b_a5(0, 0x5B)
        a.beq("st22_b1")
        if bc >= 2:
            a.cmpi_b_a5(3, 0x5B)
            a.beq("st22_b2")
        if bc >= 3:
            a.cmpi_b_a5(6, 0x5B)
            a.beq("st22_b3")
        a.bra("st22_exit")

        a.label("st22_b1")
        a.movem_save(0xFFE0)
        a.emit_hex("20 3C 00 70 01 00")
        a.move_l_imm_d(_f1616(air.get("bolt1_vx", 5.5)), 4)
        a.move_l_imm_d(_f1616(air.get("bolt1_vy", 4.25)), 5)
        a.bra("st22_do_spawn")
        if bc >= 2:
            a.label("st22_b2")
            a.movem_save(0xFFE0)
            a.emit_hex("20 3C 00 70 02 00")
            a.move_l_imm_d(_f1616(air.get("bolt2_vx", 4.25)), 4)
            a.move_l_imm_d(_f1616(air.get("bolt2_vy", 4.75)), 5)
            a.bra("st22_do_spawn")
        if bc >= 3:
            a.label("st22_b3")
            a.movem_save(0xFFE0)
            a.emit_hex("20 3C 00 70 03 00")
            a.move_l_imm_d(_f1616(air.get("bolt3_vx", 3.0)), 4)
            a.move_l_imm_d(_f1616(air.get("bolt3_vy", 5.25)), 5)

        a.label("st22_do_spawn")
        a.emit_hex("34 2D 00 40 36 2D 00 44 04 43 00 18")
        a.cmpi_b_a5(0, 0x61)
        a.beq("st22_r")
        a.emit_hex("44 84 04 42 00 12")
        a.bra("st22_go")
        a.label("st22_r")
        a.emit_hex("06 42 00 12")
        a.label("st22_go")
        a.emit_hex("7C 00 1C 2D 00 61 E1 4E 00 46 00 4A")
        a.move_l_lbl_to_d("sub_obj_diag_bolt", 1)
        a.emit_hex("7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.label("st22_exit")
        a.jmp_abs(FN_FIGHTER_EXIT)
    a.label("st22_orig")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01AFCE)

    # 12. Fighter Hook 4A: mod_enter_st21 (22+B Sky Pillar vs 22+A Heal)
    a.label("mod_enter_st21")
    a.move_b_imm_a5(0x21, 0x5D)
    a.cmpi_w_a5(0x0014, 0x20)
    a.bne("ent21_orig")
    if heal.get("enabled", True):
        a.emit_hex("08 2D 00 06 00 73")
        a.bne("ent21_is_heal")
        a.emit_hex("08 2D 00 06 00 72")
        a.bne("ent21_is_heal")
    a.move_b_imm_a5(0x00, 0x4C)
    a.move_b_imm_a5(0xA6, 0x5F)
    a.jmp_abs(0x018F0C)
    if heal.get("enabled", True):
        a.label("ent21_is_heal")
        a.move_b_imm_a5(0x02, 0x4C)
        a.move_b_imm_a5(0xA7, 0x5F)
        a.jmp_abs(0x018F0C)
    a.label("ent21_orig")
    a.move_b_imm_a5(0xA6, 0x5F)
    a.jmp_abs(0x018F0C)

    # 13. Fighter Hook 4B: mod_st21 (Sky Pillar + Fusion Heal)
    a.label("mod_st21")
    a.cmpi_w_a5(0x0014, 0x20)
    a.bne("st21_orig")
    a.cmpi_b_a5(1, 0x60)
    a.bne("st21_active")
    a.jsr_abs(FN_TO_NEUTRAL)
    a.jmp_abs(FN_FIGHTER_EXIT)

    a.label("st21_active")
    if heal.get("enabled", True):
        a.cmpi_b_a5(2, 0x4C)
        a.beq("st21_heal_branch")

    if sky.get("enabled", True):
        a.cmpi_b_a5(0, 0x5B)
        a.bne("st21_exit")
        if sky.get("antenna_flash", True):
            a.cmpi_b_a5(0, 0x59)
            a.beq("st21_antenna_flash")
        a.cmpi_b_a5(1, 0x59)
        a.beq("st21_spawn_target")
        a.bra("st21_exit")

        if sky.get("antenna_flash", True):
            a.label("st21_antenna_flash")
            a.movem_save(0xFFE0)
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 44 20 3C 00 70 03 00")
            a.move_l_lbl_to_d("sub_obj_once_fx", 1)
            a.emit_hex("78 00 7A 00 3C 3C 00 50 7E 00")
            a.bsr("spawn_mod_obj")
            a.movem_rest(0x07FF)
            a.bra("st21_exit")

        a.label("st21_spawn_target")
        a.movem_save(0xFFE0)
        a.emit_hex("11 FC 00 09 A0 30")
        fix_off = max(16, min(200, int(sky.get("fixed_offset_x", 96))))
        if sky.get("track_enemy", True):
            a.bsr("find_enemy")
            a.emit_hex("20 0A")
            a.beq("st21_no_enemy")
            a.emit_hex("34 2A 00 40 36 2A 00 9C")
            a.bra("st21_spawn_pil")
        a.label("st21_no_enemy")
        a.emit_hex("34 2D 00 40")
        a.cmpi_b_a5(0, 0x61)
        a.beq("st21_fix_r")
        a.emit(0x0442, fix_off)
        a.bra("st21_fix_y")
        a.label("st21_fix_r")
        a.emit(0x0642, fix_off)
        a.label("st21_fix_y")
        a.emit_hex("36 2D 00 9C")
        a.label("st21_spawn_pil")
        warn_f = max(2, min(40, int(sky.get("warning_frames", 10))))
        a.emit_hex("20 3C 00 70 01 00")
        a.move_l_lbl_to_d("sub_obj_sky_pillar", 1)
        a.emit_hex("78 00 7A 00 3C 3C 00 48")
        a.move_w_imm_d(warn_f, 7)
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra("st21_exit")

    if heal.get("enabled", True):
        merge_d = max(24, min(120, int(heal.get("clone_merge_dist", 72))))
        heal_hp = max(1, min(120, int(heal.get("heal_hp", 26))))
        heal_sp = max(0, min(150, int(heal.get("spirit_cost", 24))))
        merge_vx = _f1616(merge_d / 11.0)
        merge_vx_neg = _f1616(-(merge_d / 11.0))

        a.label("st21_heal_branch")
        a.cmpi_b_a5(0, 0x5B)
        a.bne("st21_exit")
        a.cmpi_b_a5(1, 0x59)
        a.beq("st21_heal_spawn_clones")
        a.cmpi_b_a5(3, 0x59)
        a.beq("st21_heal_merge_burst")
        a.bra("st21_exit")

        a.label("st21_heal_spawn_clones")
        a.movem_save(0xFFE0)
        a.emit_hex("11 FC 00 0D A0 30")
        a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
        a.emit_hex("36 2D 00 9C")
        a.emit_hex("34 2D 00 40")
        a.emit(0x0442, merge_d)
        a.move_l_imm_d(merge_vx, 4)
        a.emit_hex("7A 00 3C 3C 00 4D 20 3C 00 40 01 00 3E 3C 00 0B")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(1, 0x4A)
        a.emit_hex("34 2D 00 40")
        a.emit(0x0642, merge_d)
        a.move_l_imm_d(merge_vx_neg, 4)
        a.emit_hex("3C 3C 01 4D 20 3C 00 40 02 00 3E 3C 00 0B")
        a.bsr("spawn_mod_obj")
        a.move_w_imm_a1(1, 0x4A)
        a.movem_rest(0x07FF)
        a.bra("st21_exit")

        a.label("st21_heal_merge_burst")
        a.movem_save(0xFFE0)
        a.emit_hex("34 2D 00 40 36 2D 00 9C 20 3C 00 40 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00 3C 3C 00 4C 7E 00")
        a.bsr("spawn_mod_obj")
        a.emit_hex("30 2D 00 78")
        a.emit(0x0640, heal_hp)
        a.emit_hex("0C 40 00 DF")
        a.ble("st21_hp_ok")
        a.emit_hex("30 3C 00 DF")
        a.label("st21_hp_ok")
        a.emit_hex("3B 40 00 78 3B 40 00 7A 30 2D 00 B8")
        a.emit(0x0440, heal_sp)
        a.bge("st21_sp_ok")
        a.emit_hex("70 00")
        a.label("st21_sp_ok")
        a.emit_hex("3B 40 00 B8")
        a.movem_rest(0x07FF)

    a.label("st21_exit")
    a.jmp_abs(FN_FIGHTER_EXIT)
    a.label("st21_orig")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01AF00)

    # 14. Fighter Hook 5: mod_st23 (626+A Ultimate Super Storm)
    a.label("mod_st23")
    a.cmpi_w_a5(0x0014, 0x20)
    a.bne("st23_orig")
    if sup.get("enabled", True):
        lev_h = max(0, min(48, int(sup.get("levitate_height", 24))))
        vol_vx = _f1616(sup.get("volley_speed", 7.25))

        a.cmpi_b_a5(1, 0x60)
        a.bne("st23_active")
        a.emit_hex("3B 6D 00 9C 00 44")
        a.clr_w_a5(0x46)
        a.jsr_abs(FN_TO_NEUTRAL)
        a.jmp_abs(FN_FIGHTER_EXIT)

        a.label("st23_active")
        a.cmpi_b_a5(0, 0x59)
        a.bne("st23_chk_land")
        if lev_h > 0:
            a.emit_hex("30 2D 00 9C")
            a.emit(0x0440, lev_h)
            a.emit_hex("B0 6D 00 44")
            a.bge("st23_f0_voice")
            a.emit_hex("04 6D 00 03 00 44")
        a.label("st23_f0_voice")
        a.cmpi_b_a5(0, 0x5B)
        a.bne("st23_exit")
        a.emit_hex("11 FC 00 0C A0 30")
        a.movem_save(0xFFE0)
        a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 28 20 3C 00 70 03 00")
        a.move_l_lbl_to_d("sub_obj_once_fx", 1)
        a.emit_hex("78 00 7A 00 3C 3C 00 50 7E 00")
        a.bsr("spawn_mod_obj")
        a.movem_rest(0x07FF)
        a.bra("st23_exit")

        a.label("st23_chk_land")
        a.cmpi_b_a5(6, 0x59)
        a.bne("st23_chk_triggers")
        a.emit_hex("30 2D 00 44 06 40 00 04 B0 6D 00 9C")
        a.ble("st23_land_set")
        a.emit_hex("30 2D 00 9C")
        a.label("st23_land_set")
        a.emit_hex("3B 40 00 44")
        a.clr_w_a5(0x46)
        a.bra("st23_exit")

        a.label("st23_chk_triggers")
        a.cmpi_b_a5(0, 0x5B)
        a.bne("st23_exit")
        if sup.get("wave1_clones", True):
            a.cmpi_b_a5(1, 0x59)
            a.beq("st23_f1_3clones")
        if sup.get("wave2_volley", True):
            a.cmpi_b_a5(4, 0x59)
            a.beq("st23_f4_wave2")
        a.bra("st23_exit")

        if sup.get("wave1_clones", True):
            a.label("st23_f1_3clones")
            a.movem_save(0xFFE0)
            a.move_l_lbl_to_d("sub_obj_mod_clone", 1)
            a.emit_hex("7C 00 1C 2D 00 61 E1 4E 00 46 00 4B")

            # Clone 1
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 12 28 3C FF FA 00 00")
            a.cmpi_b_a5(0, 0x61); a.beq("s23_c1vx"); a.emit_hex("44 84")
            a.label("s23_c1vx")
            a.emit_hex("2A 3C FF F9 00 00 20 3C 00 40 01 00 3E 3C 00 0F")
            a.bsr("spawn_mod_obj")
            a.move_l_imm_d(_f1616(float(sup.get("volley_speed", 7.25)) * 0.9), 0)
            a.cmpi_b_a5(0, 0x61); a.beq("s23_c1v"); a.emit_hex("44 80")
            a.label("s23_c1v")
            a.emit_hex("23 40 00 4C")
            a.move_l_imm_a1(0x00028000, 0x54)

            # Clone 2
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 10 28 3C 00 08 80 00")
            a.cmpi_b_a5(0, 0x61); a.beq("s23_c2vx"); a.emit_hex("44 84")
            a.label("s23_c2vx")
            a.emit_hex("2A 3C FF FD 80 00 20 3C 00 40 02 00 3E 3C 00 0D")
            a.bsr("spawn_mod_obj")
            a.move_l_imm_d(vol_vx, 0)
            a.cmpi_b_a5(0, 0x61); a.beq("s23_c2v"); a.emit_hex("44 80")
            a.label("s23_c2v")
            a.emit_hex("23 40 00 4C")
            a.clr_l_a1(0x54)

            # Clone 3
            a.emit_hex("34 2D 00 40 36 2D 00 9C 04 43 00 08 28 3C FF F8 00 00")
            a.cmpi_b_a5(0, 0x61); a.beq("s23_c3vx"); a.emit_hex("44 84")
            a.label("s23_c3vx")
            a.emit_hex("2A 3C 00 02 00 00 20 3C 00 40 03 00 3E 3C 00 11")
            a.bsr("spawn_mod_obj")
            a.move_l_imm_d(vol_vx, 0)
            a.cmpi_b_a5(0, 0x61); a.beq("s23_c3v"); a.emit_hex("44 80")
            a.label("s23_c3v")
            a.emit_hex("23 40 00 4C")
            a.clr_l_a1(0x54)
            a.movem_rest(0x07FF)
            a.bra("st23_exit")

        if sup.get("wave2_volley", True):
            a.label("st23_f4_wave2")
            a.movem_save(0xFFE0)
            a.move_l_lbl_to_d("sub_obj_diag_bolt", 1)
            a.emit_hex("34 2D 00 40")
            a.move_l_imm_d(vol_vx, 4)
            a.cmpi_b_a5(0, 0x61)
            a.beq("s23_w2r")
            a.emit_hex("44 84 04 42 00 12")
            a.bra("s23_w2go")
            a.label("s23_w2r")
            a.emit_hex("06 42 00 12")
            a.label("s23_w2go")
            a.emit_hex("7C 00 1C 2D 00 61 E1 4E 00 46 00 4A 36 2D 00 9C 04 43 00 46 2A 3C 00 02 80 00 20 3C 00 70 01 00 7E 00")
            a.bsr("spawn_mod_obj")
            a.emit_hex("7C 00 1C 2D 00 61 E1 4E 00 46 00 02 36 2D 00 9C 04 43 00 2A 7A 00 20 3C 00 70 02 00 7E 00")
            a.bsr("spawn_mod_obj")
            a.emit_hex("36 2D 00 9C 04 43 00 10 7A 00 20 3C 00 70 03 00 7E 00")
            a.bsr("spawn_mod_obj")
            a.movem_rest(0x07FF)

        a.label("st23_exit")
        a.jmp_abs(FN_FIGHTER_EXIT)

    a.label("st23_orig")
    a.cmpi_b_a5(1, 0x60)
    a.jmp_abs(0x01B14C)

    code, labels = a.link()
    assert len(code) <= 0x1000, f"Parametric 68000 Engine exceeded 4KB limit: {len(code)}B"
    return code, labels
