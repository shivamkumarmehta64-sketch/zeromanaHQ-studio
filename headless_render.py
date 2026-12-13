"""Headless render adapter for CPU-first GitHub Actions use."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def build_rights_manifest(
    asset_paths: list[Path],
    provenance_records: list[dict[str, Any]],
    verification_date: str,
    script_provider: str = "unrecorded",
) -> dict[str, Any]:
    """Keep provenance explicit; generated assets remain blocked until rights are verified."""
    records_by_filename = {
        str(record.get("filename")): record
        for record in provenance_records
        if isinstance(record, dict) and record.get("filename")
    }
    assets = []
    for path in asset_paths:
        if not path.is_file():
            continue
        record = records_by_filename.get(path.name, {})
        asset_type = record.get("assetType")
        if asset_type == "voiceover":
            asset_type = "audio"
        assets.append({
            "filename": path.name,
            "originalUrl": record.get("originalUrl") or f"generated://zeromanahq/{path.name}",
            "sourceProvider": record.get("sourceProvider") or "unrecorded-provider",
            "model": record.get("model") or "unrecorded-model",
            "assetType": asset_type or (
                "voiceover" if "voice" in path.name.lower() else "audio" if path.suffix.lower() in {".mp3", ".wav", ".m4a"} else "image"
            ),
            "ownershipCategory": "unverified",
            "licenceName": record.get("licenceName") or "Rights review required",
            "licenceUrl": record.get("licenceUrl") or "",
            "attributionRequired": False,
            "attributionText": "",
            "verificationDate": verification_date,
            "verificationStatus": "unverified",
        })
    return {
        "version": 2,
        "verificationStatus": "review_required",
        "scriptGenerationProvider": script_provider,
        "assets": assets,
    }


def build_review_report(
    manifest: dict[str, Any],
    qc: dict[str, Any],
    metadata: dict[str, Any],
    video_path: Path,
) -> dict[str, Any]:
    technical = qc.get("technical") or {}
    voice_path = Path(str(manifest.get("voice_path") or ""))
    provenance_records = manifest.get("asset_provenance")
    if not isinstance(provenance_records, list):
        provenance_records = []
    voice_providers = {
        str(record.get("sourceProvider") or "").lower()
        for record in provenance_records
        if isinstance(record, dict) and record.get("assetType") == "voiceover"
    }
    has_speech_provenance = any(
        provider and "silence" not in provider and "unrecorded" not in provider
        for provider in voice_providers
    )
    has_voiceover = voice_path.is_file() and bool(technical.get("has_audio")) and has_speech_provenance
    duration = float(technical.get("duration") or 0)
    score = round(float(qc.get("overall_score") or 0) * 10, 1)
    technical_passed = (
        video_path.is_file()
        and technical.get("width") == 1080
        and technical.get("height") == 1920
        and duration >= 3
        and has_voiceover
        and qc.get("publish_ready") is True
    )
    return {
        "outcomeCode": "AWAITING_RIGHTS_REVIEW",
        "youtubeTitle": str(metadata.get("title") or manifest.get("title") or "")[:100],
        "youtubeDescription": str(metadata.get("description") or ""),
        "youtubeTags": metadata.get("tags") if isinstance(metadata.get("tags"), list) else [],
        "animeTitle": str(manifest.get("topic") or manifest.get("title") or ""),
        "formatId": "zeromana_ai_recreate",
        "hasVoiceover": has_voiceover,
        "voiceDurationSec": duration if has_voiceover else 0,
        "technicalQualityPassed": technical_passed,
        "compositeQualityScore": score,
        "criticScore": score,
        "technicalIssues": [] if technical_passed else ["Render did not satisfy technical/QC requirements."],
        "rightsStatus": "review_required",
        "rightsBlockers": [
            f"Verify rights for {record.get('filename', 'render asset')} "
            f"({record.get('sourceProvider', 'provider not recorded')}; "
            f"{record.get('model', 'model not recorded')})."
            for record in provenance_records
            if isinstance(record, dict)
        ] or ["Verify provider/model, voice, and soundtrack terms before any upload."],
        "renderer": "zeromanaHQ-studio",
        "reviewedAt": datetime.now(timezone.utc).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Short and package its review artifacts.")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--style", default="dark-anime-motivation")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    parser.add_argument("--mode", choices=["ai-recreate", "manga-to-short"], default="ai-recreate")
    parser.add_argument("--input", type=Path, help="Required manga source for manga-to-short mode.")
    args = parser.parse_args()

    if args.mode == "manga-to-short" and (args.input is None or not args.input.is_file()):
        parser.error("--input must point to a readable manga source for manga-to-short mode.")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    from quality_rater import rate_video_three_stages
    from transformer_agent import run_transformer
    from hermes_agent import get_ffmpeg_exe

    result = run_transformer(
        topic=args.topic,
        mode=args.mode,
        input_video=args.input,
        style=args.style,
        audio_mode="hindi-tts",
        bgm="auto",
    )
    video_source = Path(str(result.get("video_path") or ""))
    thumbnail_source = Path(str(result.get("thumbnail_path") or ""))
    metadata_source = Path(str(result.get("metadata_path") or ""))
    if not video_source.is_file() or not thumbnail_source.is_file() or not metadata_source.is_file():
        raise RuntimeError("Renderer completed without an MP4, thumbnail, and metadata file.")

    video_path = output_dir / "short-latest.mp4"
    thumbnail_path = output_dir / "thumbnail-latest.jpg"
    shutil.copy2(video_source, video_path)
    shutil.copy2(thumbnail_source, thumbnail_path)

    for source_key, output_name in (
        ("ass_path", "captions.ass"),
        ("script_txt_path", "script.txt"),
        ("metadata_path", "video-metadata.json"),
    ):
        source = Path(str(result.get(source_key) or ""))
        if source.is_file():
            shutil.copy2(source, output_dir / output_name)

    source_assets = [Path(p) for p in result.get("image_paths", [])]
    voice_source = Path(str(result.get("voice_path") or ""))
    if voice_source.is_file():
        source_assets.append(voice_source)
    bgm_source = Path(str(result.get("bgm_path") or ""))
    if bgm_source.is_file():
        source_assets.append(bgm_source)
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(exist_ok=True)
    for source in source_assets:
        if source.is_file():
            shutil.copy2(source, assets_dir / source.name)

    metadata = json.loads(metadata_source.read_text(encoding="utf-8"))
    qc = rate_video_three_stages(video_path, get_ffmpeg_exe(), args.topic)
    report = build_review_report(result, qc, metadata, video_path)
    rights_manifest = build_rights_manifest(
        source_assets,
        result.get("asset_provenance", []) if isinstance(result.get("asset_provenance"), list) else [],
        datetime.now(timezone.utc).date().isoformat(),
        str(result.get("script_provenance") or "unrecorded"),
    )

    (output_dir / "review-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "asset-rights-manifest.json").write_text(
        json.dumps(rights_manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "renderer-manifest.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"video": str(video_path), "report": report}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"headless render failed: {exc}", file=sys.stderr)
        raise
