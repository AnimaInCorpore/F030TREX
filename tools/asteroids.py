"""What the asteroid demo (make asteroids) shows: rocks, their paint and the shots.

Lengths are units of 27 m, in which the X-wing has a radius of .25. The camera's axes are the
world's: x to the right, y down, z ahead. It moves, but never turns: the page is a window that
slides over a larger picture, so the painted sky stays right, and so does the perspective.
Nothing here needs more than Python itself.
"""
import math
import random

try:
    from . import nebula, spaceship
except ImportError:
    import nebula
    import spaceship

dot, cross, unit, smooth = spaceship.dot, spaceship.cross, spaceship.unit, spaceship.smooth
# To the light: the sun of the chase's sky (chase_sky.sunlight()), but it stands a little on this
# side instead of the other one, or the camera would see the dark side of everything.
LIGHT = unit((-.72, -.50, -.64))
SHIP = .25                          # radius of the X-wing's ball

# ---- rocks ------------------------------------------------------------------
SIDE_U, SIDE_V = 32, 48             # texels of a cube's side; six of them are a sheet
LODS = (5, 3, 2)                    # faces along the edge of a side
ROCK = .2495                        # radius of the meshes' ball


def bumps(seed):
    r = random.Random(seed)
    out = []
    for count, sharp, height in ((7, 2.2, .30), (12, 7, -.16), (16, 14, .07), (14, 45, -.045)):
        for _ in range(count):
            z, a = r.uniform(-1, 1), r.uniform(0, math.tau)
            s = math.sqrt(1-z*z)
            out.append(((s*math.cos(a), s*math.sin(a), z), sharp*r.uniform(.7, 1.4), height*r.uniform(.4, 1.2)))
    return out


BUMPS = bumps(12)


def height(d):
    """How far the surface is from the middle in a direction."""
    return 1 + sum(h*math.exp(k*(dot(c, d)-1)) for c, k, h in BUMPS)


AXES = [(n, a, tuple(-c for c in cross(n, a))) for n, a in (
    ((1, 0, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, -1)), ((0, 1, 0), (1, 0, 0)),
    ((0, -1, 0), (-1, 0, 0)), ((0, 0, 1), (0, 1, 0)), ((0, 0, -1), (0, -1, 0)))]


def direction(side, p, q):
    """The point p, q (0 to 1, right and down from outside) of a side of the cube, on the ball."""
    n, a, b = AXES[side]
    p, q = (math.tan(math.pi/4*(2*v-1)) for v in (p, q))
    return unit([x + p*y + q*z for x, y, z in zip(n, a, b)])


BIGGEST = max(height(direction(s, i/24, j/24)) for s in range(6) for i in range(25) for j in range(25))


def rock_mesh(count):
    """Vertices in thousandths and faces: corners, normal, side, place on the side."""
    vertices, known, faces = [], {}, []
    for side in range(6):
        for i in range(count):
            for j in range(count):
                v = []
                for a, b in ((i, j+1), (i, j), (i+1, j), (i+1, j+1)):
                    d = direction(side, a/count, b/count)
                    key = tuple(round(c, 6)+0. for c in d)
                    if key not in known:
                        known[key] = len(vertices)
                        s = 1000*ROCK*height(d)/BIGGEST
                        vertices.append(tuple(s*c for c in d))
                    v.append(known[key])
                a, b, c, d = (vertices[k] for k in v)
                n = unit(cross([p-q for p, q in zip(d, b)], [p-q for p, q in zip(c, a)]))
                assert dot(n, a) > 0
                faces.append((v, n, side, i, j))
    return vertices, faces


def inner(vertices, faces):
    """Radius of the ball that lies wholly inside, as a part of ROCK."""
    return min(min(dot(n, vertices[k]) for k in v) for v, n, *_ in faces) / (1000*ROCK)


def solid(d, scale, octaves):
    """Noise on the ball without streaks: seen along each axis, as much as the surface faces it."""
    x, y, z = (scale*c for c in d)
    return sum(w*w*nebula.cloud(p+20, q+k, octaves) for w, p, q, k in zip(d, (y, z, x), (z, x, y), (10, 50, 90)))


