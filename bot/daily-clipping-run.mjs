#!/usr/bin/env node
// ZENKURO daily clipping run — THE one-command automation for the legal pipeline:
//   Watch (analyze TREND patterns from reference videos you own/license)
//     → Story Loop optimizer (Stakes → Question → Head Fake → Re-hook)
//     → studio (Director → Writer/Loop → Kokoro/Windows TTS → Rights Gate
//               → MotionShort ember render → Editor mux + captions)
//     → QA report → upload package (manual YouTube Studio gate)
// LAW: reference videos are analyzed for STRUCTURE ONLY (hook timing,
// resets, caption rhythm). Nothing from them is rendered or uploaded.
// Final visuals are original Remotion graphics; music is licensed-only
// (verified row in data/rights_manifest.json) or silent voice bed.
// Usage: node bot/daily-clipping-run.mjs [--ranks 1,2,3] [--ref <video-or-url>]
//        [--render] [--tts] [--burn-captions] [--skip-watch]
// Default: plan-only (no render). Add --render --tts --burn-captions to produce.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const today = new Date().toISOString().slice(0, 10);
mkdirSync('clips/metadata', { recursive: true });
mkdirSync('clips/analysis', { recursive: true });

const report = { day: today, startedAt: new Date().toISOString(), steps: {}, produced: [] };
const run = (label, cmd, opts = {}) => {
  console.log('\n===== ' + label + ' =====');
  const r = spawnSync(cmd[0], cmd.slice(1), { stdio: 'inherit', ...opts });
  console.log(label + ' exit: ' + r.status);
  report.steps[label] = r.status;
  return r.status;
};

// 0) HEALTH — never produce on a broken studio
report.steps.healthcheck = run('0/5 HEALTHCHECK', ['node', 'bot/healthcheck.mjs']);
if (report.steps.healthcheck !== 0) {
  console.log('Healthcheck critical failure — fix FAILs above, then re-run.');
  process.exit(1);
}

// 1) WATCH — pattern extraction from a reference video (structure only).
// Uses the installed Watch skill script when present; harmless --skip-watch.
const ref = val('ref', null);
if (has('skip-watch')) {
  console.log('\n===== 1/5 WATCH (pattern analysis) ===== skipped (--skip-watch)');
} else if (ref) {
  const watchScript = join(process.env.USERPROFILE || '', '.agents', 'skills', 'watch', 'scripts');
  const candidates = [
    join(watchScript, 'watch.mjs'), join(watchScript, 'watch.ps1'),
    join(watchScript, 'download.ps1'), join(watchScript, 'download.py'),
  ].find(p => existsSync(p));
  if (candidates) {
    console.log('\n===== 1/5 WATCH (pattern analysis) ===== ' + candidates);
    const isPs = candidates.endsWith('.ps1');
    const cmd = isPs
      ? ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', candidates, '-Url', ref, '-OutDir', 'clips/analysis']
      : ['node', candidates, ref, '--out-dir', 'clips/analysis'];
    report.steps.watch = run('WATCH', cmd, { optional: true });
  } else {
    // Fallback: raw yt-dlp frames+info for pattern timing (no audio reuse)
    console.log('\n===== 1/5 WATCH (yt-dlp pattern probe) =====');
    report.steps.watch = run('YT-DLP PROBE', ['yt-dlp', '--dump-single-json', '--no-playlist', ref], { optional: true });
  }
  console.log('  Patterns to carry into scripts: hook in first 1.7s, visual reset 2.2-3.8s, caption-safe zone, loopable tail. Footage/audio from the reference is NEVER reused.');
} else {
  console.log('\n===== 1/5 WATCH ===== no --ref given; using roadmap blueprints + Story Loop only (pass --ref "<url-or-local-video>" to analyze a trend).');
}

// 2) PRODUCE — batch studio over the day's ranks
const ranks = val('ranks', '1,2,3');
const studioExtra = [];
if (has('tts')) studioExtra.push('--tts');
if (has('render')) studioExtra.push('--render');
if (has('burn-captions')) studioExtra.push('--burn-captions');
  if (!has('--no-hwenc')) studioExtra.push('--hwenc');
report.steps.produce = run('2/5 PRODUCE ranks ' + ranks, ['node', 'bot/batch.mjs', '--ranks', ranks, ...studioExtra]);

// 3) STORY-LOOP AUDIT — every produced script must chain all 4 steps
report.steps.storyLoop = run('3/5 STORY-LOOP CHECK', ['node', 'bot/story-loop-optimizer.mjs', '--rank', ranks.split(',')[0].trim()]);

// 4) QA — spec-check 03-OUTPUT/final (1080x1920@30, 16-22s, audio, non-black frames)
report.steps.qa = run('4/5 QA', ['node', 'bot/qa-report.mjs']);

// 5) UPLOAD PACKAGES — copy-paste kits for manual YouTube Studio upload
report.steps.uploadPackage = run('5/5 UPLOAD PACKAGES', ['node', 'bot/upload-package.mjs'], { optional: true });

report.finishedAt = new Date().toISOString();
report.nextManual = 'Watch 03-OUTPUT/final/*_final.mp4 end-to-end → approve → manual YouTube Studio upload (youtube-public gate). Then set youtubeId in data/performance-ledger.json.';
const reportPath = join('clips', 'metadata', 'run-' + today + '.json');
writeFileSync(reportPath, JSON.stringify(report, null, 2));
console.log('\n===== DONE =====');
console.log('Run report: ' + reportPath);
console.log('Watch: 03-OUTPUT/final/ | ' + report.nextManual);
