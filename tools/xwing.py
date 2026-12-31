"""The X-wing of the chase (make FILM=chase) for the DSP texture renderer: what spaceship.py
is for the interceptor, mesh(), pack() and colours(). It flies the interceptor's flight.

Reads xwing_fine.obj and .png of tools/blender_film_ship.py: the game's coarsest mesh with
finer engines, guns and droid, the page with the light that its parts keep off each other.
Both are local files, not in the repository. The second half of the mesh mirrors the first.

The DSP draws faces of four corners, each with a rectangle of texels. So flat pairs of
triangles become one face, long faces are cut, and each gets a tile of its own, filled from
the page. A triangle has half a tile and its mirror image the other half: they meet at the
longest side, where both show the same. offsets() improves the order of drawing.
"""
import math
import struct
import zlib
from pathlib import Path

try:
    from . import spaceship
except ImportError:
    import spaceship

WHERE = str(Path(__file__).resolve().parent.parent/"blender/swbf/space/xwing_fine")
FLAT = 8                        # degrees between two triangles that become one face
LONGEST = 90                    # units of a radius of 250: a span may not have more pixels than the loops
SMALLEST = 2                    # texels of a tile's side
PAINT = 13                      # colours of the page; the others are the engines' light
RIM, GLOW, CORE = 13, 14, 15
ENGINES = [(x, y, -6.2) for x in (1.27, -1.27) for y in (1.19, -1.19)]      # as in the chase, metres
NOZZLE, SIDES = .40, 6
SAMPLES = 3                     # squared, of the page for a texel

dot, cross, unit = spaceship.dot, spaceship.cross, spaceship.unit


def sub(a, b):
    return [p-q for p, q in zip(a, b)]


def mix(a, b, f):
    return tuple(p + (q-p)*f for p, q in zip(a, b))


def read_obj(path):
    """Corners and page places of the triangles, outside counter-clockwise."""
    places, page, faces = [], [], []
    try:
        lines = open(path).read().split("\n")
    except FileNotFoundError:
        raise SystemExit("%s is missing: a local file from the game, docs/asset-conversion.md tells how to make it" % path)
    for w in map(str.split, lines):
        if w and w[0] == "v":
            places.append(tuple(map(float, w[1:4])))
        elif w and w[0] == "vt":
            page.append(tuple(map(float, w[1:3])))
        elif w and w[0] == "f":
            corners = [[int(k)-1 for k in c.split("/")[:2]] for c in w[1:4]]
            faces.append(([places[c[0]] for c in corners], [page[c[1]] for c in corners]))
    return faces


def read_png(path):
    """(width, rows of bytes) of a plain RGB picture."""
    data, at, packed = open(path, "rb").read(), 8, b""
    while at < len(data):
        size, kind = struct.unpack(">L4s", data[at:at+8])
        body = data[at+8:at+8+size]
        if kind == b"IHDR":
            width, height, *form = struct.unpack(">LLBBBBB", body)
            assert form == [8, 2, 0, 0, 0], "not a plain RGB picture"
        elif kind == b"IDAT":
            packed += body
        at += 12 + size
    raw, rows, above = zlib.decompress(packed), [], bytes(3*width)
    for y in range(height):
        kind, row = raw[y*(3*width+1)], bytearray(raw[y*(3*width+1)+1:(y+1)*(3*width+1)])
        for x in range(3*width):
            a, b, c = row[x-3] if x > 2 else 0, above[x], above[x-3] if x > 2 else 0
            p = a+b-c
            near = min((abs(p-a), 0, a), (abs(p-b), 1, b), (abs(p-c), 2, c))[2]
            row[x] = row[x] + (0, a, b, (a+b) >> 1, near)[kind] & 255
        rows.append(bytes(row))
        above = row
    return width, rows


