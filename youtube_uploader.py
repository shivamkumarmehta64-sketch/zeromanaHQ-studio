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

from app_paths import REPO_ROOT
from google_auth import get_youtube_service, load_dotenv_file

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


def _normalize_publish_at(raw_ts: str) -> str:
    """Normalize local/ISO datetime strings into RFC3339 UTC timestamp for YouTube publishAt."""
    txt = str(raw_ts or "").strip()
    if not txt:
        return ""
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return txt if txt.endswith("Z") else f"{txt}Z"


def resumable_upload(
    youtube: Any,
    mp4_path: Path,
    meta: dict[str, Any],
    privacy: str,
    publish_at: str = "",
    honor_metadata_schedule: bool = True,
) -> str:
    """Upload a single Short via YouTube Data API v3 with chunked resumable upload."""
    metadata_schedule = str(meta.get("scheduled_at", "")) if honor_metadata_schedule else ""
    publish_iso = _normalize_publish_at(publish_at or metadata_schedule)
    desc = str(meta.get("description", "ZeroManaHQ Cloud Studio #shorts")).strip()
    related = str(meta.get("related_video_url", "")).strip()
    if related and related not in desc:
        desc = f"{desc}\n\nWatch Full / Related: {related}"

    status_obj: dict[str, Any] = {
        "privacyStatus": "private" if publish_iso else privacy,
        "selfDeclaredMadeForKids": False,
    }
    if publish_iso:
        status_obj["publishAt"] = publish_iso

    body = {
        "snippet": {
            "title": str(meta.get("title", mp4_path.stem))[:100],
            "description": desc,
            "tags": list(meta.get("tags", []))[:25],
            "categoryId": "24",  # Entertainment
        },
        "status": status_obj,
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
    parser.add_argument("--publish-at", default="", help="ISO-8601 UTC timestamp for scheduled publish (forces private)")
    parser.add_argument("--no-schedule", action="store_true", help="Ignore scheduled_at in video metadata and upload without a publish time")
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true", help="Print upload plan without calling YouTube API")
    parser.add_argument("--execute", action="store_true", help="Explicit upload flag (enabled by default unless --dry-run)")
    args = parser.parse_args()
    if args.no_schedule and args.publish_at:
        parser.error("--no-schedule cannot be combined with --publish-at")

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
        metadata_schedule = "" if args.no_schedule else str(meta.get("scheduled_at", ""))
        publish_iso = _normalize_publish_at(args.publish_at or metadata_schedule)
        video_id = resumable_upload(
            youtube,
            mp4_path,
            meta,
            args.privacy,
            publish_at=publish_iso,
            honor_metadata_schedule=not args.no_schedule,
        )
        url = f"https://www.youtube.com/watch?v={video_id}"
        eff_privacy = f"scheduled ({publish_iso})" if publish_iso else args.privacy
        print(f"[YouTube] Uploaded ({eff_privacy}): {url}")

        # Attach custom thumbnail if available (improves Browse/Search CTR)
        thumb_candidates = [
            Path(str(meta.get("custom_thumb_path", ""))) if meta.get("custom_thumb_path") else None,
            Path(str(meta.get("thumbnail_path", ""))) if meta.get("thumbnail_path") else None,
            mp4_path.parent / f"{mp4_path.stem}_thumb.jpg",
        ]
        thumb_file = next((p for p in thumb_candidates if p and p.exists()), None)
        thumb_uploaded = False
        if thumb_file is not None:
            try:
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(thumb_file), mimetype="image/jpeg"),
                ).execute()
                thumb_uploaded = True
                print(f"[YouTube] Attached custom thumbnail -> {thumb_file.name}")
            except HttpError as thumb_err:
                print(f"[YouTube] Thumbnail skipped (verify channel if 403): {thumb_err}")

        uploaded_log[mp4_path.name] = {
            "video_id": video_id,
            "url": url,
            "privacy": "private" if publish_iso else args.privacy,
            "scheduled_at": publish_iso,
            "thumbnail_uploaded": thumb_uploaded,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        save_uploaded_log(log_path, uploaded_log)
        results.append(uploaded_log[mp4_path.name])

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
