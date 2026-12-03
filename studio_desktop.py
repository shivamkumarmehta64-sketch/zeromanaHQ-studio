"""ZeroManaHQ AI YT Studio — Desktop Application (FastAPI + WebView2).

Unifies YouTube Studio channel analytics, Anime Trending Radar, AI Video Study,
Multi-Track Shorts & 16:9 Video Editor, Copyright Guard, and Private-Staged Uploads
inside a native Windows desktop window (via pywebview / Edge WebView2).
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import json
import multiprocessing
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any, Callable

import uvicorn

# Ensure pythonw.exe (windowless launch) never fails on print/uvicorn stream checks
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app_paths import IS_FROZEN, build_worker_cmd, resolve_style_asset, resolve_ui_dir, seed_workspace_assets
from copyright_guard import audit_exported_video, audit_project_safety, check_youtube_upload_status
from daily_copilot import build_daily_copilot, build_publish_calendar, toggle_copilot_task
from google_auth import get_oauth_scope_status, has_oauth_config, load_dotenv_file, update_dotenv_keys
from hermes_agent import CACHE_DIR, LATEST_MANIFEST, OUTPUT_DIR, REPO_ROOT, WATERMARK_PATH, WORK_ROOT, get_ffmpeg_exe, supports_nvenc
from job_manager import JobManager, get_system_health
from project_manager import (
    PROXIES_DIR,
    delete_project,
    ensure_source_proxy,
    inspect_or_clean_cache,
    list_projects,
    load_project,
    save_project,
)
from studio_mcp import get_mcp_client_config, handle_mcp_message, run_stdio_server
from yt_studio_ai import (
    compute_trend_opportunities,
    generate_ai_thumbnail,
    generate_channel_growth_coach,
    generate_seo_pack,
)
from yt_studio_control import (
    add_to_playlist,
    create_playlist,
    fetch_studio_analytics,
    generate_ai_reply_drafts,
    list_my_channel_videos,
    list_my_playlists,
    list_video_comments,
    moderate_comment,
    post_comment_reply,
    set_live_thumbnail,
    update_live_video,
    upload_video_captions,
)
from media_pipeline import (
    ASPECT_PRESETS,
    BGM_DIR,
    CAPTION_PRESETS,
    EFFECT_PRESETS,
    FILTER_PRESETS,
    STICKER_PRESETS,
    TRANSITION_PRESETS,
    analyze_bgm_beats_and_waveform,
    clean_and_convert_voiceover,
    detect_audio_silences,
    detach_audio_from_video,
    list_bgm_tracks,
    load_brand_kit,
    remove_silences_from_audio,
    resolve_bgm_path,
    save_brand_kit,
    transcribe_english_ass,
)
from yt_research_engine import (
    AUTO_COMPOSE_VIBES,
    DEFAULT_CHANNEL_URL,
    auto_compose_project,
    fetch_anime_trends,
    fetch_channel_analytics,
    study_source_video,
)

seed_workspace_assets(REPO_ROOT)
UI_DIR = resolve_ui_dir(REPO_ROOT)
SOURCE_DIR = REPO_ROOT / "RAW footage"
DOWNLOADS_DIR = CACHE_DIR / "downloads"
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"
LOGO_PATH = resolve_style_asset("zeromanahq_custom_logo.png", REPO_ROOT)
ICO_PATH = resolve_style_asset("zeromanahq_logo.ico", REPO_ROOT)
ENV_PATH = REPO_ROOT / ".env"
OPEN_FILE_ON_LAUNCH: str = ""

ALLOWED_ENV_KEYS = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "OMNIROUTE_API_KEY",
    "OMNIROUTE_BASE_URL",
    "OMNIROUTE_MODEL",
    "HF_TOKEN",
    "CF_ACCOUNT_ID",
    "CF_API_TOKEN",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REFRESH_TOKEN",
    "GOOGLE_STUDIO_REFRESH_TOKEN",
    "GOOGLE_DRIVE_FOLDER_ID",
    "YTDLP_COOKIES_BROWSER",
)

JOB_MANAGER = JobManager()

app = FastAPI(title="ZeroManaHQ AI YT Studio")
if UI_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")


class StudyRequest(BaseModel):
    url: str = ""
    input_path: str = ""
    topic: str = ""
    style: str = "dark-anime-motivation"


class RenderRequest(BaseModel):
    topic: str = "Asta Nobody to Everything Motivation in Hindi"
    mode: str = "remix-transform"
    style: str = "dark-anime-motivation"
    audio_mode: str = "hindi-tts"
    bgm: str = "auto"
    voice: str = "hi-IN-MadhurNeural"
    mirror: bool = False
    url: str = ""
    source_video: str = ""
    watermark_mask_zone: str = "none"
    outro_trim_sec: float = 0.0
    use_storyboard: bool = False
    aspect_ratio: str = "9:16"
    filter_preset: str = "studio"
    adjust: dict[str, Any] | None = None
    effect: str = "none"
    transition: str = "none"
    transition_duration: float = 0.25
    caption_style: str = "crimson-impact"
    caption_position: str = "auto"
    font_scale: float = 1.0
    sticker_badge: str = "none"
    audio_cleanup: bool = False
    voice_volume: float = 1.0
    bgm_volume: float = 0.22
    bgm_ducking: bool = True
    bgm_fade_out: float = 1.2
    bgm_fade_in: float = 0.0
    custom_voiceover_path: str = ""
    export_fps: int = 30
    export_quality: str = "1080p"


class UploadRequest(BaseModel):
    filename: str = ""
    privacy: str = "private"
    publish_at: str = ""
    force: bool = False


class ProjectSaveRequest(BaseModel):
    project_id: str = ""
    storyboard: dict[str, Any]


class ProjectIdRequest(BaseModel):
    project_id: str


class ProxyMediaRequest(BaseModel):
    input_path: str
    max_seconds: int = 240


class SeoGenerateRequest(BaseModel):
    topic: str = ""
    mode: str = "remix-transform"
    script_summary: str = ""
    related_video_url: str = ""
    segments: list[dict[str, Any]] = []


class ThumbnailGenRequest(BaseModel):
    headline: str = ""
    badge: str = "HINDI"
    source_video: str = ""
    ai_prompt: str = ""
    accent_color: str = "#FF2D38"
    variant: str = "A"
    export_name: str = ""


class ExportMetadataRequest(BaseModel):
    filename: str
    title: str = ""
    description: str = ""
    tags: list[str] = []
    scheduled_at: str = ""
    related_video_url: str = ""
    thumbnail_path: str = ""


class AuditRequest(BaseModel):
    filename: str = ""
    mode: str = "remix-transform"
    audio_mode: str = "hindi-tts"
    mirror: bool = False
    bgm: str = "auto"
    watermark_mask_zone: str = "none"
    segments: list[dict[str, Any]] = []
    has_source_url: bool = False
    filter_preset: str = "studio"
    transition: str = "none"
    aspect_ratio: str = "9:16"
    title: str = ""


class VoiceoverUploadRequest(BaseModel):
    audio_b64: str
    ext: str = "webm"
    audio_cleanup: bool = True


class AutoCaptionRequest(BaseModel):
    url: str = ""
    input_path: str = ""
    caption_style: str = "yt-clean"
    caption_position: str = "bottom"


class AutoComposeRequest(BaseModel):
    url: str = ""
    input_path: str = ""
    vibe: str = "fast-amv"
    topic: str = ""
    bgm: str = "auto"


class DetachAudioRequest(BaseModel):
    input_path: str = ""
    audio_cleanup: bool = True


class SilenceRemovalRequest(BaseModel):
    target: str = "voiceover"
    input_path: str = ""
    noise_db: float = -34.0
    min_silence_sec: float = 0.45
    audio_cleanup: bool = True


class MediaImportRequest(BaseModel):
    filename: str
    data_b64: str
    target: str = "raw"


class LiveVideoUpdateRequest(BaseModel):
    video_id: str
    title: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    category_id: str | None = None
    privacy_status: str | None = None
    publish_at: str | None = None
    made_for_kids: bool | None = None


class LiveVideoThumbRequest(BaseModel):
    video_id: str
    image_path: str = ""


class LiveVideoCaptionsRequest(BaseModel):
    video_id: str
    caption_path: str = ""
    language: str = "en"
    name: str = "ZeroManaHQ Captions"


class CommentReplyRequest(BaseModel):
    parent_comment_id: str
    text: str


class CommentModerateRequest(BaseModel):
    comment_id: str
    status: str = "heldForReview"


class CommentAiDraftsRequest(BaseModel):
    comments: list[dict[str, Any]]
    video_title: str = ""
    tone: str = "hinglish"


class PlaylistCreateRequest(BaseModel):
    title: str
    description: str = ""
    privacy: str = "public"


class PlaylistAddRequest(BaseModel):
    playlist_id: str
    video_id: str


class CopilotToggleRequest(BaseModel):
    task_id: str
    done: bool | None = None


def _get_env_status() -> dict[str, Any]:
    load_dotenv_file(ENV_PATH)
    return {
        "GEMINI_API_KEY": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "CF_AI": bool(os.environ.get("CF_ACCOUNT_ID", "").strip() and os.environ.get("CF_API_TOKEN", "").strip()),
        "GOOGLE_OAUTH": has_oauth_config(),
        "OAUTH_SCOPES": get_oauth_scope_status(),
        "NVENC": supports_nvenc(get_ffmpeg_exe()),
        "HYPERFRAMES": bool(shutil.which("hyperframes")),
        "BGM": bool(list_bgm_tracks()),
        "COOKIES_BROWSER": os.environ.get("YTDLP_COOKIES_BROWSER", "").strip(),
        "GEMINI_MODEL": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
    }


def _list_exports() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not OUTPUT_DIR.exists():
        return items
    uploaded_log: dict[str, Any] = {}
    up_path = OUTPUT_DIR / "uploaded_log.json"
    if up_path.exists():
        try:
            uploaded_log = json.loads(up_path.read_text(encoding="utf-8"))
        except Exception:
            uploaded_log = {}

    for mp4 in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        meta_p = mp4.with_suffix(".json")
        thumb_p = OUTPUT_DIR / f"{mp4.stem}_thumb.jpg"
        meta: dict[str, Any] = {}
        if meta_p.exists():
            try:
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        exp_mode = str(meta.get("mode", "remix-transform"))
        exp_aspect = str(meta.get("aspect_ratio", "16:9" if exp_mode == "longform-recap" else "9:16"))
        safety = audit_project_safety(
            mode=exp_mode,
            audio_mode=str(meta.get("audio_mode", "hindi-tts")),
            mirror=bool(meta.get("mirror", False)),
            bgm=str(meta.get("bgm", "auto")),
            watermark_mask_zone=str(meta.get("watermark_mask_zone", "none")),
            segments=meta.get("segments"),
            qc=meta.get("qc"),
            filter_preset=str(meta.get("filter_preset", "studio")),
            transition=str(meta.get("transition", "none")),
            aspect_ratio=exp_aspect,
            title=str(meta.get("title", mp4.stem)),
        )
        items.append({
            "name": mp4.name,
            "title": meta.get("title", mp4.stem),
            "description": meta.get("description", ""),
            "tags": meta.get("tags", []),
            "scheduled_at": meta.get("scheduled_at", ""),
            "related_video_url": meta.get("related_video_url", ""),
            "thumbnail_path": meta.get("custom_thumb_path") or meta.get("thumbnail_path") or "",
            "mode": meta.get("mode", "short"),
            "audio_mode": meta.get("audio_mode", "hindi-tts"),
            "aspect_ratio": meta.get("aspect_ratio", "16:9" if meta.get("mode") == "longform-recap" else "9:16"),
            "filter_preset": meta.get("filter_preset", "studio"),
            "transition": meta.get("transition", "none"),
            "caption_style": meta.get("caption_style", "crimson-impact"),
            "size_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
            "has_thumb": thumb_p.exists() or bool(meta.get("custom_thumb_path") or meta.get("thumbnail_path")),
            "thumb_url": (
                f"/media/thumb/{Path(str(meta.get('custom_thumb_path') or meta.get('thumbnail_path'))).name}"
                if (meta.get("custom_thumb_path") or meta.get("thumbnail_path")) and Path(str(meta.get("custom_thumb_path") or meta.get("thumbnail_path"))).exists()
                else (f"/media/thumb/{thumb_p.name}" if thumb_p.exists() else "")
            ),
            "video_url": f"/media/export/{mp4.name}",
            "qc": meta.get("qc") or {},
            "safety": safety,
            "youtube_upload": uploaded_log.get(mp4.name),
            "created_at": meta.get("created_at", ""),
        })
    return items


def _list_sources() -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    exts = {".mp4", ".mkv", ".mov", ".webm", ".cbz", ".png", ".jpg", ".jpeg", ".webp"}
    for folder, tag in ((SOURCE_DIR, "RAW"), (DOWNLOADS_DIR, "Downloaded")):
        if not folder.exists():
            continue
        for p in sorted(folder.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
            if p.is_file() and p.suffix.lower() in exts:
                sources.append({
                    "name": f"[{tag}] {p.name}",
                    "filename": p.name,
                    "source_group": tag.lower(),
                    "path": str(p),
                    "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
                    "needs_proxy": p.suffix.lower() in {".mkv", ".avi", ".flv"},
                    "preview_url": f"/media/source/{tag.lower()}/{p.name}" if p.suffix.lower() in {".mp4", ".webm", ".mov"} else "",
                })
            elif p.is_dir():
                sources.append({
                    "name": f"[Manga Folder] {p.name}",
                    "filename": p.name,
                    "source_group": "manga",
                    "path": str(p),
                    "size_mb": 0.0,
                    "needs_proxy": False,
                    "preview_url": "",
                })
    return sources


def _run_background_task(action: str, initial_log: str, worker_fn: Callable[[], tuple[dict[str, Any] | None, str]]) -> str:
    """Queue a sequential Python background task with progress tracking."""
    return JOB_MANAGER.enqueue_task(action, initial_log, worker_fn, label=action)


def _start_subprocess_job(action: str, cmd: list[str]) -> str:
    """Queue a sequential subprocess job with progress parsing & cancellation support."""
    return JOB_MANAGER.enqueue_subprocess(action, cmd, cwd=REPO_ROOT, label=action)


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html_file = UI_DIR / "index.html"
    if not html_file.exists():
        raise HTTPException(status_code=404, detail="desktop_ui/index.html not found")
    return HTMLResponse(html_file.read_text(encoding="utf-8"))


@app.get("/assets/logo.png")
def get_logo() -> FileResponse:
    if not LOGO_PATH.exists():
        raise HTTPException(status_code=404, detail="Logo missing")
    return FileResponse(LOGO_PATH, media_type="image/png")


@app.get("/assets/watermark.png")
def get_watermark() -> FileResponse:
    if not WATERMARK_PATH.exists():
        raise HTTPException(status_code=404, detail="Watermark missing")
    return FileResponse(WATERMARK_PATH, media_type="image/png")


@app.get("/media/export/{filename}")
def serve_export_video(filename: str) -> FileResponse:
    safe = (OUTPUT_DIR / Path(filename).name).resolve()
    if safe.parent != OUTPUT_DIR.resolve() or not safe.exists():
        raise HTTPException(status_code=404, detail="Exported video not found")
    return FileResponse(safe, media_type="video/mp4")


@app.get("/media/thumb/{filename}")
def serve_thumb(filename: str) -> FileResponse:
    safe = (OUTPUT_DIR / Path(filename).name).resolve()
    if safe.parent != OUTPUT_DIR.resolve() or not safe.exists():
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return FileResponse(safe, media_type="image/jpeg")


@app.get("/media/source/{group}/{filename}")
def serve_source_video(group: str, filename: str) -> FileResponse:
    base = SOURCE_DIR if group == "raw" else DOWNLOADS_DIR
    safe = (base / Path(filename).name).resolve()
    if safe.parent != base.resolve() or not safe.exists():
        raise HTTPException(status_code=404, detail="Source video not found")
    return FileResponse(safe)


@app.get("/media/cache/{filename}")
def serve_cache_audio(filename: str) -> FileResponse:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    safe = (WORK_ROOT / Path(filename).name).resolve()
    if safe.parent != WORK_ROOT.resolve() or not safe.exists():
        raise HTTPException(status_code=404, detail="Cached audio not found")
    return FileResponse(safe)


@app.get("/media/proxy/{filename}")
def serve_proxy_video(filename: str) -> FileResponse:
    PROXIES_DIR.mkdir(parents=True, exist_ok=True)
    safe = (PROXIES_DIR / Path(filename).name).resolve()
    if safe.parent != PROXIES_DIR.resolve() or not safe.exists():
        raise HTTPException(status_code=404, detail="Proxy video not found")
    return FileResponse(safe, media_type="video/mp4")


@app.get("/api/bootstrap")
def api_bootstrap() -> dict[str, Any]:
    storyboard = None
    if STORYBOARD_PATH.exists():
        try:
            storyboard = json.loads(STORYBOARD_PATH.read_text(encoding="utf-8"))
        except Exception:
            storyboard = None
    latest = None
    if LATEST_MANIFEST.exists():
        try:
            latest = json.loads(LATEST_MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            latest = None
    job = JOB_MANAGER.snapshot()
    env_status = _get_env_status()
    custom_vo = WORK_ROOT / "custom_voiceover.mp3"
    return {
        "env": env_status,
        "oauth_scopes": env_status["OAUTH_SCOPES"],
        "system": get_system_health(nvenc_ready=env_status["NVENC"]),
        "cache": inspect_or_clean_cache(clean=False),
        "projects": list_projects(),
        "copilot": build_daily_copilot(force_refresh=False),
        "bgm": list_bgm_tracks(),
        "sources": _list_sources(),
        "exports": _list_exports(),
        "storyboard": storyboard,
        "latest": latest,
        "job": job,
        "brand_kit": load_brand_kit(),
        "open_file": OPEN_FILE_ON_LAUNCH,
        "is_frozen": IS_FROZEN,
        "custom_voiceover": {
            "exists": custom_vo.exists(),
            "path": str(custom_vo) if custom_vo.exists() else "",
            "url": "/media/cache/custom_voiceover.mp3" if custom_vo.exists() else "",
        },
        "presets": {
            "aspects": ASPECT_PRESETS,
            "filters": {k: {"label": v["label"], "contrast": v["contrast"], "saturation": v["saturation"], "brightness": v["brightness"], "vignette": v["vignette"]} for k, v in FILTER_PRESETS.items()},
            "effects": EFFECT_PRESETS,
            "transitions": TRANSITION_PRESETS,
            "captions": {k: {"label": v["label"], "default_pos": v["default_pos"]} for k, v in CAPTION_PRESETS.items()},
            "stickers": {k: {"label": v["label"], "text": v["text"]} for k, v in STICKER_PRESETS.items()},
            "auto_compose_vibes": [{"id": k, "label": v["label"]} for k, v in AUTO_COMPOSE_VIBES.items()],
        },
    }


@app.get("/api/brand-kit")
def api_get_brand_kit() -> dict[str, Any]:
    return load_brand_kit()


@app.post("/api/brand-kit")
def api_save_brand_kit(payload: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "brand_kit": save_brand_kit(payload)}


@app.post("/api/auto-compose")
def api_auto_compose(req: AutoComposeRequest) -> dict[str, Any]:
    def _worker() -> tuple[dict[str, Any] | None, str]:
        data = auto_compose_project(
            url=req.url,
            input_path=req.input_path,
            vibe=req.vibe,
            topic_override=req.topic,
            bgm=req.bgm,
        )
        STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
        STORYBOARD_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return (
            data,
            f"[Auto Compose] Built {len(data.get('segments', []))}-clip '{req.vibe}' timeline for '{data.get('topic', '')}'\n",
        )

    _run_background_task(
        "autocompose",
        f"[Auto Compose] Generating Clipchamp beat-synced timeline ({req.vibe})...\n",
        _worker,
    )
    return {"ok": True, "action": "autocompose"}


@app.post("/api/audio/detach")
def api_detach_audio(req: DetachAudioRequest) -> dict[str, Any]:
    src = Path(req.input_path.strip()) if req.input_path.strip() else None
    if src is None or not src.exists():
        raise HTTPException(status_code=400, detail="Select a local video file to detach audio from.")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    out_mp3 = WORK_ROOT / "custom_voiceover.mp3"
    try:
        dur = detach_audio_from_video(src, out_mp3, get_ffmpeg_exe(), audio_cleanup=req.audio_cleanup)
        return {
            "ok": True,
            "path": str(out_mp3),
            "url": f"/media/cache/custom_voiceover.mp3?t={int(out_mp3.stat().st_mtime)}",
            "duration": dur,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Detach audio failed: {exc}") from exc


@app.post("/api/audio/remove-silences")
def api_remove_silences(req: SilenceRemovalRequest) -> dict[str, Any]:
    ffmpeg_exe = get_ffmpeg_exe()
    if req.target == "source":
        src = Path(req.input_path.strip()) if req.input_path.strip() else None
        if src is None or not src.exists():
            raise HTTPException(status_code=400, detail="Select a local video file to scan silences.")
        scan = detect_audio_silences(src, ffmpeg_exe, noise_db=req.noise_db, min_silence_sec=req.min_silence_sec)
        return {"ok": True, "mode": "scan", **scan}

    vo_path = WORK_ROOT / "custom_voiceover.mp3"
    if not vo_path.exists():
        raise HTTPException(status_code=400, detail="Record, import, or detach a voiceover first to remove silences.")
    scan = detect_audio_silences(vo_path, ffmpeg_exe, noise_db=req.noise_db, min_silence_sec=req.min_silence_sec)
    res = remove_silences_from_audio(
        vo_path,
        vo_path,
        ffmpeg_exe,
        noise_db=req.noise_db,
        min_silence_sec=req.min_silence_sec,
        audio_cleanup=req.audio_cleanup,
    )
    return {
        "ok": True,
        "mode": "trimmed",
        "silences": scan["silences"],
        **res,
        "path": str(vo_path),
        "url": f"/media/cache/custom_voiceover.mp3?t={int(vo_path.stat().st_mtime)}",
    }


@app.post("/api/media/import")
def api_import_media(req: MediaImportRequest) -> dict[str, Any]:
    try:
        raw_b64 = req.data_b64.split(",")[-1].strip()
        payload_bytes = base64.b64decode(raw_b64)
        if not payload_bytes:
            raise HTTPException(status_code=400, detail="Empty file data")
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(req.filename).name)
        if not safe_name:
            raise HTTPException(status_code=400, detail="Invalid filename")
        dest_dir = BGM_DIR if req.target == "bgm" else SOURCE_DIR
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / safe_name
        dest_path.write_bytes(payload_bytes)
        return {"ok": True, "name": safe_name, "path": str(dest_path), "target": req.target}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Media import failed: {exc}") from exc


@app.get("/api/bgm/analyze")
def api_bgm_analyze(bgm: str = "auto") -> dict[str, Any]:
    try:
        ffmpeg_exe = get_ffmpeg_exe()
        bgm_path = resolve_bgm_path(bgm, ffmpeg_exe)
        return analyze_bgm_beats_and_waveform(bgm_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/voiceover/upload")
def api_voiceover_upload(req: VoiceoverUploadRequest) -> dict[str, Any]:
    try:
        raw_b64 = req.audio_b64.split(",")[-1].strip()
        audio_bytes = base64.b64decode(raw_b64)
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty voiceover payload")
        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        ext = re.sub(r"[^a-zA-Z0-9]", "", req.ext or "webm").lower() or "webm"
        raw_path = WORK_ROOT / f"raw_voiceover.{ext}"
        out_mp3 = WORK_ROOT / "custom_voiceover.mp3"
        raw_path.write_bytes(audio_bytes)
        dur = clean_and_convert_voiceover(raw_path, out_mp3, get_ffmpeg_exe(), audio_cleanup=req.audio_cleanup)
        return {
            "ok": True,
            "path": str(out_mp3),
            "url": f"/media/cache/custom_voiceover.mp3?t={int(out_mp3.stat().st_mtime)}",
            "duration": dur,
            "cleaned": req.audio_cleanup,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Voiceover processing failed: {exc}") from exc


@app.post("/api/captions/auto")
def api_auto_captions(req: AutoCaptionRequest) -> dict[str, Any]:
    def _worker() -> tuple[dict[str, Any] | None, str]:
        from transformer_agent import download_source_url

        ffmpeg_exe = get_ffmpeg_exe()
        src_path = Path(req.input_path) if req.input_path.strip() else None
        if (src_path is None or not src_path.exists()) and req.url.strip():
            src_path, _ = download_source_url(req.url.strip(), ffmpeg_exe)
        if src_path is None or not src_path.exists():
            raise FileNotFoundError("Select a local video or paste a URL before running Auto-Captions.")

        WORK_ROOT.mkdir(parents=True, exist_ok=True)
        out_ass = WORK_ROOT / "auto_captions_preview.ass"
        _, timed, total_dur = transcribe_english_ass(
            src_path,
            out_ass,
            caption_style=req.caption_style,
            caption_position=req.caption_position,
        )
        return (
            {"segments": timed, "duration": total_dur, "source_video": str(src_path)},
            f"[Auto Captions] Transcribed {len(timed)} caption beats ({total_dur:.1f}s) from {src_path.name}\n",
        )

    _run_background_task(
        "captions",
        f"[Auto Captions] Running Faster-Whisper transcription on {req.url or req.input_path}...\n",
        _worker,
    )
    return {"ok": True, "action": "captions"}


@app.get("/api/job")
def api_job() -> dict[str, Any]:
    snap = JOB_MANAGER.snapshot()
    snap["system"] = get_system_health(nvenc_ready=supports_nvenc(get_ffmpeg_exe()))
    return snap


@app.post("/api/job/cancel")
def api_job_cancel() -> dict[str, Any]:
    return JOB_MANAGER.cancel_current()


@app.get("/api/projects")
def api_list_projects() -> dict[str, Any]:
    return {"projects": list_projects()}


@app.post("/api/projects/save")
def api_save_project(req: ProjectSaveRequest) -> dict[str, Any]:
    saved = save_project(req.storyboard, project_id=req.project_id)
    return {"ok": True, **saved, "projects": list_projects()}


@app.post("/api/projects/load")
def api_load_project(req: ProjectIdRequest) -> dict[str, Any]:
    try:
        data = load_project(req.project_id)
        return {"ok": True, "project_id": req.project_id, "storyboard": data}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/projects/delete")
def api_delete_project(req: ProjectIdRequest) -> dict[str, Any]:
    delete_project(req.project_id)
    return {"ok": True, "projects": list_projects()}


@app.post("/api/media/proxy")
def api_media_proxy(req: ProxyMediaRequest) -> dict[str, Any]:
    src = Path(req.input_path.strip()) if req.input_path.strip() else None
    if src is None or not src.exists():
        raise HTTPException(status_code=404, detail="Source video not found")
    try:
        res = ensure_source_proxy(src, ffmpeg_exe=get_ffmpeg_exe(), max_seconds=max(30, min(600, req.max_seconds)))
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Proxy generation failed: {exc}") from exc


@app.post("/api/cache/clean")
def api_cache_clean() -> dict[str, Any]:
    return {"ok": True, **inspect_or_clean_cache(clean=True), "system": get_system_health(nvenc_ready=supports_nvenc(get_ffmpeg_exe()))}


@app.post("/api/studio/seo")
def api_studio_seo(req: SeoGenerateRequest) -> dict[str, Any]:
    try:
        return generate_seo_pack(
            topic=req.topic,
            mode=req.mode,
            script_summary=req.script_summary,
            related_video_url=req.related_video_url,
            segments=req.segments,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"SEO generation failed: {exc}") from exc


@app.post("/api/studio/thumbnail")
def api_studio_thumbnail(req: ThumbnailGenRequest) -> dict[str, Any]:
    try:
        out_name = Path(req.export_name).stem if req.export_name.strip() else req.headline
        res = generate_ai_thumbnail(
            headline=req.headline,
            badge=req.badge,
            source_video=req.source_video,
            ai_prompt=req.ai_prompt,
            accent_color=req.accent_color,
            variant=req.variant,
            out_name=out_name,
        )
        if req.export_name.strip():
            mp4 = (OUTPUT_DIR / Path(req.export_name).name).resolve()
            meta_p = mp4.with_suffix(".json")
            if mp4.parent == OUTPUT_DIR.resolve() and meta_p.exists():
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                meta["custom_thumb_path"] = res["path"]
                meta["thumbnail_path"] = res["path"]
                meta_p.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
        return res
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Thumbnail generation failed: {exc}") from exc


@app.get("/api/studio/coach")
def api_studio_coach(url: str = DEFAULT_CHANNEL_URL, refresh: bool = False) -> dict[str, Any]:
    try:
        ch = fetch_channel_analytics(channel_url=url, force_refresh=refresh)
        return generate_channel_growth_coach(ch, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Channel Coach failed: {exc}") from exc


@app.get("/api/studio/videos")
def api_studio_videos(limit: int = 30) -> dict[str, Any]:
    return list_my_channel_videos(max_results=limit)


@app.post("/api/studio/video/update")
def api_studio_video_update(req: LiveVideoUpdateRequest) -> dict[str, Any]:
    return update_live_video(
        video_id=req.video_id,
        title=req.title,
        description=req.description,
        tags=req.tags,
        category_id=req.category_id,
        privacy_status=req.privacy_status,
        publish_at=req.publish_at,
        made_for_kids=req.made_for_kids,
    )


@app.post("/api/studio/video/thumbnail")
def api_studio_video_thumb(req: LiveVideoThumbRequest) -> dict[str, Any]:
    img = Path(req.image_path.strip()) if req.image_path.strip() else None
    if img is None or not img.exists():
        thumbs = sorted(OUTPUT_DIR.glob("*_thumb.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
        img = thumbs[0] if thumbs else None
    if img is None or not img.exists():
        raise HTTPException(status_code=404, detail="No thumbnail image available. Generate one in Thumbnail A/B Studio first.")
    return set_live_thumbnail(req.video_id, img)


@app.post("/api/studio/video/captions")
def api_studio_video_captions(req: LiveVideoCaptionsRequest) -> dict[str, Any]:
    cap = Path(req.caption_path.strip()) if req.caption_path.strip() else (WORK_ROOT / "auto_captions_preview.ass")
    if not cap.exists() and (WORK_ROOT / "captions.ass").exists():
        cap = WORK_ROOT / "captions.ass"
    if not cap.exists():
        raise HTTPException(status_code=404, detail="No .ass/.srt subtitle file found. Run Captions in Editor first.")
    return upload_video_captions(req.video_id, cap, language=req.language, name=req.name)


@app.get("/api/studio/comments")
def api_studio_comments(video_id: str = "", limit: int = 25) -> dict[str, Any]:
    return list_video_comments(video_id=video_id, max_results=limit)


@app.post("/api/studio/comments/ai-drafts")
def api_studio_comment_drafts(req: CommentAiDraftsRequest) -> dict[str, Any]:
    drafts = generate_ai_reply_drafts(req.comments, video_title=req.video_title, tone=req.tone)
    return {"ok": True, "drafts": drafts}


@app.post("/api/studio/comments/reply")
def api_studio_comment_reply(req: CommentReplyRequest) -> dict[str, Any]:
    return post_comment_reply(req.parent_comment_id, req.text)


@app.post("/api/studio/comments/moderate")
def api_studio_comment_moderate(req: CommentModerateRequest) -> dict[str, Any]:
    return moderate_comment(req.comment_id, req.status)


@app.get("/api/studio/playlists")
def api_studio_playlists() -> dict[str, Any]:
    return list_my_playlists()


@app.post("/api/studio/playlists/create")
def api_studio_playlists_create(req: PlaylistCreateRequest) -> dict[str, Any]:
    return create_playlist(req.title, description=req.description, privacy=req.privacy)


@app.post("/api/studio/playlists/add")
def api_studio_playlists_add(req: PlaylistAddRequest) -> dict[str, Any]:
    return add_to_playlist(req.playlist_id, req.video_id)


@app.get("/api/studio/analytics")
def api_studio_analytics(days: int = 28, refresh: bool = False) -> dict[str, Any]:
    return fetch_studio_analytics(days=days, force_refresh=refresh)


@app.get("/api/copilot/daily")
def api_copilot_daily(refresh: bool = False) -> dict[str, Any]:
    return build_daily_copilot(force_refresh=refresh)


@app.post("/api/copilot/toggle")
def api_copilot_toggle(req: CopilotToggleRequest) -> dict[str, Any]:
    return toggle_copilot_task(req.task_id, req.done)


@app.get("/api/copilot/calendar")
def api_copilot_calendar(days: int = 7) -> dict[str, Any]:
    return build_publish_calendar(days=days)


class CopilotChatRequest(BaseModel):
    message: str
    history: list[dict[str, str]] = []
    editor_context: dict[str, Any] = {}


class CopilotExecuteRequest(BaseModel):
    tool: str
    args: dict[str, Any] = {}
    confirmed: bool = False


def _execute_whitelisted_tool(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute a validated, sandboxed Studio tool without raw shell access."""
    if tool == "set_editor_state":
        return {"ok": True, "ui_action": {"type": "set_editor_state", "args": args}}
    if tool == "run_critic_audit":
        from critic_agent import run_critic_feedback_cycle

        rep = run_critic_feedback_cycle(use_cloud_reflection=False)
        return {
            "ok": True,
            "data": {
                "avg_viral_score": rep["avg_viral_score"],
                "exports_audited": rep["exports_audited"],
                "top_issues": rep["top_issues"],
                "troubles": rep["troubles"],
                "learned_rules": rep["learned_rules"],
            },
        }
    if tool == "clean_cache":
        return {"ok": True, **inspect_or_clean_cache(clean=True)}
    if tool == "learn_style_from_urls":
        from style_analyzer import learn_style_from_urls

        urls = [str(u) for u in (args.get("urls") or [])]
        jid = JOB_MANAGER.enqueue_task(
            "learn_style",
            f"[Copilot] Learning editing style from {len(urls)} reference URL(s)...\n",
            lambda: (learn_style_from_urls(urls), "[Copilot] Updated STYLE refrence/style_profile.json.\n"),
            label="Learn Style from Reference Links",
        )
        return {"ok": True, "queued_job_id": jid, "message": f"Queued style learning for {len(urls)} URL(s)"}
    if tool == "delete_project":
        pid = str(args.get("project_id") or "").strip()
        if not pid:
            return {"ok": False, "error": "Missing project_id"}
        delete_project(pid)
        return {"ok": True, "deleted": pid}
    if tool == "auto_captions":
        src = str(args.get("input_path") or "").strip()
        if not src:
            candidates = sorted(SOURCE_DIR.glob("*.*")) if SOURCE_DIR.exists() else []
            vids = [p for p in candidates if p.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm"}]
            src = str(vids[0]) if vids else ""
        if not src or not Path(src).exists():
            return {"ok": False, "error": "Import or select a source video first."}
        src_path = Path(src).resolve()
        if REPO_ROOT.resolve() not in src_path.parents:
            return {"ok": False, "error": "Path outside workspace is blocked."}
        out_ass = CACHE_DIR / f"{src_path.stem}_copilot.ass"

        def _cap_task() -> tuple[dict[str, Any], str]:
            ass_p, timed, dur = transcribe_english_ass(src_path, out_ass)
            return {"ass_path": str(ass_p), "segments": timed, "duration": dur}, f"[Copilot] Generated {len(timed)} caption beats.\n"

        jid = JOB_MANAGER.enqueue_task("captions", f"[Copilot] Auto-captions for {src_path.name}\n", _cap_task, label="Copilot Auto-Captions")
        return {"ok": True, "queued_job_id": jid, "message": f"Queued Auto-Captions for {src_path.name}"}

    mcp_res = handle_mcp_message({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": args},
    })
    content = ((mcp_res or {}).get("result") or {}).get("content") or []
    if content and isinstance(content[0], dict) and "text" in content[0]:
        try:
            return {"ok": True, "data": json.loads(content[0]["text"])}
        except Exception:
            return {"ok": True, "text": content[0]["text"]}
    return {"ok": True, "raw": mcp_res}


@app.post("/api/copilot/chat")
def api_copilot_chat(req: CopilotChatRequest) -> dict[str, Any]:
    from studio_copilot import CONFIRM_REQUIRED_TOOLS, SAFE_AUTO_TOOLS, plan_copilot_response

    plan = plan_copilot_response(req.message, history=req.history, context=req.editor_context)
    tool_results: list[dict[str, Any]] = []
    pending_confirmations: list[dict[str, Any]] = []
    ui_actions: list[dict[str, Any]] = []

    for act in plan.get("actions") or []:
        tname = act["tool"]
        targs = act.get("args") or {}
        if tname in SAFE_AUTO_TOOLS:
            res = _execute_whitelisted_tool(tname, targs)
            if res.get("ui_action"):
                ui_actions.append(res["ui_action"])
            tool_results.append({"tool": tname, "label": act.get("label", tname), "result": res})
        elif tname in CONFIRM_REQUIRED_TOOLS:
            pending_confirmations.append({
                "tool": tname,
                "args": targs,
                "label": act.get("label", tname),
                "warning": CONFIRM_REQUIRED_TOOLS[tname],
            })

    return {
        "ok": True,
        "reply": plan.get("reply", ""),
        "brain": plan.get("brain", "offline-rules"),
        "tool_results": tool_results,
        "pending_confirmations": pending_confirmations,
        "ui_actions": ui_actions,
    }


@app.post("/api/copilot/execute")
def api_copilot_execute(req: CopilotExecuteRequest) -> dict[str, Any]:
    from studio_copilot import ALLOWED_TOOLS, CONFIRM_REQUIRED_TOOLS

    if req.tool not in ALLOWED_TOOLS:
        raise HTTPException(status_code=403, detail=f"Blocked tool '{req.tool}': not in Studio allowlist.")
    if req.tool in CONFIRM_REQUIRED_TOOLS and not req.confirmed:
        raise HTTPException(status_code=400, detail="Explicit user confirmation required for this action.")
    return _execute_whitelisted_tool(req.tool, req.args)


@app.get("/api/critic/report")
def api_critic_report() -> dict[str, Any]:
    from critic_agent import CRITIC_MEMORY_PATH, run_critic_feedback_cycle

    if CRITIC_MEMORY_PATH.exists():
        try:
            return json.loads(CRITIC_MEMORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return run_critic_feedback_cycle(use_cloud_reflection=False)


@app.post("/api/critic/audit")
def api_critic_audit(refresh: bool = True) -> dict[str, Any]:
    from critic_agent import run_critic_feedback_cycle

    return run_critic_feedback_cycle(use_cloud_reflection=refresh)


@app.get("/api/mcp/config")
def api_mcp_config() -> dict[str, Any]:
    return {
        "ok": True,
        "http_endpoint": "/api/mcp",
        **get_mcp_client_config(),
    }


@app.post("/api/mcp")
def api_mcp_rpc(payload: dict[str, Any]) -> dict[str, Any]:
    resp = handle_mcp_message(payload)
    return resp if resp is not None else {"ok": True}


@app.post("/api/export/metadata")
def api_export_metadata(req: ExportMetadataRequest) -> dict[str, Any]:
    mp4 = (OUTPUT_DIR / Path(req.filename).name).resolve()
    if not req.filename or mp4.parent != OUTPUT_DIR.resolve() or not mp4.exists():
        raise HTTPException(status_code=404, detail="Exported video not found")
    meta_p = mp4.with_suffix(".json")
    meta: dict[str, Any] = {}
    if meta_p.exists():
        try:
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    if req.title.strip():
        meta["title"] = req.title.strip()[:100]
    if req.description.strip():
        meta["description"] = req.description.strip()
    if req.tags:
        meta["tags"] = [str(t).strip() for t in req.tags if str(t).strip()][:25]
    meta["scheduled_at"] = req.scheduled_at.strip()
    meta["related_video_url"] = req.related_video_url.strip()
    if req.thumbnail_path.strip() and Path(req.thumbnail_path.strip()).exists():
        meta["custom_thumb_path"] = req.thumbnail_path.strip()
        meta["thumbnail_path"] = req.thumbnail_path.strip()
    meta_p.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "meta": meta, "exports": _list_exports()}


@app.get("/api/channel")
def api_channel(url: str = DEFAULT_CHANNEL_URL, refresh: bool = False) -> dict[str, Any]:
    try:
        return fetch_channel_analytics(channel_url=url, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/trends")
def api_trends(query: str = "jujutsu kaisen shorts hindi", limit: int = 10, refresh: bool = False) -> dict[str, Any]:
    try:
        data = fetch_anime_trends(query=query, limit=limit, force_refresh=refresh)
        median_views = 25.0
        ch_cache = CACHE_DIR / "channel_analytics.json"
        if ch_cache.exists():
            try:
                median_views = float(json.loads(ch_cache.read_text(encoding="utf-8")).get("median_views") or 25.0)
            except Exception:
                median_views = 25.0
        data["results"] = compute_trend_opportunities(data.get("results") or [], median_views)
        return data
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/study")
def api_study(req: StudyRequest) -> dict[str, Any]:
    def _worker() -> tuple[dict[str, Any] | None, str]:
        data = study_source_video(
            url=req.url,
            input_path=req.input_path,
            topic_override=req.topic,
            style=req.style,
        )
        STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
        STORYBOARD_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        log_msg = (
            f"[AI Study] Done -> Topic: {data['topic']}\n"
            f"[AI Study] Watermark zone: {data['watermark_mask_zone']} | "
            f"Cuts detected: {len(data.get('scene_cuts', []))}\n"
        )
        return data, log_msg

    _run_background_task(
        "study",
        f"[AI Study] Downloading & inspecting source: {req.url or req.input_path}...\n",
        _worker,
    )
    return {"ok": True, "action": "study"}


@app.post("/api/storyboard")
def api_save_storyboard(payload: dict[str, Any]) -> dict[str, Any]:
    STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORYBOARD_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}


@app.post("/api/copyright-audit")
def api_copyright_audit(req: AuditRequest) -> dict[str, Any]:
    if req.filename:
        safe = (OUTPUT_DIR / Path(req.filename).name).resolve()
        if safe.parent != OUTPUT_DIR.resolve() or not safe.exists():
            raise HTTPException(status_code=404, detail="Video not found")
        return audit_exported_video(safe)
    return audit_project_safety(
        mode=req.mode,
        audio_mode=req.audio_mode,
        mirror=req.mirror,
        bgm=req.bgm,
        watermark_mask_zone=req.watermark_mask_zone,
        segments=req.segments,
        has_source_url=req.has_source_url,
        filter_preset=req.filter_preset,
        transition=req.transition,
        aspect_ratio=req.aspect_ratio,
        title=req.title,
    )


@app.post("/api/render")
def api_render(req: RenderRequest) -> dict[str, Any]:
    py = sys.executable
    if req.use_storyboard:
        sb = json.loads(STORYBOARD_PATH.read_text(encoding="utf-8")) if STORYBOARD_PATH.exists() else {}
        sb.update({
            "topic": req.topic,
            "mode": req.mode,
            "style": req.style,
            "audio_mode": req.audio_mode,
            "bgm": req.bgm,
            "mirror": req.mirror,
            "watermark_mask_zone": req.watermark_mask_zone,
            "outro_trim_sec": req.outro_trim_sec,
            "aspect_ratio": req.aspect_ratio,
            "filter_preset": req.filter_preset,
            "adjust": req.adjust,
            "effect": req.effect,
            "transition": req.transition,
            "transition_duration": req.transition_duration,
            "caption_style": req.caption_style,
            "caption_position": req.caption_position,
            "font_scale": req.font_scale,
            "sticker_badge": req.sticker_badge,
            "audio_cleanup": req.audio_cleanup,
            "voice_volume": req.voice_volume,
            "bgm_volume": req.bgm_volume,
            "bgm_ducking": req.bgm_ducking,
            "bgm_fade_out": req.bgm_fade_out,
            "bgm_fade_in": req.bgm_fade_in,
            "custom_voiceover_path": req.custom_voiceover_path,
            "export_fps": req.export_fps,
            "export_quality": req.export_quality,
        })
        if req.source_video:
            sb["source_video"] = req.source_video
        if req.url:
            sb["url"] = req.url
        if req.mode in {"remix-transform", "manga-to-short", "longform-recap"} and not (
            str(sb.get("url", "")).strip() or str(sb.get("source_video", "")).strip()
        ):
            raise HTTPException(status_code=400, detail="Provide an Instagram/YouTube URL or select a local source first.")
        STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
        STORYBOARD_PATH.write_text(json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8")
        cmd = build_worker_cmd("transformer_agent", ["--storyboard", str(STORYBOARD_PATH), "--voice", req.voice])
    else:
        if req.mode in {"remix-transform", "manga-to-short", "longform-recap"} and not (req.url.strip() or req.source_video.strip()):
            raise HTTPException(status_code=400, detail="Provide an Instagram/YouTube URL or select a local source first.")
        worker_args = [
            "--topic",
            req.topic,
            "--mode",
            req.mode,
            "--style",
            req.style,
            "--audio-mode",
            req.audio_mode,
            "--bgm",
            req.bgm,
            "--voice",
            req.voice,
            "--watermark-mask",
            req.watermark_mask_zone,
            "--outro-trim",
            str(req.outro_trim_sec),
        ]
        if req.url.strip():
            worker_args.extend(["--url", req.url.strip()])
        elif req.source_video.strip():
            worker_args.extend(["--input", req.source_video.strip()])
        if req.mirror:
            worker_args.append("--mirror")
        cmd = build_worker_cmd("transformer_agent", worker_args)

    _start_subprocess_job("render", cmd)
    return {"ok": True, "action": "render"}


@app.post("/api/upload/youtube")
def api_upload_youtube(req: UploadRequest) -> dict[str, Any]:
    target = (OUTPUT_DIR / Path(req.filename).name).resolve() if req.filename else None
    if target and (target.parent != OUTPUT_DIR.resolve() or not target.exists()):
        raise HTTPException(status_code=404, detail="Selected video not found")
    if target and not req.force:
        audit = audit_exported_video(target)
        if not audit["publish_recommended"]:
            raise HTTPException(
                status_code=400,
                detail=f"Blocked by Copyright Guard (Score {audit['safety_score']}/100). Confirm override or fix audio/cuts.",
            )
    worker_args = ["--privacy", req.privacy]
    if req.publish_at.strip():
        worker_args.extend(["--publish-at", req.publish_at.strip()])
    if target:
        worker_args.extend(["--video", str(target)])
    _start_subprocess_job("youtube", build_worker_cmd("youtube_uploader", worker_args))
    return {"ok": True, "action": "youtube"}


@app.post("/api/upload/drive")
def api_upload_drive(req: UploadRequest) -> dict[str, Any]:
    target = (OUTPUT_DIR / Path(req.filename).name).resolve() if req.filename else None
    worker_args = ["--video", str(target)] if target and target.exists() else []
    _start_subprocess_job("drive", build_worker_cmd("drive_uploader", worker_args))
    return {"ok": True, "action": "drive"}


@app.get("/api/youtube/check/{video_id}")
def api_youtube_check(video_id: str) -> dict[str, Any]:
    return check_youtube_upload_status(video_id)


@app.post("/api/env")
def api_update_env(updates: dict[str, str]) -> dict[str, Any]:
    filtered = {k: v for k, v in updates.items() if k in ALLOWED_ENV_KEYS and v.strip()}
    update_dotenv_keys(filtered, ENV_PATH)
    return {"ok": True, "env": _get_env_status()}


@app.post("/api/action")
def api_misc_action(payload: dict[str, Any]) -> dict[str, Any]:
    action = str(payload.get("action", "")).strip()
    if action == "open_folder":
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(OUTPUT_DIR))
        return {"ok": True}
    if action == "delete_export":
        name = Path(str(payload.get("filename", ""))).name
        mp4 = (OUTPUT_DIR / name).resolve()
        if not name or mp4.parent != OUTPUT_DIR.resolve() or not mp4.exists():
            raise HTTPException(status_code=404, detail="Video not found")
        for p in (mp4, mp4.with_suffix(".json"), OUTPUT_DIR / f"{mp4.stem}_thumb.jpg"):
            if p.exists():
                p.unlink()
        return {"ok": True}
    if action == "analyze_style":
        _start_subprocess_job("analyze_style", build_worker_cmd("style_analyzer"))
        return {"ok": True}
    if action == "oauth":
        _start_subprocess_job("oauth", build_worker_cmd("setup_oauth", ["--profile", "studio"]))
        return {"ok": True}
    raise HTTPException(status_code=400, detail=f"Unknown action: {action}")


def _dispatch_worker(worker_name: str, worker_args: list[str]) -> int:
    """Execute bundled internal worker modules when running as a frozen Windows .exe."""
    sys.argv = [worker_name, *worker_args]
    if worker_name == "transformer_agent":
        import transformer_agent

        transformer_agent.main()
        return 0
    if worker_name == "style_analyzer":
        import style_analyzer

        print(json.dumps(style_analyzer.analyze_style_references(), indent=2))
        return 0
    if worker_name == "setup_oauth":
        import setup_oauth

        setup_oauth.main()
        return 0
    if worker_name == "youtube_uploader":
        import youtube_uploader

        youtube_uploader.main()
        return 0
    if worker_name == "drive_uploader":
        import drive_uploader

        drive_uploader.main()
        return 0
    if worker_name == "yt_dlp":
        import yt_dlp

        yt_dlp.main(worker_args)
        return 0
    if worker_name == "mcp_server":
        run_stdio_server()
        return 0
    print(f"Unknown worker: {worker_name}", file=sys.stderr)
    return 2


def _find_free_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferred)) != 0:
            return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _launch_server(port: int) -> None:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    server.run()


