"""ZeroManaHQ Studio — Apple Control Center Desktop App.

Serves a macOS-inspired frosted-glass dark Control Center on localhost:8766 with:
- 1-click AI Recreate & Remix Transform (transformer_agent.py)
- Source video picker from source_videos/ & output_shorts/
- Shorts Library switcher with thumbnail + 9:16 player + per-video Upload/Delete
- Masked .env Settings drawer for API keys & OAuth tokens
- Live status pills (Gemini, Cloudflare AI, Google OAuth, RTX NVENC, BGM)
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

from google_auth import has_oauth_config, load_dotenv_file, update_dotenv_keys
from hermes_agent import get_ffmpeg_exe, supports_nvenc
from media_pipeline import list_bgm_tracks

REPO_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = REPO_ROOT / "export"
SOURCE_DIR = REPO_ROOT / "RAW footage"
CACHE_DIR = REPO_ROOT / "cache"
ENV_PATH = REPO_ROOT / ".env"
LATEST_MANIFEST = CACHE_DIR / "hermes_latest.json"
STORYBOARD_PATH = CACHE_DIR / "storyboard_latest.json"
LOGO_PATH = REPO_ROOT / "STYLE refrence" / "zeromanahq_custom_logo.png"
BGM_PATH = REPO_ROOT / "STYLE refrence" / "bgm.mp3"

JOB_LOCK = threading.Lock()
CURRENT_JOB: dict[str, Any] = {"running": False, "action": "idle", "status": "idle", "log": ""}

ALLOWED_ENV_KEYS = (
    "GEMINI_API_KEY",
    "CF_ACCOUNT_ID",
    "CF_API_TOKEN",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REFRESH_TOKEN",
    "GOOGLE_DRIVE_FOLDER_ID",
)

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ZeroManaHQ Control Center</title>
  <link rel="icon" type="image/png" href="/logo.png" />
  <style>
    :root {
      --bg: #070709;
      --glass: rgba(26, 26, 30, 0.74);
      --glass-hover: rgba(44, 44, 52, 0.88);
      --border: rgba(255, 255, 255, 0.11);
      --text: #f5f5f7;
      --muted: #9898a2;
      --accent: #ff2d38;
      --green: #30d158;
      --blue: #0a84ff;
      --amber: #ff9f0a;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      background:
        radial-gradient(circle at 15% 10%, rgba(255, 45, 56, 0.16), transparent 36%),
        radial-gradient(circle at 85% 88%, rgba(10, 132, 255, 0.14), transparent 40%),
        var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
      padding: 22px;
    }
    .shell { max-width: 1180px; margin: 0 auto; display: grid; gap: 16px; }
    .glass {
      background: var(--glass);
      backdrop-filter: blur(28px) saturate(160%);
      -webkit-backdrop-filter: blur(28px) saturate(160%);
      border: 1px solid var(--border);
      border-radius: 22px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.48);
    }
    .topbar {
      display: flex; align-items: center; justify-content: space-between;
      padding: 14px 20px; gap: 14px; flex-wrap: wrap;
    }
    .brand { display: flex; align-items: center; gap: 14px; }
    .brand img {
      width: 46px; height: 46px; border-radius: 13px;
      border: 1px solid rgba(255,255,255,0.2); object-fit: cover;
    }
    .brand h1 { font-size: 18px; font-weight: 700; letter-spacing: -0.02em; }
    .brand p { font-size: 12px; color: var(--muted); margin-top: 2px; }
    .right-bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .pills { display: flex; flex-wrap: wrap; gap: 7px; }
    .pill {
      display: inline-flex; align-items: center; gap: 6px;
      padding: 5px 11px; border-radius: 999px;
      font-size: 11.5px; font-weight: 600;
      background: rgba(255,255,255,0.06);
      border: 1px solid rgba(255,255,255,0.09);
      color: var(--muted);
    }
    .dot { width: 7px; height: 7px; border-radius: 50%; background: #555; }
    .pill.ok { color: #e9fce9; border-color: rgba(48, 209, 88, 0.35); background: rgba(48, 209, 88, 0.12); }
    .pill.ok .dot { background: var(--green); box-shadow: 0 0 8px var(--green); }
    .icon-btn {
      padding: 7px 12px; border-radius: 12px; border: 1px solid var(--border);
      background: rgba(255,255,255,0.07); color: var(--text);
      font-size: 12.5px; font-weight: 600; cursor: pointer;
    }
    .icon-btn:hover { background: var(--glass-hover); }
    .grid { display: grid; grid-template-columns: 1.25fr 0.75fr; gap: 16px; }
    @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } }
    .card { padding: 20px; display: flex; flex-direction: column; gap: 14px; }
    .section-title {
      font-size: 11.5px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.08em; color: var(--muted);
      display: flex; justify-content: space-between; align-items: center;
    }
    .seg {
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;
      background: rgba(0,0,0,0.35); padding: 4px; border-radius: 14px;
      border: 1px solid rgba(255,255,255,0.08);
    }
    .seg button {
      padding: 9px 12px; border: none; border-radius: 10px;
      background: transparent; color: var(--muted); font-size: 13px; font-weight: 600; cursor: pointer;
    }
    .seg button.active { background: rgba(255,255,255,0.13); color: var(--text); }
    .inputs { display: grid; grid-template-columns: 1.4fr 1fr; gap: 10px; }
    @media (max-width: 640px) { .inputs { grid-template-columns: 1fr; } }
    input, select {
      width: 100%; padding: 11px 13px; border-radius: 13px;
      background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12);
      color: var(--text); font-size: 13.5px; outline: none;
    }
    select option { background: #18181c; color: #f5f5f7; }
    input:focus, select:focus { border-color: var(--accent); background: rgba(255,255,255,0.09); }
    .source-row { display: none; gap: 10px; grid-template-columns: 1fr 1fr; }
    .source-row.show { display: grid; }
    .bento { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .tile {
      border: 1px solid var(--border); background: rgba(255,255,255,0.05);
      border-radius: 17px; padding: 14px; text-align: left; color: var(--text);
      cursor: pointer; transition: transform 0.15s ease, background 0.15s ease, border-color 0.15s ease;
      display: flex; flex-direction: column; gap: 6px;
    }
    .tile:hover:not(:disabled) { transform: translateY(-2px); background: var(--glass-hover); border-color: rgba(255,255,255,0.22); }
    .tile:disabled { opacity: 0.5; cursor: not-allowed; }
    .tile.primary {
      grid-column: span 2;
      background: linear-gradient(135deg, rgba(255, 45, 56, 0.28), rgba(165, 16, 26, 0.22));
      border-color: rgba(255, 45, 56, 0.45);
    }
    .tile .icon {
      width: 32px; height: 32px; border-radius: 9px; display: grid; place-items: center;
      font-size: 15px; font-weight: 700; background: rgba(255,255,255,0.1);
    }
    .tile.primary .icon { background: var(--accent); color: white; }
    .tile strong { font-size: 14.5px; font-weight: 650; }
    .tile span { font-size: 11.5px; color: var(--muted); }
    .log-box {
      background: rgba(0, 0, 0, 0.58); border: 1px solid rgba(255,255,255,0.08);
      border-radius: 15px; padding: 12px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11.5px; line-height: 1.5; color: #d6d6de;
      height: 190px; overflow-y: auto; white-space: pre-wrap;
    }
    .preview-wrap { display: flex; flex-direction: column; align-items: center; gap: 12px; }
    video {
      width: 100%; max-width: 260px; aspect-ratio: 9 / 16;
      border-radius: 18px; background: #000; border: 1px solid rgba(255,255,255,0.14);
    }
    .meta-line { font-size: 12px; color: var(--muted); text-align: center; }
    .library {
      width: 100%; display: flex; flex-direction: column; gap: 8px;
      max-height: 220px; overflow-y: auto;
    }
    .lib-item {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 9px 11px; border-radius: 12px;
      background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.08);
      font-size: 12px; cursor: pointer;
    }
    .lib-item:hover, .lib-item.active { background: rgba(255,255,255,0.12); border-color: rgba(255,45,56,0.45); }
    .lib-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 210px; font-weight: 600; }
    .lib-size { color: var(--muted); font-size: 11px; }
    .modal-backdrop {
      position: fixed; inset: 0; background: rgba(0,0,0,0.68);
      backdrop-filter: blur(8px); display: none; place-items: center; padding: 20px; z-index: 50;
    }
    .modal-backdrop.open { display: grid; }
    .modal { width: 100%; max-width: 520px; padding: 22px; display: flex; flex-direction: column; gap: 12px; }
    .field { display: flex; flex-direction: column; gap: 4px; }
    .field label { font-size: 11.5px; color: var(--muted); font-weight: 600; }
    .modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 6px; }
    .btn-primary {
      padding: 10px 16px; border-radius: 12px; border: none;
      background: var(--accent); color: #fff; font-weight: 650; cursor: pointer;
    }
    .toast {
      position: fixed; bottom: 20px; right: 20px; padding: 11px 16px; border-radius: 14px;
      background: rgba(30, 30, 36, 0.95); border: 1px solid var(--border);
      font-size: 13px; display: none; z-index: 60;
    }
    .toast.show { display: block; }
  </style>
</head>
<body>
  <div class="shell">
    <header class="glass topbar">
      <div class="brand">
        <img src="/logo.png" alt="ZeroManaHQ" />
        <div>
          <h1>ZeroManaHQ Control Center</h1>
          <p>AI Video Editor · Copyright-Safe Transformer · RTX NVENC</p>
        </div>
      </div>
      <div class="right-bar">
        <div class="pills" id="pills"></div>
        <button class="icon-btn" onclick="openSettings()">⚙ API &amp; OAuth Keys</button>
      </div>
    </header>

    <div class="grid">
      <section class="glass card">
        <div class="section-title">
          <span>Studio Controls</span>
          <span id="job-status">idle</span>
        </div>

        <div class="seg">
          <button id="seg-ai" class="active" onclick="setMode('ai-recreate')">✨ AI Recreate</button>
          <button id="seg-remix" onclick="setMode('remix-transform')">🎬 Reel / Video Remix</button>
          <button id="seg-manga" onclick="setMode('manga-to-short')">📖 Manga → Short</button>
        </div>

        <div class="inputs">
          <input id="topic" value="Asta Nobody to Everything Motivation in Hindi" placeholder="Video Topic (or 'auto' for Reel caption)..." />
          <input id="style" value="dark-anime-motivation" placeholder="Style..." />
        </div>

        <div class="inputs">
          <select id="audio_mode">
            <option value="hindi-tts">🎙 Hindi Voiceover + BGM (YPP-Safe)</option>
            <option value="english-dub">🎬 Original English Dub + BGM (Whisper Captions)</option>
          </select>
          <select id="bgm_pick">
            <option value="auto">🎵 BGM: Auto (STYLE refrence/bgm or Synth)</option>
            <option value="none">🔇 No BGM</option>
          </select>
        </div>

        <div class="source-row" id="source-row">
          <input id="source_url" value="" placeholder="Paste Instagram Reel / YouTube / TikTok URL..." style="grid-column: span 2;" />
          <select id="source-pick" onchange="if(this.value) document.getElementById('source_video').value=this.value;">
            <option value="">Or pick from RAW footage/ ...</option>
          </select>
          <input id="source_video" value="" placeholder="Or paste local .mp4 / .mkv path..." />
          <label style="grid-column: span 2; display:flex; align-items:center; gap:8px; font-size:12px; color:var(--muted); cursor:pointer;">
            <input type="checkbox" id="mirror_chk" style="width:auto;" /> Mirror clips horizontally (extra copyright-safe)
          </label>
        </div>

        <div class="bento">
          <button class="tile primary" onclick="runAction('render')">
            <div class="icon">▶</div>
            <strong id="render-title">Generate Unique Short (AI Recreate)</strong>
            <span>HyperFrames Hook + Style Cloner + Beat-Sync + Whisper/Edge-TTS + 3-Stage Gemini QC</span>
          </button>
          <button class="tile" onclick="runAction('storyboard')">
            <div class="icon" style="color:var(--amber)">📝</div>
            <strong>Preview Storyboard</strong>
            <span>Build &amp; edit scenes before exporting MP4</span>
          </button>
          <button class="tile" onclick="runAction('analyze_style')">
            <div class="icon" style="color:var(--green)">🎨</div>
            <strong>Clone Style Refs</strong>
            <span>Analyze Reels in STYLE refrence/</span>
          </button>
          <button class="tile" onclick="runAction('drive')">
            <div class="icon" style="color:var(--blue)">☁</div>
            <strong>Upload to Drive</strong>
            <span>/ZeroManaHQ/videos, scripts, images</span>
          </button>
          <button class="tile" onclick="runAction('youtube')">
            <div class="icon" style="color:var(--accent)">▲</div>
            <strong>Upload to YouTube</strong>
            <span>Private Draft (Gated if QC &lt; 7)</span>
          </button>
          <button class="tile" onclick="runAction('oauth')">
            <div class="icon" style="color:var(--amber)">🔑</div>
            <strong>Connect Google OAuth</strong>
            <span>Run setup_oauth.py in browser</span>
          </button>
          <button class="tile" onclick="runAction('open_folder')">
            <div class="icon" style="color:var(--green)">📁</div>
            <strong>Open export</strong>
            <span>Inspect rendered MP4, Thumb &amp; JSON</span>
          </button>
        </div>

        <div id="storyboard-box" style="display:none; background:rgba(0,0,0,0.42); border:1px solid var(--border); border-radius:15px; padding:12px; flex-direction:column; gap:8px;">
          <div class="section-title"><span>Storyboard Editor</span><button class="icon-btn" onclick="exportFromStoryboard()">🚀 Export Final Reel</button></div>
          <input id="sb-title" placeholder="Short Title..." />
          <div id="sb-segments" style="display:flex; flex-direction:column; gap:6px; max-height:170px; overflow-y:auto;"></div>
        </div>

        <pre class="log-box" id="log-box">Ready.</pre>
      </section>

      <aside class="glass card preview-wrap">
        <div class="section-title" style="width:100%;">
          <span>Preview &amp; Shorts Library</span>
          <span id="lib-count">0</span>
        </div>
        <video id="player" controls playsinline src="/latest.mp4"></video>
        <div class="meta-line" id="video-meta">Checking latest output...</div>
        <div id="qc-box" style="width:100%; display:none; grid-template-columns:repeat(3,1fr); gap:6px; font-size:11px;"></div>
        <button class="icon-btn" id="delete-btn" onclick="deleteSelected()" style="display:none; width:100%; border-color:rgba(255,45,56,0.35); color:#ff858b;">🗑 Delete Selected Short</button>
        <div class="library" id="library"></div>
      </aside>
    </div>
  </div>

  <div class="modal-backdrop" id="settings-modal">
    <div class="glass modal">
      <div class="section-title"><span>.env Keys &amp; OAuth Configuration</span></div>
      <div class="field"><label>GEMINI_API_KEY</label><input type="password" id="k-GEMINI_API_KEY" placeholder="Leave blank to keep current" /></div>
      <div class="field"><label>CF_ACCOUNT_ID</label><input type="password" id="k-CF_ACCOUNT_ID" placeholder="Leave blank to keep current" /></div>
      <div class="field"><label>CF_API_TOKEN</label><input type="password" id="k-CF_API_TOKEN" placeholder="Leave blank to keep current" /></div>
      <div class="field"><label>GOOGLE_CLIENT_ID</label><input type="password" id="k-GOOGLE_CLIENT_ID" placeholder="Leave blank to keep current" /></div>
      <div class="field"><label>GOOGLE_CLIENT_SECRET</label><input type="password" id="k-GOOGLE_CLIENT_SECRET" placeholder="Leave blank to keep current" /></div>
      <div class="field"><label>GOOGLE_REFRESH_TOKEN</label><input type="password" id="k-GOOGLE_REFRESH_TOKEN" placeholder="Leave blank to keep current" /></div>
      <div class="modal-actions">
        <button class="icon-btn" onclick="closeSettings()">Cancel</button>
        <button class="btn-primary" onclick="saveSettings()">Save to .env</button>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    let currentMode = 'ai-recreate';
    let selectedVideo = '';

    function showToast(msg) {
      const t = document.getElementById('toast');
      t.textContent = msg;
      t.classList.add('show');
      setTimeout(() => t.classList.remove('show'), 2800);
    }

    function setMode(mode) {
      currentMode = mode;
      document.getElementById('seg-ai').classList.toggle('active', mode === 'ai-recreate');
      document.getElementById('seg-remix').classList.toggle('active', mode === 'remix-transform');
      document.getElementById('seg-manga').classList.toggle('active', mode === 'manga-to-short');
      document.getElementById('source-row').classList.toggle('show', mode === 'remix-transform' || mode === 'manga-to-short');
      document.getElementById('render-title').textContent =
        mode === 'ai-recreate'
          ? 'Generate Unique Short (AI Recreate)'
          : mode === 'manga-to-short'
            ? 'Convert Manga Panels → Animated Short'
            : 'Transform Source Video (Copyright-Safe Remix)';
    }

    function openSettings() { document.getElementById('settings-modal').classList.add('open'); }
    function closeSettings() { document.getElementById('settings-modal').classList.remove('open'); }

    async function saveSettings() {
      const keys = ['GEMINI_API_KEY','CF_ACCOUNT_ID','CF_API_TOKEN','GOOGLE_CLIENT_ID','GOOGLE_CLIENT_SECRET','GOOGLE_REFRESH_TOKEN'];
      const payload = {};
      keys.forEach(k => {
        const val = document.getElementById('k-' + k).value.trim();
        if (val) payload[k] = val;
      });
      const res = await fetch('/api/env', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        keys.forEach(k => document.getElementById('k-' + k).value = '');
        closeSettings();
        showToast('Saved keys to .env');
        refreshAll();
      }
    }

    function selectVideo(name, title) {
      selectedVideo = name;
      document.getElementById('player').src = `/video/${encodeURIComponent(name)}?t=${Date.now()}`;
      document.getElementById('video-meta').textContent = title || name;
      document.getElementById('delete-btn').style.display = name ? 'block' : 'none';
      document.querySelectorAll('.lib-item').forEach(el => {
        el.classList.toggle('active', el.dataset.name === name);
      });
    }

    async function deleteSelected() {
      if (!selectedVideo) return;
      if (!confirm(`Delete ${selectedVideo} and its metadata/thumbnail?`)) return;
      const res = await fetch('/api/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'delete', selected_video: selectedVideo }),
      });
      if (!res.ok) {
        const err = await res.json();
        showToast(err.error || 'Delete failed');
        return;
      }
      showToast(`Deleted ${selectedVideo}`);
      selectedVideo = '';
      document.getElementById('delete-btn').style.display = 'none';
      document.getElementById('player').src = `/latest.mp4?t=${Date.now()}`;
      await refreshAll();
    }

    async function refreshVideos() {
      const res = await fetch('/api/videos');
      const data = await res.json();
      document.getElementById('lib-count').textContent = `${data.videos.length} file(s)`;
      const lib = document.getElementById('library');
      lib.innerHTML = '';
      data.videos.forEach(v => {
        const item = document.createElement('div');
        item.className = 'lib-item' + (selectedVideo === v.name ? ' active' : '');
        item.dataset.name = v.name;
        const nameSpan = document.createElement('span');
        nameSpan.className = 'lib-name';
        nameSpan.title = v.name;
        nameSpan.textContent = v.name;
        const sizeSpan = document.createElement('span');
        sizeSpan.className = 'lib-size';
        sizeSpan.textContent = `${v.size_mb} MB`;
        item.appendChild(nameSpan);
        item.appendChild(sizeSpan);
        item.addEventListener('click', () => selectVideo(v.name, v.title || v.name));
        lib.appendChild(item);
      });

      const sel = document.getElementById('source-pick');
      const cur = sel.value;
      sel.innerHTML = '<option value="">Or pick from RAW footage/ ...</option>';
      data.sources.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.path;
        opt.textContent = `${s.name} (${s.size_mb} MB)`;
        sel.appendChild(opt);
      });
      if (cur) sel.value = cur;

      const bgmSel = document.getElementById('bgm_pick');
      const curBgm = bgmSel.value;
      bgmSel.innerHTML = '<option value="auto">🎵 BGM: Auto (STYLE refrence/bgm or Synth)</option><option value="none">🔇 No BGM</option>';
      (data.bgm || []).forEach(b => {
        const opt = document.createElement('option');
        opt.value = b.name;
        opt.textContent = `🎵 ${b.name}`;
        bgmSel.appendChild(opt);
      });
      if (curBgm) bgmSel.value = curBgm;
    }

    function renderQc(qc) {
      const box = document.getElementById('qc-box');
      if (!qc || !qc.beginning) { box.style.display = 'none'; return; }
      box.style.display = 'grid';
      const stages = [['Beginning', qc.beginning], ['Middle', qc.middle], ['Output', qc.output]];
      box.innerHTML = stages.map(([label, s]) => {
        const sc = Number(s.score || 0);
        const col = sc >= 7 ? 'var(--green)' : 'var(--amber)';
        return `<div style="padding:8px; border-radius:10px; background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.08);" title="${(s.note||'').replace(/"/g,'')}">
          <div style="color:var(--muted); font-weight:600;">${label}</div>
          <div style="font-size:15px; font-weight:700; color:${col};">${sc}/10</div>
        </div>`;
      }).join('');
    }

    let latestQcScore = 10;

    async function refreshStatus() {
      const res = await fetch('/api/status');
      const data = await res.json();
      const pills = [
        ['Gemini', data.env.GEMINI_API_KEY],
        ['Cloudflare AI', data.env.CF_AI],
        ['Google OAuth', data.env.GOOGLE_OAUTH],
        ['RTX NVENC', data.env.NVENC],
        ['HyperFrames', data.env.HYPERFRAMES],
        ['BGM', data.env.BGM],
      ];
      document.getElementById('pills').innerHTML = pills
        .map(([label, ok]) => `<span class="pill ${ok ? 'ok' : ''}"><span class="dot"></span>${label}</span>`)
        .join('');

      document.getElementById('job-status').textContent = `${data.job.action} · ${data.job.status}`;
      const logEl = document.getElementById('log-box');
      if (data.job.log) {
        logEl.textContent = data.job.log;
        logEl.scrollTop = logEl.scrollHeight;
      }
      document.querySelectorAll('.tile').forEach(btn => { btn.disabled = !!data.job.running; });
      if (!selectedVideo && data.latest && data.latest.title) {
        document.getElementById('video-meta').textContent = `${data.latest.title} (${data.latest.duration_seconds}s)`;
        if (data.latest.qc) {
          latestQcScore = Number(data.latest.qc.overall_score || 10);
          renderQc(data.latest.qc);
        }
      }
    }

    let activeStoryboard = null;
    async function loadStoryboard() {
      const res = await fetch('/api/storyboard');
      if (!res.ok) return;
      activeStoryboard = await res.json();
      const box = document.getElementById('storyboard-box');
      box.style.display = 'flex';
      document.getElementById('sb-title').value = activeStoryboard.title || '';
      const segDiv = document.getElementById('sb-segments');
      segDiv.innerHTML = '';
      (activeStoryboard.segments || []).forEach((s, i) => {
        const inp = document.createElement('input');
        inp.value = s.voice_hindi || s.caption_en || '';
        inp.dataset.idx = String(i);
        inp.placeholder = `Scene ${i + 1} text...`;
        segDiv.appendChild(inp);
      });
    }

    async function exportFromStoryboard() {
      if (!activeStoryboard) return;
      activeStoryboard.title = document.getElementById('sb-title').value.trim() || activeStoryboard.title;
      document.querySelectorAll('#sb-segments input').forEach(inp => {
        const i = Number(inp.dataset.idx);
        if (activeStoryboard.segments[i]) {
          activeStoryboard.segments[i].voice_hindi = inp.value.trim();
        }
      });
      await fetch('/api/storyboard', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(activeStoryboard),
      });
      await runAction('export_storyboard');
    }

    async function refreshAll() {
      await Promise.all([refreshStatus(), refreshVideos()]);
    }

    async function runAction(action) {
      const topic = document.getElementById('topic').value.trim();
      const style = document.getElementById('style').value.trim();
      const source_video = document.getElementById('source_video').value.trim();
      const source_url = document.getElementById('source_url').value.trim();
      const audio_mode = document.getElementById('audio_mode').value;
      const bgm = document.getElementById('bgm_pick').value;
      const mirror = !!document.getElementById('mirror_chk').checked;
      let force_upload = false;
      if (action === 'youtube' && latestQcScore < 7) {
        if (!confirm(`3-Stage Gemini QC score is ${latestQcScore}/10 (< 7). Upload anyway?`)) return;
        force_upload = true;
      }
      const res = await fetch('/api/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, topic, style, mode: currentMode, source_video, source_url, audio_mode, bgm, mirror, force_upload, selected_video: selectedVideo }),
      });
      if (!res.ok) {
        const err = await res.json();
        showToast(err.error || 'Action failed');
        return;
      }
      showToast(`Started: ${action}`);
      await refreshAll();
      if (action === 'render' || action === 'storyboard' || action === 'export_storyboard' || action === 'analyze_style') {
        const poll = setInterval(async () => {
          await refreshStatus();
          const st = await (await fetch('/api/status')).json();
          if (!st.job.running) {
            clearInterval(poll);
            if (action === 'storyboard') {
              await loadStoryboard();
              showToast('Storyboard ready to edit!');
              return;
            }
            selectedVideo = '';
            await refreshVideos();
            document.getElementById('player').src = `/latest.mp4?t=${Date.now()}`;
            showToast(action === 'analyze_style' ? 'Style profile updated!' : 'Render complete!');
          }
        }, 1500);
      }
    }

    refreshAll();
    setInterval(refreshStatus, 2500);
  </script>
</body>
</html>
"""