def faces_of(triangles):
    """Corner places, clockwise from outside, of faces with 3 or 4 corners, and which triangles
    each covers. Flat pairs first, the best ones before the others."""
    index = {}
    corners = [[index.setdefault(tuple(round(1000*c) for c in p), len(index)) for p in t] for t, _ in triangles]
    place = [tuple(c/1000 for c in k) for k in index]
    normal = [unit(cross(sub(place[b], place[a]), sub(place[c], place[a]))) for a, b, c in corners]
    edge, pairs = {}, []
    for n, t in enumerate(corners):
        for i in range(3):
            edge.setdefault((t[i], t[i-2]), []).append(n)
    for (a, b), mine in edge.items():
        for n in mine:
            for m in edge.get((b, a), ()):
                if n < m and dot(normal[n], normal[m]) > math.cos(math.radians(FLAT)):
                    p, q = (next(c for c in corners[k] if c not in (a, b)) for k in (n, m))
                    ring, out = [place[c] for c in (b, p, a, q)], unit([x+y for x, y in zip(normal[n], normal[m])])
                    sides = [unit(sub(ring[i], ring[i-1])) for i in range(4)]
                    square = min(dot(cross(sides[i-1], sides[i]), out) for i in range(4))
                    if square > .08:            # convex, and the more like a rectangle the better
                        pairs.append((-square, n, m, ring))
    faces, used = [], set()
    for _, n, m, ring in sorted(pairs):
        if not used & {n, m}:
            used |= {n, m}
            faces.append((ring[::-1], (n, m)))
    return faces + [([place[c] for c in t][::-1], (n,)) for n, t in enumerate(corners) if n not in used]


def trim(faces):
    """End parts where they go into others: what crosses a face has no right place in the order."""
    out = []
    for ring, source in faces:
        root = [x < .5 and abs(y) < .25 and -4.6 < z < -2.1 for x, y, z in ring]
        if any(r and abs(p[1]) > .2 for r, p in zip(root, ring)):
            continue                            # the wing's skin, inside the hull
        if all(z < -5.7 for x, y, z in ring) and any(z > -5.81 for x, y, z in ring):
            continue                            # inside the nozzle, behind the light
        # The wing's inner side starts in the hull's side, not in its middle.
        ring = [(.78, math.copysign(abs(y) + (.78-x)*.2318, y), z) if r else (x, y, z) for r, (x, y, z) in zip(root, ring)]
        # The upper engine's housing ends at the wing's front, as the lower one does.
        if any(math.dist(p, (1.46, .39, -3.76)) < .02 for p in ring):
            for i, p in enumerate(ring):
                if p[2] < -3:
                    front = max(ring[i-1], ring[(i+1) % len(ring)], key=lambda q: q[2])
                    ring[i] = mix(front, p, (front[2]+2.12)/(front[2]-p[2]))
        out.append((ring, source))
    return out


def cut(faces, longest):
    """Halve edges that are too long, in all faces that have them: across a face of four
    corners to the opposite edge, which is then halved as well, or to a triangle's corner."""
    name = lambda a, b: (min(a, b), max(a, b))
    while True:
        edges = {name(f[i-1], f[i]) for f, _ in faces for i in range(len(f))}
        long = max(edges, key=lambda e: (math.dist(*e), e))
        if math.dist(*long) <= longest:
            return faces
        halved, todo = set(), [long]
        while todo:
            e = todo.pop()
            if e not in halved:
                halved.add(e)
                for f, _ in faces:
                    if len(f) == 4:
                        for i in range(4):
                            if name(f[i-1], f[i]) == e:
                                todo.append(name(f[i-3], f[i-2]))
        out, middle = [], lambda a, b: tuple(round((p+q)/2, 5) for p, q in zip(*name(a, b)))
        for f, source in faces:
            here = [i for i in range(len(f)) if name(f[i-1], f[i]) in halved]
            if not here:
                out.append((f, source))
            elif len(f) == 4:
                i = here[0]
                a, b, c, d = f[i-1], f[i], f[i-3], f[i-2]
                p, q = middle(a, b), middle(c, d)
                if len(here) == 2:
                    out += [([a, p, q, d], source), ([p, b, c, q], source)]
                else:
                    r, s = middle(b, c), middle(d, a)
                    m = middle(p, q)
                    out += [(g, source) for g in ([a, p, m, s], [p, b, r, m], [m, r, c, q], [s, m, q, d])]
            else:
                parts = [f]
                while parts:
                    f = parts.pop()
                    i = next((i for i in range(3) if name(f[i-1], f[i]) in halved), None)
                    if i is None:
                        out.append((f, source))
                    else:
                        a, b, c = f[i-1], f[i], f[i-2]
                        p = middle(a, b)
                        parts += [[a, p, c], [p, b, c]]
        faces = out


