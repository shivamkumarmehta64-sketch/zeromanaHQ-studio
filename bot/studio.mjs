#!/usr/bin/env node
// ANIMATION STUDIO orchestrator — 01 DIRECTOR → 02 WRITER → 03 DESIGN
// → 04 ANIMATE (Remotion SceneShort) → 05 EDIT (ffmpeg mux) → 06 PUBLISH.
// Safe by default: dry-run plan only. Add --tts (voice), --render (MP4),
// --live-drive (real Drive upload, needs rclone "gdrive" remote).
// Usage: node bot/studio.mjs [--rank N] [--idea "..."] [--tts] [--render] [--live-drive] [--dry-run]
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes(f.startsWith('--') ? f : '--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const run = (label, cmd, opts = {}) => {
  console.log('\n=== ' + label + ' ===');
  const r = spawnSync(cmd[0], cmd.slice(1), { stdio: 'inherit', ...opts });
  if (r.status !== 0 && !opts.optional) { console.log(label + ' failed (exit ' + r.status + '). Stopping.'); process.exit(r.status ?? 1); }
  return r.status;
};

mkdirSync('out', { recursive: true });
mkdirSync(join('out', 'remotion-temp'), { recursive: true });
process.env.TEMP = join(process.cwd(), 'out', 'remotion-temp');
process.env.TMP = process.env.TEMP;
process.env.OUTPUT_DIR = process.env.TEMP;

const rank = val('rank', '1');
const idea = val('idea', null);

// 01 DIRECTOR
{
  const a = ['bot/director.mjs', '--rank', rank];
  if (idea) a.push('--idea', idea);
  run('01 DIRECTOR', ['node', ...a]);
}
// 02 WRITER (+ Story Loop dopamine optimizer when present)
if (existsSync('bot/story-loop-optimizer.mjs')) {
  run('02 WRITER (Story Loop)', ['node', 'bot/story-loop-optimizer.mjs', '--rank', rank]);
} else {
  run('02 WRITER', ['node', 'bot/writer.mjs']);
}
const script = JSON.parse(readFileSync('out/script.json', 'utf8'));
// Always rebuild from planner for THIS rank — never inherit a stale job.json
// (the r2/r3 ledger bug: old Black Clover title/series stuck to every entry).
const roadmap = JSON.parse(readFileSync('data/roadmap.json', 'utf8'));
const bp = roadmap.blueprints.find(b => String(b.rank) === String(rank)) || roadmap.blueprints[0];
import { spawnSync as _ss } from 'node:child_process';
_ss('node', ['bot/planner.mjs', '--rank', rank], { stdio: 'inherit' });
const jobBase = existsSync('out/job.json') ? JSON.parse(readFileSync('out/job.json', 'utf8')) : {};
// Always suffix with the requested rank so batch runs never collide on job_id.
const jobId = 'zenkuro-' + new Date().toISOString().slice(0, 10) + '-r' + rank;
// Accents: hero/foe pair per rank (jobBase.accent is always planner #7c3aed —
// passing it as BOTH made fighters identical). Rank-mapped for contrast.
const ACCENTS = { 1: ['#FF2D38', '#7c3aed'], 2: ['#38bdf8', '#f97316'], 3: ['#a855f7', '#22c55e'] };
const [heroAccent, foeAccent] = ACCENTS[String(rank)] || ACCENTS['1'];
const job = { ...jobBase, job_id: jobId, series: bp.series, narration: script.narrationText, hook: script.scenesShort[0]?.narrator || jobBase.hook || '', title: jobBase.title || 'Animation Studio #Shorts', rights: 'original motion graphics only (Remotion code-authored scenes + original cast pack)', assets: ['original-motion-graphics', 'original-cast-pack'], musicNeeded: false, format: jobBase.format || '9:16 Short', accent: heroAccent, foeAccent };
import { writeFileSync } from 'node:fs';
writeFileSync('out/job.json', JSON.stringify(job, null, 2));

// 03 DESIGN
run('03 CHARACTER DESIGNER', ['node', 'bot/character-designer.mjs', '--ensure']);

// 02b TTS — voice chain: Kokoro (bot/tts-kokoro.py, exit 10 = unavailable)
// falls back to offline Windows TTS (bot/tts.ps1). Doctrine: Gemini→Kokoro.
let voiceWav = null;
if (has('--tts')) {
  voiceWav = join('out', jobId + '-voice.wav');
  const text = script.narrationText.slice(0, 300);
  let kokoroOk = false;
  if (!has('--windows-voice')) {
    const kr = spawnSync('python', ['bot/tts-kokoro.py', '--text', text, '--out', voiceWav], { stdio: 'inherit' });
    kokoroOk = kr.status === 0 && existsSync(voiceWav);
    if (!kokoroOk) console.log('Kokoro unavailable — falling back to Windows TTS.');
  }
  if (!kokoroOk) {
    const r = run('02b VOICE (TTS)', ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'bot/tts.ps1', '-Text', text, '-Out', voiceWav], { optional: true });
    if (r !== 0 || !existsSync(voiceWav)) voiceWav = null;
  }
} else console.log('\n=== 02b VOICE === skipped (add --tts)');

