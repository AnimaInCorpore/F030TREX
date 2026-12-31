"""Swept-wing interceptor for the Falcon DSP renderer. Dimensions in thousandths."""

import math

TILE = 8
INK, GLASS, IRON, STEEL, SILVER, EDGE, UMBER, BRONZE, COPPER, ORANGE, GOLD, SAND, LAMP, BLUE, CYAN, HOT = range(16)


def view(x, y, z):
    """Initial front three-quarter view. The camera looks along positive Z."""
    angle, elevation = math.radians(41), math.radians(22)
    c, s = math.cos(angle), math.sin(angle)
    depth = s*x + c*y
    return (-c*x + s*y, -math.sin(elevation)*depth + math.cos(elevation)*z,
            math.cos(elevation)*depth + math.sin(elevation)*z)


def mesh():
    """Connect successive cross sections, closing each end at a shared pole."""
    vertices, faces = [], []

    def loft(paint, sections, side=1):
        rings = []
        sides = len(sections[1])
        for section in sections:
            if len(section) == 1:
                rings.append([len(vertices)] * sides)
            else:
                assert len(section) == sides
                rings.append([len(vertices) + side*j % sides for j in range(sides)])
            vertices.extend(view(side*x, y, z) for x, y, z in section)
        for i, (a, b) in enumerate(zip(rings, rings[1:])):
            for j in range(sides):
                k = (j+1) % sides
                v = [a[j], a[k], b[k], b[j]]
                # Screen winding is clockwise. Cross the diagonals in reverse for light.
                def diagonal(p, q):
                    return [x-y for x, y in zip(vertices[v[p]], vertices[v[q]])]
                u, w = diagonal(3, 1), diagonal(2, 0)
                n = [u[r-2]*w[r-1] - u[r-1]*w[r-2] for r in range(3)]
                length = math.hypot(*n)
                faces.append((v, [x/length for x in n], paint, i, j))

    # From the canopy ridge out to the sill, shoulder and bevelled belly.
    def body(y, width, glass, height, deck, floor):
        half = [(0, -height), (glass*.58, -height+1), (glass, -deck),
                (.86*width, -deck+1), (width, -deck+6), (width*.92, floor-8),
                (width*.68, floor-1), (width*.36, floor), (0, floor)]
        return [(x,y,z) for x,z in half] + [(-x,y,z) for x,z in half[-2:0:-1]]

    loft(hull, [[(0,-242,12)], body(-239, 7, 4, -7, -9, 17),
                body(-208, 22, 14, 4, 1, 21), body(-186, 27, 19, 12, 6, 23),
                body(-154, 33, 22, 25, 13, 25), body(-117, 40, 25, 39, 20, 28),
                body(-89, 46, 26, 44, 26, 32), body(-58, 52, 26, 47, 31, 35),
                body(-20, 56, 23, 49, 35, 38), body(9, 59, 19, 49, 38, 39),
                body(34, 60, 12, 47, 40, 40), body(53, 60, 10, 52, 40, 41),
                body(79, 58, 10, 49, 37, 39), body(112, 55, 11, 45, 33, 33),
                body(149, 49, 12, 38, 29, 29), body(162, 46, 12, 36, 27, 27),
                [(0,162,-4)]])

    # A thin, flat airfoil, from the leading edge around the lower surface.
    def foil(x, front, back, z, h, fin=False):
        section = [(front, 0), (front+3, h), ((front+back)/2, h),
                   (back-3, h), (back, 0), (back-3, -h), ((front+back)/2, -h), (front+3, -h)]
        if fin:
            return [(d,y,z) for y,d in section]
        return [(x,y,z+d) for y,d in section]

    loft(tail, [[(0,98,-35)], foil(0, 26, 161, -40, 8, True),
                foil(0, 61, 166, -53, 6, True), foil(0, 98, 173, -73, 5, True),
                foil(0, 132, 181, -88, 4, True), foil(0, 156, 193, -102, 3, True),
                [(0,177,-103)]])

    # Chamfered engine housings and two smaller thrust ducts at the stern.
    def box(y, x, z, w, h):
        return [(x+dx,y,z+dz) for dx,dz in ((0,-h), (.78*w,-h), (w,-.7*h),
                (w,.72*h), (0,h), (-w,.72*h), (-w,-.7*h), (-.78*w,-h))]

    for side in (-1, 1):
        loft(wing, [[(51,76,-4)], foil(55, 5, 147, -5, 10),
                    foil(79, 18, 146, -7, 9), foil(110, 30, 137, -9, 8),
                    foil(139, 42, 127, -11, 7), foil(165, 56, 118, -13, 6),
                    foil(193, 69, 107, -18, 5), foil(224, 83, 98, -21, 3),
                    [(227,91,-21)]], side)

        loft(housing, [[(53,-40,1)], box(-26, 54, 2, 13, 28),
                       box(2, 58, 2, 19, 39), box(26, 60, 0, 21, 41),
                       box(57, 60, -1, 22, 40), box(92, 59, -1, 22, 38),
                       box(125, 57, 0, 21, 34), box(148, 55, 0, 21, 31),
                       box(157, 55, 0, 19, 28), [(55,157,0)]], side)

        loft(duct, [[(55,151,1)], box(156,55,1,18,23), box(181,55,1,17,21),
                    box(203,55,1,15,17), [(55,203,1)]], side)

        def foreplane(x, front, back, z):
            return [(x,front,z), (x,front+4,z+3), (x,back-4,z+3),
                    (x,back,z), (x,back-4,z-3), (x,front+4,z-3)]
        loft(canard, [[(26,-145,8)], foreplane(30,-190,-96,8),
                      foreplane(64,-156,-104,6), foreplane(103,-124,-110,4),
                      [(106,-115,4)]], side)

        # The two forward rails on each shoulder stand clear of the fuselage.
        for z in (-12, 8):
            def rail(y, x, r):
                return [(x-r,y,z-r), (x+r,y,z-r), (x+r,y,z+r), (x-r,y,z+r)]
            loft(spar, [[(56,-121,z)], rail(-120,56,2.5), rail(-61,60,3.5),
                        rail(-44,59,6), rail(-19,56,7), [(56,-16,z)]], side)

    assert len(faces) == 768
    assert max(math.hypot(*v) for v in vertices) < 250
    return vertices, faces


