#!/usr/bin/env python3
"""
ZENKURO Procedural Dark-Phonk Music & Beat-Synced SFX Synthesizer (100% Original / Zero Content ID)
Generates a 128 BPM dark minor sub-bass + atmospheric pad + pre-drop silence breath +
hook_slam / whoosh_cut / sub_bass_drop hits aligned to exact scene beat timestamps.

Usage:
  python bot/audio-synth.py --out 01-INPUT/audio/generated/job-bed.wav --dur 19 --beats 0,1.8,5.2,12.2,16.6 --drop 12.2
"""
import argparse
import os
import numpy as np
import soundfile as sf


def env_exp(n: int, sr: int, decay_s: float) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / sr
    return np.exp(-t / max(1e-4, decay_s))


def synth_hook_slam(sr: int) -> np.ndarray:
    n = int(0.65 * sr)
    t = np.arange(n, dtype=np.float32) / sr
    freq = 135.0 * np.exp(-t * 9.0) + 42.0
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    thump = np.sin(phase) * env_exp(n, sr, 0.22)
    rng = np.random.default_rng(42)
    crack = rng.normal(0, 1, n).astype(np.float32) * env_exp(n, sr, 0.035) * 0.45
    return np.tanh((thump + crack) * 1.4) * 0.85


def synth_whoosh(sr: int, dur: float = 0.34) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, n).astype(np.float32)
    # Simple moving-average smoothing swept across time for airy whoosh
    win = np.sin(np.pi * t / dur) ** 1.6
    smooth = np.convolve(noise, np.ones(18, dtype=np.float32) / 18.0, mode="same")
    tone = np.sin(2.0 * np.pi * (180.0 + 420.0 * (t / dur)) * t) * 0.12
    return (smooth * 0.55 + tone) * win


def synth_sub_drop(sr: int) -> np.ndarray:
    n = int(1.35 * sr)
    t = np.arange(n, dtype=np.float32) / sr
    freq = 95.0 * np.exp(-t * 2.8) + 36.0
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    sub = np.sin(phase) * env_exp(n, sr, 0.55)
    harm = np.sin(phase * 2.0) * 0.22 * env_exp(n, sr, 0.25)
    return np.tanh((sub + harm) * 1.5) * 0.9


def synth_slash_clang(sr: int) -> np.ndarray:
    n = int(0.42 * sr)
    t = np.arange(n, dtype=np.float32) / sr
    ring = (
        0.55 * np.sin(2.0 * np.pi * 1480.0 * t)
        + 0.35 * np.sin(2.0 * np.pi * 2210.0 * t)
        + 0.25 * np.sin(2.0 * np.pi * 3190.0 * t)
    ) * env_exp(n, sr, 0.14)
    rng = np.random.default_rng(19)
    air = rng.normal(0, 1, n).astype(np.float32) * env_exp(n, sr, 0.04) * 0.4
    return np.tanh((ring + air) * 1.3) * 0.65


