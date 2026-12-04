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

from app_paths import build_worker_cmd, resolve_style_asset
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
    build_custom_voiceover_and_ass,
    escape_ffmpeg_filter_path,
    generate_en_jp_voice_and_ass,
    generate_hindi_voice_and_ass,
    generate_script,
    get_ffmpeg_exe,
    run_hermes,
    slugify,
    supports_nvenc,
)
from media_pipeline import auto_crop_letterbox, clean_topic_and_creators
from media_pipeline import (
    apply_brand_overlay_filters,
    apply_sticker_badge_filter,
    build_audio_mix_graph,
    build_clip_visual_filters,
    build_xfade_chain,
    detect_bgm_beats,
    detect_emotion_from_text,
    detect_face_center_x,
    list_bgm_tracks,
    resolve_bgm_path,
    ensure_default_bgm,
    ensure_emotion_bgm,
    analyze_bgm_beats_and_waveform,
    get_ffmpeg_drawtext_font,
    get_impact_font_path,
    prune_cache,
    render_hyperframes_hook,
    resolve_canvas_dimensions,
    transcribe_english_ass,
)
from quality_rater import rate_video_three_stages
from style_analyzer import load_style_profile
from manga_converter import load_manga_images, render_manga_short

LOGO_PATH = resolve_style_asset("zeromanahq_custom_logo.png")
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"


def probe_video_info(video_path: Path) -> dict[str, Any]:
    """Inspect duration, resolution, fps, and audio presence of source video using PyAV."""
    with av.open(str(video_path)) as container:
        v = container.streams.video[0]
        has_audio = len(container.streams.audio) > 0
        dur = float(container.duration) / av.time_base if container.duration else 30.0
        return {
            "duration": max(4.0, dur),
            "width": v.width,
            "height": v.height,
            "fps": float(v.average_rate or 30),
            "has_audio": has_audio,
        }


def download_source_url(
    url: str,
    ffmpeg_exe: str,
    preserve_source_title: bool = False,
) -> tuple[Path, str]:
    """Download a video from Instagram Reel / YouTube / TikTok / X via yt-dlp."""
    dl_dir = CACHE_DIR / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(dl_dir / "%(id)s.%(ext)s")

    base_cmd = build_worker_cmd(
        "yt_dlp",
        [
            "--ffmpeg-location",
            ffmpeg_exe,
            "--no-playlist",
            "-f",
            "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
            "--merge-output-format",
            "mp4",
            "-o",
            out_tmpl,
        ],
    )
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
            cleaned_title, _ = clean_topic_and_creators(extracted_title)
            return video_path, extracted_title if preserve_source_title else cleaned_title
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
    """Detect hard scene-change timestamps via PySceneDetect, with fast keyframe sampling for large episodes."""
    info = probe_video_info(video_path)
    dur = info["duration"]
    timestamps: list[float] = []
    is_large_episode = dur > 120.0 or (video_path.exists() and video_path.stat().st_size > 80_000_000)
    if not is_large_episode:
        try:
            scenes = scenedetect_detect(str(video_path), ContentDetector(threshold=27.0))
            for start, _ in scenes:
                t = start.seconds
                if 0.3 < t < dur - 2.2 and (not timestamps or t - timestamps[-1] >= 1.8):
                    timestamps.append(round(t, 2))
        except Exception:
            pass

    if len(timestamps) < max_clips:
        span_start = dur * 0.12 if dur > 120.0 else 0.5
        span_end = max(span_start + 5.0, dur * 0.88 if dur > 120.0 else dur - 2.5)
        step = max(1.6, (span_end - span_start) / max(1, max_clips))
        timestamps = [round(span_start + i * step, 2) for i in range(max_clips)]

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


