# F030TREX

An Atari Falcon030 port (16 MHz, DSP56001) of the T-Rex renderer from PS1
Demo One (SCES-00048): the DSP56001 does the geometry, the light and the spans,
the M68030 draws them.

**`make trex_release` builds the original demo itself:** its camera, motion, light,
fog, controls, pacing and music at 256x240. In cycle-exact Hatari (`bb1c5b80`)
it draws 10.3 pictures a second with music and 10.7 without; no Falcon has run
it yet.
[How it works and how it was checked](OPTIMIZATION.md#15-the-ps1-demo-itself-the-release-since-2026-12-23).

![Original above, Falcon below](docs/previews/trex-ps1-vs-falcon.png)

| Key | What it does | Original button |
|---|---|---|
| Arrows | Move the T-Rex | D-pad |
| A, D | Turn it | Square, circle |
| W, S | Tilt it: snout up, snout down | Triangle, cross |
| 1 | Open the mouth | L2 |
| 3 | Bare the teeth | R2 |
| Q, E | Turn the head to the viewer, away | L1, R1 |
| R, F | Zoom in, out: nearer or farther, without turning or tilting it | none of its own (the original moves with L1 + cross, R1 + triangle) |
| Esc | Quit | Select |
| Space | Show every step instead of keeping time | |
| M | Music off and on | |

A start page comes first: what the demo shows, its figures and its keys. Every
demo built from this source has one (the T-Rex, the manta, the films, Ridge
Racer, the single AT-AT walker and the release up to v1.3; measuring builds do
not). A key starts the demo, Esc leaves; after 20 seconds it starts by itself.

The opening, about 10 seconds, runs by itself; only Esc, Space and M work during
it. After that the T-Rex follows the keys for as long as they are held. Without
input the demo ends after 100 seconds, like the original.

## Download

Prebuilt release archives are on the
[releases page](https://github.com/AnimaInCorpore/F030TREX/releases):
`TREX.ZIP` contains `TREX.TOS`, `TREX.LOD` and the 40-column `README.TXT`,
ready to unpack and run on a stock Falcon030 or under Hatari.  The current
release is
[v1.3](https://github.com/AnimaInCorpore/F030TREX/releases/tag/v1.3) --
the draw-order pipeline with the DSP span-and-offset stream over SSI/DMA
(OPTIMIZATION.md 7.4h). On the same corrected Hatari it measures
353.1 ms / 2.83 FPS on the MMU ledger against v1.2's 510.3 ms / 1.96 FPS, and
366.8 ms / 2.73 FPS cycle-exact with Videl contention against v1.2's
681.8 ms / 1.47 FPS. It locks the Falcon
sound system while it runs; no physical Falcon has run it yet.

## Building

Requirements: `node`, a C compiler/`make` for vasm and vlink
(built from the bundled tarballs), and optionally DOSBox to rebuild the DSP
program.

`TREX/dsp/trex_dsp.lod` is checked in prebuilt; `make trex_release` needs no
DOSBox for it. Rebuilding the DSP program after a change to `trex_dsp.asm`
does:

```sh
make DOSBOX=/Applications/dosbox.app/Contents/MacOS/DOSBox trex_dsp
```

The release is built with:

```sh
make trex_release
```

This produces `TREX/m68030/TREX.TOS` with everything inside, and `TREX.SND`,
the music, to put beside it. Without that file the demo is silent. It needs
4 MB of ST-RAM and an RGB or VGA monitor. After a change to
`TREX/ps1/ps1_dsp.asm` run `make DOSBOX=/path/to/dosbox trex_ps1_dsp`.
`make trex_ps1_bench` builds the measuring version.

**The same demo with all of the original's 640 columns:** `make trex_release_hires`
builds `TREXHI.TOS` (640x240, about 6.7 pictures a second in cycle-exact Hatari, 5.8 with music, for an
RGB monitor or a TV; 14 MB recommended, a 4 MB machine must have nothing else
resident) and `TREXTOUR.TOS`, where the show goes on as a camera tour around the
animal, two minutes in all. `TREX.SND` belongs beside them, too.
[How it differs](OPTIMIZATION.md#15a-the-ps1-demo-with-all-its-640-columns-2026-12-24).

`make trex_hires_window` builds `TREXHIW.TOS`, a test program for a real Falcon: the
display shows only what the model reaches, which gives 5.63 instead of 4.92 pictures a second in
Hatari's real-time tour. V switches between rows and columns, rows only and the whole page.
Not tried on a Falcon yet ([section 1.7](OPTIMIZATION.md#17-which-processor-sets-the-pace-and-what-an-optimization-can-bring-2026-12-29)).

**A textured spaceship of 754 faces.** `make spaceship` builds `TREX/torus/build/SHIP.TOS` for a 4 MB Falcon.
`make spaceship_run` starts it and `make spaceship_test` checks it. The orange interceptor flies a loop of 30 seconds: its nose
follows the path and it banks as its turns need. The camera flies along, always as near as the ship still fits on the page, and sees it from all sides, with a roll on the way.
Large panels have textures of 16x16 texels: bolts, vents, soot, reflections in the canopy.
Behind it is a teal, rose and blue nebula, painted at 640 columns for both versions.
R and F zoom, Space pauses the flight and Esc exits. A smaller ship (F) is faster.
In cycle-exact Hatari `6754f703`, the flight averaged 19.2 pictures/s on RGB and 19.0 on VGA, 48 zoomed out as far as it goes.
The 128-frame spin, at the torus's distance, averaged 26.1 and 26.0.
`make spaceship_hires` (`_run`, `_test`) builds `SHIPHI.TOS`, the same flight with 640x240 pixels, for RGB or TV: 9.5 pictures/s
in the flight and 17.0 in the spin, 4 MB as well.
No physical Falcon measurements yet ([section 3.23b](OPTIMIZATION.md#323b-projection-on-chip-and-a-textured-interceptor-2026-12-31),
[3.23c for 640 columns](OPTIMIZATION.md#323c-the-interceptor-at-640-x-240-2026-12-31)).

**The same flight with the X-wing of the chase.** `make xwing` (`_run`, `_test`) builds `XWING.TOS`, `make xwing_hires` (`_run`, `_test`)
`XWINGHI.TOS` with 640x240 pixels: 660 faces, the chase's textures and glowing engines, same nebula and keys, 4 MB. In the same Hatari
22.9 pictures/s in the flight on RGB, 22.0 on VGA and 10.5 at 640 columns. The model comes from a locally installed game, as for the chase
([how to make it](docs/asset-conversion.md#models-of-the-films)), so neither it nor the programs are in this repository
([section 3.23e](OPTIMIZATION.md#323e-the-chases-x-wing-on-the-interceptors-flight-2026-12-31)).

**The X-wing in an asteroid field.** `make asteroids` builds `TREX/torus/build/ASTEROID.TOS`, `make asteroids_run` starts it, `make asteroids_test` checks it.
One endless take before the chase's sky with its ringed planet, 82 seconds a round without a cut: the ship of 578 faces heads through a crowded field, dodges 25 great asteroids with long curves, hops, dives and narrow gates, and just clears a smaller rock nearly every second. Some 20 rocks are in the picture, 24 mixtures of four forms, shaped by the DSP, turning on axes of their own. 256x240, RGB or VGA, 4 MB.
Space stops the film, the right arrow goes ten seconds on, Esc exits. In cycle-exact Hatari `6754f703` 22.8 pictures/s on RGB, 22.7 on VGA, and never fewer than 16 in a second. Not tried on a Falcon yet.
It needs the same local model as `make xwing`. With a local picture, `blender/intro/falcon030.png`, it begins with that, faded in and out (how to make one: `tools/intro_picture.py`)
([section 3.23f](OPTIMIZATION.md#323f-an-x-wing-in-an-asteroid-field-many-objects-a-camera-that-moves-and-pans-2026-12-31)).
`make asteroids_hires` (`_run`, `_test`) builds `ASTERHI.TOS`, the same film with 640x240 pixels, for RGB or TV: 15.5 pictures/s, between 10 and 25 by passage.
4 MB are enough if little else is resident
([section 3.23g](OPTIMIZATION.md#323g-the-asteroid-field-at-640-x-240-2026-12-31)).

**A torus drawn by code the DSP writes.** `make torus` builds `TREX/torus/build/TORUS.TOS` (any Falcon with 4 MB, RGB or VGA): 720 faces of
rock and flowing lava before stars and a nebula. The 16-colour textures lie in the DSP, which sends the 68030 the instructions that draw each picture, about 15.5 a second on RGB and 14.0 on VGA in cycle-exact Hatari `6754f703`.
`make TORUS_STREAM=pairs torus` sends shorter commands and pairs of colour indices to drawing loops on the 68030.
The same 720 faces reach 18.1 pictures/s on RGB and 15.6 on VGA in that emulator.
`make TORUS_STREAM=pairs TORUS_FACES="24 12" torus` reaches 20.3 on RGB with a coarser mesh.
`make torus_run` starts it there, `TORUS_FACES="24 12"` sets another number of faces along the ring and around the tube,
`TORUS_TEXTURE=blocks` the first textures. R and F zoom, Space stops the torus, Esc leaves. Not tried on a Falcon yet
([section 3.23](OPTIMIZATION.md#323-the-torus-demo-322-as-a-program-2026-12-31)).

**Films on the same renderer.** `make DOSBOX=/path/to/dosbox FILM=chase film` builds a
TIE fighter hunting an X-wing through an asteroid field. It is computed while it
runs, endless and never the same twice, sometimes from the pilots' seats (256 columns, about
16 pictures a second in cycle-exact Hatari). `FILM=hoth` is two AT-ATs in a snowstorm (256 columns, 12.5 a
second), `FILM=hoth_hires` one of them at 640x312 and `FILM=destroyer` a Star
Destroyer before the Death Star at 640x256 (both 8.3 a second). `FILM=chase_hires` is
the chase at 640x256 and 9.5 pictures a second; it needs 14 MB. `make FILM=chase
film_run` plays the result, `film_bench` measures. These are made from locally
installed games ([how to export the models](docs/asset-conversion.md#models-of-the-films)),
so neither models nor programs are in this repository. `FILM=frost` needs no game:
*Frostline*, gliders attacking two walking ice-drilling rigs on a frozen sea, also endless
and never the same twice (256 columns, 12.5 a second, 4 MB), is made entirely by the
tools here. So is `FILM=keep`, a benchmark: a run through a castle's seven rooms, all of it
textured polygons (256x200, 6.9 a second, 4 MB; `keep_lit` has smooth light and shadows,
9.3 a second, and needs 14 MB). `FILM=church` is a slow flight through a church with coloured windows, its
light computed by radiosity (256x176, 8.8 a second, 14 MB); `church_hires` shows it at 640x216
in five minutes, also from behind the pillars (3.76 a second, 14 MB). Esc ends a film.
The figures above and those for the manta below come from an older Hatari build.
[How they work](OPTIMIZATION.md#16-films-on-the-same-renderer-2026-12-24).

**The manta of the same disc.** `make DOSBOX=/path/to/dosbox PS1_DISC=/path/to/disc.img FILM=manta film` builds Demo One's
other animal demo, a manta ray and 200 fish, faithful to the original like the T-Rex and with the same keys
(256x240, 4 MB, about 22 pictures a second in cycle-exact Hatari); Return scares the fish. It needs an image of the
1995 disc, so it is not in this repository, either. [How it works](OPTIMIZATION.md#15b-the-manta-demo-ones-other-animal-demo-2026-12-26).

**Ridge Racer drives by itself.** `make DOSBOX=/path/to/dosbox RIDGE_RUN=/path/to/run FILM=ridge film` builds what the demo on
PlayStation Picks shows without a pad: both drives through the course with the original's cameras, cars and music
(256x240, 14 MB, 7.04 pictures per scheduled driving second in cycle-exact Hatari `bb1c5b80`). It needs a recorded run of the original
([how to make one](docs/ridge-racer.md#recording-a-run)). [How it works](OPTIMIZATION.md#15c-ridge-racers-self-running-drive-2026-12-26).

**Seventeen games of three demo discs.** `python tools/ps1port/demos.py DISC BIOS` turns the demos on your image of a disc into Falcon programs: the original code, translated from MIPS to 68030,
with sound. Demo One (1995) has WipEout, Destruction Derby, Toshinden, Loaded, Total NBA '96 and Light; the Tomb Raider Trilogy demo disc Tomb Raider, II and III; Demo One, Version 7 (1998) Crash
Bandicoot 3, Gran Turismo, Bust-a-Groove, Kula World, MediEvil, Spyro, Tekken 3 and Tombi. Fifteen can be played (NBA plays by itself on the disc, too, and Light is a light show), but all of them slowly and in slow motion: a picture takes
0.7 to 7.7 seconds in cycle-exact Hatari ([what each does and how fast](docs/demo-one.md), 14 MB). All seventeen also exist as recorded shows that nobody plays, 2 to 8 pictures a second
in the original's time (`FILM=wipeout` and so on). Nothing from the discs is in this repository. How they work: [the translator](docs/ps1port.md),
[the shows](OPTIMIZATION.md#15d-the-games-of-demo-one-and-the-tomb-raider-trilogy-as-shows-2026-12-27), [the games](OPTIMIZATION.md#15e-the-games-themselves-translated-2026-12-27),
[Version 7](OPTIMIZATION.md#15f-demo-one-version-7-eight-more-demos-as-shows-and-to-play-2026-12-28).

**The release up to v1.3** is `make trex_release_old`. The rest of this file
describes it, and calls it `TREX.TOS` as it was then.

It produces `TREX/m68030/TREXOLD.TOS`: the full 2,724-triangle model with
textured Gouraud lighting and no per-frame diagnostic file writes. It is the
span-stream pipeline (`OPTIMIZATION.md` 7.4h), linked with the four-track
SSI/DMA route, so it locks the Falcon sound system while it runs. The DSP
occlusion prepass is not in it; it survives only in the legacy build. Its
matching `TREX.LOD` is copied beside it for deployment, and
`TREX/m68030/README.TXT` is the 40-column, CRLF release note that ships with
them; those three files together are the release archive.

The release also draws a frame-rate readout in the top-left corner: white
`NN.NN` frames per second, fixed width so the digits never shift column.  It is
built from `-DTREX_FPS` and is on the release target only -- it writes into the
framebuffer, so the diagnostic and capture binaries deliberately omit it (see
OPTIMIZATION.md 2.6).

Run the release on a Falcon or under Hatari from the directory containing the
two files. For TOS 4.02 under Hatari:

```sh
hatari --machine falcon --tos /path/to/tos402.rom --dsp emu --memsize 4 \
  TREX.TOS
```

Use TOS 4.02, 4 MB of ST-RAM and DSP emulation enabled.

**For timing work, use the corrected Hatari, not a stock one.** Stock Hatari
(including the 2.6.1 Homebrew release) grants the Falcon DSP four clocks per
emulated 68030 clock instead of two, so the DSP56001 runs at 32 MIPS against
the real 16. The build vendored in the sibling `F030Arcade` checkout at
`third_party/hatari` fixes that and recalibrates the CPU-to-DSP host port
against DSPBench's real-Falcon figures. On this program the difference is 84.5
ms per frame — 449.7 ms / 2.22 FPS becomes 534.2 ms / 1.87 FPS, all of it in
the DSP readback and packet-build stage, with byte-identical output.
`make measure` runs the documented headless timing recipe against that build
and prints the stage report; OPTIMIZATION.md 2.4g has the measurement, the
mechanism and what it changes. Stock Hatari remains fine for simply watching
the program run. **TOS 4.04 is not
compatible with the current DSP load path**: the program reaches its
video-mode setup, but the DSP remains closed and no triangle packets are
produced. The T-Rex stays absent, although the release-only FPS field can
still update on the black framebuffer. That is a TOS/DSP startup issue, not a
rasterizer failure.

To run the current SSI feed test on a real Falcon, build
`make trex_ssi_loopback` and copy `TREXSSI.TOS` and `TREXSSI.LOD` together to
an otherwise empty directory. This binary executes the validated full-row
stream consumer and feeds the existing rasterizer on the M68030. It is safe
to run on hardware, but it is still a software loopback: it does not enable
the Falcon SSI, Crossbar or record-DMA registers. The run writes the frame-0
diagnostic sidecars (`ssi_rows.res`, `ssi_rows.pkt`, `ssi_rows.status` and
`ssihatri.sta`) so the transport and feed verdict can be copied back for
inspection; later frames use the normal CPU path.

`make ssi_dma_package` builds the Falcon-testable form of that probe:
`TREXDMA.ZIP`, holding `TREXDMA.TOS`, `TREXDMA.LOD` and a 40-column
`README.TXT` that says what the test does to the machine and which files to
send back. **Its DSP image is not interchangeable with the release's**:
`CMD_SSI_STREAM` is assembled only with `SSIPROBE=1`, and any other image
decodes the command as a DSP reset, so the binary loads `TREXDMA.LOD` and
`tools/check_ssi_dma_package.py` refuses to package a mismatched pair. The
packaged files were run from their own directory under the corrected Hatari
and reproduce 7.4b's byte-exact 16,304-word transfer; a deliberately
mis-paired build reports `0 bytes moved` within its 400-tick bound and does
not hang.  The packaged binary also has `stats_flush_enabled` patched to 0 --
the development default rewrites `render_stats.res` after every frame, which
is free under Hatari and a real disk access on a Falcon; it is a data
longword, so the patch is layout-identical to the validated build, and the
file is still written once on a clean keypress exit.

`make trex_m68030_ssi_dma` builds the one target that really does claim the
sound channel and start the Falcon record engine. It routes DSP transmit to
DMA record, has the DSP transmit one framed 16,304-word burst over the SSI,
waits for the declared end address, invalidates the 68030 data cache and
compares the capture against a frame the host built beforehand -- then hands
the channel back and renders normally. It writes `ssi_dma.res` (the
stage-by-stage verdict plus every raw register image it saw) and
`ssi_dcap.res` (the capture); `make ssi_dma_verify` re-derives the payload
and CRC independently. Under the corrected Hatari the transfer arrives
byte-exact. **Its 245 KB/s is the emulator's structural rate, not the
Falcon's specified 1 MB/s**, and the cache contract is untested on real
silicon -- see OPTIMIZATION.md 7.4b before quoting either.

### Hatari capture

![Texture-mapped T-Rex head in three-quarter view, running under Hatari](docs/screenshots/trex-hatari-three-quarter.png)

## Required reading

[AGENTS.md](AGENTS.md) and [OPTIMIZATION.md](OPTIMIZATION.md) are part of the
implementation, not optional notes: architecture, protocol formats, memory
budgets and every performance-relevant change are documented there and must
stay that way. [TREX/dsp/README.md](TREX/dsp/README.md) describes the DSP
core, its host protocol and its memory budget in detail.

Note: OPTIMIZATION.md is a running measurement log and occasionally names
analysis tooling (for example occlusion-culling or opaque-packet
self-tests) that is not part of this repository's build. Treat those
mentions as the historical record of how a figure was produced, not as
commands you can run here.

## Target and current state

Atari Falcon030, 16 MHz, DSP56001. Render target 240x224 inside a 256x224
Videl mode. The supported release is a single full-mesh package: `TREX.TOS`
uses the 2,724-triangle model and textured Gouraud shading; the DSP occlusion
prepass is no longer part of the release and survives only in the legacy
build; `TREX.LOD` is the matching DSP program. The deprecated reduced-mesh variant
and its build assets have been removed. Performance figures in
OPTIMIZATION.md are identified as Hatari/emulator results.  **The first
physical Falcon030 measurement (2026-09-02) reads 1.05 FPS on the close-up
frames, against the emulator's 2.17 for the same stretch** -- and the
emulated choreography is flat (377-504 ms end to end), so that is a uniform
~2x, not a hard scene.  The renderer itself is correct on hardware.  Section
2.7 has the curve, the two candidate causes that this file named *before* the
run -- Videl stealing the ST-RAM bus, and the host-port PIO loop, neither of
which the emulator charges for -- and the `make prof_package` build that
separates them.  Emulator A/B results are unaffected, since they compare two
builds under the same emulator; the absolute frame times are not Falcon
figures. Figures predating OPTIMIZATION.md 2.4g were taken
with the DSP at twice its real clock and are superseded by the re-measurement
there. **Since 2026-11-18 the default is the draw-order pipeline** (OPTIMIZATION.md
4.1f and 4.1g): the DSP sends one depth key per surviving triangle, the 68030
sorts them and names the triangles for the DSP in draw order, and it draws
each batch as it arrives instead of waiting for all of them. At a
byte-identical picture over 512 frames the diagnostic build measures
**540.9 ms / 1.85 FPS** cycle-exact and **363.1 ms / 2.75 FPS** on the MMU
ledger, and `TREX.TOS` **543.1 ms / 1.84 FPS** and **365.1 ms / 2.74 FPS**,
against 599.7 and 425.7 ms for the previous pipeline on the same emulator.
`make trex_m68030_legacy` builds that previous pipeline (`-DTREX_LEGACY_OT`,
`TREXLEGA.LOD`). **Since 7.4h the default also streams spans** (`OPTIMIZATION.md`
7.4g/7.4h): the DSP walks the rows and pixels of most textured triangles and
sends spans and texel offsets over SSI/DMA, leaving the 68030 the texel fetch
and the framebuffer write. At an identical picture over 512 frames the
diagnostic build measures **365.3 ms / 2.74 FPS** cycle-exact and
**351.8 ms / 2.84 FPS** on the MMU ledger, and `TREX.TOS` **366.8 ms /
2.73 FPS** and **353.1 ms / 2.83 FPS**; the draw-order figures above are now
the plain pair's, `make trex_m68030_plain` (`-DTREX_PLAIN_ORDER`,
`TREXORDR.LOD`). The default claims the sound system (`Locksnd`, DSP transmit
to DMA record) while it runs and falls back to the plain pipeline if it cannot.
**Since 2.8a (unreleased)** the host assembles the next batch's list ahead
of the hand-over and services the DSP during the framebuffer clear, at an
identical picture: the diagnostic build measures **348.5 ms / 2.87 FPS**
cycle-exact and **339.2 ms / 2.95 FPS** on the MMU ledger, and `TREX.TOS`
**349.0 ms / 2.87 FPS** and **339.3 ms / 2.95 FPS**. Since 2026-11-21
(OPTIMIZATION.md 2.8c and 2.8e) shorter DSP per-triangle code brings the
cycle-exact diagnostic build to **317.9 ms / 3.15 FPS** and the dinosaur
trail to **323.4 ms / 3.09 FPS**, with identical frames; the other figures
here have not been re-measured.
Since 2026-11-23 (OPTIMIZATION.md 2.8f) the DSP streams every qualified
triangle. That is the balance on the Hatari fork's new Falcon bus model, which
charges the 68030 its measured ST-RAM and Videl costs. On that emulator the
diagnostic build goes from 426.9 to **354.3 ms / 2.82 FPS** and the dinosaur
trail from 512.3 to **391.8 ms / 2.55 FPS**, with identical frames. These
figures are not comparable with the ones above, which were taken on the
older emulator.
Emulator only; no Falcon has run the stream yet.

The **dinosaur trail** is a fixed-camera, 640×400 live 3D scene from a
standing human's eye height.
The T-Rex walks in on the camera's left, eases into a turn over one and a
half strides and then walks an oval patrol, eight 3.9 m strides to the lap, passing
about 17 m from the camera. The tail
sways with the steps and trails through the turn. The PS1 gait is evened out
and its feet stay planted ([6.6m](OPTIMIZATION.md#66m-a-balanced-planted-walk-and-the-threejs-trail-viewer-2026-11-29),
[three.js viewer](three-trail/README.md)). The walk itself leaves the
head alone: in the viewing build the Falcon makes it glance left and right,
bare its teeth and open its mouth at random, so no two laps look alike.
In the first close pass it turns to the camera and bares its teeth, once.
The viewing build keeps the walk at its real pace by the clock (one sample
every 250 ms) and skips samples when a frame takes longer.
The clay trail recedes toward the middle of the jungle at the camera's eye
level. Tall tree ferns, coral fronds and turquoise moss line its edges.
The full 2,724-triangle model, with its six texture pages revised for this
distance (smoothed, countershaded, baked occlusion), is lit by the
canopy opening and reflected light from the bare earth. The current
[640×400 trail benchmark](OPTIMIZATION.md#28g-live-640x400-t-rex-trail-packed-spans-and-survivor-setup-2026-12-12)
on cycle-exact Hatari `07e3c713…` improved from 483.7 to **458.9 ms/frame**
(2.07 to 2.18 FPS). With fixed-seed gestures it improved from 487.3 to
**462.3 ms/frame**. These are unpaced emulator runs over 160 samples.

Build it with `make trex_m68030_hires_backdrop_run`. Run `trex_hires_bg_run.tos`
beside `TREXBGND.LOD` on a Falcon with 14 MiB ST-RAM and an RGB/TV display.
The packaged executable is named `TRAIL.TOS`. Watch the
[approach and three laps as rendered by Blender](docs/previews/trex-wide-lap.mp4)
(the walk only), and a
[Hatari capture with the random head gestures](docs/previews/trex-gestures-hatari.mp4).

![The T-Rex at standing human eye level](docs/screenshots/trex-human-view.png)

**The Blender scene is the source of the trail.** [`TREX/scene/trex_trail.blend`](TREX/scene/trex_trail.blend)
holds the camera and lens, the T-Rex path, one pose shape key per displayed
frame, the ground shadow, the camera-fixed lights, the shade ramp and the
backdrop. Its material reproduces the DSP's lighting and the host's 5-bit
colour arithmetic, and EEVEE renders it with the Raw view transform, so a
Blender frame is the reference for the Falcon frame. `make backdrop` exports
every trail asset from it (Blender 5.3 on PATH; under MSYS2 install
`mingw-w64-ucrt-x86_64-blender`, on macOS `brew install --cask blender`).
`make blender_seed` regenerates the scene itself from the route generator and
adds the tail motion. Shape keys named `DSP random <group> …` are gestures
the 68030 triggers at run time, up to the key's slider maximum; keep the
baked head and neck unturned, because the gestures are deltas for that pose.
`make backdrop` needs no Pillow; `make model_export` does, and
`make blender_pillow` installs it where Blender's own Python finds it. The exporter bakes all deformation into
per-frame XYZ16 poses, except shape keys named `DSP …`, which it sends as the
DSP's own morph targets with per-frame Q12 weights. The mesh, UVs, texture
pages and corner normals stay the TMD's; the exporter refuses a scene that
changed them. See [OPTIMIZATION.md 6.6g](OPTIMIZATION.md#66g-the-blender-scene-is-the-source)
for the pipeline, its checks and the cost of DSP targets.

**Other models.** `tools/blender_export_model.py` turns any Blender mesh
into a model directory with the same file formats as the T-Rex: a TMD, an
OBJ, six 8-bit texture pages, and the mesh sizes for the host and the DSP.
It checks the model against the DSP's memory, about 1,400–1,700 vertices
depending on the normals. `make MODEL_DIR=<dir> trex_m68030_hires_backdrop_run`
then builds that model's trail scene. Start from a copy of
`trex_trail.blend`, swap in the model and animate it, then run
`make model_export BLEND=<file> MODEL_OBJECT=<name> MODEL_DIR=<dir>`.
An unrigged generated mesh can be rigged and walked along the trail first:
`tools/blender_rig_creature.py` for four legs, `tools/blender_rig_biped.py`
for two.
See [OPTIMIZATION.md 6.6h](OPTIMIZATION.md#66h-any-blender-model-as-a-model-directory).
See the [mesh tool and conversion guide](docs/asset-conversion.md) for Battlefront extraction, retopology, texture baking and the Windows launch paths.
A scene rendered at 256x224 instead of 640x400 builds the same trail in the
default build's lo-res true-colour mode (RGB/TV and VGA): export it with
`MODEL_BACKDROP=backdrop_256x224.bin`, then
`make MODEL_DIR=<dir> trex_m68030_lores_backdrop_run`. Its pixels are about
1.18 times as wide as tall, so set the scene lens and pixel aspect
accordingly. See [OPTIMIZATION.md 6.6l](OPTIMIZATION.md#66l-the-backdrop-trail-at-256x224-trex_lores-2026-11-26).

**AT-AT glacier patrol.** Open the [packed Blender scene](TREX/scene/atat_patrol.blend)
or [watch the 50-frame Hatari capture at 8 fps](docs/previews/atat-patrol.mp4).
One walker tracks a target and fires twice. Its rig and armour come from
`assets/Tutorial.blend`. The [mesh comparison](docs/previews/atat-mesh-comparison.png)
shows the original and the earlier 1,648-vertex, 2,810-triangle reduction under
the same lighting; the capture and comparison predate the current body. The
walker's body is now a LATO.2 remesh, mirrored for symmetry, with its holes
closed and its hidden inner faces removed: 1,535 vertices and 2,540
triangles, at 524.9 ms/frame in cycle-exact Hatari with Videl contention
(Hatari `b2d65b04…`; 500.2 ms with the earlier hull body on the same build). To
rebuild the packed scene and the individual rigged mesh, run
`make atat_scene` with the supplied asset and `blender/atat/lato/body_lato.obj`
present.
For Falcon export and the earlier column shot, see
[OPTIMIZATION.md 6.6j](OPTIMIZATION.md#66j-two-walkers-on-a-snowfield-one-model-several-actors-2026-11-20).

The figures in the rest of
this paragraph are the previous pipeline's. Over the 265-frame prefix its full-mesh **diagnostic** build
measured **433.7 ms / 2.31 FPS**, and `TREX.TOS` measures **431.1 ms /
2.32 FPS** with its release-only overlay and default-disarmed prepass
(2026-09-06, OPTIMIZATION.md 2.4m). The prelight pass now retains its exact
visibility verdict while the CPU rasterizes the previous frame. BUILD skips
rejected triangles before index/vertex fetch and reuses the screen-box verdict,
saving 25.9 ms per frame (about 6% more FPS) without changing the host binary,
wire format, memory allocation or DSP program size. Both disarmed and armed
occlusion runs preserve all 483 choreography-plus-hold frame hashes.
The frame-local normal-light cache removes 7.6 ms from the diagnostic
DSP/packet path (section 2.4i), section 8.2b's direct-to-packet record unpack
removes another 24.9 ms of the packet stage at byte-identical output, 2.4j's
object-space lighting a further 2.1 ms at whole-choreography pixel identity,
and 2.4k's frame-ahead lighting -- every survivor lit inside the FINISH window
over a two-word packed normal table, BUILD reading one word per survivor --
38.6 ms more at byte-identical output over all 483 hashed frames; each section
carries its fixed-prefix gates. Section 2.4l put a per-phase timer on the
exposed DSP work **before 2.4m's cached cull**: of 130.4 ms over the whole
mesh, **span setup is 70.1 ms**, the backface classify 22.3, the chunk loop
and index unpack 13.3, the record pack 11.2, the bounding box 6.3, the sort
key 5.1 and the prelight fetch 2.1 -- 128.1 ms once the ladder's own guards
(~2 ms, measured by its control arm) are taken out.  `make_triangle_span` is
the largest measured item left inside BUILD.

The v1.3 release measures **353.1 ms per frame, 2.83 FPS** on the MMU
ledger and **366.8 ms / 2.73 FPS** cycle-exact with Videl contention, under a
Hatari corrected to run the DSP at the Falcon's real clock (OPTIMIZATION.md
7.4h). The published v1.2, timed on the same emulator binary, measures
510.3 ms / 1.96 FPS and 681.8 ms / 1.47 FPS (2.4e had 511.2 ms). Older figures in that file were taken on a stock
emulator that ran the DSP at twice its rate and are ~24% optimistic on the
whole frame; sections 2.4b--2.4j are the corrected ones. Still not a Falcon
measurement.

The DSP program is the post-harvest build of OPTIMIZATION.md section 2.3h --
nine sites reworked for size and speed at byte-identical output, with the
armed occlusion prepass measured 25.6% cheaper in Hatari -- plus 2.4i's
128-entry normal-light cache, which lets repeated corner normals bypass their
3x3 rotation and six direct-light dot products while retaining the
per-triangle depth cue, and object-space lighting: the six light vectors
rotate through the frame-matrix transpose once per frame and the Lambert loops
dot the raw corner normal, measured pixel-identical over a 321-frame
whole-choreography hash sweep, and 2.4k's prelight pass: the corner-normal
table is packed two words per normal, the 3,610 words that frees hold one
lighting word per triangle, and the FINISH window -- otherwise idle DSP time
while the 68030 rasterizes -- lights every survivor of the frame ahead of
BUILD, which reads the table instead of computing.

The default image (`ORDERED=1 SPANSTREAM=1`) is the draw-order image with the
span walker of section 7.4g; it omits the occlusion sweep and ends at
`P:$0975`, 74 words below the resident-index ceiling, and its camera-lights
A/B reference (`make trex_dsp_camlights`) ends at `P:$0962`. The plain
draw-order image (`SPANSTREAM=0`, `make trex_m68030_plain`) ends at `P:$07EF`.
The legacy index-order image (`ORDERED=0`, `make trex_dsp_legacy`) ends at
`P:$099E`, and the extents quoted for the probe variants below are those of
that image, on which they are built. Besides
`ORDERED` and `SPANSTREAM`, seven switches in the generated
`dspconf.inc` select what is assembled, because in the legacy image it does
not all fit: the `CMD_SSI_STREAM` transport probe
of section 7.4b (`SSIPROBE`, 103 words), the prelight pass (`PRELIGHT`, 66),
the cross-frame window burn loop (`WINPROBE`, 44), section 2.3j's prepass
diagnostic counters (`PREPASSDIAG`, 30), the host-port calibration burst
(`PIOBURST`, 25), section 2.4l's per-phase BUILD timing ladder
(`PHASEPROBE`, 21) and object-space lighting (`OBJLIGHTS`, 19). The shipping
and measurement builds take object-space lighting and the prelight pass; the
window probe and the counters each re-assemble only beside `OBJLIGHTS=0`
(`WINPROBE=1 OBJLIGHTS=0` ends exactly at `P:$09BF`); the SSI transport
bring-up build trades everything but the probe and ends at `P:$09B8` with 7
words to spare. `PHASEPROBE` is the only one that fits beside the shipping
configuration unchanged (`P:$09BB`, 4 words free), which is what lets its
ladder time the BUILD body the release actually runs -- `make measure_phase`
and `make measure_phase_control`, decoded by
`tools/decode_phase_stats.py`.

## Feature comparison with the PS1 reference

The release takes model, textures, motion and lights from the original
executable and follows its arithmetic; the picture is coarser. The details are
in [OPTIMIZATION.md 1.5](OPTIMIZATION.md#15-the-ps1-demo-itself-the-release-since-2026-12-23).

| Feature | PS1 reference | Falcon port (`TREX.TOS`) |
| --- | --- | --- |
| Mesh | Original TMD model | Same full mesh: 1,376 vertices and 2,724 triangles |
| Animation | Gait poses, five morph targets, response curves, choreography | The same data and arithmetic. Every picture shows one of the original's own steps; the ones there is no time for are skipped |
| Transform and culling | GTE | DSP56001 with the GTE's arithmetic |
| Depth order | Buckets of the average depth, far to near | The same order, walked from near to far by the DSP, which leaves out covered pixels; the picture is the same |
| Lighting and fog | Three lights and fog per corner, blended across the triangle in free colour | The same per corner; 44 levels in 4 tints, one per row of a triangle |
| Textures | TIM pages and CLUTs | The same, copied by the M68030 |
| Display | 640x240, 25 to 50 pictures a second | 256x240 without dithering, 10.3 pictures a second with music in Hatari |
| Music | Sequenced on the sound chip, stereo | A mono recording of it |

## Credits

The PlayStation forensics -- working out the TMD model, the TANM morph
animation and the TIM texture pages from the source disc -- the whole M68030
front end and most of the DSP56001 program were written by AI: ChatGPT 5.6,
Claude Opus 5 and Claude Fable 5.

Sascha Springer's share is the direction, a number of the ideas, and the two
innermost routines of the DSP core, both carried over from the Falcon DSP 3D
engine he wrote in 1994: `transform_vertices` is the MAC pipeline of that
engine's `rotate_translate`, unchanged apart from three added `rnd`
instructions and new symbol names, and the signed perspective divide is the
same 1994 `rep #24` / `div` sequence. They run per vertex and per visible
triangle, so the oldest code in the repository is also the hottest.
Everything beyond that is the AI's work.

Model, animation and textures are extracted from Sony's PlayStation *Demo
One* (SCES-00048). The 256x224 Videl register sets are Screenspain's
(Chris/AURA and Scandion/Mugwumps), carried over from the F030Arcade snowbros
port -- see the video-mode comment in `TREX/m68030/trex_m68030.s`. This is a
non-commercial hobby port; the original PS1 assets belong to their owners.

**Three.js glacier patrol.** The [Afterglow build recipe](three-patrol/README.md) combines the Battlefront 2015 walker and its original walk clip in an offline browser player and a matching Falcon scene.

### Single-walker AT-AT demo in Hatari

Run `make atat_hatari HATARI=/path/to/hatari` from the repository root.
The default is the 256×224 Battlefront 2015 LOD4 patrol in RGB mode.
Set `ATAT_HATARI_MONITOR=vga` for VGA.

The launcher looks for the locally built `PATROLLO.TOS` and matching
`TREXBGLO.LOD` in `blender/swbf/patrol/falcon_lod4_lo/`. Use
`ATAT_HATARI_DIR=/path/to/package` to point to a different copy.
The source scene and rebuild recipe are documented in
[OPTIMIZATION.md §6.6l](OPTIMIZATION.md#66l-the-backdrop-trail-at-256x224-trex_lores-2026-11-26).
