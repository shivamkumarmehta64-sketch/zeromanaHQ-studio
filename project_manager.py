"""ZeroManaHQ — Multi-Project Manager, Fast MKV Proxy Builder, & Disk Cache Pruner."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app_paths import REPO_ROOT
from hermes_agent import CACHE_DIR, get_ffmpeg_exe, slugify, supports_nvenc

PROJECTS_DIR = CACHE_DIR / "projects"
PROXIES_DIR = CACHE_DIR / "proxies"
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"


def _safe_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", (raw or "").strip()).strip("_")
    return cleaned[:64] or "untitled_project"


def list_projects() -> list[dict[str, Any]]:
    """Return saved Studio projects sorted newest-first."""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, Any]] = []
    for p in sorted(PROJECTS_DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        items.append({
            "id": p.stem,
            "title": str(data.get("topic") or data.get("title") or p.stem),
            "mode": str(data.get("mode", "remix-transform")),
            "aspect_ratio": str(data.get("aspect_ratio", "9:16")),
            "beats": len(data.get("segments") or []),
            "scheduled_at": str(data.get("scheduled_at") or ""),
            "updated_at": str(data.get("updated_at") or ""),
        })
    return items


def save_project(payload: dict[str, Any], project_id: str = "") -> dict[str, Any]:
    """Save named Studio project and update storyboard_latest.json."""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    pid = _safe_id(project_id) if project_id.strip() else slugify(str(payload.get("topic") or payload.get("title") or "project"), 48)
    data = dict(payload)
    data["project_id"] = pid
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    out_file = PROJECTS_DIR / f"{pid}.json"
    text = json.dumps(data, indent=2, ensure_ascii=False)
    out_file.write_text(text, encoding="utf-8")
    STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORYBOARD_PATH.write_text(text, encoding="utf-8")
    return {"id": pid, "project": data}


def load_project(project_id: str) -> dict[str, Any]:
    """Load a saved Studio project and sync storyboard_latest.json."""
    pid = _safe_id(project_id)
    target = PROJECTS_DIR / f"{pid}.json"
    if not target.exists():
        raise FileNotFoundError(f"Project '{pid}' not found.")
    text = target.read_text(encoding="utf-8")
    data = json.loads(text)
    STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORYBOARD_PATH.write_text(text, encoding="utf-8")
    return data


def delete_project(project_id: str) -> None:
    """Delete a saved Studio project JSON."""
    pid = _safe_id(project_id)
    target = PROJECTS_DIR / f"{pid}.json"
    if target.exists():
        target.unlink()


def ensure_source_proxy(source_path: Path, ffmpeg_exe: str | None = None, max_seconds: int = 240) -> dict[str, Any]:
    """Create or return a lightweight 640px H.264 MP4 proxy so huge .mkv files scrub smoothly in WebView2."""
    if not source_path.exists():
        raise FileNotFoundError(f"Source file not found: {source_path}")

    PROXIES_DIR.mkdir(parents=True, exist_ok=True)
    stat = source_path.stat()
    key = hashlib.sha1(f"{source_path.name}:{stat.st_size}:{int(stat.st_mtime)}".encode("utf-8")).hexdigest()[:12]
    proxy_mp4 = PROXIES_DIR / f"{slugify(source_path.stem, 32)}_{key}_proxy.mp4"

    if proxy_mp4.exists() and proxy_mp4.stat().st_size > 10_000:
        return {"proxy_path": str(proxy_mp4), "proxy_url": f"/media/proxy/{proxy_mp4.name}", "cached": True}

    exe = ffmpeg_exe or get_ffmpeg_exe()
    use_nvenc = supports_nvenc(exe)
    v_args = ["-c:v", "h264_nvenc", "-preset", "p2", "-cq", "28"] if use_nvenc else ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28"]

    cmd = [
        exe,
        "-y",
        "-t",
        str(max_seconds),
        "-i",
        str(source_path),
        "-vf",
        "scale=640:-2:force_original_aspect_ratio=decrease,format=yuv420p",
        *v_args,
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(proxy_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {
        "proxy_path": str(proxy_mp4),
        "proxy_url": f"/media/proxy/{proxy_mp4.name}",
        "cached": False,
        "size_mb": round(proxy_mp4.stat().st_size / (1024 * 1024), 2),
    }


def _folder_bytes(folder: Path) -> int:
    if not folder.exists():
        return 0
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


def inspect_or_clean_cache(clean: bool = False) -> dict[str, Any]:
    """Report cache disk usage across downloads/work/proxies, and optionally prune heavy temp files."""
    targets = {
        "downloads": CACHE_DIR / "downloads",
        "hermes_work": CACHE_DIR / "hermes_work",
        "proxies": PROXIES_DIR,
    }
    before_mb = {k: round(_folder_bytes(v) / (1024 * 1024), 2) for k, v in targets.items()}
    total_before = round(sum(before_mb.values()), 2)

    if clean:
        for sub in targets.values():
            if not sub.exists():
                continue
            entries = sorted(sub.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in entries[2:]:
                try:
                    if old.is_dir():
                        shutil.rmtree(old, ignore_errors=True)
                    else:
                        old.unlink(missing_ok=True)
                except Exception:
                    pass

    after_mb = {k: round(_folder_bytes(v) / (1024 * 1024), 2) for k, v in targets.items()}
    total_after = round(sum(after_mb.values()), 2)
    du = shutil.disk_usage(str(REPO_ROOT))
    return {
        "cleaned": clean,
        "before_mb": total_before,
        "after_mb": total_after,
        "freed_mb": round(max(0.0, total_before - total_after), 2),
        "breakdown_mb": after_mb,
        "disk_free_gb": round(du.free / (1024**3), 1),
    }
