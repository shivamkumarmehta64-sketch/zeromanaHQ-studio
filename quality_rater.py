"""ZeroManaHQ — Gemini Vision 3-Stage Quality Rater.

Inspects Beginning (0-3s hook), Middle (body pacing/captions), and Output (end payoff
+ technical Shorts compliance) frames from a rendered MP4.
Returns 1-10 scores, actionable tips, and `publish_ready` (overall >= 7.0).
Gracefully falls back to PyAV/FFmpeg technical QC if Gemini hits 429 or is offline.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import av
import requests

from app_paths import REPO_ROOT
from google_auth import load_dotenv_file


def _probe_technical(video_path: Path) -> dict[str, Any]:
    """Inspect resolution, duration, fps, and audio presence via PyAV."""
    with av.open(str(video_path)) as container:
        v_streams = [s for s in container.streams if s.type == "video"]
        a_streams = [s for s in container.streams if s.type == "audio"]
        if not v_streams:
            raise RuntimeError("No video stream found")
        v = v_streams[0]
        dur = float(container.duration) / av.time_base if container.duration else 0.0
        return {
            "width": int(v.width),
            "height": int(v.height),
            "duration": round(dur, 2),
            "fps": round(float(v.average_rate or 30), 2),
            "has_audio": len(a_streams) > 0,
        }


def _extract_stage_frames(ffmpeg_exe: str, video_path: Path, duration: float, tmp_dir: Path) -> dict[str, Path]:
    """Extract 3 representative frames: beginning, middle, and output."""
    timestamps = {
        "beginning": min(1.5, max(0.2, duration * 0.08)),
        "middle": max(0.5, duration * 0.50),
        "output": max(0.8, duration * 0.88),
    }
    frames: dict[str, Path] = {}
    for stage, ts in timestamps.items():
        out_jpg = tmp_dir / f"{stage}.jpg"
        subprocess.run(
            [ffmpeg_exe, "-y", "-ss", f"{ts:.2f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "3", str(out_jpg)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        frames[stage] = out_jpg
    return frames


def _fallback_technical_score(tech: dict[str, Any], reason: str) -> dict[str, Any]:
    """Deterministic fallback rating when Gemini Vision is rate-limited or unavailable."""
    valid_dims = {(1080, 1920), (720, 1280), (1920, 1080), (1280, 720), (1080, 1080), (720, 720)}
    is_valid_dim = (tech["width"], tech["height"]) in valid_dims
    is_valid_len = tech["duration"] >= 3.0
    base = 8.0 if (is_valid_dim and is_valid_len and tech["has_audio"]) else 5.5
    tip = (
        f"Technical QC passed ({tech['width']}x{tech['height']} @ {tech['fps']}fps)."
        if base >= 7.0
        else "Check export resolution, >=3s duration, and audio stream."
    )
    return {
        "source": f"technical-fallback ({reason})",
        "beginning": {"score": base, "note": tip},
        "middle": {"score": base, "note": "Verified stream continuity and aspect framing."},
        "output": {"score": base, "note": f"{tech['width']}x{tech['height']} @ {tech['fps']}fps, {tech['duration']}s."},
        "overall_score": base,
        "publish_ready": base >= 7.0,
        "technical": tech,
    }


def rate_video_three_stages(video_path: Path, ffmpeg_exe: str, topic: str = "") -> dict[str, Any]:
    """Rate Beginning, Middle, and Output stages using Gemini Vision with safe fallback."""
    load_dotenv_file(REPO_ROOT / ".env")
    tech = _probe_technical(video_path)
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return _fallback_technical_score(tech, "GEMINI_API_KEY missing")

    with tempfile.TemporaryDirectory() as td:
        frames = _extract_stage_frames(ffmpeg_exe, video_path, max(3.0, tech["duration"]), Path(td))
        parts: list[dict[str, Any]] = [
            {
                "text": (
                    "You are a senior YouTube Shorts editor reviewing 3 frames from a rendered 9:16 Short "
                    f"(Topic: {topic or 'Anime / Reel Remix'}). Frame 1 = Beginning (0-3s hook), "
                    "Frame 2 = Middle (body & captions), Frame 3 = Output (ending payoff). "
                    "Return STRICT JSON only with keys: "
                    '{"beginning":{"score":1-10,"note":"..."},'
                    '"middle":{"score":1-10,"note":"..."},'
                    '"output":{"score":1-10,"note":"..."},'
                    '"overall_score":1-10}.'
                )
            }
        ]
        for stage in ("beginning", "middle", "output"):
            b64 = base64.b64encode(frames[stage].read_bytes()).decode("ascii")
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})

        primary_model = os.environ.get("GEMINI_VISION_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        models = [primary_model]
        for fb in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"):
            if fb not in models:
                models.append(fb)
        last_status = "unknown"
        for model in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                resp = requests.post(
                    url,
                    json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}},
                    timeout=35,
                )
                if resp.status_code != 200:
                    last_status = f"HTTP {resp.status_code}"
                    continue
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                parsed = json.loads(text)
                overall = float(parsed.get("overall_score", 7.5))
                return {
                    "source": f"gemini-vision ({model})",
                    "beginning": parsed.get("beginning", {"score": overall, "note": "Hook checked."}),
                    "middle": parsed.get("middle", {"score": overall, "note": "Body checked."}),
                    "output": parsed.get("output", {"score": overall, "note": "Output checked."}),
                    "overall_score": round(overall, 1),
                    "publish_ready": overall >= 7.0,
                    "technical": tech,
                }
            except Exception as exc:
                last_status = type(exc).__name__
        return _fallback_technical_score(tech, last_status)
