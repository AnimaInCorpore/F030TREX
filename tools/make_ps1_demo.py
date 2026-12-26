#!/usr/bin/env python3
"""Tables of the PS1-faithful demo (TREX/ps1) from the original TREX.EXE.

  make_ps1_demo.py data TREX.EXE OUT.bin OUT.i     model, motion and colour tables
  make_ps1_demo.py dsp  PS1.LOD  OUT.bin OUT.i     DSP image for Dsp_ExecBoot

The executable is Sony's 1995 T-Rex demo (Demo One, SCES-00048), sha256
267f3d39...ee02.  Everything here is read out of it, nothing is tuned by eye;
the rules behind the tables are in OPTIMIZATION.md, section 1.5.
"""

import hashlib
import re
import struct
import sys

SHA = "267f3d39789683c34fd7de2fb9d1e5b6c5786416086f9997504fc0b53157ee02"
LOAD, HEADER = 0x80018000, 2048
MORPH, JAW, SINCOS = 0x800341A8, 0x80152948, 0x80153B98
KERNEL16, KERNEL12, KERNEL24 = 0x801527C8, 0x80152828, 0x80152858
GAIT = (0x80152B28, 0x80152B68, 0x80152BA8, 0x80152BE8)

# X/Y addresses fixed by ps1_dsp.asm
XPROJ, YTRI, MASK = 0x2A7C, 0x11FA, 0x07AA
HIGH, HIGH_FIRST = 0x4000, 0x2828      # X memory as program memory: from there on
NORMAL_SCALE = 126 / 128        # headroom for the byte packing of the normals
LIGHT_ROWS = ((-576, 2884, 2884), (-724, 1812, 3624), (795, -795, -3976))
LIGHT_GREEN = (2313, 2056, 2056)        # key light, two white lights (Q12)
LEVEL_ONE = 24.4                # shade level that shows a texel unchanged
SHADES = 44                     # levels of a tint; no view needs more than 41.01
TINTS = (1.1, 1.3, 1.5, 1.7)    # red over green of the four tints
FULL = 255 / 128                # the GPU's brightest: twice the texel
GAIT_FIRST, GAIT_LOOP = 14, 32  # the gait repeats every 32 steps from step 14
# Vertical blanks (PAL) each step stayed on screen, captured from the original
# program in an emulator; the last 17 repeat for ever.
PACE = ("111111111111111111111112111211122222222222221112222222222222"
        "111222222222222211122222222222221112222222222222111222222222"
        "222211122222222222221112222222222222111222222222222211122222"
        "222222222222222222222222111222222222222222222222222222221112"
        "222222222222111222222222222211122222222222221112222222222222"
        "11122222222222221112222222222")


def s24(v):
    v &= 0xFFFFFF
    return v - (1 << 24) if v >> 23 else v


class Exe:
    def __init__(self, path):
        self.d = open(path, "rb").read()
        if hashlib.sha256(self.d).hexdigest() != SHA:
            raise SystemExit("%s is not the 1995 TREX.EXE this tool was written for" % path)

    def get(self, fmt, address):
        return struct.unpack_from("<" + fmt, self.d, address - LOAD + HEADER)

    def model(self):
        top = LOAD + 12
        vt, vc, nt, nc, pt, pc, _ = self.get("7I", top)
        self.base = [self.get("3h", top + vt + 8 * i) for i in range(vc)]
        self.normals = [self.get("3h", top + nt + 8 * i) for i in range(nc)]
        self.prims = []
        a = top + pt
        for _ in range(pc):
            _, ilen, _, mode = self.get("4B", a)
            if mode == 0x34:            # textured, Gouraud
                u0, v0, cb, u1, v1, tp, u2, v2, _ = self.get("BBHBBHBBH", a + 4)
                n0, p0, n1, p1, n2, p2 = self.get("6H", a + 16)
                self.prims.append(((p0, p1, p2), (n0, n1, n2),
                                   (u0, u1, u2, v0, v1, v2), tp & 31, None))
            else:                       # one colour, Gouraud
                n0, p0, n1, p1, n2, p2 = self.get("6H", a + 8)
                self.prims.append(((p0, p1, p2), (n0, n1, n2),
                                   (0,) * 6, 10, self.get("3B", a + 4)))
            a += 4 + ilen * 4
        a = MORPH
        count, = self.get("I", a)
        a += 4
        self.targets = []
        for _ in range(count):
            _, first, n = self.get("3I", a)
            a += 12
            self.targets.append((first, [self.get("3h", a + 8 * i) for i in range(n)]))
            a += 8 * n


