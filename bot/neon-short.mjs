#!/usr/bin/env node
/**
 * ZENKURO NeonLyricShort Runner v2 — Algorithm & Psychology-Tuned Pipeline:
 *   - 60-30-10 Cinematic Color Hierarchy (obsidian/violet/crimson + metallic gold payoff)
 *   - ComfyUI original dark-anime keyframes (--comfy)
 *   - Kokoro-82M human narration (am_adam) + seamless loop hook
 *   - Procedural 128 BPM dark phonk + 220ms pre-drop breath + beat-synced SFX (zero Content ID)
 *   - -14 LUFS loudness normalization + @ZenkuroAnime watermark
 *   - Auto Cover Frame / Poster PNG + Mode E Researched YouTube SEO Package
 *
 * Usage:
 *   node bot/neon-short.mjs --idea "Sung Jin-Woo vs Sukuna" --series "Solo Leveling x JJK" [--comfy] [--tts] [--music <track.mp3>] [--voice am_adam]
 */
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { extname, join } from 'node:path';

const args = process.argv.slice(2);
const has = f => args.includes('--' + f);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };

const idea = val('idea', 'Sung Jin-Woo vs Sukuna');
const series = val('series', 'Solo Leveling x JJK');
const accent = val('accent', '#a855f7');
const voiceId = val('voice', 'am_adam');
const slug = idea.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 28) || 'neon';
const jobId = `zenkuro-${new Date().toISOString().slice(0, 10)}-${slug}`;
let music = val('music', null);
const musicGain = val('music-gain', '0.32');
const customImagesDir = val('images', '');
const scenesJsonPath = val('scenes', '');
const defaultPngDir = '01-INPUT/anime-png';

mkdirSync('out', { recursive: true });
mkdirSync('01-INPUT/audio/generated', { recursive: true });
mkdirSync('03-OUTPUT/final', { recursive: true });
mkdirSync('03-OUTPUT/posters', { recursive: true });
mkdirSync('03-OUTPUT/captions', { recursive: true });
mkdirSync('03-OUTPUT/upload-kits', { recursive: true });

const defaultScenes = [
  {
    beat: 'HOOK', start: 0.0, end: 1.7, goldAccent: false, whipDir: 'zoom', impactInvert: false,
    topLine: "it's", mainLine: 'IMPOSSIBLE', captionPill: 'They called this clash impossible.', accentHex: accent,
    prompt: `1boy, solo, male anime shadow swordsman in black hooded cloak glowing purple eyes, night mist, ${idea}`,
  },
  {
    beat: 'PROBLEM', start: 1.7, end: 3.6, goldAccent: false, whipDir: 'left', impactInvert: false,
    topLine: 'they saw', mainLine: 'NOBODY', captionPill: 'Walking straight into cursed fire...', accentHex: accent,
    prompt: '1boy, solo, dark male anime fighter standing alone in dark rain alley glowing violet blade rim light',
  },
  {
    beat: 'PROBLEM', start: 3.6, end: 5.5, goldAccent: false, whipDir: 'right', impactInvert: false,
    topLine: 'no flashy spells', mainLine: 'JUST BLADE', captionPill: 'No flashy spells — only pure blade.', accentHex: '#ef4444',
    prompt: '1boy, solo, male anime swordsman drawing dark obsidian katana purple lightning sparks dramatic close up',
  },
  {
    beat: 'BUILD', start: 5.5, end: 7.4, goldAccent: false, whipDir: 'left', impactInvert: false,
    topLine: 'zero hesitation', mainLine: 'SHADOW STEP', captionPill: 'Faster than the slash lands.', accentHex: accent,
    prompt: '1boy, solo, male shadow warrior dashing at lightning speed purple afterimages dark battlefield',
  },
  {
    beat: 'BUILD', start: 7.4, end: 9.4, goldAccent: false, whipDir: 'right', impactInvert: false,
    topLine: 'every strike', mainLine: 'UNSEEN', captionPill: 'Crimson energy vs shadow steel.', accentHex: '#ef4444',
    prompt: '1boy, solo, dark male swordsman clashing swords crimson and violet shockwaves dark storm',
  },
  {
    beat: 'BUILD', start: 9.4, end: 11.4, goldAccent: false, whipDir: 'zoom', impactInvert: false,
    topLine: 'when the sky', mainLine: 'TURNS BLACK', captionPill: 'Silence before the impact...', accentHex: accent,
    prompt: '1boy, solo, male dark cloak warrior standing beneath massive violet magic circle night sky',
  },
  {
    beat: 'RESULT', start: 11.4, end: 13.6, goldAccent: true, whipDir: 'zoom', impactInvert: true,
    topLine: 'that settles', mainLine: 'IT.', captionPill: 'THAT SETTLES IT — ATOMIC.', accentHex: '#facc15',
    prompt: '1boy, solo, male shadow monarch unleashing massive violet and gold atomic energy explosion impact frame',
  },
  {
    beat: 'RESULT', start: 13.6, end: 15.8, goldAccent: true, whipDir: 'left', impactInvert: false,
    topLine: 'peak level', mainLine: 'ABSOLUTE', captionPill: 'Absolute dominance. Zero hesitation.', accentHex: '#facc15',
    prompt: '1boy, solo, male anime shadow king glowing golden crimson eyes dark cloak shadows kneeling foes',
  },
  {
    beat: 'CTA', start: 15.8, end: 17.5, goldAccent: false, whipDir: 'right', impactInvert: false,
    topLine: 'no one', mainLine: 'TOUCHES HIM', captionPill: 'Who stands a chance in round two?', accentHex: accent,
    prompt: '1boy, solo, male dark anime commander black cape billowing in violet smoke moonlight rooftop',
  },
  {
    beat: 'CTA', start: 17.5, end: 19.0, goldAccent: false, whipDir: 'zoom', impactInvert: false,
    topLine: 'comment below', mainLine: 'WHO SURVIVES?', captionPill: 'Drop your verdict below 👇', accentHex: accent,
    prompt: '1boy, solo, minimalist dark anime male silhouette glowing purple eyes moon halo',
  },
];
const scenes = scenesJsonPath && existsSync(scenesJsonPath)
  ? JSON.parse(readFileSync(scenesJsonPath, 'utf8'))
  : defaultScenes;

