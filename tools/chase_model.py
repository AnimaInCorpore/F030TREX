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
from fractions import Fraction

import numpy as np

STEP = 312                  # cm along z in a step: 52 m/s
KNOT = 16                   # steps between control points: how fast they swerve
POINTS, SWAY = 6, 1.2       # so many control points matter at a time: how smoothly; and the way goes as
                            # far to the sides as this makes of them
FINE = 52                   # parts of a step, 6 cm each, for the fighter's distance
AHEAD, RING = 15, 32        # control points known in advance, and kept
FAR, GROWN = 30000, 12000   # what comes from afar grows in between, slowly at first, as if it came from
AFAR = 25500                # much further away: that is what is not in sight before this distance
SKY = 5000                  # so much earlier before the pilots: the DSP sorts by depth, and their sky is a mesh
SKY_AT, STARS_MOST = 31000, 160         # that far away, cm; most stars in a picture
NO_Z = -30000               # behind every camera
ONE = 16384
ROLL, TILT = 34, 60         # steps a swing to the side and back takes; how far, of 1024 a turn
LIFT = 1250, 1600           # how little the ships bank into their turns
WILD = True                 # the X-wing swings aside when it is shot at, and rocks come closer
BOLT_LIFE, BOLT_STEP, BOLTS = 17, 1140, 4
SALVO, PAUSE, PAUSE_MORE = 8, 15, 19    # steps between pairs of bolts, and rows of them
STRAIGHT, TRAP = 22, 6      # steps it flies straight on into a trap; those of the interval
RUN, RUN_MORE = 4, 2        # pairs of control points in a run between big rocks; any more
SWERVE, SWERVE_MORE = 2300, 800         # how far to the sides those lie, cm
NARROW, NARROW_MORE = 700, 480          # cm from the way to the rocks' surface there: at least; and 1/4 radius
TRIES = 5                   # places tried for a rock at once, each further out
BIG, BIG_MORE, LESS, LESS_MORE = 4500, 2500, 1500, 900  # radii outside of a bend, and inside
TRAP_MOST = 3000            # and where it does not run
# Now and then a rock lies right in the way, and the ships pass it on different sides
SPLIT, SPLIT_MORE = 18, 18  # control points between two of those; any more
SPLIT_R = (3800, 1400), (3000, 900)     # its radius, and with a camera that goes along with a ship
SPLIT_SEES = 48             # the camera that waits for them stands so many steps behind it
SPLIT_NEAR, SPLIT_FAR = (17, 500), (26, 700)    # control points beside it: 1/16 radius, cm; the ship's with that camera
LEAD = 24                   # steps a trap is set ahead if it does not come from afar
SPARE, SPARE_MORE = 32, 16  # steps ahead for rocks that pass from side to side; any more
PATIENCE, PASSED = 133, 53  # steps a rock waits unseen; until the ships' way is free again
SPIN, SPIN_RIM = 814, 312928        # most of a rock's turn in a step, and at the rim
ASIDE = 75                  # cm a step: slower ones pass from side to side
# Sounds: levels are 1.25 dB apart, four to twice the distance, three for the ships, which
# are as loud as they get at 20 m; a rock at 7.  What reaches SILENT is off
SOUND_NEAR, SOUND_ROCK, SOUND_ZING, SILENT = 44, 38, 33, 24
SOUND_HULL = 4                  # what a cockpit takes off the other ship's engines
SOUND_REACH, ZING_REACH = 3000, 1200    # cm to a rock's surface, to a bolt's way
SOUND_BIG = 2000                        # radius of a big one
SOUND_GAP = 4                           # steps from rock to rock
DROID_NEAR, DROID_WAIT, DROID_MORE = 4, 110, 160        # level of the X-wing; steps between its droid's words
MOTES, BOX = 34, (4096, 2048, 4096)
M32 = 0xFFFFFFFF
# The picture: columns, rows, columns and rows of the DSP's projection at distance 1,
# rows of a lens of 1; and model steps per picture.  A lens of 1 is .48 * ACROSS columns, 192: so
# a pixel is 1.17 rows wide, as the Videl's timing makes it on RGB/TV
WIDTH, HEIGHT, ACROSS, LENS, PACE = 256, 136, 400, 225, 1


def s32(v):
    return ((v + 0x80000000) & M32) - 0x80000000


