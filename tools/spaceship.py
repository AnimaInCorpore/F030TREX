"""Orange interceptor for the Falcon DSP renderer. Dimensions in thousandths: x to
starboard, y to the stern, z down."""

import math

TILE = 8
INK, GLASS, IRON, STEEL, SILVER, BROWN, OCHRE, RUST, COPPER, ORANGE, AMBER, PALE, LAMP, BLUE, CYAN, HOT = range(16)


def view(x, y, z):
    """Initial front three-quarter view. The camera looks along positive Z."""
    angle, elevation = math.radians(41), math.radians(22)
    c, s = math.cos(angle), math.sin(angle)
    depth = s*x + c*y
    return (-c*x + s*y, -math.sin(elevation)*depth + math.cos(elevation)*z,
            math.cos(elevation)*depth + math.sin(elevation)*z)


def mesh():
    """Quads between successive sections of each part; a section of one point closes it."""
    vertices, faces = [], []

    def loft(paint, sections, side=1, strip=False):
        """Seen along the part, a section runs clockwise if the part leads away. A strip
        has no face from its last point to the first: another part covers that."""
        rings = []
        points = max(map(len, sections))
        for section in sections:
            if len(section) == 1:
                rings.append([len(vertices)] * points)
            else:
                assert len(section) == points
                rings.append([len(vertices)+j for j in range(points)])
            vertices.extend(view(side*x, y, z) for x, y, z in section)
        for i, (a, b) in enumerate(zip(rings, rings[1:])):
            for j in range(points - strip):
                k = (j+1) % points
                v = [a[j], a[k], b[k], b[j]]
                if side < 0:                    # the same face from the other side
                    v = [a[k], a[j], b[j], b[k]]
                def diagonal(p, q):
                    return [x-y for x, y in zip(vertices[v[p]], vertices[v[q]])]
                u, w = diagonal(3, 1), diagonal(2, 0)
                n = [u[r-2]*w[r-1] - u[r-1]*w[r-2] for r in range(3)]
                length = math.hypot(*n)
                faces.append((v, [x/length for x in n], paint, i, j if side > 0 else ~j))

    # Half a section of the hull: roof, window, sill, rail, bevel, side, chine, keel.
    def body(y, roof, r, sill, g, rail, a, bevel, b, side, c, keel, k):
        half = [(0, roof), (r, roof+1), (g, sill), (g+2.5, sill-1.5), (a, rail),
                (b, bevel), (c, side), (k, keel), (0, keel)]
        return [(x, y, z) for x, z in half] + [(-x, y, z) for x, z in half[-2:0:-1]]

    loft(hull, [body(-243,  12,  5,  12,  7,  12, 11,  12, 13, 12, 13, 12,  7),
                body(-216,  -1,  8,   1, 11,   2, 18,   7, 21, 15, 20, 20, 11),
                body(-190, -11, 11,  -9, 16,  -8, 25,  -1, 28, 17, 26, 24, 14),
                body(-168, -24, 12, -13, 19, -12, 30,  -4, 33, 18, 31, 26, 16),
                body(-146, -37, 12, -17, 21, -16, 34,  -6, 37, 19, 35, 28, 18),
                body(-116, -44, 12, -23, 22, -21, 38,  -9, 42, 21, 39, 30, 20),
                body( -86, -49, 11, -29, 21, -27, 41, -12, 46, 23, 42, 32, 22),
                body( -54, -52,  9, -35, 18, -33, 43, -15, 49, 25, 44, 34, 24),
                body( -22, -53,  7, -41, 14, -39, 44, -18, 50, 27, 45, 36, 25),
                body(  10, -53,  5, -45, 11, -43, 44, -20, 49, 28, 45, 37, 25),
                body(  42, -53,  4, -47, 10, -44, 43, -20, 48, 28, 44, 37, 25),
                body(  78, -52,  4, -46, 10, -43, 42, -20, 46, 27, 43, 36, 24),
                body( 114, -50,  4, -44, 10, -41, 40, -18, 44, 25, 41, 34, 22),
                body( 146, -44,  4, -38, 10, -35, 34, -14, 38, 20, 35, 28, 18),
                [(0, 147, -6)]])

    # A slab that comes to an edge at the back: leading edge, below, above.
    def plane(x, front, back, z, h, cuts):
        chord = back - front
        return ([(x, front+.9*h, z-h), (x, front, z+.5*h), (x, front+.5*chord, z+h), (x, back, z)]
                + [(x, front+chord*c, z-h) for c in cuts])

    for side in (1, -1):
        loft(wing, [plane(x, front, back, z, h, (.72, .40)) for x, front, back, z, h in
                    ((78,  4, 134, -17, 8), (100, 18, 131, -16, 7.5), (122, 33, 128, -15, 7),
                     (146, 49, 125, -13, 6), (170, 65, 122, -11, 5), (194, 81, 119, -9, 4),
                     (218, 97, 116, -7, 3))] + [[(219, 107, -7)]], side)

        loft(canard, [plane(x, front, back, z, h, (.5,)) for x, front, back, z, h in
                      ((26, -166, -90, 11, 5), (48, -142, -86, 11, 4.5), (70, -118, -82, 11, 3.5),
                       (92, -95, -79, 11, 2.5))] + [[(93, -87, 11)]], side)

        # Engine block: top, slope with the lamps, two rows of side panels, bevel, floor.
        def block(y, top, slope, out, low, floor):
            return [(40, y, top), (out-20, y, top), (out, y, slope), (out, y, 4), (out-1, y, low),
                    (out-12, y, floor), (40, y, floor)]
        loft(engine, [[(58, -17, 2)], block(-16, -35, -20, 74, 26, 35), block(0, -44, -24, 86, 32, 44),
                      block(26, -45, -25, 87, 33, 45), block(52, -45, -25, 87, 33, 45),
                      block(80, -44, -25, 86, 32, 44), block(106, -42, -24, 84, 30, 41),
                      block(130, -38, -22, 80, 26, 36), block(141, -30, -18, 74, 20, 28),
                      [(58, 142, -1)]], side)

        def nozzle(y, r):
            return [(62+r*x, y, r*z-3) for x, z in ((-.5, -1), (.5, -1), (1, 0), (.5, 1), (-.5, 1), (-1, 0))]
        loft(jet, [nozzle(136, 21), nozzle(160, 22), nozzle(184, 20), nozzle(203, 16), [(62, 188, -3)]], side)

        def beam(y, x, z, w, h):
            return [(x-w, y, z-h), (x+w, y, z-h), (x+w, y, z+h), (x-w, y, z+h)]
        for z in (-19, 3):                      # twin guns on their mount
            loft(gun, [[(57, -112, z)], beam(-111, 57, z, 3, 3), beam(-80, 57, z, 3.5, 3.5),
                       beam(-56, 57, z, 4, 4), beam(-34, 57, z, 6, 6)], side)
        loft(mount, [[(55, -47, -8)], beam(-46, 55, -8, 8, 15), beam(-30, 57, -8, 11, 19),
                     beam(-12, 58, -8, 12, 21)], side)

        # A low cover along the block, and a skid below the bow.
        def cover(y, x, z, w, h):
            return [(x-w-3, y, z), (x-w, y, z-h), (x+w, y, z-h), (x+w+3, y, z)]
        loft(ridge, [[(55, 12, -44)], cover(24, 55, -44, 8, 9), cover(56, 55, -44, 8, 10),
                     cover(90, 55, -43, 8, 10), cover(120, 55, -39, 7, 9), [(55, 132, -37)]], side)
        loft(skid, [[(15, -150, 25)], beam(-132, 15, 33, 3, 7), beam(-108, 16, 40, 5, 5),
                    beam(-88, 16, 39, 5, 3), [(16, -84, 36)]], side)

    # The hood before the fin, the fin's foot and the fin.
    def hood(y, w, z, h):
        return [(-w-5, y, z), (-w, y, z-h), (0, y, z-h-2), (w, y, z-h), (w+5, y, z)]
    loft(spine, [[(0, -40, -50)], hood(-18, 21, -44, 12), hood(4, 23, -45, 14),
                 hood(26, 20, -46, 13), [(0, 44, -52)]], 1, True)
    loft(beacon, [[(0, -10, -65)], [(-3, -13, -58), (3, -13, -58), (3, -4, -59), (-3, -4, -59)]])

    def foot(y, w, z, h):
        return [(-w-3, y, z), (-w, y, z-h), (w, y, z-h), (w+3, y, z)]
    loft(ridge, [[(0, 20, -56)], foot(44, 8, -48, 16), foot(74, 8, -47, 17), foot(104, 8, -46, 17),
                 foot(134, 7, -43, 18), foot(160, 6, -42, 18), [(0, 168, -50)]], 1, True)

    def slab(z, front, back, w):
        cuts = [(0, front), (w, front+5), (w, (front+back)/2), (w, back-3)]
        return [(x, y, z) for x, y in cuts + [(0, back)] + [(-x, y) for x, y in cuts[:0:-1]]]
    loft(fin, [slab(-60, 40, 162, 5), slab(-73, 60, 164, 4.6), slab(-87, 81, 167, 4.2),
               slab(-101, 102, 170, 3.7), slab(-114, 122, 173, 3.2), slab(-126, 140, 176, 2.6),
               [(0, 160, -127)]])

    assert len(faces) == 768
    assert max(math.hypot(*v) for v in vertices) < 250
    return vertices, faces


