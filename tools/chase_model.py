"""The endless chase in whole numbers: the model of TREX/ps1/chase.s.

Every line here has its counterpart there, down to the rounding, so that the tables
can be tried out over hours of flight and the 68030's pictures checked number by
number (make_chase_film.py PICTURES writes them for the scene mode's tools).

Lengths are centimetres, a step is 60 ms, directions have 14 bits behind the point.
The way through the field is a B-spline with a control point every KNOT steps, along
z at a constant speed: so where the X-wing is at any time is eight multiplications,
which goes for the fighter behind it, the bolts' aim, the camera and the rocks' room.
"""
import math

import numpy as np

STEP = 312                  # cm along z in a step: 52 m/s
KNOT = 21                   # steps between control points
FINE = 52                   # parts of a step, 6 cm each, for the fighter's distance
AHEAD = 10                  # control points known in advance
FAR, GROWN = 30000, 23500   # rocks grow out of the dark in between
NO_Z = -30000               # behind every camera
ONE = 16384
ROLL, TILT = 27, 70         # steps a swing to the side and back takes; how far, of 1024 a turn
BOLT_LIFE, BOLT_STEP, BOLTS = 17, 1140, 4
SALVO, PAUSE, PAUSE_MORE = 8, 15, 19    # steps between pairs of bolts, and rows of them
STRAIGHT, TRAP = 29, 8      # steps it flies straight on into a trap; those of the interval
RUN, RUN_MORE = 4, 2        # pairs of control points in a run between big rocks; any more
SWERVE, SWERVE_MORE = 2300, 800         # how far to the sides those lie, cm
NARROW, NARROW_MORE = 700, 480          # cm from the way to the rocks' surface there: at least; and 1/4 radius
TRIES = 5                   # places tried for a rock at once, each further out
BIG, BIG_MORE, LESS, LESS_MORE = 1200, 1000, 600, 500   # radii outside of a bend, and inside
LEAD = 24                   # steps a trap is set ahead if it does not come from afar
SPARE, SPARE_MORE = 32, 16  # steps ahead for rocks that pass from side to side; any more
PATIENCE, PASSED = 133, 53  # steps a rock waits unseen; until the ships' way is free again
SPIN, SPIN_RIM = 814, 312928        # most of a rock's turn in a step, and at the rim
ASIDE = 75                  # cm a step: slower ones pass from side to side
MOTES, BOX = 34, (4096, 2048, 4096)
M32 = 0xFFFFFFFF
# The picture: columns, rows, columns and rows of the DSP's projection at distance 1,
# rows of a lens of 1; and model steps per picture
WIDTH, HEIGHT, ACROSS, LENS, PACE = 256, 136, 400, 240, 1


def s32(v):
    return ((v + 0x80000000) & M32) - 0x80000000


def word(v):
    assert -32768 <= v <= 32767, v
    return v


# ---- Tables -------------------------------------------------------------------
def spline():
    """Per part of a step between two control points: weights for the place (14 bits), 16 x the
    way in a step, and for the bank the bend."""
    out = []
    for f in range(KNOT * FINE):
        u = f / (KNOT * FINE)
        p = [(1 - u) ** 3, 3 * u ** 3 - 6 * u ** 2 + 4, -3 * u ** 3 + 3 * u ** 2 + 3 * u + 1, u ** 3]
        v = [-3 * (1 - u) ** 2, 9 * u ** 2 - 12 * u, -9 * u ** 2 + 6 * u + 3, 3 * u ** 2]
        a = [6 * (1 - u), 18 * u - 12, 6 - 18 * u, 6 * u]
        rows = []
        for w, scale in ((p, ONE / 6), (v, ONE / 6 * 16 / KNOT), (a, ONE / 24)):
            whole = [round(c * scale) for c in w]
            whole[1] += round(sum(w) * scale) - sum(whole)      # they add up
            rows += whole
        out.append(rows)
    return out


SPLINE = spline()
SINE = [round(math.sin(k * math.pi / 512) * ONE) for k in range(1280)]
# Never all the way round: a fighter that turns over looks as if it had been hit.
ROLLS = [round(math.sin(math.pi * k / (ROLL * FINE)) ** 2 * TILT) for k in range(ROLL * FINE)]


