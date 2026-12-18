#!/usr/bin/env node
// Agent 01 DIRECTOR — one idea → story outline, episodes, storyboard, style.
// Default idea source: data/roadmap.json blueprints (Zenkuro niche).
// Usage: node bot/director.mjs [--rank N] [--idea "..."] [--episode 1] [--out out/story.json]
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const roadmap = JSON.parse(readFileSync('data/roadmap.json', 'utf8'));

const ideaArg = val('idea', null);
const rank = Number(val('rank', 1));
const bp = roadmap.blueprints.find(b => b.rank === rank) || roadmap.blueprints[0];
const idea = ideaArg || bp.hook;
const episode = Number(val('episode', 1));

const EP_TITLES = ['The Setup', 'The First Win', 'The Breakthrough'];
const episodes = EP_TITLES.map((t, i) => ({
  id: 'EP.0' + (i + 1),
  title: t,
  premise: i === 0 ? 'Problem lands; stakes set; first move made.' : i === 1 ? 'Small win proves the system; tension rises.' : 'Breakthrough payoff; CTA to next episode.',
}));
const storyboard = [
  { id: 'SC.01', beat: 'The Problem', purpose: 'Hook (0-1.7s) + problem in first 8s', camera: 'Slow push-in' },
  { id: 'SC.02', beat: 'The Build', purpose: 'Visual reset 2.2-3.8s; system/diagram beat', camera: 'Pan + zoom detail' },
  { id: 'SC.03', beat: 'The Result', purpose: 'Payoff + CTA; loop-friendly end frame', camera: 'Pull back wide' },
];

const story = {
  agent: '01 DIRECTOR',
  idea,
  fallbackBlueprint: { rank: bp.rank, series: bp.series, format: bp.format, rights: bp.rights },
  premise: idea,
  style: { look: 'Cinematic / Clean', canvas: roadmap.niche.renderContract.canvas, fps: 30, durationSec: roadmap.niche.renderContract.durationSec, hookSec: roadmap.niche.renderContract.hookSec },
  episodes,
  currentEpisode: episodes[episode - 1] || episodes[0],
  storyboard,
  outputs: ['Full story outline', 'Episode breakdown', 'Scene-by-scene plan', 'Visual references', 'Ready for the writer'],
  createdAt: new Date().toISOString(),
};
const outPath = val('out', 'out/story.json');
mkdirSync('out', { recursive: true });
writeFileSync(outPath, JSON.stringify(story, null, 2));
console.log('DIRECTOR: "' + idea + '"');
console.log('  episodes: ' + episodes.map(e => e.id + ' ' + e.title).join(' | '));
console.log('  storyboard: ' + storyboard.map(s => s.id + ' ' + s.beat).join(' → '));
console.log('  → ' + outPath + ' (ready for Writer)');
