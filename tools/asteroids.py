"""What the asteroid demo (make asteroids) shows: rocks, their paint, the flight and the camera.

Lengths are units of 27 m, in which the X-wing has a radius of .25. The camera's axes are the
world's: x to the right, y down, z ahead. It moves, but never turns: the page is a window that
slides over a larger picture, so the painted sky stays right, and so does the perspective.
Nothing here needs more than Python itself.
"""
import math
import random

try:
    from . import chase_sky, nebula, spaceship
except ImportError:
    import nebula
    import chase_sky
    import spaceship

dot, cross, unit, smooth = spaceship.dot, spaceship.cross, spaceship.unit, spaceship.smooth
LIGHT = unit(chase_sky.sunlight())   # to the sun of the sky, for the planets as for ship and rocks: on the
                                    # left, above and a little beyond what the camera sees
SHIP = .25                          # radius of the X-wing's ball

# ---- rocks ------------------------------------------------------------------
SIDE_U, SIDE_V = 32, 48             # texels of a cube's side; six of them are a sheet
LODS = (5, 3, 2, 1)                 # faces along the edge of a side; the last is for a few pixels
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


def lumpy(d):
    """A long potato with knobs and hollows."""
    x, y, z = d
    return 1/math.sqrt((x/1.30)**2 + (y/.86)**2 + (z/.98)**2) + 1.7*(height(d)-1)


def lobes(d):
    """A small body that has come to rest against a greater one, dust in the gap."""
    out = 0
    for c, size in (((.30, .10, -.06), .78), ((-.62, -.20, .16), .50)):
        along = dot(c, d)
        out += max(0, along + math.sqrt(max(0, along*along - dot(c, c) + size*size)))**5      # nearly the farther one
    return out**(1/5) + .75*(height((d[1], d[2], d[0]))-1)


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
FORMS = lumpy, shard, lobes, bitten


def cuts(seed):
    """Where a cube is cut into faces, along each of its axes, for each level of detail.  A finer level
    has all cuts of the coarser one, so that it can begin as the same body."""
    r, out = random.Random(seed), {n: [] for n in LODS}
    for _ in range(3):
        whole, half, low = [0, 1], [0, .5, 1], .5*r.uniform(.44, .56)
        some = [0, low, .5, 1]
        many = [0, low, .5, .5*r.uniform(1.63, 1.71), .5*r.uniform(1.31, 1.37), 1]
        lower = r.random() < .5             # which half has the more faces
        for n, line in zip(LODS, (many, some, half, whole)):
            out[n].append(sorted(round(1-v if lower else v, 6) for v in line))
    return out


CUTS = cuts(4)


def lines(count, side):
    """The cuts of a side: to its right and down."""
    out = []
    for axis in AXES[side][1:]:
        line = CUTS[count][max(range(3), key=lambda c: abs(axis[c]))]
        out.append(line if sum(axis) > 0 else [round(1-v, 6) for v in reversed(line)])
    return out


def rock_mesh(count, coarse=None):
    """Directions of the corners, first those of the coarser mesh; faces: corners, side, left, right,
    top and bottom on the side, number of the coarser mesh's face that they are a part of; where each
    corner lies on the coarser mesh; the corners' numbers by their places on the cube."""
    corners, known, faces, on = [], {}, [], []
    if coarse:
        corners, known, on = [*coarse[0]], {**coarse[3]}, [{k: 1} for k in range(len(coarse[0]))]
    # Even rows of faces look like a mirror ball: the corners move aside, by up to a quarter of a face.
    r = random.Random(2)
    for side in range(6):
        across, down = lines(count, side)
        for i in range(count):
            for j in range(count):
                v = []
                for a, b in ((i, j+1), (i, j), (i+1, j), (i+1, j+1)):
                    p, q = across[a], down[b]
                    d = direction(side, p, q)
                    key = tuple(round(c, 6)+0. for c in d)
                    if key not in known:
                        known[key] = len(corners)
                        if coarse is None:
                            d, parts = unit([c + r.uniform(-.25, .25)*math.pi/2/count for c in d]), {}
                        else:
                            d, parts = between(coarse, side, p, q, r)
                        corners.append(d)
                        on.append(parts)
                    v.append(known[key])
                p, q = (across[i]+across[i+1])/2, (down[j]+down[j+1])/2
                faces.append((v, side, across[i], across[i+1], down[j], down[j+1], coarse and face_at(coarse, side, p, q)))
    return corners, faces, on, known


def face_at(mesh, side, p, q):
    """The number of the face with this point of a side."""
    return min((n for n, (_, s, left, right, top, bottom, _) in enumerate(mesh[1]) if s == side),
               key=lambda n: max(mesh[1][n][2]-p, p-mesh[1][n][3], mesh[1][n][4]-q, q-mesh[1][n][5]))


def between(mesh, side, p, q, r):
    """A finer mesh's corner: its direction, on the same edge or face as in the coarser mesh, and that
    as a sum of the directions of the corners there."""
    corners, faces, *_ = mesh
    v, _, left, right, top, bottom, _ = faces[face_at(mesh, side, p, q)]
    x, y = (p-left)/(right-left), (q-top)/(bottom-top)
    if 0 < x < 1 and 0 < y < 1:             # inside of a face it may lie anywhere
        x, y = x+r.uniform(-.07, .07), y+r.uniform(-.07, .07)
    shares = (1-x)*y, (1-x)*(1-y), x*(1-y), x*y
    d = unit([sum(s*corners[k][c] for s, k in zip(shares, v)) for c in range(3)])
    return d, spread(corners, v, d)


