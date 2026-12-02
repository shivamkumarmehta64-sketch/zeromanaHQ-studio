const STATE = {
  bootstrap: null,
  channel: null,
  trends: null,
  selectedExport: null,
  contentTab: "exports",
  segments: [
    { start_sec: 0, screen_text: "WAIT FOR THE TRUTH", voice_hindi: "सबने सोचा था ये एक आम लड़ाई है, लेकिन असली राज़ कुछ और था।", image_prompt: "Dark manga warrior with crimson eyes" },
    { start_sec: 3.4, screen_text: "NOBODY NOTICED THIS", voice_hindi: "ज़्यादातर लोगों ने इस सीन के पीछे का सबसे बड़ा सबूत मिस कर दिया।", image_prompt: "Close-up intense anime eyes" },
    { start_sec: 6.8, screen_text: "ZERO MANA POWER", voice_hindi: "बिना किसी ताकत के उसने वो कर दिखाया जो कोई सोच भी नहीं सकता था।", image_prompt: "Black greatsword with red lightning" },
    { start_sec: 10.2, screen_text: "THAT IS WHY", voice_hindi: "हार मानने से पहले ये बात याद रखना—और यही वजह है कि", image_prompt: "Epic anime silhouette rising in red aura" },
  ],
  jobTimer: null,
};

const TITLES = {
  dashboard: "Channel dashboard",
  editor: "Create & edit video",
  content: "Channel & studio content",
  trends: "Anime trends & hooks",
};

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3000);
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
  document.getElementById("page-title").textContent = TITLES[name] || "ZeroManaHQ Studio";
}

document.querySelectorAll(".nav-btn[data-view]").forEach((b) => {
  b.addEventListener("click", () => switchView(b.dataset.view));
});

async function refreshBootstrap() {
  const data = await api("/api/bootstrap");
  STATE.bootstrap = data;
  renderEnvPills(data.env);
  populateSourcesAndBgm(data.sources, data.bgm);
  renderDashboardLatest(data.exports);
  renderContentViews();
  if (data.storyboard?.segments?.length) loadStudyIntoEditor(data.storyboard, false);
  if (data.job?.running) startJobPolling();
  onConfigChange();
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
}

function populateSourcesAndBgm(sources, bgm) {
  const srcSel = document.getElementById("ed-source");
  const prevSrc = srcSel.value;
  srcSel.innerHTML = `<option value="">— Local RAW / Downloaded —</option>` +
    sources.map((s) => `<option value="${s.path}" data-preview="${s.preview_url}">${s.name} (${s.size_mb} MB)</option>`).join("");
  if (prevSrc) srcSel.value = prevSrc;

  const bgmSel = document.getElementById("ed-bgm");
  const prevBgm = bgmSel.value;
  bgmSel.innerHTML = `<option value="auto">Auto Ducking</option><option value="none">None</option>` +
    bgm.map((t) => `<option value="${t.name}">${t.name}</option>`).join("");
  if (prevBgm) bgmSel.value = prevBgm;
}

function renderDashboardLatest(exportsList) {
  const box = document.getElementById("dash-latest-box");
  if (!exportsList.length) {
    box.innerHTML = `<div class="muted">No exports yet. Click <strong>+ Create</strong> to make your first Short or 16:9 Recap.</div>`;
    return;
  }
  const top = exportsList[0];
  const qc = top.qc?.overall_score ?? "—";
  box.innerHTML = `
    ${top.thumb_url ? `<img src="${top.thumb_url}" alt="" />` : ""}
    <div style="font-weight:650">${top.title}</div>
    <div class="muted">${top.mode} · ${top.size_mb} MB · QC ${qc}/10 · Copyright ${top.safety.safety_score}/100 (${top.safety.grade})</div>
    <div class="btn-group">
      <button class="btn primary sm" onclick="STATE.selectedExport='${top.name}'; switchView('content'); selectExport('${top.name}')">Inspect &amp; Publish</button>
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
        <span>${f.franchise}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round((f.views / maxV) * 100)}%"></div></div>
        <span>${f.views.toLocaleString()}</span>
      </div>
    `).join("");

    document.getElementById("dash-insights").innerHTML = ch.insights.slice(0, 3).map((i) => `<li>${i}</li>`).join("");
    renderContentViews();
  } catch (err) {
    toast(`Channel sync failed: ${err.message}`);
  }
}

function quickLaunch(mode) {
  switchView("editor");
  document.getElementById("ed-mode").value = mode;
  onConfigChange();
}

