"""ZeroManaHQ Cloud Studio - Shared Google OAuth 2.0 Helper.

Uses separate refresh-token profiles for Google Drive/YouTube uploads and the
additional YouTube Studio/Analytics permissions. Avoids Service Accounts so
personal My Drive uploads never hit 403 storageQuotaExceeded.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app_paths import REPO_ROOT

TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/youtube.upload",
]
STUDIO_SCOPES = [
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
STUDIO_REFRESH_TOKEN_KEY = "GOOGLE_STUDIO_REFRESH_TOKEN"
TOKEN_PATH = REPO_ROOT / "token.json"
STUDIO_TOKEN_PATH = REPO_ROOT / "token_studio.json"

TOKEN_PROFILES = (
    (TOKEN_PATH, "GOOGLE_REFRESH_TOKEN", SCOPES),
    (STUDIO_TOKEN_PATH, STUDIO_REFRESH_TOKEN_KEY, STUDIO_SCOPES),
)


def load_dotenv_file(env_path: Path | None = None) -> None:
    """Load key=value pairs from .env without overriding existing environment variables."""
    target = env_path or (REPO_ROOT / ".env")
    if not target.exists():
        return
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def update_dotenv_keys(updates: dict[str, str], env_path: Path | None = None) -> None:
    """Update specified keys in .env while preserving unrelated keys and comments."""
    target = env_path or (REPO_ROOT / ".env")
    clean_updates = {k.strip(): v.strip() for k, v in updates.items() if k.strip() and v.strip()}
    if not clean_updates:
        return

    existing_lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    new_lines: list[str] = []
    seen: set[str] = set()

    for raw_line in existing_lines:
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and "=" in raw_line:
            key = raw_line.split("=", 1)[0].strip()
            if key in clean_updates:
                new_lines.append(f"{key}={clean_updates[key]}")
                os.environ[key] = clean_updates[key]
                seen.add(key)
                continue
        new_lines.append(raw_line)

    for key, value in clean_updates.items():
        if key not in seen:
            new_lines.append(f"{key}={value}")
            os.environ[key] = value

    target.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def _load_token_json(token_path: Path = TOKEN_PATH) -> dict[str, Any] | None:
    if not token_path.exists():
        return None
    try:
        data = json.loads(token_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("refresh_token") and data.get("client_id") and data.get("client_secret"):
            return data
    except Exception:
        pass
    return None


def has_oauth_config() -> bool:
    """Return True if Google OAuth credentials are configured via .env or token.json."""
    load_dotenv_file()
    has_env = bool(
        os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        and os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
        and any(os.environ.get(token_key, "").strip() for _, token_key, _ in TOKEN_PROFILES)
    )
    return has_env or any(_load_token_json(path) is not None for path, _, _ in TOKEN_PROFILES)


def get_oauth_credentials(scopes: list[str] | None = None) -> Credentials | None:
    """Build and refresh OAuth 2.0 Credentials from environment variables or token.json.

    Required environment variables (or token JSON fallback):
      - GOOGLE_CLIENT_ID
      - GOOGLE_CLIENT_SECRET
      - GOOGLE_REFRESH_TOKEN for Drive/YouTube upload, or
        GOOGLE_STUDIO_REFRESH_TOKEN for Studio/Analytics.
    """
    required_scopes = set(scopes or SCOPES)
    load_dotenv_file()
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    configured_profiles = False

    for token_path, refresh_key, profile_scopes in TOKEN_PROFILES:
        refresh_token = os.environ.get(refresh_key, "").strip()
        if client_id and client_secret and refresh_token:
            configured_profiles = True
            if required_scopes.issubset(profile_scopes):
                creds = Credentials(
                    token=None,
                    refresh_token=refresh_token,
                    token_uri=TOKEN_URI,
                    client_id=client_id,
                    client_secret=client_secret,
                    scopes=profile_scopes,
                )
                creds.refresh(Request())
                return creds

        token_data = _load_token_json(token_path)
        if not token_data:
            continue
        configured_profiles = True
        token_scopes = list(token_data.get("scopes") or profile_scopes)
        if not required_scopes.issubset(token_scopes):
            continue
        creds = Credentials(
            token=None,
            refresh_token=str(token_data["refresh_token"]).strip(),
            token_uri=TOKEN_URI,
            client_id=str(token_data["client_id"]).strip(),
            client_secret=str(token_data["client_secret"]).strip(),
            scopes=token_scopes,
        )
        creds.refresh(Request())
        return creds

    if configured_profiles:
        missing = ", ".join(sorted(required_scopes))
        profile_hint = " --profile studio" if required_scopes.issubset(STUDIO_SCOPES) else ""
        print(f"[OAuth] No configured token includes the required scope(s): {missing}. Run setup_oauth.py{profile_hint}.")
    return None


def get_oauth_scope_status() -> dict[str, Any]:
    """Inspect local OAuth credential scopes without making network requests."""
    configured = has_oauth_config()
    if not configured:
        return {
            "configured": False,
            "drive": False,
            "upload": False,
            "studio_manage": False,
            "analytics": False,
            "needs_reauth": False,
        }
    granted_scopes: set[str] = set()
    for token_path, refresh_key, profile_scopes in TOKEN_PROFILES:
        token_data = _load_token_json(token_path)
        if os.environ.get(refresh_key, "").strip():
            granted_scopes.update(profile_scopes)
        if token_data:
            granted_scopes.update(token_data.get("scopes") or profile_scopes)

    drive_ok = "https://www.googleapis.com/auth/drive.file" in granted_scopes
    studio_ok = "https://www.googleapis.com/auth/youtube.force-ssl" in granted_scopes
    upload_ok = studio_ok or "https://www.googleapis.com/auth/youtube.upload" in granted_scopes
    analytics_ok = "https://www.googleapis.com/auth/yt-analytics.readonly" in granted_scopes
    return {
        "configured": True,
        "drive": drive_ok,
        "upload": upload_ok,
        "studio_manage": studio_ok,
        "analytics": analytics_ok,
        "needs_reauth": not (studio_ok and analytics_ok),
    }


def get_drive_service() -> Any | None:
    """Return an authenticated Google Drive v3 service, or None if OAuth env vars are missing."""
    creds = get_oauth_credentials(["https://www.googleapis.com/auth/drive.file"])
    if creds is None:
        return None
    return build("drive", "v3", credentials=creds)


def get_youtube_service() -> Any | None:
    """Return an authenticated YouTube Data API v3 service (supports both legacy upload & full Studio tokens)."""
    creds = get_oauth_credentials(["https://www.googleapis.com/auth/youtube.force-ssl"])
    if creds is None:
        creds = get_oauth_credentials(["https://www.googleapis.com/auth/youtube.upload"])
    if creds is None:
        return None
    return build("youtube", "v3", credentials=creds)


def get_youtube_studio_service() -> Any | None:
    """Return a full read/write YouTube Data API v3 service (requires youtube.force-ssl scope)."""
    creds = get_oauth_credentials(["https://www.googleapis.com/auth/youtube.force-ssl"])
    if creds is None:
        return None
    return build("youtube", "v3", credentials=creds)


def get_youtube_analytics_service() -> Any | None:
    """Return an authenticated YouTube Analytics API v2 service (requires yt-analytics.readonly scope)."""
    creds = get_oauth_credentials(["https://www.googleapis.com/auth/yt-analytics.readonly"])
    if creds is None:
        return None
    return build("youtubeAnalytics", "v2", credentials=creds)
