# AI Anime Shorts Auto-Clipper

Free, local pipeline built with **FFmpeg**, **Edge-TTS**, and **Faster-Whisper** to produce monetization-safe 1080x1920 YouTube Shorts.

## Quick Start

1. Drop your raw *Black Clover*, *Tokyo Revengers*, or trending anime clip into `d:\youtubechannel\raw_videos\`.
2. Run:

```powershell
cd d:\youtubechannel\auto_clipper
uv run python run.py `
  --input "..\raw_videos\black_clover.mp4" `
  --anime "Black Clover" `
  --title "Why Yami's Dark Magic Broke Every Rule in Black Clover" `
  --script "Everyone thought Yami's Dark Magic was too slow, until he created Dimension Slash and cut straight through space itself." `
  --start 12
```

3. Find your rendered `1080x1920` `.mp4` Short and `.json` SEO metadata in `d:\youtubechannel\output_shorts\`.