def colours(phase, level):
    light = (level - 8) / 23
    pulse = .5 + .5 * math.cos(math.tau * phase / 8)
    paint = [(13, 14, 19), (27, 29, 31), (46, 51, 61), (92, 102, 117), (163, 178, 194),
             (92, 45, 24), (166, 106, 41), (190, 76, 38), (217, 98, 42), (243, 139, 41),
             (250, 182, 52), (253, 233, 154)]
    return [[v*(.43+.74*light) + sheen*light**6 for v, sheen in zip(c, (30, 34, 40))]
            for c in paint] + [(255, 214+41*pulse, 20), (52, 84, 116),
                               (57, 149+50*pulse, 238), (123+105*pulse, 237, 255)]


def pack(panels, size, count):
    """Paint a tile for each panel, once for all that look the same, and spread the tiles
    over the sheets."""
    pitch = size // TILE
    sheets = [[INK] * (size * size) for _ in range(count)]
    slots, mapped = {}, []
    for vertices, normal, paint, i, j in panels:
        mirrored, j = j < 0, max(j, ~j)
        tile = tuple(tuple(paint(i, j, x, TILE-1-y if mirrored else y) for x in range(TILE)) for y in range(TILE))
        if tile not in slots:
            sheet, slot = divmod(len(slots), pitch * pitch)
            if sheet >= count:
                raise ValueError("ship paint exceeds DSP texture memory")
            row, col = divmod(slot, pitch)
            slots[tile] = sheet, col, row
            # The first corner of a face is at the high end of V.
            for y in range(TILE):
                dst = ((row+1)*TILE-1-y)*size + col*TILE
                sheets[sheet][dst:dst+TILE] = tile[y]
        mapped.append((vertices, normal, *slots[tile]))
    return sheets, mapped


