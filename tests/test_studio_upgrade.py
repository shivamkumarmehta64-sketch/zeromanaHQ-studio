"""Automated tests for YouTube Create-inspired upgrades to ZeroManaHQ AI YT Studio."""

from __future__ import annotations

import base64
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import av
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app_paths import build_worker_cmd
from copyright_guard import audit_project_safety
from hermes_agent import WORK_ROOT, get_ffmpeg_exe
from manga_converter import render_manga_short
from media_pipeline import (
    CAPTION_PRESETS,
    FILTER_PRESETS,
    analyze_bgm_beats_and_waveform,
    build_clip_visual_filters,
    build_xfade_chain,
    clean_and_convert_voiceover,
    detect_audio_silences,
    detach_audio_from_video,
    load_brand_kit,
    remove_silences_from_audio,
    resolve_bgm_path,
    resolve_canvas_dimensions,
    save_brand_kit,
    write_styled_ass,
)
from quality_rater import _fallback_technical_score
from job_manager import JobManager, get_system_health
from project_manager import PROXIES_DIR, delete_project, ensure_source_proxy, inspect_or_clean_cache, load_project, save_project
from studio_desktop import app
from transformer_agent import render_remix_transform
from yt_research_engine import auto_compose_project
from yt_studio_ai import compute_trend_opportunities, generate_ai_thumbnail, generate_channel_growth_coach, generate_seo_pack
from daily_copilot import build_daily_copilot, build_publish_calendar, list_channel_link_targets, suggest_next_slots, toggle_copilot_task
from google_auth import get_oauth_scope_status
from studio_mcp import MCP_PROTOCOL_VERSION, handle_mcp_message, run_stdio_server
from yt_studio_control import (
    add_to_playlist,
    ass_to_srt,
    create_playlist,
    fetch_studio_analytics,
    generate_ai_reply_drafts,
    list_my_channel_videos,
    list_my_playlists,
    list_video_comments,
    moderate_comment,
    post_comment_reply,
    update_live_video,
)


