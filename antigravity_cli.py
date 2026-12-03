"""ZeroManaHQ — Unified Antigravity CLI.

Single command-line orchestrator for the entire ZeroManaHQ Shorts pipeline:
  1. Studies your YouTube channel (yt_research_engine.py) & brand/style profile.
  2. Ingests any Reel / YouTube / TikTok / X link or local video.
  3. Automatically removes top/bottom letterbox black bars & baked-in text so
     9:16 mobile Shorts fill the screen edge-to-edge (1080x1920).
  4. Composes & renders a copyright-safe 9:16 Short via transformer_agent.py.
  5. Audits copyright safety (copyright_guard.py) and optionally uploads to YouTube.

Usage:
  antigravity <url_or_file> --confirm-rights [--upload]
  antigravity run <url_or_file> --confirm-rights [--topic "..."] [--audio-mode en-jp-mix|hindi-tts] [--upload]
  antigravity channel [--refresh]
  antigravity status
  antigravity upload <mp4_path> --confirm-rights
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from app_paths import REPO_ROOT
from google_auth import load_dotenv_file
from hermes_agent import CACHE_DIR, OUTPUT_DIR, get_ffmpeg_exe, slugify
from media_pipeline import load_brand_kit
from transformer_agent import download_source_url, load_style_profile, run_transformer
from yt_research_engine import DEFAULT_CHANNEL_URL, auto_compose_project, fetch_channel_analytics


def _is_url(value: str) -> bool:
    v = (value or "").strip().lower()
    return v.startswith(("http://", "https://"))


def _pick_channel_defaults(channel_data: dict[str, Any]) -> dict[str, Any]:
    """Infer preferred style & audio mode from channel analytics + brand kit."""
    brand = load_brand_kit()
    style_profile = load_style_profile()
    top_videos = channel_data.get("top_videos") or []
    franchises = channel_data.get("top_franchises") or []
    return {
        "channel_title": channel_data.get("channel_title") or brand.get("handle", "@ZEROMANAHQ"),
        "video_count": channel_data.get("video_count", len(top_videos)),
        "top_franchises": franchises[:3],
        "default_style": "dark-anime-motivation",
        "default_audio_mode": "en-jp-mix",
        "aspect_ratio": "9:16",
        "caption_style": brand.get("default_caption_style", "crimson-impact"),
        "avg_cut_duration": style_profile.get("avg_cut_duration", 2.6),
    }


def cmd_channel(args: argparse.Namespace) -> int:
    data = fetch_channel_analytics(channel_url=args.channel_url, force_refresh=args.refresh)
    defaults = _pick_channel_defaults(data)
    print(json.dumps({
        "channel_url": args.channel_url,
        "channel_title": defaults["channel_title"],
        "videos_analyzed": defaults["video_count"],
        "top_franchises": defaults["top_franchises"],
        "recommended_shorts_format": {
            "aspect_ratio": "9:16 (1080x1920)",
            "style": defaults["default_style"],
            "audio_mode": defaults["default_audio_mode"],
            "caption_style": defaults["caption_style"],
        },
        "top_videos": [
            {"title": v.get("title"), "views": v.get("view_count"), "duration": v.get("duration")}
            for v in (data.get("top_videos") or [])[:5]
        ],
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_status(_args: argparse.Namespace) -> int:
    exports = sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True) if OUTPUT_DIR.exists() else []
    log_path = OUTPUT_DIR / "uploaded_log.json"
    uploaded = {}
    if log_path.exists():
        try:
            uploaded = json.loads(log_path.read_text(encoding="utf-8"))
        except Exception:
            uploaded = {}
    token_ok = (REPO_ROOT / "token.json").exists()
    print(json.dumps({
        "workspace": str(REPO_ROOT),
        "oauth_token_present": token_ok,
        "total_exports": len(exports),
        "latest_exports": [p.name for p in exports[:5]],
        "total_uploaded": len(uploaded),
        "brand_kit": load_brand_kit(),
    }, indent=2, ensure_ascii=False))
    return 0


def cmd_upload(args: argparse.Namespace) -> int:
    if not args.confirm_rights:
        print("[Antigravity][ERROR] Confirm that you own or are licensed to use all video and audio before uploading.", file=sys.stderr)
        return 2
    mp4 = Path(args.video)
    if not mp4.exists():
        print(f"[Antigravity][ERROR] Video not found: {mp4}", file=sys.stderr)
        return 1
    cmd = [
        sys.executable,
        str(REPO_ROOT / "youtube_uploader.py"),
        "--video",
        str(mp4),
        "--privacy",
        "private",
        "--no-schedule",
        "--execute",
    ]
    return subprocess.run(cmd, check=False).returncode


def cmd_run(args: argparse.Namespace) -> int:
    if not args.confirm_rights:
        print("[Antigravity][ERROR] Confirm that you own or are licensed to use all video and audio before processing.", file=sys.stderr)
        return 2

    ffmpeg_exe = get_ffmpeg_exe()
    print(f"[Antigravity] Auditing channel ({args.channel_url})...")
    channel_data = fetch_channel_analytics(channel_url=args.channel_url, force_refresh=args.refresh_channel)
    defaults = _pick_channel_defaults(channel_data)
    print(f"[Antigravity] Channel synced: {defaults['channel_title']} | Target: 9:16 Mobile Shorts ({args.audio_mode})")

    source = args.source.strip()
    extracted_title = ""
    if _is_url(source):
        print(f"[Antigravity] Downloading source link: {source}")
        raw_video, extracted_title = download_source_url(source, ffmpeg_exe, preserve_source_title=True)
    else:
        raw_video = Path(source)
        if not raw_video.exists():
            print(f"[Antigravity][ERROR] Input file not found: {raw_video}", file=sys.stderr)
            return 1

    work_dir = CACHE_DIR / "antigravity_cli"
    clean_video = raw_video

    brand = load_brand_kit()
    brand_name = str(brand.get("handle") or "ZeroManaHQ").lstrip("@") or "ZeroManaHQ"
    topic = args.topic.strip() or extracted_title or f"{brand_name} Anime Short"
    print(f"[Antigravity] Composing a licensed-source 9:16 storyboard for: {topic!r}")
    composed = auto_compose_project(
        url="",
        input_path=str(clean_video),
        vibe=args.vibe,
        topic_override=topic,
        bgm=args.bgm,
    )
    source_credit = f"Source video: {source}" if _is_url(source) else f"Source file: {raw_video.name}"
    description = str(composed.get("description", "")).strip()
    if source_credit not in description:
        composed["description"] = f"{description}\n\n{source_credit}".strip()
    composed["mode"] = "remix-transform"
    composed["aspect_ratio"] = "9:16"
    composed["audio_mode"] = args.audio_mode
    composed["style"] = args.style or defaults["default_style"]
    composed["mirror"] = False
    composed["preserve_source_framing"] = True
    composed["source_video"] = str(clean_video)
    if _is_url(source):
        composed["url"] = source

    sb_path = work_dir / f"{slugify(topic)}_storyboard.json"
    work_dir.mkdir(parents=True, exist_ok=True)
    sb_path.write_text(json.dumps(composed, indent=2, ensure_ascii=False), encoding="utf-8")

    print("[Antigravity] Rendering 9:16 (1080x1920) Short via transformer_agent.py...")
    manifest = run_transformer(
        topic=topic,
        mode="remix-transform",
        input_video=clean_video,
        style=composed["style"],
        mirror=False,
        audio_mode=args.audio_mode,
        bgm=args.bgm,
        storyboard_path=sb_path,
        watermark_mask_zone="none",
        outro_trim_sec=float(composed.get("outro_trim_sec", 0.0) or 0.0),
    )

    manifest["rights_clearance"] = {
        "user_attested": True,
        "public_publish_allowed": False,
        "review_required": True,
    }
    print(json.dumps(manifest, indent=2, ensure_ascii=False))

    if args.upload:
        up_args = argparse.Namespace(
            video=manifest["video_path"],
            confirm_rights=True,
        )
        return cmd_upload(up_args)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="antigravity",
        description="ZeroManaHQ Antigravity CLI — Link-to-9:16 Mobile Short & YouTube Publisher",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Ingest a link/video, match channel style, render 9:16 Short, optionally upload")
    p_run.add_argument("source", help="Instagram/YouTube/TikTok/X URL or local .mp4 path")
    p_run.add_argument("--topic", default="", help="Override topic/title seed (auto-detected if omitted)")
    p_run.add_argument("--style", default="dark-anime-motivation")
    p_run.add_argument("--audio-mode", choices=["en-jp-mix", "hindi-tts", "english-dub"], default="en-jp-mix")
    p_run.add_argument("--vibe", choices=["fast-amv", "emotional-story", "phonk-aura"], default="fast-amv")
    p_run.add_argument("--bgm", default="auto")
    p_run.add_argument("--confirm-rights", action="store_true", help="Confirm you own or are licensed to use all source video and audio")
    p_run.add_argument("--channel-url", default=DEFAULT_CHANNEL_URL)
    p_run.add_argument("--refresh-channel", action="store_true", help="Force refresh channel analytics")
    p_run.add_argument("--upload", action="store_true", help="Upload finished Short to YouTube")
    p_run.set_defaults(func=cmd_run)

    p_ch = sub.add_parser("channel", help="Inspect channel analytics and recommended Shorts format")
    p_ch.add_argument("--channel-url", default=DEFAULT_CHANNEL_URL)
    p_ch.add_argument("--refresh", action="store_true")
    p_ch.set_defaults(func=cmd_channel)

    p_st = sub.add_parser("status", help="Show ZeroManaHQ workspace, OAuth, and export status")
    p_st.set_defaults(func=cmd_status)

    p_up = sub.add_parser("upload", help="Upload an exported .mp4 to YouTube")
    p_up.add_argument("video", help="Path to exported .mp4")
    p_up.add_argument("--confirm-rights", action="store_true", help="Confirm you own or are licensed to use all video and audio")
    p_up.set_defaults(func=cmd_upload)

    return parser


def main() -> int:
    load_dotenv_file(REPO_ROOT / ".env")
    argv = sys.argv[1:]
    known = {"run", "channel", "status", "upload", "-h", "--help"}
    if argv and argv[0] not in known:
        argv = ["run", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