# ---- paint: ring i from the bow, the root or the bottom, panel j around it ----------
# x and y are the texel in the panel, along and around.
def hull(i, j, x, y):
    if j > 7:                               # port is a mirror image of starboard
        j, y = 15-j, 7-y
    if j == 0:                              # nose, windows on the roof, grey spine
        if i < 2:
            return PALE if i == 1 and x == 7 else AMBER
        if i < 6:
            return SILVER if y > 6 or x == 0 and i in (2, 4) or x == 7 and i in (3, 5) else GLASS
        return SILVER if y > 5 else IRON if i == 7 and 2 <= x <= 5 and x % 2 == 0 else STEEL
    if j == 1:                              # side windows between light frames
        if i < 2:
            return AMBER
        if i < 6:
            return SILVER if y == 0 or x == 7 and i in (3, 5) or x == 0 and i == 2 else STEEL if y == 7 else GLASS
        return SILVER if y == 0 else IRON if i in (6, 8) and x % 3 == 1 and 2 < y < 6 else STEEL
    if j == 2:
        return AMBER if i < 2 else INK
    if j == 3:                              # the rails: amber at the bow, red at the stern
        if i < 2:
            return BROWN if i == 1 and x == 7 else AMBER
        c = AMBER if i < 4 else ORANGE if i < 9 else COPPER
        if y == 0:
            return PALE if i < 9 else ORANGE
        if i == 5 and 1 < y < 7 and x % 2 == (y > 4):
            return BROWN                    # slots
        if i == 6 and (x-3.5)**2 + (y-3.5)**2 < 7:
            return PALE if x+y < 7 else BROWN
        if i == 7 and 2 <= y <= 5 and 1 <= x <= 6:
            return SILVER if y == 2 else STEEL if x % 3 else IRON
        if i == 3 and x in (3, 4) and y in (3, 4):
            return BROWN
        return BROWN if x == 7 and i in (3, 8) else c
    if j == 4:                              # bevel: bright worn edge, then ochre
        if y == 0:
            return PALE
        return AMBER if i < 3 else BROWN if x == 7 and i in (3, 5, 7) else ORANGE if i < 5 else OCHRE
    if j == 5:
        if i < 3:
            return BROWN if x == 7 and i == 1 else OCHRE if y > 5 else AMBER
        if i in (4, 5):                     # recess behind the canard
            return INK if y > 1 else BROWN
        if i in (6, 7):                     # panel with a port behind the guns
            r = (x-(7 if i == 6 else 0))**2 + (y-4)**2
            return BROWN if 5 < r < 12 or r < 2 else PALE if r <= 5 else AMBER
        return BROWN if x == 7 else OCHRE
    if j == 6:
        return IRON if y > 2 else OCHRE if i < 3 else BROWN
    return INK if x == 7 or i in (4, 5, 9) and 2 < y < 6 and x % 2 else IRON


