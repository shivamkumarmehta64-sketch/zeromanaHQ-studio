# zeromanaHQ — Free-Cloud-First AI Infrastructure & Architecture Guide

**Target System:** `zeromanaHQ` (YouTube Anime Shorts & Breakdowns Pipeline)  
**Local Workstation:** Windows 11 | Intel i5-13450HX | NVIDIA RTX 3050 (6 GB VRAM) | 8 GB DDR5 RAM  
**Local Video Editor:** DaVinci Resolve (retained as primary NLE)  
**Cost Constraint:** \$0/month recurring; no paid subscriptions, no one-time trial dependencies.

---

## 1. Official Free Plans, Quotas, & Restrictions Matrix

> **Rule of Thumb:** Never assume any free API or cloud tier is unlimited. All free tiers enforce either hard rate caps (RPM/TPM/RPD), daily compute windows, static storage pools, or dynamic throttling.

| Service | Official Free Plan | API Availability (Free) | Recurring Quotas vs. Static / One-Time | Watermarks & Storage Limits | Commercial Use & Privacy Restrictions |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Google AI Studio** | **Gemini API Free Tier** (No credit card required) | **Yes** — REST / SDK (`google-genai`) via API key, limited to eligible models (e.g., Flash, Flash-Lite, Gemma). Flagship Pro/media-gen models require billing. | **Recurring (Daily/Minutely):** Enforced **per Google Cloud Project** via RPM, TPM, and RPD (e.g., ~15 RPM / ~1,500 RPD typical for Flash-class models; resets daily at midnight PT). | **No watermarks.** No persistent cloud storage. | **Commercial prototyping allowed, but Privacy Catch:** Free-tier prompts/outputs may be read by human reviewers and used by Google to train/improve products. **Do not** send private user data or secrets. |
| **Google Colab** | **Colab Free Tier** | **No** (Interactive notebook UI only; no headless SLA API). | **Dynamic / Non-Guaranteed:** No fixed daily GPU hours. Access to T4 GPUs depends on global demand and usage history. Max ~12h runtime, idle disconnects, and temporary cooldown lockouts if overused. *(Compute Units are paid/PAYG only.)* | **No watermarks.** Ephemeral VM disk/RAM (wiped on disconnect). Must mount Google Drive for persistence. | **Allowed for own channel/analysis**, but **prohibited** to resell, rent, or use Colab as a hosted backend/API for third parties, or share accounts. Never rely on it for automated production SLAs. |
| **Hugging Face** | **Free Personal / Org Account** | **Hub API: Yes** (1,000 req / 5 min for metadata/downloads).<br>**Inference Providers API: No free credits** (older free serverless inference was phased out; requires PRO \$9/mo for \$2/mo credits or prepaid credits). | **ZeroGPU (Spaces): Recurring** — **5 min/day** of shared GPU time (resets 24h after first use; requires verified email + account >30 days old).<br>**Hub Storage: Static** — **100 GB** private storage; generous public repos. | **No HF watermarks** (output watermarks depend on individual model). Max **2 ZeroGPU Spaces** (Gradio SDK only; Docker/Streamlit paid). | Platform permits commercial use, **but each model/dataset carries its own license** (e.g., MIT/Apache 2.0 vs. CC-BY-NC non-commercial). Always verify model license before monetizing outputs on YouTube. |
| **Google Drive** | **Free Google Account** | **Yes** — Google Drive API v3 (OAuth 2.0 or Service Account). | **API Quotas: Recurring** (~1,000,000 quota units/min per project; ~325,000 units/min per user; metadata=5, upload=50, list=100, download=200 units).<br>**Storage: Static** — **15 GB** total. | **No watermarks.** **15 GB pooled** across Drive, Gmail, and Google Photos. Max 5 TB single file (within remaining 15 GB). | Commercial file storage allowed. **API Gotcha:** Service Accounts have **0 GB** personal Drive storage and throw `403 storage quota exceeded` unless writing to a folder shared from your personal 15 GB Drive. |
| **Gemini (Consumer)** | **Gemini Free (`gemini.google.com`)** | **No** (Web/mobile chat UI only; no API keys). | **Recurring Sliding Windows:** Time-based compute windows (e.g., rolling 5-hour / daily caps); falls back to lighter models when capped. | **No text watermarks.** Generated images may include invisible **SynthID** digital watermarks. | Subject to consumer privacy/activity settings (chats may be used for product improvement unless disabled). Good for manual brainstorming, not automated pipelines. |
| **Adobe Express** | **Adobe Express Free Plan** | **No** (No free public developer API; enterprise/CC developer tiers required). | **Storage: Static (5 GB).**<br>**Generative AI:** Small pool of free Adobe Firefly generative credits (limited; stops when exhausted until reset/upgrade). | **No Adobe watermark** on exported designs/videos. **5 GB** cloud storage. Scheduling limited to **1 social channel**. | **Commercial use allowed** for **Free-marked** templates/assets and Adobe Firefly outputs (trained on licensed/public-domain data). Selecting **Premium** assets triggers upgrade/export blocks. |

---

