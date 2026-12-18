#!/usr/bin/env node
// ZENKURO title auditor — mirrors index.html rules: <=52 chars, single trailing
// #Shorts, no hashtag spam, no ALL-CAPS shouting, no clickbait caps phrases.
// Usage: node bot/title-auditor.mjs "Your title #Shorts" [--fix]
import { readFileSync } from 'node:fs';

const args = process.argv.slice(2);
const fix = args.includes('--fix');
const raw = args.find(a => !a.startsWith('--')) || '';
if (!raw) {
  // Audit all blueprint-derived titles from the current job if present.
  try {
    const job = JSON.parse(readFileSync('out/job.json', 'utf8'));
    console.log(audit(job.title).report);
    process.exit(audit(job.title).ok ? 0 : 2);
  } catch { console.log('Usage: node bot/title-auditor.mjs "Title #Shorts" [--fix]'); process.exit(1); }
}
const r = audit(raw);
console.log(r.report);
if (fix) console.log('FIXED: ' + r.fixed);
process.exit(r.ok ? 0 : 2);

function audit(title) {
  const issues = [];
  const tags = (title.match(/#\w+/g) || []);
  if (title.length > 52) issues.push('too long: ' + title.length + '/52 chars');
  if (tags.length > 1) issues.push('hashtag spam: ' + tags.length + ' tags (keep single trailing #Shorts)');
  if (tags.length === 1 && tags[0] !== '#Shorts') issues.push('tag must be #Shorts, got ' + tags[0]);
  if (!title.endsWith('#Shorts')) issues.push('must end with single trailing #Shorts');
  const letters = title.replace(/[^A-Za-z]/g, '');
  if (letters.length > 8 && letters === letters.toUpperCase()) issues.push('ALL-CAPS shouting');
  if (/\b(YOU WONT BELIEVE|INSANE|SHOCKING|100% FREE)\b/i.test(title)) issues.push('clickbait phrase');
  if (/ {2,}/.test(title)) issues.push('double spaces');
  if (title !== title.trim()) issues.push('leading/trailing space');
  // Fix: strip extra tags, normalize spaces, truncate on word boundary to fit.
  let f = title.replace(/\s+/g, ' ').trim();
  f = f.replace(/(#\w+\s*)+$/, '').trim();
  const MAX = 52 - ' #Shorts'.length;
  if (f.length > MAX) {
    let cut = f.slice(0, MAX);
    if (cut.includes(' ')) cut = cut.slice(0, cut.lastIndexOf(' '));
    f = cut.trim();
  }
  f = f + ' #Shorts';
  const ok = issues.length === 0;
  return {
    ok,
    fixed: f,
    report: (ok ? 'PASS' : 'FAIL') + ' (' + title.length + ' chars): ' + title + (issues.length ? '\n  - ' + issues.join('\n  - ') : '\n  - rules satisfied'),
  };
}