function sendToEditor(url, topic, mode = "remix-transform") {
  switchView("editor");
  document.getElementById("ed-mode").value = mode;
  if (url) document.getElementById("ed-url").value = url;
  if (topic) document.getElementById("ed-topic").value = topic;
  onConfigChange();
  toast("Loaded into Create & Edit");
}

function onSourcePick() {
  const sel = document.getElementById("ed-source");
  const url = sel.options[sel.selectedIndex]?.dataset?.preview;
  if (url) document.getElementById("ed-player").src = url;
}

function previewLatest() {
  const list = STATE.bootstrap?.exports || [];
  if (list.length) document.getElementById("ed-player").src = list[0].video_url;
}

function renderSegments() {
  document.getElementById("segments-list").innerHTML = STATE.segments.map((s, i) => `
    <div class="seg-item">
      <div class="seg-head">
        <span>Beat #${i + 1}</span>
        <input type="text" value="${(s.screen_text || "").replace(/"/g, "&quot;")}" placeholder="KINETIC TEXT"
          oninput="STATE.segments[${i}].screen_text=this.value" style="max-width:240px" />
        <button class="btn danger sm" onclick="removeSegment(${i})">✕</button>
      </div>
      <div class="seg-body">
        <div>
          <label style="font-size:10px;color:var(--muted)">Cut (s)</label>
          <input type="number" step="0.2" value="${Number(s.start_sec || 0)}"
            oninput="STATE.segments[${i}].start_sec=parseFloat(this.value||0)" />
        </div>
        <textarea placeholder="Voiceover line..." oninput="STATE.segments[${i}].voice_hindi=this.value; onConfigChange()">${s.voice_hindi || ""}</textarea>
      </div>
    </div>
  `).join("");
}

function addSegment() {
  const last = STATE.segments.length ? Number(STATE.segments[STATE.segments.length - 1].start_sec || 0) + 3.4 : 0;
  STATE.segments.push({ start_sec: Number(last.toFixed(1)), screen_text: "NEXT TWIST", voice_hindi: "अगला सीन सब कुछ बदल देगा।", image_prompt: "Dark anime close up" });
  renderSegments();
  onConfigChange();
}

function removeSegment(i) {
  if (STATE.segments.length <= 1) return;
  STATE.segments.splice(i, 1);
  renderSegments();
  onConfigChange();
}

function updateMaskBox() {
  const z = document.getElementById("ed-mask").value;
  const box = document.getElementById("mask-box");
  if (z === "none") { box.style.display = "none"; return; }
  box.style.display = "block";
  box.style.top = z.startsWith("top") ? "14px" : "auto";
  box.style.bottom = z.startsWith("bottom") ? (z === "bottom-center" ? "50px" : "14px") : "auto";
  box.style.left = z.endsWith("left") ? "14px" : (z === "bottom-center" ? "50%" : "auto");
  box.style.right = z.endsWith("right") ? "14px" : "auto";
  box.style.transform = z === "bottom-center" ? "translateX(-50%)" : "none";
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
      }),
    });
    const pill = document.getElementById("ed-guard-pill");
    pill.textContent = `${audit.safety_score}/100 ${audit.grade}`;
    pill.className = `guard-pill ${audit.safety_score >= 85 ? "" : audit.safety_score >= 65 ? "warn" : "risk"}`;
  } catch (_) {}
}

function loadStudyIntoEditor(data, notify = true) {
  if (data.topic) document.getElementById("ed-topic").value = data.topic;
  if (data.watermark_mask_zone) document.getElementById("ed-mask").value = data.watermark_mask_zone;
  if (data.outro_trim_sec !== undefined) document.getElementById("ed-trim").value = data.outro_trim_sec;
  if (Array.isArray(data.segments) && data.segments.length) {
    STATE.segments = data.segments;
    renderSegments();
  }
  if (data.source_video) {
    const sel = document.getElementById("ed-source");
    for (const opt of sel.options) {
      if (opt.value === data.source_video) { sel.value = data.source_video; onSourcePick(); break; }
    }
  }
  if (data.study) {
    document.getElementById("study-note").innerHTML =
      `<strong>AI Study:</strong> ${data.study.hook_style || ""} · Mask: <strong>${data.watermark_mask_zone}</strong> · Trim: ${data.outro_trim_sec || 0}s`;
  }
  onConfigChange();
  if (notify) toast("AI Study applied to timeline");
}

