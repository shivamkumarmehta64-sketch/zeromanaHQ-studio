import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';

const resolveSrc = (s: string | null | undefined) =>
  !s ? null : /^(https?:|file:|data:)/.test(s) ? s : staticFile(s);

export type NeonScene = {
  beat: string;
  start: number;
  end: number;
  topLine?: string;
  mainLine: string;
  captionPill?: string;
  imageSrc?: string | null;
  isCutout?: boolean;
  fullBleed?: boolean;
  clipSrc?: string | null;
  accentHex?: string;
  goldAccent?: boolean;
  whipDir?: 'left' | 'right' | 'zoom';
  impactInvert?: boolean;
};

/**
 * Agent 04 ANIMATOR v4.1 — NeonLyricShort (1080x1920 @ 30fps)
 * High-octane AMV/lyric-edit style built exclusively from original AI & procedural assets:
 *   - 60-30-10 Chiaroscuro color psychology (obsidian matte, crimson/violet rim, gold payoff)
 *   - 1.4-2.4s rapid visual cuts with whip-pan snap, velocity push-in, and 2-frame impact flash
 *   - Floating glowing shadow/ember particles + radial speed lines during climax
 *   - Centered glowing neon kinetic typography synced to beat transitions
 */
export const NeonLyricShort: React.FC<{
  scenes: NeonScene[];
  series: string;
  accent: string;
  bgSrc?: string | null;
  audioSrc?: string | null;
  totalSec: number;
}> = ({ scenes, series, accent, bgSrc = null, audioSrc = null, totalSec = 19 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const totalFrames = Math.round(totalSec * fps);
  const vo = resolveSrc(audioSrc);
  const loopBlend = interpolate(frame, [Math.max(0, totalFrames - 10), totalFrames], [1, 0.84], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: '#050509', overflow: 'hidden', opacity: loopBlend }}>
      {scenes.map((sc, i) => {
        const from = Math.round(sc.start * fps);
        const dur = Math.max(1, Math.round((sc.end - sc.start) * fps));
        const beatAccent = sc.accentHex || accent;
        return (
          <Sequence key={i} from={from} durationInFrames={dur}>
            <NeonBeatScene
              scene={sc}
              fallbackBg={bgSrc}
              accent={beatAccent}
              durFrames={dur}
              isFirst={i === 0}
              sceneIndex={i}
            />
          </Sequence>
        );
      })}

      {/* Floating ambient shadow/ember particles across entire Short */}
      <FloatingParticles frame={frame} accent={accent} />

      {/* Subtle series footer inside safe zone; @ZenkuroAnime top-right stamp added by editor.mjs */}
      <div
        style={{
          position: 'absolute',
          bottom: 180,
          left: 72,
          right: 150,
          textAlign: 'center',
          fontFamily: 'Arial, sans-serif',
          fontWeight: 700,
          fontSize: 26,
          letterSpacing: 5,
          color: 'rgba(255,255,255,0.74)',
          textShadow: '0 3px 12px rgba(0,0,0,0.95)',
          textTransform: 'uppercase',
        }}
      >
        {series}
      </div>
      {vo ? <Audio src={vo} /> : null}
    </AbsoluteFill>
  );
};

const FloatingParticles: React.FC<{ frame: number; accent: string }> = ({ frame, accent }) => {
  const dots = Array.from({ length: 18 }, (_, i) => {
    const x = (i * 67 + 40) % 1040;
    const baseY = (i * 131 + 100) % 1800;
    const speed = 1.6 + (i % 4) * 0.7;
    const y = (baseY - frame * speed + 1920 * 4) % 1920;
    const size = 4 + (i % 4) * 3;
    const color = i % 5 === 0 ? '#facc15' : i % 2 === 0 ? accent : '#ef4444';
    return (
      <div
        key={i}
        style={{
          position: 'absolute',
          left: x + Math.sin((frame + i * 9) * 0.08) * 14,
          top: y,
          width: size,
          height: size,
          borderRadius: 999,
          backgroundColor: color,
          opacity: 0.45,
          boxShadow: `0 0 ${size * 3}px ${color}`,
          pointerEvents: 'none',
        }}
      />
    );
  });
  return <AbsoluteFill style={{ pointerEvents: 'none' }}>{dots}</AbsoluteFill>;
};