def rock_sheet(size):
    """RGB of the six sides: hollows hold dark dust, edges are bare."""
    r = random.Random(3)
    out = [None]*(size*size)
    spots = [(unit([r.gauss(0, 1) for _ in range(3)]), r.uniform(60, 400), r.uniform(-.22, .22)) for _ in range(110)]
    pits = [(unit([r.gauss(0, 1) for _ in range(3)]), r.uniform(.05, .16)) for _ in range(34)]
    for side in range(6):
        left, top = side % 3*SIDE_U, side//3*SIDE_V
        for j in range(SIDE_V):
            for i in range(SIDE_U):
                d = direction(side, (i+.5)/SIDE_U, (j+.5)/SIDE_V)
                a = unit(cross(d, (.3, .5, .81)))
                b = cross(d, a)
                around = [height(unit([x + .22*(y*math.cos(w)+z*math.sin(w)) for x, y, z in zip(d, a, b)]))
                          for w in (math.tau*k/8 for k in range(8))]
                tone = .60 + 3.6*(height(d) - sum(around)/8)
                tone += sum(h*math.exp(k*(dot(c, d)-1)) for c, k, h in spots)
                tone += .20*solid(d, 4.5, 3)
                for c, w in pits:               # small craters: a dark floor, a bright rim
                    far = math.acos(max(-1, min(1, dot(c, d))))/w
                    if far < 1.5:
                        tone += -.26*math.exp(-(far/.6)**4) + .24*math.exp(-((far-1)/.22)**2)
                tone += r.uniform(-.045, .045)
                rust = max(0, 1.3*solid(d, 2.1, 3) + .1)
                tone = max(.10, min(1.12, tone))
                out[(top+j)*size + left+i] = tuple(255*tone*c for c in (.80+.10*rust, .74-.10*rust, .70-.28*rust))
    return out


# Tints of the palettes and the kinds of rocks: stretch, axis on which they turn, tint.
TINTS = ((1, .95, .92), (1.02, .88, .77), (.82, .91, 1.02))
AMBIENT, LAMP = (.17, .20, .27), (1.26, 1.13, .95)
KINDS = (((1, .82, .92), (.3, .9, .2), 0), ((.78, 1, .86), (.8, -.3, .5), 1), ((.92, .8, 1), (-.5, .5, .7), 2),
         ((1, 1, .74), (.1, .6, -.8), 0))
TURNS = 1024                        # steps of a rock's turn in the tables


def turning(kind):
    """For each step of a turn: nine matrix elements and the light as the rock's mesh sees it."""
    stretch, axis, _ = KINDS[kind]
    k, r, out = unit(axis), random.Random(40+kind), []
    a = unit([r.gauss(0, 1) for _ in range(3)])
    b = unit(cross(a, [r.gauss(0, 1) for _ in range(3)]))
    first = a, b, cross(a, b)
    for i in range(TURNS):
        c, s = math.cos(math.tau*i/TURNS), math.sin(math.tau*i/TURNS)
        rows = []
        for p in range(3):
            line = [c*(p == q) + (1-c)*k[p]*k[q] for q in range(3)]
            line[(p+1) % 3] -= s*k[(p+2) % 3]
            line[(p+2) % 3] += s*k[(p+1) % 3]
            rows.append([sum(line[q]*first[q][w] for q in range(3)) for w in range(3)])
        light = unit([dot(LIGHT, [row[w] for row in rows])/stretch[w] for w in range(3)])
        out.append([row[w]*stretch[w] for row in rows for w in range(3)] + light)
    return out


# ---- the shots --------------------------------------------------------------
RATE = 200                          # ticks a second


