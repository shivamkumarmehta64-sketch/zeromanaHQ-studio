"""ZeroManaHQ - Cloud Studio: Hermes Agent.

Original AI-generated YouTube Shorts pipeline (no external video downloads):
1. Gemini API (gemini-3.8-flash) -> 55-60s Hindi Anime Motivation JSON with segments[]
2. Cloudflare Workers AI (@cf/black-forest-labs/flux-1-schnell) -> 4 AI Manga panels
3. Edge-TTS (hi-IN-MadhurNeural, +12% rate, +2Hz pitch) -> Voiceover + .ass subtitles
4. FFmpeg -> 1080x1920 30fps MP4 (black bg, middle manga strip + Ken Burns + fades,
   burned-in bold red #FF1E1E .ass captions, optional assets/bgm.mp3 at 12% volume)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import random
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import av
import edge_tts
import imageio_ffmpeg
import requests

from app_paths import BUNDLE_DIR, REPO_ROOT, resolve_style_asset
from caption_alignment import align_spoken_words
from google_auth import load_dotenv_file
from media_pipeline import (
    apply_sticker_badge_filter,
    build_audio_mix_graph,
    build_clip_visual_filters,
    clean_and_convert_voiceover,
    escape_ass_text,
    format_ass_timestamp,
    load_brand_kit,
    resolve_bgm_path,
    write_styled_ass,
)
from procedural_art import create_procedural_manga_frame

OUTPUT_DIR = REPO_ROOT / "export"
CACHE_DIR = REPO_ROOT / "cache"
WORK_ROOT = CACHE_DIR / "hermes_work"
LATEST_MANIFEST = CACHE_DIR / "hermes_latest.json"
WATERMARK_PATH = resolve_style_asset("video_watermark.png")
BGM_PATH = resolve_style_asset("bgm.mp3")
BGM_DIR = REPO_ROOT / "STYLE refrence" / "bgm"

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
CF_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
DEFAULT_VOICE = "hi-IN-MadhurNeural"
DEFAULT_STYLE = "dark-anime-motivation"
DEFAULT_RATE = "+12%"
DEFAULT_PITCH = "+2Hz"


def slugify(text: str, max_len: int = 48) -> str:
    """Create a filesystem-safe lowercase slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return (cleaned[:max_len] or "zeromanahq_short").strip("_")


def get_ffmpeg_exe() -> str:
    """Return FFmpeg executable path from bundled binaries, PATH, or imageio-ffmpeg."""
    for cand in (REPO_ROOT / "ffmpeg.exe", BUNDLE_DIR / "ffmpeg.exe"):
        if cand.exists():
            return str(cand)
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


_NVENC_CACHE: dict[str, bool] = {}


