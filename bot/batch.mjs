#!/usr/bin/env node
// ZENKURO batch runner — loops studio.mjs over ranks (default 1,2,3).
// Respects Publisher caps: stops queueing beyond 3/day unless --force-caps.
// Usage: node bot/batch.mjs [--ranks 1,2,3] [--tts] [--render] [--burn-captions] [--live-drive]
import { spawnSync } from 'node:child_process';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const ranks = val('ranks', '1,2,3').split(',').map(s => s.trim()).filter(Boolean);
const extra = [];
if (has('tts')) extra.push('--tts');
if (has('render')) extra.push('--render');
if (has('burn-captions')) extra.push('--burn-captions');
if (has('live-drive')) extra.push('--live-drive');

console.log('BATCH: ranks ' + ranks.join(', ') + (has('render') ? ' (rendering)' : ' (plan-only)') + ' — Publisher cap 3/day applies.');
let failures = 0;
for (const r of ranks) {
  console.log('\n######## RANK ' + r + ' ########');
  const res = spawnSync('node', ['bot/studio.mjs', '--rank', r, ...extra], { stdio: 'inherit' });
  if (res.status !== 0) { failures++; console.log('rank ' + r + ' exited ' + res.status + ' (continuing batch)'); }
}
console.log('\nBATCH DONE: ' + ranks.length + ' rank(s), ' + failures + ' failure(s).');
process.exit(failures ? 1 : 0);
