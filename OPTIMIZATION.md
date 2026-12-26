# Falcon030 T-Rex 3D Pipeline Optimization

This document records the current state of the PS1-style T-Rex renderer and
the optimization options discussed for the Atari Falcon030 M68030/DSP56001
implementation.

It covers:

- the current software rasterizer and its measured cost,
- the work already assigned to the DSP,
- the flat-shading path and why it is free in the pixel loop,
- operations that are good or poor DSP candidates,
- the Falcon SSI/crossbar/DMA data paths,
- a proposed streaming architecture, and
- the recommended implementation order.

## 1. Current architecture

**The release is a separate program since 2026-12-23:**
[1.5](#15-the-ps1-demo-itself-the-release-since-2026-12-23). What follows describes
the older renderer, which the trails and walkers still use.

The current target is a Falcon030 renderer for the extracted T-Rex mesh. The
Falcon has a 16 MHz M68030 and a 32 MHz Motorola DSP56001. The DSP has 32K
24-bit words of local zero-wait-state RAM, equivalent to 96 KiB.

The current implementation is a PS1-inspired software pipeline:

```text
T-Rex O3D/TMD/TIM data + extracted TANM v2 choreography
        |
        v
M68030 model/texture setup, choreography lookup, XYZ16 stream expansion,
       preshaded CLUT banks
        |
        v
DSP56001: build exact morph pose, transform, project, then cull and
          light every survivor ahead of the chunks (2.4k, inside the
          host's rasterization window); send one depth key per survivor
        |
        v
M68030: sort the keys with the Ordering Table rule and list the
        survivors far to near (4.1f)
        |
        v
DSP56001: build packed span-setup records for the listed triangles,
          in chunks, in that order, reading the lighting table
        |
        v
M68030: unpack each chunk and draw it as it arrives -- software span
        |   rasterizer in PS1-style painter's order (DDA scanline
        |   spans, no Z-buffer, no per-pixel coverage test), fetching
        |   the next chunk whenever the DSP has it ready
        v
16-bit Falcon framebuffer -> Videl display
```

The Falcon Videl is only the display controller here. It is not being used as
a programmable triangle rasterizer or depth-buffer GPU. The `gpu_*` routines
in the current source are host-side shadow interfaces; the actual rasterizer
runs on the M68030.

The render target is 240x224 inside a 256x224 Falcon true-colour mode that the
front end programs into the Videl registers directly, on both monitor types
(section 6.6). Those 256 pixels are wide ones -- four Videl cycles each -- and
cover the same physical screen width the 320 square pixels of the previous
320x240 XBIOS mode did, so the change is a horizontal resampling of the same
picture rather than a smaller viewport. Vertically nothing was resampled: the
224 rendered lines are the 224 displayed lines, which is 24 lines more than
the 320x200 RGB/TV mode could show.

The projection therefore uses `focal_y = 933` -- the PS1's projection distance
of 1000 scaled to 224 of its 240 lines -- and `focal_x = 746`, the same 933
pre-squeezed by the 0.8 the render window shrank by. That is not an aspect
correction but the inverse of the display's own horizontal stretch, and it
leaves the on-screen geometry identical to the 300x224 version's. It does mean
the axis ratio can only be judged on screen: in buffer coordinates the model
is now 1.25x taller than wide, and a framebuffer dump has to be stretched to
300x224 before it is compared with anything. The PS1's own framebuffer figures
still cannot be carried across: it renders 640x240, where a pixel is half as
wide as tall, and that squeeze is undone by the display rather than by the
projection. Section 2 has the measured proportions for each choice.

The current implementation uses the Falcon DSP host port through XBIOS
`Dsp_BlkUnpacked`, except for the animation transactions, which poll the port
per word for the reason in section 2.1. Since 2026-11-18 the default
is the draw-order pipeline of sections 4.1f and 4.1g; the previous index-order
pipeline, in which the host links every packet into the Ordering Table before
it draws the first, is the `TREX_LEGACY_OT` build. The DSP program is in
[`TREX/dsp/trex_dsp.asm`](TREX/dsp/trex_dsp.asm), and the M68030 front end is
in [`TREX/m68030/trex_m68030.s`](TREX/m68030/trex_m68030.s).

### 1.5 The PS1 demo itself: the release since 2026-12-23

`TREX.TOS` is now a program of its own that reproduces the original demo:
same camera, motion, light, fog, depth order, controls, pacing and music, at
256x240 instead of 640x240. The rest of this document describes the older
renderer, which stays as `make trex_release_old` (`TREXOLD.TOS` and
`TREX.LOD`), as the diagnostic builds and as every trail and walker scene.

| Part | File |
|---|---|
| 68030 program | [`TREX/ps1/ps1_demo.s`](TREX/ps1/ps1_demo.s) |
| DSP program | [`TREX/ps1/ps1_dsp.asm`](TREX/ps1/ps1_dsp.asm) |
| Tables from the original executable | [`tools/make_ps1_demo.py`](tools/make_ps1_demo.py) |
| Reference pictures and music | [`tools/ps1ref/`](tools/ps1ref/README.md) |

**The reference** is the 1995 `TREX.EXE` of Demo One (SCES-00048, sha256
`267f3d39…`). The two disc images in `assets/` (PBPX-95008) are one 1998 disc
and hold no T-Rex program, only its icon and a help screen of a later version.
`psx.cpp` runs the executable on a real BIOS and writes each picture, each
sound register write and a log.

![Original above, Falcon below](docs/previews/trex-ps1-vs-falcon.png)

**Speed.** Hatari `862b3eb6…`, cycle-exact, 16 MHz, Videl contention, RGB, TOS
4.02, 4 MiB; steps 0 to 329, each shown ([raw figures](docs/performance/ps1-demo-front-to-back-2026-12-23.json)).
Emulator only, no physical Falcon.

| | ms/picture | FPS | Slowest | Motion | Upload | Clear | Music | Draw |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| With music | 93.9 | 10.65 | 149 | 0.6 | 9.6 | 6.5 | 7.5 | 69.6 |
| Without `TREX.SND` | 93.2 | 10.73 | 145 | 0.6 | 9.6 | 5.6 | - | 77.2 |
| First version, with music | 150.8 | 6.63 | 262 | 11.8 | 7.2 | 6.2 | in Motion | 109.7 |
| First version, without | 134.9 | 7.41 | 228 | 0.6 | 6.5 | 5.6 | - | 106.4 |

`Draw` includes waiting for the DSP; the 68030's own drawing takes 50.5 ms
(`PS1_SERIAL`, which draws only after the DSP has finished). The first version
also sorted on the 68030, 15.8 ms ([its figures](docs/performance/ps1-demo-2026-12-23.json)).
TOS 4.04 and 14 MiB give the same figure within 0.1 ms. In real time, with
music, the demo averages 10.9 pictures a second over its first 100 s (7.8
before). The original shows 25 to 50. The older release draws 354.3 ms a picture
(2.8f), but at another size, camera and emulator build, so the two are not an
A/B.

**What decides the picture** (from the executable, checked against its capture):

- **Motion.** 13 control channels pass through response curves: channels 0-3
  through the 16-tap one, 4-8 through the 24-tap one, 9 through the 12-tap one,
  10-12 through the 24-tap one. The matrix uses the angles from before the
  step's update, the translation is the one after it.
- **Rotation.** By the tilt, then by the turn. Third row, before the camera's
  scale of (-4098, 2048, -4098)/4096: -sin(turn)*cos(tilt), +sin(tilt),
  cos(turn)*cos(tilt). The lights turn with the same matrix. Until 2026-12-26 the
  sine of the tilt had the wrong sign there (see Validation).
- **Projection.** GTE arithmetic: H = 1000, 16.16 screen X and Y, the 640-pixel
  X scaled by 0.4 with 12 fractional bits kept. Back faces by NCLIP, order by
  the average depth in buckets of OTZ/4.
- **Light.** Three lights per corner, vectors (-576,2884,2884),
  (-724,1812,3624) and (795,-795,-3976) in 1/4096, plus ambient. 44 levels in
  4 tints replace the PS1's free RGB; 24.4 leave a texel as it is. The show needs
  30.7 of them and no direction more than 41.01, so nothing is clamped. Until
  2026-12-24 there were 32, and brighter spans took the next tint's black: seen
  only when tilting the view down by hand (see Validation).
- **Fog** to black, brightness = clamp(19531.25/Z - 0.25, 0, 1): DQA = -5000
  and DQB = 1.25 with H = 1000.
- **Pacing.** The original steps once a picture and takes one or two blanks for
  it. The Falcon steps by the clock and skips pictures, but shows only the
  original's own steps, none in between: step 273 is ready at 9.67 s, the
  original's comes at 9.56 s.
- **Input and end.** The choreography ignores every button but Select until step
  273; from then on the controls follow the pad. Checked in the original: with
  the D-pad's left held from picture 50 on, the first picture that differs is
  number 275 of 330. The Falcon version, with square held from step 100 on, shows the same
  pictures as without until then. Select leaves at any time, and so do 5,001
  blanks without input (100.5 s; the Falcon left at 100.49 s).
- **What the buttons do** (Hatari, each held for 2.9 s): the D-pad moves the
  T-Rex, square and circle turn it, triangle and cross tilt it. L2 opens the
  mouth (target 4), R2 bares the teeth (5), R1 turns the head away from the
  viewer (6), L1 towards the viewer (8). L1 with cross brings it nearer, R1 with triangle takes it
  farther away; both still do what each button does alone.

**Division of work.** The 68030 runs the motion, copies music, clears the page by
8-row bands and copies texels. The DSP morphs, transforms, culls, sorts by
depth, finds what is visible, lights it and sets up every span.

**Front to back.** The original paints from back to front and covers about half
of its pixels again. The DSP walks the same list the other way round and keeps
one bit per pixel that is still free (Y:mask, 240 x 11 words of 24 pixels). A
triangle is tested in three stages: is any pixel of its bounding box free, is
any pixel of its rows free, and which ones. Only a triangle that passes is lit,
and only free pixels are sent. Every pixel is drawn once, so the 68030 may draw
the triangles in any order. The 53 triangles with see-through texels are the
exception: they are clipped by what is in front of them but hide nothing. The
68030 puts them in `hole_list` and draws them last, from back to front. Of about
1,200 front faces a picture 670 are sent, 12,800 pixels in 4,030 spans.

**Order within a picture.** 2,048 buckets of OTZ/4, first bucket = the nearest
vertex. Each triangle has one link word, so the list cannot overflow. The nearest
bucket comes first and in a bucket the one added first, the exact reverse of
the original's drawing order.

**One picture ahead.** The DSP fills one of two 256 KB record buffers while the
68030 draws the other. When the DSP's last word is in the host port,
`picture_done` reads the bands and sends the next pose (looked at once per
triangle, `prepare`). The order on the host port is TARGETs, FRAME, PICTURE: the
DSP adds the morph to a vertex and transforms it as the pose arrives. Music is
copied after PICTURE, when the DSP has work. The playback position is read before
it, while the record channel is off, because both use the same registers.

**Even motion.** A picture shows one step, so it belongs on the screen at that
step's time plus a delay that is the same for all. `show_page` queues the page,
and `flip`, a routine in TOS's vertical blank list, changes to it at the first
blank after that time. Meanwhile the third page is drawn. The delay grows by the
lateness when a picture comes too late (at most 300 ms) and shrinks when 16
pictures in a row had more than 10 ms to spare. Measured with `PS1_TRACE` over
330 pictures with music, difference between the time and the motion from one
picture to the next, rms:

| | Page changed when ready | At the step's time | In the walk alone |
|---|---:|---:|---:|
| RGB, 50 Hz | 19.7 ms | 4.1 to 4.9 ms | 3.1 to 3.5 ms |
| VGA, 60 Hz | 19.7 ms | 7.6 to 7.7 ms | 6.1 to 7.0 ms |

What is left are blanks that do not match the original's and late pictures. The
picture rate stays the same (11.1 a second in both). Space (every step) shows
pictures at once, as before.

**Host port.** The first word is the command, all words are 24 bits:

| | Command | Answer |
|---|---|---|
| 0 | PING | $505331 |
| 1, 2 | LOADX, LOADY address, count, words | |
| 3 | FRAME 12 matrix words, 9 light words, 2 x 1,376 packed pose words | |
| 4 | TARGET weight*8, first vertex, count, 2 x count packed deltas; before FRAME | |
| 5 | PICTURE; the span stream over SSI | 60 words: first and last pixel << 12 per band |
| 6 | READX address, count | the words |

TARGET leaves its offsets in the vertex table, FRAME adds them and PICTURE sets
them to 0 again at its end. The host clears the table once at the start.

**Span stream** (SSI to DMA record, 16-bit units, the first one is padding):

- `code | x`, then one V:U unit a pixel. `code` = (12-n)*10 for 1 to 12 pixels;
  172 means a longer span with n in its own unit. The next span is on the next
  row.
- `138 | bank` changes tint and level (tint * 44 + level), `152 | y` sets the row, where rows were
  skipped or a row has another span.
- `168 | 0` starts a triangle: its number * 8, then `y<<8 | bank`; $FFFF for the
  number ends the picture. 32 more units flush the DMA FIFO.
- The codes are jump distances in the drawing loop. vasm would shorten the
  handlers' branches, so the table is raw words and `ds.b` size checks stop the
  build if a handler moves.
- Mean 20,100 units a picture (34,246 before). Longest seen in 780 random
  views: 74,457 of a buffer's 131,072.

**DSP transmit ring.** 512 words at X:$0600, a modulo buffer. The walker writes
through R3; a two-instruction interrupt at P:$10 and P:$12 sends through R7. TIE
(CRB bit 14) is switched off whenever fewer than 64 units are left. A triangle
books its units once (up to 356), and more than that 11 rows at a time.
Hidden triangles send nothing, so the loop over the triangles looks at the ring
as well: without that it ran dry.

**DSP memory.** The program ends at P:$079A, 15 words below the mask. The vertex,
culling and placement loops lie below P:$0200, on chip; those over rows and
pixels follow right behind.

| | X | Y |
|---|---|---|
| $00-$3F | constants, some per command (`overlay`) | the triangle in work |
| $40-$A1 | first half of the column masks | second half |
| $A2-$FE | left and right edges, visible bits | the same |
| $FF, $500 | reciprocals for gradients and rows | |
| $600 | ring | |
| $7AA | | mask; during the cull `heads` at $800 |
| $800 | one link per triangle | |
| $11FA | (links to $12A3, bands, UVs from $12E0) | triangles, 3 words each |
| $2A7C | vertices x, y, q, z | |
| $31E6 | | 3,610 normals, one word each |

A triangle is three words: each corner's vertex address and, above it, how far
its normal lies behind 0.65 x that address (normals are sorted by vertex); bit
23 of the third marks see-through texels.

**TOS's DSP loader** sits at P:$7EA9-$7F40, which is X:$3EA9-$3F40, under the
vertex table. `Dsp_ExecBoot` does not touch it, but once overwritten, the next
program's `Dsp_LoadProg` never returns. `dsp_start` reads the 152 words out
with READX and `dsp_stop` writes them back. Checked by starting this program
twice and then the old one.

**68030 memory.** Text 9,564, data 570,188, BSS 2,582,154 bytes, for 4 MB
machines. Three pages of 256x240 (16 spare rows each) and four band tables, two
256 KB record buffers, 528 KB of shaded CLUTs, 46 packed gait poses, 512 KB of
sound ring.

- **Pages:** one is on screen, one may wait for its time, one is drawn.
  `show_page` returns only when the page drawn next has left the screen.
- **Band tables:** each page keeps the extent of its picture until it is
  cleared. The DSP's answer goes to the spare table, which then changes places
  with the page's old one.
- **Record buffers:** the DMA owns `build_stream` from `record_start` to
  `read_bands`, the drawing loop owns `draw_stream`.

**Music.** The original plays a sequence through its sound chip; here it is a
recording of that (`TREX.SND`, 4.45 MB, 12,292 Hz mono, 6 s intro and a
175.0 s lap, read 16 KB at a time). Without the file the demo is silent.

- **Record and playback share mode and clock,** so playback runs at 49,170 Hz
  in 16-bit stereo and every sample becomes four frames.
- **The DSP's wire is clocked by the playback track count** ($FF8920, low
  bits). One track instead of four cut the wire to a quarter: 328.4 ms a
  picture. So the ring has 16-byte frames with music in the first track only,
  which costs 787 KB/s of DMA reads. Read in Hatari's `crossbar.c` and measured
  there; not checked on a Falcon.
- **Cost:** 7.5 ms of the 68030's time a picture, but only 0.7 ms on the picture
  rate, because it falls where the DSP is busy. Before that it cost 15.9 ms.
- **Checked:** a recording of the emulated Falcon correlates with the reference
  at 0.999 or better from the third second on. M stops and restarts it.

**What brought it here** (same 330 steps, without music unless noted):

| Step | ms/picture |
|---|---:|
| First complete version | 155.2 |
| Compact stream and transmit ring | 143.0 |
| 68030 data cache off while drawing | 132.8 |
| Next picture started early, loader kept, last ring check | 134.9 |
| Music | 150.8 |
| Front to back, sorted on the DSP, two record buffers | 110.5 (120.1 with music) |
| Transform on arrival, both halves in one pass, early box test, music after PICTURE | 93.2 (93.9 with music) |

Switching the 68030's data cache off for the drawing loop takes its own time
from 100.4 to 86.8 ms. The likely reason, not isolated: a texel read that
misses fills a longword, two accesses on the 16-bit bus instead of one, and
scattered texels rarely hit.

**What limits it now.** The DSP: 9.5 ms for the pose and 82.5 ms for the picture in
the test rig (cycle counts of an emulated 32 MHz DSP, mean of 330 steps, an
estimate for the Falcon). The 68030 needs about 66 ms, 74 with music. The DSP's
time goes to light and gradients 13 %, span rows 13 %, vertices 9 %, wide
triangles 8 %, coverage and visibility tests 11 %, culling and sorting 6 %, the
wait for the ring 4 % and its interrupts 4 %. Two ideas are left, neither built:
swapping code into on-chip memory (estimated 1.7 ms), and stepping U and V of
longer spans on the 68030 (estimated 3 ms, but its 16-bit steps would change
some texels).

**Validation.** Pictures of all 330 steps hash to `ed255b20…`, exactly as in the
first version (this one hashed with music, at 4 and 14 MiB).
Against the capture (averaged down to 256 columns) they differ by 5.36 of 255
rms on average, at most 10.23 at step 232, mostly the 32 light levels and edges.

- **Wrong depth in every tilted view, found and fixed on 2026-12-26.** One sign in
  `send_frame` was wrong, -sin(tilt) for +sin(tilt) in the third row. The matrix
  was then no rotation: from above or below, far parts lay over near ones (the
  gums over the skull, a leg over the body), had the wrong size and the wrong
  light. The opening never tilts, so its 330 pictures could not show it, and the
  random views were compared only with the first version, which had the fault too.
  Now the matrix equals the original's in every bit in 380 pictures, 102 of them
  tilted, and the light matrix in 99 of 99 tilted ones. The 330 pictures and
  their time (93.8 ms) are the same as before.
- **Against the original with keys held** (Hatari against `tools/ps1ref`, which
  gets the same keys two pictures earlier; its picture n-1 is step n), rms of 255:

  | 256 columns | Pictures | Before | Now | Most, now |
  |---|---:|---:|---:|---:|
  | Opening | 114 | 3.5 | 3.5 | 8.0 |
  | Keys, level | 180 | 4.0 | 3.9 | 8.9 |
  | Keys, tilted up to 11 degrees | 263 | 7.4 | 4.8 | 9.7 |
  | Keys, tilted more | 236 | 10.0 | 3.6 | 9.5 |

  Three random key plans of 1,800 steps (2,062 pictures with keys, nearly all
  tilted, many from close by) differ by 5.0 on average and 13.2 at most. In the
  worst ones the same parts lie in front as in the original; what is left is the
  grain of the texture.
- **Rig:** 66 steps and 420 random views, many from close by, compared
  with the first version by triangle, bank and texel: no pixel differs, none is
  drawn twice, no stream breaks, no band is too narrow.
- **Two faults found there:** a list of 1,660 survivors overflowed in a view
  with 1,661 (never in the show, only by steering); the links per triangle
  replace it. Corners between 1,023 and 1,024 were rejected, which the GTE does
  not do. The first version has that fault too, and the comparison views where it
  shows were repeated with the fault corrected in it.
- **These views had the wrong sign too.** Repeated with the right one in 360 other
  random views: no solid pixel is drawn twice, the longest stream has 74,457 of
  131,072 units, and in 120 more the highest light level is 31.
- **Light overflow, found and fixed on 2026-12-24.** The bank was `tint<<5 |
  level`, and a level of 32 or more became the next tint's level 0: black patches
  with straight upper edges under the jaw and on the neck in views from above. The
  show stops at level 30, so no picture test had met it. Now a tint has 44
  levels, bank = tint * 44 + level, 176 banks instead of 128 (144 KB more). In
  195 random views at both widths the highest level is 40. All 330 pictures of the
  show and both timings are as before.
- **Hatari:** RGB and VGA, 4 and 14 MiB, all keys, Esc and the idle exit. Started
  twice and then the old program, all three ran. The sound matches the first
  version's recording at 0.9998 or better in every second.

**Not the original yet:** 256 columns instead of 640 (but see 1.5a), no
dithering, 44 light levels in 4 tints instead of free colour, mono music, and a
fifth to two fifths of the pictures a second.

**Build and measure** (MSYS2 UCRT64 shell):

```sh
make trex_release                       # TREX/m68030/TREX.TOS and TREX.SND
make DOSBOX=/path/to/dosbox trex_ps1_dsp   # after a change to ps1_dsp.asm
make trex_ps1_bench                     # 330 steps, stage times in PS1STAT.RES
make PS1_DUMP=1 trex_ps1_bench          # the same, every picture in FRAMES.BIN
```

`PS1STAT.RES` holds six big-endian longs a picture (motion, upload, clear, music,
draw, rest) in 1/38,400 s. Benchmarks change pages at once; `PS1_TRACE` keeps the
real pacing and logs each picture's step and blank.

### 1.5a The PS1 demo with all its 640 columns (2026-12-24)

`make trex_release_hires` builds `TREXHI.TOS`, the program of 1.5 at the
original's own 640x240, for RGB monitors and TVs. In `TREXTOUR.TOS` the show
goes on as a camera tour, 120 s in all ([`tour.s`](TREX/ps1/tour.s), `-DSHOW`),
driven through the original's own control channels. Both come from the same two
sources: `HIRES` in `ps1_dsp.asm` means `SCREEN_W` 640 without `SCENE`
([`model640.inc`](TREX/ps1/model640.inc)), `-DHIRES` selects it in `ps1_demo.s`.

The drawing loop is in a file of its own, [`draw640.s`](TREX/ps1/draw640.s).

**Speed.** Hatari `a305097b`, cycle-exact, 16 MHz, Videl contention, RGB, TOS 4.02;
steps 0 to 329, each shown ([raw figures](docs/performance/ps1-demo-hires-steps-2026-12-24.json),
[of the version before](docs/performance/ps1-demo-hires-2026-12-24.json)).
Emulator only, no physical Falcon.

| | ms/picture | FPS | Slowest | Clear | Music | Draw |
|---|---:|---:|---:|---:|---:|---:|
| 640x240 | 142.4 | 7.02 | 259 | 0.1 | - | 132.0 |
| With music | 159.2 | 6.28 | 306 | 0.1 | 13.7 | 135.0 |
| Version before | 166.3 | 6.01 | 288 | 0.1 | - | 155.7 |
| Version before, with music | 182.6 | 5.48 | 348 | 0.1 | 17.2 | 154.7 |
| First version, without music | 174.4 | 5.73 | 345 | 16.9 | - | 147 |
| 256x240, with music | 93.8 | 10.66 | 148 | 6.5 | 6.7 | 70.3 |

4 and 14 MiB give the same figures. The program needs 3,624,202 bytes (3,885,826
before), so on a 4 MB Falcon there is little room for resident programs.

| Steps | Picture before | Now | DSP alone now | With music now |
|---|---:|---:|---:|---:|
| 0-59 | 68 | 60 | 58 | 60 |
| 60-109 | 106 | 89 | 87 | 89 |
| 110-144 | 172 | 137 | 131 | 154 |
| 145-169 | 262 | 231 | 190 | 266 |
| 170-209 | 267 | 241 | 193 | 278 |
| 210-244 | 237 | 191 | 188 | 214 |
| 245-329 | 163 | 142 | 133 | 162 |

(ms; "DSP alone" is the simulator rig at 68 clocks a unit, all 330 pictures.) From far away the
DSP sets the pace and music costs nothing. In the close-ups (145 to 209) it is the
68030, so music costs more than its average there: 35 to 37 ms a picture.
In real time, with music, a recording of `TREXTOUR.TOS` shows 656 pictures in 121 s, 5.42 a second
(563, 4.65 a second, before): its camera stays closer than the show's.

**What made it faster:**

- **The mask fits the model.** 240 rows of 27 words do not fit, so the first two versions
  went through the list three times, for 80 rows each. But the model rarely
  reaches over all columns. Now the mask has only the columns and rows that a vertex of this
  picture or of the page's last one lies in, and as many rows at a time as fit in Y:$800 to
  $11F8 (2,552 words; the depth buckets are there before). One pass is enough up to step 110
  and mostly up to 145, close up it takes two. A second pass is a second look at every
  triangle that reaches into it. A vertex the DSP rejects is put at the middle of the
  picture, so that it does not widen the outline.
- **Long runs in steps.** A run of more than 6 pixels (8 in pairs) is no longer sent texel by texel but as its
  start and length (four units), after the triangle's steps (three units, once). The 68030
  adds them up as the DSP did, bit for bit: `add.l` for U's fraction and V, `addx.b` for U.
  V's step may be negative, then its carry into U's fraction is taken off beforehand.
  A picture is 23,700 units on average instead of about 38,000 (111 pictures of both), at most 35,330.
- **A short way for rows within one word.** In wide triangles two of three rows lie in one word of the
  mask, and half of all are hidden. They no longer go through the loop over words, and U and V are only computed
  for a row of which something shows. 135.7 to 129.3 ms for the DSP alone.
- **Places instead of rows.** Rows and triangles start with (row * 640 + column) / 4 in one unit, which the
  68030 turns into an address with one `lea`. See-through triangles have a code of their
  own, so the table needs no flag, and only triangles, rows and fills look how far the DMA is.
- **Music:** two samples a turn and both channels in one register, 15.1 to 13.7 ms. The rest is
  the bus: each sample is written to eight words, as the ring has four tracks.

Measured on the way, without music: mask and stream 166.3 to 144.6 ms, the short way to
142.6. The 68030's loop alone, with the whole stream in memory, went from 155.0 to 144.6 ms
over eight pictures.

**What 640 columns cost.** A picture has 2.5 times the pixels, and in 640x240 at 50 Hz
the Videl also reads 2.5 times as much a line.

**What is different from 256 columns:**

- **Pixels in pairs.** Where neighbouring pixels of a large triangle are at most
  half a texel apart (|dU/dx| and |dV/dx|, no see-through texels), one texel, that of
  the pair's middle, serves both. `C_ODD` and `C_PAIR` are the entries of a second
  row of drawing code.
- **The DSP clears.** It knows the free pixels when it is through with a slice and
  sends those that the page's old picture had covered (`C_FILL`), so the page is not
  cleared before: 16.9 ms less. For this it keeps the outline of each page's last picture
  next to its bands (`KEPT`).
- **Codes count words**, half the jump distance, to have room for these kinds in
  one byte.
- **Program in X memory.** The new code does not fit below the mask. X:$2828 to
  $2A7B is P:$6828 to $6A7B, so it is loaded with the DSP program's own LOADX
  after the start (`DI_HIGH`). 2 words are free below $800 and 42 there.
- **PICTURE answers with one word** instead of 60: the host does not need the bands.

| Unit | Meaning (LOOP = 30) |
|---|---|
| 30 - 5n \| x | n = 1 to 6 pixels, a unit V<<8 \| U each |
| 166 - 6p \| x, 194 - 7p \| x | C_ODD: p = 1 to 3 pairs after one pixel; C_PAIR: p = 1 to 4 pairs; a unit each |
| 50 \| x | C_LONG: -2 * pixels, U's fraction << 8 \| U, V in Q8.8 |
| 236 \| x | C_LONG2, the same in pairs: -2 * pairs, + 1 if a pixel comes first, which is the next unit then |
| 139 \| u | C_STEP: steps for these, U's fraction << 8, V's in Q8.8 |
| 39 \| bank, 115 \| 0 | C_BANK; C_ROW: place |
| 104 \| bank, 203 \| bank | C_TRI, C_HOLES (may be see-through): number * 8, place |
| 207 \| x | C_FILL: place, pixels |
| 205 \| 0 | C_END |

A place is (row * 640 + column) / 4. A span's x counts from it, and the next span is a row further down.

**Validation.**

- **Rig, against the version before:** every pixel belongs to the same triangle and
  has the same light, and the fills are the same (111 pictures). 45,192 pixels in 202 of all 330 pictures show the texel
  next to the one before, never one further off: a triangle that a slice cuts goes the way for wide ones, which rounds its
  edge differently.
- **An error this comparison found:** after a row over several mask words (`wl_wide`) R6 came back from `Y:savr6`, but
  `wl_left` may have moved it since. 8,258 pixels in 15 pictures got wrong texels, too few to see at a glance. The first
  build with steps had it. All figures here are from the repaired one, which is as fast.
- **Rig, random views:** coverage against exact edges in 540, many from close by: at most a few pixels
  each at the edges, nothing left over from an old picture, no stream breaks, longest 42,699 units
  of 98,304. Six wire speeds give the same spans.
- **Hatari:** all 330 pictures against the rig: 316 are identical, 14 differ in 1
  to 16 pixels by one light level. The 256-column version does the same (13 of
  330), so it is the rig's rounding.
- **In one session** the program, the program again, the 256-column one and this one start and run, at 4 and 14 MiB.
- **The demo at 256 columns is untouched:** its DSP program and `TREX.TOS` are the same to the byte, and so are its 330
  pictures.
- **Tilted views were wrong here too** until 2026-12-26, in this version and in `TREXTOUR.TOS` (1.5, Validation). The
  same line repairs them; the 330 pictures are the same as before (`9104dd04…`). The random views above had the wrong sign.
  600 others with the right one: 38 pixels at the edges in the worst 60, nothing left over, longest 41,264 units.
- **Against the original with keys held,** at its own 640 columns: the opening differs by 2.1 rms of 255 (most 7.0), level views
  by 2.3 (6.2), views tilted up to 11 degrees by 2.8 (6.9), views tilted more by 2.1 (5.3). A random key plan with many
  close views (328 pictures) differs by 6.1 on average and 12.5 at most, again only in the texture's grain.

**The films use the same two ideas** since the same day, with other codes: 1.6, "How the pixels travel".

### 1.6 Films on the same renderer (2026-12-24)

`SCENE` turns the programs of 1.5 into a player: for prepared films, a loop of
pictures a fixed time apart, or (`LIVE`) for a scene that the 68030 makes up as it
goes. All of them but `frost`, `keep` and `church` use local game data, so programs and tables stay out of
the repository (`blender/films/`).

| `make FILM=... film` | Picture | Content |
|---|---|---|
| `hoth` | 256x176 | two AT-ATs in a snowstorm, two shots, 16 s |
| `hoth_hires` | 640x312, interlaced | the large walker alone, two shots, 16 s |
| `destroyer` | 640x256 | a Star Destroyer cruises past the second Death Star, three shots, 25 s |
| `chase` | 256x136 | TIE fighter behind an X-wing in an asteroid field, endless, never the same twice |
| `chase_hires` | 640x256, interlaced | the same view of the same model; needs 14 MiB |
| `frost` | 256x136 | Frostline: gliders attack two walking ice-drilling rigs, endless, never the same twice; all of it made in this repository |
| `keep` | 256x200 | Gloamkeep: a run through a castle's seven rooms, 24 s, every pixel from a polygon; a benchmark, made in this repository |
| `keep_lit` | 256x200 | the same with light and shadows painted into the textures; needs 14 MiB |
| `church` | 256x176 | Sunfall Minster: a slow flight through a church with coloured windows, 46 s, light by radiosity; needs 14 MiB, made in this repository |
| `church_hires` | 640x216, interlaced | the same church, a slower way of five minutes that also leads behind the pillars; needs 14 MiB |

| Part | File |
|---|---|
| Playing a film, 68030 side | [`TREX/ps1/scene.s`](TREX/ps1/scene.s), included by `ps1_demo.s` |
| Its drawing loop | [`TREX/ps1/draw_film.s`](TREX/ps1/draw_film.s), the same |
| The endless chase, 68030 side | [`TREX/ps1/chase.s`](TREX/ps1/chase.s), included by `scene.s` |
| Frostline, 68030 side | [`TREX/ps1/frost.s`](TREX/ps1/frost.s), the same |
| The chase's sound: mixer; what is heard when | [`TREX/ps1/sound.s`](TREX/ps1/sound.s), included by `scene.s`; [`TREX/ps1/chase_sound.s`](TREX/ps1/chase_sound.s), by `chase.s` |
| What both share: steps ahead, records for the DSP, random numbers, vectors, matrices | [`TREX/ps1/live.s`](TREX/ps1/live.s), `live_macros.s`, `live_seen.s`, `live_matrix.s` |
| Tables, limits, coverage | [`tools/make_scene_demo.py`](tools/make_scene_demo.py), a library |
| The films | [`tools/make_hoth_film.py`](tools/make_hoth_film.py), [`tools/make_destroyer_film.py`](tools/make_destroyer_film.py) |
| The chase: tables; the same model in Python; its sounds | [`tools/make_chase_film.py`](tools/make_chase_film.py), [`tools/chase_model.py`](tools/chase_model.py), [`tools/make_chase_sounds.py`](tools/make_chase_sounds.py) |
| Its cockpits: a still of each | [`tools/blender_film_cockpit.py`](tools/blender_film_cockpit.py) |
| Frostline: tables and landscape; the model; machines and their page | [`tools/make_frost_film.py`](tools/make_frost_film.py), [`tools/frost_model.py`](tools/frost_model.py), [`tools/frost_meshes.py`](tools/frost_meshes.py) |
| Gloamkeep: rooms, textures, light, route, tiles | [`tools/make_keep_film.py`](tools/make_keep_film.py) |
| Sunfall Minster: mesh, glass, flight, tiles, timing; its light | [`tools/make_church_film.py`](tools/make_church_film.py), [`tools/bake_light.py`](tools/bake_light.py) |
| Sizes for the DSP program | `model.inc`; the T-Rex's is [`TREX/ps1/model.inc`](TREX/ps1/model.inc) |

**Measured** in cycle-exact Hatari as a stock machine: 16 MHz, 4 MiB (`chase_hires`, `keep_lit`, `church`, `church_hires`: 14), RGB, Videl
contention ([raw figures](docs/performance/films-steps-2026-12-24.json),
[of the version before](docs/performance/films-2026-12-24.json); `chase`, `chase_hires` and `destroyer`
[with their present ships](docs/performance/films-ships-2026-12-25.json), all but `destroyer` and the churches
[with their present meshes](docs/performance/films-meshes-2026-12-25.json); `chase`
[with huge rocks, cockpits and sound](docs/performance/films-chase-2026-12-25.json); `chase`, `frost`, `keep`, `keep_lit` and `church`
[with the present pixel shape](docs/performance/films-pixel-shape-2026-12-25.json); `chase`
[with rocks that part the ships](docs/performance/films-chase-parting-2026-12-25.json), and
`chase_hires` [with those, the smooth flight and huge rocks](docs/performance/films-chase-hires-huge-2026-12-26.json)). No physical
Falcon. "Unpaced" shows every picture as soon as it is ready, "Before" was the span stream without steps, with the old ships;
"DSP alone" is the mean of all pictures in the simulator rig (`chase`, `chase_hires`, `frost`: of the
first 80 to 260 of two to twelve flights or battles each).

| | Triangles | Unpaced | Before | Slowest | Upload | Clear | Model | Draw | DSP alone | Shown |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hoth` | 1,151 a shot | 63.7 ms, 15.7 FPS | 67.9 | 86 | 11.6 | 9.6 | | 42.3 | 60.9 | 12.5 a second |
| `hoth_hires` | 821 a shot | 112.8 ms, 8.9 FPS | 113.8 | 248 | 7.7 | 33.9 | | 71.0 | 93.0 | 8.3 a second, 4 after a cut |
| `destroyer` | 945 | 91.0 ms, 11.0 FPS | 106.3 | 224 | 4.8 | 12.3 | | 73.8 | 75.2 | 8.3 a second, 4 to 5 after a cut |
| `chase` | 2,534 | 48.7 ms, 20.5 FPS | 40.1 | 165 | 7.7 | 7.9 | 12.7 | 19.9 | not measured again | 16.3 a second |
| `frost` | 2,151 | 53.2 ms, 18.8 FPS | 52.0 | 119 | 9.7 | 6.8 | 17.2 | 19.2 | 36.3 and 49.9 | 12.5 a second |
| `chase_hires` | 2,384 | 88.6 ms, 11.3 FPS | 81.7 | 299 | 7.0 | 26.8 | 9.9 | 44.0 | 51.1 to 74.3 | 9.5 a second |
| `keep` | 764 to 1,675 a room, about 227 drawn | 140.0 ms, 7.1 FPS | 150.2 | 184 | 7.9 | 1.4 | | 130.5 | 75 | 6.8 a second |
| `keep_lit` | 774 to 1,673 a room, about 224 drawn | 101.3 ms, 9.9 FPS | 146.0 | 144 | 7.6 | 1.3 | | 92.2 | 75 | 9.4 a second |
| `church` | 143 to 939 a stretch, about 338 drawn | 105.3 ms, 9.5 FPS | 142.2 | 161 | 6.4 | 2.4 | | 96.4 | 92 | 9.0 a second |
| `church_hires` | 124 to 1,209 a stretch, 361 drawn | 258.1 ms, 3.9 FPS | 353.6 | 305 | 8.4 | 2.1 | | 247.4 | 188.9 | 3.76 a second |

The revised meshes (below) against the ones before, in the same pictures and by the same program, with the lens of that time: `hoth` 63.7 against
66.1 ms, `hoth_hires` 112.8 against 111.1, `frost` 54.2 against 53.0 (300 pictures each of battles 3 and 8), `keep` 140.8
against 140.6, `keep_lit` 101.8 against 101.9. The chases fly other ways now, past larger rocks: `chase` took 39.3 ms over 2,400
pictures of eight flights (38.0 before, over 5,400 of 14); the version after that, with huge rocks, sound, and cockpits before a
turning sky, 49.4, and with the present lens 49.8, each over 2,400 pictures of eight flights (2, 5, 7, 11, 129, 210, 350, 437). Of the same
flights 7,200 pictures took 50.0 ms, and 48.7 since rocks part the ships (the row above). `chase_hires` took 86.0 over 1,500 of five (79.2 before, over 3,000 of
five), and over 7,200 of the same eight flights 85.0 without and 80.2 with the rocks that part the ships, 82.6 with the smooth flight and 88.6 with huge rocks too (the row above).

The older renderer takes 322 ms for the lone walker and 448 ms for both at 640x400
(2.8h). That is not an A/B: its picture is larger and lit at run time. The slowest
pictures are those after a cut, when each of the three pages gets a whole new
backdrop. The T-Rex program did not change by a byte.

**How far the Videl's share can be trusted** (2026-12-25). f030probe measured on a Falcon030 what the display takes from the
68030 at 80 to 640 bytes a line, and Hatari's 25 cycles per 17 longs are fitted to that. The films at 256 columns fetch 512
bytes a line, within that range. Those at 640 columns fetch 1,280, twice the most that was measured: the probe leaves this mode out,
because it leaves the 68030 almost no bus. So their figures are extrapolated. The same programs with other costs:

| Milliseconds a picture | No contention | 19 cycles | 25, as fitted | 35 | 45 |
|---|---:|---:|---:|---:|---:|
| `hoth` | 63.5 | | 63.7 | 63.9 | |
| `chase`, 300 pictures of flight 1 | 33.5 | | 33.8 | 34.0 | |
| `hoth_hires` | 101.7 | 107.1 | 113.0 | 122.1 | 124.8 |
| `chase_hires`, 300 pictures of flight 1 | 75.6 | 79.8 | 82.2 | 87.2 | 88.6 |

At 640 columns 17 longs last 33 cycles on the screen. If a refill took longer, the Videl would run dry, and Hatari then keeps
the bus busy for the whole visible line; so the last two columns are about the most this model can charge, 8 to 10 % above the figures
in use. All of this is Hatari. No film has been timed on a Falcon030.

**The shape of a pixel at 256 columns** is 1.17 rows wide on RGB/TV: 256 pixels at 25.175 MHz / 4 fill 40.7 of about 52 us (section 6.6; from the registers,
not measured on a screen). All films are made for that. `chase`, `frost`, `keep` and `church` took it as 1.25 ("256 wide = 320 square") until 2026-12-25 and
looked 6 % too narrow. Now a unit is 192 columns to 225 rows in the first two (`LENS`; their pictures show 7 % more above and below) and 205 to 240 in the
others (`FX`; 6 % less at the sides, since more above and below would make `keep_lit` 13.9 MB, and one of 13.6 did not start on 14 MiB; now it has 12.2). The cockpits' stills have 1024x464 pixels, not 436. Programs did not
change, only tables. `hoth` had 1.18 from the start, and those at 640 columns their own right shape, 0.92 (`chase_hires`: tables the same to the byte).

- **A cross-check:** Snow Bros of F030Arcade sets the same registers for the arcade's 256x224 pixels. On the arcade's upright 4:3 screen (MAME: `ROT0`) a pixel is
  4/3 x 224/256 = 1.167 rows wide, on the Falcon 1.173: 0.6 % apart.
- **The T-Rex keeps 1.25 on purpose.** The original scales Y by 2048 and X and Z by 4098: it was made for 640x240 filling a 4:3 screen, a pixel 0.5 rows wide, which is 1.25 for 2.5 of them.
  By their clocks a PAL PlayStation shows 0.555 (11 % too wide), an NTSC one 0.453 (9 % too narrow), `TREX.TOS` 1.173 / 2.5 = 0.469 (6 % too narrow) and `TREXHI.TOS` 0.462 (8 %). So the
  Falcon is nearer to what was meant than the original on either console, and a correction would cost columns or rows.
- **VGA** (not tried on a screen): 256 pixels at 32 MHz / 2 fill 16.0 of 25.4 us with 240 doubled rows, 0.79 rows wide, so everything looks a third too narrow. And the table (`$FC, $A9, $25, $2F3, $A8, $C0`)
  opens a window of 384 pixels, for which `$8210` fetches only 256 words. The arcade ports with 384 columns use it as it is meant. A real Falcon probably fills the other 128 columns with repeated pixels
  (F030Arcade, DEBUGGING.md: Snow Bros had that on RGB with a window of the same width); Hatari shows none. On RGB window and fetch are equal, 256 and 640.
- Hatari's window shows square pixels (`--pixel-aspect 1.17` corrects that); the videos are scaled to 1.17.

**Checked with the new shape** (Hatari against the model or the simulator rig, pixel by pixel, none different): 400 pictures of eight flights of `chase` (204 from the seats), 120 of
two battles of `frost`, all 162 of `keep`, 221 of `keep_lit` and 412 of `church`. Sound: 990 records each of flights 129 and 350. In the model: 14.8 hours with no corner of a ship inside a rock
(least gap 0.8 m), another 14.3 with banks up to 65 degrees; in 5,120,000 pictures no rock appears within the picture; 4 of 448,071 rocks might be sorted behind a piece of planet, none a row high.

**What a picture has** (`PD_FRAME`, 32 bytes of offsets): a matrix per object, the
vertices of the one object that may change its shape (the last one), backdrop,
shadow, points behind and in front of the model, a colour table per triangle,
and the cells below. A new backdrop is a cut. The film script does the light;
the DSP only knows shape.

**What made it fast**, in the order of its worth at 640x312, together 158.6 to
113.3 ms:

- **Only what will show is restored.** The tool knows every pixel the model will
  cover, because `Scene.covered()` repeats the DSP's integer arithmetic exactly.
  A bit per 8x4 pixels says where something lies on the backdrop, another where
  the model hides the whole cell. The 68030 restores what the page's last picture
  touched and the new one does not hide. The DSP no longer reports extents.
- **Lit texels** (`DIRECT`). Without changing light a texel's colour is known
  beforehand. The rectangles the triangles use are packed into one strip of
  screen words, and a pixel costs 6 bytes of code and one lookup, not 10 bytes
  and two. It also frees the
  textures from 256 colours and 256x256 texels: the legs use 512x512 at 640
  columns, where a texel used to cover about 3x3 pixels.
- **Rigid parts.** A walker is one mesh in many poses. `rigid_parts()` finds the
  groups of vertices that move together; they get a matrix instead of new
  vertices. Only what is left is sent as a pose.

**A set of meshes per shot** (`SETS`, `scene.new_set()`). The DSP's X and Y tables
hold one set of triangles, but a cut may bring another: `send_set` uploads its UVs
and triangles (2 T + 3 T words) before that picture. So each shot has its meshes
as fine as they show: the X-wing has 926 triangles near by and 476 far away, the destroyer another
hull per distance. All sets have the same sizes, `even_out()` pads them. `F_POSE`
then holds the set's number, so such a scene cannot have an object that changes
its shape.

**Ships from the game's own LODs** (2026-12-25, [`tools/blender_film_ship.py`](tools/blender_film_ship.py)). Until then Blender's
collapse made the X-wing from LOD4 (3,276 triangles) and the TIE from F030MeshLab's automatic LOD. An X-wing is many small closed parts, and the
collapse opens them: the wings had black patches, engines and guns were splinters. The game's LOD5 is
sound at the same size. Measured over 200 directions (a hole: the nearest surface is a back face, which is
culled; the outline against LOD4's):

| | Triangles | Holes | Worst view | Outline missing |
|---|---:|---:|---:|---:|
| X-wing, game's LOD4 | 3,276 | 0.24 % | | |
| X-wing collapsed, near | 994 | 4.47 % | 6.5 % | 6.8 % |
| X-wing collapsed, far | 478 | 7.8 % | 12.8 % | 18.9 % |
| **X-wing `fine`**: LOD5 with LOD4's engines, guns, droid | 926 | 0.31 % | 1.1 % | 2.4 % |
| **X-wing `lod5`** | 476 | 0.22 % | 0.9 % | 4.9 % |
| TIE collapsed | 240 | 0.02 % | | |
| **TIE `lod5`** | 446 | 0.01 % | 0.5 % | 0.5 % |

The collapsed TIE was closed, but its ball pointed and white in patches behind. LOD5 lacks the window: its frame
is closed with 8 triangles and a picture of LOD0's. What the cut along the middle split and what lies within 5 degrees of a plane is joined
again. The page's texels are looked up on the surface before that joining. Both halves
are exact mirror images in places, triangles and texels. In `chase_hires`, where the flights are the same, a picture takes 79.2 ms
instead of 78.0 (3,000 pictures, the smaller transmit ring included). `chase` has two sets instead of four, with other rocks and so other
flights: 38.0 against 39.6 ms over 5,400 pictures of 14 seeds. `destroyer` stays at 91.0.

**Meshes seen through the film's own cameras** (2026-12-25). A mesh that is sound by itself can still fail in a film, so
all but the chases were audited there: for every pixel of 24 to 60 pictures the surface the DSP draws against the one that is nearest.
Three faults come out: one looks at a surface's back, which is culled, so a hole; a hole with the backdrop behind it; and a farther triangle
that covers a nearer one, because **the DSP sorts by the mean of a triangle's three depths**: a long triangle beside a
short one is sorted wrongly, whatever the size of the buckets. Shares of the model's pixels:

| | Holes before | now | Wrong order before | now | What was done |
|---|---:|---:|---:|---:|---|
| `hoth` | 0.24 to 0.26 % | 0.00 to 0.01 % | 0.81 % | 0.52 % | `Scene.fit`, whole LOD4 walkers |
| `hoth_hires` | the same | the same | 0.89 % | 0.31 % | the same |
| `frost` | 0.79 and 0.85 % | 0.11 and 0.07 % | 0.95 and 1.07 % | 1.12 and 0.77 % | knees, soles and gun muzzles closed, limbs cut where their plates are |
| `keep` | 0.02 % | 0.02 % | 0.12 %, at most 329 pixels | 0.10 %, 167 | `misplaced()` |
| `keep_lit` | 0.02 % | 0.02 % | 0.10 % | 0.09 % | the same |
| `destroyer` | 0 | | 0.29 % | | nothing: single pixels along seams |
| `church`, `church_hires` | 0 | | 0.14, 0.05 % | | nothing: single pixels, columns one wide |

What is left in the wrong order is mostly such single pixels too; in `frost` also spots of up to about 125 pixels where dark shadows on the
ice overlap, which hardly show.

- **`Scene.fit`** (`hoth`) makes the only set into one per shot. It leaves out what that shot never shows, gives a
  second, darker side to a triangle whose back shows, drops first those whose loss shows least, and halves long ones that
  cover something nearer until at most `wrong` pixels a picture are left. So the walkers can come whole from the game's
  LOD4 (legs collapsed to .33, body .35; hi-res .6 and .5) instead of from a collapse of everything.
- **Finer buckets** (`DEPTH` in `model.inc`, at most `depth_most`). A model of little depth leaves most of the
  2,048 buckets empty; `finest()` makes them up to 16 times finer. Only the constant `kotz` changes. The live scenes and all others stay
  at 1: their depth is not known beforehand. A test film of a live scene must use the live program's buckets
  (`depth_most = 1`), or it differs from it (411 pixels in one flight).
- **`misplaced()`** (castle) halves the deeper of two tiles if one hides 20 pixels or more of the other, three rounds
  at most. Comparing the tiles' mean depths does not find these: where a beam meets a pillar the means are equal. It has to ask
  whether they belong to different faces.

**Asteroid texture** (`rock_page`). The game's page holds hollows and edges, and these jump where its islands meet, so a
rock showed its seams. Close to a seam a texel now takes the mean of what is around it on the rock, from either
side, and patches of tone run on in space. The rocks' shapes were sound.

**Texels nested by outline** (`scene.nested`, `destroyer`). Lit texels are packed by
the triangles' outlines instead of their boxes, neighbours on a texture sharing
theirs. For the hull's long, slanted triangles that is 0.84 MB instead of 2.23,
which would not fit 4 MiB beside three pages.

**640 columns** (`WIDE`). Screen X is rounded to whole pixels. A span's column no longer fits a byte, so it
counts from a place (below).

**How the pixels travel** (`ps1_dsp.asm` with `SCENE`, `draw_film.s`). Every 16-bit unit takes 68 DSP
clocks on the SSI link, 2 us. Until the evening of 2026-12-24 each pixel was a unit, and in the castle and the church everything
waited for that. Now, as in 1.5a:

- **Long runs in steps.** Up to 8 pixels (6 with indexed texels) still go as one texel address each. A longer run goes as
  its start, the triangle's steps once before it, and the 68030 adds them up exactly as the DSP did.
- **A short way for rows within one mask word**, where U and V are computed only if something of the row shows.
- **Places.** A triangle and a row begin with (row * width + column) / 4 in one unit, at all widths. It replaces the row, and at 640 columns the base in
  a word of its own. The next span is a row further down.
- **How much may come is announced.** Only triangles and rows look how far the DMA is. The low byte of their unit
  says how many rows can follow until the next look, in steps of 11. Without it the 68030 had to keep a triangle
  of full height behind the DMA, which cost 2 to 4 ms at the end of a picture.
- **A larger transmit ring.** Triangles in steps come faster than the link takes them. The tool gives the ring what X memory is left:
  2,048 words, `hoth` 1,024, `chase` and `chase_hires` 512 (`RING` in `model.inc`).
- **The order of the 68030's code** (`SMALL`). Its instruction cache has 256 bytes, one place for each address. With small triangles the code for
  triangles and rows has to stay in it beside the short spans; in a full picture the code for runs. With the wrong one of the two orders
  `church_hires` takes 282 ms instead of 271 (150 pictures, 68030 alone), and `frost` and `chase` were slower than before.

| Unit (LOOP = 24, indexed 30) | Full picture | `SMALL` | Meaning |
|---|---:|---:|---|
| LOOP - 3n \| x, indexed LOOP - 5n | 0 to 21, 0 to 25 | the same | n = 1 to 8 (6) pixels, a unit V<<8 \| U each |
| C_LONG \| x | LOOP + 8 | LOOP + 69 | more pixels than a block (10, indexed 7): those that do not fill one as in C_STEPS, full blocks, V in Q8.8, U's fraction << 8 \| U |
| C_STEPS \| x | LOOP + 15 | LOOP + 76 | up to a block: (SHORT - n) * 12 or 16, V, U |
| C_ROW \| r | LOOP + 91, indexed 87 | LOOP + 8 | place |
| C_STEP \| u | C_ROW + 17 | C_ROW + 18 | the triangle's steps: U's fraction << 8, V's in Q8.8 |
| C_END \| 0 | C_STEP + 9 | the same | |
| C_TRI \| r | C_END + 2 | the same | number * 8, place |

r: at most (r + 1) * 11 rows come before the next C_ROW or C_TRI. The step of U's fraction is one less if V's step is negative,
which takes off the carry beforehand.

The same pictures with the old stream and the new one:

| | Units a picture | DSP alone, ms | Picture, ms | 68030 alone, ms |
|---|---:|---:|---:|---:|
| `keep` | 58,300 to 23,000 | 149 to 78 | 150.3 to 140.7 | 140.7 |
| `keep_lit` | 57,400 to 24,100 | 147 to 78 | 145.9 to 102.1 | 101.7 |
| `church` | 53,900 to 32,300 | 143 to 95 | 142.2 to 107.9 | 99.5 |
| `church_hires` | 156,100 to 60,100 | 361 to 189 | 353.6 to 262.5 | 271 (150 pictures) |

So the 68030 sets the pace now; only `church`, with its many short spans, still waits about 8 ms a picture for the DSP. What is left is
copying texels: `keep` looks each one up in a colour table and takes 38 % longer than `keep_lit` with the same walls. Pixels in pairs (1.5a) would help where textures are
magnified, but change the picture; not built.

#### The endless chase (`LIVE`)

Nothing of it is recorded. The way through the field is a B-spline, whose control
points come from five kinds of manoeuvres in random order, size and direction.
Everything else follows from it: the X-wing banks into its turns and
swings aside when it is shot at, the TIE flies the same way .6 to 1.9 s (29 to 99 m) later and shoots along it,
the rocks get places off that way. About every six seconds one is put exactly where the
X-wing would be, had it not turned: that is what it dodges. A sixth kind is a run between big rocks, a seventh a rock right in the way, which the two
ships pass on different sides (both below). Nine kinds of shots
(eight with `COCKPITS=0`),
each with random place, drift and length, follow each other in random order. The first random number
is the time of the start; `LIVE_SEED=n` repeats a flight.

- **A pilot sits in it** (`KNOT`, `POINTS`, `SWAY`, `LIFT`, `ROLL`, `TILT`). A fighter used to roll through 360 degrees, which looked as if it had been hit;
  later it swerved fast, but with jerks no pilot would survive. Now the way is a spline of the fifth degree through six control points, one every 16
  steps (.96 s), so that the bank, which follows the way's bend, has no corners. A swing aside always leads out of the bank it is in, never further into
  it, and no ship passes 65 degrees in 32 hours of flight in the model. 95 % of the time the X-wing stays below:

  | | Third degree, `KNOT` 15 | Fifth degree, `KNOT` 16 |
  |---|---:|---:|
  | Roll, degrees a second | 213 | 108 |
  | How fast that changes, degrees/s2 | 1,298 | 322 |
  | Load | 7.7 g | 5.1 g |
  | How fast that changes | 22.1 g/s | 10.4 g/s |

  `chase_hires` flies like that too since 2026-12-26, with the figures turned into its steps of 50 ms ([below](#the-chase-at-640x256-chase_hires-14-mib)). So there is one flight
  now, and `LV_WILD`, which chose the older one, is gone.
- **Runs between big rocks** (`RUN`), 2.1 to 2.45 a minute, about 40 % of the time. Four or five pairs of control points lead
  hard from side to side. At each bend a rock of 45 to 70 m radius lies on the outside and one of 15 to 24 m inside,
  7 m or more beside the way. The other large ones have 30 to 70 m (`chase_hires`: smaller ones until 2026-12-26). A rock's surface, not its middle, is what
  has to lie at the shot's depth, or the largest would find no room. A run begins with a cut to one of the kinds of shot
  made for it (behind the TIE, before the X-wing looking back, close behind the X-wing looking ahead, either pilot's view). The rocks for it are put
  there while out of sight; one that is refused is tried up to five times, each time further out, instead of being made smaller. That
  placed 94 to 99 % of the big ones (4 % by the old rule) when they were smaller and the flight wilder. Now, in 29 hours in the model, 68 % of the outer and 71 % of the inner rocks stand there when the X-wing
  comes by (`chase_hires`: 74 and 75). A rock of more than 5 m radius passes within 13 m of a ship 4.8 times a minute and within 20 m 13 times (its enclosing ball, 18 hours; `chase_hires` the same,
  4.0 and 12 without cockpits); before, it was six to ten times within 13 m.
- **A rock in the way** (`SPLIT`; `part()` in the model, `live_part`), so that the dodging is not all swinging from side to side. Every 25 to 52 s,
  36 on average, both ships fly straight at a rock and pass it on different sides, one left, one right, 105 to 142 m apart; then they go on
  together. For that the TIE has control points of its own (`live_way+OTHERS`). They are the X-wing's but for the three or four points beside the rock.
  - *Who sees it is decided with the points*, 15 of them ahead (`live_room`), because a camera needs room: a rock has to be out of the picture before the camera is
    beside it. One case in two is for the standing camera, 150 m behind the rock, or for a pilot's seat: both ships pass close (15 to 20 m from the rock's enclosing
    ball, radius 38 to 52 m). One in four is for the camera behind the TIE, one for the one before the X-wing: that ship passes 36 to 46 m away, the other one 13 to 18, and the rock has
    30 to 39 m. From the seats the rock may come nearer to the camera than elsewhere, as the ship has turned its nose away by then.
    `S_RUN` has a bit for each case. If the shot of that case is the one before the cut, another that has room is taken.
    Without the pilots' seats (`chase_hires`, `COCKPITS=0`) only one shot would be left for the first case, so there it is one of the other two every time; the standing camera
    takes part in both.
  - *It begins with a cut*, as a run does, about 50 steps (3 s) before the rock, and the next cut comes when the ships are together again. So the rock always is where it belongs:
    in all 5,430 cases of 54 hours in the model. The rock takes one of the largest ones' places, which stay free for it; no other rock may touch its place,
    and near it the others keep off both ways, further than elsewhere because the ways are steep there.
  - *The TIE holds its fire* while the rock is between them.
  - The camera that goes with the TIE uses the TIE's way for its own (`live_path`).
- **Whole numbers, twice.** `chase_model.py` is the model in 32-bit integers and
  `chase.s` the same line by line, so its pictures can be compared bit by bit with
  what the 68030 makes. The Python side flies 10 hours in half a minute on eight
  cores, which is how the rules were tested.
- **The TIE's distance** changes all the time: a mean per shot, random within the
  shot's range (42 m from the side to 73 m from behind the TIE, on average), and a sine about it
  with a period of 7 to 10 s. So it lies between two steps, and the spline's and the
  roll's tables have 52 rows a step (29 KB); whole steps would make it jerk. In two kinds
  of shots the camera hangs on the TIE, and it is the X-wing that comes and goes.
  It aims at where the X-wing will be when the bolt is there.
- **Light** changes all the time, as ships and rocks turn, so texels stay
  indexed (not at 640 columns, below): a level per triangle and picture picks one of 16 colour tables. A ship's
  normals are merged to 200 (X-wing) and 70 (TIE), a dot product each. Since the sound came, only one ship is lit
  per picture and the other keeps the last picture's levels, but for the first picture of a shot. A rock has a
  ready row of levels for each of 1,024 directions of the sun (an octahedron's map).
- **Rocks are recycled only unseen**, and keep their mesh as long as they live, so
  none changes its shape, appears or vanishes.
- **They come from afar.** The DSP sees 327 m, and a rock of 70 m radius that begins there is 100 rows high within a second. So one first seen beyond
  255 m (`AFAR`; `RK_GROWS`) grows by g2(3 - 2g) between 300 and 120 m, as if it came from much further away (in the pilots' views all of that 50 m sooner). One that
  enters at the side has its size at once. Height in rows after it came into sight, median and 95 %: after .6 s 1 and 10 (6 and 78 when it grew
  between 300 and 235 m), after 1 s 2 and 23 (7 and 106), after 2 s 6 and 87. For that and the longer spline 15 control points are known ahead, in a ring of 32.
- **The camera moves but never turns within a shot**, so the sky can be painted. The pilots' views turn; their sky is a mesh (below).
- **Composed one picture ahead.** `live_ahead` makes the next picture's record right
  after the PICTURE command, while the DSP works and the 68030 would only wait. Of
  its 9.6 ms part is therefore free.

What the DSP does differently, all under `IF LIVE`:

| | Film | `LIVE` |
|---|---|---|
| FRAME, per object | 12 matrix words, vertices | number of vertices, then the same; bit 23 set: out of sight, nothing follows and all its vertices are rejected |
| After PICTURE | nothing | per strip of four rows a word for each 192 columns, 24 bits, and one for the rest, nine bits of which the upper eight count: two words, `WIDE` four |

Nobody can know beforehand what a picture will cover, so the DSP reads those cells
off its free mask while the transmit ring drains. The host stores them as the
picture's `F_CELLS`. There is no mask of hidden cells.

`F_FRONT` has another format too: a point is its place in the page and its colour.
With `WIDE` the place is a long of bytes and a point is two pixels.

**Checked** over 43 hours of flight in the model: no rock touches a ship (the closest corner stays 95 cm away, at 640
columns 40 cm), all numbers keep their ranges. In 0.07 to 0.09 % of the pictures the near
plane cuts a rock. None appears within the picture; about 36 an hour, fast ones, enter at its edge already large. The present program's
pictures equal the model's in every pixel: 460 from four flights and 250 of `chase_hires` from two. With the version before the runs: Pictures dumped in Hatari equalled the
model's in every pixel: 1,500 from three flights and 400 across the point where
the distance flown exceeds 31 bits, after 4.8 days (`LIVE_LATE=20484`; since `KNOT` is 16 in `chase` 26885 there, and 22640 in `chase_hires`, where it is 19). In a
recording of five minutes 4,879 of 5,007 pictures stay exactly three blanks, 16.65 a second (with the stream before). With the
ships, rocks and passages of 2026-12-25 (Hatari, `LIVE_SEED=350`, 15,000 refreshes) it is 4,897 of 4,993, 16.65 a second,
and none stays longer than five blanks. (Without sound, cockpits and huge rocks.)

**With huge rocks and the flight a pilot can stand** (2026-12-25, `films-chase-2026-12-25.json`). In 142 hours in the model a ship came within
7.5 m of a rock's enclosing ball in 2,033 pictures; in none lies a corner of the ship inside the rock (least gap 0.1 m, by the triangles' surfaces). In 62 hours no rock appears within the picture;
fast ones still enter at its edge already large. Rocks cover 16.5 % of the picture. (All before the lens of 1.17; checks since then: "The shape of a pixel".) Pictures against the model: next part.

**With rocks that part the ships** (2026-12-25, [raw figures](docs/performance/films-chase-parting-2026-12-25.json); emulator and model, no physical Falcon). In 45 hours in the model
no corner of a ship lies inside a rock (491 pictures with one within 7.5 m of its enclosing ball, least gap 0.2 m), in 54 no bank passes 65 degrees (67 without cockpits), and in 3,313,000 pictures
one pebble appears within the picture, 2.6 rows from its edge. The parting rock is never cut by the near plane in a shot from outside. Of 2.4 million rocks seen from the seats three are
sorted behind a nearer piece of the sky, for a picture or two, none of them the parting one. 5,480 pictures dumped in Hatari from ten flights equal the model's in every pixel, 880 of them across the
point where the distance exceeds 31 bits, with a parting right there, and so do 330 without cockpits; 3,961 sound records of four flights equal the model's too. `chase_hires`
had none of this yet: [below](#the-chase-at-640x256-chase_hires-14-mib).

The speed is the same: 48.7 ms a picture unpaced against 50.0 (7,200 pictures each; the flights differ, so only the means compare), 41.8 of them while the
standing camera waits behind the rock. Paced, flights 2, 5, 7, 129, 210 and 350: 16.29 a second (15.94 to 16.63), 90.9 % of the pictures exactly three blanks (86.3 to 97.6), the longest seven.

#### The chase from the pilots' seats (`WINDOWS`, 2026-12-25)

Two of nine kinds of shots show what the X-wing's and the TIE's pilot see (`make FILM=chase COCKPITS=0 film` leaves them out). The cockpits are the 2015 game's own,
34,933 and 27,274 triangles ([asset conversion](docs/asset-conversion.md#models-of-the-films)). They stand still in the picture, so a still of each is
painted into that shot's backdrop. The cockpit covers 27 % (X-wing) and 53 % (TIE) of the picture. In the first version the sky was a painting too and stood still
while the ship banked. From outside that does not show, from the seat it looked wrong. Now everything outside turns with the ship.

- **The view turns** (`live_turned`). In such a shot `live_sees` points to a matrix made from the ship's own axes for every picture, in all others to the
  shot's. Ships, bolts, rocks, dust and stars go through it. Whether a rock is alive and in sight is still decided
  in the shot's level view, so that turning back and forth never makes one come or go; what is heard follows the turned view for ships and bolts, the level one for rocks.
- **Planet, ring and moon are a mesh** (`SkyMesh`), the 20th object: 80 triangles on 62 points, 310 m around the camera, which stays in their middle; so
  its matrix is the view alone. One page of 256x256 texels, dithered in the picture's own colours. The DSP sorts it behind everything, for which rocks
  have to end 50 m sooner in these shots (`SKY`). In 51,072 pictures of the model 3 of 169,170 rocks might be sorted behind a piece of planet, each less than a row high.
- **Stars are points in groups** (`live_stars`): 515 in 24 groups. One dot product tells whether a group can be in the picture at all, then each star costs up to three. They go into
  `F_BEHIND`, so the 68030 draws them under the mesh. At most 98 in a picture, room for 160.
- **What is lost:** the coloured clouds. The backdrop behind the glass is one dark blue.
- **The planet has three quarters of its size there** (`SEAT_SKY`). What it covers is what costs: at full size a picture from the X-wing took 70.3 ms, now
  56.0, of that drawing 34.6 and 23.7 (the same four flights, 200 pictures each). Another set of rocks (3, 4, 5 of the larger kinds instead of 5, 4, 3) did not help: 58.3.

- **The DSP draws only what the window shows.** Its free mask does not begin with ones but with the window: 24 pixels a word, 1 = glass.
  Triangles go front to back against it as always, so what the frame hides is neither textured nor sent. The mask is 1,496 words at `DSP_WINDOW`
  (Y:$2FAC to $3583, behind the triangles; scenes have no normals there). The host sends it with LOADY before FRAME, only if the shot's window is
  another than the last one's (`dsp_window`); open shots have a mask of ones. `F_CELLS` now means drawn: free in the window
  and not in the mask. Otherwise the 68030 would restore the backdrop under the whole cockpit in every picture.
- **Its own ship is not drawn.** The camera sits exactly in the ship (`grip` 4), which has no matrix, no light and no flames (`S_PILOT`).
- **Dust** is drawn by the 68030 in front of everything, so a bit per pixel (`S_GLASS`, 4,352 bytes a cockpit) says which dots lie on glass.
- **A set of meshes of its own** (`SETS`): in a pilot's shots his own ship is missing, and the sky takes its place in the DSP's tables. They are nearly full: 3 x 2,534 +
  4 x 1,584 = 13,938 of 13,991 X words.
- **Heard from inside** (`SR_PILOT`): the pilot's own engine is a loop of the cabin's rumble, its instruments and the muffled engine, at full level and in the middle; the other
  ship's engine is 5 dB quieter. A voice changes its loop at the cut. 36 sounds now, 60.5 s, 745 KB.

| New per shot (`S_`), under `ifd LV_WINDOWS` | |
|---|---|
| `S_PILOT` | word: 0, 1 X-wing, 2 TIE |
| `S_WINDOW` | long: the DSP's mask, offset in `scene.bin`; goes to the picture's record as `L_WINDOW` |
| `S_GLASS` | long: the bit per pixel, 0 without a cockpit |

| New per picture, under `ifd LV_WINDOWS` | |
|---|---|
| `L_WINDOW` | long: the DSP's mask for this picture |
| `L_BEHIND` | the stars: their number, then place and colour, a word each, for up to `LV_STARS_MOST`; `F_BEHIND` points there, or is 0 |
| `LV_STARS` (table) | per group its middle, the least cosine to the view, number - 1, then three words of direction and a colour per star |

**Measured** (cycle-exact Hatari, stock 16 MHz and 4 MiB, RGB, with sound; no physical Falcon; [raw figures](docs/performance/films-pixel-shape-2026-12-25.json)).
Unpaced, 300 pictures each of flights 2, 5, 7, 11, 129, 210, 350 and 437:

| Milliseconds | Pictures | Mean | 95 % below | Over 60 | Upload | Clear | Model | Draw |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| X-wing's seat | 462 | 53.5 | 73 | 32 % | 5.1 | 8.9 | 18.0 | 21.1 |
| TIE's seat | 456 | 55.3 | 83 | 32 % | 7.0 | 8.8 | 18.7 | 20.3 |
| All other shots | 1,482 | 46.9 | 72 | 26 % | 8.5 | 7.6 | 11.0 | 19.4 |

The stars are about 4 ms of the model's part in a seat (flight 28 with and without them, 43.7 and 39.5 ms). With the sky painted a picture from the seats took 27.3 ms, but
with smaller rocks and another flight.

Paced, 989 pictures a flight; the flights differ from version to version, so only the means compare:

| | Exactly three blanks | Pictures a second | Longest |
|---|---|---|---|
| Rocks up to 22 m, no cockpits, flights 2, 5, 7, 129, 210, 350 | 96.4 % | 16.62 | |
| Twice that | 93.1 % | 16.47 | |
| Rocks up to 70 m, fast swerves | 88 % | 16.10 (15.75 to 16.55) | |
| The same rocks, smooth flight, cockpits before a turning sky | 88.3 % (81.2 to 91.1) | 16.12 (15.64 to 16.36) | 8 |
| **As built**: with pixels 1.17 rows wide | 87.8 % (80.4 to 91.6) | 16.10 (15.56 to 16.41) | 8 |

So the size of the rocks is what costs: they have no more triangles, but more pixels. A recording of two minutes (flight 3166, the version before the last) has 15.87 a second.

**Checked** before the lens of 1.17 (since then: "The shape of a pixel"): 550 pictures dumped in Hatari from eight flights (3, 13, 18, 28, 45, 3166 with cockpits, 430 pictures, 244 of them from the seats; 41 and 2069 without, 120)
equal the model's in every pixel. In flights 5, 129, 350 and 3166 all 990 sound records each and the state of every voice equal the model's. The other
films' programs did not change by a byte (`frost`: the two of its delay), nor did any other film's DSP program. `chase_hires` has the same tables, and
80 pictures of flights 7 and 180 equal the model's.

**Other ways to move the sky**, not built. Copying the whole backdrop in every picture takes 33 ms (measured: 32.9 and 33.0 ms, flights 20 and 350,
300 pictures each). A larger painting moved under the window would cost 16 to 24 ms of that, but cannot tilt, and the bank is most of the motion. Turning a
painting pixel by pixel on the 68030 would take two to three times the copy (estimate).

**Limits:** `chase_hires` has no cockpits, its 14 MiB are full. The instruments are painted: nothing on them moves.

**How busy the three are** (emulator; the link's share is an estimate from its units
at 2 us each). `chase`: DSP 30 to 40 ms and 68030 about 40 ms a picture, SSI link
about a quarter of it (before the huge rocks and the cockpits). `destroyer`: 75 and 91 ms, with the stream before 101 and 106 and the link about three quarters. In `chase` the two are
well balanced. What still blocks both is the hand-over of the vertices through
the host port, 5 to 13 ms.

#### The chase's sound (`SOUNDS`, 2026-12-25)

The game's own sounds, if `blender/swbf/sounds` has them ([asset conversion](docs/asset-conversion.md#models-of-the-films)); without
that folder `make_chase_film.py` leaves `SOUNDS` out and the film is silent. `-DSILENT` builds a silent one all the same. Only `chase`
has sound. **M** switches it off and on.

- **What is heard.** Both engines all the time, louder and to the side as the ships are; a laser per shot; a fly-by when a ship tears past the
  camera; a whoosh for a rock near the camera, another for one of 20 m radius or more; now and then a bolt that hisses past, a dive of the TIE and the droid. A minute of
  flight 350 has about 64 laser pairs, 14 rocks and 4 of the droid. 34 sounds, 55.5 s, 684 KB with their tables (`sound.bin`), before the cockpits' two.
- **Decided with the picture.** `live_sound` writes a record of 44 bytes into the picture's (`L_SOUND`): a cut or not, level and side of both engines, and
  up to four events. It has random numbers of its own, so a flight stays the same with and without sound. `Director` in `chase_model.py` is
  the same in Python.
- **The mixer** has four voices, two of them the engines', at 12,292 Hz. A sample is a byte, the number of its value in a table with one long (left, right) per
  value: 24 levels, 1.25 dB apart, by five sides, 120 KB, made at the start. Adding two channels is one `add.l`. The levels are limited so that four voices never overflow. The engines
  hold next to nothing above 3 kHz and have half the rate.
- **Four frames per sample.** Playback shares clock and format with the DSP's record link, 49.17 kHz and four tracks, of which the DAC gets the first. So a second
  of sound is 787 KB in the ring (128 KB, 32 pieces of 5.2 ms); two of a sample's four frames are the mean of it and the one before.
- **When.** TOS's vertical-blank list calls the mixer after the page flip and it fills up to eight pieces ahead, so no late picture can stop the sound. Where the program waits
  anyway (`show_page`, `prepare_now`) it goes up to 18 ahead. A picture's sounds are mixed as soon as the one before it is on the screen, and so are heard with it. The blank must not read the DMA's
  address: its registers may be switched to the record channel. It reckons the place from the last one read before `record_start` and the 200 Hz clock.

**Cost**, 300 pictures of flight 350, unpaced, in Hatari: silent 37.3 ms a picture; playback alone, nothing mixed, 38.3; all of it 41.9. So the playback's own
bus share is 1.0 ms and the mixing 3.6 of 42. Not faster: the data cache on during the mixing (44.0 against 43.8 ms).

**Would the DSP mix it for less?** Not built; an estimate. It has the time (alone it needs 31 to 45 ms of the 60 in the first 130 pictures of four flights) and about 1,600 free Y words. But the arithmetic is
the smaller part: the 68030 would still send up to 740 codes a picture through the host port, take 740 pairs back and write each into four frames. That
might save 2 ms a picture, and the sound would depend on the pictures: the slowest takes 129 ms.

**The delay that locked itself** (found with the sound, but older). `show_page` shows a picture at its step's time plus a common delay, which grows
when one is late, up to 300 ms. Three pages hold three steps, 180 ms here. With 215 ms every third picture waited so long for its page that the next step was
overdue; that one was left out, was late again and kept the delay up. After one heavy passage the pattern 6-3-3 blanks went on for 30
pictures, which needed no more than 53 ms each. With `LIVE` the most is now two and a half steps (`DELAY_MAX`). Pictures of six blanks among 989, with sound: flight 350 13 -> 0, flight 5 22 -> 0.

| Hatari, 989 pictures, paced | Exactly three blanks | A second | Longest |
|---|---:|---:|---:|
| Silent, flights 350, 2, 7, 5, 11 | 97.9, 98.4, 98.7, 98.7, 97.2 % | 16.64 to 16.66 | 4, once 5 |
| With sound, flights 350, 2, 7, 5, 11 | 95.5, 97.7, 97.0, 94.8, 94.6 % | 16.60, 16.65, 16.66, 16.55, 16.53 | 5 |

`frost` keeps exactly four blanks in 99.7 % with either limit; `chase_hires` stays exactly five in 88.8 and 87.3 % (flights 350 and 5; 88.8 and 85.6 before).

**Checked** in Hatari: 520 pictures of four flights with the sound on, and 100 of `chase_hires` from two, equal the model's in every pixel. 2,200 sound records of two flights equal the
model's, and 990 of a paced recording, 15 of them with steps left out. The state of every voice in 11,633 pieces equals the same mixer in Python, and the recorded sound follows that
mix for 60 s without a gap. The three T-Rex programs and all films but the chases and `frost` (the two bytes of its delay) did not change by a byte. Nobody has heard it on a Falcon030 yet.
`-DSOUND_TRACE` logs records and voices to `SOUND.RES`.

#### The chase at 640x256 (`chase_hires`, 14 MiB)

It has no sound: 13.5 of its 14 MiB are in use, and tables, ring and sounds need more than what is left.

The same model and the same view with 4.7 times the pixels. A picture is two of
the model's steps, which last 50 ms here instead of 60, so the ships cover the way a fifth faster. How fast they swerve and roll is the same.
With indexed texels a picture takes 91.1 ms and the 68030 sets the pace (the DSP needs
62 to 71 ms), so the memory goes into its work:

- **Texels lit for every level** (`scene.lights`, `LIGHTS`). All 16 light levels of
  all textures lie ready as screen words, `LIGHT_BYTES` apart. A triangle's level picks
  the copy, and the pixel loop is that of `DIRECT`. By least squares over 67 pictures
  a pixel costs 27.7 clocks instead of 41.9. The same flight: draw 48.0 to 36.1 ms, a
  picture 91.1 to 80.9. It takes 7.7 MB, therefore only two sets of ships and texels packed by connected patches: 85 % of
  the strip is used, by whole pages 62 %, which did not fit.
- **Three more pages for the next shot** (`SPARES`). A cut used to cost three pictures of
  about 185 ms, one new sky per page. Now the next kind of shot is drawn a cut
  early, and `spare_paint` copies its sky to the spare pages, four rows (2 ms) at a
  time, while the program waits for the next step or blank. `spare_swap` changes over at
  the cut. A page that is not ready gets its sky as before. The old pages are left alone for
  two pictures, as they are still on the screen. Benchmarks do not wait, so their
  times contain the full cost of the cuts.

The program takes 13.5 MiB with its buffers. The stream buffers are 384 KB each:
a rock may fill the whole picture.

**Checked:** 1,600 pictures from five flights equal the model's in every pixel, one across the
4.8-day wrap, with spare pages finished and unfinished (`LIVE_PAINT=n` paints n
times a picture in a benchmark). Over 12.8 hours in the model no rock touches a ship or
appears in view. In a recording of two minutes (2026-12-25, Hatari, `LIVE_SEED=180`) with the runs between big rocks 1,020 of 1,152 pictures
stay exactly five blanks, 9.60 a second, and 47 take nine to twelve: a rock that fills much of the picture costs time.
Before them it was 1,100 of 1,179, 9.84 a second and 19, in another flight. When several pictures that need more
than the 100 ms follow each other, one is skipped to stay on time.

**With rocks that part the ships** (2026-12-25, [raw figures](docs/performance/films-chase-hires-parting-2026-12-25.json); emulator and model, no physical Falcon). Every 27 to 57 s, 39 on
average, by the rules of `chase` above. The rock has a radius of 30 to 39 m; the ship whose camera may be the one that sees it passes it 36 to 45 m away, the other one 13 to 16, 108 to 139 m apart.
What follows was measured with the older flight, which had other distances for it and 13 control points ahead; now it has those of `chase`.

- *Planned before the cut before it:* the next shot is chosen a cut early here (`SPARES`), and it has to be one with room. 10 control points ahead were too few for that.
- *The cut after it* comes sooner where the camera stands. In both cases left here one ship passes far off and the other leaves the picture early, and the bare rock stayed
  for 3.3 s; now 1.8 (medians).

In 7,349 cases of 79 hours in the model one rock is gone when the ships reach it: seen from behind the TIE it leaves the picture at that very moment and is recycled. In 6.5 million pictures the
near plane never cuts one of them (other rocks: 0.07 %), in 44 hours no corner of a ship lies inside a rock (least gap 1.3 m), and in 4.0 million steps no rock appears within the picture.
2,760 pictures dumped in Hatari from twelve flights equal the model's in every pixel, eleven of them with a parting, with 1 to 5 paintings of the spare pages a picture; 860 are from four flights
across the point where the distance exceeds 31 bits (`LIVE_LATE=20484`), with a parting planned before and flown right after it. So do 1,200 of `chase` with
`COCKPITS=0`, whose rule changed too (`seats`). `chase` itself, the T-Rex's three programs and all other films did not change by a byte.

| Hatari | Before | With the rocks |
|---|---:|---:|
| Unpaced, 7,200 pictures of eight flights | 85.0 ms | 80.2 ms |
| 95 % below | 170 ms | 164 ms |
| Over 100 ms | 22.3 % | 18.6 % |
| Paced, 989 pictures of flights 2, 5, 350: a second | 9.83, 9.80, 9.79 | 9.97, 9.76, 9.81 |
| Exactly five blanks | 92.2, 91.7, 90.9 % | 96.7, 90.7, 90.2 % |

The flights differ, so only the means compare. While the ships part a picture takes 66.6 (behind the TIE), 78.4 (before the X-wing) or 83.6 ms (standing camera), in a run 86.6. The first one
after a cut takes 166 in this benchmark, which leaves the spare pages no time.

**The smooth flight** (2026-12-26, [raw figures](docs/performance/films-chase-hires-smooth-2026-12-26.json); emulator and model, no physical Falcon). Until then this chase kept the older flight: a spline
of the third degree, a control point every 1.05 s, a bank of up to 99 degrees, and it did not swing out of the bolts' way. Now it has that of `chase`; `hires()` only turns the figures that are steps
into its own of 50 ms: `KNOT` 19 (16 there), `ROLL` 41 (34), `STRAIGHT` 26 (22), `TRAP` 7 (6). The rocks' sizes stayed as they were at first (next part).

| The X-wing, 95 % of the time below | Before | Now | `chase` |
|---|---:|---:|---:|
| Roll, degrees a second | 178 | 100 | 108 |
| How fast that changes, degrees/s2 | 886 | 294 | 322 |
| Load | 5.6 g | 5.2 g | 5.1 g |
| How fast that changes | 14.3 g/s | 11.0 g/s | 10.4 g/s |
| Bank, the most in 76 to 79 hours (`chase`: 32) | 99 | 65 | 65 |

- *The rocks between the ships* come every 25 to 51 s, 35 on average; the ship whose camera may be the one that sees it passes 36 to 46 m away, the other one 13 to 17, 109 to 140 m apart. There they bank at
  most 60 degrees. The standing camera cuts half a second sooner than right after the change, or the bare rock would have stayed for 2.2 s: 1.8 again. This holds for `chase` with `COCKPITS=0` too.
- *Memory:* 11 KB more for the spline's six weights a row and the longer swing, 13.49 MiB in all.

In the model all 7,763 of these rocks of 76 hours are there when the ships reach them; in 23 hours no corner of a ship lies inside a rock (least gap .8 m), in 2.0 million steps the near plane cuts
none of the rocks between the ships (others: 0.07 %), in 2.2 million no rock appears within the picture, and nothing looks at a control point that is not known yet. 2,760 pictures dumped in Hatari from twelve
flights with a parting each equal the model's in every pixel, with 1 to 5 paintings of the spare pages a picture, 920 of them across the number wrap (`LIVE_LATE=22640`); so do 1,200 of `chase` with `COCKPITS=0`.
`chase` itself, the T-Rex's programs and all other films did not change by a byte.

| Hatari | Before | Smooth |
|---|---:|---:|
| Unpaced, 7,200 pictures of eight flights | 80.2 ms | 82.6 ms |
| The flights' means | 73.2 to 86.5 | 79.8 to 84.6 |
| 95 % below | 164 ms | 167 ms |
| Over 100 ms | 18.6 % | 21.2 % |
| Paced, 989 pictures of each of six flights: a second | 9.82 (9.68 to 9.97) | 9.78 (9.69 to 9.82) |
| Exactly five blanks | 91.6 % | 91.2 % |

The flights are others again, and the difference is not larger than that between flights. In a run a picture takes 92.4 ms, while the ships part 81.9 (behind the TIE), 87.6 (before the X-wing) or 71.3
(standing camera), else 72.4.

**Huge rocks** (2026-12-26, [raw figures](docs/performance/films-chase-hires-huge-2026-12-26.json); emulator and model, no physical Falcon). The rocks have the sizes of `chase` now: at a bend 45 to 70 m
radius on the outside (12 to 22 before) and 15 to 24 m inside (6 to 11), the others 30 to 70 m, 10 to 30 m and 1.2 to 3.6 m (7 to 22, 2.4 to 7.2 and .9 to 2.6). Only `SIZES`, `BIG`, `LESS` and `TRAP_MOST` differ; the meshes,
the program and its memory are the same, and `hires()` holds nothing but the view and the steps.

| Hatari | Smooth, smaller rocks | Huge rocks |
|---|---:|---:|
| Unpaced, 7,200 pictures of eight flights | 82.6 ms | 88.6 ms |
| Clear, draw | 24.6, 39.8 ms | 26.8, 44.0 ms |
| 95 % below | 167 ms | 176 ms |
| Over 100 ms | 21.2 % | 27.4 % |
| Paced, 989 pictures of each of six flights: a second | 9.78 (9.69 to 9.82) | 9.50 (9.11 to 9.68) |
| Exactly five blanks | 91.2 % | 84.5 % |

In the model: in 44 hours all 4,488 rocks between the ships are there, at most 65 degrees and 7.5 g; in 35 hours no corner of a ship lies inside a rock (least gap 1.4 m); in 2.9 million steps no rock appears within
the picture. The near plane cuts none of the rocks between the ships in 2.4 million; others in 0.12 % of the steps, as in `chase` (0.11, without cockpits 0.15; 0.07 with the smaller rocks here). 3,680 pictures dumped
in Hatari from sixteen flights equal the model's in every pixel, 920 of them across the number wrap. The longest stream was 75 KB; its buffer has 384.

#### Frostline (`frost`)

The second live scene, on the chase's DSP program without a change. Two six-legged
rigs walk over a frozen sea; three gliders come in again and again, beside the
hull, over it or between the legs below it, and trade shots with them. Design, meshes,
textures and landscape are this repository's own, computed by its tools.

- **Told from the first rig's place.** The rigs walk on for ever, 13 cm a step, but
  they are the origin: camera and whatever stands on the ice drift by instead. So no
  number grows with time except the step and the control points' count.
- **The camera stands still in the world** in every shot. Then not only the sky but
  the ice and its towers can be the painted backdrop, and feet do not slide on it.
- **A stride is 32 ready poses.** A rig is 13 rigid parts and 13 shadows (the coarser
  one 13 and 1), and place and axes of each per pose take 30 KB for both. So is
  the light: the rigs never turn, a face's level depends on the pose only, and 32 rows of
  levels are copied in longs.
- **Shadows on the ice** are flat dark triangles in the DSP's ordinary depth order.
  Place and axes are taken 17/16 times: it looks the same, as everything is seen
  from the eye, but is sorted a sixteenth farther away and so behind the foot
  that stands on it. The projection flattens a limb's shadow into its two axes,
  a glider's is a disc where the sun's ray meets the ice.
- **Gliders** fly B-splines with a control point every 12 steps: seven for a run
  straight across the target, then a wide circle to the next of 18 directions. A
  glider times its circle so that nobody else crosses the same rig within
  four control points.
- **FAR.** The DSP sorts 327 m of depth, and what lies beyond is not clipped but
  sorted wrongly. `Scene.check()` found that in three of the first six battles compared. Now
  both sides hide an object from 310 m on: a glider is five to seven rows high there. It
  happens to 0.3 % of the gliders' steps within the picture.

A picture takes 53.2 ms with the lens of 1.17, 54.2 before it, with the closed machines of 2026-12-25. With the machines before, and the span stream without steps, it was 52.0,
and of 2,500 from three battles 1.9 % took more than the 80 ms of
a step. The DSP alone needs 36.3 and 49.9 ms (60 pictures each of two battles). 98.6 % of 779 pictures stay exactly four blanks (battle 136), 12.48 a second. Of the 16.9 ms of "model"
the part before the first spans arrive is free, as in the chase.

**Checked:** with the closed machines 240 pictures of two battles equal the model's in every pixel, before that 1,300
pictures from eight battles, 400
of them across the point where the control points' count exceeds 16 bits, after 17.5 hours
(`LIVE_LATE=4095`, 192 steps each). In a recording of 63 s (`LIVE_SEED=136`) 770 of
781 pictures stay exactly four blanks, 12.48 a second. In 8 hours of battle in the model two gliders
came nearer than 7 m to each other in 42 of 1,080,000 cases, at least once so near
(1.6 m, they are 5.9 m wide) that they pass through each other: the rule above only covers
gliders at the same rig. The near plane cuts a glider in at most 0.3 % of the pictures.

#### A world of polygons instead of a painted backdrop (experiment, 2026-12-24)

Not in the repository. Seed 1 of Frostline as a prepared film of 200 pictures, 256x136,
unpaced, cycle-exact Hatari at 16 MHz with 14 MiB, no physical Falcon. The ice is a tiled mesh of
three rings (cells of 12, 24 and 48 m) that follows the camera in steps of 48 m, with a
strip to the horizon, four towers and a sky dome.

| | Triangles | Drawn | Pixels drawn | Picture | Slowest | DSP alone (25 pictures) |
|---|---:|---:|---:|---:|---:|---:|
| Painted backdrop | 1,879 | 422 | 3,251 | 45.9 ms, 21.8 FPS | 58 | 43.8 |
| Ice and towers of polygons, sky painted | 2,271 | 480 | 21,804 | 86.0 ms, 11.6 FPS | 130 | 82.6 |
| All of it polygons | 2,335 | 488 | 34,480 | 117.1 ms, 8.5 FPS | 141 | 110.8 |
| All, camera flying and banking behind a glider | 2,335 | 226 | 34,790 | 105.5 ms, 9.5 FPS | 131 | 97.2 |

- **Pixels set the pace, not triangles.** From the first to the third row a further
  pixel costs 2.28 us, close to the estimated 2 us of a unit on the SSI link.
- **The stream needs more than the film player's 64 KB** when polygons fill the picture. The
  first runs hung without a message; the test used 256 KB (`STREAM_BYTES`).
- **No clipping at the near plane:** a cell with a corner too near or too far outside is not
  drawn. 79 triangles were lost that way in the 200 flying pictures, 267 in those of the
  fixed cameras, some of them as visible gaps at the lower edge.
- **Not included:** the 68030 making up the battle and the landscape's matrices as it goes.
- **Checked:** all 800 pictures equal the simulator rig's in every pixel.

#### Gloamkeep, an indoor benchmark (`keep`, `keep_lit`)

A closed route of 118 m at 5 m/s through gatehouse, hall, library, chapel, cloister, armoury
and cellar. Nothing is a backdrop: 51,156 of 51,200 pixels come from polygons, on average. The
68030 has only a matrix per object to send, so a live version would cost little more
(not built). What an indoor world needs from this renderer:

- **A set of meshes per room** (`SETS`). It has all triangles of every room that can be seen
  from there, three to five of the 14 rooms and passages, and changes at the threshold.
- **Tiles as fine as the route needs.** The DSP drops a triangle with a corner nearer than
  0.63 m or more than 281 pixels right of the middle, and does not correct
  perspective. The tool starts with tiles of up to 4 m and halves those that would be missing or
  whose edge would bend by more than 5 pixels, over all pictures of the room. At most
  one pixel of a picture is missing.
- **Order by scaling.** Everything is seen from the eye, so an object made smaller and nearer by
  the same factor looks alike but sorts earlier: furniture 0.85, what hangs on a wall 0.93, a
  room behind a passage 1.02 per step. A carpet lying on the floor still failed (863 pixels in
  the worst picture); it is a part of the floor now. What is left is at most 30 pixels.
- **Light.** `keep` has 159 colour tables for 22 textures in two sizes, a level per tile.
  `keep_lit` has 2,017 pieces of wall as screen words, each with its own smooth light and soft
  shadows, in three sizes by distance: 11.2 MB of texels. It draws 38 ms faster, as a texel is one lookup and not two.
  At 13.6 MB the program did not start on 14 MiB, without a message.

- **Every picture has its own duration**, like the church's (`Scene.steps`): `keep` 162 pictures of 7 or 8 blanks, `keep_lit` 221 of 5 or 6.
  The tool tries the route at an even rate first. Fitted to Hatari's times a picture takes 125.3 ms, 0.0019 a span and 0.0235 a triangle that show
  (`keep_lit`: 89.3, 0.0012 and 0.0266), a cost model with an error of 5 ms, not a profile. Before, both had 148 pictures of eight blanks.
- **Only one map of cells** (`FILLED`). If every picture is drawn on all of the page, the map of what the last one touched says
  nothing, so the tables have only the map of what the new one hides. The tool finds this out by itself; it holds for the castle and the church.

**Checked:** all 162 and 221 pictures equal the simulator rig's in every pixel. In a recording (before the lens of 1.17) of the paced
programs every picture of a lap comes within one blank (`keep`) or two (`keep_lit`) of its planned time.

#### Sunfall Minster (`church`, 14 MiB)

A closed flight of 46 s through one church of 4,566 vertices and 5,690 triangles at its finest. At
most 1,144 and 939 of them are on the DSP at a time. Mesh, glass, textures and light
are computed by the tools; there is no backdrop. New against Gloamkeep:

- **Stretches instead of rooms.** Everything can be seen from everywhere, so the flight is cut
  into 14 stretches, each a set (`SETS`) of what shows there. Arches, piers, pews, chandeliers
  and pipes exist in a fine and a plain version, chosen by their distance.
- **Light by radiosity** (`bake_light.py`), painted into the texels. The windows are the lights: the sun is
  followed back through the coloured glass, and the glass itself shines into the room, more where the
  sun is on it. Then the surfaces light each other until less than 1 % changes: five bounces over
  160,000 patches of 20 cm, with 96 rays each (256 for the final light on the texels). Metal scatters
  half the light. Candles have soft shadows but only about a fifteenth of their first power: they had
  outshone the daylight, 0.43 to 0.21 on the altar's cross. Computed on the PC in linear light, on 8 cm cells. It costs the Falcon
  nothing but memory: 1,611 versions of 1,382 pieces, 6.0 MB of texels.
  The sun stands to the right of the choir, 37 degrees high. All windows on that side throw their picture into the
  church, in parallel, and those in the shade shine less. It first stood 12 degrees off the nave's axis, so only the choir's
  windows had an image on the floor. The baked patches agree with exact rays against all facets: 64.9 m2 of sunlit floor against 75.2, 62.7 of it the same; the
  rest are the masonry corners of the windows' rectangles, where the exact rays know no picture.
- **How fine a texture is** (`resolved`, `fitting`). For each surface and picture the tool measures how many
  pixels a metre of the texture covers, along both of its axes, so a wall seen at a slant gets narrow
  texels and not many. One version of a piece serves all stretches; where it is seen from far away there is
  one of half or a quarter the size. If the sum is more than there is room for, surfaces that few pixels show lose most.
  Before, the distance alone decided, texels were square, and every stretch kept its own, slightly different copy.
  Now `church` has one texel a pixel in 6.0 MB (6.2 with the lens before), where it took 10.2 MB for less. `Scene.close_fit` also packs the
  rectangles without gaps (`gapless`): 7.26 MB for 7.20 of texels, not 8.45.
- **Picture or mesh?** What stays flat is painted. The light is still computed with the real shape (`use`: "light" or "eye"):

  | Part | Now | Why |
  | --- | --- | --- |
  | Windows and the stone around them | one wall with a picture of both | was four strips and the glass: a span each in every row |
  | Ribs of the vault, the choir's shafts, ledges (only `church`) | painted with their shade | a few pixels wide, never seen from near by |
  | Organ pipes, candlesticks from far | a strip with round shade; three sides | |
  | Walls below the vault, over the arches | two to six wide triangles | were strips of 3 pixels a span |
  | Pillars from near by | one outline of core and shafts | the DSP also tried the core's faces behind the shafts |
  | Arches, pillars, pews, chandeliers, altar | mesh | one sees through or past them, and they move against what is behind |

  By the fitted cost model all geometry took 73.7 ms of a picture and now takes 55.4; at 640x216 103.0 and
  91.8, over every other stretch. Measured with the stream of that time, a picture of `church` went from 163.6 to 142.2 ms, one of
  `church_hires` from 368.6 to 353.6.
- **Every picture has its own duration** (`Scene.steps`, table `PD_STEPS`, `engine_step`). Pictures
  take 82 to 161 ms, and a fixed step would have to fit the slowest. The tool estimates each
  picture from its spans and triangles, places the pictures so that the camera's speed stays constant,
  and gives each the 4 to 8 blanks it needs (`timetable`). A film without `Scene.steps` is assembled as before.
- **What a picture costs.** Every one has the same 45,056 pixels, but 2,400 to 13,400 spans.
  Fitted to Hatari's times: 0.0050 ms a span, 0.0262 ms a triangle and 64.0 ms
  a picture. It is a cost model with an error of 5 ms, not a profile.
- **The stream buffer is sized by spans** (`Scene.covered`). Of a full picture the tool counts them: 5 units for a run in steps, 1 + n for a short
  one, 8 a triangle, and half a byte a span on top for rows that begin anew. In samples of 41 to 55 pictures of the castle and the church that is 1.00 to 1.17 times
  the real stream. Before, a rule by pixels gave a picture too little, and the program hung without a message.
- **Flat things hide what lies under them.** A step's top goes on only as far as the next step
  does not cover it: with whole slabs, up to 807 pixels of the hidden part were sorted before the upper one.
  Walls likewise end where a vault begins. At most 133 pixels of a picture are left in the wrong order; none is missing.

- **Perspective** (worked out on the PC on 2026-12-26 from every eighth picture of the flight, `church_hires` from every 16th or 28th; nothing built).
  How far a texel lies from its place, in screen pixels:

  | | Triangles that show | Spans | Cost model | Over 1 pixel | Over 2 | Over 4 |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: |
  | `church` as it is, edges bend by 5 at most | 374 | 7,134 | 109.5 ms | 30 % | 11 % | 1.7 % |
  | by 2.5 | 405 | 7,672 | 113.0 | 17 % | 3.5 % | 0.1 % |
  | not cut for perspective | 345 | 6,507 | 105.6 | 42 % | 26 % | 12 % |
  | the same, corrected every 32 pixels | 345 | 6,507 | see below | 2.5 % | 0.2 % | 0 |
  | `church_hires` as it is, 8 | 391 | 12,385 | 260.4 | 52 % | 28 % | 9 % |
  | not cut, corrected every 32 | 353 | 11,058 | see below | 1.3 % | 0 | 0 |

  Correction would save only 4 to 5 ms of cutting: most surfaces are small because they have to be, for the near plane, the order and the
  shapes. It would add about 4,350 units and 5,400 divisions a picture in the 74 triangles that need it (`church_hires`: 21,100, 14,300 and 110).
  Estimated from F030DOS's stand-in test (`games/uw/analysis/falcon-3d.md`): 5 to 25 ms more for `church`, whose DSP already sets the pace,
  and 10 to 45 for `church_hires`. In stills the difference is hard to see even where most pixels are off. Cutting finer is the cheaper way.

**Checked:** all 412 pictures equal the simulator rig's in every pixel, and a lap runs at its planned 8.96 a second. In the recording of a lap with the lens before
every one of 405 pictures came within five blanks of its planned time, 359 of them within three. 14.3 MB of tables did not start on 14 MiB,
12.0 MB did.

#### The church at 640x216 (`church_hires`, 14 MiB)

The same church with a way of five minutes: between the pews, through the arcade into one aisle, back
across the nave, up the other aisle past the pillars, along the choir's windows, below the vault to the rose. 216 interlaced lines are 2.75 : 1 on
a 4 : 3 monitor and save a sixth of the pixels of 256. Windows at the aisles' ends, hangings, candles, a font and a shrine
stand only here.

- **41 stretches**, 124 to 1,209 triangles each. 6,562 vertices and 7,950 triangles at its finest,
  at most 1,536 and 1,209 on the DSP. 1,127 pictures of 11 to 15 blanks (819 of 16 to 21 before).
- **Texels: 7.6 MB in 2,902 versions of 2,790 pieces, on average 0.66 texel a pixel along a line, for a tenth of the
  picture less than 0.30.** The first version of this film had
  coarse walls, a texel on five by five pixels. See "How fine a texture is" above.
- **The 68030 sets the pace**: it takes 247 ms to draw 138,240 pixels, the DSP and its link 189. Fitted to Hatari's times:
  218.7 ms a picture, 0.0024 ms a span and 0.0306 ms a triangle that show. A cost model with an error of 4 ms, not a
  profile. While the DSP set the pace, the triangles hidden behind the pillars had to be counted too; now they make no difference.
- **What lies near the eye** decides the way: a layer drawn at 0.87 of its distance is refused by the DSP from
  0.73 m on, not 0.63, and what is behind shows for a picture. The way keeps 1 m from the pillars.
- **Two buffers of 256 KB** (384 before): the longest picture streams 173 KB.
- **Memory**: program, tables and buffers take 14.12 MB. 14.35 MB still loaded on 14 MiB, 14.71 MB did not
  ("Program too large"). A picture has 1.3 KB of dust, 0.3 of matrices and 0.6 of cells. With 1,127 of them the program
  only fits because the second map of cells is gone (`FILLED`, 0.67 MB).

**Checked:** all 1,127 pictures equal the simulator rig's in every pixel, compared in 14 parts side by side
(`FILM_FIRST`). No pixel is missing; at most 205 of a picture are in the wrong order, slivers of mouldings before a pillar. In the recording
of a lap 95 % of the pictures come within 3.4 blanks of their planned time; only the program's first three take 20 blanks, and
that is caught up in the first 20 seconds. A lap takes 14 blanks longer than planned (0.09 %), as the player goes by the 200 Hz timer and the Videl's
refresh is a little faster than 50 Hz.

#### Limits and checks

**Limits**, checked by `Scene.check()` and `write()`: 3 T + 4 V words below X:$3EA9
from X:$0800 (with the larger rings $0C00 or $1000), at most 1,999 triangles at 312 rows, and depth within
2,048 buckets of 48 (`chase`, `frost`: 16, up to 327 m), or finer ones by `DEPTH`. The near plane is at 500 units; a film
puts a hidden object 30,000 behind the camera. The DSP program ends at P:$073B,
`WIDE` P:$076F, `LIVE` P:$0771, with `WINDOWS` P:$077A, `LIVE` and `WIDE` P:$07A8, of $07A9: `chase_hires` has one word left. The film player's stream buffers
have 64 KB (`WIDE`: 128) unless the tool sees that the fullest picture needs more (`STREAM_KB`,
castle and church: 128, `church_hires`: 2 x 128): too small a buffer hangs the program. `FILM_FIRST=n` lets a test begin with picture n,
so that a long film can be compared in parts side by side.

**Checked:** all pictures of `hoth` (200), `hoth_hires` (133) and `destroyer` (210), dumped in
Hatari, equal the DSP program's pictures in the simulator rig in every pixel, and
those draw no pixel twice. With the present meshes (2026-12-25) that holds again for all of `hoth`, `hoth_hires`, `destroyer`,
`keep` (162) and `keep_lit` (220, now 221), and for the live scenes as said above. 100 pictures of `frost`, and of both chases with the old ships, equal those of the program before the new
stream. For the castle and the church the rig also compared the old stream with the new one pixel by pixel: the same triangle and
the same texel everywhere (148, 148, 312 and 816 pictures). The rig's pictures of all films were also looked at.
In recordings of the paced programs (stream before) 198 of 199 changes of `hoth` come exactly every
fourth blank. The two at 640 columns hold six blanks, except for about four
pictures after each cut, which take ten to twelve.

**A finer walker does not pay** at 640x312. The game's next finer model, collapsed
to 1,302, 1,495 and 1,750 triangles (`WHITEOUT_DETAIL`), takes the DSP 124 to 143 ms
instead of 107. Side by side the difference is small, and gaps show at the leg
joints. The larger leg texture shows more and costs nothing.

## 2. Current measured baseline

**Films (2026-12-24), section 1.6.** On the release's renderer, Hatari only:
two walkers at 256x176 **63.7 ms / 15.7 FPS**, one at 640x312 **112.8 ms / 8.9
FPS**, a Star Destroyer at 640x256 **91.0 ms / 11.0 FPS**, the endless asteroid chase
at 256x136 **48.7 ms / 20.5 FPS** and at 640x256 **88.6 ms / 11.3 FPS**, the endless battle on the ice at 256x136
**53.2 ms / 18.8 FPS**. Every pixel a polygon: a castle at 256x200 **140.0 ms / 7.1 FPS**, with lit textures **101.3 ms / 9.9 FPS**, a
church at 256x176 **105.3 ms / 9.5 FPS**, and at 640x216 **258.1 ms / 3.9 FPS**. All unpaced.

**Release (2026-12-23), section 1.5.** The PS1 demo at 256x240, 330 steps on
Hatari `862b3eb6…`: **93.9 ms / 10.65 FPS** with music, **93.2 ms / 10.73 FPS**
without, down from 150.8 and 134.9 ms. No physical timing.

**Whiteout walkers (2026-12-23), section 2.8h.** Packed spans in every backdrop
build: 165.1 ms (one walker, 256x224) to 447.7 ms (two, 640x400).

**Current 640x400 T-Rex trail (2026-12-12), section 2.8g.** The 6.6m scene
on Hatari `07e3c713…` measures **458.9 ms / 2.18 FPS** over 160 unpaced
samples, down from 483.7 ms on the same emulator. Fixed-seed gestures
measure **462.3 ms / 2.16 FPS**, down from 487.3 ms. No physical timing.

**Other builds and the older trail (2026-11-23), section 2.8f.** Same pipeline and
picture; the span-stream share is 256 in every build. This is the optimum on the
fork's Falcon bus model (Hatari `b2d65b04…`), where the 68030's ST-RAM
and Videl costs moved the balance to the DSP. On that binary, cycle-exact
with Videl contention, the results are:

- the diagnostic build: **354.3 ms / 2.82 FPS**, against 426.9 ms at share
  184;
- the T-Rex trail: **391.8 ms / 2.55 FPS**, against 512.3 ms at 188;
- the 640x400 build without backdrop: **816.9 ms / 1.22 FPS**, against
  1043.0 ms at 176.

These figures are not comparable with the earlier binaries' figures below.

**Baseline before it (2026-11-21): section 2.8e.** Exact shortenings of
DSP per-triangle code (2.8c) and a parallel-move pass over it (2.8e), same
pipeline and same picture. On the cycle-exact profile with Videl contention
the diagnostic build measures **317.9 ms / 3.15 FPS** at share 184 (348.5 at
168 before 2.8c) and the trail build of 6.6i **323.4 ms / 3.09 FPS** at share
188 (352.4 at 164). Not re-measured after the change: the MMU-ledger profile,
the release timing copy and the 640x400 pair without the backdrop; their
figures below are 2.8a's.

**Baseline before it (2026-11-19): section 2.8a.** The pipeline is
7.4h's; the host now assembles the next chunk's list ahead of the hand-over
and services the DSP during the framebuffer clear, and the span-stream share
is 168 (176 at 640x400). On Hatari `c5d5bf34` the diagnostic build measures
**348.5 ms / 2.87 FPS** on the cycle-exact profile with Videl contention and
**339.2 ms / 2.95 FPS** on the MMU ledger, the release timing copy
**349.0 ms / 2.87 FPS** and **339.3 ms / 2.95 FPS**, and the 640x400 pair
**590.5 ms / 1.69 FPS** and 562.4 ms / 1.78 FPS, at an identical picture. The
stage figures quoted from 7.4h and 6.6a below are the ones before it.

**Baseline before it (2026-11-18): section 7.4h.** The draw-order
pipeline with the span-and-offset stream of 7.4g is the default: the DSP walks
the rows and pixels of 160 of every 256 qualified-opaque triangles and streams
spans and texel offsets over SSI/DMA. On Hatari `c5d5bf34` the diagnostic
build measures **365.3 ms / 2.74 FPS** on the cycle-exact profile with Videl
contention and **351.8 ms / 2.84 FPS** on the MMU ledger, and the release
**366.8 ms / 2.73 FPS** and **353.1 ms / 2.83 FPS**, over the 265-frame
prefix, with all 512 frame hashes identical to the reference. The plain
draw-order pipeline (`TREX_PLAIN_ORDER`, section 4.1g) measured 540.9 ms and
363.1 ms on the same two profiles. An opt-in 640x400 interlaced pair (TOS's
own true-colour RGB mode, rendered in full, 14 MiB of ST-RAM; section 6.6a)
measured **681.7 ms / 1.47 FPS** and **613.1 ms / 1.63 FPS**, with the band
delta clear marked by the DSP (sections 2.5b and 2.5c) 648.3 and 583.5 ms,
and after its viewing-distance, brightness, light and aspect tuning (6.6a)
**616.4 ms / 1.62 FPS** and **561.7 ms / 1.78 FPS**; it is not the default. Everything below this paragraph in
section 2, and every section outside 4.1e-4.1g and 7.4g-7.4h, was measured on
the previous index-order pipeline, which `TREX_LEGACY_OT` still builds and
which measures 599.7 ms and 425.7 ms. No physical Falcon has run either
draw-order default. Section 2.8 profiles the DSP side of both stream builds:
it spends 22% of a default frame and 36% of a 640x400 frame waiting -- on the
SSI transmitter, and on the host between chunks -- not computing.

**Previous baseline of the index-order pipeline (2026-09-06): section 2.4m.** The
diagnostic measures **433.7 ms / 2.31 FPS**, and the release **431.1 ms /
2.32 FPS**, on corrected-clock Hatari over the same 265-frame prefix. The
prelight pass now retains the visibility verdict computed while the CPU
rasterizes the previous frame. Earlier tables below are measurement history,
including their original mesh, clock and layout assumptions. These new
figures are emulator measurements; section 2.7's physical-Falcon timing
remains the hardware baseline until the revised build is measured there.

The current diagnostic baseline is the prelight build of section 2.4k --
frame-ahead lighting in the FINISH window over two-word packed normals, on
top of 2.4i's normal-light cache, 8.2b's direct unpack and 2.4j's object-space
lights -- measured over the fixed 265-frame prefix on the corrected DSP-clock
Hatari described in 2.4g:

| Stage | Time per frame | Share of frame |
|---|---:|---:|
| DSP set_frame | 13.2 ms | 2.9% |
| DSP triangle setup/readback and packet build | 186.5 ms | 40.6% |
| Framebuffer clear | 14.6 ms | 3.2% |
| Ordering Table insertion | 2.5 ms | 0.5% |
| Software span rasterizer | 242.5 ms | 52.8% |
| **Total** | **459.6 ms / 2.18 FPS** | **100.0%** |

The frame-100 framebuffer remains byte-identical to the recorded diagnostic
checkpoint `d89958b3…3d16`, and the whole 483-frame choreography-plus-hold
hashes identically to the previous build (2.4k).  Relative to the immediately
re-run 498.2 ms control, 39.4 ms of the 38.6 ms saving lands in DSP
readback/packet build and the rasterizer moves +1.0 ms of host layout.  The
two-byte timing copy of `TREX.TOS` measures **457.1 ms / 2.19
FPS**.  These are corrected-Hatari emulator measurements, not physical-Falcon
timings.

What the DSP spends that stage's time on is now divided.  Section 2.4l's
per-phase ladder measures the DSP's per-triangle body over the whole mesh at
**130.4 ms** of compute above transport, and inside that:

| BUILD phase | Time per frame | Share of the 130.4 ms |
|---|---:|---:|
| `make_triangle_span`, `span_div` included | 70.1 ms | 53.8% |
| `make_triangle_area` and the backface cull | 22.3 ms | 17.1% |
| The chunk loop, kill test and index unpack | 13.3 ms | 10.2% |
| The eighteen-word record pack | 11.2 ms | 8.6% |
| `make_triangle_bbox` and the screen cull | 6.3 ms | 4.8% |
| `make_triangle_zkey` | 5.1 ms | 3.9% |
| The prelight fetch and nibble unpack | 2.1 ms | 1.6% |

Those phase figures each carry the cost of the ladder guard that gated them;
2.4l's control arm prices the whole instrument at ~2 ms/frame, which puts the
guard-free compute at 128.1 ms.  This is a freestanding measurement of the
phases, not a decomposition of the 186.5 ms stage itself -- the stage also carries the record transport and the
host's unpack, and the real BUILD pipelines its chunks where the ladder does
not.  Read it as what each phase costs the DSP, which is what decides where
DSP-side work is worth doing.

The table below is the previous baseline, 2.4i's normal-light-cache build,
retained because sections 2.4i-2.4j and 8.2b are measured against it:

| Stage | Time per frame | Share of frame |
|---|---:|---:|
| DSP set_frame | 13.2 ms | 2.5% |
| DSP triangle setup/readback and packet build | 252.1 ms | 47.9% |
| Framebuffer clear | 14.6 ms | 2.8% |
| Ordering Table insertion | 2.5 ms | 0.5% |
| Software span rasterizer | 243.8 ms | 46.3% |
| **Total** | **526.6 ms / 1.90 FPS** | **100.0%** |

Relative to the immediately re-run 534.2 ms baseline below, all 7.7 ms of
that stage saving landed in DSP readback/packet build; the rasterizer was
identical to the tick.

The release now keeps the occlusion implementation compiled in but defaults it
to disarmed, following 2.4h's measured +3.5 ms net loss at the current yield.
(Since 4.1g that describes the legacy release only: the default DSP image no
longer assembles the sweep.)
With the light cache and that default, the layout-identical two-byte timing
copy of `TREX.TOS` measures **525.5 ms / 1.90 FPS** over the same 265 frames
(251.8 ms packet stage, 242.8 ms rasterizer).  The two changes together remove
11.0 ms from the previously recorded 536.5 ms release.  Its frame-100 dump hash
changes because the release-only FPS digits now show the faster rate; the
diagnostic build without that overlay is the byte-identity correctness gate.

The deprecated reduced-mesh LOD, its generator and its generated assets were
removed in the full-mesh-only revision. The maintained frontend now always
embeds the original 2,724-triangle O3D and its full sidecars; there is no mesh
selection define or build target. References to LOD measurements later in this
file are retained only as labelled historical results and must not be read as
current build or release options.

No new performance result is claimed for removing that selection code. The
last reproducible full-mesh diagnostic measurement is the first 265 frames of
the extracted 274-frame automatic sequence, run in Hatari with the corrected
TMD byte order, negative-area front-face rule, the 240x224 render target and
its `focal_x=746`/`focal_y=933` projection, the source light model, span-start
sub-pixel prestep, shade floor and jaw vocalisation envelope. It is the former
`trex_m68030_fullm` configuration; after this revision, `make trex_m68030`
builds the same full-mesh diagnostic configuration. The release adds its
prepass/FPS options, so this table is not a release timing claim -- **the
release itself is now measured separately in section 2.4e: 511.2 ms /
1.956 FPS**, 4.8 ms behind the diagnostic build.

These are emulator timings, not a cycle-accurate benchmark and not a
measurement on physical Falcon030 hardware. **Section 2.4a is the bound on how
far they may be read**: the core that produced them charges bus traffic and IO
wait states but no instruction execution time at all, which makes the
bus-dominated stages the trustworthy ones and the arithmetic-heavy rasterizer
the least trustworthy. No figure in this document has ever been taken on a
Falcon.

**The current baseline is 506.4 ms / 1.975 FPS**, corrected emulator, after
sections 3.10 and 3.11. Every figure in this document except 2.4b, 2.4c, 2.4d,
3.10 and 3.11 was taken on a stock Hatari that ran the DSP at twice a Falcon's
clock (2.4a).

| Step | Frame | FPS |
|---|---:|---:|
| Corrected-clock baseline, as measured (2.4c) | 535.7 ms | 1.867 |
| + word CLUT data-cache phase 128 (3.10) | 532.6 ms | 1.878 |
| + unpack writes into the packet (3.11) | **506.4 ms** | **1.975** |

The table below is the corrected baseline **at the shipped-then layout**,
`OPAQUE_CLUT_PHASE = 0` and the copying builder: **535.7 ms / 1.867 FPS**.
Sections 2.4c and 2.4d were all measured there and remain internally consistent
pairs; the two changes above move the rasterizer by -3.1 ms and the packet
stage by -25.2 ms respectively when placing any of them against the shipped
binary.

Re-measured on the corrected emulator, the same binary reads
**535.7 ms / 1.867 FPS**, and the whole difference from the stock ledger lands
in one stage:

| Stage | Corrected time per frame | Share of frame |
|---|---:|---:|
| DSP triangle setup/readback and packet build | **260.40 ms** | 48.6% |
| Rasterizer (row/span walk, per-packet setup, pixel loops) | 244.61 ms | 45.7% |
| Framebuffer clear | 14.58 ms | 2.7% |
| DSP set_frame | 12.90 ms | 2.4% |
| Ordering Table insertion | 2.78 ms | 0.5% |
| **Total** | **535.7 ms / 1.867 FPS** | **100.0%** |

The packet stage is now the largest item in the frame, and section 2.4c splits
it: ~173 ms exposed DSP compute, ~73 ms host CPU work, 14.2 ms host-port wait
states. Read the stock-clock table below for the rasterizer decomposition,
which the correction does not touch, and 2.4c for anything about the packet
stage, the wire or the optimization ranking.

The stock-clock table, retained because the rasterizer split is still current
and because the rest of this document is written against it:

| Stage | Time per frame | Share of frame |
|---|---:|---:|
| DSP triangle setup/readback and packet build | 185.7 ms | 40.4% |
| Raster row/span walk | 113.4 ms | 24.7% |
| Raster per-packet setup | 68.3 ms | 14.8% |
| Raster pixel loops | 62.2 ms | 13.5% |
| Set-frame send, clear, OT and rounding | 30.4 ms | 6.6% |
| **Total** | **460.0 ms / 2.17 FPS** | **100.0%** |

**This table was taken with the DSP running at twice Falcon speed.** The
emulator that produced it grants the DSP56001 four clocks per emulated 68030
clock instead of two; section 2.4g is the re-measurement on a corrected build
and puts the same binary at **534.2 ms / 1.87 FPS**, with all 84.5 ms of the
difference in the DSP/packet row and the rasterizer rows unmoved. Read the
shares above as obsolete — on the corrected model the transport stage is 48.6%
of the frame and the rasterizer 45.7%.

The frame-100 framebuffer checkpoint was byte-identical to the recorded
full-mesh hash `d89958b3…3d16`; it still is on the corrected emulator, which
changes timing and not output. This is an emulator result, not a physical
Falcon030 timing. The former LOD shipping result, 319.8 ms / 3.13 FPS, is
historical and no longer describes a buildable configuration.

The full 2,724-triangle mesh moved from **763.8 to 488.8 ms** in section 3.9's
instruction-cache series (1.31 to 2.05 FPS) at byte-identical output. Section
8.2a then recorded the 460.0 ms diagnostic baseline after 3.9b/3.9c.  **Both
are stock-clock figures** and neither is the current baseline: 2.4g's clock
correction adds about 74 ms to the same binary, and the table at the top of
this section -- 526.6 ms / 1.90 FPS -- is what the current build measures.
The series' *gains* survive the correction because they are rasterizer gains
and the DSP clock is not a term in the rasterizer; its absolute totals do not.

The following 475.2/517.3 ms discussion is retained as the historical
reduced-mesh measurement timeline, not as a current baseline. Section 3.8's
full-mesh one-byte A/B remains the authority on the opaque path's measured
-27.8 ms effect; the retired LOD gate is no longer a supported comparison.

Two changes separate this table from the 528.5 ms one it replaces, and only
the second is in this document's usual sense an optimization:

**The camera moved back** (`PS1_VIEWPOINT_Z` 2000 to 9000, plus the
post-frame-273 turntable). That is choreography, not performance work, and it
was never re-tabulated: re-measured over the same 0-263 prefix, the build
before the render-target change runs **498.2 ms / 2.01 FPS** at 41,533 pixels
per frame. That is the reference the row below is measured against, not the
528.5 ms table.

**The 240x224 render target** (section 6.6) then removed 20% of the pixels
without changing what the display shows, since the 256-pixel Videl mode is
exactly that much wider per pixel:

| Stage | HEAD, 300x224 | 240x224 | Delta |
|---|---:|---:|---:|
| DSP set_frame | 12.8 ms | 12.8 ms | 0.0 ms |
| DSP readback + packet build | 114.0 ms | 112.7 ms | -1.3 ms |
| Framebuffer clear | 18.0 ms | 14.6 ms | -3.4 ms |
| Ordering Table insertion | 1.7 ms | 1.4 ms | -0.3 ms |
| Software span rasterizer | 351.3 ms | 333.2 ms | **-18.1 ms** |
| **Total** | **498.2 ms** | **475.2 ms** | **-23.0 ms (-4.6%)** |

Written pixels fall from 41,533 to 33,173 per frame — 79.9%, the width ratio
to within rounding — and the clear follows the target at 81.1%. Both of those
are unambiguous. The rasterizer's -18.1 ms is not: it is only -5.2% for a -20%
pixel count, and it sits inside the layout band measured immediately below. If
anything it says the per-pixel term is not what dominates the rasterizer at
this coverage. Frame 263 links 644 packets against 670 — the horizontal
squeeze collapses a few more edge-on slivers to zero screen area, where the
DSP's area test drops them. This is the one change in this document that is
not output-preserving by construction — the image is resampled, not
reproduced — so its gate is the geometric one in section 1, not `fb.res` byte
identity.

**Eight bytes of text moved the rasterizer by 28.1 ms.** Removing the dead
`Logbase` call from `gpu_open` — an XBIOS call whose result nothing read any
more — re-measured the same source at **503.7 ms**, with `fb.res`
byte-identical, the same 33,173 pixels and the same 644 packets: DSP set_frame
13.0, readback 112.5, clear 14.6, OT 1.8, rasterizer **361.3 ms**. That is a
5.9% frame regression from deleting eight bytes. The call is therefore kept,
with a comment saying why, and the table above is the shipped binary (`cmp`
against the measured `.TOS`).

This one is not explained by the mechanism roadmap item 16 closed. The raster
state cells, the packet buffer and the OT nodes are all anchored with an
absolute `cnop 0,256`, so an eight-byte text change cannot move their cache
phase; the render target is pinned to 4 KiB; and forcing `rasterize_packet`
to four different offsets inside a 256-byte boundary measured flat to the
tick. Something outside all three still carries 28 ms, so item 16's "the
rasterizer's entire layout sensitivity lives in the raster state cells" holds
for data phase and not for this. The practical rule until it is bounded: in
this program there is no such thing as a layout-neutral cleanup — measure the
ones that only remove code too.

The rest of this section is the history behind the 528.5 ms table, measured at
the 300x224 render target and the z=2000 camera of its time: the stage figures
and the per-frame pixel counts in it are that epoch's, not the table's above.

Against the flat
428.1 ms epoch the cost decomposes by measurement: the interpolation itself
is **+8.1 ms** (one-byte gouraud_enabled A/B in one binary; +5.0 ms on the
gate prefix), the corner-lighting protocol -- three rotations and light
sums per survivor, chunk UV shipping, four level divisions, the 18-word
record -- adds ~32 ms to the readback stage, and ~60 ms is layout phase
the record growth exposed: pinning the preshaded CLUT banks recovered the
gate prefix completely and 17 ms of the full prefix (roadmap item 16 --
its suspect is CONFIRMED), the texture pages' phase is the measured-open
remainder.  The flat path stays selectable (gouraud_enabled=0: 520.4 ms /
1.92 FPS, same binary).  The previous epochs remain below for
comparability; the full-mesh figures predate Gouraud. The detailed
reduced-mesh experiment has been removed from the repository and is no longer
a supported configuration. The contemporary full 2,724-triangle build
measured **601.6 ms / 1.66 FPS** over the identical prefix with stages
21.9 / 114.4 / 17.8 / 2.2 / 445.0 ms. The present
stage reads 0.0 ms because there is nothing left to time: the renderer draws
into the screen buffer that is not on display and the frame ends by writing
three Videl base registers (section 6.5). The rasterizer
consumes the DSP's validated span-setup record (sections 4.1b-4.1d), the
record travels packed at fourteen words, and the chunk protocol pipelines DSP
chunk N+1 against host unpack of chunk N. `span_validate_enabled` defaults off
and remains the on-demand field-for-field regression gate.

Two epoch breaks separate this table from the previous 784.9 ms baseline:

**The jaw animation changed the geometry.** Feeding the source vocalisation
envelope to morph target 4 moves real vertices, so coverage and survivor mix
shifted: 77,301 written pixels per frame against 77,853 before, and the
pre-series binary re-measured 742.7 ms instead of 784.9 over the identical
prefix.  The difference is choreography and layout, not an optimization, and
**742.7 ms is the reference** the rasterizer series below is measured against.
The `fb.res` checkpoint also moved from frame 0 to the frame-100 close-up by
its data value -- an order of magnitude more covered pixels makes it the
stronger byte-identity gate; `cmp -l` confirmed the one-byte binary change.

**The rasterizer micro-optimization series** (section 3.6) then removed
140.5 ms of rasterizer time at exactly equal output:

| Stage | Before series | After | Delta |
|---|---:|---:|---:|
| DSP set_frame | 21.7 ms | 21.9 ms | +0.2 ms |
| DSP readback + packet build | 114.9 ms | 114.4 ms | -0.5 ms |
| Clear + OT + present | 20.3 ms | 20.0 ms | -0.3 ms |
| Software span rasterizer | 585.5 ms | 445.0 ms | **-140.5 ms** |
| **Total** | **742.7 ms** | **601.6 ms** | **-141.1 ms** |

That is 1.35 to 1.66 FPS, +23%, with the 20,407,685-pixel write count equal
to the last pixel and the frame-100 dump byte-identical across every step of
the series.  The stages the series never touched moved by at most 0.5 ms,
the stage-stability section 2.1 predicts for them.

Two corrections of this revision are a measurement epoch break of their own, and
both change the image far more than they change the timings:

| | Before | Isotropic projection + working OT |
|---|---:|---:|
| Software span rasterizer | 596.9 ms | 643.2 ms |
| **Total** | **777.4 ms** | **826.0 ms** |
| Written pixels per frame | 56,358 | 77,853 |
| FPS | 1.29 | 1.21 |

The +48.6 ms are bought, not lost. `focal_x` and `focal_y` are now equal
(section 1): the Falcon's square pixels made the previous 625/933 an anamorphic
squeeze that rendered the model 1.49x too tall, and removing it widens the
animal by 49%, hence 38% more written pixels. The rasterizer grew only 7.8%
against those 38%, which puts most of its cost in per-span and per-triangle
work rather than per-pixel. The Ordering Table fix (section 6.2) costs
essentially nothing — 2.5 to 2.8 ms of insertion — but restores depth sorting
for frames 0..125, which had none at all.

The source light model of the following revision changed nearly every pixel of
the image and cost nothing measurable: 826.0 ms before, 821.8 ms after over the
same prefix, at identical pixel and packet counts. Three lights with per-light
clamping replace one white light, and the brightness level the DSP sends now
carries a two-bit colour class alongside it, which selects among 64 preshaded
CLUT banks per page instead of 16. The pixel loop never learns about any of it.
Section 4.4 has the derivation and the one deliberate deviation from the source
data.

The texture-accuracy fixes of an earlier revision are a separate epoch break.
Both builds were re-measured over the identical 0-263 prefix for this table;
the previous one reproduced its recorded 711.7 ms exactly, which is what makes
the comparison usable:

| Stage | Before | With prestep + shade floor | Delta |
|---|---:|---:|---:|
| DSP animation/transform/project | 20.5 ms | 21.0 ms | +0.5 ms |
| DSP triangle/readback/packet build | 108.5 ms | 108.9 ms | +0.4 ms |
| Clear + OT + present | 50.8 ms | 50.2 ms | -0.6 ms |
| Software span rasterizer | 531.5 ms | 596.9 ms | **+65.4 ms** |
| **Total** | **711.7 ms** | **777.4 ms** | **+65.7 ms (+9.2%)** |

That is 1.41 down to 1.29 FPS. The whole cost is the span-start sub-pixel
prestep: the row loop advances U/V from the un-snapped chain position to
`ceil(xl)` with two 64-bit multiplies, on every row of every packet. The other
two fixes are free -- the shade floor runs once per CLUT entry while the
preshaded banks are built, and the per-word host-port handshake (section 2.1)
replaces an XBIOS trap with inline polling, which is if anything slightly
cheaper.

A gradient-gated prestep -- skip the correction when both U/V gradients stay
below one texel per pixel -- was built and measured over the same prefix:
775.4 ms, only 2.0 ms cheaper, and it loses 52 of the corrected pixels again.
Even in the close-ups most packets still exceed a texel per pixel, so the gate
almost never fires. The unconditional version is what is in the tree.

What the fixes buy is texture accuracy, not pixel count: over the whole prefix
they add just 124 written pixels. The effect concentrates where the model is
small and heavily minified. At frame 0, 70 pixels that were stored as pure
black -- shade level 0 crushing a dark texel's three channels to zero, on a
black background indistinguishable from a hole in the mesh -- are now filled,
and 1,484 of that frame's ~3,650 pixels sample a different, geometrically
correct texel.

The corrected face rule was the previous revision's epoch break; both columns
of the following table predate the texture fixes above.  Over the identical
0-263 prefix, changing the DSP branch from the erroneous positive-area rule
to the negative-area PS1-view rule changed the measured stages as follows:

| Stage | Wrong back faces | Correct front faces | Delta |
|---|---:|---:|---:|
| DSP animation/transform/project | 20.5 ms | 20.3 ms | -0.2 ms |
| DSP triangle/readback/packet build | 113.9 ms | 108.8 ms | -5.1 ms |
| Clear + OT + present | 50.4 ms | 50.5 ms | +0.1 ms |
| Software span rasterizer | 637.8 ms | 531.7 ms | **-106.1 ms** |
| **Total** | **822.9 ms** | **711.7 ms** | **-111.2 ms (-13.5%)** |

That is 1.22 to 1.41 FPS, about 15.6% more frames per second.  Average written
pixels are effectively unchanged (56,320 versus 56,358), and frame 263
actually has more survivors (997 versus 1,065).  The rasterizer improvement is
therefore not a simple triangle/pixel-count saving: the selected faces have a
different span and transparent-texel work mix, neither of which the current
counter measures separately.  The delta is far above the roughly 20 ms layout
noise floor, but should not be attributed more narrowly without a visited-
pixel/span counter.

The earlier aspect check predates this culling correction: the literal
`focal_x=469`, `focal_y=933` run measured frames 0-260 at 784.0 ms/1.28 FPS and
44,767 writes, while the then-current X=625/back-face run measured 822.9 ms /
1.22 FPS and 56,320 writes.  It still bounds the visible-width cost at about
5%, but neither timing is the current renderer baseline.

One earlier apparent multi-second collapse is explicitly invalid and must not
be used as a baseline: the M68030 initially read the PS1 TMD base vertices as
big-endian words. They are little-endian, so the DSP received nonsensical
coordinates and the rasterizer covered enormous invalid triangles. Byte-
swapping each TMD component before sign extension restored the mesh and the
timings above.

Other measured values:

- 1,078 DSP packets and Ordering Table nodes in frame 263; all 2,724 triangles
  enter the culling path and survivor count varies with choreography,
- 77,853 framebuffer pixel writes per frame on average, painter's overdraw
  included,
- DSP state: open, face normals uploaded,
- video mode: active — the 256x224 true-colour Videl mode of section 6.6,
- DSP free memory reported by the run: 16,040 X words and 16,127 Y words.

The pixel-write counter counts texels actually stored after span coverage and
texture-transparency tests. It is not the number of span pixels visited;
transparent samples still consume rasterizer work without incrementing it.

### 2.1 How to compare two configurations

Several properties of this benchmark make naive before/after comparisons wrong
by far more than most changes are worth. All of them were found the hard way.

**Compare equal frame counts.** `make run_trex_headless` is bounded by VBLs,
not by rendered frames, so a slower build completes fewer records. The exact
sequence is 274 nonuniform shots: distant opening frames are cheap and the
face close-ups are expensive. Compare the same prefix or one complete
274-frame cycle. `render_stats.res` is rewritten after every completed frame,
so its frame count is the authority.

**A working build can be one unrelated edit away from deadlocking.** TOS 4.02's
`Dsp_BlkUnpacked` tests TXDE once and then `DBF`s straight back onto the write
instruction (`$e05176`-`$e05182` in ROM), so it blasts a whole block at CPU
speed. The DSP56001 host port is a single register: a word written while TXDE
is clear overwrites the one the DSP has not fetched yet, and that word is gone.
Any command whose DSP-side loop does real work between two reads can lose one.
The animation target loop, with its Q12 multiply-accumulate per component,
does: the host-port trace shows target 7 sending 36 deltas, the DSP receiving
35, and the value at index 25 replaced by the one at index 26. The DSP then
waits for a word that never arrives while the host waits for the reply.
Whether the race is lost at all is cycle-exact, so it moves with layout -- the
build before this revision survived it, the same build with 16, 48, 78 or 128
bytes of unused padding added to the text section deadlocked on animation frame
1, and 2 or 256 bytes were fine again. The animation transactions therefore
poll the port per word (`dsp_block_handshake`) instead of calling
`Dsp_BlkUnpacked`. The bulk mesh/index/UV uploads and the chunk protocol still
use the XBIOS call: their DSP-side loops only store or emit words and win the
race by a wide margin.

**Do not change binary layout to disable a feature.** Commenting out a call is
not a neutral edit: dropping the four bytes of one `BSR` shifts everything after
it, and that moved the rasterizer by 78 ms per frame — an order of magnitude
more than the feature under test. Use a data flag instead, such as
`lighting_enabled`, and verify with `cmp -l` that the two binaries differ only
in that longword.

**The sensitivity is data placement, not the instruction cache.** This was
originally attributed to the 68030's 256-byte instruction cache. That is at
most a small part of it. Forcing `rasterize_packet` to offsets 0, 64, 128 and
192 within a 256-byte boundary, with everything else identical, measures
1340.5, 1340.3, 1340.5 and 1340.5 ms — flat to the tick. What actually moves
the number is where `framebuffer` and `depth_buffer` land: adding a buffer
above them and shifting them by 21,800 bytes cost 78 ms per frame at unchanged
pixel and packet counts.

Both are therefore now pinned with `cnop 0,4096` immediately before
`screen_buffer_raw`, so the render targets keep a fixed page offset no matter
what changes size above them. That recovered 61 ms of the 78. A residual of
about 17 ms per frame survives the pinning and is not yet explained; treat any
rasterizer delta below roughly 20 ms per frame as noise unless the pixel loop
itself changed.

One candidate for that residual is measured and eliminated: `FRAMEBUFFER_BYTES`
is a multiple of 256, so framebuffer and Z-buffer share their low eight address
bits and could in principle fight over the 68030's sixteen direct-mapped
data-cache lines. A 128-byte de-phasing pad between them changed the rasterizer
by 0.7 ms — nothing. The conflict that matters is not framebuffer-versus-Z;
the CLUT and texture reads, which sweep the whole cache every few pixels, are
the more plausible suspect but are not yet isolated.

**Compare stages, not totals.** The rasterizer is 75% of the frame and carries
all of that layout noise. A change that only touches the host-port path is best
judged on the readback/packet-build stage, which is stable to about 0.2 ms
across layouts.

**The `fb.res` byte gate is per render-target size.** Dumps are
`SCREEN_WIDTH*SCREEN_HEIGHT*2` bytes — 107,520 since the 240x224 target,
134,400 before it — so a checkpoint captured under a different geometry can
only be compared after both are converted and rescaled to a common displayed
width, never byte-for-byte. `tools/fb2png.py` rejects a dump whose length does
not match its own `W`, because the old length passes a `>=` test and converts
to a silently sheared image.

Applying these rules, over 64 frames (two full revolutions) from binaries
differing in exactly one byte. This table predates the render-target pinning,
so its absolute rasterizer figure is 1,293.8 ms rather than the 1,310.5 ms in
section 2; the delta it reports is unaffected, because both binaries in it
share one layout:

| Stage | Lighting off | Lighting on | Delta |
|---|---:|---:|---:|
| DSP set-frame | 6.2 ms | 6.6 ms | +0.4 ms |
| DSP readback and packet build | 125.9 ms | 128.6 ms | +2.7 ms |
| Framebuffer and Z-buffer clear | 51.0 ms | 51.2 ms | +0.2 ms |
| Ordering Table insertion | 2.3 ms | 2.3 ms | 0.0 ms |
| Software rasterizer | 1,293.8 ms | 1,293.8 ms | **0.0 ms** |
| Present | 30.2 ms | 30.1 ms | -0.1 ms |
| **Total** | **1,509.8 ms** | **1,512.8 ms** | **+3.0 ms (+0.20%)** |

Both configurations write the same 17,072 pixels and link the same 752 packets.
The rasterizer figure is identical to the tick, which is the whole point of the
preshaded CLUT banks: the pixel loop does not know that lighting exists. The
entire cost of flat shading is **+0.20% of the frame**, spent on the DSP side.
**Superseded — see 2.4h.** That is the flat-shading, reduced-mesh epoch. On the
current build, at the corrected DSP clock, the same one-byte `lighting_enabled`
A/B measures **+52.0 ms, 9.7% of the frame**, essentially all of it on the DSP
readback stage.

**Viewing runs versus measurement runs.** `make run_trex` starts
`TREX_RUN.TOS`, assembled from the same source with `-DTREX_RUN`: both
capture flags are zero, so the frame loop performs no GEMDOS traffic and only
a keypress exit writes one final `render_stats.res` through `trex_shutdown`.
The conditional keeps the same `dc.l` sizes on both branches. **Corrected
2026-11-18:** the binary is no longer layout-identical to the measured one.
`-DTREX_RUN` now also drops `trex_shutdown`'s final `bsr
trex_write_render_stats`, and those four bytes shift everything after them:
`cmp -l` reports 4,097 differing bytes between `trex_m68030.tos` and
`trex_run.tos` (4,186 for the 640x400 pair). Timings in this document
therefore do not carry over to a viewing build byte for byte; take none
from it.  Measurement and
regression runs keep using `TREX_M68.TOS`, whose per-frame stats flush is
what makes interrupted runs comparable in the first place.

### 2.2 Per-frame processor utilization

The current timers measure pipeline stages, not independent CPU and DSP cycle
counters. Any internal split below is therefore a cost model unless explicitly
labelled as a Hatari stage measurement.

For the 475.2 ms / 1,600-triangle build of its epoch the narrowest reproducible
critical-path split was as follows.  Section 3.9 has since taken that build to
319.8 ms, essentially all of it out of the rasterizer row; the DSP and
host-port rows are untouched by it.  The split's structural conclusion is
stronger now rather than weaker, because the M68030-only share fell while the
transport share did not -- the frame is now 34.3% packet stage against 21.5%
before, and the cross-frame window the DSP hides in shrank with the
rasterizer:

| Requested component | Current wall time | Status |
|---|---:|---|
| DSP animation run | **0.0 ms visible** | DSP work is cross-frame-hidden inside the 333.2 ms raster window; the 12.8 ms animation stage is send PIO |
| Host-port data transfer | **about 45.6-45.9 ms** | 12.8 ms measured animation PIO plus 32.8-33.1 ms triangle-wire model |
| DSP triangle run | **not separately observable; at most part of 79.6-79.9 ms** | overlaps chunk N's host unpack/packet build and the first clear |
| M68030 record unpack + packet build | **not separately observable; shares the same 79.6-79.9 ms** | residual of the 112.7 ms mixed triangle stage after its wire model |
| M68030 software rasterizer | **333.2 ms** | measured Hatari stage |
| M68030 clear + OT + timer rounding | **16.5 ms** | 14.6 + 1.4 + 0.5 ms measured |
| **Frame** | **475.2 ms / 2.10 FPS** | Hatari, not physical Falcon030 |

The triangle-wire model follows the shipping protocol, rather than the stale
three-word BUILD shorthand: 1,600 UV pairs plus three header words per 32-face
chunk are 3,350 input words; fifty BUILD acknowledgements are 100; up to fifty
GET commands and their reply headers are 150; and 599.6 average survivors at
18 words each are 10,793. That is 14,243-14,393 words depending on fully culled
chunks, or 32.8-33.1 ms at the historical 2.3 us/word calibration. Adding the
measured 12.8 ms animation PIO gives the transfer line above.

The two 79-ms entries are one shared residual, **not two costs to add**. A DSP
busy-time counter or a CPU-side no-unpack hardware probe is required to divide
them. The pre-pass's separately measured 15.2 ms proves that substantial DSP
geometry work fits inside the cross-frame window; it does not identify how
much of the shipping mixed stage is DSP time. Likewise, the transfer estimate
does not apply to section 7.3a's unmeasured blind receive loop.

Measured M68030-only work is already at least 582.2 ms per frame: rasterizer
531.7 ms, present 30.3 ms, clear 17.5 ms and OT insertion 2.7 ms. The combined
animation/DSP stage is 20.3 ms and triangle setup/readback/packet build is
108.8 ms; both mix M68030 programmed-I/O/unpack work, DSP execution and time
blocked on acknowledgements. Thus at least 81.8% of the current frame cannot
be reduced by moving more geometry arithmetic to the DSP.

The exact choreography averages 4,933 input words per frame. At the historical
Hatari host-port calibration of about 2.3 us/word, input transport alone models
to roughly 11.3 ms before DSP morph/transform work and M68030 XYZ16 expansion.
That explains why the completed morph offload measures 20.3 ms rather than the
old 6 ms transform-only stage without implying that the CPU performs the
morph math.

The DSP is therefore doing materially more useful geometry work than in the
former transform-only path, but it is not busy for the whole frame.  Even the
deliberately generous assumption that it is active throughout both mixed
stages gives only 129.1 / 711.7 = 18.1% wall-time utilization; the real value
is lower because those stages include M68030 programmed I/O, sign extension,
record unpacking, packet construction and acknowledgement waits.  Within the
animation stage the CPU does not evaluate morph products or matrices, but over
the complete frame its role is emphatically not limited to transport.

This utilization split is a snapshot of the 711.7 ms epoch; the page flip
(section 6.5), the rasterizer series (section 3.6) and the mesh LOD
(section 10 item 10) have since landed.  Its structural conclusion is
unchanged at the 362.8 ms LOD baseline: 295.1 ms of clear/OT/rasterizer is
pure M68030 work before the CPU shares inside the two DSP stages are
counted, so at least 81% of the frame still cannot be reduced by moving
more geometry arithmetic to the DSP.  The dominant next levers
remain framebuffer-side: reduce triangles/overdraw with a visual LOD and
continue on the pixel loop.  Cross-frame geometry pipelining can hide part of
the 136.3 ms combined DSP/host-port stages, but it cannot hide the 445.0 ms
rasterizer and the DSP still has no path to write the framebuffer directly
(section 6.1).

Read from the current full-mesh state, that closing lever list is obsolete:
the reduced-mesh LOD was later removed entirely (section 2), the
pixel/row-loop campaign ran to its measured end (sections 3.6-3.9c, with
3.9a recording that further per-row whittling now measures slower), and
cross-frame pipelining landed as item 12's stage 1 while its stage 2 was
measured and rejected.  Section 8.2a carries the current accounting: the
largest stage is the 185.7 ms readback/packet build, and the two levers
with named mechanisms sit there and in item 19's yield -- not in the pixel
loop.

### 2.3 Occlusion: how much of the transferred geometry is invisible

Every triangle that survives the DSP's zero-area/back-face/near-plane/off-screen
cull is transferred as an 18-word record and drawn, whether or not anything
nearer covers it. This section is the measurement of how much that costs, and
of how much of it a conservative test could recover. It decides nothing on its
own — it is the input to that decision.

The measurement is a separate instrumented binary, `-DTREX_OCCL`
(`make trex_m68030_occl`). It writes one `OCnnnn.RES` per frame holding a
48-byte record per survivor in draw order plus a 240x224 **owner bitmap**: the
rank of the last triangle to store each pixel. Because there is no Z-buffer and
the OT walk is strict painter's order, that single bitmap answers everything:

- a survivor is **fully occluded** exactly when no pixel carries its rank, and
- at the moment rank `r` is tested in a near-to-far pass, the set of pixels
  already covered is exactly `{ p : R(p) > r }`.

The second identity is what makes the conservative test a rectangle-minimum
query on the finished rank map instead of an incremental mask simulation, so
every mask policy, box and resolution can be replayed offline from one run.
`tools/occl_dump.py` validates, `tools/occl_replay.py` runs the gates and
caches, `tools/occl_analyze.py` produces the matrix, `tools/occl_selftest.py`
is the synthetic-scene regression (60 expectations, no emulator).

Measured over the identical 0-263 prefix, 240x224, 1,600-triangle LOD. Hatari,
not physical Falcon030:

| | absolute | share |
|---|---:|---:|
| Survivors transferred | 158,307 | 599.6 per frame |
| Z — drew no pixel at all | 17,406 | 11.00% of survivors |
| **E — drew pixels, none survived** | **38,929** | **24.59% of survivors** |
| E by a strictly nearer OT bucket | 35,371 | 22.34% |
| Framebuffer writes spent on E | 1,947,520 | **22.24% of all writes** |
| Overdraw factor | 1.90 | 1.28 to 2.22 per frame |
| Texels dropped by the bit-17 test | 14,456 | 0.16% |

**E is the ceiling for any whole-triangle occlusion culling: 24.59%.** It is
not uniform — 14.0% in the opening long shots, 24.1% median, 38.6% at frame
194 — so the aggregate alone would mislead. Z is reported separately and never
counted into E: those triangles are prey for a sharper clip, not for an
occlusion test.

The conservative test, as a matrix of mask policy x test box x mask
resolution. `C_in_E` is what it recovers of the ceiling; no variant ever culls
a visible triangle (gate G6, `Falsch` = 0 in all 30 cells):

| Mask | Box | Res | Words | culled | of E | of writes |
|---|---|---|---:|---:|---:|---:|
| M_ideal | B_vbox | 1x1 | 2,240 | 28,414 | 60.9% | 16.8% |
| M_ideal | B_span | 1x1 | 2,240 | 35,919 | 89.2% | 18.3% |
| **M_uv** | **B_vbox** | **2x2** | **560** | **20,422** | **44.2%** | **11.3%** |
| M_uv | B_vbox | 1x1 | 2,240 | 24,524 | 51.7% | 11.8% |
| M_uv | B_span | 2x2 | 560 | 26,653 | 66.5% | 12.6% |
| M_static | B_vbox | 2x2 | 560 | 1,721 | 3.1% | 0.2% |
| M_flat | B_vbox | 2x2 | 560 | 1 | 0.0% | 0.0% |

**The occluder-qualification granularity is worth a factor of twelve, and it
was nearly the whole answer.** A triangle may only seal coverage if it writes
opaquely, and the first policy tried was per texture page: page 10 carries
5.82% transparent texels, so all 475 triangles on it are disqualified — 30% of
the mesh, scattered everywhere, which perforates the mask and collapses the
whole scheme to 3.1% of the ceiling. Asked per triangle instead — does *this*
triangle's UV footprint touch a transparent texel — 1,555 of 1,600 qualify
instead of 1,125, and only 45 triangles on page 10 are genuinely affected.
That is `M_uv`, it is exactly as statically precomputable as the page rule (one
bit per triangle beside the resident index list), and it is the policy any DSP
implementation should use. The measured drop rate confirms the direction: the
rasterizer discards 0.16% of its texels, so transparency is a real constraint
on *which* triangles may seal and a negligible one on how much gets sealed.

Secondary results:

- **Resolution matters less than expected.** Halving to a 2x2 cell minimum —
  the rule "set the bit only when the whole cell is covered" — costs 7.1
  percentage points of recall (51.7% to 44.2%) for a quarter of the memory.
  560 words fit the current DSP map; 2,240 do not.
- **The span box beats the vertex box by half again** (66.5% against 44.2% at
  2x2). The clipped span box is tighter than the clipped vertex bbox, but the
  DSP only knows it after the span setup the culling is meant to avoid.
  Whether a cheap span-box estimate is reachable before setup is open.
- **24,880 survivors (15.7%) leave one to three visible pixels.** An
  approximate test would collect far more than a conservative one — and would
  change the image, which no other optimization in this document does.
- **Cross-frame coherence is 85.7%**: a triangle occluded in frame n-1 is
  occluded again in frame n, and blindly trusting the previous frame would lose
  0.41% of visible pixels.

### 2.3a The price of the order the DSP can actually produce

The matrix above tests in draw order, which lets a triangle be sealed by a
neighbour in its *own* OT bucket. A DSP cannot do that: within one bucket the
host draws LIFO from submission and the DSP has no way to know that order. A
sound DSP rule may only seal against **strictly nearer buckets**. The analyzer
therefore carries an order axis — `O_rank` (draw order, the optimistic bound)
and `O_bucket` (seal only at bucket boundaries, what a DSP pre-pass can
establish) — and the whole matrix is evaluated under both.

Measured over the same prefix, on the same cache, with no new emulator run:

| | culled | of E | of writes |
|---|---:|---:|---:|
| `M_uv`/`B_vbox`/2x2/**O_rank** (perfect order) | 20,422 | 44.19% | 11.31% |
| `M_uv`/`B_vbox`/2x2/**O_bucket** (DSP-achievable) | 19,614 | 42.66% | 11.24% |

**The ordering restriction costs almost nothing: 1.52 points of E, 3.4%
relative, and 0.07 points of the write share.** With `OT_KEY_SHIFT = 8` there
are enough buckets that same-bucket sealing was never carrying the result. The
ceiling moves the same way — E 24.59% to E_tief 22.34% — so this is a property
of the mesh's depth distribution, not of the test.

That closes the largest open question hanging over section 2.3. What it does
not close is the *cost* of producing that order, which is section 2.3b.

### 2.3b Historical ordering-only pre-pass measurement

The table in this subsection is the predecessor's ordering-only measurement,
not a result from the current full-mesh occlusion binary. Its
`CMD_PREPASS` (`-DTREX_PREPASS`) pass walked the 1,600-triangle LOD after the projection,
re-uses `make_triangle_area`/`make_triangle_bbox`/`make_triangle_zkey`
unchanged, derives the host's OT bucket from the same key, and LSD-radix sorts
the survivors into a near-to-far list — two passes of 6 and 5 bits over the
full 11-bit bucket, so the ordering is exact and nothing is coarsened.

Five arms of **one binary**, switched by a one-byte patch of `prepass_arm` and
verified with `cmp -l`, plus one control. Hatari, ~270-frame prefix:

| Arm | | ms/frame | t_setframe | t_packets | t_raster | t_prepass |
|---|---|---:|---:|---:|---:|---:|
| R0 | off | 485.9 | 12.75 | 118.69 | 337.49 | 0.00 |
| R0z | null command, same bracket | 485.7 | 12.69 | 118.87 | 337.31 | 0.02 |
| R1 | inline, in the hidden window | 485.7 | 12.94 | 118.65 | 337.52 | 0.00 |
| R2 | freestanding, on the critical path | 501.7 | 13.00 | 133.97 | 338.11 | 15.24 |
| RV2 | R2 + per-frame order verification | 504.6 | 12.76 | 135.28 | 337.98 | 15.26 |
| RG | unchanged `trex_m68030.tos`, new `.lod` | 476.7 | 12.68 | 113.03 | 334.58 | — |

**(a) The pre-pass costs 15.2 ms per frame.** `t_prepass(R2) - t_prepass(R0z)`
= 15.22 ms, and the independent cross-check `t_packets(R2) - t_packets(R0)` =
15.28 ms agrees to 0.06 ms. The cost model predicted 20.4 ms, so the model was
25% pessimistic. Of that measured figure the radix sort is the small part — the
model puts it at 1.55 of 20.4 ms — and the geometry pass dominates. That
geometry is work `CMD_BUILD_TRIANGLES` already does per chunk; a real
integration would fold the two rather than run both, which is why 15.2 ms is an
upper bound on what ordering would cost in production, not the production cost.

**(b) It disappears completely into the cross-frame window.**
`t_packets(R1) - t_packets(R0)` = **-0.04 ms**, frame total -0.2 ms, against a
decision threshold of 0.5 ms. The DSP is blocked for roughly 337 ms of
rasterization per frame and needs 15 of them, a factor of 22. Arm 1 arms the
DSP once at startup and the pre-pass then runs inside `FINISH_ANIMATED_FRAME`,
so it costs nothing on the critical path at all.

Gates, from `prep_sta.res`:

- **The pre-pass finds exactly the survivor set `CMD_BUILD_TRIANGLES` finds.**
  R2 reports `surv_last` 673 against `dsp_packet_count` 673, RV2 663 against
  663. It re-uses the same three cull routines by `jsr`, so this is a
  construction guarantee that the run confirms rather than a coincidence.
- **The order is compatible with the host OT in every frame.** RV2 fetched the
  DSP list and cross-checked it against the host's own bucket arithmetic on all
  272 frames: 0 failures.
- **No overflow, and the margin is thin.** Capacity is 744 entries, the
  measured maximum is 699 — 6.4% headroom, `overflow` 0. That matches the
  cache's independently measured maximum exactly. It is not much, and a
  different camera or LOD could eat it.
- **No protocol failure.** `fail_count` 0 in every arm. This matters more than
  it looks: a lost ack makes the timed bracket contain four wire words and
  nothing else, and the campaign would then report that the pre-pass costs
  nothing measurable. The counter is what separates that from arm 1's genuine
  zero.

Two methodological notes. R0 and RG differ by 9.2 ms per frame at identical
arithmetic — same source, same `.lod`, only `-DTREX_PREPASS`'s extra text and
BSS between them. That is section 2.1's layout sensitivity in one line, and it
is exactly why every number above is a difference *within* one binary. And the
arms completed 270 to 273 frames rather than an identical count, worth up to
±0.4 ms of per-frame average — negligible against a 15.2 ms effect, but it is
the reason conclusion (b) is stated against a 0.5 ms threshold and not a
tighter one.

**That predecessor left 12 words of DSP program memory.** It consumed 255 of the
267 free P words; the last occupied address was `P:$09B3` against
`triangle_indices` at `P:$09C0`. The mask stamping that stage 2 would need had
no room at all — the pre-pass answered the ordering question and in doing so
exposed program memory, not data memory and not time, as the binding
constraint. Section 2.3c is what happened when that constraint was examined.

### 2.3c Historical layout recovery: 166 P words were an assembler artefact

This is also a predecessor-build record. The obvious response to 12 free words was to fold the pre-pass's per-triangle
classification into `CMD_BUILD_TRIANGLES` instead of duplicating it. That was
designed, built and measured: **it recovers 12 words.** Twelve. BUILD gives up
17 and takes back a `jsr` plus an `n2` setup, the pre-pass gives up 17 and takes
back a `jsr`, and the shared leaf routine costs 18. It would have doubled a
budget that was nowhere near enough either way, at a cost of two extra
`jsr`/`rts` pairs across ~3,200 calls per frame.

The actual cause was somewhere else entirely. ASM56000 sizes a jump in pass 1,
so **every forward jump was assembled in its two-word long form** while every
backward jump got the one-word short form: the listing held 168 long forward
jumps and zero long backward ones. Forcing short addressing with the `<` prefix
on jump targets — 206 lines, purely a change of operand notation — recovers
**166 words**:

| Variant | last P | free to `$09BF` | gain |
|---|---|---:|---:|
| before | `$09B3` | 12 | — |
| forced short addressing | `$090D` | **178** | +166 |
| the fold alone | `$09A7` | 24 | +12 |
| both | `$0900` | 191 | +179 |

There is exactly one exception, and the assembler names it: `ERROR 911:
Instruction cannot appear at last address` on the fourth `jsr send_next_x_word`
closing a `DO` loop in `command_get_vertices`. A one-word JSR would sit on the
loop-end address itself, which the architecture forbids; as a two-word
instruction only its extension word lands there. That line stays long, and it
costs one word.

Two things make this safe rather than clever. The instruction stream is
provably untouched — normalising both listings to mnemonics and operands gives
1,593 instructions before and 1,593 after, diff zero, same instructions in the
same order with narrower jump encodings. And it was verified empirically: a
baseline run against the new `.lod` reproduced `fb.res` of frame 100
**byte-identically** and measured 475.3 ms per frame against the recorded
475.2. The 12-bit short form reaches `$0FFF` while the program may never grow
past `$09BF` anyway because of the Y/P overlay, so the encoding can never
become too narrow — the constraint is self-enforcing.

The fold stays designed and unbuilt in the tree's history: 13 further words are
not worth 0.8 to 1.6 ms per frame (estimate) and a new register protocol while
178 are free. It takes about twenty minutes to add if stage 2 ever needs it.

**The lesson generalises past this program.** The pre-pass was blamed for a
scarcity it only exposed; 62% of what looked like its footprint was jump
encoding that had been there all along. Before restructuring DSP code to save
program memory, check what the assembler is spending it on.

### 2.3d Historical parallel-move reserve

2.3c asked what the assembler spends words on and found jump encoding. Asked a
second time, of the instruction stream rather than the encoding, it finds
something larger. Counted from the assembled listing of the current program:

| | count |
|---|---:|
| instructions | 1,582 |
| words | 2,241 |
| extension words | 659 |
| standalone two-word absolute `x:`/`y:` moves | **489** |
| ALU ops that accept a parallel move | **230** |
| ...of those, ones that actually carry one | **9** |
| standalone `nop` | 41 |

**The DSP56001's defining feature is unused.** Every one of those 489 absolute
moves is a standalone `move`; the architecture lets one data ALU operation carry
a memory move in the same instruction, and 221 of the 230 eligible ALU ops carry
nothing. Each successful pairing removes exactly one word -- the ALU op's own --
because the move's extension word survives when the address is absolute, and the
whole pair collapses to one word when it is register-indirect. The upper bound is
therefore about **221 words**, against the 35 item 19 is short. Even a one-in-five
success rate against data hazards clears it.

Two things bound where to start, so the next attempt does not begin where this
one would have. `Tcc` takes only a second *register* transfer, never a memory
move, so the compare-and-clamp code (`cmp` 27, `tgt` 7, `tlt` 6) resists pairing
outright -- `make_triangle_bbox`, which looks like the densest target because it
is almost all two-word absolute reads, is in fact one of the worst. The 13
Tcc sites are a small minority though, and the yield is in the `mac`/`mpy`/`add`
class, i.e. the transform, projection and shading loops, where pairing removes a
word *and* a cycle from code that runs per vertex and per corner. And short
immediates are already exploited correctly: they are one word only for address
registers, where the value is zero-extended, while a data ALU register left-
aligns an 8-bit immediate into the high byte, which is why every integer constant
in this file legitimately carries `#>`.

**Consequence for item 19: program memory is no longer the blocker in
principle.** It is an unexploited reserve in code that predates the occlusion
work entirely, and the pass that harvests it is mechanical, site-by-site, and
gated by the same byte-identical `fb.res` every other change here is. What it is
not is free of risk: a parallel move reads its source register at the start of
the instruction, so any pairing that reuses a register the ALU op also writes has
to be reasoned about individually, which is why the bound above is an upper bound
and not a plan.

Projected saving, **estimate and not a measurement** — the baseline's Hatari
stage times scaled by the measured shares, with the cost of the test itself
(mask rasterizer, zkey bucket sort, extra wire words) in none of it:
rasterizer -37.7 ms and readback/packet-build -14.5 ms per frame at `M_uv` /
`B_vbox` / 2x2, against a DSP-side cost estimated at roughly 15 ms that would
largely land in the cross-frame window that runs empty today.

### 2.3e Full-mesh implementation and first validation round (superseded by 2.3f)

**Historical note: every validation in this subsection was later shown to
have exercised a non-functional culling stage -- see 2.3f for the four
defects, the rewrite, and the re-validation.  The X overlay, `PREPASS_MAX`,
the P extent and the hold-disarm behaviour described below are all
obsolete.**

The source at that time implemented the previously described design against
the stock full geometry, rather than moving the resident arrays or switching
to the LOD. The DSP resident index words are three words per triangle, so the
prepass reloads `triangle_indices + 3*index`; the full 2,724-bit kill bitmap is
114 X words. The X overlay is exactly:

| Range | Words | Owner |
|---|---:|---|
| `X:$39DF-$3CB1` | 723 | phase-local sorted survivor order |
| `X:$3CB2-$3F84` | 723 | radix scratch / first 336 words: seal+pending masks |
| `X:$3F85-$3FF6` | 114 | global triangle kill bitmap |
| `X:$3FF7-$3FFE` | 8 | BUILD cursor/status |

The mask is 60 columns by 56 rows of 4x4-pixel cells, three 24-bit words per
row and 168 words per mask. Query cells use the clipped victim bbox against
sealed coverage. A qualified opaque triangle stamps pending coverage only if
all four cell corners pass the front-facing point-in-triangle test; pending
coverage is merged only when the sorted OT bucket changes. BUILD reads the
bitmap in ascending global triangle order and skips killed triangles. If the
723-entry order capacity overflows, the bitmap remains clear and the frame is
unculled.

The reproducible build checks performed for this implementation are:

| Check | Result |
|---|---|
| DSP DOSBox assembly | 0 errors, 0 warnings |
| Full-mesh P extent | last instruction `P:$09BA`; `$09BB-$09BF` remain free |
| Full-mesh X extent | `prepass_status` ends at `X:$3FFE` |
| Resident Y extent | indices begin at `Y:$09C0`; normals end at `Y:$3FFE` |
| Host full-mesh build | `make trex_m68030` passes |
| Host prepass build | `make trex_m68030_prepass` passes |

The first runtime pass exposed and fixed a correctness bug in the kill writer:
the sorted entry is `(triangle_index << 12) | bucket`, but the writer was
adding the bucket back to the already-unpacked triangle index. That shifted
kills onto unrelated source triangles. The writer now addresses the bitmap
with the global triangle index alone.

Hatari validation of the corrected full-mesh binary used TOS 4.02, Falcon DSP
emulation, 4 MB ST-RAM, the exact runtime `trex_dsp.lod` mounted beside the
program, and a 4,000-VBL bounded run. The arm-1 inline-prepass and arm-0
disarmed control produced the same frame-100 `fb.res`:

| Check | Result |
|---|---|
| Arm-1 framebuffer SHA-256 | `d89958b314c924ad6654f5e92cd29b859ab99b0c4f197170dfe8cfc0216f3d16` |
| Arm-0 framebuffer SHA-256 | identical |
| `cmp fb.res` | PASS, zero differences |
| Full geometry | 2,724 triangles; no LOD substitution |

An edge-transition regression then exposed two state-machine errors in the
coverage sweep: the sorted-list and mask clear were inside the per-entry DSP
loop, and an uncovered mask cell did not advance the cell cursor while the
query result was returned as covered unconditionally. The fix moves the
per-run setup outside that loop, advances every 4x4 cell, and returns the
accumulated query result.

A second reproduction showed that the synthetic post-source hold (the
frontend continues moving after the extracted choreography ends at frame 273)
can make the per-triangle pending-coverage stamp sweep exceed the stock DSP
frame budget at the right edge. The full-mesh prepass therefore stayed
armed through the authored sequence and sent one disarm command when
`gait_hold_index` started. The hold still rendered the complete
2,724-triangle mesh; it simply used the already-correct unculled BUILD path
rather than allowing culling work to stall the animation. This was a
correctness guard for the frontend-added hold, not a physical-Falcon timing
result -- and the overrun it guarded against was the old full-grid cell
walk's; the guard is retired in 2.3f.

The guard was checked with the custom Hatari Falcon harness, TOS 4.02, 4 MB
ST-RAM, DSP emulation and the exact runtime `.lod`. Starting at frame 270, the
armed and disarmed controls produced identical frame-273 `fb.res`
(`de4397e3436df8ed7818baeeaac92e753d17cd0f87f619db449fd05816280a8e`), and
the guarded arm crossed frame 291 with the clean disarmed-control hash
`e66d4d433360c9e63938bc78efdf774716c31dbaf22679b6ac0ffd1f42b00486`.
The rebuilt production binary also completed an 8,000-VBL run with zero
prepass protocol failures or overflow reports. These are emulator correctness
results; physical-Falcon timing remains unmeasured.

The diagnostic build carries owner instrumentation and is not a timing
binary. No physical-Falcon run has been completed, so DSP-window occupancy,
stock-hardware timing and FPS remain unmeasured. The framebuffer identity is a
Hatari correctness result, not a physical-machine performance claim.

### 2.3f The prepass never actually culled -- four latent defects, the rewrite that fixed them, and the retired hold disarm

Everything above in 2.3e describes a stage that, as later established with
DSP-level breakpoints in Hatari, never killed a single triangle in any
validated run. The byte-identical framebuffers were all trivially identical:
the compared images were produced by the same unculled path on both arms.
Four independent defects each sufficed to keep the stage dead, and the
budget overrun that motivated the synthetic-hold disarm was a symptom of the
same code. All four are fixed in the current source; the sweep, the sort and
the BUILD consumption were rewritten in the process, and the rewrite is both
smaller and asymptotically cheaper than what it replaced.

The defects, in the order they were found:

1. **The stamp predicate was unsatisfiable.** `prepass_point_inside` stored
   `A1` of each fractional MPY/MAC edge product, but a small product's value
   lands in `A0` and its `A1` is only the sign extension -- the very trap the
   `span_cross` comment documents. The stored "edge values" were 0 or -1, and
   the reconstructed third-edge test degenerated to "the point lies ON edge
   01 or edge 12", which four cell corners can never satisfy simultaneously.
   No cell was ever stamped, so seal coverage stayed empty and the query
   could never prove a triangle covered.
2. **The walk cursors died at bit 23.** The one-hot mask advance in the old
   cell walk (and, independently, in BUILD's streaming kill-bitmap cursor)
   tested the shifted mask with a full-accumulator `TST` after `MOVE X1,A`.
   A bit-23 one-hot sign-extends into A2, so the "mask became zero, advance
   the word" branch never fired: the walk cursor zeroed itself and stopped
   testing or stamping past the twelfth cell of each row, and BUILD stopped
   consuming kill bits after the 24th triangle of every armed frame.  The
   fix reads the carried-out bit from A2 bit 0 (`JCLR #0,A2`) in all
   walkers, at the same word count.
3. **The classification overflowed its capacity every frame, invisibly.**
   The full mesh has ~1,100-1,200 area+box survivors per frame (measured
   1,145-1,194 over the choreography), but the radix sort's ping-pong
   scratch capped `PREPASS_MAX` at 723.  Worse, the overrun marker was
   unreliable: the capacity check compared the survivor counter that the
   overrun path had just set to `$ffffff`, the next survivor incremented it
   to zero, and the count then kept climbing -- so the host's
   `PREPASS_OVERFLOW_MARK` check saw a plausible small number instead of the
   sentinel.  The prepass aborted before the sort on every frame and
   reported healthy-looking survivor counts while doing so.
4. **The sweep's triangle reload read the wrong memory.** The once-folded
   `add x0,a a1,r2` in `prepass_load_triangle` stored the PRE-add A1 into
   R2 -- a parallel move reads its source at the start of the instruction,
   exactly the constraint 2.3d documents -- so the reload walked the on-chip
   scalars at `Y:3*index` instead of the resident list.  Unobservable while
   defects 1-3 kept the stage inert; fatal the moment they were fixed.

The current implementation replaces the sweep and the sort:

- **Two-pass counting sort into 64 depth classes** (32 OT buckets each,
  `PREPASS_COARSE_BITS`): classification runs once to count survivors per
  class and once more to scatter them to prefix-summed cursors.  No second
  list exists, which raises `PREPASS_MAX` to 1,335 -- the X window from
  `chunk_uvs` to the top of physical X memory now holds the order list
  (1,335), both coverage masks (2x56), the kill bitmap (114) and the status
  cells (8) exactly.  Coarse classes only merge neighbouring buckets, so
  sealing across class boundaries under-approximates the host's
  strictly-nearer draw order and kills remain sound.  Overflow is now
  detected once, after the counting pass, where no wrap can hide it.
- **Range-restricted coverage walks.** Both the seal query and the pending
  stamp visit only the 8x8-pixel cells the survivor's clamped screen box
  overlaps ([min>>3, max>>3] per axis -- the box is cell-exact), instead of
  every cell of the screen grid per survivor.  The query additionally exits
  at the first unsealed cell, which is the common case.  This removes the
  cost class that made the old sweep exceed the frame budget on the
  synthetic hold's right-edge poses.
- **Incremental three-edge stamp.** Full-cell coverage is decided by three
  edge accumulators anchored at each edge's maximising cell corner
  (+cell-1 per axis where the gradient is positive), so the four-corner
  test collapses to one sign test per edge and stepping to the next cell or
  row is one add per edge.  The anchors come from the same fractional
  MPY/MAC the area routine uses, read from `A0` after one ASR; everything
  downstream is exact 24-bit integer adds.  The doubled gradients live in
  short Y cells, deliberately not N registers, whose 16-bit zero-extended
  read-back would silently turn negative gradients positive.
- **Dirty-flag merge.** Pending coverage is merged into seal at a class
  boundary only when the closing class stamped anything; classes without a
  qualified visible occluder skip the whole external-memory merge pass.
- **Shared index unpack.** The classification loop and the sweep's reload
  share one `prepass_unpack_indices` subroutine; the reload's base add and
  R2 store are split into two instructions (defect 4).

Sizes: after that compaction, the full-mesh program ended at `P:$0988` -- 50 words smaller than
the `P:$09BA` recorded in 2.3e -- with `$0989-$09BF` free before the
resident indices.  The order-entry format keeps its shape
(`(triangle_index << 12) | class`, class in the low bits), so the host
protocol is untouched except for the retired hold disarm.

**The hold disarm is retired.** `trex_m68030.s` no longer sends
`PREPASS_MODE_DISARM` when `gait_hold_index` starts, and
`prepass_hold_disarmed` is gone: the prepass stays armed for the entire run.
The guard existed to keep the old full-grid sweep from overrunning the frame
budget on the hold's right-edge poses; the range-restricted sweep is bounded
by each survivor's own screen box and removed that overrun class.

Validation, all with the Hatari 2.6.1 Falcon harness, TOS 4.02, 4 MB
ST-RAM, DSP emulation, and the exact runtime `trex_dsp.lod` beside the
binary -- emulator correctness results, not physical-Falcon measurements:

| Check | Result |
|---|---|
| DSP DOSBox assembly | 0 errors, 0 warnings |
| Full-mesh P extent | last instruction `P:$0988`; `$0989-$09BF` free |
| Full-mesh X extent | `prepass_status` ends at `X:$3FFF` exactly |
| Host prepass build | `make trex_m68030_prepass` passes |
| Survivors (arm 2, freestanding) | 1,145 last / 1,194 max over 65 frames; 0 overflow, 0 protocol failures |
| Frame-100 `fb.res`, arm 1 vs arm 0 | byte-identical, SHA-256 `d89958b314c924ad...3d16` (the recorded full-mesh hash) |
| Hold frame-291 `fb.res`, arm 1 vs arm 0 | byte-identical, SHA-256 `e66d4d433360c9e6...b00486` (the recorded clean-control hash) |
| Armed hold run | 351 frames over 11,500 VBLs, 0 failures, 0 overruns, no stall |
| Culling activity | armed wrote 61,697 fewer raster pixels than disarmed by frame ~351, 19 fewer by frame 109, at identical images |

The pixel deltas confirm the kill bitmap is live end-to-end (sweep, bitmap,
BUILD skip, host packet stream) and that its kills are invisible, as the
sealing rule requires.  The 64-class result remains the active and
measured-yield authority.  The isolated 128-class/8x8-cell probe of section
2.3i was correct but rejected: its only equal-frame sample saved 2,516 writes
over 246 frames (0.030%), far below the established 64-class yield.  The
arm-2 freestanding 64-class prepass cost
75.6 ms/frame in Hatari -- the two classification passes dominate -- which
the production arm-1 inline mode hid inside the FINISH window; these are
emulator figures under the 2.4a caveats.  (**2.4h re-measures the prepass at
the corrected DSP clock: 117.9 ms/frame freestanding, and the armed inline arm
is no longer free.**)

One methodological note for future diagnostic work: instrumented DSP builds
are bound by the same `P:$09BF` ceiling as the shipping program.  A
temporary counter that pushes the extent past it lands in the words the
resident index upload rewrites, executes index data as code, and reports
zeros -- which produced one full round of self-contradictory measurements
during this investigation before the extent check was applied to the
diagnostic builds too.

### 2.3g Full-mesh release package — implemented

For visual playback without per-frame host-disk traffic, build the release
target `trex_release`. It emits `TREX.TOS`, retaining `TREX_PREPASS` and the
rewritten culling path from 2.3f while defining `TREX_RUN`:
framebuffer/stat diagnostics and the final diagnostic flush are
disabled. The matching `TREX.LOD` is still read once at startup, so the
mounted GEMDOS volume remains necessary.

This is the single supported full-mesh package: textured Gouraud shading,
the DSP occlusion implementation retained but default-disarmed after 2.4h
measured its current yield as a net loss, and no per-frame diagnostic file
writes. Diagnostic prepass builds still default to arm 1, and the release's
one-word `prepass_arm` can still select the same validated path for yield work.
Build it with `make trex_release`; the matching `TREX.LOD` copy is placed
beside the TOS so the release directory is self-contained. The DSP protocol,
resident memory layout and `.LOD` contents are the validated production path
described above; no separate presentation-mode variants are part of the
release.

### 2.3h The DSP reserve, audited a third time -- sites and what they buy

2.3c recovered 166 words from jump encoding, 2.3d counted the parallel-move
reserve, and the light-cache revision (4.4c) has since harvested the densest
block of those pairing sites. This section is the same audit run a third
time, over the source as it stood at `P:$098C` with 51 words free. It is an
audit, not a result: word counts are read from the source, millisecond
figures are cost models under 2.4a's caveats, and except where an item is
marked implemented, nothing in it is built.

What DSP speed would even buy has to be bounded first, because it is not
frame rate. The FINISH window hides the armed prepass -- 75.6 ms/frame
freestanding in Hatari (2.3f) -- inside the ~244 ms of raster time in the
8.2a split, and the chunk protocol hides BUILD compute behind the host's
unpack of the previous chunk, with the genuine DSP wait measured at a few
milliseconds per frame when item 12's stage 2 probed it in the LOD epoch.
DSP cycles therefore buy margin: the armed hold's budget, and headroom
against a window that every rasterizer improvement narrows. Program words
buy item 19's next stage. Neither buys FPS directly.

The sites, in recommended order. Bracketed figures are static estimates of
the program-size change in words (negative frees words):

1. **Corner-normal rotation staging -- implemented, register-resident.**
   The audit planned three X staging cells beside the 4.4c cache so the
   MACs could pair X normal loads with Y matrix loads [-20]. Built, the
   staging turned out to be unnecessary: the bank-split loader drops the
   corner normal straight into x1/y1/x0 -- x1*y0, y1*y0 and x0*y0 are all
   legal multiplier pairings, and the rotation writes only A and Y0, so
   the three components survive it in registers -- and the three unrolled
   row blocks collapse into one `DO #3` streaming the matrix through Y0
   into the consecutive `shade_cx..cz`. The retired `shade_nx..nz` cells
   became alignment padding, so `tri_x0`'s multiple-of-eight anchor is
   untouched, and no lifetime constraint lands on the order-list tail.
   Result: **41 words freed** -- assembled extent `P:$098C` to `P:$0963`,
   92 words now free to the `$09BF` ceiling -- at DOSBox assembly 0
   errors/0 warnings, and the 4,000-VBL Hatari run reproduces the
   recorded frame-100 full-mesh `fb.res` checkpoint `d89958b3…3d16`
   byte-identically. The cycle effect is unmeasured (2.4a).
2. **O(1) kill-bit addressing -- implemented.** `prepass_kill_address`
   divided by 24 with repeated subtraction: up to ~113 iterations at the
   highest triangle indices, per killed triangle, plus one call per sweep
   entry.  One fractional multiply by `$55556` now computes floor(n/24)
   exactly for every n below 524,288 -- far past the 2,723 maximum -- and
   `REP x0`/`ASL` builds the one-hot remainder mask with the zero-count
   guard keeping its existing shape; Y0 stays untouched for the sweep's
   row coordinate, and Y1 is the new scratch (dead at both callers).
   Cost: 4 program words (extent `$0963` to `$0967`, 88 free).  Gates:
   DOSBox 0/0; plain and arm-2 frame-100 `fb.res` reproduce
   `d89958b3…3d16`; the armed hold run reproduces the frame-291
   checkpoint `e66d4d43…b00486` byte-identically against its disarmed
   control -- kills still land on exactly the right triangles -- with
   zero protocol failures and 62,920 fewer cumulative armed pixel writes
   (353/354 frames completed), consistent with 2.3f's recorded 61,697.
   Measured cost effect: the arm-2 freestanding prepass drops from 76.76
   to 75.98 ms/frame -- 11,500-VBL runs of 309/310 frames including the
   hold, one `.lod` swapped under one host binary (2.3f's recorded 75.6
   was 65 early frames, a different mix).  About -0.8 ms/frame, 1%: real
   but small, because the two classification passes dominate the stage --
   which is site 3's target.
3. **Pass-2 classify cache -- implemented.** The two classification passes
   ran the identical area/bbox/zkey chain twice; the kill bitmap is dead
   storage until the sweep, so pass 1 now marks every survivor's bit there
   while it counts, and pass 2 walks the bits with the same streaming
   word-pointer-plus-one-hot cursor idiom BUILD's kill consumer uses
   (A2-carry wrap, 2.3f defect 2): a cached reject advances R2 past its
   three resident words and the cursor, nothing else, while a survivor
   re-runs only the unpack and the key.  The bucket rule stays one shared
   code path, and the two passes now see the same survivor set by
   construction.  Two constraints the audit's sketch missed: rejects must
   resync R2 themselves (unpack normally advances it), and the OVERFLOW
   exit must clear the bitmap -- pass 1 has filled it with survivor bits,
   and BUILD reading those as kills would kill every survivor.  A shared
   `prepass_clear_kill` serves the run start, the pre-sweep cache
   retirement and that overflow exit.  Cost: 36 program words, not the
   estimated 15 (extent `$0967` to `$098B`, 52 free -- the sketch omitted
   the cursor advance, the R2 resync and the overflow clear).  Gates:
   DOSBox 0/0; plain and arm-2 frame-100 `fb.res` reproduce
   `d89958b3…3d16`; armed and disarmed hold runs both reproduce the
   frame-291 checkpoint `e66d4d43…b00486` with cumulative pixel counters
   identical to the site-2 validation pair to the last digit (13,426,986
   armed / 13,489,906 disarmed) -- the culling decisions are bit-equal
   across the change -- and the arm-2 survivor maximum stays exactly
   1,194, zero overflow, zero protocol failures.  Measured effect: the
   freestanding prepass falls from 75.98 to **60.28 ms/frame** (arm-2, and
   **117.9 ms/frame when re-measured at the Falcon's real DSP clock — 2.4h**,
   11,500-VBL runs of 310/318 frames, one host binary, only the `.lod`
   swapped) -- **-15.7 ms/frame, -21%**, and -16.5 against the site-1
   baseline's 76.76.  The faster `.lod` completes eight more frames in
   the same VBL budget, which corroborates the per-frame figure; the
   extra frames are hold frames near the new average, so the mix shift
   does not carry the result.
4. **`transform_animated_vertices` re-pipelined -- implemented.** The
   in-place morph transform staged every triple through three Y scalars:
   ~37 instructions per vertex, many two-word.  The triple now rides in
   x1/y1/x0 (all three are legal multiplier pairings against y0) with the
   matrix streamed through the static loop's own n4-rewind pattern and
   the translation loaded by the XY dual move that also fetches each
   row's first matrix element: 21 single-word instructions per vertex,
   and the `animation_vertex_x..z` staging cells retired into `tri_x0`'s
   alignment pad.  One encoding correction against the sketch: the XY
   dual move cannot encode (Rn)-Nn, so the translation cursor rewinds
   through `(r1)+n1` while the matrix keeps the single parallel
   `(r4)-n4`.  **N1 is -2, and the first build's -3 is worth recording.**
   A +Nn update replaces the final access's own post-increment, so the
   rewind is block size minus one -- the -3 walked the cursor one X word
   lower per vertex, and the resulting garbage frames ran so slow that
   the 4,000-VBL gate run died before its frame-100 dump.  The gate then
   read the PREVIOUS build's fb.res and passed -- only the armed run's
   fresh dump caught the corruption, and the file mtimes exposed the
   stale pass.  Every gate run now deletes its result files first; a
   missing dump is a failure, never a pass.  Result after the fix: **25
   words freed**, exactly the estimate (extent `$0964` to `$094B`, 116
   free), DOSBox 0/0, frame-100 `fb.res` freshly reproducing
   `d89958b3…3d16` and the armed hold freshly reproducing the frame-291
   checkpoint at 353 frames, zero failures.  The ~1.5 ms/frame cycle
   model stays unmeasured (2.4a); the FINISH window hides it either way.
5. **Survivor record write as a dual-move copy -- implemented.** The
   record write moved w5-w13 and w15-w17 one absolute load and one store
   at a time; the span scalars are now laid out in exact wire order --
   w5..w13 then w15..w17 contiguously, the UV staging and sorted corner
   levels moved behind them -- and both runs stream through one R4 cursor
   as a software-pipelined XY copy, with the w14 compose in its slot
   between them.  One correction against the audit's sketch: the dual
   move's X field encodes only X0/X1/A/B and its Y field only Y0/Y1/A/B,
   so `x0` cannot ride the Y side -- A is the pipeline register instead
   (`move a,x:(r1)+ y:(r4)+,a`), and because the Y-side load sign-extends
   A2, the X-side limited store passes A1 through bit-exactly.  No code
   walks the span block by pointer besides this copy (checked), the block
   sits outside the Y:$2A-$3E alias window, and `tri_x0`'s
   multiple-of-eight anchor is below and untouched.  Result: **25 words
   freed** (extent `$098B` to `$0972`, 77 free), DOSBox 0/0, frame-100
   `fb.res` reproducing `d89958b3…3d16` and the armed hold reproducing
   the frame-291 checkpoint.  Cycle effect unmeasured (2.4a); the path is
   pipelined behind host unpack either way.
6. **Red/green channel merge -- implemented.** Since 4.4c the two Lambert
   loops were textually identical except for their accumulator cell, and
   their clamp/depth-scale epilogues duplicated each other.  One outer
   `DO #2` now runs the shared loop body and epilogue with R3 walking the
   consecutive `shade_sum_r/g` result cells; R0 streams from the last red
   vector into the first green one exactly as before, `(r4)+n4` still
   rewinds the normal per light, and the inner loop keeps the shipped
   shape to the instruction, `jle`-to-LA included.  R3 joins
   `make_triangle_shade`'s clobber list (it was free: BUILD, the only
   caller, keeps nothing in it).  Result: **14 words freed** (extent
   `$0972` to `$0964`, 91 free), DOSBox 0/0, frame-100 `fb.res`
   reproducing `d89958b3…3d16` and the armed hold reproducing the
   frame-291 checkpoint.  Speed-neutral by construction: the instruction
   stream per channel is identical (one DO of setup traded against the
   duplicate block).
7. **Lookup triples through pointers -- implemented.** `make_triangle_area`
   and `make_triangle_zkey` unrolled three identical lookup blocks each
   over the consecutive `triangle_i0..i2`, `tri_x0..`, `triangle_z0..z2`
   cells.  Both are `DO #3` loops now: area walks R5 over the indices and
   R6 over the interleaved x/y pairs with the three near-plane flag words
   accumulating in B -- which retired the `tri_near_flags` cell (it had
   no reader outside the routine) into `tri_x0`'s alignment pad -- and
   zkey serves both sides with ONE cursor, the indexed `(r5+n5)` store
   landing each z six cells up in `triangle_z0..z2` (N5 = 5 after the
   read's post-increment), R6 then summing the triple.  R5/R6 are free in
   every caller: BUILD's shade sets its own later, classify keeps nothing
   there, and the sweep's r5-r7 lifetimes start inside `prepass_stamp`.
   Result: **38 words freed**, above the estimated 25 (extent `$094B` to
   `$0925`, 154 free), DOSBox 0/0, fresh frame-100 `fb.res` reproducing
   `d89958b3…3d16` and the armed hold freshly reproducing the frame-291
   checkpoint at 354 frames, zero failures.  Roughly speed-neutral as
   audited; these run in BUILD, both classify passes and the sweep.
8. **Cold receive paths -- implemented, one sub-item withdrawn.** The
   audit named three cuts; building them showed the first is a wash: a
   count*3 single-receive body in LOAD_VERTICES/LOAD_TRIANGLES saves four
   body words and costs exactly four premultiply words, so those loops
   stay as they are.  The other two landed: both SET_FRAME variants walk
   the consecutive projection cells through a pointer (the animated
   variant's five words in one `DO #5`; the plain variant's shared focal
   store then a `DO #3` over cx/cy/near), and the GET send loop's
   five-instruction manual counter became a hardware `DO` -- with a NOP
   as the loop's last word, since JSR may not close a hardware loop.
   Result: **12 words freed** against the estimated 20 (extent `$0925`
   to `$0919`, 166 free), DOSBox 0/0, fresh frame-100 `fb.res`
   reproducing `d89958b3…3d16` and the armed hold freshly reproducing
   the frame-291 checkpoint at 355 frames, zero failures.  One coverage
   note: the plain SET_FRAME variant is the non-animated test path that
   no gated run sends, so its three-word walk is review-verified only --
   the same status as 3.9c's transplant-verified flat arm.  The
   race-sensitive per-word GAIT/TARGET loops (2.1) were deliberately not
   touched.
9. **Residual 2.3d folds -- implemented, and the reserve is spent.** Ten
   fold groups survived the hazard check: store-previous-on-TFR in both
   index unpacks and the armed kill cursor (the parallel slot reads A1 at
   the start of the instruction, so a TFR carries the PREVIOUS result's
   store -- read-at-start working for us, where defect 4 of 2.3f is the
   same rule working against the careless), store-preNEG-value on both
   span half-height negations, the shared-constant dual-counter
   triangle_advance, the R6-walked area delta stores (the corner loop
   parks R6 exactly on tri_dx01), paired temp stores on the projection
   head's TFR/SUB, one load fold each in the classify count branch and
   span_div, and the B1-to-R0 parallel in prepass_bit_address.  The
   race-sensitive GAIT/TARGET loops were deliberately excluded.  Result:
   **24 words freed** against the audited 40-80 -- the loop restructures
   of sites 1-8 had already consumed most of what 2.3d counted -- for an
   extent of `$0919` to `$0901`, 190 free.  DOSBox 0/0; fresh frame-100
   `fb.res` reproducing `d89958b3…3d16`; the armed hold freshly
   reproducing the frame-291 checkpoint at 356 frames, zero failures.

The audit estimated 120-180 recoverable words against the 51 free at its
time.  All nine sites have since landed: **179 words freed, 40 of them
spent back on the two speed sites, the free window at 190, and the
freestanding prepass measured 19.7 ms/frame (25.6%) cheaper** -- every
step at byte-identical output against the recorded checkpoints.  That
delta was re-measured end to end on 2026-08-27, 76.88 -> 57.18 ms/frame
(section 2.4b); the 16.5 ms recorded here previously stopped at site 3,
and the later size sites turned out to buy time as well as words.  The
harvest is complete; program memory is no longer a constraint on item
19's yield work, and further P recovery would have to come from
structural changes (the chain-slope table-driving the audit deferred),
not from the instruction stream.

Three families are explicitly excluded because they change results, not
schedules:

- **Rotating the lights into object space** (the six-of-nine-MAC saving
  section 5 priority 3 already declines) rounds different intermediates,
  so quantized corner levels can move one step: an output change that
  needs a geometric re-gate, not a byte-identical optimization. The
  orthonormality caveat in the source comment stands besides.
- **Reciprocal-multiply division replacements** in `span_div` or the
  projection: the record fields are validated bit-for-bit against the
  host's own arithmetic (4.1b); truncation semantics are the contract.
- **Signed-MPY field extraction** replacing `REP`/`LSR`: packed word A
  carries the occluder flag in bit 23 and words B/C reach bit 23 whenever
  a corner-normal index is 2,048 or higher, so every use needs a pre-mask
  that eats the saving.

One data-memory note completes the audit. X and Y are exactly full by
construction -- `PREPASS_MAX` absorbs the X slack, resident Y ends at
`$3FFE` -- and the one untapped block is **Y:$0100-$01FF**: 256 words whose
mapping the sources contradict each other about (the layout note in
`trex_dsp.asm`). An empirical probe -- write, read back, verify the program
unharmed, in Hatari first and on hardware before trusting it -- would
either close the question or recover the largest free data block left. The
arithmetic that makes it interesting: 4x4 occlusion cells need a 336-word
mask pair against today's 112, and one 168-word mask fits this block whole,
with the other paid by the freed 112 plus a 56-word `PREPASS_MAX` trim to
1,279 -- still above the 1,194 measured survivor maximum, at 2.3b-style
thin headroom.

### 2.3i The 4x4-cell yield experiment -- built, measured, rejected

Item 19 and 2.3f name two suspects for the conservative yield: the
8x8-pixel cells (64 fully covered pixels before anything stamps) and the
64 coarse depth classes.  The 2.3h harvest made the first testable: its
190 freed program words are Y-addressable through the P/Y overlay, so a
4x4 configuration was built with the 168-word SEAL mask in the overlay at
`Y:$0918-$09BF` (hard program ceiling `P:$0917`), the 168-word PENDING
mask in X, and `PREPASS_MAX` trimmed 1,335 to 1,279 -- 85 over the
measured 1,194 survivor maximum, and no use of the contested
`Y:$0100-$01FF` block.  Net code cost was three words.

Every gate held: DOSBox 0/0, fresh frame-100 `fb.res` at `d89958b3…3d16`,
armed and disarmed hold runs both at `e66d4d43…b00486` -- kills stayed
invisible under the 4x finer coverage -- zero overflow, zero protocol
failures.  And for the first time both arms completed EQUAL frame counts
(357/357), which exposed a metric artifact: the recorded 8x8 yield
figures (61,697 in 2.3f, 62,920 in 2.3h site 2) came from pairs one
frame apart, and the extra disarmed frame's ~38k pixels inflated them.
The equal-frame 8x8 yield was roughly 25k pixels per run.

**The 4x4 cells measured 20,976 fewer armed pixels over 357 equal frames
-- no improvement over 8x8 -- while the freestanding prepass rose from
60.28 to 74.86 ms/frame.**  (Both figures are pre-2.4h; that section scales the
pair to roughly 118 and 147 ms/frame as arithmetic, not measurement, and the
rejection is unaffected.)  The finding: cell resolution is NOT the
binding constraint.  Sealing only happens across depth-class boundaries,
and with most of the scene collapsed into a few of the 64 coarse classes
there is nothing strictly nearer to seal against, no matter how fine the
coverage quantum.  The code is reverted; the stock 8x8/64-class
configuration stands.

The cheap first probe was built: **128 classes with the stock 8x8 masks.**
It changes `PREPASS_COARSE_BITS` from 5 to 4, so each class spans 16 host OT
buckets rather than 32; `PREPASS_MAX`, the two 56-word masks and the kill
bitmap are unchanged.  A naïve in-place 128-word counter bank would extend
from `Y:$0096` through `Y:$0115` and overwrite program memory through the
P/Y overlay.  The probe instead keeps small prepass state on-chip and places
the complete counter bank at `Y:$0940-$09BF`, immediately before the resident
indices at `Y:$09C0`.  Its active program ceiling is therefore `P:$093F`; the
candidate assembles at `P:$0901`, leaving 62 words of margin.

DOSBox assembly was clean (0 errors, 0 warnings).  A Hatari/TOS 4.02,
4-MiB-ST-RAM, DSP-emulation **correctness** gate ran 8,000 VBLs in arm-2
freestanding mode: 178 completed frames, frame-100 `fb.res` SHA-256
`d89958b3…3d16`, 741 last / 1,194 maximum area-and-box survivors, zero
prepass overflows and zero protocol failures.  This validates the counter
placement and stricter ordering rule; it was not yet a culling-yield or FPS
measurement.  The required next comparison was then run on 2026-08-28 with
the same `PREPASS.TOS`, candidate `.lod`, TOS 4.02, Falcon DSP emulation and
4 MiB ST-RAM.  Arm 0 and arm 1 were the same binary with only `prepass_arm`
patched, each under `--run-vbls 11500`.  At exactly 246 completed frames, arm
0 had written 8,355,471 pixels and arm 1 had written 8,352,955: **2,516 fewer
writes (0.030%)**.  Both had 981 packets in that final matched frame.  The
final framebuffer captures were byte-identical at SHA-256
`d89958b314c924ad6654f5e92cd29b859ab99b0c4f197170dfe8cfc0216f3d16`; both
runs reported zero overflow and zero protocol failures.

The fixed-VBL stop landed on 311 arm-0 frames and 309 arm-1 frames, so its
timers are not an equal-frame performance measurement.  They are nevertheless
an adverse indication for the external-SRAM bank: `t_packets/frame` was
50.54 versus 51.29 200-Hz ticks (about 3.7 ms/frame difference).  No physical
Falcon conclusion follows.  The negligible equal-frame yield, together with
that non-gated timing indication, does not justify the loss of on-chip memory
or the reduced P-memory ceiling.  The source and runtime LOD are therefore
reverted to the 64-class, on-chip-counter configuration.

Finer cells and finer classes together are no longer a priority: the
class-only experiment did not earn its external-memory cost.  Any later
occlusion work must use a substantially different coverage or ordering
strategy, and compare yield only between equal-frame pairs.

### 2.3j The sweep, instrumented -- why the yield is zero, and the defect the counters caught

2.3i ended with "a substantially different coverage or ordering strategy" and
no mechanism.  Before building any candidate, the sweep itself was
instrumented: six per-run counters in the previously unused prepass status
tail (`X:$3FFA-$3FFF`, `prepass_status+2..+7`), zeroed by every run and read
out by the new `CMD_PREPASS` **mode 4** (reply: `ACK_PREPASS` plus the six
words; modes 5-7 alias it; nothing is computed).  The counters are stamp
calls, stamped cells, query kills, dirty merges, query cells visited, and
stamp cells visited -- the last computed at stamp entry as ncx*nrows rather
than in the cell loop, since that walk has no early exit.  The
`-DTREX_PREPASS` host reads mode 4 after each arm-2 run, outside the
`stat_t_prepass` bracket, and writes the cumulative sums plus per-run maxima
of stamped cells and kills into `prep_sta.res`, whose magic moves to `PRE1`:
magic, frames, t_prepass, runs, surv_last, surv_max, overflow, arm, fail,
then the six sums, then the two maxima -- 17 longs.  The counter code costs
57 P words (5 of them in the query's inner loop) and is present in every
build; arms 0/1/3 never issue mode 4.

The first instrumented run measured the sweep doing something the sorted
list makes impossible, which is the second thing this section records.
Corrected emulator, `--mmu true`, arm-2, 11,500 VBLs, frame-100 `fb.res`
reproducing `d89958b3…3d16`, zero overflow, zero protocol failures; per-frame
values are the sums divided by the runs:

| per frame | pre-fix (346 fr) | **post-fix (353 fr)** |
|---|---:|---:|
| stamp calls (qualified visible survivors) | 851.0 | 842.8 |
| stamp cells visited | 5,131.6 | 5,129.5 |
| **stamp cells actually sealed** | **59.0** | **60.9** |
| query cells visited | 968.5 | 954.3 |
| query kills | 1.38 | 1.10 |
| dirty merges | **245.6** | **7.5** |
| best frame: stamped cells / kills | 194 / 31 | 194 / 31 |

**The defect: 245.6 dirty merges per run against a sorted list's possible
63.**  The sweep's class-change compare loaded the packed entry, `tfr`red it
to B and masked with `AND` -- but AND is a 24-bit operation that clears only
B1, while the full-width `CMP` against the previous class compares all 56
bits.  Entry bit 23 is triangle-index bit 11, so for the 676 triangles with
indices 2,048-2,723 the `TFR` had copied a $FF sign extension into B2, the
compare could never match, and every survivor among them spuriously took the
class-change path and merged pending coverage mid-class.  That is 2.3f
defect 2's sign-extension trap in compare form.  Beyond the wasted 112-word
merge walks, a mid-class merge is an ordering-soundness hole: it lets a
same-class, possibly farther triangle's coverage seal against a nearer
victim.  No gated frame ever showed a wrong kill -- the seal is too sparse
to reach the hazard -- but the fix is one word (`move b1,b` after the AND
rebuilds the clean extension) and it is in.  Under the standard harness form
-- same host binary, only the `.lod` swapped -- the fix moved the
freestanding instrumented prepass from 114.36 to **105.24 ms/frame**
(-9.1 ms, and 353 frames complete against 346 in the same VBL budget).
Neither figure is comparable to 2.4b's 117.70: this host binary and `.lod`
both differ from that pair, so only the delta is a result.  Kills dropped
from 1.38 to 1.10 per frame -- the removed kills are ones the premature
merges had enabled, i.e. exactly the unsound class.

**The finding item 19 needed: the stamp is the binding constraint, and it is
structural.**  843 qualified visible survivors attempt to stamp every frame;
they visit 5,130 cells and seal 61 -- 1.2% of visits, and at most 7% of the
attempting triangles can have sealed even one cell.  The mesh draws ~29
pixels per packet (2.4c) against 64-pixel cells, and triangles tile
edge-to-edge, so a cell straddling any interior mesh edge is fully inside
NEITHER neighbour: single-triangle full-cell coverage is rare at 8x8 and
does not compose across shared edges at any cell size.  The consequences are
all in the table: the seal stays so sparse that the query's
first-unsealed-cell exit fires almost immediately (954 query cells for ~900
average survivors, about 1.07 cells per query), only ~7.5 of the 64 classes
carry any pending coverage per frame, and 1.1 triangles die.  This is the
mechanical explanation for both 2.3i null results -- 4x4 cells and 128
classes each refine a mask that almost nothing can write into -- and it
disqualifies every remaining refinement of the current stamp.  A yield
mechanism has to make coverage compose across triangles (the offline model's
per-pixel union, reachable only at pixel-exact granularity, e.g. row-run
stamping with the host's own fill rule) or make single triangles big enough
to stamp (authored interior proxy occluders).  Anything else re-measures
zero.

Gates for both the instrumentation and the fix, all on the corrected
emulator with `--mmu true` and fresh result files: DOSBox assembly 0/0;
P extent `$094B` instrumented, `$094C` with the fix, against the `$09BF`
ceiling; plain-build frame-100 `fb.res` at `d89958b3…3d16` with the new
`.lod`; arm-2 frame-100 identical; armed and disarmed hold runs (dump frame
291, single-byte-verified patches at the re-derived offsets) both at
`e66d4d43…b00486` with zero failures -- armed kills stay invisible across
the fix.  The 441/437-frame pixel counters (17,534,226 disarmed,
17,318,713 armed) are not an equal-frame pair and are recorded only as the
usual armed-writes-fewer direction check.

### 2.4 The occlusion binary is not a timing source

`trex_occl.tos` moves text and adds ~371 KB of BSS, and it stores an owner id
per written pixel. By section 2.1 every stage time it reports is meaningless;
its `render_stats.res` exists only to poll progress mid-run. No number in
section 2.3 is a time taken from it.

What makes its geometry trustworthy instead is a gate chain, all of which held
over the full prefix:

| Gate | What it proves | Result |
|---|---|---|
| G0 | Campaign `trex_m68030.tos` byte-identical to its pre-change build | 1,123,274 bytes, `cmp` clean in that epoch |
| G1 | DSP program and `.lod` untouched | sha256 equal |
| G2 | Occl run's frame-100 `fb.res` identical to the baseline run's | byte-identical |
| G3 | Per-record write counts sum to `raster_pixel_count`, every frame | PASS, 8,757,777 = 33,173/frame |
| G4 | Every non-black framebuffer pixel has a non-zero owner | PASS, 0 stray |
| G5 | Every span box contained in its DSP vertex bbox | PASS |
| G6 | Every conservatively culled set is a subset of E ∪ Z | PASS, 0 false in 30 variants |

G3's total is the strongest single check: 33,173 written pixels per frame is
the baseline figure of section 2 reproduced to the pixel from a completely
different code path. The baseline run itself re-measured 475.9 ms against the
recorded 475.2 ms over the same prefix.

Two properties of the harness are deliberate. `occl_replay.py` refuses to cache
a frame whose gate failed and records `gates_ok` in the index; `occl_analyze.py`
refuses to report anything on such a cache. Without that lock a broken run
still produced a complete, plausible table ending in `VERDICT: CLEAN`. And the
measurement target reassembles unconditionally: `make` cannot see that
`-DTREX_OCC_FIRST/-DTREX_OCC_LAST` changed, so a pilot binary would otherwise
satisfy a full campaign and silently dump only the pilot's frames.

### 2.4a What the measuring emulator actually charges for

Every millisecond in this document outside section 2.4b comes from the stock
Hatari **v2.6.1** release binary (compiled 2025-08-15 — the version banner
recorded in every `hatari_runs/` log), and the question of what its timing model
contains had never been asked. It was, at the source. The findings below are
verified against the Hatari source tree, which is not vendored into this
repository; the checkout used is `../F030Arcade/third_party/hatari`. They do not
make the figures wrong, but they bound what may be concluded from them.

**The core used charges no instruction execution time.** `--mmu true` selects
`m68k_run_mmu030` and opcode table 35. `cpuemu_35.c` contains zero calls to
`x_do_cycles`; the emitting block in `gencpu.c:607-621` sits under `#if 0` and
only a generator-internal counter is incremented. The 44 costed calls in the
whole table are `do_cycles(20)` ×22, `(34)` ×11, `(48)` ×11 — MULU.W, MULS.W,
DIVU.W, DIVS.W, in raw units against 256 units per CPU cycle. **`MULS.L` and
`MULU.L` cost exactly zero**: `op_4c00_35_ff` holds a dead `count_cycles = 0`
and nothing else. The rasterizer's row loop uses two of them per row in the
sub-pixel prestep. Emulated time is therefore bus traffic plus IO wait states;
arithmetic, register work and address computation are free.

Consequences, in order of how much they matter here:

- **Bus-dominated stages are the trustworthy ones.** The framebuffer clear is a
  flat `move.l` loop and its 14.57 ms is about as good as this model gets. The
  rasterizer's 333.2 ms, an arithmetic-heavy inner loop, is the least
  trustworthy — and it is 70% of the frame.
- **The layout sensitivity is amplified by construction.** With execution at
  zero cost, cache and bus-phase effects are 100% of the signal instead of
  diluted. The 28.1 ms from eight bytes of dead text (section 2) and the 13.5 ms
  from the delta-clear code merely being present (2.5) are real measurements of
  this model; how much survives on hardware is unknown.
- **Videl steals no cycles.** No video component calls `M68000_WaitState` — the
  only callers are acia, dsp, fdc, mfp, psg and rs232. There is a constant
  0/1/2-cycle bus raster in `src/cpu/custom.c:329-336` that applies to every
  access, but no display-driven contention. A 256x224 true-colour mode reads
  114,688 bytes per display refresh on real hardware and that cost is absent
  here.
- **The DSP ran at twice its real clock.** This bullet previously recorded the
  opposite — "the DSP ratio is as intended, contrary to first impression" — and
  that was wrong; it is corrected here (2026-08-27). The earlier reading stopped
  at the call sites, which do look correct: `newcpu.c` passes
  `2 * cpu_cycles * 2 / CYCLE_UNIT` from ten sites and `blitter.c` passes
  `2 * BlitterVars.op_cycles`, all already scaled to the DSP clock. But
  `DSP_Run()` then applied `DSP_CPU_FREQ_RATIO` (`src/falcon/dsp.h:29`, value 2)
  a **second** time, so the DSP56001 received 4 clocks per 68030 clock instead
  of the Falcon's 2 — 32 MIPS instead of 16. DSPBench v3.0b (dml) measured ~200%
  of a real Falcon on all four of its ALU/SRAM tests before the fix and ~100%
  after, in every P/X/Y internal/external combination; that the factor is
  uniform confirms the per-instruction cycle model and its external-memory
  penalty were already exact, and only the rate at which cycles were handed out
  was wrong. The same fix replaces the host-port wait-state model — the entire
  CPU-to-DSP timing model, since `dsp_core.c` has no cycle accounting — with a
  per-direction, per-size table charged once per access, read {3, 7, 10} and
  write {4, 3, 7} for byte/word/long, dropping RMS error over the eleven
  DSPBench host tests from 28.3pp to 10.4pp. What remains open is unchanged:
  `dsp_cpu.c:66` still states outright that cycle counting was simplified and
  the external DSP RAM's BCR wait states ignored — this program lives in that
  external RAM. Section 2.4b measures what the correction costs.
- **The per-frame GEMDOS writes are free here and would not be on hardware.**
  `OpCode_GemDos` costs a flat 4 cycles (`src/cpu/hatari-glue.c:291`) and the
  file work happens host-side outside emulated time, yet the writes sit inside
  the timing bracket. `trex_run.tos` already solves this: `-DTREX_RUN` zeroes
  `stats_flush_enabled` and `framebuffer_dump_enabled`, and the binary is
  layout-identical to the normal target.  In the current opaque-path revision
  both are 1,123,302 bytes and differ only in the two documented data bytes.
- **Everything is in ST-RAM.** `-tos-fastload` sets PRGFLAGS bit 0 only
  (`tools/vlink/tosopts.c:25-30`), no TTRAMLOAD/TTRAMMEM, and there is no
  `Malloc` call in the renderer. Hatari models ST-RAM as `CE_MEMBANK_CHIP16`
  without burst bits while TT-RAM is `FAST32` with them, and the cache-line
  burst paths test for `FAST32` — so a line miss fetches 4 bytes, not 16. If a
  real Falcon's controller bursts, hardware would be *faster* than the model on
  code-heavy loops. Whether it does is not established here.

One free experiment follows directly: re-run the same binary **without**
`--mmu`, which selects table 23, where the same `DIVU.W` costs 34 *full* cycles
instead of 34 raw units. The difference brackets the word MUL/DIV share of the
frame and shows how much of the layout sensitivity is a property of the core
rather than of the program. It needs no hardware and no code change.

**Run, 2026-08-28.** Stock v2.6.1, `trex_fullm.tos`, full mesh, frame-100
`fb.res` byte-identical either way; 266 frames without `--mmu` against 274 with
it, 34,134 against 34,153 pixels per frame, so the ranges are comparable to
0.1%:

| Stage | with `--mmu` | without `--mmu` | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 176.19 ms | 178.82 ms | +2.63 |
| Rasterizer | 244.93 ms | 381.35 ms | **+136.42** |
| Framebuffer clear | 14.51 ms | 14.72 ms | +0.21 |
| DSP set_frame | 12.76 ms | 14.04 ms | +1.28 |
| Ordering Table insertion | 2.55 ms | 4.29 ms | +1.74 |
| **Total** | **451.4 ms** | **593.6 ms** | **+142.2** |

**The charge lands almost entirely on the rasterizer**, exactly where this
section predicted: +55.7% on that stage against +1.5% on the packet stage.
That is the bracket the experiment was proposed to produce. It is *not* proof
that the whole 136.4 ms is word MUL/DIV — table 23's cost model was not read,
only its effect measured — but it bounds how much arithmetic table 35 gives
away, and it says the give-away is concentrated in the one stage 2.4a already
called the least trustworthy.

**Operational consequence: `--mmu true` is load-bearing.** Every millisecond in
this document was taken with it, and omitting it inflates the full-mesh
baseline from 451.4 to 593.6 ms in a way that looks like a broken build rather
than a different core. Any run compared against a figure here must pass it.

### 2.4a.1 Videl bus contention: known hardware behavior and the Hatari gap

The missing video charge is a real hardware effect, not just an emulator
implementation detail. Atari's Falcon specification describes the main
dual-purpose RAM as fast-page DRAM shared with the video system: while video
refresh is in progress, the system cannot use that RAM, and the performance
impact varies with the selected video mode. The same specification describes a
separate 64-bit video-memory data bus and an MCU-controlled `WEN` signal that
holds other masters off that bus while video data is being moved. See the
[Falcon specification draft](https://mikrosk.github.io/sparrow/falcon_specification_19911203.pdf),
sections 2.3 and 8.6.

The public timing notes are less formal but give a useful first-order model:
Videl fills an internal FIFO in bursts of 17 32-bit words, and the measured
burst sequence is 3 initial DRAM cycles followed by 16 page-mode cycles (19
16-MHz CPU-cycle equivalents). The [Falcon video hardware guide](https://www.atari-wiki.com/index.php?title=The_authoritative_guide_to_the_Falcon_video_hardware)
records the 17-word FIFO burst, while [Videl in Practice](https://mikro.naprvyraz.sk/docs/mikro/videl.html)
records the 19-cycle burst and the observed CPU halting during video loads.
These are measured community notes, not a complete Atari timing specification;
line-boundary rounding, prefetch and monitor timing still need hardware
calibration.

For this renderer's 256x224, 16-bit mode, the display reads 114,688 bytes per
frame. Applying that burst model gives about 1,687 bursts and 1.60 million
68030-cycle equivalents per second at 50 Hz, roughly 10% of the 16-MHz CPU
before accounting for line rounding, borders or sound DMA. This is an estimate,
not a physical-Falcon measurement.

Two forum sources add useful corroboration. In an [Exxos forum discussion](https://www.exxosforum.co.uk/forum/viewtopic.php?start=2330&t=1789),
mikro describes the Falcon ST-RAM as two interleaved 16-bit banks, 80-ns FPM
DRAM with a roughly 150-ns full cycle, and Videl reading 32-bit longs in the
17-long burst. The post derives about 70 ns per Videl long from the measured
19-cycle burst, which is consistent with the estimate above. The archived
[Atari-Forum Falcon FAQ](https://temlib.org/AtariForumWiki/index.php/Atari_Forum_Falcon_FAQ)
points to the original high-video-mode slowdown thread and records the useful
workload split: large ST-RAM moves slow down because the video chip occupies
the bus, while tight computation that stays in the 68030 cache is almost
unaffected. The [CT60 hardware notes](https://exxosforum.co.uk/atari/mirror/powerphenix/www.powerphenix.com/CT60/english/Fitt_sold.html)
also report timing-sensitive Videl reads and display corruption on marginal
high-speed memory boards. These are valuable calibration clues, not an
official, cycle-complete Videl specification.

The corrected Hatari does not currently model that reservation. Its CPU path
has only the fixed bus-phase raster in `src/cpu/custom.c`, while
`src/falcon/videl.c:VIDEL_renderScreen()` and the line-copy path in
`src/video.c` read ST-RAM through host-side conversion. Those reads update the
emulated picture but do not occupy the emulated ST-RAM bus or delay a CPU
access. The physical result in section 2.7 is therefore consistent with a
missing Videl charge, although the existing hardware run cannot separate that
charge from the unmodeled host-port and DMA effects.

The correct Hatari improvement is an opt-in Falcon shared-memory arbiter, not a
single average penalty added at VBL:

1. Derive per-line Videl fetch windows from the active HHT/HDB/HDE/VDB/VDE,
   line-width/offset, pixel-cycle and colour-depth registers. Schedule the
   FIFO bursts inside those windows, with the burst length and initial/prefetch
   cost configurable while the hardware value is being calibrated.
2. Before each real CPU transaction to chip ST-RAM, ask the arbiter whether its
   word or longword overlaps a Videl reservation and advance emulated time to
   the next free bus slot. Keep the existing CPU bus-phase cost and add the
   Videl wait on top. Cache hits and Fast RAM must bypass this arbiter; the
   68030's write-through stores and cache-line fills must still reserve ST-RAM
   cycles.
3. Route sound/DMA reservations through the same arbiter so Videl, record DMA
   and the CPU cannot each assume exclusive ST-RAM access. Keep
   `VIDEL_renderScreen()` as a host-side pixel conversion only; host `memcpy`
   duration must never determine emulated time.
4. Add trace counters for Videl bytes, bursts, reserved cycles, CPU wait cycles
   by read/write/cache-miss class, and DMA waits. Expose `off`, `burst-model`
   and later `calibrated` modes so existing compatibility and visual tests can
   run without the new timing until it is validated.

The first validation should be a small physical Falcon benchmark that runs its
loop from cache while reading and writing sequential ST-RAM, with Videl disabled
and then enabled across 16-bit modes and the target true-colour mode. Sweep
width, refresh rate and line offset, and compare the measured slowdown with the
burst trace. Until that measurement exists, the model should be marked
approximate and should not be used to claim a definitive 5-FPS result.

### 2.4b What the DSP-clock fix costs, measured

The corrected emulator of 2.4a was run against the freestanding prepass
configuration used throughout 2.3h: arm-2, dump frame 100, 11,500 VBLs, TOS
4.02, 4 MB, one host binary (`PREPASS.TOS`) with only the `.lod` swapped.
"Stock" is Hatari v2.6.1, the release binary; "fixed" is v2.6.1-devel carrying
the DSP clock and host-port change. Both emulators produce a **byte-identical**
frame-100 `fb.res` (`ef53b8c2…69a6`) from the same `.lod`, so the change moves
timing only — no rendering decision depends on it.

| `.lod` | Stock v2.6.1 | Fixed v2.6.1-devel | Ratio |
|---|---|---|---|
| pre-harvest, `596fc74` | 76.88 ms/frame | not run | |
| pass-2 classify cache, `5e6428a` | 60.24 ms/frame | not run | |
| post-harvest HEAD, `261c3d3` | **57.18 ms/frame** | **117.70 ms/frame** | **2.058** |

The two stock re-measurements reproduce figures already recorded in 2.3h to
within 0.16% (76.88 against 76.76) and 0.07% (60.24 against 60.28). That
agreement is what licenses reading the fixed column against the rest of this
document rather than treating it as a separate harness.

Three results follow:

- **Every DSP-side figure in this document is optimistic by ~2.06x.** The factor
  sits slightly above the 2.00 of the clock fix alone because the host-port
  recalibration ships in the same build and the prepass is host-port heavy. The
  68030-side figures are untouched: the fix does not reach the CPU core.
- **Whole-frame cost rises by only 23.9%.** The same VBL budget completes 321
  frames under stock and 259 under the fixed build. The DSP is a minority of
  frame time — the rasterizer still dominates — so doubling DSP time does not
  double the frame. This is the number that bounds how much the correction
  actually changes the optimization picture, and it is much smaller than 2x.
- **The harvest of 2.3h is worth more than recorded, not less.** HEAD measures
  57.18 ms/frame against the 60.28 recorded at site 3, so the size sites bought
  time as well as words; 2.3h and roadmap item 21 are corrected accordingly.

These remain emulator timings, not physical-Falcon timings, and the separation
required by `AGENTS.md` still applies. What the fix buys is that the DSP side is
now calibrated against DSPBench on real hardware instead of running at double
rate; the 68030 side carries every caveat of 2.4a unchanged.

### 2.4c The whole-frame baseline at the corrected clock, and what the packet stage is made of

2.4b corrected only the freestanding prepass configuration. The **whole-frame
full-mesh baseline had never been re-taken**, so every stage share, every
optimization ranking and every SSI argument in this document rested on a ledger
where the DSP ran at twice a Falcon's clock. It has now been re-taken, and the
result reorders the roadmap.

Method: one binary, `hatari_runs/gate/TREX_M68.TOS`, byte-identical to
`TREX/m68030/trex_fullm.tos` — the binary 8.2a measured — with the committed
`trex_dsp.lod`, `--mmu true`, matched frame counts, and the frame-100 `fb.res`
reproducing `d89958b3…3d16` on every run reported here.

| Stage | Stock, DSP at 2x (274 fr) | **Corrected (272 fr)** | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 176.19 ms | **260.40 ms** | **+84.21** |
| Rasterizer | 244.93 ms | 244.61 ms | -0.32 |
| Framebuffer clear | 14.51 ms | 14.58 ms | +0.07 |
| DSP set_frame | 12.76 ms | 12.90 ms | +0.14 |
| Ordering Table insertion | 2.55 ms | 2.78 ms | +0.23 |
| **Total** | **451.4 ms / 2.215 FPS** | **535.7 ms / 1.867 FPS** | **+84.3** |

Workloads match to 0.09% (34,153 against 34,121 pixels per frame). The stock
column reproduces the 460.0 ms baseline of section 2 to 1.9% and its 243.9 ms
rasterizer to 0.4%, which is what licenses reading the corrected column against
the rest of this document.

**Every 68030-side stage is flat and the entire +84.2 ms lands in one stage.**
That is 2.4b's "the fix does not reach the CPU core" confirmed on the whole
renderer instead of one command, and it is the measurement's own control: a
result that moved the rasterizer would have meant the pair was not comparable.
A corroborating detail is that `set_frame` barely moves (+0.14 ms) while the
readback moves +84.2 — the recalibrated host-port table charges reads far more
than writes (word: read 7, write 3), the animation send is write-dominated and
the readback is read-dominated.

**The packet stage is now the largest single item in the frame — 48.6%, ahead
of the entire rasterizer at 45.7%.** On the stock ledger it was 40.4% against
59.6%.

#### The wire, measured rather than inferred

Commit `d9c734ca` exposes the host-port wait-state table through the
environment (`HATARI_DSP_WS_R1/_R2/_R4/_W1/_W2/_W4`, byte/word/long, read and
write). Sweeping it isolates the wire directly. Same binary, same `.lod`,
`--mmu true`, corrected emulator:

| Host-port wait states | frames | px/frame | packet stage | set_frame | rasterizer | frame |
|---|---:|---:|---:|---:|---:|---:|
| all 0 | 272 | 34,121 | 246.25 ms | 11.53 ms | 244.67 ms | **519.7 ms** |
| calibrated (3,7,10 / 4,3,7) | 272 | 34,121 | 260.40 ms | 12.90 ms | 244.61 ms | **535.7 ms** |
| all 10 | 270 | 34,103 | 261.87 ms | 15.31 ms | 244.39 ms | **539.4 ms** |

The rasterizer reads 244.67 / 244.61 / 244.39 and the clear 14.60 / 14.58 /
14.69 across all three — flat to 0.1%, which is the control for this sweep too.

Two numbers fall straight out:

- **The host-port wait-state budget for the entire frame is 15.5 ms** (14.15 in
  the packet stage, 1.37 in `set_frame`). A completely free host port measures
  **519.7 ms / 1.924 FPS** against 535.7 / 1.867: transport work of any kind is
  worth **+0.06 FPS** in this model.
- The 0-to-10 slope gives the access count, since each unit is one 16 MHz cycle
  charged once per access: **~25,000 host-port accesses per frame in the packet
  stage and ~6,050 in `set_frame`**. That corroborates 8.2a's ~26,800-word
  estimate and section 8's 4,933-word animation figure by an independent route,
  and it puts the calibrated cost at 9.06 cycles (0.566 us) per access.

#### The resulting split

Upstream's replaced model charged 4 per byte after the first (byte 0, word 4,
long 12) against the calibrated 3/7/10. At the measured 9.06-cycle average the
mix is long-dominated, where upstream was the *more* expensive of the two, so
the host-port recalibration accounts for roughly -2 ms and **the DSP clock
accounts for essentially all of the +84.2 ms**:

| Component of the 260.40 ms packet stage | ms | share |
|---|---:|---:|
| **Exposed DSP compute / stall** | **~173** | **66%** |
| Host CPU work: record unpack and packet build | ~73 | 28% |
| Host-port wait states | 14.2 | 5% |

The DSP figure is 168-173 ms depending on the access-size mix assumed for the
upstream comparison; the conclusion does not turn on which end is taken.
**Exposed DSP time is ~32% of the whole frame** — larger than the row/span
walk, larger than the pixel loops, second only to the rasterizer as a whole.

#### What this supersedes

**The 2.3 us/word host-port calibration is not a transport cost and must stop
being used as one.** It comes from roadmap item 3, where making the index list
resident removed 25.0 ms; that change removed the DSP's receive-and-store work
along with the wire, so the figure is an end-to-end stage delta, not a wire
rate. Multiplying it by a word count — as sections 8, 8.2 and 8.2a all do to
reach a "~62 ms wire" — overstates the transport share by roughly 4x against
the 14.2 ms measured here. Those passages are corrected in place.

#### Caveats

- 2.4a's bound is unchanged and now matters more, not less: this core charges
  **no instruction execution time**, so the TOS `Dsp_BlkUnpacked` loop's own
  instruction cost is invisible. **The 14.2 ms is the modelled wire cost and is
  therefore a floor**, not a physical-Falcon transport figure. Roadmap item 14
  remains the only thing that can size the real PIO cost.
- Neither Videl bus contention nor ST-RAM burst behaviour is modelled, so the
  ~73 ms host CPU term carries 2.4a's usual caveats in the other direction.
- The measured binary carries **no occlusion prepass**. The release adds one
  whose corrected freestanding cost is 117.70 ms/frame (2.4b), against a
  FINISH window that this section shows is DSP-bound already.
- Hatari's CPU and DSP profilers were tried first and are unusable here: the
  `DspInstr` variable reads 0, and enabling either profiler makes the corrected
  build die on continue. The wait-state sweep replaced them.

### 2.4d The scheduling question, answered: what the window absorbs, and what a cold buffer costs

2.4c showed the packet stage is ~173 ms of exposed DSP compute, and that the
case for SSI/DMA is therefore overlap rather than transport. That raised two
objections which decide whether overlap is worth building, and **both are
answerable without a Falcon**. Both were run.

#### Can the schedule hide DSP work at all? Yes -- 97.5% of it

The occlusion prepass is an ideal probe: a known quantity of DSP work, with a
known freestanding cost, switched into the FINISH window by a single byte.
`hatari_runs/arm0_fixed` and `arm1_fixed` are the same `PREPASS.TOS` differing
in exactly one byte at file offset 9604 (`prepass_arm`, 0 against 1) -- the
equal-layout A/B this document requires -- on the corrected emulator with
`--mmu true`, both reproducing the recorded hold-frame hash `e66d4d43...`:

| Stage | Disarmed (407 fr) | Armed (408 fr) | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 241.77 ms | 245.15 ms | +3.38 |
| Rasterizer | 234.32 ms | 233.65 ms | -0.67 |
| Framebuffer clear | 14.53 ms | 14.57 ms | +0.04 |
| DSP set_frame | 12.64 ms | 12.77 ms | +0.13 |
| Ordering Table insertion | 2.20 ms | 2.30 ms | +0.10 |
| **Frame** | **505.9 ms / 1.977 FPS** | **508.9 ms / 1.965 FPS** | **+3.0** |

Workloads match to 0.02% (38,510 against 38,518 pixels per frame).

The same prepass, the same `.lod`, costs **117.70 ms/frame** freestanding in
arm-2 (2.4b). Scheduled into the FINISH window it costs **3.0 ms of frame
time**: **114.7 ms hidden, 97.5% absorbed.** The window has deep spare DSP
capacity and the mechanism that exploits it -- the FINISH hook plus roadmap
item 12 stage 1's cross-frame animation send -- already exists and needed no
new transport.

#### Then why is the record work exposed? Because the DSP cannot buffer a frame

Not for want of window: the rasterizer is ~234 ms here and the record work is
~173 ms, so it would fit. The obstacle is memory. One frame of records is
**1,149 survivors x 18 words = 20,682 words**, against a *total* X space of
16,384 words that 4.2 and the DSP README show is already allocated to the top;
`triangle_out` is 576 words, exactly one 32-triangle chunk. The DSP physically
cannot hold a frame's records, which is why the chunk protocol exists.

So the records must leave the DSP as they are produced, and during the
rasterization window the host is busy and cannot service that transfer. **That
is the case for SSI/DMA, and it is a structural one rather than an arithmetic
one**: it is the only mechanism that can drain the DSP into host memory while
the CPU rasterizes. The 14.2 ms of PIO it also deletes is incidental.

#### Does a cold DMA buffer cost extra? No -- bounded at approximately zero

Roadmap item 12 stage 2 attributes its regression partly to "a deferred unpack
re-reads 59 KB cold", and an SSI record stream would hand the CPU 80.8 KiB to
read cold at the frame boundary. Disabling the 68030 data cache entirely
(`--data-cache false`, which the `--mmu` core honours through
`read_dcache030_mmu_*`) is a **stronger** perturbation than a cold buffer --
every read misses, always -- so it bounds the penalty from above. Same
`TREX_M68.TOS`, same `.lod`, gate hash clean on both:

| Stage | D-cache on (272 fr) | D-cache off (268 fr) | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 260.40 ms | 258.60 ms | **-1.80** |
| Rasterizer | 244.61 ms | **316.53 ms** | **+71.92** |
| Framebuffer clear | 14.58 ms | 14.78 ms | +0.20 |
| DSP set_frame | 12.90 ms | 12.76 ms | -0.14 |
| Ordering Table insertion | 2.78 ms | 2.74 ms | -0.04 |
| **Frame** | **535.7 ms / 1.867 FPS** | **605.8 ms / 1.651 FPS** | **+70.1** |

Workloads match to 0.04% (34,121 against 34,109 pixels per frame, 1,160 against
1,161 packets).

**The packet stage does not use the data cache.** Removing it moves the
unpack/packet-build path by -1.8 ms -- negative, inside frame-mix noise -- in
the same run where the rasterizer loses 71.9 ms. That 71.9 ms is the control:
it proves the knob works and that the model is sensitive to exactly this
effect.

The mechanism is plain once measured: the unpack writes a 2.3 KB chunk and
reads it back through a **256-byte** data cache, so by the time the read
reaches the start, the end has evicted it. Every read misses today. A DMA'd
80.8 KiB buffer read cold also misses every read. There is no cache benefit to
lose, so there is no penalty to pay.

**Consequence for item 12.** Its stated cold-re-read cause does not survive
measurement. Stage 2's 14.2 ms must come from the other causes it names -- the
service-hook overhead added to the rasterizer, and breaking 4.1d's DSP/host
chunk interleave. Both are *scheduling* effects, and neither is inherited by a
design where the transfer is done by hardware and the unpack happens in one
block at the frame boundary.

#### Separate finding: the data cache is worth 71.9 ms to the rasterizer

That is 29% of the rasterizer and 13% of the frame, and it had never been
measured. Two consequences. The rasterizer's remaining time is substantially
data-cache-bound, which is a lead for the next pass in the series of item 11
and section 3.9 -- and unlike the instruction-cache work, nothing has yet been
done about data locality in the texture/CLUT path. And any change that
disturbs that locality is expensive by the same amount, which is a sharper
version of the warning section 2 already gives about layout.

#### Where the SSI case stands after both experiments

| Question | Answer | Basis |
|---|---|---|
| Can the schedule hide DSP work? | Yes, 97.5% of 117.7 ms | prepass A/B, above |
| Is there window capacity? | ~234 ms rasterizer against ~173 ms record work | 2.4c stages |
| Why not hidden today? | DSP cannot buffer a frame: 20,682 words against a full 16,384-word X space | memory map |
| Does a cold DMA buffer cost extra? | No, bounded at ~0 | data-cache A/B, above |
| What is the transport worth? | 14.2 ms | 2.4c wait-state sweep |
| What is the overlap worth? | ~~up to ~173 ms: 362.7 ms / 2.76 FPS~~ **corrected by 2.4f: capped by the window at 112.5 ms, so 423.2 ms / 2.36 FPS** | 2.4f capacity sweep |

**Every emulator-answerable objection to the overlap design has now been
tested, and none of them killed it.**

#### What is still not answered

- **DMA bus contention is untouched and is now the only significant unknown on
  this path.** The 68030 and the DMA channel would contend for ST-RAM, and
  2.4a records that this emulator models no Videl contention either. Hardware
  only; roadmap item 14.
- **The cold-read bound is a statement about this memory model** -- but a
  better-founded one than first written. 2.4a notes ST-RAM is modelled without
  burst and flagged that a bursting Falcon would be faster than the model.
  **The Falcon does not burst** (section 3.10 and its reference): the 68030
  reaches ST-RAM over a 16-bit bus with no burst support, so a cache line fills
  a word at a time there too. The emulator is right on this point and the
  "approximately zero" transfers better than this bullet originally allowed.
  It remains an emulator result, not a Falcon measurement.
- The 2.76 FPS ceiling assumes the exposed DSP term goes to zero. Any real
  design leaves some of it, and pays whatever contention costs.

### 2.4e The release build, measured at last

Every timing in this document up to here belongs to a *diagnostic* build.
`TREX.TOS` adds `-DTREX_PREPASS -DTREX_RELEASE -DTREX_FPS` on top of
`-DTREX_RUN`, and section 2 has said since the release existed that its table
"is not a release timing claim". It is measured here.

**How, and why not the obvious way.** The release defines `TREX_RUN`, which
zeroes `stats_flush_enabled`, so it writes no `render_stats.res` and cannot be
timed as it ships. The obvious move -- rebuild without `TREX_RUN` -- is
**unsound**, and the Makefile comment asserting otherwise was wrong (it is
corrected in the same change as this section). `TREX_RUN` does keep the two
flags at equal `dc.l` size, but it *also* drops the
`bsr trex_write_render_stats` from `trex_shutdown`, which shifts the text after
it: `cmp -l` between `TREX.TOS` and the same source without `TREX_RUN` reports
**3,681 differing bytes in a 9,948-byte text section**, mostly address operands
moved by two. Section 2 records eight bytes of text moving the rasterizer
28.1 ms, so that comparison cannot carry a timing.

What is sound is patching the linked binary: setting `stats_flush_enabled` to 1
gives a binary differing from the shipped release in **exactly one byte**,
layout-identical by construction -- the same discipline as 2.3f's `prepass_arm`
patch and 3.8's one-byte opaque gate.

**The offsets are build-specific, and the ones first published here are now
stale.** They read 1,177,883 and 1,177,887 when this section was written; on
the current `TREX.TOS` the correct bytes are **1,178,137**
(`stats_flush_enabled`) and **1,178,141** (`framebuffer_dump_enabled`), 254
further on. Following the old numbers patches unrelated data, and the run then
writes no `.res` at all rather than failing loudly.

Re-derive from the link map rather than by `cmp -l` against a no-`TREX_RUN`
build -- it is cheaper, and it does not rest on a second build's layout:

```bash
./tools/vlink/vlink TREX/m68030/build/TREX.o -tos-fastload -b ataritos -s \
  -e start -M/tmp/trex.map -o /tmp/TREX_relink.TOS
cmp /tmp/TREX_relink.TOS TREX/m68030/TREX.TOS   # must be identical
grep stats_flush_enabled /tmp/trex.map          # linked address
```

File offset = linked address + 28 for the TOS header, and the flag is the
**low byte** of that longword (+3). The two flags are adjacent zero longwords,
which identifies them on sight; and a run whose patch landed writes
`render_stats.res`, which is the functional check to take before trusting any
number from it.

Measured on the corrected emulator, `--mmu true`, 270 frames on both sides,
workloads matched to 0.04% (34,103 against 34,091 pixels per frame):

| Stage | Diagnostic (3.11) | **Release** | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 235.31 ms | 239.04 ms | +3.72 |
| Rasterizer | 240.65 ms | 241.46 ms | +0.81 |
| Framebuffer clear | 14.56 ms | 14.59 ms | +0.04 |
| DSP set_frame | 13.07 ms | 13.24 ms | +0.17 |
| Ordering Table insertion | 2.39 ms | 2.39 ms | +0.00 |
| present + FPS overlay | 0.02 ms | 0.06 ms | +0.04 |
| **Frame** | **506.4 ms / 1.975 FPS** | **511.2 ms / 1.956 FPS** | **+4.8** |

**The release costs 4.8 ms over the diagnostic build**, and **3.72 ms of that
is the occlusion prepass** -- independently consistent with 2.4d's armed/
disarmed A/B, which put it at +3.38 ms in the packet stage and +3.0 ms overall
on a different binary pair. **The FPS overlay costs 0.04 ms per frame**, which
is what the design intended: it draws into the present stage, after the
rasterizer timer closes. The rasterizer's +0.81 ms is not the prepass making
work (armed culling makes slightly *less*, as 2.4d shows) but the release's own
text layout -- `TREX_RELEASE` alone changes the `.LOD` filename literal from
twelve bytes to nine -- and it sits well inside the band section 2 documents
for layout effects.

**Cross-checked against the program's own readout.** `gpu_draw_fps` is
instantaneous, `20000/ticks` at the 200 Hz tick's 5 ms resolution. Dumping
frame 100 from the release (both flag bytes patched) shows **01.86**, i.e. a
~537 ms frame, against the 511.2 ms mean over 270. That is the expected
relationship rather than a discrepancy: frame 100 is the close-up checkpoint,
chosen as the `fb.res` gate precisely because it covers an order of magnitude
more pixels than the rest of the sequence. The render is intact and the overlay
is legible, so this also confirms the release path end to end -- prepass armed,
`TREX.LOD` loaded under its release filename, page flip and overlay all working.

The caveats of 2.4a apply unchanged, and this is still an emulator figure: no
release timing has been taken on a Falcon either.

### 2.4f The cross-frame window, sized: 112.5 ms spare with the prepass armed

2.4d proved the FINISH window absorbs DSP work — 114.7 ms of the prepass's
117.70 — but it could not say **how much room is left**, and that number is
what decides roadmap item 15. A window with a few spare milliseconds makes
SSI/DMA pointless; a window with a hundred makes it the largest remaining item.
The prepass A/B cannot answer it, because it reports one point on a curve and
leaks 3.0 ms, which is equally consistent with "just barely fits" and "fits ten
times over".

#### The instrument

A calibrated load of settable size, hooked at the very END of
`command_finish_animated_frame`, after `prepass_run` and
`cache_light_directions_x` have both released the `prepass_order` overlay so it
can interact with neither. It touches **no memory at all**:
`PROBE_OUTER` x 32 NOPs per unit under a hardware `DO`. That is deliberate — a
load with its own X/Y traffic would confound window capacity with bus
contention, so this measures the window's **time** capacity and says nothing
about contention.

`y:probe_units` is a `dc` sitting in one of the four retired pad words after
`prepass_tp_save`, so **no other symbol moves** and the assembler emits it as
its own one-word `_DATA Y 00DB` block. The whole sweep is therefore driven by
patching **one word of the linked `.lod`**
([`tools/probe_units.py`](tools/probe_units.py)): every point shares a
byte-identical host binary *and* a byte-identical DSP program. That is a
stronger equal-layout guarantee than the one-byte host patches of 2.3f and
2.4e, which at least changed a host data byte.

A shipping build sets `probe_units = 0` and pays three instructions per frame,
the same contract the prepass hook states. Program extent moved `P:$094D` ->
`P:$0979`, leaving **70 words** below the `P:$09BF` ceiling of 4.2.

#### Why the sweep needs no freestanding mode

Let frame *i* have spare capacity *W_i*. A load *L* leaks `max(0, L - W_i)`, so

```text
leak(L) = E[max(0, L - W_i)]
```

which is convex, lies **above** its own asymptote everywhere, and tends to
`L - E[W]` once *L* exceeds every frame's capacity. The saturated tail is a
straight line whose **slope calibrates the millisecond axis** and whose negated
intercept **is the mean spare capacity**. Both fall out of data taken in the
measurement's own configuration, so there is no run-now mode, no new host
command, and no host code at all — the reason this probe adds nothing to the
68030 side that could move its layout.

#### Method

`trex_prepass.tos`, corrected emulator, `--mmu true`, `prepass_arm` patched at
file offset 10053 and read back. Frame-mix contamination is the trap here: the
choreography's per-frame pixel workload varies by an order of magnitude, so a
mean over 117 frames is not comparable with one over 108. The driver therefore
**searches the VBL budget until every point lands on exactly 200 frames**
rather than fixing the budget. All points below report **200 frames and an
identical 29,101 px/frame** (29,110 disarmed), and **every run in all four
sweeps produced the same `fb.res` hash `d89958b3…3d16`** — the probe changes
timing and nothing else, at loads up to 523 ms.

#### The measurement

Prepass **armed**, the shipping configuration, 128-cycle unit:

| units | load ms | frame ms | leak ms | absorbed | absorbed % |
|---:|---:|---:|---:|---:|---:|
| 0 | 0.0 | 502.45 | 0.00 | — | — |
| 8,000 | 63.9 | 503.57 | 1.12 | 62.7 | 98.2% |
| 16,000 | 127.7 | 523.75 | 21.30 | 106.4 | 83.3% |
| 24,000 | 191.6 | 581.52 | 79.07 | 112.5 | 58.7% |
| 32,000 | 255.4 | 645.42 | 142.97 | 112.5 | 44.0% |
| 48,000 | 383.1 | 773.10 | 270.65 | 112.5 | 29.4% |
| 65,535 | 523.1 | 913.08 | 410.63 | 112.5 | 21.5% |

A finer sweep on the 32-cycle build maps the region that matters:

| load ms | 8.0 | 16.0 | 23.9 | 31.9 | 47.9 | 63.9 | 79.8 | 95.8 | 111.8 | 130.8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| leak ms | 0.07 | 0.05 | 0.12 | 0.15 | 0.32 | 1.15 | 2.45 | 6.22 | 12.67 | 23.20 |
| absorbed % | 99.1 | 99.7 | 99.5 | 99.5 | **99.3** | 98.2 | 96.9 | **93.5** | 88.7 | **82.3** |

**The rasterizer reads 230.57–231.25 ms across all 25 runs** — flat to 0.3%
while frame time nearly doubles. That is this sweep's control, and it is the
same control 2.4c's wait-state sweep used.

#### Results

- **Mean spare capacity with the prepass armed: 112.5 ms/frame.** Fitted from
  the saturated tail; the four tail points recover it as 112.53, 112.53, 112.48
  and 112.52.
- **With the prepass disarmed: 221.3 ms/frame** (tail points 221.36, 221.30,
  221.30, 221.34).
- **The millisecond axis is measured, not modelled: 7.982 and 7.981 us/unit on
  the two sweeps against a nominal 8.000** (128 cycles at 16 MIPS) — **−0.22%
  and −0.24%.** This is also an independent confirmation of commit `d9c734ca`'s
  corrected DSP clock, arrived at from frame times rather than from the
  emulator's own cycle accounting.
- **The two independently assembled probe builds agree.** 63.9 ms of load
  absorbs 62.7 ms on the 32-cycle build and 62.7 ms on the 128-cycle build.

#### Two cross-checks against previously published numbers

`E[W]` disarmed minus armed is **108.8 ms** against the prepass's 117.70 ms
freestanding cost (2.4b). These are **not** required to be equal and the
direction is predicted: since `E[max(0, W-P)] >= E[W] - P`, the apparent
reduction must be **less** than the true cost, bounded below by
221.3 − 117.7 = 103.6 ms. The measured 112.5 sits inside that bound.

Arming the prepass costs **+4.35 ms** here (498.10 -> 502.45) against 2.4d's
+3.0 ms on the hold-291 prefix — same sign, same order, different frame mix.
Armed also writes fewer pixels (29,101 against 29,110), the direction 2.3f
requires of sound culling.

#### What this changes

**The knee is soft, and that is a result, not noise.** Absorption degrades from
99% to 82% over the 48–131 ms range rather than falling off a cliff, because
window capacity varies frame to frame with the rasterizer's own load. There is
a *distribution* of capacity, not a number, and 112.5 ms is its mean. Anything
scheduled into the window should be sized against the **99% column (~48 ms)**,
not against the mean.

**2.4d's overlap ceiling is not reachable.** Its table offers "up to ~173 ms:
362.7 ms / 2.76 FPS" for a perfect transport, on the assumption that the
exposed DSP term can go to zero. It cannot: the window caps what any transport
can hide at 112.5 ms, against ~246 ms of total record compute. That row is
corrected in place. A perfect SSI/DMA transport on this workload is worth
**535.7 − 112.5 = 423.2 ms / 2.36 FPS**, not 2.76 — still the largest single
item on the open roadmap, but 0.4 FPS smaller than advertised, and that is
before the DMA bus contention of item 14, which remains unmeasured.

**The window is made of rasterizer time, so item 11 spends it.** Every
millisecond the rasterizer gives up is a millisecond of window gone. The
campaign that took the rasterizer from 517.3 to 319.8 ms also cut the capacity
of the window that item 15 wants to fill. The two items are in direct
competition and this had not been stated.

#### The resident probe costs nothing, re-measured on the release

The probe stayed in the shipping `.lod` at `probe_units = 0` until 2.4k's
prelight pass took its program words (it is `WINPROBE=0` in the default build
now, and re-assembles only beside `OBJLIGHTS=0`), so its cost had to be shown
rather than argued. The release re-measured by 2.4e's method on the
**current** artefacts -- `TREX.TOS` unchanged, `TREX.LOD` carrying the probe --
at a matched frame count:

| | 2.4e (before) | with the probe `.lod` |
|---|---:|---:|
| frames | 270 | 270 |
| px/frame | 34,103 | 34,094 |
| DSP readback + packet build | 239.04 ms | 239.87 ms |
| Rasterizer | 241.46 ms | 240.20 ms |
| Framebuffer clear | 14.59 ms | 14.52 ms |
| DSP set_frame | 13.24 ms | 13.00 ms |
| Ordering Table insertion | 2.39 ms | 2.63 ms |
| **Frame** | **511.2 ms / 1.956 FPS** | **510.83 ms / 1.958 FPS** |

Workloads match to 0.03%; the frame moves **−0.37 ms, or −0.07%**, which is
inside the run-to-run band. The neighbouring 271-frame point reads 511.13 ms /
1.956 FPS, reproducing 2.4e's figure exactly. Three DSP instructions per frame
is what it costs, as the hook's comment claims.

#### Caveats

- The load has **no memory traffic**. Real record work would contend with the
  host for ST-RAM through the same 16-bit bus, so 112.5 ms is an upper bound on
  what real DSP work would fit. Bounding that gap needs item 14's hardware.
- 2.4a applies unchanged: this core charges no instruction execution time, and
  none of this is a Falcon measurement.
- Measured on `trex_prepass.tos` over frames 0–199, not on the release binary
  over the full choreography.
### 2.4g The DSP ran at twice Falcon speed; re-measured on a corrected emulator

**This section and 2.4b/2.4c re-measured the DSP-clock correction
independently, and they agree.** They were written on separate lines of work.
The whole-frame numbers land at 534.2 ms / 1.87 FPS here against 2.4c's
535.7 ms / 1.867, the regression at +84.5 ms against +84.3, and every
68030-side stage matches to a few tenths -- two runs of the same experiment
agreeing to about 0.3%, which is the strongest evidence either carries. 2.4c
reports to two decimals and splits the packet stage further; read it as the
authoritative baseline and this section for the diagnosis and the recipe.
**One result here was wrong and is retracted below**: the host port's share is
not zero.

Section 2.4a bounded what the measuring emulator charges for and cleared the
DSP clock rate. That clearance was wrong, and it was wrong in the direction
that matters most to this pipeline: **stock Hatari grants the Falcon DSP four
clocks per emulated 68030 clock instead of two**, so the DSP56001 ran at 32
MIPS against the Falcon's 16. Every caller already scales CPU cycles by the
ratio before calling `DSP_Run` — `src/cpu/newcpu.c` passes
`2 * cpu_cycles * 2 / CYCLE_UNIT` at ten sites, `src/blitter.c` passes
`2 * BlitterVars.op_cycles` — and `DSP_Run` then applied it a second time in
`save_cycles += nHostCycles * 2`. The per-instruction cycle model was already
exact, external-RAM penalty included; only the rate at which cycles were handed
out was doubled.

The corrected emulator is the `AnimaInCorpore/hatari` build vendored in the
sibling `F030Arcade` repository at `third_party/hatari`, branch `main` at
`f0736b24` (`v2.6.1-476-gf0736b24`) with a local one-line change to
`DSP_Run()`. It carries a second, coupled fix: the CPU-to-DSP host port. Stock
charges wait states only for the second and later bytes of an access; the
corrected build replaces that with a per-direction, per-size table charged once
per access — read 3/7/10 and write 4/3/7 clocks for byte/word/long
(`DSP_HostPort_WS_Read` / `_Write` in `src/falcon/dsp.c`, overridable through
`HATARI_DSP_WS_R1`..`_W4`). Fixing the DSP without the port is not an option:
with the DSP at true speed and the port untouched, the CPU outruns it in a way
hardware never does.

**The calibration behind that build is not this repository's measurement.** It
is recorded in `F030Arcade/hatari.md` against DSPBench v3.0b with real-Falcon
reference columns: stock lands at ~200% of hardware MIPS in all four P/X/Y
internal/external combinations, the corrected build at ~100% (16.045 / 8.021 /
16.045 / 5.347 Mips against 16.000 / 8.000 / 16.000 / 5.333), and the RMS error
over the eleven host-port tests falls from 28.3pp to 10.4pp. Cite it as that
repository's result. What follows is this repository's.

#### The controlled A/B

One binary, `make trex_m68030`, byte-identical to the build from commit
`4ea4f3a` (`cmp` against a clean worktree build; the SSI work in the tree is
entirely inside `ifd TREX_SSI_*` and assembles to nothing here). One command
line. The same 265-frame prefix both times, converged exactly by adjusting
`--run-vbls` until `render_stats.res` reports 265 completed frames. **Only the
emulator binary differs.**

| Stage | stock 2.6.1 | corrected DSP + host port | Delta |
|---|---:|---:|---:|
| DSP set_frame | 12.8 ms | 13.2 ms | +0.4 ms |
| DSP readback + packet build | 175.6 ms | **259.7 ms** | **+84.1 ms** |
| Framebuffer clear | 14.5 ms | 14.5 ms | 0.0 ms |
| Ordering Table insertion | 2.6 ms | 2.3 ms | -0.3 ms |
| Software span rasterizer | 243.8 ms | 244.0 ms | +0.2 ms |
| Present | 0.0 ms | 0.0 ms | 0.0 ms |
| **Total** | **449.7 ms / 2.22 FPS** | **534.2 ms / 1.87 FPS** | **+84.5 ms (+18.8%)** |

**The entire regression is one stage.** 84.1 ms of the 84.5 ms lands on DSP
readback and packet build; every other stage moves less than half a millisecond,
and the rasterizer — 54% of the frame — moves 0.2 ms. That is the signature the
mechanism predicts, and it is the strongest available evidence that the
corrected build perturbs nothing on the CPU side. The noise floor is smaller
than the numbers being read: a straight repeat of the corrected run reproduces
534.2 ms/frame and every stage to within 0.2 ms.

Output is untouched. The frame-100 `fb.res` reproduces the recorded full-mesh
checkpoint `d89958b3…3d16` under both emulators and is byte-identical between
them; both runs write the same cumulative 9,049,666 pixels and link the same
1,149 survivor packets on the final frame. **The corrected build changes timing
only, not what the program computes.**

#### Which half of the fix costs the 84 ms

The port constants are environment-overridable, so the two mechanisms separate
cleanly. Upstream charges nothing for an access's first byte and 4 clocks for
each later one, which is exactly `R1/W1=0`, `R2/W2=4`, `R4/W4=12`: setting those
on the corrected binary gives the true DSP clock with upstream's port model.

| Configuration | packet stage | frame |
|---|---:|---:|
| stock 2.6.1 (DSP 2x fast, upstream port) | 175.6 ms | 449.7 ms / 2.22 FPS |
| corrected DSP clock, upstream port | 263.9 ms | 538.4 ms / 1.86 FPS |
| corrected DSP clock, corrected port | 259.7 ms | 534.2 ms / 1.87 FPS |
| corrected DSP clock, **no port charge at all** — **RETRACTED, see below** | 259.8 ms | 534.1 ms / 1.87 FPS |

**The DSP clock is the whole story: +88.7 ms.** The host-port recalibration is
worth **-4.2 ms** to this program — a small net *gain*, because its traffic is
dominated by block writes, and the new table charges a word write 3 instead of 4
and a long write 7 instead of 12.

**The last row does not reproduce, and it is retracted.** It was re-run on
2026-09-01 against the same corrected emulator (`d9c734ca`), on the current
build rather than this section's: forcing all six constants to zero moves the
frame by **14.4 ms**, not by 0.1.

| Configuration | packet stage | set_frame | rasterizer | frame |
|---|---:|---:|---:|---:|
| calibrated, run 1 | 225.0 ms | 13.3 ms | 241.6 ms | 497.2 ms / 2.01 FPS |
| calibrated, run 2 | 225.1 ms | 13.2 ms | 241.8 ms | 497.2 ms / 2.01 FPS |
| all six constants 0 | 211.7 ms | 11.3 ms | 242.4 ms | 482.8 ms / 2.07 FPS |

The calibrated run is repeated as its own control: run-to-run noise is 0.1-0.2
ms per stage and 0.0 ms on the frame, so the 14.4 ms is about a hundred times
noise. It lands as **13.4 ms in the packet stage and 1.9 ms in `set_frame`**,
with the rasterizer flat at +0.7 ms and the frame-100 checkpoint hashing
`d89958b3...3d16` in all three runs. **2.4c's wait-state sweep is the
independent confirmation**: taken at the pre-unpack state on a separate line of
work, it measures 14.15 ms in the packet stage and 1.37 ms in `set_frame`,
corroborating both the magnitude and the way it splits, and it reaches the
figure by a three-point sweep (0 / calibrated / 10) this two-point re-run does
not attempt.
**The port's wait-state bill is a real term in this program's frame time.**

**How the original row came to read 0.1 ms is not established.** The obvious
explanation — a Hatari without the knobs, whose six `getenv` calls would all
miss silently — is ruled out by the row above it in the same table: `upstream
port` differs from `corrected port` by 4.2 ms, which happens only if the
environment override took effect in that very run. The mechanism is also
correct on inspection and does honour a zero value (`src/falcon/dsp.c:889`
tests `getenv(...) != NULL` before `atoi`), so a zeroed constant is applied
rather than treated as unset. Treat the retracted row as an unexplained bad
run, and give any future wait-state sweep a same-binary repeat as its control.

That upstream's model costs +4.1 ms stands, and its reading is unchanged: the
extra charge can only bite where the CPU runs ahead of the DSP, which is the
bulk `Dsp_BlkUnpacked` upload path (long write 12 against 7), and is invisible
everywhere the stage is already waiting on the DSP.

That splits the 259.7 ms stage about as far as these timers can:

| term | ms/frame | how it is known |
|---|---:|---|
| DSP-rate-sensitive | ~177 | the only part that moved when the clock halved: +88.7 ms on a doubling |
| host-port wait states | ~13 | measured directly, re-run above, packet-stage share only |
| CPU-side unpack and packet build | ~69 | the residual |

The ~177 ms is a **measured-delta-derived estimate**, not a timer reading: it
assumes the rate-sensitive part scales exactly with the clock, which is what a
halved clock on a fixed instruction stream should do but is not independently
instrumented. The port term is measured on the current build, where the stage
is 225.0 ms, and carried back here unrescaled, so it is approximate at this
stage size; the master-line sweep reading 14.15 ms at 260.40 ms suggests it is
close. The residual falls from the ~83 ms this section first published to
~69 ms by exactly that much. It is bus traffic only — 2.4a's core prices
instruction execution at zero — so it remains a floor for the CPU-side cost on
hardware, not an estimate of it. Any future reasoning about this program's
transport should treat the port as costing about 14 ms/frame, the DSP rate as
the term that moved, and the CPU-side figure as understated.

#### Cross-check on the other core

Section 2.4a's "free experiment" — run without `--mmu`, which selects a core
that charges instruction execution time — doubles as a control on this result,
since it changes the CPU model while leaving the DSP model alone. Same binary,
same 265-frame prefix, `--cpu-exact --compatible --data-cache`:

| Stage | stock 2.6.1 | corrected | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 178.3 ms | 261.4 ms | +83.1 ms |
| Software span rasterizer | 381.4 ms | 379.0 ms | -2.4 ms |
| set_frame + clear + OT + present | 33.4 ms | 33.0 ms | -0.4 ms |
| **Total** | **593.6 ms / 1.68 FPS** | **673.7 ms / 1.48 FPS** | **+80.1 ms (+13.5%)** |

The packet-stage delta is +83.1 ms here against +84.1 ms on the MMU core — the
same number within noise, from a core that prices the rasterizer 56% higher
(381.4 against 243.8 ms, which is 2.4a's bracket on the word MUL/DIV and
execution-time share, now measured). **The DSP-stage regression is a property of
the DSP model and not of the CPU core**, so it survives whichever core later
work decides is the honest one.

#### What this changes in the rest of this document

- **The transport is now the largest stage in the frame.** DSP readback and
  packet build goes from 39.0% to 48.6%; the rasterizer falls from 54.2% to
  45.7%. For the whole life of this document the rasterizer has been the thing
  to optimize. On the corrected model it is no longer the biggest item.
- **The three-FPS gate roughly doubles.** The distance from the frame to
  333.3 ms was 126.7 ms against 8.2a's 460.0 ms stock-clock baseline. Against
  this build's 534.2 ms it was **200.9 ms**, and after 2.4i's light cache the
  re-measured gate in section 8.2 is **193.3 ms**. Section 8.2a already
  concluded that three FPS does not follow from any identified optimization;
  that conclusion is now much stronger, and the ~66 ms its two named levers
  would buy lands near 461 ms / 2.17 FPS rather than near 395 ms / 2.53 FPS.
- **Item 15 — moving the record stream off host-port PIO — gains, in relative
  terms.** It targets the stage that is now half the frame. Nothing measured
  here says the SSI/DMA path is easier or that section 7.4's hardware gates got
  smaller; what changed is only that the prize is larger.
- **The stage figures above 2.4g are not re-tabulated.** Deltas measured inside
  the rasterizer or the clear (3.5, 3.6, 3.8, 3.9, 2.5) are unaffected — those
  stages move less than half a millisecond between the two emulators. Deltas
  measured on the DSP or packet stage (2.3a-2.3i, 4.x) were taken with the DSP
  at double speed and should be read as lower bounds on their true cost, not
  re-scaled by a constant: none of them was re-measured here.

#### The recipe, which had never been written down

The 460.0 ms baseline's exact command line was not recorded anywhere in this
repository, which is why reproducing it required reconstructing it from 2.4a's
`--mmu true` finding. This is the recipe, and `make measure` runs it:

```sh
hatari --machine falcon --cpulevel 3 --cpuclock 16 --mmu true \
  --patch-tos true --fast-boot true --tos tos402.img \
  --dsp emu --memsize 4 --ttram 0 --monitor rgb \
  --frameskips 4 --sound off --benchmark --confirm-quit off \
  --harddrive <rundir> --auto 'C:\TREX_M68.TOS' --run-vbls 7710
```

`<rundir>` holds `TREX_M68.TOS` (the `trex_m68030` build; the 8.3 name matters,
GEMDOS truncates `trex_m68030.tos`) and `trex_dsp.lod`. 7710 VBLs is the
265-frame prefix on the corrected build, 6583 on stock; a change to the program
moves both, so re-converge rather than reusing the constant.
`tools/decode_render_stats.py` turns the resulting `render_stats.res` into the
tables above.

Reconciling with the 460.0 ms of section 2 and 8.2a: this reconstruction lands
at 449.7 ms on stock, and **10.1 ms of the 10.3 ms gap sits in the packet
stage** (175.6 against 185.7). The rasterizer reproduces to 243.8 against 243.9 ms and the
overhead stages to 29.9 against 30.4 ms. A residual confined to exactly the
stage that the DSP and host-port models drive is consistent with the original
figures having come from a different 2.6.1-devel build rather than from the
Homebrew 2.6.1 release used here; it is not explained further, and the A/B above
does not depend on it, since both of its columns were taken on this machine with
this recipe.

**Everything above is emulator timing.** The corrected build is calibrated
against a real Falcon's DSPBench figures, which makes its DSP throughput far
better founded than what it replaces, but 2.4a's bound still holds for the rest
of the model and no figure in this document has been taken on a Falcon.

### 2.4h The DSP-side A/Bs, re-taken at the corrected clock

2.4g re-measured the frame. It left every measurement that isolates *DSP* work
standing at figures taken with the DSP at double speed, and those are the ones a
halved clock should move most. This is that campaign: the same 265-frame prefix,
the same recipe, and in every case **one binary with one byte patched**, which
is the only comparison 2.1 accepts. Each variant was verified with `cmp -l` to
differ from its reference in exactly one byte before it was run.

#### The occlusion prepass

`prepass_arm` selects four configurations of `trex_m68030_prepass` — 0 off,
1 inline and armed at startup, 2 freestanding and timed per frame, 3 a null
command through the same timed bracket.

| arm | | prepass | packet stage | frame |
|---|---|---:|---:|---:|
| 0 | off, in-binary baseline | — | 259.8 ms | 533.6 ms / 1.87 FPS |
| 3 | null command, same bracket | 0.1 ms | 259.8 ms | 533.6 ms / 1.87 FPS |
| 1 | inline, armed | not separately timed | 263.6 ms | 537.1 ms / 1.86 FPS |
| 2 | freestanding, timed | **117.9 ms** | 377.8 ms | 651.5 ms / 1.53 FPS |

**The freestanding prepass costs 117.9 ms/frame against 2.3h's 60.28.** The
ratio is 1.96 — the clock halving and essentially nothing else, which is what a
pass that is pure DSP arithmetic should show. Two internal checks hold: arm 3
reproduces arm 0 to the tick, so the command protocol carries no cost of its own
and the bracket is honest; and arm 2's packet stage rises 118.0 ms over arm 0
against a prepass timer reading 117.9 ms, so the whole of the freestanding cost
lands where it is attributed. The mix differs slightly from 2.3h's figure, which
came from 11,500-VBL runs of 310 and 318 frames rather than a converged 265-frame
prefix; at a ratio this close to exactly 2 that difference is not carrying the
result.

**The armed inline prepass is no longer free, and this is the finding that
changes a conclusion rather than a number.** Arm 1 costs **+3.5 ms/frame** over
arm 0 (537.1 against 533.6), all of it on the packet stage (+3.8 ms). Sections
2.3f and 2.3h both record the FINISH window hiding the armed prepass completely,
and 2.3h's "what DSP speed would even buy" argument is built on that: the prepass
was said to sit inside the ~244 ms of raster time at no cost. At the Falcon's
real DSP clock it does not quite fit any more. The kills are still live — arm 1
writes 3,278 fewer pixels over the prefix — but that saving is 12.4 pixels per
frame and does not offset anything.

Correctness is unaffected in all four arms: every one reproduces the frame-100
checkpoint `d89958b3…3d16`, including arm 1 with kills active, which is 2.3f's
sealing rule holding. `prep_sta.res` reports `surv_max` exactly 1,194, zero
overflow and zero protocol failures, matching 2.3h's validation to the digit.

For 2.3i, the 4x4-cell experiment measured 60.28 → 74.86 ms/frame and was
rejected. Its `.lod` is not in the tree, so the pair cannot be re-run; at the
1.96 ratio measured here that comparison would scale to roughly 118 → 147
ms/frame. **That is arithmetic on this section's ratio, not a measurement**, and
it does not disturb the rejection, which rested on cell resolution not being the
binding constraint rather than on the size of the gap.

#### Lighting

`lighting_enabled`, one byte, on the shipping `trex_m68030` build:

| Stage | lighting on | lighting off | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 259.7 ms | 208.5 ms | **+51.2 ms** |
| Software span rasterizer | 244.0 ms | 243.2 ms | -0.8 ms |
| set_frame + clear + OT | 30.0 ms | 30.2 ms | +0.2 ms |
| **Total** | **534.2 ms / 1.87 FPS** | **482.2 ms / 2.07 FPS** | **+52.0 ms (+10.8%)** |

Both write the same 9,049,666 pixels and link the same 1,149 packets, so this is
shading cost alone. **Section 2.1's conclusion that "the entire cost of flat
shading is +0.20% of the frame" no longer describes this program**: the same A/B
is now 9.7% of the frame. Most of that is not the emulator. 2.1's table is the
flat-shading, reduced-mesh epoch; everything the per-corner Gouraud protocol
added in 4.4/4.4a — three rotations and light sums per survivor, four level
divisions, the 18-word record — arrived afterwards, and section 2 estimated it at
~32 ms of readback stage under the doubled clock. 51.2 ms at the corrected clock
is the same item, measured rather than estimated, on a DSP running at half the
speed that estimate assumed.

The practical consequence: **shading is the most expensive optional feature in
this frame, it is entirely DSP-side, and turning it off is the single largest
lever any A/B in this document has ever exposed.** It is not a lever anyone
wants to pull — the shading is the point — but it sizes what 4.4a's protocol
costs and it belongs in the same conversation as item 15, because it is DSP and
transport work rather than rasterizer work.

#### Gouraud bank selection

`gouraud_enabled`, one byte, same build. Section 2 records the interpolation at
**+8.1 ms**. It re-measures with the sign reversed:

| Stage | gouraud on | gouraud off | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 259.7 ms | 259.8 ms | +0.1 ms |
| Software span rasterizer | 244.0 ms | 248.5 ms | **-4.5 ms** |
| **Total** | **534.2 ms** | **538.8 ms** | **-4.6 ms** |

Per-span bank selection from the interpolated corner chain is now 4.6 ms/frame
**cheaper** than the packet's single mean-level bank. This is not an emulator
effect: it is a rasterizer figure, and 2.4g measured the rasterizer as moving
0.2 ms between the two emulators. The +8.1 ms was taken against the 428.1 ms
flat epoch, before 3.8's opaque path and 3.9's instruction-cache series rebuilt
the row loop; that rasterizer no longer exists. Layout is identical by
construction here and the repeat-run noise floor is 0.2 ms (2.4g), so -4.6 ms is
outside noise — but the mechanism is not established, and 2.1's warning about
rasterizer deltas applies to reading anything more into it.

#### The release build, measured for the first time

**2.4e measures the release too, on a later state of the program, and is the
current figure.** This subsection took it at 536.5 ms armed / 533.0 disarmed;
2.4e reports 511.2 ms / 1.956 FPS after the unpack change landed. The two are
not in conflict and neither supersedes the other's finding about the prepass:
the armed cost reads +3.5 ms here and +3.72/+3.38 ms there, which is the same
result twice. Quote 2.4e for the release's speed and this subsection for how
the release build came to be measurable at all.

Everything above is a diagnostic build. The shipped `TREX.TOS` is a different
binary — `-DTREX_RUN -DTREX_PREPASS -DTREX_RELEASE -DTREX_FPS` — and 8.2a records
why it had never been timed headlessly: `TREX_RUN` zeroes `stats_flush_enabled`,
so a bounded run writes no `render_stats.res`. That flag and
`framebuffer_dump_enabled` assemble the same `dc.l` on both branches, so setting
both to 1 is a **two-byte patch that leaves the layout identical** to the shipped
file, and 2.4a already establishes that the per-frame GEMDOS writes it re-enables
cost nothing in emulated time. `cmp -l` against the released `TREX.TOS` reports
exactly those two bytes.

| Configuration | packet stage | rasterizer | frame |
|---|---:|---:|---:|
| release as shipped (`prepass_arm` 1) | 262.9 ms | 242.8 ms | **536.5 ms / 1.86 FPS** |
| release, prepass disarmed (`prepass_arm` 0) | 259.6 ms | 242.7 ms | **533.0 ms / 1.88 FPS** |

Both reproduce the same frame-100 image as each other (`a3e27e27…7b1c`, which
differs from the diagnostic checkpoint only because 2.6's FPS overlay draws into
the render target), so the kills stay invisible here too. The FPS overlay and
page flip together measure 0.2 ms.

**The armed prepass costs the release +3.5 ms/frame and returns 12.4 pixels per
frame.** That is the same +3.5 ms the diagnostic arms measured above, reproduced
in a second binary, and it is now a **net loss**: 2.3f's deliberately
conservative 8x8-cell, 64-class yield was chosen when the prepass was free
because the FINISH window swallowed it, and at the Falcon's real DSP clock the
window no longer does. Disarming it is a one-byte change to the `prepass_arm`
default and is worth **1.88 against 1.86 FPS**.

This is an emulator result and 2.4a's bounds still apply — but it is the
DSP-timing kind of question the corrected build is specifically calibrated for,
so it is the most trustworthy sort of conclusion this harness produces. The
recommendation is not to delete the prepass: it is item 19's vehicle and 2.3h
banked program words for exactly that work. It is that **the arm should follow
the yield**, and at today's yield the arm costs more than it returns.

#### The pre-normal-cache standings

Everything measured at this point on the corrected emulator, one binary per row
except where noted, all at the converged 265-frame prefix. Section 2.4i
supersedes the shippable rows with the normal-light cache and the disarmed
release default:

| Configuration | frame | FPS |
|---|---:|---:|
| lighting off — not a shippable option, sizes 4.4a's protocol | 482.2 ms | 2.07 |
| **release, prepass disarmed — one byte from shipping** | **533.0 ms** | **1.88** |
| prepass build, arm 0 / arm 3 | 533.6 ms | 1.87 |
| `trex_m68030` diagnostic, the 2.4g baseline | 534.2 ms | 1.87 |
| **release as shipped** | **536.5 ms** | **1.86** |
| prepass build, arm 1 | 537.1 ms | 1.86 |
| gouraud off | 538.8 ms | 1.86 |
| prepass build, arm 2 freestanding | 651.5 ms | 1.53 |

The spread between the fastest shippable configuration and the slowest sensible
one is 3.5 ms. Everything larger on this list is a feature being switched off,
not an optimization.

#### What could not be re-measured

Not everything DSP-side is a live configuration:

- **4.1, 4.1a, 4.1b, 4.1c, 4.1d** are protocol-migration deltas between epochs —
  resident index list, survivors-only records, the span-setup record, the
  switch-over, wire packing. Each compares a protocol that was replaced, and the
  replaced side is no longer in the tree. They stand as history.
- **2.3b through 2.3e** are labelled historical already and describe
  configurations that no longer build.
- **2.3h's nine per-site figures** were `.lod` swaps under one host binary. The
  superseded `.lod` files are generated, not tracked, so the individual site
  deltas cannot be re-run; only the post-harvest total measured here is current.
- **4.4c** records no frame-time result to re-measure.

The general rule this campaign supports: **DSP-side figures in this document
scale by about 2 and should be read that way until re-measured, and the
conclusions built on "the DSP work is hidden" need re-checking rather than
re-scaling** — the prepass is the case where the number moved by the expected
factor and the conclusion drawn from it did not survive.

### 2.4i Frame-local normal-light cache and release disarm — implemented and measured

Per-corner Gouraud evaluates three normal indices for every surviving
triangle.  Across the complete static triangle stream, those 8,172 references
name 3,609 distinct normals.  A read-only source-order simulation of the exact
sidecar gives 3,777 hits in a 128-entry direct-mapped cache (**46.22%**).  That
is a cache-locality model before culling, not a measured runtime hit rate, but
it identified a repeated calculation with a much larger body than its lookup:
one 3x3 normal rotation and two three-light dot-product passes.

`make_triangle_shade` now caches the two clamped direct-light channel sums by
full normal index.  The low seven index bits select a slot; an exact 24-bit tag
rejects collisions.  The values are cached before the triangle-specific depth
cue, so both hits and misses execute the same two depth MPY/RND operations and
the same later level/tint quantization.  A miss follows the previous rotation,
Lambert, per-light clamp and channel-clamp sequence byte for byte, then uses an
X:R parallel move to store the raw channel sum while copying it into the depth
multiply operand.  A hit bypasses only the work whose inputs are frame matrix,
light vectors and normal index.

The cache is frame-local. `cache_light_directions_x` invalidates its 128 tags
after matrix/light state is final and, when armed, only after `prepass_run` has
released the phase overlay.  Sums need no clear because no entry is read without
a matching full tag.  The exact BUILD-phase ownership is:

| X range | Words | Owner |
|---|---:|---|
| `$3C5F-$3C70` | 18 | paired direct-light vectors from 4.4c |
| `$3C71-$3CF0` | 128 | normal-cache tags |
| `$3CF1-$3D70` | 128 | red direct-light sums |
| `$3D71-$3DF0` | 128 | green direct-light sums |
| `$3DF1-$3F15` | 293 | unused BUILD-phase tail before `prepass_scratch` |

All four cache regions overlay only the already-consumed tail of
`prepass_order`; they do not reduce `PREPASS_MAX`, touch the masks, kill bitmap
or status, change the host protocol, or widen the 18-word survivor record.
The scheduling also parks R4/N4 on the rotated-normal triple across corners
and uses R0/R3 for the rotation cursors, removing two per-corner pointer resets.

The controlled A/B used the current worktree and the corrected-clock Hatari
recipe from 2.4g.  The before run reproduced the recorded baseline exactly;
the after run was re-converged to the same 265 completed frames by setting the
VBL cap to 7,604:

| Stage | Before | Normal-light cache | Delta |
|---|---:|---:|---:|
| DSP set_frame | 13.0 ms | 13.2 ms | +0.2 ms |
| DSP readback + packet build | 259.8 ms | **252.1 ms** | **-7.7 ms** |
| Clear + OT | 17.0 ms | 17.1 ms | +0.1 ms |
| Software span rasterizer | 243.8 ms | 243.8 ms | 0.0 ms |
| **Total** | **534.2 ms / 1.87 FPS** | **526.6 ms / 1.90 FPS** | **-7.6 ms (-1.4%)** |

Both runs write 9,049,666 pixels over the prefix, finish frame 264 with 1,149
packets/OT nodes, and reproduce frame 100 SHA-256
`d89958b314c924ad…3d16`.  The isolated stage movement and unchanged rasterizer
are the expected signature of DSP work removed from BUILD, but this remains an
emulator measurement, not a physical-Falcon result.

Assembly is 0 errors/0 warnings.  The program grows from `P:$0901` to
`P:$091E`, leaving 161 words at `$091F-$09BF` before the resident indices.
(Section 7.4b's transport probe has since taken 103 of those, 2.4j's
calibration burst 25 more and its adopted object-space lighting the rest to
`P:$09B1`; 14 words remain.)
An armed-prepass 4,000-VBL gate completed 130 frames with zero protocol
failures and reproduced the same frame-100 hash, directly exercising the
prepass-order/cache lifetime boundary.

The release default applies 2.4h's earlier result at the same time:
`TREX_PREPASS` remains compiled in, and diagnostic prepass builds still default
to arm 1, but `TREX_RELEASE` initializes `prepass_arm` to zero.  The cache plus
that disarm measures **525.5 ms / 1.90 FPS** over 265 frames, against the
recorded 536.5 ms / 1.86 FPS armed release: **-11.0 ms/frame (-2.1%)**.  Its
9,049,666 raster pixels and 1,149 final packets remain equal.  The release
framebuffer hash is not an identity gate because its FPS overlay is designed to
change when timing changes; the overlay-free diagnostic hash above is the
correct output check.

### 2.4j Three DSP-hotspot levers, sized -- two rejected by simulation, one built and measured

This campaign (2026-08-29) took the three named levers against the 252.1 ms
packet stage in order of cost-to-try.  Two died in their first measurement,
which is the cheapest place to die; the third is built, measured at -2.4
ms/frame, and empirically output-identical.  All figures are corrected-clock
Hatari, the 2.4g recipe, the converged 265-frame prefix.

**Cache widening/rehashing: rejected without building.**
`tools/simulate_shade_cache.py` rebuilds 2.4i's source-order model from the
exact corner-normal sidecar and reproduces the recorded 3,777 hits to the
digit before any variant row is read:

| configuration | hits | rate |
|---|---:|---:|
| 128-entry low-7 (shipping) | 3,777 | 46.22% |
| 128-entry best XOR fold (>>6) | 3,778 | 46.23% |
| 256-entry low-8 | 4,064 | 49.73% |
| 512-entry low-9 | 4,285 | 52.44% |
| infinite cache (compulsory misses only) | 4,563 | 55.84% |

The ceiling is the finding: 44.16% of the 8,172 references are first touches
of one of the 3,609 distinct normals and can never hit a frame-local cache of
any size or associativity.  At 2.4i's measured ~2.0 us per hit the entire
remaining headroom is ~1.6 ms/frame, the buildable 256-entry step (+287
hits) is ~0.6 ms against 768 X words that do not exist (the BUILD tail holds
293), and rehashing at 128 entries is worth one hit -- the conflict misses
are capacity, not hash artifacts.  Rejected on 2.3i's arithmetic.

**Survivors-only/resident UV traffic: rejected by the calibration below.**
All UV upload traffic together is 5,448 words * 1.188 us = 6.5 ms/frame; the
reachable fraction is smaller, and reclaiming any of it needs the resident
UV table whose Y memory the corner normals displaced.

**The corrected per-word calibration exists now.**  `CMD_PIO_BURST` ($42, 25
program words, the even control-range neighbour of `CMD_SSI_STREAM`) absorbs
M pushed words and streams back N ramp words; `make trex_m68030_pio_cal`
brackets 16 large and 64 small bursts per direction with the 200 Hz clock
before the renderer starts, and `tools/decode_pio_cal.py` solves the pair
for per-word cost against per-command overhead.  Both directions verified
(ramp byte-exact, all acks):

| direction | per word | per-burst overhead |
|---|---:|---:|
| DSP -> host (record readback) | **1.876 us** | 36.2 us |
| host -> DSP (upload) | **1.188 us** | 2.1 us |

The burst loops do nothing else per word, so unlike the pre-2.4g 2.3 us/word
figure this prices transport with both parties ready, separated from DSP
production.  Against 8.2a's word counts the wire is 20,682 record words at
1.876 (38.8 ms) plus ~5,900 upload words at 1.188 (7.0 ms): **~46 ms/frame
of measured port floor**, replacing the 62 ms upper bound.  That floor is
what item 15's DMA stream attacks, and it bounds every traffic-shaping idea
below it.  Resolution is one 200 Hz tick on 98 (read) and 62 (write) ticks,
so about 1-1.6%.  Gate: the extended `.lod` under the unchanged host binary
reproduces `d89958b3…3d16` and 526.7 ms/frame exactly -- the probe is
dispatch-reachable only by a command no shipping path sends.

**Object-space lights: built, measured, -2.4 ms/frame.**  `(R n) . l =
n . (Rt l)` is an identity for any matrix -- no orthonormality assumption --
so rotating the six light vectors through the frame-matrix transpose once
per frame (`cache_light_directions_x`, matrix walked by columns) lets the
Lambert loops dot the raw object-space corner normal, and the 3x3 rotation
leaves the per-miss path of `make_triangle_shade` entirely.  What moves is
rounding: per-frame light components round instead of per-corner rotated
normal components, so the variant forfeits the byte-identity gate BY DESIGN
and answers to geometric comparison.  `OBJLIGHTS equ 0` stays in the source
(the checked-in `.lod` is byte-identical); the then-variant target rewrote
the equate and produced `trex_dsp_ol.lod` (extent `P:$09B1`).  The adoption
below inverted the pair: the equate ships as 1 and `make trex_dsp_camlights`
rebuilds the camera-space reference.

One `.lod` swapped under one host binary, re-converged to 265 frames:

| Stage | shipping | OBJLIGHTS=1 | Delta |
|---|---:|---:|---:|
| DSP readback + packet build | 252.1 ms | **250.0 ms** | **-2.1 ms** |
| Software span rasterizer | 243.7 ms | 243.7 ms | 0.0 ms |
| **Total** | **526.7 ms / 1.90 FPS** | **524.3 ms / 1.91 FPS** | **-2.4 ms (-0.5%)** |

Both runs write the same cumulative 9,049,666 pixels and 1,149 final
packets, and the frame-50, frame-100 and frame-200 captures are all
**byte-identical** to the shipping renderer's -- frame 100 reproduces
`d89958b3…3d16` itself.  The 24-bit rounding differences exist but never
cross a level-quantization boundary on any tested frame.  That identity is
EMPIRICAL, not by construction: it held on three checkpoints and the
whole-prefix pixel count, and a change to lights, choreography or the
quantizer could surface a one-step level difference at any time.

**Adopted as the shipping default after the full-choreography sweep.**  The
`TREX_FRAME_HASH` diagnostic (`make trex_m68030_framehash`) hashes every
rendered frame -- `h = rol(h,1) ^ longword` over the whole render window --
and reflushes the list to `frmhash.res` each frame.  Two runs, one per
`.lod`, covered **321 frames: all 274 choreography records plus 47 hold
frames, every hash equal**, with the hash's discrimination confirmed by all
321 being distinct (the hold keeps animating the pose, which is also why
2.3f's frame-291 checkpoint exists).  On that evidence `OBJLIGHTS equ 1`
became the checked-in default -- the rebuilt shipping `.lod` is
byte-identical to the exact variant the sweep ran -- and every recorded
framebuffer checkpoint remains the gate, `d89958b3…3d16` included.  `make
trex_dsp_camlights` rebuilds the camera-space reference (`trex_dsp_cam.lod`,
extent `P:$099E` then; `P:$0993` on the 2.4k source, which it must be rebuilt
from because the packed-normal protocol makes any older image incompatible
with the current host).  Composed with 8.2b's direct unpack, the diagnostic
build measured **497.2 ms / 2.01 FPS** and the re-timed release **499.9 ms
/ 2.00 FPS** over the converged 265-frame prefix; 2.4k takes both further.
A change to the light vectors, the choreography or the quantizer re-opens the
question; the sweep is one `make trex_m68030_framehash` pair away from
re-answering it, and 2.4k ran it again over 483 frames.

**What this leaves of the ~177 ms DSP-rate-sensitive estimate.**  With
lighting's 51.2 ms (2.4h) the only attributed phase, ~2 ms of it now
removable, the cache measured to its ceiling, and transport measured at ~46
ms, the unattributed remainder -- projection, both classify passes, span
setup, `span_div`, record packing -- had no per-phase timer when this section
closed.  The `prepass_arm=2` freestanding-and-timed bracket was named as the
mechanism that could divide it; **2.4l built that bracket** and did, with
span setup at 70.1 ms of a 130.4 ms whole.

### 2.4k Frame-ahead lighting: the prelight table and the two-word normal pack -- implemented, -38.6 ms/frame

2.4j closed with lighting as the only attributed phase of the exposed DSP
term, and 2.4f had shown the FINISH window sitting on ~221 ms of spare DSP
capacity per frame with the prepass disarmed.  Those two facts compose.  With
object-space lights (2.4j) a corner's Lambert sums depend only on the frame's
light vectors and the static normal, and the per-triangle depth cue only on
the projection -- all of it final before the host's FINISH acknowledgement,
none of it dependent on BUILD.  BUILD nonetheless computed every survivor's
lighting while the host waited on the port for the chunk.  This change
(2026-09-02) moves that work into the window and leaves BUILD one table read
per survivor.

**What blocked it was memory, not time.**  A per-triangle result table needs
2,724 words and the DSP had 293 spare.  The corner-normal table was the slack:
3,610 normals stored as three 24-bit words each, 10,830 words, holding TMD
components that are 1.3.12 values (-4096..4096) shifted left eleven, with
exactly +1.0 clamped to `$7FFFFF`.  Three 14-bit integers fit two words with
six bits spare -- word A = `vx<<10 | (vy>>4)&$3ff`, word B = `(vy&$f)<<20 |
vz<<6` -- so the table now takes 7,220 words and frees 3,610.  The host
packs at upload (`dsp_upload_face_normals`, 7,222 words on the wire instead of
10,832, once per run) and `make_triangle_shade` unpacks per corner.  The
clamp costs no compare: each component is rebuilt as `v<<10` with a clean
sign extension and then doubled through a **limited** accumulator move, and
`4096<<11` is the one value that overflows 24 bits, so the limiter saturates
it to `$7FFFFF` and passes every other value unchanged.  That is the host's
old conversion, reproduced by the arithmetic unit's own clamp.

**The pass.**  `prelight_run` runs at the end of `command_finish_animated_frame`
and `command_set_frame`, immediately after `cache_light_directions_x` (which
copies and rotates the light vectors and invalidates the normal-light cache
tags, both of which the Lambert loops read).  It walks the resident index list
once, calls `make_triangle_area` and `make_triangle_bbox` -- the routines BUILD
calls, in BUILD's order, so the two passes cannot disagree about a survivor --
and for each survivor calls `make_triangle_zkey` and `make_triangle_shade`,
then stores `shade<<12 | c2<<8 | c1<<4 | c0` (three 0..15 corner levels in
slot order and the six-bit tint/level word) in `prelight_table` at the
triangle's **global** index.  Indexing by global index rather than by survivor
ordinal is what makes the table need no synchronisation with BUILD: BUILD
reads `prelight_table + triangle_base + triangle_index` for exactly the
triangles it accepts, and an entry no survivor names is never read.  R3 walks
the table in BUILD's chunk loop, advanced in the countdown's free parallel
slot, so the read costs one address register and no arithmetic.  BUILD then
unpacks the word into `corner_levels` and `triangle_shade` -- the cells
`make_triangle_span` and the record write consume -- in place of the
`make_triangle_shade` call.  The pass saves and restores
`y:triangles_processed` around itself as `prepass_run` does, since
`make_triangle_zkey` counts.  The six index fields are unpacked by one shared
routine now (`prepass_unpack_indices`, extended to the normal fields and
called by BUILD, the prelight pass and the prepass classify), which also
returned the 21 words BUILD's inline copy had cost.

Byte identity is by construction: the same routines see the same inputs and
run in the same order, only earlier, and the levels are integers that pack
losslessly.  The window pays the classify of all 2,724 triangles plus the
lighting of ~1,149 survivors, modelled at ~50-60 ms of DSP time against the
221.3 ms mean spare capacity 2.4f measured for the disarmed window.  BUILD
keeps `make_triangle_zkey` because the record's `w1` needs the key.

**Measured**, corrected-clock Hatari, the 2.4g recipe, the converged 265-frame
prefix (`MEASURE_VBLS` re-converged 7,215 -> 6,700).  The control is the
unchanged tree re-run first, which reproduced the recorded 497.2 ms figure to
within the run-to-run band:

| Stage | before (control) | prelight | Delta |
|---|---:|---:|---:|
| DSP set_frame | 13.0 ms | 13.2 ms | +0.2 ms |
| DSP readback + packet build | 225.9 ms | **186.5 ms** | **-39.4 ms** |
| Framebuffer clear | 14.5 ms | 14.6 ms | +0.1 ms |
| Ordering Table insertion | 2.6 ms | 2.5 ms | -0.1 ms |
| Software span rasterizer | 241.5 ms | 242.5 ms | +1.0 ms |
| **Total** | **498.2 ms / 2.01 FPS** | **459.6 ms / 2.18 FPS** | **-38.6 ms (-7.7%)** |

A same-configuration repeat of the prelight build read 186.4 ms
packet stage, 242.6 ms rasterizer and 459.6 ms/frame,
which bounds the noise at the 0.1-0.2 ms per stage 2.4g established.  The
saving lands where it must: 2.4h priced BUILD-side lighting at 51.2 ms before
the normal-light cache (-7.7) and object-space lights (-2.1), i.e. ~41 ms, and
the packet stage moved 39.4.  Had the pass leaked past the window, the leak
would have surfaced as DSP wait in this same stage, since the host collects
the FINISH acknowledgement at the next frame's `dsp_packets_begin`; the ~2 ms
between the two figures is BUILD's table read and nibble unpack, ~25
instructions per survivor, which is exposed.  The rasterizer's +1.0 ms is
host-binary layout: the upload routine grew the text by 32 bytes, the data
section's own alignment pad absorbed them, and the BSS -- every pinned cache
phase -- is byte-for-byte where it was.

**The two halves, separated.**  The normal pack alone is not free in BUILD:
the per-corner unpack is ~15 more instructions per cache miss.  `PRELIGHT=0`
under the same host binary keeps the packed normals and the BUILD-side
shading, and measures 230.3 ms packet stage, 242.5 ms
rasterizer, **503.7 ms / 1.99 FPS** (7,300 VBLs for 265
frames).  That is the price of the pack on the exposed path, and the
difference to the prelight column is what the window absorbs.

**The release, re-timed** by 2.4e's two-byte method (`cmp -l` confirms exactly
two bytes; the flag offsets are now 1,178,489 and 1,178,493 on the current
`TREX.TOS`, re-derived from the link map): 187.2 ms packet stage,
239.3 ms rasterizer, **457.1 ms / 2.19 FPS** over 265 frames (6,675 VBLs),
against the recorded 499.9 / 2.00.  It lands 2.5 ms under the diagnostic
build, where 2.4e measured it 4.8 ms over: 3.7 of those were the armed prepass
the release no longer arms (2.4i), and the rest is the release's own text
layout, inside the band section 2 documents and with the sign it happens to
have this time.

**Gates.**  Frame-100 `fb.res` reproduces `d89958b3…3d16`; cumulative pixels
9,049,666 and 1,149 final packets equal.  The `TREX_FRAME_HASH` sweep (2.4j's
instrument) was run on both trees over a 12,000-VBL budget: the unchanged tree
hashed 483 frames, the prelight tree 512 -- the faster build completes more of
the hold inside the same budget, and 512 is the sidecar's capacity -- and
**all 483 common frames hash identically**, 274 choreography records and 209
hold frames, every one of them distinct.  The tracked `trex_dsp.lod` is the
default configuration's image of this source, 0 errors, 0 warnings, and
re-assembles byte-identical.

**Memory and program words.**  X: `corner_normals_x` shrinks to 753 normals
(1,506 words, `$25E4-$2BC5`), `prelight_table` takes `$2BC6-$3669`, and an
explicit pad (`CHUNK_UVS_BASE`) keeps `chunk_uvs` at `$39DF`, so the chunk
buffers, the phase-local light copy, the normal-light cache and the whole
prepass overlay keep their addresses; 885 X words are spare in the pad.  Y:
`corner_normals_y` holds 2,857 normals in 5,714 words (`$29AC-$3FFD`).  The
pass, BUILD's table read and its cursor cost **66 program words** (`PRELIGHT=0`
ends at `P:$0964`); the two-word corner unpack and the shared index unpack,
which returned BUILD's inline copy, net to two more; the default build ends at
**`P:$09A6`, 25 words free**.  That headroom exists only because the two
resident instruments left the default configuration: `WINPROBE` (44 words)
and `PREPASSDIAG` (30) now default to 0 in the Makefile.  Each still assembles
beside `OBJLIGHTS=0` -- `WINPROBE=1 OBJLIGHTS=0` ends exactly at `P:$09BF`,
`PREPASSDIAG=1 OBJLIGHTS=0` at `P:$09B1` -- or beside `PRELIGHT=0`, and
neither fits beside the shipping configuration alone.  The SSI bring-up
configuration takes `PRELIGHT=0` with its other four zeros and ends at
`P:$09B8`, 7 words free; `trex_dsp_camlights` (OBJLIGHTS=0 alone) at
`P:$0993`.  2.4f's statement that the window probe ships resident at
`probe_units = 0` is therefore no longer true of the default image; a
capacity sweep of this build needs the `WINPROBE=1 OBJLIGHTS=0` variant.

**What it changes.**  The three-FPS gap is **126.3 ms** (459.6 against 333.3),
from 163.9.  Of the ~167 ms exposed DSP term 2.4j left, ~128 ms remains, and
lighting is no longer part of it: what is left in BUILD's exposed time is
projection lookups, both classify passes, span setup, `span_div` and record
packing.  **2.4l put a per-phase timer on exactly that list**: span setup is
70.1 ms of it, the two classify passes 28.6, the loop and index unpack 13.3,
the record pack 11.2, the sort key 5.1 and this section's own table read
2.1 -- which is the ~2 ms this section inferred rather than measured.  The
window's spare capacity is
correspondingly smaller by the pass -- ~160 ms mean by the model above -- and
item 15's overlap has that much less room, which the same trade-off 2.4f named
for items 11 and 15 already covers.  The prelight table is also the first
per-frame result the DSP produces ahead of BUILD; the record stream itself
still cannot follow it, for the reason 2.4d gives (20,682 words against a
full X space), and the 885 spare words in the pad are not enough to change
that.

Every figure here is an emulator measurement under 2.4a's caveats; none is a
Falcon timing.

### 2.4l The per-phase BUILD ladder: what the exposed DSP term is actually made of

2.4j and 2.4k both close on the same missing instrument.  2.4h priced
lighting, 2.4i cached it, 2.4j rotated it into object space and 2.4k moved it
out of BUILD entirely -- and what was left of the exposed DSP term, ~128
ms/frame of "projection lookups, both classify passes, span setup, `span_div`
and record packing", was one undivided number with no per-phase timer behind
it.  2.4j named the mechanism that could divide it: a freestanding,
separately timed bracket in the shape of `prepass_arm=2`.  This section
(2026-09-02) builds it.

**The instrument.**  `phase_mask` is one resident DSP word with one bit per
phase of BUILD's per-triangle body.  Seven `JCLR`s inside that body jump to
`triangle_advance` when their bit is clear, so a mask of `(1<<N)-1` executes
exactly the first N phases -- and, because both cull branches stay inside the
ladder in their original positions, it executes them for exactly the
triangles BUILD runs them on.  The host sets the mask with a `CMD_PREPASS`
mode word (bit 8 selects the ladder; modes 0..7 are the whole low octal range
the arming and counter decodes already occupy) and then sweeps the entire
2,724-triangle mesh through the ordinary BUILD chunk protocol, timed.

**Two design choices carry the whole result.**

*The sweep omits `GET_TRIANGLES`.*  That is what makes the levels subtract.
Every level puts the identical 5,706 words on the wire -- 85 chunks of 3+64,
one of 3+8 -- and reads the identical 86 two-word acks, so level 0, with every
phase bit clear, IS the transport, and consecutive levels differ by exactly
one phase of DSP compute.  Fetching the records instead would make the wire
traffic a function of the survivor count, which is itself a function of the
level, and nothing would subtract.

*All eight levels run inside the same frame.*  The choreography is not
uniform, so a ladder spread over eight runs would be subtracting per-frame
means taken over eight different stretches of it -- the same objection that
forces `measure_split`'s three budgets to converge on one frame count.  Here
the pairing is by construction: one binary, one run, and every level sees
every frame.

**Measured**, corrected-clock Hatari, the 2.4g recipe, the converged
265-frame prefix (`MEASURE_PHASE_VBLS` 14,830 for this arm's much heavier
frame).  `make measure_phase`, decoded by `tools/decode_phase_stats.py`:

| level | phases executed | total | delta | survivors |
|---|---|---:|---:|---:|
| 0 | transport only, no phase executed | 21.8 ms | -- | 0 |
| 1 | + the loop, the kill test and `prepass_unpack_indices` | 35.1 ms | **13.3 ms** | 0 |
| 2 | + `make_triangle_area` and the backface cull | 57.4 ms | **22.3 ms** | 0 |
| 3 | + `make_triangle_bbox` and the screen cull | 63.7 ms | **6.3 ms** | 0 |
| 4 | + `make_triangle_zkey` | 68.8 ms | **5.1 ms** | 0 |
| 5 | + the prelight fetch and nibble unpack | 70.9 ms | **2.1 ms** | 0 |
| 6 | + `make_triangle_span`, `span_div` included | 141.0 ms | **70.1 ms** | 0 |
| 7 | + the eighteen-word record pack | 152.1 ms | **11.2 ms** | 1,149 |
| | **DSP compute above transport** | **130.4 ms** | | |

A same-configuration repeat -- an earlier link of the same source, differing
only in four bytes of DATA and therefore in the BSS offset behind it -- read a
21.6 ms transport level and deltas of 13.6 / 22.1 / 6.5 / 5.0 / 2.2 / 70.0 /
10.8, for a compute total of **130.3 ms**.  No delta moves by more than
0.4 ms and the total by 0.1, which is the run-to-run band 2.4g established
for this recipe and is what makes the two-millisecond rows worth quoting at
all.

**Span setup is the exposed DSP term.**  `make_triangle_span` alone is
**70.1 ms of the 130.4**, 54% of everything BUILD computes per triangle and
more than the two classify passes, the sort key, the lighting fetch and the
record pack put together.  The three-corner sort, the six to twelve
`span_div` calls, the UV and level gradients and the left-chain steps have
been one routine and one line in every profile the program has had until now;
they are now known to be the largest single item left in BUILD.

The rest lands where the earlier sections said it would.  The two classify
passes are 28.6 ms together, and their split is the shape the ordering in
`command_build_triangles` was chosen for: the backface test runs on all 2,724
triangles and costs 22.3 ms, the bounding box only on the ones it passes and
costs 6.3 -- the "a quarter as often here as it would before the area test"
comment beside the `make_triangle_bbox` call, priced.  The prelight
fetch is **2.1 ms**, which settles 2.4k's estimate of "~2 ms" for BUILD's
table read and nibble unpack -- the number it inferred from the 39.4 ms the
packet stage moved against the ~41 ms of lighting it removed.  The record
pack, eighteen packed words and the survivor counter, is 11.2 ms.  And the
loop itself -- the countdown, the prelight cursor, the disarmed kill test and
the shared index unpack, over all 2,724 triangles whether they survive or not
-- is 13.3 ms, more than the bounding box and the sort key together.

**The instrument's own cost, measured.**  The seven `JCLR`s are inside the
hot loop -- every triangle pays the first, every survivor pays all seven --
so the ladder's numbers carry a bias the ladder cannot see.  Arm 2 measures it: the *same* host binary, one
byte patched, running one full sweep with no mode word at all -- which is
what lets it run against the ordinary `.lod`, assembled with no ladder in it.
Both arms converged on the same 265 frames (`MEASURE_PHASE_CONTROL_VBLS`
8,672, since one sweep per frame instead of eight is a much lighter frame),
and both reproduce the frame-100 checkpoint and the same 1,149-survivor last
frame -- the decoder refuses the subtraction otherwise, and did, on a first
control run that landed on 267 frames.

| Image | full-mesh sweep |
|---|---:|
| ladder (`PHASEPROBE=1`), level 7 | 152.1 ms |
| shipping image, arm-2 control | 149.9 ms |
| **seven `JCLR`s per triangle** | **2.3 ms, 1.5% of the sweep** |

The repeat pair above put the same difference at 1.8 ms (1.2%), so call the
instrument **~2 ms** and note that its own measurement carries the same
half-millisecond band everything else here does.  It belongs to the ladder's
*total*, not to any one delta: each level pays only the guards of the phases
it executes, so the bias sits in the deltas in proportion to the triangles
reaching them, and spread evenly over the seven it is 0.3 ms -- the order of
the run-to-run band 2.4g established for this recipe, which is why no delta
is corrected for it individually.  The control also gives the headline figure
guard-free: **128.1 ms** of DSP compute over the mesh (149.9 ms of sweep less
the 21.8 ms transport), against the instrumented 130.4.

**The one pairing that can lie, and what stops it.**  A host binary that
sends the ladder's mode word to a `.lod` assembled *without* the ladder is
not refused: bit 8 is not decoded there, so mask 0 and mask 1 fall into the
arming leaf and silently arm the occlusion prepass with the value 256, and
every higher mask has bit 2 set and draws the seven-word counter reply into a
two-word read.  The result would be a plausible, wrong ladder.  Two things
stop it.  The probe binary loads **`TREXPHAS.LOD`**, not `trex_dsp.lod`, so
it cannot pick up a stale runtime image lying beside it -- the wrong pairing
fails to load the DSP program at all, which is immediately visible as an
unrendered frame.  And the survivor gate catches a deliberately wrong copy:
an image without the ladder builds every triangle at every level, so level 0
reports survivors, which the decoder names.  Renaming the image moved no
measured code -- `cmp -l` against the same source with the old name differs
in exactly the 11 filename bytes.

**What this is not.**  It is not a model of BUILD's exposed cost.  The real
BUILD pipelines chunk N+1 against the host's unpack of chunk N and this loop
does not, and the ladder pays the extra sweeps on the critical path on purpose
-- the same bargain 2.3f's freestanding prepass arm made.  What the ladder
measures is the DSP-side cost of each phase over exactly the triangle
population BUILD runs that phase on.

**Gates.**

- Frame-100 `fb.res` reproduces `d89958b3...3d16`.  The ladder writes no
  `projected_vertices`, no `prelight_table` and no normal-light cache entry,
  so it cannot change what the following BUILD produces, and this is the
  evidence rather than the argument.
- The survivor gate is free and is in the sidecar: only the RECORD bit gates
  the record write and the counter behind it, so every level below the top
  must report zero survivors and the top level must report the same
  population the same frame's real BUILD reports.  It does.
- Zero protocol failures.  A desynchronised port makes a sweep return early,
  and a bracket around a partial mesh reads as a cheap phase; failed sweeps
  are not accumulated at all and the decoder gates every figure on the count.
- Cross-check: the eight sweeps are inside the frame's `t_packets` bracket,
  so subtracting them from that stage recovers the renderer's own packet
  stage.  The eight sweeps cost 610.8 ms/frame and this
  run's `t_packets` is 799.7 ms, so the renderer's own packet stage inside
  the probe binary is **188.9 ms**, against the 186.5 ms 2.4k measured for
  the diagnostic build.  Consistent, not identical: these are two different
  linked binaries and section 2's layout caveat applies to the difference.
  The run also reproduces the cumulative 9,049,666 pixels and 1,149 final
  packets exactly.

**Cost, and why it fits.**  21 program words: seven `JCLR`s, the mode-word
leaf that stores the mask, and two long-form writes of the flag the mask
displaced.  `PHASEPROBE=1` on top of the shipping configuration ends at
**`P:$09BB`, 4 words free** -- the only instrument in the program small enough
to assemble beside `OBJLIGHTS=1 PRELIGHT=1`, which is what makes this a
measurement of the BUILD body `TREX.TOS` runs rather than of a substitute.

`phase_mask` had to go into the 64-word short-addressable Y page, and that
page was exactly full.  `JCLR` has no long-absolute form -- its second word
*is* the jump address, so the operand must be short absolute, I/O short or
register indirect, and no address register survives
`make_triangle_area`/`bbox`/`zkey`/`span`.  The slot it took is
`triangles_loaded`, which is **write-only**: `CMD_LOAD_TRIANGLES` sets it once
and `CMD_RESET` clears it and nothing ever reads it back, so no code path can
overwrite the mask between the host's mode word and the sweep it times.  The
flag moved above `Y:$3F` and its two writes take the long form there, two
words only the probe image pays.

**Every figure here is an emulator measurement under 2.4a's caveats; none is
a Falcon timing.**

### 2.4m Reuse frame-ahead visibility in BUILD — implemented, 6% more FPS

The prelight pass already classifies every triangle inside the CPU's previous-
frame rasterization window. BUILD nevertheless unpacked every triangle's
indices, fetched its vertices and repeated both culls while the host waited.
The area/near/box verdict depends only on the finished projection, so it can
travel with the lighting instead of being computed again on the critical path.

**Ownership and representation.** `prelight_table` stays at
`X:$2BC6-$3669`, one word per global triangle index. Before classifying each
entry, `prelight_run` sets bit 23. A survivor's existing lighting store writes
bits 0..17 and clears bit 23; rejected entries keep it set. Refreshing every
entry prevents last frame's visibility leaking into this frame. Zero lighting
is valid and is distinct from rejection. Bits 18..22 remain unused. Both
FINISH and SET_FRAME finish producing the table before `ACK_FRAME`, and BUILD
only consumes it after that acknowledgement. The projected vertices stay
unchanged throughout BUILD; no new buffer, wire field or host transaction is
needed, and the existing chunk compute/unpack overlap is preserved.

BUILD advances the armed occlusion kill cursor **before** consulting the
cached verdict, so a cached reject cannot desynchronize the 24-bit bitmap.
Killed/rejected triangles skip the three resident index words with
`(r2)+n2`; each BUILD sets `N2=3`, and none of its callees changes N2. R3 and
the chunk-local index advance on every exit as before. Survivors still call
`make_triangle_area` to populate the coordinates/deltas used by span setup,
but its cull branches and the box call are omitted: their verdict is final,
and span generation reads no box scalars. `PRELIGHT=0` retains the previous
path. All 18 output words and the host packet/raster code are unchanged.

**Measured A/B**, 265 completed frames (0..264), identical host executables
within each pair, baseline DSP from `908096d`, corrected Hatari
`2.6.1-devel (Sep 2 2026)`, source HEAD `6ebe6b791515774a1f3648a1990c0ab635b4b990`
with local control/CPU/MMU changes. The exact emulator, ROM, host and DSP
SHA256s plus raw counters are recorded in
[`docs/performance/parallelism-2026-09-06.json`](docs/performance/parallelism-2026-09-06.json).
The fresh control reproduces 2.4k's diagnostic and release baselines.

| Diagnostic stage | Before | Cached cull | Delta |
|---|---:|---:|---:|
| Animation send | 13.3 ms | 13.1 ms | -0.2 ms |
| DSP readback + packet build | 186.8 ms | 160.7 ms | **-26.1 ms** |
| Clear | 14.6 ms | 14.6 ms | 0.0 ms |
| OT insertion | 2.3 ms | 2.5 ms | +0.2 ms |
| Rasterizer | 242.3 ms | 242.5 ms | +0.1 ms |
| **Whole frame** | **459.6 ms / 2.18 FPS** | **433.7 ms / 2.31 FPS** | **-25.9 ms** |

The release, timed by patching only `stats_flush_enabled` in the linked
`TREX.TOS` as in 2.4e, moves **457.1 -> 431.1 ms / 2.32 FPS**, a **6.0% FPS
increase** and 5.7% less frame time. Its packet stage moves 186.9 -> 160.9 ms;
the rasterizer remains 239.3 -> 239.4 ms. Both pairs write 9,049,666 pixels
and finish with 1,149 packets. The release overlay is excluded from image
parity checks because it displays the changed timing.

**Gates.** The ordinary and armed-prepass hash binaries each preserve all
483 frame hashes against the old DSP (274 authored frames plus 209 hold
frames). Both armed runs report arm 1 and zero prepass protocol failures.
Every diagnostic/hash frame-100 dump preserves SHA256
`d89958b314c924ad6654f5e92cd29b859ab99b0c4f197170dfe8cfc0216f3d16`.
The optional span-validator attempt produces no completed frame/stat sidecar
with either DSP, including a 60-second bounded baseline run; it is an open
validator/harness issue, not a passed field-level gate. (Root cause and
repair: section 3.15. It was a bus error in the copy path, and the repaired
validator passes this DSP's records.) No physical Falcon
speedup is claimed.

The default, camera-light reference, PHASEPROBE, WINPROBE/OBJLIGHTS=0,
PREPASSDIAG/OBJLIGHTS=0, SSI probe and PRELIGHT=0 configurations assemble
without errors. Program extents remain `$09A6`, `$0993`, `$09BB`, `$09BF`,
`$09B1`, `$09B8` and `$0964` respectively; X/Y allocations are unchanged.
The phase ladder still fits. Its WALK phase now includes cached rejection,
AREA runs on survivors, and its BBOX boundary measures only the guard with
PRELIGHT enabled; **2.4l's old phase timings must not be reused for this
body**. The decoder labels now describe that change. Span setup remains the
next substantial exposed DSP operation; this change does not offload the
record stream or add CPU polling inside the rasterizer.

**Reproduction.** `tools/measure_frames.py` mounts a new isolated directory,
records input hashes, snapshots `render_exact.res` at precisely the requested
completed frame count, then terminates its own Hatari. It fails if polling
misses the prefix or the run exits/times out; it never substitutes another
frame mix. It uses 2.4g's machine/clock/MMU/ROM flags and SDL's dummy display.
Use a diagnostic binary with stats enabled and a new output directory per run:

```sh
make DOSBOX=/Applications/dosbox.app/Contents/MacOS/DOSBox trex_m68030 trex_release
mkdir -p hatari_runs/cull-reference
git show 908096d:TREX/dsp/trex_dsp.lod > hatari_runs/cull-reference/before.lod
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  hatari_runs/cull-reference/before.lod hatari_runs/cull-before --frames 265
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/cull-after --frames 265
```

The helper accepts `--hatari` and `--tos` for other local paths. For output
gates, build `TREX/m68030/trex_framehash.tos` and use `--frames 483`; compare
the `frmhash.res` files, and never quote timing from a hash build. The armed
pair adds `-DTREX_PREPASS` to that host assembly. The conventional `make
measure` VBL budget is also re-converged from 6700 to 6370. Use the helper
when an exact prefix is required across different local launch conditions.

### 2.4n Register row countdown and exact DSP span numerators (2026-10-04)

The accepted CPU change packs the per-half written-pixel count into D7's high
word and rows-minus-one into its low word. DBRA replaces the absolute-memory
row decrement. The clipped 240x224 half contains at most 53,760 pixels, so
word-sized pixel updates cannot corrupt the row counter. Transparent texels
subtract from the pixel word through SWAP; normal return publishes zero
`raster_rows` and a plain longword count. The SSI software callback prepares
the same high-word count and normalizes it before return. No packet fields,
framebuffer ownership or texture/shading tables change. An assembly-time bound
rejects larger screen configurations. `TREX_ROWCOUNT_REFERENCE` restores the
old memory countdown at identical linked layout; the three final-row NOPs
preserve that control's footprint.

The DSP constructs the three X-slope numerators as `MPY(delta,4096)` and the
nine possible UV/level-chain numerators as `MPY(delta,256)`, replacing eleven
or fifteen repeated ASRs. Signed 16-bit coordinate differences and byte/level
differences fit X0 without truncation. DSP fractional MPY doubles the product:
the exact 48-bit dividends are delta<<13 and delta<<9 respectively. Y1 holds
the scale through each group; `span_uv_fetch` overwrites it between groups,
and `span_div` preserves it. Divisor loads into X1 run in the MPY parallel
slot (B is not modified). The three full-width MAC-gradient shifts and every
24-step division are unchanged, including truncation toward zero. This is
exact numerator construction, not approximate reciprocal division.

**Measured diagnostic builds, identical 265-frame prefixes**, patched Hatari
2.6.1-devel (Sep 22 2026), source `639fadf6f828cd78133cb9abc640a0ca587b8ace`,
16 MHz CPU, corrected 32 MHz DSP, TOS 4.02, 4 MB ST-RAM. Profiles differ and
must not be mixed. Raw counters, input SHA256s and commands are in
[`docs/performance/hotspots-2026-10-04.json`](docs/performance/hotspots-2026-10-04.json).

| Diagnostic build | MMU, contention off | Cycle-exact, contention on |
|---|---:|---:|
| Before | 433.55 ms / 2.31 FPS | 609.13 ms / 1.64 FPS |
| DBRA only | 431.43 ms / 2.32 FPS | 608.25 ms / 1.64 FPS |
| DBRA + DSP numerators | **425.68 ms / 2.35 FPS** | **602.91 ms / 1.66 FPS** |

The DSP change under the same DBRA host saves 5.75 / 5.34 ms respectively;
packet-stage time moves 160.4 to 154.7 ms and 167.9 to 162.2 ms. The combined
frame gain is 1.8% in the MMU ledger and 1.0% in the cycle-exact profile.
These are emulator comparisons, not physical Falcon timings or release/FPS
-overlay measurements. The historic release baseline in 2.4m is unchanged.
The remaining dominant term is the CPU rasterizer (240.5 / 402.9 ms).

**Rejected candidates matter.** A high-word row counter with SWAP/SUBQ instead
of DBRA passed correctness but cost 612.00 ms on cycle-exact, versus 609.13
before. Pinning its loop's old cache phase cost 614.83 ms. The accepted DBRA
path saves 7.55 ms versus its same-layout memory control (615.79 ms), but only
0.89 ms against the original executable: layout consumes most of the local
saving. A guarded signed-word UV-prestep multiply path was also exact on the
fixtures and frame-100 image, but cost 647.91 ms versus 623.66 ms for long
multiplies at the same layout. Neither rejected path ships. Fewer RAM accesses
or narrower instructions are hypotheses until the entire linked frame wins.

**Program budget** (these extents are of the legacy index-order image,
`ORDERED=0`, the default when they were taken). Base `$099E` (33 words free), camera lights `$098B`,
phase ladder `$09B3`, window probe/OBJLIGHTS=0 `$09B7`, prepass diagnostics/
OBJLIGHTS=0 `$09A9`, SSI bring-up `$09B0`, PRELIGHT=0 `$095C`. Each returns
eight words; X/Y allocations and the `$09BF` P/Y boundary stay unchanged.
Motorola DOS ASM56000/CLDLOD remains the assembler oracle; the available
native reconstruction fails the unchanged TREX source and was not substituted.

**Validation.** All 265-frame builds in this CPU/span-numerator campaign
write 9,049,666 pixels and
finish with 1,149 packets. Frame-100 SHA256 remains
`d89958b314c924ad6654f5e92cd29b859ab99b0c4f197170dfe8cfc0216f3d16`.
`tools/check_row_walk.py` executes the actual assembly against 26 independent
full-buffer expectations, including half continuity, the 53,760-pixel bound,
transparency, blend, clipping, UV wrap, full-width gradients and shade clamps.
It verifies both guards, pixel count, consumed rows and final Y; all pass.
The stale optional span validator described in 2.4m is still not a passed gate
(repaired in section 3.15, where it passes).
All 512 rendered-frame hashes match the original CPU/DSP pair, including
the authored choreography and moving hold. The full SSI-loopback target
produces no completed frame with this configuration in a bounded run; this
is not recorded as a passed gate. Its shared pixel callbacks are checked
separately: the actual callback passes opaque, transparent, blended and
flat fixtures; all 26 walker/callback fixtures pass.

**Reproduction.** Build with `make DOSBOX=/path/to/DOSBox trex_dsp
 trex_m68030 trex_release trex_m68030_framehash`. Then:

```sh
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/hotspots-ce \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 900
python3 tools/check_row_walk.py hatari_runs/hotspots-fixtures
```

The measurement helper now pins CPU-exact/compatible/data-cache flags and
explicit contention, whose default changed in the patched emulator. Its own
default is the historical MMU/contention-off ledger. Hash runs are correctness
checks and their times must not be quoted. Optional loader names use
`--dsp-name TREXSSI.LOD` (software loopback), `TREXDMA.LOD` (transport probe)
or `TREXPHAS.LOD` (phase ladder), each with its matching DSP configuration.

### 2.5 Delta clearing: built, measured, rejected

Roadmap item 20 said the clear wipes 240x224 while only 32.5% of it is ever
touched, so clearing the dirty region should be worth about 9.8 ms. It was
built (`-DTREX_DELTACLEAR`, `make trex_m68030_delta`) and measured. **It costs
6.1 ms per frame instead of saving.**

Dirty state is tracked per 8-row band — 28 bands, two pages so each screen
buffer carries its own, since the buffer being cleared was last drawn two
frames ago. The bookkeeping runs once per packet, never per span row: at 9,043
span rows against 600 packets per frame a per-row min/max would cost about what
the whole clear saves. The x hull comes from `{xl0, x1r, raster_xl, raster_xr}`
at `.raster_packet_done`, which needs no multiply — the two DDA chains end on
the third vertex, so those four values enclose all three corners.

Four runs, the same binary throughout, `delta_clear_enabled` switched by a
one-byte patch (`cmp -l`: exactly one byte). Hatari, ~275-frame prefix:

| Run | | ms/frame | t_clear | t_raster |
|---|---|---:|---:|---:|
| base | before the change | 475.9 | 14.55 | 333.72 |
| lodchk | before the change, new `.lod` | 475.3 | 14.60 | 335.54 |
| DC0 | code present, switch **off** | 489.2 | 14.57 | 349.08 |
| DC1 | switch **on** | 495.4 | **6.58** | **363.47** |

**The clear itself does exactly what the model promised: 14.57 to 6.58 ms.**
The image gate holds — `fb.res` of frame 100 is byte-identical in both arms, so
the band table covers every written pixel and there are no ghosts. Written
pixels and packet counts are unchanged.

Everything else is loss. The bookkeeping costs **+14.40 ms in the rasterizer**,
1.8x what the clear saves, for a net **+6.14 ms**. And the code's mere presence
costs **+13.5 ms** with the switch off (t_raster 335.54 to 349.08) — section
2.1's layout sensitivity, larger than the entire benefit.

The cause was predicted before the run and confirmed by it: instruction fetch.
`delta_mark_packet` is 136 bytes of code called 600 times per frame, and
`span_walk_half` sweeps far more than the 68030's 256-byte instruction cache
between two calls, so its text is re-fetched from ST-RAM every time. (This
paragraph continued "`CACR` is never programmed anywhere in this source, so
the cache may not even be on." That has since been measured and is wrong:
`CACR` reads `$3111` while the program runs, TOS 4.02 turns both caches on at
boot, and section 3.9 is what followed from taking the cache seriously. The
instruction-fetch diagnosis in this paragraph was right either way.) At
the bus floor this program actually exhibits — 8.05 cycles per longword — 34
longwords of instruction fetch plus 9 data reads plus the `bsr`/`rts` stack
traffic comes to 362 cycles per packet, 13.6 ms per frame. The measurement said
14.40.

**The clear stage is at the memory floor of the model that measured it.**
26,880 longwords in 14.57 ms at 16 MHz is 8.7 cycles each, and a longword to
16-bit ST-RAM needs two bus transfers. Read that as an emulator property
first: Hatari charges `x_do_cycles_post(3*cpucycleunit)` per 16-bit ST-RAM
access plus a 0-2 cycle bus raster (`src/cpu/custom.c:329-361`), so ~7.5
cycles per longword falls out of the model by construction. A real 68030
needs two cycles per bus cycle, three with one wait state, so the emulator
sits at or above the hardware figure rather than below it — but "8 cycles is
the hardware minimum" is not something this campaign measured. What follows
regardless: the stage is bus-dominated, `movem.l` moves the same transfers
and cannot help, and only area is a lever. The delta clear's own rate is
consistent: 10,397 longwords in 6.58 ms is 10.1 cycles each, slightly worse
than the flat loop because of the per-band setup.

The code stays in the tree behind its flag and `delta_clear_enabled` defaults
to 0; the shipping binary is byte-identical to the build that preceded the
experiment. (Since 2026-08-09 the mechanism lives unconditionally in the main
path -- see the re-measurement at the end of this section; the flag and its
zero default remain, the conditional assembly does not.) What is worth
keeping is the measurement, not the mechanism.

Two lessons for the next attempt at this stage. A cost model that counts only
data traffic will understate any routine called per primitive on this machine —
instruction fetch dominated here by three to one. And a saving of 8 ms in a
stage is not 8 ms in the frame unless the bookkeeping that finds it is free.

**What this rejects is bookkeeping on the M68030, not the delta clear.** Cho
Ren Sha 68k, the prior art this idea came from, splits the work the other way:
its DSP owns the coverage buffer and emits the run list, and the 68030 receives
a finished description and does nothing but clear. This implementation put
`delta_mark_packet` on the 68030 — 600 calls per frame — which is exactly where
the 14.4 ms went. Three things that were not available when this was built now
are: the DSP has 178 free P words (section 2.3c), its cross-frame window is
measured empty (2.3b), and after the pre-pass it already holds every survivor's
geometry. Per-band marking there is on the order of 1,800 updates in a window
that runs idle, and the table is ~224 words on the wire. That variant is
untested and its DSP cost unmeasured, but it is the one the evidence points at,
and the -8.0 ms it would collect is the most model-robust number in this
section: the clear is pure bus traffic, which is the one thing the measuring
core does charge for (section 2.4a).

**Re-measured 2026-08-09, after section 3.9.** The mechanism was moved into
the main path (the `TREX_DELTACLEAR` conditionals are gone; the switch is the
same data longword, with `-DTREX_DELTA_ON` as the layout-identical on-arm, one
byte by `cmp -l`) and re-run over the identical 0-263 prefix, frame-100
`fb.res` byte-identical in every arm:

| 0-263 LOD | off | on | | Full mesh, 0-101 | off | on |
|---|---:|---:|---|---|---:|---:|
| t_clear | 14.6 | **6.3** | | t_clear | 14.9 | **3.1** |
| t_raster | 178.6 | 193.3 | | t_raster | 237.0 | 261.8 |
| frame | 317.4 | 323.6 | | frame | 461.6 | 475.0 |

Net **+6.2 ms** on the LOD, **+13.4 ms** on the full mesh: the 2.5 verdict
stands, and for the predicted reason -- the walker still sweeps far more than
256 bytes between two `delta_mark_packet` calls, so 3.9's loop work changed
nothing about the per-packet fetch term.  What 3.9 did change is the cost of
the code's mere presence: 2.5 ms (t_raster 176.5 to 178.6) against 13.5 ms in
the pre-3.9 layout, now that every hot loop is phase-pinned (the 250-byte
record-unpack body gained an explicit `cnop 0,16` in the process, making its
cache fit unconditional).  `delta_clear_enabled` ships as 0.  Two untested
routes could invert the sign: the DSP variant above, still the strongest
candidate, and a host-side batch -- spill `raster_xl/xr` per packet (two
stores in place of the `bsr`) and compute every hull in one tight per-frame
loop that stays cache-resident, amortising the fetch that costs 14.7 ms
today.

### 2.5a A coverage-aware clear, bounded: 1.1% of the window (2026-11-18)

2.5's delta clear wipes what a buffer was drawn into last time. A stronger
scheme would also skip whatever the new frame is about to draw over anyway,
and clear only what was drawn two frames ago and is **not** drawn now. Before
building any bookkeeping for that, this section measures how much it could
ever save, from pixels alone.

**Instrument.** `make trex_m68030_fbseq` builds `trex_fbseq.tos`
(`-DTREX_FB_SEQUENCE`), the default diagnostic plus one call per frame that
appends the whole 114,688-byte screen buffer to `fbseq.res` (reopened every
frame, so a stopped run keeps every completed one). Diagnostic only: its
GEMDOS traffic costs emulated time, and no timing is taken from it. Over the
265-frame prefix on the MMU ledger it wrote all 265 frames (30,392,320
bytes), 9,049,666 pixels and frame 100 `d89958b3...3d16`, the default's
figures. `tools/clear_overlap.py` compares, for every frame N >= 2, the
picture the buffer still holds (frame N-2, under the page flip) with frame N,
inside the 240x224 window. "Drawn" is "non-zero": the background is zero and
no texture page has a palette word that converts to black (checked: no used
entry is `$8000`-only, and shading keeps every non-black texel non-black).

**Result**, mean over frames 2-264, pixels per frame:

| Clear scheme | Pixels | Of the window | Worst frame |
|---|---:|---:|---:|
| Full window (ships) | 53,760 | 100% | 53,760 |
| 8-row bands, pixel hull (2.5's shape) | 18,903 | 35.2% | 36,544 |
| Exactly the pixels drawn two frames ago | 17,941 | 33.4% | 35,382 |
| **Drawn two frames ago and not drawn now** | **610** | **1.1%** | **6,796** |

**96.6% of what a delta clear wipes is drawn over again by the very next
picture in that buffer** (median frame 97.4%; 90% of frames leave at most
1,422 pixels to clear). The ideal set falls into 155 horizontal runs a frame
on average (444 at most): thin slivers along the silhouette's moving edge.
The band row is a lower bound on 2.5's real table, which is built from
triangle extents; it agrees with 2.5's 34.0% for 8-row bands.

**What it bounds.** The clear stage is 16.2 ms cycle-exact (7.4h), 4.4% of
the frame. A clear that touched only the ideal pixels would cost a fraction
of a millisecond plus 155 run setups, so **the most any coverage-aware clear
can save is about 16 ms a frame** (estimate: the whole stage). That is
roughly twice 2.5's 8-ms band saving, from the same stage, and it stays an
upper bound: it assumes frame N's coverage is known before frame N is drawn,
for free.

**What it does not settle.** The coverage has to come from somewhere before
the clear runs. 2.5 showed that per-triangle bookkeeping on the 68030 costs
more than the whole saving; a usable version needs the DSP to produce the
dirty-minus-covered spans (it walks the qualified-opaque triangles' spans
itself for 160 of every 256, 7.4g), and that adds work to the processor the
frame currently waits on. Exact span lists are needed, not per-row hulls:
the ideal set lies inside the silhouette's hull too (gaps between legs),
and a hull-based skip would leave ghosts there.

**The 640x400 build, same instrument.** `make trex_m68030_hires_fbseq`
(`-DTREX_HIRES -DTREX_FB_SEQUENCE`) dumps 512,000 bytes a frame; it wrote all
265 frames (135,680,000 bytes), 42,581,904 pixels and frame 100
`d6d0c18b...52ca`, the 6.6a build's figures (MMU ledger, 14 MiB).
`clear_overlap.py --geometry hires` compares the whole 640x400 screen:

| Clear scheme | Pixels | Of the screen | Worst frame |
|---|---:|---:|---:|
| Full screen (what the build does) | 256,000 | 100% | 256,000 |
| 8-row bands, pixel hull | 86,771 | 33.9% | 175,952 |
| Exactly the pixels drawn two frames ago | 84,202 | 32.9% | 173,396 |
| **Drawn two frames ago and not drawn now** | **2,756** | **1.1%** | **32,456** |

The fraction is the same as at 240x224: 96.7% of the old picture is drawn
again (median frame 97.7%; 90% of frames leave at most 6,765 pixels), in
328 runs a frame on average (800 at most). Here the clear stage is 65.4 ms
cycle-exact, 9.6% of the 681.7 ms frame, so **the ceiling is about 65 ms a
frame** (estimate: the whole stage), four times the default build's. Even
the plain band clear of 2.5 would shrink the stage to about a third here,
and its bookkeeping is per packet, not per pixel, so it does not grow with
the resolution; at this size its sign is unmeasured and may well differ
from the default build's.

Per-frame areas, run counts and input hashes are in
[`docs/performance/clear-overlap-2026-11-18.json`](docs/performance/clear-overlap-2026-11-18.json)
and, for 640x400,
[`docs/performance/clear-overlap-hires-2026-11-18.json`](docs/performance/clear-overlap-hires-2026-11-18.json).

**Reproduction.**

```sh
make trex_m68030_fbseq
python3 tools/measure_frames.py TREX/m68030/trex_fbseq.tos TREX/dsp/trex_dsp.lod \
  hatari_runs/fbseq --cpu-core mmu --frames 265 --timeout 3000
python3 tools/clear_overlap.py hatari_runs/fbseq/fbseq.res
make DOSBOX=/path/to/DOSBox trex_m68030_hires_fbseq
python3 tools/measure_frames.py TREX/m68030/trex_hires_fbseq.tos \
  TREX/m68030/TREXHIRS.LOD hatari_runs/hires-fbseq --dsp-name TREXHIRS.LOD \
  --memsize 14 --cpu-core mmu --frames 265 --timeout 6000
python3 tools/clear_overlap.py hatari_runs/hires-fbseq/fbseq.res --geometry hires
```

### 2.5b The band delta clear at 640x400: faster, and now armed there (2026-11-18)

2.5's band clear lost at 240x224 because its per-packet bookkeeping costs
more than the 8 ms it saves. That bookkeeping does not grow with the
resolution and the clear does, so it was re-taken on the 640x400 build of
6.6a, where 2.5a measured the band shape at 33.9% of a 65.4 ms clear.

**A gap first.** Only `rasterize_packet` marks bands (`delta_mark_packet`).
Since the span stream became the default (7.4h), 160 of every 256
qualified-opaque triangles never pass through it: `span_stream_draw` draws
them from the DSP's stream, so with the flag armed their pixels would never
be cleared. The default build has the same latent gap; it ships with the
flag off, and nothing here changes it (its executables are byte-identical).
For `TREX_HIRES`, `span_stream_draw` now tests `delta_clear_enabled` once
per triangle and, when armed, runs `span_stream_draw_marked`: the same draw
loop plus the span's first and last pixel compared into a per-triangle x
range (four instructions and two branches per span); the rows are the first
and the last span's, since spans arrive in row order. After the terminator
the bands are widened once, as `delta_mark_packet` widens them.

**Picture gate: every frame.** The 2.5a probe built for 640x400
(`trex_hires_fbseq.tos`), run with the flag at 0 and patched to 1 (one byte
by `cmp -l`), wrote **byte-identical `fbseq.res` files for all 265 frames**
(135,680,000 bytes each), so the bands cover every pixel any triangle --
streamed or not -- leaves behind. The armed run cleared 12,385,168 longwords
(46,736 a frame, 36.5% of the screen, just above 2.5a's pixel-hull lower
bound of 33.9%); the unarmed run cleared none through the delta path.

**Measured**, one linked executable, `delta_clear_enabled` 0 against a
one-byte patch to 1, identical 265-frame prefixes, Hatari `2.6.1-devel`,
fork source `c5d5bf34`, TOS 4.02, 14 MiB, `--monitor rgb`. Emulator
measurements, not physical-Falcon timings; the profiles must not be mixed.

| 640x400, same layout | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Band clear off | 685.9 ms / 1.458 FPS | 613.5 ms / 1.630 FPS |
| **Band clear on** | **668.5 ms / 1.496 FPS** | **574.2 ms / 1.742 FPS** |

| Stage, cycle-exact | Off | On | Delta |
|---|---:|---:|---:|
| Packet (DSP readback, build) | 453.3 ms | 446.7 ms | -6.6 ms |
| Clear | 65.4 ms | 24.9 ms | **-40.5 ms** |
| Raster | 153.6 ms | 183.4 ms | **+29.8 ms** |
| **Frame** | **685.9 ms** | **668.5 ms** | **-17.4 ms (+2.6% FPS)** |

On the MMU ledger the frame gains 39.3 ms (+6.8%): the clear saves the same
40.7 ms and the bookkeeping costs only 7.4 ms there, because that profile
charges no instruction execution time -- the cycle-exact profile is the one
that sees 2.5's instruction-fetch cost. **The sign is the opposite of
240x224's on both profiles**, for the reason the section opened with: the
saving scaled with the screen (four times the area) and the bookkeeping did
not. The packet stage moving by 6.6 ms is the frame's balance shifting, not
work removed from it.

**Armed in the 640x400 build.** `make trex_m68030_hires` assembled with
`-DTREX_DELTA_ON`, byte-identical to the patched executable measured above.
**Superseded by 2.5c**: the build now lets the DSP mark the bands
(`delta_clear_enabled` = 2). The default and release builds keep the flag
at 0 and are unchanged.

**Layout note.** Adding `span_stream_draw_marked` moved the unarmed
640x400 build from 6.6a's 681.7 to 685.9 ms cycle-exact (+4.1 ms in the
raster stage, 2.1's layout sensitivity), at an unchanged picture.

**What is left.** 2.5a's ideal clear would wipe 1.1% of the screen instead
of these bands' 36.5%, so up to another ~24 ms of clear remains, and the
bookkeeping (+29.8 ms) is now the larger term. The DSP-side marking route
of 2.5 would remove the bookkeeping from the 68030; unbuilt.

Raw counters, commands and input hashes are in
[`docs/performance/hires-deltaclear-2026-11-18.json`](docs/performance/hires-deltaclear-2026-11-18.json).

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_hires trex_m68030_hires_fbseq
python3 tools/measure_frames.py TREX/m68030/trex_hires.tos \
  TREX/m68030/TREXHIRS.LOD hatari_runs/hires-dc1-ce --dsp-name TREXHIRS.LOD \
  --memsize 14 --cpu-core cycle-exact --videl-contention on --frames 265 \
  --timeout 6000
cp TREX/m68030/trex_hires.tos hatari_runs/hires_dc0.tos
python3 tools/patch_data_flag.py hatari_runs/hires_dc0.tos \
  TREX/m68030/build/trex_hires.lst delta_clear_enabled 0 1
```

### 2.5c The bands marked by the DSP: 668.8 -> 648.3 ms at 640x400 (2026-11-18)

2.5b's band clear saved 40.5 ms of clear at 640x400 and paid 29.8 ms of
68030 bookkeeping for it (cycle-exact). 2.5 named the way out: let the DSP,
which already holds every built triangle's geometry, mark the bands. This
is that route, built for `TREX_HIRES` only.

**DSP (`HIRES=1` image).** A 50-band table, one (xmin, xmax) word pair per
8-row band, lives in the spare X words after `prelight_table`
(`band_table`, assembled empty: xmin `$FFF`, xmax 0). BUILD calls
`band_mark` for every triangle it builds -- record and stream alike --
just before `make_triangle_span`: `make_triangle_bbox` clamps the three
projected corners, and the bands from `ymin >> 3` to `ymax >> 3` are widened
to the box. A new control command, `CMD_GET_BANDS` = `$44` (decoded only in
this image, where neither SSI probe occupies the `$4x` range), answers
`ACK_BANDS` = `$700012` and the 100 words, then empties the table. The
image ends at P:`$09B4` (11 words below the ceiling).

**Host.** `delta_clear_enabled` now has three values in this build: 0 full
clear, 1 the 68030 marks (2.5b), **2 the DSP marks**. In mode 2,
`rasterize_packet` and `span_stream_draw` skip their marking, and right
after `dsp_packets_finish` -- every chunk of the frame acknowledged,
nothing in flight -- `dsp_fetch_bands` reads the table with
`dsp_block_handshake` (one word out, 101 in) into the band page of the
buffer this frame is drawn into. A wrong acknowledgement fills every band
with the full width (over-clearing, never a ghost) and counts in
`dsp_bands_errors`.

**One defect, caught by the gate.** The first image shifted the band index
with `rep #3 / asr`, which leaves the shifted-out bits in A0/B0; the
following `sub a,b` then borrowed across them and dropped a band at band
boundaries, and `asl a` carried one into the table address. The frame-
sequence gate failed (frame 100 `bfd0753d...` instead of `d6d0c18b...`,
1,293,568 longwords cleared instead of ~12.4 million). A `move a1,a` /
`move b1,b` after the shifts clears the fractions; everything below is the
repaired image.

**Picture gate: every frame.** The 640x400 frame-sequence probe with the
flag at 0 and patched to 2 wrote **byte-identical `fbseq.res` files for all
265 frames**. Mode 2 clears 12,496,232 longwords over the prefix, slightly
more than mode 1's 12,385,168: a triangle's clamped box encloses its
vertices, the 68030's hull only its chain ends.

**Measured**, one linked executable with the flag patched to 0, 1 and 2
(one byte each by `cmp -l`), one DSP image, identical 265-frame prefixes,
Hatari `2.6.1-devel`, fork source `c5d5bf34`, TOS 4.02, 14 MiB,
`--monitor rgb`. Emulator measurements, not physical-Falcon timings; the
profiles must not be mixed.

| 640x400, one layout | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| 0: full clear | 688.4 ms / 1.453 FPS | 623.8 ms / 1.603 FPS |
| 1: bands, 68030 marks | 668.8 ms / 1.495 FPS | 584.3 ms / 1.711 FPS |
| **2: bands, DSP marks** | **648.3 ms / 1.542 FPS** | **583.5 ms / 1.714 FPS** |

| Stage, cycle-exact | 0 | 1 | 2 |
|---|---:|---:|---:|
| Packet (DSP readback, build) | 467.1 ms | 458.8 ms | 467.2 ms |
| Clear | 65.5 ms | 25.0 ms | 25.2 ms |
| Raster | 142.1 ms | 171.5 ms | **142.5 ms** |

- **Cycle-exact: -20.5 ms against 68030 marking, -40.1 ms against the full
  clear** (+3.1% / +6.2% FPS). The raster stage is back to the unmarked
  142 ms: the 68030's bookkeeping is gone entirely.
- **MMU ledger: a tie with 68030 marking** (-0.8 ms). That profile charges
  the 68030 no instruction time, so its bookkeeping cost only ~6 ms there,
  and the DSP's marking costs about as much in the packet stage.
- **What the DSP marking costs.** Every arm of this image marks on the DSP
  (only mode 2 fetches), and the unarmed arm's packet stage rose from
  2.5b's 453.3 to 467.1 ms cycle-exact and from 513.4 to 526.9 ms on the
  ledger: **about 13.5 ms of BUILD, on the stage the frame waits on**.
  Those pairs span two layouts and two DSP images, so the figure is an
  estimate. It is the next lever here: the box is recomputed per triangle
  although prelight_run already computed it in the FINISH window, and the
  marking could move there, off the exposed stage.

**The build ships mode 2.** `make trex_m68030_hires` assembles with
`-DTREX_DELTA_DSP` (the longword is 2, and the assembler refuses it without
`TREX_HIRES`); the result is byte-identical to the mode-2 executable
measured above. Against the previously committed 640x400 build (2.5b, mode
1 without DSP marking: 668.5 / 574.2 ms) it is -20.2 ms cycle-exact and
+9.3 ms on the MMU ledger -- the two profiles disagree, and this project's
balance points follow the cycle-exact one (7.4h). The default and release
builds and the tracked `trex_dsp.lod` are byte-identical to before.

Raw counters, commands and input hashes are in
[`docs/performance/hires-dspbands-2026-11-18.json`](docs/performance/hires-dspbands-2026-11-18.json).

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_hires trex_m68030_hires_fbseq
for m in 0 1; do cp TREX/m68030/trex_hires.tos hatari_runs/hires_m$m.tos
  python3 tools/patch_data_flag.py hatari_runs/hires_m$m.tos \
    TREX/m68030/build/trex_hires.lst delta_clear_enabled $m 2; done
python3 tools/measure_frames.py TREX/m68030/trex_hires.tos \
  TREX/m68030/TREXHIRS.LOD hatari_runs/m2-ce --dsp-name TREXHIRS.LOD \
  --memsize 14 --cpu-core cycle-exact --videl-contention on --frames 265 \
  --timeout 6000
```

### 2.6 Frame-rate overlay — implemented, release only

`-DTREX_FPS` draws a five-cell `NN.NN` frames-per-second field into the top-left
corner of the render window, in white (`$ffdf`), from `gpu_draw_fps`. It is on
the `TREX.TOS` rule alone. Every other target — `trex_prepass*`, the `fb.res`
capture path, the span validator — must stay without it, because the overlay
writes into the framebuffer and would contaminate any dump or byte-identity
comparison. With the flag off the assembled binary is byte-identical to the
build that predates the feature (verified: both link to SHA-1 `3810c7e5`), so
the gate is not merely conventional.

Format and placement:

- **`NN.NN`, zero padded, never blanked.** Both digit pairs and the point hold
  fixed columns, so the field cannot shift sideways as the rate crosses 10.
- **Two fraction digits are what make it useful.** At the rate this renderer
  runs — 2.02–2.43 fps observed below — an integer field would sit on `02` and
  show nothing. The value is `20000/ticks` from the 200 Hz `_hz_200` tick, so
  the quotient carries its own hundredths and no second division is needed.
- **Clamped at both ends.** A zero tick delta would divide by zero and a long
  stall would overflow `DIVU.W`'s 16-bit divisor; the first pegs the field at
  `99.99`, the second reads `00.00`. Neither can wrap into a plausible number.
- **Independent of DSP availability.** The overlay is a release-side 68030
  write and is deliberately not gated on `dsp_program_loaded`. If `TREX.LOD`
  cannot be loaded, no T-Rex packets exist but the FPS field can still update
  on the black framebuffer; that distinguishes a live frontend from geometry.
- Drawn after `gpu_rasterize_ot` and before the page flip. The release replaces
  its word-sized presenter call with a same-width call to `gpu_draw_fps`, which
  tail-branches through `gpu_present_frame`; no second call is inserted ahead
  of the hot rasterizer text. The no-FPS release comparison explicitly forces
  the same word-sized BSR, while diagnostic targets keep their original short
  direct presenter call and byte layout. The overlay is consequently inside
  the release's present `TimeMark` bracket, but `TREX_RUN` disables
  `render_stats.res` in that build.

Cost and layout: plain CPU stores, no Blitter. The field is drawn 1:1 — 30x7
pixels for the whole readout — so a set source pixel is one `MOVE.W #$ffdf,(a4)`
straight into the framebuffer. Per frame that is a 30x7 wipe (105 longword
stores) plus at most 175 tested source pixels. That is an operation count, not
an end-to-end timing claim: this renderer has repeatedly shown that small text
movements can dominate the direct cost through instruction-cache phase.
Accordingly the whole overlay routine now sits after every existing render and
prepass routine, and the call-site substitution above is the same width with
the flag on or off. Enabling `TREX_FPS` therefore cannot move
`gpu_rasterize_ot`, `rasterize_packet`, `span_walk_half`, or the prepass host
code. On the wide 256-mode pixels a 5x7 glyph displays about 6.25x7
square-equivalent, which is near the readable limit on a 15 kHz monitor;
`FPS_SCALE` carries the ratio through the derived geometry, but doubling it
also needs the companion stores in the inner loop, which is written for 1:1.
The wipe is unconditional because `delta_clear_enabled` is a byte patch
applied to the built file: with the delta clear armed the frame clear only
touches dirtied bands and last frame's digits would survive underneath. The
font (11 cells x 7 bytes) sits at the end of the data section and the 10 bytes
of state at the end of BSS. An otherwise identical release build without
`TREX_FPS` was assembled and linked on 2026-08-12: the FPS build is 9,704 text
plus 1,174,040 data = 1,183,744 bytes, against 9,448 + 1,170,200 = 1,179,648
bytes without it. The actual growth is therefore exactly 4 KiB, not zero as
the first integration note claimed; BSS grows separately by 10 bytes. The
release/no-FPS listings put `gpu_rasterize_ot`, `rasterize_packet`,
`span_walk_half` and `prepass_frame_call` at identical addresses, and all
pinned BSS symbols retain identical section offsets. The text growth is 256
bytes and the total loaded text+data growth is 4 KiB, so the documented
256-byte instruction/data-cache phases and 4-KiB BSS anchors do not move.
This is an assembler/link layout validation, not a measured performance
result; physical-Falcon overlay cost remains unmeasured.

Validation: Hatari, TOS 4.02, Falcon DSP emulation, 4 MB ST-RAM, the runtime
`.lod` beside the executable. The field renders as specified and updates per
frame — `02.43` and `02.02` captured at different points in the choreography,
holding the same columns. These are emulator readings of an emulator's frame
rate; they are not a physical Falcon030 measurement, and the overlay running on
hardware will report whatever that machine actually does.

### 2.7 The first physical Falcon measurement: 1.05 FPS, and the emulator is 2x optimistic

Every figure in this file before this section is a corrected-Hatari
measurement, and every one of them is labelled as such because a physical
Falcon030 timing had never been taken.  On 2026-09-02 one was.  Running the
viewing package (`make fps_package`: the release configuration, frame-rate
field on, no GEMDOS writes at all) on a Falcon030 with an SC1224 RGB
monitor, the counter reads **01.05** during the close-up head frames --
**952 ms/frame** against the emulator's 461.7 ms mean.

**The renderer is correct on hardware.**  The photographed frame is the
textured, lit, correctly ordered T-Rex head: teeth, eye, tint and depth cue
all as the emulator draws them.  The port runs on the machine it was written
for.  A pixel-level check is a separate matter and is what the profile
package's `fb.res` is for.

**It is not the close-up that is expensive.**  The obvious reading of a slow
frame during the closest approach is that those frames are the hard ones,
and that reading is wrong.  A per-segment curve was taken to settle it, using
an instrument this file did not have: the diagnostic build rewrites
`render_stats.res` after every frame, so sampling that file *during* a run
and differencing consecutive samples gives the mean frame time over each
stretch of the choreography, from one run and with no change to the binary.
Over the whole 276-frame run:

| frames | ms/frame | | frames | ms/frame |
|---|---:|---|---|---:|
| 0-15 | 377.3 | | 135-180 | 468.8 |
| 15-45 | 423.7 | | 180-210 | 454.3 |
| 45-75 | 447.7 | | 210-240 | 482.3 |
| 75-105 | 467.3 | | 240-270 | 491.3 |
| 105-135 | 486.0 | | **overall** | **461.7** |

The spread is 377 to 504 ms across the entire animation -- the first frames
are cheapest because the model is distant, and the trend is mildly upward to
the end.  There is no 952 ms scene anywhere in it.  The hardware is
**2.06x** the emulator's mean and **1.89x** its worst segment, which makes
this a uniform factor rather than a scene effect.

**Both leading causes were named in this file before the run, which is what
makes them predictions rather than excuses.**  Section 8 states that 2.4a's
core "charges nothing for executing the transfer loop and models no Videl
contention, so PIO's real cost on a Falcon is invisible to this measurement
by construction"; section 3.10 establishes that the clear stage already sits
at the memory-bus floor, so the rasterizer is bandwidth-bound and not
instruction-bound.  A 256x224 true-colour screen is 114,688 bytes that Videl
reads out of ST-RAM every displayed frame, on the same 16-bit bus the
rasterizer writes pixels through, and Hatari charges the 68030 nothing for
it.  Either that or the host-port PIO loop, or both.

**What separates them is one hardware run, and the instrument is built.**
`make prof_package` produces `TREXPROF.ZIP`: the diagnostic build, whose
`render_stats.res` splits the frame into DSP set-up, DSP readback and packet
build, framebuffer clear, Ordering Table insertion, rasterizer and present,
with `stats_flush_enabled` patched to 0 so it costs no per-frame disk
traffic and `trex_shutdown` still writes the file once on a clean keypress
exit.  Against the emulator's 13.2 / 186.6 / 14.5 / 2.5 / 242.4 ms the answer
is mechanical: a rasterizer that grew disproportionately is Videl stealing
the bus, a packet stage that grew disproportionately is the host port.  The
same run also writes the frame-100 `fb.res`, so the checkpoint that has
gated every change in this file -- `d89958b3...3d16` -- gets its first test on
real silicon.

**What this changes about everything above.**  Nothing is retracted: the
emulator figures are reproducible, internally consistent and were correct as
comparisons between builds, which is what they were used for.  A/B results
measured here -- 2.4k's -38.6 ms, 8.2b's -24.9, 2.4j's -2.1 -- compare two
builds under the same emulator and are unaffected by a constant factor.  What
is now known is that the ABSOLUTE figures understate the machine by about
2x, so "2.19 FPS" was never a Falcon number and the three-FPS gate of section
8.2 is further away than it looked.  The corrected clock of 2.4g fixed the
DSP's rate; this is a second, independent correction of the same kind, and
until it is attributed no absolute frame time in this file should be quoted
as a Falcon figure.

**Frame 100 on hardware is byte-identical (2026-09-02).**  Both hardware
packages, `TREXPROF` and `TREXDMA`, wrote their `FB.RES` on the Falcon, and
both hash to `d89958b3...3d16`, the emulator's checkpoint.  The entire
pipeline -- DSP morph, transform, culling, lighting and span setup, the
host-port transport, the packet build and the rasterizer -- produces the same
107,520 bytes on the machine as under Hatari.  The 2x is therefore timing
alone; nothing in what the emulator *computes* is wrong.  The files that
attribute the 2x did not come back with the pictures: `RENDER_S.RES` from
either package (written only on a keypress exit) and `TREXDMA`'s
`SSI_DMA.RES` and `SSI_DCAP.RES` (written before the renderer starts) were
not among the returned files, so the stage split and the SSI/DMA verdict are
still outstanding until those three are collected from the run directories.

### 2.7a Attributing the 2x: the emulated frame, measured (2026-09-07)

The stage split from hardware is still outstanding, but the *emulator* side of
the comparison has now been taken apart with Hatari's CPU profiler, and two of
the three candidates named above can be sized without it.

**First, two configuration/model terms account for about half the factor.**
All figures `make measure`, RGB, over the same 265-frame prefix (the contention
arm needs `--run-vbls 6800` to reach it, or the two means cover different
stretches of the choreography):

| Arm | ms/frame | FPS | hardware / emulator |
| --- | ---: | ---: | ---: |
| canonical (`--mmu true`), no Videl contention | 433.7 | 2.31 | 2.19x |
| canonical + Videl contention | 464.6 | 2.15 | 2.05x |
| `--mmu false --cpu-exact true`, no contention | 556.1 | 1.80 | 1.71x |
| `--mmu false --cpu-exact true` + contention | 584.4 | 1.71 | **1.63x** |

Frame 100 hashes to `d89958b3...3d16` in every arm. The MMU core, which
`make measure` has always used, charges **no instruction execution time at
all**; moving to the cycle-exact core costs +28 %, and the new COMBEL Videl
model costs a further +5 to +7 %. Together they take 2.19x down to 1.63x --
roughly half the gap, and neither is a change to this program.

**Second, a fifth of the emulated frame is the CPU spinning on the DSP.**
Profiled under the cycle-exact core, differencing a VBL 0-3000 run against a
VBL 0-1500 run so the window is pure steady-state rendering (30 s, 480.8 M
cycles):

| | cycles | share | executions | cycles each |
| --- | ---: | ---: | ---: | ---: |
| TREX's own code | 372.1 M | 77.4 % | 57.05 M instr | 6.52 CPI |
| TOS ROM | 108.7 M | 22.6 % | 20.07 M instr | 5.42 CPI |
| `$E0518E btst.b #0,$FFFFA202` (HRDF poll) | 58.4 M | **12.2 %** | 7,951,188 | 7.35 |
| `$E05196 move.l $FFFFA204,(a1)+` (RX) | 29.2 M | **6.1 %** | 1,156,184 | 25.21 |
| `$E0517E move.l (a0)+,$FFFFA204` (TX) | 7.1 M | **1.5 %** | 320,856 | 21.98 |
| **TOS XBIOS DSP transport, total** | **94.6 M** | **19.7 %** | | |

**5.4 poll iterations per transferred longword**, and the polling alone is 12 %
of the machine. Everything else in TOS ROM is boot: the `$E044C4` MFP GPIP-5
loop is 16 % of the first 1500 VBLs and 0.15 % of the second 1500, and
`--drive-a false --drive-b false` moves the frame time by 0.4 % (462.9 against
464.6 ms), which is noise.

**What that isolates.** The emulator charges 7.35 cycles for the HRDF poll
against dspmark's hardware figure of 7.10 for a host-port byte read -- right to
3 %. The per-poll *price* is therefore not the problem; the *number* of polls
is, and that is set by how quickly the emulated DSP produces the next word.
The fork runs the DSP in a burst after each 68030 instruction rather than
against the global clock, and charges no BCR wait states for its external P/X/Y
accesses (F030Arcade `docs/falcon-timing-probe.md`, WP2 and WP3), both of which
make it answer sooner than a DSP56001 with external memory. A real DSP that is
slower makes the real CPU spin longer, and the packet stage grows on hardware.
That is precisely the signature `TREXPROF`'s `RENDER_S.RES` would show, and it
is now a quantitative prediction rather than a hypothesis.

The two terms are complementary, not alternatives. With the DSP wait at 19.7 %
of the frame under-modelled by k and everything else slower on hardware by s,
0.197k + 0.803s = 1.63: s = 1.3 (dspmark's +54 % on a taken branch) needs
k = 3.0, s = 1.5 needs k = 2.2. Neither term alone closes it.

**One term runs the other way.** The emulator charges 25.2 cycles for the
longword RX read where dspmark measured 16.22 on hardware -- 55 % too dear.
Correcting the fork's per-size host-port table makes the emulator *faster* and
widens the gap by about 2 % of the frame. The same is true of the rasterizer's
`move.b (0,a5,d1.l),d0` at 11.01 cycles and the clear's `move.l d0,(a0)+` at
8.79, both of which sit below hardware's 11.44 / 10.28 for a cache-missing
ST-RAM access.

**Still needed to close it**: `RENDER_S.RES` from a hardware `TREXPROF` run, to
divide the measured 952 ms between the packet stage and the rasterizer. The
prediction above says the packet stage carries the larger share of the growth.

### 2.7b The 68030's internal times, charged: 1.51x to 1.20x of the hardware frame (2026-11-22)

**Status update (2026-11-23).** The model is no longer opt-in. Fork commit
`1fd48884` (F030Arcade pin `32481f4`; upstream merged since, pin `2e66bf0`)
turns it on by default for a Falcon 68030 in cycle-exact mode without MMU.
`HATARI_CPU030_TIMING=off` restores the bare core. That commit also adds a
2-clock wait between the two word cycles of a long ST-RAM write, which moves
dspmark's long-write line from 8.60 to 10.66 (hardware 10.44).

The September-build figures below predate that wait. The vehicle figures
of 6.6k and 7.4k name the `hatari.exe` SHA-256 they were taken with:
- `19bf994e…`: before the wait.
- `5c5b56fb…`: with it, about +0.8–0.9% per frame on the trail vehicles.
- `b2d65b04…`: adds the f030probe-fitted Falcon bus model (fork `89b455f8`,
  `f5d5ba11`). It moves every split optimum to share 256 (section 2.8f).

**Why the gap was partly CPU.** The fork's 68030 cycle-exact core charges 2
clocks per prefetched instruction word and its bus traffic, and nothing of
the MC68030 manual's internal times (3.19). A taken `DBcc` or `Bcc`, an
indexed address or `ADDA.W`'s sign extension cost nothing extra.

**The fix.** It is opt-in: `HATARI_CPU030_TIMING=manual`, F030Arcade fork
branch `cpu030-manual-timing`, binary `build-ucrt64-030t`, SHA256
`d0f5a002...`, not pinned. It pads every instruction to the manual's
cache-case time with the overlap of formula 11-2, adding the wait states of
its RAM accesses. Instructions touching the I/O page keep the fork's
calibrated host-port timing. F030Arcade's DEBUGGING.md has the model and its
check against dspmark's hardware column; it matches the hardware's
`subq`/`bne` loop (8.04 against 8.08), `nop` (2.16 against 2.18) and
ST-RAM long reads (11.44 against 11.60). With the variable unset the binary
times exactly as the pinned one: the trail measures 322.0 ms and
`0dc7213b...` on both.

**The September build, re-measured.** This is the build a stock Falcon ran
at 952 ms in the close-up frames (2.7). It was rebuilt from `8eb7694` in a
scratch worktree, then run cycle-exact with Videl contention, 4 MiB, over 265
frames. Emulator only:

| | Default core | `manual` |
|---|---:|---:|
| Frame | 631.7 ms | **794.5 ms** |
| DSP set_frame | 13.7 | 19.8 |
| DSP readback + packet build | 193.6 | 206.5 |
| Framebuffer clear | 15.9 | 16.7 |
| Rasterizer | 403.6 | 544.2 |
| Frame 100 | `d89958b3...3d16` | `d89958b3...3d16` |
| Hardware / emulator | 1.51x | **1.20x** |

- The default core's 631.7 ms is above 2.7a's 584.4 ms because the fork has
  changed since September.
- Most of the 163 ms the internal times add falls on the rasterizer, which
  2.7a's arithmetic expected to grow on hardware.
- The packet stage moves by only 13 ms. The rest of the gap is where 2.7a
  put it: the DSP and host-port timing the fork still under-models (WP2 to
  WP4 of F030Arcade's timing probe). The hardware 952 ms is a close-up
  reading, and the emulator's close-up segments run about 5% above its
  mean, so the true remaining factor is somewhat below 1.20.

**The current trail under the same model.** 160 frames, 640x400, 14 MiB:

| | Frame | Packet | Clear | Raster |
|---|---:|---:|---:|---:|
| Default core | 322.0 ms | 219.9 | 34.6 | 60.2 |
| `manual` | 400.4 ms | 197.3 | 40.5 | 150.8 |

The frame-100 hash is identical. The 68030 side grows, so the stream share
that balances the two processors (6.6i, 7.4k) would move upward under this
model. The shares were tuned on the default core and are not re-swept here.

**What this changes.** Absolute frame times in this file stay default-core
figures, and the A/B comparisons stand. A decision that rests on 68030
instruction timing should now also be checked under `manual`: loop shape,
addressing modes, reordering, the CPU half of the stream balance. The model
is one benchmark and one frame time away from hardware, not calibrated
against a TREX stage split; `RENDER_S.RES` from a hardware `TREXPROF` run
is still the missing piece.

**A DSP term the emulator could not show: the BCR is never cleared (refuted below).**
- F030MXDRV's `dspprobe` measured on a Falcon (2026-09-02) that the DSP's
  Port A Bus Control Register is `$FFFF` after `Dsp_ExecBoot`. That is
  15 wait states, so every external P fetch and X/Y access costs 17 clocks
  instead of 2.
- Snow Bros confirmed it on hardware (F030Arcade PORTING.md, "Clear the
  DSP's BCR before the kernel does any real work"): its DSP throughput
  doubled once its loader cleared the register.
- `trex_dsp.asm` never writes `m_bcr`. Its hot code lives in external P
  above the 512 internal words: the span walker at P:`$0787`, `ss_half` at
  `$0828`, `prelight_run` at `$031B`, the record copy at `$0273`. So do the
  resident arrays above X/Y:`$00FF`.
- Hatari stores the register and ignores it, so no emulator run here
  includes that cost.
- Whether `Dsp_LoadProg`, the path TREX uses, also leaves `$FFFF` behind
  has not been measured (probe item B3 in F030Arcade's timing probe).
- If it does, the DSP side of every hardware frame runs up to 8.5 times
  slower than modelled. That is consistent with 2.7a's finding that the
  DSP term needs a factor of 2.2 to 3.0, and with the packet stage carrying
  the remaining gap. This is a hypothesis.
- **Applied 2026-11-22:** `movep #0,x:m_bcr` is now the first
  instruction at `main` (P:`$0040`) in every image.
  - It adds two program words: default P:`$092B`, `trex_dsp_cam.lod`
    `$0918`, trail `$095E`. The documented tightest variant moves from
    `$09BA` to `$09BC`.
  - Hatari ignores the register, so frames and timing are unchanged.
    Gates, cycle-exact with contention, on the fork's default core:
    - The default 240x224 pair, with the committed image and the new image
      on the same host, measures 317.9 ms/frame both ways over 265 frames.
      Frame 100 is `d89958b3...3d16` and 9,049,666 pixels are written.
    - The 640x400 trail measures 322.0 ms over 160 frames, with frame 100
      `0dc7213b...`.
  - What it is worth on a Falcon is open until the next hardware run. If
    `Dsp_LoadProg` left `$FFFF`, every earlier hardware figure, the 952 ms
    of 2.7 included, ran the DSP with fifteen wait states.

**Refuted the same day: `Dsp_LoadProg` already clears the BCR.** Two pieces
of evidence, independent of each other:
- **The ROM.** TOS 4.02 holds five copies of DSP code that set the port
  control and then the BCR: `movep #1,x:$FFE0` followed by
  `movep #0,x:$FFFE` (DSP words `08F4A0 000001 08F4BE 000000`, at ROM file
  offsets `$4AA39`, `$4AA60`, `$4AAF9`, `$4AB32` and `$4AB65`). These are
  TOS's own DSP loaders, the code behind `Dsp_ExecProg` and `Dsp_LoadProg`.
  Only a bare `Dsp_ExecBoot` program, like MXDRV's probe or Snow Bros'
  loader, starts with `$FFFF`.
- **The model.** The fork now charges BCR wait states (F030Arcade
  DEBUGGING.md). It reproduces dspprobe's hardware 850 ticks with 847. The
  September build, which never cleared the register, measures 789.5 ms
  under it against 794.5 ms without it, with frame 100 unchanged: its DSP
  ran with the BCR at zero all along.

So the BCR was never a TREX term, on the emulator or on the Falcon, and it
does not explain any of the remaining gap. The clear at `main` stays: it
costs two words and no time, and it keeps the image correct under a loader
that does not clear the register.

### 2.8 Where the DSP's clocks go in the stream pipeline: a PC-range profile (2026-11-19)

**Question.** 7.4g reads the share sweep as "above the optimum the frame waits
on the DSP", and 7.4i concluded from the compact stream that "the frame waits
on DSP arithmetic". Neither was measured on the DSP. The stage timers are the
68030's, 2.4l's ladder belongs to the legacy pipeline, and Hatari's own DSP
profiler does not survive a run of the corrected build. This section measures
what the DSP does with every clock of a default frame and of a 640x400 frame.

**Instrument.** Emulator-side, so the measured programs are the unchanged
default and 640x400 pairs. The Hatari fork's `DSP_Run` books every executed DSP
instruction's oscillator clocks to the P-address ranges named in
`HATARI_DSP_PCPROF="lo-hi,..."` (up to 24, overlapping allowed) and rewrites
the totals to `dsp_pcprof.txt` in the run directory every 10 ms of DSP time,
because `tools/measure_frames.py` kills the emulator. Three companions:
`HATARI_DSP_PCPROF_START=<pc>` starts the count when that address first
executes (here `command_set_animated_frame`, which skips the program's
set-up); `HATARI_DSP_PCPROF_CALLERS=lo-hi` books the clocks spent inside one
range by the return address on the system stack, which separates the callers
of the shared `receive_word` / `send_word`; `HATARI_DSP_PCPROF_CMD=pc,ret`
splits the main loop's wait for a command by the command that ended it.
`tools/dsp_pcprof.py env <listing>` derives all four values from the labels of
the ASM56000 listing, and `tools/dsp_pcprof.py report <listing> <file>` turns
the result into milliseconds per frame. Waiting is defined as the `JCLR` clocks
beyond one six-clock poll per transferred unit or word.

The instrument only observes. With it armed the diagnostic default measures
365.3 ms and the 640x400 build 617.3 ms cycle-exact (617.5 and 617.4 in two
earlier armed runs), frame 100 `d89958b3...3d16` and `f8781fbf...630e` --
7.4h's figure and, within 0.2 ms, 7.4i's 617.5. The
booked clocks come to 366.3 and 619.0 ms a frame: the count starts at the
priming animation before frame 0 and ends a few milliseconds after frame 265's
statistics, so it runs 0.3% over the bracketed frame time, and that agreement
is also the check that one booked clock is 1/32,000,000 s.

**Measured**, identical 265-frame prefixes, cycle-exact with Videl contention,
Hatari `2.6.1-devel`, fork source `c5d5bf34` plus the profiler patch (binary
`e0894bfc...`), TOS 4.02, 16 MHz 68030, corrected 32 MHz DSP; default pair at
4 MiB (`trex_dsp.lod` `92d4744c...`), 640x400 pair at 14 MiB (`TREXHIRS.LOD`
`afcd5686...`). Emulator measurements, not physical-Falcon timings. Raw
counters:
[`docs/performance/dsp-pcprof-2026-11-19.json`](docs/performance/dsp-pcprof-2026-11-19.json).

| DSP time per frame | 240x224 default | | 640x400 | |
|---|---:|---:|---:|---:|
| Stream walker, arithmetic | 54.7 ms | 14.9% | 138.3 ms | 22.3% |
| **Stream walker, waiting on the SSI transmitter** | **28.6 ms** | 7.8% | **116.2 ms** | 18.8% |
| Span setup (`make_triangle_span`, `span_div`, UV fetch) | 63.9 ms | 17.4% | 70.9 ms | 11.4% |
| Sort key and lighting (`make_triangle_zkey`, `_shade`) | 54.7 ms | 14.9% | 59.0 ms | 9.5% |
| Area, bounding box, projected lookups | 34.7 ms | 9.5% | 41.5 ms | 6.7% |
| Order keys and index reload (`command_prepass` to the end) | 27.4 ms | 7.5% | 28.7 ms | 4.6% |
| Transform and project | 11.6 ms | 3.2% | 11.6 ms | 1.9% |
| BUILD chunk loop and record pack | 10.6 ms | 2.9% | 11.8 ms | 1.9% |
| `prelight_run`'s own loop | 4.5 ms | 1.2% | 4.7 ms | 0.8% |
| Band marking and `GET_BANDS` | -- | | 6.2 ms | 1.0% |
| **Host port: waiting for the host to send** | **46.0 ms** | 12.6% | **98.3 ms** | 15.9% |
| Host port: waiting for the host to read | 6.7 ms | 1.8% | 7.0 ms | 1.1% |
| Host port: word moves | 8.1 ms | 2.2% | 8.8 ms | 1.4% |
| Everything else (dispatch, animation, morph) | 15.0 ms | 4.1% | 16.0 ms | 2.6% |
| **Booked** | **366.3 ms** | | **619.0 ms** | |
| of which not computing (the three waits) | 81.3 ms | 22.2% | 221.5 ms | 35.8% |

The wait for the host to send, by the command that ended it (the remaining
3.9 and 3.6 ms are data words inside a command):

| Main loop waiting for | 240x224 default | 640x400 |
|---|---:|---:|
| `GET_TRIANGLES`, the fetch of a finished chunk | 23.5 ms (0.73 ms x 32.2) | 38.4 ms (1.09 ms x 35.4) |
| `BUILD_TRIANGLES`, the next chunk's list | 12.2 ms (0.38 ms x 32.2) | 13.0 ms (0.37 ms x 35.4) |
| `PREPASS`, the order keys that start a frame | 1.1 ms | **38.4 ms** |
| The four animation commands | 5.4 ms | 4.3 ms |
| `GET_BANDS` | -- | 0.7 ms |
| **All** | **42.1 ms** | **94.8 ms** |

The SSI transmitter per frame: 31,169 units at 240x224 (20,360 texel units,
two header units for each of 5,120 spans, 569 terminators) and 116,858 at
640x400 (83,726 texel units, three header units for each of 10,838 spans, 618
terminators). A texel unit waits 36.2 and 39.7 clocks on average on top of the
loop's own 20; the last header unit, which follows the previous one after two
instructions, waits 33.5 and 29.8.

**What it says.**

- **The DSP is not saturated.** It spends 22% of a default frame and 36% of a
  640x400 frame in a polling loop. "The frame waits on the DSP" is true of
  the packet stage as the 68030 sees it; it is not true that the DSP computes
  throughout.
- **The wire does bind the walker.** A texel unit costs 20 clocks of arithmetic
  and then waits for the transmitter, 56 to 60 clocks a unit in all, against
  the 64-clock unit period of 7.4f's 1 MB/s (a span's first texel unit follows its
  prestep arithmetic and waits less, which pulls the mean below 64). That is 116 ms a frame at
  640x400. **This corrects 7.4i's reading**, not its measurement: the compact
  stream removed units and the packet stage did not shrink, but the reason
  cannot be that the transfer was hidden behind arithmetic. By instruction
  count (an estimate, not a measurement) its encoders cost about as many
  clocks as the unit periods they replaced, or more: roughly 220 for a
  continuation header against the 192 of three header units, and roughly 105
  for a delta pair against the 128 of two texel units.
- **Every chunk hand-over leaves the DSP idle for 1.1 to 1.5 ms**, 35.7 ms a
  frame at 240x224 and 51.4 ms at 640x400. Having acknowledged a chunk, the
  DSP waits for `GET_TRIANGLES`: the host polls for the acknowledgement only
  between two draws (`stream_drain_chunks`) and not at all during the
  framebuffer clear, which it starts right after launching chunk 0, and then
  spends two `Dsp_BlkUnpacked` transactions. After the records it waits again
  while `dsp_send_build_chunk` assembles the next list.
- **At 640x400 the DSP finishes its frame-ahead work 38 ms before the host
  asks for the order keys**; at 240x224 it is 1 ms. Share 160 was located on
  the default build (7.4g) and puts the two processors level there. At 640x400
  the 68030's tail is the longer one, which is direct evidence that the share
  is not at its optimum for that build (6.6a: "not located").
- **Arithmetic ranking.** Span setup is the largest single phase at 240x224
  (63.9 ms) and the walker's arithmetic at 640x400 (138.3 ms). Sort key,
  lighting, area and bounding box together are 89 and 101 ms; they run in the
  frame-ahead pass for every triangle and again in BUILD for the listed ones,
  and this profile does not separate the two.

**Levers.** Status 2026-11-19: the first is built and the share re-swept on
both builds (section 2.8a); the third is not built. The bounds are the
measured waits; the frame gain is
smaller, because the 68030's own waiting is not measured here and the share
has to be re-balanced after any of them.

1. *Chunk hand-over* (35.7 / 51.4 ms of DSP idle). Send the next chunk's list
   while the current one is still being built -- 3 + 96 words of input
   buffer; the X pad has 885 spare words at 240x224 -- and poll for the
   acknowledgement inside the clear. No new transport.
2. *The 640x400 share and frame start* (38.4 ms). Sweep the share at 640x400,
   or let the host choose the marks from its backlog when it assembles a
   chunk's list (`dsp_send_build_chunk` already decides them there), which
   would also fit the balance to a physical Falcon without a sweep.
3. *The transmitter wait* (28.6 / 116.2 ms). An interrupt-drained transmit
   buffer would let the walker run ahead of the wire; its service costs clocks
   per unit (8 to 12 clocks would be 8 to 12 ms at 240x224 and 29 to 44 ms at
   640x400, an estimate), and an SSI transmit interrupt under Crossbar
   handshake has been exercised neither in the emulator nor on hardware.

**Not established.** Emulator only. The 68030's waiting -- the counterpart
needed to turn a DSP-side bound into a frame prediction -- is not measured.
The unit period of a real handshaked route is unknown (7.4f), and with it the
transmitter wait on hardware.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_hires
cp TREX/dsp/build/TREXDSP.LST hatari_runs/hires.lst   # before the next assembly
eval "$(python3 tools/dsp_pcprof.py env hatari_runs/hires.lst)"
python3 tools/measure_frames.py TREX/m68030/trex_hires.tos \
  TREX/m68030/TREXHIRS.LOD hatari_runs/pcprof-hires-ce --dsp-name TREXHIRS.LOD \
  --memsize 14 --cpu-core cycle-exact --videl-contention on --frames 265 \
  --timeout 6000
python3 tools/dsp_pcprof.py report hatari_runs/hires.lst \
  hatari_runs/pcprof-hires-ce/dsp_pcprof.txt
```

For the default pair build `trex_m68030`, keep its listing the same way and
drop `--dsp-name` and `--memsize`. The Hatari binary needs the profiler patch
to `src/falcon/dsp.c`; without the variables it behaves as before. The patch is fork commit
`24cd93e7`.

### 2.8a The chunk hand-over, shortened: 365.3 -> 348.5 ms and 617.3 -> 590.5 ms (2026-11-19)

2.8 measured the DSP idle for 1.1 to 1.5 ms at every chunk hand-over. This
section removes the two parts of that wait the host can remove without a new
protocol, and re-sweeps the share afterwards. **Host only**: no DSP word, no
transaction and no DSP image changes (`trex_dsp.lod` `92d4744c...`,
`TREXHIRS.LOD` `afcd5686...`, both as before).

**What changed.**

- **The next list is assembled ahead** (`handover_prebuild_enabled`).
  `dsp_send_build_chunk` is split: `dsp_prepare_build_chunk` assembles a
  chunk's list -- the three header words and, per triangle, its number with
  the stream mark and its two UV words -- and the send is one
  `Dsp_BlkUnpacked`. `dsp_prepare_ahead` calls the first right after a chunk
  has been launched (in `dsp_packets_begin` and at the end of
  `dsp_drain_chunk_pipeline`), for the chunk that follows the one in flight,
  so the hand-over itself is the fetch and one block send. The DSP used to
  wait in its main loop while the list was assembled between the two.
- **The clear hands chunks over** (`clear_service_enabled`). The framebuffer
  clear looks at RXDF once per row (full clear) or once per band (band delta
  clear) and calls `clear_service_chunk`, which runs
  `dsp_drain_chunk_pipeline` for one chunk: fetch, launch the next, unpack,
  build the heads, resolve. Nothing is drawn. Before, the DSP finished its
  first chunk early in the clear and waited for the rest of it.
- **The share** is 168, and 176 with `TREX_HIRES` (160 for both before): with
  the DSP's packet stage shorter, the balance point moved towards the DSP.

**Ownership and ordering.**

- `dsp_triangle_chunk_tx` holds the *next* chunk's list from the moment the
  previous send has returned; the DSP has taken every word by then.
  `dsp_chunk_prepared`, `dsp_chunk_next_count` and `dsp_chunk_next_words`
  describe it. `dsp_triangles_remaining` is deducted at the send, no longer
  at assembly, so "more to send" keeps its meaning in the pipeline.
- The stream marks (`order_marks`, `span_share_acc`) are decided at assembly,
  chunk after chunk in list order as before, so the same triangles are
  marked. A list is assembled only for positions the draw loop cannot have
  reached (`order_drawn` stays below `dsp_triangle_input_count`).
- `dsp_chunk_inflight` is set by `dsp_packets_begin` when chunk 0 goes out;
  `stream_drain_chunks` no longer sets it, because the clear may already have
  fetched chunks. A protocol failure during the clear is latched in
  `dsp_early_failed` and reported by `stream_drain_chunks`, so the fallback
  of `dsp_packets_finish` is reached as before. That path has no forced test
  (as in 4.1g).
- **The stage timers shift.** The clear stage now contains the hand-overs it
  performs (16.2 -> 23.6 ms at 240x224); the clear itself costs one flag test
  and one port read per row or band more. Compare frames, not stages.
- Text 15,546 -> 15,768 bytes at 240x224 (16,000 -> 16,222 at 640x400); data
  shrinks by the same 222 bytes behind its page pin and BSS is unchanged.

**Measured**, identical 265-frame prefixes, Hatari `2.6.1-devel`, fork source
`c5d5bf34` plus 2.8's profiler patch (binary `e0894bfc...`), TOS 4.02, 16 MHz
68030, corrected 32 MHz DSP, 4 MiB (14 MiB for 640x400). Emulator
measurements, not physical-Falcon timings; the two profiles must not be mixed.
The arms of one build are one linked executable with data longwords patched
(`tools/patch_data_flag.py`); the rebuilt defaults are byte-identical to the
patched executables that were measured. Raw counters and input hashes:
[`docs/performance/handover-2026-11-19.json`](docs/performance/handover-2026-11-19.json).

Cycle-exact with Videl contention, share 160, one layout per build:

| Arm | 240x224 | 640x400 |
|---|---:|---:|
| `master` (`3e4167a`) | 365.3 ms | 617.3 ms |
| Both flags 0 (this layout's control) | 366.0 ms | 615.8 ms |
| List assembled ahead only | 360.3 ms (-5.7) | -- |
| Clear service only | 357.0 ms (-9.0) | -- |
| **Both** | **352.2 ms (-13.8)** | **606.3 ms (-9.5)** |

Share sweep with both flags set, cycle-exact:

| Share of 256 | 240x224 | 640x400 |
|---:|---:|---:|
| 160 | 352.2 ms | 606.3 ms |
| 168 | **348.5 ms** | 597.6 ms |
| 176 | 349.6 ms | **590.5 ms** |
| 184 | 352.4 ms | 590.0 ms |
| 192 | 354.8 ms | 597.2 ms |
| 208 | 359.0 ms | 615.8 ms |
| 224 | -- | 634.8 ms |

The defaults, against the figures before this section:

| Build | Cycle-exact before | Cycle-exact now | MMU ledger before | MMU ledger now |
|---|---:|---:|---:|---:|
| Default diagnostic | 365.3 ms / 2.737 FPS | **348.5 ms / 2.869 FPS** | 351.8 ms / 2.843 FPS | **339.2 ms / 2.948 FPS** |
| `TREX.TOS` timing copy | 366.8 ms / 2.726 FPS | **349.0 ms / 2.865 FPS** | 353.1 ms / 2.832 FPS | **339.3 ms / 2.947 FPS** |
| 640x400 | 617.3 ms / 1.620 FPS | **590.5 ms / 1.693 FPS** | 561.0 ms / 1.783 FPS | 562.4 ms / 1.778 FPS |

That is **-16.8 ms, +4.8% FPS** cycle-exact and -12.6 ms, +3.7% on the MMU
ledger for the diagnostic build, -17.8 ms (+5.1%) and -13.8 ms (+4.1%) for the
release, and **-26.8 ms, +4.5% FPS** cycle-exact for 640x400. The "before"
columns are 7.4h's and 2.8's figures; the MMU-ledger 640x400 figure before is
this layout's control arm (7.4i recorded 562.0 ms for `master`), and the
default's control arm reads 352.4 ms there. Cycle-exact stages at the new
defaults: set frame 13.5, packet 227.0, clear 23.6, raster 84.2 ms at
240x224, and 13.2 / 446.6 / 27.3 / 102.9 ms at 640x400.

**The MMU ledger at 640x400 does not gain: +1.4 ms.** With both flags set and
the share left at 160 that profile measures 539.2 ms, 21.8 ms below its
control; share 176, the cycle-exact optimum, gives all of it back, because the
ledger charges the 68030 no instruction time and so wants a lower share
(7.4g found the same for the default build). The share follows the cycle-exact
profile, as it has since 7.4g; it remains one patchable longword.

The DSP's waiting (2.8's instrument, cycle-exact, per frame):

| DSP waiting for | 240x224 before | now | 640x400 before | now |
|---|---:|---:|---:|---:|
| `GET_TRIANGLES`, the fetch of a finished chunk | 23.5 ms | 10.6 ms | 38.4 ms | 20.4 ms |
| `BUILD_TRIANGLES`, the next chunk's list | 12.2 ms | 4.8 ms | 13.0 ms | 4.8 ms |
| `PREPASS`, the order keys that start a frame | 1.1 ms | 1.8 ms | 38.4 ms | 13.2 ms |
| The SSI transmitter | 28.6 ms | 29.7 ms | 116.2 ms | 128.6 ms |

The transmitter wait grows with the share: 32,522 and 129,435 units a frame
now, 31,169 and 116,858 before.

**Gates.**

- 240x224: all **512 frame hashes** of the hash build match the reference
  (`frmhash.res` `0a3f2fa1...`) at share 160 and at the new 168; frame 100 is
  `d89958b3...3d16` in every arm, and every 265-frame run writes 9,049,666
  pixels.
- 640x400: the frame-sequence probe with the DSP-marked band clear writes a
  `fbseq.res` **byte-identical to `master`'s for all 265 frames** (135,680,000
  bytes), at share 160 and at the new 176; frame 100 is `f8781fbf...630e` in
  every arm.
- The legacy and plain draw-order hosts still assemble and link.

**What it says.**

- The two parts are independent and add: -5.7 and -9.0 ms alone, -13.8 ms
  together at 240x224.
- The clear was the larger one. Servicing it alone takes the DSP's wait for
  `GET_TRIANGLES` from 23.4 to 10.9 ms a frame at 240x224: one wait per
  frame, behind chunk 0, was about half of that term.
- The gain only becomes a frame gain once the share follows: at share 160
  the faster DSP waits 7.7 ms (240x224) and 52.2 ms (640x400) for the frame to
  start, which the sweep turns into drawing taken off the 68030.

**Left of the hand-over**, per chunk at 240x224: 0.33 ms before the fetch and
0.15 ms before the next list, 15.4 ms a frame. The first is how long the draw
in progress takes to end (the host looks between two triangles) plus two
`Dsp_BlkUnpacked` calls, the second one more call. Removing it needs either
the host interrupt of the DSP port or a second list and record buffer on the
DSP; the 640x400 image has 11 program words left below its ceiling, so the
latter needs room made first. Unbuilt and unpriced.

**Not established.** No physical Falcon has run it. The share optima are the
cycle-exact emulator's.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030 trex_m68030_framehash trex_m68030_hires
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/handover-ce \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
cp TREX/m68030/trex_m68030.tos hatari_runs/handover_off.tos
python3 tools/patch_data_flag.py hatari_runs/handover_off.tos \
  TREX/m68030/build/trex_m68030.lst handover_prebuild_enabled 0 1
python3 tools/patch_data_flag.py hatari_runs/handover_off.tos \
  TREX/m68030/build/trex_m68030.lst clear_service_enabled 0 1
python3 tools/patch_data_flag.py hatari_runs/handover_off.tos \
  TREX/m68030/build/trex_m68030.lst span_stream_share 160 168
```

Arm 2.8's profile (`tools/dsp_pcprof.py env`) for the DSP-side waits.

### 2.8b The trail build's DSP profile: computing 80% of the frame (2026-11-21)

**Question.** Where does the trail build of 6.6i spend its 352 ms, and is
there a cheap gain left that keeps the picture?

**Instrument.** 2.8's PC-range profile: commit `24cd93e7` of the Hatari
fork ("falcon/dsp: PC-range clock profile behind HATARI_DSP_PCPROF"), one
commit after the `c5d5bf34` this machine's F030Arcade checkout pinned until
that day. It was built in a scratch copy for this run; the checkout was then
updated and rebuilt, and the trail build measures the same 352.4 ms on it.
With the profile armed the frame measures 352.4 ms, as without it.

**Measured**, one run, 497 frames, cycle-exact Hatari, 16 MHz, 14 MiB, TOS
4.02, gestures off; emulator only. Raw counters:
[`docs/performance/dsp-pcprof-trail-2026-11-21.txt`](docs/performance/dsp-pcprof-trail-2026-11-21.txt).

| DSP time per frame | ms | |
|---|---:|---:|
| Span setup (`make_triangle_span`, `span_div`, UV fetch) | 68.2 | 19.3% |
| Stream walker, arithmetic | 62.6 | 17.7% |
| Sort key and lighting (`make_triangle_zkey`, `_shade`) | 50.6 | 14.3% |
| **Stream walker, waiting on the SSI transmitter** | **38.1** | 10.8% |
| Area, bounding box, projected lookups | 34.8 | 9.8% |
| **Host port: waiting for the host to send** | **27.2** | 7.7% |
| Order keys and index reload | 16.0 | 4.5% |
| Transform and project | 11.6 | 3.3% |
| Everything else (dispatch, animation, morph) | 11.3 | 3.2% |
| BUILD chunk loop and record pack | 10.8 | 3.0% |
| Host port: word moves | 7.8 | 2.2% |
| Host port: waiting for the host to read | 6.0 | 1.7% |
| `prelight_run`'s own loop | 4.6 | 1.3% |
| Band marking and `GET_BANDS` | 4.3 | 1.2% |
| **Booked** | **353.8** | |
| of which not computing (the three waits) | 71.3 | 20.2% |

The wait for the host to send is 13.5 ms before `GET_TRIANGLES` (0.39 ms
× 34.4 chunks), 5.5 ms before `PREPASS` and 4.6 ms before `BUILD`.

Per frame the DSP streams 653 triangles as 5,275 spans and 27,201 pixels;
the 68030 keeps about 480 records. The SSI wait is 37 clocks per pixel.

**What it says.**
- The frame is DSP-bound: the DSP computes for 282 of 352 ms. At 640×400
  without the backdrop (2.8) it waited 36% of the time; here 20%.
- The work is per triangle, not per pixel: setup, lighting, area and order
  keys are 170 ms, and they do not shrink with the animal's size on screen.
  That is why half the pixels bought only a quarter of the frame time.
- The stream share cannot move it (6.6i's sweep): only the walker's 101 ms
  follows the share, and the 68030 is busy too.

**Candidates, none built, all estimates:**

| Candidate | Most it could give | What it needs |
|---|---:|---|
| SSI transmit from a buffer by interrupt, so the walker never waits and the wire keeps sending during the next triangle's setup | 38 ms | built in 2.8d: exact, 1 ms, not adopted |
| The hand-over left by 2.8a | 27 ms, of which 13.5 ms at the fetch | the host interrupt of the DSP port, or a second list and record buffer |
| Shorter per-triangle code in span setup and lighting | unpriced | 2.8c took 17 ms this way, exactly |
| Unrolled background restore (`delta_clear_bands` copies a longword per `DBRA`) | about 5 ms | measured in 2.8c: no gain, the copy is bus-bound |

A reduced mesh for the far side of the lap would cut the per-triangle work
directly, but it changes the picture and needs DSP memory for a second
mesh.

**Reproduction.** Build the fork at `24cd93e7` or later, then run the
measured trail build with the variables of
`python3 tools/dsp_pcprof.py env TREX/dsp/build/TREXDSP.LST` and report with
`--frames` set to the run's frame count. The listing must be the trail
image's: assemble `make trex_dsp_backdrop` last.

### 2.8c Per-triangle DSP code, shortened exactly: 352.4 -> 333.9 ms and 348.5 -> 332.4 ms (2026-11-21)

2.8b showed the trail frame is bound by the DSP's per-triangle arithmetic.
This section removes instructions from it without changing one result bit.

**What changed in `trex_dsp.asm`.**

| Step | Change | Trail frame |
|---|---|---:|
| | 2.8b's build, share 164 | 352.4 ms |
| 1 | `span_div`: the DSP56000 manual's signed-divide idiom. `ABS A A,B`, `EOR X1,B`, then the quotient's sign from N, in place of two tested negations and a flag kept in memory. About 13 divisions per surviving triangle | 345.8 |
| | span-stream share 164 -> 172 for the trail build (172: 344.3, 180: 345.2, 188: 349.0, 196: 352.6) | 344.3 |
| 2 | `span_div` returns at once for a zero dividend | 343.4 |
| 3 | `lookup_projected_xy` inlined into `make_triangle_area`: no call, the index scaled by two shifts, x stored in the dual move that fetches y | 339.4 |
| 4 | `lookup_projected_z` inlined into `make_triangle_zkey` the same way | 337.2 |
| 5 | Lambert loop branch-free: `RND` already sets N and Z, so `TLE X1,A` zeroes a back-lit light, and the sum saturates with `TGT` instead of calling `shade_clamp_sum` | 335.0 |
| 6 | Order keys: `(key >> 8) << 12` as four left shifts and a mask in place of twenty shifts | **333.9** |

`lookup_projected_xy` is gone; `tools/dsp_pcprof.py` takes the area range
from `make_triangle_area` when the label is absent. The trail image now
ends at P:`$098E`.

**Measured**, cycle-exact Hatari with Videl contention, 16 MHz, TOS 4.02,
fork `24cd93e7`; emulator only, one run per row. Raw figures:
[`docs/performance/dsp-micro-2026-11-21.json`](docs/performance/dsp-micro-2026-11-21.json).

| Build | Before | After |
|---|---:|---:|
| Trail (6.6i), 14 MiB, about 9,500 VBLs | 352.4 ms (2.84 FPS) | **333.9 ms (2.99 FPS)** |
| Diagnostic default, 4 MiB, 265 frames | 348.5 ms (2.87 FPS) | **332.4 ms (3.01 FPS)** |
| Default host with `trex_dsp_cam.lod`, 265 frames | 350.4 ms | 333.6 ms |

Trail stages after: `set_frame` 6.6, packets 203.1, clear 38.5, raster 85.4
ms. DSP profile after step 5: span setup 57.9 ms (68.2 before), area 29.8
(34.8), everything else 5.8 (11.3, where `lookup_projected_z` was booked);
the lighting range stayed at 50.4 because the inlined depth lookup moved
into it.

The final build's profile (525 frames, 334.0 ms with the profile armed):
the DSP books 334.9 ms a frame, computes for 262.8 and waits for 72.1 (SSI
transmitter 40.0, host to send 26.5, host to read 5.6). At share 172 it
streams 686 triangles as 5,528 spans and 28,635 pixels a frame. Raw counters:
[`docs/performance/dsp-pcprof-trail-after-2026-11-21.txt`](docs/performance/dsp-pcprof-trail-after-2026-11-21.txt).
Waits are 21.5% of the DSP's frame, so overlapping more of the two
processors' work cannot take the frame below about 263 ms; the 68030's own
idle time is not instrumented.

**Gates.**
- Trail: after every step the frame-sequence probe wrote a `fbseq.res`
  **byte-identical for all 320 frames** (163,840,000 bytes) to the capture
  taken before step 1.
- Default: all **512 frame hashes** match the reference (`frmhash.res`
  `0a3f2fa1...`); frame 100 is `d89958b3...3d16` and 9,049,666 pixels are
  written over 265 frames, as before.
- `trex_dsp_cam.lod`: frame 100 equal before and after.
- Not gated: the 640x400 image without the backdrop (`TREXHIRS.LOD`). It
  assembles from the same routines but was not rebuilt or captured.

**Built, measured, rejected: an unrolled background restore.**
`delta_clear_bands` copies one longword per `DBRA`; four per `DBRA` behind a
data flag measured 351.9 against 352.0 ms, and 28.2 against 28.0 ms for the
clear stage with the chunk service off. The copy is bound by the bus, not by
the loop: about 15 cycles per longword. Removed. The same runs show that the
clear stage's 38 ms is 28 ms of restore and shadow plus about 10 ms of chunk
service booked to it.

**Looked at, not built.**
- *A larger lighting cache.* Simulated on the TMD's corner normals for four
  trail samples: 128 entries hit 23-26% of corner references, 512 hit
  31-35%, and a perfect cache 44-48%, because about 2,100 of 4,000
  references are distinct normals. Not worth the X memory.
- *Fewer `DIV` iterations.* The 24 steps are now most of a division; an
  exact shorter form needs the quotient's bit length first.
- *The walker's pixel loop.* It waits 37 clocks per pixel on the SSI
  transmitter, so shortening its arithmetic only lengthens the wait.

**Not established.** No physical Falcon has run it. The share optimum is
the emulator's.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_dsp trex_m68030 trex_m68030_framehash
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  TREX/dsp/trex_dsp.lod <new dir> \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
make DOSBOX=/path/to/DOSBox trex_m68030_hires_backdrop trex_m68030_hires_backdrop_fbseq
```

### 2.8d What perfect overlap is worth, and a buffered SSI transmit: built, exact, not adopted (2026-11-21)

**Question.** 2.8c leaves the DSP waiting 72 ms of a 334 ms trail frame.
What does the frame gain if none of that waiting remained, and can the
largest part, the SSI transmitter's 40 ms, be removed?

**The ceiling, by what-if.** A scratch build of the emulator scales the
DSP's clock (`HATARI_DSP_SPEED=<percent>` in `DSP_Run`, not in the fork; the
SSI and the 68030 keep their time). A DSP that is 27% faster does in 263 ms
what the real one does in 334, which is what removing every wait at no cost
would amount to. The gated 2.8c pair, `span_stream_share` patched, one run
each, cycle-exact, emulator only:

| DSP clock | Share 172 | 196 | 220 | 256 |
|---|---:|---:|---:|---:|
| 100% | 333.9 ms | -- | -- | -- |
| 127% | 320.7 | **299.9** | 308.2 | 317.4 |
| 150% | 319.1 | -- | -- | -- |
| 200% | 317.7 | -- | -- | -- |
| 400% | 317.1 | -- | -- | 215.0 |

- Perfect overlap is worth at most **34 ms: 333.9 -> 299.9 ms, 2.99 -> 3.33
  FPS**, and only with the share moved to about 196.
- With the DSP four times as fast and everything streamed the frame is
  215.0 ms: the 68030's own floor for this scene (packets 158.3, clear
  35.2, raster 14.6, `set_frame` 6.5).
- At a fixed share a faster DSP stops helping at once (320.7 at 127%, 317.1
  at 400%): the 68030 has no idle time to give.

**Buffered transmit, as built.** The walker waits on the transmitter for
every unit while the wire takes 64 clocks a unit (7.4f: four tracks, 500,000
words a second); between triangles
the wire is idle. The experiment stores units in a ring and lets a fast
interrupt send them, so the wire keeps running through the next triangle's
setup. The 56001 leaves little room for it, and the design is shaped by
that:
- **Interrupt:** two words at the SSI transmit vectors (P:`$10` and `$12`),
  no stacking: `movep x:(r7)+,x:m_tx` and `movep x:(r7)+,x:m_crb`. Every ring
  entry is a unit and a CRB word. The CRB word behind the last unit written
  has TIE clear, so the interrupt switches itself off there; no compare, no
  saved register.
- **Writer:** `bclr #14,x:(r6)-`, `move a1,x:(r6)-`, `bset #14,x:(r6)+n6`:
  this entry stops the stream, then the entry before it no longer does. The
  third header unit and the terminator restart the interrupt directly behind
  their own write, where the unit cannot have left yet.
- **Registers:** R7/M7 belong to the interrupt during BUILD and R6/M6 to the
  writer, so the row and the span's first x moved to on-chip cells.
- **Ring:** 478 words (239 units) at X:`$3800`, the one modulo base inside
  the spare X words. A room check per span, and per 32 pixels of a longer
  one, waits when fewer than 73 words are free.
- **Program:** ends at P:`$09BA` after `lookup_projected_z` and
  `shade_clamp_sum`, both dead since 2.8c, were removed; five words are left.
- **Scope:** the 640x400 backdrop image only (`SSIRING`).

**Measured.**

| | 2.8c | Ring |
|---|---:|---:|
| Frame, share 172 | 333.9 ms | 332.9 ms |
| Frame, share 196 / 220 / 256 | -- | 333.1 / 341.4 / 352.3 |
| DSP: walker arithmetic | 65.7 ms | 88.2 |
| DSP: waiting on the SSI transmitter | 40.0 | 0.5 |
| DSP: everything else (holds the interrupt's two words) | 5.8 | 17.3 |
| DSP: waiting for the host to send | 26.5 | 31.0 |

- **Gate:** `fbseq.res` byte-identical for all 320 frames; the record
  address and the read position agree in all 526 frames.
- **Why 1 ms:** the wait is gone, but the interrupt costs 11.5 ms (8 clocks
  for each of 45,900 units), the room checks, block logic and row counter
  about 11 ms, and waiting for room in the ring about another 11 ms. The DSP
  saves 5.5 ms, and the host does not turn it into frame time.
- **Not adopted.** The source is back at 2.8c's and reassembles the gated
  image. The change is kept as
  [`docs/performance/ssi-ring-2026-11-21.patch`](docs/performance/ssi-ring-2026-11-21.patch).

**What would make it pay** (estimates): a room check per triangle in place
of one per span and a ring that rarely fills could bring the DSP's saving to
about 20-25 ms, which the what-if curve turns into roughly 10 ms of frame.
It would still need the emulator fix below and a run on a real Falcon.

**Emulator finding.** On a 56001 the SSI transmit interrupt request is TDE
itself: setting TIE while the transmit register is empty interrupts at once.
Hatari (fork `24cd93e7`) raises the request only when a word has been
transmitted, so the first unit after reset never starts and the ring build
hangs. The ring runs were made on a scratch build with
[`docs/performance/hatari-ssi-tie-2026-11-21.patch`](docs/performance/hatari-ssi-tie-2026-11-21.patch)
(six lines in `dsp_cpu.c`'s CRB write). The unpatched and the patched
emulator time the 2.8c pair identically, 333.9 ms. Not applied to the fork.

**Not established.** No physical Falcon has run an interrupt-driven
handshaked transmit; whether the frame line and TUE behave as assumed there
is open. Raw figures:
[`docs/performance/overlap-2026-11-21.json`](docs/performance/overlap-2026-11-21.json).

### 2.8e A parallel-move pass over the per-triangle code: 333.9 -> 323.4 ms and 332.4 -> 317.9 ms (2026-11-21)

2.8c shortened the per-triangle code by changing idioms. This pass leaves
the arithmetic alone and removes instructions around it: operands load in
the parallel slot of the instruction before, results are stored by the
instruction after, registers a subroutine keeps are no longer reloaded.

**What changed in `trex_dsp.asm`.**

| Step | Change | Trail frame |
|---|---|---:|
| | 2.8c, share 172 | 333.9 ms |
| 1 | `make_triangle_area`: array base hoisted to Y1, N0 steps over z, y stored by the flags `ADD`; the four deltas keep the first corner in X0/Y0 and are stored by each other's `SUB`. `make_triangle_zkey`: the three z are summed in B as they are read and `triangle_z0..z2` are no longer written (nothing read them) | 330.1 |
| 2 | Walker rows: the level's step and V's store ride on the two row-end `ADD`s, `ss_xl` and `ss_dv` on the `MPY` before them, the tint on the header's `AND`. Span setup: row counts, cross product and corner levels load and store in parallel slots | 328.8 |
| 3 | `span_div` returns through `move a0,a` and keeps X0, X1, Y0 and Y1. The three gradients hold k0 and k1 in Y0 and Y1 and take the cross in the last `MAC`'s slot; the left-chain steps stop reloading the row count | 327.8 |
| 4 | Lighting: cache constants as immediate parallel moves, `RND`'s flags used directly, one third and the saturation limit loaded once for both channels with green in B and `TGT` in place of two branches | 326.5 |
| | span-stream share 172 -> 188 (164: 334.4, 180: 323.8, 188: 323.4, 196: 326.9, 204: 330.8) | **323.4** |

The trail image ends at P:`$0951`, 110 words below the ceiling (`$098E`
after 2.8c).

**Measured**, cycle-exact Hatari with Videl contention, 16 MHz, TOS 4.02,
fork `24cd93e7`; emulator only, one run per row. Raw figures:
[`docs/performance/dsp-parallel-moves-2026-11-21.json`](docs/performance/dsp-parallel-moves-2026-11-21.json).

| Build | 2.8c | After |
|---|---:|---:|
| Trail (6.6i), 14 MiB, about 9,500 VBLs | 333.9 ms (2.99 FPS) | **323.4 ms (3.09 FPS)** |
| Diagnostic default, 4 MiB, 265 frames, share 168 | 332.4 ms (3.01 FPS) | 326.6 ms (3.06 FPS) |
| Diagnostic default, share 184 | -- | **317.9 ms (3.15 FPS)** |
| Default host with `trex_dsp_cam.lod`, share 168 | 333.6 ms | 327.7 ms |

The default build's share sweep with the new image: 168: 326.6, 176: 320.6,
184: 317.9, 192: 319.7, 200: 322.4, 208: 324.3, 224: 328.1 ms. Its default
is now 184 (168 since 2.8a). Stages at 184: `set_frame` 13.6, packets
206.1, clear 23.9, raster 74.0 ms.

**Gates.**
- Trail: after every step, and at share 188, `fbseq.res` is
  **byte-identical for all 320 frames** to the capture taken before 2.8c.
- Default: all **512 frame hashes** match the reference (`frmhash.res`
  `0a3f2fa1...`) at share 168 and at 184; frame 100 is `d89958b3...3d16`
  and 9,049,666 pixels are written over 265 frames at every share swept.
- `trex_dsp_cam.lod`: frame 100 and the pixel count as before.
- Not gated: the 640x400 image without the backdrop (`TREXHIRS.LOD`), not
  rebuilt; its share stays 176.

**Left.** The vertex sort at the top of `make_triangle_span` still copies
six words and swaps in memory, `span_uv_fetch` and `shade_quantize_level`
are still called, and the normal unpack is untouched. Unpriced.

**Not established.** No physical Falcon has run it. The share optima are
the emulator's.

### 2.8f The split re-balanced on the Falcon bus model: every qualified triangle to the DSP (2026-11-23)

**Question.** The Hatari fork gained a Falcon bus model fitted to
F030Arcade's `f030probe` on a real Falcon030 (fork commits `89b455f8` and
`f5d5ba11`, 2026-11-23):

- ST-RAM extras in eighths of a clock: word read +6/8, long read +5/8, word
  write +3/8, each half of a long write +11/8.
- Per-device I/O costs.
- COMBEL's Videl refill at 25 cycles per 17 longwords (19 before).
- Videl VDB/VDE counting half lines in interlaced modes. Before this fix
  (per the fork commit) every TOS 640x400 RGB mode failed the 40 Hz check,
  and **Videl contention was silently off in 640x400 RGB runs** whatever
  the `--videl-contention` flag. That covers this document's 640x400
  figures taken before `89b455f8`.

All of these make the 68030's ST-RAM work dearer and leave the DSP's alone.
Where does the DSP/68030 split belong now?

**What changed.** Data only; no code path, protocol field or DSP word:

- `SPAN_STREAM_SHARE` is **256 for every build** (184 default, 176 640x400,
  188 trail before). Every qualified triangle is marked for the DSP's span
  stream. Records remain only for what the stream cannot take
  (untextured and non-opaque triangles), and for size returns where a
  model sets a limit.
- The Battlefront TIE and X-wing drop their size limit (7.4k):
  `blender/swbf/tie/model/stream.mk` and `blender/swbf2/xwing/model/stream.mk`,
  which are local and git-ignored, set share 256 and no limit. The
  snowspeeder keeps limit 1536.
- A rebuilt default is byte-identical to the measured arm. Each arm was the
  staged executable with `span_stream_share` patched by
  `tools/patch_data_flag.py`, and the size limit patched in the `.lod` by
  `tools/lod_word.py`. This was checked with `cmp` for `trex_m68030.tos`,
  `trex_framehash.tos`, `trex_hires.tos`, `trex_hires_bg.tos` and
  `trex_hires_bg_fbseq.tos`.

**Measured.** Cycle-exact Hatari with Videl contention, 16 MHz, TOS 4.02,
corrected DSP clock, one run per point; emulator only. Two binaries, never
mixed in one row:

- **`b2d65b04…`** is the fork's `build-ucrt64` of 2026-11-23 14:38, which
  reports the f030probe bus model at start-up.
- **`5c5b56fb…`** is 2.7b's manual 68030 timing with the 2-clock ST-RAM
  long-write wait (fork `1fd48884`), without the bus model.

Default pair 4 MiB, 265 frames; 640x400 builds 14 MiB, 160 frames for the
trail scenes and 265 for `TREXHIRS.LOD`. Raw figures with input hashes:
[`docs/performance/sched-2026-11-23.json`](docs/performance/sched-2026-11-23.json).

| Share of 256 | Default `5c5b56fb` | Default `b2d65b04` | Trail `5c5b56fb` | Trail `b2d65b04` | 640x400 `b2d65b04` |
|---:|---:|---:|---:|---:|---:|
| 176 | -- | 442.7 | -- | -- | 1043.0 |
| 184 | 412.1 | 426.9 | -- | -- | -- |
| 188 | -- | -- | 404.2 | 512.3 | -- |
| 192 | -- | 412.0 | -- | -- | -- |
| 200 | -- | 398.8 | -- | -- | -- |
| 204 | -- | -- | -- | 478.2 | -- |
| 208 | -- | -- | -- | -- | 951.3 |
| 216 | 364.9 | 376.2 | -- | -- | -- |
| 220 | -- | -- | 362.7 | 444.6 | -- |
| 224 | -- | -- | -- | -- | 905.5 |
| 232 | 351.4 | 359.8 | -- | -- | -- |
| 236 | -- | -- | **357.1** | 414.4 | -- |
| 240 | -- | -- | -- | -- | 859.9 |
| 256 | **350.7** | **354.3** | 358.8 | **391.8** | **816.9** |

"Default" is the diagnostic `trex_m68030.tos`. "Trail" is the T-Rex trail
of 6.6i (`trex_hires_bg.tos`, no size limit). "640x400" is the build
without backdrop (`trex_hires.tos`, no size limit).

At the new defaults, on `b2d65b04…`:

| Build | Old share | ms/frame | Share 256 | ms/frame | Change |
|---|---:|---:|---:|---:|---:|
| Diagnostic default | 184 | 426.9 (2.34 FPS) | 256 | **354.3 (2.82 FPS)** | **-17.0%, +20.5% FPS** |
| Frame-hash build, 512 frames | 184 | 418.3 | 256 | 324.3 | -22.5% |
| T-Rex trail | 188 | 512.3 (1.95 FPS) | 256 | **391.8 (2.55 FPS)** | **-23.5%, +30.8% FPS** |
| 640x400, no backdrop | 176 | 1043.0 (0.96 FPS) | 256 | **816.9 (1.22 FPS)** | **-21.7%, +27.7% FPS** |

The vehicles' size limits at share 256, on `b2d65b04…`. The picture is
identical at every limit (frame 100 of each scene):

| Scene | Limit 1024 | 1536 | 2048 | 3072 | 4096 | None |
|---|---:|---:|---:|---:|---:|---:|
| Battlefront snowspeeder | 271.7 | **267.6** | 268.3 | 268.2 | -- | 272.1 |
| Battlefront TIE | -- | 730.5 | 725.2 | 722.1 | -- | **709.2** |
| Battlefront X-wing | -- | -- | 379.5 | 375.2 | 373.6 | **369.5** |
| T-Rex trail | 396.5 | -- | 392.2 | -- | 391.8 | **391.8** |
| 640x400, no backdrop | -- | -- | 870.7 | -- | -- | **816.9** |

Stages at share 256 on `b2d65b04…` (68030 timers; the 68030 draws on
arrival inside the packet stage, so "raster" is only the tail after the last
chunk):

| Build | `set_frame` | Packet | Clear | Raster |
|---|---:|---:|---:|---:|
| Diagnostic default | 20.8 | 276.9 | 24.5 | 31.5 |
| T-Rex trail | 12.5 | 261.0 | 51.1 | 66.2 |
| 640x400, no backdrop | 23.4 | 551.4 | 41.5 | 200.0 |

**Attribution.**

- **The old shares were already stale on `5c5b56fb…`.** 2.7b's manual
  timing charges the 68030 its internal clocks and leaves the DSP alone. On
  that binary the default build gains 61.4 ms from share 256 (412.1 ->
  350.7), and the trail gains 47.1 ms from share 236 (404.2 -> 357.1). The
  splits of 2.8a and 2.8e were located on the bare core and never re-swept
  after 2.7b.
- **The bus model pushes the optimum to the end of the range.** On
  `b2d65b04…` the trail's optimum moves from 236 to 256, and the size limits
  that paid on `5c5b56fb…` (7.4k) now cost 1.5-2.3%. The 68030 has become
  dearer per pixel than the DSP's walker plus the wire.
- **The bus model costs the trail 108 ms at the old share and 33 ms at the
  new one** (404.2 -> 512.3 at 188, 358.8 -> 391.8 at 256). At share 188
  the raster stage rises 152.2 -> 235.9 ms and the clear 45.7 -> 63.5 ms,
  while the packet stage moves 194.5 -> 200.2. That is the 68030 drawing
  and restoring the backdrop under Videl contention, which 640x400 RGB
  runs had never been charged before.

**The DSP's side** (2.8's PC-range profile, trail on `b2d65b04…`, 160
frames, listing of the measured image):

| DSP time per frame | Share 188 | Share 256 |
|---|---:|---:|
| Host port: waiting for the host to send | 195.7 ms | 48.0 ms |
| -- of which `PREPASS`, the frame start | 149.7 ms | 8.2 ms |
| -- of which `BUILD_TRIANGLES`, the next chunk's list | 8.8 ms | 19.8 ms (0.56 ms x 35.1) |
| -- of which `GET_TRIANGLES` | 25.1 ms | 8.1 ms |
| Stream walker, waiting on the SSI transmitter | 52.4 ms | 67.8 ms |
| Stream walker, arithmetic | 66.8 ms | 91.1 ms |
| Booked | 513.8 ms | 392.6 ms |

At the old share the DSP spent 150 ms of every trail frame waiting for the
68030 to start the next one. At 256 the frame-start wait is gone. What
remains is the wire (68 ms; the trail now streams about 64,000 units, or
125 KB, a frame) and the hand-over (28 ms at `BUILD_TRIANGLES` and
`GET_TRIANGLES`).

**Gates.**

- Default: all **512 frame hashes** of the frame-hash build match the
  reference (`frmhash.res` `0a3f2fa1...`) at share 184 and at 256. Frame 100
  is `d89958b3...3d16` at every share swept, on both binaries.
- T-Rex trail: the frame-sequence probe writes a `fbseq.res`
  **byte-identical for all 160 frames** (81,920,000 bytes) at share 188 and
  at 256. Frame 100 is `0dc7213b...` at every point, on both binaries.
- TIE (limit 2048 against none) and X-wing (3072 against none): `fbseq.res`
  byte-identical for all 160 frames. Snowspeeder, all limits: frame 100
  equal.
- 640x400 without backdrop: frame 100 is `f8781fbf...630e` at every point.
  Its frame-sequence probe was not run.

**What it says.**

- The balance point follows the emulator, and the emulator moved twice in
  two days. A split located on one Hatari binary is not an optimization on
  the next. Re-sweep `span_stream_share` (and the 640x400 size limit) after
  every change to the fork's 68030, bus or Videl model, and label each
  figure with the binary's hash.
- With share 256 at the end of its range, the share no longer balances the
  two processors. Further gains have to come from removing work on one side:
  - the hand-over's 28 ms of DSP idle (2.8a's "left of the hand-over",
    still unbuilt);
  - the wire's 68 ms (2.8d's buffered transmit, not adopted);
  - on the 68030, the trail's 51 ms clear and backdrop restore. That restore
    is bus-bound (2.8c) and now also pays Videl contention.

**Not established.**

- No physical Falcon has run either split. The bus model brings the
  emulator closer to the hardware, but a real Falcon may still balance
  below 256.
- Not re-measured: the MMU-ledger profile, the release timing copy of
  `TREX.TOS` (it takes the same share), and the vehicles' old 7.4k tables
  on the new binary beyond the points above.
- The frame-hash build's larger gain (-22.5%) over 512 frames, against
  -17.0% over 265, is a different stretch of the choreography with the
  hash pass included. It is not a second measurement of the same thing.

**Reproduction.**

```sh
make trex_m68030 trex_m68030_framehash trex_m68030_hires trex_m68030_hires_backdrop
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos TREX/dsp/trex_dsp.lod <new dir> \
  --cpu-core cycle-exact --videl-contention on --frames 265 \
  --hatari <fork build-ucrt64 hatari> --tos <tos402.img>
python3 tools/measure_frames.py TREX/m68030/trex_hires_bg.tos TREX/m68030/TREXBGND.LOD <new dir> \
  --dsp-name TREXBGND.LOD --cpu-core cycle-exact --videl-contention on \
  --memsize 14 --frames 160 --hatari <...> --tos <...>
```

For a sweep arm, patch `span_stream_share` into a copy with
`tools/patch_data_flag.py <tos> <listing> span_stream_share <n>`. Check
`run.json`'s `inputs.hatari.sha256` before comparing two figures.

### 2.8g Live 640x400 T-Rex trail, packed spans and survivor setup (2026-12-12)

The current 6.6m walk keeps the full 2,724 triangles, live pose, projection,
face classification, lighting, painter order, textures, shadows and gestures.
There are no stored screen-space poses or rendered spans. Only the diagnostic
builds below capture output.

**Matched measurements.** Hatari UCRT64 `07e3c713…`, Falcon 16 MHz, DSP
emulated, TOS 4.02, RGB, 14 MiB, cycle-exact with data cache and Videl
contention. Same scene and first 160 unpaced samples, share 256, size limit
off, DSP band marking. The old 6.6m figure of 448.1 ms came from another
emulator build. No physical Falcon was timed.

| Build | Gestures | ms/frame | FPS | Stream bytes over 160 frames |
|---|---|---:|---:|---:|
| Before, 6.6m source in the working tree | Off | 483.72 / 483.56 | 2.07 | 25,350,950 |
| First DSP setup changes alone, original host | Off | 480.91 | 2.08 | 25,350,950 |
| New pair | Off | 458.88 / 458.88 | 2.18 | 22,427,286 |
| Before | Fixed seed | 487.28 | 2.05 | 25,257,656 |
| New pair | Fixed seed | 462.31 | 2.16 | 22,324,886 |

About **5.4% more FPS** for both comparisons. These are end-to-end A/Bs.
The host's text layout changes, so no individual instruction is assigned
the total gain. The diagnostic run writes 8,252,066 pixels with gestures
off in both arms. The first DSP-only change shortened the packet stage
from 249.5 to 234.6 ms while the CPU tail rose from 136.7 to 148.4 ms.
Removing DSP work alone exposed CPU time. The combined build's
[PC profile](docs/performance/dsp-pcprof-trail-packed-2026-12-12.txt)
books 460.0 ms per frame, including 114.9 ms of walker arithmetic, 56.8 ms
of setup, 84.3 ms of SSI wait and 80.8 ms waiting for the host to send.
These waits overlap CPU work. Even the approximately 293 ms of remaining
DSP time after subtracting all port polling exceeds the 242 ms budget
for double the original throughput. The profile includes the timer boundary
and command dispatch and is separate from the timed runs.

**DSP.** `FASTBUILD` applies to the 640x400 no-fog span image outside the
phase ladder. FINISH still tests flags, winding and bounds and marks the
bands. Command 10 still computes the original OT keys. BUILD has no kill
sweep in this configuration and now loads the three projected XY pairs
directly into the stable span sort, with R5/R6 as index and destination
cursors. The sorted cross is still needed. The walker shades once per row
from the left chain. Only records, including the $FFFE size escape, compute
the record Z sum and horizontal level gradient. The streamed path calls
`count_triangle` to preserve the status count. Last P address $0957,
104 words left through $09BF. No new DSP data allocation. Default,
non-backdrop HIRES and LORES DSP binaries rebuilt byte-identically.

**Protocol.** New 640x400 backdrop DSPs offer packed spans with $800001
at the end of command 10. Old hosts already stop on bit 23. The T-Rex
trail host requests the format only with capability bit 0, share 256 and
band mode 0 or 2 (every backdrop build since 2.8h). The direct-texel probe,
fractional shares, host band marking and the $800000 reply keep the old
three-unit format.
In BUILD, bits 0–11 remain the original ID, bit 12 selects streaming and
bit 13 requests packing for that streamed triangle. All other list words,
record fields and host acknowledgements are unchanged.

- Position is the 18-bit pixel index `p = 640*y + x`, bank is
  `tint*16 + level`. A 1–128 pixel row sends two 16-bit words,
  `(bank<<9) | ((length-1)<<2) | (p>>16)` and `p & $ffff`.
  Longer rows prefix `$8000 | (length-1)` and zero the seven length bits
  in the following header. $FFFF still ends the triangle and $FFFE still
  stands alone for a returned record. Each pixel still costs one V:U word.
- R3 points to the current list word. R6 is scratch after X is folded
  into the position, Y:tri_dx01 holds the SSI-aligned low word, and
  B, Y0, Y1 and R0 survive the header. The host reads only one word before
  testing for termination. The DMA window, hand-off at chunk acknowledgement
  and framebuffer page ownership stay as in 7.4g and 6.6b.
- The host overlays word heads and links on the OT and node buffers for
  key sorting. Links are the global ID plus one, with zero empty. Each ID
  occurs at most once. Reverse submission order within a bucket is unchanged.
  The packed loop sits inside `stream_draw_packet`. All three callers pass
  the draw position in D0. The host adds one word of BSS for the negotiated
  flag. Viewing text/data/BSS are 17,170 / 2,088,174 / 4,861,036 bytes.

**Validation.** [Input hashes, timers and counters](docs/performance/trail-packed-2026-12-12.json)
include both host/DSP cross-pairings. Every 160-frame fixed-seed FBSEQ
capture matched all 81,920,000 reference bytes, including both pages after
wrap. This covers full restore, DSP and host bands, share 176, size limit
512 (5,783 record escapes), and a scratch DSP forcing the long form above
eight pixels to exercise the otherwise unused extension. No DMA end
mismatch or arm failure. Frame 100's 7,888 streamed spans matched in
position, length, bank and all texel offsets with gestures off.

**Occlusion, offline replay only.** An untimed trace of the same 160
gesture-free samples records the submission marks and DMA bytes. Walking
its opaque spans backwards, 2,103,455 of 8,117,837 writes (25.91%) are
covered by a later streamed opaque pixel. Resetting coverage at every
32-entry BUILD boundary leaves only 92,248 (1.14%) and 22,332 whole spans
of 1,461,832. Record positions count toward the boundary but contribute
no coverage. A per-chunk mask has little opportunity. A full-screen bit
mask alone takes at least 10,667 DSP words, before dealing with records,
blending and reversing the far-to-near stream. No visibility pass was
enabled. No FPS is inferred from this count.

**Repeat.** Use the 2.8f trail command with the emulator hash above.
Build `trex_m68030_hires_backdrop`, `trex_m68030_hires_backdrop_run` and
`trex_m68030_hires_backdrop_fbseq` with the T-Rex model. For gestures use
`tools/patch_data_flag.py` on a copy with its own listing and
`gesture_enabled 2 0`. Use the unpaced diagnostic for timing and FBSEQ
for byte comparisons. The viewing build still follows the 250 ms clock.
Both viewing pairs booted and animated through a 1,450-VBL Hatari capture
with frame skipping disabled. The timer seed and skipped samples make
these playback checks unsuitable for the picture or timing comparison.
For the trace, add `-DTREX_SPAN_TRACE` to the FBSEQ assembly with gestures
off. This replaces fbseq.res with spanseq.res (two big-endian longs for
list count and stream byte count, then one mark byte per entry, then the
stream). Use `--packed` with both `env` and `report` in tools/dsp_pcprof.py
to select the active three header waits within Hatari's 24-range limit.

```sh
python3 tools/trail_spans.py check new/spanstrm.res old/spanstrm.res
python3 tools/trail_spans.py coverage trace/spanseq.res
python3 tools/model_row_reuse.py --packed new/spanstrm.res
```

### 2.8h Packed spans for every backdrop model and size (2026-12-23)

2.8g's packed spans and shorter survivor setup now serve all backdrop builds:
any model, 640x400 and 256x224. `TREX_PACKED_SPANS` no longer asks for the T-Rex
or for 640x400, and `FASTBUILD` no longer excludes LORES. The position is
`p = SCREEN_WIDTH*y + x`; the format is otherwise 2.8g's, and so are the
conditions at run time (capability bit 0, share 256, band mode 0 or 2).

| Whiteout, Hatari `862b3eb6…`, unpaced | Before | Packed | Packed, legs matched |
|---|---:|---:|---:|
| One walker, 256x224 | 172.1 | 165.2 | **165.1 ms / 6.06 FPS** |
| Two walkers, 256x224 | 241.8 | 231.9 | **231.8 ms / 4.31 FPS** |
| One walker, 640x400 | 345.7 | 322.5 | **322.0 ms / 3.11 FPS** |
| Two walkers, 640x400 | 478.8 | 449.6 | **447.7 ms / 2.23 FPS** |

Cycle-exact with Videl contention, 14 MiB, emulator only. The last column is
the revised model of 6.6m, so only the first two are an A/B.

**Validation.** Frame sequences before and after the format change are
byte-identical in all four scenes. The T-Rex trail's host and DSP are
byte-identical to 2.8g's (`48df9524…`, `58592eae…`) and its frame 100 still hashes
to `c4d79aba…` with fixed-seed gestures. The default DSP image is
byte-identical too. Last P address `$0957` of `$09BF`.

**Build.** A model directory's `trail/*.tim` pages are now prerequisites of the
backdrop builds; editing one used to leave the old texture in the executable.

## 3. Rasterizer cost model

**This model describes the retired bounding-box edge-function rasterizer.**
The shipping rasterizer is the DDA span walker of section 3.4; the tables
below are kept because they explain why the span conversion was worth 807 ms,
and their sub-operation shares are the reference for what the DSP setup
record still has to replace. All percentages predate the DSP culling and
describe a rasterizer that saw all 2,724 triangles.

| Rasterizer area | Estimated share of rasterizer | Equivalent share of full frame |
|---|---:|---:|
| Ordering Table walk and packet dispatch | ~1% | ~0.9% |
| Triangle pre-test and rejection | ~10% | ~8.6% |
| Setup of surviving triangles | ~30% | ~25.7% |
| Scanline and pixel loops | ~59% | ~50.6% |
| **Total** | **100%** | **85.7%** |

### 3.1 Triangle pre-test: approximately 10% of the rasterizer

This path runs for every submitted triangle:

| Sub-operation | Estimated share of rasterizer |
|---|---:|
| Load screen coordinates and form deltas | ~3% |
| Signed area calculation | ~3% |
| Bounding-box construction | ~3% |
| Framebuffer clipping and early return | ~1% |

The active DSP path now provides a survivor-count proxy at packet-build time:
frame 263 of the current run links 1,078 of 2,724 input triangles, so 1,646 were
rejected by the DSP's combined zero-area, near-plane, bounding-box and
backface predicates. The share varies strongly with choreography. These are
triangle-count ratios, not timing ratios.

The bounding-box and clipping rows of this sub-table are retired: since the
survivors-only protocol of section 4.1a the DSP returns the clipped box with
each survivor and `rasterize_packet` loads the complete setup record. The
normal path no longer recomputes area, box or gradients on the host; only the
diagnostic fallback/reference arithmetic does. These model percentages predate
DSP culling entirely and describe a rasterizer that saw all 2,724 triangles.

### 3.2 Setup of surviving triangles: approximately 30%

This path is only reached after the early area and bounding-box tests pass:

| Sub-operation | Estimated share of rasterizer |
|---|---:|
| Primitive type, transparency, shade bank, and texture-page selection | ~4% |
| Fetch the three camera-space Z values | ~3% |
| Edge deltas and edge increments | ~4% |
| Evaluate edge functions and normalize winding | ~6% |
| UV/Z gradient setup and starting values | ~13% |

The last item was expensive because the retired host setup performed nine
longword
divisions per visible triangle:

- three horizontal gradients: `du/dx`, `dv/dx`, `dz/dx`,
- three vertical gradients: `du/dy`, `dv/dy`, `dz/dy`,
- three row-start values: `u`, `v`, `z`.

This was the strongest candidate for DSP offload and is now complete. The DSP
generates the validated span record; the M68030 performs none of these
divisions in the active path. Section 4.1c records the measured switch-over.

### 3.3 Scanline and pixel loops: approximately 59%

| Sub-operation | Estimated share of rasterizer |
|---|---:|
| Row initialization and row stepping | ~5% |
| Edge coverage tests and edge increments | ~20% |
| Software Z-buffer address, read, compare, and write | ~14% |
| Affine UV calculation and indexed TIM/CLUT lookup | ~10% |
| Indexed CLUT lookup and flags | ~10% |
| PS1 RGB555 to Falcon RGB555X conversion (removed from hot path) | ~6% |
| Transparency and semitransparency handling | ~4% |
| Flat shading | 0% - the CLUT bank is chosen once per triangle |

This is the largest numerical block, but it is a poor fit for the current
DSP because the DSP does not directly own the Falcon framebuffer or the
M68030's normal ST-RAM address space in the current design. Sending individual
pixels or spans through the host port would usually cost more than the
computation saved.

### 3.4 The shipping span rasterizer

The shipping path renders PS1-style DDA scanline spans. The DSP's
`make_triangle_span` produces the setup:

1. sort the three vertices by screen Y (the UV packet offsets travel with
   their vertices),
2. one cross product of the sorted triangle — twice the signed area, the
   degenerate guard, and the middle vertex's side in a single value,
3. X along each edge steps in 12.12 fixed point per row; U/V step in Q8.8
   along the LEFT chain only; du/dx and dv/dx come from the same barycentric
   expression the old rasterizer used, now over the sorted vertices, which
   makes it winding-agnostic — backfacing fallback triangles need no
   normalization step,
4. per row, the span is [ceil(xl), ceil(xr)-1]: right/bottom-exclusive like
   the PS1 GPU, so adjacent triangles never double-draw a shared edge,
5. pack the result into the fourteen-word wire record.

The M68030 unpacks that record into the semantic fields once, links it through
the Ordering Table, then `rasterize_packet` only selects one of three span-loop
variants (opaque textured, flat, semitransparent) and walks the two halves. U/V
stay in data registers, the framebuffer pointer walks in an address register,
and there is no per-pixel coverage or depth test.

The long edge spans both trapezoid halves and is never restarted, so its DDA
rounding stays that of a single slope division; the short chain restarts
exactly at the middle vertex. Screen clipping is per-row in X (with a UV
catch-up multiply only when a span actually crosses the left edge) and
row-count based in Y.

Divisions per textured triangle at introduction: 5 with the middle vertex on
the right, 7 on the left, plus the 2 span-gradient divisions.  Measured
effect of the conversion: 1,147.3 to 340.4 ms rasterizer time at
near-identical coverage.  Since the record switch-over (section 4.1c) every
one of those divisions — and the sort and gradients with them — runs on the
DSP instead. The historical 269.6 ms record-driven figure was measured at the
old fixed view; the current choreography prefix measures 531.7 ms because its
close-ups cover many more pixels, not because setup moved back to the CPU.

### 3.5 Measured decomposition of the shipping rasterizer

The table at the top of this section is an estimate for a rasterizer that no
longer exists. The shipping one can be split by measurement instead, without
touching a line of source: three binaries that differ from the shipped one in
one to eight bytes, so the code layout — which section 2.1 shows moves the
result by up to 20 ms on its own — is bit-for-bit identical.

- **No pixel loop.** `bmi .span_row_advance` becomes `bra`, so every row is
  treated as empty. All triangle setup and row walking still runs.
- **No row walking.** The four `bsr span_walk_half` calls become NOPs of the
  same length. Only the per-packet work is left.

Over the same 0-263 prefix as section 2:

| Build | Rasterizer | Frame |
|---|---:|---:|
| Full | 633.2 ms | 820.2 ms |
| No pixel loop | 260.4 ms | 447.3 ms |
| No row walking | 61.6 ms | 248.7 ms |

| Component | Time | Of the rasterizer | Of the frame |
|---|---:|---:|---:|
| Pixel loop | **372.8 ms** | 59% | 45% |
| Row/span walk | **198.8 ms** | 31% | 24% |
| Per-packet setup | **61.6 ms** | 10% | 8% |

The 59% pixel share reproduces the old model's estimate for the retired
rasterizer exactly, which is a useful check on both. `DSP readback + packet
build` sits outside the rasterizer at 114.5 ms and is unaffected by either
patch, as expected: it scales with survivors, not with coverage.

This is the split any geometry-side optimization has to be judged against.
Nothing that reduces triangle count can touch the 372.8 ms pixel loop, which
is the single largest item in the frame.

This decomposition predates the section 3.6 series and the jaw-animation
epoch; its absolute numbers describe the retired loop bodies.  A fresh
equal-layout split of the current **full 2,724-triangle renderer**, including
the opaque path in section 3.8, has now been taken over frames 0--263:

| Full-mesh patch build | Rasterizer | Frame |
|---|---:|---:|
| Normal | 544.3 ms | 763.7 ms |
| `TREX_PROFILE_NO_PIXELS` | 399.2 ms | 618.7 ms |
| `TREX_PROFILE_NO_ROWS` | 95.3 ms | 314.9 ms |

The resulting split was **145.1 ms pixel loop (26.7%)**, **303.9 ms
row/span walk (55.8%)**, and **95.3 ms per-packet setup (17.5%)**.  The two
compile-time patches preserve the replaced instruction lengths, and the
unmodified profile build is byte-identical to the measured normal binary.
These are Hatari patch measurements, not physical-Falcon timings; in
particular, section 2.4a still forbids interpreting the split as a CPU cycle
profile.

Section 3.9's instruction-cache series then changed the shape of that split
completely.  Re-taken the same way on the same full mesh and the same prefix:

| Full-mesh patch build | Rasterizer | Frame |
|---|---:|---:|
| Normal | 272.0 ms | 488.8 ms |
| `TREX_PROFILE_NO_PIXELS` | 203.8 ms | 420.4 ms |
| `TREX_PROFILE_NO_ROWS` | 91.2 ms | 308.0 ms |

| Component | Before 3.9 | After 3.9 | Delta |
|---|---:|---:|---:|
| Pixel loops | 145.1 ms | **68.2 ms** | -76.9 ms |
| Row/span walk | 303.9 ms | **112.6 ms** | **-191.3 ms** |
| Per-packet setup | 95.3 ms | **91.2 ms** | -4.1 ms |

**Every split in this section is a stock-clock measurement**, taken before
2.4g established that stock Hatari ran the DSP at twice its real rate.  The
*frame* columns above are therefore all too low.  The rasterizer terms are
not: the DSP clock is not a term in the CPU rasterizer, and the corrected
re-measurement in 8.2 reproduces the post-3.9b/3.9c rasterizer split to
0.3 ms.  **Section 8.2 carries the current split** -- 68.5 ms per-packet
setup, 112.7 ms row/span walk, 62.5 ms pixel loops, in a 526.6 ms frame --
and is the one to quote.  The deltas above remain valid as deltas, since both
of their columns share the same clock.

The row walk was the target and gave up two thirds of itself.  The pixel loops
were never touched -- not one instruction of `.span_tex_opaque_loop` changed --
and still more than halved, because they share cache lines with the row body
that used to evict them.  That is the clearest single piece of evidence that
the term being removed is instruction fetch and not arithmetic.  Per-packet
setup ended up slightly cheaper than it started even though `rasterize_packet`
absorbed the work the row loop gave up: step 5 took the three classification
flags out of memory, which paid for the entry resolver and a little over.

### 3.6 Pixel-loop and row-walk micro-optimization -- measured

Three commits, each gated on an exactly equal 102-frame prefix with the
frame-100 close-up `fb.res` byte-identical and the pixel-write counter equal
to the last pixel, then measured together over the 0-263 prefix (the series
table in section 2).  The gate prefix is dominated by the cheap distant
shots, so its absolute deltas understate the full-sequence effect: the three
steps sum to -57.3 ms on the gate prefix and to -140.5 ms over 0-263.

| Build | Rasterizer, 102-frame gate prefix | Delta |
|---|---:|---:|
| Series base (jaw-animation epoch) | 386.8 ms | |
| Span-accumulated pixel counter | 379.4 ms | -7.4 ms |
| Word-mask texel addressing | 369.3 ms | -10.1 ms |
| One-muls prestep, register DDA state | 329.5 ms | **-39.8 ms** |

What each step is:

- **The statistics counter left the pixel loops.**  `raster_pixel_count` was
  an `addq.l` read-modify-write on an absolute address per written pixel --
  measurement infrastructure billed inside the hottest loop, and in the flat
  span loop the most expensive instruction there was.  Each span now
  pre-counts its full length into D7 right after the length is known and only
  transparent texels subtract one; the sum reaches memory once per trapezoid
  half.  The reported value is exactly the one the per-pixel counter
  produced, which the unchanged 20,407,685-pixel total certifies.
- **The texel offset is two word operations.**  Both Q8.8 integer parts are
  bits 8-15 of their register, so `(v AND $ff00) OR (u >> 8)` replaces the
  eight-instruction shift/mask chain bit-for-bit, and 68030 scaled indexed
  addressing (`(0,a5,d1.l)` texel fetch, `(0,a6,d2.l*4)` CLUT fetch, both
  brief-format) absorbs the two pointer builds and the CLUT's `lsl #2`.
  A3 left the pixel loop entirely; 21 instructions per written texel became
  16, at bit-identical addresses for all inputs.
- **The prestep runs on one `muls.l` per channel.**  The retired 64-bit
  sequence existed because fraction times gradient overflows 32 bits for
  sliver triangles -- but sampling only ever reads bits 8-15 of the Q8.8
  sum, everything downstream of the sum is an addition, so congruence mod
  2^16 is all that must survive, and the carry bits a single 32-bit product
  discards are multiples of 2^20.  One multiply and two shifts per channel
  per row replace the muls/swap/mask sequence; the byte-identical frame-100
  dump gates the argument.
- **The left chain X and the framebuffer row walk in registers** (A3/A2) for
  the duration of a trapezoid half instead of paying one memory
  read-modify-write per row each, and `raster_y_current` -- never read inside
  the row loop -- advances once at the end by the walked row count.
  `rasterize_packet` saves A2 alongside the OT walker's A3/D7.

Rejected and open items from the old candidate list: packing U and V into
one register for a combined per-pixel add changes the wrap behaviour the
per-register masks provide and is not bit-exact, so the byte-identity gate
rules it out.  The right chain X and the UV chain stay in memory for want of
spare registers -- freeing more would spill the texture/CLUT state in A5/A6
that the loops need every pixel.  A per-row ceil incrementalization remains
open; the fresh full-mesh patch decomposition is recorded in section 3.5.

### 3.7 Remaining CPU multiply/divide work and the DSP boundary

An instruction inventory of the active textured span path leaves **no divide
at all** on the M68030.  The triangle divisions, slopes and gradients are
already part of the DSP's span-setup record.  The apparent CPU DIV/MUL block
in `compute_span_reference` is the optional validator/fallback, not the normal
renderer; the OCCL divisions are measurement instrumentation.  Three `DIVU.W`
operations divide static O3D vertex offsets by three once while the resident
triangle stream is built; the CLUT `MULU.W` operations run only during upload.
The `MULU.W` operations in `dsp_set_frame` index the yaw/gait input tables once
per frame and are animation transport work, not raster work.  In the active
raster path the remaining operations are:

- two `MULS.L` operations on a row whose left edge is not already integral,
  used to move U and V from the DDA edge to `ceil(xl)`;
- four `MULS.L` operations plus one stride multiply when an upper half starts
  above the screen, and two more for a span crossing the left screen edge --
  cold clipping paths that the current camera does not enter; and
- one `sy0 * 512` per packet.  This last multiplication is now a same-size
  `lsl.l #8` / `add.l` pair.  It is cheaper to derive locally than to widen the
  DSP record and, because both encodings occupy four bytes, changes no later
  code address.

The full-mesh 274-frame OCCL corpus measures **1,018.96 packets and 12,439.35
walked rows per frame** (18,181 rows at the observed maximum); the LOD corpus
has 8,568.18 rows/frame.  The MC68030 manual lists 44 clocks as the maximum
register-form `MULS.L` time, so the full-mesh hot pair is bounded by 88 clocks,
or **68.4 ms/frame at 16 MHz** if every row takes the branch and every multiply
takes the maximum.  This is a theoretical hardware upper bound, not a
measurement: the timing is data-dependent, integral left edges skip the pair,
and Hatari's active MMU core charges these long multiplies zero (section 2.4a).

The direct DSP alternative loses on the **measured current host-port paths**.
Returning the two 16-bit U/V starts for every full-mesh row needs 24,879
additional 24-bit words per frame in the simple representation, **57.2 ms** at
the Hatari-derived 2.3 us/word calibration before DSP work, host unpacking and
more XBIOS calls.  Even ideal dense packing is 32 bits per row, 16,586 DSP
words and 38.1 ms before unpacking.  The simple wire path at that calibration spends
about 74 stock-CPU clocks per row against at most 88 clocks for the two
multiplies, leaving only 14 clocks for all DSP and host overhead.  It also does
not fit the chunk scratch: `chunk_uvs` plus the current 18-word output is 640 X
words, leaving 104 of the 744-word overlay; a representative full 32-survivor
chunk would need roughly 965 more simple words (about 643 even densely packed).
Smaller chunks would add still more host calls.

That 2.3 us/word figure is **not a lower bound on host-port PIO**. Static
inspection of the published Cho Ren Sha 68k Falcon build finds a third mode
(section 7.3a): one application-level rendezvous at the block boundary followed
by direct reads from `$FFFFA204/$FFFFA206`, with no RXDF test per word. Removing
the status-register read and conditional branch is unambiguously less CPU work
on a stock 16 MHz M68030, but neither its words/second nor its benefit here has
been measured on hardware. Cho Ren Sha also interleaves useful RLE copy work
between port reads; a dense U/V receiver could outrun the producer where that
loop does not. A fixed-count, block-gated blind receiver therefore reopens the
host-port experiment, but does not yet reverse the measured cost result.

An additive per-half protocol is possible in principle: the DSP could return
initial prestep state and carry/step constants instead of every row.  Exact
agreement is the constraint, not the DSP multiply -- the CPU result depends on
bits 12..27 of a 32-bit-wrapped product, so the recurrence needs at least a
28-bit state or an equivalent split representation rather than one native
24-bit DSP word.  The first layout sketch needs roughly 10--14 extra words per
survivor for the long, upper and lower left chains.  That would reduce
`MAX_CHUNK` from 32 to roughly 24--21, add about 13.8--19.3 ms/frame of wire
traffic at 600 survivors, and require a new bit-exact protocol validator.  It
has therefore not been built: the current emulator cannot measure the CPU
cycles it removes, and only a physical Falcon timing (or a future SSI/DMA
transport) could demonstrate a net win.

**Conclusion for the current host port:** the per-word-polled and XBIOS paths
do not support a profitable direct MUL/DIV offload. The Cho Ren Sha-style
block-gated blind path is now an explicit unresolved candidate, not a claimed
loss; it still occupies the M68030 for every word and needs a physical-Falcon
throughput/correctness result. SSI-to-record-DMA remains the stronger
architectural variant because its transfer can run without M68030 PIO and
outside the consuming frame's critical path; section 8.1 specifies it. The
next low-risk arithmetic experiment remains the CPU-side per-row ceil
incrementalization in roadmap item 11. It attacks the same two hot multiplies
without sending row data. **Built and measured in 3.14: exact, and
slower on both emulator profiles, which price the multiply at 0 and
3.97 clocks.** The packet stride multiply has been removed locally.
No performance baseline is changed by this section: all milliseconds above are
cost-model estimates, and the output/build gates below record correctness only.

### 3.8 Qualified opaque packets and the 16-bit CLUT -- implemented

Normal textured packets used to pay the palette-word validity `BTST` and
branch for every sample even when their source triangle could never reach a
zero PS1 palette word.  The new host-owned qualification closes that branch
without changing the DSP wire record or the potentially-transparent path:

- [`tools/o3d2opaque.js`](tools/o3d2opaque.js) reads the authoritative TIM
  pixel data and little-endian CLUT words.  Five pages contain no invalid
  referenced palette word and qualify in full.  On holed page 10 it computes
  an integer-only closed texel-cell/affine-UV-triangle intersection and then a
  two-texel Chebyshev dilation with 8-bit wrapping.  This deliberately covers
  more than the old floating-point `M_uv` test.  The dilation is tied to the
  current 240x224 Q8.8 walker: a target, precision or sampling change requires
  regeneration and the recorded gate below.
- The generated full-mesh sidecar is one byte per source triangle:
  `trex_opaque.bin` is 2,724 bytes and qualifies **2,491/2,588 (96.25%)**.
  The 136 flat triangles remain on the flat path. Page 10 contributes
  671/768; every textured triangle on pages 12/14/26/28/30 qualifies.
- The packet builder already owns the source-triangle identity.  It maps a
  qualified normal textured triangle to spare host command bit 23
  (`OPAQUE_PACKET_BIT`) and explicitly clears the interpretation for flat or
  semitransparent packets.  No field or word is added to the 14-word DSP
  record or the host packet.
- The original flag-bearing longword CLUT stays authoritative for possible
  holes and semitransparency.  In parallel, upload builds six pages x 64 banks
  x 256 exact RGB555X words, **196,608 bytes (192 KiB)**.  Qualified packets
  select this word table.  Their scalar loop is 12 instructions/sample rather
  than 16 and vasm accepts the useful final operation directly:
  `MOVE.W (0,A6,D2.L*2),(A4)+`.  It eliminates the validity test and the
  separate framebuffer-pointer increment without pretending that a longword
  framebuffer store saves ST-RAM transfers.

The soundness gate is executable, not inferred from the triangle count.
[`tools/opaque_selftest.py`](tools/opaque_selftest.py) regenerates the
full-mesh table byte-for-byte and, when given OCCL dumps from a baseline binary (opaque hint
disabled so bit-17 rejects remain observable), rejects any qualified packet
with one invalid sample.  Across every available recorded frame for both
assets it found no false positive:

| Asset | Frames | Packets | Samples | Qualified packets | Qualified samples |
|---|---:|---:|---:|---:|---:|
| LOD 1,600 | 274 | 164,956 | 9,102,114 | 140,833 (85.38%) | 8,552,962 (93.97%) |
| Full 2,724 | 274 | 279,196 | 9,373,240 | 250,878 (89.86%) | 8,903,212 (94.99%) |
| **Combined** | **548** | **444,152** | **18,475,354** | **391,711 (88.19%)** | **17,456,174 (94.48%)** |

False negatives are harmless.  A new camera or raster convention is not
silently grandfathered: its dumps have to pass this same zero-drop condition
before the corresponding sidecar is accepted.

Timing uses linked A/B binaries with exactly the same layout.  The baseline
contains every new instruction and table but one data longword disables hint
emission (`TREX_OPAQUE_BASELINE`); `cmp -l` reports one differing byte.  The
frame-100 framebuffer, pixel counters and packet counters are identical:

| Gate | Baseline off | Opaque on | Isolated delta |
|---|---:|---:|---:|
| LOD, frames 0--101, total | 403.8 ms | 395.7 ms | -8.1 ms |
| LOD, rasterizer | 261.0 ms | 252.5 ms | **-8.5 ms** |
| Full mesh, frames 0--263, total | 791.5 ms | 763.7 ms | **-27.8 ms** |
| Full mesh, rasterizer | 572.7 ms | 544.3 ms | **-28.4 ms** |

The full-mesh result is the performance authority: 1.26 to 1.31 FPS in this
Hatari layout, with 9,019,985 total writes and 1,149 packets in the final
frame in both arms.  Frame 100 is byte-identical (SHA-256
`d89958b314c924ad6654f5e92cd29b859ab99b0c4f197170dfe8cfc0216f3d16`).
The LOD checkpoint remains SHA-256
`aa67eb8eae94020079d0a9132dde39cc2655368a5fb86dcd23fbb8710a09e988`.
These fresh absolute numbers must not be compared with older layouts; only
the one-byte A/B delta is attributed to the path.  No physical-Falcon timing
exists.  The current normal TOS is 1,123,302 bytes; its `TREX_RUN` variant has
the same size and differs only in the two established output-gate data bytes.

At full-mesh recorded coverage the static instruction delta is about
32,493.5 qualified samples/frame x four instructions = **129,974 removed
M68030 instructions/frame**.  The longword-to-word CLUT change also removes
one nominal 16-bit ST-RAM transfer for an uncached lookup, about 65.0 KiB/frame
at that coverage, but cache-line fills and Hatari's FAST32 model mean this is
a bus-cost model, not a measured transaction count.

A separately gated 2x loop with an exact odd-pixel tail was also tested, only
after the scalar path won.  At identical full-mesh output it regressed the
102-frame rasterizer from 375.0 to 399.4 ms and total frame time from 604.3 to
628.7 ms.  It is **rejected and not present in the shipping source**.

### 3.9 The hot loops did not fit in the instruction cache -- measured

Section 2.1 has said since the beginning that this program's timings move by
tens of milliseconds for reasons that are not the arithmetic, and section 2.4a
named instruction fetch as the suspect with evidence behind it. This section
is what happened when the suspect was measured instead of suspected. It is the
largest single result in this document: **-38.2% of the frame on the shipping
LOD and -36.0% on the full mesh, at byte-identical output**, from moving and
shrinking code without changing what any of it computes.

**Every absolute figure in this section is a stock-clock measurement**, taken
before 2.4g found that stock Hatari ran the DSP at twice its real rate.  The
series' deltas and percentages stand -- both sides of every A/B share one
emulator, and the term being removed is CPU instruction fetch, which the DSP
clock does not touch -- but its frame totals are all too low.  Section 8.2
carries the corrected baseline.

**First, the cache is on.** Section 2.5 wrote that "`CACR` is never programmed
anywhere in this source, so the cache may not even be on". It is on. Hatari's
debugger reports `CACR = $3111` while the program runs -- EI, IBE, ED, DBE and
WA -- so TOS 4.02 enables both 68030 caches at boot and nothing in the
renderer disturbs them. Hatari models them: `cpu_data_cache` and
`cpu_compatible` both default true (`src/configuration.c:841,844`), and with
`--mmu` the 030 path takes `get_iword_mmu030c_state` and the `dc030` data
accessors. The 68030 instruction cache is **256 bytes, direct-mapped, line
selected by address bits 4..7.** That is the constant the rest of this section
is about, and it is a property of the chip, not of the emulator.

**The row loop was 552 bytes.** `span_walk_half`'s per-row body ran from
`.span_row_loop` to its closing `bne` across 552 bytes of address space, of
which about 304 executed on a qualified-opaque textured row: the row prologue,
one of four pixel bodies, and `.span_row_advance` -- which sat at the far end,
*behind* the 146-byte semitransparent blender and two other pixel loops that
the row had just jumped over. Mapped onto sixteen cache lines, five lines
carried three competing regions each. Every row re-fetched them from ST-RAM.
That is the whole mechanism: 12,439 rows per frame on the full mesh, each
paying tens of longwords of instruction fetch for code it had executed one row
earlier.

Five steps, each measured over the identical 0--263 prefix, each gated on the
frame-100 `fb.res` dump and on the pixel and packet counters:

| # | Change | Loop bytes | LOD ms | LOD FPS | Rasterizer |
|---|---|---:|---:|---:|---:|
| — | baseline | 552 | 517.3 | 1.93 | 376.8 |
| 1 | cold row bodies moved out of the loop | 308 | 472.3 | 2.12 | 332.2 |
| 2 | packet invariants hoisted; loop crosses 256 | **248** | 342.9 | 2.92 | 203.0 |
| 3 | right chain in the freed shift register | 242 | 334.7 | 2.99 | 194.1 |
| 4 | record-unpack loop 336 -> 248 bytes | — | 327.9 | 3.05 | 189.1 |
| 5 | packet classification flags leave memory | — | **319.8** | **3.13** | 180.7 |

and on the full 2,724-triangle mesh over the same prefix:

| # | Full-mesh ms | FPS | Rasterizer | Packet stage |
|---|---:|---:|---:|---:|
| — | 763.8 | 1.31 | 544.3 | 189.1 |
| 1--3 | 513.8 | 1.95 | 294.4 | 189.0 |
| 4 | 502.4 | 1.99 | 285.8 | 186.6 |
| 5 | **488.8** | **2.05** | 272.0 | 186.3 |

The baseline reproduces section 8.2's recorded full-mesh figure to 0.1 ms
(763.8 against 763.7, rasterizer 544.3 against 544.3), which is what makes the
whole ladder comparable with everything already in this document.

What each step is:

1. **`.span_row_advance` moved next to the pixel body it follows**, and the
   transparent-textured, flat and semitransparent bodies plus both screen-edge
   clip corrections moved below the walker's `rts`. Not one instruction
   changed except the `bra` that became a fall-through. **-45.0 ms.**
2. **Everything packet-invariant left the row.** `raster_du_dx`/`raster_dv_dx`
   are loaded into A0/A1 once per trapezoid half; the four-way
   textured/semitransparent/opaque/flat test became a single
   `jmp ([raster_span_entry])` through a pointer `rasterize_packet` resolves
   once; and the CLUT bank select lost its `gouraud_enabled` test and its
   stride branch to a `muls.w raster_lvl_stride,d2` against a packet constant.
   Sixty bytes, and the loop went from 308 to 248. **-129.4 ms.**
3. **The 12.12 shift constant gave up its register to the right chain.**
   `asr.l #8`/`asr.l #4` costs four bytes more of instruction stream than
   `asr.l d3` and buys one read plus one read-modify-write of memory per row.
   **-8.2 ms.**
4. **The record-unpack loop is the same shape.** Its body is fetched once per
   survivor and was 336 bytes. Branchless sign extension (`x ^ m - m` with the
   field's sign bit held in a register) for six fields, big-endian byte loads
   in place of load-and-mask for the four UV components, and the never-taken
   validator call moved out of line brought it to 248. **-6.8 ms.**
5. **`raster_textured`, `raster_semitrans` and `raster_opaque` never leave
   `rasterize_packet`**, so they no longer leave registers: the parse now
   produces the pixel-body address, the bank stride and the CLUT selector
   directly. The three cells stay declared as reserved space, because every
   raster state cell below them has a measured cache phase (item 16).
   **-8.1 ms.**

Steps 2 and 4 are the two that cross 256 bytes and they are not linear in the
bytes removed: step 2 removed sixty bytes and 129.4 ms, step 3 removed six
more and 8.2 ms. **The threshold is the effect.** Below it a line fetched for
row *n* is still valid for row *n+1*; above it the loop evicts itself.

Gates, at every step:

- frame-100 `fb.res` SHA-256 `aa67eb8e…9988` on the LOD and `d89958b3…3d16`
  on the full mesh, unchanged from the recorded checkpoints of section 3.8;
- 8,757,777 written pixels and 644 packets (LOD), 9,019,985 and 1,149
  (full mesh), equal to the last pixel at every step;
- the flat path is gated separately, because step 2 changed its mechanism
  rather than skipping it: `gouraud_enabled = 0` built from the pre-change and
  post-change sources produces SHA-256 `4ce9b1b6…71d9` and 1,151,405 written
  pixels in **both**, so giving the unconditional bank select `dlvl = 0` and
  the packet's own level reproduces the single fixed bank exactly;
- `trex_run.tos` remains layout-identical to `trex_m68030.tos` -- same size,
  `cmp -l` reports the same two documented data bytes.

Two caveats bound how far this may be read. The individual steps are each a
new text layout, so section 2.1's noise floor applies to them one at a time;
the cumulative -197.5 ms and -275.0 ms are an order of magnitude above it, and
the byte counts predicted where the discontinuity would fall. And section 2.4a
still holds: the measuring core charges bus traffic and no instruction
execution at all, so this frame is *entirely* fetch and access cost, which is
exactly the term these changes attack. A real Falcon also pays for the
arithmetic, so the same removal is a smaller share of a hardware frame. The
mechanism itself is not an emulator artefact -- the 256-byte direct-mapped
instruction cache is in the MC68030 -- but no figure here has been taken on a
Falcon.

#### 3.9a Two follow-ups that removed work and cost time

Both were built on top of step 5, both produce a byte-identical frame-100 dump
and identical pixel and packet counters, and both are **slower**.  They are
recorded because together they say something the series above does not.

**The apex row.** At the top of an upper trapezoid half both DDA chains still
sit on the same X, so `ceil(xl) > ceil(xr)-1` and the row is empty for every
possible value, before and after either edge clamp.  The walker ran its whole
row prologue for it and fell out at the emptiness test.  Stepping the chains in
a 60-byte routine called once per packet instead removes one iteration from
every upper half in the frame:

| | LOD | Full mesh |
|---|---:|---:|
| step 5 | 319.8 ms | 488.8 ms |
| + apex skip | **329.1 ms** | **502.6 ms** |

**The texture-page search.** `rasterize_packet` resolved a five-bit TPage by
walking a six-entry list, about 37 bytes and 1.5 extra reads per packet more
than a static 32-byte lookup table costs.  The table is strictly less work:

| | LOD | Full mesh |
|---|---:|---:|
| step 5 | 319.8 ms | 488.8 ms |
| + page table | **326.6 ms** | **496.1 ms** |
| + page table + apex skip | 328.1 ms | 500.6 ms |

**They do not add up, which is the finding.** +9.3 and +6.8 separately, +8.3
together.  A change with a real cost of its own composes; layout does not.
After section 3.9 the row loop is cached across its own iterations, so an
iteration of it no longer costs instruction fetch -- only its dozen or so
memory accesses. What still costs fetch is the **refill after every
`rasterize_packet`**: that routine's executed body is around 450 bytes, it
covers all sixteen cache lines, and the walker's 242 bytes are therefore
re-fetched once per packet no matter what. Both changes here pay into that
term -- the apex skip by adding 60 more bytes of once-per-packet code, the page
table by moving `rasterize_packet`'s remaining bytes onto different lines --
and both pay more into it than the work they removed was worth.

The consequence for what to try next is specific: **inside the rasterizer,
removing per-row work is now worth roughly its memory accesses and nothing
more, while anything that changes the once-per-packet code footprint is worth
several times its size.**  The first thing to measure on this stage is
therefore not a smaller row body but whether the per-packet refill itself can
be reduced -- which needs `rasterize_packet`'s executed footprint under the
cache size, and at ~450 bytes it is not close.  Neither change is in the tree;
the shipping binary is byte-identical to the step-5 build measured above.

**The general rule this establishes for this program**: on a 16 MHz 68030
with a 256-byte instruction cache, the length of a loop body is a first-order
cost, and a byte that merely *sits* between the top of a loop and its closing
branch is as expensive as one that executes. Cold paths belong out of line.
Everything constant across the iterations belongs above them. It is worth
checking the address span of any loop this program executes thousands of times
per frame before optimizing anything inside it.

#### 3.9b The per-packet fetch term, measured -- and the dead weight in it

Section 3.9a closed by demanding the per-packet refill be measured before any
more per-row work.  Listing-based accounting (vasm -L addresses summed over
the branch path a dominant packet actually executes: qualified-opaque
textured, Gouraud build, unclipped, both halves live) replaces 3.9a's
~450-byte estimate with exact numbers:

| fetched per packet | bytes |
|---|---:|
| `rasterize_packet`, executed body (one CLUT arm, one mid arm) | 432 / 482 |
| `span_walk_half` entry + exit, run per half | 2 x 138 |
| row loop, refetched after the packet body swept the cache | 230 |
| OT node walk | 20 |
| **total** | **938 / 988** |

(432 with the middle vertex on the right, 482 on the left -- that arm
re-derives the restart U/V.)  At the model's ~8.05 cycles per longword this
is ~1.9k cycles per packet: 136-143 ms of the full mesh's 236.7 ms rasterizer
stage, and 76-80 ms of the LOD's 178.7, is per-PACKET instruction fetch.
The walker's per-row work stopped being the dominant term in 3.9; this is
what replaced it.  Both the packet path and the walker cover all sixteen
cache lines, so no placement can save part of the walker across the packet
boundary -- the only lever is removing executed bytes, at the exchange rate
3.9a predicted, about 2 cycles per byte per packet.

Three cuts follow, each behavior-preserving and none touching the row loop
(still 230 bytes, a fit at every phase since 230+15 <= 256):

1. **The packet-time CLUT bank pointer was dead.**  Since the Gouraud change
   moved the bank select into the row prologue, a6 is derived from
   `raster_clut_tint_base` before any pixel body reads it; the five
   instructions per CLUT arm that still computed a6 at packet time (14 bytes
   plus a table read on the executed arm) had no consumer left.  A full-file
   scan shows no other a6 read outside the walker.  Measured alone: 145.1 to
   143.9 ms rasterizer on the 102-frame LOD gate, -1.2 ms against a -1.13 ms
   model -- the exchange rate confirmed to a tenth.
2. **The dominant class now falls through classification.**  The old chain
   preloaded the semi defaults, tested semi, preloaded the general-texture
   entry, tested the opaque hint, and only then overwrote everything with the
   qualified-opaque setup: 58 executed bytes for 88-95% of all packets.
   Semi-transparency still wins outright -- the producer contract of section
   3.8 is untouched -- but both minority arms resolve out of line now: 36
   bytes on the fall-through.
3. **Y clipping is decided once per packet, not tested per half.**  The two
   halves together walk exactly [sy0, sy0+rows_up+rows_low), so
   sign(sy0 | (SCREEN_HEIGHT - y_end)) covers both clamps for both halves:
   one 26-byte straight-line computation per packet replaces 2 x 36 bytes of
   entry checks and six absolute reads; the clamp block itself moved below
   `.span_walk_empty` unchanged and is entered on the flag.  The call sites'
   existing rows_up/rows_low tests keep zero-row halves off the hot entry.
   The OT walk's bucket cursor also moved into a2, which `rasterize_packet`
   preserves anyway, ending the per-node a0 push/pop.

The ladder on the 102-frame LOD gate prefix, then the confirmation runs, all
at byte-identical frame-100 `fb.res` (LOD `aa67eb8e…`, full mesh
`d89958b3…` -- the recorded 3.9 checkpoints), equal written pixels and equal
packet counts in every arm:

| 102 LOD | rasterizer | frame | fps |
|---|---:|---:|---:|
| base | 145.1 | 286.3 | 3.49 |
| + dead a6 | 143.9 | 285.0 | 3.51 |
| + fall-through + Y flag + a2 cursor | 136.4 | 277.4 | 3.60 |

| confirm | rasterizer | frame | fps |
|---|---:|---:|---:|
| LOD 0-263, base | 178.7 | 317.4 | 3.15 |
| LOD 0-263, cut | 170.6 | 309.1 | **3.24** |
| full mesh 0-101, base | 236.7 | 461.6 | 2.17 |
| full mesh 0-101, cut | 221.0 | 445.7 | **2.24** |

Both baselines reproduce this document's recorded state to the tenth -- 317.4
and 461.6 are the delta-clear re-measurement's off arms -- which keeps this
ladder comparable with everything above.  The measured -8.1/-15.7 ms sit
above the pure fetch model's -5.7/-10.2 because the removed bytes carried
absolute data reads with them; and unlike a coverage-scaling change, the
102er delta transfers to the 264er almost unchanged, because the term scales
with packets.

What remains of the term is ~860 bytes per packet, and the accounting says
where the next candidates stand: a per-frame resolve pass in the batch
pattern the delta-clear coda already names -- classification, page/CLUT
resolution and the Y flag computed for every packet in one cache-resident
loop over the packet buffer, trading ~110 more executed bytes per packet
against a few longword accesses -- and the packed u|v presplit, which buys
28 bytes per packet but must find its room against the record-unpack loop's
250-of-256 budget.  Neither is built.  The 8-byte `delta_clear_enabled` test
stays where it is: it is the price of section 2.5's one-byte A/B contract.
(The resolve pass has since been built -- section 3.9c.)

#### 3.9c The batch resolve pass: per-packet setup moved into one resident sweep

3.9b named the batch pattern as the next candidate; built and measured, it is
the third win of this series.  The packet grew six RESOLVE SLOTS
(`GPU_PACKET_WORDS` 26 to 32 -- the buffer and the occlusion index divide
scale through the constant, the builder pays one longer LEA), and a sweep at
the top of `gpu_rasterize_ot` -- inside the t_raster bracket, so every
rasterizer figure in this document stays comparable -- classifies each
packet once, resolves the page/CLUT/tint pointers and the flat colour, and
parks span entry, texture base, tint-or-flat colour, bank stride and shade
in the slots.  The sweep's resident loop is 120 bytes ($1D06..$1D7E in the
build measured here), the minority arms sit below its DBRA, and
`rasterize_packet` loads the five values with one MOVEM and six cell
stores: the parse, the classification, the page lookup and the CLUT
arithmetic left its per-packet text entirely, ~92 executed bytes plus their
table reads.

The exchange is fetch-per-packet against a store/load roundtrip through the
slots (five longword writes per packet in the sweep, five reads in the
rasterizer, and the sweep re-reads the command and token words once per
frame).  The fetch model nets about -80 cycles per packet; the measurement
came in at roughly double, as in 3.9b -- removed text carries its data
accesses with it:

| 102 LOD | rasterizer | frame | fps |
|---|---:|---:|---:|
| 3.9b state | 136.4 | 277.4 | 3.60 |
| + resolve pass | 129.7 | 270.8 | 3.69 |

| confirm | rasterizer | frame | fps |
|---|---:|---:|---:|
| LOD 0-263 | 170.6 -> 164.0 | 309.1 -> 302.6 | 3.24 -> **3.30** |
| full mesh 0-101 | 221.0 -> 211.3 | 445.7 -> 436.0 | 2.24 -> **2.29** |

Gates as always: frame-100 `fb.res` byte-identical in every pair (the
`aa67eb8e…`/`d89958b3…` checkpoints), written pixels and packet counts
equal, and the packet-build stage unchanged (113.6 to 113.8 ms, noise).
Combined with 3.9b the ledger of this campaign reads **317.4 to 302.6 ms
(3.15 to 3.30 FPS) on the LOD 0-263 and 461.6 to 436.0 ms (2.17 to 2.29)
on the full mesh**, at byte-identical output throughout.

Two notes bound the result.  The sweep's flat-packet arm is exercised by no
packet in either gated corpus -- the mesh is fully textured and
`raster_force_flat` has no writer, it stays a debugger patch point -- so
that arm is transplant-verified only: the formulas are the old flat arm's,
moved.  And the resolve slots are refilled every frame before any read, so
a stale slot cannot survive a mesh or count change; the spare sixth slot is
for the next candidate (fb_row or the Y flag, should their roundtrip ever
price in).

### 3.10 The data cache: what it is worth, and the one phase that was never scanned

Section 3.9's series was entirely about the **instruction** cache. 2.4d
measured the **data** cache for the first time by running the shipping binary
with `--data-cache false`: the rasterizer goes **244.61 -> 316.53 ms**, so the
data cache is currently worth **71.9 ms per frame -- 29% of the rasterizer and
13% of the frame**. This section asks how much of that is recoverable by
layout, and answers: a little, and now taken.

**Why the data path is the way it is.** The Falcon's 68030 reaches ST-RAM over
a **16-bit** bus, so a longword access is two bus cycles, and the machine has
**no burst mode** -- a cache line is filled a word at a time, and the 030's
16-byte line brings no prefetch benefit. (This also closes 2.4a's open
question in the emulator's favour: 2.4a noted Hatari fills 4 bytes rather than
16 and flagged that a bursting Falcon would be faster than the model. The
Falcon does not burst, so the model is right here and 2.4d's cold-read bound
transfers better than that caveat allowed.) The consequence is that the only
data-cache levers are alignment and conflict, not prefetch.

**Alignment is already optimal and there is nothing to win there.** The
qualified-opaque pixel loop's three accesses are a byte texel read
`move.b (0,a5,d1.l),d0`, a word CLUT read at `index*2` and a word framebuffer
write -- one bus cycle each, all naturally aligned, no longword access to
misalign. The misalignment penalty that dominates most Falcon data-path advice
does not apply to this loop.

**Conflict was the lever, and one phase had never been scanned.** The data
cache is 256 bytes: sixteen 16-byte lines, direct-mapped on address bits 4..7.
The pixel loop drives three streams through those sixteen lines every pixel.
Item 16 scanned the raster state cells (a real curve, 13.6 ms, phase 32) and
the texture BLOCK phase (flat), and pinned the word CLUT with `cnop 0,4096`
after the Gouraud growth moved it and cost 80 ms. But **pinning was done to
stop the banks moving, not to put them anywhere good** -- a 4-KiB anchor makes
every 512-byte CLUT bank start at line 0, which is one arbitrary choice out of
sixteen.

`OPAQUE_CLUT_PHASE` offsets the buffer inside the 256-byte period, with a
trailing pad restoring the total to whole periods so nothing after it moves
phase. The buffer is 768 whole periods and the pads are BSS, so **the
instruction stream is bit-identical across every point of the scan** -- all
eleven binaries are the same file size and differ only in data addresses,
which is a stronger equal-layout guarantee than the one-byte gates elsewhere
in this document. Corrected emulator, `--mmu true`, 8,400 VBLs, frame-100
`fb.res` equal to `d89958b3...` at every point:

| Phase | Frames | px/frame | Rasterizer | Frame | us / 1k px |
|---:|---:|---:|---:|---:|---:|
| 0 (shipped) | 272 | 34,121 | 244.34 ms | 535.7 ms | 7.1609 |
| 32 | 271 | 34,110 | **245.44 ms** | 536.5 ms | 7.1957 |
| 64 | 271 | 34,110 | 245.37 ms | 536.5 ms | 7.1936 |
| 96 | 272 | 34,121 | 242.72 ms | 533.8 ms | 7.1135 |
| 112 | 273 | 34,136 | 241.67 ms | 532.9 ms | 7.0795 |
| **128** | 273 | 34,136 | **241.25 ms** | **532.6 ms** | **7.0671** |
| 144 | 273 | 34,136 | 241.72 ms | 532.9 ms | 7.0811 |
| 160 | 273 | 34,136 | 241.65 ms | 532.8 ms | 7.0789 |
| 176 | 273 | 34,136 | 242.44 ms | 533.6 ms | 7.1020 |
| 192 | 272 | 34,121 | 242.61 ms | 533.8 ms | 7.1102 |
| 224 | 272 | 34,121 | 243.62 ms | 534.7 ms | 7.1398 |

A smooth single-minimum curve with a flat basin over 112--160, so **128 is
chosen for the basin rather than the tick**. The pixel-normalised column is
there because the frame counts differ by one or two: the fastest phases also
carry the *most* pixels per frame, so frame mix works against the effect and
the raw millisecond column understates it. Normalised range is **1.82%**.

**Result: `OPAQUE_CLUT_PHASE = 128`, rasterizer 244.34 -> 241.25 ms, frame
535.7 -> 532.6 ms, 1.867 -> 1.878 FPS, at byte-identical output.**

**And the honest size of it.** The data cache is worth 71.9 ms; only **4.2 ms
of that is phase-addressable**, and 3.1 ms was available from the shipped
position. **94% of the benefit is the cache simply working**, and no layout
change reaches it. The structural reason is visible in the numbers: a CLUT
bank is 256 entries x 2 bytes = **512 bytes against a 256-byte cache**, so a
bank aliases onto itself 2:1 no matter where it is placed. Phase can move
which lines the three streams contend for; it cannot make the working set fit.
Anyone hoping to repeat 3.9's order-of-magnitude result on the data side
should read that ratio first -- the instruction cache was 552 bytes of loop
against 256 and could be *made* to fit, and this cannot.

### 3.11 The unpack writes into the packet -- implemented, -25.2 ms

**Two independent implementations of this change exist, and 8.2b's is the one
that ships.** This section and 8.2b were written on separate lines of work and
measured the same optimization without knowing of each other. They agree on
the physics: **-25.20 ms** in the packet stage here against **-24.9 ms**
there, both against 8.2a's ~25 ms bus-access model, both byte-identical at the
frame-100 checkpoint. Their absolute frames differ -- 532.6 -> 506.4 here,
526.7 -> 499.5 there -- because 8.2b's line already carried 2.4i's
normal-light cache, worth about 6 ms, and not because either run is wrong.

What differs is the mechanism, and it matters. The version described below
retargets the unpack unconditionally. 8.2b's decides per frame against
`direct_unpack_enabled` and `span_validate_enabled`, so validation frames, the
OCCL/SSI diagnostic builds and the projected-vertex fallback keep the copying
path and the `rx_buffer` layout they consume. **That is the version in the
tree**, because the span validator repaired in 3.12 reads `rx_buffer` and the
unconditional form would silently starve it -- the same class of failure 3.12
exists to prevent. Read this section for why the change is worth making and
what it costs; read 8.2b for what the code does.

Section 8.2a named this and costed it; it is now built and measured. **Every
survivor's span record was handled twice.** The chunk unpack expanded the
eighteen packed wire words into 22 longwords in `dsp_triangle_rx_buffer`, and
`build_gpu_shadow_packets` then read all 22 back and wrote them again into the
packet through two MOVEM pairs -- 44 longword bus accesses per survivor,
50,556 per frame, producing no new value.

**The change.** The unpack now lands each field in its final packet slot. Its
output pointer starts at `gpu_packet_buffer` instead of the record buffer and
strides `GPU_PACKET_BYTES`; the OT key goes straight to packet word 2, the 22
span longwords to words 4--25, and the two head values the span block cannot
carry -- the global source index and the shade -- are parked in **resolve
slots 0 and 1**. `build_gpu_packet_heads` then fills only the three words that
remain: command|shade, flat colour or page-table token, and native texture
page. Nothing is copied.

**Why borrowing the resolve slots is legal.** The per-frame order is unpack ->
`build_gpu_packet_heads` -> `gpu_submit_ot` -> the 3.9c resolve sweep -> the OT
walk, and the sweep lives *inside* `gpu_rasterize_ot`. The slots are therefore
dead through the first three stages and are overwritten by the sweep before
anything reads them as resolve state. This is an ordering contract, not an
accident: moving the resolve sweep earlier, or the builder later, breaks it
silently, so both ends carry a comment saying so.

**Two builders, deliberately.** The no-DSP fallback still produces the old
contiguous 25-longword records through `build_host_triangle_stream`, so
`build_gpu_shadow_packets` survives unchanged for that arm and the DSP arm uses
the lean one. The classification body -- material lookup, flat/textured split,
opaque hint -- is duplicated rather than shared: a BSR per survivor costs more
than the bytes save, and 3.9's result is that a per-item loop body wants to be
straight-line and inside the 256-byte instruction cache. **The two must stay in
step**; any change to the material or opaque-hint rules belongs in both.

Measured on the corrected emulator, `--mmu true`, frame-100 `fb.res` equal to
`d89958b3...` on both sides, workloads matched to 0.1% (34,136 against 34,103
pixels per frame):

| Stage | Before (273 fr) | After (270 fr) | Delta |
|---|---:|---:|---:|
| **DSP readback + packet build** | 260.51 ms | **235.31 ms** | **-25.20** |
| Rasterizer | 241.25 ms | 240.65 ms | -0.60 |
| Framebuffer clear | 14.54 ms | 14.56 ms | +0.02 |
| DSP set_frame | 13.08 ms | 13.07 ms | -0.01 |
| Ordering Table insertion | 2.71 ms | 2.39 ms | -0.32 |
| **Frame** | **532.6 ms / 1.878 FPS** | **506.4 ms / 1.975 FPS** | **-26.2** |

**-25.20 ms against 8.2a's ~25 ms prediction**, which is the closest this
document has come to costing a change before building it. The rasterizer moves
-0.60 ms, inside frame mix, which is the control: this change must not touch
it. 2.4c's split predicted the result too -- it put ~73 ms of host CPU work in
the packet stage, and this removes about a third of it.

#### The span validator was dead, and it did not die here — repaired in 3.12

`span_validate_enabled` was turned on to exercise the one offset in the
validator arm that this change moved. It reports **every record as a
mismatch**: `val_records` = `val_mismatch_total`, `val_first_captured` = 0 and
all seventeen per-field counts zero -- the signature of every call taking
`validate_span_record`'s early-out, where `compute_span_reference` returns
degenerate, rather than reaching the field compare.

**Unmodified HEAD does exactly the same thing** (181,601 of 181,601, same
signature), so this is pre-existing rot and not a consequence of 3.11. **Root
cause and repair are in section 3.12**: the DSP command the validator reads its
reference vertices from had been retired, so it compared nothing and reported
everything. With that restored, the same gate runs clean over 167,176 records.

What validates 3.11 in the meantime is the stronger gate anyway: byte-identical
frame-100 output over 270 frames exercises every survivor's span fields through
the rasterizer, and a misplaced field would change the image. The one offset
that could not be exercised -- the source index the validator arm reads -- is
proven indirectly: it is the same address as the UV-lookup offset eight bytes
earlier in the same run of stores, and that one *is* exercised, because the
uv0/uv1 packs are built from the texture metadata it indexes and the image is
byte-identical.

### 3.12 The span validator was dead for two epochs -- root cause and repair

Section 3.11 turned `span_validate_enabled` on and found it reporting **every
record as a mismatch**, on unmodified HEAD as well as on the change under test.
It is repaired here, and the failure is worth recording in full because of how
it hid.

**Root cause: the DSP command it depends on was deliberately removed.** The
validator does not recompute the projection -- it compares the DSP's *span
setup* against the host's, using **the DSP's own projected vertices** as the
shared input, which is what makes a mismatch mean "the span arithmetic
disagrees" rather than "the two projections rounded differently". It gets those
vertices with `CMD_GET_VERTICES`, command 3.

Section 4.1c retired command 3 from the normal path when the span-setup record
made it unnecessary, and 2.3's occlusion stage then claimed its twenty-one
program words; the dispatcher was pointed at `dispatch_bad_command`. The DSP
source said so plainly and even named the casualty -- *"a host that still calls
it -- span_validate_enabled, or the projected-vertex fallback -- gets a wrong
ack and takes its shadow path instead of deadlocking"*. **Taking the shadow
path is exactly what made it silent.** The chain:

1. `fetch_projected_vertices` sends command 3 and gets `ERR_BAD_COMMAND`.
2. Its ack test fails, it returns 0, and `dsp_vertex_rx_buffer` stays zero.
3. `compute_span_reference` reads zero coordinates for all three vertices, so
   its cross product is zero.
4. That is the degenerate test, and `validate_span_record`'s degenerate arm
   counts **one mismatch per record and returns before comparing anything**.

The signature is unmistakable once seen: `val_records` exactly equals
`val_mismatch_total` (181,601 of 181,601), `val_first_captured` is 0 and all
seventeen per-field counters are 0 -- a 100% failure verdict in which nothing
was compared. Any reader would have concluded the DSP was broken.

**The repair, in two parts.**

*Restore the command.* `command_get_vertices` is back on the DSP, streaming
`vertex_count * 4` words straight out of the projection's own output array at
the stride `load_projected_xy` and `lookup_projected_z` already index. It costs
**seventeen program words**: the P extent moves `$0901` -> `$0912` against the
`$09BF` ceiling, leaving **173 free** where 190 were. It executes only when the
host sends command 3, which only `span_validate_enabled` and the
projected-vertex fallback do, so the shipping frame pays the words and no
cycles. The frame-100 `fb.res` is unchanged (`d89958b3...`) and the frame reads
506.6 ms against 506.4 -- inside noise, as a command nothing calls should be.

*Make the failure mode loud.* Restoring the command fixes today; the guard
fixes the class. `val_no_vertices` is a new counter, appended as `val_stats.res`
field 26 (`VAL_STATS_LONGS` 26 -> 27). When the prefetch fails, the host sets it
and `validate_span_record` returns immediately without touching a counter, so
the report reads **0 records, 0 mismatches, no_vertices = 1** -- "did not run",
which cannot be misread as either "passed" or "the DSP is broken".
`span_validate_enabled` deliberately stays set, because it is what gates the
report and a run that cannot validate still has to write the file that says so.

**Verified both ways**, corrected emulator, `--mmu true`:

| Build | `val_records` | `val_mismatch_total` | `val_no_vertices` |
|---|---:|---:|---:|
| restored `.lod` | 167,176 | **0** | 0 |
| HEAD's `.lod`, no command 3 | 0 | 0 | **1** |

**167,176 records at seventeen fields each is 2,841,992 exact field
comparisons, zero mismatches** -- against the 852,390 recorded in 4.1b when the
gate last ran clean, and now covering the eighteen-word record and the Gouraud
level fields that did not exist then.

**What this cost, and the lesson.** The gate was dead across at least the
Gouraud epoch and the occlusion epoch: 4.1b, 7.4 and roadmap item 15 all
continued to describe it as available, and item 15 planned to use it as the
SSI/DMA bring-up instrument. A diagnostic that fails by reporting failure is
worse than one that fails by refusing to run, because the first is
indistinguishable from a real defect in the thing it tests. **A retirement note
that names the callers it breaks is not enough; the callers have to be made to
say so at runtime.** Nothing here changes rendering, and none of it would have
been found without turning the tool on for an unrelated change.

### 3.13 The row/span walk: split re-taken, phase re-confirmed, one candidate rejected

The row walker is the largest rasterizer term and had not been split since
before 3.9c, 3.10 and 3.11. Re-taken with 3.5's method -- three binaries of
**identical size**, the profile patches preserving instruction lengths -- on the
current build and the corrected emulator:

| Component | ms/frame | of rasterizer | of frame |
|---|---:|---:|---:|
| **Row/span walk** | **110.88** | 46.1% | 21.9% |
| Per-packet setup | 68.45 | 28.4% | 13.5% |
| Pixel loops | 61.32 | 25.5% | 12.1% |

Close to 8.2a's 113.4 / 68.3 / 62.2, as it must be: 2.4c showed the 68030 side
is emulator-invariant, and 3.10/3.11 moved the rasterizer by well under a
millisecond between them.

**`RASTER_STATE_PHASE` re-scanned, and 32 survives.** Item 16 set it by a scan
taken before 3.10 moved the word CLUT to phase 128, and both stream through the
same sixteen data-cache lines, so the optimum could have moved with it. All
eight points across the period, frame-100 `fb.res` equal at every one:

| Phase | 0 | **32** | 64 | 96 | 128 | 160 | 192 | 224 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Rasterizer, ms | 241.93 | **240.67** | 242.68 | 243.02 | 247.35 | 249.75 | 250.36 | 244.22 |

Range **9.7 ms**, minimum still at 32. The two phases do not interact the way
the hypothesis expected; the shipped setting is re-validated rather than
improved.

#### Hoisting the chain advance -- built, measured, REJECTED

The walker reads `raster_ul`, `raster_vl` and `raster_lvl` at the top of each
row and then reads each a *second* time, as the read half of the RMW that
advanced them in `.span_row_advance`. Loading each cell once and storing its
next-row value back immediately -- while the value is already in a register --
removes one access per chain per row, 3 per row, 37,317 per frame. At the
~7.5 clocks per access the row cost implies, that predicted roughly **17 ms**.

Built, and the loop stayed inside the instruction cache: `.span_row_loop` grew
**228 to 234 bytes** against the 256-byte line, exactly the +6 predicted.
Measured at an identical workload -- 270 frames and 34,103 pixels per frame on
both sides, `fb.res` byte-identical:

| | Baseline | Hoisted | Delta |
|---|---:|---:|---:|
| Rasterizer | 240.67 ms | 240.76 ms | **+0.09** |

**Nothing. Reverted.**

**Why, and this is the useful part.** The prediction assumed both reads miss,
because the pixel loop runs between them and sweeps the data cache. It does
not -- and the reason is the phase scan immediately above. Phase 32 is the
minimum precisely because it places the state cells in the lines the pixel
loop's three streams disturb *least*, so the cells largely survive the pixel
loop and the second read was already a cache hit. Removing a hit buys nothing
in a model that charges bus traffic. The 9.7 ms range of that scan is the
measure of what the conflict costs when the phase is wrong; at the right phase
it is already paid down.

**So the 110.88 ms is not chain-cell read traffic**, and the next attempt on
this term should not assume it is. What remains named and untested inside the
row body: four write-through stores per row (`raster_ul`, `raster_vl`,
`raster_lvl`, `raster_rows` -- the 68030 data cache is write-through, so these
reach memory whatever the phase), the memory-indirect `jmp ([raster_span_entry])`,
and instruction fetch across a 234-byte hot path that has only 22 bytes of
headroom left. Item 11's per-row ceil incrementalization is **not** a candidate
here for a different reason: it removes arithmetic, and 2.4a's core charges
instruction execution nothing, so it would measure as zero regardless of what
it is worth on a Falcon.

### 3.14 Incremental U/V prestep -- built exact, measured SLOWER on both emulator profiles (2026-11-18)

3.7 and roadmap item 11 named this as the next arithmetic experiment: remove
the two `MULS.L` every row spends moving U and V from the left edge to
`ceil(xl)`. It is built, it is bit-exact, and under both emulator profiles it
loses. It stays in the tree behind `-DTREX_PRESTEP_INCREMENTAL` only, as a
physical-Falcon candidate; the default executable is byte-identical to the one
2.4n measured (SHA256 `d002e5c6...9b40`).

**The recurrence.** With A3 holding `xl + 4095`, the row computes
`start = ul + ((du * f) >> 12)` with `f = 4095 - (A3 & 4095)`, and the pixel
loops read only bits 0..15 of that sum. Adding the slope moves `f` by
`-(sl & 4095)`, plus 4096 when the low twelve bits of A3 carry. So with

```text
W = (ul << 16) + ((du * f) << 4)                       mod 2^32
```

the span start is the high word of `W`, and `W` advances per row by one of two
per-chain constants:

```text
no carry:  (dul << 16) - ((du * (sl & 4095)) << 4)
carry:     the same, plus du << 16
```

Nothing is approximated: every step is exact mod 2^32, and bits 12..27 of the
product are the only ones the old `MULS.L`/`ASR` pair ever delivered. The
carry needs no test of its own. Bit 12 of `old xl XOR new xl` equals the carry
XOR bit 12 of the slope, so the half setup stores the two step pairs in the
order that bit selects, and the row indexes them with it -- no branch, no
multiply.

**Buffer ownership and register usage.** `raster_uvw` holds six longwords: the
U and V accumulators, then the two step pairs. It takes the place, and the
measured data-cache phase, of the six cells the row no longer touches
(`raster_ul/vl/dul/dvl/rows/y_current`), which move behind `raster_walk_clip`
after a new `raster_uv_live` flag and are per-half state now. `raster_uvw` must
stay exactly eight bytes above `raster_sl`: the setup reaches the slope
relative to A4. The row prologue reads the two accumulator high words with
`MOVE.W`; D5/D6 keep stale upper words, which no pixel body, clip path or SSI
callback reads. The row advance uses D0/D1/A4 as scratch. The setup runs once
per left chain with D0-D2/D4-D6/A4/A6 dead, and costs four `MULS.L`.
`rasterize_packet` clears `raster_uv_live` at packet entry and where the
middle-left case reloads the left chain; a chain that continues into the lower
half keeps its accumulators and steps and pays no second setup. A one-row half
computes only its start (two multiplies), leaves the flag clear and advances
`raster_ul/vl` once, so a continuing half rebuilds from authoritative cells.
The top catch-up cannot meet a live chain: a chain is live only after a half
walked two or more rows, which leaves `raster_y_current` non-negative. No packet field, DSP word, framebuffer or texture table changes.

**Validation.** `tools/check_row_walk.py` now links the production state-cell
declarations instead of inventing a layout, and gained nineteen sloped-edge
fixtures whose expectations come from first principles: ten left slopes
covering both signs and both values of slope bit 12 (including exactly +-4096,
4095 and +-1), an integral start, 23-bit gradients with a 4095 fraction, five
two-half splits including 1+59, 59+1 and 1+1, and sloped transparent and
semitransparent spans. The previous twenty-six fixtures only ever drew
vertical edges, so each exercised the prestep at one fixed fraction. All
**45 fixtures pass on both walkers**. All **512 frame hashes** of the
choreography and moving hold match the default build, the frame-100 checkpoint
is `d89958b3...3d16` in every run, and every 265-frame run writes
9,049,666 pixels and ends with 1,149 packets.

**Measured**, identical 265-frame diagnostic prefixes, Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected
32 MHz DSP, 4 MiB ST RAM. The two profiles must not be mixed. Raw counters and
input hashes are in
[`docs/performance/prestep-2026-11-18.json`](docs/performance/prestep-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings.

| Diagnostic build | Cycle-exact, contention on | raster | MMU ledger | raster |
|---|---:|---:|---:|---:|
| Default (shipped) | 599.70 ms / 1.668 FPS | 402.72 | 425.68 ms / 2.349 FPS | 240.55 |
| First form: absolute-addressed setup, cells appended | 623.47 ms | 426.64 | 461.74 ms | 276.28 |
| `TREX_PRESTEP_INCREMENTAL` as kept | **615.19 ms / 1.626 FPS** | 417.92 | **453.91 ms / 2.203 FPS** | 268.25 |

The kept form is **+15.5 ms** on the cycle-exact profile and **+28.2 ms** on
the MMU ledger; the packet stage, clear and OT insertion move by under 0.5 ms
in every arm. The first form's setup was 198 bytes and addressed every cell
by absolute long; rewriting it relative to A4/A6 and giving the accumulators
the vacated cells' phase brought it to 168 bytes and recovered 8 ms on each
profile, which is what an uncached block costs per byte.

**Why it loses here, measured.** `tools/price_muls.py` times 1,048,576
iterations of the old per-channel sequence with and without its multiply, from
the instruction cache:

| Profile | without | with | one register-form `MULS.L` |
|---|---:|---:|---:|
| MMU ledger | 1.98 clocks | 1.98 clocks | **0.00 clocks** |
| Cycle-exact, contention on | 12.05 clocks | 16.02 clocks | **3.97 clocks** |

The MC68030 manual lists 44 clocks as the maximum for that instruction (3.7).
So the term this change removes is priced at zero on one profile and at about
a tenth of the documented maximum on the other, while the term it adds -- a
168-byte block fetched uncached once per left chain, with four multiplies of
its own -- is bus traffic, which both profiles charge. The row loop did shrink,
from 228 to 198 bytes, and that buys nothing: it already ran from the cache.
The MMU-ledger delta is therefore the whole price of the setup, and the
12.7 ms the cycle-exact profile gives back is all it credits for two
multiplies and six other instructions fewer on every row.

**Estimate, not measurement: what a Falcon might say.** If the manual's 44
clocks hold, each removed multiply is worth about 40 clocks more than the
cycle-exact profile credits. At 12,439 rows and roughly 1,500 left chains per
frame -- the chain count is an estimate from 1,019 packets, not a counter --
about 18,800 multiplies go, or roughly **47 ms**, which would turn the
cycle-exact +15.5 ms into about **-30 ms, 3% of the 952 ms hardware frame**.
That projection inherits every error of a profile that is 1.63x optimistic
overall (2.7a), including what the real bus charges for the setup block, so
its sign is not established. Only an A/B on the machine can settle it.

**Disposition.** Rejected for the default by the rule 2.4n states: fewer
multiplies are a hypothesis until the whole linked frame wins.
`make trex_m68030_prestep` builds `trex_prestep.tos` for a hardware comparison
against `trex_m68030.tos`; neither a release nor a package variant exists.
The corollary for the rest of the rasterizer is the useful part: **on these
emulator profiles no change that trades instruction execution for uncached
code or bus traffic can measure as a win**, so arithmetic removal has to be
judged on hardware or not at all.

**Reproduction.**

```sh
make trex_m68030 trex_m68030_prestep
python3 tools/measure_frames.py TREX/m68030/trex_prestep.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/prestep-ce \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 1500
python3 tools/check_row_walk.py hatari_runs/prestep-fixtures \
  --define TREX_PRESTEP_INCREMENTAL
python3 tools/price_muls.py hatari_runs/muls-ce --cpu-core cycle-exact
```

The fixture and pricing helpers take `--hatari` and `--tos` for other local
paths, as `measure_frames.py` does. For the hash gate assemble both walkers
with `-DTREX_FRAME_HASH`, run each with `--frames 512` and compare the
`frmhash.res` files; never quote timing from a hash build.

### 3.15 The copy path and the span validator ended in a bus error -- root cause and repair (2026-11-18)

**Symptom.** With `direct_unpack_enabled` patched to 0, or with
`span_validate_enabled` patched to 1, the executable took a bus error before
its first frame completed. 4.1g found it in the legacy and the draw-order
pipeline alike; 2.4m and 2.4n had already recorded the visible half, a span
validator that "produces no completed frame". Every frame that did not take
the direct unpack body was affected: validation frames, the equal-layout
control of 8.2b, and the diagnostic hosts whose `direct_unpack_enabled`
assembles to 0.

**Root cause: two implementations of one idea, a day apart.** 3.11
(`c0ab7f0`, 2026-08-28) rewrote the single unpack body to write straight into
the packets: A1 was the packet base, the three head values went to packet word
2 and two resolve slots, and the body hopped a 128-byte packet stride per
survivor. 8.2b (`8748e4e`, 2026-08-29) reached the same saving differently: it
added a separate *direct* body and kept the old one as the *copy path* for
validation frames, the host fallback and the diagnostic builds, pointing it at
`dsp_triangle_rx_buffer` and at `build_gpu_shadow_packets`, which reads
contiguous 25-longword records. After the rebase the body under that name was
3.11's. A non-direct frame therefore wrote packet-shaped 128-byte blocks into
the record buffer, the copying builder read them as 100-byte records, took a
garbage source index, and indexed the texture metadata far outside its table.
Nothing gated it, because both lines were validated on their own direct path
and no gate ever set either flag afterwards.

**Repair.** The copy body is back on the layout its consumers read: the head
values are three `(a1)+` stores, the UV-pack lookup takes its source index
from -72(a1), the stride hop is gone, and the validator branch takes the index
from -80(a1) -- the five places 3.11 changed, and nothing else. The restored
body is 14 bytes shorter, so seven unexecuted NOP words follow its closing
branch: every later address, including the 16-byte pin of the direct body and
the whole rasterizer, is where it was, and each executable keeps its size. The
direct body, the packets, the record format and the DSP are untouched.

**Gates**, Hatari `2.6.1-devel (Nov 18 2026)`, fork source `c5d5bf34`:

- **Copy path, both pipelines.** With `direct_unpack_enabled` = 0 the hash
  builds of the default and the legacy pipeline each reproduce all **512 frame
  hashes** of the reference. For the default this is also the first run of
  4.1g's handling of a frame that is not streamed.
- **Span validator, both pipelines.** With `span_validate_enabled` = 1 both
  diagnostic executables complete the 265-frame prefix and report
  **268,823 records, 0 mismatches**, every per-field counter 0 and
  `val_no_vertices` 0 (`val_stats.res`, magic `VAL0`). That is the first
  field-for-field validation of the span records since 3.12's 167,176, and so
  the first to cover the prelight table of 2.4k, the cached verdict of 2.4m,
  the span numerators of 2.4n and the `ORDERED=1` image of 4.1f.
- **Nothing else moved.** The default and the legacy diagnostic build measure
  540.887 / 363.057 ms and 599.698 / 425.679 ms on the cycle-exact and MMU
  profiles, identical to the tick with 4.1g; their unpatched hash builds keep
  all 512 hashes and the frame-100 checkpoint `d89958b3...3d16`.

Raw counters are in
[`docs/performance/copyfix-2026-11-18.json`](docs/performance/copyfix-2026-11-18.json).
The frame times of the patched runs are not baselines: a validation frame
does the host's reference arithmetic for every record.

**Still not exercised.** The host fallback proper -- `build_host_triangle_stream`
after a protocol failure -- has no switch that forces it. It feeds the same
copying builder these runs now prove, but its own record construction and its
Ordering Table hand-off in the draw-order build remain untested. The SSI row
diagnostic host (`-DTREX_SSI_ROWS -DTREX_SSI_HATARI`) completes frames again;
its stream output was not checked here.

**Also corrected.** The `TREXSSI.LOD` rule copied the tracked default DSP
image, which since 4.1g is the draw-order one; the loopback host is a legacy
host, so the rule now deploys the `ORDERED=0` image.

**Reproduction.** Patch the flag in a diagnostic or hash build and run it as
usual; `val_stats.res` appears beside `render_stats.res`:

```sh
make trex_m68030
cp TREX/m68030/trex_m68030.tos hatari_runs/validate.tos
python3 tools/patch_data_flag.py hatari_runs/validate.tos \
  TREX/m68030/build/trex_m68030.lst span_validate_enabled 1 0
python3 tools/measure_frames.py hatari_runs/validate.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/validate --frames 265 --timeout 3000
od -A d -t u4 --endian=big hatari_runs/validate/val_stats.res
```

### 3.16 Offset-stream consumer probe: 110 ms of rasterizer when spans and texel offsets are given (2026-11-18)

**Question.** If a co-processor delivered, for every span, the first pixel,
the length, the shade bank and one 16-bit texel offset per pixel, the 68030
would keep only the texel fetch and the framebuffer write:

```text
.draw_pixel
	move.w	(a1)+,d1		; texel offset, V << 8 | U
	move.b	(0,a5,d1.l),d0		; texel -> palette index
	move.w	(0,a6,d0.l*2),(a4)+	; shaded colour -> framebuffer
	dbra	d4,.draw_pixel
```

What would the rasterizer cost then? This sizes the consumer side only,
before anything is spent on producing or transporting such a stream.

**Instrument.** `-DTREX_LEGACY_OT -DTREX_OFFSET_PROBE`
(`make trex_m68030_offset_probe`, `trex_offset.tos` with `TREXLEGA.LOD`). It
is built on the legacy pipeline because there rasterization is one contiguous
stage with a known three-way split (3.13).

- **Recording pass.** `offset_record_frame` walks the Ordering Table exactly
  as the rasterizer is about to and calls `rasterize_packet` for every
  qualified-opaque packet with the pixel body swapped for a recorder
  (`.span_record` in `span_walk_half`). The production walker therefore
  produces the stream itself: per span one word length-1, one long first-pixel
  address and one word CLUT bank offset, then one word per pixel built by the
  opaque body's own four instructions; a -1 word ends a packet. The stream
  position rides the packet's sixth resolve slot.
- **Consumer.** `offset_draw_packet` draws a recorded packet with the loop
  above and nothing else per span but three stream reads and one `LEA`. Every
  other packet -- flat, transparent, or recorded past the buffer guard -- goes
  through `rasterize_packet` in its turn, so painter's order is unchanged.
- **Timing.** The recording pass stands in for the co-processor and is booked
  to the Ordering Table timer; the raster timer covers the resolve sweep and
  the consuming walk only.
- **Control.** `offset_probe_enabled` is a data longword;
  `tools/patch_data_flag.py` sets it to 0 for the unchanged walker at the same
  linked layout.

The stream buffer is 512 KiB at the very end of BSS, with a 128-KiB guard, so
no pinned buffer moves; the executable needs 3,600,656 bytes and runs in
4 MiB. Builds without the define are byte-identical to before.

**Gates.** With the probe on, all **512 frame hashes** match the reference and
the frame-100 checkpoint is `d89958b3...3d16` on both profiles; every
265-frame run writes 9,049,666 pixels and ends with 1,149 packets. The picture
is identical because the walker itself wrote the stream.

**Measured**, identical 265-frame diagnostic prefixes, Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, one executable per profile pair with
the flag patched. Raw counters are in
[`docs/performance/offset-probe-2026-11-18.json`](docs/performance/offset-probe-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings.

| Raster stage | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Walker (flag 0) | 409.74 ms | 246.23 ms |
| Stream consumer (flag 1) | **110.02 ms** | **82.83 ms** |
| Difference | **-299.72 ms (-73%)** | **-163.40 ms (-66%)** |

The flag-0 arm is 7.0 and 5.7 ms above the plain legacy build's 402.72 and
240.55 ms, which is the dispatcher hop, the record-mode test in
`rasterize_packet` and layout. The recording pass costs the 68030 444 and
322 ms and is not part of the question; with it the probe's frame is 750.8 and
590.3 ms.

**What it says.**

- **Three quarters of the rasterizer is not pixels.** Edge stepping, the U/V
  prestep, the bank select, clipping tests, per-half setup and the per-pixel
  U/V arithmetic together are 300 ms of 410 on the cycle-exact profile. What
  remains -- 110 ms -- still contains the resolve sweep, the Ordering Table
  walk and the packets that are not qualified-opaque.
- **The stream is large.** The last frame of the prefix needs 131,548 bytes;
  the last frame of the 512-frame run 82,192. Eight bytes of that per span is
  this probe's fat header; a real stream could halve the header, not the
  per-pixel word.
- **Arithmetic, not measurement:** subtracting the difference from the flag-0
  frame gives 307 ms (3.3 FPS) cycle-exact and 268 ms (3.7 FPS) on the MMU
  ledger for the legacy pipeline, *if the stream cost nothing to obtain*.

**What it does not say.** Nothing here prices production or transport, and
both decide whether this is reachable:

- Stored in ST-RAM first, 80-130 KB per frame is 80-130 ms of wire at the
  Falcon's 1 MB/s SSI ceiling and four times that at the emulated 250 KB/s
  (7.4b), and every word crosses the bus twice.
- Read straight from the host port instead, the per-pixel `(a1)+` becomes a
  port read. That needs the DSP to stay ahead of the loop with no per-word
  handshake, the block-gated mode of 7.3a; neither its rate nor its safety is
  measured.
- The DSP would have to walk rows and pixels: it has the idle time (4.1e) but
  no room to buffer the result, so production has to be paced by consumption.

**Disposition.** A probe, not a pipeline: the default is untouched. It moves
the DSP row stream of 8.1 from "saves two multiplies per row" to "removes most
of the rasterizer", and makes the transport the whole question.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_offset_probe
python3 tools/measure_frames.py TREX/m68030/trex_offset.tos \
  TREX/m68030/TREXLEGA.LOD hatari_runs/offset-on-ce --dsp-name TREXLEGA.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
cp TREX/m68030/trex_offset.tos hatari_runs/offset_off.tos
python3 tools/patch_data_flag.py hatari_runs/offset_off.tos \
  TREX/m68030/build/trex_offset.lst offset_probe_enabled 0 1
```

The last stats field (`dc_clear_longs` in `tools/decode_render_stats.py`)
carries the stream size of the last frame in this build.

**Since 7.4g the probe records the wire format.** A span is now two
sixteen-bit units and one per pixel -- `(tint << 4 | level) << 8 | length - 1`,
`y << 8 | x`, texel offsets -- instead of the eight-byte header measured
above, and the draw loop is `span_stream_draw`, shared with the stream
build. In that format the 265-frame prefix records 99.4 KB per frame
(largest frame 170.2 KB, 911 triangles and 8,168 spans per frame); the
eight-byte header had measured 132.1 KB. `offstat.res` holds six
longwords -- frames, bytes summed, bytes of the largest frame, spans
summed, spans of the largest frame, recorded packets summed -- and
`spanstrm.res` the checkpoint frame's stream, which is the reference
`tools/compare_span_stream.py` holds the DSP's stream against. The
picture is unchanged (frame 100 `d89958b3...3d16`, 9,049,666 pixels); the
timings above were taken with the eight-byte header and were not re-taken.

### 3.17 An eight-block, table-entered stream pixel loop -- built, measured, REJECTED (2026-11-19)

`span_stream_draw`'s pixel loop is four instructions per pixel, one of
them the `DBRA`. The candidate unrolls it eight times and enters through
a reversed table of block addresses: with `D4 = n - 1 = 8q + i`, a
memory-indirect `jmp ([.draw_table,pc,d3.w*4])` enters block `7 - i`, the
first pass draws `i + 1` pixels and `DBRA` runs `q` further groups of
eight; `n = 8k` needs no special case. A data longword,
`span_unroll_enabled`, selects the loop per span, so the A/B is a
one-byte patch on one layout (2.1). The estimate before the run was a gain
of about 9 cycles per span (~5 ms per frame at 640x400): spans average
5.8 pixels (7.4i), so most spans need one partial pass instead of n
`DBRA`s, against about 20 cycles of setup.

**Measured**, 265 frames, Hatari `c5d5bf34` (emulator only):

| Build | Plain loop | Eight blocks | Frame | Raster stage |
|---|---:|---:|---:|---:|
| Default 240x224, cycle-exact | 365.9 ms | 370.3 ms | **+4.4 ms** | +8.9 ms |
| Default 240x224, MMU ledger | 351.9 ms | 352.3 ms | +0.4 ms | +3.4 ms |
| 640x400 (14 MiB), cycle-exact | 622.9 ms | 628.7 ms | **+5.8 ms** | +8.8 ms |
| 640x400 (14 MiB), MMU ledger | 560.9 ms | 561.6 ms | +0.7 ms | +1.9 ms |

Slower everywhere, and the estimate had the wrong sign. The cost sits in
instruction time -- it nearly vanishes on the MMU ledger, which charges
the 68030 none -- and the candidates are the memory-indirect `JMP` with
its table read and the 80-byte unrolled body competing for the 256-byte
instruction cache (3.9); neither is isolated. The picture is identical:
the frame-hash build writes the reference list `0a3f2fa1...` over 512
frames in both arms, and frame 100 and the pixel counts agree. The code's
mere presence moved the unarmed 640x400 build from 616.4 to 622.9 ms
(layout, 2.1). Not merged; the code is on branch `stream-draw-unroll`
(`d86aba8`). Raw counters:
[`docs/performance/stream-unroll-2026-11-19.json`](docs/performance/stream-unroll-2026-11-19.json).

**Not built: a pointer texture.** The 68030's memory-indirect modes read a
32-bit pointer, never a byte used as a scaled index, so the two-instruction
fetch `move.b (0,a5,d1.l),d0` / `move.w (0,a6,d0.l*2),(a4)+` has no
one-instruction form with byte texels. With each texel stored as a longword
pointing at its colour in the page's bank-zero CLUT, and the span's bank
offset as post-index, it becomes `move.w ([0,a5,d1.l*4],d2.l),(a4)+`. The
memory accesses stay the same (pointer, CLUT word, framebuffer write); the
texel read becomes a long -- two bus transfers on the 16-bit ST-RAM bus --
and fills the data cache four times as fast; the six pages grow from 384 KB
to 1.5 MB, which only the 14 MiB build can hold; and a full-format
memory-indirect effective address costs the 68030 more than the brief
indexed form. Expected no faster (estimate, and the table-entered loop
above is a hint about memory-indirect cost, not a proof for a data
access); recorded so the idea is not re-derived.

### 3.18 A three-access stream consumer: pre-shaded 16-bit texels, measured, 1 ms (2026-11-21)

**Question.** The stream consumer reads the stream word, the texel byte and
the CLUT word and writes the pixel. With each texel stored as its 16-bit
colour the texel byte goes away. What is that worth?

**Memory.** One pre-shaded set of the six pages is 786,432 bytes. The
trail executable occupies 7,089,254 bytes, so a 14 MiB machine has room for
8 or 9 of today's 64 banks (an estimate: TOS's own use was assumed at
300-600 KB, not measured). The probe therefore measures the loop, not a
usable renderer.

**Instrument.** `-DTREX_DIRECT_PROBE` (`make
trex_m68030_hires_backdrop_direct`, `trex_hires_bg_direct.tos` with
`TREXBGND.LOD`) adds `direct_texels`, every page once through its brightest
untinted bank, at the very end of BSS, and `span_stream_draw_direct`:

```text
.direct_pixel
	move.w	(a1)+,d1		; texel offset, V << 8 | U
	move.w	(0,a6,d1.l*2),(a4)+	; pre-shaded colour -> framebuffer
	dbra	d4,.direct_pixel
```

The per-span bank arithmetic is kept as a `LEA` of the same shape. The
picture is flat-lit, so there is no picture gate; `direct_probe_enabled`, a
data longword, selects the loop on one linked layout. Builds without the
define are byte-identical to before.

**Measured**, trail build of 2.8e, cycle-exact Hatari, 16 MHz, 14 MiB, one
run of about 9,500 VBLs each; emulator only. Raw figures:
[`docs/performance/direct-probe-2026-11-21.json`](docs/performance/direct-probe-2026-11-21.json).

| Share | Normal loop | Three-access loop |
|---:|---:|---:|
| 172 | -- | **322.8 ms** |
| 188 | 325.1 ms | 324.1 ms |
| 204 | -- | 331.6 |
| 224 | -- | 338.6 |
| 256 | 348.4 | 347.9 |

- **At share 188** the raster stage drops 68.0 -> 56.6 ms and the packet
  stage rises 212.8 -> 223.3 ms: the 68030 draws faster and then waits for
  the DSP longer.
- **Best case** 322.8 ms at share 172, against 323.4 ms for the 2.8e build
  at its own optimum: 0.6 ms.
- **With the DSP four times as fast** (2.8d's what-if emulator, everything
  streamed): 217.6 -> 211.8 ms, 5.8 ms for about 43,600 streamed pixels.
  Even there the 137 KB stream needs about 137 ms of SSI time a frame at
  7.4f's 1 MB/s, so
  the link still paces the pixels and the figure is a lower bound for the
  loop alone.

**Not adopted.** It would cost the lighting (9 banks at most) to save
about a millisecond. The stream consumer is not what the frame waits on.

### 3.19 A delta-addressed stream consumer, priced from the manuals: 1 clock a pixel, not built (2026-11-22)

**The candidate.** The DSP would send the difference to the previous pixel's
texel offset, and the consumer would walk an address register:

```text
.draw_pixel
	adda.w	(a1)+,a5		; offset delta from the stream
	move.b	(a5),d0
	move.w	(0,a6,d0.l*2),(a4)+
	dbra	d4,.draw_pixel
```

It has the same four instructions and the same four data accesses as
`span_stream_draw`'s loop (3.16). Only the texel fetch's addressing mode
changes: `(An)` replaces the brief-format index `(0,a5,d1.l)`.

**68030 cost model.** The source is the MC68030 User's Manual, chapter 11:
tables 11.6.1 (fetch EA), 11.6.6 (MOVE), 11.6.8 (ADDA.W) and 11.6.15
(DBcc), the overlap formula (11-2) and the wait-state rules of 11.5. Each
row gives clocks, head and tail; reads and writes take two clocks plus w
wait states.

- Fetch EA: `(An)+` 3 (head 0 / tail 1); `(An)` 3 (1/1);
  `(d8,An,Xn)` 6 (4/2).
- `MOVE ea,Dn` 2 (0/0); `MOVE src,(An)+` 4 (2/0) plus the write.
- `ADDA.W ea,An` **4** (0/0): it costs two clocks more than a MOVE to Dn.
- `DBcc` taken: 6 (6/0).

The 68030 overlaps only one instruction's tail with the next instruction's
head (formula 11-2). In these loops the only operation with a tail is the
pixel write's wait states. DBRA's 6-clock head absorbs up to six of them,
because the write is held in the write-pending buffer (11.2.5.2).
`tools/m68030_cc.py` evaluates the loops:

| Loop, clocks a pixel | w = 0 | w = 2 | w = 4 |
|---|---:|---:|---:|
| `span_stream_draw` (absolute offset) | 27 | 33 | 39 |
| Delta in An (`adda.w`, `(a5)`) | **26** | **32** | **38** |
| Delta in a data register (`add.w (a1)+,d1`) | 27 | 33 | 39 |
| CLUT read and store split (`move.w ...,d2` / `move.w d2,(a4)+`) | 29 | 35 | 41 |
| Store first, then the next pixel's fetches | 27 | 35 | 43 |

**MC68000, for comparison.** The figures come from the M68000 timing
tables (EA calculation, MOVE byte/word, standard instructions, DBcc) in the
[HTML transcription](https://oldwww.nvg.ntnu.no/amiga/MC680x0_Sections/mc68000timing.HTML).
The 68000 has no index scale: the M68000PRM (section 2.4) says an MC68000
ignores an encoded scaling factor. Its loop therefore needs an `add.w
d0,d0` (4 clocks):

| | `move.w (a1)+,d1` | `move.b (d8,a5,d1),d0` | `add.w d0,d0` | `move.w (d8,a6,d0),(a4)+` | `dbra` | Pixel |
|---|---:|---:|---:|---:|---:|---:|
| Absolute offset | 8 | 14 | 4 | 18 | 10 | **54** |
| Delta in An | `adda.w (a1)+,a5` 12 | `move.b (a5),d0` 8 | 4 | 18 | 10 | **52** |

On the 68000 every access, instruction fetches included, is a four-clock
bus cycle, so an addressing mode costs its extension word. The index mode
costs 6 clocks more than `(An)` (14 against 8). Sign-extending `ADDA.W`
costs 4 more than a MOVE to Dn (12 against 8). On the 68030 the loop comes
from the instruction cache, so extension words are free. What remains is the
index calculation, 3 clocks (6 against 3), and ADDA's extension, 2 clocks.
The relative saving comes out the same on both CPUs: 2 of 54 and 1 of 27,
3.7%.

**Why it is not built.**

- 1 clock a pixel is at most 1.7 ms of 68030 time a frame for the trail's
  27,201 streamed pixels (2.8b), and 3.18 measured that the frame does not
  follow the consumer: removing a whole memory access from this loop gained
  0.6 ms.
- Texture wrap breaks it. The absolute offset wraps modulo 2^16 inside the
  64 KB page because the index is zero-extended. `adda.w` changes the whole
  32-bit address, so a V wrap (7.4j counts a few a frame) reads outside the
  page. A delta in a data register wraps correctly, but costs the same as
  today (row 3).
- Making the An form exact needs each page mirrored before and after,
  6 x 128 KB, an absolute offset reloaded per span, and one more subtraction
  per pixel in the DSP walker. 7.4i's packed deltas showed that a format
  change is worth it only when it removes DSP clocks or wire units, and this
  one removes neither.

These are cost-model figures from the manuals with zero data-cache hits.
They are not measurements, and the Falcon's ST-RAM wait states are not
established here (2.4a.1), hence the three w columns.

**Reordering elsewhere: the record path's pixel loop.** The same model
applied to `span_walk_half`'s `.span_tex_opaque_pixel`, which draws every
large triangle since 7.4k. It uses register moves 2 (head 2 / tail 0),
`LSR.W #8` 4 (4/0) and `ADD.L Rn,Dn` 2 (2/0).

| Clocks a pixel | w = 0 | w = 2 | w = 4 | w = 6 |
|---|---:|---:|---:|---:|
| As shipped | 36 | 40 | 46 | 52 |
| The two `add.l` moved before the store, so the store meets DBRA's head | 36 | 40 | 44 | 48 |

- The gain is min(w, 6) - min(w, 2) clocks. It needs more than two wait
  states on the framebuffer write, and the Falcon's figure is not
  established. The reordering is exact, since U and V are dead once the
  texel is fetched.
- The row walk was not modelled. Its per-row cost is dominated by absolute
  memory operands, and every register operation in it has a zero tail.

**Hatari cannot measure any of this.** The fork's 68030 cycle-exact table
(`gencpu.c` id 23, `cpuemu_23.c`) has the overlap code under `#if 0`. It
emits the manual's head, tail and CC only as comments (`/* ea H:4,T:2,C:0
fea */`). `x_get_disp_ea_ce030` fetches the extension word and adds no
address-calculation clocks. A taken `DBcc` returns after `fill_prefetch_030()`
without charging its 6 clocks. Emulated 68030 time on that core is
therefore prefetch and data-bus traffic. An addressing-mode change, a
reordering or a head/tail overlap measures as zero or as layout noise.

**Now measured, with an opt-in fix.** `tools/price_loops.py` times these
loops from the instruction cache (`tools/price_loops.s`, 2,097,152
iterations each, 200 Hz counter). It ran on the fork's default core and on
its `HATARI_CPU030_TIMING=manual` mode, which pads each instruction to the
manual's cache-case time with the RAM wait states the bus model charged.
The mode is documented in F030Arcade's DEBUGGING.md; it is on the unpinned
fork branch `cpu030-manual-timing`.

| Clocks per iteration, cycle-exact, contention on | Default core | `manual` |
|---|---:|---:|
| `dbra` alone | 4.04 | 6.07 |
| `move.l #imm,Dn` | 10.07 | 12.09 |
| three register moves + `lsr.w #8` | 12.09 | 16.14 |
| `span_stream_draw` loop (indexed) | 21.48 | 40.89 |
| Delta loop (`adda.w`, `(a5)`) | 21.48 | 37.73 |
| Record loop | 27.01 | 43.14 |
| Record loop, adds before the store | 24.99 | 42.23 |
| Flat store | 6.18 | 9.04 |

- Each figure includes `dbra` and an outer-loop share under 1%.
- The register-only rows reproduce the model exactly: 6, 12 and 16.
- With memory, the manual mode adds Hatari's ST-RAM waits, which the trace
  shows at 4 to 6 clocks per access. The ordering of the variants holds,
  but the margins grow beyond the zero-wait model:
  - The delta loop is 3.2 clocks under the indexed one.
  - The reordered record loop is 0.9 clocks faster.
- Neither is worth building on that evidence alone. The stream consumer
  is not what the frame waits on (3.18), and the delta form breaks the
  texture wrap.
- These are emulator figures under a new, partly validated model (2.7b),
  not hardware measurements.

### 3.20 Repeated texels in close-ups: 75% of the Falcon's pixels (2026-11-22)

A magnified triangle repeats each texel over several screen pixels. The
frame-100 captures (`spanstrm.res`) of 7.4k's runs show how often a pixel
fetches the same texel as the pixel before it in its span. Each capture
holds every streamed pixel of that frame: the Falcon was fully streamed;
the TIE and snowspeeder were at limit 4096, so a few large triangles
are missing; the T-Rex was at share 256.

| Frame 100, 640x400 | Pixels | Same texel as previous | Mean run | In runs >= 4 | Units with (offset, count) runs |
|---|---:|---:|---:|---:|---:|
| Falcon | 137,021 | **74.9%** | 3.98 | 75.5% | 166,816 -> 90,586 (-46%) |
| Battlefront TIE | 52,870 | 51.1% | 2.05 | 46.4% | 104,244 -> 85,554 (-18%) |
| Battlefront snowspeeder | 35,589 | 26.8% | 1.37 | 0.0% | 52,076 -> 51,761 (-1%) |
| T-Rex trail | 36,854 | 0.6% | 1.01 | 0.0% | 60,331 -> 60,328 (0%) |

The run-coded column is an offline count, not a built format. It sends one
offset unit per run plus one count unit per run longer than one; headers
and terminators are unchanged.

What it says:
- 7.4i measured 7.9% repeats on the T-Rex at 640x400 and rejected
  run-length coding, which is still right for the T-Rex.
- The large ship that the size split could not help (7.4k) is the scene
  where coding by runs could remove almost half the wire units.
- 7.4i's lesson still applies: it pays only if detecting a run costs the
  DSP walker fewer clocks than the SSI periods it saves. The walker waited
  37 clocks per pixel in 2.8b.
- On the 68030 a run saves the texel and CLUT reads of every repeated pixel
  and leaves only the write (`move.w d2,(a4)+` / `dbra` is already the
  cheapest store loop).
- A per-pixel repeat test in the record loop would cost every pixel to save
  the repeated ones. It would need choosing per triangle, by magnification
  (|du/dx| and |dv/dx| well below one texel), which the DSP already knows.
- Nothing is built.

### 3.21 mikro's ST-RAM article against the measurements, and write allocate: no gain (2026-11-22)

mikro's text "ST RAM and things around it" (mikro.atari.org) derives Falcon
ST-RAM costs from the MC68030 tables and Rodolphe Czuba's CT2 notes. It
gives a 16-bit bus at 4 clocks per word access, Videl bursts of 17 longs in
19 cycles, 2 cycles of DRAM precharge on a non-sequential access, and
long-wide data-cache fills. The author says he had no oscilloscope. Checked
against dspmark's hardware column (F030Arcade, 2026-09-02) and the fork:

| Claim | Hardware | Fork, default core | Fork, `manual` (2.7b) |
|---|---:|---:|---:|
| `move.l (an)+,dn` from the i-cache: 3 internal + 2 x 4 bus = 11 | 11.44 | 8.30 | **11.44** |
| `move.l d0,(a0)+`: 1 internal + 2 x 4 = 9 | 10.28 | 8.28 | 8.60 |

- The read figure is confirmed to within half a cycle, and the manual
  timing mode is that same calculation.
- Writes cost 1.3 cycles more on hardware than the article predicts, and
  the fork is cheaper still.
- The Videl burst is already the fork's contention model (2.4a.1 cites the
  same source).
- The long-wide cache fill is what the fork does (2.4a).
- The 2-cycle precharge is not modelled: the fork has no DRAM page state.
  If it is real, every non-sequential access pays it. In the span loops
  that is the stream word, the texel, the CLUT word and the pixel write,
  which interleave across four regions. It is a plausible share of the
  remaining hardware gap; neither dspmark nor any run here isolates it.

**Write allocate, measured.** The article recommends clearing the data
cache's write allocate (CACR bit 13, WA). With WA set, a word write that
misses invalidates the entry in its slot, and TOS 4.02 leaves `$3111`, so
every framebuffer pixel could evict a cached CLUT word or texel. The fork
models this. A data-longword knob that cleared WA at start-up gave
(cycle-exact, contention on, one linked layout per pair, emulator only):

| | WA set (TOS) | WA cleared |
|---|---:|---:|
| Default 240x224, 265 frames | 318.1 ms | 318.3 ms |
| Trail 640x400, 160 frames | 322.0 ms | 322.2 ms |
| Trail, `HATARI_CPU030_TIMING=manual` | 400.8 ms | 402.8 ms |

- Frames are identical, and clearing WA is marginally slower. There is
  little to protect: a CLUT bank is 512 bytes against a 256-byte data
  cache, and the texel reads are scattered.
- The knob was removed again. The default and trail host binaries are
  byte-identical to the builds before it.

## 4. Work already assigned to the DSP

The current DSP program keeps the static vertex mesh, the packed triangle
indices and the complete 3,610-entry PS1 corner-normal table resident, and
performs:

1. base-pose plus deduplicated full-body gait reconstruction,
2. signed-Q12 application of active sparse morph targets 5-8,
3. 3x3 fixed-point matrix transformation and object-space translation,
4. independent-X/Y perspective projection and projected Z generation,
5. zero-area, near-plane, bounding-box and backface culling,
6. per-corner (Gouraud) shading against a camera-space light direction,
   selectable back to the earlier per-face flat path (section 4.4),
7. chunk-local average-Z/Ordering-Table key generation, and
8. complete clipped DDA span-setup construction for every survivor.

UV pairs are no longer resident: the corner-normal table displaced them, and
each `BUILD_TRIANGLES` chunk now carries its own instead (section 4.4a).

The current protocol is:

```text
LOAD_VERTICES:
    command, count, count * (x, y, z)

LOAD_NORMALS:
    command, count, count * (nx, ny, nz)
    -> ACK_NORMALS, count
    The complete PS1 corner-normal table, one unit object-space normal per
    entry in TMD normal order (count = 3,610). LOAD_TRIANGLES' packed
    corner-normal indices address it directly. Section 4.4a has the
    DSP-side split that makes it resident.

SET_FRAME:
    command, 9 matrix words, 3 translation words,
    3 animation-bias words, focal length, centre x, centre y, near value,
    3 camera-space light-direction words
    Legacy diagnostic/fallback path; focal X and Y are identical.

SET_ANIMATED_FRAME:
    command, 9 matrix words, 3 translation words,
    focal X, focal Y, centre x, centre y, near value,
    3 camera-space light-direction words
    -> ACK_ANIMATION_BEGIN

LOAD_ANIMATION_GAIT:
    command, first vertex, count, count * (delta x, delta y, delta z)
    -> ACK_ANIMATION_GAIT
    Repeated in chunks of at most 512 vertices.  The DSP writes
    base+gait into the camera/object work array.

APPLY_ANIMATION_TARGET:
    command, signed Q12 weight, first vertex, count,
    count * (delta x, delta y, delta z)
    -> ACK_ANIMATION_TARGET
    Sent only for non-zero targets 5-8, also in at most 512-vertex chunks.

FINISH_ANIMATED_FRAME:
    command -> ACK_FRAME, vertex count
    Transforms and projects the completed object-space work array in place.

GET_VERTICES:
    command -> acknowledgement, count * (screen x, screen y, z, flags)

LOAD_TRIANGLES:
    command, count, count * (i0 | i1<<12, i2 | n0<<12, n1 | n2<<12)
    -> ACK_LOAD_TRIANGLES, count
    The static index list, uploaded once: three vertex AND three
    corner-normal indices per triangle, three packed words total since
    Gouraud (was two). Twelve bits per index; 1,376 vertices and 3,610
    corner normals both fit. Section 4.4a has the DSP-side split that made
    room for the wider record.

BUILD_TRIANGLES:
    command, count, global index of the chunk's first triangle,
    count * 2 packed UV words (one pair per triangle, chunk order)
    -> ACK_TRIANGLES, survivor count
    The index/corner-normal records are resident, so the header is three
    words regardless of chunk size, as it always was -- but the UV tail is
    new and does scale with chunk size, because the corner-normal table
    displaced the UV pairs that used to be resident too (section 4.4a). It
    ships for the WHOLE chunk, before the DSP has culled a single triangle
    in it, not survivors only. The ack must carry the survivor count:
    Dsp_BlkUnpacked transfers a word count fixed before the call, so the
    host has to know the GET_TRIANGLES reply size in advance. A fully
    culled chunk reports zero and the host skips the fetch.

GET_TRIANGLES:
    command
    -> ACK_GET_TRIANGLES, survivor count,
       survivor count * 18-word packed span-setup record
    Survivors only -- culled triangles send nothing.  Section 9.2 defines
    the seventeen classic DDA fields and their packing contract; section
    4.4a has the four Gouraud level words the record gained on top of them
    (section 9.2's own field table predates that addition).
```

The survivor key packs the chunk-local triangle index in bits 0..7 and the
4-bit shade level in bits 8..11. Both fit one 24-bit DSP word, so the lighting
result adds no host-port traffic to a stage that is already the second-largest
of the frame. Widening the record instead would have added 2,724 words per
frame. At the 2.3 us per word measured in section 4.1, widening the record
would have cost about 6 ms per frame — twice what the whole shading feature
actually cost.

The chunk base index addresses both resident arrays: the index list and the
face normals are both indexed globally, while survivor keys stay chunk-local.

The active M68030 frontend splits 2,724 records into 86 chunks of at most 32
triangles. Each chunk is announced with a three-word `Dsp_BlkUnpacked`,
acknowledged, and fetched with a second `Dsp_BlkUnpacked`. Returned chunk-local
survivor indices are rebased to the global triangle index on the M68030 before
packet construction, and the shade level is unpacked into a three-longword
host-side record.

### 4.1 The index list is resident, and what that measured

The index list used to be re-sent with every chunk of every frame: 43 chunks
carrying 4 words per triangle, 10,896 words, for a list that
`dsp_build_triangle_stream` builds once from the O3D and never touches again.
That was 49% of all host-port traffic in the frame.

`CMD_LOAD_TRIANGLES` now uploads it once, packed, at init. Measured over 64
frames against the same binary without the change:

| Stage | Per-frame upload | Resident list | Delta |
|---|---:|---:|---:|
| DSP readback and packet build | 128.6 ms | 103.6 ms | **-25.0 ms** |

The render output is unaffected: `fb.res` is byte-identical, 17,072 pixels and
752 packets in both. The `material` word went away with the per-frame upload —
the DSP stored it and never read it, and the host looks its own copy up by
source index when it builds packets.

This also retired the input double-buffering the DSP needed. A chunk command is
now three words in and everything else out, so each `Dsp_BlkUnpacked` is
one-directional by construction rather than by careful sequencing.

**Calibration for future protocol changes:** 25.0 ms for 10,896 removed words
is about **2.3 µs per host-port word**, or roughly 37 M68030 cycles at 16 MHz,
including the per-call `Dsp_BlkUnpacked` XBIOS overhead. This replaces the
5.8 µs/word upper bound previously derived from the whole stage, which also
contained the sign-extension pass and the host packet build. Use 2.3 µs/word
when costing a wider result record: the 17-word setup record sketched in
section 9.2 would cost about 29 ms per frame for 752 survivors.

**Superseded as a transport rate by 2.4c; still valid as a protocol-change
rate.** The 25.0 ms above is a *stage* delta: removing 10,896 words per frame
removed the wire traffic **and** the DSP's work to receive, unpack and store
them, and it did so on an emulator running the DSP at twice its real clock. A
direct wait-state sweep on the corrected emulator prices the entire host port
at **14.2 ms/frame in the packet stage** against ~25,000 accesses — about
0.57 µs per access, roughly a quarter of 2.3 µs. Every later section that
multiplies a word count by 2.3 µs to size *transport* therefore overstates it
by ~4x; the figures affected are flagged in sections 8, 8.2a and this document's
roadmap items 14 and 15. Use 2.3 µs/word only for what it actually measures —
the end-to-end cost of adding or removing words from the protocol, DSP-side
handling included — and 2.4c for anything that asks what the wire alone costs.

### 4.1a Survivors-only records with the clipped bounding box

The second protocol revision changed the result stream in two ways at once:

- **Survivors only.** `GET_TRIANGLES` used to return two words per *input*
  triangle — 5,448 words per frame, three quarters of them `CULLED_MARKER`
  padding. Now `BUILD_TRIANGLES` acks with the survivor count, the host sizes
  its receive from it (skipping the fetch entirely for fully-culled chunks),
  and only survivors are sent.
- **The bounding box rides along.** `make_triangle_bbox` computes the clipped
  screen-space box on the DSP — after the area cull, so it only runs for the
  ~27% of triangles that survive — and returns it as two packed words. The
  min/max/clamp/empty-test block in `rasterize_packet` (~75 instructions per
  packet) is deleted; the rasterizer loads four longwords from the packet tail
  instead. A box that clips empty is exactly the fully-off-screen case, so the
  separate pre-area screen test was subsumed by it.

Result-stream wire cost per final frame: 5,590 words before, 86 + 4 × 752 =
3,094 after. Measured over 64 frames against the resident-list baseline, at
byte-identical `fb.res`, 752 packets and 17,072 pixels in both:

| Stage | Before | After | Delta |
|---|---:|---:|---:|
| DSP readback and packet build | 103.6 ms | 96.6 ms | **-7.0 ms** |
| Software rasterizer | 1,310.5 ms | 1,228.0 ms | **-82.5 ms** |
| **Total** | **1,503.5 ms** | **1,415.2 ms** | **-88.3 ms** |

The transfer delta matches the calibration: -2,496 words predict -5.7 ms, plus
the retired marker-skip iterations in two host loops. Of the rasterizer delta,
roughly 25-45 ms is the deleted block by instruction count; the remainder is
secondary layout and instruction-cache effect from the ~450-byte code removal
and the 64-to-80-byte packet stride — real and reproducible in this binary,
but not attributable line by line (section 2.1).

The host fallback `build_host_triangle_stream` produces the same dense record
stream with nothing culled. It is the reason `rasterize_packet` keeps its
cross-product zero test — the fallback culls neither degenerate nor
backfacing triangles. That path only runs when the DSP is absent and is not
exercised by the measured Hatari runs.

### 4.1b The span-setup record, validated field-for-field

Protocol revision four ships the fifteen span-setup fields of section 9.2
with every survivor — everything `rasterize_packet` derives per packet, from
the Y-sort to the UV gradients — under a validation-first regime: the host
recomputes every field with its own arithmetic and compares EXACTLY, while
the rasterizer keeps consuming its own setup until the comparison is clean.

What that took:

- **The projection now overlays the camera array in place.**
  `project_vertices` runs backward so vertex i's four-word record at 4i
  lands above every camera triple still to be read (4i > 3i-1 for all i).
  That freed 4,128 X words, verified byte-identical before anything else
  changed.
- **The static UV bytes live on the DSP** (`CMD_LOAD_UVS`, two packed words
  per triangle, 5,448 words once), packed from the same
  `gpu_texture_meta_buffer` every host-side consumer reads.
- **Both resident Y arrays moved up** to `Y:$09C0` to make room for the span
  code; the program-growth trap boundary is now `P:$09BF`.
- **Chunks shrank to 32 triangles** so the seventeen-word output records fit
  the X bank.

The verdict, over 64 frames and two full revolutions: **56,826 records,
852,390 field comparisons, zero mismatches**, at a byte-identical
framebuffer throughout (the rasterizer never touched the records).
`tools/decode_val_stats.py` decodes the per-frame report.

The validator earned its existence three times before turning clean:

1. **Packet-stride shear (host).** Removing the four bounding-box longwords
   from the packet builder without shrinking `GPU_PACKET_WORDS` left the
   builder writing 16-long packets against a 20-long stride — every packet
   after the first was read sheared, rendering full-screen garbage while
   every DSP-side value validated clean.  The stride constant and the
   builder are now documented as one invariant.
2. **Dividend positioning (DSP).**  The 24-step DIV idiom computes
   A48/(2·divisor), so a numerator built by LOADING a value (which lands at
   <<24 in the accumulator) must shift RIGHT into place, while MAC-built
   sums already carry a <<1 and shift LEFT.  The first attempt shifted
   loaded values left and saturated every division-derived field at
   $7FFFxx — the validator's very first frame caught it.
3. **The fractional-MPY trap, again (DSP).**  The sorted cross product was
   stored from A1, but integer MPY results live in the accumulator's LOW
   word — the gradients divided by 0 or -1 and saturated.  The same trap
   the old area routine's normalization comment warns about; the store now
   reads A0 and says why.

Mode costs, measured over 64 frames each at identical output: shipping the
record and computing it on the DSP costs **+44.7 ms** on the readback stage
(96.9 to 141.6 ms; wire at the section 4.1 calibration plus the DSP's ~9
divisions per survivor), and the host validator a further **+168.8 ms** —
the validator now off by default since the switch-over below.

### 4.1c The switch-over: the rasterizer consumes the record

Before the flip the record gained two fields the consumer cannot derive
without redoing the sort: the sorted top and middle vertices' UV bytes
(u|v<<8 each), the left chain's start values.  Nineteen words per survivor,
gated CLEAN through the validator before anything consumed them.

The flip itself:

- **The packet lost its screen coordinates.**  Twenty-one longwords now:
  command|shade, material, OT key, texture page, then the seventeen span
  fields copied verbatim from the record (sign-extended once during chunk
  unpack).  The OT submit reads its key at the new fixed offset.
- **`rasterize_packet` derives nothing.**  No sort, no cross product, no UV
  parse, not a single division — it parses the command, resolves the
  texture page, loads the chain state from the packet and calls
  `span_walk_half` twice.  The walker itself is untouched.
- **GET_VERTICES retired from the normal path.**  The record pipeline never
  reads a projected vertex; `fetch_projected_vertices` runs only for the
  validator's reference arithmetic or the host fallback, at most once per
  frame.
- **The fallback shares the validator's arithmetic.**  The reference
  computation is now `compute_span_reference`, used by the validator to
  compare and by `build_host_triangle_stream` to emit records when the DSP
  path is unavailable — one implementation of the host-side formulas
  instead of two, with a degenerate guard (the record consumer has none).

Acceptance was byte-identity: 852,390 validated field equalities imply the
record-driven walk renders the exact frame the self-computing walk did, and
it does — `fb.res` is unchanged through the entire conversion, and the
64-frame gate with validation on stayed at zero mismatches.

| Stage | Anchor (self-computing) | Record-driven | Delta |
|---|---:|---:|---:|
| DSP readback, records, packet build | 96.9 ms | 131.0 ms | +34.1 ms |
| Span rasterizer | 340.4 ms | 269.6 ms | **-70.8 ms** |
| **Total** | **493.7 ms** | **456.6 ms** | **-37.1 ms** |

The rasterizer figure now contains no setup arithmetic; what remains is the
command/page parse, the chain loads, the row walk and the pixel loops.

### 4.1d Wire packing and the pipelined chunk protocol

Two further readback-stage reductions, gated like everything else and both
byte-identical in output:

**The record travels packed at fourteen words** (down from nineteen; layout
mirrored between `SPAN_RECORD_WORDS` in the DSP source and the host's unpack
comment).  The key, shade, middle-vertex flag and both sorted slot ids share
one word; sy0/rows and the two chain-restart X coordinates pack as 12-bit
fields, relying on the same |value| < 2048 bound the 12.12 slope format
already imposes; and the two UV start packs left the wire entirely — the
host rebuilds them from its own resident texture metadata via the slot ids.
The unpack expands everything into the identical seventeen-field block, so
the packet builder and rasterizer never noticed the change.  The validator
now compares against the *unpacked* fields, which checks the DSP arithmetic
and the pack/unpack round trip in one comparison — and promptly caught a
real bug on first contact: the metadata lookup read its source index at
`-80(a1)` while the record head was only 18 longwords behind the write
pointer at that moment, fetching the *previous* record's field as an index.

**The chunk protocol is pipelined.**  `dsp_packets_begin` launches the first
BUILD (three words out, nothing back) and returns while the DSP computes it;
the frame loop runs the framebuffer clear inside that window;
`dsp_packets_finish` then drains the pipeline — read the in-flight chunk's
ack, fetch its records, immediately launch the next chunk, and only then
unpack, so the DSP always computes chunk N+1 while the host expands chunk N.
The DSP program is untouched: only the order of host transactions changed.
Every failure point sits between transactions, so the host fallback never
collides with a pending reply.

Measured over 64 frames at byte-identical output:

| Stage | Before | After packing + pipeline | Delta |
|---|---:|---:|---:|
| DSP readback, records, packet build | 131.0 ms | 106.6 ms | **-24.4 ms** |
| Framebuffer clear | 17.6 ms | 17.2 ms | -0.4 ms |
| **Total** | **456.6 ms** | **434.0 ms** | **-22.6 ms** |

The packing accounts for roughly 10 ms of that (5 x 752 words at the wire
calibration); the rest is DSP compute hidden behind the clear and the
per-chunk unpack.  The clear stage still reports its own ~17 ms of host
time — the saving appears as vanished *waiting* inside the readback stage.

### 4.1e Draw-on-arrival ceiling probe: 46-52 ms if the DSP emitted draw order (2026-11-18)

The chunk pipeline above hides DSP compute behind the host's unpack, and the
unpack runs out first: the M68030 still spends most of the packet stage
waiting, because painter's visibility needs the complete Ordering Table before
the first packet may be drawn (9.3, 7.4c). If the DSP emitted survivors
already in far-to-near order, the host could draw while it waits. This probe
sizes that before any DSP work is spent on producing the order.

**Instrument.** `-DTREX_STREAM_PROBE` (`make trex_m68030_stream_probe`,
`trex_stream.tos`, unchanged `trex_dsp.lod`) draws packets in **arrival
order**. That is mesh index order, not painter's order, so **the picture is
wrong on purpose** and this build is a timing probe only. Every triangle is
still drawn in full, so the workload is the default's: each arm writes
9,049,666 pixels and ends with 1,149 packets over the 265-frame prefix. The
Ordering Table is neither filled nor walked. Each fetched chunk gets its
packet heads and its resolve sweep at once, over its own range.

- **Phase A, inside the packet stage.** `stream_drain_chunks` fetches every
  chunk through the unchanged host-port transactions. With
  `stream_fetch_ahead` set, an already unpacked packet is drawn whenever the
  chunk in flight is not ready, and a ready chunk (RXDF) is fetched at the next
  packet boundary, so neither processor waits on the other.
- **Phase B, in `gpu_submit_ot`.** After the next frame's animation has been
  sent, the packets still undrawn are drawn, so the DSP's frame-ahead work
  hides behind them exactly as it hides behind rasterization today.
- **Naive arm.** `stream_fetch_ahead` patched to 0 by
  `tools/patch_data_flag.py`, same linked layout: each chunk is drawn
  completely before the next is fetched, and nothing is left for phase B.

No packet field, DSP word or protocol transaction changes, and the build
without the define is byte-identical to the 2.4n diagnostic executable
(SHA256 `d002e5c6...9b40`).

**Measured**, identical 265-frame diagnostic prefixes, Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected
32 MHz DSP, 4 MiB ST RAM. Raw counters and input hashes are in
[`docs/performance/stream-probe-2026-11-18.json`](docs/performance/stream-probe-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings, and the two
profiles must not be mixed.

| Cycle-exact, contention on | ms/frame | FPS | packet stage | OT insert | raster stage |
|---|---:|---:|---:|---:|---:|
| Default | 599.70 | 1.668 | 162.42 | 4.47 | 402.72 |
| Probe, fetch ahead | **553.40** | **1.807** | 189.51 | 0.02 | 333.64 |
| Probe, naive | 665.83 | 1.502 | 635.53 | 0.00 | 0.02 |

| MMU ledger, contention off | ms/frame | FPS | packet stage | OT insert | raster stage |
|---|---:|---:|---:|---:|---:|
| Default | 425.68 | 2.349 | 154.66 | 2.55 | 240.51 |
| Probe, fetch ahead | **373.47** | **2.678** | 167.53 | 0.00 | 178.02 |
| Probe, naive | 487.11 | 2.053 | 458.87 | 0.00 | 0.02 |

In the probe the packet stage contains the drawing done in phase A and the
raster stage only phase B, so the stage columns are not comparable with the
default's one for one; the frame column is. The frame-100 dump hashes to
`3d75e262...` in all four probe runs and to `d89958b3...3d16` in both default
runs: the probe arms agree with each other and differ from the checkpoint, as
a wrong draw order must.

**What it says.**

- **The ceiling is 46.3 ms on the cycle-exact profile and 52.2 ms on the MMU
  ledger: +8.4% and +14.0% FPS.** That is what converting the packet-stage
  wait into drawing is worth, with the Ordering Table's insertion and walk
  gone as well, at today's chunking of 85 index-order chunks per frame.
- **It does not recover the whole wait.** The stage's waiting is not all
  recoverable: the transport itself (the ~46 ms port floor of 8.2a) still
  occupies the M68030 word by word, and heads, resolve and the unpack now run
  once per chunk between draws.
- **Fetch-ahead is the whole result.** The naive arm is **66.1 and 61.4 ms
  slower than the default**. Drawing each chunk before fetching the next paces
  the DSP by the rasterizer, so the last chunk leaves the DSP only when the
  frame is nearly drawn, and the next frame's morph, projection, lighting and
  visibility pass -- today hidden behind rasterization -- land on the critical
  path. Any real design must fetch ahead and send the next animation as soon
  as the last chunk is in host memory.

**What a real implementation would still need, none of it built.**

- The DSP must sort survivors far to near in the frame-ahead window and
  reproduce the host's within-bucket order (LIFO of index-order submission)
  for byte identity. 2.3b's exact radix ordering ran hidden at 15.2 ms on the
  reduced mesh with 744 entries; the full mesh needs about 1,200 and the
  program words of the occlusion prepass.
- UV pairs are host-supplied per chunk in index order. The host would need
  the sorted survivor list first and would then send UVs for survivors only.
- The 512-frame hash gate, not this probe, decides correctness.

**Estimate, not measurement.** Chunks of 32 sorted survivors would be about
36 per frame instead of 85, which removes transactions the probe still pays
for, and the sorted list adds about 1,150 words of wire. Neither is priced
here; the measured figures are the probe's, not a prediction of the product.
No physical-Falcon figure exists; 2.7a predicts the packet stage carries more
of the hardware frame than of the emulated one, which would make this worth
more there, not less.

**Reproduction.**

```sh
make trex_m68030 trex_m68030_stream_probe
python3 tools/measure_frames.py TREX/m68030/trex_stream.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/stream-ahead-ce \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 1500
cp TREX/m68030/trex_stream.tos hatari_runs/stream_naive.tos
python3 tools/patch_data_flag.py hatari_runs/stream_naive.tos \
  TREX/m68030/build/trex_stream.lst stream_fetch_ahead 0 1
```

### 4.1f Draw-order pipeline: built, byte-identical, -58 / -62 ms (2026-11-18)

**Status: the default pipeline since section 4.1g.** The "opt-in" wording, the
`make trex_m68030_ordered` target and the `TREXORD.LOD` name below describe
the state in which it was first measured as a variant; 4.1g has the current
build targets and file names. The mechanism, protocol and measurements stand.

4.1e measured what drawing during the packet stage would be worth if records
arrived in painter's order. This is that pipeline, built. It is **opt-in**
(`make trex_m68030_ordered`: `trex_ordered.tos` with `TREXORD.LOD`); the
default executable and the default DSP image are byte-identical to before
(SHA256 `d002e5c6...9b40` and `14789e0a...5859`), as are the SSI pipeline,
incremental-prestep and stream-probe builds.

**The split of work.** The DSP does not sort. Sorting needs a list the DSP has
no room for, and the host already owns an exact, cheap sort: its Ordering
Table. So the order is produced in three steps.

1. **Keys.** Command 10 of the `ORDERED=1` image walks the prelight table the
   FINISH window just produced and sends, for every surviving triangle in
   ascending global order, one word `bucket<<12 | global number`. The bucket
   is `gpu_submit_ot`'s rule applied to the average-Z key the records carry:
   the 24-bit key as unsigned, shifted right by `OT_KEY_SHIFT`, saturated at
   `OT_LENGTH-1`. A word with bit 23 set ends the list. The host port paces
   the loop, so the walk hides behind the transfer.
2. **Sort.** `order_fetch_and_sort` links each survivor at the head of its
   bucket and then walks the buckets far to near into `order_list`. That is
   `gpu_submit_ot` followed by `gpu_rasterize_ot`'s walk, on the same keys in
   the same submission order, so the within-bucket LIFO order is reproduced
   by construction.
3. **Listed build.** Each `BUILD_TRIANGLES` chunk names its triangles: after
   the unchanged count and position words come three words per triangle --
   its global number, then its two packed UV words. The DSP reloads the
   resident index triple by that number (`prepass_load_triangle`), reads the
   prelight word by that number, and builds the unchanged eighteen-word
   record. Records therefore arrive in draw order, and 4.1e's stream
   machinery draws them as they arrive, fetching ahead while the DSP works.

**Protocol and buffer ownership.**

- Command 10 has no mode word in this image and no fixed reply length. It
  must be sent after the FINISH acknowledgement, which is when the prelight
  table is final; it does not modify the table or the projected vertices.
- A chunk is `3 + 3*count` words out instead of `3 + 2*count`. The second
  header word is the chunk's position in the draw list; the DSP ignores it.
  Chunks carry survivors only, so a frame is about 36 chunks instead of 85
  and no chunk is empty.
- The record keeps its chunk-local index in w0. The host turns it into the
  global triangle number through `order_list` at the chunk's position; A4
  carries that base through the unpack, which keeps the direct unpack body at
  exactly 256 bytes.
- DSP: `chunk_ids`, 32 words at `shade_cache_end`, holds the chunk's global
  numbers; it lies in the words between the normal-light cache and the
  retired prepass masks and is live only during BUILD. R3 is the cursor over
  it, stepped by `triangle_advance`; R2 is reloaded per triangle; R0 is
  scratch for the prelight read. The occlusion prepass is not assembled
  (`NOPREPASS`), the image ends at **P:`$07EF`**, 464 words below `$09BF`.
- Host: `order_list` is 2,724 words. The Ordering Table and its node buffer
  are reused for the sort; the walk clears the buckets it visits and
  `gpu_clear_ot` clears the table every frame as before.
- The host image loads `TREXORD.LOD` and no other name, because neither side
  can drive the other's default counterpart.

**Not available in this build:** the span validator's copy path, the
occlusion prepass, the SSI pipeline (assembly errors for the last two) and the
no-DSP host fallback, which still expects the Ordering Table walk.

**Validation.** All **512 frame hashes** of the choreography and the moving
hold match the default build's, the frame-100 checkpoint is
`d89958b3...3d16` on both profiles, and every 265-frame run writes
9,049,666 pixels and ends with 1,149 packets. The hash run ends at 1,222
survivors. The DOS assembler reports 0 errors and 0 warnings for both
configurations.

**Measured**, identical 265-frame diagnostic prefixes, Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected
32 MHz DSP, 4 MiB ST RAM. Raw counters and input hashes are in
[`docs/performance/ordered-2026-11-18.json`](docs/performance/ordered-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings, and the two
profiles must not be mixed.

| Build | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Default | 599.70 ms / 1.668 FPS | 425.68 ms / 2.349 FPS |
| 4.1e probe, fetch ahead (wrong order) | 553.40 ms / 1.807 FPS | 373.47 ms / 2.678 FPS |
| Draw-order pipeline, 258-byte unpack body | 543.76 ms / 1.839 FPS | 366.09 ms / 2.732 FPS |
| **Draw-order pipeline** | **541.45 ms / 1.847 FPS** | **364.17 ms / 2.746 FPS** |

That is **-58.2 ms and +10.8% FPS** on the cycle-exact profile and
**-61.5 ms and +16.9% FPS** on the MMU ledger, at a byte-identical picture.
As in 4.1e the stage timers are not comparable one for one: the packet stage
contains the drawing done while chunks are fetched (160.7 / 155.9 ms) and the
raster stage only what is drawn after the next animation is sent
(350.3 / 180.0 ms); Ordering Table insertion is gone.

It beats its own ceiling probe by 11.9 and 9.3 ms, because the probe still
paid for 85 index-order chunks and the UV words of culled triangles. Bringing
the unpack body back from 258 to 256 bytes is worth 2.3 and 1.9 ms on its own,
which is 3.9's rule once more.

**Open.**

- No physical-Falcon timing. 2.7a predicts the packet stage is a larger share
  of the hardware frame, which would make this worth more there; that is a
  prediction.
- Whether to make it the default: **done, section 4.1g.**
- The key word could carry the record's average-Z key, which would let w1
  leave the record; `make_triangle_zkey` now runs twice per survivor.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030 trex_m68030_ordered
python3 tools/measure_frames.py TREX/m68030/trex_ordered.tos \
  TREX/m68030/TREXORD.LOD hatari_runs/ordered-ce --dsp-name TREXORD.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 1500
```

For the hash gate assemble the host with `-DTREX_ORDERED -DTREX_FRAME_HASH`,
run it with `--frames 512` against the same image and compare `frmhash.res`
with the default hash build's.

### 4.1g The draw-order pipeline is the default (2026-11-18)

4.1f's pipeline is now what `make trex_m68030`, `make trex_release` and the
packages build. This section records what the switch changed and what the
defaults measure.

**Status: superseded as the default by section 7.4h,** which adds the span
stream of 7.4g on top of this pipeline. What this section calls the default
is now the plain draw-order pair, `make trex_m68030_plain` (`-DTREX_PLAIN_ORDER`,
`TREXORDR.LOD`); its host is this section's default executable except for the
file name, and its image is byte-identical to the one tracked here.

**What "default" means now.**

- **Host.** `trex_m68030.s` selects the draw-order pipeline unless
  `-DTREX_LEGACY_OT` is given or a variant that depends on the old protocol is
  being built. Those variants select the legacy pipeline themselves:
  `TREX_SSI_PIPELINE`, `TREX_PREPASS`, `TREX_PHASEPROBE`, `TREX_SSI_DMA`,
  `TREX_SSI_LOOPBACK`, `TREX_SSI_HATARI`, `TREX_SSI_ROWS`, `TREX_SSI_SHADOW`,
  `TREX_OCCL` and a command-line `TREX_STREAM_PROBE` (4.1e's wrong-order
  probe, which is the legacy protocol drawn on arrival).
- **DSP.** `ORDERED=1` is the default configuration, so the tracked
  `TREX/dsp/trex_dsp.lod` is the draw-order image (P:`$07EF`) and
  `trex_dsp_cam.lod` its `OBJLIGHTS=0` counterpart (P:`$07DC`). `ORDERED=0`
  assembles the previous image, byte-identical to the one tracked until now
  (SHA256 `14789e0a...5859`, P:`$099E`).
- **Pairing by file name.** A legacy host loads `TREXLEGA.LOD`, never
  `trex_dsp.lod` or `TREX.LOD`; neither side can drive the other's protocol,
  and a wrong pair must fail to load instead of deadlocking on the port.
  `make trex_dsp_legacy` deploys the `ORDERED=0` image under that name and
  `make trex_m68030_legacy` builds the reference pair. The name is twelve
  characters on purpose: the legacy diagnostic executable differs from the
  previous default in exactly the eleven bytes of that string, so its code and
  data layout, and therefore every earlier baseline in this file, still
  describe it.
- **Names.** The draw path began as 4.1e's probe and carried its names. Since
  the same day its routines and cells are named for what they do --
  `stream_drain_chunks`, `stream_draw_packet`, `stream_fetch_ahead`,
  `stream_range_base`/`stream_range_count` -- and the code is assembled under
  `TREX_STREAM_DRAW`. `TREX_STREAM_PROBE` remains only as the command-line
  selector of the wrong-order probe. The rename changes no byte of any
  executable; sections 4.1e and 4.1f use the new names.
- **Release.** `TREX.TOS` no longer assembles with `-DTREX_PREPASS`: the
  default DSP image has no occlusion sweep to arm. The statement in section 2
  that the release keeps the occlusion implementation compiled in but disarmed
  describes the legacy release.
- **Frames that are not streamed.** The streaming path covers frames whose
  records unpack straight into the packets, which is every normal frame.
  `gpu_rasterize_ot` keeps its whole body and selects the per-chunk range
  resolve by a run-time flag; a frame the host fallback rebuilt
  (`stream_fallback_frame`) takes the Ordering Table path in `gpu_submit_ot`
  unchanged, and a validation frame is resolved as one range and drawn in
  buffer order.

**Measured**, identical 265-frame prefixes, Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected
32 MHz DSP, 4 MiB ST RAM. Raw counters and input hashes are in
[`docs/performance/default-2026-11-18.json`](docs/performance/default-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings, and the two
profiles must not be mixed. The release rows are the layout-identical timing
copy of 2.4e, `stats_flush_enabled` patched to 1.

| Build | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Legacy diagnostic (`TREX_LEGACY_OT`) | 599.70 ms / 1.668 FPS | 425.68 ms / 2.349 FPS |
| **Default diagnostic** | **540.89 ms / 1.849 FPS** | **363.06 ms / 2.754 FPS** |
| Legacy release (prepass compiled in, disarmed) | 597.47 ms / 1.674 FPS | 423.11 ms / 2.363 FPS |
| **Default release (`TREX.TOS`)** | **543.08 ms / 1.841 FPS** | **365.09 ms / 2.739 FPS** |

The default diagnostic is **-58.8 ms, +10.9% FPS** cycle-exact and
**-62.6 ms, +17.2% FPS** on the MMU ledger; the release is -54.4 ms (+10.0%)
and -58.0 ms (+15.9%). The legacy diagnostic reproduces the previous default
to the tick on both profiles, as an eleven-byte difference should. As in 4.1f
the stage timers of the default are not comparable one for one with the
legacy's: its packet stage contains the drawing done while chunks are fetched.

**Gates.** All **512 frame hashes** match between the default and the legacy
hash builds, and both match the reference taken before today's work. The
frame-100 checkpoint is `d89958b3...3d16` for the default and the legacy
diagnostic on both profiles; every 265-frame run writes 9,049,666 pixels and
ends with 1,149 packets. Every host variant in the Makefile assembles and
links, the SSI pipeline executable and image are byte-identical to before, the
prepass diagnostic host renders the checkpoint with the legacy image, and the
wrong-order probe still measures (370.8 ms on the MMU ledger).

**Found while checking, not introduced here -- repaired in section 3.15.** The
non-direct record path was broken in the legacy build as well: with `direct_unpack_enabled` patched to 0,
or with `span_validate_enabled` patched to 1, both the legacy and the default
executable take a bus error before the first frame completes. 2.4m and 2.4n
already recorded that the span validator produces no completed frame; this is
the same defect seen from the copy path. It meant the default's handling of a
non-streamed frame could not be exercised at the time; 3.15 repairs the path,
runs it through the 512-frame gate in both pipelines and validates 268,823
records with no mismatch. The protocol-failure fallback proper still has no
forced test.

**Not measured.** No physical Falcon has run this pipeline. The hardware
packages (`fps_package`, `prof_package`) now carry it, so the next hardware
run measures it; `make trex_m68030_legacy` and the legacy release flags
provide the A/B partner.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030 trex_m68030_legacy trex_release
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/default-ce \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 1500
python3 tools/measure_frames.py TREX/m68030/trex_legacy.tos \
  TREX/m68030/TREXLEGA.LOD hatari_runs/legacy-ce --dsp-name TREXLEGA.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 1500
```

### 4.2 DSP memory layout and the Falcon P/X/Y overlay

The current X layout has two mutually exclusive owners above the resident
arrays. BUILD uses the chunk UV/output buffers, paired light vectors and the
normal-light cache; the optional prepass first overlays that whole tail with
its order list, then leaves only the masks/kill/status region live while BUILD
runs:

| Range | Words | BUILD owner |
|---|---:|---|
| `X:$0040-$0043` | 4 | command and translation |
| `X:$0044-$1063` | 4,128 | static base vertices |
| `X:$1064-$25E3` | 5,504 | object/camera pose, then projected vertices in place |
| `X:$25E4-$2BC5` | 1,506 | X half of the corner-normal table, two packed words per normal (2.4k) |
| `X:$2BC6-$3669` | 2,724 | `prelight_table`, one lighting word per triangle by global index (2.4k) |
| `X:$366A-$39DE` | 885 | spare; an explicit pad pins the chunk buffers where they were |
| `X:$39DF-$3A1E` | 64 | one chunk's packed UV pairs |
| `X:$3A1F-$3C5E` | 576 | 32 survivor records at 18 words each |
| `X:$3C5F-$3C70` | 18 | paired direct-light vectors |
| `X:$3C71-$3DF0` | 384 | 128 tag/red/green normal-light cache entries |

The prepass view is `X:$39DF-$3F15` order list (1,335 words),
`X:$3F16-$3F85` masks (112), `X:$3F86-$3FF7` kill bitmap (114), and
`X:$3FF8-$3FFF` status (8). The normal-light cache ends 293 words before the
masks and is invalidated only after the prepass releases the order overlay.
The latest run still reports 16,040 free X words and 16,127 free Y words from
the Falcon DSP system before the frontend's explicit reservations.

The resident index and normal arrays live in Y memory — and their placement is
constrained by a hardware detail that is easy to miss. The Falcon wires one
32K-word external SRAM into all three DSP address spaces. Only the low
addresses are on-chip:

| Space | On-chip | External mapping |
|---|---|---|
| P | `$0000-$01FF` | `$0200-$7FFF` -> external word `address` |
| X | `$0000-$00FF` | `$0100-$3FFF` -> external word `address + $4000` |
| Y | `$0000-$00FF` | `$0100-$3FFF` -> external word `address` |

So `Y:$0200` upwards is physically the same memory as `P:$0200` upwards, which
is where a DSP program larger than 512 words keeps its own code. Placing a
resident array at the bottom of external Y overwrites executable P words.

Both arrays therefore start above the program. The tracked LOD's first free P
address is currently **`P:$09A7`** (2.4k; `$0996` before it, `$094D` before
2.4f's window-capacity probe added 44 words for its burn loop and hook, and
`$0979` before 2.4i's normal-light cache). The current exact map is:

| Array | Range | Words |
|---|---|---:|
| `triangle_indices` | `Y:$09C0-$29AB` | 8,172 (2,724 × 3 packed words) |
| `corner_normals_y` | `Y:$29AC-$3FFD` | 5,714 (2,857 × 2 packed words, 2.4k) |

`Y:$09C0` leaves **33** external words (`$099F-$09BF`) free above the default
build for code growth. That is the shipping configuration (SSIPROBE=0,
WINPROBE=0, PIOBURST=0, PREPASSDIAG=0, OBJLIGHTS=1, PRELIGHT=1); the SSI
bring-up build (SSIPROBE=1, WINPROBE=0, PIOBURST=0, PREPASSDIAG=0,
OBJLIGHTS=0, PRELIGHT=0) ends at `$09B0` with 15 words free: carrying the
103-word transport probe costs it object-space lighting and the prelight
pass, neither of which it exercises. The frontend reserves 16,120 Y words
through `Y:$3EF7`, so only four reserved words remain above `face_normals`.

The remaining 753 corner normals are the X-bank allocation above. The
on-chip scalar/counter block ends at `Y:$00DE`; `Y:$0100-$01FF` remains
deliberately unused because the available Falcon mapping descriptions
disagree about it. X memory is unaffected by the P/Y overlay: its external
portion maps to `P:$4000-$7FFF`, which no realistic program size reaches.

The two Y arrays use 13,886 words. That is why the index list is packed at
three words per triangle carrying six fields: the unpacked six-word form would
need 16,344 and does not fit in the P/Y window.

Anything that grows the DSP program past `P:$09BF` silently corrupts the first
triangle indices instead of failing to assemble. Check the first free P
address in the LOD after adding DSP code:

```bash
tr -d '\r' < TREX/dsp/trex_dsp.lod | awk '/^_DATA P 0040/{f=1;next} /^_/{f=0} f{n+=NF} END{printf "first free P address: $%X\n", 64+n}'
```

**Corrected 2026-11-18.** The form documented until then, `awk ...
f{n+=NF} END{... 0x40+n}`, is wrong twice on macOS awk: the LOD has CRLF
line endings, so every line's trailing CR counted as one more word (295
phantom words in the tracked image), and BSD awk reads `0x40` in program
text as 0, so the `$40` start was never added. On the tracked image it
printed `$A5D`, past the ceiling, for a program that ends at `P:$0975`
(listing and an exact parse agree: first free `$976`). The form above gives
`$976`; the listing's last `P:` address is the cross-check.

**A second ceiling: TOS 4.02's `Dsp_LoadProg` size limit (2026-11-19).**
Independent of the P/Y overlay, TOS refuses an image that is too large *in
total*. Bisected in Hatari with a probe that runs `Dsp_Lock`, `Dsp_Reserve`
and `Dsp_LoadProg` and records the return codes (7.4i): an image of 2,720
data words in 8 `_DATA` blocks loads (return 0), 2,725 words in 8 blocks
returns -1. Both fit the rule **3 x (data words + blocks) <= 8,192 bytes**
(2,728 x 3 = 8,184 loads, 2,733 x 3 = 8,199 fails). The host's own load
buffer plays no part: the probe passed 12,288 bytes, and `Dsp_Lock` and
`Dsp_Reserve` succeeded in every case. The data words count every block,
X and Y included -- a preloaded X table costs as much as code. The
failure is silent in this program: `dsp_open` clears `dsp_state`, the run
renders nothing and still completes its frame count, so **a run whose
`dsp_state` is 0 or whose pixel count is 0 measured nothing**. The tracked
default image carries 2,358 P words plus its Y data, well inside the
limit.

Extents measured from the assembled images on 2026-11-20:

| Image | Last P word | Free below `$09BF` |
|---|---|---:|
| Shipping default (`ORDERED`, `SPANSTREAM`, tracked `trex_dsp.lod`) | `P:$0975` | 74 words |
| 640×400 `TREXHIRS.LOD` | `P:$09B4` | 11 words |
| Backdrop `TREXBGND.LOD` | `P:$099D` | 34 words |

The history below is that of the legacy index-order image (`ORDERED=0`),
which ends at `P:$099E`, leaving 33 words `$099F-$09BF` before
`triangle_indices`: the normal-cache build ended at `P:$091E`, section
7.4b's `CMD_SSI_STREAM` transport probe added 103 words, section 2.4j's
`CMD_PIO_BURST` calibration burst and adopted object-space lighting took the
rest to `P:$09B1`, and 2.4k's prelight pass spent 66 words after retiring
the window probe and the prepass counters (74) from the default build. The complete
animation-pose/transform/projection stage is 2.5% of the current frame. It is
already DSP-side except for XYZ16 expansion and programmed-I/O transport; the
remaining measured DSP lever was repeated per-corner lighting, which 2.4i now
caches. The two large remaining stages are mixed DSP/host packet construction
and the M68030 framebuffer path. Section 2.4n returns eight program words by
constructing exact span numerators with MPY and parallel divisor loads.

### 4.3 Extracted PS1 morph animation and choreography — active

The fixed-camera trail uses the extracted walking poses and face morphs with
its own locomotion and framing. The current build is described in
[6.6d](#66d-eye-level-trail-and-turning-morphs).

The original Demo One animation has now been extracted by
[`TREX/disassembly/extract_trex_animation.py`](TREX/disassembly/extract_trex_animation.py)
into [`TREX/model/trex_animation.bin`](TREX/model/trex_animation.bin), with a
machine-readable audit trail in
[`TREX/model/trex_animation.json`](TREX/model/trex_animation.json). Extraction
facts, distinct from the Hatari timing measurements below:

- the PS1 data contains nine Q12-weighted morph targets and 6,993 delta
  vertices (56,056 bytes in the original padded block),
- its automatic sequence renders 274 weight frames (counter 0 through
  `0x111` inclusive),
- autoplay uses targets 0, 1, 2, 3, 5, 6, 7 and 8; target 4 is inactive,
- exact target-0..3 evaluation deduplicates to 46 complete gait-delta poses,
  each `1,376 * 3 * 2 = 8,256` bytes,
- targets 5, 6, 7 and 8 remain sparse (147, 557, 12 and 557 vertices), and
- TANM v2 is 444,416 bytes, including full weights, 274 64-byte choreography
  records and all gait poses.

**Corrected 2026-12-23** (1.5, against the original's own pictures): the
extraction swapped the response curves of channels 8 and 9 (8 is 24-tap, 9 is
12-tap) and took matrix and translation from the same moment, where the original
takes the matrix from before the step. Its closest approach is z = -4804; the
original's is -6989. The older builds keep this file, the release does not use it.

The Falcon consumes this file directly. The M68030 selects the 64-byte record,
converts its Q12 matrix to Q1.23, folds the fixed PS1 viewpoint `(0,0,2000)`
into the translation, and transports native host-port words. It performs no
per-vertex morph multiplication or matrix arithmetic. The DSP first expands
base+gait into the existing camera array, applies every non-zero sparse target
with the original signed Q12 weight, then transforms and projects that array
in place. Target 0-3 products are exact offline extraction work, not M68030
runtime work.

The active protocol sends 4,159 input words for a frame with no sparse target:
21 BEGIN words, three gait chunks totalling 4,137 words, and one FINISH word.
Across all 274 records the measured-from-data transport model is 4,933.4 input
words per frame on average; the maximum is 7,557 words at frame 184. This is
an exact count from the generated choreography, not a timed throughput claim.
Target 7 is active in 121 frames, target 5 in 66, target 6 in 58, and target 8
in 48. Each sub-transaction is acknowledged and bounded at 512 vertices.

The M68030 transfer buffer is deliberately overallocated by 65,535 bytes and
the active window is aligned to a 64-KiB boundary. This is a defensive response
to the TOS 4.02 `Dsp_BlkUnpacked` source-walk failure observed when a long
animation transaction crossed that boundary in Hatari; the smaller raw-XYZ
chunks also keep the DSP receiver responsive. This behavior is not yet
confirmed on physical Falcon hardware.

The linked TOS image currently reports 7,710 text bytes, 1,139,170 data bytes
and 1,187,360 BSS bytes: 2,334,240 bytes of program image plus BSS before TOS
runtime overhead. The complete player boots and runs in Hatari's 4 MB Falcon
configuration. This is an emulator validation of the memory budget, not a
physical-machine measurement.

The choreography is exact through frame 273: matrices, translation, morph
weights, gait pose, active mask, audio-volume state and the automatic-to-
interactive flag are preserved. The Falcon player does not implement the
original interactive controller entered after autoplay; it holds on frame 273
instead -- the source's own control-handoff point, already at rest after the
scripted 253-273 deceleration -- rather than cutting back to frame 0's distant
opening shot (section 4.3a). Audio volume is retained as state but no
sample/audio backend consumes it yet.

#### 4.3a The held state: four deliberate extensions

Frames past 273 have no source to be faithful to, so four frontend additions
keep the held frame from looking frozen or badly framed. Each replays real
extracted data or a value computed from the mesh; none invents motion:

- `gait_hold_index` continues the 32-pose gait loop (poses 14-45) that frames
  46-273 already replay seven times over, so the legs and tail keep walking.
- `y_spin_index` steps a 120-entry offline table of `Ry(-n*3 degrees) . M273`
  matrices, so the object keeps turning slowly about its vertical axis.
- `head_turn_hold_frame` replays frames 145-229 -- targets 6 and 8, the head's
  left-then-right turn -- on an 85-frame loop: both weights are back at 0 by
  frame 229 and the source plays the gesture once, during the approach. 145
  is the last frame both still read 0, so the loop seam has no pop. Target
  5's head tilt stays at its frame-273 value: it ramps up in the same window
  but never returns to 0, so looping it would pop.
- Framing: `HOLD_EXTRA_DISTANCE` (15,000 units) pushes the camera back and
  `HOLD_PIVOT_Z` (1,400) moves the turntable's effective rotation centre from
  the model origin to the head/neck region, both eased in over
  `HOLD_DISTANCE_RAMP_FRAMES` (30) held frames so that reaching frame 273
  does not pop. The distance is needed because the turntable turns the
  animal broadside: the base mesh is 4,716 units wide against 25,314 long
  (read from `trex.tmd`), so a quarter turn shows a silhouette over five
  times wider than the frontal close-up `PS1_VIEWPOINT_Z` was framed for.
  The pivot is data-derived: the brow vertices 78-89 have their centroid at
  Z=1,389. 15,000 is a compromise chosen on request: holding even the thin
  tail tip on screen at every angle would take roughly 64,000 (computed, not
  captured) and shrink the animal far more than asked for.

The pivot lock is a per-step translation correction in `dsp_set_frame`. The
DSP forms `camera = T + M.v` with rows 0 and 1 as sent, row 2 negated and
`T.z = PS1_VIEWPOINT_Z - tz`, so the X word gains
`(M273_R02 - R02) * 1400 / 4096` and the Z word **loses**
`(M273_R22 - R22) * 1400 / 4096`; both are exactly zero at step 0, whose
matrix is M273's own. That replaces the X-only recentring the turntable used
before, which followed the source's frames 253-273 (X translation tracking the
row0-col2 entry almost one-for-one) and so held whatever point that implied
rather than the head. Computed from frame 273's record (`T = (-1556, 0,
-17655)`) and the 120-step table with the 68030's truncating arithmetic, the
pivot's camera Z stays within 40,361-40,363 units and its screen X at 81.3 px
for the whole turn -- an exact-arithmetic check, not a capture. The pivot sits
left of centre because that is where frame 273 leaves the head, and the body
swings around it.

**Provenance.** The head-turn loop and the framing were written on 2026-08-07
in f030dsp3d after this repository had been extracted, and never merged
there; they survive on its `local/master` branch (`5d77071`, `aea98f0`). The
port corrects one sign: that version added the Z correction, which let the
pivot's depth swing by 5,593 units over a turn (same computation) instead of
holding it. Its screen-coverage figures were also taken at the old 300x224
render target, so the captures below supersede them.

**Captures.** Hatari Falcon harness with the `measure` target's flags (TOS
4.02, 4 MB ST-RAM, DSP emulation), `fb.res` of the 240x224 render window at
each frame -- emulator output, not physical-Falcon captures. "Before" is the
build without the head-turn loop and the framing (`612b50c`); lit is the
share of non-black pixels, and the edge counts are lit pixels in the first
column, the last column and the bottom row. Frame F shows turntable step
F-273, and the ramp is complete from frame 303:

| Frame | Step | Before: lit | left/right/bottom | After: lit | left/right/bottom |
|---:|---:|---:|---|---:|---|
| 274 | 1 | 51.39% | 0/0/75 | 49.75% | 0/0/74 |
| 288 | 15 | 64.43% | 96/161/137 | 41.98% | 0/157/22 |
| 303 | 30 (broadside) | 68.39% | 92/188/181 | 32.37% | 0/157/3 |
| 318 | 45 | 67.22% | 0/224/197 | 44.55% | 0/73/65 |
| 333 | 60 | 67.08% | 224/0/194 | 20.10% | 151/0/44 |
| 363 | 90 | 62.15% | 162/94/73 | 14.04% | 94/0/0 |

Before, every held frame past the first is a close-up of the flank that
fills 62-68% of the screen and is cut on two or three edges. After, the
animal is pulled back and the head/neck point holds its screen position
throughout. Up to the three-quarter view (frame 318) only the tail and, at
some angles, the feet leave the frame. On the far side of the turn the body
itself does: the pivot sits left of centre, so the body swings past the left
edge (frames 333 and 363), and at frame 333 the pinned point shows the back of
the skull. The 2026-08-07 sign measured 29.88% lit at frame 303 and 36.35%
at 318, where its receding pivot makes the animal smaller.

**Gates.** Frames 0-273 are untouched: the `TREX_FRAME_HASH` sweep matches
the previous build frame for frame through 273 and differs from 274 on, and
the frame-100 checkpoint stays `d89958b3…3d16`. The armed-prepass pair
(`-DTREX_PREPASS` on the hash build) hashes identically to the ordinary one
over all 512 recorded frames -- 274 authored and 238 held, the new poses
included -- and reports arm 1 and zero prepass protocol failures.

**Layout.** Text grew by exactly 256 bytes (9,680 to 9,936), so everything after
`dsp_set_frame` -- the packet build and the whole rasterizer -- and every
data object moved by one full size of the 68030's 256-byte instruction and
data caches and kept its cache index; the data section's end padding shrank
by the same 256 bytes, so BSS starts where it did. The new BSS longs moved
the unpinned frontend state behind them (`dsp_animation_tx_ptr` through
`gpu_texture_meta_buffer`) by 12 bytes; every `cnop`-pinned block -- CLUT
pages, OT nodes, raster state, render targets, packet buffer -- kept its
address. The `measure` target's standard run (6370 VBLs, 249 frames) gives
461.6 ms/frame against 461.7 ms for the previous build in the same session,
rasterizer 264.3 ms in both and DSP set_frame +0.3 ms from the added hold
tests, so the section 2 baseline stands. The exact 256-byte growth is a
coincidence of this change and plausibly why nothing moved; by section 2.1
it is no evidence that other edits of this size are layout-neutral. The held
frames' own cost was not timed: hash builds cannot be, and the standard
prefix ends before frame 273.

### 4.4 Shading: the source light model, per corner — implemented (Gouraud default)

**Corrected 2026-12-23:** the vectors used here for lights 1 and 2 are not the
original's. It has (-576,2884,2884), (-724,1812,3624) and (795,-795,-3976) in
1/4096, and it mirrors nothing, while this path's picture is mirrored. The
release uses the original's light (1.5); this section is the older builds'.

The Falcon path dots a surface normal against the three lights Demo One's own
setup routine installs, each clamped separately so a face turned away from one
light gets nothing from it instead of darkening the others. Two sums come out
of that, one over the red-scaled and one over the green-scaled vectors (green
equals blue for every light and for the ambient in this scene), and they carry
both pieces the renderer needs:

- the **brightness level**, from the luminance of the direct term alone, so the
  ambient floor does not eat the bottom of the sixteen-step range, and
- the **tint class**, from the R/G ratio of the face's own light colour, as
  three threshold comparisons rather than a division: R is halved and the
  thresholds are stored halved, which keeps both operands inside 1.23.

Which normal this runs against, and how many times, is what has since changed.
`gouraud_enabled` defaults to 1 (`TREX/m68030/trex_m68030.s`), and in that
configuration the DSP runs the pass above once per TRIANGLE CORNER, against
that corner's own PS1 vertex normal (`shade_corner_loop` inside
`make_triangle_shade`, `TREX/dsp/trex_dsp.asm`) — not once per face against a
single shared normal. Section 4.4a is the memory and protocol split that put a
corner's own normal within reach at all; this section remains the light model
and CLUT-bank derivation both the corner pass and its pre-Gouraud predecessor
share. Each corner's two clamped channel sums contribute exactly one third to
a running total (`shade_acc_r`/`shade_acc_g`); that mean, quantized through the
same brightness formula above, is the record's single tint-class-and-mean-level
word (`triangle_shade`) — thirds keep every intermediate below the saturation
limit the next paragraph describes, and they make the accumulator the corner
mean without a separate division afterward. Tint class is derived from that
same corner-mean sum, exactly as it was for a single face normal: colour class
is not interpolated across a triangle, only brightness is. Each corner's OWN
quantized level survives too, in `corner_levels`, for the span interpolation
section 4.4a describes.

Each channel sum has to saturate before it is stored, and that is not a
formality: the vectors are normalised on luminance, the key light is redder
than its own luminance, and a face pointing straight at it reaches 1.09 in red.
Keeping only the accumulator's high longword drops the extension byte and wraps
that to -0.91, which puts the brightest faces in the darkest bank -- a shadow
exactly where the light is strongest, on the flat patches of the snout and brow.
Saturating is also what the PS1 does, which clamps every colour channel to 255.
The bug cost 988 pixels of the frame-100 image, every one of them too dark.

The record carries `tint<<4 | level` in a six-bit field, and the host holds
`SHADE_TINTS * SHADE_LEVELS` = 64 preshaded CLUT banks per texture page instead
of 16. The pixel loop is untouched — it looks up one longword in a bank, and
which bank that is now encodes colour as well as brightness. Measured at equal
frame counts the whole change is free: 482.8 ms before, 482.5 ms after. It is
paid for in RAM, where the preshaded CLUTs grow from 98 KB to 393 KB and the
program from 2.34 MB to 2.64 MB.

The bank table is a fit, not a hand-tuned ramp. For every (tint, level) cell it
holds the median actual colour of the faces that land there under the source
light model, taken over every eighth choreography frame; the class boundaries
are the quartiles of the R/G distribution over the same population (1.378,
1.529, 1.649). Level 0 of each class sits near the PS1 ambient
(0.333, 0.200, 0.200) — warm and clearly red, which is what an unlit face is
left with — and red saturates towards the top of each class, so highlights come
out near neutral exactly as the PS1's per-channel clamp makes them.

One deliberate deviation: the fitted table renders warmer than the source model
implies, because the faces covering the most pixels are the ones facing the
camera, and the camera-facing light is the pink key. Feeding the medians
straight through measures R/G 2.20 in the image against 1.85 for a single
average ramp. The banks are therefore calibrated by a constant factor on the
green and blue channels so the image mean lands at 1.82, which keeps the
per-face variation — white-lit faces come out genuinely neutral, at a 10%
quantile of 1.39 against the single ramp's 1.50 — while matching the overall
warmth that was chosen by eye. Anyone reproducing the source exactly should
drop that factor.

Per-corner Gouraud shading — the light model above, evaluated at each corner
and interpolated down the two edge chains as the span rasterizer walks them —
is what ships by default. It is not the source's per-pixel Gouraud: what is
interpolated is a scalar brightness LEVEL that selects among the CLUT banks
above, once per span ROW, not a continuously-varying RGB colour sampled every
pixel — smooth down the model, flat across any one scanline. Section 4.4a has
the split that made per-corner lighting possible and the two places the
shipped protocol departs from the plan it followed; section 4.4b has what the
remaining, source-exact per-pixel tier would cost. The single-normal-per-face
path above remains selectable for direct comparison and regression
(`gouraud_enabled=0`, 520.4 ms / 1.92 FPS on the same binary — section 2).

#### 4.4c Direct-light X cache and paired dot pipeline — implemented

The 18 direct-light words remain in their canonical compact Y-memory packet
block (`light_direction`): this change does not alter the host protocol,
light order, fixed-point values, or span-record format. Once per completed
frame, `cache_light_directions_x` copies those words to the phase-local
`X:$3C5F-$3C70` cache. For an armed frame the copy is deliberately after
`prepass_run`, because the location is the no-longer-needed tail of
`prepass_order`; for the no-prepass `SET_FRAME` path it follows projection.
The diagnostic `CMD_PREPASS` run-now path performs that same post-prepass
refresh before acknowledging the command.
It is above the maximum `triangle_out` extent and below `prepass_scratch`, so
it does not change the allocation or ownership of the kill bitmap/status
window.

`make_triangle_shade` now reads each light component through R0/X into X0 and
the matching camera-normal component through R4/Y into Y0 in one parallel XY
move on each multiply/accumulate. The dot product is unchanged because the
two fractional operands are commutative; its existing rounding and per-light
clamp remain in the same order. This is an instruction-scheduling change, not
a measured frame-time result: no Hatari or physical-Falcon timing is recorded
for it yet.

Assembly verification for this revision is 0 errors and 0 warnings. The
assembled P extent is `P:$098C` (2,381 words from `$0040`), leaving
`P:$098D-$09BF` (51 words) before the resident Y indices. That is an
assembled-layout result, not a speed measurement.

A Hatari 2.6.1/TOS 4.02 smoke run on 2026-08-13 used the rebuilt
`trex_prepass.tos`, DSP emulation and 4 MB ST-RAM for 1,800 VBLs. It completed
28 frames with the DSP open and stream-ready, normal data loaded, 1,071 DSP
packets/OT primitives and 154,396 raster pixels; the prepass protocol-failure
counter was zero. Arm mode 1 runs the prepass inside `FINISH`, so its separate
host-timed run counter and time are expected to remain zero in this capture.

A second, temporary arm-mode-2 copy of the same host binary exercised the
explicit `CMD_PREPASS` run-now path for 1,800 VBLs: 24 frames made 24 runs,
with 1,097 last/1,100 maximum survivors, zero overflow and zero protocol
failures. This directly covers the post-run cache refresh. These are
control-path smoke tests only, not framebuffer-equivalence checks or timing
results.

Section 2.4i extends this phase-local block with a second cache at
`X:$3C71-$3DF0`: 128 exact normal-index tags and two clamped direct-light sums
per entry. It reuses a rotated/lit normal across triangle corners while
leaving the triangle-specific depth MPY/RND and every downstream quantizer in
place. Unlike the original paired-load scheduling change above, this extension
has a corrected-clock fixed-prefix measurement: -7.7 ms in the mixed
DSP/packet stage and -7.6 ms/frame overall at byte-identical diagnostic output.

The raw TMD and setup routine `0x80127764` establish a different source
contract:

- all 2,724 triangles carry three normal indices; 3,609 of the 3,610 Q12
  normals are referenced,
- 2,588 mode-`0x34` triangles are textured Gouraud and 136 mode-`0x30`
  triangles are untextured Gouraud,
- the untextured base colours are `(255,230,110)` for 120 primitives and
  `(35,30,0)` for 16 — the current diagnostic flat colours are not source
  colours,
- three lights use directions/colours `(20,-100,-100)/(255,144,144)`,
  `(20,-50,128)/(128,128,128)`, and `(-20,100,20)/(128,128,128)`, and
- ambient RGB is Q12 `(0x555,0x333,0x333)`.

These are extraction facts validated into `trex_animation.json`. The lights,
their intensities, the ambient and the untextured base colours are all in the
renderer now. The colours needed a detour: the O3D gives every polygon the same
material word `0x0020`, so it cannot separate the two groups, and the two files
order the same 2,724 triangles differently. `tools/o3d2facecolors.js` therefore
matches them on the vertex-index set and writes one Falcon RGB555X word per
polygon in O3D order, which the packet builder puts where the material used to
sit. The eyes are the PS1's own yellow and near-black again instead of a
diagnostic green that, on a head twenty pixels tall, was the most conspicuous
thing in the frame.

What is still missing is per-corner COLOUR, not per-corner brightness: exact
rendering needs three corner RGB values, interpolated and multiplied against
the texel every pixel, while the wire record carries one flat tint class plus
an interpolated brightness level. Section 4.4b has the cost of closing that
gap and why it remains unbuilt.

Keeping all exact source data resident did not fit the P/Y layout on its own:
the 3,610 normals alone need 10,830 DSP words, and packing the six vertex/
normal indices of each triangle into three words gives another 8,172, against
13,888 words in the complete `$09C0-$3FFF` window. Section 4.4a is the split
that resolved this, and it shipped — it is what makes the per-corner pass
above possible at all. Per-pixel RGB modulation, the source-exact tier this
section's own extraction facts describe below, remains a separate and larger
question, because it adds work to the pixel loop rather than the DSP; section
4.4b has that cost model.

### 4.4a The per-corner memory and protocol split — implemented

This section used to be a design proposal for keeping the PS1 Q12 corner
normals and the three-light calculation on the DSP rather than moving
lighting arithmetic back to the M68030. The split below is now the shipped
layout, verified against `TREX/dsp/trex_dsp.asm` and
`TREX/m68030/trex_m68030.s`. Three of its four points shipped as proposed;
two concrete departures from the plan are called out where they occur.

1. Each triangle's three vertex indices and three corner-normal indices pack
   into exactly three 24-bit Y words (`TRI_INDEX_BITS`/`TRI_INDEX_MASK`: word
   A = v0|v1<<12, word B = v2|n0<<12, word C = n1|n2<<12) — 8,172 words for
   all 2,724 triangles, uploaded once by `CMD_LOAD_TRIANGLES`. **Done as
   proposed.**
2. The complete 3,610-entry PS1 corner-normal table is resident, split on a
   normal index rather than a triangle boundary: `corner_normals_y` holds the
   first `NORMAL_Y_COUNT` normals directly behind the now-resident
   `triangle_indices` (`Y:$09C0-$29AB`, 8,172 words) and `corner_normals_x`
   the remaining `NORMAL_X_COUNT` in the X allocation the resident UV pairs
   used to occupy. **Done as proposed** at three words per normal -- 1,905 in
   Y (5,715 words, `Y:$29AC-$3FFE`, 13,887 of the window's 13,888 words) and
   1,705 in X (5,115 words, `X:$25E4-$39DE`, the displaced allocation
   exactly). Section 2.4k then packed each normal into two words and moved
   the split to 2,857 in Y (5,714 words, `Y:$29AC-$3FFD`) and 753 in X (1,506
   words, `X:$25E4-$2BC5`), freeing 3,610 X words for the prelight table.
   This layout does not
   depend on which mesh LOD is linked in — the corner-normal table's size
   comes from the source TMD, not from how many triangles the decimated mesh
   keeps; `triangle_indices` is sized for the full 2,724-triangle mesh and a
   smaller LOD simply leaves its tail unused (`TREX/dsp/trex_dsp.asm`, the
   occlusion-prepass allocation comment).
3. Cull and sort still happen on the DSP first, exactly as proposed. **First
   departure from the plan:** UV was proposed as a survivors-only stream —
   "stream the two packed static UV words only for survivors, after their
   identities are known." What shipped instead sends UV for the WHOLE chunk:
   `CMD_BUILD_TRIANGLES` receives the chunk's UV pairs, two packed words per
   triangle, immediately after its (count, base) header — before
   `make_triangle_area`'s backface/zero-area cull has run on a single one of
   them. At the measured 27% survival rate (section 4.1a), roughly three
   quarters of that UV traffic is for triangles the DSP is about to discard.
   Section 2 folds this into the "~32 ms" corner-lighting protocol cost as
   "chunk UV shipping" rather than accounting for the waste separately, so it
   is real but not separately measured.
4. The DSP reproduces the three source lights plus ambient once per corner
   (`shade_corner_loop` inside `make_triangle_shade`), as proposed. **Second
   departure from the plan:** it does not calculate RGB edge/span gradients.
   It quantizes each corner's own brightness level — the same 0..15 Lambert
   quantization the flat path always used — into `corner_levels`, and
   `make_triangle_span` derives the wire record's `dlvl_dx`/`dlvl_up`/
   `dlvl_low` from those three levels with the identical barycentric formula
   already used for the UV gradients (`span_dldx`, `span_dll_up`,
   `span_dll_low`). The wire carries a scalar brightness per corner, not a
   colour — the cheaper "interpolated bank index" tier section 4.4b costed
   as an alternative to true RGB, not the RGB-gradient design this point
   originally proposed.

One field is worth flagging precisely because it looks unfinished, and is:
`dlvl_dx` (w15 on the wire) is computed by `make_triangle_span` and travels on
every record, but `rasterize_packet` never reads it back — the row loop only
consumes `raster_dlvl` (whichever of `dlvl_up`/`dlvl_low` matches the active
half), added once per ROW, not once per pixel. That matches `gouraud_enabled`'s
own comment exactly: "smooth along Y, flat along each span." The DSP cycles
and the host-port word spent computing and shipping `dlvl_dx` are real and
currently unconsumed; the first thing that would read it is the per-pixel
(rather than per-row) interpolation section 4.4b costs and has not built.

The host remains responsible for unpacking, Ordering Table linkage and
framebuffer writes, as proposed; its lighting-side work is still limited to
gathering and transporting UV records, now for the whole chunk rather than
survivors only (point 3 above).

The output format for true per-corner COLOUR is the question this section
originally called "the harder performance question," and it is untouched by
any of the above, because none of it was built: a straightforward record
would still need roughly twelve additional words for top RGB plus three
channels of horizontal/upper/lower gradients — not the four words (one packed
level pair, three level gradients) the shipped scalar variant actually
spends. At 1,065 survivors that alone models to about 29.4 ms of additional
host-port traffic; packing those signed fixed-point fields two per word could
approximately halve the estimate, subject to a range proof and field-by-field
validation. True textured Gouraud modulation also adds per-pixel work to the
rasterizer — section 4.4b has the current cost model — so DSP lighting could
raise DSP utilization while still lowering overall frame rate. Cross-frame
pipelining or SSI result DMA should therefore be evaluated together with any
such record revision, not after it. This part of the section remains a
design proposal/cost model, not an implemented or measured path.

Before calling per-corner brightness PS1-exact, a PS1/GTE validation fixture
must still reproduce the source's operation order, saturation and
texture-colour modulation for selected primitives and choreography frames.
Unlike the span-setup record (section 4.1b), this lighting path has not been
field-validated against reference arithmetic — it shipped on visual review,
not a proven bit-exact match. A cheaper alternative for a future true-colour
pass is one packed 8-bit XYZ normal per source normal; it would fit
comfortably and avoid the UV displacement above, but is explicitly an
approximation and must be compared visually before consideration.

### 4.4b What full per-pixel RGB Gouraud would still cost, and why it remains deferred

Section 4.4a's span-level brightness interpolation is done and shipped; this
section is now only about the tier beyond it — continuous per-pixel RGB
colour, modulated against the texel, rather than an interpolated brightness
level that selects a preshaded bank. Section 3.5 is what made a cost model
possible at all: the pixel loop then measured 372.8 ms for 77,853 written
pixels per frame — **4.79 us per pixel, about 77 cycles at 16 MHz** — at the
742.7 ms epoch, before section 6.6's render-target resize and before any pass
of section 3.9's instruction-cache series. That is the baseline the table
below was charged against, so its absolute ms/FPS columns are historical, not
current; the relative shape — which fidelity tier costs how much more than
the next — is the part still worth reading.

**DSP side: effectively free.** Three corner normals instead of one face normal
is roughly 74 more instructions per triangle, about 4.6 us at 32 MHz, so
**~5 ms per frame** for 1,078 survivors. Against the ~15% DSP duty cycle of
section 2.2 that hides inside the host's own work. It does depend on the memory
plan above: the 3,610 Q12 normals need 10,830 DSP words and do not fit without
the repacking 4.4a describes.

**Wire: noticeable, containable.** At the documented 2.3 us per host-port word,
twelve extra words per survivor — start colour plus three channels of three
gradients — is **~30 ms per frame**, roughly half that if the fields are packed
two per word. Interpolating a single scalar instead needs four words, about
**10 ms**.

Both estimates above bracket what shipped rather than describing it exactly:
section 4.4a's scalar variant spends the ~5 ms DSP-side estimate on real
per-corner rotations and the four-word wire estimate on real `dlvl_*` fields,
and section 2's measured **~32 ms** corner-lighting protocol cost (rotations,
light sums, chunk UV shipping, four level divisions and the 18-word record
together) is consistent with those two component estimates plus the
whole-chunk UV shipping section 4.4a's first departure adds on top. The
twelve-word/~30 ms figures remain estimates for the true-RGB tier below,
which is still unbuilt.

**Pixel loop: this is where it is decided.**

| Variant | Per pixel | Pixel loop | Frame | FPS |
|---|---:|---:|---:|---:|
| Per-face, today | 4.79 us | 372.8 ms | 742.7 ms | 1.35 |
| Interpolated bank index | ~6.3 us | ~490 ms | ~865 ms | ~1.16 |
| RGB via modulation table | ~7.9 us | ~615 ms | ~990 ms | ~1.05 |
| RGB via MULU.W per channel | ~12.8 us | ~995 ms | ~1,350 ms | ~0.74 |

True RGB Gouraud needs three interpolation adds and three multiplies per pixel
to modulate the texel; `MULU.W` alone is 28 cycles on the 68030, so the loop
roughly triples and the frame rate halves. Interpolating the *bank index*
instead costs one add and one address calculation, because the preshaded banks
already carry brightness and colour class together — about 15% of the frame
rate for shading that is smooth across a triangle rather than flat, in this
table's model.

**The interpolated-bank-index row is no longer a model.** Section 4.4a shipped
it — `gouraud_enabled` defaults to 1 — and it cost far less than modeled here.
Measured against the pre-Gouraud build at its own epoch (section 2): the
interpolation itself is **+8.1 ms per frame**, not the ~117 ms
(490 - 372.8 ms) this row's pixel-loop estimate implied, and the flat path
stays selectable at 520.4 ms / 1.92 FPS on the same binary for direct
comparison. The gap is the row-versus-pixel granularity section 4.4a
describes: this table assumed a per-PIXEL bank recalculation — one add, one
address calculation, on every pixel — while the shipped rasterizer reselects
the bank once per span ROW from the interpolated left-chain level, and the
pixel loops are otherwise untouched (roadmap item 13). Almost none of the
modeled per-pixel cost was ever paid, because the design that shipped never
pays it per pixel at all. The two RGB rows above are the ones that still
require genuine per-pixel work, and they remain the only rows this table
still usefully estimates.

**Deferred, deliberately — though the sequencing this paragraph originally
waited on has since completed.** Mesh LOD (section 10, item 10) and the
pixel-loop optimization series (section 10, item 11 — sections 3.6 through
3.9c) were both still open when this section was first written; both are done
now, and the span-level Gouraud this section also deferred behind them
(roadmap item 13) has since shipped, in the order originally proposed. What
remains deferred is specifically the true-RGB tier. The reason is the same in
kind, though its baseline is not: it is real per-pixel work added to a loop
that the instruction-cache series (section 3.9) has since cut by more than
half on the LOD (376.8 to 180.7 ms rasterizer), so this table's absolute costs
would have to be re-derived against the current pixel loop, not assumed from
the 372.8 ms / 4.79 us figures above, before another modeling pass is worth
running. Building one binary that computes the interpolation and discards it,
exactly as this section originally suggested, remains the way to settle it —
measured, not modeled, against whichever pixel loop is current when it is
tried.

Everything in the table above except the 4.79 us is a model, not a
measurement, and the 4.79 us / 372.8 ms baseline it is charged against is
itself superseded by every rasterizer change since section 3.6. Read the
table as a cost shape, not a current forecast.

## 5. Recommended DSP offloads

### Priority 1: Triangle culling and clipping

The DSP should perform, per triangle:

- signed screen-space area,
- zero-area rejection,
- optional back-face rejection,
- near-plane rejection,
- bounding-box construction,
- framebuffer clipping, and
- a compact survivor flag/result.

This avoids creating and linking packets for triangles that cannot affect the
frame. It also reduces the number of triangles reaching the M68030 setup path.

This priority is active. The frontend calls `CMD_BUILD_TRIANGLES` and
`CMD_GET_TRIANGLES` in 32-triangle chunks; the M68030 still owns packet
construction, OT linking and rasterization. The exact state of each predicate
— this table is the authority if any prose elsewhere disagrees:

| Operation | Implemented | Enabled | Hardware-tested |
|---|---|---|---|
| Zero-area rejection | yes — sign of `area2 = dx01*dy02 - dy01*dx02` | yes | no |
| Back-face rejection | yes — `area2 >= 0` culls; negative is front-facing after the PS1 fixed-view handedness flip | yes | no |
| Near-plane rejection | any-vertex-behind rejects the whole triangle (see caveat) | yes | no |
| Near-plane **clipping** of mixed triangles | no | — | no |
| Fully off-screen rejection | yes — clipped bounding box comes out empty | yes | no |
| Partial screen clipping | via the clipped box; the rasterizer never visits off-screen pixels | yes | no |
| Clipped-box return to the host | yes — two packed words per survivor (section 4.1a) | yes | no |
| Two-sided primitive rule | no — every triangle is treated as single-sided | — | no |

`make_triangle_area` uses the DSP fractional MPY/MAC accumulator and normalizes
its result to a clean `A=+1/0/-1` — the sign is the winding, and backface
culling needs it. Without normalization, the fractional low word leaked into
the host-loop control value.

The sign is not arbitrary.  All 274 extracted source rotation matrices have a
positive determinant close to `4096^3`; the host's fixed-view conversion
negates their third row and all 274 camera matrices therefore have a negative
determinant.  The original positive-area rule survived that camera integration
unchanged and rendered mostly back faces.  At frame 0, source TMD normals
classify 1,091 of 1,277 negative-area triangles as camera-facing, while 1,178
of 1,447 positive-area triangles point away.  The O3D and TMD triangle lists
contain the same 2,724 uniquely matched faces with identical cyclic order, so
asset conversion is ruled out.  `JGE triangle_culled` is the corrected rule;
the protocol test carries one negative-area survivor and one positive-area
back face so it cannot silently restore the old convention.  Post-fix Hatari
validation wrote `P` for that protocol test, and the enabled full span
validator compared 9,003 survivor records with zero field mismatches.  These
are emulator results, not physical-Falcon measurements.

**Near-plane caveat — rejection is not clipping.** The current predicate drops
a triangle as soon as *any* vertex is behind the near plane. The extracted
close-ups make this materially more relevant than the former fixed camera;
mixed triangles can disappear instead of being clipped at the plane. Correct
near clipping emits zero, one or **two**
output triangles per input, so the survivors-only record stream must then
allow generated records that have no 1:1 source triangle — a protocol-shape
constraint to keep in mind for every future record revision, including the
full setup record of section 9.2.

### Priority 2: Complete triangle setup and gradients

This priority is active. The DSP generates the complete seventeen-field
semantic DDA setup plus survivor/shade and average-Z keys, packed into fourteen
wire words. The M68030 reconstructs the two UV starts from resident texture
metadata, links the Ordering Table and walks the spans; it performs no normal-
path sorting, area, slope or gradient division. The validated field contract
is in section 9.2 and transfers in pipelined 32-triangle chunks.

### Priority 3: Normal transformation and lighting

This priority is now active for per-face flat shading. The DSP performs, per
surviving triangle:

- rotation of the object-space face normal into camera space with the frame
  matrix (the translation is deliberately omitted: a normal is a direction),
- a dot product against the camera-space light direction,
- clamping of the negative half to the darkest level, and
- quantization of the 1.23 cosine to a 4-bit level by keeping its top bits.

Rotating the light into object space instead would save six of the nine MACs
per triangle, but only for an orthonormal matrix. Transforming the normal is
the same expression `transform_vertices` already uses and stays correct if the
frame matrix ever carries more than a rotation, and the saving is small: the
routine is about 45 instructions and only runs for the surviving triangles.
The measured cost of everything the feature adds to that stage — DSP shading,
the extra chunk base word and the host-side unpack together — is 2.7 ms per
frame, so the nine-MAC choice cannot be costing more than that.

The normals themselves are not the mesh's vertex normals. An O3D polygon only
references the normal of its *first* vertex, and on this mesh those sit 28
degrees off the polygon plane at the median and 58 degrees at the 90th
percentile, which turns per-face shading into noise. `tools/o3d2facenormals.js`
derives the geometric normal of each polygon offline instead, using the same
winding the backface test already relies on, and emits `trex_facenormals.bin`
for the M68030 front end to embed and upload once.

Remaining work in this area:

- per-vertex normals and true Gouraud interpolation, which the O3D polygon
  record cannot currently express (it holds one normal index, not three),
- more than one light source or a specular term,
- coloured light, which the preshaded-CLUT approach supports at the cost of one
  bank set per light colour.

Since that list was written the area has moved past all three bullets:
section 4.4 implements the source light model -- three per-light-clamped
directional lights, the ambient term and a two-bit tint class -- section
4.4a recovers all 3,610 PS1 corner normals offline so the O3D
one-normal-per-polygon limit no longer binds, item 13 ships span-level
Gouraud from those corners, and coloured light rides the 64 preshaded CLUT
banks per page. 4.4c pairs the dot pipeline's loads through an X-side light
cache. Open in this area are only the per-pixel RGB fidelity tier section
4.4b costs and the instruction-stream reserve section 2.3h audits; a
specular term has no counterpart in the source model.

### Priority 3a: Why shading is free in the pixel loop

The rasterizer does not interpolate or modulate anything per pixel. The host
holds `SHADE_LEVELS` preshaded copies of each texture page's CLUT, and the
triangle setup adds `shade * 1024` to the CLUT base pointer. In the controlled
comparison of section 2.1 the rasterizer stage is identical to the tick with
lighting on and off, and the complete feature costs 0.20% of the frame, all of
it on the DSP side.

Modulating each texel instead would have put three multiplies and three shifts
into the innermost loop of the stage that is already 86% of the frame.

### Priority 4: Ordering-Table bucket calculation

The DSP can calculate the 1,024-entry bucket index and return it with each
surviving setup record. This is technically easy, but Ordering Table insertion
is only 0.1% of the measured frame time. The DSP should not spend significant
protocol bandwidth returning linked-list pointers; those pointers belong to
M68030 memory.

Bucket calculation is worth adding only if it is part of a larger compact setup
record or if it enables a streaming/sorted pipeline.

## 6. Work that should remain on the M68030

### 6.1 Pixel coverage and framebuffer writes

The DSP has no direct Videl rasterizer interface in this implementation, but
it can produce final pixels through SSI -> Crossbar -> DMA record into an
inactive framebuffer without a CPU copy. F030CT implements that architecture
(section 6.7a). Keeping pixels on the M68030 is the current design choice,
not a hardware prohibition on DSP drawing. A replacement must solve texture
residency, painter's order and output bandwidth together before it can claim
an end-to-end improvement.

### 6.2 The Z-buffer is gone: PS1-style painter's visibility

The renderer no longer has a Z-buffer. Visibility is the Ordering Table alone:
`gpu_rasterize_ot` walks the buckets far-to-near and nearer packets overwrite
farther ones, exactly the PS1 model. Within one bucket the node list is LIFO
from submission — arbitrary but stable, the same contract a real PS1 OT gives.
The 268,800-byte 32-bit depth array, its clear, the per-pixel
address/read/compare/write chain and the entire Z interpolation (three of the
nine `DIVS.L` in the triangle setup) went with it.

Correctness was verified visually and numerically: 205 of 67,200 pixels
(0.31%) differ from the Z-buffered reference frame, at near-identical
coverage — same-bucket triangles resolving by draw order.

**The bucket key has to cover the whole camera range, and silently stops
sorting when it does not.** The key is the un-divided sum of three camera-space
z values, shifted right by `OT_KEY_SHIFT` and clamped to the last bucket. The
shift was calibrated when the object stood at z≈3000. The extracted
choreography opens at z=62000, where the key runs 174,994..247,367 — every
value far above the 32,736 a shift of 5 can represent. The result was not a
visible error message but a quiet loss of the entire mechanism: from frame 0 to
about frame 125 **all** surviving triangles clamped into the last bucket, so
the mesh was drawn in fixed submission order, which for a rotating object puts
the wrong surfaces on top. It resolved by itself around frame 130, when the
object had come close enough for the keys to drop back into range — visible in
motion as the model walking through a curtain, worst on the head, where the
mesh is densest and most self-occluding.

The fix is arithmetic, not structural: `OT_KEY_SHIFT = 8` caps at 262,143,
above the sequence maximum of 250,002, and `OT_LENGTH = 2048` because 4.5%
headroom is not enough for a failure mode that degrades without a symptom. The
spread of the key within one frame is the mesh's own depth extent, not the
distance, so it stays roughly constant: 283 buckets in the opening frame and
285 in the close shots, at least 130 in the worst frame of the run. Measured
over the whole sequence afterwards: zero clamped triangles. The change alters
25% of the model's pixels at frame 24 and 46% at frame 100.

Two lessons for any later camera work. Sorting failure is invisible in
aggregate numbers — pixel counts, survivor counts and timings all stayed
plausible while the depth order was gone. And a fixed shift only ever fits one
distance range; moving the camera further out than the opening shot needs this
recalculated, or replaced by a per-frame scale derived from the choreography's
own translation.

Measured over 64 frames, the removal alone is **not** a win — it trades the
per-pixel depth work against overdraw, and loses:

| Stage | Z-buffered | Painter's, same loop | Painter's + register pass |
|---|---:|---:|---:|
| Framebuffer (+Z) clear | 51.6 ms | 17.2 ms | 17.8 ms |
| Rasterizer | 1,228.0 ms | 1,406.5 ms | 1,147.3 ms |
| **Total** | **1,415.2 ms** | **1,559.9 ms** | **1,300.3 ms** |

Pixel writes rose from 17,072 to 25,628 per frame (overdraw factor 1.50), and
every one of the ~8.5k pixels the depth test used to reject early now runs the
full texture/CLUT path. What turned the change into a net -114.9 ms is the
register allocation the removal enabled: A3, previously the depth pointer, now
carries the texture and CLUT accesses, so A4 walks the framebuffer row as a
pointer (+2 per candidate) instead of being recomputed from
`raster_fb_row + 2*x` twice per textured pixel, and DBRA replaces the x
counter's read-modify-write, load, compare and branch. The lesson generalizes:
dropping the Z-buffer only pays together with pixel-loop work that exploits
the freed resources — budget them as one step, not two.

Semitransparency is a correctness beneficiary: the destination-reading 50/50
blend now executes in back-to-front order, which is what PS1 blending
requires. No packet sets the blend bit yet, so this is latent.

### 6.5 Present: page flip, not a copy

The renderer owns two 256x224 screen buffers and draws straight into the one
that is not on display, as a 240x224 window at the same offset the copy used
to write to. Ending a frame is three register writes — `$ffff8201`,
`$ffff8203`, `$ffff820d` — plus swapping the two pointers.

No vsync is taken. Videl latches the base at the start of the display period,
so a write mid-frame simply takes effect at the next VBL, and at well under
2 FPS waiting for it would idle away more than the copy this replaces ever
cost. The buffer just released stays untouched for a whole DSP frame
transaction afterwards, which is longer than a VBL period.

Both buffers are wiped once when the screen is taken over, before Videl is
pointed at either. The renderer only ever writes its 240x224 window, so
whatever the buffers held would stay visible as a frame around the render
target — with the buffers still in the desktop's hands that was a white
stripe, 16,000 pixels of it in a Hatari screenshot. The wipe is one linear
clear of both buffers at open, which is why the per-frame clear does not have
to touch the border.

`FRAMEBUFFER_STRIDE` is now the screen's 512 bytes rather than the render
target's own 480, and the dedicated 134,400-byte framebuffer is gone; every
consumer reads `render_base` instead. The debug dump reads
`last_rendered_base`, which is latched before the swap — without that it would
capture the next frame's target, which is exactly the bug the first version
had, and the byte-comparison against the pre-flip build is what caught it.

Measured over the 0-263 prefix: 820.2 to 784.9 ms, the whole 30.3 ms of the
present stage, with a byte-identical image and unchanged pixel and packet
counts. A Hatari screenshot confirms Videl really shows the flipped buffer,
which the framebuffer dump alone cannot prove.

### 6.6 The Videl mode is ours, not TOS's

`gpu_open` no longer asks the XBIOS for a mode. TOS offers exactly two 16-bit
modes and neither is 224 lines tall: `$0024` (320x200 RGB/TV) scanned only 200
of the 224 rendered lines, so a quarter of the render target never reached a
TV, and `$0114` (320x240 VGA) needed a drawing offset to centre in. The mode
is now built from the Videl registers directly:

| Register | RGB/TV | VGA | Meaning |
|---|---|---|---|
| `$ffff8282` | `$00c70076` | `$00fc00a9` | HHT \| HBB |
| `$ffff8286` | `$003f001e` | `$002502f3` | HBE \| HDB |
| `$ffff828a` | `$007600ab` | `$00a800c0` | HDE \| HSS |
| `$ffff82a2` | `$0271021f` | `$041903cf` | VFT \| VBB |
| `$ffff82a6` | `$005f005f` | `$004d004b` | VBE \| VDB |
| `$ffff82aa` | `$021f026b` | `$03cb0415` | VDE \| VSS |
| `$ffff820a` | `$02` | `$02` | 50 Hz |
| `$ffff82c0` | `$0185` | `$0182` | clock, bus width, monitor |
| `$ffff82c2` | `$0000` | `$0005` | cycles/pixel, line doubling |
| `$ffff8266` | `$0100` | `$0100` | true colour on |
| `$ffff8210` | `$0100` | `$0100` | 256 visible words per line |
| `$ffff820e` | `$0000` | `$0000` | no margin words |

Both sets come from F030Arcade's snowbros port
(`games/snowbros/src/atari.s`), where they present a 256x224 arcade
framebuffer 1:1; they were generated by Screenspain (Chris/AURA &
Scandion/Mugwumps) against a real Falcon. The RGB set is carried over verbatim
rather than re-derived, including its documented advantage over a hand-derived
32 MHz timing that showed on hardware — not in Hatari — as two mirrored
~64-pixel columns at the right edge. RGB/TV runs 4 cycles per pixel, which is
what makes 256 pixels cover the width 320 did; VGA runs 2 cycles per pixel
with doubled scanlines, because 4 cycles there halved the sync to
~15.8 kHz/30 Hz.

Vertical timings count half-lines, so `(VDE-VDB)/2 = 224` on both. The
horizontal arithmetic is `HDB = HBE - 33` (true colour, 4 cycles/pixel:
`(64+16*4)/4+1`) and `HDE = HBB` (the true-colour HDE offset is 0); the
reference is MiKRO's "Videl in practice".

What this buys beyond the resolution: TOS is never told about any of it, so
its own idea of the video mode still matches what the registers held on entry.
`video_save_registers` snapshots them at open and `gpu_close` writes them back,
and the desktop returns exactly as it was. Until now it returned at the demo's
resolution and that was documented as unavoidable — TOS 4.02's `VsetScreen`
reports no previous mode and `Vsetmode #-1` double bus errors — which is true
of the XBIOS, not of the hardware. `Physbase` no longer verifies anything
either, since nothing goes through TOS to be verified; the base registers are
written by the same `video_set_base` the page flip uses.

The VGA path is also no longer half-built. It used to branch past the buffer
wipe and past the `render_base` computation, leaving the renderer writing to
address 0 on a VGA machine — invisible in every run here, because Hatari is
driven with `--monitor rgb`. Both monitor types now share the whole setup and
differ only in the timing table above.

Neither half of this is provable from a framebuffer dump, so both were checked
against Hatari's own screen output. Hatari is started with
`--control-socket <path>`, which makes it connect to a listening UNIX socket;
`hatari-debug screenshot <file>` on that socket dumps the emulated display at
any point, and `hatari-event keypress 32` is what gets the demo past its
`Cconis` loop into `gpu_close` in a headless run. The demo's own screenshot is
512x468 — 256x224 at Hatari's 2x zoom, plus the status bar — and the desktop
after the exit comes back at exactly the 648x602 of a reference boot that
never ran the demo. Note that Hatari renders one buffer pixel as one host
pixel: it does not model the wide pixels, so its screenshots and `fb.res` are
both squeezed by 0.8 against a real Falcon.

### 6.6a 640x400 interlaced: opt-in, 681.7 ms (2026-11-18)

**Update (2.5b, 2.5c, tuning below):** this build now arms the band delta
clear with the DSP marking the bands and has its own viewing distance,
brightness, light elevation and horizontal focal length; it measures
**616.4 ms / 1.62 FPS** cycle-exact and **561.7 ms / 1.78 FPS** on the MMU
ledger. The figures below are the untuned, unarmed state in which it was
first measured, and its geometry paragraph describes focal 1865.
**Since 2.8a** (chunk hand-over, share 176) it measures **590.5 ms /
1.69 FPS** cycle-exact and 562.4 ms / 1.78 FPS on the MMU ledger. Section 6.6b
records the original opt-in jungle approach (609.6 / 565.1 ms). Sections
6.6c and 6.6d document the elevated trail and the current eye-level trail.

`make DOSBOX=/path/to/DOSBox trex_m68030_hires` builds an opt-in pair that
renders the whole of a **640x400 interlaced true-colour** RGB/TV mode:
`trex_hires.tos` (`-DTREX_HIRES`) and the `HIRES=1` DSP image (configuration
`00001101si`, P:`$0978`), which the host loads as `TREXHIRS.LOD` and as nothing
else. The default pair and the release are untouched: rebuilt after the
change, `trex_m68030.tos` and `TREX.TOS` are byte-identical to before and the
tracked `trex_dsp.lod` reassembles unchanged.

**The mode is TOS's.** A probe that calls `Setscreen(log, phys, 3, $012c)`
(`BPS16|COL80|PAL|VERTFLAG`) under TOS 4.02 in Hatari, on its own 600,000-byte
buffer, and reads the Videl back gave:

| Register | Value | Meaning |
|---|---|---|
| `$ffff8282` | `$01fe0199` | HHT \| HBB |
| `$ffff8286` | `$00500071` | HBE \| HDB |
| `$ffff828a` | `$012201b2` | HDE \| HSS |
| `$ffff82a2` | `$02700265` | VFT \| VBB |
| `$ffff82a6` | `$002f007e` | VBE \| VDB |
| `$ffff82aa` | `$020e026b` | VDE \| VSS |
| `$ffff820a` | `$0200` | 50 Hz |
| `$ffff82c0` | `$0181` | 32 MHz clock, RGB |
| `$ffff82c2` | `$0006` | 2 cycles/pixel, interlace |
| `$ffff8266` | `$0100` | true colour |
| `$ffff8210` | `$0280` | 640 words per line |

A plain `Vsetmode($012c)` is not a usable probe: it clears a 512,000-byte
screen from TOS's own screen address near the top of RAM and bus-errors past
the end of it, at 4 and at 14 MiB alike. TOS 4.02 accepts the mode on RGB/TV;
these values are TOS's tables, not a Screenspain dump, and no real monitor has
shown them for this program. On VGA a 640-wide true-colour picture does not
exist, so the build restores the saved Videl state there and renders without
a display.

**Geometry.** 640 of these 16 MHz pixels span the width 256 of the default's
6.3 MHz ones, and an interlaced line is half as tall as a 224-line one, so the
projection is the default's at the new pitch: focal 1865 (746 * 2.5) and 1866
(933 * 2), centre 320/200. The framing is the default build's except that 400
half-height lines show the height of 200 of its 224 lines. The whole screen is
rendered (no window margin), at a 1,280-byte stride.

**What changes with `TREX_HIRES`.**

- **Span-stream header: three units.** Spans reach 640 pixels and a row
  address no longer fits a sixteen-bit `y << 8 | x`, so a span is
  `length - 1` (bit 15 stays clear, so `$FFFF` still terminates), then
  `(tint << 4 | level) << 9 | y` (masking with `$FE00` is the bank's byte
  offset in the 512-byte word CLUT), then `x`. The texel units are unchanged.
  The DSP keeps R7 = y and R6 = x and `ss_header` sends the extra unit; the
  host consumer forms the address with one `MULU.W #1280` per span. Each
  span costs one wire unit more than in the default format.
- **Row address** in `rasterize_packet`: `MULS.L #1280` instead of the
  512-stride shift/add.
- **`DC_EMPTY`** is derived from `SCREEN_WIDTH` (its value for the default is
  the old `$00f08000`).
- **The packed per-half pixel counter** may in principle overflow its word at
  this size; it only feeds `raster_pixel_count`, so the guard is waived for
  this build and the counts below are not affected (no triangle approaches
  65,536 pixels).
- **Stream window 2 MiB** (512 KiB default). The largest frame measured is
  480,418 bytes, which would have overrun the default window -- and a full
  window stalls the DSP for good (7.4g).
- **Memory: needs 14 MiB.** Two 512,000-byte screens and the 2 MiB window put
  the program past 4 MiB, so it does not run on a 4 MiB Falcon.
  `tools/measure_frames.py --memsize 14` runs it; the default build measures
  the same at 14 as at 4 MiB (controls below).
- The build refuses `TREX_OCCL`, `TREX_OFFSET_PROBE` and `TREX_SSI_HATARI`.

**Measured**, identical 265-frame prefixes, Hatari `2.6.1-devel`, fork source
`c5d5bf34`, binary `d1dc43ab`, TOS 4.02, 16 MHz 68030, corrected 32 MHz DSP,
**14 MiB** ST-RAM, `--monitor rgb`. Emulator measurements, not
physical-Falcon timings; the two profiles must not be mixed.

| Build | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Default 240x224, 14 MiB (control) | 365.1 ms / 2.74 FPS | 351.8 ms / 2.84 FPS |
| **640x400i, share 160** | **681.7 ms / 1.47 FPS** | **613.1 ms / 1.63 FPS** |

The controls reproduce 7.4h's 4 MiB figures (365.3 / 351.8 ms), so the memory
size is not a factor. Cycle-exact stages, default against 640x400: set frame
13.6 / 13.0, packet 258.2 / 453.4, clear 16.0 / 65.4, raster 76.9 / 149.5 ms.
Pixels written rise from 34,149.7 to 160,686.4 a frame (4.71x), the stream
from 62.3 KB to 263.9 KB a frame, survivors in the last frame from 500 to 522
(triangles too thin to cover a pixel center at 240x224 now do). **The frame
costs 1.87x for 4.71x the pixels**: the DSP's per-triangle term does not grow,
and the 68030 draws most pixels in the four-instruction stream loop. The
clear quadruples with the screen area: as first measured, this build cleared
the whole screen (`delta_clear_enabled` = 0, as in the default). 2.5a
measures that only 1.1% of it would need clearing if the new frame's
coverage were known, and 2.5b arms the band clear here.

Two share points, same executable, cycle-exact with contention:

| Share of 256 | Frame | Packet stage | Raster stage |
|---:|---:|---:|---:|
| 0 | 967.2 ms / 1.03 FPS | 176.5 ms | 711.7 ms |
| 160 | **681.7 ms / 1.47 FPS** | 453.4 ms | 149.5 ms |
| 256 | 764.6 ms / 1.31 FPS | 657.8 ms | 27.9 ms |

160 beats both ends; the curve between them was not swept, so the optimum
is not located at this resolution. 2.8 measures the DSP idle for 38 ms a
frame before the host asks for the order keys (1 ms in the default build),
which says the balance point lies elsewhere here.

**Gates.**

- Frame 100 (`fb.res`, 512,000 bytes) hashes `d6d0c18b...52ca` at shares 0,
  160 and 256 and on both profiles: the DSP walker with the three-unit header
  and the 68030 walker draw the identical picture.
- `spanstat.res`: claim 0, 265 streamed frames, 69,936,990 bytes, 155,328
  streamed triangles, no frame whose record address and read position
  disagree, no arm failure.
- Converted, frame 100 frames the model like the default build's frame 100,
  slightly tighter vertically as described; a Hatari screenshot (`--cmd-fifo`,
  `hatari-debug screenshot`, frame 100) shows the full 640x400 picture on the
  RGB display. Hatari presents the two fields as one frame; a TV interlaces
  them, which no capture here shows.

**Memory.** 15,648 / 1,172,192 / 4,861,030 bytes of text/data/BSS
(6,048,870 in all) against 3,681,382 for the default: +794,624 for the two
screens and +1,572,864 for the stream window.

**Not established.** No physical Falcon or TV has shown this mode for this
program, and Hatari does not model a real interlaced display's flicker or the
monitor's response. Hatari's contention model charges the larger Videl fetch;
how much of the frame that is, is not isolated. The share optimum is not
located.

Raw counters, commands and input hashes are in
[`docs/performance/hires-2026-11-18.json`](docs/performance/hires-2026-11-18.json).

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_hires
python3 tools/measure_frames.py TREX/m68030/trex_hires.tos \
  TREX/m68030/TREXHIRS.LOD hatari_runs/hires-ce --dsp-name TREXHIRS.LOD \
  --memsize 14 --cpu-core cycle-exact --videl-contention on --frames 265 \
  --timeout 6000
```

#### 6.6a.1 Tuning for this build, on request (2026-11-18)

Four picture settings were changed for `TREX_HIRES` only, each after a
viewing in Hatari; the default and release builds are byte-identical to
before.

- **Viewing distance**: `PS1_VIEWPOINT_Z` 12,000 instead of 9,000, so the
  model is about a quarter smaller on screen.
- **Brightness**: `SHADE_GAIN` scales every channel of every preshaded
  level by 1.5, clamped at 31, inside `shade_falcon_color` -- once per CLUT
  entry, never per pixel. Highlights saturate earlier than at 240x224.
- **Lights**: each of the three PS1 lights 15 degrees higher (azimuth and
  length kept): key 44.4 -> 59.4, back 26.1 -> 41.1, fill -11.1 -> +3.9
  degrees of elevation. A rigid tilt of the whole rig was rejected because
  it would have moved the fill light, which sits behind the model, further
  down. The brightest reachable sum of clamped dots is unchanged (red 1.515,
  green 1.041), so the normalisation holds; the tint-class thresholds and
  the shade ramp were fitted to the source light directions and were not
  refitted.
- **Horizontal focal length 2020** instead of 1865. 1865 carried the
  default build's convention that 320 pixels at 8 MHz are square. From
  TOS's own timing, 640 pixels at 16 MHz fill 40 us of a ~52 us visible line
  on a 4:3 set showing ~576 interlaced lines, so this mode's pixel is ~0.92
  as wide as it is tall and 1866 / 0.92 ~ 2020. **Estimate from the timing,
  not measured on a TV.** Hatari draws square pixels, so there the model now
  looks ~8% too wide; it is meant to be right on a real set.

**Measured** after all four, identical 265-frame prefixes, 14 MiB, the same
emulator binary as above (emulator only):

| 640x400 build | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Before tuning (2.5c, DSP-marked bands) | 648.3 ms / 1.54 FPS | 583.5 ms / 1.71 FPS |
| **Tuned** | **616.4 ms / 1.62 FPS** | **561.7 ms / 1.78 FPS** |

Cycle-exact stages: set frame 13.3, packet 443.5, clear 23.4, raster
136.0 ms. 141,213 pixels a frame (160,686 before; the smaller model draws
fewer), 540 survivors in the last frame, 233.7 KB of stream a frame (largest
420,604 bytes). The frame-sequence probe with the full clear and with the
DSP-marked bands wrote byte-identical dumps for all 265 frames; frame 100 is
`f8781fbf...630e`. Most of the gain is the smaller model; the brightness and
lights cost nothing per pixel, and the wider projection draws a few more.
Raw counters in
[`docs/performance/hires-tuning-2026-11-18.json`](docs/performance/hires-tuning-2026-11-18.json).

**Viewing build.** `make trex_m68030_hires_run` builds `trex_hires_run.tos`
(`-DTREX_RUN`): no per-frame `render_stats.res`, no frame-100 dumps and no
final flush, so the emulated hard disk stays idle while watching. No timing
is taken from it (see 2.1 on why it is not layout-identical).

### 6.6b Original jungle approach and backdrop restore (2026-11-19)

The captures, binaries, lighting and timings in this subsection describe the
original jungle approach. The current scene retains its two-page restore and
has a different route, artwork, lighting and workload. See sections 6.6c–d.
Since 6.6g, `make backdrop` exports the trail assets from the Blender scene.
Where 6.6b–6.6f say `make backdrop` converts a picture, generates the route
or prints light tables, they describe how those builds were made; today
`make blender_seed` runs those generators once to recreate the scene.

`make DOSBOX=/path/to/DOSBox trex_m68030_hires_backdrop` builds an opt-in
variant of the 640x400 pair that shows the model in front of a picture instead
of a black screen: `trex_hires_bg.tos` (`-DTREX_HIRES -DTREX_DELTA_DSP
-DTREX_BACKDROP`) with the DSP image `TREXBGND.LOD`, the only name that host
loads. `trex_m68030_hires_backdrop_run` is its viewing twin (`-DTREX_RUN`) and
`trex_m68030_hires_backdrop_fbseq` its frame-sequence probe. **Every existing
build is untouched**: rebuilt after the change, `trex_m68030.tos` and
`trex_hires.tos` are byte-identical to before, and `trex_dsp.lod`
(`92d4744c...`) and `TREXHIRS.LOD` (`afcd5686...`) reassemble unchanged.

![The model in front of the backdrop, frame 100](docs/screenshots/trex-hires-backdrop.png)

![The opening frame: the model at its farthest, lit as up close](docs/screenshots/trex-hires-backdrop-opening.png)

**The picture.** `TREX/textures/backdrop_jungle.jpg` is the source, supplied by
the project owner (generated with Gemini): a misty, overcast forest with a
rainbow ahead. `tools/make_backdrop.py` converts it to
`TREX/textures/backdrop_640x400.bin`, 640x400 Falcon true-colour words, row by
row, 512,000 bytes, ordered-dithered; both files are tracked, so a build needs
no Python (`make backdrop` reconverts). The converter crops the source to
1866/2020 of its width before scaling, the same pixel shape the projection
assumes for this mode (6.6a.1), so picture and model are right together on a
TV and about 8% too wide together in an emulator that draws square pixels.
Pure black is kept out of the picture, so a dump still tells it from a cleared
screen.

**Why a fixed picture fits the choreography.** In all 274 records the frame
matrix is a rotation about the vertical axis only and the translation moves
along the view axis only (`TREX/model/trex_animation.bin`: the model's up
vector is (0, 1, 0) in camera space in every record, translation y is 0), so
the camera neither pitches nor rolls, the horizon is the screen's centre row
and the ground is one plane, 6,830 units below the optical axis (the feet
stand on row 377 at depth 72,000 in the opening frame). The model's feet
therefore meet the picture's forest floor at the bottom of the screen and walk
out of it towards the camera; nothing in the picture has to move.

**How it is drawn.**

- **Start-up.** After the two screen buffers are wiped, the picture is copied
  into both (`gpu_open`), so the background of either page is the picture
  before the first frame.
- **Per frame: the clear becomes a restore.** The band delta clear of 2.5b/2.5c
  already knows, per eight-row band and page, the column range the previous
  frame on that page drew into. `delta_clear_bands` writes the same longwords
  as before, but reads them from the picture at the same screen position
  (`move.l (a3)+,(a2)+` for `move.l d0,(a2)+`; A4 holds `backdrop_image -
  render_base`). The bands are the DSP's (mode 2), unchanged.
- **The full clear** (`delta_clear_enabled` = 0) becomes a full copy of the
  picture. It is the reference arm of the gate below, not the shipped path.
- **`backdrop_enabled`** (data longword, 1) switches all three back to black in
  the same linked layout.
- **Memory.** The picture is the last object of the data section: 512,000
  bytes, a whole number of 4,096-byte pages, so the pinned buffers in BSS keep
  their page offsets. 16,374 / 1,683,466 / 4,861,030 bytes of text/data/BSS
  (6,560,870 in all) against 6,048,870 for `trex_hires.tos`. It needs the same
  14 MiB.

**The light, for this picture.** The source's lights -- a pink key and a
reddish ambient, made for a black screen -- do not belong in an overcast
forest, so the backdrop build replaces what the host sends and what it shades
with; the DSP's light model is unchanged (`tools/make_backdrop_light.py`
prints both tables).

- **No direct sun.** A rainbow stands opposite the sun, so the sun is behind
  the camera, and it is veiled. Three soft lights: the sky from above (0.80 of
  the luminance), the veiled sun from behind the camera at 30 degrees (0.32),
  and a bounce from the forest floor (0.28).
- **The two channel weights select, they do not colour.** The DSP sums every
  light once with a "red" and once with a "green" weight and classifies the
  ratio (4.4). Sky and sun are sent with equal weights and the bounce with four
  to one, the ambient pair with ratio 1.45, so the four classes become: lit
  from above or behind the camera, in shade, a little bounce, lit from below.
- **The ramp** (`shade_ramp_table`, 64 cells) gives each class its colour:
  near-neutral warm daylight for the first, a green-gold for the last, sixteen
  levels each from the common shade colour. The texture keeps its own brown.
- **No depth cue** (`NOFOG=1`, DSP). The default images dim every triangle
  with its distance, which reads as fading into darkness on a black screen
  and is wrong in front of a picture that shows no such fall-off: in the
  opening frames the whole model sat in the darkest bank. `TREXBGND.LOD` is
  the `HIRES=1` image with the depth scale fixed at the largest 1.23 fraction
  (configuration `00001101sin`, last P word `$09A7`, 24 words below the
  ceiling; `TREXHIRS.LOD` ends at `$09B4`). The model is lit the same way at
  every distance.

**Picture gate: every frame.** The frame-sequence probe with the full copy
(`delta_clear_enabled` 0) and with the band restore (patched to 2) wrote
**byte-identical `fbseq.res` files for all 265 frames** (135,680,000 bytes,
SHA256 `bc4a50e7...`): the bands restore every pixel any triangle leaves
behind. 11,437,208 longwords are restored over the prefix, 43,159 a frame --
the same count the band clear writes in `trex_hires.tos`.

**Measured**, one linked executable with `backdrop_enabled` 1 and patched to
0, identical 265-frame prefixes, Hatari `2.6.1-devel`, fork `24cd93e7`
(`c5d5bf34` plus 2.8's unarmed observer; binary `e0894bfc...`), TOS 4.02,
16 MHz 68030, corrected 32 MHz DSP, 14 MiB, `--monitor rgb`. Emulator
measurements, not physical-Falcon timings; the two profiles must not be mixed.
Raw counters:
[`docs/performance/backdrop-2026-11-19.json`](docs/performance/backdrop-2026-11-19.json).

| 640x400, one layout | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Black background (`backdrop_enabled` 0) | 593.6 ms / 1.685 FPS | 563.5 ms / 1.775 FPS |
| **Backdrop** | **609.6 ms / 1.640 FPS** | **565.1 ms / 1.770 FPS** |

| Stage, cycle-exact | Black | Backdrop | Delta |
|---|---:|---:|---:|
| Set frame | 13.2 ms | 13.4 ms | +0.2 ms |
| Packet (DSP readback, build) | 447.9 ms | 420.2 ms | -27.7 ms |
| Clear / restore | 27.5 ms | 52.1 ms | **+24.6 ms** |
| Raster | 104.6 ms | 123.5 ms | +18.9 ms |
| **Frame** | **593.6 ms** | **609.6 ms** | **+16.0 ms (-2.7% FPS)** |

- The restore costs 24.6 ms more than the clear -- every longword is now read
  as well as written -- and 16.0 ms of it reaches the frame; packet and raster
  moving against each other is the balance shifting (the clear services chunk
  hand-overs, 2.8a), not work added or removed.
- On the MMU ledger the frame grows by 1.6 ms: that profile's frame waits on
  the DSP, and the longer restore mostly fills that wait.
- Against `trex_hires.tos` (590.5 / 562.4 ms, 2.8a) the black arm of this
  executable is +3.1 and +1.1 ms: another layout, another light set (the level
  distribution decides nothing the DSP times, but the image differs) and no
  depth cue. The share is 6.6a's 176 and was not re-swept.

**Not established.** No physical Falcon or TV has shown it. The picture's
pixel shape follows 6.6a.1's estimate. The band restore is gated on the
choreography prefix, not on the held turntable frames after it.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_hires_backdrop trex_m68030_hires_backdrop_fbseq
python3 tools/measure_frames.py TREX/m68030/trex_hires_bg.tos \
  TREX/m68030/TREXBGND.LOD hatari_runs/backdrop-ce --dsp-name TREXBGND.LOD \
  --memsize 14 --cpu-core cycle-exact --videl-contention on --frames 265 \
  --timeout 6000
cp TREX/m68030/trex_hires_bg.tos hatari_runs/backdrop_off.tos
python3 tools/patch_data_flag.py hatari_runs/backdrop_off.tos \
  TREX/m68030/build/trex_hires_bg.lst backdrop_enabled 0 1
cp TREX/m68030/trex_hires_bg_fbseq.tos hatari_runs/backdrop_fbseq2.tos
python3 tools/patch_data_flag.py hatari_runs/backdrop_fbseq2.tos \
  TREX/m68030/build/trex_hires_bg_fbseq.lst delta_clear_enabled 2 0
```

Run both frame-sequence executables (MMU ledger, `--frames 265`) and compare
their `fbseq.res` with `cmp`.

### 6.6c Fixed-camera dinosaur trail

This is the elevated-camera version measured on 2026-11-19. The current
backdrop targets build the eye-level version in section 6.6d.

The RGB/TV viewing build renders the 1,376-vertex, 2,724-triangle T-Rex and
six indexed PS1 texture pages at 640×400. This scene introduced the trail
into the backdrop targets from 6.6b. The 68030 and DSP render each pose live.

**Walking and framing.** Source TANM records 52–83 supply one complete gait.
The route generator follows the foot moving backwards relative to the hips.
It holds the centroid of that sole at the same world position across adjacent
poses, blends the two foot constraints at the stance change, and sets body
height from the lowest sole. The same calculation accounts for yaw during
the near turn. The animal approaches for 48 poses, rounds the near bend over
24 poses and curves away. From sample 144 it completes one circle in four
strides (128 poses). Sample 272 returns to 144 with matching gait phase and
world position. The original head-turn morph eases in as the shoulders turn
away. The fixed camera is 15,800 units above the model origin and pitched
down 21.5 degrees. Focal lengths are 1,410 and 1,303 pixels, with principal
point (320, 284). The frame can crop the tail tip or feet on the near pass.

**Terrain and lighting.** The single RGB565 backdrop uses an open clay and
ochre trail with different plants, exposed roots and rock along each side.
The upper-left sky key, frontal fill and earth bounce have relative
luminances of 0.72, 0.36 and 0.16. The generator rotates their directions
into the fixed camera basis. The four 16-level shade ramps retain the
indexed skin texture, lift detail in shade and warm the undersides near the
ground. A contact shadow darkens the local ground texture in three steps
before the first mesh span is painted. The art source and the built-in
ImageGen edit prompt are recorded in the [scene manifest](docs/performance/trail-2026-11-19.json).

**Host data and page ownership.** `make backdrop` generates the 512,000-byte
picture, 14,160-byte route and 213,928-byte shadow. The route begins with
four big-endian longwords (loop start, focal X, focal Y, centre Y). Each of
272 records contains nine signed Q1.23 matrix entries, three signed
translations and one Q12 head weight, all stored as longwords. The host
copies the transform into the existing animated-frame command. The shadow
starts with one 32-bit relative offset per sample. Each points to four
inclusive 16-bit bounds (min X, max X, min Y, max Y), then three rings.
Each ring has a first Y and signed row count minus one. Each row supplies a
byte column and RGB565 longword count minus one. Empty rings use −1. The
host saves the current shadow bounds before advancing the pose and merges
them into the render page's eight-row damage bands after DSP GET_BANDS.
The viewing TOS header reports 16,234 / 1,912,982 / 4,861,030 bytes of
text/data/BSS. The two screen buffers and existing SSI/DMA window still fit
the 14 MiB configuration.

**DSP work.** The NOFOG image unpacks upper index fields with one fractional
multiply by `$000800` followed by a field mask. It quantizes clamped light
with a multiply by 16 and omits the prelight depth-key calculation. Prelight
also marks each survivor's clipped bounds immediately after computing them.
GET_BANDS returns and empties the table before FINISH processes the next pose.
The packet format, ordering and SSI/DMA protocol are unchanged. The Motorola
assembler reported zero errors and warnings. The last loaded P word is
`$099D`, ten words below the original backdrop image's last word.

**Measured throughput.** On the same 320 trail frames, the previous backdrop
DSP and its share of 176 took 405.0 ms/frame. The revised DSP at that share
took 375.3 ms. A sweep of ten fixed shares from 128 to 208 gave the shortest
measured time at **160/256**, 372.4 ms/frame, **2.69 FPS** (8.8% more FPS
than the same-route control). The viewing executable had only its per-frame
stats flush enabled for timing. These are emulated 200 Hz counter readings
on cycle-exact Hatari, Falcon 16 MHz, DSP emulation, Videl contention on,
14 MiB ST-RAM, RGB, TOS 4.02. Physical hardware speed is unmeasured.
Individual runs and binary hashes are in the manifest.

**Framing and framebuffer checks.** Across 320 emulator frames, omitting
the skull/muzzle faces changed at least 120 pixels per frame. Omitting the
central torso changed at least 1,464. Projecting each subset's vertices over
the route gives inclusive head bounds of (33, 27) to (618, 384) and central
torso bounds of (106, 3) to (577, 352). Vertex bounds are a projection
calculation. The visibility counts come from actual textured framebuffer
differences. The band restore matches the original DSP with a full
background copy over 163,840,000 bytes. All 48 frames following the wrap
also match their first-lap counterparts.

![Near turn captured from the framebuffer](docs/screenshots/trex-trail-close.png)

**Reproduction.** Build the viewing, diagnostic and FBSEQ backdrop targets
listed in 6.6b. Use a scratch copy for each patched executable. To time the
viewing layout, patch `stats_flush_enabled` to 1 with
`tools/patch_data_flag.py` and the matching `trex_hires_bg_run.lst`. Run
`tools/measure_frames.py` as in 6.6b with `--frames 320`. Use its own
listing to patch `delta_clear_enabled` to 2 in the FBSEQ binary. Run it and
the full-restore FBSEQ control separately. To check anatomical visibility,
run `tools/check_backdrop_visibility.py make-probes <fbseq.tos> <scratch>`
on the band-mode copy. Capture both probes under the same settings, then run
`tools/check_backdrop_visibility.py check <full-fbseq.res> <no-head.res> <no-torso.res>`.

### 6.6d Eye-level trail and turning morphs

This section records the earlier eye-level jungle builds. The current build
uses the standing viewpoint described in section 6.6e.

The 2026-11-20 trail restores the first jungle shot's optical height and
level pitch (both zero in model coordinates). The camera is fixed at
principal point (320, 200) with focal lengths 940 and 868. The sky, fill
and bounce directions have been regenerated in this camera basis. The
entire approach, near bend and circular patrol use the same lens. The
original mesh, corner normals, indexed texture pages and CLUTs remain the
inputs to the live 640×400 renderer.

**Pose authoring.** The build reads the 32 walking keys from TANM records
52–83. It preserves the source leg articulation and shortens the travel of
each foot during the turn, most strongly on the inside leg. Root placement
uses the resulting sole positions. The torso shifts toward the supporting
side, and the neck offsets part of the gait's vertical bob. The native
head-turn target leads the hips into the bend. The original brow weights
follow their gait phase. On the way out, the neck lifts so the muzzle stays
visible past the shoulder. The tail elevation follows a quarter of the
source angular excursion about a six-degree incline. Its lateral curve
builds with distance from the hips and incorporates eight source keys of
heading history at the tip. The leg, neck and tail adjustments are artistic
additions to the extracted PS1 animation.

**Timing.** A walking stride occupies 12 displayed poses on the circle.
The near turn takes 12 additional samples, eased in and out. A single
source time determines the interpolated vertex deltas, root placement,
heading and contact shadow. In a projection of the same revised mesh and
route, the largest displacement of the skull centroid between adjacent
near-pass frames fell from 106.6 pixels with uniform cadence to 57.0
pixels. Frame 21 gives the closest muzzle point. Frame 66 starts the
circle, which returns to its starting pose at frame 114 after four strides.

**Memory and rendering.** The trail generator writes 114 full-body XYZ16
delta poses (941,184 bytes). The host reads them in place of the 444,416-byte
TANM runtime asset in this build. The 5,944-byte route keeps the 16-byte
view header and 52-byte record from 6.6c. Its final longword now holds the
byte offset of the pose in the bank. The composed pose already contains
the face morphs, so the host sends it once through the existing bounded
gait transactions (512, 512 and 352 vertices). The DSP still adds the
original base vertices, transforms, projects and lights the mesh every
frame. Packet format, DSP program, SSI/DMA ownership and the framebuffer
restore are as in 6.6c. The projected shadow occupies 39,892 bytes. The
viewing TOS header gives 15,946 / 2,228,662 / 4,861,030 bytes of
text/data/BSS. The tested configuration uses 14 MiB ST-RAM.

**Validation.** The fastest of seven measured fixed span shares was 164/256.
The viewing build averaged **2.86 FPS** over 320 frames on cycle-exact Hatari
with Videl contention, a 16 MHz 68030, emulated DSP, RGB and TOS 4.02. This
workload includes a different camera, cadence and mesh deformation from
6.6c. Physical Falcon timing is unmeasured. The full background copy and
band restore produced identical frames. Each of the 206 frames after the
first lap matched the corresponding lap pose. Omitting the skull or torso
separately changed at least **323** and **903** actual pixels, respectively,
in every frame. Calculated inclusive vertex bounds were (14, 101) to
(626, 296) for the skull and (163, 108) to (547, 304) for the central
torso. The feet can extend below the near frame. Rebuild the assets with
`make backdrop` and use the build and capture commands in 6.6c to repeat
the tests. Run identities, timing and capture hashes are recorded in the
[eye-level trail measurements](docs/performance/trail-2026-11-20.json).

**Eye-level jungle artwork.** The current build uses
[`jungle_eye_level.png`](TREX/textures/jungle_eye_level.png). The clay trail
converges near (320, 200), the vanishing point of the level camera's forward
axis. Its 37.6-degree horizontal field of view informed the framing. In the
circle, the projected centres of the vertices near the planted soles range
from x 196–507 and y 302–342. These positions fall on open earth in the
new artwork. The canopy opens on camera left to match the mesh's sky light.
`make backdrop` applies the existing pixel-aspect correction and RGB565
conversion. The timed host binary matches the previous build byte for byte
outside the embedded picture. Full redraw and band restore agreed across
320 frames, and the viewing build measured 349.5 ms/frame (2.86 FPS) under
the Hatari conditions above. See the [art prompt and capture measurements](docs/performance/jungle-eye-level-2026-11-20.json).

### 6.6e Standing human viewpoint

The initial three-stride run below is retained as a baseline. The current
four-stride patrol is described in 6.6f.

The camera stands 3,545 model units above the trail, equivalent to about
1.65 m at the selected scene scale of 2,150 units/m. It aims 3.4 degrees
up with fixed focal lengths of 1,320 and 1,219 pixels. The existing jungle
plate is reprojected once from its original level lens during RGB565
conversion. The resulting horizon is near row 272. The light vectors
and the ground shadow are generated in the new camera basis.

The T-Rex approaches front three-quarter and turns into a three-stride
circle. The route uses the original planted-foot integration and turn
retiming. A supplemental torso morph eases in at circle entry. It bends
the ribs ahead of the pelvis with up to eight degrees of yaw and five
degrees of inward lean, tapered toward the hips, legs and skull. The
original PS1 gait, planted feet and separate tail bend drive the rest of
the turn. The supplemental morph is composed into the XYZ16 poses at
build time. The mesh and original texture pages use the existing live
renderer. There are 102 unique poses and the lap begins at pose 66.
The pose, route and shadow assets occupy 842,112, 5,320 and 21,332 bytes.
The viewing TOS header reports 15,946 / 2,109,878 / 4,861,030 bytes of
text/data/BSS.

The 320-frame cycle-exact Hatari run with span share 164 measured
373.7 ms/frame (2.68 FPS). Full redraw and band restore matched across the
capture. All 218 frames following the first lap matched their corresponding
lap poses. Skull and torso omission probes changed at least 299 and 1,165
pixels respectively in every frame. At the closest point the projected
skull spans 140 pixels horizontally. A foot, the outer flank or the tail
can cross the frame edge. Physical Falcon throughput is unmeasured.
[Standing-view capture and timing](docs/performance/standing-view-2026-11-20.json)

### 6.6f Wider patrol circle

The patrol takes four full strides per lap and repeats after 48 displayed
poses. The yaw advances 7.5 degrees per displayed pose on the circle,
down from 10 degrees. A circle fitted to the generated ground-plane hip
positions gives a diameter of approximately 6.25 m, up from 4.80 m at
the scene scale in 6.6e. The return path eases left to place the expanded
lap inside the fixed camera view. The near approach and turn retain the
standing viewpoint. On the wider circle the torso morph uses up to six
degrees of yaw and 3.75 degrees of inward lean.

The pose, route and shadow assets occupy 941,184, 5,944 and 23,432 bytes.
The viewing TOS header reports 15,946 / 2,212,278 / 4,861,030 bytes of
text/data/BSS. The three gait upload chunks and the DSP program are as
in 6.6e.

At span share 164, cycle-exact Hatari measured 377.3 ms/frame (2.65 FPS)
over 320 frames. The lap took 17.3 seconds, up from 12.8 seconds. Full
restore and band restore matched. The skull and torso contributed at
least 650 and 1,282 pixels respectively per frame, and all 206 frames
after wrap matched their corresponding lap poses.
[Wider circle capture and timing](docs/performance/wide-circle-2026-11-20.json)

The preceding side-glance build uses TANM target 6 for the left glance and target
8 for the right. The right glance eases in as the animal faces the viewer
on the circle and fades through neutral before the head looks left again.
The head counter-rotates about the raised skull region so the muzzle aims
nearer level while the neck clears the shoulder. The CPU selects a composed
XYZ16 pose and sends it to the DSP for live rendering. The original
runtime target command also accepts CPU-selected signed Q12 weights.
This trail build composes the additional glances into the existing gait
bank at asset generation time, so they add no runtime target transfers.
The resulting 320-frame run averaged 372.2 ms/frame (2.69 FPS) in
cycle-exact Hatari. Both restore modes matched, and the skull and torso
contributed at least 447 and 1,282 pixels respectively every frame.
[Side-glance run](docs/performance/side-glance-2026-11-20.json)

#### Runtime morph weights

Superseded by 6.6g: the exporter bakes these weights into the poses, and
the 68030 no longer mixes them. Kept as the record of the measured build.

Each 54-byte trail record appends a word of yaw (65536 units/revolution)
after the pose offset. The 030 differences wrapped yaw across one displayed
pose for the trunk and three for the tail. Lookback wraps within the lap.
Facing and turn rate determine the signed glance. The left and right PS1
targets cross through neutral. The gait retains support-side roll and foot
placement. The pose-specific head targets follow the pitched neck. Trunk
and tail targets taper towards their attachments.

Each sample contains a neutral XYZ16 gait followed by four run lists
(left, right, trunk, tail). A run starts with a 16-bit destination byte
offset and 16-bit coordinate count followed by signed word deltas. A zero
pair ends each list. The host mixes four signed Q12 weights (8 bytes) into
its own 8,256-byte buffer before the existing three gait transfers.
Pose, route and shadow occupy 2,595,298 / 6,172 / 23,432 bytes.
Viewing TOS text/data/BSS are 16,218 / 3,866,790 / 4,869,222 bytes.

Cycle-exact 16 MHz Hatari measured 387.6 ms/frame (2.58 FPS) over 320
frames. Both restore modes matched and 206 repeated poses were identical.
The skull and torso contributed at least 441 and 1,278 pixels respectively.
[Runtime morph measurements](docs/performance/runtime-morph-2026-11-20.json)

#### Runtime pose reuse and direct gait upload

The trail CPU evaluates all four weights each frame. Zero weights across all
targets select the neutral source directly. Otherwise the host selects one of
48 mixed XYZ16 buffers by sample index modulo 48. Each slot has a 12-byte
key containing the immutable source address and all four weight words.
On a miss it copies the neutral geometry and applies the live weights. A
+4096 target adds its signed deltas directly. The 48 buffers occupy 396,288
bytes plus 576 bytes of keys. The current viewer text/data/BSS are
16,378 / 3,866,630 / 5,254,246 bytes. Faces, lights and pixels are evaluated
by the live renderer each frame.

The trail gait uploader sign-extends each XYZ16 coordinate directly into
the host port after polling TXDE. It preserves the three command headers,
the coordinate order, the bounded counts and the RXDF/ACK after each chunk.
The wire format and DSP image remain the same.

On the 320-frame cycle-exact 16 MHz Hatari workload, frame setup fell from
26.2 to 11.3 ms/frame and total time from 387.6 to 373.1 ms/frame (2.68 FPS).
Four subsequent laps (192 intervals following frame 114) averaged 2.84 FPS.
The complete full-restore and band-restore captures both matched the preceding
runtime-morph build byte for byte. Measurements are emulator-only.
[Optimized runtime morph measurements](docs/performance/optimized-morph-2026-11-20.json)

#### Close-turn articulation

During approach samples 7 through 39 the host crossfades the gaze, trunk
and tail controllers over four samples at each edge. The gaze samples the
route heading two poses ahead. Trunk lean follows a two-interval trailing
average. Tail curvature uses a three-interval window ending two poses ago.
These windows express relative timing in gait samples. The stride geometry
and stance-foot root trajectory still supply foot placement. The existing
four weights also key the pose cache. The viewer text/data/BSS are
16,506 / 3,866,502 / 5,254,246 bytes.

In cycle-exact 16 MHz Hatari, 320 frames took 373.25 ms/frame (2.68 FPS)
against 373.14 ms/frame for the previous viewer. RGB565 pixels differed
only on approach samples 8 through 38. The patrol matched pixel for pixel.
[Close-turn timing and captures](docs/performance/phased-turn-2026-11-20.json)

#### Camera-left pass

The close approach holds a straight heading through source gait key 40,
then arcs right over 72 keys. A cubic heading curve and a shared quintic
time adjustment for stride, foot-based translation and rotation spread
the departure over two and a quarter strides. The right step shortens on
the inside. The first bend advances at most 3.56 degrees per displayed
pose. Sample 22 brings the skull closest, with the body roughly 12 degrees
from head-on. The route drives the existing runtime head, trunk and tail
controller across samples 12 through 69.

There are 150 samples, with a 48-pose lap starting at 102. Route, neutral
poses plus sparse morphs, and shadow banks are 8,116 / 3,414,000 / 32,036
bytes. Viewer text/data/BSS are 16,506 / 4,693,894 / 5,254,246 bytes.
In the 320-frame cycle-exact 16 MHz Hatari workload the viewing build
averaged 369.9 ms/frame (2.70 FPS). Route and rendered coverage differ
from the preceding animation. Full restore and band restore matched,
including 170 repeated lap poses.
[Camera-left pass timing and captures](docs/performance/left-pass-2026-11-20.json)

#### Continuous forward travel

The route generator smooths the ground-plane hip trajectory over foot
changes with a five-source-key Gaussian (15 keys to either side). The
approach blends into the periodic hip trajectory before the first lap.
An inverse displacement in mesh space keeps the soles on the stance
trajectory and tapers out up the legs. The exported body and translated
route share the same yaw convention. Across all displayed intervals,
including wrap, the minimum hip displacement along the mean forward
direction is 103.4 model units (4.8 cm at scene scale).

The lap now has 72 poses and starts at sample 111. Sampling increases
gradually on the return, reducing patrol yaw from 7.5 to 5 degrees per
pose. The 72-slot CPU pose cache occupies 594,432 bytes plus 864 bytes
of keys. The DSP commands and mesh format are unchanged. Route, pose
and shadow banks occupy 9,898 / 4,164,776 / 36,332 bytes. The viewing
TOS reports 16,506 / 5,451,654 / 5,454,950 bytes of text/data/BSS.

Over 320 frames the viewer averaged 370.1 ms/frame (2.70 FPS) in
cycle-exact 16 MHz Hatari. The previous path averaged 369.9 ms/frame.
[Continuous walk timing and captures](docs/performance/steady-walk-2026-11-20.json)

### 6.6g The Blender scene is the source

[`TREX/scene/trex_trail.blend`](TREX/scene/trex_trail.blend) now defines
the trail. The runtime pose mixing described under "Runtime morph weights"
and "Runtime pose reuse and direct gait upload" in 6.6f is gone: the 68030
no longer computes weights, mixes run lists or keeps a pose cache.

**What the scene holds.** The scene uses Blender axes (+X right, +Y away,
+Z up) at 2,150 model units per metre, with the ground at Z = 0.
- **Mesh:** the TMD mesh, mirrored along its own Z, because every route
  matrix the demo used has determinant −1.
- **Animation:** the T-Rex's keyed location and Z rotation, plus one
  `pose NNN` shape key per displayed sample. Shape keys named `DSP …` are
  optional DSP morph targets; the seed adds PS1 TANM targets 4–8, all at
  weight 0. Those named `DSP random …` are run-time gestures (6.6i).
- **Lens:** a fixed horizontal-fit camera, 1,320/1,219 pixel focal lengths
  through the pixel aspect.
- **Shadow:** a `Ground shadow` plane (several since 6.6j, one ellipse
  each) whose scale gives the ellipse
  half-axes; its material holds the three ring radii.
- **Lighting:** the `Falcon DSP shade` node group with world-space light
  vectors, the ambient, the DSP's fixed tint thresholds and the 16×4 ramp
  image.
- **Backdrop:** the RGB565 picture as the world background.

**How it renders.** EEVEE renders emission only, under the Raw view
transform.
- **Light:** the material computes `make_triangle_shade` per pixel, from
  the static PS1 corner normals and the three clamped lights:
  level = ⌊16·(0.299R + 0.701G)⌋, and tint from (R + ambient)/(G + ambient).
- **Colour:** it then applies the host's `shade_falcon_color` in integer
  steps: 5-bit channel × ramp/64 × 3/2, truncated and clamped, never 0 when
  the texel channel is not, with green shown through the RGB565 word.
- **Normals:** a geometry-nodes modifier rotates the corner normals to world
  space. EEVEE's shader Vector Transform returned a constant for that
  attribute.
- **Shadow:** the shadow material applies `c − c>>4`, then `c − c>>3` per
  inner ring, to the backdrop.

**Export.** `make backdrop` runs
[`tools/blender_export_falcon.py`](tools/blender_export_falcon.py) inside
Blender. It writes:

| File | Content |
|---|---|
| `backdrop_path.bin` | the 16-byte header, then one 52-byte record per sample: Q1.23 matrix, translation, pose offset. The yaw word is gone. |
| `backdrop_poses.bin` | unique full-body XYZ16 poses |
| `backdrop_targets.bin` | DSP targets with per-sample Q12 weights |
| `backdrop_shadow.bin` | the shadow rows, format of 6.6c; several ellipses per sample since 6.6j |
| `backdrop_lights.inc`, `backdrop_ramp.inc` | light vectors and ramp; `trex_m68030.s` includes them in place of the hand-pasted tables |
| `backdrop_640x400.bin` | the RGB565 picture |

The shadow rows come from projecting the ellipse as a conic through the
DSP's projection. Each row is solved at its pixel centre and rounded to
pixel pairs, as in `shadow_rows`.

**Checks.** The exporter refuses a scene that would not be rendered as
authored:
- the mesh, UVs, pages or corner normals differ from the TMD (the Falcon
  still reads `trex.tmd` and the TIM pages);
- the camera moves, or has a shift or a fractional focal length;
- the T-Rex transform is not a pure rotation;
- a delta, weight or Q1.23 value overflows;
- the tint thresholds no longer match the DSP's.

The pose is chosen so that base + pose + Σ⌊delta·weight/4096⌋ equals the
evaluated Blender mesh rounded to model units. It asserts that per vertex
and per sample.

**DSP targets cost time.** `trail_send_targets` sends each non-zero `DSP …`
key after the gait pose through the existing `APPLY_ANIMATION_TARGET`
transaction. It is the PS1 branch's path, run-split by the exporter.
- Like the gait upload, it runs after the frame's chunks and before FINISH.
  Nothing overlaps it, so it costs the frame 1:1. Estimate: 7–9 µs per
  non-zero target vertex, for example about 4–5 ms for a 557-vertex glance.
- Targets save RAM (8,256 bytes per baked pose), not time. Bake by default;
  use a `DSP …` key only where the pose bank would not fit.
- The seeded scene sends none. With zero targets the routine reads one word.

**Memory.** Every pose is baked once:

| | Size |
|---|---:|
| `backdrop_poses.bin` | 1,329,216 bytes (161 unique poses) |
| `backdrop_targets.bin` | 8,910 bytes |
| `backdrop_path.bin` | 8,388 bytes |
| `backdrop_shadow.bin` | 37,600 bytes |

Before, the bank was 4,164,776 bytes plus a 594,432-byte BSS cache. The
viewing TOS header now reads 16,090 / 2,625,830 / 4,861,030 bytes of
text/data/BSS, down from 16,506 / 4,951,942 / 5,454,950.

**Validation, all on cycle-exact Hatari** (16 MHz, DSP emulated, Videl
contention, 14 MiB, TOS 4.02).

*Export against the procedural generators.* The seeded scene exports
exactly what the old generators and host produced:
- poses equal the 68030's own mixed result for all 161 samples;
- lens, lights, ramp and backdrop are byte-identical;
- matrices are within 3 Q1.23 LSB, translations exact;
- 94 of 8,435 shadow rows move one edge by a pixel pair (rounding ties).

*Framebuffers against the previous build, over 320 frames:*
- 169 frames are byte-identical;
- the others differ by 1.4 pixels on average and 38 at most;
- all 159 post-wrap frames match their lap counterparts.

*Blender against Hatari,* frames 1, 23, 60, 90 and 161:
- the background including the shadow is exact;
- silhouette overlap is 0.959–0.987;
- the mean colour bias is below 0.25 of a 5/6-bit step.

The remaining per-pixel differences inside the model come from texel
sampling: EEVEE samples perspective-correct, the span rasterizer does not.
Depth-buffer against painter's-order visibility adds to them.

*Timing, the same 320-frame route and settings:*

| Stage | Before | After |
|---|---:|---:|
| Whole frame | 468.6 ms (2.13 FPS) | **462.4 ms (2.16 FPS)** |
| `set_frame` | 13.7 ms | 6.5 ms |

The other stages are unchanged. These are emulator readings; physical
Falcon timing is unmeasured.

**Reproduction.** `make backdrop` exports from the scene, then build the
6.6b targets. `make blender_seed` recreates the scene from the procedural
generators (`make_backdrop.py`, `make_backdrop_path.py`,
`make_backdrop_light.py`, via `blender_seed_data.py` and
`blender_build_scene.py`) and overwrites `TREX/scene`. The comparison tools:
`blender_check_scene.py` renders chosen frames, and
`compare_blender_render.py` compares them with an `fbseq.res` capture.
[Blender-source checks and timing](docs/performance/blender-source-2026-11-20.json)

**Host toolchain (checked 2026-11-21, macOS arm64, Homebrew Blender 5.3.0).**
- **Result:** `make backdrop` reproduces every committed trail asset
  byte for byte, and `make model_export` on a copy of the scene writes a
  complete model directory.
- **Exit code:** Blender exits 0 after a Python error in a `--python`
  script, so a failed export used to pass `make`. The Makefile's `BLENDER`
  now carries `--python-exit-code 1`.
- **Pillow:** the Python bundled with Blender's macOS build has no Pillow.
  `blender_seed_data.py` now imports it only where it writes PNGs, so
  `make backdrop` needs none. `blender_export_model.py`,
  `blender_rig_creature.py` and `blender_rig_biped.py` still need it;
  `make blender_pillow` installs it into Blender's user `scripts/modules`
  directory, which Blender puts on `sys.path` itself.
- **DSP image:** DOSBox-X needs the `DOSBOX_FLAGS` given in the Makefile, or
  it waits at a start-up prompt and never runs `BUILD.BAT`.

**DSP capacity for a new model** (computed from the `ds`/`=` allocations in
`trex_dsp.asm`, ORDERED/SPANSTREAM images):
- **Banks:** X holds 3V base vertices, 4V camera/projected vertices,
  2·Nx normals and T prelight words, within 15,242 words (15,142 at HIRES).
  Y holds 3T indices and 2·Ny normals, within 13,888 words.
- **Combined:** 7V + 4T + 2N ≤ 29,130.
- **Free today:** 1,380 X words (1,280 at HIRES) and 2 Y words.
- **Ceiling at this mesh's proportions:** about 1,440 vertices, 2,850
  triangles and 3,780 normals. With per-face normals, about 1,540 / 3,050;
  with one normal per vertex, about 1,690 / 3,340.
- **Index caps:** V ≤ 2,048 and N ≤ 4,096 (index fields); T ≤ 4,096 in
  ORDERED images (sort keys).
- **Constants tied to this mesh:** section 6.6h moves `TREX_VERTICES`,
  `TREX_PRIMITIVES`, `NORMAL_TOTAL`/`NORMAL_Y_COUNT` and the host's TMD
  offsets into a per-model description. `CHUNK_UVS_BASE` and the T-Rex-only
  TANM gait sizes stay fixed.
- **Poses** stream into `camera_vertices` and are never stored on the DSP.
  Their size is a 68030 RAM question: V × 6 bytes per baked pose.

### 6.6h Any Blender model as a model directory

A model is now a directory, chosen with `make MODEL_DIR=<dir>`. The default,
`TREX/model`, is the PS1 T-Rex. The directory holds:
- `model.mk` and `model.inc`: the mesh sizes for make, the DSP and the host;
- `trex.tmd` and `trex.obj`, with the O3D and the per-polygon sidecars that
  `make` derives from them;
- the six `trex_texture_page_NN.tim` pages (in `TREX/textures` for the
  T-Rex);
- the trail scene's `backdrop_*` assets.

The file names stay those of the T-Rex, so the host, the DSP program and
the node tools read any model unchanged.

**Exporting a model.** [`tools/blender_export_model.py`](tools/blender_export_model.py)
writes a directory from any Blender mesh:
- **Mesh:** the basis shape with its modifiers applied, triangulated.
  Decimate in Blender to meet the budget.
- **Normals:** taken from a `ps1_normal` corner attribute or from Blender's
  own, and deduplicated in Q12.
- **Textures:** the first image of each material becomes a 256×256 page,
  at most six. Each is quantized to 15-bit colour and at most 256 CLUT
  entries; alpha below one half becomes the transparent word 0, and opaque
  black becomes `$8000`.
- **Untextured triangles:** a material without an image gives mode-`0x30`
  triangles in `ps1_colour` or the base colour.
- **UVs:** must lie within 0–1, because pages do not tile.

`blender_export_falcon.py` now takes the model directory and the object
name. It checks the scene's rest mesh, UVs and Q12 corner normals against
that directory's TMD, and refuses a topology that changes during the
animation. `make model_export BLEND=… MODEL_OBJECT=… MODEL_DIR=…` runs both
exporters.

The [mesh tool and conversion guide](docs/asset-conversion.md) records the workstation tools and the handoff into these exporters.

**Build plumbing.**
- **Host:** every vasm call gets `-I$(MODEL_DIR) -I$(MODEL_TEXTURES)`. The
  host includes `model.inc` and `incbin`s the model and scene files by bare
  name; only the T-Rex's `trex_animation.bin` keeps its fixed path. A build
  without `TREX_BACKDROP` fails at assembly unless `MODEL_PS1_TREX` is 1,
  because the PS1 choreography only fits the T-Rex.
- **DSP:** the four mesh constants moved from `trex_dsp.asm` into the
  generated `dspconf.inc`. Images of other models carry the tag and the four
  sizes in their name, so a re-export with new counts reassembles.
- **Rebuilds:** a per-model stamp rebuilds every host object when
  `MODEL_DIR` changes.

**Budget.** The exporter fills Y with normals first:
Ny = min(N − 1, ⌊(13,888 − 3T)/2⌋). It then requires
7V + T + 2(N − Ny) ≤ 14,647, the X window below `CHUNK_UVS_BASE` in the
640×400 images, plus V ≤ 2,048 and N, T ≤ 4,096. Both banks keep at least one
normal, because the assembler rejects `ds 0`. The DSP assembler checks the X
layout again.

**Finding: the T-Rex's normals deduplicate.** Its 3,610 TMD corner normals
hold only 1,373 distinct Q12 values. Exported through this path, the T-Rex
uses 12,358 of 14,647 X words and 10,916 of 13,888 Y words. That leaves room
for roughly 300 more vertices at the same proportions, or a second mesh of a
few hundred triangles.

**Validation.**

*Default builds.* The five T-Rex TOS files and the three DSP images are
byte-identical to those before the change: `trex_m68030.tos`,
`trex_hires.tos`, the three backdrop executables, `trex_dsp.lod`,
`TREXHIRS.LOD` and `TREXBGND.LOD`.

*Round trip.* `TREX/scene/trex_trail.blend`'s T-Rex, exported with
`blender_export_model.py`, gives:
- the original O3D polygon stream: same order, vertices, texture words and
  colour words, all 2,724 polygons;
- byte-identical face-normal, face-colour and opaque sidecars;
- byte-identical trail assets from the scene exporter;
- only the corner-normal table and its indices differ, from the
  deduplication.

*Round-trip framebuffers.* The round-trip directory built with
`make MODEL_DIR=…` and captured over 320 cycle-exact Hatari frames is
byte-identical to the committed build in every frame. The first export
missed that: it renormalized the corner normals, and the TMD's Q12 normals
are not exactly unit length. 96 of them rounded differently and changed the
shading of four frames, by 131–415 pixels each. A `ps1_normal` attribute is
now taken as-is; only Blender's own normals are normalized.

*Timing.* The 320-frame viewing run of that first export measured 462.2
ms/frame, against 462.4 for the committed build, on the same cycle-exact
Hatari settings. Emulator only; physical Falcon timing is unmeasured.

*A new model: anymachine's stilt walker* (MIT, `stilt/stilt.blend`, 2026-11-20).
[`tools/blender_swap_model.py`](tools/blender_swap_model.py) moves a rigged
model into a copy of the trail scene, in this order:
1. Joins the parts skinned to the rig, after unparenting them. One
   `view_layer.update()` after appending is needed so the rig's offset is
   included.
2. Scales the model to a height and turns it to the route's forward axis.
3. Reduces it to the triangle budget.
4. Stores flat Q12 normals and per-face colours.
5. Replays the action through an NLA strip whose time advances with the
   distance walked, divided by the action's stance-foot speed.

Decimating the joined mesh at a ratio of 0.007 shredded it into 3,638
pieces, including 5 m slivers, because its legs are trusses of about 110
struts per part. So each part becomes its own convex hull, decimated to its
share of the budget by area.

The walker became 1,495 vertices and 2,358 triangles: 352,290 source
triangles, 7 m tall, untextured, because the source's texture images are
not published. It uses 12,825 X and 11,628 Y DSP words.

Results on cycle-exact Hatari:
- **Blender against Hatari** (frames 1, 23, 60, 90 and 161): the
  background is exact, silhouette overlap is 0.91–0.98, and Blender is
  darker by 0.4–2 green steps.
- **Loop:** all 159 post-wrap frames match their lap counterparts.
- **Speed: 755.2 ms/frame (1.32 FPS).** The rasterizer takes 593.9 ms
  against the T-Rex's 131.7 ms, while writing only 16% more pixels
  (93,744 against 80,612 per frame). The packet stage drops to 13.2 ms.
  So untextured (mode `0x30`) triangles take the 68030's flat-span path,
  not the DSP span stream. That path costs about four times as much per
  pixel.

Until that path is faster, give a model's flat colours a small texture page
of solid swatches instead.

*A generated, unrigged sculpt* (a user-supplied glTF reptile, 39,200
triangles, one 512×512 texture, 2026-11-20).
[`tools/blender_rig_creature.py`](tools/blender_rig_creature.py) rigs and
walks a static four-legged mesh.

How it works:
- **Mesh:** it welds the vertices glTF splits along UV seams, without which
  the mesh fell into 336 pieces. It scales the model to 4.5 m and
  decimates it.
- **Landmarks:** the feet are the ground-contact clusters. The head and
  tail are the farthest geodesic pair, and the spine is traced between
  them.
- **Skeleton and skin:** torso, neck and tail chains run from the pelvis,
  with two-bone legs. Each vertex gets region weights (leg or spine), then
  six rounds of diffusion over the mesh.
- **Gait:** diagonal-pair forward kinematics (hip sweep capped at 0.45
  rad, lift and knee flex), a sideways body wave, a lagging tail and a
  steadied head along the route.

What was rejected:
- *IK:* leg IK to planted world targets over-reached the auto-placed legs
  and tore the mesh.
- *Nearest-bone skinning:* the two nearest bones tied flank vertices to
  legs. 143 triangles per frame stretched up to 8.7×.
- *Result:* with region weights and diffusion, about 20 triangles stretch
  beyond 1.8×, at most 3.1×.

The model is 1,186 vertices and 2,400 triangles in one 256×256 page, with
all triangles qualified as opaque. It uses 10,704 X and 9,570 Y DSP words.

On cycle-exact Hatari:
- **Blender against Hatari:** the background is exact, silhouette overlap
  is 0.965–0.983, and the mean colour difference is at most 1.4 green steps
  with no bias.
- **Loop:** all 159 post-wrap frames match.
- **Speed:** 320 frames averaged **346.6 ms/frame (2.89 FPS)**: packets
  215.4 ms, clear 47.4 ms, rasterizer 77.8 ms.

*Generated two-legged characters* (LATO.2's three example glTFs: a
spaceman, a rearing dragon and an upright cartoon crocodile, 11,222–12,364
triangles and one texture each, 2026-11-28). All three stand on two feet.
`blender_rig_creature.py` misreads them: it takes a tail, or a boot's toe
and heel, as four feet. The spaceman's head-to-tail axis came out vertical,
so it walked sideways.
[`tools/blender_rig_biped.py`](tools/blender_rig_biped.py) rigs and walks
an upright two-legged mesh. It takes the same arguments, and the import,
decimation, texture page and Q12 normals are shared with the four-legged
script.

How it works:
- **Facing:** taken from `forward=`, default −Y. That is glTF's front
  after import and the trail's forward axis, and all three models face it.
- **Feet:** the ground contacts whose geodesic to the torso climbs at once:
  height gained over the first 0.3 of the model height along the path. Feet
  score 0.74–0.94 here. A tail lying on the ground starts out level and
  scores 0.43–0.61. Steep contacts within 0.2 of the height of the best one
  on a side merge, as toe and heel.
- **Crotch:** the highest point of the shortest surface path from one foot
  to the other, which must climb one leg and descend the other. Low
  vertices away from the feet are barred, so the path cannot cross a stand
  between the boots or a tail. It found 0.37, 0.26 and 0.36 of the height.
  The path's halves run up the inner legs and guide the hip and knee
  cross-sections. Those take 0.08 of the height front to back around the
  path, which holds a thick thigh but not the spaceman's backpack.
- **Tail:** the farthest low vertex at least 0.25 of the height from both
  feet and 0.35 from the pelvis (none on the spaceman). Its path to the
  torso runs along the tail to the hips. The path point nearest the pelvis
  is the root, and a four-bone chain follows the tail's centreline.
- **Arms:** per side, the hand is the vertex farthest along the surface
  from the torso among those:
  - more than 0.15 of the height out from the body axis (not the head,
    horns or snout);
  - below 0.75 of the height (the dragon's wing joint is at 0.84);
  - at most 0.1 of the height behind that side's foot (not the wings or
    the backpack);
  - outside the tail;
  - more than 1.3 hip heights from the feet along the surface (not a
    thigh).

  The shoulder is the highest point of the hand's path back to the torso.
  One bone runs from a pivot inside the upper arm to the hand. For this
  search each loose piece is bridged to the main piece by one edge, in case
  decimation cuts a glove loose.
- **Skeleton and skin:** a five-bone pelvis-to-head spine and a thigh and
  shin per leg. Each foot is everything its ground contacts reach without
  climbing above the knee, so long claws follow the shin and a tail beside
  the foot does not. Above that, a vertex joins a leg only when it is
  nearer that leg than 0.7 of its distance to the other leg.

  The arm and tail take over from the torso bones by geodesic distance. An
  arm's weight is 1 up to 0.65 of the way from hand to shoulder and fades
  to 0 at the shoulder; a tail's fades over its last quarter at the root.
  Along the tail, a vertex's surface distance from the tip places it on the
  chain, between two bones. Loose pieces copy the weights of their nearest
  main-piece vertex and move rigidly. Weights diffuse over the mesh in six
  rounds, as in the four-legged script.
- **Gait:** forward kinematics only. The thighs sweep about the
  side-to-side axis by ±atan(duty·stride/2/leg), with duty 0.6 and stride
  1.3 leg lengths. The knee flexes up to 0.55 rad in the swing. The body
  drops by the shortfall of the most upright stance leg, leg·(1 − cos θ),
  so a planted foot touches the ground. The pelvis twists by ±0.06 rad
  and the chest turns back. Each arm swings ±0.3 rad about the
  side-to-side axis, against the leg on its side. The tail sways about the
  vertical, 0.06–0.18 rad per bone toward the tip, in a wave lagging 0.7
  rad per bone, so a tail on the ground stays on it. Wings are not
  animated and elbows do not bend.

What was rejected:
- *Geodesic length over height climbed* as the foot test: one of the
  dragon's tail contacts passed (1.45 against a cut-off of 1.53). For the
  crocodile it picked the tail as the right foot, 3.67 m from the left one.
- *Scanning slices up from the ground for mesh between the legs:* it
  stopped at a stand between the spaceman's boots (0.27 m) and below the
  dragon (0.675 m).
- *Scanning down for the first empty slice between the legs:* it put the
  spaceman's and crocodile's hips at 0.60 and 0.63 of the height, in the
  chest. Above the crotch the legs' paths wander over the torso surface.
- *The farthest vertex per side as the hand*, with fewer filters, chose:
  - the top of the spaceman's helmet, a dragon horn and the crocodile's
    snout;
  - the dragon's flame-tipped tail, which curls forward on its right;
  - the dragon's right wing joint (z 3.79 m), whose arm is short along the
    surface (1.3 m);
  - the bottom of the spaceman's backpack. The spine and the earlier
    hip-section window (0.12 of the height all round) sat back at the
    backpack, y = 0.44.
- *Tail vertices to their nearest bone segment:* where the tail curls, the
  segments lie close and neighbouring vertices split between them. The
  dragon reached 7.4 / 65 triangles beyond 1.8× and 4.40×, the crocodile
  2.3 / 29 and 4.69×. Placing vertices along the tail by surface distance
  roughly halved the worst ratio.

**Stretch** is counted per frame over the 114-sample trail: triangles whose
longest edge-length ratio to the rest mesh exceeds 1.8×, measured on the
`.blend` with the armature evaluated (mean and maximum per frame, then the
worst ratio). The four-legged rows are the same models through
`blender_rig_creature.py` on the same trail. "Legs only" is the first
version of this script, without arms or tail.

| Model | Rig | > 1.8× per frame (mean / max) | Worst |
|---|---|---:|---:|
| Spaceman | four-legged | 19.3 / 64 | 7.01× |
| Spaceman | two-legged, legs only | 9.0 / 27 | 5.49× |
| Spaceman | two-legged, arms | 10.7 / 34 | 5.49× |
| Dragon | four-legged | 14.1 / 77 | 4.27× |
| Dragon | two-legged, legs only | 0.0 / 0 | 1.78× |
| Dragon | two-legged, arms and tail | 1.9 / 25 | 2.93× |
| Crocodile | four-legged | 51.1 / 214 | 8.55× |
| Crocodile | two-legged, legs only | 0.0 / 2 | 1.89× |
| Crocodile | two-legged, arms and tail | 1.1 / 20 | 2.88× |

The spaceman's remaining stretch is mostly slivers with 2–3 cm rest edges at
the knees and on a strap between the legs, on a 4.5 m figure; the arms add
none of its worst triangles. The dragon's and crocodile's new stretch is at
the outer tail joints, where the sway bends most. Both stay within the
four-legged reptile's 3.1×.

Each model is 1,188–1,198 vertices and 2,400 triangles in one 256×256 page.
They use 10,718–10,788 X and 9,574–9,594 Y DSP words.

On cycle-exact Hatari:
- **Build:** F030Arcade's `build-ucrt64`, v2.6.1-devel of 2026-11-24.
- **Settings:** Videl contention on, 14 MB, 320 frames, `measure_frames.py`
  on `trex_hires_bg.tos`.
- **Loop:** the post-wrap frames of each FBSEQ capture all match the frame
  one lap (72 samples) earlier: 18, 20 and 24 frames with arms and tail.

| Model | Rig | ms/frame | FPS | Packets | Clear | Rasterizer |
|---|---|---:|---:|---:|---:|---:|
| Spaceman | two-legged, arms | **330.0** | 3.03 | 247.0 | 49.1 | 22.7 |
| Dragon | two-legged, arms and tail | **305.4** | 3.27 | 224.8 | 46.9 | 22.2 |
| Crocodile | two-legged, arms and tail | **319.1** | 3.13 | 211.6 | 59.7 | 36.5 |
| Spaceman | two-legged, legs only | 329.7 | 3.03 | 246.7 | 48.9 | 22.6 |
| Dragon | two-legged, legs only | 305.4 | 3.27 | 224.9 | 47.0 | 22.3 |
| Crocodile | two-legged, legs only | 319.7 | 3.13 | 211.6 | 59.6 | 37.1 |
| Spaceman | four-legged | 298.9 | 3.35 | 217.4 | 45.5 | 24.5 |
| Dragon | four-legged | 301.4 | 3.32 | 220.9 | 46.5 | 22.5 |
| Crocodile | four-legged | 322.2 | 3.10 | 217.7 | 58.8 | 34.0 |

Animating the arms and tail changes no frame time by more than 0.6 ms: the
mesh and its budget stay the same, only the poses differ.
The two-legged spaceman costs 30.8 ms more than the sideways one, almost all
in packets (+29.3 ms). Facing the camera, it shows the screen more of its
triangles. These are emulator measurements; no Falcon has run these models.
Not done: the Blender-against-Hatari comparison
(`compare_blender_render.py` reads the T-Rex's backdrop and shadow, not a
model directory's).

*A downloaded rigged model: Quaternius's low-poly T-Rex* (Animated Dinosaur
Bundle, CC0, the glTF from Poly Pizza, 2026-11-28). Its 1,820 triangles and
912 positions fit the budget as they are. It comes skinned with a 29-bone rig
and six clips (walk: 33 frames), in five flat-coloured materials and no
texture. `blender_swap_model.py` had to change for it.

New options:
- **`hull=0`:** keeps the part's own surface instead of its convex hull.
  The hull suits the stilt walker's trusses but would make one blob of a
  single skinned mesh. Seams split by glTF are welded (3,496 → 908
  vertices); UVs, colours and normals live per corner and merged vertices
  keep their weights.
- **`swatches=1`:** the page this section's stilt-walker entry asked for.
  Each distinct face colour becomes a solid 16×16 cell of one 256×256 page
  (at most 256 colours), and each corner's UV samples its cell's centre.
  The faces are then textured triangles on the DSP span stream.
- **`feet=BackFoot*`:** names the foot bones for the stance speed. Each is
  tracked by the lower end of its bone and counts as planted within 3% of
  the height of its lowest point. The default (bones named `foot…`, heads
  below 5% of the height) finds none here: the ankle heads sit higher.

Bugs the glTF rig exposed, all now fixed:
- *Relative paths* resolved against the open `.blend`'s folder, as in
  `blender_rig_creature.py`.
- *The importer's root empty* was dropped with its transform. The rig's
  parent chain is now folded into the rig before unused objects are
  removed.
- *Part sizes from `Object.dimensions`* still described the untransformed
  local mesh (0.10 instead of 15.2), so every part fell below `min_part`.
  They are now measured from the vertices.
- *The rig's own transform* (×300 here) was overwritten by route × basis,
  so every bone motion shrank 300-fold and the feet rode along with the
  body. It is now kept under the route.
- *Animated strip time* only applies inside the strip's frame range. Past
  a one-cycle strip, `HOLD_FORWARD` froze the last pose, so the walk
  stopped after 34 of 114 frames. The strip now repeats past the end of
  the lap.
- *Blender 5.3 cleared "animated strip time"* when the stance measurement
  evaluated the scene before the first time key, and then refused the
  keys. It is switched on again before keying, and the script fails if the
  strip ends up with no time curve.

The last three also apply to the default path, so a rebuild of the stilt
walker may differ from the figures above, wherever its rig carried a
transform or its action was shorter than the lap. Its source is not in this
repository and was not rebuilt.

Command:

```sh
blender -b -Y TREX/scene/trex_trail.blend --python-exit-code 1 \
  --python tools/blender_swap_model.py -- <glb saved as .blend> Armature \
  "Armature|TRex_Walk" <out.blend> name=QTRex height=5.03 forward=-Y \
  hull=0 swatches=1 "feet=BackFoot*"
```

The height is the trail T-Rex's 5.03 m.

Result:
- **Mesh:** 908 vertices, 1,812 triangles (8 degenerate after welding),
  one page of 5 swatches, 1,294 normals. It uses 8,170 X and 8,022 Y DSP
  words.
- **Stretch:** 3.4 / 10 triangles per frame beyond 1.8×, worst 3.15×,
  from the source's own skinning.
- **Foot slip:** with the strip played at the median stance speed, a
  planted foot kept pace with the body over a stance but not per frame. It
  moved 0.06–0.94 m against the body's 0.45–0.61 m, because the clip eases
  its feet in and out. The strip time now follows the planted foot's
  travel:
  - The lower foot's backward slide is tabled over one cycle in quarter
    frames: 5.40 m per cycle, against 5.55 m at the constant speed.
  - Each trail frame plays the action time at which that slide equals the
    distance walked.
  - A step where no foot slides back still costs 2% of the stance speed,
    so the table rises and can be read backwards.

  Planted-foot slip per frame over the lap is measured in the body's
  frame, for feet below 0.12 m in consecutive frames:

  | Strip time | Median | 90th percentile | Max | Planted frames |
  |---|---:|---:|---:|---:|
  | Constant stance speed | 0.178 m | 0.321 m | 0.386 m | 102 |
  | Planted-foot travel | 0.000 m | 0.000 m | 0.004 m | 93 |
- **Loop:** in the FBSEQ capture, all post-wrap frames match the frame one
  lap earlier: 25 at the constant speed, 21 with the travel-following
  strip time.

On cycle-exact Hatari (as above: `build-ucrt64`, Videl contention on, 14 MB,
320 frames):

| Quaternius T-Rex | ms/frame | FPS | Packets | Clear | Rasterizer |
|---|---:|---:|---:|---:|---:|
| `swatches=1`, travel-following strip time | **234.1** | **4.27** | 141.1 | 46.4 | 37.7 |
| `swatches=1`, constant stance speed | 235.7 | 4.24 | 142.1 | 46.6 | 37.9 |
| `swatches=0` (flat, mode `0x30`), constant | 582.0 | 1.72 | 12.2 | 185.3 | 375.2 |

The strip-time change only moves the poses; it costs nothing (−1.6 ms).

The swatch page makes the same mesh 2.47× faster, and it is the fastest
model on this trail so far. The flat build's rasterizer is the 68030 flat
path, as for the stilt walker. Its clear stage is also four times the
textured build's. That ratio is measured; it is not explained here.
Emulator measurements; no Falcon has run this model.

### 6.6i Wider lap, secondary motion and random gestures

*The gait, the tail motion and the pose-bank size were replaced on
2026-11-29, see 6.6m.*

*2026-11-21.* This replaces the route and the sample, memory and timing
figures of 6.6f–6.6g; the pipeline of 6.6g is unchanged. The 6.6g validation
numbers describe the previous scene.

**Route** ([`tools/make_backdrop_path.py`](tools/make_backdrop_path.py)).
- **Before:** a 16-sample approach, a slow pivot close to the camera (2.3°
  per sample at a third of the walking speed), a fast return and a
  four-stride lap of about 3 m at the hips. The speed tripled within three
  samples after the pivot and the turn rate dipped to 0.5° just before the
  lap.
- **Now:** two strides straight in, one and a half strides in which the turn
  rate rises as a smoothstep to the lap's, then a six-stride lap. The root
  circles at 5.74–5.96 m. Every stride shows 12 samples, so the lap turns 5°
  per sample as before.
- **Placement:** the route is turned by `ROUTE_YAW` (14°) and the hips' lap
  centre is put at `LAP_CENTRE`, 25 m from the camera on the view axis. The
  nearest pass is about 19 m instead of 12 m; a lap this wide leaves the
  picture at the sides when it is closer.
- **Samples:** 114 (lap from 42), down from 161 (lap from 89).
- **Feet:** a planted foot moves 2–11 cm per sample against 51 cm of body
  travel, the same proportion as before (1–8 cm against 39 cm).
- **Removed:** the pivot's gathered steps, its slowed presentation and the
  look-ahead window of `trail_weights` that belonged to it.

**The head belongs to the Falcon.** The baked walk carries the body: legs,
torso and tail. Nothing in it turns, raises or bends the head or neck.
- **Why:** the gestures are the PS1 morph deltas, authored for the head in
  the gait's own frame. Added to a head the bake has already turned or
  raised, the jaw travels in the wrong direction and shears off the skull.
- **Removed from the bake:** the raised neck on the far side of the lap
  (0.58 + 0.85 rad), the 37° look into the lap, the keyed gaze weights, and
  the neck bend an earlier version of the secondary motion added.
- **Kept:** the gait's own head bob and the small stabilising roll.

**Secondary motion** ([`tools/blender_natural_motion.py`](tools/blender_natural_motion.py)).
The tail rode rigidly on the yaw. The script bends it in every baked pose:
- **Turn:** up to 12° into the turn.
- **Steps:** up to 10° with the steps.
- **Lag:** both arrive up to four samples later toward the tip, and the tip
  follows the hip's bob.
- **Untouched:** the 1,157 vertices ahead of rest Y 4.0 m (head, torso and
  legs), so foot contact, route and shadow do not change.
- **Loop:** lap samples read their neighbours around the lap, and the last 15
  approach samples blend into that, so the lap closes exactly.

No Blender addon is involved. The poses are still baked, so this costs the
Falcon nothing.

**Random gestures.** The baked walk repeats with the lap; the head must not.
- **Scene:** shape keys named `DSP random <group> …` are gestures. The seed
  makes five from the PS1 targets: `jaw` (target 4, the mouth opens), `snarl`
  (5, the lips draw back off the teeth), `look right` (6), `brow` (7) and
  `look left` (8). They stay at 0 in the scene. A key's slider maximum is its
  peak weight, 1.0 for all five.
- **Groups:** the first word is the group. Gestures of one group never
  overlap, so the head cannot look left and right at once. Groups run
  independently, so it can glance with its mouth open.
- **Export:** `backdrop_gestures.inc` holds one row per gesture (target,
  peak Q12 weight, group, attack, shortest hold, hold range mask, release,
  extra rest, in samples), ended by −1, and `GESTURE_GROUPS`. `backdrop_targets.bin` is
  unchanged in format and now carries five targets (9,660 bytes).
- **Timing per group** (`GESTURE_TIMING` in the exporter):

  | Group | Attack | Hold | Release | Extra rest |
  |---|---:|---:|---:|---:|
  | `look` | 2 | 2–5 | 3 | 0 |
  | `jaw` | 1 | 1–2 | 2 | 16 |
  | `snarl` | 2 | 2–5 | 2 | 0 |
  | `brow` | 1 | 1–2 | 1 | 0 |

  The jaw's rest doubles its expected cycle from 16 to 32 samples (cost
  model from the timings, not counted in a run): the mouth opens half as
  often as without it.

- **68030:** `gesture_advance` runs once per displayed sample, with one
  channel per group. A channel idles for 3–10 samples plus the last
  gesture's extra rest, then draws a random
  row each sample until one of its own group comes up. It ramps that gesture
  to 50–100% of its peak, holds it and releases it. `trail_send_targets`
  adds each channel's weight to its target's keyed weight. The DSP program
  is unchanged.
- **Random numbers:** xorshift32 over `gesture_seed`.
- **`gesture_enabled`:** one data longword, the same `dc.l` in every variant.
  1 (the `TREX_RUN` viewing build) seeds from `_hz_200`; 2 uses the fixed
  seed, for repeatable captures; 0 (measured and probe builds) plays none, so
  those builds still replay the scene exactly.
- **Limit:** the deltas are linear and add. A full glance with a fully open
  jaw moves the jaw up to about 10 cm sideways off the skull's axis. The PS1
  original overlaps the same targets the same way.

**Memory.**

| | Before | Now |
|---|---:|---:|
| `backdrop_poses.bin` | 1,329,216 bytes (161 poses) | 932,928 bytes (113 unique of 114) |
| `backdrop_targets.bin` | 8,910 | 9,660 |
| `backdrop_path.bin` | 8,388 | 5,944 |
| `backdrop_shadow.bin` | 37,600 | 20,644 |
| Viewing TOS text/data/BSS | 16,090 / 2,625,830 / 4,861,030 | 16,538 / 2,211,686 / 4,861,030 |

**Validation on cycle-exact Hatari** (patched F030Arcade build, 16 MHz, DSP
emulated, 14 MiB, TOS 4.02; emulator only, no physical Falcon):
- **Loop:** in the probe build with gestures off, all 206 post-wrap frames of
  a 320-frame capture equal their lap counterparts.
- **Gestures:** the same probe with `gesture_enabled` patched to 2 differs
  from it in 230 of 320 frames, by up to 12,718 pixels. Frames 14, 34, 45,
  51, 90, 107, 118 and 150 were inspected: level head, open mouth, bared
  teeth and glances, no tearing.
  [Capture at 6 fps](docs/previews/trex-gestures-hatari.mp4).
- **Since 2.8e** the measured build averages **323.4 ms/frame (3.09 FPS)**
  at share 188 (333.9 at 172 after 2.8c); the figures below are the ones
  before both.
- **Timing:** the measured build averaged **352.4 ms/frame (2.84 FPS)** over
  497 frames (353.0 ms over 496 in the build before the jaw's extra rest).
  Patched to play gestures, that earlier build averaged **357.7 ms (2.80
  FPS)** over 490 frames: `set_frame` 6.7 → 10.2 ms. With the jaw resting
  longer the gesture cost can only be lower; not remeasured.
- **Stream share, swept for this route** (`span_stream_share` patched on the
  measured build, one run each):

  | Share | 96 | 128 | 144 | 160 | **164** | 192 | 208 | 224 |
  |---|---:|---:|---:|---:|---:|---:|---:|---:|
  | ms/frame | 424.7 | 383.8 | 364.2 | 354.2 | **352.4** | 359.9 | 364.7 | 368.9 |

  The trail build's 164 stays the optimum although the animal now covers
  half the pixels. Nothing to gain there.
- **Not comparable with 6.6g's 462.4 ms:** the animal is farther away and
  writes 43,600 pixels per frame instead of 80,612.
- **Not done:** Blender-against-Hatari silhouette comparison for the new
  route, and a watched run of the timer-seeded viewing build.

[Measurements](docs/performance/trail-gestures-2026-11-21.json)

**Reproduction.** `make blender_seed` regenerates the scene (route, gait,
then the secondary motion), `make backdrop` exports it, and the 6.6b targets
build it. For a repeatable gesture capture, patch a copy:
`python3 tools/patch_data_flag.py <copy.tos> <build .lst> gesture_enabled 2 0`.

### 6.6j Two walkers on a snowfield: one model, several actors (2026-11-20)

The timings in this section were measured before the 6.6i changes
(2026-11-21) and have not been rerun on top of them.

The original column and tracking experiments below precede the revised
**Glacier patrol** at the end of this section. Their counts and timings
describe their respective builds.

A second scene built with the model directory of 6.6h: two four-legged
walkers march past a low, up-tilted camera on a snowfield and fire laser
bolts. The source is a user-supplied rigged model (`assets/Tutorial.blend`,
109,092 vertices in 1,071 loose pieces, 49 bones, no animation) and its
foot-position table. Neither is in the repository. The scene and its
build live in the git-ignored `blender/atat/`.

**Reducing a rigid machine.**
[`tools/blender_reduce_rigid.py`](tools/blender_reduce_rigid.py) extends
the convex-hull reduction of 6.6h from parts to loose pieces, and adds
texture:
- **Hulls:** every loose piece larger than 4.5% of the model height becomes
  the convex hull of its vertices, owned by the bone most of them follow.
  A piece lying inside a larger hull of the same bone is dropped. Of 116
  candidates, 43 remained.
- **Mirrored copies:** bone-name rules (`_l:_r:X`, `front_:rear_:Y`) name
  parts that are mirror images. A rule replaces the occurrence that
  yields an existing bone: replacing the first `_l` of `front_leg_001_l`
  hit `_leg` and silently left the walker with two legs. Only the source
  is reduced and textured.
  Each copy is mirrored about the plane midway between the two bones and
  shares the source's UVs, so the four legs cost one leg of texture.
- **Texture:** the hulls are unwrapped per page (hull, head and guns, leg)
  and Cycles bakes the source onto them: material albedo times ambient
  occlusion. Panel lines and greebles survive as texels on flat hulls.
  Texels whose rays found no surface take their neighbours' colour.
  Pages are reduced to 256x256, 15-bit colour and 255 palette entries.

One walker is 844 vertices and 1,276 triangles in three pages. Its feet
still show dark blotches: the hull of a foot spans the gaps between its
toe flaps, and the bake sees the dark inside through them.

**One model, two actors.**
[`tools/blender_build_walkers.py`](tools/blender_build_walkers.py) builds
the scene in a copy of the trail scene. The DSP holds one mesh, so both
walkers and four bolts are one mesh, `Walkers`:
- **Rigs:** each walker has its own armature, parented to the mesh object.
  The second armature's bones carry a prefix, so each Armature modifier
  moves only its own vertex groups. The object moves straight ahead at the
  stance speed; the rigs walk in place.
- **Gait:** the foot table gives a 200-frame cycle in which one leg swings
  per quarter and the other three slide back at 0.0233 m per frame. One
  sample is ten cycle frames.
- **Loop:** the loop lasts 4.5 cycles (90 samples) and the walkers stand
  4.5 strides apart, half a cycle out of phase. At the end the rear walker
  stands where the front one began, in the same pose. The camera is placed
  so that the front walker has left the frame by then and the rear one's
  starting place is outside it. Two walkers therefore read as an endless
  column.
- **Bolts:** each bolt is eight triangles skinned to a free bone. Between
  shots it is scaled to 1% and parked inside the hull. Its corner normals
  point at the lights, so it is drawn at a high shade level. No shot
  crosses the loop's seam.
- **Scale:** 900 model units per metre. The mesh origin is placed so that
  the span from the furthest bolt to the rear walker's tail fits 16-bit
  model units (32,016).
- **Near plane:** a walker that has passed the camera has vertices behind
  it. The DSP drops every triangle with a vertex nearer than 64 units, and
  at this camera those triangles are outside the frame before that.

**Several ground shadows.** `backdrop_shadow.bin` now holds one ellipse per
object named `Ground shadow`, `Ground shadow.001`, and so on. The top byte
of a sample's index longword counts the ellipses after the first; the low
24 bits remain the offset. The bounds cover all ellipses, and each ellipse
adds its three rings in the format of 6.6c. `draw_ground_shadow` loops over
them. The T-Rex's file is unchanged (top byte 0).

**Budget.** 1,712 vertices, 2,584 triangles and 1,010 distinct normals use
14,570 of 14,647 X words and 9,770 of 13,888 Y words. The X bank is the
limit: 1,300 triangles per walker was the largest target that fitted.
The 90 samples hold 68 unique poses (698,496 bytes). The viewing
executable is 1,923,469 bytes.

**Results** (Hatari, Falcon 16 MHz, 14 MiB, TOS 4.02; emulator only,
physical hardware unmeasured):
- **Blender against Hatari** (frames 1, 8, 20, 30, 40, 52, 66, 80, 90, MMU
  core): the background, including both shadows, is exact. Silhouette
  overlap is 0.980-0.987. The mean colour difference inside both
  silhouettes is at most 2.3 green steps, with a bias below one step.
  The differences are painter's-order choices where hulls intersect.
- **Loop:** the five frames after the wrap match frames 0-4.
- **Speed** (cycle-exact, Videl contention on, 180 frames): **489.6
  ms/frame, 2.04 FPS**: set_frame 8.0 ms, packets 246.6 ms, backdrop
  restore 102.0 ms, rasterizer 132.7 ms, 145,889 pixels per frame.
  Measured before the last texture-only change to the pages; the mesh
  and poses are identical.
- **T-Rex control:** with the changed `draw_ground_shadow`, the T-Rex trail's
  320 captured frames are byte-identical to the previous build's.

**A held composition: the camera travels with the walkers.** The option
`second=x,y` of `blender_build_walkers.py` replaces the column with the
layout of a reference photograph: the second walker stands on a parallel
track (18 m to the far side, 1 m behind), the near one fills the right of
the frame in three-quarter view, and both stay in frame throughout.
- **No travel:** the camera moves with the walkers, so in its frame the
  model stands still and only the poses change. The loop is two walk
  cycles, 40 samples and 33 unique poses (338,976 bytes).
- **Backdrop:** the snow is painted without drift detail, which would
  stand still under the sliding feet. The mountains are far enough to stay.
- **Beams:** a bolt becomes a 10 m beam that stays on the muzzle for two
  samples and then flies. It leaves the guns 0.5 rad to the side of the
  head, across the frame, because a beam along the heading points at the
  camera and is foreshortened to a sliver.
- **Scale:** 800 units per metre (span 14,877).

Results on the same Hatari settings: against Blender (frames 1, 3, 5, 13,
20, 28, 40) the background is exact, silhouette overlap is 0.969-0.976 and
the mean colour difference is at most 2.2 green steps; the five post-wrap
frames match. Speed, cycle-exact over 80 frames: **531.3 ms/frame, 1.88
FPS** (set_frame 8.0 ms, packets 311.1 ms, backdrop restore 84.6 ms,
rasterizer 127.2 ms, 121,591 pixels per frame). The packet stage is higher
than the column's 246.6 ms because both walkers are in frame all the time.
The original camera settings were `second=-18,1 camera=6.7,-11.3,0.5
yaw=-45 pitch=22 focal=400,369 units=800`.

**Glacier patrol (two-walker build, 2026-11-20).** The scene
and its single-walker intermediate recorded the original object, vertex count
and SHA-256 of `assets/Tutorial.blend`. The geometry comes from that file's
`ATAT` mesh and 49-bone `Armature`. The source has 109,092 vertices.
With the 0.067 minimum piece size, 32 source pieces survive before mirroring.
The reducer uses source faces for the cockpit, guns and feet, including
the separate toe plates. Where a detailed casting stalls edge collapse, it
resamples the piece exterior on a voxel grid, then simplifies the surface
to the piece's triangle allowance. The three baked 256×256 walker pages
carry the source panel lines and red visor. A fourth page supplies the bolts.

The near walker occupies the right of the 640×400 view. The second marches
20 m to its left and 18 m behind. The 50-sample tracking loop covers two
gait cycles at eight source frames per sample. Swing velocity matches stance
velocity at lift-off and touchdown. The lead turns, fires from alternating
barrels on samples 15 and 20 and recoils. The second fires on sample 35.
Shot origins and directions are sampled from the posed barrel at ignition.
The fixed camera projects the two ground shadows against a glacier matte
with its snowline at row 291. The [original matte](TREX/textures/atat_glacier.png)
was made with built-in ImageGen, then reframed and dithered to RGB565.

<details><summary>Glacier matte prompt</summary>

Wide 16:10 photographic matte plate for a tracking shot on an icy plain. Pale cyan overcast sky fills the upper two thirds. Low jagged glacial peaks and exposed blue-grey rock strata fade into windblown haze. The flat snowfield begins at 73 percent of image height, with subtle shallow wind-carved ripples. A tiny half-buried remote listening post with a small dish at the far left horizon gives scale. Soft light from upper left, natural restrained film texture, empty foreground for compositing. No figures, vehicles, lettering or borders.

</details>

**Exported budget.** Each walker has 826 vertices and 1,332 triangles.
Together with four bolts the mesh has 1,676 vertices, 2,696 triangles and
1,143 normals. It occupies 14,430/14,647 X words and 10,372/13,888 Y words.
The 49 unique poses occupy 492,744 bytes and the shadow stream 14,800 bytes.
The DSP assembler reported zero errors and warnings.

**Validation.** In patched Hatari (Falcon 16 MHz, TOS 4.02, 14 MiB), the
five captured frames after wrap matched the first five byte for byte. On
Blender frames 1, 8, 16, 17, 22, 36 and 50 the silhouette intersection over
union was 0.947–0.956. Mean absolute green-channel error inside the shared
silhouette was 1.72–2.02 RGB565 steps. A separate
100-frame diagnostic run with the cycle-exact core and Videl contention
enabled measured 434.1 ms/frame (2.30 fps): set_frame 7.5 ms, packets
252.8 ms, backdrop restore 69.8 ms, rasterizer 103.5 ms. Physical Falcon
timing for this revision is unmeasured.

**Single-walker glacier patrol.** (Its body is now LATO.2's, below.) The [packed scene](TREX/scene/atat_patrol.blend)
contains one rig, one ground shadow and two animated bolts. The 50-sample
loop uses the same gait and firing times as the lead walker above. Reducing
the minimum source-piece size to 0.042 of the model height retains 51
pieces before mirroring. The foot drums use a stepped profile fitted to
horizontal cross-sections of the source casting. Five baked 256×256
pages carry the walker materials, and the sixth carries the bolts.

The source contains 109,092 vertices and 213,827 triangles. The walker
uses 1,648 vertices and 2,810 triangles. Including the two bolts gives
1,660 vertices, 2,826 triangles and 2,173 normals. The measured export
uses 14,448/14,647 X words and 12,822/13,888 Y words. The 44 unique poses
take 438,240 bytes and the shadow stream takes 10,600 bytes.

The [geometry comparison](docs/previews/atat-mesh-comparison.png) uses the
rest meshes with a common camera, studio light and plain material. Mask
intersection over union against the original increased from 90.3% to 92.9%
from the front, 95.2% to 95.8% from the side and 94.1% to 95.2% from the
three-quarter view (560×448 orthographic renders, alpha threshold 128).
These percentages measure the outline. The cockpit close-up shows surface
details that this measure misses.

On the same Hatari configuration, five captured frames after wrap matched
the first five byte for byte. The seven Blender/Hatari comparison frames
had silhouette intersection over union of 0.966–0.977. A separate
cycle-exact run with Videl contention enabled measured **431.3 ms/frame
(2.32 fps)** over 100 frames. The [capture](docs/previews/atat-patrol.mp4)
plays at 8 fps. Physical Falcon timing for this build is unmeasured.

**Rebuild the current patrol** with Blender 5.3, the supplied source file
and the LATO.2 body `blender/atat/lato/body_lato.obj` (below).
The first target also leaves a packed, reusable mesh and its original rig in
`blender/atat/asset_patrol_low.blend`. The earlier two-actor layouts
require a smaller per-walker mesh to fit the DSP.

```sh
make atat_scene
make model_export BLEND=TREX/scene/atat_patrol.blend MODEL_OBJECT=Walkers \
  MODEL_DIR=./blender/atat/model_patrol
make MODEL_DIR=./blender/atat/model_patrol trex_m68030_hires_backdrop_run
```

**The patrol walker's body is LATO.2's (2026-11-24; holes closed 2026-11-25, current).**
`blender_reduce_rigid.py` takes `external=<bone>:<file.obj>`: every hull
piece of that bone is replaced by a mesh made elsewhere (world space, Z up),
which then gets the bone's weights, budget share, UVs, bake and mirroring
like any other part. `make atat_scene` now passes
`external=Main:blender/atat/lato/body_lato.obj`. That body came from LATO.2
(`C:\Arbeit\LATO.2`, MIT; port and limits in F030Arcade DEBUGGING.md), asked
for 60 vertices from the 115,721-triangle source body: 305 vertices, 497
triangles, fitted back onto the body's rest-shape box (centre and longest
side) by `tools/blender_fit_external.py`. LATO.2's output is not symmetric
(the two sides differ by up to 0.48 units on a 3.4-unit-wide body), which
looked wrong in motion, so the fit keeps the -X half, mirrors it, welds the
cut and collapses the result to 496 triangles with Decimate's X symmetry
(`mirror=-x triangles=497`); the +X half had notches along the sides. At
the walker's budgets the body
is worth it and the feet are not: decimated to the hull body's 388
triangles it keeps the boxy front and rear sections and the side panels,
where the hull is one rounded lump, while LATO.2's foot at 168 triangles is
lumpier than the fitted stepped casting.

- Mirrored body: walker 1,577 vertices and 2,619 triangles (2,810 with the hull body).
  The budget pass shares the triangles by surface area, so the body's
  larger surface takes triangles from the rest: head 304 -> 257, each foot
  168 -> 146, the other leg parts a little each (the asymmetric body, with
  more surface, left 241 and 128). With the bolts: V=1589 T=2635 N=2040,
  X 13,760/14,647 and Y 11,983/13,888 words (hull body: V=1660 T=2826
  N=2173, X 14,448 and Y 12,822).
- Hatari `b2d65b04…`, cycle-exact with Videl contention, 14 MiB, 100 frames,
  diagnostic `trex_hires_bg.tos` of each model directory:

| Walker | ms/frame | set_frame | Packet | Clear | Raster |
|---|---:|---:|---:|---:|---:|
| Hull body (before) | 500.2 (2.00 FPS) | 15.0 | 346.6 | 66.7 | 71.5 |
| LATO.2 body, asymmetric | 511.8 (1.95 FPS) | 13.5 | 349.9 | 65.8 | 81.9 |
| LATO.2 body, mirrored | 517.1 (1.93 FPS) | 14.4 | 355.8 | 65.3 | 80.8 |
| **LATO.2 body, mirrored, holes closed (current, below)** | **524.9 (1.91 FPS)** | 13.8 | 363.7 | 65.1 | 81.5 |

- Emulator figures only; not comparable with the 431.3 ms above, which
  was taken on an earlier binary.
- Fewer triangles, yet +11.6 ms (+2.3%) for the asymmetric body: the
  rasteriser stage grows by 10.4 ms. Likely cause (not profiled): the 68030
  draws the larger flat body triangles. The mirrored body adds 5.3 ms more,
  in the packet stage, with the 149 triangles the head and legs got back.
  Mirrored against the hull body: +16.9 ms (+3.4%). The scene, rig, gait and camera are unchanged. Adopted
  for the silhouette; the capture above still shows the hull body.
- `make atat_scene` rebuilt from the committed inputs gives a
  `trex_hires_bg.tos` and `TREXBGND.LOD` byte-identical to the measured
  pair (asymmetric `bf5dda38…`/`d4aace84…`; mirrored `7e9aaab2…`/`6cf8c979…`).

**Holes closed, hidden faces dropped (2026-11-25, current).** LATO.2's
body is not one closed shell: 18 loose pieces (eleven closed blocks, some
open shells, three single quads), 66 open edges and 16 edges with three or
four faces. With back faces culled (DSP, 2.3) a hole shows the background.
Blender's `holes_fill` closed none of the 17 rims, since they run through the
non-manifold edges. `blender_fit_external.py` now, by default:

- `fill=1`: after making the winding consistent, it collects the directed
  half-edges that no opposite half-edge cancels. These always split into
  closed cycles, since each face enters and leaves each of its vertices
  once. Each cycle becomes one face wound against it (9 rims filled; 8
  single triangles sandwiched between other faces stay as they are).
- `hidden=drop`: rays from 66 directions, 256x256 each, find the faces
  that can be seen from outside the part at all. The 68 others are deleted.
  They lie inside, and the ordering table would draw them and then paint
  over them. Coverage against the undropped body: 0 pixels lost in 12
  views at 360x360.
- `two_sided=0|1` (default 0): `1` writes a reversed copy, with its own
  vertices, of every face that the rays met from behind (41 here: sheets
  and flaps). This gave 0 see-through pixels in all 12 views, but it is
  drawn whenever the camera faces that side, hidden or not.

The body is now 278 vertices and 427 triangles. Measured with the same rays
and renders, from the patrol's own camera (9 frames, 640x400, Workbench with
culling): the mirrored body showed 116 see-through pixels in total (about
13 per frame, along the underside); the current one shows 1.

| Body (others fixed at 2,157 shared triangles) | Body tris | Walker V/T (with bolts) | ms/frame | set_frame | Packet | Clear | Raster | Pixels/frame | See-through, 9 game frames |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| Mirrored (before) | 496 | 1589/2635 | 517.1 | 14.4 | 355.8 | 65.3 | 80.8 | 75,233 | 116 |
| Filled + two-sided | 468 | 1670/2597 | 546.0 | 14.8 | 379.1 | 65.7 | 85.7 | 83,644 | 0 |
| **Filled, hidden dropped (current)** | **427** | **1547/2556** | **524.9** | 13.8 | 363.7 | 65.1 | 81.5 | 78,643 | **1** |
| Hidden dropped only, not filled | 412 | 1563/2541 | 503.2 | 14.2 | 340.7 | 66.2 | 81.7 | 72,539 | 116 |

- Hatari `b2d65b04…`, cycle-exact with Videl contention, 14 MiB, 100 frames;
  emulator figures only.
- Time follows the pixels written, not the triangle count. Each row has
  fewer triangles than the one before it, but the filled rims are large
  faces drawn under the outer shell, and the two-sided copies are drawn
  whenever they face the camera. Packet stage: +23.3 ms (two-sided) and
  +7.9 ms (current) against the mirrored body. Dropping hidden faces alone
  saves 15.1 ms in that stage and 13.9 ms overall: LATO.2's overlapping
  blocks had been drawing inner walls. Closing the holes costs 21.7 ms of
  that back. Current against the mirrored body: +7.8 ms (+1.5%).
- Two-sided copies are not needed for this camera. It never looks down onto
  the sheets that need them (only from above do 8,500 pixels in the
  12-view check show through).
- Budget: an external part now comes off the top of `triangles=`, and the
  rest is shared by area among the other parts (`blender_reduce_rigid.py`;
  without `external=` the split is unchanged). Before, the body's area sat
  in the pool although the body never takes more than it has. That share
  was wasted: `triangles=3450` gave 2,619. Filling the holes then took 191
  triangles from the head and legs. `make atat_scene` now passes
  `triangles=2584`: 427 for the body and 2,157 shared by area, which keeps
  the other parts within one triangle each of the mirrored build (head 200
  instead of 201; 2,113 instead of 2,123 with copies).
- DSP X 13,387/14,647 and Y 11,674/13,888 words.
- `make atat_scene` rebuilt from the committed inputs gives a
  `trex_hires_bg.tos` and `TREXBGND.LOD` byte-identical to the measured
  pair (`92e4c029…`/`924865a7…`).

Remake the body (LATO.2 through `C:\Arbeit\F030MeshLab\run.ps1 lato`, which
pins the clone and runs it in TriFlow's venv; only needed if the source body
changes):

```sh
# Y-up input: the body's faces exported in world space, (x, y, z) -> (x, z, -y)
run.ps1 lato scripts/e2e_inference.py --mesh_dir <dir with Main.obj> \
  --out_dir <out> --vert_num 60 --min_verts 30 --num_workers 0
# Z-up again: (x, y, z) -> (x, -z, y), saved as Main_zup.obj; then
blender -b -Y assets/Tutorial.blend --python tools/blender_fit_external.py -- \
  ATAT Main <out>/Main_zup.obj blender/atat/lato/body_lato.obj mirror=-x triangles=497
# (defaults fill=1 hidden=drop two_sided=0; prints EDGES, HOLES and VISIBILITY)
```

### 6.6k Reducing third-party vehicle models with TriFlow (2026-11-22)

The survey below is offline: twelve models were reduced and priced, but
not built. One of them, the TIE fighter, was then taken end to end
through bake, export, build and Hatari (end of this section).
The question was whether TriFlow (`C:\Arbeit\triflow`, run on the RTX 5090
through its Windows launcher, now `F030MeshLab\run.ps1 triflow inference.py`) can bring 1990s fan models
down to the 6.6h budget. Twelve vehicles from a scifi3d Star Wars 3DS pack
were tested, at 6,230 to 122,910 source triangles. The budget figures below
were computed with the exporter's formula. They used Q12 corner normals at
a 30° sharp angle. **None of them went through `blender_export_model.py`**.

**TriFlow on the raw meshes: 0 of 12 fit.** These models are 33 to 1,792
loose pieces. TriFlow simplifies each piece but does not merge them, and its
`face_count` target stops being a limit. A 1,000-face target with
`qem_threshold=100` gave 2,296 triangles for the 6,230-triangle Sentinel
shuttle, which is 15,486 of 14,647 X words. The 84,504-triangle Falcon became
16,113 triangles (209,131 X words). This matches the AT-AT result: 1,300 faces
gave 7,849 triangles, and 4,430 with `qem_threshold=100`. That result is why
6.6j uses `blender_reduce_rigid.py` instead.

**Voxel-fuse first, then TriFlow: 10 of 12 fit.** First, a Blender voxel remesh
at 256 voxels across the longest side turns each model into one watertight
shell. TriFlow then runs at `face_count=700` and `qem_threshold=100`, in about
6 s per model after the models load.

| Model | Source tris | V | T | N | X words |
|---|---:|---:|---:|---:|---:|
| A-wing | 66,435 | 660 | 1,416 | 1,689 | 6,038 |
| Tantive IV | 52,068 | 598 | 1,272 | 1,680 | 5,460 |
| Vulture droid | 26,512 | 620 | 1,207 | 1,346 | 5,549 |
| E-wing | 19,080 | 488 | 983 | 1,152 | 4,401 |
| N-1 | 122,910 | 478 | 927 | 731 | 4,275 |
| Sentinel shuttle | 6,230 | 425 | 854 | 910 | 3,831 |
| Snowspeeder | 97,601 | 996 | 2,181 | 2,986 | 9,155 |
| TIE fighter | 39,177 | 540 | 1,114 | 1,020 | 4,896 |
| Lambda shuttle | 12,003 | 502 | 1,068 | 1,405 | 4,584 |
| Y-wing | 70,325 | 780 | 1,649 | 1,999 | 7,111 |
| AT-ST | 89,393 | 1,237 | 3,058 | 3,987 | 14,977 (over) |
| Falcon | 84,504 | 1,711 | 4,246 | 5,778 | 26,629 (over) |

The models were also reduced with Blender's Decimate to 1,400 triangles from
the same shells. Eleven of 12 fit that way. In flat-shaded renders TriFlow
is cleaner at the same or a lower triangle count. It keeps straight panel
edges and the AT-ST's legs, where Decimate leaves spikes. These quality
judgments come from looking at renders and are not measured. Both methods
lose parts thinner than one voxel: the snowspeeder's guns and plates and the
vulture droid's wing tips. The corvette becomes a blob.

**Open for the other models:**
- Thin parts need a finer voxel grid or reduction per part.
- The AT-ST and the Falcon need a lower `face_count`.
- The pack's models are fan-made and licensed for non-commercial use only.
  The source, the TriFlow output and the build products therefore stay in
  the git-ignored `blender/tie/`.

**The TIE fighter, end to end.**
[`tools/blender_triflow_vehicle.py`](tools/blender_triflow_vehicle.py) takes
the detailed OBJ and the TriFlow OBJ and builds a copy of the trail scene:
1. **Align.** TriFlow writes in its voxel-grid coordinates, with the same
   axes as its input. A least-squares uniform scale and a bounding-box centre
   map the mesh back onto the source. For the TIE the extents agree to about
   1%.
2. **Bake.** One smart-UV page receives the source's diffuse colours times
   ambient occlusion, baked with Cycles (24 samples, 1024² downsampled to
   256²). It is quantized to 15-bit colour and 255 CLUT entries.
3. **Material and normals.** The model gets the `Falcon DSP shade`
   material, flat Q12 corner normals in `ps1_normal`, and the T-Rex's
   world-normal geometry nodes.
4. **Flight.** The model flies the T-Rex's route at an altitude. It rolls
   into turns by the yaw rate averaged over seven frames, and it bobs. Bob
   and roll are periodic over the 72-frame lap (frame 114 plays as frame 42),
   so the post-wrap frames repeat.

The tool keeps the scene's world, which carries the backdrop. The first
version cleared it for the bake, and its Blender references rendered black.

Settings: `height=5.0`, `altitude=2.9`, `bob=0.25`, `max_bank=0.4`. At the
canon height of 7.5 m, the close part of the route is out of frame.

Export and build:
- **Mesh:** 540 vertices, 1,114 triangles and 1,113 normals in one page.
  All 1,114 triangles qualify as opaque, using 255 CLUT indices.
- **DSP RAM:** 4,896 of 14,647 X words and 5,566 of 13,888 Y words.
- **Build:** `make MODEL_DIR=./blender/tie/model trex_m68030_hires_backdrop`
  gives DSP configuration `00001101sintie540v1114t1113n1112y`.
- **Determinism:** rebuilding the scene, re-exporting and rebuilding
  reproduced all four binaries byte for byte. That covers the three
  executables and `TREXBGND.LOD`.

Results on cycle-exact Hatari (`--cpu-core cycle-exact --videl-contention on
--memsize 14`):
- **Speed, 160 frames: 196.2 ms/frame (5.10 FPS).**
  - Packets: 122.9 ms.
  - Clear: 37.3 ms.
  - Rasterizer: 33.1 ms, with 43,044 pixels per frame.
  - set_frame: 2.6 ms.

  This is faster than the creature (346.6 ms) and the two-walker patrol
  (531.3 ms). The likely reason is the smaller mesh, though no profiler
  isolated it.
- **Capture:** the timing and capture builds give the same frame-100
  SHA-256 (`1dfaaccc…`).
- **Loop:** all 6 captured post-wrap frames equal their lap counterparts.
- **Blender against Hatari** (frames 1, 13, 23, 43, 52, 60, 75, 90, 105):
  - The background is exact.
  - Silhouette IoU is 0.957–0.994.
  - The mean colour difference is 1.5–4.8 green steps, higher than the
    AT-AT's 2.2.
  - The largest difference is frame 52, where a wing fills the frame face-on
    and Hatari is +4.0 G / +4.9 B against Blender.

  The comparison images show Hatari lighting the struts warmer than Blender
  where a wing faces the camera. This is not yet explained.

Emulator figures only; physical Falcon timing is unmeasured.

**Real-time capture.** The viewing build was recorded with Hatari's AVI
recorder (`--avirecord true --avi-vcodec png`), which writes one frame per
emulated VBL. TREX's 640×400 mode runs at **50 Hz**, although the AVI header
says 60 fps. The capture stays in the git-ignored `blender/tie/` because of the
model's licence. The scene starts at VBL 619, after boot and loading. In the
recording the picture changes on average every 200 ms. That figure is
counted from the video and is not a stats measurement; the viewing build has
no stats code. (Corrected 2026-11-23: the first figure, 170 ms, counted the
VBLs at 60 Hz, and every capture encoded at 60 fps played 20% fast. The
captures are now encoded at 50 fps, 3,000 frames for 60 s. Decode with
`-fflags +ignidx`, because AVIs past 1 GB lose frames from the legacy
index, and with `-an`, because the silent audio track breaks the
timestamps.) Hatari stores the 640×400 picture at about 553×339 inside a
640×480 frame, with the dummy and offscreen SDL drivers alike and with or
without `--borders`. The video is therefore cropped and rescaled. For pixel
comparisons use `fbseq.res`, not the AVI.

Rebuild, with the inputs in `blender/tie/`:

```sh
blender -b -Y TREX/scene/trex_trail.blend --python-exit-code 1 \
  --python tools/blender_triflow_vehicle.py -- blender/tie/tief3DS.obj \
  blender/tie/tief3DS_triflow700.obj blender/tie/tie_scene.blend \
  name=TIE height=5.0 altitude=2.9 bob=0.25 max_bank=0.4
make MODEL_DIR=./blender/tie/model BLEND=blender/tie/tie_scene.blend MODEL_OBJECT=TIE model_export
make MODEL_DIR=./blender/tie/model trex_m68030_hires_backdrop_run
```

**MeshAnythingV2 as an alternative reducer (2026-11-22, offline).**
MeshAnythingV2 was tested on the six models where the voxel fuse and TriFlow
did worst. It is an autoregressive artist-mesh generator, capped at 1,600
faces and conditioned on a point cloud sampled from the input. The six
models were the snowspeeder, the vulture droid, the corvette, the AT-ST, the
Falcon, and the TIE as a reference. As above, the budget figures are
computed with the exporter's formula, and the quality notes come from
looking at renders.

*Setup on native Windows:*
- **Location:** `C:\Arbeit\MeshAnythingV2`, commit `461d3b6`, with its own
  `.venv`: Python 3.12, torch 2.11+cu128, transformers 4.39.3, optimum
  1.18.0, numpy 1.26.4.
- **Local patches:** three, with no CUDA build.
  1. Eager attention instead of `flash_attention_2`. optimum's
     BetterTransformer then uses PyTorch SDPA.
  2. A 4D causal-mask branch in `shape_opt.py`, which otherwise accepts
     only flash attention.
  3. Output names from `os.path.basename`. `main.py` split paths on `/`,
     which fails on Windows.
- **Speed:** about 2 minutes per model on the RTX 5090 laptop GPU, with the
  weights from `Yiwen-ntu/meshanythingv2`.
- **Licence:** S-Lab 1.0, non-commercial.

*Results:* all twelve outputs fit the budget at 571–2,082 triangles and
3,240–11,968 X words. Shape quality decides which tool to use.

| Model | Voxel + TriFlow | MeshAnythingV2 `--mc --mc_level 8` |
|---|---|---|
| Vulture droid | 1,207 T; wing tips lost | 1,985 T; **thin wing blades kept** |
| AT-ST | 3,058 T; over budget | **1,288 T; legs and gun kept** |
| Corvette | 1,272 T; a blob | 1,509 T; blocky but legible |
| Snowspeeder | 2,181 T; plates and guns lost | 2,082 T; **wrong shape** |
| Falcon | over budget | 571 T; **wrong shape, half missing** |
| TIE | 1,114 T; good | 864 T; wings only, ball and struts missing |

On the raw mesh without `--mc`, MeshAnythingV2 is worse. It gives
staircase blocks on the corvette, the AT-ST and the Falcon, which suggests
its 128-level coordinate grid. The vulture droid is the exception and comes
out about as well as with `--mc`.

The failures are large, many-part models where the output ends before the
whole shape is covered. Neither tool wins on every model. Choose per model:
MeshAnythingV2 with `--mc` for thin-bladed or truss-like shapes, voxel plus
TriFlow for compact hulls.

**Per-part reduction and bake (2026-11-22): the best result so far, offline
only.** Both AI reducers treat the model as one surface. That is what loses
thin parts and merges separate pieces. These 1990s models are built from many
named objects: 323 for the TIE, 97 for the snowspeeder, 58 for the Falcon.
They were reduced the way the AT-AT was (6.6j), part by part.

[`tools/blender_vehicle_source.py`](tools/blender_vehicle_source.py) builds
the source. It joins the OBJ's objects into one mesh, with one vertex group
per object and a rest-pose armature of one bone per group. It centres and
scales the mesh. It converts unreadable GIF textures to PNG; Blender reads no
GIF, and without the conversion the bake took Blender's magenta placeholder.
It also writes the MTL diffuse colours as a `colours=` option.

`blender_reduce_rigid.py` gained three opt-in options. Their defaults leave
the AT-AT path's code unchanged, but `make atat_scene` has not been re-run to
confirm identical output.
- `size=extent` scales every length by the longest side instead of the
  height, for flat ships.
- `inside=any` drops a hull inside any larger hull. The TIE's wing ribs then
  vanish into the wing slab and survive as texture.
- `textures=1` bakes a material's image through the source UVs.

The reduction keeps each piece's convex hull, sized by area, and source faces
for named parts. For the Falcon those are the main body (`mf_main_bo*`), so
the mandible gap stays open. Then the detail is baked onto 256×256 pages.

| Model | Source tris | Result | 7V + T words | Settings |
|---|---:|---:|---:|---|
| TIE | 39,177 | 861 V, 1,242 T, 120 parts | 7,269 | `triangles=1400`, one page |
| Snowspeeder | 97,599 | 561 V, 866 T, 64 parts | 4,793 | `textures=1`, 2 pages |
| Falcon | 84,494 | 1,169 V, 1,461 T, 170 parts | 9,644 | `textures=1`, `surfaces=mf_main_bo*`, `min_piece=0.07`, `min_triangles=4`, 2 pages |

The first Falcon run, with the default `min_piece=0.045` and
`min_triangles=8`, kept 280 parts. At 8 triangles each that is 2,174
triangles, over budget.

Visual comparison with the sources, from renders:
- **TIE:** wings, frames, struts and wing hubs are right. Only the ball is
  angular.
- **Snowspeeder:** keeps both guns, the cockpit, the engines, the flaps, the
  red markings and the rear cooler. These are the parts voxels, TriFlow and
  MeshAnythingV2 all lost or mangled.
- **Falcon:** keeps the mandibles, the cockpit tube and the disc outline. The
  radar dish is lost as a small piece, and the main page's texels are coarse
  across the 34 m hull.

The TIE and the Falcon have not been exported or run on Hatari yet. Their
normal counts, X/Y words and frame cost are therefore unknown. The bake
shows the source's own textures and colours, so missing archive textures
still show as flat colour.

**The snowspeeder on Hatari.** `blender_triflow_vehicle.py` now also takes
a `blender_reduce_rigid.py` result: `-- <low.blend> <object> <out.blend>`.
It drops the rig, turns each page material into a `Falcon DSP shade`
material with the same image, and adds flat Q12 normals. The route flight is
unchanged.

The restructuring was checked against the TIE: its scene, rebuilt and
re-exported, gives a model directory identical to the measured one. Only the
directory and `.blend` names in two generated headers differ.

The snowspeeder flies at a 1.1 m centre height. At 2.2 m it was above the
1.65 m eye-level camera, which then saw mostly the belly. It uses `bob=0.12`,
`bank=8.0` and `max_bank=0.45`.

Export and build:
- **Mesh:** 561 vertices, 866 triangles and 611 normals in two pages. All 866
  triangles qualify as opaque, using 254 CLUT indices in each page.
- **DSP RAM:** 4,795 of 14,647 X words and 3,818 of 13,888 Y words.
- **DSP configuration:** `00001101sinsnowspee561v866t611n610y`.

Results on cycle-exact Hatari (same settings as the TIE):
- **Speed, 160 frames: 169.9 ms/frame (5.89 FPS).**
  - Packets: 111.5 ms.
  - Clear: 30.8 ms.
  - Rasterizer: 24.0 ms, with 43,313 pixels per frame.
  - set_frame: 3.2 ms.
- **Capture:** the timing and capture builds give the same frame-100
  SHA-256 (`0af8b659…`).
- **Loop:** all 6 captured post-wrap frames equal their lap counterparts.
- **Blender against Hatari** (the same nine frames as the TIE):
  - The background is exact.
  - Silhouette IoU is 0.915–0.983.
  - The mean colour difference is 2.5–5.7 green steps.
  - The lowest IoU is frame 60, the closest pass. There Hatari lacks a sliver
    under the nose that Blender draws. This fits the DSP's 64-unit near-plane
    drop of whole triangles, but no near-plane-only build has confirmed it.

Emulator figures only; physical Falcon timing is unmeasured.

Rebuild, with the inputs in the git-ignored `blender/vehicles/snowspeeder/`:

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/blender_vehicle_source.py -- \
  blender/vehicles/snowspeeder/snowspeeder3_MAX5_3DS_.obj \
  blender/vehicles/snowspeeder/snowspeeder_source.blend name=snowspeeder length=5.3
blender -b -Y blender/vehicles/snowspeeder/snowspeeder_source.blend --python-exit-code 1 \
  --python tools/blender_reduce_rigid.py -- snowspeeder "snowspeeder rig" \
  blender/vehicles/snowspeeder/snowspeeder_low.blend size=extent inside=any textures=1 \
  triangles=1400 ambient=0.6 'pages=rss_body*,rss_bottom*,rss_detail*;*' \
  "$(cat blender/vehicles/snowspeeder/snowspeeder_source_colours.txt)"
blender -b -Y TREX/scene/trex_trail.blend --python-exit-code 1 \
  --python tools/blender_triflow_vehicle.py -- blender/vehicles/snowspeeder/snowspeeder_low.blend \
  "snowspeeder low" blender/vehicles/snowspeeder/snowspeeder_scene.blend \
  name=Snowspeeder altitude=1.1 bob=0.12 bank=8.0 max_bank=0.45
make MODEL_DIR=./blender/vehicles/snowspeeder/model \
  BLEND=blender/vehicles/snowspeeder/snowspeeder_scene.blend MODEL_OBJECT=Snowspeeder model_export
make MODEL_DIR=./blender/vehicles/snowspeeder/model trex_m68030_hires_backdrop_run
```

**The Falcon on Hatari.** The per-part Falcon (1,461 triangles) is scaled
by 0.35 to 11.9 m, the T-Rex's length, and faces −Y. It flies at a 2.4 m
centre height with `bob=0.15`, `bank=6.0` and `max_bank=0.3`.

Export and build:
- **Mesh:** 1,169 vertices, 1,461 triangles and 1,160 normals in two pages,
  all qualified as opaque.
- **DSP RAM:** 9,646 of 14,647 X words and 6,701 of 13,888 Y words.
- **DSP configuration:** `00001101sinfalcon1169v1461t1160n1159y`.

Results on cycle-exact Hatari:
- **Speed, 160 frames: 445.0 ms/frame (2.25 FPS).**
  - Packets: 370.0 ms.
  - Clear: 40.4 ms.
  - Rasterizer: 28.2 ms, with 180,124 pixels per frame.
  - set_frame: 5.8 ms.
- **Why it is slower:** it has 1.7× the snowspeeder's triangles but 4.2× its
  pixels, and nearly all the extra time is in the packet stage. That stage
  is not DSP time alone: the 68030 draws streamed triangles and records on
  arrival inside it (4.1f), and the rasterizer stage is only what is left
  to draw after the last chunk. 7.4k's sweep shows both processors are busy
  with these pixels and that the frame is bound by their combined per-pixel
  cost. A large ship that fills much of the frame costs more than its
  triangle count suggests.
- **Capture:** the timing and capture builds give the same frame-100
  SHA-256 (`d4ebc12c…`).
- **Loop:** all 6 post-wrap frames are identical.
- **Blender against Hatari** (the same nine frames):
  - The background is exact.
  - Silhouette IoU is 0.979–0.990.
  - The mean colour difference is 2.9–4.1 green steps.

The real-time capture is kept in the git-ignored `blender/vehicles/falcon/`.
Emulator figures only.

**The Battlefront II X-wing on Hatari (2026-11-23).** The model comes from
Star Wars Battlefront II (2017). Headless Frosty reads it with profile
`starwarsbattlefrontii`, as for the 2015 game. The game's assets and every
derived file stay in the git-ignored `blender/swbf2/`.

The game stores each vehicle twice: as part meshes ("clusters") and as one
whole-model `*_static_donotuse_mesh` with six LODs. Of the 68 whole-model
vehicle meshes, nearly all have a LOD between about 450 and 2,500 triangles.

The T-65's own LODs don't fit as they are:
- **LOD5:** 568 triangles. It is cheap and has a readable silhouette.
- **LOD4:** 3,498 triangles and 2,114 vertices after welding, over the
  exporter's V ≤ 2,048 (6.6h).
- **LOD UVs:** they run from −1.78 to 1.0, because the game tiles its
  textures. The game-LOD route used for the 2015 snowspeeder clamps UVs to
  0..1, so it can't take them.

The model therefore goes through the bake route (the OBJ form of
`blender_triflow_vehicle.py`):
- **Bake source:** LOD3 (6,918 triangles). LOD0's red markings are separate
  alpha-blended decal sections, which an RGB bake can't composite. LOD3 has
  them in its texture mapping.
- **Mesh:** LOD4, decimated in Blender with collapse and X symmetry to 1,600
  triangles.
- **Pages:** two 256×256 pages, one for the wings and one for the rest
  (`pages=Mat_XWing_Wings*;*`).
- **Scale and flight:** scaled to 1.7 m height (8.9 m long, factor 0.716).
  It flies at 2.4 m with `bob=0.2`, `bank=8.0` and `max_bank=0.6`.

**Fix: the bake wrote textures in linear light.** A textured source baked
about half as bright as its texture: the T-65 wing texture averages 145, the
first page 76. Blender decodes an sRGB image to linear before the Emission
bake, while the page is stored and shown as `Non-Color`. Untextured sources
were not affected, because their MTL colours pass through raw. The bake now
marks each source image `Non-Color`.

This affects every textured bake made before the fix. Of the trail models
that is the Battlefront 2015 TIE (`blender/swbf/tie`). It has been rebaked
with its original options (`'pages=Wings_Mat;*' two_sided=Wings_Mat`). The
geometry is unchanged: 1,199 vertices, 2,700 triangles and 971 normals.
Its page averages rose from 73 and 76 to 103 and 115.

The rebaked TIE was checked the same way:
- **Speed, manual timing:** 601.7 ms/frame (1.66 FPS), with 123,484 pixels
  per frame (7.4k).
- **Capture:** frame 100 is `c0a72fe9…` in both builds.
- **Loop:** all 6 post-wrap frames are identical.
- **Blender against Hatari:**
  - The background is exact.
  - Silhouette IoU is 0.942–0.989.
  - The mean colour difference is 3.9–10.0 green steps.
  - The 10.0 is frame 52, the closest pass, where Hatari is brighter (bias
    +9.5 green). The pre-fix capture shows the same bias against the
    pre-fix renders (+10.6), so it predates the fix. It is an open mismatch
    between the Blender shade model and the Falcon's at that pose, not
    explained yet.

The scifi3d models used MTL colours and are unaffected.

**Fix: the TIE's wing page was 94% empty.** Texture density measured from
the bake, as texels per metre of surface:

| Page | Automatic unwrap | Planar wings |
| --- | ---: | ---: |
| TIE wings | **4.6** (6% of the page covered) | **49.7** |
| TIE body | 47.6 (51% covered) | 42.5 |
| TIE rims and struts (body page) | 4.6 | 13.6 |

For comparison: X-wing wings 11.6 and body 27.1; snowspeeder main page 24.0.

A 2.7 m² panel triangle had 59 texels, so the panels showed as large
blocks at the close pass. The cause is the automatic unwrap (smart
project, then pack islands). The wing rims are long, thin, hollow
hexagonal islands, and their bounding boxes set the scale for every
island on the page.

`blender_triflow_vehicle.py` has a new option, `planar=<sections>`:
- **Panels.** Faces of those sections within `planar_angle` (35°) of the
  area-weighted dominant normal axis are projected onto that plane. Both
  wings, front and back, then share one hexagon that fills the page.
- **Rims and struts.** The other faces of those sections (1,128 of 2,144)
  move to the last page. There each gets one cell in a band at the bottom
  (`strip_band`, 0.2 of the height), and the page's own islands take the
  rest.

Two more changes came with it:
- **Page selection.** Faces are now selected per page with bmesh in
  face-select mode. `material_slot_select` in vertex-select mode can also
  pull in other pages' faces whose corners are all selected, and those took
  space in the earlier page's packing.
- **Effect on other models.** Rebaked with the new tool and no new option,
  the X-wing's body UVs are identical and its wing islands move, at the same
  density (11.6 vs 11.7 texels per metre). Two runs of the new tool bake
  identical pages. The measured X-wing build keeps the earlier bake.

The game's own wing colour texture has plain dark panels; their fine
relief is in the normal map, which the colour bake does not use. The planar
page reproduces the colour texture: frame, spokes and hub.

The TIE rebuilt this way, with the same geometry and `stream.mk`, on manual
timing:
- **Speed:** 614.9 ms/frame (1.63 FPS), against 601.7 ms with the
  automatic unwrap, both on Hatari `19bf994e…`. On the rebuilt
  `5c5b56fb…`, which adds the ST-RAM long-write wait, it is 620.0 ms (7.4k).
  - Raster: 120.2 → 129.2 ms.
  - Packets: 431.1 → 435.3 ms.
  - The pixel count is identical (123,484 per frame).
  - Finer texels give fewer repeated texture reads per pixel run. More
    68030 data-cache misses would explain the +13.2 ms (+2.2%), but this is
    an inference: no cache counter exists.
- **Capture:** frame 100 is `1012b3c5…` in both builds.
- **Loop:** all 6 post-wrap frames are identical.
- **Blender against Hatari:**
  - IoU is 0.942–0.990.
  - The mean colour difference is 3.4–9.4 green steps.
  - Frame 52's brightness bias remains (+8.8 green).

Rebuild options for the TIE:
`'pages=Wings_Mat;*' two_sided=Wings_Mat planar=Wings_Mat`.

The baked pages were also checked by eye. At `ambient` 0.55, 0.7 and 0.85
the X-wing reads white-grey with red markings at 0.55 and 0.7. 0.55, the
default, was kept.

Export and build:
- **Mesh:** 1,096 vertices, 1,600 triangles and 1,411 normals in two pages.
  All triangles qualify as opaque.
- **DSP RAM:** 9,274 of 14,647 X words and 7,620 of 13,888 Y words.
- **DSP configuration:** `00001101sinxwing1096v1600t1411n1410yl3072`.
- **Stream setting:** `stream.mk` holds share 256 and limit 3072 (7.4k).

Results on cycle-exact Hatari with the fork's MC68030 manual timing (2.7b;
`build-ucrt64-030t`, `HATARI_CPU030_TIMING=manual`, Videl contention, 14 MiB):
- **Speed, 160 frames: 324.5 ms/frame (3.08 FPS).**
  - Packets: 252.0 ms.
  - Clear: 33.8 ms.
  - Rasterizer: 29.2 ms, with 70,974 pixels per frame.
  - set_frame: 9.0 ms.
- **Capture:** the timing and capture builds give the same frame-100
  SHA-256 (`cb363a36…`).
- **Loop:** all 6 post-wrap frames are identical.
- **Blender against Hatari** (the same nine frames as the TIE):
  - The background is exact.
  - Silhouette IoU is 0.944–0.975.
  - The mean colour difference is 2.5–4.4 green steps.

These figures were taken on the manual timing model and are not comparable
with the default-core TIE, snowspeeder and Falcon figures above. On the
September build that model is still 1.20× optimistic against the physical
Falcon (2.7b).

The real-time capture is 60 s at 50 fps, one frame per VBL (see the TIE's
capture note above). The picture changes 2.95 times a second. It is kept
in `blender/swbf2/xwing/`. Emulator figures only.

Rebuild, with Frosty's export of
`gameplay/vehicles/air/xwing_t65/vehicle_air_xwing_t65_static_donotuse_mesh`
split into one OBJ per LOD, each with an MTL of its RGB colour textures:

```sh
blender -b --python decimate_obj.py -- xw_lod4.obj xw_lod4d.obj 1600   # collapse, X symmetry
blender -b -Y TREX/scene/trex_trail.blend --python-exit-code 1 \
  --python tools/blender_triflow_vehicle.py -- blender/swbf2/xwing/xw_lod3.obj \
  blender/swbf2/xwing/xw_lod4d.obj blender/swbf2/xwing/xwing_scene.blend \
  name=XWing height=1.7 altitude=2.4 bob=0.2 bank=8.0 max_bank=0.6 'pages=Mat_XWing_Wings*;*'
make MODEL_DIR=./blender/swbf2/xwing/model \
  BLEND=blender/swbf2/xwing/xwing_scene.blend MODEL_OBJECT=XWing model_export
make MODEL_DIR=./blender/swbf2/xwing/model trex_m68030_hires_backdrop_run
```

### 6.6l The backdrop trail at 256x224: TREX_LORES (2026-11-26)

Before this, the backdrop build existed only at 640x400 (`TREX_BACKDROP`
failed without `TREX_HIRES`). `-DTREX_HIRES -DTREX_LORES -DTREX_BACKDROP`
now runs the whole TREX_HIRES pipeline at 256x224: span stream, the DSP's
band table for the delta clear, backdrop restore and ground shadow. It runs on
the default build's own true-colour mode, with its RGB/TV and VGA Videl
timings (6.6). The whole 256x224 is rendered; there is no 240-column window.

- **Host:** `SCREEN_*` and `VIDEO_SCREEN_*` are 256x224 under `TREX_LORES`.
  The Videl block takes the default build's branch, so VGA works, unlike
  the 640x400 build. The DSP image is `TREXBGLO.LOD` and the picture
  `backdrop_256x224.bin` (114,688 bytes, 28 whole 4 KiB pages). Everything
  else in the TREX_HIRES and TREX_BACKDROP code was already written in
  `SCREEN_WIDTH`, `SCREEN_HEIGHT` and `FRAMEBUFFER_STRIDE`.
- **DSP:** `LORES=1` is valid only with `HIRES=1`. It changes only
  `SCREEN_WIDTH`/`SCREEN_HEIGHT`; the three-unit span header and the band
  table stay. Its configuration id adds `l` (`00001101sinl...`), and the
  default identities are unchanged.
- **Make:** `make model_export MODEL_BACKDROP=backdrop_256x224.bin ...` for
  a 256x224 scene, then `make MODEL_DIR=... trex_m68030_lores_backdrop[_run]`.
  `blender_export_falcon.py` accepts a 640x400 or a 256x224 camera, and the
  backdrop image must match the render size.
- **Regression:** the committed 640x400 AT-AT patrol build
  (`MODEL_DIR=./blender/atat/model_patrol trex_m68030_hires_backdrop`) is
  byte-identical after the change (`92e4c029…`/`924865a7…`).

**Pixel aspect.** A 256x224 pixel is 2.5 640x400 pixels wide and two
interlaced lines tall. The 640x400 scene lens fx/fy = 892/842 therefore
becomes 357/421 here (892 x 0.4, 842 / 2): a pixel about 1.18 times as wide
as tall. The Videl timing agrees: 256 pixels at 25.175 MHz / 4 fill about
40.7 µs of a 52 µs PAL line, with 288 visible lines, so about 1.17. That is
an estimate from the timing, like 6.6a's 0.92; it has not been measured on a
TV. The default T-Rex build uses "256 wide = 320 square" instead (1.25,
`PS1_PROJECTION_X/Y` 746/933), as the original does by its viewing scale (section 1.6, "The shape of a pixel"). Hatari draws these pixels at about 0.91 by
default. The fork's `--pixel-aspect 1.18` shows them as a TV would.

The matte is painted at 256x224 (`make_snow_backdrop.paint(size=,
row_scale=)`), not squeezed from 640x400. Its 224 lines show 12 rows more
sky and snow above and below than the 640x400 frame. The 640x400 output of
`paint` is byte-identical to before.

**First scene: Afterglow** (`three-patrol/`, the Battlefront 2015 AT-AT walk
on the graded glacier matte; game-derived files stay in the ignored
`blender/swbf/patrol/`). `build_scene.py` writes `afterglow.blend`
(640x400) and `afterglow_lo.blend` (256x224) from the same scene.

- The walker now crosses the glacier instead of walking on the spot. The
  controller's forward travel, 8.5 game units (4.5 m) a stride, used to be
  subtracted for a tracking shot. It still leaves the per-frame pose but
  comes back as the object's (and the shadow's) own motion along -Y: two
  strides centred on the old spot, 214 samples, 26.7 s, then the loop
  restarts.
- The stride poses still repeat exactly, so the exporter keeps 107 unique
  poses of 214 samples (398,040 bytes). The three.js player
  (`afterglow.html`) shows the same walk: `pack_web.py` reads the
  per-sample transforms, and the duration is now per stride times strides.

Hatari `b2d65b04…`, cycle-exact with Videl contention, 14 MiB, 100 frames,
diagnostic `trex_*_bg.tos` of each model directory (620 vertices, 1,024
triangles):

| Afterglow | ms/frame | set_frame | Packet | Clear | Raster | Pixels/frame |
|---|---:|---:|---:|---:|---:|---:|
| 640x400 (`TREXBGND.LOD`) | 279.1 (3.58 FPS) | 5.9 | 157.8 | 54.0 | 60.9 | 46,542 |
| **256x224 (`TREXBGLO.LOD`)** | **123.7 (8.08 FPS)** | 5.5 | 98.6 | 12.4 | 6.7 | 9,221 |

- Emulator figures only.
- At 256x224 the frame is DSP-bound: the packet stage is 80%. The
  rasteriser falls to 6.7 ms and the clear to 12.4 ms with a fifth of the
  pixels.
- 8.08 FPS is about the scene's own rate (321/40 = 8.03 samples a
  second), so the 256x224 build plays the walk at close to real time in
  Hatari.
- Measured pair: `72a61dd0…` (`trex_lores_bg.tos`), `60f04584…`
  (`TREXBGLO.LOD`); 640x400: `88abd021…`, `acea58f6…`.
- Checked by eye in a 52 s Hatari AVI recording (`--avirecord`): backdrop,
  shadow and walk are correct.

```powershell
$blender = 'C:/msys64/ucrt64/bin/blender.exe'
& $blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
# MSYS2 UCRT64 shell:
make model_export BLEND=blender/swbf/patrol/afterglow_lo.blend MODEL_OBJECT=ATAT \
  MODEL_DIR=./blender/swbf/patrol/model_lo MODEL_BACKDROP=backdrop_256x224.bin
make MODEL_DIR=./blender/swbf/patrol/model_lo trex_m68030_lores_backdrop_run
```

**The game's LOD4 walker at 256x224 (2026-11-26).** `AFTERGLOW_LOD=4`
makes `build_scene.py` build the walker from the game's LOD4. The scenes are
`afterglow_lod4[_lo].blend` and the Falcon pair is in
`blender/swbf/patrol/falcon_lod4_lo/`. LOD4 has 4,722 triangles (LOD5:
1,024). Rigged as it comes, it does not fit and does not walk properly.
`game_lod_mesh` fixes it in six steps, each found in renders:

1. **Weld per part.** Each FBX vertex belongs to one part (`PART_<id>`).
   Welding only within a part leaves 3,170 vertices.
2. **Mirror.** The game mesh is not symmetric: 264 vertices have no mirror
   partner, the body shell by up to 1.08 units. The +X half is kept and
   mirrored, and the copies take the partner part ids (+23).
   - The mirrored faces must be reversed explicitly
     (`bmesh.ops.mirror` keeps their corner order, which turns them
     inside out).
   - Recalculating normals is no use on LOD4's open, overlapping parts.
   - Without this the right side of the body was culled away.
3. **Loose pieces get their own joints.** A part can hold pieces the rig
   moves separately:
   - Each foot pad carries four toe plates. The inner one is parked at the
     body centre in the bind pose, and pinned to the pad it floated between
     the feet.
   - Each thigh carries two pistons and a guide.
   - A piece now follows a `Toe*`, `LegPiston1/2` or `LegGuide` joint
     whose pivot lies within 0.25 rig units of it: 28 pieces.
   - LOD4's other extra parts (hydraulics, hinges, inner back toes) follow
     the joint nearest their centre. The right side always takes the
     mirrored joint.
4. **Ground pieces are dropped.** The weak point, a neck piece and parts
   23 and 46 lie flat on the ground in the bind pose and follow body or
   root joints. No joint of the walk lifts them, so they stayed on the snow
   under the walker. 222 vertices.
5. **Hidden faces are dropped.** 360 faces are met by no outside ray in six
   walk poses (42 directions, 128x128 rays). A face is kept if it or its
   mirror image is seen.
6. **Symmetric collapse to the budget.** Loose pieces of up to 12 triangles
   (hatches, plates, rods: 55 pieces, 366 triangles) skip the collapse,
   which had turned a side hatch's two triangles into one. The big pieces
   share the rest.

At 2,300 triangles (2,400 overflowed DSP X by 68 words): V=1724 T=2300
N=1714, X 14,370/14,647 and Y 10,326/13,888 words. The 107 poses take
1,106,808 bytes of host RAM.

Hatari `b2d65b04…`, cycle-exact with Videl contention, 14 MiB, 100 frames:

| Afterglow 256x224 | ms/frame | Packet | Clear | Raster | Pixels/frame |
|---|---:|---:|---:|---:|---:|
| LOD5 (1,024 triangles) | 123.7 (8.08 FPS) | 98.6 | 12.4 | 6.7 | 9,221 |
| LOD4 as rigged, 2,398 triangles (body inside out on one side) | 258.2 (3.87 FPS) | 227.4 | 12.6 | 2.8 | 13,479 |
| LOD4 revised, 2,300 triangles | 246.2 (4.06 FPS) | 215.2 | 12.0 | 3.4 | 12,531 |
| **LOD4 revised, LATO.2 head baked (current, below)** | **244.5 (4.09 FPS)** | 213.8 | 12.2 | 2.8 | 12,531 |

- Emulator figures only.
- The packet stage (DSP) is 87% of the frame. Measured pair:
  `9c91e41b…`/`0fd865b2…`.
- Painter's order is not the problem here. A depth-buffered render
  and an average-z sorted one (the OT key), both from the scene camera,
  disagree on 0.04–0.09% of the walker's pixels for LOD5 and LOD4 alike.

**LATO.2 on the body and head shells lost.** The test had the same budget
for both (body 300, head 160 triangles), rest as above. Switches:
`AFTERGLOW_SHELLS_DUMP`, `AFTERGLOW_SHELLS`, `AFTERGLOW_SHELL_LOD`; off by
default.

- **From LOD4's own shells:** the largest pieces are only 284 and 280
  triangles, below LATO.2's floor. The body was fused from its 662-triangle
  panels. Copying texture coordinates from the nearest game face then
  striped it, because the remesh does not follow the panels.
- **From LOD2 (same atlas; body 5,712, head shell 522 triangles), 60 and
  120 vertices:** cleanly textured. But the body became large flat facets
  and lost the recessed side panel and the armour plates that the collapse
  keeps.

The collapse stays for the body; the head was then redone with a baked page and adopted (below). Comparison: `blender/swbf/patrol/lod4_shell_compare.png`.

Why LATO.2 lost, measured stage by stage. Shape error is against LOD2's
shell: mean surface distance both ways over 20,000 samples each way, as a
percentage of the shell's longest side.

| Shell | LATO.2 raw | Mirrored | Collapsed to budget | In scene | Collapse of LOD4, in scene |
|---|---:|---:|---:|---:|---:|
| Body (300 triangles) | 0.84% | 0.80% | 0.82% | 0.75% | **0.24%** |
| Head (160 triangles) | 0.41% | 0.40% | 0.63% | **0.96%** | 1.36% |

| Texel density off by > 4x | Body | Head |
|---|---:|---:|
| Collapse | 2% | 2% |
| LATO.2 from LOD4 | 66% | 42% |
| LATO.2 from LOD2 | 70% | 34% |

- **Texture coordinates are the main cause.** Taking each corner's
  coordinate from the nearest game face cannot work for a new topology.
  - From LOD4, 43-65% of the triangles bridge separate texture islands,
    which gives the stripes.
  - From LOD2, 10% of the body triangles shrink to zero texture area,
    which gives flat smears.
  - Doing it properly needs new UVs and a bake into the shells' own
    texture page.
- **Body shape:** LATO.2's own output is 3.5x further from LOD2 than the
  collapse of the game's LOD4 body. LOD4 is a hand-made LOD that already
  follows LOD2 closely. LATO.2 at 60 vertices sits at its floor (about 250
  vertices; its default minimum is 200, `--vert_num` defaults to 2,000).
  At 120 vertices it adds sliver triangles across the panels.
- **Head shape:** LATO.2 is more accurate than the collapse (0.96% against
  1.36% in scene). Halving it to 160 triangles costs the most (0.41% ->
  0.63%).
- **Not causes:**
  - The conditioning views of the Windows renderer stand-in are clear
    quarter views.
  - The mirror step and the box fit add no measurable error.

**The head done properly: LATO.2 shape, a baked page of its own (current
default of `AFTERGLOW_LOD=4`).** The source is LOD2's head shell and LATO.2
runs at 60 vertices. Its result is kept in the ignored
`blender/swbf/patrol/lato/Head_pred.obj`. `AFTERGLOW_SHELLS=` (empty) builds
the collapsed head instead.

- **Bake:** the head shell is smart-projected onto new texture coordinates.
  LOD2's atlas colours are baked onto them (emission, selected to active,
  the atlas read as stored values), grown into the gaps, and written as a
  second 256x256 page (`afterglow_head_page.png`).
- **Rest of the walker:** the body and everything else stay on the
  collapse.
- **Texture:** the new page has 0% of its triangles off by more than 4x
  (the atlas page: 2%).
- **Shape:** the head's error in the scene is 0.96% against 1.36% for the
  collapse. It is 160 triangles, the same as before.
- **Budget:** V=1729 T=2299 N=1759, X 14,404 and Y 10,413 words; 2 texture
  pages, all 2,299 triangles qualified.
- **Hatari** (`b2d65b04…`, cycle-exact with Videl contention, 100 frames):
  244.5 ms/frame (4.09 FPS) against 246.2 ms with the collapsed head; set_frame
  15.1, Packet 213.8, Clear 12.2, Raster 2.8 ms. Emulator figures only;
  pair `92082450…`/`4687d3ca…`.
- **At 256x224 the head covers about 30x20 pixels.** The baked head reads
  slightly rounder and smoother there, and the difference is small.
- The default build gives the measured pair byte for byte. The Falcon pair
  is in `blender/swbf/patrol/falcon_lod4_lo/`.

```powershell
# Only to remake the head: dump LOD2's head shell, run LATO.2 through F030MeshLab
$env:AFTERGLOW_LOD = 4; $env:AFTERGLOW_SHELLS_DUMP = 'C:/Arbeit/triflow/out/lato_lod2/in'
& $blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
Remove-Item Env:AFTERGLOW_SHELLS_DUMP
#   C:\Arbeit\F030MeshLab\run.ps1 lato scripts/e2e_inference.py --mesh_dir <in> --out_dir <out> --vert_num 60 --min_verts 30 --num_workers 0
#   copy <out>/Head_pred.obj to blender/swbf/patrol/lato/
# The scenes (2,300 triangles, LATO.2 head baked) and the Falcon build:
$env:AFTERGLOW_LOD = 4
& $blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
# MSYS2 UCRT64 shell:
make model_export BLEND=blender/swbf/patrol/afterglow_lod4_lo.blend MODEL_OBJECT=ATAT \
  MODEL_DIR=./blender/swbf/patrol/model_lod4_lo MODEL_BACKDROP=backdrop_256x224.bin
make MODEL_DIR=./blender/swbf/patrol/model_lod4_lo trex_m68030_lores_backdrop_run
```

**Walking fixture rebuild (2026-11-27).** Fresh Battlefront (2015) FBX and
Arctic/Walker Assault bank extraction reproduced the LOD4 walking model with
1,729 vertices, 2,299 triangles and 1,759 deduplicated corner normals. The
exporter wrote 107 unique poses across 214 scene samples, with 14,404 X words
and 10,413 Y words. The rebuilt 256x224 TOS and DSP LOD matched the saved
LOD4 pair byte for byte. Hatari 2.6.1-devel ran 2,700 VBLs, exited with
status zero and recorded the walker moving through distinct poses. See the
[asset conversion guide](docs/asset-conversion.md#walking-at-at-conversion-fixture)
for the source and conversion entry points.

**The mesh lab: every walker variant scored at 256x224 (2026-11-27,
offline).** The question was whether AI tools can raise the LOD4 walker's
quality within the DSP limits. A three.js page (`three-patrol/lab.js`, bundled
by `lab_build.mjs` into the ignored `blender/swbf/patrol/lab/`) draws every
variant at 256x224 and scores it against a reference.

- **Variant data.** `lab_pack.py` reads a Falcon model directory: TMD, pose
  bank, sample path and CLUT pages. Each candidate therefore went through
  `blender_export_model.py` and `blender_export_falcon.py` and passed their
  DSP limits.
- **Reference.** `lab_reference.py` writes a Blender scene with the same
  transforms and no limits. Its camera-space vertices agree with the Falcon
  export to within 0.5 model units.
- **The reference mesh** is the game's LOD2, built by `build_scene.py`
  (`AFTERGLOW_LOD=2`, no collapse): 15,880 triangles after the same cleaning
  steps, drawn with the 512x512 atlas and 4x4 supersampled.
  - Unmapped LOD2 parts now follow the joint of the nearest mapped geometry.
    LOD4 has no unmapped parts, so it is unaffected.
- **Rendering.** Candidates are drawn like the Falcon: nearest-texel CLUT
  pages, 5-bit texels, one sample per pixel. All variants share the camera,
  lights and shade ramp.
- **Scores.** Silhouette IoU against the reference's half-covered pixels,
  and mean CIE76 ΔE over the union of both silhouettes. Part columns
  average over the reference's own head, body or other pixels. 36 samples:
  every 6th of 214.
- **Ceiling row.** The LOD2 geometry drawn through the Falcon atlas page
  shows what any 256x224 Falcon mesh could reach.
- These are image scores in the browser only; no Hatari timing was taken
  for the new variants.

| Variant (2,279–2,300 triangles unless noted) | IoU | ΔE | Head | Body | Legs etc. |
|---|---:|---:|---:|---:|---:|
| Ceiling: LOD2 through the Falcon page (15,880, not deployable) | 98.96% | 5.25 | 5.29 | 4.58 | 5.60 |
| **LOD4 head collapsed to 124, fitted to LOD2, baked** | **94.34%** | **7.75** | 7.05 | 5.72 | 8.89 |
| LOD4 head collapsed to 124, baked | 94.23% | 7.76 | 7.20 | 5.72 | 8.89 |
| LOD4 collapse everywhere | 94.13% | 7.76 | 7.22 | **5.69** | 8.90 |
| LOD4 head at 160, fitted, baked | 93.97% | 7.86 | 6.25 | 6.26 | 8.98 |
| MeshAnything V2 from the LOD4 head, at 160, baked | 93.95% | 7.87 | **6.24** | 6.27 | 8.98 |
| The same, fitted | 94.01% | 7.86 | 6.30 | 6.27 | 8.98 |
| LOD4 head at 160, baked | 93.87% | 7.88 | 6.46 | 6.26 | 8.98 |
| LOD2 head shell collapsed to 160, baked | 93.56% | 8.02 | 7.47 | 6.27 | 8.98 |
| LATO.2 head, baked (the default since 2026-11-26) | 93.78% | 8.06 | 7.74 | 6.27 | 8.98 |
| LATO.2 body and head, baked (2,279; 3 pages) | 93.47% | 8.28 | 7.73 | 6.52 | 8.96 |
| Game LOD5 (1,024) | 91.42% | 9.14 | 9.86 | 7.26 | 9.51 |
| Voxel fuse + TriFlow body and head, baked (3 pages) | 88.15% | 9.93 | 20.92 | 6.51 | 8.84 |

- **The default LATO.2 head is worse than the plain collapse.** In the x5
  head close-up it is lumpy and has a hole near the top. LOD4's collapse
  keeps the boxy head of the reference. Its earlier 0.96% shape error
  measured surface distance, not flat sides.
- **The head budget must not grow.** The collapse gives the main head shell
  about 124 triangles. Every 160-triangle shell took 36 from the body and
  the legs. The head improved, but the body lost more (5.69 → 6.26) and the
  walker got worse overall.
- **What helped the head, at the collapse's own 124 triangles:**
  - Its own baked page: 7.22 → 7.20.
  - Fitting LOD4's collapsed head onto LOD2's surface: → 7.05.
  - The fit (`three-patrol/fit_shell.py`, PyTorch on the GPU, about a
    minute) moves only the vertices. It keeps X symmetry, the Laplacian
    coordinates and coplanar triangle pairs (LOD4's flat box sides).
  - Surface distance to LOD2: 1.33% → 0.92% at 124 triangles, 1.12% →
    0.79% at 160.
- **MeshAnything V2 works when it starts from the artist's LOD.** From the
  LOD4 head (`--mc --mc_level 8`) it gave 179 faces in the right proportions,
  and its head is as good as the fitted LOD4 head. From LOD2's fused body and
  head it stopped before covering the shape (a quarter of the body's height
  missing, the head truncated), as on the large vehicles (6.6k).
- **TriFlow ignores `--face_count` on these shells.** It gave 5,439 faces for
  340 asked and still 4,163 with `--qem_threshold 100000`, because each
  panel stays a component. After a voxel fuse it gave 750 and 456. Its head
  was then misplaced (bake hit 69%, head ΔE 20.9).
- **The legs are where the error is:** 8.9 against the ceiling's 5.6, and
  1,631–1,654 of the 2,300 triangles. The body is next.

**Without the hand-made LOD the collapse cannot build the walker.** Building
straight from the game's LOD3 or LOD2 (`AFTERGLOW_LOD=3` or `2`, 2,300
triangles), no candidate passes the model exporter:

| Source | Result at 2,300 triangles | At 2,200 |
|---|---|---|
| LOD3 | V=2,281, X 18,267/14,647 words | V=2,224, X 17,770 |
| LOD2 | 5,596 triangles: the pieces of up to 12 triangles kept whole already exceed the budget; X 58,208 | unchanged |

- The detailed LODs are many separate panels, and a collapse never merges
  separate pieces. The LOD2 body shell collapsed to 304 triangles kept far
  too many vertices for the same reason.
- What the artist did for LOD4 was mostly merging and dropping pieces,
  not only removing triangles. Reproducing a hand-made low LOD
  automatically therefore needs that step first: fuse or drop the pieces of
  each rigid part. Only then can a collapse, fit and bake work.

**Appearance bake: the detail goes into the texture pages (2026-11-27,
offline).** `three-patrol/appearance_bake.py` takes a packed variant and
draws it with nvdiffrast exactly as the Falcon and `lab.js` draw it:
nearest texels, 5-bit texels times the per-corner shade gain, floored and
clamped. It draws the LOD2 reference the same way, unquantised and 4x4
supersampled. Then it optimises only the page texels (Adam, 600 steps of
12 samples, about a minute on the RTX 5090) against the reference in all
214 walk samples. Floors pass gradients straight through.

- The geometry and budget are unchanged.
- `set_pages.py` puts the pages back into the scene. The model exporter then
  quantises them to its 255-colour CLUTs, as for any page.
- nvdiffrast 0.4.0 comes from the prebuilt wheel saved with the ComfyUI 3D
  profile (F030MeshLab README).

| LOD4 head fitted (124), 2,299 triangles | IoU | ΔE | Head | Body | Legs etc. |
|---|---:|---:|---:|---:|---:|
| Pages as built | 94.34% | 7.75 | 7.05 | 5.72 | 8.89 |
| **Pages appearance-baked** | 94.34% | **6.03** | **5.17** | **4.68** | **6.91** |
| Ceiling (LOD2, 15,880 triangles) | 98.96% | 5.25 | 5.29 | 4.58 | 5.60 |

- The bake's own error, over the whole frame: 0.00904 → 0.00551 mean absolute.
  It changed 9% of the atlas texels and 17% of the head page.
- The baked body is within 0.1 ΔE of the ceiling. The head scores below the
  ceiling, because the bake also absorbs what the Falcon's flat page loses.
- **Limits:**
  - The bake is fitted to this scene's camera and lights in the same 214
    samples that are scored. A different shot needs a new bake.
  - At x2 zoom, rarely seen texels show colour speckle (purple and green
    tints on the legs). A smoothness term would damp it.
  - Image scores only; this variant has not run on Hatari.

```powershell
C:\Arbeit\triflow\.venv\Scripts\python.exe three-patrol/appearance_bake.py lod4fit124 600
& $blender -b blender/swbf/patrol/afterglow_lod4_lod4fit124_lo.blend --python three-patrol/set_pages.py -- <abs>/afterglow_lod4_lod4fit124_baked_lo.blend <abs>/lab/lod4fit124_bake_page0.png <abs>/lab/lod4fit124_bake_page1.png
# then blender_export_model.py, blender_export_falcon.py and lab_pack.py as for any variant
```

Remake the variants (the inputs in `C:\Arbeit\triflow\out\lab`; the scenes,
model directories and lab data are game-derived and stay in the ignored
`blender/swbf/patrol/`):

```powershell
# The reference: LOD2, rigged and cleaned, no collapse
$env:AFTERGLOW_LOD='2'; $env:AFTERGLOW_TRIANGLES='1000000'; $env:AFTERGLOW_SHELLS=''; $env:AFTERGLOW_SUFFIX='_ref'
& $blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
& $blender -b blender/swbf/patrol/afterglow_lod2_ref_lo.blend --python three-patrol/lab_reference.py -- reference "Game LOD2 (reference)"
# A candidate: a head shell from <dir>/Head_pred.obj (here the LOD4 head, collapsed and fitted)
#   dump: AFTERGLOW_SHELL_LOD=0 AFTERGLOW_SHELLS_DUMP=<dir>; collapse to 124 with X symmetry; then
#   C:\Arbeit\triflow\.venv\Scripts\python.exe three-patrol/fit_shell.py Head_124.obj <LOD2 dump>/Head.obj Head_pred.obj
$env:AFTERGLOW_LOD='4'; $env:AFTERGLOW_TRIANGLES='2300'; $env:AFTERGLOW_SHELLS='<dir>'; $env:AFTERGLOW_SHELL_JOINTS='Head'
$env:AFTERGLOW_SHELL_BAKE='Head'; $env:AFTERGLOW_HEAD_TRIANGLES='124'; $env:AFTERGLOW_SUFFIX='_lod4fit124'
& $blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
& $blender -b blender/swbf/patrol/afterglow_lod4_lod4fit124_lo.blend --python tools/blender_export_model.py -- ATAT blender/swbf/patrol/model_lod4fit124
& $blender -b blender/swbf/patrol/afterglow_lod4_lod4fit124_lo.blend --python tools/blender_export_falcon.py -- blender/swbf/patrol/model_lod4fit124 blender/swbf/patrol/model_lod4fit124/backdrop_256x224.bin ATAT
python three-patrol/lab_pack.py lod4fit124 blender/swbf/patrol/model_lod4fit124 "LOD4 head fitted, 124"
# The page (server config "afterglow" in .claude/launch.json): node three-patrol/lab_build.mjs, then /lab/index.html
```

**Automatic LODs for any model: F030MeshLab's `auto_lod.py`, and an X-wing on
Hatari (2026-11-27).** The private F030MeshLab repository now has a
hands-off workflow:
- It reduces a detailed mesh to a triangle budget with several strategies:
  voxel fuse; thickened voxel fuse; separate pieces with small and enclosed
  ones dropped.
- Each candidate gets one UV atlas and a joint fit of geometry and a
  256x256 page against the textured detailed model (nvdiffrast, 48 views).
  The fit uses:
  - the page baked as its start;
  - smoothness inside UV islands;
  - a flatness term;
  - exact mirror symmetry;
  - a one-sided pull onto the detailed surface.
- It keeps the candidate with the lowest error on the training views.

Benchmarked on seven Battlefront (2015) models against their hand-made
LOD5s (same triangle count, the hand LOD given the same UV step and fit):
from 7% behind to 16% ahead, with no per-model setting. Numbers and method
are in F030MeshLab's README.

The X-wing's result went through the Falcon pipeline unchanged:
- `bench/to_blend.py` turns it into a `.blend`.
- `tools/blender_triflow_vehicle.py` flies it along the trail route: half
  scale (6.4 m long), `altitude=2.9`, `bob=0.25`, `max_bank=0.4`, as for
  the TIE (6.6k).
- `make model_export` and `make trex_m68030_hires_backdrop` build it.

The model:
- 253 vertices, 486 triangles, 484 normals, one page.
- DSP RAM: X 2,259/14,647 and Y 2,424/13,888 words.
- DSP configuration `00001101sinxwing253v486t484n483y`.

Hatari `e05af5aa…` (the build of the Afterglow runs above), cycle-exact
with Videl contention, 14 MiB, 100 frames:

| X-wing, 640x400 trail | ms/frame | set_frame | Packet | Clear | Raster | Pixels/frame |
|---|---:|---:|---:|---:|---:|---:|
| Automatic LOD, 486 triangles | **109.5 (9.13 FPS)** | 2.1 | 43.4 | 32.0 | 31.6 | 14,442 |

- Emulator figures only.
- Measured pair: `e008b554…` (`trex_hires_bg.tos`) and `e7d836c9…`
  (`TREXBGND.LOD`).
- A 30-second recording of the viewing build shows the X-wing intact
  along the route: S-foils, cannons, nose and red stripes read from the
  side and three-quarter views. It is weakest from behind and below,
  where it reads as a grey mass.
- `tools/measure_frames.py` now puts `C:\msys64\ucrt64\bin` on Hatari's
  path. Without it the UCRT64 build exits at once (missing
  `libz-1.dll`), and the tool only reported "Hatari exited before the
  target" with an empty log.

**Texture space by screen size, and more pages (2026-11-28).**
`tools/blender_screen_coverage.py` measures, for every face of a scene's
model, the largest area it covers on screen over the shot, and the texels
its UVs give it. The X-wing as built had 0.21 texels per pixel at its
largest views (pixel-weighted median), so each texel spread over about
five pixels at the close pass.

F030MeshLab's `bench/uv_blender.py` now takes those areas and a page count:
- It scales each UV island by the screen area of its faces (unseen faces
  keep a tenth of the median density).
- It shares the islands over N pages, balanced by screen area, and packs
  each page on its own (concave shapes, 1% margin).
- `appearance_fit.py` bakes and fits every page.

Same geometry (486 triangles), page fit only:

| X-wing layout | Texels/pixel, median / worst 10% | ms/frame | Raster |
|---|---|---:|---:|
| A: 1 page by 3D area | 0.31 / 0.22 | 110.9 | 32.6 |
| B: 1 page by screen area | 0.47 / 0.34 | 110.5 | 32.6 |
| **C: 2 pages by screen area** | **0.90 / 0.66** | **112.8** | 34.6 |
| D: 4 pages by screen area | 1.62 / 0.89 | 114.7 | 36.2 |

- Hatari `e05af5aa…`, cycle-exact with Videl contention, 14 MiB, 100
  frames; emulator only.
- Screen weighting costs nothing. Each extra page costs about 1 ms per frame
  in the rasteriser, which presumably switches pages between triangles.
- In the recordings the stripes and panel lines go from blocky (A) to crisp
  (C, D). D shows no gain over C, so C (2 pages, about one texel per pixel at
  the close pass) is the choice.
- Two smaller findings:
  - The tighter packing alone took the first layout from 0.21 to 0.31.
  - The generic 128-pixel fit scores do not separate the layouts (test
    error 0.403-0.410): only the shot's own close views show texel size.
- Seen in every layout: a few loose triangles near the cannon tips, where
  the voxel fuse broke the thin cannons into fragments. Fixed below.

**Whole cannons, rigged models and a normal map as colour (2026-11-28).**
F030MeshLab's `auto_lod.py` has a new strategy, `hybrid`. It takes pieces
thinner than 3 voxels and longer than 4 out before the voxel fuse; the
X-wing's cannon barrels are about 1.7 voxels across. Each becomes a 4-sided
open prism (8 triangles), as the hand-made LODs keep their barrels, and loose
fuse fragments are dropped. The X-wing's LOD now has 336 vertices and 480
triangles, with four whole cannons. It scores 0.404 on the benchmark against
0.416 before and 0.424 for the hand-made LOD5. It now wins on four of seven
Battlefront models, and on the X-wing from below too. Numbers are in
F030MeshLab's README.

Through the Falcon pipeline with the 2-page screen-weighted layout (C above):

| X-wing, 640x400 trail | ms/frame | Packet | Clear | Raster | Pixels/frame |
|---|---:|---:|---:|---:|---:|
| C, voxel LOD, 253 vertices | 112.8 | - | - | 34.6 | - |
| **C, hybrid LOD, 336 vertices** | **118.2 (8.46 FPS)** | 45.7 | 31.9 | 36.7 | 15,983 |

- Hatari `e05af5aa…`, cycle-exact with Videl contention, 14 MiB, 100 frames;
  emulator only.
- Measured pair: `1065b4e9…` (`trex_hires_bg.tos`) and `b11e2bac…`
  (`TREXBGND.LOD`).
- DSP RAM: Y 2,394/13,888 and X 2,834/14,647 words; 478 normals.
- Texels per pixel 0.84 / 0.57 (median / worst 10%).
- The 5.4 ms over layout C follow from the content: 83 more vertices (each
  prism has its own 8) and more pixels (the cannons are drawn now). The
  rasteriser accounts for 2.1 ms (36.7 against 34.6). Layout C's packet and
  clear times were not recorded, so the split of the other 3.3 ms is not
  measured.
- The recording shows the four cannons as whole barrels with tips at the
  close pass, as on the hand LOD.

Also new in F030MeshLab:
- `auto_lod.py --rig` reduces a rigged model of rigid parts without a
  triangle across two joints. Each part is shaped by the strategy, mirror
  twins are built from one side, then one collapse runs over all parts,
  kept apart, so the budget goes where the shape error is. On the game's
  AT-AT (LOD3 to the LOD5's 1,024 triangles, LOD2 as reference) it scores
  0.464 against the hand LOD5's 0.409. The result is not yet built into the
  Afterglow scene.
- `appearance_fit.py --normals` bakes a normal map and converts it into the
  colour page under given lights (`--light`, `--ambient`: the target scene's
  light). That is the form the Falcon can draw, since it has no per-pixel
  lighting.

```powershell
& $blender -b <scene.blend> --python tools/blender_screen_coverage.py -- XWing coverage.json
& $blender -b --factory-startup --python C:\Arbeit\F030MeshLab\bench\uv_blender.py -- best.obj C_uv.obj coverage.json 2
C:\Arbeit\triflow\.venv\Scripts\python.exe C:\Arbeit\F030MeshLab\bench\appearance_fit.py export/xwing_mesh.obj <mapping> C_uv.obj C/fit --mode texture
# then to_blend.py, blender_triflow_vehicle.py, make model_export, as above
```

### 6.6m A balanced, planted walk and the three.js trail viewer (2026-11-29)

This replaces 6.6i's gait, tail motion and pose-bank size. The lens, camera
and DSP program are unchanged; the route is closer (below). The gesture table and its 68030 code
changed, see "Gestures" below; the other file formats did not.

**What was wrong**, seen in the viewer and measured on the exported poses:
- **Limp:** the PS1 gait's two half strides differ. The feet rose to 48 and
  59 cm and the hips moved unevenly.
- **Feet out of step with the ground:** each foot rose and landed about five
  of 32 keys before it started and stopped moving over the ground. It
  went straight up, and on landing skidded at 119, 78 and 11 cm per sample
  with its lowest point on the ground.
- **Hips:** the body height had a corner at each change of support.
- **Tail:** the linear PS1 morph heaves the tail root and creases it behind
  the hips; the tip was carried about 1.5 m above the hips. The leg
  correction's mask also reached the underside of the tail.

**Now** ([`tools/make_backdrop_path.py`](tools/make_backdrop_path.py)):
- `balanced` averages each half stride with the mirrored other one. The mesh
  is mirror-symmetric to within 46 units (2 cm).
- `level_hips` keeps only the once-per-step vault of the hips.
- `pin_feet` places the footprints and solves the legs. Each foot is two rigid
  parts, toes and metatarsus, hinged at the ball; the modelled rest foot, whose
  sole is flat, is the footprint. For the 17 of 32 keys of `STANCE` the toes keep
  one world position and heading while the metatarsus peels off around the
  ball. The swing is a Hermite curve that leaves and arrives at the ground's
  own speed, with the lowest vertex on a `SWING_HEIGHT` arc.
- `Leg` solves hip, knee and hock with fixed bone lengths (thigh 1.39 m, shank
  1.36 m). The skin follows the bones beyond the gait's own motion, with
  weights solved against the gait by least squares.
- A first version shifted knee and thigh down with the ankle instead. Its
  stance was also late, so a push-off asked for 6.4 of 5.7 thousand units of
  leg and the thigh sagged by up to half a metre. Now the ball lands ahead of
  the hip and leaves as far behind it, and no leg reaches more than 87% of its
  bones; the generator asserts it.
  All of this is baked into the per-sample XYZ16 poses; the Falcon does
  nothing for it.
- **Route:** the lap is an oval. `turn_rate` varies the turn by `OVAL` (40%) with a
  period of half a lap, so each half turns by exactly half a circle and the lap
  closes. The tight ends lie near and far: it is 7.8 m wide instead of 9.2 m, so
  it can come closer without leaving the picture more. The hips pass at 17.4 m
  from the camera instead of 20.5 m; the lowest claw is on row 398 of 400, the
  closest the planted feet allow.
- **Body before legs:** the pelvis yaw (6.5 degrees), sag toward the lifted leg
  (3.2 degrees), side shift and bank into the turn (4.5 degrees times the turn
  rate) are in `carriage` and move the bones before the legs are solved. They
  used to be applied to the finished pose and sheared the thighs against the
  planted feet. The tail tip and head take little of it.
- **Feet in the turn:** stances are centred on the curved path (`STEP_SHIFT`), the
  metatarsus folds under in the swing (`FOLD`), and the knee's plane follows the
  foot a little. The upper body's later bends start ahead of the legs.
- **Narrow track:** the ball of the foot lands 33 cm from the midline (`STEP_WIDTH`
  700) instead of 58 cm, under the weight rather than under the hip joints, as
  theropod trackways show. The swinging foot arcs 31 cm outward around the
  standing one (`SWING_OUT`), and the hips' side shift falls from 8 to 5 cm.
  Planted foot centres lie 23-77 cm (left) and -2 to 57 cm (right, the inside
  of the turn) from the midline; they were 48-101 and 21-81 cm. Lower legs and
  feet come within 5 cm of each other in 3 of 114 samples and never touch.
- **Checked against published figures** (van Bijlert, van Soest & Schulp 2021,
  R. Soc. Open Sci. 8: 201441, doi 10.1098/rsos.201441): steps of 1.94 m, so
  strides of 3.88 m, at a hip height of 3.1 m; 0.66 steps a second, 1.28 m/s;
  hips rising and falling 0.08 m either way, highest at mid-stance.

  | | Reference | Was | Now |
  |---|---:|---:|---:|
  | Stride, straight | 3.88 m | 5.4 m | 3.9 m |
  | Share of the stride a foot is flat on the ground | above 0.5 in a walk | 0.50 | 0.67 (designed 0.63) |
  | Hip rise and fall, peak to peak | 0.16 m | 0.16 m | 0.16 m |
  | Body length | 11-12 m (Hutchinson et al. 2011, PLoS ONE 6: e26037) | 11.8 m | 11.8 m |
  | Jaw gape at full weight | 63.5 degrees at most, about 28 optimal (Lautenschlager 2015, doi 10.1098/rsos.150495, from press summaries) | 26 degrees | 26 degrees |

  `STRIDE_SCALE` (0.72) shortens the root's travel per key, `STANCE` is 20 of 32
  keys, and the lap takes eight strides (`LAP` 256 keys, 96 samples) to stay the
  size it was: 138 samples, lap from 42. The track is `STEP_WIDTH` 800 (37 cm),
  `SWING_OUT` 800, `STEP_SHIFT` 240: lower legs and feet stay 16 cm apart.
  At the reference pace a stride lasts 3.03 s, so 12 samples a stride are real
  time at 4 fps; the Falcon plays it at a little over half that pace.
  The 0.63 duty factor is a choice inside the walking range, from bird data
  recalled but not looked up; the papers read give no value for T. rex.
- **Legs and hips skinned from the rest shape.** Until now the leg skin was
  the PS1 walk's own, sculpted for its 5.4 m stride, with the bones' motion
  added as a correction; its bulges and stretches stayed. Now
  [`tools/blender_skin_weights.py`](tools/blender_skin_weights.py) builds the
  rest mesh and an armature at the generator's joints, takes Blender's
  automatic (bone heat) weights and writes `TREX/model/trail/skin_weights.bin`
  (ten weights a vertex: pelvis, rest of the body, then thigh, shank,
  metatarsus, toes per side; the sides mirrored). `pin_feet` poses the rest
  mesh by linear blend skinning with the solved bones. The rest of the body
  keeps the PS1 walk's skin; the feet keep their two exact rigid parts, so
  contact is unchanged. The shank takes half the foot's twist (`SHANK_TWIST`).
  `make blender_seed` runs the weights tool first.

  | Edges against the model, lap | PS1 skin plus correction | Skinned |
  |---|---:|---:|
  | Thigh, 95th percentile / longest | 1.67 / 4.28 | 1.51 / 2.95 |
  | Shank, 95th percentile / longest | 1.12 / 1.49 | 1.11 / 1.44 |
  | Torso, longest over shortest in time, 95th percentile | 3.11 | 1.62 |

  Foot slip (0.05 cm mean, 0.14 worst), track and clearance (16 cm) are as
  before. Linear blending still thins the groin where thigh and pelvis meet.
  A first version misplaced the feet by a metre (the hinge taken in the wrong
  axes in `Foot.bone`); the track check caught it.
- **Posture raised** (`raised`, `RAISE` 18 degrees). The PS1 gait leans forward
  like a runner. A walking T. rex held its spine nearly horizontal with the
  tail clear of the ground (Newman 1970 as summarised in the Plazi treatment
  of *Tyrannosaurus*; the 2003 GSA abstract on FMNH PR 2081 describes the hips
  as the pivot between body and tail), and the rest model carries the head
  above the hips. The body is pitched up about the hip joints, the tail takes
  60% of it as the counterweight, and the neck bends the same 18 degrees back
  between `NECK_FROM` and `NECK_TO`, so the skull keeps the attitude the
  gesture deltas were made for.

  | Lap mean, centre of the cross-sections | Rest model | PS1 gait | Now |
  |---|---:|---:|---:|
  | Trunk, hips to shoulders | -8.7 degrees | -30.2 | -12.4 |
  | Hips to snout | +6.2 degrees | -5.3 | +1.2 |
  | Head above the sole | 407 cm | 329 | 381 |
  | Mid tail above the sole | 298 cm | 405 | 331 |

  Foot slip, track and clearance are unchanged; thigh edges 1.44 at the 95th
  percentile (1.51 before). On Hatari the unpaced measured build takes
  450.8 ms (448.1 before), and the viewing build was recorded again.
- **Joints checked against a T. rex leg model.** Hutchinson, Anderson, Blemker
  & Delp 2005 (Paleobiology 31:676-701), SIMM files for MOR 555 on Figshare
  (doi 10.6084/m9.figshare.4982492, CC BY 4.0; read, not copied into the
  repository): femur 1.22 m, tibiotarsus 1.27 m, metatarsus 0.69 m; knee -10 to
  90 degrees, hip abduction 0 to 45, knee varus up to 30.

  | | Model | Before | Now |
  |---|---:|---:|---:|
  | Shank / thigh length | 1.04 | 0.95 | 1.11 |
  | Metatarsus / thigh length | 0.57 | 0.71 | 0.59 |
  | Femur abduction over the lap | 0 to 45 | -10.5 to 19.2 | 3.8 to 12.9 |
  | Shank leaning inward | up to 30 | up to 10.5 | up to 23.1 |
  | Knee flexion from straight | up to 90 | 55 to 118 | 44 to 110 |

  - **Hock:** it was 25 cm too high (`LEG_JOINTS`, now shared by the generator,
    the weights tool and the rig check). The mesh's legs are 17% longer than
    MOR 555's; the proportions are what was matched.
  - **Knees outside the hips** (`ABDUCTION`, 4 degrees at least): the narrow
    track used to pull the femur inward past the vertical, which that hip
    cannot do. The knee now swings outward about the hip-to-hock line and the
    shank angles in.
  - **Straighter legs:** `HIP_LIFT` raises the hips 9 cm and `SWING_HEIGHT` is
    37 cm. The knee still flexes to 110 degrees in the swing, 20 beyond the
    model's range; lower swings did not change that (115 at 23 cm).
  - **Rig check afterwards:** shank rigid to 0.9 cm on average (3.8 before),
    thigh 137-142 cm, knee 7.6 and 10.8 cm from Blender's IK on average (15).
    Foot slip 0.05 cm on average, 0.14 worst; legs 13 cm apart at the closest.
  - On Hatari the unpaced measured build takes 451.9 ms (2.21 FPS).
- **Soft tissue revised against the skeleton** (`anatomy`, `muscles`, `skinned`).
  The pelvis bones of the same leg model were laid into the rest mesh at the
  hip joint. The PS1 model has a tucked waist: its belly is 1.13 m below the
  hip joint one metre ahead of it, where the pubis reaches 1.40 m.

  | Pubis against the belly (+ = outside) | PS1 shape | Revised |
  |---|---:|---:|
  | Bones at body scale (1.00) | +0.10 m | -0.07 m |
  | The same, pelvis tilted 8.5 degrees with the rest back line | +0.11 m | -0.18 m |
  | Bones at the legs' scale (1.17) | +0.47 m | +0.16 m |

  - **Belly:** `BELLY` lowers the underside by up to 35 cm, most at one metre
    ahead of the hips, fading out behind the hips and at the chest. It now
    holds the pubis at body scale; not at the scale of this mesh's long legs.
  - **Tail base:** `TAIL_BASE` widens its sides and underside by up to 12%
    between 0.3 and 3.8 m behind the hips, for the caudofemoralis (Persons &
    Currie 2011 report its mass underestimated by up to 45% and reconstruct a
    thicker tail; they give no dimensions that were read here, so the amount
    is a judgement).
  - **Hip joints** moved from the middle of the haunch (0.58 m from the
    midline) to 0.23 m, near the acetabula (0.2 m apart in the model).
    Measured from there the femur is abducted 3.6 to 21 degrees over the lap,
    inside the model's 0 to 45. The earlier finding that the narrow track
    adducted the femur was an artefact of the haunch-centred joint; the
    weights tool still puts the thigh bone's head at the haunch.
  - **Joints keep their volume:** dual-quaternion skinning for the bones'
    share, in place of linear blending, which thinned the groin and the knee.
  - **Working muscles:** thigh (up to 4 cm, while the leg carries), calf (4 cm,
    pushing off) and the tail base's flank on the side whose femur is being
    pulled back (5 cm). At 17 m a pixel is about 2 cm: these are at the limit
    of what the picture shows.
  - The shape lives in the poses: the TMD, its UVs and its static corner
    normals are unchanged, so the lighting does not follow the deeper belly.
  - **After it:** knee flexion 52 to 104 degrees; foot slip 0.05 cm mean, 0.14
    worst; legs 13 cm apart at the closest; thigh edges 1.49 at the 95th
    percentile. Rig check: shank rigid to 1.4 cm, thigh 141-145 cm. Its
    comparison with Blender's IK reads 27 and 31 cm now, because Blender keeps
    the rest pose's bend plane from the new, medial hip; not resolved.
    Hatari: 456.0 ms unpaced (451.9 before), 51,575 pixels a frame.
- `leg_weight` keeps the tail and the belly out of every leg correction.
- `tail_chain` re-poses the modelled tail along a smooth centreline carried by
  a rigid fit of the sacrum; the tip's bob trails the hips by five keys.
- The head's vertical bob is damped 75% instead of 43%. The head still is not
  turned, so the gesture deltas keep their frame.
- `blender_natural_motion.py`: sway 10 to 8 degrees; its tail bob is off.

| Lap, measured on the exported files | Before | Now |
|---|---:|---:|
| Swing height, lowest point of the foot, left / right | 48 / 59 cm | 47 / 47 cm |
| Slip of touching foot vertices (under 0.5 cm), per sample: mean / max | 38 / 150 cm | 0.05 / 0.14 cm |
| Pivot of a planted foot in the turn | 4-8 degrees/sample | 0.0 |
| Samples with a foot on the ground | 104 of 114 | 138 of 138 |
| Knee below the hips, highest to lowest | 116-152 cm | 76-133 cm |
| Shank edges against the model, 95th percentile / longest | 1.16 / 1.52 | 1.12 / 1.49 |
| Lowest vertex, whole run | 0.0 to 1.9 cm | 0.0 cm |
| Hip height, peak to peak | 30 cm | 20 cm (vault in step with the stance) |
| Largest acceleration: hips / head / tail tip (cm/sample^2) | 20 / 15 / 35 | 20 / 9 / 15 |
| Tail edges, longest over shortest in time, 95th percentile | 1.70 | 1.34 |
| `backdrop_poses.bin` | 932,928 bytes (113 unique) | 751,296 bytes (91 unique of 138) |
| `backdrop_shadow.bin` | 20,644 bytes | 75,660 bytes |
| `backdrop_targets.bin` | 9,660 bytes | 11,400 bytes |
| Shadow longwords per frame, mean / max | 2,408 / 4,801 | 6,565 / 13,750 |

The balanced gait repeats more poses exactly, which is where the 181,632 bytes
of pose data go. Thigh skin is as the PS1 gait leaves it (95th percentile 1.72 of the model before, 1.69 now).

**Light from the painting.** The sun of `jungle_eye_level.png` stands at the
upper left behind the scene: in six trunks measured across, the left edge is
the warmest, the ferns at the upper left are backlit, and the haze glows
there. `make_backdrop_light.py` now has a warm sun from there, a cool sky from
above and the trail, and the earth's bounce. The ground shadow falls to the
right and toward the camera. The shade end of the ramp is (14,17,20) over 64.
- **Tint is per triangle on the Falcon**, but per pixel in Blender. A first
  version with strongly different tint colours showed orange triangle teeth
  under the tail on Hatari that Blender cannot show. The four ramps were
  brought closer together, and the viewer now picks the tint per triangle.
- **Contact shadows:** three more ellipses, a core under the belly and one per
  foot that shrinks as the foot lifts. The format is 6.6j's. In Blender they
  are plain multiplies, within a level of the host's integers. Longwords
  darkened per frame, counted from the rows: 2,408 to 6,565 on average.

**Revised skin for the trail** ([`tools/make_trail_textures.py`](tools/make_trail_textures.py)).
At 17-28 m a texel is about a pixel: the PS1 scale noise only sparkled, and the
hide was one flat yellow. The tool writes six pages to `TREX/model/trail/`;
the PS1 pages in `TREX/textures` are untouched and every other build uses them.
- **Speckle:** a 0.75-texel blur that never crosses a transparent texel.
  Texel-to-texel luminance difference falls from 0.051-0.072 to 0.023-0.030.
- **Ambient occlusion** baked from the rest mesh (48 rays a vertex, 2 m reach,
  creases keep 84%): armpits, between the legs, under the belly. The DSP's 16
  light levels cannot show those.
- **Countershading:** a darker, cooler back with faint bands, a paler belly.
  Teeth, claws and mouth keep their colours.
- **Format:** same UVs, same transparency (palette word 0), a new 255-colour
  palette per page; mean luminance per page changes by -0.05 to 0.00.
- **Build:** `BACKDROP_PAGES` puts `-I$(MODEL_DIR)/trail` ahead of the model's
  pages in the six backdrop builds, if the directory exists. `page_file` does
  the same for the Blender seed and the viewer. `make blender_seed` runs the tool.
- **Light, revised with it:** sun 0.62 to 0.82 and a little higher, sky 0.58 to
  0.50 and more from above, bounce 0.16 to 0.20; shade (14,17,20), brighter tops.
  With the form now in the texture, the top of the back is lit and the flanks
  fall off, instead of a flat front fill.
- **Cost:** none measured. 464.4 ms/frame with gestures on (460.3 and
  463.9 before), same Hatari and settings as the table below.
- **Checked on Hatari:** the viewer's frame differs from Hatari's in fewer
  pixels than with the PS1 pages (idle frames: 11,041 against 14,554 by more than
  16 of 255), since less speckle means less affine-texturing noise.

**Engine and texture share the shading.** Counted over the lap from the
exported lights: the DSP uses levels 0-15 of 16, a brightness factor of 0.40-1.34
between the 5th and 95th percentile of corners (3.4 to 1; it was 2.5 to 1 with
more shading baked), and corners of one triangle differ by 3.3 levels on average. The direction of the light is all the
engine's. The texture adds what it cannot compute: occlusion (down to 0.84 in a
crease; 0.64 in a first version, baked in the rest pose, so it does not follow the legs) and pigment.

**Rig check in Blender** ([`tools/blender_check_rig.py`](tools/blender_check_rig.py),
read-only, 138 frames). It fits rigid parts to every evaluated frame and solves
each leg with Blender's IK from the same hip, bones and hock.
- Rigid to 0.5 cm: skull, metatarsus, toes. Shank 3.8 cm on average (6.9 worst).
- Planted sole vertices slip 0.05 cm on average, 0.14 at worst.
- Shank length 135.5-136.5 cm. Thigh 139-145 cm: the hip is read from the pelvis
  skin, which is itself 9 cm off rigid (PS1 skin plus the hip carriage).
- Blender's knee lies 15 cm from the baked one on average (25 worst). Blender
  keeps the rest pose's bend plane; the bake turns it with the foot and hips.
  Not resolved further.

**Gestures.** Replaces 6.6i's timing.
- **Head turns:** `head_turn` (`blender_seed_data.py`) authors the two looks:
  32 degrees, the bend running from the shoulders to the skull, with a 5 degree
  lean. They were 20 degrees of flat skull yaw. Measured at full weight: 30-31
  degrees, skull rigid to 1.2 cm, edges at most 27% longer. 666 vertices in 22
  runs each.
- **Jaw and look share a channel** (`GESTURE_CHANNEL`): the jaw's deltas are for
  a head that looks ahead and would leave a head turned 32 degrees by 17 cm.
  The grin (`snarl`) is off by 0.5 cm there and stays independent.
- **Sparse and random:** a table row has two more words, the chance of starting
  when drawn (over 65536) and the least share of the peak (over 256). After its
  rest a channel draws each sample and starts on that chance, so gaps are
  geometric. `gesture_ease` turns the linear ramps into smooth ones.
- **Rates**, from 720,000 simulated samples: a look every 115 (left) and 114 (right), a grin every 254, a roar every 534 samples; a lap is 96.
- **One-time cues:** a scene marker `cue <gesture> <hold>` plays that gesture once,
  at full peak, when its sample first comes. `backdrop_gestures.inc` lists them
  after the label `gesture_cues` (sample, row, hold; -1 ends); a model exported
  without them gets an empty list. `gesture_cue` starts them, and a channel
  starts nothing random in the 32 samples before its cue. The trail has two:
  `look right` at 40 and `snarl` at 44, so in the first close pass it turns to
  the camera and bares its teeth. Later laps are random only.

**Timing**, Hatari `b2d65b04`, cycle-exact, contention on, 160 frames, DSP image
`trex_dsp-00001101sin-60277da9.lod` (emulator only, no Falcon):

| | ms/frame | FPS |
|---|---:|---:|
| Committed version, gestures off (recorded: 391.8) | 391.5 | 2.55 |
| The same walk on the earlier circle, gestures on | 402.6 | 2.48 |
| This version, gestures off | 460.3 | 2.17 |
| This version, gestures on, default seed | 463.9 | 2.16 |

The closer route is most of it: 51,478 pixels a frame instead of 39,821 for the
committed version, and the shadow ellipses grow too (framebuffer clear stage 51.0 to 70.4 ms,
packet build 261.2 to 288.7, rasterizer 66.1 to 88.6). The stream share was not re-swept.

**DSP profile of this scene** (2.8's PC-range profile, Hatari `b2d65b04`, 160
frames, gestures off, 460.9 ms/frame; raw counters in
[`docs/performance/dsp-pcprof-trail-2026-11-29.txt`](docs/performance/dsp-pcprof-trail-2026-11-29.txt)).
Of 462 ms booked the DSP waits 163 ms:
- 87.2 ms on the SSI transmitter (69.9 at the pixels, 44 clocks a unit; 79,760
  units a frame, up from about 64,000 on the 6.6i route);
- 72.3 ms for the host to send: `BUILD_TRIANGLES` 26.1, `GET_TRIANGLES` 17.1 and
  `PREPASS` 16.9 (8.2 on the 6.6i route: the longer shadow pass delays the
  frame's start).
It computes: walker 108.3, span setup 59.2, sort key and lighting 50.4, area and
bounds 27.2, order keys 15.6, transform 11.6.
`span_stream_share` re-swept on this route, gestures on: 599.3 at 192, 524.9 at
224, 490.4 at 240, **464.4 at 256**. No change made.

**The shadow pass hands chunks over: 461.5 -> 455.3 ms** (`shadow_service_enabled`,
host only, no DSP word changes). `draw_ground_shadow` tests RXDF once per row
and calls `clear_service_chunk`, as the clear does since 2.8a. With four
ellipses the DSP finished chunks during the shadows and waited.
- **Measured:** one linked executable, the flag patched 1 and 0, 160 frames,
  Hatari `b2d65b04`, cycle-exact, contention on, gestures off: 455.3 against
  461.5 ms/frame (2.20 against 2.17 FPS).
- **Gate:** the frame-sequence probe's `fbseq.res` is byte-identical for all 160
  frames with the flag on and off.
- **DSP waits** ([raw counters](docs/performance/dsp-pcprof-trail-shadow-service-2026-11-29.txt)):
  `BUILD_TRIANGLES` 26.1 -> 19.2 ms and `GET_TRIANGLES` 17.3 -> 8.5 ms, but
  `PREPASS` 17.8 -> 27.9 ms. The DSP now finishes the frame earlier and idles
  until the 68030 has drawn its tail (raster stage 90.5 -> 106.4 ms; the
  stages shift as in 2.8a, compare frames). The hypothesis that the shadows
  delay the frame's start was wrong: they delayed hand-overs.
- **Left:** the 27.9 ms before `PREPASS`. The next frame's pose is already
  projected then (FINISH goes out before the tail), so the order keys and the
  first chunk could be computed during the tail if the tail read the keys.
  Not built.

**Frame time along the walk, and what 4 fps would take.** Prefix runs of the
`shadow_service_enabled` build (42 to 138 frames, same Hatari and settings,
gestures off), differenced:

| Samples | ms/frame | Pixels/frame |
|---|---:|---:|
| 0-41 (approach) | 372.4 | 28,348 |
| 42-55 | 576.8 | 75,893 |
| 56-65 (closest pass) | 660.0 | 100,982 |
| 66-77 | 470.4 | 58,350 |
| 78-89 (far side) | 352.9 | 30,927 |
| 90-137 | 376-413 | 37,000-46,800 |

- A line through the nine stretches: **226 ms + 4.33 ms per 1,000 pixels**.
- 250 ms a frame would allow 5,500 pixels; the far side alone draws 31,000.
  A steady 4 fps is out of reach for this picture at 640x400, whatever the
  waits: the 226 ms that do not depend on pixels are mostly the DSP's
  per-triangle work (FINISH culls and lights every survivor, then span setup).
- Estimate, not measured: at 256x224 (4.46 times fewer pixels) the closest
  pass would still take about 324 ms.
- The notes' `HATARI_DSP_SPEED` what-if hook (2.8d) is in no Hatari build on
  this machine, so the 68030's own floor for this scene was not measured.
- The DSP's remaining idle before `PREPASS` (27.9 ms) sits in the 68030's
  tail, while FINISH's transform and prelight have already run. Reading the
  keys there needs the tail to poll the port; estimated worth under 10 ms.
  Not built. The DSP program has about five free P words (2.8d).

**The walk follows the clock** (`trail_advance`, `pace_enabled`; host only).
4 fps cannot be held (above), so the viewing build keeps the walk's pace
instead of the frame rate: a sample is due every `PACE_TICKS` (50 ticks of
`_hz_200`, 250 ms, twelve samples to the 3.03 s stride of the reference). A
frame that took longer skips samples; one that was quicker waits for its
sample, so a scene that renders in under 250 ms runs at exactly 4 fps.
- **Gestures and cues** step once per sample, skipped ones included, so their
  timing is the walk's and a cue's sample cannot be jumped.
- **Flag:** 1 in `TREX_RUN`, 0 in the measured and probe builds, which still
  show every sample. More than `PACE_MAX_STEPS` (16) samples late restarts the
  clock.
- **Gate:** the frame-sequence probe patched to 1 (gestures off) writes 160
  frames; each is byte-identical to the unpaced capture's frame of one sample,
  in rising order, 1 to 4 samples apart (2.34 on average at that build's
  587 ms a frame): 372 samples in 93.96 s, 252.6 ms a sample including start-up.
- **Speed:** the measured build patched to 1 averages 434.3 ms (2.30 FPS) over
  160 frames; it shows a different, shorter stretch of the walk than the
  unpaced 456.6 ms, so the two are not a comparison.
- **After the legs were skinned** the unpaced measured build takes 448.1 ms
  (2.23 FPS), and the viewing build was recorded again.
- **Layout:** the first version put the routine in front of the gesture code
  and shortened the frame loop; 50 of 90 text symbols moved and the unpaced
  measured build went from 455.3 to 467.6 ms at an identical picture (2.1's
  effect). Now the routine is the last thing in the text section and
  `TRAIL_ADVANCE_PAD` (26 bytes behind an unconditional branch) keeps the frame
  loop's size: no symbol moves, 456.6 ms. **Re-derive the pad if the call site
  changes.**
- **The viewing build on Hatari:** the `TREX_RUN` executable (pacing and
  timer-seeded gestures on) recorded with Hatari's AVI capture
  (`--avirecord true --avi-vcodec png --avi-fps 50`, `b2d65b04`, cycle-exact),
  58 s after the boot. The picture changes 2.25 times a second (16 to 35 VBLs
  apart, median 20), and the lap repeats best at a lag of 1,200 VBLs: 24.0 s for
  96 samples, 250 ms a sample. The cue plays in the first close pass only.
  `--avirecord` without its `true` leaves this Hatari hanging with no output.

**A scene authored at another sample rate** (2026-12-12). `PACE_TICKS` must
equal 200 / the scene's samples a second. A model directory sets it with
`MODEL_PACE_TICKS` in `stream.mk` (`-DPACE_TICKS`, part of the model stamp's
name); unset, it stays 50 and the Whiteout 256x224 pair is byte-identical
(`ecf3908c…` viewing, `50f3dc42…` measured).

First use: the Whiteout glacier scene
([`falcon.py`](three-patrol/whiteout/falcon.py)) with only the near walker.
Its release has two walkers, 64 samples at 4 a second. One walker is 890
triangles and 983 vertices against 1,331 and 1,398, and renders fast enough
for 5 samples a second (80 samples, the same 16 s lap, shots at the same
times).

| Whiteout 256x224, unpaced | ms/frame | set_frame | Packet | Clear | Raster |
|---|---:|---:|---:|---:|---:|
| Two walkers, 64 frames | 242.1 (4.13 FPS) | 12.1 | 198.9 | 20.8 | 9.8 |
| Near walker, 80 frames | 172.3 (5.80 FPS) | 8.8 | 139.1 | 13.7 | 10.0 |

- Hatari `07e3c713…`, cycle-exact with Videl contention, 14 MiB; emulator
  figures only.
- Viewing builds recorded with `--avirecord true --frameskips 0`: the near
  walker at 5 a second changes its picture every 10 VBLs (104 of 107
  intervals; 5.00 a second), the two-walker release every 12 or 13 (4.00).
  All seven shots of a lap show, 20 VBLs each.
- A `hatari.cfg` with `nFrameSkips = 5` shows every sixth VBL only, which
  turned the same build into steps of 6, 12, 12 VBLs. Pass `--frameskips 0`
  to judge motion.

```sh
# from the repository root; the scene script writes to WHITEOUT_OUT
WHITEOUT_SOLO=1 WHITEOUT_RATE=5 WHITEOUT_OUT="$PWD/blender/swbf/whiteout-solo5" \
  blender -b blender/swbf/patrol/afterglow_lod4_lo.blend --python-exit-code 1 --python three-patrol/whiteout/falcon.py
make model_export BLEND=blender/swbf/whiteout-solo5/Whiteout.blend MODEL_OBJECT=Whiteout \
  MODEL_DIR=./blender/swbf/whiteout-solo5/model MODEL_BACKDROP=backdrop_256x224.bin
echo MODEL_PACE_TICKS=40 > blender/swbf/whiteout-solo5/model/stream.mk
make MODEL_DIR=./blender/swbf/whiteout-solo5/model trex_m68030_lores_backdrop_run
```

**A scene too heavy for its pace: 640x400** (2026-12-12). The near walker
takes about 345 ms a frame there, and its two data knobs are already at their
best, so the frame rate stays:

| Whiteout 640x400, near walker, 64 frames | ms/frame |
|---|---:|
| `span_stream_share` 256 (default), no size limit | 348.1 |
| share 240 / 224 / 208 | 384.7 / 416.8 / 448.5 |
| size limit 1024 / 2048 / 4096 | 356.6 / 350.3 / 347.8 |

What was uneven was the motion. Paced at 4 samples a second, a 345 ms frame
moves on by one sample or two (250 or 500 ms of walk). `PACE_NO_SKIP`
(`MODEL_PACE_NOSKIP=1` in `stream.mk`) advances exactly one sample a frame,
at least `PACE_TICKS` apart; a late frame moves the clock instead of dropping
a sample, so the walk runs slightly slow there. With `MODEL_PACE_TICKS=72`
and the scene authored at 200/72 samples a second
(`WHITEOUT_RATE=2.7777777778`, 44 samples, 886 triangles):

- Unpaced frames of the near walker spread from 15 to 22 VBLs, mean 17
  (300-440 ms; 64-sample scene), so 18 VBLs holds most of them.
- Recorded viewing build: 99 intervals, 18.39 VBLs mean (2.72 updates a
  second): 8 of 17 VBLs, 58 of 18, 21 of 19, 10 of 20, 2 of 21.
- One sample a picture: the pictures between shot starts equal the scene's
  sample gaps (5, 4, 6, 6, 6, 8, 9) over two laps.
- Measured build, 44 frames: 345.5 ms (set_frame 8.9, packet 213.6, clear
  50.3, raster 71.8). Hatari `07e3c713…`, cycle-exact with Videl contention,
  14 MiB; emulator figures only.
- A higher rate at 640x400 needs less to draw (not tried).
- Default builds: the Whiteout two-walker pairs at both sizes are
  byte-identical after the change.

```sh
WHITEOUT_HIRES=1 WHITEOUT_SOLO=1 WHITEOUT_RATE=2.7777777778 WHITEOUT_OUT="$PWD/blender/swbf/whiteout-solo-hi" \
  blender -b blender/swbf/patrol/afterglow_lod4_lo.blend --python-exit-code 1 --python three-patrol/whiteout/falcon.py
make model_export BLEND=blender/swbf/whiteout-solo-hi/Whiteout-HD.blend MODEL_OBJECT=Whiteout \
  MODEL_DIR=./blender/swbf/whiteout-solo-hi/model MODEL_BACKDROP=backdrop_640x400.bin
printf 'MODEL_PACE_TICKS=72\nMODEL_PACE_NOSKIP=1\n' > blender/swbf/whiteout-solo-hi/model/stream.mk
make MODEL_DIR=./blender/swbf/whiteout-solo-hi/model trex_m68030_hires_backdrop_run
```

**The near walker's legs and chin** (2026-12-23, `falcon.py`). The near walker's
legs were brighter and warmer than its armour, and seven faces under the chin
carried the leg texture. The leg page now gets the armour's cool grade
(0.64, 0.73, 0.86), and the hull's limit at the head moved down to 14.4 so that
it includes those faces. Times are in 2.8h. The four viewing pairs in
`blender/swbf/whiteout*/FALCON` and `RGB` are these builds.

**Assembling the DSP on Windows.** DOSBox Staging installs to
`%LOCALAPPDATA%\Programs\DOSBox Staging\dosbox.exe` and is not on PATH, so
`make` reports it missing; pass `DOSBOX=` with that path. Assembled in a scratch
copy with the T-Rex sizes, the image equals `trex_dsp-00001101sin-60277da9.lod`
byte for byte.

**A stale DSP image hangs every run.** `TREX/m68030/TREXBGND.LOD` is whatever
model was built last. With the X-wing's image the T-Rex host writes no
frame and no error; `hatari.log` ends at the VBL limit. Run
`make trex_m68030_hires_backdrop` or copy the image without a model tag first.

**Viewer** ([`three-trail/`](three-trail/README.md)): plays the exported
files with the DSP's light model, the 5-bit colour arithmetic, the shadow spans
and the run-time gestures, plus side, front, back and top views over a metre
grid. Against Blender renders of frames
43, 60, 90 and 110, 0.6-1.6% of the pixels differ by more than 16 of 255 (2.7-4.8%
by more than 2); most of it is the per-triangle tint, where the viewer follows
the Falcon. The viewer uses a depth buffer
and perspective-correct texturing, so it does not show the
Falcon's sorting or affine texturing.

**Validation:**
- **Reproducibility:** the seed pipeline reproduced the previous tracked
  binaries byte for byte before the change.
- **Export:** the exporter's per-vertex check passed on all 114 samples.
- **Loop:** the largest vertex step across the lap seam is 1.14 m, equal to
  the same phase half a lap away (a swinging foot).
- **Hatari frames:** a 160-frame capture with the default seed shows the cue and
  the random gestures the viewer's copy of the state machine predicts, the cue
  once only. Of the silhouette pixels that depend on a gesture, Hatari agrees on
  94% (look right, 19 frames), 96% (grin, 12), 93% (look left, 20) and 90% (brow, 3).
  The roar was compared on an earlier route: 92% (9 frames).
- **Not done:** physical Falcon. The viewing build has run since (above).

### 6.7 Texture and CLUT reads

The six native T-Rex texture pages are much larger than the DSP local memory
when considered together. The DSP would also need a low-latency texture lookup
path. The current M68030-side TIM/CLUT reads are therefore the practical choice.

The texture-upload path now converts all six 256-entry CLUTs once into Falcon
RGB555X format. The indexed 8-bit pixel data remains unchanged. Each prepared
entry is one longword: the low 16 bits contain the Falcon color, bit 16 keeps
the original PS1 STP flag, and bit 17 marks a non-zero/valid PS1 palette word.
The rasterizer therefore performs one longword CLUT lookup and no longer
repeats the PS1-to-Falcon channel conversion for every covered texel.

Each page is now held at 64 colour-class/brightness banks, laid out as
`[page][bank][palette index]`.  Two host-owned prepared tables coexist because
they have different safety contracts:

| Table | Size |
|---|---:|
| Flag-bearing long CLUT: 6 * 64 * 256 * 4 | **393,216 bytes (384 KiB)** |
| Qualified-opaque RGB555X word CLUT: 6 * 64 * 256 * 2 | **196,608 bytes (192 KiB)** |
| Both prepared tables | **589,824 bytes (576 KiB)** |
| Indexed pixel data expanded to 16-bit texels (not done) | 786,432 bytes |

The M68030 texture-upload path owns and writes both tables once; raster packets
only borrow read-only bank pointers.  The 384-KiB table retains colour, STP
bit 16 and validity bit 17 for potentially transparent and semitransparent
packets.  The 192-KiB table contains the exact low RGB555X word only and is
selected exclusively through the source-triangle proof in section 3.8.
Neither table is DSP-visible or part of the wire format.  Both are anchored
after the pinned hot buffers so their addition cannot silently move the
framebuffer, packet buffer or raster state.

Prepared CLUTs are still far cheaper than expanding all six texture pages per
bank.  Bank `SHADE_MAX` is the unscaled conversion, and darker/tinted banks
are derived from it at upload time rather than by re-running the PS1 channel
arithmetic per sample.

Only the colour is scaled. STP and the validity flag describe the texel itself,
not how brightly it is lit, so they are copied unchanged into every bank.

`shade_ramp_table` holds the brightness of each level as a numerator over 16.
It is a linear ramp from a 7/16 ambient floor to full brightness, and it is the
one place to retune the look. Measured against the unshaded render of the same
22.5-degree frame, as a median pixel brightness and a count of texels crushed
to black out of 23,992: a 6/16 floor gives 0.47 and 127, the current 7/16 ramp
gives 0.50 and 118, and 8/16 gives 0.56 and 94 but visibly flattens the
modelling.

The ~6% RGB-conversion row in the rasterizer cost model is consequently a
legacy-path estimate. The latest run measures the complete rasterizer only, so
it does not isolate exactly how many of the saved cycles came from that one
operation.

### 6.8 Semitransparency

The current 50/50 blend reads the existing destination pixel. It is inherently
local to the M68030 framebuffer unless a DSP-visible framebuffer or an external
rasterizer is introduced.

### 6.9 Framebuffer clearing

The clear stage is 17.5 ms, 2.5% of the current frame, since the Z-buffer's exit
removed two thirds of its traffic. The DSP cannot directly clear the M68030
framebuffer in the present setup. A M68030 longword clear already runs; a
Falcon blitter strategy or lazy per-tile clearing would be the next options,
but at 2.1% this is far down the priority list.

### 6.7a DSP pixel rendering compared with F030CT (2026-10-04)

**Confirmed implementation evidence, not a new performance measurement.**
F030CT's [`falcon/dsp/tc.asm`](../F030CT/falcon/dsp/tc.asm) composes final
RGB565 rows into a 512-word ring; its SSI transmit interrupt drains the ring.
[`src/smkx_tc.c`](../F030CT/src/smkx_tc.c) arms record DMA on the inactive
screen and caches converted graphics pages, splitting oversized frames into
row bands. Its [true-colour investigation](../F030CT/analysis/ct.md#true-colour-with-pre-converted-tiles-every-mode-exact-2026-09-27-night)
records exact reference comparisons under patched Hatari `639fadf6`, not
physical-Falcon validation. Thus final DSP pixels need not pass through CPU
PIO or a CPU pixel-copy loop. TREX's existing SSI prototype streams setup/row
records and does not implement this final-pixel renderer.

**Texture residency is the first gate.** The six embedded TIMs each contain
256x256 8-bit texels: 393,216 bytes (384 KiB), before any palette or geometry.
The DSP's 32,768 external 24-bit words provide 98,304 bytes (96 KiB) shared by
code and data; three texels packed per word would still require 131,072
words for all pages. The current host's 576-KiB preshaded tables also cannot
be copied wholesale. A DSP pixel path would need a measured sampled-texture
working set, compact tiles/page caching or texture reduction, and a smaller
palette/shading representation. Total page allocation does not establish how
many texels the mesh actually uses; that working-set analysis is outstanding.
Packing, caching and generating shades trade capacity for DSP computation and
input transfers, so none is a demonstrated speedup.

**Ordering and output are separate gates.** TREX overwrites triangles in the
host's exact far-to-near OT order, including its within-bucket order. Grouping
triangles by texture would change visibility. Sequential record DMA cannot
scatter arbitrary triangle pixels into screen addresses: a final-pixel path
needs ordered row/band composition (or another explicitly validated scheme),
with the necessary texture pages available before each band's samples. Small
row buffers are sufficient in principle; a full local framebuffer plus the
current geometry is not.

For the 240x224 render window, final 16-bit output is 107,520 bytes/frame.
At section 7.4's 1 MB/s SSI ceiling this alone takes **at least 107.5 ms**;
a full 256x224 display takes at least 114.7 ms. These are theoretical wire
floors, not measured throughput or FPS. F030CT reports about 146 ms for full
screen output at its different 25.175-MHz routing configuration in the
emulator. Computation can overlap transmission, but texture uploads, ring
interrupts, bus contention and buffer ownership still require measurement.
TREX must retain its RGB555X output/reference contract rather than assuming
F030CT's RGB565 words are interchangeable.

The existing DSP-row/CPU-texel split remains an alternative that avoids DSP
texture residency. Comparing it with final-pixel DSP drawing requires the
texture working-set trace, exact OT/image gates and a physical-Falcon
end-to-end timing; no new baseline or implementation priority is claimed here.
The reusable architecture rule is recorded in
[F030Arcade PORTING.md](../F030Arcade/PORTING.md#the-falcon-dsp-as-a-co-processor).

## 7. Falcon SSI and crossbar findings

The important hardware detail is that Falcon audio/DSP hardware contains a
programmable connection matrix, commonly called the crossbar. The crossbar is
controlled by the Falcon DMA/sound registers and routes serial/DSP and DMA
streams between several sources and destinations.

The official 1992 Falcon030 Hardware Reference Guide describes these source
classes:

- external input,
- DSP transmit,
- DMA playback, and
- ADC input.

The destination classes include:

- DAC,
- external output,
- DSP receive, and
- DMA record.

This means that a DSP transmit stream can be routed to DMA-record and written
into a system-RAM sound buffer. Conversely, DMA playback can feed DSP receive,
and the guide explicitly says playback and record can operate in parallel. The
crossbar is therefore more capable than a simple external SSI connector.

### 7.1 Important Falcon registers

| Register | Function |
|---|---|
| `$FF8930` | Crossbar source controller |
| `$FF8932` | Crossbar destination controller |
| `$FF8934` | External clock divider |
| `$FF8935` | Internal clock/sample divider |
| `$FF8936` | Record-track selection |
| `$FF8937` | Codec input selection |
| `$FF8938` | ADC input selection |
| `$FF8939` | Input amplification |
| `$FF893A` | Output attenuation |
| `$FF893C` | Codec status |
| `$FFA200` | DSP host interface |

The register listing documents source and destination mux selections, clock
choices, handshake bits, and the special DSP transmit/receive paths.

### 7.2 XBIOS control model

The normal Falcon sound/DSP control model is:

1. configure source and destination with `Devconnect()`,
2. select clock and prescaler,
3. allocate/configure DMA buffers with the sound XBIOS calls,
4. call `Dsptristate()` to connect the DSP to the matrix, and
5. use buffer/frame interrupts or buffer pointers to consume the stream.

The sound DMA is audio-oriented: the Falcon exposes 16-bit stereo/track DMA
channels, while the DSP itself works with 24-bit words. A 3D setup stream would
therefore need a defined packing format and careful framing. In handshaked
mode, however, the Hardware Reference Guide says there is no sample-rate or
track interpretation: DMA input supplies a gated clock and transfers one word
at a time as quickly as the endpoints and memory bus permit.

The DSP56001 SSI itself is full duplex and supports programmable framing and
8-, 12-, 16-, and 24-bit word lengths. The Motorola manual gives a reference
SSI rate of 6.75 Mbit/s at 27 MHz oscillator/4. More specifically for this
machine, Atari documents the Falcon's internal 32 MHz clock divided by four as
an 8 Mbit/s bit clock, **1 MB/s**, and calls that the maximum DSP-SSI and
DMA-record/playback rate. This is still a specification, not a throughput
measurement under Videl and rasterizer bus load.

### 7.3 SSI versus the DSP host port

The current M68030/DSP protocol uses the DSP host interface. The Falcon host
interface supports dedicated DSP-word transfers and DMA modes, and is the
appropriate path for command/response traffic and arbitrary 24-bit control
records.

SSI/crossbar streaming becomes interesting for a continuous bulk stream:

```text
DSP56001
    |
    | DSP-XMIT / SSI
    v
Falcon crossbar
    |
    | DMA-RECORD
    v
System-RAM ring buffer
    |
    v
M68030 packet consumer/rasterizer
```

This can reduce synchronous host-port involvement and allow producer/consumer
overlap. It does not, by itself, make the DSP able to write the Videl
framebuffer or the M68030 Z-buffer directly.

DMA input has two distinct protocol levels which must not be conflated. The
Falcon's handshaked mode provides **transport flow control**: DMA input is the
clock source and gates the clock when its 32-byte FIFO cannot drain. That is
the required mode here; Atari explicitly warns that true-colour video can
starve non-handshaked sound DMA and lose data. It does not provide
**application framing**: frame id, record count, end marker and checksum are
still required so a complete buffer can be distinguished from a shifted or
partial stream.

Historical DSP software documentation also notes that the crossbar matrix
driver was not fully implemented in one Unix/Linux-era DSP software project.
This does not mean the Falcon hardware path is impossible, but it indicates
that software setup and validation are non-trivial.

### 7.3a Cho Ren Sha: block-gated, word-blind host-port PIO

The published 2016 Falcon build of Cho Ren Sha 68k provides a concrete stock-
machine precedent. Static inspection of `sz2.tos` (SHA-256
`2bad86f4524665b0eedc6e385f6583315fcfef6ab1078f90bce5f601ef527ce5`)
shows one host-flag decision at the block boundary (`BTST #3,$FFFFA202` and a
matching HF0 update through `$FFFFA200`). The inner RLE/restore dispatcher then
reads `$FFFFA204` and `$FFFFA206` directly. There is no RXDF status test in the
per-word path.

That distinction matters on a 16 MHz M68030:

- compared with `dsp_block_handshake`, every blind word avoids one peripheral
  status read plus at least one conditional branch, so the CPU instruction path
  is necessarily faster when the DSP is ready;
- it is a timing contract, not flow control. Cho Ren Sha performs framebuffer
  run copies between reads, giving the DSP time to prepare the next control
  word. A tight sequential receiver has less slack and must first prove that a
  tight DSP sender always stays ahead;
- the result is a static instruction-path fact, **not a measured Falcon
  throughput**. No microseconds-per-word figure is inferred from a working
  game binary.

This does not argue for non-handshaked SSI DMA. With SSI-to-record-DMA the
M68030 executes no per-word read loop at all; the handshake is hardware
back-pressure that gates the serial clock when the DMA FIFO cannot drain.
Disabling it saves no CPU instructions and reintroduces the documented risk of
FIFO overflow under true-colour Videl bus contention.

The safe host-port prototype for this renderer is therefore: one HF2/HF0
block rendezvous, a declared fixed word count, an unrolled blind receive loop,
and an end marker/checksum. It must be compared on a physical Falcon against
both the current RXDF-polled loop and handshaked SSI DMA. A word mismatch or
timeout rejects it; a Hatari timing alone cannot select it.

### 7.4 Concrete SSI/DMA span-stream contract -- model implemented, hardware pending

There are two offline models, and they answer different questions.  Neither
touches Falcon hardware.

[`tools/ssi_framing_model.py`](tools/ssi_framing_model.py) is the RECORD
stream's 16-bit framing contract: lossless 24-to-16-bit unit splitting, the
frame/footer envelope that distinguishes a complete buffer from a shifted,
truncated or duplicated one, and capacity behaviour including the geometric
worst case.  Run it directly (`python tools/ssi_framing_model.py`, 198,912
checks).  Section 7.4a is that contract and supersedes the row-stream
specification for anything scoped to "DSP -> CPU result records only".

[`tools/ssi_stream_model.py`](tools/ssi_stream_model.py) is the ROW stream's
protocol and full-mesh cost/buffer model, and is the one the SSI/DMA bring-up
tools import.  `--self-test` covers CRC failure, truncation, capacity
overflow, shade changes, `RUN16`, clipping and modulo-16-bit U/V recurrence
(`make ssi_stream_model_test`).  The rest of 7.4 -- the ABS/SET_SHADE/RUN16
coder, the 86.9-KB row figures, the 2x192-KiB row sizing -- is the row-stream
specification this file models.

The target hardware configuration is
nevertheless exact enough to implement without rediscovering ownership:

1. acquire the Falcon sound lock; snapshot the complete 24-bit sound-DMA
   start/end/count registers, mode, operation, Crossbar `$FF8930/$FF8932`, divider/track
   `$FF8934..$FF8936`, DSP tristate and affected MFP interrupt state;
2. stop record DMA, select a one-shot 16-bit record buffer with `Setbuffer`,
   and configure DSP SSI for 16-bit transmit words;
3. in `$FF8930`, replace only DSP-XMIT bits **7..4** with **`$C`**: connected,
   32-MHz source, handshake enabled.  In `$FF8932`, replace only DMA-RECORD
   bits **3..0** with **`$2`**: source DSP output, handshake enabled.  In raw
   masked form those fields are `(old8930 & $FF0F) | $00C0` and
   `(old8932 & $FFF0) | $0002`.  The equivalent XBIOS `Devconnect(1, 1, 2,
   1, 0)` setup must produce those read-back fields; DMA is single-shot, never
   looped.

   **Corrected 2026-08-20.**  Earlier revisions of this section named bits
   15..12 of `$FF8930` and 11..8 of `$FF8932`, with the field values `$C` and
   `$1`.  Both registers hold four four-bit fields and the two this route
   needs are the LOW ones: bits 15..12 of `$FF8930` are the A/D converter's
   source select and bits 11..8 of `$FF8932` are external output's.  The
   validator in `TREX/m68030/ssi_dma.s` was written against the wrong text and
   therefore could not have passed on a correctly routed machine.  The
   corrected fields are confirmed by a live transfer (below); the prescale is
   1 rather than 0 because prescale 0 selects the STE-compatible divider;
4. arm DMA record only after the inactive buffer and DSP frame id agree.  The
   stream is variable length, so the DSP sends `SSI_END` with the actual word
   count and CRC after emitting the footer.  The host waits for the DMA current
   pointer to reach `start + 2*actual_words`, stops the channel, and only then
   treats a valid footer/count/CRC as consumable; a footer without the pointer
   check, or a pointer without a valid footer, is insufficient;
5. on every normal exit, abort and error path, stop only the owned channel and
   restore the saved registers/state before releasing the sound lock.

The 32-MHz/4 SSI setting has an Atari-specified ceiling of 8 Mbit/s = 1 MB/s.
That is a wire limit, not achieved bandwidth.  Handshake remains enabled so
the DMA FIFO gates the clock under true-colour Videl contention.

Application framing is a sequence of big-endian 16-bit units:

| Record | Exact contents |
|---|---|
| Frame header, 8 words | magic `$5353`, version/flags, 32-bit frame id, mesh id, buffer generation, capacity in words, reserved |
| Packet header, 9 words | `$E000 | row_count`, source triangle, 32-bit OT key, shade/tint state, DSP packet flags, low 16 bits of `du/dx`, low 16 bits of `dv/dx`, signed packet `y_start` |
| `ROW_ABS`, 3 words | `(x0 << 8) | (count-1)`, U Q8.8, V Q8.8; `x0 < 240` leaves `$Fxxx` for controls |
| `SET_SHADE`, 1 word | `$F100 | level`, emitted only when the exact Gouraud bank changes |
| `ROW_SKIP`, 1 word | `$F200 | (skip_count-1)`, advances logical rows with no drawable X span; count 1..256 |
| `RUN16`, 7 words | `$F000 | (run_length-1)`, initial ABS row, signed `(dx,dcount)` bytes, signed 16-bit `du,dv`; exact modulo-16-bit recurrence, length 3..256 |
| Frame footer, 6 words | end magic `$5AA5`, 32-bit frame id, actual packet count, actual word count, CRC-16 over header through last row |

The decoder stops each packet after `row_count` logical rows, counting both
`ROW_ABS`/`RUN16` rows and `ROW_SKIP` rows, so RLE does not need a forward
body-size field.  `RUN16` is selected only when seven words beat the
corresponding absolute rows; it can never expand geometry.  Shade control can
add at most one word per row.  The packet header carries the horizontal U/V
gradients because the M68030 still advances U/V inside the pixel loop; their
low 16 bits are sufficient because the sampled coordinates are modulo 16
bits.  `y_start` anchors the logical row sequence, including empty rows.  The
model round-trips absolute, shade-change, signed-delta and 16-bit-wrap
fixtures, accepts an empty-row fixture, and rejects malformed or trailing
words.

The first implementation slice now also defines a **compact-record shadow
stream**.  It is deliberately a host-side mirror of the existing
`GET_TRIANGLES` result, not a second live DSP producer: the host can copy each
18-word packed DSP record before the normal 22-field unpack and compare the
two paths without changing rendering.  Its records are:

| Record | Exact contents |
|---|---|
| Compact record, 39 words | `$D012`, 32-bit global source triangle, then 18 native DSP words as `(zero-extended high byte, low 16 bits)` pairs |
| Compact frame header/footer | Same 8/6-word framing and CRC as the span stream; bit 15 of version/flags is `COMPACT_RECORD_FLAG` |

The 24-bit expansion is intentionally not presented as the final bandwidth
format.  It is word-aligned and preserves every DSP bit, which makes it a
useful transport and field-comparison baseline.  `tools/ssi_stream_model.py`
round-trips the compact frame, rejects non-zero padding or CRC corruption, and
`TREX/m68030/ssi_dma.s` exposes `ssi_dma_pack_compact_record` plus the
`ssi_dma_shadow_begin`, `ssi_dma_shadow_append_record`, `ssi_dma_shadow_finish`
and `ssi_dma_shadow_abort` state machine.  The latter
writes the same header/footer, reserves footer space on every append, and
updates CRC-16 over the payload.  At the current 1,018.96 survivor/packet
estimate this shadow is approximately **79,507 bytes/frame** (`28 + 1,018.96
* 78`), an estimate rather than a captured DMA bandwidth result.

The optional `trex_m68030_ssi_shadow` target links that builder into a separate
diagnostic binary.  Its frame path calls `begin`, appends each raw
`GET_TRIANGLES` survivor before the normal unpack, then calls `finish` or
`abort` on fallback.  The data path remains host-port-only: initialization
only runs the stopped ownership/read-back probe, and no live SSI producer or
DMA transfer is started.  Its successful link is not a hardware transport
result.

The first end-to-end host-port check passed under Hatari 2.6.1, TOS 4.02,
Falcon mode, 4 MB ST-RAM and DSP emulation on 2026-08-19.  The optional binary
wrote `TREX/m68030/ssi_shad.res` for frame 0; the Python decoder accepted its
header/footer/CRC and found 854 records in 33,320 words (66,640 bytes), with a
declared capacity of 40,000 words and footer CRC `$4F0D`.  This is an emulator
framing/copy result only.

The same optional binary now calls the owner during initialization.  It does
not start DMA; it claims the channel, performs the post-`Devconnect` raw
Crossbar read-back gate when reached, writes `TREX/m68030/ssi_route.res`, and
releases the channel before DSP shutdown.  The five signed big-endian
longwords are `claim_result`, `route_result`, `claim_stage`, raw source, and
raw destination.  The 2026-08-19 Hatari report was `[-1, -2, 2, 0, 0]`:
the conservative idle-DMA snapshot gate rejected the emulator's inherited
sound state before `Devconnect`, so `route_result=-2` means “validator not
reached.”  This is a useful safe-refusal result, not a route or DMA success;
physical Falcon read-back remains outstanding.

The separate `trex_m68030_ssi_rows` target now shadows the same validated
`gpu_packet_buffer` as complete clipped rows.  Its nine-word packet header
adds `y_start`; `ROW_SKIP` preserves thin-triangle rows whose X interval is
empty, while `ROW_ABS` carries the clipped X/count and Q8.8 U/V start.  This
target emits frame 0 once, writes `ssi_rows.res` and a six-longword
`ssi_rows.status` sidecar, and a `ssi_rows.pkt` packet sidecar for independent
verification; live SSI/DMA remains disabled just like the compact target.  A
Hatari 2.6.1/TOS 4.02/Falcon/DSP-emulation run on 2026-08-19 produced 854
packets, 4,090 logical rows, 2,257 non-empty rows and 1,833 `ROW_SKIP` rows in
16,304 words (32,608 bytes), with footer CRC `$6914`.  The Python decoder and
`make ssi_rows_verify` independently recomputed and matched every packet
header and row event.  These are measured emulator framing/copy results, not
physical DMA throughput or image-equivalence results.  Gouraud produced no
`SET_SHADE` changes in this frame.

The `trex_m68030_ssi_hatari` target now implements the first running end-to-end
transport-to-rasterizer version.  It builds the same full-row stream, hands the
completed buffer to `ssi_dma_hatari_consume_frame`, and then feeds the validated
rows into the existing resolved pixel bodies.  The consumer accepts a buffer
only after checking the row-frame header, packet markers, logical row counts, X
bounds, footer frame/count/length and CRC.  The Hatari-only handoff then walks
the existing far-to-near Ordering Table, maps each host packet to its stream
packet, and calls the direct texture/CLUT pixel entry with the SSI row's clipped
X/count/U/V/Y/shade state.  `ROW_SKIP` advances logical Y without entering a
pixel body; the normal CPU DDA is not advanced by the feed path.

The status sidecar is the 23-longword `ssihatri.sta` (an 8.3 GEMDOS name).
Fields 0-13 publish the parser result and rasterized-pixel count; fields 14-22
publish the pending-frame handoff, OT nodes visited, mapped packets, row
callbacks, status writes, resolve progress, visible-map count, map misses and
the first missing host index.  The 2026-08-19 Hatari 2.6.1/TOS 4.02/Falcon/
DSP-emulation run accepted all **16,304 words**, **854 packets**, **4,090
logical rows**, **1,833 `ROW_SKIP` rows**, and CRC `$6914`; the feed visited and
mapped **854/854 OT nodes**, reported **0 map misses**, entered **2,257
non-empty row callbacks**, and counted **4,679 rasterized pixels**.  `make
ssi_hatari_verify` independently matched the transport counters and complete
packet DDA.  These are measured Hatari/emulator results, not physical Falcon
SSI/DMA bandwidth or a physical-framebuffer result; the target still does not
start SSI/DMA or exercise Crossbar registers.

For the pixel handoff gate, paired Hatari capture builds with
`-DTREX_DUMP_FRAME=0` produced byte-identical `fb.res` files for the normal CPU
renderer and the SSI-fed renderer: `cmp` returned zero differences and both
files hashed to
`cacebce2809290265d90d2a6af044691b2a6f681e350d1d90a5d1902bbd67b5b`.  This is a
measured frame-0 emulator equivalence check; it does not establish physical
Falcon DMA/cache behavior or equivalence for the later choreography frames.

The `trex_ssi_loopback` target packages the same path as `TREXSSI.TOS` with a
matching `TREXSSI.LOD`, so it can be copied to a physical Falcon without
renaming the DSP file. This is a Falcon-runnable software loopback, not the
physical SSI implementation: the 68030 builds and consumes the in-memory
stream, while the SSI, Crossbar and record-DMA registers remain untouched.
It is intended to establish real-machine startup, memory-budget and
framebuffer behavior before the physical owner/consumer gate is enabled.
The loopback produces its frame-0 sidecars once; later frames deliberately
fall back to the normal CPU rasterizer. No physical-Falcon FPS or DMA result
is claimed by this artifact.

The feed is deliberately Hatari-gated.  The shipping CPU path retains its
normal OT walk and pixel entry, while the Hatari path keeps the resolve pass,
skips its normal OT draw, and consumes the validated row stream in painter's
order.  A real DMA consumer must preserve the same complete-buffer boundary,
generation/frame/count/length/CRC checks and fallback behavior before this
handoff can be moved onto hardware.

Ownership is ping-pong, not a ring with ambiguous readers:

```text
buffer A: M68030 read-only, rasterizing frame N
buffer B: DMA-RECORD write-only, DSP producing frame N+1
boundary: stop/complete -> verify generation/frame/count/length/CRC -> swap
failure : do not swap; discard B and use the existing host-port/CPU path
```

Each buffer is **192 KiB**, 384 KiB total.  With the corrected nine-word
packet header, the rounded full-mesh cost model is approximately 92,977 bytes
for ABS rows and 117,856 bytes with a shade control on every row, before any
`ROW_SKIP` overhead.  These are estimates from 12,439.35 rows and 1,018.96
packets per frame; no compression
credit is taken until real DSP rows have been captured.  The earlier 86,892 /
111,770 figures belonged to the superseded six-word header and must not be
used for buffer sizing.  The asset-level
geometric worst case is 2,724 x 224 rows: 3,693,772 ABS bytes or 4,914,124
bytes with a shade control on every row.  Therefore the DSP must reserve footer
space, stop before capacity, write an overflow footer and force the fallback;
192 KiB is an observed-corpus bound, never an unconditional geometry bound.

#### 7.4b The route runs: live DSP-XMIT to DMA-RECORD transfer

`make trex_m68030_ssi_dma` builds `trex_ssi_dma.tos`, the first bring-up
target that claims the sound channel, routes the Crossbar and **starts the
record engine**. Section 7.4d adds a separate live packet target. It runs one
framed burst before the renderer starts, hands the channel back, and then
renders normally through the unchanged host-port path.

Three defects had to be fixed before anything could move, and each is worth
recording because none of them would have produced a diagnosable failure:

1. **The route was validated against the wrong register fields.**  See the
   correction in step 3 above.  The gate compared `$FF8930 & $F000` with
   `$C000` and `$FF8932 & $0F00` with `$0100`, which are the A/D converter and
   external-output fields.  On a correctly routed Falcon it fails.
2. **The claim gate rejected an idle machine.**  It refused to proceed when
   any of the low four bits of `$FF8900` were set.  Those bits are
   end-of-buffer interrupt *source selects*, and their power-on value is
   `$05` -- Hatari resets the register to exactly that.  A quiescent machine
   that had never played a sound was therefore rejected before `Devconnect`,
   which is precisely the `claim_stage 2` / `route_result -2` result the
   2026-08-19 run reported.  `$FF8900` is still captured and restored, and
   `Setinterrupt` is still never called; the gate is now the two ENABLE bits
   of `$FF8901` alone.  The mask used for that was also wrong: `$000F`
   covered two undefined bits and missed **record** enable at bit 4, so it
   could not have rejected an inherited recording client -- the one case it
   exists for -- while rejecting a repeat flag left by a stopped one.  It is
   now `$0011`.
3. **Every XBIOS return was tested against zero.**  The sound XBIOS calls do
   not share one success convention: `Locksnd` answers 1, several answer 0,
   and `Soundcmd`/`Devconnect` answer a previous setting.  A healthy machine
   was rejected at `Soundcmd`, which returned `2`.  The gate is now the
   XBIOS-wide one -- negative is an error -- and all thirteen raw returns are
   published in the sidecar.

The producer is new.  `CMD_SSI_STREAM` (`$40`, in the DSP's previously
single-member bit-6 control range) configures the SSI for 16-bit transmit,
switches PC5 to a GPIO output and drives it by hand as the handshake frame
line, then transmits a host-authored 8-word header, a generated ramp payload
and a host-authored 6-word footer.  It costs 103 DSP program words; the
program now ends at P:`$0985` against the P:`$09BF` ceiling.  The frame
envelope is host-authored on purpose, so the *entire* expected frame --
including its CRC-16/CCITT-FALSE -- exists on the host before the transfer and
the capture is checked by compare rather than re-derived from whatever
arrived.  The payload is a ramp rather than a pseudo-random pattern because a
ramp localises a transport fault to an index instead of only reporting
"wrong".

Ordering is not negotiable: the record window is armed **before** the DSP is
told to transmit, because the handshake makes DMA-RECORD the master and a
stopped channel never clocks the SSI; and the DSP's reply is collected
**after** the transfer, because it does not answer until its burst is done.
Both waits are bounded -- the host on the 200 Hz tick, the DSP on a spin
count that collapses to a single test after the first stall -- so a dead
route reports rather than hanging the machine.

**Measured, Hatari 2.6.1 (corrected DSP clock), TOS 4.02, Falcon, 4 MB
ST-RAM, DSP emulation, 2026-08-20.**  A frame of **16,304 words / 32,608
bytes** -- deliberately the exact size of the measured frame-0 full-row span
stream -- moved over the route and arrived byte-exact:

| Field | Value |
|---|---|
| claim | stage 13, route validated |
| `$FF8930` / `$FF8932` read-back | `$00C0` / `$0002` |
| raw field write needed after `Devconnect` | **no** |
| pre-claim `$FF8901` / `$FF8900` | `$00` / `$05` |
| armed `$FF8901`, `$FF8935`, `$FF8920/21` | `$10`, `$01`, `$0043` |
| CACR during the transfer | `$00003111` (both caches enabled) |
| transferred | 32,608 bytes, all 16,304 words |
| elapsed | 26 ticks of the 200 Hz clock = 130 ms |
| DSP reply | `ACK_SSI_STREAM`, stall status 0 |
| capture vs. host expectation | identical, footer CRC `$0809` |

`make ssi_dma_verify` re-derives the payload, the footer counts and the CRC
from the capture's own header and confirms the same verdict independently of
the on-target compare.

The failure contract was exercised, not just written.  A fault-injected build
that skips the arm step leaves the Crossbar with nothing to clock, which is
the worst case for a route where the sink is the master.  Measured on the same
configuration: the DSP abandoned its burst and answered `ACK_SSI_STREAM` with
stall status 1; the host's wait returned -1 after its full 400-tick timeout
with **0 bytes** moved; the compare reported index 0, got `$DEAD` (the poison
the probe writes into the window beforehand), expected `$5353`; `make
ssi_dma_verify` rejected the run naming the clear record-enable bit; and the
renderer went on to complete 34 normal frames.  A bring-up probe whose failure
mode is a hung machine reports nothing, so this path matters as much as the
success path.

Two findings from that table deserve to be separated from the pass/fail:

- **TOS 4.02's `Devconnect(1, 1, 2, 1, 0)` already produces the exact raw
  fields.**  The masked read-modify-write this file specifies was a no-op on
  this configuration.  It is retained because it costs nothing and removes a
  dependency on a particular TOS revision, but the read-back gate -- not the
  forced write -- is what makes that safe to say.
- **130 ms for 32,608 bytes is 245 KB/s, and that is Hatari's number, not the
  Falcon's.**  Hatari clocks handshaked DMA-record from its sample-rate
  interrupt: one word per `CPU_Freq / rate / playTracks / 2` cycles, which at
  16 MHz, divider 1 (62,500 Hz) and one track is 128 CPU cycles per word =
  125,000 words/s = 250 KB/s.  The measurement lands on that structural
  ceiling to within the tick resolution, which is good evidence the transfer
  really is being clocked by the emulated Crossbar -- and equally good
  evidence that it says nothing about the Falcon's specified 8 Mbit/s = 1 MB/s
  wire rate.  On hardware the handshake gates a free-running serial clock
  instead.  **A physical-Falcon transfer time is still outstanding and cannot
  be obtained from this build.**

The cache coherency gate is now implemented rather than absent.  The record
engine writes system RAM without the 68030 seeing the bus cycles, so
`ssi_dma_invalidate_dcache` clears every data-cache entry (CACR bit 11, `CD`)
before the host reads the capture.  The 68030 data cache is write-through, so
there is nothing dirty to push and a bulk invalidate is the complete
contract; the CACR image above confirms the data cache was in fact enabled
during the transfer, so this is a real requirement and not a no-op.  It
covers a buffer the CPU reads *after* the transfer, which is why the
transport waits for the declared end address first; it does not make a buffer
safe to read while DMA is writing it.  **Physical-Falcon confirmation is
still outstanding**: Hatari does not model the 68030 caches' interaction with
DMA at all, so this build cannot distinguish a correct contract from a
missing one.

What Hatari still cannot close: physical SSI timing, real cache behaviour,
bus contention against true-colour Videl, and DMA data ownership on hardware.
The first hardware implementation must field-compare every decoded row
against the existing host record before it is allowed to feed the rasterizer.

**The probe is packaged for hardware** (2026-09-02).  `make ssi_dma_package`
produces `TREXDMA.ZIP` -- `TREXDMA.TOS`, `TREXDMA.LOD` and a 40-column
`README.TXT` -- for running on a physical Falcon, which is the only place the
two outstanding questions above can be answered.

The packaging exists because the pair cannot be assembled by hand safely.
`CMD_SSI_STREAM` is `$40`, in the DSP's bit-6 control range, and it is
assembled **only** with `SSIPROBE=1`.  Sent to any other image the
dispatcher's control-range leaf falls through to `command_reset`, so the
probe would reset the DSP, read `ACK_RESET` where it waits for
`ACK_SSI_STREAM`, and report a transport failure against a machine that is
fine -- the exact false negative this campaign cannot afford on hardware,
where a re-run is not cheap.  Until now nothing paired the two: the
`trex_m68030_ssi_dma` rule copied the *tracked default* image, which has no
`CMD_SSI_STREAM` in it at all.  The `TREX_SSI_DMA` build therefore loads
`TREXDMA.LOD` rather than `trex_dsp.lod`, and
`tools/check_ssi_dma_package.py` gates the package on the pairing: the `.TOS`
must name `TREXDMA.LOD`, and the `.LOD` must end at `P:$09B8` -- the SSI
bring-up configuration's extent, which the default's `P:$09A6` cannot be
mistaken for -- and must not be byte-identical to the tracked image.

**The package also turns the per-frame stats flush off**, which the
development default leaves on.  `stats_flush_enabled` rewrites
`render_stats.res` after every frame -- a GEMDOS create/write/close per
frame, which this file's own comment already identifies as "free under
Hatari's host-side emulation but a real disk access on hardware".  Left on,
a Falcon run would hit the disk once per frame, distorting the frame rate it
reports and pointlessly hammering the drive; the SSI result itself would be
unaffected, since the probe runs once in `trex_init` before the frame loop
and writes its two sidecars there.  It is a data longword precisely so this
costs no layout change, so `tools/patch_data_flag.py` clears it in the
packaged binary -- deriving the offset from the same build's listing rather
than a hard-coded number -- and the package gate refuses a package where it
is still set.  `trex_shutdown` still writes the file once on a clean keypress
exit, which is what the note asks the tester for.

Both halves were then exercised.  The packaged files, unzipped into their own
directory and run there, reproduce this section's table exactly: claim stage
13, `$FF8930`/`$FF8932` = `$00C0`/`$0002`, 32,608 bytes in 130 ms, footer CRC
`$0809`, and `verify_ssi_dma.py` confirms the capture against an
independently rebuilt frame.  The same binary with the default image
substituted reports `transfer did not complete: 0 bytes moved in 400 ticks`,
writes both sidecars and does not hang -- it renders nothing afterwards,
because the stray `command_reset` cleared the DSP's resident geometry, which
makes the mis-pairing unmistakable rather than subtle.

#### 7.4c Implementation plan and current slice

Implementation is deliberately staged so every failure can return to the
existing host-port path:

1. **Offline model — implemented.**  `tools/ssi_stream_model.py` defines the
   canonical words, CRC-16/CCITT-FALSE, `ROW_ABS`, `ROW_SKIP`, `SET_SHADE`,
   `RUN16`, packet gradients and Y anchoring, compact 24-bit record framing,
   capacity checks and decoder self-tests.  `make
   ssi_stream_model_test` passed on 2026-08-19 in the repository environment;
   this is a host-side protocol result, not a Falcon transport measurement.
2. **Physical transport test — implemented and running in emulation.**  The
   common sound/DMA XBIOS wrappers and `TREX/m68030/ssi_dma.s` owner are
   present.  The owner captures/restores idle DMA and Crossbar state under
   `Supexec`, leaves MFP interrupts untouched, rejects an inherited *running*
   channel, and follows `F030MXDRV`'s proven lock, stop, explicit matrix setup
   and reverse cleanup.  `make trex_m68030_ssi_dma` now completes the whole
   route: claim, raw Crossbar read-back, armed one-shot record window, a DSP
   SSI producer (`CMD_SSI_STREAM`), the declared-end completion gate, the
   data-cache invalidate and a full-frame compare.  Its 2026-08-20 Hatari run
   moved 16,304 words byte-exact; section 7.4b has the table and the three
   defects that had to be fixed first.  The optional `trex_m68030_ssi_shadow`
   target still records only the claim gate and raw route fields in
   `ssi_route.res`, with the channel stopped.  The remaining hardware step is
   to run the same probe on a physical Falcon and to compare RXDF-polled PIO,
   block-gated blind PIO and handshaked SSI DMA there under true-colour Videl
   load.  `make ssi_dma_compile_test` only checks assembly; `make
   ssi_dma_verify` checks an emulator capture.  Neither is a hardware or
   throughput result.
3. **Compact-record mirror — host-shadow integration implemented.**
   Before the normal `GET_TRIANGLES` unpack, copy the 18 raw DSP longwords plus
   the global chunk base into the compact 39-word form, frame it, and validate
   it with the executable model.  The assembly packer and the
   begin/append/finish/abort builder now enforce capacity and CRC rules; the
   optional `trex_m68030_ssi_shadow` binary calls it from the chunk drain while
   the normal renderer remains unchanged.  The Python round-trip fixture and
   the Hatari-generated `ssi_shad.res` artifact both decode successfully.  The
   optional owner probe is separate and leaves DMA stopped; the live DSP-SSI
   producer and physical DMA sink remain disabled.  The next gate is to route
   this same builder's buffer through the owned record channel, then compare
   every source index, native word, footer count and CRC against the host-port
   transaction on hardware.
4. **Full-row shadow stream — host-shadow integration and independent
   verification implemented.**  The
   optional `trex_m68030_ssi_rows` target walks the exact validated packet
   setup, applies the CPU path's Y/X clipping, U/V prestep and shade clamp,
   and emits `ROW_ABS`/`ROW_SKIP` records with packet `y_start`.  Its Hatari
   frame-0 artifact decoded successfully on 2026-08-19; this validates
   framing, capacity, CRC and row-count alignment.  `tools/verify_ssi_rows.py`
   then recomputes the DDA from `ssi_rows.pkt` and matches every packet/event
   in the decoded stream.  This is still not physical SSI or byte-identical
   framebuffer output; the next gate is the same comparison over two
   revolutions and the synthetic hold.
5. **Hatari transport loopback and rasterizer feed — implemented.**  The
   `trex_m68030_ssi_hatari` target hands the completed row buffer to an
   in-memory DMA consumer, validates framing/packet-row accounting/bounds/
   footer/CRC, resolves packet texture state once, and feeds the existing
   pixel bodies in OT order.  The sidecar's 854-node/854-packet/0-miss result
   and 2,257 row callbacks are checked by `make ssi_hatari_verify`.  This closes
   the emulated transport-to-rasterizer boundary but not the Falcon SSI/DMA,
   cache-coherency or physical-framebuffer gates.
6. **Physical same-frame stream consumer.**  Port the validated Hatari handoff
   to the owned DMA buffer, retaining the complete-buffer boundary and the
   host-port rebuild fallback for overflow, timeout, CRC or cache failure.
   The transport underneath it now exists and is exercised end to end
   (7.4b); what is missing is a DSP that emits real span rows rather than a
   generated ramp, and a physical machine to measure it on.
7. **Cross-frame overlap.**  Only after same-frame correctness and hardware
   throughput are measured: DMA frame N+1 into the inactive 192-KiB buffer
   while the M68030 rasterizes frame N.  Static UV input requires either a DSP
   memory rebalance or SSI playback DMA; that combined path is a separate
   hardware gate.

The stream packet parser must build the complete OT before rasterization.  A
packet cannot be drawn as it arrives because painter's visibility depends on
the far-to-near OT walk.  DMA buffers are therefore ping-pong owned: the CPU
reads one, DMA writes the other, and a buffer swaps only after pointer,
generation, frame ID, word count and CRC validation.

### 7.4a Record-stream contract -- frozen and proved offline

This is the format for the scope the SSI plan actually calls for first,
**DSP -> CPU result records only**, with animation and control traffic left on
the host port.  It is implemented and self-testing in
[`tools/ssi_stream_model.py`](tools/ssi_stream_model.py).

**The payload is the existing 18-word packed span record, unchanged.**  Nothing
about the record's meaning is reopened: `SPAN_RECORD_WORDS` in
`TREX/dsp/trex_dsp.asm` and `DSP_SPAN_RECORD_WORDS` in `trex_m68030.s` are the
two ends of a contract already validated field-for-field over two revolutions
(4.1b).  Only the framing is new, so only the framing needs proving.

**Correction to 9.2 found while transcribing it.**  Section 9.2 states the
record travels "packed at fourteen words" and lists `uv0pack`/`uv1pack` as
wire fields.  Both are stale: the constant is **18** in both sources, and the
sorted UV byte pairs are not transmitted at all -- the host rebuilds them from
`gpu_texture_meta_buffer` through the two slot ids in w0.  8.2a's "eighteen
words" was the correct figure.

Encoding, big-endian throughout:

| Element | Units | Contents |
|---|---:|---|
| Frame header | 8 | magic `$5353`, version/flags, 32-bit frame id, mesh id, buffer generation, 32-bit capacity in units |
| Record | 36 | the 18 packed words, each as two units: `(w >> 16) & $FF`, then `w & $FFFF` |
| Frame footer | 8 | magic `$5AA5`, status, 32-bit frame id, record count, 32-bit actual unit count, CRC-16/CCITT over everything preceding |

**Two units per 24-bit word, with no width-aware packing.**  w0 is provably
16 bits, w4 is 12, and w14 is two 12-bit fields, so a tighter packing would cut
36 units to about 31 -- roughly 14%.  It is deliberately rejected: 2.4c prices
the entire host port at 14.2 ms/frame, so a width-aware format buys 14% of a
14-ms term and pays with a silent corruption mode the first time any field
outgrows its assumed width.  Two units per word is lossless for all 2^24
patterns by construction and needs no per-field range assumption.  If a future
measurement ever makes the wire matter, this is a one-constant change.

**Buffer sizing, and a real difference from the row stream.**  A record stream
is bounded by triangle count, not by coverage, so its worst case is a number
the mesh cannot exceed:

| Case | Records | Bytes | KiB |
|---|---:|---:|---:|
| Average frame (8.2a) | 1,149 | 82,760 | 80.8 |
| Armed prepass capacity (2.3f `PREPASS_MAX`) | 1,335 | 96,152 | 93.9 |
| **Geometric maximum, every triangle survives** | 2,724 | 196,160 | **191.6** |

The geometric maximum fits in 192 KiB, which the row stream could never claim
-- 7.4 had to call its 192 KiB "an observed-corpus bound, never an
unconditional geometry bound."  **But the margin is 448 bytes, 0.2% of one
buffer.**  One more 24-bit word in the record costs 10,896 bytes and overflows;
a 19-word record needs 202.2 KiB.  This pipeline has changed the record width
before (17 to 18 words for the Gouraud level starts), so **size the pair at
2 x 256 KiB if the memory map can afford it** rather than copying 192 KiB
across from the row-stream section.  The overflow path stays implemented and
tested either way: a wedged DSP or a capacity field corrupted in transit has to
fail closed.

**What the self-tests prove** (198,912 checks, fixed seed, reproducible):
lossless round-trip of the word codec over all 24-bit boundary and single-bit
patterns plus 200,000 random draws; whole-frame round-trip at 0, 1, 2, 31, 32,
33, 1,149, 1,335 and 2,724 records; and rejection of every corruption the DMA
path can produce -- truncation, one-unit shift, trailing unit, odd length,
single-bit flips at six positions, stale frame id, stale generation, a dropped
record, a torn ping-pong buffer built from two frames, a stale footer left by a
longer previous frame, and encoder-side malformed input.  Decoding is
all-or-nothing by design: there is no resynchronisation, because a half-good
buffer silently reaching the rasterizer is exactly the failure this envelope
exists to prevent.

**What it does not prove.**  Nothing about crossbar setup, DMA ownership, cache
coherency or achieved bandwidth -- 7.4's two hardware gates are untouched and
still block activation.  At the specified 1 MB/s ceiling the average frame is
82.8 ms and the geometric maximum 196.2 ms, against the 275.3 ms window outside
the packet stage (2.4c): a 30% duty cycle typically and 71% at worst, contending
for ST-RAM with a rasterizer that 2.5 already measured sitting at the memory-bus
floor.  And the framing has not been run against captured DSP output; it does
not need to be for format correctness, since the 18 words are opaque to it and
already validated, but the first hardware bring-up must still field-compare
decoded records against host-port-delivered ones exactly as 4.1b did.

**The reason to build this remains the one 2.4c established**, not the one this
chapter was written for: the transfer it replaces is worth 14.2 ms, and the
case for the stream is the ~173 ms of exposed DSP time it lets the CPU overlap.

### 7.4d Live packet SSI/DMA and cooperative next-frame build (2026-10-04)

`make DOSBOX=/path/to/DOSBox trex_ssi_pipeline` pairs `trex_pipe.tos` with
`TREXPIPE.LOD`. `ssi_pipeline_package` builds `TREXPIPE.ZIP`, containing the
release/FPS `TREXPIPE.TOS`, matching DSP image and `README.TXT`. The release
has no application disk writes and no fault-injection branch. The diagnostic
hash target is `trex_ssi_pipeline_hash`. These are separate, opt-in live paths;
the default host-port CPU executable remains byte-identical to 2.4n's accepted
DBRA build. DSP `SSIPROBE=2` selects record command `$44`; mode 1 remains the
ramp probe. The seven-digit configuration ID stays intact, and the DSP source
hash/build dependencies include `ssi_pkt.asm` and `ssi_crc.i` (DOS 8.3 names).
The CPU module is `TREX/m68030/ssi_packets.s`.

**Ownership and scheduling.** The CPU draws packet page A for frame N while
DSP FINISH/prelight, BUILD and DMA populate page B for frame N+1. UV pairs are
still host-supplied in 32-triangle chunks, so this is cooperative production,
serviced between rendered packets. Only a fully received frame page is swapped
at the next frame's packet boundary. Sorting/resolving/drawing retain one
global Ordering Table and painter order. Service preserves live OT registers
D7/A2/A3; the other data/address registers are dead at that call site. Raster
DDA state has already been published by the packet return.

The sound lock is held for the session. Each transaction arms a single-shot
DMA window before telling the DSP to send. Record RUN-clear **and** the end
pointer must pass before stopping, invalidating the data cache or reading the
window. Live completion polls are read-only: TOS 4.02 `Buffoper` clears the
record-bank selector, and restoring a previously sampled RUN bit can restart
a channel that just completed. After stopped `Setbuffer`, one raw control
write selects record and starts it (`$90` in the emulator gate); the record
bank stays selected until stop. Timeout diagnostics reselect the bank only
while stopped. The initial rejected captures were complete, CRC-valid packets;
correcting the poll/start ordering removed those false timeouts.

The phase machine is idle -> FINISH pending -> BUILD pending -> DMA-owned
chunk -> frame page ready. Once a completed chunk's identity/count/length and
SSI reply are valid, the CPU launches the next BUILD **before** CRC/expansion.
This overlaps DSP setup with CPU validation. CRC and native RX expansion read
each payload unit once; the packet unpacker runs only after CRC success. A
ready-poll guard keeps pending calls outside the large service body, and a
completed unpack services any already-ready next BUILD reply without returning
to the renderer. Tail collection checks deadlines even when a failed channel
never signals completion.

**Wire contract.** Each survivor remains eighteen opaque 24-bit words. Two
full words become three big-endian 16-bit units: high 16 of A, low 8 of A then
high 8 of B, low 16 of B. This is lossless without field-width assumptions and
reduces the old padded payload by 25% (54 instead of 72 bytes per record).
Version 1 **flags 2** identifies this packing; the earlier flags-1 fixtures in
`ssi_framing_model.py` remain the original padded format. The eight-unit
header is `$5353,$0102,frame_hi,frame_lo,chunk_base,generation,units_hi,units_lo`.
The eight-unit footer is `$5AA5,status,frame_hi,frame_lo,survivors,units_hi,
units_lo,CRC`. Exact units are `16+27*survivors`. Identity is the upcoming
animation's 32-bit frame number; generation advances per nonempty transfer.
CRC-16/CCITT-FALSE (initial FFFF) covers all preceding header/payload/footer
units, excluding its own final unit. `$44` takes frame high/low and generation,
and replies `$700044` plus bounded TDE-stall status after transmit completion.
Normal GET_TRIANGLES remains available for PIO recovery.

The DSP keeps table bases in R4/R5, offsets in N4/N5 and the byte-extraction
coefficient in Y1; emission clobbers A/B/X1/Y0 and preserves R0/LC/transmitted
X0. Signed MPY extraction followed by FF masks is exact for bit-23-set input.
`tools/generate_ssi_crc.py` exhausts all 65,536 XOR inputs, generates both
processor tables and checks DSP byte extraction against the bitwise CRC.
The CPU table is a generated big-endian `ssi_crc_table.bin`, included through
`ssi_crc_table.i`. The CPU uses a zero high index word plus
68030 scaled long indexing; it does not reread a payload for a separate CRC
pass. `tools/verify_ssi_packets.py` independently decodes flags 2 with Python's
CRC implementation and can compare every expanded word against a PIO capture.

**Memory.** Two DMA windows are 1,760 bytes each; the next packet page is
348,672 bytes, with 16 bytes reserved for runtime alignment of the second
page to a 16-byte cache line. The CPU word-CRC table is 131,072 bytes. The complete diagnostic
text/data/BSS is 16,746 / 1,302,166 / 2,292,830 bytes (3,611,742 total); the
release is 16,860 / 1,302,052 / 2,292,840 (3,611,752 total). This includes the
shared SSI owner's existing diagnostic allocations. Both run with 4 MiB ST RAM
in the emulator. The DSP borrows dead chunk-UV slots 0..14 for the envelope
and slot 15 for a full-width temporary; CRC/word state adds two on-chip Y words.
Two 256-word CRC tables occupy previously unused X:$366A-$3869; 373 pad words
pin chunk UVs at X:$39DF. This variant omits the unarmed occlusion sweep but
retains its index loader for prelight/BUILD. Its `_DATA` initialization payload is 8,001 bytes;
the existing `Dsp_LoadProg` workspace is 8 KiB, so conversion-buffer capacity
as well as P/X/Y space must be rechecked before growing initialized code/data.
It ends at P:$0885, 314 words below
P:$09BF, and cannot be paired with the host prepass diagnostic. Default DSP
allocations/program extent remain those of 2.4n.

**Refusal, recovery and shutdown.** DMA/frame/CRC failure discards the private
page, stops/releases the channel and drains the bounded pending reply, including
an already-launched next BUILD. It then rebuilds the same projection through
PIO. If no safe reply boundary remains, DSP transactions are disabled so the
legacy unbounded reader is not entered. Shutdown drains pending work and
restores saved sound/Crossbar state. `ssi_force_pio` permits a same-layout
control via `tools/patch_data_flag.py`. Diagnostic `ssi_packet_inject_fault`
values 1/2/3 cause one CRC/identity/stopped-DMA fault; release omits the switch.
The 12-longword `ssi_pipe.res` reports enabled/phase/frame/deadline/projection/
buffer/units/claim/failure-phase/failures/chunks/received-units. Those chunk
counters include any partly produced next frame. Rejected captures are
`ssi_pkt.res`; independent `ssi_pio.res` is emitted only when no next command
is pending and the previous SSI acknowledgement proves a safe boundary.

**Validation and measured performance.** Motorola DOS assembly reports 0
errors/0 warnings; normal and live CPU builds link cleanly. All **512** live
SSI frame hashes match the original CPU/DSP baseline byte-for-byte, including
the moving hold; frame-100 SHA256 is
`d89958b314c924ad6654f5e92cd29b859ab99b0c4f197170dfe8cfc0216f3d16`.
CRC, identity and stopped-DMA injections each produce exactly one refusal,
recover through PIO and match the first eight baseline frame hashes. The
independent captured-packet check matches all 252 native words in the first
14-record chunk while correctly rejecting its deliberately flipped CRC.
`tools/check_ssi_exit.py` injects a real keypress through Hatari's documented
control socket: diagnostic and release both relinquish the live route and
leave DMA idle; the release emits no application dumps. This is not a physical
cache-coherency gate or a comparison of every register with its claim-time
image (the boot image precedes TOS sound initialization). The old ramp probe
still captures all 32,608 bytes, CRC `$0809`, in 130 ms, armed control `$90`.

Exact **265-frame diagnostic** measurements use patched Hatari `639fadf6`,
TOS 4.02, 16 MHz 68030, MMU off, CPU/cache exact, Videl contention on and
4 MiB ST RAM. All other profiles and physical-machine results are separate.
Raw manifests, inputs' SHA256s, counters and experiment decisions are recorded
in `docs/performance/ssi-pipeline-2026-10-04.json`.

| Same-layout final executable | ms/frame | FPS | exposed packet stage | raster bracket |
|---|---:|---:|---:|---:|
| forced PIO | 601.868 | 1.661 | 163.0 ms | 403.4 ms |
| live SSI/DMA | 632.396 | 1.581 | 65.1 ms | 531.5 ms |

The SSI raster bracket **includes cooperative service, CRC/expansion and UV
submission**, so it is not an isolated pixel-kernel timing. The exposure drops
about 98 ms, but the whole emulated frame is 30.5 ms slower. The PIO prefix
records 9,049,666 writes / 1,149 final packets; SSI records 9,051,663 / 1,150.
Both 512-frame image sequences are exact; the small redundant-work difference
is recorded rather than claimed as a same-record field-equivalence gate.
Earlier measured SSI revisions were 795.453 ms (padded records/two small CPU
CRC tables), 667.264 ms (dense records/combined full-word CRC), 657.868 ms
(ready polling), 648.943 ms (scaled indexing), 635.453 ms (early BUILD) and 634.868 ms
(before runtime page alignment). The final alignment change saves 2.472 ms
over that last revision; the paired PIO control remains 601.868 ms.
These are distinct linked layouts, not isolated mechanism measurements.

**No FPS gain is claimed.** The default stays on PIO. The emulator clocks
handshaked SSI at the 250 KB/s structural rate in 7.4b; the Falcon's specified
1 MB/s is a theoretical ceiling, not measured throughput and not an excuse
to rescale the entire frame. The hardware package makes actual FPS, cache
coherency, sound-state restoration and record equivalence testable on the
Falcon. Promotion requires a physical result and an end-to-end gain; full DSP
pixel rendering/texture residency remains a separate investigation in 6.7a.

### 7.4e The CPU-side CRC, priced: 11.7 ms -- it is not what the pipeline loses to (2026-11-18)

**Question.** 7.4d's raster bracket grows about 128 ms when the live pipeline
replaces PIO. The table-driven CRC was the obvious suspect: one lookup per
16-bit unit into a 131,072-byte table, behind a 256-byte data cache. It is
sized here by removing it, not by estimating it.

**Instrument.** `-DTREX_SSI_CRC_PROBE` (`make trex_ssi_pipeline_crcprobe`,
`trex_pipe_nocrc.tos`, paired with the unchanged `TREXPIPE.LOD`) empties the
`SsiPacketCrcUnit` macro and drops the final compare and branch. Twelve NOPs
after the DBRA of `.payload_crc`, executed once per chunk, and four at the
compare site keep every address outside the unit loop where it was: the
listings put `ssi_packets_shutdown` at `$1D08` in both builds, and the two
linked files differ in 60 text bytes, all inside `$1CAE-$1CFF`, plus the
relocation table (one absolute reference fewer, one byte shorter). Header and
footer lookups (15 units per chunk) and the envelope, identity, count and
length checks stay live. The DSP still computes and transmits its CRC. The
build without the define is byte-identical to the `trex_pipe.tos` of 7.4d
(SHA256 `2e853024...515c`); the PIO control is that same executable with
`ssi_force_pio` patched to 1 by `tools/patch_data_flag.py`. **This is a timing
instrument and never a shipping option**: it removes the only payload-integrity
check, and its failure-injection modes are meaningless.

**Measured**, identical 265-frame diagnostic prefixes, Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected
32 MHz DSP, 4 MiB ST RAM. This emulator is newer than the `639fadf6` of 7.4d,
so all three arms were re-taken on it rather than compared with the recorded
figures; it reproduces the PIO and SSI frames of 7.4d to 0.7 and 1.3 ms. Raw
counters and input hashes are in
[`docs/performance/ssi-crc-probe-2026-11-18.json`](docs/performance/ssi-crc-probe-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings.

| Cycle-exact, MMU off, contention on | ms/frame | FPS | exposed packet stage | raster bracket |
|---|---:|---:|---:|---:|
| forced PIO | 601.21 | 1.663 | 162.77 ms | 403.89 ms |
| live SSI/DMA, CRC | 631.11 | 1.585 | 64.98 ms | 531.55 ms |
| live SSI/DMA, CRC probe | **619.38** | 1.615 | 68.89 ms | 516.09 ms |

| MMU ledger, contention off | ms/frame | FPS | exposed packet stage | raster bracket |
|---|---:|---:|---:|---:|
| forced PIO | 426.64 | 2.344 | 155.75 ms | 240.34 ms |
| live SSI/DMA, CRC | 539.42 | 1.854 | 200.13 ms | 308.57 ms |
| live SSI/DMA, CRC probe | **535.79** | 1.866 | 205.02 ms | 299.77 ms |

As in 7.4d the SSI raster bracket includes cooperative service, expansion and
UV submission. All six arms reproduce the frame-100 checkpoint
`d89958b3...3d16`. Both SSI arms of each profile write 9,051,663 pixels and
end with 1,150 packets, and their `ssi_pipe.res` reports the route enabled
with zero failures; the PIO arms write 9,049,666 / 1,149 with an all-zero
status file, i.e. the route was never claimed.

**What the CRC costs.** Removing it takes 15.46 ms out of the cycle-exact
raster bracket and **11.74 ms off the frame (1.9%)**; on the MMU ledger 8.80 ms
and 3.62 ms. The cycle-exact run received 7,619,990 units in 20,702 nonempty
chunks (both counters include a partly produced next frame), about 27,500
payload units and 57.5 KB per frame, so the lookup costs about **0.56 us, or
nine CPU clocks, per unit** on that profile. The CRC is therefore 12% of the
127.7 ms the bracket grows by, not the bulk of it.

**What this rules out.**

- **No cheaper integrity check can make the live pipeline win in the
  emulator.** With the CRC gone entirely it is still **18.2 ms slower than
  PIO** on the cycle-exact profile and **109.2 ms slower** on the MMU ledger.
  The remaining ~112 ms of bracket growth is the unpack and UV submission that
  PIO performs inside its packet stage, plus new service work; that split is
  not attributed here.
- **Saved CPU time partly returns as waiting.** The exposed packet stage
  *grows* when the CRC is removed: +3.91 ms of the 15.46 saved on cycle-exact,
  +4.89 of 8.80 on the MMU ledger. On the MMU ledger the exposed stage of the
  live path (200.1 ms) exceeds that of PIO (155.8 ms) although the transfer is
  supposed to hide it. Both say the live frame is bound by the DSP-side chunk
  cycle and not by CPU service, most strongly where the rasterization window
  is short.
- **This is the first MMU-ledger measurement of the live pipeline**:
  539.4 against 426.6 ms. 7.4d measured the cycle-exact profile only.

**Inference, not measurement -- confirmed by measurement in 7.4f.** 57.5 KB per frame at the emulated 250 KB/s
structural rate of 7.4b is about 230 ms of wire per frame, and the transmit
of each chunk is serial with its BUILD and with the host launching the next
one. That makes the emulated wire the largest single term of the chunk cycle,
and it is an emulator property: the rate of a real Falcon is unmeasured. If
so, the emulator can neither rank this pipeline against PIO nor reward cheaper
CPU service, and only the `TREXPIPE` hardware package can. A direct test would
be a wire-rate sweep in the emulator fork; it has not been run.

**Disposition.** The CRC stays. The default stays on PIO. No shipping code
path changes; the default and live executables are byte-identical to those of
7.4d.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_ssi_pipeline trex_ssi_pipeline_crcprobe
cp TREX/m68030/trex_pipe.tos hatari_runs/pio.tos
python3 tools/patch_data_flag.py hatari_runs/pio.tos \
  TREX/m68030/build/trex_pipe.lst ssi_force_pio 1 0
python3 tools/measure_frames.py TREX/m68030/trex_pipe_nocrc.tos \
  TREX/m68030/TREXPIPE.LOD hatari_runs/crcprobe-ce --dsp-name TREXPIPE.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 1500
```

Repeat the last command for `trex_pipe.tos` and `pio.tos`, and without the
two profile options for the MMU ledger.

### 7.4f Four record tracks: the route at 0.8 MB/s, and the packet pipeline was wire-bound (2026-11-18)

7.4b measured the route at 245 KB/s and 7.4e inferred that the live packet
pipeline of 7.4d is bound by that rate. Both are settled here by changing one
number.

**The lever.** The route was brought up with `Settracks(0, 0)`, one track. The
Crossbar clocks handshaked DSP-XMIT at `sample rate x tracks x 2` words a
second, so one track at the 32 MHz clock and prescale 1 is 62,500 x 2 =
125,000 words/s = 250 KB/s, and four tracks are 500,000 words/s = 1 MB/s,
the Falcon's specified ceiling. `-DTREX_SSI_TRACKS4` assembles
`ssi_dma.s` with `Settracks(3, 3)`; nothing else changes -- not the DSP image,
not the framing, not the window sizes. Without the define `ssi_dma.o` is
byte-identical to before. Four tracks at 25.175 MHz is the configuration
F030CT and the ScummVM DSP chunky-to-planar route use; four tracks at 32 MHz
is this file's own combination.

**Transport probe** (`trex_ssi_dma.tos`, the 7.4b ramp frame, Hatari
`2.6.1-devel (Nov 18 2026)`, fork source `c5d5bf34`):

| Tracks | armed `$FF8920/21` | 32,608 bytes in | rate | capture |
|---|---|---:|---:|---|
| 1 | `$0043` | 130 ms | 245 KB/s | identical, CRC `$0809` |
| 4 | `$0343` | **40 ms** | **796 KB/s** | identical, CRC `$0809` |

The elapsed time is read on the 200 Hz tick, so 40 ms is eight ticks and the
true figure lies between 35 and 40 ms; the structural rate is 1 MB/s.
`tools/verify_ssi_dma.py` rebuilds the frame independently and accepts both.

**Live packet pipeline** (7.4d's `trex_pipe.tos` and `TREXPIPE.LOD`, relinked
against the four-track `ssi_dma.o`), identical 265-frame prefixes:

| Build | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Live SSI/DMA, one track | 631.26 ms / 1.584 FPS | 539.34 ms / 1.854 FPS |
| Live SSI/DMA, **four tracks** | **596.66 ms / 1.676 FPS** | **427.74 ms / 2.338 FPS** |
| Legacy host-port pipeline (4.1g) | 599.70 ms / 1.668 FPS | 425.68 ms / 2.349 FPS |
| Default draw-order pipeline (4.1g) | 540.89 ms / 1.849 FPS | 363.06 ms / 2.754 FPS |

Four tracks take **34.6 ms** off the cycle-exact frame and **111.6 ms** off
the MMU-ledger frame; the exposed packet stage falls 65.1 -> 11.4 ms and
200.0 -> 47.8 ms. Every run reports the route enabled with zero failures, all
512 frame hashes of the four-track hash build match the reference, and the
frame-100 checkpoint is `d89958b3...3d16`.

**What it settles.**

- 7.4e's inference was right: the one-track pipeline was bound by the emulated
  wire, most visibly on the MMU ledger where the rasterization window is
  short. At four tracks it is level with the host-port pipeline it was built
  to beat -- and still 56 and 65 ms behind the draw-order default, which hides
  the same wait without any transport.
- The route can carry a much larger stream than the records: 100 KB per frame
  is about 125 ms at the measured rate. That is the number section 3.16's
  span-and-offset stream needed.

**Not established.** No physical Falcon has run the route at any track count.
Whether a real record engine accepts four tracks at the 32 MHz clock in
handshake mode, and at what rate, is a hardware question; 25.175 MHz would cap
the same configuration near 786 KB/s. The default route stays at one track
until that is known.

Raw counters are in
[`docs/performance/ssi-tracks-2026-11-18.json`](docs/performance/ssi-tracks-2026-11-18.json).

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_ssi_pipeline
tools/vasm/vasmm68k_mot TREX/m68030/ssi_dma.s -quiet -Felf -m68030 \
  -DTREX_SSI_TRACKS4 -o TREX/m68030/build/ssi_dma4.o
tools/vlink/vlink TREX/m68030/build/trex_pipe.o TREX/m68030/build/ssi_dma4.o \
  -tos-fastload -b ataritos -s -e start -o TREX/m68030/trex_pipe4.tos
python3 tools/measure_frames.py TREX/m68030/trex_pipe4.tos \
  TREX/m68030/TREXPIPE.LOD hatari_runs/pipe4-ce --dsp-name TREXPIPE.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
```

### 7.4g Span-and-offset stream: the DSP walks rows and pixels, 365.2 ms cycle-exact (2026-11-18)

3.16 measured what the 68030 would cost if spans and texel offsets were handed
to it, and 7.4f showed the route can carry them. This section builds the
producer and the transport and measures the whole frame. It is an opt-in pair,
`make trex_m68030_span`: `trex_span.tos` (`-DTREX_SPAN_STREAM`, linked against
the four-track `ssi_dma.s` of 7.4f) and the `SPANSTREAM=1` DSP image, which
the host loads as `TREXSPAN.LOD` and as nothing else. The default pair is
byte-identical to before.

**Status: the default pipeline since section 7.4h.** The "opt-in" wording, the
`trex_span.tos` / `TREXSPAN.LOD` names and the reproduction commands below
describe the state in which it was first measured; 7.4h has the current build
targets and file names. The mechanism, protocol and measurements stand.

**Division of work.** The pipeline is 4.1f's: the DSP sends one depth key per
survivor, the host sorts them and lists the survivors, far to near, in BUILD
chunks. New is a mark, bit 12 of a listed triangle number. A marked triangle
is not returned as a span-setup record. BUILD runs `make_triangle_span` for it
as before and then `span_stream_walk`, which rasterizes it row for row and
pixel for pixel and transmits the result over SSI into one DMA record window.
The 68030 draws it with the four-instruction loop of 3.16. An unmarked
triangle travels and is drawn exactly as in the default pipeline. Only
qualified-opaque triangles (3.8) can be marked -- 911 triangles of an average
frame of the 265-frame prefix, carrying about 95% of its pixels -- and
`span_stream_share` says how many of every 256 of them are.

**Wire format.** Sixteen-bit units, per marked triangle, in draw order:

```text
per span   (tint << 4 | level) << 8 | length - 1
           y << 8 | x of the first pixel
           one unit per pixel: V integer << 8 | U integer
then       $FFFF
```

Twice the position unit is the byte offset of the first pixel in the
512-byte-stride render window; twice the header's upper byte is the span's
bank in the page's opaque word CLUT (sixteen 512-byte banks per tint, 3.8).
The stream carries no triangle number: the host walks its own draw list and
knows from `order_marks` whether a position is the next stretch of the stream
or the next packet. A triangle with no visible row is its terminator alone.

**The walker** (`span_stream_walk`, `ss_half`, `ss_header` in
`trex_dsp.asm`) reproduces `span_walk_half` to the bit:

- Chain X positions are 12.12 and live biased by 4095, as on the host. One
  `MPY` by 2^11 puts `ceil(x)` in A1 and the biased fraction, shifted, in A0;
  its twelve-bit complement is the prestep distance `f`.
- The U and V starts are `chain + floor(gradient * f / 4096)`: `MAC` with
  `f << 11` adds exactly that to an accumulator holding the chain value. Only
  the low sixteen bits are ever sampled, so the left chain's U lives in R5
  with its row step in N5, and the pixel's U in R4/N4: the address ALU's
  sixteen-bit add is the whole per-pixel U step. V is carried as `V << 8` in
  B so its integer part is the top byte of the transmitted word; the U
  fraction rides in the low byte, which a sixteen-bit SSI word never sends.
- The level is the left chain's Q4.8 level clamped to 0..15, per row.
- Left-edge and top clipping advance the chains by the clipped pixels or rows
  with the same products the host forms. Neither runs for the shipped camera,
  so those two paths are assembled and reviewed but **not exercised** by any
  run here.
- A unit is written when the transmitter is empty, and the wait has no bound.
  That is safe only because the host arms its window before the first chunk
  goes out; a full window would stall the DSP for good.

Registers: R4/N4, R5/N5 as above, R7/N7 the row's `y << 8`, R0 a span's pixel
count, R6 its position unit; R1-R3 and N2 stay BUILD's. The twelve cells the
row loop touches alias on-chip Y scalars below `Y:$40` (the lighting pass's
per-triangle temporaries, two projection temporaries and the three corner
levels, all dead while a triangle is walked), so every reference is the
one-word short form; two clip scratch cells sit in the class-counter bank an
`ORDERED` image never uses. The image ends at P:`$0975`, 74 words below the
`$09BF` ceiling (default `$07EF`). A first revision with long absolute cells
ended at `$09BA` and measured 395.6 ms cycle-exact with everything streamed,
against 389.7 ms now; the host gained the share knob between the two, so
that is not a same-layout pair.

**The host** (`TREX_SPAN_STREAM` in `trex_m68030.s`):

- `span_stream_init` claims the DSP-transmit -> DMA-record route once.
  Without it, or with `span_stream_wanted` or `gouraud_enabled` patched to 0,
  no entry is ever marked and the build is the plain draw-order pipeline.
- `span_stream_begin_frame` arms one 512 KiB record window per frame, before
  the first chunk. A handshaked word is recorded only when the DSP sends one,
  and the DSP sends only while it walks, so the window holds exactly the
  stream. The largest frame of the choreography is 170.2 KB.
- `span_tri_table` holds, per triangle, its texture page and that page's
  opaque word CLUT, or zero for a triangle that is not qualified-opaque;
  the conditions are the packet resolve's own and all static.
- The BUILD acknowledgement is sent only after the last unit has left the
  transmitter, so it also means "this chunk's spans are in the window". DMA
  wrote them behind the 68030's back; the host clears its data cache
  (`CACR` CD) at every acknowledgement, before the first read of that chunk.
- `stream_draw_packet` draws by list position: a marked position consumes the
  stream up to its terminator (`span_stream_draw`), any other the next packet.
- `span_stream_end_frame` compares the record address with the position the
  consumer stopped at and stops the channel. `spanstat.res` (eight longwords:
  claim result, streamed frames, bytes summed, bytes of the largest frame,
  streamed triangles, frames whose two ends disagree, arm failures, share)
  reports it.

**Validation.**

- `TREX_OFFSET_PROBE` now records and draws this wire format and shares
  `span_stream_draw`, so the stream the 68030's own walker records is the
  reference. Both builds write the checkpoint frame's stream to
  `spanstrm.res`; `tools/compare_span_stream.py` decodes and compares them.
  Frame 100 is **byte-identical**: 67,872 bytes, 1,052 triangles, 6,779 spans,
  19,326 pixels.
- All **512 frame hashes** match the reference at share 160 and at share 256;
  frame 100 is `d89958b3...3d16` in every run.
- Every run writes 9,049,666 pixels over the 265-frame prefix, the default
  pipeline's count, with the streamed pixels counted by the consumer.
- The record address and the read position agree in every streamed frame of
  every run, and the stream totals equal the probe's: 26,353,460 bytes and
  241,467 triangles over 265 frames at share 256.
- `SPANSTREAM=0` assembles the tracked default image (`8388cf9f...`); the
  default and offset-probe executables are byte-identical to before the
  stream code was added.

**Measured**, identical 265-frame prefixes, one linked executable with
`span_stream_share` patched (`tools/patch_data_flag.py`), Hatari `2.6.1-devel
(Nov 18 2026)`, fork source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected
32 MHz DSP, 4 MiB ST RAM. Emulator measurements, not physical-Falcon timings;
the two profiles must not be mixed.

| Share of 256 | Cycle-exact, contention on | MMU ledger | Stream per frame |
|---:|---:|---:|---:|
| 0 | 557.79 ms / 1.793 FPS | 378.47 ms / 2.642 FPS | 0.0 KB |
| 64 | 469.32 ms / 2.131 FPS | 330.45 ms / 3.026 FPS | 24.8 KB |
| 112 | 404.53 ms / 2.472 FPS | 336.21 ms / 2.974 FPS | 43.7 KB |
| 128 | 387.93 ms / 2.578 FPS | -- | 49.7 KB |
| 144 | 373.79 ms / 2.675 FPS | -- | 55.9 KB |
| 160 | **365.25 ms / 2.738 FPS** | 351.81 ms / 2.842 FPS | 62.3 KB |
| 176 | 368.53 ms / 2.713 FPS | -- | 68.3 KB |
| 192 | 372.94 ms / 2.681 FPS | -- | 74.7 KB |
| 208 | 376.89 ms / 2.653 FPS | -- | 81.0 KB |
| 256 | 389.72 ms / 2.566 FPS | 383.45 ms / 2.608 FPS | 99.4 KB |

For reference, the default draw-order executable measures 540.89 ms and
363.06 ms (4.1g). Share 0 is the same pipeline in this executable's layout,
still arming the window and clearing the data cache at every acknowledgement,
which is why it is 17 and 15 ms behind the default.

- **Cycle-exact: 557.8 -> 365.2 ms, 1.79 -> 2.74 FPS (+53%)** at
  the best share, and 389.7 ms with every qualified triangle streamed.
  Against the default executable's 540.89 ms that is **-175.6 ms and +48%
  FPS**.
- The curve has two slopes. Below the optimum the frame waits on the
  rasterizer, and every further 16/256 of the triangles handed to the DSP
  buys 14 to 22 ms. Above it the frame waits on the DSP and the wire, and
  every further 16/256 costs about 4 ms. The optimum is where the two
  processors finish together.
- On the MMU ledger, which charges the 68030 no instruction execution time,
  the rasterizer is cheaper and the optimum sits lower: the lowest of the five
  points taken is 330.5 ms at share 64, and with everything
  streamed the frame is slower than with nothing streamed. The balance point
  belongs to the machine that runs it.
- The stream is 99.4 KB per frame at share 256 (82.1 KB over all 512 frames),
  the size 3.16's recording predicted, and 62.3 KB at share 160.

**What it settles.** The transport question of 3.16 and item 26: a DSP that
walks rows and pixels, a handshaked SSI route at four tracks and a
four-instruction consumer are together faster than the 68030 rasterizing
alone, by 176 ms a frame against the default executable in the cycle-exact
emulator (193 ms against this executable with nothing streamed), at an
identical picture. The DSP's idle time (4.1e) is gone at full share: the frame then
waits on it.

**Not established.**

- No physical Falcon has run this, and three of its assumptions are
  emulator-only: four record tracks at the 32 MHz clock in handshake mode
  (7.4f), a record address that is exact to the word at the moment the DSP's
  acknowledgement arrives (a real record path has a FIFO), and data-cache
  coherency of a window read while DMA is still filling the part behind it.
- The share is spread evenly along the draw list. The DSP knows each
  triangle's size and the host does not. A size limit on the DSP was built
  for the 640x400 images in 7.4k: exact, worth 0 to -7.6% depending on the
  scene, and not a default.
- The two clip paths of the walker are unexercised (above).

**Next levers, unmeasured.** A one-unit span header (x and length, with the
level and the row sent only when they change) would remove up to one unit in
six from the wire (8,168 of 49,700 per frame at full share). At high shares
almost nothing is left to draw after the last chunk (the raster stage is
10.9 ms at share 256), so the DSP's FINISH work for the next frame is no
longer hidden behind it; that is read off the stage timers, not isolated.

**Memory.** The executable is 15,546 / 1,172,294 / 2,493,542 bytes of
text/data/BSS (3,681,382 in all) against 3,084,552 for the default: the
512 KiB record window, the 21,792-byte triangle table, 2,724 mark bytes and
the linked `ssi_dma.s`. It runs in the 4 MiB the measurements use.

Raw counters are in
[`docs/performance/span-stream-2026-11-18.json`](docs/performance/span-stream-2026-11-18.json).

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030_span
python3 tools/measure_frames.py TREX/m68030/trex_span.tos \
  TREX/m68030/TREXSPAN.LOD hatari_runs/span-ce --dsp-name TREXSPAN.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
cp TREX/m68030/trex_span.tos hatari_runs/span_all.tos
python3 tools/patch_data_flag.py hatari_runs/span_all.tos \
  TREX/m68030/build/trex_span.lst span_stream_share 256 160
make DOSBOX=/path/to/DOSBox trex_m68030_offset_probe   # the reference stream
python3 tools/compare_span_stream.py hatari_runs/span-ce/spanstrm.res \
  hatari_runs/offset-on-ce/spanstrm.res
```

### 7.4h The span stream is the default (2026-11-18)

7.4g's pair is now what `make trex_m68030`, `make trex_release` and the
hardware packages build. This section records what the switch changed and
what the defaults measure.

**What "default" means now.**

- **Host.** Every draw-order host defines `TREX_SPAN_STREAM` unless
  `-DTREX_PLAIN_ORDER` is given, and links `ssi_dma4.o` (`ssi_dma.s` with
  `-DTREX_SSI_TRACKS4`, 7.4f): `trex_m68030.tos`, `trex_run.tos`, `TREX.TOS`,
  `trex_framehash.tos`, `trex_pio_cal.tos`, `trex_prestep.tos` and the two
  rasterizer-split profile builds. The legacy variants of 4.1g are untouched.
  The profile builds' `TREX_PROFILE_NO_PIXELS` / `NO_ROWS` switches act on
  the record path only, not on `span_stream_draw`, so the split of
  `measure_split` (already marked stale) no longer isolates the rasterizer.
- **DSP.** `SPANSTREAM` defaults to `$(ORDERED)`, so the default
  configuration is `00001101s`: the tracked `TREX/dsp/trex_dsp.lod` is the
  span image (P:`$0975`, SHA256 `92d4744c...`, the image 7.4g measured), and
  `trex_dsp_cam.lod` its `OBJLIGHTS=0` counterpart (P:`$0962`). Every
  `ORDERED=0` variant -- legacy, SSI pipeline and bring-up, phase ladder -- is
  `SPANSTREAM=0` by construction, because the walker does not assemble on the
  legacy image; their images are byte-identical to before (legacy
  `14789e0a...`).
- **Pairing by file name.** The span host loads `trex_dsp.lod`, or
  `TREX.LOD` as the release. The plain draw-order pair is the A/B reference:
  `make trex_m68030_plain` builds `trex_plain.tos` (`-DTREX_PLAIN_ORDER`)
  and deploys the `SPANSTREAM=0` image as `TREXORDR.LOD`, the only name that
  host loads. That image is byte-identical to the default tracked before this
  section, and `trex_plain.tos` is byte-identical to the previous default
  executable except for the twelve bytes of the file name. The new default
  diagnostic executable differs from 7.4g's `trex_span.tos` in exactly the
  eleven bytes of its name string, so 7.4g's layout and measurements describe
  it. `make trex_m68030_span` remains as a name for the default pair.
- **Sound system.** The default now claims the sound system once at start-up
  (`Locksnd`, then the DSP-transmit -> DMA-record route, 7.4f) and releases it
  on exit. If the claim fails -- another program holds the sound system, or
  any gate of `ssi_dma_claim` refuses -- `span_stream_init` marks nothing and
  the run is the plain draw-order pipeline with the stream's host overhead
  (7.4g's share-0 row). The hardware notes (`FPSTEST.TXT`, `README.TXT`) say
  so; until this section the release never touched the sound system.

**Measured**, identical 265-frame prefixes, Hatari `2.6.1-devel`, fork
source `c5d5bf34`, TOS 4.02, 16 MHz 68030, corrected 32 MHz DSP, 4 MiB ST RAM.
The Hatari binary was rebuilt from the same source since 7.4g and hashes
differently (`d1dc43ab...` against `2007b44a...`). Raw counters and input
hashes are in
[`docs/performance/span-default-2026-11-18.json`](docs/performance/span-default-2026-11-18.json).
These are emulator measurements, not physical-Falcon timings, and the two
profiles must not be mixed. The release rows are the layout-identical timing
copy of 2.4e, `stats_flush_enabled` patched to 1.

| Build | Cycle-exact, contention on | MMU ledger |
|---|---:|---:|
| Previous default diagnostic (4.1g) | 540.89 ms / 1.849 FPS | 363.06 ms / 2.754 FPS |
| **Default diagnostic** | **365.34 ms / 2.737 FPS** | **351.77 ms / 2.843 FPS** |
| Previous default release (4.1g) | 543.08 ms / 1.841 FPS | 365.09 ms / 2.739 FPS |
| **Default release (`TREX.TOS`)** | **366.79 ms / 2.726 FPS** | **353.06 ms / 2.832 FPS** |
| Published v1.2 release, same emulator binary | 681.77 ms / 1.467 FPS | 510.26 ms / 1.960 FPS |

The diagnostic is **-175.6 ms, +48.1% FPS** cycle-exact and **-11.3 ms,
+3.2% FPS** on the MMU ledger; the release is -176.3 ms (+48.1%) and -12.0 ms
(+3.4%). The diagnostic reproduces 7.4g's share-160 figures to within one
200 Hz tick per 20 ms of run (365.34 against 365.25 ms, 351.77 against
351.81 ms), on the rebuilt emulator binary. The cycle-exact stages of the
diagnostic are set frame 13.5, packet 258.3, clear 16.2, raster 77.0 ms.
The share stays at 160, the cycle-exact optimum; on the MMU ledger share 64
measured lower (330.5 ms, 7.4g), and the share is one patchable data longword
(`span_stream_share`) if hardware puts the balance point elsewhere.
**Since 2.8a the default share is 168** (176 at 640x400): the shorter chunk
hand-over moved the balance point, and the defaults measure 348.5 / 339.2 ms
(diagnostic) and 349.0 / 339.3 ms (release).

The v1.2 row is the published `TREX.ZIP` (rebuilt from tag `v1.2`
byte-identically), timing-patched the same way. Its MMU-ledger figure
reproduces 2.4e's 511.2 ms within 1 ms on today's emulator binary, so that
comparison holds across the emulator rebuilds; its cycle-exact figure had
never been taken. v1.2 shipped the occlusion prepass armed, which removes
3,278 of 9,049,666 pixels over the prefix, so the two releases do not draw an
identical workload. This is what the **v1.3** release is measured against:
**-157.2 ms (+44.5% FPS)** on the MMU ledger and **-315.0 ms (+85.9% FPS)**
cycle-exact.

**Gates.** All **512 frame hashes** of the default hash build match the
reference (`frmhash.res` `0a3f2fa1...`), and frame 100 is `d89958b3...3d16`
in every run. Every 265-frame run writes 9,049,666 pixels and ends with 500
packets; `spanstat.res` reports a successful claim, 265 streamed frames,
16,519,624 bytes, 150,800 streamed triangles, no frame whose record address
and read position disagree and no arm failure, in all four runs (and 512
frames, no disagreement, in the hash run). The legacy, SSI pipeline, prepass,
phase, probe and bring-up hosts all still assemble and link.

**Not measured.** No physical Falcon has run the stream (7.4g's three
emulator-only assumptions stand). The hardware packages (`fps_package`,
`prof_package`) now carry it, so the next hardware run is its first; the
plain pair is the A/B partner, and a run whose `spanstat.res` claim word is
nonzero measured the fallback, not the stream.

**Reproduction.**

```sh
make DOSBOX=/path/to/DOSBox trex_m68030 trex_release trex_m68030_plain
python3 tools/measure_frames.py TREX/m68030/trex_m68030.tos \
  TREX/dsp/trex_dsp.lod hatari_runs/default-ce \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
python3 tools/measure_frames.py TREX/m68030/trex_plain.tos \
  TREX/m68030/TREXORDR.LOD hatari_runs/plain-ce --dsp-name TREXORDR.LOD \
  --cpu-core cycle-exact --videl-contention on --frames 265 --timeout 2400
```

### 7.4i Compact span stream at 640x400 -- built, lossless, measured SLOWER, not merged (2026-11-19)

At 640x400 the span stream carries 233.7 KB a frame (6.6a.1), at most
420.6 KB; at the route's structural 1 MB/s (7.4f) that is at least ~234 ms
of transfer a frame, which looked like half of the ~438 ms packet window.
This section shrinks the stream and measures whether the frame follows.

**What the stream is made of** (frame 100's `spanstrm.res`, 640x400,
measured): 83,617 units -- 54,503 texel offsets (65%), 28,434 span-header
units (34%: three per span, spans average 5.8 pixels), 680 terminators.
Only **7.9%** of pixels repeat the previous texel (runs: 46,039 of one
pixel, 4,054 of two, ~110 longer), so run-length coding grows the stream
(+25% to +55% for the two variants modelled), and a per-pixel "repeat"
flag would cost every pixel to save 8% of them. But **99.1%** of pixel steps
fit dU and dV in -8..7, within a triangle 97% of spans start on the next
row, the bank changes in 4.8% of them and the x step always fits -32..31.

**The encodings** (`TREX_HIRES` only, branch `hires-stream-compression`,
`6fc3190`):

- **Continuation header**, one unit: `D << 14 | 1 << 13 | (dx & 63) << 7 |
  length - 1` when the triangle's previous span was the row above with the
  same bank and length <= 128; otherwise the full three-unit header (with
  `D` in bit 14). `$FFFF` still ends a triangle.
- **Texel deltas** (`D = 1`, chosen per triangle when du/dx and dv/dx both
  lie in -7..6, which keeps every step, texture-edge wraps included, inside
  the nibbles): the first offset in full, then two pixels per unit as
  `(t1 << 4) + t2`, `t = step + $808`. The DSP needs no masking for that
  layout; the 68030 decodes each pixel as `((field & $0F0F) - $808)`.

**Lossless.** With the band clear armed in mode 2 and in mode 1, the
frame-sequence probe writes dumps byte-identical to `master`'s for all 265
frames; frame 100 is `f8781fbf...630e` in every run. The stream shrinks from
61.9 MB to 34.0 MB over the prefix (-45.1%), its largest frame from 420.6 to
222.9 KB.

**Measured** (265 frames, 14 MiB, emulator only), same 68030 binary for the
last two rows -- only the DSP image differs:

| 640x400 | Stream | Cycle-exact | MMU ledger | CE packet | CE raster |
|---|---:|---:|---:|---:|---:|
| Uncompressed (`master`, 6.6a.1) | 61.9 MB | **616.4 ms** | **561.7 ms** | 443.5 ms | 136.0 ms |
| Compact headers only | 51.9 MB | 642.8 ms | 593.7 ms | 475.2 ms | 130.8 ms |
| Headers + texel deltas | 34.0 MB | 715.2 ms | 582.2 ms | 458.3 ms | 220.1 ms |

- **The wire was not the bottleneck.** Cutting it by 45% does not shorten
  the packet stage: the SSI transfer overlaps the DSP's own work, and the
  frame waits on DSP arithmetic. The "half the packet window" figure
  above was an estimate from the structural rate, and it was wrong.
  **Corrected by 2.8 (2026-11-19):** the measurement above stands, this
  reading of it does not. The uncompressed walker spends 116.2 ms a frame
  waiting on the SSI transmitter, so the transfer is not hidden behind
  arithmetic; the compact encoders replaced that wait with about as much
  arithmetic of their own (2.8, an instruction-count estimate). A smaller
  stream only pays if producing it costs fewer clocks than the unit periods
  it removes.
- **Headers alone cost the DSP more than they save:** the per-span
  continuation test raises the packet stage by 31.7 ms cycle-exact.
- **The 68030 hotspot is the delta pair loop** (`.c_pair`): 7 instructions
  per pixel against the plain loop's 4, plus ~10 instructions of per-span
  setup at 5.8 pixels a span. Attributed by the A/B -- the header-only
  image never enters it and leaves the raster stage at 130.8 ms -- not by a
  profiler; ~89 ms cycle-exact. A table-driven decode would need one byte
  per pixel, which costs the DSP about what the wire saves.

**What it took to fit**, kept on the branch: the compact code pushed the
HIRES DSP image past `P:$09BF`, so 150 corner normals move from the Y window
to the X pad (`NORMAL_Y_COUNT` 2,707, index list at `Y:$0AEC`, P ceiling
`$0AEB`). A first attempt placed the code at `P:$7700` instead, the X pad's
alias; and the image, at 2,770 words in all, then hit TOS's load limit
(4.2): every run rendered nothing, which surfaced only as `dsp_state 0`
after two rounds of measurements had silently measured no DSP at all. The
fit came from emptying the band table at start-up instead of preloading it
(2,670 words). `dsp_fetch_bands` returns without talking to the DSP when
no program is loaded, instead of waiting forever; that guard alone is on
`master` since 2026-11-19. With an image TOS refuses, the 640x400 host
now completes its frames with `dsp_state` 0 instead of hanging at frame 0,
and with the real image it measures 617.5 ms cycle-exact and 562.0 ms on
the MMU ledger (6.6a.1's 616.4 / 561.7 ms before the guard shifted the
layout), frame 100 unchanged.

Not merged. Raw counters:
[`docs/performance/hires-compact-stream-2026-11-19.json`](docs/performance/hires-compact-stream-2026-11-19.json).

### 7.4j Reusing the row above's texel offsets -- modelled offline, lossy, not built (2026-11-21)

**The idea.** The span rasterizer's texture mapping is affine, not
perspective-correct (6.6g), so `u` and `v` are linear in screen x and y
across a triangle. At the same screen x, the next row's `(u, v)` is this
row's plus a constant `(du/dy, dv/dy)`. In principle the DSP could send one
packed delta per span instead of one offset per pixel, and the 68030 would
add it to the offsets it kept from the row above.

**Why it isn't exact.** The stream sends `floor(V) << 8 | floor(U)`, not
`(u, v)`. Along a row the fractional parts change with `du/dx` and `dv/dx`,
so the integer step from the row above to the same x is `floor(dU)` for some
pixels and `floor(dU) + 1` for the others, and the same holds in V. One
constant per row can only match one of the two cases.

**Modelled** (`tools/model_row_reuse.py`, offline, on the 640x400 frame-100
capture `hatari_runs/hires-ce/spanstrm.res` from 2026-11-18, before the
jungle trail; 55,942 streamed pixels). The model gives each row the best
possible constant, the most common packed difference:

| | Share of the pixels that have one above |
|---|---:|
| Pixels with a pixel directly above in the same triangle | 86.0% of all pixels |
| Exact, each row against the true row above | 74.5% (64.1% of all pixels) |
| One texel off, the same | 25.5% |
| Exact, each row against the rebuilt row above (what a decoder sees) | 62.8% |
| One / two texels off, the same | 36.5% / 0.7% |

The other 14% of pixels (first rows and pixels past the row above's span)
need full offsets either way. A handful of pixels per frame is 255 texels off
where a triangle's UVs wrap across a texture edge.

**Making it lossless** means sending the exceptions (a quarter of the reused
pixels) or the fractional parts. With the fractional parts, the 68030 is
doing the affine stepping again, which is the job the span stream took off it
(7.4g).

**68030 cost, estimate, not measured.** The plain loop is four instructions
per pixel (stream read, texel fetch, CLUT read and store, `dbra`). Reuse adds
at least a read of the row buffer, the add and a write back for the next row,
before handling the edge pixels and any exceptions. 7.4i's delta loop, at 7
instructions against 4, cost about 89 ms of raster cycle-exact. Against that,
the DSP would send no offset for up to 64% of pixels (lossy) and would spend
less of 2.8's 116.2 ms waiting on the SSI transmitter. Not built, because
the lossy form changes the image (1-texel errors on ~37% of reused pixels)
and the lossless form gives up most of the saving.

### 7.4k Large triangles back to the 68030: a size limit on the DSP -- built, exact, 0 to -7.6% by scene, not a default (2026-11-22)

**Question.** 7.4g left one choice untried: the share marks every n-th
qualified triangle, spread evenly along the draw list, but only the DSP knows
how big a triangle is. The large-ship runs of 6.6k (the Falcon at 180,124
pixels a frame, the Battlefront TIE at 123,484) suggested streaming a large
triangle is the expensive case: every pixel costs the walker and one SSI unit,
while the 68030's own walker pays its per-triangle and per-row overhead once.
Does sending the large ones back as records help?

**Mechanism** (640x400 images only: `IF HIRES` on the DSP, `ifd TREX_HIRES`
on the host; the 240x224 default pair is unchanged).

- `y:span_size_limit` takes the first of the eight pad words in front of
  `tri_x0` (Y:`$0058`), so no cell moves. It is a `dc`, $7FFFFF in the image,
  and a sweep patches it in the `.lod` with the new `tools/lod_word.py`
  (label from the listing, word from the `_DATA` block), as 2.4f patched
  `probe_units`.
- In BUILD, after `make_triangle_span`, a marked triangle compares
  |`span_cross`|, twice its unclipped screen area in pixels, with the limit.
  Above it, the DSP sends one unit `$FFFE` over SSI and falls through to the
  ordinary record write. No HIRES span header can equal `$FFFE`: its first
  unit is the span length minus one, at most 639.
- `stream_draw_packet` peeks the stream at every marked position. `$FFFE` is
  consumed and the position draws the next record, exactly like an unmarked
  one. Records still arrive in draw order, so painter's order and the record
  count bookkeeping are untouched; the record window's two ends still agree.
- `spanstat.res` gains a ninth longword in HIRES builds: marked triangles
  returned by size, summed.
- Cost: 11 program words (trail image P:`$0951` -> `$095C`, ceiling
  `$09BF`); five instructions per marked triangle when the limit does not
  trigger.

With the limit at $7FFFFF the build behaves as before, at a small cost:
- **T-Rex trail:** 322.0 ms against 321.5 ms for the committed build,
  measured in the same session over the same 160 frames, with the same
  frame-100 hash and the same 6,371,399 pixels.
- **Falcon:** 445.3 ms against 6.6k's 445.0 ms.

**Measured**, 160-frame prefixes, cycle-exact Hatari with Videl contention,
16 MHz, 14 MiB, TOS 4.02, fork `24cd93e7`, one run per point, the same linked
host and DSP image per scene with only `span_stream_share` (host) and
`span_size_limit` (`.lod`) patched. Emulator measurements, not
physical-Falcon timings. "Packet" and "raster" are the 68030's stage timers:
the 68030 draws on arrival inside the packet stage (4.1f), so the raster
stage is only what is left after the last chunk, not the 68030's drawing time.

| Scene | Share | Limit | ms/frame | Packet | Raster | Stream KB | By size |
|---|---:|---:|---:|---:|---:|---:|---:|
| Falcon, 180,124 px | 188 | off | **445.3** | 370.6 | 28.4 | 317.9 | 0 |
| | 256 | off | 543.2 | 485.8 | 12.2 | 430.9 | 0 |
| | 256 | 512 | 510.3 | 123.1 | 337.2 | 84.7 | 178.4 |
| | 256 | 1024 | 465.2 | 190.3 | 227.8 | 145.0 | 106.0 |
| | 256 | 2048 | 445.6 | 285.9 | 113.5 | 229.2 | 50.7 |
| | 256 | 2560 | 446.8 | 316.7 | 84.4 | 257.2 | 38.6 |
| | 256 | 4096 | 459.2 | 377.2 | 36.9 | 318.3 | 19.8 |
| | 224 | 3072 | 445.4 | 301.6 | 97.5 | 244.1 | 26.9 |
| | 188 | 2048 | 477.3 | 209.8 | 218.9 | 168.6 | 37.3 |
| Battlefront TIE, 123,484 px | 188 | off | 528.2 | 428.8 | 55.4 | 283.2 | 0 |
| | 256 | 256 | 523.9 | 288.6 | 190.7 | 143.0 | 147.3 |
| | 256 | 512 | **488.1** | 368.3 | 76.3 | 195.7 | 65.2 |
| | 256 | 1024 | 492.3 | 410.3 | 38.8 | 226.0 | 34.4 |
| | 256 | 2048 | 498.4 | 436.3 | 19.0 | 249.5 | 20.7 |
| | 224 | 512 | 515.1 | 320.3 | 150.6 | 171.4 | 56.8 |
| | 188 | 1024 | 559.2 | 298.2 | 215.7 | 166.2 | 25.2 |
| Battlefront snowspeeder, 38,901 px | 188 | off | 220.1 | 173.1 | 20.9 | 83.5 | 0 |
| | 256 | 512 | **204.4** | 158.7 | 20.8 | 65.5 | 33.5 |
| | 256 | 1024 | 212.3 | 180.3 | 7.6 | 82.8 | 13.7 |
| | 256 | 2048 | 223.8 | 195.9 | 3.4 | 96.7 | 4.6 |
| | 224 | 1024 | 211.4 | 168.1 | 17.6 | 72.7 | 12.1 |
| T-Rex trail, 39,821 px | 188 | off | **322.0** | 219.9 | 60.4 | 93.7 | 0 |
| | 256 | 1024 | 336.8 | 295.2 | 4.2 | 121.9 | 3.6 |
| | 256 | 2048 | 341.2 | 300.4 | 4.1 | 127.3 | 0.2 |
| | 188 | 1024 | 322.9 | 213.8 | 67.4 | 89.2 | 2.7 |
| | 188 | 2048 | 322.0 | 219.4 | 60.9 | 93.3 | 0.1 |
| | 208 | 1024 | 325.7 | 252.9 | 32.4 | 99.3 | 2.9 |

"Stream KB" is the SSI stream per frame, "By size" the marked triangles per
frame the limit returned as records. The limit is twice the area in pixels.

**Gates.** Every point of every scene reproduces its scene's frame-100
`fb.res` (Falcon `d4ebc12c…`, TIE `fa5c3913…`, snowspeeder `fea3d0f1…`,
T-Rex `0dc7213b…`), and the record address equals the consumer's read
position in every streamed frame. The frame-sequence builds were run at the
default and at share 256 with limit 512 for the Falcon, the TIE and the
snowspeeder: each pair writes a byte-identical 160-frame `fbseq.res`
(81,920,000 bytes), and the Falcon's first 120 frames equal 6.6k's reference
capture byte for byte.

**What it says.**

- **It helps where triangles are large and few.** The TIE gains 40.1 ms
  (-7.6%) and the snowspeeder 15.7 ms (-7.1%), both at share 256 with limit
  512.
- **It does nothing for the Falcon.** Every setting near the balance point
  measures 445 to 447 ms, the even share's figure. Its pixels are spread over
  many middle-sized triangles, and moving them between processors only moves
  the bottleneck.
- **It hurts the T-Rex at share 256** (+4.6%), whose triangles are small:
  nearly all of them stream, and the DSP becomes the limit. At share 188 the
  limit barely triggers (0.1 to 2.7 triangles a frame) and the frame stays at
  322.0 ms.
- **At 640x400 the two processors cost about the same per pixel.** Fully
  streamed, the Falcon's DSP side takes about 2.8 us per pixel; with nearly
  every pixel returned to the 68030 (limit 512, raster stage 337.2 ms after
  the DSP finished at 123.1 ms) the 68030 takes about 2.6 us. These are
  divisions of frame time by pixels, an estimate, not a profile; they include
  the clear stage's share of the bus and the Videl's 640x400 fetch. Neither
  side is much cheaper per pixel, so the size criterion can only save the
  per-triangle and per-row overheads, which is what the TIE and snowspeeder
  figures show.
- **The best setting depends on the scene**, and the two knobs interact: a
  limit tuned at share 256 is wrong at share 188 (TIE: 488.1 against
  559.2 ms). No single pair beats the default everywhere, so the shipped
  default stays share 188 with the limit off.

**Not established.** No physical Falcon has run it. The limit uses the
unclipped area, so a triangle mostly off screen counts as large; no run here
clips much. A balance chosen at run time from which processor waited is not
built.

**Per-model setting.** A model directory may carry a hand-written
`stream.mk`, which the exporter never writes, so a re-export keeps it:

```make
MODEL_SPAN_SHARE=256   # -DSPAN_STREAM_SHARE for every host build of the model
MODEL_SPAN_LIMIT=512   # SPAN_SIZE_LIMIT in dspconf.inc, the dc's initial value
```

- Both values are part of the build's identity. The share goes into the
  host's model stamp (`model-<tag>-s256.stamp`) and the limit into the DSP
  image name (`...yl512`), so changing either one rebuilds the image that
  carries it.
- Without the file, nothing changes: the T-Rex trail's `TREXBGND.LOD` is
  byte-identical to the image built before the file existed.
- `trex_dsp.asm` defaults `SPAN_SIZE_LIMIT` to `$7FFFFF` when an older
  `dspconf.inc` lacks it.
- The Battlefront TIE and snowspeeder directories carry share 256 and limit
  512, their optima above. Built that way, with no patching, they measure
  488.3 and 204.5 ms against 488.1 and 204.4 ms for the patched runs (same
  setup, 160 frames). They also give the same frame-100 hashes and
  byte-identical stream totals, 31,311,098 and 10,483,636 bytes.
  `spanstat.res` reports share 256.
- Under the fork's opt-in MC68030 timing (`HATARI_CPU030_TIMING=manual`,
  2.7b; branch binary `build-ucrt64-030t`), the snowspeeder built this way
  measures 242.8 ms/frame (4.12 FPS) against 204.5 ms on the default core.
  Frame 100 is unchanged; the stages are packet 148.7, clear 21.9 and raster
  62.9 ms. The share and limit were tuned on the default core, where the
  68030 is cheaper.

**Re-tuned for the manual 68030 timing (2026-11-22).** The project's test
runs now use the branch binary with `HATARI_CPU030_TIMING=manual`. Under
that model the snowspeeder sweep, 160 frames, cycle-exact with contention,
one linked layout with only the share and limit patched, gives:

| Share | Limit | ms/frame | Packet | Raster | By size per frame |
|---:|---:|---:|---:|---:|---:|
| 188 | off | 270.1 | 149.7 | 86.9 | 0 |
| 224 | 512 | 262.3 | 127.1 | 102.0 | 29.8 |
| 224 | 1024 | 249.4 | 145.5 | 71.6 | 12.1 |
| 256 | 256 | 255.9 | 124.0 | 99.4 | 66.4 |
| 256 | 512 | 242.8 | 148.7 | 62.9 | 33.5 |
| 256 | 768 | 241.2 | | | |
| 256 | 1024 | 240.0 | 176.4 | 32.7 | 13.7 |
| 256 | 1280 | 238.9 | | | |
| 256 | **1536** | **238.8** | | | |
| 256 | 2048 | 241.0 | 193.4 | 16.5 | 4.6 |
| 256 | off | 249.9 | 211.4 | 7.5 | 0 |

- Frame 100 is `fea3d0f1...` at every point.
- The optimum moves from limit 512 to about 1,500. The 68030 is dearer
  under this model, so fewer triangles should go back to it.
- The curve is flat from 768 to 2048 (within 2.4 ms).
- `blender/swbf/snowspeeder/model/stream.mk` now carries share 256 and
  limit 1536. Built that way, unpatched, the snowspeeder measures
  **238.6 ms (4.19 FPS)** with the same frame-100 hash, and 6.9 triangles
  per frame return by size.
- On the default core the old 512 remains that model's optimum (204.4 ms),
  so the setting follows whichever timing model the measurements use.
- Emulator figures only.
- The Battlefront TIE, rebaked after 6.6k's colour fix (same geometry),
  re-swept the same way:

  | Share | Limit | ms/frame | Packet | Raster |
  |---:|---:|---:|---:|---:|
  | 188 | off | 767.0 | 432.7 | 282.6 |
  | 224 | 1024 | 706.3 | 358.6 | 296.3 |
  | 256 | 512 | 649.8 | 366.2 | 232.8 |
  | 256 | 1024 | 613.3 | 403.8 | 159.4 |
  | 256 | 1536 | 604.6 | 421.2 | 133.8 |
  | 256 | **2048** | **601.7** | 431.4 | 120.2 |
  | 256 | 3072 | 603.9 | 449.0 | 105.3 |
  | 256 | off | 644.0 | 573.1 | 21.7 |

  - Frame 100 is `c0a72fe9...` at every point.
  - Its `stream.mk` now carries share 256 and limit 2048. Built that way,
    unpatched, it measures **601.7 ms (1.66 FPS)**. With 6.6k's planar wing
    page (same geometry) it measures 614.9 ms.
  - Hatari binary for every figure above: `hatari.exe` sha256 `19bf994e…`.

  **The planar-wing TIE, re-swept (2026-11-23).** Between the runs above and
  this sweep, the fork branch was committed (`1fd48884`) and `hatari.exe`
  was rebuilt (sha256 `5c5b56fb…`). That build adds a 2-clock wait between
  the two word cycles of a long ST-RAM write, which moves dspmark's long-write
  line from 8.60 to 10.66 (hardware 10.44); the manual timing is also on by
  default there. The same planar build measures 614.9 ms on `19bf994e…` and
  **620.0 ms** on `5c5b56fb…`. The difference is mostly the clear stage
  (39.8 → 44.1 ms), which is all long writes. Three repeat runs on
  `5c5b56fb…` gave 620.0 ms each, so the run is deterministic. All eight
  points below ran on `5c5b56fb…`:

  | Share | Limit | ms/frame | Packet | Raster |
  |---:|---:|---:|---:|---:|
  | 224 | 2048 | 712.1 | 381.9 | 274.6 |
  | 256 | 1024 | 633.0 | 403.8 | 174.6 |
  | 256 | 1536 | 622.9 | 419.5 | 148.8 |
  | 256 | **2048** | **620.0** | 432.2 | 133.5 |
  | 256 | 2560 | 620.3 | 438.9 | 126.9 |
  | 256 | 3072 | 621.3 | 448.6 | 118.2 |
  | 256 | 4096 | 624.7 | 464.3 | 106.2 |
  | 256 | off | 651.4 | 574.4 | 23.4 |

  - Frame 100 is `1012b3c5...` at every point.
  - The optimum stays at share 256 and limit 2048, so `stream.mk` is
    unchanged. 2048 to 3072 lie within 1.3 ms of each other.
  - The built binaries are byte-identical to the 2048 point.
  - The X-wing and the snowspeeder, re-measured on `5c5b56fb…` (a frozen
    copy, so a rebuild during the runs could not change it), same builds as
    above:

    | Model | Setting | `19bf994e…` | `5c5b56fb…` | Neighbours on `5c5b56fb…` |
    | --- | --- | ---: | ---: | --- |
    | X-wing | 256 / 3072 | 324.5 | **327.4** | 2048: 328.6, 4096: 327.4 |
    | Snowspeeder | 256 / 1536 | 238.6 | **240.8** | 1024: 242.0, 2048: 242.8 |

    - Both rise by 0.9%, like the TIE (614.9 → 620.0 ms, +0.8%).
    - The X-wing's clear goes from 33.8 to 37.6 ms.
    - Frame-100 hashes are unchanged (`cb363a36…`, `fea3d0f1…`).
    - Neither optimum moves (the X-wing's 3072 ties with 4096), so both
      `stream.mk` files stay.
  - Emulator figures only.
  - The old default-core setting, limit 512, costs 8% here.

**The Battlefront II X-wing, manual timing (2026-11-23).** The same sweep
on the X-wing (6.6k; 1,600 triangles, about 71,000 pixels per frame), 160
frames, one linked layout built at share 256 and limit 1536, with only the
share and limit patched:

| Share | Limit | ms/frame | Packet | Raster |
|---:|---:|---:|---:|---:|
| 188 | off | 371.4 | 191.3 | 133.7 |
| 224 | 1024 | 353.7 | 176.2 | 131.8 |
| 224 | 1536 | 344.3 | 190.8 | 108.1 |
| 240 | 2048 | 330.0 | | |
| 256 | 512 | 354.9 | 160.2 | 149.5 |
| 256 | 1024 | 332.3 | 205.5 | 83.4 |
| 256 | 1536 | 326.8 | 227.2 | 56.5 |
| 256 | 2048 | 325.7 | 240.9 | 41.4 |
| 256 | **3072** | **324.5** | | |
| 256 | 4096 | 325.2 | | |
| 256 | off | 328.6 | 270.3 | 15.6 |
| 272 | 2048 | 325.6 | | |

- Frame 100 is `cb363a36...` at every point.
- The optimum is share 256 (all marked) with limit 3072. Limits from 1536
  up, and no limit at all, are within 4.1 ms of it.
- Size returns are worth only 1.3% here, against 4.5% for the
  snowspeeder. The X-wing's triangles are smaller relative to its
  pixel count.
- Share 272 behaves like 256, because a share of 256 already marks every
  triangle.
- `blender/swbf2/xwing/model/stream.mk` carries share 256 and limit 3072.
  Built that way, unpatched, it measures **324.5 ms**, the same as the
  patched point, with the same hash.
- **Superseded on the Falcon bus model (2.8f, Hatari `b2d65b04…`).** The
  68030 got dearer per pixel, so size returns stopped paying:
  - the TIE measures 709.2 ms with no limit, against 725.2 ms at 2048;
  - the X-wing measures 369.5 ms with no limit, against 375.2 ms at 3072;
  - the snowspeeder still measures best at 1536, 267.6 ms.

  Both `stream.mk` files now set no limit.
- Emulator figures only.

**Reproduction.** Build the scene (`make MODEL_DIR=<dir>
trex_m68030_hires_backdrop`, plus `_fbseq` for the picture gate), copy
`trex_hires_bg.tos`, its listing, `TREXBGND.LOD` and `TREX/dsp/build/TREXDSP.LST`,
then per point:

```sh
python3 tools/patch_data_flag.py trex_hires_bg.tos trex_hires_bg.lst span_stream_share 256
python3 tools/lod_word.py TREXBGND.LOD TREXDSP.LST span_size_limit 512
python3 tools/measure_frames.py trex_hires_bg.tos TREXBGND.LOD <new dir> \
  --dsp-name TREXBGND.LOD --cpu-core cycle-exact --videl-contention on \
  --memsize 14 --frames 160
```

## 8. When SSI/crossbar streaming is worthwhile

This section originally deferred SSI because the host still performed the
same packet construction either way, so a new transport could not pay for its
framing complexity.  **That precondition has inverted**: since the span-setup
record (sections 4.1b-4.1d) the DSP streams exactly the "compact raster-setup
records into a DMA ring buffer" this section always listed as the worthwhile
case. Earlier paragraphs retain the 475.2 ms LOD epoch for history.  The
decision authority is now the fresh 2,724-triangle full-mesh split in sections
3.5/3.8; internal transport splits remain estimates until physical-Falcon
instrumentation:

### What it would buy

The host-port transfer is programmed I/O: the M68030 services every word.
Animation transactions poll TXDE/RXDF per word, while bulk XBIOS calls and the
Cho Ren Sha pattern deliberately do not; either way, the CPU still executes
the transfer loop. `DSP-XMIT -> DMA-RECORD` through the crossbar can write
result records to ST-RAM autonomously. Combined with cross-frame pipelining,
those records could already be in memory at frame start and the CPU
would no longer service 86 result-chunk transactions. The 112.7 ms stage quoted
in the rest of this paragraph is the LOD epoch's; **section 2.4g supersedes it
and isolates the shares this sentence said had not been isolated**. Of the
current **252.1 ms** stage, about 177 ms is DSP-rate-sensitive, about 13 ms is
host-port wait states and about 69 ms is CPU-side unpack and packet build. The
split was taken at 259.7 ms, before 2.4i's light cache removed 7.6 ms of it;
the shares are quoted unrescaled because the cache changed what the CPU side
fetches, not how the stage divides. **The port share is a correction**: this
passage first read `zero`, on a 2.4g row since retracted and re-measured at
13.4 ms in this stage — the CPU-side residual absorbs the whole difference.

That relocates the case for DMA. It is not a wait-state bill to be avoided: it
is that the frame loop schedules nothing against those ~177 ms, so the CPU holds
still through them while 243.7 ms of rasterizing waits behind. Cross-frame
overlap (7.4c step 7) is where that goes, and DMA is what makes the overlap
possible, since PIO forces the CPU to choose between transferring and
rasterizing. Note also that the direct saving looks small here partly because
2.4a's core charges nothing for executing the transfer loop and models no Videl
contention, so PIO's real cost on a Falcon is invisible to this measurement by
construction — which is a reason the comparison in 7.4 has to be run on
hardware, not a reason to discount DMA. Animation input
(4,933 words/frame average) would still use the host port unless a separate
host-to-DSP DMA design were added.

**Those shares have since been isolated, and they invert this section's
premise (2.4c).** In the corrected-clock full-mesh frame the 260.40 ms packet
stage is ~173 ms exposed DSP compute, ~73 ms host CPU unpack/packet-build and
**14.2 ms of host-port wait states**. Zeroing the host port entirely measures
519.7 ms against 535.7 — transport work of any kind is worth **+0.06 FPS**.
What SSI/DMA is worth here is therefore **not the transfer it removes but the
overlap it enables**: hiding ~173 ms of DSP time behind CPU rasterization is an
order of magnitude larger than the wire. Every paragraph below that sizes this
optimization by multiplying a word count by 2.3 us understates the DSP term and
overstates the wire by roughly 4x; they are retained as the reasoning of their
epoch, with the arithmetic corrected in 8.2a.

### The arithmetic, and its open question

The sound DMA frames 16-bit words; the record's slope fields are genuine
24-bit values and need two DMA units each. Record volume varies with survivor
count: roughly 10k-14k DSP words becomes 40-56 KB of 16-bit-framed output. At
the Falcon's specified 1 MB/s ceiling this is 40-56 ms per frame. It fits
inside the CPU rasterization window if truly asynchronous — that window is
**243.7 ms** on the corrected emulator (2.4g, re-measured for 8.2 on
2026-08-20), not the 333.2 ms of the LOD epoch this paragraph was written
against, so the margin is narrower and the conclusion unchanged.
The open question is the achieved rate and the M68030 slowdown when DMA, Videl
and rasterizer all contend for ST-RAM; handshaking preserves data by stretching
the transfer, not by creating bandwidth.

### 8.1 Row-start DMA: the viable MUL offload

The two hot M68030 `MULS.L` operations left by section 3.7 produce exactly two
values per span row: the Q8.8 U and V at the first sampled pixel. Only their
low 16 bits are observable by the pixel loop, so this is the unusually good
SSI case: **two native 16-bit DMA words per row**, with none of the 24-to-32-bit
expansion that makes a general span record expensive.

At the delta-clear campaign's 9,043 rows per frame the payload is:

```text
9,043 rows * (u16 + v16) = 36,172 bytes/frame
```

That is 36.2 ms at the Falcon's 1 MB/s ceiling. Spread over the current 333.2
ms rasterizer window it requires only 108.6 KB/s; even a 32 MHz bit clock
divided by 24 supplies 166.7 KB/s before stalls. Transfer duration therefore
need not be on the frame's critical path. The intended ownership is
double-buffered:

```text
M68030 frame N : rasterize packets using row buffer A
DSP frame N+1  : finish projection, build survivors and final clipped U/V rows
DMA record     : DSP-XMIT -> buffer B, handshaked
frame boundary : verify frame/count/footer, then swap A and B
```

Each host packet receives a pointer into the completed row buffer while it is
built. Ordering-Table insertion may reorder packets freely because the row
data itself stays packet-local. If the DSP applies Y clipping and the left-edge
X clip before emitting a row, the stream removes not only the two normal
prestep multiplies but also the cold UV catch-up/left-clip multiplies. The
M68030 still owns the texture/CLUT accesses and pixel loop.

**The multiplies have not moved yet, and it is worth being exact about
where they are.**  The row-stream *consumer* is already clean:
`ssi_hatari_rasterize_row` takes the Q8.8 U and V straight from the stream,
derives the framebuffer address with shifts alone (`lsl.l #8` plus two
doublings for the 512-byte stride and the 2-byte pixel) and jumps directly to
the resolved pixel body, so it never enters `span_walk_half` and executes
**zero** `MULS.L` per row.  The *producer* is not: the `TREX_SSI_ROWS` builder
runs the identical prestep pair, plus two more for the left-clip catch-up,
because in every build that exists today the **host** constructs the stream.
The multiplies therefore moved from the walker into the stream builder, on the
same CPU in the same frame -- a relocation, not an offload.  The 68.4-ms bound
below is only recovered once the DSP emits the rows (7.4c steps 6 and 7); the
7.4b transport probe transmits a generated ramp and does not move it either.

There are two integration stages:

1. **Same-frame proof:** emit row starts over SSI while the existing host-port
   chunk pipeline fetches and unpacks the same frame's span records. The UV
   pairs are already present on the DSP in that window. DMA must finish before
   `gpu_submit_ot`, but 36.2 ms nominal fits inside the current 112.7 ms packet
   stage. This validates packing, packet offsets and bit identity without a
   new cross-frame input path.
2. **True cross-frame overlap:** while the M68030 rasterizes N, the DSP builds
   rows for N+1 into the other buffer. Gouraud corner normals displaced the
   resident UV table, so this needs either a DSP-memory rebalance or a looping
   DMA-playback stream feeding the static UVs to DSP receive. Atari specifies
   playback and record as parallel channels, but their combined ST-RAM cost is
   a hardware measurement, not free bandwidth.

The natural extension is a complete span stream. Adding clipped `x0`, `x1`
and the Gouraud row level makes the M68030 row body a sequential record load
plus the pixel loop and removes the whole edge/ceil/clip walk. The corrected
model adds the packet's low-16-bit `du/dx` and `dv/dx` values plus a signed
`y_start` as three header words, so the rounded full-mesh estimate is
approximately 93.0 KB/frame for ABS rows and 117.9 KB with a shade control on
every row, before `ROW_SKIP` overhead. Those are 93.0 and 117.9 ms at the
specified ceiling. They fit on paper, but unlike the U/V-only
stream this is not merely a multiply offload: ST-RAM contention, CPU decode,
DSP production time and cache invalidation still require physical measurement.

That decomposition and the exact packed format now exist.  For the full mesh,
274 recorded frames average **12,439.35 walked rows and 1,018.96 packets**;
the observed maximum is 18,181 rows.  U/V-only is 49,757 bytes/frame, or 49.8
ms at the specified ceiling.  The section 7.4 three-word ABS row plus
nine-word packet headers is approximately 92,977 bytes/frame (93.0 ms) from
the rounded corpus averages, before `ROW_SKIP` overhead; an adversarial shade
change on every row raises
the model to approximately 117,856 bytes (117.9 ms).  `RUN16` may reduce those
figures but the budget credits **zero** compression until real DSP rows have
been captured.

**Every rasterization window quoted in this section belongs to the pre-3.9
epoch and has since shrunk by a third to a half.**  The LOD window is 180.7 ms
rather than 333.2, and the full-mesh one 272.0 ms rather than 544.3.  A stream
sized to "fit inside the window on paper" therefore has to be re-checked
against the current figures before any of these paragraphs is acted on: the
93.0-KB no-RLE full stream is 93.0 ms nominal against a 272.0 ms window, which
still fits, while the transfer duration a design may hide has fallen with it.
The payload figures themselves are unaffected -- they are counts of rows and
packets, and section 3.9 changed neither.

The full span stream was the only thing that attacked the then-measured
**303.9 ms row/span-walk** term; that term is now 112.6 ms (section 3.5), so
what a stream would recover has fallen by a factor of 2.7 while its own
transport cost has not.  It does not move texture access to the DSP: invalid
samples are only 0.16% and the DSP neither owns the 384-KiB texture pages nor
has a useful random texture path.  A texel-index RLE stream would have to feed
texture data or indices at pixel rate and would erase the transport margin.
Run coding here compresses geometric row state only.

### 8.2 Stock full-mesh 3 FPS gate

The target is **333.3 ms/frame on a stock 16-MHz Falcon030**, full 2,724-
triangle mesh and stock DSP.  The only current end-to-end split is Hatari's;
it is a planning ledger, not a stock projection, because the active core
charges much CPU arithmetic zero.

**Re-measured on the corrected-clock emulator, 2026-08-20.**  The two older
columns were taken on stock Hatari, which ran the Falcon DSP at twice its real
rate (2.4g), and they are kept only as the shape of the 3.9 result.  The
current column is the shipping diagnostic build on the corrected emulator,
over the same converged 265-frame prefix, with the section 3.5 profile patches
re-taken on that build:

| Full-mesh component, converged prefix | Before 3.9 (stock clock) | After 3.9 (stock clock) | **Current (corrected clock)** |
|---|---:|---:|---:|
| DSP setup + host readback + packet build | 189.1 ms | 186.3 ms | **252.1 ms** |
| Raster per-packet setup | 95.3 ms | 91.2 ms | **68.5 ms** |
| Raster row/span walk | 303.9 ms | 112.6 ms | **112.7 ms** |
| Raster pixel loops | 145.1 ms | 68.2 ms | **62.5 ms** |
| Set-frame send + clear + OT + rounding | 30.3 ms | 30.5 ms | **30.8 ms** |
| **Total** | **763.7 ms / 1.31 FPS** | **488.8 ms / 2.05 FPS** | **526.6 ms / 1.90 FPS** |

`make measure_split` reproduces this.  The three patch builds measured 526.6,
464.1 and 351.2 ms per frame (normal, `TREX_PROFILE_NO_PIXELS`,
`TREX_PROFILE_NO_ROWS`), each converged to exactly 265 frames, with the normal
build's frame-100 `fb.res` reproducing `d89958b3…3d16`.  The packet stage
reads 252.1, 252.3 and 252.2 across them, which is the cross-check that the
patches touch only the rasterizer.  An independent second set of three runs
agreed on every term to 0.2 ms, which is the precision to attach to these
figures: the timers are 200 Hz ticks over 265 frames, so one tick either way
is 0.02 ms and a few ticks of scheduling jitter is all the spread there is.

**The correction lands entirely in the packet stage, exactly where 2.4g says
it must.**  Against 8.2a's stock-clock measurement of the same code family,
the three rasterizer terms reproduce to 0.7 ms -- 112.7 against 113.4, 68.5
against 68.3, 62.5 against 62.2 -- while the packet stage moves 185.7 to
252.1.  The DSP clock is not a term in the CPU rasterizer and is most of the
term in the stage that waits on the DSP.  **The total is therefore worse than
the 488.8 ms this section used to claim.**  No corrected-clock measurement of
that exact build exists, but the mechanism is not in doubt: 8.2a measured the
*same binary* at 460.0 ms stock and 534.2 ms corrected, so a Falcon-rate DSP
was always going to add something near 74 ms to the 488.8 figure as well.
That number described an emulator, not a Falcon.

**Section 3.9 still moved this gate by more than any transport ever proposed
for it, and it did so on the CPU side of the host port** -- that conclusion
was measured on the rasterizer, which the clock correction does not touch.
What changed is the distance left: **193.3 ms**, not the 155.5 ms this section
recorded against the inflated baseline.  Everything below is re-derived on the
current column.

Removing the entire row walk now leaves **413.9 ms / 2.42 FPS** -- still short,
so the shape of the old conclusion survives: a U/V-only offload, whose
hardware ceiling is only the 68.4-ms multiply bound, cannot close three FPS.
After ideal row removal the design needs a further **80.6 ms** out of a
252.1-ms packet/readback stage and a 68.5-ms packet setup -- **32% of the
packet stage**.  On the stock-clock figures that read 42.9 ms and 23%, so the
combined lever this section recommends is harder than it looked, not easier.

The optimistic architectural envelope -- full row walk and the entire current
packet/readback stage both gone -- is **161.8 ms / 6.18 FPS**, against a
target of 333.3, with **171.5 ms** of margin.  That envelope *improved* on the
corrected clock, and the improvement is an artefact rather than a gain: the
envelope assumes the packet stage away entirely, so charging more to it makes
the envelope look roomier while making the real frame slower.  Read the margin
only as headroom for what the envelope does not model -- CPU packet material
and OT construction cannot be literally zero, a 93.0--117.9-KB DMA stream
still writes and is later read from ST-RAM, and DSP construction has a real
cost.

Two consequences for what to build next:

- **The remaining frame is dominated by the packet/readback stage**, not by
  the row walker the SSI stream was designed around, and not -- as the
  stock-clock column suggested -- by per-packet setup either.  At 252.1 ms it
  is 47.9% of the frame on its own.  Per-packet setup is now **68.5 ms** for
  1,149 packets, or 953 cycles each at 16 MHz, down from the 91.2 ms and
  1,270 cycles this section used to argue from; 3.9b/3.9c already took most of
  what was there.  The 252.1-ms stage is where the next 193.3 ms has to come
  from, and 7bece90 measured its internal split: about 177 ms DSP-rate-
  sensitive, about 83 ms CPU-side unpack and packet build, and **zero** host
  port.
- **Roadmap item 19 got relatively more attractive, not less.**  Occlusion
  culling removes whole survivors, and a survivor now costs proportionally
  more in packet setup and wire transport than in row walking.

Revised verdict:

- **3 FPS full mesh: still not demonstrated.**  193.3 ms is the gap, and
  unlike the 155.5 ms figure it replaces, most of it now sits in a stage whose
  dominant term is the DSP waiting to finish -- which is an argument for
  cross-frame overlap (7.4c step 7), not against transport work.  It is no
  longer true to say the gap is purely a host-side optimization target of the
  size section 3.9 met twice over.
- **The former 1,600-triangle LOD reached 3 FPS, but it is removed.** Its
  319.8 ms / 3.13 FPS result remains a historical data point only, and a
  stock-clock one; the supported build is the full mesh and has no 3-FPS
  emulator result at any clock.
- **U/V-only SSI: insufficient** even under its best arithmetic bound, since
  the row walk it targets is 112.7 ms.
- **Five FPS is deferred.**  No optimization may spend the margin needed to
  close the stock full-mesh 3-FPS chain merely to improve a 200-ms stretch
  target.

None of this is a physical-stock FPS number.  The Hatari ledger omits CPU
arithmetic cost entirely (2.4a), and section 3.9's gain is concentrated in
exactly the term that model charges for, so a Falcon would show a smaller
relative improvement and a different balance between these stages.  The one
thing that does transfer without an emulator is the mechanism: the MC68030's
instruction cache is 256 bytes and direct-mapped on the real chip too.

#### 8.2a The gate re-measured after 3.9b/3.9c, and what is actually left

The full mesh could not be measured headlessly until the former
`trex_m68030_fullm` diagnostic target was added: `trex_full.tos` carried
`-DTREX_RUN`, which zeroed `stats_flush_enabled`, so a bounded run wrote no
`render_stats.res`. After the LOD removal, the standard `make trex_m68030`
target is the equivalent full-mesh diagnostic build, without `TREX_RUN`.

Measured over 265 frames on **stock Hatari**, frame-100 `fb.res` reproducing
the recorded full-mesh checkpoint `d89958b3…3d16`, with the section 3.5
profile patches re-taken on the same build:

| Component, stock clock | ms/frame | share |
|---|---:|---:|
| DSP readback + packet build | **185.7** | 40.4% |
| Raster row/span walk | 113.4 | 24.7% |
| Raster per-packet setup | 68.3 | 14.8% |
| Raster pixel loops | 62.2 | 13.5% |
| set_frame + clear + OT + rounding | 30.4 | 6.6% |
| **Total** | **460.0 ms / 2.17 FPS** | |

The packet stage reads 185.7, 185.7 and 186.0 across the normal and both
profile builds, which is the cross-check that the patches touch only the
rasterizer.

**This whole table is pre-2.4g and is retained as the stock-clock reference
only.**  Section 8.2's current column supersedes it: the same split re-taken
on the corrected emulator, after 2.4i's light cache, is 252.1 / 112.7 / 68.5 /
62.5 / 30.8 for **526.6 ms / 1.90 FPS**.  The four non-packet terms reproduce
this table to 0.7 ms, and the packet stage grows 185.7 to 252.1 -- 2.4i's
light cache removing 7.6 ms of what the clock correction added.  **The
distance to 333.3 ms is 193.3 ms**, not the 126.7 ms this section derived from
the inflated baseline.  The two named levers below total about 66 ms, which
lands near **461 ms / 2.17 FPS**, so this section's conclusion that three FPS
does not follow from any identified optimization holds with a good deal more
room to spare.

**Section 8.2's own next-step suggestion is measured out.** It proposed
applying section 3.9's rule -- shrink the loop below the 256-byte instruction
cache -- to the packet stage.  Listing accounting on the three
per-survivor host loops says there is nothing there to get: the packet builder's
body is **130 bytes**, `gpu_submit_ot`'s is **62**, and 3.9c's resolve sweep is
**118**, all comfortably inside the cache, and the record-unpack loop was
already pinned to 250 bytes by 3.9 step 4.  Whatever that stage is, it is not
loop-body eviction.  7bece90 later split it directly on the corrected build:
of 252.1 ms, about 177 ms is DSP-rate-sensitive, about 13 ms is host-port wait
states and about 69 ms is CPU-side unpack and packet build.  That commit's own
reading of the port share was zero; 2.4g retracts it and re-measures 13.4 ms
in this stage.

**What it is, in the part that can be named:** the wire is about 26,800 words
per frame (1,149 survivor records at eighteen words, plus 5,448 UV words for
all 2,724 triangles, plus chunk headers and acks), or roughly 62 ms at the
2.3 us/word calibration.  **That 62 ms is wrong and the word count is right**
(2.4c): a wait-state sweep on the corrected emulator counts ~25,000 host-port
accesses per frame in this stage -- corroborating the ~26,800 words by an
independent route -- but prices the port's *wait states* at **14.2 ms**, not
62.  The 2.3 us/word figure is an end-to-end stage delta from roadmap item 3,
which removed the DSP's receive-and-store work along with the wire, so it was
never a transport rate.

Two numbers now describe the port and they are not in conflict, because they
price different things.  The wait-state sweep isolates only the charge the
emulator adds per access; 2.4a's core prices the transfer loop's instruction
execution at zero, so that figure excludes it.  The `CMD_PIO_BURST`
calibration measures the wire end to end -- **1.876 us/word readback and
1.188 us/word upload, transport-only, a measured port floor of ~46 ms/frame**.
Read 14.2 ms as what a free host port would give back on this emulator, and
~46 ms as what the transport actually costs including the loop that drives it.
Read this paragraph as the word count it establishes; the timing conclusion
below is re-derived in 2.4c, where the stage is ~173 ms exposed DSP compute,
~73 ms host CPU work and 14.2 ms of wait states.
Of the remainder, one item is pure duplicated work:
**every survivor's span record is handled twice.**  The unpack writes 22
expanded longwords into `dsp_triangle_rx_buffer`, and `build_gpu_shadow_packets`
then reads those 22 and writes them again into the packet through two MOVEM
pairs.  Letting the unpack write straight into the packet's span slots -- with
the source index and shade parked in two of 3.9c's resolve slots, which nothing
reads until the sweep -- removes 44 longword bus accesses per survivor, 50,556
per frame, about **25 ms** at the 8.05 cycles per longword this program
exhibits.  It is not free to build: the projected-vertex fallback and the span
validator both consume the old `rx_buffer` layout, so the copying builder has
to survive for them.  **Built as section 8.2b: the stage moved -24.9 ms,
within 0.1 ms of this paragraph's estimate.**

**Built and measured: -25.20 ms (section 3.11).**  The estimate above is the
closest this document has come to costing a change before making it.  The
caveat held exactly as written -- the copying builder survives for the no-DSP
fallback and the DSP arm got a lean one -- and the packet stage went
260.51 -> 235.31 ms for a 532.6 -> 506.4 ms frame at byte-identical output.
Turning the span validator on to check the change also found it **dead on
unmodified HEAD**, reporting 100% mismatches while comparing nothing; 3.11 has
the detail, and it matters most to item 15, which had planned to use it.

**The honest arithmetic for three FPS on the full mesh.**  That 25 ms and the
occlusion stage of item 19 are the only two levers with a named mechanism.
Occlusion at the DSP-buildable variant culls 10.5% of survivors and 11.24% of
writes (2.3a), which against the split above is roughly 14 ms of packet stage,
7 ms of per-packet setup and 20 ms of row/pixel work -- about **41 ms**, and
less than that at the 4x4 cells item 19 would have to fall back to.  The
last measured prepass configuration sat far below either figure: 2.3f's
deliberately conservative 8x8-cell, 64-class configuration killed tens of
triangles per frame -- about half a percent of writes. The 128-class/8x8-cell
probe is now rejected: its 0.030% equal-frame yield did not improve that
result. The 41 ms remains conditional on a substantially different occlusion
strategy, not a class-count-only change. Both
together are about 66 ms of the 126.7 needed, landing near **395 ms / 2.53
FPS**.  **Three FPS on the full mesh therefore does not follow from any
optimization currently identified**, and the residual ~127 ms has no mechanism
short of moving the record stream off host-port PIO entirely (item 15), which
Hatari cannot validate and which section 7.4 shows is not a small piece of
work. The retired LOD's 3-FPS result is not a supported-performance claim.

**Re-derived on the corrected clock (2.4c).** The gate this section computes is
a stock-clock gate: the real baseline is 535.7 ms / 1.867 FPS, so the distance
to 333.3 ms is **202.4 ms**, not 126.7. The conclusion above survives the
correction and hardens:

- **"Moving the record stream off host-port PIO" is not the residual's
  mechanism.** The whole host port prices at 14.2 ms; deleting it entirely
  measures 519.7 ms / 1.924 FPS. This sentence should be read as naming item 15
  for the *overlap* it enables, not the transfer it removes.
- **The residual has a mechanism after all, and it is DSP time.** ~173 ms of
  the frame is exposed DSP compute. It is the largest single term outside the
  rasterizer, it was invisible while the DSP ran at double rate, and it is
  attackable two ways: making the DSP program faster (item 21's territory,
  every saving now worth 2x its recorded value), or overlapping it with CPU
  rasterization (item 15's cross-frame stage).
- The ~25 ms unpack fix is unchanged in absolute terms -- 2.4c's sweep shows
  the host CPU stages are emulator-invariant -- but it is now ~34% of the
  ~73 ms host CPU term rather than a fraction of a 185.7 ms mystery.
#### 8.2b Direct-to-packet unpack -- implemented, -27.2 ms/frame, byte-identical

**This is the implementation in the tree; 3.11 is an independent one of the
same change, measured separately and in agreement.** See 3.11 for the
reconciliation of the two sets of figures and why the runtime gate below is
the form that survives.

8.2a's duplicated-work item is built (2026-08-29).  The frame path is decided
once per frame at chunk-pipeline start: on a direct frame the record unpack
writes the 22 span/level fields straight into each packet's own slots w4..w25
and parks (source index, OT key, shade) in resolve slots w26..w28 -- dead
until the 3.9c sweep overwrites them, which is after `gpu_submit_ot` has
consumed w2 -- and `build_gpu_packet_heads` then derives only the four head
words per packet.  The copying builder and the `rx_buffer` records survive
unchanged for everyone who needs the old layout: validation frames select
the copy path at frame begin, the projected-vertex fallback clears the frame
flag when it takes over mid-frame, and the OCCL/SSI row/shadow diagnostic
builds assemble `direct_unpack_enabled` as 0 (it is a data flag, so the A/B
stays byte-patchable).  Both unpack bodies carry their own line pin: the
copy body is unchanged at 250 bytes, the direct body assembles to 252, and
both fit the 256-byte instruction cache unconditionally.

Measured, corrected-clock recipe, converged 265-frame prefix:

| Stage | copy path | direct path | Delta |
|---|---:|---:|---:|
| DSP set_frame | 13.2 ms | 13.1 ms | -0.1 ms |
| DSP readback + packet build | 252.1 ms | **227.2 ms** | **-24.9 ms** |
| Clear + OT | 17.3 ms | 17.3 ms | 0.0 ms |
| Software span rasterizer | 243.7 ms | 241.5 ms | -2.2 ms |
| **Total** | **526.7 ms / 1.90 FPS** | **499.5 ms / 2.00 FPS** | **-27.2 ms (-5.2%)** |

The packet stage lands within 0.1 ms of 8.2a's 25 ms model, which was a bus
floor -- and on this emulator, which prices instruction execution at zero,
a bus-access count is exactly what should reproduce.  The 2.2 ms rasterizer
movement is not part of the mechanism (the raster stage reads the same
packet layout); it is the kind of cross-stage drift 2.1 warns about reading
into, and the total stands regardless.  Output gates: frame-100 `fb.res`
reproduces `d89958b3…3d16` byte-identically, cumulative pixels 9,049,666 and
1,149 final packets equal.  Regressions on the surviving copy path: the
`trex_m68030_ssi_rows` build (copy path forced) reproduces the same frame-100
hash and its row stream passes `verify_ssi_rows`; the armed-prepass build
reproduces the hash with zero protocol failures.  The shipped release,
re-timed by 2.4h's two-byte instrumentation patch (`cmp -l` confirms exactly
two bytes): **502.2 ms / 1.99 FPS** over 265 frames, against 2.4i's recorded
525.5 / 1.90.

One pre-existing condition surfaced by the regression pass, not caused by
it: with `span_validate_enabled` patched to 1, `val_stats.res` reports every
record as one mismatch -- 118,049 of 118,049 at the pre-change HEAD, and the
same pattern after -- while the frame-100 checkpoint still reproduces.  The
validator was last gated clean before later record-field changes and is
STALE AS A TOOL; its verdict is currently meaningless in both directions.
Until it is re-aligned with the current 18-word record, the byte-identity
checkpoints are the only span-record gate.

The gate arithmetic moves: 499.5 ms against 333.3 is **166.2 ms**, from
193.3 -- 2.4j's object-lights adoption takes the composed build to
**497.2 ms / 2.01 FPS (163.9 ms)**, and 2.4k's frame-ahead lighting to
**459.6 ms / 2.18 FPS (126.3 ms)**.  The remaining named lever is item 19's
occlusion yield (~41 ms conditional on unbuilt yield work); the rest still
has no mechanism short of item 15.

### Why this must be prototyped on hardware first

- Hardware handshaking prevents FIFO overflow, but the host-port protocol's
  application-level ack/count pairs disappear. A partial or shifted buffer
  can still desync the consumer silently. Sequence counters, declared word
  counts, a footer/checksum, DMA-end verification and double-buffered ownership
  are required — and the span validator is the natural bring-up tool: compare
  stream-delivered records field-for-field against host-port-delivered ones,
  exactly as during the record migration.
- Hatari's crossbar emulation is experimental (section 7 references), so an
  emulator success would not demonstrate hardware viability — this is the
  one optimization where emulator-first development is the wrong order.
  The historical note that a Unix-era DSP project never completed its
  matrix driver still stands as a warning about the software side.
- The host port remains the fallback transport in any case.

The first measurements on a physical Falcon should therefore use the same
fixed, checksummed stream for (a) RXDF-polled host PIO, (b) one-rendezvous blind
host PIO and (c) DSP-XMIT -> handshaked DMA-RECORD, under the active true-colour
mode. Compare total time, CPU-busy time and word integrity. This brackets the
emulator's 2.3 us/word calibration and decides separately whether blind PIO is
the best synchronous fallback and whether SSI streaming buys enough overlap to
carry its framing complexity.

The other originally listed cases — spans to an external FPGA, a second
DSP, external framebuffer hardware — remain speculative and out of scope.

## 9. Next-stage streaming protocol

The tested culling transport uses the existing host port with 32-triangle
result chunks. Compact raster setup records are already implemented and
validated; the next transport revision would move those same records to an
SSI/crossbar DMA ring without changing their semantic format.

### 9.1 DSP-side chunk input

The input side of this protocol already exists: the index list is resident
(CMD_LOAD_TRIANGLES), a chunk command is three words, and projected vertices
never leave the DSP except through GET_VERTICES, which the setup record
below finally retires.

### 9.2 DSP-side span-setup record — implemented and validated

The host-semantic record contains nineteen words. The first seventeen are
listed below; two UV starts follow. Since wire packing, all nineteen travel as
fourteen packed words (see `SPAN_RECORD_WORDS` in the DSP source for the exact
layout), and the host unpack restores this order. `SPAN_REC_*` on the host and
`make_triangle_span`'s store sequence on the DSP are the two ends of the
contract:

> **Two figures in this paragraph are stale (corrected 2026-08-28, see 7.4a).**
> `SPAN_RECORD_WORDS` is **18**, not fourteen, in both `trex_dsp.asm` and
> `trex_m68030.s`; 8.2a's "eighteen words" is the correct count. And the two UV
> starts `uv0pack`/`uv1pack` listed below as w17/w18 **are not transmitted at
> all** -- the DSP source says so explicitly ("the sorted top/middle UV bytes
> are not sent"), and the host rebuilds them from `gpu_texture_meta_buffer`
> through the two slot ids carried in w0. The host-semantic record is still
> nineteen fields; the wire carries eighteen packed words. The field list below
> remains correct as the *semantic* record, which is what it is for.

```text
w0   survivor key (chunk-local index | shade<<8)
w1   average-z / OT key
w2   sy0            sorted top Y
w3   rows_up        upper-half height (0 = flat top)
w4   rows_low       lower-half height (0 = flat bottom)
w5   mid            1 = middle vertex left of the long edge (cross < 0)
w6   xl0            top-vertex X, 12.12
w7   sl_long        long-edge X slope, 12.12
w8   sl_up          upper short-chain slope, 12.12 (0 when rows_up = 0)
w9   sl_low         lower short-chain slope, 12.12 (0 when rows_low = 0)
w10  x1r            middle-vertex X restart, 12.12
w11  du_dx          span U gradient, Q8.8
w12  dv_dx          span V gradient, Q8.8
w13  dul_up         left-chain U step, upper half, Q8.8
w14  dvl_up         left-chain V step, upper half, Q8.8
w15  dul_low        left-chain U step, lower half, Q8.8
w16  dvl_low        left-chain V step, lower half, Q8.8
```

With the middle vertex on the right, w13..w16 all carry the long-chain step,
so the consumer reads the up/low slots uniformly in both configurations. The
initial plain-word protocol made semantic validation easy; section 4.1d
records the later fourteen-word packing.

Validated **clean over two full revolutions**: 852,390 exact field
comparisons, zero mismatches (section 4.1b).  Re-validated after 3.12 repaired
the gate, on the current eighteen-word record with its Gouraud level fields:
**167,176 records at seventeen fields each, 2,841,992 comparisons, zero
mismatches.**  Between those two results the gate was dead and reporting 100%
failure -- see 3.12 before trusting any archived verdict from that span.  The two constraints called out
before implementation — sign extension of zero-extended 24-bit words, and
positioning the 48/24 dividends in the accumulator — both proved real; the
dividend one produced saturated quotients on first contact and is documented
at `span_div`.

Rejected triangles send nothing; generated triangles from a future
near-plane clipper would append records with a reserved source index, which
the survivors-only shape already accommodates.

**The switch-over is complete** (section 4.1c): `rasterize_packet` consumes
the record, the packet lost its screen coordinates, GET_VERTICES retired
from the normal path, and `span_validate_enabled` defaults off as an
on-demand regression tool.  Measured: 493.7 to 456.6 ms at byte-identical
output.

Two fields joined the record for the flip, gated through the validator like
everything else:

```text
w17  uv0pack        sorted top vertex u | v<<8
w18  uv1pack        sorted middle vertex u | v<<8
```

### 9.3 Double buffering

The intended overlap is:

```text
DSP:  prepare chunk N+1  ->  prepare chunk N+2  -> ...
CPU:  rasterize chunk N   ->  rasterize chunk N+1 -> ...
```

Ordering constraints must be handled explicitly — more than ever, because the
far-to-near OT walk is the entire visibility model now. The complete Ordering
Table must exist before the first packet is drawn; a chunk cannot be
rasterized as it arrives.

What overlap CAN do is now implemented (section 4.1d): the DSP prepares
chunk N+1 while the host unpacks chunk N, and the framebuffer clear hides
inside chunk 0's compute.  The rasterization phase itself still starts only
after the last chunk is linked, exactly as this section predicted.  The
cross-frame stage on top (roadmap item 12) moves the NEXT frame's animation
send before the rasterization and defers its FINISH ack to the next slot,
which needed no second buffer at all: the records stay DSP-resident until
fetched, and the host buffers are only live between drain and rasterize.

## 10. Recommended implementation order

1. Add real rasterizer counters for:
   - total triangle calls,
   - zero-area rejects,
   - clipped/out-of-screen rejects,
   - surviving triangles,
   - scanlines,
   - pixel candidates,
   - edge rejects,
   - Z rejects,
   - transparent texels,
   - successful color/depth writes.
2. Extend the now-tested DSP area path with bounding-box, near-plane, and
   optional back-face rejection. **Done** — see section 5, priority 1.
3. Make the static triangle index list resident instead of re-sending it every
   frame. **Done** — see section 4.1. The readback/packet-build stage dropped
   from 128.6 ms to 103.6 ms per frame at byte-identical render output, and the
   change calibrated the host port at about 2.3 us per word.
4. Return the clipped bounding box and send survivors only. **Done** — see
   section 4.1a: -88.3 ms per frame at byte-identical output (rasterizer
   -82.5 ms, transfer -7.0 ms). At this intermediate step the signed area
   still stayed on the host; step 6a later moved it with the full setup.
5. Drop the Z-buffer for PS1-authentic painter's visibility, with the pixel
   loop register pass the removal enables. **Done** — see section 6.2:
   1,415.2 to 1,300.3 ms (-114.9 ms) at a visually identical image (0.31%
   pixel difference, overdraw factor 1.50). Three of the nine setup DIVS.L
   went with the Z interpolation.
6. Convert the rasterizer to PS1-style DDA scanline spans. **Done** — see
   section 3.4: 1,147.3 to 340.4 ms rasterizer, 1,300.3 to 493.7 ms per
   frame (0.77 to 2.03 FPS), coverage verified near-identical with the
   right/bottom-exclusive convention.
6a. Compute the span-setup record on the DSP under host validation.
   **Done** — see section 4.1b: 852,390 exact field comparisons over two
   revolutions, zero mismatches, byte-identical output throughout.  The
   validator caught three real bugs (packet-stride shear, misplaced 48/24
   dividends, the fractional-MPY low-word trap) before turning clean.
6b. Flip the consumer to the record. **Done** — see section 4.1c: 493.7 to
   456.6 ms (rasterizer -70.8 ms, readback +34.1 ms) at byte-identical
   output, gated by the validator before and during the flip.
6c. Pack the wire record and pipeline the chunk protocol. **Done** — see
   section 4.1d: 456.6 to 434.0 ms.  The remaining readback stage is
   mostly DSP span arithmetic that the host no longer waits for in full.
7. The compact setup record superseded the old full-packet plan: the packet
   is the record plus command/material/key/page since section 4.1c.
   **Done.**
8. Host-port chunk double buffering. **Done** — realized as the pipelined
   chunk protocol of section 4.1d.
8a. Extract the original morph system, automatic controls, camera/object
    coordinate and scene state. **Done** — TANM v2 contains 274 verified
    records and 46 exact deduplicated gait poses.
8b. Apply the pose, target products, matrix and projection on the DSP.
    **Done** — acknowledged BEGIN/GAIT/TARGET/FINISH transactions; the
    corrected full path is measured in section 2.
8c. Correct the PS1 TMD little-endian vertex import and Falcon display aspect.
    **Done** — source components are byte-swapped before sign extension;
    projection is 625×933 and validated at frames 0, 146 and 273.

The open roadmap, in recommended order (expected effects from the section
2.2 utilization split; all Hatari figures):

9. Replace the present copy with a Videl page flip. **Done** — see section
   6.5.  The full 30.3 ms was realised and nothing else moved: 820.2 to
   784.9 ms over the 0-263 prefix at a byte-identical image.
10. Offline mesh LOD. **Removed.** The decimation tool, generated mesh and
    sidecars, selection include, build option and alternate binaries were
    removed when the reduced mesh was deprecated. The original 2,724-triangle
    O3D is now the only supported geometry.
11. Reprofile and optimize the span rasterizer. **First pass done** -- see
   section 3.6: span-accumulated counters, word-mask texel addressing with
   scaled indexing, the one-muls prestep and register DDA state removed
   140.5 ms (585.5 to 445.0 ms, 1.35 to 1.66 FPS) at byte-identical output.
   Combined U/V accumulation is rejected as not bit-exact. Section 3.7 finds
   no divide in the normal CPU path and rejects a direct DSP row stream on
   **host-port** wire and scratch cost; section 8.1 reopens the same result as
   a double-buffered SSI/DMA stream whose transfer can overlap CPU work. The
   same-size packet stride multiply is removed locally. **Second pass done** --
   section 3.8's qualified opaque scalar path removes four instructions from
   94.99% of recorded full-mesh samples and measures -28.4 ms raster/-27.8 ms
   frame in a one-byte equal-layout A/B.  The 2x unroll is measured slower and
   rejected.  **Third pass done, and it is the largest result in this
   document** -- section 3.9: the row loop was 552 bytes against a 256-byte
   direct-mapped instruction cache that TOS leaves enabled, and five steps of
   moving cold bodies out of line, hoisting packet invariants and shrinking
   the two per-item loops below 256 bytes measure **517.3 to 319.8 ms
   (1.93 to 3.13 FPS) on the LOD and 763.8 to 488.8 ms (1.31 to 2.05) on the
   full mesh** -- stock-clock totals; see 8.2 for the corrected baseline --
   at byte-identical output throughout.  Registerizing xr is part
   of that series (step 3).  The remaining local candidate is the per-row ceil
   incrementalization; the row walker is no longer the dominant term, so
   section 8.2's SSI conclusion has been re-derived rather than inherited.
   **Fourth pass done** -- section 3.9b measures the per-packet fetch term
   the third pass left dominant (938-988 bytes per packet by listing
   accounting) and removes 70 executed bytes of it: the dead packet-time
   CLUT pointer, fall-through classification for the qualified-opaque class,
   and a per-packet Y-clip sign flag in place of six per-half checks.
   Measured 317.4 to 309.1 ms (3.15 to 3.24 FPS) over the LOD 0-263 and
   461.6 to 445.7 ms (2.17 to 2.24) on the full mesh 0-101, byte-identical
   throughout.  ~860 bytes per packet remain; the cache-resident batch
   resolve pass over the packet buffer is the named next candidate.
   **Fifth pass done** -- the resolve pass itself, section 3.9c: six resolve
   slots per packet, a 120-byte resident sweep before the OT walk, and
   `rasterize_packet` loads its class state with one MOVEM.  Campaign total
   **302.6 ms / 3.30 FPS on the LOD 0-263 and 436.0 ms / 2.29 FPS on the
   full mesh 0-101**, byte-identical throughout.
   **Sixth pass done, and it is a small one -- section 3.10.**  2.4d measured
   the DATA cache for the first time (`--data-cache false`: rasterizer
   244.61 -> 316.53 ms), so it is worth **71.9 ms/frame, 29% of the
   rasterizer**.  3.10 then scanned the one phase item 16 never did -- the word
   CLUT's, pinned by `cnop 0,4096` to stop it moving rather than to place it
   well -- across all eleven points of the 256-byte data-cache period at a
   bit-identical instruction stream and byte-identical output.  Smooth
   single-minimum curve, flat basin over 112--160: **`OPAQUE_CLUT_PHASE = 128`,
   rasterizer 244.34 -> 241.25 ms, frame 535.7 -> 532.6, 1.867 -> 1.878 FPS.**
   **Only 4.2 ms of the 71.9 is phase-addressable** and 94% is the cache simply
   working, because a 512-byte CLUT bank aliases 2:1 in a 256-byte cache no
   matter where it sits.  Alignment, the other classic Falcon data lever, has
   nothing to give here either: the pixel loop's byte texel read, `index*2` word
   CLUT read and word framebuffer write are one aligned bus cycle each.  **Do
   not expect a 3.9-sized result on the data side** -- that loop was 552 bytes
   against a 256-byte cache and could be made to fit; this working set cannot.
   **Seventh pass, on the row walk: one confirmation and one rejection
   (3.13).**  The split is re-taken at 110.88 / 68.45 / 61.32 ms;
   `RASTER_STATE_PHASE = 32` is re-scanned and survives at the new CLUT phase
   (9.7 ms range across the period); and hoisting the three chain-cell RMWs to
   their load sites -- predicted ~17 ms from removing 37,317 accesses per frame
   -- measured **+0.09 ms and was reverted**.  The reason is worth carrying
   forward: at the tuned phase those cells are already cache-RESIDENT across
   the pixel loop, so the second access was a hit, and the row walk is
   therefore **not** chain-cell read traffic.  The untested remainder is the
   four write-throughs per row, the memory-indirect span-entry jump, and
   instruction fetch across a hot path with 22 bytes of headroom.
   **Eighth pass: the incremental U/V prestep, built exact and REJECTED for
   the default (3.14).**  A per-chain recurrence replaces the two per-row
   `MULS.L` with a carry-selected add; 45 fixtures and all 512 frame hashes
   match.  It measures **+15.5 ms cycle-exact and +28.2 ms on the MMU
   ledger**, because those profiles price a register `MULS.L` at 3.97 and
   0.00 clocks against the manual's 44 while charging the 168-byte
   per-chain setup as bus traffic.  It stays opt-in
   (`-DTREX_PRESTEP_INCREMENTAL`, `make trex_m68030_prestep`) as a
   physical-Falcon candidate estimated at about -30 ms there, sign not
   established.  Arithmetic removal cannot be judged on these profiles.
12. Cross-frame pipelining. **Stage 1 done, stage 2 measured and rejected.**
   **Current follow-up: 2.4m reuses visibility from the prelight pass.**
   Cached rejects bypass BUILD's index/vertex fetch and survivors reuse the
   box verdict; the same CPU/DSP schedule now saves another 25.9 ms/frame,
   about 6% more FPS, with 483-frame parity in both occlusion modes. The
   earlier stage-2 polling mechanism below remains rejected.
   Stage 1 sends frame N+1's animation after frame N is fully unpacked and
   defers the FINISH ack to the next slot's `dsp_packets_begin`, so the
   1,376-vertex morph/transform/projection runs inside the rasterization
   window.  No double buffering was needed: the span records stay resident
   on the DSP until fetched, and the host-side record/packet buffers are
   only live between drain and rasterize.  Measured over 0-263 at a
   byte-identical image: animation stage 21.5 to 13.6 ms, frame 362.8 to
   **354.8 ms (2.76 to 2.82 FPS)**.

   Stage 2 — fetching the whole chunk stream from inside the OT walk via a
   non-blocking service hook and a per-chunk slot accumulator — was built,
   validated byte-identical, and measured SLOWER: 278.0 ms against stage
   1's 263.8 ms on the same 102-frame gate prefix.  The section 4.1d chunk
   pipeline already hides the DSP's per-chunk compute behind the host's
   unpack of the previous chunk, cache-warm; the accumulator broke that
   interleave (deferred unpack re-reads 59 KB cold), added hook overhead to
   the rasterizer, and the remaining genuine DSP wait after the LOD is only
   a few milliseconds.  The remaining readback stage is CPU work — unpack,
   packet build and wire PIO — which no scheduling can hide.  Conclusion:
   after stage 1 this roadmap item is exhausted on the host port; only the
   SSI/DMA transport (item 15) could remove the PIO share itself.

   **Both of those sentences are wrong at the corrected clock (2.4c), and the
   stage-2 measurement is still right.**  "The remaining genuine DSP wait is
   only a few milliseconds" and "the remaining readback stage is CPU work" were
   concluded with the DSP at 32 MIPS.  At the real clock the stage is ~173 ms
   exposed DSP compute against ~73 ms host CPU work and 14.2 ms of wire — so
   **most of what stage 2 tried to hide is exactly the kind of thing scheduling
   can hide**, and this item is not exhausted.  What stage 2 measured remains
   valid as a *mechanism* result: its accumulator lost more than it won.

   **The cold-re-read attribution is now measured out (2.4d).**  Disabling the
   68030 data cache entirely -- a stronger perturbation than any cold buffer --
   moves the packet stage by **-1.8 ms** while moving the rasterizer by
   **+71.9 ms** in the same run.  The unpack writes a 2.3 KB chunk and reads it
   back through a 256-byte cache, so every read misses today and a cold DMA
   buffer would miss no more.  Stage 2's 14.2 ms therefore came from the other
   causes this item names -- the service-hook overhead added to the rasterizer,
   and breaking 4.1d's cache-warm chunk interleave -- both scheduling effects,
   and neither inherited by a design whose transfer is done by hardware and
   whose unpack happens in one block at the frame boundary.  2.4d also shows
   the FINISH window absorbs **97.5%** of 117.7 ms of added DSP work, so the
   scheduling capacity this item needs demonstrably exists.  What blocks it is
   not scheduling and not caches: it is that the DSP cannot buffer a frame of
   records (20,682 words against a full 16,384-word X space), which is item
   15's job to fix.

   **Sized in 2.4f.**  The window holds **112.5 ms/frame spare with the prepass
   armed**, ~48 ms of it at 99% absorption, against ~246 ms of total record
   compute.  The capacity is real but bounded: it can hide well under half the
   record work, not all of it, and the 2.76 FPS ceiling above is corrected to
   **2.36**.  2.4f also records the coupling nothing had stated — the window IS
   rasterizer time, so items 11 and 15 compete for the same milliseconds.
13. Per-corner Gouraud lighting. **Done as the span-level variant** — the
   DSP lights all three TMD corner normals (recovered offline, section
   4.4a's split layout for both mesh variants), ships three sorted Q4.8
   level starts and gradients in the 18-word record, and the rasterizer
   selects a CLUT bank per span row from the interpolated left-chain level.
   The pixel loops are untouched, which is why the measured interpolation
   cost is **+8.1 ms per frame** against the 4.4b model's 15-45% for
   per-pixel variants — smooth along Y, flat along each span, visibly
   Gouraud on the head (measured at the 300x224 render target that preceded
   the 240x224 one).  NOT PS1-exact: the source modulates
   interpolated RGB per pixel; that fidelity tier remains costed in 4.4b
   and unbuilt, alongside the 4.4a PS1/GTE fixture question.  The
   remaining epoch costs are protocol (~32 ms readback) and layout phase
   (item 16), not shading arithmetic.
14. Hardware measurement points, before more micro work: run the same fixed,
   checksummed stream through RXDF-polled host PIO, Cho Ren Sha-style
   block-gated blind host PIO and handshaked SSI record DMA in true-colour mode
   (section 7.3a/8). Record elapsed time, CPU-busy time and lost/corrupt words.
   The emulator's 2.3 us/word applies only to its measured path.  The test must
   additionally record rasterizer slowdown with DMA active, DMA completion
   latency, buffer coherency, DSP production time and end-to-end frame time;
   transfer microbenchmarks alone cannot select the 3-FPS path.
   **Sharpened by 2.4c.**  The emulator now prices its own host port at
   **14.2 ms/frame** and counts ~25,000 accesses/frame in the packet stage, so
   the bench's job is no longer "how fast is each transport" -- it is whether a
   physical Falcon's PIO loop costs materially more than the emulator's
   wait-state-only model, which charges the loop's instructions nothing (2.4a).
   Add one measurement to the list: **CPU-busy time with the DSP deliberately
   ahead of the host**, which separates real transfer cost from DSP stall.
15. SSI/crossbar streaming per sections 7.4/8. **Protocol prototype done,
   hardware activation pending.**  Full mesh makes U/V 49.8 KB/frame and the
   complete no-RLE stream 86.9 KB average (111.8 KB shade bound), not the old
   LOD-derived 36.2 KB.  The executable ABS/SET_SHADE/RUN16 coder round-trips,
   2x192-KiB ownership covers every recorded frame, and overflow has a defined
   host-port fallback.  Next is the physical-Falcon owner: exact sound-state
   save/restore, handshaked DSP-XMIT -> DMA-RECORD, and cache coherency without
   an ad-hoc CACR write.  Only then may cross-frame span consumption replace
   the CPU row walker.  U/V-only is explicitly insufficient for three FPS.
   **Re-motivated by 2.4c, and for a different reason than this item was
   written for.**  The transfer it removes is worth 14.2 ms; a free host port
   measures 519.7 ms against 535.7, i.e. **+0.06 FPS**.  The overlap it enables
   is worth up to **~173 ms**, the exposed DSP term.  This item should therefore
   be scoped and judged as a *scheduling* change whose transport is the enabling
   mechanism -- cross-frame DSP/CPU overlap first, wire saving as a rounding
   term -- and not as a transport optimization.  That also raises the bar on
   section 7.4's ownership work: it must buy real overlap, because it can no
   longer be justified by the PIO it deletes.  Note item 12 stage 2 already
   measured one host-port attempt at overlap **slower**, and its stated cause --
   a deferred unpack re-reading 59 KB cold -- applies with more force to an
   82-107 KB DMA buffer the CPU reads cold.
   **Step 2 done for the record scope (7.4a).**  The 16-bit framing of the
   existing 18-word packed record is frozen, implemented and self-testing in
   `tools/ssi_stream_model.py`: 198,912 checks covering lossless round-trip and
   rejection of truncation, one-unit shift, bit flips, stale frame id and
   generation, a dropped record, a torn ping-pong buffer and a stale trailing
   footer.  Average frame 80.8 KiB, **geometric maximum 191.6 KiB -- bounded by
   triangle count, so unlike the row stream it cannot be overflowed by
   geometry**, but with only 448 bytes of margin at 192 KiB, so size the pair at
   2 x 256 KiB.  Remaining before activation, unchanged: the sound-state
   save/restore owner, handshaked DSP-XMIT -> DMA-RECORD, cache coherency
   without an ad-hoc CACR write, and a field-for-field bring-up comparison
   against host-port-delivered records.  **None of those can be validated in
   Hatari.**

   **The bring-up instrument this item names was broken; it is repaired
   (3.12).**  3.11 found `span_validate_enabled` reporting 100% mismatches on
   unmodified HEAD while comparing nothing, because the DSP command supplying
   its reference vertices had been retired for program words.  Command 3 is
   back at a cost of seventeen words, the gate runs clean over 167,176 records,
   and a `val_no_vertices` field now makes the same failure mode announce
   itself instead of masquerading as a DSP fault.  The field-for-field
   comparison this item and 7.4 both plan to use for SSI/DMA bring-up --
   stream-delivered records against host-port-delivered ones, "exactly as
   during the record migration" -- is therefore available again.  Check
   `val_no_vertices` first in any bring-up report: zero records with zero
   mismatches means the gate did not run.

   **The scheduling question is now answered, and it clears this item (2.4d).**
   The FINISH window absorbs 97.5% of 117.7 ms of added DSP work, so overlap
   capacity exists; the cold-buffer penalty that item 12 stage 2 was blamed on
   is bounded at approximately zero; and the reason record work cannot use that
   capacity today is structural rather than economic -- **the DSP cannot hold a
   frame of records** (20,682 words against a 16,384-word X space that is
   already allocated to the top), so they must leave as they are produced,
   during a window in which the host is rasterizing and cannot service a
   transfer.  Draining the DSP autonomously in that window is the one thing
   only DMA can do, and it is the justification to build this on -- worth up to
   ~173 ms, or **362.7 ms / 2.76 FPS** if the exposed term went to zero, against
   the 14.2 ms the transport itself is worth.  Remaining unknown, hardware only:
   DMA/68030 ST-RAM contention, which no Hatari result can bound.

   **The route now runs, and the row-stream figures are corrected (7.4b).**
   The no-RLE row model is approximately 93.0 KB average (117.9 KB shade
   bound) once the packet gradients the CPU pixel loop needs are included --
   not the superseded six-word-header estimate.  Full mesh makes U/V 49.8 KB/frame and the
   corrected no-RLE model approximately 93.0 KB average (117.9 KB shade bound),
   not the superseded six-word-header estimate or old LOD-derived 36.2 KB.
   The executable ABS/SET_SHADE/RUN16 coder now round-trips its fixtures,
   including the packet gradients required by the CPU pixel loop, and the
   compact 18-word DSP-record shadow has the same CRC/framing fixture.  The
   common sound/DMA wrappers, compact pack helper and stopped ownership /
   raw-readback probe are now present, informed by `F030MXDRV`; the Hatari
   probe safely rejected its inherited state at the idle-DMA snapshot gate
   before route validation.  The next physical-Falcon gate is raw Crossbar
   read-back plus handshaked DSP-XMIT -> DMA-RECORD, variable-length pointer
   completion, and cache coherency without an ad-hoc CACR write.  Only then
   may cross-frame span consumption replace the CPU row walker.  U/V-only is
   explicitly insufficient for three FPS.

   **The CPU-side CRC is priced and cleared (7.4e, 2026-11-18).**  A
   same-layout probe without it measures 631.1 -> 619.4 ms on the cycle-exact
   profile: 11.7 ms, 1.9% of the frame, about nine CPU clocks per unit.  The
   live pipeline without any CRC is still 18.2 ms behind PIO there and
   109.2 ms behind on the MMU ledger, and part of the CPU time saved comes
   back as packet-stage waiting, so in the emulator the live frame is bound by
   the DSP-side chunk cycle rather than by CPU service.  Cheapening the
   integrity check is not a lever; the physical result is still the gate.

   **Four record tracks quadruple the emulated route (7.4f, 2026-11-18).**
   `Settracks(3, 3)` moves the 7.4b probe frame in 40 ms instead of 130,
   byte-exact, and takes the live packet pipeline from 631.3 to 596.7 ms
   cycle-exact and from 539.3 to 427.7 ms on the MMU ledger with all 512
   frame hashes intact: level with the host-port pipeline, still behind the
   draw-order default.  The one-track pipeline was wire-bound, as 7.4e
   inferred.  Opt-in (`-DTREX_SSI_TRACKS4`); hardware untested.
16. **Closed to a measured mechanism.**  Three findings, each by scan:
   the Gouraud buffer growth moved the unpinned preshaded CLUT banks and
   cost 80 ms at an unchanged instruction stream — they are pinned now.
   The texture BLOCK phase is exonerated: eleven scan points (4-KiB
   raster, then the full 256-byte cache period of the 68030's bits-4..7
   line select in 32-byte steps) sat flat, and any cnop before the block
   costs a constant ~13 ms by rounding it against cells that move along.
   The live lever is the RASTER STATE CELLS' phase — one RMW per row
   each in the walker: their scan draws a real curve, 275.6 to 262.0 ms
   across the 256-byte period, and phase 224 pinned its minimum in that
   first, RELATIVE scan (528.5 to 515.7 ms, 1.89 to 1.94 FPS, on the full
   prefix).  **`RASTER_STATE_PHASE` is 32, not 224** — the re-measurement
   after the absolute anchoring below moved the minimum, and 32 is what the
   source has carried since commit cb769dc.  The 224 survives here only as
   the history of how the lever was found; do not read it as the setting.
   The candidate relations are now measured out: the packet buffer and
   the OT-node buffer each scanned FLAT across the full 256-byte period
   (261.6-262.3 ms, noise) — the rasterizer's entire layout sensitivity
   demonstrably lives in the raster state cells.  All three scan targets
   are anchored absolutely with a cnop 0,256, so growth in front of them
   can never re-randomize a phase again; the raster curve re-measured
   absolutely puts its minimum at phase 32 (261.8 against a 277.1 peak).
   The ~35 ms between this epoch's flat path and the pre-Gouraud
   rasterizer at equal loop code remains, now with the buffer phases
   eliminated as its cause — the remaining suspects are the grown wire
   record's unpack footprint and instruction-fetch interactions, both
   outside the data-phase mechanism this item closed.  **Reopened by one
   measurement:** deleting an eight-byte XBIOS call from `gpu_open` moved
   the rasterizer 333.2 to 361.3 ms at a byte-identical image (section 2).
   All three scan targets are absolutely anchored and cannot have moved,
   so that 28.1 ms is outside everything this item measured — the
   instruction-fetch suspect is now the one with evidence behind it.
   **Closed a second time, on that suspect, in section 3.9.**  The
   instruction cache is enabled (`CACR = $3111`, TOS sets it), it is 256
   bytes and direct-mapped on bits 4..7, and the row loop spanned 552 of
   them.  Bringing it under the line is worth 197.5 ms per frame on the LOD
   and 275.0 ms on the full mesh.  That is the residual this item chased,
   an order of magnitude larger than the 17 ms it started from, and it
   explains the two loose ends left above: an eight-byte text change moved
   the rasterizer 28.1 ms because it moved which line the row body's tail
   landed on, and the delta clear's 13.5 ms for merely existing was the same
   effect in `span_walk_half`'s neighbourhood.  Data phase was never the
   whole story; code length and code order were the rest of it.
   The new 192-KiB word CLUT is intentionally placed after all of these pinned
   hot regions and independently 4-KiB anchored; it does not reopen the data-
   phase result.  Opaque timing still uses a one-byte equal-layout gate because
   text-fetch/layout sensitivity outside those regions remains real.
   Original item: explain the residual ~17 ms of render-target layout sensitivity in
   section 2.1, or bound it.  The framebuffer/Z-buffer cache-phase
   hypothesis is measured and eliminated (a 128-byte de-phasing pad moved
   0.7 ms); CLUT and texture reads sweeping the data cache are the next
   suspect.
17. Finish the section 4.4 lighting contract. The three source lights, the
    ambient and the two original eye colours are in, and per-corner Gouraud is
    **done as the span-level variant** (item 13): section 4.4a's offline TMD
    extraction recovers all 3,610 corner normals directly, so the O3D's
    one-normal-per-triangle limit no longer bounds the representation — that
    question is closed. What is left is the fidelity tier item 13 flagged
    NOT PS1-exact: interpolated RGB modulated per pixel, not an interpolated
    brightness level selecting a preshaded bank, which section 4.4b costs and
    section 4.4a's PS1/GTE validation fixture still has to certify. Per-face
    preshaded CLUTs remain the fast fallback, not the fidelity target.
18. Decide the playback timebase explicitly. The current inspection mode
    renders every extracted record and therefore slows the 274-frame sequence
    to the achieved render rate. A PS1-time mode should advance from VBL time
    and drop choreography records when rendering cannot keep up; it preserves
    shot duration but, at ~1.2 FPS, would display only a small subset of poses.
19. DSP-side occlusion culling. **Implemented and live for the complete
    2,724-triangle mesh; build-verified and Hatari framebuffer gates passed.**
    Section 2.3f is the current authority. `-DTREX_PREPASS` classifies the full
    resident index list twice into 64 coarse depth classes (32 host OT buckets
    each), scatters at most 1,335 survivors into one order list, and walks only
    the 8x8-pixel cells overlapped by each survivor's clamped box. Two 56-word
    masks hold sealed and current-class pending coverage. Qualified opaque
    triangles stamp only when all four cell corners are inside; BUILD skips the
    resulting 114-word global kill bitmap. Coarsening only delays sealing, so
    it under-approximates the host's strictly-nearer order rather than making
    an unsafe kill.

    Mode 1 runs in the existing FINISH window and stays armed through both the
    274 authored records and the frontend's continuing gait/turn hold. Modes 2
    and 3 remain fixed two-word run-now commands for measurement. The 64-word
    counter bank is on-chip at `Y:$0096-$00D5`; the program ends at `P:$0912`
    (`$0901` before 3.12 restored `command_get_vertices`), leaving
    `$0913-$09BF` free before the resident indices at `Y:$09C0`. The X
    overlay ends exactly at
    `X:$3FFF`, and resident Y data ends at `Y:$3FFE`. No LOD-only relocation or
    alternate hardware map is used.

    The occluder qualification still rides in bit 23 of packed index word A,
    sourced from the same opaque sidecar as `OPAQUE_PACKET_BIT`; all DSP vertex
    extracts mask to eleven bits while normal indices retain twelve. The old
    projected-vertex command and ordered-list streamer remain retired.

    Hatari/TOS 4.02 gates are byte-identical at frame 100 and hold frame 291
    between armed and disarmed controls, with zero protocol failures or
    capacity overruns, while cumulative raster writes fall when armed. Those
    are emulator correctness results. The measured freestanding cost and yield
    are recorded in 2.3f; physical-Falcon window occupancy, end-to-end timing,
    culling yield and FPS remain unmeasured. Sections 2.3a-2.3e retain the
    predecessor designs and measurements explicitly as history, not as the
    current memory or algorithm contract.

    The first yield-raising experiment is measured and rejected: 4x4 cells
    alone bought nothing. The 128-class/8x8-cell probe was then measured and
    rejected: it saved only 0.030% of equal-frame raster writes while moving
    its counter bank out of on-chip RAM (section 2.3i). Raising the yield
    further needs a substantially different occlusion strategy; finer cells
    or classes by themselves are no longer justified by the measurements.

    **Production cost measured at last (2.4d), and it is not milliseconds.**
    Armed against disarmed on the corrected emulator, one byte apart, matched
    to 0.02% of pixels: **505.9 -> 508.9 ms/frame, +3.0 ms.**  The prepass is
    therefore *not* a frame-rate regression in the release, and the earlier
    worry that it might be one at the corrected clock is answered: the FINISH
    window absorbs 114.7 of its 117.7 ms.  Leave it armed.  Confirmed
    independently on the shipping binary in 2.4e: the release costs **+3.72 ms
    of packet stage** against the diagnostic build -- a different binary pair
    reaching the same figure.

    Its real price is the one that does not appear in that table.  It consumes
    **~118 ms of FINISH-window DSP capacity** -- the same resource item 15's
    record overlap needs, which 2.4d sizes at ~173 ms against a ~234 ms window.
    The two cannot both have it.  At the currently measured yield -- 0.02%
    fewer pixels per frame in the equal-frame pair above, consistent with the
    half-a-percent 2.3f recorded -- **the prepass loses that contest by three
    orders of magnitude** and should be disarmed the moment record overlap is
    built.  Until then it costs 3.0 ms and may stay.  This also sharpens what
    a yield-raising experiment has to beat: not 3 ms of frame time, but the
    window capacity it denies to a much larger optimization.

    **The yield question is now answered mechanically (2.3j).**  Six per-run
    counters in the status tail, read by the new PREPASS mode 4, measured the
    stamp sealing 61 of 5,130 visited cells per frame (1.2%), queries exiting
    at their first cell, and 1.1 kills per frame: the single-triangle
    full-cell stamp cannot compose coverage across the mesh's shared edges,
    which is why 2.3i's finer cells and finer classes both measured zero.
    Raising the yield requires pixel-exact coverage union or authored proxy
    occluders; every refinement of the current stamp is disqualified.  The
    same counters caught a latent sweep defect -- the class-change compare
    read B2's sign extension of entry bit 23, so the 676 triangles with
    indices >= 2,048 merged pending coverage mid-class, an ordering-soundness
    hole and ~9 ms/frame of waste -- fixed one word (`move b1,b`), all gates
    byte-identical, dirty merges 245.6 -> 7.5 per frame.
20. Delta clearing instead of the full-window clear. **Built, measured,
    REJECTED — see section 2.5.** It saves 8.0 ms in the clear and costs
    14.4 ms in bookkeeping, a net +6.1 ms, plus 13.5 ms of layout cost merely
    for the code being present. The clear stage turns out to sit at the
    memory-bus floor (8.7 cycles per longword against a ~8-cycle hardware
    minimum), so area is the only lever and no cheap enough way to find the
    area exists on this machine. The analysis that motivated it follows,
    because the area figures are sound and it was the cost of *finding* the
    area that killed it — over the 0-263 prefix, per frame:

    | Scheme | bytes/frame | share |
    |---|---:|---:|
    | Full clear (today) | 107,520 | 100% |
    | Per-row min/max span | 35,508 | 33.0% |
    | Exact runs (Cho Ren Sha's RLE) | 34,981 | 32.5% |

    **Exact run-length coding buys 0.5 percentage points over one min/max pair
    per row**, because 243.8 runs spread over 203.7 used rows is 1.2 runs per
    row: this model is a single connected silhouette per scanline, not a field
    of scattered sprites. Cho Ren Sha 68k's RLE machinery (`create_rle_data`
    plus the computed-jump restore loop in its `graphics.s`) solves a problem
    this renderer does not have. Two bytes of min/max per row, tracked in the
    span loop where `xl`/`xr` are already known, capture essentially all of it.
    Expected saving about 9.8 ms per frame, roughly 2% — worthwhile and cheap,
    but well behind roadmap item 11 in size.
    Two constraints: the target is double-buffered, so the span table has to be
    double-buffered with it and the clear must undo what was drawn **two**
    frames ago (Cho Ren Sha's `swap_sprite_infos` exists for exactly this); and
    a missed pixel leaves a ghost from two frames back, which is a silent
    visual defect, so `fb.res` byte identity is the mandatory gate.
21. Harvest the DSP instruction-stream reserve. **Complete -- all nine
    sites implemented**; see section 2.3h.  The seven size sites freed
    179 words, and sites 2 and 3 (O(1) kill-bit addressing, the pass-2
    classify cache) spent 40 of them back to take the freestanding
    prepass from 76.76 to a measured **60.28 ms/frame**, which the size
    sites then carried to **57.18** (re-measured, section 2.4b) -- a
    quarter of the stage -- leaving **190 words free** to the `$09BF` ceiling
    (**173** since 3.12 spent seventeen restoring `command_get_vertices`, and
    **144** since 2.4i's normal-light cache took twenty-nine more)
    against 51 when the audit began, at byte-identical output
    throughout.  The
    prepass cost is hidden by the FINISH window today, and every
    rasterizer improvement narrows that window, so the return is program
    words and margin for item 19's yield work, not frame rate: the BUILD
    path's wall-clock ceiling is the few-milliseconds genuine DSP wait
    item 12's stage 2 bounded.  Gates as always: DOSBox assembly clean, P
    extent at or below `$09BF`, byte-identical frame-100 `fb.res` against
    the recorded checkpoint.
22. Cache repeated per-corner normal lighting. **Done and measured** -- see
    section 2.4i. A 128-entry direct-mapped frame-local cache keeps the two
    clamped direct-light channel sums before per-triangle depth cueing. Exact
    full-index tags make collisions harmless; invalidation follows the
    prepass/order lifetime boundary, and X:R carries each miss result into
    memory beside its depth operand transfer. Corrected-clock Hatari measures
    the mixed packet stage 259.8 to 252.1 ms and the frame 534.2 to 526.6 ms
    over the fixed 265-frame prefix, with byte-identical diagnostic output.
    Together with the now-default release prepass disarm, `TREX.TOS` measures
    525.5 ms / 1.90 FPS versus the recorded 536.5 / 1.86.

    **Reopened by 2.4c: "not frame rate" was a double-clock artefact.**  The
    "few-milliseconds genuine DSP wait" this item leans on was measured with
    the DSP running at 32 MIPS.  At the real clock the exposed DSP term is
    **~173 ms per frame, 32% of the whole frame** and the largest single item
    outside the rasterizer.  DSP instruction-stream work is therefore a
    frame-rate lever after all, and every millisecond the nine sites bought is
    worth **2x** its recorded value.  Two consequences: the 190 free P words
    are now contested between item 19's yield work and new DSP-side speed work,
    and any further harvest must be measured on the corrected emulator from the
    start.  Note the 2.4c baseline binary carries **no prepass** -- the release
    adds one costing 117.70 ms/frame freestanding (2.4b) into a FINISH window
    that is already DSP-bound, so whether it still hides is an open
    measurement, and `arm0/`/`arm1/` can answer it without new code.
23. Frame-ahead lighting over two-word packed normals. **Done and measured**
    -- see section 2.4k.  Item 22's reopening named the exposed DSP term as a
    frame-rate lever and 2.4j left lighting as its only attributed phase;
    2.4f had measured the disarmed FINISH window at 221 ms of spare DSP time.
    The corner-normal table is packed from three 24-bit words per normal to
    two (the components are 14-bit integers; the old +1.0 clamp comes back
    for free through a limited accumulator move), the 3,610 X words that
    frees hold one lighting word per triangle by global index, and
    `prelight_run` lights every area/box survivor at the end of FINISH and
    SET_FRAME with the routines BUILD calls, in BUILD's order.  BUILD reads
    the word instead of calling `make_triangle_shade`.  Corrected-clock
    Hatari, 265-frame prefix: **498.2 -> 459.6 ms/frame, 2.01 -> 2.18 FPS**,
    -39.4 ms of it in the packet stage, frame-100 checkpoint and all 483
    hashed choreography-plus-hold frames byte-identical.  Cost: 66 program
    words, which displaced the window probe and the prepass counters from the
    default build (each re-assembles beside `OBJLIGHTS=0`), and ~50-60 ms of
    the window's spare capacity, which item 15 would otherwise have.  The
    three-FPS gap is 126.3 ms.  What remains exposed on the DSP -- ~128 ms of
    projection lookups, classify, span setup, `span_div` and record packing --
    now has a per-phase timer (item 24), and the record stream still cannot
    follow the lighting into the window for 2.4d's reason: there is no room
    for a frame of records, 885 spare X words included.
24. Per-phase timer on BUILD's exposed body. **Done and measured -- see
    section 2.4l.**  Items 22 and 23 both closed on the same gap: the exposed
    DSP term was a frame-rate lever with no attribution inside it.  A
    seven-bit `phase_mask` in the per-triangle body, tested by seven `JCLR`s
    that jump to `triangle_advance` when their bit is clear, lets the host
    sweep the whole mesh at any prefix of the phases; omitting
    `GET_TRIANGLES` makes every level move the same 5,706 words, so the
    all-clear level is the transport and consecutive levels subtract into one
    phase each, and running all eight levels inside one frame makes the
    subtraction paired rather than a comparison of runs.  Corrected-clock
    Hatari, 265-frame prefix, of **130.4 ms** of DSP compute over the mesh:
    **span setup 70.1 ms**, backface classify 22.3, the loop and index unpack
    13.3, record pack 11.2, bounding box 6.3, `zkey` 5.1, prelight fetch 2.1;
    a repeat run reproduces every delta within 0.4 ms.  An arm-2 control --
    the same host binary, one byte patched, one full sweep with no mode word,
    so it runs against an image built *without* the ladder -- prices the
    seven guards at **~2 ms/frame, 1.2-1.5%**, putting the guard-free compute
    at 128.1 ms.  Cost: 21 program words, the only
    instrument that fits beside the shipping configuration (`P:$09BB`, 4
    free), frame-100 checkpoint byte-identical in both arms.
    **`make_triangle_span` is now the largest measured item left inside
    BUILD** and is where the next DSP-side lever has to look; nothing in this
    item changes the shipping image, which assembles without it.

25. DSP-ordered emission with fetch-ahead drawing. **Ceiling measured, not
    built -- see section 4.1e.**  A host-only probe that draws packets in
    arrival order, at an identical pixel and packet workload, measures
    **599.7 -> 553.4 ms cycle-exact and 425.7 -> 373.5 ms on the MMU ledger
    (+8.4% / +14.0% FPS)** when it fetches ahead and draws while the DSP
    computes, and **+66 / +61 ms** when it draws each chunk before fetching
    the next, because that exposes the frame-ahead DSP work.  Realizing it
    needs an exact far-to-near sort on the DSP that reproduces the host's
    within-bucket order, the sorted list on the host before the UV sends,
    and the 512-frame hash gate.  It needs neither SSI/DMA nor a frame of
    latency, and it competes with item 15 for the same wait.
    **Built and measured -- see section 4.1f.**  The DSP sends one depth key
    per survivor, the host sorts them with its own Ordering-Table rule and
    lists the survivors in every BUILD chunk, and the rasterizer draws
    records as they arrive.  All 512 frame hashes match.  **599.7 -> 541.5 ms
    cycle-exact (+10.8% FPS) and 425.7 -> 364.2 ms on the MMU ledger
    (+16.9% FPS).**  **The default since section 4.1g**: 540.9 ms / 1.85 FPS
    cycle-exact and 363.1 ms / 2.75 FPS on the MMU ledger for the diagnostic
    build, with the previous pipeline kept as `TREX_LEGACY_OT`.  A
    physical-Falcon timing is open.

26. DSP span-and-offset stream. **Consumer ceiling measured, nothing built --
    see section 3.16.**  A probe that lets the production walker record, per
    span, the first pixel, the length, the shade bank and one texel offset per
    pixel, and then draws from that stream with a four-instruction pixel loop,
    measures the raster stage at **409.7 -> 110.0 ms cycle-exact and
    246.2 -> 82.8 ms on the MMU ledger**, picture identical over 512 frames.
    The stream is 80-130 KB per frame.  Producing it on the DSP and getting it
    to the 68030 -- SSI/DMA into ST-RAM, or block-gated reads straight from the
    host port (7.3a) -- is unpriced and is the whole question.
    **Built and measured -- see section 7.4g.**  The DSP walks the rows and
    pixels of marked triangles and sends spans and texel offsets over SSI
    into one DMA record window per frame; the 68030 draws them with the
    probe's loop.  The DSP's stream is byte-identical to the one the
    68030's own walker records, and all 512 frame hashes match.  With 160
    of every 256 qualified triangles streamed the cycle-exact frame is
    **557.8 -> 365.2 ms (1.79 -> 2.74 FPS)**; with all of them it is 389.7 ms and waits
    on the DSP.  **The default since section 7.4h** (365.3 / 366.8 ms
    diagnostic / release cycle-exact), emulator only: four
    record tracks at 32 MHz, the record address at acknowledgement time
    and cache coherency of a window still being filled are untested on a
    Falcon.

27. Take up the DSP's waiting. **Measured -- see section 2.8; the chunk
    hand-over is built -- see section 2.8a:** the host assembles the next
    list ahead and services the DSP during the clear, and with the share
    re-swept the diagnostic build measures **365.3 -> 348.5 ms cycle-exact
    (+4.8% FPS)** and 351.8 -> 339.2 ms on the MMU ledger, the 640x400 build
    **617.3 -> 590.5 ms cycle-exact (+4.5% FPS)** and 561.0 -> 562.4 ms on
    the ledger, pictures identical.  The transmitter wait and the rest of
    the hand-over are open.  What 2.8 measured before it:  An emulator-side PC-range profile (`HATARI_DSP_PCPROF`,
    `tools/dsp_pcprof.py`) books the DSP's clocks of the default and the
    640x400 frame: **81.3 of 366.3 ms and 221.5 of 619.0 ms are polling
    loops**, not arithmetic.  Three levers, in order of cost: the chunk
    hand-over (35.7 / 51.4 ms of DSP idle while the host notices the
    acknowledgement, fetches and assembles the next list), the 640x400 share
    and frame start (38.4 ms idle before the order keys), and the SSI
    transmitter wait (28.6 / 116.2 ms).  Those are bounds on DSP time, not
    frame predictions: the 68030's own waiting is unmeasured.

## 11. References

- [Atari Falcon 030 Developer Documentation, October 1992](https://bus-error.nokturnal.pl/dl5)
- [MiKRO, "68030 and ST-RAM"](https://mikro.naprvyraz.sk/docs/mikro/030_stram.html) — the 16-bit ST-RAM bus, the absence of burst mode on the Falcon, longword/misalignment bus-cycle costs, write-through data caching and the precharge penalty. Section 3.10 uses it to bound which data-cache levers can exist at all, and it closes 2.4a's open question about whether a real Falcon bursts.
- [Atari Compendium, Falcon sound system, DSP, and connection matrix](https://frummel.org/~weedz/atari/docs/The_Atari_Compendium.pdf)
- [Atari Falcon030 Owner's Manual](https://www.atariworld.org/files/docs/Atari_Falcon030_Manual_en.pdf)
- [Falcon hardware register listing](https://temlib.org/AtariForumWiki/index.php/Atari_ST/STe/MSTe/TT/F030_Hardware_Register_Listing)
- [Hatari Falcon I/O register table](https://hatari.frama.io/hatari/doxygen/io_mem_tab_falcon_8c_source.html)
- [Hatari user manual: experimental Falcon crossbar emulation](https://hatari.frama.io/doc/manual.html)
- [Motorola DSP56000/DSP56001 User Manual, SSI chapter](https://www.nxp.com/docs/en/user-guide/DSP56001UM11.pdf)
- [Motorola MC68030 User's Manual, instruction timing](https://www.nxp.com/docs/en/reference-manual/MC68030UM-P2.pdf)
- [DSP56K host-port and historical crossbar software notes](https://www.nocrew.org/sites/dsp56k.nocrew.org/)
- [Cho Ren Sha 68k Falcon release archive](https://www.atarimania.com/game-atari-st-cho-ren-sha-68k-falcon030_30783.html)

### Battlefront 2015 glacier walk in Three.js and on Falcon

Afterglow uses the Battlefront LOD5 walker, 620 vertices, 1,024 triangles, 405 normals and one 256-square texture page. The standard exporter reports 5,366/14,647 X words and 3,880/13,888 Y words. The 107 full-body poses occupy 398,040 bytes in host memory. The source clip has 101 uneven keys, 135 channels and a 113-joint hierarchy. The shot tracks its 8.5-metre advance against a graded version of the existing glacier matte.

Cycle-exact Hatari with Videl contention and 14 MiB rendered 109 diagnostic frames. Frames 108 and 109 matched frames 1 and 2 byte-for-byte. The Three.js player consumes the exported Falcon data. WebGL uses depth testing, perspective-correct UVs and an approximately 8 Hz preview clock. The capture establishes picture and loop behaviour. See the [build recipe](three-patrol/README.md).

### Single-walker AT-AT launch in Hatari

The `atat_hatari` target boots the existing 256×224 Battlefront LOD4
single-walker release pair with a cycle-exact 16 MHz Falcon, DSP emulation,
Videl contention, 14 MiB ST-RAM and TOS 4.02. The package directory is
mounted as GEMDOS C: so the host can load its matching `TREXBGLO.LOD`.
The release pair rendered in Hatari 2.6.1-devel (`2c8e28c5`) on RGB.
See the [launch instructions](README.md#single-walker-at-at-demo-in-hatari).
For a fresh package, use the LOD4 recipe above and copy
`trex_lores_bg_run.tos` as `PATROLLO.TOS` alongside `TREXBGLO.LOD`.