class Way:
    """A quintic B-spline: control points equally far apart in time, the first and the last
    ones are reached. Smooth up to the fourth derivative, so nothing on it jerks."""
    def __init__(self, seconds, *points):
        first, last = ([3*p-2*q for p, q in zip(a, b)] for a, b in (points[:2], points[:-3:-1]))
        near = lambda a, b: [2*p-q for p, q in zip(a, b)]
        self.points = [first, near(points[0], points[1]), *points, near(points[-1], points[-2]), last]
        self.pace = (len(points)-1)/seconds

    def at(self, t):
        first, u = divmod(max(0, t*self.pace), 1)
        first = int(first)
        if first > len(self.points)-6:
            first, u = len(self.points)-6, u+first-(len(self.points)-6)
        out = [0]*len(self.points[0])
        for j in range(6):
            w = sum((-1)**k*math.comb(6, k)*max(0, u+5-j-k)**5 for k in range(6))/120
            for c, v in enumerate(self.points[first+j]):
                out[c] += w*v
        return out

    def speed(self, t, h=.01):
        return [(b-a)/(2*h) for a, b in zip(self.at(t-h if t > h else 0), self.at(t+h))]


class Shot:
    """One take: where ship, camera and window are, and the rocks around them."""
    STEP = .04

    def __init__(self, seconds, ship, camera, seed, up=(0, -1, 0), weight=2.5, roll=(), look=None, lag=.35):
        self.seconds, self.ship, self.camera, self.up, self.weight, self.roll = seconds, ship, camera, up, weight, roll
        self.random, self.rocks = random.Random(seed), []
        self.times = [i*self.STEP for i in range(int(seconds/self.STEP)+2)]
        self.track = [(self.camera(t), self.ship(t)) for t in self.times]
        want = [(look or (lambda t, x, y: (x, y)))(t, *(max(-1.6, min(1.6, (s[c]-e[c])/max(.3, s[2]-e[2]))) for c in (0, 1)))
                for t, (e, s) in zip(self.times, self.track)]
        reach = round(3*lag/self.STEP)
        bell = [math.exp(-.5*(j*self.STEP/lag)**2) for j in range(-reach, reach+1)]
        self.load = [0]*len(want)           # rocks that are seen
        self.window = []                    # the middle of the page, x and y at a distance of 1
        for i in range(len(want)):
            self.window.append([max(-m, min(m, sum(w*want[max(0, min(len(want)-1, i+j))][c] for j, w in enumerate(bell, -reach))/sum(bell)))
                                for c, m in enumerate(PAN)])

    def aim(self, t):
        i, f = divmod(max(0, t/self.STEP), 1)
        a, b = (self.window[min(len(self.window)-1, int(i)+k)] for k in (0, 1))
        return [p+(q-p)*f for p, q in zip(a, b)]

    def attitude(self, t):
        """Nose along the way, a little into the turn; the lift gives the bank."""
        h = .05
        a, b, c = (self.ship(v) for v in (t-h, t, t+h))
        speed = [(r-p)/(2*h) for p, r in zip(a, c)]
        push = [(p-2*q+r)/(h*h) + self.weight*w for p, q, r, w in zip(a, b, c, self.up)]
        ahead = unit(speed)
        lift = [x - dot(push, ahead)*y for x, y in zip(push, ahead)]
        nose = unit([x + .03*y for x, y in zip(ahead, lift)])
        top = unit([x - dot(lift, nose)*y for x, y in zip(lift, nose)])
        turn = sum(math.radians(angle)*smooth((t-start)/length) for start, length, angle in self.roll)
        side = cross(nose, top)
        return nose, [x*math.cos(turn) + y*math.sin(turn) for x, y in zip(top, side)]

    def fits(self, place, size, gap):
        """Clear of the ship, of the other rocks and, while it can be seen, of the camera."""
        if any(math.dist(place, p) < size+s+.02 for p, s, *_ in self.rocks):
            return False
        if any(math.dist(place, ship) < size+SHIP+gap for _, ship in self.track):
            return False
        # What the camera passes has to be off the page before the lens is too near for it.
        near = -1.1*size, 1.66*size+.03
        last = None
        for (eye, _), window in zip(self.track, self.window):
            here = [p-e for p, e in zip(place, eye)] + window
            if last and min(last[2], here[2]) < near[1] and max(last[2], here[2]) > near[0]:
                for k in range(9):          # it may be gone between two steps
                    dx, dy, dz, x, y = (a+(b-a)*k/8 for a, b in zip(last, here))
                    if near[0] < dz < near[1] and not outside(dx, dy, dz, x, y, size+.05):
                        return False
            last = here
        return True

    def sight(self, place, size):
        """When it may be seen, as places in the track."""
        out = []
        for k, ((eye, _), (x, y)) in enumerate(zip(self.track, self.window)):
            dx, dy, dz = (p-e for p, e in zip(place, eye))
            if 0 < dz < size*600 and not outside(dx, dy, dz, x, y, size+.03):
                out.append(k)
        return out

    def rock(self, x, y, z, size, kind=None, turn=None):
        """One that has its place."""
        assert self.fits((x, y, z), size, 0), "no room for the rock at %s" % ((x, y, z),)
        self.put((x, y, z), size, kind, turn)

    def beside(self, t, angle, size, gap):
        """One the ship passes at t: 0 is to its right on the page, 90 above, GAP from its ball."""
        ahead = unit([b-a for a, b in zip(self.ship(t-.02), self.ship(t+.02))])
        right = unit(cross((0, 1, 0), ahead))
        above = cross(right, ahead)
        if right[0] < 0:
            right = [-c for c in right]
        above = above if above[1] < 0 else [-c for c in above]
        c, s, ship = math.cos(math.radians(angle)), math.sin(math.radians(angle)), self.ship(t)
        for k in range(40):
            far = size+SHIP+gap+.05*k
            place = [p + far*(c*a+s*b) for p, a, b in zip(ship, right, above)]
            if self.fits(place, size, gap):
                self.put(place, size)
                return
        raise AssertionError("no room beside the ship at %.1f s" % t)

    def put(self, place, size, kind=None, turn=None):
        r = self.random
        for k in self.sight(place, size):
            self.load[k] += 1
        self.rocks.append((place, size, r.randrange(len(KINDS)) if kind is None else kind, r.randrange(65536),
                           round((turn if turn is not None else r.uniform(-40, 40)/size**.4)/360*65536/RATE)))

    def strew(self, count, sizes, depths, gap=.05, when=(0, 1), wide=1.):
        """Rocks at random, where the camera will see them."""
        r, tries = self.random, 0
        while count and tries < 4000:
            tries += 1
            k = int(r.uniform(*when)*(len(self.track)-1))
            eye, (x, y) = self.track[k][0], self.window[k]
            size = sizes[0]*(sizes[1]/sizes[0])**(r.random()**1.7)
            z = depths[0]*(depths[1]/depths[0])**r.random()
            place = [eye[0] + z*(x + wide*TAN[0]*r.uniform(-1, 1)), eye[1] + z*(y + wide*TAN[1]*r.uniform(-1, 1)), eye[2]+z]
            if self.fits(place, size, gap) and all(self.load[k] < ROCKS for k in self.sight(place, size)):
                self.put(place, size)
                count -= 1
        return count


