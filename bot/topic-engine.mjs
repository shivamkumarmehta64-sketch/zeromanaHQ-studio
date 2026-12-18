#!/usr/bin/env node
/**
 * ZENKURO 3M-View YouTube Topic & Story Engine
 * Integrates:
 *   - yt-viral   (.claude/skills/yt-viral/swipe.py)
 *   - yt-script  (.claude/skills/yt-script/hookscore.py)
 *   - yt-package (.claude/skills/yt-package/title.py) + bot/title-auditor.mjs
 *   - youtube-seo-optimizer Mode E (Short-form SEO packages + Pinned Comment)
 *
 * Usage:
 *   node bot/topic-engine.mjs --list
 *   node bot/topic-engine.mjs --audit
 *   node bot/topic-engine.mjs --select <id>
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const has = f => args.includes('--' + f);

const catalog = JSON.parse(readFileSync('data/story-topics-3m.json', 'utf8'));
const topics = catalog.topics || [];

const hookScorer = existsSync('.claude/skills/yt-script/hookscore.py')
  ? '.claude/skills/yt-script/hookscore.py'
  : '02-WORK/tools/youtube-agent-skill/skills/yt-script/hookscore.py';
const titleLinter = existsSync('.claude/skills/yt-package/title.py')
  ? '.claude/skills/yt-package/title.py'
  : '02-WORK/tools/youtube-agent-skill/skills/yt-package/title.py';

function scoreTopic(t) {
  const hr = spawnSync('python', [hookScorer, '--hook', t.hook, '--json'], { encoding: 'utf8' });
  const tr = spawnSync('python', [titleLinter, '--title', t.title, '--thumb', t.thumb, '--json'], { encoding: 'utf8' });
  const ar = spawnSync('node', ['bot/title-auditor.mjs', t.title], { encoding: 'utf8' });
  let hookData = { verdict: 0, band: 'ERR', formula: 'Unknown' };
  let titleData = { score: 0, chars: t.title.length, issues: [] };
  try { hookData = JSON.parse(hr.stdout)[0] || hookData; } catch {}
  try { titleData = JSON.parse(tr.stdout)[0] || titleData; } catch {}
  const wordsTotal = t.turns.reduce((acc, x) => acc + String(x.spoken || '').trim().split(/\s+/).length, 0);
  const estSpeechSec = +(wordsTotal / 2.55).toFixed(1);
  return {
    id: t.id,
    anime: t.anime,
    matchup: `${t.character} vs ${t.character2}`,
    pillar: t.pillar,
    hookScore: hookData.verdict,
    hookBand: hookData.band,
    hookFormula: hookData.formula,
    titleScore: titleData.score,
    titleChars: titleData.chars,
    titleIssues: titleData.issues,
    auditPass: ar.status === 0,
    turns: t.turns.length,
    words: wordsTotal,
    estSpeechSec,
  };
}

if (has('list')) {
  console.log(`\n@ZenkuroAnime 3M-View Story Topics (${topics.length} curated)\n`);
  for (const t of topics) {
    console.log(`- ${t.id.padEnd(25)} | ${t.anime.padEnd(15)} | ${t.title} (${t.thumb})`);
  }
  process.exit(0);
}

if (has('select')) {
  const id = val('select', topics[0].id);
  const topic = topics.find(t => t.id === id);
  if (!topic) {
    console.error(`Unknown topic "${id}". Run --list to view IDs.`);
    process.exit(1);
  }
  const s = scoreTopic(topic);
  mkdirSync('out', { recursive: true });
  const turnsOut = join('out', `topic-${topic.id}-turns.json`);
  writeFileSync(turnsOut, JSON.stringify(topic.turns, null, 2));
  console.log(JSON.stringify({ topic, metrics: s, exportedTurns: turnsOut }, null, 2));
  process.exit(0);
}

// Default / --audit: score every topic against hookscore.py, title.py, title-auditor.mjs
const results = topics.map(scoreTopic);
let failures = 0;
console.log('\n=== @ZenkuroAnime 3M-VIEW TOPIC AUDIT (YouTube Skills Verified) ===\n');
for (const r of results) {
  const ok = r.hookScore >= 72 && r.titleScore >= 94 && r.auditPass;
  if (!ok) failures++;
  console.log(
    `${ok ? 'PASS' : 'FAIL'} | ${r.id.padEnd(24)} | Hook ${String(r.hookScore).padStart(2)} (${r.hookBand}) | Title ${r.titleScore}/100 (${r.titleChars}ch) | ${r.turns} turns ~${r.estSpeechSec}s VO | ${r.anime}`
  );
  if (r.titleIssues.length) {
    for (const [k, msg] of r.titleIssues) console.log(`       title-issue [${k}]: ${msg}`);
  }
}
mkdirSync('out', { recursive: true });
writeFileSync('out/topics-3m-audit.json', JSON.stringify(results, null, 2));
console.log(`\nAudit summary: ${results.length - failures}/${results.length} passed -> out/topics-3m-audit.json`);
process.exit(failures ? 1 : 0);
