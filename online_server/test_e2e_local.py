"""End-to-End Local Verification Suite for YYH-NET Zero-ROM Multiplayer Stack.

Tests real compiled `yyh_hd.dll` + `genesis_plus_gx_hd.dll` processes playing over the live
`online_server/server.py` (HTTP/WS Lobby + Ranked Matchmaking + Async UDP Relay):
  1. Ed25519 Zero-PII Auth & signature verification
  2. Custom Rooms + Password + ROM CRC32 + Mod SHA-256 Handshake + Preset Quick-Chat + Live 3-Client (2P + Spectator) WAN Relay Rollback
  3. Official Ranked 1v1 Guardrails (blocks non-JP ROM & Mods) + Auto-Match + Real KO Match over UDP Relay + Dual-Client WRAM Consensus Elo Settlement
  4. Cheat Engine / Memory Tamper Instant Desync Detection & Match Voiding
  5. Zero-ROM AI-Bot 4-Frame Cadence Anti-Cheat Fingerprint Audit
  6. Rage-Quit / Plug-Pull Disconnect Adjudication via UDP Relay Liveness
  7. Syntax & Launcher API Smoke Check
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import netplay_client as npc  # noqa: E402
from online_server.anti_cheat import OFFICIAL_JP_ROM_CRC32, OFFICIAL_JP_ROM_SHA256  # noqa: E402
from online_server.server import OnlineLobbyServer  # noqa: E402

ROM_PATH = ROOT / "roms" / "YuYuHakusho_MakyouToitsusen_Japan.md"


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


def main() -> None:
    assert ROM_PATH.is_file(), f"Local ROM required for local E2E verification: {ROM_PATH}"
    rom_sha = npc.compute_file_sha256(ROM_PATH)
    assert rom_sha == OFFICIAL_JP_ROM_SHA256, f"Unexpected local ROM SHA-256: {rom_sha}"

    tmp = Path(tempfile.mkdtemp(prefix="yyh_e2e_online_"))
    st = ServerThread(tmp / "test_lobby.db")
    base_url = st.start()
    print(f"[E2E] Server started: {base_url} | UDP Relay: 127.0.0.1:{st.udp_port}")

    try:
        alice = npc.NetplayClient(base_url, identity_path=tmp / "alice.json")
        bob = npc.NetplayClient(base_url, identity_path=tmp / "bob.json")
        spec = npc.NetplayClient(base_url, identity_path=tmp / "spec.json")

        # ------------------------------------------------------------------
        # TEST 1: Zero-PII Ed25519 Authentication & Signature Rejection
        # ------------------------------------------------------------------
        print("\n=== TEST 1: Zero-PII Ed25519 Auth ===")
        bad_chal = alice._http("POST", "/api/net/auth/challenge", {"public_key_hex": alice.identity["public_key_hex"]})
        bad_login = alice._http("POST", "/api/net/auth/login", {
            "public_key_hex": alice.identity["public_key_hex"],
            "nonce": bad_chal["nonce"],
            "nickname": "Hacker",
            "signature_hex": "00" * 64,
        })
        assert not bad_login.get("ok"), "Forged signature MUST be rejected!"

        la = alice.login("幽助_Alice")
        lb = bob.login("户愚吕_Bob")
        ls = spec.login("观战_Spec")
        assert la.get("ok") and lb.get("ok") and ls.get("ok"), (la, lb, ls)
        assert la["player"]["elo"] == 1200 and lb["player"]["elo"] == 1200
        print(f"  [PASS] Authenticated Alice ({la['player']['player_id'][:8]}), Bob ({lb['player']['player_id'][:8]}), Spec ({ls['player']['player_id'][:8]}) | Forged sig rejected.")

        # ------------------------------------------------------------------
        # TEST 2: Custom Room + Minimal Mod Sync Gate + 3-Client (2P+Spec) WAN Relay
        # ------------------------------------------------------------------
        print("\n=== TEST 2: Custom Room + Minimal Mod Sync Gate + 2P+Spectator WAN Relay (80ms RTT / 5% Loss) ===")
        fake_mod = [{"id": "demo_mod", "type": "char", "name": "Demo", "sha256": "a" * 64, "size_bytes": 123456}]
        cr = alice.create_room(
            name="魔强切磋测试房",
            rom_crc32=OFFICIAL_JP_ROM_CRC32,
            password="1994",
            rounds_to_win=1,
            input_delay=2,
            fighter_id=4,
        )
        assert cr.get("ok"), cr
        code = cr["room"]["invite_code"]
        assert alice.update_room(set_mod_pool=fake_mod, fighter_spec="mod:demo_mod").get("ok")

        # Verify wrong password rejected
        r_bad_pwd = bob.join_room(invite_code=code, password="wrong", rom_crc32=OFFICIAL_JP_ROM_CRC32)
        assert not r_bad_pwd.get("ok") and r_bad_pwd.get("http_status") == 403, r_bad_pwd

        # Verify wrong ROM CRC32 rejected
        r_bad_rom = bob.join_room(invite_code=code, password="1994", rom_crc32="DEADBEEF")
        assert not r_bad_rom.get("ok") and r_bad_rom.get("code") == "rom_mismatch", r_bad_rom

        # Guest CAN join freely even without Host's mod, but cannot Ready until synced!
        r_ok_join = bob.join_room(invite_code=code, password="1994", rom_crc32=OFFICIAL_JP_ROM_CRC32, fighter_id=11)
        assert r_ok_join.get("ok"), r_ok_join
        r_unready_blk = bob.update_room(ready=True)
        assert not r_unready_blk.get("ok") and r_unready_blk.get("code") == "mod_not_synced" and len(r_unready_blk.get("missing_shas", [])) == 1, r_unready_blk

        # Once Guest syncs the required SHA (or Host switches back to vanilla), Ready succeeds!
        assert bob.update_room(synced_shas=[fake_mod[0]["sha256"]]).get("ok")
        assert alice.update_room(fighter_spec="20", set_mod_pool=[]).get("ok")

        # Verify free-text UGC chat blocked; preset quick phrase allowed
        r_bad_chat = bob.update_room(quick_phrase="illegal free text")
        assert not r_bad_chat.get("ok"), "Arbitrary quick phrase MUST be rejected"
        r_good_chat = bob.update_room(quick_phrase="ready", ready=True)
        assert r_good_chat.get("ok") and len(r_good_chat["room"]["quick_log"]) == 1, r_good_chat

        # Spectator joins the same room
        r_spec = spec.join_room(invite_code=code, password="1994", rom_crc32=OFFICIAL_JP_ROM_CRC32, as_spectator=True)
        assert r_spec.get("ok"), r_spec

        # Start match & launch 2 real players + 1 real spectator over live UDP Relay with 80ms RTT + 5% loss!
        start_res = alice.start_room()
        assert start_res.get("ok"), start_res
        m_alice = start_res["match"]
        m_bob = bob.profile()["active_match"]
        m_spec = dict(m_alice)
        m_spec["local_seat"] = -1

        res_a, res_b, res_s = tmp / "t2_a.json", tmp / "t2_b.json", tmp / "t2_s.json"
        cfg_a = npc.write_netplay_cfg(m_alice, rom_path=ROM_PATH, result_out=res_a, chromeless=True, sound_on=False,
                                      auto_script="fighter_a", max_frames=300, sim_rtt_ms=80, sim_jitter_ms=12, sim_loss_pct=5, cfg_path=tmp / "t2_a.cfg")
        cfg_b = npc.write_netplay_cfg(m_bob, rom_path=ROM_PATH, result_out=res_b, chromeless=True, sound_on=False,
                                      auto_script="fighter_b", max_frames=300, sim_rtt_ms=80, sim_jitter_ms=12, sim_loss_pct=5, cfg_path=tmp / "t2_b.cfg")
        cfg_s = npc.write_netplay_cfg(m_spec, rom_path=ROM_PATH, result_out=res_s, chromeless=True, sound_on=False,
                                      auto_script="none", max_frames=280, sim_rtt_ms=0, cfg_path=tmp / "t2_s.cfg")

        (rc_a, ja), (rc_b, jb), (rc_s, js) = run_netplay_group([(cfg_a, res_a), (cfg_b, res_b), (cfg_s, res_s)])
        assert rc_a == 0 and rc_b == 0 and rc_s == 0, (rc_a, rc_b, rc_s)
        assert not ja["desync_detected"] and not jb["desync_detected"] and not js["desync_detected"]
        assert ja["frame0_hash"] == jb["frame0_hash"] == js["frame0_hash"]
        assert ja["final_wram_hash"] == jb["final_wram_hash"]
        assert ja["checkpoints"] == jb["checkpoints"]
        assert ja["input_log_hex"] == jb["input_log_hex"]
        # Verify spectator checkpoints match P0/P1 up to frame 270!
        spec_cps = [cp for cp in js["checkpoints"] if cp[0] <= 270]
        p0_cps = [cp for cp in ja["checkpoints"] if cp[0] <= 270]
        assert spec_cps == p0_cps, (spec_cps, p0_cps)

        # Report room match & leave room
        alice.report_match(m_alice["match_id"], ja)
        rep2 = bob.report_match(m_bob["match_id"], jb)
        assert rep2.get("settled") and rep2["settlement"]["status"] == "completed", rep2
        alice.leave_room()
        bob.leave_room()
        spec.leave_room()
        print(f"  [PASS] 2P + Live Spectator WAN Relay Match: 300f 0-desync | RB={ja['rollback_count']}/{jb['rollback_count']} | RTT={ja['avg_rtt_ms']}ms | Spec 100% WRAM-matched!")

        # ------------------------------------------------------------------
        # TEST 3: Official Ranked 1v1 Auto-Match + Real KO + Dual-Client Consensus Elo
        # ------------------------------------------------------------------
        print("\n=== TEST 3: Official Ranked 1v1 Auto-Match + Real KO + Zero-ROM Consensus Elo ===")
        # Verify Ranked blocks non-JP ROM and blocks Mods
        blk_rom = alice.queue_ranked(rom_crc32="FE3FB8EE", rom_sha256="0" * 64, mod_manifest=[], fighter_id=4)
        assert not blk_rom.get("ok") and blk_rom.get("code") == "ranked_rom_invalid", blk_rom
        blk_mod = alice.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=fake_mod, fighter_id=4)
        assert not blk_mod.get("ok") and blk_mod.get("code") == "ranked_mods_forbidden", blk_mod

        # Both enter Ranked queue with official JP ROM & Zero-Mod -> instant auto-match!
        qa = alice.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=4, region="CN-East", rounds_to_win=1)
        assert qa.get("ok") and not qa.get("matched"), qa
        qb = bob.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=11, region="CN-East", rounds_to_win=1)
        assert qb.get("ok") and qb.get("matched"), qb

        rk_b = qb["match"]
        rk_a = alice.ranked_status()["match"]
        assert rk_a["match_id"] == rk_b["match_id"] and rk_a["ranked"] is True

        # Play REAL combat until natural M68K KO (Alice rush_ko vs Bob walk_in) over Relay with 60ms RTT + 3% loss!
        res_ra, res_rb = tmp / "t3_a.json", tmp / "t3_b.json"
        cfg_ra = npc.write_netplay_cfg(rk_a, rom_path=ROM_PATH, result_out=res_ra, chromeless=True, sound_on=False,
                                       auto_script="rush_ko", max_frames=3600, sim_rtt_ms=60, sim_jitter_ms=10, sim_loss_pct=3, cfg_path=tmp / "t3_a.cfg")
        cfg_rb = npc.write_netplay_cfg(rk_b, rom_path=ROM_PATH, result_out=res_rb, chromeless=True, sound_on=False,
                                       auto_script="walk_in", max_frames=3600, sim_rtt_ms=60, sim_jitter_ms=10, sim_loss_pct=3, cfg_path=tmp / "t3_b.cfg")

        t0 = time.time()
        (rc_ra, jra), (rc_rb, jrb) = run_netplay_group([(cfg_ra, res_ra), (cfg_rb, res_rb)], timeout=120.0)
        assert rc_ra == 0 and rc_rb == 0, (rc_ra, rc_rb)
        assert jra["status"] == "completed" and jrb["status"] == "completed", (jra["status"], jrb["status"])
        assert jra["winner_team"] == 1 and jrb["winner_team"] == 1, (jra["winner_team"], jrb["winner_team"])
        assert jra["final_wram_hash"] == jrb["final_wram_hash"] and jra["checkpoints"] == jrb["checkpoints"]

        r_sub_a = alice.report_match(rk_a["match_id"], jra)
        assert r_sub_a.get("ok") and not r_sub_a.get("settled")
        r_sub_b = bob.report_match(rk_b["match_id"], jrb)
        assert r_sub_b.get("ok") and r_sub_b.get("settled"), r_sub_b
        stl = r_sub_b["settlement"]
        assert stl["status"] == "completed" and stl["reason"] == "mutual_wram_consensus" and stl["winner_team"] == 1
        d_alice = stl["elo_delta"][alice.player["player_id"]]
        d_bob = stl["elo_delta"][bob.player["player_id"]]
        assert d_alice > 0 and d_bob < 0, (d_alice, d_bob)
        lb_all = alice.leaderboard(200)["leaderboard"]
        alice_row = next((x for x in lb_all if x["player_id"] == alice.player["player_id"]), None)
        assert alice_row is not None and alice_row["elo"] == 1200 + d_alice, (alice_row, d_alice)
        print(f"  [PASS] Real Ranked KO in {jra['confirmed_frames']} frames ({time.time()-t0:.1f}s) | WRAM Consensus={stl['final_wram_hash']} | Elo Alice {d_alice:+d}, Bob {d_bob:+d} | RB={jra['rollback_count']}/{jrb['rollback_count']}")

        # ------------------------------------------------------------------
        # TEST 4: Memory Tamper / Cheat Instant Desync Detection
        # ------------------------------------------------------------------
        print("\n=== TEST 4: Memory Tamper / Cheat Desync Detection ===")
        alice.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=4, region="CN-East", rounds_to_win=1)
        qb4 = bob.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=11, region="CN-East", rounds_to_win=1)
        rk4_b = qb4["match"]
        rk4_a = alice.ranked_status()["match"]

        res_4a, res_4b = tmp / "t4_a.json", tmp / "t4_b.json"
        cfg_4a = npc.write_netplay_cfg(rk4_a, rom_path=ROM_PATH, result_out=res_4a, chromeless=True, sound_on=False,
                                       auto_script="fighter_a", max_frames=180, sim_tamper_frame=45, cfg_path=tmp / "t4_a.cfg")
        cfg_4b = npc.write_netplay_cfg(rk4_b, rom_path=ROM_PATH, result_out=res_4b, chromeless=True, sound_on=False,
                                       auto_script="fighter_b", max_frames=180, sim_tamper_frame=0, cfg_path=tmp / "t4_b.cfg")

        (rc_4a, j4a), (rc_4b, j4b) = run_netplay_group([(cfg_4a, res_4a), (cfg_4b, res_4b)])
        assert rc_4a == 2 and rc_4b == 2, (rc_4a, rc_4b)
        assert j4a["desync_detected"] and j4b["desync_detected"] and j4a["desync_frame"] == 60
        alice.report_match(rk4_a["match_id"], j4a)
        stl4 = bob.report_match(rk4_b["match_id"], j4b)["settlement"]
        assert stl4["status"] == "desync" and stl4["elo_delta"][alice.player["player_id"]] == 0
        print(f"  [PASS] Memory tamper at f=45 caught instantaneously at checkpoint f={j4a['desync_frame']} | Match voided (Elo delta=0).")

        # ------------------------------------------------------------------
        # TEST 5: Zero-ROM AI-Bot 4-Frame Fingerprint Anti-Cheat Audit
        # ------------------------------------------------------------------
        print("\n=== TEST 5: Zero-ROM AI-Bot 4-Frame Fingerprint Audit ===")
        alice.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=4, region="CN-East", rounds_to_win=1)
        qb5 = bob.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=11, region="CN-East", rounds_to_win=1)
        rk5_b = qb5["match"]
        rk5_a = alice.ranked_status()["match"]

        res_5a, res_5b = tmp / "t5_a.json", tmp / "t5_b.json"
        cfg_5a = npc.write_netplay_cfg(rk5_a, rom_path=ROM_PATH, result_out=res_5a, chromeless=True, sound_on=False,
                                       auto_script="bot_4f", max_frames=240, cfg_path=tmp / "t5_a.cfg")
        cfg_5b = npc.write_netplay_cfg(rk5_b, rom_path=ROM_PATH, result_out=res_5b, chromeless=True, sound_on=False,
                                       auto_script="fighter_b", max_frames=240, cfg_path=tmp / "t5_b.cfg")

        (rc_5a, j5a), (rc_5b, j5b) = run_netplay_group([(cfg_5a, res_5a), (cfg_5b, res_5b)])
        assert rc_5a == 0 and rc_5b == 0
        alice.report_match(rk5_a["match_id"], j5a)
        stl5 = bob.report_match(rk5_b["match_id"], j5b)["settlement"]
        ac5 = stl5["anti_cheat_audit"]
        assert ac5["suspicious"] is True and "seat0:ai_4frame_cadence_lock" in ac5["flags"], ac5
        assert ac5["per_seat"]["seat1"]["risk_score"] == 0, ac5
        print(f"  [PASS] Zero-ROM Anti-Cheat caught 4-frame bot on seat0 (risk={ac5['risk_score']}, mod4={ac5['per_seat']['seat0']['dominant_mod4_ratio']}) while clearing human-like seat1 (risk=0)!")

        # ------------------------------------------------------------------
        # TEST 6: Rage-Quit / Plug-Pull Disconnect Adjudication via Relay Liveness
        # ------------------------------------------------------------------
        print("\n=== TEST 6: Rage-Quit / Plug-Pull Disconnect Adjudication ===")
        alice.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=4, region="CN-East", rounds_to_win=1)
        qb6 = bob.queue_ranked(rom_crc32=OFFICIAL_JP_ROM_CRC32, rom_sha256=OFFICIAL_JP_ROM_SHA256, mod_manifest=[], fighter_id=11, region="CN-East", rounds_to_win=1)
        rk6_b = qb6["match"]
        rk6_a = alice.ranked_status()["match"]

        res_6a, res_6b = tmp / "t6_a.json", tmp / "t6_b.json"
        cfg_6a = npc.write_netplay_cfg(rk6_a, rom_path=ROM_PATH, result_out=res_6a, chromeless=True, sound_on=False,
                                       auto_script="fighter_a", max_frames=1200, sim_rtt_ms=20, disconnect_timeout_ms=2200, cfg_path=tmp / "t6_a.cfg")
        cfg_6b = npc.write_netplay_cfg(rk6_b, rom_path=ROM_PATH, result_out=res_6b, chromeless=True, sound_on=False,
                                       auto_script="fighter_b", max_frames=1200, sim_rtt_ms=20, disconnect_timeout_ms=2200, cfg_path=tmp / "t6_b.cfg")

        pa = npc.spawn_netplay_process(cfg_6a, python_exe=sys.executable)
        pb = npc.spawn_netplay_process(cfg_6b, python_exe=sys.executable)
        time.sleep(1.5)
        pb.kill()  # Bob pulls the plug mid-match!
        pb.wait()
        pa.wait(timeout=20.0)
        j6a = json.loads(res_6a.read_text(encoding="utf-8"))
        assert j6a["status"] == "disconnect", j6a

        stl6 = alice.report_match(rk6_a["match_id"], j6a, claim_disconnect=True)["settlement"]
        assert stl6["status"] == "disconnect_forfeit" and stl6["winner_team"] == 1, stl6
        assert stl6["players_after"][bob.player["player_id"]]["disconnects"] == 1
        print(f"  [PASS] Plug-pull detected via UDP Relay liveness! Alice awarded forfeit win (Elo {stl6['elo_delta'][alice.player['player_id']]:+d}), Bob disconnects=1.")

        # ------------------------------------------------------------------
        # TEST 7: 4-Player 2v2 Team Player Star-Relay Rollback (4 live yyh_hd.dll processes!)
        # ------------------------------------------------------------------
        print("\n=== TEST 7: 4-Player 2v2 Team Player UDP Relay Rollback (4 Live Instances, 60ms RTT) ===")
        carol = npc.NetplayClient(base_url, identity_path=tmp / "carol.json")
        dave = npc.NetplayClient(base_url, identity_path=tmp / "dave.json")
        assert carol.login("藏马_Carol").get("ok") and dave.login("飞影_Dave").get("ok")

        r4 = alice.create_room(name="4人2v2开黑房", mode="2v2", rom_crc32=OFFICIAL_JP_ROM_CRC32, stage=6, rounds_to_win=1, input_delay=2, transport="relay", fighter_id=4)
        assert r4.get("ok"), r4
        code4 = r4["room"]["invite_code"]
        assert bob.join_room(invite_code=code4, rom_crc32=OFFICIAL_JP_ROM_CRC32, fighter_id=11).get("ok")
        assert carol.join_room(invite_code=code4, rom_crc32=OFFICIAL_JP_ROM_CRC32, fighter_id=2).get("ok")
        assert dave.join_room(invite_code=code4, rom_crc32=OFFICIAL_JP_ROM_CRC32, fighter_id=5).get("ok")
        assert bob.update_room(ready=True).get("ok") and carol.update_room(ready=True).get("ok") and dave.update_room(ready=True).get("ok")
        s4 = alice.start_room()
        assert s4.get("ok"), s4

        m4_list = [
            s4["match"],
            bob.profile()["active_match"],
            carol.profile()["active_match"],
            dave.profile()["active_match"],
        ]
        scripts4 = ["fighter_a", "fighter_b", "walk_in", "rush_ko"]
        cfgs4 = []
        for idx, (m4, sc4) in enumerate(zip(m4_list, scripts4)):
            rp4 = tmp / f"t7_p{idx}.json"
            cp4 = npc.write_netplay_cfg(m4, rom_path=ROM_PATH, result_out=rp4, chromeless=True, sound_on=False,
                                        auto_script=sc4, max_frames=240, sim_rtt_ms=60, sim_jitter_ms=8, sim_loss_pct=2, cfg_path=tmp / f"t7_p{idx}.cfg")
            cfgs4.append((cp4, rp4))
        res4 = run_netplay_group(cfgs4, timeout=60.0)
        hashes4 = [obj["final_wram_hash"] for _, obj in res4]
        cps4 = [obj["checkpoints"] for _, obj in res4]
        for idx, (rc4, obj4) in enumerate(res4):
            assert rc4 == 0 and not obj4["desync_detected"], (idx, rc4, obj4)
        assert len(set(hashes4)) == 1 and all(c == cps4[0] for c in cps4), (hashes4, cps4)
        for cli in (alice, bob, carol, dave):
            cli.leave_room()
        print(f"  [PASS] 4-Player 2v2 Relay Rollback: all 4 peers 240f 0-desync | WRAM={hashes4[0]} | RB={[o['rollback_count'] for _, o in res4]}")

        # ------------------------------------------------------------------
        # TEST 8: Unified Desktop Launcher API (/api/v1/online/*) Live Smoke
        # ------------------------------------------------------------------
        print("\n=== TEST 8: Unified Desktop Launcher API Online Integration ===")
        import launcher_api as lapi
        ctrl = lapi.UnifiedLauncherController(auth_token="e2e-test-token")
        try:
            ctrl.online_client.identity_path = tmp / "launcher_id.json"
            ctrl.online_client.identity = npc.load_or_create_identity(tmp / "launcher_id.json")
            conn_res = ctrl.online_connect(base_url, "启动器测试员")
            assert conn_res.get("ok"), conn_res
            st_api = ctrl.get_online_state()
            assert st_api["ok"] and st_api["server_online"] and st_api["logged_in"], st_api
            assert st_api["ranked_rom_ok"] is True, st_api
            assert len(st_api["leaderboard"]) >= 2, st_api
            print(f"  [PASS] launcher_api connected to {base_url} | ranked_rom_ok=True | leaderboard={len(st_api['leaderboard'])} players.")
        finally:
            ctrl.shutdown_all()

        print("\n============================================================")
        print("  ALL 8 END-TO-END LOCAL MULTIPLAYER TESTS PASSED 100%!")
        print("============================================================")
    finally:
        st.stop()


if __name__ == "__main__":
    main()
