"""ZeroManaHQ - Cloud Studio (Hugging Face Spaces / Web UI)."""

from __future__ import annotations

import json
from pathlib import Path

from drive_uploader import upload_latest_to_drive
from transformer_agent import run_transformer


def generate_cloud_short(
    topic: str,
    reel_url: str,
    audio_mode: str,
    bgm: str,
    upload_to_drive: bool,
) -> tuple[str | None, str]:
    """Run ZeroManaHQ Transformer and optionally upload to Google Drive."""
    mode = "remix-transform" if reel_url.strip() else "ai-recreate"
    manifest = run_transformer(
        topic=topic.strip() or ("auto" if reel_url.strip() else "Asta Motivation Hindi"),
        mode=mode,
        url=reel_url.strip() or None,
        audio_mode=audio_mode,
        bgm=bgm,
    )
    drive_info = {"status": "not_requested", "link": None}
    if upload_to_drive:
        drive_info = upload_latest_to_drive()
    summary = json.dumps({"manifest": manifest, "drive": drive_info}, indent=2, ensure_ascii=False)
    video_path = manifest.get("video_path")
    return (video_path if video_path and Path(video_path).exists() else None), summary


def launch_ui() -> None:
    """Launch Gradio interface for ZeroManaHQ Cloud Studio."""
    import gradio as gr

    with gr.Blocks(title="ZeroManaHQ - Viral Reel Cloud Studio") as demo:
        gr.Markdown("# ZeroManaHQ - Viral Reel Cloud Studio\nAI-Powered YouTube Shorts Automation (HyperFrames + FFmpeg + Whisper + Edge-TTS + 3-Stage Gemini QC)")
        topic_in = gr.Textbox(label="Topic (or 'auto' when using a URL)", value="Asta Motivation Hindi")
        url_in = gr.Textbox(label="Optional Instagram Reel / YouTube / TikTok URL", placeholder="https://www.instagram.com/reel/...")
        audio_in = gr.Radio(["hindi-tts", "english-dub"], value="hindi-tts", label="Audio Mode")
        bgm_in = gr.Dropdown(["auto", "none"], value="auto", label="Background Music (BGM Ducking)")
        drive_chk = gr.Checkbox(label="Save to Google Drive (/ZeroManaHQ/videos/)", value=False)
        run_btn = gr.Button("Generate Short", variant="primary")
        video_out = gr.Video(label="Rendered 1080x1920 Short")
        log_out = gr.Code(label="Pipeline & 3-Stage QC Output (JSON)", language="json")
        run_btn.click(
            fn=generate_cloud_short,
            inputs=[topic_in, url_in, audio_in, bgm_in, drive_chk],
            outputs=[video_out, log_out],
        )

    demo.launch()


if __name__ == "__main__":
    launch_ui()
