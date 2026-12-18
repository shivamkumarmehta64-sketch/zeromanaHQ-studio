#!/usr/bin/env node
// ZENKURO publish queue — appends an approved render to the local queue JSON.
// YouTube publish itself stays MANUAL (youtube-public environment approval);
// this module only records the handoff. No network, no secrets.
// Usage: node bot/publish-queue.mjs <job.json> <videoPath> [--title "..."]
import { readFileSync, writeFileSync, existsSync } from 'node:fs';

const args = process.argv.slice(2);
const pos = args.filter(a => !a.startsWith('--'));
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const jobPath = pos[0] || 'out/job.json';
const videoPath = pos[1] || 'out/preview.mp4';
const job = JSON.parse(readFileSync(jobPath, 'utf8'));
const QUEUE = 'data/publish-queue.json';

let queue = [];
if (existsSync(QUEUE)) { try { queue = JSON.parse(readFileSync(QUEUE, 'utf8')); } catch { queue = []; } }
const item = {
  job_id: job.job_id,
  series: job.series,
  format: job.format,
  title: val('title', job.title),
  video: videoPath,
  status: 'queued-awaiting-youtube-public-approval',
  driveFolder: 'ZENKURO/Previews',
  createdAt: new Date().toISOString(),
  gate: 'Upload manually in YouTube Studio (or via approved GitHub Action) after preview approval. Never auto-publish from Drive.',
};
queue.push(item);
writeFileSync(QUEUE, JSON.stringify(queue, null, 2));
console.log('QUEUED ' + item.job_id + ' → ' + QUEUE + ' (status: ' + item.status + ')');
