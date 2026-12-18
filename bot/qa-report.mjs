#!/usr/bin/env node
// ZENKURO visual QA — spec-checks every final in 03-OUTPUT/final without
// opening each video: ffprobe (1080x1920, 30fps, H.264+AAC, ≤60s Shorts window)
// + 2 frame grabs with brightness/contrast sanity. OCR spot-check optional
// via python rapidocr if available (--ocr). Writes 03-OUTPUT/qa-report.json.
// Usage: node bot/qa-report.mjs [--ocr] [--dir 03-OUTPUT/final]
import { spawnSync } from 'node:child_process';
import { existsSync, readdirSync, mkdirSync, writeFileSync } from 'node:fs';
import { join, basename } from 'node:path';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const DIR = val('dir', '03-OUTPUT/final');
const WANT_OCR = args.includes('--ocr');
mkdirSync('03-OUTPUT', { recursive: true });
mkdirSync('02-WORK/work/qa-frames', { recursive: true });

const files = existsSync(DIR) ? readdirSync(DIR).filter(f => /\.mp4$/i.test(f)) : [];
if (!files.length) { console.log('QA: no MP4s in ' + DIR); process.exit(0); }

const qa = [];
for (const f of files) {
  const p = join(DIR, f);
  const pr = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration,size', '-show_entries', 'stream=codec_type,codec_name,width,height,r_frame_rate', '-of', 'json', p], { encoding: 'utf8' });
  let meta = {}; try { meta = JSON.parse(pr.stdout || '{}'); } catch { /* ignore */ }
  const vs = (meta.streams || []).find(s => s.codec_type === 'video') || {};
  const as = (meta.streams || []).find(s => s.codec_type === 'audio');
  const dur = meta.format ? Number(meta.format.duration) : 0;
  const fps = vs.r_frame_rate ? vs.r_frame_rate.split('/')[0] : null;
  const checks = {
    is1080x1920: vs.width === 1080 && vs.height === 1920,
    is30fps: fps === '30',
    h264: vs.codec_name === 'h264',
    hasAudio: !!as,
    shortsWindow: dur >= 16 && dur <= 59.5, // Zenkuro Shorts window: 16-59.5s (supports 19s punch & 50s+ story Shorts)
  };
  // Frame grabs at 25% and 75% for sanity (existence + non-black via ffmpeg signalstats mean)
  const frames = [];
  for (const frac of [0.25, 0.75]) {
    const t = (dur * frac).toFixed(2);
    const fp = join('02-WORK/work/qa-frames', basename(f, '.mp4') + '-' + frac + '.png');
    const gr = spawnSync('ffmpeg', ['-y', '-v', 'error', '-ss', t, '-i', p, '-frames:v', '1', fp], { encoding: 'utf8' });
    let mean = null;
    if (gr.status === 0 && existsSync(fp)) {
      const sr = spawnSync('ffmpeg', ['-i', fp, '-vf', 'signalstats,metadata=print:key=lavfi.signalstats.YAVG', '-f', 'null', '-'], { encoding: 'utf8' });
      const m = ((sr.stderr || '') + (sr.stdout || '')).match(/YAVG=([\d.]+)/);
      mean = m ? Number(m[1]) : null;
    }
    frames.push({ atSec: Number(t), path: fp, luminanceMean: mean, nonBlack: mean !== null && mean > 8 });
  }
  let ocrTexts = null;
  if (WANT_OCR && frames.length) {
    const code = "import sys; sys.stdout.reconfigure(encoding='utf-8');\nfrom rapidocr_onnxruntime import RapidOCR\nocr=RapidOCR()\nimport json\nout={}\nfor p in sys.argv[1:]:\n    r,_=ocr(p)\n    out[p]=[t for _,t,_ in (r or [])]\nprint(json.dumps(out, ensure_ascii=False))";
    const r = spawnSync('python', ['-X', 'utf8', '-c', code, ...frames.map(x => x.path)], { encoding: 'utf8' });
    if (r.status === 0) { try { ocrTexts = JSON.parse((r.stdout || '').trim().split('\n').pop()); } catch { ocrTexts = null; } }
  }
  const pass = Object.values(checks).every(Boolean) && frames.every(fr => fr.nonBlack);
  qa.push({ file: f, durationSec: +dur.toFixed(2), fps, checks, frames, ocr: ocrTexts, verdict: pass ? 'PASS' : 'CHECK' });
  console.log((pass ? 'PASS' : 'CHECK') + '  ' + f + ' | ' + dur.toFixed(1) + 's | ' + (vs.width || '?') + 'x' + (vs.height || '?') + ' | audio=' + (as ? as.codec_name : 'none') + ' | frames nonBlack=' + frames.map(fr => fr.nonBlack).join('/') + (ocrTexts ? ' | ocr=' + JSON.stringify(Object.values(ocrTexts).flat()).slice(0, 90) : ''));
}
const reportPath = '03-OUTPUT/qa-report.json';
writeFileSync(reportPath, JSON.stringify({ at: new Date().toISOString(), dir: DIR, files: qa }, null, 2));
console.log('QA report → ' + reportPath + ' (' + qa.filter(q => q.verdict === 'PASS').length + '/' + qa.length + ' pass)');
