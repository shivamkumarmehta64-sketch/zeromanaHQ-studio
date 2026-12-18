#!/usr/bin/env node
/**
 * ZENKURO Blender 5.3 Bridge — generates 100% original cel-shaded 3D anime plates
 * cleanly on RTX 3050 / Windows 11 with zero external API keys.
 *
 * Usage:
 *   node bot/blender-bridge.mjs --out "01-INPUT/characters/blender-original" [--hero "#22D3EE"] [--foe "#EF4444"]
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';

const BLENDER_EXE = 'C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe';
const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };

const outDir = resolve(val('out', '01-INPUT/characters/blender-original'));
const heroColor = val('hero', '#22D3EE');
const foeColor = val('foe', '#EF4444');
const heroName = val('hero-name', 'Zenkuro Shadow');
const foeName = val('foe-name', 'Abyss Sovereign');
const animeName = val('anime', 'Zenkuro Original');

if (!existsSync(BLENDER_EXE)) {
  console.error('Blender 5.3 executable not found at', BLENDER_EXE);
  process.exit(1);
}
mkdirSync(outDir, { recursive: true });

const r = spawnSync(BLENDER_EXE, [
  '-b', '-P', resolve('bot/blender-anime-scene.py'),
  '--', '--out-dir', outDir, '--hero', heroColor, '--foe', foeColor,
], { stdio: 'inherit' });

if (r.status !== 0) process.exit(r.status ?? 1);

const meta = {
  anime: animeName,
  rightsStatus: 'original-3d-blender',
  generatedAt: new Date().toISOString(),
  characters: [
    {
      name: heroName,
      nativeName: '影・斬',
      source: 'Blender 5.3 EEVEE Cel-Shaded',
      images: [
        { file: join(outDir, '01-hero-01.png'), source: 'Blender 5.3 3D Cel-Shade' },
        { file: join(outDir, '01-hero-02.png'), source: 'Blender 5.3 3D Energy Slash' },
      ],
    },
    {
      name: foeName,
      nativeName: '深淵王',
      source: 'Blender 5.3 EEVEE Cel-Shaded',
      images: [
        { file: join(outDir, '02-foe-01.png'), source: 'Blender 5.3 3D Domain Rings' },
        { file: join(outDir, '02-foe-02.png'), source: 'Blender 5.3 3D Clash' },
      ],
    },
  ],
};
writeFileSync(join(outDir, 'meta.json'), JSON.stringify(meta, null, 2));
console.log(`BLENDER PLATES READY -> ${outDir}/meta.json`);
