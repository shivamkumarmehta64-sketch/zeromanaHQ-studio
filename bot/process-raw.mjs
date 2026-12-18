#!/usr/bin/env node
// ZENKURO raw-footage processor — for clips YOU drop in 01-INPUT/raw-video/.
// probe (ffprobe) → trim (--start/--dur) → reframe to 1080x1920 9:16
// (--mode crop|pad|blur-pad) → rights note → Editor-ready clip in 03-OUTPUT/previews/
// + import report JSON. Rights: caller must attest ownership/licence with
// --rights "mine|licensed:<name>" — recorded in the report; gate still applies.
// Usage: node bot/process-raw.mjs <file> [--start 0] [--dur 19] [--mode crop|pad|blur-pad] [--rights mine] [--dry-run] [--no-hwenc]
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { basename, extname } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const src = args.find(a => !a.startsWith('--')) || null;
if (!src || !existsSync(src)) { console.log('Usage: node bot/process-raw.mjs <file-in-01-INPUT/raw-video> [--start 0] [--dur 19] [--mode crop|pad|blur-pad] [--rights mine] [--dry-run] [--no-hwenc]'); process.exit(1); }
const DRY = has('dry-run');
const start = Number(val('start', 0));
const dur = Number(val('dur', 19));
const mode = val('mode', 'crop');
const rights = val('rights', null);
const HWENC = !args.includes('--no-hwenc'); // GPU NVENC encoding by default
mkdirSync('03-OUTPUT/previews', { recursive: true });
mkdirSync('02-WORK/work', { recursive: true });

// --- probe ---
const probe = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration,size', '-show_entries', 'stream=codec_type,codec_name,width,height,r_frame_rate', '-of', 'json', src], { encoding: 'utf8' });
let meta = {};
try { meta = JSON.parse(probe.stdout || '{}'); } catch { meta = {}; }
const vs = (meta.streams || []).find(s => s.codec_type === 'video') || {};
const durSrc = meta.format ? Number(meta.format.duration) : null;
console.log('RAW: ' + basename(src) + ' | ' + (vs.width || '?') + 'x' + (vs.height || '?') + ' @ ' + (vs.r_frame_rate || '?') + ' | ' + (vs.codec_name || '?') + ' | dur ' + (durSrc ? durSrc.toFixed(1) + 's' : '?'));

// --- reframe filter (target 1080x1920) ---
let vf;
if (mode === 'pad') {
  vf = HWENC ? 'scale_cuda=1080:1920:force_original_aspect_ratio=decrease,pad_cuda=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1' : 'scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1';
} else if (mode === 'blur-pad') {
  // blur-pad needs gblur (CPU) — gblur_cuda/crop_cuda not in this ffmpeg build
  vf = 'split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=20[bg];[b]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1';
} else {
  // crop needs crop_cuda (not in this ffmpeg build) — use CPU scale+crop
  vf = 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1'; // crop
}

const stem = basename(src, extname(src)).replace(/[^A-Za-z0-9_-]+/g, '-').slice(0, 40);
const outFile = '03-OUTPUT/previews/raw-' + stem + '-9x16.mp4';
const cmd = HWENC
  ? ['-y', '-hwaccel', 'cuda', '-ss', String(start), '-t', String(dur), '-i', src, '-vf', vf, '-c:v', 'h264_nvenc', '-preset:v', 'p4', '-rc', 'vbr', '-cq', '19', '-b:v', '4M', '-maxrate', '8M', '-bufsize', '16M', '-pix_fmt', 'yuv420p', '-r', '30', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', outFile]
  : ['-y', '-ss', String(start), '-t', String(dur), '-i', src, '-vf', vf, '-c:v', 'libx264', '-preset:v', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '30', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', outFile];
const report = {
  agent: 'RAW INGEST',
  source: src, probe: { width: vs.width, height: vs.height, fps: vs.r_frame_rate, codec: vs.codec_name, durationSec: durSrc },
  trim: { start, dur }, mode, target: '1080x1920 @30fps H.264', hwAccel: HWENC ? 'nvenc' : 'libx264',
  rightsAttestation: rights || 'UNATTESTED — add --rights mine|licensed:<name> before publish',
  output: DRY ? outFile + ' (dry-run, not created)' : outFile,
  next: 'editor.mjs --video ' + outFile + ' --audio <voice.wav> (rights gate re-checks attestation)',
  createdAt: new Date().toISOString(),
};
if (DRY) {
  report.plannedCmd = 'ffmpeg ' + cmd.join(' ');
  console.log('DRY-RUN plan: ' + report.plannedCmd);
} else {
  const r = spawnSync('ffmpeg', cmd, { stdio: 'inherit' });
  report.status = r.status === 0 ? 'ok' : 'failed(' + r.status + ')';
  console.log('RAW: ' + report.status + ' → ' + outFile);
}
const reportPath = '02-WORK/work/raw-' + stem + '-report.json';
writeFileSync(reportPath, JSON.stringify(report, null, 2));
console.log('  rights: ' + report.rightsAttestation + ' | report: ' + reportPath);
