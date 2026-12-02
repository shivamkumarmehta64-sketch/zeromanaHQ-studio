"""ZeroManaHQ - AI Video Transformer & Copyright-Safe Editor.

Converts any source anime video into a 100% branded ZeroManaHQ YouTube Short:
- Strips 100% of original copyrighted audio (dialogue & music)
- Generates original Hindi script (Gemini) + Hindi Edge-TTS voiceover (hi-IN-MadhurNeural)
- Two modes:
  1. ai-recreate (100% YPP-safe): Generates 4 original B&W + crimson AI manga panels
     via Cloudflare Workers AI and renders the ZeroManaHQ expanding cinema slit.
  2. remix-transform: Extracts scene-change clips from --input, crops to 9:16,
     applies transformative color grade/vignette/slit, overlays ZeroManaHQ watermark
     + @ZEROMANAHQ handle, and replaces audio with original Hindi TTS + BGM.
- Outputs 1080x1920 MP4 (h264_nvenc GPU or libx264 CPU), 1280x720 thumbnail, and JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import av
from PIL import Image, ImageDraw, ImageFont
from scenedetect import ContentDetector, detect as scenedetect_detect

from google_auth import load_dotenv_file
from hermes_agent import (
    CACHE_DIR,
    DEFAULT_STYLE,
    DEFAULT_VOICE,
    LATEST_MANIFEST,
    OUTPUT_DIR,
    REPO_ROOT,
    WATERMARK_PATH,
    WORK_ROOT,
    escape_ffmpeg_filter_path,
    generate_hindi_voice_and_ass,
    generate_script,
    get_ffmpeg_exe,
    run_hermes,
    slugify,
    supports_nvenc,
)
from media_pipeline import (
    detect_bgm_beats,
    detect_face_center_x,
    get_ffmpeg_drawtext_font,
    get_impact_font_path,
    prune_cache,
    render_hyperframes_hook,
    resolve_bgm_path,
    transcribe_english_ass,
)
from quality_rater import rate_video_three_stages
from style_analyzer import load_style_profile
from manga_converter import load_manga_images, render_manga_short

LOGO_PATH = REPO_ROOT / "STYLE refrence" / "zeromanahq_custom_logo.png"
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"


def probe_video_info(video_path: Path) -> dict[str, Any]:
    """Inspect duration, resolution, and fps of source video using PyAV."""
    with av.open(str(video_path)) as container:
        v = container.streams.video[0]
        dur = float(container.duration) / av.time_base if container.duration else 30.0
        return {
            "duration": max(4.0, dur),
            "width": v.width,
            "height": v.height,
            "fps": float(v.average_rate or 30),
        }


def download_source_url(url: str, ffmpeg_exe: str) -> tuple[Path, str]:
    """Download a video from Instagram Reel / YouTube / TikTok / X via yt-dlp."""
    dl_dir = CACHE_DIR / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(dl_dir / "%(id)s.%(ext)s")

    base_cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--ffmpeg-location",
        ffmpeg_exe,
        "--no-playlist",
        "-f",
        "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        out_tmpl,
    ]
    cookies_file = os.environ.get("YTDLP_COOKIES_FILE", "").strip()
    cookies_browser = os.environ.get("YTDLP_COOKIES_BROWSER", "").strip()
    if cookies_file and Path(cookies_file).exists():
        base_cmd.extend(["--cookies", cookies_file])
    elif cookies_browser:
        base_cmd.extend(["--cookies-from-browser", cookies_browser])

    # Fetch title first (best-effort) so auto-topic can use the Reel caption
    extracted_title = ""
    try:
        meta_res = subprocess.run(
            [*base_cmd, "--skip-download", "--print", "%(title)s", url],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if meta_res.returncode == 0 and meta_res.stdout.strip():
            extracted_title = meta_res.stdout.strip().splitlines()[-1][:120]
    except (OSError, subprocess.SubprocessError):
        pass

    dl_cmd = [*base_cmd, "--print", "after_move:filepath", url]
    last_err = ""
    for attempt in range(1, 4):
        try:
            res = subprocess.run(dl_cmd, check=True, capture_output=True, text=True, timeout=180)
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            if not lines:
                raise RuntimeError(f"yt-dlp returned no output path for {url}")
            video_path = Path(lines[-1])
            if not video_path.exists():
                raise FileNotFoundError(f"Downloaded file missing: {video_path}")
            print(f"[Transformer] Downloaded URL -> {video_path.name}")
            return video_path, extracted_title
        except subprocess.CalledProcessError as exc:
            last_err = (exc.stderr or exc.stdout or str(exc)).strip()
        except Exception as exc:
            last_err = str(exc)
        if attempt < 3:
            wait_s = 2**attempt
            print(f"[Transformer] Download attempt {attempt}/3 failed; retrying in {wait_s}s...")
            time.sleep(wait_s)

    raise RuntimeError(
        f"Failed to download {url} after 3 attempts: {last_err}\n"
        "Tip: For private/rate-limited Instagram Reels, set YTDLP_COOKIES_BROWSER=edge (or chrome) in .env."
    )


def detect_scene_timestamps(ffmpeg_exe: str, video_path: Path, max_clips: int = 8) -> list[float]:
    """Detect hard scene-change timestamps via PySceneDetect, falling back to evenly spaced timestamps."""
    info = probe_video_info(video_path)
    dur = info["duration"]
    timestamps: list[float] = []
    try:
        scenes = scenedetect_detect(str(video_path), ContentDetector(threshold=27.0))
        for start, _ in scenes:
            t = start.get_seconds()
            if 0.3 < t < dur - 2.2 and (not timestamps or t - timestamps[-1] >= 1.8):
                timestamps.append(round(t, 2))
    except Exception:
        pass

    if len(timestamps) < max_clips:
        step = max(1.6, (dur - 2.5) / max(1, max_clips))
        timestamps = [round(i * step, 2) for i in range(max_clips)]

    return timestamps[:max_clips]


def generate_thumbnail(ffmpeg_exe: str, source_video: Path, title_text: str, out_thumb: Path) -> Path:
    """Create a 1280x720 ZeroManaHQ branded thumbnail from the transformed video."""
    tmp_frame = CACHE_DIR / "transformer_thumb_frame.png"
    info = probe_video_info(source_video)
    seek_t = min(max(1.0, info["duration"] * 0.45), max(1.0, info["duration"] - 1.0))

    subprocess.run(
        [ffmpeg_exe, "-y", "-ss", f"{seek_t:.2f}", "-i", str(source_video), "-frames:v", "1", str(tmp_frame)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    frame = Image.open(tmp_frame).convert("RGBA")
    canvas = Image.new("RGBA", (1280, 720), (5, 5, 8, 255))
    frame_ratio = frame.width / max(1, frame.height)
    target_h = 720
    target_w = int(target_h * frame_ratio)
    resized = frame.resize((target_w, target_h))
    canvas.paste(resized, ((1280 - target_w) // 2, 0))

    if LOGO_PATH.exists():
        lg = Image.open(LOGO_PATH).convert("RGBA").resize((140, 140))
        canvas.paste(lg, (36, 36), lg)

    draw = ImageDraw.Draw(canvas)
    font_path = get_impact_font_path()
    try:
        font = ImageFont.truetype(font_path, 52) if font_path else ImageFont.load_default()
    except OSError:
        font = ImageFont.load_default()
    draw.text((196, 76), "ZEROMANAHQ", fill=(255, 40, 48, 255), font=font, stroke_width=4, stroke_fill=(0, 0, 0, 255))
    canvas.convert("RGB").save(out_thumb, quality=95)
    return out_thumb


def _apply_watermark_mask_filter(
    cur_v: str,
    zone: str,
    canvas_w: int,
    canvas_h: int,
    filter_parts: list[str],
) -> str:
    """Blur out a third-party watermark/handle zone safely using split+crop+gblur+overlay."""
    z = (zone or "none").strip().lower()
    if z in {"", "none"}:
        return cur_v
    box_w = int(canvas_w * 0.34)
    box_h = int(canvas_h * 0.085)
    pad_x = int(canvas_w * 0.04)
    pad_y = int(canvas_h * 0.05)
    coords = {
        "top-left": (pad_x, pad_y),
        "top-right": (canvas_w - box_w - pad_x, pad_y),
        "bottom-left": (pad_x, canvas_h - box_h - pad_y),
        "bottom-right": (canvas_w - box_w - pad_x, canvas_h - box_h - pad_y),
        "bottom-center": ((canvas_w - box_w) // 2, int(canvas_h * 0.80)),
    }
    if z not in coords:
        return cur_v
    bx, by = coords[z]
    filter_parts.append(f"{cur_v}split=2[wm_base][wm_src]")
    filter_parts.append(f"[wm_src]crop={box_w}:{box_h}:{bx}:{by},gblur=sigma=20[wm_blur]")
    filter_parts.append(f"[wm_base][wm_blur]overlay={bx}:{by}[with_mask]")
    return "[with_mask]"


def render_remix_transform(
    ffmpeg_exe: str,
    source_video: Path,
    timed_segments: list[dict[str, Any]],
    voice_path: Path | None,
    ass_path: Path,
    duration: float,
    out_mp4: Path,
    mirror: bool = False,
    audio_mode: str = "hindi-tts",
    bgm_path: Path | None = None,
    style_profile: dict[str, Any] | None = None,
    hook_overlay: Path | None = None,
    watermark_mask_zone: str = "none",
    outro_trim_sec: float = 0.0,
) -> None:
    """Transform source clips into 1080x1920 ZeroManaHQ Short with style-matched pacing & BGM ducking."""
    fps = 30
    prof = style_profile or {}
    contrast = float(prof.get("contrast", 1.08))
    saturation = float(prof.get("saturation", 1.14))
    brightness = float(prof.get("brightness", 0.015))
    z_min = float(prof.get("zoom_punch_min", 0.90))
    z_max = float(prof.get("zoom_punch_max", 0.96))

    info = probe_video_info(source_video)
    src_dur = max(2.5, info["duration"] - max(0.0, float(outro_trim_sec or 0.0)))
    is_vertical = info["width"] < info["height"]

    active_segments = timed_segments[:8] if timed_segments else [{"duration_sec": duration}]
    num_clips = max(1, len(active_segments))
    scenes_t = detect_scene_timestamps(ffmpeg_exe, source_video, max_clips=num_clips)
    beats = detect_bgm_beats(bgm_path, max_beats=num_clips)

    cmd: list[str] = [ffmpeg_exe, "-y"]
    if is_vertical:
        base_inputs = 0
    else:
        cmd.extend([
            "-f", "lavfi", "-i", f"color=c=#000000:s=1080x1920:r={fps}:d={duration:.3f}",
            "-f", "lavfi", "-i", f"color=c=#000000:s=1080x960:r={fps}:d={duration:.3f}",
        ])
        base_inputs = 2

    seg_durs = [max(1.5, float(s.get("duration_sec", duration / num_clips))) for s in active_segments]
    for idx, seg_dur in enumerate(seg_durs):
        raw_t = float(active_segments[idx].get("start_sec", scenes_t[idx % len(scenes_t)]))
        if idx < len(beats) and audio_mode == "hindi-tts":
            raw_t = min(max(0.0, raw_t), max(0.0, src_dur - seg_dur))
        start_t = min(raw_t, max(0.0, src_dur - seg_dur))
        cmd.extend(["-stream_loop", "-1", "-ss", f"{start_t:.2f}", "-t", f"{seg_dur:.3f}", "-i", str(source_video)])

    next_idx = base_inputs + len(seg_durs)
    voice_idx = -1
    if audio_mode == "hindi-tts" and voice_path is not None:
        voice_idx = next_idx
        next_idx += 1
        cmd.extend(["-i", str(voice_path)])

    use_bgm = bgm_path is not None and bgm_path.exists()
    bgm_idx = -1
    if use_bgm:
        bgm_idx = next_idx
        next_idx += 1
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])

    use_watermark = WATERMARK_PATH.exists()
    wm_idx = -1
    if use_watermark:
        wm_idx = next_idx
        next_idx += 1
        cmd.extend(["-i", str(WATERMARK_PATH)])

    use_hook = hook_overlay is not None and hook_overlay.exists()
    hook_idx = -1
    if use_hook:
        hook_idx = next_idx
        next_idx += 1
        cmd.extend(["-c:v", "libvpx-vp9", "-i", str(hook_overlay)])

    filter_parts: list[str] = []
    flip_filter = "hflip," if mirror else ""
    concat_labels: list[str] = []
    audio_concat_labels: list[str] = []

    for i in range(len(seg_durs)):
        in_idx = base_inputs + i
        crop_factor = f"{z_min:.2f}" if (i % 2 == 1) else f"{z_max:.2f}"
        if is_vertical:
            filter_parts.append(
                f"[{in_idx}:v]{flip_filter}crop=iw*{crop_factor}:ih*{crop_factor},"
                f"scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,setsar=1,"
                f"eq=contrast={contrast:.2f}:saturation={saturation:.2f}:brightness={brightness:.3f},"
                f"unsharp=5:5:0.75:3:3:0.35,vignette=PI/6,fps={fps},format=yuv420p[c{i}]"
            )
        else:
            # Smart face-centered horizontal crop for landscape anime/clips
            start_t = min(float(active_segments[i].get("start_sec", scenes_t[i % len(scenes_t)])), max(0.0, src_dur - 1.0))
            face_cx = detect_face_center_x(source_video, start_t + 0.5)
            x_expr = f"max(0,min(iw-ow,iw*{face_cx:.3f}-ow/2))" if face_cx is not None else "(iw-ow)/2"
            filter_parts.append(
                f"[{in_idx}:v]{flip_filter}crop=iw*0.92:ih*0.92:{x_expr}:(ih-oh)/2,"
                f"scale=1080:1120:force_original_aspect_ratio=increase,"
                f"crop=1080:1120,setsar=1,eq=contrast={contrast:.2f}:saturation={saturation:.2f}:brightness={brightness:.3f},"
                f"vignette=PI/5,fps={fps},format=yuv420p[c{i}]"
            )
        concat_labels.append(f"[c{i}]")
        if audio_mode == "english-dub":
            filter_parts.append(f"[{in_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]")
            audio_concat_labels.append(f"[a{i}]")

    if is_vertical:
        filter_parts.append(f"{''.join(concat_labels)}concat=n={len(seg_durs)}:v=1:a=0[canvas]")
    else:
        filter_parts.append(f"{''.join(concat_labels)}concat=n={len(seg_durs)}:v=1:a=0[strip]")
        filter_parts.append("[0:v][strip]overlay=x=0:y=(H-h)/2[with_strip]")
        filter_parts.append("[1:v]split=2[topbar][botbar]")
        filter_parts.append(
            f"[with_strip][topbar]overlay=x=0:y='-14-(546*min(t/{duration:.3f},1))':eof_action=pass[masked_top]"
        )
        filter_parts.append(
            f"[masked_top][botbar]overlay=x=0:y='974+(546*min(t/{duration:.3f},1))':eof_action=pass[canvas]"
        )

    cur_v = "[canvas]"
    cur_v = _apply_watermark_mask_filter(cur_v, watermark_mask_zone, 1080, 1920, filter_parts)
    if use_hook:
        filter_parts.append(f"{cur_v}[{hook_idx}:v]overlay=0:0:eof_action=pass[with_hook]")
        cur_v = "[with_hook]"

    if use_watermark:
        filter_parts.append(f"[{wm_idx}:v]scale=175:-1,format=rgba,colorchannelmixer=aa=0.82[wm]")
        filter_parts.append(f"{cur_v}[wm]overlay=W-w-36:48[with_wm]")
        cur_v = "[with_wm]"

    font_opt = get_ffmpeg_drawtext_font()
    filter_parts.append(
        f"{cur_v}drawtext=text='@ZEROMANAHQ':{font_opt}:"
        f"fontsize=42:fontcolor=white@0.85:borderw=3:bordercolor=black:x=(w-text_w)/2:y=h-175[with_handle]"
    )

    escaped_ass = escape_ffmpeg_filter_path(ass_path)
    filter_parts.append(f"[with_handle]ass='{escaped_ass}'[vout]")

    # Audio graph: either Hindi TTS or Original English Dub, with sidechaincompress BGM ducking
    if audio_mode == "english-dub":
        filter_parts.append(f"{''.join(audio_concat_labels)}concat=n={len(seg_durs)}:v=0:a=1[dub_raw]")
        filter_parts.append("[dub_raw]highpass=f=80,loudnorm=I=-14:TP=-1.5:LRA=11[speech]")
    else:
        filter_parts.append(f"[{voice_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[speech]")

    if use_bgm:
        filter_parts.append("[speech]asplit=2[sp_sc][sp_mix]")
        filter_parts.append(f"[{bgm_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.22[bgm_pre]")
        filter_parts.append("[bgm_pre][sp_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=280[bgm_ducked]")
        filter_parts.append("[sp_mix][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2[amixed]")
        filter_parts.append("[amixed]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    else:
        filter_parts.append("[speech]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")

    use_nvenc = supports_nvenc(ffmpeg_exe)
    v_codec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]
        if use_nvenc
        else ["-c:v", "libx264", "-preset", "veryfast"]
    )

    cmd.extend([
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        *v_codec_args,
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ])

    subprocess.run(cmd, check=True)
    enc = "h264_nvenc (GPU)" if use_nvenc else "libx264 (CPU)"
    print(f"[Transformer] Rendered [{audio_mode}] [{enc}] -> {out_mp4}")


def render_longform_recap(
    ffmpeg_exe: str,
    source_video: Path,
    timed_segments: list[dict[str, Any]],
    voice_path: Path,
    ass_path: Path,
    duration: float,
    out_mp4: Path,
    mirror: bool = False,
    bgm_path: Path | None = None,
    style_profile: dict[str, Any] | None = None,
    watermark_mask_zone: str = "none",
    outro_trim_sec: float = 0.0,
) -> None:
    """Render a 16:9 (1920x1080) transformative anime recap/breakdown video with <=3.5s clips."""
    fps = 30
    prof = style_profile or {}
    contrast = float(prof.get("contrast", 1.08))
    saturation = float(prof.get("saturation", 1.14))
    brightness = float(prof.get("brightness", 0.015))

    info = probe_video_info(source_video)
    src_dur = max(2.5, info["duration"] - max(0.0, float(outro_trim_sec or 0.0)))

    # Break total duration into <=3.5s transformative sub-clips for Content ID safety
    sub_clips: list[tuple[float, float]] = []
    scenes_t = detect_scene_timestamps(ffmpeg_exe, source_video, max_clips=16)
    elapsed = 0.0
    idx = 0
    while elapsed < duration - 0.2:
        chunk_d = min(3.4, duration - elapsed)
        if chunk_d < 1.0 and sub_clips:
            prev_s, prev_d = sub_clips[-1]
            sub_clips[-1] = (prev_s, prev_d + chunk_d)
            break
        start_t = scenes_t[idx % len(scenes_t)] if scenes_t else ((idx * 4.5) % max(1.0, src_dur - chunk_d))
        start_t = min(float(start_t), max(0.0, src_dur - chunk_d))
        sub_clips.append((start_t, chunk_d))
        elapsed += chunk_d
        idx += 1

    cmd: list[str] = [ffmpeg_exe, "-y"]
    for start_t, chunk_d in sub_clips:
        cmd.extend(["-stream_loop", "-1", "-ss", f"{start_t:.2f}", "-t", f"{chunk_d:.3f}", "-i", str(source_video)])

    voice_idx = len(sub_clips)
    cmd.extend(["-i", str(voice_path)])

    next_idx = voice_idx + 1
    use_bgm = bgm_path is not None and bgm_path.exists()
    bgm_idx = -1
    if use_bgm:
        bgm_idx = next_idx
        next_idx += 1
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])

    use_watermark = WATERMARK_PATH.exists()
    wm_idx = -1
    if use_watermark:
        wm_idx = next_idx
        cmd.extend(["-i", str(WATERMARK_PATH)])

    filter_parts: list[str] = []
    flip_filter = "hflip," if mirror else ""
    concat_labels: list[str] = []
    for i in range(len(sub_clips)):
        crop_scale = "crop=iw*0.92:ih*0.92:(iw-ow)/2:(ih-oh)/2" if i % 2 == 0 else "crop=iw*0.86:ih*0.86:(iw-ow)/2:(ih-oh)/2"
        filter_parts.append(
            f"[{i}:v]{flip_filter}{crop_scale},"
            f"scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,"
            f"eq=contrast={contrast:.2f}:saturation={saturation:.2f}:brightness={brightness:.3f},"
            f"vignette=PI/6,fps={fps},format=yuv420p[c{i}]"
        )
        concat_labels.append(f"[c{i}]")

    filter_parts.append(f"{''.join(concat_labels)}concat=n={len(sub_clips)}:v=1:a=0[canvas]")
    cur_v = _apply_watermark_mask_filter("[canvas]", watermark_mask_zone, 1920, 1080, filter_parts)

    if use_watermark:
        filter_parts.append(f"[{wm_idx}:v]scale=180:-1,format=rgba,colorchannelmixer=aa=0.82[wm]")
        filter_parts.append(f"{cur_v}[wm]overlay=W-w-36:32[with_wm]")
        cur_v = "[with_wm]"

    font_opt = get_ffmpeg_drawtext_font()
    filter_parts.append(
        f"{cur_v}drawtext=text='@ZEROMANAHQ':{font_opt}:"
        f"fontsize=32:fontcolor=white@0.82:borderw=2:bordercolor=black:x=36:y=36[with_handle]"
    )

    escaped_ass = escape_ffmpeg_filter_path(ass_path)
    filter_parts.append(f"[with_handle]ass='{escaped_ass}'[vout]")

    filter_parts.append(f"[{voice_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[speech]")
    if use_bgm:
        filter_parts.append("[speech]asplit=2[sp_sc][sp_mix]")
        filter_parts.append(f"[{bgm_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.20[bgm_pre]")
        filter_parts.append("[bgm_pre][sp_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=280[bgm_ducked]")
        filter_parts.append("[sp_mix][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2[amixed]")
        filter_parts.append("[amixed]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    else:
        filter_parts.append("[speech]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")

    use_nvenc = supports_nvenc(ffmpeg_exe)
    v_codec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]
        if use_nvenc
        else ["-c:v", "libx264", "-preset", "veryfast"]
    )
    cmd.extend([
        "-filter_complex",
        ";".join(filter_parts),
        "-map", "[vout]",
        "-map", "[aout]",
        *v_codec_args,
        "-pix_fmt", "yuv420p",
        "-r", str(fps),
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        str(out_mp4),
    ])
    subprocess.run(cmd, check=True)
    enc = "h264_nvenc (GPU)" if use_nvenc else "libx264 (CPU)"
    print(f"[Transformer] Rendered 16:9 long-form [{enc}] -> {out_mp4}")


def run_transformer(
    topic: str,
    mode: str = "ai-recreate",
    input_video: Path | None = None,
    url: str | None = None,
    style: str = DEFAULT_STYLE,
    voice: str = DEFAULT_VOICE,
    mirror: bool = False,
    audio_mode: str = "hindi-tts",
    bgm: str = "auto",
    storyboard_only: bool = False,
    storyboard_path: Path | None = None,
    watermark_mask_zone: str = "none",
    outro_trim_sec: float = 0.0,
) -> dict[str, Any]:
    """Run ZeroManaHQ AI Video Transformer with storyboard, HyperFrames, BGM ducking, and 3-Stage QC."""
    load_dotenv_file(REPO_ROOT / ".env")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = get_ffmpeg_exe()
    style_profile = load_style_profile()

    if storyboard_path and storyboard_path.exists():
        sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
        topic = sb.get("topic", topic)
        mode = sb.get("mode", mode)
        style = sb.get("style", style)
        audio_mode = sb.get("audio_mode", audio_mode)
        bgm = sb.get("bgm", bgm)
        mirror = bool(sb.get("mirror", mirror))
        if sb.get("source_video"):
            input_video = Path(sb["source_video"])
        url = sb.get("url") or url
        watermark_mask_zone = str(sb.get("watermark_mask_zone", watermark_mask_zone))
        outro_trim_sec = float(sb.get("outro_trim_sec", outro_trim_sec))
    else:
        sb = None

    extracted_title = ""
    if (input_video is None or not input_video.exists()) and url and url.strip():
        input_video, extracted_title = download_source_url(url.strip(), ffmpeg_exe)
        if mode == "ai-recreate":
            mode = "remix-transform"

    if mode == "ai-recreate":
        if storyboard_only:
            pkg = generate_script(topic, style)
            sb_data = {
                "topic": topic,
                "mode": mode,
                "style": style,
                "audio_mode": audio_mode,
                "bgm": bgm,
                "mirror": mirror,
                "title": pkg["title"],
                "segments": pkg["segments"],
                "style_profile": style_profile,
            }
            STORYBOARD_PATH.write_text(json.dumps(sb_data, indent=2, ensure_ascii=False), encoding="utf-8")
            return sb_data

        manifest = run_hermes(topic=topic, style=style, voice=voice, output_dir=OUTPUT_DIR)
        thumb_path = OUTPUT_DIR / f"{manifest['slug']}_thumb.jpg"
        generate_thumbnail(ffmpeg_exe, Path(manifest["video_path"]), manifest["title"], thumb_path)
        qc = rate_video_three_stages(Path(manifest["video_path"]), ffmpeg_exe, manifest["title"])
        manifest["thumbnail_path"] = str(thumb_path)
        manifest["mode"] = "ai-recreate"
        manifest["audio_mode"] = "hindi-tts"
        manifest["qc"] = qc
        LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        prune_cache()
        return manifest

    if input_video is None or not input_video.exists():
        raise FileNotFoundError(f"{mode} mode requires a valid --input <file/folder> or --url <link>.")

    effective_topic = (extracted_title or topic) if topic.strip().lower() in {"", "auto"} else topic
    slug = slugify(f"{effective_topic}_{'manga' if mode == 'manga-to-short' else audio_mode}_remix")
    work_dir = WORK_ROOT / slug
    work_dir.mkdir(parents=True, exist_ok=True)

    bgm_path = resolve_bgm_path(bgm, ffmpeg_exe)
    if sb and sb.get("segments"):
        package = {
            "title": sb.get("title") or f"{effective_topic} | Never Give Up #Shorts",
            "description": sb.get("description") or f"{effective_topic} #Shorts",
            "tags": sb.get("tags", ["shorts", "anime", "motivation"]),
            "pinned_comment": sb.get("pinned_comment", ""),
            "source": "storyboard",
            "segments": sb["segments"],
        }
    else:
        package = generate_script(effective_topic, style)

    if mode == "longform-recap":
        voice_path, ass_path, timed_segments, duration = generate_hindi_voice_and_ass(
            package["segments"], voice, work_dir, ffmpeg_exe
        )
        out_mp4 = OUTPUT_DIR / f"{slug}_16x9.mp4"
        out_meta = OUTPUT_DIR / f"{slug}_16x9.json"
        out_thumb = OUTPUT_DIR / f"{slug}_16x9_thumb.jpg"
        render_longform_recap(
            ffmpeg_exe=ffmpeg_exe,
            source_video=input_video,
            timed_segments=timed_segments,
            voice_path=voice_path,
            ass_path=ass_path,
            duration=duration,
            out_mp4=out_mp4,
            mirror=mirror,
            bgm_path=bgm_path,
            style_profile=style_profile,
            watermark_mask_zone=watermark_mask_zone,
            outro_trim_sec=outro_trim_sec,
        )
        generate_thumbnail(ffmpeg_exe, out_mp4, package["title"], out_thumb)
        qc = rate_video_three_stages(out_mp4, ffmpeg_exe, package["title"])
        meta_payload = {
            "title": package["title"][:100],
            "description": package["description"],
            "tags": package.get("tags", []),
            "pinned_comment": package.get("pinned_comment", ""),
            "topic": effective_topic,
            "style": style,
            "mode": "longform-recap",
            "audio_mode": "hindi-tts",
            "bgm": bgm_path.name if bgm_path else "none",
            "watermark_mask_zone": watermark_mask_zone,
            "outro_trim_sec": outro_trim_sec,
            "source": package["source"],
            "thumbnail_path": str(out_thumb),
            "segments": timed_segments,
            "qc": qc,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        out_meta.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest = {
            "slug": f"{slug}_16x9",
            "topic": effective_topic,
            "style": style,
            "mode": "longform-recap",
            "audio_mode": "hindi-tts",
            "bgm": bgm_path.name if bgm_path else "none",
            "title": meta_payload["title"],
            "duration_seconds": round(duration, 2),
            "video_path": str(out_mp4),
            "thumbnail_path": str(out_thumb),
            "metadata_path": str(out_meta),
            "qc": qc,
            "created_at": meta_payload["created_at"],
        }
        LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        prune_cache()
        return manifest

    if mode == "manga-to-short":
        panels = load_manga_images(input_video, work_dir)
        if storyboard_only:
            sb_data = {
                "topic": effective_topic,
                "mode": "manga-to-short",
                "style": style,
                "audio_mode": "hindi-tts",
                "bgm": bgm_path.name if bgm_path else "none",
                "source_video": str(input_video),
                "title": package["title"],
                "segments": package["segments"],
                "panel_count": len(panels),
            }
            STORYBOARD_PATH.write_text(json.dumps(sb_data, indent=2, ensure_ascii=False), encoding="utf-8")
            return sb_data

        voice_path, ass_path, timed_segments, duration = generate_hindi_voice_and_ass(
            package["segments"], voice, work_dir, ffmpeg_exe
        )
        hook_overlay = render_hyperframes_hook(package["title"], work_dir, duration=2.2)
        out_mp4 = OUTPUT_DIR / f"{slug}.mp4"
        out_meta = OUTPUT_DIR / f"{slug}.json"
        out_thumb = OUTPUT_DIR / f"{slug}_thumb.jpg"
        render_manga_short(
            ffmpeg_exe=ffmpeg_exe,
            panels=panels,
            timed_segments=timed_segments,
            voice_path=voice_path,
            ass_path=ass_path,
            duration=duration,
            out_mp4=out_mp4,
            bgm_path=bgm_path,
            hook_overlay=hook_overlay,
        )
        generate_thumbnail(ffmpeg_exe, out_mp4, package["title"], out_thumb)
        qc = rate_video_three_stages(out_mp4, ffmpeg_exe, package["title"])
        meta_payload = {
            "title": package["title"][:100],
            "description": package["description"],
            "tags": package.get("tags", []),
            "topic": effective_topic,
            "mode": "manga-to-short",
            "audio_mode": "hindi-tts",
            "bgm": bgm_path.name if bgm_path else "none",
            "panel_count": len(panels),
            "thumbnail_path": str(out_thumb),
            "qc": qc,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        out_meta.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest = {
            "slug": slug,
            "topic": effective_topic,
            "mode": "manga-to-short",
            "audio_mode": "hindi-tts",
            "bgm": bgm_path.name if bgm_path else "none",
            "title": meta_payload["title"],
            "duration_seconds": round(duration, 2),
            "video_path": str(out_mp4),
            "thumbnail_path": str(out_thumb),
            "metadata_path": str(out_meta),
            "qc": qc,
            "created_at": meta_payload["created_at"],
        }
        LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        prune_cache()
        return manifest

    if storyboard_only:
        scenes_t = detect_scene_timestamps(ffmpeg_exe, input_video, max_clips=len(package["segments"]))
        for idx, seg in enumerate(package["segments"]):
            seg.setdefault("start_sec", scenes_t[idx % len(scenes_t)])
        sb_data = {
            "topic": effective_topic,
            "mode": "remix-transform",
            "style": style,
            "audio_mode": audio_mode,
            "bgm": bgm_path.name if bgm_path else "none",
            "mirror": mirror,
            "source_video": str(input_video),
            "url": url or "",
            "title": package["title"],
            "description": package.get("description", ""),
            "tags": package.get("tags", []),
            "segments": package["segments"],
            "style_profile": style_profile,
        }
        STORYBOARD_PATH.write_text(json.dumps(sb_data, indent=2, ensure_ascii=False), encoding="utf-8")
        return sb_data

    if audio_mode == "english-dub":
        ass_path = work_dir / "captions.ass"
        _, timed_segments, duration = transcribe_english_ass(
            input_video,
            ass_path,
            primary_color=str(style_profile.get("caption_primary_color", "&H002828FF")),
        )
        voice_path = None
    else:
        voice_path, ass_path, timed_segments, duration = generate_hindi_voice_and_ass(
            package["segments"], voice, work_dir, ffmpeg_exe
        )

    hook_overlay = render_hyperframes_hook(package["title"], work_dir, duration=2.2)

    out_mp4 = OUTPUT_DIR / f"{slug}.mp4"
    out_meta = OUTPUT_DIR / f"{slug}.json"
    out_thumb = OUTPUT_DIR / f"{slug}_thumb.jpg"

    render_remix_transform(
        ffmpeg_exe=ffmpeg_exe,
        source_video=input_video,
        timed_segments=timed_segments,
        voice_path=voice_path,
        ass_path=ass_path,
        duration=duration,
        out_mp4=out_mp4,
        mirror=mirror,
        audio_mode=audio_mode,
        bgm_path=bgm_path,
        style_profile=style_profile,
        hook_overlay=hook_overlay,
        watermark_mask_zone=watermark_mask_zone,
        outro_trim_sec=outro_trim_sec,
    )
    generate_thumbnail(ffmpeg_exe, out_mp4, package["title"], out_thumb)
    qc = rate_video_three_stages(out_mp4, ffmpeg_exe, package["title"])

    script_json_path = work_dir / f"{slug}_script.json"
    meta_payload = {
        "title": package["title"][:100],
        "description": package["description"],
        "tags": package.get("tags", []),
        "pinned_comment": package.get("pinned_comment", ""),
        "topic": effective_topic,
        "style": style,
        "mode": "remix-transform",
        "audio_mode": audio_mode,
        "bgm": bgm_path.name if bgm_path else "none",
        "hyperframes_hook": bool(hook_overlay),
        "source": package["source"],
        "thumbnail_path": str(out_thumb),
        "segments": timed_segments,
        "qc": qc,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_text = json.dumps(meta_payload, indent=2, ensure_ascii=False)
    out_meta.write_text(meta_text, encoding="utf-8")
    script_json_path.write_text(meta_text, encoding="utf-8")

    manifest = {
        "slug": slug,
        "topic": effective_topic,
        "style": style,
        "mode": "remix-transform",
        "audio_mode": audio_mode,
        "bgm": bgm_path.name if bgm_path else "none",
        "title": meta_payload["title"],
        "duration_seconds": round(duration, 2),
        "script_path": str(script_json_path),
        "ass_path": str(ass_path),
        "voice_path": str(voice_path) if voice_path else "",
        "video_path": str(out_mp4),
        "thumbnail_path": str(out_thumb),
        "metadata_path": str(out_meta),
        "qc": qc,
        "created_at": meta_payload["created_at"],
    }
    LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    prune_cache()
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="ZeroManaHQ AI Video Transformer & Copyright-Safe Editor")
    parser.add_argument("--topic", default=os.environ.get("TOPIC", "Asta Nobody to Everything Motivation in Hindi"))
    parser.add_argument("--style", default=os.environ.get("STYLE", DEFAULT_STYLE))
    parser.add_argument("--mode", choices=["ai-recreate", "remix-transform", "manga-to-short", "longform-recap"], default="ai-recreate")
    parser.add_argument("--input", type=Path, default=None, help="Source video path for remix-transform mode")
    parser.add_argument("--url", default=None, help="Instagram Reel / YouTube / TikTok / X URL to download & remix")
    parser.add_argument("--audio-mode", choices=["hindi-tts", "english-dub"], default="hindi-tts")
    parser.add_argument("--bgm", default="auto", help="BGM filename in STYLE refrence/bgm/, 'auto', or 'none'")
    parser.add_argument("--mirror", action="store_true", help="Horizontally mirror source clips in remix-transform")
    parser.add_argument("--watermark-mask", default="none", help="Blur zone for source watermarks (none, top-left, top-right, bottom-left, bottom-right, bottom-center)")
    parser.add_argument("--outro-trim", type=float, default=0.0, help="Trim trailing outro seconds from source video")
    parser.add_argument("--voice", default=DEFAULT_VOICE)
    parser.add_argument("--storyboard-only", action="store_true", help="Generate editable storyboard_latest.json only")
    parser.add_argument("--storyboard", type=Path, default=None, help="Render from an edited storyboard JSON")
    args = parser.parse_args()

    manifest = run_transformer(
        topic=args.topic,
        mode=args.mode,
        input_video=args.input,
        url=args.url,
        style=args.style,
        voice=args.voice,
        mirror=args.mirror,
        audio_mode=args.audio_mode,
        bgm=args.bgm,
        storyboard_only=args.storyboard_only,
        storyboard_path=args.storyboard,
        watermark_mask_zone=args.watermark_mask,
        outro_trim_sec=args.outro_trim,
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
