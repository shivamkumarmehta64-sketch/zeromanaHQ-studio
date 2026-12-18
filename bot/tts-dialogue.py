#!/usr/bin/env python3
"""ZENKURO Multi-Speaker Kokoro Dialogue Stitcher
Reads a story JSON list of turns [{speaker, voice, speed, pauseAfter, spoken}],
synthesizes each line with Kokoro-82M using its assigned character voice,
stitches them into one continuous 44.1kHz mono WAV (extending/padding cleanly to
>= min_dur if needed), and writes exact per-turn start/end timestamps to timing JSON.

Usage:
  python bot/tts-dialogue.py --turns out/story.json --out-wav out/dialogue.wav --out-timing out/timing.json [--min-dur 52] [--max-dur 58]
"""
import argparse
import json
import os
import sys
import numpy as np
import soundfile as sf


def resample_linear(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(samples) == 0:
        return samples.astype(np.float32)
    ratio = dst_sr / src_sr
    out_len = max(1, int(round(len(samples) * ratio)))
    xp = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    xq = np.linspace(0.0, 1.0, out_len, endpoint=False)
    return np.interp(xq, xp, samples).astype(np.float32)


def trim_silence(samples: np.ndarray, sr: int, thresh: float = 0.008) -> np.ndarray:
    idx = np.where(np.abs(samples) > thresh)[0]
    if len(idx) == 0:
        return samples
    pad = int(0.04 * sr)
    lo = max(0, int(idx[0]) - pad)
    hi = min(len(samples), int(idx[-1]) + pad)
    return samples[lo:hi]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--turns', required=True)
    ap.add_argument('--out-wav', required=True)
    ap.add_argument('--out-timing', required=True)
    ap.add_argument('--min-dur', type=float, default=51.0)
    ap.add_argument('--max-dur', type=float, default=58.5)
    ap.add_argument('--sr', type=int, default=44100)
    args = ap.parse_args()

    from kokoro_onnx import Kokoro
    here = os.path.dirname(os.path.abspath(__file__))
    kokoro = Kokoro(
        os.path.join(here, 'models', 'kokoro-v1.0.onnx'),
        os.path.join(here, 'models', 'voices-v1.0.bin'),
    )
    available = set(kokoro.get_voices())

    with open(args.turns, 'r', encoding='utf-8') as f:
        turns = json.load(f)

    pieces = []
    timings = []
    cursor = 0.20  # tiny 200ms punch-in so frame 0 opens cleanly
    pieces.append(np.zeros(int(cursor * args.sr), dtype=np.float32))

    for idx, turn in enumerate(turns):
        voice = turn.get('voice', 'am_onyx')
        if voice not in available:
            voice = 'am_onyx'
        speed = float(turn.get('speed', 1.04))
        text = str(turn.get('spoken', '')).strip()
        pause = float(turn.get('pauseAfter', 0.38))

        raw, k_sr = kokoro.create(text, voice=voice, speed=speed, lang='en-us')
        clip = resample_linear(trim_silence(np.asarray(raw, dtype=np.float32), k_sr), k_sr, args.sr)

        # Normalize each speaker clip gently so character voices match perceived volume
        rms = float(np.sqrt(np.mean(clip ** 2))) if len(clip) else 0.0
        if rms > 1e-4:
            clip = np.clip(clip * (0.14 / rms), -0.92, 0.92).astype(np.float32)

        dur = len(clip) / args.sr
        start = round(cursor, 3)
        end = round(cursor + dur, 3)
        timings.append({
            'index': idx,
            'speaker': turn.get('speaker', 'NARRATOR'),
            'voice': voice,
            'spoken': text,
            'start': start,
            'end': end,
            'duration': round(dur, 3),
        })
        pieces.append(clip)
        cursor += dur
        if pause > 0:
            pieces.append(np.zeros(int(pause * args.sr), dtype=np.float32))
            cursor += pause

    # Ensure total duration meets min_dur (add dramatic tail breath if needed, or clamp to max_dur)
    if cursor < args.min_dur:
        extra = args.min_dur - cursor
        pieces.append(np.zeros(int(extra * args.sr), dtype=np.float32))
        cursor = args.min_dur

    full = np.concatenate(pieces)
    max_samples = int(args.max_dur * args.sr)
    if len(full) > max_samples:
        full = full[:max_samples]
        cursor = args.max_dur

    os.makedirs(os.path.dirname(os.path.abspath(args.out_wav)), exist_ok=True)
    sf.write(args.out_wav, full, args.sr)
    os.makedirs(os.path.dirname(os.path.abspath(args.out_timing)), exist_ok=True)
    with open(args.out_timing, 'w', encoding='utf-8') as f:
        json.dump({'duration': round(cursor, 2), 'sr': args.sr, 'turns': timings}, f, indent=2)

    print(f'DIALOGUE_OK: {args.out_wav} ({cursor:.2f}s, {len(timings)} turns) -> {args.out_timing}')


if __name__ == '__main__':
    main()
