import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
} from 'remotion';
import { OffthreadVideo } from 'remotion';

const resolveSrc = (s: string | null) =>
  !s ? null : /^(https?:|file:|data:)/.test(s) ? s : staticFile(s);

export type AnimeScene = {
  beat: string;
  start: number; // seconds
  end: number;
  narrator: string;
  loopStep?: string;
  visualPrompt?: string;
};

// Agent 04 ANIMATOR v3 — ANIME Short (your-winners style, 100% original).
// Versus staging with two code-drawn silhouette fighters + procedural aura /
// speed lines / impact bursts / magic glyphs. No franchise footage, stills,
// or voices — anime ENERGY recreated with authored vector shapes.
// Camera recipe (STYLE-my-winners.md): frame-0 mid-action hook, whip push-ins
// on beats, visual reset ~2-4s, dark grade, loopable tail.
export const AnimeShort: React.FC<{
  scenes: AnimeScene[];
  series: string;
  accent: string;
  foeAccent: string;
  bgSrc: string | null;
  audioSrc: string | null;
  totalSec: number;
}> = ({ scenes, series, accent, foeAccent, bgSrc, audioSrc, totalSec }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const portrait = height > width;
  const totalFrames = Math.round(totalSec * fps);
  const bg = resolveSrc(bgSrc);
  const vo = resolveSrc(audioSrc);

  // Global kinetic camera: push-in on HOOK, whip-zoom pulses per beat, settle at CTA.
  const zoom = interpolate(frame, [0, totalFrames], [1.0, 1.14], { extrapolateRight: 'clamp' });
  const shakeAmp = frame < fps * 2 ? 6 : frame > totalFrames - fps * 2 ? 0 : 3;
  const shakeX = Math.sin(frame * 1.7) * shakeAmp;
  const shakeY = Math.cos(frame * 2.3) * shakeAmp * 0.7;

  return (
    <AbsoluteFill style={{ backgroundColor: '#050508', overflow: 'hidden' }}>
      {bg ? (
        <>
          <AbsoluteFill style={{ transform: `scale(${zoom * 1.12})`, filter: 'blur(24px) brightness(0.5) saturate(1.3)' }}>
            <OffthreadVideo src={bg} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
          </AbsoluteFill>
          <AbsoluteFill style={{ transform: `scale(${zoom}) translate(${shakeX}px, ${shakeY}px)` }}>
            <OffthreadVideo src={bg} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
          </AbsoluteFill>
          <AbsoluteFill style={{ background: 'linear-gradient(to bottom, rgba(0,0,0,0.6) 0%, rgba(0,0,0,0.18) 35%, rgba(0,0,0,0.4) 68%, rgba(0,0,0,0.82) 100%)' }} />
        </>
      ) : (
        <AbsoluteFill style={{ background: `radial-gradient(ellipse 1000px 800px at 50% 40%, ${accent}55, transparent 72%)` }} />
      )}

      {/* speed lines radiating from center (visual reset texture) */}
      <SpeedLines frame={frame} totalFrames={totalFrames} />

      {/* versus fighters: hero (left, accent) vs foe (right, foeAccent) */}
      <Fighter side="left" accent={accent} frame={frame} fps={fps} portrait={portrait} />
      <Fighter side="right" accent={foeAccent} frame={frame} fps={fps} portrait={portrait} flip />

      {/* clash bursts at beat starts (impact frames) */}
      {scenes.map((sc, i) => (
        <Sequence key={'burst' + i} from={Math.round(sc.start * fps)} durationInFrames={Math.round(0.45 * fps)}>
          <ClashBurst accent={i % 2 === 0 ? accent : foeAccent} />
        </Sequence>
      ))}

      {scenes.map((sc, i) => {
        const from = Math.round(sc.start * fps);
        const dur = Math.max(1, Math.round((sc.end - sc.start) * fps));
        return (
          <Sequence key={i} from={from} durationInFrames={dur}>
            <AnimeBeat scene={sc} index={i} accent={accent} portrait={portrait} />
          </Sequence>
        );
      })}

      <div
        style={{
          position: 'absolute',
          bottom: portrait ? 130 : 56,
          left: 72,
          fontFamily: 'Arial, sans-serif',
          fontWeight: 800,
          fontSize: portrait ? 40 : 36,
          letterSpacing: 4,
          color: '#ffffff',
          textShadow: '0 4px 18px rgba(0,0,0,0.95)',
          textTransform: 'uppercase',
        }}
      >
        {series} <span style={{ color: accent }}>· @ZenkuroAnime</span>
      </div>
      {vo ? <Audio src={vo} /> : null}
    </AbsoluteFill>
  );
};

