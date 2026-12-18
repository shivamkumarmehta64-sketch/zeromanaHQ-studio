#!/usr/bin/env node
/**
 * ZENKURO Real Anime Character Search & Downloader
 * Searches AniList GraphQL + Anime Fandom MediaWiki (no API keys required)
 * by anime name + character name, downloads real character images locally,
 * and records honest provenance in meta.json.
 *
 * Usage:
 *   node bot/anime-search.mjs --anime "Jujutsu Kaisen" --character "Toji Fushiguro" [--character2 "Suguru Geto"] [--max 6] [--out "01-INPUT/characters/toji"]
 */
import dns from 'node:dns';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { extname, join } from 'node:path';

dns.setDefaultResultOrder('ipv4first');

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const has = f => args.includes('--' + f);

const animeName = val('anime', 'Jujutsu Kaisen');
const char1 = val('character', 'Toji Fushiguro');
const char2 = val('character2', '');
const maxPerChar = Number(val('max', '4'));
const slug = `${char1}${char2 ? '-vs-' + char2 : ''}`.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 42);
const outDir = val('out', join('01-INPUT', 'characters', slug));
mkdirSync(outDir, { recursive: true });

const WIKI_MAP = {
  'jujutsu kaisen': 'jujutsu-kaisen',
  'the eminence in shadow': 'to-be-a-power-in-the-shadows',
  'eminence in shadow': 'to-be-a-power-in-the-shadows',
  'black clover': 'blackclover',
  'solo leveling': 'solo-leveling',
  'demon slayer': 'kimetsu-no-yaiba',
  'one piece': 'onepiece',
  'bleach': 'bleach',
  'naruto': 'naruto',
  'attack on titan': 'attackontitan',
  'chainsaw man': 'chainsaw-man',
};

async function anilistSearch(anime, character) {
  const query = `
    query ($c: String, $a: String) {
      Media(search: $a, type: ANIME) {
        id
        title { romaji english }
        characters(perPage: 25, sort: FAVOURITES_DESC) {
          nodes {
            id
            name { full native }
            favourites
            description(asHtml: false)
            image { large medium }
          }
        }
      }
      Page(perPage: 15) {
        characters(search: $c, sort: SEARCH_MATCH) {
          id
          name { full native }
          favourites
          description(asHtml: false)
          image { large medium }
          media(type: ANIME, perPage: 6) {
            nodes {
              id
              title { romaji english }
              coverImage { extraLarge large }
              bannerImage
            }
          }
        }
      }
    }
  `;
  const res = await fetch('https://graphql.anilist.co', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'ZenkuroStudio/1.0' },
    body: JSON.stringify({ query, variables: { c: character, a: anime } }),
    signal: AbortSignal.timeout(12000),
  });
  if (!res.ok) throw new Error(`AniList HTTP ${res.status}`);
  const json = await res.json();
  const norm = s => (s || '').toLowerCase().replace(/[^a-z0-9 ]/g, '').trim();
  const targetAnime = norm(anime);
  const targetChar = norm(character);
  const mediaNodes = json?.data?.Media?.characters?.nodes || [];
  const mediaExact = mediaNodes.find(ch => {
    const fn = norm(ch.name?.full);
    return fn === targetChar || fn.includes(targetChar);
  });
  const list = json?.data?.Page?.characters || [];
  const pageMatch = list.find(ch => {
    const fn = norm(ch.name?.full);
    const nameHit = fn === targetChar || fn.includes(targetChar) || targetChar.includes(fn);
    const animeHit = (ch.media?.nodes || []).some(m => {
      const e = norm(m.title?.english);
      const r = norm(m.title?.romaji);
      return (e.length >= 3 && (e.includes(targetAnime) || targetAnime.includes(e))) ||
             (r.length >= 3 && (r.includes(targetAnime) || targetAnime.includes(r)));
    });
    return nameHit && animeHit;
  });
  if (pageMatch) return pageMatch;
  if (mediaExact) {
    mediaExact.media = { nodes: [{ id: json?.data?.Media?.id, title: json?.data?.Media?.title }] };
    return mediaExact;
  }
  return list.find(ch => norm(ch.name?.full).includes(targetChar)) || list[0] || null;
}

