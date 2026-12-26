#!/usr/bin/env python3
"""Tables of the PS1-faithful manta demo (TREX/ps1/manta.s) from the original disc.

  make_manta_demo.py DISC.img OUT_DIR

DISC.img is an image of Sony's Demo One (1995) with 2352-byte sectors.  Everything
is read out of its MANTA.EXE, sha256 809455bb...420f, nothing is tuned by eye; the
rules behind the tables are in OPTIMIZATION.md, section 1.5b.  Writes

  scene.bin, scene.i   tables and sizes for ps1_demo.s
  model.inc            sizes and addresses for ps1_dsp.asm
  MANTA.SND            the disc's second audio track, which the program plays
"""

import hashlib
import struct
import sys
from pathlib import Path

import numpy as np

from make_ps1_demo import Blob, FULL, coverage  # noqa: F401  (FULL: the GPU's brightest)

SHA = "809455bbe44c7ee9395b467e264696baec29d66074c7ae0e5aabfcb988ef420f"
LOAD, HEADER = 0x80018000, 2048
TMD_MANTA, TMD_FISH = 0x80018000, 0x800538E0
MORPH_MANTA, MORPH_FISH = 0x8001DAE0, 0x800596D0
TIM_BACK, TIM_BELLY, TIM_FISH, TIM_SCHOOL = 0x80025C40, 0x80032B60, 0x800554B0, 0x8003FA80
SCHOOL_STEP = 0x6A20                    # from one of its three textures to the next
CLUT_BACK, CLUT_BELLY = 481 << 6, 482 << 6
KERNEL64, KERNEL16 = 0x80083FD8, 0x80083CB8
SWIM = (0x80083938, 0x800839B8, 0x80083A38, 0x80083BB8, 0x80083B38)  # channels 0 1 2 7 3
WAYS, ANGLES, PICTURES = 0x800841D8, 0x80084218, 0x800840D8
SINCOS, SINE, CATAN, ROOTS = 0x80085720, 0x80089720, 0x8008508C, 0x80085414
FISH = 200
LEVELS, BANDS = 16, 15                  # palettes of the school: haze, rows of water
TOP, BOTTOM = (0, 0x50, 0xF0), (0, 0x14, 0x64)
WIDTH, HEIGHT = 256, 240
AUDIO = 94949, 101001                   # sectors of the track, without its pause
RESTART = 4000 / 49.76                  # seconds: the program counts 4000 blanks
RATE = 25175000 / 512 / 4               # Falcon DMA sound, four frames a sample
DITHER = np.array([[-4, 0, -3, 1], [2, -2, 3, -1], [-3, 1, -4, 0], [3, -1, 2, -2]])


