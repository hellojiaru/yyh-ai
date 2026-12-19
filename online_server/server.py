"""YYH-NET Online Lobby, Custom Rooms, Ranked Matchmaking & UDP Relay Server.

100% Zero-ROM, Zero-Mod-Hosting, Non-Commercial Open-Source Architecture:
  - HTTP/WebSocket API (aiohttp, default 127.0.0.1:19990)
  - Async UDP Relay (YYH-NET v1, default 127.0.0.1:19991)
  - SQLite persistent player profiles, Elo leaderboard, match records & compact input logs
  - Zero-PII Ed25519 challenge-response identity (reusing scripts/updater_crypto.py)
  - Compliance-safe preset quick-chat phrases (no free-text public UGC chat)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import gzip
import hashlib
import io
import json
import os
import random
import re
import secrets
import sqlite3
import sys
import time
import urllib.parse
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import updater_crypto as uc  # noqa: E402
from online_server.anti_cheat import (  # noqa: E402
    OFFICIAL_JP_ROM_CRC32,
    OFFICIAL_JP_ROM_SHA256,
    QUICK_PHRASES,
    audit_input_log,
    compute_elo_update,
    compute_pve_elo_update,
    rating_to_tier,
)
from online_server.name_policy import (  # noqa: E402
    derive_player_nickname,
    get_room_name_filter,
    validate_room_name,
)
from online_server.udp_relay import YYHUdpRelayProtocol  # noqa: E402

LOGIN_SIGN_DOMAIN = b"YYH-ONLINE-LOGIN-V1\n"
COMPETITIVE_STAGES = (0, 2, 4, 6, 8, 10, 12, 14)
ROOM_MODES = ("1v1", "2v2", "1v3", "ffa")
VERIFIED_MOD_ROM_CRC32S = {OFFICIAL_JP_ROM_CRC32, "FE3FB8EE", "D39C74D1"}
PREFERRED_BORROW_SLOTS = (3, 10, 4, 1, 5, 0, 2, 6, 7, 8, 9)
VANILLA_SLOT_NAMES_ZH = (
    "幻海", "藏马", "桑原", "幽助", "飞影", "仙水", "阵", "树", "户愚吕兄", "酎", "户愚吕弟"
)
NEURAL_AI_BRAINS = {"v35_release", "v22_master", "v22_pro", "v22_veteran", "v22_casual", "v50_crowd", "agile"}
ROM_CPU_BRAINS = {"rom_super": 6, "rom_hard": 4, "rom_normal": 2, "rom_easy": 0}
ALL_AI_BRAINS = NEURAL_AI_BRAINS | set(ROM_CPU_BRAINS.keys())
AI_BRAIN_LABELS_ZH = {
    "v35_release": "AI · V3.5 巅峰冠军",
    "v22_master": "AI · V3.0S 宗师",
    "v22_pro": "AI · V3.0A 高手",
    "v22_veteran": "AI · V3.0B 进阶",
    "v22_casual": "AI · V3.0C 休闲",
    "v50_crowd": "AI · V1.5 1v3专精",
    "agile": "AI · V1.6 冲B",
    "rom_super": "原版PC · 最高",
    "rom_hard": "原版PC · 困难",
    "rom_normal": "原版PC · 普通",
    "rom_easy": "原版PC · 简单",
}
MODE_SEAT_TEAMS: dict[str, list[int]] = {
    "1v1": [1, 4],
    "2v2": [1, 1, 2, 2],
    "1v3": [1, 2, 2, 2],
    "ffa": [1, 2, 3, 4],
}

MAX_ROOM_MOD_POOL = 24
MAX_MOD_RELAY_FILE_BYTES = 26 * 1024 * 1024
MAX_MOD_RELAY_ROOM_BYTES = 64 * 1024 * 1024
MOD_RELAY_CHUNK_BYTES = 512 * 1024
MOD_RELAY_TTL_SEC = 600.0
_SAFE_MOD_ID_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_MOD_FORBIDDEN_EXTS = {
    ".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse",
    ".wsf", ".wsh", ".msi", ".msp", ".com", ".scr", ".pif", ".cpl", ".hta",
    ".py", ".pyw", ".pyc", ".sh", ".bash", ".zsh", ".so", ".dylib", ".jar",
    ".lnk", ".reg", ".inf", ".sys", ".drv", ".ocx", ".apk",
    ".md", ".gen", ".smd", ".rom", ".iso", ".cue", ".chd", ".sfc", ".smc", ".nes", ".gba", ".nds",
}
_ALLOWED_CHAR_EXTS = {".json", ".png", ".wav", ".bin", ".txt", ".yyhchar"}
_ALLOWED_STAGE_EXTS = {".json", ".png", ".jpg", ".jpeg", ".webp", ".wav", ".txt", ".yyhstage"}


def _sanitize_mod_id(raw: Any) -> str:
    s = _SAFE_MOD_ID_RE.sub("_", str(raw or "").strip()).strip("._-")
    return s[:64]


def _normalize_fighter_spec(raw: Any, fallback: str = "20") -> str:
    """Normalize fighter selection into Battle-Lobby canonical spec: 'random' | '14'..'34' | 'mod:<id>'."""
    if raw is None:
        return fallback
    s = str(raw).strip()
    if not s:
        return fallback
    low = s.lower()
    if low == "random":
        return "random"
    if low.startswith("mod:"):
        mid = _sanitize_mod_id(s[4:])
        return f"mod:{mid}" if mid else fallback
    try:
        v = int(s)
    except ValueError:
        return fallback
    if 1 <= v <= 11:
        return str(12 + 2 * v)
    if 14 <= v <= 34 and (v % 2 == 0):
        return str(v)
    return fallback


def _fighter_spec_to_legacy_id(spec: str) -> int:
    s = str(spec or "").strip()
    if s.isdigit():
        v = int(s)
        if 14 <= v <= 34 and (v % 2 == 0):
            return (v - 12) // 2
        if 1 <= v <= 11:
            return v
    return 0


def _normalize_stage_spec(raw: Any, fallback: str = "6") -> str:
    if raw is None:
        return fallback
    s = str(raw).strip()
    if not s:
        return fallback
    low = s.lower()
    if low == "random" or s == "-1":
        return "random"
    if low.startswith("stage_mod:"):
        mid = _sanitize_mod_id(s[10:])
        return f"stage_mod:{mid}" if mid else fallback
    if low.startswith("mod:"):
        mid = _sanitize_mod_id(s[4:])
        return f"stage_mod:{mid}" if mid else fallback
    try:
        v = int(s)
    except ValueError:
        return fallback
    if 0 <= v <= 14 and (v & 1) == 0:
        return str(v)
    return fallback


def _stage_spec_to_legacy_int(spec: str, mod_pool: list[dict[str, Any]] | None = None) -> int:
    s = str(spec or "6").strip()
    if s.isdigit():
        v = int(s)
        if 0 <= v <= 14 and (v & 1) == 0:
            return v
    if s.startswith("stage_mod:") and mod_pool:
        mid = s[10:]
        for m in mod_pool:
            if m.get("type") == "stage" and m.get("id") == mid:
                bs = m.get("base_stage_id")
                if isinstance(bs, int) and 0 <= bs <= 14 and (bs & 1) == 0:
                    return bs
    return 6


def _normalize_source_url(raw: Any) -> str:
    u = str(raw or "").strip()
    if not u or len(u) > 512 or any(ch.isspace() for ch in u):
        return ""
    try:
        p = urllib.parse.urlparse(u)
        if p.scheme.lower() == "https" and p.hostname:
            return u
    except Exception:
        pass
    return ""


def _normalize_room_mod_entry(raw: Any, *, force_pinned: bool | None = None) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    sha = str(raw.get("sha256") or "").strip().lower()
    if len(sha) != 64:
        return None
    try:
        bytes.fromhex(sha)
    except ValueError:
        return None
    mtype = "stage" if str(raw.get("type") or "char").strip().lower() in ("stage", "stage_mod") else "char"
    mid = _sanitize_mod_id(raw.get("id") or sha[:12])
    if not mid:
        mid = sha[:12]
    try:
        sz = max(0, min(MAX_MOD_RELAY_FILE_BYTES, int(raw.get("size_bytes") or 0)))
    except (TypeError, ValueError):
        sz = 0
    vslot: int | None = None
    if mtype == "char" and raw.get("vanilla_slot") is not None:
        try:
            vs = int(raw["vanilla_slot"])
            if 0 <= vs <= 10:
                vslot = vs
        except (TypeError, ValueError):
            pass
    base_st: int | None = None
    if mtype == "stage":
        try:
            bs = int(raw.get("base_stage_id") if raw.get("base_stage_id") is not None else 6)
            base_st = bs if (0 <= bs <= 14 and (bs & 1) == 0) else 6
        except (TypeError, ValueError):
            base_st = 6
    thumb = str(raw.get("thumb_b64") or "").strip()
    if len(thumb) > 28000:
        thumb = ""
    if thumb and not (thumb.startswith("data:image/png;base64,") or thumb.startswith("data:image/jpeg;base64,") or thumb.startswith("data:image/webp;base64,")):
        thumb = ""
    pkind = str(raw.get("project_kind") or ("stage" if mtype == "stage" else ("vanilla_mod" if vslot is not None else "original")))[:24]
    return {
        "id": mid,
        "type": mtype,
        "name": str(raw.get("name") or mid)[:64],
        "title": str(raw.get("title") or "")[:96],
        "author": str(raw.get("author") or "")[:48],
        "project_kind": pkind,
        "vanilla_slot": vslot,
        "base_stage_id": base_st,
        "sha256": sha,
        "size_bytes": sz,
        "source_url": _normalize_source_url(raw.get("source_url")),
        "thumb_b64": thumb,
        "pinned": bool(raw.get("pinned", False)) if force_pinned is None else bool(force_pinned),
    }


def _validate_relayed_mod_zip(raw_bytes: bytes, mod_type: str, expected_sha256: str) -> tuple[bool, str]:
    """Strict Zero-ROM / Zero-Executable security audit for ephemeral room-relayed mod archives."""
    if not raw_bytes or len(raw_bytes) > MAX_MOD_RELAY_FILE_BYTES:
        return False, "Mod archive exceeds maximum relay size limit (26 MB)."
    actual_sha = hashlib.sha256(raw_bytes).hexdigest().lower()
    if actual_sha != expected_sha256.lower():
        return False, f"SHA-256 mismatch (expected {expected_sha256[:12]}, got {actual_sha[:12]})."
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            names = zf.namelist()
            if not names or len(names) > 600:
                return False, "Invalid or excessively complex mod archive."
            allowed_exts = _ALLOWED_STAGE_EXTS if mod_type == "stage" else _ALLOWED_CHAR_EXTS
            marker = "stage.json" if mod_type == "stage" else "character.json"
            has_marker = False
            total_uncomp = 0
            for info in zf.infolist():
                if info.is_dir():
                    continue
                nm = info.filename.replace("\\", "/")
                parts = [seg for seg in nm.split("/") if seg and seg != "."]
                if not parts or nm.startswith("/") or any(seg == ".." for seg in parts):
                    return False, f"Path traversal detected in archive member: {nm[:64]}"
                total_uncomp += int(info.file_size or 0)
                if total_uncomp > 128 * 1024 * 1024:
                    return False, "Uncompressed archive size exceeds safety limit."
                base = parts[-1].lower()
                ext = Path(base).suffix.lower()
                if ext in _MOD_FORBIDDEN_EXTS or (ext and ext not in allowed_exts):
                    return False, f"Disallowed file type in mod archive: {base[:64]}"
                if base == marker:
                    has_marker = True
                # Commercial SEGA Mega Drive ROM header guard on any large binary member
                if int(info.file_size or 0) >= 262144 and ext == ".bin":
                    head = zf.read(info)[:512]
                    if b"SEGA MEGA DRIVE" in head or b"SEGA GENESIS" in head:
                        return False, "Commercial ROM content is strictly prohibited."
            if not has_marker:
                return False, f"Missing required {marker} manifest inside archive."
    except zipfile.BadZipFile:
        return False, "Corrupted or non-ZIP mod archive."
    except Exception as exc:
        return False, f"Archive validation failed: {exc}"
    return True, ""


def _normalize_mod_manifest(raw: Any) -> list[dict[str, str]]:
    """Sanitize mod manifest into deterministic sorted list of {id, type, name, sha256} (metadata ONLY)."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw[:24]:
        if not isinstance(item, dict):
            continue
        sha = str(item.get("sha256") or "").strip().lower()
        if len(sha) != 64:
            continue
        out.append({
            "id": str(item.get("id") or "")[:64],
            "type": str(item.get("type") or "char")[:16],
            "name": str(item.get("name") or "")[:64],
            "sha256": sha,
        })
    out.sort(key=lambda x: (x["type"], x["sha256"]))
    return out


