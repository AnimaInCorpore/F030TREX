"""The chase's sounds for TREX/ps1/sound.s, from the game's own (OPTIMIZATION.md 1.6).

  make_chase_sounds.py [--hires] [--cockpits] SOUNDS OUT_DIR

SOUNDS holds WAVs that FrostySounds.exe decoded from an installed Battlefront
(docs/asset-conversion.md); they and what is made of them stay out of the repository.
Writes sound.bin and sound.i:

  curve     256 words: a sample's code to its value; codes are logarithmic
  gains     a word per level, 1.25 dB apart, 14 bits
  sides     two words per side, left and right, 14 bits
  list      per sound three longs: its first and the one behind its last code, how far to go
            back at the end (0: it is over); and two words: codes in a CHUNK, and its rank: a
            higher one may cut a lower one off
  codes     12,292 a second, one voice, in whole CHUNKs; the engines' loops have half of
            them, as next to nothing in them is above 3 kHz and the mixing takes time

The mixer adds up to four voices without looking for overflows, so the levels' limits
are such that none is possible: LOUDEST twice for effects and what BASE leaves for the engines.
"""
import math
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 25175000 / 512 / 4       # every sample makes four frames of the DMA's 49.17 kHz
CHUNK = 64                      # samples the mixer does at a time
LEVELS, STEP = 24, 1.25         # dB
SIDES = ((1, .30), (.95, .58), (.8, .8), (.58, .95), (.30, 1))
LOUDEST = .317                  # of full scale, an effect at level 0
BASE = (10, 8)                  # the engines' level 0: X-wing, TIE; the mixer doubles them
BEND = 40.                      # of the codes' curve
PASS_PEAK, ROCK_PEAK = .9, .48   # seconds into the sound when the thing is nearest