def synth_bed(dur: float, sr: int, bpm: float, beats: list[float], drop_sec: float) -> np.ndarray:
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float32) / sr
    stereo = np.zeros((n, 2), dtype=np.float32)

    # 1) Dark minor drone/pad (C#2 + G#2 + E3 detuned stereo width)
    f_root = 69.30  # C#2
    pad_l = (
        0.24 * np.sin(2.0 * np.pi * f_root * t)
        + 0.14 * np.sin(2.0 * np.pi * (f_root * 1.498) * t)
        + 0.08 * np.sin(2.0 * np.pi * (f_root * 2.378) * t + 0.4)
    )
    pad_r = (
        0.24 * np.sin(2.0 * np.pi * (f_root * 1.003) * t + 0.2)
        + 0.14 * np.sin(2.0 * np.pi * (f_root * 1.501) * t + 0.5)
        + 0.08 * np.sin(2.0 * np.pi * (f_root * 2.382) * t)
    )
    # Slow tension swell
    swell = 0.65 + 0.35 * np.sin(2.0 * np.pi * t / max(4.0, dur / 2.0))
    stereo[:, 0] += pad_l * swell
    stereo[:, 1] += pad_r * swell

    # 2) 128 BPM kick & dark pulse grid
    beat_sec = 60.0 / bpm
    kick_len = int(0.18 * sr)
    kt = np.arange(kick_len, dtype=np.float32) / sr
    kick_wave = np.sin(2.0 * np.pi * np.cumsum(110.0 * np.exp(-kt * 16.0) + 45.0) / sr) * env_exp(kick_len, sr, 0.07)
    pos = 0.0
    while pos < dur - 0.1:
        idx = int(pos * sr)
        end = min(n, idx + kick_len)
        k_slice = kick_wave[: end - idx] * 0.42
        stereo[idx:end, 0] += k_slice
        stereo[idx:end, 1] += k_slice
        pos += beat_sec

    # 3) Intentional pre-drop breath (silence music bed 220ms before major drop!)
    if 0.5 < drop_sec < dur - 0.5:
        b_start = max(0, int((drop_sec - 0.22) * sr))
        b_end = int(drop_sec * sr)
        fade_len = max(1, int(0.03 * sr))
        stereo[b_start:b_end] *= 0.04
        if b_start >= fade_len:
            ramp = np.linspace(1.0, 0.04, fade_len, dtype=np.float32)[:, None]
            stereo[b_start - fade_len : b_start] *= ramp

    # 4) Place tactile SFX hits on visual beats
    slam = synth_hook_slam(sr)
    whoosh = synth_whoosh(sr)
    sub_drop = synth_sub_drop(sr)
    slash = synth_slash_clang(sr)

    def mix_sfx(at_sec: float, wave: np.ndarray, gain: float, pan: float = 0.0):
        idx = max(0, int(at_sec * sr))
        end = min(n, idx + len(wave))
        if end <= idx:
            return
        seg = wave[: end - idx] * gain
        l_g = np.sqrt(max(0.0, 0.5 - pan * 0.5)) * 1.2
        r_g = np.sqrt(max(0.0, 0.5 + pan * 0.5)) * 1.2
        stereo[idx:end, 0] += seg * l_g
        stereo[idx:end, 1] += seg * r_g

    for i, b in enumerate(beats):
        if i == 0:
            mix_sfx(b, slam, 0.85, 0.0)
        elif abs(b - drop_sec) < 0.25:
            mix_sfx(b, sub_drop, 0.95, 0.0)
            mix_sfx(b, slash, 0.65, 0.0)
        elif i % 3 == 0:
            mix_sfx(b, slash, 0.45, 0.2 if i % 2 else -0.2)
            mix_sfx(max(0.0, b - 0.08), whoosh, 0.42, -0.25 if i % 2 else 0.25)
        else:
            mix_sfx(max(0.0, b - 0.08), whoosh, 0.45, -0.25 if i % 2 else 0.25)

    # Fade in 20ms, fade out 350ms for seamless loop feel
    fi = min(n, int(0.02 * sr))
    fo = min(n, int(0.35 * sr))
    stereo[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    stereo[-fo:] *= np.linspace(1.0, 0.15, fo, dtype=np.float32)[:, None]
    return np.clip(np.tanh(stereo * 1.05), -0.95, 0.95)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--dur", type=float, default=19.0)
    ap.add_argument("--bpm", type=float, default=128.0)
    ap.add_argument("--beats", default="0,1.8,5.2,12.2,16.6")
    ap.add_argument("--drop", type=float, default=12.2)
    args = ap.parse_args()

    beats = [float(x) for x in args.beats.split(",") if x.strip()]
    sr = 44100
    audio = synth_bed(args.dur, sr, args.bpm, beats, args.drop)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    sf.write(args.out, audio, sr)
    print(f"AUDIO_SYNTH_OK: {args.out} ({args.dur:.1f}s, {args.bpm:.0f} BPM, beats={beats})")


if __name__ == "__main__":
    main()