def wing(i, j, x, y):
    if j == 0:
        return PALE
    if j < 3:                               # below
        return BROWN if x == 7 and i in (1, 3) or y == 0 and j == 2 else RUST if j == 1 else OCHRE
    if j == 3:                              # above, from the trailing edge forward
        return BROWN if y == 6 else IRON if 1 <= i <= 4 and y < 2 else COPPER
    if j == 4:
        if i in (1, 2) and 1 < y < 7:
            return INK if x % 4 < 2 else COPPER  # louvres
        if i in (3, 4) and (x + 8*(i-3) + y) % 8 < 4:
            return IRON                     # slanted bars towards the tip
        return COPPER
    if y == 7:
        return ORANGE
    if y == 6:
        return BROWN
    return IRON if i in (2, 3, 4) and y < 5 and 2 <= x+8*(i-2)-y < 16 else COPPER


def canard(i, j, x, y):
    if j == 0:
        return PALE
    if j == 1:
        return BROWN
    if j == 2:
        return RUST if y > 1 else BROWN
    return ORANGE if y == 7 else BROWN if y == 6 else RUST


def fin(i, j, x, y):
    if j > 3:
        j, y = 7-j, 7-y
    if j == 0:
        return AMBER if y < 3 else ORANGE
    if x == 7 and i in (0, 4):
        return BROWN
    if j == 3:
        return RUST if y > 1 else BROWN
    if i == 1 and j == 2 and 1 < x < 6 and y % 3:
        return INK                          # grille near the foot
    return COPPER if i > 2 else RUST


def engine(i, j, x, y):
    if i < 1 or i > 7:                      # the front is ochre with a dark core
        return OCHRE if i == 0 and x > 4 and j in (2, 3, 4) else INK
    if i == 1:                              # grey chamfer around it
        return STEEL if x < 6 else PALE
    if j == 0:                              # deck: dark insets between red covers
        return IRON if i in (2, 6) and 1 < x < 6 and y > 3 else COPPER if y < 6 else ORANGE
    if j == 1:                              # hazard lamps on the shoulder
        if i in (2, 3):
            if y in (0, 7) or i == 3 and x > 4:
                return IRON
            return LAMP if x % 4 in (1, 2) else INK
        return PALE if y == 0 else BROWN if x == 7 else ORANGE
    if j == 2:
        return BROWN if y == 7 or x == 7 and i in (4, 6) else ORANGE if i < 6 else COPPER
    if j == 3:                              # studs in rows
        if i in (3, 4) and x % 3 == 1 and y % 3 == 1:
            return BROWN
        return PALE if i == 2 and x == 0 else BROWN if x == 7 and i in (2, 4, 6) else OCHRE
    if j == 4:
        return OCHRE if y < 3 else IRON
    return IRON if x < 7 else INK


def jet(i, j, x, y):
    if i == 3:
        return HOT if x > 4 else CYAN if x > 1 else BLUE
    if x == 7 and i < 2:
        return INK
    return STEEL if y == 0 else IRON if i == 1 and 2 <= y <= 5 and x % 3 == 1 else BLUE


def gun(i, j, x, y):
    return INK if i == 0 or x == 7 else STEEL if j == 0 or y == 0 and j == 1 else IRON


