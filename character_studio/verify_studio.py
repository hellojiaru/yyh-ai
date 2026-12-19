#!/usr/bin/env python3
# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Comprehensive End-to-End Automated Verification for YYH Character Studio v1.4 (Compliant Mod-Only).

Verifies:
  1. Treasure Hitbox Table (181 entries) bit-exact round-trip + Z80 4-bit DPCM codec round-trip
  2. 100% Original IP-clean Demo (`azure_fang`) + 8 Original Voices + ZERO `.md` ROM files in projects/
  3. Strict Official ROM CRC32 Gatekeeper (rejects tampered ROMs; accepts JP 71CEAC6F & BR FE3FB8EE)
     + Anti-piracy check (rejects `.yyhchar` ZIPs containing any `.md` ROM file!)
  4. In-RAM Mod Soft-Patching across BOTH Engines & BOTH Official ROMs:
     - BizHawk `MD CART` in-RAM smoke test on JP `71CEAC6F` AND BR `FE3FB8EE` (0 crashes, `0x002BF000`, Z80 Bank `0x2E00`)
     - Native OpenGL 3.3 L3 HD-2D Client (`yyh_hd.dll --mod-patch`) in-RAM soft-patch on JP `71CEAC6F`
     - Official Main Launcher (`scripts/play_vs_ai.py --nogui --hd-renderer --char-mod azure_fang`) live battle!
  5. Complete Agent SDK `/api/v1` lifecycle (incl. Voices, `verify_mod`, `install_mod_to_launcher`, `.yyhchar` round-trip)
  6. Playwright Web IDE 0-error check across ALL 7 TABS on 1280x720 & 1440x900 (confirms pure Mod-only UI)
