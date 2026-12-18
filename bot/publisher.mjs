#!/usr/bin/env node
// Agent 06 PUBLISHER — schedule caps, platform packages, performance ledger.
// FINAL VIDEO → SCHEDULE POST → POST TO PLATFORMS → TRACK RESULTS → REPEAT (24/7)
// Safety: cadence cap 0-2/day (hard 3); YouTube upload stays MANUAL behind
// youtube-public approval. This module never uploads to YouTube/TikTok/Reels.
// Usage: node bot/publisher.mjs [--job out/job.json] [--video out/final.mp4] [--dry-run]
import { readFileSync, writeFileSync, existsSync, mkdirSync, copyFileSync } from 'node:fs';
import { basename } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const DRY = has('dry-run');
const FORCE = has('force'); // bypass daily cap — explicit user request overrides cap
const jobPath = val('job', 'out/job.json');
const job = existsSync(jobPath) ? JSON.parse(readFileSync(jobPath, 'utf8')) : { job_id: 'zenkuro-manual', series: 'Black Clover', title: 'ZENKURO Short #Shorts' };
const video = val('video', 'out/' + job.job_id + '_final.mp4');

const LEDGER = 'data/performance-ledger.json';
let ledger = { entries: [], cadencePerDay: 0, lastPublishDate: null };
if (existsSync(LEDGER)) { try { ledger = JSON.parse(readFileSync(LEDGER, 'utf8')); } catch { /* fresh */ } }
ledger.entries = ledger.entries || [];

const today = new Date().toISOString().slice(0, 10);
// Dedupe by job_id: re-renders of the same job must not double-count caps
// (the triple-r1 bug that false-tripped the 3/day hard cap).
const uniqueToday = [...new Map(ledger.entries.filter(e => (e.createdAt || '').startsWith(today)).map(e => [e.job_id, e])).values()];
const todaysCount = uniqueToday.length;
const CAP_SOFT = 2, CAP_HARD = 3;
if (todaysCount >= CAP_HARD) {
  if (FORCE) {
    console.log('PUBLISHER: hard cap reached today (' + todaysCount + '/' + CAP_HARD + ') — FORCE bypassed by explicit user request.');
  } else {
    console.log('PUBLISHER: hard cap reached today (' + todaysCount + '/' + CAP_HARD + '). Queue tomorrow instead (pass --force to override).');
    process.exit(3);
  }
}

const entry = {
  job_id: job.job_id,
  series: job.series,
  format: job.format || '9:16 Short',
  video,
  title: job.title,
  status: 'scheduled-awaiting-human-approval',
  platforms: {
    youtube: { title: job.title, visibility: 'manual-upload (youtube-public gate)', hashtags: ['Shorts'] },
    tiktok: { title: (job.title || '').replace(/\s*#Shorts.*$/, ''), visibility: 'package-only (manual)' },
    reels: { title: (job.title || '').replace(/\s*#Shorts.*$/, ''), visibility: 'package-only (manual)' },
  },
  harvest: { plus2h: null, plus24h: null, plus48h: null, plus7d: null },
  createdAt: new Date().toISOString(),
};
if (!DRY) {
  const existingIdx = ledger.entries.findIndex(e => e.job_id === entry.job_id);
  if (existingIdx >= 0) {
    ledger.entries[existingIdx] = entry;
    console.log('  deduped existing ledger entry for ' + entry.job_id + ' (re-render)');
  } else {
    ledger.entries.push(entry);
  }
  ledger.lastPublishDate = today;
  writeFileSync(LEDGER, JSON.stringify(ledger, null, 2));
  // Mirror the finished video into the watch-here zone (03-OUTPUT/final).
  if (video && existsSync(video)) {
    mkdirSync('03-OUTPUT/final', { recursive: true });
    copyFileSync(video, '03-OUTPUT/final/' + basename(video));
    console.log('  mirrored → 03-OUTPUT/final/' + basename(video));
  }
}
console.log('PUBLISHER: ' + entry.job_id + ' | today ' + todaysCount + '/' + CAP_HARD + ' (soft cap ' + CAP_SOFT + ')');
console.log('  YouTube: ' + entry.platforms.youtube.title);
console.log('  TikTok/Reels: package-only (manual upload; never auto-posted)');
console.log('  harvest slots: +2h/+24h/+48h/+7d → ' + LEDGER + (DRY ? ' (dry-run, not written)' : ''));
console.log('  next: approve in Drive preview → upload via YouTube Studio / youtube-public gate.');
