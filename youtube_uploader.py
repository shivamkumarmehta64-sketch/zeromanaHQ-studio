"""ZeroManaHQ - Cloud Studio: YouTube Auto-Uploader.

Uploads the final rendered MP4 to YouTube Data API v3 using OAuth 2.0 Refresh Token
credentials via google_auth.py, defaulting to privacyStatus="private" so you can
review and publish from the YouTube Studio mobile app.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from google_auth import get_youtube_service, load_dotenv_file

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "export"
LATEST_MANIFEST = REPO_ROOT / "cache" / "hermes_latest.json"
RETRIABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def load_uploaded_log(log_path: Path) -> dict[str, Any]:
    """Load the record of already-uploaded video filenames."""
    if not log_path.exists():
        return {}
    return json.loads(log_path.read_text(encoding="utf-8"))


def save_uploaded_log(log_path: Path, data: dict[str, Any]) -> None:
    """Persist the uploaded video log."""
    log_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def resolve_target_videos(
    output_dir: Path,
    video_path: Path | None,
    uploaded_log: dict[str, Any],
) -> list[tuple[Path, dict[str, Any]]]:
    """Resolve target .mp4 + .json metadata pairs to upload."""
    if video_path is not None:
        if not video_path.exists():
            raise FileNotFoundError(f"Video not found: {video_path}")
        meta_path = video_path.with_suffix(".json")
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {
            "title": video_path.stem.replace("_", " ").title()[:100],
            "description": "ZeroManaHQ Cloud Studio #shorts",
            "tags": ["shorts", "anime", "motivation"],
        }
        return [(video_path, meta)]

    # Prefer latest Hermes manifest if present and not yet uploaded
    if LATEST_MANIFEST.exists():
        manifest = json.loads(LATEST_MANIFEST.read_text(encoding="utf-8"))
        mp4 = Path(manifest.get("video_path", ""))
        meta_p = Path(manifest.get("metadata_path", ""))
        if mp4.exists() and mp4.name not in uploaded_log:
            meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {
                "title": manifest.get("title", mp4.stem),
                "description": "ZeroManaHQ Cloud Studio #shorts",
                "tags": ["shorts"],
            }
            return [(mp4, meta)]

    pending: list[tuple[Path, dict[str, Any]]] = []
    for mp4_path in sorted(output_dir.glob("*.mp4")):
        if mp4_path.name in uploaded_log:
            continue
        meta_path = mp4_path.with_suffix(".json")
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        pending.append((mp4_path, meta))
    return pending


def resumable_upload(youtube: Any, mp4_path: Path, meta: dict[str, Any], privacy: str) -> str:
    """Upload a single Short via YouTube Data API v3 with chunked resumable upload."""
    body = {
        "snippet": {
            "title": str(meta.get("title", mp4_path.stem))[:100],
            "description": str(meta.get("description", "ZeroManaHQ Cloud Studio #shorts")),
            "tags": list(meta.get("tags", []))[:25],
            "categoryId": "24",  # Entertainment
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(mp4_path), chunksize=4 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    retries = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"[YouTube] Upload progress: {int(status.progress() * 100)}%")
        except HttpError as err:
            if err.resp.status not in RETRIABLE_STATUS_CODES or retries >= 5:
                raise
            retries += 1
            sleep_s = (2**retries) + random.uniform(0, 1)
            print(f"[YouTube] HTTP {err.resp.status} — retrying in {sleep_s:.1f}s...")
            time.sleep(sleep_s)

    return response["id"]


def main() -> None:
    load_dotenv_file(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(description="ZeroManaHQ Cloud Studio - YouTube Uploader")
    parser.add_argument("--dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory with .mp4 + .json pairs")
    parser.add_argument("--video", type=Path, default=None, help="Specific .mp4 path to upload")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true", help="Print upload plan without calling YouTube API")
    parser.add_argument("--execute", action="store_true", help="Explicit upload flag (enabled by default unless --dry-run)")
    args = parser.parse_args()

    log_path = args.dir / "uploaded_log.json"
    uploaded_log = load_uploaded_log(log_path)
    pending = resolve_target_videos(args.dir, args.video, uploaded_log)

    if not pending:
        print("[YouTube] No pending Shorts found to upload.")
        return

    for idx, (mp4_path, meta) in enumerate(pending[: args.limit], start=1):
        size_mb = mp4_path.stat().st_size / (1024 * 1024)
        print(f"  [{idx}] {mp4_path.name} ({size_mb:.2f} MB) -> {meta.get('title')!r} [privacy={args.privacy}]")

    if args.dry_run:
        print("[YouTube][DRY-RUN] Skipping live YouTube upload.")
        return

    youtube = get_youtube_service()
    if youtube is None:
        print(
            "[YouTube][SKIPPED] GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REFRESH_TOKEN not set. "
            "Run setup_oauth.py to configure OAuth 2.0."
        )
        return

    results: list[dict[str, Any]] = []
    for mp4_path, meta in pending[: args.limit]:
        video_id = resumable_upload(youtube, mp4_path, meta, args.privacy)
        url = f"https://www.youtube.com/watch?v={video_id}"
        print(f"[YouTube] Uploaded ({args.privacy}): {url}")
        uploaded_log[mp4_path.name] = {
            "video_id": video_id,
            "url": url,
            "privacy": args.privacy,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        save_uploaded_log(log_path, uploaded_log)
        results.append(uploaded_log[mp4_path.name])

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
