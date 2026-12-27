#!/usr/bin/env python3
"""FNK kernel, step 1: select and run a .CO straight from FujiNet.

  - write FUJI.CO (EC00) and FNK.CO (E000) into RAM below/above HIMEM
  - COSEL on a missing file        -> device error (80H+n)
  - COSEL host:/m100/HELLO.CO       -> FORG = the app's top-aligned ORG
  - CORUN with HIMEM still at E000 -> 22H (refuses to overwrite BASIC's area)
  - CLEAR 256,ORG : CORUN           -> app prints HELLO, returns, FERR = 0

Requires fujinet-nio (scripts/start-nio.sh), VirtualT (scripts/start-virtualt.sh)
and apps/build/HELLO.CO (scripts/build-co.sh HELLO apps/hello/hello.c).
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT  # noqa: E402



def symbols() -> dict[str, int]:
    syms = {}
    with open(os.path.join(ROOT, "m100", "FNK.SYM")) as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 3 and parts[1] == "EQU":
                syms[parts[0]] = int(parts[2].rstrip("H"), 16)
    return syms


SYM = symbols()
FERR, FORG, FURI, FHDR = SYM["FERR"], SYM["FORG"], SYM["FURI"], SYM["FHDR"]
COSEL, CORUN = 57350, 57347
APP = os.environ.get("FNK_APP", "HELLO")
EXPECT = os.environ.get("FNK_EXPECT", "HELLO from FNK")


def status(b: Bench) -> tuple[int, int]:
    return b.read(FERR, 1)[0], b.peek16(FORG)


def main() -> int:
    os.makedirs(os.path.join(HOST_ROOT, "m100"), exist_ok=True)
    shutil.copyfile(os.path.join(ROOT, "apps", "build", f"{APP}.CO"),
                    os.path.join(HOST_ROOT, "m100", f"{APP}.CO"))

    b = Bench()
    b.to_basic()
    b.basic("CLEAR 256,57344")
    print("driver:", b.load_co(os.path.join(ROOT, "m100", "FUJI.CO")))
    print("kernel:", b.load_co(os.path.join(ROOT, "m100", "FNK.CO")))

    def select(uri: str) -> tuple[int, int]:
        b.write(FURI, uri.encode() + b"\0")
        b.write(FERR, b"\x77")
        b.basic(f"CALL {COSEL},0,{FURI}")
        return status(b)

    err, org = select("host:/m100/NOSUCH.CO")
    print(f"missing file: FERR={err:02X} FORG={org:04X}")
    assert err & 0x80 and org == 0, "missing file must fail with a device status"

    err, org = select(f"host:/m100/{APP}.CO")
    print(f"{APP}.CO: FERR={err:02X} FORG={org:04X}")
    assert err == 0 and 0x8000 <= org < 0xE000, "COSEL failed"
    hdr = b.read(FHDR, 6)
    start, length, entry = (int.from_bytes(hdr[i:i + 2], "little") for i in (0, 2, 4))
    print(f"  header: start {start:04X} len {length} entry {entry:04X} end {start + length:04X}")

    b.write(FERR, b"\x77")
    b.basic(f"CALL {CORUN}")
    err, _ = status(b)
    print(f"CORUN with HIMEM=E000: FERR={err:02X}")
    assert err == 0x22, "CORUN must refuse to load below HIMEM"

    b.basic("CLS")
    b.write(FERR, b"\x77")
    b.type(f"CLEAR 256,{org}:CALL {CORUN}:PRINT \"FERR\";PEEK({FERR})")
    if APP == "HELLO":                    # HELLO waits for a key before returning
        b.wait_text("Press a key", 90)
        b.type("")
    screen = b.wait_re(r"FERR \d+ *$", timeout=90)
    b.dump(screen)
    assert any(EXPECT in l for l in screen), f"{APP} did not run"
    assert any("FERR 0" in l for l in screen), "CORUN did not return cleanly"
    # The code segment must match the file byte for byte (data/bss may have changed).
    with open(os.path.join(ROOT, "apps", "build", f"{APP}.map")) as f:
        code_end = next(int(l.split()[2].lstrip("$"), 16) for l in f if l.startswith("__CODE_END_tail "))
    with open(os.path.join(ROOT, "apps", "build", f"{APP}.CO"), "rb") as f:
        image = f.read()[6:6 + code_end - org]
    assert b.read(org, len(image)) == image, "loaded code differs from the .CO"
    print(f"code segment verified: {len(image)} bytes at {org:04X}")
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
