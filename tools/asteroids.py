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


def shard(d, planes=[]):
    """Broken out of something larger: flat faces and edges."""
    if not planes:
        r = random.Random(5)
        for i in range(9):                  # all around, but not evenly
            z = 1-(2*i+1)/9
            a, s = i*2.39996, math.sqrt(1-z*z)
            planes.append((unit([c+r.uniform(-.33, .33) for c in (s*math.cos(a), s*math.sin(a), z)]), r.uniform(.40, 1)))
    return min([1.5] + [p/dot(n, d) for n, p in planes if dot(n, d) > .1])


def lobes(d):
    """Two bodies that have come to rest against each other."""
    out = 0
    for c, size in (((.46, .06, -.05), .66), ((-.52, -.08, .10), .61)):
        along = dot(c, d)
        out += (along + math.sqrt(along*along - dot(c, c) + size*size))**6      # nearly the farther one
    return out**(1/6) + .10*(height(d)-1)


def bitten(d):
    """Great craters have left little of the ball."""
    out = 1.
    for c, far, size in (((.75, -.45, .5), 1.40, 1.02), ((-.7, .2, .68), 1.45, .90), ((-.1, .85, -.5), 1.40, .82), ((.1, -.75, -.7), 1.45, .94)):
        along = far*dot(unit(c), d)
        inside = along*along - far*far + size*size
        if along > 0 and inside > 0:
            out = min(out, along-math.sqrt(inside))
    return out + .12*(height(d)-1)


# Every rock is a mixture of these: the DSP adds up the heights over the same directions.
FORMS = height, shard, lobes, bitten


def rock_mesh(count):
    """Directions of the corners, and faces: corners, side, place on the side."""
    corners, known, faces = [], {}, []
    for side in range(6):
        for i in range(count):
            for j in range(count):
                v = []
                for a, b in ((i, j+1), (i, j), (i+1, j), (i+1, j+1)):
                    d = direction(side, a/count, b/count)
                    key = tuple(round(c, 6)+0. for c in d)
                    if key not in known:
                        known[key] = len(corners)
                        corners.append(d)
                    v.append(known[key])
                faces.append((v, side, i, j))
    return corners, faces


def normals(corners, faces, heights):
    """Of the faces, for corners at these heights over their directions."""
    at, out = [[h*c for c in d] for h, d in zip(heights, corners)], []
    for v, *_ in faces:
        a, b, c, d = (at[k] for k in v)
        out.append(unit(cross([p-q for p, q in zip(d, b)], [p-q for p, q in zip(c, a)])))
    return out


def triple(a, b, c):
    return dot(a, cross(b, c))


FLAT = 12.                          # how much flat faces count against the right place
SAMPLES = 15                        # along the edge of a side


SPOTS = [(side, (i+.5)/SAMPLES, (j+.5)/SAMPLES) for side in range(6) for i in range(SAMPLES) for j in range(SAMPLES)]
WANTED = [[form(direction(*spot)) for spot in SPOTS] for form in FORMS]


