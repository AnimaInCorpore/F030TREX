#!/usr/bin/env python3
"""Turns the machine code of a PlayStation program into C (docs/ps1port.md).

    translate.py PROGRAM.EXE OUTPUT_DIRECTORY TRACE_DIRECTORY...

A TRACE_DIRECTORY is what tools/ps1ref/psx.cpp leaves with its option `trace`: where jumps through
registers went, which instructions reach the hardware and how addresses were aligned.  Neither the
program nor anything made from it may go into this repository.

Every function becomes a C function.  Its registers are local variables, so that the compiler can put
them where the 68030 is fast.  What a function takes and returns is found by following the registers
through the whole program:
  - it takes the registers it reads before it writes them,
  - it returns those it changes and a caller reads afterwards,
  - what it only saves and restores, it neither takes nor returns, and that is left out.

OUTPUT_DIRECTORY gets code.h, code0.c ... and functions.txt.  What the C expects of its surroundings
(memory, geometry unit, BIOS, hardware) is in runtime/machine.h.
"""

import argparse
import re
import struct
import sys
from array import array
from pathlib import Path

NAMES = ("zero at v0 v1 a0 a1 a2 a3 t0 t1 t2 t3 t4 t5 t6 t7 s0 s1 s2 s3 s4 s5 s6 s7 t8 t9 k0 k1 gp sp fp ra hi lo").split()
ZERO, AT, V0, V1, A0, A1, A2, A3 = range(8)
S0 = 16
GP, SP, FP, RA, HI, LO = 28, 29, 30, 31, 32, 33
LOADS = {32: "LB", 33: "LH", 34: "LWL", 35: "LW", 36: "LBU", 37: "LHU", 38: "LWR"}
STORES = {40: "SB", 41: "SH", 42: "SWL", 43: "SW", 46: "SWR"}
M32 = 0xFFFFFFFF


def bits(*regs):
    return sum(1 << r for r in set(regs) if r)


# What a function that keeps to the compiler's rules may change, and what one gets that is called through a pointer
CLOBBERED = bits(AT, V0, V1, *range(4, 16), 24, 25, HI, LO)
ARGUMENTS = bits(A0, A1, A2, A3)
KEPT = bits(*range(16, 24), GP, FP)


class Ins:
    """One instruction"""
    __slots__ = "at w op s t d h f im si reads writes jump target cond pair".split()

    def __init__(self, at, w):
        self.at, self.w = at, w
        self.op, self.s, self.t, self.d, self.h, self.f = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
        self.im = w & 0xFFFF
        self.si = self.im - 0x10000 if self.im & 0x8000 else self.im
        op, s, t, d, f = self.op, self.s, self.t, self.d, self.f
        r, wr, self.jump, self.target, self.cond = 0, 0, None, None, None
        self.pair = None                        # LWL and LWR of one word: "first" stands for both, "second" for nothing
        if op == 0:
            if f in (0, 2, 3):
                r, wr = bits(t), bits(d)
            elif f in (4, 6, 7) or 32 <= f <= 39 or f in (42, 43):
                r, wr = bits(s, t), bits(d)
            elif f == 8:
                if not s:
                    raise ValueError("%08x at %08x" % (w, at))
                self.jump, r = "jr", bits(s)
            elif f == 9:
                self.jump, r, wr = "jalr" if s != RA else "jr", bits(s), bits(d)      # through RA: back, and D says from where
            elif f in (16, 18):
                r, wr = bits(HI if f == 16 else LO), bits(d)
            elif f in (17, 19):
                r, wr = bits(s), bits(HI if f == 17 else LO)
            elif 24 <= f <= 27:
                r, wr = bits(s, t), bits(HI, LO)
            elif f == 12:
                r, wr = bits(A0, A1, A2, A3), bits(V0)
            elif f == 13 or 48 <= f <= 54 and f != 53 and w >> 16 == 0:     # break; a trap that is always or never taken
                pass
            else:
                raise ValueError("%08x at %08x" % (w, at))
        elif op == 1:
            if t & 0x1E not in (0, 0x10):
                raise ValueError("%08x at %08x" % (w, at))
            r, self.target = bits(s), at + 4 + 4 * self.si
            self.jump, self.cond = ("b" if t < 2 else "bal"), ("%s", ">=" if t & 1 else "<")
        elif op in (2, 3):
            self.jump, self.target = "j" if op == 2 else "jal", at & 0xF0000000 | (w & 0x3FFFFFF) << 2
        elif 4 <= op <= 7:
            r = bits(s, t) if op < 6 else bits(s)
            self.jump, self.target, self.cond = "b", at + 4 + 4 * self.si, {4: "==", 5: "!=", 6: "<=", 7: ">"}[op]
        elif 8 <= op <= 15:
            r, wr = (bits(s) if op < 15 else 0), bits(t)
        elif op == 16:
            if s == 0:
                wr = bits(t)
            elif s == 4:
                r = bits(t)
            elif s != 16:
                raise ValueError("%08x at %08x" % (w, at))
        elif op == 18:
            if not w >> 25 & 1:
                if s in (0, 2):
                    wr = bits(t)
                elif s in (4, 6):
                    r = bits(t)
                else:
                    raise ValueError("%08x at %08x" % (w, at))
        elif op in LOADS:
            r, wr = bits(s, t) if op in (34, 38) else bits(s), bits(t)
        elif op in STORES:
            r = bits(s, t)
        elif op in (50, 58):
            r = bits(s)
        else:
            raise ValueError("%08x at %08x" % (w, at))
        self.reads, self.writes = r, wr

    def always(self):
        """A branch that is none"""
        return self.jump == "j" or self.jump == "b" and (
            self.op == 4 and self.s == self.t or self.op == 1 and self.s == 0 and self.t & 1 or self.op == 6 and self.s == 0)


class Stage:
    """What the memory of a traced run was from one change of its code to the next, and what ran then"""

    def __init__(self, ram, run):
        self.ram = array("I", ram.read_bytes())
        data = run.read_bytes()
        self.counts, self.facts = array("I", data[:0x200000]), data[0x200000:0x280000]
        self.jumps = {}
        for at, to, _ in struct.iter_unpack("<3I", data[0x280000:]):
            self.jumps.setdefault(at & 0x1FFFFF, set()).add(to)


class Any:
    """What a call may reach that hands over all registers as they are: like one function that takes and changes what any of them does"""
    def __init__(self, functions):
        self.functions = functions

    def all(self, what):
        x = 0
        for f in self.functions:
            x |= getattr(f, what)
        return x

    takes, gives, changes = (property(lambda self, w=w: self.all(w)) for w in ("takes", "gives", "changes"))
    own_gp = False


