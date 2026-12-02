"""ZeroManaHQ — Free YouTube Studio AI Suite (Gemini + Cloudflare Flux + PIL).

Provides YouTube Studio premium-grade creator workflows at $0 extra cost:
- SEO A/B Lab: 3 CTR-scored Title variants, 0-2s Hook variants, Descriptions, Tags, Chapters, & Pinned Comments
- Thumbnail A/B Studio: 1280x720 thumbnails from source frames or Cloudflare Flux AI art with bold headline compositing
- Channel Growth Coach & Trend Opportunity Scoring grounded in your live channel analytics
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from app_paths import REPO_ROOT, resolve_style_asset
from google_auth import load_dotenv_file
from hermes_agent import CACHE_DIR, CF_IMAGE_MODEL, OUTPUT_DIR, get_ffmpeg_exe, slugify
from media_pipeline import get_impact_font_path

LOGO_PATH = resolve_style_asset("zeromanahq_custom_logo.png")
COACH_CACHE_PATH = CACHE_DIR / "growth_coach.json"


def _call_gemini_json(prompt: str, timeout: int = 25) -> dict[str, Any] | None:
    """Call Gemini REST API with safe model fallback and strict JSON parsing."""
    load_dotenv_file(REPO_ROOT / ".env")
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    primary = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    models = [primary]
    for fb in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"):
        if fb not in models:
            models.append(fb)

    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.75},
    }).encode("utf-8")

    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
                txt = raw["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(txt)
                if isinstance(parsed, dict):
                    parsed["_model"] = model
                    return parsed
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError):
            continue
    return None


def generate_seo_pack(
    topic: str,
    mode: str = "remix-transform",
    script_summary: str = "",
    related_video_url: str = "",
    segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate 3 A/B Title variants, 0-2s hooks, SEO description, tags, chapters, and pinned comment."""
    is_long = mode == "longform-recap"
    fmt_label = "16:9 YouTube Long-Form Breakdown" if is_long else "9:16 YouTube Short"
    related_note = f"Include a callout link to related full breakdown: {related_video_url}" if related_video_url.strip() else ""

    prompt = (
        "You are a top-1% YouTube Growth & SEO Strategist for an anime Hindi/English creator channel (ZeroManaHQ).\n"
        f"Format: {fmt_label}\n"
        f"Topic: {topic!r}\n"
        f"Script/Context: {script_summary[:700]!r}\n"
        f"{related_note}\n\n"
        "Return STRICT JSON with:\n"
        "- titles: list of 3 objects {text, angle ('Curiosity'|'Contrarian'|'Emotional'), ctr_score (70-99)} (max 65 chars for Shorts, 75 chars for Long-Form; include #Shorts only for Shorts)\n"
        "- hooks: list of 3 punchy 0-2s opening hook lines (spoken/on-screen)\n"
        "- description: SEO-rich YouTube description with 5 relevant hashtags\n"
        "- tags: list of 15 high-search tags\n"
        "- chapters: list of {time, label} strings (3-5 chapters)\n"
        "- pinned_comment: engaging viewer question for comments"
    )
    ai = _call_gemini_json(prompt)
    if ai and isinstance(ai.get("titles"), list) and ai["titles"]:
        ai["source"] = f"gemini:{ai.get('_model', 'flash')}"
        return ai

    clean_topic = (topic or "Black Clover Asta Hidden Power").strip()
    short_tag = "" if is_long else " #Shorts"
    titles = [
        {"text": f"99% Missed This {clean_topic[:36]}{short_tag}"[:70], "angle": "Curiosity", "ctr_score": 91},
        {"text": f"Why {clean_topic[:42]} Changed Everything{short_tag}"[:70], "angle": "Emotional", "ctr_score": 88},
        {"text": f"The Dark Truth Behind {clean_topic[:36]}{short_tag}"[:70], "angle": "Contrarian", "ctr_score": 86},
    ]
    hooks = [
        f"WAIT — nobody noticed what actually happened in {clean_topic[:28]}...",
        "Stop scrolling! You saw this fight completely wrong.",
        "Zero mana, zero talent — and yet he broke every rule.",
    ]
    desc_lines = [
        f"{clean_topic} — Explained in Hindi by ZeroManaHQ.",
        "",
        "Watch till the end for the hidden twist!",
    ]
    if related_video_url.strip():
        desc_lines.extend(["", f"Full Breakdown Video: {related_video_url.strip()}"])
    desc_lines.extend([
        "",
        "#anime #blackclover #jjk #hindianime #animemotivation #shorts #zeromanahq",
    ])

    chapters: list[dict[str, str]] = []
    acc = 0.0
    for idx, seg in enumerate((segments or [])[:5]):
        m = int(acc // 60)
        s = int(acc % 60)
        chapters.append({"time": f"{m:02d}:{s:02d}", "label": str(seg.get("screen_text") or f"Beat {idx + 1}")[:40]})
        acc += float(seg.get("duration_sec") or 3.4)
    if not chapters:
        chapters = [{"time": "00:00", "label": "0-2s Action Hook"}, {"time": "00:05", "label": "Hidden Detail"}, {"time": "00:15", "label": "Climax Payoff"}]

    return {
        "source": "zeromanahq-seo-template",
        "titles": titles,
        "hooks": hooks,
        "description": "\n".join(desc_lines),
        "tags": [
            "anime shorts",
            "hindi anime explained",
            "black clover",
            "jujutsu kaisen",
            "anime motivation",
            "asta",
            "sukuna",
            "anime breakdown hindi",
            "shorts",
            "zeromanahq",
        ],
        "chapters": chapters,
        "pinned_comment": f"Which moment in {clean_topic[:30]} shocked you most? Drop your answer below!",
    }


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#FF2D38").strip().lstrip("#")
    if len(h) == 6:
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except ValueError:
            pass
    return (255, 45, 56)


def _fetch_flux_bg(prompt: str, out_path: Path) -> bool:
    load_dotenv_file(REPO_ROOT / ".env")
    acc = os.environ.get("CF_ACCOUNT_ID", "").strip()
    tok = os.environ.get("CF_API_TOKEN", "").strip()
    if not (acc and tok and prompt.strip()):
        return False
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{CF_IMAGE_MODEL}"
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
            json={"prompt": f"{prompt}, dramatic high-contrast anime key visual, PG-13, no text, no watermark"},
            timeout=50,
        )
        if resp.status_code != 200:
            return False
        ctype = resp.headers.get("Content-Type", "").lower()
        if "application/json" in ctype:
            b64 = (resp.json().get("result") or {}).get("image")
            if b64:
                out_path.write_bytes(base64.b64decode(b64))
                return True
        elif resp.content[:4] in {b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"}:
            out_path.write_bytes(resp.content)
            return True
    except Exception:
        return False
    return False


def generate_ai_thumbnail(
    headline: str,
    badge: str = "HINDI",
    source_video: str = "",
    ai_prompt: str = "",
    accent_color: str = "#FF2D38",
    variant: str = "A",
    out_name: str = "",
) -> dict[str, Any]:
    """Generate a high-CTR 1280x720 YouTube thumbnail from a video frame or Cloudflare Flux AI art."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = get_ffmpeg_exe()
    tmp_bg = CACHE_DIR / f"thumb_src_{variant.lower()}.png"
    used_source = "dark-canvas"

    if ai_prompt.strip() and _fetch_flux_bg(ai_prompt.strip(), tmp_bg):
        used_source = "cloudflare-flux"
    elif source_video.strip() and Path(source_video.strip()).exists():
        src_p = Path(source_video.strip())
        seek_t = 2.0 if variant.upper() == "A" else 6.0
        try:
            import av

            with av.open(str(src_p)) as c:
                dur = float(c.duration) / av.time_base if c.duration else 10.0
            seek_t = max(0.4, min(dur - 0.5, dur * (0.32 if variant.upper() == "A" else 0.68)))
        except Exception:
            pass
        subprocess.run(
            [ffmpeg_exe, "-y", "-ss", f"{seek_t:.2f}", "-i", str(src_p), "-frames:v", "1", str(tmp_bg)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        used_source = f"video-frame@{seek_t:.1f}s"

    canvas = Image.new("RGBA", (1280, 720), (10, 10, 14, 255))
    if tmp_bg.exists():
        try:
            fg = Image.open(tmp_bg).convert("RGBA")
            fg_ratio = fg.width / max(1, fg.height)
            target_ratio = 1280 / 720
            if fg_ratio > target_ratio:
                new_h = 720
                new_w = int(new_h * fg_ratio)
            else:
                new_w = 1280
                new_h = int(new_w / max(0.1, fg_ratio))
            resized = fg.resize((new_w, new_h), Image.Resampling.LANCZOS)
            left = max(0, (new_w - 1280) // 2)
            top = max(0, (new_h - 720) // 2)
            cropped = resized.crop((left, top, left + 1280, top + 720))
            cropped = ImageEnhance.Contrast(cropped).enhance(1.18)
            cropped = ImageEnhance.Color(cropped).enhance(1.22)
            canvas.paste(cropped, (0, 0))
        except Exception:
            pass

    # Bottom gradient scrim for bold headline pop
    scrim = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(scrim)
    for y in range(360, 720):
        alpha = int(((y - 360) / 360.0) * 225)
        s_draw.line([(0, y), (1280, y)], fill=(6, 6, 10, alpha))
    canvas = Image.alpha_composite(canvas, scrim)

    accent_rgb = _hex_to_rgb(accent_color)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([0, 0, 1279, 719], outline=(*accent_rgb, 240), width=10)

    if LOGO_PATH.exists():
        lg = Image.open(LOGO_PATH).convert("RGBA").resize((104, 104), Image.Resampling.LANCZOS)
        canvas.paste(lg, (1140, 28), lg)

    font_path = get_impact_font_path()
    try:
        title_font = ImageFont.truetype(font_path, 92) if font_path else ImageFont.load_default()
        badge_font = ImageFont.truetype(font_path, 40) if font_path else ImageFont.load_default()
    except OSError:
        title_font = ImageFont.load_default()
        badge_font = ImageFont.load_default()

    if badge.strip():
        b_txt = badge.strip().upper()[:18]
        bbox = draw.textbbox((0, 0), b_txt, font=badge_font)
        bw = (bbox[2] - bbox[0]) + 34
        bh = (bbox[3] - bbox[1]) + 20
        draw.rounded_rectangle([38, 34, 38 + bw, 34 + bh], radius=10, fill=(*accent_rgb, 245))
        draw.text((55, 42), b_txt, fill=(255, 255, 255, 255), font=badge_font)

    words = (headline or "HIDDEN TRUTH").strip().upper().split()
    lines: list[str] = []
    cur = ""
    for w in words[:8]:
        cand = f"{cur} {w}".strip()
        if len(cand) <= 18:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    y_cursor = 485 if len(lines) == 2 else 555
    for idx, line in enumerate(lines):
        fill_col = (255, 255, 255, 255) if idx == 0 else (*accent_rgb, 255)
        if variant.upper() == "B" and idx == 0:
            fill_col = (255, 220, 60, 255)
        draw.text((44, y_cursor), line, fill=fill_col, font=title_font, stroke_width=7, stroke_fill=(0, 0, 0, 255))
        y_cursor += 96

    fname = f"{slugify(out_name or headline or 'studio_thumb', 40)}_{variant.lower()}_thumb.jpg"
    out_file = OUTPUT_DIR / fname
    canvas.convert("RGB").save(out_file, quality=95)
    return {
        "ok": True,
        "filename": fname,
        "path": str(out_file),
        "thumb_url": f"/media/thumb/{fname}?t={int(out_file.stat().st_mtime)}",
        "source": used_source,
        "variant": variant.upper(),
    }


def compute_trend_opportunities(results: list[dict[str, Any]], channel_median_views: float) -> list[dict[str, Any]]:
    """Enrich yt-dlp trend search results with a 1-100 Opportunity Score relative to your channel."""
    baseline = max(25.0, float(channel_median_views or 25.0))
    enriched: list[dict[str, Any]] = []
    for item in results:
        views = int(item.get("views") or 0)
        ratio = views / baseline
        score = min(99, max(35, int(45 + min(45, ratio * 0.4))))
        if item.get("format") == "Short":
            score = min(99, score + 8)
        enriched.append({**item, "opportunity_score": score})
    return enriched


def generate_channel_growth_coach(channel_data: dict[str, Any], force_refresh: bool = False) -> dict[str, Any]:
    """Produce actionable YouTube Studio growth insights & next 3 video plans from real channel stats."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not force_refresh and COACH_CACHE_PATH.exists():
        try:
            cached = json.loads(COACH_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("next_videos"):
                return cached
        except Exception:
            pass

    subs = int(channel_data.get("subscribers") or 0)
    total_views = int(channel_data.get("total_views") or 0)
    median_views = float(channel_data.get("median_views") or 0)
    top_items = (channel_data.get("top_performers") or [])[:5]
    franchises = (channel_data.get("franchise_breakdown") or [])[:4]

    prompt = (
        "You are YouTube Studio's Senior Channel Coach analyzing ZeroManaHQ.\n"
        f"Stats: {subs} subscribers, {total_views} total views, median {median_views} views/video.\n"
        f"Top franchises: {json.dumps(franchises)}\n"
        f"Top videos: {json.dumps([{'title': x.get('title'), 'views': x.get('views'), 'type': x.get('type')} for x in top_items])}\n\n"
        "Return STRICT JSON:\n"
        "- health_score: int 0-100\n"
        "- top_opportunity: 1 concise sentence on biggest immediate growth lever\n"
        "- retention_fixes: list of 3 short concrete editing/packaging actions\n"
        "- next_videos: list of 3 objects {topic, mode ('remix-transform'|'ai-recreate'|'longform-recap'), hook, why}"
    )
    ai = _call_gemini_json(prompt, timeout=12)
    if ai and isinstance(ai.get("next_videos"), list):
        ai["source"] = f"gemini:{ai.get('_model', 'flash')}"
        COACH_CACHE_PATH.write_text(json.dumps(ai, indent=2, ensure_ascii=False), encoding="utf-8")
        return ai

    top_fr = franchises[0]["franchise"] if franchises else "Jujutsu Kaisen"
    fallback = {
        "source": "analytics-heuristic",
        "health_score": 76,
        "top_opportunity": f"{top_fr} drives your highest view velocity — pair 9:16 fast-hook Shorts with a linked 16:9 Hindi breakdown.",
        "retention_fixes": [
            "Ensure 100% of Shorts export in 9:16 or 1:1 (never 16:9) so YouTube places them in the Shorts feed.",
            "Hit viewers with action + bold caption inside 0.0-2.0s; keep Beat #1 <= 2.4s.",
            "Attach custom 1280x720 thumbnails & link every Short to a 16:9 recap to build watch hours.",
        ],
        "next_videos": [
            {
                "topic": f"Why {top_fr}'s Strongest Character Held Back (Hindi)",
                "mode": "remix-transform",
                "hook": "99% fans missed why he didn't use his real power here...",
                "why": f"Matches your top-performing {top_fr} audience cluster.",
            },
            {
                "topic": "Black Clover Asta Zero Mana Sacrifice Motivation Hindi",
                "mode": "ai-recreate",
                "hook": "Everyone laughed when he had ZERO magic — until this moment.",
                "why": "100% YPP-safe original AI manga format with proven engagement.",
            },
            {
                "topic": f"{top_fr} Full Hidden Lore & Power System Explained in Hindi",
                "mode": "longform-recap",
                "hook": "Start at the climax betrayal, then break down the whole secret.",
                "why": "Converts Shorts traffic into 4,000-hour YPP long-form watch time.",
            },
        ],
    }
    COACH_CACHE_PATH.write_text(json.dumps(fallback, indent=2, ensure_ascii=False), encoding="utf-8")
    return fallback