def mount(i, j, x, y):
    if i == 0:
        return IRON
    return PALE if x == 0 else COPPER if j == 0 else ORANGE if i == 1 else IRON


def ridge(i, j, x, y):
    if j == 1:
        return ORANGE if y in (0, 7) else RUST if x < 7 else BROWN
    return BROWN if y == (0 if j == 0 else 7) else RUST


def spine(i, j, x, y):
    if i == 0:
        return IRON if j in (1, 2) and 1 < x < 6 else RUST
    return ORANGE if x == 0 and i == 1 else BROWN if x == 7 else RUST


def beacon(i, j, x, y):
    return LAMP


def skid(i, j, x, y):
    return STEEL if y == 0 else IRON


# The flight. A camera looks at it, TILT degrees down from the plane in which the ship flies
# level. COURSE has the control points of the ship's closed path before the camera: x to the
# right, y down, z away; the ship's radius is .25. They are equally far apart in time.
TICKS = 6000                    # 30 seconds on the 200 Hz clock
CHECK_TICKS = 50                # cover the loop in the 120-frame check
COURSE = (
    (-1.11, -0.73, 3.04), (-1.09, -0.41, 2.28), (-0.61, -0.18, 1.68), (-0.24, -0.06, 1.25),
    (-0.04, -0.02, 0.99), (0.13, 0.04, 0.85), (0.30, 0.08, 0.81), (0.14, 0.12, 0.88),
    (-0.65, -0.02, 1.71), (-1.29, -0.35, 2.62), (-1.28, -0.86, 3.31), (-0.44, -1.22, 3.79),
    (0.52, -0.97, 3.31), (0.24, -0.59, 2.37), (-0.61, -0.58, 2.05), (-0.71, -0.05, 1.04),
    (0.34, 0.40, 1.03), (0.79, 0.32, 1.85), (1.11, -0.00, 2.53), (0.92, -0.51, 3.31),
    (0.09, -0.81, 3.62), (-0.82, -0.67, 3.40), (-1.17, -0.24, 2.62), (-0.86, 0.06, 1.87),
    (-0.17, 0.13, 1.21), (0.20, 0.13, 0.79), (0.12, 0.09, 0.80), (0.05, 0.02, 0.90),
    (-0.00, 0.01, 0.94), (0.05, 0.02, 0.86), (-0.01, 0.03, 0.86), (0.08, -0.02, 1.14),
    (0.65, -0.20, 1.77), (0.96, -0.49, 2.54), (0.61, -0.85, 3.36), (-0.34, -0.96, 3.58),
)
# Twice the camera flies along for a while, which does not move the stars: they are too far
# away. COURSE is relative to the camera, but the nose follows the sum of both speeds.
# Seconds in which the camera gathers speed and loses it, its heading in the level plane
# halfway, the degrees it turns a second, its speed.
ALONGSIDE = ((-2.6, .2, 3.9, 6.5, 222, 14, 1),
             (17, 19.6, 22.8, 25.4, 25, -9, 1))
TILT = 24
WEIGHT = .6                     # levels the wings; the turns take up to 1.5
SETTLE = .3                     # seconds in which the bank follows a turn
ATTACK = .1                     # radians the nose is ahead of the path per unit of lift
ROLL, ROLL_TIME = 20.2, 2.4     # seconds
MARGIN, MARGIN_TOP = 3, 12      # pixels that stay free; the DSP does not clip


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def unit(a):
    length = math.hypot(*a)
    return [x/length for x in a]


def level(heading):
    """0 degrees is to the right, 90 away from the camera."""
    a, e = math.radians(heading), math.radians(TILT)
    return math.cos(a), -math.sin(e)*math.sin(a), math.cos(e)*math.sin(a)


UP = (0, -math.cos(math.radians(TILT)), -math.sin(math.radians(TILT)))


def smooth(u):
    """From 0 to 1 without a jerk, and its slope."""
    return u**3*(10-15*u+6*u*u), 30*u*u*(1-u)**2


