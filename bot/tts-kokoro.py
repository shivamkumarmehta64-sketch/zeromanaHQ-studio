#!/usr/bin/env python3
"""ZENKURO Kokoro TTS (preferred voice chain per roadmap doctrine).
Tries kokoro-onnx / kokoro package if installed; else exits 10 so the
Node orchestrator falls back to offline Windows TTS (bot/tts.ps1).
Usage: python bot/tts-kokoro.py --text "..." --out out/voice.wav [--voice af_heart] [--speed 1.0]
Setup (optional, one-time): pip install kokoro-onnx soundfile
  + download kokoro-v1.0.onnx & voices-v1.0.bin into bot/models/
"""
import argparse, os, sys

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--text', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--voice', default='am_adam')
    ap.add_argument('--speed', type=float, default=1.06)
    ap.add_argument('--lang', default='en-us')
    args = ap.parse_args()

    try:
        from kokoro_onnx import Kokoro
        import soundfile as sf
    except Exception as e:
        print(f'KOKORO_UNAVAILABLE: {e}', file=sys.stderr)
        return 10

    here = os.path.dirname(os.path.abspath(__file__))
    model = os.path.join(here, 'models', 'kokoro-v1.0.onnx')
    voices = os.path.join(here, 'models', 'voices-v1.0.bin')
    if not (os.path.exists(model) and os.path.exists(voices)):
        print('KOKORO_MODELS_MISSING: bot/models/kokoro-v1.0.onnx + voices-v1.0.bin required', file=sys.stderr)
        return 10

    kokoro = Kokoro(model, voices)
    samples, sr = kokoro.create(args.text, voice=args.voice, speed=args.speed, lang=args.lang)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    sf.write(args.out, samples, sr)
    print(f'KOKORO_OK: {args.out} ({sr}Hz)')
    return 0

if __name__ == '__main__':
    sys.exit(main())
