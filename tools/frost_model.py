"""The battle of the Frostline film in whole numbers: the model of TREX/ps1/frost.s.

Every line here has its counterpart there, down to the rounding, as with the chase
(chase_model.py): so hours of it can be tried out here, and the 68030's pictures
checked number by number.

Lengths are centimetres, a step is 80 ms, directions have 14 bits behind the point.
Everything is told from the first rig's place, which walks along z: the second one
keeps its distance, and what stands on the ice drifts by, WALK a step.  So no number
ever grows, however long it runs.

Each glider flies along a B-spline with a control point every KNOT steps.  It comes in
from one of 18 directions, straight across its target -- beside it, above it or, from
ahead or behind, below it between the legs --, leaves on the far side and goes around
on a wide circle to where it attacks next.  Nobody else is near the target then.
"""
import math

from chase_model import LEVEL, ONE, SINE, cross, dot, q14, quotient, unit

KNOT, AHEAD = 12, 6
WALK, PHASES = 13, 32               # the rigs' way in a step; a stride's steps
AROUND = 18                         # directions
LEG = 3800                          # between control points
OTHER = (-9600, 0, -8200)           # the second rig
OTHER_PHASE = 13
TARGET = (0, 0, 1)                  # which rig a glider is after
GLIDERS = len(TARGET)
START = ((0, 0), (13, 4), (6, 2))   # their first direction, and how far they are
BAND, NEAR_BAND = (3000, 4000, 5000), (2350, 3600, 4700)    # their heights far out and on the way in
SIDE, OVER, UNDER = 0, 1, 2
HEIGHTS = ((1700, 1350, 1700), (2850, 2800, 2850), (370, 370, 370))
APART = 4                           # control points between two gliders at the same rig
LIFT = 430                          # against the bend: how little they bank
BOLTS, BOLT_STEP = 8, 1520
REACH = 640                         # a rig's size: where bolts end
SPARKS, SPARK_LIFE = 24, 9
FALL = 6                            # cm a step, each step
MOTES, BOX = 40, (4096, 2048, 4096)
WIND = (-62, -9, -38)               # cm a step
WIDTH, HEIGHT, ACROSS, LENS = 256, 136, 400, 225     # a pixel is 1.17 rows wide, see chase_model
FIRES = (4, 6, 11, 13, 18, 20)      # steps of a run at which a glider shoots: 100 to 50 m away
FAR = 31000                         # the DSP sorts 327 m of depth: nothing is shown beyond


def spline():
    """Per step between two control points: weights for the place (14 bits), 16 x the
    way in a step, and a quarter of the bend."""
    out = []
    for f in range(KNOT):
        u = f / KNOT
        rows = []
        for w, scale in (([(1 - u) ** 3, 3 * u ** 3 - 6 * u ** 2 + 4, -3 * u ** 3 + 3 * u ** 2 + 3 * u + 1, u ** 3], ONE / 6),
                         ([-3 * (1 - u) ** 2, 9 * u ** 2 - 12 * u, -9 * u ** 2 + 6 * u + 3, 3 * u ** 2], ONE / 6 * 16 / KNOT),
                         ([6 * (1 - u), 18 * u - 12, 6 - 18 * u, 6 * u], ONE / 24)):
            whole = [round(c * scale) for c in w]
            whole[1] += round(sum(w) * scale) - sum(whole)
            rows += whole
        out.append(rows)
    return out


SPLINE = spline()
COMPASS = [(round(math.sin(2 * math.pi * k / AROUND) * ONE), round(math.cos(2 * math.pi * k / AROUND) * ONE)) for k in range(AROUND)]


class Shot:
    """turn: right, down, ahead of the camera; lens: 1 is 225 rows; eye: its place, cm;
    jitter: around that; length: least and most further steps; finer: which rig has the
    finer meshes."""
    def __init__(self, turn, lens, eye, jitter, length, finer, plate):
        self.turn = [[int(round(v * (ONE - 1))) for v in row] for row in turn]
        scale = (.48 * lens, LENS * lens / 1000, 1)
        self.view = [[int(round(v * s * (ONE - 1))) for v in row] for row, s in zip(turn, scale)]
        self.lens, self.eye, self.jitter, self.length, self.finer, self.plate = lens, eye, jitter, length, finer, plate


class Glider:
    def __init__(self, number):
        self.number, self.way = number, [(0, 0, 0)] * 16
        self.stage, self.arc, self.cross = 0, 0, -100
        self.azimuth, self.side, self.kind, self.offset = 0, 1, OVER, 0


