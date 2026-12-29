# Three PlayStation demo discs on the Falcon

**Demo One** (1995, SCES-00048), the **Tomb Raider Trilogy demo disc** (Europe) and **Demo One, Version 7** (1998, PBPX-95008). All their playable demos run on a Falcon030 with 14 MB, in cycle-exact
Hatari; no physical Falcon has run them. The T-Rex and the manta are ports of their own; the other seventeen are the original programs, translated from
MIPS to 68030 code ([how](ps1port.md)). You need your own discs and a BIOS: nothing from either is in this repository, nor may anything made from them get in.

## What is on the discs

| Name here | Program on the disc | What it is | On the Falcon |
|---|---|---|---|
| | `TDEMOS/TREX.EXE` | the T-Rex | [ported](../OPTIMIZATION.md#15-the-ps1-demo-itself-the-release-since-2026-12-23), 10.3 pictures a second |
| | `TDEMOS/MANTA.EXE` | a manta ray and 200 fish | [ported](../OPTIMIZATION.md#15b-the-manta-demo-ones-other-animal-demo-2026-12-26), 21.9 |
| `wipeout` | `W/WIPEOUT.EXE` | WipEout, one lap | playable |
| `derby` | `DDDEMO/DEMOLISH.EXE` | Destruction Derby, 90 seconds in the bowl | playable |
| `toshinden` | `TOSIN/TOSIN.EXE` | Battle Arena Toshinden | playable |
| `loaded` | `LOADED/LOADED.EXE` | Loaded | playable |
| `nba` | `BASKET/BASKET.EXE` | Total NBA '96 | plays by itself, as on the disc; Start opens the menu of cameras |
| `light` | `LIGHT/LIGHT.EXE` | a light show for your own music CD | runs with the disc's music, and the pad controls it |
| `tr1`, `tr2`, `tr3` | `TOMB.EXE`, `TOMB2/PALFINAL.EXE`, `TOMB3/MAIN.EXE` | Tomb Raider, II and III, a level each | playable |
| `crash` | `S0/CRASH.EXE` | Crash Bandicoot 3 | playable |
| `gt` | `GT/GTSTART.EXE`, `GTMAIN.EXE`, `GTOS.EXE` | Gran Turismo: menus, a replay and a race of 75 seconds | playable |
| `groove` | `BUSTGR_A/BUSTGROO.EXE` | Bust-a-Groove, a dance | playable, without its film |
| `kula` | `KULA/KULA.EXE` | Kula World | playable |
| `medievil` | `MEDIEVIL/MEDIEVIL.EXE` | MediEvil, the first level | playable |
| `spyro` | `SPYRO/SPYRO.EXE` | Spyro the Dragon | playable |
| `tekken` | `T3DEMO/T3DEMO.EXE` | Tekken 3, a fight | playable |
| `tombi` | `TOMBI/EXE/MAIN0.EXE` | Tombi!, three areas | playable, without its films |

The first eight are on the disc of 1995, the three Tomb Raiders are the Trilogy, and the last eight are Version 7's. `DD.EXE` and `MENU/CORE.EXE` are the menus and `MOVIES`, `VIDEO` trailers; these are not ported. The
Trilogy's menu starts nothing else than these three games and two trailers; `SLED_016.23` starts that menu, and `PIRATE.EXE` is on the disc, but in no menu.

**Not every "Demo One" is the same disc.** Sony used the name for years. Version 7 (made on 17 November 1998) has neither the T-Rex nor the manta, only a picture and a help screen
of the T-Rex, and none of the six games of 1995. Its Tomb Raider III is the Trilogy's, program and data to the byte, so `tr3` is that one, too. The rest of it is films, tips and saved games. Other versions have not been looked at.

**Speed**: measured in cycle-exact Hatari (`bb1c5b80`) with sound, a stock 16 MHz Falcon with 14 MB, no physical one. The programs are far slower than the shows made from them, as they
compute everything themselves; and what a picture is worth differs:

| | Pictures a second, played | Game time in one picture | Slower than on a PlayStation, about | Pictures a second as a show, in real time |
|---|---:|---|---:|---:|
| Loaded | 1.39 | about 6 steps of 1/50 s | 6 | 4.0 |
| Tomb Raider II | 0.79 | 5 steps of 1/25 s | 6 | 5.1 |
| Tomb Raider | 0.76 | 5 steps of 1/25 s | 7 | 5.3 |
| WipEout | 0.51 | 3 steps of 1/25 s | 16 | 6.1 |
| Kula World | 0.49 | 4 steps of 1/50 s | 25 | 4.2 |
| Tomb Raider III | 0.45 | 5 steps of 1/25 s | 11 | 3.4 |
| MediEvil | 0.39 | 4 steps of 1/25 s | 16 | 5.5 |
| Spyro | 0.35 | 3 steps of 1/12 s | 12 | 5.7 |
| Destruction Derby | 0.31 | 3 steps of 1/25 s | 26 | 7.8 |
| Toshinden, in the fight | 0.26 | 4 steps of 1/25 s | 24 | 5.5 |
| Total NBA '96 | 0.24 | 6 steps of 1/25 s | 18 | 4.1 |
| Light | 0.21 | 3 steps of about 1/40 s | 64 | 6.3 |
| Tombi | 0.20 | 4 steps of 1/50 s | 64 | 2.4 |
| Tekken 3, in the fight | 0.19 | 3 steps of 1/25 s | 43 | 5.1 |
| Bust-a-Groove, in the dance | 0.19 | 4 steps | not known | 4.0 |
| Gran Turismo, in the race | 0.14 | 4 steps of 1/25 s | 45 | 4.1 |
| Crash Bandicoot 3 | 0.13 | 3 steps of 1/25 s | 64 | 4.0 |

So everything works and can be controlled, but all of it plays in slow motion. Loaded and the three Tomb Raiders skip pictures by themselves when they are late. The others would make one step of the game per picture; here the drawing is left out
for the steps between ([how](ps1port.md#steps-without-a-picture)). **F1 to F10** choose how many steps go into a picture: with F1 WipEout showed 0.66 pictures a second, but ran 38 times slower than on a PlayStation (Hatari `a305097b`).
Drawing is not all that takes time: without any picture WipEout, Derby, Toshinden, NBA and Light would still be 3.5 to 10 times too slow (`a305097b` as well).
The game time comes from the originals: with their processor made 33 times slower (`slow=` in `psx.exe`) and the same buttons, five of the first nine show the same
clock at the same picture number, Loaded and the Tomb Raiders skip ahead.

## Building them

```sh
make tools/vasm/vasmm68k_mot tools/vlink/vlink      # once: the assembler
python tools/ps1port/demos.py DISC BIOS             # all that this disc has
python tools/ps1port/demos.py DISC BIOS wipeout nba # or some of them
```

`DISC` is an image of the whole disc with 2,352 bytes a sector, or its `.cue`. For each demo the original runs two to five times with
prepared buttons in `tools/ps1ref/psx.cpp`, which shows the translator what the program does. Tombi! runs thirteen times, once in each part of its three areas; a choice of areas that its developers left in the program opens them. Then the code is translated and compiled, and
`blender/films/games/NAME` gets four files:

| File | What |
|---|---|
| `NAME.TOS` | start this one |
| `NAME.IMG` | the program |
| `NAME.DSC` | the files that it reads from the disc |
| `NAME.MUS` | its music, or all of its compressed speech and music, if it has any |

Copy them into one folder. It needs a Falcon with 14 MB; four of the first nine were also tried on VGA. [The keys](ps1port.md#keys): arrows, Space for cross, Return for Start, Esc quits, M switches
the sound off, which gives back a part of the time, F1 to F10 set the steps per picture. A short press is enough; the game answers one or two pictures later.

## What the discs' menus tell their programs

The menu starts a program with numbers: `1` first means that it plays by itself for a while, `0` that there is a player; then the seconds until it ends without a
button (`-1`: never), then the tracks of its music.

| | For a player | By itself |
|---|---|---|
| WipEout | `0,-1,4` | `1,60,4` |
| Destruction Derby | `0,-1,6,7` | `1,60,6,6` |
| Total NBA '96 | `0,-1,8` | `1,60,8` |
| Light | `0,-1,8`: waits until the lid has been opened and closed, for a CD of one's own | `1,36000,8` is used here |
| Loaded | `0,-1,5` | |
| Toshinden | none | |
| Tomb Raider | `0,36000,2,5`; III ends at once with -1 | `1,60,2,5`: "DEMO MODE", a prepared walk through the level |
| Version 7's eight | `0,36000` | `1,60` |

Select ends the programs, as on the disc.

First sectors of the tracks, and the end: Demo One `0,80472,94949,101152,121819,127919,152213,156281,164142`, the Trilogy `0,47386,57979,72872,86447`, Version 7 `0,283156` (one track, no music CD).

## What is different from the original

- **Speed and pace**, see the table above. No game keeps the original's pace: all run in slow motion, and leave out pictures up to a limit, their own or ours. The music plays at its right speed.
- 256 columns, whatever the original has (320 to 640).
- Sound in one channel at 8.2 kHz, the four loudest notes at a time, without echo.
- Loading takes longer: WipEout's race begins after about 160 s.
- No dithering; light goes in steps across a surface.
- **No films.** Tombi, Tekken 3 and Bust-a-Groove go on as if Start had been pressed at once. Only Gran Turismo's titles are unpacked, at more than a second each.
- Gran Turismo's race and the like end by themselves, as on the disc. But it no longer ends after 30 seconds without a button: its loading takes longer than that here.

## The same games as shows

There is a faster way without a player: the self-running mode of each game (for Loaded and Toshinden, which have none, a run with prepared buttons),
recorded like [Ridge Racer's drive](ridge-racer.md) and drawn by the T-Rex's renderer in the original's time, with sound. That is `FILM=` and a name from the table above, for all seventeen
([how they work](../OPTIMIZATION.md#15d-the-games-of-demo-one-and-the-tomb-raider-trilogy-as-shows-2026-12-27)):

```sh
make DOSBOX=/path/to/dosbox SHOW_RUNS=/path/to/runs FILM=wipeout film
```

`SHOW_RUNS` has a directory for each, a run of `psx.exe` ([how to build it](../tools/ps1ref/README.md)) with `corners`. `$T` stands for Demo One's tracks above, `$U` for the Trilogy's, `$V` for Version 7's; `TRILOGY` is its
four tracks one after another in one file, `SEVEN` Version 7's only one; `p` is a shell function that joins the buttons kept for a game, `p() { paste -sd, tools/ps1port/pads/$1.txt; }`:

```sh
psx.exe BIOS WIPEOUT.EXE  runs/wipeout   1560 cd=DISC tracks=$T args=1,60,4   seconds=150 rows=256 corners from=90
psx.exe BIOS DEMOLISH.EXE runs/derby     2100 cd=DISC tracks=$T args=1,60,6,6 seconds=150 rows=256 corners from=20
psx.exe BIOS BASKET.EXE   runs/nba       1500 cd=DISC tracks=$T args=1,60,8   seconds=150 rows=256 corners from=30
psx.exe BIOS LIGHT.EXE    runs/light     2200 cd=DISC tracks=$T args=1,60,8   seconds=150 rows=256 corners from=30
psx.exe BIOS TOSIN.EXE    runs/toshinden 2540 cd=DISC tracks=$T pad=$(paste -sd, tools/ps1port/pads/toshinden.txt) seconds=150 rows=240 corners from=1150
psx.exe BIOS LOADED.EXE   runs/loaded    4700 cd=DISC tracks=$T pad=$(paste -sd, tools/ps1port/pads/loaded.txt) args=0,300,5 seconds=300 rows=256 corners from=3150
psx.exe BIOS TOMB.EXE     runs/tr1       1600 cd=TRILOGY tracks=$U args=1,60,2,5 seconds=150 rows=256 corners from=60
psx.exe BIOS PALFINAL.EXE runs/tr2       1600 cd=TRILOGY tracks=$U args=1,60,2,5 seconds=150 rows=256 corners from=60
psx.exe BIOS MAIN.EXE     runs/tr3       1600 cd=TRILOGY tracks=$U args=1,60,2,5 seconds=150 rows=256 corners from=60
psx.exe BIOS CRASH.EXE    runs/crash     1300 cd=SEVEN tracks=$V pad=$(p crash)    args=0,36000 seconds=100 rows=256 corners from=50
psx.exe BIOS SPYRO.EXE    runs/spyro     1560 cd=SEVEN tracks=$V pad=$(p spyro)    args=0,36000 seconds=150 rows=256 corners from=320
psx.exe BIOS MEDIEVIL.EXE runs/medievil  1950 cd=SEVEN tracks=$V pad=$(p medievil) args=0,36000 seconds=170 rows=256 idle=2 corners from=180
psx.exe BIOS MAIN0.EXE    runs/tombi     3400 cd=SEVEN tracks=$V pad=$(p tombi)    args=0,36000 seconds=170 rows=256 corners from=1730
psx.exe BIOS T3DEMO.EXE   runs/tekken    3540 cd=SEVEN tracks=$V pad=$(p tekken)   args=0,36000 seconds=170 rows=480 idle=1 corners from=2130
psx.exe BIOS BUSTGROO.EXE runs/groove    5240 cd=SEVEN tracks=$V pad=$(p groove)   args=0,36000 seconds=240 rows=256 idle=2 corners from=2700
psx.exe BIOS KULA.EXE     runs/kula      2960 cd=SEVEN tracks=$V args=1,60 seconds=100 rows=256 corners from=300
psx.exe BIOS GTSTART.EXE  runs/gt        1700 cd=SEVEN tracks=$V args=1,60 seconds=150 rows=240 idle=2 corners from=230
```

For the sound run each again without `corners` and `rows`, with `spu`, into another directory, and put both together: `python tools/ps1ref/cd_sound.py SOUND_RUN DISC $T
runs/NAME/sound.bin`. Tomb Raider II and III play no music in their demo, only effects. Version 7's programs play
most of theirs from compressed files (XA); `cd_sound.py` decodes what the run has played of them.
