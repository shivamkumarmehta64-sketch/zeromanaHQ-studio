# ZeroManaHQ — AI YouTube Studio & Automated Video Editor

Desktop + Web Studio (`pywebview` / FastAPI) for analyzing your YouTube channel, researching anime trends, studying reference videos, and rendering `9:16` Shorts & `16:9` recap videos. Processing or changing a video does not grant usage rights or guarantee copyright clearance.

---

## Core Modules

| File / Folder | Purpose |
| :--- | :--- |
| `studio_desktop.py` + `desktop_ui/` | YT Studio–inspired Desktop & Web app (Dashboard, Create & Edit, Content, Trends, Settings) |
| `ZeroManaHQ_Studio.bat` | One-click Windows launcher for the native Desktop Studio |
| `yt_research_engine.py` | YouTube channel analytics, anime trend search (`yt-dlp`), & Gemini Vision Reel/video study |
| `copyright_guard.py` | Heuristic pre-flight checks and private-upload status inspection; not a legal clearance or Content ID guarantee |
| `transformer_agent.py` | Core video orchestrator (`remix-transform`, `longform-recap`, `manga-to-short`, `ai-recreate`) |
| `hermes_agent.py` | Original AI Hindi script + Cloudflare Flux manga panel + Edge-TTS/gTTS generator |
| `manga_converter.py` | Smart manga page / `.cbz` slicer + Ken Burns motion-comic renderer |
| `media_pipeline.py` | BGM ducking, Faster-Whisper `.ass` captions, HyperFrames hook, face crop, cache pruning |
| `quality_rater.py` | Gemini Vision 3-Stage QC rater with PyAV technical fallback |
| `style_analyzer.py` | Analyzes reference Reels in `STYLE refrence/` into `style_profile.json` |
| `google_auth.py` / `youtube_uploader.py` / `drive_uploader.py` | OAuth 2.0 private-first YouTube & Google Drive uploaders |
| `app.py` | Cloud Gradio UI for Hugging Face Spaces |

---

## Quick Start

```powershell
# 1. Install Python dependencies
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# 2. Configure .env (copy from .env.example and add GEMINI_API_KEY, CF_ACCOUNT_ID, CF_API_TOKEN)
Copy-Item .env.example .env
.venv\Scripts\python.exe setup_oauth.py
# Optional: enable live YouTube Studio editing and Analytics separately
.venv\Scripts\python.exe setup_oauth.py --profile studio

# 3. Launch Desktop Studio (or pass --web for browser mode)
.venv\Scripts\python.exe studio_desktop.py
```

The standard OAuth profile grants Google Drive file access and YouTube uploads.
The separate `studio` profile grants live YouTube management and Analytics access.
You can authorize the Studio profile later from **Settings → Authorize Studio + Analytics**.

## Headless GitHub Actions renderer

`headless_render.py` provides a non-interactive adapter for the ZENKURO Shorts
orchestrator. It renders a vertical MP4, thumbnail, technical/QC report, and
asset-provenance manifest without invoking this repository's Drive or YouTube
uploaders:

```bash
python headless_render.py \
  --topic "Asta's turning point" \
  --style dark-anime-motivation \
  --output-dir ../output
```

The runner needs Python 3.11, FFmpeg, and the dependencies in `requirements.txt`.
Set `GEMINI_API_KEY`, `CF_ACCOUNT_ID`, and `CF_API_TOKEN` only when using those
optional free-tier inference providers. Provider quotas and terms can change.
The adapter records the actual image provider/model, TTS provider/voice, and
soundtrack source in `renderer-manifest.json` and `asset-rights-manifest.json`.
Only exact, repository-backed local generators are marked verified:
`ZeroManaHQ procedural art` with model `procedural-manga-frame-v1`,
FFmpeg `lavfi` sine-wave soundtracks with a recognized `media_pipeline.py`
generator reference, and the `hermes_viral_template` script template. Cloudflare
or other remote model output, custom media, and all voice providers remain
`unverified` until their specific rights are documented. Edge TTS is a remote
Microsoft service; a free client or neural voice does not establish commercial
rights to generated speech. Its service-terms URL is recorded for human review.
The local artwork is original procedural art, not a licensed character or a
substitute for rights review of any other source.

Hindi subtitle cues use Edge TTS word boundaries only when they cover every
spoken Hindi token; otherwise the Hindi script tokens are aligned proportionally
across the segment's actual audio duration. Captions are exported in `.ass` with
DejaVu Sans for Devanagari rendering. Review the rendered captions and voice
timing in the artifact before approving publication.

## Antigravity licensed-source workflow

The Antigravity CLI can inspect channel analytics, create a vertical edit with AI-generated metadata, and optionally stage it as a **private** YouTube upload. Confirm that you own or have permission to use every included video and audio element before processing. The workflow preserves source framing and adds source attribution; it does not remove creator watermarks or promise that a video will avoid a claim.

```powershell
.venv\Scripts\python.exe antigravity_cli.py run "D:\videos\licensed-source.mp4" --confirm-rights --upload
.venv\Scripts\python.exe antigravity_cli.py channel
```

Uploads from this workflow are private and unscheduled for manual review. Review the rights, claims, metadata, and YouTube processing results before publishing.
