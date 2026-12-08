# Copyright (c) 2026 hellojiaru (暴走的回车 | Runaway Enter Key)
# Licensed under the YYH-AI Non-Commercial Source-Available License v1.0
# See LICENSE in the repository root — Free for personal non-commercial use; commercial use,
# third-party platform/lobby integration, and rebranded redistribution are prohibited.
"""Mega Drive Z80 4-bit Logarithmic DPCM Voice & SFX Bank Engine (100% Standalone & Zero-Dependency).

Hardware Codec (verified directly from Yu Yu Hakusho MD Z80 driver @ 0x0393FE):
  - Sample rate : 8000 Hz mono (4000 bytes/sec -> 32 KB bank holds ~8.18 seconds across 8 slots!)
  - Delta table : [0, 1, 2, 4, 8, 16, 32, 64, -128, -1, -2, -4, -8, -16, -32, -64]
  - Packing     : High nibble first, low nibble second; starting accumulator = 0x80 (128).
  - Bank layout : 32-byte little-endian directory (8 x <HH [z80_addr, byte_len]) + DPCM payloads @ 0x002D0000.
  - ROM table   : 8 entries @ 0x0380A8 (stride 8 bytes: bank=0x2D00, dir=0x8000+i*4).

Works cleanly with ONLY Python stdlib `wave` + `numpy` (and optionally uses `soundfile` if installed
for non-WAV formats like OGG/FLAC).
"""
from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path
from typing import Any

import numpy as np

TARGET_SR = 8000
MAX_BANK_BYTES = 32768
DIR_SIZE = 8 * 4  # 32 bytes for 8 slots
BUDGET_BYTES = MAX_BANK_BYTES - DIR_SIZE  # 32,736 bytes (~8.18s total)

DELTA = np.array([0, 1, 2, 4, 8, 16, 32, 64, -128, -1, -2, -4, -8, -16, -32, -64], dtype=np.int32)
VALID_NIBS = np.array([0, 1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15], dtype=np.int32)
VALID_DELTAS = DELTA[VALID_NIBS]

# Exact 8 Mega Drive Z80 voice slots (verified via live BizHawk Z80 probe @ 0x037D5C!)
VOICE_SLOTS: list[dict[str, Any]] = [
    {"slot": 0, "key": "kiai",  "code": "0x06", "name": "普攻气合 / 呐喊 (Kiai)",        "trigger": "轻重攻 / 蓄力 / 挥拳",  "rec_sec": 0.45},
    {"slot": 1, "key": "hurt",  "code": "0x07", "name": "受击惨叫 / 击飞 (Hurt)",        "trigger": "重受击 / 击倒",         "rec_sec": 0.55},
    {"slot": 2, "key": "proj",  "code": "0x08", "name": "必杀② 地面波动喊招 (236+B)",    "trigger": "↓↘→ + B",              "rec_sec": 1.05},
    {"slot": 3, "key": "sky",   "code": "0x09", "name": "必杀④ 定点天雷喊招 (22+B)",     "trigger": "↓↓ + B",               "rec_sec": 1.05},
    {"slot": 4, "key": "rush",  "code": "0x0A", "name": "必杀① 连打突进喊招 (连打 A/B)", "trigger": "连按 A / B",           "rec_sec": 1.10},
    {"slot": 5, "key": "blink", "code": "0x0B", "name": "必杀⑤ 瞬身夹击喊招 (236+A)",    "trigger": "↓↘→ + A",              "rec_sec": 1.05},
    {"slot": 6, "key": "super", "code": "0x0C", "name": "★ 终极超必杀喊招 (626+A)",      "trigger": "→↓↘ + A (超必杀)",     "rec_sec": 1.45},
    {"slot": 7, "key": "heal",  "code": "0x0D", "name": "必杀⑥ 归元再生喊招 (22+A)",     "trigger": "↓↓ + A",               "rec_sec": 1.00},
]


def default_voices_config() -> list[dict[str, Any]]:
    return [
        {
            "slot": s["slot"],
            "key": s["key"],
            "label": s["name"],
            "trim_start_ms": 0,
            "trim_end_ms": 0,
            "gain_db": 0.0,
            "pitch_semitones": 0.0,
            "pre_emphasis": 0.25,
            "auto_trim_silence": True,
        }
        for s in VOICE_SLOTS
    ]