def spread(corners, v, d):
    """A direction as a sum of those of a face's four corners.  1/height is linear in the direction on
    a plane, so the same factors give it there from the corners' (of both pairs of triangles the mean)."""
    parts = {}
    for cut in ((0, 1, 2), (0, 2, 3)), ((1, 2, 3), (1, 3, 0)):
        share = []
        for t in cut:
            a, b, c = (corners[v[k]] for k in t)
            whole = triple(a, b, c)
            share.append((min(s := [triple(d, b, c)/whole, triple(a, d, c)/whole, triple(a, b, d)/whole]), t, s))
        for k, s in zip(*max(share)[1:]):
            parts[v[k]] = parts.get(v[k], 0) + s/2
    return parts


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


def fitted(count, corners, faces, *_):
    """Heights of the corners for each form, so that the faces lie as close to it as they can and are
    as flat as they can.  Taken at the corners alone, faces across an edge of the form are bent: the
    DSP takes them for turned away as a whole and leaves holes, and each level of detail is of
    another size.  On a plane 1/height is linear in the direction, so both are linear in that."""
    spots = []
    for side, p, q in SPOTS:
        d = direction(side, p, q)
        spots.append(spread(corners, faces[face_at((corners, faces), side, p, q)][0], d))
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


MESHES = [rock_mesh(LODS[-1])]          # from the coarsest on
for n in LODS[-2::-1]:
    MESHES.insert(0, rock_mesh(n, MESHES[0]))
HEIGHTS = [fitted(n, *mesh) for n, mesh in zip(LODS, MESHES)]
HEIGHTS[-1] = [[.88*h for h in form] for form in HEIGHTS[-1]]       # a cube looks larger than a ball of its volume
OUT = 1.5                           # so far the coarsest body's corners may stick out of the ball
TOPS = [max(max(forms[k]) for forms in HEIGHTS) for k in range(len(FORMS))]
HEIGHTS = [[[h/top for h in form] for form, top in zip(forms, TOPS)] for forms in HEIGHTS]
NORMALS = [[normals(corners, faces, heights) for heights in forms] for (corners, faces, *_), forms in zip(MESHES, HEIGHTS)]
# The heights with which a finer mesh is the body of the coarser one.
SAME = [[[1/sum(s/form[k] for k, s in parts.items()) for parts in mesh[2]] for form in forms] for mesh, forms in zip(MESHES, HEIGHTS[1:])]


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
        top = max(max(map(max, bodies[:-1])), max(bodies[-1])/OUT)
        if min(map(min, bodies)) < .27*top:
            continue
        right = one = 0
        good = True
        for (corners, faces, *_), body, forms in zip(MESHES[:-1], bodies, NORMALS):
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
    """RGB of the six sides: hollows hold dark dust, edges are bare; craters of all sizes, the small
    ones by far the most, each with a dark floor, a worn bright rim and paler ground thrown out around it."""
    r = random.Random(3)
    out = [None]*(size*size)
    spots = [(unit([r.gauss(0, 1) for _ in range(3)]), r.uniform(60, 400), r.uniform(-.22, .22)) for _ in range(110)]
    pits = []
    for n in range(100):
        c, w = unit([r.gauss(0, 1) for _ in range(3)]), .30*(n+1)**-.52
        if all(dot(c, o) < math.cos(.75*(v+w)) for o, v, *_ in pits):       # an older one below would only be a blot
            pits.append((c, w, r.uniform(.5, 1), r.uniform(0, math.tau)))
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
                tone += .22*solid(d, 4.5, 3) + .13*solid(d, 15, 2)
                for c, w, fresh, turn in pits:
                    far = math.acos(max(-1, min(1, dot(c, d))))/w
                    if far < 2.4:
                        worn = 1 + .5*math.sin(turn + 9*dot(cross(c, d), a)/w)
                        tone += fresh*(-.34*math.exp(-(far/.74)**4) + .24*worn*math.exp(-((far-1)/.20)**2) + .07*math.exp(-((far-1.4)/.5)**2))
                tone += r.uniform(-.05, .05)
                rust = max(0, 1.3*solid(d, 2.1, 3) + .1)
                tone = max(.10, min(1.12, tone))
                out[(top+j)*size + left+i] = tuple(255*tone*c for c in (.79+.03*rust, .75-.04*rust, .70-.13*rust))
    return out


# Tints of the palettes and the kinds of rocks: stretch, axis on which they turn, tint.
TINTS = ((1, .97, .93), (1.02, .92, .82), (.80, .83, .88))      # stony, reddish, dark with carbon
AMBIENT, LAMP = (.25, .27, .33), (1.50, 1.34, 1.12)
TURNS = 512                         # steps of a rock's turn in the tables; between two of them the
                                    # 68030 works out the turn of the larger ones


