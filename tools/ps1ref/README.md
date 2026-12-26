# PS1 reference for the T-Rex demo

Runs the original `TREX.EXE` (Demo One, SCES-00048, 1995) and records what it
shows and plays. `OPTIMIZATION.md` section 1.5 says what the recordings are
used for. Neither the executable nor a BIOS is part of this repository.

| File | What it does |
|---|---|
| `psx.cpp`, `emu.h` | A small PlayStation runner for one executable: CPU, GPU, timers, DMA, pad |
| `gte.cpp`, `gte.h` | The geometry processor, from MAME (BSD-3-Clause) |
| `spu.c` | Turns the logged sound register writes into 44.1 kHz stereo |
| `make_music.py` | Turns that into `TREX/ps1/TREX.SND` |
| `polygons.cpp` | From a run with `corners`: which triangles show at 256 columns, in how many pixels and runs (called by `tools/make_ridge_demo.py`) |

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
        [cd=track01.bin tracks=lba,lba,...,end]
```

- `pad=` sets the pad word from a frame on, `nopad` leaves the port empty.
- `prims` also logs every drawing command. `spu` logs every sound register
  write instead of saving pictures.
- `corners` writes `corners.bin`: the nodes of the GPU's lists, for each corner the vertex and the matrix the geometry processor got for it, and
  every change of the video memory with the picture it belongs to; and `matrix.bin`, the matrices.
- `OUTDIR` has to exist. It gets `frames.bin` (15-bit words, 640x240; the very
  first picture is still 256x240), `log.txt` with each picture's CPU cycle, and
  memory dumps.
- `from=` saves pictures and commands only from that frame on.
- `cd=` is the raw data track (2352-byte sectors) for programs that read files,
  `tracks=` each track's first sector and the end of the disc. Reading works,
  audio tracks play without sound; `cd.log` has all commands. `MANTA.EXE` of the
  same disc needs neither, Ridge Racer on PlayStation Picks does
  ([what was found there](../../docs/ridge-racer.md)).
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
