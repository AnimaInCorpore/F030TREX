"""A twin-engine interceptor for the Falcon DSP renderer. Dimensions in thousandths."""

import math


def mesh():
    """Closed lofts. Each panel also has a tile in one of four 14 x 16 atlases."""
    vertices, faces = [], []

    def loft(kind, sides, rings, point, mirror=1, first=0):
        indices = []
        for ring in rings:
            row = []
            for j in range(sides):
                angle = mirror * j * math.tau / sides
                p = point(*ring, math.sin(angle), math.cos(angle))
                if j == 0 or p != vertices[row[0]]:
                    row.append(len(vertices))
                    vertices.append(p)
                else:                       # a cap shares one pole
                    row.append(row[0])
            indices.append(row)
        for i, (a, b) in enumerate(zip(indices, indices[1:])):
            for j in range(sides):
                k = (j + 1) % sides
                v = [a[j], a[k], b[k], b[j]]
                # Screen winding is clockwise. Cross the diagonals in reverse for light.
                def diagonal(p, q):
                    return [x - y for x, y in zip(vertices[v[p]], vertices[v[q]])]
                u, w = diagonal(3, 1), diagonal(2, 0)
                n = [u[r-2] * w[r-1] - u[r-1] * w[r-2] for r in range(3)]
                length = math.hypot(*n)
                faces.append((v, [x / length for x in n], kind, first + i, j))

    # Nose to stern. A raised spine carries the glass and meets the aft fairing.
    def hull(y, width, top, bottom, s, c):
        return width*s, y, (bottom-top)/2 - (top+bottom)/2*c
    loft(0, 16, [(-241, 0, 0, 0), (-216, 8, 6, 6), (-158, 19, 13, 11),
                 (-121, 24, 17, 15), (-105, 26, 22, 16), (-76, 29, 42, 19),
                 (-45, 32, 48, 21), (-24, 36, 44, 23), (0, 43, 35, 25),
                 (36, 48, 30, 26), (82, 44, 25, 22), (124, 32, 20, 17),
                 (146, 23, 16, 14), (150, 21, 14, 12), (150, 0, 0, 0)], hull)

    for side in (-1, 1):
        # Spanwise sections, leading edge to trailing edge around each spar.
        def wing(x, y, chord, h, s, c):
            return side*x, y-chord*s, 4-h*c
        loft(1, 8, [(22, 6, 0, 0), (26, 6, 92, 14), (62, 27, 82, 13),
                    (103, 56, 71, 10), (138, 82, 57, 8), (179, 105, 38, 6),
                    (200, 113, 24, 4), (203, 114, 0, 0)], wing, side)

        def pod(y, r, s, c):
            return side*(86 + r*s), y, -5-r*c
        loft(2, 12, [(-55, 0), (-64, 18), (-58, 24), (-27, 28), (30, 32),
                     (90, 32), (138, 30), (159, 24), (167, 26), (184, 24),
                     (184, 18), (173, 0)], pod, side)

        # A tapered plasma jet starts inside each nozzle.
        loft(2, 8, [(177, 0), (184, 16), (199, 11), (229, 0)], pod, side, 11)

        def fin(x, y, z, chord, h, s, c):
            return side*(x-h*c), y-chord*s, z
        loft(3, 6, [(86, 93, -20, 0, 0), (88, 98, -23, 55, 8),
                    (93, 122, -46, 41, 5), (102, 150, -79, 24, 4),
                    (106, 158, -91, 17, 2), (106, 158, -92, 0, 0)], fin, side)

        def rail(y, r, s, c):
            return side*(195+r*s), y, 4-r*c
        loft(3, 6, [(16, 0), (61, 5), (82, 8), (131, 8), (142, 6), (142, 0)],
             rail, side, 6)
    assert len(faces) == 768
    assert max(math.hypot(*v) for v in vertices) < 250
    return vertices, faces