## 2. Hardware-Aware Workload Split (Windows 11 + 8 GB RAM + RTX 3050 6 GB)

Your Dell G15 has a solid GPU for 1080p editing (RTX 3050 6 GB) but a tight system memory ceiling (**8 GB DDR5 RAM**). Running heavy local LLMs alongside Windows 11 + DaVinci Resolve + browser tabs will cause severe pagefile thrashing.

Therefore, the architecture follows a **Free-Cloud-First, Local-Render** split:

| Workload | Where It Runs | Why |
| :--- | :--- | :--- |
| **Ideation, Lore Research, Hooks, Titles, Tags** | **Google AI Studio** (Free Flash API) or **Gemini** (Web UI) | 0 MB local RAM/VRAM; fast structured JSON output. |
| **Thumbnails, Channel Art, End-Cards** | **Adobe Express Free** (Web UI) | 0 MB local RAM; no watermarks; 4,000+ fonts & commercially safe Firefly credits. |
| **Voiceover (TTS)** | **Edge-TTS** (Cloud, already in `auto_clipper/run.py`) | 0 MB local RAM/VRAM; free. |
| **Transcription / Captions** | **Local `Faster-Whisper` `base` (`int8`)** (~300 MB RAM) *or* **Google Colab** (for `large-v3` on long episodes) | Keeps local RAM under 8 GB ceiling; offloads heavy batches to Colab T4 when available. |
| **Auto-Clipping & Rough Assembly** | **Local Python (`auto_clipper/run.py`)** + **RTX 3050 NVENC** | Fast local H.264/H.265 hardware encoding; close heavy browser tabs first. |
| **Final Color, Pacing, & Polish** | **DaVinci Resolve (Local)** | Full creative control for YouTube YPP *Reused Content* compliance (narrative + custom graphics + voiceover). |
| **Asset & Script Backup** | **Google Drive (15 GB Free)** | Store **scripts, thumbnails, and final exported Shorts only** (~10–30 MB each). **Never** upload raw 1.6 GB `.mkv` anime episodes to Drive. |
| **Heavy ML Experiments / Upscaling** | **Google Colab Free** or **Hugging Face ZeroGPU** (<= 5 min/day) | Offloads 6 GB VRAM-overflowing tasks without crashing Windows. |

---

## 3. Optional API Integration Architecture

This architecture keeps all cloud APIs **strictly optional and decoupled** from `auto_clipper/run.py` so the local pipeline never breaks if a free quota is exhausted or offline.

```text
+-----------------------------------------------------------------------------------+
|                        zeromanaHQ LOCAL WORKSTATION (Windows 11)                  |
|  i5-13450HX | RTX 3050 6GB | 8GB DDR5 RAM                                         |
|                                                                                   |
|  [ .env / Windows Env Vars ] ---> (Never committed to GitHub)                     |
|           |                                                                       |
|           v                                                                       |
|  +--------------------------+      +-----------------------+                      |
|  | Optional Cloud Client    | ---> | Local SQLite / JSON   | (Response Cache &    |
|  | (Rate Limiter + Backoff) |      | Cache (`cache/`)      |  Quota Tracker)      |
|  +--------------------------+      +-----------------------+                      |
|           |                                                                       |
|           +---> [1] Google AI Studio API (Gemini Flash / Flash-Lite)              |
|           |         - Hook & 40-word script drafts                                |
|           |         - Title / hashtag / pinned-comment generation                 |
|           |         - Guard: Token-bucket limiter + 429 exponential backoff       |
|           |                                                                       |
|           +---> [2] Google Drive API v3 (OAuth 2.0 Desktop Flow)                  |
|                     - Syncs `scripts/`, `branding/`, `output_shorts/`             |
|                     - Excludes `raw_videos/` and `*.mkv` (protects 15 GB cap)     |
|                                                                                   |
|  +-----------------------------------------------------------------------------+  |
|  | Core Local Video Pipeline (Works 100% Offline if APIs are throttled)        |  |
|  |  `auto_clipper/run.py` (Edge-TTS + Faster-Whisper base int8)                |  |
|  |        ---> DaVinci Resolve (Final Edit, Commentary, Graphics, Render)      |  |
|  +-----------------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------------+
            |                                           |
            v (Manual / Interactive Offload)            v (Manual UI)
+-----------------------------------+     +-----------------------------------------+
| Google Colab Free / HF ZeroGPU    |     | Gemini Web + Adobe Express Free         |
| - Colab: Batch Whisper large-v3   |     | - Gemini: Lore deep-dives & ideation    |
|   (mounts Drive for output)       |     | - Adobe Express: Watermark-free PNGs    |
| - HF: Model downloads (Hub API)   |     |   (Free-tier assets + Firefly only)     |
|   & <=5 min/day Gradio ZeroGPU    |     |                                         |
+-----------------------------------+     +-----------------------------------------+
```

