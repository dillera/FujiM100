#!/usr/bin/env python3
"""Weather on the emulator: WEATHR.CO built against the C1P rig's made-up
servers (fujinet-weather/osic1p/rig/fakeom.py on 127.0.0.1:8099), loaded
through the kernel with an empty key store.

  1. the FujiNet's own place (ip-api: Springfield US) -> imperial units, the
     weather page, both app keys written
  2. L "Zurich" -> geocoding (UTF-8 "Zürich" shown as "Zurich CH")
  3. U -> metric
  4. Q -> back to BASIC, FERR 0, no session left open

Requires fujinet-nio + VirtualT and WX_FAKE=1 scripts/build-wx.sh.
"""
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT  # noqa: E402
from fnk_test import SYM  # noqa: E402

FAKEOM = os.path.join(ROOT, "fujinet-weather", "osic1p", "rig", "fakeom.py")
COSEL = 57350
DONE = r"Q\)uit +\d+m"            # the status line once a refresh is drawn


def keys(b: Bench) -> dict:
    """The key store: (creator, app, key) -> value"""
    out = {}
    raw = b.read(SYM["FKEYS"], SYM["NKEYS"] * SYM["KSLOT"])
    for i in range(SYM["NKEYS"]):
        slot = raw[i * SYM["KSLOT"]:(i + 1) * SYM["KSLOT"]]
        if slot[4]:
            out[(int.from_bytes(slot[0:2], "little"), slot[2], slot[3])] = slot[5:5 + slot[4]].decode("latin1")
    return out


def main() -> int:
    log = os.path.join(ROOT, "run", "fakeom.log")
    srv = subprocess.Popen([sys.executable, FAKEOM, "--port", "8099", "--log", log])
    try:
        return run()
    finally:
        srv.terminate()


def run() -> int:
    os.makedirs(os.path.join(HOST_ROOT, "m100"), exist_ok=True)
    shutil.copyfile(os.path.join(ROOT, "apps", "build", "WEATHR.CO"),
                    os.path.join(HOST_ROOT, "m100", "WEATHR.CO"))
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
    b.write(SYM["FURI"], b"host:/m100/WEATHR.CO\0")
    b.basic(f"CALL {COSEL},0,{SYM['FURI']}")
    org = b.peek16(SYM["FORG"])
    assert b.read(SYM["FERR"], 1)[0] == 0 and org, "COSEL failed"
    print(f"WEATHR.CO at {org:04X}")
    b.basic("CLS")
    t0 = time.time()
    b.type(f"CLEAR 256,{org}:CALL 57347:PRINT \"FERR\";PEEK({SYM['FERR']})")

    scr = b.wait_re(DONE, 120)
    print(f"weather after {time.time() - t0:.0f} s")
    b.dump(scr)
    assert scr[0].startswith("Springfield US") and scr[0].rstrip().endswith("15:00 GMT-6"), scr[0]
    assert scr[1].startswith("103.5F feels 100.1F  Clear"), scr[1]
    assert scr[2].startswith("Wind 14.7mph NW  Hum 64%  07:28-17:26"), scr[2]
    assert scr[3].startswith("Tue 22 Clear             71/54     0in"), scr[3]
    assert scr[4].startswith("Wed 23 Mostly clear      61/45  0.15in"), scr[4]
    assert scr[6].startswith("Fri 25 Overcast"), scr[6]
    ks = keys(b)
    place, opts = ks.get((0xB0C1, 1, 0x10), ""), ks.get((0xB0C1, 1, 0xC0), "")
    print("keys:", repr(place), repr(opts))
    assert place.startswith("1.0|Springfield||US|32.9343|-97.0781|1|0|1"), "place key"
    assert opts.startswith("1.0|15|1|"), "options key (imperial)"

    b.type("l", enter=False)
    b.wait_text("Place?", 10)
    b.type("Zurich", enter=True)
    b.wait_text("Zurich CH", 60)
    scr = b.wait_re(DONE, 60)
    b.dump(scr)
    assert "F feels" in scr[1], "units stay imperial"
    assert keys(b).get((0xB0C1, 1, 0x10), "").startswith("1.0|Zurich||CH|47.3666|8.55|0|1|1"), "place key"

    b.type("u", enter=False)
    b.wait_text("Getting the weather", 30)
    scr = b.wait_re(DONE, 60)
    b.dump(scr)
    assert "C feels" in scr[1] and "km/h" in scr[2] and "mm" in scr[3], "metric"
    assert keys(b).get((0xB0C1, 1, 0xC0), "").startswith("1.0|15|0|"), "options key (metric)"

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
