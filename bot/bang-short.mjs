#!/usr/bin/env node
/**
 * ZENKURO Bang-Motion Real Anime Short Maker (9:16, 1080x1920 @ 30fps)
 * Follows bang-motion (Style 2: Noir Visual Journalism + deterministic tl.time() GSAP camera rig):
 *   1. Fetches real anime character stills + bio/kanji via bot/anime-search.mjs (AniList + Anime Wiki)
 *   2. Scores hook (hookscore.py) + title/poster pairing (title.py + title-auditor.mjs)
 *   3. Builds a self-contained double-clickable 9:16 GSAP HTML stage (03-OUTPUT/bang/<jobId>/index.html)
 *      with ?debug=1 scrub bar & ?clean=1 export mode, real source attribution tags, highlighter
 *      sweeps, dashed ink annotations, ghost kanji, and continuous #world camera choreography (anti-PPT)
 *   4. Synthesizes Kokoro-82M voiceover + 128 BPM zero-copyright dark phonk/SFX bed
 *   5. Captures key-second visual snaps + deterministic 30fps frames via headless Chromium CDP
 *   6. Stitches & muxes 1080x1920 MP4 (h264_nvenc + @ZenkuroAnime watermark + -14 LUFS) + QA + upload kit
 *
 * Usage:
 *   node bot/bang-short.mjs --anime "Jujutsu Kaisen" --character "Toji Fushiguro" [--character2 "Suguru Geto"] [--tts] [--voice am_onyx]
 */
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { extname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const has = f => args.includes('--' + f);

const topicId = val('topic', '');
let selectedTopic = null;
if (topicId) {
  const cat = JSON.parse(readFileSync('data/story-topics-3m.json', 'utf8'));
  selectedTopic = (cat.topics || []).find(t => t.id === topicId);
  if (!selectedTopic) { console.error(`Unknown --topic "${topicId}"`); process.exit(1); }
}

const anime = val('anime', selectedTopic?.anime || 'Jujutsu Kaisen');
const char1 = val('character', selectedTopic?.character || 'Toji Fushiguro');
const char2 = val('character2', selectedTopic?.character2 || 'Suguru Geto');
const voiceId = val('voice', 'am_onyx');
const musicGain = val('music-gain', '0.30');
const style3d = val('style3d', 'crimson-aura');
const use3d = style3d !== 'off';
const isStory = has('story') || Boolean(selectedTopic);
const customTurnsPath = val('turns', '');
const minDur = Number(val('min-dur', '52'));
const maxDur = Number(val('max-dur', '58'));
const fps = 30;
let dur = isStory ? 54 : 19;

const pairSlug = `${char1}${char2 ? '-vs-' + char2 : ''}`.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 32);
const jobId = `zenkuro-${new Date().toISOString().slice(0, 10)}-bang-${selectedTopic ? selectedTopic.id : (isStory ? 'story-' : '') + pairSlug}`;
const charDir = join('01-INPUT', 'characters', pairSlug);
const bangOutDir = join('03-OUTPUT', 'bang', jobId);

mkdirSync('out', { recursive: true });
mkdirSync(bangOutDir, { recursive: true });
mkdirSync('01-INPUT/audio/generated', { recursive: true });
mkdirSync('03-OUTPUT/final', { recursive: true });
mkdirSync('03-OUTPUT/posters', { recursive: true });
mkdirSync('03-OUTPUT/upload-kits', { recursive: true });

// 1) Fetch real anime character images OR generate original Blender 5.3 cel-shaded 3D plates (--blender)
const metaPath = join(charDir, 'meta.json');
if (has('blender')) {
  const brArgs = ['bot/blender-bridge.mjs', '--out', charDir, '--anime', anime, '--hero-name', char1, '--foe-name', char2 || 'Rival'];
  const br = spawnSync('node', brArgs, { stdio: 'inherit' });
  if (br.status !== 0 || !existsSync(metaPath)) process.exit(br.status ?? 1);
} else if (!existsSync(metaPath) || has('refresh')) {
  const srArgs = ['bot/anime-search.mjs', '--anime', anime, '--character', char1, '--max', '4', '--out', charDir];
  if (char2) srArgs.push('--character2', char2);
  const sr = spawnSync('node', srArgs, { stdio: 'inherit' });
  if (sr.status !== 0 || !existsSync(metaPath)) process.exit(sr.status ?? 1);
}
const meta = JSON.parse(readFileSync(metaPath, 'utf8'));
const hero = meta.characters[0];
const foe = meta.characters[1] || meta.characters[0];

function toDataUri(filePath) {
  const ext = extname(filePath).toLowerCase();
  const mime = ext === '.png' ? 'image/png' : ext === '.webp' ? 'image/webp' : 'image/jpeg';
  return `data:${mime};base64,${readFileSync(filePath).toString('base64')}`;
}
function pickImg(ch, idx) {
  const arr = ch?.images || [];
  return arr[idx % Math.max(1, arr.length)] || { file: '', source: anime };
}

const h0 = pickImg(hero, 0);
const h1 = pickImg(hero, 1);
const h2 = pickImg(hero, 2);
const h3 = pickImg(hero, 3);
const f0 = pickImg(foe, 0);
const f1 = pickImg(foe, 1);
const f2 = pickImg(foe, 2);
const f3 = pickImg(foe, 3);

// 2) Hook + Title + Story Turns
const shortHero = hero.name.split(/\s+/)[0];
const shortFoe = foe.name.split(/\s+/)[0];
const hookLine = val(
  'hook',
  selectedTopic?.hook || `You bet on cursed rank - why do 99% of fighters lose to ${shortHero} in 3 seconds before you even blink?`
);
const coverText = val('thumb', selectedTopic?.thumb || 'ZERO ENERGY');
const cleanTitlePair = `${shortHero} vs ${shortFoe}`.slice(0, 22).trim();
const title = val('title', selectedTopic?.title || `${cleanTitlePair}: 3s Clash #Shorts`);
const altTitle = selectedTopic?.altTitle || `${cleanTitlePair} - Full Breakdown #Shorts`;

const hookScorer = existsSync('.claude/skills/yt-script/hookscore.py')
  ? '.claude/skills/yt-script/hookscore.py'
  : '02-WORK/tools/youtube-agent-skill/skills/yt-script/hookscore.py';