async function runStudy() {
  const url = document.getElementById("ed-url").value.trim();
  const input_path = document.getElementById("ed-source").value.trim();
  const topic = document.getElementById("ed-topic").value.trim();
  if (!url && !input_path) return toast("Paste a URL or select a local file first.");
  await api("/api/study", { method: "POST", body: JSON.stringify({ url, input_path, topic }) });
  document.getElementById("console-drawer").open = true;
  toast("Studying video...");
  startJobPolling();
}

async function saveTimeline() {
  await api("/api/storyboard", {
    method: "POST",
    body: JSON.stringify({
      topic: document.getElementById("ed-topic").value.trim(),
      mode: document.getElementById("ed-mode").value,
      audio_mode: document.getElementById("ed-audio").value,
      bgm: document.getElementById("ed-bgm").value,
      mirror: document.getElementById("ed-mirror").checked,
      source_video: document.getElementById("ed-source").value.trim(),
      url: document.getElementById("ed-url").value.trim(),
      watermark_mask_zone: document.getElementById("ed-mask").value,
      outro_trim_sec: parseFloat(document.getElementById("ed-trim").value || "0"),
      segments: STATE.segments,
    }),
  });
  toast("Timeline saved");
}

async function runRender() {
  try {
    await saveTimeline();
    await api("/api/render", {
      method: "POST",
      body: JSON.stringify({
        topic: document.getElementById("ed-topic").value.trim(),
        mode: document.getElementById("ed-mode").value,
        audio_mode: document.getElementById("ed-audio").value,
        voice: document.getElementById("ed-voice").value,
        bgm: document.getElementById("ed-bgm").value,
        mirror: document.getElementById("ed-mirror").checked,
        url: document.getElementById("ed-url").value.trim(),
        source_video: document.getElementById("ed-source").value.trim(),
        watermark_mask_zone: document.getElementById("ed-mask").value,
        outro_trim_sec: parseFloat(document.getElementById("ed-trim").value || "0"),
        use_storyboard: true,
      }),
    });
    document.getElementById("console-drawer").open = true;
    toast("Rendering video...");
    startJobPolling();
  } catch (err) {
    toast(err.message);
  }
}

function startJobPolling() {
  if (STATE.jobTimer) clearInterval(STATE.jobTimer);
  const pill = document.getElementById("engine-status");
  const pTxt = document.getElementById("engine-status-text");
  const poll = async () => {
    try {
      const job = await api("/api/job");
      const pre = document.getElementById("job-log");
      pre.textContent = job.log || "";
      pre.scrollTop = pre.scrollHeight;
      document.getElementById("job-badge").textContent = `${job.action}: ${job.status}`;
      pill.className = `engine-status ${job.running ? "running" : job.status === "done" ? "done" : ""}`;
      pTxt.textContent = job.running ? `${job.action}...` : job.status;
      if (!job.running) {
        clearInterval(STATE.jobTimer);
        STATE.jobTimer = null;
        if (job.action === "study" && job.result) loadStudyIntoEditor(job.result, true);
        await refreshBootstrap();
        if (job.action === "render" && job.status === "done") {
          previewLatest();
          toast("Render complete!");
        }
      }
    } catch (_) {}
  };
  poll();
  STATE.jobTimer = setInterval(poll, 1400);
}

function switchContentTab(tab) {
  STATE.contentTab = tab;
  document.getElementById("tab-btn-exports").classList.toggle("active", tab === "exports");
  document.getElementById("tab-btn-channel").classList.toggle("active", tab === "channel");
  document.getElementById("content-tab-exports").style.display = tab === "exports" ? "grid" : "none";
  document.getElementById("content-tab-channel").style.display = tab === "channel" ? "block" : "none";
}

