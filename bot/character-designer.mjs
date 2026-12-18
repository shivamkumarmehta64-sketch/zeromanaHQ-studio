#!/usr/bin/env node
// Agent 03 CHARACTER DESIGNER — consistent original cast pack (no copyrighted stills).
// Ensures data/characters/zenkuro-cast.json exists; optional --generate creates a
// seed-locked expression/pose PNG sheet via ComfyUI into 01-INPUT/anime-png/.
// Usage: node bot/character-designer.mjs [--ensure] [--show] [--generate] [--hero "..."] [--seed 77742] [--out-dir 01-INPUT/anime-png]
import { spawnSync } from 'node:child_process';
import { copyFileSync, readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const PATH = 'data/characters/zenkuro-cast.json';
const EXPRESSIONS = ['happy', 'surprised', 'angry', 'laughing', 'determined', 'shocked', 'confident', 'curious', 'sad', 'smug'];
const cast = {
  agent: '03 CHARACTER DESIGNER',
  version: '1.0-zenkuro',
  headline: 'SAME CHARACTER. EVERY SINGLE EPISODE.',
  characters: [
    {
      id: 'host-main',
      name: 'Zenkuro Host (original)',
      archetype: 'Faceless narrator-host / explainer mascot',
      turnaround: ['front', 'side', 'back', 'three-quarter'],
      expressions: EXPRESSIONS,
      poses: ['idle-stand', 'point-at-camera', 'arms-crossed', 'thinking', 'celebrate', 'walk-cycle'],
      outfits: [
        { id: 'default', label: 'Hoodie + cargos, dark palette, accent trim', accent: '#7c3aed' },
        { id: 'formal', label: 'Blazer variant for recap intros', accent: '#2563eb' },
      ],
      promptExample: 'Design a consistent 3D animated character for a YouTube series. Modern casual style (hoodie, cargos), cinematic clean style, consistent across all episodes. Generate front, side, back, expressions, and key poses.',
      rights: 'Original character authored for ZENKURO Studio. No franchise stills.',
    },
    {
      id: 'skeptic',
      name: 'Skeptic (supporting)',
      archetype: 'Dialogue foil',
      turnaround: ['front', 'three-quarter'],
      expressions: EXPRESSIONS.slice(0, 6),
      poses: ['shrug', 'lean-in', 'facepalm'],
      outfits: [{ id: 'street', label: 'Streetwear, muted', accent: '#64748b' }],
      rights: 'Original supporting character.',
    },
  ],
  outputs: ['Main character (consistent)', 'Expression pack (10+)', 'Pose & action set', 'Outfit variations', 'Ready for animation'],
};
mkdirSync('data/characters', { recursive: true });
if (!existsSync(PATH) || process.argv.includes('--ensure')) {
  writeFileSync(PATH, JSON.stringify(cast, null, 2));
  console.log('CHARACTER DESIGNER: wrote ' + PATH + ' (' + cast.characters.length + ' characters, host expressions: ' + EXPRESSIONS.length + ')');
} else {
  const cur = JSON.parse(readFileSync(PATH, 'utf8'));
  console.log('CHARACTER DESIGNER: existing pack loaded — ' + cur.characters.map(c => c.id).join(', '));
}
console.log('  turnaround: front/side/back/three-quarter | expressions: ' + EXPRESSIONS.join(', '));

if (process.argv.includes('--generate')) {
  const val = (f, d) => { const i = process.argv.indexOf('--' + f); return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : d; };
  const hero = val('hero', '1boy, solo, male anime antihero, black hooded coat with gold trim, glowing violet eyes, sharp jawline, dark obsidian studio background');
  const seed = val('seed', '77742');
  const neg = val('neg', '1girl, female, woman, crowd, multiple boys');
  const outDir = val('out-dir', '01-INPUT/anime-png');
  const jobId = `cast-${seed}`;
  const poses = [
    `${hero}, front portrait, confident smirk, rim light`,
    `${hero}, three-quarter action stance drawing obsidian katana, purple energy`,
    `${hero}, fierce angry expression, glowing eyes, unleashed shadow aura`,
    `${hero}, dramatic side silhouette, dark cloak flowing in wind, gold impact glow`,
  ];
  const cr = spawnSync('node', [
    'bot/comfy-bridge.mjs',
    '--job', jobId,
    '--prompts', poses.join('|'),
    '--seed', seed,
    '--lock-seed',
    '--neg', neg,
    '--autostart',
  ], { stdio: 'inherit' });
  const cJson = join('out', `${jobId}-comfy.json`);
  if (cr.status === 0 && existsSync(cJson)) {
    mkdirSync(outDir, { recursive: true });
    const imgs = JSON.parse(readFileSync(cJson, 'utf8')).images || [];
    imgs.forEach((rel, i) => {
      const src = join('bot/remotion/public', rel);
      const dst = join(outDir, `${String(i + 1).padStart(2, '0')}-${jobId}.png`);
      if (existsSync(src)) copyFileSync(src, dst);
    });
    console.log(`CHARACTER DESIGNER: saved ${imgs.length} seed-locked PNGs -> ${outDir}`);
  }
}
