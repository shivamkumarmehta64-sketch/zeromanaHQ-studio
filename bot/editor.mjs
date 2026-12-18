#!/usr/bin/env node
// Agent 05 EDITOR — IMPORT → VOICE → CAPTIONS → PACE → GRADE → EXPORT.
// Muxes TTS voice onto the Remotion render with ffmpeg (no re-encode of video),
// optionally burns SRT captions in (safe-zone styling), writes final MP4 +
// keeps SRT sidecar + edit report JSON.
// Usage: node bot/editor.mjs --video out/clip.mp4 --audio out/voice.wav --job out/job.json [--out out/final.mp4] [--burn-captions] [--dry-run] [--no-hwenc] [--no-hwdec]
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
// GPU acceleration by default on RTX 3050; disable with --no-hwenc / --no-hwdec
const HWENC = !args.includes('--no-hwenc');
const HWDEC = !args.includes('--no-hwdec');
mkdirSync('out', { recursive: true });

const video = val('video', null);
const audio = val('audio', null);
const jobPath = val('job', 'out/job.json');
const job = existsSync(jobPath) ? JSON.parse(readFileSync(jobPath, 'utf8')) : { job_id: 'zenkuro-manual' };
const outFile = val('out', 'out/' + job.job_id + '_final.mp4');
const DRY = has('dry-run');
const BURN = has('burn-captions');
const SRT = val('srt', 'out/script.srt');
const NO_WATERMARK = has('no-watermark');
const WATERMARK = val('watermark', '@ZenkuroAnime');
const MUSIC = val('music', null);
const MUSIC_GAIN = Number(val('music-gain', audio && existsSync(audio) ? 0.24 : 0.85));

if (!video || !existsSync(video)) { console.log('EDITOR: video not found: ' + video + ' (render first with --render)'); process.exit(1); }

