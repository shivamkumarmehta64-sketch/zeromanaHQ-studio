"""ZeroManaHQ — Sandboxed AI Copilot Coordinator (Cloud Brain + Local Hands).

Designed for student laptops (e.g., 7.7 GB RAM + RTX 3050):
- Uses Gemini Cloud API when GEMINI_API_KEY is set (0 MB local LLM RAM), with an offline rule-based fallback.
- Strictly sandboxed to whitelisted Studio tools (never executes raw shell commands or accesses files outside the workspace).
- Enforces an explicit user confirmation gate for destructive, heavy-compute, or external YouTube actions.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from cloud_llm import call_cloud_json
from google_auth import load_dotenv_file
from hermes_agent import GEMINI_MODEL

# Tools that are read-only or non-destructive UI state updates (safe to run immediately)
SAFE_AUTO_TOOLS = {
    "get_studio_status",
    "list_media_and_projects",
    "get_daily_copilot",
    "generate_seo_and_hooks",
    "audit_copyright_safety",
    "run_critic_audit",
    "set_editor_state",
}

# Tools that require explicit user confirmation in the chat UI before running
CONFIRM_REQUIRED_TOOLS = {
    "render_video": "Start RTX 3050 / FFmpeg video export in the sequential queue",
    "auto_captions": "Run Faster-Whisper auto-captioning in the sequential queue",
    "learn_style_from_urls": "Download reference Reels into STYLE refrence/ and update style_profile.json",
    "clean_cache": "Prune older temporary downloads & proxy cache files",
    "build_mkv_proxy": "Generate a lightweight 640px proxy MP4 in cache/proxies",
    "delete_project": "Permanently delete a saved Studio project JSON",
    "manage_channel_videos": "Modify live YouTube Studio video metadata",
    "manage_comments_ai": "Post or moderate live YouTube comments",
}

ALLOWED_TOOLS = set(SAFE_AUTO_TOOLS) | set(CONFIRM_REQUIRED_TOOLS.keys())


def _build_system_prompt(context: dict[str, Any]) -> str:
    return (
        "You are ZeroManaHQ Copilot, a safe, concise Windows Clipchamp-style AI video assistant.\n"
        "Hardware & Safety Rules:\n"
        "- You NEVER run shell commands or touch files outside the ZeroManaHQ workspace.\n"
        "- You ONLY propose actions from this exact tool allowlist:\n"
        "  SAFE (auto-run): get_studio_status, list_media_and_projects, get_daily_copilot, "
        "generate_seo_and_hooks, audit_copyright_safety, set_editor_state\n"
        "  CONFIRM-REQUIRED (user must click Confirm): render_video, auto_captions, clean_cache, "
        "build_mkv_proxy, delete_project\n"
        "- For set_editor_state, valid args are: aspect_ratio ('9:16'|'16:9'|'1:1'), "
        "mode ('remix-transform'|'longform-recap'|'manga-to-short'|'ai-recreate'), "
        "audio_mode ('en-jp-mix'|'hindi-tts'|'english-dub'|'custom-voiceover'), "
        "filter_preset ('studio'|'vibrant'|'cinematic'|'anime-pop'|'bw-manga'), "
        "caption_style ('crimson-impact'|'minimal-white'|'gold-glow'), topic (string).\n"
        "- If the user wants to remove Hindi audio and create a viral English+Japanese mixed Short with BGM & visuals, "
        "set audio_mode='en-jp-mix', aspect_ratio='9:16', mode='remix-transform', filter_preset='anime-pop', "
        "caption_style='crimson-impact', run generate_seo_and_hooks, and propose render_video (which requires confirmation).\n"
        f"Current Studio Context: {json.dumps(context, ensure_ascii=False)}\n"
        "Respond in strict JSON with keys:\n"
        "  reply (string: concise, helpful answer in plain language),\n"
        "  actions (list of objects: {tool, args, label}).\n"
        "Keep actions minimal (0-3 items). Only include tools from the allowlist."
    )


def _offline_fallback(message: str, context: dict[str, Any]) -> dict[str, Any]:
    """Deterministic local fallback when GEMINI_API_KEY is absent or offline."""
    low = (message or "").lower()
    actions: list[dict[str, Any]] = []
    parts: list[str] = []

    urls_in_msg = [w.strip(".,;\"'()[]") for w in (message or "").split() if w.strip().startswith(("http://", "https://"))]
    if urls_in_msg and any(k in low for k in ("teach", "learn", "style", "reference", "refrence", "like this")):
        actions.append({
            "tool": "learn_style_from_urls",
            "args": {"urls": urls_in_msg[:5]},
            "label": f"Learn Style Profile from {len(urls_in_msg[:5])} Reference Link(s)",
        })
        return {
            "reply": f"Found {len(urls_in_msg[:5])} reference link(s). Confirm to download them into STYLE refrence/ and update your AI cut pacing & color profile.",
            "actions": actions,
            "brain": "offline-rules",
        }

    if any(k in low for k in ("japanese", "en+jp", "en-jp", "remove hindi", "viral")):
        actions.append({
            "tool": "set_editor_state",
            "args": {
                "aspect_ratio": "9:16",
                "mode": "remix-transform",
                "audio_mode": "en-jp-mix",
                "filter_preset": "anime-pop",
                "caption_style": "crimson-impact",
            },
            "label": "Configure Viral 9:16 EN+JP Mix (Remove Hindi + Anime-Pop Visuals)",
        })
        actions.append({
            "tool": "generate_seo_and_hooks",
            "args": {"topic": context.get("topic") or "Viral Anime Short"},
            "label": "Generate Viral YouTube Shorts SEO & Hooks",
        })
        actions.append({
            "tool": "render_video",
            "args": {"mode": "remix-transform", "audio_mode": "en-jp-mix", "bgm": "auto"},
            "label": "Export Viral EN+JP Short with BGM Ducking (RTX 3050)",
        })
        parts.append(
            "Configured 9:16 Viral Shorts visuals (Anime-Pop + Crimson Impact captions), stripped Hindi source audio, "
            "switched to Original EN+JP Mix with beat-synced BGM ducking, generated YouTube SEO/hooks, and queued export for your confirmation."
        )
        return {"reply": " ".join(parts), "actions": actions, "brain": "offline-rules"}

    if any(k in low for k in ("critic", "troubleshoot", "feedback", "diagnos", "improve", "issue", "why")):
        actions.append({"tool": "run_critic_audit", "args": {}, "label": "Run AI Critic & System Troubleshooter"})
        parts.append("Running the AI Critic to audit your exported videos, viral scores, and system troubleshooting.")

    if any(k in low for k in ("ram", "gpu", "cpu", "health", "status", "pc", "device", "memory")):
        actions.append({"tool": "get_studio_status", "args": {}, "label": "Check CPU, RAM & RTX 3050 Health"})
        parts.append("Checking your laptop's RAM, disk, and RTX 3050 status.")
    if any(k in low for k in ("media", "file", "video", "project", "footage", "list")):
        actions.append({"tool": "list_media_and_projects", "args": {}, "label": "List Workspace Media & Projects"})
        parts.append("Listing your local RAW footage, exports, and saved projects.")
    if any(k in low for k in ("9:16", "short", "vertical")):
        actions.append({"tool": "set_editor_state", "args": {"aspect_ratio": "9:16", "mode": "remix-transform"}, "label": "Switch Editor to 9:16 Shorts"})
        parts.append("Switching the timeline to 9:16 Shorts.")
    elif any(k in low for k in ("16:9", "wide", "landscape", "recap")):
        actions.append({"tool": "set_editor_state", "args": {"aspect_ratio": "16:9", "mode": "longform-recap"}, "label": "Switch Editor to 16:9 Widescreen"})
        parts.append("Switching the timeline to 16:9 Widescreen.")
    if any(k in low for k in ("caption", "subtitle", "transcribe", "whisper")):
        actions.append({"tool": "auto_captions", "args": {}, "label": "Generate Auto-Captions (Faster-Whisper)"})
        parts.append("Prepared Auto-Captions (requires your confirmation to queue).")
    if any(k in low for k in ("clean", "cache", "prune", "space", "storage")):
        actions.append({"tool": "clean_cache", "args": {}, "label": "Prune Temporary Cache Files"})
        parts.append("Prepared cache cleanup (requires your confirmation).")
    if any(k in low for k in ("export", "render", "build video")):
        actions.append({"tool": "render_video", "args": {"mode": context.get("mode", "remix-transform")}, "label": "Export Video with RTX 3050"})
        parts.append("Prepared video export in the sequential queue (requires your confirmation).")
    if any(k in low for k in ("seo", "title", "tag", "hook", "description")):
        actions.append({"tool": "generate_seo_and_hooks", "args": {"topic": context.get("topic") or "Anime Edit"}, "label": "Generate SEO Titles & Hooks"})
        parts.append("Generating SEO titles, hooks, and tags.")
    if any(k in low for k in ("safe", "copyright", "ypp", "audit")):
        actions.append({"tool": "audit_copyright_safety", "args": {}, "label": "Run Copyright & YPP Safety Audit"})
        parts.append("Running a pre-flight copyright safety check.")

    if not actions:
        return {
            "reply": (
                "I'm your sandboxed Studio Copilot (running in offline mode — add GEMINI_API_KEY in Settings for full natural-language AI). "
                "Try asking: 'Check PC & RAM', 'List my media', 'Switch to 9:16', 'Generate captions', 'SEO & hooks', or 'Clean cache'."
            ),
            "actions": [],
            "brain": "offline-rules",
        }
    return {"reply": " ".join(parts), "actions": actions, "brain": "offline-rules"}


def plan_copilot_response(
    message: str,
    history: list[dict[str, str]] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Plan safe Studio actions using Gemini Cloud API (0 MB local RAM) with offline fallback."""
    load_dotenv_file()
    ctx = dict(context or {})
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return _offline_fallback(message, ctx)

    primary_model = os.environ.get("GEMINI_MODEL", GEMINI_MODEL).strip() or GEMINI_MODEL
    models_to_try = [primary_model]
    for fb in ("gemini-2.5-flash", "gemini-2.0-flash"):
        if fb not in models_to_try:
            models_to_try.append(fb)

    hist_lines = []
    for item in (history or [])[-6:]:
        role = item.get("role", "user")
        txt = str(item.get("text", ""))[:300]
        if txt:
            hist_lines.append(f"{role}: {txt}")

    full_prompt = _build_system_prompt(ctx)
    if hist_lines:
        full_prompt += "\nRecent chat:\n" + "\n".join(hist_lines)
    full_prompt += f"\nUser request: {message}"

    parsed, provider = call_cloud_json(full_prompt, temperature=0.3, timeout=18)
    if isinstance(parsed, dict) and "reply" in parsed:
        cleaned_actions = []
        for act in parsed.get("actions") or []:
            if not isinstance(act, dict):
                continue
            tname = str(act.get("tool", "")).strip()
            if tname not in ALLOWED_TOOLS:
                continue
            cleaned_actions.append({
                "tool": tname,
                "args": act.get("args") if isinstance(act.get("args"), dict) else {},
                "label": str(act.get("label") or tname)[:80],
            })
        return {
            "reply": str(parsed.get("reply") or "Done."),
            "actions": cleaned_actions[:3],
            "brain": provider,
        }

    return _offline_fallback(message, ctx)
