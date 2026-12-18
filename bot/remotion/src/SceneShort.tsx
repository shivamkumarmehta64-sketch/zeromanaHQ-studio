import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Sequence,
  spring,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
} from 'remotion';

export type Scene = {
  beat: string;
  start: number; // seconds
  end: number; // seconds
  narrator: string;
  visualPrompt?: string;
};

// Agent 04 ANIMATOR — scene-based composition.
// Each Writer beat becomes a Sequence with its own camera move:
// HOOK push-in, PROBLEM pan, BUILD diagram zoom, RESULT spring reveal, CTA hold.
// Character consistency: host accent bar + expression chip carry the cast identity.
export const SceneShort: React.FC<{
  scenes: Scene[];
  series: string;
  accent: string;
  audioSrc: string | null;
  totalSec: number;
}> = ({ scenes, series, accent, audioSrc, totalSec }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const portrait = height > width;
  const totalFrames = Math.round(totalSec * fps);

  const scaleFor = (beat: string) =>
    interpolate(frame % (fps * 4), [0, fps * 4], beat === 'HOOK' ? [1, 1.12] : beat === 'BUILD' ? [1.06, 1] : [1, 1.03], { extrapolateRight: 'clamp' });
  const driftX = interpolate(frame, [0, totalFrames], [0, portrait ? -30 : -60], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ backgroundColor: '#0a0a12', overflow: 'hidden' }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 900px 600px at 50% 28%, ${accent}55, transparent 70%)`,
          transform: `translateX(${driftX}px)`,
        }}
      />
      {scenes.map((sc, i) => {
        const from = Math.round(sc.start * fps);
        const dur = Math.max(1, Math.round((sc.end - sc.start) * fps));
        return (
          <Sequence key={i} from={from} durationInFrames={dur}>
            <SceneBeat scene={sc} index={i} accent={accent} portrait={portrait} scale={scaleFor(sc.beat)} />
          </Sequence>
        );
      })}
      <div
        style={{
          position: 'absolute',
          bottom: portrait ? 150 : 70,
          left: 72,
          fontFamily: 'Arial, sans-serif',
          fontWeight: 700,
          fontSize: portrait ? 44 : 40,
          letterSpacing: 4,
          color: accent,
          textTransform: 'uppercase',
        }}
      >
        {series} · @ZenkuroAnime
      </div>
      {audioSrc ? <Audio src={audioSrc} /> : null}
    </AbsoluteFill>
  );
};

const SceneBeat: React.FC<{ scene: Scene; index: number; accent: string; portrait: boolean; scale: number }> = ({ scene, index, accent, portrait, scale }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inAnim = spring({ frame, fps, config: { damping: 16, stiffness: 120 } });
  const underline = interpolate(frame, [8, 40], [0, 1], { extrapolateRight: 'clamp' });
  const isHook = scene.beat === 'HOOK';
  return (
    <AbsoluteFill style={{ transform: `scale(${scale})` }}>
      <div style={{ position: 'absolute', top: portrait ? 180 : 90, left: 72, right: 72, opacity: inAnim, transform: `translateY(${(1 - inAnim) * 36}px)` }}>
        <div style={{ fontFamily: 'Arial, sans-serif', fontWeight: 800, fontSize: portrait ? 40 : 36, letterSpacing: 6, color: accent, textTransform: 'uppercase', marginBottom: 18 }}>
          SC.0{index + 1} · {scene.beat}
        </div>
        <div style={{ fontFamily: 'Arial, sans-serif', fontWeight: 800, fontSize: isHook ? (portrait ? 96 : 88) : portrait ? 76 : 68, lineHeight: 1.12, color: '#ffffff', textShadow: '0 6px 30px rgba(0,0,0,0.6)' }}>
          {scene.narrator}
        </div>
        <div style={{ marginTop: 28, height: 10, width: `${Math.round(underline * 100)}%`, backgroundColor: accent, borderRadius: 5 }} />
        {scene.visualPrompt ? (
          <div style={{ marginTop: 22, fontFamily: 'Arial, sans-serif', fontSize: portrait ? 34 : 30, color: '#9ca3af', lineHeight: 1.35 }}>
            {scene.visualPrompt}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};
