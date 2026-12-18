#!/usr/bin/env node
/**
 * ZENKURO Clipper Bridge — connects danbuica/antigravity-clipper into Zenkuro Studio.
 * Usage:
 *   node bot/clipper-bridge.mjs --doctor
 *   node bot/clipper-bridge.mjs --analyze "<youtube-url-or-mp4>" [--mode lite|studio] [--clips 3] [--min-sec 20] [--max-sec 60]
 *   node bot/clipper-bridge.mjs --preview "<run-dir>" [--only 1]
 *   node bot/clipper-bridge.mjs --build "<run-dir>" [--only 1] [--watermark]
 *   node bot/clipper-bridge.mjs --list-runs
 */
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';

const CLIPPER_ROOT = resolve('02-WORK/tools/antigravity-clipper');
const ENGINE_DIR = join(CLIPPER_ROOT, 'engine');
const RUNS_DIR = join(CLIPPER_ROOT, 'runs');

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const has = f => args.includes('--' + f);

function runClipper(clipperArgs) {
  if (!existsSync(ENGINE_DIR)) {
    console.error(`Missing clipper engine at ${ENGINE_DIR}`);
    process.exit(1);
  }
  const hfCache = join(CLIPPER_ROOT, '.cache', 'hf');
  const tmpDir = join(CLIPPER_ROOT, '.cache', 'tmp');
  mkdirSync(hfCache, { recursive: true });
  mkdirSync(tmpDir, { recursive: true });
  const r = spawnSync('uv', ['run', '--project', ENGINE_DIR, 'clipper', ...clipperArgs], {
    cwd: CLIPPER_ROOT,
    env: { ...process.env, HF_HOME: hfCache, HF_HUB_CACHE: join(hfCache, 'hub'), TEMP: tmpDir, TMP: tmpDir, TMPDIR: tmpDir },
    stdio: 'inherit',
  });
  return r.status ?? 1;
}

export function listClipperRuns() {
  if (!existsSync(RUNS_DIR)) return [];
  const entries = readdirSync(RUNS_DIR, { withFileTypes: true }).filter(d => d.isDirectory());
  return entries
    .map(d => {
      const dir = join(RUNS_DIR, d.name);
      const files = readdirSync(dir);
      const mp4s = files
        .filter(f => f.toLowerCase().endsWith('.mp4'))
        .map(f => ({ name: f, size: statSync(join(dir, f)).size, path: join(dir, f) }));
      const digestPath = join(dir, 'digest.md');
      const summaryPath = join(dir, 'SUMMARY.md');
      const planPath = join(dir, 'clips_plan.json');
      return {
        id: d.name,
        dir,
        mtimeMs: statSync(dir).mtimeMs,
        hasDigest: existsSync(digestPath),
        hasPlan: existsSync(planPath),
        hasSummary: existsSync(summaryPath),
        digestPreview: existsSync(digestPath) ? readFileSync(digestPath, 'utf8').slice(0, 1800) : '',
        summaryPreview: existsSync(summaryPath) ? readFileSync(summaryPath, 'utf8').slice(0, 1800) : '',
        mp4s,
      };
    })
    .sort((a, b) => b.mtimeMs - a.mtimeMs);
}

if (import.meta.url === `file:///${process.argv[1].replace(/\\/g, '/')}` || process.argv[1]?.endsWith('clipper-bridge.mjs')) {
  if (has('list-runs')) {
    console.log(JSON.stringify(listClipperRuns(), null, 2));
    process.exit(0);
  }
  if (has('doctor')) {
    const code = runClipper(has('warmup') ? ['doctor', '--warmup'] : ['doctor']);
    process.exit(code);
  }
  const analyzeSrc = val('analyze', '');
  if (analyzeSrc) {
    const resolvedSrc = /^https?:\/\//i.test(analyzeSrc) ? analyzeSrc : resolve(analyzeSrc);
    const mode = val('mode', 'lite');
    const clips = val('clips', '3');
    const minSec = val('min-sec', '20');
    const maxSec = val('max-sec', '60');
    const code = runClipper(['analyze', resolvedSrc, '--mode', mode, '--clips', clips, '--min-sec', minSec, '--max-sec', maxSec]);
    process.exit(code);
  }
  const previewDir = val('preview', '');
  if (previewDir) {
    const only = val('only', '');
    const cArgs = ['preview', resolve(previewDir)];
    if (only) cArgs.push('--only', only);
    process.exit(runClipper(cArgs));
  }
  const buildDir = val('build', '');
  if (buildDir) {
    const absRun = resolve(buildDir);
    const only = val('only', '');
    const cArgs = ['build', absRun];
    if (only) cArgs.push('--only', only);
    const code = runClipper(cArgs);
    if (code !== 0) process.exit(code);
    if (has('watermark') && existsSync(absRun)) {
      mkdirSync('03-OUTPUT/final', { recursive: true });
      const mp4s = readdirSync(absRun).filter(f => f.toLowerCase().endsWith('.mp4'));
      for (const f of mp4s) {
        const src = join(absRun, f);
        const dst = join('03-OUTPUT/final', `zenkuro-clip-${basename(f, '.mp4')}_final.mp4`);
        const wm = spawnSync('ffmpeg', [
          '-y', '-v', 'error', '-i', src,
          '-vf', "drawtext=fontfile='C\\:/Windows/Fonts/arialbd.ttf':text='@ZenkuroAnime':fontsize=26:fontcolor=white@0.68:shadowcolor=black@0.75:shadowx=2:shadowy=2:x=930-tw:y=236",
          '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'copy', dst,
        ], { stdio: 'inherit' });
        if (wm.status !== 0) copyFileSync(src, dst);
        console.log(`EXPORTED CLIPPER SHORT -> ${dst}`);
      }
      spawnSync('node', ['bot/qa-report.mjs'], { stdio: 'inherit' });
    }
    process.exit(0);
  }
  console.log('Usage: node bot/clipper-bridge.mjs --doctor | --analyze <url-or-mp4> | --preview <runDir> | --build <runDir> | --list-runs');
}
