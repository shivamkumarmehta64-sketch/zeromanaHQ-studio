"""ZeroManaHQ — Full YouTube Studio Channel Control & Analytics Engine.

Gives desktop users direct YouTube Studio parity at $0 extra cost:
- List all channel uploads across Private, Scheduled, Unlisted, and Public states
- Edit live video metadata, privacyStatus, publishAt scheduling, and custom thumbnails
- Convert .ass captions to .srt and upload tracks via youtube.captions().insert
- Read viewer comments, draft AI Hinglish/English replies via Gemini, post replies & moderate spam
- Create and populate YouTube playlists
- Query official YouTube Analytics v2 (Watch Time Hours, AVD, % Viewed, Traffic Sources, YPP Goals)
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from google_auth import (
    get_oauth_scope_status,
    get_youtube_analytics_service,
    get_youtube_studio_service,
)
from hermes_agent import CACHE_DIR
from yt_studio_ai import _call_gemini_json

STUDIO_VIDEOS_CACHE = CACHE_DIR / "studio_videos_cache.json"
YT_ANALYTICS_CACHE = CACHE_DIR / "yt_analytics_cache.json"


def _auth_required_payload(feature: str) -> dict[str, Any]:
    scopes = get_oauth_scope_status()
    return {
        "ok": False,
        "needs_reauth": True,
        "scope_status": scopes,
        "error": (
            f"{feature} requires YouTube Studio permissions (youtube.force-ssl & yt-analytics.readonly). "
            "Open Settings and click 'Upgrade / Re-Authorize Studio OAuth'."
        ),
    }


def _normalize_rfc3339(raw_ts: str) -> str:
    txt = str(raw_ts or "").strip()
    if not txt:
        return ""
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return txt if txt.endswith("Z") else f"{txt}Z"


def _parse_iso8601_duration(dur: str) -> int:
    """Parse ISO-8601 YouTube duration (e.g. 'PT45S', 'PT4M12S') into integer seconds."""
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", str(dur or ""))
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def _ass_time_to_srt(ts: str) -> str:
    """Convert ASS timestamp 'H:MM:SS.cs' into SRT timestamp 'HH:MM:SS,mmm'."""
    parts = ts.strip().split(":")
    if len(parts) != 3:
        return "00:00:00,000"
    h = int(parts[0])
    m = int(parts[1])
    sec_cs = parts[2].split(".")
    s = int(sec_cs[0])
    cs = int(sec_cs[1]) if len(sec_cs) > 1 else 0
    ms = min(999, cs * 10)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ass_to_srt(ass_path: Path, out_srt: Path | None = None) -> Path:
    """Convert a styled .ass subtitle file into clean plain-text .srt for YouTube upload."""
    if not ass_path.exists():
        raise FileNotFoundError(f"Subtitle file not found: {ass_path}")
    target = out_srt or ass_path.with_suffix(".srt")
    if ass_path.suffix.lower() == ".srt":
        return ass_path

    srt_blocks: list[str] = []
    idx = 1
    for line in ass_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        # Dialogue: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        start_s = _ass_time_to_srt(parts[1])
        end_s = _ass_time_to_srt(parts[2])
        raw_txt = re.sub(r"\{[^}]*\}", "", parts[9]).replace("\\N", "\n").strip()
        if not raw_txt:
            continue
        srt_blocks.append(f"{idx}\n{start_s} --> {end_s}\n{raw_txt}\n")
        idx += 1

    target.write_text("\n".join(srt_blocks) or "1\n00:00:00,000 --> 00:00:02,000\nZeroManaHQ\n", encoding="utf-8")
    return target


def list_my_channel_videos(max_results: int = 30, youtube: Any | None = None) -> dict[str, Any]:
    """List the authenticated user's uploaded videos across Private, Scheduled, Unlisted, and Public."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("My YT Channel list")

    try:
        ch_res = yt.channels().list(mine=True, part="id,snippet,statistics,contentDetails").execute()
        ch_items = ch_res.get("items") or []
        if not ch_items:
            return {"ok": False, "error": "No YouTube channel found on authorized Google account.", "videos": []}

        ch = ch_items[0]
        uploads_id = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_res = yt.playlistItems().list(
            playlistId=uploads_id,
            part="contentDetails",
            maxResults=max(1, min(50, int(max_results))),
        ).execute()
        vid_ids = [
            it["contentDetails"]["videoId"]
            for it in (pl_res.get("items") or [])
            if it.get("contentDetails", {}).get("videoId")
        ]

        videos: list[dict[str, Any]] = []
        if vid_ids:
            v_res = yt.videos().list(
                id=",".join(vid_ids),
                part="snippet,status,statistics,contentDetails",
            ).execute()
            for v in v_res.get("items") or []:
                snip = v.get("snippet", {})
                stat = v.get("status", {})
                stats = v.get("statistics", {})
                cdet = v.get("contentDetails", {})
                dur_sec = _parse_iso8601_duration(cdet.get("duration", ""))
                thumbs = snip.get("thumbnails") or {}
                thumb_url = (
                    (thumbs.get("medium") or thumbs.get("high") or thumbs.get("default") or {}).get("url")
                    or f"https://i.ytimg.com/vi/{v['id']}/hqdefault.jpg"
                )
                title = str(snip.get("title", ""))
                is_short = dur_sec <= 180 and ("#short" in title.lower() or dur_sec <= 65)
                videos.append({
                    "id": v["id"],
                    "title": title,
                    "description": str(snip.get("description", "")),
                    "tags": list(snip.get("tags") or []),
                    "category_id": str(snip.get("categoryId", "24")),
                    "privacy_status": str(stat.get("privacyStatus", "private")),
                    "publish_at": str(stat.get("publishAt") or ""),
                    "upload_status": str(stat.get("uploadStatus", "")),
                    "made_for_kids": bool(stat.get("selfDeclaredMadeForKids", False)),
                    "duration_sec": dur_sec,
                    "is_short": is_short,
                    "views": int(stats.get("viewCount") or 0),
                    "likes": int(stats.get("likeCount") or 0),
                    "comments": int(stats.get("commentCount") or 0),
                    "published_at": str(snip.get("publishedAt") or ""),
                    "thumbnail": thumb_url,
                    "url": f"https://www.youtube.com/watch?v={v['id']}",
                    "studio_url": f"https://studio.youtube.com/video/{v['id']}/edit",
                })

        payload = {
            "ok": True,
            "channel": {
                "id": ch["id"],
                "title": ch.get("snippet", {}).get("title", "ZeroManaHQ"),
                "subscribers": int(ch.get("statistics", {}).get("subscriberCount") or 0),
                "total_views": int(ch.get("statistics", {}).get("viewCount") or 0),
                "video_count": int(ch.get("statistics", {}).get("videoCount") or 0),
            },
            "videos": videos,
        }
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        STUDIO_VIDEOS_CACHE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload
    except HttpError as exc:
        if exc.resp.status in (401, 403):
            return {**_auth_required_payload("My YT Channel list"), "detail": str(exc)}
        return {"ok": False, "error": f"YouTube API error ({exc.resp.status}): {exc}", "videos": []}