def decode_audio_bytes_to_mono_f32(raw_bytes: bytes) -> tuple[np.ndarray, int]:
    """Decode WAV (8/16/24/32-bit PCM, mono/stereo) using pure stdlib + numpy; falls back to soundfile if installed."""
    try:
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            nch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            nf = wf.getnframes()
            frames = wf.readframes(nf)
        if sw == 1:
            arr = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        elif sw == 2:
            arr = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
        elif sw == 3:
            b = np.frombuffer(frames, dtype=np.uint8).reshape(-1, 3)
            v = b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)
            v = np.where(v >= 0x800000, v - 0x1000000, v)
            arr = v.astype(np.float32) / 8388608.0
        elif sw == 4:
            arr = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648.0
        else:
            raise ValueError(f"Unsupported WAV sample width: {sw}")
        if nch > 1:
            arr = arr.reshape(-1, nch).mean(axis=1)
        return arr.astype(np.float32), int(sr)
    except Exception:
        # Optional fallback for OGG/FLAC/float32-WAV if soundfile is available
        try:
            import soundfile as sf  # type: ignore

            data, sr = sf.read(io.BytesIO(raw_bytes), always_2d=True)
            return data.mean(axis=1).astype(np.float32), int(sr)
        except Exception as exc:
            raise ValueError(f"音频解码失败（请上传标准 WAV 音频文件）: {exc}") from exc


def encode_mono_f32_to_wav_bytes(samples: np.ndarray, sr: int = TARGET_SR) -> bytes:
    """Encode float32 [-1, 1] mono audio to clean 16-bit PCM WAV bytes."""
    pcm16 = np.clip(np.round(samples * 32767.0), -32768, 32767).astype("<i2")
    bio = io.BytesIO()
    with wave.open(bio, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm16.tobytes())
    return bio.getvalue()