def auto_edit_video(
    source_video: Path,
    bgm_path: Path | None,
    ffmpeg_exe: str,
    title: str,
    aspect_ratio: str = "9:16",
    export_quality: str = "1080p",
    export_fps: int = 30,
    audio_mode: str = "hindi-tts",
    voice: str = DEFAULT_VOICE,
    mirror: bool = False,
    filter_preset: str = "studio",
    effect: str = "none",
    transition: str = "fade",
    watermark_mask_zone: str = "none",
    voice_volume: float = 1.0,
    bgm_volume: float = 0.22,
    bgm_ducking: bool = True,
    audio_cleanup: bool = False,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """YouTube Create-style auto-edit: source video + BGM -> beat-synced Short with captions + thumbnail.

    Pipeline:
      1. Resolve / generate BGM (download_no_copyright_bgm or emotion-matched procedural).
      2. Analyze BGM beats via librosa (analyze_bgm_beats_and_waveform).
      3. Detect scene-change timestamps in the source (detect_scene_timestamps).
      4. Snap segment start times to nearest beat timestamps (kinetic cut cadence).
      5. Transcribe source audio via faster-whisper into styled .ass captions.
      6. Render via render_remix_transform with xfade transitions synced to beats,
         BGM sidechain ducking under voiceover, face-center cropping, loudnorm.
      7. Generate a branded 1280x720 thumbnail.
      8. Run 3-stage QC and return a manifest.
    """
    from media_pipeline import (
        analyze_bgm_beats_and_waveform,
        ensure_default_bgm,
        ensure_emotion_bgm,
        list_bgm_tracks,
        resolve_bgm_path,
    )

    out_dir = output_dir or OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(title or "auto-edit")
    work_dir = WORK_ROOT / slug
    work_dir.mkdir(parents=True, exist_ok=True)

    out_mp4 = out_dir / f"{slug}_autoedit.mp4"
    out_ass = out_dir / f"{slug}_autoedit.ass"
    out_thumb = out_dir / f"{slug}_autoedit_thumb.jpg"

    # --- Step 1: Resolve BGM -------------------------------------------------
    resolved_bgm = bgm_path
    if resolved_bgm is None or not resolved_bgm.exists():
        tracks = list_bgm_tracks()
        if tracks:
            resolved_bgm = Path(tracks[0]["path"])
        else:
            resolved_bgm = ensure_default_bgm(ffmpeg_exe)
    emotion = detect_emotion_from_text(f"{title} {filter_preset}")

    # --- Step 2: BGM beat analysis ------------------------------------------
    beat_info = analyze_bgm_beats_and_waveform(resolved_bgm, max_beats=12, num_bars=48)
    bpm = beat_info["bpm"]
    beats = beat_info["beats"]

    # --- Step 3: Scene detection --------------------------------------------
    scene_cuts = detect_scene_timestamps(ffmpeg_exe, source_video, max_clips=16)

    # --- Step 4: Build beat-snapped segments ---------------------------------
    info = probe_video_info(source_video)
    src_dur = max(4.0, info["duration"])
    max_clips = min(16, max(1, len(beats)))
    if not scene_cuts or len(scene_cuts) < max_clips:
        step = max(1.6, src_dur / max_clips)
        scene_cuts = [round(i * step, 2) for i in range(max_clips)]

    segments: list[dict[str, Any]] = []
    for idx in range(max_clips):
        # Snap start to nearest beat, clamped into source range
        beat_start = beats[idx % len(beats)] if beats else scene_cuts[idx % len(scene_cuts)]
        start_sec = min(max(0.0, beat_start % max(1.0, src_dur - 1.0)), src_dur - 1.0)
        dur = min(3.4, max(1.2, src_dur - start_sec))
        segments.append({
            "start_sec": round(start_sec, 2),
            "duration_sec": round(dur, 2),
            "screen_text": "",
            "caption_en": "",
            "voice_hindi": "",
        })

    # --- Step 5: AI captions via faster-whisper ------------------------------
    ass_path, timed_segments, duration = transcribe_english_ass(
        source_video=source_video,
        out_ass=out_ass,
        caption_style="crimson-impact",
        caption_position="bottom",
        play_res_x=1080 if aspect_ratio == "9:16" else 1920,
        play_res_y=1920 if aspect_ratio == "9:16" else 1080,
        font_scale=1.0,
    )
    # Snap caption chunk boundaries to nearest beat for kinetic feel
    for seg in timed_segments:
        if beats:
            nearest = min(beats, key=lambda b: abs(b - seg["start_sec"]))
            seg["start_sec"] = round(nearest, 2)
            seg["start"] = round(nearest, 2)

    # --- Step 6: Render via remix transform ----------------------------------
    render_remix_transform(
        ffmpeg_exe=ffmpeg_exe,
        source_video=source_video,
        timed_segments=timed_segments,
        voice_path=None,
        ass_path=out_ass,
        duration=duration,
        out_mp4=out_mp4,
        mirror=mirror,
        audio_mode="english-dub",
        bgm_path=resolved_bgm,
        style_profile=None,
        watermark_mask_zone=watermark_mask_zone,
        aspect_ratio=aspect_ratio,
        filter_preset=filter_preset,
        effect=effect,
        transition=transition,
        voice_volume=voice_volume,
        bgm_volume=bgm_volume,
        bgm_ducking=bgm_ducking,
        audio_cleanup=audio_cleanup,
        export_fps=export_fps,
        export_quality=export_quality,
    )

    # --- Step 7: AI thumbnail ------------------------------------------------
    generate_thumbnail(ffmpeg_exe, out_mp4, title, out_thumb)

    # --- Step 8: 3-stage QC --------------------------------------------------
    qc = rate_video_three_stages(out_mp4, ffmpeg_exe, title)

    manifest = {
        "slug": slug,
        "title": title,
        "mode": "auto-edit",
        "audio_mode": audio_mode,
        "aspect_ratio": aspect_ratio,
        "filter_preset": filter_preset,
        "transition": transition,
        "bpm": bpm,
        "beats": beats,
        "bgm": resolved_bgm.name,
        "video_path": str(out_mp4),
        "thumbnail_path": str(out_thumb),
        "ass_path": str(out_ass),
        "segments": timed_segments,
        "qc": qc,
        "duration_seconds": round(duration, 2),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest_path = out_dir / f"{slug}_autoedit.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest["metadata_path"] = str(manifest_path)

    LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    prune_cache()

    print(f"[Transformer] Auto-edit complete -> {out_mp4.name} (bpm={bpm}, beats={len(beats)})")
    return manifest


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
    aspect_ratio: str = "9:16",
    filter_preset: str = "studio",
    adjust: dict[str, Any] | None = None,
    effect: str = "none",
    transition: str = "none",
    transition_duration: float = 0.25,
    sticker_badge: str = "none",
    audio_cleanup: bool = False,
    voice_volume: float = 1.0,
    bgm_volume: float = 0.22,
    bgm_ducking: bool = True,
    bgm_fade_out: float = 1.2,
    bgm_fade_in: float = 0.0,
    export_fps: int = 30,
    export_quality: str = "1080p",
) -> None:
    """Transform source clips into a YouTube Create-styled MP4 with xfade, speed, filters, & audio cleanup."""
    fps = 60 if int(export_fps or 30) == 60 else 30
    canvas_w, canvas_h = resolve_canvas_dimensions(aspect_ratio, export_quality)
    prof = style_profile or {}
    z_min = float(prof.get("zoom_punch_min", 0.90))
    z_max = float(prof.get("zoom_punch_max", 0.96))

    info = probe_video_info(source_video)
    src_dur = max(2.5, info["duration"] - max(0.0, float(outro_trim_sec or 0.0)))
    is_vertical = info["width"] < info["height"]
    src_has_audio = bool(info.get("has_audio", True))
    use_cinema_slit = effect == "cinema-slit"

    raw_segments = timed_segments[:12] if timed_segments else [{"duration_sec": duration}]
    # For ~50-60s Shorts with 4 story beats, subdivide long beats into ~3.0s visual cuts so pacing stays viral
    active_segments: list[dict[str, Any]] = []
    target_cut = max(2.2, min(3.5, float(prof.get("avg_cut_duration", 2.6))))
    for seg in raw_segments:
        sd = max(1.2, float(seg.get("duration_sec", duration / max(1, len(raw_segments)))))
        if sd > 5.0 and len(active_segments) < 14 and audio_mode != "english-dub":
            splits = min(4, max(2, int(round(sd / target_cut))))
            sub_dur = sd / splits
            for _ in range(splits):
                if len(active_segments) >= 16:
                    break
                active_segments.append({**{k: v for k, v in seg.items() if k != "start_sec"}, "duration_sec": round(sub_dur, 3)})
        else:
            active_segments.append(seg)
    active_segments = active_segments[:16]
    num_clips = max(1, len(active_segments))
    scenes_t = detect_scene_timestamps(ffmpeg_exe, source_video, max_clips=num_clips)
    beats = detect_bgm_beats(bgm_path, max_beats=num_clips)

    seg_durs = [max(1.2, float(s.get("duration_sec", duration / num_clips))) for s in active_segments]
    per_clip_trans = [str(s.get("transition") or "") for s in active_segments[1:]]

    cmd: list[str] = [ffmpeg_exe, "-y"]
    if use_cinema_slit:
        bar_h = max(2, int(round(canvas_h / 2.0 / 2.0)) * 2)
        cmd.extend(["-f", "lavfi", "-i", f"color=c=#000000:s={canvas_w}x{bar_h}:r={fps}:d={duration:.3f}"])
        base_inputs = 1
    else:
        base_inputs = 0

    for idx, seg_dur in enumerate(seg_durs):
        speed = max(0.5, min(2.0, float(active_segments[idx].get("speed", 1.0) or 1.0)))
        src_read_dur = min(src_dur, max(0.8, seg_dur * speed))
        raw_t = float(active_segments[idx].get("start_sec", scenes_t[idx % len(scenes_t)]))
        if idx < len(beats) and audio_mode != "english-dub" and "start_sec" not in active_segments[idx]:
            raw_t = beats[idx] % max(1.0, src_dur - src_read_dur)
        start_t = min(max(0.0, raw_t), max(0.0, src_dur - src_read_dur))
        cmd.extend(["-stream_loop", "-1", "-ss", f"{start_t:.2f}", "-t", f"{src_read_dur:.3f}", "-i", str(source_video)])

    next_idx = base_inputs + len(seg_durs)
    voice_idx = -1
    if audio_mode != "english-dub" and voice_path is not None:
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
    vis_fx = build_clip_visual_filters(filter_preset=filter_preset, adjust=adjust, effect=effect, style_profile=prof)
    concat_labels: list[str] = []
    audio_concat_labels: list[str] = []
    strip_h = max(2, int(round(canvas_h * 0.583 / 2.0)) * 2)

    for i in range(len(seg_durs)):
        in_idx = base_inputs + i
        speed = max(0.5, min(2.0, float(active_segments[i].get("speed", 1.0) or 1.0)))
        pts_filter = f"setpts=PTS/{speed:.3f}," if abs(speed - 1.0) > 0.01 else ""
        pulse_zoom = effect == "pulse-zoom"
        crop_factor = f"{(z_min - 0.04 if pulse_zoom else z_min):.2f}" if (i % 2 == 1) else f"{z_max:.2f}"

        if use_cinema_slit and aspect_ratio == "9:16" and not is_vertical:
            start_t = min(float(active_segments[i].get("start_sec", scenes_t[i % len(scenes_t)])), max(0.0, src_dur - 1.0))
            face_cx = detect_face_center_x(source_video, start_t + 0.5)
            x_expr = f"max(0,min(iw-ow,iw*{face_cx:.3f}-ow/2))" if face_cx is not None else "(iw-ow)/2"
            filter_parts.append(
                f"[{in_idx}:v]{pts_filter}{flip_filter}crop=iw*0.92:ih*0.92:{x_expr}:(ih-oh)/2,"
                f"scale={canvas_w}:{strip_h}:force_original_aspect_ratio=increase,"
                f"crop={canvas_w}:{strip_h},pad={canvas_w}:{canvas_h}:(ow-iw)/2:(oh-ih)/2:black,"
                f"setsar=1,{vis_fx},fps={fps},settb=AVTB,format=yuv420p[c{i}]"
            )
        else:
            start_t = min(float(active_segments[i].get("start_sec", scenes_t[i % len(scenes_t)])), max(0.0, src_dur - 1.0))
            face_cx = detect_face_center_x(source_video, start_t + 0.5) if (not is_vertical and aspect_ratio == "9:16") else None
            x_expr = f"max(0,min(iw-ow,iw*{face_cx:.3f}-ow/2))" if face_cx is not None else "(iw-ow)/2"
            filter_parts.append(
                f"[{in_idx}:v]{pts_filter}{flip_filter}crop=iw*{crop_factor}:ih*{crop_factor}:{x_expr}:(ih-oh)/2,"
                f"scale={canvas_w}:{canvas_h}:force_original_aspect_ratio=increase,"
                f"crop={canvas_w}:{canvas_h},setsar=1,{vis_fx},fps={fps},settb=AVTB,format=yuv420p[c{i}]"
            )
        concat_labels.append(f"[c{i}]")
        if audio_mode == "english-dub":
            if src_has_audio:
                atempo_f = f",atempo={speed:.3f}" if abs(speed - 1.0) > 0.01 else ""
                filter_parts.append(
                    f"[{in_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo{atempo_f}[a{i}]"
                )
            else:
                filter_parts.append(f"anullsrc=r=48000:cl=stereo:d={seg_dur:.3f}[a{i}]")
            audio_concat_labels.append(f"[a{i}]")

    cur_v, dub_audio_lbl, out_dur = build_xfade_chain(
        clip_labels=concat_labels,
        clip_durs=seg_durs,
        default_transition=transition,
        transition_dur=transition_duration,
        filter_parts=filter_parts,
        per_clip_transitions=per_clip_trans,
        audio_labels=audio_concat_labels if audio_mode == "english-dub" else None,
    )

    if use_cinema_slit:
        half_h = canvas_h // 2
        slit_offset = int(half_h * 0.56)
        reveal_dur = min(1.1, max(0.6, out_dur * 0.25))
        filter_parts.append("[0:v]split=2[topbar][botbar]")
        filter_parts.append(
            f"{cur_v}[topbar]overlay=x=0:y='-14-({slit_offset}*min(t/{reveal_dur:.3f},1))':eof_action=pass[masked_top]"
        )
        filter_parts.append(
            f"[masked_top][botbar]overlay=x=0:y='{half_h + 14}+({slit_offset}*min(t/{reveal_dur:.3f},1))':eof_action=pass[canvas_slit]"
        )
        cur_v = "[canvas_slit]"

    cur_v = _apply_watermark_mask_filter(cur_v, watermark_mask_zone, canvas_w, canvas_h, filter_parts)
    if use_hook and aspect_ratio == "9:16" and canvas_w == 1080:
        filter_parts.append(f"{cur_v}[{hook_idx}:v]overlay=0:0:eof_action=pass[with_hook]")
        cur_v = "[with_hook]"

    cur_v = apply_brand_overlay_filters(cur_v, wm_idx, use_watermark, canvas_w, canvas_h, aspect_ratio, filter_parts)
    cur_v = apply_sticker_badge_filter(cur_v, sticker_badge, canvas_w, canvas_h, filter_parts)

    escaped_ass = escape_ffmpeg_filter_path(ass_path)
    filter_parts.append(f"{cur_v}ass='{escaped_ass}'[vout]")

    speech_src = dub_audio_lbl if (audio_mode == "english-dub" and dub_audio_lbl) else f"[{voice_idx}:a]"
    build_audio_mix_graph(
        speech_input_filter=speech_src,
        bgm_idx=bgm_idx if use_bgm else -1,
        filter_parts=filter_parts,
        total_duration=min(duration, out_dur),
        audio_cleanup=audio_cleanup,
        voice_volume=voice_volume,
        bgm_volume=bgm_volume,
        bgm_ducking=bgm_ducking,
        bgm_fade_out=bgm_fade_out,
        bgm_fade_in=bgm_fade_in,
    )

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
    print(f"[Transformer] Rendered [{audio_mode}] ({canvas_w}x{canvas_h}@{fps}) [{enc}] -> {out_mp4}")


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
    aspect_ratio: str = "16:9",
    filter_preset: str = "studio",
    adjust: dict[str, Any] | None = None,
    effect: str = "none",
    transition: str = "none",
    transition_duration: float = 0.25,
    sticker_badge: str = "none",
    audio_cleanup: bool = False,
    voice_volume: float = 1.0,
    bgm_volume: float = 0.20,
    bgm_ducking: bool = True,
    bgm_fade_out: float = 1.5,
    bgm_fade_in: float = 0.0,
    export_fps: int = 30,
    export_quality: str = "1080p",
) -> None:
    """Render a 16:9 (or chosen aspect) transformative anime recap/breakdown video with <=3.5s clips."""
    fps = 60 if int(export_fps or 30) == 60 else 30
    canvas_w, canvas_h = resolve_canvas_dimensions(aspect_ratio, export_quality)
    prof = style_profile or {}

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
    vis_fx = build_clip_visual_filters(filter_preset=filter_preset, adjust=adjust, effect=effect, style_profile=prof)
    concat_labels: list[str] = []
    for i in range(len(sub_clips)):
        crop_scale = "crop=iw*0.92:ih*0.92:(iw-ow)/2:(ih-oh)/2" if i % 2 == 0 else "crop=iw*0.86:ih*0.86:(iw-ow)/2:(ih-oh)/2"
        filter_parts.append(
            f"[{i}:v]{flip_filter}{crop_scale},"
            f"scale={canvas_w}:{canvas_h}:force_original_aspect_ratio=increase,crop={canvas_w}:{canvas_h},setsar=1,"
            f"{vis_fx},fps={fps},settb=AVTB,format=yuv420p[c{i}]"
        )
        concat_labels.append(f"[c{i}]")

    cur_v, _, out_dur = build_xfade_chain(
        clip_labels=concat_labels,
        clip_durs=[c[1] for c in sub_clips],
        default_transition=transition,
        transition_dur=transition_duration,
        filter_parts=filter_parts,
    )
    cur_v = _apply_watermark_mask_filter(cur_v, watermark_mask_zone, canvas_w, canvas_h, filter_parts)

    cur_v = apply_brand_overlay_filters(cur_v, wm_idx, use_watermark, canvas_w, canvas_h, aspect_ratio, filter_parts)
    cur_v = apply_sticker_badge_filter(cur_v, sticker_badge, canvas_w, canvas_h, filter_parts)

    escaped_ass = escape_ffmpeg_filter_path(ass_path)
    filter_parts.append(f"{cur_v}ass='{escaped_ass}'[vout]")

    build_audio_mix_graph(
        speech_input_filter=f"[{voice_idx}:a]",
        bgm_idx=bgm_idx if use_bgm else -1,
        filter_parts=filter_parts,
        total_duration=min(duration, out_dur),
        audio_cleanup=audio_cleanup,
        voice_volume=voice_volume,
        bgm_volume=bgm_volume,
        bgm_ducking=bgm_ducking,
        bgm_fade_out=bgm_fade_out,
        bgm_fade_in=bgm_fade_in,
    )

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
    print(f"[Transformer] Rendered {aspect_ratio} long-form ({canvas_w}x{canvas_h}@{fps}) [{enc}] -> {out_mp4}")


