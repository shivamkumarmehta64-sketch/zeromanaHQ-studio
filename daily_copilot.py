"""ZeroManaHQ — Everyday Creator Copilot, Publish Calendar & Cross-Link Helper."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app_paths import REPO_ROOT
from hermes_agent import CACHE_DIR, OUTPUT_DIR

COPILOT_STATE_PATH = CACHE_DIR / "daily_copilot.json"
STUDIO_VIDEOS_CACHE = CACHE_DIR / "studio_videos_cache.json"
CHANNEL_CACHE_PATH = CACHE_DIR / "channel_research.json"
TRENDS_CACHE_PATH = CACHE_DIR / "anime_trends_cache.json"
SOURCE_DIR = REPO_ROOT / "RAW footage"


def _load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def suggest_next_slots(days: int = 7, booked_slots: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Generate a 7-day publishing slot grid (18:30 & 20:30 local peak slots) with conflict awareness."""
    now = datetime.now()
    booked_keys: dict[str, list[dict[str, Any]]] = {}
    for item in booked_slots or []:
        raw_ts = str(item.get("scheduled_at") or "").strip()
        if not raw_ts:
            continue
        try:
            dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone().replace(tzinfo=None)
            slot_key = dt.strftime("%Y-%m-%d %H")
            booked_keys.setdefault(slot_key, []).append(item)
        except ValueError:
            continue

    calendar: list[dict[str, Any]] = []
    for d in range(days):
        day_dt = (now + timedelta(days=d)).replace(minute=0, second=0, microsecond=0)
        slots = []
        for hour in (18, 20):
            slot_dt = day_dt.replace(hour=hour, minute=30)
            is_past = slot_dt <= now + timedelta(minutes=20)
            key = slot_dt.strftime("%Y-%m-%d %H")
            matches = booked_keys.get(key, [])
            slots.append({
                "time_label": f"{hour:02d}:30",
                "iso_local": slot_dt.strftime("%Y-%m-%dT%H:%M"),
                "status": "booked" if matches else ("past" if is_past else "open"),
                "items": matches,
            })
        calendar.append({
            "date": day_dt.strftime("%Y-%m-%d"),
            "weekday": day_dt.strftime("%a"),
            "slots": slots,
        })
    return calendar


def build_publish_calendar(days: int = 7) -> dict[str, Any]:
    """Merge local scheduled exports & live scheduled YouTube drafts into a 7-day planner."""
    booked: list[dict[str, Any]] = []
    if OUTPUT_DIR.exists():
        for mp4 in OUTPUT_DIR.glob("*.mp4"):
            meta_p = mp4.with_suffix(".json")
            meta = _load_json(meta_p, {})
            sched = str(meta.get("scheduled_at") or "").strip()
            if sched:
                booked.append({
                    "source": "local",
                    "id": mp4.name,
                    "title": str(meta.get("title") or mp4.stem),
                    "scheduled_at": sched,
                    "aspect_ratio": str(meta.get("aspect_ratio", "9:16")),
                })

    studio_cache = _load_json(STUDIO_VIDEOS_CACHE, {})
    for v in studio_cache.get("videos") or []:
        if v.get("publish_at"):
            booked.append({
                "source": "youtube",
                "id": v["id"],
                "title": v.get("title", ""),
                "scheduled_at": v["publish_at"],
                "aspect_ratio": "9:16" if v.get("is_short") else "16:9",
            })

    grid = suggest_next_slots(days=days, booked_slots=booked)
    next_open = None
    for day in grid:
        for slot in day["slots"]:
            if slot["status"] == "open":
                next_open = f"{day['date']} {slot['time_label']} ({slot['iso_local']})"
                break
        if next_open:
            break

    return {"days": grid, "booked_count": len(booked), "next_recommended_slot": next_open or ""}


def list_channel_link_targets() -> list[dict[str, Any]]:
    """Return your own channel 16:9 breakdown videos & top Shorts for 1-click Related Video cross-linking."""
    targets: list[dict[str, Any]] = []
    seen: set[str] = set()

    studio_cache = _load_json(STUDIO_VIDEOS_CACHE, {})
    for v in studio_cache.get("videos") or []:
        vid = str(v.get("id") or "")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        targets.append({
            "id": vid,
            "title": str(v.get("title") or ""),
            "type": "Short" if v.get("is_short") else "Video (16:9)",
            "views": int(v.get("views") or 0),
            "url": f"https://youtu.be/{vid}",
        })

    raw_ch = _load_json(CHANNEL_CACHE_PATH, {})
    for tab in raw_ch.get("entries") or []:
        is_short_tab = "short" in str(tab.get("title", "")).lower()
        for entry in tab.get("entries") or []:
            vid = str(entry.get("id") or "")
            if not vid or vid in seen:
                continue
            seen.add(vid)
            targets.append({
                "id": vid,
                "title": str(entry.get("title") or ""),
                "type": "Short" if is_short_tab else "Video (16:9)",
                "views": int(entry.get("view_count") or 0),
                "url": f"https://youtu.be/{vid}",
            })

    # Prioritize 16:9 Videos first so Shorts-to-Longform watch hour funnels are effortless
    targets.sort(key=lambda x: (0 if "16:9" in x["type"] else 1, -x["views"]))
    return targets[:30]