class Program:
    """The code of a program.  Most of it lies at one place for good.  Where the program loads code itself, or puts other
    code in its place, is an area; what lay there at each stage of the traces has addresses of its own here: those of
    stage N are 0x200000 * (N + 1) higher.  So an address is one of three things: a place that is there for good, one
    with its stage, or one in an area without a stage; which code is there is then only known when the program runs"""

    def __init__(self, path, traces, words={}, calls_too={}):
        d = open(path, "rb").read()
        self.entry, self.gp, first, size = struct.unpack_from("<4I", d, 16)
        self.sp, = struct.unpack_from("<I", d, 48)
        size = min(size, len(d) - 2048) & ~3
        self.words = array("I", bytes(0x200000))        # of all memory
        self.words[(first & 0x1FFFFF) >> 2:(first & 0x1FFFFF) + size >> 2] = array("I", d[2048:2048 + size])
        self.first, self.file = first, (first, first + size)
        self.jumps, self.facts, self.counts, self.bios = {}, bytearray(0x80000), [0] * 0x80000, set()
        self.stages = []
        for t in traces:
            for line in open(Path(t) / "jumps.txt"):
                k = line.split()
                if k[0] == "bios":
                    self.bios.add(k[1])
                else:
                    self.jumps.setdefault(int(k[0], 16), set()).add(int(k[1], 16))
            for k, b in enumerate((Path(t) / "facts.bin").read_bytes()):
                self.facts[k] |= b
            data = (Path(t) / "counts.bin").read_bytes()
            for k, n in enumerate(struct.unpack("<%dI" % (len(data) // 4), data)):
                if n:
                    self.counts[k] += n
            for ram in sorted(Path(t).glob("[0-9][0-9][0-9].ram")):
                self.stages.append(Stage(ram, ram.with_suffix(".run")))
        self.find_areas()
        self.altered = {0x80000000 | a & 0x1FFFFC for a in words}
        self.changed = {}                       # in an area: where that instruction is, at whichever stage
        for a, w in words.items():
            if self.area(a):
                self.changed.update({a + 0x200000 * (s + 1): w[1] for s in self.active[self.area(a)] if self.stages[s].ram[(a & 0x1FFFFF) >> 2] == w[0]})
            else:
                self.words[(a & 0x1FFFFF) >> 2] = w[1]
        # Sony's libraries put code of theirs for the pads into the BIOS's memory from 0xdf80 on: ori $v0, $zero, 0xdf80 becomes
        # lw $v0, 0x13c($zero), where kernel.c has the address of a place that is free
        for x, words in list(self.parts()):
            for k, w in enumerate(words):
                if w == 0x3402DF80:
                    if x < 0x80200000:
                        self.words[(x & 0x1FFFFF) + 4 * k >> 2] = 0x8C02013C
                    else:
                        self.changed[x + 4 * k] = 0x8C02013C
        # Sony's CdReadSync reads all once more if it is asked 60 blanks after the last sector or 1200 after the start, though
        # everything may be there: a game that needs longer for something else would get its data twice
        for x, y in self.places:
            k, n = (x & 0x1FFFFF) >> 2, (y & 0x1FFFFF) >> 2
            for i in range(k, n):
                if self.words[i] >> 26 == 9 and self.words[i] & 0xFFFF == 1200:
                    j = next((j for j in range(i, min(i + 30, n)) if self.words[j] >> 26 == 9 and self.words[j] & 0xFFFF == 60), None)
                    if j:
                        for m in i, j:
                            self.words[m] |= 0x7FFF
                            self.altered.add(0x80000000 + 4 * m)
        for s, stage in enumerate(self.stages):
            for at, to in stage.jumps.items():
                at += 0x80000000
                if self.area(at):
                    at += 0x200000 * (s + 1)
                    self.jumps.setdefault(at, set()).update(self.place(at, x) or x for x in to)
        for at in [at for at in self.jumps if at < 0x80200000 and self.area(at)]:   # without a stage
            del self.jumps[at]
        self.decoded, self.same, self.ones, self.certain = {}, {}, {}, {}
        self.numbers, self.known, self.kinds, self.calls_too = {}, {}, [], calls_too   # for `part`
        self.switches, self.wide, self.marked, self.skips = {}, {}, set(), set()
        self.code, self.untold = {}, []         # what is code, for `told`
        self.bases = self.table_bases()
        self.functions = {}
        start = self.entry                      # the start of the program sets GP
        for a in list(range(start, start + 512, 4)) + list(range(*self.file, 4))[:-1]:
            w, v = self.word(a), self.word(a + 4)
            if w >> 16 == 0x3C1C and v >> 16 == 0x279C:
                self.gp = ((w & 0xFFFF) << 16) + ((v & 0xFFFF ^ 0x8000) - 0x8000) & M32
                break

    # ---- Code that comes and goes ----
    def find_areas(self):
        """Where other code ran than what the program's file has there"""
        self.places, self.areas, self.active = [self.file], [], {}
        file, words, foreign, ran = range(self.file[0] & 0x1FFFFF, self.file[1] & 0x1FFFFF), self.words, set(), set()
        for stage in self.stages:
            now = [k for k, n in enumerate(stage.counts) if n and k >= 0x4000]
            other = {k for k in now if 4 * k not in file or stage.ram[k] != words[k]}
            foreign |= other
            ran |= set(now) - other
        spans = []
        for k in sorted(foreign):
            if spans and k - spans[-1][1] < 0x400:
                spans[-1][1] = k + 1
            else:
                spans.append([k, k + 1])
        blocks = lambda k: range(k & ~63, (k & ~63) + 64)
        for n, span in enumerate(spans):        # what lies around it and came with it, though it never ran
            for side, step in (0, -64), (1, 64):
                for _ in range(256):
                    b = blocks(span[side] - 1 if side == 0 else span[side])
                    edge = spans[n + step // 64] if 0 <= n + step // 64 < len(spans) else None
                    if b[0] < 0x4000 or b[-1] >= 0x7FF00 or any(k in ran for k in b) or edge and edge[0] <= b[-1] and b[0] < edge[1] or not any(s.ram[b[0]:b[-1] + 1] != words[b[0]:b[-1] + 1] for s in self.stages):
                        break
                    span[side] = b[0] if side == 0 else b[-1] + 1
        for span in spans:                      # whole functions: up to behind another's end
            ends = lambda k: all(s.ram[k - 2] == 0x03E00008 for s in self.stages)
            for side, step in (0, -1), (1, 1):
                for _ in range(4096):
                    if span[side] <= 0x4002 or span[side] >= 0x7FFF0 or ends(span[side]):
                        break
                    span[side] += step
        for n in range(len(spans) - 1, 0, -1):
            if spans[n][0] <= spans[n - 1][1]:
                spans[n - 1][1] = spans.pop(n)[1]
        for a, b in spans:
            using = [s for s, stage in enumerate(self.stages) if any(stage.counts[a:b])]
            area = 0x80000000 + 4 * a, 0x80000000 + 4 * b
            if all(self.stages[s].ram[a:b] == self.stages[using[0]].ram[a:b] for s in using):       # as good as the program's own
                words[a:b] = self.stages[using[0]].ram[a:b]
                self.places.append(area)
            else:
                self.areas.append(area)
                self.active[area] = using
        out = []
        for x, y in self.places:                # the file without the areas
            for a, b in sorted(self.areas):
                if a < y and b > x:
                    if a > x:
                        out.append((x, a))
                    x = max(x, min(b, y))
            if x < y:
                out.append((x, y))
        self.places = sorted(out)

    def real(self, a):
        """The address in the original"""
        return a if a < 0x80200000 else 0x80000000 | a & 0x1FFFFF

    def area(self, a):
        """The area in which A lies, with or without a stage"""
        if a < 0x80000000 or (a - 0x80000000 >> 21) > len(self.stages):
            return None
        a = self.real(a)
        return next((x for x in self.areas if x[0] <= a < x[1]), None)

    def place(self, at, a):
        """What is meant by address A in the code at AT: None if that is not known"""
        if any(x <= a < y for x, y in self.places):
            return a
        if at >= 0x80200000 and a < 0x80200000 and self.area(a) and self.area(a) == self.area(at):
            return a + (at - self.real(at))
        return None

    def part(self, a, s):
        """The function at A, an address in an area, as it is at stage S, without those that it calls: a number, the same for
        the same words; self.kinds has its instructions, all of its words and what it calls"""
        if (a, s) in self.numbers:
            return self.numbers[a, s]
        ram = self.stages[s].ram
        for n in self.known.get(a, ()):
            if all(ram[(x & 0x1FFFFF) >> 2] == w for x, w in self.kinds[n][1].items()):
                self.numbers[a, s] = n
                return n
        (first, last), off = self.area(a), 0x200000 * (s + 1)
        code, words, calls, queue = {}, {}, [], [a]
        while queue:
            x = queue.pop()
            while first <= x < last and x not in code:
                w = words[x] = ram[(x & 0x1FFFFF) >> 2]
                try:
                    i = Ins(x, w)
                except ValueError:
                    break
                code[x] = w
                if i.target:
                    (calls if i.jump == "jal" else queue).append(i.target)
                if i.jump == "jr" or i.always():
                    if x + 4 < last:
                        code[x + 4] = words[x + 4] = ram[(x + 4 & 0x1FFFFF) >> 2]
                    if i.jump == "jr" and i.s != RA:        # a switch: what lies behind it, too, and what is called there
                        for y in range(x, min(x + 0x400, last), 4):
                            w = words[y] = ram[(y & 0x1FFFFF) >> 2]
                            if w >> 26 == 3:
                                calls.append(0x80000000 | (w & 0x3FFFFFF) << 2)
                        queue += [self.real(t) for t in self.went(x + off)]
                    break
                x += 4
        n = self.numbers[a, s] = len(self.kinds)
        self.known.setdefault(a, []).append(n)
        self.kinds.append((code, words, []))
        self.kinds[n][2].extend(x for x in dict.fromkeys(calls + sorted(self.calls_too.get(self.kind(n), ()))) if first <= x < last)
        return n

    def kind(self, n):
        """The name of that number, the same in each run"""
        words = self.kinds[n][1]
        return next(iter(words)), hash(tuple(sorted(words.items())))

    def reach(self, a, s):
        """All that the function at A in an area can come to there at stage S: the numbers of the functions, the near ones first"""
        out, seen = [self.part(a, s)], {a}
        for n in out:
            for x in self.kinds[n][2]:
                if x not in seen:
                    seen.add(x)
                    out.append(self.part(x, s))
        return out

    def one(self, a):
        """The same function may be there at several stages: the first of them that is just like it"""
        if not self.area(a):
            return a
        if a < 0x80200000:
            return self.sure(a)
        if a not in self.ones:
            k = (a & 0x1FFFFF) >> 2
            w = self.stages[(a - 0x80000000 >> 21) - 1].ram[k]
            if sum(self.stages[s].ram[k] == w for s in self.active[self.area(a)]) < 2:
                self.ones[a] = a                # nowhere else: most of what several programs have at one place
            else:
                self.ones[a] = self.same.setdefault((self.real(a), frozenset(self.reach(self.real(a), (a - 0x80000000 >> 21) - 1))), a)
        return self.ones[a]

    def mixed(self):
        """Calls from a function that stands for several stages to one that is not the same at all of them: must be none"""
        out = []
        for e, f in self.functions.items():
            if e < 0x80200000 or not self.area(e):
                continue
            here = [s for s in self.active[self.area(e)] if self.one(self.real(e) + 0x200000 * (s + 1)) == e]
            for at, to in f.calls.items():
                if to and to >= 0x80200000 and self.area(to) and any(self.one(self.real(to) + 0x200000 * (s + 1)) != self.one(to) for s in here):
                    out.append((e, at, to))
        return out

    def versions(self, a):
        """All that may be meant by the function at A, an address in an area"""
        out = []
        for s in self.active[self.area(a)]:
            v = a + 0x200000 * (s + 1)
            if self.word(v) and (self.count(v) or self.plausible(v)):
                out.append(self.one(v))
        return list(dict.fromkeys(out))

    def sure(self, a):
        """The function at A, an address in an area, if it is the same whatever was there; else A"""
        if a not in self.certain:
            all_ = [a + 0x200000 * (s + 1) for s in self.active[self.area(a)]]
            same = {self.one(v) if self.word(v) and (self.count(v) or self.plausible(v)) else 0 for v in all_}
            self.certain[a] = min(same) or a if len(same) == 1 else a
        return self.certain[a]

    def like(self, a):
        """The stages at which the instruction at A is the same"""
        w, k = self.word(a), (a & 0x1FFFFF) >> 2
        return [self.stages[s] for s in self.active.get(self.area(a), ()) if self.stages[s].ram[k] == w]

    def count(self, a):
        k = (a & 0x1FFFFF) >> 2
        return self.counts[k] if a < 0x80200000 else sum(s.counts[k] for s in self.like(a))

    def fact(self, a):
        k, x = (a & 0x1FFFFF) >> 2, 0
        if a < 0x80200000:
            return self.facts[k]
        for s in self.like(a):
            x |= s.facts[k]
        return x

    def went(self, a):
        """Where the jump at A went in the traces"""
        if a < 0x80200000:
            return self.jumps.get(a, ())
        return {self.place(a, x) or x for s in self.like(a) for x in s.jumps.get(a & 0x1FFFFF, ())}

    def table_bases(self):
        """Constants shortly before jumps through registers: a switch's table may lie outside of what is known as code"""
        out = set()
        for _, words in self.parts():
            for k, w in enumerate(words):
                if w >> 26 == 0 and w & 63 == 8 and w >> 21 & 31 != RA:
                    regs = {}
                    for v in words[max(k - 14, 0):k]:
                        s, t = v >> 21 & 31, v >> 16 & 31
                        if v >> 26 == 15:
                            regs[t] = (v & 0xFFFF) << 16
                        elif v >> 26 == 9 and s in regs:
                            regs[t] = regs[s] + ((v & 0xFFFF ^ 0x8000) - 0x8000) & M32
                        out |= {a for a in regs.values() if 0x80010000 <= a < 0x80200000}
        return out

    def table_words(self, jr, at):
        """The words at AT as the code at JR finds them, one try after the other"""
        k = (at & 0x1FFFFF) >> 2
        if jr >= 0x80200000:
            yield self.stages[(jr - 0x80000000 >> 21) - 1].ram[k:k + 512]
            return
        if any(x <= at < y for x, y in self.places):
            yield self.words[k:k + 512]
        for stage in sorted(self.stages, key=lambda s: -s.counts[(jr & 0x1FFFFF) >> 2]):
            if stage.ram[(jr & 0x1FFFFF) >> 2] == self.word(jr):
                yield stage.ram[k:k + 512]

    # ---- Its instructions ----
    def inside(self, a):
        return not a & 3 and (any(x <= a < y for x, y in self.places) if a < 0x80200000 else self.area(a) is not None)

    def word(self, a):
        return self.words[(a & 0x1FFFFF) >> 2] if a < 0x80200000 else self.changed[a] if a in self.changed else self.stages[(a - 0x80000000 >> 21) - 1].ram[(a & 0x1FFFFF) >> 2]

    def parts(self):
        """All stretches of code with their words: for good, or of a stage"""
        for x, y in self.places:
            yield x, self.words[(x & 0x1FFFFF) >> 2:(y & 0x1FFFFF) >> 2]
        for x, y in self.areas:
            for s in self.active[x, y]:
                yield x + 0x200000 * (s + 1), self.stages[s].ram[(x & 0x1FFFFF) >> 2:(y & 0x1FFFFF) >> 2]

    def ins(self, a):
        i = self.decoded.get(a)
        if i is None:
            i = self.decoded[a] = Ins(a, self.word(a))
            if i.op in (2, 3):
                to = 0x80000000 | (i.w & 0x3FFFFFF) << 2 if i.w & 0x3FFFFFF > 0x400 else (i.w & 0x3FFFFFF) << 2
                if to >= 0x80200000 or to < 0x80010000 and to not in (0xA0, 0xB0, 0xC0):
                    raise ValueError("%08x at %08x" % (i.w, a))
                i.target = self.place(a, to) or to
                if i.op == 3:
                    i.target = self.one(i.target)
        return i

    def bare(self, a):
        """A branch with another branch in its slot.  Where it is taken and the second too, the instruction there runs
        twice; that is only known for both going to the same place"""
        i, j = self.ins(a), self.ins(a + 4)
        if not j.jump:
            return False
        if i.jump == "b" and j.jump == "b" and i.target == j.target and not self.ins(i.target).jump:
            return True
        raise ValueError("jump in a slot at %08x" % a)

    def slot(self, a):
        """What is done together with the jump at A"""
        return Ins(a + 4, 0) if self.bare(a) else self.ins(a + 4)

    def after(self, a):
        return a + 4 if self.bare(a) else a + 8

    def pairs(self):
        """Words that may lie anywhere are read and written by two instructions"""
        for a, w in ((a + 4 * k, w) for a, words in self.parts() for k, w in enumerate(words)):
            op = w >> 26
            if op not in (34, 38, 42, 46):
                continue
            i = self.ins(a)
            if i.pair:
                continue
            for b in range(a + 4, a + 28, 4):
                try:
                    j = self.ins(b) if self.inside(b) else None
                except ValueError:
                    break
                if not j:
                    break
                if j.op == {34: 38, 38: 34, 42: 46, 46: 42}[op] and j.t == i.t and j.s == i.s and (
                        i.si - j.si == 3 if op in (34, 42) else j.si - i.si == 3):
                    i.pair, j.pair = "first", "second"
                    if op in (34, 38):
                        i.reads, i.writes, j.reads, j.writes = bits(i.s), bits(i.t), bits(i.t), bits(i.t)
                    else:
                        j.reads = 0
                    break
                if j.jump or (j.reads | j.writes) & bits(i.t) and op in (34, 38) or j.writes & bits(i.t, i.s):
                    break

    def interrupts(self):
        """What the system's interrupt handler jumps to.  A program calls setjmp and hands what that filled to the
        BIOS (HookEntryInt); an interrupt then returns from setjmp a second time, and the function called there and
        only there does the work.  So the C calls that function itself, and setjmp only ever returns 0."""
        self.setjmp, self.handlers = set(), []
        there = [a for x, y in self.places for a in range(x, y, 4)]
        self.handler(there, there)
        for s in range(len(self.stages)):       # several programs at one place have one each
            code = [a + 0x200000 * (s + 1) for x, y in self.areas if s in self.active[x, y] for a in range(x, y, 4)]
            n = len(self.handlers)
            self.handler(code, there + code)
            self.handlers[n:] = [(s, h) for _, h in self.handlers[n:] if self.stages[s].counts[(h & 0x1FFFFF) >> 2]]    # not another one's that still lies there

    def handler(self, code, callers):
        call = lambda a: self.place(a, x) or x if (x := 0x80000000 | (self.word(a) & 0x3FFFFFF) << 2) and self.word(a) >> 26 == 3 else 0
        news = set()
        for a in code[:-2]:
            w, v, u = self.word(a), self.word(a + 4), self.word(a + 8)
            if w == 0xAC9F0000 and v == 0xAC9C002C and u == 0xAC9D0004 or w == 0x240A00A0 and v == 0x01400008 and u & 0xFFFF == 0x13:
                news.add(a)
        self.setjmp |= news
        for a in callers:
            if call(a) in news:
                n = [self.word(a + 4 * k) for k in range(2, 6)]
                if n[0] >> 16 != 0x1040:
                    continue
                if call(a + 16):
                    self.handlers.append((None, call(a + 16)))
                    continue
                # it stands right there, up to the call that ends an interrupt (B0:17) and never comes back
                end = a + 12 + 4 * (n[0] & 0xFFFF)
                self.handlers.append((None, a + 12))
                for m in range(end - 24, end, 4):
                    to = call(m)
                    if to and self.word(to) & 0xFFFF == 0xB0 and self.word(to + 8) & 0xFFFF == 0x17:
                        if m >= 0x80200000:
                            self.changed[m] = 0x03E00008
                        else:
                            self.words[(m & 0x1FFFFF) >> 2] = 0x03E00008
                        break
                else:
                    raise ValueError("the interrupt handler's end")

    def told(self, v, starts):
        """Words by which the function V at one of the stages is told from what else may lie there: no first ones, as the Falcon
        puts pointers there"""
        at = self.real(v)
        mine, checks = {}, []
        others = [] if self.one(at) == v else [self.stages[s].ram for s in self.active[self.area(at)] if self.one(at + 0x200000 * (s + 1)) != v]
        if self.one(at) != v:                   # by its own instructions if they will do, else by those of what it calls, else by what lies behind switches
            parts = [self.kinds[n] for n in self.reach(at, (v - 0x80000000 >> 21) - 1)]
            for words in parts[0][0], {x: w for p in parts for x, w in p[0].items()}, {x: w for p in parts for x, w in p[1].items()}:
                while others or not checks:
                    x = max((x for x in sorted(words) if x not in starts and x not in checks), key=lambda x: sum(ram[(x & 0x1FFFFF) >> 2] != words[x] for ram in others), default=None)
                    if x is None or others and all(ram[(x & 0x1FFFFF) >> 2] == words[x] for ram in others):
                        break
                    checks.append(x)
                    mine[x] = words[x]
                    others = [ram for ram in others if ram[(x & 0x1FFFFF) >> 2] == words[x]]
        if others and self.one(at) != v:        # it is too short for that, or both are alike: by the code around it
            if not self.code:
                for f in self.functions.values():
                    for x in f.at:
                        self.code.setdefault(self.real(x), set()).add(self.word(x))
            own = [self.stages[s].ram for s in self.active[self.area(at)] if self.one(at + 0x200000 * (s + 1)) == v]
            for x in sorted(range(max(self.area(at)[0], at - 4096), min(self.area(at)[1], at + 4096), 4), key=lambda x: abs(x - at)):
                w = own[0][(x & 0x1FFFFF) >> 2]
                if x not in starts and x not in checks and w in self.code.get(x, ()) and all(ram[(x & 0x1FFFFF) >> 2] == w for ram in own) and any(ram[(x & 0x1FFFFF) >> 2] != w for ram in others):
                    checks.append(x)
                    mine[x] = w
                    others = [ram for ram in others if ram[(x & 0x1FFFFF) >> 2] == w]
                    if not others:
                        break
        if others and self.one(at) != v:
            self.untold.append(v)
        return " && ".join("LW(0x%08xu) == 0x%08xu" % (x, mine[x]) for x in checks) or "1"

    def choices(self, versions, starts):
        """Of the VERSIONS of what lies at an address, each with its words; the ones that cannot be told from all others come last"""
        return sorted([(self.told(v, starts), v) for v in versions], key=lambda c: c[1] in self.untold)

    def meets(self, a, to):
        """The function that the call at A, which goes to TO, comes to"""
        return self.functions.get(to) if to else self.wide.get(a)

    # ---- Where functions begin ----
    def find(self, extra):
        """All that is called, and what looks like a pointer to a function"""
        queue, seen = [self.entry] + extra + sorted(self.marked), set()
        self.looked_at = seen
        self.pointed = set()
        for at, to in self.jumps.items():
            if self.inside(at) and self.word(at) & 63 == 9:
                queue += to
        own, anywhere, coming = set(), set(), set()         # addresses that the words of the program have, or two instructions
        for first, words in self.parts():
            after = set()                       # just behind another function's end
            for k, w in enumerate(words):
                if w == 0x03E00008:
                    j = k + 2
                    while j < len(words) and words[j] == 0:
                        j += 1
                        after.add(self.real(first) + 4 * j)
                    after.add(self.real(first) + 4 * j)
            found = {w for w in words if 0x80010000 <= w < 0x80200000}
            for k in range(len(words) - 1):     # lui, addiu
                w = words[k]
                if w >> 26 == 15 and w >> 16 & 31:
                    for m in range(k + 1, min(k + 9, len(words))):
                        v = words[m]
                        if v >> 26 == 9 and v >> 21 & 31 == w >> 16 & 31:
                            found.add(((w & 0xFFFF) << 16) + ((v & 0xFFFF ^ 0x8000) - 0x8000) & M32)
                            break
            if first < 0x80200000:
                own |= after
                anywhere |= found
            else:                               # what an area's words point to there
                coming |= after
                self.pointed |= {self.one(self.place(first, a)) for a in found & after if self.place(first, a)}
        self.pointed |= {a for a in anywhere & own if self.inside(a)}
        self.starts = own
        for to in self.jumps.values():
            self.pointed |= {self.one(a) for a in to if a in own and self.inside(a)}
        queue += {a for a in anywhere if a in coming}
        self.entries, self.unsure = set(), {}
        while True:
            while queue:
                a = queue.pop()
                a = self.one(a)
                if a < 0x80200000 and self.area(a):     # any of what may lie there
                    if a not in self.unsure:
                        self.unsure[a] = self.versions(a)
                        self.pointed.update(self.unsure[a])
                        queue += self.unsure[a]
                    continue
                if a in self.entries or not self.inside(a):
                    continue
                self.entries.add(a)
                queue += self.calls_from(a, seen)
            left = [a for a in self.pointed if a not in self.entries and self.plausible(a)]
            if not left:
                break
            queue = left

    def around(self, base):
        """Where the jumps near BASE went in the traces, if BASE is what they add their offsets to"""
        out = set()
        for at, to in self.jumps.items():
            if self.inside(at) and abs(at - base) < 0x2000 and self.word(at) & 63 == 8 and self.word(at) >> 26 == 0:
                out |= {t for t in to if base <= t < base + 0x4000}
        return sorted(out)

    def steps(self, jr, base, step):
        """Where the jump JR may go that adds a multiple of STEP to BASE.  A row of branches there is taken as far as it
        goes; a loop written out up to one step more than was seen, or down to where the code before BASE begins"""
        out = {t for t in self.went(jr) if self.inside(t)}
        always = lambda a: self.inside(a) and self.word(a) >> 16 in (0x0401, 0x1000)
        if step >= 0 and always(base) and always(base + 8):
            a, step = base, max(step, 8)
            while always(a) and a < base + 1024:
                out.add(a)
                a += step
            return sorted(out | ({a} if self.plausible(a) else set()))
        if not step or step < 0 and any(t > base for t in out):
            return []
        a, end = base, max(out, default=base) + step
        while (a <= end if step > 0 else a > base - 400) and self.inside(a) and self.plausible(a):
            out.add(a)
            if step < 0 and any(w >> 26 == 0 and w & 63 == 8 or w >> 16 in (0x0401, 0x1000) for w in (self.word(a - 8),)):
                break                           # the slot of the jump before ends there
            a += step
        return sorted(out)

    def plausible(self, a):
        """Does what lies there look like a function: valid up to a return?"""
        for k in range(4000):
            if not self.inside(a + 4 * k):
                return False
            try:
                i = self.ins(a + 4 * k)
            except ValueError:
                return False
            if i.w == 0x03E00008 or i.jump in ("j", "jr"):
                return True
        return False

    def calls_from(self, a, seen):
        """Targets of the calls reachable from there, without the functions' borders being known yet"""
        out, queue = [], [a]
        while queue:
            a = queue.pop()
            while self.inside(a) and a not in seen:
                seen.add(a)
                try:
                    i = self.ins(a)
                except ValueError:
                    break
                if i.jump == "jal":
                    out.append(i.target)
                elif i.jump == "bal":           # assembler's own small subroutine: a part of the same function
                    queue.append(i.target)
                elif i.jump == "b":
                    queue.append(i.target)
                elif i.jump == "j":
                    queue.append(i.target)
                if i.jump == "jr" or i.always():
                    if self.inside(a + 4):
                        seen.add(a + 4)
                    queue += self.went(a)
                    queue += self.switches.get(a, ())
                    break
                a += 4
        return out


UNKNOWN = ("?",)


def fast(where):
    """Is this place in the fast memory?  Routines in assembler save registers there"""
    return where[0] == "c" and 0x1F800000 <= where[1] < 0x1F800400


class Function:
    def __init__(self, program, entry):
        self.p, self.entry = program, entry
        self.tables = {}                        # of a jr: address of the table and its targets
        self.made_in = {}                       # the constants by the register they were made in
        self.single = set()                     # those that always go to the same place
        self.guessed, self.made = set(), set()  # those whose targets are only known from the traces; constants that look like places in it
        self.takes, self.gives, self.changes = 0, 0, 0
        self.own_gp = False                     # it is called with something else in GP
        self.returns = set()                    # behind each BAL to a part of itself: RA is a register like others then
        self.study()

    def study(self):
        """Its instructions and what registers hold there, with what is known of the functions it calls"""
        while True:
            self.walk()
            self.follow()
            if not self.more:
                break
        self.tables = {a: t for a, t in self.tables.items() if a in self.at}    # a guess may have led to some
        self.links()

    # ---- What belongs to it ----
    def walk(self):
        p, self.at, queue, self.labels = self.p, set(), [self.entry], set()
        self.slots, self.next = set(), {}
        while queue:
            a = queue.pop()
            while a not in self.at:
                i = p.ins(a)
                self.at.add(a)
                if not i.jump:
                    self.next[a] = [a + 4]
                    a += 4
                    if a in self.at:
                        self.labels.add(a)
                    continue
                if not p.bare(a):
                    self.slots.add(a + 4)
                to = []
                if i.jump in ("b", "j"):
                    if self.leaves(i.target):
                        pass
                    else:
                        to.append(i.target)
                        self.labels.add(i.target)
                        queue.append(i.target)
                if self.within(i):
                    if i.s:
                        raise ValueError("bal with a condition at %08x" % a)
                    to.append(i.target)
                    self.returns.add(a + 8)
                    for t in i.target, a + 8:
                        self.labels.add(t)
                        queue.append(t)
                if i.jump == "jr" and a in p.switches and a not in self.tables:
                    self.tables[a] = None, p.switches[a]
                if i.jump == "jr" and a in self.tables:
                    for t in self.tables[a][1]:
                        to.append(t)
                        self.labels.add(t)
                        queue.append(t)
                go = i.jump in ("jal", "bal", "jalr") and not self.within(i) or i.jump == "b" and not i.always()
                if go:
                    to.append(p.after(a))
                self.next[a] = list(dict.fromkeys(to))
                if not go:
                    break
                a = p.after(a)
                if a in self.at:
                    self.labels.add(a)
        self.order = sorted(self.at)
        for a in self.at if self.returns else ():       # any of them may be the one, or the caller
            i = p.ins(a)
            if i.jump == "jr" and i.s == RA:
                self.next[a] = sorted(self.returns)

    def within(self, i):
        """Does it call a part of its own function?"""
        return i.jump == "bal" and not self.leaves(i.target) or i.jump in ("jal", "bal") and self.p.one(i.target) in self.p.skips

    def skips(self):
        """May it go back past the one that called it?  It takes a return address out of memory that it has not put there"""
        ra = [i for i in map(self.p.ins, self.at | self.slots) if i.op in (35, 43) and i.t == RA]
        return bool(ra) and all(i.op == 35 and i.s != SP for i in ra)

    def quits(self):
        """Does it go back to the one that has started the program?  Its stack and return address are at fixed places then, where another has put them"""
        there = [i for i in map(self.p.ins, self.at | self.slots) if i.op in (35, 43) and self.notes.get(i.at) and self.notes[i.at][0][0] == "c"]
        own = {self.notes[i.at][1] for i in there if i.op == 43}        # Toshinden's drawing keeps its own there, SP by way of T0
        return {i.t for i in there if i.op == 35 and self.notes[i.at][1] not in own} >= {SP, RA} and not any(
            i.op == 43 and i.t == SP for i in map(self.p.ins, self.at | self.slots))

    def leaves(self, target):
        return target != self.entry and (self.p.one(target) in self.p.entries or not self.p.inside(target))

    # ---- What registers hold: constants, the caller's values, addresses in tables ----
    def follow(self):
        """States before every instruction that begins a block; then notes for the single instructions"""
        start = [("in", r) for r in range(34)]
        start[0] = ("c", 0)
        if not self.own_gp:
            start[GP] = "c", self.p.gp
        self.state, queue = {self.entry: (start, {})}, [self.entry]
        self.more, self.notes, self.gp_at = False, {}, {}
        heads = {self.entry} | self.labels
        while queue:
            a = queue.pop()
            regs, memory = self.state[a]
            regs, memory = list(regs), dict(memory)
            while True:
                i = self.p.ins(a)
                if i.jump:
                    self.notes[a] = regs[i.s] if i.jump in ("jr", "jalr") else None, memory.get("table")
                    self.step(self.p.slot(a), regs, memory, a)
                    if self.within(i):
                        regs[RA] = UNKNOWN
                    elif i.jump in ("jal", "bal", "jalr"):
                        to = i.target or self.meant(self.notes[a][0])
                        g = self.p.meets(a, to)
                        changes = g.changes if g else CLOBBERED
                        self.gp_at[a] = regs[GP]
                        for r in range(1, 34):
                            if changes >> r & 1:
                                regs[r] = UNKNOWN
                        regs[RA] = UNKNOWN
                        memory.pop("table", None)
                        self.forget(memory, ())
                else:
                    self.step(i, regs, memory, None)
                to = self.next[a]
                if len(to) == 1 and to[0] not in heads and not i.jump:
                    a = to[0]
                    if a in self.at:
                        continue
                for b in to:
                    if b not in heads:          # behind a branch
                        heads.add(b)
                    old = self.state.get(b)
                    if old is None:
                        self.state[b] = list(regs), dict(memory)
                        queue.append(b)
                    else:
                        r2 = [x if x == y else self.join(x, y) for x, y in zip(old[0], regs)]
                        m2 = {k: v for k, v in old[1].items() if memory.get(k) == v}
                        if r2 != old[0] or m2 != old[1]:
                            self.state[b] = r2, m2
                            queue.append(b)
                break
        for a in self.order:
            i = self.p.ins(a)
            if i.jump == "jr" and (a not in self.tables or a in self.guessed or a in self.single) and self.notes.get(a):
                value, table = self.notes[a]
                to = self.p.place(a, value[1]) if value[0] == "c" else None
                if to and set(self.p.went(a)) <= {to}:              # a plain jump
                    if self.leaves(to):
                        self.p.decoded[a] = Ins(a, 0x08000000)
                        self.p.decoded[a].target = to
                        self.more = True
                    elif self.tables.get(a) != (None, [to]):        # here; another function with the same code may go elsewhere
                        self.tables[a] = None, [to]
                        self.single.add(a)
                        self.more = True
                    continue
                if a in self.single and (value[0] == "c" or value[0] == "?"):
                    continue
                self.single.discard(a)
                if value[0] == "set":           # one of some places in it
                    targets = sorted(self.p.place(a, x) for x in value[1])
                    if targets != self.tables.get(a, (0, 0))[1]:
                        self.tables[a] = None, targets
                        self.more = True
                if value[0] == "base":          # an offset in its data, added to one of its addresses: a decoder's
                    to = self.p.place(a, value[1])  # or a number of equal steps from there, into a loop written out
                    targets = (self.p.steps(a, to, value[2]) if to else None) or self.p.around(to)
                    if targets and targets != self.tables.get(a, (0, 0))[1]:
                        self.tables[a] = None, targets
                        self.guessed.add(a)
                        self.more = True
                if value[0] == "table":
                    targets = self.table(value[1], a)
                    if targets:                 # now it is known, whatever was guessed before
                        self.tables[a] = value[1], targets
                        self.guessed.discard(a)
                        self.more = True
                if i.s != RA and value != ("in", RA) and (a not in self.tables or a in self.guessed) and not (value[0] == "base" and a in self.tables):
                    # an assembler's: a register or a word of memory says where to go on in the same routine
                    went = [t for t in self.p.went(a) if self.p.inside(t)]
                    if went and all(abs(t - a) < 0x4000 for t in went):
                        labels = {self.p.place(a, c) for c in self.made if not c & 3}
                        targets = sorted({t for t in labels if t and abs(t - a) < 0x4000 and self.p.plausible(t)} | set(went))
                        if targets != self.tables.get(a, (0, 0))[1]:
                            self.tables[a], self.more = (None, targets), True
                            self.guessed.add(a)

    def meant(self, value):
        """The function at a constant address"""
        return self.p.one(self.p.place(self.entry, value[1]) or value[1]) if value[0] == "c" else None

    def join(self, x, y):
        if x[0] in ("c", "set") and y[0] in ("c", "set"):       # both are places in the program
            both = frozenset().union(*(k[1] if k[0] == "set" else (k[1],) for k in (x, y)))
            if len(both) < 40 and all(self.p.place(self.entry, k) for k in both if not k & 3) and not any(k & 3 for k in both):
                return "set", both
        if x[0] in ("c", "sp", "low") and y[0] in ("c", "sp", "low") and x[0] != "in":
            lx, ly = (k[1] & 3 if k[0] != "sp" else k[1] & 3 for k in (x, y))
            if lx == ly:
                return "low", lx
        return UNKNOWN

    def table(self, at, jr):
        """The targets in a table of a switch: as many as lie in the program near by, at most what the check before allows"""
        most = 512
        for k in range(1, 40):
            if not self.p.inside(jr - 4 * k):
                break
            i = self.p.ins(jr - 4 * k)
            if i.op == 11 and 0 < i.im <= 512:
                most = i.im
                break
            if i.op == 0 and i.f == 43 and i.w:                     # against a constant
                last = [self.p.ins(jr - 4 * m) for m in range(k + 1, k + 6)]
                last = [j.im for j in last if j.op in (9, 13) and j.s == 0 and j.t == i.s and j.im < 512]
                if last:
                    most = last[0] + 1
                    break
            if i.op == 12 and 0 < i.im <= 2048 and not i.im & 3 and k < 6:
                most = (i.im >> 2) + 1
                break
        seen = {t for t in self.p.went(jr) if self.p.inside(t)}
        for words in () if at & 3 or not 0x80010000 <= at < 0x80200000 else self.p.table_words(jr, at):
            out = []
            for w in words[:most]:
                w = None if w & 3 else self.p.place(jr, w)
                if not w or abs(w - jr) > 0x10000:
                    break
                out.append(w)
            if out and not seen - set(out):
                break
        if out and seen - set(out):
            raise ValueError("switch at %08x goes elsewhere: %s" % (jr, " ".join("%08x" % t for t in seen - set(out))))
        return out

    def forget(self, memory, kinds):
        """What is known of memory once something may have written to it: only where registers were saved that a
        function gives back as they were, and the places of these KINDS"""
        for k in [k for k, v in memory.items() if k != "table" and k[0] not in kinds and not (
                v[0] == "in" and 16 <= v[1] <= 31 or v == ("c", self.p.gp) or v[0] == "sp" and fast(k))]:
            del memory[k]

    def step(self, i, regs, memory, jump):
        """What one instruction does to the state; notes where its address lies"""
        op, s, t, d, f = i.op, i.s, i.t, i.d, i.f
        v = None
        if op == 0:
            a, b, r = regs[s], regs[t], d
            if f in (33, 32):
                if a[0] == "c" and b[0] == "c":
                    v = "c", a[1] + b[1] & M32
                elif b == ("c", 0):
                    v = a
                elif a == ("c", 0):
                    v = b
                elif a[0] == "sp" and b[0] == "c" or b[0] == "sp" and a[0] == "c":
                    v = "sp", (a[1] + b[1] + 0x80000000 & M32) - 0x80000000
                elif any(x[0] == "c" and (x[1] in self.p.bases or self.p.place(self.entry, x[1] & ~3)) for x in (a, b)):
                    x, y = (a, b) if a[0] == "c" else (b, a)
                    v = "base", x[1], 1 << y[2] if y[0] == "low" and len(y) > 2 else 0
                elif a[0] in ("c", "sp", "low") and b[0] in ("c", "sp", "low"):
                    v = "low", a[1] + b[1] & 3
            elif f in (35, 34):
                if a[0] == "c" and b[0] == "c":
                    v = "c", a[1] - b[1] & M32
                elif b == ("c", 0):
                    v = a
                elif a[0] == "c" and not a[1] & 3 and self.p.place(self.entry, a[1]) and b[0] != "sp":
                    v = "base", a[1], -4
                elif a[0] in ("c", "sp", "low") and b[0] in ("c", "sp", "low"):
                    v = "low", a[1] - b[1] & 3
            elif f == 37:
                if a[0] == "c" and b[0] == "c":
                    v = "c", a[1] | b[1]
                elif b == ("c", 0):
                    v = a
                elif a == ("c", 0):
                    v = b
            elif f == 36 and a[0] == "c" and b[0] == "c":
                v = "c", a[1] & b[1]
            elif f == 0:
                if b[0] == "c":
                    v = "c", b[1] << i.h & M32
                elif i.h == 0:
                    v = b
                elif i.h >= 2:
                    v = "low", 0, i.h               # so many bits are clear
            elif f == 2 and b[0] == "c":
                v = "c", b[1] >> i.h
            elif f in (8, 9, 12, 13, 17, 19, 24, 25, 26, 27):
                r = 0
                if f in (17, 19):
                    r = HI if f == 17 else LO
                elif f >= 24:
                    regs[HI] = regs[LO] = UNKNOWN
                elif f == 9:
                    r = d
                elif f == 12:
                    r = V0
            if r:
                regs[r] = v or UNKNOWN
        elif op in (8, 9):
            a = regs[s]
            if a[0] == "c":
                v = "c", a[1] + i.si & M32
                self.made.add(v[1])
                self.made_in.setdefault(t, set()).add(v[1])
            elif a[0] == "sp":
                v = "sp", a[1] + i.si
            elif a == ("in", SP):
                v = "sp", i.si
            elif a[0] in ("in", "off") and i.si:        # the caller's value and a distance
                k = i.si + (a[2] if a[0] == "off" else 0)
                v = ("off", a[1], k) if k else ("in", a[1])
            elif a[0] == "low":
                v = "low", a[1] + i.si & 3
            elif a[0] == "set" and all(self.p.place(self.entry, k + i.si) for k in a[1]):
                v = "set", frozenset(k + i.si for k in a[1])
            elif i.si == 0:
                v = a
            if t:
                regs[t] = v or UNKNOWN
        elif op == 13 and regs[s][0] == "c":
            if t:
                regs[t] = "c", regs[s][1] | i.im
                self.made.add(regs[t][1])
                self.made_in.setdefault(t, set()).add(regs[t][1])
        elif op == 15:
            if t:
                regs[t] = "c", i.im << 16
        elif op in LOADS or op in STORES or op in (50, 58):
            a = regs[s]
            where = None
            if a[0] == "c":
                where = "c", a[1] + i.si & M32
            elif a[0] == "sp":
                where = "sp", a[1] + i.si
            elif a == ("in", SP):
                where = "sp", i.si
            elif a[0] in ("in", "off"):
                where = NAMES[a[1]], i.si + (a[2] if a[0] == "off" else 0)
            self.notes[i.at] = a, where, regs[t] if op in STORES else memory.get(where) if op == 35 else None
            if op in LOADS and t:
                v = UNKNOWN
                if op == 35:
                    if a[0] == "base":
                        v = "table", a[1] + i.si & M32
                    elif where in memory:
                        v = memory[where]
                    elif a[0] == "c" and where[1] in self.p.bases:      # a switch that begins with its first case
                        v = "table", where[1]
                regs[t] = v
            elif op in STORES or op == 58:
                # other names of the same place: only what lies at constant addresses and in the frame is apart
                kind = where[0] if where else None
                if kind != "sp":
                    self.forget(memory, ("c", "sp") if kind == "c" else ("sp", kind) if kind else ())
                if where:
                    memory.pop((where[0], where[1] & ~3), None)
                    if op == 43:
                        memory[where] = regs[t]
        elif i.writes:
            for r in range(1, 34):
                if i.writes >> r & 1:
                    regs[r] = UNKNOWN

    # ---- Its borders ----
    def links(self):
        """Exits, calls and what is only saved and restored"""
        self.frame()
        self.calls, self.kept = {}, M32 & ~1 | bits(HI, LO)
        for a in self.order:
            i = self.p.ins(a)
            if i.jump in ("jal", "bal") and not self.within(i):
                self.calls[a] = i.target
            elif i.jump == "jalr":
                value = self.notes[a][0] if self.notes.get(a) else UNKNOWN
                self.calls[a] = self.meant(value)
            elif i.jump in ("b", "j") and self.leaves(i.target):
                self.calls[a] = self.p.one(i.target)
            elif i.jump == "jr" and a not in self.tables:
                value = self.notes[a][0] if self.notes.get(a) else UNKNOWN
                if i.s != RA and value != ("in", RA):
                    self.calls[a] = self.meant(value)
        # at every exit: is a register what it was?
        for a, (regs, memory) in self.ends():
            for r in range(34):
                if self.kept >> r & 1 and r not in (RA, SP) and regs[r] != ("in", r) and (r != GP or regs[r] != ("c", self.p.gp)):
                    self.kept &= ~(1 << r)
            i = self.p.ins(a)
            self.kept &= ~i.writes              # a return that also says from where
            self.gp_at[a] = regs[GP]
            if i.jump in ("b", "j") or i.s != RA:       # it goes on in another function
                g = self.p.functions.get(self.calls.get(a))
                self.kept &= ~(g.changes if g else CLOBBERED)

    def frame(self):
        """What only saves the caller's registers and gives them back; depends on what the called functions take"""
        before = getattr(self, "gets", None)
        self.restored, used = set(), set()      # places in its own frame that serve nothing else
        self.gets = set()                       # loads that only give the caller a register back
        for a, n in self.notes.items():
            i = self.p.ins(a)
            if i.op == 35 and i.t != SP and n[1] is not None and n[2] == ("in", i.t) and not self.used_after(a, i.t):
                self.gets.add(a)
            if (i.op in LOADS or i.op == 50) and n[1] is not None and (n[1][0] == "sp" or fast(n[1])):
                if a in self.gets:
                    self.restored.add((n[1], i.t))
                else:
                    used.add(n[1][1] & ~3)
        self.restored = {(w, t) for w, t in self.restored if (w[1] < 0 or w[0] == "c") and w[1] not in used and all(t == u for v, u in self.restored if v == w)}
        return self.gets != before

    def used_after(self, a, r):
        """Does it still read register R when the instruction at A has written it?"""
        slot = a in self.slots and a - 4 in self.next
        queue, seen = [a - 4] if slot else [a], set()
        first = True
        while queue:
            a = queue.pop()
            if a in seen and not first:
                continue
            i = self.p.ins(a)
            if not first:
                seen.add(a)
                if i.reads >> r & 1:
                    return True
            if i.jump:
                j = self.p.slot(a)
                if not first:
                    if j.reads >> r & 1:
                        return True
                    if i.writes >> r & 1 or j.writes >> r & 1:
                        continue
                if i.jump in ("jal", "bal") and i.target in self.p.functions and self.p.functions[i.target].takes >> r & 1:
                    return True
            elif not first and i.writes >> r & 1:
                continue
            first = False
            queue += self.next.get(a, [])
        return False

    def near(self, queue, r, on):
        """From these places on (or back), is register R read (or written) by the function itself, before anything else
        writes it (or a call spoils it)?"""
        back, queue, seen = {}, list(queue), set()
        for a, to in {} if on else self.next.items():
            for b in to:
                back.setdefault(b, []).append(a)
        while queue:
            a = queue.pop()
            if a in seen:
                continue
            seen.add(a)
            i = self.p.ins(a)
            both = [i, self.p.slot(a)] if i.jump else [i]
            own = [self.own(j) for j in both]
            if on:
                if own[0][0] >> r & 1:
                    return True
                if own[0][1] >> r & 1 and not i.jump:
                    continue
                if i.jump and own[1][0] >> r & 1:
                    return True
                if i.jump and own[1][1] >> r & 1:
                    continue
            elif any(w >> r & 1 for _, w in own[bool(i.jump):]) or i.jump and not a in self.calls and own[0][1] >> r & 1:
                return True
            if a in self.calls:
                g = self.p.meets(a, self.calls[a])
                if (g.changes if g else CLOBBERED) >> r & 1:
                    continue
            queue += self.next[a] if on else back.get(a, ())
        return False

    def ends(self):
        """The states at its exits, the instruction in the slot done"""
        for head in [self.entry] + sorted(self.state.keys() - {self.entry}):
            if head not in self.state:
                continue
            regs, memory = self.state[head]
            regs, memory, a = list(regs), dict(memory), head
            while a in self.at:
                i = self.p.ins(a)
                if i.jump:
                    self.step(self.p.slot(a), regs, memory, a)
                    if i.jump == "jr" and a not in self.tables or i.jump in ("b", "j") and self.leaves(i.target):
                        yield a, (regs, memory)
                    break
                self.step(i, regs, memory, None)
                a += 4
                if a in self.state:
                    break

    def saves(self, i):
        """Does it only put a register of the caller where it gets it from in the end?"""
        if i.op != 43 or i.at not in self.notes or not i.t or i.t == RA and self.returns:
            return False
        value = self.notes[i.at][2]
        where = self.notes[i.at][1]
        return value == ("in", i.t) and (self.kept | bits(RA)) >> i.t & 1 and where is not None and (
            (where, i.t) in self.restored or i.t == RA and (where[0] == "sp" or fast(where)))

    def own(self, i):
        """Registers that an instruction reads and writes, without those it only saves"""
        r = i.reads
        if self.saves(i):
            r &= ~(1 << i.t)
        if r >> GP & 1 and self.gp_there.get(i.at):
            r &= ~(1 << GP)
        return r, i.writes

    def constant_gp(self):
        """Where GP holds what it always does"""
        self.gp_there, gp = {}, ("c", self.p.gp)
        for head in self.state:
            regs, memory = self.state[head]
            regs, memory, a = list(regs), dict(memory), head
            while a in self.at:
                i = self.p.ins(a)
                self.gp_there[a] = regs[GP] == gp and self.gp_there.get(a, True)
                if i.jump:
                    self.gp_there[a + 4] = regs[GP] == gp and self.gp_there.get(a + 4, True)
                    break
                self.step(i, regs, memory, None)
                a += 4
                if a in self.state:
                    break

    def live(self):
        """What is needed before each instruction, and of what calls change, after them.  Two kinds, in one number:
        what is really read, and above bit 40 the arguments that a function called through a pointer may take.  Those
        come from this function or its caller, never out of another call."""
        p, before, soft = self.p, dict.fromkeys(self.at, 0), 40
        both = lambda mask: mask | mask << soft
        after_call, back = {}, {}
        for a, to in self.next.items():
            for b in to:
                back.setdefault(b, []).append(a)
        queue, waiting = list(self.order), set(self.order)
        while queue:
            a = queue.pop()
            waiting.discard(a)
            i, need = p.ins(a), 0
            for b in self.next[a]:
                need |= before.get(b, 0)
            r, w = self.own(i)
            if i.jump:
                ends = i.jump == "jr" and a not in self.tables or i.jump in ("b", "j") and self.leaves(i.target)
                if a in self.calls:
                    g = p.meets(a, self.calls[a])
                    after = self.gives if ends else need
                    changes = g.changes if g else CLOBBERED
                    after_call[a] = after & changes
                    x = after & ~both(changes) | (g.takes if g else ARGUMENTS << soft)
                    if self.calls[a] in (0xA0, 0xB0, 0xC0):
                        x |= bits(9)
                    need = x | (need if ends and i.jump == "b" and not i.always() else 0)
                elif ends:
                    need |= self.gives
                r2, w2 = self.own(p.slot(a))
                need = need & ~both(w2) | r2
                need = need & ~both(w if i.jump not in ("jal", "jalr") else 0) | r
            else:
                need = need & ~both(w) | r
            need &= ~both(1)
            if need != before[a]:
                before[a] = need
                for b in back.get(a, ()):
                    if b not in waiting:
                        waiting.add(b)
                        queue.append(b)
        return before, after_call

    def webs(self):
        """How each value is made that a register holds, as far as the last two bits of addresses go: a node for each, with
        what it comes from; which of them are the addresses of loads and stores, and which are handed to functions"""
        self.made_of, self.bases, self.hands = {}, {}, []       # hands: node, function, register
        self.words, self.tested = [], set()     # evidence: nodes that are addresses of whole words; and nodes that are looked at themselves
        smaller = []                            # where half words and bytes are
        made_of = self.made_of
        for head in self.state:
            regs, memory = self.state[head]
            regs, memory, a = list(regs), dict(memory), head
            fixed = lambda x: x[1] & 3 if x[0] in ("c", "low", "sp") else 0 if x == ("in", SP) else None
            now = [(head, r) for r in range(34)]
            for r in range(1, 34):
                if fixed(regs[r]) is not None:
                    made_of[now[r]] = "fixed", fixed(regs[r])
                else:
                    made_of.setdefault(now[r], ("one of", set()))[1].update([("handed", r)] if head == self.entry else ())

            def do(i, jump):
                known, exact = [fixed(x) for x in regs], [x[1] if x[0] == "c" else None for x in regs]
                self.step(i, regs, memory, jump)
                s, t, how = i.s, i.t, None
                if i.op in LOADS or i.op in STORES or i.op in (50, 58):
                    self.bases.setdefault(i.at, set()).add(now[s])
                    if s and i.op not in (34, 38, 42, 46):
                        (self.words if i.op in (35, 43, 50, 58) else smaller).append((now[s], i.si))
                if i.op == 12 and i.im in (1, 2, 3) and s:
                    self.tested.add(now[s])     # the program itself looks where it is
                if i.op in (8, 9):
                    how = "from", now[s], i.si & 3, i.si
                elif i.op == 12 and not i.im & 3:
                    how = "fixed", 0
                elif i.op == 0 and i.f in (32, 33, 34, 35):
                    sign = 1 if i.f < 34 else -1
                    if known[t] is not None:
                        how = "from", now[s], sign * known[t] & 3, None if exact[t] is None else sign * exact[t]
                    elif known[s] is not None and sign > 0:
                        how = "from", now[t], known[s], exact[s]
                    else:
                        how = "sum", now[s], now[t], sign
                elif i.op == 0 and i.f in (36, 37) and 0 in (known[s], known[t]):
                    how = ("fixed", 0) if i.f == 36 else ("from", now[t if known[s] == 0 else s], 0, 0 if 0 in (exact[s], exact[t]) else None)
                elif i.op == 0 and i.f in (37, 38):
                    how = "mixed", now[s], now[t]
                for r in range(1, 34):
                    if i.writes >> r & 1:
                        now[r] = i.at, r, jump
                        made_of[now[r]] = how if how and r == (i.t if i.op else i.d) else ("unknown",)
                        if fixed(regs[r]) is not None:
                            made_of[now[r]] = "fixed", fixed(regs[r])
            while a in self.at:
                i = self.p.ins(a)
                if i.jump:
                    if not self.p.bare(a):
                        do(self.p.slot(a), a)
                    if a in self.calls or i.jump in ("jal", "bal", "jalr") and not self.within(i):
                        g = self.p.meets(a, self.calls.get(a))
                        self.hands += [(now[r], g, r) for r in range(1, 34)] if g and not isinstance(g, Any) else []
                        changes = g.changes if g else CLOBBERED
                        for r in range(1, 34):
                            if changes >> r & 1:
                                now[r] = a, r, "call"
                                made_of[now[r]] = "unknown",
                else:
                    do(i, None)
                to = self.next[a]
                if not i.jump and to[0] not in self.state:
                    a = to[0]
                    continue
                for b in to:
                    need = self.before.get(b, 0)
                    for r in range(1, 34):
                        if (need | need >> 40) >> r & 1:
                            way = made_of.setdefault((b, r), ("one of", set()))
                            if way[0] == "one of":
                                way[1].add(now[r])
                break
        self.hands = [(n, g, r) for n, g, r in self.hands if (g.takes | g.takes >> 40) >> r & 1]
        from_ = lambda how: how[1] if how[0] == "one of" else how[1:3] if how[0] in ("sum", "mixed") else how[1:2] if how[0] == "from" else ()
        todo, used = [n for all_ in self.bases.values() for n in all_] + [n for n, _, _ in self.hands] + list(self.tested), set()
        while todo:                             # the others say nothing about any address
            n = todo.pop()
            if n not in used:
                used.add(n)
                todo += from_(made_of.get(n, "?"))
        made_of = self.made_of = {n: how for n, how in made_of.items() if n in used}
        self.users = {}
        for n, how in made_of.items():
            for x in from_(how):
                self.users.setdefault(x, []).append(n)
        # one function for words and for what is smaller, told which it is by its caller, reads both at the same place: no evidence
        link = {n: (how[1], how[3]) for n, how in made_of.items() if how[0] == "from" and how[3] is not None}

        def place(n):
            k = 0
            while n in link:
                n, more = link[n]
                k += more
            return n, k
        ways, again = [n for n, how in made_of.items() if how[0] == "one of"], bool(smaller and self.words)
        while again:                            # where several ways meet, but all bring the same
            again, rest = False, []
            for n in ways:
                all_ = {place(x) for x in made_of[n][1]} - {(n, 0)}
                if len(all_) == 1 and next(iter(all_))[0] != n:
                    link[n], again = all_.pop(), True
                else:
                    rest.append(n)
            ways = rest
        at = lambda n, k: (lambda m, more: (m, more + k))(*place(n))
        both = {at(*x) for x in smaller} if self.words else ()
        self.words = [(n, -k & 3) for n, k in self.words if at(n, k) not in both]
        self.bad, self.handed = set(), {}
        for n in self.tested:                   # of two addresses at once, too
            how = made_of.get(n, "?")
            self.bad.update((n,) + how[1:3] if how[0] == "mixed" else (n,))

    def prove(self, more):
        """Whose last two bits are known because a whole word is read or written there, by it or by a function that gets it
        (MORE).  What has them known in two ways that do not agree can lie anywhere, and proves nothing"""
        made_of, users, evidence = self.made_of, self.users, self.words + more
        while True:
            low, bad, queue = {}, set(self.bad), []

            def know(n, x):
                if n in bad:
                    return
                if low.setdefault(n, x) != x:
                    spoil(n)
                else:
                    queue.append(n)

            def spoil(n):
                todo = [n]
                while todo:
                    n = todo.pop()
                    if n in bad:
                        continue
                    bad.add(n)
                    how = made_of.get(n, "?")
                    todo += [how[1]] if how[0] == "from" else []
                    todo += [u for u in users.get(n, ()) if made_of[u][0] == "from" or made_of[u][0] == "one of" and u in low]
            for n in self.bad:
                bad.discard(n)
                spoil(n)
            for n, x in evidence:
                know(n, x)
            done = set()
            while queue:
                n = queue.pop()
                if n in done or n in bad:
                    continue
                done.add(n)
                how = made_of.get(n, "?")
                if how[0] == "fixed" and how[1] != low[n]:
                    spoil(n)
                elif how[0] == "from":
                    know(how[1], low[n] - how[2] & 3)
                elif how[0] == "one of":
                    for x in how[1]:
                        if x in bad:
                            spoil(n)
                            break
                        know(x, low[n])
                for u in users.get(n, ()):
                    if made_of[u][0] == "from":
                        know(u, low[n] + made_of[u][2] & 3)
            if bad == self.bad:
                self.low = low
                return
            self.bad = bad

    def follow_low(self):
        """Then what follows from that: a value that may be one of several is known if all of them are, and agree"""
        made_of, users, value = self.made_of, self.users, {}       # not there: nothing speaks against anything; None: unknown

        def now(n):
            if n in self.bad:
                return None
            if n in self.low:
                return self.low[n]
            if n[0] == "handed":
                return self.handed.get(n[1], "any")
            how = made_of.get(n, ("unknown",))
            if how[0] == "fixed":
                return how[1]
            if how[0] == "from":
                x = value.get(how[1], "any")
                return x + how[2] & 3 if x in (0, 1, 2, 3) else x
            if how[0] == "sum":
                x, y = value.get(how[1], "any"), value.get(how[2], "any")
                return None if x is None or y is None else "any" if "any" in (x, y) else x + how[3] * y & 3
            if how[0] == "one of":
                all_ = {value.get(x, "any") for x in how[1]} - {"any"}
                return "any" if not all_ else all_.pop() if len(all_) == 1 else None
            return None
        queue = list(made_of) + [("handed", r) for r in range(1, 34)]
        waiting = set(queue)
        while queue:
            n = queue.pop()
            waiting.discard(n)
            x = now(n)
            if x != value.get(n, "any"):
                value[n] = x
                for u in users.get(n, ()):
                    if u not in waiting:
                        waiting.add(u)
                        queue.append(u)
        self.value = value

    def end_of(self, i):
        """The last two bits of the register behind an address, or None"""
        x = {self.value.get(n, "any") for n in self.bases.get(i.at, ())}
        x = x.pop() if len(x) == 1 else None
        return None if x == "any" else x

    def written(self):
        """What it changes itself or by what it calls"""
        w = 0
        for a in self.at:
            i = self.p.ins(a)
            w |= i.writes if i.jump not in ("jal", "bal", "jalr") else 0
            if i.jump:
                w |= self.p.slot(a).writes
            if a in self.calls:
                g = self.p.meets(a, self.calls[a])
                w |= g.changes if g else CLOBBERED
        return w & ~self.kept & ~bits(SP, RA)


def settle(p):
    """What functions change depends on what those change that they call: starts with nothing and adds, until it fits"""
    fs, again = list(p.functions.values()), True
    rounds = 0
    while again:
        again, rounds = False, rounds + 1
        for f in fs:
            f.study()
            w = f.changes | f.written()
            if w != f.changes:
                f.changes, again = w, True
        for f in fs:
            for a, to in f.calls.items():
                if f.gp_at.get(a, ("c", p.gp)) == ("c", p.gp):
                    continue
                gs = [p.functions.get(to)] if to else p.wide[a].functions if a in p.wide else [p.functions.get(p.one(t)) for t in p.went(a)]
                for g in gs:
                    if g and not g.own_gp:
                        g.own_gp = again = True
    return rounds


def spread(p):
    """Follows the registers through all functions until nothing changes"""
    fs = list(p.functions.values())
    users = {}
    for f in fs:
        for a, to in f.calls.items():
            for t in [g.entry for g in p.wide[a].functions] if a in p.wide else [to]:
                users.setdefault(t, set()).add(f)
    for f in fs:                                # through a pointer anybody may call it
        f.gives = f.changes & bits(V0, V1) if f.entry in p.pointed or f.entry in p.called_by_pointer else 0
        f.constant_gp()
    queue, waiting = list(fs), set(fs)
    rounds = 0
    while queue:
        f = queue.pop(0)
        waiting.discard(f)
        rounds += 1
        before, after = f.live()
        f.before = before
        takes = before[f.entry] & ~(bits(SP, RA) | (bits(SP, RA) | ~ARGUMENTS & (1 << 34) - 1) << 40)
        if takes != f.takes:
            f.takes = takes
            for u in users.get(f.entry, ()):
                if u not in waiting:
                    waiting.add(u)
                    queue.append(u)
        for a, need in after.items():
            g = p.meets(a, f.calls[a])
            for g in g.functions if a in p.wide else [g] if g else []:
                if need & ~g.gives & (g.changes if a in p.wide else M32 << 2 | 3):
                    g.gives |= need & (g.changes if a in p.wide else M32 << 2 | 3)
                    if g not in waiting:
                        waiting.add(g)
                        queue.append(g)
    return rounds


def whole_words(p):
    """What pointers are to whole words: those through which the program itself, or a function that gets them, reads or writes one;
    and what a function gets, if all that call it hand over such ones"""
    hidden = p.pointed | p.called_by_pointer | p.marked | {p.one(h) for _, h in p.handlers} | {p.one(p.entry)}
    fs = list(p.functions.values())
    callers, more = {}, {}
    for f in fs:
        f.webs()
        for a, to in f.calls.items():
            g = p.meets(a, to)
            hidden |= {x.entry for x in g.functions} if isinstance(g, Any) else set(p.versions(to)) if to and not g and to < 0x80200000 and p.area(to) else set()
        for n, g, r in f.hands:
            callers.setdefault(g.entry, {}).setdefault(f, []).append((n, r))
    for rounds in range(100):                   # from those that get something to those that hand it over
        again = False
        for f in fs:
            now = [(n, g.low[g.entry, r]) for n, g, r in f.hands if hasattr(g, "low") and (g.entry, r) in g.low and g.takes >> r & 1]
            if rounds == 0 or now != more[f]:
                more[f], again = now, True
                f.prove(now)
        if not again:
            break
    else:
        raise ValueError("no end to what is known of addresses")
    for f in fs:
        f.handed = {} if f.entry not in hidden else dict.fromkeys(range(1, 34))
    queue, waiting = list(fs), set(fs)
    while queue:                                # and the other way
        f = queue.pop(0)
        waiting.discard(f)
        f.follow_low()
        for g in {id(g): g for _, g, _ in f.hands}.values():
            if g.entry in hidden:
                continue
            for r in range(1, 34):
                x = g.handed.get(r, "any")
                if x is None:
                    continue
                y = {f.value.get(n, "any") for n, k in callers[g.entry][f] if k == r} - {"any"}
                y |= {x} - {"any"}
                y = "any" if not y else y.pop() if len(y) == 1 else None
                if y != x:
                    g.handed[r] = y
                    if g not in waiting:
                        waiting.add(g)
                        queue.append(g)


def strange_calls(p):
    """Calls through pointers in an assembler's code that keep to no rules: the code behind them reads registers that a
    call may spoil and that are no results, or they go to functions that read more than arguments, and what they read
    was written just before.  One too many costs a little time and does no harm"""
    out = {}
    for f in p.functions.values():
        for a, to in f.calls.items():
            if to or a in p.wide or p.ins(a).jump != "jalr":
                continue
            went = {p.one(t) for t in p.went(a)}
            gs = [p.functions[t] for t in went if t in p.functions]
            if not gs:
                continue
            changes = takes = 0
            for g in gs:
                changes |= g.changes
                takes |= g.takes & M32 & ~(ARGUMENTS | bits(GP, SP, RA))
            kept = [r for r in (V0, V1) if not all(g.changes >> r & 1 for g in gs)]
            odd = bits(GP) if any(g.own_gp and g.takes >> GP & 1 for g in gs) else 0
            for r in [r for r in range(34) if CLOBBERED >> r & 1 and (r not in (V0, V1) or r in kept) or KEPT & changes >> r & 1 and r != GP]:
                if f.near(f.next[a], r, True):
                    odd |= 1 << r
            back = [b for b, to in f.next.items() if a in to]
            for r in [r for r in range(34) if takes >> r & 1]:
                if p.slot(a).writes >> r & 1 or f.near(back, r, False):
                    odd |= 1 << r
            if odd:
                out[a] = went, odd
    # an assembler has the address of a routine in the same register everywhere: others made in it may be meant, too
    for a in out if out else ():
        r = p.ins(a).s
        out[a][0].update(p.one(c) for f in p.functions.values() if abs(f.entry - a) < 0x8000 for c in f.made_in.get(r, ())
                         if not c & 3 and abs(c - a) < 0x8000 and not c in f.at and p.inside(c) and p.plausible(c))
    if not out:                                 # those that never ran, in routines where others are like that: as those near by
        for f in p.functions.values():
            if any(a in p.wide for a in f.calls):
                for a, to in f.calls.items():
                    near = [g.entry for b, any_ in p.wide.items() if abs(a - b) < 0x4000 and b not in p.known_wide for g in any_.functions]
                    if not to and a not in p.wide and near and p.ins(a).jump == "jalr" and not p.went(a):
                        out[a] = set(near), 0
    return out


# ---- C ----------------------------------------------------------------------
class Writer:
    def __init__(self, p):
        self.p = p
        self.stats = {"direct": 0, "either": 0, "odd": 0}
        self.constant = False

    def name(self, r):
        return "0" if r == 0 else "GP" if r == GP and self.constant else NAMES[r]

    def signature(self, f):
        take = [r for r in range(34) if (f.takes | f.takes >> 40) >> r & 1]
        give = [r for r in range(34) if f.gives >> r & 1]
        kind = "void" if not give else "u32" if len(give) == 1 else "u64"
        return kind, take, give

    def prototype(self, f):
        kind, take, _ = self.signature(f)
        return "%s f_%08x(%s)" % (kind, f.entry, ", ".join("u32 " + NAMES[r] for r in take) or "void")

    def give(self, f):
        """The statement that leaves F"""
        _, _, give = self.signature(f)
        out = "".join("r_%s = %s; " % (NAMES[r], NAMES[r]) for r in give[2:])
        if not give:
            return out + "return;"
        if len(give) == 1:
            return out + "return %s;" % NAMES[give[0]]
        return out + "return PAIR(%s, %s);" % (NAMES[give[0]], NAMES[give[1]])

    def call(self, f, a):
        """Calls what the jump at A calls"""
        to, i = f.calls[a], self.p.ins(a)
        g = self.p.functions.get(to) if to else None
        if a in self.p.wide:
            regs = lambda x: [r for r in range(1, 34) if x >> r & 1 and r not in (SP, RA)]
            return "".join("r_%s = %s; " % (NAMES[r], NAMES[r]) for r in regs(self.p.wide[a].takes | self.p.wide[a].gives | ARGUMENTS | bits(V0, V1))) + "machine_wide(target);" + "".join(
                " %s = r_%s;" % (NAMES[r], NAMES[r]) for r in regs(self.p.wide[a].gives | bits(V0, V1)))
        if g and to not in self.p.setjmp:
            kind, take, give = self.signature(g)
            c = "f_%08x(%s)" % (to, ", ".join(NAMES[r] for r in take))
            if len(give) == 1:
                return "%s = %s;" % (NAMES[give[0]], c)
            if give:
                return "{ u64 x = %s; %s = FIRST(x); %s = SECOND(x); }" % (c, NAMES[give[0]], NAMES[give[1]]) + "".join(
                    " %s = r_%s;" % (NAMES[r], NAMES[r]) for r in give[2:])
            return c + ";"
        if to in self.p.setjmp:
            c = "BIOS(0xa0, 0x13, a0, a1, a2, a3)"
        elif to in (0xA0, 0xB0, 0xC0):
            c = "BIOS(0x%x, t1, a0, a1, a2, a3)" % to
        elif to:
            c = ("w_%08x(a0, a1, a2, a3)" if self.p.unsure.get(to) else "ELSEWHERE(0x%08xu, a0, a1, a2, a3)") % to
        else:
            c = "THROUGH(target, a0, a1, a2, a3)"
        return "{ u64 x = %s; v0 = FIRST(x); v1 = SECOND(x); }" % c

    def loop(self, f, a):
        """What the loop that ends with the jump at A has to do each time.  If it only looks at memory until an interrupt
        has changed that, it says so: then the interrupts get their time at once (main.c)"""
        i, looks, written = self.p.ins(a), False, 0
        n = (a - i.target >> 2) + 2
        if i.target in self.p.known_waits:
            return "WAITS(); LOOP(%d);" % n
        body = [self.p.ins(x) for x in range(i.target, a + 8, 4) if x in f.at or x in f.slots]
        for j in body:
            written |= j.writes
        for j in body if len(body) == n <= 24 else ():
            if j.jump and j.jump not in ("b", "j") or j.op in STORES and j.s != SP:
                break
            if j.op in LOADS and j.s != SP:
                if not (f.notes.get(j.at) and f.notes[j.at][0][0] == "c" or not written >> j.s & 1):
                    break                       # it goes through memory
                looks = True
        else:
            if looks:
                return "WAITS(); LOOP(%d);" % n
        return "LOOP(%d);" % n

    def address(self, f, i, size):
        """An address and how much is known about its last two bits: `LH`'s suffix and its arguments"""
        note = f.notes.get(i.at)
        base, off = self.name(i.s), i.si
        a = note[0] if note else UNKNOWN
        fact = self.p.fact(i.at)
        stack = a[0] == "sp" or a == ("in", SP)
        if fact & 0x10 or f.hardware and not stack and self.p.count(i.at) < 1000:
            if a[0] == "c" and not 0x1F801000 <= (a[1] + off & 0x1FFFFFFF) < 0x1F803000:
                return "", "0x%xu" % (a[1] + off & M32), a[1] + off & 3
            return "_IO", "%s %s %d" % (base, "-" if off < 0 else "+", abs(off)), None
        if a[0] == "c":
            if (0x100 <= a[1] + off & 0x1FFFFFFF < 0x140 or 0xDF80 <= a[1] + off & 0x1FFFFFFF < 0xE000) and size == 4:
                return "", "machine_low(0x%xu)" % (a[1] + off & 0x1FFFFFFF), 0
            return "", "0x%xu" % (a[1] + off & M32), a[1] + off & 3
        text = base if off == 0 else "%s %s %d" % (base, "-" if off < 0 else "+", abs(off))
        if stack:
            return "", text, (a[1] if a[0] == "sp" else 0) + off & 3
        if a[0] == "low":
            return "", text, a[1] + off & 3
        low = f.end_of(i) if size < 4 else None
        if low is not None and not fact & 15 & ~(1 << low):     # no trace has met it anywhere else
            return "", text, low + off & 3
        if size < 4 and fact & 15 in (1, 2, 4, 8):
            self.stats["odd"] += self.p.count(i.at)
        return "", text, None

    def memory(self, f, i):
        op, t = i.op, self.name(i.t) if i.op in STORES else NAMES[i.t]
        if i.pair == "second":
            return ""
        if i.pair == "first":
            if self.p.fact(i.at) & 0x10:
                raise ValueError("a pair at the hardware at %08x" % i.at)
            text = "%s + (%d)" % (self.name(i.s), i.si - (3 if op in (34, 42) else 0))
            return "%s = LW_ANY(%s);" % (t, text) if op in (34, 38) else "SW_ANY(%s, %s);" % (text, t)
        size = {32: 1, 36: 1, 40: 1, 33: 2, 37: 2, 41: 2}.get(op, 4)
        kind, text, low = self.address(f, i, size)
        name = LOADS.get(op) or STORES.get(op) or "LW"
        if op in (50, 58):
            if op == 50:
                return "GTE_SET(%d, LW%s(%s));" % (i.t, kind, text)
            return "SW%s(%s, GTE_GET(%d));" % (kind, text, i.t)
        if size < 4 and not kind:
            if low is None or low & 1 and size == 2:
                self.stats["either"] += 1
            else:
                self.stats["direct"] += 1
                # the number of the last two bits is known, so the byte or half can be found without a look at them
                name += "_AT%d" % low
        if op in LOADS:
            if op == 34 or op == 38:
                return "%s = %s(%s, %s);" % (t, name, text, t)
            return "%s = %s%s(%s);" % (t, name, kind, text) if i.t else "%s%s(%s);" % (name, kind, text)
        return "%s%s(%s, %s);" % (name, "" if op in (42, 46) else kind, text, t)

    def plain(self, f, i):
        """An instruction that is no jump"""
        self.constant = f.gp_there.get(i.at)
        op, fn, s, t, d = i.op, i.f, self.name(i.s), self.name(i.t), self.name(i.d)
        if i.w == 0:
            return ""
        if op in LOADS or op in STORES or op in (50, 58):
            if f.saves(i):
                return ""
            if i.t == RA and f.returns:
                return self.memory(f, i)
            if op == 35 and i.t and i.at in f.gets and (f.kept | bits(RA)) >> i.t & 1:
                return ""                       # gets it back
            if op == 35 and i.t == RA and f.notes.get(i.at) and f.notes[i.at][2] == ("in", RA):
                return ""
            return self.memory(f, i)
        if op == 0:
            if fn in (24, 25):
                return "{ %s x = (%s)%s * %s; lo = (u32)x; hi = (u32)(x >> 32); }" % (
                    ("s64", "s64)(s32", s, "(s32)" + t) if fn == 24 else ("u64", "u64", s, t))
            if fn in (26, 27):
                return "DIV%s(%s, %s, lo, hi);" % ("U" if fn == 27 else "", s, t)
            if fn in (17, 19):
                return "%s = %s;" % ("hi" if fn == 17 else "lo", s)
            if fn == 12:
                return "v0 = SYSCALL(a0, a1, a2, a3);"
            if fn in (48, 50, 52):              # traps for a register against itself: greater or equal, equal
                return "BREAK(0x%x);" % (i.w >> 6 & 0x3FF) if fn != 50 else ""
            if fn == 13 or fn >= 48:
                return "BREAK(0x%x);" % (i.w >> 6 & 0xFFFFF)
            if not i.d:
                return ""
            e = {0: "%s << %d" % (t, i.h), 2: "%s >> %d" % (t, i.h), 3: "(u32)((s32)%s >> %d)" % (t, i.h),
                 4: "%s << (%s & 31)" % (t, s), 6: "%s >> (%s & 31)" % (t, s), 7: "(u32)((s32)%s >> (%s & 31))" % (t, s),
                 16: "hi", 18: "lo", 32: "%s + %s" % (s, t), 33: "%s + %s" % (s, t), 34: "%s - %s" % (s, t), 35: "%s - %s" % (s, t),
                 36: "%s & %s" % (s, t), 37: "%s | %s" % (s, t), 38: "%s ^ %s" % (s, t), 39: "~(%s | %s)" % (s, t),
                 42: "(s32)%s < (s32)%s" % (s, t), 43: "%s < %s" % (s, t)}[fn]
            return "%s = %s;" % (NAMES[i.d], e)
        if op == 16:
            if i.s == 0:
                return "%s = COP0_GET(%d);" % (NAMES[i.t], i.d) if i.t else ""
            return "COP0_SET(%d, %s);" % (i.d, t) if i.s == 4 else ""
        if op == 18:
            if i.w >> 25 & 1:
                return "GTE(0x%07x);" % (i.w & 0x1FFFFFF)
            if i.s in (0, 2):
                return "%s = GTE_%s(%d);" % (NAMES[i.t], "GET" if i.s == 0 else "CONTROL", i.d) if i.t else ""
            return "GTE_SET%s(%d, %s);" % ("" if i.s == 4 else "_CONTROL", i.d, t)
        if not i.t:
            return ""
        note = i.si if op < 12 else i.im
        if op in (8, 9):
            e = "%s %s %d" % (s, "-" if note < 0 else "+", abs(note)) if i.s else "%du" % (note & M32)
        else:
            e = {10: "(s32)%s < %d" % (s, note), 11: "%s < %du" % (s, note & M32), 12: "%s & 0x%x" % (s, note), 13: "%s | 0x%x" % (s, note),
                 14: "%s ^ 0x%x" % (s, note), 15: "0x%xu" % (i.im << 16)}[op]
        return "%s = %s;" % (NAMES[i.t], e)

    def condition(self, i):
        if i.op == 1:
            return "(s32)%s %s 0" % (self.name(i.s), i.cond[1])
        if i.op in (4, 5):
            return "%s %s %s" % (self.name(i.s), i.cond, self.name(i.t))
        return "(s32)%s %s 0" % (self.name(i.s), i.cond)

    def function(self, f):
        p, out = self.p, []
        f.hardware = any(p.fact(a) & 0x10 for a in f.at | f.slots)
        used = 0
        for a in f.order:
            for i in [p.ins(a)] + ([p.slot(a)] if p.ins(a).jump else []):
                used |= f.own(i)[0] | i.writes
            if a in f.calls:
                g = p.meets(a, f.calls[a])
                used |= (ARGUMENTS | bits(V0, V1)) * (a in p.wide)
                used |= g.takes | g.takes >> 40 | g.gives if g else ARGUMENTS | bits(V0, V1) | (bits(9) if f.calls[a] in (0xA0, 0xB0, 0xC0) else 0)
        kind, take, give = self.signature(f)
        used = (used | f.gives) & (1 << 34) - 1
        own = [r for r in range(1, 34) if used >> r & 1 and r not in (SP, RA) and r not in take]
        out.append(self.prototype(f) + "\n{")
        if own:
            out.append("\tu32 " + ", ".join(NAMES[r] + " = %s" % ("GP" if r == GP else "0") for r in own) + ";")
        if any(p.ins(a).reads >> RA & 1 and p.ins(a).jump != "jr" and not f.saves(p.ins(a)) or p.ins(a).writes >> RA & 1 and not p.ins(a).jump for a in f.at | f.slots
               if p.inside(a)) or f.returns:
            out.append("\tu32 ra = 0;")
        for a, (at, targets) in f.tables.items():
            if at is None:
                continue
            out.append("\tstatic const void *const table_%08x[] = {%s};\n\tu32 which_%08x = 0;" % (a, ", ".join("&&L_%08x" % t for t in targets), a))
        reading = {}                            # the load of a table's entry: which table
        for a in f.tables:
            if f.tables[a][0] is None:
                continue
            for k in range(1, 12):
                i = p.ins(a - 4 * k)
                if i.op == 35 and i.t == p.ins(a).s:
                    reading[i.at] = a
                    break
            else:
                raise ValueError("switch at %08x" % a)
        body, reached = ["\tENTER(0x%08xu, %s);" % (p.real(f.entry), ", ".join(NAMES[r] if r in take else "0" for r in (A0, A1, A2, A3)))], set()
        if p.step_at & {f.entry, p.real(f.entry)}:
            body.append("\tSTEP();")
        if {f.entry, p.real(f.entry)} & set(p.draws):
            lost = {r for r in set(give) - {V0, V1} - set(take)}	# what it only passes on is as it came
            if {r for r in lost if S0 <= r < S0 + 8 or r in (GP, FP)}:	# a scratch register holds nothing after a call that compiled code would read
                raise SystemExit("--skip: %08x gives back %s" % (f.entry, ", ".join(NAMES[r] for r in sorted(lost))))
            here = {f.entry, p.real(f.entry)}
            body.append("\t%s { %s }" % ("HELPS" if here & p.helps else "LATE" if here & p.late else "DRAWS", self.give(f)))

        def emit(i):
            text = self.plain(f, i)
            if i.at in reading:
                a = reading[i.at]
                text = "which_%08x = (%s + %d - 0x%08xu) >> 2; " % (a, self.name(i.s), i.si, f.tables[a][0]) + text
            if text:
                body.append("\t" + text)

        def leave(a):
            """Leaves by calling what the jump at A goes to"""
            text = self.call(f, a)
            body.append("\t\t" + text + " " + self.give(f))
        labels = f.labels & f.at
        for n, a in enumerate(f.order):
            i = p.ins(a)
            if a in labels:
                body.append("L_%08x:" % a)
            if not i.jump:
                late = None
                if (i.op in LOADS or i.op == 18 and not i.w >> 25 & 1 and i.s in (0, 2)) and i.t and p.inside(a + 4):
                    j = p.ins(a + 4)            # the value is there only one instruction later
                    if j.reads >> i.t & 1 and not (j.op in (34, 38) and j.t == i.t) and j.pair != "second":
                        self.late.append(a)
                emit(i)
                if a + 4 not in f.at:
                    raise ValueError("falls out of %08x at %08x" % (f.entry, a))
                if n + 1 == len(f.order) or f.order[n + 1] != a + 4:
                    body.append("\tgoto L_%08x;" % (a + 4))
                    f.labels.add(a + 4)
                continue
            self.constant = f.gp_there.get(a)
            j, bare = p.slot(a), p.bare(a)
            _, w = f.own(j)
            if f.within(i):
                emit(j)
                body.append("\tra = 0x%08xu; goto L_%08x;" % (a + 8, i.target))
                continue
            if i.jump in ("jal", "bal", "jalr"):
                pointer = f.calls[a] is None
                if pointer:
                    body.append("\t{ u32 target = %s;" % self.name(i.s))
                emit(j)
                body.append("\t" + self.call(f, a))
                if pointer:
                    body.append("\t}")
                body.append("\tPASS(%d);" % (4 if a in p.waits else 1))
            elif i.jump == "jr":
                if a in f.tables and f.tables[a][0] is None:
                    body.append("\t{ u32 target = %s;" % self.name(i.s))
                    emit(j)
                    if a in f.guessed:
                        body.append("\tswitch (target) { %s } machine_lost(target); %s }" % (
                            " ".join("case 0x%08xu: goto L_%08x;" % (p.real(t), t) for t in f.tables[a][1]), self.give(f)))
                        continue
                    body.append("\tswitch (target) { %s default: goto L_%08x; } }" % (
                        " ".join("case 0x%08xu: goto L_%08x;" % (p.real(t), t) for t in f.tables[a][1][:-1]), f.tables[a][1][-1]))
                    continue
                if a in f.tables:
                    emit(j)
                    body.append("\tgoto *table_%08x[which_%08x];" % (a, a))
                    continue
                if a in f.calls:
                    if f.calls[a] is None:
                        body.append("\t{ u32 target = %s;" % self.name(i.s))
                    emit(j)
                    leave(a)
                    if f.calls[a] is None:
                        body.append("\t}")
                    continue
                if i.writes & ~1:
                    body.append("\t%s = 0x%08xu;" % (NAMES[i.d], p.real(a) + 8))
                emit(j)
                if f.returns and i.s == RA:     # 0: the caller
                    body.append("\tswitch (ra) { %s }" % " ".join("case 0x%08xu: goto L_%08x;" % (t, t) for t in sorted(f.returns)))
                if i.s == RA and f.quits():
                    body.append("\tmachine_exit();")
                body.append("\t" + self.give(f))
                continue
            elif i.always():
                emit(j)
                if self.leaves_by(f, a):
                    leave(a)
                else:
                    if i.target <= a:
                        body.append("\t" + self.loop(f, a))
                    body.append("\tgoto L_%08x;" % i.target)
                continue
            else:
                hurry = w & i.reads
                slot = self.plain(f, j)
                if hurry and slot:
                    body.append("\t{ int c = %s;" % self.condition(i))
                    emit(j)
                    c = "c"
                else:
                    emit(j)
                    c = self.condition(i)
                if bare:                        # both taken: what is there is done once more
                    if self.leaves_by(f, a):
                        raise ValueError("jump in a slot at %08x" % a)
                    k = p.ins(i.target)
                    body.append("\tif (%s) { if (%s) { %s } goto L_%08x; }" % (c, self.condition(p.ins(a + 4)), self.plain(f, k), i.target))
                elif self.leaves_by(f, a):
                    body.append("\tif (%s) {" % c)
                    leave(a)
                    body.append("\t}" + (" }" if hurry and slot else ""))
                else:
                    loop = "{ " + self.loop(f, a) + " goto L_%08x; }" if i.target <= a else "goto L_%08x;"
                    body.append("\tif (%s) %s%s" % (c, loop % i.target, " }" if hurry and slot else ""))
            if p.after(a) not in f.at:
                raise ValueError("falls out of %08x at %08x" % (f.entry, a))
            if n + 1 == len(f.order) or f.order[n + 1] != p.after(a):
                body.append("\tgoto L_%08x;" % p.after(a))
                f.labels.add(p.after(a))
        # labels that turned out to be needed late, and only those that are
        first = "L_%08x" % f.entry
        if f.order[0] != f.entry:
            body.insert(1, "\tgoto %s;" % first)
        text = "\n".join(body)
        needed = set(re.findall(r"goto (L_[0-9a-f]{8});", text)) | {"L_%08x" % t for _, ts in f.tables.values() for t in ts}
        if {int(l[2:], 16) for l in needed} - f.labels:
            f.labels |= {int(l[2:], 16) for l in needed}
            return self.function(f)
        return "\n".join(out + [l for l in body if not l.startswith("L_") or l[:-1] in needed]) + "\n}\n"

    def leaves_by(self, f, a):
        return a in f.calls


def analyse(a, calls_too):
    """All functions and what they hand over; not yet all of it if there are calls that `mixed` finds"""
    p = Program(a.exe, a.traces, {int(x, 16): (int(old or "0", 16), int(new, 16)) for x, old, new in (re.fullmatch(r"(\w+)(?:/(\w+))?=(\w+)", w).groups() for w in a.word)}, calls_too)
    for x, y in p.places + p.areas:
        if (x, y) != p.file:
            print("code from %08x to %08x: %s" % (x, y, "other at %d stages" % len(p.active[x, y]) if (x, y) in p.areas else "always the same"))
    p.waits = set()
    for s in a.switch:
        at, table, n = [int(x, 16 if k < 2 else 10) for k, x in enumerate(re.split("[=,]", s))]
        p.switches[at] = sorted({p.word(table + 4 * k) for k in range(n) if p.place(at, p.word(table + 4 * k))})
    p.known_waits = {int(x, 16) for x in a.waits.split(",") if x}
    p.known_wide = {int(x.split(",")[0], 16) for x in a.wide}
    wide = {}                                   # calls that hand over all registers: the places they may go to
    for x in a.wide:
        call, marker = [int(x, 16) for x in x.split(",")]
        wide[call] = {x + 4 * k + 4 for x, words in p.parts() for k, w in enumerate(words) if w == marker} | set(p.went(call))
    p.helps = {int(e[1:], 16) for e in a.skip.split(",") if e[:1] == "+"}
    p.late = {int(e[1:], 16) for e in a.skip.split(",") if e[:1] == "-"}
    steps, *draws = a.skip.split(",")
    p.step_at, p.draws = {int(e, 16) for e in steps.split("/") if e}, [int(e.lstrip("+-"), 16) for e in draws]
    p.marked = set().union(*wide.values())       # also what no trace has reached
    p.pairs()
    p.interrupts()
    p.find([int(e, 16) for e in a.entry] + [h for _, h in p.handlers])
    p.called_by_pointer = {p.one(t) for at, to in p.jumps.items() if p.inside(at) and p.word(at) & 63 == 9 for t in to}
    bad = {}
    while True:
        p.wide, p.marked = {call: Any([]) for call in wide}, set().union(*wide.values())
        for e in sorted(p.entries - p.functions.keys()):
            try:
                p.functions[e] = Function(p, e)
            except ValueError as x:
                bad[e] = str(x)
        for e in bad:
            p.entries.discard(e)
        new = {e for e, f in p.functions.items() if f.skips()} - p.skips
        if new:                                 # becomes a part of each that calls it
            print("go back two levels: " + " ".join("%08x" % e for e in sorted(new)))
            p.skips |= new
            for e in [e for e, f in p.functions.items() if any(p.ins(a).jump in ("jal", "bal") and p.one(p.ins(a).target) in new for a in f.at)]:
                del p.functions[e]
            continue
        for call, to in wide.items():
            p.wide[call].functions = [p.functions[e] for e in sorted({p.one(e) for e in to}) if e in p.functions]
        if p.mixed():
            return p, bad, 0
        settle(p)
        found = {c for f in p.functions.values() for c in f.made if c in p.starts and c not in p.pointed and p.inside(c) and p.plausible(c)}
        p.pointed |= found                      # addresses of functions whose halves are far apart
        if found - p.entries - bad.keys():
            p.entries |= found - bad.keys()
            continue
        # some are only called through a register that always holds the same
        more = [to for f in p.functions.values() for to in f.calls.values() if to and p.inside(to) and to not in p.entries and to not in bad]
        for to in {to for f in p.functions.values() for to in f.calls.values() if to and to < 0x80200000 and p.area(to)} | {
                p.real(e) for e in p.functions if e >= 0x80200000 and (e in p.pointed or e in p.called_by_pointer)} - p.unsure.keys():
            p.unsure[to] = p.versions(to)
            p.pointed.update(p.unsure[to])
            more += [v for v in p.unsure[to] if v not in p.entries and v not in bad]
        if not more:
            rounds = spread(p)
            found = strange_calls(p)
            if not found:
                return p, bad, rounds
            print("calls through pointers that hand over more than is usual: " + ", ".join("%08x (%s)" % (x, " ".join(NAMES[r] for r in range(34) if odd >> r & 1)) for x, (_, odd) in sorted(found.items())))
            wide.update({x: to for x, (to, _) in found.items()})
            p.entries |= {e for to, _ in found.values() for e in to if p.inside(e)} - bad.keys()
            for f in p.functions.values():      # all over again
                f.takes = f.gives = f.changes = 0
        while more:
            e = more.pop()
            if e not in p.entries and e not in bad and p.inside(e):
                p.entries.add(e)
                more += p.calls_from(e, p.looked_at)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("exe", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("traces", nargs="*", type=Path)
    ap.add_argument("--entry", action="append", default=[], help="another function's address")
    ap.add_argument("--skip", default="", help="STEP,FUNCTION,...: STEP is called once per step after its picture was sent (STEP/STEP: another one in other parts of the program); the others only draw, and are "
                    "left out in steps that show no picture. With a + before it a function is left out, too, but its step is not incomplete without it; with a - it is called after STEP, but what it draws belongs to the picture before")
    ap.add_argument("--word", action="append", default=[], help="ADDRESS=WORD: an instruction to be changed; ADDRESS/OLD=WORD: in code that comes and goes, where it is OLD")
    ap.add_argument("--switch", action="append", default=[], help="JUMP=TABLE,N: a jump that goes to one of N places in a table of the program")
    ap.add_argument("--wide", action="append", default=[], help="CALL,WORD: a call through a pointer that hands over all registers as they are, and the word behind which such code begins")
    ap.add_argument("--waits", default="", help="ADDRESS,...: where loops begin that do nothing but wait for an interrupt, though it does not look so")
    ap.add_argument("--parts", type=int, default=16)
    a = ap.parse_args()
    sys.setrecursionlimit(10000)
    a.out.mkdir(parents=True, exist_ok=True)
    calls_too = {}
    while True:
        p, bad, rounds = analyse(a, calls_too)
        mixed = p.mixed()
        if not mixed:
            break
        print("not the same at all stages: " + " ".join("%08x calls %08x at %08x" % (e, to, at) for e, at, to in mixed[:20]))
        known = sum(map(len, calls_too.values()))
        for e, at, to in mixed:                 # with these calls the stages are told apart
            for s in p.active[p.area(e)]:
                if p.one(p.real(e) + 0x200000 * (s + 1)) == e:
                    calls_too.setdefault(p.kind(p.part(p.real(e), s)), set()).add(p.real(to))
        if sum(map(len, calls_too.values())) == known:
            raise SystemExit("they stay so")
    unknown = {*p.step_at, *p.draws} - set(p.functions) - {p.real(e) for e in p.functions}
    if unknown:
        raise SystemExit("--skip: no functions: " + " ".join("%08x" % e for e in sorted(unknown)))
    while [f for f in p.functions.values() if f.frame()]:
        rounds += spread(p)
    whole_words(p)
    w = Writer(p)
    w.late = []
    text, failed = {}, {}
    for e, f in p.functions.items():
        try:
            text[e] = w.function(f)
        except ValueError as x:
            failed[e] = str(x)
    beyond = ["%08x" % x for e in text for x in p.functions[e].at if p.word(x) >> 26 == 15 and 0x8020 <= p.word(x) & 0xFFFF < 0x8080 and p.count(x)]
    if beyond:                                  # the original has its 2 MB there again; the Falcon has the port's own memory
        print("addresses behind the memory are made at: " + " ".join(beyond))
    # instructions that ran, and those that have C: address and word, as one address may have had several
    executed = {(0x80000000 + 4 * k, w) for x, words in p.parts() if x < 0x80200000 for k, w in enumerate(words, (x & 0x1FFFFF) >> 2) if p.counts[k]}
    for area in p.areas:
        for s in p.active[area]:
            executed |= {(0x80000000 + 4 * k, p.stages[s].ram[k]) for k in range((area[0] & 0x1FFFFF) >> 2, (area[1] & 0x1FFFFF) >> 2) if p.stages[s].counts[k]}
    covered = {(p.real(x), p.word(x)) for e in text for x in p.functions[e].at | p.functions[e].slots}
    altered = p.altered | {p.real(a) for a in p.changed}
    missed = sorted(a for a, w in executed - covered if a not in altered)
    print("%d functions, %d instructions; %d rounds; %d without C: %s" % (
        len(text), len(covered), rounds, len(bad) + len(failed), ", ".join("%08x %s" % k for k in list({**bad, **failed}.items())[:12])))
    print("executed in the traces: %d instructions, %d of them not translated: %s" % (len(executed), len(missed), " ".join("%08x" % k for k in missed[:20])))
    print("half words and bytes: %d at places known, %d that need a look at the address (run %d times, always at the same place in a word, but without proof); %d loads used at once: %s" % (
        w.stats["direct"], w.stats["either"], w.stats["odd"], len(w.late), " ".join("%08x" % x for x in w.late[:12])))
    extra = sorted({r for f in p.functions.values() for r in w.signature(f)[2][2:]} | {r for g in p.wide.values() for r in range(1, 34) if (g.takes | g.gives | ARGUMENTS | bits(V0, V1)) >> r & 1 and r not in (SP, RA)})
    head = ["/* Written by tools/ps1port/translate.py */", "#define GP 0x%xu" % p.gp, "#define FIRST_ADDRESS 0x%xu" % p.first,
            "#define ENTRY %s_%08x" % ("w" if p.entry in p.unsure else "f", p.entry), "#define STACK 0x%xu" % p.sp]
    head += ["extern u32 r_%s;" % NAMES[r] for r in extra]
    head += [w.prototype(p.functions[e]) + ";" for e in text]
    which = {}                                  # what may lie at an address
    for x, vs in p.unsure.items():
        vs = [v for v in vs if v in text]
        if vs:
            which[x] = vs
    head += ["u64 w_%08x(u32 a0, u32 a1, u32 a2, u32 a3);" % a for a in which]
    (a.out / "code.h").write_text("\n".join(head) + "\n")
    size, part, parts = sum(map(len, text.values())) // a.parts + 1, [], 0
    for e, t in text.items():
        part.append(t)
        if sum(map(len, part)) >= size:
            (a.out / ("code%d.c" % parts)).write_text('#include "machine.h"\n#include "code.h"\n\n' + "\n".join(part))
            part, parts = [], parts + 1
    if part:
        (a.out / ("code%d.c" % parts)).write_text('#include "machine.h"\n#include "code.h"\n\n' + "\n".join(part))
        parts += 1
    for k in range(parts, 64):
        (a.out / ("code%d.c" % k)).unlink(missing_ok=True)
    # what is called through pointers gets the same shape: four registers in, two out
    table = ['#include "machine.h"\n#include "code.h"\n'] + ["u32 r_%s;" % NAMES[r] for r in extra]
    table.append("u32 *const kept_registers[] = {%s0};" % "".join("&r_%s, " % NAMES[r] for r in extra))
    table += ["u32 r_%s;" % NAMES[r] for r in (A0, A1, A2, A3, V0, V1) if r not in extra]
    usual = {p.one(t) for at, to in p.jumps.items() if at not in p.wide and p.inside(at) and p.word(at) & 63 == 9 for t in to}
    rows, starts, strange, wide, coming = [], {p.real(e) for e in text}, [], [], {}
    starts |= {a + 4 for a in starts}           # the Falcon puts pointers there, and the numbers of wide calls behind them
    for e in text:
        f = p.functions[e]
        kind, take, give = w.signature(f)
        odd = [r for r in take if r not in (A0, A1, A2, A3, GP)]
        if e in p.marked:
            c = "f_%08x(%s)" % (e, ", ".join("r_" + NAMES[r] for r in take))
            # a register that this one leaves alone, but another at the same call does not: calls inside may have used its place
            asked = 0
            for g in p.wide.values():
                asked |= g.gives if f in g.functions and f.calls else 0
            keep = [NAMES[r] for r in range(1, 34) if asked >> r & 1 and r not in give and r not in (SP, RA)]
            before, after = "".join("u32 %s = r_%s; " % (r, r) for r in keep), "".join(" r_%s = %s;" % (r, r) for r in keep)
            table.append("static void k_%08x(void) { %s%s%s }" % (e, before, c + ";" if not give else "r_%s = %s;" % (NAMES[give[0]], c) if len(give) == 1 else "u64 x = %s; r_%s = FIRST(x); r_%s = SECOND(x);" % (c, NAMES[give[0]], NAMES[give[1]]), after))
            both = f.entry in p.pointed or f.entry in usual
            if e < 0x80200000:
                wide.append("\t{0x%08xu, k_%08x, %d}," % (e, e, both))
            else:
                coming.setdefault(p.real(e), []).append(e)
            if not both:
                continue
        if odd and not (f.entry in p.pointed or f.entry in p.called_by_pointer):
            continue
        c = "f_%08x(%s)" % (e, ", ".join(NAMES[r] if r in (A0, A1, A2, A3) else "GP" if r == GP else "0" for r in take))
        low = {V0: "0", V1: "0"}
        if not give:
            body = c + "; return 0;"
        elif len(give) == 1:
            body = "u32 x = %s; return PAIR(%s, %s);" % (c, "x" if give[0] == V0 else "0", "x" if give[0] == V1 else "0")
        elif give[:2] == [V0, V1]:
            body = "return %s;" % c
        else:
            body = "u64 x = %s; return PAIR(%s, %s);" % (c, "FIRST(x)" if give[0] == V0 else "0", "0")
        table.append("static u64 g_%08x(u32 a0, u32 a1, u32 a2, u32 a3) { %s }" % (e, body))
        if odd and f.entry in p.called_by_pointer:
            strange.append("%08x (%s)" % (e, " ".join(NAMES[r] for r in odd)))
        if e < 0x80200000:
            rows.append("\t{0x%08xu, g_%08x}," % (e, e))
    lasting = len(rows)
    for at, vs in which.items():
        # tells one from the others by words of its code, but no first ones: the Falcon puts pointers there
        body = "".join("\tif (%s) return g_%08x(a0, a1, a2, a3);\n" % c for c in p.choices(vs, starts))
        table.append("u64 w_%08x(u32 a0, u32 a1, u32 a2, u32 a3)\n{\n%s\treturn machine_lost(0x%08xu);\n}" % (at, body, at))
        rows.append("\t{0x%08xu, w_%08x}," % (at, at))
    for at, vs in coming.items():               # and those of wide calls whose code comes and goes
        table.append("static void k_%08x(void)\n{\n%s\tmachine_lost(0x%08xu);\n}" % (at, "".join("\tif (%s) { k_%08x(); return; }\n" % c for c in p.choices(vs, starts)), at))
        wide.append("\t{0x%08xu, k_%08x, 1}," % (at, at))
    if p.untold:
        print("not told from what else lies there: %d: %s" % (len(set(p.untold)), " ".join("%08x" % v for v in sorted(set(p.untold))[:40])))
    if strange:
        print("called through pointers, but with more than four registers: %d: %s" % (len(strange), ", ".join(strange[:12])))
    table += ["const struct Known known[] = {"] + rows + ["\t{0, 0}};", "const u32 known_functions = %d, known_at_start = %d, program_marked = %d;" % (len(rows), lasting, bool(p.step_at))]
    table += ["const struct Wide wide_calls[] = {"] + wide + ["\t{0, 0, 0}};"]
    if not p.handlers:
        raise SystemExit("no interrupt handler")
    ways = {}                                   # the handler, and by what its program is known
    for stage, h in p.handlers:
        h, start = p.one(h), p.entry + 0x200000 * ((stage or 0) + 1)
        ways[h] = "" if len({p.one(x) for _, x in p.handlers}) == 1 else "if (%s) " % p.told(p.one(start) if stage is not None and p.area(p.entry) else h, starts)
    calls = ["%sf_%08x(%s);" % (way, h, ", ".join("GP" if r == GP else "0" for r in w.signature(p.functions[h])[1])) for h, way in ways.items()]
    table.append("void interrupt_handler(void) { %s }" % " else ".join(calls))
    (a.out / "table.c").write_text("\n".join(table) + "\n")
    host = ['#include "machine.h"\n#include "code.h"\n', "struct HostKnown { u32 at; void (*call)(u32 *); u32 gives; const char *name; };"]
    for e in text:
        kind, take, give = w.signature(p.functions[e])
        c = "f_%08x(%s)" % (e, ", ".join("r[%d]" % r for r in take))
        body = c + ";" if not give else "r[%d] = %s;" % (give[0], c) if len(give) == 1 else (
            "u64 x = %s; r[%d] = FIRST(x); r[%d] = SECOND(x);" % (c, give[0], give[1]) + "".join(" r[%d] = r_%s;" % (r, NAMES[r]) for r in give[2:]))
        host.append("static void h_%08x(u32 *r) { %s }" % (e, body))
    # functions that use the BIOS leave anything in the registers that nobody reads
    loose = {e for e, f in p.functions.items() if any(to is None or to not in p.functions for to in f.calls.values())}
    while True:
        more = {e for e, f in p.functions.items() if e not in loose and any(to in loose for to in f.calls.values())}
        if not more:
            break
        loose |= more
    host += ["const u32 program_gp = GP;", "const struct HostKnown host_known[] = {"] + ['\t{0x%08xu, h_%08x, 0x%xu, "%08x"},' % (
        e, e, p.functions[e].gives & (bits(V0, V1) if e in loose else M32), e) for e in text] + ["\t{0, 0, 0, 0}};"]
    (a.out / "host_table.c").write_text("\n".join(host) + "\n")
    (a.out / "calls.txt").write_text("".join("%08x %x\n" % (e, p.functions[e].takes & M32) for e in text))      # only what is surely read
    with open(a.out / "functions.txt", "w") as o:
        for e in text:
            f = p.functions[e]
            _, take, give = w.signature(f)
            n = sum(p.count(x) for x in f.at)
            o.write("%08x %5d instructions, run %10d; takes %s; gives %s; changes %s%s%s\n" % (
                e, len(f.at), n, " ".join(NAMES[r] for r in take) or "-", " ".join(NAMES[r] for r in give) or "-",
                " ".join(NAMES[r] for r in range(34) if f.changes >> r & 1 and not CLOBBERED >> r & 1) or "-",
                " hardware" if getattr(f, "hardware", 0) else "", " switch" if f.tables else ""))


if __name__ == "__main__":
    main()