// 1) Load real anime PNGs (--images <dir> or 01-INPUT/anime-png/) or generate ComfyUI visuals (--comfy)
let sceneMedia = [];
const imageExt = /\.(png|webp|jpg|jpeg)$/i;
const resolveImagesDir = customImagesDir || (existsSync(defaultPngDir) ? defaultPngDir : '');
const localImageFiles = resolveImagesDir && existsSync(resolveImagesDir)
  ? readdirSync(resolveImagesDir)
      .filter(f => imageExt.test(f) && !f.startsWith('.'))
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }))
  : [];

function inspectImageMeta(filePath) {
  const py = [
    'import json, sys',
    'from PIL import Image',
    'im = Image.open(sys.argv[1])',
    'w, h = im.size',
    'cutout = False',
    "if 'A' in im.getbands():",
    '  alpha = im.getchannel("A")',
    '  corners = [alpha.getpixel((0, 0)), alpha.getpixel((w-1, 0)), alpha.getpixel((0, h-1)), alpha.getpixel((w-1, h-1))]',
    '  cutout = min(corners) < 32 or (alpha.getextrema()[0] < 32 and sum(c < 128 for c in corners) >= 2)',
    'print(json.dumps({"cutout": cutout, "fullBleed": (h / max(1, w)) >= 1.45}))',
  ].join('\n');
  const r = spawnSync('python', ['-c', py, filePath], { encoding: 'utf8' });
  if (r.status === 0) {
    try { return JSON.parse((r.stdout || '').trim()); } catch {}
  }
  return { cutout: false, fullBleed: false };
}

if (localImageFiles.length > 0 && (!has('comfy') || Boolean(customImagesDir))) {
  const pubDir = join('bot/remotion/public/anime-png', jobId);
  mkdirSync(pubDir, { recursive: true });
  const prepared = localImageFiles.map((file, idx) => {
    const srcPath = join(resolveImagesDir, file);
    const destName = `cut_${idx}${extname(file).toLowerCase()}`;
    const destPath = join(pubDir, destName);
    copyFileSync(srcPath, destPath);
    const meta = inspectImageMeta(srcPath);
    return {
      src: `anime-png/${jobId}/${destName}`,
      isCutout: Boolean(meta.cutout),
      fullBleed: Boolean(meta.fullBleed),
    };
  });
  sceneMedia = scenes.map((_, i) => prepared[i % prepared.length]);
  console.log(`NEON SHORT: loaded ${localImageFiles.length} real anime image(s) from ${resolveImagesDir}`);
} else if (has('comfy')) {
  const promptStr = scenes.map(s => s.prompt).join('|');
  const cr = spawnSync('node', ['bot/comfy-bridge.mjs', '--job', jobId, '--prompts', promptStr, '--autostart'], { stdio: 'inherit' });
  const cJson = join('out', `${jobId}-comfy.json`);
  if (cr.status === 0 && existsSync(cJson)) {
    const imgs = JSON.parse(readFileSync(cJson, 'utf8')).images || [];
    sceneMedia = imgs.map(src => ({ src, isCutout: false, fullBleed: false }));
  } else {
    console.log('NEON SHORT: ComfyUI unavailable; using dark aura fallback.');
  }
}