def _start_job(action: str, cmd: list[str]) -> None:
    with JOB_LOCK:
        CURRENT_JOB.update({"running": True, "action": action, "status": "running", "log": f"$ {' '.join(cmd)}\n"})

    def _worker() -> None:
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                with JOB_LOCK:
                    CURRENT_JOB["log"] = str(CURRENT_JOB["log"])[-14000:] + line
            rc = proc.wait()
            with JOB_LOCK:
                CURRENT_JOB["running"] = False
                CURRENT_JOB["status"] = "done" if rc == 0 else f"failed (exit {rc})"
        except Exception as exc:
            with JOB_LOCK:
                CURRENT_JOB["running"] = False
                CURRENT_JOB["status"] = f"error: {exc}"

    threading.Thread(target=_worker, daemon=True).start()


def _get_env_status() -> dict[str, bool]:
    load_dotenv_file(ENV_PATH)
    return {
        "GEMINI_API_KEY": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "CF_AI": bool(os.environ.get("CF_ACCOUNT_ID", "").strip() and os.environ.get("CF_API_TOKEN", "").strip()),
        "GOOGLE_OAUTH": has_oauth_config(),
        "NVENC": supports_nvenc(get_ffmpeg_exe()),
        "HYPERFRAMES": bool(shutil.which("hyperframes")),
        "BGM": bool(list_bgm_tracks()),
    }