def update_live_video(
    video_id: str,
    title: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
    category_id: str | None = None,
    privacy_status: str | None = None,
    publish_at: str | None = None,
    made_for_kids: bool | None = None,
    youtube: Any | None = None,
) -> dict[str, Any]:
    """Update live/private/scheduled YouTube video snippet and status via videos().update."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Updating live video metadata")

    cur = yt.videos().list(part="snippet,status", id=video_id).execute()
    items = cur.get("items") or []
    if not items:
        return {"ok": False, "error": f"Video '{video_id}' not found on channel."}

    existing = items[0]
    snip = dict(existing.get("snippet") or {})
    stat = dict(existing.get("status") or {})

    if title is not None and title.strip():
        snip["title"] = title.strip()[:100]
    if description is not None:
        snip["description"] = description.strip()
    if tags is not None:
        snip["tags"] = [str(t).strip() for t in tags if str(t).strip()][:30]
    if category_id is not None and category_id.strip():
        snip["categoryId"] = category_id.strip()

    # Keep only writable snippet fields expected by YouTube Data API v3
    writable_snippet = {
        k: snip[k]
        for k in ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
        if k in snip
    }
    if "categoryId" not in writable_snippet:
        writable_snippet["categoryId"] = "24"

    writable_status: dict[str, Any] = {
        "privacyStatus": stat.get("privacyStatus", "private"),
        "selfDeclaredMadeForKids": bool(stat.get("selfDeclaredMadeForKids", False))
        if made_for_kids is None
        else bool(made_for_kids),
    }
    if publish_at is not None:
        pub_norm = _normalize_rfc3339(publish_at)
        if pub_norm:
            writable_status["privacyStatus"] = "private"
            writable_status["publishAt"] = pub_norm
        elif privacy_status:
            writable_status["privacyStatus"] = privacy_status
    elif privacy_status in {"private", "unlisted", "public"}:
        writable_status["privacyStatus"] = privacy_status
        if stat.get("publishAt") and privacy_status == "private":
            writable_status["publishAt"] = stat["publishAt"]

    updated = yt.videos().update(
        part="snippet,status",
        body={"id": video_id, "snippet": writable_snippet, "status": writable_status},
    ).execute()
    return {
        "ok": True,
        "video_id": video_id,
        "title": updated.get("snippet", {}).get("title"),
        "privacy_status": updated.get("status", {}).get("privacyStatus"),
        "publish_at": updated.get("status", {}).get("publishAt", ""),
    }


def set_live_thumbnail(video_id: str, image_path: Path, youtube: Any | None = None) -> dict[str, Any]:
    """Attach or swap a custom JPEG/PNG thumbnail on a channel video."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Setting custom thumbnail")
    if not image_path.exists():
        return {"ok": False, "error": f"Thumbnail image not found: {image_path}"}
    mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
    res = yt.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(str(image_path), mimetype=mime),
    ).execute()
    return {"ok": True, "video_id": video_id, "items": res.get("items", [])}


