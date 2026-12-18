#!/usr/bin/env node
// ZENKURO upload package — turns a ledger entry into a copy-paste YouTube kit:
// title (audited), description, tags, caption sidecar path, publish checklist.
// Writes 03-OUTPUT/upload-<job>.md + .json next to the final MP4.
// Usage: node bot/upload-package.mjs [--job <job_id>]  (default: latest ledger entry)
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const LEDGER = 'data/performance-ledger.json';
const ledger = JSON.parse(readFileSync(LEDGER, 'utf8'));
const entries = ledger.entries || [];
const want = val('job', null);
const e = want ? entries.find(x => x.job_id === want) : entries[entries.length - 1];
if (!e) { console.log('No ledger entry' + (want ? ' for ' + want : '') + '. Run studio first.'); process.exit(1); }

const title = (e.title || '').trim();
const audit = spawnSync('node', ['bot/title-auditor.mjs', title], { encoding: 'utf8' });
const titleOk = audit.status === 0;
const series = e.series || 'Anime';
const desc = [
  title.replace(/\s*#Shorts\s*$/, ''),
  '',
  'Original motion-graphics breakdown by @ZenkuroAnime — no raw clips, verified sources.',
  'Series: ' + series + ' · Format: 9:16 Short (1080x1920)',
  '',
  'Subscribe for daily anime power-system breakdowns.',
  '#Shorts #' + series.replace(/\s+/g, '') + ' #Anime',
].join('\n');
const tags = [series, 'anime', 'shorts', 'anime explained', 'power scaling'];
const pkg = {
  job_id: e.job_id,
  video: e.video,
  title,
  titleAuditPass: titleOk,
  titleAudit: (audit.stdout || '').trim(),
  description: desc,
  tags,
  captionsSrt: existsSync('out/script.srt') ? 'out/script.srt (also burned-in if --burn-captions was used)' : 'none',
  checklist: [
    '1. Watch 03-OUTPUT/final/' + e.video.split(/[\\/]/).pop() + ' end-to-end',
    '2. YouTube Studio → Create → Upload Shorts → pick the MP4',
    '3. Paste title + description above; add tags; duration <60s auto-detects Shorts',
    '4. (Optional) Upload captions .srt in Studio > Subtitles',
    '5. Publish (or Schedule), then set youtubeId in data/performance-ledger.json',
    '6. Run: node bot/harvest.mjs --fetch  (after YOUTUBE_API_KEY is set) at +2h/+24h/+48h/+7d',
  ],
  createdAt: new Date().toISOString(),
};
const md = [
  '# Upload package — ' + e.job_id,
  '',
  '**Video:** `' + e.video + '`',
  '**Title (audit ' + (titleOk ? 'PASS' : 'FAIL — see below') + '):** ' + title,
  '```',
  (audit.stdout || '').trim(),
  '```',
  '',
  '## Description (copy-paste)',
  '```text',
  desc,
  '```',
  '',
  '**Tags:** ' + tags.join(', '),
  '**Captions:** ' + pkg.captionsSrt,
  '',
  '## Checklist',
  ...pkg.checklist.map(c => '- ' + c),
  '',
  '_Generated locally. YouTube upload stays manual (youtube-public gate) — this file never publishes anything._',
].join('\n');
writeFileSync('03-OUTPUT/upload-' + e.job_id + '.md', md);
writeFileSync('03-OUTPUT/upload-' + e.job_id + '.json', JSON.stringify(pkg, null, 2));
console.log('UPLOAD PACKAGE: ' + e.job_id + ' | title audit ' + (titleOk ? 'PASS' : 'FAIL'));
console.log('  → 03-OUTPUT/upload-' + e.job_id + '.md (+ .json)');
console.log('  Title: ' + title);