// 2) Synthesize zero-copyright 128 BPM dark phonk + pre-drop breath + beat SFX bed if no --music supplied
if (!music && !has('no-music')) {
  const genBed = join('01-INPUT', 'audio', 'generated', `${jobId}-bed.wav`);
  const beatStr = scenes.map(s => s.start).join(',');
  const sr = spawnSync('python', ['bot/audio-synth.py', '--out', genBed, '--dur', '19', '--bpm', '128', '--beats', beatStr, '--drop', '11.4'], { stdio: 'inherit' });
  if (sr.status === 0 && existsSync(genBed)) {
    music = genBed;
    const manifestPath = 'data/rights_manifest.json';
    let list = [];
    if (existsSync(manifestPath)) {
      try { list = JSON.parse(readFileSync(manifestPath, 'utf8')); } catch { list = []; }
    }
    if (!Array.isArray(list)) list = [];
    const rel = genBed.replaceAll('\\', '/');
    if (!list.some(x => x.file === rel)) {
      list.push({
        file: rel,
        job_id: jobId,
        source: 'bot/audio-synth.py (local numpy/soundfile procedural synthesis)',
        creator: 'ZENKURO Studio (original audio)',
        licence: '100% Original Code-Synthesized Audio — Zero Content ID',
        verificationStatus: 'verified',
        createdAt: new Date().toISOString(),
      });
      writeFileSync(manifestPath, JSON.stringify(list, null, 2));
    }
  }
}

const props = {
  scenes: scenes.map((s, i) => ({
    beat: s.beat,
    start: s.start,
    end: s.end,
    topLine: s.topLine,
    mainLine: s.mainLine,
    captionPill: s.captionPill,
    imageSrc: sceneMedia[i]?.src || null,
    isCutout: sceneMedia[i]?.isCutout || false,
    fullBleed: sceneMedia[i]?.fullBleed || false,
    accentHex: s.accentHex,
    goldAccent: s.goldAccent,
    whipDir: s.whipDir,
    impactInvert: s.impactInvert,
  })),
  series,
  accent,
  bgSrc: null,
  audioSrc: null,
  totalSec: 19,
};
const propsPath = join('out', `${jobId}-props.json`);
writeFileSync(propsPath, JSON.stringify(props, null, 2));

const hookLine = val('hook', 'You bet on curses - why do 99% of fighters fall to Shadow in 3 seconds before you even blink?');
const coverText = val('thumb', 'ZERO CHANCE');
// Seamless loop script: STRONG hook (75+ hookscore) -> clash -> payoff -> loop back
const narration = `${hookLine} No flashy spells, only pure blade. Shadow speed rewrites the fight before the strike lands. That settles it - absolute dominance. Wait until you see why`;
const cleanIdea = idea.slice(0, 24).trim();
const title = `${cleanIdea}: 3s Clash #Shorts`;
const altTitle = `${cleanIdea} - Peak Clash #Shorts`;

const job = {
  job_id: jobId,
  date: new Date().toISOString().slice(0, 10),
  series,
  format: '9:16 Short',
  composition: 'NeonLyricShort',
  width: 1080,
  height: 1920,
  fps: 30,
  durationSec: 19,
  title,
  narration,
  rights: localImageFiles.length > 0
    ? 'licensed/user-provided anime PNG visuals + original procedural music/SFX + Remotion NeonLyricShort + Kokoro TTS'
    : 'original AI visuals + original procedural music/SFX + Remotion NeonLyricShort + Kokoro TTS',
  assets: ['original-motion-graphics', ...sceneMedia.map(m => m.src).filter(Boolean)],
  musicNeeded: Boolean(music),
  musicFile: music ? music.replaceAll('\\', '/') : undefined,
  createdAt: new Date().toISOString(),
};
const jobPath = join('out', `${jobId}-job.json`);
writeFileSync(jobPath, JSON.stringify(job, null, 2));

