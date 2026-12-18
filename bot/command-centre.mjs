#!/usr/bin/env node
/**
 * ZENKURO Channel Command Centre & Production Management Server
 * Unifies:
 *   - 3M Story Topic Engine (bot/topic-engine.mjs + bot/bang-short.mjs)
 *   - YouTube Video Clipper (danbuica/antigravity-clipper via bot/clipper-bridge.mjs)
 *   - Production Output & QA Vault (03-OUTPUT/final, qa-report.json, upload-kits)
 *   - Publish Queue & YPP Readiness (data/publish-queue.json, data/roadmap.json)
 *
 * Usage:
 *   node bot/command-centre.mjs [--port 3847]
 */
import { spawn } from 'node:child_process';
import { createReadStream, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { basename, extname, join, resolve } from 'node:path';
import { listClipperRuns } from './clipper-bridge.mjs';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const PORT = Number(val('port', '3847'));
const HOST = '127.0.0.1';

const jobs = [];
let jobSeq = 1;

function safeJson(path, fallback) {
  try { return existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : fallback; }
  catch { return fallback; }
}

function launchJob(kind, label, cmd, cmdArgs) {
  const active = jobs.find(j => j.status === 'running');
  if (active && kind !== 'doctor' && kind !== 'qa') {
    return { error: `Another heavy job (#${active.id} ${active.label}) is currently running. Wait for it to finish.` };
  }
  const job = {
    id: jobSeq++,
    kind,
    label,
    command: [cmd, ...cmdArgs].join(' '),
    status: 'running',
    startedAt: new Date().toISOString(),
    finishedAt: null,
    exitCode: null,
    log: '',
  };
  jobs.unshift(job);
  if (jobs.length > 25) jobs.pop();

  const child = spawn(cmd, cmdArgs, { stdio: ['ignore', 'pipe', 'pipe'] });
  const append = chunk => {
    job.log = (job.log + chunk.toString()).slice(-12000);
  };
  child.stdout.on('data', append);
  child.stderr.on('data', append);
  child.on('close', code => {
    job.status = code === 0 ? 'done' : 'failed';
    job.exitCode = code ?? 1;
    job.finishedAt = new Date().toISOString();
  });
  return { job };
}

function getChannelBaseline() {
  const rows = safeJson('analysis/channel-shorts-full.json', []);
  const list = Array.isArray(rows) ? rows : (rows.shorts || rows.videos || []);
  if (!list.length) return { total: 0, medianViews: 0, topWinners: [] };
  const sorted = [...list].sort((a, b) => Number(b.view_count || 0) - Number(a.view_count || 0));
  const views = sorted.map(r => Number(r.view_count || 0)).sort((a, b) => a - b);
  const median = views[Math.floor(views.length / 2)] || 0;
  return {
    total: list.length,
    medianViews: median,
    topWinners: sorted.slice(0, 5).map(r => ({
      title: r.title,
      views: Number(r.view_count || 0),
      multiple: median > 0 ? +(Number(r.view_count || 0) / median).toFixed(1) : 0,
      duration: r.duration,
    })),
  };
}

function getOutputs() {
  const finalDir = resolve('03-OUTPUT/final');
  const qa = safeJson('03-OUTPUT/qa-report.json', { files: [] });
  const qaMap = new Map((qa.files || []).map(f => [f.file, f]));
  if (!existsSync(finalDir)) return [];
  return readdirSync(finalDir)
    .filter(f => f.toLowerCase().endsWith('.mp4'))
    .map(f => {
      const full = join(finalDir, f);
      const st = statSync(full);
      const stem = f.replace(/_final\.mp4$/i, '').replace(/\.mp4$/i, '');
      const posterFile = `${stem}.png`;
      const hasPoster = existsSync(join('03-OUTPUT/posters', posterFile));
      const kitPath = join('03-OUTPUT/upload-kits', `upload-${stem}.md`);
      const kitText = existsSync(kitPath) ? readFileSync(kitPath, 'utf8') : '';
      const q = qaMap.get(f) || null;
      return {
        file: f,
        stem,
        sizeMb: +(st.size / (1024 * 1024)).toFixed(1),
        mtimeMs: st.mtimeMs,
        updatedAt: new Date(st.mtimeMs).toISOString(),
        videoUrl: `/media/final/${encodeURIComponent(f)}`,
        posterUrl: hasPoster ? `/media/poster/${encodeURIComponent(posterFile)}` : null,
        qa: q ? { verdict: q.verdict, durationSec: q.durationSec, fps: q.fps, checks: q.checks } : null,
        uploadKit: kitText,
      };
    })
    .sort((a, b) => b.mtimeMs - a.mtimeMs);
}

function buildState() {
  const topicsCat = safeJson('data/story-topics-3m.json', { topics: [] });
  const auditList = safeJson('out/topics-3m-audit.json', []);
  const auditMap = new Map(auditList.map(a => [a.id, a]));
  const topics = (topicsCat.topics || []).map(t => ({ ...t, audit: auditMap.get(t.id) || null }));
  const clipperStyle = safeJson('02-WORK/tools/antigravity-clipper/style.json', {});
  const outputs = getOutputs();
  const qaPass = outputs.filter(o => o.qa?.verdict === 'PASS').length;
  const archiveCount = existsSync('02-WORK/archive/final-drafts') ? readdirSync('02-WORK/archive/final-drafts').length : 0;
  const charSets = existsSync('01-INPUT/characters') ? readdirSync('01-INPUT/characters', { withFileTypes: true }).filter(d => d.isDirectory()).length : 0;
  return {
    now: new Date().toISOString(),
    channelBaseline: getChannelBaseline(),
    roadmap: safeJson('data/roadmap.json', {}),
    queue: safeJson('data/publish-queue.json', []),
    topics,
    outputs,
    organizing: {
      inputCharacters: charSets,
      workArchivedDrafts: archiveCount,
      outputFinalPass: qaPass,
      outputTotal: outputs.length,
      uploadKits: existsSync('03-OUTPUT/upload-kits') ? readdirSync('03-OUTPUT/upload-kits').length : 0,
      posters: existsSync('03-OUTPUT/posters') ? readdirSync('03-OUTPUT/posters').length : 0,
    },
    staffing: [
      { id: '01-DIRECTOR', role: 'Planning & Storyboard', script: 'bot/director.mjs + bot/topic-engine.mjs', status: 'active', model: 'yt-viral + hookscore.py' },
      { id: '02-WRITER', role: '6-Turn Dialogue & Hook Scripting', script: 'bot/writer.mjs + bot/story-loop-optimizer.mjs', status: 'active', model: '6-Beat Story Arc' },
      { id: '03-CHARACTER', role: 'Character Stills & Provenance', script: 'bot/anime-search.mjs', status: 'active', model: 'AniList + Anime Wiki' },
      { id: '04-ANIMATOR', role: '9:16 Motion Stage Renderer', script: 'bot/bang-short.mjs', status: 'active', model: 'GSAP + Chrome CDP 30fps' },
      { id: '05-CLIPPER', role: 'YouTube Video -> 9:16 Shorts', script: 'bot/clipper-bridge.mjs', status: 'active', model: 'antigravity-clipper + faster-whisper' },
      { id: '06-EDITOR', role: 'Multi-Voice TTS & -14 LUFS Mix', script: 'bot/tts-dialogue.py + bot/editor.mjs', status: 'active', model: 'Kokoro-82M + NVENC' },
      { id: '07-CONTROLLER', role: 'QA, Rights & Mobile Safe-Zone', script: 'bot/qa-report.mjs + bot/rights-gate.mjs', status: 'active', model: '1080x1920 + title-auditor' },
      { id: '08-PUBLISHER', role: 'Manual Approval & Upload Kits', script: 'data/publish-queue.json', status: 'gated', model: 'youtube-public human gate' },
    ],
    stats: {
      totalOutputs: outputs.length,
      qaPass,
      topicsReady: topics.length,
      clipperRuns: listClipperRuns().length,
      runningJobs: jobs.filter(j => j.status === 'running').length,
    },
    clipper: {
      installed: existsSync('02-WORK/tools/antigravity-clipper/engine/.venv'),
      style: clipperStyle,
      runs: listClipperRuns(),
    },
    jobs,
  };
}

function readBody(req) {
  return new Promise((res, rej) => {
    let raw = '';
    req.on('data', c => { raw += c; if (raw.length > 1e6) req.destroy(); });
    req.on('end', () => {
      try { res(raw ? JSON.parse(raw) : {}); }
      catch (e) { rej(e); }
    });
    req.on('error', rej);
  });
}

function serveVideoRange(req, res, filePath) {
  if (!existsSync(filePath)) { res.writeHead(404); res.end('Not found'); return; }
  const stat = statSync(filePath);
  const range = req.headers.range;
  if (range) {
    const [sStr, eStr] = range.replace(/bytes=/, '').split('-');
    const start = parseInt(sStr, 10);
    const end = eStr ? parseInt(eStr, 10) : stat.size - 1;
    res.writeHead(206, {
      'Content-Range': `bytes ${start}-${end}/${stat.size}`,
      'Accept-Ranges': 'bytes',
      'Content-Length': end - start + 1,
      'Content-Type': 'video/mp4',
    });
    createReadStream(filePath, { start, end }).pipe(res);
  } else {
    res.writeHead(200, { 'Content-Length': stat.size, 'Content-Type': 'video/mp4', 'Accept-Ranges': 'bytes' });
    createReadStream(filePath).pipe(res);
  }
}

const sendJson = (res, status, obj) => {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(obj));
};

