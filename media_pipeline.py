"""ZeroManaHQ — Modular Media Pipeline Helpers (YouTube Create-Inspired Engine).

Provides resource-safe, cross-platform (Windows + Linux/Cloud) building blocks:
- Cross-platform font resolution (Windows Impact / Linux DejaVuSans-Bold)
- Aspect ratio presets (9:16 Shorts, 16:9 Long-Form, 1:1 Square) & quality scaling
- YouTube Create-style Filters, Effects, 14 FFmpeg xfade Transitions, & Sticker Badges
- Styled .ass Captions (5 presets + auto-positioning + Faster-Whisper Auto-Captions)
- BGM library discovery, Librosa Find-Beats & waveform extraction (cached)
- Audio Cleanup (FFmpeg afftdn + highpass + compressor), Volume Mix, Fade-Out, & Ducking
- Browser/mic custom Voiceover transcode & normalization
- OpenCV face-center detection, HyperFrames hook overlay, & cache pruning
"""

from __future__ import annotations

import gc
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import av
import cv2
import librosa
import numpy as np

from app_paths import BUNDLE_DIR, REPO_ROOT, resolve_style_asset

STYLE_DIR = REPO_ROOT / "STYLE refrence"
BGM_DIR = STYLE_DIR / "bgm"
SAFE_BGM_DIR = BGM_DIR / "safe"
LEGACY_BGM = STYLE_DIR / "bgm.mp3"
CACHE_DIR = REPO_ROOT / "cache"
BGM_CACHE_PATH = CACHE_DIR / "bgm_beats_cache.json"
BRAND_KIT_PATH = STYLE_DIR / "brand_kit.json"

DEFAULT_BRAND_KIT: dict[str, Any] = {
    "handle": "@ZEROMANAHQ",
    "accent_color": "#FF2D38",
    "watermark_opacity": 0.82,
    "watermark_position": "top-right",
    "default_caption_style": "crimson-impact",
    "default_filter": "studio",
    "default_font": "Impact",
}


def load_brand_kit() -> dict[str, Any]:
    """Load Clipchamp-style channel Brand Kit settings with safe defaults."""
    for cand in (BRAND_KIT_PATH, BUNDLE_DIR / "STYLE refrence" / "brand_kit.json"):
        if cand.exists():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return {**DEFAULT_BRAND_KIT, **data}
            except Exception:
                pass
    return dict(DEFAULT_BRAND_KIT)


def save_brand_kit(payload: dict[str, Any]) -> dict[str, Any]:
    """Persist channel Brand Kit into STYLE refrence/brand_kit.json."""
    STYLE_DIR.mkdir(parents=True, exist_ok=True)
    merged = {**load_brand_kit(), **{k: v for k, v in payload.items() if k in DEFAULT_BRAND_KIT}}
    BRAND_KIT_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    return merged


# ---------------------------------------------------------------------------
# ASS Subtitle Formatting & YouTube Create Caption Style Presets
# ---------------------------------------------------------------------------

def format_ass_timestamp(seconds: float) -> str:
    """Format seconds as ASS timestamp H:MM:SS.cs."""
    total_cs = max(0, int(round(seconds * 100)))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_ass_text(text: str) -> str:
    """Sanitize text for ASS Dialogue lines."""
    clean = re.sub(r"\s+", " ", text.replace("\n", " ")).strip().upper()
    return clean.replace("{", "(").replace("}", ")")


CAPTION_PRESETS: dict[str, dict[str, Any]] = {
    "crimson-impact": {
        "label": "Crimson Impact",
        "font": "Impact",
        "fontsize_9x16": 150,
        "fontsize_16x9": 96,
        "primary": "&H261E1ECC",
        "outline": "&H00000000",
        "back": "&H00000000",
        "border_style": 1,
        "outline_w": 3,
        "shadow": 2,
        "default_pos": "center",
    },
    "yt-clean": {
        "label": "YT Clean Pill",
        "font": "Arial",
        "fontsize_9x16": 64,
        "fontsize_16x9": 52,
        "primary": "&H00FFFFFF",
        "outline": "&H90000000",
        "back": "&H90000000",
        "border_style": 3,
        "outline_w": 12,
        "shadow": 0,
        "default_pos": "bottom",
    },
    "neon-cyan": {
        "label": "Neon Cyan Pop",
        "font": "Impact",
        "fontsize_9x16": 86,
        "fontsize_16x9": 64,
        "primary": "&H00FFFF00",
        "outline": "&H00120808",
        "back": "&H80000000",
        "border_style": 1,
        "outline_w": 5,
        "shadow": 3,
        "default_pos": "bottom",
    },
    "gold-anime": {
        "label": "Gold Anime Sub",
        "font": "Impact",
        "fontsize_9x16": 84,
        "fontsize_16x9": 62,
        "primary": "&H0032D4FF",
        "outline": "&H00000000",
        "back": "&H96000000",
        "border_style": 1,
        "outline_w": 6,
        "shadow": 3,
        "default_pos": "bottom",
    },
    "minimal-white": {
        "label": "Minimal Bold",
        "font": "Arial",
        "fontsize_9x16": 72,
        "fontsize_16x9": 56,
        "primary": "&H00FFFFFF",
        "outline": "&H00000000",
        "back": "&H80000000",
        "border_style": 1,
        "outline_w": 4,
        "shadow": 2,
        "default_pos": "bottom",
    },
}


