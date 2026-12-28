#!/usr/bin/env python3
"""The playable demos of three PlayStation discs for the Falcon, from your own copies of them (docs/demo-one.md).

    demos.py DISC BIOS [NAME ...] [out=DIRECTORY] [-DNAME ...]

DISC is an image with all tracks and 2352 bytes a sector (.bin, .img), or a .cue whose files are put together; BIOS a PlayStation's
(SCPH-5501.BIN was used).  Without a NAME all that the disc has: see DEMOS below.  -D options go to build.py.
For each, the original runs with prepared buttons, its code is translated with what that shows, and
DIRECTORY/NAME gets NAME.TOS, .IMG, .DSC and .MUS, which belong into one folder on the Falcon.  DIRECTORY is blender/films/games
if nothing else is said, which git ignores; nothing of what this writes may enter the repository.

Needs gcc, g++ and m68k-atari-mintelf-gcc (MSYS2 on Windows), DOSBox for the DSP program ($DOSBOX) and vasm from `make`.
"""

import hashlib
import os
import random
import re
import shutil
import struct
import subprocess
import sys
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as Demo

import build

HERE, ROOT = build.HERE, build.ROOT
ENV = dict(build.ENV, PYTHONUTF8="1")
if os.name == "nt":
    ENV["PATH"] = r"C:\msys64\ucrt64\bin;" + ENV["PATH"]
SELECT, START, UP, RIGHT, DOWN, LEFT, L2, R2, L1, R1, TRIANGLE, CIRCLE, CROSS, SQUARE = 1, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768


def plan(steps):
    return ",".join("%d:%x" % s for s in steps)


def wheel(frames, seed):
    """Menus, then the accelerator held and everything else at random"""
    r, steps, f = random.Random(seed), [], 30
    while f < 200:
        steps += [(f, CROSS), (f + 4, 0)]
        f += 25
    while f < frames:
        b = CROSS if r.random() < .85 else 0
        b |= r.choice([0, 0, LEFT, RIGHT, LEFT, RIGHT, UP, DOWN])
        if r.random() < .25:
            b |= r.choice([TRIANGLE, CIRCLE, SQUARE, L2, R2, L1, R1])
        steps.append((f, b))
        f += r.randint(8, 40)
    return plan(steps)


def lara(frames, seed, first, menus):
    """MENUS presses of Start and cross from picture FIRST on, then all that Lara can do, with a look into the inventory now and then"""
    r, steps, f = random.Random(seed), [], first
    for _ in range(menus):
        steps += [(f, START), (f + 5, 0), (f + 35, CROSS), (f + 40, 0)]
        f += 70
    while f < frames:
        b = r.choice([UP, UP, UP, DOWN, LEFT, RIGHT, UP | LEFT, UP | RIGHT, 0])
        for m, p in ((SQUARE, .25), (CROSS, .2), (TRIANGLE, .08), (CIRCLE, .08), (R1, .1), (L1, .05), (L2, .05), (R2, .05)):
            b |= m if r.random() < p else 0
        steps.append((f, b))
        f += r.randint(5, 45)
        if r.random() < .02:
            steps += [(f + n, k) for n, k in ((0, 0), (2, START), (7, 0), (50, RIGHT), (55, 0), (90, CROSS), (95, 0), (140, TRIANGLE), (145, 0), (180, TRIANGLE), (185, 0), (220, START), (225, 0))]
            f += 260
    return plan(steps)


def kept(name):
    return ",".join((HERE / "pads" / (name + ".txt")).read_text().split())


WAYS = UP, UP, UP, RIGHT, LEFT, DOWN, UP | RIGHT, UP | LEFT, DOWN | RIGHT, DOWN | LEFT, 0
PRESSES = (CROSS, .3), (SQUARE, .25), (CIRCLE, .15), (TRIANGLE, .15), (L1, .05), (R1, .05), (L2, .04), (R2, .04)
JUMPS = (CROSS, .4), (SQUARE, .2), (CIRCLE, .1)


