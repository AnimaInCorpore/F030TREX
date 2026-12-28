"""Run a game that build.py has made with -DTEST=seconds in the cycle-exact Hatari and say what it did.

  falcon_test.py OUT_DIR [option=value ...]     OUT_DIR as in build.py; writes test/*.png, test/profile.txt and test/report.txt there
      limit=300       real seconds before Hatari is stopped
      only=1          do not run, read the last TEST.BIN again"""
import bisect
import os
from pathlib import Path
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ARCADE = ROOT.parent / "F030Arcade/third_party"
HATARI = os.getenv("HATARI", str(ARCADE / "hatari/build-ucrt64/src/hatari.exe"))
TOS = os.getenv("TOS", str(ARCADE / "tos/tos402.img"))
CROSS = os.getenv("CROSS", r"C:\msys64\mingw64\bin\m68k-atari-mintelf-" if os.name == "nt" else "m68k-atari-mintelf-")
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HZ = 200.0
PIECE = 128 * int(os.getenv("SOUND_FRAMES", 6)) / 49.16992		# ms, runtime/sound.c


def code(elf):
    """What the program has at an address when it starts: a function of the address and the number of bytes"""
    b = elf.read_bytes()
    begin, size, n = struct.unpack_from(">I", b, 28)[0], *struct.unpack_from(">2H", b, 42)
    parts = [struct.unpack_from(">5I", b, begin + size * i) for i in range(n)]
    parts = [(p[2], b[p[1]:p[1] + p[4]]) for p in parts if p[0] == 1]
    return lambda a, n: next((d[a - at:a - at + n] for at, d in parts if at <= a < at + len(d)), b"")


def worked(p):
    """Seconds of processor time that this process has had, if that can be told"""
    if os.name != "nt":
        return None
    import ctypes
    t = [ctypes.c_ulonglong() for _ in range(4)]
    if not ctypes.windll.kernel32.GetProcessTimes(ctypes.c_void_p(int(p._handle)), *(ctypes.byref(x) for x in t)):
        return None
    return (t[2].value + t[3].value) / 1e7


def run(out, name, limit):
    for f in ("TEST.BIN", "TEST.END", "TEST.SND", "TEST.COD", "TEST.DMA", "TEST.FUN", "TEST.VRM"):
        (out / f).unlink(missing_ok=True)
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_VIDEO_DRIVER="dummy", SDL_AUDIODRIVER="dummy", SDL_AUDIO_DRIVER="dummy")
    env["PATH"] = r"C:\msys64\ucrt64\bin" + os.pathsep + env["PATH"]
    cmd = [HATARI, "--machine", "falcon", "--cpulevel", "3", "--cpuclock", "16", "--mmu", os.getenv("MMU", "true"), "--cpu-exact", "true", "--compatible", "true", "--data-cache", "true",
           "--videl-contention", "true", "--tos", TOS, "--patch-tos", "true", "--fast-boot", "true", "--dsp", "emu", "--memsize", "14", "--ttram", "0", "--monitor", os.getenv("MONITOR", "rgb"),
           "--frameskips", "4", "--sound", "off", "--benchmark", "--confirm-quit", "off", "--alert-level", "fatal", "--log-level", "warn", "--harddrive", ".", "--auto", "C:\\" + name + ".TOS",
           "--log-file", str(out / "hatari.log")] + os.getenv("HATARI_MORE", "").split()
    began = time.time()
    with open(out / "console.log", "w") as log:
        p = subprocess.Popen(cmd, cwd=out, env=env, stdout=log, stderr=log, creationflags=QUIET)
        seen, since = 0, time.time()
        while p.poll() is None and time.time() - began < limit and not (out / "TEST.END").exists():
            time.sleep(0.5)
            if time.time() - since > 60:        # a 68030 that has come to a halt: Hatari asks what to do, in a window that nobody sees
                used = worked(p)
                if used is not None and used - seen < 1:
                    print("the 68030 stands still: it met a fault while it dealt with one")
                    break
                seen, since = used or 0, time.time()
        done = (out / "TEST.END").exists()
        if p.poll() is None:
            if done:
                time.sleep(0.5)
            p.kill()
            p.wait()
    print("Hatari: %.0f s, %s" % (time.time() - began, "finished" if done else "no result"))
    return done