def build_ass_header(
    caption_style: str = "crimson-impact",
    caption_position: str = "auto",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
    style_name: str = "ZeroManaImpact",
) -> str:
    """Build an ASS header calibrated for aspect ratio, style preset, and safe zone."""
    preset = CAPTION_PRESETS.get(caption_style, CAPTION_PRESETS["crimson-impact"])
    is_landscape = play_res_x > play_res_y
    base_size = preset["fontsize_16x9"] if is_landscape else preset["fontsize_9x16"]
    if play_res_y < 1000:
        base_size = int(base_size * 0.68)
    font_size = max(28, int(round(base_size * max(0.6, min(1.5, float(font_scale or 1.0))))))

    pos = (caption_position or "auto").strip().lower()
    if pos == "auto":
        pos = preset["default_pos"]

    if pos == "top":
        alignment = 8
        margin_v = int(play_res_y * 0.11)
    elif pos == "center":
        alignment = 5
        margin_v = 0
    else:
        alignment = 2
        # Keep above YouTube Shorts bottom title/CTA safe zone (~16% from bottom)
        margin_v = int(play_res_y * (0.16 if not is_landscape else 0.08))

    return (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: {style_name},{preset['font']},{font_size},{preset['primary']},&H000000FF,"
        f"{preset['outline']},{preset['back']},-1,0,0,0,100,100,1,0,{preset['border_style']},"
        f"{preset['outline_w']},{preset['shadow']},{alignment},56,56,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )


def write_styled_ass(
    cues: list[dict[str, Any]],
    ass_path: Path,
    caption_style: str = "crimson-impact",
    caption_position: str = "auto",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
    fade_ms: int = 0,
    style_name: str = "ZeroManaImpact",
) -> None:
    """Write an .ass subtitle file using any YouTube Create caption preset."""
    header = build_ass_header(
        caption_style=caption_style,
        caption_position=caption_position,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
        font_scale=font_scale,
        style_name=style_name,
    )
    lines = [header]
    fad_tag = f"{{\\fad({fade_ms},{fade_ms})}}" if fade_ms > 0 else ""
    for cue in cues:
        start_ts = format_ass_timestamp(float(cue["start"]))
        end_ts = format_ass_timestamp(float(cue["end"]))
        text = escape_ass_text(str(cue.get("text", "")))
        if text:
            lines.append(f"Dialogue: 0,{start_ts},{end_ts},{style_name},,0,0,0,,{fad_tag}{text}\n")
    ass_path.write_text("".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Aspect Ratio, Visual Filter, Effect, Transition & Sticker Presets
# ---------------------------------------------------------------------------

ASPECT_PRESETS: dict[str, dict[str, Any]] = {
    "9:16": {"width": 1080, "height": 1920, "label": "9:16 Shorts"},
    "16:9": {"width": 1920, "height": 1080, "label": "16:9 Long-Form"},
    "1:1": {"width": 1080, "height": 1080, "label": "1:1 Square"},
}


def resolve_canvas_dimensions(aspect_ratio: str = "9:16", quality: str = "1080p") -> tuple[int, int]:
    """Return even (width, height) pixels for requested aspect ratio and export quality."""
    preset = ASPECT_PRESETS.get(aspect_ratio, ASPECT_PRESETS["9:16"])
    w, h = int(preset["width"]), int(preset["height"])
    if (quality or "1080p").strip().lower() == "720p":
        scale = 720.0 / min(w, h) if w != h else 720.0 / 1080.0
        w = max(2, int(round(w * scale / 2.0)) * 2)
        h = max(2, int(round(h * scale / 2.0)) * 2)
    return w, h


FILTER_PRESETS: dict[str, dict[str, Any]] = {
    "studio": {
        "label": "Studio Punch",
        "contrast": 1.08,
        "saturation": 1.14,
        "brightness": 0.015,
        "vignette": True,
        "mixer": "",
    },
    "crimson": {
        "label": "Crimson Dark",
        "contrast": 1.18,
        "saturation": 1.22,
        "brightness": -0.02,
        "vignette": True,
        "mixer": "colorchannelmixer=rr=1.08:gg=0.93:bb=0.93",
    },
    "noir": {
        "label": "Manga Noir",
        "contrast": 1.26,
        "saturation": 0.0,
        "brightness": 0.0,
        "vignette": True,
        "mixer": "",
    },
    "cyber": {
        "label": "Neon Cyber",
        "contrast": 1.14,
        "saturation": 1.32,
        "brightness": 0.01,
        "vignette": True,
        "mixer": "colorchannelmixer=rr=0.94:gg=1.00:bb=1.10",
    },
    "warm": {
        "label": "Golden Warm",
        "contrast": 1.06,
        "saturation": 1.18,
        "brightness": 0.02,
        "vignette": False,
        "mixer": "colorchannelmixer=rr=1.08:gg=1.02:bb=0.88",
    },
    "raw": {
        "label": "Natural",
        "contrast": 1.0,
        "saturation": 1.0,
        "brightness": 0.0,
        "vignette": False,
        "mixer": "",
    },
}

EFFECT_PRESETS: list[dict[str, str]] = [
    {"id": "none", "label": "None"},
    {"id": "cinema-slit", "label": "Cinema Slit"},
    {"id": "pulse-zoom", "label": "Beat Zoom Punch"},
    {"id": "glitch", "label": "RGB Glitch"},
    {"id": "film-grain", "label": "Anime Grain"},
    {"id": "dream-glow", "label": "Crisp Glow"},
]

TRANSITION_PRESETS: list[dict[str, str]] = [
    {"id": "none", "label": "Hard Cut"},
    {"id": "fade", "label": "Fade"},
    {"id": "fadeblack", "label": "Dip Black"},
    {"id": "wipeleft", "label": "Wipe Left"},
    {"id": "wiperight", "label": "Wipe Right"},
    {"id": "slideleft", "label": "Slide Left"},
    {"id": "slideright", "label": "Slide Right"},
    {"id": "zoomin", "label": "Zoom In"},
    {"id": "dissolve", "label": "Dissolve"},
    {"id": "pixelize", "label": "Pixelize"},
    {"id": "radial", "label": "Radial"},
    {"id": "circleopen", "label": "Circle Open"},
    {"id": "smoothleft", "label": "Smooth Wipe"},
    {"id": "diagtl", "label": "Diagonal"},
]

VALID_XFADE_NAMES = {t["id"] for t in TRANSITION_PRESETS if t["id"] != "none"}

STICKER_PRESETS: dict[str, dict[str, str]] = {
    "none": {"label": "None", "text": "", "bg": ""},
    "subscribe": {"label": "Subscribe CTA", "text": "SUBSCRIBE + BELL", "bg": "#ff2d38@0.90"},
    "part-1": {"label": "Part 1 Tag", "text": "PART 1", "bg": "#111118@0.85"},
    "new-drop": {"label": "New Episode", "text": "NEW BREAKDOWN", "bg": "#3ea6ff@0.88"},
    "100-original": {"label": "Original Mix", "text": "HINDI EXPLAINED", "bg": "#2ba640@0.88"},
}


def build_clip_visual_filters(
    filter_preset: str = "studio",
    adjust: dict[str, Any] | None = None,
    effect: str = "none",
    style_profile: dict[str, Any] | None = None,
) -> str:
    """Build FFmpeg filter chain fragment for YouTube Create color grading & visual effects."""
    preset = FILTER_PRESETS.get((filter_preset or "studio").strip().lower(), FILTER_PRESETS["studio"])
    adj = adjust or {}
    prof = style_profile or {}

    base_c = float(prof.get("contrast", preset["contrast"])) if filter_preset == "studio" and "contrast" in prof else float(preset["contrast"])
    base_s = float(prof.get("saturation", preset["saturation"])) if filter_preset == "studio" and "saturation" in prof else float(preset["saturation"])
    base_b = float(prof.get("brightness", preset["brightness"])) if filter_preset == "studio" and "brightness" in prof else float(preset["brightness"])

    contrast = float(adj.get("contrast", base_c))
    saturation = float(adj.get("saturation", base_s))
    brightness = float(adj.get("brightness", base_b))
    use_vignette = bool(adj.get("vignette", preset["vignette"]))

    contrast = max(0.5, min(2.0, contrast))
    saturation = max(0.0, min(2.5, saturation))
    brightness = max(-0.5, min(0.5, brightness))

    parts: list[str] = [f"eq=contrast={contrast:.2f}:saturation={saturation:.2f}:brightness={brightness:.3f}"]
    if preset.get("mixer"):
        parts.append(str(preset["mixer"]))

    eff = (effect or "none").strip().lower()
    if eff == "glitch":
        parts.append("rgbashift=rh=-5:bv=5:gh=1")
    elif eff == "film-grain":
        parts.append("noise=alls=10:allf=t+u")
    elif eff == "dream-glow":
        parts.append("unsharp=7:7:1.25:5:5:0.5")
    else:
        parts.append("unsharp=5:5:0.75:3:3:0.35")

    if use_vignette:
        parts.append("vignette=PI/6")
    return ",".join(parts)


def build_xfade_chain(
    clip_labels: list[str],
    clip_durs: list[float],
    default_transition: str = "none",
    transition_dur: float = 0.25,
    filter_parts: list[str] | None = None,
    per_clip_transitions: list[str] | None = None,
    audio_labels: list[str] | None = None,
) -> tuple[str, str | None, float]:
    """Chain clips with FFmpeg xfade (and acrossfade if audio_labels provided), or fast concat."""
    assert filter_parts is not None
    if len(clip_labels) == 1:
        a_out = audio_labels[0] if audio_labels else None
        return clip_labels[0], a_out, float(clip_durs[0])

    eff_default = (default_transition or "none").strip().lower()
    has_per_clip = any(
        (t or "none").strip().lower() in VALID_XFADE_NAMES
        for t in (per_clip_transitions or [])
    )
    td_base = max(0.0, min(1.0, float(transition_dur or 0.0)))

    if (eff_default == "none" and not has_per_clip) or td_base <= 0.02:
        filter_parts.append(f"{''.join(clip_labels)}concat=n={len(clip_labels)}:v=1:a=0[canvas]")
        a_out = None
        if audio_labels:
            filter_parts.append(f"{''.join(audio_labels)}concat=n={len(audio_labels)}:v=0:a=1[dub_raw]")
            a_out = "[dub_raw]"
        return "[canvas]", a_out, sum(clip_durs)

    cur_v = clip_labels[0]
    cur_a = audio_labels[0] if audio_labels else None
    cur_dur = float(clip_durs[0])

    for i in range(1, len(clip_labels)):
        raw_t = (
            per_clip_transitions[i - 1]
            if per_clip_transitions and (i - 1) < len(per_clip_transitions) and per_clip_transitions[i - 1]
            else eff_default
        )
        t_name = raw_t.strip().lower()
        if t_name not in VALID_XFADE_NAMES:
            t_name = "fade"
            seg_td = 0.02
        else:
            seg_td = min(td_base, cur_dur * 0.35, float(clip_durs[i]) * 0.35)
            seg_td = max(0.05, seg_td)

        offset = max(0.05, cur_dur - seg_td)
        next_v = "[canvas]" if i == len(clip_labels) - 1 else f"[xf{i}]"
        filter_parts.append(
            f"{cur_v}{clip_labels[i]}xfade=transition={t_name}:duration={seg_td:.3f}:offset={offset:.3f}{next_v}"
        )
        cur_v = next_v

        if audio_labels and cur_a is not None:
            next_a = "[dub_raw]" if i == len(clip_labels) - 1 else f"[axf{i}]"
            filter_parts.append(f"{cur_a}{audio_labels[i]}acrossfade=d={seg_td:.3f}:c1=tri:c2=tri{next_a}")
            cur_a = next_a

        cur_dur = offset + float(clip_durs[i])

    return cur_v, cur_a, cur_dur


def apply_sticker_badge_filter(
    cur_v: str,
    sticker_badge: str,
    canvas_w: int,
    canvas_h: int,
    filter_parts: list[str],
) -> str:
    """Burn a crisp YouTube Create-style creator badge overlay if enabled."""
    preset = STICKER_PRESETS.get((sticker_badge or "none").strip().lower())
    if not preset or not preset["text"]:
        return cur_v
    font_opt = get_ffmpeg_drawtext_font()
    font_sz = max(20, int(canvas_w * 0.028))
    x_pos = int(canvas_w * 0.04)
    y_pos = int(canvas_h * 0.04)
    box_pad = max(10, int(font_sz * 0.42))
    safe_txt = preset["text"].replace("'", "\\'").replace(":", "\\:")
    filter_parts.append(
        f"{cur_v}drawtext=text='{safe_txt}':{font_opt}:fontsize={font_sz}:"
        f"fontcolor=white:box=1:boxcolor={preset['bg']}:boxborderw={box_pad}:"
        f"x={x_pos}:y={y_pos}[with_sticker]"
    )
    return "[with_sticker]"


def apply_brand_overlay_filters(
    cur_v: str,
    wm_idx: int,
    use_watermark: bool,
    canvas_w: int,
    canvas_h: int,
    aspect_ratio: str,
    filter_parts: list[str],
    include_handle: bool = True,
) -> str:
    """Apply Clipchamp Brand Kit watermark logo + channel handle consistently across all render modes."""
    bk = load_brand_kit()
    wm_alpha = max(0.0, min(1.0, float(bk.get("watermark_opacity", 0.82))))
    wm_pos = str(bk.get("watermark_position", "top-right"))
    if use_watermark and wm_idx >= 0 and wm_pos != "none" and wm_alpha > 0.02:
        wm_w = max(84, int(canvas_w * (0.095 if aspect_ratio == "16:9" else 0.16)))
        xy_map = {
            "top-right": "W-w-36:40",
            "top-left": "36:40",
            "bottom-right": "W-w-36:H-h-140",
            "bottom-left": "36:H-h-140",
        }
        wm_xy = xy_map.get(wm_pos, "W-w-36:40")
        filter_parts.append(f"[{wm_idx}:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa={wm_alpha:.2f}[wm]")
        filter_parts.append(f"{cur_v}[wm]overlay={wm_xy}[with_wm]")
        cur_v = "[with_wm]"

    if include_handle:
        handle = str(bk.get("handle") or "@ZEROMANAHQ").strip() or "@ZEROMANAHQ"
        safe_handle = handle.replace("'", "\\'").replace(":", "\\:")
        font_opt = get_ffmpeg_drawtext_font()
        handle_sz = max(24, int(canvas_w * (0.018 if aspect_ratio == "16:9" else 0.036)))
        handle_x = "(w-text_w)/2" if aspect_ratio != "16:9" else "36"
        handle_y = f"h-{int(canvas_h * 0.09)}" if aspect_ratio != "16:9" else "36"
        filter_parts.append(
            f"{cur_v}drawtext=text='{safe_handle}':{font_opt}:"
            f"fontsize={handle_sz}:fontcolor=white@0.85:borderw=3:bordercolor=black:x={handle_x}:y={handle_y}[with_handle]"
        )
        cur_v = "[with_handle]"
    return cur_v


def build_audio_mix_graph(
    speech_input_filter: str,
    bgm_idx: int,
    filter_parts: list[str],
    total_duration: float,
    audio_cleanup: bool = False,
    voice_volume: float = 1.0,
    bgm_volume: float = 0.22,
    bgm_ducking: bool = True,
    bgm_fade_out: float = 1.2,
    bgm_fade_in: float = 0.0,
) -> str:
    """Append clean speech preprocessing, optional Audio Cleanup, BGM ducking, and fade-in/fade-out."""
    v_vol = max(0.0, min(2.0, float(voice_volume if voice_volume is not None else 1.0)))
    b_vol = max(0.0, min(1.0, float(bgm_volume if bgm_volume is not None else 0.22)))
    cleanup_chain = (
        "highpass=f=85,lowpass=f=12000,afftdn=nf=-24:tn=1,"
        "acompressor=threshold=-20dB:ratio=3:attack=10:release=120,"
        if audio_cleanup
        else ""
    )
    filter_parts.append(
        f"{speech_input_filter}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"{cleanup_chain}volume={v_vol:.2f}[speech]"
    )

    fade_in_d = max(0.0, min(4.0, float(bgm_fade_in or 0.0)))
    fade_out_d = max(0.0, min(5.0, float(bgm_fade_out or 0.0)))
    fade_filter = ""
    if fade_in_d > 0.05 and total_duration > fade_in_d + 0.3:
        fade_filter += f",afade=t=in:st=0:d={fade_in_d:.2f}"
    if fade_out_d > 0.1 and total_duration > fade_out_d + 0.5:
        fade_st = max(0.1, total_duration - fade_out_d)
        fade_filter += f",afade=t=out:st={fade_st:.2f}:d={fade_out_d:.2f}"

    if bgm_idx >= 0 and b_vol > 0.005:
        if bgm_ducking:
            filter_parts.append("[speech]asplit=2[sp_sc][sp_mix]")
            filter_parts.append(
                f"[{bgm_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={b_vol:.2f}{fade_filter}[bgm_pre]"
            )
            filter_parts.append("[bgm_pre][sp_sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=280[bgm_ducked]")
            filter_parts.append("[sp_mix][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2[amixed]")
        else:
            filter_parts.append(
                f"[{bgm_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"volume={b_vol:.2f}{fade_filter}[bgm_plain]"
            )
            filter_parts.append("[speech][bgm_plain]amix=inputs=2:duration=first:dropout_transition=2[amixed]")
        filter_parts.append("[amixed]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    else:
        filter_parts.append("[speech]loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    return "[aout]"


def detect_audio_silences(
    media_path: Path,
    ffmpeg_exe: str,
    noise_db: float = -34.0,
    min_silence_sec: float = 0.45,
) -> dict[str, Any]:
    """Clipchamp-style silence scanner via FFmpeg silencedetect."""
    with av.open(str(media_path)) as container:
        dur = float(container.duration) / av.time_base if container.duration else 0.0
        has_audio = len(container.streams.audio) > 0
    if not has_audio:
        return {"duration": round(dur, 2), "silences": [], "total_silence_sec": 0.0}

    res = subprocess.run(
        [
            ffmpeg_exe,
            "-i",
            str(media_path),
            "-af",
            f"silencedetect=noise={noise_db:.1f}dB:d={min_silence_sec:.2f}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
    )
    silences: list[dict[str, float]] = []
    cur_start: float | None = None
    for line in (res.stderr or "").splitlines():
        m_st = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_st:
            cur_start = float(m_st.group(1))
            continue
        m_end = re.search(r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line)
        if m_end:
            end_t = float(m_end.group(1))
            s_dur = float(m_end.group(2))
            st_t = cur_start if cur_start is not None else max(0.0, end_t - s_dur)
            silences.append({"start": round(st_t, 2), "end": round(end_t, 2), "duration": round(s_dur, 2)})
            cur_start = None
    total_sil = round(sum(s["duration"] for s in silences), 2)
    return {"duration": round(dur, 2), "silences": silences, "total_silence_sec": total_sil}


def remove_silences_from_audio(
    raw_audio: Path,
    out_mp3: Path,
    ffmpeg_exe: str,
    noise_db: float = -34.0,
    min_silence_sec: float = 0.45,
    audio_cleanup: bool = True,
) -> dict[str, Any]:
    """Clipchamp Auto-Cut Silence Removal: trim dead air from voiceover/audio via FFmpeg silenceremove."""
    with av.open(str(raw_audio)) as container:
        orig_dur = float(container.duration) / av.time_base if container.duration else 4.0

    cleanup = (
        "highpass=f=85,lowpass=f=12000,afftdn=nf=-24:tn=1,"
        "acompressor=threshold=-20dB:ratio=3:attack=10:release=120,"
        if audio_cleanup
        else ""
    )
    af = (
        f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,{cleanup}"
        f"silenceremove=start_periods=1:start_duration=0.05:start_threshold={noise_db:.1f}dB:"
        f"stop_periods=-1:stop_duration={min_silence_sec:.2f}:stop_threshold={noise_db:.1f}dB,"
        f"loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    tmp_out = out_mp3.with_name(f"{out_mp3.stem}_nosil.mp3")
    subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(raw_audio), "-af", af, "-c:a", "libmp3lame", "-b:a", "192k", str(tmp_out)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with av.open(str(tmp_out)) as container:
        new_dur = float(container.duration) / av.time_base if container.duration else orig_dur
    if new_dur >= 0.8:
        shutil.move(str(tmp_out), str(out_mp3))
    else:
        tmp_out.unlink(missing_ok=True)
        new_dur = orig_dur
    removed = max(0.0, round(orig_dur - new_dur, 2))
    return {"original_duration": round(orig_dur, 2), "duration": round(new_dur, 2), "removed_sec": removed}


def detach_audio_from_video(
    video_path: Path,
    out_mp3: Path,
    ffmpeg_exe: str,
    audio_cleanup: bool = True,
) -> float:
    """Clipchamp Detach Audio: extract audio track from source video into a clean standalone voiceover MP3."""
    with av.open(str(video_path)) as container:
        if not container.streams.audio:
            raise ValueError(f"Source video {video_path.name} has no audio track to detach.")
    return clean_and_convert_voiceover(video_path, out_mp3, ffmpeg_exe, audio_cleanup=audio_cleanup)


def clean_and_convert_voiceover(
    raw_audio: Path,
    out_mp3: Path,
    ffmpeg_exe: str,
    audio_cleanup: bool = True,
) -> float:
    """Convert recorded/uploaded audio to clean 48kHz stereo MP3 and return duration in seconds."""
    af = (
        "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        "highpass=f=85,lowpass=f=12000,afftdn=nf=-24:tn=1,"
        "acompressor=threshold=-20dB:ratio=3:attack=10:release=120,"
        "loudnorm=I=-16:TP=-1.5:LRA=11"
        if audio_cleanup
        else "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11"
    )
    subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(raw_audio), "-af", af, "-c:a", "libmp3lame", "-b:a", "192k", str(out_mp3)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with av.open(str(out_mp3)) as container:
        dur = float(container.duration) / av.time_base if container.duration else 4.0
    return max(1.0, round(dur, 2))


# ---------------------------------------------------------------------------
# Existing Modular Pipeline Helpers (Enhanced)
# ---------------------------------------------------------------------------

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
    """List available BGM audio files in STYLE refrence/bgm/, its safe/ subfolder, and STYLE refrence/bgm.mp3."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    SAFE_BGM_DIR.mkdir(parents=True, exist_ok=True)
    tracks: list[dict[str, str]] = []
    if LEGACY_BGM.exists():
        tracks.append({"name": LEGACY_BGM.name, "path": str(LEGACY_BGM)})
    for p in sorted(BGM_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in {".mp3", ".wav", ".m4a"}:
            tracks.append({"name": p.name, "path": str(p)})
    for p in sorted(SAFE_BGM_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in {".mp3", ".wav", ".m4a"}:
            tracks.append({"name": f"[safe] {p.name}", "path": str(p)})
    return tracks


def download_no_copyright_bgm(url: str, ffmpeg_exe: str) -> dict[str, Any]:
    """Download audio from a 'No-Copyright' music URL and save it into STYLE refrence/bgm/safe/.

    Uses yt-dlp to fetch only the best audio stream and remux to MP3 so it can be mixed
    under your Hindi/English voiceover without triggering Content ID on your channel.
    Returns a dict with the saved track's path, name, duration (if probeable), and source URL.
    """
    SAFE_BGM_DIR.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(SAFE_BGM_DIR / "%(id)s.%(ext)s")

    base_cmd = [
        sys.executable, "-m", "yt_dlp",
        "--ffmpeg-location", ffmpeg_exe,
        "--no-playlist",
        "-x", "--audio-format", "mp3", "--audio-quality", "192k",
        "-o", out_tmpl,
    ]
    cookies_file = os.environ.get("YTDLP_COOKIES_FILE", "").strip()
    cookies_browser = os.environ.get("YTDLP_COOKIES_BROWSER", "").strip()
    if cookies_file and Path(cookies_file).exists():
        base_cmd.extend(["--cookies", cookies_file])
    elif cookies_browser:
        base_cmd.extend(["--cookies-from-browser", cookies_browser])

    # Best-effort fetch of the source title for user-facing logging
    extracted_title = ""
    try:
        meta_res = subprocess.run(
            [*base_cmd, "--skip-download", "--print", "%(title)s", url],
            capture_output=True, text=True, timeout=30,
        )
        if meta_res.returncode == 0 and meta_res.stdout.strip():
            extracted_title = meta_res.stdout.strip().splitlines()[-1][:120]
    except (OSError, subprocess.SubprocessError):
        pass

    last_err = ""
    for attempt in range(1, 4):
        try:
            res = subprocess.run(
                [*base_cmd, "--print", "after_move:filepath", url],
                check=True, capture_output=True, text=True, timeout=180,
            )
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            if not lines:
                raise RuntimeError(f"yt-dlp returned no output path for {url}")
            out_mp3 = Path(lines[-1])
            if not out_mp3.exists():
                raise FileNotFoundError(f"Downloaded BGM missing: {out_mp3}")

            # Probe duration if possible (report-friendly, non-fatal)
            duration = 0.0
            try:
                with av.open(str(out_mp3)) as container:
                    duration = float(container.duration / av.time_base) if container.duration else 0.0
            except Exception:
                duration = 0.0

            print(f"[MediaPipeline] Downloaded no-copyright BGM -> {out_mp3.name} ({duration:.1f}s)")
            return {
                "ok": True,
                "path": str(out_mp3),
                "name": out_mp3.name,
                "duration": round(duration, 2),
                "url": url,
                "title": extracted_title or out_mp3.stem,
            }
        except subprocess.CalledProcessError as exc:
            last_err = (exc.stderr or exc.stdout or str(exc)).strip()
        except Exception as exc:
            last_err = str(exc)
        if attempt < 3:
            wait_s = 2 ** attempt
            print(f"[MediaPipeline] BGM download attempt {attempt}/3 failed; retrying in {wait_s}s...")
            time.sleep(wait_s)

    return {
        "ok": False,
        "error": f"Failed to download no-copyright BGM after 3 attempts: {last_err}\n"
        "Tip: Set YTDLP_COOKIES_BROWSER=edge (or chrome) in .env for private/rate-limited sources.",
    }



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


def detect_emotion_from_text(text: str) -> str:
    """Classify video/topic emotion into a BGM mood profile."""
    low = (text or "").lower()
    if any(k in low for k in ("rage", "devil", "demon", "berserk", "awakening", "anti-magic", "phonk", "slay", "destroy")):
        return "rage-phonk"
    if any(k in low for k in ("never give up", "surpass", "limit", "epic", "victory", "rise", "champion", "power", "aura")):
        return "epic-awakening"
    if any(k in low for k in ("sad", "pain", "alone", "lost", "sacrifice", "cry", "broken", "tragic")):
        return "sad-emotional"
    return "dark-aura"


def ensure_emotion_bgm(emotion: str, ffmpeg_exe: str) -> Path:
    """Generate or return a custom, 100% copyright-free procedural BGM track tuned to the video's emotion."""
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    profiles = {
        "rage-phonk": ("bgm_rage_phonk.mp3", "sine=frequency=46:duration=30,volume=0.40", "sine=frequency=92:duration=30,volume=0.22", "tremolo=f=4.5:d=0.65,lowpass=f=320"),
        "epic-awakening": ("bgm_epic_awakening.mp3", "sine=frequency=65:duration=30,volume=0.35", "sine=frequency=130:duration=30,volume=0.20", "tremolo=f=2.5:d=0.45,lowpass=f=380"),
        "sad-emotional": ("bgm_sad_emotional.mp3", "sine=frequency=52:duration=30,volume=0.30", "sine=frequency=156:duration=30,volume=0.14", "lowpass=f=210,aecho=0.85:0.9:90:0.45"),
        "dark-aura": ("bgm_dark_aura.mp3", "sine=frequency=55:duration=30,volume=0.35", "sine=frequency=110:duration=30,volume=0.18", "lowpass=f=240,aecho=0.8:0.88:60:0.4"),
    }
    fname, f1, f2, fx = profiles.get(emotion, profiles["dark-aura"])
    out_mp3 = BGM_DIR / fname
    if out_mp3.exists() and out_mp3.stat().st_size > 10_000:
        return out_mp3
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f", "lavfi", "-i", f1,
        "-f", "lavfi", "-i", f2,
        "-filter_complex",
        f"[0:a][1:a]amix=inputs=2,{fx},afade=t=in:d=1.2,afade=t=out:st=28.5:d=1.5[a]",
        "-map", "[a]",
        "-c:a", "libmp3lame", "-b:a", "192k",
        str(out_mp3),
    ]
    kwargs: dict[str, Any] = {"check": True, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(cmd, **kwargs)
    return out_mp3


def resolve_bgm_path(bgm_choice: str, ffmpeg_exe: str, emotion: str = "") -> Path | None:
    """Resolve user BGM choice ('none', 'auto', or filename) to an emotion-matched audio Path."""
    choice = (bgm_choice or "auto").strip()
    if choice.lower() == "none":
        return None
    if choice.lower() != "auto":
        for item in list_bgm_tracks():
            if item["name"] == choice or item["path"] == choice:
                return Path(item["path"])
    if emotion:
        return ensure_emotion_bgm(emotion, ffmpeg_exe)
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


def analyze_bgm_beats_and_waveform(
    bgm_path: Path | None,
    max_beats: int = 24,
    num_bars: int = 48,
) -> dict[str, Any]:
    """Extract BPM, beat timestamps, duration, and normalized waveform bars (YouTube Create Find Beats)."""
    if bgm_path is None or not bgm_path.exists():
        return {
            "name": "none",
            "duration": 30.0,
            "bpm": 100.0,
            "beats": [round(i * 2.4, 2) for i in range(max_beats)],
            "waveform": [0.35 + (i % 4) * 0.14 for i in range(num_bars)],
        }

    mtime = bgm_path.stat().st_mtime
    cache_key = f"{bgm_path.name}:{mtime:.2f}:{max_beats}:{num_bars}"
    cache_data: dict[str, Any] = {}
    if BGM_CACHE_PATH.exists():
        try:
            cache_data = json.loads(BGM_CACHE_PATH.read_text(encoding="utf-8"))
            if cache_key in cache_data:
                return cache_data[cache_key]
        except Exception:
            cache_data = {}

    try:
        y, sr = librosa.load(str(bgm_path), sr=22050, duration=30.0)
        dur = float(len(y)) / float(sr) if len(y) else 30.0
        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        bpm_val = float(np.atleast_1d(tempo)[0]) if tempo is not None else 120.0
        times = librosa.frames_to_time(beat_frames, sr=sr)
        beats: list[float] = []
        for t in times:
            ft = round(float(t), 2)
            if not beats or ft - beats[-1] >= 1.2:
                beats.append(ft)
        if not beats:
            beats = [round(i * 2.4, 2) for i in range(max_beats)]

        # Normalized RMS waveform bars
        chunk_len = max(1, len(y) // max(1, num_bars))
        raw_bars = [
            float(np.sqrt(np.mean(np.square(y[i * chunk_len : (i + 1) * chunk_len]))))
            for i in range(num_bars)
            if i * chunk_len < len(y)
        ]
        peak = max(raw_bars) if raw_bars else 1.0
        waveform = [round(max(0.12, min(1.0, val / max(1e-6, peak))), 2) for val in raw_bars]
        while len(waveform) < num_bars:
            waveform.append(0.25)

        result = {
            "name": bgm_path.name,
            "duration": round(dur, 2),
            "bpm": round(max(40.0, min(220.0, bpm_val)), 1),
            "beats": beats[:max_beats],
            "waveform": waveform[:num_bars],
        }
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache_data[cache_key] = result
        BGM_CACHE_PATH.write_text(json.dumps(cache_data, indent=2), encoding="utf-8")
        return result
    except Exception:
        return {
            "name": bgm_path.name,
            "duration": 30.0,
            "bpm": 120.0,
            "beats": [round(i * 2.4, 2) for i in range(max_beats)],
            "waveform": [0.35 + (i % 4) * 0.14 for i in range(num_bars)],
        }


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
    caption_style: str = "minimal-white",
    caption_position: str = "bottom",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
) -> tuple[Path, list[dict[str, Any]], float]:
    """Transcribe source video audio via faster-whisper (base) and write styled .ass captions."""
    from faster_whisper import WhisperModel

    with av.open(str(source_video)) as container:
        dur = float(container.duration) / av.time_base if container.duration else 30.0

    # 8 GB RAM guardrail: downshift to 'tiny' when free RAM is tight (<1.8 GB) and cap worker threads
    model_size = "base"
    try:
        from job_manager import _get_memory_stats

        mem = _get_memory_stats()
        if 0 < float(mem.get("ram_free_gb", 8.0)) < 1.8:
            model_size = "tiny"
    except Exception:
        pass

    model = None
    try:
        # Try GPU first; fall back to CPU int8 if CUDA runtime DLLs (e.g. cublas64_12.dll) are absent
        try:
            model = WhisperModel(model_size, device="auto", compute_type="int8", cpu_threads=4, num_workers=1)
            segments_iter, _ = model.transcribe(str(source_video), beam_size=1, word_timestamps=True)
            raw_segments = list(segments_iter)
        except RuntimeError:
            model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=4, num_workers=1)
            segments_iter, _ = model.transcribe(str(source_video), beam_size=1, word_timestamps=True)
            raw_segments = list(segments_iter)
    finally:
        if model is not None:
            del model
        gc.collect()

    timed: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []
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
            cues.append({"start": c_start, "end": c_end, "text": chunk})
            timed.append({
                "start_sec": round(c_start, 2),
                "start": round(c_start, 2),
                "end": round(c_end, 2),
                "duration_sec": round(chunk_dur, 2),
                "screen_text": chunk.upper(),
                "caption_en": chunk,
                "voice_hindi": chunk,
            })

    if not timed:
        timed = [{
            "start_sec": 0.0,
            "start": 0.0,
            "end": min(55.0, dur),
            "duration_sec": min(55.0, dur),
            "screen_text": "",
            "caption_en": "",
            "voice_hindi": "",
        }]

    write_styled_ass(
        cues=cues,
        ass_path=out_ass,
        caption_style=caption_style,
        caption_position=caption_position,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
        font_scale=font_scale,
        fade_ms=80,
        style_name="Default",
    )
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


def clean_topic_and_creators(raw_title: str, brand_name: str = "ZeroManaHQ") -> tuple[str, list[str]]:
    """Strip third-party creator usernames (e.g. 'Video by sylver_ae', '@user') from extracted titles."""
    creators: list[str] = []
    text = (raw_title or "").strip()

    for m in re.finditer(r"(?:video|reel|clip|post|edit)\s+by\s+@?([A-Za-z0-9._-]+)", text, flags=re.IGNORECASE):
        creators.append(m.group(1))
    for m in re.finditer(r"@([A-Za-z0-9._-]+)", text):
        creators.append(m.group(1))

    cleaned = re.sub(r"(?:video|reel|clip|post|edit)\s+by\s+@?[A-Za-z0-9._-]+", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"@[A-Za-z0-9._-]+", "", cleaned)
    cleaned = re.sub(r"#\S+", "", cleaned)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_|•:")

    if not cleaned or cleaned.lower() in {"video", "reel", "short", "shorts", "instagram", "tiktok"}:
        cleaned = f"{brand_name} Dark Anime Motivation"
    return cleaned, list(dict.fromkeys(c for c in creators if len(c) >= 2))


def scrub_creators(composed: dict[str, Any], creators: list[str], brand_name: str = "ZeroManaHQ") -> None:
    """Replace any leftover third-party creator handles/names in title, description, and captions."""
    if not creators:
        return
    pattern = re.compile(r"@?(?:" + "|".join(re.escape(c) for c in creators) + r")\b", flags=re.IGNORECASE)
    for key in ("title", "description", "topic", "pinned_comment"):
        if isinstance(composed.get(key), str):
            composed[key] = pattern.sub(brand_name, composed[key])
    if isinstance(composed.get("tags"), list):
        composed["tags"] = [t for t in composed["tags"] if not pattern.search(str(t))]
    for seg in composed.get("segments") or []:
        for skey in ("voice_en", "voice_hindi", "screen_text"):
            if isinstance(seg.get(skey), str):
                seg[skey] = pattern.sub(brand_name, seg[skey])


def auto_crop_letterbox(video_path: Path, ffmpeg_exe: str, work_dir: Path) -> Path:
    """Detect and crop top/bottom black bars (and baked-in text) from vertical letterboxed reels."""
    import av
    import numpy as np

    try:
        with av.open(str(video_path)) as container:
            vstream = next((s for s in container.streams if s.type == "video"), None)
            if vstream is None:
                return video_path
            w, h = int(vstream.codec_context.width or 0), int(vstream.codec_context.height or 0)
            if w <= 0 or h <= 0 or w >= h:
                return video_path
            dur = float(container.duration / 1_000_000) if container.duration else 5.0
            sample_times = [dur * 0.2, dur * 0.5, dur * 0.8]
            frames_arr: list[np.ndarray] = []
            idx = 0
            for frame in container.decode(video=0):
                if idx < len(sample_times) and (frame.time or 0.0) >= sample_times[idx]:
                    frames_arr.append(np.asarray(frame.to_image()))
                    idx += 1
                if idx >= len(sample_times):
                    break
    except Exception:
        return video_path

    if not frames_arr:
        return video_path

    row_means = np.mean([f.mean(axis=(1, 2)) for f in frames_arr], axis=0)
    active = row_means > 14.0
    best_start, best_len = 0, 0
    cur_start = None
    for y, is_active in enumerate(active):
        if is_active and cur_start is None:
            cur_start = y
        elif not is_active and cur_start is not None:
            if y - cur_start > best_len:
                best_start, best_len = cur_start, y - cur_start
            cur_start = None
    if cur_start is not None and (len(active) - cur_start) > best_len:
        best_start, best_len = cur_start, len(active) - cur_start

    if best_len < int(h * 0.25) or best_len > int(h * 0.78):
        return video_path

    crop_y = best_start + (best_start % 2)
    crop_h = best_len - (best_len % 2)
    crop_w = w - (w % 2)
    if crop_h < 200 or crop_w < 200:
        return video_path

    work_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", video_path.stem).strip("_")[:48] or "clip"
    cropped_path = work_dir / f"autocrop_{safe_stem}.mp4"
    print(f"[MediaPipeline] Detected letterbox ({w}x{h}) -> cropping active band {crop_w}x{crop_h} at y={crop_y}")
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"crop={crop_w}:{crop_h}:0:{crop_y}",
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-preset",
            "fast",
            "-c:a",
            "copy",
            str(cropped_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return cropped_path