def roam(name, until, frames, seed, menus=.01, ways=WAYS, presses=PRESSES):
    """The kept buttons of NAME up to picture UNTIL, then anything a player may do, with Start and cross for a share of MENUS"""
    steps = [(int(f), int(b, 16)) for f, b in (s.split(":") for s in (kept(name).split(",") if name else []))]
    r, steps, f = random.Random(seed), [s for s in steps if s[0] < until], until
    while f < frames:
        if r.random() < menus:
            steps += [(f, START), (f + 5, 0), (f + 40, r.choice([CROSS, DOWN, UP, CROSS])), (f + 45, 0), (f + 80, CROSS), (f + 85, 0)]
            f += 120
            continue
        b = r.choice(ways)
        for m, p in presses:
            b |= m if r.random() < p else 0
        steps.append((f, b))
        f += r.randint(3, 30)
        if r.random() < .5:
            steps.append((f, 0))
            f += r.randint(2, 8)
    return plan(steps)


def race(name, until, frames, seed):
    """The kept buttons of NAME up to picture UNTIL, then wheel()'s"""
    return ",".join([s for s in kept(name).split(",") if int(s.split(":")[0]) < until] + [s for s in wheel(frames, seed).split(",") if int(s.split(":")[0]) >= until])


TOMB = "600:10,700:0,720:20,740:0,760:10,800:4010,830:0,850:80,880:0,900:40,930:0,950:8000,970:0,1000:1000,1030:4000,1060:0,1100:100,1120:0,1150:10,1300:0,1320:2000,1360:0,1400:8010,1450:0,1500:1,1520:0,1560:40,1580:0,1600:4000,1620:0,1700:1,1720:0,1800:8,1820:0,1900:8,1920:0,2000:410,2100:0,2150:810,2200:0,2250:200,2300:0"
MENUS = "710:8,715:0,730:40,735:0,760:10,765:0,780:%s,785:0,800:%s,805:0,830:4000,900:4080,960:4000,1100:1,1105:0,1110:4000"
BALL = "100:8,104:0,140:10,144:0,160:4000,164:0,180:20,240:80,300:10,360:40,420:8,424:0,450:40,454:0,480:40,484:0,510:4000,514:0,600:8,604:0,620:40,624:0,640:40,644:0,660:40,664:0,680:4000,684:0,720:20,800:10,900:8,904:0,930:4000,934:0"
FIGHT = kept("toshinden")
RANDOM_FIGHT = FIGHT + "," + ",".join(s for s in wheel(3500, 8).split(",") if int(s.split(":")[0]) > 2540)

# Each disc's first sectors of its tracks and its end.
# exe: on the disc.  sha: how its SHA-256 begins.  files: folders that go along whole.  arguments: what the disc's menu gives the program for a player.
# music: first sector, sectors; or sound: files with compressed sound.  films: files that the Falcon does without, as it could not
# show what is in them, or that were read by accident.  runs: pictures, arguments, buttons, more for psx.exe.  translate: more for translate.py.
# skip: a function that is called once per step after its picture was sent, and those that only draw (translate.py).  STEPS: so many
# steps for one picture, as many as take about a third of the pictures away at most
DISCS = {
    "Demo One, 1995 (SCES-00048)": "0,80472,94949,101152,121819,127919,152213,156281,164142",
    "Tomb Raider Trilogy demo disc (Europe)": "0,47386,57979,72872,86447",
    "Demo One, Version 7 (PBPX-95008)": "0,283156"}