def upload_video_captions(
    video_id: str,
    caption_path: Path,
    language: str = "en",
    name: str = "ZeroManaHQ Captions",
    youtube: Any | None = None,
) -> dict[str, Any]:
    """Upload a .srt or auto-converted .ass subtitle track to a YouTube video."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Uploading video captions")
    srt_path = ass_to_srt(caption_path)
    res = yt.captions().insert(
        part="snippet",
        body={"snippet": {"videoId": video_id, "language": language, "name": name, "isDraft": False}},
        media_body=MediaFileUpload(str(srt_path), mimetype="application/x-subrip"),
    ).execute()
    return {"ok": True, "video_id": video_id, "caption_id": res.get("id", ""), "srt_path": str(srt_path)}


def list_video_comments(video_id: str = "", max_results: int = 25, youtube: Any | None = None) -> dict[str, Any]:
    """List top-level comments across a video or the entire channel."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Reading channel comments")

    kwargs: dict[str, Any] = {
        "part": "snippet,replies",
        "order": "time",
        "textFormat": "plainText",
        "maxResults": max(1, min(50, int(max_results))),
    }
    if video_id.strip():
        kwargs["videoId"] = video_id.strip()
    else:
        ch_res = yt.channels().list(mine=True, part="id").execute()
        ch_items = ch_res.get("items") or []
        if not ch_items:
            return {"ok": False, "error": "Channel not found", "comments": []}
        kwargs["allThreadsRelatedToChannelId"] = ch_items[0]["id"]

    res = yt.commentThreads().list(**kwargs).execute()
    comments: list[dict[str, Any]] = []
    for item in res.get("items") or []:
        top = item.get("snippet", {}).get("topLevelComment", {})
        tsnip = top.get("snippet", {})
        replies = item.get("replies", {}).get("comments") or []
        comments.append({
            "thread_id": item.get("id", ""),
            "comment_id": top.get("id", ""),
            "video_id": tsnip.get("videoId", video_id),
            "author": tsnip.get("authorDisplayName", "Viewer"),
            "text": tsnip.get("textDisplay", ""),
            "like_count": int(tsnip.get("likeCount") or 0),
            "published_at": tsnip.get("publishedAt", ""),
            "reply_count": int(item.get("snippet", {}).get("totalReplyCount") or len(replies)),
            "can_reply": bool(item.get("snippet", {}).get("canReply", True)),
            "latest_replies": [
                {
                    "id": r.get("id", ""),
                    "author": r.get("snippet", {}).get("authorDisplayName", ""),
                    "text": r.get("snippet", {}).get("textDisplay", ""),
                }
                for r in replies[:3]
            ],
        })
    return {"ok": True, "comments": comments}


