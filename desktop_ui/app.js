const STATE = {
  bootstrap: null,
  channel: null,
  trends: null,
  selectedExport: null,
  contentTab: "exports",
  selectedClip: 0,
  playheadSec: 0,
  safeZoneOpen: false,
  filterPreset: "studio",
  captionStyle: "crimson-impact",
  customVoiceoverPath: "",
  videoLocked: false,
  textHidden: false,
  bgmMuted: false,
  brandKit: {
    handle: "@ZEROMANAHQ",
    accent_color: "#ff2d38",
    watermark_opacity: 0.82,
    watermark_position: "top-right",
  },
  bgmAnalysis: { name: "auto", duration: 30, bpm: 120, beats: [0, 2.4, 4.8, 7.2, 9.6, 12.0], waveform: [] },
  presets: null,
  recorder: null,
  recChunks: [],
  isRecording: false,
  seoPack: null,
  thumbs: { A: null, B: null },
  lastThumbPath: "",
  coach: null,
  copilot: null,
  studioVideos: [],
  livePrivacyFilter: "all",
  selectedLiveVideoId: "",
  comments: [],
  commentDrafts: {},
  playlists: [],
  analytics: null,
  undoStack: [],
  redoStack: [],
  segments: [
    { start_sec: 0, duration_sec: 3.4, speed: 1.0, transition: "", screen_text: "WAIT FOR THE TRUTH", voice_hindi: "सबने सोचा था ये एक आम लड़ाई है, लेकिन असली राज़ कुछ और था।", image_prompt: "Dark manga warrior with crimson eyes" },
    { start_sec: 3.4, duration_sec: 3.4, speed: 1.0, transition: "", screen_text: "NOBODY NOTICED THIS", voice_hindi: "ज़्यादातर लोगों ने इस सीन के पीछे का सबसे बड़ा सबूत मिस कर दिया।", image_prompt: "Close-up intense anime eyes" },
    { start_sec: 6.8, duration_sec: 3.4, speed: 1.0, transition: "", screen_text: "ZERO MANA POWER", voice_hindi: "बिना किसी ताकत के उसने वो कर दिखाया जो कोई सोच भी नहीं सकता था।", image_prompt: "Black greatsword with red lightning" },
    { start_sec: 10.2, duration_sec: 3.4, speed: 1.0, transition: "", screen_text: "THAT IS WHY", voice_hindi: "हार मानने से पहले ये बात याद रखना—और यही वजह है कि", image_prompt: "Epic anime silhouette rising in red aura" },
  ],
  jobTimer: null,
};

const TITLES = {
  dashboard: "Studio overview",
  editor: "Create studio",
  content: "Publish & manage",
  trends: "Research & discovery",
};

function escHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function escJs(val) {
  return String(val ?? "")
    .replace(/\\/g, "\\\\")
    .replace(/'/g, "\\'")
    .replace(/\r?\n/g, " ");
}

function fmtSec(sec) {
  const s = Math.max(0, Number(sec || 0));
  const m = Math.floor(s / 60);
  const rem = (s % 60).toFixed(1).padStart(4, "0");
  return `${String(m).padStart(2, "0")}:${rem}`;
}

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3200);
}

async function api(url, opts = {}) {
  const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
  return data;
}

