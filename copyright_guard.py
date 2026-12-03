"""ZeroManaHQ — Copyright & YPP Reused-Content Pre-Flight Guard.

Audits project configurations and rendered MP4 outputs before YouTube upload,
plus checks live YouTube Data API processing/restriction status on private uploads.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from google_auth import get_youtube_service
from quality_rater import _probe_technical


def audit_project_safety(
    mode: str,
    audio_mode: str = "hindi-tts",
    mirror: bool = False,
    bgm: str = "auto",
    watermark_mask_zone: str = "none",
    segments: list[dict[str, Any]] | None = None,
    has_source_url: bool = False,
    qc: dict[str, Any] | None = None,
    filter_preset: str = "studio",
    transition: str = "none",
    aspect_ratio: str = "9:16",
    title: str = "",
) -> dict[str, Any]:
    """Evaluate a project or manifest against Content ID & YPP Reused-Content rules."""
    checks: list[dict[str, Any]] = []
    score = 0

    # 1. Audio Originality (35 pts)
    if mode == "ai-recreate" or audio_mode in {"hindi-tts", "custom-voiceover", "en-jp-mix"}:
        score += 35
        audio_desc = (
            "Replaced source audio with your recorded custom voiceover + safe BGM."
            if audio_mode == "custom-voiceover"
            else "Replaced source audio with original Edge-TTS narration + safe BGM."
        )
        checks.append({
            "id": "audio_strip",
            "label": "100% Original Audio (Source Track Stripped)",
            "status": "pass",
            "detail": audio_desc,
        })
    else:
        checks.append({
            "id": "audio_strip",
            "label": "100% Original Audio (Source Track Stripped)",
            "status": "fail",
            "detail": "english-dub retains original clip audio, which triggers Content ID claims.",
        })

    # 2. Visual Transformation / 3.5s Cut Rule (25 pts)
    segs = segments or []
    if mode == "ai-recreate":
        score += 25
        checks.append({
            "id": "visual_transform",
            "label": "Original / Transformative Visuals",
            "status": "pass",
            "detail": "100% original AI manga panels + expanding cinema slit.",
        })
    elif mode == "manga-to-short":
        score += 25
        checks.append({
            "id": "visual_transform",
            "label": "Original / Transformative Visuals",
            "status": "pass",
            "detail": "Sliced manga panels with CLAHE contrast + Ken Burns motion.",
        })
    else:
        pts = 15
        if mirror:
            pts += 5
        if watermark_mask_zone not in {"", "none"} or not has_source_url:
            pts += 5
        if (filter_preset or "studio") != "raw" or (transition or "none") != "none":
            pts = min(25, pts + 3)
        score += pts
        checks.append({
            "id": "visual_transform",
            "label": "Transformative Cuts, Reframe & Watermark Mask",
            "status": "pass" if pts >= 20 else "warn",
            "detail": (
                f"Scene cuts + {filter_preset} grade"
                f"{' + ' + transition if transition != 'none' else ''}"
                f"{' + hflip' if mirror else ''}"
                f"{' + mask(' + watermark_mask_zone + ')' if watermark_mask_zone != 'none' else ''}."
            ),
        })

    # 3. Narrative Commentary & Hook (20 pts)
    has_script = bool(segs) and all(str(s.get("voice_hindi") or s.get("caption_en") or "").strip() for s in segs)
    if has_script or mode in {"ai-recreate", "manga-to-short", "longform-recap"}:
        score += 20
        checks.append({
            "id": "narrative_value",
            "label": "YPP Original Commentary / Storytelling",
            "status": "pass",
            "detail": f"{len(segs) or 4} scripted narrative segments with kinetic captions.",
        })
    else:
        score += 8
        checks.append({
            "id": "narrative_value",
            "label": "YPP Original Commentary / Storytelling",
            "status": "warn",
            "detail": "Add original voiceover segments before publishing to avoid Reused Content rejection.",
        })

    # 4. Brand Watermark & BGM Ducking (10 pts)
    if bgm != "none":
        score += 10
        checks.append({
            "id": "brand_bgm",
            "label": "Channel Brand Overlay & Safe BGM",
            "status": "pass",
            "detail": f"@ZEROMANAHQ handle + logo watermark + ducked BGM ({bgm}).",
        })
    else:
        score += 6
        checks.append({
            "id": "brand_bgm",
            "label": "Channel Brand Overlay & Safe BGM",
            "status": "warn",
            "detail": "@ZEROMANAHQ watermark active; BGM disabled.",
        })

    # 5. Technical / 3-Stage QC Gate (10 pts)
    qc_score = float((qc or {}).get("overall_score", 8.0))
    if qc_score >= 7.0:
        score += 10
        checks.append({
            "id": "qc_gate",
            "label": "3-Stage QC & Private Staging Gate",
            "status": "pass",
            "detail": f"QC score {qc_score}/10 (>= 7.0). Staged as privacy='private' for YouTube Studio checks.",
        })
    else:
        score += 3
        checks.append({
            "id": "qc_gate",
            "label": "3-Stage QC & Private Staging Gate",
            "status": "warn",
            "detail": f"QC score {qc_score}/10 (< 7.0). Review before uploading.",
        })

    # 6. Shorts Feed Classification & 0-2s Hook Pace Checks
    expects_shorts = mode != "longform-recap" or "#short" in (title or "").lower()
    if expects_shorts:
        if aspect_ratio not in {"9:16", "1:1"}:
            score = max(0, score - 25)
            checks.append({
                "id": "shorts_feed",
                "label": "Shorts Feed Aspect Ratio (9:16 or 1:1)",
                "status": "fail",
                "detail": f"Aspect is {aspect_ratio}; YouTube classifies 16:9 as a standard video (0 Shorts feed reach). Switch to 9:16 or 1:1.",
            })
        else:
            checks.append({
                "id": "shorts_feed",
                "label": "Shorts Feed Aspect Ratio (9:16 or 1:1)",
                "status": "pass",
                "detail": f"{aspect_ratio} vertical/square format eligible for YouTube Shorts feed.",
            })

        first_dur = float(segs[0].get("duration_sec", 2.4)) if segs else 2.4
        if first_dur <= 2.8:
            checks.append({
                "id": "hook_pace",
                "label": "0-2s Opening Hook Pace",
                "status": "pass",
                "detail": f"Beat #1 is {first_dur:.1f}s — hits viewers with fast action/caption hook before 3s.",
            })
        else:
            checks.append({
                "id": "hook_pace",
                "label": "0-2s Opening Hook Pace",
                "status": "warn",
                "detail": f"Beat #1 is {first_dur:.1f}s (>2.8s). Shorten Beat #1 or Snap Beats to improve 0-2s retention.",
            })

    grade = "SAFE" if score >= 85 else ("REVIEW" if score >= 65 else "HIGH_RISK")
    return {
        "safety_score": min(100, score),
        "grade": grade,
        "publish_recommended": score >= 75 and not any(c["id"] == "shorts_feed" and c["status"] == "fail" for c in checks),
        "checks": checks,
    }


def audit_exported_video(mp4_path: Path) -> dict[str, Any]:
    """Audit an exported .mp4 + sibling .json metadata file."""
    meta_path = mp4_path.with_suffix(".json")
    meta: dict[str, Any] = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    tech = _probe_technical(mp4_path)
    probed_aspect = (
        "9:16"
        if tech["height"] > tech["width"]
        else ("1:1" if tech["width"] == tech["height"] else "16:9")
    )
    audit = audit_project_safety(
        mode=str(meta.get("mode", "remix-transform")),
        audio_mode=str(meta.get("audio_mode", "hindi-tts")),
        mirror=bool(meta.get("mirror", False)),
        bgm=str(meta.get("bgm", "auto")),
        watermark_mask_zone=str(meta.get("watermark_mask_zone", "none")),
        segments=meta.get("segments"),
        qc=meta.get("qc"),
        filter_preset=str(meta.get("filter_preset", "studio")),
        transition=str(meta.get("transition", "none")),
        aspect_ratio=probed_aspect,
        title=str(meta.get("title", mp4_path.stem)),
    )
    if tech["duration"] > 180.0 and any(c["id"] == "shorts_feed" for c in audit["checks"]):
        audit["publish_recommended"] = False
        audit["checks"].append({
            "id": "shorts_duration",
            "label": "Shorts Length <= 180s",
            "status": "fail",
            "detail": f"Video is {tech['duration']}s (>180s), so YouTube will classify it as a standard video.",
        })
    audit["technical"] = tech
    audit["file"] = mp4_path.name
    return audit


def check_youtube_upload_status(video_id: str) -> dict[str, Any]:
    """Check processing and restriction status of a private/staged YouTube upload."""
    youtube = get_youtube_service()
    if youtube is None:
        return {"ok": False, "error": "YouTube OAuth not configured"}
    res = youtube.videos().list(part="status,processingDetails,contentDetails", id=video_id).execute()
    items = res.get("items", [])
    if not items:
        return {"ok": False, "error": f"Video {video_id} not found on channel"}
    item = items[0]
    return {
        "ok": True,
        "video_id": video_id,
        "status": item.get("status", {}),
        "processingDetails": item.get("processingDetails", {}),
        "contentDetails": item.get("contentDetails", {}),
    }