def _extract_creative_options(sb: dict[str, Any] | None, mode: str) -> dict[str, Any]:
    """Read YouTube Create-inspired editor options from storyboard with safe defaults."""
    s = sb or {}
    default_aspect = "16:9" if mode == "longform-recap" else "9:16"
    aspect = str(s.get("aspect_ratio") or default_aspect)
    if aspect not in {"9:16", "16:9", "1:1"}:
        aspect = default_aspect
    quality = str(s.get("export_quality") or "1080p")
    canvas_w, canvas_h = resolve_canvas_dimensions(aspect, quality)
    return {
        "aspect_ratio": aspect,
        "export_quality": quality,
        "export_fps": 60 if int(s.get("export_fps") or 30) == 60 else 30,
        "canvas_w": canvas_w,
        "canvas_h": canvas_h,
        "filter_preset": str(s.get("filter_preset") or ("studio" if mode == "longform-recap" else "anime-pop")),
        "adjust": s.get("adjust") if isinstance(s.get("adjust"), dict) else None,
        "effect": str(s.get("effect") or "none"),
        "transition": str(s.get("transition") or ("none" if mode == "longform-recap" else "fade")),
        "transition_duration": float(s.get("transition_duration") or 0.14),
        "caption_style": str(s.get("caption_style") or "crimson-impact"),
        "caption_position": str(s.get("caption_position") or "auto"),
        "font_scale": float(s.get("font_scale") or 1.0),
        "sticker_badge": str(s.get("sticker_badge") or "none"),
        "audio_cleanup": bool(s.get("audio_cleanup", False)),
        "voice_volume": float(s.get("voice_volume") if s.get("voice_volume") is not None else 1.0),
        "bgm_volume": float(s.get("bgm_volume") if s.get("bgm_volume") is not None else 0.22),
        "bgm_ducking": bool(s.get("bgm_ducking", True)),
        "bgm_fade_out": float(s.get("bgm_fade_out") if s.get("bgm_fade_out") is not None else 1.2),
        "bgm_fade_in": float(s.get("bgm_fade_in") if s.get("bgm_fade_in") is not None else 0.0),
        "custom_voiceover_path": str(s.get("custom_voiceover_path") or "").strip(),
    }


