#!/usr/bin/env python3
"""Where do two runs part?   calls.py A/calls.bin B/calls.bin [address or FROM-TO without...]

Both are lists of function starts outside interrupts, each with what the function takes in a0 to a3 and a sum of the
geometry unit's constants: one by the reference
(psx.exe ... calls=N:CODE_DIR/calls.txt), one by the translated program (host.exe run ... calls=N:CODE_DIR/calls.txt).
Functions that wait for something are called more or less often, so a few that are missing on one side are skipped; those that only wait can be left out by their address.
"""
import sys
import numpy as np

a, b = (np.fromfile(p, "<u4").reshape(-1, 6) for p in sys.argv[1:3])
for x in sys.argv[3:]:
    x, y = (int(v, 16) for v in (x.split("-") * 2)[:2])
    a, b = (c[(c[:, 0] < x) | (c[:, 0] > y)] for c in (a, b))
i = j = skipped = 0
while i < len(a) and j < len(b):
    n = min(len(a) - i, len(b) - j, 100000)
    same = (a[i:i + n] == b[j:j + n]).all(1)
    if same.all():
        i, j = i + n, j + n
        continue
    k = int(np.argmin(same))
    i, j = i + k, j + k
    found = None
    for d in range(1, 400):                 # the nearest place where eight in a row agree again
        for x in range(d + 1):
            y = d - x
            if (a[i + x:i + x + 8] == b[j + y:j + y + 8]).all() if len(a) >= i + x + 8 and len(b) >= j + y + 8 else False:
                found = x, y
                break
        if found:
            break
    if not found:
        print("they part at %d and %d of %d and %d" % (i, j, len(a), len(b)))
        for x, y in zip(a[max(i - 6, 0):i + 6], b[max(j - 6, 0):j + 6]):
            print("  ", " ".join("%08x" % v for v in x), " | ", " ".join("%08x" % v for v in y), "" if (x == y).all() else "  <")
        sys.exit(1)
    skipped += 1
    if skipped <= 20:
        print("at %d and %d: %d and %d calls more: %s | %s" % (i, j, *found, " ".join("%08x" % v for v in a[i]), " ".join("%08x" % v for v in b[j])))
    i, j = i + found[0], j + found[1]
print("the same up to %d of %d and %d of %d, %d places skipped" % (i, len(a), j, len(b), skipped))
