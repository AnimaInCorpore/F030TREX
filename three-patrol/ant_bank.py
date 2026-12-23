"""Read scoped big-endian Battlefront 2015 GD.REFL/DATA banks from Frosty."""

import struct
from pathlib import Path


class Bank:
    def __init__(self, path):
        self.data = b = Path(path).read_bytes()
        self.classes, self.objects = {}, {}
        pos = 4 + self.num("I", 4)
        assert b[pos : pos + 8] == b"GD.STRMb"
        pos += 16
        while pos < len(b):
            kind, size = b[pos : pos + 8], self.num("I", pos + 8)
            assert 16 <= size <= len(b) - pos
            base = pos + 16
            if kind == b"GD.REFLb":
                for i in range(self.num("Q", base)):
                    at = base + self.num("Q", base + 8 + i * 8)
                    lo, hi, size_cl, align, table = struct.unpack_from(">iiIII", b, at)
                    table += at
                    fields = {}
                    for index in range(hi - lo + 1):
                        f = at + 32 + 32 * index
                        typ, width, offset, name, count, flag = struct.unpack_from(
                            ">IIIIHH", b, f
                        )
                        if width and count:
                            fields[self.string(table + name)] = typ, offset, flag
                    self.classes[self.num("I", at + 28)] = (
                        self.string(table + 1),
                        size_cl,
                        align,
                        fields,
                    )
            elif kind == b"GD.DATAb":
                typ = self.num("Q", base + 16)
                offset = base + self.num("H", base + 28)
                fields = self.classes[typ][3]
                uid = b[
                    offset + fields["__guid"][1] : offset + fields["__guid"][1] + 16
                ].hex()
                self.objects[uid] = (typ, base, offset)
            pos += size

    def num(self, fmt, at):
        return struct.unpack_from(">" + fmt, self.data, at)[0]

    def string(self, at):
        return self.data[at : self.data.index(0, at)].decode(errors="replace")

    def fields(self, typ, base, at):
        return {
            name: self.value(t, base, at + off, flag)
            for name, (t, off, flag) in self.classes[typ][3].items()
        }

    def value(self, typ, base, at, flag):
        name, size, align, _ = self.classes[typ]
        formats = dict(
            Bool="?",
            Float="f",
            UInt32="I",
            Int32="i",
            UInt16="H",
            Int16="h",
            UInt8="B",
            Int8="b",
            DataRef="Q",
            Int64="q",
            UInt64="Q",
        )
        if flag == 1 or name == "String":
            count = self.num("I", at + 4)
            start = base + self.num("Q", at + 8)
            if name == "String":
                return (
                    self.data[start : start + count]
                    .rstrip(b"\0")
                    .decode(errors="replace")
                )
            stride = (size + align - 1) // align * align
            if name in formats:
                return list(
                    struct.unpack_from(
                        ">" + str(count) + formats[name], self.data, start
                    )
                )
            return [self.value(typ, base, start + i * stride, 0) for i in range(count)]
        if name == "Guid":
            return self.data[at : at + 16].hex()
        if name in formats:
            return self.num(formats[name], at)
        return self.fields(typ, base, at)

    def get(self, uid):
        typ, base, at = self.objects[uid]
        result = self.fields(typ, base, at)
        if result.get("__base"):
            p = base + result["__base"]
            result = {
                **self.fields(self.num("Q", p + 16), base, p + self.num("H", p + 28)),
                **result,
            }
        return result

    def named(self, uid):
        typ, base, at = self.objects[uid]
        t, offset, flag = self.classes[typ][3]["__name"]
        return self.classes[typ][0], self.value(t, base, at + offset, flag)
