"""Safe, cost-free YouTube Shorts uploader for zeromanaHQ.

Reads .mp4 + .json pairs from output_shorts/ and uploads via YouTube Data API v3
using OAuth 2.0 Desktop credentials (never hardcoded). Runs in --dry-run mode
unless --execute is explicitly passed.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = REPO_ROOT / "export"
DEFAULT_CREDENTIALS = REPO_ROOT / "credentials.json"
DEFAULT_TOKEN = REPO_ROOT / "token.json"
RETRIABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def load_uploaded_log(log_path: Path) -> dict[str, Any]:
    """Load the record of already-uploaded video filenames."""
    if not log_path.exists():
        return {}
    return json.loads(log_path.read_text(encoding="utf-8"))


def save_uploaded_log(log_path: Path, data: dict[str, Any]) -> None:
    """Persist the uploaded video log atomically."""
    log_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def discover_pending_shorts(output_dir: Path, uploaded_log: dict[str, Any]) -> list[tuple[Path, dict[str, Any]]]:
    """Find .mp4 files with matching .json metadata that have not been uploaded yet."""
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


def get_authenticated_service(credentials_path: Path, token_path: Path) -> Any:
    """Authenticate with YouTube Data API v3 using OAuth 2.0 Desktop flow."""
    creds: Credentials | None = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not credentials_path.exists():
                raise FileNotFoundError(
                    f"Missing OAuth client file at {credentials_path}. "
                    "Download an OAuth Desktop Client JSON from Google Cloud Console "
                    "and save it there (it is gitignored)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
            print("Opening Google OAuth authorization in your browser...", flush=True)
            creds = flow.run_local_server(port=0, open_browser=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def resumable_upload(youtube: Any, mp4_path: Path, meta: dict[str, Any], privacy: str, publish_at: str | None) -> str:
    """Upload a single Short with chunked resumable upload and exponential backoff."""
    status_body: dict[str, Any] = {
        "privacyStatus": "private" if publish_at else privacy,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_body["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"],
            "tags": meta.get("tags", []),
            "categoryId": "24",  # Entertainment
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(mp4_path), chunksize=4 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    retries = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"  Upload progress: {int(status.progress() * 100)}%")
        except HttpError as err:
            if err.resp.status not in RETRIABLE_STATUS_CODES or retries >= 5:
                raise
            retries += 1
            sleep_s = (2**retries) + random.uniform(0, 1)
            print(f"  HTTP {err.resp.status} — retrying in {sleep_s:.1f}s...")
            time.sleep(sleep_s)

    return response["id"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Upload zeromanaHQ Shorts via YouTube Data API v3.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory with .mp4 and .json pairs")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--publish-at", type=str, default=None, help="ISO-8601 timestamp (e.g. 2026-12-01T19:00:00+05:30)")
    parser.add_argument("--execute", action="store_true", help="Actually perform the upload (default is dry-run)")
    parser.add_argument("--limit", type=int, default=1, help="Max videos to upload per run (default: 1)")
    args = parser.parse_args()

    log_path = args.dir / "uploaded_log.json"
    uploaded_log = load_uploaded_log(log_path)
    pending = discover_pending_shorts(args.dir, uploaded_log)

    if not pending:
        print("No pending Shorts found in", args.dir)
        return

    print(f"Found {len(pending)} pending Short(s) in {args.dir}:")
    for idx, (mp4_path, meta) in enumerate(pending[: args.limit], start=1):
        size_mb = mp4_path.stat().st_size / (1024 * 1024)
        print(f"  [{idx}] {mp4_path.name} ({size_mb:.2f} MB) -> {meta['title']!r} [privacy={args.privacy}]")

    if not args.execute:
        print("\n[DRY-RUN] No files uploaded and no Google account connected.")
        print("Pass --execute after placing credentials.json in", DEFAULT_CREDENTIALS)
        return

    creds_path = Path(os.environ.get("YOUTUBE_CREDENTIALS_PATH", DEFAULT_CREDENTIALS))
    token_path = Path(os.environ.get("YOUTUBE_TOKEN_PATH", DEFAULT_TOKEN))
    youtube = get_authenticated_service(creds_path, token_path)

    for mp4_path, meta in pending[: args.limit]:
        print(f"\nUploading {mp4_path.name}...")
        video_id = resumable_upload(youtube, mp4_path, meta, args.privacy, args.publish_at)
        print(f"  Uploaded! Video ID: {video_id} (https://youtu.be/{video_id})")
        uploaded_log[mp4_path.name] = {
            "video_id": video_id,
            "title": meta["title"],
            "privacy": "private" if args.publish_at else args.privacy,
            "publish_at": args.publish_at,
        }
        save_uploaded_log(log_path, uploaded_log)


if __name__ == "__main__":
    main()
