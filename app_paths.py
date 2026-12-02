"""ZeroManaHQ — Unified Path & Frozen Desktop Runtime Resolver.

Supports both source execution (`python studio_desktop.py`) and standalone frozen
Windows `.exe` execution (PyInstaller `--onedir` / `--onefile`) by cleanly separating:
- `BUNDLE_DIR`: read-only bundled UI & default style assets (`sys._MEIPASS`)
- `REPO_ROOT`: writable user workspace containing `.env`, `RAW footage/`, `export/`,
  `cache/`, and `STYLE refrence/`
- `build_worker_cmd()`: dispatches background workers via `--worker <name>` when frozen.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

IS_FROZEN: bool = bool(getattr(sys, "frozen", False))
BUNDLE_DIR: Path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def resolve_repo_root() -> Path:
    """Resolve the writable ZeroManaHQ workspace directory across dev & frozen modes."""
    env_home = os.environ.get("ZEROMANAHQ_HOME", "").strip()
    if env_home:
        p = Path(env_home).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    if not IS_FROZEN:
        return Path(__file__).resolve().parent

    exe_dir = Path(sys.executable).resolve().parent
    candidates = [exe_dir, exe_dir.parent, exe_dir.parent.parent, Path.cwd()]
    for cand in candidates:
        if any((cand / marker).exists() for marker in (".env", "RAW footage", "STYLE refrence", "export")):
            return cand

    standalone = Path.home() / "ZeroManaHQ_Studio"
    standalone.mkdir(parents=True, exist_ok=True)
    return standalone


REPO_ROOT: Path = resolve_repo_root()


def seed_workspace_assets(repo_root: Path | None = None) -> None:
    """Ensure writable workspace folders and default brand assets exist in standalone mode."""
    root = repo_root or REPO_ROOT
    for sub in ("RAW footage", "export", "cache", "STYLE refrence", "STYLE refrence/bgm"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    bundled_style = BUNDLE_DIR / "STYLE refrence"
    if bundled_style.exists() and bundled_style.resolve() != (root / "STYLE refrence").resolve():
        for item in bundled_style.iterdir():
            dest = root / "STYLE refrence" / item.name
            if item.is_file() and not dest.exists():
                try:
                    shutil.copy2(item, dest)
                except OSError:
                    pass
            elif item.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                for sub_item in item.iterdir():
                    sub_dest = dest / sub_item.name
                    if sub_item.is_file() and not sub_dest.exists():
                        try:
                            shutil.copy2(sub_item, sub_dest)
                        except OSError:
                            pass


def resolve_ui_dir(repo_root: Path | None = None) -> Path:
    """Return `desktop_ui` folder from workspace override or bundled PyInstaller root."""
    root = repo_root or REPO_ROOT
    local_ui = root / "desktop_ui"
    if local_ui.exists() and (local_ui / "index.html").exists():
        return local_ui
    return BUNDLE_DIR / "desktop_ui"


def resolve_style_asset(filename: str, repo_root: Path | None = None) -> Path:
    """Return style asset path from writable workspace, falling back to bundled defaults."""
    root = repo_root or REPO_ROOT
    local_p = root / "STYLE refrence" / filename
    if local_p.exists():
        return local_p
    bundled_p = BUNDLE_DIR / "STYLE refrence" / filename
    return bundled_p if bundled_p.exists() else local_p


def build_worker_cmd(worker_name: str, args: list[str] | None = None) -> list[str]:
    """Build subprocess command for a worker script/module that works in both dev and frozen .exe."""
    extra = list(args or [])
    if IS_FROZEN:
        return [sys.executable, "--worker", worker_name, *extra]
    if worker_name == "yt_dlp":
        return [sys.executable, "-m", "yt_dlp", *extra]
    return [sys.executable, str(REPO_ROOT / f"{worker_name}.py"), *extra]