def word(v):
    assert -32768 <= v <= 32767, v
    return v


# ---- Tables -------------------------------------------------------------------
def spline():
    """Per part of a step between two control points: weights for the place (14 bits), 16 x the
    way in a step, and for the bank the bend."""
    degree = POINTS - 1

    def weight(x, times):
        """The B-spline at x, 0..POINTS, or so many times its derivative"""
        n = degree - times
        return sum((-1) ** j * math.comb(POINTS, j) * (x - j) ** n for j in range(POINTS + 1) if x > j) / math.factorial(n)
    out = []
    for f in range(KNOT * FINE):
        u = Fraction(f, KNOT * FINE)
        p, v, a = ([float(weight(u + degree - i, k)) for i in range(POINTS)] for k in range(3))
        rows = []
        for w, scale in ((p, ONE * SWAY), (v, ONE * SWAY * 16 / KNOT), (a, ONE * SWAY / 4)):
            whole = [round(c * scale) for c in w]
            whole[POINTS // 2 - 1] += round(sum(w) * scale) - sum(whole)    # they add up
            rows += whole
        out.append(rows)
    return out


def rolls():
    """Never all the way round: a fighter that turns over looks as if it had been hit."""
    return [round(math.sin(math.pi * k / (ROLL * FINE)) ** (3 if WILD else 2) * TILT) for k in range(ROLL * FINE)]


SPLINE, ROLLS = spline(), rolls()
SINE = [round(math.sin(k * math.pi / 512) * ONE) for k in range(1280)]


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


def weigh(w, what, c, j):
    """Place, way or bend from a row of weights and the control points' coordinate j"""
    return sum(w[what * POINTS + i] * c[i][j] for i in range(POINTS)) >> 14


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
    run: 1 if it is one for the runs between big rocks, and for where the ships part 2 if
    they may both pass close to the rock, 4 if not the fighter, 8 if not the X-wing; pilot: 1 if the camera is the
    X-wing's pilot, 2 the TIE's: their own ship is not drawn but part of the backdrop,
    and glass says of each pixel if it is seen through a window (None: all are).  A
    pilot's view turns with the ship; turn is only what the rocks are placed by."""
    TIE = 32767

    def __init__(self, turn, lens, anchor, offset, jitter, drift, grip, length, depth, meshes, plate, lag, wait=0, run=0, pilot=0):
        self.lens, self.anchor, self.offset, self.jitter, self.drift = lens, anchor, offset, jitter, drift
        self.grip, self.length, self.depth, self.meshes, self.plate, self.lag, self.wait = grip, length, depth, meshes, plate, lag, wait
        self.run, self.pilot, self.glass = run, pilot, None
        turn = np.asarray(turn, float)
        self.turn = [[int(v) for v in row] for row in np.rint(turn * (ONE - 1)).astype(int)]
        scale = np.array([.48 * lens, LENS * lens / 1000, 1])       # to the DSP's projection
        self.view = [[int(v) for v in row] for row in np.rint(turn * scale[:, None] * (ONE - 1)).astype(int)]
        # a rock's radius in the view's x and y
        self.wide, self.high = round(scale[0] * ONE), round(scale[1] * ONE)


class Director:
    """What there is to hear with a picture (TREX/ps1/chase_sound.s): the engines'
    levels and sides, and events, each (group, number, level, side, voice or -1)."""
    COUNTS = dict(LASER=6, XPASS=3, TPASS=3, DIVE=2, BIG=3, SMALL=3, ZING=5, DROID=7)

    def __init__(self, chase):
        self.chase, self.random = chase, chase.random ^ 0x5A5A5A5A
        ms = 60 if PACE == 1 else 50            # steps till those are at their loudest
        self.PASS_LEAD, self.ROCK_LEAD = 900 // ms, 480 // ms
        self.fired, self.was, self.began = False, chase.now, -1
        self.last = dict.fromkeys(self.COUNTS, 0)
        self.passed = [True, True]
        self.rock_at, self.dive_at, self.droid_at = 0, -1000, chase.now + DROID_WAIT
        self.ahead = [0] * BOLTS

    def rnd(self, n):
        self.random = (self.random * 1664525 + 1013904223) & M32
        return (self.random >> 16) * n >> 16

    @staticmethod
    def far(c):
        """Distance of a place in the view, roughly: that has other scales than the world"""
        a = [abs(c[0]) << 1, abs(c[1]) << (2 if PACE == 1 else 1), abs(c[2])]
        return (max(a) + sum(a)) >> 1

    @staticmethod
    def level(d, near):
        """Four per octave"""
        d = max(d, 4)
        e = d.bit_length() - 1
        return min(max(4 * e + (d >> e - 2 & 3) - near, 0), SILENT)

    @staticmethod
    def side(c, d):
        """0 left .. 4 right"""
        x = abs(c[0]) << 1
        k = 0 if x * 8 < d * 3 else 1 if x * 4 < d * 3 else 2
        return 2 + k if c[0] > 0 else 2 - k

    def event(self, group, level, side, voice=-1):
        n = self.COUNTS[group]
        if not n or level >= SILENT or len(self.events) == 4:
            return
        k = self.last[group] = (self.last[group] + 1 + (self.rnd(n - 1) if n > 1 else 0)) % n
        self.events.append((group, k, level, side, voice))

    def picture(self):
        """After the steps for a picture"""
        c = self.chase
        self.events = []
        shot = c.shots[c.shot]
        steps, self.was = c.now - self.was, c.now
        fresh, self.began = c.began != self.began, c.began
        engines = []
        for who, t in ((0, (c.now, 0)), (1, c.tail)):
            if shot.pilot == who + 1:           # all around
                engines.append((0, 2))
                continue
            at = c.ship(who, *t)[0]
            if who:
                at[1] += 40
            s = c.seen(at, c.view)
            if s:
                d = self.far(s)
                level = self.level(d, SOUND_NEAR)
                level = level - (level >> 2) + (SOUND_HULL if shot.pilot else 0)
                engines.append((min(level, SILENT), self.side(s, d)))
            else:
                engines.append((SILENT, 2))
        # They tear past the camera that stands
        if shot.anchor is None:
            if fresh:
                self.passed = [False, False]
            for who, t in ((0, c.now), (1, c.tail[0])):
                if not self.passed[who] and t >= c.passes - self.PASS_LEAD:
                    self.passed[who] = True
                    self.event(("XPASS", "TPASS")[who], 0, 2, who)
        level, side = engines[1]
        if self.fired:
            self.fired = False
            self.event("LASER", level, side)
        start = c.rolls[1][0]
        if start != self.dive_at and start <= c.tail[0] < start + ROLL:
            self.dive_at = start
            self.event("DIVE", level, side)
        # Rocks, so many steps before they are nearest
        flow = [c.flow[0] << 1, c.flow[1] << (2 if PACE == 1 else 1), c.flow[2]]
        pace = sum(v * v for v in flow)
        if not fresh and pace and c.now >= self.rock_at:
            for rock in c.rocks:
                if not rock.life or rock.c is None:
                    continue
                p = [rock.c[0] << 1, rock.c[1] << (2 if PACE == 1 else 1), rock.c[2]]
                if max(map(abs, p)) > 6000:
                    continue
                ahead = sum(v * w for v, w in zip(p, flow)) + self.ROCK_LEAD * pace
                if not 0 <= ahead < steps * pace:
                    continue
                n = [v + self.ROCK_LEAD * w for v, w in zip(rock.c, c.flow)]
                d = self.far(n)
                if d - rock.r >= SOUND_REACH:
                    continue
                self.event("BIG" if rock.r >= SOUND_BIG else "SMALL", self.level(max(d - rock.r, 0), SOUND_ROCK), self.side(n, d))
                self.rock_at = c.now + SOUND_GAP
                break
        # Bolts that go by
        for k, b in enumerate(c.bolts):
            s = c.seen(b["at"], c.view) if b else None
            if s is None or fresh:
                self.ahead[k] = 0
                continue
            sign = 1 if s[2] >= 0 else -1
            if self.ahead[k] == -sign and b["age"] > 2:         # its own shot is loud enough
                d = self.far([s[0], s[1], 0])
                if d < ZING_REACH:
                    self.event("ZING", self.level(d, SOUND_ZING), self.side(s, d))
            self.ahead[k] = sign
        # The droid behind the pilot has its say
        if engines[0][0] < DROID_NEAR and c.now >= self.droid_at and shot.anchor is not None:
            self.droid_at = c.now + DROID_WAIT + self.rnd(DROID_MORE)
            self.event("DROID", 2, engines[0][1])
        return dict(engines=engines, fresh=fresh, pilot=shot.pilot, events=self.events)


WIDE, HIGH = round(128 / 400 * ONE), round(68 / 1000 * ONE)     # half the picture at distance 1


def hires():
    """The same view at 640 x 256, interlaced: a pixel is .923 rows wide."""
    global WIDTH, HEIGHT, ACROSS, LENS, PACE, HIGH, BIG, BIG_MORE, LESS, LESS_MORE
    global TRAP_MOST, POINTS, SWAY, LIFT, KNOT, AHEAD, ROLL, TILT, WILD, STRAIGHT, TRAP, SPLINE, ROLLS
    global SPLIT_NEAR, SPLIT_FAR
    WIDTH, HEIGHT, ACROSS, LENS, PACE = 640, 256, 1000, 443, 2
    # The flight as it was: larger rocks and faster turns are not measured there
    BIG, BIG_MORE, LESS, LESS_MORE, TRAP_MOST = 1200, 1000, 600, 500, 1500
    KNOT, AHEAD, ROLL, TILT, WILD, STRAIGHT, TRAP = 21, 13, 27, 70, False, 29, 8
    POINTS, SWAY, LIFT = 4, 1, (926, 1183)
    SPLIT_NEAR, SPLIT_FAR = (20, 600), (31, 840)        # as far away as there: this spline has no SWAY
    SPLINE, ROLLS = spline(), rolls()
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
    def __init__(self, shots, casts, kinds, sun, motes, seed=1, late=0, stars=()):
        """stars: for the pilots' sky, that turns: groups with a middle, how far that may be
        from straight ahead (as a cosine) and its stars, directions (14 bits) and colours"""
        self.shots, self.casts, self.kinds, self.motes, self.stars = shots, casts, kinds, motes, stars
        self.seats = any(shot.pilot for shot in shots)
        self.sun = [round(v * (ONE - 1)) for v in sun]
        self.random = seed & M32
        self.ways = [[(0, 0)] * RING for _ in range(2)]     # control points: the X-wing's, the fighter's
        self.softs = [[(0, 0)] * RING for _ in range(2)]    # and the same with the bends cut
        self.way = self.ways[0]
        self.traps = [None] * RING           # a rock where it would have flown on: x, y, z, radius, is it there
        self.runs = [0] * RING               # control points of a run: 1, or where the ships part: 2
        self.block, self.block_at, self.rest = [0, 0, 0, 0, True], -1000, SPLIT     # the rock there, as a trap; when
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
        self.sound = Director(self)
        self.lit, self.lit_shot, self.lights = 0, -1, [None, None]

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
            if self.rest <= 0:
                self.part()
        self.rest -= 1
        self.figure_left -= 1
        self.side = -self.side
        n = self.last + 1
        other = None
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
        elif self.figure == 6:              # straight at a rock, round it on two sides, and on together
            x, y = self.block[:2]
            if self.figure_left < 2:
                x, y = self.around(700), self.around(400)
            elif self.figure_left >= 6:
                pass
            elif self.figure_left == 2 and not self.sees:
                x, y = self.around(700), self.around(400)
            else:
                other = x + self.away[1][0], y + self.away[1][1]
                x, y = x + self.away[0][0], y + self.away[0][1]
        else:                               # a breath
            x, y = self.around(700), self.around(400)
        k = n & RING - 1
        self.last = n
        self.runs[k] = max(self.figure - 4, 0)
        for way, soft, point in zip(self.ways, self.softs, ((x, y), other or (x, y))):
            way[k] = point
            a, b, c = way[k - 2], way[k - 1], way[k]
            soft[k - 1] = tuple((a[i] + 2 * b[i] + c[i]) >> 2 for i in (0, 1))
        if self.rnd(5) == 0:                # somebody swings on the way there
            who = self.rnd(3) >> 1
            if self.now > self.rolls[who][0] + ROLL + 3 * KNOT:
                self.swing_to(who, (n - 6) * KNOT, self.side)
        # Had it flown on straight, up to a place in the last interval that is known
        t = (n - POINTS + 1) * KNOT + TRAP - STRAIGHT
        assert t % KNOT == 0
        self.traps[k] = None
        if n >= 6 and abs(t + STRAIGHT - self.block_at) > 4 * KNOT:         # not where they part
            c = self.around_of(t, self.way)
            w = SPLINE[0]
            ext = [weigh(w, 0, c, j) + (weigh(w, 1, c, j) * STRAIGHT >> 4) for j in (0, 1)]
            t += STRAIGHT
            p = self.place(t, self.way)
            dx, dy = ext[0] - p[0], ext[1] - p[1]
            away = math.isqrt(dx * dx + dy * dy)
            if self.runs[n - POINTS // 2 & RING - 1] == 1 and away >= 64:
                # In a run it skims them: a big one outside of the bend, a smaller one inside
                w = SPLINE[t % KNOT * FINE]
                c = self.around_of(t, self.way)
                vx, vy = (weigh(w, 1, c, j) >> 4 for j in (0, 1))
                r = LESS + self.rnd(LESS_MORE) if n & 1 else BIG + self.rnd(BIG_MORE)
                clear = (r + max(NARROW, (r >> 2) + NARROW_MORE)) * math.isqrt(vx * vx + vy * vy + STEP * STEP) // STEP
                if n & 1:
                    clear = -clear
                self.traps[k] = [p[0] + quotient(dx * clear, away), p[1] + quotient(dy * clear, away), s32(t * STEP), r, False]
            else:
                r = min((away - 830) * 7 >> 3, TRAP_MOST)
                if r > 260:
                    self.traps[k] = [ext[0], ext[1], s32(t * STEP), r, False]

    def part(self):
        """The next points lead to a rock in the way, which the ships pass on different sides"""
        self.figure, self.figure_left, self.rest = 6, 8, 8 + SPLIT + self.rnd(SPLIT_MORE)
        # Who will see it: one that waits or sits in a ship; or the camera that goes with the fighter, or the X-wing's
        # (without the pilots' seats only one shot would be left for the first case; it is good for the others too)
        self.sees = max(self.rnd(4) - 1, 0) if self.seats else 1 + self.rnd(2)
        r = SPLIT_R[self.sees > 0][0] + self.rnd(SPLIT_R[self.sees > 0][1])
        side, self.away = self.rnd(2) * 512, []
        for camera in 2, 1:
            a, b = SPLIT_FAR if self.sees == camera else SPLIT_NEAR
            far, a = (r * a >> 4) + b, (side + self.around(40)) & 1023
            self.away.append((q14(SINE[a + 256] * far), q14(SINE[a] * far)))
            side += 512
        # Halfway between the points in which they are apart, the third to the fifth or sixth
        self.block_at = (self.last + 5 - POINTS // 2) * KNOT + (TRAP if self.sees else 0)
        self.block = [self.around(400), self.around(300), s32(self.block_at * STEP), r, False]

    def swing_to(self, who, start, way):
        """A ship swings aside from step start: out of the bank it will be in, or it might turn over"""
        self.rolls[who] = [-1000, 1]
        if WILD and start >= 0:
            way = 1 if self.ship(who, start + ROLL // 2)[1][0][1] < 0 else -1
        self.rolls[who] = [start, way]

    def run(self, t):
        """Is step t in a run?"""
        return self.runs[t // KNOT + POINTS // 2 - 1 & RING - 1]

    def busy(self, kind):
        """Are the rocks of this kind needed for a run, or the large ones where the ships part?"""
        needs = self.run(self.now + self.lead), self.runs[self.last & RING - 1]
        return kind < 2 and (1 in needs or kind == 0 and 2 in needs)

    def around_of(self, t, way):
        k = t // KNOT
        return [way[(k + i) & RING - 1] for i in range(POINTS)]

    def place(self, t, way, f=0):
        """x and y at step t and f parts"""
        w, c = SPLINE[t % KNOT * FINE + f], self.around_of(t, way)
        return tuple(weigh(w, 0, c, j) for j in (0, 1))

    def path(self, t, f=0):
        """The camera's way"""
        shot = self.shots[self.shot]
        who, grip = shot.anchor == Shot.TIE, shot.grip
        a, b = self.place(t, self.softs[who], f), self.place(t, self.ways[who], f)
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
        w, c = SPLINE[t % KNOT * FINE + f], self.around_of(t, self.ways[who])
        at = [weigh(w, 0, c, j) for j in (0, 1)] + [s32(t * STEP + f * (STEP // FINE))]
        vx, vy = (weigh(w, 1, c, j) for j in (0, 1))
        ax, ay = (weigh(w, 2, c, j) for j in (0, 1))
        nose = unit(vx, vy, 16 * STEP)
        b = LIFT[who] + max(ay, -573)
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
        fit = self.run(t)
        if not self.seats:                  # past the rock any shot will do
            fit &= 1
        if self.parting(t):                 # one for which the ships keep far enough away
            fit = 2 << self.sees
        for _ in range(n):
            if not fit or new != self.shot and self.shots[new].run & fit:
                return new
            new = (new - 1) % n
        return self.shot                    # there is no other

    def parting(self, t):
        """Is step t just before the ships part, or as near to it as no cut comes in between?"""
        return 0 < self.block_at - t <= 4 * KNOT + TRAP

    def cut(self):
        n = len(self.shots)
        first = self.shot < 0
        self.shot = self.next if PACE > 1 and not first else self.rnd(n) if first else self.other(self.now)
        shot = self.shots[self.shot]
        self.cut_at = self.now + shot.length[0] + self.rnd(shot.length[1])
        now = self.run(self.now)            # a run begins with a cut
        for k in range(2, AHEAD - 4):
            if self.run(self.now + k * KNOT) not in (0, now):
                self.cut_at = min(self.cut_at, ((self.now // KNOT) + k) * KNOT)
                break
        apart = self.parting(self.now)
        if apart:                       # till they are together again
            self.cut_at = self.block_at + (POINTS // 2 + 1) * KNOT + TRAP + self.rnd(KNOT)
            if shot.anchor is None and self.seats:
                self.cut_at += 20       # both come by close to it
        if PACE > 1:                    # drawn a cut early: its sky gets painted meanwhile
            self.next = self.other(self.cut_at)
        self.lag, self.swing = shot.lag[0] + self.rnd(shot.lag[1]), shot.lag[2]
        self.wave, self.rate = self.rnd(1024), 6 + self.rnd(4)
        self.offset = [o + self.around(j) for o, j in zip(shot.offset, shot.jitter)]
        self.drift = [self.around(d) for d in shot.drift]
        self.began = self.now
        if shot.anchor is None:
            t = self.block_at + SPLIT_SEES if apart else self.now + shot.wait
            self.passes = t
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
        self.block[4] = False
        if apart:
            self.bar(True)
        for k in range(1, self.lead // KNOT):
            self.spring(self.now + KNOT * k, True)
        for rock in self.rocks:
            for _ in range(4):
                if not rock.life and not self.busy(rock.kind):
                    self.offer(rock, True)
        self.turn_of = 0

    def look(self):
        """Where the camera is"""
        shot = self.shots[self.shot]
        self.view = shot.view
        self.trail()
        if shot.anchor is None:
            self.eye = list(self.stand)
            return
        self.seat, f = self.tail if shot.anchor == Shot.TIE else (self.now - shot.anchor, 0)
        x, y = self.here = self.path(self.seat, f)
        age = self.now - self.began
        d = [o + (v * age >> 4) for o, v in zip(self.offset, self.drift)]
        self.eye = [x + d[0], y + d[1], s32(self.seat * STEP + f * (STEP // FINE) + d[2])]
        if shot.pilot:
            _, (left, up, nose) = self.ship(shot.pilot - 1, self.seat, f)
            self.view = [[-(v * shot.wide >> 14) for v in left], [-(v * shot.high >> 14) for v in up], nose]

    def seen(self, at, view=None):
        """A place in the view, the DSP's scale; None if too far for 16 bits"""
        d = [s32(p - e) for p, e in zip(at, self.eye)]
        if max(abs(v) for v in d) > 32000:
            return None
        return [sum(v * w for v, w in zip(row, d)) >> 14 for row in view or self.shots[self.shot].view]

    def on_screen(self, c, r, z, more=0):
        """Is any of a ball in the picture, if it were at distance z?"""
        shot = self.shots[self.shot]
        return abs(c[0]) - (r * shot.wide >> 14) - more < (z * WIDE >> 14) and abs(c[1]) - (r * shot.high >> 14) - more < (z * HIGH >> 14)

    def visible(self, c, r):
        """Is it in the picture, or could a pilot turn so that it is?"""
        return c is not None and c[2] > -r and c[2] < FAR and (self.shots[self.shot].pilot or self.on_screen(c, r, max(c[2], 1)))

    # ---- Rocks --------------------------------------------------------------------
    def offer(self, rock, anywhere=False):
        """Try to give the rock a place where it will come into view."""
        shot, kind = self.shots[self.shot], self.kinds[rock.kind]
        self.stats["tries"] += 1
        r = kind["size"][0] + self.rnd(kind["size"][1])
        z = shot.depth[0] + self.rnd(shot.depth[1])
        if WILD:                            # that is its surface: so there is room for large ones
            z += r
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
                x, y = self.path(min(self.seat + (s >> 4), (self.last - POINTS + 1) * KNOT))
                x, y, view = x - self.here[0], y - self.here[1], self.shots[self.shot].view
                there = [c[i] + (flow[i] * s >> 4) - ((view[i][0] * x + view[i][1] * y) >> 14) for i in (0, 1)]
                # (from the seats, that of the rock between the ships is: they turn away from it)
                if not (trap == 2 and self.shots[self.shot].pilot) and self.on_screen(there, r, limit, 150):
                    return
        elif c[2] < limit + 300:            # it passes from side to side
            return
        t = self.now + quotient(s32(at[2] - s32(self.now * STEP)), STEP)
        if trap:
            pass
        elif self.now - PASSED < t < (self.last - POINTS + 1) * KNOT:
            gap, ways = r + (r >> 3) + 800, 1
            if abs(t - self.block_at) < 5 * KNOT:       # they part there: that is steep
                gap, ways = gap + (r >> 3) + 600, 2
            for way in self.ways[:ways]:
                p = self.place(t, way)
                dx, dy = at[0] - p[0], at[1] - p[1]
                if dx * dx + dy * dy < gap * gap:
                    return
        elif t >= (self.last - POINTS + 1) * KNOT:
            return
        if not trap and max(abs(s32(a - b)) for a, b in zip(at, self.block)) < r + self.block[3]:
            return                          # there will be the one between the ships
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
        shot = self.shots[self.shot]
        rock.axes = a if shot.pilot else [[dot(row, col) for row in shot.view] for col in a]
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
                    if not rock.shown:
                        rock.grows = rock.c[2] > AFAR - (SKY if self.shots[self.shot].pilot else 0)
                    rock.shown = True
                elif rock.shown:
                    rock.life = 0
                else:
                    rock.life -= 1
        if fresh or still:
            return
        self.spring(self.now + self.lead, False)
        if not self.block[4] and self.now < self.block_at <= self.now + self.lead:
            self.bar(False)
        for _ in range(2):
            rock = self.rocks[self.turn_of]
            self.turn_of = (self.turn_of + 1) % len(self.rocks)
            if not rock.life and not self.busy(rock.kind):
                self.offer(rock)

    def spring(self, t, anywhere):
        """What stands where the X-wing would fly at step t without the next turn"""
        k = (t - TRAP) // KNOT + POINTS - 1 & RING - 1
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

    def bar(self, anywhere):
        """The rock between the ships' ways"""
        for rock in self.rocks:
            if not rock.life and rock.kind == 0:
                self.settle(rock, self.block[:3], self.block[3], anywhere, 2)
                self.block[4] = rock.life > 0
                return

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
        if not self.second and self.now > self.block_at - 2 * KNOT and self.tail[0] < self.block_at + 2 * KNOT:
            return                          # the rock is between them
        at, axes = self.ship(1, *self.tail)
        if not self.second:                 # two barrels, one after the other
            self.sound.fired = True
            a = self.rnd(1024)
            self.miss = [SINE[a + 256] * 270 >> 14, SINE[a] * 270 >> 14]
            # The X-wing swings out of their way, but not each time: somebody sits in there
            if WILD and self.now > self.rolls[0][0] + ROLL + 3 * KNOT:
                self.swing_to(0, self.now, 1)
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
        c = self.seen(at, self.view)
        if c is None:
            return self.HIDDEN
        return self.matrix(c, [[dot(row, axis) for row in self.view] for axis in axes])

    def picture(self):
        """Matrices, light levels (a list per object) and dust of this step."""
        shot = self.shots[self.shot]
        cast = self.casts[shot.meshes]
        matrices, levels = [], []
        fresh, self.lit_shot = self.lit_shot != self.began, self.began
        self.lit = 1 - self.lit         # the ships' light is new in turn
        for who, t in ((0, (self.now, 0)), (1, self.tail)):
            at, axes = self.ship(who, *t)
            if who:
                at[1] += 40
            if shot.pilot == who + 1:
                matrices.append(self.HIDDEN)
                levels.append(None)
                continue
            matrices.append(self.body(at, axes))
            if not fresh and who != self.lit:
                levels.append(self.lights[who])
                continue
            sun = [dot(self.sun, axis) for axis in axes]
            row = []
            for n, count in cast.normals[who]:
                row += [LEVEL[((n[0] * sun[0] + n[1] * sun[1] + n[2] * sun[2]) >> 21) + 128]] * count
            levels.append(row)
            self.lights[who] = row
        for rock in self.rocks:
            kind = self.kinds[rock.kind]
            if not rock.life or rock.c is None or rock.c[2] >= FAR or not rock.shown:
                matrices.append(self.HIDDEN)
                levels.append(None)
                continue
            factor, c, far = rock.factor, rock.c, 0
            if shot.pilot:              # it is as far as in the other shots, but the sky is nearer
                c, far = self.seen(rock.at, self.view), SKY
                if c is None or c[2] >= FAR - far or c[2] <= -rock.r or not self.on_screen(c, rock.r, max(c[2], 1)):
                    matrices.append(self.HIDDEN)
                    levels.append(None)
                    continue
            if rock.grows and c[2] > GROWN - far:
                g = quotient((FAR - far - c[2]) << 14, FAR - GROWN)
                factor = q14(factor * q14(q14(g * g) * (3 * ONE - 2 * g)))
            a = rock.angle >> 6
            si, co = SINE[a], SINE[a + 256]
            i, j = [(1, 2), (2, 0), (0, 1)][rock.first]
            col, sun = [None] * 3, [0] * 3
            col[rock.first], sun[rock.first] = rock.axes[rock.first], rock.sun[rock.first]
            col[i] = [q14(p * co + q * si) for p, q in zip(rock.axes[i], rock.axes[j])]
            col[j] = [q14(q * co - p * si) for p, q in zip(rock.axes[i], rock.axes[j])]
            sun[i] = q14(rock.sun[i] * co + rock.sun[j] * si)
            sun[j] = q14(rock.sun[j] * co - rock.sun[i] * si)
            if shot.pilot:
                col = [[dot(row, axis) for row in self.view] for axis in col]
            matrices.append(self.matrix(c, col, factor))
            levels.append(kind["levels"][cell_of(*sun)])
        for b in self.bolts:
            matrices.append(self.body(b["at"], b["axes"]) if b else self.HIDDEN)
        matrices.append(matrices[0])
        if any(s.pilot for s in self.shots):        # what stands in the sky, around the camera
            matrices.append(self.matrix([0, 0, 0], [[row[k] << 2 for row in self.view] for k in range(3)]) if shot.pilot else self.HIDDEN)
        return dict(shot=self.shot, matrices=matrices, levels=levels, dust=self.dust(), stars=self.starry() if shot.pilot else [])

    def starry(self):
        """The stars a pilot sees: place in the picture and colour"""
        out, glass = [], self.shots[self.shot].glass
        for middle, limit, members in self.stars:
            if dot(self.view[2], middle) < limit:
                continue
            for *at, colour in members:
                x, y, z = (dot(row, at) for row in self.view)
                if z < ONE // 2:
                    continue
                row = (y * 1000 + z * (HEIGHT // 2)) // z
                column = (x * ACROSS + z * (WIDTH // 2)) // z
                if 0 <= column < WIDTH and 0 <= row < HEIGHT and glass[row * WIDTH + column]:
                    out.append((row * WIDTH + column, colour))
        assert len(out) <= STARS_MOST
        return out

    def dust(self):
        """Streaks from where grains were half a step ago: place in the picture
        and shade."""
        out, view = [], self.view
        half = [v >> 1 for v in ([0, 0, -STEP] if self.shots[self.shot].pilot else self.flow)]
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
        glass = self.shots[self.shot].glass
        return out if glass is None else [(place, shade) for place, shade in out if glass[place]]
