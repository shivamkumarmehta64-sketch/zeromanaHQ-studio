#!/usr/bin/env node
// ZENKURO healthcheck — one PASS/FAIL sweep before you trust the studio today.
// Checks: node, ffmpeg/ffprobe, rclone, zones, junctions, Remotion deps,
// Chrome, data JSON validity, ledger/caps, OUTPUT finals, inbox drops,
// GPU hardware acceleration (NVENC/NVDEC/CUDA filters).
// Exit 0 = all critical pass (warnings allowed), 1 = critical failure.
// Usage: node bot/healthcheck.mjs [--json]
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync, lstatSync } from 'node:fs';
import { join } from 'node:path';

const JSON_OUT = process.argv.includes('--json');
const FORCE = process.argv.includes('--force');
const checks = [];
const add = (name, ok, detail, critical = true) => checks.push({ name, ok, detail, critical });

// Tools
add('node', !!process.execPath, process.version);
for (const t of ['ffmpeg', 'ffprobe']) {
  const r = spawnSync(t, ['-version'], { encoding: 'utf8' });
  add(t, r.status === 0, r.status === 0 ? (r.stdout || '').split('\n')[0] : 'not on PATH');
}
const rc = spawnSync('rclone', ['version'], { encoding: 'utf8' });
add('rclone', rc.status === 0, rc.status === 0 ? (rc.stdout || '').split('\n')[0] : 'not on PATH (Drive live needs it)', false);
try {
  const rem = spawnSync('rclone', ['listremotes'], { encoding: 'utf8' });
  const names = ((rem.stdout || '') + '').trim();
  add('rclone remote "gdrive"', !!names, names ? 'configured: ' + names.replace(/\n/g, ', ') : 'NOT configured — run: rclone config (sign in @ZenkuroAnime Gmail)', false);
} catch { add('rclone remote "gdrive"', false, 'could not query', false); }

// GPU hardware acceleration
const nv = spawnSync('nvidia-smi', ['--query-gpu=name,driver_version,memory.total,memory.free,memory.used,utilization.gpu,utilization.memory,temperature.gpu', '--format=csv,noheader'], { encoding: 'utf8' });
if (nv.status === 0) {
  const gpuInfo = nv.stdout.trim().split(',').map(s => s.trim());
  add('GPU RTX 3050', true, gpuInfo[0] + ' | ' + gpuInfo[1] + ' | ' + gpuInfo[2] + ' MiB total | ' + gpuInfo[3] + ' MiB free | ' + gpuInfo[6] + '°C', false);
} else {
  add('GPU RTX 3050', false, 'nvidia-smi not found — GPU acceleration unavailable', false);
}
// FFmpeg hardware encoders/decoders
for (const enc of ['h264_nvenc', 'hevc_nvenc', 'av1_nvenc']) {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-encoders'], { encoding: 'utf8' });
  const hasEnc = r.status === 0 && r.stdout.includes(enc);
  add('FFmpeg ' + enc, hasEnc, hasEnc ? 'available' : 'not available — CPU fallback', false);
}
for (const dec of ['h264_cuvid', 'hevc_cuvid', 'av1_cuvid']) {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-decoders'], { encoding: 'utf8' });
  const hasDec = r.status === 0 && r.stdout.includes(dec);
  add('FFmpeg ' + dec, hasDec, hasDec ? 'available' : 'not available — CPU fallback', false);
}
// FFmpeg CUDA filters
const rF = spawnSync('ffmpeg', ['-hide_banner', '-filters'], { encoding: 'utf8' });
const fOut = rF.status === 0 ? rF.stdout : '';
const cuFilters = ['scale_cuda', 'overlay_cuda', 'pad_cuda', 'colorspace_cuda', 'chromakey_cuda', 'hwupload_cuda', 'hwdownload'];
cuFilters.forEach(f => {
  const hasF = fOut.includes(f);
  add('FFmpeg filter ' + f, hasF, hasF ? 'available' : 'not available — CPU fallback', false);
});

// Zones + junctions
for (const z of ['01-INPUT/raw-video', '01-INPUT/style-reference', '01-INPUT/audio', '02-WORK/work', '03-OUTPUT/final', '03-OUTPUT/previews']) {
  add('zone ' + z, existsSync(z), existsSync(z) ? readdirSync(z).length + ' entries' : 'MISSING');
}
for (const [link, target] of [['out', '02-WORK/work'], ['analysis', '01-INPUT/style-reference']]) {
  let ok = false, detail = 'missing';
  try { const s = lstatSync(link); ok = s.isSymbolicLink(); detail = ok ? 'junction → ' + target : 'exists but NOT a junction (files would duplicate)'; } catch { /* missing */ }
  add('junction ' + link, ok, detail);
}

// Deps + browser
add('Remotion deps', existsSync('bot/remotion/node_modules'), existsSync('bot/remotion/node_modules') ? 'installed' : 'run: cd bot/remotion; npm install');
add('Chrome (render)', existsSync('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'), 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe');
add('Edge (fallback)', existsSync('C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'), '');

// Data validity
for (const f of ['data/roadmap.json', 'data/performance-ledger.json', 'data/animation-studio.json', 'data/publish-queue.json', 'data/rights_manifest.json', 'data/characters/zenkuro-cast.json']) {
  let ok = false, detail = 'missing';
  if (existsSync(f)) { try { JSON.parse(readFileSync(f, 'utf8')); ok = true; detail = 'valid JSON'; } catch (e) { detail = 'INVALID: ' + e.message; } }
  add('data ' + f, ok, detail);
}

// Ledger + caps
try {
  const led = JSON.parse(readFileSync('data/performance-ledger.json', 'utf8'));
  const today = new Date().toISOString().slice(0, 10);
  const n = (led.entries || []).filter(e => (e.createdAt || '').startsWith(today)).length;
  add('Publisher caps today', n < 3 || FORCE, n + '/3 used (hard cap 3/day)' + (FORCE ? ' — FORCE bypass' : ''));
} catch { add('Publisher caps today', false, 'ledger unreadable'); }

// Outputs
const finals = existsSync('03-OUTPUT/final') ? readdirSync('03-OUTPUT/final').filter(f => /\.mp4$/i.test(f)) : [];
add('OUTPUT finals present', finals.length > 0, finals.length ? finals.join(', ') : 'none yet — run: node bot/studio.mjs --tts --render --burn-captions', false);

// Env (presence only, never values)
add('YOUTUBE_API_KEY (harvest --fetch)', !!process.env.YOUTUBE_API_KEY, process.env.YOUTUBE_API_KEY ? 'set' : 'unset — planning mode only', false);

const critFail = checks.filter(c => c.critical && !c.ok).length;
const warn = checks.filter(c => !c.critical && !c.ok).length;
if (JSON_OUT) {
  console.log(JSON.stringify({ at: new Date().toISOString(), criticalFailures: critFail, warnings: warn, checks }, null, 2));
} else {
  console.log('ZENKURO HEALTHCHECK — ' + new Date().toISOString());
  checks.forEach(c => console.log((c.ok ? 'PASS' : (c.critical ? 'FAIL' : 'WARN')) + '  ' + c.name.padEnd(38) + ' ' + c.detail));
  console.log('\nResult: ' + critFail + ' critical failure(s), ' + warn + ' warning(s).' + (critFail ? ' Fix FAILs above before producing.' : ' Studio ready.'));
}
process.exit(critFail ? 1 : 0);