def main() -> None:
    global OPEN_FILE_ON_LAUNCH
    multiprocessing.freeze_support()

    if len(sys.argv) >= 3 and sys.argv[1] == "--worker":
        sys.exit(_dispatch_worker(sys.argv[2], sys.argv[3:]))
    if "--mcp" in sys.argv[1:]:
        run_stdio_server()
        return

    parser = argparse.ArgumentParser(description="ZeroManaHQ AI YT Studio Desktop App")
    parser.add_argument("file", nargs="?", default="", help="Optional video/manga file to open directly in Editor")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--web", action="store_true", help="Serve in browser instead of native WebView2 window")
    parser.add_argument("--mcp", action="store_true", help="Run as headless stdio MCP server for AI agents")
    args = parser.parse_args()

    if args.file and Path(args.file).exists():
        src_p = Path(args.file).resolve()
        if src_p.parent != SOURCE_DIR.resolve() and src_p.is_file():
            SOURCE_DIR.mkdir(parents=True, exist_ok=True)
            dest_p = SOURCE_DIR / src_p.name
            if not dest_p.exists():
                shutil.copy2(src_p, dest_p)
            OPEN_FILE_ON_LAUNCH = str(dest_p)
        else:
            OPEN_FILE_ON_LAUNCH = str(src_p)

    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ZeroManaHQ.Studio.Desktop")
        except Exception:
            pass

    port = _find_free_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    server_thread = threading.Thread(target=_launch_server, args=(port,), daemon=True)
    server_thread.start()

    if not args.web:
        try:
            import webview

            if sys.platform == "win32" and not os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"):
                os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
                    "--js-flags=--max-old-space-size=512 --renderer-process-limit=2"
                )

            class NativeDesktopBridge:
                """Native Windows bridge exposed to WebView2 via window.pywebview.api."""

                def pick_media_file(self) -> dict[str, Any]:
                    wins = webview.windows
                    if not wins:
                        return {"ok": False, "detail": "No active window"}
                    file_types = (
                        "Media Files (*.mp4;*.mkv;*.mov;*.webm;*.avi;*.mp3;*.wav;*.m4a;*.png;*.jpg;*.jpeg;*.webp;*.cbz)",
                        "All Files (*.*)",
                    )
                    picked = wins[0].create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=file_types)
                    if not picked:
                        return {"ok": False, "cancelled": True}
                    src_p = Path(picked[0]).resolve()
                    if not src_p.exists():
                        return {"ok": False, "detail": "Selected file not found"}
                    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
                    dest_p = SOURCE_DIR / src_p.name
                    if src_p.parent != SOURCE_DIR.resolve() and not dest_p.exists():
                        shutil.copy2(src_p, dest_p)
                    return {"ok": True, "name": dest_p.name, "path": str(dest_p)}

                def open_export_folder(self) -> dict[str, Any]:
                    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
                    if sys.platform == "win32":
                        os.startfile(str(OUTPUT_DIR))
                    return {"ok": True, "path": str(OUTPUT_DIR)}

            webview_profile = CACHE_DIR / "webview_profile"
            webview_profile.mkdir(parents=True, exist_ok=True)
            webview.create_window(
                "ZeroManaHQ Studio",
                url,
                width=1420,
                height=900,
                min_size=(1060, 680),
                background_color="#141418",
                js_api=NativeDesktopBridge(),
            )
            webview.start(
                private_mode=False,
                storage_path=str(webview_profile),
                icon=str(ICO_PATH) if ICO_PATH.exists() else None,
                gui="edgechromium" if sys.platform == "win32" else None,
            )
            return
        except Exception as exc:
            print(f"[Desktop] Native WebView2 fallback to browser ({exc})")

    print(f"ZeroManaHQ AI YT Studio running at {url}")
    webbrowser.open(url)
    server_thread.join()


if __name__ == "__main__":
    main()
