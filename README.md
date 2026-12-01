# ZeroManaHQ — Viral Reel & YouTube Shorts Studio

Automated **Local + Cloud** pipeline for generating, editing, quality-scoring, and publishing `1080x1920` YouTube Shorts from:
- **AI Recreate (`ai-recreate`)**: 100% original Hindi narration + Cloudflare Flux AI manga panels.
- **Reel / Video Remix (`remix-transform`)**: Instagram Reel / YouTube / TikTok URLs or local clips in `RAW footage/` with **Hindi Voiceover + BGM** *(YPP-safe)* or **Original English Dub + Whisper Captions + BGM**.
- **Manga → Short (`manga-to-short`)**: Folder of manga pages/panels or `.cbz` archive → smart-sliced, Ken Burns animated motion-comic Short.

---

## Core Open-Source Stack
- **HyperFrames** (`hyperframes`) — Deterministic HTML/CSS/GSAP transparent kinetic hook overlays
- **FFmpeg** (`h264_nvenc` GPU / `libx264` CPU) — Beat-synced cuts, `9:16` framing, `sidechaincompress` BGM ducking, CFR normalization
- **Faster-Whisper** (`faster-whisper`) — Word-level `.ass` captions for English Dub & voiceovers
- **Edge TTS** (`edge-tts`) — Fast Hindi voiceovers (`hi-IN-MadhurNeural`)
- **PySceneDetect + OpenCV + Librosa** — Hard-cut detection, smart face-centered `9:16` cropping, and BGM beat detection
- **Gemini Vision 3-Stage QC** (`quality_rater.py`) — Scores **Beginning (0–3s)**, **Middle**, and **Output** (`1–10`) and gates uploads `< 7`

---

## Folder Structure

| Folder / File | Purpose |
| :--- | :--- |
| `RAW footage/` | Local source videos (`.mp4`/`.mkv`) or manga chapter folders / `.cbz` archives |
| `STYLE refrence/` | Reference Reels + `style_profile.json` + `bgm/*.mp3` + logos & `video_watermark.png` |
| `export/` | Rendered `1080x1920` Shorts (`.mp4`), thumbnails (`_thumb.jpg`), and SEO/QC metadata (`.json`) |
| `studio_control.py` | Local Apple-style Control Center (`http://127.0.0.1:8766/`) with Storyboard Editor & 3-Stage QC |
| `transformer_agent.py` | Core CLI & orchestrator (`ai-recreate`, `remix-transform`, `manga-to-short`) |
| `manga_converter.py` | Smart manga page slicer + Ken Burns motion-comic renderer |
| `media_pipeline.py` | BGM discovery/ducking, Whisper `.ass` captions, HyperFrames hook, face crop, cache pruning |
| `style_analyzer.py` | Analyzes reference Reels in `STYLE refrence/` into `style_profile.json` |
| `quality_rater.py` | Gemini Vision 3-Stage QC rater with PyAV/FFmpeg technical fallback |
| `app.py` | Cloud Gradio Web UI for Hugging Face Spaces |
| `.github/workflows/make-video.yml` | Cloud GitHub Actions workflow (`workflow_dispatch`) |

---

## Quick Start (Local Windows / Linux)

```powershell
# 1. Install Python dependencies & HyperFrames
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
npm install -g hyperframes

# 2. Configure .env
Copy-Item .env.example .env
# Add GEMINI_API_KEY, CF_ACCOUNT_ID, CF_API_TOKEN, and run:
.venv\Scripts\python.exe setup_oauth.py

# 3. Launch Control Center
.venv\Scripts\python.exe studio_control.py --port 8766 --open
```

### CLI Examples

```powershell
# Remix an Instagram Reel (Hindi VO + BGM ducking)
.venv\Scripts\python.exe transformer_agent.py --mode remix-transform --url "https://www.instagram.com/reel/..." --topic auto --mirror

# Remix with Original English Dub + Whisper Captions + BGM
.venv\Scripts\python.exe transformer_agent.py --mode remix-transform --url "https://www.instagram.com/reel/..." --audio-mode english-dub --bgm auto

# Convert Manga chapter folder or .cbz to Short
.venv\Scripts\python.exe transformer_agent.py --mode manga-to-short --input "RAW footage\chapter_01" --topic "Black Clover Manga Recap"
```
