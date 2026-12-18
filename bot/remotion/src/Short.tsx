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

// Original motion-graphics Short (9:16 default, 16:9 via Short16x9 composition).
// Layout honors Zenkuro caption safe zone roughly (title/hooks stacked, big type).
export const Short: React.FC<{
  hook: string;
  body: string;
  series: string;
  accent: string;
  audioSrc: string | null;
}> = ({ hook, body, series, accent, audioSrc }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const portrait = height > width;

  const hookScale = spring({ frame, fps, config: { damping: 14, stiffness: 120 } });
  const bodyIn = spring({ frame: frame - 45, fps, config: { damping: 16, stiffness: 110 } });
  const bgShift = interpolate(frame, [0, 570], [0, 40], { extrapolateRight: 'clamp' });
  const underline = interpolate(frame, [30, 90], [0, 1], { extrapolateRight: 'clamp' });

  const hookSize = portrait ? 92 : 84;
  const bodySize = portrait ? 72 : 60;

  return (
    <AbsoluteFill style={{ backgroundColor: '#0a0a12', overflow: 'hidden' }}>
      {/* accent glow that slowly drifts (visual reset every ~2-4s keeps interest) */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 900px 600px at ${50 + bgShift / 10}% 30%, ${accent}55, transparent 70%)`,
        }}
      />
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 700px 500px at ${50 - bgShift / 8}% 85%, ${accent}33, transparent 70%)`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          top: portrait ? 180 : 90,
          left: 72,
          right: 72,
          transform: `scale(${hookScale})`,
          transformOrigin: 'left center',
        }}
      >
        <div
          style={{
            fontFamily: 'Arial, sans-serif',
            fontWeight: 800,
            fontSize: hookSize,
            lineHeight: 1.08,
            color: '#ffffff',
            textShadow: '0 6px 30px rgba(0,0,0,0.6)',
          }}
        >
          {hook}
        </div>
        <div
          style={{
            marginTop: 28,
            height: 10,
            width: `${Math.round(underline * 100)}%`,
            backgroundColor: accent,
            borderRadius: 5,
          }}
        />
      </div>

      <Sequence from={45}>
        <div
          style={{
            position: 'absolute',
            top: portrait ? 720 : 430,
            left: 72,
            right: 72,
            opacity: bodyIn,
            transform: `translateY(${(1 - bodyIn) * 40}px)`,
          }}
        >
          <div
            style={{
              fontFamily: 'Arial, sans-serif',
              fontWeight: 700,
              fontSize: bodySize,
              lineHeight: 1.15,
              color: '#e5e7eb',
            }}
          >
            {body}
          </div>
        </div>
      </Sequence>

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
