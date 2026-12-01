"""ZeroManaHQ — Modular Media Pipeline Helpers.

Provides resource-safe, cross-platform (Windows + Linux/Cloud) building blocks:
- Cross-platform font resolution (Windows Impact / Linux DejaVuSans-Bold)
- BGM library discovery (`STYLE refrence/bgm/*.mp3`) + synthetic dark ambient fallback
- Librosa beat-sync timestamps
- Faster-Whisper English Dub transcription -> .ass captions (unloads model immediately)
- OpenCV lightweight face-center detection for smart 9:16 reframing
- HyperFrames kinetic hook overlay renderer (`--format webm --low-memory-mode`)
- Cache pruning to protect tight disk space
"""

from __future__ import annotations

import gc
import html
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import av
import cv2
import librosa

from hermes_agent import escape_ass_text, format_ass_timestamp

REPO_ROOT = Path(__file__).resolve().parent
STYLE_DIR = REPO_ROOT / "STYLE refrence"
BGM_DIR = STYLE_DIR / "bgm"
LEGACY_BGM = STYLE_DIR / "bgm.mp3"
CACHE_DIR = REPO_ROOT / "cache"


def get_impact_font_path() -> str | None:
    """Return an existing bold display font path across Windows and Linux."""
    candidates = [
        r"C:\Windows\Fonts\impact.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return None


def get_ffmpeg_drawtext_font() -> str:
    """Return a safe FFmpeg drawtext font option for Windows or Linux."""
    fp = get_impact_font_path()
    if not fp:
        return "font='Sans'"
    escaped = fp.replace("\\", "/").replace(":", "\\:")
    return f"fontfile='{escaped}'"


def list_bgm_tracks() -> list[dict[str, str]]:
    """List available BGM audio files in STYLE refrence/bgm/ and STYLE refrence/bgm.mp3."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    tracks: list[dict[str, str]] = []
    if LEGACY_BGM.exists():
        tracks.append({"name": LEGACY_BGM.name, "path": str(LEGACY_BGM)})
    for p in sorted(BGM_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in {".mp3", ".wav", ".m4a"}:
            tracks.append({"name": p.name, "path": str(p)})
    return tracks


def ensure_default_bgm(ffmpeg_exe: str) -> Path:
    """Create a subtle dark ambient synth loop if no BGM tracks exist yet."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    auto_bgm = BGM_DIR / "ambient_dark_auto.mp3"
    if auto_bgm.exists() and auto_bgm.stat().st_size > 10_000:
        return auto_bgm
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=55:duration=30,volume=0.35",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=110:duration=30,volume=0.18",
        "-filter_complex",
        "[0:a][1:a]amix=inputs=2,lowpass=f=240,aecho=0.8:0.88:60:0.4,afade=t=in:d=1.5,afade=t=out:st=28.5:d=1.5[a]",
        "-map",
        "[a]",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "128k",
        str(auto_bgm),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return auto_bgm


def resolve_bgm_path(bgm_choice: str, ffmpeg_exe: str) -> Path | None:
    """Resolve user BGM choice ('none', 'auto', or filename) to an audio Path."""
    choice = (bgm_choice or "auto").strip()
    if choice.lower() == "none":
        return None
    if choice.lower() != "auto":
        for item in list_bgm_tracks():
            if item["name"] == choice or item["path"] == choice:
                return Path(item["path"])
    tracks = list_bgm_tracks()
    if tracks:
        return Path(tracks[0]["path"])
    return ensure_default_bgm(ffmpeg_exe)


def detect_bgm_beats(bgm_path: Path | None, max_beats: int = 12) -> list[float]:
    """Return beat timestamps (seconds) from BGM using librosa, with safe fallback."""
    if bgm_path is None or not bgm_path.exists():
        return [round(i * 2.4, 2) for i in range(max_beats)]
    try:
        y, sr = librosa.load(str(bgm_path), sr=22050, duration=30.0)
        _, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        times = librosa.frames_to_time(beat_frames, sr=sr)
        filtered: list[float] = []
        for t in times:
            ft = round(float(t), 2)
            if not filtered or ft - filtered[-1] >= 1.6:
                filtered.append(ft)
        return filtered[:max_beats] if filtered else [round(i * 2.4, 2) for i in range(max_beats)]
    except Exception:
        return [round(i * 2.4, 2) for i in range(max_beats)]


def detect_face_center_x(video_path: Path, timestamp: float) -> float | None:
    """Return normalized horizontal face center (0.0..1.0) at timestamp, or None."""
    try:
        cap = cv2.VideoCapture(str(video_path))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(timestamp * fps)))
        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            return None
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        detector = cv2.CascadeClassifier(cascade_path)
        faces = detector.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(40, 40))
        if len(faces) == 0:
            return None
        x, _, w, _ = max(faces, key=lambda b: b[2] * b[3])
        return float((x + w / 2.0) / max(1, frame.shape[1]))
    except Exception:
        return None


