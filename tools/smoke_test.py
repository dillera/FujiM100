#!/usr/bin/env python3
"""End-to-end smoke test: Model 100 (VirtualT) -> RS-232 -> fujinet-nio -> back.

Loads m100/FUJICLK.DO into the emulator, runs it from BASIC, and checks that
the 21-byte FujiBus CLOCK_GET response landed in RAM at 62000.

Requires: fujinet-nio running (scripts/start-nio.sh) and VirtualT listening on
the socket port (scripts/start-virtualt.sh).
"""
import os
import shutil
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtctl import send  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("VT_PORT", "20000"))
RAM_ADDR = 62000
# FUJICLK.DO strips the SLIP framing and un-escapes, so RAM holds the bare
# FujiBus packet: 6-byte header + 1 status param + 12-byte payload = 19 bytes.
EXPECTED_LEN = 19
# CLOCK_GET (dev 0x45, cmd 0x01) response header: dev, cmd, len=0x0013 LE.
EXPECTED_HEAD = [0x45, 0x01, 0x13, 0x00]


def fujibus_checksum(packet: list[int]) -> int:
    """Fold-add over the packet with the checksum byte (offset 4) zeroed."""
    s = 0
    for i, b in enumerate(packet):
        s += 0 if i == 4 else b
        s = (s >> 8) + (s & 0xFF)
    return s & 0xFF


def main() -> int:
    shutil.copyfile(os.path.join(ROOT, "m100", "FUJICLK.DO"),
                    os.path.join(ROOT, "virtualt", "FUJI.DO"))

    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        # lcd_mon is global in VirtualT; if a previous session left it on, its
        # async events would pollute our replies.
        send(s, "lcd_mon off")
        print(send(s, "status").strip())
        # Clear the result slot so a stale pass can't fool us.
        send(s, f"write_mem {RAM_ADDR} " + " ".join(["0"] * 24))
        for cmd, pause in [
            ("load FUJI.DO", 4),            # load from host; forces a reset to MENU
            ("key enter", 4),               # MENU cursor sits on BASIC
            ('key "LOAD \\"FUJI.DO\\"" enter', 5),
            ('key "RUN" enter', 10),
        ]:
            print(">", cmd)
            send(s, cmd)
            time.sleep(pause)
        send(s, "radix 16")
        reply = send(s, f"read_mem {RAM_ADDR} 24")

    # Reply is "<24 hex bytes>\nOk> "; pick the line that is all hex pairs.
    data = []
    for line in reply.splitlines():
        toks = line.split()
        if len(toks) >= 24 and all(len(t) == 2 for t in toks[:24]):
            try:
                data = [int(t, 16) for t in toks[:24]]
                break
            except ValueError:
                continue
    if len(data) < 24:
        print("unexpected read_mem reply:", repr(reply))
        print("FAIL")
        return 1
    count, frame = data[0], data[1:1 + EXPECTED_LEN]
    print("count :", count)
    print("frame :", " ".join(f"{b:02X}" for b in frame))

    ok = count == EXPECTED_LEN and frame[:4] == EXPECTED_HEAD
    if ok:
        want, got = fujibus_checksum(frame), frame[4]
        print(f"cksum : {got:02X} (computed {want:02X})")
        ok = want == got and frame[6] == 0x00  # status param = OK
    if ok:
        # dev cmd len(2) cksum descr status | payload: 01 00 00 00 <time u32 LE> 00 00 00 00
        ts = int.from_bytes(bytes(frame[11:15]), "little")
        print(f"device time: {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(ts))} UTC")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
