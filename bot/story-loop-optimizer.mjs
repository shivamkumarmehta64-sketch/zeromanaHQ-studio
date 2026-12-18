#!/usr/bin/env node
// ZENKURO Story Loop optimizer — the 4-step dopamine addiction loop:
//   1 STAKES       a character they can root for, something at risk, urgency
//   2 BIG QUESTION enough context that a question pops up
//   3 HEAD FAKE    lead them to expect A, then snap the story to B
//   4 RE-HOOK      open the next loop as soon as the last one closes
// Input: a concept script (hook sentence) from roadmap blueprints.
// Output: timed 19s Short scenes mapped to Writer beats
//         HOOK(STAKES) QUESTION PROBLEM(QUESTION) BUILD(HEAD-FAKE) RESULT(RE-HOOK) CTA
// Legal rule: we GAME-EXPLAIN power-system mechanics with ORIGINAL motion
// graphics only. No raw clips, no character stills, no voice-actor audio.
// Usage: node bot/story-loop-optimizer.mjs [--rank N] [--idea "..."] [--out out/script.json]
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const roadmap = JSON.parse(readFileSync('data/roadmap.json', 'utf8'));
const rank = Number(val('rank', 1));
const bp = roadmap.blueprints.find(b => b.rank === rank) || roadmap.blueprints[0];
const rawIdea = (val('idea', null) || bp.hook).replace(/\s+/g, ' ').trim();

// Concept rewrites: hooks stay as the OPENING stakes line, but the body
// explains the MECHANIC (anti-magic deletion, breathing rhythm, adaptation
// rule) with original diagrams/kinetic text — never replays the scene.
const CONCEPTS = {
  1: {
    stakes: 'Lucifero charged his strongest spell.',
    question: 'Why didn\'t it touch the swordsman?',
    headFake: 'You expect a block. Anti-magic doesn\'t block — it deletes the spell itself.',
    rehook: 'Devil Union extends the deletion zone. That\'s why the second clash breaks the rule.',
    cta: 'Next: the 3-second rule every captain exploits.',
  },
  2: {
    stakes: 'Tanjiro did not get faster.',
    question: 'So why did every strike suddenly land?',
    headFake: 'He changed rhythm, not speed. Breath pacing times the cut inside the swing.',
    rehook: 'Master the rhythm and a slow blade beats a fast one. The form is a timing exploit.',
    cta: 'Next: which breathing form breaks first under pressure?',
  },
  3: {
    stakes: 'Mahoraga adapted to Gojo once.',
    question: 'What changed on the second adaptation?',
    headFake: 'Not immunity — a new rule. The wheel rewrites how phenomena are judged.',
    rehook: 'Adapt once and you survive. Adapt twice and the rule itself bends. That\'s the exploit.',
    cta: 'Next: Infinity, explained as an unbreakable distance formula.',
  },
  4: {
    stakes: 'Gear 5 did not break reality.',
    question: 'So what did it rewrite instead?',
    headFake: 'Not power — the rules of the world itself. Nika bends physics like a cartoon.',
    rehook: 'Rewrote reality once and the fight changed forever. That\'s the exploit Luffy uses.',
    cta: 'Next: Haki, explained as an invisible armor formula.',
  },
  5: {
    stakes: 'Rimuru ate a storm dragon.',
    question: 'How does a slime digest a god-tier dragon?',
    headFake: 'Not digestion — analysis. Predator skill copies the victim\'s abilities and traits.',
    rehook: 'Analyze once and you copy it. Analyze twice and you become it. That\'s the exploit.',
    cta: 'Next: Great Sage, explained as a mind without a body.',
  },
  6: {
    stakes: 'Asta has no magic at all.',
    question: 'So how does he defeat magic knights?',
    headFake: 'Not training — anti-magic. His swords delete any spell they touch.',
    rehook: 'Delete once and the spell is gone. Delete twice and the caster is powerless. That\'s the exploit.',
    cta: 'Next: Devil Union, explained as borrowed anti-magic power.',
  },
  7: {
    stakes: 'Tanjiro used Hinokami Kagura once.',
    question: 'Why can\'t he use it again immediately?',
    headFake: 'Not stamina — the breathing style burns through his body at superhuman speed.',
    rehook: 'Burn once and you push past limits. Burn twice and your body breaks. That\'s the exploit.',
    cta: 'Next: Sun Breathing, explained as the origin form of all styles.',
  },
  8: {
    stakes: 'Luffy awakened Gear 5.',
    question: 'What makes Nika different from Gears 1-4?',
    headFake: 'Not strength — freedom. Gear 5 lets Luffy fight like he\'s in a cartoon.',
    rehook: 'Laugh once and the enemy fears you. Laugh twice and reality itself bends. That\'s the exploit.',
    cta: 'Next: Awakening, explained as controlling your surroundings.',
  },
  9: {
    stakes: 'Gojo\'s Infinity stopped every attack.',
    question: 'So how did Mahoraga bypass it?',
    headFake: 'Not brute force — adaptation. Mahoraga\'s wheel learns the rule behind Infinity.',
    rehook: 'Adapt once and Infinity fails. Adapt twice and the strongest is no longer strongest. That\'s the exploit.',
    cta: 'Next: Domain Expansion, explained as a forced ruleset.',
  },
};
const c = CONCEPTS[rank] || CONCEPTS[1];
const idea = val('idea', null) ? rawIdea : bp.hook;