### Key Reliability & Quota-Protection Patterns
1. **Local Response Caching:** Cache every Google AI Studio response keyed by `(model, prompt_hash)` in a local JSON/SQLite file so re-running a script never burns duplicate RPD/TPM quota.
2. **Rate Limiter + Exponential Backoff:** Wrap every API call with a client-side RPM guard (e.g., max 10–12 RPM for Flash) and catch `429 RESOURCE_EXHAUSTED` / `403 Rate Limit Exceeded` with jittered exponential backoff (`2s -> 4s -> 8s -> fallback`).
3. **Graceful Degradation:** If Google AI Studio returns `429` or is offline, the pipeline falls back to local markdown templates (`scripts_batch_01.md`) without halting rendering.
4. **Drive Storage Guardrail:** Before uploading via Drive API, check `about.get(fields="storageQuota")` and abort if free space drops below **2 GB** (to avoid breaking Gmail on the shared 15 GB pool).

---

## 4. Security & Secrets Management (Zero Key Exposure)

**Never** hardcode API keys, OAuth client secrets, or tokens in Python scripts or commit them to GitHub.

### Recommended `.gitignore` Rules
Ensure your repository root `.gitignore` includes:
```gitignore
# Secrets & OAuth tokens
.env
.env.*
credentials.json
token.json
*.key
*.pem

# Heavy local media & caches (do not push to GitHub or Drive)
*.mkv
*.mp4
raw_videos/
output_shorts/
cache/
.venv/
```

### Storing Keys Safely on Windows 11
- **Option A (`.env` file + `python-dotenv`):** Store `GEMINI_API_KEY=...` in `D:\youtubechannel\.env` (gitignored).
- **Option B (Windows User Environment Variables):** Set via PowerShell without touching any file in the repo:
  ```powershell
  [Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "YOUR_KEY_HERE", "User")
  ```
- **Google Drive API:** Use **OAuth 2.0 Desktop App** (`credentials.json` + local `token.json`), **not** a Service Account, because Service Accounts have 0 GB personal storage.

---

## 5. Cost-Free Setup Guide (Step-by-Step)

> **Note:** No accounts have been connected, no packages have been installed, and no files have been modified in `auto_clipper/`. Follow these steps only when you are ready to enable each service.

### Step 1: Google AI Studio (Free API Key)
1. Sign in at `https://aistudio.google.com` with your Google account (no credit card / no Cloud Billing linked).
2. Create an API key in a dedicated project (e.g., `zeromanahq-free`).
3. Check the **Rate Limits** tab in AI Studio to confirm the current RPM/TPM/RPD for `gemini-2.5-flash` / `gemini-2.5-flash-lite` (or current Flash-tier models).
4. Store the key in Windows User Environment Variables or `.env` as `GEMINI_API_KEY`.

### Step 2: Google Drive (15 GB Storage & Optional API)
1. Create a dedicated folder in Google Drive: `zeromanaHQ/` with subfolders `scripts/`, `branding/`, and `exports_final/`.
2. Keep raw `.mkv` episodes **local-only** on `D:\` and delete them after DaVinci Resolve export.
3. *(Optional API)* In Google Cloud Console, enable **Google Drive API**, configure OAuth Consent Screen (Testing mode, add your Gmail as test user), and download an **OAuth Desktop Client** `credentials.json` (keep it outside git or gitignored).

### Step 3: Hugging Face (Free Account)
1. Create/sign in to a free Hugging Face account and verify your email (required for ZeroGPU eligibility after 30 days).
2. Use Hugging Face for:
   - Downloading open-weights models locally (e.g., `Faster-Whisper` models).
   - Running occasional Gradio ZeroGPU tools (within the **5 min/day** free cap).
3. Do **not** configure `InferenceClient` expecting free serverless inference—it requires paid credits or PRO.

### Step 4: Google Colab (Free Offload Notebook)
1. Open `https://colab.research.google.com` and create a notebook `zeromanaHQ_whisper_offload.ipynb` saved in your Google Drive.
2. When needed, set **Runtime → Change runtime type → T4 GPU**, mount Google Drive, run batch transcription on audio-only `.mp3`/`.wav` extracts (much smaller than `.mkv`!), and save `.srt` files back to Drive.
3. Disconnect the runtime (`Runtime → Disconnect and delete runtime`) immediately after finishing to preserve your dynamic free-tier standing.

### Step 5: Gemini Web & Adobe Express Free (Manual Creative Layer)
1. Use **Gemini (`gemini.google.com`)** for long-context anime lore brainstorming and hook variations.
2. Use **Adobe Express Free (`express.adobe.com`)** for Shorts thumbnails, channel banners, and end-cards:
   - Filter assets by **Free** (avoid Premium crown icons).
   - Export PNG/MP4 directly (no Adobe watermark).

### Step 6: DaVinci Resolve (Local Editor Settings for 8 GB RAM / 6 GB VRAM)
1. Set **Playback → Timeline Proxy Resolution → Half** (or Quarter) when scrubbing 1080p anime timelines.
2. Close Chrome/Edge tabs before launching DaVinci Resolve or `auto_clipper/run.py` to avoid 8 GB RAM pagefile swap.
3. In **Deliver** tab, use H.264/H.265 hardware encoding (NVIDIA NVENC on your RTX 3050) for fast 1080×1920 Shorts exports.