class Battle:
    def __init__(self, shots, normals, poses, guns, sun, motes, seed=1, late=0):
        """normals: [(normal, faces)] of a glider; poses: for the finer and the coarser rig
        per phase and part its place, axes and whether it is a shadow; guns: muzzles;
        late: for tests, starts so many times 192 steps later"""
        self.shots, self.normals, self.poses, self.guns, self.motes = shots, normals, poses, guns, motes
        self.sun = [round(v * (ONE - 1)) for v in sun]
        self.random = seed & 0xFFFFFFFF
        self.gliders = [Glider(k) for k in range(GLIDERS)]
        for g in self.gliders:
            g.azimuth, g.stage = START[g.number]
            g.cross += 16 * late
        self.last, self.now = 16 * late - 1, (16 * late + 3) * KNOT - 1
        self.bolts, self.next_bolt = [None] * BOLTS, 0
        self.sparks, self.next_spark = [None] * SPARKS, 0
        self.reload = [20, 31]
        self.wind = [0, 0, 0]
        self.shot, self.cut_at = -1, 0
        for _ in range(AHEAD + 3):
            self.extend()

    def rnd(self, n):
        self.random = (self.random * 1664525 + 1013904223) & 0xFFFFFFFF
        return (self.random >> 16) * n >> 16

    def around(self, n):
        return self.rnd(2 * n + 1) - n

    # ---- The ways ------------------------------------------------------------------
    def extend(self):
        self.last += 1
        for g in self.gliders:
            self.point(g)

    def point(self, g):
        """Another control point"""
        home = OTHER if TARGET[g.number] else (0, 0, 0)
        if g.arc:                           # on its way around
            g.arc -= 1
            g.azimuth = (g.azimuth + g.side) % AROUND
            s, c = COMPASS[g.azimuth]
            x, z, y = s * 3 * LEG >> 14, c * 3 * LEG >> 14, BAND[g.number] + self.around(150)
            if not g.arc:
                g.azimuth = (g.azimuth + g.side) % AROUND   # and there it turns in
        else:
            s, c = COMPASS[g.azimuth]
            r = (3 - g.stage) * LEG
            x = (s * r >> 14) + (c * g.offset >> 14)
            z = (c * r >> 14) - (s * g.offset >> 14)
            if g.stage in (0, 6):
                y = BAND[g.number]
            elif g.stage in (1, 5):
                y = NEAR_BAND[g.number]
            else:
                y = HEIGHTS[g.kind][g.stage - 2]
            g.stage += 1
            if g.stage == 7:
                self.plan(g)
        g.way[self.last & 15] = x + home[0], y, z + home[2]

    def plan(self, g):
        """Out on the far side: where from and how will it attack next?"""
        g.stage = 0
        g.azimuth = (g.azimuth + AROUND // 2) % AROUND
        g.side = 1 - 2 * self.rnd(2)
        turn = 2 + self.rnd(4)
        axis = (-g.side * g.azimuth) % (AROUND // 2)        # to where the way below is free
        if 2 <= axis <= 5 and self.rnd(4):
            turn = axis
        while any(h is not g and TARGET[h.number] == TARGET[g.number] and abs(self.last + turn + 3 - h.cross) < APART for h in self.gliders):
            turn += 1
        g.cross, g.arc = self.last + turn + 3, turn - 1
        entry = (g.azimuth + g.side * turn) % AROUND
        if entry % (AROUND // 2) == 0 and self.rnd(4):
            g.kind, g.offset = UNDER, self.around(150)
        elif TARGET[g.number] or self.rnd(3):       # above the other rig the first two pass
            g.kind, g.offset = SIDE, (2200 + self.rnd(500)) * (1 - 2 * self.rnd(2))
        else:
            g.kind, g.offset = OVER, self.around(600)

    def weigh(self, g, t, first):
        w, k = SPLINE[t % KNOT], t // KNOT
        c = [g.way[(k + i) & 15] for i in range(4)]
        return [q14(sum(w[first + i] * c[i][j] for i in range(4))) for j in range(3)]

    def ship(self, g, t):
        """Place and axes (left, up, nose): it leans into its turns."""
        nose = unit(*self.weigh(g, t, 4))
        bend = self.weigh(g, t, 8)
        bend[1] = max(bend[1] + LIFT, 120)
        up = unit(*bend)
        left = unit(*cross(up, nose))
        return self.weigh(g, t, 0), [list(left), list(cross(nose, left)), list(nose)]

    # ---- A step ---------------------------------------------------------------------
    def cut(self):
        n = len(self.shots)
        self.shot = self.rnd(n) if self.shot < 0 else (self.shot + 1 + self.rnd(n - 1)) % n
        shot = self.shots[self.shot]
        self.cut_at = self.now + shot.length[0] + self.rnd(shot.length[1])
        self.eye = [e + self.around(j) for e, j in zip(shot.eye, shot.jitter)]

    def step(self):
        self.now += 1
        if self.now % KNOT == 0:
            self.extend()
        if self.now >= self.cut_at:
            self.cut()
        else:
            self.eye[2] -= WALK
        self.wind = [(a - b) & 0xFFFF for a, b in zip(self.wind, (WIND[0], WIND[1], WIND[2] - WALK))]
        for k, s in enumerate(self.sparks):
            if s:
                s["age"] += 1
                if s["age"] == SPARK_LIFE:
                    self.sparks[k] = None
                    continue
                s["at"] = [a + v for a, v in zip(s["at"], s["way"])]
                s["way"][1] -= FALL
        for k, b in enumerate(self.bolts):
            if b:
                b["left"] -= 1
                b["at"] = [a + v for a, v in zip(b["at"], b["way"])]
                if not b["left"]:
                    if b["hits"]:
                        self.burst(b["at"], 6, 0)
                    self.bolts[k] = None
        for g in self.gliders:
            self.attack(g)
        for rig in (0, 1):
            self.defend(rig)
        self.stamp()

    def burst(self, at, count, kind):
        for _ in range(count):
            way = [self.around(60), self.rnd(70) + 15, self.around(60)] if kind == 0 else [self.around(45), self.rnd(35) + 10, self.around(45)]
            self.sparks[self.next_spark] = dict(at=list(at), way=way, age=0, kind=kind)
            self.next_spark = (self.next_spark + 1) % SPARKS

    def stamp(self):
        """Snow flies up where a foot of the first rig comes down."""
        phase = self.now & (PHASES - 1)
        if phase in self.falls:
            leg = self.falls[phase][self.rnd(3)]
            self.burst(self.feet[phase][leg], 4, 1)

    def fire(self, at, goal, miss, reach, hits):
        """A bolt towards goal; it ends `reach` before that, or goes on for 12 steps."""
        way = [g + self.around(miss) - a for g, a in zip(goal, at)]
        far = max(abs(v) for v in way)
        aim = unit(*way)
        left = unit(aim[2], 0, -aim[0])
        far = quotient(far << 14, max(abs(v) for v in aim))         # its length
        life = max(1, quotient(far - reach, BOLT_STEP)) if hits else 12
        self.bolts[self.next_bolt] = dict(at=list(at), way=[v * BOLT_STEP >> 14 for v in aim], left=life, hits=hits,
                                          axes=[list(left), list(cross(aim, left)), list(aim)], kind=int(not hits))
        self.next_bolt = (self.next_bolt + 1) % BOLTS

    def attack(self, g):
        """Is it on its way in?  cross is the control point above the target."""
        s = self.now - (g.cross - 4) * KNOT
        if s not in FIRES:
            return
        at, axes = self.ship(g, self.now)
        home = OTHER if TARGET[g.number] else (0, 0, 0)
        self.fire([a + (n * 350 >> 14) for a, n in zip(at, axes[2])], [home[0], 1350, home[2]], 220, REACH, True)

    def defend(self, rig):
        self.reload[rig] -= 1
        if self.reload[rig]:
            return
        self.reload[rig] = 9 + self.rnd(14)
        home = OTHER if rig else (0, 0, 0)
        best = None
        for g in self.gliders:
            p = self.weigh(g, self.now, 0)
            d = [a - b for a, b in zip(p, home)]
            if d[2] > 2200 and abs(d[0]) < 2 * d[2] and (best is None or d[2] < best[1]):
                best = g, d[2]
        if best is None:
            return
        gun = self.guns[self.rnd(2)]
        goal = self.weigh(best[0], self.now + quotient(best[1], BOLT_STEP), 0)
        self.fire([a + b for a, b in zip(gun, home)], goal, 420, 0, False)

    # ---- A picture --------------------------------------------------------------------
    HIDDEN = [-30000] + [0] * 11

    def seen(self, at):
        d = [p - e for p, e in zip(at, self.eye)]
        if max(abs(v) for v in d) > 32000:
            return None
        return [sum(v * w for v, w in zip(row, d)) >> 14 for row in self.shots[self.shot].view]

    def body(self, at, axes, flat=False):
        """The DSP's words.  A shadow lies on the ice: a sixteenth farther away and as
        much larger it looks the same, but whatever stands on it is in front."""
        c = self.seen(at)
        if c is None:
            return self.HIDDEN
        view = self.shots[self.shot].view
        m = [[dot(row, axis) >> 1 for row in view] for axis in axes]
        if flat:
            c = [v + (v >> 4) for v in c]
            m = [[v + (v >> 4) for v in col] for col in m]
        if c[2] >= FAR:
            return self.HIDDEN
        return [c[2], m[0][2], m[1][2], m[2][2], c[0], m[2][0], m[0][0], m[1][0], c[1], m[0][1], m[1][1], m[2][1]]

    def picture(self):
        """Matrices, the rigs' phases, levels of the gliders' faces, points"""
        matrices, levels, phases = [], [], []
        for slot in (0, 1):
            rig = self.shots[self.shot].finer ^ slot
            phase = (self.now + rig * OTHER_PHASE) & (PHASES - 1)
            phases.append(phase)
            home = OTHER if rig else (0, 0, 0)
            for at, axes, flat in self.poses[slot][phase]:
                matrices.append(self.body([a + b for a, b in zip(at, home)], axes, flat))
        for g in self.gliders:
            at, axes = self.ship(g, self.now)
            matrices.append(self.body(at, axes))
            sun = [dot(self.sun, axis) for axis in axes]
            row = []
            for n, count in self.normals:
                row += [LEVEL[((n[0] * sun[0] + n[1] * sun[1] + n[2] * sun[2]) >> 21) + 128]] * count
            levels.append(row)
            # its shadow, a disc: along the sun's rays to the ice
            y = at[1]
            place = [at[0] - (y * self.slant[0] >> 14), 0, at[2] - (y * self.slant[1] >> 14)]
            matrices.append(self.body(place, [[ONE - 1, 0, 0], [0, 0, 0], [0, 0, ONE - 1]], True))
        for b in self.bolts:
            matrices.append(self.body(b["at"], b["axes"]) if b else self.HIDDEN)
        return dict(shot=self.shot, matrices=matrices, levels=levels, phases=phases, points=self.snow() + self.glints(),
                    kinds=[b["kind"] if b else 0 for b in self.bolts])

    def snow(self):
        """Flakes in the wind: streaks from where they were half a step ago"""
        out, view = [], self.shots[self.shot].view
        half = [sum(v * w for v, w in zip(row, (WIND[0], WIND[1], WIND[2] - WALK))) >> 15 for row in view]
        for m in self.motes:
            p = [((m[i] - self.wind[i] - self.eye[i]) & (BOX[i] - 1)) - BOX[i] // 2 for i in range(3)]
            a = [sum(v * w for v, w in zip(row, p)) >> 14 for row in view]
            b = [v - w for v, w in zip(a, half)]
            if min(a[2], b[2]) < 200 or abs(a[0]) >= a[2] or abs(b[0]) >= b[2] or abs(a[1]) >= a[2] or abs(b[1]) >= b[2]:
                continue
            ax, ay, bx, by = (quotient(v, z) for v, z in ((a[0] * ACROSS, a[2]), (a[1] * 1000, a[2]), (b[0] * ACROSS, b[2]), (b[1] * 1000, b[2])))
            dx, dy = bx - ax, by - ay
            far = max(abs(dx), abs(dy), 1)
            dx, dy = quotient(dx << 7, far), quotient(dy << 7, far)
            shade = min(a[2] >> 8, 7)
            x, y = ((ax + WIDTH // 2) << 7) + 64, ((ay + HEIGHT // 2) << 7) + 64
            for _ in range(min(5, far) + 1):
                if 0 <= x < WIDTH << 7 and 0 <= y < HEIGHT << 7:
                    out.append(((y >> 7) * WIDTH + (x >> 7), shade))
                x, y = x + dx, y + dy
        return out

    def glints(self):
        """Sparks, two pixels wide while they are near"""
        out = []
        for s in self.sparks:
            c = s and self.seen(s["at"])
            if not c or c[2] < 300 or abs(c[0]) >= c[2] or abs(c[1]) >= c[2]:
                continue
            x, y = quotient(c[0] * ACROSS, c[2]) + WIDTH // 2, quotient(c[1] * 1000, c[2]) + HEIGHT // 2
            shade = 8 + 4 * s["kind"] + (s["age"] * 7 >> 4)
            for x in (x, x + 1) if c[2] < 9000 else (x,):
                if 0 <= x < WIDTH and 0 <= y < HEIGHT:
                    out.append((y * WIDTH + x, shade))
        return out