// 3) Title + Hook + Rights checks (yt-package/title.py + yt-script/hookscore.py + title-auditor + rights-gate)
const hookScorer = '02-WORK/tools/youtube-agent-skill/skills/yt-script/hookscore.py';
const titleLinter = '02-WORK/tools/youtube-agent-skill/skills/yt-package/title.py';
if (existsSync(hookScorer)) spawnSync('python', [hookScorer, '--hook', hookLine], { stdio: 'inherit' });
if (existsSync(titleLinter)) spawnSync('python', [titleLinter, '--title', title, '--thumb', coverText], { stdio: 'inherit' });
const ta = spawnSync('node', ['bot/title-auditor.mjs', title], { stdio: 'inherit' });
if (ta.status !== 0) process.exit(ta.status ?? 1);
const rg = spawnSync('node', ['bot/rights-gate.mjs', jobPath], { stdio: 'inherit' });
if (rg.status !== 0) process.exit(rg.status ?? 1);

// 4) Human-quality TTS (Kokoro-82M primary -> Windows SAPI fallback)
let voiceWav = null;
if (has('tts')) {
  const rawWav = join('out', `${jobId}-voice.wav`);
  const paddedWav = join('out', `${jobId}-voice19.wav`);
  const kr = spawnSync('python', ['bot/tts-kokoro.py', '--text', narration, '--out', rawWav, '--voice', voiceId, '--speed', '1.08'], { stdio: 'inherit' });
  if (kr.status !== 0 || !existsSync(rawWav)) {
    spawnSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'bot/tts.ps1', '-Text', narration, '-Out', rawWav], { stdio: 'inherit' });
  }
  if (existsSync(rawWav)) {
    const durProbe = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', rawWav], { encoding: 'utf8' });
    const rawDur = Number((durProbe.stdout || '').trim()) || 16;
    const atempo = rawDur > 18.4 ? `atempo=${(rawDur / 18.0).toFixed(2)},` : '';
    spawnSync('ffmpeg', ['-y', '-v', 'error', '-i', rawWav, '-af', `${atempo}apad=whole_dur=19`, '-t', '19', '-ar', '44100', '-ac', '1', paddedWav], { stdio: 'inherit' });
    if (existsSync(paddedWav)) voiceWav = paddedWav;
  }
}

