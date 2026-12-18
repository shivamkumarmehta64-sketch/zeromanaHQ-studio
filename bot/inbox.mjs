#!/usr/bin/env node
// ZENKURO inbox watcher — lists NEW files you dropped in 01-INPUT zones and
// suggests the pipeline step for each. State in data/inbox-state.json.
// Usage: node bot/inbox.mjs [--mark-seen]
import { readdirSync, existsSync, readFileSync, writeFileSync, statSync } from 'node:fs';

const ZONES = [
  { dir: '01-INPUT/anime-png', kind: 'anime-png', hint: 'neon-short --images 01-INPUT/anime-png --tts (real anime PNG cuts)' },
  { dir: '01-INPUT/raw-video', kind: 'raw-video', hint: 'studio --idea or editor --video (rights-verify first)' },
  { dir: '01-INPUT/audio', kind: 'audio', hint: 'editor --audio (mux) or tts reference' },
  { dir: '01-INPUT/scripts', kind: 'script', hint: 'director --idea "$(cat file)"' },
  { dir: '01-INPUT/style-reference/images', kind: 'style-image', hint: 'reference only (Animator style input)' },
  { dir: '01-INPUT/style-reference/videos', kind: 'style-video', hint: 'reference only — never publish raw' },
];
const STATE = 'data/inbox-state.json';
let seen = {};
if (existsSync(STATE)) { try { seen = JSON.parse(readFileSync(STATE, 'utf8')); } catch { seen = {}; } }

const fresh = [];
for (const z of ZONES) {
  if (!existsSync(z.dir)) continue;
  for (const name of readdirSync(z.dir)) {
    if (name.startsWith('.') || name.toLowerCase() === 'readme.md') continue;
    const key = z.dir + '/' + name;
    if (seen[key]) continue;
    const st = statSync(z.dir + '/' + name);
    if (!st.isFile()) continue;
    fresh.push({ key, kind: z.kind, sizeKB: Math.round(st.size / 1024), hint: z.hint });
  }
}
if (!fresh.length) {
  console.log('INBOX: no new files. Drop raw videos in 01-INPUT/raw-video/ (see 01-INPUT/README.md).');
  process.exit(0);
}
console.log('INBOX: ' + fresh.length + ' new file(s):');
fresh.forEach(f => console.log('  [' + f.kind + '] ' + f.key + ' (' + f.sizeKB + ' KB) → ' + f.hint));
if (process.argv.includes('--mark-seen')) {
  fresh.forEach(f => { seen[f.key] = new Date().toISOString(); });
  writeFileSync(STATE, JSON.stringify(seen, null, 2));
  console.log('Marked seen. Run again after dropping more files.');
} else {
  console.log('Re-run with --mark-seen to acknowledge, or just proceed — files stay listed until marked.');
}