def generate_ai_reply_drafts(
    comments: list[dict[str, Any]],
    video_title: str = "",
    tone: str = "hinglish",
) -> dict[str, str]:
    """Generate short, warm, engaging reply drafts via Gemini (human approves before sending)."""
    if not comments:
        return {}
    compact = [
        {"comment_id": str(c.get("comment_id", "")), "author": c.get("author", ""), "text": str(c.get("text", ""))[:220]}
        for c in comments[:12]
        if c.get("comment_id")
    ]
    tone_desc = (
        "casual friendly Hinglish (Hindi+English anime fan vibe, respectful, high energy)"
        if tone == "hinglish"
        else ("clear Hindi" if tone == "hindi" else "natural concise English")
    )
    prompt = (
        f"You are replying as @ZeroManaHQ to viewers under video {video_title or 'your anime upload'}.\n"
        f"Tone: {tone_desc}. Keep every reply under 160 chars, thank viewers genuinely, and ask a short follow-up anime question when fitting.\n"
        f"Comments: {json.dumps(compact, ensure_ascii=False)}\n"
        "Return STRICT JSON mapping exact comment_id -> reply_text string."
    )
    ai = _call_gemini_json(prompt, timeout=14)
    if ai:
        drafts = {c["comment_id"]: str(ai[c["comment_id"]]).strip() for c in compact if c["comment_id"] in ai}
        if drafts:
            return drafts

    out: dict[str, str] = {}
    for c in compact:
        cid = c["comment_id"]
        txt_low = c["text"].lower()
        if "?" in txt_low or "which" in txt_low or "episode" in txt_low or "kaun" in txt_low:
            out[cid] = "Thanks bhai! Ye scene anime ke Season 2 arc se hai — aapka favourite moment kaunsa tha?"
        elif "song" in txt_low or "music" in txt_low or "bgm" in txt_low:
            out[cid] = "Glad aapko BGM pasand aaya! Next part jaldi drop ho raha hai — stay tuned!"
        else:
            out[cid] = f"Thank you so much for watching! Agla breakdown kis anime character par chahiye?"
    return out


def post_comment_reply(parent_comment_id: str, text: str, youtube: Any | None = None) -> dict[str, Any]:
    """Post a manual/approved reply under a viewer comment thread."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Replying to comments")
    clean = str(text or "").strip()
    if not clean:
        return {"ok": False, "error": "Reply text cannot be empty."}
    res = yt.comments().insert(
        part="snippet",
        body={"snippet": {"parentId": parent_comment_id, "textOriginal": clean}},
    ).execute()
    return {"ok": True, "reply_id": res.get("id", ""), "text": clean}


def moderate_comment(comment_id: str, status: str = "heldForReview", youtube: Any | None = None) -> dict[str, Any]:
    """Moderate a comment ('published', 'heldForReview', 'rejected')."""
    if status not in {"published", "heldForReview", "rejected"}:
        return {"ok": False, "error": f"Invalid moderation status: {status}"}
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Moderating comments")
    yt.comments().setModerationStatus(id=comment_id, moderationStatus=status).execute()
    return {"ok": True, "comment_id": comment_id, "status": status}


def list_my_playlists(max_results: int = 25, youtube: Any | None = None) -> dict[str, Any]:
    """List user's YouTube playlists."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Listing playlists")
    res = yt.playlists().list(
        mine=True,
        part="snippet,status,contentDetails",
        maxResults=max(1, min(50, int(max_results))),
    ).execute()
    playlists = [
        {
            "id": p["id"],
            "title": p.get("snippet", {}).get("title", ""),
            "description": p.get("snippet", {}).get("description", ""),
            "privacy_status": p.get("status", {}).get("privacyStatus", "public"),
            "item_count": int(p.get("contentDetails", {}).get("itemCount") or 0),
        }
        for p in (res.get("items") or [])
    ]
    return {"ok": True, "playlists": playlists}


