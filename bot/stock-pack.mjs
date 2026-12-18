#!/usr/bin/env node
// ZENKURO stock pack — 7-day franchise-balanced plan from roadmap blueprints.
// Mix target (roadmap pillars): Core Anchor 45% / High-Velocity 35% / Breakout 20%.
// Writes data/stock-pack.json. Render later per-day with studio.mjs --rank N.
// Usage: node bot/stock-pack.mjs [--days 7] [--start YYYY-MM-DD] [--out data/stock-pack.json]
import { readFileSync, writeFileSync } from 'node:fs';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const roadmap = JSON.parse(readFileSync('data/roadmap.json', 'utf8'));
const days = Number(val('days', 7));
const start = new Date(val('start', new Date().toISOString().slice(0, 10)) + 'T00:00:00');
const bps = roadmap.blueprints;

// Pillar buckets by rank order: ranks 1,6 Core (Black Clover anchor first),
// 2-4 High-Velocity, 5 Breakout-ish + seasonal 7-9. Rotate deterministically.
const buckets = [
  bps.filter(b => /Black Clover/.test(b.series)),
  bps.filter(b => !/Black Clover/.test(b.series) && b.rank <= 5),
  bps.filter(b => b.rank > 5),
];
const weights = [0.45, 0.35, 0.20];
const counters = [0, 0, 0];
const usedRanks = new Set();
const plan = [];
for (let d = 0; d < days; d++) {
  // pick bucket whose (picked+1)/total share is furthest below target
  let best = 0, bestDeficit = -Infinity;
  for (let b = 0; b < 3; b++) {
    const deficit = weights[b] * (d + 1) - counters[b];
    if (deficit > bestDeficit) { bestDeficit = deficit; best = b; }
  }
  let pool = (buckets[best].length ? buckets[best] : bps).filter(b => !usedRanks.has(b.rank));
  if (!pool.length) { pool = buckets[best].length ? buckets[best] : bps; usedRanks.clear(); }
  const bp = pool[counters[best] % pool.length];
  usedRanks.add(bp.rank);
  counters[best]++;
  const date = new Date(start.getTime() + d * 864e5).toISOString().slice(0, 10);
  plan.push({
    date,
    rank: bp.rank,
    series: bp.series,
    format: bp.format,
    pillar: ['Core Anchor 45%', 'High-Velocity 35%', 'Breakout 20%'][best],
    hook: bp.hook,
    command: 'node bot/studio.mjs --rank ' + bp.rank + ' --tts --render --burn-captions',
  });
}
const out = { generatedAt: new Date().toISOString(), days, start: start.toISOString().slice(0, 10), mixTarget: { core: '45%', highVelocity: '35%', breakout: '20%' }, plan };
const outPath = val('out', 'data/stock-pack.json');
writeFileSync(outPath, JSON.stringify(out, null, 2));
console.log('STOCK PACK → ' + outPath + ' (' + days + ' days)');
plan.forEach(p => console.log('  ' + p.date + ' rank ' + p.rank + ' [' + p.pillar + '] ' + p.series + ' — ' + p.hook.slice(0, 55)));