function switchView(name) {
  document.querySelectorAll(".nav-btn[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  const pt = document.getElementById("page-title");
  if (pt) pt.textContent = TITLES[name] || "ZeroManaHQ Studio";
  STATE.loadedViews = STATE.loadedViews || {};
  if ((name === "dashboard" || name === "content") && !STATE.loadedViews.channel) {
    STATE.loadedViews.channel = true;
    loadChannel(false);
    loadGrowthCoach(false);
    loadStudioAnalytics(false);
  }
  if (name === "trends" && !STATE.loadedViews.trends) {
    STATE.loadedViews.trends = true;
    loadTrends(false);
  }
}

function switchToolTab(name) {
  document.querySelectorAll(".tool-tab").forEach((b) => b.classList.toggle("active", b.dataset.tool === name));
  document.querySelectorAll(".tool-panel").forEach((p) => p.classList.toggle("active", p.id === `tool-panel-${name}`));
}

function switchRailTab(name) {
  document.querySelectorAll(".rail-tab").forEach((b) => b.classList.toggle("active", b.dataset.rail === name));
  document.querySelectorAll(".rail-panel").forEach((p) => p.classList.toggle("active", p.id === `rail-panel-${name}`));
}

document.querySelectorAll(".nav-btn[data-view]").forEach((b) => {
  b.addEventListener("click", () => switchView(b.dataset.view));
});

async function refreshBootstrap() {
  const data = await api("/api/bootstrap");
  STATE.bootstrap = data;
  STATE.presets = data.presets || null;
  renderPresetControls();
  renderEnvPills(data.env);
  renderHardwareStrip(data.system, data.cache);
  populateProjectsDropdown(data.projects || []);
  if (data.copilot) renderCopilot(data.copilot);
  populateSourcesAndBgm(data.sources, data.bgm);
  renderMediaBin(data.sources, data.bgm);
  if (data.brand_kit) loadBrandKitIntoUI(data.brand_kit);
  renderDashboardLatest(data.exports);
  renderContentViews();
  if (data.custom_voiceover?.exists) {
    STATE.customVoiceoverPath = data.custom_voiceover.path;
    document.getElementById("vo-player").src = data.custom_voiceover.url;
    document.getElementById("vo-status").textContent = "Custom voiceover ready";
  }
  if (data.storyboard?.segments?.length) loadStudyIntoEditor(data.storyboard, false);
  if (data.open_file) {
    switchView("editor");
    const sel = document.getElementById("ed-source");
    for (const opt of sel.options) {
      if (opt.value === data.open_file) { sel.value = data.open_file; onSourcePick(); break; }
    }
  }
  if (data.job?.running) startJobPolling();
  loadBgmAnalysis();
  onConfigChange();
}

function renderPresetControls() {
  const p = STATE.presets || {
    filters: {
      studio: { label: "Studio Punch", contrast: 1.08, saturation: 1.14, brightness: 0.015, vignette: true },
      crimson: { label: "Crimson Dark", contrast: 1.18, saturation: 1.22, brightness: -0.02, vignette: true },
      noir: { label: "Manga Noir", contrast: 1.26, saturation: 0.0, brightness: 0.0, vignette: true },
      cyber: { label: "Neon Cyber", contrast: 1.14, saturation: 1.32, brightness: 0.01, vignette: true },
      warm: { label: "Golden Warm", contrast: 1.06, saturation: 1.18, brightness: 0.02, vignette: false },
      raw: { label: "Natural", contrast: 1.0, saturation: 1.0, brightness: 0.0, vignette: false },
    },
    effects: [
      { id: "none", label: "None" },
      { id: "cinema-slit", label: "Cinema Slit" },
      { id: "pulse-zoom", label: "Beat Zoom Punch" },
      { id: "glitch", label: "RGB Glitch" },
      { id: "film-grain", label: "Anime Grain" },
      { id: "dream-glow", label: "Crisp Glow" },
    ],
    transitions: [
      { id: "none", label: "Hard Cut" },
      { id: "fade", label: "Fade" },
      { id: "fadeblack", label: "Dip Black" },
      { id: "wipeleft", label: "Wipe Left" },
      { id: "wiperight", label: "Wipe Right" },
      { id: "slideleft", label: "Slide Left" },
      { id: "slideright", label: "Slide Right" },
      { id: "zoomin", label: "Zoom In" },
      { id: "dissolve", label: "Dissolve" },
      { id: "pixelize", label: "Pixelize" },
      { id: "radial", label: "Radial" },
      { id: "circleopen", label: "Circle Open" },
      { id: "smoothleft", label: "Smooth Wipe" },
      { id: "diagtl", label: "Diagonal" },
    ],
    captions: {
      "crimson-impact": { label: "Crimson Impact" },
      "yt-clean": { label: "YT Clean Pill" },
      "neon-cyan": { label: "Neon Cyan Pop" },
      "gold-anime": { label: "Gold Anime Sub" },
      "minimal-white": { label: "Minimal Bold" },
    },
    stickers: {
      none: { label: "None" },
      subscribe: { label: "Subscribe CTA" },
      "part-1": { label: "Part 1 Tag" },
      "new-drop": { label: "New Episode" },
      "100-original": { label: "Original Mix" },
    },
  };

  document.getElementById("filter-chips").innerHTML = Object.entries(p.filters)
    .map(([id, cfg]) => `<button class="chip ${STATE.filterPreset === id ? "active" : ""}" onclick="selectFilterPreset('${id}')">${escHtml(cfg.label)}</button>`)
    .join("");

  document.getElementById("caption-chips").innerHTML = Object.entries(p.captions)
    .map(([id, cfg]) => `<button class="chip ${STATE.captionStyle === id ? "active" : ""}" onclick="selectCaptionStyle('${id}')">${escHtml(cfg.label)}</button>`)
    .join("");

  const effSel = document.getElementById("ed-effect");
  const curEff = effSel.value || "none";
  effSel.innerHTML = p.effects.map((e) => `<option value="${escHtml(e.id)}">${escHtml(e.label)}</option>`).join("");
  effSel.value = curEff;

  const txOpts = p.transitions.map((t) => `<option value="${escHtml(t.id)}">${escHtml(t.label)}</option>`).join("");
  const edTx = document.getElementById("ed-transition");
  const curTx = edTx.value || "none";
  edTx.innerHTML = txOpts;
  edTx.value = curTx;

  document.getElementById("clip-transition").innerHTML = `<option value="">(Use Project Default)</option>` + txOpts;

  const stSel = document.getElementById("ed-sticker");
  const curSt = stSel.value || "none";
  stSel.innerHTML = Object.entries(p.stickers).map(([id, cfg]) => `<option value="${escHtml(id)}">${escHtml(cfg.label)}</option>`).join("");
  stSel.value = curSt;
}

function renderEnvPills(env) {
  const map = [
    ["GEMINI_API_KEY", "Gemini"],
    ["CF_AI", "Flux AI"],
    ["GOOGLE_OAUTH", "YT OAuth"],
    ["NVENC", "NVENC"],
  ];
  document.getElementById("env-pills").innerHTML = map
    .map(([k, lbl]) => `<span class="pill ${env[k] ? "ok" : ""}">${env[k] ? "●" : "○"} ${lbl}</span>`)
    .join("");
  if (env.GEMINI_MODEL) document.getElementById("set-model").value = env.GEMINI_MODEL;
  if (env.COOKIES_BROWSER) document.getElementById("set-cookies").value = env.COOKIES_BROWSER;

  const sc = env.OAUTH_SCOPES;
  const scHost = document.getElementById("oauth-scope-pills");
  if (sc && scHost) {
    scHost.innerHTML = [
      ["drive", "Drive Backup"],
      ["upload", "YT Upload"],
      ["studio_manage", "Studio Edit / Comments / Playlists"],
      ["analytics", "YT Analytics v2"],
    ].map(([k, lbl]) => `<span class="pill ${sc[k] ? "ok" : "warn"}">${sc[k] ? "●" : "○"} ${lbl}</span>`).join("");
  }
}

function renderHardwareStrip(sys, cache) {
  const host = document.getElementById("hw-pills");
  if (!host || !sys) return;
  const ramPct = Number(sys.ram_used_pct || 0);
  const gpuShort = String(sys.gpu_name || "CPU").replace("NVIDIA GeForce ", "").replace(" Laptop GPU", "");
  const cacheMb = cache ? `${cache.after_mb ?? cache.before_mb ?? 0}MB cache` : "";
  host.innerHTML = [
    `<span class="pill ok">⚡ ${sys.cpu_threads || 16}T</span>`,
    `<span class="pill ${ramPct > 85 ? "warn" : ""}">RAM ${sys.ram_free_gb || "?"}/${sys.ram_total_gb || "7.7"}GB</span>`,
    `<span class="pill ${sys.cuda_whisper ? "ok" : ""}">🎮 ${escHtml(gpuShort)}${sys.cuda_whisper ? " +CUDA" : ""}</span>`,
    `<span class="pill ${sys.disk_low ? "warn" : "ok"}">💾 ${sys.disk_free_gb || "?"}GB free</span>`,
    cacheMb ? `<span class="pill">${escHtml(cacheMb)}</span>` : "",
  ].join("");
}

function populateProjectsDropdown(projects) {
  const sel = document.getElementById("ed-project");
  if (!sel) return;
  const prev = sel.value;
  sel.innerHTML = `<option value="">— Current Draft —</option>` +
    (projects || []).map((p) => `<option value="${escHtml(p.id)}">${escHtml(p.title)} (${p.aspect_ratio})</option>`).join("");
  if (prev) sel.value = prev;
}

async function onProjectPick() {
  const id = document.getElementById("ed-project").value;
  if (!id) return;
  try {
    const res = await api("/api/projects/load", { method: "POST", body: JSON.stringify({ project_id: id }) });
    loadStudyIntoEditor(res.storyboard, true);
    toast(`Loaded project: ${res.storyboard.topic || id}`);
  } catch (err) {
    toast(err.message);
  }
}

async function saveProjectAs() {
  const payload = collectProjectPayload();
  const selId = document.getElementById("ed-project").value;
  const typed = prompt("Save project name:", payload.topic || selId || "Anime Short");
  if (!typed) return;
  payload.topic = typed.trim();
  document.getElementById("ed-topic").value = payload.topic;
  try {
    const res = await api("/api/projects/save", {
      method: "POST",
      body: JSON.stringify({ project_id: payload.topic, storyboard: payload }),
    });
    populateProjectsDropdown(res.projects || []);
    document.getElementById("ed-project").value = res.id;
    toast(`Saved project '${res.id}'`);
  } catch (err) {
    toast(err.message);
  }
}

async function deleteSelectedProject() {
  const id = document.getElementById("ed-project").value;
  if (!id) return toast("Select a saved project to delete.");
  try {
    const res = await api("/api/projects/delete", { method: "POST", body: JSON.stringify({ project_id: id }) });
    populateProjectsDropdown(res.projects || []);
    document.getElementById("ed-project").value = "";
    toast("Project deleted");
  } catch (err) {
    toast(err.message);
  }
}

async function cleanDiskCache() {
  try {
    const res = await api("/api/cache/clean", { method: "POST" });
    renderHardwareStrip(res.system, res);
    toast(`Cache pruned: freed ${res.freed_mb} MB (${res.disk_free_gb} GB free)`);
  } catch (err) {
    toast(err.message);
  }
}

async function cancelActiveJob() {
  try {
    const res = await api("/api/job/cancel", { method: "POST" });
    toast(res.ok ? "Stopping active job..." : (res.detail || "No running job"));
  } catch (err) {
    toast(err.message);
  }
}

function populateSourcesAndBgm(sources, bgm) {
  const srcSel = document.getElementById("ed-source");
  const prevSrc = srcSel.value;
  srcSel.innerHTML = `<option value="">— Local RAW / Downloaded —</option>` +
    sources.map((s) => `<option value="${escHtml(s.path)}" data-preview="${escHtml(s.preview_url)}" data-needs-proxy="${s.needs_proxy ? "1" : "0"}">${escHtml(s.name)} (${s.size_mb} MB)</option>`).join("");
  if (prevSrc) srcSel.value = prevSrc;

  const bgmSel = document.getElementById("ed-bgm");
  const prevBgm = bgmSel.value || "auto";
  bgmSel.innerHTML = `<option value="auto">Auto Ducking</option><option value="none">None</option>` +
    bgm.map((t) => `<option value="${escHtml(t.name)}">${escHtml(t.name)}</option>`).join("");
  bgmSel.value = prevBgm;
}

// ---------------------------------------------------------------------------
// Clipchamp Left Asset Rail: Media Bin, Auto Compose, Brand Kit, & Presets
// ---------------------------------------------------------------------------

function renderMediaBin(sources, bgm) {
  const bin = document.getElementById("media-bin-list");
  if (!bin) return;
  const itemsHtml = (sources || []).map((s) => `
    <div class="media-item">
      <div class="media-item-title">${escHtml(s.filename || s.name)}</div>
      <div class="media-item-meta">
        <span>${escHtml(s.source_group || "media")} · ${s.size_mb} MB</span>
        <button class="btn sm blue" onclick="pickMediaFromBin('${escHtml(escJs(s.path))}')">Use</button>
      </div>
    </div>
  `).join("");
  const bgmHtml = (bgm || []).map((b) => `
    <div class="media-item">
      <div class="media-item-title">🎵 ${escHtml(b.name)}</div>
      <div class="media-item-meta">
        <span>BGM Track</span>
        <button class="btn sm" onclick="document.getElementById('ed-bgm').value='${escHtml(escJs(b.name))}'; loadBgmAnalysis(); toast('BGM set to ${escHtml(escJs(b.name))}');">Set BGM</button>
      </div>
    </div>
  `).join("");
  bin.innerHTML = itemsHtml + bgmHtml || `<div class="muted">Import videos or audio above.</div>`;
}

function pickMediaFromBin(pathStr) {
  const sel = document.getElementById("ed-source");
  sel.value = pathStr;
  onSourcePick();
  toast("Loaded media into stage");
}

async function openNativeMediaPicker() {
  if (window.pywebview?.api?.pick_media_file) {
    try {
      const res = await window.pywebview.api.pick_media_file();
      if (res?.ok) {
        await refreshBootstrap();
        if (/\.(mp3|wav|m4a|ogg)$/i.test(res.name)) {
          document.getElementById("ed-bgm").value = res.name;
          loadBgmAnalysis();
        } else {
          pickMediaFromBin(res.path);
        }
        toast(`Imported ${res.name}`);
      } else if (res?.detail) {
        toast(res.detail);
      }
      return;
    } catch (_) {}
  }
  const inp = document.getElementById("media-file-input");
  if (inp) inp.click();
}

function importLocalMedia(file) {
  if (!file) return;
  const isAudio = /\.(mp3|wav|m4a|ogg)$/i.test(file.name);
  const target = isAudio ? "bgm" : "raw";
  const reader = new FileReader();
  reader.onloadend = async () => {
    try {
      const res = await api("/api/media/import", {
        method: "POST",
        body: JSON.stringify({ filename: file.name, data_b64: reader.result, target }),
      });
      await refreshBootstrap();
      if (target === "raw") pickMediaFromBin(res.path);
      else {
        document.getElementById("ed-bgm").value = res.name;
        loadBgmAnalysis();
      }
      toast(`Imported ${res.name} into ${target === "bgm" ? "BGM library" : "RAW footage"}`);
    } catch (err) {
      toast(err.message);
    }
  };
  reader.readAsDataURL(file);
}

function loadBrandKitIntoUI(bk) {
  STATE.brandKit = { ...STATE.brandKit, ...bk };
  document.getElementById("bk-handle").value = STATE.brandKit.handle || "@ZEROMANAHQ";
  document.getElementById("bk-pos").value = STATE.brandKit.watermark_position || "top-right";
  const alpha = Number(STATE.brandKit.watermark_opacity ?? 0.82);
  document.getElementById("bk-alpha").value = alpha;
  document.getElementById("lbl-bk-alpha").textContent = `${Math.round(alpha * 100)}%`;
  if (STATE.brandKit.accent_color) document.getElementById("bk-color").value = STATE.brandKit.accent_color;
  applyBrandKitPreview();
}

function applyBrandKitPreview() {
  const wm = document.getElementById("wm-preview");
  if (!wm) return;
  const pos = document.getElementById("bk-pos").value;
  const alpha = parseFloat(document.getElementById("bk-alpha").value ?? "0.82");
  if (pos === "none" || alpha <= 0.02) {
    wm.style.display = "none";
    return;
  }
  wm.style.display = "block";
  wm.style.opacity = String(alpha);
  wm.style.top = pos.startsWith("top") ? "8px" : "auto";
  wm.style.bottom = pos.startsWith("bottom") ? "34px" : "auto";
  wm.style.left = pos.endsWith("left") ? "8px" : "auto";
  wm.style.right = pos.endsWith("right") ? "8px" : "auto";
}

async function saveBrandKit() {
  try {
    const payload = {
      handle: document.getElementById("bk-handle").value.trim() || "@ZEROMANAHQ",
      watermark_position: document.getElementById("bk-pos").value,
      watermark_opacity: parseFloat(document.getElementById("bk-alpha").value || "0.82"),
      accent_color: document.getElementById("bk-color").value,
    };
    const res = await api("/api/brand-kit", { method: "POST", body: JSON.stringify(payload) });
    STATE.brandKit = res.brand_kit;
    toast("Brand Kit saved & applied to future exports!");
  } catch (err) {
    toast(err.message);
  }
}

async function runAutoCompose() {
  const url = document.getElementById("ed-url").value.trim();
  const input_path = document.getElementById("ed-source").value.trim();
  const vibe = document.getElementById("ac-vibe").value;
  const topic = document.getElementById("ed-topic").value.trim();
  try {
    await api("/api/auto-compose", {
      method: "POST",
      body: JSON.stringify({
        url,
        input_path,
        vibe,
        topic,
        bgm: document.getElementById("ed-bgm").value,
      }),
    });
    document.getElementById("console-drawer").open = true;
    toast("Auto Compose building beat-synced timeline...");
    startJobPolling();
  } catch (err) {
    toast(err.message);
  }
}

function applyQuickTemplate(kind) {
  if (kind === "amv") {
    document.getElementById("ed-mode").value = "remix-transform";
    document.getElementById("ed-aspect").value = "9:16";
    document.getElementById("ed-effect").value = "pulse-zoom";
    document.getElementById("ed-transition").value = "wipeleft";
    document.getElementById("ed-tdur").value = "0.18";
    STATE.segments.forEach((s, i) => {
      s.duration_sec = 1.8;
      s.lock_duration = true;
      s.speed = i === 0 ? 1.25 : 1.0;
    });
    selectFilterPreset("crimson");
    selectCaptionStyle("crimson-impact");
    onAspectChange();
    toast("Applied 17s Beat-Drop AMV template");
  } else if (kind === "motivation") {
    document.getElementById("ed-mode").value = "ai-recreate";
    document.getElementById("ed-aspect").value = "9:16";
    document.getElementById("ed-effect").value = "cinema-slit";
    document.getElementById("ed-transition").value = "fade";
    STATE.segments.forEach((s) => { s.duration_sec = 3.2; s.speed = 1.0; });
    selectFilterPreset("studio");
    selectCaptionStyle("crimson-impact");
    onAspectChange();
    toast("Applied 45s Motivation Loop template");
  } else if (kind === "recap") {
    document.getElementById("ed-mode").value = "longform-recap";
    document.getElementById("ed-aspect").value = "16:9";
    document.getElementById("ed-effect").value = "none";
    document.getElementById("ed-transition").value = "dissolve";
    STATE.segments.forEach((s) => { s.duration_sec = 3.2; s.speed = 1.0; });
    selectFilterPreset("warm");
    selectCaptionStyle("gold-anime");
    onAspectChange();
    toast("Applied 16:9 Hindi Breakdown template");
  }
  selectClip(0, false);
}

// ---------------------------------------------------------------------------
// Dashboard & Navigation Helpers
// ---------------------------------------------------------------------------

function renderDashboardLatest(exportsList) {
  const box = document.getElementById("dash-latest-box");
  if (!exportsList.length) {
    box.innerHTML = `<div class="muted">No exports yet. Click <strong>+ Create</strong> to make your first Short or 16:9 Recap.</div>`;
    return;
  }
  const top = exportsList[0];
  const qc = top.qc?.overall_score ?? "—";
  box.innerHTML = `
    ${top.thumb_url ? `<img src="${escHtml(top.thumb_url)}" alt="" />` : ""}
    <div style="font-weight:650">${escHtml(top.title)}</div>
    <div class="muted">${escHtml(top.mode)} · ${escHtml(top.aspect_ratio || "9:16")} · ${top.size_mb} MB · QC ${qc}/10 · Copyright ${top.safety.safety_score}/100 (${escHtml(top.safety.grade)})</div>
    <div class="btn-group">
      <button class="btn primary sm" onclick="STATE.selectedExport='${escHtml(escJs(top.name))}'; switchView('content'); selectExport('${escHtml(escJs(top.name))}')">Inspect &amp; Publish</button>
      <button class="btn sm" onclick="previewLatest(); switchView('editor')">Open in Editor</button>
    </div>
  `;
}

async function loadChannel(refresh = false) {
  try {
    const ch = await api(`/api/channel?refresh=${refresh}`);
    STATE.channel = ch;
    document.getElementById("sb-channel-sub").textContent = `${ch.subscribers.toLocaleString()} subscribers · Studio`;
    document.getElementById("kpi-subs").textContent = ch.subscribers.toLocaleString();
    document.getElementById("kpi-views").textContent = ch.total_views.toLocaleString();
    document.getElementById("kpi-top").textContent = ch.top_views.toLocaleString();

    const maxV = Math.max(1, ...ch.franchise_breakdown.map((f) => f.views));
    document.getElementById("franchise-bars").innerHTML = ch.franchise_breakdown.slice(0, 4).map((f) => `
      <div class="bar-row">
        <span>${escHtml(f.franchise)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round((f.views / maxV) * 100)}%"></div></div>
        <span>${f.views.toLocaleString()}</span>
      </div>
    `).join("");

    document.getElementById("dash-insights").innerHTML = ch.insights.slice(0, 3).map((i) => `<li>${escHtml(i)}</li>`).join("");
    renderContentViews();
  } catch (err) {
    toast(`Channel sync failed: ${err.message}`);
  }
}

function quickLaunch(mode) {
  switchView("editor");
  document.getElementById("ed-mode").value = mode;
  onModeChange();
}

function onModeChange() {
  const mode = document.getElementById("ed-mode").value;
  document.getElementById("ed-aspect").value = mode === "longform-recap" ? "16:9" : "9:16";
  onAspectChange();
  onConfigChange();
}

function onAspectChange() {
  const aspect = document.getElementById("ed-aspect").value;
  const mon = document.getElementById("ed-monitor");
  mon.className = `monitor ratio-${aspect.replace(":", "-")}`;
  onConfigChange();
}

function sendToEditor(url, topic, mode = "remix-transform") {
  switchView("editor");
  document.getElementById("ed-mode").value = mode;
  if (url) document.getElementById("ed-url").value = url;
  if (topic) document.getElementById("ed-topic").value = topic;
  onModeChange();
  toast("Loaded into Create & Edit");
}

async function onSourcePick() {
  const sel = document.getElementById("ed-source");
  const opt = sel.options[sel.selectedIndex];
  const url = opt?.dataset?.preview;
  const needsProxy = opt?.dataset?.needsProxy === "1";
  const player = document.getElementById("ed-player");
  if (url) {
    player.src = url;
    player.load();
    return;
  }
  if (needsProxy && sel.value) {
    toast("Building fast GPU 640p preview proxy for MKV...");
    try {
      const res = await api("/api/media/proxy", {
        method: "POST",
        body: JSON.stringify({ input_path: sel.value, max_seconds: 240 }),
      });
      if (opt) opt.dataset.preview = res.proxy_url;
      player.src = res.proxy_url;
      player.load();
      toast(res.cached ? "Loaded cached MKV proxy" : "MKV preview proxy ready!");
    } catch (err) {
      toast(`Proxy error: ${err.message}`);
    }
  }
}

async function loadGrowthCoach(refresh = false) {
  try {
    const coach = await api(`/api/studio/coach?refresh=${refresh}`);
    STATE.coach = coach;
    const scoreEl = document.getElementById("coach-score");
    if (scoreEl) scoreEl.textContent = `Health ${coach.health_score || 76}/100`;
    const oppEl = document.getElementById("coach-opportunity");
    if (oppEl) oppEl.textContent = coach.top_opportunity || "";
    const fixesEl = document.getElementById("coach-fixes");
    if (fixesEl) {
      fixesEl.innerHTML = (coach.retention_fixes || []).map((x) => `<li>${escHtml(x)}</li>`).join("");
    }
    const ideasEl = document.getElementById("coach-ideas");
    if (ideasEl) {
      ideasEl.innerHTML = (coach.next_videos || []).map((v, idx) => `
        <button class="action-tile sm-tile" onclick="applyCoachIdea(${idx})">
          <strong>${escHtml(v.topic)}</strong>
          <span>${escHtml(v.mode)} · "${escHtml(v.hook)}"</span>
          <span style="color:var(--blue)">${escHtml(v.why)}</span>
        </button>
      `).join("");
    }
  } catch (err) {
    const oppEl = document.getElementById("coach-opportunity");
    if (oppEl) oppEl.textContent = `Coach unavailable: ${err.message}`;
  }
}

function applyCoachIdea(idx) {
  const v = (STATE.coach?.next_videos || [])[idx];
  if (!v) return;
  sendToEditor("", v.topic, v.mode || "remix-transform");
  if (STATE.segments.length && v.hook) {
    STATE.segments[0].screen_text = String(v.hook).toUpperCase().slice(0, 42);
    selectClip(0, false);
  }
}

function previewLatest() {
  const list = STATE.bootstrap?.exports || [];
  if (list.length) {
    const player = document.getElementById("ed-player");
    player.src = list[0].video_url;
    player.load();
  }
}

// ---------------------------------------------------------------------------
// Preview Transport, Safe-Zone, & Live Filters
// ---------------------------------------------------------------------------

function toggleSafeZone() {
  STATE.safeZoneOpen = !STATE.safeZoneOpen;
  document.getElementById("safe-zone-overlay").classList.toggle("open", STATE.safeZoneOpen);
  document.getElementById("btn-safe-zone").classList.toggle("active", STATE.safeZoneOpen);
}

function togglePlay() {
  const p = document.getElementById("ed-player");
  if (!p.src) return toast("Select a source or render a preview first.");
  if (p.paused) p.play().catch(() => {});
  else p.pause();
}

function stepClip(dir) {
  const next = Math.max(0, Math.min(STATE.segments.length - 1, STATE.selectedClip + dir));
  selectClip(next, true);
}

function usePlayerTimeAsCut() {
  const p = document.getElementById("ed-player");
  const t = Number((p.currentTime || 0).toFixed(2));
  updateSelectedClip("start_sec", t);
  document.getElementById("clip-start").value = t;
  toast(`Clip #${STATE.selectedClip + 1} cut start set to ${t}s`);
}

function selectFilterPreset(id) {
  STATE.filterPreset = id;
  const preset = STATE.presets?.filters?.[id];
  if (preset) {
    document.getElementById("adj-bright").value = preset.brightness;
    document.getElementById("adj-contrast").value = preset.contrast;
    document.getElementById("adj-sat").value = preset.saturation;
    document.getElementById("adj-vignette").checked = Boolean(preset.vignette);
  }
  renderPresetControls();
  onAdjustSlide();
  onConfigChange();
}

function resetAdjustments() { selectFilterPreset("studio"); }

function onAdjustSlide() {
  const b = parseFloat(document.getElementById("adj-bright").value || 0);
  const c = parseFloat(document.getElementById("adj-contrast").value || 1);
  const s = parseFloat(document.getElementById("adj-sat").value || 1);
  document.getElementById("lbl-bright").textContent = b.toFixed(2);
  document.getElementById("lbl-contrast").textContent = c.toFixed(2);
  document.getElementById("lbl-sat").textContent = s.toFixed(2);
  applyLivePreviewStyles();
}

function selectCaptionStyle(id) {
  STATE.captionStyle = id;
  renderPresetControls();
  applyLivePreviewStyles();
}

function applyLivePreviewStyles() {
  const player = document.getElementById("ed-player");
  const b = parseFloat(document.getElementById("adj-bright").value || 0);
  const c = parseFloat(document.getElementById("adj-contrast").value || 1);
  const s = parseFloat(document.getElementById("adj-sat").value || 1);
  const mirror = document.getElementById("ed-mirror").checked;
  const clip = STATE.segments[STATE.selectedClip] || {};
  const spd = Math.max(0.5, Math.min(2.0, parseFloat(clip.speed || 1)));

  let extra = "";
  if (STATE.filterPreset === "crimson") extra = " sepia(0.10)";
  else if (STATE.filterPreset === "cyber") extra = " hue-rotate(-8deg)";
  else if (STATE.filterPreset === "warm") extra = " sepia(0.16)";
  player.style.filter = `contrast(${c}) saturate(${s}) brightness(${1 + b})${extra}`;
  player.style.transform = mirror ? "scaleX(-1)" : "none";
  try { player.playbackRate = spd; } catch (_) {}

  const capEl = document.getElementById("live-caption-preview");
  capEl.style.display = STATE.textHidden ? "none" : "block";
  let pos = document.getElementById("ed-cap-pos").value;
  if (pos === "auto") pos = STATE.captionStyle === "crimson-impact" ? "center" : "bottom";
  capEl.className = `live-caption pos-${pos} style-${STATE.captionStyle}`;
  capEl.style.fontSize = "";
  const fscale = parseFloat(document.getElementById("ed-fscale").value || 1);
  if (Math.abs(fscale - 1.0) > 0.02) {
    const comp = parseFloat(getComputedStyle(capEl).fontSize || "16");
    capEl.style.fontSize = `${Math.round(comp * fscale)}px`;
  }
  capEl.textContent = (clip.screen_text || "ZEROMANAHQ").toUpperCase();

  const stId = document.getElementById("ed-sticker").value;
  const stEl = document.getElementById("sticker-preview");
  const stCfg = STATE.presets?.stickers?.[stId];
  if (stCfg && stCfg.text) {
    stEl.style.display = "block";
    stEl.textContent = stCfg.text;
  } else {
    stEl.style.display = "none";
  }
  applyBrandKitPreview();
}

// ---------------------------------------------------------------------------
// Multi-Track Timeline, Track Lock/Mute & Clip Editing
// ---------------------------------------------------------------------------

function toggleTrackLock(track) {
  if (track === "video") {
    STATE.videoLocked = !STATE.videoLocked;
    const btn = document.getElementById("trk-lock-video");
    btn.textContent = STATE.videoLocked ? "🔒" : "🔓";
    btn.classList.toggle("active", STATE.videoLocked);
    document.getElementById("tl-video-lane").classList.toggle("locked", STATE.videoLocked);
  }
}

function toggleTrackMute(track) {
  if (track === "text") {
    STATE.textHidden = !STATE.textHidden;
    const btn = document.getElementById("trk-mute-text");
    btn.classList.toggle("active", STATE.textHidden);
    applyLivePreviewStyles();
  } else if (track === "bgm") {
    STATE.bgmMuted = !STATE.bgmMuted;
    const btn = document.getElementById("trk-mute-bgm");
    btn.textContent = STATE.bgmMuted ? "🔇" : "🔊";
    btn.classList.toggle("active", STATE.bgmMuted);
    document.getElementById("tl-audio-lane").classList.toggle("muted", STATE.bgmMuted);
  }
}

function getSegmentDurations() {
  return STATE.segments.map((s) => Math.max(0.6, Number(s.duration_sec || 3.4)));
}

function pushUndoSnapshot() {
  const snap = JSON.stringify({ segments: STATE.segments, selectedClip: STATE.selectedClip });
  if (STATE.undoStack.length && STATE.undoStack[STATE.undoStack.length - 1] === snap) return;
  STATE.undoStack.push(snap);
  if (STATE.undoStack.length > 30) STATE.undoStack.shift();
  STATE.redoStack = [];
}

function undoTimeline() {
  if (!STATE.undoStack.length) return toast("Nothing to undo");
  STATE.redoStack.push(JSON.stringify({ segments: STATE.segments, selectedClip: STATE.selectedClip }));
  const prev = JSON.parse(STATE.undoStack.pop());
  STATE.segments = prev.segments || STATE.segments;
  selectClip(prev.selectedClip || 0, false);
  toast("Undid edit");
}

function redoTimeline() {
  if (!STATE.redoStack.length) return toast("Nothing to redo");
  STATE.undoStack.push(JSON.stringify({ segments: STATE.segments, selectedClip: STATE.selectedClip }));
  const nxt = JSON.parse(STATE.redoStack.pop());
  STATE.segments = nxt.segments || STATE.segments;
  selectClip(nxt.selectedClip || 0, false);
  toast("Redid edit");
}

function getTotalTimelineDuration() {
  return getSegmentDurations().reduce((a, b) => a + b, 0);
}

function selectClip(idx, jumpPlayer = false) {
  if (!STATE.segments.length) return;
  STATE.selectedClip = Math.max(0, Math.min(STATE.segments.length - 1, idx));
  const seg = STATE.segments[STATE.selectedClip];

  document.getElementById("sel-clip-title").textContent = `Clip #${STATE.selectedClip + 1} Selected`;
  document.getElementById("clip-start").value = Number(seg.start_sec || 0);
  document.getElementById("clip-dur").value = Number(seg.duration_sec || 3.4);
  document.getElementById("clip-transition").value = seg.transition || "";
  document.getElementById("clip-screen-text").value = seg.screen_text || "";
  document.getElementById("clip-voice-text").value = seg.voice_hindi || "";

  const spd = Number(seg.speed || 1);
  document.querySelectorAll("#speed-chips .chip").forEach((c) => {
    c.classList.toggle("active", Math.abs(parseFloat(c.dataset.speed) - spd) < 0.01);
  });

  if (jumpPlayer) {
    const durs = getSegmentDurations();
    const tlOffset = durs.slice(0, STATE.selectedClip).reduce((a, b) => a + b, 0);
    setPlayhead(tlOffset);
    const player = document.getElementById("ed-player");
    if (player.src && Number.isFinite(player.duration)) {
      player.currentTime = Math.min(player.duration, Math.max(0, Number(seg.start_sec || 0)));
    }
  }

  applyLivePreviewStyles();
  renderSegments();
  renderTimeline();
}

function setClipSpeed(speedVal) {
  updateSelectedClip("speed", speedVal);
  selectClip(STATE.selectedClip, false);
}

function updateSelectedClip(key, val, lockDur = false) {
  if (STATE.videoLocked && ["start_sec", "duration_sec", "speed", "transition"].includes(key)) {
    return toast("Video track is locked (unlock 🔒 on timeline to edit)");
  }
  const seg = STATE.segments[STATE.selectedClip];
  if (!seg) return;
  pushUndoSnapshot();
  seg[key] = val;
  if (lockDur) seg.lock_duration = true;
  applyLivePreviewStyles();
  renderSegments();
  renderTimeline();
  onConfigChange();
}

function setPlayhead(sec) {
  const total = Math.max(1, getTotalTimelineDuration());
  STATE.playheadSec = Math.max(0, Math.min(total, sec));
  const pct = (STATE.playheadSec / total) * 100;
  document.getElementById("tl-playhead").style.left = `${pct.toFixed(2)}%`;

  let acc = 0;
  for (let i = 0; i < STATE.segments.length; i++) {
    const d = Math.max(1.2, Number(STATE.segments[i].duration_sec || 3.4));
    if (STATE.playheadSec <= acc + d || i === STATE.segments.length - 1) {
      document.getElementById("live-caption-preview").textContent = (STATE.segments[i].screen_text || "").toUpperCase();
      break;
    }
    acc += d;
  }
}

function scrubTimeline(evt) {
  const rect = evt.currentTarget.getBoundingClientRect();
  const frac = Math.max(0, Math.min(1, (evt.clientX - rect.left) / Math.max(1, rect.width)));
  const total = Math.max(1, getTotalTimelineDuration());
  const targetSec = frac * total;
  setPlayhead(targetSec);

  let acc = 0;
  for (let i = 0; i < STATE.segments.length; i++) {
    const d = Math.max(1.2, Number(STATE.segments[i].duration_sec || 3.4));
    if (targetSec <= acc + d || i === STATE.segments.length - 1) {
      selectClip(i, false);
      const player = document.getElementById("ed-player");
      if (player.src && Number.isFinite(player.duration)) {
        const localOffset = Math.max(0, targetSec - acc);
        player.currentTime = Math.min(player.duration, Number(STATE.segments[i].start_sec || 0) + localOffset);
      }
      break;
    }
    acc += d;
  }
}

function splitClipAtPlayhead() {
  if (STATE.videoLocked) return toast("Unlock Video track before splitting.");
  if (STATE.segments.length >= 12) return toast("Maximum 12 timeline clips reached.");
  const durs = getSegmentDurations();
  let acc = 0;
  let targetIdx = STATE.selectedClip;
  let offsetInClip = durs[targetIdx] / 2;

  for (let i = 0; i < durs.length; i++) {
    if (STATE.playheadSec >= acc && STATE.playheadSec <= acc + durs[i]) {
      targetIdx = i;
      offsetInClip = STATE.playheadSec - acc;
      break;
    }
    acc += durs[i];
  }

  const orig = STATE.segments[targetIdx];
  const fullDur = durs[targetIdx];
  if (fullDur < 1.2) return toast("Clip is too short to split (< 1.2s). Increase duration first.");
  pushUndoSnapshot();
  const minHalf = 0.6;
  const leftDur = Math.max(minHalf, Math.min(fullDur - minHalf, offsetInClip >= minHalf ? offsetInClip : fullDur / 2));
  const rightDur = Math.max(minHalf, Number((fullDur - leftDur).toFixed(2)));

  const words = (orig.screen_text || "PART ONE PART TWO").trim().split(/\s+/);
  const midW = Math.max(1, Math.floor(words.length / 2));
  const leftText = words.slice(0, midW).join(" ");
  const rightText = words.slice(midW).join(" ") || leftText;

  const voWords = (orig.voice_hindi || "").trim().split(/\s+/);
  const midVo = Math.max(1, Math.floor(voWords.length / 2));

  orig.duration_sec = Number(leftDur.toFixed(2));
  orig.lock_duration = true;
  orig.screen_text = leftText;
  if (voWords.length > 3) orig.voice_hindi = voWords.slice(0, midVo).join(" ");

  const newSeg = {
    ...orig,
    start_sec: Number((Number(orig.start_sec || 0) + leftDur).toFixed(2)),
    duration_sec: rightDur,
    lock_duration: true,
    screen_text: rightText,
    voice_hindi: voWords.length > 3 ? voWords.slice(midVo).join(" ") : (orig.voice_hindi || ""),
  };

  STATE.segments.splice(targetIdx + 1, 0, newSeg);
  selectClip(targetIdx + 1, false);
  toast(`Split Clip #${targetIdx + 1} into two beats`);
}

function duplicateSelectedClip() {
  if (STATE.videoLocked) return toast("Unlock Video track first.");
  if (STATE.segments.length >= 12) return toast("Maximum 12 timeline clips reached.");
  pushUndoSnapshot();
  const copy = { ...STATE.segments[STATE.selectedClip] };
  STATE.segments.splice(STATE.selectedClip + 1, 0, copy);
  selectClip(STATE.selectedClip + 1, false);
  toast("Duplicated clip");
}

function moveSelectedClip(dir) {
  if (STATE.videoLocked) return toast("Unlock Video track first.");
  const idx = STATE.selectedClip;
  const target = idx + dir;
  if (target < 0 || target >= STATE.segments.length) return;
  pushUndoSnapshot();
  const [item] = STATE.segments.splice(idx, 1);
  STATE.segments.splice(target, 0, item);
  selectClip(target, false);
}

function renderSegments() {
  document.getElementById("segments-list").innerHTML = STATE.segments.map((s, i) => `
    <div class="seg-item ${i === STATE.selectedClip ? "selected" : ""}" onclick="selectClip(${i}, false)">
      <div class="seg-head">
        <span>Beat #${i + 1} · ${Number(s.duration_sec || 3.4).toFixed(1)}s · ${Number(s.speed || 1)}x</span>
        <input type="text" value="${escHtml(s.screen_text || "")}" placeholder="KINETIC TEXT"
          onclick="event.stopPropagation()"
          oninput="STATE.segments[${i}].screen_text=this.value; if(${i}===STATE.selectedClip) document.getElementById('clip-screen-text').value=this.value; renderTimeline();" style="max-width:210px" />
        <button class="btn danger sm" onclick="event.stopPropagation(); removeSegment(${i})">✕</button>
      </div>
      <div class="seg-body">
        <div>
          <label style="font-size:10px;color:var(--muted)">Cut (s)</label>
          <input type="number" step="0.2" value="${Number(s.start_sec || 0)}"
            onclick="event.stopPropagation()"
            oninput="STATE.segments[${i}].start_sec=parseFloat(this.value||0)" />
        </div>
        <textarea placeholder="Voiceover line..." onclick="event.stopPropagation()" oninput="STATE.segments[${i}].voice_hindi=this.value; if(${i}===STATE.selectedClip) document.getElementById('clip-voice-text').value=this.value; onConfigChange()">${escHtml(s.voice_hindi || "")}</textarea>
      </div>
    </div>
  `).join("");
}

function renderTimeline() {
  const durs = getSegmentDurations();
  const total = Math.max(1, durs.reduce((a, b) => a + b, 0));
  document.getElementById("tl-total-dur").textContent = `${total.toFixed(1)}s`;

  const zoom = parseFloat(document.getElementById("tl-zoom")?.value || "1");
  const tracksEl = document.getElementById("tl-tracks-inner");
  if (tracksEl) tracksEl.style.width = `${Math.round(zoom * 100)}%`;

  const defTx = document.getElementById("ed-transition").value || "none";
  let videoHtml = "";
  let capHtml = "";

  STATE.segments.forEach((s, i) => {
    const dur = durs[i];
    const spd = Number(s.speed || 1);
    videoHtml += `
      <div class="tl-clip ${i === STATE.selectedClip ? "active" : ""}" style="flex:${dur} 1 0" onclick="selectClip(${i}, true)">
        <span><strong>#${i + 1}</strong> ${dur.toFixed(1)}s</span>
        <span class="tl-clip-meta">${spd !== 1 ? `${spd}x` : `${Number(s.start_sec || 0).toFixed(1)}s`}</span>
      </div>
    `;
    capHtml += `
      <div class="tl-cap-block" style="flex:${dur} 1 0" onclick="selectClip(${i}, false); switchToolTab('text')">
        ${escHtml(s.screen_text || `Beat ${i + 1}`)}
      </div>
    `;
    if (i < STATE.segments.length - 1) {
      const tx = s.transition || defTx;
      const hasTx = tx && tx !== "none";
      videoHtml += `<button class="tl-trans-btn ${hasTx ? "has-tx" : ""}" title="Transition: ${escHtml(tx)}" onclick="selectClip(${i}, false); switchToolTab('fx')">⇄</button>`;
      capHtml += `<div class="tl-cap-spacer"></div>`;
    }
  });

  document.getElementById("tl-video-lane").innerHTML = videoHtml;
  document.getElementById("tl-caption-lane").innerHTML = capHtml;
  renderBgmWaveformAndBeats(total);
}

function renderBgmWaveformAndBeats(totalDur) {
  const analysis = STATE.bgmAnalysis || {};
  const bars = analysis.waveform?.length ? analysis.waveform : Array.from({ length: 48 }, (_, i) => 0.3 + (i % 4) * 0.16);
  document.getElementById("waveform-bars").innerHTML = bars
    .map((v) => `<div class="wf-bar" style="height:${Math.round(Math.max(14, Math.min(100, v * 100)))}%"></div>`)
    .join("");

  const beats = (analysis.beats || []).filter((t) => t <= totalDur);
  document.getElementById("beat-pins").innerHTML = beats
    .map((t) => `<div class="beat-pin" title="Beat @ ${t.toFixed(2)}s" style="left:${((t / Math.max(1, totalDur)) * 100).toFixed(2)}%"></div>`)
    .join("");
  document.getElementById("tl-bpm-badge").textContent = `BPM ${Math.round(analysis.bpm || 120)}`;
}

async function loadBgmAnalysis() {
  try {
    const bgm = document.getElementById("ed-bgm").value || "auto";
    STATE.bgmAnalysis = await api(`/api/bgm/analyze?bgm=${encodeURIComponent(bgm)}`);
    renderTimeline();
  } catch (_) {}
}

async function findAndSnapBeats(notify = true) {
  await loadBgmAnalysis();
  const beats = STATE.bgmAnalysis?.beats || [];
  if (beats.length >= 2) {
    for (let i = 0; i < STATE.segments.length; i++) {
      const b0 = beats[i % beats.length];
      const b1 = beats[(i + 1) % beats.length];
      let interval = b1 > b0 ? b1 - b0 : 2.4;
      while (interval < 1.6) interval *= 2;
      if (interval > 3.5) interval = 3.2;
      STATE.segments[i].duration_sec = Number(interval.toFixed(2));
      STATE.segments[i].lock_duration = true;
    }
    selectClip(STATE.selectedClip, false);
  }
  if (notify) toast(`Synced ${STATE.segments.length} cuts to ${Math.round(STATE.bgmAnalysis?.bpm || 120)} BPM beats!`);
}

function addSegment() {
  if (STATE.videoLocked) return toast("Unlock Video track first.");
  if (STATE.segments.length >= 12) return toast("Maximum 12 beats supported.");
  pushUndoSnapshot();
  const last = STATE.segments.length ? Number(STATE.segments[STATE.segments.length - 1].start_sec || 0) + 3.4 : 0;
  STATE.segments.push({ start_sec: Number(last.toFixed(1)), duration_sec: 3.4, speed: 1.0, transition: "", screen_text: "NEXT TWIST", voice_hindi: "अगला सीन सब कुछ बदल देगा।", image_prompt: "Dark anime close up" });
  selectClip(STATE.segments.length - 1, false);
}

function removeSegment(i) {
  if (STATE.videoLocked) return toast("Unlock Video track first.");
  if (STATE.segments.length <= 1) return toast("Keep at least 1 clip in the timeline.");
  pushUndoSnapshot();
  STATE.segments.splice(i, 1);
  selectClip(Math.max(0, Math.min(STATE.selectedClip, STATE.segments.length - 1)), false);
}

function updateMaskBox() {
  const z = document.getElementById("ed-mask").value;
  const box = document.getElementById("mask-box");
  if (z === "none") { box.style.display = "none"; return; }
  box.style.display = "block";
  box.style.top = z.startsWith("top") ? "10px" : "auto";
  box.style.bottom = z.startsWith("bottom") ? (z === "bottom-center" ? "44px" : "10px") : "auto";
  box.style.left = z.endsWith("left") ? "10px" : (z === "bottom-center" ? "50%" : "auto");
  box.style.right = z.endsWith("right") ? "10px" : "auto";
  box.style.transform = z === "bottom-center" ? "translateX(-50%)" : "none";
}

// ---------------------------------------------------------------------------
// Voiceover Mic Recorder, Detach Audio, & Silence Removal (Clipchamp Tools)
// ---------------------------------------------------------------------------

async function toggleVoiceRecording() {
  const btn = document.getElementById("btn-rec-vo");
  if (STATE.isRecording && STATE.recorder) {
    STATE.recorder.stop();
    STATE.isRecording = false;
    btn.textContent = "● Record Mic";
    document.getElementById("vo-status").textContent = "Cleaning & saving audio...";
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    return toast("Microphone unavailable here — use 'Import Audio' or 'Detach Audio'.");
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    STATE.recChunks = [];
    const rec = new MediaRecorder(stream);
    STATE.recorder = rec;
    rec.ondataavailable = (e) => { if (e.data.size > 0) STATE.recChunks.push(e.data); };
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(STATE.recChunks, { type: "audio/webm" });
      await sendAudioBlobToServer(blob, "webm");
    };
    rec.start();
    STATE.isRecording = true;
    btn.textContent = "■ Stop Recording";
    document.getElementById("vo-status").textContent = "Recording live... click Stop when done";
  } catch (err) {
    toast(`Mic error: ${err.message}`);
  }
}

