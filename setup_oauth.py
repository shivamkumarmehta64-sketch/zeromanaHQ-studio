"""ZeroManaHQ Cloud Studio - One-Time OAuth 2.0 Refresh Token Setup Helper.

Run this script once locally to authorize Google Drive (drive.file), YouTube Studio
management (youtube.force-ssl), and YouTube Analytics (yt-analytics.readonly)
to obtain your GOOGLE_REFRESH_TOKEN for GitHub Secrets and .env.

Usage:
  python setup_oauth.py
  python setup_oauth.py --credentials path/to/credentials.json
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

from app_paths import REPO_ROOT
from google_auth import SCOPES, TOKEN_PATH, load_dotenv_file, update_dotenv_keys

DEFAULT_CREDENTIALS = REPO_ROOT / "credentials.json"


def main() -> None:
    load_dotenv_file()
    parser = argparse.ArgumentParser(
        description="Generate a Google OAuth 2.0 Refresh Token for ZeroManaHQ Cloud Studio."
    )
    parser.add_argument(
        "--credentials",
        type=Path,
        default=DEFAULT_CREDENTIALS,
        help="Path to OAuth 2.0 Desktop Client credentials.json",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local callback port (0 picks a free port automatically)",
    )
    args = parser.parse_args()

    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()

    if args.credentials.exists():
        flow = InstalledAppFlow.from_client_secrets_file(str(args.credentials), SCOPES)
    elif client_id and client_secret:
        client_config = {
            "installed": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }
        flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
    else:
        raise FileNotFoundError(
            f"Could not find {args.credentials} and GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are not set.\n"
            "Download an OAuth 2.0 Desktop Client JSON from Google Cloud Console as credentials.json "
            "or set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env."
        )

    print("Opening browser for Google OAuth consent (Drive + YouTube Studio + Analytics scopes)...")
    creds = flow.run_local_server(
        port=args.port,
        access_type="offline",
        prompt="consent",
        open_browser=True,
    )

    if not creds.refresh_token:
        raise RuntimeError(
            "Google did not return a refresh_token. "
            "Revoke app access at https://myaccount.google.com/permissions and re-run setup_oauth.py."
        )

    update_dotenv_keys({
        "GOOGLE_CLIENT_ID": creds.client_id,
        "GOOGLE_CLIENT_SECRET": creds.client_secret,
        "GOOGLE_REFRESH_TOKEN": creds.refresh_token,
    })
    TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    print("\n=== OAuth Setup Complete ===")
    print("Saved credentials to .env and token.json.")
    print("If you also use GitHub Actions, add these 3 values to GitHub Repository Secrets:")
    print(f"GOOGLE_CLIENT_ID={creds.client_id}")
    print(f"GOOGLE_CLIENT_SECRET={creds.client_secret}")
    print(f"GOOGLE_REFRESH_TOKEN={creds.refresh_token}")


if __name__ == "__main__":
    main()
