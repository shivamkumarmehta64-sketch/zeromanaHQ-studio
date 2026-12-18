import React from 'react';
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
} from 'remotion';

const resolveSrc = (s: string | null) =>
  !s ? null : /^(https?:|file:|data:)/.test(s) ? s : staticFile(s);

export type MotionScene = {
  beat: string;
  start: number;
  end: number;
  narrator: string;
};

// Agent 04 ANIMATOR v2 — MOTION Short (Eminence-style structure, original footage only).
// Full-bleed background video (blurred-fill via CSS scale+blur layers) with slow
// Ken-Burns zoom, dark scrim, and 1-3 word kinetic lyric phrases on beats.
// bgSrc must be footage you own/license or generated plates (bot/make-plates.py).
export const MotionShort: React.FC<{
  scenes: MotionScene[];
  series: string;
  accent: string;
  bgSrc: string | null;
  audioSrc: string | null;
  totalSec: number;
}> = ({ scenes, series, accent, bgSrc, audioSrc, totalSec }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const portrait = height > width;
  const totalFrames = Math.round(totalSec * fps);
  // Continuous slow zoom 1.00 -> 1.18 across the whole Short (Ken Burns drift).
  const zoom = interpolate(frame, [0, totalFrames], [1.0, 1.18], { extrapolateRight: 'clamp' });
  const driftY = interpolate(frame, [0, totalFrames], [0, portrait ? -40 : -24], { extrapolateRight: 'clamp' });
  const bg = resolveSrc(bgSrc);
  const vo = resolveSrc(audioSrc);

  return (
    <AbsoluteFill style={{ backgroundColor: '#050508', overflow: 'hidden' }}>
      {bg ? (
        <>
          {/* blurred-fill underlay */}
          <AbsoluteFill style={{ transform: `scale(${zoom * 1.15})`, filter: 'blur(28px) brightness(0.55) saturate(1.2)' }}>
            <OffthreadVideo src={bg} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
          </AbsoluteFill>
          {/* sharp foreground plate */}
          <AbsoluteFill style={{ transform: `scale(${zoom}) translateY(${driftY}px)` }}>
            <OffthreadVideo src={bg} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
          </AbsoluteFill>
          {/* dark scrim for caption legibility (Eminence grade: near-black shadows) */}
          <AbsoluteFill style={{ background: 'linear-gradient(to bottom, rgba(0,0,0,0.55) 0%, rgba(0,0,0,0.15) 35%, rgba(0,0,0,0.35) 70%, rgba(0,0,0,0.78) 100%)' }} />
          <AbsoluteFill style={{ background: `radial-gradient(ellipse 900px 600px at 50% 30%, ${accent}30, transparent 70%)` }} />
        </>
      ) : (
        <AbsoluteFill style={{ background: `radial-gradient(ellipse 900px 700px at 50% 35%, ${accent}66, #050508 75%)` }} />
      )}

      {scenes.map((sc, i) => {
        const from = Math.round(sc.start * fps);
        const dur = Math.max(1, Math.round((sc.end - sc.start) * fps));
        return (
          <Sequence key={i} from={from} durationInFrames={dur}>
            <LyricBeat scene={sc} index={i} accent={accent} portrait={portrait} />
          </Sequence>
        );
      })}

      <div
        style={{
          position: 'absolute',
          bottom: portrait ? 140 : 60,
          left: 72,
          fontFamily: 'Arial, sans-serif',
          fontWeight: 800,
          fontSize: portrait ? 42 : 38,
          letterSpacing: 4,
          color: '#ffffff',
          textShadow: '0 4px 18px rgba(0,0,0,0.9)',
          textTransform: 'uppercase',
        }}
      >
        {series} <span style={{ color: accent }}>· @ZenkuroAnime</span>
      </div>
      {vo ? <Audio src={vo} /> : null}
    </AbsoluteFill>
  );
};

const LyricBeat: React.FC<{ scene: MotionScene; index: number; accent: string; portrait: boolean }> = ({ scene, index, accent, portrait }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  // Lyric punch: fast spring pop-in, hold, slight settle — beat-synced feel.
  const pop = spring({ frame, fps, config: { damping: 12, stiffness: 180, mass: 0.8 } });
  const scale = interpolate(pop, [0, 1], [0.7, 1]);
  const opacity = interpolate(frame, [0, 6], [0, 1], { extrapolateRight: 'clamp' });
  const isHook = scene.beat === 'HOOK';
  return (
    <AbsoluteFill style={{ justifyContent: 'flex-end', paddingBottom: portrait ? 340 : 220 }}>
      <div style={{ paddingLeft: 72, paddingRight: 72, opacity, transform: `scale(${scale})`, transformOrigin: 'left bottom' }}>
        <div style={{ fontFamily: 'Arial, sans-serif', fontWeight: 900, fontSize: portrait ? 44 : 40, letterSpacing: 8, color: accent, textTransform: 'uppercase', textShadow: '0 4px 16px rgba(0,0,0,0.95)', marginBottom: 14 }}>
          {scene.beat}
        </div>
        <div
          style={{
            fontFamily: 'Arial, sans-serif',
            fontWeight: 900,
            fontSize: isHook ? (portrait ? 104 : 92) : portrait ? 84 : 74,
            lineHeight: 1.08,
            color: '#ffffff',
            textTransform: 'uppercase',
            textShadow: '0 6px 24px rgba(0,0,0,0.95), 0 0 2px rgba(0,0,0,0.9)',
          }}
        >
          {scene.narrator}
        </div>
      </div>
    </AbsoluteFill>
  );
};
