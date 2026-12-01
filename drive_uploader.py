"""ZeroManaHQ - Cloud Studio: Google Drive Uploader.

Uses OAuth 2.0 Refresh Token via google_auth.py (personal My Drive compatible;
never uses Service Accounts) to maintain:
  /ZeroManaHQ/scripts/
  /ZeroManaHQ/images/
  /ZeroManaHQ/videos/

Uploads the script JSON, generated PNGs, and final MP4, and returns the Drive file link.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from googleapiclient.http import MediaFileUpload

from google_auth import get_drive_service, load_dotenv_file

REPO_ROOT = Path(__file__).resolve().parent
CACHE_DIR = REPO_ROOT / "cache"
LATEST_MANIFEST = CACHE_DIR / "hermes_latest.json"


def find_or_create_folder(service: Any, name: str, parent_id: str | None = None) -> str:
    """Find an existing Drive folder by name under parent_id, or create it."""
    safe_name = name.replace("'", "\\'")
    query_parts = [
        f"name = '{safe_name}'",
        "mimeType = 'application/vnd.google-apps.folder'",
        "trashed = false",
    ]
    if parent_id:
        query_parts.append(f"'{parent_id}' in parents")

    res = service.files().list(
        q=" and ".join(query_parts),
        spaces="drive",
        fields="files(id, name)",
    ).execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]

    metadata: dict[str, Any] = {
        "name": name,
        "mimeType": "application/vnd.google-apps.folder",
    }
    if parent_id:
        metadata["parents"] = [parent_id]

    created = service.files().create(body=metadata, fields="id").execute()
    return created["id"]


def ensure_zeromanahq_folders(service: Any, root_folder_id: str | None = None) -> dict[str, str]:
    """Ensure /ZeroManaHQ/{scripts,images,videos} folder hierarchy exists."""
    base_id = root_folder_id or find_or_create_folder(service, "ZeroManaHQ")
    return {
        "root": base_id,
        "scripts": find_or_create_folder(service, "scripts", base_id),
        "images": find_or_create_folder(service, "images", base_id),
        "videos": find_or_create_folder(service, "videos", base_id),
    }


def upload_file(service: Any, local_path: Path, folder_id: str, mime_type: str) -> dict[str, str]:
    """Upload a local file to a specific Google Drive folder and return id + webViewLink."""
    file_metadata = {"name": local_path.name, "parents": [folder_id]}
    media = MediaFileUpload(str(local_path), mimetype=mime_type, resumable=True)
    uploaded = (
        service.files()
        .create(body=file_metadata, media_body=media, fields="id, webViewLink")
        .execute()
    )
    return {
        "id": uploaded["id"],
        "link": uploaded.get("webViewLink", f"https://drive.google.com/file/d/{uploaded['id']}/view"),
    }


def upload_latest_to_drive(video_path: Path | None = None, include_assets: bool = True) -> dict[str, Any]:
    """Upload the latest Hermes output video, script JSON, and PNGs to Google Drive."""
    load_dotenv_file(REPO_ROOT / ".env")
    manifest: dict[str, Any] = {}
    if LATEST_MANIFEST.exists():
        manifest = json.loads(LATEST_MANIFEST.read_text(encoding="utf-8"))

    target_video = video_path or (Path(manifest["video_path"]) if manifest.get("video_path") else None)
    if not target_video or not target_video.exists():
        raise FileNotFoundError("No rendered video found. Run hermes_agent.py first or pass --video.")

    service = get_drive_service()
    if service is None:
        print(
            "[Drive][SKIPPED] GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET / GOOGLE_REFRESH_TOKEN not set. "
            "Run setup_oauth.py to configure OAuth 2.0."
        )
        return {"status": "skipped_no_credentials", "video_path": str(target_video), "link": None}

    root_id = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "").strip() or None
    folders = ensure_zeromanahq_folders(service, root_id)

    video_res = upload_file(service, target_video, folders["videos"], "video/mp4")
    print(f"[Drive] Uploaded video to /ZeroManaHQ/videos/: {video_res['link']}")

    result: dict[str, Any] = {
        "status": "uploaded",
        "video_id": video_res["id"],
        "link": video_res["link"],
        "folders": folders,
    }

    if include_assets and manifest:
        script_candidates = [manifest.get("script_path", ""), manifest.get("metadata_path", "")]
        script_p = next((Path(p) for p in script_candidates if p and Path(p).exists()), None)
        if script_p is not None:
            mime = "application/json" if script_p.suffix.lower() == ".json" else "text/plain"
            s_res = upload_file(service, script_p, folders["scripts"], mime)
            result["script_link"] = s_res["link"]
            print(f"[Drive] Uploaded script to /ZeroManaHQ/scripts/: {s_res['link']}")

        image_links: list[str] = []
        slug = manifest.get("slug", target_video.stem)
        for img_str in manifest.get("image_paths", []):
            img_p = Path(img_str)
            if img_p.exists():
                # Prefix with slug in Drive if needed or upload directly
                i_res = upload_file(service, img_p, folders["images"], "image/png")
                image_links.append(i_res["link"])
        if image_links:
            result["image_links"] = image_links
            print(f"[Drive] Uploaded {len(image_links)} PNG(s) to /ZeroManaHQ/images/ (slug={slug}).")

    if LATEST_MANIFEST.exists():
        manifest["drive_video_link"] = video_res["link"]
        manifest["drive_video_id"] = video_res["id"]
        LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="ZeroManaHQ Cloud Studio - Google Drive Uploader")
    parser.add_argument("--video", type=Path, default=None, help="Path to .mp4 video (defaults to latest Hermes output)")
    parser.add_argument("--video-only", action="store_true", help="Upload only the final .mp4 without script/images")
    args = parser.parse_args()

    res = upload_latest_to_drive(video_path=args.video, include_assets=not args.video_only)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
