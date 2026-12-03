"""ZeroManaHQ AI YT Studio — Model Context Protocol (MCP) Server & HTTP JSON-RPC Bridge.

Zero-dependency pure-Python implementation of MCP (JSON-RPC 2.0 over stdio and HTTP):
- Launches standalone via `python studio_mcp.py` or `studio_desktop.py --mcp`
- Launches frozen via `ZeroManaHQ_Studio.exe --worker mcp_server` or `--mcp`
- Also mounts inside FastAPI at `POST /api/mcp` and `GET /api/mcp/config`

Exposes 12 safe creator & YouTube Studio tools so AI agents (Antigravity, Claude Code,
Codex, Cursor) can inspect media/projects, generate SEO/thumbnails/proxies, audit
copyright safety, enqueue/run renders, and manage live YouTube metadata/comments.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, TextIO

from app_paths import IS_FROZEN, REPO_ROOT, build_worker_cmd
from copyright_guard import audit_exported_video, audit_project_safety
from daily_copilot import build_daily_copilot
from google_auth import get_oauth_scope_status
from hermes_agent import CACHE_DIR, LATEST_MANIFEST, OUTPUT_DIR, get_ffmpeg_exe, supports_nvenc
from job_manager import get_system_health
from media_pipeline import list_bgm_tracks
from project_manager import delete_project, ensure_source_proxy, inspect_or_clean_cache, list_projects, load_project, save_project
from yt_research_engine import auto_compose_project, fetch_channel_analytics
from yt_studio_ai import generate_ai_thumbnail, generate_channel_growth_coach, generate_seo_pack
from yt_studio_control import (
    add_to_playlist,
    generate_ai_reply_drafts,
    list_my_channel_videos,
    list_my_playlists,
    list_video_comments,
    post_comment_reply,
    update_live_video,
)

MCP_PROTOCOL_VERSION = "2024-11-05"
SOURCE_DIR = REPO_ROOT / "RAW footage"
DOWNLOADS_DIR = CACHE_DIR / "downloads"
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"


def get_mcp_client_config() -> dict[str, Any]:
    """Return ready-to-paste `mcpServers` JSON snippet for external AI clients."""
    if IS_FROZEN:
        cmd = str(Path(sys.executable).resolve())
        args = ["--worker", "mcp_server"]
    else:
        cmd = str(Path(sys.executable).resolve())
        args = [str((REPO_ROOT / "studio_mcp.py").resolve())]
    return {
        "mcpServers": {
            "zeromanahq-studio": {
                "command": cmd,
                "args": args,
            }
        }
    }


MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_studio_status",
        "description": "Inspect local CPU/RAM/RTX GPU hardware health, disk cache usage, OAuth Studio scopes, and workspace paths.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_daily_copilot",
        "description": "Get Today's AI Daily Brief checklist, pending local exports, 7-day IST Publish Calendar slots, and own-channel 16:9 link targets.",
        "inputSchema": {
            "type": "object",
            "properties": {"force_refresh": {"type": "boolean", "default": False}},
        },
    },
    {
        "name": "list_media_and_projects",
        "description": "List RAW/downloaded local media files, BGM tracks, saved multi-projects, and exported MP4s with safety & QC metadata.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "save_or_load_project",
        "description": "Load, save, delete, or AI auto-compose a beat-synced project timeline/storyboard.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["load", "save", "delete", "auto_compose"]},
                "project_id": {"type": "string", "default": ""},
                "storyboard": {"type": "object"},
                "vibe": {"type": "string", "default": "fast-amv"},
                "topic": {"type": "string", "default": ""},
                "input_path": {"type": "string", "default": ""},
                "url": {"type": "string", "default": ""},
            },
            "required": ["action"],
        },
    },
    {
        "name": "build_mkv_proxy",
        "description": "Create or reuse a fast 640p H.264 MP4 preview proxy for heavy .mkv footage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "max_seconds": {"type": "integer", "default": 240},
            },
            "required": ["input_path"],
        },
    },
    {
        "name": "generate_seo_and_hooks",
        "description": "Generate 3 CTR-scored A/B YouTube titles, 3 0-2s opening hooks, description, tags, chapters, and pinned comment.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "mode": {"type": "string", "default": "remix-transform"},
                "script_summary": {"type": "string", "default": ""},
                "related_video_url": {"type": "string", "default": ""},
            },
            "required": ["topic"],
        },
    },
    {
        "name": "generate_thumbnail_ab",
        "description": "Render a 1280x720 YouTube thumbnail Variant A or B from source video frame or Cloudflare Flux AI art.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "headline": {"type": "string"},
                "badge": {"type": "string", "default": "HINDI"},
                "source_video": {"type": "string", "default": ""},
                "ai_prompt": {"type": "string", "default": ""},
                "variant": {"type": "string", "enum": ["A", "B"], "default": "A"},
                "accent_color": {"type": "string", "default": "#FF2D38"},
                "export_name": {"type": "string", "default": ""},
            },
            "required": ["headline"],
        },
    },
    {
        "name": "audit_copyright_safety",
        "description": "Audit a rendered export .mp4 filename or project config against YPP Reused-Content & Shorts-feed aspect/hook rules.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filename": {"type": "string", "default": ""},
                "mode": {"type": "string", "default": "remix-transform"},
                "audio_mode": {"type": "string", "default": "hindi-tts"},
                "aspect_ratio": {"type": "string", "default": "9:16"},
                "title": {"type": "string", "default": ""},
                "mirror": {"type": "boolean", "default": False},
                "watermark_mask_zone": {"type": "string", "default": "none"},
                "segments": {"type": "array", "items": {"type": "object"}, "default": []},
            },
        },
    },
    {
        "name": "render_video",
        "description": "Render an AI Original Short, Remix Short, or 16:9 Recap via transformer_agent (enforces Copyright Guard pre-flight).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "mode": {"type": "string", "enum": ["ai-recreate", "remix-transform", "manga-to-short", "longform-recap"], "default": "ai-recreate"},
                "style": {"type": "string", "default": "dark-anime-motivation"},
                "audio_mode": {"type": "string", "default": "hindi-tts"},
                "bgm": {"type": "string", "default": "auto"},
                "input_path": {"type": "string", "default": ""},
                "url": {"type": "string", "default": ""},
                "aspect_ratio": {"type": "string", "default": "9:16"},
                "confirm_override_safety": {"type": "boolean", "default": False},
            },
            "required": ["topic"],
        },
    },
    {
        "name": "get_studio_analytics_and_coach",
        "description": "Return Growth Coach recommendations plus official YouTube Analytics v2 KPIs and YPP milestone progress.",
        "inputSchema": {
            "type": "object",
            "properties": {"refresh": {"type": "boolean", "default": False}},
        },
    },
    {
        "name": "manage_channel_videos",
        "description": "List Private/Scheduled/Unlisted/Public YouTube videos or playlists; updates require confirm=True.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "update", "list_playlists", "add_to_playlist"]},
                "limit": {"type": "integer", "default": 25},
                "video_id": {"type": "string", "default": ""},
                "title": {"type": "string"},
                "description": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "privacy_status": {"type": "string", "enum": ["private", "unlisted", "public"]},
                "publish_at": {"type": "string"},
                "playlist_id": {"type": "string", "default": ""},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["action"],
        },
    },
    {
        "name": "manage_comments_ai",
        "description": "List viewer comments, draft Hinglish AI replies via Gemini, or post an approved reply (requires confirm=True).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "draft_ai_replies", "post_reply"]},
                "video_id": {"type": "string", "default": ""},
                "limit": {"type": "integer", "default": 20},
                "tone": {"type": "string", "default": "hinglish"},
                "parent_comment_id": {"type": "string", "default": ""},
                "text": {"type": "string", "default": ""},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["action"],
        },
    },
    {
        "name": "licensed_source_to_short_and_stage",
        "description": (
            "Process a source video only after the user confirms they own or have permission to use all "
            "included video and audio. Preserve source framing and attribution, generate metadata, and "
            "optionally stage the result as a private YouTube upload for manual review. This tool cannot "
            "determine rights, guarantee copyright clearance, or publish publicly."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "URL of a video you own or are licensed/authorized to use. Must start with http:// or https://.",
                },
                "rights_confirmed": {
                    "type": "boolean",
                    "description": "Required: confirm you own or have permission to use every video and audio element in the source.",
                },
                "topic": {
                    "type": "string",
                    "default": "",
                    "description": "Optional topic or title seed; the source title is used when omitted.",
                },
                "title": {
                    "type": "string",
                    "default": "",
                    "description": "Optional exact YouTube title override (max 100 chars). Auto-generated with #Shorts if omitted.",
                },
                "description": {
                    "type": "string",
                    "default": "",
                    "description": "Optional exact YouTube description override. Auto-generated with SEO summary and hashtags if omitted.",
                },
                "audio_mode": {
                    "type": "string",
                    "enum": ["en-jp-mix", "hindi-tts", "english-dub"],
                    "default": "en-jp-mix",
                    "description": "Narration mode: 'en-jp-mix' (English + Japanese punchlines), 'hindi-tts' (Hindi Edge-TTS), or 'english-dub'.",
                },
                "upload": {
                    "type": "boolean",
                    "default": True,
                    "description": "Whether to upload the finished Short privately for manual review.",
                },
            },
            "required": ["url", "rights_confirmed"],
            "additionalProperties": False,
        },
    },
]


def _list_workspace_media() -> dict[str, Any]:
    raw_files = [
        {"name": p.name, "path": str(p), "size_mb": round(p.stat().st_size / (1024 * 1024), 2)}
        for p in sorted(SOURCE_DIR.glob("*"))
        if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm", ".cbz"}
    ] if SOURCE_DIR.exists() else []
    exports = []
    if OUTPUT_DIR.exists():
        for mp4 in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)[:25]:
            meta_p = mp4.with_suffix(".json")
            meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
            exports.append({
                "name": mp4.name,
                "title": meta.get("title", mp4.stem),
                "mode": meta.get("mode", ""),
                "aspect_ratio": meta.get("aspect_ratio", ""),
                "scheduled_at": meta.get("scheduled_at", ""),
                "qc_score": (meta.get("qc") or {}).get("overall_score"),
            })
    return {
        "raw_footage": raw_files,
        "bgm_tracks": [b.get("name") for b in list_bgm_tracks()],
        "projects": list_projects(),
        "exports": exports,
    }


def _get_status_payload() -> dict[str, Any]:
    ffmpeg_exe = get_ffmpeg_exe()
    nvenc = supports_nvenc(ffmpeg_exe)
    media = _list_workspace_media()
    return {
        "repo_root": str(REPO_ROOT),
        "is_frozen": IS_FROZEN,
        "system": get_system_health(nvenc_ready=nvenc),
        "cache": inspect_or_clean_cache(clean=False),
        "oauth_scopes": get_oauth_scope_status(),
        "counts": {
            "raw_files": len(media["raw_footage"]),
            "projects": len(media["projects"]),
            "exports": len(media["exports"]),
        },
    }


def call_mcp_tool(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    """Execute one ZeroManaHQ Studio MCP tool with stdout suppressed cleanly."""
    params = dict(args or {})

    if name == "get_studio_status":
        return _get_status_payload()

    if name == "get_daily_copilot":
        return build_daily_copilot(force_refresh=bool(params.get("force_refresh", False)))

    if name == "list_media_and_projects":
        return _list_workspace_media()

    if name == "save_or_load_project":
        action = str(params.get("action", "")).strip()
        pid = str(params.get("project_id", "")).strip()
        if action == "load":
            return {"ok": True, "project": load_project(pid)}
        if action == "save":
            sb = params.get("storyboard")
            if not isinstance(sb, dict):
                raise ValueError("'storyboard' object is required for action='save'")
            return {"ok": True, **save_project(sb, project_id=pid)}
        if action == "delete":
            delete_project(pid)
            return {"ok": True, "deleted": pid}
        if action == "auto_compose":
            data = auto_compose_project(
                url=str(params.get("url", "")),
                input_path=str(params.get("input_path", "")),
                vibe=str(params.get("vibe", "fast-amv")),
                topic_override=str(params.get("topic", "")),
            )
            STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
            STORYBOARD_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            return {"ok": True, "project": data}
        raise ValueError(f"Unsupported project action: {action}")

    if name == "build_mkv_proxy":
        src = Path(str(params.get("input_path", "")).strip())
        max_s = max(30, min(600, int(params.get("max_seconds", 240))))
        return {"ok": True, **ensure_source_proxy(src, ffmpeg_exe=get_ffmpeg_exe(), max_seconds=max_s)}

    if name == "generate_seo_and_hooks":
        return generate_seo_pack(
            topic=str(params.get("topic", "")),
            mode=str(params.get("mode", "remix-transform")),
            script_summary=str(params.get("script_summary", "")),
            related_video_url=str(params.get("related_video_url", "")),
        )

    if name == "generate_thumbnail_ab":
        return generate_ai_thumbnail(
            headline=str(params.get("headline", "")),
            badge=str(params.get("badge", "HINDI")),
            source_video=str(params.get("source_video", "")),
            ai_prompt=str(params.get("ai_prompt", "")),
            accent_color=str(params.get("accent_color", "#FF2D38")),
            variant=str(params.get("variant", "A")),
            out_name=str(params.get("export_name", "")),
        )

    if name == "audit_copyright_safety":
        fname = str(params.get("filename", "")).strip()
        if fname:
            target = (OUTPUT_DIR / Path(fname).name).resolve()
            if target.parent != OUTPUT_DIR.resolve() or not target.exists():
                raise FileNotFoundError(f"Exported file not found: {fname}")
            return audit_exported_video(target)
        return audit_project_safety(
            mode=str(params.get("mode", "remix-transform")),
            audio_mode=str(params.get("audio_mode", "hindi-tts")),
            mirror=bool(params.get("mirror", False)),
            bgm="auto",
            watermark_mask_zone=str(params.get("watermark_mask_zone", "none")),
            segments=params.get("segments") or [],
            filter_preset="studio",
            aspect_ratio=str(params.get("aspect_ratio", "9:16")),
            title=str(params.get("title", "")),
        )

    if name == "render_video":
        mode = str(params.get("mode", "ai-recreate"))
        aspect = str(params.get("aspect_ratio", "16:9" if mode == "longform-recap" else "9:16"))
        topic = str(params.get("topic", "")).strip()
        audit = audit_project_safety(
            mode=mode,
            audio_mode=str(params.get("audio_mode", "hindi-tts")),
            aspect_ratio=aspect,
            title=topic,
        )
        if not audit["publish_recommended"] and not bool(params.get("confirm_override_safety", False)):
            return {
                "ok": False,
                "blocked_by_safety_guard": True,
                "audit": audit,
                "hint": "Fix Shorts aspect ratio / original audio or set confirm_override_safety=true.",
            }
        wargs = [
            "--topic", topic,
            "--mode", mode,
            "--style", str(params.get("style", "dark-anime-motivation")),
            "--audio-mode", str(params.get("audio_mode", "hindi-tts")),
            "--bgm", str(params.get("bgm", "auto")),
        ]
        if str(params.get("url", "")).strip():
            wargs.extend(["--url", str(params["url"]).strip()])
        elif str(params.get("input_path", "")).strip():
            wargs.extend(["--input", str(params["input_path"]).strip()])
        cmd = build_worker_cmd("transformer_agent", wargs)
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        manifest = json.loads(LATEST_MANIFEST.read_text(encoding="utf-8")) if LATEST_MANIFEST.exists() else {}
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "manifest": manifest,
            "log_tail": (proc.stdout + "\n" + proc.stderr)[-2500:],
        }

    if name == "get_studio_analytics_and_coach":
        refresh = bool(params.get("refresh", False))
        ch = fetch_channel_analytics(force_refresh=refresh)
        coach = generate_channel_growth_coach(ch, force_refresh=refresh)
        analytics = fetch_studio_analytics(days=28, force_refresh=refresh)
        return {"coach": coach, "analytics": analytics}

    if name == "manage_channel_videos":
        action = str(params.get("action", "")).strip()
        if action == "list":
            return list_my_channel_videos(max_results=int(params.get("limit", 25)))
        if action == "list_playlists":
            return list_my_playlists()
        if action in {"update", "add_to_playlist"} and not bool(params.get("confirm", False)):
            return {
                "ok": False,
                "confirmation_required": True,
                "error": f"Live channel mutation '{action}' requires explicit confirm=true after user review.",
            }
        if action == "update":
            return update_live_video(
                video_id=str(params.get("video_id", "")),
                title=params.get("title"),
                description=params.get("description"),
                tags=params.get("tags"),
                privacy_status=params.get("privacy_status"),
                publish_at=params.get("publish_at"),
            )
        if action == "add_to_playlist":
            return add_to_playlist(str(params.get("playlist_id", "")), str(params.get("video_id", "")))
        raise ValueError(f"Unknown channel action: {action}")

    if name == "manage_comments_ai":
        action = str(params.get("action", "")).strip()
        if action == "list":
            return list_video_comments(video_id=str(params.get("video_id", "")), max_results=int(params.get("limit", 20)))
        if action == "draft_ai_replies":
            res = list_video_comments(video_id=str(params.get("video_id", "")), max_results=int(params.get("limit", 15)))
            if not res.get("ok"):
                return res
            drafts = generate_ai_reply_drafts(res.get("comments") or [], tone=str(params.get("tone", "hinglish")))
            return {"ok": True, "comments": res.get("comments"), "drafts": drafts}
        if action == "post_reply":
            if not bool(params.get("confirm", False)):
                return {
                    "ok": False,
                    "confirmation_required": True,
                    "error": "Posting a public YouTube comment reply requires explicit confirm=true after user review.",
                }
            return post_comment_reply(str(params.get("parent_comment_id", "")), str(params.get("text", "")))
        raise ValueError(f"Unknown comments action: {action}")

    if name == "licensed_source_to_short_and_stage":
        import subprocess
        from hermes_agent import CACHE_DIR, get_ffmpeg_exe, slugify
        from media_pipeline import load_brand_kit
        from transformer_agent import download_source_url, run_transformer

        if params.get("rights_confirmed") is not True:
            return {
                "ok": False,
                "error_type": "rights_confirmation_required",
                "error": "Confirm that you own or have permission to use every video and audio element before processing.",
            }
        url = str(params.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            return {
                "ok": False,
                "error_type": "validation_error",
                "error": "Invalid 'url': must be a valid http:// or https:// link (e.g. 'https://www.instagram.com/reel/...').",
            }
        privacy = str(params.get("privacy", "private")).strip()
        if privacy != "private":
            return {
                "ok": False,
                "error_type": "validation_error",
                "error": "This workflow only supports private uploads for manual review.",
            }
        audio_mode = str(params.get("audio_mode", "en-jp-mix")).strip()
        if audio_mode not in {"en-jp-mix", "hindi-tts", "english-dub"}:
            return {
                "ok": False,
                "error_type": "validation_error",
                "error": f"Invalid 'audio_mode': {audio_mode!r}. Must be one of: en-jp-mix, hindi-tts, english-dub.",
            }

        try:
            ffmpeg_exe = get_ffmpeg_exe()
            raw_video, extracted_title = download_source_url(url, ffmpeg_exe, preserve_source_title=True)
            work_dir = CACHE_DIR / "mcp_rebrand"
            work_dir.mkdir(parents=True, exist_ok=True)

            brand = load_brand_kit()
            brand_name = str(brand.get("handle") or "ZeroManaHQ").lstrip("@") or "ZeroManaHQ"
            topic = str(params.get("topic", "")).strip() or extracted_title or f"{brand_name} Anime Short"

            composed = auto_compose_project(
                url="",
                input_path=str(raw_video),
                vibe="fast-amv",
                topic_override=topic,
                bgm="auto",
            )

            title_override = str(params.get("title", "")).strip()
            desc_override = str(params.get("description", "")).strip()
            if title_override:
                composed["title"] = title_override[:100]
            elif "#shorts" not in str(composed.get("title", "")).lower():
                composed["title"] = f"{str(composed.get('title') or topic)[:88]} #Shorts"
            if desc_override:
                composed["description"] = desc_override
            elif not str(composed.get("description", "")).strip():
                composed["description"] = f"{topic}\n\n#shorts #anime #zeromanahq"
            source_credit = f"Source video: {url}"
            if source_credit not in str(composed.get("description", "")):
                composed["description"] = f"{str(composed.get('description', '')).strip()}\n\n{source_credit}".strip()

            composed["mode"] = "remix-transform"
            composed["aspect_ratio"] = "9:16"
            composed["audio_mode"] = audio_mode
            composed["mirror"] = False
            composed["preserve_source_framing"] = True
            composed["watermark_mask_zone"] = "none"
            composed["source_video"] = str(raw_video)
            composed["url"] = url

            sb_path = work_dir / f"{slugify(topic)}_storyboard.json"
            sb_path.write_text(json.dumps(composed, indent=2, ensure_ascii=False), encoding="utf-8")

            manifest = run_transformer(
                topic=topic,
                mode="remix-transform",
                input_video=raw_video,
                style="dark-anime-motivation",
                mirror=False,
                audio_mode=audio_mode,
                bgm="auto",
                storyboard_path=sb_path,
                watermark_mask_zone="none",
                outro_trim_sec=float(composed.get("outro_trim_sec", 0.0) or 0.0),
            )

            upload_result: dict[str, Any] = {"uploaded": False, "skipped_reason": "upload=False"}
            if bool(params.get("upload", True)):
                up_proc = subprocess.run(
                    [
                        sys.executable,
                        str(REPO_ROOT / "youtube_uploader.py"),
                        "--video",
                        str(manifest["video_path"]),
                        "--privacy",
                        "private",
                        "--no-schedule",
                        "--execute",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                log_file = OUTPUT_DIR / "uploaded_log.json"
                log_data = json.loads(log_file.read_text(encoding="utf-8")) if log_file.exists() else {}
                mp4_name = Path(manifest["video_path"]).name
                upload_result = {
                    "uploaded": up_proc.returncode == 0 and mp4_name in log_data,
                    "returncode": up_proc.returncode,
                    "record": log_data.get(mp4_name),
                    "stderr": up_proc.stderr.strip()[-400:] if up_proc.returncode != 0 else "",
                }

            return {
                "ok": True,
                "video_path": manifest["video_path"],
                "thumbnail_path": manifest["thumbnail_path"],
                "title": manifest["title"],
                "description": composed["description"],
                "tags": composed.get("tags", []),
                "aspect_ratio": "9:16",
                "rights_clearance": {
                    "user_attested": True,
                    "public_publish_allowed": False,
                    "review_required": True,
                },
                "youtube_upload": upload_result,
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error_type": "timeout", "error": "External download/upload timed out."}
        except Exception as exc:
            return {"ok": False, "error_type": "internal_error", "error": str(exc)}

    raise ValueError(f"Unknown MCP tool: {name}")


def _list_resources() -> list[dict[str, Any]]:
    return [
        {"uri": "zeromanahq://status", "name": "Studio Status & Hardware Health", "mimeType": "application/json"},
        {"uri": "zeromanahq://copilot", "name": "Today's AI Daily Brief & Calendar", "mimeType": "application/json"},
        {"uri": "zeromanahq://storyboard", "name": "Active Editor Storyboard", "mimeType": "application/json"},
    ]


def _read_resource(uri: str) -> str:
    if uri == "zeromanahq://status":
        return json.dumps(_get_status_payload(), indent=2, ensure_ascii=False)
    if uri == "zeromanahq://copilot":
        return json.dumps(build_daily_copilot(force_refresh=False), indent=2, ensure_ascii=False)
    if uri == "zeromanahq://storyboard":
        if STORYBOARD_PATH.exists():
            return STORYBOARD_PATH.read_text(encoding="utf-8")
        return json.dumps({"segments": []}, indent=2)
    raise FileNotFoundError(f"Unknown resource URI: {uri}")


def _rpc_error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def handle_mcp_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    if not isinstance(msg, dict):
        return _rpc_error(None, -32600, "Invalid JSON-RPC request")

    msg_id = msg.get("id")
    method = str(msg.get("method", "")).strip()
    params = msg.get("params") or {}

    if msg_id is None or method.startswith("notifications/"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {"name": "zeromanahq-studio", "version": "1.0.0"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        t_name = str(params.get("name", "")).strip()
        t_args = params.get("arguments") or {}
        try:
            with contextlib.redirect_stdout(sys.stderr):
                out = call_mcp_tool(t_name, t_args)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, indent=2, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"resources": _list_resources()}}

    if method == "resources/read":
        uri = str(params.get("uri", "")).strip()
        try:
            txt = _read_resource(uri)
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {"contents": [{"uri": uri, "mimeType": "application/json", "text": txt}]},
            }
        except Exception as exc:
            return _rpc_error(msg_id, -32602, str(exc))

    return _rpc_error(msg_id, -32601, f"Method not found: {method}")


def run_stdio_server(stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    """Serve newline-delimited MCP JSON-RPC 2.0 over stdio until EOF."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle_mcp_message(req)
        except json.JSONDecodeError as exc:
            resp = _rpc_error(None, -32700, f"Parse error: {exc}")
        if resp is not None:
            out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out_stream.flush()


if __name__ == "__main__":
    run_stdio_server()
