#!/usr/bin/env node
// ZENKURO end-to-end pipeline (safe by default):
//   planner → TTS (optional) → rights gate → Remotion render (optional) → Drive dry-run → queue
// Flags: --rank N  --date YYYY-MM-DD  --tts  --render  --live-drive  --still
// Default run uploads NOTHING and renders NOTHING_RENDER unless --render/--still given.
// Remotion render requires: cd bot/remotion && npm install (one time). See RUNBOOK.md.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes(f.startsWith('--') ? f : '--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const step = (label, fn) => { console.log('\n[' + label + ']'); return fn(); };

mkdirSync('out', { recursive: true });
// Remotion encodes via a temp dir; the harness temp path can vanish mid-render
// on this host, so pin TEMP/OUTPUT_DIR inside the workspace (verified fix).
mkdirSync(join('out', 'remotion-temp'), { recursive: true });
process.env.TEMP = join(process.cwd(), 'out', 'remotion-temp');
process.env.TMP = process.env.TEMP;
process.env.OUTPUT_DIR = process.env.TEMP;
const rank = val('rank', null);
const date = val('date', null);

step('1/6 PLAN', () => {
  const a = ['bot/planner.mjs'];
  if (rank) a.push('--rank', rank);
  if (date) a.push('--date', date);
  const r = spawnSync('node', a, { stdio: 'inherit' });
  if (r.status !== 0) process.exit(r.status ?? 1);
});
const job = JSON.parse(readFileSync('out/job.json', 'utf8'));

let audioRel = null;
if (has('--tts')) {
  step('2/6 TTS (offline Windows voice)', () => {
    const wav = join('out', job.job_id + '-voice.wav');
    const r = spawnSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'bot/tts.ps1', '-Text', job.narration, '-Out', wav], { stdio: 'inherit' });
    if (r.status === 0 && existsSync(wav)) { audioRel = wav; console.log('audio: ' + wav); }
    else console.log('TTS skipped/failed (continuing silent preview).');
  });
} else console.log('\n[2/6 TTS] skipped (add --tts for voiceover)');

step('3/6 RIGHTS GATE', () => {
  const r = spawnSync('node', ['bot/rights-gate.mjs', 'out/job.json'], { stdio: 'inherit' });
  if (r.status !== 0) { console.log('Pipeline stopped at rights gate.'); process.exit(2); }
});

const remotionDir = 'bot/remotion';
const installed = existsSync(join(remotionDir, 'node_modules'));
let rendered = null;
if (has('--render') || has('--still')) {
  step('4/6 RENDER (Remotion)', () => {
    if (!installed) { console.log('Remotion deps missing. Run once: cd bot/remotion; npm install'); return; }
    const still = has('--still') && !has('--render');
    const outFile = join('out', job.job_id + (still ? '.png' : '.mp4'));
    const props = JSON.stringify({ hook: job.hook, body: job.hook, series: job.series, accent: job.accent, audioSrc: null });
    const cmd = still
      ? ['exec', 'remotion', 'still', 'src/index.ts', job.composition, outFile, '--props=' + props]
      : ['exec', 'remotion', 'render', 'src/index.ts', job.composition, outFile, '--props=' + props];
    const r = spawnSync('npx', cmd, { cwd: remotionDir, stdio: 'inherit', shell: true });
    if (r.status === 0 && existsSync(outFile)) { rendered = outFile; console.log('rendered: ' + outFile); }
    else console.log('Render failed (see output above). Preview-only pipeline continues.');
  });
} else console.log('\n[4/6 RENDER] skipped (add --render for MP4, --still for poster frame)' + (installed ? '' : ' — deps not installed yet'));

step('5/6 DRIVE', () => {
  const target = rendered || 'out';
  const a = ['bot/drive-upload.mjs', target, '--folder', 'ZENKURO/Previews'];
  if (has('--live-drive')) a.push('--live');
  const r = spawnSync('node', a, { stdio: 'inherit' });
  console.log(has('--live-drive') ? 'Drive live attempt done (needs rclone remote "gdrive").' : 'Drive DRY-RUN only (add --live-drive after rclone config).');
  return r.status;
});

step('6/6 PUBLISH QUEUE', () => {
  const r = spawnSync('node', ['bot/publish-queue.mjs', 'out/job.json', rendered || 'out/preview.mp4'], { stdio: 'inherit' });
  if (r.status !== 0) console.log('Queue step failed.');
});
console.log('\nPIPELINE DONE (dry-run safe). Job: ' + job.job_id + ' | Next manual step: approve preview → Drive live → YouTube via youtube-public gate.');
