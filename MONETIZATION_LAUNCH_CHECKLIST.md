# zeromanaHQ — Monetization & Launch Checklist

**Channel Goal:** Reach **YouTube Partner Program Tier 1** (500 subs + 3M Shorts views in 90d) → **Tier 2** (1,000 subs + 10M Shorts views in 90d **before Feb 1, 2027**).

---

## 1. Ready Right Now (Local & Cloud Verified)
- [x] **Short #1 (48.2s):** `output_shorts/bc_s02e03_anti_magic_finish.mp4` — *The Heartbreaking Secret Behind Asta's Anti-Magic*
- [x] **Short #2 (46.8s):** `output_shorts/bc_s02e03_devil_union_proof.mp4` — *Why Asta's 5-Minute Devil Union Makes Fans Cry*
- [x] **Batch 01 Scripts (48–55s Mystery/Emotion):** `scripts_batch_01.md` (5 scripts ready)
- [x] **Safe Uploader:** `auto_clipper/upload_youtube.py` (`--dry-run` verified, resumable upload + backoff)
- [x] **Private GitHub Repo & Actions:** `https://github.com/shivamkumarmehta64-sketch/zeromanaHQ-pipeline`
- [x] **Control Website:** `docs/index.html` + `preview.html`

---

## 2. User-Action Required (Cannot Be Automated Without Your Login)
1. **Generate `D:\youtubechannel\credentials.json` (Free):**
   - Google Cloud Console → Enable **YouTube Data API v3** → OAuth Consent Screen (*External*, *Testing*, add your Gmail) → **Create OAuth Client ID (Desktop App)** → Save JSON to `D:\youtubechannel\credentials.json`.
2. **Upload Short #1 Today (6:30–8:30 PM IST):**
   ```powershell
   cd D:\youtubechannel\auto_clipper
   uv run python upload_youtube.py --limit 1 --privacy private --execute
   ```
   - Click **Allow** in the OAuth prompt, review in YouTube Studio, publish, and immediately pin the debate comment from `scripts_batch_01.md`.
3. **Upload Short #2 in 24–48 Hours** (same command, `--limit 2`).
4. **Optional Cloud Auto-Pilot:**
   - Add `GEMINI_API_KEY`, `YOUTUBE_CREDENTIALS_JSON`, and `YOUTUBE_TOKEN_JSON` in GitHub Repo → **Settings → Secrets and variables → Actions**.
   - Deploy `docs/` on **Vercel Hobby (Free)** to trigger runs from your phone.
5. **YouTube Monetization Baseline:**
   - Enable **2-Step Verification** on your Google Account.
   - Keep **0 Community Guidelines / Copyright strikes**.
   - Link **AdSense** once you hit Tier 1 / Tier 2 thresholds.
