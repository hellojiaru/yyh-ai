"""Zero-ROM Ranked Rating Engine (Elo + Anti-Win-Trade) & Input-Log Anti-Cheat Auditor.

Operates strictly on compact per-frame 12-bit controller bitmasks — NEVER touches or needs any ROM!
"""
from __future__ import annotations

import math
from typing import Any

# Official canonical JP ROM hashes (for Official Ranked Ladder enforcement)
OFFICIAL_JP_ROM_CRC32 = "71CEAC6F"
OFFICIAL_JP_ROM_SHA256 = "C39D52B2E2298B3784ADA3DE70D64B26B67E172114C7D18494FAAD70FC4D7C06"

# Compliance-safe preset quick-chat phrases (zero free-text UGC liability)
QUICK_PHRASES: dict[str, dict[str, str]] = {
    "hello":   {"zh": "大家好，请多指教！", "en": "Hello everyone, good luck!"},
    "ready":   {"zh": "我准备好了，开打吧！", "en": "Ready to fight!"},
    "gg":      {"zh": "打得好！GG！", "en": "Good games! GG!"},
    "rematch": {"zh": "再来一局？", "en": "One more set?"},
    "swap":    {"zh": "稍等，我换个角色", "en": "One sec, switching fighter"},
    "lag":     {"zh": "网络有点波动，建议切中继", "en": "Slight lag, try Relay mode"},
    "nice":    {"zh": "刚才那套连招太帅了！", "en": "Sick combo!"},
    "bye":     {"zh": "今天先打到这，下次再战！", "en": "Last match for me, see ya!"},
}

TIERS: tuple[tuple[int, str, str, str], ...] = (
    (1900, "S+", "魔强王者", "Makyou Champion"),
    (1700, "S",  "S级妖怪",  "S-Class Demon"),
    (1500, "A",  "A级妖怪",  "A-Class Demon"),
    (1350, "B",  "B级妖怪",  "B-Class Demon"),
    (1200, "C",  "C级妖怪",  "C-Class Demon"),
    (1050, "D",  "D级妖怪",  "D-Class Demon"),
    (0,    "E",  "灵界见习", "Spirit Novice"),
)


def rating_to_tier(elo: float) -> dict[str, Any]:
    val = int(round(elo))
    for min_elo, code, zh, en in TIERS:
        if val >= min_elo:
            return {"code": code, "zh": zh, "en": en, "min_elo": min_elo}
    return {"code": "E", "zh": "灵界见习", "en": "Spirit Novice", "min_elo": 0}


def compute_elo_update(
    elo_a: float,
    elo_b: float,
    score_a: float,
    games_a: int = 0,
    games_b: int = 0,
    recent_pair_matches: int = 0,
) -> tuple[int, int]:
    """Compute (delta_a, delta_b) with adaptive K-factor and anti-win-trading decay."""
    exp_a = 1.0 / (1.0 + math.pow(10.0, (elo_b - elo_a) / 400.0))
    exp_b = 1.0 - exp_a

    def _k(elo: float, games: int) -> float:
        if games < 10:
            return 40.0
        if elo >= 1800:
            return 16.0
        return 24.0

    # Anti-win-trading attenuation when the exact same pair rematches repeatedly in a short window
    decay = 1.0
    if recent_pair_matches >= 5:
        decay = 0.25
    elif recent_pair_matches >= 3:
        decay = 0.50

    da = int(round(_k(elo_a, games_a) * decay * (score_a - exp_a)))
    db = int(round(_k(elo_b, games_b) * decay * ((1.0 - score_a) - exp_b)))
    # Guarantee winner gets at least +1 unless heavily win-trade capped at 0
    if score_a == 1.0 and da < 1 and decay >= 0.5:
        da = 1
    if score_a == 0.0 and db < 1 and decay >= 0.5:
        db = 1
    return da, db


def compute_pve_elo_update(
    human_elo: float,
    ai_elo: float,
    ai_anchor_elo: float,
    human_score: float,
    human_games: int = 0,
    recent_pair_matches: int = 0,
) -> tuple[int, int]:
    """Compute (delta_human, delta_ai) for Hybrid Ranked PvE.

    - Human climbs/drops freely using calibrated adaptive K (no artificial PvE cap).
    - AI also gains/loses live ELO dynamically (K_ai=6) while staying elastically
      clamped within [anchor_elo - 120, anchor_elo + 120] so it never smurf-collapses.
    """
    exp_h = 1.0 / (1.0 + math.pow(10.0, (ai_elo - human_elo) / 400.0))
    exp_a = 1.0 - exp_h

    if human_games < 10:
        k_h = 32.0
    elif human_elo >= 1800:
        k_h = 14.0
    else:
        k_h = 18.0

    # Gentle attenuation only if facing the exact same AI node repeatedly in 30 min
    decay = 1.0
    if recent_pair_matches >= 7:
        decay = 0.35
    elif recent_pair_matches >= 4:
        decay = 0.65

    dh = int(round(k_h * decay * (human_score - exp_h)))
    if human_score == 1.0 and dh < 1 and decay >= 0.5:
        dh = 1
    elif human_score == 0.0 and dh > -1 and decay >= 0.5:
        dh = -1

    k_ai = 6.0
    ai_score = 1.0 - human_score
    raw_da = int(round(k_ai * (ai_score - exp_a)))
    if ai_score == 1.0 and raw_da < 1:
        raw_da = 1
    elif ai_score == 0.0 and raw_da > -1:
        raw_da = -1

    # Elastic clamp around offline-calibrated anchor ELO (+/- 120)
    lo = max(100, int(round(ai_anchor_elo)) - 120)
    hi = int(round(ai_anchor_elo)) + 120
    target_ai = max(lo, min(hi, int(round(ai_elo)) + raw_da))
    da = target_ai - int(round(ai_elo))
    return dh, da