def pack_xyz(v):
    x, y, z = v
    return ((x & 0xFFFF) << 8) | (y >> 8 & 255), ((z & 0xFFFF) << 8) | (y & 255)


def pack_normal(n):
    """Three bytes read as one word shifted by 0, 8 and 16 bits: the lower
    bytes of a word count as fraction, so each byte makes up for those."""
    x, y, z = (c / 4096 * NORMAL_SCALE for c in n)
    clip = lambda v: max(-128, min(127, round(v)))
    bz = clip(z * 128) & 255
    by = clip((y - bz / 32768) * 128) & 255
    bx = clip((x - (by * 256 + bz) / 8388608) * 128) & 255
    return bx << 16 | by << 8 | bz


def normal_order(prims, count):
    """Normals sorted by the vertex that uses them (each has just one): then a
    normal's place is never far from 2.6 * its vertex number."""
    owner = {}
    for corners, normals, *_ in prims:
        for v, n in zip(corners, normals):
            assert owner.setdefault(n, v) == v
    order = sorted(range(count), key=lambda n: (owner.get(n, 1 << 20), n))
    return order, {n: i for i, n in enumerate(order)}


def triangle(prim, place, hole):
    """Three Y words: per corner the vertex' X address and, << 16, how far its
    normal lies behind 0.65 * that address.  Bit 23 of the last one: the
    triangle may hold see-through texels."""
    words = []
    for v, n in zip(prim[0], prim[1]):
        a = XPROJ + 4 * v
        k = round(.65 * 8388608)
        for d in range(128):            # the DSP's own sum decides
            if (a * k * 2 + (d << 16 | a) * 128 * 2 >> 24) - 7070 == place[n]:
                break
        else:
            raise SystemExit("normal %d is out of its corner's reach" % n)
        words.append(d << 16 | a)
    words[2] |= hole << 23
    return words


def coverage():
    """Masks of a 24-pixel word, bit 23 on the left: 48 times the pixels from
    a column on, 49 times those before one; X and Y halves."""
    ones = 0xFFFFFF
    start = [ones >> i if i < 24 else 0 for i in range(48)]
    start2 = [ones if i < 24 else ones >> i - 24 for i in range(48)]
    end = [ones & ~(ones >> i) if i < 24 else ones for i in range(49)]
    end2 = [ones & ~(ones >> i - 24) if i > 24 else 0 for i in range(49)]
    return start + end2, start2 + end


def script_events():
    """The auto-play part of sub_80127368 as (step, channel, value) changes."""
    c, out = [0] * 13, []
    for n in range(0x112):
        was = c[:]
        if 0 < n < 0x89: c[8] = 400
        if n == 0x8A: c[8] = 0
        if 0x92 <= n < 0xB4: c[11] = 4096
        if n == 0xB5: c[11] = 0
        if 0xB5 <= n < 0xCD: c[12] = 4096
        if n == 0xCE: c[12] = 0
        if 0xD0 <= n < 0xE7: c[10] = 4096
        if n == 0xE8: c[9] = 0          # sic: channel 10 stays on
        if 0xEE <= n < 0x109: c[8] = -400
        if n == 0xFB: c[8] = 0
        if 0xFD <= n < 0x110: c[4], c[6] = -16, -100
        if n == 0x111: c[4] = c[6] = 0
        out += [(n, i, c[i]) for i in range(13) if c[i] != was[i]]
    return out


def gait_weights(tables, kernel):
    """Weights of the four gait targets for steps 0..45 (then 14..45 again)."""
    n, hist, ctl, out = 16, [[0] * 16 for _ in range(4)], [0] * 4, []
    for f in range(GAIT_FIRST + 2 * GAIT_LOOP):
        row = []
        for i in range(4):
            hist[i][f % n] = ctl[i]
            row.append(sum(kernel[t] * hist[i][(f - t) % n] for t in range(n)) >> 12)
        g = (f * 32 >> 6) % 16
        ctl = [tables[i][g] * (4096 if i < 2 else 6000) for i in range(4)]
        out.append(row)
    assert out[GAIT_FIRST:GAIT_FIRST + GAIT_LOOP] == out[GAIT_FIRST + GAIT_LOOP:]
    return out[:GAIT_FIRST + GAIT_LOOP]


