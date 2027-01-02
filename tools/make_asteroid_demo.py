#!/usr/bin/env python3
"""Tables of the asteroid demo (make asteroids) and a model of its two programs.

  make_asteroid_demo.py data DIR [256|640]     DIR/torus_data.bin, torus_data.i, torus.inc
  make_asteroid_demo.py dsp LOD DIR            DIR/torus_dsp.bin, torus_dsp.i from the DSP's program
  make_asteroid_demo.py test DIR HATARI [OPTION...]         run DIR/check and DIR/bench,
                                           compare pictures and units with the model
  make_asteroid_demo.py png DIR TICK OUT.png   the model's picture

The X-wing of make xwing flies as tools/asteroids.py says; its film is one take in parts. The renderer is the
torus demo's pair stream for many objects (OPTIMIZATION.md 3.23f): a picture is a row of objects, farthest
first, each with a matrix of its own, drawn into a window of a larger page. With 640 columns
(make asteroids_hires) the page holds only what the window shows, and the sky is 1600 wide.
"""
import math
import multiprocessing
import os
import struct
import sys

if __package__:
    from . import asteroids, chase_sky, intro_picture, make_torus_demo as m, xwing
else:
    import asteroids
    import chase_sky
    import intro_picture
    import make_torus_demo as m
    import xwing

M24, frac, s24 = m.M24, m.frac, m.s24
H, ROWS = 240, 360                  # of the window, and of the sky it slides over
SHEETS = 3                          # of the four are the ship's
EVERY = 4                           # ticks from one record of the film to the next
ONE = 65536                         # a unit of the world
FILL = .42                          # lifts the ship's shade: from ahead it shows little else
MOST_OBJECTS = 26                   # in a picture: X:$420 to $5ff of the DSP
LOD_AT = (9000, 2600, 1000)              # sizes from which a rock has more faces
LOD_SLOW = (6, 5, 3)              # and how slowly it grows from the coarser body into its own: 127 << this
INV_WORDS = 1360                    # of the table of 1/width; behind it lie the mixtures and SAME

XHEADS, BUNCH, YHIGH = 0x200, 34, 0xC00         # as in asteroids_dsp.asm
PAGE = 640                          # pixels a row of a page
REACH = 65536//PAGE                 # rows that a pixel index covers
TWO_15THS = (1 << 24)//15 + 1       # two words a face from fifteen, rounded up


def display(width):
    """The window has 256 or 640 columns; the view is the same."""
    global Q_LEAST, W, SKY, FX, FY, KX, KY, SCALE_X, SCALE_Y, SHIFT_X, PIXELS_X, PIXELS_Y, MOST, INV_BITS, PAIR_ODD, PAIR_PAL, PAIR_BASE, PAIR_ROWS, PAIR_END, STREAM
    m.display(width, "xwing")
    W, SKY = width, width*5//2                  # columns of the window and of the sky
    FX, FY = m.NEAR*m.KX*2048, m.NEAR*m.KY*2048     # pixels of a unit at a distance of 1
    KX, KY = 4*frac(m.KX/8), frac(m.KY)
    SHIFT_X = 11 if width == 256 else 10        # SCALE_X has to fit 16 bits with a sign
    SCALE_X, SCALE_Y = round(FX*(1 << SHIFT_X)/32), round(FY*32)
    assert SCALE_X < 32768 and KX < 1 << 23
    PIXELS_X, PIXELS_Y = math.ceil(FX), math.ceil(FY)
    MOST, INV_BITS = m.MAX_COUNT, 3
    Q_LEAST = round(32768*m.ZOFF/asteroids.ROCK/asteroids.FAR)      # 1/32768: the smallest rock that is drawn
    STREAM = (64 if width == 256 else 80)*512 - 33  # units that fit into a buffer of asteroids.s before the flushing ones
    # Byte offsets in draw_pairs: the usual short spans, what is between them and the ends of both
    # loops do not meet in the 68030's 256-byte instruction cache.  With 640 columns asteroids.s
    # itself makes the table of where a span begins.
    PAIR_ODD, PAIR_PAL, PAIR_BASE, PAIR_ROWS, PAIR_END = (384, 640, 656, 672, 696) if width == 256 else (0, 0, 384, 400, 432)
    assert abs(W/2/FX - asteroids.TAN[0]) < .001 and abs(H/2/FY - asteroids.TAN[1]) < .001
    assert (SKY-W)/2/FX >= asteroids.PAN[0]-.001 and (ROWS-H)/2/FY >= asteroids.PAN[1]-.001


display(256)


class Mesh:
    def __init__(self, vertices, faces, shift, offsets=None):
        """shift: how much coarser than 1/1024 the depths are sorted, as a power of 2."""
        self.first, self.bunches = (m.first_bucket(), 16) if not shift else (int((m.ZOFF-.25)*1024) >> shift, 1)
        self.base = [[frac(c/1000) for c in v] for v in vertices]
        self.faces, self.shift, self.offsets = faces, shift, offsets or [0]*len(faces)

    def body(self, shape, coarse):
        """Its corners."""
        return self.base

    def normal(self, n, shape, light, coarse):
        """What the DSP multiplies with the light, and the light."""
        return self.faces[n][1], light