ONE, TRILOGY, SEVEN = DISCS
DEMOS = {
    "wipeout": Demo(disc=ONE, exe="W/WIPEOUT.EXE", sha="ef711faf", files="W/", arguments="0,-1,4", music=(101026, 20793), options=["STEPS=3"], skip="800633a4,800350f8,800358c8,800323ac,80036ffc", runs=[
        (1600, "1,60,4", "", ""), (1500, "0,-1,4", wheel(1500, 1), ""), (1500, "0,-1,4", wheel(700, 5) + "," + MENUS % ("4000", "8"), "")]),
    "derby": Demo(disc=ONE, exe="DDDEMO/DEMOLISH.EXE", sha="9aa18b87", files="DD/,DDDEMO/", arguments="0,-1,6,7", music=(127801, 28480), options=["STEPS=3"], skip="80037b30,8003d1e0,8003b44c,80099024,8003f8d0,8009d998", runs=[
        (2100, "1,60,6,6", "", ""), (2000, "0,-1,6,7", wheel(2000, 2), ""), (1500, "0,-1,6,7", wheel(700, 6) + "," + MENUS % ("8", "4000"), "")]),
    "nba": Demo(disc=ONE, exe="BASKET/BASKET.EXE", sha="2ecb4799", files="BASKET", arguments="0,-1,8", music=(156225, 7917), options=["STEPS=6"], skip="80031e84,8001b900,8001a3cc", runs=[
        (1500, "1,60,8", "", ""), (1500, "0,-1,8", wheel(1500, 3) + ",1520:0", ""), (1500, "0,-1,8", BALL, "")]),
    "light": Demo(disc=ONE, exe="LIGHT/LIGHT.EXE", sha="bf6bb1c9", files="LIGHT", arguments="1,36000,8", music=(156225, 7917), options=["STEPS=3"], skip="8003cd88,80040870,80040f54,80040df0,80040cf8", runs=[
        (2200, "1,60,8", "", ""), (2000, "1,36000,8", wheel(2000, 4), "")]),
    "toshinden": Demo(disc=ONE, exe="TOSIN/TOSIN.EXE", sha="3f8114f3", files="TOSIN", arguments="", music=(80400, 14549), options=["PATIENCE=24", "STEPS=4"], skip="80195680,80193794,80193400,+801774e8", runs=[
        (2540, "", FIGHT, ""), (3500, "", RANDOM_FIGHT, "")]),
    "loaded": Demo(disc=ONE, exe="LOADED/LOADED.EXE", sha="a527ed3a", files="LOADED", arguments="0,-1,5", music=(121800, 6119), runs=[
        (4700, "0,300,5", kept("loaded"), "seconds=300")]),
    "tr1": Demo(disc=TRILOGY, exe="TOMB.EXE", sha="cf880d77", files="TOMBRAID", arguments="0,36000,2,5", music=(47325, 39122), runs=[
        (1400, "", "", "seconds=130 rows=256"), (3000, "0,36000,2,5", lara(3000, 1, 200, 1), "seconds=250 rows=256")]),
    "tr2": Demo(disc=TRILOGY, exe="TOMB2/PALFINAL.EXE", sha="8fa68ae1", files="TOMB2", arguments="0,36000,2,5", runs=[
        (1600, "", "", "seconds=130 rows=256"), (4500, "0,300,2,5", TOMB, "seconds=140"), (3600, "0,36000,2,5", lara(3600, 2, 470, 0), "seconds=250 rows=256")]),
    "tr3": Demo(disc=TRILOGY, exe="TOMB3/MAIN.EXE", sha="7fc5d052", files="TOMB3/", arguments="0,36000,2,5", runs=[
        (2600, "", "", "seconds=130 rows=256"), (4500, "0,300,2,5", TOMB, "seconds=140"), (3600, "0,36000,2,5", lara(3600, 3, 470, 0), "seconds=250 rows=256")]),
    "kula": Demo(disc=SEVEN, exe="KULA/KULA.EXE", sha="cc88fa57", files="KULA/KULA.GGI,KULA/KULA.PAK,KULA/KULA.SFX,KULA/KULA.TGI,KULA/KULA_PIC", arguments="0,36000", sound="KULA/KULA.XA", skip="8003a4bc/8003b130,8002e628,8002ede0,-8005954c", options=["STEPS=4"], runs=[
        (2960, "1,60", "", "seconds=100"), (2100, "0,36000", kept("kula"), "seconds=100 idle=4")]),
    # its clock runs at 1000 Hz, and no picture lasts longer than 123 of it for the game
    "crash": Demo(disc=SEVEN, exe="S0/CRASH.EXE", sha="bef09b38", files="S0/", arguments="0,36000", options=["CLOCKS=123", "STEPS=3"], translate="--switch 8003fe28=80063720,82 --wide 8004086c,49be0be0", skip="80019c80,80046330,80023e28", runs=[
        (1300, "0,36000", kept("crash"), "seconds=100"), (4000, "0,36000", roam("crash", 90, 4000, 1), "seconds=200"), (2500, "1,60", "", "seconds=150")]),
    "spyro": Demo(disc=SEVEN, exe="SPYRO/SPYRO.EXE", sha="a71620c4", files="SPYRO/DEMO.DAT,SPYRO/FEATURE.DAT,SPYRO/WAD.WAD", arguments="0,36000", sound="SPYRO/DEMO.STR", translate="--word 8005dd80=3c048020", skip="800396a8,8002168c,80033084,80054b18", options=["STEPS=3"], runs=[
        (1560, "0,36000", kept("spyro"), "seconds=150"), (4500, "0,36000", roam("spyro", 330, 4500, 2), "seconds=250"), (3000, "1,60", "", "seconds=200"),
        (6000, "0,36000", roam("spyro", 330, 6000, 104), "seconds=350"), (9000, "0,36000", roam("spyro", 330, 9000, 103), "seconds=450")]),	# through one portal each
    "medievil": Demo(disc=SEVEN, exe="MEDIEVIL/MEDIEVIL.EXE", sha="829fa989", files="MEDIEVIL/MEDRES.MWD,MEDIEVIL/OVERLAYS/", arguments="0,36000", sound="MEDIEVIL/2AV.STR,MEDIEVIL/DEMOXA.STR,MEDIEVIL/SPEECH.STR", films="MEDIE_", skip="800a3264,8002865c", options=["STEPS=4"], runs=[
        (1950, "0,36000", kept("medievil"), "seconds=170 idle=2"), (5000, "0,36000", roam("medievil", 1300, 5000, 3), "seconds=280 idle=2"), (4000, "1,60", "", "seconds=200 idle=2")]),
    # its films are left out as if Start were pressed at once; so are Tekken's and Bust-a-Groove's
    "tombi": Demo(disc=SEVEN, exe="TOMBI/EXE/MAIN0.EXE", sha="0b3bb6fa", files="TOMBI/AAA.INF,TOMBI/AREA00/,TOMBI/AREA01/,TOMBI/AREA02/,TOMBI/AREA15/,TOMBI/SOUND/,TOMBI/SYS", arguments="0,36000", films="TOMBI/MOVIE/", translate="--word 80024324=a4750048", skip="8001f06c,80059828,8002ba80,8002a72c,800548dc", options=["STEPS=4"], runs=[
        (3400, "0,36000", kept("tombi"), "seconds=170"), (6500, "0,36000", roam("tombi", 1700, 6500, 4), "seconds=250"), (3000, "1,60", "", "seconds=200")] + [
        # the rest of the game: its developers' choice of an area and a section, set while it loads the first one
        (4000, "0,36000", roam("tombi", 1100, 4000, 20 + k, .002, presses=PRESSES if k % 3 == 0 else JUMPS), "seconds=190 poke=500-530:8009cd38:%x" % at)
        for k, at in enumerate((0x10000, 0x20000, 0x30000, 0x50000, 1, 0x10001, 0x20001, 0x30001, 2, 0x10002))]),
    # 80031320: its timer's event draws the list again as long as the next step is not ready, a time for each field of its 480 lines.  Here one time is
    # enough, and as each took a second, there were seven of them in a step
    "tekken": Demo(disc=SEVEN, exe="T3DEMO/T3DEMO.EXE", sha="d04d6c6f", files="T3DEMO/T3DEMO.BNS", arguments="0,36000", sound="T3DEMO/T3DEMO.XAS", translate="--word 800e6028/96420052=08039893 --word 80031320=1000000b --waits 8003124c", skip="80031154,8003f314", options=["STEPS=3"], runs=[
        (3540, "0,36000", kept("tekken"), "seconds=170 idle=1 rows=480"), (6000, "0,36000", roam("tekken", 2130, 6000, 5), "seconds=250 idle=1 rows=480"),
        (5000, "1,60", "", "seconds=200 idle=1 rows=480"), (6000, "0,36000", roam("", 150, 6000, 6, .12), "seconds=250 idle=1 rows=480")]),
    "groove": Demo(disc=SEVEN, exe="BUSTGR_A/BUSTGROO.EXE", sha="19ecb883", files="BUSTGR_,!BUSTGR_A/OPENING.STR,!BUSTGR_A/DEMOXA1.XA", arguments="0,36000", sound="BUSTGR_A/DEMOXA1.XA", films="BUSTGR_A/OPENING.STR", translate="--word 800a1ab8/0c02a467=00000000", skip="80022734/80024c18/80026c5c/800373e0/80035b70,8003c2b0,80032bf8", options=["STEPS=4"], runs=[
        (5240, "0,36000", kept("groove"), "seconds=240 idle=2"), (9000, "0,36000", roam("groove", 4300, 9000, 7), "seconds=400 idle=2"),
        (6000, "1,60", "", "seconds=280 idle=2"), (7000, "0,36000", roam("", 100, 7000, 8, .08), "seconds=300 idle=2")]),
    # three programs that unpack themselves and start each other.  The last four words: files are unpacked while they come, by way of 16 sectors.
    # When these were full, all began again, here for ever.  Now the reading stops one sector before that, and goes on when there is room.
    # And without a button for 1,500 blanks it went back to the disc's menu; that is less than the loading takes here
    "gt": Demo(disc=SEVEN, exe="GT/GTSTART.EXE", sha="a7fd604f", files="GT/", arguments="0,36000", unpacks=0x80018000, programs=(0x8003548C, 0x8006868C, 0x80046F0C), options=["SOUND_KEPT", "STEPS=4"], store=2048,
        translate="--entry 80018000 --word 80018fa4/0c007830=00a01025 --word 80018fb4/27a20010=00000000 --word 800720f8/0c020f88=00a01025 --word 80072108/27a20010=00000000 --word 80031974/0c012084=00a01025 --word 80031984/27a20010=00000000 --word 8007a260/14400010=00000000 --word 8003fc10/14400010=00000000 --word 8007a224/28820010=2882000f --word 8003fbd4/28820010=2882000f --word 8002f260/240205dc=3c027fff --word 80018154/240205dc=3c027fff", skip="80433254,804339a8", runs=[
        (1700, "1,60", "", "seconds=150 idle=2 rows=240"), (3600, "0,36000", race("gt", 1300, 3600, 9), "seconds=250 idle=2 rows=240"),
        (6000, "0,36000", race("gt", 1300, 6000, 10), "seconds=300 idle=2 rows=240"), (6000, "0,36000", roam("gt", 560, 6000, 11, .1), "seconds=300 idle=2 rows=240")]),
}