const NeonBeatScene: React.FC<{
  scene: NeonScene;
  fallbackBg: string | null | undefined;
  accent: string;
  durFrames: number;
  isFirst: boolean;
  sceneIndex: number;
}> = ({ scene, fallbackBg, accent, durFrames, isFirst, sceneIndex }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const img = resolveSrc(scene.imageSrc);
  const clip = resolveSrc(scene.clipSrc || fallbackBg);

  // Velocity-ramp whip entry + steady drift push-in + impact micro-shake
  const whip = spring({ frame, fps, config: { damping: 13, stiffness: 260, mass: 0.75 } });
  const whipOffset =
    scene.whipDir === 'left'
      ? (1 - whip) * -110
      : scene.whipDir === 'right'
        ? (1 - whip) * 110
        : 0;
  const push = interpolate(frame, [0, durFrames], [1.03, 1.18], { extrapolateRight: 'clamp' });
  const scale = push + (1 - whip) * 0.14;
  const shakeX = Math.sin(frame * 2.1) * (frame < 7 ? 7 : 1.6) + whipOffset;
  const shakeY = Math.cos(frame * 2.7) * (frame < 7 ? 5 : 1.3) + Math.sin(frame * 0.14) * 5;
  const charTilt = Math.sin(frame * 0.09) * 0.65;
  const flashOpacity = isFirst ? 0 : interpolate(frame, [0, 4], [0.62, 0], { extrapolateRight: 'clamp' });
  const invertBeat = Boolean(scene.impactInvert && frame < 2);
  const showSpeedLines = scene.beat === 'BUILD' || scene.beat === 'RESULT';

  // Neon kinetic typography pop
  const textPop = spring({ frame: Math.max(0, frame - 1), fps, config: { damping: 11, stiffness: 230, mass: 0.7 } });
  const textScale = interpolate(textPop, [0, 1], [0.72, 1]);
  const textOpacity = interpolate(frame, [0, 3], [0.2, 1], { extrapolateRight: 'clamp' });

  return (
    <AbsoluteFill style={{ overflow: 'hidden', filter: invertBeat ? 'invert(0.9) contrast(1.4)' : undefined }}>
      {/* Layer 1: Atmospheric 9:16 fill (aura for transparent PNG cutouts, blurred color wash for opaque frames) */}
      {img && !scene.isCutout ? (
        <AbsoluteFill style={{ transform: `scale(${scale * 1.18})`, filter: 'blur(30px) brightness(0.42) saturate(1.45)' }}>
          <Img src={img} style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 50% 44%, ${accent}70 0%, #090914 56%, #040408 100%)`,
          }}
        />
      )}

      {/* Optional radial speed lines behind transparent character cutouts or on climax cuts */}
      {showSpeedLines || scene.isCutout ? (
        <AbsoluteFill style={{ pointerEvents: 'none', opacity: scene.isCutout ? 0.34 : 0.25 }}>
          {Array.from({ length: 14 }, (_, idx) => {
            const deg = (idx / 14) * 360 + (sceneIndex * 17) % 30;
            return (
              <div
                key={idx}
                style={{
                  position: 'absolute',
                  left: '50%',
                  top: '46%',
                  width: 480,
                  height: 3,
                  background: `linear-gradient(to right, transparent, ${accent})`,
                  transform: `rotate(${deg}deg) translateX(${140 + (frame * 6) % 120}px)`,
                  transformOrigin: 'left center',
                }}
              />
            );
          })}
        </AbsoluteFill>
      ) : null}

      {/* Layer 2: Transparent anime PNG cutout OR full-bleed / focal anime PNG */}
      {img && scene.isCutout ? (
        <AbsoluteFill
          style={{
            top: 140,
            height: 1520,
            justifyContent: 'center',
            alignItems: 'center',
            transform: `scale(${scale}) translate(${shakeX}px, ${shakeY}px) rotate(${charTilt}deg)`,
          }}
        >
          <Img
            src={img}
            style={{
              width: '94%',
              height: '100%',
              objectFit: 'contain',
              filter: `contrast(1.12) saturate(1.18) drop-shadow(0 0 26px ${accent}) drop-shadow(0 16px 34px rgba(0,0,0,0.96))`,
            }}
          />
        </AbsoluteFill>
      ) : img && scene.fullBleed ? (
        <AbsoluteFill
          style={{
            transform: `scale(${scale}) translate(${shakeX}px, ${shakeY}px) rotate(${charTilt * 0.5}deg)`,
            overflow: 'hidden',
          }}
        >
          <Img src={img} style={{ width: '100%', height: '100%', objectFit: 'cover', filter: 'contrast(1.14) saturate(1.18)' }} />
        </AbsoluteFill>
      ) : img ? (
        <AbsoluteFill
          style={{
            top: 320,
            height: 1080,
            transform: `scale(${scale}) translate(${shakeX}px, ${shakeY}px) rotate(${charTilt * 0.5}deg)`,
            boxShadow: '0 0 90px rgba(0,0,0,0.92)',
            overflow: 'hidden',
          }}
        >
          <Img src={img} style={{ width: '100%', height: '100%', objectFit: 'cover', filter: 'contrast(1.16) saturate(1.2)' }} />
        </AbsoluteFill>
      ) : clip ? (
        <AbsoluteFill
          style={{
            top: 320,
            height: 1080,
            transform: `scale(${scale}) translate(${shakeX}px, ${shakeY}px)`,
            overflow: 'hidden',
          }}
        >
          <OffthreadVideo src={clip} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
        </AbsoluteFill>
      ) : null}

      {/* Layer 3: 60-30-10 Chiaroscuro vignette + crimson/violet atmospheric rim */}
      <AbsoluteFill
        style={{
          background:
            'linear-gradient(to bottom, rgba(6,6,12,0.92) 0%, rgba(6,6,12,0.12) 26%, rgba(6,6,12,0.20) 72%, rgba(6,6,12,0.94) 100%)',
        }}
      />
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 680px 420px at 50% 48%, ${accent}33 0%, transparent 72%)`,
        }}
      />

      {/* Layer 4: Centered glowing kinetic typography */}
      <AbsoluteFill
        style={{
          justifyContent: 'center',
          alignItems: 'center',
          paddingLeft: 80,
          paddingRight: 150,
          paddingBottom: 80,
        }}
      >
        <div
          style={{
            textAlign: 'center',
            opacity: textOpacity,
            transform: `scale(${textScale})`,
          }}
        >
          {scene.topLine ? (
            <div
              style={{
                fontFamily: 'Arial, sans-serif',
                fontWeight: 900,
                fontSize: 44,
                letterSpacing: 2,
                color: scene.goldAccent ? '#FACC15' : '#ffffff',
                textShadow: `0 0 18px ${accent}, 0 4px 14px rgba(0,0,0,0.95)`,
                marginBottom: 8,
              }}
            >
              {scene.topLine}
            </div>
          ) : null}
          <div
            style={{
              fontFamily: 'Arial, sans-serif',
              fontWeight: 900,
              fontSize: 84,
              lineHeight: 1.02,
              letterSpacing: 1,
              color: scene.goldAccent ? '#FEF08A' : '#ffffff',
              textTransform: 'uppercase',
              WebkitTextStroke: `2px ${scene.goldAccent ? '#CA8A04' : accent}`,
              textShadow: `0 0 24px ${scene.goldAccent ? '#FACC15' : accent}, 0 0 54px ${accent}, 0 6px 24px rgba(0,0,0,0.98)`,
            }}
          >
            {scene.mainLine}
          </div>
        </div>
      </AbsoluteFill>

      {/* Agent 05 Editor yellow highlighted caption pill inside lower safe zone */}
      {scene.captionPill ? (
        <div
          style={{
            position: 'absolute',
            bottom: 270,
            left: 80,
            right: 150,
            display: 'flex',
            justifyContent: 'center',
            opacity: textOpacity,
          }}
        >
          <span
            style={{
              backgroundColor: scene.goldAccent ? '#FACC15' : '#FDE047',
              color: '#09090b',
              fontFamily: 'Arial, sans-serif',
              fontWeight: 900,
              fontSize: 30,
              padding: '8px 20px',
              borderRadius: 10,
              boxShadow: '0 6px 24px rgba(0,0,0,0.85)',
              letterSpacing: 0.5,
            }}
          >
            {scene.captionPill}
          </span>
        </div>
      ) : null}

      {/* Impact flash on beat cut */}
      {flashOpacity > 0 ? (
        <AbsoluteFill style={{ backgroundColor: '#ffffff', opacity: flashOpacity, pointerEvents: 'none' }} />
      ) : null}
    </AbsoluteFill>
  );
};
