#!/usr/bin/env python3
"""5 Card Stud on the emulator: load 5CSTUD.CO through the kernel and play.

The game draws its own 48x12 cells on the LCD, so the ROM's text mirror is
empty; the screen is read from the app's cell buffer (_vbuf in the map).

    tools/5cs_test.py            run until the table list shows, then join the
                                 first AI table and wait for a hand to be dealt
Requires fujinet-nio + VirtualT and scripts/build-5cs.sh.
"""
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT  # noqa: E402
from fnk_test import SYM  # noqa: E402

W, H = 48, 12
MAP = os.path.join(ROOT, "apps", "build", "5CSTUD.map")
SPECIAL = {0x80: "h", 0x81: "d", 0x82: "c", 0x83: "s", 0x84: "#", 0x85: "@",
           0x86: "-", 0x87: "+", 0x88: "+", 0x89: "+", 0x8A: "+", 0x8B: "-",
           0x8C: "|", 0x8D: "$", 0x8E: "|"}


def sym(name: str) -> int:
    with open(MAP) as f:
        for line in f:
            p = line.split()
            if p and p[0] == name:
                return int(p[2].lstrip("$"), 16)
    raise KeyError(name)


def screen(b: Bench) -> list[str]:
    cells = b.read(sym("_vbuf"), W * H)
    inv = b.read(sym("_abuf"), W * H)
    rows = []
    for y in range(H):
        s = ""
        for x in range(W):
            c = cells[y * W + x]
            ch = SPECIAL.get(c, chr(c) if 32 <= c < 127 else "?")
            s += ch.upper() if inv[y * W + x] and ch.isalpha() else ch
        rows.append(s)
    return rows


def show(rows: list[str]) -> None:
    print("+" + "-" * W + "+")
    for r in rows:
        print("|" + r + "|")
    print("+" + "-" * W + "+")


ROW_TOP = [0, 5, 10, 15, 21, 26, 31, 36, 42, 47, 52, 58]   # src/m100/vid.c


def font() -> list[list[int]]:
    path = os.path.join(ROOT, "5cardstud", "src", "m100", "font.h")
    vals = [int(t, 16) for line in open(path) if line.startswith("  0x")
            for t in line.split("/*")[0].replace(",", " ").split()]
    return [vals[i:i + 5] for i in range(0, len(vals), 5)]


def expected_pixels(b: Bench) -> list[str]:
    """The LCD image the cell buffer should produce."""
    f = font()
    cells = b.read(sym("_vbuf"), W * H)
    inv = b.read(sym("_abuf"), W * H)
    px = [["."] * 240 for _ in range(64)]
    for y in range(H):
        for x in range(W):
            c = cells[y * W + x]
            if c >= 0x80:
                g = f[0x40 + c - 0x80] if c - 0x80 < len(f) - 0x40 else f[ord("?") - 32]
            else:
                if ord("a") <= c <= ord("z"):
                    c -= 32
                g = f[(c if 0x20 <= c <= 0x5F else ord("?")) - 32]
            for i in range(5):
                bits = g[i] ^ (0x1F if inv[y * W + x] else 0)
                for r in range(5):
                    if bits >> r & 1 and ROW_TOP[y] + r < 64:
                        px[ROW_TOP[y] + r][x * 5 + i] = "#"
    return ["".join(r) for r in px]


def lcd_pixels(b: Bench) -> list[str]:
    out = b.cmd("lcd_dump")
    return [l.strip() for l in out.splitlines() if len(l.strip()) == 240]


def check_pixels(b: Bench, name: str) -> None:
    for _ in range(6):       # the game may redraw between the two reads
        want, got = expected_pixels(b), lcd_pixels(b)
        if want == got and want == expected_pixels(b):
            break
        time.sleep(0.5)
    path = os.path.join(ROOT, "run", f"5cs-{name}.txt")
    with open(path, "w") as f:
        f.write("\n".join(got) + "\n")
    bad = sum(1 for y in range(64) for x in range(240) if want[y][x] != got[y][x])
    print(f"LCD {name}: {bad} pixels differ from the cell buffer ({path})")
    assert len(got) == 64 and bad == 0, "LCD does not match the cells"


def wait(b: Bench, text: str, timeout: float) -> list[str]:
    end = time.time() + timeout
    while time.time() < end:
        rows = screen(b)
        if any(text.lower() in r.lower() for r in rows):
            return rows
        time.sleep(1)
    show(screen(b))
    raise SystemExit(f"FAIL: '{text}' not on screen after {timeout} s")


def main() -> int:
    os.makedirs(os.path.join(HOST_ROOT, "m100"), exist_ok=True)
    shutil.copyfile(os.path.join(ROOT, "apps", "build", "5CSTUD.CO"),
                    os.path.join(HOST_ROOT, "m100", "5CSTUD.CO"))
    b = Bench()
    b.cmd("reset")                          # a game left running would eat our keys
    time.sleep(4)
    b.to_basic()
    b.basic("CLEAR 256,57088")
    b.load_co(os.path.join(ROOT, "m100", "FUJI.CO"))
    b.load_co(os.path.join(ROOT, "m100", "FNK.CO"))
    b.write(SYM["FURI"], b"host:/m100/5CSTUD.CO\0")
    b.basic(f"CALL 57350,0,{SYM['FURI']}")
    err, org = b.read(SYM["FERR"], 1)[0], b.peek16(SYM["FORG"])
    assert err == 0, f"COSEL FERR={err:02X}"
    print(f"5CSTUD.CO at {org:04X}")
    b.basic("CLS")
    nkeys = SYM["NKEYS"] * SYM["KSLOT"]     # empty key store: asks for a name
    for i in range(0, nkeys, 23):
        b.write(SYM["FKEYS"] + i, bytes(min(23, nkeys - i)))
    b.type(f"CLEAR 256,{org}:CALL 57347:PRINT \"FERR\";PEEK({SYM['FERR']})")
    t0 = time.time()
    rows = wait(b, "your name", 120)
    time.sleep(2)
    check_pixels(b, "name")
    b.type("M100", enter=True)
    rows = wait(b, "table", 240)
    print(f"table list after {time.time() - t0:.0f} s")
    show(rows)
    time.sleep(2)
    check_pixels(b, "tables")
    if "--list" in sys.argv:
        return 0
    b.type("", enter=True)                  # join the highlighted (first) table
    rows = wait(b, "fold", 180)             # our turn: the move bar
    show(rows)
    check_pixels(b, "table")
    assert any("M100" in r for r in rows), "our seat is missing"
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
