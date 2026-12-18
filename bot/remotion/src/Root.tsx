import React from 'react';
import { Composition } from 'remotion';
import { Short } from './Short';
import { SceneShort } from './SceneShort';
import { MotionShort } from './MotionShort';
import { AnimeShort } from './AnimeShort';
import { NeonLyricShort } from './NeonLyricShort';

// Zenkuro render contract (data/roadmap.json): 1080x1920 @30fps, 16-22s Shorts.
export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="Short"
        component={Short}
        durationInFrames={570}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          hook: 'Lucifero charged his strongest spell.',
          body: 'Asta shattered it in one slash.',
          series: 'Black Clover',
          accent: '#7c3aed',
          audioSrc: null as string | null,
        }}
      />
      <Composition
        id="SceneShort"
        component={SceneShort}
        durationInFrames={570}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          scenes: [
            { beat: 'HOOK', start: 0, end: 3, narrator: 'He had no plan, no experience — only one idea.' },
            { beat: 'BUILD', start: 3, end: 12, narrator: 'Lucifero charged his strongest spell. Asta shattered it in one slash.' },
            { beat: 'CTA', start: 12, end: 19, narrator: 'Follow for the next episode.' },
          ],
          series: 'Black Clover',
          accent: '#7c3aed',
          audioSrc: null as string | null,
          totalSec: 19,
        }}
      />
      <Composition
        id="MotionShort"
        component={MotionShort}
        durationInFrames={570}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          scenes: [
            { beat: 'HOOK', start: 0, end: 3, narrator: 'He held back for years.' },
            { beat: 'BUILD', start: 3, end: 12, narrator: 'Lucifero charged his strongest spell. Asta shattered it in one slash.' },
            { beat: 'CTA', start: 12, end: 19, narrator: 'Follow for the next episode.' },
          ],
          series: 'Black Clover',
          accent: '#FF2D38',
          bgSrc: null as string | null,
          audioSrc: null as string | null,
          totalSec: 19,
        }}
      />
      <Composition
        id="AnimeShort"
        component={AnimeShort}
        durationInFrames={570}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          scenes: [
            { beat: 'HOOK', start: 0, end: 1.7, narrator: 'Lucifero charged his strongest spell.', loopStep: 'STAKES' },
            { beat: 'PROBLEM', start: 1.7, end: 5, narrator: "Why didn't it touch the swordsman?", loopStep: 'BIG QUESTION' },
            { beat: 'BUILD', start: 5, end: 13, narrator: "Anti-magic doesn't block — it deletes the spell itself.", loopStep: 'HEAD FAKE' },
            { beat: 'RESULT', start: 13, end: 17, narrator: 'Devil Union extends the deletion zone.', loopStep: 'RE-HOOK' },
            { beat: 'CTA', start: 17, end: 19, narrator: 'Next: the 3-second rule.', loopStep: 'RE-HOOK' },
          ],
          series: 'Black Clover',
          accent: '#FF2D38',
          foeAccent: '#7c3aed',
          bgSrc: 'ember.mp4' as string | null,
          audioSrc: null as string | null,
          totalSec: 19,
        }}
      />
      <Composition
        id="NeonLyricShort"
        component={NeonLyricShort}
        durationInFrames={570}
        fps={30}
        width={1080}
        height={1920}
        defaultProps={{
          scenes: [
            { beat: 'HOOK', start: 0, end: 1.7, topLine: "it's", mainLine: 'IMPOSSIBLE', accentHex: '#a855f7' },
            { beat: 'PROBLEM', start: 1.7, end: 5.0, topLine: 'no flashy spells', mainLine: 'PURE SHADOW', accentHex: '#a855f7' },
            { beat: 'BUILD', start: 5.0, end: 12.5, topLine: 'hidden in plain sight', mainLine: 'PEAK POWER', accentHex: '#ef4444' },
            { beat: 'RESULT', start: 12.5, end: 16.8, topLine: 'that settles it', mainLine: 'ABSOLUTE', accentHex: '#a855f7' },
            { beat: 'CTA', start: 16.8, end: 19.0, topLine: 'comment below', mainLine: 'WHO SURVIVES?', accentHex: '#a855f7' },
          ],
          series: 'Shadow Monarch · Original',
          accent: '#a855f7',
          bgSrc: 'ember.mp4' as string | null,
          audioSrc: null as string | null,
          totalSec: 19,
        }}
      />
      <Composition
        id="Short16x9"
        component={Short}
        durationInFrames={570}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{
          hook: 'Every Magic Knight Captain ranked.',
          body: 'The number one is not who you think.',
          series: 'Black Clover',
          accent: '#2563eb',
          audioSrc: null as string | null,
        }}
      />
    </>
  );
};