const server = createServer(async (req, res) => {
  const url = new URL(req.url || '/', `http://${HOST}:${PORT}`);
  const p = url.pathname;

  if (req.method === 'GET' && (p === '/' || p === '/index.html')) {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(readFileSync('index.html', 'utf8'));
    return;
  }
  if (req.method === 'GET' && p === '/api/state') {
    return sendJson(res, 200, buildState());
  }
  if (req.method === 'GET' && p.startsWith('/media/final/')) {
    const name = basename(decodeURIComponent(p.slice('/media/final/'.length)));
    return serveVideoRange(req, res, resolve('03-OUTPUT/final', name));
  }
  if (req.method === 'GET' && p.startsWith('/media/poster/')) {
    const name = basename(decodeURIComponent(p.slice('/media/poster/'.length)));
    const fp = resolve('03-OUTPUT/posters', name);
    if (!existsSync(fp)) { res.writeHead(404); res.end('Not found'); return; }
    res.writeHead(200, { 'Content-Type': extname(fp) === '.png' ? 'image/png' : 'image/jpeg' });
    return createReadStream(fp).pipe(res);
  }
  if (req.method === 'GET' && p.startsWith('/media/clip/')) {
    const rest = p.slice('/media/clip/'.length).split('/').map(s => basename(decodeURIComponent(s)));
    if (rest.length !== 2) { res.writeHead(400); res.end('Bad path'); return; }
    return serveVideoRange(req, res, resolve('02-WORK/tools/antigravity-clipper/runs', rest[0], rest[1]));
  }

  if (req.method === 'POST' && p === '/api/jobs/topic') {
    const body = await readBody(req);
    const topicId = String(body.topicId || '').trim();
    if (!topicId) return sendJson(res, 400, { error: 'topicId required' });
    const out = launchJob('topic-render', `Render 50s+ Story (${topicId})`, 'node', ['bot/bang-short.mjs', '--topic', topicId, '--tts']);
    return sendJson(res, out.error ? 409 : 202, out);
  }
  if (req.method === 'POST' && p === '/api/jobs/clip-analyze') {
    const body = await readBody(req);
    const src = String(body.source || '').trim();
    if (!src) return sendJson(res, 400, { error: 'YouTube URL or local MP4 path required' });
    const mode = body.mode === 'studio' ? 'studio' : 'lite';
    const clips = String(Math.max(1, Math.min(10, Number(body.clips || 3))));
    const minSec = String(Math.max(10, Math.min(55, Number(body.minSec || 25))));
    const maxSec = String(Math.max(20, Math.min(60, Number(body.maxSec || 55))));
    const out = launchJob('clip-analyze', `Clipper Analyze (${mode})`, 'node', [
      'bot/clipper-bridge.mjs', '--analyze', src, '--mode', mode, '--clips', clips, '--min-sec', minSec, '--max-sec', maxSec,
    ]);
    return sendJson(res, out.error ? 409 : 202, out);
  }
  if (req.method === 'POST' && p === '/api/jobs/clip-build') {
    const body = await readBody(req);
    const runId = basename(String(body.runId || '').trim());
    if (!runId) return sendJson(res, 400, { error: 'runId required' });
    const runDir = join('02-WORK/tools/antigravity-clipper/runs', runId);
    if (!existsSync(runDir)) return sendJson(res, 404, { error: 'Run folder not found' });
    const bArgs = ['bot/clipper-bridge.mjs', '--build', runDir];
    if (body.watermark !== false) bArgs.push('--watermark');
    const out = launchJob('clip-build', `Clipper Build (${runId})`, 'node', bArgs);
    return sendJson(res, out.error ? 409 : 202, out);
  }
  if (req.method === 'POST' && p === '/api/jobs/clip-doctor') {
    const out = launchJob('doctor', 'Clipper Doctor Check', 'node', ['bot/clipper-bridge.mjs', '--doctor']);
    return sendJson(res, 202, out);
  }
  if (req.method === 'POST' && p === '/api/jobs/qa') {
    const out = launchJob('qa', 'Run Full Output QA Audit', 'node', ['bot/qa-report.mjs']);
    return sendJson(res, 202, out);
  }
  if (req.method === 'POST' && p === '/api/queue/add') {
    const body = await readBody(req);
    const q = safeJson('data/publish-queue.json', []);
    q.unshift({
      job_id: body.stem || body.file || `zenkuro-${Date.now()}`,
      series: body.series || 'Zenkuro Anime',
      format: body.format || '9:16 Short',
      title: body.title || body.file || 'Untitled #Shorts',
      video: `03-OUTPUT/final/${basename(String(body.file || ''))}`,
      status: 'queued-awaiting-youtube-public-approval',
      driveFolder: 'ZENKURO/Previews',
      createdAt: new Date().toISOString(),
      gate: 'Upload manually in YouTube Studio after preview approval. Never auto-publish.',
    });
    mkdirSync('data', { recursive: true });
    writeFileSync('data/publish-queue.json', JSON.stringify(q, null, 2));
    return sendJson(res, 200, { ok: true, queue: q });
  }
  if (req.method === 'POST' && p === '/api/queue/status') {
    const body = await readBody(req);
    const q = safeJson('data/publish-queue.json', []);
    const idx = Number(body.index);
    if (Number.isInteger(idx) && idx >= 0 && idx < q.length && body.status) {
      q[idx].status = String(body.status);
      q[idx].updatedAt = new Date().toISOString();
      writeFileSync('data/publish-queue.json', JSON.stringify(q, null, 2));
      return sendJson(res, 200, { ok: true, queue: q });
    }
    return sendJson(res, 400, { error: 'Invalid index or status' });
  }

  res.writeHead(404);
  res.end('Not found');
});

server.listen(PORT, HOST, () => {
  console.log(`ZENKURO Command Centre listening at http://${HOST}:${PORT}`);
});
