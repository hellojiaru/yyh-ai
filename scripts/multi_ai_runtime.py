# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Multi-Seat Heterogeneous AI Inference Coordinator (supports up to 4 independent neural AIs!).

Allows every seat (1P..4P) in 1v1 / 2v2 / 1v3 / 4P FFA to independently run:
  - Human player (zero AI overhead)
  - Any Neural AI model & difficulty (V2.4 4f/8f/12f/16f, V5.0 Crowd, V6.4 Agile, V3.3, V2.3)
  - Official 1994 ROM Built-in CPU (SUPER / HARD / NORMAL / EASY)

Models are deduplicated through play_vs_ai.load_ai_model() cache so 4 seats sharing V2.4 or V5.0
only load the weights ONCE in RAM while maintaining 4 independent recurrent hidden states.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from multiplayer_config import (
    BRAIN_INFO,
    MODE_ACTIVE_SLOTS,
    SeatConfig,
)


def resolve_brain_ckpt_and_params(
    root: Path,
    brain_key: str,
    mode: str,
    preset_map: dict[str, Any],
) -> tuple[Path, str, dict[str, Any]]:
    """Resolve (ckpt_path, short_badge, agent_kwargs) for a specific neural AI brain key."""
    if brain_key == "v50_crowd":
        for rel in ("models/v50_crowd.onnx", "logs/v50-1v3-20261128/v50_1v3_mac_best.pt"):
            p = root / rel
            if p.exists():
                return p, "V1.5", {
                    "temperature": 0.30,
                    "human_pause": 0.0,
                    "decision_freq": 4,
                    "clean_rules": False,
                }
        raise FileNotFoundError(f"Missing V1.5 (1v3 crowd) model under {root}")

    preset = preset_map.get(brain_key)
    if preset is None:
        preset = preset_map.get("v22_pro") or next(iter(preset_map.values()))

    # Honor explicit model family (V2.4S/A/B/C, V1.6) and unified HUD badge naming
    ckpt_path: Path | None = None
    badge = BRAIN_INFO.get(brain_key, ("", "", "ai", preset.duel_hud_tag or preset.hud_tag))[3]
    for rel in (preset.duel_onnx_rel, preset.duel_ckpt_rel, preset.duel_fallback_ckpt_rel, preset.onnx_rel, preset.ckpt_rel):
        if rel:
            cand = root / rel
            if cand.exists():
                ckpt_path = cand
                break
    if ckpt_path is None:
        ckpt_path, _ = preset.resolve_ckpt_and_tag(mode)

    is_1v1 = mode in ("1v1", "ai_vs_ai")
    return ckpt_path, badge, {
        "temperature": float(preset.temperature),
        "human_pause": float(preset.human_pause),
        "decision_freq": int(preset.decision_freq),
        "clean_rules": bool(preset.clean_rules) if is_1v1 else False,
    }


def seat_to_pad_port(mode: str, slot: int) -> int:
    """Return Mega Drive logical pad port (0..3) for a given M68K fighter slot (0..3)."""
    if mode in ("1v1", "ai_vs_ai"):
        if slot == 0:
            return 0
        if slot == 3:
            return 1
        return -1
    return slot if 0 <= slot <= 3 else -1