// 5) Remotion render NeonLyricShort
const sceneMp4 = join('out', `${jobId}-scene.mp4`);
const remotionDir = 'bot/remotion';
const cliJs = join(process.cwd(), remotionDir, 'node_modules', '@remotion', 'cli', 'remotion-cli.js');
const env = {
  ...process.env,
  TEMP: join(process.cwd(), 'out', 'remotion-temp'),
  TMP: join(process.cwd(), 'out', 'remotion-temp'),
  CHROME_FLAGS: '--ignore-gpu-blocklist --enable-gpu-rasterization --enable-oop-rasterization --enable-features=VizDisplayCompositor --disable-gpu-driver-bug-workarounds --disable-features=VizDisplayCompositorDrawQuad',
};
mkdirSync(env.TEMP, { recursive: true });
const rr = spawnSync(process.execPath, [
  cliJs, 'render', 'src/index.ts', 'NeonLyricShort',
  `..\\..\\${sceneMp4.replaceAll('/', '\\')}`,
  `--props=..\\..\\${propsPath.replaceAll('/', '\\')}`,
  '--concurrency=1',
  '--browser-executable=C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
], { cwd: remotionDir, stdio: 'inherit', env });
if (rr.status !== 0 || !existsSync(sceneMp4)) {
  console.log('NEON SHORT: direct Remotion ffmpeg failed; falling back to --sequence + system ffmpeg...');
  const seqDir = join('out', `${jobId}-seq`);
  mkdirSync(seqDir, { recursive: true });
  const sr = spawnSync(process.execPath, [
    cliJs, 'render', 'src/index.ts', 'NeonLyricShort',
    `..\\..\\${seqDir.replaceAll('/', '\\')}`,
    `--props=..\\..\\${propsPath.replaceAll('/', '\\')}`,
    '--sequence',
    '--image-format=jpeg',
    '--jpeg-quality=95',
    '--concurrency=1',
  ], { cwd: remotionDir, stdio: 'inherit', env });
  if (sr.status !== 0) process.exit(sr.status ?? 1);
  const seqFiles = readdirSync(seqDir).sort();
  const m = seqFiles.map(f => f.match(/^element-(\d+)\.(\w+)$/)).find(Boolean);
  const pad = m ? m[1].length : 3;
  const seqExt = m ? m[2] : 'jpeg';
  const pattern = join(seqDir, `element-%0${pad}d.${seqExt}`);
  let ff = spawnSync('ffmpeg', ['-y', '-v', 'error', '-framerate', '30', '-start_number', '0', '-i', pattern, '-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-pix_fmt', 'yuv420p', '-r', '30', sceneMp4], { stdio: 'inherit' });
  if (ff.status !== 0 || !existsSync(sceneMp4)) {
    ff = spawnSync('ffmpeg', ['-y', '-v', 'error', '-framerate', '30', '-start_number', '0', '-i', pattern, '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '30', sceneMp4], { stdio: 'inherit' });
  }
  if (ff.status !== 0 || !existsSync(sceneMp4)) process.exit(ff.status ?? 1);
  rmSync(seqDir, { recursive: true, force: true });
}

// 6) Editor mux + @ZenkuroAnime watermark + -14 LUFS music/SFX bed
const finalMp4 = join('03-OUTPUT/final', `${jobId}_final.mp4`);
const edArgs = ['bot/editor.mjs', '--video', sceneMp4, '--job', jobPath, '--out', finalMp4];
if (voiceWav) edArgs.push('--audio', voiceWav);
if (music && existsSync(music)) edArgs.push('--music', music, '--music-gain', musicGain);
const er = spawnSync('node', edArgs, { stdio: 'inherit' });
if (er.status !== 0) process.exit(er.status ?? 1);

// 7) Export high-contrast Cover Frame / Poster PNG at payoff moment (13.0s)
const posterPng = join('03-OUTPUT/posters', `${jobId}.png`);
spawnSync('ffmpeg', ['-y', '-v', 'error', '-ss', '13.0', '-i', finalMp4, '-frames:v', '1', posterPng], { stdio: 'inherit' });

// 8) QA + Mode E SEO Package
spawnSync('node', ['bot/qa-report.mjs'], { stdio: 'inherit' });
const tags = [idea.toLowerCase(), series.toLowerCase(), 'anime shorts', 'anime edit', 'solo leveling', 'jujutsu kaisen', 'zenkuroanime'];
const description = [
  `${idea} — who takes the clash when shadow power meets overwhelming cursed energy?`,
  ``,
  `This 19-second vertical edit by @ZenkuroAnime breaks down why speed, regeneration, and timing decide the outcome—built with original AI-generated visuals, Kokoro-82M narration, and original 128 BPM dark phonk sound design.`,
  ``,
  `Drop your round-two pick in the comments and subscribe for daily high-velocity anime VS breakdowns across Solo Leveling, Jujutsu Kaisen, and Black Clover.`,
  ``,
  `#Shorts #SoloLeveling #JujutsuKaisen #AnimeEdit #ZenkuroAnime`,
].join('\n');

const seoPkg = {
  job_id: jobId,
  video: finalMp4,
  poster: posterPng,
  primaryTitle: title,
  abVariantTitle: altTitle,
  description,
  tags,
  hashtags: ['#Shorts', '#SoloLeveling', '#JujutsuKaisen', '#AnimeEdit', '#ZenkuroAnime'],
  coverFrameText: coverText,
  pinnedComment: `Who wins round two — ${idea}? Drop your verdict below.`,
  endOfClipCta: 'Loop back to the opening hook — subscribe to @ZenkuroAnime for Part 2.',
  containsSyntheticMedia: true,
  audioSource: music ? music.replaceAll('\\', '/') : 'voice-only',
  voiceModel: `Kokoro-82M (${voiceId})`,
  createdAt: new Date().toISOString(),
};
writeFileSync(join('03-OUTPUT/upload-kits', `upload-${jobId}.json`), JSON.stringify(seoPkg, null, 2));
writeFileSync(join('03-OUTPUT/upload-kits', `upload-${jobId}.md`), [
  `# SHORT-FORM SEO PACKAGE — ${jobId}`,
  '',
  `**Video:** \`${finalMp4}\``,
  `**Cover Frame / Poster:** \`${posterPng}\``,
  `**Primary Title (${title.length}/52 chars):** ${title}`,
  `**A/B Variant Title (${altTitle.length}/52 chars):** ${altTitle}`,
  '',
  '## Description (150–200 word SEO block)',
  '```text',
  description,
  '```',
  '',
  `**Tags (${tags.length}):** ${tags.join(', ')}`,
  `**Hashtags:** ${seoPkg.hashtags.join(' ')}`,
  `**Cover Frame Text:** "${seoPkg.coverFrameText}"`,
  `**Pinned Comment:** ${seoPkg.pinnedComment}`,
  `**Loop CTA:** ${seoPkg.endOfClipCta}`,
  `**Synthetic Media Disclosure:** Yes (\`containsSyntheticMedia = true\`)`,
].join('\n'));
console.log('NEON SHORT READY -> ' + finalMp4);