def _update_dotenv(updates: dict[str, str]) -> None:
    """Safely update specified keys in .env without touching other lines."""
    filtered = {k: v for k, v in updates.items() if k in ALLOWED_ENV_KEYS and v.strip()}
    update_dotenv_keys(filtered, ENV_PATH)


def _get_latest_manifest() -> dict[str, Any] | None:
    if LATEST_MANIFEST.exists():
        return json.loads(LATEST_MANIFEST.read_text(encoding="utf-8"))
    return None


def _list_media() -> dict[str, list[dict[str, Any]]]:
    videos: list[dict[str, Any]] = []
    if OUTPUT_DIR.exists():
        for p in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True):
            meta_p = p.with_suffix(".json")
            title = p.stem
            if meta_p.exists():
                try:
                    title = json.loads(meta_p.read_text(encoding="utf-8")).get("title", p.stem)
                except Exception:
                    pass
            videos.append({
                "name": p.name,
                "title": title,
                "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
            })

    sources: list[dict[str, Any]] = []
    if SOURCE_DIR.exists():
        for p in sorted(SOURCE_DIR.iterdir()):
            if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm", ".cbz", ".png", ".jpg", ".jpeg", ".webp"}:
                sources.append({
                    "name": p.name,
                    "path": str(p),
                    "size_mb": round(p.stat().st_size / (1024 * 1024), 1),
                })
            elif p.is_dir():
                sources.append({
                    "name": f"[Manga Folder] {p.name}",
                    "path": str(p),
                    "size_mb": 0.0,
                })

    return {"videos": videos, "sources": sources, "bgm": list_bgm_tracks()}


class ControlCenterHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, file_path: Path, content_type: str) -> None:
        if not file_path.exists() or not file_path.is_file():
            self.send_response(404)
            self.end_headers()
            return
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html"}:
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/logo.png":
            self._send_file(LOGO_PATH, "image/png")
            return

        if path == "/latest.mp4":
            manifest = _get_latest_manifest()
            mp4 = Path(manifest["video_path"]) if manifest and manifest.get("video_path") else None
            if mp4 and mp4.exists():
                self._send_file(mp4, "video/mp4")
            else:
                self.send_response(404)
                self.end_headers()
            return

        if path.startswith("/video/"):
            filename = urllib.parse.unquote(path[len("/video/"):])
            safe_path = (OUTPUT_DIR / Path(filename).name).resolve()
            if safe_path.parent == OUTPUT_DIR.resolve():
                self._send_file(safe_path, "video/mp4")
            else:
                self.send_response(403)
                self.end_headers()
            return

        if path == "/api/status":
            with JOB_LOCK:
                job = dict(CURRENT_JOB)
            self._send_json(200, {"env": _get_env_status(), "job": job, "latest": _get_latest_manifest()})
            return

        if path == "/api/videos":
            self._send_json(200, _list_media())
            return

        if path == "/api/storyboard":
            if STORYBOARD_PATH.exists():
                self._send_json(200, json.loads(STORYBOARD_PATH.read_text(encoding="utf-8")))
            else:
                self._send_json(404, {"error": "No storyboard generated yet"})
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "Invalid JSON payload"})
            return

        if self.path == "/api/env":
            _update_dotenv({str(k): str(v) for k, v in body.items()})
            self._send_json(200, {"ok": True, "env": _get_env_status()})
            return

        if self.path == "/api/storyboard":
            STORYBOARD_PATH.parent.mkdir(parents=True, exist_ok=True)
            STORYBOARD_PATH.write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")
            self._send_json(200, {"ok": True})
            return

        if self.path != "/api/run":
            self.send_response(404)
            self.end_headers()
            return

        action = str(body.get("action", "")).strip()
        if action == "open_folder":
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(OUTPUT_DIR))
            self._send_json(200, {"ok": True})
            return

        selected_video = str(body.get("selected_video") or "").strip()
        selected_path = (OUTPUT_DIR / Path(selected_video).name).resolve() if selected_video else None

        if action == "delete":
            if not selected_path or selected_path.parent != OUTPUT_DIR.resolve() or not selected_path.exists():
                self._send_json(404, {"error": "Selected video not found"})
                return
            for p in (
                selected_path,
                selected_path.with_suffix(".json"),
                OUTPUT_DIR / f"{selected_path.stem}_thumb.jpg",
            ):
                if p.exists():
                    p.unlink()
            self._send_json(200, {"ok": True})
            return

        with JOB_LOCK:
            if CURRENT_JOB["running"]:
                self._send_json(409, {"error": "A job is already running"})
                return

        py = sys.executable

        if action in {"render", "storyboard"}:
            topic = str(body.get("topic") or "Asta Nobody to Everything Motivation in Hindi").strip()
            style = str(body.get("style") or "dark-anime-motivation").strip()
            mode = str(body.get("mode") or "ai-recreate").strip()
            source_video = str(body.get("source_video") or "").strip()
            source_url = str(body.get("source_url") or "").strip()
            audio_mode = str(body.get("audio_mode") or "hindi-tts").strip()
            bgm = str(body.get("bgm") or "auto").strip()
            mirror = bool(body.get("mirror", False))

            if mode in {"remix-transform", "manga-to-short"} and not (source_url or source_video):
                self._send_json(400, {"error": "Paste a URL or select a source file / manga folder in RAW footage/ first."})
                return

            cmd = [
                py,
                str(REPO_ROOT / "transformer_agent.py"),
                "--topic",
                topic,
                "--style",
                style,
                "--mode",
                mode,
                "--audio-mode",
                audio_mode,
                "--bgm",
                bgm,
            ]
            if mode == "remix-transform":
                if source_url:
                    cmd.extend(["--url", source_url])
                elif source_video:
                    cmd.extend(["--input", source_video])
                if mirror:
                    cmd.append("--mirror")
            elif mode == "manga-to-short" and source_video:
                cmd.extend(["--input", source_video])
            if action == "storyboard":
                cmd.append("--storyboard-only")
            _start_job(action, cmd)
        elif action == "export_storyboard":
            if not STORYBOARD_PATH.exists():
                self._send_json(400, {"error": "Generate a storyboard first."})
                return
            _start_job("export_storyboard", [py, str(REPO_ROOT / "transformer_agent.py"), "--storyboard", str(STORYBOARD_PATH)])
        elif action == "analyze_style":
            _start_job("analyze_style", [py, str(REPO_ROOT / "style_analyzer.py")])
        elif action == "drive":
            cmd = [py, str(REPO_ROOT / "drive_uploader.py")]
            if selected_path and selected_path.exists():
                cmd.extend(["--video", str(selected_path)])
            _start_job("drive", cmd)
        elif action == "youtube":
            latest = _get_latest_manifest()
            qc_score = float(((latest or {}).get("qc") or {}).get("overall_score", 10.0))
            if qc_score < 7.0 and not bool(body.get("force_upload", False)):
                self._send_json(400, {"error": f"Blocked: 3-Stage QC score is {qc_score}/10 (< 7). Confirm override to upload."})
                return
            cmd = [py, str(REPO_ROOT / "youtube_uploader.py"), "--privacy", "private"]
            if selected_path and selected_path.exists():
                cmd.extend(["--video", str(selected_path)])
            _start_job("youtube", cmd)
        elif action == "oauth":
            _start_job("oauth", [py, str(REPO_ROOT / "setup_oauth.py")])
        else:
            self._send_json(400, {"error": f"Unknown action: {action}"})
            return

        self._send_json(200, {"ok": True, "action": action})


def open_app_window(url: str) -> None:
    """Open Control Center in a chromeless app window if Edge/Chrome is present, else default browser."""
    for browser in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ):
        if Path(browser).exists():
            subprocess.Popen([browser, f"--app={url}"])
            return
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="ZeroManaHQ Apple Control Center")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()

    url = f"http://127.0.0.1:{args.port}/"
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", args.port), ControlCenterHandler) as httpd:
        print(f"ZeroManaHQ Control Center running at {url}")
        if args.open:
            threading.Timer(0.4, open_app_window, args=(url,)).start()
        httpd.serve_forever()


if __name__ == "__main__":
    main()
