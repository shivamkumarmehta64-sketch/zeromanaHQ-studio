#!/usr/bin/env node
// ZENKURO daily driver — ONE command for the whole day:
//   inbox check → stock-pack plan → studio run(s) → harvest plan → day report.
// Safe by default (plan-only). Flags pass through to studio/batch:
//   --render --tts --burn-captions --live-drive --rank N --ranks 1,2,3
// Usage: node bot/zenkuro-day.mjs [--rank 1] [--ranks 1,2,3] [--tts] [--render] [--burn-captions] [--live-drive]
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
mkdirSync('02-WORK/work', { recursive: true });
const run = (label, cmd, optional = true) => {
  console.log('\n===== ' + label + ' =====');
  const r = spawnSync(cmd[0], cmd.slice(1), { stdio: 'inherit' });
  console.log(label + ' exit: ' + r.status);
  return r.status;
};

const report = { day: new Date().toISOString().slice(0, 10), startedAt: new Date().toISOString(), steps: {} };

// 1) Inbox — what did you drop?
report.steps.inbox = run('1/5 INBOX (01-INPUT)', ['node', 'bot/inbox.mjs']);
// 2) Plan — 7-day stock pack (regenerate cheaply each morning)
report.steps.stockPack = run('2/5 STOCK PACK PLAN', ['node', 'bot/stock-pack.mjs', '--days', '7']);
// 3) Produce — batch if --ranks given, else single studio run
const studioExtra = [];
if (has('tts')) studioExtra.push('--tts');
if (has('render')) studioExtra.push('--render');
if (has('burn-captions')) studioExtra.push('--burn-captions');
if (has('live-drive')) studioExtra.push('--live-drive');
if (has('ranks')) {
  report.steps.produce = run('3/5 BATCH PRODUCE', ['node', 'bot/batch.mjs', '--ranks', val('ranks', '1,2,3'), ...studioExtra]);
} else {
  report.steps.produce = run('3/5 STUDIO PRODUCE', ['node', 'bot/studio.mjs', '--rank', val('rank', '1'), ...studioExtra]);
}
// 4) Track — harvest planning (real fetch needs YOUTUBE_API_KEY)
report.steps.harvest = run('4/5 HARVEST PLAN', ['node', 'bot/harvest.mjs']);
// 5) Report — everything in one JSON
mkdirSync('03-OUTPUT', { recursive: true });
report.finishedAt = new Date().toISOString();
report.watchHere = '03-OUTPUT/final/';
report.nextManual = 'Watch final MP4 in 03-OUTPUT/final → approve → manual YouTube upload (youtube-public gate). Drive: add --live-drive after rclone config.';
const reportPath = join('03-OUTPUT', 'day-report-' + report.day + '.json');
writeFileSync(reportPath, JSON.stringify(report, null, 2));
console.log('\n===== 5/5 DAY REPORT =====');
console.log('Report: ' + reportPath);
console.log('Watch: 03-OUTPUT/final/ | Next: ' + report.nextManual);