def colours(phase, level):
    light = (level - 8) / 23
    pulse = .5 + .5 * math.cos(math.tau * phase / 8)
    paint = [(10,14,21), (26,31,40), (49,55,66), (87,98,114), (154,170,184),
             (223,230,222), (64,31,22), (117,52,26), (193,88,40), (234,128,55),
             (249,172,61), (255,219,136)]
    return [[v*(.53+.63*light) + sheen*light**8 for v, sheen in zip(c, (45,54,67))]
            for c in paint] + [(255, 195+51*pulse, 16), (39, 70, 105),
                               (57, 149+50*pulse, 238), (123+105*pulse, 237, 255)]


def pack(panels, size, count):
    """Share matching panels on mirrored parts, then pack the tiles across sheets."""
    pitch = size // TILE
    sheets = [[INK] * (size * size) for _ in range(count)]
    slots, mapped = {}, []
    for vertices, normal, paint, i, j in panels:
        key = paint, i, j
        if key not in slots:
            sheet, slot = divmod(len(slots), pitch * pitch)
            if sheet >= count:
                raise ValueError("ship paint exceeds DSP texture memory")
            row, col = divmod(slot, pitch)
            slots[key] = sheet, col, row
            # The first corner of a face is at the high end of V.
            for y in range(TILE):
                dst = ((row+1)*TILE-1-y)*size + col*TILE
                for x in range(TILE):
                    sheets[sheet][dst+x] = paint(i*TILE+x, j*TILE+y)
        mapped.append((vertices, normal, *slots[key]))
    return sheets, mapped


def service_port(x, y):
    """Octagonal bezel with a slotted bronze cap."""
    radius = x*x+y*y
    if radius <= 13:
        return UMBER if abs(x+y) < 2 else GOLD
    if radius <= 23:
        return INK
    if radius <= 34:
        return SAND if x+y < 0 else BRONZE
    return COPPER