def path(t, order):
    """The place before the camera at t seconds, or the ship's speed or acceleration."""
    step = TICKS / 200 / len(COURSE)
    first, u = divmod(t / step, 1)
    out = [0, 0, 0]
    for j in range(6):                          # quintic B-spline
        w = sum((-1)**k * math.comb(6, k) * max(0, u+5-j-k)**(5-order) for k in range(6))
        w /= math.factorial(5-order) * step**order
        out = [x + w*c for x, c in zip(out, COURSE[(int(first)+j) % len(COURSE)])]
    for a, b, c, d, heading, bend, speed in ALONGSIDE if order else ():
        now = t if t < d else t - TICKS/200
        if not a < now < d:
            continue
        if now < b:
            share, slope = smooth((now-a)/(b-a))
            slope /= b-a
        elif now < c:
            share, slope = 1, 0
        else:
            share, slope = smooth((d-now)/(d-c))
            slope /= c-d
        heading += bend*(now-(b+c)/2)
        along, across = (share, 0) if order == 1 else (slope, share*math.radians(bend))
        out = [x + speed*(along*y+across*z) for x, y, z in zip(out, level(heading), level(heading+90))]
    return out


def attitudes():
    """(place, nose, top) at each tick. The nose follows the path, and the wings lift the
    ship around its turns: that gives the bank."""
    every = 4                                   # ticks from one value of the lift to the next
    n = TICKS // every
    lift = []
    for i in range(n):
        ahead = unit(path(i*every/200, 1))
        a = [x + WEIGHT*y for x, y in zip(path(i*every/200, 2), UP)]
        lift.append([x - dot(a, ahead)*y for x, y in zip(a, ahead)])
        assert math.hypot(*lift[-1]) > .4       # else the ship would turn over in a moment
    reach = round(3*SETTLE*200/every)
    bell = [math.exp(-.5*(j*every/200/SETTLE)**2) for j in range(-reach, reach+1)]
    total = sum(bell)
    calm = [[sum(w*lift[(i+j) % n][c] for j, w in enumerate(bell, -reach))/total for c in range(3)] for i in range(n)]
    out = []
    for i in range(TICKS):
        j, f = divmod(i, every)
        f /= every
        up = [a+(b-a)*f for a, b in zip(calm[j], calm[(j+1) % n])]
        ahead = unit(path(i/200, 1))
        up = [x - dot(up, ahead)*y for x, y in zip(up, ahead)]
        nose = unit([x + ATTACK*y for x, y in zip(ahead, up)])
        top = unit([x - dot(up, nose)*y for x, y in zip(up, nose)])
        turn = math.tau*smooth(max(0, min(1, (i/200-ROLL)/ROLL_TIME)))[0]
        top = [x*math.cos(turn) + y*math.sin(turn) for x, y in zip(top, cross(nose, top))]
        out.append((path(i/200, 0), nose, top))
    return out


def flight(vertices, distance, rows, columns, width, height, fine):
    """At each tick what the 68030 needs: nine matrix elements (1 = 16384), the scale at the
    ship's distance (1024 = full, at that distance) and its place on the page, x in 1/FINE and
    y in 1/256 of a pixel. Rows and columns are the pixels per unit at a distance of 1."""
    # The vertices that lie farthest out in some direction are the first to leave the page.
    outer = {max(vertices, key=lambda v: dot(v, d)) for d in
             ((math.cos(a)*math.cos(b), math.sin(a)*math.cos(b), math.sin(b))
              for a in (math.tau*i/24 for i in range(24)) for b in (math.pi*(j-5.5)/12 for j in range(12)))}
    out = []
    for i, (place, nose, top) in enumerate(attitudes()):
        side = cross(nose, top)
        # The DSP draws the ship straight ahead and shifts the picture. So turn it as it
        # looks from the camera along the line of sight.
        z = unit(place)
        x = unit((z[2], 0, -z[0]))
        turned = [view(dot(axis, side), -dot(axis, nose), -dot(axis, top)) for axis in (x, cross(z, x), z)]
        scale = distance/place[2]
        cx = width/2 + columns*place[0]/place[2]
        cy = height/2 + rows*place[1]/place[2]
        if i % 5 == 0:
            for v in outer:
                a, b, c = (dot(row, v)/1000 for row in turned)
                a, b = (scale*p/(distance + scale*c) for p in (a, b))
                assert MARGIN < cx + columns*a < width-MARGIN and MARGIN_TOP < cy + rows*b < height-MARGIN
        assert 1/16 <= scale <= 1
        out.append((*(max(-16384, min(16384, round(v*16384))) for row in turned for v in row),
                    round(scale*1024), round(cx*fine), round(cy*256)))
    return out
