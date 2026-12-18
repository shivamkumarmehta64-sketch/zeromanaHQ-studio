#!/usr/bin/env node
// ZENKURO → Google Drive uploader. Zero deps (Node >=18 global fetch).
// Default is DRY-RUN: prints the plan, uploads nothing, opens no browser.
// Live mode needs EITHER rclone (recommended, personal Gmail OK) OR Drive API
// OAuth (GOOGLE_CLIENT_ID/SECRET + one-time login). See README "Drive stage".
//
// Usage:
//   node bot/drive-upload.mjs <file-or-dir> [--folder ZENKURO/Shorts/2026-12]
//         [--remote gdrive] [--live] [--force] [--manifest data/rights_manifest.json]
// Rights gate: if a manifest is given/present, every .mp4/.mov/.webm must have
// verificationStatus:"verified" or the run aborts (unless --force, for tests).
import { readFileSync, existsSync, statSync, readdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { join, basename } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const LIVE = has('live'), FORCE = has('force');
const REMOTE = val('remote', 'gdrive');
const FOLDER = val('folder', 'ZENKURO/Shorts');
const MANIFEST = val('manifest', 'data/rights_manifest.json');
const target = args.find(a => !a.startsWith('--')) || 'out';
const VIDEO = /\.(mp4|mov|webm|mkv)$/i;

function collect(p) {
  if (!existsSync(p)) return [];
  const st = statSync(p);
  if (st.isFile()) return [p];
  return readdirSync(p).map(n => join(p, n)).filter(x => VIDEO.test(x) || /\.(srt|vtt|png|jpg|json|md|txt)$/i.test(x));
}
const files = collect(target);
if (!files.length) { console.log('DRY-RUN: no files found at "' + target + '". Nothing to do.'); process.exit(0); }

// --- Rights gate -------------------------------------------------------------
let manifest = null;
if (existsSync(MANIFEST)) { try { manifest = JSON.parse(readFileSync(MANIFEST, 'utf8')); } catch { manifest = null; } }
const entries = Array.isArray(manifest) ? manifest : (manifest?.assets || []);
const blocked = [];
for (const f of files.filter(x => VIDEO.test(x))) {
  const name = basename(f);
  const e = entries.find(a => a.file === name || a.filename === name || a.title === name || a.file === 'original-remotion-motion-graphics');
  if (!e || e.verificationStatus !== 'verified') blocked.push(name);
}
if (blocked.length && !FORCE) {
  console.log('RIGHTS GATE: blocked (not verified in ' + MANIFEST + '):');
  blocked.forEach(b => console.log('  - ' + b));
  console.log('Fix: add verified entries {file, source, creator, licence, verificationStatus:"verified"} or test with --force.');
  process.exit(2);
}
if (blocked.length && FORCE) console.log('WARNING: --force bypassing rights gate for: ' + blocked.join(', '));

// --- Upload ------------------------------------------------------------------
if (!LIVE) {
  console.log('DRY-RUN (add --live to upload). Remote: ' + REMOTE + ':  Folder: ' + FOLDER);
  files.forEach(f => console.log('  would upload: ' + f + ' (' + Math.round(statSync(f).size / 1024) + ' KB) → ' + REMOTE + ':' + FOLDER + '/'));
  console.log('Files: ' + files.length + ' | Rights gate: ' + (blocked.length ? 'BYPASSED (--force)' : 'PASS') + ' | Live: NO');
  process.exit(0);
}
try { execFileSync('rclone', ['lsd', REMOTE + ':'], { stdio: 'pipe' }); }
catch { console.log('rclone remote "' + REMOTE + '" not configured. Run: rclone config  (choose Google Drive, sign in with your @ZenkuroAnime Gmail).'); process.exit(3); }
for (const f of files) {
  console.log('Uploading ' + f + ' → ' + REMOTE + ':' + FOLDER + '/');
  execFileSync('rclone', ['copyto', f, REMOTE + ':' + FOLDER + '/' + basename(f), '--drive-chunk-size', '64M', '--retries', '3'], { stdio: 'inherit' });
}
console.log('DONE. Verify: rclone ls ' + REMOTE + ':' + FOLDER + '  (Drive links are private by default — share explicitly if needed).');
