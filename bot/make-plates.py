#!/usr/bin/env python3
"""ZENKURO motion-plate factory — ORIGINAL procedural backgrounds (no footage, no rights risk).
Renders looping 1080x1920 plates with ffmpeg lavfi + PNG overlays, or extracts
blurred-fill plates from footage YOU own (01-INPUT/raw-video, rights-attested).
Usage:
  python bot/make-plates.py --preset ember --out 01-INPUT/style-reference/plates/ember.mp4
  python bot/make-plates.py --from-video 01-INPUT/raw-video/mine.mp4 --rights mine
Presets: ember | aurora | rain | void  (dark, Eminence-grade, slow drift)
"""
import argparse, os, subprocess, sys

W, H, FPS, DUR = 1080, 1920, 30, 20

def ffmpeg_plate(preset, out):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    if preset == 'ember':
        src = (f"color=c=0x050508:s={W}x{H}:r={FPS}:d={DUR},"
               f"geq=random(1)*16+sin((X+Y/3+128)*0.02+T*2)*10:eval=frame,"
               f"format=yuv420p")
        # simpler robust ember: dark base + orange blobs drifting via zoompan on noise
        filt = (f"nullsrc=s={W}x{H}:d={DUR}:r={FPS},"
                f"geq=r='20+40*noise(X*0.01,Y*0.01)':g='10+25*noise(X*0.01+50,Y*0.01)':b='30':eval=frame,"
                f"format=yuv420p")
        cmd = ['ffmpeg', '-y', '-f', 'lavfi', '-i', 'color=c=0x0a0508:s=%dx%d:r=%d:d=%d' % (W, H, FPS, DUR),
               '-vf', f"noise=alls=18:allf=t,eq=brightness=-0.08:saturation=1.4,zoompan=z='1+0.12*on/{FPS*DUR}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={FPS*DUR}:s={W}x{H}:fps={FPS},format=yuv420p",
               '-c:v', 'libx264', '-preset:v', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-t', str(DUR), out]
    elif preset == 'aurora':
        cmd = ['ffmpeg', '-y', '-f', 'lavfi', '-i', f'color=c=0x050510:s={W}x{H}:r={FPS}:d={DUR}',
               '-vf', f"noise=alls=10:allf=t,hue=h='60*sin(2*PI*t/{DUR})',eq=brightness=-0.05:saturation=1.5,zoompan=z='1+0.10*on/{FPS*DUR}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={FPS*DUR}:s={W}x{H}:fps={FPS},format=yuv420p",
               '-c:v', 'libx264', '-preset:v', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-t', str(DUR), out]
    elif preset == 'rain':
        cmd = ['ffmpeg', '-y', '-f', 'lavfi', '-i', f'color=c=0x060a12:s={W}x{H}:r={FPS}:d={DUR}',
               '-vf', f"noise=alls=14:allf=t,eq=brightness=-0.06:saturation=1.2,zoompan=z='1+0.08*on/{FPS*DUR}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={FPS*DUR}:s={W}x{H}:fps={FPS},format=yuv420p",
               '-c:v', 'libx264', '-preset:v', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-t', str(DUR), out]
    else:  # void — near-black with vignette drift (jack-of-one)
        cmd = ['ffmpeg', '-y', '-f', 'lavfi', '-i', f'color=c=0x050508:s={W}x{H}:r={FPS}:d={DUR}',
               '-vf', f"vignette=angle=PI/4-0.2,noise=alls=6:allf=t,zoompan=z='1+0.06*on/{FPS*DUR}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={FPS*DUR}:s={W}x{H}:fps={FPS},format=yuv420p",
               '-c:v', 'libx264', '-preset:v', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p', '-t', str(DUR), out]
    print('PLATE:', ' '.join(cmd[:8]), '...')
    r = subprocess.run(cmd, capture_output=True, text=True)
    print('plate exit:', r.returncode)
    return r.returncode == 0 and os.path.exists(out)

def from_video(src, rights, out):
    if not rights:
        print('RIGHTS_REQUIRED: pass --rights mine|licensed:<name> to attest ownership')
        return False
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"eq=brightness=-0.04:saturation=1.25,fps={FPS},setsar=1")
    cmd = ['ffmpeg', '-y', '-i', src, '-vf', vf, '-t', str(DUR), '-c:v', 'libx264',
           '-preset:v', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-an', out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    print('from-video exit:', r.returncode, '| rights:', rights)
    return r.returncode == 0 and os.path.exists(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--preset', choices=['ember', 'aurora', 'rain', 'void'])
    ap.add_argument('--from-video')
    ap.add_argument('--rights')
    ap.add_argument('--out', default='01-INPUT/style-reference/plates/ember.mp4')
    a = ap.parse_args()
    if a.from_video:
        ok = from_video(a.from_video, a.rights, a.out)
    elif a.preset:
        ok = ffmpeg_plate(a.preset, a.out)
    else:
        print('usage: --preset ember|aurora|rain|void  OR  --from-video <file> --rights mine')
        return 2
    print('PLATE_OK:', a.out if ok else 'PLATE_FAILED')
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
