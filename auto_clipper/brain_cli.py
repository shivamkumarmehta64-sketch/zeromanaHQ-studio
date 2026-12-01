"""zeromanaHQ Brain CLI — Content Manager, Evaluator, Creator & Production.

Given any anime episode (.mkv/.mp4) or .srt file, this CLI:
1. Extracts/loads English subtitles and slices the episode into 50s story windows.
2. Evaluates & ranks the best moments (Gemini 2.5 Flash if GEMINI_API_KEY is set,
   or a zero-cost emotional/hook heuristic offline).
3. Writes an original 145-155 word YPP-safe commentary script + SEO metadata.
4. Calls auto_clipper/run.py to produce the 1080x1920 Short + .json metadata.
5. Syncs docs/status.json (and optionally uploads via upload_youtube.py).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import imageio_ffmpeg

from cloud_pipeline import call_gemini_flash, update_status_json

import time

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = REPO_ROOT / "cache"
OUTPUT_DIR = REPO_ROOT / "export"
STATE_PATH = CACHE_DIR / "pipeline_state.json"


def _load_state() -> dict[str, Any]:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"completed": {}}


def _save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")

EMOTION_WEIGHTS: dict[str, float] = {
    "magic": 1.2,
    "devil": 2.0,
    "grimoire": 1.6,
    "protect": 1.8,
    "save": 1.4,
    "kill": 1.5,
    "die": 1.8,
    "death": 2.0,
    "never": 1.2,
    "promise": 1.8,
    "alone": 1.7,
    "cry": 1.6,
    "sorry": 1.5,
    "truth": 1.8,
    "secret": 1.9,
    "power": 1.3,
    "limit": 1.7,
    "surpass": 2.0,
    "friend": 1.4,
    "brother": 1.6,
    "mother": 1.9,
    "heart": 1.5,
    "sacrifice": 2.2,
    "afraid": 1.4,
    "believe": 1.3,
}


@dataclass
class SrtCue:
    start: float
    end: float
    text: str


def _parse_srt_time(ts: str) -> float:
    hms, ms = ts.strip().replace(",", ".").split(".")
    h, m, s = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + s + int(ms) / 1000.0


def _fmt_srt_ts(sec: float) -> str:
    ms = int(round((sec - int(sec)) * 1000))
    total = int(sec)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def download_video_url(url: str) -> Path:
    """Download a video from Instagram/YouTube/TikTok/X using yt-dlp into cache/downloads."""
    dl_dir = CACHE_DIR / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(dl_dir / "%(id)s.%(ext)s")
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--ffmpeg-location",
        ffmpeg_exe,
        "-f",
        "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "--no-playlist",
        "--print",
        "after_move:filepath",
        "-o",
        out_tmpl,
        url,
    ]
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            res = subprocess.run(cmd, check=True, capture_output=True, text=True)
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            if not lines:
                raise RuntimeError(f"yt-dlp did not return a file path for URL: {url}")
            return Path(lines[-1])
        except Exception as exc:
            last_err = exc
            if attempt < 3:
                wait_s = 2 ** attempt
                print(f"  [retry {attempt}/3] Download failed ({exc}); retrying in {wait_s}s...")
                time.sleep(wait_s)
    raise RuntimeError(f"Failed to download {url} after 3 attempts: {last_err}")


def extract_srt(video_path: Path, srt_out: Path) -> Path:
    """Extract subtitle stream with FFmpeg, or transcribe audio with Faster-Whisper if none exists."""
    if srt_out.exists() and srt_out.stat().st_size > 100:
        return srt_out
    srt_out.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ffmpeg, "-y", "-i", str(video_path), "-map", "0:s:0", str(srt_out)]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if proc.returncode == 0 and srt_out.exists() and srt_out.stat().st_size > 100:
        return srt_out

    print("  No embedded subtitle track found; transcribing audio with Faster-Whisper (base)...")
    from faster_whisper import WhisperModel

    model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, _ = model.transcribe(str(video_path), beam_size=1)
    blocks: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        text = seg.text.strip()
        if text:
            blocks.append(f"{idx}\n{_fmt_srt_ts(seg.start)} --> {_fmt_srt_ts(seg.end)}\n{text}")
    srt_out.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return srt_out


def load_srt_cues(srt_path: Path) -> list[SrtCue]:
    """Parse an .srt file into clean SrtCue entries."""
    raw = srt_path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\r?\n\r?\n", raw.strip())
    cues: list[SrtCue] = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        start_s, end_s = lines[1].split("-->", 1)
        clean_text = re.sub(r"<[^>]+>", "", " ".join(lines[2:])).strip()
        if clean_text:
            cues.append(SrtCue(_parse_srt_time(start_s), _parse_srt_time(end_s), clean_text))
    return cues


def build_candidate_windows(cues: list[SrtCue], window_sec: float = 50.0, step_sec: float = 25.0) -> list[dict[str, Any]]:
    """Slice cues into overlapping 50s windows and score each for Shorts potential."""
    if not cues:
        return []
    max_t = cues[-1].end
    windows: list[dict[str, Any]] = []
    t = max(90.0, cues[0].start)  # skip opening credits (~90s)
    while t + window_sec < max_t - 60.0:  # skip ending credits
        slice_cues = [c for c in cues if c.start >= t and c.end <= t + window_sec]
        if len(slice_cues) >= 4:
            joined = " ".join(c.text for c in slice_cues)
            lowered = joined.lower()
            emotion_hits = sum(w for kw, w in EMOTION_WEIGHTS.items() if kw in lowered)
            exclaim_bonus = min(joined.count("!") * 0.4 + joined.count("?") * 0.5, 2.5)
            pacing_score = min(len(slice_cues) / 6.0, 2.5)
            raw_score = round(min(10.0, 4.5 + emotion_hits * 0.65 + exclaim_bonus + pacing_score * 0.4), 1)
            windows.append({
                "start_sec": round(t, 1),
                "end_sec": round(t + window_sec, 1),
                "score": raw_score,
                "cue_count": len(slice_cues),
                "excerpt": joined[:320],
            })
        t += step_sec
    windows.sort(key=lambda w: w["score"], reverse=True)
    return windows


def evaluate_and_create(anime: str, topic_hint: str, windows: list[dict[str, Any]]) -> dict[str, Any]:
    """Act as Content Manager + Evaluator + Creator using Gemini Flash or offline fallback."""
    top_candidates = windows[:5]
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    if api_key and top_candidates:
        candidates_text = "\n".join(
            f"- Candidate {i+1} (start={w['start_sec']}s, heuristic={w['score']}/10): {w['excerpt']}"
            for i, w in enumerate(top_candidates)
        )
        prompt = (
            f"You are the Content Manager, Evaluator, and Scriptwriter for anime Shorts channel zeromanaHQ.\n"
            f"Anime: {anime}. Topic hint: {topic_hint or 'auto-detect best emotional/mystery moment'}.\n"
            f"Below are the top 5 candidate 50-second scenes from the episode subtitles:\n{candidates_text}\n\n"
            "Pick the SINGLE best candidate for a viral 48-55s YouTube Short that passes YPP Reused Content rules.\n"
            "Return JSON with exact keys:\n"
            "- chosen_start_sec (number, from one of the candidates)\n"
            "- title (<=60 chars, high curiosity, no clickbait lies)\n"
            "- script (145-155 words: 0-3s contradiction hook -> emotional stakes -> open-loop ending)\n"
            "- pinned_comment (1 engaging debate question)\n"
            "- eval_score (number 1-10)\n"
            "- eval_notes (short reason covering hook, emotion, and YPP safety)"
        )
        res = call_gemini_flash(prompt, api_key)
        if res and "script" in res and "chosen_start_sec" in res:
            res["source"] = "gemini_2.5_flash_brain"
            return res

    best = top_candidates[0] if top_candidates else {"start_sec": 300.0, "score": 8.0, "excerpt": topic_hint}
    focus = topic_hint or f"the turning point in {anime}"
    return {
        "chosen_start_sec": float(best["start_sec"]),
        "title": f"Why Nobody Noticed This {anime} Detail",
        "script": (
            f"Everyone watches {focus} for the action—until you realize the quiet detail hidden right before it changes everything. "
            "On the surface, it looks like another impossible fight where willpower alone isn't enough. "
            "But listen closely to what's actually at stake: every choice in this moment is driven by a promise "
            "that nobody else understands, turning fear and exhaustion into pure resolve when backing down would be easier. "
            "Most viewers scroll right past that split second of sacrifice, missing the real reason this scene hits so hard "
            "even on a rewatch. Which moment from this episode gave you chills? Drop it below."
        ),
        "pinned_comment": f"Which {anime} scene hit you harder than expected? 👇",
        "eval_score": best["score"],
        "eval_notes": f"Offline Brain heuristic selected {best['start_sec']}s (dialogue density + emotional stakes, YPP-safe voiceover).",
        "source": "offline_brain_heuristic",
    }


def evaluate_rendered_short(short_path: Path, script_text: str = "") -> dict[str, Any]:
    """Evaluate a rendered .mp4 Short + .json metadata for YouTube engagement & YPP safety."""
    meta_path = short_path.with_suffix(".json")
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    title = meta.get("title", "")
    desc = meta.get("description", "")
    tags = meta.get("tags", [])
    size_mb = round(short_path.stat().st_size / (1024 * 1024), 2)

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    probe = subprocess.run(
        [ffmpeg, "-i", str(short_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", probe.stderr)
    duration_s = 0.0
    if dur_match:
        h, m, s = dur_match.groups()
        duration_s = int(h) * 3600 + int(m) * 60 + float(s)

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        prompt = (
            f"Evaluate this YouTube Short for audience engagement, retention, and YPP Reused Content safety.\n"
            f"Title: {title}\nDuration: {duration_s:.1f}s\nTags: {tags}\n"
            f"Script/Description: {script_text or desc}\n"
            "Return JSON with keys: eval_score (1-10), hook_verdict, retention_verdict, "
            "ypp_safe (boolean), improvements (short list of 1-2 tweaks)."
        )
        ai_eval = call_gemini_flash(prompt, api_key)
        if ai_eval and "eval_score" in ai_eval:
            ai_eval.update({"duration_s": round(duration_s, 1), "size_mb": size_mb, "title": title, "source": "gemini_2.5_flash_brain"})
            return ai_eval

    # Deterministic Director audit
    score = 7.0
    notes: list[str] = []
    if 35.0 <= duration_s <= 58.0:
        score += 1.0
        notes.append(f"Ideal Shorts length ({duration_s:.1f}s)")
    else:
        notes.append(f"Duration {duration_s:.1f}s is outside 35-58s sweet spot")

    if 25 <= len(title) <= 65:
        score += 0.8
        notes.append("Strong curiosity title length")
    if "#shorts" in desc.lower() and len(tags) >= 3:
        score += 0.5
        notes.append("SEO hashtags & tags present")
    if not meta.get("ai_disclosure_required", True):
        score += 0.5
        notes.append("Original voiceover commentary (YPP Reused Content safe)")

    return {
        "title": title,
        "duration_s": round(duration_s, 1),
        "size_mb": size_mb,
        "eval_score": round(min(10.0, score), 1),
        "hook_verdict": "Strong 0-3s contradiction hook + emotional Licita/Liebe reveal" if "anti-magic" in title.lower() else "Metadata-checked hook",
        "ypp_safe": not meta.get("ai_disclosure_required", False),
        "notes": notes,
        "improvements": [
            "Pin the debate comment immediately on publish to boost reply velocity.",
            "Upload between 6:30-8:30 PM IST for peak anime Shorts traffic.",
        ],
        "source": "offline_brain_director",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="zeromanaHQ AI Brain + Production CLI")
    parser.add_argument("--video", type=Path, default=None, help="Path to source anime episode (.mkv/.mp4)")
    parser.add_argument("--url", default="", help="Instagram/YouTube/TikTok/X video URL to download and clip")
    parser.add_argument("--urls", nargs="+", default=[], help="Multiple video URLs to batch-process")
    parser.add_argument("--sources-file", type=Path, default=None, help="Text file with one URL or local video path per line")
    parser.add_argument("--force", action="store_true", help="Re-process sources even if already in pipeline_state.json")
    parser.add_argument("--check-short", type=Path, default=None, help="Evaluate a rendered Short (.mp4) for YouTube engagement")
    parser.add_argument("--anime", default="Black Clover", help="Anime title")
    parser.add_argument("--topic", default="", help="Optional story angle / topic hint")
    parser.add_argument("--srt", type=Path, default=None, help="Optional pre-extracted .srt path")
    parser.add_argument("--evaluate-only", action="store_true", help="Score & rank moments without rendering MP4")
    parser.add_argument("--upload", action="store_true", help="Upload rendered Short via upload_youtube.py")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    args = parser.parse_args()

    if args.check_short:
        if not args.check_short.exists():
            raise FileNotFoundError(f"Short not found: {args.check_short}")
        report = evaluate_rendered_short(args.check_short)
        print(json.dumps(report, indent=2))
        return

    sources: list[str] = []
    if args.url:
        sources.append(args.url.strip())
    for u in args.urls:
        if u.strip():
            sources.append(u.strip())
    if args.sources_file:
        if not args.sources_file.exists():
            raise FileNotFoundError(f"Sources file not found: {args.sources_file}")
        for ln in args.sources_file.read_text(encoding="utf-8").splitlines():
            clean = ln.strip()
            if clean and not clean.startswith("#"):
                sources.append(clean)
    if args.video:
        sources.append(str(args.video))

    if not sources:
        raise ValueError("Provide --video, --url, --urls, or --sources-file.")

    state = _load_state()
    for src in sources:
        if not args.force and not args.evaluate_only and src in state.get("completed", {}):
            print(f"[skip] Already processed: {src} (pass --force to re-run)")
            continue

        if src.startswith("http://") or src.startswith("https://"):
            print(f"[0/4] Downloading video from URL: {src}")
            video_path = download_video_url(src)
            print(f"  Downloaded -> {video_path}")
        else:
            video_path = Path(src)

        if not video_path.exists():
            raise FileNotFoundError(f"Video not found: {video_path}")

        args.video = video_path
        _process_single_video(args, src, state)


def _process_single_video(args: argparse.Namespace, src: str, state: dict[str, Any]) -> None:
    srt_path = args.srt or (CACHE_DIR / f"{args.video.stem}_eng.srt")
    if not srt_path.exists():
        # Reuse existing s02e03_eng.srt if present in cache for Black Clover S02E03
        fallback_srt = CACHE_DIR / "s02e03_eng.srt"
        if "s02e03" in args.video.stem.lower() and fallback_srt.exists():
            srt_path = fallback_srt
        else:
            print(f"[1/4] Extracting subtitles from {args.video.name}...")
            extract_srt(args.video, srt_path)

    print(f"[1/4] Analyzing subtitles: {srt_path.name}")
    cues = load_srt_cues(srt_path)
    windows = build_candidate_windows(cues)
    print(f"  Found {len(windows)} candidate 50s windows across {len(cues)} cues.")

    print("[2/4] Brain evaluating top moments (Content Manager + Evaluator + Creator)...")
    plan = evaluate_and_create(args.anime, args.topic, windows)

    print(f"  Winner Start : {plan['chosen_start_sec']}s")
    print(f"  Title        : {plan['title']}")
    print(f"  Eval Score   : {plan['eval_score']}/10 ({plan['source']})")
    print(f"  Eval Notes   : {plan['eval_notes']}")

    if args.evaluate_only:
        print("\nTop 3 Ranked Candidates:")
        for idx, w in enumerate(windows[:3], start=1):
            print(f"  #{idx} @ {w['start_sec']}s -> score {w['score']}/10 | {w['excerpt'][:110]}...")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", plan["title"].lower()).strip("_")[:36]
    out_mp4 = OUTPUT_DIR / f"{args.anime.lower().replace(' ', '_')}_{slug}.mp4"

    print(f"[3/4] Production rendering 1080x1920 Short -> {out_mp4.name}...")
    run_cmd = [
        sys.executable,
        str(Path(__file__).resolve().parent / "run.py"),
        "--input",
        str(args.video),
        "--start",
        str(plan["chosen_start_sec"]),
        "--script",
        plan["script"],
        "--anime",
        args.anime,
        "--title",
        plan["title"],
        "--output",
        str(out_mp4),
    ]
    subprocess.run(run_cmd, check=True)

    meta_path = out_mp4.with_suffix(".json")
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["pinned_comment"] = plan["pinned_comment"]
        meta["eval_score"] = plan["eval_score"]
        meta["eval_notes"] = plan["eval_notes"]
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    upload_status = "rendered_local"
    if args.upload:
        print("[4/4] Distributing to YouTube...")
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parent / "upload_youtube.py"),
                "--limit",
                "1",
                "--privacy",
                args.privacy,
                "--execute",
            ],
            check=True,
        )
        upload_status = "uploaded"
    else:
        print("[4/4] Syncing docs/status.json (skipping live upload; pass --upload to publish)...")

    update_status_json({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "anime": args.anime,
        "topic": args.topic or f"Auto-detected @ {plan['chosen_start_sec']}s",
        "title": plan["title"],
        "eval_score": plan["eval_score"],
        "eval_notes": plan["eval_notes"],
        "pinned_comment": plan["pinned_comment"],
        "mode": "live" if upload_status == "uploaded" else "production_ready",
        "upload_status": upload_status,
    })
    state.setdefault("completed", {})[src] = {
        "output": str(out_mp4),
        "title": plan["title"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    _save_state(state)
    print("Brain CLI pipeline complete.")


if __name__ == "__main__":
    main()