def light_factors():
    """Q8 factors of the world light rows for the DSP's 1.23 light vectors."""
    return [round(256 * .5 * LIGHT_GREEN[i] / 4096 / NORMAL_SCALE * 8388608 / 4096)
            for i in (1, 2, 0)]


def shade(bank, ratio=None):
    """Factor of a texel's channel in a bank: tint * SHADES + level."""
    level = bank % SHADES / LEVEL_ONE
    return min(FULL, level * (TINTS[bank // SHADES] if ratio is None else ratio))


def ramps():
    """Screen bits of a 5-bit channel: red per bank, green and blue per level."""
    red, green, blue = [], [], []
    for b in range(4 * SHADES):
        red += [min(31, int(c * shade(b))) << 11 for c in range(32)]
    for b in range(SHADES):
        g = shade(b, 1)
        green += [max(0, min(63, int(2 * c * g - .5))) << 5 for c in range(32)]
        blue += [min(31, int(c * g)) for c in range(32)]
    return red + green + blue


def flat_colour(rgb):
    out = []
    for b in range(4 * SHADES):
        g = shade(b, 1)
        out.append(min(31, int(rgb[0] / 8 * shade(b))) << 11
                   | max(0, min(63, int(rgb[1] / 4 * g - .5))) << 5
                   | min(31, int(rgb[2] / 8 * g)))
    return out


class Blob:
    def __init__(self):
        self.b, self.eq = bytearray(), []

    def add(self, name, fmt, values):
        while len(self.b) & 3:
            self.b.append(0)
        self.eq.append((name, len(self.b)))
        mask = {"L": 0xFFFFFFFF, "H": 0xFFFF, "B": 0xFF}[fmt]
        assert all(-mask // 2 - 1 <= v <= mask for v in values), name
        self.b += struct.pack(">%d%s" % (len(values), fmt), *[v & mask for v in values])

    def write(self, binary, include, extra=()):
        open(binary, "wb").write(self.b)
        with open(include, "w", newline="\n") as f:
            f.write("; Written by tools/make_ps1_demo.py\n")
            for name, value in list(self.eq) + list(extra):
                f.write("%-16sequ\t%d\n" % (name, value))


def data(exe_path, binary, include):
    e = Exe(exe_path)
    e.model()
    assert (len(e.base), len(e.normals), len(e.prims)) == (1376, 3610, 2724)
    o = Blob()
    o.add("PD_INV", "L", [0] + [min(0x7FFFFF, round((1 << 23) / n)) for n in range(1, 256)])
    o.add("PD_GRAD", "L", [0] + [max(0, min(0x7FFFFF, (1 << 22) // d - 1)) for d in range(1, 1025)])
    o.add("PD_UV", "L", [w for p in e.prims for w in
                         (p[2][0] << 16 | p[2][1] << 8 | p[2][2],
                          p[2][3] << 16 | p[2][4] << 8 | p[2][5])])
    order, place = normal_order(e.prims, len(e.normals))
    hole = [p[3] == 10 and not p[4] and e.see_through(p) for p in e.prims]
    o.add("PD_TRI", "L", [w for p, h in zip(e.prims, hole) for w in triangle(p, place, h)])
    o.add("PD_NORMAL", "L", [pack_normal(e.normals[n]) for n in order])
    for name, words in zip(("PD_COVERX", "PD_COVERY"), coverage()):
        o.add(name, "L", words)
    o.add("PD_BASE", "H", [c for v in e.base for c in v])
    for i, (first, v) in enumerate(e.targets):
        if i < 4:
            assert first == 0 and len(v) == len(e.base)
            o.add("PD_GAIT%d" % i, "H", [c for x in v for c in x])
        else:
            o.add("PD_TARGET%d" % i, "L", [w for x in v for w in pack_xyz(x)])
    o.add("PD_WEIGHTS", "H", [w for r in gait_weights([e.get("16i", a) for a in GAIT],
                                                      e.get("16i", KERNEL16)) for w in r])
    o.add("PD_KERNEL24", "H", e.get("24i", KERNEL24))
    o.add("PD_KERNEL12", "H", e.get("12i", KERNEL12))
    o.add("PD_JAW", "H", e.get("120i", JAW))
    o.add("PD_SINCOS", "H", e.get("8192h", SINCOS))
    ev = script_events()
    o.add("PD_SCRIPT", "H", [w for x in ev for w in x] + [-1])
    o.add("PD_PACE", "B", [int(c) for c in PACE])
    o.add("PD_LIGHTS", "H", [c for i in (1, 2, 0) for c in LIGHT_ROWS[i]])
    o.add("PD_LFACTOR", "L", light_factors())
    o.add("PD_RAMPS", "H", ramps())
    colours = sorted({p[4] for p in e.prims if p[4]}, reverse=True)
    assert len(colours) == 2
    o.add("PD_FLAT", "H", flat_colour(colours[0]) + flat_colour(colours[1]))
    # page number | 8: may hold transparent texels | 16, 32: one of the colours
    pages = (10, 12, 14, 26, 28, 30)
    kind = []
    for p, h in zip(e.prims, hole):
        k = pages.index(p[3]) | h << 3
        if p[4]:
            k |= 16 << colours.index(p[4])
        kind.append(k)
    o.add("PD_KIND", "B", kind)
    o.write(binary, include,
            [("PD_T%d_FIRST" % i, t[0]) for i, t in enumerate(e.targets) if i > 3]
            + [("PD_T%d_COUNT" % i, len(t[1])) for i, t in enumerate(e.targets) if i > 3]
            + [("PD_POSES", GAIT_FIRST + GAIT_LOOP), ("PD_POSE_FIRST", GAIT_FIRST),
               ("PD_POSE_LOOP", GAIT_LOOP), ("PD_PACES", len(PACE))])
    print("%s: %d bytes, %d see-through triangles" % (binary, len(o.b), sum(k >> 3 & 1 for k in kind)))


def see_through(self, prim):
    """True when index 0, the only transparent colour, lies inside the UVs."""
    if not hasattr(self, "page10"):
        t = open("TREX/textures/trex_texture_page_10.tim", "rb").read()
        self.page10 = t[544:]
        assert struct.unpack_from("<H", t, 20)[0] == 0
    u, v = prim[2][:3], prim[2][3:]
    return any(self.page10[y * 256 + x] == 0 for y in range(min(v), max(v) + 1)
               for x in range(min(u), max(u) + 1))


Exe.see_through = see_through


def dsp(lod, binary, include, room=MASK, high_end=None):
    mem = {"P": {}, "X": {}, "Y": {}}
    space = None
    for line in open(lod):
        m = re.match(r"_DATA ([PXY]) ([0-9A-Fa-f]+)", line)
        if m:
            space, a = m.group(1), int(m.group(2), 16)
        elif line.startswith("_"):
            space = None
        elif space:
            for w in line.split():
                mem[space][a] = int(w, 16)
                a += 1
    high = {a - HIGH: w for a, w in mem["P"].items() if a >= HIGH}  # P as X memory
    top = max(a for a in mem["P"] if a < HIGH)
    assert not mem["Y"] and 0x200 <= top
    if top >= int(str(room), 0):
        raise SystemExit("%s: the program ends at P:$%x, the mask begins at $%x" % (lod, top, int(str(room), 0)))
    p = [mem["P"].get(i, 0) for i in range(max(top + 1, 0x200))]
    o = Blob()
    o.add("DI_BOOT", "B", [b for w in p[:0x200] for b in (w >> 16, w >> 8 & 255, w & 255)])
    o.add("DI_REST", "L", p[0x200:])
    x0, x1 = min(mem["X"]), max(mem["X"])
    o.add("DI_X", "L", [mem["X"].get(i, 0) for i in range(x0, x1 + 1)])
    names = [("DI_REST_COUNT", len(p) - 0x200), ("DI_X_FIRST", x0),
             ("DI_X_COUNT", x1 - x0 + 1)]
    if high:
        h0, h1 = min(high), max(high)
        end = int(high_end, 0) if high_end else XPROJ
        assert HIGH_FIRST <= h0 and h1 < end
        o.add("DI_HIGH", "L", [high.get(i, 0) for i in range(h0, h1 + 1)])
        names += [("DI_HIGH_FIRST", h0), ("DI_HIGH_COUNT", h1 - h0 + 1)]
        print("%s: and X:$%x to $%x of $%x" % (binary, h0, h1, end - 1))
    o.write(binary, include, names)
    print("%s: program ends at P:$%x of $%x" % (binary, top, int(str(room), 0) - 1))


if __name__ == "__main__":
    if len(sys.argv) not in (5, 6, 7) or sys.argv[1] not in ("data", "dsp"):
        raise SystemExit(__doc__)
    {"data": data, "dsp": dsp}[sys.argv[1]](*sys.argv[2:])
