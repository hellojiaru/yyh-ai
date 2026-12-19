# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
"""Unified Local HTTP API Server for the YYH Electron Desktop Client.

Reuses 100% of the battle, AI, ROM, mod, replay, gamepad, and updater engine in
`scripts/play_vs_ai.py` without touching Tkinter, and lazily hosts all three
web-based Mod Studios (`character_studio`, `hd_studio`, `stage_studio`) in
background daemon threads on demand.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import copy
import hashlib
import io
import json
import math
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import play_vs_ai as pva  # noqa: E402
import netplay_client as npc  # noqa: E402

# Optional test/sandbox environment overrides (never touches real workspace settings/mods when set)
if os.environ.get("YYH_USER_SETTINGS_PATH", "").strip():
    pva.SETTINGS_PATH = Path(os.environ["YYH_USER_SETTINGS_PATH"].strip())
if os.environ.get("YYH_CHAR_MODS_DIR", "").strip():
    pva.CHAR_MODS_DIR = Path(os.environ["YYH_CHAR_MODS_DIR"].strip())
if os.environ.get("YYH_HD_PACKS_DIR", "").strip():
    pva.HD_PACKS_DIR = Path(os.environ["YYH_HD_PACKS_DIR"].strip())
if os.environ.get("YYH_STAGE_MODS_DIR", "").strip():
    pva.STAGE_MODS_DIR = Path(os.environ["YYH_STAGE_MODS_DIR"].strip())
import vanilla_rom_assets as vra  # noqa: E402
from launcher_help import _build_help_sections  # noqa: E402
from multi_ai_runtime import MultiSeatAIRuntime, resolve_brain_ckpt_and_params  # noqa: E402
from platform_runtime import platform_tag  # noqa: E402
from multiplayer_config import (  # noqa: E402
    BRAIN_CATALOG,
    BRAIN_DESC_PILL,
    BRAIN_INFO,
    DEVICE_KEYS,
    KB2_PRESET_NUMPAD,
    KB2_PRESET_TKL,
    MATCH_MODES,
    MODE_ACTIVE_SLOTS,
    QUICK_SCENARIOS,
    TEAM_META,
    MultiGamepadPoller,
    SeatConfig,
    brain_supports_style,
    default_seats_for_mode,
    find_kb_collisions,
    resolve_seat_devices,
)


# ---- Static Metadata for Fighter Profiles (Cosmetic UI Enrichment) ----------
VANILLA_FIGHTER_META: dict[str, dict[str, Any]] = {
    "20": {"hp": 88, "sp": 90, "bio_zh": "招牌灵丸中远距牵制、散弹灵光弹与灵光冲锋，全能型主角斗士。", "bio_en": "Signature Spirit Gun zoning & balanced rushdown protagonist.", "tags_zh": ["灵丸压制", "均衡全能"], "tags_en": ["Spirit Gun", "All-Rounder"]},
    "34": {"hp": 100, "sp": 82, "bio_zh": "暗黑武术会绝对霸主，100% 肌肉压迫与恐怖高伤爆发，近战压制天花板。", "bio_en": "Dark Tournament powerhouse with crushing close-range damage.", "tags_zh": ["重装霸体", "超高爆发"], "tags_en": ["Powerhouse", "Heavy Burst"]},
    "22": {"hp": 78, "sp": 94, "bio_zh": "全作顶级机动与超快出招帧，炎杀黑龙波横扫全场的高速刺客。", "bio_en": "Blinding speed, sharp sword pokes & Dragon of the Darkness Flame.", "tags_zh": ["极速奇袭", "炎杀黑龙波"], "tags_en": ["Speedster", "Black Dragon"]},
    "16": {"hp": 82, "sp": 95, "bio_zh": "蔷薇棘鞭刃中距控场与魔界植物陷阱，妖狐变身连招极其优雅致命。", "bio_en": "Rose Whip midrange control & lethal demon plant setups.", "tags_zh": ["中距控场", "植物陷阱"], "tags_en": ["Rose Whip", "Traps"]},
    "24": {"hp": 92, "sp": 96, "bio_zh": "裂蹴拳空中连段大师与圣光气弹幕，全距离无死角的强悍 Boss 级斗士。", "bio_en": "Resshuken aerial specialist with Sacred Energy dominance.", "tags_zh": ["空中连段", "全距强势"], "tags_en": ["Air Combos", "Sacred Energy"]},
    "14": {"hp": 80, "sp": 96, "bio_zh": "灵光波动拳宗师，灵光镜反冲反射飞道与灵光弹强力反打。", "bio_en": "Spirit Wave master featuring projectile reflect & sharp counters.", "tags_zh": ["灵光反冲", "宗师立回"], "tags_en": ["Reflector", "Neutral Master"]},
    "18": {"hp": 92, "sp": 84, "bio_zh": "次元刀超长攻击判定与顽强韧性，擅长中距斩击与反直觉突袭。", "bio_en": "Long-reach Dimension Sword slashes and stubborn toughness.", "tags_zh": ["次元刀", "超长判定"], "tags_en": ["Dim. Sword", "Long Reach"]},
    "26": {"hp": 82, "sp": 88, "bio_zh": "修罗旋风拳空中滞空游斗，擅长多变空中轨道与骚扰打法。", "bio_en": "Wind Master with aerial flight angles and Tornado Fist.", "tags_zh": ["空中游斗", "修罗旋风"], "tags_en": ["Wind Flight", "Aerial"]},
    "28": {"hp": 80, "sp": 90, "bio_zh": "异次元亚空间瞬移与暗扶召唤，诡谲多变的双线控场专家。", "bio_en": "Subspace teleportation and trickster dual-lane setups.", "tags_zh": ["瞬移奇袭", "亚空间"], "tags_en": ["Teleport", "Trickster"]},
    "30": {"hp": 84, "sp": 86, "bio_zh": "身体任意变形伸展与超长尖刺突袭，极难捉摸的异形系角色。", "bio_en": "Shapeshifting limbs and bizarre full-screen pokes.", "tags_zh": ["变形突刺", "怪招牵制"], "tags_en": ["Shapeshifter", "Long Poke"]},
    "32": {"hp": 90, "sp": 84, "bio_zh": "醉拳妖气弹与强力近身压制，大开大合的狂野乱战猛男。", "bio_en": "Drunken Fist pressure with wild close-quarters power.", "tags_zh": ["醉拳强压", "近战猛男"], "tags_en": ["Drunken Fist", "Brawler"]},
}

# Preferred fighter display order (Iconic protagonists/bosses first)
VANILLA_DISPLAY_ORDER = (20, 34, 22, 16, 24, 14, 18, 26, 28, 30, 32)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    if sys.platform == "win32":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            if k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return code.value == STILL_ACTIVE
            return False
        finally:
            k32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class UnifiedLauncherController:
    """Thread-safe backend state controller shared across all HTTP requests."""

    def __init__(self, auth_token: str, parent_pid: int = 0) -> None:
        self.auth_token = auth_token
        self.parent_pid = int(parent_pid or 0)
        self.lock = threading.RLock()
        self.settings: dict[str, Any] = self._load_normalized_settings()
        self.rom_info: dict[str, Any] | None = pva.resolve_saved_rom(self.settings)

        self.ai_ready: bool = False
        self.ai_error: str = ""
        self.battle_session: pva.LiveBattleSession | None = None
        self.battle_state: dict[str, Any] = {
            "running": False,
            "state": "idle",
            "text": "",
            "ts": time.time(),
        }
        self.replay_proc: Any = None
        self.pad_poller = MultiGamepadPoller()
        self.last_pads: dict[int, dict[str, Any]] = {}

        # Lazy-started Studio servers: key -> {"server": srv, "thread": th, "port": int, "url": str}
        self.studios: dict[str, dict[str, Any]] = {}
        self.studio_lock = threading.Lock()

        # Subscription download progress state
        self._dl_job_seq: int = 0
        self.dl_state: dict[str, Any] = {
            "job_id": 0,
            "active": False,
            "cancel": False,
            "stage": "",
            "title": "",
            "pct": 0.0,
            "got": 0,
            "total": 0,
            "speed_bps": 0,
            "eta_sec": -1,
            "host": "",
            "mirror_idx": 1,
            "mirror_total": 1,
            "attempt": 1,
            "max_attempts": 3,
            "resumed": False,
            "status_msg": "",
            "file_url": "",
            "page_url": "",
            "retry_item": None,
            "done": False,
            "error": "",
            "installed": None,
        }
        self.subs_cache: dict[str, dict[str, Any]] = {}

        # Asset extraction cache (path, mtime, key) -> (bytes, mime)
        self._asset_cache: dict[tuple[str, float, str], tuple[bytes, str]] = {}
        self.asset_rev: int = 1

        # Runtime dependency check cache
        self.missing_deps: list[str] = []

        # Online Lobby / Custom Rooms / Ranked Netplay state (Zero-ROM)
        self.online_server_url: str = str(self.settings.get("online_server_url") or "https://lobby.yyh-ai.com")
        self.online_client: npc.NetplayClient = npc.NetplayClient(
            server_url=self.online_server_url,
            client_version=pva.LAUNCHER_VERSION,
            lang=str(self.settings.get("lang") or "zh"),
        )
        self.local_online_proc: subprocess.Popen[bytes] | None = None
        self.netplay_proc: subprocess.Popen[bytes] | None = None
        self._net_live_keys_path: Path | None = None
        self._ranked_ai_model: Any = None
        self._ranked_ai_models: dict[str, Any] = {}
        self._ranked_ai_srv: Any = None
        self._room_ai_srv: Any = None
        self._launched_match_ids: set[str] = set()
        self._session_waiting_for_match: bool = False
        self.room_mod_cache_dir: Path = ROOT / "cache" / "room_mods"
        self._room_mod_cache_rev: int = 1
        self._mod_index_cache: dict[str, Any] = {"rev": (-1, -1), "by_sha": {}, "host_catalog": []}
        self._mod_thumb_cache: dict[str, str] = {}
        self._room_upload_lock = threading.Lock()
        self._room_upload_jobs: dict[str, dict[str, Any]] = {}
        self._room_sync_report_lock = threading.Lock()
        self._room_last_synced_report: tuple[str, tuple[str, ...]] = ("", ())
        self.room_mod_sync: dict[str, Any] = {
            "active": False,
            "cancel": False,
            "room_id": "",
            "total_count": 0,
            "done_count": 0,
            "current_name": "",
            "current_sha": "",
            "current_pct": 0.0,
            "got_bytes": 0,
            "total_bytes": 0,
            "stage": "idle",
            "error": "",
        }
        self._online_pool = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="yyh-online")
        self._slow_refresh_lock = threading.Lock()
        self._slow_refresh_running: bool = False
        self._online_cache: dict[str, Any] = {
            "ts": 0.0,
            "url": "",
            "leaderboard": [],
            "leaderboard_counts": {"all": 0, "human": 0, "ai": 0},
            "my_rank": None,
            "recent_matches": [],
            "mods_rev": -1,
            "local_mods": [],
            "last_status": None,
            "last_status_ts": 0.0,
            "last_prof": None,
            "last_prof_ts": 0.0,
            "last_rooms": [],
            "last_rooms_ts": 0.0,
        }
        self.netplay_state: dict[str, Any] = {
            "running": False,
            "match_id": "",
            "status": "idle",
            "last_result": None,
            "last_settlement": None,
            "saved_local_replays": [],
            "error": "",
        }
        self._rom_sha256_cache: tuple[str, str] = ("", "")

        # Online Incremental Auto-Updater state (Ed25519 signed via updates.yyh-ai.com + GitHub fallback)
        self.update_lock = threading.RLock()
        self._update_plan: Any = None
        self._update_sources: list[Any] = []
        self._update_cancel_ev: threading.Event | None = None
        self.update_state: dict[str, Any] = {
            "enabled": bool(pva.ENABLE_ONLINE_UPDATER),
            "status": "idle",  # idle | checking | up_to_date | available | downloading | applying | applied | error | cancelled
            "current_version": pva.LAUNCHER_VERSION,
            "is_dev_workspace": False,
            "plan": None,
            "progress": {"stage": "", "done_bytes": 0, "total_bytes": 0, "speed_bps": 0.0, "file_label": "", "source_name": ""},
            "result": None,
            "error": "",
            "last_checked_ts": 0.0,
        }
        upd_mod = pva._get_updater_mod()
        if upd_mod is not None:
            self.update_state["is_dev_workspace"] = bool(upd_mod.is_dev_workspace(ROOT))
            self.update_state["base_runtime_version"] = str(upd_mod.BASE_RUNTIME_VERSION)
            self.update_state["default_mirror_url"] = str(upd_mod.DEFAULT_R2_BASE_URL)
            self.update_state["releases_url"] = str(upd_mod.RELEASES_PAGE_URL)

        self._start_background_warmup()
        self._start_online_waiter_watchdog()
        self._maybe_start_silent_update_check()

    def _bump_asset_rev(self) -> int:
        with self.lock:
            self.asset_rev += 1
            return self.asset_rev

    def _hd_visuals_active(self) -> bool:
        return bool(self.settings.get("hd_renderer", True)) and pva._has_hd_client()

    def _enabled_hd_pack_dirs(self) -> list[Path]:
        return pva.resolve_enabled_hd_pack_dirs(self._ordered_enabled_hd_pack_ids())

    def _find_enabled_vanilla_hd_portrait(self, rom_idx: int) -> Path | None:
        if not self._hd_visuals_active():
            return None
        fname = f"portrait_{int(rom_idx):02d}.png"
        for pack_dir in self._enabled_hd_pack_dirs():
            cand = pack_dir / "portraits" / fname
            if cand.is_file():
                return cand
        return None

    def _find_enabled_vanilla_hd_stage(self, stage_num: int, layer: str, *, force_hd: bool = False) -> Path | None:
        if not force_hd and not self._hd_visuals_active():
            return None
        pl = "b" if layer == "thumb" else layer
        fname = f"stage_{int(stage_num):02d}_plane_{pl}.png"
        for pack_dir in self._enabled_hd_pack_dirs():
            cand = pack_dir / "stages" / fname
            if cand.is_file():
                return cand
        return None

    def _load_normalized_settings(self) -> dict[str, Any]:
        raw = pva.load_user_settings()
        lang = str(raw.get("lang") or pva.detect_default_lang())
        if lang not in ("zh", "en"):
            lang = "zh"
        mode = str(raw.get("mode") or "1v1")
        if mode not in ("1v1", "2v2", "1v3", "ffa"):
            mode = "1v1"

        roster_by_mode: dict[str, dict[str, dict[str, Any]]] = {}
        raw_rm = raw.get("roster_by_mode") if isinstance(raw.get("roster_by_mode"), dict) else {}
        for mk, _, _ in MATCH_MODES:
            defs = default_seats_for_mode(mk)
            saved_m = raw_rm.get(mk) if isinstance(raw_rm.get(mk), dict) else {}
            cur_m: dict[str, dict[str, Any]] = {}
            for sl in MODE_ACTIVE_SLOTS[mk]:
                raw_s = saved_m.get(str(sl))
                sc = SeatConfig.from_dict(raw_s, sl) if isinstance(raw_s, dict) else defs[sl]
                cur_m[str(sl)] = sc.to_dict()
            roster_by_mode[mk] = cur_m

        custom_kb = {
            **pva.KB_PRESET_WASD,
            **(raw.get("custom_kb") if isinstance(raw.get("custom_kb"), dict) else {}),
        }
        custom_kb2 = {
            **KB2_PRESET_NUMPAD,
            **(raw.get("custom_kb2") if isinstance(raw.get("custom_kb2"), dict) else {}),
        }
        raw_pad = raw.get("custom_pad") if isinstance(raw.get("custom_pad"), dict) else {}
        custom_pad = {
            k: (list(raw_pad[k]) if isinstance(raw_pad.get(k), list) and raw_pad[k] else list(v))
            for k, v in pva.PAD_PRESET_DEFAULT.items()
        }
        raw_ov = raw.get("custom_pad_overrides") if isinstance(raw.get("custom_pad_overrides"), dict) else {}
        custom_pad_overrides: dict[str, dict[str, list[str]]] = {}
        for k_pi, v_pm in raw_ov.items():
            if str(k_pi).isdigit() and 0 <= int(k_pi) <= 3 and isinstance(v_pm, dict):
                custom_pad_overrides[str(k_pi)] = {
                    ak: list(av) for ak, av in v_pm.items() if isinstance(av, list) and av
                }

        ms = pva._get_mod_subs_mod()
        subs = ms.normalize_saved_subscriptions(raw.get("mod_subscriptions"))
        try:
            mod_dl_proxy = ms.normalize_proxy_url(raw.get("mod_download_proxy"))
        except Exception:
            mod_dl_proxy = ""
        raw_sub_recs = raw.get("sub_installed_records")
        sub_installed_records = dict(raw_sub_recs) if isinstance(raw_sub_recs, dict) else {}
        upd_mod = pva._get_updater_mod()
        upd_cfg = (
            upd_mod.normalize_update_settings(raw.get("update"))
            if upd_mod is not None
            else (dict(raw.get("update")) if isinstance(raw.get("update"), dict) else {})
        )

        # Default enabled HD packs to empty for fresh compliant installs (vanilla by default until user enables a pack!)
        enabled_hd = raw.get("enabled_hd_packs")
        if not isinstance(enabled_hd, list):
            enabled_hd = []
        hd_order = raw.get("hd_pack_order")
        if not isinstance(hd_order, list):
            hd_order = [p["id"] for p in pva.scan_hd_packs()]

        raw_preset = str(raw.get("preset") or "v35_release")
        if raw_preset in pva.PRESET_ALIASES:
            raw_preset = pva.PRESET_ALIASES[raw_preset]
        if raw_preset not in pva.PRESET_MAP:
            raw_preset = "v35_release"

        return {
            "lang": lang,
            "rom_path": str(raw.get("rom_path") or ""),
            "mode": mode,
            "preset": raw_preset,
            "single_lane": bool(raw.get("single_lane", False)),
            "roster_by_mode": roster_by_mode,
            "key_scheme": "custom",
            "custom_kb": custom_kb,
            "custom_kb2": custom_kb2,
            "custom_pad": custom_pad,
            "custom_pad_overrides": custom_pad_overrides,
            "zoom": int(raw.get("zoom", 4) or 4),
            "sound_on": bool(raw.get("sound_on", True)),
            "hd_renderer": bool(raw.get("hd_renderer", pva._has_hd_client())),
            "enabled_hd_packs": [str(x) for x in enabled_hd],
            "hd_pack_order": [str(x) for x in hd_order],
            "disabled_char_mods": [str(x) for x in (raw.get("disabled_char_mods") or []) if isinstance(raw.get("disabled_char_mods"), list)],
            "disabled_stage_mods": [str(x) for x in (raw.get("disabled_stage_mods") or []) if isinstance(raw.get("disabled_stage_mods"), list)],
            "active_char_mod": str(raw.get("active_char_mod") or ""),
            "stage": str(raw.get("stage") or "random"),
            "mod_subscriptions": subs,
            "mod_download_proxy": mod_dl_proxy,
            "sub_installed_records": sub_installed_records,
            "update": upd_cfg,
            "compat_manual": bool(raw.get("compat_manual", False)),
            "debug_hitboxes": bool(raw.get("debug_hitboxes", False)),
            "record_replay": bool(raw.get("record_replay", True)),
            "netplay_input_delay": max(0, min(6, int(raw.get("netplay_input_delay", 2)))),
        }

    def _start_background_warmup(self) -> None:
        def _warm() -> None:
            try:
                pva.ensure_ai_backend()
                with self.lock:
                    self.ai_ready = True
                    self.ai_error = ""
            except Exception as exc:
                with self.lock:
                    self.ai_ready = False
                    self.ai_error = str(exc)

        def _deps() -> None:
            try:
                self.missing_deps = list(pva.check_windows_runtime_deps())
            except Exception:
                self.missing_deps = []

        threading.Thread(target=_warm, daemon=True).start()
        threading.Thread(target=_deps, daemon=True).start()
        if self.rom_info:
            vra.ensure_vanilla_stages_async(
                Path(self.rom_info["abs_path"]),
                self.rom_info["crc32"],
                on_done=self._bump_asset_rev,
            )

    def _push_live_controls_if_running(self) -> bool:
        """Hot-push updated KB1/KB2/Gamepad bindings to any active HD battle or Netplay window."""
        pushed = False
        pad_overrides_int = {
            int(k): v
            for k, v in (self.settings.get("custom_pad_overrides") or {}).items()
            if str(k).isdigit() and isinstance(v, dict) and v
        }
        ck1 = dict(self.settings.get("custom_kb") or {})
        ck2 = dict(self.settings.get("custom_kb2") or {})
        cpad = dict(self.settings.get("custom_pad") or {})

        sess = self.battle_session
        if sess is not None and self.battle_state.get("running"):
            slot_devs: list[str] | None = None
            try:
                cur_mode = str(sess.mode or self.settings.get("mode", "1v1"))
                raw_mr = (self.settings.get("roster_by_mode") or {}).get(cur_mode, {})
                defs = default_seats_for_mode(cur_mode)
                active_slots = MODE_ACTIVE_SLOTS.get(cur_mode, (0, 3))
                cur_seats = {
                    sl: (SeatConfig.from_dict(raw_mr.get(str(sl)), sl) if isinstance(raw_mr.get(str(sl)), dict) else defs[sl])
                    for sl in active_slots
                }
                fresh_pads = self.pad_poller.poll_all(self.settings.get("lang", "zh"))
                self.last_pads = fresh_pads
                resolved_devs, _ = resolve_seat_devices(cur_mode, cur_seats, fresh_pads)
                slot_devs = ["none", "none", "none", "none"]
                for sl in active_slots:
                    if cur_seats[sl].brain_kind == "human":
                        slot_devs[sl] = resolved_devs.get(sl, "kb1")
            except Exception:
                slot_devs = None
            try:
                if sess.push_live_controls(
                    custom_kb=ck1,
                    custom_kb2=ck2,
                    custom_pad=cpad,
                    custom_pad_overrides=pad_overrides_int,
                    slot_devs=slot_devs,
                ):
                    pushed = True
            except Exception:
                pass

        net_lk = self._net_live_keys_path
        if net_lk is not None and self.netplay_state.get("running"):
            try:
                lines: list[str] = []
                active_kb1 = {**pva.KB_PRESET_WASD, **ck1}
                active_pad = cpad if cpad else pva.PAD_PRESET_DEFAULT
                for act_k, key_tok in active_kb1.items():
                    if key_tok:
                        lines.append(f"kb1_{act_k}={key_tok}")
                for act_k, toks in active_pad.items():
                    if toks:
                        lines.append(f"pad_{act_k}={'|'.join(str(t) for t in toks)}")
                for pi, ov_map in pad_overrides_int.items():
                    if 0 <= int(pi) <= 3:
                        for act_k, toks in ov_map.items():
                            if toks:
                                lines.append(f"pad{int(pi)}_{act_k}={'|'.join(str(t) for t in toks)}")
                tmp = net_lk.with_suffix(".txt.tmp")
                tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
                os.replace(tmp, net_lk)
                pushed = True
            except Exception:
                pass
        return pushed

    def _is_en(self, lang: str | None = None) -> bool:
        lg = str(lang or self.settings.get("lang") or "zh").lower()
        return lg.startswith("en")

    def _tr(self, zh: str, en: str, lang: str | None = None) -> str:
        return en if self._is_en(lang) else zh

    def save_settings_patch(self, patch: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        with self.lock:
            visual_keys = {"hd_renderer", "enabled_hd_packs", "hd_pack_order", "disabled_char_mods", "disabled_stage_mods"}
            control_keys = {"custom_kb", "custom_kb2", "custom_pad", "custom_pad_overrides", "roster_by_mode"}
            visual_changed = False
            controls_changed = False
            old_custom_pad = copy.deepcopy(self.settings.get("custom_pad"))
            allowed_keys = {
                "lang", "mode", "preset", "single_lane", "roster_by_mode",
                "custom_kb", "custom_kb2", "custom_pad", "custom_pad_overrides",
                "zoom", "sound_on", "hd_renderer", "enabled_hd_packs",
                "hd_pack_order", "disabled_char_mods", "disabled_stage_mods",
                "stage", "mod_subscriptions", "mod_download_proxy", "update", "compat_manual",
                "debug_hitboxes", "record_replay", "netplay_input_delay",
            }
            for k, v in patch.items():
                if k in allowed_keys:
                    if k == "mod_download_proxy":
                        v = pva._get_mod_subs_mod().normalize_proxy_url(v)
                    if k in visual_keys and self.settings.get(k) != v:
                        visual_changed = True
                    if k in control_keys and self.settings.get(k) != v:
                        controls_changed = True
                    self.settings[k] = v
                    if k == "lang" and self.online_client is not None:
                        self.online_client.lang = "en" if str(v).lower().startswith("en") else "zh"

            # Electron 3.0 edits unified custom_pad (no per-pad override UI). When custom_pad changes,
            # clear any stale legacy v2.x custom_pad_overrides so pad0_* cannot silently shadow user edits!
            if "custom_pad" in patch and self.settings.get("custom_pad") != old_custom_pad:
                if self.settings.get("custom_pad_overrides"):
                    self.settings["custom_pad_overrides"] = {}
                    controls_changed = True

            if visual_changed:
                self.asset_rev += 1

            # Keep legacy preset synchronized with first AI seat
            cur_m = self.settings.get("mode", "1v1")
            cur_seats = self.settings.get("roster_by_mode", {}).get(cur_m, {})
            first_ai = next(
                (s.get("brain") for s in cur_seats.values() if isinstance(s, dict) and s.get("brain") in pva.PRESET_MAP),
                self.settings.get("preset", "v22_pro"),
            )
            self.settings["preset"] = first_ai
            if self.rom_info:
                self.settings["rom_path"] = self.rom_info.get("path", "")
            pva.save_user_settings(self.settings)
            if controls_changed:
                self._push_live_controls_if_running()
            return dict(self.settings), visual_changed

    def poll_gamepads(self, lang: str | None = None) -> dict[str, dict[str, Any]]:
        lg = lang or self.settings.get("lang", "zh")
        try:
            raw = self.pad_poller.poll_all(lg)
            self.last_pads = raw
            return {str(k): v for k, v in raw.items()}
        except Exception:
            return {str(i): {"connected": False, "kind": "", "name": "", "pressed": []} for i in range(4)}

    def get_mods_payload(self) -> dict[str, Any]:
        # Re-sync mod enable/order keys from disk user_settings.json so Studio installs are reflected immediately!
        try:
            disk_cfg = pva.load_user_settings()
            if isinstance(disk_cfg, dict):
                with self.lock:
                    for k in ("enabled_hd_packs", "hd_pack_order", "disabled_char_mods", "disabled_stage_mods", "active_char_mod", "stage"):
                        if k in disk_cfg:
                            self.settings[k] = disk_cfg[k]
        except Exception:
            pass
        packs = pva.scan_hd_packs()
        order = list(self.settings.get("hd_pack_order") or [])
        order_idx = {pid: i for i, pid in enumerate(order)}
        packs.sort(key=lambda p: (order_idx.get(p["id"], 9999), -int(p.get("priority", 50)), p["id"]))
        enabled_set = set(self.settings.get("enabled_hd_packs") or [])
        v = self.asset_rev
        for p in packs:
            p["enabled"] = p["id"] in enabled_set
            p["thumb_url"] = f"/assets/hdpack/{urllib.parse.quote(p['id'])}/thumb?v={v}"

        dis_cm = set(self.settings.get("disabled_char_mods") or [])
        char_mods = pva.scan_char_mods_launcher()
        for cm in char_mods:
            cm["enabled"] = cm["id"] not in dis_cm
            cm["portrait_url"] = f"/assets/portrait/{urllib.parse.quote('mod:' + cm['id'])}?v={v}"

        dis_sm = set(self.settings.get("disabled_stage_mods") or [])
        stage_mods = pva.scan_stage_mods_launcher()
        for sm in stage_mods:
            sm["enabled"] = sm["id"] not in dis_sm
            sm["thumb_url"] = f"/assets/stage/{urllib.parse.quote('stage_mod:' + sm['id'])}/thumb?v={v}"

        installed_sets = {
            "hd_pack": {p["id"] for p in packs},
            "char_mod": {cm["id"] for cm in char_mods},
            "stage_mod": {sm["id"] for sm in stage_mods},
        }
        raw_sub_inst = self.settings.get("sub_installed_records")
        sub_installed: dict[str, dict[str, Any]] = {}
        if isinstance(raw_sub_inst, dict):
            pruned = False
            for k, rec in raw_sub_inst.items():
                if not isinstance(rec, dict):
                    pruned = True
                    continue
                rk = str(rec.get("kind") or "")
                rid = str(rec.get("mod_id") or "")
                if rk in installed_sets and rid in installed_sets[rk]:
                    sub_installed[str(k)] = dict(rec)
                else:
                    pruned = True
            if pruned:
                with self.lock:
                    self.settings["sub_installed_records"] = sub_installed
                    pva.save_user_settings(self.settings)

        return {
            "hd_packs": packs,
            "char_mods": char_mods,
            "stage_mods": stage_mods,
            "subscriptions": list(self.settings.get("mod_subscriptions") or []),
            "mod_download_proxy": str(self.settings.get("mod_download_proxy") or ""),
            "sub_installed": sub_installed,
            "hd_client_available": pva._has_hd_client(),
            "hd_visuals_active": self._hd_visuals_active(),
            "asset_rev": v,
        }

    def get_fighters_payload(self) -> list[dict[str, Any]]:
        v = self.asset_rev
        has_rom = self.rom_info is not None
        out: list[dict[str, Any]] = [
            {
                "id": "random",
                "zh": "随机角色",
                "en": "Random Fighter",
                "kind": "random",
                "portrait_url": None,
                "is_hd": False,
                "pixelated": False,
                "hp": 80,
                "sp": 80,
                "bio_zh": "开局由系统随机抽取一名已启用斗士参战，每局充满未知惊喜。",
                "bio_en": "Randomly picks any enabled fighter at match start.",
                "tags_zh": ["未知惊喜", "全角色池"],
                "tags_en": ["Mystery", "All Fighters"],
            }
        ]
        for cid in VANILLA_DISPLAY_ORDER:
            zh_nm, en_nm = pva.CHAR_INFO[cid]
            rom_idx = pva.CHAR_TO_ROM_IDX[cid]
            meta = VANILLA_FIGHTER_META.get(str(cid), {})
            is_hd = self._find_enabled_vanilla_hd_portrait(rom_idx) is not None
            out.append({
                "id": str(cid),
                "rom_idx": rom_idx,
                "zh": zh_nm,
                "en": en_nm,
                "kind": "vanilla",
                "portrait_url": (f"/assets/portrait/{cid}?v={v}" if (is_hd or has_rom) else None),
                "is_hd": is_hd,
                "pixelated": (not is_hd),
                "hp": meta.get("hp", 85),
                "sp": meta.get("sp", 85),
                "bio_zh": meta.get("bio_zh", ""),
                "bio_en": meta.get("bio_en", ""),
                "tags_zh": meta.get("tags_zh", []),
                "tags_en": meta.get("tags_en", []),
            })

        dis_cm = set(self.settings.get("disabled_char_mods") or [])
        for cm in pva.scan_char_mods_launcher():
            if cm["id"] in dis_cm:
                continue
            is_skill = cm.get("project_kind") == "vanilla_mod"
            if is_skill:
                base_cid = self._infer_skill_mod_base_cid(cm["id"])
                is_hd = (base_cid is not None and self._find_enabled_vanilla_hd_portrait(pva.CHAR_TO_ROM_IDX[base_cid]) is not None)
            else:
                is_hd = self._find_custom_hd_portrait_path(cm["id"]) is not None
            out.append({
                "id": f"mod:{cm['id']}",
                "mod_id": cm["id"],
                "zh": cm["name"],
                "en": cm["name"],
                "kind": "skill_mod" if is_skill else "char_mod",
                "portrait_url": f"/assets/portrait/{urllib.parse.quote('mod:' + cm['id'])}?v={v}",
                "is_hd": is_hd,
                "pixelated": (not is_hd),
                "hp": 92,
                "sp": 92,
                "bio_zh": f"【{'原版技能 Mod' if is_skill else '原创角色 Mod'}】{cm.get('title') or ''} · 作者：{cm.get('author') or 'Community'}",
                "bio_en": f"[{'Vanilla Skill Mod' if is_skill else 'Custom Fighter Mod'}] {cm.get('title') or ''} · By {cm.get('author') or 'Community'}",
                "tags_zh": ["技能改写" if is_skill else "原创角色", f"{cm.get('n_frames', 0)}帧"],
                "tags_en": ["Skill Mod" if is_skill else "Custom Mod", f"{cm.get('n_frames', 0)}f"],
            })
        return out

    def get_stages_payload(self) -> list[dict[str, Any]]:
        v = self.asset_rev
        zh_map = {sid: nm for sid, nm in pva.STAGE_INFO}
        en_map = {sid: nm for sid, nm in pva.STAGE_INFO_EN}
        rom_stages_ready = bool(self.rom_info and vra.are_vanilla_stages_ready(self.rom_info["crc32"]))
        hd6 = self._find_enabled_vanilla_hd_stage(6, "b") is not None
        out: list[dict[str, Any]] = [
            {
                "id": "random",
                "zh": zh_map[-1],
                "en": en_map[-1],
                "random": True,
                "is_mod": False,
                "is_hd": hd6,
                "pixelated": (not hd6),
                "bg_b": (f"/assets/stage/6/b?v={v}" if (hd6 or rom_stages_ready) else ""),
                "bg_a": (f"/assets/stage/6/a?v={v}" if (hd6 or rom_stages_ready) else ""),
                "thumb": None,
            }
        ]
        stage_order = (6, 0, 2, 4, 8, 10, 12, 14)
        for sid in stage_order:
            is_hd = self._find_enabled_vanilla_hd_stage(sid, "b") is not None
            avail = is_hd or rom_stages_ready
            out.append({
                "id": str(sid),
                "zh": zh_map[sid],
                "en": en_map[sid],
                "random": False,
                "is_mod": False,
                "is_hd": is_hd,
                "pixelated": (not is_hd),
                "bg_b": (f"/assets/stage/{sid}/b?v={v}" if avail else ""),
                "bg_a": (f"/assets/stage/{sid}/a?v={v}" if avail else ""),
                "thumb": None,
            })

        dis_sm = set(self.settings.get("disabled_stage_mods") or [])
        for sm in pva.scan_stage_mods_launcher():
            if sm["id"] in dis_sm:
                continue
            enc = urllib.parse.quote(f"stage_mod:{sm['id']}")
            out.append({
                "id": f"stage_mod:{sm['id']}",
                "mod_id": sm["id"],
                "zh": sm["name"],
                "en": sm.get("name_en") or sm["name"],
                "random": False,
                "is_mod": True,
                "is_hd": True,
                "pixelated": False,
                "bg_b": f"/assets/stage/{enc}/b?v={v}",
                "bg_a": f"/assets/stage/{enc}/a?v={v}",
                "thumb": f"/assets/stage/{enc}/thumb?v={v}",
            })
        return out

    def get_bootstrap_payload(self) -> dict[str, Any]:
        lang = self.settings.get("lang", "zh")
        self.rom_info = pva.resolve_saved_rom(self.settings)
        pads = self.poll_gamepads(lang)

        modes_list = [
            {"key": mk, "zh": zh, "en": en, "slots": list(MODE_ACTIVE_SLOTS[mk])}
            for mk, zh, en in MATCH_MODES
        ]
        team_meta = {
            mk: {
                str(sl): {"zh": zh, "en": en, "color": col}
                for sl, (zh, en, col) in smap.items()
            }
            for mk, smap in TEAM_META.items()
        }
        brains_list = [
            {
                "key": bk,
                "zh": zh,
                "en": en,
                "kind": kind,
                "badge": badge,
                "supports_style": brain_supports_style(bk),
                "desc_zh": BRAIN_DESC_PILL.get(bk, ("", ""))[0],
                "desc_en": BRAIN_DESC_PILL.get(bk, ("", ""))[1],
            }
            for bk, zh, en, kind, badge in BRAIN_CATALOG
        ]
        scenarios = {
            mk: [
                {"id": sid, "zh": zt, "en": et, "brains": list(brs), "devices": list(dvs)}
                for sid, zt, et, brs, dvs in items
            ]
            for mk, items in QUICK_SCENARIOS.items()
        }
        styles = [
            {"id": sid, "zh": zh, "en": en, "short": short}
            for (sid, zh, short), (_, en, _) in zip(pva.STYLE_INFO, pva.STYLE_INFO_EN)
        ]

        return {
            "version": pva.LAUNCHER_VERSION,
            "build_date": pva.LAUNCHER_BUILD_DATE,
            "online_updater_enabled": bool(pva.ENABLE_ONLINE_UPDATER),
            "root_dir": str(ROOT),
            "asset_rev": self.asset_rev,
            "vanilla_stages_ready": bool(self.rom_info and vra.are_vanilla_stages_ready(self.rom_info["crc32"])),
            "settings": self.settings,
            "rom": self.rom_info,
            "ai_ready": self.ai_ready,
            "ai_error": self.ai_error,
            "missing_deps": self.missing_deps,
            "battle": self.battle_state,
            "gamepads": pads,
            "kb_collisions": find_kb_collisions(self.settings["custom_kb"], self.settings["custom_kb2"]),
            "fighters": self.get_fighters_payload(),
            "stages": self.get_stages_payload(),
            "mods": self.get_mods_payload(),
            "catalog": {
                "modes": modes_list,
                "team_meta": team_meta,
                "brains": brains_list,
                "quick_scenarios": scenarios,
                "styles": styles,
                "device_keys": list(DEVICE_KEYS),
                "kb_presets": {
                    "wasd": dict(pva.KB_PRESET_WASD),
                    "arrows": dict(pva.KB_PRESET_ARROWS),
                    "kb2_numpad": dict(KB2_PRESET_NUMPAD),
                    "kb2_tkl": dict(KB2_PRESET_TKL),
                },
                "pad_presets": {
                    "default": {k: list(v) for k, v in pva.PAD_PRESET_DEFAULT.items()},
                    "triggers": {k: list(v) for k, v in pva.PAD_PRESET_TRIGGERS.items()},
                },
                "pad_token_labels_zh": dict(pva.PAD_TOKEN_LABELS),
                "pad_token_labels_en": dict(pva.PAD_TOKEN_LABELS_EN),
            },
            "help_sections": _build_help_sections(pva.LAUNCHER_VERSION, pva.LAUNCHER_BUILD_DATE),
            "platform": sys.platform,
            "platform_tag": platform_tag(),
            "bizhawk_available": bool(sys.platform == "win32" and pva.EMULATOR.is_file()),
            "studios": self.get_studios_status(),
            "update": self.get_update_status_payload(),
            "dirs": {
                "replays": str(pva.REPLAYS_DIR),
                "hd_packs": str(pva.HD_PACKS_DIR),
                "char_mods": str(pva.CHAR_MODS_DIR),
                "stage_mods": str(pva.STAGE_MODS_DIR),
                "roms": str(pva.ROMS_DIR),
            },
        }

    # ---- Battle Lifecycle ---------------------------------------------------
    def start_battle(
        self,
        compat_manual_override: bool | None = None,
        client_pads: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            if self.battle_session is not None and self.battle_state.get("running"):
                return {"ok": False, "error": self._tr("已有正在运行的实战对局", "A battle session is already running.")}
            self.rom_info = pva.resolve_saved_rom(self.settings)
            info = self.rom_info
            if not info:
                return {"ok": False, "error": self._tr(
                    "尚未导入 ROM，请先点击顶部状态栏选择您的《幽游白书：魔强统一战》ROM 文件。",
                    "No ROM loaded yet. Please click the top bar to select your official Yu Yu Hakusho: Makyou Toitsusen ROM.",
                )}

            cur_mode = str(self.settings.get("mode", "1v1"))
            raw_mode_roster = self.settings.get("roster_by_mode", {}).get(cur_mode, {})
            defs = default_seats_for_mode(cur_mode)
            cur_seats: dict[int, SeatConfig] = {}
            active_slots = MODE_ACTIVE_SLOTS.get(cur_mode, (0, 3))
            for sl in active_slots:
                raw_s = raw_mode_roster.get(str(sl))
                cur_seats[sl] = SeatConfig.from_dict(raw_s, sl) if isinstance(raw_s, dict) else defs[sl]

            uses_any_char_mod = any(
                str(cur_seats[sl].char_id or "").lower().startswith("mod:")
                for sl in active_slots
            )
            if uses_any_char_mod and str(info.get("crc32") or "").upper() not in pva.VERIFIED_ROMS:
                return {"ok": False, "error": self._tr(
                    "角色 Mod 仅支持日版官方原版 ROM（CRC32: 71CEAC6F），请先更换标准日版 ROM。",
                    "Character Mods require a verified official ROM (JP 71CEAC6F recommended). Please switch ROM first.",
                )}

            fresh_pads = self.pad_poller.poll_all(self.settings.get("lang", "zh"))
            if isinstance(client_pads, dict) and sys.platform != "win32":
                for idx in range(4):
                    cp = client_pads.get(str(idx)) or client_pads.get(idx)
                    if isinstance(cp, dict) and cp.get("connected") and not fresh_pads.get(idx, {}).get("connected"):
                        fresh_pads[idx] = {
                            "connected": True,
                            "kind": str(cp.get("kind") or "webgamepad"),
                            "name": str(cp.get("name") or f"Gamepad #{idx + 1}"),
                            "pressed": list(cp.get("pressed") or []),
                        }
            self.last_pads = fresh_pads

            first_ckpt = ROOT / "models" / "v50_crowd.onnx"
            first_badge = "VS"
            first_preset_key = "v22_pro"
            for sl in active_slots:
                sc = cur_seats[sl]
                if sc.brain_kind == "ai":
                    try:
                        cp, bg, _ = resolve_brain_ckpt_and_params(ROOT, sc.brain, cur_mode, pva.PRESET_MAP)
                        if not cp.exists():
                            raise FileNotFoundError(str(cp))
                        if first_badge == "VS":
                            first_ckpt = cp
                            first_badge = bg
                            first_preset_key = sc.brain if sc.brain in pva.PRESET_MAP else "v22_pro"
                    except Exception as exc:
                        return {"ok": False, "error": self._tr(f"缺少 AI 模型文件：{exc}", f"Missing AI model file: {exc}")}

            self.stop_replay_viewer()
            pva.save_user_settings(self.settings)

            pad_overrides_int = {
                int(k): v
                for k, v in (self.settings.get("custom_pad_overrides") or {}).items()
                if str(k).isdigit() and isinstance(v, dict)
            }
            enabled_hd_ordered = self._ordered_enabled_hd_pack_ids()
            hd_dirs = pva.resolve_enabled_hd_pack_dirs(enabled_hd_ordered)

            def _on_status(st_info: dict[str, Any]) -> None:
                st = str(st_info.get("state", ""))
                txt = str(st_info.get("text", ""))
                with self.lock:
                    is_stopped = st in ("stopped", "error")
                    self.battle_state = {
                        "running": not is_stopped,
                        "state": st,
                        "text": txt,
                        "ts": time.time(),
                    }
                    if is_stopped:
                        self.battle_session = None

            self.battle_state = {
                "running": True,
                "state": "launching",
                "text": self._tr("正在启动战斗引擎与渲染窗口...", "Launching battle engine & renderer window..."),
                "ts": time.time(),
            }
            sess = pva.LiveBattleSession(
                mode=cur_mode,
                ckpt_path=first_ckpt,
                temperature=0.35,
                human_pause=0.0,
                hud_tag=first_badge,
                rom_path=Path(info["abs_path"]),
                rom_crc32=info["crc32"],
                style_id=-1,
                decision_freq=4,
                clean_rules=(cur_mode == "1v1"),
                single_lane=bool(self.settings.get("single_lane", False)) if cur_mode == "1v1" else False,
                stage=str(self.settings.get("stage") or "random"),
                key_scheme="custom",
                custom_kb=dict(self.settings["custom_kb"]),
                custom_kb2=dict(self.settings["custom_kb2"]),
                custom_pad=dict(self.settings["custom_pad"]),
                custom_pad_overrides=pad_overrides_int,
                connected_pads=dict(fresh_pads),
                roster_seats=cur_seats,
                zoom=int(self.settings.get("zoom", 4)),
                sound_on=bool(self.settings.get("sound_on", True)),
                hd_renderer=bool(self.settings.get("hd_renderer", True)),
                hd_pack_dirs=hd_dirs,
                char_mod_path=None,
                compat_manual=(
                    bool(compat_manual_override)
                    if compat_manual_override is not None
                    else bool(self.settings.get("compat_manual", False))
                ),
                debug_hitboxes=bool(self.settings.get("debug_hitboxes", False)),
                preset_key=first_preset_key,
                record_replay=bool(self.settings.get("record_replay", True)),
                lang=self.settings.get("lang", "zh"),
                on_status=_on_status,
            )
            self.battle_session = sess
            sess.start()
            return {"ok": True, "battle": self.battle_state}

    def stop_battle(self) -> dict[str, Any]:
        with self.lock:
            sess = self.battle_session
            self.battle_session = None
            if sess is not None:
                try:
                    sess.stop()
                except Exception:
                    pass
            self.battle_state = {
                "running": False,
                "state": "stopped",
                "text": self._tr("对局已结束", "Match stopped"),
                "ts": time.time(),
            }
            return {"ok": True, "battle": self.battle_state}

    def _ordered_enabled_hd_pack_ids(self) -> list[str]:
        enabled = set(self.settings.get("enabled_hd_packs") or [])
        order = list(self.settings.get("hd_pack_order") or [])
        ordered = [pid for pid in order if pid in enabled]
        for pid in enabled:
            if pid not in ordered:
                ordered.append(pid)
        return ordered

    # ---- Replay Viewer ------------------------------------------------------
    def stop_replay_viewer(self) -> None:
        proc = self.replay_proc
        self.replay_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def list_replays_payload(self, limit: int = 80, lang: str | None = None) -> list[dict[str, Any]]:
        lg = lang if lang in ("zh", "en") else self.settings.get("lang", "zh")
        items = pva.list_replays()[:limit]
        rom_idx_to_cid = {v: k for k, v in pva.CHAR_TO_ROM_IDX.items()}
        out: list[dict[str, Any]] = []
        for it in items:
            mode_s, matchup_s, stage_s, res_s = pva.format_replay_localized(it, lg)
            slots = it.get("slots") or []
            p1_cid = str(rom_idx_to_cid.get(int(slots[0]), 20)) if len(slots) > 0 else "20"
            p2_idx = 3 if (it.get("mode") in ("1v1", "ai_vs_ai") and len(slots) > 3 and slots[3]) else (1 if len(slots) > 1 else 0)
            p2_cid = str(rom_idx_to_cid.get(int(slots[p2_idx]), 34)) if len(slots) > p2_idx else "34"
            p1_hd = self._find_enabled_vanilla_hd_portrait(pva.CHAR_TO_ROM_IDX.get(int(p1_cid), 4)) is not None
            p2_hd = self._find_enabled_vanilla_hd_portrait(pva.CHAR_TO_ROM_IDX.get(int(p2_cid), 11)) is not None
            v = self.asset_rev
            raw_res_str = str(it.get("result", ""))
            l_seat = it.get("local_seat")
            if isinstance(l_seat, int) and l_seat == 1 and it.get("mode") == "1v1":
                is_win = any(k in raw_res_str.upper() for k in ("2P胜", "P2 WIN", "我方胜", "VICTORY"))
            else:
                is_win = any(k in raw_res_str.upper() for k in ("我方胜", "1P胜", "P1 WIN", "WIN", "VICTORY"))
            out.append({
                "path": it["path"],
                "filename": Path(it["path"]).name,
                "starred": bool(it["starred"]),
                "created_at": it.get("created_at", ""),
                "size_kb": it.get("size_kb", 0),
                "mode": it.get("mode", "1v1"),
                "mode_label": mode_s,
                "matchup": matchup_s,
                "stage_name": stage_s,
                "ai_badge": it.get("ai_badge", ""),
                "result": res_s,
                "is_win": is_win,
                "duration_s": float(it.get("duration_s", 0.0)),
                "p1_portrait": f"/assets/portrait/{p1_cid}?v={v}",
                "p2_portrait": f"/assets/portrait/{p2_cid}?v={v}",
                "p1_pixelated": not p1_hd,
                "p2_pixelated": not p2_hd,
            })
        return out

    def watch_replay(self, replay_path_str: str) -> dict[str, Any]:
        rp = Path(replay_path_str).resolve()
        # Security boundary: only allow files inside replays/
        try:
            rp.relative_to(pva.REPLAYS_DIR.resolve())
        except ValueError:
            return {"ok": False, "error": self._tr("非法录像路径", "Invalid replay path")}
        if not rp.is_file():
            return {"ok": False, "error": self._tr("录像文件不存在", "Replay file not found")}
        self.rom_info = pva.resolve_saved_rom(self.settings)
        if not self.rom_info:
            return {"ok": False, "error": self._tr("请先导入 ROM 再播放录像", "Please import your ROM before watching replays.")}
        self.stop_battle()
        self.stop_replay_viewer()
        hd_dirs = pva.resolve_enabled_hd_pack_dirs(self._ordered_enabled_hd_pack_ids())
        try:
            self.replay_proc = pva.launch_replay_viewer(
                rp,
                rom_path=Path(self.rom_info["abs_path"]),
                rom_crc32=self.rom_info["crc32"],
                zoom=int(self.settings.get("zoom", 4)),
                sound_on=bool(self.settings.get("sound_on", True)),
                hd_renderer=bool(self.settings.get("hd_renderer", True)),
                hd_pack_dirs=hd_dirs,
                debug_hitboxes=bool(self.settings.get("debug_hitboxes", False)),
            )
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    # ---- Lazy Mod Studios Hosting -------------------------------------------
    def get_studios_status(self) -> dict[str, dict[str, Any]]:
        with self.studio_lock:
            out: dict[str, dict[str, Any]] = {}
            for key, default_port in (("character", 19940), ("hd", 19960), ("stage", 19970)):
                st = self.studios.get(key)
                out[key] = {
                    "running": st is not None,
                    "port": st["port"] if st else default_port,
                    "url": st["url"] if st else None,
                }
            return out

    def ensure_studio(self, studio_key: str) -> dict[str, Any]:
        if studio_key not in ("character", "hd", "stage"):
            return {"ok": False, "error": f"Unknown studio: {studio_key}"}
        with self.studio_lock:
            existing = self.studios.get(studio_key)
            if existing is not None:
                return {"ok": True, "studio": studio_key, "port": existing["port"], "url": existing["url"]}
            # Optional isolated port overrides (e.g. non-default port testing / parallel sandboxes)
            port_env_map = {
                "character": ("YYH_CHAR_STUDIO_PORT", 19940),
                "hd": ("YYH_HD_STUDIO_PORT", 19960),
                "stage": ("YYH_STAGE_STUDIO_PORT", 19970),
            }
            env_name, def_port = port_env_map[studio_key]
            raw_port = os.environ.get(env_name, "").strip()
            try:
                bind_port = int(raw_port) if raw_port != "" else def_port
            except ValueError:
                bind_port = def_port
            try:
                if studio_key == "character":
                    import character_studio.server as cs
                    srv = cs.start_server(host="127.0.0.1", port=bind_port)
                elif studio_key == "hd":
                    import hd_studio.server as hs
                    srv = hs.start_server(host="127.0.0.1", port=bind_port)
                else:
                    import stage_studio.server as ss
                    srv = ss.start_server(host="127.0.0.1", port=bind_port)
                port = int(srv.server_address[1])
                url = f"http://127.0.0.1:{port}/"
                th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.4}, daemon=True)
                th.start()
                self.studios[studio_key] = {"server": srv, "thread": th, "port": port, "url": url}
                return {"ok": True, "studio": studio_key, "port": port, "url": url}
            except Exception as exc:
                return {"ok": False, "error": self._tr(f"启动工坊失败: {exc}", f"Failed to start Studio: {exc}")}

    def get_studios_status(self) -> dict[str, Any]:
        with self.studio_lock:
            out: dict[str, Any] = {}
            for k in ("character", "hd", "stage"):
                st = self.studios.get(k)
                out[k] = {
                    "running": st is not None,
                    "port": int(st["port"]) if st else None,
                    "url": str(st["url"]).rstrip("/") if st else "",
                }
            return out

    def stop_studio(self, studio_key: str) -> dict[str, Any]:
        with self.studio_lock:
            st = self.studios.pop(studio_key, None)
            if st is not None:
                try:
                    st["server"].shutdown()
                    st["server"].server_close()
                except Exception:
                    pass
            return {"ok": True, "studio": studio_key}

    # ---- Subscriptions Download ---------------------------------------------
    def start_sub_download(
        self,
        item: dict[str, Any],
        file_url: str,
        mirror_urls: list[str] | None = None,
    ) -> dict[str, Any]:
        raw_mirrors: list[str] = []
        if isinstance(mirror_urls, list):
            raw_mirrors.extend(str(u).strip() for u in mirror_urls if str(u or "").strip())
        if isinstance(item.get("mirrors"), list):
            raw_mirrors.extend(str(u).strip() for u in item["mirrors"] if str(u or "").strip())
        dedup_mirrors: list[str] = []
        seen_m: set[str] = {str(file_url or "").strip()}
        for u in raw_mirrors:
            if u and u not in seen_m:
                seen_m.add(u)
                dedup_mirrors.append(u)

        init_host = ""
        try:
            init_host = (urllib.parse.urlparse(str(file_url or "")).hostname or "").strip()
        except Exception:
            init_host = ""

        retry_item = {
            "uid": str(item.get("uid") or ""),
            "page_url": str(item.get("page_url") or ""),
            "version": str(item.get("version") or ""),
            "name": str(item.get("name") or "Mod"),
            "filename": str(item.get("filename") or ""),
            "kind": str(item.get("kind") or ""),
            "md5": str(item.get("md5") or ""),
            "sha256": str(item.get("sha256") or ""),
            "mirrors": list(dedup_mirrors),
        }

        with self.lock:
            if self.dl_state.get("active"):
                return {"ok": False, "error": self._tr("当前已有正在进行的下载任务", "Another download is already in progress.")}
            self._dl_job_seq += 1
            job_id = self._dl_job_seq
            proxy_url = str(self.settings.get("mod_download_proxy") or "").strip()
            self.dl_state = {
                "job_id": job_id,
                "active": True,
                "cancel": False,
                "stage": "connecting",
                "title": str(item.get("name") or "Mod"),
                "pct": 0.0,
                "got": 0,
                "total": 0,
                "speed_bps": 0,
                "eta_sec": -1,
                "host": init_host,
                "mirror_idx": 1,
                "mirror_total": 1 + len(dedup_mirrors),
                "attempt": 1,
                "max_attempts": 3,
                "resumed": False,
                "status_msg": (
                    self._tr(f"正在连接 {init_host}", f"Connecting to {init_host}")
                    if init_host
                    else self._tr("正在连接下载源...", "Connecting to download source...")
                ),
                "file_url": str(file_url or ""),
                "page_url": str(item.get("page_url") or ""),
                "retry_item": retry_item,
                "done": False,
                "error": "",
                "installed": None,
            }
        expected_md5 = str(item.get("md5") or "").strip()
        expected_sha256 = str(item.get("sha256") or "").strip()
        sub_item_key = str(item.get("uid") or item.get("page_url") or file_url).strip()
        sub_item_ver = str(item.get("version") or "").strip()

        def _worker() -> None:
            ms = pva._get_mod_subs_mod()
            tmp_path: Path | None = None
            try:
                def _prog(got: int, tot: int) -> None:
                    with self.lock:
                        self.dl_state["got"] = int(got)
                        self.dl_state["total"] = int(tot)
                        self.dl_state["pct"] = round((got / tot) * 100.0, 1) if tot > 0 else 0.0

                def _status(st: dict[str, Any]) -> None:
                    with self.lock:
                        if st.get("stage"):
                            self.dl_state["stage"] = str(st["stage"])
                        if "host" in st:
                            self.dl_state["host"] = str(st["host"] or "")
                        if "mirror_idx" in st:
                            self.dl_state["mirror_idx"] = int(st["mirror_idx"] or 1)
                        if "mirror_total" in st:
                            self.dl_state["mirror_total"] = int(st["mirror_total"] or 1)
                        if "attempt" in st:
                            self.dl_state["attempt"] = int(st["attempt"] or 1)
                        if "max_attempts" in st:
                            self.dl_state["max_attempts"] = int(st["max_attempts"] or 3)
                        if "resumed" in st:
                            self.dl_state["resumed"] = bool(st["resumed"])
                        if "speed_bps" in st:
                            self.dl_state["speed_bps"] = int(st["speed_bps"] or 0)
                        if "eta_sec" in st:
                            self.dl_state["eta_sec"] = int(st["eta_sec"] if st["eta_sec"] is not None else -1)
                        if "message" in st:
                            self.dl_state["status_msg"] = str(st["message"] or "")

                tmp_path, kind, raw_bytes = ms.download_and_inspect_mod_archive(
                    file_url,
                    mirror_urls=dedup_mirrors,
                    expected_md5=expected_md5,
                    expected_sha256=expected_sha256,
                    progress_cb=_prog,
                    status_cb=_status,
                    cancel_check=lambda: bool(self.dl_state.get("cancel")),
                    proxy_url=proxy_url,
                    resume_cache_dir=pva.ROOT / "cache" / "mod_dl_parts",
                )
                with self.lock:
                    self.dl_state["stage"] = "installing"
                    self.dl_state["pct"] = 100.0
                    self.dl_state["speed_bps"] = 0
                    self.dl_state["eta_sec"] = 0
                    self.dl_state["status_msg"] = self._tr("正在校验安全边界并安装...", "Verifying integrity & installing...")
                if kind == "stage_mod" and raw_bytes is not None:
                    info = pva.install_stage_mod_bytes_launcher(raw_bytes)
                    with self.lock:
                        sid = info["id"]
                        if sid in self.settings["disabled_stage_mods"]:
                            self.settings["disabled_stage_mods"].remove(sid)
                        self.asset_rev += 1
                        pva.save_user_settings(self.settings)
                    res = {"kind": "stage_mod", "info": info}
                elif kind == "char_mod" and raw_bytes is not None:
                    info = pva.install_char_mod_bytes_launcher(raw_bytes)
                    with self.lock:
                        cid = info["id"]
                        if cid in self.settings["disabled_char_mods"]:
                            self.settings["disabled_char_mods"].remove(cid)
                        self.asset_rev += 1
                        pva.save_user_settings(self.settings)
                    res = {"kind": "char_mod", "info": info}
                elif kind == "hd_pack" and tmp_path is not None:
                    info = pva.import_hd_pack_zip(Path(tmp_path), lang=self.settings.get("lang", "zh"))
                    # Auto-enable newly installed HD pack
                    with self.lock:
                        pid = info["id"]
                        if pid not in self.settings["enabled_hd_packs"]:
                            self.settings["enabled_hd_packs"].insert(0, pid)
                        if pid not in self.settings["hd_pack_order"]:
                            self.settings["hd_pack_order"].insert(0, pid)
                        self.asset_rev += 1
                        pva.save_user_settings(self.settings)
                    res = {"kind": "hd_pack", "info": info}
                else:
                    raise ValueError(self._tr("未能识别下载的 Mod 格式", "Unrecognized mod archive format"))

                with self.lock:
                    if sub_item_key and isinstance(res.get("info"), dict) and res["info"].get("id"):
                        recs = dict(self.settings.get("sub_installed_records") or {})
                        recs[sub_item_key] = {
                            "kind": str(res["kind"]),
                            "mod_id": str(res["info"]["id"]),
                            "file_url": str(file_url),
                            "md5": expected_md5.lower(),
                            "version": sub_item_ver,
                            "installed_at": time.time(),
                        }
                        self.settings["sub_installed_records"] = recs
                        pva.save_user_settings(self.settings)
                    self.dl_state["active"] = False
                    self.dl_state["stage"] = "done"
                    self.dl_state["done"] = True
                    self.dl_state["pct"] = 100.0
                    self.dl_state["installed"] = res
            except Exception as exc:
                with self.lock:
                    self.dl_state["active"] = False
                    self.dl_state["stage"] = "error"
                    self.dl_state["error"] = str(exc)
            finally:
                if tmp_path is not None:
                    try:
                        Path(tmp_path).unlink(missing_ok=True)
                    except Exception:
                        pass

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True, "job_id": job_id}

    # ---- Dynamic Asset Resolvers (100% Zero-Copyright Compliant!) -----------
    # Default: live decoded 1994 original pixel portraits & stages from user's legal ROM.
    # Dynamic upgrade: switches live to HD Pack art ONLY when hd_renderer is ON AND
    # the user has explicitly enabled an HD Pack providing that portrait/stage.
    def _find_custom_hd_portrait_path(self, mod_id: str) -> Path | None:
        if not self._hd_visuals_active():
            return None
        for pack_dir in self._enabled_hd_pack_dirs():
            for ext in ("png", "webp", "jpg"):
                cand = pack_dir / "custom_fighters" / mod_id / f"portrait.{ext}"
                if cand.is_file():
                    return cand
        return None

    def _infer_skill_mod_base_cid(self, mod_id: str) -> int | None:
        mod_path = pva.resolve_char_mod_path(mod_id)
        if mod_path and mod_path.is_file():
            try:
                with zipfile.ZipFile(mod_path, "r") as zf:
                    if "character.json" in zf.namelist():
                        d = json.loads(zf.read("character.json").decode("utf-8"))
                        vslot = d.get("vanilla_slot")
                        if vslot is None:
                            vslot = d.get("profile", {}).get("vanilla_slot")
                        if vslot is not None:
                            return 14 + int(vslot) * 2
            except Exception:
                pass
        low = mod_id.lower()
        for kw, cid in (("yusuke", 20), ("toguro", 34), ("hiei", 22), ("kurama", 16), ("sensui", 24), ("genkai", 14), ("kuwabara", 18), ("jin", 26), ("itsuki", 28), ("chu", 32)):
            if kw in low:
                return cid
        return None

    def resolve_portrait_asset(self, fighter_id: str) -> tuple[bytes, str] | None:
        fid = urllib.parse.unquote(fighter_id).strip()
        # 1. Vanilla fighter ID (14..34)
        if fid.isdigit() and int(fid) in pva.CHAR_TO_ROM_IDX:
            cid = int(fid)
            rom_idx = pva.CHAR_TO_ROM_IDX[cid]
            # Upgrade to HD Pack portrait ONLY when HD-2D is ON and an enabled HD Pack includes it
            hd_cand = self._find_enabled_vanilla_hd_portrait(rom_idx)
            if hd_cand is not None:
                return hd_cand.read_bytes(), "image/png"
            # Compliant Default: decode 1994 original 32x32 pixel portrait live from user's legal ROM!
            if self.rom_info:
                van_png = vra.extract_vanilla_portrait_png(
                    Path(self.rom_info["abs_path"]),
                    self.rom_info["crc32"],
                    cid,
                    scale=4,
                )
                if van_png:
                    return van_png, "image/png"
            return None

        # 2. Mod fighter (mod:<id>)
        if fid.lower().startswith("mod:"):
            mod_id = fid[4:].strip()
            hd_p = self._find_custom_hd_portrait_path(mod_id)
            if hd_p is not None:
                mime = mimetypes.guess_type(str(hd_p))[0] or "image/png"
                return hd_p.read_bytes(), mime

            mod_path = pva.resolve_char_mod_path(mod_id)
            if mod_path and mod_path.is_file():
                mtime = mod_path.stat().st_mtime
                ck = (str(mod_path), mtime, "portrait")
                if ck in self._asset_cache:
                    return self._asset_cache[ck]
                try:
                    with zipfile.ZipFile(mod_path, "r") as zf:
                        names = zf.namelist()
                        for n in names:
                            if "portrait" in n.lower() and n.lower().endswith((".png", ".webp")):
                                data = zf.read(n)
                                mime = "image/webp" if n.lower().endswith(".webp") else "image/png"
                                self._asset_cache[ck] = (data, mime)
                                return data, mime
                except Exception:
                    pass
                # Vanilla skill mod: dynamically inherit base fighter's HD-or-Vanilla portrait!
                base_cid = self._infer_skill_mod_base_cid(mod_id)
                if base_cid is not None:
                    return self.resolve_portrait_asset(str(base_cid))
        return None

    def resolve_stage_asset(self, stage_id: str, layer: str, force_mode: str = "auto") -> tuple[bytes, str] | None:
        sid = urllib.parse.unquote(stage_id).strip()
        if layer not in ("a", "b", "thumb"):
            return None

        if sid.isdigit():
            st_num = int(sid)
            pl = "b" if layer == "thumb" else layer
            # Use enabled HD Pack stage ONLY when requested & available
            if force_mode in ("auto", "hd"):
                hd_cand = self._find_enabled_vanilla_hd_stage(st_num, pl, force_hd=(force_mode == "hd"))
                if hd_cand is not None:
                    return hd_cand.read_bytes(), "image/png"
                if force_mode == "hd":
                    return None
            # Compliant Default: live 1994 original dual-plane pixel stage extracted from user's legal ROM!
            if self.rom_info:
                van_png = vra.get_cached_vanilla_stage_png(self.rom_info["crc32"], st_num, pl)
                if van_png:
                    return van_png, "image/png"
            return None

        if sid.lower().startswith("stage_mod:"):
            mod_id = sid[10:].strip()
            mod_path = pva.resolve_stage_mod_path(mod_id)
            if mod_path and mod_path.is_file():
                mtime = mod_path.stat().st_mtime
                ck = (str(mod_path), mtime, layer)
                if ck in self._asset_cache:
                    return self._asset_cache[ck]
                try:
                    with zipfile.ZipFile(mod_path, "r") as zf:
                        target_map = {"thumb": "thumbnail.png", "a": "plane_a.png", "b": "plane_b.png"}
                        tname = target_map[layer]
                        if tname in zf.namelist():
                            data = zf.read(tname)
                            self._asset_cache[ck] = (data, "image/png")
                            return data, "image/png"
                except Exception:
                    pass
        return None

    def resolve_hdpack_thumb(self, pack_id: str) -> tuple[bytes, str] | None:
        pid = urllib.parse.unquote(pack_id).strip()
        pdir = pva.HD_PACKS_DIR / pid
        if not pdir.is_dir():
            return None
        cf = pdir / "custom_fighters"
        if cf.is_dir():
            for p in cf.rglob("portrait.*"):
                if p.suffix.lower() in (".png", ".webp", ".jpg"):
                    return p.read_bytes(), mimetypes.guess_type(str(p))[0] or "image/png"
        for sub, pat in (("stages", "stage_06_plane_b.png"), ("stages", "stage_00_plane_b.png"), ("portraits", "portrait_04.png"), ("portraits", "portrait_05.png")):
            cand = pdir / sub / pat
            if cand.is_file():
                return cand.read_bytes(), "image/png"
        for p in pdir.rglob("*.png"):
            if p.stat().st_size < 1_500_000:
                return p.read_bytes(), "image/png"
        for cand in (ROOT / "electron_client" / "assets" / "app_icon.png", ROOT / "hd_client" / "assets" / "yyh_icon.png"):
            if cand.is_file():
                return cand.read_bytes(), "image/png"
        return None

    # ---- Online Lobby, Custom Rooms & Ranked Netplay ------------------------
    def _get_rom_sha256(self) -> str:
        if not self.rom_info:
            return ""
        rp = str(self.rom_info.get("path") or "")
        if not rp or not Path(rp).is_file():
            return ""
        if self._rom_sha256_cache[0] == rp and self._rom_sha256_cache[1]:
            return self._rom_sha256_cache[1]
        sha = npc.compute_file_sha256(Path(rp))
        self._rom_sha256_cache = (rp, sha)
        return sha

    def _local_gameplay_mod_manifest(self, include_mods: bool = True) -> list[dict[str, str]]:
        """Collect metadata + SHA-256 hashes of active gameplay mods (ZERO file transfer!)."""
        if not include_mods:
            return []
        out: list[dict[str, str]] = []
        dis_sm = set(self.settings.get("disabled_stage_mods") or [])
        stage_id = str(self.settings.get("stage") or "")
        if stage_id.startswith("stage_mod:") or stage_id.startswith("mod:"):
            mid = stage_id.split(":", 1)[1]
            for sm in pva.scan_stage_mods_launcher():
                if sm.get("id") == mid and mid not in dis_sm and sm.get("path"):
                    fp = Path(sm["path"])
                    if fp.is_file():
                        out.append({
                            "id": mid,
                            "type": "stage",
                            "name": str(sm.get("name") or mid),
                            "sha256": npc.compute_file_sha256(fp).lower(),
                        })
        dis_cm = set(self.settings.get("disabled_char_mods") or [])
        for cm in pva.scan_char_mods_launcher():
            cid = str(cm.get("id") or "")
            if cid and cid not in dis_cm and cm.get("path"):
                fp = Path(cm["path"])
                if fp.is_file():
                    out.append({
                        "id": cid,
                        "type": "char",
                        "name": str(cm.get("name") or fp.stem),
                        "sha256": npc.compute_file_sha256(fp).lower(),
                    })
        return out

    def start_local_online_server(self) -> dict[str, Any]:
        self.online_server_url = "http://127.0.0.1:19990"
        self.online_client.server_url = self.online_server_url
        # Already running & reachable?
        st = self.online_client.server_status()
        if st.get("ok"):
            return {"ok": True, "already_running": True, "server_url": self.online_server_url, "status": st}
        srv_script = ROOT / "online_server" / "server.py"
        if not srv_script.is_file():
            return {"ok": False, "error": self._tr("找不到 online_server/server.py", "online_server/server.py not found")}
        with self.lock:
            if self.local_online_proc is None or self.local_online_proc.poll() is not None:
                self.local_online_proc = subprocess.Popen(
                    [sys.executable, "-u", str(srv_script), "--host", "127.0.0.1", "--http-port", "19990", "--udp-port", "19991"],
                    cwd=str(ROOT),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        self.online_server_url = "http://127.0.0.1:19990"
        self.online_client.server_url = self.online_server_url
        for _ in range(30):
            time.sleep(0.15)
            st = self.online_client.server_status()
            if st.get("ok"):
                return {"ok": True, "started": True, "server_url": self.online_server_url, "status": st}
        return {"ok": False, "error": self._tr("本地联机服启动超时（请确认已安装 aiohttp）", "Local lobby server timed out (check aiohttp installation)")}

    def online_connect(self, server_url: str, nickname: str) -> dict[str, Any]:
        url = (server_url or "https://lobby.yyh-ai.com").strip().rstrip("/")
        if not (url.startswith("http://") or url.startswith("https://")):
            return {"ok": False, "error": self._tr("服务器地址必须以 http:// 或 https:// 开头", "Server URL must start with http:// or https://")}
        url_changed = (url != self.online_server_url)
        self.online_server_url = url
        self.online_client.lang = "en" if self._is_en() else "zh"
        self.online_client.server_url = url
        if url_changed:
            self.online_client.session_token = ""
            self._online_cache["last_status"] = None
            self._online_cache["last_prof"] = None
            self._online_cache["last_rooms"] = []
            self._online_cache["leaderboard"] = []
            self._online_cache["recent_matches"] = []
            self._online_cache["ts"] = 0.0
        with self.lock:
            self.settings["online_server_url"] = url
            try:
                pva.save_user_settings(self.settings)
            except Exception:
                pass
        res = self.online_client.login(nickname=nickname)
        if res.get("ok"):
            self._online_cache["ts"] = 0.0
            self._trigger_slow_online_refresh(force=True)
            res["state"] = self.get_online_state(force_full=False)
        return res

    def _trigger_slow_online_refresh(self, force: bool = False) -> None:
        """Refresh heavy leaderboard (62KB) & recent_matches (15KB) in a single non-blocking background task."""
        now = time.monotonic()
        with self._slow_refresh_lock:
            if self._slow_refresh_running:
                return
            if (
                not force
                and self._online_cache.get("url") == self.online_server_url
                and (now - float(self._online_cache.get("ts") or 0.0)) < 15.0
            ):
                return
            self._slow_refresh_running = True
            self._online_cache["ts"] = now
            self._online_cache["url"] = self.online_server_url

        target_url = self.online_server_url

        def _run_slow() -> None:
            try:
                f_lb = self._online_pool.submit(self.online_client.leaderboard, 200, "all", 10.0)
                f_ms = self._online_pool.submit(self.online_client.recent_matches, 20, 10.0)
                lb_res = f_lb.result()
                matches_res = f_ms.result()
                if self.online_server_url != target_url:
                    return
                if lb_res.get("ok"):
                    self._online_cache["leaderboard"] = lb_res.get("leaderboard") or []
                    self._online_cache["leaderboard_counts"] = lb_res.get("counts") or {"all": 0, "human": 0, "ai": 0}
                    self._online_cache["my_rank"] = lb_res.get("my_rank")
                if matches_res.get("ok"):
                    self._online_cache["recent_matches"] = matches_res.get("matches") or []
                self._online_cache["ts"] = time.monotonic()
            except Exception:
                pass
            finally:
                with self._slow_refresh_lock:
                    self._slow_refresh_running = False

        threading.Thread(target=_run_slow, daemon=True, name="yyh-online-slow").start()

    @staticmethod
    def _detect_lan_ip() -> str:
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("223.5.5.5", 53))
                ip = s.getsockname()[0]
                if ip and not ip.startswith("127."):
                    return ip
        except Exception:
            pass
        return "127.0.0.1"

    def _maybe_autolaunch_active_match(self, am: Any) -> None:
        if not (isinstance(am, dict) and am.get("match_id")):
            return
        am_id = str(am["match_id"])
        am_age = float(am.get("age_sec") if am.get("age_sec") is not None else 0.0)
        am_seat = int(am.get("local_seat", -1))
        am_drives_ai = int(am.get("local_ai_mask", 0)) > 0
        if (
            not am.get("settled")
            and (am_seat >= 0 or am_drives_ai)
            and am_age <= 45.0
            and not self.netplay_state.get("running")
            and am_id not in self._launched_match_ids
            and (self._session_waiting_for_match or am_age <= 20.0)
        ):
            lres = self.launch_netplay_match(am)
            if not lres.get("ok"):
                self.netplay_state["error"] = str(
                    lres.get("error") or self._tr("启动联机窗口失败", "Failed to launch netplay window")
                )

    def _start_online_waiter_watchdog(self) -> None:
        """Keep Ranked Queue / Room heartbeats alive and auto-launch matches even if UI polling is throttled."""
        def _loop() -> None:
            while True:
                time.sleep(1.0)
                try:
                    if (
                        not self._session_waiting_for_match
                        or not self.online_client.session_token
                        or self.netplay_state.get("running")
                    ):
                        continue
                    now = time.monotonic()
                    if (now - float(self._online_cache.get("last_prof_ts") or 0.0)) < 3.0:
                        continue
                    prof = self.online_client.profile(timeout=5.0)
                    if not prof.get("ok"):
                        continue
                    self._online_cache["last_prof"] = prof
                    self._online_cache["last_prof_ts"] = time.monotonic()
                    if not (prof.get("in_ranked_queue") or prof.get("room") or prof.get("active_match")):
                        self._session_waiting_for_match = False
                    self._maybe_autolaunch_active_match(prof.get("active_match"))
                except Exception:
                    pass

        threading.Thread(target=_loop, name="yyh-online-waiter", daemon=True).start()

    def get_online_state(self, force_full: bool = False) -> dict[str, Any]:
        rom_crc = str(self.rom_info.get("crc32") or "").upper() if self.rom_info else ""
        rom_sha = self._get_rom_sha256() if rom_crc else ""
        ranked_rom_ok = (
            rom_crc == "71CEAC6F"
            and rom_sha == "C39D52B2E2298B3784ADA3DE70D64B26B67E172114C7D18494FAAD70FC4D7C06"
        )
        now = time.monotonic()

        # Always keep heavy leaderboard/matches off the critical polling path!
        self._trigger_slow_online_refresh(force=force_full)

        # Lightweight fast-path polls over Keep-Alive HTTPS (profile + status + rooms)
        f_status = self._online_pool.submit(self.online_client.server_status, 6.0)
        f_prof = self._online_pool.submit(self.online_client.profile, 6.0) if self.online_client.session_token else None
        need_rooms = force_full or (now - float(self._online_cache.get("last_rooms_ts") or 0.0)) >= 3.5
        f_rooms = self._online_pool.submit(self.online_client.list_rooms, "", False, 6.0) if need_rooms else None

        srv_st = f_status.result()
        prof = f_prof.result() if f_prof is not None else {}
        rooms_res = f_rooms.result() if f_rooms is not None else {}

        # NEVER discard a valid profile (e.g. containing active_match!) just because server_status had a hiccup!
        if srv_st.get("ok"):
            self._online_cache["last_status"] = srv_st
            self._online_cache["last_status_ts"] = now
        if prof.get("ok"):
            self._online_cache["last_prof"] = prof
            self._online_cache["last_prof_ts"] = now
        if rooms_res.get("ok"):
            self._online_cache["last_rooms"] = rooms_res.get("rooms") or []
            self._online_cache["last_rooms_ts"] = now

        connected = bool(srv_st.get("ok") or prof.get("ok") or rooms_res.get("ok"))
        # Brief grace window (12s) for single-packet transient Cloudflare hiccups so UI doesn't flicker to 0 rooms / offline
        eff_status = srv_st if srv_st.get("ok") else (
            self._online_cache.get("last_status")
            if (connected or (now - float(self._online_cache.get("last_status_ts") or 0.0)) < 12.0)
            else None
        )
        auth_failed = bool(
            (not self.online_client.session_token)
            or (prof.get("http_status") == 401)
        )
        eff_prof = prof if prof.get("ok") else (
            self._online_cache.get("last_prof")
            if (not auth_failed and (now - float(self._online_cache.get("last_prof_ts") or 0.0)) < 12.0)
            else {}
        )
        if not isinstance(eff_prof, dict):
            eff_prof = {}
        logged_in = bool(eff_prof.get("ok"))
        eff_connected = bool(connected or eff_status is not None)

        if logged_in:
            if eff_prof.get("in_ranked_queue") or eff_prof.get("room"):
                self._session_waiting_for_match = True
            elif not eff_prof.get("active_match"):
                self._session_waiting_for_match = False

        # ---- Local Mod Index, Room Mod Cache & On-Demand Sync/Upload --------
        cur_room = eff_prof.get("room") if logged_in else None
        my_pid = (eff_prof.get("player") or {}).get("player_id") if logged_in else ""
        if isinstance(cur_room, dict) and cur_room.get("room_id"):
            if cur_room.get("host_id") == my_pid:
                self._ensure_host_mod_uploads(cur_room)
            self._auto_report_matching_synced_shas(cur_room, my_pid)

        # Symmetric backend auto-launch for waiters (Ranked P0 & Custom Room Guest / AI-driving Host):
        # Launches yyh_hd.dll immediately on the Python backend just like P1 & Room Host,
        # immune to Electron background throttling, stateSeq discards, or UI render glitches!
        am = eff_prof.get("active_match") if logged_in else None
        self._maybe_autolaunch_active_match(am)

        if self._online_cache.get("mods_rev") != self.asset_rev:
            self._online_cache["local_mods"] = self._local_gameplay_mod_manifest(include_mods=True)
            self._online_cache["mods_rev"] = self.asset_rev

        mod_idx = self._get_local_mod_index()
        with self._room_upload_lock:
            uploads_snap = {k: dict(v) for k, v in self._room_upload_jobs.items()}

        return {
            "ok": True,
            "server_url": self.online_server_url,
            "server_online": eff_connected,
            "server_status": eff_status,
            "logged_in": logged_in,
            "auth_required": auth_failed,
            "identity": {
                "player_id": self.online_client.identity.get("player_id"),
                "nickname": self.online_client.identity.get("nickname"),
            },
            "player": eff_prof.get("player") if logged_in else None,
            "room": cur_room,
            "in_ranked_queue": bool(eff_prof.get("in_ranked_queue")) if logged_in else False,
            "active_match": am,
            "rooms": list(self._online_cache.get("last_rooms") or []) if eff_connected else [],
            "leaderboard": list(self._online_cache.get("leaderboard") or []),
            "leaderboard_counts": dict(self._online_cache.get("leaderboard_counts") or {"all": 0, "human": 0, "ai": 0}),
            "my_rank": self._online_cache.get("my_rank"),
            "recent_matches": list(self._online_cache.get("recent_matches") or []),
            "rom_crc32": rom_crc,
            "rom_sha256": rom_sha,
            "ranked_rom_ok": ranked_rom_ok,
            "local_mods": list(self._online_cache.get("local_mods") or []),
            "host_mod_catalog": list(mod_idx["host_catalog"]),
            "local_mod_shas": sorted(mod_idx["by_sha"].keys()),
            "local_library_shas": sorted(k for k, v in mod_idx["by_sha"].items() if v.get("in_library")),
            "room_mod_sync": dict(self.room_mod_sync),
            "room_mod_uploads": uploads_snap,
            "netplay": dict(self.netplay_state),
            "lan_ip": self._detect_lan_ip(),
            "local_server_running": bool(self.local_online_proc is not None and self.local_online_proc.poll() is None),
        }

    def _peek_char_mod_details(self, fp: Path) -> tuple[str, int | None, str, str, str]:
        """Read (name, vanilla_slot, project_kind, title, author) from a .yyhchar archive."""
        name = fp.stem
        vslot: int | None = None
        pkind = "original"
        title = ""
        author = ""
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                if "character.json" in zf.namelist():
                    d = json.loads(zf.read("character.json").decode("utf-8"))
                    prof = d.get("profile") if isinstance(d.get("profile"), dict) else {}
                    name = str(prof.get("name") or d.get("name") or name).strip() or name
                    title = str(prof.get("title") or d.get("title") or "").strip()
                    author = str(prof.get("author") or d.get("author") or "").strip()
                    pkind = str(d.get("project_kind") or prof.get("project_kind") or "original").strip()
                    raw_vs = d.get("vanilla_slot") if d.get("vanilla_slot") is not None else prof.get("vanilla_slot")
                    if raw_vs is not None:
                        vs_i = int(raw_vs)
                        if 0 <= vs_i <= 10:
                            vslot = vs_i
                            if pkind == "original":
                                pkind = "vanilla_mod"
        except Exception:
            pass
        return name, vslot, pkind, title, author

    def _peek_stage_mod_details(self, fp: Path) -> tuple[str, int, str]:
        """Read (name, base_stage_id, author) from a .yyhstage archive."""
        name = fp.stem
        base_st = 6
        author = ""
        try:
            with zipfile.ZipFile(fp, "r") as zf:
                if "stage.json" in zf.namelist():
                    d = json.loads(zf.read("stage.json").decode("utf-8"))
                    name = str(d.get("name") or name).strip() or name
                    author = str(d.get("author") or "").strip()
                    bs = int(d.get("base_stage_id") if d.get("base_stage_id") is not None else 6)
                    if 0 <= bs <= 14 and (bs & 1) == 0:
                        base_st = bs
        except Exception:
            pass
        return name, base_st, author

    def _lookup_sub_source_url(self, kind: str, mod_id: str) -> str:
        recs = self.settings.get("sub_installed_records")
        if not isinstance(recs, dict):
            return ""
        want_kind = "stage_mod" if kind == "stage" else "char_mod"
        for rec in recs.values():
            if isinstance(rec, dict) and rec.get("kind") == want_kind and rec.get("mod_id") == mod_id:
                u = str(rec.get("file_url") or "").strip()
                if u.startswith("https://"):
                    return u
        return ""

    def _get_local_mod_index(self) -> dict[str, Any]:
        """Content-addressed index across char_mods/, stage_mods/, AND cache/room_mods/."""
        rev = (self.asset_rev, self._room_mod_cache_rev)
        if self._mod_index_cache.get("rev") == rev:
            return self._mod_index_cache

        by_sha: dict[str, dict[str, Any]] = {}
        host_catalog: list[dict[str, Any]] = []
        dis_cm = set(self.settings.get("disabled_char_mods") or [])
        dis_sm = set(self.settings.get("disabled_stage_mods") or [])

        # 1. Library Character Mods (char_mods/)
        for cm in pva.scan_char_mods_launcher():
            cid = str(cm.get("id") or "")
            raw_p = cm.get("path")
            if not cid or not raw_p:
                continue
            fp = Path(raw_p)
            if not fp.is_file():
                continue
            sha = npc.compute_file_sha256(fp).lower()
            sz = int(fp.stat().st_size)
            nm, vslot, pkind, title, author = self._peek_char_mod_details(fp)
            src_u = self._lookup_sub_source_url("char", cid)
            ent = {
                "id": cid,
                "type": "char",
                "name": str(cm.get("name") or nm),
                "title": str(cm.get("title") or title),
                "author": str(cm.get("author") or author),
                "project_kind": str(cm.get("project_kind") or pkind),
                "vanilla_slot": vslot,
                "base_stage_id": None,
                "sha256": sha,
                "size_bytes": sz,
                "source_url": src_u,
                "path": str(fp),
                "in_library": True,
                "enabled": cid not in dis_cm,
                "portrait_url": f"/assets/portrait/{urllib.parse.quote('mod:' + cid)}?v={self.asset_rev}",
            }
            by_sha[sha] = ent
            if ent["enabled"]:
                host_catalog.append({k: v for k, v in ent.items() if k != "path"})

        # 2. Library Stage Mods (stage_mods/)
        for sm in pva.scan_stage_mods_launcher():
            sid = str(sm.get("id") or "")
            raw_p = sm.get("path")
            if not sid or not raw_p:
                continue
            fp = Path(raw_p)
            if not fp.is_file():
                continue
            sha = npc.compute_file_sha256(fp).lower()
            sz = int(fp.stat().st_size)
            nm, base_st, author = self._peek_stage_mod_details(fp)
            src_u = self._lookup_sub_source_url("stage", sid)
            ent = {
                "id": sid,
                "type": "stage",
                "name": str(sm.get("name") or nm),
                "title": "",
                "author": str(sm.get("author") or author),
                "project_kind": "stage",
                "vanilla_slot": None,
                "base_stage_id": base_st,
                "sha256": sha,
                "size_bytes": sz,
                "source_url": src_u,
                "path": str(fp),
                "in_library": True,
                "enabled": sid not in dis_sm,
                "thumb_url": f"/assets/stage/{urllib.parse.quote('stage_mod:' + sid)}/thumb?v={self.asset_rev}",
            }
            by_sha[sha] = ent
            if ent["enabled"]:
                host_catalog.append({k: v for k, v in ent.items() if k != "path"})

        # 3. Content-Addressed Room Mod Cache (cache/room_mods/{char,stage}/)
        for mtype, ext in (("char", ".yyhchar"), ("stage", ".yyhstage")):
            sub_dir = self.room_mod_cache_dir / mtype
            if not sub_dir.is_dir():
                continue
            for fp in sub_dir.glob(f"*{ext}"):
                if not fp.is_file():
                    continue
                try:
                    sha = npc.compute_file_sha256(fp).lower()
                    if sha in by_sha:
                        continue
                    sz = int(fp.stat().st_size)
                    stem = fp.stem
                    clean_id = stem.split("_", 1)[1] if ("_" in stem and len(stem.split("_", 1)[0]) == 16) else stem
                    if mtype == "char":
                        nm, vslot, pkind, title, author = self._peek_char_mod_details(fp)
                        by_sha[sha] = {
                            "id": clean_id,
                            "type": "char",
                            "name": nm,
                            "title": title,
                            "author": author,
                            "project_kind": pkind,
                            "vanilla_slot": vslot,
                            "base_stage_id": None,
                            "sha256": sha,
                            "size_bytes": sz,
                            "source_url": "",
                            "path": str(fp),
                            "in_library": False,
                            "enabled": True,
                        }
                    else:
                        nm, base_st, author = self._peek_stage_mod_details(fp)
                        by_sha[sha] = {
                            "id": clean_id,
                            "type": "stage",
                            "name": nm,
                            "title": "",
                            "author": author,
                            "project_kind": "stage",
                            "vanilla_slot": None,
                            "base_stage_id": base_st,
                            "sha256": sha,
                            "size_bytes": sz,
                            "source_url": "",
                            "path": str(fp),
                            "in_library": False,
                            "enabled": True,
                        }
                except Exception:
                    continue

        self._mod_index_cache = {"rev": rev, "by_sha": by_sha, "host_catalog": host_catalog}
        return self._mod_index_cache

    def _build_mod_micro_thumb_b64(self, mod_type: str, mod_id: str, sha256: str) -> str:
        """Build a tiny inline data URI thumbnail (<=18KB) so Guests see portraits/thumbs BEFORE downloading."""
        if sha256 in self._mod_thumb_cache:
            return self._mod_thumb_cache[sha256]
        raw_res: tuple[bytes, str] | None = None
        try:
            if mod_type == "stage":
                raw_res = self.resolve_stage_asset(f"stage_mod:{mod_id}", "thumb")
                if raw_res is None:
                    raw_res = self.resolve_stage_asset(f"stage_mod:{mod_id}", "b")
            else:
                raw_res = self.resolve_portrait_asset(f"mod:{mod_id}")
        except Exception:
            raw_res = None
        if not raw_res or not raw_res[0]:
            self._mod_thumb_cache[sha256] = ""
            return ""
        img_bytes, mime = raw_res
        out_uri = ""
        try:
            from PIL import Image  # type: ignore
            im = Image.open(io.BytesIO(img_bytes))
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA")
            box = (160, 90) if mod_type == "stage" else (72, 72)
            im.thumbnail(box, Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            if mod_type == "stage":
                im.convert("RGB").save(buf, format="JPEG", quality=72, optimize=True)
                b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                out_uri = f"data:image/jpeg;base64,{b64}"
            else:
                im.save(buf, format="PNG", optimize=True)
                if len(buf.getvalue()) > 16000:
                    buf = io.BytesIO()
                    im.convert("RGB").save(buf, format="JPEG", quality=78, optimize=True)
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    out_uri = f"data:image/jpeg;base64,{b64}"
                else:
                    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    out_uri = f"data:image/png;base64,{b64}"
        except Exception:
            if len(img_bytes) <= 18000:
                b64 = base64.b64encode(img_bytes).decode("ascii")
                out_uri = f"data:{mime};base64,{b64}"
        if len(out_uri) > 27000:
            out_uri = ""
        self._mod_thumb_cache[sha256] = out_uri
        return out_uri

    def _build_room_mod_meta(self, mod_type: str, mod_id: str, *, pin: bool = False) -> dict[str, Any] | None:
        idx = self._get_local_mod_index()
        mtype = "stage" if mod_type in ("stage", "stage_mod") else "char"
        for ent in idx["host_catalog"]:
            if ent["type"] == mtype and ent["id"] == mod_id:
                return {
                    "id": ent["id"],
                    "type": ent["type"],
                    "name": ent["name"],
                    "title": ent.get("title", ""),
                    "author": ent.get("author", ""),
                    "project_kind": ent.get("project_kind", "original"),
                    "vanilla_slot": ent.get("vanilla_slot"),
                    "base_stage_id": ent.get("base_stage_id"),
                    "sha256": ent["sha256"],
                    "size_bytes": ent["size_bytes"],
                    "source_url": ent.get("source_url", ""),
                    "thumb_b64": self._build_mod_micro_thumb_b64(mtype, ent["id"], ent["sha256"]),
                    "pinned": bool(pin),
                }
        return None

    def _ensure_host_mod_uploads(self, room: dict[str, Any]) -> None:
        """Automatically stream guest-requested mods from Host in 512 KB chunks (zero user clicks!)."""
        pending = room.get("pending_mod_uploads") or []
        if not pending:
            return
        idx = self._get_local_mod_index()
        for item in pending:
            sha = str(item.get("sha256") or "").strip().lower()
            if not sha:
                continue
            with self._room_upload_lock:
                cur = self._room_upload_jobs.get(sha)
                if cur and cur.get("state") in ("uploading", "ready"):
                    continue
                self._room_upload_jobs[sha] = {"sha256": sha, "state": "uploading", "sent_chunks": 0, "total_chunks": 0, "error": ""}

            ent = idx["by_sha"].get(sha)
            if not ent or not ent.get("path") or not Path(ent["path"]).is_file():
                with self._room_upload_lock:
                    self._room_upload_jobs[sha] = {"sha256": sha, "state": "error", "error": "Local mod file missing"}
                continue

            def _uploader(target_sha: str, file_path: Path) -> None:
                try:
                    raw = file_path.read_bytes()
                    actual = hashlib.sha256(raw).hexdigest().lower()
                    if actual != target_sha:
                        raise ValueError("Local mod SHA-256 changed on disk")
                    chunk_sz = 512 * 1024
                    total_bytes = len(raw)
                    total_chunks = max(1, math.ceil(total_bytes / chunk_sz))
                    with self._room_upload_lock:
                        self._room_upload_jobs[target_sha]["total_chunks"] = total_chunks
                    for ci in range(total_chunks):
                        part = raw[ci * chunk_sz : (ci + 1) * chunk_sz]
                        b64 = base64.b64encode(part).decode("ascii")
                        res = self.online_client.upload_room_mod_chunk(
                            sha256=target_sha,
                            chunk_index=ci,
                            total_chunks=total_chunks,
                            total_bytes=total_bytes,
                            data_b64=b64,
                        )
                        if not res.get("ok"):
                            raise RuntimeError(str(res.get("error") or "Chunk upload failed"))
                        with self._room_upload_lock:
                            self._room_upload_jobs[target_sha]["sent_chunks"] = ci + 1
                    with self._room_upload_lock:
                        self._room_upload_jobs[target_sha]["state"] = "ready"
                except Exception as exc:
                    with self._room_upload_lock:
                        self._room_upload_jobs[target_sha]["state"] = "error"
                        self._room_upload_jobs[target_sha]["error"] = str(exc)

            threading.Thread(
                target=_uploader,
                args=(sha, Path(ent["path"])),
                daemon=True,
                name=f"yyh-mod-up-{sha[:8]}",
            ).start()

    def _auto_report_matching_synced_shas(self, room: dict[str, Any], my_pid: str) -> None:
        """Automatically notify server of any room mods we ALREADY have locally (instant 0-byte match!)."""
        rid = str(room.get("room_id") or "")
        pool = room.get("host_mod_pool") or []
        if not rid or not pool or not my_pid:
            return
        idx = self._get_local_mod_index()
        pool_shas = [str(m.get("sha256") or "").lower() for m in pool if m.get("sha256")]
        have_matching = tuple(sorted({s for s in pool_shas if s in idx["by_sha"]}))
        if not have_matching:
            return
        # Check if server already knows we have them (skip redundant POST!)
        server_missing: set[str] = set()
        for s in room.get("seats") or []:
            if s.get("player_id") == my_pid:
                server_missing = set(s.get("missing_shas") or [])
                break
        if not server_missing:
            for sp in room.get("spectators") or []:
                if sp.get("player_id") == my_pid:
                    server_missing = set(sp.get("missing_shas") or [])
                    break
        needs_refresh = any(s in server_missing for s in have_matching)
        with self._room_sync_report_lock:
            if not needs_refresh and self._room_last_synced_report == (rid, have_matching):
                return
            self._room_last_synced_report = (rid, have_matching)

        def _push_synced(shas: list[str]) -> None:
            try:
                self.online_client.update_room(synced_shas=shas)
            except Exception:
                pass

        self._online_pool.submit(_push_synced, list(have_matching))

    def start_room_mod_sync(self, room_id: str, mods: list[dict[str, Any]]) -> dict[str, Any]:
        """Download ONLY the missing minimal mods (fast-path public URL, else on-demand chunked Host Relay)."""
        with self.lock:
            if self.room_mod_sync.get("active"):
                return {"ok": False, "error": self._tr("正在同步房间模组，请稍候...", "Room mod sync already in progress.")}
        idx = self._get_local_mod_index()
        todo: list[dict[str, Any]] = []
        seen: set[str] = set()
        for m in mods:
            if not isinstance(m, dict):
                continue
            sha = str(m.get("sha256") or "").strip().lower()
            if len(sha) != 64 or sha in seen or sha in idx["by_sha"]:
                continue
            seen.add(sha)
            todo.append({
                "id": str(m.get("id") or sha[:12]),
                "type": "stage" if str(m.get("type") or "char") == "stage" else "char",
                "name": str(m.get("name") or m.get("id") or "Mod"),
                "sha256": sha,
                "size_bytes": int(m.get("size_bytes") or 0),
                "source_url": str(m.get("source_url") or "").strip(),
            })
        if not todo:
            # Already have everything locally — report matching synced SHAs immediately!
            req_shas = {str(m.get("sha256") or "").strip().lower() for m in mods if isinstance(m, dict) and m.get("sha256")}
            matching = sorted(s for s in req_shas if s in idx["by_sha"]) or sorted(idx["by_sha"].keys())[:64]
            try:
                self.online_client.update_room(synced_shas=matching)
            except Exception:
                pass
            return {"ok": True, "already_synced": True}

        with self.lock:
            self.room_mod_sync = {
                "active": True,
                "cancel": False,
                "room_id": room_id,
                "total_count": len(todo),
                "done_count": 0,
                "current_name": todo[0]["name"],
                "current_sha": todo[0]["sha256"],
                "current_pct": 0.0,
                "got_bytes": 0,
                "total_bytes": todo[0]["size_bytes"],
                "stage": "requesting",
                "error": "",
            }

        def _worker() -> None:
            ms = pva._get_mod_subs_mod()
            try:
                for i, item in enumerate(todo):
                    if self.room_mod_sync.get("cancel"):
                        raise RuntimeError(self._tr("已取消同步", "Sync cancelled"))
                    sha = item["sha256"]
                    mtype = item["type"]
                    safe_id = re.sub(r"[^a-zA-Z0-9._-]+", "_", item["id"]).strip("._-") or sha[:12]
                    ext = ".yyhstage" if mtype == "stage" else ".yyhchar"
                    with self.lock:
                        self.room_mod_sync.update({
                            "done_count": i,
                            "current_name": item["name"],
                            "current_sha": sha,
                            "current_pct": 0.0,
                            "got_bytes": 0,
                            "total_bytes": item["size_bytes"],
                            "stage": "requesting",
                            "error": "",
                        })

                    raw_bytes: bytes | None = None
                    # Fast-path 1: Public community URL if host installed from a subscription source
                    src_url = item.get("source_url") or ""
                    if src_url.startswith("https://"):
                        try:
                            with self.lock:
                                self.room_mod_sync["stage"] = "downloading_cdn"
                            def _cdn_prog(got: int, tot: int) -> None:
                                with self.lock:
                                    self.room_mod_sync["got_bytes"] = int(got)
                                    self.room_mod_sync["total_bytes"] = int(tot)
                                    self.room_mod_sync["current_pct"] = round((got / tot) * 100.0, 1) if tot > 0 else 0.0
                            tmp_p, kind, dl_b = ms.download_and_inspect_mod_archive(
                                src_url,
                                expected_sha256=sha,
                                progress_cb=_cdn_prog,
                                cancel_check=lambda: bool(self.room_mod_sync.get("cancel")),
                                proxy_url=str(self.settings.get("mod_download_proxy") or "").strip(),
                            )
                            try:
                                if dl_b is not None and hashlib.sha256(dl_b).hexdigest().lower() == sha:
                                    raw_bytes = dl_b
                                elif tmp_p and Path(tmp_p).is_file():
                                    b_disk = Path(tmp_p).read_bytes()
                                    if hashlib.sha256(b_disk).hexdigest().lower() == sha:
                                        raw_bytes = b_disk
                            finally:
                                if tmp_p:
                                    try:
                                        Path(tmp_p).unlink(missing_ok=True)
                                    except Exception:
                                        pass
                        except Exception:
                            raw_bytes = None

                    # Route 2: On-Demand Ephemeral Chunked Room Relay from Host!
                    if raw_bytes is None:
                        with self.lock:
                            self.room_mod_sync["stage"] = "waiting_host"
                        req_res = self.online_client.request_room_mod(sha)
                        if not req_res.get("ok"):
                            raise RuntimeError(str(req_res.get("error") or "Request failed"))
                        eff_rid = str(req_res.get("room_id") or room_id)
                        state_now = str(req_res.get("state") or "requested")
                        t_wait0 = time.monotonic()
                        while state_now != "ready":
                            if self.room_mod_sync.get("cancel"):
                                raise RuntimeError(self._tr("已取消同步", "Sync cancelled"))
                            if time.monotonic() - t_wait0 > 75.0:
                                raise RuntimeError(self._tr(f"等待房主发送「{item['name']}」超时", f"Timed out waiting for host to send '{item['name']}'"))
                            time.sleep(0.35)
                            st = self.online_client.room_mod_status(eff_rid, sha)
                            if not st.get("ok"):
                                raise RuntimeError(str(st.get("error") or "Status poll failed"))
                            state_now = str(st.get("state") or "idle")
                            if state_now == "error":
                                raise RuntimeError(str(st.get("error") or "Host upload failed"))
                            rc = int(st.get("received_chunks") or 0)
                            tc = int(st.get("total_chunks") or 0)
                            with self.lock:
                                self.room_mod_sync["stage"] = "host_uploading" if state_now == "uploading" else "waiting_host"
                                if tc > 0:
                                    self.room_mod_sync["current_pct"] = round((rc / tc) * 65.0, 1)

                        with self.lock:
                            self.room_mod_sync["stage"] = "downloading"
                            self.room_mod_sync["current_pct"] = 72.0
                        ok_dl, dl_bytes, dl_err = self.online_client.download_room_mod(eff_rid, sha, timeout=60.0)
                        if not ok_dl or not dl_bytes:
                            raise RuntimeError(dl_err or "Download failed")
                        raw_bytes = dl_bytes

                    # Strict local SHA-256 + Zero-ROM / Zero-Exe security verification!
                    with self.lock:
                        self.room_mod_sync["stage"] = "verifying"
                        self.room_mod_sync["current_pct"] = 92.0
                    actual_sha = hashlib.sha256(raw_bytes).hexdigest().lower()
                    if actual_sha != sha:
                        raise RuntimeError(self._tr("模组 SHA-256 校验失败，已拒绝安装", "Mod SHA-256 verification failed"))

                    tmp_chk = Path(tempfile.gettempdir()) / f"yyh_rmod_chk_{sha[:12]}{ext}"
                    try:
                        tmp_chk.write_bytes(raw_bytes)
                        kind_chk, clean_bytes = ms.inspect_local_mod_archive(tmp_chk)
                        expected_kind = "stage_mod" if mtype == "stage" else "char_mod"
                        if kind_chk != expected_kind or clean_bytes is None:
                            raise ValueError(self._tr(f"模组安全校验未通过（期望 {expected_kind}，实际 {kind_chk}）", f"Mod security audit failed (expected {expected_kind}, got {kind_chk})"))
                    finally:
                        try:
                            tmp_chk.unlink(missing_ok=True)
                        except Exception:
                            pass

                    # Save into content-addressed cache/room_mods/<type>/<sha[:16]>_<safe_id><ext>
                    dst_dir = self.room_mod_cache_dir / mtype
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    dst_path = dst_dir / f"{sha[:16]}_{safe_id}{ext}"
                    tmp_dst = dst_path.with_suffix(ext + ".tmp")
                    tmp_dst.write_bytes(raw_bytes)
                    os.replace(tmp_dst, dst_path)

                    with self.lock:
                        self._room_mod_cache_rev += 1
                        self.room_mod_sync["done_count"] = i + 1
                        self.room_mod_sync["current_pct"] = 100.0

                    # Immediately report updated local SHA-256 to the room!
                    fresh_idx = self._get_local_mod_index()
                    target_shas = {str(m.get("sha256") or "").strip().lower() for m in mods if isinstance(m, dict) and m.get("sha256")}
                    target_shas.add(sha)
                    synced_subset = sorted(s for s in target_shas if s in fresh_idx["by_sha"])
                    self.online_client.update_room(synced_shas=synced_subset)

                with self.lock:
                    self.room_mod_sync["active"] = False
                    self.room_mod_sync["stage"] = "done"
                    self.room_mod_sync["error"] = ""
            except Exception as exc:
                with self.lock:
                    self.room_mod_sync["active"] = False
                    self.room_mod_sync["stage"] = "error"
                    self.room_mod_sync["error"] = str(exc)

        threading.Thread(target=_worker, daemon=True, name="yyh-room-mod-sync").start()
        return {"ok": True, "count": len(todo)}

    def save_room_mod_to_library(self, sha256: str) -> dict[str, Any]:
        """Permanently copy a cached room mod into char_mods/ or stage_mods/ without clobbering conflicts."""
        sha = str(sha256 or "").strip().lower()
        idx = self._get_local_mod_index()
        ent = idx["by_sha"].get(sha)
        if not ent or not ent.get("path") or not Path(ent["path"]).is_file():
            return {"ok": False, "error": self._tr("未找到已缓存的房间模组", "Cached room mod not found.")}
        if ent.get("in_library"):
            return {"ok": True, "already_in_library": True, "id": ent["id"]}
        src = Path(ent["path"])
        raw = src.read_bytes()
        mtype = ent["type"]
        base_id = str(ent["id"] or sha[:12])
        if mtype == "stage":
            cand = pva.STAGE_MODS_DIR / f"{base_id}.yyhstage"
            override_id = f"{base_id}_{sha[:6]}" if (cand.is_file() and npc.compute_file_sha256(cand).lower() != sha) else base_id
            info = pva.install_stage_mod_bytes_launcher(raw, override_id=override_id)
            with self.lock:
                if info["id"] in self.settings["disabled_stage_mods"]:
                    self.settings["disabled_stage_mods"].remove(info["id"])
                self.asset_rev += 1
                pva.save_user_settings(self.settings)
        else:
            cand = pva.CHAR_MODS_DIR / f"{base_id}.yyhchar"
            override_id = f"{base_id}_{sha[:6]}" if (cand.is_file() and npc.compute_file_sha256(cand).lower() != sha) else base_id
            info = pva.install_char_mod_bytes_launcher(raw, override_id=override_id)
            with self.lock:
                if info["id"] in self.settings["disabled_char_mods"]:
                    self.settings["disabled_char_mods"].remove(info["id"])
                self.asset_rev += 1
                pva.save_user_settings(self.settings)
        return {
            "ok": True,
            "kind": "stage_mod" if mtype == "stage" else "char_mod",
            "info": info,
            "mods": self.get_mods_payload(),
            "fighters": self.get_fighters_payload(),
            "stages": self.get_stages_payload(),
        }

    def _stop_ranked_ai_server(self) -> None:
        srv = self._ranked_ai_srv
        self._ranked_ai_srv = None
        if srv is not None:
            try:
                srv["stop"].set()
            except Exception:
                pass
            try:
                srv["sock"].close()
            except Exception:
                pass
            close_conns = srv.get("close_conns")
            if callable(close_conns):
                try:
                    close_conns()
                except Exception:
                    pass

    def detect_supported_ranked_ai_models(self) -> list[str]:
        """Detect which local ranked AI model families exist on disk so the server only matches runnable AIs."""
        supported: list[str] = ["rom_cpu"]
        try:
            p30 = pva.PRESET_MAP.get("v22_master") or pva.PRESETS[0]
            for rel in (p30.duel_onnx_rel, p30.duel_ckpt_rel, p30.duel_fallback_ckpt_rel):
                if rel and (pva.ROOT / rel).is_file():
                    supported.append("v30")
                    break
        except Exception:
            pass
        try:
            p35 = pva.PRESET_MAP.get("v35_release")
            if p35 is not None:
                for rel in (p35.duel_onnx_rel, p35.duel_ckpt_rel, p35.duel_fallback_ckpt_rel):
                    if rel and (pva.ROOT / rel).is_file():
                        supported.append("v35")
                        break
        except Exception:
            pass
        return supported

    def _start_ranked_ai_server(self, ai_cfg: dict[str, Any]) -> int:
        """Start an ephemeral 127.0.0.1 TCP AI server pinned to exact server-assigned tier parameters."""
        import socket

        self._stop_ranked_ai_server()
        pva.ensure_ai_backend()
        ai_kind = str(ai_cfg.get("kind") or "v30").strip().lower()
        cache_key = "v35" if (ai_kind == "v35" and "v35_release" in pva.PRESET_MAP) else "v30"
        with self.lock:
            model = self._ranked_ai_models.get(cache_key)
            if model is None:
                if cache_key == "v35":
                    ckpt_path, _ = pva.PRESET_MAP["v35_release"].resolve_ckpt_and_tag("1v1")
                else:
                    # Reuses classic V3.0 model (works seamlessly with both v30final_4tier.pt & v30_duel.onnx!)
                    ckpt_path, _ = pva.PRESETS[0].resolve_ckpt_and_tag("1v1")
                model, _kind = pva.load_ai_model(ckpt_path)
                self._ranked_ai_models[cache_key] = model
                if cache_key == "v30":
                    self._ranked_ai_model = model

        freq = max(4, min(48, int(ai_cfg.get("decision_freq") or (4 if cache_key == "v35" else 8))))
        temp = max(0.1, min(3.0, float(ai_cfg.get("temperature") or (0.25 if cache_key == "v35" else 0.35))))
        clean_rules = bool(ai_cfg.get("clean_rules", True))
        badge = str(ai_cfg.get("tier_badge") or ("V3.5" if cache_key == "v35" else "V3.0"))

        srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv_sock.bind(("127.0.0.1", 0))
        srv_sock.listen(4)
        srv_sock.settimeout(0.5)
        port = int(srv_sock.getsockname()[1])
        stop_ev = threading.Event()
        conn_lock = threading.Lock()
        active_conns: set[socket.socket] = set()
        agent_lock = threading.Lock()
        agent_p2 = pva.LiveAIAgent(
            model,
            target_slot=3,
            temperature=temp,
            human_pause=0.0,
            style_id=-1,
            clean_rules=clean_rules,
            single_lane=False,
            decision_freq=freq,
            seed=int(time.time() * 1000) & 0x7FFFFFFF,
        )
        agent_p2.pick_style()

        def _close_all_conns(keep: socket.socket | None = None) -> None:
            with conn_lock:
                stale = [c for c in active_conns if c is not keep]
                for c in stale:
                    active_conns.discard(c)
            for c in stale:
                try:
                    c.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    c.close()
                except Exception:
                    pass

        def _send(conn: socket.socket, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
            conn.sendall(f"{len(raw)} ".encode("ascii") + raw)

        def _recv(reader: Any) -> dict[str, Any] | None:
            buf = bytearray()
            while len(buf) < 24:
                ch = reader.read(1)
                if not ch:
                    return None
                if ch == b" ":
                    break
                buf.extend(ch)
            if not buf:
                return None
            n = int(buf.decode("ascii"))
            data = reader.read(n)
            if not data or len(data) < n:
                return None
            return json.loads(data.decode("utf-8"))

        def _serve_conn(conn: socket.socket) -> None:
            reader = None
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                try:
                    conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                except OSError:
                    pass
                conn.settimeout(None)
                reader = conn.makefile("rb")
                while not stop_ev.is_set():
                    msg = _recv(reader)
                    if msg is None:
                        break
                    mt = msg.get("type")
                    if mt == "hello":
                        _send(conn, {"ok": True})
                    elif mt == "reset":
                        with agent_lock:
                            agent_p2.reset()
                        _send(conn, {"ok": True})
                    elif mt == "done":
                        _send(conn, {"ok": True})
                        break
                    elif mt == "step":
                        p2_pads = [0, 0, 0, 0]
                        if msg.get("ai_p2"):
                            try:
                                fighters, objects = pva.decode_snapshot(msg)
                                with agent_lock:
                                    p2_pads, _ = agent_p2.decide(fighters, objects)
                            except Exception as step_exc:
                                pva._console(f"[天梯AI] 单帧推理异常（保持连接不中断）: {step_exc}")
                                p2_pads = [0, 0, 0, 0]
                        _send(conn, {"p1": [0, 0, 0, 0], "p2": p2_pads, "hud": badge})
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
                pass
            except Exception as exc:
                if not stop_ev.is_set():
                    pva._console(f"[天梯AI] 本地桥接连接异常退出（等待客户端自动重连）: {exc}")
            finally:
                if reader is not None:
                    try:
                        reader.close()
                    except Exception:
                        pass
                with conn_lock:
                    active_conns.discard(conn)
                try:
                    conn.close()
                except Exception:
                    pass

        def _loop() -> None:
            while not stop_ev.is_set():
                try:
                    conn, _ = srv_sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                # Replace any stale/half-open connection (e.g. after Windows Modern Standby) immediately
                with conn_lock:
                    active_conns.add(conn)
                _close_all_conns(keep=conn)
                threading.Thread(
                    target=_serve_conn,
                    args=(conn,),
                    daemon=True,
                    name=f"yyh-rk-ai-conn-{port}",
                ).start()

        th = threading.Thread(target=_loop, daemon=True, name=f"yyh-rk-ai-{port}")
        th.start()
        self._ranked_ai_srv = {
            "sock": srv_sock,
            "stop": stop_ev,
            "thread": th,
            "port": port,
            "close_conns": _close_all_conns,
        }
        return port

    def _stop_room_ai_server(self) -> None:
        srv = self._room_ai_srv
        self._room_ai_srv = None
        if srv is not None:
            try:
                srv["stop"].set()
            except Exception:
                pass
            try:
                srv["sock"].close()
            except Exception:
                pass
            close_conns = srv.get("close_conns")
            if callable(close_conns):
                try:
                    close_conns()
                except Exception:
                    pass

    def _start_room_multi_ai_server(self, mode: str, neural_ai_seats: list[dict[str, Any]]) -> int:
        """Start an ephemeral 127.0.0.1 TCP Multi-Seat AI server driving 1..4 neural AI seats in a custom room."""
        import socket

        self._stop_room_ai_server()
        pva.ensure_ai_backend()
        active_slots = MODE_ACTIVE_SLOTS.get(mode, (0, 3))
        seats_cfg: dict[int, SeatConfig] = {
            sl: SeatConfig(slot=sl, char_id="random", brain="human", device="auto", style_id=-1)
            for sl in active_slots
        }
        for ent in neural_ai_seats:
            sl = int(ent.get("slot", 0))
            if sl in seats_cfg:
                seats_cfg[sl] = SeatConfig(
                    slot=sl,
                    char_id="random",
                    brain=str(ent.get("brain") or "v22_pro"),
                    device="auto",
                    style_id=int(ent.get("style_id", -1)),
                )

        rt = MultiSeatAIRuntime(
            root=ROOT,
            mode=mode,
            seats=seats_cfg,
            preset_map=pva.PRESET_MAP,
            load_model_fn=pva.load_ai_model,
            agent_cls=pva.LiveAIAgent,
            single_lane=False,
            fallback_brain="v22_pro",
            toggle_port=0,
        )

        srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv_sock.bind(("127.0.0.1", 0))
        srv_sock.listen(4)
        srv_sock.settimeout(0.5)
        port = int(srv_sock.getsockname()[1])
        stop_ev = threading.Event()
        conn_lock = threading.Lock()
        active_conns: set[socket.socket] = set()
        rt_lock = threading.Lock()

        def _close_all_conns(keep: socket.socket | None = None) -> None:
            with conn_lock:
                stale = [c for c in active_conns if c is not keep]
                for c in stale:
                    active_conns.discard(c)
            for c in stale:
                try:
                    c.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    c.close()
                except Exception:
                    pass

        def _send(conn: socket.socket, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
            conn.sendall(f"{len(raw)} ".encode("ascii") + raw)

        def _recv(reader: Any) -> dict[str, Any] | None:
            buf = bytearray()
            while len(buf) < 24:
                ch = reader.read(1)
                if not ch:
                    return None
                if ch == b" ":
                    break
                buf.extend(ch)
            if not buf:
                return None
            n = int(buf.decode("ascii"))
            data = reader.read(n)
            if not data or len(data) < n:
                return None
            return json.loads(data.decode("utf-8"))

        def _serve_conn(conn: socket.socket) -> None:
            reader = None
            try:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                conn.settimeout(None)
                reader = conn.makefile("rb")
                while not stop_ev.is_set():
                    msg = _recv(reader)
                    if msg is None:
                        break
                    mt = msg.get("type")
                    if mt == "hello":
                        _send(conn, {"ok": True})
                    elif mt == "reset":
                        with rt_lock:
                            rt.reset_all()
                        _send(conn, {"ok": True})
                    elif mt == "done":
                        _send(conn, {"ok": True})
                        break
                    elif mt == "step":
                        ai_ports = msg.get("ai_ports")
                        if not isinstance(ai_ports, list):
                            ai_ports = [bool(msg.get("ai_p1")), bool(msg.get("ai_p2")), False, False]
                        pads_out = {"p1": [0, 0, 0, 0], "p2": [0, 0, 0, 0], "p3": [0, 0, 0, 0], "p4": [0, 0, 0, 0]}
                        try:
                            fighters, objects = pva.decode_snapshot(msg)
                            with rt_lock:
                                pads_out, _, _ = rt.step(
                                    [bool(x) for x in ai_ports[:4]],
                                    fighters,
                                    objects,
                                    port_slots=msg.get("port_slots"),
                                    vanilla_menu=False,
                                )
                        except Exception as step_exc:
                            pva._console(f"[房间AI] 多席位单帧推理异常: {step_exc}")
                        _send(conn, {**pads_out, "hud": "ROOM-AI"})
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
                pass
            finally:
                if reader is not None:
                    try:
                        reader.close()
                    except Exception:
                        pass
                with conn_lock:
                    active_conns.discard(conn)
                try:
                    conn.close()
                except Exception:
                    pass

        def _loop() -> None:
            while not stop_ev.is_set():
                try:
                    conn, _ = srv_sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                with conn_lock:
                    active_conns.add(conn)
                _close_all_conns(keep=conn)
                threading.Thread(target=_serve_conn, args=(conn,), daemon=True, name=f"yyh-rm-ai-conn-{port}").start()

        th = threading.Thread(target=_loop, daemon=True, name=f"yyh-rm-ai-{port}")
        th.start()
        self._room_ai_srv = {
            "sock": srv_sock,
            "stop": stop_ev,
            "thread": th,
            "port": port,
            "close_conns": _close_all_conns,
        }
        return port

    def stop_netplay(self) -> None:
        proc = self.netplay_proc
        self.netplay_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self._stop_ranked_ai_server()
        self._stop_room_ai_server()
        self.netplay_state["running"] = False

    def launch_netplay_match(self, match: dict[str, Any]) -> dict[str, Any]:
        rom_abs = Path(self.rom_info.get("abs_path") or self.rom_info["path"]) if self.rom_info else None
        if not rom_abs or not rom_abs.is_file():
            return {"ok": False, "error": self._tr("请先导入本地合法 ROM", "Please import your legal local MD ROM first.")}
        if self.netplay_proc is not None and self.netplay_proc.poll() is None:
            return {"ok": False, "error": self._tr("已有正在运行中的联机对局窗口", "An online match window is already running.")}

        # Stop any warm-up AI sparring session cleanly before entering real PvP/PvE!
        self.stop_battle()
        self.stop_replay_viewer()

        mid = str(match.get("match_id") or "")
        is_lan = bool(match.get("lan_direct"))
        is_ranked = bool(match.get("ranked"))
        is_local_ai = (str(match.get("transport") or "").lower() == "local_ai")
        with self.lock:
            if not is_lan and mid and mid in self._launched_match_ids:
                return {"ok": True, "already_launched": True, "match_id": mid}
            if mid and not is_lan:
                self._launched_match_ids.add(mid)
        seat = int(match.get("local_seat", 0))
        res_path = Path(tempfile.gettempdir()) / f"yyh_net_res_{mid}_s{seat}.json"
        if res_path.exists():
            try:
                res_path.unlink()
            except Exception:
                pass

        ai_port = 0
        rom_cpu_diff = int(match.get("rom_cpu_diff", -1)) if match.get("rom_cpu_diff") is not None else -1
        started_room_ai = False
        started_ranked_ai = False
        local_ai_mask = int(match.get("local_ai_mask", 0))

        # 1. Start Ranked-PvE AI bridge OR Custom Room Multi-Seat Neural AI bridge!
        if is_ranked and is_local_ai:
            ai_cfg = (match.get("ai_opponent") or {}).get("ai_config") or {}
            if not ai_cfg:
                for pl in match.get("players") or []:
                    if pl.get("is_ai") and pl.get("ai_config"):
                        ai_cfg = pl["ai_config"]
                        break
            if str(ai_cfg.get("kind") or "") == "rom_cpu":
                rom_cpu_diff = int(ai_cfg.get("rom_diff") if ai_cfg.get("rom_diff") is not None else 6)
                ai_port = 0
            else:
                try:
                    ai_port = self._start_ranked_ai_server(ai_cfg)
                    started_ranked_ai = True
                except Exception as exc:
                    with self.lock:
                        self._launched_match_ids.discard(mid)
                    return {"ok": False, "error": self._tr(f"启动本地天梯 AI 推理引擎失败: {exc}", f"Failed to start local Ranked AI engine: {exc}")}
        elif (not is_ranked) and local_ai_mask > 0:
            neural_ai_seats = match.get("neural_ai_seats") or []
            try:
                ai_port = self._start_room_multi_ai_server(str(match.get("mode") or "1v1"), neural_ai_seats)
                started_room_ai = True
            except Exception as exc:
                with self.lock:
                    self._launched_match_ids.discard(mid)
                return {"ok": False, "error": self._tr(f"启动房间多席位 AI 推理引擎失败: {exc}", f"Failed to start room multi-seat AI engine: {exc}")}

        # 2. Deterministically compile server-ordered Character Mods (.yyhpatch) & Stage Mod dir (non-ranked only!)
        runtime_mod_patch: Path | None = None
        runtime_stage_mod_dir: Path | None = None
        mod_names: dict[int, str] = {}
        mod_ids: dict[int, str] = {}
        if not is_ranked:
            mod_idx = self._get_local_mod_index()
            char_plan = match.get("char_mods_plan") or []
            if char_plan:
                try:
                    mod_assignments: list[tuple[int, Path]] = []
                    for item in char_plan:
                        sha = str(item.get("sha256") or "").strip().lower()
                        sl = int(item["slot"])
                        ent = mod_idx["by_sha"].get(sha)
                        if not ent or not ent.get("path") or not Path(ent["path"]).is_file():
                            raise FileNotFoundError(self._tr(f"缺少角色模组「{item.get('name') or item.get('mod_id')}」，请先同步！", f"Missing required character mod '{item.get('name') or item.get('mod_id')}' — please sync first!"))
                        mp = Path(ent["path"])
                        mod_assignments.append((sl, mp))
                        mod_names[sl + 1] = str(item.get("name") or ent.get("name") or mp.stem)[:12]
                        mod_ids[sl + 1] = str(item.get("mod_id") or ent.get("id") or mp.stem)
                    used_van = {int(x) for x in (match.get("used_vanilla_slots") or [])}
                    rom_crc_cur = str((self.rom_info or {}).get("crc32") or "")
                    runtime_mod_patch = pva.prepare_runtime_multi_mod_patch(
                        mod_assignments, used_van, rom_abs, rom_crc_cur
                    )
                except Exception as exc:
                    if started_room_ai:
                        self._stop_room_ai_server()
                    with self.lock:
                        self._launched_match_ids.discard(mid)
                    return {"ok": False, "error": self._tr(f"编译联机角色模组失败: {exc}", f"Failed compiling room character mods: {exc}")}

            stage_mod = match.get("stage_mod")
            if isinstance(stage_mod, dict) and stage_mod.get("sha256"):
                try:
                    sm_sha = str(stage_mod["sha256"]).strip().lower()
                    sm_ent = mod_idx["by_sha"].get(sm_sha)
                    if not sm_ent or not sm_ent.get("path") or not Path(sm_ent["path"]).is_file():
                        raise FileNotFoundError(self._tr(f"缺少地图模组「{stage_mod.get('name') or stage_mod.get('id')}」，请先同步！", f"Missing required stage mod '{stage_mod.get('name') or stage_mod.get('id')}' — please sync first!"))
                    runtime_stage_mod_dir, _ = pva.extract_stage_mod_for_runtime(Path(sm_ent["path"]))
                except Exception as exc:
                    if started_room_ai:
                        self._stop_room_ai_server()
                    with self.lock:
                        self._launched_match_ids.discard(mid)
                    return {"ok": False, "error": self._tr(f"解包联机地图模组失败: {exc}", f"Failed preparing room stage mod: {exc}")}

        hd_packs = [str(d) for d in self._enabled_hd_pack_dirs()] if self._hd_visuals_active() else []
        net_live_keys_path = Path(tempfile.gettempdir()) / f"yyh_net_live_keys_{mid}_s{seat}.txt"
        self._net_live_keys_path = net_live_keys_path
        cfg_path = npc.write_netplay_cfg(
            match,
            rom_path=rom_abs,
            result_out=res_path,
            hd_packs=hd_packs,
            mod_patch_path=runtime_mod_patch,
            stage_mod_dir=runtime_stage_mod_dir,
            mod_names=mod_names or None,
            mod_ids=mod_ids or None,
            custom_kb=self.settings.get("custom_kb") or {},
            custom_pad=self.settings.get("custom_pad") or {},
            live_keys_file=net_live_keys_path,
            sound_on=bool(self.settings.get("sound_on", True)),
            zoom=int(self.settings.get("zoom", 4)),
            render_mode=(0 if self._hd_visuals_active() else 2),
            lang=str(self.settings.get("lang") or "zh"),
            chromeless=False,
            ai_port=ai_port,
            rom_cpu_diff=rom_cpu_diff,
        )
        log_path = Path(tempfile.gettempdir()) / f"yyh_net_log_{mid}_s{seat}.txt"
        proc = npc.spawn_netplay_process(cfg_path, python_exe=sys.executable, log_path=log_path)
        self.netplay_proc = proc
        self.netplay_state = {
            "running": True,
            "match_id": mid,
            "match_type": "pve" if (is_ranked and is_local_ai) else ("pvp" if is_ranked else "room"),
            "ai_opponent": match.get("ai_opponent"),
            "status": "playing",
            "last_result": None,
            "last_settlement": None,
            "saved_local_replays": [],
            "error": "",
        }
        rom_crc_snap = str((self.rom_info or {}).get("crc32") or "")
        rom_name_snap = str((self.rom_info or {}).get("name") or rom_abs.name)
        match_snap = dict(match)
        can_report = (seat >= 0) or (local_ai_mask > 0)

        def _monitor() -> None:
            try:
                rc = proc.wait()
                res_obj = None
                if res_path.is_file():
                    try:
                        res_obj = json.loads(res_path.read_text(encoding="utf-8"))
                    except Exception:
                        res_obj = None
                err_tail = ""
                if res_obj is None and rc != 0:
                    try:
                        if log_path.is_file():
                            lines = [ln.strip() for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                            err_tail = " | ".join(lines[-3:])[:260]
                    except Exception:
                        err_tail = ""
                    self.netplay_state["error"] = self._tr(
                        f"联机对战窗口异常退出 (code={rc}){(': ' + err_tail) if err_tail else ''}",
                        f"Online match window exited abnormally (code={rc}){(': ' + err_tail) if err_tail else ''}",
                    )
                    if is_local_ai or (not match.get("lan_direct")):
                        res_obj = {"match_id": mid, "status": "aborted", "confirmed_frames": 0, "error": err_tail}
                elif res_obj is None and is_local_ai:
                    # Process terminated abruptly without writing JSON -> report abort for Anti-SL settlement
                    res_obj = {"match_id": mid, "status": "aborted", "confirmed_frames": 0}
                self.netplay_state["last_result"] = res_obj
                if res_obj and res_obj.get("input_log_hex") and bool(self.settings.get("record_replay", True)):
                    try:
                        saved_rps = pva.save_netplay_local_replays(
                            match=match_snap,
                            result_obj=res_obj,
                            rom_crc32=rom_crc_snap,
                            rom_name=rom_name_snap,
                            rom_cpu_diff=rom_cpu_diff,
                        )
                        self.netplay_state["saved_local_replays"] = [str(p) for p in saved_rps]
                    except Exception as _rpe:
                        pva._console(f"[联机回放] 本地回放保存失败: {_rpe}")
                if res_obj and can_report and not match.get("lan_direct") and self.online_client.session_token:
                    claim_dc = res_obj.get("status") in ("disconnect", "handshake_timeout", "aborted")
                    rep = self.online_client.report_match(mid, res_obj, claim_disconnect=claim_dc)
                    self.netplay_state["last_settlement"] = rep.get("settlement") or rep
                    self.netplay_state["status"] = "error" if (rc != 0 and err_tail) else str(res_obj.get("status") or "finished")
                    self._online_cache["ts"] = 0.0
                    self._trigger_slow_online_refresh(force=True)
                else:
                    self.netplay_state["status"] = "error" if (rc != 0 and err_tail) else str((res_obj or {}).get("status") or "closed")
                self.netplay_state["running"] = False
            except Exception as exc:
                self.netplay_state["running"] = False
                self.netplay_state["status"] = "error"
                self.netplay_state["error"] = str(exc)
            finally:
                if self._net_live_keys_path == net_live_keys_path:
                    self._net_live_keys_path = None
                try:
                    net_live_keys_path.unlink(missing_ok=True)
                except Exception:
                    pass
                if started_ranked_ai:
                    self._stop_ranked_ai_server()
                if started_room_ai:
                    self._stop_room_ai_server()

        threading.Thread(target=_monitor, daemon=True).start()
        return {"ok": True, "match_id": mid, "cfg_path": str(cfg_path)}

    @staticmethod
    def _normalize_fighter_idx(raw: Any, default: int = 4) -> int:
        try:
            v = int(raw)
        except Exception:
            return default
        if 1 <= v <= 11:
            return v
        return int(pva.CHAR_TO_ROM_IDX.get(v, default))

    def launch_lan_direct(self, body: dict[str, Any]) -> dict[str, Any]:
        """Launch a Zero-Server Direct LAN UDP P2P 1v1 rollback match."""
        local_seat = 1 if int(body.get("local_seat", 0)) == 1 else 0
        p1_f = self._normalize_fighter_idx(body.get("p1_fighter", 4), 4)
        p2_f = self._normalize_fighter_idx(body.get("p2_fighter", 5), 5)
        stage = int(body.get("stage", 6))
        if stage < 0 or stage > 14 or (stage & 1) != 0:
            stage = 6
        rtw = max(1, min(5, int(body.get("rounds_to_win", 2))))
        delay = max(0, min(6, int(body.get("input_delay", 1))))
        bind_port = max(1024, min(65535, int(body.get("bind_port", 19992 if local_seat == 0 else 19993))))
        peer_port = max(1024, min(65535, int(body.get("peer_port", 19993 if local_seat == 0 else 19992))))
        peer_ip = str(body.get("peer_ip") or "127.0.0.1").strip()
        if not peer_ip:
            return {"ok": False, "error": self._tr("请输入对方局域网 IP 地址", "Please enter the opponent's LAN IP address.")}
        p1_name = str(body.get("p1_name") or self.online_client.identity.get("nickname") or "1P").strip()[:24]
        p2_name = str(body.get("p2_name") or "2P").strip()[:24]
        match = {
            "match_id": f"lan_{int(time.time())}",
            "session_token": "00112233445566778899aabbccddeeff",
            "mode": "1v1",
            "ranked": False,
            "lan_direct": True,
            "player_count": 2,
            "local_seat": local_seat,
            "slots": [p1_f, 0, 0, p2_f],
            "teams": [1, 0, 0, 4],
            "stage": stage,
            "rounds_to_win": rtw,
            "input_delay": delay,
            "max_rollback": 8,
            "transport": "p2p",
            "bind_port": bind_port,
            "peer_ip": peer_ip,
            "peer_port": peer_port,
            "players": [
                {"seat": 0, "nickname": p1_name},
                {"seat": 1, "nickname": p2_name},
            ],
        }
        return self.launch_netplay_match(match)

    # ---- Online Incremental Auto-Updater (Ed25519 Signed) -------------------

    def _serialize_update_plan(self, plan: Any) -> dict[str, Any] | None:
        if plan is None:
            return None
        upd_mod = pva._get_updater_mod()
        fmt = upd_mod.format_bytes if upd_mod is not None else (lambda b: f"{b} B")
        return {
            "current_version": str(plan.current_version),
            "target_version": str(plan.target_version),
            "target_tag": str(plan.target_tag),
            "release_date": str(plan.release_date),
            "min_base_version": str(plan.min_base_version),
            "full_package_url": str(plan.full_package_url),
            "is_newer": bool(plan.is_newer),
            "is_downgrade": bool(plan.is_downgrade),
            "requires_full_package": bool(plan.requires_full_package),
            "signature_info": str(plan.signature_info),
            "source_name": str(plan.source_used.name),
            "source_url": str(plan.source_used.base_url),
            "changelog_zh": list(plan.changelog_zh),
            "changelog_en": list(plan.changelog_en),
            "download_core": bool(plan.download_core),
            "core_changed_count": int(plan.core_changed_count),
            "download_large_count": len(plan.download_large_files),
            "skipped_large_count": len(plan.skipped_large_files),
            "total_download_bytes": int(plan.total_download_bytes),
            "total_download_text": fmt(int(plan.total_download_bytes)),
            "saved_bytes": int(plan.saved_bytes),
            "saved_text": fmt(int(plan.saved_bytes)),
        }

    def get_update_status_payload(self) -> dict[str, Any]:
        with self.update_lock:
            upd_cfg = dict(self.settings.get("update") or {})
            return {
                **self.update_state,
                "progress": dict(self.update_state.get("progress") or {}),
                "settings": {
                    "auto_check": bool(upd_cfg.get("auto_check", True)),
                    "custom_mirror_url": str(upd_cfg.get("custom_mirror_url") or ""),
                    "last_check_ts": float(upd_cfg.get("last_check_ts") or 0.0),
                },
            }

    def get_update_badge_summary(self) -> dict[str, Any]:
        with self.update_lock:
            p = self.update_state.get("plan")
            return {
                "enabled": bool(self.update_state.get("enabled")),
                "status": str(self.update_state.get("status") or "idle"),
                "has_update": bool(isinstance(p, dict) and p.get("is_newer")),
                "target_version": str(p.get("target_version") or "") if isinstance(p, dict) else "",
                "total_download_text": str(p.get("total_download_text") or "") if isinstance(p, dict) else "",
            }

    def _maybe_start_silent_update_check(self) -> None:
        if not pva.ENABLE_ONLINE_UPDATER:
            return
        upd_mod = pva._get_updater_mod()
        if upd_mod is None:
            return

        periodic_sec = float(getattr(upd_mod, "PERIODIC_CHECK_INTERVAL_SEC", 30 * 60))

        def _bg() -> None:
            # 1. Startup silent check (5-minute cooldown so new releases appear promptly on reopen)
            time.sleep(3.5)
            try:
                upd_cfg = upd_mod.normalize_update_settings(self.settings.get("update"))
                last_ts = float(upd_cfg.get("last_check_ts") or 0.0)
                if upd_cfg.get("auto_check", True) and (time.time() - last_ts >= float(upd_mod.AUTO_CHECK_INTERVAL_SEC)):
                    self.check_for_updates(silent=True)
            except Exception:
                pass

            # 2. Periodic in-session silent check every 30 minutes while launcher stays open
            while True:
                time.sleep(periodic_sec)
                try:
                    upd_cfg = upd_mod.normalize_update_settings(self.settings.get("update"))
                    if not upd_cfg.get("auto_check", True):
                        continue
                    with self.update_lock:
                        st = str(self.update_state.get("status") or "idle")
                    if st in ("checking", "downloading", "applying", "applied"):
                        continue
                    if self.netplay_state.get("running") or self.battle_state.get("running"):
                        continue
                    self.check_for_updates(silent=True)
                except Exception:
                    pass

        threading.Thread(target=_bg, daemon=True, name="yyh-silent-update-check").start()

    def check_for_updates(self, *, silent: bool = False) -> dict[str, Any]:
        upd_mod = pva._get_updater_mod()
        if not pva.ENABLE_ONLINE_UPDATER or upd_mod is None:
            return {"ok": False, "error": self._tr("在线更新功能未启用", "Online updater is disabled."), "update": self.get_update_status_payload()}
        with self.update_lock:
            if self.update_state.get("status") in ("downloading", "applying"):
                return {"ok": True, "update": self.get_update_status_payload()}
            if not silent:
                self.update_state["status"] = "checking"
                self.update_state["error"] = ""
        try:
            upd_cfg = upd_mod.normalize_update_settings(self.settings.get("update"))
            sources = upd_mod.build_source_chain(upd_cfg)
            manifest, src_used, sig_info = upd_mod.fetch_verified_manifest(sources)
            plan = upd_mod.plan_update(ROOT, pva.LAUNCHER_VERSION, manifest, src_used, sig_info)
            new_upd_cfg = upd_mod.merge_learned_mirrors(upd_cfg, manifest)
            new_upd_cfg["last_check_ts"] = time.time()
            with self.lock:
                self.settings["update"] = new_upd_cfg
                pva.save_user_settings(self.settings)
            ser = self._serialize_update_plan(plan)
            with self.update_lock:
                self._update_plan = plan
                self._update_sources = sources
                self.update_state["plan"] = ser
                self.update_state["error"] = ""
                self.update_state["last_checked_ts"] = time.time()
                self.update_state["status"] = "available" if plan.is_newer else "up_to_date"
            return {"ok": True, "update": self.get_update_status_payload()}
        except Exception as exc:
            err_msg = str(exc)
            with self.update_lock:
                if not silent:
                    self.update_state["status"] = "error"
                    self.update_state["error"] = err_msg
                elif self.update_state.get("status") == "checking":
                    self.update_state["status"] = "idle"
            return {"ok": False, "error": err_msg, "update": self.get_update_status_payload()}

    def start_update_download(self) -> dict[str, Any]:
        upd_mod = pva._get_updater_mod()
        if not pva.ENABLE_ONLINE_UPDATER or upd_mod is None:
            return {"ok": False, "error": self._tr("在线更新功能未启用", "Online updater is disabled.")}
        if self.battle_state.get("running") or self.netplay_state.get("running") or (
            self.replay_proc is not None and self.replay_proc.poll() is None
        ):
            return {"ok": False, "error": self._tr("请先关闭正在运行的游戏/回放/联机窗口，再执行更新", "Please close any active game/replay/netplay window before updating.")}
        with self.update_lock:
            if self.update_state.get("status") in ("downloading", "applying"):
                return {"ok": True, "update": self.get_update_status_payload()}
            plan = self._update_plan
            sources = list(self._update_sources)
            if plan is None or not plan.is_newer:
                return {"ok": False, "error": self._tr("当前暂无可安装的新版本，请先检查更新", "No newer update available yet — please click Check Now first.")}
            if plan.requires_full_package:
                return {"ok": False, "error": self._tr(
                    f"本次更新需要底层运行库 v{plan.min_base_version}，请前往官网或 GitHub 下载新版完整压缩包",
                    f"This update requires base runtime v{plan.min_base_version}. Please download the full archive from the website or GitHub Releases.",
                )}
            if upd_mod.is_dev_workspace(ROOT):
                return {"ok": False, "error": self._tr(
                    "检测到开发工作区，已启用防误覆盖保护（请使用普通解压发行包测试在线更新）",
                    "Dev workspace detected — overwrite protection is active.",
                )}
            cancel_ev = threading.Event()
            self._update_cancel_ev = cancel_ev
            self.update_state["status"] = "downloading"
            self.update_state["error"] = ""
            self.update_state["result"] = None
            self.update_state["progress"] = {
                "stage": "downloading",
                "done_bytes": 0,
                "total_bytes": int(plan.total_download_bytes),
                "speed_bps": 0.0,
                "file_label": "",
                "source_name": str(plan.source_used.name),
            }

        def _worker() -> None:
            def _on_prog(pinfo: dict[str, Any]) -> None:
                with self.update_lock:
                    st = str(pinfo.get("stage") or "downloading")
                    if st in ("verifying", "applying", "extracting", "backup"):
                        self.update_state["status"] = "applying"
                    elif st == "downloading":
                        self.update_state["status"] = "downloading"
                    self.update_state["progress"] = dict(pinfo)

            try:
                res = upd_mod.download_and_apply_update(
                    ROOT,
                    plan,
                    sources,
                    on_progress=_on_prog,
                    cancel_event=cancel_ev,
                )
                with self.update_lock:
                    self.update_state["status"] = "applied"
                    self.update_state["result"] = res
                    self.update_state["error"] = ""
            except upd_mod.UpdateCancelledError:
                with self.update_lock:
                    self.update_state["status"] = "cancelled"
                    self.update_state["error"] = ""
            except Exception as exc:
                with self.update_lock:
                    self.update_state["status"] = "error"
                    self.update_state["error"] = str(exc)

        threading.Thread(target=_worker, daemon=True, name="yyh-update-apply").start()
        return {"ok": True, "update": self.get_update_status_payload()}

    def cancel_update_download(self) -> dict[str, Any]:
        with self.update_lock:
            if self._update_cancel_ev is not None:
                self._update_cancel_ev.set()
        return {"ok": True, "update": self.get_update_status_payload()}

    def save_update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        upd_mod = pva._get_updater_mod()
        if upd_mod is None:
            return {"ok": False, "error": "Updater module unavailable"}
        cur = upd_mod.normalize_update_settings(self.settings.get("update"))
        if "auto_check" in patch:
            cur["auto_check"] = bool(patch["auto_check"])
        if "custom_mirror_url" in patch:
            raw_url = str(patch.get("custom_mirror_url") or "").strip()
            if raw_url:
                try:
                    cur["custom_mirror_url"] = upd_mod.validate_update_url(raw_url)
                except ValueError as ve:
                    return {"ok": False, "error": str(ve)}
            else:
                cur["custom_mirror_url"] = ""
        with self.lock:
            self.settings["update"] = cur
            pva.save_user_settings(self.settings)
        return {"ok": True, "update": self.get_update_status_payload()}

    def schedule_relaunch_after_update(self) -> dict[str, Any]:
        upd_mod = pva._get_updater_mod()
        if upd_mod is None:
            return {"ok": False, "error": "Updater module unavailable"}
        lang = str(self.settings.get("lang") or "zh")
        upd_mod.spawn_restarted_electron_launcher(ROOT, old_pid=self.parent_pid, lang=lang)
        return {"ok": True}

    def shutdown_all(self) -> None:
        # Best-effort fast leave/cancel so closing Electron never leaves ghost ranked queues or rooms
        if self.online_client.session_token:
            def _cleanup_online() -> None:
                try:
                    self.online_client.cancel_ranked(timeout=1.2)
                except Exception:
                    pass
                try:
                    self.online_client.leave_room(timeout=1.2)
                except Exception:
                    pass
            th = threading.Thread(target=_cleanup_online, daemon=True)
            th.start()
            th.join(timeout=1.5)
        self.stop_battle()
        self.stop_replay_viewer()
        self.stop_netplay()
        if self.local_online_proc is not None and self.local_online_proc.poll() is None:
            try:
                self.local_online_proc.terminate()
            except Exception:
                pass
        for k in list(self.studios.keys()):
            self.stop_studio(k)


def make_handler(ctrl: UnifiedLauncherController, srv_holder: dict[str, Any]):
    class LauncherAPIHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            # Keep stdout crisp for Electron readiness handshake
            pass

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-YYH-Token")

        def _send_json(self, obj: Any, status: int = 200) -> None:
            body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_bytes(self, data: bytes, mime: str, cache_sec: int = 60) -> None:
            self.send_response(200)
            self._send_cors_headers()
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", f"public, max-age={cache_sec}")
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            raw = self.rfile.read(min(n, 2_000_000))
            return json.loads(raw.decode("utf-8"))

        def _check_token(self) -> bool:
            if not ctrl.auth_token:
                return True
            tok = self.headers.get("X-YYH-Token", "")
            return tok == ctrl.auth_token

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            try:
                # Public local assets (app icon / portraits / stages / brand / compare)
                if path == "/assets/app_icon.png":
                    for cand in (
                        ROOT / "electron_client" / "assets" / "app_icon.png",
                        ROOT / "hd_client" / "assets" / "yyh_icon.png",
                    ):
                        if cand.is_file():
                            self._send_bytes(cand.read_bytes(), "image/png", cache_sec=30)
                            return
                    self.send_error(404)
                    return

                if path.startswith("/assets/portrait/"):
                    fid = path[len("/assets/portrait/"):]
                    res = ctrl.resolve_portrait_asset(fid)
                    if res:
                        self._send_bytes(res[0], res[1], cache_sec=30)
                        return
                    self.send_error(404)
                    return

                if path.startswith("/assets/stage/"):
                    parts = path[len("/assets/stage/"):].split("/")
                    if len(parts) == 2:
                        force_mode = (qs.get("mode") or ["auto"])[0]
                        res = ctrl.resolve_stage_asset(parts[0], parts[1], force_mode=force_mode)
                        if res:
                            self._send_bytes(res[0], res[1], cache_sec=30)
                            return
                    self.send_error(404)
                    return

                if path.startswith("/assets/hdpack/") and path.endswith("/thumb"):
                    pid = path[len("/assets/hdpack/"):-len("/thumb")]
                    res = ctrl.resolve_hdpack_thumb(pid)
                    if res:
                        self._send_bytes(res[0], res[1], cache_sec=30)
                        return
                    self.send_error(404)
                    return

                # API endpoints
                if path == "/api/v1/health":
                    self._send_json({"ok": True, "version": pva.LAUNCHER_VERSION})
                    return

                if not self._check_token():
                    self._send_json({"ok": False, "error": "Unauthorized"}, 401)
                    return

                if path == "/api/v1/bootstrap":
                    self._send_json({"ok": True, **ctrl.get_bootstrap_payload()})
                    return

                if path == "/api/v1/studios/status":
                    self._send_json({"ok": True, "studios": ctrl.get_studios_status()})
                    return

                if path == "/api/v1/status":
                    lang = (qs.get("lang") or [ctrl.settings.get("lang", "zh")])[0]
                    self._send_json({
                        "ok": True,
                        "ai_ready": ctrl.ai_ready,
                        "ai_error": ctrl.ai_error,
                        "battle": ctrl.battle_state,
                        "gamepads": ctrl.poll_gamepads(lang),
                        "studios": ctrl.get_studios_status(),
                        "download": ctrl.dl_state,
                        "replay_running": bool(ctrl.replay_proc is not None and ctrl.replay_proc.poll() is None),
                        "netplay_running": bool(ctrl.netplay_state.get("running")),
                        "asset_rev": ctrl.asset_rev,
                        "vanilla_stages_ready": bool(ctrl.rom_info and vra.are_vanilla_stages_ready(ctrl.rom_info["crc32"])),
                        "update_badge": ctrl.get_update_badge_summary(),
                    })
                    return

                if path == "/api/v1/update/status":
                    self._send_json({"ok": True, "update": ctrl.get_update_status_payload()})
                    return

                if path == "/api/v1/mods":
                    self._send_json({
                        "ok": True,
                        "asset_rev": ctrl.asset_rev,
                        "mods": ctrl.get_mods_payload(),
                        "fighters": ctrl.get_fighters_payload(),
                        "stages": ctrl.get_stages_payload(),
                    })
                    return

                if path == "/api/v1/replays":
                    lim = int((qs.get("limit") or ["80"])[0])
                    rlang = (qs.get("lang") or [ctrl.settings.get("lang", "zh")])[0]
                    self._send_json({"ok": True, "replays": ctrl.list_replays_payload(limit=min(300, max(10, lim)), lang=rlang)})
                    return

                if path == "/api/v1/gamepad/poll":
                    lang = (qs.get("lang") or [ctrl.settings.get("lang", "zh")])[0]
                    self._send_json({"ok": True, "gamepads": ctrl.poll_gamepads(lang)})
                    return

                if path == "/api/v1/online/state":
                    self._send_json(ctrl.get_online_state())
                    return

                self._send_json({"ok": False, "error": f"Not found: {path}"}, 404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc), "trace": traceback.format_exc()}, 500)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not self._check_token():
                self._send_json({"ok": False, "error": "Unauthorized"}, 401)
                return

            try:
                body = self._read_json_body()

                if path == "/api/v1/settings":
                    saved, visual_changed = ctrl.save_settings_patch(body)
                    payload: dict[str, Any] = {
                        "ok": True,
                        "settings": saved,
                        "asset_rev": ctrl.asset_rev,
                        "visual_changed": visual_changed,
                        "kb_collisions": find_kb_collisions(saved["custom_kb"], saved["custom_kb2"]),
                    }
                    if visual_changed:
                        payload["mods"] = ctrl.get_mods_payload()
                        payload["fighters"] = ctrl.get_fighters_payload()
                        payload["stages"] = ctrl.get_stages_payload()
                    self._send_json(payload)
                    return

                if path == "/api/v1/rom/import":
                    src = Path(str(body.get("path") or ""))
                    if not src.is_file():
                        self._send_json({"ok": False, "error": ctrl._tr("选择的 ROM 文件不存在", "Selected ROM file does not exist.")}, 400)
                        return
                    info = pva.import_rom_file(src, persist_copy=True, lang=ctrl.settings.get("lang", "zh"))
                    with ctrl.lock:
                        ctrl.rom_info = info
                        ctrl.settings["rom_path"] = info["path"]
                        ctrl.asset_rev += 1
                        pva.save_user_settings(ctrl.settings)
                    vra.ensure_vanilla_stages_async(
                        Path(info["abs_path"]),
                        info["crc32"],
                        on_done=ctrl._bump_asset_rev,
                    )
                    self._send_json({
                        "ok": True,
                        "rom": info,
                        "asset_rev": ctrl.asset_rev,
                        "fighters": ctrl.get_fighters_payload(),
                        "stages": ctrl.get_stages_payload(),
                    })
                    return

                if path == "/api/v1/battle/start":
                    cm_ov = body.get("compat_manual") if (isinstance(body, dict) and "compat_manual" in body) else None
                    c_pads = body.get("client_pads") if (isinstance(body, dict) and isinstance(body.get("client_pads"), dict)) else None
                    res = ctrl.start_battle(
                        compat_manual_override=(bool(cm_ov) if cm_ov is not None else None),
                        client_pads=c_pads,
                    )
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/battle/stop":
                    self._send_json(ctrl.stop_battle())
                    return

                if path == "/api/v1/mods/import":
                    src = Path(str(body.get("path") or ""))
                    if not src.is_file():
                        self._send_json({"ok": False, "error": ctrl._tr("选择的 Mod 文件不存在", "Selected Mod file does not exist.")}, 400)
                        return
                    kind, info = pva.import_any_mod_archive(src, lang=ctrl.settings.get("lang", "zh"))
                    with ctrl.lock:
                        if kind == "hd_pack":
                            pid = info["id"]
                            if pid not in ctrl.settings["enabled_hd_packs"]:
                                ctrl.settings["enabled_hd_packs"].insert(0, pid)
                            if pid not in ctrl.settings["hd_pack_order"]:
                                ctrl.settings["hd_pack_order"].insert(0, pid)
                        elif kind == "char_mod":
                            cid = info["id"]
                            if cid in ctrl.settings["disabled_char_mods"]:
                                ctrl.settings["disabled_char_mods"].remove(cid)
                        elif kind == "stage_mod":
                            sid = info["id"]
                            if sid in ctrl.settings["disabled_stage_mods"]:
                                ctrl.settings["disabled_stage_mods"].remove(sid)
                        ctrl.asset_rev += 1
                        pva.save_user_settings(ctrl.settings)
                    self._send_json({
                        "ok": True,
                        "kind": kind,
                        "info": info,
                        "mods": ctrl.get_mods_payload(),
                        "fighters": ctrl.get_fighters_payload(),
                        "stages": ctrl.get_stages_payload(),
                    })
                    return

                if path == "/api/v1/mods/remove":
                    kind = str(body.get("kind") or "")
                    mid = str(body.get("id") or "")
                    if kind == "hd_pack":
                        pva.remove_hd_pack(mid)
                        with ctrl.lock:
                            ctrl.settings["enabled_hd_packs"] = [x for x in ctrl.settings["enabled_hd_packs"] if x != mid]
                            ctrl.settings["hd_pack_order"] = [x for x in ctrl.settings["hd_pack_order"] if x != mid]
                            ctrl.asset_rev += 1
                            pva.save_user_settings(ctrl.settings)
                    elif kind == "char_mod":
                        pva.remove_char_mod_launcher(mid)
                        ctrl._bump_asset_rev()
                    elif kind == "stage_mod":
                        pva.remove_stage_mod_launcher(mid)
                        ctrl._bump_asset_rev()
                    else:
                        self._send_json({"ok": False, "error": ctrl._tr("未知 Mod 类型", "Unknown mod type")}, 400)
                        return
                    self._send_json({
                        "ok": True,
                        "mods": ctrl.get_mods_payload(),
                        "fighters": ctrl.get_fighters_payload(),
                        "stages": ctrl.get_stages_payload(),
                    })
                    return

                if path == "/api/v1/mods/subs/fetch":
                    ms = pva._get_mod_subs_mod()
                    force_refresh = bool(body.get("force", False))
                    with ctrl.lock:
                        subs = [dict(x) for x in (ctrl.settings.get("mod_subscriptions") or [])]
                        proxy_url = str(ctrl.settings.get("mod_download_proxy") or "").strip()

                    def _fetch_one(s: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None, str]:
                        u = str(s.get("url") or "").strip()
                        if not u:
                            return s, None, ""
                        try:
                            feed = ms.fetch_subscription_feed(
                                u,
                                proxy_url=proxy_url,
                                force_refresh=force_refresh,
                            )
                            return s, feed, ""
                        except Exception as exc:
                            return s, None, str(exc)

                    valid_subs = [s for s in subs if str(s.get("url") or "").strip()]
                    results = []
                    name_updated = False
                    if valid_subs:
                        workers = max(1, min(4, len(valid_subs)))
                        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                            fetched = list(pool.map(_fetch_one, valid_subs))
                        for s, feed, err in fetched:
                            u = str(s.get("url") or "").strip()
                            if feed is not None:
                                ctrl.subs_cache[u] = feed
                                resolved_name = str(feed.get("source_name") or "").strip()
                                cur_name = str(s.get("name") or "").strip()
                                if resolved_name and (not cur_name or cur_name == u or cur_name.startswith("http")):
                                    s["name"] = resolved_name
                                    name_updated = True
                                results.append({
                                    "url": u,
                                    "name": s.get("name") or resolved_name or u,
                                    "source_type": str(feed.get("source_type") or ""),
                                    "host": str(feed.get("host") or ""),
                                    "ok": True,
                                    "items": feed.get("items", []),
                                })
                            else:
                                results.append({
                                    "url": u,
                                    "name": s.get("name") or u,
                                    "ok": False,
                                    "error": err or ctrl._tr("网络错误", "Network error"),
                                    "items": [],
                                })
                    if name_updated:
                        with ctrl.lock:
                            ctrl.settings["mod_subscriptions"] = valid_subs
                            pva.save_user_settings(ctrl.settings)
                    self._send_json({
                        "ok": True,
                        "feeds": results,
                        "subscriptions": list(ctrl.settings.get("mod_subscriptions") or []),
                        "mod_download_proxy": proxy_url,
                    })
                    return

                if path == "/api/v1/mods/subs/proxy":
                    ms = pva._get_mod_subs_mod()
                    try:
                        clean_proxy = ms.normalize_proxy_url(body.get("proxy_url"))
                    except ValueError as ve:
                        self._send_json({"ok": False, "error": str(ve)}, 400)
                        return
                    with ctrl.lock:
                        ctrl.settings["mod_download_proxy"] = clean_proxy
                        pva.save_user_settings(ctrl.settings)
                    ms.clear_feed_cache()
                    self._send_json({"ok": True, "mod_download_proxy": clean_proxy})
                    return

                if path == "/api/v1/mods/subs/add":
                    ms = pva._get_mod_subs_mod()
                    url = str(body.get("url") or "").strip()
                    clean_url = ms.validate_subscription_url(url)
                    name = str(body.get("name") or "").strip() or clean_url
                    with ctrl.lock:
                        subs = list(ctrl.settings.get("mod_subscriptions") or [])
                        if not any(x.get("url") == clean_url for x in subs):
                            subs.append({"url": clean_url, "name": name})
                            ctrl.settings["mod_subscriptions"] = subs
                            pva.save_user_settings(ctrl.settings)
                    self._send_json({"ok": True, "subscriptions": ctrl.settings["mod_subscriptions"]})
                    return

                if path == "/api/v1/mods/subs/remove":
                    url = str(body.get("url") or "").strip()
                    with ctrl.lock:
                        ctrl.settings["mod_subscriptions"] = [
                            x for x in (ctrl.settings.get("mod_subscriptions") or []) if x.get("url") != url
                        ]
                        pva.save_user_settings(ctrl.settings)
                    self._send_json({"ok": True, "subscriptions": ctrl.settings["mod_subscriptions"]})
                    return

                if path == "/api/v1/mods/subs/download":
                    raw_m = body.get("mirror_urls")
                    mirrors = raw_m if isinstance(raw_m, list) else None
                    res = ctrl.start_sub_download(
                        body.get("item") or {},
                        str(body.get("file_url") or ""),
                        mirror_urls=mirrors,
                    )
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/mods/subs/cancel":
                    with ctrl.lock:
                        ctrl.dl_state["cancel"] = True
                    self._send_json({"ok": True})
                    return

                if path == "/api/v1/replays/watch":
                    res = ctrl.watch_replay(str(body.get("path") or ""))
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/replays/star":
                    rp = Path(str(body.get("path") or "")).resolve()
                    rp.relative_to(pva.REPLAYS_DIR.resolve())
                    new_p = pva.toggle_star_replay(rp)
                    self._send_json({"ok": True, "new_path": str(new_p), "replays": ctrl.list_replays_payload()})
                    return

                if path == "/api/v1/replays/delete":
                    rp = Path(str(body.get("path") or "")).resolve()
                    rp.relative_to(pva.REPLAYS_DIR.resolve())
                    if rp.is_file():
                        rp.unlink()
                    self._send_json({"ok": True, "replays": ctrl.list_replays_payload()})
                    return

                if path == "/api/v1/studios/ensure":
                    res = ctrl.ensure_studio(str(body.get("studio") or ""))
                    self._send_json(res, 200 if res.get("ok") else 500)
                    return

                if path == "/api/v1/studios/stop":
                    res = ctrl.stop_studio(str(body.get("studio") or ""))
                    self._send_json(res)
                    return

                if path == "/api/v1/online/server/start_local":
                    res = ctrl.start_local_online_server()
                    self._send_json(res, 200 if res.get("ok") else 500)
                    return

                if path == "/api/v1/online/connect":
                    res = ctrl.online_connect(str(body.get("server_url") or ""), str(body.get("nickname") or ""))
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/create":
                    rom_crc = str(ctrl.rom_info.get("crc32") or "").upper() if ctrl.rom_info else ""
                    payload = dict(body)
                    if "fighter_id" in payload:
                        payload["fighter_id"] = ctrl._normalize_fighter_idx(payload["fighter_id"])
                    payload["rom_crc32"] = rom_crc
                    payload["mod_manifest"] = []
                    payload["synced_shas"] = sorted(ctrl._get_local_mod_index()["by_sha"].keys())
                    with ctrl._room_upload_lock:
                        ctrl._room_upload_jobs.clear()
                    with ctrl._room_sync_report_lock:
                        ctrl._room_last_synced_report = ("", ())
                    res = ctrl.online_client.create_room(**payload)
                    if res.get("ok"):
                        ctrl._session_waiting_for_match = True
                        ctrl._online_cache["last_rooms_ts"] = 0.0
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/join":
                    rom_crc = str(ctrl.rom_info.get("crc32") or "").upper() if ctrl.rom_info else ""
                    payload = dict(body)
                    if "fighter_id" in payload:
                        payload["fighter_id"] = ctrl._normalize_fighter_idx(payload["fighter_id"])
                    payload["rom_crc32"] = rom_crc
                    payload["synced_shas"] = sorted(ctrl._get_local_mod_index()["by_sha"].keys())
                    with ctrl._room_sync_report_lock:
                        ctrl._room_last_synced_report = ("", ())
                    res = ctrl.online_client.join_room(**payload)
                    if res.get("ok"):
                        ctrl._session_waiting_for_match = True
                        ctrl._online_cache["last_rooms_ts"] = 0.0
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/update":
                    payload = dict(body)
                    if "fighter_id" in payload:
                        payload["fighter_id"] = ctrl._normalize_fighter_idx(payload["fighter_id"])
                    # Auto-enrich Host's local mod choices with full metadata + micro-thumbnail (zero full-catalog dump!)
                    if isinstance(payload.get("pool_mod_keys"), list):
                        pool_list = []
                        for mk in payload.pop("pool_mod_keys"):
                            if isinstance(mk, dict) and mk.get("id"):
                                meta = ctrl._build_room_mod_meta(str(mk.get("type") or "char"), str(mk["id"]), pin=True)
                                if meta:
                                    pool_list.append(meta)
                        payload["set_mod_pool"] = pool_list
                    fspec = str(payload.get("fighter_spec") or "")
                    if fspec.startswith("mod:") and "fighter_mod_meta" not in payload:
                        meta = ctrl._build_room_mod_meta("char", fspec[4:], pin=False)
                        if meta:
                            payload["fighter_mod_meta"] = meta
                    stspec = str(payload.get("stage_spec") or "")
                    if stspec.startswith("stage_mod:") and "stage_mod_meta" not in payload:
                        meta = ctrl._build_room_mod_meta("stage", stspec[10:], pin=False)
                        if meta:
                            payload["stage_mod_meta"] = meta
                    if isinstance(payload.get("seat_op"), dict):
                        sop = dict(payload["seat_op"])
                        sf = str(sop.get("fighter_spec") or "")
                        if sf.startswith("mod:") and "fighter_mod_meta" not in sop:
                            meta = ctrl._build_room_mod_meta("char", sf[4:], pin=False)
                            if meta:
                                sop["fighter_mod_meta"] = meta
                        payload["seat_op"] = sop
                    res = ctrl.online_client.update_room(**payload)
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/mods/sync":
                    rid = str(body.get("room_id") or "")
                    mods = body.get("mods") if isinstance(body.get("mods"), list) else []
                    res = ctrl.start_room_mod_sync(rid, mods)
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/mods/cancel":
                    with ctrl.lock:
                        ctrl.room_mod_sync["cancel"] = True
                    self._send_json({"ok": True})
                    return

                if path == "/api/v1/online/rooms/mods/save_local":
                    res = ctrl.save_room_mod_to_library(str(body.get("sha256") or ""))
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/leave":
                    ctrl._session_waiting_for_match = False
                    with ctrl._room_upload_lock:
                        ctrl._room_upload_jobs.clear()
                    with ctrl._room_sync_report_lock:
                        ctrl._room_last_synced_report = ("", ())
                    res = ctrl.online_client.leave_room()
                    ctrl._online_cache["last_rooms_ts"] = 0.0
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/rooms/start":
                    res = ctrl.online_client.start_room()
                    if res.get("ok") and res.get("match"):
                        lres = ctrl.launch_netplay_match(res["match"])
                        res["launch"] = lres
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/ranked/queue":
                    rom_crc = str(ctrl.rom_info.get("crc32") or "").upper() if ctrl.rom_info else ""
                    rom_sha = ctrl._get_rom_sha256() if rom_crc else ""
                    payload = dict(body)
                    payload["fighter_id"] = ctrl._normalize_fighter_idx(payload.get("fighter_id", 4))
                    payload["rom_crc32"] = rom_crc
                    payload["rom_sha256"] = rom_sha
                    payload["mod_manifest"] = []
                    res = ctrl.online_client.queue_ranked(**payload)
                    if res.get("ok") and res.get("matched") and res.get("match"):
                        res["launch"] = ctrl.launch_netplay_match(res["match"])
                    elif res.get("ok"):
                        ctrl._session_waiting_for_match = True
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/ranked/ai_start":
                    rom_crc = str(ctrl.rom_info.get("crc32") or "").upper() if ctrl.rom_info else ""
                    rom_sha = ctrl._get_rom_sha256() if rom_crc else ""
                    payload = {
                        "fighter_id": ctrl._normalize_fighter_idx(body.get("fighter_id", 4)),
                        "rom_crc32": rom_crc,
                        "rom_sha256": rom_sha,
                        "rounds_to_win": max(1, min(3, int(body.get("rounds_to_win", 2)))),
                        "mod_manifest": [],
                        "supported_ai_models": ctrl.detect_supported_ranked_ai_models(),
                    }
                    res = ctrl.online_client.start_ranked_ai(**payload)
                    if res.get("ok") and res.get("matched") and res.get("match"):
                        res["launch"] = ctrl.launch_netplay_match(res["match"])
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/ranked/cancel":
                    ctrl._session_waiting_for_match = False
                    res = ctrl.online_client.cancel_ranked()
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/match/launch":
                    m = body.get("match")
                    if not isinstance(m, dict):
                        self._send_json({"ok": False, "error": "Missing match payload"}, 400)
                        return
                    res = ctrl.launch_netplay_match(m)
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/online/match/stop":
                    ctrl.stop_netplay()
                    self._send_json({"ok": True})
                    return

                if path == "/api/v1/online/lan/launch":
                    res = ctrl.launch_lan_direct(body)
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/deps/install_vc":
                    ok_inst, msg = pva.install_vc_redist_x64(lang=ctrl.settings.get("lang", "zh"))
                    ctrl.missing_deps = list(pva.check_windows_runtime_deps())
                    self._send_json({"ok": ok_inst, "message": msg, "missing_deps": ctrl.missing_deps})
                    return

                if path == "/api/v1/update/check":
                    res = ctrl.check_for_updates(silent=False)
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/update/start":
                    res = ctrl.start_update_download()
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/update/cancel":
                    res = ctrl.cancel_update_download()
                    self._send_json(res)
                    return

                if path == "/api/v1/update/settings":
                    res = ctrl.save_update_settings(body if isinstance(body, dict) else {})
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/update/relaunch":
                    res = ctrl.schedule_relaunch_after_update()
                    self._send_json(res, 200 if res.get("ok") else 400)
                    return

                if path == "/api/v1/shutdown":
                    self._send_json({"ok": True})
                    def _bye() -> None:
                        time.sleep(0.08)
                        ctrl.shutdown_all()
                        srv = srv_holder.get("server")
                        if srv is not None:
                            srv.shutdown()
                    threading.Thread(target=_bye, daemon=True).start()
                    return

                self._send_json({"ok": False, "error": f"Not found: {path}"}, 404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc), "trace": traceback.format_exc()}, 500)

    return LauncherAPIHandler


def main() -> None:
    ap = argparse.ArgumentParser(description="YYH Unified Electron Client Local Python API")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0, help="0 = auto-assign ephemeral port")
    ap.add_argument("--token", default="", help="Shared auth token (auto-generated if empty)")
    ap.add_argument("--no-auth", action="store_true", help="Disable token auth for local browser dev")
    ap.add_argument("--parent-pid", type=int, default=0, help="Auto-exit if parent Electron PID dies")
    args = ap.parse_args()

    token = "" if args.no_auth else (args.token or secrets.token_hex(24))
    ctrl = UnifiedLauncherController(auth_token=token, parent_pid=args.parent_pid)
    srv_holder: dict[str, Any] = {}
    handler_cls = make_handler(ctrl, srv_holder)
    server = ThreadingHTTPServer((args.host, args.port), handler_cls)
    srv_holder["server"] = server
    bound_port = int(server.server_address[1])

    if args.parent_pid > 0:
        def _watch_parent() -> None:
            while True:
                time.sleep(1.5)
                if not _pid_alive(args.parent_pid):
                    ctrl.shutdown_all()
                    os._exit(0)
        threading.Thread(target=_watch_parent, daemon=True).start()

    # Structured single-line handshake for Electron main process (prefixed so log lines never collide)
    print(
        "YYH_API_READY:"
        + json.dumps(
            {
                "ready": True,
                "host": args.host,
                "port": bound_port,
                "token": token,
                "version": pva.LAUNCHER_VERSION,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )

    try:
        server.serve_forever(poll_interval=0.4)
    except KeyboardInterrupt:
        pass
    finally:
        ctrl.shutdown_all()
        server.server_close()


if __name__ == "__main__":
    main()