def colours(phase, level):
    light = (level - 8) / 23
    pulse = .5 + .5 * math.cos(math.tau * phase / 8)
    # Gunmetal, ceramic armour, vermilion, gold, canopy glass and emissive strips.
    paint = [(9, 14, 27), (32, 44, 62), (68, 87, 107), (116, 138, 157),
             (191, 210, 218), (247, 248, 231), (154, 26, 11), (255, 68, 18),
             (255, 164, 34), (6, 40, 70), (13, 120, 168)]
    return [[v*(.38+.72*light) + sheen*light**10 for v, sheen in zip(c, (45, 52, 62))]
            for c in paint] + [(27, 189, 255), (94+135*pulse, 244, 255), (255, 116+118*pulse, 45),
                               (48+60*pulse, 91+96*pulse, 255), (165+88*pulse, 255, 255)]


# Paint in integer texels. Each cross section uses six rows per facet.
# The same sixteen inks work at all light levels, including the five emitters.
INK, IRON, STEEL, GREY, PEARL, WHITE, RED, ORANGE, GOLD, NAVY, BLUE, CYAN, ICE, AMBER, JET, HOT = range(16)


def hatch(x, y, w, h):
    """Flush door with clipped corners, a bevel, two hinges and a recessed latch."""
    dx, dy = min(x, w-1-x), min(y, h-1-y)
    if dx == 0 and dy in (2, 3):
        return IRON
    if dx == 0 or dy == 0 or dx + dy == 2:
        return STEEL
    if y == 1 or x == 1:
        return WHITE
    if x == w-2 or y == h-2:
        return GREY
    if dx <= 3 and abs(2*y-h+1) <= 1:
        return IRON
    return PEARL


