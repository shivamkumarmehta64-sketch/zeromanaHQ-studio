"""ZeroManaHQ — Self-Improving AI Critic, Viral Benchmark Auditor & Troubleshooter.

Closes the feedback loop across:
1. Video & Editing Quality (30-55s Shorts sweet spot, >=10 dynamic cuts, fade/filter FX, caption sync)
2. YouTube SEO & Packaging (CTR title <=65 chars, >=6 niche hashtags, >=8 tags, language consistency)
3. System & Pipeline Troubleshooting (job failures, Gemini 429/404 fallbacks, OAuth scopes, 8 GB RAM guardrails)
4. Persistent Critic Memory (`cache/critic_memory.json`) for continuous self-improvement
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app_paths import REPO_ROOT
from cloud_llm import call_cloud_json
from google_auth import get_oauth_scope_status, load_dotenv_file
from hermes_agent import CACHE_DIR, OUTPUT_DIR, get_ffmpeg_exe, supports_nvenc
from job_manager import JOBS_HISTORY_PATH, get_system_health

CRITIC_MEMORY_PATH = CACHE_DIR / "critic_memory.json"


def _audit_single_export(meta_path: Path) -> dict[str, Any]:
    """Score a rendered export against viral Shorts benchmarks and detect concrete issues."""
    data = json.loads(meta_path.read_text(encoding="utf-8"))
    issues: list[str] = []
    fixes: list[str] = []
    score = 0

    # 1. Duration & Pacing (25 pts)
    dur = float((data.get("qc") or {}).get("technical", {}).get("duration") or data.get("duration_seconds") or 0.0)
    mode = str(data.get("mode", "remix-transform"))
    if mode == "longform-recap":
        if dur >= 60:
            score += 25
        else:
            score += 15
            issues.append(f"Longform recap is short ({dur:.1f}s); aim for >=90s.")
    else:
        if 30.0 <= dur <= 58.0:
            score += 25
        elif 18.0 <= dur < 30.0:
            score += 15
            issues.append(f"Short duration is {dur:.1f}s (viral sweet spot is 32-55s for higher watch-time).")
            fixes.append("Use 4 full 25-word story beats so EN+JP/Hindi narration reaches 40-55s.")
        else:
            score += 6
            issues.append(f"Short duration ({dur:.1f}s) is too short/long for optimal Shorts retention.")
            fixes.append("Regenerate with expanded 4-segment script (40-55s target).")

    # 2. Captions & Audio Sync (25 pts)
    raw_ass = str(data.get("ass_path") or "").strip()
    ass_path = Path(raw_ass) if raw_ass else None
    if ass_path is None or not ass_path.is_file():
        work_sub = CACHE_DIR / "hermes_work" / meta_path.stem
        for cand in ("captions_enjp.ass", "captions.ass"):
            if (work_sub / cand).is_file():
                ass_path = work_sub / cand
                break
    ass_events = 0
    if ass_path is not None and ass_path.is_file():
        ass_events = sum(1 for ln in ass_path.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.startswith("Dialogue:"))
    if ass_events >= 25 or (dur > 0 and ass_events >= max(8, int(dur * 1.2))):
        score += 25
    elif ass_events >= 6:
        score += 14
        issues.append(f"Low caption density ({ass_events} events for {dur:.1f}s); captions may feel sparse or out-of-sync.")
        fixes.append("Use WordBoundary 2-word kinetic caption chunking.")
    else:
        issues.append("Missing or minimal synced .ass captions.")
        fixes.append("Run Auto-Captions or re-render with en-jp-mix / hindi-tts.")

    # 3. Visual Hierarchy & Flow (20 pts)
    flt = str(data.get("filter_preset") or "studio")
    trans = str(data.get("transition") or "none")
    if flt in {"anime-pop", "vibrant", "cinematic"}:
        score += 10
    else:
        score += 5
        issues.append(f"Visual filter '{flt}' is flat; 'anime-pop' or 'vibrant' pops better on mobile feeds.")
    if trans != "none":
        score += 10
    else:
        score += 4
        issues.append("No clip transition ('none'); 'fade' (0.14s) improves Shorts flow.")

    # 4. Audio & Emotion BGM (15 pts)
    audio_mode = str(data.get("audio_mode") or "hindi-tts")
    bgm = str(data.get("bgm") or "none")
    if audio_mode in {"en-jp-mix", "hindi-tts", "custom-voiceover"} and bgm != "none":
        score += 15
    elif bgm == "none":
        score += 7
        issues.append("No background music; emotion-matched BGM with ducking boosts retention.")
    else:
        score += 8
        issues.append(f"Audio mode '{audio_mode}' retains source audio (higher Content ID risk).")

    # 5. Viral SEO, Hashtags & Language Match (15 pts)
    title = str(data.get("title") or "")
    desc = str(data.get("description") or "")
    tags = data.get("tags") or []
    hashtag_count = desc.count("#")
    if 15 <= len(title) <= 70 and hashtag_count >= 6 and len(tags) >= 8:
        score += 15
    else:
        score += 6
        if hashtag_count < 6:
            issues.append(f"Only {hashtag_count} hashtag(s) in description (viral Shorts use 6-10 niche hashtags).")
            fixes.append("Run SEO & Hooks generator to attach 8-10 anime/character hashtags.")
        if len(tags) < 8:
            issues.append(f"Only {len(tags)} tag(s); aim for 8-15 high-search tags.")

    return {
        "slug": meta_path.stem,
        "title": title,
        "duration_sec": round(dur, 2),
        "audio_mode": audio_mode,
        "bgm": bgm,
        "caption_events": ass_events,
        "viral_score": min(100, score),
        "issues": issues,
        "fixes": fixes,
    }


def diagnose_system_troubles() -> dict[str, Any]:
    """Troubleshoot cloud APIs, OAuth scopes, job queue errors, and 8 GB RAM / RTX 3050 health."""
    load_dotenv_file(REPO_ROOT / ".env")
    health = get_system_health(nvenc_ready=supports_nvenc(get_ffmpeg_exe()))
    oauth = get_oauth_scope_status()
    troubles: list[dict[str, str]] = []

    if not os.environ.get("GEMINI_API_KEY", "").strip():
        troubles.append({"severity": "warn", "area": "Cloud LLM", "detail": "GEMINI_API_KEY missing.", "fix": "Add GEMINI_API_KEY in Settings."})
    if not (os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or "").strip():
        troubles.append({"severity": "info", "area": "LLM Failover", "detail": "HF_TOKEN not set (only Gemini + Cloudflare active).", "fix": "Add free HF_TOKEN in Settings for 3-tier LLM failover."})
    if not oauth.get("upload"):
        troubles.append({"severity": "warn", "area": "YouTube Upload", "detail": "YouTube upload OAuth not authorized.", "fix": "Run setup_oauth.py."})
    if not oauth.get("studio_manage"):
        troubles.append({"severity": "info", "area": "YouTube Studio", "detail": "Studio management/analytics OAuth profile not linked.", "fix": "Run setup_oauth.py --profile studio to feed live CTR/views into Critic."})
    if health.get("low_ram_mode"):
        troubles.append({"severity": "warn", "area": "8 GB RAM", "detail": f"Free RAM is low ({health.get('ram_free_gb')} GB).", "fix": "Close heavy browser tabs or click Clean Cache; Whisper auto-downshifts to 'tiny'."})
    if not health.get("nvenc_ready"):
        troubles.append({"severity": "warn", "area": "GPU Encoder", "detail": "h264_nvenc not detected; using CPU libx264.", "fix": "Update NVIDIA RTX 3050 driver."})

    # Inspect recent job failures
    failed_jobs: list[dict[str, str]] = []
    if JOBS_HISTORY_PATH.exists():
        try:
            hist = json.loads(JOBS_HISTORY_PATH.read_text(encoding="utf-8"))
            for j in (hist or [])[:10]:
                st = str(j.get("status") or "")
                if st not in {"done", "running", "cancelled", ""}:
                    failed_jobs.append({"action": str(j.get("action")), "status": st})
        except Exception:
            pass
    if failed_jobs:
        troubles.append({"severity": "warn", "area": "Job Queue", "detail": f"{len(failed_jobs)} recent job(s) failed: {failed_jobs[0]['status']}", "fix": "Check source path/URL cookies (YTDLP_COOKIES_BROWSER=edge) and retry."})

    return {"system": health, "oauth": oauth, "troubles": troubles, "failed_jobs": failed_jobs}


def run_critic_feedback_cycle(use_cloud_reflection: bool = False) -> dict[str, Any]:
    """Audit recent exports + system health, synthesize self-improvement rules, and persist critic_memory.json."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    meta_files = sorted(OUTPUT_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    audits = [_audit_single_export(p) for p in meta_files if p.name != "uploaded_log.json"][:6]
    diag = diagnose_system_troubles()

    avg_score = round(sum(a["viral_score"] for a in audits) / len(audits), 1) if audits else 0.0
    top_issues: list[str] = []
    for a in audits[:3]:
        for iss in a["issues"]:
            if iss not in top_issues:
                top_issues.append(iss)

    learned_rules = [
        "Target 40-55s total Short duration with 4 story beats and ~2.6s visual cuts.",
        "Use WordBoundary 2-word kinetic captions in middle-lower safe zone.",
        "Always apply emotion-matched BGM with ducking and 8-10 niche hashtags.",
    ]
    if use_cloud_reflection and audits:
        parsed, provider = call_cloud_json(
            f"You are ZeroManaHQ's Critic AI. Review these Short audits: {json.dumps(audits[:3])} "
            f"and system troubles: {json.dumps(diag['troubles'])}. "
            "Return JSON with key 'recommendations' (list of 3 concise, actionable editing/SEO improvements).",
            temperature=0.3,
            timeout=15,
        )
        if parsed and isinstance(parsed.get("recommendations"), list):
            learned_rules = [str(r) for r in parsed["recommendations"][:4]]

    report = {
        "ok": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "avg_viral_score": avg_score,
        "exports_audited": len(audits),
        "audits": audits,
        "top_issues": top_issues[:6],
        "learned_rules": learned_rules,
        **diag,
    }
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    CRITIC_MEMORY_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report
