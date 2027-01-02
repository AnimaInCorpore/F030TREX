#!/usr/bin/env python3
"""The picture before the asteroid film: the sign of a Falcon030's case.

Reads blender/intro/falcon030.png, 1280 x 180 plain RGB, which is not in the repository: the picture
is (c) 2014 zgodzinski.com.  It was made from the original, 1200 x 675, with
  ffmpeg -i falcon030.jpg -vf scale=1280:180:flags=area,format=rgb24 falcon030.png
Without that file the demo begins without a picture.

It takes the whole width of the screen and 180 of 240 rows; the metal goes on above and below.
Metal has one colour a row, so only the sign is made of pixels.  That is what makes it possible to
draw it at a new brightness often enough for a fade.
"""
from pathlib import Path

import xwing

WHERE = Path(__file__).resolve().parent.parent/"blender/intro/falcon030.png"
ROWS, HIGH = 240, 180
COLOURS = 96                        # of the sign
NOTICE = "@2014 ZGODZINSKI.COM"     # too small to read in the picture at this size
FONT = {"@": ".###. #...# #.#.# #...# .###.", "2": "### ..# ### #.. ###", "0": "### #.# #.# #.# ###", "1": ".# ## .# .# .#", "4": "#.# #.# ### ..# ..#",
        "Z": "### ..# .#. #.. ###", "G": "### #.. #.# #.# ###", "O": "### #.# #.# #.# ###", "D": "##. #.# #.# #.# ##.", "I": "# # # # #",
        "N": "#..# ##.# #.## #..# #..#", "S": "### #.. ### ..# ###", "K": "#.# #.# ##. #.# #.#", ".": ". . . . #", "C": "### #.. #.. #.. ###",
        "M": "#...# ##.## #.#.# #...# #...#", " ": ".. .. .. .. .."}


def fits(colour):
    """A colour in 1/2048, 1/1024 and 1/2048 of a step of the screen."""
    return tuple(round(max(0, min(255, c))/255*top) for c, top in zip(colour, (31*2048, 63*1024, 31*2048)))


def picture(width):
    """Rows of (colour, first column, numbers of the colours from there on), and the colours."""
    wide, lines = xwing.read_png(WHERE)
    assert (wide, len(lines)) == (1280, HIGH)
    some = wide//width
    image = [[tuple(sum(line[3*some*x+c:3*some*(x+1)+c:3])/some for c in range(3)) for x in range(width)] for line in lines]
    edge = width//24                    # beside the sign; on the right there is the notice in some rows
    metal = [tuple(sum(p[c] for p in row[:edge])/edge for c in range(3)) for row in image]
    spans = []
    for row, base in zip(image, metal):
        other = [x for x, p in enumerate(row) if max(abs(a-b) for a, b in zip(p, base)) > 7]
        spans.append((other[0] & ~1, (other[-1]+2) & ~1) if len(other) > width//4 else None)
    colours, numbers = xwing.quantize([p for row, s in zip(image, spans) if s for p in row[s[0]:s[1]]], COLOURS)
    colours, out, at = [fits(c) for c in colours], [], 0
    slope = lambda a, b: [(p-q)/8 for p, q in zip(a, b)]
    over, under, more = slope(metal[0], metal[8]), slope(metal[-1], metal[-9]), (ROWS-HIGH)//2
    for y in range(-more, HIGH+more):
        if 0 <= y < HIGH:
            base, span = metal[y], spans[y]
        else:                               # it goes on as it ends
            last, turn, far = (metal[0], over, -y) if y < 0 else (metal[-1], under, y-HIGH+1)
            base, span = [c + t*far for c, t in zip(last, turn)], None
        if span:
            count = span[1]-span[0]
            out.append((fits(base), span[0], numbers[at:at+count]))
            at += count
        else:
            out.append((fits(base), 0, []))
    # The notice, at the lower right as in the original
    dots = [" ".join(FONT[c].split()[r].ljust(1) for c in NOTICE) for r in range(5)]
    size = 2 if width > 256 else 1
    colours.append(fits([c+62 for c in metal[-1]]))
    ink = len(colours)-1
    for r, line in enumerate(dots):
        y = ROWS-14+r
        colours.append(out[y][0])
        row = [ink if c == "#" else len(colours)-1 for c in line for _ in range(size)]
        row += [len(colours)-1]*(len(row) & 1)
        out[y] = out[y][0], width-8*size-len(row) & ~1, row
    assert len(colours) <= 128
    return out, colours


def shown(rows, colours, width, level=256):
    """What asteroids.s makes of it: RGB565."""
    out = []
    for y, (base, first, numbers) in enumerate(rows):
        line = [base]*width
        line[first:first+len(numbers)] = [colours[n] for n in numbers]
        for x, c in enumerate(line):
            t = 2*((0, 2), (3, 1))[y & 1][x & 1] + 1
            r, g, b = (v*level >> 8 for v in c)
            out.append((r + t*256 & 0xf800) | (g + t*128 & 0xfc00) >> 5 | b + t*256 >> 11)
    return out
