"""End-to-End Verification Suite for Refactored Battle-Lobby Custom Rooms, Multi-AI & Minimal Mod Sync.

Verifies every layer with real `online_server/server.py`, real `MultiSeatAIRuntime`, real `.yyhchar`/`.yyhstage`
mods, and real compiled `yyh_hd.dll` + `genesis_plus_gx_hd.dll` rollback netplay processes:
  1. Minimal creation (name + password only), mode switching (1v1/2v2/1v3/ffa), seat claim/spectator/AI/scenarios
  2. Minimal Mod Scoping + On-Demand Chunked Host->Guest Relay + Zero-ROM/Zero-Exe Security Audit
  3. Live 2v2 (2 Humans + 2 Neural AIs via Host MultiSeatAIRuntime over UDP Relay, 60ms RTT) -> 0-Desync
  4. Live 1v3 (2 Humans + 2 1994 ROM CPUs over UDP Relay, 50ms RTT) -> 0-Desync
  5. Live Modded 1v1 (2 real .yyhchar fighters + 1 real 11.8MB .yyhstage synced via Relay!) -> 0-Desync
  6. Solo Host + 3 AIs (1v3 local_ai) + UnifiedLauncherController room mod API smoke
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import math
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import launcher_api as lapi  # noqa: E402
import netplay_client as npc  # noqa: E402
import play_vs_ai as pva  # noqa: E402
from online_server.anti_cheat import OFFICIAL_JP_ROM_CRC32, OFFICIAL_JP_ROM_SHA256  # noqa: E402
from online_server.server import OnlineLobbyServer  # noqa: E402

ROM_PATH = ROOT / "roms" / "YuYuHakusho_MakyouToitsusen_Japan.md"
CHAR_MOD_A = ROOT / "char_mods" / "kof_terry.yyhchar"
CHAR_MOD_B = ROOT / "char_mods" / "karasu.yyhchar"
STAGE_MOD_A = ROOT / "stage_mods" / "cyber_rooftop.yyhstage"


class ServerThread:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.srv: OnlineLobbyServer | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.ready = threading.Event()
        self.http_port = 0
        self.udp_port = 0
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.srv = OnlineLobbyServer(
            db_path=self.db_path,
            http_host="127.0.0.1",
            http_port=0,
            udp_host="127.0.0.1",
            udp_port=0,
            public_relay_host="127.0.0.1",
        )
        self.loop.run_until_complete(self.srv.start())
        self.http_port = self.srv.http_port
        self.udp_port = self.srv.udp_port
        self.ready.set()
        try:
            self.loop.run_forever()
        finally:
            self.loop.run_until_complete(self.srv.stop())
            self.loop.close()

    def start(self) -> str:
        self._thread.start()
        assert self.ready.wait(10.0), "Server failed to start"
        return f"http://127.0.0.1:{self.http_port}"

    def stop(self) -> None:
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=5.0)


def run_netplay_group(cfgs: list[tuple[Path, Path]], timeout: float = 90.0) -> list[tuple[int, dict[str, Any]]]:
    procs = [npc.spawn_netplay_process(cfg, python_exe=sys.executable) for cfg, _ in cfgs]
    results: list[tuple[int, dict[str, Any]]] = []
    for p, (_, res_path) in zip(procs, cfgs):
        rc = p.wait(timeout=timeout)
        obj = json.loads(res_path.read_text(encoding="utf-8")) if res_path.is_file() else {}
        results.append((rc, obj))
    return results


def start_multi_ai_bridge(ctrl: lapi.UnifiedLauncherController, match: dict[str, Any]) -> int:
    """Use the REAL production UnifiedLauncherController._start_room_multi_ai_server TCP bridge!"""
    mode = str(match.get("mode") or "1v1")
    neural_seats = list(match.get("neural_ai_seats") or [])
    return ctrl._start_room_multi_ai_server(mode, neural_seats)


def relay_upload_file(host_cli: npc.NetplayClient, sha: str, path: Path, chunk_size: int = 512 * 1024) -> None:
    raw = path.read_bytes()
    total_bytes = len(raw)
    total_chunks = max(1, math.ceil(total_bytes / chunk_size))
    for ci in range(total_chunks):
        part = raw[ci * chunk_size : (ci + 1) * chunk_size]
        res = host_cli.upload_room_mod_chunk(
            sha256=sha,
            chunk_index=ci,
            total_chunks=total_chunks,
            total_bytes=total_bytes,
            data_b64=base64.b64encode(part).decode("ascii"),
        )
        assert res.get("ok"), res


def mod_meta_from_file(mod_type: str, mod_id: str, path: Path, *, pin: bool = True) -> dict[str, Any]:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest().lower()
    meta: dict[str, Any] = {
        "id": mod_id,
        "type": mod_type,
        "name": mod_id,
        "sha256": sha,
        "size_bytes": len(raw),
        "pinned": pin,
    }
    if mod_type == "char":
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            d = json.loads(zf.read("character.json").decode("utf-8"))
            prof = d.get("profile") or {}
            meta["name"] = str(prof.get("name") or mod_id)
            meta["project_kind"] = str(d.get("project_kind") or "original")
            if d.get("vanilla_slot"):
                meta["vanilla_slot"] = int(d["vanilla_slot"])
    else:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            d = json.loads(zf.read("stage.json").decode("utf-8"))
            meta["name"] = str(d.get("name") or mod_id)
            meta["base_stage_id"] = int(d.get("base_stage_id", 6))
    return meta


def compile_room_match_assets(
    match: dict[str, Any],
    mod_paths_by_sha: dict[str, Path],
    work_dir: Path,
) -> tuple[str | None, str | None, dict[int, str], dict[int, str]]:
    """Deterministically compile char_mods_plan & stage_mod from peer's local/cached files."""
    work_dir.mkdir(parents=True, exist_ok=True)
    mod_patch_path: str | None = None
    mod_names: dict[int, str] = {}
    mod_ids: dict[int, str] = {}
    plan = list(match.get("char_mods_plan") or [])
    if plan:
        entries: list[tuple[int, Path]] = []
        for item in plan:
            slot = int(item["slot"])
            sha = str(item["sha256"]).lower()
            fp = mod_paths_by_sha[sha]
            entries.append((slot, fp))
            mod_names[slot + 1] = str(item.get("name") or item.get("mod_id") or fp.stem)[:12]
            mod_ids[slot + 1] = str(item.get("mod_id") or fp.stem)
        used_van = {int(x) for x in (match.get("used_vanilla_slots") or [])}
        patched_path = pva.prepare_runtime_multi_mod_patch(entries, used_van, ROM_PATH, OFFICIAL_JP_ROM_CRC32)
        assert patched_path is not None and patched_path.is_file()
        iso_patch = work_dir / f"patch_{match['match_id']}.yyhpatch"
        shutil.copy2(patched_path, iso_patch)
        mod_patch_path = str(iso_patch)

    stage_mod_dir: str | None = None
    st_mod = match.get("stage_mod")
    if isinstance(st_mod, dict) and st_mod.get("sha256"):
        st_fp = mod_paths_by_sha[str(st_mod["sha256"]).lower()]
        ext_dir, _ = pva.extract_stage_mod_for_runtime(st_fp)
        assert ext_dir is not None and ext_dir.is_dir()
        stage_mod_dir = str(ext_dir)
    return mod_patch_path, stage_mod_dir, mod_names, mod_ids


