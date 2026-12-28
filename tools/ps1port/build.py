"""Build a translated program for the Falcon (docs/ps1port.md).

  build.py dsp                      the renderer's DSP image and tables, once
  build.py NAME CODE_DIR OUT_DIR exe=... [disc=IMAGE tracks=0,... sectors=FILE files=DIR,...] [arguments=...] [store=KB] [music=FILE,first sector,sectors] [streams=FILE] [-Dname ...]

CODE_DIR holds the C that translate.py has made, FILE the sectors that port_host.cpp has seen the game read; their files are taken whole.  For compressed sound `streams` has
where each part of the music lay on the disc (demos.py writes it): first sector, how far apart, how many, file << 8 | channel, first block of music, blocks.
Nothing of what this writes may enter the repository."""
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tools"))
WORK = Path(os.getenv("PORT_WORK", ROOT / "blender/films/port/falcon"))
VASM = os.getenv("VASM", str(ROOT / "tools/vasm/vasmm68k_mot.exe"))
CROSS = os.getenv("CROSS", "m68k-atari-mintelf-")
if os.name == "nt":
    os.environ["PATH"] = r"C:\msys64\mingw64\bin;" + os.environ["PATH"]
ENV = dict(os.environ)
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MASK_AT = 0x82A                                    # ps1_dsp.asm's mask with a list of quads


def run(*cmd, **more):
    subprocess.run([str(c) for c in cmd], check=True, env=ENV, **more)