async function uploadVoiceoverFile(file) {
  if (!file) return;
  const ext = (file.name.split(".").pop() || "mp3").toLowerCase();
  document.getElementById("vo-status").textContent = "Cleaning & importing...";
  await sendAudioBlobToServer(file, ext);
}

function sendAudioBlobToServer(blob, ext) {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onloadend = async () => {
      try {
        const res = await api("/api/voiceover/upload", {
          method: "POST",
          body: JSON.stringify({
            audio_b64: reader.result,
            ext,
            audio_cleanup: document.getElementById("ed-cleanup").checked,
          }),
        });
        STATE.customVoiceoverPath = res.path;
        document.getElementById("vo-player").src = res.url;
        document.getElementById("vo-status").textContent = `Ready (${res.duration}s${res.cleaned ? " · Cleaned" : ""})`;
        document.getElementById("ed-audio").value = "custom-voiceover";
        onConfigChange();
        toast("Custom voiceover cleaned & attached!");
      } catch (err) {
        document.getElementById("vo-status").textContent = "Upload failed";
        toast(err.message);
      }
      resolve();
    };
    reader.readAsDataURL(blob);
  });
}

async function detachSourceAudio() {
  const input_path = document.getElementById("ed-source").value.trim();
  if (!input_path) return toast("Select a local video file first.");
  try {
    document.getElementById("vo-status").textContent = "Detaching audio...";
    const res = await api("/api/audio/detach", {
      method: "POST",
      body: JSON.stringify({ input_path, audio_cleanup: document.getElementById("ed-cleanup").checked }),
    });
    STATE.customVoiceoverPath = res.path;
    document.getElementById("vo-player").src = res.url;
    document.getElementById("vo-status").textContent = `Detached (${res.duration}s)`;
    document.getElementById("ed-audio").value = "custom-voiceover";
    onConfigChange();
    toast(`Detached audio (${res.duration}s) onto voiceover track`);
  } catch (err) {
    document.getElementById("vo-status").textContent = "Detach failed";
    toast(err.message);
  }
}