def build_daily_copilot(force_refresh: bool = False) -> dict[str, Any]:
    """Generate today's prioritized 4-step creator checklist with 1-click Editor launch payloads."""
    today_key = datetime.now().strftime("%Y-%m-%d")
    saved = _load_json(COPILOT_STATE_PATH, {})
    done_map: dict[str, bool] = (saved.get("done") or {}) if saved.get("date") == today_key else {}

    # Inspect raw footage, un-uploaded local exports, and trending topics
    raw_files = sorted(
        [p for p in SOURCE_DIR.glob("*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".mov"}],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ) if SOURCE_DIR.exists() else []

    uploaded_log = _load_json(OUTPUT_DIR / "uploaded_log.json", {})
    local_exports = sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True) if OUTPUT_DIR.exists() else []
    pending_exports = [p.name for p in local_exports if p.name not in uploaded_log]

    trends_cache = _load_json(TRENDS_CACHE_PATH, {})
    top_trend = None
    for cached_q in trends_cache.values():
        items = cached_q.get("results") or []
        if items:
            top_trend = items[0]
            break

    cal = build_publish_calendar(days=7)
    primary_raw = str(raw_files[0]) if raw_files else ""
    raw_title = raw_files[0].stem.replace(".", " ")[:48] if raw_files else "Black Clover Asta Zero Mana Power"

    tasks = [
        {
            "id": "daily_hook_short",
            "title": "1. Draft Today's Fast 9:16 Hook Short (Peak 18:30 IST)",
            "subtitle": (
                f"Using local clip: {raw_files[0].name[:38]}" if raw_files
                else (f"Trending topic: {top_trend.get('title', '')[:42]}" if top_trend else "9:16 fast beat-drop with 0-2s hook")
            ),
            "done": bool(done_map.get("daily_hook_short", False)),
            "action": "editor",
            "launch": {
                "mode": "remix-transform" if (primary_raw or top_trend) else "ai-recreate",
                "topic": (top_trend.get("title") if top_trend else f"{raw_title} Hindi Breakdown #Shorts")[:80],
                "url": str(top_trend.get("url") or "") if (not primary_raw and top_trend) else "",
                "source_video": primary_raw,
                "hook": "WAIT — 99% fans missed what really happened here...",
            },
        },
        {
            "id": "daily_ai_original",
            "title": "2. Render 100% Safe AI Manga Short (Peak 20:30 IST)",
            "subtitle": "Zero copyright claim risk · Gemini Hindi script + Cloudflare Flux + Madhur VO",
            "done": bool(done_map.get("daily_ai_original", False)),
            "action": "editor",
            "launch": {
                "mode": "ai-recreate",
                "topic": "He Had Zero Magic — Yet Surpassed Everyone #Shorts",
                "url": "",
                "source_video": "",
                "hook": "Sabne usse kamzor kaha — par asli raaz abhi baaki tha!",
            },
        },
        {
            "id": "daily_package_upload",
            "title": f"3. Stage & Schedule Pending Exports ({len(pending_exports)} ready locally)",
            "subtitle": f"Next free peak slot: {cal['next_recommended_slot'] or 'Today 18:30'}",
            "done": bool(done_map.get("daily_package_upload", False)),
            "action": "content",
            "launch": None,
        },
        {
            "id": "daily_comments_engage",
            "title": "4. Reply to Viewer Comments with AI Hinglish Drafts",
            "subtitle": "Boosts early engagement & pushes viewers to your 16:9 Hindi recaps",
            "done": bool(done_map.get("daily_comments_engage", False)),
            "action": "comments",
            "launch": None,
        },
    ]

    state = {
        "date": today_key,
        "done": {t["id"]: t["done"] for t in tasks},
        "tasks": tasks,
        "pending_exports": pending_exports,
        "calendar": cal,
        "link_targets": list_channel_link_targets(),
    }
    if force_refresh or not COPILOT_STATE_PATH.exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        COPILOT_STATE_PATH.write_text(json.dumps({"date": today_key, "done": state["done"]}, indent=2), encoding="utf-8")
    return state


def toggle_copilot_task(task_id: str, done: bool | None = None) -> dict[str, Any]:
    """Toggle a checklist item in Today's AI Daily Brief."""
    today_key = datetime.now().strftime("%Y-%m-%d")
    saved = _load_json(COPILOT_STATE_PATH, {})
    done_map: dict[str, bool] = dict((saved.get("done") or {}) if saved.get("date") == today_key else {})
    done_map[task_id] = (not bool(done_map.get(task_id, False))) if done is None else bool(done)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    COPILOT_STATE_PATH.write_text(json.dumps({"date": today_key, "done": done_map}, indent=2), encoding="utf-8")
    return build_daily_copilot(force_refresh=False)