// 02c VOICE PAD — Editor muxes with -shortest, so a 14s voice trims a 19s
// Remotion render to 15.0s (the r2/r3 bug). Pad voice to the 19s contract
// with silence (apad + atrim) so Shorts land inside 16-22s.
if (voiceWav && existsSync(voiceWav)) {
  const padded = join('out', jobId + '-voice19.wav');
  const pr = spawnSync('ffmpeg', ['-y', '-i', voiceWav, '-af', 'apad=whole_dur=19', '-t', '19', '-ar', '44100', '-ac', '1', padded], { stdio: 'inherit' });
  if (pr.status === 0 && existsSync(padded)) { voiceWav = padded; console.log('voice padded to 19s: ' + padded); }
  else console.log('voice pad failed — keeping raw voice (duration may trim).');
}

// Rights gate before any render/upload
run('RIGHTS GATE', ['node', 'bot/rights-gate.mjs', 'out/job.json']);

// 04 ANIMATE
let clip = null;
const remotionDir = 'bot/remotion';
if (has('--render')) {
  console.log('\n=== 04 ANIMATOR ===');
  const propsPath = join('out', jobId + '-props.json');
  // Visual layer (your-winners style, original): AnimeShort versus fighters +
  // procedural effects over the ember plate. --motion forces plate-only
  // MotionShort; --no-motion forces flat SceneShort.
  const hasPlate = existsSync(join(remotionDir, 'public', 'ember.mp4'));
  const useAnime = !has('--no-motion') && !has('--motion');
  const useMotion = has('--motion') && hasPlate;
  const comp = useAnime ? 'AnimeShort' : useMotion ? 'MotionShort' : 'SceneShort';
  const props = useAnime
    ? { scenes: script.scenesShort, series: job.series, accent: heroAccent, foeAccent, bgSrc: hasPlate ? 'ember.mp4' : null, audioSrc: null, totalSec: 19 }
    : useMotion
    ? { scenes: script.scenesShort, series: job.series, accent: heroAccent, bgSrc: 'ember.mp4', audioSrc: null, totalSec: 19 }
    : { scenes: script.scenesShort, series: job.series, accent: heroAccent, audioSrc: null, totalSec: 19 };
  writeFileSync(propsPath, JSON.stringify(props));
  console.log('  composition: ' + comp + (comp === 'AnimeShort' ? ' (versus fighters + effects' + (hasPlate ? ' over ember plate)' : ', no plate)') : useMotion ? ' (ember plate bgSrc)' : ' (flat)'));
  clip = join('out', jobId + '-scene.mp4');
  const chrome = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
  const cliJs = join(process.cwd(), remotionDir, 'node_modules', '@remotion', 'cli', 'remotion-cli.js');
  // Chrome GPU flags via env var (Remotion reads CHROME_FLAGS from env)
  const chromeEnv = { ...process.env };
  chromeEnv.CHROME_FLAGS = '--ignore-gpu-blocklist --enable-gpu-rasterization --enable-oop-rasterization --enable-features=VizDisplayCompositor --disable-gpu-driver-bug-workarounds --disable-features=VizDisplayCompositorDrawQuad';
  const r = spawnSync(process.execPath, [cliJs, 'render', 'src/index.ts', comp, '..\\..\\' + clip.replaceAll('/', '\\'), '--props=..\\..\\' + propsPath.replaceAll('/', '\\'), '--browser-executable=' + chrome], { cwd: remotionDir, stdio: 'inherit', shell: false, env: chromeEnv });
  if (r.status !== 0 || !existsSync(clip)) { console.log('Animator render failed; continuing with plan only.'); clip = null; }
  else console.log('scene clip: ' + clip);
} else console.log('\n=== 04 ANIMATOR === skipped (add --render). Deps: ' + (existsSync(join(remotionDir, 'node_modules')) ? 'installed' : 'run cd bot/remotion; npm install'));

// 05 EDIT
let finalVideo = clip;
if (clip) {
  const eArgs = ['bot/editor.mjs', '--video', clip, '--job', 'out/job.json'];
  if (voiceWav) eArgs.push('--audio', voiceWav);
  if (has('--burn-captions')) eArgs.push('--burn-captions');
  if (!has('--no-hwenc')) eArgs.push('--hwenc');
  run('05 EDITOR', ['node', ...eArgs], { optional: true });
  const fin = join('out', jobId + '_final.mp4');
  if (existsSync(fin)) finalVideo = fin;
}

// Drive dry-run/live plan
{
  const target = finalVideo || 'out';
  const a = ['bot/drive-upload.mjs', target, '--folder', 'ZENKURO/Previews'];
  if (has('--live-drive')) a.push('--live');
  run('DRIVE (' + (has('--live-drive') ? 'LIVE' : 'DRY-RUN') + ')', ['node', ...a], { optional: true });
}

// 06 PUBLISH
run('06 PUBLISHER', ['node', 'bot/publisher.mjs', '--job', 'out/job.json', ...(finalVideo ? ['--video', finalVideo] : []), ...(has('--dry-run') ? ['--dry-run'] : []), ...(has('--force') ? ['--force'] : [])], { optional: true });

console.log('\nSTUDIO DONE. Job ' + jobId + ' | Idea: ' + (idea || job.hook) + ' | Next: approve preview in Drive → YouTube via youtube-public gate (never auto-publish).');
