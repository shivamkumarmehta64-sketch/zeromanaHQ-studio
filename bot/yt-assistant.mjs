#!/usr/bin/env node
/**
 * ZENKURO Local Windows 11 YouTube Assistant
 * Unifies:
 *   1. Channel Outlier Research (analysis/channel-shorts-full.json)
 *   2. Live YouTube Trending Shorts Probe (optional --live via yt-dlp ytsearch)
 *   3. Hook & Title Validation + 3M Story / Clipper Auto-Production
 *
 * Usage:
 *   node bot/yt-assistant.mjs                  # rank today's top recommendations
 *   node bot/yt-assistant.mjs --live           # also probe live YouTube Shorts views for JJK/Black Clover/Solo Leveling
 *   node bot/yt-assistant.mjs --make <topicId> # render 52s 3D story Short + SEO kit
 *   node bot/yt-assistant.mjs --clip "<url>"   # analyze & slice YouTube/local video into 26s Short
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const has = f => args.includes('--' + f);

const channelRows = existsSync('analysis/channel-shorts-full.json')
  ? JSON.parse(readFileSync('analysis/channel-shorts-full.json', 'utf8'))
  : [];
const topicsCat = existsSync('data/story-topics-3m.json')
  ? JSON.parse(readFileSync('data/story-topics-3m.json', 'utf8'))
  : { topics: [] };
const auditRows = existsSync('out/topics-3m-audit.json')
  ? JSON.parse(readFileSync('out/topics-3m-audit.json', 'utf8'))
  : [];
const auditMap = new Map(auditRows.map(a => [a.id, a]));

function analyzeWinners() {
  const vs = channelRows.filter(r => /\b(vs|v\/s)\b/i.test(r.title || ''));
  const nonVs = channelRows.filter(r => !/\b(vs|v\/s)\b/i.test(r.title || ''));
  const avg = arr => arr.length ? Math.round(arr.reduce((s, r) => s + (r.view_count || 0), 0) / arr.length) : 0;
  const top3 = [...channelRows].sort((a, b) => (b.view_count || 0) - (a.view_count || 0)).slice(0, 3);
  return { total: channelRows.length, vsAvg: avg(vs), nonVsAvg: avg(nonVs), top3 };
}

function liveTrendProbe(queries) {
  const hits = [];
  for (const q of queries) {
    const r = spawnSync('yt-dlp', ['--flat-playlist', '--dump-single-json', `ytsearch5:${q}`], { encoding: 'utf8', timeout: 20000 });
    if (r.status === 0 && r.stdout) {
      try {
        const d = JSON.parse(r.stdout);
        for (const e of (d.entries || [])) {
          hits.push({ query: q, title: e.title, views: e.view_count || 0, duration: e.duration || 0, url: e.url || `https://youtu.be/${e.id}` });
        }
      } catch {}
    }
  }
  return hits.sort((a, b) => b.views - a.views).slice(0, 8);
}

const makeId = val('make', '');
if (makeId) {
  const mArgs = ['bot/bang-short.mjs', '--topic', makeId, '--tts'];
  if (has('blender')) mArgs.push('--blender');
  const r = spawnSync('node', mArgs, { stdio: 'inherit' });
  process.exit(r.status ?? 1);
}

const clipSrc = val('clip', '');
if (clipSrc) {
  const r = spawnSync('node', ['bot/clipper-bridge.mjs', '--analyze', clipSrc, '--mode', 'lite', '--clips', '3', '--min-sec', '22', '--max-sec', '30'], { stdio: 'inherit' });
  process.exit(r.status ?? 1);
}

const win = analyzeWinners();
const live = has('live') ? liveTrendProbe([
  'Jujutsu Kaisen fight shorts',
  'Black Clover Asta vs shorts',
  'Solo Leveling Jinwoo vs shorts',
  'Demon Slayer Infinity Castle shorts',
]) : [];

const rankedTopics = (topicsCat.topics || []).map(t => {
  const a = auditMap.get(t.id) || {};
  const jjkBoost = /jujutsu/i.test(t.anime) ? 12 : /black clover/i.test(t.anime) ? 8 : 5;
  const rankScore = (a.hookScore || 75) + jjkBoost;
  return {
    id: t.id,
    anime: t.anime,
    title: t.title,
    thumb: t.thumb,
    hookScore: a.hookScore || null,
    titleScore: a.titleScore || null,
    rankScore,
    pinnedComment: t.seo?.pinnedComment || '',
    cmd: `node bot/bang-short.mjs --topic ${t.id} --tts`,
  };
}).sort((a, b) => b.rankScore - a.rankScore);

mkdirSync('out', { recursive: true });
const brief = { generatedAt: new Date().toISOString(), channelPattern: win, liveTrends: live, topRecommendations: rankedTopics.slice(0, 4) };
writeFileSync('out/yt-assistant-brief.json', JSON.stringify(brief, null, 2));

console.log('\n=== ZENKURO LOCAL YOUTUBE ASSISTANT (Windows 11) ===');
console.log(`Channel Proof (${win.total} Shorts): VS Clash avg ${win.vsAvg} views vs Non-VS avg ${win.nonVsAvg} views`);
console.log('\nTop Recommended Shorts To Produce Next:');
rankedTopics.slice(0, 4).forEach((t, i) => {
  console.log(`  ${i + 1}. [${t.anime}] ${t.title} (Hook ${t.hookScore ?? '--'} | Title ${t.titleScore ?? '--'}/100 | Cover "${t.thumb}")`);
  console.log(`     Run: ${t.cmd}`);
});
if (live.length) {
  console.log('\nLive Trending YouTube Shorts Found:');
  live.forEach((v, i) => console.log(`  ${i + 1}. [${v.views.toLocaleString()} views · ${v.duration}s] ${v.title} -> ${v.url}`));
} else if (has('live')) {
  console.log('\nLive YouTube probe unavailable in offline sandbox; run with normal network access.');
}
console.log('\nSaved brief -> out/yt-assistant-brief.json');