def turns(count=64, seed=4):
    """Rotations, evenly spread; column by column."""
    out = []
    for q in np.random.default_rng(seed).normal(size=(count, 4)):
        w, x, y, z = q / np.linalg.norm(q)
        m = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        out.append([int(v) for v in np.rint(m.T * (ONE - 1)).astype(int).reshape(-1)])
    return out


TURNS = turns()


def brightness(dot, levels=16):
    """Light level of a face whose normal has this cosine to the sun."""
    light = max(0., dot) * .92 + max(0., -dot) * .05 + .03
    return min(levels - 1, max(0, round(light * (levels - 1))))


LEVEL = [brightness((k - 128) / 128) for k in range(257)]       # by the cosine's upper bits
CELLS = 32                                                      # directions: an octahedron's map


def cell_of(x, y, z):
    """The map's cell of a direction with 14 bits."""
    s = abs(x) + abs(y) + abs(z)
    if z < 0:
        a, b = s - abs(y), s - abs(x)
        x, y = a if x >= 0 else -a, b if y >= 0 else -b
    return min(31, ((y + s) << 4) // s) * CELLS + min(31, ((x + s) << 4) // s)


def quotient(a, b):
    """divs: towards zero."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def rock_levels(normals):
    """A row of light levels per cell of the sun's direction in the rock's axes."""
    total, count = np.zeros((CELLS * CELLS, 3)), np.zeros(CELLS * CELLS)
    k = np.arange(40000) + .5
    z, a = 1 - 2 * k / 40000, k * math.pi * (3 - 5 ** .5)
    r = np.sqrt(1 - z * z)
    for d in np.stack([r * np.cos(a), r * np.sin(a), z], 1):
        c = cell_of(*(int(v) for v in np.rint(d * 16000)))
        total[c] += d
        count[c] += 1
    for c in np.flatnonzero(count == 0):        # beside the map's seam
        near = [n for n in (c - 1, c + 1, c - CELLS, c + CELLS) if 0 <= n < len(count) and count[n]]
        total[c] = total[near].sum(0) if near else [0, 0, 1]
    d = total / np.maximum(np.linalg.norm(total, axis=1), 1e-9)[:, None]
    return np.array([[brightness(v) for v in row] for row in d @ normals.T], np.uint8)


# ---- Arithmetic ---------------------------------------------------------------
def q14(v):
    """lsl.l #2, swap"""
    assert abs(v) < 1 << 29, v
    return v >> 14


def dot(a, b):
    return q14(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def unit(x, y, z):
    """Length 1 with 14 bits, from any numbers of 32 bits."""
    m = max(abs(x), abs(y), abs(z), 1)
    while m >= ONE:
        x, y, z, m = x >> 1, y >> 1, z >> 1, m >> 1
    while m < ONE // 2:
        x, y, z, m = x << 1, y << 1, z << 1, m << 1
    n = math.isqrt(x * x + y * y + z * z)
    return quotient(x << 14, n), quotient(y << 14, n), quotient(z << 14, n)


def cross(a, b):
    return (q14(a[1] * b[2] - a[2] * b[1]), q14(a[2] * b[0] - a[0] * b[2]), q14(a[0] * b[1] - a[1] * b[0]))


class Shot:
    """A kind of shot.  turn: right, down, ahead of the camera in the world; lens:
    1 is 240 rows; anchor: steps behind the X-wing, None: it stands where that will
    be `wait` steps after the cut, TIE: it goes along with the fighter; offset, jitter, drift (cm, cm, cm/16 a step):
    the camera's place to that; grip: quarters of the X-wing's swerves it goes
    along with; length: least and most further steps; depth: least and most further
    distance at which rocks pass; meshes: number of the set; lag: how far the TIE is
    behind in parts of a step: least and most further mean, and its swing about that;
    run: 1 if it is one for the runs between big rocks."""
    TIE = 32767

    def __init__(self, turn, lens, anchor, offset, jitter, drift, grip, length, depth, meshes, plate, lag, wait=0, run=0):
        self.lens, self.anchor, self.offset, self.jitter, self.drift = lens, anchor, offset, jitter, drift
        self.grip, self.length, self.depth, self.meshes, self.plate, self.lag, self.wait = grip, length, depth, meshes, plate, lag, wait
        self.run = run
        turn = np.asarray(turn, float)
        self.turn = [[int(v) for v in row] for row in np.rint(turn * (ONE - 1)).astype(int)]
        scale = np.array([.48 * lens, LENS * lens / 1000, 1])       # to the DSP's projection
        self.view = [[int(v) for v in row] for row in np.rint(turn * scale[:, None] * (ONE - 1)).astype(int)]
        # a rock's radius in the view's x and y
        self.wide, self.high = round(scale[0] * ONE), round(scale[1] * ONE)


WIDE, HIGH = round(128 / 400 * ONE), round(68 / 1000 * ONE)     # half the picture at distance 1


def hires():
    """The same view at 640 x 256, interlaced: a pixel is .923 rows wide."""
    global WIDTH, HEIGHT, ACROSS, LENS, PACE, HIGH
    WIDTH, HEIGHT, ACROSS, LENS, PACE = 640, 256, 1000, 443, 2
    HIGH = round(128 / 1000 * ONE)


class Rock:
    def __init__(self, kind):
        self.kind, self.life = kind, 0


class Cast:
    """What a set of meshes needs: normals: per ship [(normal, faces)]; rooms: number
    of large and small rocks and pebbles; rocks: per kind a dict of size (cm: least,
    most further), factor (radius to the matrix) and levels."""
    def __init__(self, normals, rooms):
        self.normals, self.rooms = normals, rooms


class Chase:
    def __init__(self, shots, casts, kinds, sun, motes, seed=1, late=0):
        self.shots, self.casts, self.kinds, self.motes = shots, casts, kinds, motes
        self.sun = [round(v * (ONE - 1)) for v in sun]
        self.random = seed & M32
        self.way = [(0, 0)] * 16            # control points, and the same with the bends cut
        self.soft = [(0, 0)] * 16
        self.traps = [None] * 16            # a rock where it would have flown on: x, y, z, radius, is it there
        self.runs = [False] * 16            # control points of a run
        self.aim, self.toward = (0, 0), 0
        self.figure, self.figure_left, self.side, self.phase = 0, 0, 1, 0
        self.rolls = [[-1000, 1], [-1000, 1]]
        self.bolts = [None] * BOLTS
        self.next_bolt, self.fire_at, self.salvo, self.second = 0, (16 * late + 5) * KNOT, 0, False
        self.rocks = []
        self.turn_of = 0
        self.now = (16 * late + 3) * KNOT - 1      # late: for tests
        self.last = 16 * late - 1                      # the last known control point
        self.cut_at, self.shot = 0, -1
        for _ in range(AHEAD + 3):
            self.extend()
        self.stats = dict(tries=0, made=0, traps=0, trap_made=0)

    def rnd(self, n):
        """0..n-1"""
        self.random = (self.random * 1664525 + 1013904223) & M32
        return (self.random >> 16) * n >> 16

    def around(self, n):
        return self.rnd(2 * n + 1) - n

    # ---- The way ----------------------------------------------------------------
    def extend(self):
        """Another control point.  Figures of a few points follow each other."""
        if self.figure_left == 0:
            self.figure = (self.figure + 1 + self.rnd(5)) % 6
            self.figure_left = 2 + self.rnd(3)
            self.phase = self.rnd(4)
            if self.figure == 5:
                self.figure_left = 2 * (RUN + self.rnd(RUN_MORE + 1))
                self.toward = self.rnd(1024)
            self.side = 1 - 2 * self.rnd(2)
        self.figure_left -= 1
        self.side = -self.side
        n = self.last + 1
        if self.figure == 0:                # weaving
            x, y = self.side * (1700 + self.rnd(1100)), self.around(600)
        elif self.figure == 1:              # diving and climbing
            x, y = self.around(900), self.side * (1000 + self.rnd(700))
        elif self.figure == 2:              # both
            x, y = self.side * (1400 + self.rnd(1000)), self.around(1500)
        elif self.figure == 3:              # a corkscrew
            self.phase = (self.phase + 1) & 3
            x, y = [(1900, 0), (0, 1350), (-1900, 0), (0, -1350)][self.phase]
        elif self.figure == 5:              # a run: hard from one side to another, two points each
            if self.figure_left & 1:
                self.toward = (self.toward + 512 + self.around(150)) & 1023
                far = SWERVE + self.rnd(SWERVE_MORE)
                self.aim = q14(SINE[self.toward + 256] * far), q14(SINE[self.toward] * far) * 3 >> 2
            x, y = self.aim
        else:                               # a breath
            x, y = self.around(700), self.around(400)
        k = n & 15
        self.last = n
        self.way[k] = x, y
        self.runs[k] = self.figure == 5
        a, b, c = self.way[k - 2], self.way[k - 1], self.way[k]
        self.soft[k - 1] = tuple((a[i] + 2 * b[i] + c[i]) >> 2 for i in (0, 1))
        if self.rnd(5) == 0:                # somebody swings on the way there
            who = self.rnd(3) >> 1
            if self.now > self.rolls[who][0] + ROLL + 3 * KNOT:
                self.rolls[who] = [(n - 6) * KNOT, self.side]
        # Had it flown on straight, up to a place in interval n - 3
        t = (n - 3) * KNOT + TRAP - STRAIGHT
        assert t % KNOT == 0
        self.traps[k] = None
        if n >= 6:
            c = self.around_of(t, self.way)
            w = SPLINE[0]
            ext = [q14(sum(w[i] * c[i][j] for i in range(4))) + ((sum(w[4 + i] * c[i][j] for i in range(4)) >> 14) * STRAIGHT >> 4) for j in (0, 1)]
            t += STRAIGHT
            p = self.place(t, self.way)
            dx, dy = ext[0] - p[0], ext[1] - p[1]
            away = math.isqrt(dx * dx + dy * dy)
            if self.runs[n - 2 & 15] and away >= 64:
                # In a run it skims them: a big one outside of the bend, a smaller one inside
                w = SPLINE[t % KNOT * FINE]
                c = self.around_of(t, self.way)
                vx, vy = (sum(w[4 + i] * c[i][j] for i in range(4)) >> 18 for j in (0, 1))
                r = LESS + self.rnd(LESS_MORE) if n & 1 else BIG + self.rnd(BIG_MORE)
                clear = (r + max(NARROW, (r >> 2) + NARROW_MORE)) * math.isqrt(vx * vx + vy * vy + STEP * STEP) // STEP
                if n & 1:
                    clear = -clear
                self.traps[k] = [p[0] + quotient(dx * clear, away), p[1] + quotient(dy * clear, away), s32(t * STEP), r, False]
            else:
                r = min((away - 830) * 7 >> 3, 1500)
                if r > 260:
                    self.traps[k] = [ext[0], ext[1], s32(t * STEP), r, False]

    def run(self, t):
        """Is step t in a run?"""
        return self.runs[t // KNOT + 1 & 15]

    def busy(self):
        """Are the larger rocks needed for a run?"""
        return self.run(self.now + self.lead) or self.run((self.last - 1) * KNOT)

    def around_of(self, t, way):
        k = t // KNOT
        return [way[(k + i) & 15] for i in range(4)]

    def place(self, t, way, f=0):
        """x and y at step t and f parts"""
        w, c = SPLINE[t % KNOT * FINE + f], self.around_of(t, way)
        return tuple(q14(w[0] * c[0][j] + w[1] * c[1][j] + w[2] * c[2][j] + w[3] * c[3][j]) for j in (0, 1))

    def path(self, t, f=0):
        """The camera's way"""
        a, b, grip = self.place(t, self.soft, f), self.place(t, self.way, f), self.shots[self.shot].grip
        return [u + ((v - u) * grip >> 2) for u, v in zip(a, b)]

    def trail(self):
        """Where the fighter is on the way, a step and parts of it: it falls back
        and catches up in a slow wave."""
        a = (self.wave + self.rate * (self.now - self.began)) & 1023
        self.gap = self.lag + (self.swing * SINE[a] >> 14)
        steps, parts = divmod(self.gap, FINE)
        self.tail = (self.now - steps - 1, FINE - parts) if parts else (self.now - steps, 0)

    def ship(self, who, t, f=0):
        """Place and axes (left, up, nose) of a ship: it banks into its turns."""
        w, c = SPLINE[t % KNOT * FINE + f], self.around_of(t, self.way)
        at = [q14(sum(w[i] * c[i][j] for i in range(4))) for j in (0, 1)] + [s32(t * STEP + f * (STEP // FINE))]
        vx, vy = (sum(w[4 + i] * c[i][j] for i in range(4)) >> 14 for j in (0, 1))
        ax, ay = (sum(w[8 + i] * c[i][j] for i in range(4)) >> 14 for j in (0, 1))
        nose = unit(vx, vy, 16 * STEP)
        b = (926, 1183)[who] + max(ay, -573)
        left = unit(b * nose[2], -ax * nose[2], ax * nose[1] - b * nose[0])
        up = cross(nose, left)
        start, way = self.rolls[who]
        s = t - start
        if 0 <= s < ROLL:
            a = (ROLLS[s * FINE + f] * way) & 1023
            si, co = SINE[a], SINE[a + 256]
            left, up = ([q14(left[i] * co + up[i] * si) for i in range(3)], [q14(up[i] * co - left[i] * si) for i in range(3)])
        return at, [list(left), list(up), list(nose)]

    # ---- Shots --------------------------------------------------------------------
    def other(self, t):
        """Another kind of shot, to begin at step t: in a run one that is made for it"""
        n = len(self.shots)
        new = (self.shot + 1 + self.rnd(n - 1)) % n
        while self.run(t) and (new == self.shot or not self.shots[new].run):
            new = (new - 1) % n
        return new

    def cut(self):
        n = len(self.shots)
        first = self.shot < 0
        self.shot = self.next if PACE > 1 and not first else self.rnd(n) if first else self.other(self.now)
        shot = self.shots[self.shot]
        self.cut_at = self.now + shot.length[0] + self.rnd(shot.length[1])
        if not self.run(self.now):          # a run begins with a cut
            for k in range(2, 9):
                if self.run(self.now + k * KNOT):
                    self.cut_at = min(self.cut_at, ((self.now // KNOT) + k) * KNOT)
                    break
        if PACE > 1:                    # drawn a cut early: its sky gets painted meanwhile
            self.next = self.other(self.cut_at)
        self.lag, self.swing = shot.lag[0] + self.rnd(shot.lag[1]), shot.lag[2]
        self.wave, self.rate = self.rnd(1024), 6 + self.rnd(4)
        self.offset = [o + self.around(j) for o, j in zip(shot.offset, shot.jitter)]
        self.drift = [self.around(d) for d in shot.drift]
        self.began = self.now
        if shot.anchor is None:
            t = self.now + shot.wait
            x, y = self.place(t, self.way)
            self.stand = [x + self.offset[0], y + self.offset[1], s32(t * STEP + self.offset[2])]
        self.flow = [0, 0, 0] if shot.anchor is None else [-(row[2] * STEP) >> 14 for row in shot.view]
        for trap in self.traps:         # all rocks are new
            if trap:
                trap[4] = False
        self.rocks = [Rock(k) for k, count in enumerate(self.casts[shot.meshes].rooms) for _ in range(count)]
        self.look()
        # how long before they are reached the traps have to be set: out of sight
        self.lead = LEAD
        if self.flow[2] <= -ASIDE:
            self.lead = quotient(33000, -self.flow[2]) - (self.now - self.seat) + quotient(self.offset[2], STEP)
        for k in range(1, self.lead // KNOT):
            self.spring(self.now + KNOT * k, True)
        for rock in self.rocks:
            for _ in range(4):
                if not rock.life and (rock.kind == 2 or not self.busy()):
                    self.offer(rock, True)
        self.turn_of = 0

    def look(self):
        """Where the camera is"""
        shot = self.shots[self.shot]
        self.trail()
        if shot.anchor is None:
            self.eye = list(self.stand)
            return
        self.seat, f = self.tail if shot.anchor == Shot.TIE else (self.now - shot.anchor, 0)
        x, y = self.here = self.path(self.seat, f)
        age = self.now - self.began
        d = [o + (v * age >> 4) for o, v in zip(self.offset, self.drift)]
        self.eye = [x + d[0], y + d[1], s32(self.seat * STEP + f * (STEP // FINE) + d[2])]

    def seen(self, at):
        """A place in the view, the DSP's scale; None if too far for 16 bits"""
        d = [s32(p - e) for p, e in zip(at, self.eye)]
        if max(abs(v) for v in d) > 32000:
            return None
        return [sum(v * w for v, w in zip(row, d)) >> 14 for row in self.shots[self.shot].view]

    def on_screen(self, c, r, z, more=0):
        """Is any of a ball in the picture, if it were at distance z?"""
        shot = self.shots[self.shot]
        return abs(c[0]) - (r * shot.wide >> 14) - more < (z * WIDE >> 14) and abs(c[1]) - (r * shot.high >> 14) - more < (z * HIGH >> 14)

    def visible(self, c, r):
        return c is not None and c[2] > -r and c[2] < FAR and self.on_screen(c, r, max(c[2], 1))

    # ---- Rocks --------------------------------------------------------------------
    def offer(self, rock, anywhere=False):
        """Try to give the rock a place where it will come into view."""
        shot, kind = self.shots[self.shot], self.kinds[rock.kind]
        self.stats["tries"] += 1
        r = kind["size"][0] + self.rnd(kind["size"][1])
        z = shot.depth[0] + self.rnd(shot.depth[1])
        flow = self.flow[2]                 # steps until it is there, from out of sight
        ahead = SPARE if abs(flow) < ASIDE else quotient(FAR - z, -flow) if flow < 0 else quotient(z + r, flow)
        ahead = self.rnd(ahead + 1) if anywhere else ahead + 1 + self.rnd(SPARE_MORE)
        if shot.anchor is None:
            ahead = 0
        way = (0, 0)                        # of the camera till then
        if ahead:
            way = [a - b for a, b in zip(self.path(self.seat + ahead), self.here)]
        x, y = (self.around(26000) * z >> 15), (self.around(12000) * z >> 15)
        m = shot.turn
        at = [self.eye[i] + ((m[0][i] * x + m[1][i] * y + m[2][i] * z) >> 14) + (*way, ahead * STEP)[i] for i in range(3)]
        at[2] = s32(at[2])
        self.settle(rock, at, r, anywhere)

    def settle(self, rock, at, r, anywhere, trap=False):
        """Is the place free, off the ships' way (a trap is) and, unless at a cut, out of sight?"""
        c = self.seen(at)
        if c is None or not anywhere and self.visible(c, r):
            return
        limit = r + (r >> 4) + 200
        flow = self.flow
        if abs(flow[2]) >= ASIDE:             # it comes nearer or goes: off the picture while close
            s = quotient((limit - c[2]) << 4, flow[2])
            if flow[2] < 0 and s <= 0:
                return
            if 0 < s < 2560:
                # the camera will have gone sideways as well
                x, y = self.path(min(self.seat + (s >> 4), (self.last - 3) * KNOT))
                x, y, view = x - self.here[0], y - self.here[1], self.shots[self.shot].view
                there = [c[i] + (flow[i] * s >> 4) - ((view[i][0] * x + view[i][1] * y) >> 14) for i in (0, 1)]
                if self.on_screen(there, r, limit, 150):
                    return
        elif c[2] < limit + 300:            # it passes from side to side
            return
        t = self.now + quotient(s32(at[2] - s32(self.now * STEP)), STEP)
        if trap:
            pass
        elif self.now - PASSED < t < (self.last - 3) * KNOT:
            p = self.place(t, self.way)
            dx, dy, gap = at[0] - p[0], at[1] - p[1], r + (r >> 3) + 800
            if dx * dx + dy * dy < gap * gap:
                return
        elif t >= (self.last - 3) * KNOT:
            return
        for other in self.rocks:
            if other.life and max(abs(s32(a - b)) for a, b in zip(at, other.at)) < r + other.r:
                return
        kind = self.kinds[rock.kind]
        rock.at, rock.r, rock.life, rock.shown = at, r, PATIENCE, False
        rock.factor = r * kind["factor"] >> 10
        rock.angle = self.rnd(65536)
        rock.rate = self.around(min(SPIN, SPIN_RIM // r))
        k, first = self.rnd(64), self.rnd(3)
        a = [TURNS[k][3 * c:3 * c + 3] for c in range(3)]
        rock.first = first                  # the column that stays: the axis
        view = self.shots[self.shot].view
        rock.axes = [[dot(row, col) for row in view] for col in a]
        rock.sun = [dot(self.sun, col) for col in a]
        rock.c = c
        self.stats["made"] += 1

    def step(self):
        """60 ms pass."""
        self.now += 1
        if self.now % KNOT == 0:
            self.extend()
        fresh = self.now >= self.cut_at
        if fresh:
            self.cut()
        else:
            self.look()
        self.shoot()
        still = self.shots[self.shot].anchor is None
        for rock in self.rocks:
            if rock.life:
                rock.angle = (rock.angle + rock.rate) & 65535
                rock.c = self.seen(rock.at)
                if self.visible(rock.c, rock.r):
                    rock.shown = True
                elif rock.shown:
                    rock.life = 0
                else:
                    rock.life -= 1
        if fresh or still:
            return
        self.spring(self.now + self.lead, False)
        for _ in range(2):
            rock = self.rocks[self.turn_of]
            self.turn_of = (self.turn_of + 1) % len(self.rocks)
            if not rock.life and (rock.kind == 2 or not self.busy()):
                self.offer(rock)

    def spring(self, t, anywhere):
        """What stands where the X-wing would fly at step t without the next turn"""
        k = (t - TRAP) // KNOT + 3 & 15
        trap = self.traps[k]
        if trap is None or trap[4]:
            return
        if self.seen(trap) is None:         # not yet
            return
        p = self.place((t - TRAP) // KNOT * KNOT + TRAP, self.way)
        for _ in range(TRIES):
            for rock in self.rocks:
                if not rock.life and (rock.kind == 1 or rock.kind == 0 and trap[3] > 700):
                    break
            else:
                return
            self.stats["traps"] += 1
            self.settle(rock, trap[:3], trap[3], anywhere, True)
            if rock.life:
                trap[4] = True
                self.stats["trap_made"] += 1
                return
            for i, v in enumerate(p):       # further away from the ships' way
                trap[i] += (trap[i] - v) >> 3

    # ---- The fighter's guns ---------------------------------------------------------
    def shoot(self):
        for k, b in enumerate(self.bolts):
            if b:
                b["age"] += 1
                if b["age"] >= BOLT_LIFE:
                    self.bolts[k] = None
                else:
                    b["at"] = [s32(p + v) for p, v in zip(b["at"], b["way"])]
        if self.now < self.fire_at:
            return
        at, axes = self.ship(1, *self.tail)
        if not self.second:                 # two barrels, one after the other
            a = self.rnd(1024)
            self.miss = [SINE[a + 256] * 270 >> 14, SINE[a] * 270 >> 14]
        gun = [(-35, 35)[self.second], -90, 280]
        at = [s32(p + ((axes[0][i] * gun[0] + axes[1][i] * gun[1] + axes[2][i] * gun[2]) >> 14) + (0, 40, 0)[i]) for i, p in enumerate(at)]
        # They need 3/8 of the way between the ships; the X-wing has turned a little by then.
        t = self.now + max(0, self.gap * 3 // (8 * FINE) - 4)
        goal = self.place(t, self.way)
        aim = unit(goal[0] + self.miss[0] - at[0], goal[1] + self.miss[1] - at[1], s32(t * STEP - at[2]))
        left = unit(aim[2], 0, -aim[0])
        self.bolts[self.next_bolt] = dict(at=at, age=0, way=[v * BOLT_STEP >> 14 for v in aim], axes=[list(left), list(cross(aim, left)), list(aim)])
        self.next_bolt = (self.next_bolt + 1) & (BOLTS - 1)
        self.second = not self.second
        if self.second:
            self.fire_at = self.now + 1
        elif self.salvo:
            self.salvo -= 1
            self.fire_at = self.now + SALVO
        else:
            self.salvo = self.rnd(4)
            self.fire_at = self.now + PAUSE + self.rnd(PAUSE_MORE)

    # ---- A picture --------------------------------------------------------------------
    HIDDEN = [NO_Z] + [0] * 11

    def matrix(self, move, columns, factor=None):
        """The DSP's words: columns are an object's axes in the view."""
        if factor is None:
            c = [[v >> 1 for v in col] for col in columns]
        else:
            c = [[q14(v * factor) for v in col] for col in columns]
        return [move[2], c[0][2], c[1][2], c[2][2], move[0], c[2][0], c[0][0], c[1][0], move[1], c[0][1], c[1][1], c[2][1]]

    def body(self, at, axes):
        c = self.seen(at)
        if c is None:
            return self.HIDDEN
        view = self.shots[self.shot].view
        return self.matrix(c, [[dot(row, axis) for row in view] for axis in axes])

    def picture(self):
        """Matrices, light levels (a list per object) and dust of this step."""
        shot = self.shots[self.shot]
        cast = self.casts[shot.meshes]
        matrices, levels = [], []
        for who, t in ((0, (self.now, 0)), (1, self.tail)):
            at, axes = self.ship(who, *t)
            if who:
                at[1] += 40
            matrices.append(self.body(at, axes))
            sun = [dot(self.sun, axis) for axis in axes]
            row = []
            for n, count in cast.normals[who]:
                row += [LEVEL[((n[0] * sun[0] + n[1] * sun[1] + n[2] * sun[2]) >> 21) + 128]] * count
            levels.append(row)
        for rock in self.rocks:
            kind = self.kinds[rock.kind]
            if not rock.life or rock.c is None or rock.c[2] >= FAR or not rock.shown:
                matrices.append(self.HIDDEN)
                levels.append(None)
                continue
            factor = rock.factor
            if rock.c[2] > GROWN:
                g = quotient((FAR - rock.c[2]) << 14, FAR - GROWN)
                factor = q14(factor * q14(g * (2 * ONE - g)))
            a = rock.angle >> 6
            si, co = SINE[a], SINE[a + 256]
            i, j = [(1, 2), (2, 0), (0, 1)][rock.first]
            col, sun = [None] * 3, [0] * 3
            col[rock.first], sun[rock.first] = rock.axes[rock.first], rock.sun[rock.first]
            col[i] = [q14(p * co + q * si) for p, q in zip(rock.axes[i], rock.axes[j])]
            col[j] = [q14(q * co - p * si) for p, q in zip(rock.axes[i], rock.axes[j])]
            sun[i] = q14(rock.sun[i] * co + rock.sun[j] * si)
            sun[j] = q14(rock.sun[j] * co - rock.sun[i] * si)
            matrices.append(self.matrix(rock.c, col, factor))
            levels.append(kind["levels"][cell_of(*sun)])
        for b in self.bolts:
            matrices.append(self.body(b["at"], b["axes"]) if b else self.HIDDEN)
        matrices.append(matrices[0])
        return dict(shot=self.shot, matrices=matrices, levels=levels, dust=self.dust())

    def dust(self):
        """Streaks from where grains were half a step ago: place in the picture
        and shade."""
        out, view, flow = [], self.shots[self.shot].view, self.flow
        half = [v >> 1 for v in flow]
        for m in self.motes:
            p = [((m[i] - self.eye[i]) & (BOX[i] - 1)) - BOX[i] // 2 for i in range(3)]
            a = [sum(v * w for v, w in zip(row, p)) >> 14 for row in view]
            b = [v - w for v, w in zip(a, half)]
            if min(a[2], b[2]) < 200 or abs(a[0]) >= a[2] or abs(b[0]) >= b[2] or abs(a[1]) >= a[2] or abs(b[1]) >= b[2]:
                continue
            ax, ay, bx, by = (quotient(v, z) for v, z in ((a[0] * ACROSS, a[2]), (a[1] * 1000, a[2]), (b[0] * ACROSS, b[2]), (b[1] * 1000, b[2])))
            dx, dy = bx - ax, by - ay
            far = max(abs(dx), abs(dy), 1)
            steps = min(7 if WIDTH == 256 else 15, far)
            dx, dy = quotient(dx << 7, far), quotient(dy << 7, far)
            shade = min(a[2] >> 8, 15)
            x, y = ((ax + WIDTH // 2) << 7) + 64, ((ay + HEIGHT // 2) << 7) + 64
            for _ in range(steps + 1):
                if 0 <= x < WIDTH << 7 and 0 <= y < HEIGHT << 7:
                    place = (y >> 7) * WIDTH + (x >> 7)
                    out += [(place, shade)] if WIDTH == 256 else [(place & ~1, shade), (place | 1, shade)]
                x, y = x + dx, y + dy
        return out