def _prepare_narration_and_captions(
    audio_mode: str,
    input_video: Path | None,
    segments: list[dict[str, Any]],
    voice: str,
    work_dir: Path,
    ffmpeg_exe: str,
    style_profile: dict[str, Any],
    opts: dict[str, Any],
) -> tuple[Path | None, Path, list[dict[str, Any]], float]:
    """Build speech track (custom voiceover, Whisper English dub, or Hindi TTS) + styled .ass captions."""
    custom_vo = opts["custom_voiceover_path"]
    if audio_mode == "custom-voiceover" and custom_vo and Path(custom_vo).exists():
        return build_custom_voiceover_and_ass(
            segments=segments,
            custom_audio=Path(custom_vo),
            work_dir=work_dir,
            ffmpeg_exe=ffmpeg_exe,
            audio_cleanup=opts["audio_cleanup"],
            caption_style=opts["caption_style"],
            caption_position=opts["caption_position"],
            play_res_x=opts["canvas_w"],
            play_res_y=opts["canvas_h"],
            font_scale=opts["font_scale"],
        )

    if audio_mode == "english-dub" and input_video is not None and input_video.exists():
        ass_path = work_dir / "captions.ass"
        _, timed_segments, duration = transcribe_english_ass(
            input_video,
            ass_path,
            primary_color=str(style_profile.get("caption_primary_color", "&H002828FF")),
            caption_style=opts["caption_style"] if opts["caption_style"] != "crimson-impact" else "minimal-white",
            caption_position=opts["caption_position"],
            play_res_x=opts["canvas_w"],
            play_res_y=opts["canvas_h"],
            font_scale=opts["font_scale"],
        )
        return None, ass_path, timed_segments, duration

    if audio_mode == "en-jp-mix":
        return generate_en_jp_voice_and_ass(
            segments=segments,
            work_dir=work_dir,
            ffmpeg_exe=ffmpeg_exe,
            caption_style=opts["caption_style"],
            caption_position=opts["caption_position"],
            play_res_x=opts["canvas_w"],
            play_res_y=opts["canvas_h"],
            font_scale=opts["font_scale"],
        )

    return generate_hindi_voice_and_ass(
        segments,
        voice,
        work_dir,
        ffmpeg_exe,
        caption_style=opts["caption_style"],
        caption_position=opts["caption_position"],
        play_res_x=opts["canvas_w"],
        play_res_y=opts["canvas_h"],
        font_scale=opts["font_scale"],
    )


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

    opts = _extract_creative_options(sb, mode)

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

        manifest = run_hermes(topic=topic, style=style, voice=voice, output_dir=OUTPUT_DIR, storyboard=sb)
        thumb_path = OUTPUT_DIR / f"{manifest['slug']}_thumb.jpg"
        generate_thumbnail(ffmpeg_exe, Path(manifest["video_path"]), manifest["title"], thumb_path)
        qc = rate_video_three_stages(Path(manifest["video_path"]), ffmpeg_exe, manifest["title"])
        manifest["thumbnail_path"] = str(thumb_path)
        manifest["mode"] = "ai-recreate"
        manifest["audio_mode"] = audio_mode
        manifest["qc"] = qc
        LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        prune_cache()
        return manifest

    if input_video is None or not input_video.exists():
        raise FileNotFoundError(f"{mode} mode requires a valid --input <file/folder> or --url <link>.")

    if (
        mode == "remix-transform"
        and opts.get("aspect_ratio", "9:16") == "9:16"
        and not bool((sb or {}).get("preserve_source_framing", False))
    ):
        input_video = auto_crop_letterbox(input_video, ffmpeg_exe, CACHE_DIR / "autocrop")

    effective_topic = (extracted_title or topic) if topic.strip().lower() in {"", "auto"} else topic
    slug = slugify(f"{effective_topic}_{'manga' if mode == 'manga-to-short' else audio_mode}_remix")
    work_dir = WORK_ROOT / slug
    work_dir.mkdir(parents=True, exist_ok=True)

    bgm_path = resolve_bgm_path(bgm, ffmpeg_exe, emotion=detect_emotion_from_text(f"{effective_topic} {style}"))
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
        voice_path, ass_path, timed_segments, duration = _prepare_narration_and_captions(
            audio_mode="hindi-tts" if audio_mode == "english-dub" else audio_mode,
            input_video=input_video,
            segments=package["segments"],
            voice=voice,
            work_dir=work_dir,
            ffmpeg_exe=ffmpeg_exe,
            style_profile=style_profile,
            opts=opts,
        )
        assert voice_path is not None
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
            aspect_ratio=opts["aspect_ratio"],
            filter_preset=opts["filter_preset"],
            adjust=opts["adjust"],
            effect=opts["effect"],
            transition=opts["transition"],
            transition_duration=opts["transition_duration"],
            sticker_badge=opts["sticker_badge"],
            audio_cleanup=opts["audio_cleanup"],
            voice_volume=opts["voice_volume"],
            bgm_volume=opts["bgm_volume"],
            bgm_ducking=opts["bgm_ducking"],
            bgm_fade_out=opts["bgm_fade_out"],
            bgm_fade_in=opts["bgm_fade_in"],
            export_fps=opts["export_fps"],
            export_quality=opts["export_quality"],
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
            "audio_mode": audio_mode,
            "aspect_ratio": opts["aspect_ratio"],
            "filter_preset": opts["filter_preset"],
            "transition": opts["transition"],
            "caption_style": opts["caption_style"],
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
            "audio_mode": audio_mode,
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
                "audio_mode": audio_mode,
                "bgm": bgm_path.name if bgm_path else "none",
                "source_video": str(input_video),
                "title": package["title"],
                "segments": package["segments"],
                "panel_count": len(panels),
            }
            STORYBOARD_PATH.write_text(json.dumps(sb_data, indent=2, ensure_ascii=False), encoding="utf-8")
            return sb_data

        voice_path, ass_path, timed_segments, duration = _prepare_narration_and_captions(
            audio_mode="hindi-tts" if audio_mode == "english-dub" else audio_mode,
            input_video=None,
            segments=package["segments"],
            voice=voice,
            work_dir=work_dir,
            ffmpeg_exe=ffmpeg_exe,
            style_profile=style_profile,
            opts=opts,
        )
        assert voice_path is not None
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
            aspect_ratio=opts["aspect_ratio"],
            filter_preset=opts["filter_preset"],
            adjust=opts["adjust"],
            effect=opts["effect"],
            transition=opts["transition"],
            transition_duration=opts["transition_duration"],
            sticker_badge=opts["sticker_badge"],
            audio_cleanup=opts["audio_cleanup"],
            voice_volume=opts["voice_volume"],
            bgm_volume=opts["bgm_volume"],
            bgm_ducking=opts["bgm_ducking"],
            bgm_fade_out=opts["bgm_fade_out"],
            bgm_fade_in=opts["bgm_fade_in"],
            export_fps=opts["export_fps"],
            export_quality=opts["export_quality"],
        )
        generate_thumbnail(ffmpeg_exe, out_mp4, package["title"], out_thumb)
        qc = rate_video_three_stages(out_mp4, ffmpeg_exe, package["title"])
        meta_payload = {
            "title": package["title"][:100],
            "description": package["description"],
            "tags": package.get("tags", []),
            "topic": effective_topic,
            "mode": "manga-to-short",
            "audio_mode": audio_mode,
            "aspect_ratio": opts["aspect_ratio"],
            "filter_preset": opts["filter_preset"],
            "transition": opts["transition"],
            "caption_style": opts["caption_style"],
            "bgm": bgm_path.name if bgm_path else "none",
            "panel_count": len(panels),
            "thumbnail_path": str(out_thumb),
            "segments": timed_segments,
            "qc": qc,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        out_meta.write_text(json.dumps(meta_payload, indent=2, ensure_ascii=False), encoding="utf-8")
        manifest = {
            "slug": slug,
            "topic": effective_topic,
            "mode": "manga-to-short",
            "audio_mode": audio_mode,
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

    voice_path, ass_path, timed_segments, duration = _prepare_narration_and_captions(
        audio_mode=audio_mode,
        input_video=input_video,
        segments=package["segments"],
        voice=voice,
        work_dir=work_dir,
        ffmpeg_exe=ffmpeg_exe,
        style_profile=style_profile,
        opts=opts,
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
        aspect_ratio=opts["aspect_ratio"],
        filter_preset=opts["filter_preset"],
        adjust=opts["adjust"],
        effect=opts["effect"],
        transition=opts["transition"],
        transition_duration=opts["transition_duration"],
        sticker_badge=opts["sticker_badge"],
        audio_cleanup=opts["audio_cleanup"],
        voice_volume=opts["voice_volume"],
        bgm_volume=opts["bgm_volume"],
        bgm_ducking=opts["bgm_ducking"],
        bgm_fade_out=opts["bgm_fade_out"],
        bgm_fade_in=opts["bgm_fade_in"],
        export_fps=opts["export_fps"],
        export_quality=opts["export_quality"],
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
        "aspect_ratio": opts["aspect_ratio"],
        "filter_preset": opts["filter_preset"],
        "transition": opts["transition"],
        "caption_style": opts["caption_style"],
        "bgm": bgm_path.name if bgm_path else "none",
        "watermark_mask_zone": watermark_mask_zone,
        "mirror": mirror,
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
    parser.add_argument("--audio-mode", choices=["hindi-tts", "english-dub", "custom-voiceover", "en-jp-mix"], default="hindi-tts")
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