async function removeAudioSilences() {
  try {
    const res = await api("/api/audio/remove-silences", {
      method: "POST",
      body: JSON.stringify({
        target: "voiceover",
        audio_cleanup: document.getElementById("ed-cleanup").checked,
      }),
    });
    document.getElementById("vo-player").src = res.url;
    document.getElementById("vo-status").textContent = `Trimmed -${res.removed_sec}s (${res.duration}s)`;
    toast(`Silence Removal: cut ${res.removed_sec}s of dead air!`);
  } catch (err) {
    toast(err.message);
  }
}

// ---------------------------------------------------------------------------
// Config Sync, AI Study, Auto Captions & Render
// ---------------------------------------------------------------------------

function collectProjectPayload() {
  return {
    topic: document.getElementById("ed-topic").value.trim(),
    mode: document.getElementById("ed-mode").value,
    audio_mode: document.getElementById("ed-audio").value,
    voice: document.getElementById("ed-voice").value,
    bgm: STATE.bgmMuted ? "none" : document.getElementById("ed-bgm").value,
    mirror: document.getElementById("ed-mirror").checked,
    source_video: document.getElementById("ed-source").value.trim(),
    url: document.getElementById("ed-url").value.trim(),
    watermark_mask_zone: document.getElementById("ed-mask").value,
    outro_trim_sec: parseFloat(document.getElementById("ed-trim").value || "0"),
    aspect_ratio: document.getElementById("ed-aspect").value,
    filter_preset: STATE.filterPreset,
    adjust: {
      brightness: parseFloat(document.getElementById("adj-bright").value || 0),
      contrast: parseFloat(document.getElementById("adj-contrast").value || 1),
      saturation: parseFloat(document.getElementById("adj-sat").value || 1),
      vignette: document.getElementById("adj-vignette").checked,
    },
    effect: document.getElementById("ed-effect").value,
    transition: document.getElementById("ed-transition").value,
    transition_duration: parseFloat(document.getElementById("ed-tdur").value || 0.25),
    caption_style: STATE.captionStyle,
    caption_position: document.getElementById("ed-cap-pos").value,
    font_scale: parseFloat(document.getElementById("ed-fscale").value || 1),
    sticker_badge: document.getElementById("ed-sticker").value,
    audio_cleanup: document.getElementById("ed-cleanup").checked,
    voice_volume: parseFloat(document.getElementById("ed-vvol").value || 1),
    bgm_volume: STATE.bgmMuted ? 0 : parseFloat(document.getElementById("ed-bvol").value || 0.22),
    bgm_ducking: document.getElementById("ed-duck").checked,
    bgm_fade_in: parseFloat(document.getElementById("ed-bfadein").value || 0),
    bgm_fade_out: parseFloat(document.getElementById("ed-bfade").value || 1.2),
    custom_voiceover_path: STATE.customVoiceoverPath,
    export_fps: parseInt(document.getElementById("ed-fps").value || "30", 10),
    export_quality: document.getElementById("ed-quality").value,
    related_video_url: (document.getElementById("seo-related-url")?.value || "").trim(),
    description: (document.getElementById("seo-desc")?.value || "").trim(),
    tags: (document.getElementById("seo-tags")?.value || "").split(",").map((t) => t.trim()).filter(Boolean),
    thumbnail_path: STATE.lastThumbPath || "",
    segments: STATE.segments,
  };
}

