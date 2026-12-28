"""What a program plays: spu.c's sound and the CD's on top of it, from audio tracks or from sectors of sound between the data.

    cd_sound.py RUN_DIRECTORY DISC FIRST_LBA,...,END OUT.bin [SECONDS_FROM_START]

RUN_DIRECTORY is what psx.cpp leaves of a run with the options `spu` and `cd=`: spu.log, spu.bin, cd.log and log.txt.  DISC and the
tracks' first sectors are the same as for psx.cpp.  spu.exe has to be beside this file or in the PATH.  OUT.bin gets 44,100 Hz, both
channels, from the start of the run: tools/make_show_demo.py takes it as sound.bin.  Nothing of it may go into this repository.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

CLOCK, RATE, SECTOR = 33868800, 44100, 2352
SEEK = .25                              # seconds until a track is heard


def commands(path):
    """The CD's: (second, code, parameters)"""
    for line in open(path):
        w = line.split()
        if w[2] != "cmd":              # `sector`: what it reads, for the translator; `xa`: sound(), below
            continue
        yield int(w[0]) / CLOCK, int(w[3], 16), [int(x, 16) for x in w[4:]]


def number(bcd):
    return (bcd >> 4) * 10 + (bcd & 15)


def sound(path, image):
    """Sectors of compressed sound (XA): (second, words of both channels) for each stretch that goes on without a gap"""
    parts, last, end, rate = [], [0, 0, 0, 0], 0., 37800
    for line in open(path):
        w = line.split()
        if w[2] != "xa":
            continue
        t, coding = int(w[0]) / CLOCK, int(w[4], 16) & 255
        if coding & 0x10:
            raise SystemExit("8-bit sound sectors are not known here")
        stereo, rate = coding & 1, 18900 if coding & 4 else 37800
        if not parts or t > end + .1 or parts[-1][2] != rate:
            parts.append((t, [], rate))
            last, end = [0, 0, 0, 0], t
        data, channels = image[int(w[3].rstrip(",")) * SECTOR + 24:][:18 * 128].tobytes(), ([], [])
        for group in range(0, 18 * 128, 128):
            for unit in range(8):
                head, side = data[group + 4 + unit], unit & 1 if stereo else 0
                shift, (f0, f1) = min(12, head & 15), ((0, 0), (60, 0), (115, -52), (98, -55))[head >> 4 & 3]
                a, b, out = last[2 * side], last[2 * side + 1], channels[side]
                for byte in data[group + 16 + unit // 2:group + 128:4]:
                    n = byte >> 4 if unit & 1 else byte & 15
                    s = ((n - 16 if n > 7 else n) << 12 >> shift) + (a * f0 + b * f1 + 32 >> 6)
                    s = -32768 if s < -32768 else 32767 if s > 32767 else s
                    a, b = s, a
                    out.append(s)
                last[2 * side], last[2 * side + 1] = a, b
        words = np.array(channels if stereo else (channels[0], channels[0]), np.int16).T
        parts[-1][1].append(words)
        end += len(words) / rate
    for t, words, rate in parts:
        words = np.concatenate(words)
        at = np.arange(int(len(words) * RATE / rate)) * rate / RATE
        yield t, np.stack([np.interp(at, np.arange(len(words)), words[:, k]) for k in (0, 1)], 1)


def main():
    run, disc, tracks, out = Path(sys.argv[1]), sys.argv[2], [int(x) for x in sys.argv[3].split(",")], sys.argv[4]
    last = int(re.findall(r"cycle (\d+)", (run / "log.txt").read_text())[-1]) / CLOCK
    seconds = float(sys.argv[5]) if len(sys.argv) > 5 else last
    here = Path(__file__).parent / "spu.exe"
    subprocess.run([here if here.exists() else shutil.which("spu.exe") or "spu", run / "spu.log", run / "spu.bin", out, "0", str(seconds)], check=True)
    mixed = np.fromfile(out, "<i2").reshape(-1, 2).astype(np.int32)

    # how loud the CD is: two registers and the main volume, as they change
    log = np.fromfile(run / "spu.log", "<u4").reshape(-1, 3)
    level = np.zeros(len(mixed), np.float32)
    now, at, state = 0, 0, {0x1B0: 0, 0x180: 0x3FFF, 0x1AA: 0xC001}
    for cycle, address, value in log.tolist():
        k = (address & 0xFFF) - 0xC00
        if k in state:
            end = min(len(mixed), int(cycle * 256 / CLOCK * RATE))
            level[at:end] = now
            at, state[k] = max(at, end), value & 0xFFFF
            cd, main_volume = (((state[r] ^ 0x8000) - 0x8000) / 32768 for r in (0x1B0, 0x180))
            now = abs(cd) * min(1, abs(main_volume) * 2) * (state[0x1AA] & 1)
    level[at:] = now
    if not level.any():
        level[:] = .5
        print("the CD's volume is never set: taken as a half")

    # when it plays what
    place, new, playing, parts = 0, False, None, []
    for t, code, w in commands(run / "cd.log"):
        if code == 0x02:
            place, new = (number(w[0]) * 60 + number(w[1])) * 75 + number(w[2]) - 150, True
        if code == 0x03 and playing and not new:
            continue                    # it goes on
        if playing and code in (0x03, 0x06, 0x08, 0x09, 0x15, 0x16, 0x1B):
            parts.append((*playing, t))
            playing = None
        if code == 0x03 and any(a <= place + 150 and place < b for a, b in zip(tracks[1:], tracks[2:])):
            playing, new = (t + SEEK, place), False
    if playing:
        parts.append((*playing, seconds))
    image = np.memmap(disc, "u1", "r")
    for start, sector, end in parts:
        first = max(sector, tracks[1])  # what comes before the first track is silent
        a, b = int((start + (first - sector) / 75) * RATE), min(int(end * RATE), len(mixed))
        if b <= a:
            continue
        music = np.frombuffer(image[first * SECTOR:(tracks[-1]) * SECTOR].tobytes()[:(b - a) * 4], "<i2").reshape(-1, 2)
        b = a + len(music)
        mixed[a:b] += (music * level[a:b, None]).astype(np.int32)
        print("the CD from sector %d on: %.1f to %.1f s" % (sector, start, b / RATE))
    for start, music in sound(run / "cd.log", image):
        a = int(start * RATE)
        music = music[:max(0, len(mixed) - a)]
        mixed[a:a + len(music)] += (music * level[a:a + len(music), None]).astype(np.int32)
        print("sectors of sound: %.1f to %.1f s" % (start, start + len(music) / RATE))
    np.clip(mixed, -32768, 32767).astype("<i2").tofile(out)


if __name__ == "__main__":
    main()
