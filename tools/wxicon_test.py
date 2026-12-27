#!/usr/bin/env python3
"""Weather with pictures (WXICON.CO) on the emulator, against the C1P rig's
made-up servers (fujinet-weather/osic1p/rig/fakeom.py on 127.0.0.1:8099),
loaded through the kernel with an empty key store. The LCD is read back
(VirtualT lcd_dump) and checked in pixels:

  now page    the place in the top bar, the big temperature, "feels", the
              sky, humidity, wind, sunrise, today's line, and the 32x32
              picture (mkicons.py's) for the first made-up code (0: clear)
  forecast    N: the six days' names, 24x24 pictures (codes 0 1 2 3 45
              61 -> clear, mainly, partly, cloudy, fog, rain), high/low, rain
  Q           back to BASIC, FERR 0, no session left open

Both pages are saved as run/wxicon-now.png and run/wxicon-days.png.
Requires fujinet-nio + VirtualT and WX_FAKE=1 scripts/build-wx.sh.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT  # noqa: E402
from fnk_test import SYM  # noqa: E402
from lcdpng import lcd_png, lcd_rows  # noqa: E402

SRC = os.path.join(ROOT, "fujinet-weather", "m100", "src")
FAKEOM = os.path.join(ROOT, "fujinet-weather", "osic1p", "rig", "fakeom.py")
MAP = os.path.join(ROOT, "apps", "build", "WXICON.map")
ROM = os.path.join(ROOT, "virtualt", "M100", "M100rom.bin")
COSEL = 57350
DEG = "\x7f"

spec = importlib.util.spec_from_file_location("mkicons", os.path.join(SRC, "mkicons.py"))
mkicons = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mkicons)


def sym(name: str) -> int:
    with open(MAP) as f:
        for line in f:
            p = line.split()
            if p and p[0] == name:
                return int(p[2].lstrip("$"), 16)
    raise KeyError(name)


with open(ROM, "rb") as f:
    FONT = f.read()[0x7711:0x7711 + 95 * 5]


def glyph(c: str) -> bytes:
    if c == DEG:
        return bytes([0x00, 0x06, 0x09, 0x09, 0x06])
    return FONT[(ord(c) - 0x20) * 5:(ord(c) - 0x20) * 5 + 5]


def text_cols(s: str, inv: bool = False) -> bytes:
    out = b"".join(glyph(c) + b"\0" for c in s)
    return bytes(b ^ 0xFF for b in out) if inv else out


def pages(rows: list[str]) -> list[bytes]:
    """The LCD as 8 pages of 240 column bytes (bit 0 at the top)"""
    return [bytes(sum(1 << b for b in range(8) if rows[p * 8 + b][x] == "#") for x in range(240))
            for p in range(8)]


def stable_rows(b: Bench) -> list[str]:
    """lcd_dump until two in a row agree (a redraw, or a late reply, in between)"""
    last = None
    for _ in range(10):
        rows = lcd_rows(b)
        if len(rows) == 64 and rows == last:
            return rows
        last = rows
        time.sleep(0.5)
    raise AssertionError("the LCD did not settle")


def expect_text(pg: list[bytes], x: int, p: int, s: str, inv: bool = False) -> None:
    want = text_cols(s, inv)
    got = pg[p][x:x + len(want)]
    assert got == want, f"{s!r} at ({x},{p})"


def expect_icon(pg: list[bytes], x: int, p: int, kind: str, size: int) -> None:
    data = mkicons.column_bytes(mkicons.picture(kind, size))
    for n in range(size // 8):
        assert pg[p + n][x:x + size] == bytes(data[n * size:(n + 1) * size]), f"{kind} {size} at ({x},{p})"


def centred_x(col: int, s: str) -> int:
    w = len(s) * 6 - 1
    return col * 40 + (40 - w) // 2


def main() -> int:
    log = os.path.join(ROOT, "run", "fakeom.log")
    srv = subprocess.Popen([sys.executable, FAKEOM, "--port", "8099", "--log", log])
    try:
        time.sleep(1)
        return run()
    finally:
        srv.terminate()


def run() -> int:
    os.makedirs(os.path.join(HOST_ROOT, "m100"), exist_ok=True)
    shutil.copyfile(os.path.join(ROOT, "apps", "build", "WXICON.CO"),
                    os.path.join(HOST_ROOT, "m100", "WXICON.CO"))
    b = Bench()
    b.cmd("reset")
    time.sleep(4)
    b.to_basic()
    b.basic("CLEAR 256,57088")
    b.load_co(os.path.join(ROOT, "m100", "FUJI.CO"))
    b.load_co(os.path.join(ROOT, "m100", "FNK.CO"))
    nkeys = SYM["NKEYS"] * SYM["KSLOT"]
    saved_keys = b.read(SYM["FKEYS"], nkeys)   # the user's app keys: put back after
    for i in range(0, nkeys, 23):
        b.write(SYM["FKEYS"] + i, bytes(min(23, nkeys - i)))
    b.write(SYM["FURI"], b"host:/m100/WXICON.CO\0")
    b.basic(f"CALL {COSEL},0,{SYM['FURI']}")
    org = b.peek16(SYM["FORG"])
    assert b.read(SYM["FERR"], 1)[0] == 0 and org, "COSEL failed"
    print(f"WXICON.CO at {org:04X}")
    b.basic("CLS")
    t0 = time.time()
    b.type(f"CLEAR 256,{org}:CALL 57347:PRINT \"FERR\";PEEK({SYM['FERR']})")
    while time.time() - t0 < 120 and not b.read(sym("_wx_shown"), 1)[0]:
        time.sleep(2)
    assert b.read(sym("_wx_shown"), 1)[0], "no weather after 120 s"
    print(f"weather after {time.time() - t0:.0f} s")
    rows = stable_rows(b)
    lcd_png(rows, os.path.join(ROOT, "run", "wxicon-now.png"))
    pg = pages(rows)
    expect_text(pg, 2, 0, "Springfield US", inv=True)
    expect_text(pg, 240 - 2 - 11 * 6, 0, "15:00 GMT-6", inv=True)
    expect_icon(pg, 4, 1, "CLEAR", 32)
    expect_text(pg, 42, 3, f"feels 100.1{DEG}F")
    expect_text(pg, 42, 4, "Clear")
    expect_text(pg, 144, 1, "Humidity 64%")
    expect_text(pg, 144, 2, "Wind NW 14.7mph")
    expect_text(pg, 144, 3, "Sunrise 07:28")
    expect_text(pg, 4, 6, f"Today  71{DEG}/54{DEG}  rain 0in")
    big = pg[1][42:42 + 72] + pg[2][42:42 + 72]
    assert any(big), "no big temperature"
    print("now page: ok")

    b.type("n", enter=False)              # N turns the page
    time.sleep(2)
    rows = stable_rows(b)
    lcd_png(rows, os.path.join(ROOT, "run", "wxicon-days.png"))
    pg = pages(rows)
    expect_text(pg, 2, 0, "Forecast  Springfield US", inv=True)
    days = ["Today", "Wed", "Thu", "Fri", "Sat", "Sun"]
    kinds = ["CLEAR", "MAINLY", "PARTLY", "CLOUDY", "FOG", "RAIN"]
    highs = [71, 61, 52, 42, 33, 23]
    lows = [54, 45, 35, 26, 16, 7]
    rains = ["0in", "0.15in", "0.3in", "0.45in", "0.6in", "0.75in"]
    for col in range(6):
        expect_text(pg, centred_x(col, days[col]), 1, days[col])
        expect_icon(pg, col * 40 + 8, 2, kinds[col], 24)
        hl = f"{highs[col]}/{lows[col]}"
        expect_text(pg, centred_x(col, hl), 5, hl)
        expect_text(pg, centred_x(col, rains[col]), 6, rains[col])
    print("forecast page: ok")

    b.type("q", enter=False)
    scr = b.wait_text("FERR", 20)
    b.dump(scr)
    assert any("FERR 0" in line for line in scr), "app did not finish cleanly"
    assert b.read(SYM["FNOPN"], 1) == b"\0", "session left open"
    for i in range(0, nkeys, 23):
        b.write(SYM["FKEYS"] + i, saved_keys[i:i + 23])
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
