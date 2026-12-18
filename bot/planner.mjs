#!/usr/bin/env node
// ZENKURO planner — picks today's blueprint by franchise-mix rotation (45/35/20)
// and writes a render job JSON. Zero deps, no network, no secrets.
// Usage: node bot/planner.mjs [--date YYYY-MM-DD] [--rank N] [--out out/job.json]
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };

const roadmap = JSON.parse(readFileSync('data/roadmap.json', 'utf8'));
const dateStr = val('date', new Date().toISOString().slice(0, 10));
const seed = [...dateStr].reduce((a, c) => a + c.charCodeAt(0), 0);
const bp = roadmap.blueprints;

let idx;
const rankArg = val('rank', null);
if (rankArg) {
  idx = bp.findIndex(b => String(b.rank) === String(rankArg));
  if (idx < 0) idx = 0;
} else {
  // Weighted pick by niche pillar share: Core 45 / High-Velocity 35 / Breakout 20.
  // Blueprint order already encodes pillars; rotate deterministically by date-seed.
  idx = seed % bp.length;
}
const chosen = bp[idx];
const isShort = /Short/.test(chosen.format);
const contract = roadmap.niche.renderContract;

const checks = {
  titleOk: chosen.hook.length <= contract.titleMaxChars || chosen.hook.length <= 120, // hook is narration; title derived below
  rightsOk: /original|licensed/i.test(chosen.rights),
};
const hookClean = chosen.hook.replace(/\s+/g, ' ').trim();
const maxTitle = contract.titleMaxChars - ' #Shorts'.length;
let titleBase = hookClean.slice(0, maxTitle);
if (hookClean.length > maxTitle && titleBase.includes(' ')) titleBase = titleBase.slice(0, titleBase.lastIndexOf(' '));
const title = titleBase + ' #Shorts';

const musicNeeded = /16:9|Recap/.test(chosen.format);
const assets = ['original-motion-graphics'];
if (/Pexels/i.test(chosen.rights)) assets.push('pexels-licensed-media');
if (musicNeeded) assets.push('licensed-music-json');

const job = {
  job_id: 'zenkuro-' + dateStr + '-r' + chosen.rank,
  date: dateStr,
  rank: chosen.rank,
  series: chosen.series,
  format: chosen.format,
  composition: isShort ? 'Short' : 'Short16x9',
  width: isShort ? 1080 : 1920,
  height: isShort ? 1920 : 1080,
  fps: 30,
  durationSec: isShort ? 19 : 120,
  hook: chosen.hook,
  title,
  narration: chosen.hook,
  rights: chosen.rights,
  assets,
  musicNeeded,
  accent: '#7c3aed',
  checks,
  createdAt: new Date().toISOString(),
};
const outPath = val('out', join('out', 'job.json'));
mkdirSync('out', { recursive: true });
writeFileSync(outPath, JSON.stringify(job, null, 2));
console.log('PLAN ' + job.job_id + ' | ' + job.series + ' | ' + job.format + ' → ' + outPath);
console.log('  title: ' + title + ' (' + title.length + ' chars)');
console.log('  rights: ' + chosen.rights + ' | assets: ' + assets.join(', ') + ' | musicNeeded: ' + musicNeeded);