const SpeedLines: React.FC<{ frame: number; totalFrames: number }> = ({ frame, totalFrames }) => {
  const drift = interpolate(frame, [0, totalFrames], [0, 60], { extrapolateRight: 'clamp' });
  const lines = Array.from({ length: 18 }, (_, i) => {
    const a = (i / 18) * Math.PI * 2;
    const len = 380 + ((i * 53) % 260);
    return (
      <div
        key={i}
        style={{
          position: 'absolute',
          left: '50%',
          top: '42%',
          width: len,
          height: 3,
          background: 'linear-gradient(to right, rgba(255,255,255,0.0), rgba(255,255,255,0.20))',
          transform: `rotate(${(a * 180) / Math.PI}deg) translateX(${drift + (i % 5) * 14}px)`,
          transformOrigin: 'left center',
          borderRadius: 2,
        }}
      />
    );
  });
  return <AbsoluteFill style={{ overflow: 'hidden' }}>{lines}</AbsoluteFill>;
};

// Original silhouette fighter: bold shapes only (head, torso, limbs, weapon
// slash arc). Idle bob + lunge pulses; right fighter mirrored.
const Fighter: React.FC<{ side: 'left' | 'right'; accent: string; frame: number; fps: number; portrait: boolean; flip?: boolean }> = ({ side, accent, frame, fps, portrait, flip }) => {
  const bob = Math.sin((frame / fps) * Math.PI * 2 * 0.9 + (side === 'left' ? 0 : 1.6)) * 10;
  const lungeCycle = (frame + (side === 'left' ? 0 : 45)) % (fps * 4);
  const lunge = lungeCycle < 18 ? Math.sin((lungeCycle / 18) * Math.PI) * 46 : 0;
  const inward = side === 'left' ? lunge : -lunge;
  const fx = flip ? -1 : 1;
  return (
    <div
      style={{
        position: 'absolute',
        top: portrait ? 300 : 140,
        left: side === 'left' ? (portrait ? 60 : 120) : undefined,
        right: side === 'right' ? (portrait ? 60 : 120) : undefined,
        transform: `translate(${inward}px, ${bob}px) scaleX(${fx})`,
        opacity: 0.96,
      }}
    >
      <svg width={portrait ? 340 : 300} height={portrait ? 620 : 540} viewBox="0 0 340 620">
        {/* aura flame */}
        <path d="M170 40 C 110 170, 70 260, 95 420 C 105 500, 130 560, 170 590 C 210 560, 235 500, 245 420 C 270 260, 230 170, 170 40 Z" fill={accent} opacity={0.28} />
        <path d="M170 90 C 130 200, 105 280, 122 410 C 130 480, 148 530, 170 552 C 192 530, 210 480, 218 410 C 235 280, 210 200, 170 90 Z" fill={accent} opacity={0.35} />
        {/* head + hair spike */}
        <circle cx="170" cy="128" r="44" fill="#0b0b14" stroke={accent} strokeWidth="5" />
        <path d="M128 108 L150 52 L176 96 L202 46 L222 104 L246 78 L228 132 Z" fill="#0b0b14" stroke={accent} strokeWidth="4" />
        {/* eye slit glow */}
        <rect x="150" y="124" width="42" height="7" rx="3.5" fill={accent} />
        {/* torso mantle */}
        <path d="M118 196 L222 196 L238 360 L102 360 Z" fill="#0b0b14" stroke={accent} strokeWidth="5" />
        <path d="M170 210 L196 240 L170 330 L144 240 Z" fill={accent} opacity={0.85} />
        {/* arms: front punch arm, rear guard arm */}
        <path d="M118 220 L36 292 L58 330 L138 268 Z" fill="#0b0b14" stroke={accent} strokeWidth="5" />
        <path d="M222 220 L292 262 L268 300 L206 262 Z" fill="#0b0b14" stroke={accent} strokeWidth="5" />
        {/* legs stance */}
        <path d="M128 360 L92 552 L128 564 L160 384 Z" fill="#0b0b14" stroke={accent} strokeWidth="5" />
        <path d="M212 360 L256 540 L220 556 L184 384 Z" fill="#0b0b14" stroke={accent} strokeWidth="5" />
        {/* slash arc */}
        <path d="M40 300 Q 170 380, 310 290" fill="none" stroke="#ffffff" strokeWidth="7" strokeLinecap="round" opacity={0.9} />
        <path d="M40 322 Q 170 400, 310 312" fill="none" stroke={accent} strokeWidth="4" strokeLinecap="round" opacity={0.8} />
      </svg>
      {/* ground shadow */}
      <div style={{ width: 280, height: 26, margin: '0 auto', borderRadius: '50%', background: 'radial-gradient(ellipse, rgba(0,0,0,0.75), transparent 70%)' }} />
    </div>
  );
};

