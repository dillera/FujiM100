#!/usr/bin/env python3
"""Save the emulator's LCD (VirtualT `lcd_dump`) as a PNG, scaled up, in LCD
colours: tools/lcdpng.py OUT.png [scale]. Also lcd_png(rows, path) for tests."""
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DARK, LIGHT = (40, 44, 36), (168, 182, 150)


def lcd_png(rows: list[str], path: str, scale: int = 3) -> None:
    raw = b""
    for line in rows:
        px = b"".join(bytes(DARK if c == "#" else LIGHT) * scale for c in line)
        raw += (b"\0" + px) * scale
    w, h = len(rows[0]) * scale, len(rows) * scale

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def lcd_rows(b) -> list[str]:
    out = b.cmd("lcd_dump")
    rows = [l.strip() for l in out.splitlines() if len(l.strip()) == 240]
    return [r.replace("0", ".") for r in rows[-64:]]


if __name__ == "__main__":
    from m100bench import Bench
    rows = lcd_rows(Bench())
    lcd_png(rows, sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3)
    print(sys.argv[1], len(rows), "rows")