def fitted(count, corners, faces):
    """Heights of the corners for each form, so that the faces lie as close to it as they can and are
    as flat as they can.  Taken at the corners alone, faces across an edge of the form are bent: the
    DSP takes them for turned away as a whole and leaves holes, and each level of detail is of
    another size.  On a plane 1/height is linear in the direction, so both are linear in that."""
    spots = []
    for side, p, q in SPOTS:
        d = direction(side, p, q)
        v, parts = faces[(side*count + int(p*count))*count + int(q*count)][0], {}
        for cut in ((0, 1, 2), (0, 2, 3)), ((1, 2, 3), (1, 3, 0)):
            share = []
            for t in cut:                   # d as a sum of the directions of three corners
                a, b, c = (corners[v[k]] for k in t)
                whole = triple(a, b, c)
                share.append((min(s := [triple(d, b, c)/whole, triple(a, d, c)/whole, triple(a, b, d)/whole]), t, s))
            for k, s in zip(*max(share)[1:]):
                parts[v[k]] = parts.get(v[k], 0) + s/2
        spots.append(parts)
    bends = []
    for v, *_ in faces:                     # four directions add up to nothing with these factors
        a, b, c, d = (corners[k] for k in v)
        f = triple(b, c, d), -triple(a, c, d), triple(a, b, d), -triple(a, b, c)
        bends.append({k: s/sum(map(abs, f)) for k, s in zip(v, f)})
    out = []
    for form, wanted in zip(FORMS, WANTED):
        matrix, right = [{} for _ in corners], [0]*len(corners)
        rows = [(parts, 1/h, h**4*count*count/SAMPLES**2) for parts, h in zip(spots, wanted)]
        rows += [(parts, 0, FLAT*form(unit([sum(corners[k][c] for k in parts) for c in range(3)]))**4) for parts in bends]
        for parts, want, weight in rows:
            for k, s in parts.items():
                right[k] += weight*s*want
                for l, t in parts.items():
                    matrix[k][l] = matrix[k].get(l, 0) + weight*s*t
        g = [1/form(d) for d in corners]
        for _ in range(60):
            for k, row in enumerate(matrix):
                g[k] += (right[k] - sum(s*g[l] for l, s in row.items()))/row[k]
        out.append([1/v for v in g])
    return out


MESHES = [rock_mesh(n) for n in LODS]
HEIGHTS = [fitted(n, *mesh) for n, mesh in zip(LODS, MESHES)]
TOPS = [max(max(forms[k]) for forms in HEIGHTS) for k in range(len(FORMS))]
HEIGHTS = [[[h/top for h in form] for form, top in zip(forms, TOPS)] for forms in HEIGHTS]
NORMALS = [[normals(corners, faces, heights) for heights in forms] for (corners, faces), forms in zip(MESHES, HEIGHTS)]


STEEP = .33                         # walls that lead almost straight up look like cracks from the side


def shapes(count):
    """Mixtures of the forms: factors of their heights, so that all corners fit into the ball, and
    of their normals, so that their sum has a length of about 1. Mixed normals are not quite those
    of the mixture, but only the light sees that."""
    r, out = random.Random(21), []
    for _ in range(100*count):
        n = len(out)
        if n == count:
            break
        if n < len(FORMS):
            mix = [float(i == n) for i in range(len(FORMS))]
        else:                               # one leads, another may be taken away a little
            mix = [r.uniform(0, .25) for _ in FORMS]
            mix[n % len(FORMS)] += r.uniform(.6, 1.1)
            mix[(n + 1 + r.randrange(len(FORMS)-1)) % len(FORMS)] -= r.uniform(0, .5)
        bodies = [[sum(w*form[k] for w, form in zip(mix, forms)) for k in range(len(forms[0]))] for forms in HEIGHTS]
        top = max(map(max, bodies))
        if min(map(min, bodies)) < .27*top:
            continue
        right = one = 0
        good = True
        for (corners, faces), body, forms in zip(MESHES, bodies, NORMALS):
            for (v, *_), n_true, *parts in zip(faces, normals(corners, faces, body), *forms):
                good = good and (n < len(FORMS) or min(dot(n_true, corners[k]) for k in v) > STEEP)
                mixed = [sum(w*p[c] for w, p in zip(mix, parts)) for c in range(3)]
                right, one = right + dot(n_true, mixed), one + dot(mixed, mixed)
        if good:
            out.append(([w*ROCK/top for w in mix], [w*right/one for w in mix]))
    assert len(out) == count, "only %d shapes" % len(out)
    return out


SHAPES = shapes(24)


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
KINDS = (((1, .82, .92), (.3, .9, .2), 0), ((.70, 1, .80), (.8, -.3, .5), 1), ((.92, .66, 1), (-.5, .5, .7), 2),
         ((1, 1, .74), (.1, .6, -.8), 0), ((1, .95, 1), (-.7, -.6, .2), 1), ((.66, .78, 1), (.4, -.8, -.4), 2))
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

    def rock(self, x, y, z, size, kind=None, turn=None, shape=None):
        """One that has its place."""
        assert self.fits((x, y, z), size, 0), "no room for the rock at %s" % ((x, y, z),)
        self.put((x, y, z), size, kind, turn, shape)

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

    def put(self, place, size, kind=None, turn=None, shape=None):
        r = self.random
        for k in self.sight(place, size):
            self.load[k] += 1
        self.rocks.append((place, size, r.randrange(len(KINDS)) if kind is None else kind, r.randrange(65536),
                           round((turn if turn is not None else r.uniform(-40, 40)/size**.4)/360*65536/RATE),
                           r.randrange(len(SHAPES)) if shape is None else shape))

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


