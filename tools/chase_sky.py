"""The sky of the endless chase (make_chase_film.py) for the asteroid demo, larger and without numpy.

The same numbers as its sky(): a blue veil and a band of red gas, a gas giant with a ring,
an icy moon and the glow of the sun, which stands to the left. The axes are the chase's:
x to the left, y up, z ahead. Only the stars are other ones, made by the same rule.
"""
import math
import multiprocessing
import os
import random

try:
    from . import nebula
except ImportError:
    import nebula


def unit(v):
    n = math.sqrt(v[0]*v[0] + v[1]*v[1] + v[2]*v[2])
    return v[0]/n, v[1]/n, v[2]/n


def cross(a, b):
    return a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def clip(v, low=0., high=1.):
    return low if v < low else high if v > high else v


SUN = unit((.72, .42, .30))
MOON, MOON_SIZE = unit((.60, -.03, .80)), math.radians(8)
PLANET, PLANET_SIZE = unit((-.40, -.10, .91)), math.radians(15)
BAND = unit((.25, .85, .45))
LOOK = -.07, .035, 1                # ahead for the whole picture: the ring and the moon are on it


def frame(body, tilt):
    side = unit(cross(tilt, body))
    return side, cross(body, side)


MOON_SIDE, MOON_UP = frame(MOON, (.2, 1, 0))
SIDE, UP = frame(PLANET, (.34, 1, .1))
RING = .22                          # how flat the ring is seen

known = {}


def cell(i, j, k, seed):
    """The eight corners' values, as the sums that a trilinear mix needs."""
    v = []
    for corner in range(8):
        h = ((i+(corner & 1))*374761393 + (j+(corner >> 1 & 1))*668265263 + (k+(corner >> 2))*2147483647 + seed*974634777) & 0xFFFFFFFF
        h = (h ^ h >> 13)*1274126177 & 0xFFFFFFFF
        v.append(((h ^ h >> 16) & 0xFFFF)/65535)
    if len(known) > 200000:
        known.clear()
    known[i, j, k, seed] = v
    return v


def clouds(x, y, z, seed, octaves=5):
    total = 0
    for n in range(octaves):
        s = 1 << n
        a, b, c = x*s + 17*n, y*s + 17*n, z*s + 17*n
        i, j, k = math.floor(a), math.floor(b), math.floor(c)
        a -= i
        b -= j
        c -= k
        a, b, c = a*a*(3-2*a), b*b*(3-2*b), c*c*(3-2*c)
        p, q, r, t, e, f, g, h = known.get((i, j, k, seed+n)) or cell(i, j, k, seed+n)
        p += a*(q-p)
        r += a*(t-r)
        e += a*(f-e)
        g += a*(h-g)
        p += b*(r-p)
        e += b*(g-e)
        total += (p + c*(e-p))/s
    return total/(2 - 2**(1-octaves))


def gas(d):
    x, y, z = d
    p = [clouds(2.1*x, 2.1*y, 2.1*z, seed) - .5 for seed in (5, 6, 7)]
    qx, qy, qz = (2.6*a + 2.2*b for a, b in zip(d, p))
    band = math.exp(-((dot(d, BAND) + .12*p[0])/.42)**2)
    veil = clip(clouds(qx, qy, qz, 11)*1.9 - .62)**1.5*(.25+band)
    core = clip(clouds(1.7*qx, 1.7*qy, 1.7*qz, 23)*2.1 - .95)**1.4*band
    dark = 1 - .55*clip(clouds(2.6*qx, 2.6*qy, 2.6*qz, 31)*2 - .8)*band
    sun = dot(d, SUN)
    near, wide = math.exp((sun-1)/.010), math.exp((sun-1)/.10)
    return [(a + veil*b + core*c)*dark + near*e + wide*f for a, b, c, e, f in
            zip((5, 7, 13), (26, 56, 84), (120, 58, 66), (255, 236, 200), (70, 52, 34))]


def ball(d, body, side, up, size):
    px, py = dot(d, side)/math.sin(size), dot(d, up)/math.sin(size)
    r2 = px*px + py*py
    deep = math.sqrt(max(0, 1-r2))
    return px, py, r2, [px*a + py*b - deep*c for a, b, c in zip(side, up, body)]