function buildWatermarkFilter(label) {
  const safe = String(label || '').replace(/[:'\\]/g, '\\$&');
  const fontArg = existsSync('C:/Windows/Fonts/arialbd.ttf') ? "fontfile='C\\:/Windows/Fonts/arialbd.ttf':" : '';
  return `drawtext=${fontArg}text='${safe}':fontsize=26:fontcolor=white@0.68:shadowcolor=black@0.75:shadowx=2:shadowy=2:x=if(gt(h\\,w)\\,930-tw\\,w-tw-72):y=if(gt(h\\,w)\\,236\\,48)`;
}

function buildEncodeArgs({ inputVideo, inputAudio, inputMusic, musicGain, vf, hwenc, out }) {
  const argsList = ['-y', '-i', inputVideo];
  if (inputAudio) argsList.push('-i', inputAudio);
  if (inputMusic) argsList.push('-stream_loop', '-1', '-i', inputMusic);

  if (inputAudio && inputMusic) {
    const fc = [
      vf ? `[0:v:0]${vf}[vout]` : null,
      `[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0[vo]`,
      `[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=${musicGain}[bg]`,
      `[vo][bg]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=7[aout]`,
    ].filter(Boolean).join(';');
    argsList.push('-filter_complex', fc, '-map', vf ? '[vout]' : '0:v:0', '-map', '[aout]');
  } else if (inputMusic && !inputAudio) {
    const fc = [
      vf ? `[0:v:0]${vf}[vout]` : null,
      `[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=${musicGain},loudnorm=I=-14:TP=-1.5:LRA=7[aout]`,
    ].filter(Boolean).join(';');
    argsList.push('-filter_complex', fc, '-map', vf ? '[vout]' : '0:v:0', '-map', '[aout]');
  } else {
    if (vf) argsList.push('-vf', vf);
    argsList.push('-map', '0:v:0');
    if (inputAudio) argsList.push('-map', '1:a:0');
    else argsList.push('-map', '0:a?');
  }

  if (vf || hwenc) {
    if (hwenc) {
      argsList.push('-c:v', 'h264_nvenc', '-preset:v', 'p4', '-rc', 'vbr', '-cq', '19', '-b:v', '4M', '-maxrate', '8M', '-bufsize', '16M', '-pix_fmt', 'yuv420p');
    } else {
      argsList.push('-c:v', 'libx264', '-preset:v', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p');
    }
  } else {
    argsList.push('-c:v', 'copy');
  }
  if (inputAudio || inputMusic) argsList.push('-c:a', 'aac', '-b:a', '160k', '-shortest');
  else argsList.push('-c:a', 'copy');
  argsList.push(out);
  return argsList;
}

const report = {
  agent: '05 EDITOR',
  steps: ['IMPORT SCENES', 'ADD VOICE', 'ADD MUSIC', 'ADD CAPTIONS', 'WATERMARK', 'CUT & PACE', 'COLOR GRADE', 'EXPORT (FINAL)'],
  inputVideo: video,
  inputAudio: audio || null,
  inputMusic: MUSIC && existsSync(MUSIC) ? MUSIC : null,
  captions: existsSync('out/script.srt') ? 'out/script.srt' : null,
  burnCaptions: BURN && existsSync(SRT),
  watermark: NO_WATERMARK ? null : WATERMARK,
  grade: 'clean passthrough (accent-safe; no LUT, preserves text legibility)',
  settings: { resolution: '1080x1920', fps: 30, codec: HWENC ? 'h264_nvenc (GPU)' : 'libx264 (CPU)', hwDec: HWDEC && NO_WATERMARK && !(BURN && existsSync(SRT)) ? 'cuvid' : 'cpu' },
};
let cmd = null;
const vfParts = [];
if (BURN && existsSync(SRT)) {
  const burnSrt = 'out/burn.srt';
  writeFileSync(burnSrt, readFileSync(SRT, 'utf8'));
  vfParts.push(`subtitles=${burnSrt}:force_style='FontName=Arial,FontSize=22,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H80000000,BackColour=&HAA000000,BorderStyle=3,Outline=2,Shadow=1,Alignment=2,MarginV=260,MarginL=72,MarginR=72'`);
}
if (!NO_WATERMARK && WATERMARK) {
  vfParts.push(buildWatermarkFilter(WATERMARK));
}
const vf = vfParts.length ? vfParts.join(',') : null;
const hasAudio = Boolean(audio && existsSync(audio));
const hasMusic = Boolean(MUSIC && existsSync(MUSIC));

if ((hasAudio || hasMusic) && !DRY) {
  cmd = buildEncodeArgs({ inputVideo: video, inputAudio: hasAudio ? audio : null, inputMusic: hasMusic ? MUSIC : null, musicGain: MUSIC_GAIN, vf, hwenc: HWENC, out: outFile });
  const r = spawnSync('ffmpeg', cmd, { stdio: 'inherit' });
  report.muxStatus = r.status === 0 ? 'ok' : 'failed(' + r.status + ')';
  if (r.status !== 0) { console.log('EDITOR: ffmpeg mux failed, keeping silent render as final.'); if (existsSync(outFile)) report.final = outFile; }
  else report.final = outFile;
} else if (!DRY && vf) {
  cmd = buildEncodeArgs({ inputVideo: video, inputAudio: null, inputMusic: null, musicGain: MUSIC_GAIN, vf, hwenc: HWENC, out: outFile });
  const r = spawnSync('ffmpeg', cmd, { stdio: 'inherit' });
  report.muxStatus = r.status === 0 ? 'watermarked (no audio — add --tts)' : 'failed(' + r.status + ')';
  report.final = r.status === 0 ? outFile : video;
} else if (DRY) {
  report.muxStatus = 'dry-run (ffmpeg command planned, not executed)';
  report.plannedCmd = 'ffmpeg ' + buildEncodeArgs({ inputVideo: video, inputAudio: hasAudio ? audio : null, inputMusic: hasMusic ? MUSIC : null, musicGain: MUSIC_GAIN, vf, hwenc: HWENC, out: outFile }).join(' ');
  report.final = outFile + ' (not created in dry-run)';
} else {
  report.muxStatus = 'no audio — silent final (add --tts)';
  report.final = video;
}
writeFileSync('out/edit-report.json', JSON.stringify(report, null, 2));
console.log('EDITOR: ' + report.muxStatus + ' → ' + report.final);
console.log('  plan: ffmpeg ' + (cmd ? cmd.join(' ') : report.plannedCmd || '(copy)'));
console.log('  → out/edit-report.json');