def mesh():
    """vertices and panels (corners, normal, tile, mirrored). A tile is (corner places, triangles) or
    None for the engines' light."""
    triangles = read_obj(WHERE + ".obj")
    half = triangles[:len(triangles)//2]
    # The smallest ball around it, with its middle on the ship's axis.
    points = [p for t, _ in triangles for p in t] + [(x, y+r*NOZZLE, z) for x, y, z in ENGINES for r in (-1, 1)]
    reach = lambda z: max(math.hypot(x, y, c-z) for x, y, c in points)
    middle = min((k/100 for k in range(-200, 200)), key=reach)
    scale = 249 / reach(middle)
    vertices, panels, known = [], [], {}

    def add(corners, tile, mirrored):
        v = []
        for x, y, z in corners:                 # x left, y up, z ahead -> starboard, aft, down
            key = round(-x*scale, 3)+0., round((middle-z)*scale, 3)+0., round(-y*scale, 3)+0.
            if key not in known:
                known[key] = len(vertices)
                vertices.append(spaceship.view(*key))
            v.append(known[key])
        a, b, c, d = (vertices[k] for k in v)
        panels.append((v, unit(cross(sub(d, b), sub(c, a))), tile, mirrored))

    for ring, source in cut(trim(faces_of(half)), LONGEST/scale):
        if len(ring) == 3:                      # the longest side joins the first and third corner
            k = max(range(3), key=lambda i: math.dist(ring[i-1], ring[i]))
            ring = [ring[k], ring[k-2], ring[k-1]]
        elif size_of(ring)[0] < size_of(ring)[1]:       # lying tiles pack better
            ring = ring[1:] + ring[:1]
        tile = ring, [half[n] for n in source]
        for mirrored in (False, True):
            r = [(-x, y, z) for x, y, z in ring] if mirrored else ring
            if len(r) == 3:
                r = [r[2], r[1], r[0], r[2]] if mirrored else r + r[:1]
            elif mirrored:
                r = [r[1], r[0], r[3], r[2]]
            add(r, tile, mirrored)
    for x, y, z in ENGINES:
        rim = [(x + NOZZLE*math.cos(math.tau*k/SIDES), y + NOZZLE*math.sin(math.tau*k/SIDES), z) for k in range(SIDES)]
        for k in range(SIDES):
            add([rim[k], (x, y, z), rim[k-1], rim[k]], None, False)
    assert max(math.hypot(*v) for v in vertices) < 250
    return vertices, panels


def size_of(ring):
    """Length and height of a tile in metres, with the area of the face or of two triangles."""
    a, b, c, d = ring if len(ring) == 4 else (*ring, mix(ring[1], mix(ring[0], ring[2], .5), 2))
    wide, high = math.dist(b, c) + math.dist(a, d), math.dist(a, b) + math.dist(c, d)
    area = math.hypot(*cross(sub(c, a), sub(d, b)))/2
    return math.sqrt(area*wide/high), math.sqrt(area*high/wide)


def texels(tile, wide, high, width, rows):
    """The page's colours for a tile, its first row at the first and last corner's end."""
    ring, source = tile
    shapes = []
    for (a, b, c), page in source:
        e, f = sub(b, a), sub(c, a)
        n = cross(e, f)
        shapes.append((a, e, f, n, dot(n, n), page))
    out = []
    for j in range(high):
        for i in range(wide):
            total = [0, 0, 0]
            for k in range(SAMPLES*SAMPLES):
                p, q = (i + (k % SAMPLES + .5)/SAMPLES)/wide, 1 - (j + (k//SAMPLES + .5)/SAMPLES)/high
                if len(ring) == 4:
                    at = mix(mix(ring[1], ring[2], p), mix(ring[0], ring[3], p), q)
                else:
                    if p+q > 1:                 # the mirror image's half
                        p, q = 1-q, 1-p
                    at = [b + p*(c-b) + q*(a-b) for a, b, c in zip(*ring)]
                best = None
                for a, e, f, n, square, page in shapes:
                    d = sub(at, a)
                    u, v = dot(cross(d, f), n)/square, dot(cross(e, d), n)/square
                    inside = min(u, v, 1-u-v)
                    if best is None or inside > best[0]:
                        best = inside, u, v, page
                _, u, v, page = best
                x, y = (min(width-1, max(0, int(s*width))) for s in
                        (page[0][c]*(1-u-v) + page[1][c]*u + page[2][c]*v for c in (0, 1)))
                for c in range(3):
                    total[c] += rows[width-1-y][3*x+c]
            out.append(tuple(max(0, min(255, (v/SAMPLES**2 - 100)*1.2 + 118)) for v in total))     # as in the chase
    return out


def fit(sizes, side, count):
    """Places (sheet, column, row) of tiles on the sheets, or None: in shelves of falling
    height, each tile on the first one that has room, and small ones on top of each other."""
    spots, shelves, full = [None]*len(sizes), [], [0]*count
    for n in sorted(range(len(sizes)), key=lambda n: (-sizes[n][1], -sizes[n][0])):
        wide, high = sizes[n]
        for shelf in shelves:
            sheet, y, tall, x, stack = shelf
            # On a narrower tile's top is no room, so stacks have one width.
            if stack and stack[1] >= wide and stack[2] + high <= tall:
                spots[n] = sheet, stack[0], y+stack[2]
                stack[2] += high
                break
            if x + wide <= side:
                spots[n] = sheet, x, y
                shelf[3:] = x+wide, [x, wide, high]
                break
        else:
            sheet = next((s for s in range(count) if full[s] + high <= side), None)
            if sheet is None:
                return None
            spots[n] = sheet, 0, full[sheet]
            shelves.append([sheet, full[sheet], high, wide, [0, wide, high]])
            full[sheet] += high
    return spots


paint = []                      # pack() sets the page's colours, darkest first


def quantize(pixels, count):
    """Colours by k-means, started with what is farthest from the others."""
    many = {}
    for p in pixels:
        q = tuple(int(v) >> 2 << 2 for v in p)
        many[q] = many.get(q, 0) + 1
    points = sorted(many.items())
    apart = lambda a, b: sum((p-q)**2 for p, q in zip(a, b))
    colours = [max(points, key=lambda t: t[1])[0]]
    while len(colours) < count:
        colours.append(max(points, key=lambda t: t[1]**.5 * min(apart(t[0], c) for c in colours))[0])
    for _ in range(12):
        sums = [[0]*4 for _ in colours]
        for p, n in points:
            s = sums[min(range(count), key=lambda i: apart(p, colours[i]))]
            for c in range(3):
                s[c] += n*p[c]
            s[3] += n
        colours = [tuple(v/s[3] for v in s[:3]) if s[3] else c for s, c in zip(sums, colours)]
    colours.sort(key=sum)
    near = {p: min(range(count), key=lambda i: apart(p, colours[i])) for p in many}
    return colours, [near[tuple(int(v) >> 2 << 2 for v in p)] for p in pixels]


def pack(panels, side, count):
    """As spaceship.pack(): the sheets, and panels with sheet, column, row, width and height of
    the tile, whether it is turned round in U and in V, and whether it is a triangle's."""
    tiles = {id(p[2]): p[2] for p in panels if p[2]}
    glow = 12
    low, high = 1., 60.                         # texels per metre, as many as fit
    for _ in range(24):
        density = (low+high)/2
        sizes = [(glow, glow)] + [tuple(max(SMALLEST, min(side, round(density*m))) for m in size_of(t[0])) for t in tiles.values()]
        spots = fit(sizes, side, count)
        if spots:
            low, best = density, (sizes, spots)
        else:
            high = density
    sizes, spots = best
    width, rows = read_png(WHERE + ".png")
    pictures = [texels(t, *size, width, rows) for t, size in zip(tiles.values(), sizes[1:])]
    paint[:], numbers = quantize([p for picture in pictures for p in picture], PAINT)
    sheets = [[0]*(side*side) for _ in range(count)]
    # The engine's light: its middle at the corner between a triangle's equal sides.
    disc = [CORE if d < .5 else GLOW if d < .85 else RIM for j in range(glow) for i in range(glow)
            for d in [1 - abs(i-j)/glow]]
    at = 0
    for n, ((wide, high), (sheet, x, y)) in enumerate(zip(sizes, spots)):
        picture = numbers[at:at+wide*high] if n else disc
        at += wide*high if n else 0
        for j in range(high):                   # the sheet's rows run from the second corner to the first
            sheets[sheet][(y+high-1-j)*side + x:(y+high-1-j)*side + x+wide] = picture[j*wide:(j+1)*wide]
    where = dict(zip([id(None)] + list(tiles), zip(spots, sizes)))
    out = []
    for v, normal, tile, mirrored in panels:
        (sheet, x, y), (wide, high) = where[id(tile)]
        triangle = tile is None or len(tile[0]) == 3
        out.append((v, normal, sheet, x, y, wide, high, mirrored and triangle, mirrored, triangle))
    print("X-wing: %d vertices, %d faces, %d tiles, %.1f texels a metre" % (len({k for p in panels for k in p[0]}), len(panels), len(sizes), low))
    return sheets, out


def offsets(faces, views, wide, most):
    """What to add to the faces' depth, in the DSP's 1/1024, so that sorting by one depth each
    gets as few pixels wrong as possible. views: x in 1/512 and y in 1/4096 of a pixel, z in
    1/2^23, for each vertex; wide: the page's columns; most: how far an offset may go.

    Where faces lie behind each other, on every third row and as many columns, the nearest one
    has to come last. Then each face in turn takes the offset with the fewest wrong pixels,
    counting what the others have now, until nothing gets better.
    """
    across, down = 512*3*wide/256, 4096*3
    clash = [{} for _ in faces]                 # with another face: what the offset has to beat
    keys = []
    for k, corners in enumerate(views):
        points = [(x/across, y/down, 1/z) for x, y, z in corners]
        cells = {}
        for n, v in enumerate(faces):
            a, b, c, d = (points[i] for i in v)
            if (c[0]-a[0])*(d[1]-b[1]) - (c[1]-a[1])*(d[0]-b[0]) <= 0:
                continue
            for a, b, c in ((a, b, c), (a, c, d)):
                size = (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
                if abs(size) < 1e-6:
                    continue
                right = ((b[2]-a[2])*(c[1]-a[1]) - (c[2]-a[2])*(b[1]-a[1]))/size
                below = ((c[2]-a[2])*(b[0]-a[0]) - (b[2]-a[2])*(c[0]-a[0]))/size
                for y in range(math.ceil(min(a[1], b[1], c[1])), math.ceil(max(a[1], b[1], c[1]))):
                    ends = [p[0] + (y-p[1])*(q[0]-p[0])/(q[1]-p[1]) for p, q in ((a, b), (b, c), (c, a)) if (p[1] < y) != (q[1] < y)]
                    for x in range(math.ceil(min(ends)), math.ceil(max(ends))) if ends else ():
                        cells.setdefault((x, y), []).append((a[2] + right*(x-a[0]) + below*(y-a[1]), n))
        keys.append([corners[v[0]][2] + corners[v[2]][2] >> 14 for v in faces])
        for here in cells.values():
            near, first = max(here)
            for inverse, n in here:
                if n != first and inverse < near*(1-2e-4):      # else they meet here
                    clash[n][k, first, False] = clash[n].get((k, first, False), 0) + 1
                    clash[first][k, n, True] = clash[first].get((k, n, True), 0) + 1
    out, limits = [0]*len(faces), [most(v) for v in faces]
    todo = sorted((n for n in range(len(faces)) if clash[n]), key=lambda n: -sum(clash[n].values()))
    for _ in range(12):
        before = out[:]
        for n in todo:
            limit = limits[n]
            change = [0]*(2*limit+2)            # of the wrong pixels from one offset to the next
            for (k, other, nearer), count in clash[n].items():
                # Of two equal depths the DSP draws the later face first.
                at = keys[k][other] + out[other] - keys[k][n] + (n < other) + limit
                at = max(0, min(2*limit+1, at))
                change[0 if not nearer else at] += count
                if not nearer:
                    change[at] -= count
            wrong, best = 0, None
            for i in range(2*limit+1):
                wrong += change[i]
                if best is None or (wrong, abs(i-limit)) < best:
                    best, out[n] = (wrong, abs(i-limit)), i-limit
        if out == before:
            break
    return out


def colours(phase, level):
    light = max(0, (level-8)/23)**1.15          # as in the chase
    pulse = .5 + .5*math.cos(math.tau*phase/8)
    lit = [[v*(a+b*light) for v, a, b in zip(c, (.19, .215, .29), (1.22, 1.12, .98))] for c in paint]
    return lit + [(190+30*pulse, 40+20*pulse, 60+20*pulse), (255, 110+50*pulse, 110+40*pulse), (255, 225+30*pulse, 215+30*pulse)]
