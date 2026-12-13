from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from headless_render import build_review_report, build_rights_manifest


class HeadlessRenderContractTests(unittest.TestCase):
    def test_review_report_requires_vertical_video_voiceover_and_passing_qc(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            video = root / "short.mp4"
            voice = root / "voice.mp3"
            video.touch()
            voice.touch()

            report = build_review_report(
                {
                    "voice_path": str(voice),
                    "topic": "Test topic",
                    "asset_provenance": [{
                        "assetType": "voiceover",
                        "sourceProvider": "Microsoft Edge TTS",
                    }],
                },
                {
                    "overall_score": 8.2,
                    "publish_ready": True,
                    "technical": {
                        "width": 1080,
                        "height": 1920,
                        "duration": 12.5,
                        "has_audio": True,
                    },
                },
                {"title": "Test title"},
                video,
            )

            self.assertTrue(report["technicalQualityPassed"])
            self.assertEqual(report["compositeQualityScore"], 82)
            self.assertEqual(report["rightsStatus"], "review_required")

    def test_review_report_fails_when_audio_or_dimensions_are_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "short.mp4"
            video.touch()
            report = build_review_report(
                {"voice_path": "", "asset_provenance": []},
                {
                    "overall_score": 9,
                    "publish_ready": True,
                    "technical": {
                        "width": 1920,
                        "height": 1080,
                        "duration": 12,
                        "has_audio": False,
                    },
                },
                {},
                video,
            )

            self.assertFalse(report["hasVoiceover"])
            self.assertFalse(report["technicalQualityPassed"])

    def test_silence_fallback_is_not_reported_as_voiceover(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            video = Path(temp_dir) / "short.mp4"
            voice = Path(temp_dir) / "voice.mp3"
            video.touch()
            voice.touch()

            report = build_review_report(
                {
                    "voice_path": str(voice),
                    "asset_provenance": [{
                        "assetType": "voiceover",
                        "sourceProvider": "offline silence fallback",
                    }],
                },
                {
                    "overall_score": 9,
                    "publish_ready": True,
                    "technical": {
                        "width": 1080,
                        "height": 1920,
                        "duration": 12,
                        "has_audio": True,
                    },
                },
                {},
                video,
            )

            self.assertFalse(report["hasVoiceover"])
            self.assertFalse(report["technicalQualityPassed"])

    def test_rights_manifest_never_claims_unverified_assets_are_cleared(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            image = Path(temp_dir) / "panel.png"
            image.touch()

            manifest = build_rights_manifest(
                [image],
                [{
                    "filename": "panel.png",
                    "sourceProvider": "local procedural art",
                    "model": "procedural-manga-frame-v1",
                    "assetType": "image",
                    "licenceName": "Rights review required",
                }],
                "2026-01-01",
                "gemini:gemini-flash-latest",
            )

            self.assertEqual(manifest["verificationStatus"], "review_required")
            self.assertEqual(manifest["scriptGenerationProvider"], "gemini:gemini-flash-latest")
            self.assertTrue(manifest["assets"])
            self.assertTrue(all(asset["verificationStatus"] == "unverified" for asset in manifest["assets"]))
            self.assertTrue(all(asset["licenceName"] == "Rights review required" for asset in manifest["assets"]))
            self.assertEqual(manifest["assets"][0]["sourceProvider"], "local procedural art")
            self.assertEqual(manifest["assets"][0]["model"], "procedural-manga-frame-v1")
            self.assertEqual(manifest["assets"][0]["assetType"], "image")

    def test_voiceover_maps_to_supported_audio_rights_type(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            voice = Path(temp_dir) / "voice.mp3"
            voice.touch()

            manifest = build_rights_manifest(
                [voice],
                [{"filename": voice.name, "assetType": "voiceover", "sourceProvider": "Edge TTS"}],
                "2026-01-01",
            )

            self.assertEqual(manifest["assets"][0]["assetType"], "audio")

    def test_rights_manifest_fails_closed_when_provenance_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            image = Path(temp_dir) / "panel.png"
            image.touch()

            manifest = build_rights_manifest([image], [], "2026-01-01")

            self.assertEqual(manifest["assets"][0]["sourceProvider"], "unrecorded-provider")
            self.assertEqual(manifest["assets"][0]["verificationStatus"], "unverified")


if __name__ == "__main__":
    unittest.main()