async function fandomImages(anime, character, limit = 4) {
  const key = Object.keys(WIKI_MAP).find(k => anime.toLowerCase().includes(k));
  const sub = key ? WIKI_MAP[key] : anime.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  const api = `https://${sub}.fandom.com/api.php`;
  try {
    const searchUrl = `${api}?action=query&list=search&srsearch=${encodeURIComponent(character)}&srlimit=3&format=json`;
    const sr = await fetch(searchUrl, { headers: { 'User-Agent': 'ZenkuroStudio/1.0' }, signal: AbortSignal.timeout(10000) });
    if (!sr.ok) return [];
    const sd = await sr.json();
    const pageTitle = sd?.query?.search?.[0]?.title;
    if (!pageTitle) return [];
    const imgUrl = `${api}?action=query&titles=${encodeURIComponent(pageTitle)}&generator=images&gimlimit=25&prop=imageinfo&iiprop=url|size|mime&format=json`;
    const ir = await fetch(imgUrl, { headers: { 'User-Agent': 'ZenkuroStudio/1.0' }, signal: AbortSignal.timeout(10000) });
    if (!ir.ok) return [];
    const idata = await ir.json();
    const pages = Object.values(idata?.query?.pages || {});
    const charFirst = character.toLowerCase().split(/\s+/)[0];
    return pages
      .map(p => ({ title: p.title || '', ...(p.imageinfo?.[0] || {}) }))
      .filter(i =>
        i.url &&
        /^image\/(jpeg|png|webp)$/i.test(i.mime || '') &&
        (i.width || 0) >= 350 &&
        (i.height || 0) >= 350 &&
        !/icon|logo|symbol|flag|banner|placeholder|site-/i.test(i.title)
      )
      .sort((a, b) => {
        const am = a.title.toLowerCase().includes(charFirst) ? 1 : 0;
        const bm = b.title.toLowerCase().includes(charFirst) ? 1 : 0;
        if (am !== bm) return bm - am;
        return (b.width * b.height) - (a.width * a.height);
      })
      .slice(0, limit);
  } catch {
    return [];
  }
}

async function downloadFile(url, destBase) {
  const res = await fetch(url, { headers: { 'User-Agent': 'ZenkuroStudio/1.0' }, signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  const ct = (res.headers.get('content-type') || '').toLowerCase();
  let ext = extname(new URL(url).pathname).toLowerCase();
  if (!/^\.(png|jpe?g|webp)$/i.test(ext)) {
    ext = ct.includes('png') ? '.png' : ct.includes('webp') ? '.webp' : '.jpg';
  }
  const buf = Buffer.from(await res.arrayBuffer());
  const outPath = destBase + ext;
  writeFileSync(outPath, buf);
  return { path: outPath, bytes: buf.length, mime: ct || ext.slice(1) };
}

async function collectCharacter(character, prefix, limit) {
  console.log(`SEARCH: "${character}" in "${animeName}"...`);
  const ani = await anilistSearch(animeName, character);
  const wiki = await fandomImages(animeName, character, Math.max(2, limit));
  const candidates = [];
  if (ani?.image?.large) {
    candidates.push({
      url: ani.image.large,
      source: `AniList (${ani.name?.full || character})`,
      kind: 'official-portrait',
    });
  }
  for (const w of wiki) {
    if (!candidates.some(c => c.url === w.url)) {
      candidates.push({
        url: w.url,
        source: `Anime Wiki (${w.title.replace(/^File:/i, '')})`,
        kind: 'character-gallery',
      });
    }
  }
  const media = ani?.media?.nodes?.[0];
  if (candidates.length < limit && media?.coverImage?.extraLarge) {
    candidates.push({
      url: media.coverImage.extraLarge,
      source: `AniList Cover (${media.title?.english || media.title?.romaji})`,
      kind: 'series-key-visual',
    });
  }

  const saved = [];
  let idx = 1;
  for (const cand of candidates.slice(0, limit)) {
    try {
      const dl = await downloadFile(cand.url, join(outDir, `${prefix}-${String(idx).padStart(2, '0')}`));
      console.log(`  downloaded [${dl.bytes} B] -> ${dl.path} (${cand.source})`);
      saved.push({ file: dl.path.replaceAll('\\', '/'), bytes: dl.bytes, source: cand.source, kind: cand.kind, url: cand.url });
      idx++;
    } catch (e) {
      console.log(`  skip ${cand.url}: ${e.message}`);
    }
  }
  return {
    query: character,
    name: ani?.name?.full || character,
    nativeName: ani?.name?.native || '',
    favourites: ani?.favourites || 0,
    bio: (ani?.description || '').replace(/\s+/g, ' ').slice(0, 360),
    images: saved,
  };
}

async function main() {
  const c1 = await collectCharacter(char1, '01-hero', maxPerChar);
  const c2 = char2 ? await collectCharacter(char2, '02-foe', maxPerChar) : null;
  const meta = {
    anime: animeName,
    slug,
    outDir: outDir.replaceAll('\\', '/'),
    characters: c2 ? [c1, c2] : [c1],
    rightsStatus: 'third-party-reference',
    rightsNote: 'Official/wiki anime stills are studio-copyrighted. Use under transformative commentary/fair-use or as ComfyUI/Bang-Motion visual study references — never claim public-domain/commercial rights.',
    createdAt: new Date().toISOString(),
  };
  const metaPath = join(outDir, 'meta.json');
  writeFileSync(metaPath, JSON.stringify(meta, null, 2));
  console.log(`ANIME SEARCH DONE -> ${metaPath} (${meta.characters.reduce((n, c) => n + c.images.length, 0)} images)`);
  if (has('json')) console.log(JSON.stringify(meta, null, 2));
}

main().catch(err => {
  console.error('ANIME SEARCH ERROR:', err?.message || err);
  process.exit(1);
});