def kinds(count):
    """Stretch, axis on which they turn, tint; every third tumbles: its axis turns as well."""
    r = random.Random(8)
    any_axis = lambda: unit([r.gauss(0, 1) for _ in range(3)])
    stretches = (1, .82, .92), (.70, 1, .80), (.92, .66, 1), (1, 1, .74), (1, .95, 1), (.66, .78, 1)
    return [(stretches[n % 6], any_axis(), (n + n//6) % 3, any_axis() if n % 3 == 2 else None) for n in range(count)]


KINDS = kinds(12)


def turned(axis, i):
    """The matrix that turns by i steps."""
    c, s, k, rows = math.cos(math.tau*i/TURNS), math.sin(math.tau*i/TURNS), axis, []
    for p in range(3):
        line = [c*(p == q) + (1-c)*k[p]*k[q] for q in range(3)]
        line[(p+1) % 3] -= s*k[(p+2) % 3]
        line[(p+2) % 3] += s*k[(p+1) % 3]
        rows.append(line)
    return rows


def times(a, b):
    return [[sum(a[p][q]*b[q][w] for q in range(3)) for w in range(3)] for p in range(3)]


def turning(kind):
    """For each step of a turn, and the first again: nine matrix elements and the light as the rock's
    mesh sees it."""
    stretch, axis, _, tumble = KINDS[kind]
    r, out = random.Random(40+kind), []
    a = unit([r.gauss(0, 1) for _ in range(3)])
    b = unit(cross(a, [r.gauss(0, 1) for _ in range(3)]))
    first = a, b, cross(a, b)
    for i in range(TURNS+1):
        rows = times(turned(axis, i), times(turned(tumble, i), first) if tumble else first)
        light = unit([dot(LIGHT, [row[w] for row in rows])/stretch[w] for w in range(3)])
        out.append([row[w]*stretch[w] for row in rows for w in range(3)] + light)
    return out


def belt(sky, width, rows, fx, fy, count=1300):
    """Hundreds of rocks far away, painted into the sky. Most of them lie in a band across it."""
    r = random.Random(12)
    for _ in range(count):
        x = r.uniform(-.5, .5)*width/fx
        y = .05 + .16*x + r.gauss(0, .07 if r.random() < .6 else .28)
        size = .0011*9**(r.random()**2)                       # its radius at a distance of 1
        dim = (.42 + .5*(size/.01)**.5)*r.uniform(.75, 1.15)    # the haze of the dust before it
        tint = [dim*c*t for c, t in zip((196, 178, 156), r.choice(TINTS))]
        waves = [(k, r.uniform(-.22, .22)/k**.5, r.uniform(0, math.tau)) for k in (1, 2, 3, 5)]
        flat, turn = r.uniform(.6, 1), r.uniform(0, math.pi)
        c, s = math.cos(turn), math.sin(turn)
        i, j, wide, high = x*fx + width/2, y*fy + rows/2, 1.4*size*fx, 1.4*size*fy
        for v in range(max(0, math.floor(j-high)), min(rows, math.ceil(j+high)+1)):
            for u in range(max(0, math.floor(i-wide)), min(width, math.ceil(i+wide)+1)):
                part = glow = 0
                for k in range(16):
                    a, b = (u + (k % 4+.5)/4 - i)/(size*fx), (v + (k//4+.5)/4 - j)/(size*fy)
                    a, b = a*c + b*s, (b*c - a*s)/flat
                    edge = 1 + sum(h*math.cos(n*math.atan2(b, a)+p) for n, h, p in waves)
                    away = math.hypot(a, b)/edge
                    if away < 1:
                        nose = a/edge*c - b/edge*s, a/edge*s + b/edge*c, -math.sqrt(1-away*away)
                        part += 1/16
                        glow += (.10 + .9*max(0, dot(nose, LIGHT)))/16
                if part:
                    old = sky[v*width+u]
                    old = (old >> 11)*255/31, (old >> 5 & 63)*255/63, (old & 31)*255/31
                    new = [min(255, o*(1-.55*part) + glow*t) for o, t in zip(old, tint)]      # dust before it
                    sky[v*width+u] = int(new[0]*31/255+.5) << 11 | int(new[1]*63/255+.5) << 5 | int(new[2]*31/255+.5)
    return sky


# ---- the flight -------------------------------------------------------------
RATE = 200                          # ticks a second
TICKS = 16384                       # of one round; then ship, camera and rocks are where they were
ROUND = TICKS/RATE                  # seconds
SPEED = 5.0                         # units a second
COURSE = math.radians(38)           # to the right of straight ahead; it never changes
AHEAD, RIGHT = (math.sin(COURSE), 0, math.cos(COURSE)), (math.cos(COURSE), 0, -math.sin(COURSE))
PARTS = 32                          # the film's lists of rocks; there is no cut between them

ROCKS = 21                          # in a picture, for strew(); the DSP takes 25 and the ship
TAN = .5471, .4103                  # half the page at a distance of 1
PAN = .8206, .2051                  # how far the window's middle can go
COVER, MOST_COVER = .42, .56        # of the page: as much ship and rocks may cover, overdraw counted; with a great one
TIME, MOST_TIME = 59, 64            # milliseconds for a picture of 256 columns; with a great rock
PEBBLES = .015, .04                 # they tell how fast it goes
FAR = 340                           # a rock is seen from so many radii on: two pixels wide
CLEAR = 110                         # and never farther ahead than that
NEAREST = .56                       # the ship
GAP = .22                           # between the ship's ball and a great rock's, if there is room


class Ring:
    """A closed quintic B-spline: control points equally far apart in time, the first one follows the
    last. Smooth up to the fourth derivative, so nothing on it jerks. It passes near its points only."""
    def __init__(self, points):
        self.points, self.pace = points, len(points)/ROUND

    def at(self, t, order=0):
        """Its value, or a derivative by the time."""
        first, u = divmod(t*self.pace, 1)
        first, power = int(first)-2, 5-order
        scale = self.pace**order/math.factorial(power)
        weights = [scale*sum((-1)**k*math.comb(6, k)*max(0, u+5-j-k)**power for k in range(6)) for j in range(6)]
        rows = [self.points[(first+j) % len(self.points)] for j in range(6)]
        return [sum(w*row[c] for w, row in zip(weights, rows)) for c in range(len(rows[0]))]


class Course:
    """Where the ship is beside its straight way, worked out from what the pilot does: how far it banks
    and how hard it climbs, for how long. After a round it is where it was, as fast as it was."""
    def __init__(self, turns, climbs, leans, weight, step):
        self.step, self.count = step, round(ROUND/step)
        pull = [self.smooth(turns, .3, lambda angle: weight*math.tan(math.radians(angle))), self.smooth(climbs, .3)]
        self.lean = self.smooth(leans, .2, math.radians)
        self.tables = []                    # place, speed and pull, to the right and up
        for a in pull:
            a = [v - sum(a)/len(a) for v in a]
            n, v, x = self.count, [0], [0]
            for i in range(n-1):
                v.append(v[i] + step*(a[i]+a[i+1])/2)
            v = [u - sum(v)/n - step*step*(a[(i+1) % n]-a[i-1])/24 for i, u in enumerate(v)]
            slip = sum(step*v[i] + step*step*(2*a[i]+a[(i+1) % n])/6 for i in range(n))/ROUND
            v = [u - slip for u in v]
            for i in range(n-1):
                x.append(x[i] + step*v[i] + step*step*(2*a[i]+a[i+1])/6)
            self.tables.append((x, v, a))

    def smooth(self, spans, soft, form=lambda v: v):
        """From, to (seconds), value: each of them begins and ends softly."""
        out = []
        for i in range(self.count):
            t, total = i*self.step, 0
            for first, last, value in spans:
                for turn in (-ROUND, 0, ROUND):
                    if first-5*soft < t+turn < last+5*soft:
                        total += form(value)*(math.erf((t+turn-first)/soft/math.sqrt(2)) - math.erf((t+turn-last)/soft/math.sqrt(2)))/2
            out.append(total)
        return out

    def at(self, t, order=0):
        """Its place, or a derivative by the time: to the right, up."""
        i, h = divmod(t/self.step, 1)
        i, h, out = int(i) % self.count, h*self.step, []
        for x, v, a in self.tables:
            p, rate = a[i], (a[(i+1) % self.count]-a[i])/self.step
            out.append((x[i] + h*(v[i] + h*(p/2 + h*rate/6)), v[i] + h*(p + h*rate/2), p + h*rate)[order])
        return out

    def leaning(self, t):
        i, h = divmod(t/self.step, 1)
        return self.lean[int(i) % self.count]*(1-h) + self.lean[int(i+1) % self.count]*h


def outside(dx, dy, dz, x, y, size):
    """Is the ball wholly beyond one side of the page?"""
    for a, middle, half in ((dx, x, TAN[0]), (dy, y, TAN[1])):
        low, high = middle-half, middle+half
        if a - high*dz > size*math.hypot(1, high) or low*dz - a > size*math.hypot(1, low):
            return True
    return False


def covered(dx, dy, dz, x, y, size):
    """How much of the page a ball covers."""
    if dz <= size:
        return 1
    r, x, y, total = size/math.sqrt(dz*dz-size*size), dx/dz-x, dy/dz-y, 0
    for k in range(8):
        v = TAN[1]*(k-3.5)/4 - y
        if abs(v) < r:
            half = math.sqrt(r*r-v*v)
            total += max(0, min(TAN[0], x+half) - max(-TAN[0], x-half))
    return total/(16*TAN[0])


def effort(size, dz, part):
    """Milliseconds that a rock takes of a picture with 256 columns, by its size and by how much of the
    page it covers.  Fitted to live pictures in Hatari, good enough to see where it becomes too much."""
    s = 1.6*size/max(dz, size)
    if s < .03:
        return .15 + 4.3*s
    if s < .08:
        return .4 + 5.3*s + 59*s*s
    whole = math.pi*(size/max(dz, size))**2/(4*TAN[0]*TAN[1])
    return (.8 + 13.1*s + 22.5*s*s if s < .275 else 5.9 + 31*whole)*min(1, .2+.8*part/whole)


class Flight:
    """One take without an end. Great rocks lie on the ship's way, and it does something about each of
    them: a long curve around it, a hop, a dive, a quick turn aside. The camera flies along.
    After a round all is ROUND*SPEED farther on and the same again, the rocks as well."""
    STEP = .04

    def __init__(self, dodges, camera, seed, weight=1.3):
        """dodges: seconds, the rock's radius, and on which side of the ship it is then: 0 is right, 90 above.
        camera: where it sees the ship (right, down, both at a distance of 1), how far ahead of it,
        how loosely it follows (seconds) and how much room there is before the ship's nose."""
        self.course, self.weight = Course(TURNING, CLIMBING, LEANING, weight, self.STEP), weight
        self.view = Ring([(x, y, math.log(z), lag, room) for x, y, z, lag, room in camera])
        self.random, self.rocks, self.along = random.Random(seed), [], []
        self.count = round(ROUND/self.STEP)
        n = self.count
        aside = [self.course.at(i*self.STEP) for i in range(n)]
        # The camera keeps away from the great rocks and looks away from them as they pass.
        turned = [[0, 0] for _ in range(n)]
        for t, size, side in dodges:
            for k in range(-60, 61):
                pulse = math.exp(-.5*(k*self.STEP/.75)**2)
                here = turned[round((t-.25)/self.STEP+k) % n]
                here[0] -= pulse*math.cos(math.radians(side))
                here[1] += pulse*math.sin(math.radians(side))
        self.ships, self.eyes, want = [], [], []
        for i in range(n):
            x, y, z, lag, room = self.view.at(i*self.STEP)
            right, down = turned[i]
            z = math.exp(z)*(1 + .4*min(1, math.hypot(right, down)))
            x, y = x+.16*right, y-.10*down
            reach = math.ceil(3*lag/self.STEP)
            bell = [math.exp(-.5*(j*self.STEP/lag)**2) for j in range(-reach, reach+1)]
            loose = [sum(w*aside[(i+j) % n][c] for j, w in enumerate(bell, -reach))/sum(bell) for c in (0, 1)]
            self.ships.append(self.place(i*self.STEP, aside[i]))
            t = math.tau*i/n                # a hand holds it
            shake = .010*z*math.sin(19*t), .008*z*math.sin(23*t+1), .012*z*math.sin(14*t+2)
            eye = [p-q+s for p, q, s in zip(self.place(i*self.STEP, loose), (x*z, y*z, z), shake)]
            self.eyes.append(eye[:2] + [min(eye[2], self.ships[i][2]-NEAREST)])
            d = [p-q for p, q in zip(self.ships[i], self.eyes[i])]
            aim = []                        # the ship itself has to stay on the page
            for at, more, half in ((d[0]/d[2], room+.3*right, TAN[0]-.24/d[2]), (d[1]/d[2], .2*down, TAN[1]-.2/d[2])):
                aim.append(at + max(-half, min(half, more)))
            want.append(aim)
        bell = [math.exp(-.5*(j*self.STEP/.3)**2) for j in range(-22, 23)]
        self.window = [[max(-m, min(m, sum(w*want[(i+j) % n][c] for j, w in enumerate(bell, -22))/sum(bell))) for c, m in enumerate(PAN)]
                       for i in range(n)]
        self.load = [0]*n                   # rocks that are seen, and how much of the page is covered
        self.cover = [.12/(q[2]-e[2])**2 for q, e in zip(self.ships, self.eyes)]
        self.time = [15.8 + 10.8/z + 6.9/(z*z) for z in (q[2]-e[2] for q, e in zip(self.ships, self.eyes))]
        self.steps = [self.moved(i) for i in range(-2*n, 3*n)]

    @staticmethod
    def place(t, aside):
        return [SPEED*t*a + aside[0]*r - aside[1]*(c == 1) for c, (a, r) in enumerate(zip(AHEAD, RIGHT))]

    def ship(self, t):
        return self.place(t, self.course.at(t))

    def moved(self, i):
        turn, i = divmod(i, self.count)
        on = [turn*ROUND*SPEED*a for a in AHEAD]
        return [p+q for p, q in zip(self.eyes[i], on)], [p+q for p, q in zip(self.ships[i], on)], self.window[i]

    def look(self, i):
        """Camera, ship and window at a step of any round."""
        return self.steps[i + 2*self.count]

    def between(self, t):
        i, f = divmod(t/self.STEP, 1)
        a, b = self.look(int(i)), self.look(int(i)+1)
        return [[p+(q-p)*f for p, q in zip(u, v)] for u, v in zip(a, b)]

    def bank(self, t):
        """As an aeroplane flies a turn: the lift carries the weight and pulls it round. It begins a
        little before the turn does. Never as far as on its back."""
        (right, up), (side, rise) = self.course.at(t+.12, 2), self.course.at(t, 1)
        across = right*SPEED/math.hypot(SPEED, side)            # what is not along the way
        return math.atan2(across, self.weight + .3*max(-self.weight, up))

    def attitude(self, t):
        side, rise = self.course.at(t, 1)
        ahead = unit([SPEED*a + side*r - rise*(c == 1) for c, (a, r) in enumerate(zip(AHEAD, RIGHT))])
        level = unit(cross(ahead, (0, -1, 0)))
        if dot(level, RIGHT) < 0:
            level = [-c for c in level]
        above = cross(level, ahead)
        if above[1] > 0:
            above = [-c for c in above]
        angle = self.bank(t) + self.course.leaning(t)
        top = [p*math.cos(angle) + q*math.sin(angle) for p, q in zip(above, level)]
        nose = unit([p + .05*q for p, q in zip(ahead, top)])
        return nose, unit([p - dot(top, nose)*q for p, q in zip(top, nose)])

    # ---- the rocks
    def when(self, place):
        """The step at which the ship is abreast of it."""
        return dot(place, AHEAD)/SPEED/self.STEP

    def fits(self, place, size, gap, hides=.2):
        """Clear of the ship, of the other rocks and, while it can be seen, of the camera; and it is
        not before the ship for more than HIDES seconds."""
        whole = ROUND*SPEED
        along = dot(place, AHEAD)
        for (p, s, *_), there in zip(self.rocks, self.along):
            turn = round((along-there)/whole)
            if abs(along-there-turn*whole) < size+s+.02 and math.dist(place, [a+turn*whole*b for a, b in zip(p, AHEAD)]) < size+s+.02:
                return False
        abreast, reach = self.when(place), (size+SHIP+gap)/SPEED/self.STEP
        for i in range(math.floor(abreast-reach), math.ceil(abreast+reach)+1):
            if math.dist(place, self.look(i)[1]) < size+SHIP+gap:
                return False
        # What the camera passes has to be off the page before the lens is too near for it, or it is too
        # far to the side.
        low, high, last, hidden, (px, py, pz) = -1.1*size, 1.66*size+.03, None, 0, place
        for i in range(math.floor(abreast-3/self.STEP), math.ceil(abreast+(4+3*size)/self.STEP)):
            (ex, ey, ez), ship, window = self.look(i)
            dx, dy, dz = px-ex, py-ey, pz-ez
            before, last = last, (dx, dy, dz, *window)
            if before and min(before[2], dz) < 4*size and max(before[2], dz) > low:
                for k in range(5):          # it may be gone between two steps
                    x, y, z, wx, wy = (a+(b-a)*k/4 for a, b in zip(before, last))
                    if low < z < 4*size and (z < high or abs(x) > 1.95*z or abs(y) > 1.65*z) and not outside(x, y, z, wx, wy, size+.05):
                        return False
            if 0 < dz < ship[2]-ez+size:
                d = ship[0]-ex, ship[1]-ey, ship[2]-ez
                along = (dx*d[0]+dy*d[1]+dz*d[2])/dot(d, d)
                if 0 < along < 1 and math.dist(last[:3], [along*c for c in d]) < size+.6*SHIP*along:
                    hidden += self.STEP
        return hidden <= hides

    def sight(self, place, size, late=False):
        """When it may be seen: steps of any round, only every fourth while it is far ahead. A greater one
        comes into the lists at the beginning of a part, if possible while it is off the page or behind
        the ship or a great rock. None: a great one that would be seen to appear. LATE: as late as can be."""
        abreast, (px, py, pz), wide, pace = self.when(place), place, size+.03, AHEAD[2]*SPEED*self.STEP
        first, end = math.floor(abreast-min(CLEAR, size*FAR)/pace), math.ceil(abreast+(4+3*size)/self.STEP)

        def shown(i):
            (ex, ey, ez), _, (x, y) = self.look(i)
            return 0 < pz-ez < size*FAR and not outside(px-ex, py-ey, pz-ez, x, y, wide)

        if late:
            part = self.count//PARTS
            begins = range(math.floor(abreast-2/self.STEP)//part*part, first, -part)
            first = next((i for i in begins if not shown(i) or self.hidden(place, size, i)), first)
        elif size*FAR > CLEAR:
            part = self.count//PARTS
            begins = range(-(-first//part)*part, math.floor(abreast-.5*CLEAR/pace), part)
            if size > 1.3:                  # it may come from farther away, but unseen
                begins = [*reversed(begins), *range(begins[0]-part, math.floor(abreast-min(2*CLEAR, size*FAR)/pace), -part)]
            first = next((i for i in begins if not shown(i) or self.hidden(place, size, i)), None)
            if first is None:
                if size > 1.3:
                    return None
                first = begins[0]
        out, close = [], max(first, math.floor(abreast-3/self.STEP))
        for i in range(first, close, 4):
            if shown(i):
                out += range(i, min(i+4, close))
        return out + [i for i in range(close, end) if shown(i)]

    def hidden(self, place, size, i):
        """Behind the ship's body or a great rock?"""
        eye, ship, _ = self.look(i)
        a, whole = [p-e for p, e in zip(place, eye)], ROUND*SPEED
        before = [(ship, .22*SHIP)]
        for p, s, *_ in self.rocks:
            if s > 1:
                turn = math.ceil(dot([e-q for e, q in zip(eye, p)], AHEAD)/whole)
                before += [([q+k*whole*c for q, c in zip(p, AHEAD)], .6*s) for k in (turn, turn-1)]
        for p, r in before:
            b = [q-e for q, e in zip(p, eye)]
            if 0 < b[2] < a[2] and math.hypot(a[0]/a[2]-b[0]/b[2], a[1]/a[2]-b[1]/b[2]) < r/b[2] - size/a[2]:
                return True
        return False

    def room(self, place, size, seen, parts, cover, time):
        """Is there room for it at all these steps, on the page and in the time for a picture?"""
        for i, part in zip(seen, parts):
            k = i % self.count
            if part >= .004 and self.cover[k]+part > cover or self.time[k] + effort(size, place[2]-self.look(i)[0][2], part) > time:
                return False
        return True

    def covers(self, place, size, seen):
        """How much of the page it covers at these steps."""
        out = []
        for i in seen:
            eye, _, (x, y) = self.look(i)
            dz = place[2]-eye[2]
            if size < .07*dz:
                out.append(math.pi*(size/dz)**2/(4*TAN[0]*TAN[1]))
            else:
                out.append(covered(place[0]-eye[0], place[1]-eye[1], dz, x, y, size))
        return out

    def put(self, place, size, seen, parts):
        r = self.random
        for i, part in zip(seen, parts):
            self.load[i % self.count] += 1
            self.cover[i % self.count] += part
            self.time[i % self.count] += effort(size, place[2]-self.look(i)[0][2], part)
        # Degrees a second, the great ones slower. It has to have turned whole times after a round.
        turn = r.choice((-1, 1))*(r.uniform(6, 13) if size > 1 else r.uniform(8, 30))
        rate = 65536//TICKS*round(turn/360*TICKS/RATE)
        self.along.append(dot(place, AHEAD))
        self.rocks.append((place, size, r.randrange(len(KINDS)), r.randrange(65536), rate, r.randrange(len(SHAPES)), seen))

    def great(self, t, size, side):
        """A great rock, as close to the ship at this moment as the camera and the page allow."""
        ship, found = self.ship(t), []
        for part in (1, .88, .76, .64, .52):
            s = part*size
            for turn, along in [(t, l) for l in (0, .7, -.7) for t in (0, 20, -20, 40, -40)]:
                angle = math.radians(side+turn)
                c, up = math.cos(angle), math.sin(angle)
                for k in range(60):
                    value = 4*part - .08*k - abs(turn)/60 - abs(along)/3
                    if found and value+1.2 < max(found)[0]:
                        break
                    r = s+SHIP+GAP+.1*k
                    place = [p + r*(c*q - up*(n == 1)) + along*a for n, (p, q, a) in enumerate(zip(ship, RIGHT, AHEAD))]
                    if self.fits(place, s, GAP-.02, .5):
                        seen = self.sight(place, s)
                        parts = self.covers(place, s, seen or ())
                        if seen and self.room(place, s, seen, parts, MOST_COVER, MOST_TIME):
                            found.append((value+4*min(.3, max(parts)), s, GAP+.1*k, turn, place, seen, parts))
                            break
        if found:
            _, s, gap, turn, place, seen, parts = max(found)
            self.put(place, s, seen, parts)
            return round(s, 2), round(gap, 2), turn, round(max(parts), 2)

    def press(self, every, sizes, near, most=ROCKS, slots=None):
        """One rock after another straight in the pilot's way: each lies where the ship would be if it
        had not begun to turn a moment ago, and the ship just clears it. So every curve has its reason."""
        r, left = self.random, []
        for n in slots or range(round(ROUND/every)):
            best = None
            for k in range(150):
                if best and k > 60:
                    break
                t = (n + r.uniform(.1, .9))*every
                size = sizes[0]*(sizes[1]/sizes[0])**(r.random()*(1 if k < 60 else .5))
                now, (a, b), (c, d) = self.course.at(t), self.course.at(t-.9), self.course.at(t-.9, 1)
                # To which side it would have flown on, and the more at random the less it turns.
                off = [a+.9*c-now[0], b+.9*d-now[1]]
                angle = math.atan2(off[1], off[0]) + r.gauss(0, .35 + .9/(1+4*math.hypot(*off)) + .02*k)
                gap = near[0]*(near[1]/near[0])**r.random()
                away = size+SHIP+gap
                x, up = away*math.cos(angle), away*math.sin(angle)
                place = [p + x*q - up*(m == 1) for m, (p, q) in enumerate(zip(self.ship(t), RIGHT))]
                value = size - 1.5*gap
                if best and value <= best[0] or not self.fits(place, size, gap-.01, .24):
                    continue
                seen = self.sight(place, size, late=True)
                parts = self.covers(place, size, seen or ())
                # It has to be seen for a while before it is there.
                if seen and sum(self.when(place)-1.2/self.STEP < i < self.when(place) for i in seen) > .3/self.STEP and \
                        all(self.load[i % self.count] < most for i in seen) and self.room(place, size, seen, parts, .46, TIME+2):
                    best = value, place, size, seen, parts
            if best:
                self.put(*best[1:])
            else:
                left.append(n)
        return left

    def strew(self, count, sizes, depths, gap=.05, wide=1., tries=4000, most=ROCKS, when=(0, ROUND)):
        """Rocks at random, where the camera will see them, rather where there are few."""
        r = self.random
        while count and tries:
            tries -= 1
            i = min((int(r.uniform(*when)/self.STEP) for _ in range(8)), key=self.load.__getitem__)
            if self.load[i] >= most:
                continue
            eye, _, (x, y) = self.look(i)
            size = sizes[0]*(sizes[1]/sizes[0])**(r.random()**1.7)
            z = depths[0]*(depths[1]/depths[0])**r.random()
            place = [eye[0] + z*(x + wide*TAN[0]*r.uniform(-1, 1)), eye[1] + z*(y + wide*TAN[1]*r.uniform(-1, 1)), eye[2]+z]
            if self.fits(place, size, gap):
                seen = self.sight(place, size)
                parts = self.covers(place, size, seen or ())
                if seen and all(self.load[k % self.count] < most for k in seen) and self.room(place, size, seen, parts, COVER, TIME):
                    self.put(place, size, seen, parts)
                    count -= 1
        return count

    def parts(self):
        return [Part(self, n) for n in range(PARTS)]


class Part:
    """A stretch of the flight with the rocks that are seen in it."""
    def __init__(self, flight, n):
        self.flight, self.seconds, self.begin = flight, ROUND/PARTS, n*ROUND/PARTS
        self.origin = [SPEED*self.begin*a for a in AHEAD]
        steps, tick = flight.count/PARTS, n*TICKS//PARTS
        self.rocks = []
        for place, size, kind, phase, rate, shape, seen in flight.rocks:
            # Not in a part before it is seen: it may come out from behind something just then. One
            # round's rocks are the next one's.
            inside = {math.floor(i/steps) for i in seen} | {math.floor((i+2)/steps) for i in seen[-1:]}
            for turn in range(-3, 4):
                if n - turn*PARTS in inside:
                    self.rocks.append(([p + turn*ROUND*SPEED*a - o for p, a, o in zip(place, AHEAD, self.origin)],
                                       size, kind, (phase + rate*tick) & 65535, rate, shape))

    def camera(self, t):
        return [p-o for p, o in zip(self.flight.between(self.begin+t)[0], self.origin)]

    def ship(self, t):
        return [p-o for p, o in zip(self.flight.ship(self.begin+t), self.origin)]

    def attitude(self, t):
        return self.flight.attitude(self.begin+t)

    def aim(self, t):
        return self.flight.between(self.begin+t)[2]


def shots():
    """The film, a chase without an end or a cut."""
    # Every 2.56 seconds: where the ship is seen, distance, slack, room.
    camera = [
        (.26, .10, .66, .16, .14), (.34, .02, .76, .18, .12), (.40, .04, .86, .20, .10), (.32, .10, .82, .20, .12), (.20, -.10, .90, .25, .14),
        (.10, -.06, 1.05, .32, .16), (.06, .06, 1.2, .36, .16), (.0, .14, 1.15, .32, .14), (-.14, .12, .98, .26, .12),
        (-.38, .06, .90, .22, .10), (-.56, .0, .88, .20, .08), (-.66, -.06, .86, .20, .08), (-.72, -.08, .84, .20, .08), (-.78, .0, .80, .18, .08), (-.80, .10, .86, .22, .08),
        (-.72, .12, 1.0, .28, .08), (-.50, .06, 1.2, .32, .10), (-.22, -.06, 1.45, .36, .12), (.06, -.04, 1.7, .40, .12),
        (.24, .06, 1.6, .40, .12), (.34, .12, 1.3, .34, .12), (.40, .10, 1.05, .28, .10), (.40, .0, .95, .25, .10), (.34, -.10, .92, .24, .10),
        (.24, -.06, .86, .22, .12), (.12, .04, .80, .20, .16), (.02, .10, .76, .18, .18), (-.06, .06, .74, .18, .18), (-.02, -.02, .78, .18, .18), (.06, .04, .80, .18, .18),
        (.14, .12, .72, .16, .16), (.22, .12, .66, .16, .15)]
    assert len(camera) == 32
    f = Flight(DODGES, camera, 5)
    f.report = [(t, size, side, f.great(t, size, side)) for t, size, side in DODGES]
    left = f.press(.8, (.16, .6), (.05, .3))
    f.pressed = f.press(.8, (.10, .25), (.05, .4), ROCKS+1, left)
    f.strew(40, (.25, .8), (1.8, 12), most=15, tries=2000)
    f.strew(60, (.2, 1.2), (8, 45), most=17, tries=2000)
    f.strew(260, (.07, .25), (1.5, 20), most=ROCKS, tries=5000)
    f.strew(200, PEBBLES, (.8, 3.5), gap=.02, most=ROCKS, tries=3000)
    return f.parts()


# What the pilot does, in seconds from and to. Nothing comes at regular intervals: a curve held for four
# seconds, two flicks, a hop with level wings, a while of calm.
# How far the ship banks, to the right; that pulls it round.
TURNING = [(1.2, 2.2, 14), (4.4, 8.4, -42), (9.6, 10.8, -12), (13.0, 15.6, 50), (17.6, 19.2, -16), (21.4, 22.3, -38),
           (24.9, 25.8, -60), (26.3, 27.4, 62), (27.9, 28.9, -58), (31.0, 32.8, 15), (33.4, 35.0, -13), (36.2, 40.4, 40),
           (42.2, 44.0, -12), (45.6, 46.7, -62), (48.0, 49.4, 18), (51.2, 55.4, -38), (57.0, 58.0, -10), (58.8, 60.9, 55),
           (62.4, 63.4, -26), (64.6, 66.2, 13), (67.5, 68.5, 58), (68.9, 70.0, -60), (71.4, 73.2, -14), (75.0, 79.0, 38), (80.2, 81.4, -12)]
# How hard it pulls up or down, in units a second a second.
CLIMBING = [(.6, 1.8, .8), (2.4, 3.4, -1.0), (6, 8, -.35), (9.8, 10.8, 2.0), (11.1, 12.4, -2.1), (13.4, 14.6, .5), (17.4, 18.8, -1.5),
            (19.2, 20.4, 1.5), (30.4, 31.5, 1.7), (33.2, 34.4, -1.7), (37, 40, -.45), (41.8, 42.9, -1.9), (43.5, 44.7, 2.0), (48, 49.2, .7),
            (52, 54.6, -.4), (56.2, 57.2, 2.0), (57.7, 58.9, -1.8), (64.0, 65.1, -1.7), (65.5, 66.7, 1.9), (71.4, 72.5, 1.5), (73.2, 74.5, -1.3), (76, 78, .35)]
# Where it stands on a wing and flies straight on all the same: through a narrow gate.
LEANING = [(19.5, 20.9, -50), (72.0, 73.4, 50)]

# The great rocks that are the reasons: seconds, radius, and on which side of the ship it passes: 0 is right, 90 above.
DODGES = [(2.7, 1.8, 262), (6.6, 2.6, 175), (11.2, 1.9, 255), (14.6, 2.4, 190), (18.6, 1.7, 100), (20.3, 1.5, 140), (20.3, 1.4, 320),
          (25.9, 1.4, 240), (27.5, 1.6, 180), (29.0, 1.5, 120), (32.3, 2.4, 245), (38.2, 3.0, 175), (42.9, 2.2, 110), (46.7, 1.9, 215),
          (49.8, 1.7, 90), (49.8, 1.7, 270), (53.5, 3.2, 180), (57.3, 1.9, 250), (60.3, 2.6, 185), (65.0, 2.0, 100), (68.4, 1.6, 190),
          (70.1, 1.5, 120), (72.7, 1.6, 220), (72.7, 1.4, 40), (76.6, 2.6, 180)]
