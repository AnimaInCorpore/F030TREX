# PS1 reference for the T-Rex demo

Runs the original `TREX.EXE` (Demo One, SCES-00048, 1995) and records what it
shows and plays. `OPTIMIZATION.md` section 1.5 says what the recordings are
used for. Neither the executable nor a BIOS is part of this repository.

| File | What it does |
|---|---|
| `psx.cpp`, `emu.h` | A small PlayStation runner for one executable: CPU, GPU, timers, DMA, pad |
| `gte.cpp`, `gte.h` | The geometry processor, from MAME (BSD-3-Clause) |
| `spu.c` | Turns the logged writes to the sound registers and memory into 44.1 kHz stereo |
| `cd_sound.py` | That with the disc's music on top, from audio tracks or from compressed sectors (XA), for the shows of `make_show_demo.py` |
| `make_music.py` | Turns that into `TREX/ps1/TREX.SND` |
| `polygons.cpp` | From a run with `corners`: which triangles show at 256 columns, in how many pixels and runs (called by `tools/make_ridge_demo.py`) |
| `show.cpp` | The same for the other games, with sprites, light and surfaces that mix (called by `tools/make_show_demo.py`) |

## Build

MSYS2 UCRT64 shell, in this directory:

```sh
g++ -O2 -std=c++17 -w -c gte.cpp -o gte.o
g++ -O2 -std=c++17 -w psx.cpp gte.o -static -o psx.exe
gcc -O2 -w spu.c -lm -o spu.exe
```

## Run

```sh
psx.exe BIOS TREX.EXE OUTDIR FRAMES [pad=frame:hex,...] [prims] [corners] [spu] [nopad] [from=frame]
        [cd=track01.bin tracks=lba,lba,...,end] [args=n,...] [seconds=n] [idle=n] [rows=n] [trace] [count]
        [calls=n:file [stop]] [poke=frame[-last]:address:word,...] [slow=frame:factor]
        [tree] [skip=n:step,function,...]
```

- `pad=` sets the pad word from a frame on, `nopad` leaves the port empty.
- `prims` also logs every drawing command. `spu` logs every sound register
  write instead of saving pictures.
- `corners` writes `corners.bin`: the nodes of the GPU's lists, for each corner the vertex and the matrix the geometry processor got for it, and
  every change of the video memory with the picture it belongs to; and `matrix.bin`, the matrices. A copy or a drawing outside of the pictures counts as a change of a texture.
  Where the pictures are is seen from what the display has shown last (`place`).
- `OUTDIR` has to exist. It gets `frames.bin` (15-bit words, 640x240; the very
  first picture is still 256x240), `log.txt` with each picture's CPU cycle, and
  memory dumps.
- `from=` saves pictures and commands only from that frame on.
- `cd=` is the raw data track (2352-byte sectors) for programs that read files,
  `tracks=` each track's first sector and the end of the disc. Reading works,
  audio tracks play without sound; `cd.log` has all commands, and with `xa` each sector of compressed sound that would be heard. `MANTA.EXE` of the
  same disc needs neither, Ridge Racer on PlayStation Picks does
  ([what was found there](../../docs/ridge-racer.md)).
- `args=` are the numbers that a disc's menu gives a program ([Demo One's](../../docs/demo-one.md#what-the-discs-menus-tell-their-programs)). `seconds=` ends the run after so much of
  the machine's time (400), `rows=` is how many lines `frames.bin` has (240).
- `idle=n`: n blanks without a new picture count as one. `pad=` and `FRAMES` go by pictures, and a title or a loading screen that stands still would never end otherwise. The games of Version 7
  need 1 or 2.
- Films are decoded (MDEC, all four depths), and pictures with 24 bits a pixel are kept as they are shown.
- `trace` is for the translator ([ps1port](../../docs/ps1port.md)): `counts.bin`, how often each instruction ran; `facts.bin`, how its addresses were aligned and whether it reached
  the hardware or wrote over code; `jumps.txt`, where jumps through registers went and which BIOS functions were called. `count` writes only the first. Where a program puts other code into the place of what has run,
  `NNN.ram` keeps the memory before that and `NNN.run` the counts, facts and jumps up to there: a *stage*. `code.bin` has the last instruction that ran at each address, `recoded.txt` where there were several.
- `calls=n:file` logs the first n starts of the functions in FILE (address and mask of registers, hexadecimal) into `calls.bin`, `stop` ends the run after them.
- `poke=` writes a word into memory at every picture from that one on, or up to the last one that is given.
- `slow=` makes the processor so many times slower from that picture on, except in interrupts: how a program behaves on a slow machine.
- `tree` writes `tree.txt`: where in the program each list of polygons and each change of the picture comes from, all calls of the first three pictures, and then every function
  below its callers with the instructions, the geometry and the calls of a picture (from `from=` on). It shows what a game spends on drawing.
- `skip=` is the test whether functions only draw: from the picture `from=` on they return at once, with 0, in all but every nth start of the function STEP (hexadecimal). If the pictures
  of the full steps stay the same as without it, nothing else depended on them ([what that is for](../../docs/ps1port.md#steps-without-a-picture)).
- The BIOS used was `SCPH-5501.BIN`, the executable's sha256 starts `267f3d39`.

## Music

The capture has to cover the first 6 s plus a whole 175 s lap. The demo quits
after 100 s without input, so touch a button now and then:

```sh
psx.exe SCPH-5501.BIN TREX.EXE capture 20000 "pad=1500:0800,1506:0000,3000:0800,3006:0000,4500:0800,4506:0000" spu
spu.exe capture/spu.log capture/spu.bin capture/full.raw 0 205
python make_music.py capture ../../TREX/ps1/TREX.SND
```

`make PS1_CAPTURE=<dir> trex_ps1_music` runs the last step.
