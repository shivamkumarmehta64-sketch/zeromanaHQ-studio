#!/usr/bin/env node
// Agent 02 WRITER — story → timed script (HOOK/PROBLEM/BUILD/RESULT/CTA),
// dialogue lines, scene prompts, narration text + SRT captions for Editor.
// Usage: node bot/writer.mjs [--story out/story.json] [--out out/script.json]
import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const storyPath = val('story', 'out/story.json');
const story = existsSync(storyPath) ? JSON.parse(readFileSync(storyPath, 'utf8')) : { premise: 'He had no plan, no experience — only one idea and a deadline.' };
const premise = story.premise || story.idea || '';

function splitSentences(t) {
  const parts = t.match(/[^.!?]+[.!?]+["']?\s*|[^.!?]+$/g) || [t];
  return parts.map(s => s.trim()).filter(Boolean);
}
const s = splitSentences(premise);
const line = (i, fb) => s[i] || fb;

const scenes = [
  { beat: 'HOOK', start: 0, end: 8, narrator: line(0, 'He was broke, had no experience, and no plan... but one idea changed everything.'), visualPrompt: 'Dramatic push-in on subject; bold hook text; accent glow; cinematic dark background.' },
  { beat: 'PROBLEM', start: 8, end: 20, narrator: line(1, 'He was tired of being stuck, so he decided to build something real.'), visualPrompt: 'Problem beat: stacked obstacle cards, desaturated tones, slow pan.' },
  { beat: 'BUILD', start: 20, end: 40, narrator: line(2, premise), visualPrompt: 'Build beat: system diagram assembling step by step; visual reset every ~3s.' },
  { beat: 'RESULT', start: 40, end: 55, narrator: line(1, 'Then the result spoke for itself.'), visualPrompt: 'Payoff: bright reveal, spring scale-in, underline sweep.' },
  { beat: 'CTA', start: 55, end: 60, narrator: 'Follow for the next episode.', visualPrompt: 'End card: series name + handle; loop-friendly hold.' },
];
// Shorts contract is 16-22s: compress beats proportionally for rendering while
// keeping the 5-beat structure. Keep full timings in scriptFull for 16:9 recaps.
const SHORT_TOTAL = 19;
const scenesShort = scenes.map(sc => ({
  ...sc,
  start: +(sc.start / 60 * SHORT_TOTAL).toFixed(2),
  end: +(sc.end / 60 * SHORT_TOTAL).toFixed(2),
}));
const script = {
  agent: '02 WRITER',
  tone: 'Direct, fast, facilitator-narrator; no hype claims.',
  scenesShort,
  scenesFull: scenes,
  dialogue: [
    { speaker: 'CHARACTER 1', line: "There's no way this works..." },
    { speaker: 'CHARACTER 2', line: 'It does the hard part for you.' },
    { speaker: 'CHARACTER 1', line: "Wait... that's actually insane." },
  ],
  narrationText: scenesShort.map(x => x.narrator).join(' '),
  outputs: ['Full video script', 'Dialogue & voice lines', 'Scene-by-scene prompts', 'Timing & pacing', 'Ready for production'],
  createdAt: new Date().toISOString(),
};
const srtTime = (n) => {
  const h = String(Math.floor(n / 3600)).padStart(2, '0');
  const m = String(Math.floor(n % 3600 / 60)).padStart(2, '0');
  const sec = String(Math.floor(n % 60)).padStart(2, '0');
  const ms = String(Math.round((n % 1) * 1000)).padStart(3, '0');
  return h + ':' + m + ':' + sec + ',' + ms;
};
let srtText = '';
script.scenesShort.forEach((sc, i) => { srtText += `${i + 1}\n${srtTime(sc.start)} --> ${srtTime(sc.end)}\n${sc.narrator}\n\n`; });

mkdirSync('out', { recursive: true });
const outPath = val('out', 'out/script.json');
writeFileSync(outPath, JSON.stringify(script, null, 2));
writeFileSync('out/script.srt', srtText);
console.log('WRITER: ' + script.scenesShort.length + ' beats (HOOK→CTA), Shorts-compressed to ' + SHORT_TOTAL + 's');
script.scenesShort.forEach(sc => console.log('  ' + sc.beat.padEnd(8) + ' ' + sc.start + '-' + sc.end + 's  ' + sc.narrator.slice(0, 70)));
console.log('  → ' + outPath + ' + out/script.srt (ready for Character/Animator)');
