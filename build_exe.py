"""Build standalone Windows desktop executable (`ZeroManaHQ_Studio.exe`) via PyInstaller.

Mirrors Microsoft Clipchamp's Windows WebView2 architecture:
- Windowed native WebView2 host (`ZeroManaHQ_Studio.exe`) with custom `.ico` icon
- Bundled `desktop_ui/`, `STYLE refrence/` assets, FFmpeg (`imageio_ffmpeg`), and workers
- `--onedir` layout for instant <1s cold-start launch (`dist/ZeroManaHQ_Studio/`)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


def build_desktop_exe() -> Path:
    ico_path = REPO_ROOT / "STYLE refrence" / "zeromanahq_logo.ico"
    entry_py = REPO_ROOT / "studio_desktop.py"

    add_data_pairs = [
        (REPO_ROOT / "desktop_ui", "desktop_ui"),
        (REPO_ROOT / "STYLE refrence" / "video_watermark.png", "STYLE refrence"),
        (REPO_ROOT / "STYLE refrence" / "zeromanahq_custom_logo.png", "STYLE refrence"),
        (REPO_ROOT / "STYLE refrence" / "zeromanahq_logo.ico", "STYLE refrence"),
        (REPO_ROOT / "STYLE refrence" / "style_profile.json", "STYLE refrence"),
    ]

    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "ZeroManaHQ_Studio",
        "--paths",
        str(REPO_ROOT),
        "--exclude-module",
        "gradio",
        "--exclude-module",
        "tkinter",
    ]
    if ico_path.exists():
        cmd.extend(["--icon", str(ico_path)])

    for src, dest in add_data_pairs:
        if src.exists():
            cmd.extend(["--add-data", f"{src};{dest}"])

    for pkg in ("webview", "clr_loader", "pythonnet", "imageio_ffmpeg", "uvicorn", "faster_whisper", "ctranslate2", "onnxruntime"):
        cmd.extend(["--collect-all", pkg])

    for mod in (
        "app_paths",
        "copyright_guard",
        "daily_copilot",
        "drive_uploader",
        "google_auth",
        "hermes_agent",
        "job_manager",
        "manga_converter",
        "media_pipeline",
        "project_manager",
        "quality_rater",
        "setup_oauth",
        "studio_mcp",
        "style_analyzer",
        "transformer_agent",
        "youtube_uploader",
        "yt_research_engine",
        "yt_studio_ai",
        "yt_studio_control",
        "yt_dlp",
        "edge_tts",
        "gtts",
        "av",
        "cv2",
        "librosa",
        "scenedetect",
        "fastapi",
        "pydantic",
        "starlette",
    ):
        cmd.extend(["--hidden-import", mod])

    cmd.append(str(entry_py))

    print("[Build] Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)
    exe_path = REPO_ROOT / "dist" / "ZeroManaHQ_Studio" / "ZeroManaHQ_Studio.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Expected built exe missing at {exe_path}")
    print(f"[Build] Success -> {exe_path}")
    return exe_path


if __name__ == "__main__":
    build_desktop_exe()
