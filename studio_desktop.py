"""ZeroManaHQ AI YT Studio — Desktop Application (FastAPI + WebView2).

Unifies YouTube Studio channel analytics, Anime Trending Radar, AI Video Study,
Multi-Track Shorts & 16:9 Video Editor, Copyright Guard, and Private-Staged Uploads
inside a native Windows desktop window (via pywebview / Edge WebView2).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from copyright_guard import audit_exported_video, audit_project_safety, check_youtube_upload_status
from google_auth import has_oauth_config, load_dotenv_file, update_dotenv_keys
from hermes_agent import CACHE_DIR, LATEST_MANIFEST, OUTPUT_DIR, REPO_ROOT, WATERMARK_PATH, get_ffmpeg_exe, supports_nvenc
from media_pipeline import list_bgm_tracks
from yt_research_engine import DEFAULT_CHANNEL_URL, fetch_anime_trends, fetch_channel_analytics, study_source_video

UI_DIR = REPO_ROOT / "desktop_ui"
SOURCE_DIR = REPO_ROOT / "RAW footage"
DOWNLOADS_DIR = CACHE_DIR / "downloads"
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"
LOGO_PATH = REPO_ROOT / "STYLE refrence" / "zeromanahq_custom_logo.png"
ENV_PATH = REPO_ROOT / ".env"

ALLOWED_ENV_KEYS = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "CF_ACCOUNT_ID",
    "CF_API_TOKEN",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REFRESH_TOKEN",
    "GOOGLE_DRIVE_FOLDER_ID",
    "YTDLP_COOKIES_BROWSER",
)

JOB_LOCK = threading.Lock()
CURRENT_JOB: dict[str, Any] = {
    "running": False,
    "action": "idle",
    "status": "idle",
    "log": "",
    "result": None,
}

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


class UploadRequest(BaseModel):
    filename: str = ""
    privacy: str = "private"
    force: bool = False


class AuditRequest(BaseModel):
    filename: str = ""
    mode: str = "remix-transform"
    audio_mode: str = "hindi-tts"
    mirror: bool = False
    bgm: str = "auto"
    watermark_mask_zone: str = "none"
    segments: list[dict[str, Any]] = []
    has_source_url: bool = False


def _get_env_status() -> dict[str, Any]:
    load_dotenv_file(ENV_PATH)
    return {
        "GEMINI_API_KEY": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "CF_AI": bool(os.environ.get("CF_ACCOUNT_ID", "").strip() and os.environ.get("CF_API_TOKEN", "").strip()),
        "GOOGLE_OAUTH": has_oauth_config(),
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
        safety = audit_project_safety(
            mode=str(meta.get("mode", "remix-transform")),
            audio_mode=str(meta.get("audio_mode", "hindi-tts")),
            mirror=bool(meta.get("mirror", False)),
            bgm=str(meta.get("bgm", "auto")),
            watermark_mask_zone=str(meta.get("watermark_mask_zone", "none")),
            segments=meta.get("segments"),
            qc=meta.get("qc"),
        )
        items.append({
            "name": mp4.name,
            "title": meta.get("title", mp4.stem),
            "mode": meta.get("mode", "short"),
            "audio_mode": meta.get("audio_mode", "hindi-tts"),
            "size_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
            "has_thumb": thumb_p.exists(),
            "thumb_url": f"/media/thumb/{thumb_p.name}" if thumb_p.exists() else "",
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
                    "preview_url": f"/media/source/{tag.lower()}/{p.name}" if p.suffix.lower() in {".mp4", ".webm", ".mov"} else "",
                })
            elif p.is_dir():
                sources.append({
                    "name": f"[Manga Folder] {p.name}",
                    "filename": p.name,
                    "source_group": "manga",
                    "path": str(p),
                    "size_mb": 0.0,
                    "preview_url": "",
                })
    return sources


def _start_subprocess_job(action: str, cmd: list[str]) -> None:
    with JOB_LOCK:
        if CURRENT_JOB["running"]:
            raise HTTPException(status_code=409, detail="Another background job is already running.")
        CURRENT_JOB.update({
            "running": True,
            "action": action,
            "status": "running",
            "log": f"$ {' '.join(cmd)}\n",
            "result": None,
        })

    def _worker() -> None:
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                with JOB_LOCK:
                    CURRENT_JOB["log"] = str(CURRENT_JOB["log"])[-18000:] + line
            rc = proc.wait()
            with JOB_LOCK:
                CURRENT_JOB["running"] = False
                CURRENT_JOB["status"] = "done" if rc == 0 else f"failed (exit {rc})"
        except Exception as exc:
            with JOB_LOCK:
                CURRENT_JOB["running"] = False
                CURRENT_JOB["status"] = f"error: {exc}"

    threading.Thread(target=_worker, daemon=True).start()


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
    with JOB_LOCK:
        job = dict(CURRENT_JOB)
    return {
        "env": _get_env_status(),
        "bgm": list_bgm_tracks(),
        "sources": _list_sources(),
        "exports": _list_exports(),
        "storyboard": storyboard,
        "latest": latest,
        "job": job,
    }


@app.get("/api/job")
def api_job() -> dict[str, Any]:
    with JOB_LOCK:
        return dict(CURRENT_JOB)


@app.get("/api/channel")
def api_channel(url: str = DEFAULT_CHANNEL_URL, refresh: bool = False) -> dict[str, Any]:
    try:
        return fetch_channel_analytics(channel_url=url, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/trends")
def api_trends(query: str = "jujutsu kaisen shorts hindi", limit: int = 10, refresh: bool = False) -> dict[str, Any]:
    try:
        return fetch_anime_trends(query=query, limit=limit, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/study")
def api_study(req: StudyRequest) -> dict[str, Any]:
    with JOB_LOCK:
        if CURRENT_JOB["running"]:
            raise HTTPException(status_code=409, detail="Another job is already running.")
        CURRENT_JOB.update({
            "running": True,
            "action": "study",
            "status": "running",
            "log": f"[AI Study] Downloading & inspecting source: {req.url or req.input_path}...\n",
            "result": None,
        })

    def _worker() -> None:
        try:
            data = study_source_video(
                url=req.url,
                input_path=req.input_path,
                topic_override=req.topic,
                style=req.style,
            )
            STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
            STORYBOARD_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            with JOB_LOCK:
                CURRENT_JOB["running"] = False
                CURRENT_JOB["status"] = "done"
                CURRENT_JOB["result"] = data
                CURRENT_JOB["log"] += (
                    f"[AI Study] Done -> Topic: {data['topic']}\n"
                    f"[AI Study] Watermark zone: {data['watermark_mask_zone']} | "
                    f"Cuts detected: {len(data.get('scene_cuts', []))}\n"
                )
        except Exception as exc:
            with JOB_LOCK:
                CURRENT_JOB["running"] = False
                CURRENT_JOB["status"] = f"error: {exc}"
                CURRENT_JOB["log"] += f"[AI Study] Error: {exc}\n"

    threading.Thread(target=_worker, daemon=True).start()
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
    )


@app.post("/api/render")
def api_render(req: RenderRequest) -> dict[str, Any]:
    py = sys.executable
    if req.use_storyboard and STORYBOARD_PATH.exists():
        sb = json.loads(STORYBOARD_PATH.read_text(encoding="utf-8"))
        sb.update({
            "topic": req.topic,
            "mode": req.mode,
            "style": req.style,
            "audio_mode": req.audio_mode,
            "bgm": req.bgm,
            "mirror": req.mirror,
            "watermark_mask_zone": req.watermark_mask_zone,
            "outro_trim_sec": req.outro_trim_sec,
        })
        if req.source_video:
            sb["source_video"] = req.source_video
        if req.url:
            sb["url"] = req.url
        STORYBOARD_PATH.write_text(json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8")
        cmd = [
            py,
            str(REPO_ROOT / "transformer_agent.py"),
            "--storyboard",
            str(STORYBOARD_PATH),
            "--voice",
            req.voice,
        ]
    else:
        if req.mode in {"remix-transform", "manga-to-short", "longform-recap"} and not (req.url.strip() or req.source_video.strip()):
            raise HTTPException(status_code=400, detail="Provide an Instagram/YouTube URL or select a local source first.")
        cmd = [
            py,
            str(REPO_ROOT / "transformer_agent.py"),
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
            cmd.extend(["--url", req.url.strip()])
        elif req.source_video.strip():
            cmd.extend(["--input", req.source_video.strip()])
        if req.mirror:
            cmd.append("--mirror")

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
    cmd = [sys.executable, str(REPO_ROOT / "youtube_uploader.py"), "--privacy", req.privacy]
    if target:
        cmd.extend(["--video", str(target)])
    _start_subprocess_job("youtube", cmd)
    return {"ok": True, "action": "youtube"}


@app.post("/api/upload/drive")
def api_upload_drive(req: UploadRequest) -> dict[str, Any]:
    target = (OUTPUT_DIR / Path(req.filename).name).resolve() if req.filename else None
    cmd = [sys.executable, str(REPO_ROOT / "drive_uploader.py")]
    if target and target.exists():
        cmd.extend(["--video", str(target)])
    _start_subprocess_job("drive", cmd)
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
        _start_subprocess_job("analyze_style", [sys.executable, str(REPO_ROOT / "style_analyzer.py")])
        return {"ok": True}
    if action == "oauth":
        _start_subprocess_job("oauth", [sys.executable, str(REPO_ROOT / "setup_oauth.py")])
        return {"ok": True}
    raise HTTPException(status_code=400, detail=f"Unknown action: {action}")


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
    parser = argparse.ArgumentParser(description="ZeroManaHQ AI YT Studio Desktop App")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--web", action="store_true", help="Serve in browser instead of native WebView2 window")
    args = parser.parse_args()

    port = _find_free_port(args.port)
    url = f"http://127.0.0.1:{port}/"
    server_thread = threading.Thread(target=_launch_server, args=(port,), daemon=True)
    server_thread.start()

    if not args.web:
        try:
            import webview

            webview.create_window(
                "ZeroManaHQ AI YT Studio",
                url,
                width=1420,
                height=900,
                min_size=(1100, 700),
                background_color="#0f0f12",
            )
            webview.start()
            return
        except Exception as exc:
            print(f"[Desktop] Native WebView2 fallback to browser ({exc})")

    print(f"ZeroManaHQ AI YT Studio running at {url}")
    webbrowser.open(url)
    server_thread.join()


if __name__ == "__main__":
    main()
