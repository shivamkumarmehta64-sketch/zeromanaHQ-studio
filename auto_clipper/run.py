"""Free local AI Auto-Clipper for Anime YouTube Shorts.

Pipeline:
1. Extract & transform source clip into 1080x1920 (9:16) with blurred background + sharp center frame.
2. Synthesize original voiceover commentary using Edge-TTS (anti-Reused-Content).
3. Transcribe voiceover with Faster-Whisper word-level timestamps -> styled .ass captions.
4. Mix ducked anime SFX + voiceover + burned-in captions via bundled FFmpeg.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import tempfile
from pathlib import Path

import edge_tts
import imageio_ffmpeg
from faster_whisper import WhisperModel


def get_ffmpeg() -> str:
    """Return path to the bundled FFmpeg executable."""
    return imageio_ffmpeg.get_ffmpeg_exe()


async def generate_voiceover(text: str, voice: str, out_audio: Path) -> None:
    """Generate studio-quality neural narration using free Edge-TTS."""
    communicate = edge_tts.Communicate(text, voice, rate="+8%")
    await communicate.save(str(out_audio))


def format_ass_time(seconds: float) -> str:
    """Format seconds into ASS timestamp H:MM:SS.cs."""
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hrs}:{mins:02d}:{secs:05.2f}"


def generate_ass_subtitles(audio_path: Path, ass_path: Path, model_size: str = "base") -> float:
    """Transcribe voiceover with word-level timestamps and write styled .ass subtitles."""
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        str(audio_path),
        word_timestamps=True,
        initial_prompt="Asta, Licita, Liebe, grimoire, magicless, Anti-Magic, Black Clover, Yuno, Sukuna, Gojo.",
    )
    caption_corrections = {
        "asda": "Asta",
        "aster": "Asta",
        "lucida": "Licita",
        "licida": "Licita",
        "magicalist": "magicless",
        "libba": "Liebe",
        "leeba": "Liebe",
        "libe": "Liebe",
        "grimore": "grimoire",
    }

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial Black,76,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,2,60,60,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines: list[str] = [header]
    words_buffer: list[tuple[str, float, float]] = []

    for seg in segments:
        if not seg.words:
            continue
        for w in seg.words:
            word_clean = w.word.strip()
            if word_clean:
                stripped = word_clean.strip(".,!?;:\"'")
                if stripped.lower() in caption_corrections:
                    word_clean = word_clean.replace(stripped, caption_corrections[stripped.lower()])
                words_buffer.append((word_clean, w.start, w.end))

    # Group into punchy 2-3 word chunks for high Shorts retention
    chunk_size = 3
    for i in range(0, len(words_buffer), chunk_size):
        chunk = words_buffer[i : i + chunk_size]
        start_t = format_ass_time(chunk[0][1])
        end_t = format_ass_time(chunk[-1][2])
        text_line = " ".join(item[0].upper() for item in chunk)
        lines.append(f"Dialogue: 0,{start_t},{end_t},Default,,0,0,0,,{{\\an2}}{text_line}\n")

    ass_path.write_text("".join(lines), encoding="utf-8")
    return float(info.duration)


def render_short(
    input_video: Path,
    voice_audio: Path,
    ass_subtitles: Path,
    output_video: Path,
    start_sec: float,
    duration_sec: float,
) -> None:
    """Render 1080x1920 Short with 3.5s jump-cuts, subtle zoom/speed, voiceover-only audio, and captions."""
    ffmpeg = get_ffmpeg()
    ass_escaped = str(ass_subtitles).replace("\\", "/").replace(":", "\\:")

    # Probe source duration so jump-cuts never exceed video bounds
    probe = subprocess.run([ffmpeg, "-i", str(input_video)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    import re
    dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", probe.stderr)
    src_dur = 1200.0
    if dur_match:
        h, m, s = dur_match.groups()
        src_dur = int(h) * 3600 + int(m) * 60 + float(s)

    # Build non-contiguous 3.5s jump-cut segments to stay transformative & avoid Content ID
    seg_len = 3.5
    num_segs = max(1, int(duration_sec / seg_len) + 1)
    safe_max = max(30.0, src_dur - 45.0)
    base_start = min(max(90.0, start_sec), safe_max - seg_len)

    cmd = [ffmpeg, "-y"]
    concat_inputs = []
    for i in range(num_segs):
        if safe_max <= 90.0:
            # Short-form source (e.g. Instagram Reel / TikTok): cycle within [0, safe_max - seg_len]
            span = max(0.5, safe_max - seg_len)
            seg_start = (i * seg_len) % span
        else:
            # Full anime episode: stay on the exact winning scene (contiguous cuts from base_start)
            span = max(seg_len, safe_max - base_start)
            seg_start = base_start + ((i * seg_len) % span)
        cmd.extend(["-ss", f"{seg_start:.2f}", "-t", f"{seg_len:.2f}", "-i", str(input_video)])
        concat_inputs.append(f"[{i}:v]")

    vo_idx = num_segs
    cmd.extend(["-i", str(voice_audio)])

    watermark_png = Path(__file__).resolve().parent.parent / "STYLE refrence" / "video_watermark.png"
    has_wm = watermark_png.exists()
    if has_wm:
        wm_idx = num_segs + 1
        cmd.extend(["-i", str(watermark_png)])

    concat_str = "".join(concat_inputs) + f"concat=n={num_segs}:v=1:a=0,setpts=0.96*PTS,split=2[bg][fg];"
    wm_text = "drawtext=text='@zeromanaHQ':fontcolor=white@0.80:fontsize=28:x=36:y=64:shadowcolor=black@0.75:shadowx=2:shadowy=2"
    if has_wm:
        video_chain = (
            f"[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,ass='{ass_escaped}',{wm_text}[v_sub];"
            f"[{wm_idx}:v]scale=96:-1[wm];"
            "[v_sub][wm]overlay=W-w-36:54[vout];"
        )
    else:
        video_chain = f"[bg_blur][fg_scaled]overlay=(W-w)/2:(H-h)/2,ass='{ass_escaped}',{wm_text}[vout];"

    filter_complex = (
        concat_str
        + "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,boxblur=25:5,eq=brightness=-0.08:saturation=1.15[bg_blur];"
        "[fg]scale=1160:-2:force_original_aspect_ratio=decrease,"
        "crop=1080:ih,eq=contrast=1.08:saturation=1.15[fg_scaled];"
        + video_chain
        + f"[{vo_idx}:a]volume=1.35[aout]"
    )

    cmd.extend([
        "-filter_complex",
        filter_complex,
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(output_video),
    ])
    subprocess.run(cmd, check=True)


def write_metadata(output_video: Path, title: str, anime: str) -> None:
    """Save ready-to-paste YouTube Shorts SEO metadata alongside the rendered video."""
    tag_slug = anime.lower().replace(" ", "")
    meta = {
        "title": title[:100],
        "description": (
            f"{title}\n\n"
            f"Anime: {anime}\n"
            f"#shorts #{tag_slug} #anime #animeedits"
        ),
        "tags": [anime, f"{anime} shorts", "anime breakdown", "anime edits", "shorts"],
        "ai_disclosure_required": False,
    }
    meta_path = output_video.with_suffix(".json")
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Free AI Anime Shorts Auto-Clipper")
    parser.add_argument("--input", required=True, type=Path, help="Path to source anime video")
    parser.add_argument("--script", required=True, type=str, help="Original commentary hook/script text")
    parser.add_argument("--anime", default="Black Clover", help="Anime title for SEO metadata")
    parser.add_argument("--title", default="", help="Optional YouTube Short title")
    parser.add_argument("--start", type=float, default=0.0, help="Start timestamp in seconds")
    parser.add_argument("--duration", type=float, default=0.0, help="Clip duration (0 = match voiceover)")
    parser.add_argument("--voice", default="en-US-AndrewNeural", help="Edge-TTS voice name")
    parser.add_argument("--whisper", default="base", help="Faster-Whisper model size (tiny/base/small)")
    parser.add_argument("--output", type=Path, default=None, help="Output .mp4 path")
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Input video not found: {args.input}")

    out_dir = Path(__file__).resolve().parent.parent / "export"
    out_dir.mkdir(parents=True, exist_ok=True)
    output_video = args.output or (out_dir / f"{args.input.stem}_short.mp4")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        voice_audio = tmp_dir / "voiceover.mp3"
        ass_subs = tmp_dir / "captions.ass"

        print("[1/3] Generating Edge-TTS voiceover...")
        asyncio.run(generate_voiceover(args.script, args.voice, voice_audio))

        print(f"[2/3] Aligning word-level captions with Faster-Whisper ({args.whisper})...")
        vo_duration = generate_ass_subtitles(voice_audio, ass_subs, model_size=args.whisper)
        clip_duration = args.duration if args.duration > 0 else max(vo_duration + 0.8, 5.0)

        print(f"[3/3] Rendering 1080x1920 Short ({clip_duration:.1f}s) with FFmpeg...")
        render_short(args.input, voice_audio, ass_subs, output_video, args.start, clip_duration)

    short_title = args.title or args.script[:75].strip()
    write_metadata(output_video, short_title, args.anime)
    print(f"Done! Saved Short -> {output_video}")
    print(f"Saved SEO Metadata -> {output_video.with_suffix('.json')}")


if __name__ == "__main__":
    main()