const titleLinter = existsSync('.claude/skills/yt-package/title.py')
  ? '.claude/skills/yt-package/title.py'
  : '02-WORK/tools/youtube-agent-skill/skills/yt-package/title.py';
if (existsSync(hookScorer)) spawnSync('python', [hookScorer, '--hook', hookLine], { stdio: 'inherit' });
if (existsSync(titleLinter)) spawnSync('python', [titleLinter, '--title', title, '--thumb', coverText], { stdio: 'inherit' });

const ta = spawnSync('node', ['bot/title-auditor.mjs', title], { stdio: 'inherit' });
if (ta.status !== 0) process.exit(ta.status ?? 1);

const defaultStoryTurns = [
  {
    speaker: 'NARRATOR', voice: 'am_onyx', speed: 1.05, pauseAfter: 0.45,
    spoken: `${hookLine} At the Tomb of the Star Corridor, ${shortFoe} thought the fight was already over.`,
    displayBefore: 'You bet on rank, yet', displayHl: 'zero energy', displayAfter: 'broke him.',
    hlDanger: false, roleLabel: `COLD OPEN · ${anime.toUpperCase()}`, ghost: hero.nativeName || 'ACT 01',
    imgA: h0, imgB: h1,
  },
  {
    speaker: shortHero.toUpperCase(), voice: 'am_fenrir', speed: 1.02, pauseAfter: 0.45,
    spoken: `You brought grade one curses to stop a man outside Jujutsu society. Look closer, kid. You never even tracked my movement.`,
    displayBefore: 'I fight outside your rules.', displayHl: 'Track me', displayAfter: 'if you can.',
    hlDanger: false, roleLabel: `${hero.name.toUpperCase()} · HERO DIALOGUE`, ghost: 'ZERO',
    imgA: h1, imgB: h2,
  },
  {
    speaker: shortFoe.toUpperCase(), voice: 'bm_george', speed: 1.0, pauseAfter: 0.45,
    spoken: `Arrogance won't save you without cursed energy. I'll summon special-grade spirits and crush every escape route you have.`,
    displayBefore: 'No cursed energy?', displayHl: 'Special Grade', displayAfter: 'ends this now.',
    hlDanger: true, roleLabel: `${foe.name.toUpperCase()} · OPPONENT COUNTERS`, ghost: foe.nativeName || 'CURSE',
    imgA: f0, imgB: f2,
  },
  {
    speaker: 'NARRATOR', voice: 'am_onyx', speed: 1.05, pauseAfter: 0.45,
    spoken: `That was the fatal trap. Every curse ${shortFoe} summoned became an open target. Before the dragon even finished roaring, ${shortHero} erased the gap.`,
    displayBefore: 'Fatal mistake. Speed', displayHl: 'erased the gap', displayAfter: 'before impact.',
    hlDanger: false, roleLabel: 'REVERSAL · TACTICAL BREAKDOWN', ghost: 'REVERSAL',
    imgA: f1, imgB: f3,
  },
  {
    speaker: shortHero.toUpperCase(), voice: 'am_fenrir', speed: 1.04, pauseAfter: 0.50,
    spoken: `Split the soul. Cut the summon. Check your blind spot—one slash through your dragon, and the fight is settled.`,
    displayBefore: 'Split the soul.', displayHl: 'One slash', displayAfter: 'and it is over.',
    hlDanger: true, roleLabel: `${hero.name.toUpperCase()} · FINAL BLOW`, ghost: '00:03',
    imgA: h3, imgB: f3,
  },
  {
    speaker: 'NARRATOR', voice: 'am_onyx', speed: 1.04, pauseAfter: 0.40,
    spoken: `Pure physical speed beat special-grade rank in three seconds flat. Drop your verdict in the comments—could anyone else survive ${shortHero} in round two?`,
    displayBefore: 'Pure steel settled it.', displayHl: 'Who survives', displayAfter: 'round two?',
    hlDanger: false, roleLabel: 'VERDICT · @ZENKUROANIME', ghost: 'PART 02',
    imgA: h3, imgB: h0,
  },
];
const slotMap = { h0, h1, h2, h3, f0, f1, f2, f3 };
const resolveTurnImgs = (t, i) => ({
  ...t,
  imgA: t.imgA?.file ? t.imgA : (slotMap[t.imgSlotA] || (i % 2 === 0 ? slotMap[`h${i % 4}`] : slotMap[`f${i % 4}`]) || h0),
  imgB: t.imgB?.file ? t.imgB : (slotMap[t.imgSlotB] || (i % 2 === 0 ? slotMap[`f${(i + 1) % 4}`] : slotMap[`h${(i + 1) % 4}`]) || f0),
});
const rawTurns = customTurnsPath && existsSync(customTurnsPath)
  ? JSON.parse(readFileSync(customTurnsPath, 'utf8'))
  : (selectedTopic?.turns || defaultStoryTurns);
const storyTurns = isStory ? rawTurns.map(resolveTurnImgs) : null;

// 3) Synthesize voice first in --story mode so audio timing drives camera cuts & beat drops
let voiceWav = null;
let timingData = null;
if (isStory) {
  const turnsJson = join('out', `${jobId}-turns.json`);
  const timingJson = join('out', `${jobId}-timing.json`);
  const diagWav = join('out', `${jobId}-dialogue.wav`);
  writeFileSync(turnsJson, JSON.stringify(storyTurns, null, 2));
  const dr = spawnSync('python', [
    'bot/tts-dialogue.py', '--turns', turnsJson, '--out-wav', diagWav,
    '--out-timing', timingJson, '--min-dur', String(minDur), '--max-dur', String(maxDur),
  ], { stdio: 'inherit' });
  if (dr.status !== 0 || !existsSync(timingJson)) process.exit(dr.status ?? 1);
  timingData = JSON.parse(readFileSync(timingJson, 'utf8'));
  dur = Number((timingData.duration || 54).toFixed(1));
  voiceWav = diagWav;
}

// 4) Procedural 128 BPM dark phonk + beat SFX bed synced to actual turn starts
const beatStr = isStory && timingData
  ? timingData.turns.map(t => t.start).join(',')
  : '0.0,1.9,4.2,6.8,9.5,11.6,14.2,16.8';
const dropSec = isStory && timingData && timingData.turns[4]
  ? String(timingData.turns[4].start)
  : '11.6';