class MultiSeatAIRuntime:
    """Manages 0..4 independent LiveAIAgent instances keyed by Mega Drive logical pad port (0..3)."""

    def __init__(
        self,
        *,
        root: Path,
        mode: str,
        seats: dict[int, SeatConfig],
        preset_map: dict[str, Any],
        load_model_fn: Callable[[Path], tuple[Any, str]],
        agent_cls: type,
        single_lane: bool = False,
        fallback_brain: str = "v22_pro",
        toggle_port: int = 2,
    ) -> None:
        self.root = root
        self.mode = mode
        self.seats = seats
        self.preset_map = preset_map
        self.load_model_fn = load_model_fn
        self.agent_cls = agent_cls
        self.single_lane = single_lane
        self.fallback_brain = fallback_brain
        self.agents_by_port: dict[int, Any] = {}
        self._vanilla_agents: dict[tuple[int, str], Any] = {}
        self.slot_by_port: dict[int, int] = {}
        self.badge_by_slot: dict[int, str] = {}
        self.primary_ckpt_path: Path | None = None
        self.primary_model_kind: str = "none"
        self.load_ms: float = 0.0
        self.duel_brain_key: str = fallback_brain
        self.duel_badge: str = BRAIN_INFO.get(fallback_brain, ("", "", "ai", "AI"))[3]
        self.crowd_badge: str = "V1.5"

        t0 = time.perf_counter()
        active_slots = MODE_ACTIVE_SLOTS.get(mode, (0, 3))
        base_seed = int(time.time() * 1000) & 0x7FFFFFFF
        used_styles: list[int] = []

        for idx, slot in enumerate(active_slots):
            sc = seats.get(slot)
            if sc is None:
                continue
            pp = seat_to_pad_port(mode, slot)
            if pp < 0:
                continue
            self.slot_by_port[pp] = slot
            if sc.brain_kind == "ai":
                ckpt_path, badge, params = resolve_brain_ckpt_and_params(root, sc.brain, mode, preset_map)
                model, kind = load_model_fn(ckpt_path)
                if self.primary_ckpt_path is None:
                    self.primary_ckpt_path = ckpt_path
                    self.primary_model_kind = kind
                ag = agent_cls(
                    model,
                    target_slot=slot,
                    temperature=params["temperature"],
                    human_pause=params["human_pause"],
                    style_id=int(sc.style_id),
                    clean_rules=params["clean_rules"],
                    single_lane=(single_lane and mode in ("1v1", "ai_vs_ai")),
                    decision_freq=params["decision_freq"],
                    seed=(base_seed + idx * 1337) & 0x7FFFFFFF,
                )
                avoid = used_styles[-1] if (sc.style_id < 0 and used_styles) else None
                picked_st = ag.pick_style(avoid=avoid)
                if picked_st >= 0:
                    used_styles.append(picked_st)
                self.agents_by_port[pp] = ag
                self.badge_by_slot[slot] = badge
                if sc.brain != "v50_crowd" and self.duel_brain_key == fallback_brain:
                    self.duel_brain_key = sc.brain
                    self.duel_badge = badge
            else:
                self.badge_by_slot[slot] = sc.short_badge

        # Ensure duel_badge & crowd_badge accurately reflect available local models for vanilla-menu OSD
        if self.duel_brain_key == fallback_brain:
            for slot in active_slots:
                sc = seats.get(slot)
                if sc is not None and sc.brain_kind == "ai" and sc.brain != "v50_crowd":
                    self.duel_brain_key = sc.brain
                    self.duel_badge = self.badge_by_slot.get(slot, self.duel_badge)
                    break
        has_crowd_model = any(
            (root / rel).exists()
            for rel in ("models/v50_crowd.onnx", "logs/v50-1v3-20261128/v50_1v3_mac_best.pt")
        )
        self.crowd_badge = "V1.5" if has_crowd_model else self.duel_badge

        # If user enabled F11 toggle on a human port, we only preload a fallback agent if there is already
        # at least one AI in the match (keeps pure human/ROM-CPU matches 0ms instant-launch!).
        tp_idx = toggle_port - 1
        if (
            self.agents_by_port
            and 0 <= tp_idx <= 3
            and tp_idx not in self.agents_by_port
            and tp_idx in self.slot_by_port
        ):
            slot = self.slot_by_port[tp_idx]
            sc = seats.get(slot)
            if sc is not None and sc.brain_kind == "human":
                fb_key = "v50_crowd" if mode not in ("1v1", "ai_vs_ai") else fallback_brain
                try:
                    ckpt_path, badge, params = resolve_brain_ckpt_and_params(root, fb_key, mode, preset_map)
                    model, _ = load_model_fn(ckpt_path)
                    ag = agent_cls(
                        model,
                        target_slot=slot,
                        temperature=params["temperature"],
                        human_pause=params["human_pause"],
                        style_id=-1,
                        clean_rules=params["clean_rules"],
                        single_lane=(single_lane and mode in ("1v1", "ai_vs_ai")),
                        decision_freq=params["decision_freq"],
                        seed=(base_seed + 9999) & 0x7FFFFFFF,
                    )
                    ag.pick_style()
                    self.agents_by_port[tp_idx] = ag
                    if not self.badge_by_slot.get(slot) or self.badge_by_slot[slot] == "P":
                        self.badge_by_slot[slot] = badge
                except Exception:
                    pass

        self.load_ms = (time.perf_counter() - t0) * 1000.0

    @property
    def has_any_ai(self) -> bool:
        return len(self.agents_by_port) > 0 or len(self._vanilla_agents) > 0

    def _get_vanilla_agent(self, pp: int, kind: str, target_slot: int) -> Any:
        key = (pp, kind)
        ag = self._vanilla_agents.get(key)
        if ag is None:
            bkey = "v50_crowd" if kind == "crowd" else self.duel_brain_key
            eff_mode = "2v2" if kind == "crowd" else "1v1"
            try:
                ckpt_path, _badge, params = resolve_brain_ckpt_and_params(
                    self.root, bkey, eff_mode, self.preset_map
                )
            except FileNotFoundError:
                ckpt_path, _badge, params = resolve_brain_ckpt_and_params(
                    self.root, self.duel_brain_key, "1v1", self.preset_map
                )
            model, _mk = self.load_model_fn(ckpt_path)
            seed = (int(time.time() * 1000) + pp * 1777 + (333 if kind == "crowd" else 0)) & 0x7FFFFFFF
            ag = self.agent_cls(
                model,
                target_slot=int(target_slot),
                temperature=params["temperature"],
                human_pause=params["human_pause"],
                style_id=-1,
                clean_rules=params["clean_rules"] if kind == "duel" else False,
                single_lane=(self.single_lane and kind == "duel"),
                decision_freq=params["decision_freq"],
                seed=seed,
            )
            used_st = [
                a.active_style
                for (opp_pp, opp_k), a in self._vanilla_agents.items()
                if opp_k == kind and opp_pp != pp and a.active_style >= 0
            ]
            ag.pick_style(avoid=used_st[-1] if used_st else None)
            self._vanilla_agents[key] = ag
        elif ag.target_slot != int(target_slot):
            ag.target_slot = int(target_slot)
            ag.reset()
        return ag

    def reset_all(self) -> None:
        used_styles: list[int] = []
        for pp in sorted(self.agents_by_port.keys()):
            ag = self.agents_by_port[pp]
            avoid = used_styles[-1] if (ag.requested_style < 0 and used_styles) else None
            ag.reset(avoid_style=avoid)
            if ag.active_style >= 0:
                used_styles.append(ag.active_style)
        used_v: list[int] = []
        for key in sorted(self._vanilla_agents.keys()):
            ag = self._vanilla_agents[key]
            avoid = used_v[-1] if (ag.requested_style < 0 and used_v) else None
            ag.reset(avoid_style=avoid)
            if ag.active_style >= 0:
                used_v.append(ag.active_style)

    def step(
        self,
        ai_ports_flags: list[bool],
        fighters: list[Any],
        objects: list[Any],
        *,
        port_slots: list[int] | None = None,
        vanilla_menu: bool = False,
    ) -> tuple[dict[str, list[int]], list[str], dict[int, tuple[int | None, list[list[Any]] | None]]]:
        """Step every active AI port (0..3) and return ({p1..p4}, hud_tags, per_port_decisions)."""
        pads_out: dict[str, list[int]] = {
            "p1": [0, 0, 0, 0],
            "p2": [0, 0, 0, 0],
            "p3": [0, 0, 0, 0],
            "p4": [0, 0, 0, 0],
        }
        act_tags: list[str] = []
        dec_meta: dict[int, tuple[int | None, list[list[Any]] | None]] = {}

        if vanilla_menu:
            kind = "crowd" if len(fighters) >= 3 else "duel"
            for pp in range(4):
                if pp < len(ai_ports_flags) and ai_ports_flags[pp]:
                    ts = -1
                    if port_slots is not None and pp < len(port_slots):
                        try:
                            ts = int(port_slots[pp])
                        except Exception:
                            ts = -1
                    if not (0 <= ts <= 3):
                        ts = self.slot_by_port.get(pp, 3 if (kind == "duel" and pp == 1) else pp)
                    ag = self._get_vanilla_agent(pp, kind, ts)
                    p_masks, tag = ag.decide(fighters, objects)
                    pads_out[f"p{pp + 1}"] = p_masks
                    dec_meta[pp] = (int(ag.prev_action), [list(x) for x in ag.last_top3])
                    st_tag = f"[{ag.active_style_tag}]" if ag.active_style_tag else ""
                    if tag or st_tag:
                        act_tags.append(f"P{pp + 1}{st_tag}:{tag}")
                else:
                    dec_meta[pp] = (None, None)
            return pads_out, act_tags, dec_meta

        for pp in range(4):
            if pp < len(ai_ports_flags) and ai_ports_flags[pp] and pp in self.agents_by_port:
                ag = self.agents_by_port[pp]
                p_masks, tag = ag.decide(fighters, objects)
                pads_out[f"p{pp + 1}"] = p_masks
                dec_meta[pp] = (int(ag.prev_action), [list(x) for x in ag.last_top3])
                st_tag = f"[{ag.active_style_tag}]" if ag.active_style_tag else ""
                if tag or st_tag:
                    act_tags.append(f"P{pp + 1}{st_tag}:{tag}")
            else:
                dec_meta[pp] = (None, None)

        return pads_out, act_tags, dec_meta

    def total_stats(self) -> tuple[int, int, int]:
        all_agents = list(self.agents_by_port.values()) + list(self._vanilla_agents.values())
        decs = sum(ag.decisions for ag in all_agents)
        skills = sum(ag.skills_cast for ag in all_agents)
        supers = sum(ag.supers_cast for ag in all_agents)
        return decs, skills, supers

    def summary_dict(self) -> dict[str, Any]:
        per_port = {}
        for pp, ag in sorted(self.agents_by_port.items()):
            per_port[f"p{pp + 1}"] = {
                "slot": ag.target_slot,
                "decisions": ag.decisions,
                "skills": ag.skills_cast,
                "supers": ag.supers_cast,
                "style": ag.active_style_tag or None,
                "decision_freq": ag.decision_freq,
            }
        return {
            "primary_model": self.primary_ckpt_path.name if self.primary_ckpt_path else "none",
            "primary_model_kind": self.primary_model_kind,
            "load_ms": round(self.load_ms, 1),
            "per_port": per_port,
        }
