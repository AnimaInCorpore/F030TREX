"""Orange interceptor for the Falcon DSP renderer. Dimensions in thousandths: x to
starboard, y to the stern, z down."""

import math

TILE, FINE = 8, 16              # texels of a face, and of a large one
INK, GLASS, IRON, STEEL, SILVER, BROWN, OCHRE, RUST, COPPER, ORANGE, AMBER, PALE, LAMP, BLUE, CYAN, HOT = range(16)


def view(x, y, z):
    """Initial front three-quarter view. The camera looks along positive Z."""
    angle, elevation = math.radians(41), math.radians(22)
    c, s = math.cos(angle), math.sin(angle)
    depth = s*x + c*y
    return (-c*x + s*y, -math.sin(elevation)*depth + math.cos(elevation)*z,
            math.cos(elevation)*depth + math.sin(elevation)*z)


def between(rows, at):
    """The row at a place between rows whose first number is their place."""
    for a, b in zip(rows, rows[1:]):
        if at <= b[0]:
            break
    f = (at-a[0]) / (b[0]-a[0])
    return [p + (q-p)*f for p, q in zip(a, b)]


def mesh():
    """Quads between successive sections of each part; a section of one point closes it.

    The DSP has no depth buffer, it draws by the depth of a face's middle. So nothing may be
    inside something else: hull, canopy, hood, engines and covers are one skin, the other parts
    end on the surface that carries them, and faces that nobody can see are left out."""
    vertices, faces, known = [], [], {}

    def loft(paint, sections, side=1, hidden=lambda i, j: False):
        """Seen along the part, a section runs clockwise if the part leads away. Points at
        the same place are one vertex, also of two parts."""
        points = max(map(len, sections))
        rings = [[(side*x, y, z) for x, y, z in (s*points if len(s) == 1 else s)] for s in sections]
        assert all(len(r) == points for r in rings)
        middle, outward = [sum(v)/points/len(rings) for v in zip(*(view(*p) for r in rings for p in r))], 0
        for i, (a, b) in enumerate(zip(rings, rings[1:])):
            for j in range(points):
                k = (j+1) % points
                if hidden(i, j):
                    continue
                corners = a[j], a[k], b[k], b[j]
                if side < 0:                    # the same face from the other side
                    corners = a[k], a[j], b[j], b[k]
                if len(set(corners)) < 3:
                    continue
                v = []
                for c in corners:
                    if c not in known:
                        known[c] = len(vertices)
                        vertices.append(view(*c))
                    v.append(known[c])
                def diagonal(p, q):
                    return [x-y for x, y in zip(vertices[v[p]], vertices[v[q]])]
                u, w = diagonal(3, 1), diagonal(2, 0)
                n = [u[r-2]*w[r-1] - u[r-1]*w[r-2] for r in range(3)]
                length = math.hypot(*n)
                outward += dot(n, [vertices[v[0]][r] + vertices[v[2]][r] - 2*middle[r] for r in range(3)])
                faces.append((v, [x/length for x in n], paint, i, j if side > 0 else ~j))
        assert outward > 0                      # or the DSP takes its front faces for back faces

    # Half a section of the hull: roof, window or slope, sill, rail, bevel, side, chine, keel.
    # Behind the canopy the roof is a hood, then the foot of the fin.
    HULL = (( -216,  -1,  8,   1, 11,   2, 18,   7, 21, 15, 20, 20, 11),
            ( -190, -11, 11,  -9, 16,  -8, 25,  -1, 28, 17, 26, 24, 14),
            ( -158, -30, 12, -15, 20, -14, 32,  -5, 35, 18, 33, 27, 17),     # the canards begin
            ( -137, -39, 12, -19, 21, -17, 35,  -7, 38, 19, 36, 28, 18),
            ( -112, -45, 12, -24, 22, -22, 39, -10, 42, 21, 39, 30, 20),
            (  -86, -49, 11, -29, 21, -27, 41, -12, 46, 23, 42, 32, 22),
            (  -54, -52,  9, -35, 18, -33, 43, -15, 49, 25, 44, 34, 24),
            (  -40, -52,  9, -38, 18, -36, 44, -17, 50, 26, 45, 35, 25),
            (  -16, -58, 20, -40, 26, -39, 44, -18, 50, 27, 45, 36, 25),
            (    0, -60, 22, -42, 28, -41, 44, -19, 49, 28, 45, 37, 25),
            (   26, -61, 19, -44, 25, -43, 44, -20, 49, 28, 45, 37, 25),
            (   52, -64,  5, -47, 12, -44, 43, -20, 48, 28, 44, 37, 25),
            (   80, -64,  5, -46, 12, -43, 42, -20, 46, 27, 43, 36, 24),
            (  106, -63,  5, -44, 11, -41, 40, -18, 44, 25, 41, 34, 22),
            (  130, -61,  5, -42, 10, -38, 37, -16, 41, 22, 38, 31, 20),
            (  141, -60,  5, -40, 10, -36, 35, -15, 39, 20, 36, 28, 18),
            (  152, -56,  3, -34,  8, -29, 29, -13, 32, 15, 30, 22, 14))

    def body(y, roof, r, sill, g, rail, a, bevel, b, side, c, keel, k):
        half = [(0, roof), (r, roof+1), (g, sill), (g+2.5, sill-1.5), (a, rail),
                (b, bevel), (c, side), (k, keel), (0, keel)]
        return [(x, y, z) for x, z in half] + [(-x, y, z) for x, z in half[-2:0:-1]]

    def flank(y, z):
        """Half the hull's width at a height between rail and chine."""
        _, _, _, _, _, rail, a, bevel, b, side, c, _, _ = between(HULL, y)
        return between(((rail, a), (bevel, b), (side, c)), z)[1]

    bow = [(x, -243, 12) for x in (0, 5, 7, 9.5, 11, 13, 13, 7, 0)]     # an edge
    # The engines cover the flanks, the fin its foot.
    loft(hull, [bow + [(-x, y, z) for x, y, z in bow[-2:0:-1]]] + [body(*h) for h in HULL] + [[(0, 154, -14)]],
         1, lambda i, j: 9 <= i < 16 and j in (4, 5, 10, 11) or 12 <= i < 16 and j in (0, 15))

    # Engine block with the cover on it, from the hull's rail to its chine: where the cover's
    # top begins, ends and lies; the deck, the slope with the lamps, two rows of side panels,
    # bevel, floor and inner wall.
    BLOCK = (( -16, 47, 51, -37, -35, -20, 74, 26, 35), (  0, 48, 62, -43, -44, -24, 86, 32, 44),
             (  26, 48, 62, -53, -45, -25, 87, 33, 45), ( 52, 48, 62, -54, -45, -25, 87, 33, 45),
             (  80, 47, 62, -53, -44, -25, 86, 32, 44), (106, 46, 60, -50, -42, -24, 84, 30, 41),
             ( 130, 43, 54, -38, -38, -22, 80, 26, 36), (141, 41, 50, -34, -32, -18, 76, 20, 28))

    def block(y, left, right, cover, top, slope, out, low, floor):
        half = body(*between(HULL, y))
        rail, bevel, chine = half[4:7]
        return [rail, (left, y, cover), (right, y, cover), (out-20, y, top), (out, y, slope), (out, y, 4),
                (out-1, y, low), (out-12, y, floor), (chine[0]+1, y, floor), chine, bevel]

    # A slab that comes to an edge at the back: leading edge, below, above. Its root lies on
    # the surface whose place is CARRIER(y, z).
    def plane(x, front, back, z, h, cuts, carrier=None):
        chord = back - front
        section = ([(x, front+.9*h, z-h), (x, front, z+.5*h), (x, front+.5*chord, z+h), (x, back, z)]
                   + [(x, front+chord*c, z-h) for c in cuts])
        return [(carrier(y, z)-.3, y, z) for _, y, z in section] if carrier else section

    for side in (1, -1):
        loft(engine, [[(58, -17, 2)]] + [block(*b) for b in BLOCK] + [[(58, 142, -1)]], side,
             lambda i, j: 0 < i < 8 and j > 8)

        loft(wing, [plane(86, 9, 134, -16, 7.5, (.72, .40), lambda y, z: between(BLOCK, y)[6])] +
             [plane(x, front, back, z, h, (.72, .40)) for x, front, back, z, h in
              ((105, 22, 130, -15.5, 7.3), (125, 35, 127, -14.5, 6.8), (147, 50, 125, -13, 6),
               (170, 65, 122, -11, 5), (194, 81, 119, -9, 4), (218, 97, 116, -7, 3))] + [[(219, 107, -7)]], side)

        loft(canard, [plane(33, -158, -90, 11, 5, (.5,), flank)] +
             [plane(x, front, back, z, h, (.5,)) for x, front, back, z, h in
              ((46, -144.5, -87.5, 11, 4.6), (72, -116, -82, 11, 3.4), (92, -95, -79, 11, 2.5))] + [[(93, -87, 11)]], side)

        def nozzle(y, r):
            return [(59+r*x, y, r*z-3) for x, z in ((-.5, -1), (.5, -1), (1, 0), (.5, 1), (-.5, 1), (-1, 0))]
        loft(jet, [nozzle(141.5, 17), nozzle(160, 20), nozzle(184, 20), nozzle(203, 16), [(59, 188, -3)]], side)

        def beam(y, x, z, w, h):
            return [(x-w, y, z-h), (x+w, y, z-h), (x+w, y, z+h), (x-w, y, z+h)]
        for z in (-18, 2):                      # twin guns before their mount
            loft(gun, [[(56, -112, z)], beam(-111, 56, z, 3, 3), beam(-80, 56, z, 3.5, 3.5),
                       beam(-56, 56, z, 4, 4), beam(-46.5, 56, z, 5.5, 5.5)], side)

        # The mount fills the corner between the hull and the front of the engine.
        def bracket(y, out, top, floor):
            return [(flank(y, top)-.3, y, top), (out, y, top), (out, y, floor), (flank(y, floor)-.3, y, floor)]
        loft(mount, [[(55, -47, -8)], bracket(-46, 64, -25, 9), bracket(-31, 68, -28, 11),
                     bracket(-16.3, 70, -30, 13)], side, lambda i, j: i and j == 3)

        # A skid below the bow, on the keel.
        def runner(y, w, h):
            keel = between(HULL, y)[11]
            return [(15-w, y, keel-.3), (15-w, y, keel+h), (15+w, y, keel+h), (15+w, y, keel-.3)][::-1]
        loft(skid, [[(15, -152, between(HULL, -152)[11])], runner(-134, 2.5, 9), runner(-108, 4, 12), runner(-90, 4, 9),
                    [(15, -82, between(HULL, -82)[11])]], side, lambda i, j: j == 3)

    roof = lambda y: between(HULL, y)[1]
    loft(beacon, [[(0, -9, -66)], [(x, y, roof(y)+.4) for x, y in ((-3, -13), (-3, -4), (3, -4), (3, -13))]])

    def slab(z, front, back, w):
        cuts = [(0, front), (w, front+5), (w, (front+back)/2), (w, back-3)]
        return [(x, y, z) for x, y in cuts + [(0, back)] + [(-x, y) for x, y in cuts[:0:-1]]]
    foot = [(x, y, roof(y)+1.4) for x, y, _ in slab(0, 46, 146, 5)]
    loft(fin, [foot, slab(-74, 61, 151, 4.6), slab(-87, 81, 157, 4.2), slab(-101, 102, 163.5, 3.7),
               slab(-114, 122, 170, 3.2), slab(-126, 140, 176, 2.6), [(0, 160, -127)]])

    assert max(math.hypot(*v) for v in vertices) < 250
    edges = [(a, b) for v, *_ in faces for a, b in zip(v, v[1:]+v[:1]) if a != b]
    assert len(edges) == len(set(edges))        # neighbours run along their edge in opposite directions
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
    """Paint a tile for each panel, once for all that look the same, also in a mirror, and
    spread the tiles over the sheets. -> panels with sheet, column, row, width and height of the
    tile, whether it is turned round in U and in V, and whether it is a triangle's."""
    tiles, wanted = {TILE: {}, FINE: {}}, []
    for vertices, normal, paint, i, j in panels:
        port, j = j < 0, max(j, ~j)
        part = MIDDLE.get(paint)
        if part and j > part:                   # port is a mirror image of starboard
            port, j = True, 2*part+1-j
        n = FINE if any(a <= i <= b and c <= j <= d for a, b, c, d in LARGE.get(paint, ())) else TILE
        t = TILE/n
        tile = tuple(tuple(paint(i, j, port, (x+.5)*t, (y+.5)*t, t) for x in range(n)) for y in range(n))
        if tile not in tiles[n] and tile[::-1] not in tiles[n]:
            tiles[n][tile] = None
        flipped = tile not in tiles[n]
        wanted.append((vertices, normal, n, tile[::-1] if flipped else tile, flipped != port))
    # Fine tiles first: they lie on even places. The first corner is at the high end of V.
    sheets = [[INK] * (size * size) for _ in range(count)]
    place = [(s, x+k % 2*TILE, y+k//2*TILE) for s in range(count) for y in range(0, size, FINE)
             for x in range(0, size, FINE) for k in range(4)]
    if 4*len(tiles[FINE]) + len(tiles[TILE]) > len(place):
        raise ValueError("ship paint exceeds DSP texture memory")
    at = 0
    for n in (FINE, TILE):
        for tile in tiles[n]:
            s, col, row = tiles[n][tile] = place[at]
            at += (n//TILE)**2
            for y in range(n):
                dst = (row+n-1-y)*size + col
                sheets[s][dst:dst+n] = tile[y]
    return sheets, [(v, normal, *tiles[n][tile], n, n, False, flip, False) for v, normal, n, tile, flip in wanted]


# ---- paint: ring i from the bow, the root or the bottom, panel j around it ----------
# X and y are the middle of a texel in the panel, 0 to 8 along and around; T is a texel's size
# there: 1, or 1/2 in the fine tiles, which show what is too small for the others.
LIGHTER = {INK: IRON, GLASS: IRON, IRON: STEEL, STEEL: SILVER, SILVER: PALE, BROWN: RUST, OCHRE: ORANGE,
           RUST: COPPER, COPPER: ORANGE, ORANGE: AMBER, AMBER: PALE, BLUE: STEEL}
DARKER = {IRON: GLASS, STEEL: IRON, SILVER: STEEL, BROWN: INK, OCHRE: BROWN, RUST: BROWN, COPPER: RUST,
          ORANGE: COPPER, AMBER: ORANGE, PALE: AMBER, BLUE: IRON}


def chance(*key):
    """0 to 1, always the same for a key."""
    n = 0
    for k in key:
        n = (n*31 + int(2*k) + 7) * 2654435761 & 0xffffffff
        n ^= n >> 15
    return (n >> 8 & 1023) / 1024


def text(x, y, left, top, size):
    """Is there ink of "030"? Letters of 3 x 5."""
    x, y = (x-left)/size, (y-top)/size
    if not (0 <= x < 11 and 0 <= y < 5) or x % 4 >= 3:
        return False
    k, col, row = int(x/4), int(x % 4), int(y)
    if k == 1:                                  # the 3
        return col == 2 or row in (0, 2, 4)
    return col != 1 or row in (0, 4)


def plate(c, i, j, x, y, t, seam=False, edge=False):
    """Painted metal: seams, bolts beside them, a worn front edge, soot that the wind draws aft."""
    if t == 1:
        return BROWN if seam and x > 7 else c
    if seam and x > 7:
        return INK if x > 7.5 else BROWN
    if x < .5 and seam or y < .5 and edge:
        return LIGHTER.get(c, c)
    if y > 7.5 and edge:
        return DARKER.get(c, c)
    if seam and 6 < x < 6.5 and int(2*y) % 4 == 2:
        return DARKER.get(DARKER.get(c, c), c)
    if chance(i, j, y) < .2 and x < 7*chance(j, y, i):
        return DARKER.get(c, c)
    return LIGHTER.get(c, c) if chance(i, j, x, y) < .025 else c


def pane(i, x, y, t, roof=False):
    """Canopy glass with the light of the nebula in it."""
    if t == 1:
        return GLASS
    slant = (x + 8*(i-2) - .9*y) % 16
    if roof:                                # both sides meet there: only a shimmer
        return IRON if 3 < slant < 4 or 5 < slant < 7.5 else GLASS
    return STEEL if 3 < slant < 3.6 else BLUE if 3.6 <= slant < 5.5 else IRON if 1.5 < slant < 7 or y < 1 else GLASS


def cover(i, j, x, y, t, vents=False):
    """The covers on the engines and the foot of the fin: inner slope, top, outer slope."""
    if j == 1:
        if y < 1 or y > 7:
            return ORANGE
        if t < 1 and vents and 2 < x < 6 and 2.5 < y < 5.5:
            return INK if x % 1 > .5 else BROWN
        return plate(RUST, i, j, x, y, t, True)
    return BROWN if (y < 1 if j == 0 else y > 7) else plate(RUST, i, j, x, y, t)


def hull(i, j, port, x, y, t):
    if i == 17:                             # the stern: a dark grille in a bright frame
        return SILVER if x < 1 else INK if x > 5 or x % 2 < 1 else IRON
    if i > 7 and j < 2:                     # hood with an intake, then the foot of the fin
        if i > 10:
            return cover(i, 2, x, y, t)
        if i == 8 and j == 0 and 2 < x < 6 and y < 6:
            return INK if t < 1 and x % 1 > .5 else IRON
        return ORANGE if x < 1 and i == 9 or j == 0 and x > 7 and i == 8 else plate(RUST, i, j, x, y, t, i > 8)
    if j == 0:                              # nose, windows on the roof, grey spine
        if i < 2:
            if i == 1 and x > 7:
                return PALE if x > 8-t else AMBER
            if t < 1 and (1 < y < 1.5 and x > 2 or i == 1 and 2 < x < 2.5 and y > 1):
                return ORANGE
            if t < 1 and i == 1 and 4 < x < 6 and 3 < y < 6:
                return INK if y > 5 or x > 5.5 else STEEL       # a sensor
            return PALE if t < 1 and i == 0 and x < 1.5+chance(y) else AMBER
        if i < 6:
            if y > 7 or x < 1 and i in (2, 4) or x > 7 and i in (3, 5):
                return SILVER if t == 1 or y > 7.5 or x < .5 or x > 7.5 else STEEL
            return pane(i, x, y, t, True)
        if y > 6:
            return SILVER if t == 1 or y > 7 else STEEL
        if i == 6 and 2 < x < 7 and x % 2 < 1:
            return INK if t < 1 and x % 1 > .5 else IRON
        return plate(STEEL, i, j, x, y, t, True)
    if j == 1:                              # side windows between light frames
        if i < 2:
            return ORANGE if t < 1 and y > 7 else AMBER
        if i < 6:
            if y < 1 or x > 7 and i in (3, 5) or x < 1 and i == 2:
                return SILVER if t == 1 or y < .5 or x > 7.5 or x < .5 else STEEL
            return STEEL if y > 7 else pane(i, x, y+3, t)
        if y < 1:
            return SILVER
        if i == 6 and 1 <= x % 3 < 2 and 3 < y < 6:
            return INK if t < 1 and x % 3 > 1.5 else IRON
        return plate(STEEL, i, j, x, y, t, i == 7)
    if j == 2:
        return AMBER if i < 2 else INK
    if j == 3:                              # the rails: amber at the bow, red at the stern
        c = AMBER if i < 4 else ORANGE if i < 9 else COPPER
        if y < 1 and i > 1 and (t == 1 or y < .5 or chance(i, x) < .3):
            return PALE if i < 9 else ORANGE
        if i == 5 and 2 < y < 7:                # slots
            if t == 1:
                return BROWN if (int(x) % 2 == 0) != (y > 5) else c
            if (x + .5*y) % 2 < 1 and not 4 < y < 5:
                return INK if (x + .5*y) % 2 < .5 else BROWN
        if i == 6:                              # an emblem
            r = (x-4)**2 + (y-4)**2
            if r < 7:
                return PALE if x+y < 8 else BROWN
            if t < 1 and r < 10:
                return INK
        if i == 7 and 2 < y < 6 and 1 < x < 7:
            if t < 1 and (y > 5.5 or x < 1.5 or x > 6.5):
                return BROWN
            return SILVER if y < 3-t/2 else STEEL if x % 3 > 1 else IRON
        if i == 3 and 3 < x < 5 and 3 < y < 5:
            return BROWN if t == 1 or x+y > 7.6 else INK
        if t < 1 and i == 4 and text(x if port else 8-x, y, 1.25, 2.5, .5):
            return INK
        return plate(c, i, j, x, y, t, i in (1, 3, 8, 10, 12, 14), True)
    if j == 4:                              # bevel: bright worn edge, then ochre
        if y < 1 and (t == 1 or y < .5 or chance(i, x) < .5):
            return PALE
        return plate(AMBER if i < 3 else ORANGE if i < 5 else OCHRE, i, j, x, y, t, i in (3, 5, 7, 9))
    if j == 5:
        if i in (4, 5):                     # recess behind the canard
            if t < 1 and y > 2 and 3 < y % 4 < 3.5:
                return IRON                     # pipes
            return INK if y > 2 else BROWN
        if i == 6:                          # panel with a port behind the guns
            r = (x-4)**2 + (y-4.5)**2
            return BROWN if 5.5 < r < 12 or r < 2.5 else PALE if r <= 5.5 else AMBER
        if i < 3 and y > 6:
            return OCHRE
        if t < 1 and i == 2 and 1.5 < x < 6.5 and 2 < y < 5:       # hatch with a handle
            return BROWN if x < 2 or x > 6 or y < 2.5 or y > 4.5 else IRON if 3 < x < 5 and 3 < y < 3.5 else ORANGE
        return plate(AMBER if i < 3 else OCHRE, i, j, x, y, t, i == 1 or i > 7, True)
    if j == 6:
        return IRON if y > 3 else OCHRE if i < 3 else BROWN
    return INK if x > 7 or i in (4, 5, 9) and 3 < y < 6 and x % 2 > 1 else IRON


def wing(i, j, port, x, y, t):
    if j == 0:                                  # leading edge, worn to the metal
        return PALE if t == 1 or y > 1.5*chance(i, x) else SILVER if chance(i, x, 3) < .5 else AMBER
    if j < 3:                               # below
        return BROWN if x > 7 and i in (1, 3) or y < 1 and j == 2 else RUST if j == 1 else OCHRE
    if j == 3:                              # above, from the trailing edge forward
        if 6 < y < 7:
            return BROWN if t == 1 or y > 6.5 else RUST
        if 1 <= i <= 4 and y < 2:
            return IRON if t == 1 or y > .5 else STEEL
        return plate(COPPER, i, j, x, y, t, i in (0, 2))
    if j == 4:
        if i in (1, 2) and 2 < y < 7:           # louvres
            if t < 1:
                return (INK, IRON, COPPER, ORANGE)[int(x % 2 * 2)] if 1 < x < 7 else COPPER
            return INK if x % 4 < 2 else COPPER
        if i in (3, 4) and (x + 8*(i-3) + y - t) % 8 < 4:
            return IRON                     # slanted bars towards the tip
        if t < 1 and i == 0 and 2 < x < 6.5 and 2 < y < 6:         # hatch
            return BROWN if x < 2.5 or x > 6 or y < 2.5 or y > 5.5 else ORANGE if x+y < 6 else COPPER
        return plate(COPPER, i, j, x, y, t, i in (0, 2))
    if y > 6:
        return ORANGE if y > 7 else BROWN if t == 1 or y > 6.5 else RUST
    if i in (2, 3, 4) and y < 5 and 2 <= x+8*(i-2)-y < 16:
        return IRON if t == 1 or 2.5 <= x+8*(i-2)-y < 15.5 else STEEL
    return plate(COPPER, i, j, x, y, t, i in (0, 1))


def canard(i, j, port, x, y, t):
    if j == 0:
        return PALE if t == 1 or y > 1.5*chance(i, x, 5) else SILVER
    if j == 1:
        return BROWN
    if j == 2:
        return RUST if y > 2 else BROWN
    if y > 6:
        return ORANGE if y > 7 else BROWN if t == 1 or y > 6.5 else RUST
    if t < 1 and i == 0 and j == 4:             # the hinge
        r = (x-3)**2 + (y-3)**2
        if r < 5:
            return IRON if r < 1 else STEEL if r < 2.5 else BROWN
    return plate(RUST, i, j, x, y, t, i in (0, 1))


def fin(i, j, port, x, y, t):
    if j == 0:
        return AMBER if y < 3 else ORANGE
    if j == 3:
        return RUST if y > 2 else BROWN
    if i == 1 and j == 2 and 2 < x < 6 and 1 <= y % 3:
        return INK if t == 1 or y % 1 < .5 else IRON     # grille near the foot
    if t < 1 and i == 2 and j == 2 and (x-4)**2 + (y-4)**2 < 9:    # emblem
        return PALE if abs(x-4) + abs(y-4) < 2 else INK if (x-4)**2 + (y-4)**2 > 6 else AMBER
    return plate(COPPER if i > 2 else RUST, i, j, x, y, t, i in (0, 4))


def engine(i, j, port, x, y, t):
    if i < 1 or i > 7:                      # the front is ochre with a dark core
        if i == 0 and x > 5 and 3 < j < 7:
            return OCHRE if t == 1 or x > 6 else BROWN
        return IRON if t < 1 and i == 0 and 3 < x < 3.5 else INK
    if i == 1:                              # grey chamfer around it, with bolts
        if x > 6:
            return PALE if t == 1 or x > 6.5 else SILVER
        if t < 1 and x < .5:
            return IRON
        r = (x-3.25)**2 + (y % 4 - 2)**2
        return STEEL if t == 1 or r > 1 else SILVER if y % 4 < 2 else IRON
    if j < 3:
        return cover(i, j, x, y, t, i in (3, 5))
    if j == 3:                              # hazard lamps on the shoulder
        if i in (2, 3):
            if y < 1 or y > 7 or i == 3 and x > 5:
                return IRON if t == 1 or .5 < y < 7.5 else STEEL
            return LAMP if (1 <= x % 4 < 3 if t == 1 else (x + .5*y) % 4 < 2) else INK
        return PALE if y < 1 and (t == 1 or y < .5 or chance(i, x) < .4) else plate(ORANGE, i, j, x, y, t, True)
    if j == 4:
        c = ORANGE if i < 6 else COPPER
        if t < 1 and i == 4 and text(x if port else 8-x, y, 1.25, 2.5, .5):
            return INK
        if t < 1 and i in (2, 5) and 2 < x < 6 and 2 < y < 6:      # a service hatch
            return BROWN if x < 2.5 or x > 5.5 or y < 2.5 or y > 5.5 else IRON if y % 1 < .5 else DARKER[c]
        return BROWN if y > 7 and (t == 1 or y > 7.5) else plate(c, i, j, x, y, t, i in (4, 6))
    if j == 5:                              # studs in rows
        if i in (3, 4) and 1 <= x % 3 < 2 and 1 <= y % 3 < 2:
            return BROWN if t == 1 or x % 1 + y % 1 > .8 else PALE
        if i == 2 and x < 1:
            return PALE
        return plate(OCHRE, i, j, x, y, t, i in (2, 4, 6))
    if j == 6:
        if y < 3:
            return plate(OCHRE, i, j, x, y, t, i in (2, 4, 6))
        return IRON if t == 1 or y > 3.5 else INK
    return IRON if x < 7 else INK


def jet(i, j, port, x, y, t):
    if i == 3:
        return HOT if x > 5 else CYAN if x > 2 else BLUE
    if i < 2 and x > 7:
        return INK
    if y < 1:
        return STEEL if t == 1 or y > .5 else SILVER
    if t < 1 and (x < .5 or y > 7.5):
        return STEEL if x < .5 else IRON
    if i == 1 and 2 < y < 6 and 1 <= x % 3 < 2:
        return IRON if t == 1 or x % 1 > .5 else INK
    if t < 1 and i == 2 and x > 4:              # tempered by the heat
        return IRON if x > 6.5 or chance(j, y) < .5*(x-4) else BLUE
    return BLUE


def gun(i, j, port, x, y, t):
    if i == 0 or x > 7:
        return INK
    if t < 1 and i == 1 and j in (0, 1) and 3 < y < 5 and x % 2 > 1:
        return INK                              # holes in the barrel's jacket
    if j == 0 or y < 1 and j == 1:
        return SILVER if t < 1 and y > 7.5 and j == 0 else STEEL
    return IRON


def mount(i, j, port, x, y, t):
    if i == 0:
        return IRON
    if x < 1:
        return PALE
    return plate(COPPER if j == 0 else ORANGE if i == 1 else IRON, i, j, x, y, t, t < 1, True)


def beacon(i, j, port, x, y, t):
    return LAMP


def skid(i, j, port, x, y, t):
    return STEEL if y < 1 else IRON


MIDDLE = {hull: 7, fin: 3}      # the last panel to starboard of parts that have both sides
# The panels that take the most room on the page over the flight: rings and panels, from - to.
LARGE = {
    hull: ((0, 6, 0, 0), (8, 11, 0, 0), (0, 14, 1, 1), (0, 14, 3, 3), (0, 8, 4, 4), (0, 6, 5, 5)),
    engine: ((2, 5, 1, 1), (3, 5, 2, 2), (1, 7, 3, 4), (1, 6, 5, 5)),
    wing: ((0, 5, 0, 0), (0, 5, 3, 5)), canard: ((0, 2, 0, 0), (0, 2, 3, 4)), fin: ((0, 4, 1, 2),),
    mount: ((1, 2, 0, 1),), jet: ((0, 2, 0, 2),), gun: ((1, 3, 0, 1),),
}


# The flight. The camera flies along, always as near as the ship still fits on the page. It looks
# TILT degrees down on the plane in which the ship flies level and never turns, so the stars
# stand still: they are too far away for anything else to move them.
TICKS = 6000                    # 30 seconds on the 200 Hz clock
CHECK_TICKS = 50                # cover the loop in the 120-frame check
# Where the ship flies to, equally far apart in time: 0 degrees is to the right, 90 away from
# the camera, 270 towards it; and how steeply it climbs. A loop ends CIRCLES turns farther.
COURSE = (
    (205, 0), (212, 4), (222, 8), (240, 4), (268, -6), (300, -10), (322, -4), (326, 6),
    (314, 12), (286, 8), (258, 0), (246, -6), (262, -8), (296, -2), (330, 6), (346, 8),
    (352, 4), (366, 2), (394, 6), (430, 10), (466, 6), (500, -4), (530, -8), (552, -4),
)
CIRCLES = 1
TILT = 24
SPEED = 1.1                     # units a second; the ship's radius is .25
WEIGHT = .6                     # levels the wings; the turns take up to 1
SETTLE = .3                     # seconds in which the bank follows a turn
ATTACK = .1                     # radians the nose is ahead of the path per unit of lift
ROLL, ROLL_TIME = 18.6, 2.4     # seconds
MARGIN, MARGIN_TOP = 3, 12      # pixels of 256 x 240 that stay free; the DSP does not clip
EVERY = 8                       # ticks from one distance to the next, straight lines between
FOLLOW = .45                    # seconds in which the camera follows the ship
LEAD = .5                       # how much of the free room the ship flies ahead into


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def unit(a):
    length = math.hypot(*a)
    return [x/length for x in a]


def calm(values, step, seconds):
    """A closed curve, smoothed; its values are STEP seconds apart."""
    n, reach = len(values), round(3*seconds/step)
    bell = [math.exp(-.5*(j*step/seconds)**2) for j in range(-reach, reach+1)]
    total = sum(bell)
    return [sum(w*values[(i+j) % n] for j, w in enumerate(bell, -reach))/total for i in range(n)]


def level(heading):
    """0 degrees is to the right, 90 away from the camera."""
    a, e = math.radians(heading), math.radians(TILT)
    return math.cos(a), -math.sin(e)*math.sin(a), math.cos(e)*math.sin(a)


UP = (0, -math.cos(math.radians(TILT)), -math.sin(math.radians(TILT)))


def smooth(u):
    """From 0 to 1 without a jerk."""
    u = max(0, min(1, u))
    return u**3*(10-15*u+6*u*u)


def course(t):
    """The direction in which the ship flies at t seconds."""
    first, u = divmod(t / (TICKS/200/len(COURSE)), 1)
    heading = climb = 0
    for j in range(6):                          # quintic B-spline
        w = sum((-1)**k * math.comb(6, k) * max(0, u+5-j-k)**5 for k in range(6)) / 120
        turns, i = divmod(int(first)+j-2, len(COURSE))
        heading += w*(COURSE[i][0] + 360*CIRCLES*turns)
        climb += w*COURSE[i][1]
    climb = math.radians(climb)
    return [math.cos(climb)*x + math.sin(climb)*y for x, y in zip(level(heading), UP)]


def attitudes():
    """(direction, nose, top) at each tick. The nose follows the path, and the wings lift the
    ship around its turns: that gives the bank."""
    every, h = 4, .02                           # ticks from one value of the lift to the next
    lift = []
    for i in range(0, TICKS, every):
        ahead = course(i/200)
        a = [SPEED*(q-p)/(2*h) + WEIGHT*y for p, q, y in zip(course(i/200-h), course(i/200+h), UP)]
        lift.append([x - dot(a, ahead)*y for x, y in zip(a, ahead)])
        assert math.hypot(*lift[-1]) > .4       # else the ship would turn over in a moment
    lift = list(zip(*(calm([v[c] for v in lift], every/200, SETTLE) for c in range(3))))
    out = []
    for i in range(TICKS):
        j, f = divmod(i/every, 1)
        up = [a+(b-a)*f for a, b in zip(lift[int(j)], lift[(int(j)+1) % len(lift)])]
        ahead = course(i/200)
        up = [x - dot(up, ahead)*y for x, y in zip(up, ahead)]
        nose = unit([x + ATTACK*y for x, y in zip(ahead, up)])
        top = unit([x - dot(up, nose)*y for x, y in zip(up, nose)])
        turn = math.tau*smooth((i/200-ROLL)/ROLL_TIME)
        top = [x*math.cos(turn) + y*math.sin(turn) for x, y in zip(top, cross(nose, top))]
        out.append((ahead, nose, top))
    return out


def looks(nose, top, x, y):
    """The matrix of a ship that is seen X to the right and Y down at a distance of 1. The DSP
    draws it straight ahead and shifts the picture, so turn it as it looks along that line."""
    side = cross(nose, top)
    z = unit((x, y, 1))
    x = unit((z[2], 0, -z[0]))
    return [view(dot(axis, side), -dot(axis, nose), -dot(axis, top)) for axis in (x, cross(z, x), z)]


def places(outer, ship, frame, nearest):
    """The camera's work: (x, y, distance) every EVERY ticks, x and y at a distance of 1. The
    distance is a calm curve that touches the nearest one at which all vertices are in FRAME,
    but not nearer than NEAREST."""
    step, n = EVERY/200, len(ship)
    left, right, top, bottom = frame
    x, y, far = [0]*n, [0]*n, None
    for again in range(4):
        seen = [[[dot(row, v)/1000 for v in outer] for row in looks(nose, up, a, b)]
                for (_, nose, up), a, b in zip(ship, x, y)]
        if far is None:                         # wherever it is on the page
            need = []
            for p in seen:
                near, most = nearest, 2
                for _ in range(16):
                    z = (near+most)/2
                    wide, high = ([a/(z+c) for a, c in zip(p[k], p[2])] for k in (0, 1))
                    if max(wide)-min(wide) < right-left and max(high)-min(high) < bottom-top:
                        most = z
                    else:
                        near = z
                need.append(most)
        else:
            need = [max(nearest, *(max(a/(right-i if a > 0 else left-i), b/(bottom-j if b > 0 else top-j)) - c for a, b, c in zip(*p)))
                    for p, i, j in zip(seen, x, y)]
        push, far = need, calm(need, step, FOLLOW)
        while any(a < b for a, b in zip(far, need)):
            push = [p + 1.5*max(0, b-a) + .0002*(b > a) for p, a, b in zip(push, far, need)]
            far = calm(push, step, FOLLOW)
        middles = []
        for k, low, high in ((0, left, right), (1, top, bottom)):
            middle = []
            for p, z, (ahead, _, _) in zip(seen, far, ship):
                flat = [a/(z+c) for a, c in zip(p[k], p[2])]
                room = max(0, high-low - (max(flat)-min(flat)))/2
                middle.append((low+high - max(flat)-min(flat))/2 + LEAD*room*ahead[k])
            middles.append(calm(middle, step, FOLLOW))
        if again < 3:
            x, y = middles
    return list(zip(x, y, far))


def flight(vertices, distance, rows, columns, width, height, fine):
    """At each tick what the 68030 needs: nine matrix elements (1 = 16384), the scale at the
    ship's distance (1024 = full, at that distance) and its place on the page, x in 1/FINE and
    y in 1/256 of a pixel. Rows and columns are the pixels per unit at a distance of 1."""
    # The vertices that lie farthest out in some direction are the first to leave the page.
    outer = {max(vertices, key=lambda v: dot(v, d)) for d in
             ((math.cos(a)*math.cos(b), math.sin(a)*math.cos(b), math.sin(b))
              for a in (math.tau*i/24 for i in range(24)) for b in (math.pi*(j-5.5)/12 for j in range(12)))}
    ship, side = attitudes(), MARGIN*width/256
    frame = (side-width/2)/columns, (width/2-side)/columns, (MARGIN_TOP-height/2)/rows, (height/2-MARGIN)/rows
    place = places(outer, ship[::EVERY], frame, distance)
    out = []
    for i, (_, nose, top) in enumerate(ship):
        j, f = divmod(i/EVERY, 1)
        x, y, z = (a+(b-a)*f for a, b in zip(place[int(j)], place[(int(j)+1) % len(place)]))
        turned = looks(nose, top, x, y)
        scale = distance/z
        if i % 5 == 0:
            for v in outer:
                a, b, c = (dot(row, v)/1000 for row in turned)
                assert (frame[0]-x)*1.01 < a/(z+c) < (frame[1]-x)*1.01 and (frame[2]-y)*1.01 < b/(z+c) < (frame[3]-y)*1.01
        assert 1/16 <= scale <= 1
        out.append((*(max(-16384, min(16384, round(v*16384))) for row in turned for v in row),
                    round(scale*1024), round((width/2 + columns*x)*fine), round((height/2 + rows*y)*256)))
    return out