// 19s Short contract: HOOK 0-1.7s (stakes) / QUESTION 1.7-5s / BUILD 5-13s
// (head fake) / RESULT 13-17s (re-hook) / CTA 17-19s. Visual reset ~2.2-3.8s.
const scenesShort = [
  { beat: 'HOOK', start: 0, end: 1.7, narrator: c.stakes, loopStep: 'STAKES', visualPrompt: 'Mid-action push-in; huge hook text; accent glow; dark grade.' },
  { beat: 'PROBLEM', start: 1.7, end: 5, narrator: c.question, loopStep: 'BIG QUESTION', visualPrompt: 'Question card slams in; slow pan; desaturated beat.' },
  { beat: 'BUILD', start: 5, end: 13, narrator: c.headFake, loopStep: 'HEAD FAKE', visualPrompt: 'Diagram builds step by step; expected A crossed out, real B revealed; visual reset every ~3s.' },
  { beat: 'RESULT', start: 13, end: 17, narrator: c.rehook, loopStep: 'RE-HOOK', visualPrompt: 'Payoff reveal: spring scale-in, underline sweep, loopable end frame.' },
  { beat: 'CTA', start: 17, end: 19, narrator: c.cta, loopStep: 'RE-HOOK', visualPrompt: 'End card: series + @ZenkuroAnime; hold for loop.' },
];
const scenesFull = scenesShort.map(s => ({ ...s, start: +(s.start * 60 / 19).toFixed(2), end: +(s.end * 60 / 19).toFixed(2) }));

const script = {
  agent: '02 WRITER + STORY LOOP',
  loop: ['STAKES', 'BIG QUESTION', 'HEAD FAKE', 'RE-HOOK'],
  tone: 'Direct, fast, facilitator-narrator; mechanics explained, scenes never replayed.',
  scenesShort,
  scenesFull,
  dialogue: [
    { speaker: 'CHARACTER 1', line: "There's no way magic just... disappears like that." },
    { speaker: 'CHARACTER 2', line: 'It does — anti-magic deletes the effect, not the caster.' },
    { speaker: 'CHARACTER 1', line: "Wait... that's actually the counter to everything." },
  ],
  narrationText: scenesShort.map(s => s.narrator).join(' '),
  outputs: ['Story-loop script (4 steps chained)', 'Dialogue & voice lines', 'Scene-by-scene prompts', 'Timing & pacing', 'Ready for production'],
  rights: 'original motion graphics only — mechanics explained with authored diagrams; no raw clips',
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
console.log('STORY LOOP: rank ' + rank + ' | ' + bp.series + ' | idea: "' + idea + '"');
script.scenesShort.forEach(sc => console.log('  ' + sc.loopStep.padEnd(13) + ' ' + sc.beat.padEnd(8) + ' ' + sc.start + '-' + sc.end + 's  ' + sc.narrator.slice(0, 70)));
console.log('  narration words: ' + script.narrationText.split(/\s+/).length + ' (target ~38-45 for 19s)');
console.log('  → ' + outPath + ' + out/script.srt');