def asked(disc, d, logs):
    """The sectors that the original has read, without those of sound and films"""
    seen = {int(x) for log in logs if log.exists() for x in re.findall(r" sector (\d+),", log.read_text(errors="replace"))}
    apart = [x for k in ("sound", "films") for x in getattr(d, k, "").split(",") if x]
    with open(disc, "rb") as f:
        for at, n, p in build.disc_files(f):
            if any(p[1:].startswith(x) for x in apart) and not p.endswith("/"):
                seen -= set(range(at, at + n))
    return "\n".join(map(str, sorted(seen)))


def unpacked(d, traces, to, exe):
    """Programs that unpack themselves and start each other: as they lie there when they begin at address d.unpacks, from the
    traces.  Makes files like those on the disc of them, and one trace with a stage for each; gives the first one, the others with
    the address at which they begin on the disc, and the trace"""
    parts = {}
    for t in traces:
        now = 0
        for k, at in re.findall(r"^stage (\d+) at .*, (\w+)$", (t / "out.txt").read_text(errors="replace"), re.M):
            k, at = int(k), int(at, 16)
            if at in d.programs:
                now = at
            elif at == d.unpacks and now:
                parts.setdefault(now, []).append((t, k))
    trace = to / "unpacked"
    trace.mkdir(exist_ok=True)
    made = []
    for n, (pc, stages) in enumerate(parts.items()):
        first = [(t / ("%03d.ram" % k)).read_bytes() for t, k in stages[:1] for k in (k - 1, k)]
        a, b = d.unpacks & 0x1FFFFF, 0x1F0000
        while first[0][b - 256:b] == first[1][b - 256:b]:
            b -= 256
        counts, facts, jumps = array("I", bytes(0x200000)), 0, {}
        for t, k in stages:
            if (t / ("%03d.ram" % k)).read_bytes()[a:b] != first[1][a:b]:
                raise SystemExit("%08x unpacks to something else each time" % pc)
            data = (t / ("%03d.run" % k)).read_bytes()
            counts = array("I", (min(x + y, 0xFFFFFFFF) for x, y in zip(counts, array("I", data[:0x200000]))))
            facts |= int.from_bytes(data[0x200000:0x280000], "little")
            for x, y, m in struct.iter_unpack("<3I", data[0x280000:]):
                jumps[x, y] = min(jumps.get((x, y), 0) + m, 0xFFFFFFFF)
        (trace / ("%03d.ram" % n)).write_bytes(first[1])
        (trace / ("%03d.run" % n)).write_bytes(counts.tobytes() + facts.to_bytes(0x80000, "little") + b"".join(struct.pack("<3I", *k, m) for k, m in jumps.items()))
        head = bytearray(exe.read_bytes()[:2048])
        struct.pack_into("<4I", head, 16, d.unpacks, 0, d.unpacks, b - a)
        made.append((pc, to / ("unpacked%d.exe" % n)))
        made[-1][1].write_bytes(head + first[1][a:b])
    for name in "counts.bin", "facts.bin":
        (trace / name).write_bytes(bytes((traces[0] / name).stat().st_size))
    (trace / "jumps.txt").write_text("".join(sorted({l for t in traces for l in open(t / "jumps.txt") if l.startswith("bios")})))
    return made[0][1], made[1:], trace


