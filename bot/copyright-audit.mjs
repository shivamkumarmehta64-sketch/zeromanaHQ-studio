#!/usr/bin/env node
/**
 * ZENKURO Pre-Flight Copyright Risk Auditor
 * Identifies likely Content ID / Reused Content triggers locally using:
 *   1) Audio stream check (raw anime OST/dialogue is the #1 Content ID trigger)
 *   2) FFmpeg scene-cut detection (flags continuous uncut segments > maxUncutSec)
 *   3) RapidOCR frame scan (flags third-party watermarks, © notices, @handles)
 *   4) Optional --claims "4-11,14-18" from YouTube Studio Unlisted Checks
 *
 * Usage:
 *   node bot/copyright-audit.mjs <video-path> [--max-uncut 2.5] [--sample-sec 2] [--claims "4-11"] [--out out/copyright-audit.json]
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const src = args.find(a => !a.startsWith('--'));
if (!src || !existsSync(src)) {
  console.log('Usage: node bot/copyright-audit.mjs <video-path> [--max-uncut 2.5] [--sample-sec 2] [--claims "4-11"] [--out out/copyright-audit.json]');
  process.exit(1);
}

const MAX_UNCUT = Number(val('max-uncut', 2.5));
const SAMPLE_SEC = Number(val('sample-sec', 2));
const CLAIMS_ARG = val('claims', '');
const OUT_PATH = val('out', 'out/copyright-audit.json');

function probeMedia(filePath) {
  const r = spawnSync('ffprobe', [
    '-v', 'error',
    '-show_entries', 'format=duration,size:stream=index,codec_type,codec_name,width,height,r_frame_rate',
    '-of', 'json',
    filePath,
  ], { encoding: 'utf8' });
  if (r.status !== 0) throw new Error('ffprobe failed: ' + (r.stderr || '').slice(-300));
  return JSON.parse(r.stdout || '{}');
}

function detectSceneCuts(filePath) {
  const r = spawnSync('ffmpeg', [
    '-i', filePath,
    '-vf', "select='gt(scene,0.32)',showinfo",
    '-f', 'null', '-',
  ], { encoding: 'utf8' });
  const text = (r.stderr || '') + '\n' + (r.stdout || '');
  const cuts = [0];
  for (const m of text.matchAll(/pts_time:([\d.]+)/g)) {
    const t = Number(m[1]);
    if (Number.isFinite(t) && t > cuts[cuts.length - 1] + 0.25) cuts.push(+t.toFixed(2));
  }
  return cuts;
}

function scanWatermarkOcr(filePath, durationSec, sampleSec) {
  const tmpDir = '02-WORK/work/audit-frames';
  rmSync(tmpDir, { recursive: true, force: true });
  mkdirSync(tmpDir, { recursive: true });
  const fpsExpr = `fps=1/${Math.max(0.5, sampleSec)}`;
  spawnSync('ffmpeg', ['-y', '-v', 'error', '-i', filePath, '-vf', fpsExpr, join(tmpDir, 'f_%03d.png')], { encoding: 'utf8' });
  const frames = readdirSync(tmpDir).filter(f => f.endsWith('.png')).sort();
  if (!frames.length) return [];

  const py = [
    'import json, sys',
    'from rapidocr_onnxruntime import RapidOCR',
    'ocr = RapidOCR()',
    'out = []',
    'for p in sys.argv[1:]:',
    '    res, _ = ocr(p)',
    '    texts = [t for _, t, _ in (res or [])]',
    '    out.append({"file": p, "texts": texts})',
    'print(json.dumps(out, ensure_ascii=False))',
  ].join('\n');
  const r = spawnSync('python', ['-X', 'utf8', '-c', py, ...frames.map(f => join(tmpDir, f))], { encoding: 'utf8' });
  if (r.status !== 0) return [];

  let rows = [];
  try { rows = JSON.parse((r.stdout || '').trim().split('\n').pop() || '[]'); } catch { rows = []; }
  const wmRegex = /(©|copyright|copyryght|reserved|@[\w.]{3,}|tiktok|instagram|reels|youtube|yt|stylish|ryuzaki)/i;
  const hits = [];
  rows.forEach((row, idx) => {
    const matched = (row.texts || []).filter(t => wmRegex.test(t));
    if (matched.length) {
      const t = Math.min(durationSec, +(idx * sampleSec).toFixed(2));
      hits.push({ atSec: t, endSec: Math.min(durationSec, +(t + sampleSec).toFixed(2)), texts: matched });
    }
  });
  return hits;
}

function parseClaims(raw, durationSec) {
  if (!raw.trim()) return [];
  return raw.split(',').map(part => part.trim()).filter(Boolean).map(seg => {
    const [a, b] = seg.split('-').map(Number);
    const start = Math.max(0, Number.isFinite(a) ? a : 0);
    const end = Math.min(durationSec, Number.isFinite(b) ? b : durationSec);
    return end > start ? { start: +start.toFixed(2), end: +end.toFixed(2) } : null;
  }).filter(Boolean);
}

function mergeRanges(ranges) {
  if (!ranges.length) return [];
  const sorted = [...ranges].sort((a, b) => a.start - b.start);
  const merged = [{ ...sorted[0], reasons: [...sorted[0].reasons] }];
  for (let i = 1; i < sorted.length; i++) {
    const cur = sorted[i];
    const prev = merged[merged.length - 1];
    if (cur.start <= prev.end + 0.25) {
      prev.end = Math.max(prev.end, cur.end);
      prev.reasons = [...new Set([...prev.reasons, ...cur.reasons])];
      if (cur.severity === 'critical') prev.severity = 'critical';
    } else {
      merged.push({ ...cur, reasons: [...cur.reasons] });
    }
  }
  return merged.map(m => ({
    start: +m.start.toFixed(2),
    end: +m.end.toFixed(2),
    durationSec: +(m.end - m.start).toFixed(2),
    severity: m.severity,
    reasons: m.reasons,
    action: 'replace_with_original',
  }));
}

const meta = probeMedia(src);
const durationSec = +(Number(meta.format?.duration || 0)).toFixed(2);
const streams = meta.streams || [];
const vs = streams.find(s => s.codec_type === 'video');
const hasAudio = streams.some(s => s.codec_type === 'audio');
if (!vs || !durationSec) throw new Error('Invalid video input: ' + src);

const cuts = detectSceneCuts(src);
const boundaries = [...cuts, durationSec];
const rawFlags = [];

for (let i = 0; i < boundaries.length - 1; i++) {
  const start = boundaries[i];
  const end = boundaries[i + 1];
  if (end - start > MAX_UNCUT) {
    rawFlags.push({
      start,
      end,
      severity: 'high',
      reasons: [`uncut_scene_${(end - start).toFixed(1)}s_exceeds_${MAX_UNCUT}s_threshold`],
    });
  }
}

const ocrHits = scanWatermarkOcr(src, durationSec, SAMPLE_SEC);
for (const hit of ocrHits) {
  rawFlags.push({
    start: hit.atSec,
    end: hit.endSec,
    severity: 'critical',
    reasons: [`watermark_or_text_detected:${hit.texts.join('|').slice(0, 60)}`],
  });
}

for (const c of parseClaims(CLAIMS_ARG, durationSec)) {
  rawFlags.push({
    start: c.start,
    end: c.end,
    severity: 'critical',
    reasons: ['youtube_unlisted_claim_range'],
  });
}

const flaggedRanges = mergeRanges(rawFlags);
const report = {
  source: src,
  fileName: basename(src),
  durationSec,
  canvas: `${vs.width}x${vs.height}`,
  fps: vs.r_frame_rate,
  note: 'Local scan detects heuristic Content ID / reused-content risks (raw audio, >2.5s uncut scenes, watermark OCR). Run an Unlisted upload check in YouTube Studio for authoritative Content ID timestamps, then pass --claims to re-audit.',
  audioRisk: hasAudio
    ? { flagged: true, severity: 'critical', reason: 'Unverified source audio stream (OST/dialogue) — strip and replace with voiceover + verified no-copyright music.' }
    : { flagged: false, severity: 'none', reason: 'No audio stream present.' },
  sceneCutsSec: cuts,
  ocrDetections: ocrHits,
  flaggedRanges,
  replaceSuggestion: flaggedRanges.length
    ? `node bot/replace-segments.mjs --video "${src}" --audit "${OUT_PATH}" --audio "<safe-voice-or-music.wav>"`
    : 'No video segments flagged locally; still replace raw audio before upload.',
  createdAt: new Date().toISOString(),
};

mkdirSync('out', { recursive: true });
writeFileSync(OUT_PATH, JSON.stringify(report, null, 2));
console.log('COPYRIGHT AUDIT: ' + basename(src) + ' (' + durationSec + 's, ' + report.canvas + ')');
console.log('  Audio risk : ' + (report.audioRisk.flagged ? 'CRITICAL — ' + report.audioRisk.reason : 'OK'));
console.log('  Video flags: ' + flaggedRanges.length + ' range(s)');
flaggedRanges.forEach(r => console.log(`    [${r.start}s - ${r.end}s] (${r.severity}) -> ${r.reasons.join(', ')}`));
console.log('  Report     : ' + OUT_PATH);
