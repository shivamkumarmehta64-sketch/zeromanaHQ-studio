#!/usr/bin/env node
/**
 * ZENKURO ComfyUI Bridge — generates original dark-anime keyframes on RTX 3050 6GB (--lowvram)
 * via ComfyUI's HTTP API (http://127.0.0.1:8188), copies outputs into
 * bot/remotion/public/comfy/<job_id>/, and logs verified entries in data/rights_manifest.json.
 *
 * Usage:
 *   node bot/comfy-bridge.mjs --job <job_id> --prompts "prompt1|prompt2|..." [--ckpt <file.safetensors>] [--steps 22] [--size 768] [--url http://127.0.0.1:8188]
 */
import { spawn } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, join } from 'node:path';

const args = process.argv.slice(2);
const val = (f, d) => { const i = args.indexOf('--' + f); return i >= 0 && args[i + 1] ? args[i + 1] : d; };
const has = f => args.includes('--' + f);

const COMFY_DIR = val('comfy-dir', 'C:\\Users\\shiva\\projects\\ComfyUI');
const URL = val('url', 'http://127.0.0.1:8188').replace(/\/$/, '');
const JOB_ID = val('job', 'zenkuro-comfy-' + Date.now());
const PROMPTS_RAW = val('prompts', 'dark anime shadow warrior glowing purple eyes cinematic lighting');
const PROMPTS = PROMPTS_RAW.split('|').map(s => s.trim()).filter(Boolean);
const STEPS = Number(val('steps', 22));
const SIZE = Number(val('size', 768));
const AUTOSTART = has('autostart');
const BASE_SEED = val('seed', '') ? Number(val('seed', '')) : Math.floor(Math.random() * 2_000_000_000);
const LOCK_SEED = has('lock-seed');
const EXTRA_NEG = val('neg', '');

function findCheckpoint() {
  const explicit = val('ckpt', '');
  if (explicit) return explicit;
  const ckptDir = join(COMFY_DIR, 'models', 'checkpoints');
  if (!existsSync(ckptDir)) return 'Counterfeit-V3.0_fix_fp16.safetensors';
  const files = readdirSync(ckptDir).filter(f => /\.(safetensors|ckpt)$/i.test(f)).sort();
  return files[0] || 'Counterfeit-V3.0_fix_fp16.safetensors';
}

async function isAlive() {
  try {
    const res = await fetch(`${URL}/system_stats`, { signal: AbortSignal.timeout(2500) });
    return res.ok;
  } catch {
    return false;
  }
}

async function ensureServer() {
  if (await isAlive()) return true;
  if (!AUTOSTART) return false;
  const py = join(COMFY_DIR, '.venv', 'Scripts', 'python.exe');
  if (!existsSync(py)) throw new Error('ComfyUI venv missing at ' + py);
  console.log('COMFY BRIDGE: starting ComfyUI (--lowvram)...');
  const child = spawn(py, ['main.py', '--lowvram', '--listen', '127.0.0.1', '--port', '8188'], {
    cwd: COMFY_DIR,
    detached: true,
    stdio: 'ignore',
  });
  child.unref();
  for (let i = 0; i < 45; i++) {
    await new Promise(r => setTimeout(r, 2000));
    if (await isAlive()) return true;
  }
  return false;
}

function buildWorkflow({ ckpt, prompt, seed, prefix }) {
  return {
    '3': {
      class_type: 'KSampler',
      inputs: {
        seed,
        steps: STEPS,
        cfg: 7.0,
        sampler_name: 'euler_ancestral',
        scheduler: 'normal',
        denoise: 1.0,
        model: ['4', 0],
        positive: ['6', 0],
        negative: ['7', 0],
        latent_image: ['5', 0],
      },
    },
    '4': { class_type: 'CheckpointLoaderSimple', inputs: { ckpt_name: ckpt } },
    '5': { class_type: 'EmptyLatentImage', inputs: { width: SIZE, height: SIZE, batch_size: 1 } },
    '6': {
      class_type: 'CLIPTextEncode',
      inputs: {
        text: `${prompt}, masterpiece, best quality, dark anime aesthetic, dramatic rim lighting, deep shadows, high contrast, sharp focus, no text, no watermark`,
        clip: ['4', 1],
      },
    },
    '7': {
      class_type: 'CLIPTextEncode',
      inputs: {
        text: `lowres, blurry, bad anatomy, text, watermark, signature, copyright, logo, jpeg artifacts, ugly, deformed${EXTRA_NEG ? ', ' + EXTRA_NEG : ''}`,
        clip: ['4', 1],
      },
    },
    '8': { class_type: 'VAEDecode', inputs: { samples: ['3', 0], vae: ['4', 2] } },
    '9': { class_type: 'SaveImage', inputs: { filename_prefix: prefix, images: ['8', 0] } },
  };
}