def dsp():
    from make_ps1_demo import Blob, coverage, dsp as image
    build = WORK / "dsp"
    build.mkdir(parents=True, exist_ok=True)
    for source, name in ((ROOT / "TREX/ps1/ps1_dsp.asm", "ps1.asm"), (ROOT / "TREX/ps1/ridge_dsp.asm", "ridge.asm"), (ROOT / "src/ioequ.inc", "ioequ.inc"), (HERE / "falcon/model.inc", "model.inc"), (HERE / "falcon/gte_dsp.asm", "gte.asm")):
        (build / name).write_bytes(Path(source).read_bytes().replace(b"\r", b"").replace(b"\n", b"\r\n"))
    for f in ("ASM56000.EXE", "CLDLOD.EXE", "DOS4GW.EXE"):
        shutil.copy(ROOT / "tools/asm56k" / f, build)
    (build / "build.bat").write_text("ASM56000.EXE -q -a -bps1.cld -z -lps1.lst ps1.asm > asm.txt\nCLDLOD.EXE ps1.cld > ps1.lod\nexit\n", newline="\r\n")
    for f in ("ps1.lod", "ps1.cld", "asm.txt"):
        (build / f).unlink(missing_ok=True)
    dosbox = os.getenv("DOSBOX", "C:/msys64/ucrt64/bin/dosbox.exe")
    subprocess.run([dosbox, "-exit", str(build / "build.bat")], cwd=build, timeout=60, check=True, env=dict(ENV, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"), creationflags=QUIET, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    text = (build / "asm.txt").read_text(errors="replace")
    if "0    Errors" not in text and re.search(r"[1-9]\d*\s+Errors|ERROR", text):
        raise SystemExit(text[-3000:])
    print(text.strip()[-200:])
    image(build / "ps1.lod", WORK / "dsp.bin", WORK / "dsp.i", MASK_AT, "0x3EA9")
    b = Blob()
    b.add("PD_INV", "L", [0] + [min(0x7FFFFF, round((1 << 23) / n)) for n in range(1, 256)])
    b.add("PD_GRAD", "L", [0] + [max(0, min(0x7FFFFF, (1 << 22) // d - 1)) for d in range(1, 1025)])
    for name, words in zip(("PD_COVERX", "PD_COVERY"), coverage()):
        b.add(name, "L", words)
    b.write(WORK / "tables.bin", WORK / "tables.i")


FLAGS = "-m68030 -msoft-float -O2 -fomit-frame-pointer -ffixed-a5 -fno-strict-aliasing -fwrapv -fno-delete-null-pointer-checks -fno-builtin -fno-toplevel-reorder -ffunction-sections -fdata-sections -w".split()
STRIDE = 2072


def misread(o):
    """GCC 15.2 merges `*(to + i) = *(from + i)` into move.l (a0)+,(0,a0,d1.l) and means the register before it counts on,
    where the 68030 takes it after: does an object have that?"""
    text = subprocess.run([CROSS + "objdump", "-d", "-m", "m68k:68030", str(o)], env=ENV, capture_output=True, text=True, creationflags=QUIET).stdout
    for l in text.splitlines():
        p = l.split("\t")
        m = re.match(r"\w+ (%\w+)@\+,(.*)", p[2]) if len(p) > 2 else None
        if m and re.search(re.escape(m.group(1)) + r"@(?!\+)", m.group(2)):
            return True
    return False


def disc_files(f):
    """All files of an ISO 9660 disc whose image has 2352 bytes a sector: first sector, sectors, path"""
    def data(n):
        f.seek(n * 2352)
        return f.read(2352)[24:24 + 2048]

    def walk(first, size, path):
        d, p = b"".join(data(first + i) for i in range((size + 2047) // 2048)), 0
        found.append((first, (size + 2047) // 2048, path + "/"))
        while p < size:
            if not d[p]:
                p = (p // 2048 + 1) * 2048
                continue
            (at,), (n,) = struct.unpack_from("<I", d, p + 2), struct.unpack_from("<I", d, p + 10)
            name = d[p + 33:p + 33 + d[p + 32]]
            if name not in (b"\0", b"\1"):
                full = path + "/" + name.decode("latin1").split(";")[0]
                walk(at, n, full) if d[p + 25] & 2 else found.append((at, (n + 2047) // 2048, full))
            p += d[p]
    found = []
    first = data(16)
    walk(struct.unpack_from("<I", first, 158)[0], struct.unpack_from("<I", first, 166)[0], "")
    return found


def discs(sectors, files, image):
    """The directories, the files that a game has read from (SECTORS) and those that begin with FILES, but not with !FILES, each
    sector with its first 24 bytes, and where they are"""
    seen = {int(x) for x in Path(sectors).read_text().split()} if sectors and Path(sectors).exists() else set()		# a game that reads nothing leaves no file
    wanted, runs, data = set(range(16, 24)) | seen, [], bytearray()
    with open(image, "rb") as f:
        for at, n, path in disc_files(f):
            if any(path[1:].startswith(x[1:]) for x in files if x[0] == "!") and not path.endswith("/"):
                continue
            if path.endswith("/") or any(path[1:].startswith(x) for x in files) or any(at <= k < at + n for k in seen):
                wanted |= set(range(at, at + n))
        for i, n in enumerate(sorted(wanted)):
            if not runs or runs[-1][0] + runs[-1][1] != n:
                runs.append([n, 0, i])
            runs[-1][1] += 1
            f.seek(n * 2352)
            data += f.read(2352)[:STRIDE].ljust(STRIDE, b"\0")
    return runs, data


def game(name, code, out, exe, disc="", tracks="", sectors="", files="", arguments="", store=2560, music="", streams="", others=(), defines=()):
    code, out = Path(code).resolve(), Path(out).resolve()
    objects = out / "o"
    objects.mkdir(parents=True, exist_ok=True)
    exe = Path(exe).read_bytes()
    _, at, size, sp = (struct.unpack_from("<I", exe, k)[0] for k in (16, 24, 28, 48))
    if sp >> 20 not in (0x800, 0x801):
        sp = 0x801FFFF0
    swapped = lambda d: struct.pack(">%dI" % (len(d) // 4), *struct.unpack("<%dI" % (len(d) // 4), d))
    image = swapped(exe[2048:2048 + size].ljust(size, b"\0"))
    track = [0] + [int(t) for t in tracks.split(",")] if tracks else [0, 0]
    runs, data = discs(sectors, [x for x in files.split(",") if x], disc) if disc else ([], b"")
    arguments = [int(a) for a in arguments.split(",")] if arguments else []
    # the first function takes what it uses of the registers
    heads = (code / "code.h").read_text()
    start = re.search(r"#define ENTRY (\w+)", heads).group(1)
    takes = re.search(r"\b%s\(([^)]*)\);" % start, heads).group(1)
    given = {"a0": "count", "a1": "arguments", "gp": "GP", "fp": "stack"}
    takes = ", ".join(given.get(t.split()[-1], "0") for t in takes.split(",") if t.strip() not in ("", "void"))
    number = lambda v: "0x%xu" % (v & 0xFFFFFFFF)
    # programs that this one starts: where each begins on the disc, and an EXE of it unpacked.  Then all of them are behind the sectors
    table, sector = "", 0
    if others:
        sector = len(data) // STRIDE
        data = data + image.ljust(-(-len(image) // STRIDE) * STRIDE, b"\0")
        image = b""
    for pc, path in others:
        d = Path(path).read_bytes()
        there, n, stack = (struct.unpack_from("<I", d, x)[0] for x in (24, 28, 48))
        table += "{%s, %s, %s, %s, %d}, " % (number(pc), number(there), number(n), number(stack), len(data) // STRIDE)
        data = data + swapped(d[2048:2048 + n]).ljust(-(-n // STRIDE) * STRIDE, b"\0")
    (objects / "program.bin").write_bytes(image)
    (out / (name + ".DSC")).write_bytes(data)
    parts = [[int(x) for x in l.split()] for l in Path(streams).read_text().splitlines()] if streams else []
    (objects / "game.c").write_text("""#include "machine.h"
#include "code.h"
const u32 program_at = %s, program_size = %s, program_sp = %s, program_gp = GP, program_argument_count = %d, program_sector = %d;
const u32 program_arguments[] = {%s};
asm(".data\\n.balign 4\\n.globl program_image\\nprogram_image: .incbin \\"program.bin\\"\\n.text");
const struct { u32 from, at, size, stack, sector; } program_others[] = {%s{0}};
const u32 disc_runs = %d, disc_run[][3] = {%s};
const u32 disc_sectors = %d, disc_track_count = %d, disc_track_list[] = {%s};
const char disc_name[] = "%s.DSC", music_name[] = "%s.MUS"; const u32 music_first = %s, music_sectors = %s;
const u32 disc_streams = %d, music_blocks = %d, disc_stream[][6] = {%s};
void program_start(u32 count, u32 arguments, u32 stack) { %s(%s); }
""" % (number(at), number(size), number(sp), len(arguments), sector, ", ".join(map(number, arguments + [0])), table, len(runs), ", ".join("{%d, %d, %d}" % tuple(r) for r in runs) or "{0, 0, 0}",
       len(data) // STRIDE, len(track) - 2, ", ".join(map(str, track)), name, name, *(music.rsplit(",", 2)[1:] if music else (0, 0)),
       len(parts), max((s[4] + s[5] for s in parts), default=0), ", ".join("{%d, %d, %d, %d, %d, %d}" % tuple(s) for s in parts) or "{0}", start, takes))
    if music:
        shutil.copy(music.rsplit(",", 2)[0], out / (name + ".MUS"))
    (objects / "name.i").write_text('	dc.b	"%s.IMG"\n' % name)
    for source in ("port", "loader"):
        run(VASM, HERE / "falcon" / (source + ".s"), "-quiet", "-Felf" if source == "port" else "-Ftos", "-m68030", "-I" + str(ROOT), "-I" + str(HERE / "falcon"), "-I" + str(WORK), "-I" + str(objects),
            *["-D" + d for d in defines if d.startswith(("TEST=", "TEST_GUARD", "SOUND_FRAMES="))], "-o", objects / (source + ".o") if source == "port" else out / (name + ".TOS"))
    dma = objects / "ssi_dma.o"
    run(VASM, ROOT / "TREX/m68030/ssi_dma.s", "-quiet", "-Felf", "-m68030", "-I" + str(ROOT), "-DTREX_SSI_TRACKS4", "-o", dma)
    for o in (objects / "port.o", dma):
        run(CROSS + "objcopy", "--rename-section", "CODE=.text", "--rename-section", "BSS=.bss", "--rename-section", "DATA=.data", o)
    include = ["-I" + str(HERE / "runtime"), "-I" + str(code), "-DSTORE_KB=%d" % store] + ["-D" + d for d in defines]
    sources = [(c, objects / (c.stem + ".o")) for c in sorted((HERE / "runtime").glob("*.c")) + [objects / "game.c"]]
    sources += [(c, objects / ("c_" + c.stem + ".o")) for c in sorted(code.glob("*.c")) if c.name != "host_table.c"]
    newest = max(p.stat().st_mtime for p in list((HERE / "runtime").glob("*.h")) + [code / "code.h", Path(__file__)])
    stamp = " ".join(FLAGS + include) + os.getenv("GAME_LEVEL", "")
    old = (objects / "flags").read_text() if (objects / "flags").exists() else ""

    def one(job):
        c, o = job
        if o.exists() and o.stat().st_mtime > max(newest, c.stat().st_mtime) and old == stamp:
            return
        level = os.getenv("GAME_LEVEL", "").split() if o.name.startswith("c_") else []
        for more in (level, ["-fno-auto-inc-dec"], ["-fno-auto-inc-dec", "-O1"]):	# GCC 15.2 may also give up with an error of its own
            p = subprocess.run([str(x) for x in (CROSS + "gcc", *FLAGS, *more, *include, "-c", c, "-o", o)], env=ENV, cwd=objects, capture_output=True, text=True, creationflags=QUIET)
            if p.returncode and "internal compiler error" not in p.stderr:
                raise SystemExit(p.stderr[-3000:])
            if not p.returncode and not misread(o):
                return
        raise SystemExit("%s: the compiler's bug with an address register that counts on, or another one" % c)
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        list(pool.map(one, sources))
    (objects / "flags").write_text(stamp)
    # what runtime/test.c keeps: its report, pictures and sound
    said = dict((d.split("=", 1) + [""])[:2] for d in defines)
    frames = int(said.get("SOUND_FRAMES", 6))
    room = 400000 + 131072 * int(said.get("TEST_PAGES", 8)) + 256 * 100 * int(said["TEST_SOUND"].split(",")[1] if "TEST_SOUND" in said else 0) if "TEST" in said else 0
    script = """OUTPUT_FORMAT(elf32-m68k)
ENTRY(image_start)
PHDRS { text PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); bss PT_LOAD FLAGS(6); high PT_LOAD FLAGS(6); }
SECTIONS {
  image_start = 0x200000;
  .text 0x200000 : { *port.o(.text) *(.text .text.*) } :text
  image_text_end = .;
  . = ALIGN(16);						/* SUBALIGN beats the section's own ALIGN */
  .data : ALIGN(16) SUBALIGN(4) { *port.o(.data) *(.rodata .rodata.* .data .data.*) } :data	/* port.s begins with the MMU's table: SUBALIGN takes its alignment away anywhere else */
  data_end = ALIGN(16);
  high_start = 0x800400;
  .high 0x800400 (NOLOAD) : { *(%s) } :high
  above = ALIGN(0x800400 + SIZEOF(.high), 16);		/* not `.`: that stays below if there is nothing for .high */
  .bss data_end (NOLOAD) : SUBALIGN(4) { *(.bss .bss.* COMMON) } :bss
  image_end = .;
  sound_low = %s;
  sound_end = sound_low + %d;
  ASSERT((mmu_table & 15) == 0, "the MMU would take what is before its table for a part of it, and write there")
  ASSERT(above >= 0x800400 && image_end <= 0x800000 && (sound_low > 0x800000 || sound_end <= 0x800000), "too long for the place below the scratchpad")
  store = sound_low > 0x800000 ? ALIGN(sound_end, 16) : above;
  test_place = store + %d;
  disc_place = test_place + %d;
  /DISCARD/ : { *(.comment .note* .eh_frame* .gcc*) }
}
"""
    elf = objects / "game.elf"
    # of a long program the PlayStation's video memory goes to where the disc's files are, of a longer one the sound's memory, too
    for high, sound in ((".none", "ALIGN(16)"), (".bss.vram", "ALIGN(16)"), (".bss.vram .bss.kept", "above")):
        (objects / "link.ld").write_text(script % (high, sound, 32768 * (28 + 14 + 3) + 4 * 128 * 16 * frames, store * 1024, room))
        p = subprocess.run([str(x) for x in (CROSS + "gcc", "-m68030", "-msoft-float", "-nostdlib", "-Wl,-T," + str(objects / "link.ld"), "-Wl,-Map," + str(objects / "game.map"), objects / "port.o", dma, *[o for _, o in sources], "-lgcc", "-o", elf)],
                           env=ENV, capture_output=True, text=True, creationflags=QUIET)
        if not p.returncode:
            break
    else:
        raise SystemExit(p.stderr[-3000:])
    run(CROSS + "objcopy", "-O", "binary", elf, out / (name + ".IMG"))
    print(subprocess.run([CROSS + "size", str(elf)], env=ENV, capture_output=True, text=True).stdout.strip().splitlines()[-1], "image %d, disc %d" % ((out / (name + ".IMG")).stat().st_size, len(data)))


if __name__ == "__main__":
    if sys.argv[1:] == ["dsp"]:
        dsp()
    elif len(sys.argv) > 4:
        options = dict(a.split("=", 1) for a in sys.argv[4:] if not a.startswith("-D"))
        if "store" in options:
            options["store"] = int(options["store"])
        game(sys.argv[1], sys.argv[2], sys.argv[3], defines=[a[2:] for a in sys.argv[4:] if a.startswith("-D")], **options)
    else:
        raise SystemExit(__doc__)