def load(folder, name):
    """A WAV as one channel at RATE, by the discrete Fourier transform."""
    with wave.open(str(next(Path(folder).glob(name + ".wav")))) as w:
        rate, n = w.getframerate(), w.getnframes()
        a = np.frombuffer(w.readframes(n), "<i2").reshape(n, -1).astype(float).mean(1) / 32768
    a = np.concatenate([a, np.zeros(-n % 4800)])
    spectrum = np.fft.rfft(a)
    out = round(len(a) * RATE / rate)
    keep = min(len(spectrum), out // 2 + 1)
    f = np.arange(keep) / (len(a) / rate)
    # The converter holds each value for a quarter of a sample and in between lies the
    # mean of two: what that takes off the top is added beforehand.
    lift = np.minimum(1 / np.maximum(.35, np.cos(math.pi * f / RATE / 2) * np.sinc(f / RATE / 2)), 2)
    top = np.clip((RATE / 2 - f) / 350, 0, 1)
    return np.fft.irfft(spectrum[:keep] * lift * top, out) * out / len(a)


def without_rumble(a, low):
    """Nothing below `low` Hz, half an octave of slope: no speaker of the time gave it back."""
    s = np.fft.rfft(a)
    f = np.arange(len(s)) * RATE / len(a)
    return np.fft.irfft(s * np.clip(np.log2(np.maximum(f, 1) / low) * 2 + 1, 0, 1), len(a))


def muffled(a, high):
    """12 dB an octave less above `high` Hz"""
    s = np.fft.rfft(a)
    return np.fft.irfft(s / (1 + (np.arange(len(s)) * RATE / len(a) / high) ** 2), len(a))


def halved(a):
    """A loop with half the samples; between them the mixer puts the mean."""
    s = np.fft.rfft(a)[:len(a) // 4 + 1]
    f = np.arange(len(s)) * RATE / len(a)
    return np.fft.irfft(s / np.maximum(np.sinc(f / RATE * 2) ** 2, .5) * np.clip((RATE / 4 - f) / 150, 0, 1), len(a) // 2) / 2


def rms(a):
    return math.sqrt((a ** 2).mean())


def even(a, drive):
    """Louder at the same peak: the loudest parts are bent."""
    a = np.tanh(a / np.abs(a).max() * drive)
    return a / np.abs(a).max()


def fade(a, start, end):
    a = a.copy()
    n, m = round(start * RATE), round(end * RATE)
    if n:
        a[:n] *= np.sin(np.linspace(0, math.pi / 2, n)) ** 2
    if m:
        a[-m:] *= np.cos(np.linspace(0, math.pi / 2, m)) ** 2
    return a


def ring(a, n, start=0., over=.5):
    """n samples of a that go round without a seam."""
    k, m = round(start * RATE), round(over * RATE)
    a = np.resize(a, max(len(a), k + n + m)) if len(a) < k + n + m else a
    part = a[k:k + n + m].copy()
    t = np.linspace(0, math.pi / 2, m)
    part[:m] = part[:m] * np.sin(t) + part[n:] * np.cos(t)
    return part[:n]


def blend(*parts):
    """Sum of (samples, level in dB), each brought to the same loudness before."""
    n = max(len(a) for a, _ in parts)
    out = np.zeros(n)
    for a, db in parts:
        out[:len(a)] += a / rms(a) * 10 ** (db / 20)
    return out


def loudest_at(a, ms=60):
    n = round(ms / 1000 * RATE)
    k = len(a) // n
    return (int(np.argmax((a[:k * n].reshape(k, n) ** 2).mean(1))) + .5) * n / RATE


def around(a, peak, length, tail):
    """The part of a in which its loudest place comes `peak` seconds after the start."""
    k = max(0, round((loudest_at(a) - peak) * RATE))
    a = a[k:k + round(length * RATE)]
    return fade(a, .05, tail)


def bank(folder, small, seats):
    """[(name, [samples], loop, rank)], samples within +-1"""
    def get(name):
        return load(folder, name)

    def chunks(seconds):
        return round(seconds * RATE / CHUNK / 2) * CHUNK * 2
    v, w = "SW01_Vehicles_", "SW01_Weapons_"
    out = []
    # The X-wing: its turbine, the tone of the four engines and their rumble
    turbine = get(v + "X-Wing_Turbine_Close_01_1")
    n = chunks(len(turbine) * (1 if small else 2) / RATE)
    turbine = np.interp(np.arange(n) * len(turbine) / (n if small else n / 2) % len(turbine), np.arange(len(turbine) + 1), np.append(turbine, turbine[0]))
    xwing = blend((turbine, 0), (ring(get(v + "X-Wing_Tone_Close_01_1"), n, 3), 0), (without_rumble(ring(get(v + "X-Wing_Load_Close_05_1"), n, 5), 70), -2))
    out.append(("XWING", [even(halved(xwing), 1.6)], 1, 0))
    # The TIE: the scream, and under it the ion engines
    scream = get(v + "TIE_Scream_Close_02_1")
    n = chunks(4.5) if small else len(scream) // CHUNK // 2 * CHUNK * 2
    tie = blend((ring(scream, n) if small else scream[:n], 0), (ring(get(v + "TIE_Tone_Close_02_1"), n), -6), (without_rumble(ring(get(v + "TIE_Load_Close_04_1"), n, 6), 70), -7))
    out.append(("TIE", [even(halved(tie), 1.6)], 1, 0))
    # The same from the pilots' seats: the game's rumble of the cabin, their instruments, and
    # from outside what the hull lets through
    if seats:
        for name, wav, engine, top in (("XSEAT", "SW01_Vehicles-X-Wing_Interior", xwing, 700), ("TSEAT", v + "TIE_Interior", tie, 1100)):   # Hz
            n = chunks(5)
            a = blend((without_rumble(ring(get(wav + ("_03_1" if engine is xwing else "_02_1")), n, 2), 100), 0),
                      (ring(get(wav + "_TelemetryLoop_01_1"), n), -11), (muffled(ring(engine, n), top), -3))
            out.append((name, [even(halved(a), 1.6)], 1, 0))
    # Its cannon
    shots = []
    for k in range(3 if small else 6):
        a = blend((without_rumble(get(w + "Cannons_L-s1_Laser_Close_VAR_06_%d" % (k + 1)), 80), 0),
                  (get(w + "Cannons_L-s1_Laser_Distant_VAR_04_%d" % (k + 1)), -1),
                  (get(w + "Cannons_L-s1_Random_Close_VAR_02_%d" % (k % 5 + 1)), -5),
                  (get(w + "Cannons_L-s1_HiFi_Close_VAR_02_%d" % (k + 1)), -5))
        shots.append(even(fade(a[:chunks(.8 if small else 1.2)], 0, .5), 1.8))
    out.append(("LASER", shots, 0, 3))
    # They tear past the camera
    tail = 1.0 if small else 1.7
    for name, rows in (("X-Wing_PassBys_VAR_03", (2, 14, 6)), ("TIE_PassBys_VAR_04", (1, 5, 7))):
        out.append((("XPASS", "TPASS")["TIE" in name], [even(around(get(v + "%s_%d" % (name, k)), PASS_PEAK, PASS_PEAK + tail, tail * .8), 1.5)
                                                        for k in rows[:2 if small else 3]], 0, 4))
    if not small:                       # the TIE swings to the side
        out.append(("DIVE", [even(fade(get(v + "TIE_DiveOneShot_VAR_07_%d" % k)[:chunks(2.4)], .08, 1.1), 1.4) for k in (3, 5)], 0, 1))
    # Rocks: big and small ones
    for name, rows, low in (("BIG", (8, 17, 11), 60), ("SMALL", (5, 14, 9), 90)):
        out.append((name, [even(around(without_rumble(get(v + "Shared_UX_CloudWhooshes_VAR_02_%d" % k), low), ROCK_PEAK, 1.1 if small else 1.5, .7), 1.8)
                           for k in rows[:2 if small else 3]], 0, 2))
    # A bolt flies past
    out.append(("ZING", [even(fade(get(w + "Projectiles_Cannon_PassBy_Close_VAR_01_%d" % k), .004, .08), 1.2) for k in (1, 16, 2, 14, 9)[:3 if small else 5]], 0, 1))
    # The astromech behind the pilot
    names = ("DX_Stunt_01_1", "ABOM_Hit_5", "ABOM_Stunt_2", "DX_Info_01_1", "ABOM_Stunt_8", "DX_Congratulate_01_1", "ABOM_LowHealth_2")
    out.append(("DROID", [even(fade(get(v + "X-Wing_R2_" + k)[:chunks(1.4)], .004, .06), 1.2) for k in names[:3 if small else 7]], 0, 2))
    return out


def codes():
    """Value of every code 0..255, which is a signed byte: finer near zero"""
    s = np.arange(256)
    s = np.where(s > 127, s - 256, s)
    return np.sign(s) * ((1 + BEND) ** (np.minimum(np.abs(s), 127) / 127) - 1) / BEND


def encoded(a, table=codes()):
    """The nearest code of each sample"""
    order = np.argsort(table)
    ladder = table[order]
    return order[np.searchsorted((ladder[1:] + ladder[:-1]) / 2, a)].astype(np.uint8)


def main(folder, out, small=False, seats=False):
    assert 2 * LOUDEST + sum(2 * LOUDEST * 10 ** (-STEP * b / 20) for b in BASE) <= 1
    data, rows, names = bytearray(), [], []
    for name, sounds, loop, rank in bank(folder, small, seats):
        names += [("SND_" + name, len(rows)), ("SND_" + name + "S", len(sounds))]
        for a in sounds:
            assert np.abs(a).max() <= 1.000001
            a = encoded(a)
            assert not loop or len(a) % (CHUNK // 2) == 0
            a = np.concatenate([a, np.zeros(-len(a) % (CHUNK >> loop), np.uint8)])
            first = len(data)
            data += a.tobytes()
            rows.append((first, first + len(a), len(a) * loop, (CHUNK >> loop << 16) + rank))
    curve = np.rint(codes() * 16383 * LOUDEST).astype(">i2").tobytes()       # half scale: two are added
    gains = np.rint(16384 * 10 ** (-STEP * np.arange(LEVELS) / 20)).astype(">i2").tobytes()
    sides = np.rint(16384 * np.array(SIDES)).astype(">i2").tobytes()
    head = len(curve) + len(gains) + len(sides) + 16 * len(rows)
    listed = np.array([(a + head, b + head, c, d) for a, b, c, d in rows], ">i4").tobytes()
    out = Path(out)
    (out / "sound.bin").write_bytes(curve + gains + sides + listed + bytes(data))
    lines = names + [("SND_CURVE", 0), ("SND_GAINS", len(curve)), ("SND_SIDES_AT", len(curve) + len(gains)), ("SND_LIST", head - 16 * len(rows)),
                     ("SND_LEVELS", LEVELS), ("SND_SIDES", len(SIDES)), ("SND_CHUNK", CHUNK), ("SND_BASE_X", BASE[0]), ("SND_BASE_T", BASE[1])]
    lines += [("SND_PASS_MS", round(PASS_PEAK * 1000)), ("SND_ROCK_MS", round(ROCK_PEAK * 1000))]
    if small:
        lines += [("SND_DIVE", 0), ("SND_DIVES", 0)]
    (out / "sound.i").write_text("; Written by tools/make_chase_sounds.py\n" + "".join("%-16sequ\t%d\n" % line for line in lines), newline="\n")
    print("sounds: %d, %.1f s, %d KB" % (len(rows), len(data) / RATE, len(data) >> 10))


if __name__ == "__main__":
    words = [w for w in sys.argv[1:] if w not in ("--hires", "--cockpits")]
    if len(words) != 2:
        raise SystemExit(__doc__)
    main(*words, "--hires" in sys.argv, "--cockpits" in sys.argv)
