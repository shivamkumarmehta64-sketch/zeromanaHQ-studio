#!/usr/bin/env node
// ZENKURO monetization tracker — zero deps, no network, no secrets.
// Usage: node bot/monetization-tracker.mjs --subs 108 --watch-hours 120 --shorts-views90 150000
function arg(name, fallback){ const i=process.argv.indexOf('--'+name); return i>=0 && process.argv[i+1] ? Number(process.argv[i+1]) : fallback; }
const subs = arg('subs', 108), hours = arg('watch-hours', 0), views = arg('shorts-views90', 0);
const NEED = { subs: 1000, hours: 4000, views: 10000000 };
const pct = (v,t)=>Math.min(100, Math.round(v/t*100));
console.log('ZENKURO (@ZenkuroAnime) — YPP eligibility check');
console.log('Subscribers:      '+subs.toLocaleString()+' / '+NEED.subs.toLocaleString()+' ('+pct(subs,NEED.subs)+'%) gap='+Math.max(0,NEED.subs-subs).toLocaleString());
console.log('Watch hours 12mo: '+hours.toLocaleString()+' / '+NEED.hours.toLocaleString()+' ('+pct(hours,NEED.hours)+'%) gap='+Math.max(0,NEED.hours-hours).toLocaleString());
console.log('Shorts views 90d: '+views.toLocaleString()+' / '+NEED.views.toLocaleString()+' ('+pct(views,NEED.views)+'%) gap='+Math.max(0,NEED.views-views).toLocaleString());
const pathH = subs>=NEED.subs && hours>=NEED.hours, pathS = subs>=NEED.subs && views>=NEED.views;
if (pathH||pathS) console.log('VERDICT: YPP PATH MET ('+(pathH?'watch-hours':'Shorts-views')+'). Run rights/reused-content self-audit, then apply in YouTube Studio > Earn.');
else if (subs>=NEED.subs) console.log('VERDICT: ELIGIBILITY SPRINT — subs done. Push '+( (NEED.hours-hours) <= (NEED.views-views)/2500 ? 'watch-hours via 16:9 recaps.' : 'Shorts views (10M/90d loopable Shorts).'));
else if (subs>=500) console.log('VERDICT: GROWTH — '+(NEED.subs-subs)+' subs to 1,000. Keep 45/35/20 mix.');
else console.log('VERDICT: FOUNDATION — '+(NEED.subs-subs)+' subs to go. Fix titles, publish preview->approve consistently.');
console.log('Note: confirm thresholds in YouTube Studio > Earn (vary by country). Tracker uses public rules only; no revenue guarantee.');
