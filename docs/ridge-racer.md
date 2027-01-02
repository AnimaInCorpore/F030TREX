# Ridge Racer (PlayStation Picks): what is on the disc, and how to record it

Analysis of 2026-12-26. The drive that the demo shows by itself has been built since: [OPTIMIZATION.md 1.5c](../OPTIMIZATION.md#15c-ridge-racers-self-running-drive-2026-12-26).
Source: `RIDGE.EXE` of PlayStation Picks (SCUS-94952, 1995), run with `tools/ps1ref`. Neither the disc nor anything taken from it is part
of this repository.

## What the demo does

After the title it drives by itself: replay cameras along the course and beside the cars, several rivals, sky, sea, city, tunnel, palms;
then a table of best times, a second drive, the title again: 39.1 s, 7.5 s and 50.0 s, about 105 s with the title. The next round shows the
same drive again (31 pairs of pictures: at most 0.6 % of the pixels differ).
With Start one can drive (not tried). It shows a picture every two blanks (30 a second, NTSC) at 320x240. The title runs at 60.

## The files

All little-endian. Checked by drawing the whole course from above and by the shape of every surface (the four corners of each lie in one
piece), not yet by rendering it.

| File | Contents |
|---|---|
| `IDX.HED` | 32 x 32 words: number of the map cell there, or -1. 258 cells are used |
| `MAP.RRM` | long 258; per cell four words, the first three counts of surfaces; then 6,737 surfaces of 40 bytes: four corners x, y, z, then U V, palette, U V, page, U V, word, U V, word |
| `OBJ.RRO` | long 319; per object eight words, the first six counts per kind; then 7,608 surfaces, by kind 64, 60, 32, 64, 76 and 44 bytes. The fourth kind (3,924) has four normals too |
| `TEX0` to `TEX4.TMS` | 1.16 MB of textures, 4 bits a texel, for 19 pages of 256x256 |
| `RR.VH`, `RR.VB` | sounds, 0.5 MB |
| `BGM07.DA` | the music, an audio track of 120 s (the disc's ninth); it starts with the first drive and plays to the end of the second |

A cell is 8,192 units wide: world x = x - 8192 * column, z = z + 8192 * row. The course fills 227,000 x 155,000 units. The sizes of the kinds
in `OBJ.RRO` are the only ones of 17 that fit the file's length and give plausible surfaces everywhere; the code that reads them was not taken apart.

## The load of a picture

Every drawing command of 89 pictures of the drive, every 25th, drawn again at 256x240 so that each pixel is drawn once, near to far
(as the DSP does):

| | Mean | Most |
|---|---:|---:|
| Surfaces the original sends, almost all with four corners | 858 | |
| Triangles that makes | 1,716 | |
| Triangles that show | 893 | 1,765 |
| Runs of pixels | 5,820 | 12,985 |
| Pixels | 61,440, all from surfaces or sky | |

The original draws every pixel 2.7 times. About 12 % of a picture is sky, 43 % at most, which could be a backdrop. There is little light to
compute: the map's surfaces have no normals, and of the objects' only the fourth kind does. For comparison: `keep` shows 227 triangles a picture, `church` 338.

The textures in video memory do not stay: while the course goes by, the program exchanges a region of 384x256 words row by row. Small parts
repeat over large surfaces through the GPU's texture window (command E2).

## Speed: the estimate and what came of it

Before the port the cost models of `keep` and `keep_lit` (1.6) gave 182 ms a picture with texels through a palette (4 MiB) and 138 ms with texels as
screen words (14 MiB). The first Hatari run (`a305097b`) measured 122.5 ms with screen words and 134.7 ms with music. The 4 MiB version was never built.
For the current three-track version and a comparison using the same emulator build, see
[OPTIMIZATION.md 1.5c](../OPTIMIZATION.md#15c-ridge-racers-self-running-drive-2026-12-26).

## Recording a run

`tools/ps1ref` tells how to build `psx.exe`. The data track is the disc image's first one, with 2,352 bytes a sector; `RIDGE.EXE` is in its folder
`RIDGE`. `tracks=` has the first sector of each of the twelve tracks and the end:

```sh
mkdir run
psx.exe SCPH-5501.BIN RIDGE.EXE run 4420 cd=track01.bin tracks=0,125216,139694,164212,169102,174128,198437,202733,228033,237184,248056,260548,264377 from=1000 corners
```

That takes a minute and writes 1.1 GB. The drives are the pictures 1289 to 2460 and 2915 to 4413. For the music, copy track 9 without its first
150 sectors (the pause before it) to `run/music.bin`. Then `make ... RIDGE_RUN=/path/to/run FILM=ridge film`; the first time it also works out
what shows (`shown240.bin`: remove it when `polygons.cpp` or the run changes).

## What is not there

- The title, the menu, the game's own sounds, and driving: the car's behaviour, collisions, rivals and the display would have to be read out
  of 264 KB of machine code. Much more work than the drive or the manta.
- The table of best times is one still picture.