def transcribe_english_ass(
    source_video: Path,
    out_ass: Path,
    primary_color: str = "&H002828FF",
) -> tuple[Path, list[dict[str, Any]], float]:
    """Transcribe source video audio via faster-whisper (base) and write .ass captions."""
    from faster_whisper import WhisperModel

    with av.open(str(source_video)) as container:
        dur = float(container.duration) / av.time_base if container.duration else 30.0

    # Try GPU first; fall back to CPU int8 if CUDA runtime DLLs (e.g. cublas64_12.dll) are absent
    try:
        model = WhisperModel("base", device="auto", compute_type="int8")
        segments_iter, _ = model.transcribe(str(source_video), beam_size=1, word_timestamps=True)
        raw_segments = list(segments_iter)
    except RuntimeError:
        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments_iter, _ = model.transcribe(str(source_video), beam_size=1, word_timestamps=True)
        raw_segments = list(segments_iter)
    del model
    gc.collect()

    timed: list[dict[str, Any]] = []
    ass_lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 1",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Impact,72,{primary_color},&H00FFFFFF,&H00000000,&H96000000,"
        "-1,0,0,0,100,100,1,0,1,6,3,2,64,64,250,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    for seg in raw_segments:
        text = seg.text.strip()
        if not text:
            continue
        start_s = float(seg.start)
        end_s = max(start_s + 0.6, float(seg.end))
        words = text.split()
        # Group into <= 5-word chunks so 9:16 captions never overflow horizontally
        chunks = [" ".join(words[i : i + 5]) for i in range(0, len(words), 5)]
        chunk_dur = (end_s - start_s) / max(1, len(chunks))
        for idx, chunk in enumerate(chunks):
            c_start = start_s + idx * chunk_dur
            c_end = c_start + chunk_dur
            ass_lines.append(
                f"Dialogue: 0,{format_ass_timestamp(c_start)},{format_ass_timestamp(c_end)},"
                f"Default,,0,0,0,,{{\\fad(80,80)}}{escape_ass_text(chunk)}"
            )
            timed.append({"start": round(c_start, 2), "end": round(c_end, 2), "duration_sec": round(chunk_dur, 2), "caption_en": chunk})

    if not timed:
        timed = [{"start": 0.0, "end": min(55.0, dur), "duration_sec": min(55.0, dur), "caption_en": ""}]

    out_ass.write_text("\n".join(ass_lines) + "\n", encoding="utf-8")
    return out_ass, timed, min(58.0, max(4.0, dur))


def render_hyperframes_hook(title: str, work_dir: Path, duration: float = 2.2) -> Path | None:
    """Render a transparent 2.2s HyperFrames kinetic hook overlay (.webm) if hyperframes CLI is available."""
    hf_exe = shutil.which("hyperframes")
    if not hf_exe:
        return None

    hf_dir = work_dir / "hf_hook"
    hf_dir.mkdir(parents=True, exist_ok=True)
    safe_title = html.escape((title.split("|")[0] or "NEVER GIVE UP").strip()[:44].upper())

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <style>
    html, body {{
      margin: 0; padding: 0; width: 1080px; height: 1920px;
      background: transparent; overflow: hidden;
      font-family: Impact, "Arial Black", sans-serif;
    }}
    .hook-wrap {{
      position: absolute; top: 180px; left: 50%;
      transform: translateX(-50%);
      padding: 16px 34px;
      border-radius: 14px;
      background: rgba(12, 12, 16, 0.86);
      border: 3px solid #ff2d38;
      box-shadow: 0 12px 40px rgba(255, 45, 56, 0.45);
      color: #ffffff;
      font-size: 46px;
      letter-spacing: 1.5px;
      text-align: center;
      white-space: nowrap;
      animation: popIn 2.2s ease-out forwards;
    }}
    @keyframes popIn {{
      0%   {{ opacity: 0; transform: translateX(-50%) scale(0.82); }}
      14%  {{ opacity: 1; transform: translateX(-50%) scale(1.04); }}
      24%  {{ opacity: 1; transform: translateX(-50%) scale(1.00); }}
      82%  {{ opacity: 1; transform: translateX(-50%) scale(1.00); }}
      100% {{ opacity: 0; transform: translateX(-50%) translateY(-16px); }}
    }}
  </style>
</head>
<body data-width="1080" data-height="1920" data-fps="30" data-duration="{duration:.2f}">
  <div id="__composition" data-duration="{duration:.2f}" data-fps="30" data-width="1080" data-height="1920">
    <div class="hook-wrap">{safe_title}</div>
  </div>
</body>
</html>
"""
    (hf_dir / "index.html").write_text(html_doc, encoding="utf-8")
    out_webm = work_dir / "hook_overlay.webm"
    try:
        subprocess.run(
            [
                hf_exe,
                "render",
                str(hf_dir),
                "--format",
                "webm",
                "--low-memory-mode",
                "-q",
                "draft",
                "-o",
                str(out_webm),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=50,
        )
        return out_webm if out_webm.exists() else None
    except Exception:
        return None


def prune_cache(max_keep: int = 4) -> None:
    """Keep only the newest `max_keep` items in cache/downloads and cache/hermes_work."""
    for sub in (CACHE_DIR / "downloads", CACHE_DIR / "hermes_work"):
        if not sub.exists():
            continue
        entries = sorted(sub.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in entries[max_keep:]:
            try:
                if old.is_dir():
                    shutil.rmtree(old, ignore_errors=True)
                else:
                    old.unlink(missing_ok=True)
            except Exception:
                pass
