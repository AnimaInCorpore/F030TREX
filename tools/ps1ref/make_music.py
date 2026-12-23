#!/usr/bin/env python3
"""Music of the PS1 T-Rex demo for TREX/ps1/ps1_demo.s.

make_music.py CAPTURE_DIR OUT.SND

CAPTURE_DIR holds what psx.exe wrote with the "spu" option (spu.log, spu.bin,
log.txt) and full.raw, spu.exe's 44.1 kHz stereo rendering of it.  See README.md.

The file starts where the original shows its first picture and ends one lap of
its sequence (72 bars, 175.012 s) after the loop point:
  "PS1M", loop point in bytes from the start of the file, length, 0   (longs)
  12292.5 Hz mono samples, 16 bits, half scale: the player adds neighbours.
"""
import re, struct, sys
import numpy as np
from scipy.signal import resample_poly

CPU = 33868800.0
RATE = 25175000 / 512 / 4           # Falcon DMA sound, four frames per sample
LAP = 8708 * 680688 / CPU           # measured: the driver advances once per blank
LOOP_FROM = 6.0                     # both laps' reverb has settled by then
FADE = 0.030

def main():
    src, out = sys.argv[1:3]
    first = next(int(m.group(1)) for m in map(re.compile(r'frame 1 cycle (\d+)').match,
                                             open(src + '/log.txt')) if m) / CPU
    a = np.fromfile(src + '/full.raw', '<i2').reshape(-1, 2).astype(float).mean(1)
    # 44100 -> 12292.48: 2788/10002 is off by 0.4 ppm
    a = resample_poly(a[int(round(first * 44100)):], 2788, 10002)
    if len(a) < (LOOP_FROM + LAP) * RATE:
        sys.exit('capture too short: needs %.0f s after the first picture' % (LOOP_FROM + LAP))
    start = int(round(LOOP_FROM * RATE / 32)) * 32
    end = start + int(round(LAP * RATE / 32)) * 32
    n = int(FADE * RATE)
    w = np.linspace(0, 1, n)
    a[end - n:end] = a[end - n:end] * (1 - w) + a[start - n:start] * w
    a = a[:end]
    print('peak %.0f, rms %.0f, %d samples, %.3f s, loop error %.1f ms' % (
        abs(a).max(), np.sqrt((a * a).mean()), end, end / RATE,
        1000 * abs((end - start) / RATE - LAP)))
    rng = np.random.default_rng(1)
    a = np.clip(np.rint(a / 2 + rng.random(end) - rng.random(end)), -16383, 16383).astype('>i2')
    head = struct.pack('>4sIII', b'PS1M', 16 + start * 2, 16 + end * 2, 0)
    open(out, 'wb').write(head + a.tobytes())

if __name__ == '__main__':
    main()