ROCKS = 22                          # in a picture, for strew(); the DSP takes 25 and the ship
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

    def fly(seconds, ship, camera, seed, **more):
        out.append(Shot(seconds, ship, camera(ship), seed, **more))
        return out[-1]

    def take(seconds, way, camera, seed, **more):
        """way: how far apart in time its points are, and these."""
        pace, *points = way
        early = 2*pace
        path = Way(pace*(len(points)-1), *points)
        assert pace*(len(points)-1) >= seconds+2*early-.01, "the way is too short"
        return fly(seconds, lambda t: path.at(t+early), camera, seed, **more)

    def brake(a, b):
        """The smaller one, with a soft change."""
        return a - math.log(1+math.exp(1.6*(a-b)))/1.6

    sin, cos, tau = math.sin, math.cos, math.tau

    # 1. After it, round one great rock after the other, each on the other side.
    w = tau/4.6
    s = fly(9, lambda t: (2.35*sin(w*t), .55*sin(.5*w*t+.4), 4.3*t),
            lambda ship: lambda t: (1.20*ship(t-.28)[0], .92*ship(t-.28)[1]-.15, 4.3*(t-.28)+.10*sin(.9*t)),
            1, weight=2.2, look=lambda t, x, y: (x+.42*sin(w*t), y))
    for t, side, size in (1.15, 180, 1.8), (3.45, 0, 2.0), (5.75, 180, 2.1), (8.05, 0, 1.9):
        s.beside(t, side, size, .10)
    s.strew(9, (.06, .5), (2.5, 14))
    s.strew(5, (.5, 1.8), (13, 30), when=(.3, 1))
    s.strew(14, PEBBLES, (.8, 3), gap=.02)

    # 2. A loop round a giant, close above its ground.
    a = lambda t: math.radians(205 + 78*t)
    s = fly(6, lambda t: (1.72*cos(a(t)), 1.72*sin(a(t)), 3.1-.42*sin(a(t)+.5)),
            lambda ship: lambda t: (.74*ship(t)[0], .80*ship(t)[1], .50-.45*cos(tau*t/6)),
            2, weight=.4, lag=.25)
    s.rock(0, 0, 3.1, 1.22, 0, 9, 3)
    s.strew(16, (.08, .9), (4, 20))
    s.strew(8, PEBBLES, (.7, 2.5), gap=.02)

    # 3. Out of the depth in a corkscrew round a rock, and close past the camera.
    helix = [(.2+2.75*cos(math.radians(200-50*k)), -.1+2.45*sin(math.radians(200-50*k)), 18.2-1.62*k) for k in range(8)]
    s = take(3.8, (.4, *helix, (.7, .75, 5.0), (.9, .35, 3.5), (.1, .10, 2.2), (-1.5, 0, 1.1), (-3.3, -.1, 0), (-5.1, -.2, -1.1), (-6.9, -.3, -2.2), (-8.7, -.4, -3.3)),
             lambda ship: lambda t: (.08*t-.2, .04*t, .05*t), 3, weight=1.2, lag=.2)
    s.rock(.2, -.1, 11.5, 1.85, 4, 14, 2)
    s.strew(18, (.08, .9), (3, 24))
    s.strew(3, PEBBLES, (.7, 2), gap=.02)

    # 4. Beside it, over one and under the next; the sky sweeps by.
    v = tau/3.6
    s = fly(8, lambda t: (4.3*t, -.80*sin(v*t), 1.5+.12*sin(.7*t)),
            lambda ship: lambda t: (ship(t)[0]-.90*cos(math.pi*smooth(t/8)), .68*ship(t)[1], .05*sin(math.pi*t/8)), 4,
            weight=2.2, roll=((3.0, 1.3, 360),), look=lambda t, x, y: (x, .14*sin(v*t)), lag=.25)
    for n, size in enumerate((1.02, 1.05, 1.08, 1.05)):
        t = (.25+.5*n)*3.6
        x, y, z = s.ship(t)
        s.rock(x, y + (-1 if n % 2 else 1)*(size+.15), z+.82, size, None, 16)
    s.strew(16, (.10, .8), (2.8, 13), wide=1.2)
    s.strew(12, PEBBLES, (.6, 2.2), wide=1.5, gap=.02)

    # 5. An eight round two giants.
    b = lambda t: tau*(t-.35)/6.6
    s = fly(7, lambda t: (3.7*sin(b(t)), .45*sin(b(t)+.8), 5.1-2.7*sin(2*b(t))),
            lambda ship: lambda t: (.38*ship(t-.1)[0], .25*ship(t)[1]-.05, -.05+.25*sin(tau*t/7)), 5, weight=1.6, lag=.25)
    s.rock(-1.87, .05, 5.1, 1.2, 3, 12, 2)
    s.rock(1.87, -.05, 5.1, 1.2, 0, -11, 11)
    s.strew(15, (.08, .9), (5, 22))
    s.strew(4, PEBBLES, (.8, 3), gap=.02)

    # 6. Before it, looking back: it swings round what the camera has already passed.
    u = tau/4.4
    s = fly(7, lambda t: (2.15*sin(u*t+.5), .45*sin(.6*u*t), -4.2*t),
            lambda ship: lambda t: (1.12*ship(t+.27)[0], .8*ship(t+.27)[1]-.08, -4.2*(t+.28)+.12*sin(.8*t)), 6,
            weight=2.2, look=lambda t, x, y: (x+.42*sin(u*t+.5), y))
    for t, side, size in (.75, 180, 1.6), (2.95, 0, 1.9), (5.15, 180, 1.9):
        s.beside(t, side, size, .10)
    s.strew(12, (.08, .8), (2.2, 14))
    s.strew(10, PEBBLES, (.7, 2), gap=.02)

    # 7. The slingshot: behind the greatest of them, out of sight, and back past the camera.
    s = take(4.9, (1, (-12.4, 1.4, 14.2), (-8.6, 1.1, 12.0), (-4.6, .7, 9.9), (-.3, .25, 9.2), (3.6, -.05, 7.0), (3.0, -.05, 3.2), (-.3, .02, 1.45), (-2.7, .05, .75),
                   (-5.4, .1, -1.0), (-8.2, .1, -2.9), (-11, .1, -4.8)),
             lambda ship: lambda t: (.02*t, -.1, -.35+.03*t), 7, weight=1.6, lag=.3)
    s.rock(-.1, .1, 5.7, 2.05, 0, 7, 11)
    s.strew(18, (.08, .9), (4, 22))
    s.strew(4, PEBBLES, (.8, 3), gap=.02)

    # 8. On its side through the gap between two, up behind the right one and back over the camera.
    s = take(7, (.64, (-1.0, .5, -7.0), (-.8, .4, -4.0), (-.5, .25, -1.0), (-.15, .1, 2.0), (0, 0, 5.0), (0, 0, 8.0), (.3, -.2, 11.0), (2.2, -.8, 13.0), (4.7, -1.5, 11.6),
                    (5.2, -1.9, 8.6), (3.9, -1.7, 5.8), (1.7, -1.1, 3.9), (-1.0, -.6, 2.2), (-3.8, -.4, .6), (-6.6, -.2, -1.0), (-9.4, 0, -2.6)),
             lambda ship: lambda t: (.12*sin(.5*t), .05-.02*t, brake(4.7*t-2.3, 1.6)-.12*t), 8,
             weight=2.0, roll=((.6, .8, 90), (2.5, .8, -90)), lag=.3)
    s.rock(-1.95, -.05, 8.0, 1.55, 1, -9, 1)
    s.rock(2.02, .10, 8.3, 1.60, 3, 8, 10)
    s.strew(14, (.06, .8), (3, 20))
    s.strew(8, PEBBLES, (.7, 3), gap=.02)
    return out