def supports_nvenc(ffmpeg_exe: str) -> bool:
    """Return True if h264_nvenc hardware encoding is available and working on this machine (cached)."""
    if ffmpeg_exe in _NVENC_CACHE:
        return _NVENC_CACHE[ffmpeg_exe]
    try:
        kwargs: dict[str, Any] = {"capture_output": True, "timeout": 10}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=256x256:d=0.1",
                "-c:v",
                "h264_nvenc",
                "-f",
                "null",
                "-",
            ],
            **kwargs,
        )
        ok = res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    _NVENC_CACHE[ffmpeg_exe] = ok
    return ok


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg filter arguments on Windows and Linux."""
    raw = str(path.resolve()).replace("\\", "/")
    return raw.replace(":", "\\:").replace("'", "\\'")


def call_gemini_script(topic: str, style: str, api_key: str) -> dict[str, Any] | None:
    """Step 1: Call Gemini REST API (gemini-2.5-flash with safe fallbacks) for 55-60s JSON."""
    primary_model = os.environ.get("GEMINI_MODEL", GEMINI_MODEL).strip() or GEMINI_MODEL
    models_to_try = [primary_model]
    for fallback_model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"):
        if fallback_model not in models_to_try:
            models_to_try.append(fallback_model)

    prompt = (
        "You are Hermes, an elite anime YouTube Shorts scriptwriter for ZeroManaHQ Cloud Studio.\n"
        f"Topic: '{topic}'\n"
        f"Visual & Narrative Style: '{style}'\n"
        "Create a 55-60 second high-retention Hindi Anime Motivation Short.\n"
        "Strict Rules:\n"
        "- Generate 4 segments covering 0 to ~58 seconds.\n"
        "- Each segment MUST have:\n"
        "  * 'start_sec' (number)\n"
        "  * 'end_sec' (number)\n"
        "  * 'voice_hindi' (natural, punchy Hindi in Devanagari script for TTS pronunciation; strictly 22-28 words per segment so total duration stays 50-58 seconds)\n"
        "  * 'screen_text' (5-8 punchy ALL-CAPS Hinglish/English words for rapid word-by-word center impact captions, e.g. 'YOU THINK I AM LUCKY?')\n"
        "  * 'image_prompt' (vivid English prompt for an original BLACK-AND-WHITE Japanese manga ink illustration with ONLY selective crimson red glowing eyes/aura; "
        "DO NOT use any copyrighted anime character or series names—describe hair, eyes, outfit, sword/aura, and pose instead; no text in image)\n"
        "- Start segment 1 with a 0-3s shocking contradiction hook.\n"
        "- End segment 4 with a seamless loop sentence.\n"
        "Return strict JSON with keys:\n"
        "title (<=70 chars), description (YouTube Shorts description with hashtags), "
        "tags (list of 8-12 strings), pinned_comment (string), "
        "segments (list of 4 objects with start_sec, end_sec, voice_hindi, screen_text, image_prompt)."
    )
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.75},
    }).encode("utf-8")

    for model in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        for attempt in range(2):
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                    text = raw["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = json.loads(text)
                    segments = parsed.get("segments", [])
                    if (
                        isinstance(parsed, dict)
                        and isinstance(segments, list)
                        and len(segments) >= 4
                        and all(s.get("voice_hindi") and s.get("image_prompt") for s in segments[:4])
                    ):
                        parsed["segments"] = segments[:4]
                        parsed["source"] = f"gemini:{model}"
                        return parsed
                    break
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError) as err:
                code = getattr(err, "code", None)
                retriable = code in {429, 500, 503} or isinstance(err, TimeoutError)
                if not retriable or attempt == 1:
                    print(f"[Hermes][Step 1] {model} failed ({err}), trying next fallback...")
                    break
                sleep_s = 2.0 + random.uniform(0, 1)
                print(f"[Hermes][Step 1] {model} busy ({code or 'timeout'}), retrying in {sleep_s:.1f}s...")
                time.sleep(sleep_s)
    return None


def build_fallback_package(topic: str, style: str) -> dict[str, Any]:
    """Deterministic 50-58s viral story package (Hindi + EN+JP) when cloud LLMs are unavailable."""
    low_t = (topic or "").lower()
    is_black_clover = "black clover" in low_t or "asta" in low_t or "yami" in low_t
    if is_black_clover:
        seg1_en = (
            f"Everyone laughed when {topic} began with zero magic and zero talent. "
            "While the world chased easy shortcuts, he stood alone in the rain and refused to bow down."
        )
        seg2_en = (
            "Every time he fell, they mocked his dream. Every wound was supposed to break him, "
            "yet he stood back up stronger, turning every doubt into pure anti-magic fuel."
        )
        seg1_hi = (
            f"सबने कहा था कि {topic} तुम्हारे बस की बात नहीं है, लेकिन उन्होंने एक चीज़ नहीं देखी। "
            "जब दुनिया के पास बड़े-बड़े वरदान और ताकत थी, तब उसके पास कुछ भी नहीं था—सिवाय एक अटूट ज़िद के।"
        )
    else:
        seg1_en = (
            f"Everyone doubted {topic} when there were zero guarantees and zero shortcuts. "
            "While the world panicked and chased noise, he stood alone in silence and refused to break."
        )
        seg2_en = (
            "Every setback was supposed to end the journey, yet every hit sharpened his focus, "
            "turning quiet discipline into an unstoppable mindset."
        )
        seg1_hi = (
            f"सबने कहा था कि {topic} आसान नहीं है, लेकिन उन्होंने एक चीज़ नहीं देखी। "
            "जब दुनिया शोर मचा रही थी, तब उसने खामोशी से खुद को हर हाल से ऊपर उठा लिया।"
        )

    segments = [
        {
            "start_sec": 0.0,
            "end_sec": 14.0,
            "voice_jp": "限界を超えろ！",
            "voice_en": seg1_en,
            "voice_hindi": seg1_hi,
            "screen_text": "NO EXCUSES. ONLY WILL.",
            "image_prompt": (
                f"Original dark anime manga warrior standing alone in heavy rain, "
                f"faint crimson aura, {style}, dramatic ink shadows, no text"
            ),
        },
        {
            "start_sec": 14.0,
            "end_sec": 29.0,
            "voice_jp": "諦めるな！",
            "voice_en": seg2_en,
            "voice_hindi": (
                "हर बार जब वो गिरा, लोगों ने मज़ाक उड़ाया। हर बार जब चोट लगी, किस्मत ने दरवाज़ा बंद किया। "
                "लेकिन उसने एक बार भी शिकायत नहीं की—वो हर हार के बाद पहले से ज़्यादा खतरनाक होकर खड़ा हुआ।"
            ),
            "screen_text": "EVERYBODY DOUBTED HIM.",
            "image_prompt": (
                f"Close-up dark Japanese manga panel of intense glowing eyes in pitch darkness, "
                f"rain streaks across face, fierce determination, {style}, high contrast ink art, no text"
            ),
        },
        {
            "start_sec": 29.0,
            "end_sec": 44.0,
            "voice_jp": "ここからが本番だ。",
            "voice_en": (
                "True power is born when there is no path left and you still take the next step. "
                "Talent only gives you a head start, but relentless obsession makes you unstoppable."
            ),
            "voice_hindi": (
                "असली ताकत तब पैदा होती है जब कोई रास्ता नहीं बचता और फिर भी तुम कदम आगे बढ़ाते हो। "
                "टैलेंट तुम्हें सिर्फ शुरुआत दे सकता है, लेकिन कभी हार न मानने वाला पागलपन तुम्हें अजेय बनाता है।"
            ),
            "screen_text": "PAIN FORGED HIS POWER.",
            "image_prompt": (
                f"Original dark manga swordsman gripping a massive weathered black greatsword wrapped in crimson lightning "
                f"amidst shattered stone ruins, dramatic speed lines, {style}, monochrome and red ink, no text"
            ),
        },
        {
            "start_sec": 44.0,
            "end_sec": 58.0,
            "voice_jp": "覚悟を決めろ！",
            "voice_en": (
                "Endure today's pain in silence, because tomorrow that same pain becomes your greatest weapon. "
                "Let your results shatter the noise, surpass your limits, and never give up."
            ),
            "voice_hindi": (
                "आज का दर्द चुपचाप सह लो, क्योंकि कल यही दर्द तुम्हारी सबसे बड़ी तलवार बनेगा। "
                "दुनिया को शोर से नहीं, अपने नतीजों से जवाब दो—और यही वजह है कि"
            ),
            "screen_text": "NEVER GIVE UP!",
            "image_prompt": (
                f"Epic dark anime silhouette rising above roaring crimson flames and shadow wings, "
                f"unstoppable energy surge, {style}, high-contrast black and red manga illustration, no text"
            ),
        },
    ]
    low_t = (topic or "").lower()
    if "black clover" in low_t or "asta" in low_t or "yami" in low_t:
        title_str = f"{topic[:46]} 🔥 #Shorts"[:70]
        hashtags = "#blackclover #asta #blackcloveredit #anime #animeedit #amv #shorts #youtubeshorts #viral #manga"
        tags = ["black clover", "asta", "black clover edit", "asta anti magic", "anime edit", "amv", "shorts", "viral", "manga"]
        pin_str = "Drop 'NEVER GIVE UP' if Asta's anti-magic awakening gave you chills! ⚔️🔥"
    else:
        title_str = f"{topic[:46]} 🔥 #Shorts"[:70]
        hashtags = "#anime #animeedit #amv #animemotivation #shorts #youtubeshorts #viral #manga #zeromanahq"
        tags = ["anime", "anime edit", "amv", "anime motivation", "shorts", "youtubeshorts", "viral", "zeromanaHQ"]
        pin_str = "Which anime moment hit you the hardest? Comment below! 🔥"

    return {
        "title": title_str,
        "description": f"{topic} — High-impact anime edit & story breakdown by ZeroManaHQ ({style}).\n\n{hashtags}",
        "tags": tags,
        "pinned_comment": pin_str,
        "segments": segments,
        "source": "hermes_viral_template",
    }


def generate_script(topic: str, style: str) -> dict[str, Any]:
    """Step 1: Generate script package via Gemini -> Cloudflare -> Hugging Face -> viral template."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if api_key:
        result = call_gemini_script(topic, style, api_key)
        if result:
            return result
    try:
        from cloud_llm import call_cloud_json

        parsed, provider = call_cloud_json(
            f"Create a 4-segment viral anime Short script JSON for topic '{topic}' ({style}). "
            "Include keys: title (<=65 chars with #Shorts), description (with 8 anime hashtags), "
            "tags (list of 10 strings), pinned_comment, segments (4 items with start_sec, end_sec, "
            "voice_hindi, voice_en, voice_jp, screen_text, image_prompt).",
            temperature=0.75,
            timeout=20,
        )
        if parsed and isinstance(parsed.get("segments"), list) and len(parsed["segments"]) >= 4:
            parsed["segments"] = parsed["segments"][:4]
            parsed["source"] = provider
            return parsed
    except Exception:
        pass
    return build_fallback_package(topic, style)


