# ZENKURO Studio — Monetization + n8n Automation

Local, free, zero-dependency studio for **@ZenkuroAnime** (108 subs baseline, Dec 2026).
No build step. No paid SaaS. No secrets stored in the Studio page.

## Files

| File | Purpose |
|---|---|
| `index.html` | The Studio app: YPP tracker, title auditor, rights gate, blueprint board, n8n payload builder, weekly/monthly checklists (state saved in browser localStorage) |
| `n8n/zenkuro-monetization-automation.json` | Importable n8n workflow: daily preview dispatch + weekly analytics dispatch + signed callback receiver (inactive by default, dry-run first) |
| `data/roadmap.json` | Monetization stages, niche pillars (45/35/20), 9 starter blueprints, guardrails |
| `bot/monetization-tracker.mjs` | CLI YPP eligibility checker (same maths as the Studio page) |
| `bot/studio.mjs` | Animation Studio orchestrator (Agents 01–06): Director → Writer → Character → Animate → Edit → Publish |
| `bot/director.mjs` / `writer.mjs` / `character-designer.mjs` / `editor.mjs` / `publisher.mjs` | Agents 01/02/03/05/06 (Agent 04 = Remotion `SceneShort`) |
| `ANIMATION-STUDIO.md` + `data/animation-studio.json` | Exported 6-agent spec (`.md` + machine config) |
| `bot/pipeline.mjs` | End-to-end automation: plan → rights gate → Remotion render → Drive dry-run → publish queue (dry-run safe) |
| `bot/planner.mjs` / `bot/tts.ps1` / `bot/rights-gate.mjs` / `bot/publish-queue.mjs` | Blueprint picker, offline Windows TTS, rights gate, YouTube handoff queue |
| `bot/remotion/` | Remotion 4 renderer: `Short` (1080×1920) + `Short16x9` compositions, original graphics only |
| `bot/drive-upload.mjs` | Google Drive uploader via rclone (dry-run default, manifest-gated) |
| `RUNBOOK.md` | Setup + daily commands + approval gates |
| `.env.example` | Required env vars (never hard-code secrets in nodes) |

## Open the Studio

Double-click `index.html`, or serve the folder:

```powershell
cd "C:\Users\shiva\projects\zenkuro Studio"
python -m http.server 5173
# open http://localhost:5173
```

## CLI tracker (no network, no secrets)

```powershell
node bot/monetization-tracker.mjs --subs 108 --watch-hours 120 --shorts-views90 150000
node bot/monetization-tracker.mjs --subs 1250 --watch-hours 4200 --shorts-views90 9000000
```

Main YPP check used here: **1,000 subscribers + (4,000 valid public watch hours / 12 mo OR 10M valid Shorts views / 90 days)**.
Thresholds and availability vary by country — always confirm in YouTube Studio > Earn before applying.

## Import the n8n workflow

1. Open your local n8n (`npx n8n` or your existing install — free).
2. **Workflows > Import from File** > select `n8n/zenkuro-monetization-automation.json`.
3. Set environment variables (never hard-code tokens in nodes):
   - `GITHUB_DISPATCH_TOKEN` — GitHub token for `shivamkumarmehta64-sketch/zenkuro-24x7-shorts` with Actions write permission (repository_dispatch).
   - `N8N_WEBHOOK_SECRET` — HMAC secret. Must match the GitHub repo secret of the same name.
4. Keep the workflow **inactive** and `dry_run=true` for the first test. Activate only after a dry run succeeds.

### Localhost callback warning
GitHub Actions cannot reach `http://localhost/...`. The callback webhook only receives events if n8n is publicly reachable (your own tunnel/host).
On localhost, rely on the dispatch response + GitHub Actions logs instead — do not expose n8n publicly just for callbacks.

## Hard prerequisites before any LIVE publish (from repo study)

1. **Phase 0 repair:** the zenkuro-24x7-shorts repo imports 19 functions missing from `bot/v14-core.mjs` and the generator tail is truncated — fix those first or every run fails at import.
2. **OAuth:** Google consent screen in **Production** + fresh `YT_REFRESH_TOKEN` in GitHub Secrets; verify with Health Check `resume: true`.
3. **3-workflow ceiling:** preview (artifact-only, no publish secrets) -> human approval behind the `youtube-public` environment -> publish. This Studio never uploads directly.
4. **Rights gate:** NO raw copyrighted anime clips auto-upload. Every asset needs a verified `rights_manifest` entry (source, creator, licence, verificationStatus=verified) + music licence JSON. The Studio rights checklist mirrors this.

## Drive stage (uploads go to Google Drive, NOT YouTube)
Per owner decision (2026-12-15): finished videos upload to the `@ZenkuroAnime` Gmail's
Google Drive for proofing/approval/archival. YouTube publish stays a separate, manual
step behind the `youtube-public` environment — Drive never auto-publishes.

- Layout: `ZENKURO/{Shorts,Recaps-16x9,Assets/,Rights,Previews,Exports}` — see `data/drive-layout.json`.
- Tool: **rclone** (installed via winget; works with personal Gmail, unlike the
  Workspace-only Drive skill). One-time auth: `rclone config` → remote `gdrive` → Drive → sign in.
- Safe dry-run (uploads nothing): `node bot/drive-upload.mjs out --folder ZENKURO/Previews`
- Live: `node bot/drive-upload.mjs out --folder ZENKURO/Previews --live`
  (rights gate: every video needs a `verified` entry in `data/rights_manifest.json`).

## Video skills (from zhuyansen/awesome-claude-video-skills)
Shortlist mapped to Zenkuro blueprints in `data/video-skills-map.json`. Primary:
`remotion-dev/skills` (React→MP4, fixes the Phase 0 missing renderer), plus
faceless-Shorts factory `hassancs91/claude-faceless-shorts-creator`, Manim for
16:9 recap diagrams, and `charlie947/motion-graphics-skills` for brand canon.
All chosen repos are `security_grade=safe` in the upstream `data/skills.json`.

## Monetization reality check
- Shorts ads + fan funding unlock at YPP acceptance; eligibility also requires passing YouTube's reused-content review. Original narration + original/licensed visuals + synthetic-media disclosure are the path.
- This Studio tracks eligibility and operations. It cannot guarantee acceptance, views, or revenue.

## Weekly loop (built into the Studio checklists)
Harvest +2h/24h/48h/7d -> classify winners/misses -> Sunday channel study -> director-dna update (format cap 0.35) -> adaptive cadence (0-2/day, hard cap 3/day).
Monthly: rights re-audit, reused-content self-audit, quota audit, workflow-count audit (=3), franchise mix audit (45/35/20).