def create_playlist(
    title: str,
    description: str = "",
    privacy: str = "public",
    youtube: Any | None = None,
) -> dict[str, Any]:
    """Create a YouTube playlist for anime series organization."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Creating playlist")
    res = yt.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {"title": title.strip()[:150], "description": description.strip()},
            "status": {"privacyStatus": privacy if privacy in {"public", "unlisted", "private"} else "public"},
        },
    ).execute()
    return {"ok": True, "id": res.get("id", ""), "title": res.get("snippet", {}).get("title", title)}


def add_to_playlist(playlist_id: str, video_id: str, youtube: Any | None = None) -> dict[str, Any]:
    """Insert a YouTube video into an existing playlist."""
    yt = youtube or get_youtube_studio_service()
    if yt is None:
        return _auth_required_payload("Adding video to playlist")
    res = yt.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    ).execute()
    return {"ok": True, "playlist_item_id": res.get("id", ""), "playlist_id": playlist_id, "video_id": video_id}


def fetch_studio_analytics(
    days: int = 28,
    analytics_svc: Any | None = None,
    youtube: Any | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch official YouTube Analytics v2 KPIs + YPP monetization progress (4,000h / 10M Shorts)."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not force_refresh and analytics_svc is None and YT_ANALYTICS_CACHE.exists():
        try:
            cached = json.loads(YT_ANALYTICS_CACHE.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("ok"):
                return cached
        except Exception:
            pass

    ya = analytics_svc or get_youtube_analytics_service()
    if ya is None:
        return _auth_required_payload("YouTube Analytics v2")

    yt = youtube or get_youtube_studio_service()
    subs_count = 0
    if yt is not None:
        try:
            ch_res = yt.channels().list(mine=True, part="statistics").execute()
            subs_count = int((ch_res.get("items") or [{}])[0].get("statistics", {}).get("subscriberCount") or 0)
        except Exception:
            pass

    today = datetime.now(timezone.utc).date()
    start_window = (today - timedelta(days=max(7, int(days)))).isoformat()
    start_90d = (today - timedelta(days=90)).isoformat()
    start_365d = (today - timedelta(days=365)).isoformat()
    end_date = today.isoformat()

    try:
        summary_res = ya.reports().query(
            ids="channel==MINE",
            startDate=start_window,
            endDate=end_date,
            metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,subscribersGained",
        ).execute()
        s_row = (summary_res.get("rows") or [[0, 0, 0, 0.0, 0, 0]])[0]

        ypp_res = ya.reports().query(
            ids="channel==MINE",
            startDate=start_365d,
            endDate=end_date,
            metrics="estimatedMinutesWatched,views",
        ).execute()
        y_row = (ypp_res.get("rows") or [[0, 0]])[0]

        shorts_res = ya.reports().query(
            ids="channel==MINE",
            startDate=start_90d,
            endDate=end_date,
            metrics="views",
            filters="creatorContentType==SHORTS",
        ).execute()
        sh_row = (shorts_res.get("rows") or [[0]])[0]

        traffic_res = ya.reports().query(
            ids="channel==MINE",
            startDate=start_window,
            endDate=end_date,
            dimensions="insightTrafficSourceType",
            metrics="views",
            sort="-views",
        ).execute()
        traffic = [
            {"source": str(r[0]), "views": int(r[1])}
            for r in (traffic_res.get("rows") or [])[:6]
        ]

        top_vids_res = ya.reports().query(
            ids="channel==MINE",
            startDate=start_window,
            endDate=end_date,
            dimensions="video",
            metrics="views,averageViewDuration,averageViewPercentage,estimatedMinutesWatched",
            maxResults=10,
            sort="-views",
        ).execute()
        per_video = {
            str(r[0]): {
                "views": int(r[1]),
                "avd_sec": round(float(r[2]), 1),
                "avg_pct_viewed": round(float(r[3]), 1),
                "watch_hours": round(float(r[4]) / 60.0, 2),
            }
            for r in (top_vids_res.get("rows") or [])
        }

        watch_hours_365 = round(float(y_row[0]) / 60.0, 2)
        shorts_views_90d = int(sh_row[0])
        payload = {
            "ok": True,
            "window_days": days,
            "summary": {
                "views": int(s_row[0]),
                "watch_hours": round(float(s_row[1]) / 60.0, 2),
                "avd_sec": round(float(s_row[2]), 1),
                "avg_pct_viewed": round(float(s_row[3]), 1),
                "likes": int(s_row[4]),
                "subs_gained": int(s_row[5]),
            },
            "ypp": {
                "subscribers": subs_count,
                "subs_goal": 1000,
                "watch_hours_365d": watch_hours_365,
                "watch_hours_goal": 4000,
                "shorts_views_90d": shorts_views_90d,
                "shorts_views_goal": 10_000_000,
            },
            "traffic_sources": traffic,
            "per_video": per_video,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
        }
        YT_ANALYTICS_CACHE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
    except HttpError as exc:
        if exc.resp.status in (401, 403):
            return {**_auth_required_payload("YouTube Analytics v2"), "detail": str(exc)}
        return {"ok": False, "error": f"YouTube Analytics error ({exc.resp.status}): {exc}"}