const ClashBurst: React.FC<{ accent: string }> = ({ accent }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 11, stiffness: 200, mass: 0.6 } });
  const scale = interpolate(pop, [0, 1], [0.3, 1.25]);
  const opacity = interpolate(frame, [0, 4, 12], [0, 1, 0], { extrapolateRight: 'clamp' });
  const spikes = Array.from({ length: 12 }, (_, i) => {
    const a = (i / 12) * Math.PI * 2;
    return (
      <div
        key={i}
        style={{
          position: 'absolute',
          left: '50%',
          top: '46%',
          width: 190,
          height: 14,
          background: `linear-gradient(to right, ${accent}, transparent)`,
          transform: `rotate(${(a * 180) / Math.PI}deg)`,
          transformOrigin: 'left center',
          borderRadius: 7,
        }}
      />
    );
  });
  return (
    <AbsoluteFill style={{ opacity, transform: `scale(${scale})` }}>
      {spikes}
      <div style={{ position: 'absolute', left: '50%', top: '46%', width: 90, height: 90, marginLeft: -45, marginTop: -45, borderRadius: '50%', background: '#ffffff', filter: 'blur(6px)', opacity: 0.85 }} />
    </AbsoluteFill>
  );
};

const AnimeBeat: React.FC<{ scene: AnimeScene; index: number; accent: string; portrait: boolean }> = ({ scene, index, accent, portrait }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 12, stiffness: 180, mass: 0.8 } });
  const scale = interpolate(pop, [0, 1], [0.75, 1]);
  const opacity = interpolate(frame, [0, 6], [0, 1], { extrapolateRight: 'clamp' });
  const underline = interpolate(frame, [6, 36], [0, 1], { extrapolateRight: 'clamp' });
  const isHook = scene.beat === 'HOOK';
  return (
    <AbsoluteFill style={{ justifyContent: 'flex-end', paddingBottom: portrait ? 330 : 210 }}>
      <div style={{ paddingLeft: 72, paddingRight: 72, opacity, transform: `scale(${scale})`, transformOrigin: 'left bottom' }}>
        <div style={{ fontFamily: 'Arial, sans-serif', fontWeight: 900, fontSize: portrait ? 42 : 38, letterSpacing: 8, color: accent, textTransform: 'uppercase', textShadow: '0 4px 16px rgba(0,0,0,0.95)', marginBottom: 12 }}>
          {scene.loopStep ? scene.loopStep + ' · ' : ''}{scene.beat}
        </div>
        <div
          style={{
            fontFamily: 'Arial, sans-serif',
            fontWeight: 900,
            fontSize: isHook ? (portrait ? 100 : 90) : portrait ? 80 : 70,
            lineHeight: 1.08,
            color: '#ffffff',
            textTransform: 'uppercase',
            textShadow: '0 6px 24px rgba(0,0,0,0.95)',
          }}
        >
          {scene.narrator}
        </div>
        <div style={{ marginTop: 22, height: 10, width: `${Math.round(underline * 100)}%`, backgroundColor: accent, borderRadius: 5 }} />
      </div>
    </AbsoluteFill>
  );
};
