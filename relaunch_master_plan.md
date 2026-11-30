# YouTube Channel Relaunch Master Plan — SHIVAM KUMAR MEHTA

**Hardware Profile:** Dell G15 | 8GB System RAM | RTX 3050 (6GB VRAM)  
**Target:** 500 subs / 3M Shorts views (Tier 1) $\rightarrow$ 1,000 subs / 10M Shorts views before Feb 1, 2027 (Tier 2)

---

## 1. Channel Rebrand & Cleanup
- **Handle & Name:** Keep it memorable and anime/creator-focused (avoid all-caps clutter).
- **Banner & PFP:** Clean high-contrast anime aesthetic (e.g., *Black Clover* / *Tokyo Revengers* silhouette + upload schedule badge like *"Daily Anime Breakdowns"*).
- **Channel Bio (SEO):** Include core keywords naturally (*Black Clover, Tokyo Revengers, Anime Lore, Fight Breakdowns, Shorts*).
- **Legacy Playlists:** Group your older *Attack on Titan* & *Jujutsu Kaisen* Shorts into a clean `"Classic Anime Edits"` playlist—do **not** delete them (deleting removes watch history/subscriber signals).

## 2. Content Pillars (*Black Clover*, *Tokyo Revengers*, Trending Anime)
1. **Lore & Hidden Details (High Retention):** *"The Real Reason Yami's Dark Magic Is Broken"* (20–30s).
2. **Power Scaling & VS Breakdowns (High Comments):** *"Mikey's Dark Impulse vs. Draken — Who Actually Wins?"*
3. **Seasonal Trending Moments (High Reach):** Weekly Top 3 scenes from currently airing anime so you ride live search spikes.

## 3. Weekly Upload & Batch Schedule (8GB RAM Friendly)
| Day | Task |
| :--- | :--- |
| **Sunday (45 mins)** | Pick 5 clips, write 5 short 40-word scripts, batch-render all 5 Shorts via `auto_clipper/run.py`. |
| **Mon / Wed / Fri / Sat** | Publish 1 Short/day at peak IST evening hours (**6:30 PM – 8:30 PM IST**). |
| **Tuesday & Thursday** | Post 1 **Community Tab Poll** (*"Asta vs. Yuno — Who has better growth?"*) to wake up your 108 subscribers. |

## 4. Engagement & Algorithm Boosters
- **3-Second Rule:** Start every Short with a bold question or controversial take in the voiceover + big centered captions.
- **Pinned Comment:** Immediately pin a debate question on every Short to trigger comment threads.
- **No Emoji Spam:** Keep titles under 60 characters with 2–3 focused hashtags (`#shorts #blackclover #tokyorevengers`).

## 5. Dell G15 (8GB RAM + RTX 3050) Workflow Tips
- Close heavy browser tabs before batch-running `run.py` so Windows doesn't hit pagefile swap on 8GB RAM.
- Keep `Edge-TTS` (runs in cloud, 0 MB RAM/VRAM) + `Faster-Whisper` `base` (`int8`, ~300 MB RAM) so renders stay fast and crash-free.
- Clean out `raw_videos/` after uploading to keep SSD space free.