def _manifest_digest(manifest: list[dict[str, str]]) -> str:
    if not manifest:
        return "vanilla"
    blob = json.dumps([(m["type"], m["sha256"]) for m in manifest], separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


@dataclass
class EphemeralModTransfer:
    sha256: str
    mod_id: str
    mod_type: str
    total_bytes: int = 0
    total_chunks: int = 0
    chunks: dict[int, bytes] = field(default_factory=dict)
    raw_bytes: bytes | None = None
    state: str = "requested"  # "requested" | "uploading" | "ready" | "error"
    error: str = ""
    requested_by: set[str] = field(default_factory=set)
    updated_at: float = field(default_factory=time.time)

    def current_bytes(self) -> int:
        if self.raw_bytes is not None:
            return len(self.raw_bytes)
        return sum(len(b) for b in self.chunks.values())


@dataclass
class RoomSeat:
    seat: int
    kind: str = "open"  # "open" | "human" | "ai"
    player_id: str | None = None
    nickname: str = ""
    elo: int = 1200
    brain: str = "human"  # "human" | NEURAL_AI_BRAINS | ROM_CPU_BRAINS
    style_id: int = -1
    fighter_spec: str = "20"  # "random" | "14".."34" | "mod:<id>"
    fighter_id: int = 4  # Legacy 1..11 (or 0 for random/mod)
    team: int = 1
    ready: bool = False


@dataclass
class LobbyRoom:
    room_id: str
    invite_code: str
    name: str
    host_id: str
    mode: str  # "1v1", "2v2", "1v3", "ffa"
    player_count: int
    region: str
    rom_crc32: str
    mod_manifest: list[dict[str, str]]
    stage: int
    rounds_to_win: int
    input_delay: int
    transport: str  # "relay" or "p2p"
    stage_spec: str = "6"  # "random" | "0".."14" | "stage_mod:<id>"
    host_mod_pool: list[dict[str, Any]] = field(default_factory=list)
    member_synced_mods: dict[str, set[str]] = field(default_factory=dict)  # pid -> set of sha256
    mod_transfers: dict[str, EphemeralModTransfer] = field(default_factory=dict)  # sha256 -> EphemeralModTransfer
    password_hash: str = ""
    status: str = "waiting"  # "waiting" | "in_match"
    created_at: float = field(default_factory=time.time)
    seats: list[RoomSeat] = field(default_factory=list)
    spectators: dict[str, dict[str, Any]] = field(default_factory=dict)
    quick_log: list[dict[str, Any]] = field(default_factory=list)
    active_match: dict[str, Any] | None = None

    def find_pool_mod(self, mod_type: str, mod_id: str) -> dict[str, Any] | None:
        for m in self.host_mod_pool:
            if m.get("type") == mod_type and m.get("id") == mod_id:
                return m
        return None

    def find_pool_mod_by_sha(self, sha256: str) -> dict[str, Any] | None:
        s = str(sha256 or "").strip().lower()
        for m in self.host_mod_pool:
            if m.get("sha256") == s:
                return m
        return None

    def compute_required_mods(self) -> list[dict[str, Any]]:
        """Minimal scoped mod list: ONLY mods actively selected on P1..P4 seats or current Stage!"""
        seen: set[tuple[str, str]] = set()
        req: list[dict[str, Any]] = []
        for s in self.seats:
            if s.kind == "open":
                continue
            sp = str(s.fighter_spec or "")
            if sp.startswith("mod:"):
                mid = sp[4:]
                m = self.find_pool_mod("char", mid)
                if m and ("char", m["sha256"]) not in seen:
                    seen.add(("char", m["sha256"]))
                    req.append(m)
        if str(self.stage_spec or "").startswith("stage_mod:"):
            sid = self.stage_spec[10:]
            m = self.find_pool_mod("stage", sid)
            if m and ("stage", m["sha256"]) not in seen:
                seen.add(("stage", m["sha256"]))
                req.append(m)
        # Preserve legacy non-pool mod_manifest entries if any (backwards compatibility)
        if not req and self.mod_manifest and not self.host_mod_pool:
            for lm in self.mod_manifest:
                k = (lm["type"], lm["sha256"])
                if k not in seen:
                    seen.add(k)
                    req.append({
                        "id": lm["id"],
                        "type": lm["type"],
                        "name": lm["name"],
                        "title": "",
                        "author": "",
                        "project_kind": "stage" if lm["type"] == "stage" else "original",
                        "vanilla_slot": None,
                        "base_stage_id": 6 if lm["type"] == "stage" else None,
                        "sha256": lm["sha256"],
                        "size_bytes": 0,
                        "source_url": "",
                        "thumb_b64": "",
                        "pinned": True,
                    })
        return req

    def sync_legacy_manifest(self) -> None:
        req = self.compute_required_mods()
        if self.host_mod_pool or req:
            self.mod_manifest = [
                {"id": m["id"], "type": m["type"], "name": m["name"], "sha256": m["sha256"]}
                for m in req
            ]
        self.stage = _stage_spec_to_legacy_int(self.stage_spec, self.host_mod_pool)

    def prune_unpinned_mods(self) -> None:
        """Auto-drop mods that were auto-added by selection once no seat/stage uses them anymore."""
        used_keys: set[tuple[str, str]] = set()
        for s in self.seats:
            if s.kind != "open" and str(s.fighter_spec or "").startswith("mod:"):
                used_keys.add(("char", s.fighter_spec[4:]))
        if str(self.stage_spec or "").startswith("stage_mod:"):
            used_keys.add(("stage", self.stage_spec[10:]))
        kept: list[dict[str, Any]] = []
        kept_shas: set[str] = set()
        for m in self.host_mod_pool:
            if m.get("pinned") or (m["type"], m["id"]) in used_keys:
                kept.append(m)
                kept_shas.add(m["sha256"])
        self.host_mod_pool = kept
        for sha in list(self.mod_transfers.keys()):
            if sha not in kept_shas:
                self.mod_transfers.pop(sha, None)
        self.sync_legacy_manifest()

    def member_missing_shas(self, pid: str | None) -> list[str]:
        if not pid:
            return []
        if pid == self.host_id:
            return []
        req = self.compute_required_mods()
        if not req:
            return []
        have = self.member_synced_mods.get(pid, set())
        return [m["sha256"] for m in req if m["sha256"] not in have]

    def total_relay_bytes(self) -> int:
        return sum(tr.current_bytes() for tr in self.mod_transfers.values())

    def to_summary(self) -> dict[str, Any]:
        human_cnt = sum(1 for s in self.seats if s.kind == "human" and s.player_id)
        ai_cnt = sum(1 for s in self.seats if s.kind == "ai")
        req = self.compute_required_mods()
        req_bytes = sum(int(m.get("size_bytes") or 0) for m in req)
        return {
            "room_id": self.room_id,
            "invite_code": self.invite_code,
            "name": self.name,
            "host_id": self.host_id,
            "mode": self.mode,
            "player_count": self.player_count,
            "occupied_seats": human_cnt + ai_cnt,
            "human_seats": human_cnt,
            "ai_seats": ai_cnt,
            "spectator_count": len(self.spectators),
            "region": self.region,
            "rom_crc32": self.rom_crc32,
            "has_password": bool(self.password_hash),
            "is_modded": bool(req or self.host_mod_pool),
            "mod_digest": _manifest_digest(self.mod_manifest),
            "mod_count": len(req),
            "pool_mod_count": len(self.host_mod_pool),
            "required_mod_bytes": req_bytes,
            "stage": self.stage,
            "stage_spec": self.stage_spec,
            "rounds_to_win": self.rounds_to_win,
            "input_delay": self.input_delay,
            "transport": self.transport,
            "status": self.status,
            "created_at": self.created_at,
        }

    def to_detail(self) -> dict[str, Any]:
        d = self.to_summary()
        req = self.compute_required_mods()
        req_shas = {m["sha256"] for m in req}
        d["mod_manifest"] = list(self.mod_manifest)
        d["required_mods"] = req
        d["host_mod_pool"] = [
            {**m, "required": m["sha256"] in req_shas}
            for m in self.host_mod_pool
        ]
        d["mod_transfers"] = {
            sha: {
                "sha256": tr.sha256,
                "mod_id": tr.mod_id,
                "mod_type": tr.mod_type,
                "state": tr.state,
                "received_chunks": len(tr.chunks) if tr.raw_bytes is None else tr.total_chunks,
                "total_chunks": tr.total_chunks,
                "received_bytes": tr.current_bytes(),
                "total_bytes": tr.total_bytes,
                "error": tr.error,
            }
            for sha, tr in self.mod_transfers.items()
        }
        d["pending_mod_uploads"] = [
            {
                "sha256": tr.sha256,
                "mod_id": tr.mod_id,
                "mod_type": tr.mod_type,
            }
            for tr in self.mod_transfers.values()
            if tr.state == "requested"
        ]
        d["seats"] = [
            {
                "seat": s.seat,
                "kind": s.kind,
                "player_id": s.player_id,
                "nickname": s.nickname,
                "elo": s.elo,
                "tier": rating_to_tier(s.elo) if s.kind == "human" else None,
                "brain": s.brain,
                "style_id": s.style_id,
                "fighter_spec": s.fighter_spec,
                "fighter_id": s.fighter_id,
                "team": s.team,
                "ready": True if s.kind == "ai" else s.ready,
                "missing_shas": self.member_missing_shas(s.player_id) if s.kind == "human" else [],
                "mods_synced": (len(self.member_missing_shas(s.player_id)) == 0) if s.kind == "human" else True,
            }
            for s in self.seats
        ]
        d["spectators"] = [
            {
                **sp,
                "missing_shas": self.member_missing_shas(sp.get("player_id")),
                "mods_synced": len(self.member_missing_shas(sp.get("player_id"))) == 0,
            }
            for sp in self.spectators.values()
        ]
        d["quick_log"] = self.quick_log[-20:]
        d["active_match"] = self.active_match
        return d


QUEUE_HEARTBEAT_TTL_SEC = 18.0


@dataclass
class RankedQueueEntry:
    player_id: str
    nickname: str
    elo: int
    fighter_id: int
    region: str
    rounds_to_win: int
    input_delay: int
    yellow_card: bool
    enqueued_at: float = field(default_factory=time.time)
    last_heartbeat_at: float = field(default_factory=time.time)


def _parse_semver_tuple(raw: str | None) -> tuple[int, int, int]:
    s = str(raw or "").strip().lstrip("vV")
    if not s:
        return (0, 0, 0)
    parts: list[int] = []
    for tok in s.split(".")[:3]:
        num = ""
        for ch in tok:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


DEFAULT_MIN_CLIENT_VERSION = "3.1.0"


def _audit_and_compress_input_log(
    in_hex: str,
    player_count: int,
    *,
    audit_seats: list[int] | None = None,
) -> tuple[dict[str, Any], str]:
    """Pure CPU helper offloaded via asyncio.to_thread so UDP Relay never stalls during settlement."""
    if not in_hex:
        return {"ok": True, "suspicious": False, "risk_score": 0, "flags": [], "per_seat": {}}, ""
    audit_res = audit_input_log(in_hex, player_count, audit_seats=audit_seats)
    input_gz_b64 = base64.b64encode(gzip.compress(bytes.fromhex(in_hex))).decode("ascii")
    return audit_res, input_gz_b64


class OnlineLobbyServer:
    def __init__(
        self,
        db_path: Path,
        http_host: str = "127.0.0.1",
        http_port: int = 19990,
        udp_host: str = "127.0.0.1",
        udp_port: int = 19991,
        public_relay_host: str | None = None,
        min_client_version: str | None = None,
    ) -> None:
        self.db_path = db_path
        self.http_host = http_host
        self.http_port = http_port
        self.udp_host = udp_host
        self.udp_port = udp_port
        self.public_relay_host = public_relay_host or (
            "127.0.0.1" if udp_host in ("0.0.0.0", "127.0.0.1", "::") else udp_host
        )
        eff_min = min_client_version if min_client_version is not None else os.environ.get("YYH_MIN_CLIENT_VERSION", DEFAULT_MIN_CLIENT_VERSION)
        self.min_client_version = str(eff_min or "").strip()
        self._min_client_ver_tuple = _parse_semver_tuple(self.min_client_version)

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.replays_dir = self.db_path.parent / "replays"
        self.replays_dir.mkdir(parents=True, exist_ok=True)
        self.ai_roster_path = Path(__file__).resolve().parent / "data" / "ranked_ai_roster.json"
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_db()
        self.ai_roster_count = self._seed_ai_roster()
        get_room_name_filter()  # Warm up MIT CN/EN DFA room-name filter once at boot

        self.challenges: dict[str, tuple[str, float]] = {}  # nonce -> (pub_hex, expires_at)
        self.sessions: dict[str, dict[str, Any]] = self._load_persisted_sessions()
        self.ws_clients: dict[str, set[web.WebSocketResponse]] = {}  # player_id -> sockets

        self.rooms: dict[str, LobbyRoom] = {}
        self.invite_index: dict[str, str] = {}  # invite_code -> room_id
        self.player_room: dict[str, str] = {}  # player_id -> room_id

        self.ranked_queue: dict[str, RankedQueueEntry] = {}  # player_id -> entry
        self.active_matches: dict[str, dict[str, Any]] = {}  # match_id -> runtime record
        self.player_active_match: dict[str, str] = {}  # player_id -> match_id
        self._last_pve_janitor: float = 0.0
        self._recover_stale_pve_matches()

        self.relay = YYHUdpRelayProtocol()
        self.udp_transport: asyncio.BaseTransport | None = None
        self.runner: web.AppRunner | None = None
        self.site: web.TCPSite | None = None
        self._bg_task: asyncio.Task[Any] | None = None

    # ---- SQLite Schema & Player Helpers -------------------------------------
    def _init_db(self) -> None:
        cur = self.conn.cursor()
        # WAL + NORMAL eliminates multi-ms fsync stalls on the shared asyncio event loop
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS players (
                player_id TEXT PRIMARY KEY,
                public_key_hex TEXT NOT NULL UNIQUE,
                nickname TEXT NOT NULL,
                elo INTEGER NOT NULL DEFAULT 1200,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                draws INTEGER NOT NULL DEFAULT 0,
                streak INTEGER NOT NULL DEFAULT 0,
                disconnects INTEGER NOT NULL DEFAULT 0,
                desyncs INTEGER NOT NULL DEFAULT 0,
                yellow_card INTEGER NOT NULL DEFAULT 0,
                favorite_fighter INTEGER NOT NULL DEFAULT 4,
                created_at REAL NOT NULL,
                last_seen REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS matches (
                match_id TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                ranked INTEGER NOT NULL,
                status TEXT NOT NULL,
                p0_id TEXT,
                p1_id TEXT,
                p2_id TEXT,
                p3_id TEXT,
                slots_json TEXT NOT NULL,
                teams_json TEXT NOT NULL,
                stage INTEGER NOT NULL,
                rounds_to_win INTEGER NOT NULL,
                session_token TEXT NOT NULL,
                winner_team INTEGER NOT NULL DEFAULT 0,
                rounds_json TEXT NOT NULL DEFAULT '{}',
                frame0_hash TEXT NOT NULL DEFAULT '',
                final_wram_hash TEXT NOT NULL DEFAULT '',
                p0_report_json TEXT,
                p1_report_json TEXT,
                audit_json TEXT,
                input_log_gz_b64 TEXT,
                elo_delta_p0 INTEGER NOT NULL DEFAULT 0,
                elo_delta_p1 INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                settled_at REAL
            );
            CREATE INDEX IF NOT EXISTS idx_matches_ranked_time ON matches(ranked, created_at);
            CREATE INDEX IF NOT EXISTS idx_players_elo ON players(elo DESC);
        """)
        # Safe additive schema migrations (preserves all live player profiles & ELO!)
        p_cols = {str(r["name"]) for r in self.conn.execute("PRAGMA table_info(players)").fetchall()}
        for col, ddl in (
            ("is_ai", "INTEGER NOT NULL DEFAULT 0"),
            ("ai_config_json", "TEXT NOT NULL DEFAULT ''"),
            ("anchor_elo", "INTEGER NOT NULL DEFAULT 1200"),
            ("pvp_wins", "INTEGER NOT NULL DEFAULT 0"),
            ("pvp_losses", "INTEGER NOT NULL DEFAULT 0"),
            ("pve_wins", "INTEGER NOT NULL DEFAULT 0"),
            ("pve_losses", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if col not in p_cols:
                self.conn.execute(f"ALTER TABLE players ADD COLUMN {col} {ddl}")

        m_cols = {str(r["name"]) for r in self.conn.execute("PRAGMA table_info(matches)").fetchall()}
        for col, ddl in (
            ("match_type", "TEXT NOT NULL DEFAULT 'pvp'"),
            ("replay_path", "TEXT NOT NULL DEFAULT ''"),
            ("human_seats_json", "TEXT NOT NULL DEFAULT '[0,1]'"),
        ):
            if col not in m_cols:
                self.conn.execute(f"ALTER TABLE matches ADD COLUMN {col} {ddl}")

        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_players_ai_elo ON players(is_ai, elo DESC)")
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                player_id TEXT NOT NULL,
                nickname TEXT NOT NULL,
                created_at REAL NOT NULL
            )
        """)

        # Enforce server-derived abuse-proof random-combo nicknames for HUMAN profiles only (never touch AI names!)
        rows = self.conn.execute("SELECT player_id, nickname FROM players WHERE is_ai = 0").fetchall()
        for r in rows:
            pid = str(r["player_id"])
            expected = derive_player_nickname(pid)
            if str(r["nickname"]) != expected:
                self.conn.execute("UPDATE players SET nickname = ? WHERE player_id = ?", (expected, pid))
        self.conn.commit()

    def _load_persisted_sessions(self) -> dict[str, dict[str, Any]]:
        """Restore active Ed25519 sessions across server restarts (prunes sessions >30 days old)."""
        cutoff = time.time() - 30.0 * 86400.0
        self.conn.execute("DELETE FROM sessions WHERE created_at < ?", (cutoff,))
        self.conn.commit()
        rows = self.conn.execute("SELECT token, player_id, nickname, created_at FROM sessions").fetchall()
        return {
            str(r["token"]): {
                "player_id": str(r["player_id"]),
                "nickname": str(r["nickname"]),
                "created_at": float(r["created_at"]),
            }
            for r in rows
        }

    def _seed_ai_roster(self) -> int:
        """Seed or update calibrated per-role AI fighters in SQLite while preserving their live ELO & W/L."""
        if not self.ai_roster_path.is_file():
            return int(self.conn.execute("SELECT COUNT(*) FROM players WHERE is_ai = 1").fetchone()[0])
        try:
            roster = json.loads(self.ai_roster_path.read_text(encoding="utf-8"))
            fighters = roster.get("fighters") or []
        except Exception as exc:
            print(f"[YYH-ONLINE] Failed reading AI roster {self.ai_roster_path}: {exc}", flush=True)
            return 0
        now = time.time()
        seeded = 0
        for f in fighters:
            ai_id = str(f.get("ai_id") or "").strip()
            nick = str(f.get("nickname") or "").strip()
            if not ai_id or not nick:
                continue
            anchor = max(100, int(round(float(f.get("anchor_elo") or f.get("elo") or 1000))))
            fidx = int(f.get("fighter_id") or 4)
            cfg = {
                "tier_key": str(f.get("tier_key") or ""),
                "tier_badge": str(f.get("tier_badge") or ""),
                "kind": str(f.get("kind") or "v30"),
                "fighter_id": fidx,
                "role_id": int(f.get("role_id") or 20),
                "role_zh": str(f.get("role_zh") or ""),
                "decision_freq": int(f.get("decision_freq") or 8),
                "temperature": float(f.get("temperature") or 0.35),
                "rom_diff": int(f.get("rom_diff") if f.get("rom_diff") is not None else 6),
                "clean_rules": bool(f.get("clean_rules", True)),
                "anchor_elo": anchor,
            }
            cfg_s = json.dumps(cfg, ensure_ascii=False, separators=(",", ":"))
            row = self.conn.execute("SELECT elo, wins, losses FROM players WHERE player_id = ?", (ai_id,)).fetchone()
            if row:
                cur_elo = int(row["elo"])
                # Keep live ELO if already played; clamp smoothly if anchor was recalibrated
                lo, hi = max(100, anchor - 120), anchor + 120
                new_elo = anchor if (int(row["wins"]) + int(row["losses"]) == 0) else max(lo, min(hi, cur_elo))
                self.conn.execute(
                    "UPDATE players SET nickname=?, is_ai=1, anchor_elo=?, elo=?, ai_config_json=?, favorite_fighter=? WHERE player_id=?",
                    (nick, anchor, new_elo, cfg_s, fidx, ai_id),
                )
            else:
                self.conn.execute(
                    "INSERT INTO players (player_id, public_key_hex, nickname, elo, anchor_elo, is_ai, ai_config_json, favorite_fighter, created_at, last_seen) "
                    "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                    (ai_id, f"ai_ladder_v1:{ai_id}", nick, anchor, anchor, cfg_s, fidx, now, now),
                )
            seeded += 1
        self.conn.commit()
        print(f"[YYH-ONLINE] Seeded/verified {seeded} calibrated per-role AI ladder fighters.", flush=True)
        return seeded

    def _recover_stale_pve_matches(self) -> None:
        """Clean up stale 'active' matches left in DB across restarts (Anti-SL for PvE >15m; void stale room/pvp)."""
        now = time.time()
        cutoff_pve = now - 900.0
        rows = self.conn.execute(
            "SELECT match_id, p0_id, p1_id FROM matches WHERE match_type = 'pve' AND status = 'active' AND created_at < ?",
            (cutoff_pve,),
        ).fetchall()
        for r in rows:
            self._apply_pve_timeout_forfeit_db(str(r["match_id"]), str(r["p0_id"] or ""), str(r["p1_id"] or ""))
        # Any non-PvE room/pvp match left 'active' after a server restart has no live UDP session -> void cleanly
        self.conn.execute(
            "UPDATE matches SET status = 'void_expired', settled_at = ? WHERE match_type != 'pve' AND status = 'active'",
            (now,),
        )
        self.conn.commit()

    def _apply_pve_timeout_forfeit_db(self, match_id: str, human_id: str, ai_id: str) -> dict[str, Any]:
        """Settle an abandoned/timed-out Ranked-PvE match as an Anti-SL forfeit loss for the human."""
        now = time.time()
        h_db = self._get_player(human_id)
        a_db = self._get_player(ai_id)
        elo_d0 = 0
        elo_d1 = 0
        if h_db and a_db:
            anchor = int(a_db.get("anchor_elo") or a_db["elo"])
            elo_d0, elo_d1 = compute_pve_elo_update(
                h_db["elo"], a_db["elo"], anchor,
                human_score=0.0, human_games=h_db["games_played"],
            )
            new_h = max(100, h_db["elo"] + elo_d0)
            new_a = max(100, a_db["elo"] + elo_d1)
            yc = 1 if (h_db["disconnects"] + 1 >= 5) else int(h_db["yellow_card"])
            self.conn.execute(
                "UPDATE players SET elo=?, losses=losses+1, pve_losses=pve_losses+1, streak=0, disconnects=disconnects+1, yellow_card=? WHERE player_id=?",
                (new_h, yc, human_id),
            )
            self.conn.execute(
                "UPDATE players SET elo=?, wins=wins+1, pve_wins=pve_wins+1, streak=streak+1, last_seen=? WHERE player_id=?",
                (new_a, now, ai_id),
            )
        self.conn.execute(
            "UPDATE matches SET status='pve_timeout_forfeit', winner_team=4, elo_delta_p0=?, elo_delta_p1=?, settled_at=? WHERE match_id=?",
            (elo_d0, elo_d1, now, match_id),
        )
        self.conn.commit()
        return {
            "match_id": match_id,
            "ranked": True,
            "match_type": "pve",
            "status": "pve_timeout_forfeit",
            "reason": "anti_sl_timeout_forfeit",
            "winner_team": 4,
            "elo_delta": {human_id: elo_d0, ai_id: elo_d1},
        }

    def _save_training_replay(
        self,
        *,
        rec: dict[str, Any],
        status: str,
        reason: str,
        winner_team: int,
        rounds_won: dict[str, Any],
        frame0_hash: str,
        final_wram_hash: str,
        checkpoints: list[Any],
        round_start_frames: list[int],
        confirmed_frames: int,
        audit_res: dict[str, Any],
        input_log_hex: str,
        elo_before: dict[str, int],
        elo_after: dict[str, int],
        elo_delta: dict[str, int],
    ) -> str:
        """Archive compact zero-ROM match replay (.json.gz) on disk for future AI training."""
        if not input_log_hex or len(input_log_hex) < 64:
            return ""
        try:
            ym = datetime.now(timezone.utc).strftime("%Y-%m")
            sub = self.replays_dir / ym
            sub.mkdir(parents=True, exist_ok=True)
            rel = f"{ym}/{rec['match_id']}.json.gz"
            dst = self.replays_dir / rel
            players_meta = []
            human_seats: list[int] = []
            for pl in rec["players"]:
                pid = pl["player_id"]
                is_ai = bool(pl.get("is_ai", False))
                if not is_ai:
                    human_seats.append(int(pl["seat"]))
                p_entry: dict[str, Any] = {
                    "seat": int(pl["seat"]),
                    "player_id": pid,
                    "nickname": pl.get("nickname", ""),
                    "is_ai": is_ai,
                    "fighter_id": int(pl.get("fighter_id", 4)),
                    "team": int(pl.get("team", 1)),
                    "elo_before": int(elo_before.get(pid, 1200)),
                    "elo_after": int(elo_after.get(pid, 1200)),
                    "elo_delta": int(elo_delta.get(pid, 0)),
                }
                if is_ai and pl.get("ai_config"):
                    p_entry["ai_config"] = pl["ai_config"]
                players_meta.append(p_entry)

            payload = {
                "schema": "yyh_online_replay_v1",
                "match_id": rec["match_id"],
                "match_type": rec.get("match_type", "pvp" if rec["ranked"] else "room"),
                "mode": rec["mode"],
                "ranked": bool(rec["ranked"]),
                "status": status,
                "reason": reason,
                "created_at": rec.get("created_at", time.time()),
                "settled_at": time.time(),
                "stage": int(rec["stage"]),
                "rounds_to_win": int(rec["rounds_to_win"]),
                "slots": list(rec["slots"]),
                "teams": list(rec["teams"]),
                "human_seats": human_seats,
                "players": players_meta,
                "winner_team": int(winner_team),
                "rounds_won": rounds_won,
                "confirmed_frames": int(confirmed_frames),
                "round_start_frames": [int(x) for x in (round_start_frames or [0])],
                "frame0_hash": frame0_hash,
                "final_wram_hash": final_wram_hash,
                "checkpoints": checkpoints,
                "audit": audit_res,
                "mod_manifest": rec.get("mod_manifest") or [],
                "input_log_hex": input_log_hex,
            }
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            with gzip.open(dst, "wb", compresslevel=6) as gz:
                gz.write(raw)
            return rel
        except Exception as exc:
            print(f"[YYH-ONLINE] Warning: failed saving replay for {rec.get('match_id')}: {exc}", flush=True)
            return ""

    def _get_player(self, player_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM players WHERE player_id = ?", (player_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["is_ai"] = bool(d.get("is_ai", 0))
        d["anchor_elo"] = int(d.get("anchor_elo") or d["elo"])
        ai_cfg_raw = d.get("ai_config_json") or ""
        try:
            d["ai_config"] = json.loads(ai_cfg_raw) if ai_cfg_raw else None
        except Exception:
            d["ai_config"] = None
        d["tier_badge"] = (d["ai_config"] or {}).get("tier_badge", "") if d["is_ai"] else ""
        d["tier"] = rating_to_tier(d["elo"])
        total = d["wins"] + d["losses"] + d["draws"]
        d["games_played"] = total
        d["win_rate"] = round((d["wins"] / total) * 100.0, 1) if total > 0 else 0.0
        d["disconnect_rate"] = round((d["disconnects"] / max(1, total + d["disconnects"])) * 100.0, 1)
        d["yellow_card"] = bool(d["yellow_card"])
        return d

    def _upsert_player(self, pub_hex: str, _nickname: str = "") -> dict[str, Any]:
        pub_b = bytes.fromhex(pub_hex)
        pid = uc.compute_key_id(pub_b)
        now = time.time()
        # Server-authoritative deterministic Yu Yu Hakusho combo title (100% immune to spam/abuse)
        clean_nick = derive_player_nickname(pid)
        row = self.conn.execute("SELECT player_id FROM players WHERE player_id = ?", (pid,)).fetchone()
        if row:
            self.conn.execute(
                "UPDATE players SET nickname = ?, last_seen = ? WHERE player_id = ?",
                (clean_nick, now, pid),
            )
        else:
            self.conn.execute(
                "INSERT INTO players (player_id, public_key_hex, nickname, elo, created_at, last_seen) "
                "VALUES (?, ?, ?, 1200, ?, ?)",
                (pid, pub_hex.lower(), clean_nick, now, now),
            )
        self.conn.commit()
        return self._get_player(pid)  # type: ignore[return-value]

    def _recent_pair_ranked_count(self, p0_id: str, p1_id: str, window_sec: float = 1800.0) -> int:
        cutoff = time.time() - window_sec
        row = self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM matches WHERE ranked = 1 AND status = 'completed' "
            "AND created_at >= ? AND ((p0_id = ? AND p1_id = ?) OR (p0_id = ? AND p1_id = ?))",
            (cutoff, p0_id, p1_id, p1_id, p0_id),
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def _auth_player(self, request: web.Request) -> dict[str, Any] | None:
        tok = request.headers.get("X-Session-Token") or request.query.get("token") or ""
        sess = self.sessions.get(tok)
        if not sess:
            return None
        p = self._get_player(sess["player_id"])
        if p:
            self.conn.execute("UPDATE players SET last_seen = ? WHERE player_id = ?", (time.time(), p["player_id"]))
            self.conn.commit()
        return p

    # ---- WebSocket Push Helpers ---------------------------------------------
    async def _push_to_player(self, player_id: str, event: str, data: Any) -> None:
        socks = self.ws_clients.get(player_id)
        if not socks:
            return
        msg = json.dumps({"event": event, "data": data}, ensure_ascii=False)
        dead: list[web.WebSocketResponse] = []
        for ws in list(socks):
            try:
                await ws.send_str(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            socks.discard(ws)

    async def _push_to_room(self, room: LobbyRoom, event: str, data: Any) -> None:
        pids: set[str] = {s.player_id for s in room.seats if s.player_id}
        pids.update(room.spectators.keys())
        for pid in pids:
            await self._push_to_player(pid, event, data)

    # ---- Auth Endpoints (Zero-PII Ed25519) ----------------------------------
    async def handle_status(self, request: web.Request) -> web.Response:
        saved_replays = int(
            self.conn.execute("SELECT COUNT(*) FROM matches WHERE replay_path != ''").fetchone()[0]
        )
        human_cnt = int(self.conn.execute("SELECT COUNT(*) FROM players WHERE is_ai = 0").fetchone()[0])
        ai_cnt = int(self.conn.execute("SELECT COUNT(*) FROM players WHERE is_ai = 1").fetchone()[0])
        return web.json_response({
            "ok": True,
            "service": "yyh-net-lobby",
            "protocol_version": 1,
            "min_client_version": self.min_client_version,
            "zero_rom": True,
            "zero_mod_hosting": True,
            "non_commercial": True,
            "official_ranked_rom_crc32": OFFICIAL_JP_ROM_CRC32,
            "relay_host": self.public_relay_host,
            "relay_port": self.udp_port,
            "online_sessions": len(self.sessions),
            "active_rooms": len(self.rooms),
            "ranked_queue_size": len(self.ranked_queue),
            "active_matches": len(self.active_matches),
            "human_players_count": human_cnt,
            "ai_roster_count": ai_cnt,
            "saved_replays_count": saved_replays,
            "relay_stats": self.relay.get_stats(),
            "quick_phrases": QUICK_PHRASES,
        })

    async def handle_auth_challenge(self, request: web.Request) -> web.Response:
        body = await request.json()
        pub_hex = str(body.get("public_key_hex") or "").strip().lower()
        if len(pub_hex) != 64:
            return web.json_response({"ok": False, "error": "Invalid Ed25519 public_key_hex"}, status=400)
        try:
            bytes.fromhex(pub_hex)
        except ValueError:
            return web.json_response({"ok": False, "error": "Malformed public_key_hex"}, status=400)
        nonce = secrets.token_hex(16)
        self.challenges[nonce] = (pub_hex, time.time() + 120.0)
        return web.json_response({"ok": True, "nonce": nonce})

    async def handle_auth_login(self, request: web.Request) -> web.Response:
        body = await request.json()
        pub_hex = str(body.get("public_key_hex") or "").strip().lower()
        nonce = str(body.get("nonce") or "").strip()
        nickname = str(body.get("nickname") or "").strip()
        sig_hex = str(body.get("signature_hex") or "").strip().lower()

        chal = self.challenges.pop(nonce, None)
        if not chal or chal[0] != pub_hex or time.time() > chal[1]:
            return web.json_response({"ok": False, "error": "Challenge expired or invalid"}, status=401)
        if len(sig_hex) != 128:
            return web.json_response({"ok": False, "error": "Invalid signature length"}, status=401)

        msg = LOGIN_SIGN_DOMAIN + f"{nonce}:{nickname}".encode("utf-8")
        try:
            ok = uc.verify(bytes.fromhex(pub_hex), msg, bytes.fromhex(sig_hex))
        except Exception:
            ok = False
        if not ok:
            return web.json_response({"ok": False, "error": "Ed25519 signature verification failed"}, status=401)

        player = self._upsert_player(pub_hex, nickname)
        session_tok = secrets.token_urlsafe(24)
        now = time.time()
        self.sessions[session_tok] = {
            "player_id": player["player_id"],
            "nickname": player["nickname"],
            "created_at": now,
        }
        self.conn.execute(
            "INSERT OR REPLACE INTO sessions (token, player_id, nickname, created_at) VALUES (?, ?, ?, ?)",
            (session_tok, player["player_id"], player["nickname"], now),
        )
        self.conn.commit()
        return web.json_response({
            "ok": True,
            "session_token": session_tok,
            "player": player,
            "relay": {"host": self.public_relay_host, "port": self.udp_port},
        })

    async def handle_profile(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        q_ent = self.ranked_queue.get(pid)
        if q_ent is not None:
            q_ent.last_heartbeat_at = time.time()
        room_id = self.player_room.get(pid)
        match_id = self.player_active_match.get(pid)
        am_payload = self._build_client_match_payload(match_id, pid) if match_id else None
        if am_payload and match_id:
            rec = self.active_matches.get(match_id)
            if rec is not None:
                delivered = rec.setdefault("_delivered_pids", set())
                if pid not in delivered:
                    delivered.add(pid)
                    print(
                        f"[YYH-MATCH] PROFILE_ACTIVE_MATCH match={match_id} seat={am_payload.get('local_seat')} "
                        f"player={p['nickname']} age={am_payload.get('age_sec')}s settled={am_payload.get('settled')}",
                        flush=True,
                    )
        return web.json_response({
            "ok": True,
            "player": p,
            "room": self.rooms[room_id].to_detail() if (room_id and room_id in self.rooms) else None,
            "in_ranked_queue": pid in self.ranked_queue,
            "active_match": am_payload,
        })

    def _req_is_en(self, request: web.Request, body: dict[str, Any] | None = None) -> bool:
        if isinstance(body, dict) and body.get("lang"):
            return str(body["lang"]).lower().startswith("en")
        al = str(request.headers.get("Accept-Language") or "").lower()
        return al.startswith("en")

    def _rtr(self, request: web.Request, zh: str, en: str, body: dict[str, Any] | None = None) -> str:
        return en if self._req_is_en(request, body) else zh

    def _check_min_client_version(self, request: web.Request, body: dict[str, Any] | None = None) -> web.Response | None:
        """Enforce minimum client version (>= v3.1.0 SOCD fix) on PvP netplay endpoints to prevent cross-version input bleed."""
        if not self.min_client_version or self._min_client_ver_tuple <= (0, 0, 0):
            return None
        raw_v = str(
            request.headers.get("X-Client-Version")
            or ((body or {}).get("client_version") if isinstance(body, dict) else "")
            or ""
        ).strip()
        if _parse_semver_tuple(raw_v) < self._min_client_ver_tuple:
            return web.json_response({
                "ok": False,
                "code": "client_version_outdated",
                "min_client_version": self.min_client_version,
                "client_version": raw_v or "legacy(<3.1.0)",
                "error": self._rtr(
                    request,
                    f"您的客户端版本过旧（当前：{raw_v or 'v3.0.x 旧版'}，联机最低要求：v{self.min_client_version}）。"
                    f"旧版存在联机方向键冲突导致双方串键的底层 Bug，请先在启动器左侧「设置 → 检查更新」升级至最新版后再联机！",
                    f"Your client ({raw_v or 'legacy <3.1.0'}) is outdated for online play (minimum: v{self.min_client_version}). "
                    f"Please click the version pill at top-left to update before playing online.",
                    body,
                ),
            }, status=426)
        return None

    # ---- Lobby & Custom Rooms -----------------------------------------------
    def _allocate_room_match_slots(
        self,
        room: LobbyRoom,
        resolved_specs: dict[int, str],
        request: web.Request,
        body: dict[str, Any] | None = None,
    ) -> tuple[dict[int, int], list[dict[str, Any]], list[int]] | tuple[None, str, int]:
        """Authoritative server-side slot allocator mirroring character_studio/mod_patcher.py.

        Returns `(seat_to_rom_idx, char_mods_plan, used_vanilla_slots)` on success,
        or `(None, err_msg, http_status)` on conflict.
        """
        used_vanilla_slots: set[int] = set()
        mod_order: list[str] = []
        for _, spec in sorted(resolved_specs.items()):
            s = str(spec or "").strip()
            if s.startswith("mod:"):
                mid = s[4:]
                if mid and mid not in mod_order:
                    mod_order.append(mid)
            elif s.isdigit():
                cid = int(s)
                if 14 <= cid <= 34 and (cid % 2 == 0):
                    used_vanilla_slots.add((cid - 14) // 2)

        if len(mod_order) > 4:
            return (
                None,
                self._rtr(
                    request,
                    f"单场最多同时挂载 4 个不同角色 Mod（当前 {len(mod_order)} 个）",
                    f"At most 4 distinct Character Mods can be mounted per match (got {len(mod_order)}).",
                    body,
                ),
                400,
            )

        pinned: dict[str, int] = {}
        mod_meta_map: dict[str, dict[str, Any]] = {}
        for mid in mod_order:
            meta = room.find_pool_mod("char", mid)
            if not meta:
                return (
                    None,
                    self._rtr(
                        request,
                        f"房间模组池中找不到角色 Mod「{mid}」，请重新选择角色。",
                        f"Character Mod '{mid}' is not in the room's mod pool.",
                        body,
                    ),
                    400,
                )
            mod_meta_map[mid] = meta
            vs = meta.get("vanilla_slot")
            if isinstance(vs, int) and 0 <= vs <= 10:
                nm = VANILLA_SLOT_NAMES_ZH[vs]
                if vs in used_vanilla_slots:
                    return (
                        None,
                        self._rtr(
                            request,
                            f"槽位冲突：原版技能 Mod「{meta['name']}」绑定在原版「{nm}」槽位上，不能与原版「{nm}」同场（可改选其他角色或双方同选该 Mod）。",
                            f"Slot conflict: Vanilla Skill Mod '{meta['name']}' shares slot {vs} with vanilla {nm}. Pick another fighter or mirror-match the mod.",
                            body,
                        ),
                        400,
                    )
                if vs in pinned.values():
                    return (
                        None,
                        self._rtr(
                            request,
                            f"槽位冲突：同一局不能同时挂载两个修改同一原版角色「{nm}」的不同技能 Mod。",
                            f"Slot conflict: two different Skill Mods target the same vanilla slot ({vs}).",
                            body,
                        ),
                        400,
                    )
                pinned[mid] = vs

        mod_to_slot: dict[str, int] = dict(pinned)
        used_all = set(used_vanilla_slots) | set(pinned.values())
        for mid in mod_order:
            if mid in mod_to_slot:
                continue
            chosen = next((cand for cand in PREFERRED_BORROW_SLOTS if cand not in used_all), None)
            if chosen is None:
                return (
                    None,
                    self._rtr(request, "无空闲角色槽位可挂载更多角色 Mod", "No free fighter slot available to mount Character Mod.", body),
                    400,
                )
            mod_to_slot[mid] = chosen
            used_all.add(chosen)

        seat_rom_idx: dict[int, int] = {}
        for seat_idx, spec in sorted(resolved_specs.items()):
            if spec.startswith("mod:"):
                mid = spec[4:]
                seat_rom_idx[seat_idx] = mod_to_slot[mid] + 1
            else:
                seat_rom_idx[seat_idx] = _fighter_spec_to_legacy_id(spec) or 4

        char_mods_plan: list[dict[str, Any]] = []
        for mid in mod_order:
            sl = mod_to_slot[mid]
            meta = mod_meta_map[mid]
            char_mods_plan.append({
                "slot": sl,
                "rom_idx": sl + 1,
                "mod_id": mid,
                "name": meta["name"],
                "sha256": meta["sha256"],
                "project_kind": meta.get("project_kind", "original"),
            })
        return seat_rom_idx, char_mods_plan, sorted(used_vanilla_slots)

    def _switch_room_mode(self, room: LobbyRoom, new_mode: str) -> None:
        if new_mode not in ROOM_MODES:
            return
        if new_mode == room.mode and len(room.seats) == (2 if new_mode == "1v1" else 4):
            return
        old_seats = list(room.seats)
        new_pcnt = 2 if new_mode == "1v1" else 4
        new_teams = list(MODE_SEAT_TEAMS[new_mode])
        default_specs = ["20", "34", "16", "22"]

        # Preserve seated humans cleanly (Host always stays seated at seat 0 if seated)
        humans = [s for s in old_seats if s.kind == "human" and s.player_id]
        ais = [s for s in old_seats if s.kind == "ai"]
        humans.sort(key=lambda s: (0 if s.player_id == room.host_id else 1, s.seat))

        new_seats: list[RoomSeat] = [
            RoomSeat(
                seat=i,
                kind="open",
                brain="human",
                fighter_spec=default_specs[i],
                fighter_id=_fighter_spec_to_legacy_id(default_specs[i]),
                team=new_teams[i],
                ready=False,
            )
            for i in range(new_pcnt)
        ]

        placed_humans = humans[:new_pcnt]
        overflow_humans = humans[new_pcnt:]
        for idx, hs in enumerate(placed_humans):
            ns = new_seats[idx]
            ns.kind = "human"
            ns.player_id = hs.player_id
            ns.nickname = hs.nickname
            ns.elo = hs.elo
            ns.brain = "human"
            ns.fighter_spec = hs.fighter_spec
            ns.fighter_id = hs.fighter_id
            ns.ready = False

        for ov in overflow_humans:
            if ov.player_id:
                room.spectators[ov.player_id] = {
                    "player_id": ov.player_id,
                    "nickname": ov.nickname,
                    "elo": ov.elo,
                }

        # Preserve existing AI seats in remaining open slots if room grew or stayed same size
        free_idxs = [i for i in range(new_pcnt) if new_seats[i].kind == "open"]
        for ai_s, fi in zip(ais, free_idxs):
            ns = new_seats[fi]
            ns.kind = "ai"
            ns.brain = ai_s.brain
            ns.style_id = ai_s.style_id
            ns.nickname = AI_BRAIN_LABELS_ZH.get(ai_s.brain, "AI")
            ns.fighter_spec = ai_s.fighter_spec
            ns.fighter_id = ai_s.fighter_id
            ns.ready = True

        room.mode = new_mode
        room.player_count = new_pcnt
        room.seats = new_seats
        room.prune_unpinned_mods()

    def _upsert_room_mod(self, room: LobbyRoom, raw_entry: Any, *, pin: bool = False) -> dict[str, Any] | None:
        entry = _normalize_room_mod_entry(raw_entry)
        if not entry:
            return None
        for idx, ex in enumerate(room.host_mod_pool):
            if ex["type"] == entry["type"] and ex["id"] == entry["id"]:
                if ex["sha256"] != entry["sha256"]:
                    room.mod_transfers.pop(ex["sha256"], None)
                entry["pinned"] = bool(ex.get("pinned") or pin or entry.get("pinned"))
                if not entry.get("thumb_b64") and ex.get("thumb_b64"):
                    entry["thumb_b64"] = ex["thumb_b64"]
                room.host_mod_pool[idx] = entry
                return entry
        if len(room.host_mod_pool) >= MAX_ROOM_MOD_POOL:
            return None
        if pin:
            entry["pinned"] = True
        room.host_mod_pool.append(entry)
        return entry

    def _unready_unsynced_members(self, room: LobbyRoom) -> None:
        for s in room.seats:
            if s.kind == "human" and s.player_id and room.member_missing_shas(s.player_id):
                s.ready = False

    async def handle_rooms_list(self, request: web.Request) -> web.Response:
        mode = request.query.get("mode", "").strip()
        vanilla_only = request.query.get("vanilla_only", "0") == "1"
        rooms = []
        for r in self.rooms.values():
            if mode and r.mode != mode:
                continue
            if vanilla_only and (r.mod_manifest or r.host_mod_pool):
                continue
            rooms.append(r.to_summary())
        rooms.sort(key=lambda x: x["created_at"], reverse=True)
        return web.json_response({"ok": True, "rooms": rooms})

    async def handle_room_create(self, request: web.Request) -> web.Response:
        """Minimal room creation: ONLY room name + optional password required! Everything else configurable in-room."""
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        if pid in self.ranked_queue:
            return web.json_response({"ok": False, "error": self._rtr(request, "请先退出天梯匹配队列再创建房间", "Please leave the Ranked queue before creating a room.")}, status=400)
        if pid in self.player_room:
            await self._leave_room_internal(pid)

        body = await request.json()
        ver_err = self._check_min_client_version(request, body)
        if ver_err is not None:
            return ver_err
        mode = str(body.get("mode") or "1v1").lower()
        if mode not in ROOM_MODES:
            mode = "1v1"
        pcnt = 2 if mode == "1v1" else 4
        rom_crc = str(body.get("rom_crc32") or "").strip().upper()
        if len(rom_crc) != 8:
            return web.json_response({"ok": False, "error": self._rtr(request, "请先在客户端导入本地合法 ROM 后再建房", "Please import your legal local MD ROM before creating a room.", body)}, status=400)

        legacy_manifest = _normalize_mod_manifest(body.get("mod_manifest"))
        stage_spec = _normalize_stage_spec(body.get("stage_spec", body.get("stage", "6")), fallback="6")
        rtw = max(1, min(5, int(body.get("rounds_to_win", 2))))
        delay = max(0, min(6, int(body.get("input_delay", 2))))
        transport = "p2p" if str(body.get("transport") or "relay").lower() == "p2p" and pcnt == 2 else "relay"
        region = str(body.get("region") or "CN-East")[:24]
        name_ok, clean_room_name, name_err = validate_room_name(
            str(body.get("name") or ""),
            fallback=f"{p['nickname']}的切磋房",
        )
        if not name_ok:
            return web.json_response({"ok": False, "error": name_err}, status=400)
        pwd = str(body.get("password") or "").strip()
        pwd_hash = hashlib.sha256(pwd.encode("utf-8")).hexdigest() if pwd else ""

        room_id = f"rm_{secrets.token_hex(6)}"
        invite_code = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
        while invite_code in self.invite_index:
            invite_code = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))

        default_teams = list(MODE_SEAT_TEAMS[mode])
        default_specs = ["20", "34", "16", "22"]
        seats = [
            RoomSeat(
                seat=i,
                kind="open",
                brain="human",
                fighter_spec=default_specs[i],
                fighter_id=_fighter_spec_to_legacy_id(default_specs[i]),
                team=default_teams[i],
            )
            for i in range(pcnt)
        ]
        host_fspec = _normalize_fighter_spec(body.get("fighter_spec", body.get("fighter_id", "20")), fallback="20")
        if host_fspec.startswith("mod:"):
            host_fspec = "20"
        seats[0].kind = "human"
        seats[0].player_id = pid
        seats[0].nickname = p["nickname"]
        seats[0].elo = p["elo"]
        seats[0].brain = "human"
        seats[0].fighter_spec = host_fspec
        seats[0].fighter_id = _fighter_spec_to_legacy_id(host_fspec)
        seats[0].ready = False

        # Host starts with empty mod pool unless explicitly provided (legacy compat)
        pool: list[dict[str, Any]] = []
        raw_pool = body.get("host_mod_pool")
        if isinstance(raw_pool, list):
            for item in raw_pool[:MAX_ROOM_MOD_POOL]:
                norm = _normalize_room_mod_entry(item, force_pinned=True)
                if norm:
                    pool.append(norm)

        host_synced = {str(s).strip().lower() for s in (body.get("synced_shas") or []) if len(str(s).strip()) == 64}
        for m in pool:
            host_synced.add(m["sha256"])

        room = LobbyRoom(
            room_id=room_id,
            invite_code=invite_code,
            name=clean_room_name,
            host_id=pid,
            mode=mode,
            player_count=pcnt,
            region=region,
            rom_crc32=rom_crc,
            mod_manifest=legacy_manifest,
            stage=_stage_spec_to_legacy_int(stage_spec, pool),
            stage_spec=stage_spec,
            host_mod_pool=pool,
            member_synced_mods={pid: host_synced},
            rounds_to_win=rtw,
            input_delay=delay,
            transport=transport,
            password_hash=pwd_hash,
            seats=seats,
        )
        room.sync_legacy_manifest()
        self.rooms[room_id] = room
        self.invite_index[invite_code] = room_id
        self.player_room[pid] = room_id
        return web.json_response({"ok": True, "room": room.to_detail()})

    async def handle_room_join(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        if pid in self.ranked_queue:
            return web.json_response({"ok": False, "error": self._rtr(request, "请先退出天梯队列再加入房间", "Please leave the Ranked queue before joining a room.")}, status=400)

        body = await request.json()
        if not bool(body.get("as_spectator", False)):
            ver_err = self._check_min_client_version(request, body)
            if ver_err is not None:
                return ver_err
        room_id = str(body.get("room_id") or "").strip()
        invite_code = str(body.get("invite_code") or "").strip().upper()
        if not room_id and invite_code:
            room_id = self.invite_index.get(invite_code, "")
        room = self.rooms.get(room_id)
        if not room:
            return web.json_response({"ok": False, "error": self._rtr(request, "房间不存在或已解散", "Room does not exist or has been closed.", body)}, status=404)

        if room.password_hash:
            pwd = str(body.get("password") or "").strip()
            if hashlib.sha256(pwd.encode("utf-8")).hexdigest() != room.password_hash:
                return web.json_response({"ok": False, "code": "bad_password", "error": self._rtr(request, "房间密码错误", "Incorrect room password.", body)}, status=403)

        # Verify local ROM CRC32 consistency (ZERO ROM transferred!)
        client_crc = str(body.get("rom_crc32") or "").strip().upper()
        if client_crc != room.rom_crc32:
            return web.json_response({
                "ok": False,
                "code": "rom_mismatch",
                "error": self._rtr(
                    request,
                    f"本地 ROM 版本不一致（房间需要 CRC32: {room.rom_crc32}，你的本地 ROM 为 {client_crc or '未导入'}）",
                    f"Local ROM mismatch (Room requires CRC32: {room.rom_crc32}, yours: {client_crc or 'none'}).",
                    body,
                ),
                "required_rom_crc32": room.rom_crc32,
            }, status=409)

        # Record guest's currently synced local mod SHA-256s (NEVER block joining on missing mods!
        # Guests enter freely and download only the minimal missing required mods inside the room!)
        synced_set: set[str] = set()
        for s in (body.get("synced_shas") or []):
            sh = str(s or "").strip().lower()
            if len(sh) == 64:
                synced_set.add(sh)
        for cm in _normalize_mod_manifest(body.get("mod_manifest")):
            synced_set.add(cm["sha256"])

        if pid in self.player_room and self.player_room[pid] != room_id:
            await self._leave_room_internal(pid)

        room.member_synced_mods[pid] = synced_set
        as_spectator = bool(body.get("as_spectator", False))
        already = any(s.kind == "human" and s.player_id == pid for s in room.seats) or (pid in room.spectators)
        if not already:
            seated = False
            if not as_spectator and room.status == "waiting":
                for s in room.seats:
                    if s.kind == "open" and s.player_id is None:
                        s.kind = "human"
                        s.player_id = pid
                        s.nickname = p["nickname"]
                        s.elo = p["elo"]
                        s.brain = "human"
                        raw_f = body.get("fighter_spec", body.get("fighter_id"))
                        if raw_f is not None:
                            fspec = _normalize_fighter_spec(raw_f, fallback=s.fighter_spec)
                            if not fspec.startswith("mod:") or room.find_pool_mod("char", fspec[4:]):
                                s.fighter_spec = fspec
                                s.fighter_id = _fighter_spec_to_legacy_id(fspec)
                        s.ready = False
                        seated = True
                        break
            if not seated:
                room.spectators[pid] = {"player_id": pid, "nickname": p["nickname"], "elo": p["elo"]}
            self.player_room[pid] = room_id

        await self._push_to_room(room, "room_updated", room.to_detail())
        return web.json_response({"ok": True, "room": room.to_detail()})

    async def handle_room_update(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        room_id = self.player_room.get(pid)
        room = self.rooms.get(room_id) if room_id else None
        if not room:
            return web.json_response({"ok": False, "error": self._rtr(request, "你当前不在房间中", "You are not currently in a room.")}, status=404)

        body = await request.json()
        is_host = (pid == room.host_id)
        prev_req_shas = {m["sha256"] for m in room.compute_required_mods()}

        # 1. Compliance-safe preset quick-chat phrase (strict whitelist only)
        phrase_id = str(body.get("quick_phrase") or "").strip()
        if phrase_id:
            if phrase_id not in QUICK_PHRASES:
                return web.json_response({"ok": False, "error": self._rtr(request, "仅允许发送系统预置快捷短语", "Only preset quick phrases are allowed.", body)}, status=400)
            room.quick_log.append({
                "ts": time.time(),
                "player_id": pid,
                "nickname": p["nickname"],
                "phrase_id": phrase_id,
                "zh": QUICK_PHRASES[phrase_id]["zh"],
                "en": QUICK_PHRASES[phrase_id]["en"],
            })
            room.quick_log = room.quick_log[-30:]

        # 2. Report locally available mod SHA-256s (always allowed, even right before start!)
        if isinstance(body.get("synced_shas"), list):
            sset = {str(x).strip().lower() for x in body["synced_shas"] if len(str(x).strip()) == 64}
            room.member_synced_mods[pid] = sset

        if room.status == "waiting":
            # 3. Host-only Room Mod Pool management (add/remove/replace curated pool)
            if is_host:
                if isinstance(body.get("set_mod_pool"), list):
                    new_pool: list[dict[str, Any]] = []
                    seen_keys: set[tuple[str, str]] = set()
                    for item in body["set_mod_pool"][:MAX_ROOM_MOD_POOL]:
                        norm = _normalize_room_mod_entry(item, force_pinned=True)
                        if norm and (norm["type"], norm["id"]) not in seen_keys:
                            seen_keys.add((norm["type"], norm["id"]))
                            new_pool.append(norm)
                    # Preserve any currently active seat/stage mod that is still referenced
                    old_by_key = {(m["type"], m["id"]): m for m in room.host_mod_pool}
                    for s in room.seats:
                        if s.kind != "open" and s.fighter_spec.startswith("mod:"):
                            k = ("char", s.fighter_spec[4:])
                            if k not in seen_keys and k in old_by_key:
                                kept = dict(old_by_key[k])
                                kept["pinned"] = False
                                new_pool.append(kept)
                                seen_keys.add(k)
                    if room.stage_spec.startswith("stage_mod:"):
                        k = ("stage", room.stage_spec[10:])
                        if k not in seen_keys and k in old_by_key:
                            kept = dict(old_by_key[k])
                            kept["pinned"] = False
                            new_pool.append(kept)
                            seen_keys.add(k)
                    room.host_mod_pool = new_pool[:MAX_ROOM_MOD_POOL]
                    # Host owns everything in host_mod_pool
                    hset = room.member_synced_mods.setdefault(pid, set())
                    for m in room.host_mod_pool:
                        hset.add(m["sha256"])

                if isinstance(body.get("add_mod"), dict):
                    ent = self._upsert_room_mod(room, body["add_mod"], pin=bool(body.get("pin_mod", True)))
                    if ent:
                        room.member_synced_mods.setdefault(pid, set()).add(ent["sha256"])

                if isinstance(body.get("remove_mod"), dict):
                    rm_type = str(body["remove_mod"].get("type") or "char")
                    rm_id = _sanitize_mod_id(body["remove_mod"].get("id"))
                    room.host_mod_pool = [
                        m for m in room.host_mod_pool
                        if not (m["type"] == rm_type and m["id"] == rm_id)
                    ]
                    if rm_type == "char":
                        for s in room.seats:
                            if s.fighter_spec == f"mod:{rm_id}":
                                s.fighter_spec = "20"
                                s.fighter_id = 4
                    elif rm_type == "stage" and room.stage_spec == f"stage_mod:{rm_id}":
                        room.stage_spec = "6"

                # 4. Host-only Mode / Format / Stage / Delay switches
                if body.get("mode") is not None:
                    nm = str(body["mode"]).strip().lower()
                    if nm in ROOM_MODES:
                        self._switch_room_mode(room, nm)
                if body.get("rounds_to_win") is not None:
                    room.rounds_to_win = max(1, min(5, int(body["rounds_to_win"])))
                if body.get("input_delay") is not None:
                    room.input_delay = max(0, min(6, int(body["input_delay"])))

                # Stage update (supports vanilla 0..14, 'random', or 'stage_mod:<id>' with auto-mount!)
                if body.get("stage_spec") is not None or body.get("stage") is not None:
                    raw_st = body.get("stage_spec", body.get("stage"))
                    if isinstance(body.get("stage_mod_meta"), dict):
                        ent = self._upsert_room_mod(room, body["stage_mod_meta"], pin=False)
                        if ent:
                            room.member_synced_mods.setdefault(pid, set()).add(ent["sha256"])
                    st_spec = _normalize_stage_spec(raw_st, fallback=room.stage_spec)
                    if st_spec.startswith("stage_mod:"):
                        if room.find_pool_mod("stage", st_spec[10:]):
                            room.stage_spec = st_spec
                    else:
                        room.stage_spec = st_spec

                # 5. Host-only Quick Scenario Preset (fills open/AI seats while preserving seated humans!)
                if isinstance(body.get("scenario_brains"), list):
                    sc_brains = [str(x) for x in body["scenario_brains"]]
                    for idx, s in enumerate(room.seats):
                        if idx >= len(sc_brains):
                            break
                        b = sc_brains[idx]
                        if b == "human":
                            if s.kind == "ai":
                                s.kind = "open"
                                s.player_id = None
                                s.nickname = ""
                                s.brain = "human"
                                s.ready = False
                        elif b in ALL_AI_BRAINS:
                            if s.kind == "human" and s.player_id and s.player_id != room.host_id:
                                room.spectators[s.player_id] = {
                                    "player_id": s.player_id,
                                    "nickname": s.nickname,
                                    "elo": s.elo,
                                }
                            if s.kind != "human" or s.player_id != room.host_id:
                                s.kind = "ai"
                                s.player_id = None
                                s.brain = b
                                s.style_id = -1
                                s.nickname = AI_BRAIN_LABELS_ZH.get(b, "AI")
                                s.ready = True

                # 6. Host-only Seat Operations (put AI / open seat / set AI fighter / kick to spectator / team)
                if isinstance(body.get("seat_op"), dict):
                    op = body["seat_op"]
                    action = str(op.get("action") or "").strip().lower()
                    t_idx = int(op.get("seat", -1))
                    if 0 <= t_idx < len(room.seats):
                        ts = room.seats[t_idx]
                        if action == "set_ai":
                            b = str(op.get("brain") or "v22_pro").strip()
                            if b not in ALL_AI_BRAINS:
                                b = "v22_pro"
                            if ts.kind == "human" and ts.player_id:
                                room.spectators[ts.player_id] = {
                                    "player_id": ts.player_id,
                                    "nickname": ts.nickname,
                                    "elo": ts.elo,
                                }
                            ts.kind = "ai"
                            ts.player_id = None
                            ts.brain = b
                            ts.nickname = AI_BRAIN_LABELS_ZH.get(b, "AI")
                            if op.get("style_id") is not None:
                                try:
                                    sv = int(op["style_id"])
                                    ts.style_id = sv if sv in (-1, 0, 1, 2, 3) else -1
                                except (TypeError, ValueError):
                                    ts.style_id = -1
                            if op.get("fighter_spec") is not None:
                                if isinstance(op.get("fighter_mod_meta"), dict):
                                    ent = self._upsert_room_mod(room, op["fighter_mod_meta"], pin=False)
                                    if ent:
                                        room.member_synced_mods.setdefault(pid, set()).add(ent["sha256"])
                                fsp = _normalize_fighter_spec(op["fighter_spec"], fallback=ts.fighter_spec)
                                if not fsp.startswith("mod:") or room.find_pool_mod("char", fsp[4:]):
                                    ts.fighter_spec = fsp
                                    ts.fighter_id = _fighter_spec_to_legacy_id(fsp)
                            ts.ready = True
                        elif action in ("set_open", "move_to_spec"):
                            if ts.kind == "human" and ts.player_id:
                                room.spectators[ts.player_id] = {
                                    "player_id": ts.player_id,
                                    "nickname": ts.nickname,
                                    "elo": ts.elo,
                                }
                            ts.kind = "open"
                            ts.player_id = None
                            ts.nickname = ""
                            ts.brain = "human"
                            ts.ready = False
                        elif action == "set_fighter":
                            # Host can set fighter on AI seat OR own seat!
                            if ts.kind == "ai" or (ts.kind == "human" and ts.player_id == pid):
                                if isinstance(op.get("fighter_mod_meta"), dict):
                                    ent = self._upsert_room_mod(room, op["fighter_mod_meta"], pin=False)
                                    if ent:
                                        room.member_synced_mods.setdefault(pid, set()).add(ent["sha256"])
                                fsp = _normalize_fighter_spec(op.get("fighter_spec", op.get("fighter_id")), fallback=ts.fighter_spec)
                                if not fsp.startswith("mod:") or room.find_pool_mod("char", fsp[4:]):
                                    ts.fighter_spec = fsp
                                    ts.fighter_id = _fighter_spec_to_legacy_id(fsp)
                        elif action == "set_style" and ts.kind == "ai":
                            try:
                                sv = int(op.get("style_id", -1))
                                ts.style_id = sv if sv in (-1, 0, 1, 2, 3) else -1
                            except (TypeError, ValueError):
                                pass

            # 7. Any Member: Claim an Open Seat (Sit Here / Switch Seat) OR Stand Up to Spectator
            if body.get("claim_seat") is not None:
                req_seat = int(body["claim_seat"])
                if 0 <= req_seat < len(room.seats):
                    target = room.seats[req_seat]
                    if target.kind == "open" and target.player_id is None:
                        prev_fspec = "20"
                        for s in room.seats:
                            if s.kind == "human" and s.player_id == pid:
                                prev_fspec = s.fighter_spec
                                s.kind = "open"
                                s.player_id = None
                                s.nickname = ""
                                s.brain = "human"
                                s.ready = False
                        room.spectators.pop(pid, None)
                        target.kind = "human"
                        target.player_id = pid
                        target.nickname = p["nickname"]
                        target.elo = p["elo"]
                        target.brain = "human"
                        target.fighter_spec = prev_fspec
                        target.fighter_id = _fighter_spec_to_legacy_id(prev_fspec)
                        target.ready = False

            if bool(body.get("move_to_spectator", False)):
                for s in room.seats:
                    if s.kind == "human" and s.player_id == pid:
                        s.kind = "open"
                        s.player_id = None
                        s.nickname = ""
                        s.brain = "human"
                        s.ready = False
                room.spectators[pid] = {"player_id": pid, "nickname": p["nickname"], "elo": p["elo"]}

            # 8. Seated Player Self-Updates (fighter / ready / team)
            seat_obj = next((s for s in room.seats if s.kind == "human" and s.player_id == pid), None)
            if seat_obj is not None:
                if body.get("fighter_spec") is not None or body.get("fighter_id") is not None:
                    if is_host and isinstance(body.get("fighter_mod_meta"), dict):
                        ent = self._upsert_room_mod(room, body["fighter_mod_meta"], pin=False)
                        if ent:
                            room.member_synced_mods.setdefault(pid, set()).add(ent["sha256"])
                    raw_f = body.get("fighter_spec", body.get("fighter_id"))
                    fsp = _normalize_fighter_spec(raw_f, fallback=seat_obj.fighter_spec)
                    if not fsp.startswith("mod:") or room.find_pool_mod("char", fsp[4:]):
                        seat_obj.fighter_spec = fsp
                        seat_obj.fighter_id = _fighter_spec_to_legacy_id(fsp)
                if "ready" in body and body["ready"] is not None:
                    want_ready = bool(body["ready"])
                    if want_ready and room.member_missing_shas(pid):
                        return web.json_response({
                            "ok": False,
                            "code": "mod_not_synced",
                            "error": self._rtr(
                                request,
                                "请先下载同步本局缺失的房主模组后再点击准备！",
                                "Please download the missing required room mods before readying up.",
                                body,
                            ),
                            "missing_shas": room.member_missing_shas(pid),
                        }, status=409)
                    seat_obj.ready = want_ready
                if body.get("team") is not None and room.mode == "2v2":
                    tm = int(body["team"])
                    if tm in (1, 2):
                        seat_obj.team = tm

            room.prune_unpinned_mods()
            new_req_shas = {m["sha256"] for m in room.compute_required_mods()}
            if new_req_shas - prev_req_shas:
                self._unready_unsynced_members(room)

        await self._push_to_room(room, "room_updated", room.to_detail())
        return web.json_response({"ok": True, "room": room.to_detail()})

    async def handle_room_leave(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        await self._leave_room_internal(p["player_id"])
        return web.json_response({"ok": True})

    async def _leave_room_internal(self, pid: str) -> None:
        room_id = self.player_room.pop(pid, None)
        if not room_id:
            return
        room = self.rooms.get(room_id)
        if not room:
            return
        for s in room.seats:
            if s.kind == "human" and s.player_id == pid:
                s.kind = "open"
                s.player_id = None
                s.nickname = ""
                s.brain = "human"
                s.ready = False
        room.spectators.pop(pid, None)
        room.member_synced_mods.pop(pid, None)
        remaining = [s.player_id for s in room.seats if s.kind == "human" and s.player_id] + list(room.spectators.keys())
        if not remaining:
            room.mod_transfers.clear()
            self.rooms.pop(room_id, None)
            self.invite_index.pop(room.invite_code, None)
        else:
            if room.host_id == pid:
                # Host migrated: drop old host's ephemeral mod relay & unowned mod specs cleanly
                room.host_id = remaining[0]
                room.host_mod_pool = []
                room.mod_manifest = []
                room.mod_transfers.clear()
                if room.stage_spec.startswith("stage_mod:"):
                    room.stage_spec = "6"
                for s in room.seats:
                    if s.fighter_spec.startswith("mod:"):
                        s.fighter_spec = "20"
                        s.fighter_id = 4
                room.sync_legacy_manifest()
            await self._push_to_room(room, "room_updated", room.to_detail())

    # ---- Ephemeral On-Demand Room Mod Relay (Zero Persistent Hosting!) ------
    def _get_player_room_checked(self, pid: str, room_id: str | None = None) -> LobbyRoom | None:
        rid = self.player_room.get(pid)
        if not rid or (room_id and rid != room_id):
            return None
        return self.rooms.get(rid)

    async def handle_room_mod_request(self, request: web.Request) -> web.Response:
        """Guest requests a specific mod (by sha256) from the room's Host mod pool."""
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        room = self._get_player_room_checked(pid)
        if not room:
            return web.json_response({"ok": False, "error": self._rtr(request, "你当前不在房间中", "Not in a room.")}, status=404)
        body = await request.json()
        sha = str(body.get("sha256") or "").strip().lower()
        mod_ent = room.find_pool_mod_by_sha(sha)
        if not mod_ent:
            return web.json_response({"ok": False, "error": self._rtr(request, "该模组不在当前房间模组池中", "Requested mod is not in this room's mod pool.", body)}, status=404)

        tr = room.mod_transfers.get(sha)
        if tr is None or tr.state == "error":
            if room.total_relay_bytes() + int(mod_ent.get("size_bytes") or 0) > MAX_MOD_RELAY_ROOM_BYTES:
                # Evict oldest ready transfers not currently required to keep memory strictly bounded
                req_shas = {m["sha256"] for m in room.compute_required_mods()}
                for old_sha, old_tr in sorted(room.mod_transfers.items(), key=lambda kv: kv[1].updated_at):
                    if old_sha != sha and old_sha not in req_shas:
                        room.mod_transfers.pop(old_sha, None)
                        if room.total_relay_bytes() + int(mod_ent.get("size_bytes") or 0) <= MAX_MOD_RELAY_ROOM_BYTES:
                            break
            tr = EphemeralModTransfer(
                sha256=sha,
                mod_id=mod_ent["id"],
                mod_type=mod_ent["type"],
                total_bytes=int(mod_ent.get("size_bytes") or 0),
                state="requested",
                requested_by={pid},
            )
            room.mod_transfers[sha] = tr
            await self._push_to_player(room.host_id, "mod_upload_needed", {
                "room_id": room.room_id,
                "sha256": sha,
                "mod_id": mod_ent["id"],
                "mod_type": mod_ent["type"],
            })
            await self._push_to_room(room, "room_updated", room.to_detail())
        else:
            tr.requested_by.add(pid)
            tr.updated_at = time.time()

        return web.json_response({
            "ok": True,
            "room_id": room.room_id,
            "sha256": sha,
            "state": tr.state,
            "received_chunks": len(tr.chunks) if tr.raw_bytes is None else tr.total_chunks,
            "total_chunks": tr.total_chunks,
            "total_bytes": tr.total_bytes,
            "source_url": mod_ent.get("source_url", ""),
        })

    async def handle_room_mod_upload_chunk(self, request: web.Request) -> web.Response:
        """Host uploads a 512 KB chunk for a guest-requested mod into room's ephemeral buffer."""
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        room = self._get_player_room_checked(pid)
        if not room or room.host_id != pid:
            return web.json_response({"ok": False, "error": self._rtr(request, "只有房主可以上传房间模组", "Only the room host can upload room mods.")}, status=403)
        body = await request.json()
        sha = str(body.get("sha256") or "").strip().lower()
        mod_ent = room.find_pool_mod_by_sha(sha)
        if not mod_ent:
            return web.json_response({"ok": False, "error": "Mod not in room pool"}, status=404)

        chunk_idx = int(body.get("chunk_index", -1))
        total_chunks = int(body.get("total_chunks", 0))
        total_bytes = int(body.get("total_bytes", 0))
        b64_data = str(body.get("data_b64") or "")
        if total_bytes <= 0 or total_bytes > MAX_MOD_RELAY_FILE_BYTES:
            return web.json_response({"ok": False, "error": "Mod exceeds 26 MB relay cap"}, status=413)
        if total_chunks <= 0 or total_chunks > 128 or not (0 <= chunk_idx < total_chunks):
            return web.json_response({"ok": False, "error": "Invalid chunk index"}, status=400)
        try:
            chunk_bytes = base64.b64decode(b64_data.encode("ascii"), validate=True)
        except Exception:
            return web.json_response({"ok": False, "error": "Malformed base64 chunk"}, status=400)
        if len(chunk_bytes) > MOD_RELAY_CHUNK_BYTES + 65536:
            return web.json_response({"ok": False, "error": "Chunk too large"}, status=413)

        tr = room.mod_transfers.get(sha)
        if tr is None:
            tr = EphemeralModTransfer(sha256=sha, mod_id=mod_ent["id"], mod_type=mod_ent["type"])
            room.mod_transfers[sha] = tr
        if tr.state == "ready" and tr.raw_bytes is not None:
            return web.json_response({"ok": True, "state": "ready", "sha256": sha, "total_chunks": tr.total_chunks})

        tr.total_bytes = total_bytes
        tr.total_chunks = total_chunks
        tr.chunks[chunk_idx] = chunk_bytes
        tr.state = "uploading"
        tr.updated_at = time.time()

        if len(tr.chunks) == total_chunks:
            assembled = b"".join(tr.chunks[i] for i in range(total_chunks))
            ok_zip, err_msg = await asyncio.to_thread(_validate_relayed_mod_zip, assembled, mod_ent["type"], sha)
            if not ok_zip:
                tr.chunks.clear()
                tr.raw_bytes = None
                tr.state = "error"
                tr.error = err_msg
                await self._push_to_room(room, "room_updated", room.to_detail())
                return web.json_response({"ok": False, "error": err_msg}, status=400)
            tr.raw_bytes = assembled
            tr.chunks.clear()
            tr.total_bytes = len(assembled)
            tr.state = "ready"
            tr.error = ""
            tr.updated_at = time.time()
            mod_ent["size_bytes"] = len(assembled)
            await self._push_to_room(room, "room_updated", room.to_detail())

        return web.json_response({
            "ok": True,
            "sha256": sha,
            "state": tr.state,
            "received_chunks": tr.total_chunks if tr.state == "ready" else len(tr.chunks),
            "total_chunks": tr.total_chunks,
        })

    async def handle_room_mod_status(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        rid = request.match_info["room_id"]
        sha = request.match_info["sha256"].strip().lower()
        room = self._get_player_room_checked(p["player_id"], rid)
        if not room:
            return web.json_response({"ok": False, "error": "Not in this room"}, status=403)
        tr = room.mod_transfers.get(sha)
        if not tr:
            return web.json_response({"ok": True, "state": "idle", "received_chunks": 0, "total_chunks": 0, "total_bytes": 0})
        return web.json_response({
            "ok": True,
            "sha256": sha,
            "state": tr.state,
            "received_chunks": tr.total_chunks if tr.state == "ready" else len(tr.chunks),
            "total_chunks": tr.total_chunks,
            "received_bytes": tr.current_bytes(),
            "total_bytes": tr.total_bytes,
            "error": tr.error,
        })

    async def handle_room_mod_download(self, request: web.Request) -> web.StreamResponse:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        rid = request.match_info["room_id"]
        sha = request.match_info["sha256"].strip().lower()
        room = self._get_player_room_checked(p["player_id"], rid)
        if not room:
            return web.json_response({"ok": False, "error": "Not in this room"}, status=403)
        tr = room.mod_transfers.get(sha)
        if not tr or tr.state != "ready" or tr.raw_bytes is None:
            return web.json_response({"ok": False, "error": "Mod transfer not ready yet", "state": tr.state if tr else "idle"}, status=404)
        tr.updated_at = time.time()
        return web.Response(
            body=tr.raw_bytes,
            content_type="application/octet-stream",
            headers={
                "X-Mod-SHA256": sha,
                "Content-Length": str(len(tr.raw_bytes)),
            },
        )

    async def handle_room_start(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        room_id = self.player_room.get(pid)
        room = self.rooms.get(room_id) if room_id else None
        if not room:
            return web.json_response({"ok": False, "error": self._rtr(request, "不在房间内", "Not in a room.")}, status=404)
        if room.host_id != pid:
            return web.json_response({"ok": False, "error": self._rtr(request, "只有房主可以开始对局", "Only the room host can start the match.")}, status=403)
        if room.status == "in_match":
            return web.json_response({"ok": False, "error": self._rtr(request, "对局已在进行中", "A match is already in progress.")}, status=400)

        open_seats = [s.seat + 1 for s in room.seats if s.kind == "open"]
        if open_seats:
            return web.json_response(
                {
                    "ok": False,
                    "error": self._rtr(
                        request,
                        f"还有空位未分配（{', '.join(f'{n}P' for n in open_seats)}）——请等待好友落座或放入 AI！",
                        f"Empty seats remaining ({', '.join(f'P{n}' for n in open_seats)}) — wait for players or assign AI!",
                    ),
                },
                status=400,
            )

        human_seats = [s for s in room.seats if s.kind == "human" and s.player_id]
        unready = [s.nickname for s in human_seats if not s.ready and s.player_id != room.host_id]
        if unready:
            return web.json_response({"ok": False, "error": self._rtr(request, f"以下玩家尚未准备：{', '.join(unready)}", f"Waiting for players to ready up: {', '.join(unready)}")}, status=400)

        # Verify minimal required mods synced across all seated human players!
        req_mods = room.compute_required_mods()
        unsynced = [s.nickname for s in human_seats if room.member_missing_shas(s.player_id)]
        if unsynced:
            return web.json_response({
                "ok": False,
                "code": "mod_not_synced",
                "error": self._rtr(
                    request,
                    f"以下玩家尚未完成本局模组同步：{', '.join(unsynced)}（请先点击「一键同步缺失模组」）",
                    f"Waiting for players to sync required room mods: {', '.join(unsynced)}",
                ),
            }, status=409)

        uses_char_mods = any(m["type"] == "char" for m in req_mods)
        if uses_char_mods and room.rom_crc32 not in VERIFIED_MOD_ROM_CRC32S:
            return web.json_response({
                "ok": False,
                "error": self._rtr(
                    request,
                    f"角色 Mod 仅支持已认证的官方原版 ROM（推荐日版 71CEAC6F，当前房间 ROM: {room.rom_crc32}）。",
                    f"Character Mods require a verified official ROM (JP 71CEAC6F recommended; current: {room.rom_crc32}).",
                ),
            }, status=400)

        # Deterministically resolve any 'random' fighters (vanilla 11 pool so no surprise downloads!) & stage
        resolved_specs: dict[int, str] = {}
        used_van_cids: set[int] = set()
        for s in room.seats:
            if s.fighter_spec.isdigit():
                used_van_cids.add(int(s.fighter_spec))
        all_van_cids = [14 + 2 * i for i in range(11)]
        for s in room.seats:
            if s.fighter_spec == "random":
                cands = [c for c in all_van_cids if c not in used_van_cids] or all_van_cids
                pick = random.choice(cands)
                used_van_cids.add(pick)
                resolved_specs[s.seat] = str(pick)
            else:
                resolved_specs[s.seat] = s.fighter_spec

        alloc_res = self._allocate_room_match_slots(room, resolved_specs, request)
        if alloc_res[0] is None:
            return web.json_response({"ok": False, "error": alloc_res[1]}, status=int(alloc_res[2]))
        seat_rom_idx, char_mods_plan, used_vanilla_slots = alloc_res

        # Resolve stage & optional stage_mod
        stage_mod_info: dict[str, Any] | None = None
        if room.stage_spec == "random":
            resolved_stage = random.choice(COMPETITIVE_STAGES)
        elif room.stage_spec.startswith("stage_mod:"):
            sm_id = room.stage_spec[10:]
            sm_ent = room.find_pool_mod("stage", sm_id)
            if not sm_ent:
                resolved_stage = 6
            else:
                resolved_stage = int(sm_ent.get("base_stage_id") if sm_ent.get("base_stage_id") is not None else 6)
                stage_mod_info = {
                    "id": sm_ent["id"],
                    "name": sm_ent["name"],
                    "sha256": sm_ent["sha256"],
                    "base_stage_id": resolved_stage,
                }
        else:
            resolved_stage = _stage_spec_to_legacy_int(room.stage_spec, room.host_mod_pool)

        # Build seat descriptors, ROM CPU mask, Neural AI seats & AI driver assignment!
        rom_cpu_mask = 0
        rom_diffs: list[int] = []
        neural_ai_seats: list[dict[str, Any]] = []
        match_players: list[dict[str, Any]] = []
        for s in room.seats:
            rom_idx = seat_rom_idx[s.seat]
            m68k_slot = (0 if s.seat == 0 else 3) if room.player_count == 2 else s.seat
            if s.kind == "ai":
                is_rom_cpu = s.brain in ROM_CPU_BRAINS
                if is_rom_cpu:
                    rom_cpu_mask |= (1 << s.seat)
                    rom_diffs.append(ROM_CPU_BRAINS[s.brain])
                else:
                    neural_ai_seats.append({
                        "seat": s.seat,
                        "slot": m68k_slot,
                        "brain": s.brain,
                        "style_id": s.style_id,
                    })
                match_players.append({
                    "seat": s.seat,
                    "player_id": f"room_ai_{room.room_id}_s{s.seat}",
                    "nickname": s.nickname or AI_BRAIN_LABELS_ZH.get(s.brain, f"AI P{s.seat + 1}"),
                    "is_ai": True,
                    "brain": s.brain,
                    "style_id": s.style_id,
                    "fighter_id": rom_idx,
                    "fighter_spec": resolved_specs[s.seat],
                    "team": s.team,
                })
            else:
                match_players.append({
                    "seat": s.seat,
                    "player_id": s.player_id,
                    "nickname": s.nickname,
                    "is_ai": False,
                    "brain": "human",
                    "fighter_id": rom_idx,
                    "fighter_spec": resolved_specs[s.seat],
                    "team": s.team,
                })

        rom_cpu_diff = max(rom_diffs) if rom_diffs else -1
        ai_driver_id = room.host_id if neural_ai_seats else ""

        # Determine transport: solo-human + AIs with 0 spectators runs locally at 0ms; otherwise UDP Relay!
        net_participants: set[str] = {s.player_id for s in human_seats if s.player_id}
        net_participants.update(room.spectators.keys())
        if ai_driver_id:
            net_participants.add(ai_driver_id)
        eff_transport = "local_ai" if len(net_participants) <= 1 else room.transport
        eff_delay = 0 if eff_transport == "local_ai" else room.input_delay

        match_rec = self._create_match_record(
            mode=room.mode,
            ranked=False,
            players=match_players,
            stage=resolved_stage,
            rounds_to_win=room.rounds_to_win,
            input_delay=eff_delay,
            transport=eff_transport,
            room_id=room.room_id,
            mod_manifest=room.mod_manifest,
            rom_cpu_mask=rom_cpu_mask,
            rom_cpu_diff=rom_cpu_diff,
            neural_ai_seats=neural_ai_seats,
            ai_driver_id=ai_driver_id,
            char_mods_plan=char_mods_plan,
            used_vanilla_slots=used_vanilla_slots,
            stage_mod=stage_mod_info,
        )
        room.status = "in_match"
        room.active_match = match_rec["public_summary"]

        # Track active match lock for all human participants (seated humans + AI-driving host if spectating)
        for hp_id in net_participants:
            if hp_id in room.spectators and hp_id != ai_driver_id:
                continue
            self.player_active_match[hp_id] = match_rec["match_id"]

        for hp_id in net_participants:
            await self._push_to_player(hp_id, "match_ready", self._build_client_match_payload(match_rec["match_id"], hp_id))
        await self._push_to_room(room, "room_updated", room.to_detail())

        return web.json_response({
            "ok": True,
            "match": self._build_client_match_payload(match_rec["match_id"], pid),
        })

    # ---- Official Ranked 1v1 Auto-Matchmaking -------------------------------
    async def handle_ranked_queue(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        if pid in self.player_room:
            await self._leave_room_internal(pid)
        if pid in self.player_active_match:
            mid = self.player_active_match[pid]
            am_cur = self._build_client_match_payload(mid, pid)
            print(
                f"[YYH-MATCH] QUEUE_RESUME_ACTIVE player={p['nickname']} match={mid} "
                f"seat={(am_cur or {}).get('local_seat')} age={(am_cur or {}).get('age_sec')}s",
                flush=True,
            )
            return web.json_response({"ok": True, "matched": True, "match": am_cur})

        body = await request.json()
        ver_err = self._check_min_client_version(request, body)
        if ver_err is not None:
            return ver_err
        rom_crc = str(body.get("rom_crc32") or "").strip().upper()
        rom_sha = str(body.get("rom_sha256") or "").strip().upper()
        mod_manifest = _normalize_mod_manifest(body.get("mod_manifest"))

        # HARD COMPLIANCE & INTEGRITY GATE: Official Ranked = Pure Vanilla Official JP ROM ONLY!
        if rom_crc != OFFICIAL_JP_ROM_CRC32 or (rom_sha and rom_sha != OFFICIAL_JP_ROM_SHA256):
            return web.json_response({
                "ok": False,
                "code": "ranked_rom_invalid",
                "error": self._rtr(request, f"官方天梯仅支持纯净日版原版 ROM（CRC32: {OFFICIAL_JP_ROM_CRC32}），请切换原版日版 ROM。", f"Official Ranked requires the clean JP ROM (CRC32: {OFFICIAL_JP_ROM_CRC32}).", body),
            }, status=403)
        if mod_manifest:
            return web.json_response({
                "ok": False,
                "code": "ranked_mods_forbidden",
                "error": self._rtr(request, "官方天梯禁止启用角色 Mod 或地图 Mod（纯视觉 L3/L4 高清包不受影响）；Mod 对战请前往自由房。", "Official Ranked disallows Character/Stage Mods (visual L3/L4 HD Packs are allowed). Use Custom Rooms for modded play.", body),
            }, status=403)

        fighter_id = int(body.get("fighter_id", 4))
        if not (1 <= fighter_id <= 11):
            return web.json_response({"ok": False, "error": self._rtr(request, "无效角色 ID (需为 1..11)", "Invalid fighter ID (must be 1..11).", body)}, status=400)

        region = str(body.get("region") or "CN-East")[:24]
        rtw = max(1, min(3, int(body.get("rounds_to_win", 2))))
        delay = max(1, min(4, int(body.get("input_delay", 2))))

        self.conn.execute("UPDATE players SET favorite_fighter = ? WHERE player_id = ?", (fighter_id, pid))
        self.conn.commit()

        now_q = time.time()
        self._prune_stale_ranked_queue(now_q)
        self.ranked_queue[pid] = RankedQueueEntry(
            player_id=pid,
            nickname=p["nickname"],
            elo=p["elo"],
            fighter_id=fighter_id,
            region=region,
            rounds_to_win=rtw,
            input_delay=delay,
            yellow_card=p["yellow_card"],
            enqueued_at=now_q,
            last_heartbeat_at=now_q,
        )
        print(
            f"[YYH-MATCH] QUEUE_JOIN player={p['nickname']} fighter={fighter_id} elo={p['elo']} "
            f"region={region} delay={delay} qsize={len(self.ranked_queue)}",
            flush=True,
        )
        # Try immediate pairing without waiting for the next 0.5s tick!
        await self._run_matchmaking_pass()

        if pid in self.player_active_match:
            mid = self.player_active_match[pid]
            return web.json_response({"ok": True, "matched": True, "match": self._build_client_match_payload(mid, pid)})

        return web.json_response({
            "ok": True,
            "matched": False,
            "queue_size": len(self.ranked_queue),
            "tip": self._rtr(request, "匹配中：支持开启「训练场/人机热身」边打 AI 边等待天梯弹窗！", "Searching for opponent — match window will launch automatically when found!", body),
        })

    async def handle_ranked_cancel(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        removed = self.ranked_queue.pop(p["player_id"], None)
        print(
            f"[YYH-MATCH] QUEUE_CANCEL player={p['nickname']} was_in_queue={removed is not None} "
            f"qsize={len(self.ranked_queue)}",
            flush=True,
        )
        return web.json_response({"ok": True, "queue_size": len(self.ranked_queue)})

    def _pick_nearby_ranked_ai(
        self,
        human_id: str,
        human_elo: int,
        *,
        supported_models: set[str] | None = None,
    ) -> dict[str, Any] | None:
        """Select a calibrated per-role AI opponent near `human_elo`, gated by client-supported local models.

        Clients that do not explicitly advertise `"v35"` in `supported_ai_models` (including older
        clients without `models/v35_duel.onnx`) will NEVER be matched against `kind == "v35"` fighters.
        """
        rows = self.conn.execute("SELECT * FROM players WHERE is_ai = 1").fetchall()
        if not rows:
            return None
        allowed = {str(m).strip().lower() for m in (supported_models or {"v30", "rom_cpu"}) if str(m).strip()}
        if not allowed:
            allowed = {"v30", "rom_cpu"}

        pool: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            kind = "v30"
            raw_cfg = d.get("ai_config_json")
            if raw_cfg:
                try:
                    kind = str(json.loads(raw_cfg).get("kind") or "v30").strip().lower()
                except Exception:
                    kind = "v30"
            if kind in allowed:
                pool.append(d)
        if not pool:
            return None

        recent_rows = self.conn.execute(
            "SELECT p1_id FROM matches WHERE match_type = 'pve' AND p0_id = ? ORDER BY created_at DESC LIMIT 2",
            (human_id,),
        ).fetchall()
        recent_ais = {str(r["p1_id"]) for r in recent_rows if r["p1_id"]}

        non_recent = [a for a in pool if str(a["player_id"]) not in recent_ais]
        if len(non_recent) >= 6:
            pool = non_recent

        cands = [a for a in pool if abs(int(a["elo"]) - human_elo) <= 140]
        if len(cands) < 6:
            cands = [a for a in pool if abs(int(a["elo"]) - human_elo) <= 260]
        if len(cands) < 4:
            pool.sort(key=lambda a: abs(int(a["elo"]) - human_elo))
            cands = pool[:8]

        weights = [1.0 / (1.0 + ((int(a["elo"]) - human_elo) / 100.0) ** 2) for a in cands]
        chosen = random.choices(cands, weights=weights, k=1)[0]
        return self._get_player(str(chosen["player_id"]))

    async def handle_ranked_ai_start(self, request: web.Request) -> web.Response:
        """Instant Hybrid Ranked-PvE matchmaker: draws a calibrated per-role AI near player's ELO."""
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        self.ranked_queue.pop(pid, None)
        if pid in self.player_room:
            await self._leave_room_internal(pid)

        # If player already has an active match: auto-forfeit if >15 min stale PvE, else return existing (prevents reroll fishing!)
        if pid in self.player_active_match:
            mid = self.player_active_match[pid]
            rec_exist = self.active_matches.get(mid)
            if rec_exist and not rec_exist.get("settled"):
                if rec_exist.get("match_type") == "pve" and (time.time() - float(rec_exist.get("created_at", 0.0))) > 900.0:
                    await self._settle_pve_timeout(rec_exist)
                else:
                    return web.json_response({
                        "ok": True,
                        "matched": True,
                        "resumed": True,
                        "match": self._build_client_match_payload(mid, pid),
                    })
            else:
                self.player_active_match.pop(pid, None)

        body = await request.json()
        ver_err = self._check_min_client_version(request, body)
        if ver_err is not None:
            return ver_err
        rom_crc = str(body.get("rom_crc32") or "").strip().upper()
        rom_sha = str(body.get("rom_sha256") or "").strip().upper()
        mod_manifest = _normalize_mod_manifest(body.get("mod_manifest"))

        if rom_crc != OFFICIAL_JP_ROM_CRC32 or (rom_sha and rom_sha != OFFICIAL_JP_ROM_SHA256):
            return web.json_response({
                "ok": False,
                "code": "ranked_rom_invalid",
                "error": self._rtr(request, f"官方天梯仅支持纯净日版原版 ROM（CRC32: {OFFICIAL_JP_ROM_CRC32}），请切换原版日版 ROM。", f"Official Ranked requires the clean JP ROM (CRC32: {OFFICIAL_JP_ROM_CRC32}).", body),
            }, status=403)
        if mod_manifest:
            return web.json_response({
                "ok": False,
                "code": "ranked_mods_forbidden",
                "error": self._rtr(request, "官方天梯禁止启用角色 Mod 或地图 Mod（纯视觉 L3/L4 高清包不受影响）；Mod 对战请前往自由房。", "Official Ranked disallows Character/Stage Mods (visual L3/L4 HD Packs are allowed). Use Custom Rooms for modded play.", body),
            }, status=403)

        fighter_id = int(body.get("fighter_id", 4))
        if not (1 <= fighter_id <= 11):
            return web.json_response({"ok": False, "error": self._rtr(request, "无效角色 ID (需为 1..11)", "Invalid fighter ID (must be 1..11).", body)}, status=400)

        rtw = max(1, min(3, int(body.get("rounds_to_win", 2))))
        self.conn.execute("UPDATE players SET favorite_fighter = ? WHERE player_id = ?", (fighter_id, pid))
        self.conn.commit()

        raw_models = body.get("supported_ai_models")
        if isinstance(raw_models, list) and raw_models:
            supported_models = {str(m).strip().lower() for m in raw_models if str(m).strip()}
            supported_models.add("rom_cpu")
        else:
            # Legacy clients (<= v3.3.0 without supported_ai_models) never receive v35 opponents
            supported_models = {"v30", "rom_cpu"}

        ai_opp = self._pick_nearby_ranked_ai(pid, int(p["elo"]), supported_models=supported_models)
        if not ai_opp or not ai_opp.get("ai_config"):
            return web.json_response({
                "ok": False,
                "error": self._rtr(request, "天梯 AI 池尚未就绪，请联系管理员加载校准名单。", "Ladder AI roster is not ready yet on the server.", body),
            }, status=503)

        ai_cfg = dict(ai_opp["ai_config"])
        ai_fidx = int(ai_cfg.get("fighter_id") or ai_opp.get("favorite_fighter") or 4)
        stage = random.choice(COMPETITIVE_STAGES)
        match_id = f"rkai_{secrets.token_hex(6)}"
        session_token = secrets.token_hex(16)
        slots = [fighter_id, 0, 0, ai_fidx]
        teams = [1, 0, 0, 4]
        now = time.time()

        players = [
            {
                "seat": 0,
                "player_id": pid,
                "nickname": p["nickname"],
                "elo": int(p["elo"]),
                "is_ai": False,
                "fighter_id": fighter_id,
                "team": 1,
            },
            {
                "seat": 1,
                "player_id": ai_opp["player_id"],
                "nickname": ai_opp["nickname"],
                "elo": int(ai_opp["elo"]),
                "is_ai": True,
                "ai_config": ai_cfg,
                "fighter_id": ai_fidx,
                "team": 4,
            },
        ]

        self.conn.execute(
            "INSERT INTO matches (match_id, mode, ranked, match_type, status, p0_id, p1_id, p2_id, p3_id, "
            "slots_json, teams_json, human_seats_json, stage, rounds_to_win, session_token, created_at) "
            "VALUES (?, '1v1', 1, 'pve', 'active', ?, ?, NULL, NULL, ?, ?, '[0]', ?, ?, ?, ?)",
            (
                match_id, pid, ai_opp["player_id"],
                json.dumps(slots), json.dumps(teams), stage, rtw, session_token, now,
            ),
        )
        self.conn.commit()

        rec: dict[str, Any] = {
            "match_id": match_id,
            "mode": "1v1",
            "ranked": True,
            "match_type": "pve",
            "player_count": 2,
            "players": players,
            "slots": slots,
            "teams": teams,
            "stage": stage,
            "rounds_to_win": rtw,
            "input_delay": 0,
            "transport": "local_ai",
            "session_token": session_token,
            "room_id": None,
            "mod_manifest": [],
            "ai_opponent": {
                "player_id": ai_opp["player_id"],
                "nickname": ai_opp["nickname"],
                "elo": int(ai_opp["elo"]),
                "tier": ai_opp["tier"],
                "tier_badge": ai_opp.get("tier_badge", ""),
                "ai_config": ai_cfg,
            },
            "reports": {},
            "created_at": now,
            "settled": False,
            "settlement": None,
        }
        self.active_matches[match_id] = rec
        self.player_active_match[pid] = match_id

        payload = self._build_client_match_payload(match_id, pid)
        return web.json_response({"ok": True, "matched": True, "match": payload})

    async def handle_ranked_status(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        if pid in self.player_active_match:
            mid = self.player_active_match[pid]
            return web.json_response({"ok": True, "queued": False, "matched": True, "match": self._build_client_match_payload(mid, pid)})
        ent = self.ranked_queue.get(pid)
        if ent is not None:
            ent.last_heartbeat_at = time.time()
        return web.json_response({
            "ok": True,
            "queued": ent is not None,
            "matched": False,
            "wait_sec": round(time.time() - ent.enqueued_at, 1) if ent else 0.0,
            "queue_size": len(self.ranked_queue),
        })

    def _prune_stale_ranked_queue(self, now: float | None = None) -> int:
        """Evict ghost/offline players from ranked queue if their client stopped polling."""
        if not self.ranked_queue:
            return 0
        t = time.time() if now is None else now
        stale_ids = [
            pid for pid, ent in self.ranked_queue.items()
            if (t - ent.last_heartbeat_at) > QUEUE_HEARTBEAT_TTL_SEC
        ]
        for pid in stale_ids:
            ent = self.ranked_queue.pop(pid, None)
            if ent is not None:
                print(
                    f"[YYH-MATCH] QUEUE_EVICT_STALE player={ent.nickname} "
                    f"silent={round(t - ent.last_heartbeat_at, 1)}s waited={round(t - ent.enqueued_at, 1)}s",
                    flush=True,
                )
        return len(stale_ids)

    async def _run_matchmaking_pass(self) -> None:
        now = time.time()
        self._prune_stale_ranked_queue(now)
        if len(self.ranked_queue) < 2:
            return
        entries = sorted(self.ranked_queue.values(), key=lambda e: e.enqueued_at)
        matched_ids: set[str] = set()

        for i, a in enumerate(entries):
            if a.player_id in matched_ids:
                continue
            wait_a = now - a.enqueued_at
            max_diff_a = min(600, 120 + int(wait_a * 15))
            best_b: RankedQueueEntry | None = None
            best_cost = 1e9

            for b in entries[i + 1:]:
                if b.player_id in matched_ids:
                    continue
                wait_b = now - b.enqueued_at
                max_diff = max(max_diff_a, min(600, 120 + int(wait_b * 15)))
                elo_diff = abs(a.elo - b.elo)
                if elo_diff > max_diff:
                    continue
                # Prefer same region for first 15 seconds; prefer matching yellow-card players together initially
                region_pen = 0.0 if a.region == b.region else (9999.0 if min(wait_a, wait_b) < 12.0 else 80.0)
                yc_pen = 0.0 if a.yellow_card == b.yellow_card else (9999.0 if min(wait_a, wait_b) < 20.0 else 120.0)
                cost = float(elo_diff) + region_pen + yc_pen
                if cost < best_cost:
                    best_cost = cost
                    best_b = b

            if best_b is not None and best_cost < 5000.0:
                matched_ids.add(a.player_id)
                matched_ids.add(best_b.player_id)
                self.ranked_queue.pop(a.player_id, None)
                self.ranked_queue.pop(best_b.player_id, None)

                stage = random.choice(COMPETITIVE_STAGES)
                delay = max(a.input_delay, best_b.input_delay)
                rtw = min(a.rounds_to_win, best_b.rounds_to_win)
                match_rec = self._create_match_record(
                    mode="1v1",
                    ranked=True,
                    players=[
                        {"seat": 0, "player_id": a.player_id, "nickname": a.nickname, "fighter_id": a.fighter_id, "team": 1},
                        {"seat": 1, "player_id": best_b.player_id, "nickname": best_b.nickname, "fighter_id": best_b.fighter_id, "team": 4},
                    ],
                    stage=stage,
                    rounds_to_win=rtw,
                    input_delay=delay,
                    transport="relay",
                    room_id=None,
                    mod_manifest=[],
                )
                print(
                    f"[YYH-MATCH] MATCHED match={match_rec['match_id']} tok={match_rec['session_token'][:8]} "
                    f"P0={a.nickname}(f={a.fighter_id},wait={round(now-a.enqueued_at,1)}s,hb={round(now-a.last_heartbeat_at,1)}s) "
                    f"vs P1={best_b.nickname}(f={best_b.fighter_id},wait={round(now-best_b.enqueued_at,1)}s) stage={stage} delay={delay}",
                    flush=True,
                )
                await self._push_to_player(a.player_id, "ranked_matched", self._build_client_match_payload(match_rec["match_id"], a.player_id))
                await self._push_to_player(best_b.player_id, "ranked_matched", self._build_client_match_payload(match_rec["match_id"], best_b.player_id))

    # ---- Match Lifecycle & Zero-ROM Dual-Client Settlement ------------------
    def _create_match_record(
        self,
        *,
        mode: str,
        ranked: bool,
        players: list[dict[str, Any]],
        stage: int,
        rounds_to_win: int,
        input_delay: int,
        transport: str,
        room_id: str | None,
        mod_manifest: list[dict[str, str]],
        rom_cpu_mask: int = 0,
        rom_cpu_diff: int = -1,
        neural_ai_seats: list[dict[str, Any]] | None = None,
        ai_driver_id: str = "",
        char_mods_plan: list[dict[str, Any]] | None = None,
        used_vanilla_slots: list[int] | None = None,
        stage_mod: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        match_id = f"{'rk' if ranked else 'rm'}_{secrets.token_hex(6)}"
        session_token = secrets.token_hex(16)
        pcnt = 2 if mode == "1v1" else 4

        if pcnt == 2:
            slots = [players[0]["fighter_id"], 0, 0, players[1]["fighter_id"]]
            teams = [1, 0, 0, 4]
        else:
            slots = [players[i]["fighter_id"] for i in range(4)]
            teams = [players[i]["team"] for i in range(4)]

        # Register session with Async UDP Relay immediately when networked!
        if transport != "local_ai":
            self.relay.register_session(session_token, match_id, player_count=pcnt)

        now = time.time()
        pids = [p["player_id"] for p in players] + [None] * (4 - len(players))
        mtype = "pvp" if ranked else "room"
        human_seats = [int(p["seat"]) for p in players if not p.get("is_ai")]
        self.conn.execute(
            "INSERT INTO matches (match_id, mode, ranked, match_type, status, p0_id, p1_id, p2_id, p3_id, "
            "slots_json, teams_json, human_seats_json, stage, rounds_to_win, session_token, created_at) "
            "VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                match_id, mode, 1 if ranked else 0, mtype, pids[0], pids[1], pids[2], pids[3],
                json.dumps(slots), json.dumps(teams), json.dumps(human_seats), stage, rounds_to_win, session_token, now,
            ),
        )
        self.conn.commit()

        rec: dict[str, Any] = {
            "match_id": match_id,
            "mode": mode,
            "ranked": ranked,
            "match_type": mtype,
            "player_count": pcnt,
            "players": players,
            "slots": slots,
            "teams": teams,
            "stage": stage,
            "rounds_to_win": rounds_to_win,
            "input_delay": input_delay,
            "transport": transport,
            "session_token": session_token,
            "room_id": room_id,
            "mod_manifest": mod_manifest,
            "rom_cpu_mask": int(rom_cpu_mask),
            "rom_cpu_diff": int(rom_cpu_diff),
            "neural_ai_seats": list(neural_ai_seats or []),
            "ai_driver_id": str(ai_driver_id or ""),
            "char_mods_plan": list(char_mods_plan or []),
            "used_vanilla_slots": list(used_vanilla_slots or []),
            "stage_mod": dict(stage_mod) if isinstance(stage_mod, dict) else None,
            "reports": {},  # player_id -> report dict
            "created_at": now,
            "settled": False,
            "settlement": None,
            "public_summary": {
                "match_id": match_id,
                "mode": mode,
                "ranked": ranked,
                "players": players,
                "slots": slots,
                "teams": teams,
                "stage": stage,
                "stage_mod": dict(stage_mod) if isinstance(stage_mod, dict) else None,
                "char_mods_plan": list(char_mods_plan or []),
                "rounds_to_win": rounds_to_win,
                "relay_host": self.public_relay_host,
                "relay_port": self.udp_port,
            },
        }
        self.active_matches[match_id] = rec
        for pl in players:
            if not pl.get("is_ai") and pl.get("player_id"):
                self.player_active_match[pl["player_id"]] = match_id
        return rec

    def _build_client_match_payload(self, match_id: str, player_id: str) -> dict[str, Any] | None:
        rec = self.active_matches.get(match_id)
        if not rec:
            return None
        local_seat = -1  # default spectator
        for pl in rec["players"]:
            if not pl.get("is_ai") and pl["player_id"] == player_id:
                local_seat = pl["seat"]
                break
        is_ai_driver = bool(rec.get("ai_driver_id") and rec["ai_driver_id"] == player_id)
        local_ai_mask = 0
        if is_ai_driver:
            for a_ent in rec.get("neural_ai_seats") or []:
                local_ai_mask |= (1 << int(a_ent["seat"]))
        return {
            "match_id": rec["match_id"],
            "mode": rec["mode"],
            "ranked": rec["ranked"],
            "match_type": rec.get("match_type", "pvp" if rec["ranked"] else "room"),
            "player_count": rec["player_count"],
            "local_seat": local_seat,
            "players": rec["players"],
            "slots": rec["slots"],
            "teams": rec["teams"],
            "stage": rec["stage"],
            "rounds_to_win": rec["rounds_to_win"],
            "input_delay": rec["input_delay"],
            "max_rollback": 1 if rec["transport"] == "local_ai" else 10,
            "transport": rec["transport"],
            "session_token": rec["session_token"],
            "relay_host": self.public_relay_host,
            "relay_port": self.udp_port,
            "mod_manifest": rec["mod_manifest"],
            "rom_cpu_mask": int(rec.get("rom_cpu_mask", 0)),
            "rom_cpu_diff": int(rec.get("rom_cpu_diff", -1)),
            "local_ai_mask": local_ai_mask,
            "neural_ai_seats": list(rec.get("neural_ai_seats") or []) if is_ai_driver else [],
            "char_mods_plan": list(rec.get("char_mods_plan") or []),
            "used_vanilla_slots": list(rec.get("used_vanilla_slots") or []),
            "stage_mod": rec.get("stage_mod"),
            "ai_opponent": rec.get("ai_opponent"),
            "created_at": rec.get("created_at", 0.0),
            "age_sec": round(max(0.0, time.time() - float(rec.get("created_at", time.time()))), 1),
            "settled": rec["settled"],
            "settlement": rec["settlement"],
        }

    async def handle_match_report(self, request: web.Request) -> web.Response:
        p = self._auth_player(request)
        if not p:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
        pid = p["player_id"]
        body = await request.json()
        match_id = str(body.get("match_id") or "").strip()
        rec = self.active_matches.get(match_id)
        if not rec:
            row = self.conn.execute("SELECT * FROM matches WHERE match_id = ?", (match_id,)).fetchone()
            if row and row["status"] != "active":
                return web.json_response({"ok": True, "settled": True, "status": row["status"]})
            return web.json_response({"ok": False, "error": "Match not found"}, status=404)

        seat_map = {pl["player_id"]: pl["seat"] for pl in rec["players"] if not pl.get("is_ai") and pl.get("player_id")}
        is_ai_driver = bool(rec.get("ai_driver_id") == pid)
        if pid not in seat_map and not is_ai_driver:
            return web.json_response({"ok": False, "error": "You are not a player in this match"}, status=403)

        report = dict(body.get("report") or body)
        report["submitted_by"] = pid
        report["submitted_at"] = time.time()
        seat = seat_map.get(pid, -1)
        was_settled = bool(rec.get("settled"))
        rec["reports"][pid] = report
        print(
            f"[YYH-MATCH] REPORT match={match_id} seat={seat} player={p['nickname']} "
            f"status={report.get('status')} pk={report.get('packets_sent')}/{report.get('packets_recv')} "
            f"cf={report.get('confirmed_frames')} rtt={report.get('avg_rtt_ms')} already_settled={was_settled}",
            flush=True,
        )
        # Preserve late peer report in SQLite even if match already settled (e.g. handshake_timeout) for forensics
        if was_settled and seat in (0, 1):
            col = "p0_report_json" if seat == 0 else "p1_report_json"
            self.conn.execute(
                f"UPDATE matches SET {col} = ? WHERE match_id = ? AND {col} IS NULL",
                (json.dumps(report), match_id),
            )
            self.conn.commit()
            return web.json_response({"ok": True, "settled": True, "settlement": rec["settlement"]})

        # Ranked-PvE: single human client reports directly -> settle immediately with human-only anti-cheat + Anti-SL!
        if rec.get("match_type") == "pve":
            if not rec["settled"]:
                settlement = await self._settle_pve_match(rec, report)
            else:
                settlement = rec["settlement"]
            return web.json_response({"ok": True, "settled": True, "settlement": settlement})

        claim_dc = bool(body.get("claim_disconnect", False))
        rep_st = str(report.get("status") or "")
        expected_reporters = max(1, len(seat_map)) if not rec["ranked"] else 2
        should_settle = (
            len(rec["reports"]) >= expected_reporters
            or rep_st == "handshake_timeout"
            or (not rec["ranked"] and rep_st in ("aborted", "disconnect"))
            or (claim_dc and rep_st == "disconnect")
        )

        if not rec["settled"] and should_settle:
            settlement = await self._settle_match(rec, force_disconnect_adjudication=True)
            return web.json_response({"ok": True, "settled": True, "settlement": settlement})

        return web.json_response({"ok": True, "settled": rec["settled"], "waiting_for_peer": True, "settlement": rec["settlement"]})

    async def _settle_pve_timeout(self, rec: dict[str, Any]) -> dict[str, Any]:
        if rec["settled"]:
            return rec["settlement"]
        p0 = rec["players"][0]
        p1 = rec["players"][1]
        settlement = self._apply_pve_timeout_forfeit_db(rec["match_id"], p0["player_id"], p1["player_id"])
        settlement["players_after"] = {
            p0["player_id"]: self._get_player(p0["player_id"]),
            p1["player_id"]: self._get_player(p1["player_id"]),
        }
        rec["settled"] = True
        rec["settlement"] = settlement
        if self.player_active_match.get(p0["player_id"]) == rec["match_id"]:
            self.player_active_match.pop(p0["player_id"], None)
        self.active_matches.pop(rec["match_id"], None)
        await self._push_to_player(p0["player_id"], "match_settled", settlement)
        return settlement

    async def _settle_pve_match(self, rec: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        lock = rec.setdefault("_settle_lock", asyncio.Lock())
        async with lock:
            return await self._settle_pve_match_locked(rec, report)

    async def _settle_pve_match_locked(self, rec: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
        if rec["settled"]:
            return rec["settlement"]

        p0 = rec["players"][0]  # Human (seat 0, team 1)
        p1 = rec["players"][1]  # Calibrated AI (seat 1, team 4)
        p0_db = self._get_player(p0["player_id"])
        p1_db = self._get_player(p1["player_id"])
        elo_before = {
            p0["player_id"]: int(p0_db["elo"]) if p0_db else 1200,
            p1["player_id"]: int(p1_db["elo"]) if p1_db else 1000,
        }

        rep_status = str(report.get("status") or "aborted")
        w_rep = int(report.get("winner_team") or 0)
        confirmed_frames = int(report.get("confirmed_frames") or 0)
        frame0_hash = str(report.get("frame0_hash") or "")
        final_hash = str(report.get("final_wram_hash") or "")
        rounds_won = report.get("rounds_won") or {}
        checkpoints = report.get("checkpoints") or []
        round_start_frames = report.get("round_start_frames") or [0]
        in_hex = str(report.get("input_log_hex") or "")

        audit_res: dict[str, Any] = {"ok": True, "suspicious": False, "risk_score": 0, "flags": [], "per_seat": {}}
        input_gz_b64 = ""
        if in_hex:
            # Audit seat 0 (HUMAN) ONLY — offloaded off the asyncio event loop so UDP Relay never stutters!
            audit_res, input_gz_b64 = await asyncio.to_thread(
                _audit_and_compress_input_log, in_hex, 2, audit_seats=[0]
            )

        status = "void"
        winner_team = 0
        reason = ""
        elo_d0 = 0
        elo_d1 = 0
        dc0 = 0

        if rep_status == "completed" and w_rep in (1, 4):
            if confirmed_frames < 120 or len(in_hex) < 120 * 8:
                status = "void"
                reason = "insufficient_frame_evidence"
            elif audit_res.get("suspicious") and w_rep == 1:
                # Human ran a 4-frame bot or 1-frame turbo macro to farm Ranked AI -> block ELO gain!
                status = "void_anticheat"
                reason = "human_seat_anticheat_flagged"
            else:
                status = "completed"
                winner_team = w_rep
                reason = "pve_completed"
        elif rep_status in ("aborted", "disconnect", "handshake_timeout"):
            # Anti-SL Forfeit: quitting mid-match counts as a loss so players cannot dodge losing games!
            status = "pve_forfeit"
            winner_team = 4
            reason = "anti_sl_aborted_forfeit"
            dc0 = 1
        else:
            status = "void"
            reason = f"pve_unhandled_status:{rep_status}"

        now = time.time()
        if p0_db and p1_db and status in ("completed", "pve_forfeit") and winner_team in (1, 4):
            h_score = 1.0 if winner_team == 1 else 0.0
            recent_cnt = self._recent_pair_ranked_count(p0["player_id"], p1["player_id"])
            anchor = int(p1_db.get("anchor_elo") or p1_db["elo"])
            elo_d0, elo_d1 = compute_pve_elo_update(
                p0_db["elo"], p1_db["elo"], anchor, h_score,
                human_games=p0_db["games_played"],
                recent_pair_matches=recent_cnt,
            )
            new_elo0 = max(100, p0_db["elo"] + elo_d0)
            new_elo1 = max(100, p1_db["elo"] + elo_d1)
            w0_inc, l0_inc = (1, 0) if winner_team == 1 else (0, 1)
            w1_inc, l1_inc = (0, 1) if winner_team == 1 else (1, 0)
            st0 = (p0_db["streak"] + 1) if winner_team == 1 else 0
            st1 = (p1_db["streak"] + 1) if winner_team == 4 else 0
            yc0 = 1 if (p0_db["disconnects"] + dc0 >= 5) else int(p0_db["yellow_card"])

            self.conn.execute(
                "UPDATE players SET elo=?, wins=wins+?, losses=losses+?, pve_wins=pve_wins+?, pve_losses=pve_losses+?, "
                "streak=?, disconnects=disconnects+?, yellow_card=? WHERE player_id=?",
                (new_elo0, w0_inc, l0_inc, w0_inc, l0_inc, st0, dc0, yc0, p0["player_id"]),
            )
            self.conn.execute(
                "UPDATE players SET elo=?, wins=wins+?, losses=losses+?, pve_wins=pve_wins+?, pve_losses=pve_losses+?, "
                "streak=?, last_seen=? WHERE player_id=?",
                (new_elo1, w1_inc, l1_inc, w1_inc, l1_inc, st1, now, p1["player_id"]),
            )

        p0_after = self._get_player(p0["player_id"])
        p1_after = self._get_player(p1["player_id"])
        elo_after = {
            p0["player_id"]: int(p0_after["elo"]) if p0_after else elo_before[p0["player_id"]],
            p1["player_id"]: int(p1_after["elo"]) if p1_after else elo_before[p1["player_id"]],
        }

        # Archive human-vs-AI replay on server disk off the event loop!
        replay_rel = ""
        if in_hex and (status == "completed" or (status == "pve_forfeit" and confirmed_frames >= 300)):
            replay_rel = await asyncio.to_thread(
                self._save_training_replay,
                rec=rec,
                status=status,
                reason=reason,
                winner_team=winner_team,
                rounds_won=rounds_won,
                frame0_hash=frame0_hash,
                final_wram_hash=final_hash,
                checkpoints=checkpoints,
                round_start_frames=round_start_frames,
                confirmed_frames=confirmed_frames,
                audit_res=audit_res,
                input_log_hex=in_hex,
                elo_before=elo_before,
                elo_after=elo_after,
                elo_delta={p0["player_id"]: elo_d0, p1["player_id"]: elo_d1},
            )

        self.conn.execute(
            "UPDATE matches SET status=?, winner_team=?, rounds_json=?, frame0_hash=?, final_wram_hash=?, "
            "p0_report_json=?, audit_json=?, input_log_gz_b64=?, replay_path=?, elo_delta_p0=?, elo_delta_p1=?, settled_at=? "
            "WHERE match_id=?",
            (
                status, winner_team, json.dumps(rounds_won), frame0_hash, final_hash,
                json.dumps(report), json.dumps(audit_res),
                input_gz_b64 or None, replay_rel,
                elo_d0, elo_d1, now, rec["match_id"],
            ),
        )
        self.conn.commit()

        settlement = {
            "match_id": rec["match_id"],
            "ranked": True,
            "match_type": "pve",
            "status": status,
            "reason": reason,
            "winner_team": winner_team,
            "rounds_won": rounds_won,
            "frame0_hash": frame0_hash,
            "final_wram_hash": final_hash,
            "replay_saved": bool(replay_rel),
            "elo_delta": {p0["player_id"]: elo_d0, p1["player_id"]: elo_d1},
            "players_after": {
                p0["player_id"]: p0_after,
                p1["player_id"]: p1_after,
            },
            "anti_cheat_audit": audit_res,
        }
        rec["settled"] = True
        rec["settlement"] = settlement
        if self.player_active_match.get(p0["player_id"]) == rec["match_id"]:
            self.player_active_match.pop(p0["player_id"], None)
        await self._push_to_player(p0["player_id"], "match_settled", settlement)
        return settlement

    async def _settle_match(self, rec: dict[str, Any], *, force_disconnect_adjudication: bool = False) -> dict[str, Any]:
        lock = rec.setdefault("_settle_lock", asyncio.Lock())
        async with lock:
            return await self._settle_match_locked(rec, force_disconnect_adjudication=force_disconnect_adjudication)

    async def _settle_match_locked(self, rec: dict[str, Any], *, force_disconnect_adjudication: bool = False) -> dict[str, Any]:
        if rec["settled"]:
            return rec["settlement"]

        p0 = rec["players"][0]
        p1 = rec["players"][1]
        r0 = rec["reports"].get(p0["player_id"])
        r1 = rec["reports"].get(p1["player_id"])
        relay_live = self.relay.get_session_liveness(rec["session_token"])

        status = "void"
        winner_team = 0
        elo_d0 = 0
        elo_d1 = 0
        final_hash = ""
        frame0_hash = ""
        rounds_won: dict[str, int] = {}
        audit_res: dict[str, Any] = {"ok": True, "suspicious": False, "risk_score": 0, "flags": []}
        input_gz_b64 = ""
        reason = ""

        # Flexible Casual Room Settlement (supports 1..4 humans + 0..3 AIs, 1v1/2v2/1v3/FFA, team IDs 1..4!)
        if not rec["ranked"]:
            all_reps = list(rec["reports"].values())
            if len(all_reps) >= 2:
                base_r = all_reps[0]
                frame0_hash = str(base_r.get("frame0_hash") or "")
                h_base = str(base_r.get("final_wram_hash") or "")
                cp_base = base_r.get("checkpoints") or []
                statuses = [str(r.get("status") or "") for r in all_reps]
                if any(r.get("desync_detected") or str(r.get("status") or "") == "desync" for r in all_reps):
                    status = "desync"
                    reason = "client_reported_desync"
                elif any(str(r.get("frame0_hash") or "") != frame0_hash for r in all_reps[1:]):
                    status = "desync"
                    reason = "frame0_hash_mismatch"
                elif all(s == "completed" for s in statuses):
                    ws = [int(r.get("winner_team") or 0) for r in all_reps]
                    if len(set(ws)) == 1 and ws[0] in (1, 2, 3, 4) and all(str(r.get("final_wram_hash") or "") == h_base for r in all_reps[1:]) and all((r.get("checkpoints") or []) == cp_base for r in all_reps[1:]):
                        status = "completed"
                        winner_team = ws[0]
                        final_hash = h_base
                        rounds_won = base_r.get("rounds_won") or {}
                        reason = "mutual_wram_consensus"
                    else:
                        status = "desync"
                        reason = "consensus_mismatch"
                elif all(s == "max_frames" for s in statuses) and all(str(r.get("final_wram_hash") or "") == h_base for r in all_reps[1:]):
                    status = "completed"
                    winner_team = 0
                    final_hash = h_base
                    reason = "mutual_max_frames_sync"
                elif any(s in ("aborted", "disconnect") for s in statuses):
                    status = "aborted"
                    reason = "room_match_aborted"
                else:
                    status = "void"
                    reason = f"unmatched_statuses:{'/'.join(statuses)}"
            elif len(all_reps) == 1:
                rep = all_reps[0]
                rep_st = str(rep.get("status") or "")
                frame0_hash = str(rep.get("frame0_hash") or "")
                final_hash = str(rep.get("final_wram_hash") or "")
                rounds_won = rep.get("rounds_won") or {}
                if rep_st == "completed":
                    status = "completed"
                    winner_team = int(rep.get("winner_team") or 0)
                    reason = "room_single_reporter_completed"
                elif rep_st == "max_frames":
                    status = "completed"
                    winner_team = 0
                    reason = "room_single_reporter_max_frames"
                elif rep_st == "handshake_timeout":
                    status = "handshake_timeout"
                    reason = "peer_handshake_timeout"
                elif rep_st in ("aborted", "disconnect"):
                    status = "aborted"
                    reason = "room_match_aborted"
                elif rep_st == "desync" or rep.get("desync_detected"):
                    status = "desync"
                    reason = "client_reported_desync"
                else:
                    status = "void"
                    reason = f"room_status:{rep_st}"
            else:
                status = "void"
                reason = "room_match_expired"

            src_rep_room = all_reps[0] if all_reps else {}
            in_hex_room = str(src_rep_room.get("input_log_hex") or "")
            if in_hex_room:
                human_seat_idxs = [int(pl["seat"]) for pl in rec["players"] if not pl.get("is_ai")]
                audit_res, input_gz_b64 = await asyncio.to_thread(
                    _audit_and_compress_input_log, in_hex_room, rec["player_count"],
                    audit_seats=human_seat_idxs if human_seat_idxs else None,
                )

        # Case 1 (Ranked PvP): Dual-client reports both present -> Zero-ROM Mutual Consensus Verification!
        elif r0 and r1:
            frame0_hash = str(r0.get("frame0_hash") or "")
            h0 = str(r0.get("final_wram_hash") or "")
            h1 = str(r1.get("final_wram_hash") or "")
            s0 = str(r0.get("status") or "")
            s1 = str(r1.get("status") or "")
            cp0 = r0.get("checkpoints") or []
            cp1 = r1.get("checkpoints") or []

            if r0.get("desync_detected") or r1.get("desync_detected") or s0 == "desync" or s1 == "desync":
                status = "desync"
                reason = "client_reported_desync"
            elif frame0_hash != str(r1.get("frame0_hash") or ""):
                status = "desync"
                reason = "frame0_hash_mismatch"
            elif s0 == "completed" and s1 == "completed":
                w0 = int(r0.get("winner_team") or 0)
                w1 = int(r1.get("winner_team") or 0)
                if w0 == w1 and w0 in (1, 4) and h0 == h1 and cp0 == cp1:
                    status = "completed"
                    winner_team = w0
                    final_hash = h0
                    rounds_won = r0.get("rounds_won") or {}
                    reason = "mutual_wram_consensus"
                else:
                    status = "desync"
                    reason = "consensus_mismatch"
            elif s0 == "max_frames" and s1 == "max_frames" and h0 == h1:
                status = "completed"
                winner_team = 0
                final_hash = h0
                reason = "mutual_max_frames_sync"
            elif (s0 == "aborted" and s1 in ("disconnect", "completed")) or (s1 == "aborted" and s0 in ("disconnect", "completed")):
                status = "disconnect_forfeit"
                winner_team = 4 if s0 == "aborted" else 1
                reason = "peer_aborted_forfeit"
            elif s0 == "aborted" and s1 == "aborted":
                seats_live = relay_live.get("seats") or {}
                l0 = seats_live.get("0") or {}
                l1 = seats_live.get("1") or {}
                cf0 = int(r0.get("confirmed_frames") or 0)
                cf1 = int(r1.get("confirmed_frames") or 0)
                st0 = int(r0.get("stall_frames") or 0)
                st1 = int(r1.get("stall_frames") or 0)
                t0 = float(r0.get("submitted_at") or 0.0)
                t1 = float(r1.get("submitted_at") or 0.0)
                last0 = float(l0.get("last_seen") or 0.0)
                last1 = float(l1.get("last_seen") or 0.0)
                pk0 = int(l0.get("packets_in") or 0)
                pk1 = int(l1.get("packets_in") or 0)
                if max(cf0, cf1) >= 30:
                    p0_quit_first = (
                        (last1 - last0 >= 1.5 and pk1 > pk0)
                        or (t1 - t0 >= 2.0 and st1 >= max(100, st0 * 3 + 100))
                        or (bool(l0.get("saw_bye")) and not bool(l1.get("saw_bye")) and last1 - last0 >= 1.0)
                    )
                    p1_quit_first = (
                        (last0 - last1 >= 1.5 and pk0 > pk1)
                        or (t0 - t1 >= 2.0 and st0 >= max(100, st1 * 3 + 100))
                        or (bool(l1.get("saw_bye")) and not bool(l0.get("saw_bye")) and last0 - last1 >= 1.0)
                    )
                    if p0_quit_first and not p1_quit_first:
                        status = "disconnect_forfeit"
                        winner_team = 4
                        reason = "early_abort_forfeit"
                    elif p1_quit_first and not p0_quit_first:
                        status = "disconnect_forfeit"
                        winner_team = 1
                        reason = "early_abort_forfeit"
                    else:
                        status = "void"
                        reason = "mutual_aborted_simultaneous"
                else:
                    status = "void"
                    reason = "unmatched_statuses:aborted/aborted"
            else:
                status = "void"
                reason = f"unmatched_statuses:{s0}/{s1}"

            in_hex = str(r0.get("input_log_hex") or r1.get("input_log_hex") or "")
            if in_hex:
                audit_res, input_gz_b64 = await asyncio.to_thread(
                    _audit_and_compress_input_log, in_hex, rec["player_count"]
                )

        # Case 2 (Ranked PvP): Single-client Handshake Timeout / Disconnect Claim
        elif force_disconnect_adjudication and (r0 or r1):
            reporter_seat = 0 if r0 else 1
            other_seat = 1 - reporter_seat
            rep = r0 if r0 else r1
            rep_st = str(rep.get("status") or "")
            if rep_st == "handshake_timeout":
                status = "handshake_timeout"
                reason = "peer_handshake_timeout"
            elif rep_st == "aborted":
                seats_live = relay_live.get("seats") or {}
                rep_live = seats_live.get(str(reporter_seat)) or {}
                oth_live = seats_live.get(str(other_seat)) or {}
                cf_rep = int(rep.get("confirmed_frames") or 0)
                oth_pkts = int(oth_live.get("packets_in", 0))
                rep_last = float(rep_live.get("last_seen", 0.0))
                oth_last = float(oth_live.get("last_seen", 0.0))
                if cf_rep >= 30 and oth_pkts > 0 and (oth_last >= rep_last - 0.5):
                    status = "disconnect_forfeit"
                    winner_team = 4 if reporter_seat == 0 else 1
                    reason = "self_reported_abort_forfeit"
                    frame0_hash = str(rep.get("frame0_hash") or "")
                    in_hex = str(rep.get("input_log_hex") or "")
                    if in_hex:
                        audit_res, input_gz_b64 = await asyncio.to_thread(
                            _audit_and_compress_input_log, in_hex, rec["player_count"]
                        )
                else:
                    status = "void"
                    reason = "single_abort_insufficient_evidence"
            else:
                seats_live = relay_live.get("seats") or {}
                rep_live = seats_live.get(str(reporter_seat)) or {}
                oth_live = seats_live.get(str(other_seat)) or {}

                rep_pkts = int(rep_live.get("packets_in", 0))
                oth_pkts = int(oth_live.get("packets_in", 0))
                rep_last = float(rep_live.get("last_seen", 0.0))
                oth_last = float(oth_live.get("last_seen", 0.0))

                # Reporter stayed active on relay noticeably longer than silent peer -> forfeit!
                if rep_pkts > 0 and (oth_pkts == 0 or rep_last - oth_last >= 1.5 or oth_live.get("saw_bye")):
                    status = "disconnect_forfeit"
                    winner_team = 1 if reporter_seat == 0 else 4
                    reason = "relay_liveness_adjudicated_forfeit"
                    in_hex = str(rep.get("input_log_hex") or "")
                    if in_hex:
                        audit_res, input_gz_b64 = await asyncio.to_thread(
                            _audit_and_compress_input_log, in_hex, rec["player_count"]
                        )
                else:
                    status = "void"
                    reason = "insufficient_relay_liveness_evidence"

        # Apply DB Stats & Ranked Elo Updates Atomically
        now = time.time()
        p0_db = self._get_player(p0["player_id"]) if not p0.get("is_ai") else None
        p1_db = self._get_player(p1["player_id"]) if not p1.get("is_ai") else None
        elo_before = {
            p0["player_id"]: int(p0_db["elo"]) if p0_db else 1200,
            p1["player_id"]: int(p1_db["elo"]) if p1_db else 1200,
        }

        if status == "desync" and rec["ranked"]:
            self.conn.execute("UPDATE players SET desyncs = desyncs + 1 WHERE player_id IN (?, ?)", (p0["player_id"], p1["player_id"]))
        elif rec["ranked"] and p0_db and p1_db and status in ("completed", "disconnect_forfeit") and winner_team in (1, 4):
            score0 = 1.0 if winner_team == 1 else 0.0
            recent_cnt = self._recent_pair_ranked_count(p0["player_id"], p1["player_id"])
            elo_d0, elo_d1 = compute_elo_update(
                p0_db["elo"], p1_db["elo"], score0,
                games_a=p0_db["games_played"], games_b=p1_db["games_played"],
                recent_pair_matches=recent_cnt,
            )
            new_elo0 = max(100, p0_db["elo"] + elo_d0)
            new_elo1 = max(100, p1_db["elo"] + elo_d1)
            w0_inc, l0_inc = (1, 0) if winner_team == 1 else (0, 1)
            w1_inc, l1_inc = (0, 1) if winner_team == 1 else (1, 0)
            st0 = (p0_db["streak"] + 1) if winner_team == 1 else 0
            st1 = (p1_db["streak"] + 1) if winner_team == 4 else 0

            dc0 = 1 if (status == "disconnect_forfeit" and winner_team == 4) else 0
            dc1 = 1 if (status == "disconnect_forfeit" and winner_team == 1) else 0
            yc0 = 1 if (p0_db["disconnects"] + dc0 >= 3) else int(p0_db["yellow_card"])
            yc1 = 1 if (p1_db["disconnects"] + dc1 >= 3) else int(p1_db["yellow_card"])

            self.conn.execute(
                "UPDATE players SET elo=?, wins=wins+?, losses=losses+?, pvp_wins=pvp_wins+?, pvp_losses=pvp_losses+?, "
                "streak=?, disconnects=disconnects+?, yellow_card=? WHERE player_id=?",
                (new_elo0, w0_inc, l0_inc, w0_inc, l0_inc, st0, dc0, yc0, p0["player_id"]),
            )
            self.conn.execute(
                "UPDATE players SET elo=?, wins=wins+?, losses=losses+?, pvp_wins=pvp_wins+?, pvp_losses=pvp_losses+?, "
                "streak=?, disconnects=disconnects+?, yellow_card=? WHERE player_id=?",
                (new_elo1, w1_inc, l1_inc, w1_inc, l1_inc, st1, dc1, yc1, p1["player_id"]),
            )

        p0_after = self._get_player(p0["player_id"]) if not p0.get("is_ai") else None
        p1_after = self._get_player(p1["player_id"]) if not p1.get("is_ai") else None
        elo_after = {
            p0["player_id"]: int(p0_after["elo"]) if p0_after else elo_before[p0["player_id"]],
            p1["player_id"]: int(p1_after["elo"]) if p1_after else elo_before[p1["player_id"]],
        }

        # Archive PvP & Vanilla Room match replay on disk off the event loop!
        any_rep = next(iter(rec["reports"].values()), {})
        src_rep = r0 or r1 or any_rep or {}
        in_hex_final = str((r0 or {}).get("input_log_hex") or (r1 or {}).get("input_log_hex") or any_rep.get("input_log_hex") or "")
        replay_rel = ""
        if in_hex_final and status in ("completed", "disconnect_forfeit"):
            replay_rel = await asyncio.to_thread(
                self._save_training_replay,
                rec=rec,
                status=status,
                reason=reason,
                winner_team=winner_team,
                rounds_won=rounds_won,
                frame0_hash=frame0_hash,
                final_wram_hash=final_hash,
                checkpoints=src_rep.get("checkpoints") or [],
                round_start_frames=src_rep.get("round_start_frames") or [0],
                confirmed_frames=int(src_rep.get("confirmed_frames") or 0),
                audit_res=audit_res,
                input_log_hex=in_hex_final,
                elo_before=elo_before,
                elo_after=elo_after,
                elo_delta={p0["player_id"]: elo_d0, p1["player_id"]: elo_d1},
            )

        self.conn.execute(
            "UPDATE matches SET status=?, winner_team=?, rounds_json=?, frame0_hash=?, final_wram_hash=?, "
            "p0_report_json=?, p1_report_json=?, audit_json=?, input_log_gz_b64=?, replay_path=?, elo_delta_p0=?, elo_delta_p1=?, settled_at=? "
            "WHERE match_id=?",
            (
                status, winner_team, json.dumps(rounds_won), frame0_hash, final_hash,
                json.dumps(r0) if r0 else None,
                json.dumps(r1) if r1 else None,
                json.dumps(audit_res),
                input_gz_b64 or None,
                replay_rel,
                elo_d0, elo_d1, now, rec["match_id"],
            ),
        )
        self.conn.commit()

        settlement = {
            "match_id": rec["match_id"],
            "ranked": rec["ranked"],
            "match_type": rec.get("match_type", "pvp" if rec["ranked"] else "room"),
            "status": status,
            "reason": reason,
            "winner_team": winner_team,
            "rounds_won": rounds_won,
            "frame0_hash": frame0_hash,
            "final_wram_hash": final_hash,
            "replay_saved": bool(replay_rel),
            "elo_delta": {p0["player_id"]: elo_d0, p1["player_id"]: elo_d1},
            "players_after": {
                p0["player_id"]: p0_after,
                p1["player_id"]: p1_after,
            },
            "anti_cheat_audit": audit_res,
            "relay_liveness": relay_live,
        }
        rec["settled"] = True
        rec["settlement"] = settlement
        relay_seats = {
            s: int(v.get("packets_in", 0))
            for s, v in (relay_live.get("seats") or {}).items()
        }
        print(
            f"[YYH-MATCH] SETTLED match={rec['match_id']} status={status} reason={reason} "
            f"winner={winner_team} reports={sorted(rec['reports'].keys())} relay_pkts={relay_seats}",
            flush=True,
        )

        # Free active match locks & restore room to waiting
        notify_pids: set[str] = {pl["player_id"] for pl in rec["players"] if not pl.get("is_ai") and pl.get("player_id")}
        if rec.get("ai_driver_id"):
            notify_pids.add(rec["ai_driver_id"])
        for npid in notify_pids:
            if self.player_active_match.get(npid) == rec["match_id"]:
                self.player_active_match.pop(npid, None)
            await self._push_to_player(npid, "match_settled", settlement)

        if rec["room_id"] and rec["room_id"] in self.rooms:
            rm = self.rooms[rec["room_id"]]
            rm.status = "waiting"
            rm.active_match = None
            for s in rm.seats:
                s.ready = (s.kind == "ai")
            await self._push_to_room(rm, "room_updated", rm.to_detail())

        return settlement

    # ---- Leaderboard & Public Match Transparency ----------------------------
    async def handle_leaderboard(self, request: web.Request) -> web.Response:
        lim = max(1, min(260, int(request.query.get("limit", "180"))))
        kind = str(request.query.get("kind") or "all").strip().lower()
        where = ""
        if kind == "human":
            where = "WHERE is_ai = 0"
        elif kind == "ai":
            where = "WHERE is_ai = 1"
        else:
            kind = "all"

        rows = self.conn.execute(
            f"SELECT * FROM players {where} ORDER BY elo DESC, wins DESC, is_ai ASC LIMIT ?", (lim,)
        ).fetchall()
        board = []
        for idx, row in enumerate(rows, 1):
            d = dict(row)
            is_ai = bool(d.get("is_ai", 0))
            ai_cfg = None
            if is_ai and d.get("ai_config_json"):
                try:
                    ai_cfg = json.loads(d["ai_config_json"])
                except Exception:
                    ai_cfg = None
            total = d["wins"] + d["losses"] + d["draws"]
            board.append({
                "rank": idx,
                "player_id": d["player_id"],
                "nickname": d["nickname"],
                "is_ai": is_ai,
                "tier_badge": (ai_cfg or {}).get("tier_badge", "") if is_ai else "",
                "elo": d["elo"],
                "anchor_elo": int(d.get("anchor_elo") or d["elo"]),
                "tier": rating_to_tier(d["elo"]),
                "wins": d["wins"],
                "losses": d["losses"],
                "pvp_wins": int(d.get("pvp_wins") or 0),
                "pvp_losses": int(d.get("pvp_losses") or 0),
                "pve_wins": int(d.get("pve_wins") or 0),
                "pve_losses": int(d.get("pve_losses") or 0),
                "games_played": total,
                "win_rate": round((d["wins"] / total) * 100.0, 1) if total > 0 else 0.0,
                "streak": d["streak"],
                "disconnects": d["disconnects"],
                "yellow_card": bool(d["yellow_card"]),
                "favorite_fighter": d["favorite_fighter"],
            })

        total_human = int(self.conn.execute("SELECT COUNT(*) FROM players WHERE is_ai = 0").fetchone()[0])
        total_ai = int(self.conn.execute("SELECT COUNT(*) FROM players WHERE is_ai = 1").fetchone()[0])
        my_rank = None
        tok = request.headers.get("X-Session-Token") or request.query.get("token") or ""
        sess = self.sessions.get(tok)
        if sess:
            me = self._get_player(sess["player_id"])
            if me and (kind != "ai"):
                better = int(
                    self.conn.execute(
                        f"SELECT COUNT(*) FROM players {where} {'AND' if where else 'WHERE'} "
                        "(elo > ? OR (elo = ? AND wins > ?))",
                        (me["elo"], me["elo"], me["wins"]),
                    ).fetchone()[0]
                )
                my_rank = better + 1

        return web.json_response({
            "ok": True,
            "kind": kind,
            "my_rank": my_rank,
            "counts": {"all": total_human + total_ai, "human": total_human, "ai": total_ai},
            "leaderboard": board,
        })

    async def handle_matches_list(self, request: web.Request) -> web.Response:
        lim = max(1, min(50, int(request.query.get("limit", "20"))))
        rows = self.conn.execute(
            "SELECT match_id, mode, ranked, match_type, status, p0_id, p1_id, slots_json, stage, winner_team, "
            "rounds_json, frame0_hash, final_wram_hash, audit_json, replay_path, elo_delta_p0, elo_delta_p1, created_at, settled_at "
            "FROM matches ORDER BY created_at DESC LIMIT ?",
            (lim,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["slots"] = json.loads(d.pop("slots_json") or "[]")
            d["rounds_won"] = json.loads(d.pop("rounds_json") or "{}")
            d["audit"] = json.loads(d.pop("audit_json") or "null")
            d["ranked"] = bool(d["ranked"])
            d["has_replay"] = bool(d.pop("replay_path") or "")
            p0 = self._get_player(d["p0_id"]) if d["p0_id"] else None
            p1 = self._get_player(d["p1_id"]) if d["p1_id"] else None
            d["p0_name"] = p0["nickname"] if p0 else "P1"
            d["p1_name"] = p1["nickname"] if p1 else "P2"
            d["p0_is_ai"] = bool(p0["is_ai"]) if p0 else False
            d["p1_is_ai"] = bool(p1["is_ai"]) if p1 else False
            out.append(d)
        return web.json_response({"ok": True, "matches": out})

    async def handle_match_detail(self, request: web.Request) -> web.Response:
        mid = request.match_info["match_id"]
        row = self.conn.execute("SELECT * FROM matches WHERE match_id = ?", (mid,)).fetchone()
        if not row:
            return web.json_response({"ok": False, "error": "Match not found"}, status=404)
        d = dict(row)
        d["slots"] = json.loads(d.pop("slots_json") or "[]")
        d["teams"] = json.loads(d.pop("teams_json") or "[]")
        d["rounds_won"] = json.loads(d.pop("rounds_json") or "{}")
        d["audit"] = json.loads(d.pop("audit_json") or "null")
        d.pop("p0_report_json", None)
        d.pop("p1_report_json", None)
        d["ranked"] = bool(d["ranked"])
        return web.json_response({"ok": True, "match": d})

    # ---- WebSocket Endpoint -------------------------------------------------
    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        p = self._auth_player(request)
        if not p:
            raise web.HTTPUnauthorized(text="Missing or invalid session token")
        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)
        pid = p["player_id"]
        self.ws_clients.setdefault(pid, set()).add(ws)
        try:
            await ws.send_str(json.dumps({"event": "connected", "data": {"player_id": pid, "nickname": p["nickname"]}}))
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    if msg.data == "ping":
                        await ws.send_str("pong")
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            socks = self.ws_clients.get(pid)
            if socks:
                socks.discard(ws)
                if not socks:
                    self.ws_clients.pop(pid, None)
        return ws

    # ---- Background Loops & Lifecycle ---------------------------------------
    async def _background_loop(self) -> None:
        while True:
            try:
                await self._run_matchmaking_pass()
                self.relay.prune_stale(max_idle_sec=900.0)
                now = time.time()
                if now - self._last_pve_janitor >= 10.0:
                    self._last_pve_janitor = now
                    for mid, rec in list(self.active_matches.items()):
                        if rec.get("settled"):
                            continue
                        age = now - float(rec.get("created_at", now))
                        if rec.get("match_type") == "pve":
                            if age > 900.0:
                                await self._settle_pve_timeout(rec)
                            continue
                        # Non-PvE (room / pvp) anti-zombie expiration:
                        # 1) One side reported and peer stayed silent >20s -> adjudicate immediately
                        reps = rec.get("reports") or {}
                        if len(reps) >= 1:
                            oldest_rep = min(float(r.get("submitted_at", now)) for r in reps.values())
                            if (now - oldest_rep) >= 20.0:
                                await self._settle_match(rec, force_disconnect_adjudication=True)
                                continue
                        # 2) Never started / both silent on UDP relay >45s (networked only!), OR hard 20-min TTL -> void & unlock
                        if rec.get("transport") == "local_ai":
                            if age > 1200.0:
                                await self._settle_match(rec, force_disconnect_adjudication=True)
                        else:
                            live = self.relay.get_session_liveness(rec["session_token"])
                            seats_live = live.get("seats") or {}
                            last_pkt = max((float(s.get("last_seen", 0.0)) for s in seats_live.values()), default=0.0)
                            idle_sec = (now - last_pkt) if last_pkt > 0 else age
                            if age > 1200.0 or (age > 45.0 and idle_sec > 45.0):
                                await self._settle_match(rec, force_disconnect_adjudication=True)
                    # Ephemeral Room Mod Relay TTL auto-purge (zero persistent hosting!)
                    for rm in list(self.rooms.values()):
                        if not rm.mod_transfers:
                            continue
                        stale_shas = [
                            sha for sha, tr in rm.mod_transfers.items()
                            if (now - tr.updated_at) > MOD_RELAY_TTL_SEC
                        ]
                        for sha in stale_shas:
                            rm.mod_transfers.pop(sha, None)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                print(f"[YYH-ONLINE] Background loop error: {exc}", flush=True)
            await asyncio.sleep(0.5)

    def build_app(self) -> web.Application:
        @web.middleware
        async def cors_middleware(request: web.Request, handler: Any) -> web.StreamResponse:
            if request.method == "OPTIONS":
                resp: web.StreamResponse = web.Response(status=204)
            else:
                resp = await handler(request)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Session-Token"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            return resp

        app = web.Application(middlewares=[cors_middleware], client_max_size=4 * 1024 * 1024)
        app.router.add_get("/api/net/status", self.handle_status)
        app.router.add_post("/api/net/auth/challenge", self.handle_auth_challenge)
        app.router.add_post("/api/net/auth/login", self.handle_auth_login)
        app.router.add_get("/api/net/profile", self.handle_profile)
        app.router.add_get("/api/net/rooms", self.handle_rooms_list)
        app.router.add_post("/api/net/rooms/create", self.handle_room_create)
        app.router.add_post("/api/net/rooms/join", self.handle_room_join)
        app.router.add_post("/api/net/rooms/update", self.handle_room_update)
        app.router.add_post("/api/net/rooms/leave", self.handle_room_leave)
        app.router.add_post("/api/net/rooms/start", self.handle_room_start)
        app.router.add_post("/api/net/rooms/mods/request", self.handle_room_mod_request)
        app.router.add_post("/api/net/rooms/mods/upload_chunk", self.handle_room_mod_upload_chunk)
        app.router.add_get("/api/net/rooms/mods/status/{room_id}/{sha256}", self.handle_room_mod_status)
        app.router.add_get("/api/net/rooms/mods/download/{room_id}/{sha256}", self.handle_room_mod_download)
        app.router.add_post("/api/net/ranked/queue", self.handle_ranked_queue)
        app.router.add_post("/api/net/ranked/cancel", self.handle_ranked_cancel)
        app.router.add_post("/api/net/ranked/ai_start", self.handle_ranked_ai_start)
        app.router.add_get("/api/net/ranked/status", self.handle_ranked_status)
        app.router.add_post("/api/net/match/report", self.handle_match_report)
        app.router.add_get("/api/net/leaderboard", self.handle_leaderboard)
        app.router.add_get("/api/net/matches", self.handle_matches_list)
        app.router.add_get("/api/net/matches/{match_id}", self.handle_match_detail)
        app.router.add_get("/ws", self.handle_ws)
        return app

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self.udp_transport, _ = await loop.create_datagram_endpoint(
            lambda: self.relay,
            local_addr=(self.udp_host, self.udp_port),
        )
        sock = self.udp_transport.get_extra_info("socket")
        if sock is not None:
            self.udp_port = int(sock.getsockname()[1])

        app = self.build_app()
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        self.site = web.TCPSite(self.runner, self.http_host, self.http_port)
        await self.site.start()
        if self.site._server and self.site._server.sockets:  # type: ignore[attr-defined]
            self.http_port = int(self.site._server.sockets[0].getsockname()[1])  # type: ignore[attr-defined]

        self._bg_task = asyncio.create_task(self._background_loop())
        print(
            f"[YYH-ONLINE] Zero-ROM Lobby/Ranked HTTP+WS ready at http://{self.http_host}:{self.http_port} "
            f"| UDP Relay ready at {self.public_relay_host}:{self.udp_port} | DB={self.db_path}",
            flush=True,
        )

    async def stop(self) -> None:
        if self._bg_task:
            self._bg_task.cancel()
            try:
                await self._bg_task
            except asyncio.CancelledError:
                pass
        for socks in list(self.ws_clients.values()):
            for ws in list(socks):
                await ws.close()
        if self.runner:
            await self.runner.cleanup()
        if self.udp_transport:
            self.udp_transport.close()
        self.conn.close()


async def _amain() -> None:
    ap = argparse.ArgumentParser(description="YYH-NET Zero-ROM Online Lobby, Ranked Ladder & UDP Relay Server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--http-port", type=int, default=19990)
    ap.add_argument("--udp-host", default="127.0.0.1")
    ap.add_argument("--udp-port", type=int, default=19991)
    ap.add_argument("--public-relay-host", default=None)
    ap.add_argument("--db", default=str(Path(__file__).resolve().parent / "data" / "lobby.db"))
    ap.add_argument("--min-client-version", default=None, help="Minimum required client semver for PvP (default 3.1.0; empty to disable)")
    args = ap.parse_args()

    srv = OnlineLobbyServer(
        db_path=Path(args.db),
        http_host=args.host,
        http_port=args.http_port,
        udp_host=args.udp_host,
        udp_port=args.udp_port,
        public_relay_host=args.public_relay_host,
        min_client_version=args.min_client_version,
    )
    await srv.start()
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await srv.stop()


if __name__ == "__main__":
    asyncio.run(_amain())
