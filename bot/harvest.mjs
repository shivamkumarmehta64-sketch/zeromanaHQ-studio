#!/usr/bin/env node
// Agent 06 (tracking half) — analytics harvest into data/performance-ledger.json.
// Modes:
//   (default) planning report: lists due slots (+2h/+24h/+48h/+7d), touches nothing.
//   --fetch  with YOUTUBE_API_KEY env: calls YouTube Data API v3 videos.list
//            for entries with a youtubeId, writes stats into harvest slots.
// No key = no network. Never invents numbers; missing key/id stays null.
// Usage: node bot/harvest.mjs [--fetch] [--job <job_id>]
import { readFileSync, writeFileSync, existsSync } from 'node:fs';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const LEDGER = 'data/performance-ledger.json';
const ledger = existsSync(LEDGER) ? JSON.parse(readFileSync(LEDGER, 'utf8')) : { entries: [] };
const entries = ledger.entries || [];

function dueSlot(e, now) {
  const t0 = new Date(e.createdAt).getTime();
  const ageH = (now - t0) / 3.6e6;
  if (ageH >= 168 && !e.harvest.plus7d) return 'plus7d';
  if (ageH >= 48 && !e.harvest.plus48h) return 'plus48h';
  if (ageH >= 24 && !e.harvest.plus24h) return 'plus24h';
  if (ageH >= 2 && !e.harvest.plus2h) return 'plus2h';
  return null;
}

const now = Date.now();
const due = [];
for (const e of entries) {
  const s = dueSlot(e, now);
  if (s) due.push({ job_id: e.job_id, slot: s, ageH: +(((now - new Date(e.createdAt).getTime()) / 3.6e6).toFixed(1)), youtubeId: e.youtubeId || null });
}
console.log('HARVEST: ' + entries.length + ' ledger entries, ' + due.length + ' due slot(s).');
due.forEach(d => console.log('  due: ' + d.job_id + ' ' + d.slot + ' (age ' + d.ageH + 'h, youtubeId: ' + (d.youtubeId || 'none — set after manual upload') + ')'));

if (!has('--fetch')) {
  console.log('Planning only. Add --fetch + YOUTUBE_API_KEY (free, Google Cloud → YouTube Data API v3) to pull real stats.');
  process.exit(0);
}
const KEY = process.env.YOUTUBE_API_KEY || '';
if (!KEY) { console.log('HARVEST: --fetch needs YOUTUBE_API_KEY env (never hard-code it). Exiting without network.'); process.exit(2); }

let changed = 0;
for (const d of due.filter(x => x.youtubeId)) {
  const url = 'https://www.googleapis.com/youtube/v3/videos?part=statistics&id=' + encodeURIComponent(d.youtubeId) + '&key=' + KEY;
  const res = await fetch(url);
  if (!res.ok) { console.log('HARVEST: ' + d.job_id + ' API error ' + res.status); continue; }
  const j = await res.json();
  const st = (j.items && j.items[0] && j.items[0].statistics) || {};
  const e = entries.find(x => x.job_id === d.job_id);
  e.harvest[d.slot] = {
    at: new Date().toISOString(),
    views: st.viewCount ? Number(st.viewCount) : null,
    likes: st.likeCount ? Number(st.likeCount) : null,
    comments: st.commentCount ? Number(st.commentCount) : null,
  };
  changed++;
  console.log('HARVEST: ' + d.job_id + ' ' + d.slot + ' views=' + e.harvest[d.slot].views);
}
writeFileSync(LEDGER, JSON.stringify(ledger, null, 2));
console.log('HARVEST done: ' + changed + ' slot(s) updated → ' + LEDGER);
