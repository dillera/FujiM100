#!/usr/bin/env python3
"""ISS tracker on the emulator: load ISSTRK.CO through the kernel and check
its fix against the API (fetched here at the same time) and the LCD.

Requires fujinet-nio + VirtualT and scripts/build-iss.sh.
"""
import json
import os
import shutil
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT  # noqa: E402
from fnk_test import SYM  # noqa: E402

MAP = os.path.join(ROOT, "apps", "build", "ISSTRK.map")


def sym(name: str) -> int:
    with open(MAP) as f:
        for line in f:
            p = line.split()
            if p and p[0] == name:
                return int(p[2].lstrip("$"), 16)
    raise KeyError(name)


def s32(b: bytes) -> int:
    return int.from_bytes(b, "little", signed=True)


def main() -> int:
    os.makedirs(os.path.join(HOST_ROOT, "m100"), exist_ok=True)
    shutil.copyfile(os.path.join(ROOT, "apps", "build", "ISSTRK.CO"),
                    os.path.join(HOST_ROOT, "m100", "ISSTRK.CO"))
    b = Bench()
    b.cmd("reset")
    time.sleep(4)
    b.to_basic()
    b.basic("CLEAR 256,57344")
    b.load_co(os.path.join(ROOT, "m100", "FUJI.CO"))
    b.load_co(os.path.join(ROOT, "m100", "FNK.CO"))
    b.write(SYM["FURI"], b"host:/m100/ISSTRK.CO\0")
    b.basic(f"CALL 57350,0,{SYM['FURI']}")
    org = b.peek16(SYM["FORG"])
    assert b.read(SYM["FERR"], 1)[0] == 0 and org, "COSEL failed"
    b.write(sym("_iss_x"), b"\xff")             # no stale fix
    b.basic("CLS")
    b.type(f"CLEAR 256,{org}:CALL 57347:PRINT \"FERR\";PEEK({SYM['FERR']})")
    t0 = time.time()
    while time.time() - t0 < 120 and b.read(sym("_iss_x"), 1)[0] == 255:
        time.sleep(2)
    api = json.load(urllib.request.urlopen("http://api.open-notify.org/iss-now.json", timeout=10))
    x, y = b.read(sym("_iss_x"), 1)[0], b.read(sym("_iss_y"), 1)[0]
    assert x != 255, "no fix after 120 s"
    lat, lon = s32(b.read(sym("_lat"), 4)) / 100, s32(b.read(sym("_lon"), 4)) / 100
    alat, alon = float(api["iss_position"]["latitude"]), float(api["iss_position"]["longitude"])
    print(f"fix after {time.time() - t0:.0f} s: M100 {lat:.2f},{lon:.2f} -> ({x},{y});"
          f" API now {alat:.2f},{alon:.2f}")
    assert abs(lat - alat) < 3 and (abs(lon - alon) < 4 or abs(abs(lon - alon) - 360) < 4)
    assert x == max(0, min(199, int((lon * 100 + 18000) * 200 // 36000)))
    px = [l.strip() for l in b.cmd("lcd_dump").splitlines() if len(l.strip()) == 240]
    with open(os.path.join(ROOT, "run", "iss-lcd.txt"), "w") as f:
        f.write("\n".join(px) + "\n")
    lit_map = sum(l[:200].count("#") for l in px)
    lit_panel = sum(l[200:].count("#") for l in px)
    print(f"LCD: {lit_map} map pixels, {lit_panel} panel pixels (run/iss-lcd.txt)")
    assert len(px) == 64 and lit_map > 1500 and lit_panel > 100
    b.type("Q", enter=False)                    # back to BASIC through CORUN
    b.wait_re(r"FERR \d+ *$", timeout=30)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