ROCKS = 24                          # in a picture, for strew(); the DSP takes 25 and the ship
TAN = .5471, .4103                  # half the page at a distance of 1
PAN = .8206, .2051                  # how far the window's middle can go


def outside(dx, dy, dz, x, y, size):
    """Is the ball wholly beyond one side of the page?"""
    for a, middle, half in ((dx, x, TAN[0]), (dy, y, TAN[1])):
        low, high = middle-half, middle+half
        if a - high*dz > size*math.hypot(1, high) or low*dz - a > size*math.hypot(1, low):
            return True
    return False


PEBBLES = .015, .04                 # they tell how fast it goes


def shots():
    """The film: ship and camera as functions of the seconds. All ways begin before their shot
    and end after it, so that speeds and turns are right at its ends as well."""
    out = []

    def take(seconds, way, camera, seed, **more):
        """way: how far apart in time its points are, and these."""
        pace, *points = way
        early = 2*pace
        path = Way(pace*(len(points)-1), *points)
        assert pace*(len(points)-1) >= seconds+2*early-.01, "the way is too short"
        ship = lambda t: path.at(t+early)
        out.append(Shot(seconds, ship, camera(ship), seed, **more))
        return out[-1]

    def brake(a, b):
        """The smaller one, with a soft change."""
        return a - math.log(1+math.exp(1.6*(a-b)))/1.6

    # 1. After it, a slalom towards the nebula.
    s = take(8, (1, (0, 0, -8), (0, 0, -4), (.3, 0, 0), (-.5, .1, 4), (.9, -.2, 8), (-1.0, .3, 12), (.8, .5, 16),
                 (-.6, -.3, 20), (.5, -.4, 24), (0, .2, 28), (0, 0, 32), (0, 0, 36), (0, 0, 40)),
             lambda ship: lambda t: [a+b for a, b in zip(ship(t-.27), (.30*math.sin(.75*t+.4), -.12-.10*math.sin(.9*t), .10*math.sin(.6*t)))],
             1, weight=3.5)
    for t, side, size, gap in ((1.0, 180, .55, .10), (2.0, 0, .70, .10), (3.0, 180, .9, .10), (4.0, 10, .8, .10), (5.0, 170, .7, .1), (6.1, 0, .8, .1), (7.2, 200, 1.3, .15)):
        s.beside(t, side, size, gap)
    s.strew(12, (.06, .5), (2.5, 14))
    s.strew(5, (.3, 1.4), (14, 30), when=(.5, 1))
    s.strew(14, PEBBLES, (.8, 3), gap=.02)

    # 2. It comes out of the depth and passes close to the camera.
    s = take(3.1, (.5, (-2.3, -1.6, 14.6), (-1.9, -1.3, 12.8), (-1.2, -.9, 11.1), (-.3, -.4, 9.4), (.5, -.05, 7.7),
                   (.75, .15, 6.0), (.45, .15, 4.3), (0, .08, 2.7), (-.70, -.02, 1.15), (-1.90, -.15, -.4), (-3.1, -.3, -2.0), (-4.0, -.4, -3.6), (-5.1, -.5, -5.2)),
             lambda ship: lambda t: (.10*t-.2, .05*t, .05*t), 2, weight=3.0, lag=.22)
    s.beside(.8, 190, .7, .10)
    s.beside(1.4, 0, .7, .10)
    s.strew(20, (.08, .9), (2.5, 22))
    s.strew(3, PEBBLES, (.7, 2), gap=.02)

    # 3. Beside it: first from behind, then it is passed; the sky sweeps by.
    s = take(8, (1, (-8, .1, 1.3), (-4, .1, 1.3), (0, 0, 1.3), (4, -.15, 1.3), (8, .2, 1.4), (12, .3, 1.2), (16, -.2, 1.1), (20, -.1, 1.3),
                 (24, .1, 1.2), (28, 0, 1.1), (32, 0, 1.1), (36, 0, 1.1), (40, 0, 1.1)),
             lambda ship: lambda t: (ship(t)[0]-1.05*math.cos(math.pi*smooth(t/8)), .12*math.sin(.8*t), .15*math.sin(math.pi*t/8)), 3,
             weight=2.5, roll=((3.3, 1.6, 360),))
    s.strew(26, (.10, .9), (2.2, 12), wide=1.2)
    s.strew(12, PEBBLES, (.6, 2.2), wide=1.5, gap=.02)

    # 4. Before it, looking back: it dodges what the camera has already passed.
    s = take(6, (1, (0, 0, 9), (0, 0, 5), (0, .1, 1.1), (.5, -.1, -2.9), (-.6, .2, -6.9), (.7, .25, -10.9), (-.5, -.25, -14.9), (.4, -.1, -18.9),
                 (0, .1, -22.9), (0, 0, -26.9), (0, 0, -30.9)),
             lambda ship: lambda t: (.35*ship(t+.2)[0]+.5*math.cos(.55*t), .3*ship(t+.2)[1]-.05, ship(t)[2]-1.15+.25*math.sin(.7*t)), 4, weight=3.5)
    for t, side, size, gap in ((1.0, 180, .6, .12), (2.0, 0, .7, .12), (3.0, 180, .7, .12), (4.0, 0, .8, .12), (5.0, 180, .6, .12)):
        s.beside(t, side, size, gap)
    s.strew(20, (.08, .8), (1.6, 14))
    s.strew(10, PEBBLES, (.7, 2), gap=.02)

    # 5. It overtakes the camera and rolls away towards the planet.
    s = take(5, (.5, (-2.2, .9, -6.2), (-2.0, .8, -4.6), (-1.75, .7, -3.0), (-1.4, .55, -1.4), (-.85, .38, .2), (-.05, .15, 1.8), (.9, -.12, 3.4), (1.9, -.35, 5.0),
                 (3.0, -.45, 6.6), (4.3, -.45, 8.2), (5.7, -.5, 9.8), (7.0, -.7, 11.4), (8.3, -.9, 13), (9.6, -1.1, 14.6), (10.9, -1.3, 16.2)),
             lambda ship: lambda t: [a-b for a, b in zip(ship(t), (.65*t-1.33, .30-.13*t, .80*t-.65))], 5,
             weight=2.5, roll=((2.3, 1.4, 360),), lag=.40, look=lambda t, x, y: (max(x, .45), y))
    s.beside(1.9, 200, .55, .10)
    s.beside(2.9, 10, .8, .10)
    s.strew(26, (.08, 1.0), (2.4, 18))
    s.strew(8, PEBBLES, (.7, 2.5), gap=.02)

    # 6. Round a giant that hides it, and back past the camera.
    s = take(5.2, (1, (-9.0, .9, 9.5), (-6.0, .7, 8.4), (-3.2, .45, 7.0), (-.4, .15, 6.1), (1.75, -.05, 4.7), (1.55, -.05, 2.35), (-.35, .02, 1.45), (-2.2, .05, .75),
                 (-4.2, .1, -.9), (-6.2, .1, -2.7), (-8.2, .1, -4.5)),
             lambda ship: lambda t: (.02*t, -.1, -.35+.03*t), 6, weight=2.0, lag=.3)
    s.rock(-.1, .1, 3.75, 1.12, 0, 7)
    s.strew(20, (.08, .9), (3, 20))
    s.strew(4, PEBBLES, (.8, 3), gap=.02)

    # 7. Three quarters from ahead, the planet behind it.
    s = take(6, (1, (6, .3, 9.6), (3.4, .1, 6.4), (.8, 0, 3.2), (-1.6, -.2, 0), (-4.4, .2, -3.2), (-6.6, .1, -6.4), (-9.3, -.3, -9.6), (-11.7, 0, -12.8),
                 (-14.2, .1, -16), (-16.6, 0, -19.2), (-19, 0, -22.4)),
             lambda ship: lambda t: [a+b for a, b in zip(ship(t+.05), (-.75+.10*t, -.10+.05*t, -1.10+.30*math.sin(math.pi*t/6)))], 7, weight=3.0)
    for t, side, size, gap in ((.9, 0, .6, .12), (2.4, 180, .5, .12), (3.8, 0, .8, .12), (5.2, 90, .5, .12)):
        s.beside(t, side, size, gap)
    s.strew(26, (.08, .8), (1.8, 13))
    s.strew(10, PEBBLES, (.7, 2.2), gap=.02)

    # 8. Through the gap on its side; the camera brakes before it.
    s = take(4.6, (1, (-1.0, .4, -8.5), (-.9, .35, -5.2), (-.7, .25, -1.9), (-.25, .1, 1.4), (0, 0, 4.7), (.05, -.03, 8.0), (.4, -.2, 11.3), (1.3, -.5, 14.6), (2.6, -.8, 17.9), (3.9, -1.1, 21.2)),
             lambda ship: lambda t: (.6*ship(t-.25)[0], .6*ship(t-.25)[1]-.07, brake(ship(t)[2]-1.05, 5.3+.10*t)), 8,
             weight=4, roll=((1.1, .8, 90), (3.2, .8, -90)))
    s.rock(-1.22, -.05, 7.5, .92, 1, -9)
    s.rock(1.30, .05, 7.8, .92, 2, 8)
    s.strew(18, (.06, .7), (2.5, 18))
    s.strew(8, PEBBLES, (.7, 3), gap=.02)
    return out
