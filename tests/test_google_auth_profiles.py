from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import google_auth
import setup_oauth


class GoogleAuthProfileTests(unittest.TestCase):
    def test_oauth_scope_sets_are_separated(self) -> None:
        self.assertEqual(
            set(google_auth.SCOPES),
            {
                "https://www.googleapis.com/auth/drive.file",
                "https://www.googleapis.com/auth/youtube.upload",
            },
        )
        self.assertEqual(
            set(google_auth.STUDIO_SCOPES),
            {
                "https://www.googleapis.com/auth/youtube.force-ssl",
                "https://www.googleapis.com/auth/yt-analytics.readonly",
            },
        )
        self.assertTrue(set(google_auth.SCOPES).isdisjoint(google_auth.STUDIO_SCOPES))

    def test_credentials_use_the_matching_refresh_token_profile(self) -> None:
        env = {
            "GOOGLE_CLIENT_ID": "client-id",
            "GOOGLE_CLIENT_SECRET": "client-secret",
            "GOOGLE_REFRESH_TOKEN": "standard-refresh",
            "GOOGLE_STUDIO_REFRESH_TOKEN": "studio-refresh",
        }
        fake_credentials = Mock()
        with (
            patch.dict(os.environ, env, clear=True),
            patch("google_auth.load_dotenv_file"),
            patch("google_auth._load_token_json", return_value=None),
            patch("google_auth.Credentials", return_value=fake_credentials) as credentials_factory,
            patch("google_auth.Request"),
        ):
            standard = google_auth.get_oauth_credentials([google_auth.SCOPES[0]])
            self.assertIs(standard, fake_credentials)
            self.assertEqual(credentials_factory.call_args.kwargs["refresh_token"], "standard-refresh")
            self.assertEqual(credentials_factory.call_args.kwargs["scopes"], google_auth.SCOPES)

            studio = google_auth.get_oauth_credentials([google_auth.STUDIO_SCOPES[0]])
            self.assertIs(studio, fake_credentials)
            self.assertEqual(credentials_factory.call_args.kwargs["refresh_token"], "studio-refresh")
            self.assertEqual(credentials_factory.call_args.kwargs["scopes"], google_auth.STUDIO_SCOPES)

    def test_scope_status_combines_profiles_without_overclaiming_access(self) -> None:
        env = {
            "GOOGLE_CLIENT_ID": "client-id",
            "GOOGLE_CLIENT_SECRET": "client-secret",
            "GOOGLE_REFRESH_TOKEN": "standard-refresh",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch("google_auth.load_dotenv_file"),
            patch("google_auth._load_token_json", return_value=None),
        ):
            standard_status = google_auth.get_oauth_scope_status()
            self.assertTrue(standard_status["drive"])
            self.assertTrue(standard_status["upload"])
            self.assertFalse(standard_status["studio_manage"])
            self.assertFalse(standard_status["analytics"])
            self.assertTrue(standard_status["needs_reauth"])

            os.environ["GOOGLE_STUDIO_REFRESH_TOKEN"] = "studio-refresh"
            full_status = google_auth.get_oauth_scope_status()
            self.assertTrue(full_status["studio_manage"])
            self.assertTrue(full_status["analytics"])
            self.assertFalse(full_status["needs_reauth"])

    def test_missing_studio_profile_reports_the_correct_setup_command(self) -> None:
        env = {
            "GOOGLE_CLIENT_ID": "client-id",
            "GOOGLE_CLIENT_SECRET": "client-secret",
            "GOOGLE_REFRESH_TOKEN": "standard-refresh",
        }
        output = io.StringIO()
        with (
            patch.dict(os.environ, env, clear=True),
            patch("google_auth.load_dotenv_file"),
            patch("google_auth._load_token_json", return_value=None),
            redirect_stdout(output),
        ):
            credentials = google_auth.get_oauth_credentials([google_auth.STUDIO_SCOPES[0]])

        self.assertIsNone(credentials)
        self.assertIn("setup_oauth.py --profile studio", output.getvalue())

    def test_setup_oauth_saves_each_profile_without_printing_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            standard_path = root / "token.json"
            studio_path = root / "token_studio.json"
            missing_credentials = root / "missing-client.json"

            for profile, expected_scopes, expected_path, refresh_key in (
                ("standard", google_auth.SCOPES, standard_path, "GOOGLE_REFRESH_TOKEN"),
                ("studio", google_auth.STUDIO_SCOPES, studio_path, google_auth.STUDIO_REFRESH_TOKEN_KEY),
            ):
                flow = Mock()
                flow.run_local_server.return_value = SimpleNamespace(
                    client_id="fake-client-id",
                    client_secret="fake-client-secret",
                    refresh_token="fake-refresh-token",
                    to_json=lambda: '{"refresh_token":"fake-refresh-token"}',
                )
                output = io.StringIO()
                with (
                    self.subTest(profile=profile),
                    patch.dict(
                        os.environ,
                        {"GOOGLE_CLIENT_ID": "fake-client-id", "GOOGLE_CLIENT_SECRET": "fake-client-secret"},
                        clear=True,
                    ),
                    patch("setup_oauth.load_dotenv_file"),
                    patch("setup_oauth.DEFAULT_CREDENTIALS", missing_credentials),
                    patch("setup_oauth.TOKEN_PATH", standard_path),
                    patch("setup_oauth.STUDIO_TOKEN_PATH", studio_path),
                    patch("setup_oauth.InstalledAppFlow.from_client_config", return_value=flow) as flow_factory,
                    patch("setup_oauth.update_dotenv_keys") as update_env,
                    patch("sys.argv", ["setup_oauth.py", "--profile", profile]),
                    redirect_stdout(output),
                ):
                    setup_oauth.main()

                self.assertEqual(flow_factory.call_args.args[1], expected_scopes)
                self.assertEqual(update_env.call_args.args[0][refresh_key], "fake-refresh-token")
                self.assertTrue(expected_path.exists())
                self.assertNotIn("fake-client-secret", output.getvalue())
                self.assertNotIn("fake-refresh-token", output.getvalue())


if __name__ == "__main__":
    unittest.main()