def main() -> None:
    assert ROM_PATH.is_file(), f"Missing ROM: {ROM_PATH}"
    assert CHAR_MOD_A.is_file() and CHAR_MOD_B.is_file() and STAGE_MOD_A.is_file(), (
        "Expected local sample mods for E2E verification"
    )

    tmp = Path(tempfile.mkdtemp(prefix="yyh_custom_room_e2e_"))
    st = ServerThread(tmp / "custom_room_lobby.db")
    base_url = st.start()
    print(f"[E2E-ROOM] Server started: {base_url} | UDP Relay: 127.0.0.1:{st.udp_port}")
    ctrl = lapi.UnifiedLauncherController(auth_token="custom-room-e2e")

    try:
        host = npc.NetplayClient(base_url, identity_path=tmp / "host.json")
        guest = npc.NetplayClient(base_url, identity_path=tmp / "guest.json")
        assert host.login("房主_Host").get("ok") and guest.login("访客_Guest").get("ok")

        # ------------------------------------------------------------------
        # SUITE 1: Minimal Creation + Battle-Lobby Customization
        # ------------------------------------------------------------------
        print("\n=== SUITE 1: Minimal Room Creation, Modes (1v1/2v2/1v3/ffa), Seats & AI ===")
        cr = host.create_room(name="实战大厅风格房", password="2026", rom_crc32=OFFICIAL_JP_ROM_CRC32)
        assert cr.get("ok"), cr
        room = cr["room"]
        assert room["mode"] == "1v1" and room["has_password"] is True
        assert room["host_mod_pool"] == [] and room["required_mods"] == []
        code = room["invite_code"]

        # Guest cannot join with wrong password; joins cleanly with right password
        assert not guest.join_room(invite_code=code, password="bad", rom_crc32=OFFICIAL_JP_ROM_CRC32).get("ok")
        jr = guest.join_room(invite_code=code, password="2026", rom_crc32=OFFICIAL_JP_ROM_CRC32)
        assert jr.get("ok"), jr
        assert jr["room"]["seats"][1]["kind"] == "human" and jr["room"]["seats"][1]["player_id"] == guest.player["player_id"]

        # Switch modes freely: 1v1 -> 2v2 -> 1v3 -> ffa -> 2v2
        for m in ("2v2", "1v3", "ffa", "2v2"):
            ur = host.update_room(mode=m)
            assert ur.get("ok") and ur["room"]["mode"] == m and len(ur["room"]["seats"]) == 4, ur
            # Both humans must be preserved across mode switches!
            pids = {s["player_id"] for s in ur["room"]["seats"] if s["kind"] == "human"}
            assert host.player["player_id"] in pids and guest.player["player_id"] in pids, pids

        # Guest stands up to spectator and re-claims seat 2, then back to seat 1
        assert guest.update_room(move_to_spectator=True).get("ok")
        assert guest.update_room(claim_seat=2).get("ok")
        ur_c = guest.update_room(claim_seat=1)
        assert ur_c.get("ok") and ur_c["room"]["seats"][1]["player_id"] == guest.player["player_id"]

        # Host places AI via quick scenario and tweaks seat 3 style
        ur_sc = host.update_room(scenario_brains=["human", "human", "v22_pro", "v22_casual"])
        assert ur_sc.get("ok")
        assert ur_sc["room"]["seats"][2]["kind"] == "ai" and ur_sc["room"]["seats"][2]["brain"] == "v22_pro"
        assert ur_sc["room"]["seats"][3]["kind"] == "ai" and ur_sc["room"]["seats"][3]["brain"] == "v22_casual"
        assert host.update_room(seat_op={"seat": 2, "action": "set_style", "style_id": 2}).get("ok")
        print("  [PASS] Minimal creation, mode switching (1v1/2v2/1v3/ffa), seat claim/spectator, AI placement & quick scenarios!")

        # ------------------------------------------------------------------
        # SUITE 2: Minimal Mod Scoping + Chunked On-Demand Relay + Security Audit
        # ------------------------------------------------------------------
        print("\n=== SUITE 2: Minimal Mod Scoping + On-Demand Chunked Host->Guest Relay + Security ===")
        m_terry = mod_meta_from_file("char", "kof_terry", CHAR_MOD_A, pin=True)
        m_karasu = mod_meta_from_file("char", "karasu", CHAR_MOD_B, pin=True)
        m_stage = mod_meta_from_file("stage", "cyber_rooftop", STAGE_MOD_A, pin=True)

        # Host puts 3 mods into pool, equips ONLY terry (P1) & cyber_rooftop (Stage), leaving karasu unused!
        u_pool = host.update_room(
            set_mod_pool=[m_terry, m_karasu, m_stage],
            fighter_spec="mod:kof_terry",
            stage_spec="stage_mod:cyber_rooftop",
        )
        assert u_pool.get("ok"), u_pool
        rm = u_pool["room"]
        req_ids = {(x["type"], x["id"]) for x in rm["required_mods"]}
        assert req_ids == {("char", "kof_terry"), ("stage", "cyber_rooftop")}, f"Unused pool mod leaked into required_mods: {req_ids}"
        assert len(rm["host_mod_pool"]) == 3
        guest_seat = rm["seats"][1]
        assert set(guest_seat["missing_shas"]) == {m_terry["sha256"], m_stage["sha256"]}, guest_seat["missing_shas"]

        # Guest cannot ready until syncing ONLY the 2 required mods
        blk = guest.update_room(ready=True)
        assert not blk.get("ok") and blk.get("code") == "mod_not_synced", blk

        # Security check: forged archive containing .exe MUST be rejected by server!
        bad_buf = io.BytesIO()
        with zipfile.ZipFile(bad_buf, "w") as zf:
            zf.writestr("character.json", '{"id":"evil"}')
            zf.writestr("payload.exe", b"MZ\x90\x00evil")
        bad_bytes = bad_buf.getvalue()
        bad_sha = hashlib.sha256(bad_bytes).hexdigest().lower()
        assert host.update_room(add_mod={"id": "evil", "type": "char", "name": "Evil", "sha256": bad_sha, "size_bytes": len(bad_bytes), "pinned": True}).get("ok")
        bad_up = host.upload_room_mod_chunk(
            sha256=bad_sha, chunk_index=0, total_chunks=1, total_bytes=len(bad_bytes),
            data_b64=base64.b64encode(bad_bytes).decode("ascii"),
        )
        assert not bad_up.get("ok"), f"Security audit MUST reject .exe inside relayed mod: {bad_up}"
        assert host.update_room(remove_mod={"type": "char", "id": "evil"}).get("ok")

        # Guest requests & downloads ONLY terry (363 KB) and cyber_rooftop (11.8 MB) — karasu = 0 bytes!
        guest_cache = tmp / "guest_cache"
        guest_cache.mkdir(parents=True, exist_ok=True)
        guest_paths_by_sha: dict[str, Path] = {}
        for meta, src_fp in ((m_terry, CHAR_MOD_A), (m_stage, STAGE_MOD_A)):
            req_res = guest.request_room_mod(meta["sha256"])
            assert req_res.get("ok"), req_res
            relay_upload_file(host, meta["sha256"], src_fp)
            st_res = guest.room_mod_status(rm["room_id"], meta["sha256"])
            assert st_res.get("ok") and st_res["state"] == "ready", st_res
            ok_dl, dl_bytes, dl_err = guest.download_room_mod(rm["room_id"], meta["sha256"])
            assert ok_dl and dl_bytes is not None, dl_err
            assert hashlib.sha256(dl_bytes).hexdigest().lower() == meta["sha256"]
            ext = ".yyhstage" if meta["type"] == "stage" else ".yyhchar"
            dst_fp = guest_cache / f"{meta['sha256'][:16]}_{meta['id']}{ext}"
            dst_fp.write_bytes(dl_bytes)
            guest_paths_by_sha[meta["sha256"]] = dst_fp

        # Confirm karasu was NEVER requested or transferred!
        st_unused = guest.room_mod_status(rm["room_id"], m_karasu["sha256"])
        assert st_unused.get("ok") and st_unused["state"] == "idle", st_unused

        # Guest reports synced SHAs -> Ready now succeeds!
        assert guest.update_room(synced_shas=list(guest_paths_by_sha.keys()), ready=True).get("ok")
        print(f"  [PASS] Minimal mod scoping verified! Synced ONLY 2 required mods ({m_terry['size_bytes']//1024}KB + {m_stage['size_bytes']//1024}KB); unused karasu = 0 bytes; .exe payload blocked!")

        # ------------------------------------------------------------------
        # SUITE 3: Live 2v2 (2 Humans + 2 Neural AIs via Host MultiSeatAIRuntime, 60ms RTT)
        # ------------------------------------------------------------------
        print("\n=== SUITE 3: Live 2v2 (2 Humans + 2 Neural AIs over UDP Relay, 60ms RTT) ===")
        # Reset to vanilla fighters/stage first for pure Multi-AI test
        assert host.update_room(
            fighter_spec="20", stage_spec="6", set_mod_pool=[], rounds_to_win=1, input_delay=2,
            seat_op={"seat": 2, "action": "set_fighter", "fighter_spec": "16"},
        ).get("ok")
        assert host.update_room(seat_op={"seat": 3, "action": "set_fighter", "fighter_spec": "22"}).get("ok")
        assert guest.update_room(fighter_spec="34", ready=True).get("ok")

        s3 = host.start_room()
        assert s3.get("ok"), s3
        m3_host = s3["match"]
        m3_guest = guest.profile()["active_match"]
        assert m3_host["local_ai_mask"] == 0x0C and m3_guest["local_ai_mask"] == 0, (m3_host["local_ai_mask"], m3_guest["local_ai_mask"])
        assert m3_host["rom_cpu_mask"] == 0 and m3_guest["rom_cpu_mask"] == 0

        ai_port3 = start_multi_ai_bridge(ctrl, m3_host)
        try:
            r3_h, r3_g = tmp / "s3_host.json", tmp / "s3_guest.json"
            c3_h = npc.write_netplay_cfg(
                m3_host, rom_path=ROM_PATH, result_out=r3_h, chromeless=True, sound_on=False,
                ai_port=ai_port3, auto_script="fighter_a", max_frames=240,
                sim_rtt_ms=60, sim_jitter_ms=8, sim_loss_pct=2, cfg_path=tmp / "s3_host.cfg",
            )
            c3_g = npc.write_netplay_cfg(
                m3_guest, rom_path=ROM_PATH, result_out=r3_g, chromeless=True, sound_on=False,
                auto_script="fighter_b", max_frames=240,
                sim_rtt_ms=60, sim_jitter_ms=8, sim_loss_pct=2, cfg_path=tmp / "s3_guest.cfg",
            )
            (rc3_h, j3_h), (rc3_g, j3_g) = run_netplay_group([(c3_h, r3_h), (c3_g, r3_g)], timeout=75.0)
        finally:
            ctrl._stop_room_ai_server()

        assert rc3_h == 0 and rc3_g == 0, (rc3_h, rc3_g)
        assert not j3_h["desync_detected"] and not j3_g["desync_detected"]
        assert j3_h["frame0_hash"] == j3_g["frame0_hash"]
        assert j3_h["final_wram_hash"] == j3_g["final_wram_hash"]
        assert j3_h["checkpoints"] == j3_g["checkpoints"]
        assert j3_h["input_log_hex"] == j3_g["input_log_hex"]
        host.report_match(m3_host["match_id"], j3_h)
        rep3 = guest.report_match(m3_guest["match_id"], j3_g)
        assert rep3.get("settled") and rep3["settlement"]["status"] == "completed", rep3
        print(f"  [PASS] 2v2 (2 Humans + 2 Host-driven Neural AIs): 240f 0-desync | WRAM={j3_h['final_wram_hash']} | RB={j3_h['rollback_count']}/{j3_g['rollback_count']}")

        # ------------------------------------------------------------------
        # SUITE 4: Live 1v3 (2 Humans + 2 1994 ROM CPUs over UDP Relay, 50ms RTT)
        # ------------------------------------------------------------------
        print("\n=== SUITE 4: Live 1v3 (2 Humans + 2 1994 ROM CPUs over UDP Relay, 50ms RTT) ===")
        assert host.update_room(mode="1v3", scenario_brains=["human", "human", "rom_hard", "rom_normal"]).get("ok")
        assert guest.update_room(ready=True).get("ok")
        s4 = host.start_room()
        assert s4.get("ok"), s4
        m4_host = s4["match"]
        m4_guest = guest.profile()["active_match"]
        assert m4_host["mode"] == "1v3" and m4_host["teams"] == [1, 2, 2, 2]
        assert m4_host["rom_cpu_mask"] == 0x0C and m4_guest["rom_cpu_mask"] == 0x0C
        assert m4_host["local_ai_mask"] == 0 and m4_guest["local_ai_mask"] == 0

        r4_h, r4_g = tmp / "s4_host.json", tmp / "s4_guest.json"
        c4_h = npc.write_netplay_cfg(
            m4_host, rom_path=ROM_PATH, result_out=r4_h, chromeless=True, sound_on=False,
            auto_script="fighter_a", max_frames=240, sim_rtt_ms=50, sim_jitter_ms=6, sim_loss_pct=2, cfg_path=tmp / "s4_host.cfg",
        )
        c4_g = npc.write_netplay_cfg(
            m4_guest, rom_path=ROM_PATH, result_out=r4_g, chromeless=True, sound_on=False,
            auto_script="fighter_b", max_frames=240, sim_rtt_ms=50, sim_jitter_ms=6, sim_loss_pct=2, cfg_path=tmp / "s4_guest.cfg",
        )
        (rc4_h, j4_h), (rc4_g, j4_g) = run_netplay_group([(c4_h, r4_h), (c4_g, r4_g)], timeout=75.0)
        assert rc4_h == 0 and rc4_g == 0, (rc4_h, rc4_g)
        assert not j4_h["desync_detected"] and not j4_g["desync_detected"]
        assert j4_h["frame0_hash"] == j4_g["frame0_hash"]
        assert j4_h["final_wram_hash"] == j4_g["final_wram_hash"]
        assert j4_h["checkpoints"] == j4_g["checkpoints"]
        host.report_match(m4_host["match_id"], j4_h)
        rep4 = guest.report_match(m4_guest["match_id"], j4_g)
        assert rep4.get("settled") and rep4["settlement"]["status"] == "completed", rep4
        print(f"  [PASS] 1v3 (2 Humans + 2 1994 ROM CPUs): 240f 0-desync | WRAM={j4_h['final_wram_hash']} | RB={j4_h['rollback_count']}/{j4_g['rollback_count']}")

        # ------------------------------------------------------------------
        # SUITE 5: Live Modded 1v1 (2 Synced .yyhchar + 1 Synced 11.8MB .yyhstage -> 0-Desync!)
        # ------------------------------------------------------------------
        print("\n=== SUITE 5: Live Modded 1v1 (kof_terry vs karasu on cyber_rooftop via Relay, 50ms RTT) ===")
        assert host.update_room(
            mode="1v1",
            set_mod_pool=[m_terry, m_karasu, m_stage],
            fighter_spec="mod:kof_terry",
            stage_spec="stage_mod:cyber_rooftop",
            rounds_to_win=1,
            input_delay=2,
        ).get("ok")
        # Guest picks karasu from Host's curated pool! Now karasu becomes required -> sync karasu via Relay!
        assert guest.update_room(fighter_spec="mod:karasu").get("ok")
        rm5 = host.profile()["room"]
        assert guest.request_room_mod(m_karasu["sha256"]).get("ok")
        relay_upload_file(host, m_karasu["sha256"], CHAR_MOD_B)
        ok_k, k_bytes, k_err = guest.download_room_mod(rm5["room_id"], m_karasu["sha256"])
        assert ok_k and k_bytes is not None and hashlib.sha256(k_bytes).hexdigest().lower() == m_karasu["sha256"], k_err
        k_dst = guest_cache / f"{m_karasu['sha256'][:16]}_karasu.yyhchar"
        k_dst.write_bytes(k_bytes)
        guest_paths_by_sha[m_karasu["sha256"]] = k_dst

        assert guest.update_room(synced_shas=list(guest_paths_by_sha.keys()), ready=True).get("ok")
        s5 = host.start_room()
        assert s5.get("ok"), s5
        m5_host = s5["match"]
        m5_guest = guest.profile()["active_match"]
        assert len(m5_host["char_mods_plan"]) == 2 and m5_host["stage_mod"]["id"] == "cyber_rooftop"

        host_paths_by_sha = {
            m_terry["sha256"]: CHAR_MOD_A,
            m_karasu["sha256"]: CHAR_MOD_B,
            m_stage["sha256"]: STAGE_MOD_A,
        }
        hp5, hst5, hnames5, hids5 = compile_room_match_assets(m5_host, host_paths_by_sha, tmp / "h5")
        gp5, gst5, gnames5, gids5 = compile_room_match_assets(m5_guest, guest_paths_by_sha, tmp / "g5")
        # Verify Host & Guest compiled bit-identical .yyhpatch files from independent mod sources!
        assert hp5 and gp5 and Path(hp5).read_bytes() == Path(gp5).read_bytes(), "Host & Guest compiled .yyhpatch MUST be bit-identical!"

        r5_h, r5_g = tmp / "s5_host.json", tmp / "s5_guest.json"
        c5_h = npc.write_netplay_cfg(
            m5_host, rom_path=ROM_PATH, result_out=r5_h, chromeless=True, sound_on=False,
            mod_patch_path=Path(hp5), stage_mod_dir=Path(hst5) if hst5 else None, mod_names=hnames5, mod_ids=hids5,
            auto_script="fighter_a", max_frames=240, sim_rtt_ms=50, sim_jitter_ms=6, sim_loss_pct=2, cfg_path=tmp / "s5_host.cfg",
        )
        c5_g = npc.write_netplay_cfg(
            m5_guest, rom_path=ROM_PATH, result_out=r5_g, chromeless=True, sound_on=False,
            mod_patch_path=Path(gp5), stage_mod_dir=Path(gst5) if gst5 else None, mod_names=gnames5, mod_ids=gids5,
            auto_script="fighter_b", max_frames=240, sim_rtt_ms=50, sim_jitter_ms=6, sim_loss_pct=2, cfg_path=tmp / "s5_guest.cfg",
        )
        (rc5_h, j5_h), (rc5_g, j5_g) = run_netplay_group([(c5_h, r5_h), (c5_g, r5_g)], timeout=75.0)
        assert rc5_h == 0 and rc5_g == 0, (rc5_h, rc5_g)
        assert not j5_h["desync_detected"] and not j5_g["desync_detected"]
        assert j5_h["frame0_hash"] == j5_g["frame0_hash"]
        assert j5_h["final_wram_hash"] == j5_g["final_wram_hash"]
        assert j5_h["checkpoints"] == j5_g["checkpoints"]
        host.report_match(m5_host["match_id"], j5_h)
        rep5 = guest.report_match(m5_guest["match_id"], j5_g)
        assert rep5.get("settled") and rep5["settlement"]["status"] == "completed", rep5
        print(f"  [PASS] Modded 1v1 (kof_terry + karasu + cyber_rooftop synced via Relay): 240f 0-desync | WRAM={j5_h['final_wram_hash']} | RB={j5_h['rollback_count']}/{j5_g['rollback_count']}")

        # ------------------------------------------------------------------
        # SUITE 6: Solo Host + 3 AIs (1v3 local_ai) + Launcher API Room Mod Smoke
        # ------------------------------------------------------------------
        print("\n=== SUITE 6: Solo Host + 3 AIs (1v3 local_ai) + Launcher API Smoke ===")
        assert guest.leave_room().get("ok")
        assert host.update_room(
            mode="1v3",
            set_mod_pool=[],
            fighter_spec="20",
            stage_spec="6",
            scenario_brains=["human", "v50_crowd", "rom_hard", "rom_easy"],
        ).get("ok")
        s6 = host.start_room()
        assert s6.get("ok"), s6
        m6 = s6["match"]
        assert m6["transport"] == "local_ai" and m6["local_ai_mask"] == 0x02 and m6["rom_cpu_mask"] == 0x0C, m6
        ai_port6 = start_multi_ai_bridge(ctrl, m6)
        try:
            r6 = tmp / "s6_solo.json"
            c6 = npc.write_netplay_cfg(
                m6, rom_path=ROM_PATH, result_out=r6, chromeless=True, sound_on=False,
                ai_port=ai_port6, auto_script="fighter_a", max_frames=180, cfg_path=tmp / "s6_solo.cfg",
            )
            [(rc6, j6)] = run_netplay_group([(c6, r6)], timeout=60.0)
        finally:
            ctrl._stop_room_ai_server()
        assert rc6 == 0 and not j6["desync_detected"] and j6["confirmed_frames"] >= 180, (rc6, j6)
        rep6 = host.report_match(m6["match_id"], j6)
        assert rep6.get("settled") and rep6["settlement"]["status"] == "completed", rep6
        assert host.leave_room().get("ok")

        # Verify UnifiedLauncherController exposes room mod catalog & cache fields cleanly
        ctrl.online_client.identity_path = tmp / "lapi_id.json"
        ctrl.online_client.identity = npc.load_or_create_identity(tmp / "lapi_id.json")
        assert ctrl.online_connect(base_url, "联机房测试员").get("ok")
        st_api = ctrl.get_online_state()
        assert st_api["ok"] and isinstance(st_api["host_mod_catalog"], list) and len(st_api["host_mod_catalog"]) >= 3
        assert isinstance(st_api["local_mod_shas"], list) and isinstance(st_api["local_library_shas"], list)
        assert isinstance(st_api["room_mod_sync"], dict) and isinstance(st_api["room_mod_uploads"], dict)
        # Test micro-thumbnail builder for both char & stage mods!
        meta_c = ctrl._build_room_mod_meta("char", "kof_terry", pin=True)
        meta_s = ctrl._build_room_mod_meta("stage", "cyber_rooftop", pin=True)
        assert meta_c and meta_c["sha256"] == m_terry["sha256"] and len(meta_c.get("thumb_b64", "")) <= 28000
        assert meta_s and meta_s["sha256"] == m_stage["sha256"] and len(meta_s.get("thumb_b64", "")) <= 28000
        print(f"  [PASS] Solo Host + 3 AIs (1v3 local_ai) 180f settled | Launcher API catalog={len(st_api['host_mod_catalog'])} mods, micro-thumbs verified!")

        print("\n=====================================================================")
        print("  ALL 6 CUSTOM ROOM + MULTI-AI + MINIMAL MOD SYNC E2E SUITES PASSED!")
        print("=====================================================================")
    finally:
        ctrl.shutdown_all()
        st.stop()


if __name__ == "__main__":
    main()