function renderContentViews() {
  const q = (document.getElementById("content-search").value || "").toLowerCase();
  const exportsList = (STATE.bootstrap?.exports || []).filter((e) => !q || e.title.toLowerCase().includes(q) || e.name.toLowerCase().includes(q));
  if (!STATE.selectedExport && exportsList.length) STATE.selectedExport = exportsList[0].name;

  document.getElementById("exports-tbody").innerHTML = exportsList.map((e) => {
    const qc = e.qc?.overall_score ?? "—";
    const status = e.youtube_upload ? `YT: ${e.youtube_upload.privacy}` : "Local";
    return `
      <tr class="clickable ${STATE.selectedExport === e.name ? "active" : ""}" onclick="selectExport('${e.name}')">
        <td><div class="video-cell">${e.thumb_url ? `<img src="${e.thumb_url}" alt="" />` : ""}<div><div style="font-weight:600">${e.title}</div><div class="muted">${e.size_mb} MB</div></div></div></td>
        <td>${e.mode}</td>
        <td>${qc}/10</td>
        <td><span class="badge ${e.safety.safety_score >= 85 ? "pass" : e.safety.safety_score >= 65 ? "warn" : "fail"}">${e.safety.safety_score}/100</span></td>
        <td>${status}</td>
      </tr>
    `;
  }).join("") || `<tr><td colspan="5" class="muted">No matching exports.</td></tr>`;

  if (STATE.selectedExport) selectExport(STATE.selectedExport, false);

  const chItems = (STATE.channel?.items || []).filter((i) => !q || i.title.toLowerCase().includes(q) || i.franchise.toLowerCase().includes(q));
  document.getElementById("channel-tbody").innerHTML = chItems.map((i) => `
    <tr>
      <td><a href="${i.url}" target="_blank" style="color:var(--text);text-decoration:none">${i.title}</a></td>
      <td>${i.type}</td>
      <td>${i.franchise}</td>
      <td><strong>${Number(i.views || 0).toLocaleString()}</strong></td>
      <td><button class="btn sm" onclick="sendToEditor('${i.url}', '${i.title.replace(/'/g, "\\'")}')">Remix</button></td>
    </tr>
  `).join("");
}

function selectExport(name, rerender = true) {
  STATE.selectedExport = name;
  const item = (STATE.bootstrap?.exports || []).find((x) => x.name === name);
  if (!item) return;
  document.getElementById("insp-player").src = item.video_url;
  document.getElementById("insp-meta").innerHTML = `<strong>${item.title}</strong><br/>${item.mode} · ${item.audio_mode} · QC ${item.qc?.overall_score ?? "—"}/10`;
  document.getElementById("insp-checks").innerHTML = item.safety.checks.map((c) => `
    <div class="chk-row"><span>${c.label}</span><span class="badge ${c.status}">${c.status}</span></div>
  `).join("");
  if (rerender) renderContentViews();
}

async function uploadExportYT() {
  if (!STATE.selectedExport) return;
  try {
    await api("/api/upload/youtube", { method: "POST", body: JSON.stringify({ filename: STATE.selectedExport, privacy: "private" }) });
    toast("Uploading private to YouTube...");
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
      <img src="${r.thumbnail}" alt="" />
      <div class="trend-body">
        <div class="trend-title">${r.title}</div>
        <div class="muted">${r.channel} · ${Number(r.views || 0).toLocaleString()} views · ${r.format}</div>
        <button class="btn sm primary" onclick="sendToEditor('${r.url}', '${r.title.replace(/'/g, "\\'")}')">Use in Editor</button>
      </div>
    </div>
  `).join("");

  document.getElementById("formats-grid").innerHTML = data.proven_formats.map((f) => `
    <button class="action-tile" onclick="sendToEditor('', '${f.sample_topic.replace(/'/g, "\\'")}', '${f.id === "longform_recap" ? "longform-recap" : "ai-recreate"}')">
      <strong>${f.name}</strong>
      <span>Hook: "${f.hook_formula}"</span>
      <span>${f.avg_retention_target} · ${f.copyright_safety}</span>
    </button>
  `).join("");
}

function presetTrend(q) {
  document.getElementById("trend-q").value = q;
  loadTrends(true);
}

function openSettings() { document.getElementById("settings-modal").classList.add("open"); }
function closeSettings() { document.getElementById("settings-modal").classList.remove("open"); }

async function saveSettings() {
  const res = await api("/api/env", {
    method: "POST",
    body: JSON.stringify({
      GEMINI_API_KEY: document.getElementById("set-gemini").value,
      GEMINI_MODEL: document.getElementById("set-model").value,
      YTDLP_COOKIES_BROWSER: document.getElementById("set-cookies").value,
      CF_ACCOUNT_ID: document.getElementById("set-cf-id").value,
      CF_API_TOKEN: document.getElementById("set-cf-token").value,
      GOOGLE_CLIENT_ID: document.getElementById("set-g-id").value,
      GOOGLE_CLIENT_SECRET: document.getElementById("set-g-sec").value,
      GOOGLE_REFRESH_TOKEN: document.getElementById("set-g-ref").value,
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
  await api("/api/action", { method: "POST", body: JSON.stringify({ action: "open_folder" }) });
}

renderSegments();
refreshBootstrap();
loadChannel(false);
loadTrends(false);