def hull(x, y):
    # The nose is at x=0. Fold the skin down the centreline to the keel.
    y = min(y,127-y)
    if x < 20:
        if x in (13, 14) and y in (17, 18, 19):
            return IRON
        if y >= 32:
            return BRONZE if y < 48 else UMBER
        if x >= 18 and y < 17:
            return STEEL
        return SAND if y in (22,23) else GOLD if y < 24 else COPPER

    # Satin black canopy with metal mullions, followed by the avionics spine.
    if y < 16:
        if x < 82:
            if x in (20, 21, 39, 40, 54) or y in (7, 15):
                return SILVER
            if y > 7:
                return INK if x < 55 else IRON
            if x < 54:
                if x+y in (36, 37, 46):
                    return STEEL
                return IRON if x < 39 else GLASS
            if x in (59, 60, 63, 64, 67, 68) and y >= 3:
                return EDGE
            return STEEL if y < 5 else GLASS
        if x < 88:
            return INK if y < 11 else GOLD
        if x in (88, 89, 99) or y == 13:
            return SAND
        if 5 < y < 12 and 101 < x < 115:
            return INK if x % 4 < 3 else STEEL
        return BRONZE if y > 10 else COPPER

    if y < 25:                         # polished rails and intake slots
        if 43 <= x <= 56 and 17 <= y <= 21:
            return (UMBER, INK, GOLD, ORANGE)[(x+y//3) % 4]
        if x in (31, 32, 71, 72) and 19 <= y <= 21:
            return IRON
        if x in (39, 61, 80, 105) or y == 16:
            return BRONZE
        if y >= 23:
            return SAND
        return GOLD if x < 62 else ORANGE
    if y < 32:
        if 54 <= x <= 68 and y < 29:
            return STEEL if x % 4 == 0 else IRON
        return BRONZE if y == 31 else COPPER

    if x >= 120:                       # main aft heat exchanger
        if x >= 124:
            return CYAN if y % 8 < 3 else BLUE
        return INK if y % 4 < 3 else STEEL
    if y < 43:                         # inset equipment hatch behind the side rails
        if 48 <= x <= 75:
            if x in (48, 75) or y == 42:
                return SAND
            return service_port((x-61)//2, y-37)
        return INK if y < 39 else UMBER
    if y < 50:
        if 28 < x < 61 and y in (45,46):
            return IRON
        return BRONZE if y < 46 else COPPER
    # Underside. Landing doors, warning tape and two recessed coolant lines.
    if x < 59:
        if 34 <= x <= 51 and y in (53,54,55):
            return GOLD if (x+y) % 6 < 3 else INK
        if x in (29, 30, 57) or y in (51,63):
            return IRON
        if x in (36, 52) and 58 <= y <= 60:
            return SILVER
        return BRONZE if y < 52 else COPPER
    if x < 74:
        return service_port(x-66, y-57)
    if y < 54:
        return GOLD if x % 9 < 2 else BRONZE
    if y in (55,56):
        return CYAN if x % 12 < 8 else GLASS
    if y >= 62:
        return COPPER
    return (STEEL, INK, INK, IRON, GLASS)[x % 5]


def wing(x, y):
    # Wrap the motif over both surfaces, measured from the gold leading edge.
    d = min(y,63-y)
    if d < 8:
        return SAND if d < 6 else GOLD
    if d in (8, 24) or x in (13, 54):
        return UMBER
    if d >= 25:                        # control surface with two exposed hinges
        if x % 16 < 3:
            return STEEL if d < 29 else INK
        return BRONZE if d > 29 else COPPER
    if x < 15:
        return COPPER
    if x < 30:                         # four louvres and a yellow warning placard
        if 12 <= d <= 20:
            return (INK, IRON, GOLD, ORANGE)[(x+d//4) % 4]
        if d == 22:
            return LAMP if x < 24 else BRONZE
    if 30 <= x <= 52:
        # Two long, open chevrons and a solid arrowhead point outboard.
        slant = (x-30) + abs(2*d-32)
        if slant <= 10 or 14 <= slant <= 18 or 22 <= slant <= 25:
            return IRON
        if slant in (11, 12):
            return SAND
    if x in (51,52) and 10 <= d <= 12:
        return INK
    return GOLD if d == 9 else ORANGE


def tail(x, y):
    d = min(y,63-y)
    if d < 8 or d > 24:
        return GOLD if d < 5 else BRONZE
    if d in (9, 23) or x in (10, 38):
        return UMBER
    if 12 <= x <= 16 and 14 <= d <= 21:
        return INK if d % 3 else STEEL
    if 20 <= x <= 35 and 12 <= d <= 21:
        stripe = x - d//3
        if 17 <= stripe <= 28:
            return SAND if stripe in (19, 20, 21, 24, 25, 26) else IRON
    return COPPER if d > 11 else ORANGE


def housing(x, y):
    y = min(y,63-y)
    if x >= 64:
        return STEEL if y % 6 < 2 else INK
    if x < 14:
        return GOLD if x >= 11 and y < 22 else UMBER
    if y < 8:
        if 24 <= x < 38 and 1 <= y <= 6:
            # Repeated high-contrast walkways on the engine covers.
            return SAND if (x+y//2) % 6 < 3 else IRON
        if x in (22, 38, 49) or y == 7:
            return BRONZE
        if 41 <= x < 54 and 2 <= y <= 5:
            return UMBER if x % 5 else SAND
        return ORANGE
    if 17 <= x <= 38 and 8 <= y <= 15:  # five amber shoulder lamps in a black recess
        return LAMP if 10 <= y <= 13 and (x-18) % 4 < 2 else INK
    if y < 16:
        return SAND if y == 8 else COPPER
    if y < 24:
        if 22 <= x <= 33:
            return INK if x % 4 < 2 and y % 3 else BRONZE
        if x in (16, 36, 47, 60) or y == 23:
            return UMBER
        return BRONZE if x > 40 else COPPER
    if 29 <= x <= 54:
        if y == 24 or x in (29,54):
            return SAND
        return (INK, STEEL, IRON, INK)[x % 4]
    return UMBER


def canard(x, y):
    d = min(y,47-y)
    if d < 8:
        return SAND
    if 10 <= x < 20 and 10 <= d <= 13:
        return IRON if x-d//2 in (6, 7, 11, 12) else GOLD
    if d in (9,14) or x == 20:
        return BRONZE
    return GOLD if d == 10 else ORANGE


def spar(x, y):
    if 22 <= x < 26:
        return GOLD
    if x > 25:
        return BRONZE
    return STEEL if y < 8 else INK


def duct(x, y):
    if x >= 24:
        return HOT if x > 27 else CYAN if x > 25 else INK
    if x in (10, 21):
        return IRON
    if 13 <= x <= 17 and y % 16 < 5:
        return STEEL if x == 15 else GLASS
    return BLUE if y % 8 < 6 else STEEL


# Screen centre, scale (256 = full), heading clockwise from up, pitch towards
# the camera and bank. Unwrapped angles keep the roll going through a full turn.
COURSE = (
    (131, 125, 256, -113,  44, -58),
    ( 92, 152, 212,  -98, -12, -38),
    ( 49, 128, 110,  -12, -50,  55),
    ( 73,  65,  90,   44,  -8,  34),
    (141,  54, 105,  104,  25, 205),
    (202,  96, 142,  131,  54, 368),
    (175, 150, 182,  216,  41, 414),
    (126, 128, 249,  299,   4, 366),
    ( 58, 101, 140,  274, -44, 299),
    ( 66,  54,  82,  385, -35, 389),
    (143,  76, 122,  483,  17, 403),
    (188, 156, 147,  541,  43, 325),
    (128, 181, 108,  626,  18, 262),
    ( 94, 120, 195,  727, -30, 368),
    (148,  81, 137,  819, -55, 418),
    (193, 111, 143,  911,  14, 346),
)
CHECK_TICKS = 35                # cover the loop in the 120-frame check
TICKS = 4096                    # 20.48 seconds on the 200 Hz clock


def flight(tick):
    """One smooth looping camera-relative pose in the host's fixed-point units."""
    segment, r = divmod(tick * len(COURSE), TICKS)
    f = r / TICKS

    def key(i):
        lap, index = divmod(i, len(COURSE))
        x, y, scale, h, p, b = COURSE[index]
        return x, y, scale, h + 1080*lap, p, b + 360*lap

    def spline(a, b, c, d):
        return b + .5*f*(c-a + f*(2*a-5*b+4*c-d + f*(3*(b-c)+d-a)))

    x, y, zoom, heading, pitch, bank = map(lambda v: spline(*v),
                                          zip(*(key(segment+j) for j in (-1, 0, 1, 2))))
    x, y = round(x), round(y)
    # A radius .25 sphere projects to <90 by 112 pixels either side of
    # centre. Keep the entire mesh in the page and below the rate display.
    zoom = min(round(zoom), 256, min(x-2, 254-x)*256//90, min(y-13, 238-y)*256//112)
    assert 64 <= zoom <= 256

    # Desired orientation Rz(heading) Rx(pitch) Ry(bank). Remove the initial
    # view, then decompose into the existing 68030 Z-X-Z rotation order.
    h, p, b = map(math.radians, (heading, pitch, bank))
    ch, sh = math.cos(h), math.sin(h)
    cp, sp = math.cos(p), math.sin(p)
    cb, sb = math.cos(b), math.sin(b)
    a = view(ch*cb-sh*sp*sb, -sh*cp, ch*sb+sh*sp*cb)
    b = view(sh*cb+ch*sp*sb, ch*cp, sh*sb-ch*sp*cb)
    c = view(-cp*sb, sp, cp*cb)
    angles = math.atan2(c[0], c[1]), math.atan2(math.hypot(*c[:2]), c[2]), math.atan2(a[2], -b[2])
    return *(round(angle*1024/math.tau) for angle in angles), zoom, x, y