def streams(disc, path, music, out, frames):
    """The channels of compressed sound in the disc's file(s) PATH as one file of music, and where each part of them lay"""
    mus, table = out / ("sound%s.mus" % frames), out / ("sound%s.txt" % frames)
    if mus.exists() and table.exists():
        return mus, table
    parts, whole = [], b""
    with open(disc, "rb") as f:
        for at, n, p in build.disc_files(f):
            if p.endswith("/") or not any(p[1:].startswith(x) for x in path.split(",")):
                continue
            f.seek(at * 2352)
            heads = [f.read(2352)[16:20] for _ in range(n)]
            last = {}
            for k, h in enumerate(heads):
                if h[2] & 4:
                    s = last.get(h[0] << 8 | h[1])
                    if s and (s[2] == 1 or k + at - s[0] == s[1] * s[2]):       # a channel has one sector in so many
                        s[1], s[2] = k + at - s[0] if s[2] == 1 else s[1], s[2] + 1
                        continue
                    last[h[0] << 8 | h[1]] = s = [k + at, 1, 1, h[0] << 8 | h[1]]
                    parts.append(s)
    pieces = [out / ("part%d.mus" % k) for k in range(len(parts))]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda j: run(music, disc, j[1][0], (j[1][2] - 1) * j[1][1] + 1, j[0], frames, "%d/%d" % divmod(j[1][3], 256)), zip(pieces, parts)))
    for s, piece in zip(parts, pieces):
        data = piece.read_bytes()
        s += [len(whole) // 34, len(data) // 34]
        whole += data
        piece.unlink()
    mus.write_bytes(whole)
    table.write_text("".join(" ".join(map(str, s)) + "\n" for s in parts))
    return mus, table


def run(*command, **more):
    command = (shutil.which(str(command[0]), path=ENV["PATH"]) or command[0], *command[1:])		# Windows looks in its own PATH, not in ENV's
    p = subprocess.run([str(c) for c in command], env=ENV, creationflags=build.QUIET, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **more)
    if p.returncode:
        raise SystemExit("%s\n%s" % (" ".join(str(c) for c in command)[:300], p.stdout[-3000:]))
    return p.stdout


def image(disc, out):
    """One image of a disc: DISC itself, or the files of a .cue one after the other"""
    disc = Path(disc)
    if disc.suffix.lower() != ".cue":
        return disc
    files = [disc.parent / f for f in re.findall(r'^\s*FILE\s+"([^"]+)"', disc.read_text(errors="replace"), re.M)]
    if len(files) == 1:
        return files[0]
    whole = out / (disc.stem + ".img")
    if not whole.exists() or whole.stat().st_size != sum(f.stat().st_size for f in files):
        with open(whole, "wb") as o:
            for f in files:
                with open(f, "rb") as i:
                    while part := i.read(1 << 24):
                        o.write(part)
    return whole


def tools(out):
    """The original's machine and the encoder of the music"""
    t, made = out / "tools", []
    t.mkdir(parents=True, exist_ok=True)
    ref = ROOT / "tools/ps1ref"
    for to, sources, command in (
            (t / "gte.o", [ref / "gte.cpp", ref / "gte.h"], ["g++", "-O2", "-std=c++17", "-w", "-c", ref / "gte.cpp", "-o", t / "gte.o"]),
            (t / "psx.exe", [ref / "psx.cpp", ref / "emu.h", t / "gte.o"], ["g++", "-O2", "-std=c++17", "-w", ref / "psx.cpp", t / "gte.o", "-static", "-o", t / "psx.exe"]),
            (t / "music.exe", [HERE / "music.c"], ["gcc", "-O2", "-w", HERE / "music.c", "-o", t / "music.exe", "-lm"])):
        if not to.exists() or to.stat().st_mtime < max(s.stat().st_mtime for s in sources):
            run(*command)
        made.append(to)
    return made


def make(name, disc, bios, out, psx, music, defines):
    d, to = DEMOS[name], out / name
    to.mkdir(parents=True, exist_ok=True)
    exe = to / "program.exe"
    with open(disc, "rb") as f:
        at, n = next((a, n) for a, n, p in build.disc_files(f) if p[1:] == d.exe)
        f.seek(at * 2352)
        data = f.read(n * 2352)
    exe.write_bytes(b"".join(data[i * 2352 + 24:i * 2352 + 24 + 2048] for i in range(n)))
    if not hashlib.sha256(exe.read_bytes()).hexdigest().startswith(d.sha):
        print("%s: not the program that this was made with" % name)

    def trace(job):
        k, (pictures, arguments, pad, more) = job
        r, key = to / ("trace%d" % k), " ".join(map(str, (pictures, arguments, pad, more)))
        if (r / "done").exists() and (r / "done").read_text() == key and (r / "done").stat().st_mtime > psx.stat().st_mtime:
            return r
        r.mkdir(exist_ok=True)
        said = run(psx, bios, exe, r, pictures, "cd=%s" % disc, "tracks=" + DISCS[d.disc], "trace", "from=1000000000", *["args=" + arguments] * bool(arguments), *["pad=" + pad] * bool(pad), *more.split())
        (r / "out.txt").write_text(said)
        (r / "done").write_text(key)
        return r
    with ThreadPoolExecutor(4) as pool:
        runs = list(pool.map(trace, enumerate(d.runs)))
    print("%s: the original has run" % name, flush=True)
    more = (["--skip", d.skip] if hasattr(d, "skip") else []) + getattr(d, "translate", "").split()
    others, logs = (), [r / "cd.log" for r in runs]
    if hasattr(d, "unpacks"):
        exe, others, runs = unpacked(d, runs, to, exe)
        runs = [runs]
    said = run(sys.executable, HERE / "translate.py", exe, to / "c", *runs, *more)
    print("%s: %s" % (name, said.strip().splitlines()[-1][:200] if said.strip() else "translated"), flush=True)
    (to / "sectors.txt").write_text(asked(disc, d, logs))
    track = table = ""
    frames = next((x.split("=")[1] for x in defines if x.startswith("SOUND_FRAMES=")), "6")
    if hasattr(d, "sound"):
        mus, table = streams(disc, d.sound, music, to, frames)
        track = "%s,0,0" % mus
    if hasattr(d, "music"):
        mus = to / ("music%s.mus" % frames)
        if not mus.exists():
            run(music, disc, *d.music, mus, frames)
        track = "%s,%d,%d" % (mus, *d.music)
    build.game(name.upper()[:8], to / "c", to / "falcon", exe, disc=str(disc), tracks=DISCS[d.disc], sectors=to / "sectors.txt", files=d.files, arguments=d.arguments, music=track, streams=table, others=others, store=getattr(d, "store", 2560), defines=getattr(d, "options", []) + defines)
    for suffix in (".TOS", ".IMG", ".DSC", ".MUS"):
        f = to / "falcon" / (name.upper()[:8] + suffix)
        if f.exists():
            f.replace(to / f.name)
    print("%s: %s" % (name, to), flush=True)


def main():
    options = dict(a.split("=", 1) for a in sys.argv[1:] if a.startswith("out="))
    defines, rest = [a[2:] for a in sys.argv[1:] if a.startswith("-D")], [a for a in sys.argv[1:] if not a.startswith(("-D", "out="))]
    if len(rest) < 2 or not set(rest[2:]) <= set(DEMOS):
        raise SystemExit(__doc__ + "\nNAME: " + ", ".join(DEMOS))
    out = Path(options.get("out", ROOT / "blender/films/games")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    disc, bios = image(rest[0], out).resolve(), Path(rest[1]).resolve()
    with open(disc, "rb") as f:
        there = {p[1:] for _, _, p in build.disc_files(f)}
    names = [n for n in rest[2:] or DEMOS if DEMOS[n].exe in there]
    if not names:
        raise SystemExit("none of them is on this disc")
    _, psx, music = tools(out)
    if not (build.WORK / "dsp.bin").exists():
        build.dsp()
    for n in names:
        make(n, disc, bios, out, psx, music, defines)


if __name__ == "__main__":
    main()