const genBed = join('01-INPUT', 'audio', 'generated', `${jobId}-bed.wav`);
const as = spawnSync('python', ['bot/audio-synth.py', '--out', genBed, '--dur', String(dur), '--bpm', '128', '--beats', beatStr, '--drop', dropSec], { stdio: 'inherit' });
const music = as.status === 0 && existsSync(genBed) ? genBed : null;
if (music) {
  const manifestPath = 'data/rights_manifest.json';
  let list = [];
  if (existsSync(manifestPath)) { try { list = JSON.parse(readFileSync(manifestPath, 'utf8')); } catch { list = []; } }
  if (!Array.isArray(list)) list = [];
  const rel = music.replaceAll('\\', '/');
  if (!list.some(x => x.file === rel)) {
    list.push({
      file: rel, job_id: jobId,
      source: 'bot/audio-synth.py (local numpy/soundfile synthesis)',
      creator: 'ZENKURO Studio', licence: '100% Original Audio — Zero Content ID',
      verificationStatus: 'verified', createdAt: new Date().toISOString(),
    });
    writeFileSync(manifestPath, JSON.stringify(list, null, 2));
  }
}

const narration = isStory
  ? storyTurns.map(t => `${t.speaker}: ${t.spoken}`).join(' ')
  : `${hookLine} ${shortFoe} summoned special-grade curses to end it fast. Instead, pure physical speed cut straight through every summon. Wait until you see why`;
const job = {
  job_id: jobId,
  date: new Date().toISOString().slice(0, 10),
  series: anime,
  format: isStory ? `9:16 Story Short (${dur}s, Multi-Voice Bang-Motion)` : '9:16 Short (Bang-Motion GSAP)',
  width: 1080, height: 1920, fps, durationSec: dur,
  title, narration,
  rights: 'original Bang-Motion GSAP motion graphics + procedural audio + Kokoro TTS; third-party commentary stills logged in meta.json',
  assets: ['bang-motion-gsap-world', ...[h0, h1, h2, h3, f0, f1, f2, f3].map(x => x.file).filter(Boolean)],
  musicNeeded: Boolean(music),
  musicFile: music ? music.replaceAll('\\', '/') : undefined,
  createdAt: new Date().toISOString(),
};
const jobPath = join('out', `${jobId}-job.json`);
writeFileSync(jobPath, JSON.stringify(job, null, 2));

const rg = spawnSync('node', ['bot/rights-gate.mjs', jobPath], { stdio: 'inherit' });
if (rg.status !== 0) process.exit(rg.status ?? 1);

// Single-narrator Kokoro TTS for 19s non-story mode
if (!isStory && has('tts')) {
  const rawWav = join('out', `${jobId}-voice.wav`);
  const paddedWav = join('out', `${jobId}-voice19.wav`);
  const kr = spawnSync('python', ['bot/tts-kokoro.py', '--text', narration, '--out', rawWav, '--voice', voiceId, '--speed', '1.08'], { stdio: 'inherit' });
  if (kr.status !== 0 || !existsSync(rawWav)) {
    spawnSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'bot/tts.ps1', '-Text', narration, '-Out', rawWav], { stdio: 'inherit' });
  }
  if (existsSync(rawWav)) {
    const durProbe = spawnSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', rawWav], { encoding: 'utf8' });
    const rawDur = Number((durProbe.stdout || '').trim()) || 16;
    const atempo = rawDur > 18.2 ? `atempo=${(rawDur / 17.8).toFixed(2)},` : '';
    spawnSync('ffmpeg', ['-y', '-v', 'error', '-i', rawWav, '-af', `${atempo}apad=whole_dur=${dur}`, '-t', String(dur), '-ar', '44100', '-ac', '1', paddedWav], { stdio: 'inherit' });
    if (existsSync(paddedWav)) voiceWav = paddedWav;
  }
}

// 5) Build self-contained Bang-Motion 9:16 HTML5 GSAP world (embedded real anime images -> zero CORS via file://)
const gsapInline = existsSync('bot/vendor/gsap.min.js')
  ? `<script>${readFileSync('bot/vendor/gsap.min.js', 'utf8')}</script>`
  : `<script src="https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js"></script>`;