class Disc:
    def __init__(self, path):
        self.f = open(path, "rb")
        if self.f.read(12) != b"\0" + b"\xff" * 10 + b"\0":
            raise SystemExit("%s has no raw sectors" % path)

    def raw(self, n, count=1):
        self.f.seek(n * 2352)
        return self.f.read(count * 2352)

    def read(self, n, size):
        return b"".join(self.raw(n + i)[24:2072] for i in range((size + 2047) // 2048))[:size]

    def file(self, name):
        root = self.read(16, 2048)[156:]
        lba, = struct.unpack_from("<I", root, 2)
        size, = struct.unpack_from("<I", root, 10)
        todo = [(lba, size)]
        while todo:
            lba, size = todo.pop()
            d, i = self.read(lba, (size + 2047) // 2048 * 2048), 0
            while i < len(d):
                if not d[i]:
                    i = (i // 2048 + 1) * 2048
                    continue
                at, = struct.unpack_from("<I", d, i + 2)
                n, = struct.unpack_from("<I", d, i + 10)
                title = d[i + 33:i + 33 + d[i + 32]]
                if d[i + 25] & 2:
                    if title not in (b"\0", b"\1"):
                        todo.append((at, n))
                elif title.split(b";")[0] == name:
                    return self.read(at, n)
                i += d[i]
        raise SystemExit("no %s on the disc" % name.decode())


class Exe:
    def __init__(self, d):
        self.d = d
        if hashlib.sha256(d).hexdigest() != SHA:
            raise SystemExit("this is not the 1995 MANTA.EXE the tool was written for")

    def get(self, fmt, address):
        return struct.unpack_from("<" + fmt, self.d, address - LOAD + HEADER)

    def model(self, a):
        a += 12
        vt, vc, _, _, pt, pc, _ = self.get("7I", a)
        base = np.array(self.get("%dh" % (vc * 4), a + vt)).reshape(-1, 4)[:, :3]
        prims = []
        for i in range(pc):
            p = a + pt + 28 * i
            _, _, _, mode = self.get("4B", p)
            assert mode == 0x34         # textured, Gouraud
            u0, v0, clut, u1, v1, _, u2, v2, _ = self.get("BBHBBHBBH", p + 4)
            _, p0, _, p1, _, p2 = self.get("6H", p + 16)
            prims.append(((p0, p1, p2), (u0, u1, u2, v0, v1, v2), clut))
        return base, prims

    def morphs(self, a, count):
        out = []
        a += 4
        for _ in range(count):
            _, first, n = self.get("3I", a)
            out.append((first, np.array(self.get("%dh" % (n * 4), a + 12)).reshape(-1, 4)[:, :3]))
            a += 12 + 8 * n
        return out

    def tim(self, a, width, height):
        pal = np.array(self.get("256H", a + 20))
        at = a - LOAD + HEADER + 544
        return pal, np.frombuffer(self.d, np.uint8, width * height, at).reshape(height, width)


def quotient(a, b):
    q = abs(a) // abs(b)
    return -q if (a < 0) != (b < 0) else q


def screen(value):
    """Screen word of colours whose channels are 0..31, fractions as well."""
    v = np.asarray(value, float)
    r = np.clip(np.floor(v[..., 0] + .5), 0, 31).astype(int)
    g = np.clip(np.floor(2 * v[..., 1] + .5), 0, 63).astype(int)
    b = np.clip(np.floor(v[..., 2] + .5), 0, 31).astype(int)
    return r << 11 | g << 5 | b


def dithered(value):
    """What the GPU makes of 8-bit values, on average over its 4 x 4 pattern."""
    v = np.asarray(value)[..., None]
    return np.minimum(np.maximum(v + DITHER.ravel(), 0) >> 3, 31).mean(-1)


def haze(pal, f):
    """The program's fish palettes: f of 4096 of the colour, water for the rest."""
    c = [pal >> k & 31 for k in (0, 5, 10)]
    water = 0, (0x1000 - f) * 0x3C, quotient((0x1000 - f) * 0x244, 3)
    return np.stack([(v * 8 * f + w) >> 15 & 31 for v, w in zip(c, water)], -1)


def water():
    """Its Gouraud rectangle, exact channel values per row (8 bits)."""
    t = np.arange(HEIGHT)[:, None] / HEIGHT
    return np.array(TOP) * (1 - t) + np.array(BOTTOM) * t


def water_pixels():
    """Four screen words a row.  The original dithers to 15 bits at 640 columns;
    here the same pattern has the Falcon's six bits of green."""
    v, d = water()[:, None, :], (DITHER[np.arange(HEIGHT) & 3] + .5)[..., None] / 8
    steps = np.array([8, 4, 8])
    q = np.floor(v / steps + d).clip(0, [31, 63, 31]).astype(int)
    return q[..., 0] << 11 | q[..., 1] << 5 | q[..., 2]


def spread(picture, clear):
    """Give the see-through texels beside others those others' colour, so that a
    span whose steps are rounded never shows a hole."""
    out, known = picture.copy(), ~clear[picture]
    for _ in range(2):
        was = known.copy()
        for dy, dx in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            src, ok = np.roll(out, (dy, dx), (0, 1)), np.roll(was, (dy, dx), (0, 1))
            if dx:
                ok[:, 0 if dx > 0 else -1] = False
            else:
                ok[0 if dy > 0 else -1] = False
            take = ok & ~known
            out[take] = src[take]
            known |= take
    return out


def resampled(x):
    """From the disc's 44,100 samples a second to RATE: a windowed sinc, down 70 dB outside the band"""
    ratio, half = 44100 / RATE, 48          # zero crossings to each side
    reach = int(half * ratio) + 1
    x = np.concatenate((np.zeros(reach), x, np.zeros(reach + 1)))
    out = np.empty(int((len(x) - 2 * reach - 1) / ratio))
    k = np.arange(-reach, reach + 1)
    for i in range(0, len(out), 8192):
        t = np.arange(i, min(i + 8192, len(out))) * ratio
        at = np.floor(t).astype(int)
        d = (k - (t - at)[:, None]) / ratio
        w = np.sinc(.94 * d) * .94 / ratio * np.where(np.abs(d) < half, np.cos(np.pi * d / (2 * half)) ** 2, 0)
        out[i:i + len(t)] = (x[at[:, None] + reach + k] * w).sum(1)
    return out


def music(disc, out):
    a = np.frombuffer(disc.raw(AUDIO[0], AUDIO[1] - AUDIO[0]), "<i2").reshape(-1, 2)
    a = a.astype(float).mean(1)
    a = resampled(a)
    end = int(round(RESTART * RATE / 32)) * 32
    n = int(.03 * RATE)
    a = a[:end]
    a[end - n:] *= np.linspace(1, 0, n)
    rng = np.random.default_rng(1)
    a = np.clip(np.rint(a / 2 + rng.random(end) - rng.random(end)), -16383, 16383).astype(">i2")
    out.write_bytes(struct.pack(">4sIII", b"PS1M", 16, 16 + end * 2, 0) + a.tobytes())
    print("%s: %.1f s" % (out, end / RATE))


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    disc, out = Disc(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    e = Exe(disc.file(b"MANTA.EXE"))
    manta, manta_prims = e.model(TMD_MANTA)
    fish, fish_prims = e.model(TMD_FISH)
    manta_keys = e.morphs(MORPH_MANTA, 3)       # the others never get a weight
    fish_keys = e.morphs(MORPH_FISH, 2)
    n_vert = len(manta) + 3 * len(fish)
    n_tri = len(manta_prims) + 3 * len(fish_prims)

    # ---- The DSP's memory ----------------------------------------------------
    xnode = 0x0600 + 512
    xuv = xnode + n_tri + FISH + 2
    xproj = xuv + 2 * n_tri
    ytri = 0x07AA + HEIGHT * 11
    place, x, y = {}, [], []

    def put(space, start, name, words):
        words = [int(w) for w in np.ravel(words)]
        assert all(-(1 << 23) <= w < 1 << 24 for w in words), name
        place[name] = start + len(space)
        space += words

    xfirst, yfirst = xproj + 4 * n_vert, ytri + 3 * n_tri
    put(x, xfirst, "XWORK", np.concatenate((manta, fish)) * 256)
    put(x, xfirst, "XSINE", e.get("1024h", SINE))
    put(x, xfirst, "XPICTURE", e.get("256B", PICTURES))
    put(x, xfirst, "XANGLE", e.get("65B", ANGLES) + (0,) * 63)      # 127: of (0, 0)
    ways = np.array(e.get("16i", WAYS)).reshape(8, 2)
    # The kick of a random number r is a way of r & 7, (r >> 3) % 6 times: r % 48
    put(x, xfirst, "XKICK", [k * ways[j] for k in range(6) for j in range(8)])
    put(x, xfirst, "XWAY", ways * 16)
    put(x, xfirst, "XROOT", e.get("192h", ROOTS))
    put(x, xfirst, "XCATAN", e.get("12i", CATAN))

    # Morphs: the vertices any key reaches, then the keys' offsets << 10
    def reached(keys):
        first = min(k[0] for k in keys)
        return first, max(k[0] + len(k[1]) for k in keys) - first

    # A fish: place, velocity, direction, picture counter, angle shown
    x32, state = 0, []
    for _ in range(FISH):
        x32 = (x32 * 1103515245 + 12345) & 0xFFFFFFFF
        r = x32 >> 16 & 0x7FFF
        state += [7000, 0, 0, ((r >> 9 & 3) - 1) * 2, ((r >> 11 & 2) - 1) * 2,
                  ((r >> 13 & 3) - 1) * 2, 0, 0, 0]
    put(y, yfirst, "YSTATE", state)
    sizes = {}
    for name, model, keys in (("MANTA", manta, manta_keys), ("FISH", fish, fish_keys)):
        first, n = reached(keys)
        sizes[name + "_FROM"], sizes[name + "_MOVED"] = first, n
        put(y, yfirst, "YB" + name, model[first:first + n] * 256)
        for i, (at, d) in enumerate(keys):
            sizes["%s_KEY%d" % (name, i)], sizes["%s_LEN%d" % (name, i)] = at, len(d)
            put(y, yfirst, "YK%s%d" % (name, i), d * 1024)

    # The school's pictures: the runs of a row that show something, each as
    # end * 8, first * 8 and first << 8 (its U); 0 ends the row
    school = [e.tim(TIM_SCHOOL + SCHOOL_STEP * i, 256, 104) for i in range(3)]
    yruns = yfirst + len(y)
    lines, known, runs = [], {(): yruns}, [0]
    for pal, pic in school:
        solid = pal[pic] != 0
        for k in range(16):
            for row in range(26):
                r = solid[(k >> 2) * 26 + row, (k & 3) * 64:(k & 3) * 64 + 64]
                edge = np.flatnonzero(np.diff(np.r_[0, r.astype(int), 0])).reshape(-1, 2)
                key = tuple(map(tuple, edge.tolist()))
                if key not in known:
                    known[key] = yruns + len(runs)
                    runs += [w for a, b in key for w in (b * 8, a * 8, a << 8)] + [0]
                lines.append(known[key])
    put(x, xfirst, "XROWS", lines)
    put(y, yfirst, "YRUNS", runs)
    xrecord = xfirst + len(x)
    xhigh = xrecord + 8 * FISH
    print("DSP: X tables $%x to $%x, code from X:$%x; Y tables $%x to $%x" % (
        xfirst, xrecord - 1, xhigh, yfirst, yfirst + len(y) - 1))
    assert yfirst + len(y) <= 0x4000 and xhigh < 0x3A00

    # ---- The 68030's tables --------------------------------------------------
    o = Blob()
    o.add("PD_INV", "L", [0] + [min(0x7FFFFF, round((1 << 23) / n)) for n in range(1, 256)])
    o.add("PD_GRAD", "L", [0] + [max(0, min(0x7FFFFF, (1 << 22) // d - 1)) for d in range(1, 1025)])
    prims = [(p, uv, 0 if clut == CLUT_BACK else 1) for p, uv, clut in manta_prims]
    for i in range(3):
        at = len(manta) + i * len(fish)
        prims += [(tuple(v + at for v in p), uv[:3] + tuple(v - 128 for v in uv[3:]), 2)
                  for p, uv, _ in fish_prims]
    o.add("PD_UV", "L", [w for _, uv, _ in prims for w in
                         (uv[0] << 16 | uv[1] << 8 | uv[2], uv[3] << 16 | uv[4] << 8 | uv[5])])
    o.add("PD_TRI", "L", [xproj + 4 * v for p, _, _ in prims for v in p])
    for name, words in zip(("PD_COVERX", "PD_COVERY"), coverage()):
        o.add(name, "L", words)
    o.add("PD_DSPX", "L", [w & 0xFFFFFF for w in x])
    o.add("PD_DSPY", "L", [w & 0xFFFFFF for w in y])
    o.add("PD_KERNEL64", "H", e.get("64i", KERNEL64))
    o.add("PD_KERNEL16", "H", e.get("16i", KERNEL16))
    for c, a in zip((0, 1, 2, 7, 3), SWIM):
        o.add("PD_SWIM%d" % c, "H", e.get("32i", a))
    o.add("PD_SINCOS", "H", e.get("8192h", SINCOS))

    # The manta's two palettes follow its depth: their colours, a byte a channel
    big = [e.tim(a, 256, 205) for a in (TIM_BACK, TIM_BELLY)]
    o.add("PD_COLOURS", "B", [(p >> 5 * c & 31) * 6 + 2 * c     # places in manta_ramps
                              for pal, _ in big for p in pal for c in range(3)])
    pal, small = e.tim(TIM_FISH, 128, 128)
    o.add("PD_NEAR", "H", screen(dithered(haze(pal, 0x514) * 8)))       # 128 leaves them as they are
    row = water()
    o.add("PD_WATER", "H", water_pixels().ravel())
    # The school: a palette per pose and depth; what is half see-through there
    # gets mixed with the water of its rows, BANDS of them, when the demo starts
    shades, mixed = [], []
    for pal, _ in school:
        for level in range(LEVELS):
            shades.append(screen(dithered(haze(pal, 1600 - 100 * level) * 0x78 >> 4)))
        half = np.flatnonzero(pal & 0x8000)
        mixed.append([len(half) - 1] + half.tolist() + [0] * (255 - len(half)))
    o.add("PD_SHADES", "H", np.concatenate(shades))
    o.add("PD_MIXED", "B", np.concatenate(mixed))
    o.add("PD_BANDS", "H", screen(row.reshape(BANDS, -1, 3).mean(1) / 8 - .5))

    # Textures, each 256 columns wide
    texels = [t for _, t in big]
    texels.append(np.concatenate((small, np.zeros_like(small)), 1))
    for pal, pic in school:
        cells = [spread(pic[r * 26:r * 26 + 26, c * 64:c * 64 + 64], pal == 0)
                 for r in range(4) for c in range(4)]
        texels.append(np.block([[cells[r * 4 + c] for c in range(4)] for r in range(4)]))
    at = np.cumsum([0] + [t.size for t in texels]).tolist()
    o.add("PD_KIND", "B", [k for _, _, k in prims])
    o.add("PD_TEXELS", "B", np.concatenate([t.ravel() for t in texels]))
    extra = [
        ("LV_MANTA", 1), ("WIDTH", WIDTH), ("HEIGHT", HEIGHT), ("LIVE", 1), ("SETS", 1),
        ("SHAPES", 0), ("FILLED", 0), ("BLACK", 0), ("POINTS", 0), ("SHADOWS", 0),
        ("LEVELS", 0), ("DIRECT", 0), ("SMALL", 1), ("CELL_LONGS", 1), ("CELL_ROWS", HEIGHT // 4),
        ("STREAM_KB", 96), ("SAMPLES", 0), ("STEP_TIME", 2058), ("OBJECTS", 0),
        ("VERTICES", n_vert), ("TRIANGLES", n_tri), ("SPRITES", 3 * LEVELS * BANDS),
        ("SCHOOL_LEVELS", LEVELS), ("SCHOOL_BANDS", BANDS),
        ("DSP_XUV", xuv), ("DSP_XPROJ", xproj), ("DSP_YTRI", ytri),
        ("DSP_XTABLES", xfirst), ("DSP_XTABLES_N", len(x)),
        ("DSP_YTABLES", yfirst), ("DSP_YTABLES_N", len(y)), ("DSP_XRECORD", xrecord),
    ] + [("TEXTURE%d" % i, a) for i, a in enumerate(at[:-1])]
    o.write(out / "scene.bin", out / "scene.i", extra)
    print("%s: %d bytes, %d vertices, %d triangles, %d words for the runs of %d rows" % (
        out / "scene.bin", len(o.b), n_vert, n_tri, len(runs), len(known)))
    equates = [
        ("SCENE", 1), ("N_OBJ", 1), ("N_VERT", n_vert), ("N_TRI", n_tri), ("SCREEN_W", WIDTH),
        ("SCREEN_H", HEIGHT), ("CENTRE_Y", HEIGHT // 2), ("LIVE", 1), ("DIRECT", 0), ("RING", 512),
        ("DEPTH", 1), ("SMALL", 1), ("N_FISH", FISH), ("N_MANTA", len(manta)), ("N_NEAR", len(fish)),
        ("BANDS_Y", BANDS), ("XRECORD", xrecord), ("XHIGH", xhigh),
        ("V_LOW", x32 & 0xFFFFFF), ("V_HIGH", (x32 >> 24) + (x32 >> 23 & 1)),
    ] + sorted(place.items(), key=lambda p: p[1]) + list(sizes.items())
    (out / "model.inc").write_text(
        "; Written by tools/make_manta_demo.py\n" + "".join("%s\t\tequ\t%d\n" % q for q in equates))
    if not (out / "MANTA.SND").exists():
        music(disc, out / "MANTA.SND")


if __name__ == "__main__":
    main()