def append_asset_provenance(work_dir: Path, record: dict[str, Any]) -> None:
    provenance_path = work_dir / "asset-provenance.json"
    records = json.loads(provenance_path.read_text(encoding="utf-8")) if provenance_path.exists() else []
    if not isinstance(records, list):
        raise ValueError(f"Invalid asset provenance file: {provenance_path}")
    records.append(record)
    provenance_path.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def generate_manga_images(
    segments: list[dict[str, Any]],
    style: str,
    work_dir: Path,
    ffmpeg_exe: str,
) -> list[Path]:
    """Step 2: Generate manga panels via Cloudflare Workers AI or local procedural art."""
    cf_account_id = os.environ.get("CF_ACCOUNT_ID", "").strip()
    cf_api_token = os.environ.get("CF_API_TOKEN", "").strip()
    api_url = (
        f"https://api.cloudflare.com/client/v4/accounts/{cf_account_id}/ai/run/{CF_IMAGE_MODEL}"
        if cf_account_id
        else ""
    )
    headers = {
        "Authorization": f"Bearer {cf_api_token}",
        "Content-Type": "application/json",
    }

    image_paths: list[Path] = []
    for idx, seg in enumerate(segments[:4], start=1):
        out_path = work_dir / f"manga_{idx}.png"
        prompt = (
            f"{seg.get('image_prompt', 'Original dark anime warrior silhouette')}, "
            f"{style}, monochrome black-and-white Japanese manga ink panel with dramatic cross-hatching, "
            "selective crimson red glowing eyes or aura, high contrast, PG-13, no text, no speech bubbles, no watermark"
        )
        generated = False

        if cf_account_id and cf_api_token:
            for attempt in range(2):
                try:
                    resp = requests.post(
                        api_url,
                        headers=headers,
                        json={"prompt": prompt},
                        timeout=60,
                    )
                    if resp.status_code == 200:
                        content_type = resp.headers.get("Content-Type", "").lower()
                        if "application/json" in content_type:
                            data = resp.json()
                            b64_img = (data.get("result") or {}).get("image")
                            if b64_img:
                                out_path.write_bytes(base64.b64decode(b64_img))
                                generated = True
                        elif resp.content[:4] in {b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"}:
                            out_path.write_bytes(resp.content)
                            generated = True

                        if generated:
                            print(f"[Hermes][Step 2] Generated AI Manga panel {idx}/4 via Cloudflare Workers AI.")
                            break

                    print(f"[Hermes][Step 2] CF AI panel {idx} HTTP {resp.status_code}: {resp.text[:140]}")
                    if resp.status_code == 400 and "8007" in resp.text and attempt == 0:
                        prompt = (
                            f"Original dark anime manga silhouette in {style} style, glowing crimson aura, "
                            "dramatic ink shadows, monochrome and red contrast, PG-13, no text, no watermark"
                        )
                        continue
                    if resp.status_code in {429, 500, 503} and attempt == 0:
                        time.sleep(4)
                        continue
                    break
                except requests.RequestException as err:
                    print(f"[Hermes][Step 2] CF AI request error on panel {idx}: {err}")
                    break

        if not generated:
            create_procedural_manga_frame(out_path, idx)
            print(f"[Hermes][Step 2] Created procedural artwork fallback panel {idx}/4.")

        append_asset_provenance(
            work_dir,
            {
                "filename": out_path.name,
                "assetType": "image",
                "sourceProvider": "Cloudflare Workers AI" if generated else "ZeroManaHQ procedural art",
                "model": CF_IMAGE_MODEL if generated else "procedural-manga-frame-v1",
                "originalUrl": "service://cloudflare-workers-ai" if generated else "local://procedural_art.py#create_procedural_manga_frame",
                "licenceName": "Rights review required",
                "licenceUrl": "",
                "verificationStatus": "unverified",
            },
        )
        image_paths.append(out_path)
    return image_paths


def get_audio_duration(audio_path: Path) -> float:
    """Return duration of an audio file in seconds using PyAV."""
    with av.open(str(audio_path)) as container:
        if container.duration is not None:
            return max(1.0, float(container.duration) / av.time_base)
        stream = container.streams.audio[0]
        if stream.duration and stream.time_base:
            return max(1.0, float(stream.duration * stream.time_base))
    return 12.0


async def _synthesize_segment_tts(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_mp3: Path,
) -> list[dict[str, Any]]:
    """Synthesize a single segment with edge-tts (with retry + gTTS cloud fallback) and collect WordBoundary events."""
    out_mp3.unlink(missing_ok=True)
    if voice.startswith("ja-JP"):
        voices_to_try = [voice, "ja-JP-NanamiNeural"] if voice != "ja-JP-NanamiNeural" else [voice]
    elif voice.startswith("en-"):
        voices_to_try = [voice, "en-US-GuyNeural"] if voice != "en-US-GuyNeural" else [voice]
    else:
        voices_to_try = [voice] if voice == "hi-IN-SwaraNeural" else [voice, "hi-IN-SwaraNeural"]
    for v_try in voices_to_try:
        for attempt in range(2):
            try:
                communicate = edge_tts.Communicate(text=text, voice=v_try, rate=rate, pitch=pitch)
                word_events: list[dict[str, Any]] = []
                audio_chunks: list[bytes] = []

                async for chunk in communicate.stream():
                    ctype = chunk.get("type")
                    if ctype == "audio":
                        audio_chunks.append(chunk["data"])
                    elif ctype == "WordBoundary":
                        offset_s = float(chunk.get("offset", 0)) / 10_000_000.0
                        dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                        word_events.append({
                            "text": str(chunk.get("text", "")).strip(),
                            "start": offset_s,
                            "end": offset_s + max(0.15, dur_s),
                            "timing_source": "edge-tts-word-boundary",
                        })

                if audio_chunks:
                    out_mp3.write_bytes(b"".join(audio_chunks))
                    append_asset_provenance(
                        out_mp3.parent,
                        {
                            "filename": out_mp3.name,
                            "assetType": "voiceover-segment",
                            "sourceProvider": "Microsoft Edge TTS",
                            "model": v_try,
                            "originalUrl": "service://microsoft-edge-tts",
                            "licenceName": "Rights review required",
                            "licenceUrl": "",
                            "termsUrl": "https://www.microsoft.com/en-us/servicesagreement/",
                            "verificationStatus": "unverified",
                        },
                    )
                    return word_events
            except Exception as exc:
                print(f"[Hermes][TTS] edge-tts ({v_try}) attempt {attempt + 1} failed: {exc}")
                await asyncio.sleep(1.0)

    # Cloud runner fallback (e.g., GitHub Actions Azure IP blocked by Edge-TTS)
    gtts_lang = "ja" if voice.startswith("ja-") else ("en" if voice.startswith("en-") else "hi")
    try:
        from gtts import gTTS

        print(f"[Hermes][TTS] Falling back to gTTS ({gtts_lang})...")
        gTTS(text=text, lang=gtts_lang).save(str(out_mp3))
        provider = "gTTS"
        model = gtts_lang
    except Exception as gtts_exc:
        print(f"[Hermes][TTS] gTTS failed ({gtts_exc}); using offline fallback...")
        provider = "offline silence fallback"
        model = "silence"
        if os.name == "nt":
            wav_tmp = out_mp3.with_suffix(".sapi.wav")
            ps_script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                "$s.Rate = 2; "
                f"$s.SetOutputToWaveFile('{str(wav_tmp).replace(chr(39), chr(39)*2)}'); "
                f"$s.Speak('{text.replace(chr(39), chr(39)*2)}'); "
                "$s.Dispose()"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if wav_tmp.exists() and wav_tmp.stat().st_size > 1000:
                subprocess.run(
                    [get_ffmpeg_exe(), "-y", "-i", str(wav_tmp), "-c:a", "libmp3lame", "-b:a", "192k", str(out_mp3)],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                wav_tmp.unlink(missing_ok=True)
                provider = "Windows System.Speech"
                model = "default installed voice"
        if not out_mp3.exists() or out_mp3.stat().st_size < 500:
            est_dur = max(1.8, len(text.split()) * 0.42)
            _write_silence_mp3(out_mp3, est_dur, get_ffmpeg_exe())

    append_asset_provenance(
        out_mp3.parent,
        {
            "filename": out_mp3.name,
            "assetType": "voiceover-segment",
            "sourceProvider": provider,
            "model": model,
            "originalUrl": f"service://{provider.lower().replace(' ', '-')}",
            "licenceName": "Rights review required",
            "licenceUrl": "",
            "termsUrl": "https://policies.google.com/terms" if provider == "gTTS" else "",
            "verificationStatus": "unverified",
        },
    )
    dur = get_audio_duration(out_mp3)
    words = text.split()
    step = dur / max(1, len(words))
    return [
        {
            "text": w,
            "start": i * step,
            "end": (i + 1) * step,
            "timing_source": "script-proportional",
        }
        for i, w in enumerate(words)
    ]


def write_ass_subtitles(
    cues: list[dict[str, Any]],
    ass_path: Path,
    caption_style: str = "crimson-impact",
    caption_position: str = "auto",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
    font_override: str | None = None,
) -> None:
    """Write styled .ass subtitles calibrated for aspect ratio and YouTube Create presets."""
    write_styled_ass(
        cues=cues,
        ass_path=ass_path,
        caption_style=caption_style,
        caption_position=caption_position,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
        font_scale=font_scale,
        font_override=font_override,
        style_name="ZeroManaImpact",
    )


def split_segment_words_to_cues(text: str, seg_start: float, seg_end: float) -> list[dict[str, Any]]:
    """Distribute words in screen_text across [seg_start, seg_end] for rapid kinetic typography."""
    words = [w.strip() for w in re.split(r"\s+", text.strip()) if w.strip()]
    if not words:
        return []
    total_dur = max(0.4, seg_end - seg_start)
    weights = [max(2, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in words]
    total_weight = sum(weights)
    cues: list[dict[str, Any]] = []
    cursor = seg_start
    for w, wt in zip(words, weights):
        w_dur = total_dur * (wt / total_weight)
        cues.append({"start": cursor, "end": cursor + w_dur, "text": w})
        cursor += w_dur
    cues[-1]["end"] = seg_end
    return cues


def _write_silence_mp3(out_mp3: Path, duration_sec: float, ffmpeg_exe: str) -> None:
    """Create a silent stereo MP3 chunk when a split visual beat has no spoken narration."""
    dur = max(0.5, float(duration_sec or 2.0))
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=48000:cl=stereo:d={dur:.3f}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(out_mp3),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def generate_hindi_voice_and_ass(
    segments: list[dict[str, Any]],
    voice: str,
    work_dir: Path,
    ffmpeg_exe: str,
    caption_style: str = "crimson-impact",
    caption_position: str = "bottom",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
) -> tuple[Path, Path, list[dict[str, Any]], float]:
    """Step 3: Synthesize per-segment Hindi TTS, concatenate audio, and build styled .ass subtitles."""
    seg_mp3s: list[Path] = []
    timed_segments: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []
    cursor = 0.0

    for idx, seg in enumerate(segments[:12], start=1):
        seg_mp3 = work_dir / f"voice_seg_{idx}.mp3"
        spoken_text = str(seg.get("voice_hindi") or "").strip()
        if spoken_text:
            word_events = asyncio.run(
                _synthesize_segment_tts(
                    text=spoken_text,
                    voice=voice,
                    rate=DEFAULT_RATE,
                    pitch=DEFAULT_PITCH,
                    out_mp3=seg_mp3,
                )
            )
            seg_dur = get_audio_duration(seg_mp3)
        else:
            word_events = []
            seg_dur = max(1.0, float(seg.get("duration_sec") or 2.4))
            _write_silence_mp3(seg_mp3, seg_dur, ffmpeg_exe)

        seg_start = cursor
        seg_end = cursor + seg_dur
        cursor = seg_end

        seg_mp3s.append(seg_mp3)
        word_cues, caption_timing_source = align_spoken_words(
            spoken_text,
            seg_start,
            seg_end,
            word_events,
        )
        timed_segments.append({
            **seg,
            "actual_start_sec": round(seg_start, 3),
            "actual_end_sec": round(seg_end, 3),
            "duration_sec": round(float(seg.get("duration_sec") or seg_dur), 3) if seg.get("lock_duration") else round(seg_dur, 3),
            "word_count": len(word_cues),
            "caption_timing_source": caption_timing_source,
        })
        cues.extend(word_cues)

    voice_path = work_dir / "voice.mp3"
    concat_list = work_dir / "voice_concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in seg_mp3s),
        encoding="utf-8",
    )
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(voice_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    total_duration = get_audio_duration(voice_path)
    ass_path = work_dir / "captions.ass"
    write_ass_subtitles(
        cues,
        ass_path,
        caption_style=caption_style,
        caption_position=caption_position,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
        font_scale=font_scale,
        font_override="DejaVu Sans",
    )
    print(f"[Hermes][Step 3] Synthesized Hindi TTS ({voice}, {DEFAULT_RATE}, {DEFAULT_PITCH}) -> {total_duration:.2f}s")
    return voice_path, ass_path, timed_segments, total_duration


def generate_en_jp_voice_and_ass(
    segments: list[dict[str, Any]],
    work_dir: Path,
    ffmpeg_exe: str,
    caption_style: str = "crimson-impact",
    caption_position: str = "auto",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
) -> tuple[Path, Path, list[dict[str, Any]], float]:
    """Synthesize original English + Japanese anime-mix TTS (removing Hindi) and build .ass captions."""
    jp_hooks = ["限界を超えろ！", "諦めるな！", "ここからが本番だ。", "覚悟を決めろ！"]
    seg_mp3s: list[Path] = []
    timed_segments: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []
    cursor = 0.0

    for idx, seg in enumerate(segments[:12], start=1):
        seg_mp3 = work_dir / f"voice_enjp_{idx}.mp3"
        en_text = str(seg.get("voice_en") or seg.get("caption_en") or seg.get("screen_text") or "").strip()
        jp_text = str(seg.get("voice_jp") or "").strip()
        if not jp_text and idx in (1, len(segments[:12])):
            jp_text = jp_hooks[(idx - 1) % len(jp_hooks)]

        parts: list[Path] = []
        word_events: list[dict[str, Any]] = []
        jp_dur = 0.0
        if jp_text:
            jp_mp3 = work_dir / f"voice_jp_part_{idx}.mp3"
            asyncio.run(_synthesize_segment_tts(text=jp_text, voice="ja-JP-KeitaNeural", rate="+6%", pitch="+0Hz", out_mp3=jp_mp3))
            jp_dur = get_audio_duration(jp_mp3)
            parts.append(jp_mp3)
        if en_text:
            en_mp3 = work_dir / f"voice_en_part_{idx}.mp3"
            ev = asyncio.run(_synthesize_segment_tts(text=en_text, voice="en-US-AndrewNeural", rate="+8%", pitch="+0Hz", out_mp3=en_mp3))
            word_events.extend(ev)
            parts.append(en_mp3)

        if len(parts) == 1:
            shutil.copy2(parts[0], seg_mp3)
            seg_dur = get_audio_duration(seg_mp3)
        elif len(parts) > 1:
            part_list = work_dir / f"enjp_parts_{idx}.txt"
            part_list.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in parts), encoding="utf-8")
            subprocess.run(
                [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(part_list), "-c:a", "libmp3lame", "-b:a", "192k", str(seg_mp3)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            seg_dur = get_audio_duration(seg_mp3)
        else:
            seg_dur = max(1.0, float(seg.get("duration_sec") or 2.4))
            _write_silence_mp3(seg_mp3, seg_dur, ffmpeg_exe)

        seg_start = cursor
        seg_end = cursor + seg_dur
        cursor = seg_end
        seg_mp3s.append(seg_mp3)
        timed_segments.append({
            **seg,
            "actual_start_sec": round(seg_start, 3),
            "actual_end_sec": round(seg_end, 3),
            "duration_sec": round(float(seg.get("duration_sec") or seg_dur), 3) if seg.get("lock_duration") else round(seg_dur, 3),
            "word_count": len(word_events),
        })
        if jp_text and jp_dur > 0.1:
            cues.append({"start": seg_start, "end": seg_start + jp_dur, "text": jp_text})
        en_start = seg_start + jp_dur
        if word_events:
            # Group WordBoundary events into punchy 2-word kinetic chunks synced to exact speech audio
            for wi in range(0, len(word_events), 2):
                chunk = word_events[wi : wi + 2]
                c_start = en_start + float(chunk[0]["start"])
                c_end = min(seg_end, en_start + float(chunk[-1]["end"]) + 0.08)
                c_txt = " ".join(str(w["text"]).strip() for w in chunk).strip()
                if c_txt and c_end > c_start:
                    cues.append({"start": c_start, "end": c_end, "text": c_txt.upper()})
        else:
            fallback_txt = en_text or seg.get("screen_text") or ""
            if fallback_txt and seg_end > en_start:
                cues.extend(split_segment_words_to_cues(fallback_txt, en_start, seg_end))

    voice_path = work_dir / "voice_en_jp.mp3"
    concat_list = work_dir / "voice_enjp_concat.txt"
    concat_list.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in seg_mp3s), encoding="utf-8")
    subprocess.run(
        [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c:a", "libmp3lame", "-b:a", "192k", str(voice_path)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    total_duration = get_audio_duration(voice_path)
    ass_path = work_dir / "captions_enjp.ass"
    write_ass_subtitles(
        cues,
        ass_path,
        caption_style=caption_style,
        caption_position=caption_position,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
        font_scale=font_scale,
    )
    return voice_path, ass_path, timed_segments, total_duration


def build_custom_voiceover_and_ass(
    segments: list[dict[str, Any]],
    custom_audio: Path,
    work_dir: Path,
    ffmpeg_exe: str,
    audio_cleanup: bool = True,
    caption_style: str = "crimson-impact",
    caption_position: str = "auto",
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    font_scale: float = 1.0,
) -> tuple[Path, Path, list[dict[str, Any]], float]:
    """Prepare user-recorded/uploaded voiceover MP3 and map segment screen_text cues across its duration."""
    voice_path = work_dir / "custom_voice.mp3"
    total_duration = clean_and_convert_voiceover(custom_audio, voice_path, ffmpeg_exe, audio_cleanup=audio_cleanup)
    active = segments[:12] if segments else [{"screen_text": "ZEROMANAHQ", "start_sec": 0}]
    weights = [max(1.0, float(s.get("duration_sec") or 0.0) or max(1.0, len(str(s.get("voice_hindi") or s.get("screen_text") or "x")))) for s in active]
    total_w = sum(weights)

    cursor = 0.0
    timed_segments: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []
    for seg, wt in zip(active, weights):
        seg_dur = max(1.0, total_duration * (wt / max(1e-6, total_w)))
        seg_start = cursor
        seg_end = min(total_duration, cursor + seg_dur)
        cursor = seg_end
        timed_segments.append({
            **seg,
            "actual_start_sec": round(seg_start, 3),
            "actual_end_sec": round(seg_end, 3),
            "duration_sec": round(seg_end - seg_start, 3),
        })
        txt = seg.get("screen_text") or seg.get("caption") or ""
        if txt:
            cues.extend(split_segment_words_to_cues(txt, seg_start, seg_end))

    ass_path = work_dir / "captions.ass"
    write_ass_subtitles(
        cues,
        ass_path,
        caption_style=caption_style,
        caption_position=caption_position,
        play_res_x=play_res_x,
        play_res_y=play_res_y,
        font_scale=font_scale,
    )
    print(f"[Hermes][Step 3] Prepared custom voiceover (cleanup={audio_cleanup}) -> {total_duration:.2f}s")
    return voice_path, ass_path, timed_segments, total_duration


def render_short_video(
    ffmpeg_exe: str,
    image_paths: list[Path],
    timed_segments: list[dict[str, Any]],
    voice_path: Path,
    ass_path: Path,
    duration: float,
    out_mp4: Path,
    bgm_choice: str = "auto",
    filter_preset: str = "studio",
    adjust: dict[str, Any] | None = None,
    effect: str = "cinema-slit",
    sticker_badge: str = "none",
    audio_cleanup: bool = False,
    voice_volume: float = 1.0,
    bgm_volume: float = 0.16,
    bgm_ducking: bool = True,
    bgm_fade_out: float = 1.2,
    bgm_fade_in: float = 0.0,
    export_fps: int = 30,
) -> None:
    """Step 4: Render 1080x1920 MP4 with expanding 3-panel manga triptych slit, Ken Burns, .ass kinetic text, and BGM."""
    fps = 60 if int(export_fps or 30) == 60 else 30
    fade_dur = 0.6
    n_imgs = len(image_paths)

    # Climax crossfade happens for the final segment when 4 panels are available
    last_seg_dur = float(timed_segments[-1].get("duration_sec", duration * 0.25)) if timed_segments else duration * 0.25
    triptych_dur = max(3.0, duration - last_seg_dur + fade_dur) if n_imgs >= 4 else duration

    cmd: list[str] = [
        ffmpeg_exe,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#000000:s=1080x1920:r={fps}:d={duration:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#000000:s=1080x960:r={fps}:d={duration:.3f}",
    ]
    for img in image_paths:
        cmd.extend(["-i", str(img)])

    voice_idx = 2 + n_imgs
    cmd.extend(["-i", str(voice_path)])

    next_idx = voice_idx + 1
    resolved_bgm: Path | None = resolve_bgm_path(bgm_choice, ffmpeg_exe)
    use_bgm = resolved_bgm is not None and resolved_bgm.exists()
    bgm_idx = -1
    if use_bgm:
        bgm_idx = next_idx
        next_idx += 1
        cmd.extend(["-stream_loop", "-1", "-i", str(resolved_bgm)])

    use_watermark = WATERMARK_PATH.exists()
    wm_idx = -1
    if use_watermark:
        wm_idx = next_idx
        cmd.extend(["-i", str(WATERMARK_PATH)])

    filter_parts: list[str] = []

    # Build 1080x1120 3-panel horizontal manga triptych from first 3 panels (360x1120 each)
    triptych_inputs: list[str] = []
    for i in range(min(3, n_imgs)):
        in_idx = 2 + i
        filter_parts.append(
            f"[{in_idx}:v]scale=360:1120:force_original_aspect_ratio=increase,"
            f"crop=360:1120,setsar=1[col{i}]"
        )
        triptych_inputs.append(f"[col{i}]")

    while len(triptych_inputs) < 3:
        triptych_inputs.append(triptych_inputs[-1])

    trip_frames = max(30, int(round(triptych_dur * fps)))
    filter_parts.append(
        f"{''.join(triptych_inputs)}hstack=inputs=3,"
        f"scale=1296:1344:force_original_aspect_ratio=increase,crop=1296:1344,"
        f"zoompan=z='min(zoom+0.0005,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={trip_frames}:s=1080x1120:fps={fps},settb=AVTB,format=yuv420p[trip]"
    )

    if n_imgs >= 4:
        climax_idx = 2 + 3
        climax_frames = max(30, int(round(last_seg_dur * fps)))
        filter_parts.append(
            f"[{climax_idx}:v]scale=1296:1344:force_original_aspect_ratio=increase,"
            f"crop=1296:1344,setsar=1,"
            f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={climax_frames}:s=1080x1120:fps={fps},settb=AVTB,format=yuv420p[climax]"
        )
        xfade_offset = max(1.0, duration - last_seg_dur)
        filter_parts.append(
            f"[trip][climax]xfade=transition=fade:duration={fade_dur:.2f}:offset={xfade_offset:.3f}[strip]"
        )
    else:
        filter_parts.append("[trip]null[strip]")

    # Place 1080x1120 manga strip at vertical center (y = 400..1520) on pure black 1080x1920
    filter_parts.append("[0:v][strip]overlay=x=0:y=(H-h)/2[with_strip]")

    # Expanding cinema slit: fast 1.2s opening so 0-2s Shorts retention hook hits immediately
    if (effect or "cinema-slit") == "none":
        filter_parts.append("[with_strip]null[canvas_raw]")
    else:
        reveal_dur = min(1.2, max(0.6, duration * 0.25))
        filter_parts.append("[1:v]split=2[topbar][botbar]")
        filter_parts.append(
            f"[with_strip][topbar]overlay=x=0:y='-14-(546*min(t/{reveal_dur:.3f},1))':eof_action=pass[masked_top]"
        )
        filter_parts.append(
            f"[masked_top][botbar]overlay=x=0:y='974+(546*min(t/{reveal_dur:.3f},1))':eof_action=pass[canvas_raw]"
        )

    vis_fx = build_clip_visual_filters(filter_preset=filter_preset, adjust=adjust, effect=effect)
    filter_parts.append(f"[canvas_raw]{vis_fx}[canvas]")
    cur_v = "[canvas]"

    if use_watermark:
        bk = load_brand_kit()
        wm_alpha = max(0.0, min(1.0, float(bk.get("watermark_opacity", 0.55))))
        wm_pos = str(bk.get("watermark_position", "top-right"))
        if wm_pos != "none" and wm_alpha > 0.02:
            xy_map = {
                "top-right": "W-w-36:48",
                "top-left": "36:48",
                "bottom-right": "W-w-36:H-h-160",
                "bottom-left": "36:H-h-160",
            }
            wm_xy = xy_map.get(wm_pos, "W-w-36:48")
            filter_parts.append(f"[{wm_idx}:v]scale=180:-1,format=rgba,colorchannelmixer=aa={wm_alpha:.2f}[wm]")
            filter_parts.append(f"{cur_v}[wm]overlay={wm_xy}[with_wm]")
            cur_v = "[with_wm]"

    cur_v = apply_sticker_badge_filter(cur_v, sticker_badge, 1080, 1920, filter_parts)
    escaped_ass = escape_ffmpeg_filter_path(ass_path)
    filter_parts.append(f"{cur_v}ass='{escaped_ass}'[vout]")

    audio_map = build_audio_mix_graph(
        speech_input_filter=f"[{voice_idx}:a]",
        bgm_idx=bgm_idx if use_bgm else -1,
        filter_parts=filter_parts,
        total_duration=duration,
        audio_cleanup=audio_cleanup,
        voice_volume=voice_volume,
        bgm_volume=bgm_volume,
        bgm_ducking=bgm_ducking,
        bgm_fade_out=bgm_fade_out,
        bgm_fade_in=bgm_fade_in,
    )

    use_nvenc = supports_nvenc(ffmpeg_exe)
    v_codec_args = (
        ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20"]
        if use_nvenc
        else ["-c:v", "libx264", "-preset", "veryfast"]
    )

    cmd.extend([
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-map",
        audio_map,
        *v_codec_args,
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ])

    subprocess.run(cmd, check=True)
    encoder_label = "h264_nvenc (GPU)" if use_nvenc else "libx264 (CPU)"
    print(f"[Hermes][Step 4] Rendered 1080x1920 {fps}fps MP4 [{encoder_label}] -> {out_mp4}")


def run_hermes(
    topic: str,
    style: str = DEFAULT_STYLE,
    voice: str = DEFAULT_VOICE,
    output_dir: Path = OUTPUT_DIR,
    storyboard: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute the full 4-step Hermes Agent Cloud Studio pipeline and return the manifest."""
    load_dotenv_file(REPO_ROOT / ".env")
    output_dir.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    sb = storyboard or {}
    slug = slugify(topic)
    work_dir = WORK_ROOT / slug
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "asset-provenance.json").unlink(missing_ok=True)
    ffmpeg_exe = get_ffmpeg_exe()

    print(f"[Hermes] Starting Cloud Studio pipeline | topic={topic!r} | style={style!r}")
    if sb.get("segments"):
        package = {
            "title": sb.get("title") or f"{topic[:46]} | Never Give Up #Shorts",
            "description": sb.get("description") or f"{topic} #Shorts",
            "tags": sb.get("tags", ["shorts", "anime", "motivation"]),
            "pinned_comment": sb.get("pinned_comment", ""),
            "source": "storyboard",
            "segments": sb["segments"],
        }
    else:
        package = generate_script(topic, style)
    print(f"[Hermes][Step 1] Script ready ({package['source']}): {package['title']!r}")

    image_paths = generate_manga_images(package["segments"], style, work_dir, ffmpeg_exe)
    caption_style = str(sb.get("caption_style", "crimson-impact"))
    caption_position = str(sb.get("caption_position", "bottom"))
    font_scale = float(sb.get("font_scale", 1.0))
    audio_mode = str(sb.get("audio_mode", "hindi-tts"))
    custom_vo = str(sb.get("custom_voiceover_path", "")).strip()
    audio_cleanup = bool(sb.get("audio_cleanup", False))

    if audio_mode == "custom-voiceover" and custom_vo and Path(custom_vo).exists():
        voice_path, ass_path, timed_segments, duration = build_custom_voiceover_and_ass(
            package["segments"],
            Path(custom_vo),
            work_dir,
            ffmpeg_exe,
            audio_cleanup=audio_cleanup,
            caption_style=caption_style,
            caption_position=caption_position,
            font_scale=font_scale,
        )
    else:
        voice_path, ass_path, timed_segments, duration = generate_hindi_voice_and_ass(
            package["segments"],
            voice,
            work_dir,
            ffmpeg_exe,
            caption_style=caption_style,
            caption_position=caption_position,
            font_scale=font_scale,
        )

    provenance_path = work_dir / "asset-provenance.json"
    provenance_records = json.loads(provenance_path.read_text(encoding="utf-8")) if provenance_path.exists() else []
    voice_records = [record for record in provenance_records if record.get("assetType") == "voiceover-segment"]
    provenance_records = [record for record in provenance_records if record.get("assetType") != "voiceover-segment"]
    if audio_mode == "custom-voiceover" and custom_vo and Path(custom_vo).exists():
        voice_record = {
            "filename": voice_path.name,
            "assetType": "voiceover",
            "sourceProvider": "owner-provided audio",
            "model": "custom voiceover",
            "originalUrl": f"local://owner-provided/{Path(custom_vo).name}",
            "licenceName": "Rights review required",
            "licenceUrl": "",
            "verificationStatus": "unverified",
        }
    else:
        providers = sorted({str(record.get("sourceProvider") or "unrecorded-provider") for record in voice_records})
        models = sorted({str(record.get("model") or "unrecorded-model") for record in voice_records})
        source_uris = sorted({str(record.get("originalUrl") or "") for record in voice_records if record.get("originalUrl")})
        terms_urls = sorted({str(record.get("termsUrl") or "") for record in voice_records if record.get("termsUrl")})
        voice_record = {
            "filename": voice_path.name,
            "assetType": "voiceover",
            "sourceProvider": ", ".join(providers) if providers else "unrecorded-provider",
            "model": ", ".join(models) if models else "unrecorded-model",
            "originalUrl": "; ".join(source_uris) or "local://voiceover-provider-unrecorded",
            "termsUrl": "; ".join(terms_urls),
            "licenceName": "Rights review required",
            "licenceUrl": "",
            "verificationStatus": "unverified",
        }
    provenance_records.append(voice_record)

    bgm_path = resolve_bgm_path(str(sb.get("bgm", "auto")), ffmpeg_exe)
    if bgm_path is not None:
        generated_bgm = bgm_path.name in {
            "ambient_dark_auto.mp3",
            "bgm_rage_phonk.mp3",
            "bgm_epic_awakening.mp3",
            "bgm_sad_emotional.mp3",
            "bgm_dark_aura.mp3",
        }
        source_code = (
            "local://media_pipeline.py#ensure_default_bgm"
            if bgm_path.name == "ambient_dark_auto.mp3"
            else "local://media_pipeline.py#ensure_emotion_bgm"
            if generated_bgm
            else f"local://owner-provided-soundtrack/{bgm_path.name}"
        )
        provenance_records.append(
            {
                "filename": bgm_path.name,
                "assetType": "audio",
                "sourceProvider": "FFmpeg lavfi" if generated_bgm else "local project asset",
                "model": "procedural sine-wave soundtrack" if generated_bgm else "owner-provided soundtrack",
                "originalUrl": f"local://soundtrack/{bgm_path.name}",
                "sourceCode": source_code,
                "licenceName": "Rights review required",
                "licenceUrl": "",
                "verificationStatus": "unverified",
            }
        )
    provenance_path.write_text(json.dumps(provenance_records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    out_mp4 = output_dir / f"{slug}.mp4"
    out_meta = output_dir / f"{slug}.json"
    render_short_video(
        ffmpeg_exe,
        image_paths,
        timed_segments,
        voice_path,
        ass_path,
        duration,
        out_mp4,
        bgm_choice=bgm_path.name if bgm_path is not None else "none",
        filter_preset=str(sb.get("filter_preset", "studio")),
        adjust=sb.get("adjust"),
        effect=str(sb.get("effect", "cinema-slit")),
        sticker_badge=str(sb.get("sticker_badge", "none")),
        audio_cleanup=audio_cleanup,
        voice_volume=float(sb.get("voice_volume", 1.0)),
        bgm_volume=float(sb.get("bgm_volume", 0.18)),
        bgm_ducking=bool(sb.get("bgm_ducking", True)),
        bgm_fade_out=float(sb.get("bgm_fade_out", 1.2)),
        bgm_fade_in=float(sb.get("bgm_fade_in", 0.0)),
        export_fps=int(sb.get("export_fps", 30)),
    )

    script_json_path = work_dir / f"{slug}_script.json"
    script_txt_path = work_dir / f"{slug}_script.txt"
    full_hindi_script = " ".join(s["voice_hindi"] for s in timed_segments)
    script_txt_path.write_text(full_hindi_script, encoding="utf-8")

    meta_payload = {
        "title": package["title"][:100],
        "description": package["description"],
        "tags": package.get("tags", []),
        "pinned_comment": package.get("pinned_comment", ""),
        "topic": topic,
        "style": style,
        "source": package["source"],
        "script_provenance": package["source"],
        "caption_language": "hi",
        "segments": timed_segments,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    meta_text = json.dumps(meta_payload, indent=2, ensure_ascii=False)
    out_meta.write_text(meta_text, encoding="utf-8")
    script_json_path.write_text(meta_text, encoding="utf-8")

    manifest = {
        "slug": slug,
        "topic": topic,
        "style": style,
        "script_provenance": package["source"],
        "title": meta_payload["title"],
        "duration_seconds": round(duration, 2),
        "script_path": str(script_json_path),
        "script_txt_path": str(script_txt_path),
        "ass_path": str(ass_path),
        "ass_path": str(ass_path),
        "image_paths": [str(p) for p in image_paths],
        "voice_path": str(voice_path),
        "bgm_path": str(bgm_path) if bgm_path is not None else "",
        "asset_provenance": provenance_records,
        "video_path": str(out_mp4),
        "metadata_path": str(out_meta),
        "created_at": meta_payload["created_at"],
    }
    LATEST_MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="ZeroManaHQ Cloud Studio - Hermes Agent")
    parser.add_argument(
        "--topic",
        default=os.environ.get("TOPIC", "Asta Nobody to Everything Motivation in Hindi"),
        help="Video topic",
    )
    parser.add_argument(
        "--style",
        default=os.environ.get("STYLE", DEFAULT_STYLE),
        help="Visual & narrative style (e.g. dark-anime-motivation)",
    )
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="Edge-TTS Hindi voice")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR, help="Directory for final .mp4 + .json")
    args = parser.parse_args()

    manifest = run_hermes(
        topic=args.topic,
        style=args.style,
        voice=args.voice,
        output_dir=args.output_dir,
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