async function generateOne(ckpt, prompt, index) {
  const seed = LOCK_SEED ? BASE_SEED : BASE_SEED + index;
  const prefix = `${JOB_ID}/scene_${index}`;
  const workflow = buildWorkflow({ ckpt, prompt, seed, prefix });
  const res = await fetch(`${URL}/prompt`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt: workflow }),
  });
  if (!res.ok) throw new Error(`ComfyUI /prompt failed (${res.status}): ${await res.text()}`);
  const { prompt_id } = await res.json();

  for (let i = 0; i < 120; i++) {
    await new Promise(r => setTimeout(r, 1500));
    const hRes = await fetch(`${URL}/history/${prompt_id}`);
    if (!hRes.ok) continue;
    const hist = await hRes.json();
    const item = hist[prompt_id];
    if (item?.status?.completed) {
      const imgs = item?.outputs?.['9']?.images || [];
      if (!imgs.length) throw new Error('ComfyUI returned no saved images for ' + prompt_id);
      return imgs[0];
    }
    if (item?.status?.status_str === 'error') {
      throw new Error('ComfyUI execution error: ' + JSON.stringify(item.status));
    }
  }
  throw new Error('ComfyUI timed out waiting for ' + prompt_id);
}

function recordRights(publicRelPaths, ckpt) {
  const manifestPath = 'data/rights_manifest.json';
  let list = [];
  if (existsSync(manifestPath)) {
    try { list = JSON.parse(readFileSync(manifestPath, 'utf8')); } catch { list = []; }
  }
  if (!Array.isArray(list)) list = [];
  for (const rel of publicRelPaths) {
    if (!list.some(x => x.file === rel)) {
      list.push({
        file: rel,
        job_id: JOB_ID,
        source: `ComfyUI local generation (${ckpt})`,
        creator: 'ZENKURO Studio (local AI)',
        licence: 'Original AI-generated visual (containsSyntheticMedia=true)',
        verificationStatus: 'verified',
        createdAt: new Date().toISOString(),
      });
    }
  }
  writeFileSync(manifestPath, JSON.stringify(list, null, 2));
}

async function main() {
  const ckpt = findCheckpoint();
  if (!ckpt) {
    console.log('COMFY BRIDGE: no checkpoint found in ' + join(COMFY_DIR, 'models', 'checkpoints'));
    process.exit(2);
  }
  const ok = await ensureServer();
  if (!ok) {
    console.log('COMFY BRIDGE: server unreachable at ' + URL);
    process.exit(3);
  }
  const destDir = join('bot', 'remotion', 'public', 'comfy', JOB_ID);
  mkdirSync(destDir, { recursive: true });
  const results = [];
  for (let i = 0; i < PROMPTS.length; i++) {
    console.log(`COMFY [${i + 1}/${PROMPTS.length}] generating (${ckpt}): ${PROMPTS[i].slice(0, 60)}...`);
    const imgInfo = await generateOne(ckpt, PROMPTS[i], i);
    const srcFile = join(COMFY_DIR, 'output', imgInfo.subfolder || '', imgInfo.filename);
    const dstName = `scene_${i}.png`;
    const dstFile = join(destDir, dstName);
    if (existsSync(srcFile)) {
      copyFileSync(srcFile, dstFile);
    } else {
      const viewUrl = `${URL}/view?filename=${encodeURIComponent(imgInfo.filename)}&subfolder=${encodeURIComponent(imgInfo.subfolder || '')}&type=${encodeURIComponent(imgInfo.type || 'output')}`;
      const buf = Buffer.from(await (await fetch(viewUrl)).arrayBuffer());
      writeFileSync(dstFile, buf);
    }
    const rel = `comfy/${JOB_ID}/${dstName}`;
    results.push(rel);
    console.log(`  saved -> bot/remotion/public/${rel}`);
  }
  recordRights(results, ckpt);
  const outManifest = join('out', `${JOB_ID}-comfy.json`);
  mkdirSync('out', { recursive: true });
  writeFileSync(outManifest, JSON.stringify({ job_id: JOB_ID, ckpt, images: results }, null, 2));
  console.log('COMFY BRIDGE DONE -> ' + outManifest);
}

main().catch(err => {
  console.error('COMFY BRIDGE ERROR:', err?.message || err);
  process.exit(1);
});
