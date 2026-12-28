"""compare.py DISC BIOS NAME out=DIR [run=K] [pictures=A,B,...] [poke=...] [slow=N] [sheet=FILE.png]
The original program (tools/ps1ref/psx.cpp, a real BIOS) and the PC version of its translation with the same buttons: how long both
send the same numbers of surfaces and texels, picture by picture, and a sheet of both at some pictures (the original above).

demos.py must have made NAME in DIR; K is one of its runs there (the first with buttons if none is given).  port_host.exe's own=N does
not do this: it holds our renderer against the reference's graphics unit, both with the list of the translated program, so a program that does the
wrong thing passes there.  Tombi's second area had no hero, and own=N found nothing.

Both sides may part for good reasons: ours loads faster ("+N" and "-N" are the pictures by which it is behind or ahead), and a program that
reads a clock or a timer for its random numbers plays another fight.  What must not differ is what there is to see."""
import difflib
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build
import demos

LINE = re.compile(r"^frame (\d+) .*?disp (\d+),(\d+) .*?poly (\d+) tex (\d+)", re.M)


def pictures(directory):
    return [tuple(map(int, m.groups())) for m in LINE.finditer((directory / "log.txt").read_text(errors="replace"))]


def shown(directory, width=320):
    """What the display had when that run ended, as rows of (r, g, b)"""
    v, log = (directory / "vram.bin").read_bytes(), pictures(directory)
    x, y = log[-2 if len(log) > 1 else -1][1:3]
    out = []
    for j in range(240):
        at = ((y + j & 511) * 1024 + x) * 2
        out.append([(w & 31, w >> 5 & 31, w >> 10 & 31) for w in memoryview(v[at:at + 2 * width]).cast("H")])
    return out


def main():
    options = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    rest = [a for a in sys.argv[1:] if "=" not in a]
    if len(rest) != 3 or rest[2] not in demos.DEMOS or "out" not in options:
        raise SystemExit(__doc__)
    disc, bios, name = Path(rest[0]).resolve(), Path(rest[1]).resolve(), rest[2]
    d, to = demos.DEMOS[name], Path(options["out"]).resolve() / name
    k = int(options.get("run", next((k for k, r in enumerate(d.runs) if r[2]), 0)))
    count, arguments, pad, more = d.runs[k]
    at = [int(x) for x in options["pictures"].split(",")] if "pictures" in options else [count * (i + 1) // 6 - 1 for i in range(6)]
    host = to / "c/port_host.exe"
    if not host.exists():
        demos.run("bash", demos.HERE / "build_host.sh", (to / "c").as_posix(), (to.parent / "tools/gte.o").as_posix())
    exe, others = to / "program.exe", []
    if hasattr(d, "unpacks"):
        others = ["others=" + ",".join("%s:%s" % (hex(pc)[2:] if isinstance(pc, int) else pc, to / ("unpacked%d.exe" % i)) for i, pc in enumerate(d.programs) if i)]
    same = ["cd=%s" % disc, "tracks=" + demos.DISCS[d.disc]] + ["args=" + arguments] * bool(arguments) + ["pad=" + pad] * bool(pad)
    same += [x for x in more.split() if not x.startswith(("seconds", "rows"))] + ["%s=%s" % (x, options[x]) for x in ("poke",) if x in options]

    def one(job):
        t, side = job
        r = to / ("compare/%d_%s" % (t, side))
        r.mkdir(parents=True, exist_ok=True)
        if side == "original":
            command = [to.parent / "tools/psx.exe", bios, exe, r, t, "from=%d" % (t - 2), "seconds=600", *same]
        else:
            command = [host, to / "unpacked0.exe" if others else exe, r, t, "seconds=3000", *same, *others, *["slow=%s" % options.get("slow")] * ("slow" in options)]
        said = subprocess.run([str(c) for c in command], env=demos.ENV, creationflags=build.QUIET, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        (r / "out.txt").write_text(said.stdout)
        return r
    jobs = [(t, side) for t in at for side in ("original", "translated")]
    with ThreadPoolExecutor(8) as pool:
        made = dict(zip(jobs, pool.map(one, jobs)))
    a, b = (pictures(made[max(at), side]) for side in ("original", "translated"))
    blocks = [m for m in difflib.SequenceMatcher(None, [x[3:] for x in a], [x[3:] for x in b], autojunk=False).get_matching_blocks() if m.size >= 8]
    print("%s, run %d: %d and %d pictures, %d the same in runs of eight and more: %s" % (
        name, k, len(a), len(b), sum(m.size for m in blocks), " ".join("%d-%d(%+d)" % (a[m.a][0], a[m.a + m.size - 1][0], b[m.b][0] - a[m.a][0]) for m in blocks[:20])))
    if "sheet" in options:
        from PIL import Image
        sheet = Image.new("RGB", (320 * len(at), 480))
        for (t, side), r in made.items():
            rows = shown(r)
            im = Image.frombytes("RGB", (320, 240), bytes(c * 8 for row in rows for p in row for c in p))
            sheet.paste(im, (320 * at.index(t), 240 * (side == "translated")))
        sheet.save(options["sheet"])


if __name__ == "__main__":
    main()