def _make_sample_video(ffmpeg_exe: str, out_mp4: Path, with_audio: bool = True, duration: float = 6.0) -> None:
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=1280x720:rate=30:duration={duration:.2f}",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration:.2f}"])
    cmd.extend(["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "96k"])
    cmd.append(str(out_mp4))
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _make_sample_audio(ffmpeg_exe: str, out_wav: Path, duration: float = 4.5) -> None:
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=330:duration={duration:.2f}",
            str(out_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class StudioUpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ffmpeg_exe = get_ffmpeg_exe()

    def test_aspect_dimensions(self) -> None:
        self.assertEqual(resolve_canvas_dimensions("9:16", "1080p"), (1080, 1920))
        self.assertEqual(resolve_canvas_dimensions("9:16", "720p"), (720, 1280))
        self.assertEqual(resolve_canvas_dimensions("16:9", "1080p"), (1920, 1080))
        self.assertEqual(resolve_canvas_dimensions("1:1", "1080p"), (1080, 1080))
        self.assertEqual(resolve_canvas_dimensions("1:1", "720p"), (720, 720))

    def test_visual_filters_and_xfade_chain(self) -> None:
        for preset in FILTER_PRESETS:
            chain = build_clip_visual_filters(filter_preset=preset, effect="glitch")
            self.assertIn("eq=", chain)
            self.assertIn("rgbashift", chain)

        parts: list[str] = []
        v_lbl, a_lbl, out_dur = build_xfade_chain(
            clip_labels=["[c0]", "[c1]", "[c2]"],
            clip_durs=[3.0, 3.0, 3.0],
            default_transition="wipeleft",
            transition_dur=0.3,
            filter_parts=parts,
            audio_labels=["[a0]", "[a1]", "[a2]"],
        )
        self.assertEqual(v_lbl, "[canvas]")
        self.assertEqual(a_lbl, "[dub_raw]")
        self.assertAlmostEqual(out_dur, 8.4, places=1)
        self.assertTrue(any("xfade=transition=wipeleft" in p for p in parts))
        self.assertTrue(any("acrossfade=" in p for p in parts))

    def test_caption_presets_write_ass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for idx, style in enumerate(CAPTION_PRESETS):
                ass_p = Path(td) / f"cap_{idx}.ass"
                write_styled_ass(
                    [{"start": 0.0, "end": 1.5, "text": "HELLO WORLD"}],
                    ass_p,
                    caption_style=style,
                    caption_position="auto",
                    play_res_x=1080,
                    play_res_y=1920,
                )
                txt = ass_p.read_text(encoding="utf-8")
                self.assertIn("Dialogue: 0,", txt)
                self.assertIn("HELLO WORLD", txt)

    def test_bgm_analysis_and_voiceover_cleanup(self) -> None:
        bgm_path = resolve_bgm_path("auto", self.ffmpeg_exe)
        analysis = analyze_bgm_beats_and_waveform(bgm_path)
        self.assertGreater(analysis["bpm"], 0)
        self.assertGreaterEqual(len(analysis["beats"]), 2)
        self.assertGreaterEqual(len(analysis["waveform"]), 12)

        with tempfile.TemporaryDirectory() as td:
            raw_wav = Path(td) / "raw.wav"
            clean_mp3 = Path(td) / "clean.mp3"
            _make_sample_audio(self.ffmpeg_exe, raw_wav, duration=3.0)
            dur = clean_and_convert_voiceover(raw_wav, clean_mp3, self.ffmpeg_exe, audio_cleanup=True)
            self.assertTrue(clean_mp3.exists())
            self.assertGreaterEqual(dur, 2.5)

    def test_ffmpeg_render_remix_xfade_and_silent_dub_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src_mp4 = tmp / "src.mp4"
            silent_mp4 = tmp / "silent.mp4"
            vo_wav = tmp / "vo.wav"
            vo_mp3 = tmp / "vo.mp3"
            ass_p = tmp / "caps.ass"
            out_720 = tmp / "out_720_xfade.mp4"
            out_sq = tmp / "out_1x1_silent_dub.mp4"

            _make_sample_video(self.ffmpeg_exe, src_mp4, with_audio=True, duration=6.0)
            _make_sample_video(self.ffmpeg_exe, silent_mp4, with_audio=False, duration=5.0)
            _make_sample_audio(self.ffmpeg_exe, vo_wav, duration=4.5)
            clean_and_convert_voiceover(vo_wav, vo_mp3, self.ffmpeg_exe, audio_cleanup=True)
            write_styled_ass(
                [
                    {"start": 0.0, "end": 2.2, "text": "CLIP ONE"},
                    {"start": 2.2, "end": 4.4, "text": "CLIP TWO"},
                ],
                ass_p,
                caption_style="yt-clean",
                play_res_x=720,
                play_res_y=1280,
            )

            segs = [
                {"start_sec": 0.0, "duration_sec": 2.3, "speed": 1.25, "transition": "wipeleft"},
                {"start_sec": 2.0, "duration_sec": 2.3, "speed": 1.0, "transition": "zoomin"},
            ]
            render_remix_transform(
                ffmpeg_exe=self.ffmpeg_exe,
                source_video=src_mp4,
                timed_segments=segs,
                voice_path=vo_mp3,
                ass_path=ass_p,
                duration=4.5,
                out_mp4=out_720,
                mirror=True,
                audio_mode="custom-voiceover",
                bgm_path=resolve_bgm_path("auto", self.ffmpeg_exe),
                aspect_ratio="9:16",
                filter_preset="crimson",
                effect="glitch",
                transition="fade",
                transition_duration=0.25,
                sticker_badge="subscribe",
                audio_cleanup=True,
                export_fps=30,
                export_quality="720p",
            )
            with av.open(str(out_720)) as c:
                self.assertEqual(c.streams.video[0].width, 720)
                self.assertEqual(c.streams.video[0].height, 1280)
                self.assertGreater(len(c.streams.audio), 0)

            # Silent source video + english-dub + 1:1 square should not crash FFmpeg
            render_remix_transform(
                ffmpeg_exe=self.ffmpeg_exe,
                source_video=silent_mp4,
                timed_segments=segs,
                voice_path=None,
                ass_path=ass_p,
                duration=4.3,
                out_mp4=out_sq,
                audio_mode="english-dub",
                bgm_path=None,
                aspect_ratio="1:1",
                filter_preset="noir",
                effect="none",
                transition="zoomin",
                transition_duration=0.2,
                export_quality="720p",
            )
            with av.open(str(out_sq)) as c:
                self.assertEqual(c.streams.video[0].width, 720)
                self.assertEqual(c.streams.video[0].height, 720)
                self.assertGreater(len(c.streams.audio), 0)

    def test_ffmpeg_render_manga_short_with_xfade(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            p1 = tmp / "p1.png"
            p2 = tmp / "p2.png"
            for idx, p in enumerate((p1, p2)):
                subprocess.run(
                    [
                        self.ffmpeg_exe,
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={'#202030' if idx == 0 else '#351018'}:s=800x1000:d=0.1",
                        "-frames:v",
                        "1",
                        str(p),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            vo_wav = tmp / "vo.wav"
            vo_mp3 = tmp / "vo.mp3"
            ass_p = tmp / "caps.ass"
            out_mp4 = tmp / "manga.mp4"
            _make_sample_audio(self.ffmpeg_exe, vo_wav, duration=4.2)
            clean_and_convert_voiceover(vo_wav, vo_mp3, self.ffmpeg_exe, audio_cleanup=False)
            write_styled_ass([{"start": 0.0, "end": 4.0, "text": "MANGA TEST"}], ass_p)

            render_manga_short(
                ffmpeg_exe=self.ffmpeg_exe,
                panels=[p1, p2],
                timed_segments=[
                    {"duration_sec": 2.2, "speed": 1.0},
                    {"duration_sec": 2.2, "speed": 1.2},
                ],
                voice_path=vo_mp3,
                ass_path=ass_p,
                duration=4.2,
                out_mp4=out_mp4,
                aspect_ratio="9:16",
                filter_preset="noir",
                transition="dissolve",
                transition_duration=0.2,
                sticker_badge="part-1",
                export_quality="720p",
            )
            self.assertTrue(out_mp4.exists())
            with av.open(str(out_mp4)) as c:
                self.assertEqual(c.streams.video[0].width, 720)
                self.assertEqual(c.streams.video[0].height, 1280)

    def test_copyright_guard_and_quality_rater(self) -> None:
        audit = audit_project_safety(
            mode="remix-transform",
            audio_mode="custom-voiceover",
            mirror=True,
            bgm="auto",
            watermark_mask_zone="bottom-center",
            segments=[{"duration_sec": 2.2, "voice_hindi": "Original commentary"}],
            filter_preset="crimson",
            transition="wipeleft",
            aspect_ratio="9:16",
            title="Asta AMV #Shorts",
        )
        self.assertEqual(audit["grade"], "SAFE")
        self.assertTrue(audit["publish_recommended"])
        self.assertGreaterEqual(audit["safety_score"], 90)
        self.assertTrue(any(c["id"] == "shorts_feed" and c["status"] == "pass" for c in audit["checks"]))
        self.assertTrue(any(c["id"] == "hook_pace" and c["status"] == "pass" for c in audit["checks"]))

        # Wrong aspect ratio (16:9) tagged as #Shorts should be flagged and blocked from auto-publish
        bad_shorts = audit_project_safety(
            mode="remix-transform",
            audio_mode="hindi-tts",
            segments=[{"duration_sec": 3.4, "voice_hindi": "Slow intro"}],
            aspect_ratio="16:9",
            title="BLACK CLOVER SEASON 2 AMV #shorts",
        )
        self.assertFalse(bad_shorts["publish_recommended"])
        self.assertTrue(any(c["id"] == "shorts_feed" and c["status"] == "fail" for c in bad_shorts["checks"]))
        self.assertTrue(any(c["id"] == "hook_pace" and c["status"] == "warn" for c in bad_shorts["checks"]))

        for w, h in ((1080, 1920), (1920, 1080), (1080, 1080), (720, 1280)):
            res = _fallback_technical_score({"width": w, "height": h, "duration": 15.0, "fps": 30.0, "has_audio": True}, "test")
            self.assertTrue(res["publish_ready"], msg=f"Failed for {w}x{h}")

    def test_fastapi_endpoints(self) -> None:
        client = TestClient(app)

        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("tl-video-lane", home.text)
        self.assertIn("btn-rec-vo", home.text)
        self.assertIn("safe-zone-overlay", home.text)

        boot = client.get("/api/bootstrap")
        self.assertEqual(boot.status_code, 200)
        bdata = boot.json()
        self.assertIn("presets", bdata)
        self.assertIn("transitions", bdata["presets"])
        self.assertIn("filters", bdata["presets"])

        beats = client.get("/api/bgm/analyze?bgm=auto")
        self.assertEqual(beats.status_code, 200)
        self.assertIn("bpm", beats.json())
        self.assertIn("beats", beats.json())

        # Voiceover upload test (restores previous files if absent)
        custom_vo = WORK_ROOT / "custom_voiceover.mp3"
        raw_vo = WORK_ROOT / "raw_voiceover.wav"
        had_custom = custom_vo.exists()
        prev_bytes = custom_vo.read_bytes() if had_custom else None
        try:
            with tempfile.TemporaryDirectory() as td:
                wav = Path(td) / "sample.wav"
                _make_sample_audio(self.ffmpeg_exe, wav, duration=2.0)
                b64 = base64.b64encode(wav.read_bytes()).decode("ascii")
                resp = client.post("/api/voiceover/upload", json={"audio_b64": b64, "ext": "wav", "audio_cleanup": True})
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.json()["ok"])
                self.assertGreaterEqual(resp.json()["duration"], 1.5)
        finally:
            if had_custom and prev_bytes is not None:
                custom_vo.write_bytes(prev_bytes)
            else:
                custom_vo.unlink(missing_ok=True)
            raw_vo.unlink(missing_ok=True)

    def test_clipchamp_features_and_endpoints(self) -> None:
        # 1. Silence detection & removal + Detach audio
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src_mp4 = tmp / "talk.mp4"
            _make_sample_video(self.ffmpeg_exe, src_mp4, with_audio=True, duration=4.0)
            detached_mp3 = tmp / "detached.mp3"
            dur = detach_audio_from_video(src_mp4, detached_mp3, self.ffmpeg_exe, audio_cleanup=True)
            self.assertTrue(detached_mp3.exists())
            self.assertGreaterEqual(dur, 3.0)

            # Create audio with 1.5s tone + 1.2s silence + 1.5s tone
            pause_wav = tmp / "with_pause.wav"
            subprocess.run(
                [
                    self.ffmpeg_exe,
                    "-y",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.4",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=1.2",
                    "-f", "lavfi", "-i", "sine=frequency=520:duration=1.4",
                    "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[a]",
                    "-map", "[a]",
                    str(pause_wav),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            scan = detect_audio_silences(pause_wav, self.ffmpeg_exe, noise_db=-34.0, min_silence_sec=0.45)
            self.assertGreaterEqual(len(scan["silences"]), 1)
            self.assertGreater(scan["total_silence_sec"], 0.8)

            trimmed_mp3 = tmp / "trimmed.mp3"
            trim_res = remove_silences_from_audio(pause_wav, trimmed_mp3, self.ffmpeg_exe)
            self.assertTrue(trimmed_mp3.exists())
            self.assertGreater(trim_res["removed_sec"], 0.6)

        # 2. Auto Compose & Worker Cmd helper
        composed = auto_compose_project(vibe="fast-amv", topic_override="Asta Fast Test")
        self.assertEqual(composed["aspect_ratio"], "9:16")
        self.assertEqual(composed["effect"], "pulse-zoom")
        self.assertGreaterEqual(len(composed["segments"]), 4)
        self.assertIn("transformer_agent.py", " ".join(build_worker_cmd("transformer_agent", ["--help"])))

        # 3. Brand Kit API + UI Clipchamp Elements
        client = TestClient(app)
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("rail-panel-media", home.text)
        self.assertIn("rail-panel-brand", home.text)
        self.assertIn("removeAudioSilences", home.text)
        self.assertIn("detachSourceAudio", home.text)

        bk_get = client.get("/api/brand-kit")
        self.assertEqual(bk_get.status_code, 200)
        self.assertIn("handle", bk_get.json())
        orig_bk = load_brand_kit()
        try:
            bk_post = client.post("/api/brand-kit", json={"watermark_opacity": 0.75})
            self.assertEqual(bk_post.status_code, 200)
            self.assertAlmostEqual(bk_post.json()["brand_kit"]["watermark_opacity"], 0.75)
        finally:
            save_brand_kit(orig_bk)

    def test_hardware_projects_proxy_and_studio_ai(self) -> None:
        # 1. Hardware telemetry & sequential JobManager queue
        health = get_system_health(nvenc_ready=True)
        self.assertGreaterEqual(health["cpu_threads"], 2)
        self.assertGreater(health["disk_free_gb"], 0)
        self.assertTrue(health["nvenc_ready"])

        jm = JobManager()
        jid = jm.enqueue_task("unit_task", "start\n", lambda: ({"ok": True}, "done\n"), label="unit")
        self.assertTrue(jid.startswith("unit_task_"))
        import time

        for _ in range(30):
            snap = jm.snapshot()
            if not snap["running"] and snap["queue_len"] == 0 and snap["status"] == "done":
                break
            time.sleep(0.05)
        self.assertEqual(jm.snapshot()["status"], "done")
        self.assertEqual(jm.snapshot()["progress"], 100)

        # 2. Multi-Project CRUD + Proxy builder + Cache inspection
        sb_path = REPO_ROOT / "cache" / "storyboard_latest.json"
        orig_sb = sb_path.read_text(encoding="utf-8") if sb_path.exists() else None
        created_thumb: Path | None = None
        created_proxy: Path | None = None
        pid = "unit_test_proj_xyz"
        try:
            saved = save_project({"topic": "Unit Test Proj", "mode": "remix-transform", "segments": []}, project_id=pid)
            self.assertEqual(saved["id"], pid)
            loaded = load_project(pid)
            self.assertEqual(loaded["topic"], "Unit Test Proj")

            with tempfile.TemporaryDirectory() as td:
                mkv_p = Path(td) / "clip.mkv"
                _make_sample_video(self.ffmpeg_exe, mkv_p, with_audio=True, duration=2.0)
                proxy = ensure_source_proxy(mkv_p, ffmpeg_exe=self.ffmpeg_exe, max_seconds=10)
                created_proxy = Path(proxy["proxy_path"])
                self.assertTrue(created_proxy.exists())
                self.assertIn("/media/proxy/", proxy["proxy_url"])

            cache_stat = inspect_or_clean_cache(clean=False)
            self.assertIn("breakdown_mb", cache_stat)

            # 3. Studio AI Suite: SEO pack, 1280x720 Thumbnail, Trend Opportunity, Growth Coach
            seo = generate_seo_pack(topic="Asta Anti Magic Secret", mode="remix-transform", script_summary="Fast hook edit")
            self.assertGreaterEqual(len(seo["titles"]), 3)
            self.assertGreaterEqual(len(seo["hooks"]), 3)

            thumb = generate_ai_thumbnail(
                headline="ZERO MANA TRUTH",
                badge="HINDI",
                ai_prompt="",
                variant="A",
                out_name="unit_test_thumb_xyz",
            )
            created_thumb = Path(thumb["path"])
            self.assertTrue(created_thumb.exists())

            scored = compute_trend_opportunities([{"title": "Test", "views": 5000, "format": "Short"}], channel_median_views=50)
            self.assertGreaterEqual(scored[0]["opportunity_score"], 50)

            # 4. FastAPI Endpoints (bootstrap system/projects/cache + SEO + Coach + cancel)
            client = TestClient(app)
            boot = client.get("/api/bootstrap").json()
            self.assertIn("system", boot)
            self.assertIn("projects", boot)
            self.assertIn("cache", boot)

            p_res = client.post("/api/projects/save", json={"project_id": pid, "storyboard": {"topic": "Unit API"}})
            self.assertEqual(p_res.status_code, 200)
            self.assertEqual(client.post("/api/projects/load", json={"project_id": pid}).json()["storyboard"]["topic"], "Unit API")
            self.assertEqual(client.get("/api/projects").status_code, 200)
            self.assertEqual(client.post("/api/projects/delete", json={"project_id": pid}).status_code, 200)

            seo_api = client.post("/api/studio/seo", json={"topic": "JJK Sukuna", "mode": "remix-transform"})
            self.assertEqual(seo_api.status_code, 200)
            self.assertIn("titles", seo_api.json())

            coach_api = client.get("/api/studio/coach?refresh=false")
            self.assertEqual(coach_api.status_code, 200)
            self.assertIn("next_videos", coach_api.json())

            cancel_api = client.post("/api/job/cancel")
            self.assertEqual(cancel_api.status_code, 200)
        finally:
            delete_project(pid)
            if created_thumb and created_thumb.exists():
                created_thumb.unlink(missing_ok=True)
            if created_proxy and created_proxy.exists():
                created_proxy.unlink(missing_ok=True)
            if orig_sb is not None:
                sb_path.write_text(orig_sb, encoding="utf-8")

    def test_youtube_studio_control_and_daily_copilot(self) -> None:
        # Mock YouTube Data API v3 + Analytics v2 resource objects (offline, zero live mutations)
        class _Exec:
            def __init__(self, data):
                self._data = data

            def execute(self):
                return self._data

        class _FakeYT:
            def __init__(self):
                self.updated_body = None
                self.replied_body = None
                self.moderated = None
                self.added_item = None

            def channels(self):
                return self

            def playlistItems(self):
                return self

            def videos(self):
                return self

            def commentThreads(self):
                return self

            def comments(self):
                return self

            def playlists(self):
                return self

            def list(self, **kwargs):
                if "mine" in kwargs and kwargs.get("part", "").startswith("id,"):
                    return _Exec({
                        "items": [{
                            "id": "CH1",
                            "snippet": {"title": "ZeroManaHQ"},
                            "statistics": {"subscriberCount": "109", "viewCount": "5000", "videoCount": "12"},
                            "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}},
                        }]
                    })
                if "mine" in kwargs and "contentDetails" in kwargs.get("part", ""):
                    return _Exec({
                        "items": [{
                            "id": "PL1",
                            "snippet": {"title": "Black Clover Hindi", "description": ""},
                            "status": {"privacyStatus": "public"},
                            "contentDetails": {"itemCount": 4},
                        }]
                    })
                if "mine" in kwargs:
                    return _Exec({"items": [{"id": "CH1"}]})
                if "playlistId" in kwargs:
                    return _Exec({"items": [{"contentDetails": {"videoId": "VID1"}}]})
                if "allThreadsRelatedToChannelId" in kwargs or "videoId" in kwargs:
                    return _Exec({
                        "items": [{
                            "id": "TH1",
                            "snippet": {
                                "totalReplyCount": 0,
                                "canReply": True,
                                "topLevelComment": {
                                    "id": "CMT1",
                                    "snippet": {
                                        "videoId": "VID1",
                                        "authorDisplayName": "AnimeFan",
                                        "textDisplay": "Which episode is this Asta fight from?",
                                        "likeCount": 4,
                                        "publishedAt": "2026-12-01T10:00:00Z",
                                    },
                                },
                            },
                            "replies": {"comments": []},
                        }]
                    })
                return _Exec({
                    "items": [{
                        "id": "VID1",
                        "snippet": {
                            "title": "Old Title #Shorts",
                            "description": "Old desc",
                            "tags": ["anime"],
                            "categoryId": "24",
                            "publishedAt": "2026-12-01T10:00:00Z",
                            "thumbnails": {"default": {"url": "https://i.ytimg.com/vi/VID1/hqdefault.jpg"}},
                        },
                        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
                        "statistics": {"viewCount": "250", "likeCount": "20", "commentCount": "3"},
                        "contentDetails": {"duration": "PT35S"},
                    }]
                })

            def update(self, **kwargs):
                self.updated_body = kwargs["body"]
                return _Exec(kwargs["body"])

            def insert(self, **kwargs):
                body = kwargs.get("body", {})
                if "parentId" in body.get("snippet", {}):
                    self.replied_body = body
                    return _Exec({"id": "REP1"})
                if "playlistId" in body.get("snippet", {}):
                    self.added_item = body
                    return _Exec({"id": "PLI1"})
                return _Exec({"id": "PL_NEW", "snippet": body.get("snippet", {})})

            def setModerationStatus(self, **kwargs):
                self.moderated = kwargs
                return _Exec({})

        class _FakeAnalytics:
            def reports(self):
                return self

            def query(self, **kwargs):
                if kwargs.get("dimensions") == "insightTrafficSourceType":
                    return _Exec({"rows": [["SHORTS", 4000], ["YT_SEARCH", 350]]})
                if kwargs.get("dimensions") == "video":
                    return _Exec({"rows": [["VID1", 250, 28.5, 92.0, 120.0]]})
                if kwargs.get("filters") == "creatorContentType==SHORTS":
                    return _Exec({"rows": [[4500]]})
                if "averageViewDuration" in kwargs.get("metrics", ""):
                    return _Exec({"rows": [[5000, 18000, 32.0, 88.5, 220, 18]]})
                return _Exec({"rows": [[36000, 8000]]})

        fake_yt = _FakeYT()
        fake_ya = _FakeAnalytics()

        # Backup caches touched during test
        studio_cache = REPO_ROOT / "cache" / "studio_videos_cache.json"
        analytics_cache = REPO_ROOT / "cache" / "yt_analytics_cache.json"
        copilot_cache = REPO_ROOT / "cache" / "daily_copilot.json"
        orig_sc = studio_cache.read_text(encoding="utf-8") if studio_cache.exists() else None
        orig_ac = analytics_cache.read_text(encoding="utf-8") if analytics_cache.exists() else None
        orig_cc = copilot_cache.read_text(encoding="utf-8") if copilot_cache.exists() else None

        try:
            # 1. Scope inspection helper
            scopes = get_oauth_scope_status()
            self.assertIn("needs_reauth", scopes)

            # 2. ASS -> SRT subtitle conversion for YouTube Captions upload
            with tempfile.TemporaryDirectory() as td:
                ass_p = Path(td) / "sub.ass"
                ass_p.write_text("Dialogue: 0,0:00:00.00,0:00:02.50,Default,,0,0,0,,ZERO MANA POWER\n", encoding="utf-8")
                srt_p = ass_to_srt(ass_p)
                self.assertTrue(srt_p.exists())
                srt_txt = srt_p.read_text(encoding="utf-8")
                self.assertIn("00:00:00,000 --> 00:00:02,500", srt_txt)
                self.assertIn("ZERO MANA POWER", srt_txt)

            # 3. Video list, update (with schedule), comments + AI replies, playlists & analytics
            vids = list_my_channel_videos(youtube=fake_yt)
            self.assertTrue(vids["ok"])
            self.assertEqual(vids["videos"][0]["privacy_status"], "private")

            upd = update_live_video(
                "VID1",
                title="Updated Title #Shorts",
                privacy_status="public",
                publish_at="2026-12-03T18:30",
                youtube=fake_yt,
            )
            self.assertTrue(upd["ok"])
            self.assertEqual(fake_yt.updated_body["status"]["privacyStatus"], "private")
            self.assertIn("publishAt", fake_yt.updated_body["status"])

            cmts = list_video_comments(youtube=fake_yt)
            self.assertTrue(cmts["ok"])
            drafts = generate_ai_reply_drafts(cmts["comments"], video_title="Black Clover")
            self.assertIn("CMT1", drafts)
            self.assertTrue(post_comment_reply("CMT1", drafts["CMT1"], youtube=fake_yt)["ok"])
            self.assertTrue(moderate_comment("CMT1", "heldForReview", youtube=fake_yt)["ok"])

            self.assertEqual(list_my_playlists(youtube=fake_yt)["playlists"][0]["id"], "PL1")
            self.assertTrue(create_playlist("JJK Hindi", youtube=fake_yt)["ok"])
            self.assertTrue(add_to_playlist("PL1", "VID1", youtube=fake_yt)["ok"])

            ana = fetch_studio_analytics(analytics_svc=fake_ya, youtube=fake_yt, force_refresh=True)
            self.assertTrue(ana["ok"])
            self.assertEqual(ana["ypp"]["watch_hours_365d"], 600.0)
            self.assertEqual(ana["per_video"]["VID1"]["avd_sec"], 28.5)

            # 4. Daily Copilot, Publish Calendar & Channel Link Targets
            cop = build_daily_copilot(force_refresh=True)
            self.assertGreaterEqual(len(cop["tasks"]), 4)
            toggled = toggle_copilot_task("daily_hook_short", done=True)
            self.assertTrue(toggled["done"]["daily_hook_short"])
            slots = suggest_next_slots(days=3)
            self.assertEqual(len(slots), 3)
            self.assertGreaterEqual(len(build_publish_calendar()["days"]), 3)
            self.assertTrue(isinstance(list_channel_link_targets(), list))

            # 5. FastAPI Studio & Copilot endpoints + cached Coach startup
            client = TestClient(app)
            self.assertEqual(client.get("/api/copilot/daily").status_code, 200)
            self.assertEqual(client.get("/api/copilot/calendar").status_code, 200)
            self.assertEqual(
                client.post("/api/copilot/toggle", json={"task_id": "daily_ai_original", "done": True}).status_code,
                200,
            )
            self.assertEqual(client.get("/api/studio/videos").status_code, 200)
            draft_resp = client.post(
                "/api/studio/comments/ai-drafts",
                json={"comments": [{"comment_id": "C1", "author": "U", "text": "Awesome!"}]},
            )
            self.assertEqual(draft_resp.status_code, 200)
            self.assertIn("C1", draft_resp.json()["drafts"])
        finally:
            for path_p, orig_txt in ((studio_cache, orig_sc), (analytics_cache, orig_ac), (copilot_cache, orig_cc)):
                if orig_txt is not None:
                    path_p.write_text(orig_txt, encoding="utf-8")
                else:
                    path_p.unlink(missing_ok=True)

    def test_mcp_server_and_http_bridge(self) -> None:
        import io
        import json

        # 1. Protocol handshake + notification handling
        init_resp = handle_mcp_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(init_resp["result"]["protocolVersion"], MCP_PROTOCOL_VERSION)
        self.assertIsNone(handle_mcp_message({"jsonrpc": "2.0", "method": "notifications/initialized"}))

        tools_resp = handle_mcp_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
        self.assertGreaterEqual(len(tool_names), 12)
        self.assertIn("render_video", tool_names)
        self.assertIn("manage_channel_videos", tool_names)

        # 2. Safe read & AI calls + confirmation guard on live mutations
        status_call = handle_mcp_message({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "get_studio_status", "arguments": {}},
        })
        self.assertFalse(status_call["result"]["isError"])
        status_data = json.loads(status_call["result"]["content"][0]["text"])
        self.assertIn("oauth_scopes", status_data)

        mut_guard = handle_mcp_message({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "manage_channel_videos", "arguments": {"action": "update", "video_id": "V1", "title": "X"}},
        })
        mut_json = json.loads(mut_guard["result"]["content"][0]["text"])
        self.assertTrue(mut_json["confirmation_required"])

        cmt_guard = handle_mcp_message({
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "manage_comments_ai", "arguments": {"action": "post_reply", "parent_comment_id": "C1", "text": "Hi"}},
        })
        self.assertTrue(json.loads(cmt_guard["result"]["content"][0]["text"])["confirmation_required"])

        # 3. Resources read + stdio line-delimited transport roundtrip
        res_list = handle_mcp_message({"jsonrpc": "2.0", "id": 6, "method": "resources/list"})
        self.assertEqual(len(res_list["result"]["resources"]), 3)

        in_buf = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 11, "method": "resources/read", "params": {"uri": "zeromanahq://status"}}) + "\n"
        )
        out_buf = io.StringIO()
        run_stdio_server(in_buf, out_buf)
        lines = [json.loads(line) for line in out_buf.getvalue().strip().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["id"], 10)
        self.assertEqual(lines[1]["id"], 11)

        # 4. FastAPI HTTP MCP config & JSON-RPC endpoint
        client = TestClient(app)
        cfg = client.get("/api/mcp/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertIn("mcpServers", cfg.json())

        rpc_http = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 99, "method": "tools/list"})
        self.assertEqual(rpc_http.status_code, 200)
        self.assertIn("tools", rpc_http.json()["result"])

    def test_sandboxed_ai_copilot_endpoints(self) -> None:
        import os
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from studio_desktop import app

        client = TestClient(app)
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            # Safe read tool + UI action should auto-run; clean_cache must wait for confirmation
            res = client.post(
                "/api/copilot/chat",
                json={"message": "Check RAM status, switch to 9:16, and clean cache", "editor_context": {}},
            )
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertTrue(body["ok"])
            tools_ran = [t["tool"] for t in body["tool_results"]]
            self.assertIn("get_studio_status", tools_ran)
            self.assertIn("set_editor_state", tools_ran)
            pending = [p["tool"] for p in body["pending_confirmations"]]
            self.assertIn("clean_cache", pending)

        # Unlisted / shell-like tools must be blocked with 403
        blocked = client.post("/api/copilot/execute", json={"tool": "run_powershell", "args": {}, "confirmed": True})
        self.assertEqual(blocked.status_code, 403)

        # Sensitive tools without confirmed=True must be rejected with 400
        unconfirmed = client.post("/api/copilot/execute", json={"tool": "clean_cache", "args": {}, "confirmed": False})
        self.assertEqual(unconfirmed.status_code, 400)

        # Viral EN+JP Shorts prompt should configure en-jp-mix, SEO, and confirmation-gated render
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            viral = client.post(
                "/api/copilot/chat",
                json={"message": "Remove Hindi voice, add original English + Japanese mix with BGM and viral Shorts visuals", "editor_context": {"topic": "Solo Leveling"}},
            )
            self.assertEqual(viral.status_code, 200)
            vbody = viral.json()
            self.assertEqual(vbody["ui_actions"][0]["args"]["audio_mode"], "en-jp-mix")
            self.assertEqual(vbody["ui_actions"][0]["args"]["aspect_ratio"], "9:16")
            self.assertEqual(vbody["ui_actions"][0]["args"]["filter_preset"], "anime-pop")
            self.assertIn("generate_seo_and_hooks", [t["tool"] for t in vbody["tool_results"]])
            self.assertIn("render_video", [p["tool"] for p in vbody["pending_confirmations"]])

        # Critic AI & Troubleshooter endpoints
        critic_res = client.post("/api/critic/audit?refresh=false")
        self.assertEqual(critic_res.status_code, 200)
        cbody = critic_res.json()
        self.assertTrue(cbody["ok"])
        self.assertIn("audits", cbody)
        self.assertIn("troubles", cbody)
        self.assertEqual(client.get("/api/critic/report").status_code, 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