def decode_input_log(input_log_hex: str, player_count: int = 2) -> list[tuple[int, ...]]:
    """Decode compact little-endian uint16-per-seat input hex stream into list of frame tuples."""
    if not input_log_hex:
        return []
    raw = bytes.fromhex(input_log_hex)
    ports = 2 if player_count == 2 else 4
    stride = ports * 2
    n_frames = len(raw) // stride
    out: list[tuple[int, ...]] = []
    for i in range(n_frames):
        off = i * stride
        frame_masks = tuple(
            raw[off + p * 2] | (raw[off + p * 2 + 1] << 8)
            for p in range(ports)
        )
        out.append(frame_masks)
    return out


def audit_input_log(
    input_log_hex: str,
    player_count: int = 2,
    *,
    audit_seats: list[int] | None = None,
) -> dict[str, Any]:
    """Zero-ROM Behavioral Anti-Cheat & AI-Bot Fingerprint Auditor.

    Specifically detects:
      1. 4-frame grid lock (characteristic of RL AI bots operating on a fixed 4-frame action repeat);
      2. Turbo/macro 1-frame square-wave button oscillation (>15 Hz rapid toggle);
      3. Idle / AFK / win-trade throwing (zero inputs across a long match).

    Pass `audit_seats=[0]` for Ranked-PvE matches so only the human player seat is audited
    while server-assigned AI opponent seats are not falsely flagged.
    """
    frames = decode_input_log(input_log_hex, player_count)
    n = len(frames)
    ports = 2 if player_count == 2 else 4
    checked_seats = set(range(ports)) if audit_seats is None else {int(s) for s in audit_seats if 0 <= int(s) < ports}
    if n < 30:
        return {"ok": True, "frames": n, "suspicious": False, "risk_score": 0, "flags": [], "per_seat": {}}

    overall_flags: list[str] = []
    max_risk = 0
    per_seat: dict[str, Any] = {}

    for p in range(ports):
        if p not in checked_seats:
            per_seat[f"seat{p}"] = {"skipped_ai_seat": True, "risk_score": 0, "flags": []}
            continue
        seq = [f[p] for f in frames]
        transitions: list[int] = []
        one_frame_pulses = 0
        non_zero = 0
        for idx, m in enumerate(seq):
            if m != 0:
                non_zero += 1
            if idx > 0 and m != seq[idx - 1]:
                transitions.append(idx)
            if 1 <= idx < n - 1 and m != seq[idx - 1] and m != seq[idx + 1] and seq[idx - 1] == seq[idx + 1]:
                one_frame_pulses += 1

        t_cnt = len(transitions)
        # Check modulo-4 phase lock (RL AI acts strictly on frame % 4 == k!)
        mod4 = [0, 0, 0, 0]
        for t in transitions:
            mod4[t % 4] += 1
        dominant_mod4_ratio = (max(mod4) / t_cnt) if t_cnt > 0 else 0.0

        # Check exact hold durations (bots frequently hold inputs for exact multiples of 4 frames)
        mult4_holds = 0
        hold_cnt = 0
        if t_cnt >= 2:
            for j in range(1, t_cnt):
                dur = transitions[j] - transitions[j - 1]
                hold_cnt += 1
                if dur % 4 == 0:
                    mult4_holds += 1
        mult4_hold_ratio = (mult4_holds / hold_cnt) if hold_cnt > 0 else 0.0

        # Check 1-frame turbo/macro pulse rate
        turbo_ratio = (one_frame_pulses / t_cnt) if t_cnt > 0 else 0.0
        active_ratio = non_zero / n

        seat_flags: list[str] = []
        risk = 0

        if t_cnt >= 20 and dominant_mod4_ratio >= 0.88 and mult4_hold_ratio >= 0.85:
            seat_flags.append("ai_4frame_cadence_lock")
            risk += 75
        elif t_cnt >= 25 and dominant_mod4_ratio >= 0.72 and mult4_hold_ratio >= 0.70:
            seat_flags.append("suspicious_periodic_cadence")
            risk += 35

        if t_cnt >= 30 and turbo_ratio >= 0.45:
            seat_flags.append("macro_1frame_turbo")
            risk += 60

        if n >= 180 and active_ratio < 0.03:
            seat_flags.append("afk_or_wintrade_idle")
            risk += 30

        risk = min(100, risk)
        if risk > max_risk:
            max_risk = risk
        for fl in seat_flags:
            overall_flags.append(f"seat{p}:{fl}")

        per_seat[f"seat{p}"] = {
            "transitions": t_cnt,
            "active_ratio": round(active_ratio, 3),
            "dominant_mod4_ratio": round(dominant_mod4_ratio, 3),
            "mult4_hold_ratio": round(mult4_hold_ratio, 3),
            "turbo_1f_ratio": round(turbo_ratio, 3),
            "risk_score": risk,
            "flags": seat_flags,
        }

    return {
        "ok": True,
        "frames": n,
        "suspicious": max_risk >= 60,
        "risk_score": max_risk,
        "flags": overall_flags,
        "per_seat": per_seat,
    }
