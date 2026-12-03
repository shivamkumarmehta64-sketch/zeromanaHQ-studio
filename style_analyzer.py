"""ZeroManaHQ — Style Cloner (STYLE refrence/ Analyzer).

Analyzes 2-3 reference Reels (.mp4/.mkv) placed in `STYLE refrence/` using PySceneDetect
and OpenCV to extract cut pacing, average shot duration, contrast/saturation targets,
and writes `STYLE refrence/style_profile.json`. Falls back to a built-in viral
dark-anime preset when no reference Reels are present.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from scenedetect import ContentDetector, detect

from app_paths import REPO_ROOT

STYLE_DIR = REPO_ROOT / "STYLE refrence"
PROFILE_PATH = STYLE_DIR / "style_profile.json"

DEFAULT_STYLE_PROFILE: dict[str, Any] = {
    "source": "builtin-dark-anime-preset",
    "avg_cut_duration": 2.4,
    "min_cut_duration": 1.4,
    "max_cut_duration": 3.5,
    "contrast": 1.08,
    "saturation": 1.14,
    "brightness": 0.015,
    "zoom_punch_min": 0.90,
    "zoom_punch_max": 0.96,
    "transition": "fade",
    "transition_duration": 0.14,
    "caption_primary_color": "&H002828FF",
    "reference_count": 0,
}


def _analyze_single_reel(video_path: Path) -> dict[str, float]:
    """Extract cut pacing and visual color statistics from a reference Reel."""
    scenes = detect(str(video_path), ContentDetector(threshold=27.0))
    durations: list[float] = []
    for start, end in scenes:
        dur = end.get_seconds() - start.get_seconds()
        if dur >= 0.4:
            durations.append(dur)

    cap = cv2.VideoCapture(str(video_path))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    vid_dur = total_frames / max(1.0, fps)

    sats: list[float] = []
    contrasts: list[float] = []
    for frac in (0.15, 0.35, 0.55, 0.75, 0.9):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total_frames * frac))
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        sats.append(float(np.mean(hsv[:, :, 1])) / 255.0)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        contrasts.append(float(np.std(gray)) / 64.0)
    cap.release()

    avg_cut = float(np.median(durations)) if durations else min(3.0, max(1.5, vid_dur / 6.0))
    return {
        "avg_cut": float(np.clip(avg_cut, 1.2, 4.5)),
        "saturation": float(np.clip(np.mean(sats) * 1.45 if sats else 1.14, 0.95, 1.35)),
        "contrast": float(np.clip(np.mean(contrasts) * 1.08 if contrasts else 1.08, 1.0, 1.22)),
    }


def analyze_style_references(style_dir: Path = STYLE_DIR) -> dict[str, Any]:
    """Analyze reference Reels in STYLE refrence/ and save style_profile.json."""
    style_dir.mkdir(parents=True, exist_ok=True)
    refs = sorted(
        p for p in style_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}
    )
    if not refs:
        profile = dict(DEFAULT_STYLE_PROFILE)
        profile["updated_at"] = datetime.now(timezone.utc).isoformat()
        PROFILE_PATH.write_text(json.dumps(profile, indent=2), encoding="utf-8")
        return profile

    metrics = [_analyze_single_reel(r) for r in refs[:5]]
    avg_cut = round(float(np.mean([m["avg_cut"] for m in metrics])), 2)
    profile = dict(DEFAULT_STYLE_PROFILE)
    profile.update({
        "source": "analyzed-style-references",
        "reference_files": [r.name for r in refs[:5]],
        "reference_count": len(refs[:5]),
        "avg_cut_duration": avg_cut,
        "min_cut_duration": round(max(1.0, avg_cut * 0.65), 2),
        "max_cut_duration": round(min(4.5, avg_cut * 1.35), 2),
        "contrast": round(float(np.mean([m["contrast"] for m in metrics])), 2),
        "saturation": round(float(np.mean([m["saturation"] for m in metrics])), 2),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    PROFILE_PATH.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return profile


def load_style_profile() -> dict[str, Any]:
    """Load cached style_profile.json, or build/return default profile."""
    if PROFILE_PATH.exists():
        try:
            data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "avg_cut_duration" in data:
                return data
        except Exception:
            pass
    return analyze_style_references()


def learn_style_from_urls(urls: list[str], style_dir: Path = STYLE_DIR) -> dict[str, Any]:
    """Download up to 5 reference Reels/Shorts URLs into STYLE refrence/ and rebuild style_profile.json."""
    import subprocess
    import sys

    clean_urls = [u.strip() for u in (urls or []) if str(u).strip().startswith(("http://", "https://"))][:5]
    if not clean_urls:
        raise ValueError("Provide at least one valid Instagram or YouTube URL.")
    style_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-warnings",
        "-f",
        "mp4/best",
        "-o",
        str(style_dir / "ref_%(id)s.%(ext)s"),
        *clean_urls,
    ]
    kwargs: dict[str, Any] = {"capture_output": True, "text": True, "timeout": 180}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(cmd, **kwargs)
    if res.returncode != 0 and not any(style_dir.glob("ref_*.*")):
        raise RuntimeError((res.stderr or res.stdout or "yt-dlp failed")[-300:])
    return analyze_style_references(style_dir=style_dir)


if __name__ == "__main__":
    print(json.dumps(analyze_style_references(), indent=2))
