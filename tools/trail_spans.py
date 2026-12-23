"""Check 640x400 trail DMA captures and count overwritten opaque pixels (2.8g).

check PACKED LEGACY compares two spanstrm.res files from the same frame.
coverage TRACE reads spanseq.res from TREX_FB_SEQUENCE + TREX_SPAN_TRACE.
"""
import argparse
from collections import Counter
from pathlib import Path
import struct

WIDTH, HEIGHT = 640, 400


def triangles(data, packed):
    """Yield spans as (x, y, bank, texels), or None for a size escape."""
    if len(data) % 2:
        raise ValueError("odd byte count")
    words = struct.unpack(f">{len(data) // 2}H", data)
    i, rows = 0, []
    while i < len(words):
        head = words[i]
        i += 1
        if head == 0xffff:
            yield rows
            rows = []
            continue
        if head == 0xfffe and not rows:
            yield None
            continue
        if i + 2 > len(words):
            raise ValueError("incomplete span header")
        if packed:
            if head & 0x8000:
                count = (head & 0x7fff) + 1
                head = words[i]
                i += 1
                if count <= 128 or head & 0x81fc:
                    raise ValueError("invalid extended count")
            else:
                count = ((head >> 2) & 127) + 1
            bank = head >> 9
            y, x = divmod(((head & 3) << 16) | words[i], WIDTH)
            i += 1
        else:
            count = head + 1
            bank, y = divmod(words[i], 512)
            x = words[i + 1]
            i += 2
        if bank > 63 or y >= HEIGHT or x + count > WIDTH or i + count > len(words):
            raise ValueError(f"invalid span at word {i}, x={x} y={y} length={count}")
        rows.append((x, y, bank, words[i:i + count]))
        i += count
    if rows:
        raise ValueError("unterminated triangle")


def coverage(path):
    totals = Counter()
    with path.open("rb") as stream:
        while header := stream.read(8):
            count, size = struct.unpack(">II", header)
            marks, payload = stream.read(count), stream.read(size)
            if len(marks) != count or len(payload) != size:
                raise ValueError("incomplete frame")
            if not set(marks) <= {0, 255}:
                raise ValueError("expected negotiated packed stream at share 256")
            positions = [i for i, mark in enumerate(marks) if mark]
            draws = list(zip(positions, triangles(payload, True), strict=True))
            frame = [0] * HEIGHT
            last = -1
            for index, spans in reversed(draws):
                if index // 32 != last:
                    chunk = [0] * HEIGHT
                    last = index // 32
                for x, y, _, texels in spans or ():
                    mask = ((1 << len(texels)) - 1) << x
                    totals["pixels"] += len(texels)
                    totals["spans"] += 1
                    for name, bits in (("chunk", chunk), ("frame", frame)):
                        hidden = mask & bits[y]
                        totals[name + "_pixels"] += hidden.bit_count()
                        totals[name + "_spans"] += hidden == mask
                        bits[y] |= mask
            totals["frames"] += 1
    if not totals["pixels"]:
        raise ValueError("no streamed pixels")
    print(dict(totals))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    check = modes.add_parser("check")
    check.add_argument("packed", type=Path)
    check.add_argument("legacy", type=Path)
    modes.add_parser("coverage").add_argument("trace", type=Path)
    args = parser.parse_args()
    if args.mode == "coverage":
        coverage(args.trace)
        return
    packed = triangles(args.packed.read_bytes(), True)
    legacy = triangles(args.legacy.read_bytes(), False)
    spans = 0
    for i, (new, old) in enumerate(zip(packed, legacy, strict=True)):
        if new != old:
            raise SystemExit(f"mismatch at streamed triangle {i}")
        spans += len(new or ())
    if not spans:
        raise SystemExit("no spans to compare")
    print(f"{spans} identical spans including shade banks and texel offsets")


if __name__ == "__main__":
    main()