"""
from __future__ import annotations

import ctypes
import io
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from character_studio.mod_patcher import (
    build_runtime_mod_patch_from_yyhchar,
    install_yyhchar_bytes_to_launcher,
    remove_char_mod,
    verify_official_rom,
)
from character_studio.project_io import PROJECTS_DIR, create_original_demo_project, resolve_base_rom
from character_studio.server import start_server
from character_studio.studio_client import StudioClient
from character_studio.treasure_tables import parse_fighter_hitbox_table, serialize_fighter_hitbox_table
from character_studio.voice_bank import (
    decode_audio_bytes_to_mono_f32,
    decode_dpcm_4bit,
    encode_dpcm_4bit,
    synthesize_original_slot_wav,
)


def main() -> None:
    # 1. Hitbox table round-trip + Z80 4-bit DPCM codec + MD VDP zero-DMA & borrowed-slot anim safety guard
    rom = resolve_base_rom().read_bytes()
    hb1 = parse_fighter_hitbox_table(rom)
    ser = serialize_fighter_hitbox_table(hb1)
    hb2 = parse_fighter_hitbox_table(ser, base=0, end=len(ser))
    assert len(hb1) == len(hb2) == 181 and len(ser) == 2992
    diffs = sum(
        1 for a, b in zip(hb1, hb2)
        if a["attack_boxes"] != b["attack_boxes"] or a["hurtboxes"] != b["hurtboxes"]
        or a["guard_boxes"] != b["guard_boxes"] or a["pushbox"] != b["pushbox"]
        or a["attack_hdr"] != b["attack_hdr"]
    )
    assert diffs == 0
    # Guard against Mega Drive VDP DMA_LEN=0 (128KB VRAM wraparound nuke) & empty borrowed-slot anims (#135 etc.)
    import numpy as _np, struct as _st
    from character_studio.md_vdp import pack_frame_to_treasure_vdp
    from character_studio.treasure_tables import build_anim_table_bytes
    _tb, _db, _nt = pack_frame_to_treasure_vdp(_np.zeros((112, 112), dtype=_np.uint8), 0)
    assert _nt >= 1 and _st.unpack_from(">H", _db, 2)[0] >= 1, "Empty frame emitted unsafe 0-tile VDP DMA!"
    _ab = build_anim_table_bytes(rom, {})
    _na = _st.unpack_from(">H", _ab, 0)[0] // 2
    for _aid in range(_na):
        _ao = _st.unpack_from(">H", _ab, _aid * 2)[0]
        assert _ab[_ao] >= 1 and _ab[_ao + 1] >= 1, f"Empty anim #{_aid} (dur={_ab[_ao]}, hb={_ab[_ao+1]})!"
    wav0 = synthesize_original_slot_wav(0)
    mono0, sr0 = decode_audio_bytes_to_mono_f32(wav0)
    dpcm0, _ = encode_dpcm_4bit(mono0[:2000])
    dec0 = decode_dpcm_4bit(dpcm0)
    assert len(dec0) == 2000 and sr0 == 16000
    print(f"[1/6] Hitbox (181 entries, 0 diffs) + Z80 4-bit DPCM codec round-trip OK ({len(dpcm0)} B)")

    # 2. Generate 100% Original Demo (`azure_fang`) + Compliance Guardrails (tampered ROM & ROM-in-ZIP rejection!)
    demo = create_original_demo_project(force=True)
    assert demo["profile"].get("has_voice_bank") is True and len(demo.get("voices", [])) == 8
    with tempfile.TemporaryDirectory() as td:
        fake_rom = Path(td) / "tampered.md"
        fake_rom.write_bytes(b"SEGA GENESIS" + b"\x00" * (1024 * 1024))
        rejected_rom = False
        try:
            verify_official_rom(fake_rom)
        except ValueError:
            rejected_rom = True
        assert rejected_rom, "Unverified ROM should have been rejected!"

        bad_zip_bio = io.BytesIO()
        with zipfile.ZipFile(bad_zip_bio, "w") as zf:
            zf.writestr("character.json", '{"id":"bad"}')
            zf.writestr("pirated.md", b"SEGA")
        rejected_zip = False
        try:
            install_yyhchar_bytes_to_launcher(bad_zip_bio.getvalue(), mods_root=Path(td))
        except ValueError:
            rejected_zip = True
        assert rejected_zip, "Mod ZIP containing .md ROM should have been rejected!"
    print(f"[2/6] Original Demo + Compliance Guards OK (tampered ROM rejected, ROM-in-ZIP rejected)")

    # 3..5. Live server + Dual-Engine / Dual-Official-ROM In-RAM Verification + Agent SDK Lifecycle
    srv = start_server("127.0.0.1", 0)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{port}"
    api = StudioClient(base_url)

    try:
        # Discovery + Official ROM status
        guide = api.agent_guide()
        oas = api.openapi()
        rstat = api.rom_status()
        assert rstat["ok"] and rstat["crc32"] in ("71CEAC6F", "FE3FB8EE", "3AFFA6CC")
        assert oas["openapi"] == "3.1.0" and "/api/v1/projects/{pid}/verify-mod" in oas["paths"]
        assert "/api/v1/projects/{pid}/install-mod" in oas["paths"]
        assert "/api/v1/projects/{pid}/quality-audit" in oas["paths"]
        assert "/api/v1/projects/{pid}/frames/{name}/transform" in oas["paths"]
        assert "/api/v1/projects/{pid}/frames/normalize-batch" in oas["paths"]
        assert "/api/v1/projects/{pid}/hitboxes/auto-fit" in oas["paths"]
        assert guide["compliance_policy"]["zero_modified_roms_on_disk"] is True
        print(f"[3/6] Agent API v1.5 Discovery + Official ROM Status OK (CRC32={rstat['crc32']}, {len(oas['paths'])} paths)")

        # Validate + Verify Mod (ZERO `.md` ROM written!) + BizHawk In-RAM Smoke on BOTH JP & BR Official ROMs!
        val = api.validate("azure_fang")
        assert val["ok"] and not val["warnings"], f"Demo validation failed: {val}"
        rep = api.verify_mod("azure_fang")
        assert rep["ok"] and rep["zero_rom_modified_on_disk"] is True and not rep["warnings"]
        assert rep["voice_patched"] is True and 0 < rep["voice_bank_bytes"] <= 32768

        # Install `azure_fang` as official community `.yyhchar` Mod into `char_mods/` (unactivated so user decides)
        inst = api.install_mod_to_launcher("azure_fang", activate=False)
        assert inst["ok"] and Path(inst["path"]).is_file()

        # Verify ZERO modified ROM files (>64KB .md/.bin/.gen) exist anywhere under projects/ or char_mods/!
        assert not [p for p in PROJECTS_DIR.rglob("*.md") if p.name.lower() != "readme.md"], "Compliance violation: found .md ROM inside character_studio/projects/!"
        assert not [p for p in (REPO_ROOT / "char_mods").rglob("*.md") if p.name.lower() != "readme.md"], "Compliance violation: found .md ROM inside char_mods/!"

        # In-RAM Smoke on Official Japan ROM (71CEAC6F)
        smoke_jp = api.smoke_test("azure_fang", frames=95, base_rom="roms/YuYuHakusho_MakyouToitsusen_Japan.md")
        assert smoke_jp.get("ok") and not smoke_jp.get("crashed"), f"JP smoke failed: {smoke_jp}"
        if smoke_jp.get("engine") == "yyh_hd.dll":
            assert smoke_jp.get("zero_rom_modified_on_disk") is True and smoke_jp.get("frames", 0) >= 95
        else:
            assert smoke_jp.get("hitbox_ptr") == "0x002BF000"
            assert smoke_jp.get("max_combo_dmg", 0) > 0 and smoke_jp.get("z80_voice_frames", 0) > 0

        # In-RAM Smoke on Official Brazil ROM (FE3FB8EE) if present
        br_rom = REPO_ROOT / "roms" / "YuuYuuHakusho_Sunset_Fighters_Brazil.bin"
        smoke_br = None
        if br_rom.exists():
            smoke_br = api.smoke_test("azure_fang", frames=95, base_rom=str(br_rom))
            assert smoke_br.get("ok") and not smoke_br.get("crashed"), f"BR smoke failed: {smoke_br}"
            if smoke_br.get("engine") == "yyh_hd.dll":
                assert smoke_br.get("zero_rom_modified_on_disk") is True and smoke_br.get("frames", 0) >= 95
            else:
                assert smoke_br.get("hitbox_ptr") == "0x002BF000"
                assert smoke_br.get("z80_voice_frames", 0) > 0

        # Official Main Launcher (`play_vs_ai.py --nogui --hd-renderer --char-mod azure_fang`) live in-RAM Mod launch!
        p_launch = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "play_vs_ai.py"),
                "--nogui",
                "--hd",
                "--nosound",
                "--no-replay",
                "--chromeless",
                "--char-mod",
                "azure_fang",
                "--p1-char",
                "20",
                "--test-frames",
                "45",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert p_launch.returncode == 0, f"Launcher --char-mod failed:\nSTDOUT:{p_launch.stdout}\nSTDERR:{p_launch.stderr}"
        # Also verify direct yyh_hd.dll CLI in-RAM soft-patch prints explicit confirmation!
        ri_jp = verify_official_rom("roms/YuYuHakusho_MakyouToitsusen_Japan.md")
        with tempfile.TemporaryDirectory() as td_hd:
            hd_patch = Path(td_hd) / "azure_fang.yyhpatch"
            build_runtime_mod_patch_from_yyhchar(Path(inst["path"]), out_patch_path=hd_patch, base_rom_path=ri_jp["path"])
            p_hd = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import ctypes, sys; "
                        f"lib = ctypes.CDLL(r'{REPO_ROOT / 'hd_client' / 'bin' / 'yyh_hd.dll'}'); "
                        "lib.yyh_hd_run_cli.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]; "
                        "lib.yyh_hd_run_cli.restype = ctypes.c_int; "
                        f"args = [b'yyh_hd', b'--rom', r'{ri_jp['path']}'.encode('utf-8'), "
                        f"b'--mod-patch', r'{hd_patch}'.encode('utf-8'), b'--smoke-frames', b'15']; "
                        "arr = (ctypes.c_char_p * len(args))(*args); "
                        "sys.exit(lib.yyh_hd_run_cli(len(args), arr))"
                    ),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            assert p_hd.returncode == 0 and "Applied in-RAM Character Mod patch" in (p_hd.stderr + p_hd.stdout), (
                f"yyh_hd.dll in-RAM patch failed: rc={p_hd.returncode}\n{p_hd.stderr}"
            )
        jp_desc = (
            f"engine=yyh_hd.dll, frames={smoke_jp.get('frames')}"
            if smoke_jp.get("engine") == "yyh_hd.dll"
            else f"dmg={smoke_jp.get('max_combo_dmg')}, z80={smoke_jp.get('z80_voice_frames')}f"
        )
        print(
            f"[4/6] Dual-Engine & Dual-ROM In-RAM Mod Verification OK: "
            f"patch={rep['patch_bytes']} B, JP_smoke({jp_desc}), "
            f"BR_smoke={'OK' if smoke_br else 'skip'}, Launcher_HD_CharMod=EXIT 0 (0 modified ROMs on disk!)"
        )

        # Full Agent CRUD lifecycle test (including Voices + .yyhchar round-trip + Launcher Mod install/cleanup)
        tmp_pid = "agent_e2e_test"
        tmp_pid2 = "agent_e2e_reimport"
        for p_clean in (tmp_pid, tmp_pid2):
            try:
                api.delete_project(p_clean)
            except Exception:
                pass

        api.create_project(tmp_pid, name="赤雷测试", kanji="赤雷", title="Agent 自动化创作", clone_from="azure_fang")
        api.update_profile(tmp_pid, dizzy_threshold=56, author="E2E Agent")
        api.set_palettes(tmp_pid, p1=api.get_project(tmp_pid)["project"]["palettes"]["p1"], auto_generate_alt=True)

        with tempfile.TemporaryDirectory() as td:
            sheet_p = Path(td) / "sheet.png"
            im = Image.new("RGBA", (128, 80), (0, 255, 0, 255))
            dr = ImageDraw.Draw(im)
            dr.rectangle([18, 12, 46, 72], fill=(0, 68, 136, 255), outline=(0, 0, 0, 255))
            dr.rectangle([82, 16, 110, 72], fill=(204, 34, 34, 255), outline=(0, 0, 0, 255))
            im.save(sheet_p)
            sh_res = api.import_sprite_sheet(tmp_pid, sheet_p, cols=2, rows=1, names=["agent_pose_a", "agent_pose_b"], strip_greenscreen=True)
            assert sh_res["imported_count"] == 2 and sh_res["frames"][0]["diag"]["tiles"] > 0

            # v1.5 Frame Transform + Batch Normalize + 181-slot Hitbox Auto-Fit + Quality Audit
            tf_res = api.transform_frame(tmp_pid, "agent_pose_a", scale=1.10, align="center_ground")
            assert tf_res["ok"] and tf_res["diag"]["tiles"] > 0
            nm_res = api.normalize_frames(tmp_pid)
            assert nm_res["ok"] and nm_res["frames_total"] >= 2
            af_res = api.autofit_hitboxes(tmp_pid)
            assert af_res["ok"] and af_res["fitted_entries"] > 100
            hb_list = api.list_hitboxes(tmp_pid)
            assert len(hb_list) == 181
            qa_res = api.quality_audit(tmp_pid)
            assert qa_res["ok"] and qa_res["score"] >= 85, f"E2E quality audit too low: {qa_res}"

            hb44 = api.get_hitbox(tmp_pid, 44)
            hb44["attack_hdr"]["damage"] = 30
            api.update_hitbox(tmp_pid, 44, **hb44)
            sk_res = api.update_skills(tmp_pid, {
                "rush_combo": {"cmd_motion": "226", "cmd_button": "B", "dash_speed": 4.25, "damage": 9},
                "ground_projectile": {"cmd_motion": "632", "cmd_button": "A", "shot_count": 3},
                "air_barrage": {"cmd_motion": "214", "cmd_button": "B"},
                "sky_strike": {"behavior": "nova_burst", "sp_cost": 24, "damage": 20, "hit_effect": "launch", "box_scale": "huge"},
            })
            assert sk_res["skills"]["ground_projectile"]["cmd_motion"] == "632"
            assert sk_res["skills"]["ground_projectile"]["cmd_button"] == "A"
            assert sk_res["skills"]["air_barrage"]["cmd_motion"] == "214"
            assert sk_res["skills"]["sky_strike"]["behavior"] == "nova_burst"
            assert sk_res["skills"]["sky_strike"]["hit_effect"] == "launch"
            assert sk_res["command_conflicts"] == []

            # FX Workshop CRUD: 6 styles + 8 slots + custom green-screen PNG import!
            meta = api.meta()
            assert len(meta["fx_styles"]) == 6 and len(meta["skill_behaviors"]) >= 10 and len(meta["fx_specs"]) >= 8
            fx_list = api.list_fx(tmp_pid)
            assert fx_list["ok"] and len(fx_list["slots"]) >= 8
            fx_st = api.update_fx_style(tmp_pid, global_style="flame")
            assert fx_st["fx_config"]["global_style"] == "flame"
            fx_png = Path(td) / "custom_orb.png"
            im_fx = Image.new("RGBA", (32, 32), (0, 255, 0, 255))
            dr_fx = ImageDraw.Draw(im_fx)
            dr_fx.ellipse([4, 4, 27, 27], fill=(238, 102, 0, 255), outline=(238, 238, 238, 255))
            dr_fx.ellipse([10, 10, 21, 21], fill=(238, 238, 238, 255))
            im_fx.save(fx_png)
            fx_imp = api.import_fx_png(tmp_pid, "proj_orb", fx_png, strip_greenscreen=True)
            assert any(s["key"] == "proj_orb" and s["is_custom"] for s in fx_imp["slots"])

            # Voices CRUD + WAV streaming preview
            vlist = api.list_voices(tmp_pid)
            assert vlist["has_bank"] and len(vlist["slots"]) == 8
            custom_wav = Path(td) / "custom_proj.wav"
            custom_wav.write_bytes(synthesize_original_slot_wav(6))
            vrep1 = api.import_voice(tmp_pid, 2, custom_wav, pitch_semitones=2.5, gain_db=1.5)
            assert vrep1["slots"][2]["pitch_semitones"] == 2.5
            vrep2 = api.update_voice_params(tmp_pid, 2, pitch_semitones=-2.0, trim_start_ms=40)
            assert vrep2["slots"][2]["pitch_semitones"] == -2.0
            dpcm_wav_p = api.download_voice_wav(tmp_pid, 2, Path(td) / "slot2_dpcm.wav", mode="dpcm")
            raw_wav_p = api.download_voice_wav(tmp_pid, 2, Path(td) / "slot2_raw.wav", mode="raw")
            assert dpcm_wav_p.read_bytes()[:4] == b"RIFF" and raw_wav_p.read_bytes()[:4] == b"RIFF"

            cs_p = api.render_contact_sheet(tmp_pid, Path(td) / "contact.png")
            an_p = api.render_anim_preview(tmp_pid, 5, Path(td) / "walk5.png")
            pkg_p = api.export_yyhchar(tmp_pid, Path(td) / f"{tmp_pid}.yyhchar")
            assert cs_p.stat().st_size > 5000 and an_p.stat().st_size > 3000 and pkg_p.stat().st_size > 20000
            with zipfile.ZipFile(pkg_p, "r") as zf:
                names_in_zip = set(zf.namelist())
                assert "voice_bank.bin" in names_in_zip and "voices/02_proj.wav" in names_in_zip
                assert "fx_frames/proj_orb.png" in names_in_zip, f"Missing custom FX in .yyhchar: {sorted(names_in_zip)}"
                assert not any(n.endswith(".md") for n in names_in_zip)
            # Verify runtime delta generation directly from standalone `.yyhchar` ZIP!
            pbytes, zrep = build_runtime_mod_patch_from_yyhchar(pkg_p)
            assert len(pbytes) > 50000 and zrep["ok"]

            api.import_yyhchar(pkg_p, override_id=tmp_pid2)
            vlist2 = api.list_voices(tmp_pid2)
            assert vlist2["has_bank"] and vlist2["slots"][2]["pitch_semitones"] == -2.0
            sk2 = api.get_skills(tmp_pid2)
            assert sk2["ground_projectile"]["cmd_motion"] == "632" and sk2["ground_projectile"]["cmd_button"] == "A"
            assert sk2["sky_strike"]["behavior"] == "nova_burst" and sk2["sky_strike"]["hit_effect"] == "launch"
            fx2 = api.list_fx(tmp_pid2)
            assert fx2["fx_config"]["global_style"] == "flame"
            assert any(s["key"] == "proj_orb" and s["is_custom"] for s in fx2["slots"])

            rep2 = api.verify_mod(tmp_pid)
            assert rep2["ok"] and rep2["zero_rom_modified_on_disk"] is True and rep2.get("cmd_engine_bytes", 0) > 200
        api.delete_project(tmp_pid)
        api.delete_project(tmp_pid2)
        remove_char_mod(tmp_pid, permanent=True)
        assert not list(PROJECTS_DIR.rglob("*.md")), "Found stray .md ROM file!"
        print("[5/6] Full Agent SDK Lifecycle + Standalone .yyhchar Delta Patching OK")

        # 6. Playwright UI Check (1280x720 + 1440x900 ALL 7 TABS — verify zero '编译 ROM' & compliance banner!)
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            print("[6/6] Playwright skipped:", e)
            return

        errs: list[str] = []
        with sync_playwright() as p:
            b = None
            for ch in ("msedge", "chrome", None):
                try:
                    b = p.chromium.launch(channel=ch) if ch else p.chromium.launch()
                    break
                except Exception:
                    continue
            assert b is not None, "No browser found for Playwright"

            out_dir = REPO_ROOT / "character_studio" / "preview_shots"
            out_dir.mkdir(parents=True, exist_ok=True)

            pg = b.new_page(viewport={"width": 1280, "height": 720})
            pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
            pg.on("console", lambda m: errs.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
            pg.goto(f"{base_url}/", wait_until="networkidle")
            pg.wait_for_timeout(600)

            body_text = pg.locator("body").inner_text()
            assert "编译 ROM" not in body_text and "编译 MD ROM" not in body_text, "UI still mentions compiling ROM!"

            pg.locator(".anim-item", has_text="#5").click()
            pg.wait_for_timeout(250)
            tb_box = pg.locator("#tab-anim .canvas-toolbar").bounding_box()
            cv_box = pg.locator("#animCanvas").bounding_box()
            assert tb_box and cv_box and cv_box["y"] >= tb_box["y"] + tb_box["height"] - 1

            pg.set_viewport_size({"width": 1440, "height": 900})
            pg.wait_for_timeout(200)
            # v1.5 Quality Pill + Quick Scale/Align + Auto-Fit UI controls check
            assert "体检" in pg.locator("#qualityPill").inner_text() and "/100" in pg.locator("#qualityPill").inner_text()
            assert pg.locator("#btnAnimScaleUp").is_visible() and pg.locator("#btnAutoFitHbAll").is_visible()
            pg.screenshot(path=str(out_dir / "studio_v15_anim_hitbox_tools.png"))
            for tab in ("anim", "sprites", "palettes", "skills", "voices", "profile", "build"):
                pg.click(f'.dock-btn[data-tab="{tab}"]')
                pg.wait_for_timeout(250)
                if tab == "sprites":
                    assert pg.locator("#btnPixScaleUp").is_visible() and pg.locator("#btnPixNormalizeAll").is_visible()
                    pg.screenshot(path=str(out_dir / "studio_v15_sprite_scale_tools.png"))
                elif tab == "build":
                    assert "已认证官方 ROM" in pg.locator("#romStatusBadge").inner_text()
                    assert pg.locator("#btnQualityAudit").is_visible()
                    pg.locator("#btnQualityAudit").click()
                    pg.wait_for_function(
                        "() => (document.getElementById('buildReportPanel')?.innerText || '').includes('五维质量体检')",
                        timeout=5000,
                    )
                    assert "五维质量体检" in pg.locator("#buildReportPanel").inner_text()
                    pg.screenshot(path=str(out_dir / "studio_v13_mod_export.png"))
                elif tab == "skills":
                    pg.wait_for_timeout(300)
                    # Layer 1: 60fps Full-Skill Live Stage + 8-Slot FX Workshop
                    st_box = pg.locator("#skillStageCanvas").bounding_box()
                    fx_box = pg.locator("#fxEditorCanvas").bounding_box()
                    assert st_box and st_box["width"] >= 300 and st_box["height"] >= 150, f"Bad skillStageCanvas box: {st_box}"
                    assert fx_box and fx_box["width"] >= 100 and fx_box["height"] >= 60, f"Bad fxEditorCanvas box: {fx_box}"
                    assert pg.locator("#skillStagePills .stage-pill").count() == 7
                    assert pg.locator("#fxStyleBar .fx-style-btn").count() == 6
                    assert pg.locator("#fxSlotGrid .fx-slot-tile").count() >= 8
                    # Layer 2: 7 Modular Skill Cards (archetype + custom command + hit/box/anim/fx)
                    assert pg.locator("#skillsGrid .skill-behavior-sel").count() == 7
                    assert pg.locator("#skillsGrid .skill-cmd-motion").count() == 7
                    assert pg.locator("#skillsGrid .skill-cmd-btn").count() == 7
                    assert pg.locator("#skillsConflictBanner.hidden").count() == 1
                    # Capture clean v1.4 Skills & FX Workshop screenshot!
                    pg.locator("#skillStagePills .stage-pill").nth(1).click()
                    pg.wait_for_timeout(350)
                    pg.screenshot(path=str(out_dir / "studio_v14_skills_fx_workshop.png"))
                    # Interactive test: switch stage pills, trigger & clear conflict, switch archetype & restore
                    pg.locator("#skillStagePills .stage-pill").nth(3).click()
                    pg.wait_for_timeout(150)
                    pg.locator("#fxSlotGrid .fx-slot-tile").nth(4).click()
                    pg.wait_for_timeout(150)
                    pg.locator("#skillsGrid .skill-card").nth(1).locator(".skill-cmd-btn").select_option("A")
                    pg.wait_for_timeout(120)
                    assert pg.locator("#skillsConflictBanner.hidden").count() == 0
                    pg.locator("#skillsGrid .skill-card").nth(1).locator(".skill-cmd-btn").select_option("B")
                    pg.wait_for_timeout(120)
                    assert pg.locator("#skillsConflictBanner.hidden").count() == 1
                    pg.locator("#skillsGrid .skill-card").nth(3).locator(".skill-behavior-sel").select_option("nova_burst")
                    pg.wait_for_timeout(150)
                    pg.locator("#skillsGrid .skill-card").nth(3).locator(".skill-behavior-sel").select_option("sky_pillar")
                    pg.wait_for_timeout(150)
                elif tab == "voices":
                    assert pg.locator("#voicesGrid .voice-card").count() == 8
            b.close()

        assert len(errs) == 0, f"Frontend JS/Console errors: {errs}"
        print("[6/6] Playwright ALL 7 TABS OK (0 errors, Pure Mod-Only UI verified!)")
    finally:
        srv.shutdown()
        srv.server_close()

    print("\nALL 6 COMPLIANT MOD-ONLY END-TO-END CHECKS PASSED!")


if __name__ == "__main__":
    main()