def symbols(elf):
    text = subprocess.run([CROSS + "nm", "-n", str(elf)], capture_output=True, text=True, creationflags=QUIET).stdout
    table = [(int(l.split()[0], 16), l.split()[2]) for l in text.splitlines() if len(l.split()) == 3 and l.split()[1] in "tTwW"]
    return [a for a, _ in table], [n for _, n in table]


def main():
    out = Path(sys.argv[1]).resolve()
    options = dict(a.split("=", 1) for a in sys.argv[2:])
    name = next(out.glob("*.IMG")).stem
    if "only" not in options and not run(out, name, float(options.get("limit", 300))):
        print((out / "hatari.log").read_text(errors="replace")[-2000:])
        return 1
    b = (out / "TEST.BIN").read_bytes()
    head = struct.unpack_from(">%dI" % (10 + 18 + 9), b)
    magic, seconds, shows, draws, samples, pages, ticks, missed, crashed, vector = head[:10]
    registers, (calls, call, missing, missed_sector, stack), exits = head[10:28], head[28:33], head[33:37]
    at = 37 * 4
    said = b[at:at + 4096].split(b"\0")[0].decode()
    at += 4096
    DRAWS, SHOWS, SAMPLES = 4096, 4096, 32768
    draw = [struct.unpack_from(">12I", b, at + 48 * i) for i in range(draws)]
    at += 48 * DRAWS
    show = [struct.unpack_from(">2I", b, at + 8 * i) for i in range(min(shows, SHOWS))]
    at += 8 * SHOWS
    sample = struct.unpack_from(">%dI" % samples, b, at)
    at += 4 * SAMPLES
    page_show = struct.unpack_from(">16I", b, at)
    at += 64
    addresses, names = symbols(out / "o/game.elf")

    def where(a):
        k = bisect.bisect_right(addresses, a) - 1
        return "%s+%x" % (names[k], a - addresses[k]) if k >= 0 and a < 0x800000 else "%08x" % a
    test = out / "test"
    test.mkdir(exist_ok=True)
    lines = ["%.1f s: %d pictures shown, %d draws, %d ticks missed; unknown calls %d (last at %08x), missing sectors %d (last %d)" % (ticks / HZ, shows, draws, missed, calls, call, missing, missed_sector)]
    if crashed & 0xFF:
        lines.append("CRASH: vector %x at %s, sr %04x" % (vector & 0xFFF, where(registers[16]), registers[17] >> 16))
        lines += [" ".join("%s%d %08x" % ("da"[i // 8], i % 8, registers[i]) for i in range(k, k + 8)) for k in (0, 8)]
    if exits[0]:
        lines.append("ended by %s; stack %08x: %s" % (where(exits[0]), stack, " ".join("%08x" % e for e in exits[1:])))
    if shows > 1:
        gaps = [(b_[0] - a_[0]) * 5 for a_, b_ in zip(show, show[1:])]
        lines.append("ms between pictures: mean %.0f, last 20: %s" % (sum(gaps) / len(gaps), gaps[-20:]))
        a_, b_ = show[max(0, len(show) - 21)], show[-1]
        if b_[1] >> 8 and b_[0] > a_[0]:
            lines.append("steps of the game: %d; %.2f a second and %.2f a picture in the last 20" % (b_[1] >> 8, ((b_[1] >> 8) - (a_[1] >> 8)) * HZ / (b_[0] - a_[0]), ((b_[1] >> 8) - (a_[1] >> 8)) / (len(show) - max(0, len(show) - 21) - 1)))
    if draw:
        n = len(draw)
        lines.append("ms per draw: sending %.0f, the rest %.0f, surfaces %.0f; rtps, rtpt, nclip, mvmva, texels unpacked, pixels filled, interrupts, ticks: %s" % (sum(d[1] - d[0] for d in draw) * 5 / n, sum(d[2] - d[1] for d in draw) * 5 / n, sum(d[3] for d in draw) / n, " ".join("%.0f" % (sum(d[k] for d in draw) / n) for k in range(4, 12))))
    count = {}
    for a in sample:
        k = where(a).split("+")[0]
        count[k] = count.get(k, 0) + 1
    order = sorted(count.items(), key=lambda x: -x[1])
    lines.append("where the time goes: " + ", ".join("%s %.1f%%" % (k, 100 * v / max(1, samples)) for k, v in order[:14]))
    (test / "profile.txt").write_text("\n".join("%6.2f%% %s" % (100 * v / max(1, samples), k) for k, v in order) + "\n\n" + "\n".join("%d %s" % (i, where(a)) for i, a in enumerate(sample)) + "\n")
    (test / "report.txt").write_text("\n".join(lines) + "\n\nshows\n" + "\n".join("%d %d %d" % (t, p & 255, p >> 8) for t, p in show) + "\n\ndraws\n" + "\n".join(" ".join(map(str, d)) for d in draw) + "\n")
    for what, meaning in (("call ", "called from: "), ("lost ", "the first unknown call: ")):
        calls = [where(int(l.split()[1], 16)) for l in said.splitlines() if l.startswith(what)]
        if calls:
            lines.append(meaning + " < ".join(calls))
    mixed = [int(l.split()[-1], 16) for l in said.splitlines() if l.startswith(("mixing", "pieces", "notes", "with music"))]
    if len(mixed) == 4 and mixed[1]:
        lines.append("sound: %.2f ms a piece of %.2f = %.1f%%, %.1f notes, music in %.0f%%" % (mixed[0] * 0.007559 / mixed[1], PIECE, mixed[0] * 0.7559 / mixed[1] / PIECE, mixed[2] / mixed[1], 100 * mixed[3] / mixed[1]))
    (test / "state.txt").write_text(said)
    changed = [int(l.split()[-1], 16) for l in said.splitlines() if l.startswith("code changed")]
    if changed and (out / "TEST.COD").exists():		# what has been overwritten, and by what
        is_, was = (out / "TEST.COD").read_bytes(), code(out / "o/game.elf")
        for i, a in enumerate(changed):
            there = [k for k in range(0, 4096, 2) if is_[4096 * i + k:4096 * i + k + 2] != was(a + k, 2)]
            lines.append("code changed in %s: %d words, %s" % (where(a), len(there), "; ".join("%s %s was %s" % (where(a + k), is_[4096 * i + k:4096 * i + k + 2].hex(), was(a + k, 2).hex()) for k in there[:12])))
    print("\n".join(lines))
    for old in list(test.glob("p*.png")) + [test / "all.png"]:
        old.unlink(missing_ok=True)
    if (out / "TEST.SND").exists() and "sound from tick" in said:		# one channel, half as loud
        import numpy as np
        np.clip(np.frombuffer((out / "TEST.SND").read_bytes(), ">i2").astype(int) * 2, -32768, 32767).astype("<i2").tofile(test / "sound.raw")
    if pages:
        import numpy as np
        from PIL import Image
        all_ = []
        for i in range(pages):
            a = np.frombuffer(b, ">u2", 65536, at + 131072 * i).reshape(256, 256).astype(int)
            rgb = np.stack([(a >> 11) * 255 // 31, ((a >> 5) & 63) * 255 // 63, (a & 31) * 255 // 31], axis=2).astype("uint8")
            Image.fromarray(rgb).save(test / ("p%04d.png" % page_show[i]))
            all_.append(rgb)
        w = min(4, len(all_))
        while len(all_) % w:
            all_.append(np.zeros_like(all_[0]))
        Image.fromarray(np.concatenate([np.concatenate(all_[k:k + w], 1) for k in range(0, len(all_), w)], 0)).save(test / "all.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main() if len(sys.argv) > 1 else __doc__)
