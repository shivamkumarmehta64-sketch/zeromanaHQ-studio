"""ZeroManaHQ — Manga-to-Shorts Converter.

Converts a folder of manga pages/panels (.png/.jpg/.webp) or a .cbz archive from
`RAW footage/` into a 1080x1920 motion-comic YouTube Short:
1. Extracts/loads images (and smart-slices tall vertical manga pages into panels via OpenCV).
2. Generates Hindi Edge-TTS narration + .ass captions (or uses provided script segments).
3. Animates each panel with smooth Ken Burns zoom/pan motion on a dark 1080x1920 canvas,
   adds HyperFrames kinetic hook, watermark, @ZEROMANAHQ handle, and BGM ducking.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from hermes_agent import (
    CACHE_DIR,
    WATERMARK_PATH,
    escape_ffmpeg_filter_path,
    supports_nvenc,
)
from media_pipeline import get_ffmpeg_drawtext_font

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def load_manga_images(source_path: Path, work_dir: Path) -> list[Path]:
    """Load manga images from a directory, .cbz archive, or single image."""
    panels_dir = work_dir / "manga_panels"
    panels_dir.mkdir(parents=True, exist_ok=True)
    raw_images: list[Path] = []

    if source_path.is_dir():
        raw_images = sorted(
            p for p in source_path.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS
        )
    elif source_path.is_file() and source_path.suffix.lower() == ".cbz":
        with zipfile.ZipFile(source_path, "r") as zf:
            names = sorted(
                n for n in zf.namelist()
                if Path(n).suffix.lower() in IMAGE_EXTS and not n.startswith("__MACOSX")
            )
            for idx, name in enumerate(names[:24]):
                out_p = panels_dir / f"page_{idx:03d}{Path(name).suffix.lower()}"
                out_p.write_bytes(zf.read(name))
                raw_images.append(out_p)
    elif source_path.is_file() and source_path.suffix.lower() in IMAGE_EXTS:
        raw_images = [source_path]
    else:
        raise ValueError(f"Unsupported manga source: {source_path} (expected folder of images or .cbz)")

    if not raw_images:
        raise FileNotFoundError(f"No manga images found in {source_path}")

    # Smart-slice tall pages into panels so each cut fills 9:16 cleanly
    prepared: list[Path] = []
    for p_idx, img_path in enumerate(raw_images[:12]):
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        h, w = img.shape[:2]
        if h > w * 1.9:
            # Slice tall webtoon/manga page into overlapping 9:16-friendly panels
            slice_h = int(w * 1.45)
            step = max(1, int(slice_h * 0.85))
            y = 0
            s_idx = 0
            while y < h and len(prepared) < 16:
                y2 = min(h, y + slice_h)
                if y2 - y < slice_h * 0.45 and s_idx > 0:
                    break
                crop = img[y:y2, 0:w]
                out_p = panels_dir / f"panel_{p_idx:02d}_{s_idx:02d}.png"
                cv2.imwrite(str(out_p), crop)
                prepared.append(out_p)
                y += step
                s_idx += 1
        else:
            out_p = panels_dir / f"panel_{p_idx:02d}.png"
            cv2.imwrite(str(out_p), _enhance_manga_contrast(img))
            prepared.append(out_p)

    return prepared or raw_images


def _enhance_manga_contrast(img: np.ndarray) -> np.ndarray:
    """Slightly boost crispness & contrast for B&W/color manga panels."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    merged = cv2.merge((l_eq, a_ch, b_ch))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)


def render_manga_short(
    ffmpeg_exe: str,
    panels: list[Path],
    timed_segments: list[dict[str, Any]],
    voice_path: Path,
    ass_path: Path,
    duration: float,
    out_mp4: Path,
    bgm_path: Path | None = None,
    hook_overlay: Path | None = None,
) -> None:
    """Animate manga panels with Ken Burns motion, Hindi VO, BGM ducking, and .ass captions."""
    import subprocess

    fps = 30
    num_clips = max(1, len(timed_segments))
    seg_durs = [max(1.8, float(s.get("duration_sec", duration / num_clips))) for s in timed_segments]

    cmd: list[str] = [ffmpeg_exe, "-y"]
    for idx, seg_dur in enumerate(seg_durs):
        panel = panels[idx % len(panels)]
        cmd.extend(["-loop", "1", "-t", f"{seg_dur:.3f}", "-i", str(panel)])

    voice_idx = len(seg_durs)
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
        next_idx += 1
        cmd.extend(["-i", str(WATERMARK_PATH)])

    use_hook = hook_overlay is not None and hook_overlay.exists()
    hook_idx = -1
    if use_hook:
        hook_idx = next_idx
        cmd.extend(["-c:v", "libvpx-vp9", "-i", str(hook_overlay)])

    filter_parts: list[str] = []
    concat_labels: list[str] = []

    for i, seg_dur in enumerate(seg_durs):
        frames = max(30, int(round(seg_dur * fps)))
        # Alternate zoom-in and zoom-out Ken Burns motion on blurred dark-manga 1080x1920 backdrop
        if i % 2 == 0:
            z_expr = "min(zoom+0.0012,1.12)"
        else:
            z_expr = "if(lte(zoom,1.0),1.10,max(1.0,zoom-0.0010))"

        filter_parts.append(
            f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,boxblur=20:5,eq=brightness=-0.22:saturation=0.5[bg{i}]"
        )
        filter_parts.append(
            f"[{i}:v]scale=1040:-2:force_original_aspect_ratio=decrease,"
            f"zoompan=z='{z_expr}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1040x1380:fps={fps}[fg{i}]"
        )
        filter_parts.append(
            f"[bg{i}][fg{i}]overlay=(W-w)/2:(H-h)/2-40:shortest=1,"
            f"vignette=PI/6,fps={fps},format=yuv420p[c{i}]"
        )
        concat_labels.append(f"[c{i}]")

    filter_parts.append(f"{''.join(concat_labels)}concat=n={len(seg_durs)}:v=1:a=0[canvas]")
    cur_v = "[canvas]"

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
    print(f"[MangaConverter] Rendered motion-comic Short [{enc}] -> {out_mp4}")
