#!/usr/bin/env node
/**
 * ZENKURO Flagged-Segment Replacer + Channel Watermark Pipeline
 * Takes a raw clip, strips copyrighted raw audio, swaps flagged [start..end]
 * video segments with original 1080x1920@30fps breakdown cards (or --replacement MP4),
 * muxes safe audio (--audio), and routes through bot/editor.mjs (@ZenkuroAnime watermark).
 *
 * Usage:
 *   node bot/replace-segments.mjs --video <raw.mp4> [--audit out/copyright-audit.json] [--ranges "4-11,14-18"] [--replacement <original.mp4>] [--audio <safe-audio.wav>] [--dur 19] [--out 03-OUTPUT/final/edited_final.mp4] [--dry-run]
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, extname, join } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };

const src = val('video', null);
if (!src || !existsSync(src)) {
  console.log('Usage: node bot/replace-segments.mjs --video <raw.mp4> [--audit out/copyright-audit.json] [--ranges "4-11"] [--replacement <original.mp4>] [--audio <safe.wav>] [--dur 19] [--out 03-OUTPUT/final/replaced_final.mp4] [--dry-run]');
  process.exit(1);
}

const DRY = has('dry-run');
const auditPath = val('audit', null);
const rangesArg = val('ranges', '');
const replacementMp4 = val('replacement', null);
const safeAudio = val('audio', null);
const targetDur = Number(val('dur', 19));
const stem = basename(src, extname(src)).replace(/[^A-Za-z0-9_-]+/g, '-').slice(0, 32);
const outFinal = val('out', join('03-OUTPUT/final', stem + '-safe_final.mp4'));
const WORK = '02-WORK/work';
mkdirSync(WORK, { recursive: true });
mkdirSync('03-OUTPUT/final', { recursive: true });

function run(cmd, cmdArgs) {
  const r = spawnSync(cmd, cmdArgs, { encoding: 'utf8' });
  if (r.status !== 0) throw new Error(`${cmd} failed (${r.status}): ${(r.stderr || '').slice(-400)}`);
  return r.stdout;
}

const probe = JSON.parse(run('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'json', src]));
const maxDur = Math.min(targetDur, Number(probe.format?.duration || targetDur));

let replaceRanges = [];
if (rangesArg) {
  replaceRanges = rangesArg.split(',').map(s => s.trim()).filter(Boolean).map(seg => {
    const [a, b] = seg.split('-').map(Number);
    return { start: Math.max(0, a), end: Math.min(maxDur, b), reason: 'manual_range' };
  }).filter(r => r.end > r.start);
} else if (auditPath && existsSync(auditPath)) {
  const audit = JSON.parse(readFileSync(auditPath, 'utf8'));
  replaceRanges = (audit.flaggedRanges || [])
    .map(r => ({ start: Math.max(0, r.start), end: Math.min(maxDur, r.end), reason: (r.reasons || []).join(',') }))
    .filter(r => r.end > r.start);
}

// Build ordered timeline segments covering [0..maxDur]
replaceRanges.sort((a, b) => a.start - b.start);
const timeline = [];
let cursor = 0;
for (const r of replaceRanges) {
  if (r.start > cursor + 0.05) {
    timeline.push({ kind: 'keep', start: +cursor.toFixed(2), end: +r.start.toFixed(2) });
  }
  const segEnd = Math.max(r.end, cursor);
  if (segEnd > cursor + 0.05) {
    timeline.push({ kind: 'replace', start: +Math.max(cursor, r.start).toFixed(2), end: +segEnd.toFixed(2), reason: r.reason });
    cursor = segEnd;
  }
}
if (cursor < maxDur - 0.05) {
  timeline.push({ kind: 'keep', start: +cursor.toFixed(2), end: +maxDur.toFixed(2) });
}
if (!timeline.length) timeline.push({ kind: 'keep', start: 0, end: +maxDur.toFixed(2) });

const stagedVideo = join(WORK, stem + '-replaced-raw.mp4');
const report = {
  source: src,
  durationSec: +maxDur.toFixed(2),
  audioStripped: true,
  safeAudio: safeAudio || null,
  replacementSource: replacementMp4 && existsSync(replacementMp4) ? replacementMp4 : 'generated-original-card',
  timeline,
  output: outFinal,
  createdAt: new Date().toISOString(),
};

if (DRY) {
  writeFileSync(join(WORK, stem + '-replace-report.json'), JSON.stringify(report, null, 2));
  console.log('REPLACE SEGMENTS (DRY-RUN):');
  timeline.forEach(t => console.log(`  ${t.kind.toUpperCase().padEnd(8)} ${t.start}s -> ${t.end}s` + (t.reason ? ` (${t.reason})` : '')));
  console.log('  Next: strips raw audio, injects @ZenkuroAnime watermark via bot/editor.mjs -> ' + outFinal);
  process.exit(0);
}

// Render each segment to uniform 1080x1920 @ 30fps yuv420p silent MP4, then concat
const segFiles = [];
const fontArg = existsSync('C:/Windows/Fonts/arialbd.ttf') ? "fontfile='C\\:/Windows/Fonts/arialbd.ttf':" : '';
timeline.forEach((seg, idx) => {
  const segDur = +(seg.end - seg.start).toFixed(2);
  const segOut = join(WORK, `${stem}-seg-${idx}.mp4`);
  if (seg.kind === 'keep') {
    const vf = 'split[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=22[bgb];[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fgb];[bgb][fgb]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p';
    run('ffmpeg', ['-y', '-ss', String(seg.start), '-t', String(segDur), '-i', src, '-vf', vf, '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', segOut]);
  } else if (replacementMp4 && existsSync(replacementMp4)) {
    const vf = 'scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p';
    run('ffmpeg', ['-y', '-stream_loop', '-1', '-ss', String(seg.start % 10), '-t', String(segDur), '-i', replacementMp4, '-vf', vf, '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', segOut]);
  } else {
    const vf = `drawbox=x=72:y=780:w=936:h=320:color=#111827@0.92:t=fill,drawbox=x=72:y=780:w=936:h=6:color=#EF4444:t=fill,drawtext=${fontArg}text='ZENKURO ANALYSIS BEAT':fontsize=46:fontcolor=#FACC15:x=(w-tw)/2:y=850,drawtext=${fontArg}text='ORIGINAL VISUAL REPLACEMENT':fontsize=34:fontcolor=white:x=(w-tw)/2:y=940,format=yuv420p`;
    run('ffmpeg', ['-y', '-f', 'lavfi', '-i', `color=c=#0A0D14:s=1080x1920:r=30:d=${segDur}`, '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', segOut]);
  }
  segFiles.push(segOut);
});

const concatTxt = join(WORK, stem + '-concat.txt');
writeFileSync(concatTxt, segFiles.map(f => `file '${f.replaceAll('\\', '/').split('/').pop()}'`).join('\n'));
run('ffmpeg', ['-y', '-f', 'concat', '-safe', '0', '-i', concatTxt, '-c:v', 'copy', stagedVideo]);

// Route through bot/editor.mjs so @ZenkuroAnime watermark + optional safe audio are applied cleanly
const edArgs = ['bot/editor.mjs', '--video', stagedVideo, '--out', outFinal];
if (safeAudio && existsSync(safeAudio)) edArgs.push('--audio', safeAudio);
const ed = spawnSync('node', edArgs, { stdio: 'inherit' });
if (ed.status !== 0) throw new Error('bot/editor.mjs failed with status ' + ed.status);

writeFileSync(join(WORK, stem + '-replace-report.json'), JSON.stringify(report, null, 2));
console.log('REPLACE COMPLETE → ' + outFinal);
console.log('  Report: ' + join(WORK, stem + '-replace-report.json'));
