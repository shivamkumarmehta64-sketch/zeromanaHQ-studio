#!/usr/bin/env node
// ZENKURO rights gate — every render asset must be verified before Drive/YouTube.
// Usage: node bot/rights-gate.mjs <job.json> [--manifest data/rights_manifest.json]
// Exit 0 = PASS, 2 = BLOCKED. Original Remotion motion-graphics auto-verify iff
// job.rights mentions original/licensed AND no raw anime clip extensions appear.
import { readFileSync, existsSync } from 'node:fs';

const args = process.argv.slice(2);
const jobPath = args.find(a => !a.startsWith('--')) || 'out/job.json';
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const MANIFEST = val('manifest', 'data/rights_manifest.json');

const job = JSON.parse(readFileSync(jobPath, 'utf8'));
let manifest = [];
if (existsSync(MANIFEST)) {
  const m = JSON.parse(readFileSync(MANIFEST, 'utf8'));
  manifest = Array.isArray(m) ? m : (m.assets || []);
}
const reasons = [];
const rawClip = /\.(mp4|mov|mkv|webm)$/i;

if (!/original|licensed/i.test(job.rights || '')) reasons.push('job.rights does not state original/licensed: ' + job.rights);
for (const a of job.assets || []) {
  if (rawClip.test(a)) reasons.push('raw video asset needs manual verification: ' + a);
}
if (job.musicNeeded) {
  const music = manifest.find(a =>
    a.verificationStatus === 'verified' &&
    (job.musicFile ? (a.file === job.musicFile || a.file?.endsWith('/' + job.musicFile)) : /music|audio/i.test(a.file || ''))
  );
  if (!music) reasons.push('music licence JSON with verificationStatus:"verified" required (add to ' + MANIFEST + ')');
}
// Original-graphics jobs pass on the Remotion composition itself (code we authored).
const entry = manifest.find(a => a.file === job.job_id || a.job_id === job.job_id);
if (entry && entry.verificationStatus !== 'verified') reasons.push('manifest entry unverified: ' + job.job_id);

if (reasons.length) {
  console.log('RIGHTS GATE: BLOCKED');
  reasons.forEach(r => console.log('  - ' + r));
  process.exit(2);
}
console.log('RIGHTS GATE: PASS for ' + job.job_id + ' (original/licensed graphics; no raw clips).');
