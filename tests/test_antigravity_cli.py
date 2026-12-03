"""Unit tests for Antigravity CLI, creator scrubbing, letterbox detection, and franchise-neutral fallback."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hermes_agent import build_fallback_package
from media_pipeline import clean_topic_and_creators, scrub_creators
import antigravity_cli


def test_clean_topic_strips_instagram_creator_handles() -> None:
    cleaned, creators = clean_topic_and_creators("Video by sylver_ae", brand_name="ZEROMANAHQ")
    assert creators == ["sylver_ae"]
    assert "sylver_ae" not in cleaned.lower()
    assert cleaned == "ZEROMANAHQ Dark Anime Motivation"


def test_clean_topic_preserves_meaningful_subject() -> None:
    cleaned, creators = clean_topic_and_creators("Gojo Hollow Purple Edit by @anime_editor #gojo #jjk", brand_name="ZEROMANAHQ")
    assert creators == ["anime_editor"]
    assert cleaned == "Gojo Hollow Purple"


def test_scrub_creators_replaces_in_metadata_and_segments() -> None:
    composed = {
        "title": "Video by sylver_ae #Shorts",
        "description": "Edit by @sylver_ae",
        "tags": ["anime", "sylver_ae", "shorts"],
        "segments": [
            {"voice_en": "Credit to sylver_ae for the clip", "voice_hindi": "sylver_ae", "screen_text": "@sylver_ae"},
        ],
    }
    scrub_creators(composed, ["sylver_ae"], brand_name="ZEROMANAHQ")
    assert "sylver_ae" not in composed["title"].lower()
    assert "sylver_ae" not in composed["description"].lower()
    assert "sylver_ae" not in composed["tags"]
    assert composed["segments"][0]["screen_text"] == "ZEROMANAHQ"
    assert "ZEROMANAHQ" in composed["segments"][0]["voice_en"]


def test_fallback_package_is_franchise_neutral_for_non_black_clover() -> None:
    pkg = build_fallback_package("Sosuke Aizen Cold Mindset", "dark-anime-motivation")
    full_text = " ".join(s["voice_en"] for s in pkg["segments"]).lower()
    assert "zero magic" not in full_text
    assert "anti-magic" not in full_text


def test_fallback_package_keeps_black_clover_for_asta() -> None:
    pkg = build_fallback_package("Asta Never Gives Up", "dark-anime-motivation")
    full_text = " ".join(s["voice_en"] for s in pkg["segments"]).lower()
    assert "anti-magic" in full_text


def test_mcp_licensed_source_tool_schema_and_validation() -> None:
    from studio_mcp import call_mcp_tool, handle_mcp_message

    tools_resp = handle_mcp_message({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tools = tools_resp["result"]["tools"]
    tool = next((t for t in tools if t["name"] == "licensed_source_to_short_and_stage"), None)
    assert tool is not None
    assert len(tool["description"]) >= 100
    assert tool["inputSchema"]["required"] == ["url", "rights_confirmed"]
    assert "privacy" not in tool["inputSchema"]["properties"]

    bad_url = call_mcp_tool(
        "licensed_source_to_short_and_stage",
        {"url": "not-a-link", "rights_confirmed": True},
    )
    assert bad_url["ok"] is False
    assert bad_url["error_type"] == "validation_error"

    no_rights = call_mcp_tool(
        "licensed_source_to_short_and_stage",
        {"url": "https://instagram.com/reel/abc", "rights_confirmed": False},
    )
    assert no_rights["ok"] is False
    assert no_rights["error_type"] == "rights_confirmation_required"

    public_upload = call_mcp_tool(
        "licensed_source_to_short_and_stage",
        {"url": "https://instagram.com/reel/abc", "rights_confirmed": True, "privacy": "public"},
    )
    assert public_upload["ok"] is False
    assert public_upload["error_type"] == "validation_error"


def test_antigravity_cli_requires_rights_confirmation_before_processing(capsys) -> None:
    assert antigravity_cli.cmd_run(argparse.Namespace(confirm_rights=False)) == 2
    assert "own or are licensed" in capsys.readouterr().err


def test_antigravity_upload_requires_rights_confirmation_before_upload(capsys) -> None:
    assert antigravity_cli.cmd_upload(argparse.Namespace(confirm_rights=False)) == 2
    assert "own or are licensed" in capsys.readouterr().err


def test_antigravity_upload_is_private_and_unscheduled(monkeypatch, tmp_path) -> None:
    video = tmp_path / "short.mp4"
    video.write_bytes(b"video")
    command = []

    def fake_run(args, check):
        command.extend(args)
        return argparse.Namespace(returncode=0)

    monkeypatch.setattr(antigravity_cli.subprocess, "run", fake_run)
    result = antigravity_cli.cmd_upload(
        argparse.Namespace(video=str(video), confirm_rights=True)
    )
    assert result == 0
    assert command[command.index("--privacy") + 1] == "private"
    assert "--no-schedule" in command


def test_uploader_can_ignore_metadata_schedule(monkeypatch, tmp_path) -> None:
    import youtube_uploader

    class Request:
        def next_chunk(self):
            return None, {"id": "video-id"}

    class Videos:
        body = None

        def insert(self, **kwargs):
            self.body = kwargs["body"]
            return Request()

    class Youtube:
        def __init__(self):
            self.video_api = Videos()

        def videos(self):
            return self.video_api

    youtube = Youtube()
    monkeypatch.setattr(youtube_uploader, "MediaFileUpload", lambda *args, **kwargs: object())
    video = tmp_path / "short.mp4"
    video.write_bytes(b"video")

    youtube_uploader.resumable_upload(
        youtube,
        video,
        {"scheduled_at": "2026-12-10T12:00:00Z"},
        "private",
        honor_metadata_schedule=False,
    )

    assert youtube.video_api.body["status"]["privacyStatus"] == "private"
    assert "publishAt" not in youtube.video_api.body["status"]