class Rock(Mesh):
    """Directions, and over them the heights of all forms: two a word, 12 bits each. The normals of a
    face, one for each form, are a word each, 8 bits for x, y and z."""
    def __init__(self, lod):
        corners, panels, *_ = asteroids.MESHES[lod]
        faces, self.parents = [], []
        for v, side, left, right, top, bottom, parent in panels:
            self.parents.append(parent or 0)
            (u, du), (w, dw) = tile(side % 3*asteroids.SIDE_U, asteroids.SIDE_U), tile(side//3*asteroids.SIDE_V, asteroids.SIDE_V)
            a, b, c, d = u + int(du*left), u + int(du*right), w + int(dw*top), w + int(dw*bottom)
            faces.append((v, (0, 0, 0), SHEETS, a, c, b-a, d-c, b))
        super().__init__([], faces, 4)
        self.directions = [[frac(c) for c in d] for d in corners]
        def packed(forms):
            high = [[int(2047*h) for h in form] for form in forms]
            return [[p << 12 | q for p, q in zip(high[i], high[i+1])] for i in (0, 2)]
        self.heights = packed(asteroids.HEIGHTS[lod])
        # With these heights and normals it is the body of the coarser mesh.
        self.same = packed(asteroids.SAME[lod]) if lod < len(asteroids.SAME) else None
        self.normals = [[sum((max(-128, min(127, math.floor(128*c))) & 255) << 16-8*k for k, c in enumerate(n)) for n in form]
                        for form in asteroids.NORMALS[lod]]
        self.coarser = None                 # the coarser mesh
        self.bodies = {}

    def body(self, shape, coarse):
        """COARSE: how much of the coarser body is in it, in 1/128."""
        if (shape, coarse) not in self.bodies:
            out, (fine, other) = [], blend(SHAPES[shape][:4], coarse)
            for d, *pairs in zip(self.directions, *self.heights, *(self.same if coarse else ())):
                s = sum(2*part*w for part, w in zip([p for pair in pairs for p in (pair, pair << 12 & M24)], fine+other)) >> 24
                out.append([2*s*c >> 24 for c in d])
            self.bodies[shape, coarse] = out
        return self.bodies[shape, coarse]

    def normal(self, n, shape, light, coarse):
        total, (fine, other) = 0, blend(SHAPES[shape][4:], coarse)
        words = [(form[n], w) for form, w in zip(self.normals, fine)]
        if coarse:
            words += [(form[self.parents[n]], w) for form, w in zip(self.coarser.normals, other)]
        for word, w in words:
            for k, c in enumerate(light):
                total += 2*s24(word << 8*k)*(2*c*w >> 24)
        return (max(-1 << 23, min(M24 >> 1, 2*total >> 24)), 0, 0), (M24 >> 1, 0, 0)


def blend(weights, coarse):
    """The parts of the finer and of the coarser body."""
    other = [2*w*(coarse << 16) for w in weights]
    return [(w << 24) - o >> 24 for w, o in zip(weights, other)], [o >> 24 for o in other]


# Factors of the heights and, halved, of the normals
SHAPES = [[frac(w) for w in heights] + [frac(w/2) for w in lights] for heights, lights in asteroids.SHAPES]


def tile(texel, texels):
    start = m.UV0*65536//m.UV + 1 + m.INSET
    first, size = start + texel*65536//m.UV, texels*65536//m.UV - 2*m.INSET
    return first, size


def ship():
    xwing.LONGEST = 130             # spans may be longer here
    vertices, panels = xwing.mesh()
    sheets, panels = xwing.pack(panels, m.TEX, SHEETS)
    faces = []
    for v, n, t, i, j, wide, high, turn_u, turn_v, triangle in panels:
        (u, du), (w, dw) = tile(i, wide), tile(j, high)
        if turn_u:
            u, du = u+du, -du
        if turn_v:
            w, dw = w+dw, -dw
        faces.append((v, [frac(c) for c in n], t, u, w, du, dw, u if triangle else u+du))
    return Mesh(vertices, faces, 0), sheets


class Field:
    def __init__(self, shots, sky=True, order=True):
        self.shots = shots
        body, sheets = ship()
        self.meshes = [body] + [Rock(lod) for lod in range(len(asteroids.LODS))]
        for fine, coarse in zip(self.meshes[1:], self.meshes[2:]):
            fine.coarser = coarse
        colours, numbers = xwing.quantize(asteroids.rock_sheet(m.TEX), 16)
        self.textures, self.rock_colours = sheets + [numbers], colours
        self.sky = asteroids.belt(list(chase_sky.picture(SKY, ROWS, FX, FY, W//256)), SKY, ROWS, FX, FY) if sky else [0x0841]*(SKY*ROWS)
        self.inv = [min(M24 >> 1, int((1 << 23)/max(1, (i+1)/(1 << INV_BITS)))) for i in range(INV_WORDS)]
        self.turns = [[[max(-16384, min(16384, round(16384*c))) for c in row] for row in asteroids.turning(k)] for k in range(len(asteroids.KINDS))]
        self.palettes = self.make_palettes()
        self.film()
        if order:
            self.sort()

    def make_palettes(self):
        """Colours of 32 light levels each: eight phases of the ship, then the rocks' tints."""
        lit = [level + FILL*(m.LEVELS-1-level) for level in range(m.LEVELS)]
        out = [[xwing.colours(phase, level) for level in lit] for phase in range(8)]
        for tint in asteroids.TINTS:
            out.append([[[v*t*(a+b*max(0, (level-8)/23)**1.1) for v, t, a, b in zip(c, tint, asteroids.AMBIENT, asteroids.LAMP)]
                         for c in self.rock_colours] for level in range(m.LEVELS)])
        pack = lambda c: [int(min(255, v)/255*top + .5) for v, top in zip(c, (31, 63, 31))]
        return [[[(r << 11 | g << 5 | b) for r, g, b in map(pack, line)] for line in p] for p in out]

    def film(self):
        """Every EVERY ticks: camera and ship in 1/65536, the ship's matrix, the window in 1/16 pixels."""
        self.records, self.starts, tick = [], [], 0
        for shot in self.shots:
            ticks = round(shot.seconds*asteroids.RATE/EVERY)*EVERY
            self.starts.append((tick, len(self.records)))
            tick += ticks
            for i in range(ticks//EVERY+1):
                t = i*EVERY/asteroids.RATE
                nose, top = shot.attitude(t)
                side = asteroids.cross(nose, top)
                x, y = shot.aim(t)
                self.records.append([round(c*ONE) for c in shot.camera(t)] + [round(c*ONE) for c in shot.ship(t)]
                                    + [max(-16384, min(16384, round(16384*c))) for k in range(3) for c in asteroids.spaceship.view(side[k], -nose[k], -top[k])]
                                    + [max(0, min(16*(SKY-W), round(16*((SKY-W)/2 + FX*x)))), max(0, min(16*(ROWS-H), round(16*((ROWS-H)/2 + FY*y))))])
        self.ticks = tick
        size = lambda r: round(r/asteroids.ROCK*m.ZOFF*ONE)
        self.rocks = [[([round(c*ONE) for c in p], size(r), round(r*128), kind, phase, rate, shape) for p, r, kind, phase, rate, shape in shot.rocks]
                      for shot in self.shots]
        self.ship_size = round(m.ZOFF*ONE)

    # ---- what the 68030 does, in its whole numbers ------------------------------
    def scene(self, tick):
        """Window and objects, farthest first."""
        tick %= self.ticks
        n = max(i for i, (start, _) in enumerate(self.starts) if start <= tick)
        start, first = self.starts[n]
        i, f = divmod(tick-start, EVERY)
        a, b = self.records[first+i], self.records[first+i+1]
        now = [p + ((q-p)*f >> 2) for p, q in zip(a, b)]
        eye, matrix = now[:3], now[6:15]
        wx, wy = now[15] >> 4 & ~1, now[16] >> 4
        light = [round(16384*c) for c in asteroids.LIGHT]
        lit = [max(-16384, min(16384, sum(matrix[3*r+c]*light[r] for r in range(3)) >> 14)) for c in range(3)]
        out = []
        for number, (place, size, radius, kind, phase, rate, shape) in enumerate([(now[3:6], self.ship_size, 32, -1, 0, 0, 0)] + self.rocks[n]):
            dx, dy, dz = (p-e for p, e in zip(place, eye))
            if dz <= size >> 1 or abs(dx) >= 2*dz or abs(dy) >= 2*dz-(dz >> 2)-(dz >> 4):
                continue
            q = (size << 15)//dz                # 1/32768; below 1
            if q >= 32768 or q < Q_LEAST:
                continue
            tx, ty = (abs(d)*16384//dz*(1 if d >= 0 else -1) for d in (dx, dy))       # 1/16384
            cx = (tx*SCALE_X >> SHIFT_X) + (W//2 + (SKY-W)//2 - wx)*512
            cy = (ty*SCALE_Y >> 11) + (H//2 + (ROWS-H)//2 - wy)*256
            # The ball's outline: radius rho at a distance of 1 would be 5/8 of q.
            rho = q*5 >> 4                      # 1/16384
            if q < LOD_AT[2] + (127 << LOD_SLOW[2]):        # the coarsest body sticks out
                rho += rho >> 1
            clear = True
            for t, middle, scale, size_px in ((tx, cx >> 9, PIXELS_X, W), (ty, cy >> 8, PIXELS_Y, H)):
                half = (rho*(16384 + (abs(t) >> 1)) >> 14)
                half += half*(rho*rho >> 14) >> 13       # at least 1 + rho^2/(1-rho^2) for the farther side
                half = (half*scale >> 14) + 2
                more = (abs(t)*(rho*rho >> 14) >> 13)*scale >> 14
                if middle+half+more < 0 or middle-half-more >= size_px:
                    break
                if middle-half-more < 0 or middle+half+more >= size_px:
                    clear = False
            else:
                if number:
                    step, part = divmod(phase + rate*(tick-start) & 65535, 65536//asteroids.TURNS)
                    row = self.turns[kind][step]
                    if q >= LOD_AT[0]:      # a large one: between two steps
                        row = [a + ((b-a)*part >> 7) for a, b in zip(row, self.turns[kind][step+1])]
                    mat, lamp = row[:9], row[9:]
                    mesh = 1 + sum(q < at for at in LOD_AT)
                    coarse = max(0, 127 - (q-LOD_AT[mesh-1] >> LOD_SLOW[mesh-1])) if mesh <= len(LOD_AT) else 0
                    palette = 8 + asteroids.KINDS[kind][2]
                else:
                    mat, lamp, mesh, palette, coarse = matrix, lit, 0, tick >> 3 & 7, 0
                rows = [mat[6+c]*q >> 6 for c in range(3)]
                rows += [(mat[c] << 7) - (tx*mat[6+c] >> 7) for c in range(3)]
                rows += [(mat[3+c] << 8) - (ty*mat[6+c] >> 6) for c in range(3)]
                assert all(-1 << 23 <= v < 1 << 23 for v in rows)
                far = sum((d >> 9)**2 for d in (dx, dy, dz)) - radius*radius
                assert far < 1 << 31, "too far away for the order"
                out.append((-far, len(out), dict(
                    mesh=mesh, matrix=rows, light=[min(M24 >> 1, v << 9) for v in lamp], kx=KX*q >> 15, ky=KY*q >> 15,
                    cx=cx, cy=cy, palette=palette, clear=clear, number=number, q=q, shape=shape, coarse=coarse)))
        assert len(out) <= MOST_OBJECTS, "%d objects at tick %d" % (len(out), tick)
        out.sort(key=lambda o: o[:2])
        return (wx, wy), [o[2] for o in out]

    # ---- the DSP's arithmetic, bit for bit --------------------------------------
    def corners(self, o):
        """As make_torus_demo's, but the rows for x and y are sheared: so x comes as a quarter, y as a half."""
        rz, rx, ry = (o["matrix"][i:i+3] for i in (0, 3, 6))
        zoff, near, sv = frac(m.ZOFF)*(1 << 24), frac(m.NEAR), []
        kx, ky, cx, cy = o["kx"], o["ky"], (o["cx"]+255) << 24, o["cy"]*16 << 24
        for a, b, c in self.meshes[o["mesh"]].body(o["shape"], o["coarse"]):
            z = zoff + 2*(rz[0]*a + rz[1]*b + rz[2]*c) >> 24
            assert near < z < 1 << 23
            inv = m.div(near, z)
            x = 2*(rx[0]*a + rx[1]*b + rx[2]*c) >> 24
            y = 4*(ry[0]*a + ry[1]*b + ry[2]*c) >> 24
            x, y = cx + 2*(2*x*inv >> 24)*kx >> 24, cy + 2*(2*y*inv >> 24)*ky >> 24
            assert -1 << 23 <= x < 1 << 23 and -1 << 23 <= y < 1 << 23
            sv.append((x, y, z))
        return sv

    def picture(self, tick, only=None):
        """The page, what was drawn per object as rows (first, end), and counts."""
        (wx, wy), objects = self.scene(tick)
        page = [v for r in range(H) for v in self.sky[(wy+r)*SKY+wx:(wy+r)*SKY+wx+W]]
        st = dict(faces=0, spans=0, pixels=0, units=3, palettes=0, bases=0, objects=len(objects), clipped=0, rows=0)
        where, last, bounds = 0, None, []
        for o in objects:
            if only is not None and o["number"] != only:
                continue
            st["clipped"] += not o["clear"]
            where, last = self.draw(o, page, st, where, last, bounds)
        return page, bounds, st

    def draw(self, o, page, st, where, last, bounds):
        mesh, sv = self.meshes[o["mesh"]], self.corners(o)
        heads, rows_of, low, high = {}, [(W, 0)]*H, H, 0
        for n, (v, *_) in enumerate(mesh.faces):
            p = [sv[i] for i in v]
            if (p[2][0]-p[0][0])*(p[3][1]-p[1][1]) - (p[2][1]-p[0][1])*(p[3][0]-p[1][0]) > 0:
                heads.setdefault(((p[0][2]+p[2][2] >> 1) >> 13+mesh.shift) + mesh.offsets[n], []).append(n)
        assert all(0 <= key-mesh.first < BUNCH*mesh.bunches for key in heads)
        for key in sorted(heads, reverse=True):
            for n in reversed(heads[key]):
                st["faces"] += 1
                v, _, t, u0, v0, size_u, size_v, last_u = mesh.faces[n]
                lit = min(M24 >> 1, max(0, sum(2*a*b for a, b in zip(*mesh.normal(n, o["shape"], o["light"], o["coarse"]))) >> 24))
                level = (2*lit*m.LEVEL_SPAN >> 24) + m.LEVEL_MIN
                px, u1, v1 = self.textures[t], u0+size_u, v0+size_v
                c = [(sv[i][0], sv[i][1], a, b) for i, a, b in zip(v, (u0, u0, u1, last_u), (v1, v0, v0, v1))]
                f = [p[1]+2047 >> 12 for p in c]
                if (o["palette"], level) != last:
                    st["units"] += 2
                    st["palettes"] += 1
                    last = o["palette"], level
                top, rows = min(f), max(f)-min(f)
                if rows == 0:
                    continue
                assert rows < 2048          # those above and below the page count as well
                first_row, end_row = max(0, top), min(H, top+rows)
                if first_row >= end_row or all(p[0] < 512 for p in c) or all(p[0] >= W*512 for p in c):
                    continue
                low, high = min(low, first_row), max(high, end_row)
                if not 0 <= first_row-where <= REACH-(end_row-first_row):
                    st["units"] += 2
                    st["bases"] += 1
                    where = max(0, min(H-REACH, first_row + (end_row-first_row >> 1) - REACH//2))
                    assert 0 <= first_row-where <= REACH-(end_row-first_row)
                side = {0: {}, 1: {}}
                for k in range(4):
                    a, b = k, (k+1) % 4
                    if f[a] == f[b]:
                        continue
                    right = f[b] > f[a]
                    if not right:
                        a, b = b, a
                    dy, count = c[b][1]-c[a][1], f[b]-f[a]
                    tt = (f[a] << 12) + 2048 - c[a][1]
                    if count > 1:
                        dt = m.div(4096, dy)
                        tt = tt*dt >> 12
                    else:
                        tt, dt = m.div(tt, dy), 0
                    for r in range(f[a], f[b]):
                        side[right][r] = [(2*tt*(c[b][i]-c[a][i]) >> 24) + c[a][i] for i in (0, 2, 3)]
                        tt += dt
                pal = self.palettes[o["palette"]][level]
                for r in range(first_row, end_row):
                    (xl, ul, vl), (xr, ur, vr) = side[0][r], side[1][r]
                    first, end = xl >> 9, xr >> 9       # 255 is in the middle already
                    start, stop = max(0, first), min(W, end)
                    if start >= stop:
                        continue
                    assert stop-start <= MOST
                    assert xr-xl >> 9-INV_BITS < INV_WORDS
                    inv = self.inv[xr-xl >> 9-INV_BITS]
                    part = (first << 9) + 511 - xl << 14
                    du, dv = 2*(ur-ul)*inv >> 24, 2*(vr-vl)*inv >> 24
                    u, w = (2*part*du >> 24) + ul + (start-first)*du, (2*part*dv >> 24) + vl + (start-first)*dv
                    st["units"] += 2 + (stop-start+1)//2
                    st["spans"] += 1
                    st["pixels"] += stop-start
                    rows_of[r] = min(rows_of[r][0], start), max(rows_of[r][1], stop)
                    here = r*W+start
                    for x in range(stop-start):
                        page[here+x] = pal[px[((w*m.UV >> 16)-m.UV0)*m.TEX + (u*m.UV >> 16)-m.UV0]]
                        u += du
                        w += dv
        # The bounds go along as a command: from the first row that faces reached to the last.
        if low < high:
            bounds.append((o, low, rows_of[low:high]))
            st["units"] += 3 + 2*(high-low)
            st["rows"] += high-low
        return where, last

    def sort(self):
        """Offsets for the order of the ship's faces, from where the film shows it."""
        views = []
        for tick in range(0, self.ticks, 100):
            for o in self.scene(tick)[1]:
                if o["number"] == 0:
                    views.append(self.corners(o))
        body, base = self.meshes[0], self.meshes[0].base
        reach = lambda v: 1024*math.dist(base[v[0]], [-c for c in base[v[2]]])/(1 << 24)
        body.offsets = xwing.offsets([f[0] for f in body.faces], views, W, lambda v: min(60, int(266-reach(v))))


    # ---- what the two programs read ---------------------------------------------
    def write(self, where):
        blob, names = bytearray(), []

        def add(name, fmt, *records):
            """Each record in the struct format."""
            while len(blob) & 3:
                blob.append(0)
            names.append((name, len(blob)))
            for record in records:
                blob.extend(struct.pack(">" + fmt, *record))
            return names[-1][1]

        def words(name, values):
            values = [v & M24 for v in values]
            return add(name, "%dL" % len(values), values)

        words("TD_COLX", [c//6*m.TEX for c in range(m.TEX)])
        words("TD_COLY", [1 << 23 >> 4*(c % 6) for c in range(m.TEX)])
        words("TD_INV", self.inv)
        words("TD_OPX", [n << 12 for n in range(16)])
        words("TD_OPY", [n << 8 for n in range(16)])
        if W == 256:
            words("TD_DISP", [((MOST//2 - n//2)*6 + (n & 1)*PAIR_ODD) << 8 for n in range(MOST+1)])
        ship, rocks = self.meshes[0], self.meshes[1:]
        most = len(ship.base)
        faces = []
        for mesh in self.meshes:
            faces.append([])
            for k, ((v, n, t, u, w, du, dw, last_u), offset) in enumerate(zip(mesh.faces, mesh.offsets)):
                if mesh is not ship:        # the DSP puts the cosine first; the light of the others is 0 then
                    n, offset = [0, mesh.normals[0][k], mesh.normals[1][k]], offset + (mesh.parents[k] << 16)
                faces[-1] += [0] + [m.XSV+c for c in v] + [XHEADS-mesh.first+offset] + list(n)
                faces[-1] += [m.XTEX + t*m.TEX*m.TEX//6 - m.UV0, u, w, du, dw, last_u]
        # The ship and the largest rock from YHIGH on, the rest just below it.  The rocks' corners
        # come into one place when they are needed.
        body, work = [c for v in ship.base for c in v], [0]*(3*len(rocks[0].directions))
        more = [[w for pair in zip(*mesh.normals[2:]) for w in pair] for mesh in rocks]
        high, low, table = [body, faces[0], faces[1], more[0], more[1], more[3]], [work, *faces[2:], more[2]], {}
        low_room = YHIGH - sum(map(len, low))
        for at, parts in (YHIGH, high), (low_room, low):
            for part in parts:
                table[id(part)] = at
                at += len(part)
            assert at <= (0x4000 if parts is high else YHIGH), "%d words too many" % (at-0x4000)
        # What the rocks are made of lies in X memory: the mixtures and the finer meshes' heights as
        # the coarser body behind the table of 1/width, the rest behind the edges of a face.
        shapes, same, shape_room = [w for shape in SHAPES for w in shape], [], 0x800+INV_WORDS
        for mesh in rocks:
            same.append(shape_room+len(shapes) if mesh.same else 0)
            shapes += [w for pair in zip(*mesh.same or ()) for w in pair]
        assert shape_room+len(shapes) <= 0x1000, "%d words too many for the mixtures" % (shape_room+len(shapes)-0x1000)
        forms, form_rows, form_room = [], [], m.XSV + 3*most + 6*REACH
        forms += [c for d in rocks[0].directions for c in d]
        for k, mesh in enumerate(rocks):
            assert mesh.directions == rocks[0].directions[:len(mesh.directions)]
            at = [form_room, form_room+len(forms)]
            forms += [w for pair in zip(*mesh.heights) for w in pair]
            # The place of a face -> that of its two other normals: 2/15 of the way
            start = (table[id(more[k])] << 24) - 2*table[id(faces[k+1])]*TWO_15THS
            form_rows.append(at + [len(mesh.directions), start >> 24 & M24, start & M24]
                             + ([table[id(faces[k+2])]+7, table[id(more[k+1])], same[k]] if mesh.same else [0]*3))
        assert form_room+len(forms) <= 0x3ea9, "%d words too many for the forms" % (form_room+len(forms)-0x3ea9)
        words("TD_HIGH", [v for part in high for v in part])
        words("TD_LOW", [v for part in low for v in part])
        words("TD_FORMS", forms)
        words("TD_SHAPES", shapes)
        words("TD_TEX", [w for t in range(m.TEXTURES) for w in m.Tables.texture_words(self, t)])
        add("TD_PAL", "%dL" % (256*m.LEVELS*len(self.palettes)),
            [c[a] << 16 | c[b] for p in self.palettes for c in p for b in range(16) for a in range(16)])
        add("TD_BACK", "%dH" % len(self.sky), self.sky)
        turns = add("TD_TURNS", "12h", *(row for kind in self.turns for row in kind))
        film = add("TD_FILM", "6l11h", *self.records)
        stones = add("TD_ROCKS", "5lLHhHH", *((*p, size, radius*radius, turns + kind*(asteroids.TURNS+1)*24, phase, rate, 8+asteroids.KINDS[kind][2], shape << 11)
                                            for shot in self.rocks for p, size, radius, kind, phase, rate, shape in shot))
        shots, before = [], 0
        for (start, first), rows in zip(self.starts, self.rocks):
            shots.append((start, film+46*first, stones+32*before, len(rows), 0))
            before += len(rows)
        add("TD_SHOTS", "3L2H", *shots, (self.ticks, 0, 0, 0, 0))
        add("TD_FONT", "70B7B7B", [int(m.FONT[c][y*5:y*5+5], 2) << 3 for c in "0123456789. " for y in range(7)])
        # The picture before the film: rows of one colour, in some of them pixels.
        rows, colours = intro_picture.picture(W) if intro_picture.WHERE.exists() else ([], [])
        dots = add("TD_INTRO_PIXELS", "%dB" % sum(len(r[2]) for r in rows), [n for r in rows for n in r[2]])
        records = []
        for colour, first, numbers in rows:
            records.append((*colour, 2*first, len(numbers)//2-1, dots))
            dots += len(numbers)
        add("TD_INTRO_ROWS", "4HhL", *records)
        add("TD_INTRO_COLOURS", "3H", *colours)
        while len(blob) & 3:
            blob.append(0)
        open(where + "/torus_data.bin", "wb").write(blob)

        q = lambda n, v: "%-15s equ\t%d\n" % (n, v)
        both = [("NVERT", most), ("MOST", MOST), ("HIRES", int(W > 256)), ("WINDOW", W), ("PAGE", PAGE), ("REACH", REACH), ("PAIR_ODD", PAIR_ODD), ("PAIR_PAL", PAIR_PAL),
                ("PAIR_BASE", PAIR_BASE), ("PAIR_ROWS", PAIR_ROWS), ("PAIR_END", PAIR_END), ("LOW_ROOM", low_room)]
        text = "; Written by tools/make_asteroid_demo.py\n"
        open(where + "/torus.inc", "w").write(text + "".join(q(*n) for n in both + [
            ("K_Z", frac(m.ZOFF)), ("K_NEAR", frac(m.NEAR)), ("LEVEL_SPAN", m.LEVEL_SPAN), ("LEVEL_MIN", m.LEVEL_MIN),
            ("YWORK", table[id(work)]), ("XSHAPES", shape_room), ("TWO_15THS", TWO_15THS)])
            + "MESH_TABLE macro\n" + "".join("\tdc\t%d,%d,%d,%d,%d,%d,%d,%s\n" % (
                table[id(work if k else body)], len(rocks[k-1].directions) if k else most, table[id(faces[k])], len(mesh.faces), 1024 >> mesh.shift,
                XHEADS + BUNCH*mesh.bunches - 1, mesh.bunches, "forms+%d" % (8*(k-1)) if k else "0") for k, mesh in enumerate(self.meshes)) + "\tendm\n"
            + "FORM_TABLE macro\n" + "".join("\tdc\t%d,%d,%d,%d,%d,%d,%d,%d\n" % tuple(row) for row in form_rows) + "\tendm\n")
        open(where + "/torus_data.i", "w").write(text + "".join(q(*n) for n in names + both + [
            ("SKY", SKY), ("SKY_ROWS", ROWS), ("INTRO", len(colours)), ("LOW_WORDS", sum(map(len, low))), ("HIGH_WORDS", sum(map(len, high))), ("XFORMS", form_room), ("XSHAPES", shape_room), ("SHAPE_WORDS", len(shapes)), ("INV_WORDS", INV_WORDS), *(("LOD_SLOW_%d" % (k+1), v) for k, v in enumerate(LOD_SLOW)), ("FORM_WORDS", len(forms)), ("MOST_OBJECTS", MOST_OBJECTS),
            ("K_X", KX), ("K_Y", KY), ("SCALE_X", SCALE_X), ("SHIFT_X", SHIFT_X), ("SCALE_Y", SCALE_Y), ("PIXELS_X", PIXELS_X), ("PIXELS_Y", PIXELS_Y),
            ("Q_LEAST", Q_LEAST), *(("LOD_%d" % (k+1), v) for k, v in enumerate(LOD_AT)), ("SHIP_SIZE", self.ship_size), ("SHIP_SQUARE", 32*32),
            ("FILM_TICKS", self.ticks), ("CHECK_TICKS", check_ticks(self)), ("BENCH_TICKS", bench_ticks(self))]
            + [("LIGHT_" + a, round(v*16384)) for a, v in zip("XYZ", asteroids.LIGHT)]))
        print("%d shots, %.1f seconds; meshes of %s faces; %d bytes of tables; DSP: P:$200 to $%x is for the program"
              % (len(self.shots), self.ticks/asteroids.RATE, ", ".join(str(len(mesh.faces)) for mesh in self.meshes), len(blob), low_room-1))


CHECKED, BENCHED, KEPT = 120, 128, 10   # pictures of the two tests, and which of the first are compared


def check_ticks(field):
    return field.ticks//CHECKED


def bench_ticks(field):
    return field.ticks//BENCHED


def png(path, pixels, width, height, scale=3):
    """Pixels are 1.25 times as wide as high with 256 columns, half as wide with 640."""
    import zlib
    wide, rows = round(width*1.25*scale*256/W), bytearray()
    rgb = lambda p: bytes(((p >> 11)*255//31, (p >> 5 & 63)*255//63, (p & 31)*255//31))
    for y in range(height):
        rows += (b"\0" + b"".join(rgb(pixels[y*width + x*width//wide]) for x in range(wide)))*scale
    chunk = lambda n, d: struct.pack(">I", len(d)) + n + d + struct.pack(">I", zlib.crc32(n+d))
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", wide, height*scale, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


# ---- the test ---------------------------------------------------------------
FIELD = None


def start(width, sky, offsets, shots):
    global FIELD
    display(width)
    FIELD = Field(shots, sky=False, order=False)
    FIELD.sky, FIELD.meshes[0].offsets = sky, offsets


def report(film):
    wrong = [(tick, w) for tick, w, _ in film if w]
    print("film: %d ticks looked at, %d with complaints%s; at most %d objects, faces of %d rows (of %d), %d pixels (%d), %d with what is outside (255)"
          % (len(film), len(wrong), "".join("; %d: %s" % (t, w[0]) for t, w in wrong[:5]), *(v for k, most in enumerate(("", REACH, MOST, "")) for v in
             ([max(f[2][k] for f in film)] + ([most] if most else [])))))
    return len(wrong)


def shown(job):
    """What the model says of a picture: how many units, and in how many pixels the Falcon's differs."""
    tick, shot = job
    page, _, st = FIELD.picture(tick)
    return st, sum(a != b for a, b in zip(page, shot)) if shot else None, page if shot else None


def limits(tick):
    """What the programs take for granted: complaints about this picture, and how near the limits it is."""
    (wx, wy), objects = FIELD.scene(tick)
    n = max(i for i, (start, _) in enumerate(FIELD.starts) if start <= tick)
    shot, t, wrong, seen = FIELD.shots[n], (tick-FIELD.starts[n][0])/asteroids.RATE, [], {o["number"] for o in objects}
    eye, (x, y) = shot.camera(t), shot.aim(t)
    for number, (place, size, *_) in enumerate([(shot.ship(t), asteroids.SHIP)] + shot.rocks):
        d = [p-e for p, e in zip(place, eye)]
        if number not in seen and -size < d[2] < 4*size and not asteroids.outside(*d, x, y, size*.98):
            wrong.append("object %d is too near" % number)
    tall = wide = whole = 0
    for o in objects:
        sv = FIELD.corners(o)
        if o["clear"] and not all(0 <= x >> 9 <= W and 0 <= y+2047 >> 12 <= H for x, y, _ in sv):
            wrong.append("object %d needs clipping" % o["number"])
        for v, *_ in FIELD.meshes[o["mesh"]].faces:
            p = [sv[i] for i in v]
            if (p[2][0]-p[0][0])*(p[3][1]-p[1][1]) - (p[2][1]-p[0][1])*(p[3][0]-p[1][0]) > 0:
                xs, ys = [c[0] >> 9 for c in p], [c[1]+2047 >> 12 for c in p]
                left, right, top, low = max(0, min(xs)), min(W, max(xs)), max(0, min(ys)), min(H, max(ys))
                if left < right and top < low:
                    tall, wide, whole = max(tall, low-top), max(wide, right-left), max(whole, max(xs)-min(xs))
    if tall > REACH or wide > MOST or whole > 255:
        wrong.append("a face of %d rows, %d pixels, %d with what is outside" % (tall, wide, whole))
    return tick, wrong, (len(objects), tall, wide, whole)


def test(where, hatari):
    """The check and the bench build side by side, without a window."""
    import subprocess
    import time
    field = Field(asteroids.shots())
    runs, results = {}, {}
    for name in ("check", "bench"):
        folder = os.path.join(where, name)
        for f in os.listdir(folder):
            if f.endswith((".RES", ".BIN")):
                os.remove(os.path.join(folder, f))
        log = open(os.path.join(folder, "hatari.log"), "w")
        runs[name] = subprocess.Popen(
            hatari + ["--sound", "off", "--frameskips", "4", "--benchmark", "--log-level", "fatal", "--alert-level", "fatal",
                      "--harddrive", ".", "--auto", "C:\\TORUS.TOS", "--run-vbls", "3000"],
            cwd=folder, stdout=log, stderr=log, env={**os.environ, "SDL_VIDEODRIVER": "dummy"})
    end = time.time() + 100
    while runs and time.time() < end:
        time.sleep(.2)
        for name, p in list(runs.items()):
            f = os.path.join(where, name, "TORUS.RES")
            if os.path.exists(f) and os.path.getsize(f) == 40 or p.poll() is not None:
                if os.path.exists(f):
                    results[name] = struct.unpack(">7L3l", open(f, "rb").read())
                p.terminate()
                p.wait()
                del runs[name]
    for p in runs.values():
        p.terminate()
        p.wait()

    jobs = []
    for i in range(0, CHECKED, KEPT):
        f = "%s/check/SHOT%02d.BIN" % (where, i//KEPT)
        ok = os.path.exists(f) and os.path.getsize(f) == 2*W*H
        jobs.append((i*check_ticks(field), struct.unpack(">%dH" % (W*H), open(f, "rb").read()) if ok else None))
    # The third is the whole film in small steps: no picture may be longer than a buffer.
    streams = [(i*bench_ticks(field), None) for i in range(BENCHED+1)], [(i*check_ticks(field), None) for i in range(CHECKED+1)], [(tick, None) for tick in range(8, field.ticks, 48)]
    with multiprocessing.Pool(min(6, os.cpu_count() or 1), start, (W, field.sky, field.meshes[0].offsets, field.shots)) as pool:
        film = pool.map(limits, range(0, field.ticks, 7), chunksize=16)
        pictures = pool.map(shown, jobs, chunksize=1)
        units = [[g[0] for g in pool.map(shown, s, chunksize=4)] for s in streams]
    bad = report(film)
    most = max(st["units"] for model in units for st in model)
    print("longest stream looked at, every 48 ticks: %d units of %d" % (most, STREAM))
    bad += most > STREAM
    for name, model in zip(("bench", "check"), units):
        if name not in results:
            print("%s: no result, see %s/%s/hatari.log" % (name, where, name))
            bad += 1
            continue
        n, ticks, errors, got, back, code, wait, bad_at, bad_units, bad_flush = results[name]
        want = sum(st["units"] for st in model)
        print("%s: %d pictures, %d with lost units; %d units received over %d streams, model expects %d"
              % (name, n, errors, got, len(model), want)
              + ("; picture %d: %d sent, then %d" % (bad_at, bad_units, bad_flush) if errors else ""))
        bad += errors + (got != want) + (n != len(model)-1)
        if name == "bench" and n:
            ms = lambda v: v*5/n
            print("  %.1f pictures/s over the whole film: %.1f ms each; sky %.1f, running the code %.1f, waiting for the DSP %.1f ms"
                  % (1000/ms(ticks), ms(ticks), ms(back), ms(code), ms(wait)))
            print("  the model's mean: " + ", ".join("%d %s" % (sum(st[k] for st in model)/len(model), k) for k in model[0]))
    for i, ((tick, shot), (_, wrong, page)) in enumerate(zip(jobs, pictures)):
        print("  tick %5d: " % tick + ("no picture" if shot is None else "%d of %d pixels differ" % (wrong, W*H)))
        bad += shot is None or wrong
        if wrong:
            png("%s/check/shot%02d.png" % (where, i), shot, W, H)
            png("%s/check/model%02d.png" % (where, i), page, W, H)
    print("all as it should be" if not bad else "NOT RIGHT")
    raise SystemExit(bad != 0)


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("data", "dsp", "test", "png"):
        raise SystemExit(__doc__)
    where = sys.argv[2]
    if sys.argv[1] == "data":
        display(int(sys.argv[3]) if len(sys.argv) > 3 else 256)
        Field(asteroids.shots()).write(where)
    elif sys.argv[1] == "dsp":
        m.dsp(sys.argv[2], sys.argv[3])
        room = dict(line.split("equ") for line in open(sys.argv[3] + "/torus.inc") if "equ" in line)
        size = open(sys.argv[3] + "/torus_dsp.i").read().split()[-1]
        assert 0x200 + int(size) <= int(next(v for k, v in room.items() if k.strip() == "LOW_ROOM")), "the program is in the meshes' way"
    else:
        display(next(int(line.split()[-1]) for line in open(where + "/torus.inc") if line.startswith("WINDOW")))
    if sys.argv[1] == "test":
        test(where, sys.argv[3:])
    elif sys.argv[1] == "png":
        png(sys.argv[4], Field(asteroids.shots()).picture(int(sys.argv[3]))[0], W, H)


if __name__ == "__main__":
    main()