const esc = s => String(s || '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// Build zone markup & GSAP choreography (either 6-zone >=50s story mode or 3-zone 19s quick cut)
const zoneCenters = [
  { x: 540, y: 960, ox: 0, oy: 0 },
  { x: 2440, y: 960, ox: 1900, oy: 0 },
  { x: 4340, y: 960, ox: 3800, oy: 0 },
  { x: 4340, y: 2960, ox: 3800, oy: 2000 },
  { x: 2440, y: 2960, ox: 1900, oy: 2000 },
  { x: 540, y: 2960, ox: 0, oy: 2000 },
];

const storyMarkup = isStory ? storyTurns.map((t, idx) => {
  const z = zoneCenters[idx % zoneCenters.length];
  const danger = t.hlDanger ? ' r' : '';
  const ringSvg = idx % 2 === 0
    ? `<svg class="anno${danger}" id="anno${idx}" style="position:absolute;left:${z.ox + 70}px;top:${z.oy + 280}px;width:580px;height:740px;overflow:visible" viewBox="0 0 580 740"><path id="path${idx}" d="M35 380 C25 140 160 30 300 30 C470 30 555 170 545 380 C535 595 430 705 280 705 C140 705 45 575 35 380 Z"/></svg>`
    : `<svg class="anno${danger}" id="anno${idx}" style="position:absolute;left:${z.ox + 90}px;top:${z.oy + 1010}px;width:880px;height:120px;overflow:visible" viewBox="0 0 880 120"><path id="path${idx}" d="M10 80 Q440 35 860 72"/></svg>`;
  return `
    <div class="ghost" id="ghost${idx}" style="left:${z.ox + 80}px;top:${z.oy + 230}px">${esc(t.ghost)}</div>
    <div class="cut" id="cutA${idx}" style="left:${z.ox + 90}px;top:${z.oy + 300}px;width:540px;height:700px"><img src="${toDataUri(t.imgA.file)}" alt="${esc(t.speaker)}"></div>
    <div class="cut" id="cutB${idx}" style="left:${z.ox + 410}px;top:${z.oy + 630}px;width:580px;height:450px"><img src="${toDataUri(t.imgB.file)}" alt="${esc(t.speaker)} detail"></div>
    ${ringSvg}
    <div class="src${danger}" id="src${idx}" style="left:${z.ox + 90}px;top:${z.oy + 1110}px">${esc(t.roleLabel)}</div>
    <div class="line" id="line${idx}" style="left:${z.ox + 90}px;top:${z.oy + 1175}px;font-size:84px;line-height:1.02">${esc(t.displayBefore)} <span class="hl${danger}"><i></i><b>${esc(t.displayHl)}</b></span> ${esc(t.displayAfter)}</div>
    <div class="hand" id="hand${idx}" style="left:${z.ox + 90}px;top:${z.oy + 1485}px">VOICE · ${esc(t.speaker)}</div>`;
}).join('\n') : '';

const storyChoreoJs = isStory ? timingData.turns.map((tm, idx) => {
  const z = zoneCenters[idx % zoneCenters.length];
  const nextEnd = idx + 1 < timingData.turns.length ? timingData.turns[idx + 1].start : dur;
  const s = tm.start;
  const span = Math.max(2.5, nextEnd - s);
  const textAt = +(s + 0.85).toFixed(2);
  const outAt = +(Math.max(textAt + 1.0, nextEnd - 0.55)).toFixed(2);
  const moveStr = idx === 0
    ? `tl.set(C,{x:${z.ox + 360},y:${z.oy + 650},z:1.45,onUpdate:applyCam},0);`
    : `into(${s.toFixed(2)},${z.x},${z.oy + 650},1.46);settle(${s.toFixed(2)},${z.ox + 420},${z.oy + 760},1.50);`;
  const flyFrom = idx % 2 === 0 ? `{x:240,y:0,rotate:-5,scale:.92}` : `{x:-220,y:80,rotate:5,scale:.93}`;
  return `
  // Story Zone ${idx + 1}: ${tm.speaker} (${s.toFixed(2)}s -> ${nextEnd.toFixed(2)}s)
  ${moveStr}
  tl.fromTo('#ghost${idx}',{opacity:0,y:36},{opacity:1,y:0,duration:.8,ease:'power2.out'},${(s + 0.05).toFixed(2)});
  fly('#cutA${idx}',${(s + 0.08).toFixed(2)},{from:${flyFrom}});
  look(${(s + 0.95).toFixed(2)},${z.ox + 640},${z.oy + 810},1.28,${Math.min(0.65, span * 0.2).toFixed(2)});
  fly('#cutB${idx}',${(s + 1.05).toFixed(2)},{from:{x:0,y:220,rotate:4,scale:.93}});
  home(${(s + 1.60).toFixed(2)},${z.x},${z.y},.65);
  label('#src${idx}',${(s + 0.55).toFixed(2)});
  label('#hand${idx}',${(s + 0.70).toFixed(2)});
  say('#line${idx}',${textAt});
  draw('#path${idx}',${(textAt + 0.35).toFixed(2)},.65);
  breath(${textAt},${outAt},1.03);
  ${idx < timingData.turns.length - 1 ? `unsay('#line${idx}',${outAt});unlabel('#src${idx}',${outAt});unlabel('#hand${idx}',${outAt});tl.to('#path${idx}',{opacity:0,duration:.2},${outAt});` : ''}
  `;
}).join('\n') : '';

const quickMarkup = `
    <!-- ZONE 1: HERO HOOK (center ~ 540, 960) -->
    <div class="ghost" id="ghost1" style="left:80px;top:240px">${esc(hero.nativeName || anime.toUpperCase())}</div>
    <div class="cut" id="cutH0" style="left:90px;top:300px;width:540px;height:720px"><img src="${toDataUri(h0.file)}" alt="${esc(hero.name)}"></div>
    <div class="cut" id="cutH1" style="left:420px;top:640px;width:570px;height:460px"><img src="${toDataUri(h1.file)}" alt="${esc(hero.name)} action"></div>
    <svg class="anno" id="anno1" style="position:absolute;left:70px;top:280px;width:580px;height:760px;overflow:visible" viewBox="0 0 580 760"><path id="ring1" d="M35 390 C25 140 160 30 300 30 C470 30 555 170 545 390 C535 610 430 725 280 725 C140 725 45 590 35 390 Z"/></svg>
    <div class="src" id="src1" style="left:90px;top:1140px">${esc(hero.name.toUpperCase())} · ANILIST / WIKI</div>
    <div class="line" id="line1" style="left:90px;top:1210px">You bet on rank, yet <span class="hl"><i></i><b>zero energy</b></span> broke him.</div>
    <div class="hand" id="hand1" style="left:90px;top:1450px">${esc(anime.toUpperCase())} · 3.0 SEC CLASH</div>

    <!-- ZONE 2: OPPONENT SUMMON (center ~ 2440, 960) -->
    <div class="ghost" id="ghost2" style="left:1980px;top:240px">${esc(foe.nativeName || 'CURSE')}</div>
    <div class="cut" id="cutF0" style="left:1980px;top:310px;width:500px;height:680px"><img src="${toDataUri(f0.file)}" alt="${esc(foe.name)}"></div>
    <div class="cut" id="cutF1" style="left:2120px;top:620px;width:780px;height:480px"><img src="${toDataUri(f1.file)}" alt="${esc(foe.name)} summon"></div>
    <div class="src r" id="src2" style="left:1980px;top:1140px">${esc(foe.name.toUpperCase())} · ANILIST / WIKI</div>
    <div class="line" id="line2" style="left:1980px;top:1210px">${esc(shortFoe)} unleashed <span class="hl r"><i></i><b>Special Grade</b></span> curses.</div>

    <!-- ZONE 3: PAYOFF VERDICT (center ~ 2440, 2960) -->
    <div class="ghost" id="ghost3" style="left:1960px;top:2220px">00:03</div>
    <div class="cut" id="cutH2" style="left:1980px;top:2290px;width:880px;height:540px"><img src="${toDataUri(h3.file)}" alt="${esc(hero.name)} victory"></div>
    <div class="cut" id="cutF2" style="left:2300px;top:2660px;width:580px;height:400px"><img src="${toDataUri(f3.file)}" alt="${esc(foe.name)} defeated"></div>
    <svg class="anno" id="anno3" style="position:absolute;left:1980px;top:2840px;width:880px;height:140px;overflow:visible" viewBox="0 0 880 140"><path id="lineDraw3" d="M10 95 Q440 45 860 88"/></svg>
    <div class="src" id="src3" style="left:1980px;top:3100px">RESULT · SPEED BEATS CURSED ENERGY</div>
    <div class="line" id="line3" style="left:1980px;top:3170px">Pure steel <span class="hl"><i></i><b>settled it</b></span> in 3 seconds.</div>`;

const quickChoreoJs = `
tl.set(C,{x:360,y:660,z:1.45,onUpdate:applyCam},0);
tl.fromTo('#ghost1',{opacity:0,y:36},{opacity:1,y:0,duration:1.0,ease:'power2.out'},.1);
fly('#cutH0',.15);
look(1.6,700,860,1.38,1.0);
fly('#cutH1',1.8,{from:{x:280,y:0,rotate:-5,scale:.92}});
home(2.8,540,960,.85);
say('#line1',3.7);
draw('#ring1',4.2,.65);label('#src1',4.0);label('#hand1',4.5);
breath(3.7,6.0,1.03);
unsay('#line1',6.0);unlabel('#src1',6.0);unlabel('#hand1',6.0);tl.to('#ring1',{opacity:0,duration:.2},6.0);

into(6.8,2250,650,1.45);settle(6.8,2420,800,1.52);
tl.fromTo('#ghost2',{opacity:0,x:80},{opacity:1,x:0,duration:.9,ease:'power2.out'},6.9);
fly('#cutF0',6.95,{from:{x:220,y:0,rotate:5,scale:.92}});
look(8.1,2520,860,1.3,1.0);
fly('#cutF1',8.2,{from:{x:0,y:260,rotate:-4,scale:.94}});
home(9.2,2440,960,.85);
label('#src2',10.0);
say('#line2',10.1);
breath(10.1,11.9,1.03);
unsay('#line2',11.9);unlabel('#src2',11.9);

into(12.6,2440,2600,1.48);settle(12.6,2420,2560,1.42);
tl.fromTo('#ghost3',{opacity:0,y:40},{opacity:1,y:0,duration:.9,ease:'power2.out'},12.7);
fly('#cutH2',12.75,{from:{x:-220,y:0,rotate:-4,scale:.94}});
look(13.9,2590,2860,1.3,1.0);
fly('#cutF2',14.0,{from:{x:220,y:80,rotate:4,scale:.92}});
home(15.0,2440,2960,.85);
draw('#lineDraw3',15.8,.6);
label('#src3',15.9);
say('#line3',16.0);
breath(16.0,DUR,1.03);`;

const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>${esc(title)}</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700;800&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{--bg:#0B0B0C;--ink:#F5F2EA;--yel:#FFD400;--red:#EF4444;--cyan:#22D3EE;--mute:#B9B3A6}
html,body{margin:0;height:100%;background:#060608;overflow:hidden}
#stage{position:absolute;left:50%;top:50%;width:1080px;height:1920px;overflow:hidden;background:var(--bg);font-family:"Barlow Condensed",Arial,sans-serif;color:var(--ink);${use3d ? 'perspective:1400px;' : ''}}
#aura3d{position:absolute;inset:0;width:1080px;height:1920px;pointer-events:none;z-index:1;mix-blend-mode:screen;opacity:.82}
#world{position:absolute;inset:0;transform-origin:0 0;will-change:transform;z-index:2;${use3d ? 'transform-style:preserve-3d;' : ''}}
#filters{position:fixed;width:0;height:0;opacity:0;pointer-events:none}
.paper{position:absolute;inset:-2400px;${use3d ? 'transform:translateZ(-300px) scale(1.22);' : ''}background:radial-gradient(circle at 600px 700px,rgba(34,211,238,.12),transparent 42%),radial-gradient(circle at 2500px 800px,rgba(255,212,0,.11),transparent 42%),radial-gradient(circle at 4400px 900px,rgba(239,68,68,.16),transparent 46%),radial-gradient(circle at 4400px 2800px,rgba(34,211,238,.12),transparent 44%),radial-gradient(circle at 2500px 2800px,rgba(239,68,68,.15),transparent 45%),radial-gradient(circle at 600px 2800px,rgba(255,212,0,.14),transparent 45%),var(--bg)}
.grain{position:absolute;inset:-2400px;pointer-events:none;opacity:.14;mix-blend-mode:overlay;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='240' height='240'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='240' height='240' filter='url(%23n)'/%3E%3C/svg%3E")}
.ghost{position:absolute;font-weight:800;font-size:290px;line-height:.85;letter-spacing:-.02em;color:transparent;-webkit-text-stroke:3px rgba(245,242,234,.14);white-space:nowrap;opacity:0;${use3d ? 'transform:translateZ(-180px);' : ''}}
.cut{position:absolute;opacity:0;overflow:hidden;border:2px solid rgba(255,255,255,.18);box-shadow:0 28px 90px rgba(0,0,0,.9),inset 0 1px 0 rgba(255,255,255,.22);will-change:transform,filter;${use3d ? 'transform:translateZ(30px);' : ''}}
.cut img{display:block;width:100%;height:100%;object-fit:cover;filter:contrast(1.1) saturate(1.14)}
.cut::after{content:"";position:absolute;inset:0;background:linear-gradient(180deg,transparent 55%,rgba(11,11,12,.88))}
.src{position:absolute;font-family:"IBM Plex Mono",monospace;font-size:24px;letter-spacing:.08em;color:var(--ink);padding:8px 14px;background:rgba(11,11,12,.84);border-left:5px solid var(--yel);opacity:0;white-space:nowrap;${use3d ? 'transform:translateZ(90px);' : ''}}
.src.r{border-left-color:var(--red)}
.line{position:absolute;width:860px;font-weight:700;font-size:94px;line-height:.96;letter-spacing:-.01em;color:var(--ink);opacity:0;text-shadow:0 8px 30px rgba(0,0,0,.95);${use3d ? 'transform:translateZ(105px);' : ''}}
.w{display:inline-block;white-space:nowrap;margin:0 .09em;opacity:0;will-change:transform,opacity}
.hl{position:relative;display:inline-block;color:var(--ink);padding:0 .14em;margin-left:-.04em}
.hl i{position:absolute;left:0;right:0;top:.06em;bottom:.02em;background:var(--yel);transform:scaleX(0);transform-origin:0 50%;z-index:0}
.hl b{position:relative;z-index:1;font-weight:inherit}
.hl.r b{color:var(--ink)}.hl.r i{background:var(--red)}
.anno{${use3d ? 'transform:translateZ(80px);' : ''}}
.anno *{fill:none;stroke:var(--yel);stroke-width:6;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:18 14}
.anno.r *{stroke:var(--red)}
.hand{position:absolute;font-family:"IBM Plex Mono",monospace;font-size:32px;font-weight:500;letter-spacing:.06em;color:var(--yel);opacity:0;white-space:nowrap;${use3d ? 'transform:translateZ(95px);' : ''}}
.vig{position:absolute;inset:0;pointer-events:none;background:radial-gradient(85% 75% at 50% 48%,transparent 48%,rgba(0,0,0,.62) 100%)}
.brand{position:absolute;top:236px;right:150px;font-family:"IBM Plex Mono",monospace;font-size:26px;font-weight:500;letter-spacing:.06em;color:rgba(245,242,234,.55);pointer-events:none}
#dbg{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);display:none;gap:12px;align-items:center;padding:10px 16px;border-radius:14px;background:rgba(14,16,22,.9);color:#cfd5e3;font:13px system-ui;z-index:50}
#dbg input{width:320px}#dbg span{font-variant-numeric:tabular-nums;min-width:6ch}
</style>
</head>
<body>
<svg id="filters"><defs></defs></svg>
<div id="stage">
  <canvas id="aura3d" width="1080" height="1920"></canvas>
  <div id="world">
    <div class="paper"></div><div class="grain"></div>
    ${isStory ? storyMarkup : quickMarkup}
  </div>
  <div class="vig"></div>
  <div id="dbg"><button id="dPlay">Pause</button><input id="dScrub" type="range" min="0" max="1000" value="0"><span id="dClock">0.00s</span></div>
</div>
${gsapInline}
<script>
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const W=1080,H=1920,DUR=${dur};
function fit(){const s=Math.min(innerWidth/W,innerHeight/H);$('#stage').style.transform=\`translate(-50%,-50%) scale(\${s})\`;}
addEventListener('resize',fit);fit();

const defs=$('#filters defs');let fc=0;
function makeBlur(){const id='mb'+(fc++),NS='http://www.w3.org/2000/svg';const f=document.createElementNS(NS,'filter');f.id=id;
  f.setAttribute('x','-70%');f.setAttribute('y','-70%');f.setAttribute('width','240%');f.setAttribute('height','240%');
  const g=document.createElementNS(NS,'feGaussianBlur');g.setAttribute('stdDeviation','0 0');f.appendChild(g);defs.appendChild(f);return {url:\`url(#\${id})\`,node:g};}
function blurTween(tl,targets,at,from,to,dur,{ease='power3.out',ax=1,ay=.08}={}){const b=makeBlur(),o={v:from};tl.set(targets,{filter:b.url},at);
  tl.to(o,{v:to,duration:dur,ease,onUpdate(){b.node.setAttribute('stdDeviation',\`\${(o.v*ax).toFixed(2)} \${(o.v*ay).toFixed(2)}\`);}},at);tl.set(targets,{filter:'none'},at+dur);}
const VERT={ax:.1,ay:1},HORZ={ax:1,ay:.1};

$$('.line').forEach(el=>{const out=[];el.childNodes.forEach(n=>{if(n.nodeType===3){n.textContent.split(/\\s+/).filter(Boolean).forEach(w=>{const s=document.createElement('span');s.className='w';s.textContent=w;out.push(s);});}
  else{const s=document.createElement('span');s.className='w';s.appendChild(n.cloneNode(true));out.push(s);}});el.textContent='';out.forEach(s=>el.appendChild(s));});

const tl=gsap.timeline({paused:true});const rig=$('#world');const words=el=>$$('.w',el);
const say=(sel,at,{dur=.42,st=.06}={})=>{const el=$(sel),ws=words(el);tl.set(el,{opacity:1},at);
  tl.fromTo(ws,{opacity:0,yPercent:55,scaleY:1.2},{opacity:1,yPercent:0,scaleY:1,duration:dur,ease:'power4.out',stagger:st,immediateRender:false},at);
  blurTween(tl,el,at,20,0,dur+st*ws.length,VERT);
  $$('.hl i',el).forEach((h,i)=>{
    const t=at+st*ws.length+.08+i*.12;
    tl.fromTo(h,{scaleX:0},{scaleX:1,duration:.28,ease:'power3.out',immediateRender:false},t);
    const par=h.parentElement;
    if(!par.classList.contains('r')){const b=par.querySelector('b');if(b)tl.to(b,{color:'#111111',duration:.16,ease:'none'},t+.06);}
  });};
const unsay=(sel,at,{dur=.25}={})=>{const el=$(sel),ws=words(el);tl.to(ws,{opacity:0,yPercent:-40,duration:dur,ease:'power2.in',stagger:.015},at);
  blurTween(tl,el,at,0,26,dur+.08,{ease:'power2.in',...VERT});tl.set(el,{opacity:0},at+dur+.1);};
const fly=(sel,at,{from={x:0,y:70,rotate:0,scale:1.05},dur=.75,ease='power4.out',float=true}={})=>{const el=$(sel);
  tl.fromTo(el,{opacity:0,...from},{opacity:1,x:0,y:0,rotate:0,scale:1,duration:dur,ease,immediateRender:false},at);
  blurTween(tl,el,at,32,0,dur*.7,Math.abs(from.x||0)>Math.abs(from.y||0)?HORZ:VERT);
  if(float)tl.to(el,{y:-18,rotate:1.2,scale:1.02,duration:1.6+((at*7)%1)*.3,ease:'sine.inOut',yoyo:true,repeat:-1},at+dur);};
const draw=(sel,at,dur=.6)=>{const p=$(sel);tl.set(p,{opacity:0},0);tl.set(p,{opacity:1},at);const o={v:0};
  tl.to(o,{v:1,duration:dur,ease:'power2.inOut',onUpdate(){p.style.clipPath=\`inset(-240px \${(1-o.v)*100}% -240px -240px)\`;}},at);};
const label=(sel,at)=>tl.fromTo($(sel),{opacity:0,y:12},{opacity:1,y:0,duration:.35,ease:'power3.out',immediateRender:false},at);
const unlabel=(sel,at)=>tl.to($(sel),{opacity:0,duration:.2},at);

const C={x:540,y:960,z:1};
const USE3D=${use3d ? 'true' : 'false'};
const AURA=$('#aura3d')?.getContext('2d');
const PTS=Array.from({length:72},(_,i)=>({a:(i*137.5)*Math.PI/180,r:140+((i*53)%360),y:((i*173)%1920),vy:70+((i*29)%110),sz:2+(i%4),hue:i%3}));
function renderAura(t){
  if(!AURA||!USE3D)return;
  AURA.clearRect(0,0,1080,1920);
  const rot=t*0.35;
  for(let i=0;i<PTS.length;i++){
    const p=PTS[i];
    const ang=p.a+rot;
    const x3=Math.cos(ang)*p.r;
    const z3=Math.sin(ang)*p.r+420;
    const sc=520/(520+z3);
    const sx=540+x3*sc;
    const sy=(1920-((p.y+t*p.vy)%1920));
    const rad=Math.max(1,p.sz*sc*1.9);
    AURA.beginPath();
    AURA.arc(sx,sy,rad,0,Math.PI*2);
    AURA.fillStyle=p.hue===0?'rgba(255,212,0,0.42)':p.hue===1?'rgba(239,68,68,0.40)':'rgba(34,211,238,0.34)';
    AURA.fill();
  }
}
function applyCam(){
  const t=tl.time();
  const ry=USE3D?Math.sin(t*0.8)*2.4:0;
  const rx=USE3D?Math.cos(t*0.6)*1.6:0;
  rig.style.transform=\`translate(\${540-C.x*C.z}px,\${960-C.y*C.z}px) scale(\${C.z})\`+(USE3D?\` rotateY(\${ry.toFixed(2)}deg) rotateX(\${rx.toFixed(2)}deg)\`:'');
  renderAura(t);
}
const look=(at,x,y,z,dur=1.1,ease='sine.inOut')=>tl.to(C,{x,y,z,duration:dur,ease,onUpdate:applyCam},at);
const home=(at,x=540,y=960,dur=.9)=>look(at,x,y,1,dur,'power2.inOut');
const into=(cutAt,x,y,z)=>tl.to(C,{x,y,z,duration:.75,ease:'power2.in',onUpdate:applyCam},cutAt-.75);
const settle=(cutAt,x,y,z)=>tl.to(C,{x,y,z:z*.94,duration:.85,ease:'power3.out',onUpdate:applyCam},cutAt);
const breath=(a,b,z)=>tl.to(C,{z,duration:b-a,ease:'sine.inOut',onUpdate:applyCam},a);

${isStory ? storyChoreoJs : quickChoreoJs}
tl.to({},{duration:.01},DUR);

const q=new URLSearchParams(location.search);
function start(){tl.play(0);}
tl.eventCallback('onComplete',()=>start());
window.OPENER={W,H,DURATION:DUR,tl,ready:false,seek(t){tl.pause(t,false);applyCam();if(gsap.ticker.tick)gsap.ticker.tick();},play:start};
addEventListener('keydown',e=>{if(/^[rR]$/.test(e.key))start();if(e.code==='Space'){e.preventDefault();tl.paused()?tl.play():tl.pause();}});
if(q.has('debug')){const dbg=$('#dbg');dbg.style.display='flex';const sc=$('#dScrub'),ck=$('#dClock');let drag=false;
  gsap.ticker.add(()=>{if(!drag)sc.value=String(tl.time()/DUR*1000);ck.textContent=tl.time().toFixed(2)+'s';$('#dPlay').textContent=tl.paused()?'Play':'Pause';});
  sc.addEventListener('pointerdown',()=>{drag=true;tl.pause();});addEventListener('pointerup',()=>drag=false);
  sc.addEventListener('input',()=>{tl.pause();tl.time(sc.value/1000*DUR);});$('#dPlay').onclick=()=>tl.paused()?tl.play():tl.pause();}
document.fonts.ready.then(()=>{applyCam();window.OPENER.ready=true;if(!q.has('clean'))start();});
</script>
</body>
</html>`;

const htmlPath = join(bangOutDir, 'index.html');
writeFileSync(htmlPath, html);
console.log(`BANG HTML -> ${htmlPath}`);

// 6) Capture key-second visual snaps + deterministic 30fps frames via headless Chromium CDP (zero Puppeteer dep)
async function renderWithCdp() {
  const chromeShell = resolve('bot/remotion/node_modules/.remotion/chrome-headless-shell/158.0.8127.2-remotion-v3/win64/chrome-headless-shell-win64/chrome-headless-shell.exe');
  const useShell = existsSync(chromeShell);
  const chromeExe = useShell ? chromeShell : 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
  const userDataDir = resolve('out', `${jobId}-cdp-profile`);
  const framesDir = resolve('out', `${jobId}-frames`);
  mkdirSync(userDataDir, { recursive: true });
  mkdirSync(framesDir, { recursive: true });

  const chromeArgs = [
    ...(useShell ? [] : ['--headless=new']),
    '--no-sandbox',
    '--disable-dev-shm-usage',
    '--remote-debugging-port=0',
    `--user-data-dir=${userDataDir}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--window-size=1080,1920',
    '--disable-gpu-sandbox',
    'about:blank',
  ];
  const child = spawn(chromeExe, chromeArgs, { stdio: ['ignore', 'ignore', 'pipe'] });

  let wsUrl = null;
  await new Promise((res, rej) => {
    const timer = setTimeout(() => rej(new Error('Chrome DevTools timeout')), 15000);
    child.stderr.on('data', chunk => {
      const m = chunk.toString().match(/DevTools listening on (ws:\/\/[^\s]+)/);
      if (m) { wsUrl = m[1]; clearTimeout(timer); res(); }
    });
    child.on('exit', code => { clearTimeout(timer); rej(new Error(`Chrome exited (${code}) before DevTools ready`)); });
  });

  const listUrl = wsUrl.replace(/^ws:/, 'http:').replace(/\/devtools\/browser\/.*$/, '/json/list');
  const targets = await (await fetch(listUrl)).json();
  const pageWs = targets.find(t => t.type === 'page')?.webSocketDebuggerUrl;
  if (!pageWs) throw new Error('No CDP page target found');

  const ws = new WebSocket(pageWs);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let msgId = 0;
  const pending = new Map();
  ws.onmessage = ev => {
    const d = JSON.parse(ev.data.toString());
    if (d.id && pending.has(d.id)) {
      const { res, rej } = pending.get(d.id);
      pending.delete(d.id);
      if (d.error) rej(new Error(d.error.message)); else res(d.result);
    }
  };
  const call = (method, params = {}) => new Promise((res, rej) => {
    const id = ++msgId;
    pending.set(id, { res, rej });
    ws.send(JSON.stringify({ id, method, params }));
  });

  try {
    await call('Page.enable');
    await call('Emulation.setDeviceMetricsOverride', { width: 1080, height: 1920, deviceScaleFactor: 1, mobile: false });
    const fileUrl = pathToFileURL(resolve(htmlPath)).href + '?clean=1';
    await call('Page.navigate', { url: fileUrl });
    for (let i = 0; i < 120; i++) {
      const r = await call('Runtime.evaluate', { expression: 'Boolean(window.OPENER && window.OPENER.ready)', returnByValue: true });
      if (r?.result?.value) break;
      await new Promise(r => setTimeout(r, 200));
    }

    // Visual check snaps at key moments (bang-motion step 5)
    const snapTimes = isStory && timingData
      ? timingData.turns.map(t => Number((t.start + 2.75).toFixed(2)))
      : [1.0, 4.4, 10.6, 16.5];
    for (const [idx, sec] of snapTimes.entries()) {
      await call('Runtime.evaluate', {
        expression: `new Promise(res=>{window.OPENER.seek(${sec});requestAnimationFrame(()=>requestAnimationFrame(res));})`,
        awaitPromise: true,
      });
      const shot = await call('Page.captureScreenshot', { format: 'png' });
      writeFileSync(join(bangOutDir, `snap_${idx + 1}_${sec}s.png`), Buffer.from(shot.data, 'base64'));
    }

    // Full 30fps deterministic frame export
    const total = Math.round(dur * fps);
    for (let n = 0; n < total; n++) {
      const t = (n / fps).toFixed(4);
      await call('Runtime.evaluate', {
        expression: `new Promise(res=>{window.OPENER.seek(${t});requestAnimationFrame(()=>requestAnimationFrame(res));})`,
        awaitPromise: true,
      });
      const shot = await call('Page.captureScreenshot', { format: 'jpeg', quality: 92 });
      writeFileSync(join(framesDir, `f${String(n).padStart(5, '0')}.jpg`), Buffer.from(shot.data, 'base64'));
      if (n % 60 === 0) process.stdout.write(`\rBANG FRAMES: ${n}/${total}`);
    }
    console.log(`\rBANG FRAMES: ${total}/${total} done.`);
  } finally {
    try { ws.close(); } catch {}
    try { child.kill(); } catch {}
    await new Promise(r => setTimeout(r, 250));
    try { rmSync(userDataDir, { recursive: true, force: true }); } catch {}
  }
  return framesDir;
}

const framesDir = await renderWithCdp();
const sceneMp4 = join('out', `${jobId}-scene.mp4`);
let ff = spawnSync('ffmpeg', ['-y', '-v', 'error', '-framerate', String(fps), '-start_number', '0', '-i', join(framesDir, 'f%05d.jpg'), '-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '18', '-pix_fmt', 'yuv420p', '-r', String(fps), sceneMp4], { stdio: 'inherit' });
if (ff.status !== 0 || !existsSync(sceneMp4)) {
  ff = spawnSync('ffmpeg', ['-y', '-v', 'error', '-framerate', String(fps), '-start_number', '0', '-i', join(framesDir, 'f%05d.jpg'), '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', String(fps), sceneMp4], { stdio: 'inherit' });
}
if (ff.status !== 0 || !existsSync(sceneMp4)) process.exit(ff.status ?? 1);
rmSync(framesDir, { recursive: true, force: true });

// 7) Editor mux + @ZenkuroAnime watermark + -14 LUFS
const finalMp4 = join('03-OUTPUT/final', `${jobId}_final.mp4`);
const edArgs = ['bot/editor.mjs', '--video', sceneMp4, '--job', jobPath, '--out', finalMp4];
if (voiceWav) edArgs.push('--audio', voiceWav);
if (music && existsSync(music)) edArgs.push('--music', music, '--music-gain', musicGain);
const er = spawnSync('node', edArgs, { stdio: 'inherit' });
if (er.status !== 0) process.exit(er.status ?? 1);

const posterSec = Math.max(1, dur - 2.5).toFixed(1);
const posterPng = join('03-OUTPUT/posters', `${jobId}.png`);
spawnSync('ffmpeg', ['-y', '-v', 'error', '-ss', posterSec, '-i', finalMp4, '-frames:v', '1', posterPng], { stdio: 'inherit' });
spawnSync('node', ['bot/qa-report.mjs'], { stdio: 'inherit' });

const seoExtra = selectedTopic?.seo ? [
  '',
  '## YouTube Shorts SEO Package (Mode E)',
  '',
  `**Target Queries:** ${selectedTopic.seo.searchQueries.join(' | ')}`,
  '',
  '**Description:**',
  selectedTopic.seo.description,
  '',
  `**Tags (${selectedTopic.seo.tags.length}):** ${selectedTopic.seo.tags.join(', ')}`,
  '',
  '**Pinned Comment (Comment Velocity Trigger):**',
  selectedTopic.seo.pinnedComment,
] : [];

writeFileSync(join('03-OUTPUT/upload-kits', `upload-${jobId}.md`), [
  `# SHORT-FORM SEO PACKAGE — ${jobId}`,
  '',
  `**Video:** \`${finalMp4}\``,
  `**Interactive Bang-Motion HTML:** \`${htmlPath}\``,
  `**Cover Frame / Poster:** \`${posterPng}\``,
  `**Primary Title (${title.length}/52 chars):** ${title}`,
  `**A/B Variant Title (${altTitle.length}/52 chars):** ${altTitle}`,
  `**Cover Frame Text:** "${coverText}"`,
  `**Character Provenance:** \`${metaPath.replaceAll('\\', '/')}\` (${meta.rightsStatus})`,
  `**Note:** Real anime stills fetched from AniList/Wiki for transformative commentary; verify fair-use compliance before publishing.`,
  ...seoExtra,
].join('\n'));
console.log(`BANG SHORT READY -> ${finalMp4} | HTML -> ${htmlPath}`);