def _resample_anti_aliased(mono: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Clean windowed-sinc / moving-average anti-aliased resampling using pure numpy (zero scipy required)."""
    if src_sr == dst_sr or len(mono) < 2:
        return mono.astype(np.float32)
    x = mono.astype(np.float64)
    # Anti-aliasing low-pass box/Hamming FIR when downsampling
    if src_sr > dst_sr:
        ratio = src_sr / float(dst_sr)
        taps = max(7, int(round(ratio * 4)) | 1)
        taps = min(taps, 65)
        fc = 0.44 * (dst_sr / float(src_sr))
        n = np.arange(taps) - (taps - 1) / 2.0
        h = np.sinc(2.0 * fc * n) * np.hamming(taps)
        h /= np.sum(h)
        x = np.convolve(x, h, mode="same")
    dst_len = max(16, int(round(len(x) * dst_sr / float(src_sr))))
    xp = np.linspace(0.0, 1.0, len(x), endpoint=True)
    xq = np.linspace(0.0, 1.0, dst_len, endpoint=True)
    return np.interp(xq, xp, x).astype(np.float32)


def process_voice_clip(
    mono: np.ndarray,
    sr: int,
    *,
    trim_start_ms: float = 0.0,
    trim_end_ms: float = 0.0,
    auto_trim_silence: bool = True,
    pitch_semitones: float = 0.0,
    gain_db: float = 0.0,
    pre_emphasis: float = 0.25,
) -> np.ndarray:
    """Apply trimming, optional silence strip, pitch shift, 8kHz anti-aliased resample, pre-emphasis & normalize."""
    x = mono.astype(np.float32)
    if len(x) < 16:
        return np.zeros(800, dtype=np.float32)

    # 1. Remove DC offset
    x = x - float(np.mean(x))

    # 2. Manual trim (ms)
    s0 = max(0, int(round(trim_start_ms * sr / 1000.0)))
    s1 = len(x) - max(0, int(round(trim_end_ms * sr / 1000.0)))
    if s1 > s0 + 16:
        x = x[s0:s1]

    # 3. Auto-trim leading/trailing near-silence (crucial for 32KB Z80 bank efficiency!)
    if auto_trim_silence:
        pk0 = float(np.max(np.abs(x))) or 1e-9
        thresh = pk0 * 0.035
        nz = np.where(np.abs(x) > thresh)[0]
        if len(nz) > 16:
            pad = int(0.015 * sr)
            i0 = max(0, int(nz[0]) - pad)
            i1 = min(len(x), int(nz[-1]) + pad)
            x = x[i0:i1]

    # 4. Pitch shift via playback-rate resampling (classic arcade hardware vibe!)
    eff_sr = sr
    if abs(pitch_semitones) > 0.01:
        factor = 2.0 ** (max(-12.0, min(12.0, float(pitch_semitones))) / 12.0)
        eff_sr = max(2000, int(round(sr * factor)))

    # 5. Resample cleanly to exact Mega Drive 8000 Hz Z80 DAC rate
    x = _resample_anti_aliased(x, eff_sr, TARGET_SR)

    # 6. Gentle vocal pre-emphasis (keeps consonants crisp under 4-bit DPCM)
    pe = max(0.0, min(0.5, float(pre_emphasis)))
    if pe > 0.0 and len(x) > 2:
        x = np.append(x[0], x[1:] - pe * x[:-1]).astype(np.float32)

    # 7. Normalize + user gain (dB) with soft-clip protection
    pk = float(np.max(np.abs(x))) or 1e-9
    gain_lin = (10.0 ** (max(-18.0, min(18.0, float(gain_db))) / 20.0)) * 0.94
    x = x / pk * gain_lin
    x = np.tanh(x * 1.15) / math.tanh(1.15)

    # Tiny 6ms fade-in/out to prevent Z80 DAC click
    fade = min(48, len(x) // 6)
    if fade > 2:
        x[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        x[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return x.astype(np.float32)


def encode_dpcm_4bit(pcm_f32: np.ndarray) -> tuple[bytes, np.ndarray]:
    """Encode 8000 Hz float32 [-1, 1] mono audio into hardware-exact Z80 4-bit log-DPCM bytes."""
    target = np.clip(np.round(pcm_f32 * 116.0 + 128.0), 12, 244).astype(np.int32)
    if len(target) % 2 == 1:
        target = np.append(target, 128)
    n = len(target)
    nibs = np.empty(n, dtype=np.uint8)
    dec = np.empty(n, dtype=np.uint8)
    acc = 128
    for i in range(n):
        t = int(target[i])
        cand = acc + VALID_DELTAS
        in_range = (cand >= 0) & (cand <= 255)
        err = np.where(in_range, np.abs(cand - t), 1000000)
        best_j = int(np.argmin(err))
        nib = int(VALID_NIBS[best_j])
        acc = int(cand[best_j])
        nibs[i] = nib
        dec[i] = acc
    packed = ((nibs[0::2] << 4) | nibs[1::2]).astype(np.uint8).tobytes()
    return packed, dec


def decode_dpcm_4bit(dpcm_bytes: bytes) -> np.ndarray:
    """Decode Z80 4-bit log-DPCM bytes back to float32 [-1, 1] @ 8000 Hz (exact hardware playback sound!)."""
    raw = np.frombuffer(dpcm_bytes, dtype=np.uint8)
    nibs = np.empty(len(raw) * 2, dtype=np.uint8)
    nibs[0::2] = (raw >> 4) & 0x0F
    nibs[1::2] = raw & 0x0F
    acc = 128
    out = np.empty(len(nibs), dtype=np.float32)
    for i in range(len(nibs)):
        acc = (acc + int(DELTA[nibs[i]])) & 0xFF
        out[i] = (acc - 128.0) / 128.0
    return out


def compute_waveform_peaks(samples: np.ndarray, bars: int = 48) -> list[float]:
    if len(samples) == 0:
        return [0.0] * bars
    chunks = np.array_split(np.abs(samples), bars)
    return [round(float(np.max(c)) if len(c) else 0.0, 3) for c in chunks]


# =============================================================================
# 100% Original Retro Martial-Arts Formant & Qi-Blade SFX Synthesizer
# (Gives our copyright-clean demo `azure_fang` 8 lively, distinct, IP-free slots!)
# =============================================================================
def _formant_shout(dur_s: float, f0_start: float, f0_end: float, formants: list[tuple[float, float]], noise_amt: float = 0.14, seed: int = 0) -> np.ndarray:
    sr = 16000
    n = int(dur_s * sr)
    t = np.linspace(0.0, dur_s, n, dtype=np.float64)
    rng = np.random.default_rng(seed)
    # Pitch contour with subtle heroic vibrato
    f0 = f0_start + (f0_end - f0_start) * (t / max(dur_s, 1e-4)) ** 0.75 + 6.0 * np.sin(2 * np.pi * 6.5 * t)
    phase = 2.0 * np.pi * np.cumsum(f0) / sr
    # Glottal pulse wave (rich harmonics)
    sig = np.zeros(n, dtype=np.float64)
    for k in range(1, 14):
        fk = f0 * k
        amp = np.zeros(n, dtype=np.float64)
        for fc, bw in formants:
            amp += 1.0 / (1.0 + ((fk - fc) / bw) ** 2)
        sig += (amp / (k ** 0.55)) * np.sin(k * phase)
    # Breath/attack aspiration noise
    sig += noise_amt * rng.standard_normal(n) * np.exp(-t * 4.5)
    # Martial shout amplitude envelope (punchy attack, sustained core, clean release)
    atk = np.minimum(1.0, t / 0.025)
    rel = np.minimum(1.0, (dur_s - t) / 0.08)
    env = atk * rel
    sig *= env
    pk = float(np.max(np.abs(sig))) or 1.0
    return (sig / pk * 0.92).astype(np.float32)


def _energy_sfx(dur_s: float, f_start: float, f_end: float, shimmer_hz: float, crackle: float, seed: int) -> np.ndarray:
    sr = 16000
    n = int(dur_s * sr)
    t = np.linspace(0.0, dur_s, n, dtype=np.float64)
    rng = np.random.default_rng(seed)
    freq = f_start * ((f_end / max(10.0, f_start)) ** (t / max(dur_s, 1e-4)))
    ph = 2.0 * np.pi * np.cumsum(freq) / sr
    tone = np.sin(ph) + 0.45 * np.sin(2.0 * ph) + 0.25 * np.sin(3.0 * ph)
    mod = 0.65 + 0.35 * np.sin(2.0 * np.pi * shimmer_hz * t)
    nz = rng.standard_normal(n) * crackle
    env = np.minimum(1.0, t / 0.015) * np.exp(-t * (2.6 / max(dur_s, 0.2)))
    sig = (tone * mod + nz) * env
    pk = float(np.max(np.abs(sig))) or 1.0
    return (sig / pk * 0.88).astype(np.float32)


def synthesize_original_slot_wav(slot: int) -> bytes:
    """Synthesize a crisp, 100% original retro arcade martial shout + Qi-blade SFX WAV (16kHz) for slot 0..7."""
    sr = 16000
    if slot == 0:  # Kiai! Sharp martial punch bark + blade swish
        v = _formant_shout(0.34, 210, 145, [(780, 140), (1450, 220), (2600, 320)], 0.18, seed=10)
        fx = _energy_sfx(0.34, 1400, 260, 22, 0.25, seed=11)
        mix = v * 0.78 + fx * 0.35
    elif slot == 1:  # Hurt! Impact grunt
        v = _formant_shout(0.42, 165, 92, [(620, 130), (1120, 190), (2200, 300)], 0.22, seed=20)
        fx = _energy_sfx(0.42, 320, 75, 14, 0.30, seed=21)
        mix = v * 0.82 + fx * 0.30
    elif slot == 2:  # 236+B Projectile: "HA-AAH!" + surging cyan beam
        v = _formant_shout(0.78, 220, 165, [(820, 150), (1380, 210), (2650, 350)], 0.14, seed=30)
        fx = _energy_sfx(0.78, 420, 1650, 28, 0.22, seed=31)
        mix = v * 0.68 + fx * 0.48
    elif slot == 3:  # 22+B Sky Strike: rising call + thunderbolt crack
        v = _formant_shout(0.82, 185, 260, [(680, 140), (1700, 240), (2800, 350)], 0.16, seed=40)
        fx = _energy_sfx(0.82, 2200, 120, 40, 0.45, seed=41)
        mix = v * 0.58 + fx * 0.55
    elif slot == 4:  # Mash A/B Rush: triple staccato martial burst!
        p1 = _formant_shout(0.24, 230, 175, [(780, 140), (1500, 220)], 0.16, seed=50)
        p2 = _formant_shout(0.24, 245, 185, [(820, 140), (1600, 220)], 0.16, seed=51)
        p3 = _formant_shout(0.36, 265, 160, [(860, 150), (1450, 220)], 0.18, seed=52)
        v = np.concatenate([p1, np.zeros(400, dtype=np.float32), p2, np.zeros(400, dtype=np.float32), p3])
        fx = _energy_sfx(len(v) / sr, 1200, 480, 34, 0.22, seed=53)
        mix = v * 0.72 + fx[: len(v)] * 0.38
    elif slot == 5:  # 236+A Blink Clones: phase warp swoosh + sharp shout
        v = _formant_shout(0.68, 240, 170, [(600, 130), (1950, 240), (2900, 360)], 0.15, seed=60)
        fx = _energy_sfx(0.68, 1900, 340, 45, 0.25, seed=61)
        mix = v * 0.58 + fx * 0.55
    elif slot == 6:  # 626+A Ultimate Super: dramatic charge + soaring resonance!
        p1 = _formant_shout(0.45, 175, 250, [(720, 140), (1320, 200), (2550, 340)], 0.15, seed=70)
        p2 = _formant_shout(0.75, 265, 180, [(860, 160), (1550, 240), (2750, 360)], 0.18, seed=71)
        v = np.concatenate([p1, p2])
        fx = _energy_sfx(len(v) / sr, 280, 1800, 32, 0.30, seed=72)
        mix = v * 0.62 + fx[: len(v)] * 0.52
    else:            # 22+A Heal: harmonic rising chime + serene breath
        t = np.linspace(0.0, 0.76, int(0.76 * sr), dtype=np.float64)
        chime = (
            np.sin(2 * np.pi * 523.25 * t)
            + 0.7 * np.sin(2 * np.pi * 659.25 * t) * (t > 0.12)
            + 0.7 * np.sin(2 * np.pi * 783.99 * t) * (t > 0.24)
            + 0.8 * np.sin(2 * np.pi * 1046.5 * t) * (t > 0.36)
        ) * np.exp(-t * 2.4)
        v = _formant_shout(0.76, 190, 210, [(520, 130), (1650, 230)], 0.08, seed=80)
        mix = (chime.astype(np.float32) * 0.42 + v * 0.55)

    pk = float(np.max(np.abs(mix))) or 1.0
    return encode_mono_f32_to_wav_bytes((mix / pk * 0.94).astype(np.float32), sr=sr)


def compile_project_voice_bank(
    voices_dir: Path,
    voices_cfg: list[dict[str, Any]],
    out_bank_path: Path,
) -> dict[str, Any]:
    """Compile the 8 WAV files in `voices_dir` into hardware-exact 32KB Z80 4-bit DPCM `voice_bank.bin`.
    Auto-scales proportionally only if total encoded bytes exceed 32,736 B.
    Returns rich per-slot diagnostics (duration, bytes, SNR, waveform peaks, bank usage).
    """
    cfg_by_slot = {int(c["slot"]): c for c in (voices_cfg or [])}
    raw_pcms: list[tuple[int, dict[str, Any], np.ndarray, bool]] = []

    any_custom = False
    for meta in VOICE_SLOTS:
        sl = meta["slot"]
        cfg = cfg_by_slot.get(sl, default_voices_config()[sl])
        wp = voices_dir / f"{sl:02d}_{meta['key']}.wav"
        has_file = wp.exists()
        if has_file:
            any_custom = True
            mono, sr = decode_audio_bytes_to_mono_f32(wp.read_bytes())
        else:
            # Synthesize short silent/placeholder pulse only if other slots exist
            mono = np.zeros(800, dtype=np.float32)
            sr = TARGET_SR
        pcm = process_voice_clip(
            mono,
            sr,
            trim_start_ms=float(cfg.get("trim_start_ms", 0)),
            trim_end_ms=float(cfg.get("trim_end_ms", 0)),
            auto_trim_silence=bool(cfg.get("auto_trim_silence", True)),
            pitch_semitones=float(cfg.get("pitch_semitones", 0.0)),
            gain_db=float(cfg.get("gain_db", 0.0)),
            pre_emphasis=float(cfg.get("pre_emphasis", 0.25)),
        )
        raw_pcms.append((sl, cfg, pcm, has_file))

    if not any_custom:
        if out_bank_path.exists():
            out_bank_path.unlink()
        return {
            "ok": True,
            "has_bank": False,
            "total_bytes": 0,
            "max_bytes": MAX_BANK_BYTES,
            "trimmed_scale": 1.0,
            "slots": [
                {
                    **meta,
                    **cfg_by_slot.get(meta["slot"], default_voices_config()[meta["slot"]]),
                    "has_audio": False,
                    "bytes": 0,
                    "duration_s": 0.0,
                    "snr_db": 0.0,
                    "peaks": [0.0] * 48,
                }
                for meta in VOICE_SLOTS
            ],
        }

    # Proportionally cap total payload strictly inside 32,736 bytes if user uploads extra-long audio
    total_est = sum((len(pcm) + 1) // 2 for _, _, pcm, _ in raw_pcms)
    scale = (BUDGET_BYTES - 64) / float(total_est) if total_est > BUDGET_BYTES else 1.0

    clips: list[bytes] = []
    slot_reports: list[dict[str, Any]] = []
    for meta, (sl, cfg, pcm, has_file) in zip(VOICE_SLOTS, raw_pcms):
        if scale < 1.0 and has_file:
            keep = max(400, int(len(pcm) * scale))
            pcm = pcm[:keep].copy()
            fn = min(120, len(pcm))
            pcm[-fn:] *= np.linspace(1.0, 0.0, fn, dtype=np.float32)
        dpcm, dec_u8 = encode_dpcm_4bit(pcm)
        dec_f = (dec_u8.astype(np.float32) - 128.0) / 128.0
        m = min(len(pcm), len(dec_f))
        ref = pcm[:m]
        noise = ref - dec_f[:m]
        snr = float(10.0 * np.log10((float(np.mean(ref ** 2)) + 1e-9) / (float(np.mean(noise ** 2)) + 1e-9))) if has_file else 0.0
        clips.append(dpcm)
        slot_reports.append({
            **meta,
            "label": cfg.get("label", meta["name"]),
            "trim_start_ms": cfg.get("trim_start_ms", 0),
            "trim_end_ms": cfg.get("trim_end_ms", 0),
            "gain_db": cfg.get("gain_db", 0.0),
            "pitch_semitones": cfg.get("pitch_semitones", 0.0),
            "pre_emphasis": cfg.get("pre_emphasis", 0.25),
            "auto_trim_silence": cfg.get("auto_trim_silence", True),
            "has_audio": has_file,
            "bytes": len(dpcm),
            "duration_s": round(len(dpcm) / 4000.0, 2),
            "snr_db": round(snr, 1),
            "peaks": compute_waveform_peaks(dec_f, 48),
        })

    bank = bytearray()
    cur_off = 0x8000 + DIR_SIZE
    for dpcm in clips:
        bank.extend(struct.pack("<HH", cur_off, len(dpcm)))
        cur_off += len(dpcm)
    for dpcm in clips:
        bank.extend(dpcm)

    assert len(bank) <= MAX_BANK_BYTES, f"Z80 Voice Bank overflow: {len(bank)} > {MAX_BANK_BYTES}"
    out_bank_path.write_bytes(bytes(bank))
    return {
        "ok": True,
        "has_bank": True,
        "total_bytes": len(bank),
        "max_bytes": MAX_BANK_BYTES,
        "usage_pct": round(len(bank) * 100.0 / MAX_BANK_BYTES, 1),
        "trimmed_scale": round(scale, 3),
        "slots": slot_reports,
    }


def preview_slot_wav_bytes(
    voices_dir: Path,
    slot_cfg: dict[str, Any],
    slot: int,
    mode: str = "dpcm",
    wav_filename: str | None = None,
) -> bytes:
    """Return browser-playable WAV bytes for a slot: either processed raw 8kHz (`raw`) or authentic MD Z80 4-bit DPCM (`dpcm`)."""
    if wav_filename:
        wp = voices_dir / wav_filename
        label = slot_cfg.get("label", f"槽位 #{slot}")
    else:
        meta = VOICE_SLOTS[slot]
        wp = voices_dir / f"{slot:02d}_{meta['key']}.wav"
        label = meta["name"]
    if not wp.exists():
        raise FileNotFoundError(f"语音槽位 #{slot} ({label}) 尚未上传音频")
    mono, sr = decode_audio_bytes_to_mono_f32(wp.read_bytes())
    pcm = process_voice_clip(
        mono,
        sr,
        trim_start_ms=float(slot_cfg.get("trim_start_ms", 0)),
        trim_end_ms=float(slot_cfg.get("trim_end_ms", 0)),
        auto_trim_silence=bool(slot_cfg.get("auto_trim_silence", True)),
        pitch_semitones=float(slot_cfg.get("pitch_semitones", 0.0)),
        gain_db=float(slot_cfg.get("gain_db", 0.0)),
        pre_emphasis=float(slot_cfg.get("pre_emphasis", 0.25)),
    )
    if mode == "raw":
        return encode_mono_f32_to_wav_bytes(pcm, sr=TARGET_SR)
    dpcm, _ = encode_dpcm_4bit(pcm)
    dec = decode_dpcm_4bit(dpcm)
    return encode_mono_f32_to_wav_bytes(dec, sr=TARGET_SR)


def compile_custom_voice_subset(
    voices_dir: Path,
    slot_specs: list[dict[str, Any]],
    voices_cfg: list[dict[str, Any]],
) -> tuple[bytes, dict[int, int], dict[int, dict[str, Any]], float]:
    """Compile ONLY user-uploaded custom WAV overrides for a Vanilla Mod into a compact <=32KB Z80 DPCM bank.

    ZERO vanilla ROM audio bytes are included! Untouched slots are omitted from the bank so `mod_patcher.py`
    leaves their original 1994 ROM Z80 descriptors completely intact.
    Returns `(bank_bytes, slot_to_dir_idx, per_slot_diag, trimmed_scale)`.
    """
    cfg_by_slot = {int(c["slot"]): c for c in (voices_cfg or []) if isinstance(c, dict) and "slot" in c}
    custom_items: list[tuple[int, dict[str, Any], dict[str, Any], np.ndarray]] = []
    for sp in slot_specs:
        sl = int(sp["slot"])
        wp = voices_dir / str(sp["filename"])
        if not wp.exists():
            continue
        cfg = cfg_by_slot.get(sl, {
            "slot": sl,
            "key": sp["key"],
            "label": sp.get("name", f"槽位 #{sl}"),
            "trim_start_ms": 0,
            "trim_end_ms": 0,
            "gain_db": 0.0,
            "pitch_semitones": 0.0,
            "pre_emphasis": 0.25,
            "auto_trim_silence": True,
        })
        mono, sr = decode_audio_bytes_to_mono_f32(wp.read_bytes())
        pcm = process_voice_clip(
            mono,
            sr,
            trim_start_ms=float(cfg.get("trim_start_ms", 0)),
            trim_end_ms=float(cfg.get("trim_end_ms", 0)),
            auto_trim_silence=bool(cfg.get("auto_trim_silence", True)),
            pitch_semitones=float(cfg.get("pitch_semitones", 0.0)),
            gain_db=float(cfg.get("gain_db", 0.0)),
            pre_emphasis=float(cfg.get("pre_emphasis", 0.25)),
        )
        custom_items.append((sl, sp, cfg, pcm))

    if not custom_items:
        return b"", {}, {}, 1.0

    dir_bytes = len(custom_items) * 4
    budget = MAX_BANK_BYTES - dir_bytes
    total_est = sum((len(pcm) + 1) // 2 for _, _, _, pcm in custom_items)
    scale = (budget - 64) / float(total_est) if total_est > budget else 1.0

    clips: list[bytes] = []
    slot_to_dir_idx: dict[int, int] = {}
    per_slot_diag: dict[int, dict[str, Any]] = {}
    for dir_idx, (sl, sp, cfg, pcm) in enumerate(custom_items):
        if scale < 1.0:
            keep = max(400, int(len(pcm) * scale))
            pcm = pcm[:keep].copy()
            fn = min(120, len(pcm))
            pcm[-fn:] *= np.linspace(1.0, 0.0, fn, dtype=np.float32)
        dpcm, dec_u8 = encode_dpcm_4bit(pcm)
        dec_f = (dec_u8.astype(np.float32) - 128.0) / 128.0
        m = min(len(pcm), len(dec_f))
        ref = pcm[:m]
        noise = ref - dec_f[:m]
        snr = float(10.0 * np.log10((float(np.mean(ref ** 2)) + 1e-9) / (float(np.mean(noise ** 2)) + 1e-9)))
        clips.append(dpcm)
        slot_to_dir_idx[sl] = dir_idx
        per_slot_diag[sl] = {
            "bytes": len(dpcm),
            "duration_s": round(len(dpcm) / 4000.0, 2),
            "snr_db": round(snr, 1),
            "peaks": compute_waveform_peaks(dec_f, 48),
        }

    bank = bytearray()
    cur_off = 0x8000 + dir_bytes
    for dpcm in clips:
        bank.extend(struct.pack("<HH", cur_off, len(dpcm)))
        cur_off += len(dpcm)
    for dpcm in clips:
        bank.extend(dpcm)

    assert len(bank) <= MAX_BANK_BYTES, f"Z80 Voice Bank overflow: {len(bank)} > {MAX_BANK_BYTES}"
    return bytes(bank), slot_to_dir_idx, per_slot_diag, round(scale, 3)