async function onConfigChange() {
  updateMaskBox();
  try {
    const audit = await api("/api/copyright-audit", {
      method: "POST",
      body: JSON.stringify({
        mode: document.getElementById("ed-mode").value,
        audio_mode: document.getElementById("ed-audio").value,
        mirror: document.getElementById("ed-mirror").checked,
        bgm: document.getElementById("ed-bgm").value,
        watermark_mask_zone: document.getElementById("ed-mask").value,
        segments: STATE.segments,
        has_source_url: Boolean(document.getElementById("ed-url").value.trim()),
        filter_preset: STATE.filterPreset,
        transition: document.getElementById("ed-transition").value,
        aspect_ratio: document.getElementById("ed-aspect").value,
        title: document.getElementById("ed-topic").value.trim(),
      }),
    });
    const pill = document.getElementById("ed-guard-pill");
    pill.textContent = `${audit.safety_score}/100 ${audit.grade}`;
    pill.className = `guard-pill ${audit.safety_score >= 85 ? "" : audit.safety_score >= 65 ? "warn" : "risk"}`;

    document.getElementById("ed-checks-list").innerHTML = audit.checks.map((c) => `
      <div class="chk-row"><span>${escHtml(c.label)}</span><span class="badge ${escHtml(c.status)}">${escHtml(c.status)}</span></div>
    `).join("");
  } catch (_) {}
}

function loadStudyIntoEditor(data, notify = true) {
  if (data.topic) document.getElementById("ed-topic").value = data.topic;
  if (data.mode) document.getElementById("ed-mode").value = data.mode;
  if (data.aspect_ratio) {
    document.getElementById("ed-aspect").value = data.aspect_ratio;
    document.getElementById("ed-monitor").className = `monitor ratio-${data.aspect_ratio.replace(":", "-")}`;
  }
  if (data.watermark_mask_zone) document.getElementById("ed-mask").value = data.watermark_mask_zone;
  if (data.outro_trim_sec !== undefined) document.getElementById("ed-trim").value = data.outro_trim_sec;
  if (data.filter_preset) STATE.filterPreset = data.filter_preset;
  if (data.caption_style) STATE.captionStyle = data.caption_style;
  if (data.effect) document.getElementById("ed-effect").value = data.effect;
  if (data.transition) document.getElementById("ed-transition").value = data.transition;
  if (data.sticker_badge) document.getElementById("ed-sticker").value = data.sticker_badge;
  if (data.custom_voiceover_path) STATE.customVoiceoverPath = data.custom_voiceover_path;

  if (Array.isArray(data.segments) && data.segments.length) {
    STATE.segments = data.segments;
  }
  if (data.source_video) {
    const sel = document.getElementById("ed-source");
    for (const opt of sel.options) {
      if (opt.value === data.source_video) { sel.value = data.source_video; onSourcePick(); break; }
    }
  }
  if (data.study) {
    document.getElementById("study-note").innerHTML =
      `<strong>AI Study:</strong> ${escHtml(data.study.hook_style || "")} · Mask: <strong>${escHtml(data.watermark_mask_zone)}</strong> · Trim: ${Number(data.outro_trim_sec || 0)}s`;
  }
  renderPresetControls();
  selectClip(0, false);
  onConfigChange();
  if (notify) toast("Applied to timeline");
}

async function runStudy() {
  const url = document.getElementById("ed-url").value.trim();
  const input_path = document.getElementById("ed-source").value.trim();
  const topic = document.getElementById("ed-topic").value.trim();
  if (!url && !input_path) return toast("Paste a URL or select a local file first.");
  try {
    await api("/api/study", { method: "POST", body: JSON.stringify({ url, input_path, topic }) });
    document.getElementById("console-drawer").open = true;
    toast("Studying video...");
    startJobPolling();
  } catch (err) {
    toast(err.message);
  }
}

async function runAutoCaptions() {
  const url = document.getElementById("ed-url").value.trim();
  const input_path = document.getElementById("ed-source").value.trim();
  if (!url && !input_path) return toast("Select a source video or URL for Auto-Captions.");
  try {
    await api("/api/captions/auto", {
      method: "POST",
      body: JSON.stringify({
        url,
        input_path,
        caption_style: STATE.captionStyle,
        caption_position: document.getElementById("ed-cap-pos").value,
      }),
    });
    document.getElementById("console-drawer").open = true;
    toast("Transcribing speech into Auto-Captions...");
    startJobPolling();
  } catch (err) {
    toast(err.message);
  }
}

