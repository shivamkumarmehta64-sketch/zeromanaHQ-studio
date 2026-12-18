# ZENKURO Automation Runbook — @ZenkuroAnime

## Folder zones (where things go)
- **`01-INPUT/` — drop files here:** `raw-video/` (your clips), `style-reference/` (style frames + reference videos, incl. the 7 Alamin clips), `audio/`, `scripts/`. Run `node bot/inbox.mjs` to see new drops.
- **`02-WORK/` — engine room (don't hand-edit):** pipeline scratch (`work/`, also `out/`), `tools/`, `move-log.txt`.
- **`03-OUTPUT/` — watch finished videos here:** `final/` (upload-ready MP4s, auto-mirrored by Publisher), `previews/`, `posters/`, `captions/`.
Old paths still work: `out/` → `02-WORK/work`, `analysis/` → `01-INPUT/style-reference` (junctions).

Status: **working, dry-run safe by default.** Proven on this PC: plan → rights gate →
Remotion render (1080×1920, 30fps, 19s, H.264) → Drive dry-run → publish queue.
Nothing uploads to YouTube automatically — publish stays behind human approval.

## One-time setup (you do these; browser sign-ins only you can do)
1. **Google Drive (rclone):** in a NEW PowerShell:
   ```
   rclone config
   # n (new) → name: gdrive → storage: drive → leave client_id/secret blank
   # → scope: drive (full, #1) → sign in with your @ZenkuroAnime Gmail
   rclone lsd gdrive:
   ```
2. **Remotion deps:** already installed (`bot/remotion/node_modules`). Reinstall if needed:
   `cd bot/remotion; npm install`
3. **n8n (optional scheduler):** import `n8n/zenkuro-monetization-automation.json`,
   set env vars from `.env.example`, keep **inactive** + `dry_run=true` until a manual test passes.

## Daily commands (from workspace root)
```
# Animation Studio (01→06): Director → Writer(+voice) → Cast → Animate → Edit → Publish
node bot/studio.mjs --rank 1                  # full 6-agent chain, dry-run (uploads nothing)
node bot/studio.mjs --rank 1 --tts --render   # + Kokoro-if-present else Windows voice + scene MP4 + editor mux
node bot/studio.mjs --tts --render --burn-captions            # + captions burned into the frame (safe-zone style)
node bot/studio.mjs --idea "Your viral idea" --tts --render   # custom idea instead of blueprint
node bot/studio.mjs --tts --render --live-drive               # + real Drive upload (needs rclone gdrive)
node bot/harvest.mjs                          # due analytics slots (+2h/24h/48h/7d); --fetch needs YOUTUBE_API_KEY
powershell -ExecutionPolicy Bypass -File bot/install-schedule.ps1  # daily 09:00 plan-only Task Scheduler job
node bot/batch.mjs --ranks 1,2,3 --tts --render --burn-captions    # multi-rank batch (Publisher caps enforced)
node bot/stock-pack.mjs --days 7              # 7-day franchise-balanced plan -> data/stock-pack.json (45/35/20)
node bot/title-auditor.mjs "Your title #Shorts" [--fix]           # <=52 chars, single trailing #Shorts, no spam/caps
node bot/zenkuro-day.mjs [--tts --render --burn-captions]          # ONE-COMMAND DAY: inbox->plan->produce->report
node bot/process-raw.mjs "01-INPUT/raw-video/my-clip.mp4" --mode blur-pad --rights mine   # your raw clip -> 9:16 Editor-ready
node bot/healthcheck.mjs                        # morning sweep (tools/zones/deps/ledger) — 0 critical = ready
node bot/qa-report.mjs [--ocr]                  # spec-check every final in 03-OUTPUT/final -> qa-report.json
powershell -ExecutionPolicy Bypass -File bot/backup.ps1   # timestamped config+data zip in 02-WORK/backups/

# Legacy single-blueprint pipeline (still works)
node bot/planner.mjs --rank 1
node bot/pipeline.mjs --rank 1 --tts --render
node bot/drive-upload.mjs out --folder ZENKURO/Previews          # Drive dry-run (plan only)
node bot/drive-upload.mjs out --folder ZENKURO/Previews --live   # real upload (needs step 1)
node bot/monetization-tracker.mjs --subs 108 --watch-hours 120 --shorts-views90 150000
```

## Pipeline stages (Animation Studio agents)
1. **01 DIRECTOR** (`bot/director.mjs`) — idea/blueprint → story outline, EP.01-03, SC.01-03 storyboard.
2. **02 WRITER** (`bot/writer.mjs` + `bot/tts.ps1`) — HOOK/PROBLEM/BUILD/RESULT/CTA timed script, dialogue, SRT; offline Windows voice (`--tts`).
3. **03 CHARACTER DESIGNER** (`bot/character-designer.mjs`) — consistent original cast pack (`data/characters/zenkuro-cast.json`, 10+ expressions).
4. **04 ANIMATOR** (`bot/remotion/src/SceneShort.tsx`, `--render`) — per-scene camera moves; temp pinned to `out/remotion-temp` (host quirk, proven fix).
5. **05 EDITOR** (`bot/editor.mjs`) — ffmpeg voice mux → `<job>_final.mp4` + `out/script.srt` + `out/edit-report.json`.
6. **06 PUBLISHER** (`bot/publisher.mjs`) — cadence caps (≤3/day), platform packages, harvest ledger (`data/performance-ledger.json`).
Plus: **rights gate** (`bot/rights-gate.mjs`) before render/upload; **Drive** (`bot/drive-upload.mjs`, proofing shelf, `--live-drive`); **queue** (`bot/publish-queue.mjs`, manual YouTube gate).

## Gates (non-negotiable)
- No raw copyrighted anime clips — original motion graphics / verified licensed assets only.
- Drive ≠ publish. Preview in Drive → human approval → upload in YouTube Studio.
- `dry_run=true` / inactive workflow until the full chain passes locally.

## Known limits
- Voice: Kokoro-first interface (`bot/tts-kokoro.py`, needs `pip install kokoro-onnx soundfile` + models in `bot/models/`) with automatic offline Windows TTS fallback — verified exit-10 fallback path.
- Caption burn-in verified via OCR (HOOK/BUILD frames). Editor fix: relative `out/burn.srt` (absolute `C:/` paths break ffmpeg filter parsing).
- 16:9 recap composition (`Short16x9`) exists; Manim diagrams not yet wired.
- n8n Drive node is a signal stub — the actual upload runs on this PC via rclone (GitHub/n8n cloud cannot reach your Gmail Drive without credentials you should not paste into nodes).