def bodies(d, rgb):
    """Moon, planet and ring before that colour."""
    if dot(d, MOON) > 0:
        px, py, r2, n = ball(d, MOON, MOON_SIDE, MOON_UP, MOON_SIZE)
        r = math.sqrt(r2)
        sunward = clip(.45 + .75*(px*dot(MOON_SIDE, SUN) + py*dot(MOON_UP, SUN))/max(r, 1e-6))
        if r2 < 1:
            light = clip(dot(n, SUN)*1.1 + .05)**.8
            ground = clouds(*(2.6*v+9 for v in n), 61, 5)
            hollow = clip(clouds(*(5*v+3 for v in n), 67, 4) - .55)
            air, night = r2**5*sunward, 26*clip(ground-.45)
            rgb = [clip(a*(.35+.95*ground) - hollow*b, 0, 255)*light + e + night*f + air*g for a, b, e, f, g in
                   zip((150, 176, 196), (220, 190, 150), (9, 15, 26), (.6, .9, 1.3), (70, 150, 215))]
        else:
            haze = math.exp(-min(9, r-1)/.07)*sunward
            rgb = [v + haze*c for v, c in zip(rgb, (52, 112, 170))]
    if dot(d, PLANET) > 0:
        px, py, r2, n = ball(d, PLANET, SIDE, UP, PLANET_SIZE)
        disc = r2 < 1
        if disc:
            light = clip(dot(n, SUN)*1.15 + .06)**.8
            belts = clouds(7*py + 1.1*clouds(3*n[0], 3*n[1], 3*n[2], 41), .5*n[0], .5*n[2], 43, 4)
            rgb = [(a*(.55+.75*belts) + b*(belts > .55) + r2**6*c)*light for a, b, c in
                   zip((214, 168, 122), (-20, 0, 26), (30, 46, 70))]
        else:
            halo = math.exp(-min(9, math.sqrt(r2)-1)/.05)*clip(px*dot(SIDE, SUN) + py*dot(UP, SUN) + .2)
            rgb = [v + halo*c for v, c in zip(rgb, (36, 46, 60))]
        ring = math.hypot(px, py/RING)
        if 1.35 < ring < 2.15 and not (disc and py > 0):
            a = clip(clouds(9*ring, 0, 0, 51, 3)*1.5 - .25, 0, .85)
            flat = math.sqrt(1-RING*RING)
            place = [px*s + py/RING*(RING*u + flat*p) for s, u, p in zip(SIDE, UP, PLANET)]
            depth, shade = dot(place, SUN), 1       # the planet's shadow: a cylinder away from the sun
            if depth < 0:
                shade = .3 + .7*clip((math.sqrt(max(0, dot(place, place)-depth*depth)) - .93)/.12)
            rgb = [v*(1-a) + a*c*shade for v, c in zip(rgb, (196, 176, 150))]
    return rgb


def axes():
    """Right, down and ahead of the picture."""
    ahead = unit(LOOK)
    right = unit(cross(ahead, (0, 1, 0)))
    return right, cross(ahead, right), ahead


def row(job):
    y, width, height, fx, fy = job
    right, down, ahead = axes()
    out = []

    def at(i, j):
        a, b = (i-width/2)/fx, (j-height/2)/fy
        return unit([a*r + b*d + c for r, d, c in zip(right, down, ahead)])
    for x in range(width):
        d = at(x+.5, y+.5)
        rgb = gas(d)                        # this is smooth; edges take nine looks
        if dot(d, PLANET) > math.cos(2.3*PLANET_SIZE) or dot(d, MOON) > math.cos(1.6*MOON_SIZE):
            seen = [bodies(at(x+(2*i+1)/6, y+(2*j+1)/6), rgb) for i in range(3) for j in range(3)]
            rgb = [sum(v)/9 for v in zip(*seen)]
        out.append(rgb)
    return out


def picture(width, height, fx, fy, wide=1):
    """RGB565; fx and fy are the pixels at a distance of 1, wide those of a star."""
    with multiprocessing.Pool(min(6, os.cpu_count() or 1)) as pool:
        light = pool.map(row, [(y, width, height, fx, fy) for y in range(height)], chunksize=4)
    r, (right, down, ahead) = random.Random(9), axes()
    for _ in range(2600):
        d = unit([r.gauss(0, 1) for _ in range(3)])
        bright, tint, z = r.random()**5, r.choice(((255, 236, 214), (226, 234, 255), (255, 255, 255))), dot(d, ahead)
        if z > .1 and dot(d, PLANET) < math.cos(1.02*PLANET_SIZE) and dot(d, MOON) < math.cos(1.02*MOON_SIZE):
            x, y = math.floor(dot(d, right)/z*fx + width/2), math.floor(dot(d, down)/z*fy + height/2)
            for x in range(x, x+wide):
                if 0 <= x < width and 0 <= y < height:
                    light[y][x] = [max(a, b*(.22+.78*bright)) for a, b in zip(light[y][x], tint)]
    return nebula.dither([[[clip(v, 0, 255) for v in p] for p in line] for line in light], width)


def sunlight():
    """The way to the sun in the picture's axes: x to the right, y down, z ahead."""
    return [dot(SUN, a) for a in axes()]
