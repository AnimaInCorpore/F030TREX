# PlayStation programs on the Falcon: the translator and its runtime

`tools/ps1port` turns the machine code of a PlayStation program into C, compiles that for the 68030 and gives it what it expects around
it: the geometry unit, the graphics unit, the sound unit, the disc drive, the controller, timers, interrupts and as much of the BIOS as it
calls. So the program itself runs, with all its rules, and can be played. Seventeen demos of three discs do
([which, and how to start them](demo-one.md)). [OPTIMIZATION.md 1.5e](../OPTIMIZATION.md#15e-the-games-themselves-translated-2026-12-27) has what it
costs and why. Neither the programs, nor the C made from them, nor the discs or a BIOS are part of this repository.

| Part | File |
|---|---|
| MIPS to C | [`translate.py`](../tools/ps1port/translate.py) |
| BIOS, hardware, drive, geometry, graphics, sound, films (C, both machines) | [`runtime/`](../tools/ps1port/runtime) |
| Start, interrupts, registers, lists, pixels, mixing (68030), geometry and samples (DSP) | [`falcon/`](../tools/ps1port/falcon) |
| The Falcon's program | [`build.py`](../tools/ps1port/build.py) |
| The same on a PC, our renderer against the reference's graphics unit | [`port_host.cpp`](../tools/ps1port/port_host.cpp), [`build_host.sh`](../tools/ps1port/build_host.sh) |
| The original program and its translation with the same buttons | [`compare.py`](../tools/ps1port/compare.py) |
| The translation alone, step by step against the original | [`host.cpp`](../tools/ps1port/host.cpp) |
| Which function calls which in a trace of calls | [`calls.py`](../tools/ps1port/calls.py) |
| The geometry commands of `gte.c` against MAME's, with random values | [`gte_test.cpp`](../tools/ps1port/gte_test.cpp) |
| A run in Hatari | [`falcon_test.py`](../tools/ps1port/falcon_test.py), with `runtime/test.c` |
| Music | [`music.c`](../tools/ps1port/music.c) |
| All of it for the seventeen demos, from the disc to the Falcon | [`demos.py`](../tools/ps1port/demos.py) |

## The steps

For the seventeen demos `demos.py` does this by itself. For another one, everything below is done with MSYS2 and Python; `PROGRAM.EXE` and the disc's data track (2,352 bytes a sector) come from your own disc.

**On a Mac** (macOS 27, Apple's compiler, 2027-01-02) fourteen of them were built with `demos.py` as it is, but two of its tools have to be made by hand first, into `OUT/tools`; `demos.py` then leaves them alone until their sources change.
`psx.cpp`: its `wait` is also a function of macOS's headers, so a file that includes those (`sys/wait.h` among them), then says `#define wait wait_cycles` and includes `psx.cpp` is compiled instead, without `-static`, which macOS does not have.
`music.c`: `-Dfseeko64=fseeko`. `OUT/tools/gte.o` is made as on Windows.

1. **Trace.** The original runs in `tools/ps1ref/psx.exe` with the option `trace`. That leaves in the run's directory how often each instruction ran, where jumps through
   registers went, which instructions reach the hardware, and how addresses were aligned. Several runs are better than one: the
   translator merges them, and what no run has reached is translated carefully and slowly.
2. **Translate.** `python tools/ps1port/translate.py PROGRAM.EXE DIR/c TRACE...`. Look at the line "executed in the traces: ... not translated": it has to say 0, or only code that is skipped on
   purpose. [What else can be needed](#help-for-the-translator).
3. **Try it on the PC.** `bash tools/ps1port/build_host.sh DIR/c gte.o` makes `port_host.exe`, which runs the program on the runtime with the same
   drawing code and draws each surface as the DSP would. With `own=N` the reference's graphics unit draws the same lists, and `pages.txt` tells how many pixels are far
   off in every Nth picture. It writes `sectors.txt`, the sectors that the program has read. Its options are those of `psx.exe`, with the same `idle=` as the traces ([more](#options-of-port_host)).
   That says nothing about whether the program does the right thing: `compare.py` runs the original beside it, for every recorded run, and [that is needed](#traps).
4. **Build.** `python tools/ps1port/build.py dsp` once, then

```sh
python tools/ps1port/build.py NAME DIR/c DIR/falcon exe=PROGRAM.EXE disc=track01.bin tracks=0,... sectors=DIR/port/sectors.txt \
       files=FOLDER/ arguments=0,-1,4 music=NAME.mus,FIRST,SECTORS
```

   `DIR/falcon` gets `NAME.TOS` (a loader), `NAME.IMG` (the program), `NAME.DSC` (the files that it reads, whole) and `NAME.MUS`. All four go into one folder.
   Give whole game folders with `files=`: a file that no trace has read is missing otherwise. A `!` before a name leaves files out (films that are skipped).
   `streams=` is a list of compressed sound on the disc, `store=` the KB for textures. Build once without `-DTEST`, too: what only the test has is not missed before.
5. **Test.** With `-DTEST=seconds` the program ends by itself and leaves a report; `falcon_test.py DIR/falcon` runs it in the cycle-exact Hatari and
   writes pictures, times and a profile. Hatari needs `--mmu true` for the Falcon's bus errors.
   Also start the finished program and record its screen (`--avirecord true`): what a program shows without exchanging pictures is in no comparison.
   Use `--cpu-exact true --compatible true --data-cache true` for that as well. With `--cpu-exact false` and the other two not given, Bust-a-Groove stayed in its first menu in seven
   runs of seven and took no button, while the same program went on into the dance with the three set, as did two `-DTEST` builds (Hatari on a Mac, 2027-01-02; the cause is not known).
   The other thirteen of the two Demo One discs ran with those settings, too.

`music.c` makes a `.MUS` from the disc's audio track: 4 bits a sample at 8,195 Hz, one channel.

## The machine that the program sees

**Memory.** The original's 2 MB keep their addresses: `0x80010000` is the ST-RAM at `$10000`, as the 68030's upper eight address lines go nowhere on a
Falcon. Words lie in the 68030's order. So a word costs nothing extra; a half word is found at its address ^ 2, a byte at ^ 3. The translator
knows most alignments beforehand (`LH_AT0`, `LH_AT2` ...).

| Address | What |
|---|---|
| below `$10000` | TOS and the vectors. The program must not get here, see below |
| `$10000` to `$1FFFFF` | the program's memory. What TOS has there is swapped with a copy and comes back for every file access and at the end |
| `$200000` to `image_end` | translated program, runtime, the video memory (1 MB) |
| behind it, below `$800000` | sound: samples in bytes at full and half rate, marks, the ring that the DMA plays |
| `$800000` | the original's scratchpad (`0x1F800000`), 1 KB |
| `$800400` | textures as screen words, 2.5 MB (`store=`) |
| behind it | the disc's files, as much as fits, and the music |

The translation has to end below `$800000`. `build.py` tries three layouts until one fits: this one; the video memory behind the scratchpad; the sound's memory there, too. The longest is Gran Turismo's, 189,000 instructions
or 5.6 MB: only 2 MB remain for textures and little for the disc's files, which are then read in pieces while it runs.

**The lowest 64 KB** belong to the BIOS on a PlayStation, but programs go there. Four kinds of it were met, and each is led elsewhere (`machine_low` in `kernel.c`): the pointers from `0x100` on to threads and events;
the tables of the BIOS's functions, in which Sony's libraries patch its pad driver; the code that they copy to `0xDF80` for that (`ori $v0,$zero,0xdf80` is translated as a load of another address); and words that a program
keeps there. An address that is only known at run time is not caught: `port_host` says `WRITES low memory` for each, and a program is not ready before that is gone.

**Registers and calls.** Each function is a C function; its registers are local variables. What it takes and returns is found by following the
registers through the whole program. The original's stack pointer is A5 in all C (`-ffixed-a5`), so assembler that C calls has to keep it, and an
interrupt brings its own. A pointer to a function works because the first word of each function in the original's memory holds the address of its
translation.

**Code that comes and goes.** Most later programs load parts of themselves over others. A trace keeps the memory whenever that happens (a *stage*); where the words differ from stage to stage is an *area*. A function there is
translated once for each version. Whoever calls such an address without its version being certain calls `w_ADDRESS`, which looks at words of the code that lies there and goes to the right one, or to
`machine_lost`, which counts. The words are never the first two of a function: the Falcon keeps pointers there. A function of one or two
instructions has no other words, and two programs may have different ones at the same address; then words of the code around it decide, up to 4 KB away. If even those are alike the version is tried last, and `translate.py` names it
("not told from what else lies there"). Gran Turismo had such a pair: the wrong one gave the stack back 24 bytes higher, and all that followed went astray far from there.

Two versions are one if they are the same words *and* call the same ones, however far down (`part`, `reach`). What lies behind a switch counts whether it ran or not, with all that is called there. Tombi's areas showed why: the function that starts its hero is the same for all three,
a switch by the number of the area, and what the case of area 1 calls lies where area 0 has the middle of something else. The calls behind the switch were not followed, so both were taken for the same, and in areas 1 and 2 the wrong half of a function ran: no hero, no status display, and an event that was
solved at once. When all functions are known, `mixed` looks at each call once more: a function that stands for several stages must not call one that is another at one of them. Such calls, from cases that no trace has reached, are added, and the analysis begins anew. That made Tombi 393 KB longer and no other of the seventeen
different in what it does.

**Several programs in one.** Gran Turismo's three programs unpack themselves and start each other with the BIOS's Exec. `demos.py` lets the original unpack them, joins their traces as if they were stages, and
translates them together (`unpacked()`). Their images lie behind the disc's sectors in `NAME.DSC`; Exec loads the next one and starts it with an empty stack (`program_exec`, `machine_restart`).

**Assembler that keeps to no rules.** The renderers of some games (Crash Bandicoot 3, Gran Turismo) call through pointers and hand over any register. The translator finds these calls by what the code behind them reads (or is told with `--wide`), and lets all
registers go through memory there: a *wide* call. Its row in the table is remembered in the first word of the function that is called, or in the second.

**Threads.** Tombi has more than one of the BIOS's threads. Each gets a stack of the 68030's own; ChangeTh swaps them (`thread_switch` in `port.s`; fibres on the PC).

**Interrupts.** Timer C gives 200 ticks a second; every fourth is a vertical blank (PAL). Interrupts are delivered with the tick or at the end of the
register access that caused them, on a stack of their own (HookEntryInt's, if the program sets one).

- **They may not eat the program.** What a game does with each blank (music, its pad driver) can take longer here than a blank. Crash Bandicoot came to its pictures in a tenth of the time. So the program gets twice as long
  as its interrupts (`SHARE`), and blanks are left out while it is owed more than 40 ms.
- **A program that only waits is owed nothing.** Then the next interrupt is what it waits for. The translator marks such loops (`WAITS()`): short ones that only look at fixed places in memory. Those that do more meanwhile have to be named: Tekken 3 draws
  random numbers (`--waits`).
- **An interrupt that takes longer than 40 ms is a part of the game.** Tekken 3 draws its pictures in a timer's event. Such an event is not repeated for the time it took, and only 40 ms of it are owed. Before that rule it drew each picture up to 77 times.
- **Timers** that a program has set to a period interrupt as often as they would have; what is late is made up for, up to 256 of them. `-DCLOCKS=n` limits how much of such a clock one picture may see, for a game that measures
  its steps by it: Crash gets 123 of its 1,000 a second.
- The counter of lines stands still while nobody waits for it, so that a program that measures its own drawing with it does not conclude that it is late and leave things out.

**The drive.** It gives the next sector when the program has taken the last one, or has not touched it for a while. A 68030 may take longer over a
sector than a real drive would wait. A sector counts as taken after 24 + 2,048 bytes. Its patience, 60 ms, begins when the program has acknowledged the interrupt: a piece from the hard disk, or an interrupt that has to wait, takes so long that it would be over by then. The first sector of a reading does not come before the program has had 20 ms for itself (`program_had`, `CD_EARLY`; after a second it comes anyway), see [Traps](#traps). In the 150 sectors before a track GetlocP answers with index 0
and a time that counts down: Tomb Raider's music player waits for exactly that. `-DPATIENCE=24` lets a sector wait for so many ticks; Toshinden needs it, since it
reads on without taking everything. What fits into memory is read at the start, the rest in pieces of 64 sectors; each piece costs a fifth of a second, as TOS has
to come back for it. Sony's CdReadSync starts over when a reading takes longer than 1,200 blanks; the translator raises that limit.

**Compressed sound** (XA) is not decoded on the Falcon. `demos.py` decodes the files with it beforehand, all channels, into `NAME.MUS` and a table of what lay where. When the program plays such a file, the drive runs in real time and the clock's interrupt plays
what belongs to the sector (`sound_stream`). A program that waits for the end of a speech, or for a sector of it, gets both at the right time.

**Films** (MDEC, `mdec.c`) are decoded as the original's unit does it, to 4, 8, 15 and 24 bits. Gran Turismo unpacks its titles with it, and that works, at more than a second for each. Real films would be a slide show
without their sound, so they are left out: where a program plays one, `--word` changes the call or the button that ends it.

**The controller.** Programs with a driver of their own talk to it byte by byte and measure its acknowledge with timer 2. It acknowledges after a few
looks at the port, after its byte has been read, or with the next tick, whichever comes first. While a controller is selected, timer 2 counts looks.

**Geometry.** Transforms (RTPS, RTPT) and lights (NCS to NCDT) go to the DSP, which has nothing else to do while the program computes. The 68030 fetches
results as late as it can (`gte_stale`). NCLIP, AVSZ3, AVSZ4, MVMVA and GPF are short assembler (`gte_short.s`) that works in 32 bits; where a sum does not fit, the C version
begins anew with 64. In Hatari NCLIP takes 17 us instead of 31 and MVMVA 79 us instead of 155. Everything else is C. Results are the original's bit for bit, but the flags after a light are always 0. No program
here uses them: Toshinden's library copies them after two of the lights into a register that nothing reads.

**Pictures.** The graphics unit's commands become surfaces for the DSP's span renderer, near ones first, as in Ridge Racer's drive. A picture is 256x256, of which the
screen shows 240 or 256 lines; pictures with 320 to 640 columns are drawn with 256.

- Textures are unpacked to screen words with their palette and light, into a store that forgets the oldest ones. A surface that is so small that it
  shows one texel in two, four or eight gets a texture reduced as much.
- Light that changes across a textured surface goes in steps of 8x8 texels, each in one of 32 levels. It becomes its mean where the surface is
  smaller than 600 pixels, its corners differ by less than two levels, or its texture is reduced, mixed or not a rectangle.
- What mixes with the picture behind it is drawn by the 68030 at the end, far to near. Whether a texel mixes is a bit of its colour: a texture with more than a sixteenth of either kind is drawn twice, the opaque
  texels by the DSP and the others by the 68030. Colours that change across such a surface are followed from 64 pixels on, those of an opaque one without a texture from 400 on.
- Of each texel's column the DSP looks a little to the right of the middle, as 256 columns stand for 320 to 640: far enough that a sprite's first column is not the one before it, and not so far that its last is the one behind it (`skew` in `aim_at`).
- A copy of the video memory onto itself does nothing. Tekken 3 begins each list with one of 1 MB, probably to wait.
- Texture windows (GP0 E2) are unpacked as what repeats, once, and copied.
- The original leaves out triangles wider than 1,023 or higher than 511 pixels, and each half of a surface with four corners by itself.
- Pictures with 480 lines are drawn with half the height (Tekken 3's menus). Those with 24 bits a pixel are only loaded and shown.
- While the program has the display switched off (GP1 03), the last picture stays instead of black. Programs load titles and change the mode meanwhile.
- A rectangle that goes past column or row 255 of its texture begins there anew. It is drawn in as many parts (the wall behind Bust-a-Groove's menus).
- A list that comes back to one of its own packets never ends. Tekken 3 makes such ones when much flies about, on the original as well: its DMA goes round until the program begins a new list. Here the first time that a list fills the DSP's, and
  after 16,384 commands, 65,536 polygons or a quarter to half a million empty packets, something looks for that, and the list then ends where it would begin anew (`mend` in `gpu.c`).
- Not there: dithering and the mask bit.

**Sound.** The unit's 24 voices with envelopes; samples are decoded when the program sends them. The four loudest notes are mixed at 8,195 Hz in one channel, in
pieces of 15.6 ms, by the clock's interrupt, so slow pictures do not stop it. The disc's music comes from `NAME.MUS`. Not there: stereo, echo, noise, voices that bend each
other, volumes that move by themselves. `-DSOUND_KEPT` keeps the unit's own 512 KB as well, for programs that put other things there and read them back (Gran Turismo).

## Steps without a picture

Some programs move one step per picture, however late they are, so on the Falcon they run in slow motion. `translate.py --skip STEP,FUNCTION,...` helps: STEP is a
function that is called once per step, after its picture was sent; the others only draw. In all but every nth step those return at once, and the list of polygons that is left
is only read for what changes settings or loads textures. Such a step costs the game's own logic and nothing else.

- `STEPS=n` in `build.py`'s `-D` options (and `options=` in `demos.py`) is how many steps go into one picture; F1 to F10 change it while the program runs.
- `STEP/STEP` names another one for other parts of the program: Kula's menu goes round without the function that its game calls. STEP belongs behind the last list of a picture and before the first function that
  builds the next one, for the choice that is made there holds from one to the other.
- A `+` before a function means: leave it out as well, but a step is complete without it (Toshinden's shortens the list, and every loop calls it).
- A `-` before a function means: it is called after STEP, but the list that it sends belongs to the picture before. Kula sends one more for the finished picture when the next one is built already.
- A program without `--skip` still makes its lists, but only every nth is drawn. That saves the drawing, not what the program itself does for it. A step is then what lies between two pictures.
- A list that sets no drawing window and clears nothing is not a picture, it only loads something. Bust-a-Groove sends such ones for its fire between a finished picture and the change of the display. They must not mark that picture as left out: only a quarter
  of the drawn ones was ever seen.
- A step in which no drawing function was called is shown always, so titles, menus and loading screens are complete.
- What is drawn beside the pictures is drawn in every step. MediEvil makes its darker palettes that way.
- What a function returns besides v0 and v1 is lost when it is left out, and registers that it only passes on come back as they were. The translator stops if a register is among the lost ones that has to survive a call.
- A picture that was left out counts as a copy of the one on the screen, since programs read the last picture back: Toshinden darkens it for its fade. Where a program looks at up to 64 pixels, only these are fetched and
  not the whole picture: Kula takes the colour of its ball from sixteen single ones a step.

**How to find the functions.** `tree` in `psx.exe` shows which functions make the lists and what each one costs. `skip=` leaves candidates out in the original, and the pictures of the full
steps have to stay the same as before. Then the same with the translation: `port_host.exe ... steps=n`, against a run with `steps=1`. What looked like drawing and was not, and what went wrong otherwise:

- **The camera and the skeleton.** Toshinden's 80187e24, 801777d0, 8017fdc0 and 8019305c are called by the drawing part, but the game uses what they compute.
- **Part of a drawing function that is none.** Tombi's 80051f50 draws the landscape and moves it and the camera; only the four that it calls for the drawing may be left out. Crash's 80047e5c tells the loader of textures what it needs.
- **A STEP that an interrupt calls as well.** Bust-a-Groove's reader of the pad looked right, once in a step; its vertical blank calls it, too, and the choice changed in the middle of a picture. Its five loops, each called once per step, are STEP now.
- **The same picture drawn again and again.** Tekken 3 sends its list anew with each of its timer's interrupts until the next step is ready, once for each field of its 480 lines on the original. Here each time took a second, so there were seven in a step. The Falcon's page
  has all lines after the first; one changed instruction (`--word`) leaves out the others. `-DTEST_TRACE` shows it, as does a report with more pictures than steps.
- **Steps that go by a clock** do not meet again. Then each picture is compared with the nearest one of the full run, not with that of the same number.
- **The clock.** Steps get shorter, and programs that measure time go another way. Compare with `even=5` (each step takes at least five blanks, in both runs).
- **Lists behind the step.** A picture that shows only a part, or an old one again, has a list that got the choice of the wrong step. `TRACE=from,to` (environment) prints each STEP, LIST and SHOW with the choice in force.
- **Values that nobody set.** NBA computes a direction with a word of the stack that it never writes. The drawing functions leave something there, so without them the game goes on differently from picture 217 on, though not
  wrongly. For such a case `STEPS_RAM=from,to` (environment) keeps the program's memory after each step, and `ALWAYS=address,...` calls functions again one by one, until the first difference is found.

## Keys

| Key | Button |
|---|---|
| Arrows, joystick in port 1 | D-pad |
| Space or X, joystick's button | Cross |
| Control or Z | Square |
| Alternate or C | Circle |
| Left Shift or S | Triangle |
| Q, W | L1, R1 |
| 1, 2 | L2, R2 |
| Return, Enter | Start |
| Tab | Select |
| F1 to F10 | 1 to 10 steps of the game in one picture ([how much that helps](#steps-without-a-picture)) |
| M | Sound off and on |
| Esc | Quit |

Programs look at the controller once a step, which may be every two seconds here. So a short press counts until the program has made two more pictures (`lasting` in
`runtime/main.c`); a key that is held counts until it is let go. The picture answers one or two pictures later.

## Help for the translator

Most programs need none of this. Each of these came from one that did:

| Option of `translate.py` | For |
|---|---|
| `--entry ADDRESS` | a function that nothing visible calls |
| `--word ADDRESS=WORD` | one instruction changed. `--word ADDRESS/OLD=WORD` for code that comes and goes: only where it is `OLD` |
| `--switch JUMP=TABLE,N` | a jump through a register that goes to one of N places in a table |
| `--wide CALL,WORD` | a call that hands over all registers, and the word that begins such functions. All that have it are translated, also those that no trace has reached: Crash's level has 262, and 111 of them did not run in three traces |
| `--waits ADDRESS,...` | where loops begin that do nothing but wait for an interrupt, though it does not look so |
| `--skip STEP,FUNCTION,...` | [steps without a picture](#steps-without-a-picture) |

What it finds by itself, and what to look for where a program goes wrong:

- **Branches with a link** (`bal`) are calls or jumps within a function; it looks at whether the return address is used.
- **A second set of globals.** Some functions load GP themselves (libraries, the renderers above). Functions that are called through pointers get it handed over.
- **Functions that return past their caller**: they become a part of each that calls them.
- **Alignment.** `LH_AT0` and the like are used where the last two bits of an address are proven, never because all addresses in the trace had the same ones. `whole_words()` follows every value: a pointer through which the program reads or writes a
  whole word lies on one; so does what it was made from, what is made from it by a known distance, and what a caller hands over for it. Where several values meet, all must be known and agree. A pointer that goes on by single bytes, or that the
  program tests itself (`andi 3`), proves nothing; neither does a function that reads a word or something smaller at the same place, as its caller says. Counting examples was the first rule, and wrong: Loaded reads a table of half words at even places in all recorded runs, at odd ones with other buttons, and got the wrong neighbour. `port_host.exe`
  says each place where a claim is wrong once ("is not at 0 of 4"): play it with other buttons than the traces and look for that. What has no proof costs a look at the address, about 1 us.
- **Registers saved in the scratchpad** by assembler count as saved registers.
- **Jumps in an area** are kept with their stage. Without that a switch gets its targets from another program.
- **A buffer that runs full.** Gran Turismo unpacks its files while they come, by way of 16 sectors. The drive is faster than the 68030, the buffer runs full, and the program begins the file anew, here for ever. Four `--word`s let it stop one sector earlier and go
  on when there is room. `DRIVE=1` (below) shows such a thing: the same sectors over and over.
- **The end of the program.** The part that gives its stack and return address back to the one that has started it becomes `machine_exit()`, if it loads both from fixed places that it has not written itself: Toshinden has a function that only keeps its own stack pointer in the scratchpad, and ended when a fight began. A demo of a disc with a menu often has a limit for that, counted in blanks: Gran Turismo
  went back after 1,500 without a button, less than its loading takes on a 68030. Two `--word`s lift it.

## Options of port_host

| Option | What it does |
|---|---|
| `own=n` | draws every nth picture with our renderer, too, and compares it with the reference's graphics unit, both from the lists of the translated program (`pages.txt`: far off in percent; `pages.bin`: both). Not a comparison with the original program |
| `idle=n` | n blanks without a new picture count as one: buttons and comparisons go by the number of the picture, and later games stand still for long. The same n as in the trace, or both count differently |
| `padat=ADDRESS:PICTURE:N` | also in `psx.exe`: from that picture on the buttons come when the program's own counter at ADDRESS, plus N, says so. So both sides get them at the same moment of the game, whatever they were late with |
| `slow=n` | the machine is n times slower: finds what only goes wrong on the Falcon, since there every timeout is near |
| `steps=n` | every nth step is drawn |
| `streams=FILE` | the list of compressed sound, as for `build.py` |
| `others=START:EXE,...` | programs that this one starts |

`CALLS=n` (environment) prints the last n functions entered when something is wrong, `TRACE=from,to` what the graphics unit was told in these pictures, `DRIVE=1` writes the drive's commands and where each sector went to `drive.txt`. `host.cpp` checks single functions: `check` runs each twice, as MIPS and as C, from the same state, and compares registers, memory and geometry unit;
`at RAM.BIN ADDRESS A0...` does it for one of them on a memory that was kept.

## Options for tests

`build.py ... -DTEST=seconds` with any of these:

| Option | What it does |
|---|---|
| `-DTEST_FROM=n -DTEST_EVERY=n -DTEST_PAGES=n` | which pictures are kept, and how many |
| `-DTEST_PAD=tenths,buttons,...` | buttons from a time on, in tenths of a second, as the original's bits: 1 select, 8 start, 0x10 up, 0x20 right, 0x40 down, 0x80 left, 0x100 to 0x800 L2 R2 L1 R1, 0x1000 triangle, 0x2000 circle, 0x4000 cross, 0x8000 square; and 0x10000 the key M, 0x20000 Esc |
| `-DTEST_PAD_PICTURES` | the first number of each pair in `TEST_PAD` is a picture, not a time: the buttons of a trace at the same pictures |
| `-DTEST_SOUND=from,seconds` | keeps what the mixer has made |
| `-DTEST_LISTS` | each polygon by the assembler and by the C, and compares them |
| `-DTEST_PIXELS`, `-DTEST_GTE=cases`, `-DTEST_MIX` | the pixel loops, the DSP's geometry and its sample decoder against the C |
| `-DTEST_PASS=lists` | the ways past what is not drawn (`list_pass`, `list_skip`) against plain C, over random lists and over three without an end |
| `-DTEST_TRACE=from,to` | each STEP, list, page left out and change of the display between these steps, with its tick: the Falcon's `TRACE=` |
| `-DTEST_VRAM`, `-DTEST_PEEK=address,...`, `-DTEST_ENTER` | the video memory, words of the program's memory, the last functions entered |
| `-DTEST_ENTER=3` | every function with the program's stack pointer, and the pointer after each call, up to the first unknown call: finds a function that gives the stack back at another place |
| `-DTEST_WATCH=address,...`, `-DTEST_WATCH_FROM=seconds` | when these words of the program's memory change, to what, and in which functions |
| `-DTEST_DMA=mask` | the last 4,096 transfers of these channels (8: the disc's) with address, words and sector, in `TEST.DMA`; to be compared with `DRIVE=1` on the PC |
| `-DTEST_LATE=ticks` | so many 1/200 s go by after each command to read, before the program goes on; with `-DTEST_HASTY` the drive does not wait for it |
| `-DTEST_SHIFT=n` | the program begins n x 100 us later: where the clock's interrupt falls is chance on a real machine, and always the same in an emulator |
| `-DTEST_GUARD` | the memory behind the program's two megabytes gives a bus error. On the original that is the same memory once more, here it is our own code: without this, a pointer that runs away ends the processor long after the cause |
| `-DTEST_PROFILE=seconds` | when the profile begins; its buffer holds 164 s, so without this a long run shows only its beginning |
| `-DTEST_SILENCE`, `-DTEST_MUTE` | without the sound's playback, without its mixing |
| `-DTEST_KEYS` | when the program saw which buttons |
| `-DTEST_BLIND=n` | after n lists nothing is drawn any more: how long the program itself takes |

`-DSOUND_FRAMES=n` and `-DSOUND_NOTES=n` set the sound's rate (49,170 Hz / n) and how many notes are mixed.

`TEST_PAGES` pictures take 128 KB each from the memory for the disc's files, eight if nothing is said. A long program then has sectors missing that it would not miss without the test (`state.txt` says how many): use 2.

Each report also says from where a function was called that is not translated, which code was no longer what the program began with (`TEST.COD`, compared with the program file), and what the graphics unit did with the display.

A run that uses no processor time any more is ended with "the 68030 stands still": a fault while it dealt with a fault halts it, and Hatari then waits for an answer to a window that nobody sees.

## Against the original

`python tools/ps1port/compare.py DISC BIOS NAME out=DIR run=K sheet=FILE.png` plays one of `demos.py`'s runs on the original and on the translation. It says from which picture to which both send the same numbers of surfaces and texels, and puts some pictures of both above each other.
All seventeen, 2026-12-28:

- **The same throughout**: WipEout (1,401 pictures) and Destruction Derby (1,951), with clock, points and damage. Loaded for 2,861, Tomb Raider for 1,166, then a few pictures' difference and the same again up to 2,900.
- **The same apart from the pictures that loading takes** (ours loads faster): Kula World, MediEvil, Bust-a-Groove, Tombi in each of its ten parts.
- **The same at first, then apart**, after 100 to 1,200 pictures, as buttons and loading times meet the game at other moments: Light, Tomb Raider II and III, Spyro, Total NBA, Toshinden, Tekken 3, Crash, Gran Turismo. From there on six pictures of each were looked at: the same places, rules, clocks and menus.
  Toshinden's fight went another way at first. With the buttons at the same moment of the game (`padat`) and the machine two or three times slower, it draws 2,440 random numbers in 680 steps where the original draws 2,437; as fast as a PC, 1,368. The opponent looks at a timer of the hardware.

## Traps

Found while this was built, and worth knowing for any program made with these tools:

- **A comparison may compare the wrong thing.** For days `own=N` was taken for one with the original. But it draws the lists of the translated program twice, with our renderer and with the reference's: that finds a wrong pixel, never a wrong program. Tombi without its hero passed every run that way. Only the original beside it shows that (`compare.py`).
- **A test can hide a fault.** The threads' assembler was exported within `ifd TEST`. Every measured run was right, and no finished program could be linked.
- **The drive's patience begins with the program's answer.** A sector waits 60 ms for the program, then the next one takes its place. That was counted from the moment it was offered; but the interrupt itself may come later than that here, and then the sector
  was gone before the program had looked. Most programs compare the sector's number and read again. Tombi does not: a part of it came to lie one sector too low, with wrong colours at first, and a halted processor minutes later.
- **A drive can also be too fast.** Sony's CdRead gives the command and then says how many sectors are still to come. If the only one is there already, that is 0, and it takes that for a failure: it reads again, without a place, so from where the head is by then, two sectors
  further on. The original's drive needs 12 ms at the least, the time of 400,000 instructions; ours came after 30 ms, which an interrupt and a piece from the hard disk can use up between them. Tombi then took a wrong sector for its table of files and stayed black, in one run of dozens.
  `-DTEST_LATE=8` makes 40 ms go by after every command to read: with the old rule Tombi, Tomb Raider, Bust-a-Groove and Kula World fail each time, with the new one none of the seventeen does. `read on` in `state.txt` counts such readings.
- **The linker's `SUBALIGN` beats every alignment**, that of the assembler's sections and `ALIGN` on the section itself. The MMU's table was at any multiple of four. The 68030 ignores the pointer's lowest four bits, so it took up to three words of
  the code before it for a part of the table, and as soon as a program read an address there, it set the "used" bit in them: `rts` became an illegal instruction, once in ten minutes. The script now aligns the place itself and asserts it.
- **A section without contents is discarded**, and with it the place it would have had. What was meant to begin behind it began on the program's own data.
- **`objdump` shows wrong instructions** without `-m m68k:68030`.
- **GCC 15.2 gives up with an error of its own** in some long functions; `build.py` tries again with fewer optimizations.
- **GCC 15.2 for m68k miscounts an address register** in `move.l (a0)+,(0,a0,d1.l)`: it means the value before the increment, the 68030 takes the one after.
  `build.py` looks for this in every object and compiles such a file again with `-fno-auto-inc-dec`.
- **TOS takes the keyboard along whenever it reads a file.** Whoever pressed a key while a level was loading had no keyboard afterwards: a byte had come while interrupts were off, the MFP sees only the edge of
  the ACIA's line, and there was no second one. Nor did the program hear of keys that were let go meanwhile. Now the vector at `$118` is the program's own even
  while TOS is alive, low memory is swapped with that one interrupt on, and the clock looks at the ACIA as well. The mouse is switched off.
- **A test that sets the buttons behind the keyboard does not test the keyboard.** That fault passed all runs with `TEST_PAD`. `-DTEST_KEYS` writes what the program gets to see into `test/state.txt`
  (tenths of a second and buttons); send real keys to Hatari's window, also while it loads.
- **The comparison on the PC is too fast.** There each step of a fade is a picture; on the Falcon up to 60 fall into one, and their surfaces wait in one list, even across a load. Show only every nth step on the PC, with several n:
  two of three faults in Loaded's titles were there as well, where they can be traced. The third was the DSP's: look at recordings of the finished programs, too.
- **`volatile` does not make `x |= y` one instruction.** Whatever an interrupt changes as well needs `or.l` and `and.l` to memory by hand (`STAT_SET`, `WRITE_SET`).
- **`-malign-int` changes the layout** of what assembler and C share. It is not used here.
- **vasm accepts unknown local labels** silently; only the linker finds them.
- **Code outside the 256-byte cache costs as much as what it does**: 16 bits per bus cycle. Short code beats clever code (`lists.s`, `regs.s`).
- **Look at how many places the translator knows** ("half words and bytes: ... at places known"). A recording without counts still gives a right program, with the careful
  access everywhere: Toshinden's fight took 10 to 15 % longer.
- **A missed read of a byte or a word fetches a whole long** when the data cache is on.
- **Hatari's profile never shows an interrupt that is always due at the same phase as the sampler.** The mixer's cost comes from its own timer (`sound:` in the report).
- `$FFFF8901` holds bits of playback and of recording. Change it only with interrupts off, or in one instruction.