async function saveTimeline() {
  const payload = collectProjectPayload();
  await api("/api/storyboard", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  const projId = document.getElementById("ed-project")?.value;
  if (projId) {
    await api("/api/projects/save", {
      method: "POST",
      body: JSON.stringify({ project_id: projId, storyboard: payload }),
    });
  }
  toast("Project timeline saved");
}

async function generateStudioSeo() {
  const topic = document.getElementById("ed-topic").value.trim() || "Anime Hidden Lore";
  const mode = document.getElementById("ed-mode").value;
  const related_video_url = (document.getElementById("seo-related-url")?.value || "").trim();
  const script_summary = STATE.segments.map((s) => s.voice_hindi || s.screen_text).join(" ");
  toast("Generating 3 CTR Titles, Hooks & Tags...");
  try {
    const pack = await api("/api/studio/seo", {
      method: "POST",
      body: JSON.stringify({ topic, mode, script_summary, related_video_url, segments: STATE.segments }),
    });
    STATE.seoPack = pack;
    document.getElementById("seo-titles-list").innerHTML = `<div class="sub-label">Pick A/B Title</div>` +
      (pack.titles || []).map((t, i) => `
        <button class="seo-opt-btn" onclick="applySeoTitle(${i})">
          <span><strong>${escHtml(t.angle || "A/B")}:</strong> ${escHtml(t.text)}</span>
          <span class="badge pass">CTR ${t.ctr_score || 90}</span>
        </button>
      `).join("");
    document.getElementById("seo-hooks-list").innerHTML = `<div class="sub-label">Pick 0–2s Opening Hook</div>` +
      (pack.hooks || []).map((h, i) => `
        <button class="seo-opt-btn" onclick="applySeoHook(${i})">
          <span>⚡ Hook #${i + 1}: ${escHtml(h)}</span>
          <span class="pill ok">Apply</span>
        </button>
      `).join("");
    if (pack.description) document.getElementById("seo-desc").value = pack.description;
    if (Array.isArray(pack.tags)) document.getElementById("seo-tags").value = pack.tags.join(", ");
    toast(`SEO pack ready (${pack.source || "AI"})`);
  } catch (err) {
    toast(`SEO error: ${err.message}`);
  }
}

function applySeoTitle(idx) {
  const t = (STATE.seoPack?.titles || [])[idx];
  if (!t) return;
  document.getElementById("ed-topic").value = t.text;
  document.getElementById("th-headline").value = t.text.replace(/#shorts/gi, "").trim().slice(0, 28);
  onConfigChange();
  toast("Applied A/B Title to project");
}

function applySeoHook(idx) {
  const h = (STATE.seoPack?.hooks || [])[idx];
  if (!h || !STATE.segments.length) return;
  STATE.segments[0].screen_text = String(h).toUpperCase().slice(0, 44);
  if (STATE.segments[0].duration_sec > 2.4) STATE.segments[0].duration_sec = 2.0;
  selectClip(0, false);
  onConfigChange();
  toast("Applied 0–2s Hook to Beat #1");
}

async function generateStudioThumb(variant = "A") {
  const headline = (document.getElementById("th-headline")?.value || document.getElementById("ed-topic")?.value || "HIDDEN TRUTH").trim();
  const badge = (document.getElementById("th-badge")?.value || "HINDI").trim();
  const ai_prompt = (document.getElementById("th-prompt")?.value || "").trim();
  const source_video = document.getElementById("ed-source").value.trim();
  const accent_color = STATE.brandKit.accent_color || "#ff2d38";
  toast(`Generating 1280×720 Thumbnail ${variant}...`);
  try {
    const res = await api("/api/studio/thumbnail", {
      method: "POST",
      body: JSON.stringify({ headline, badge, source_video, ai_prompt, accent_color, variant }),
    });
    STATE.thumbs[variant] = res;
    STATE.lastThumbPath = res.path;
    const grid = document.getElementById("thumb-ab-grid");
    grid.innerHTML = ["A", "B"].filter((v) => STATE.thumbs[v]).map((v) => `
      <div class="thumb-box">
        <img src="${escHtml(STATE.thumbs[v].thumb_url)}" alt="Thumb ${v}" />
        <small><span>Variant ${v}</span><span>${escHtml(STATE.thumbs[v].source)}</span></small>
      </div>
    `).join("");
    toast(`Thumbnail Variant ${variant} ready!`);
  } catch (err) {
    toast(`Thumb error: ${err.message}`);
  }
}

async function runRender() {
  try {
    const payload = collectProjectPayload();
    await api("/api/storyboard", { method: "POST", body: JSON.stringify(payload) });
    await api("/api/render", {
      method: "POST",
      body: JSON.stringify({ ...payload, use_storyboard: true }),
    });
    document.getElementById("console-drawer").open = true;
    toast("Exporting video...");
    startJobPolling();
  } catch (err) {
    toast(err.message);
  }
}

function startJobPolling() {
  if (STATE.jobTimer) clearInterval(STATE.jobTimer);
  const pill = document.getElementById("engine-status");
  const pTxt = document.getElementById("engine-status-text");
  const topChip = document.getElementById("top-job-chip");
  const topTxt = document.getElementById("top-job-text");
  const topBar = document.getElementById("top-job-bar");
  const poll = async () => {
    if (document.hidden) return;
    try {
      const job = await api("/api/job");
      if (job.system) renderHardwareStrip(job.system, STATE.bootstrap?.cache);
      const pre = document.getElementById("job-log");
      pre.textContent = job.log || "";
      pre.scrollTop = pre.scrollHeight;
      const qNote = job.queue_len ? ` (+${job.queue_len} queued)` : "";
      document.getElementById("job-badge").textContent = `${job.action}: ${job.status} (${job.progress || 0}%)${qNote}`;
      pill.className = `engine-status ${job.running ? "running" : job.status === "done" ? "done" : ""}`;
      pTxt.textContent = job.running ? `${job.action} ${job.progress || 0}%` : job.status;
      if (topChip) {
        topChip.style.display = job.running ? "flex" : "none";
        topTxt.textContent = `${job.action} ${job.progress || 0}%${qNote}`;
        topBar.style.width = `${Math.max(5, Math.min(100, job.progress || 8))}%`;
      }
      if (!job.running) {
        clearInterval(STATE.jobTimer);
        STATE.jobTimer = null;
        if ((job.action === "study" || job.action === "autocompose") && job.result) {
          loadStudyIntoEditor(job.result, true);
        }
        if (job.action === "captions" && job.result?.segments?.length) {
          STATE.segments = job.result.segments;
          selectClip(0, false);
          toast(`Auto-Captions added (${STATE.segments.length} beats)!`);
        }
        await refreshBootstrap();
        if (job.action === "render" && job.status === "done") {
          previewLatest();
          toast("Export complete!");
        }
      }
    } catch (_) {}
  };
  poll();
  STATE.jobTimer = setInterval(poll, 1400);
}

// ---------------------------------------------------------------------------
// Content, Trends, & Settings Views
// ---------------------------------------------------------------------------

function pickRelatedChannelTarget(val) {
  if (!val) return;
  const inp = document.getElementById("seo-related-url");
  if (inp) inp.value = val;
}

function renderCopilot(data) {
  STATE.copilot = data;
  const slotEl = document.getElementById("copilot-slot");
  if (slotEl) slotEl.textContent = `Next Slot: ${data.calendar?.next_recommended_slot || "Today 18:30"}`;

  const relPick = document.getElementById("seo-related-pick");
  if (relPick && Array.isArray(data.link_targets)) {
    relPick.innerHTML = `<option value="">— Pick from Your Channel Videos —</option>` +
      data.link_targets.map((t) => `<option value="${escHtml(t.url)}">${escHtml(t.type)} · ${escHtml(t.title.slice(0, 52))} (${t.views}v)</option>`).join("");
  }

  const list = document.getElementById("copilot-list");
  if (!list) return;
  list.innerHTML = (data.tasks || []).map((t, idx) => `
    <div class="copilot-row ${t.done ? "done" : ""}">
      <label>
        <input type="checkbox" ${t.done ? "checked" : ""} onchange="toggleCopilotItem('${escHtml(escJs(t.id))}', this.checked)" />
        <div>
          <div style="font-weight:600;font-size:12.5px">${escHtml(t.title)}</div>
          <div class="muted" style="font-size:11px">${escHtml(t.subtitle)}</div>
        </div>
      </label>
      ${t.action === "editor"
        ? `<button class="btn sm blue" onclick="launchCopilotTask(${idx})">⚡ Draft Now</button>`
        : `<button class="btn sm" onclick="switchView('content'); switchContentTab('${t.action === "comments" ? "comments" : "exports"}')">Open →</button>`
      }
    </div>
  `).join("");
  if (data.calendar) renderCalendar(data.calendar);
}

async function loadCopilot(refresh = false) {
  try {
    renderCopilot(await api(`/api/copilot/daily?refresh=${refresh}`));
  } catch (_) {}
}

async function toggleCopilotItem(taskId, done) {
  try {
    renderCopilot(await api("/api/copilot/toggle", { method: "POST", body: JSON.stringify({ task_id: taskId, done }) }));
  } catch (err) {
    toast(err.message);
  }
}

function launchCopilotTask(idx) {
  const t = (STATE.copilot?.tasks || [])[idx];
  if (!t || !t.launch) return;
  const L = t.launch;
  sendToEditor(L.url || "", L.topic || "", L.mode || "remix-transform");
  if (L.source_video) {
    const sel = document.getElementById("ed-source");
    for (const opt of sel.options) {
      if (opt.value === L.source_video) { sel.value = L.source_video; onSourcePick(); break; }
    }
  }
  if (L.hook && STATE.segments.length) {
    STATE.segments[0].screen_text = String(L.hook).toUpperCase().slice(0, 44);
    selectClip(0, false);
  }
}

async function loadStudioAnalytics(refresh = false) {
  try {
    const res = await api(`/api/studio/analytics?days=28&refresh=${refresh}`);
    STATE.analytics = res;
    const authNote = document.getElementById("ypp-auth-note");
    if (res.needs_reauth) {
      if (authNote) authNote.style.display = "flex";
      const ch = STATE.channel || {};
      renderYppBars({
        subscribers: Number(ch.subscribers || 0),
        subs_goal: 1000,
        watch_hours_365d: 0,
        watch_hours_goal: 4000,
        shorts_views_90d: Number(ch.total_views || 0),
        shorts_views_goal: 10000000,
      });
      return;
    }
    if (authNote) authNote.style.display = "none";
    renderYppBars(res.ypp || {});
    const s = res.summary || {};
    document.getElementById("ya-views").textContent = Number(s.views || 0).toLocaleString();
    document.getElementById("ya-avd").textContent = `${s.avd_sec || 0}s`;
    document.getElementById("ya-pct").textContent = `${s.avg_pct_viewed || 0}%`;
  } catch (_) {}
}

function renderYppBars(ypp) {
  const rows = [
    ["Subscribers", Number(ypp.subscribers || 0), Number(ypp.subs_goal || 1000)],
    ["Watch Hours", Number(ypp.watch_hours_365d || 0), Number(ypp.watch_hours_goal || 4000)],
    ["90d Shorts", Number(ypp.shorts_views_90d || 0), Number(ypp.shorts_views_goal || 10000000)],
  ];
  const host = document.getElementById("ypp-bars");
  if (!host) return;
  host.innerHTML = rows.map(([lbl, cur, goal]) => {
    const pct = Math.min(100, Math.round((cur / Math.max(1, goal)) * 100));
    return `
      <div class="bar-row">
        <span>${lbl}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        <span>${cur.toLocaleString()}</span>
      </div>
    `;
  }).join("");
}

function switchContentTab(tab) {
  STATE.contentTab = tab;
  ["exports", "channel", "comments", "calendar"].forEach((k) => {
    document.getElementById(`tab-btn-${k}`)?.classList.toggle("active", tab === k);
    const pane = document.getElementById(`content-tab-${k}`);
    if (pane) pane.style.display = tab === k ? (k === "exports" ? "grid" : "block") : "none";
  });
  if (tab === "channel" && !STATE.studioVideos.length) loadLiveChannelVideos(false);
  if (tab === "comments" && !STATE.comments.length) loadChannelComments();
  if (tab === "calendar") { loadPublishCalendar(); loadPlaylists(); }
}

function filterLiveVideos(kind) {
  STATE.livePrivacyFilter = kind;
  document.querySelectorAll('#content-tab-channel .chip[data-priv]').forEach((c) => {
    c.classList.toggle("active", c.dataset.priv === kind);
  });
  renderContentViews();
}

async function loadLiveChannelVideos(notify = false) {
  try {
    const res = await api("/api/studio/videos?limit=30");
    const banner = document.getElementById("yt-studio-scope-banner");
    if (res.needs_reauth) {
      if (banner) banner.style.display = "flex";
      STATE.studioVideos = [];
    } else if (res.ok) {
      if (banner) banner.style.display = "none";
      STATE.studioVideos = res.videos || [];
      const cf = document.getElementById("comments-video-filter");
      if (cf) {
        cf.innerHTML = `<option value="">All Channel Videos</option>` +
          STATE.studioVideos.map((v) => `<option value="${escHtml(v.id)}">[${escHtml(v.privacy_status)}] ${escHtml(v.title.slice(0, 48))}</option>`).join("");
      }
      if (!STATE.selectedLiveVideoId && STATE.studioVideos.length) {
        selectLiveVideo(STATE.studioVideos[0].id, false);
      }
    }
    renderContentViews();
    if (notify) toast(res.ok ? `Synced ${STATE.studioVideos.length} YT Studio videos` : (res.error || "Sync needs OAuth upgrade"));
  } catch (err) {
    if (notify) toast(err.message);
  }
}

function selectLiveVideo(videoId, rerender = true) {
  STATE.selectedLiveVideoId = videoId;
  const v = STATE.studioVideos.find((x) => x.id === videoId);
  if (!v) return;
  document.getElementById("live-title").value = v.title || "";
  document.getElementById("live-desc").value = v.description || "";
  document.getElementById("live-tags").value = (v.tags || []).join(", ");
  document.getElementById("live-privacy").value = v.privacy_status || "private";
  document.getElementById("live-schedule").value = v.publish_at ? String(v.publish_at).slice(0, 16) : "";
  const stLink = document.getElementById("live-studio-link");
  if (stLink) stLink.href = v.studio_url || `https://studio.youtube.com/video/${v.id}/edit`;
  const m = STATE.analytics?.per_video?.[v.id];
  document.getElementById("live-yt-meta").innerHTML =
    `<strong>${escHtml(v.title)}</strong><br/>Status: <strong>${escHtml(v.privacy_status)}</strong>${v.publish_at ? " · Sched " + escHtml(v.publish_at.slice(0, 16)) : ""} · ${Number(v.views || 0).toLocaleString()} views · ${v.likes || 0} likes${m ? ` · AVD ${m.avd_sec}s (${m.avg_pct_viewed}%)` : ""}`;
  if (rerender) renderContentViews();
}

async function aiOptimizeLiveSelected() {
  const title = document.getElementById("live-title").value.trim() || "Anime Short";
  const desc = document.getElementById("live-desc").value.trim();
  toast("Generating AI title & SEO tags...");
  try {
    const pack = await api("/api/studio/seo", {
      method: "POST",
      body: JSON.stringify({ topic: title, mode: "remix-transform", script_summary: desc }),
    });
    if (pack.titles?.length) document.getElementById("live-title").value = pack.titles[0].text;
    if (pack.description) document.getElementById("live-desc").value = pack.description;
    if (Array.isArray(pack.tags)) document.getElementById("live-tags").value = pack.tags.join(", ");
    toast("AI optimized fields — review then click 'Push Changes to YT'");
  } catch (err) {
    toast(err.message);
  }
}

async function saveLiveVideoChanges() {
  if (!STATE.selectedLiveVideoId) return toast("Select an uploaded video first.");
  try {
    const res = await api("/api/studio/video/update", {
      method: "POST",
      body: JSON.stringify({
        video_id: STATE.selectedLiveVideoId,
        title: document.getElementById("live-title").value.trim(),
        description: document.getElementById("live-desc").value.trim(),
        tags: document.getElementById("live-tags").value.split(",").map((t) => t.trim()).filter(Boolean),
        privacy_status: document.getElementById("live-privacy").value,
        publish_at: document.getElementById("live-schedule").value.trim(),
      }),
    });
    if (!res.ok) return toast(res.error || "Update failed");
    toast(`Updated YouTube video (${res.privacy_status})!`);
    await loadLiveChannelVideos(false);
  } catch (err) {
    toast(err.message);
  }
}

async function pushLiveThumbnail() {
  if (!STATE.selectedLiveVideoId) return toast("Select a YT video first.");
  const res = await api("/api/studio/video/thumbnail", {
    method: "POST",
    body: JSON.stringify({ video_id: STATE.selectedLiveVideoId, image_path: STATE.lastThumbPath || "" }),
  });
  toast(res.ok ? "Updated live YouTube thumbnail!" : (res.error || "Failed"));
}

async function pushLiveCaptions() {
  if (!STATE.selectedLiveVideoId) return toast("Select a YT video first.");
  try {
    const res = await api("/api/studio/video/captions", {
      method: "POST",
      body: JSON.stringify({ video_id: STATE.selectedLiveVideoId }),
    });
    toast(res.ok ? "Uploaded .SRT captions track to YouTube!" : (res.error || "Failed"));
  } catch (err) {
    toast(err.message);
  }
}

async function loadChannelComments() {
  const vid = document.getElementById("comments-video-filter")?.value || "";
  const host = document.getElementById("comments-list");
  try {
    const res = await api(`/api/studio/comments?video_id=${encodeURIComponent(vid)}&limit=25`);
    if (res.needs_reauth) {
      host.innerHTML = `<div class="notice-banner"><span>Authorize Studio OAuth scopes in Settings to read &amp; reply to comments.</span><button class="btn sm primary" onclick="runAction('oauth')">🔑 Authorize</button></div>`;
      return;
    }
    STATE.comments = res.comments || [];
    renderComments();
  } catch (err) {
    host.innerHTML = `<div class="muted">Failed to load comments: ${escHtml(err.message)}</div>`;
  }
}

function renderComments() {
  const host = document.getElementById("comments-list");
  if (!host) return;
  host.innerHTML = STATE.comments.map((c) => {
    const draft = STATE.commentDrafts[c.comment_id] || "";
    return `
      <div class="comment-card">
        <div class="comment-head">
          <span><strong>${escHtml(c.author)}</strong> · 👍 ${c.like_count} · ${c.reply_count} replies</span>
          <span>Video ${escHtml(c.video_id)}</span>
        </div>
        <div>${escHtml(c.text)}</div>
        <div class="btn-group">
          <input id="reply-inp-${escHtml(c.comment_id)}" type="text" value="${escHtml(draft)}" placeholder="Type or draft AI reply..." style="flex:1" />
          <button class="btn sm primary" onclick="sendCommentReply('${escHtml(escJs(c.comment_id))}')">Reply</button>
          <button class="btn sm danger" onclick="moderateCommentAction('${escHtml(escJs(c.comment_id))}', 'heldForReview')">Hide</button>
        </div>
      </div>
    `;
  }).join("") || `<div class="muted">No comments found yet.</div>`;
}

async function draftAllAiReplies() {
  if (!STATE.comments.length) return toast("Load comments first.");
  toast("Drafting Hinglish AI replies...");
  try {
    const res = await api("/api/studio/comments/ai-drafts", {
      method: "POST",
      body: JSON.stringify({ comments: STATE.comments, tone: "hinglish" }),
    });
    STATE.commentDrafts = res.drafts || {};
    renderComments();
    toast("AI drafts ready — review/edit and click Reply!");
  } catch (err) {
    toast(err.message);
  }
}

async function sendCommentReply(commentId) {
  const text = (document.getElementById(`reply-inp-${commentId}`)?.value || "").trim();
  if (!text) return toast("Enter a reply first.");
  const res = await api("/api/studio/comments/reply", {
    method: "POST",
    body: JSON.stringify({ parent_comment_id: commentId, text }),
  });
  if (res.ok) { toast("Posted reply to YouTube!"); loadChannelComments(); }
  else toast(res.error || "Reply failed");
}

async function moderateCommentAction(commentId, status) {
  const res = await api("/api/studio/comments/moderate", {
    method: "POST",
    body: JSON.stringify({ comment_id: commentId, status }),
  });
  if (res.ok) { toast(`Comment marked ${status}`); loadChannelComments(); }
  else toast(res.error || "Moderation failed");
}

async function loadPlaylists() {
  const res = await api("/api/studio/playlists");
  if (!res.ok) {
    document.getElementById("playlists-list").innerHTML = `<div class="muted">${escHtml(res.error || "Authorize Studio OAuth")}</div>`;
    return;
  }
  STATE.playlists = res.playlists || [];
  const plSel = document.getElementById("live-playlist");
  if (plSel) {
    plSel.innerHTML = `<option value="">— Select Playlist —</option>` +
      STATE.playlists.map((p) => `<option value="${escHtml(p.id)}">${escHtml(p.title)} (${p.item_count})</option>`).join("");
  }
  document.getElementById("playlists-list").innerHTML = STATE.playlists.map((p) => `
    <div class="chk-row"><span><strong>${escHtml(p.title)}</strong> (${p.item_count} videos)</span><span class="badge pass">${escHtml(p.privacy_status)}</span></div>
  `).join("") || `<div class="muted">No playlists yet.</div>`;
}

async function createNewPlaylist() {
  const title = document.getElementById("pl-new-title").value.trim();
  if (!title) return toast("Enter a playlist title.");
  const res = await api("/api/studio/playlists/create", {
    method: "POST",
    body: JSON.stringify({ title, privacy: document.getElementById("pl-new-priv").value }),
  });
  if (res.ok) { document.getElementById("pl-new-title").value = ""; toast("Created playlist!"); loadPlaylists(); }
  else toast(res.error || "Failed");
}

async function addLiveVideoToSelectedPlaylist() {
  const pid = document.getElementById("live-playlist").value;
  if (!pid || !STATE.selectedLiveVideoId) return toast("Select both a YT video and a playlist.");
  const res = await api("/api/studio/playlists/add", {
    method: "POST",
    body: JSON.stringify({ playlist_id: pid, video_id: STATE.selectedLiveVideoId }),
  });
  toast(res.ok ? "Added video to playlist!" : (res.error || "Failed"));
}

async function loadPublishCalendar() {
  try {
    renderCalendar(await api("/api/copilot/calendar?days=7"));
  } catch (_) {}
}

function renderCalendar(cal) {
  const host = document.getElementById("calendar-grid");
  if (!host) return;
  host.innerHTML = (cal.days || []).map((d) => `
    <div class="cal-day">
      <strong>${escHtml(d.weekday)} · ${escHtml(d.date.slice(5))}</strong>
      ${(d.slots || []).map((s) => `
        <div class="cal-slot ${s.status}" ${s.status === "open" ? `onclick="useCalendarSlot('${escHtml(s.iso_local)}')"` : ""}>
          <span>${escHtml(s.time_label)} IST</span>
          <span>${s.status === "booked" ? escHtml((s.items?.[0]?.title || "Booked").slice(0, 12)) : s.status.toUpperCase()}</span>
        </div>
      `).join("")}
    </div>
  `).join("");
}

function useCalendarSlot(isoLocal) {
  const a = document.getElementById("insp-schedule");
  const b = document.getElementById("live-schedule");
  if (a) a.value = isoLocal;
  if (b) b.value = isoLocal;
  toast(`Selected slot: ${isoLocal}`);
}

function renderContentViews() {
  const q = (document.getElementById("content-search").value || "").toLowerCase();
  const exportsList = (STATE.bootstrap?.exports || []).filter((e) => !q || e.title.toLowerCase().includes(q) || e.name.toLowerCase().includes(q));
  if (!STATE.selectedExport && exportsList.length) STATE.selectedExport = exportsList[0].name;

  document.getElementById("exports-tbody").innerHTML = exportsList.map((e) => {
    const qc = e.qc?.overall_score ?? "—";
    const status = e.youtube_upload ? `YT: ${e.youtube_upload.privacy}` : (e.scheduled_at ? `Sched ${e.scheduled_at.slice(5, 16)}` : "Local");
    return `
      <tr class="clickable ${STATE.selectedExport === e.name ? "active" : ""}" onclick="selectExport('${escHtml(escJs(e.name))}')">
        <td><div class="video-cell">${e.thumb_url ? `<img src="${escHtml(e.thumb_url)}" alt="" />` : ""}<div><div style="font-weight:600">${escHtml(e.title)}</div><div class="muted">${escHtml(e.aspect_ratio || "9:16")} · ${e.size_mb} MB</div></div></div></td>
        <td>${escHtml(e.mode)}</td>
        <td>${qc}/10</td>
        <td><span class="badge ${e.safety.safety_score >= 85 ? "pass" : e.safety.safety_score >= 65 ? "warn" : "fail"}">${e.safety.safety_score}/100</span></td>
        <td>${escHtml(status)}</td>
      </tr>
    `;
  }).join("") || `<tr><td colspan="5" class="muted">No matching exports.</td></tr>`;

  if (STATE.selectedExport) selectExport(STATE.selectedExport, false);

  if (STATE.studioVideos.length) {
    const filtered = STATE.studioVideos.filter((v) => {
      if (q && !v.title.toLowerCase().includes(q)) return false;
      if (STATE.livePrivacyFilter === "scheduled") return Boolean(v.publish_at);
      if (STATE.livePrivacyFilter !== "all" && v.privacy_status !== STATE.livePrivacyFilter) return false;
      return true;
    });
    document.getElementById("channel-tbody").innerHTML = filtered.map((v) => {
      const m = STATE.analytics?.per_video?.[v.id];
      const st = v.publish_at ? `sched (${v.publish_at.slice(5, 16)})` : v.privacy_status;
      return `
        <tr class="clickable ${STATE.selectedLiveVideoId === v.id ? "active" : ""}" onclick="selectLiveVideo('${escHtml(escJs(v.id))}')">
          <td><div class="video-cell">${v.thumbnail ? `<img src="${escHtml(v.thumbnail)}" alt="" />` : ""}<div><div style="font-weight:600">${escHtml(v.title)}</div><div class="muted">${v.is_short ? "Short" : "Video"} · ${v.duration_sec}s</div></div></div></td>
          <td><span class="badge ${v.privacy_status === "public" ? "pass" : "warn"}">${escHtml(st)}</span></td>
          <td><strong>${Number(v.views || 0).toLocaleString()}</strong></td>
          <td>${m ? `${m.avd_sec}s (${m.avg_pct_viewed}%)` : `${v.likes}👍 · ${v.comments}💬`}</td>
          <td><button class="btn sm" onclick="event.stopPropagation(); sendToEditor('${escHtml(escJs(v.url))}', '${escHtml(escJs(v.title))}')">Remix</button></td>
        </tr>
      `;
    }).join("") || `<tr><td colspan="5" class="muted">No videos matching filter.</td></tr>`;
    return;
  }

  const chItems = (STATE.channel?.items || []).filter((i) => !q || i.title.toLowerCase().includes(q) || i.franchise.toLowerCase().includes(q));
  document.getElementById("channel-tbody").innerHTML = chItems.map((i) => `
    <tr>
      <td><a href="${escHtml(i.url)}" target="_blank" style="color:var(--text);text-decoration:none">${escHtml(i.title)}</a></td>
      <td>${escHtml(i.type)}</td>
      <td>${escHtml(i.franchise)}</td>
      <td><strong>${Number(i.views || 0).toLocaleString()}</strong></td>
      <td><button class="btn sm" onclick="sendToEditor('${escHtml(escJs(i.url))}', '${escHtml(escJs(i.title))}')">Remix</button></td>
    </tr>
  `).join("");
}

function selectExport(name, rerender = true) {
  STATE.selectedExport = name;
  const item = (STATE.bootstrap?.exports || []).find((x) => x.name === name);
  if (!item) return;
  document.getElementById("insp-player").src = item.video_url;
  document.getElementById("insp-meta").innerHTML =
    `<strong>${escHtml(item.title)}</strong><br/>${escHtml(item.mode)} · ${escHtml(item.aspect_ratio || "9:16")} · ${escHtml(item.filter_preset || "studio")} · QC ${item.qc?.overall_score ?? "—"}/10`;
  document.getElementById("insp-checks").innerHTML = item.safety.checks.map((c) => `
    <div class="chk-row"><span>${escHtml(c.label)}</span><span class="badge ${escHtml(c.status)}">${escHtml(c.status)}</span></div>
  `).join("");
  if (document.getElementById("insp-title")) {
    document.getElementById("insp-title").value = item.title || "";
    document.getElementById("insp-tags").value = Array.isArray(item.tags) ? item.tags.join(", ") : "";
    document.getElementById("insp-related").value = item.related_video_url || "";
    document.getElementById("insp-schedule").value = item.scheduled_at ? String(item.scheduled_at).slice(0, 16) : "";
    document.getElementById("insp-desc").value = item.description || "";
  }
  if (rerender) renderContentViews();
}

async function saveExportMetadata() {
  if (!STATE.selectedExport) return toast("Select an export first.");
  try {
    const res = await api("/api/export/metadata", {
      method: "POST",
      body: JSON.stringify({
        filename: STATE.selectedExport,
        title: document.getElementById("insp-title").value.trim(),
        tags: document.getElementById("insp-tags").value.split(",").map((t) => t.trim()).filter(Boolean),
        related_video_url: document.getElementById("insp-related").value.trim(),
        scheduled_at: document.getElementById("insp-schedule").value.trim(),
        description: document.getElementById("insp-desc").value.trim(),
      }),
    });
    if (STATE.bootstrap) STATE.bootstrap.exports = res.exports;
    renderContentViews();
    toast("Saved YouTube packaging & schedule!");
  } catch (err) {
    toast(err.message);
  }
}

async function generateThumbForSelectedExport() {
  if (!STATE.selectedExport) return toast("Select an export first.");
  const item = (STATE.bootstrap?.exports || []).find((x) => x.name === STATE.selectedExport);
  const headline = document.getElementById("insp-title")?.value?.trim() || item?.title || "ANIME SHORT";
  toast("Generating 1280×720 thumbnail...");
  try {
    await api("/api/studio/thumbnail", {
      method: "POST",
      body: JSON.stringify({
        headline,
        badge: "HINDI",
        accent_color: STATE.brandKit.accent_color || "#ff2d38",
        variant: "A",
        export_name: STATE.selectedExport,
      }),
    });
    await refreshBootstrap();
    toast("Attached 1280×720 thumbnail!");
  } catch (err) {
    toast(err.message);
  }
}

function downloadContentCsv() {
  const rows = [["Filename", "Title", "Mode", "Aspect", "Size_MB", "Safety_Score", "Scheduled_At", "YT_Status"]];
  for (const e of (STATE.bootstrap?.exports || [])) {
    rows.push([
      e.name,
      e.title,
      e.mode,
      e.aspect_ratio,
      e.size_mb,
      e.safety?.safety_score ?? "",
      e.scheduled_at || "",
      e.youtube_upload ? `${e.youtube_upload.privacy} (${e.youtube_upload.video_id})` : "Local",
    ]);
  }
  const csv = rows.map((r) => r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `zeromanahq_studio_content_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
  toast("Exported Content CSV");
}

async function uploadExportYT() {
  if (!STATE.selectedExport) return;
  try {
    const publish_at = (document.getElementById("insp-schedule")?.value || "").trim();
    await api("/api/upload/youtube", {
      method: "POST",
      body: JSON.stringify({ filename: STATE.selectedExport, privacy: "private", publish_at }),
    });
    toast(publish_at ? "Scheduling Private YouTube upload..." : "Uploading private to YouTube...");
    startJobPolling();
  } catch (err) {
    toast(err.message);
  }
}

async function uploadExportDrive() {
  if (!STATE.selectedExport) return;
  await api("/api/upload/drive", { method: "POST", body: JSON.stringify({ filename: STATE.selectedExport }) });
  toast("Backing up to Drive...");
  startJobPolling();
}

async function deleteExport() {
  if (!STATE.selectedExport) return;
  await api("/api/action", { method: "POST", body: JSON.stringify({ action: "delete_export", filename: STATE.selectedExport }) });
  STATE.selectedExport = null;
  await refreshBootstrap();
  toast("Export deleted");
}

async function checkYTStatus() {
  const id = document.getElementById("yt-check-id").value.trim();
  if (!id) return toast("Enter a YouTube video ID");
  const out = document.getElementById("yt-check-out");
  out.style.display = "block";
  out.textContent = JSON.stringify(await api(`/api/youtube/check/${encodeURIComponent(id)}`), null, 2);
}

async function loadTrends(refresh = false) {
  const q = document.getElementById("trend-q").value.trim();
  const data = await api(`/api/trends?query=${encodeURIComponent(q)}&refresh=${refresh}`);
  document.getElementById("trends-grid").innerHTML = data.results.map((r) => `
    <div class="trend-card">
      <img src="${escHtml(r.thumbnail)}" alt="" />
      <div class="trend-body">
        <span class="opp-badge">⚡ ${Number(r.opportunity_score || 75)} Opp Score</span>
        <div class="trend-title">${escHtml(r.title)}</div>
        <div class="muted">${escHtml(r.channel)} · ${Number(r.views || 0).toLocaleString()} views · ${escHtml(r.format)}</div>
        <button class="btn sm primary" onclick="sendToEditor('${escHtml(escJs(r.url))}', '${escHtml(escJs(r.title))}')">Use in Editor</button>
      </div>
    </div>
  `).join("");

  document.getElementById("formats-grid").innerHTML = data.proven_formats.map((f) => `
    <button class="action-tile" onclick="sendToEditor('', '${escHtml(escJs(f.sample_topic))}', '${f.id === "longform_recap" ? "longform-recap" : "ai-recreate"}')">
      <strong>${escHtml(f.name)}</strong>
      <span>Hook: "${escHtml(f.hook_formula)}"</span>
      <span>${escHtml(f.avg_retention_target)} · ${escHtml(f.copyright_safety)}</span>
    </button>
  `).join("");
}

function presetTrend(q) {
  document.getElementById("trend-q").value = q;
  loadTrends(true);
}

async function openSettings() {
  document.getElementById("settings-modal").classList.add("open");
  try {
    const cfg = await api("/api/mcp/config");
    const box = document.getElementById("mcp-config-json");
    if (box) box.value = JSON.stringify({ mcpServers: cfg.mcpServers }, null, 2);
  } catch (_) {}
}
function closeSettings() { document.getElementById("settings-modal").classList.remove("open"); }

async function copyMcpConfig() {
  const box = document.getElementById("mcp-config-json");
  if (!box || !box.value) return;
  try {
    await navigator.clipboard.writeText(box.value);
    toast("Copied MCP config to clipboard!");
  } catch (_) {
    box.select();
    document.execCommand("copy");
    toast("Copied MCP config!");
  }
}

async function saveSettings() {
  const res = await api("/api/env", {
    method: "POST",
    body: JSON.stringify({
      GEMINI_API_KEY: document.getElementById("set-gemini").value,
      GEMINI_MODEL: document.getElementById("set-model").value,
      HF_TOKEN: document.getElementById("set-hf-token")?.value || "",
      YTDLP_COOKIES_BROWSER: document.getElementById("set-cookies").value,
      CF_ACCOUNT_ID: document.getElementById("set-cf-id").value,
      CF_API_TOKEN: document.getElementById("set-cf-token").value,
      GOOGLE_CLIENT_ID: document.getElementById("set-g-id").value,
      GOOGLE_CLIENT_SECRET: document.getElementById("set-g-sec").value,
      GOOGLE_REFRESH_TOKEN: document.getElementById("set-g-ref").value,
      GOOGLE_STUDIO_REFRESH_TOKEN: document.getElementById("set-g-studio-ref").value,
    }),
  });
  renderEnvPills(res.env);
  closeSettings();
  toast("Settings saved");
}

async function runAction(action) {
  await api("/api/action", { method: "POST", body: JSON.stringify({ action }) });
  closeSettings();
  toast(`Started ${action}`);
  startJobPolling();
}

async function openExportFolder() {
  if (window.pywebview?.api?.open_export_folder) {
    try { await window.pywebview.api.open_export_folder(); return; } catch (_) {}
  }
  await api("/api/action", { method: "POST", body: JSON.stringify({ action: "open_folder" }) });
}

// Player event wiring
const playerEl = document.getElementById("ed-player");
playerEl.addEventListener("play", () => { document.getElementById("btn-play").textContent = "❚❚ Pause"; });
playerEl.addEventListener("pause", () => { document.getElementById("btn-play").textContent = "▶ Play"; });
playerEl.addEventListener("timeupdate", () => {
  const cur = playerEl.currentTime || 0;
  const dur = playerEl.duration || 0;
  document.getElementById("transport-time").textContent = `${fmtSec(cur)} / ${fmtSec(dur)}`;
  const tlTotal = Math.max(1, getTotalTimelineDuration());
  if (dur > 0) setPlayhead(Math.min(tlTotal, cur));
});

// Clipchamp Keyboard Shortcuts (when editor view is active and not typing in a field)
document.addEventListener("keydown", (e) => {
  const editorActive = document.getElementById("view-editor")?.classList.contains("active");
  if (!editorActive) return;
  const tag = (document.activeElement?.tagName || "").toUpperCase();
  if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      saveTimeline();
    }
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
    e.preventDefault();
    undoTimeline();
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
    e.preventDefault();
    redoTimeline();
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    saveTimeline();
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o") {
    e.preventDefault();
    openNativeMediaPicker();
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "e") {
    e.preventDefault();
    runRender();
  } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    toggleCopilotDrawer();
  } else if (e.code === "Space") {
    e.preventDefault();
    togglePlay();
  } else if (e.key.toLowerCase() === "s") {
    e.preventDefault();
    splitClipAtPlayhead();
  } else if (e.key === "Delete") {
    e.preventDefault();
    removeSegment(STATE.selectedClip);
  } else if (e.key === "ArrowLeft") {
    e.preventDefault();
    stepClip(-1);
  } else if (e.key === "ArrowRight") {
    e.preventDefault();
    stepClip(1);
  }
});

// ---------------------------------------------------------------------------
// Safe Sandboxed AI Copilot Chat (Cloud Brain + Local RTX 3050 Hands)
// ---------------------------------------------------------------------------
STATE.copilotChatHistory = [];

function toggleCopilotDrawer() {
  const el = document.getElementById("copilot-drawer");
  if (!el) return;
  el.classList.toggle("open");
  if (el.classList.contains("open")) {
    document.getElementById("copilot-input")?.focus();
  }
}

function _appendCopilotMsg(role, html) {
  const box = document.getElementById("copilot-messages");
  if (!box) return null;
  const wrap = document.createElement("div");
  wrap.className = `copilot-msg ${role}`;
  wrap.innerHTML = html;
  box.appendChild(wrap);
  box.scrollTop = box.scrollHeight;
  return wrap;
}

function _applyCopilotUiActions(actions) {
  for (const act of actions || []) {
    if (act.type !== "set_editor_state") continue;
    const a = act.args || {};
    if (a.aspect_ratio && document.getElementById("ed-aspect")) {
      document.getElementById("ed-aspect").value = a.aspect_ratio;
      onAspectChange();
    }
    if (a.mode && document.getElementById("ed-mode")) {
      document.getElementById("ed-mode").value = a.mode;
      onModeChange();
    }
    if (a.audio_mode && document.getElementById("ed-audio-mode")) {
      document.getElementById("ed-audio-mode").value = a.audio_mode;
      onConfigChange();
    }
    if (a.topic && document.getElementById("ed-topic")) {
      document.getElementById("ed-topic").value = a.topic;
      onConfigChange();
    }
    if (a.filter_preset) {
      STATE.filterPreset = a.filter_preset;
      renderPresetControls();
    }
    if (a.caption_style) {
      STATE.captionStyle = a.caption_style;
      renderPresetControls();
    }
  }
}

async function sendCopilotMessage(presetText) {
  const inp = document.getElementById("copilot-input");
  const text = (presetText || inp?.value || "").trim();
  if (!text) return;
  if (!presetText && inp) inp.value = "";

  _appendCopilotMsg("user", `<div class="copilot-bubble">${escHtml(text)}</div>`);
  STATE.copilotChatHistory.push({ role: "user", text });

  const thinkingEl = _appendCopilotMsg("bot", `<div class="copilot-bubble">Thinking...</div>`);
  try {
    const res = await api("/api/copilot/chat", {
      method: "POST",
      body: JSON.stringify({
        message: text,
        history: STATE.copilotChatHistory.slice(-6),
        editor_context: {
          aspect_ratio: document.getElementById("ed-aspect")?.value || "9:16",
          mode: document.getElementById("ed-mode")?.value || "remix-transform",
          topic: document.getElementById("ed-topic")?.value || "",
          source: document.getElementById("ed-source")?.value || "",
          clips: STATE.segments?.length || 0,
        },
      }),
    });
    if (thinkingEl) thinkingEl.remove();

    _applyCopilotUiActions(res.ui_actions);

    let html = `<div class="copilot-bubble">${escHtml(res.reply || "Done.")}<div class="muted" style="font-size:10px;margin-top:4px">${escHtml(res.brain || "")}</div></div>`;
    for (const tr of res.tool_results || []) {
      const summary = tr.result?.data ? JSON.stringify(tr.result.data).slice(0, 220) : JSON.stringify(tr.result || {}).slice(0, 220);
      html += `<div class="copilot-tool-card"><strong>✓ ${escHtml(tr.label || tr.tool)}</strong><div style="margin-top:2px;word-break:break-word">${escHtml(summary)}</div></div>`;
    }
    for (const pc of res.pending_confirmations || []) {
      const payloadJson = escHtml(JSON.stringify({ tool: pc.tool, args: pc.args || {} }));
      html += `
        <div class="copilot-confirm-card">
          <div><strong>⚠ Confirm: ${escHtml(pc.label || pc.tool)}</strong></div>
          <div class="muted" style="margin-top:2px">${escHtml(pc.warning || "")}</div>
          <div class="copilot-confirm-actions">
            <button class="btn primary sm" onclick='confirmCopilotAction(this, ${payloadJson})'>Confirm &amp; Run</button>
            <button class="btn sm" onclick="this.closest('.copilot-confirm-card').innerHTML='<span class=muted>Cancelled by user.</span>'">Cancel</button>
          </div>
        </div>`;
    }
    _appendCopilotMsg("bot", html);
    STATE.copilotChatHistory.push({ role: "assistant", text: res.reply || "" });
  } catch (err) {
    if (thinkingEl) thinkingEl.remove();
    _appendCopilotMsg("bot", `<div class="copilot-bubble">Error: ${escHtml(err.message)}</div>`);
  }
}

async function confirmCopilotAction(btn, payload) {
  const card = btn.closest(".copilot-confirm-card");
  if (card) card.innerHTML = `<span class="muted">Running ${escHtml(payload.tool)}...</span>`;
  try {
    const res = await api("/api/copilot/execute", {
      method: "POST",
      body: JSON.stringify({ tool: payload.tool, args: payload.args || {}, confirmed: true }),
    });
    if (res.queued_job_id || payload.tool === "render_video" || payload.tool === "auto_captions") {
      startJobPolling();
    }
    if (payload.tool === "clean_cache") {
      await refreshBootstrap();
    }
    if (card) card.innerHTML = `<strong>✓ Executed ${escHtml(payload.tool)}</strong>`;
    toast(`Copilot ran ${payload.tool}`);
  } catch (err) {
    if (card) card.innerHTML = `<span style="color:var(--red)">Failed: ${escHtml(err.message)}</span>`;
  }
}

renderPresetControls();
selectClip(0, false);
refreshBootstrap();