def hull(x, y):
    # Fold the skin down the centreline. The nose is at x=0, the keel at y=47.
    y = min(y, 95-y)
    if x < 8:
        return STEEL if x == 6 else IRON
    if x >= 82:
        if x >= 89:
            return ICE if y < 5 else CYAN if y < 9 else INK
        return STEEL if y % 6 < 2 else IRON

    # Anti-glare strip, canopy sill, two hoops and a diagonal glint on the glass.
    rim = min(12, (x-23)*2, (56-x)*2)
    if y < rim:
        if y >= rim-2 or x in (35, 36, 46):
            return INK
        if y == rim-3:
            return BLUE
        if x + y in (32, 33, 43) and y < 7:
            return WHITE if y < 3 else CYAN
        return CYAN if y < 2 else BLUE if y < 6 else NAVY
    if 11 <= x < 20 and 6 <= y < 10:
        return (STEEL, IRON, PEARL)[(x+y//2) % 3]
    if x <= 25 and y < 3:
        return CYAN if x in (17, 18) else IRON
    if 13 <= y <= 16 and x < 62:
        return RED if y == 16 else ORANGE
    if 59 <= x <= 79 and y < 9:       # split dorsal radiator and central conduit
        if y < 2:
            return CYAN if x in (63, 64, 74, 75) else STEEL
        if y == 8:
            return GREY
        return (INK, INK, GREY, IRON)[(x+y//4) % 4]
    if 38 <= x <= 50 and 19 <= y <= 28:
        return hatch(x-38, y-19, 13, 10)
    if 19 <= x <= 28 and 23 <= y <= 28:
        return INK if x % 3 else GREY
    if y >= 35:                        # ventral bay doors and recessed cable runs
        if 16 <= x <= 23 and y > 41:
            return INK if y == 47 or x == 16 else STEEL if x < 21 else GREY
        if 28 <= x <= 53 and y >= 38:
            return hatch(x-28, y-38, 26, 10)
        if x > 54:
            if y in (36, 37):
                return ORANGE if x < 68 else CYAN
            if 39 <= y <= 43 and x in (58, 59, 66, 67, 74, 75):
                return GOLD if y < 41 else GREY
            if y in (40, 44):
                return STEEL if x % 7 else GREY
            return IRON if x % 7 < 5 else INK
    if x in (13, 22, 32, 54, 57, 79) or y in (12, 31, 34):
        return GREY
    return WHITE if y < 8 or 54 < x < 57 else PEARL


def wing(x, y):
    # Distance from the leading edge. The upper skin wraps across row zero.
    y %= 48
    d = min(abs(y-12), 60-y)
    if d < 3:
        return IRON if d < 2 else GREY
    if d >= 20:                        # ailerons with exposed actuators
        if x in (21, 22, 32, 33, 39):
            return GREY if d < 23 else INK
        return INK if d == 20 else STEEL
    if 7 <= x < 17:                    # wing root heat exchangers
        if d in (6, 7, 17):
            return STEEL
        if 9 <= d <= 14:
            return (IRON, INK, GREY)[d % 3] if x < 14 else STEEL
        if x == 15:
            return GREY
    if x >= 37:
        return ORANGE if d < 15 else RED
    if x in (33, 34):
        return ORANGE
    if 23 <= x <= 31 and 7 <= d <= 16:
        if 12 < y < 36:
            return hatch(x-23, d-7, 9, 10)
        # White delta insignia on a dark field. Point towards the leading edge.
        r = abs(x-27)
        if 2*r <= d-9 and d <= 13+r:
            return ORANGE if r == 0 and d > 10 else WHITE
        return IRON if d < 16 else STEEL
    if d == 5 or d == 18 or x in (18, 22, 32):
        return GREY
    return WHITE if d < 5 or x >= 35 else PEARL


def engine(x, y):
    if x >= 75:                        # taper from hot core to blue plasma
        if x >= 91:
            return JET
        return HOT if x + y % 3 < 86 else CYAN
    if x >= 68:
        return ICE if x >= 71 else CYAN
    if x >= 45:                        # slotted cooling jacket and nozzle petals
        if x in (51, 52):
            return CYAN if y % 12 < 9 else INK
        if x in (46, 55, 66):
            return GREY
        if x < 50:
            return GOLD if (x+y) % 6 < 3 else INK
        return (INK, IRON, IRON, STEEL, STEEL, IRON)[y % 6]

    y %= 72
    y = min(y, 71-y)
    if x < 7:
        return INK if y % 4 < 3 else STEEL
    if x < 11 or x in (41, 42):
        return ORANGE
    if 24 <= x <= 30:
        if y < 9:                      # forward chevrons on the engine cowls
            chevron = x - y//2
            if chevron in (25, 26):
                return WHITE
            if chevron == 27:
                return RED
        if y > 26 and 25 < x < 29:
            return WHITE if y in (29, 30) else INK if y >= 33 else RED
        return RED if x == 30 else ORANGE
    if 15 <= x <= 22 and y <= 6:
        if y == 6:
            return STEEL
        return CYAN if x in (16, 17) and y <= 3 else INK if x % 3 else GREY
    if 32 <= x <= 39 and y < 8:
        return hatch(x-32, y, 8, 8)
    if 12 <= y <= 15:
        return AMBER if x in (19, 20, 36, 37) else IRON
    if y >= 28:
        if 32 <= x <= 38:
            return IRON if x % 3 else GREY
        if 14 <= x < 22:
            return hatch(x-14, y-28, 8, 8)
    if x in (13, 23, 31, 40, 44) or y in (9, 27):
        return GREY
    return WHITE if y < 4 or 20 <= y < 26 else PEARL


def trim(x, y):
    if x >= 41:                        # wingtip rails, navigation lights and clamps
        if x < 48 or x >= 68:
            return AMBER
        if x < 56 or x in (58, 59, 65):
            return IRON
        return ORANGE if y % 9 < 3 else WHITE
    # Canted fins with high-visibility caps and parallel recognition stripes.
    if x >= 21:
        return ORANGE if x >= 23 else RED
    if x in (11, 12, 16, 17):
        return WHITE
    return STEEL if y % 9 == 0 else IRON


def textures():
    """U runs down the loft. V runs around it, reversed in DSP memory."""
    return [[paint(x, 95-y) for y in range(96) for x in range(96)]
            for paint in (hull, wing, engine, trim)]
