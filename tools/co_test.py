#!/usr/bin/env python3
"""End-to-end test of the assembly driver: Model 100 (VirtualT) -> FUJI.CO ->
RS-232 -> fujinet-nio -> back, including setting the Model 100 clock.

Loads m100/FUJI.CO and m100/FUJITST.DO into the emulator and runs the BASIC
test, which:
  1. LOADMs the driver and calls INIT
  2. sends a CLOCK_GET via XFER and records STAT / reply length
  3. sets a bogus TIME$/DATE$, then calls SETCLK
  4. records STAT and TIME$+DATE$+DAY$ at 61600 for us to read back

Requires: fujinet-nio running (scripts/start-nio.sh) and VirtualT listening on
the socket port (scripts/start-virtualt.sh).
"""
import datetime as dt
import os
import shutil
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtctl import send  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("VT_PORT", "20000"))
RESULT_ADDR = 61600
RESULT_LEN = 24
CLOCK_GET_REPLY_LEN = 19  # header(6) + status + payload(12)
DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def read_bytes(reply: str, n: int) -> list[int]:
    for line in reply.splitlines():
        toks = line.split()
        if len(toks) >= n and all(len(t) == 2 for t in toks[:n]):
            try:
                return [int(t, 16) for t in toks[:n]]
            except ValueError:
                continue
    return []


def main() -> int:
    # Model 100 file names are at most 6 characters plus a 2-character type.
    for name in ("FUJI.CO", "FTEST.DO"):
        shutil.copyfile(os.path.join(ROOT, "m100", name), os.path.join(ROOT, "virtualt", name))

    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        send(s, "lcd_mon off")
        send(s, "radix 10")               # radix is sticky across sessions
        print(send(s, "status").strip())
        send(s, f"write_mem {RESULT_ADDR} " + " ".join(["255"] * RESULT_LEN))
        for cmd, pause in [
            ("load FUJI.CO", 3),
            ("load FTEST.DO", 4),           # each load resets to the MENU
            ("key enter", 4),               # MENU cursor sits on BASIC
            ('key "LOAD \\"FTEST\\"" enter', 5),
            ('key "RUN" enter', 14),
        ]:
            print(">", cmd)
            print(send(s, cmd).strip())
            time.sleep(pause)
        started = time.time()
        send(s, "radix 16")
        reply = send(s, f"read_mem {RESULT_ADDR} {RESULT_LEN}")
        lcd = read_bytes(send(s, "read_mem FE00 320"), 320)  # ROM's LCD text mirror
        send(s, "radix 10")

    data = read_bytes(reply, RESULT_LEN)
    if not data:
        print("unexpected read_mem reply:", repr(reply))
        print("FAIL")
        return 1
    xfer_stat, xfer_len, clk_stat = data[0], data[1], data[2]
    text = bytes(data[3:3 + 19]).decode("ascii", "replace")
    print(f"XFER   stat={xfer_stat} len={xfer_len}")
    print(f"SETCLK stat={clk_stat}")
    print(f"M100 clock: {text[:8]} {text[8:16]} {text[16:19]}")

    ok = xfer_stat == 0 and xfer_len == CLOCK_GET_REPLY_LEN and clk_stat == 0
    if ok:
        try:
            m100 = dt.datetime.strptime(text[:16], "%H:%M:%S%m/%d/%y")
        except ValueError:
            print("clock string did not parse")
            m100 = None
            ok = False
        if m100 is not None:
            # The device reports its own local time; accept UTC or host-local.
            now_utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
            now_loc = dt.datetime.now()
            # the BASIC program ran some seconds before we read the result
            elapsed = time.time() - started + 14
            deltas = [abs((m100 - ref).total_seconds()) for ref in (now_utc, now_loc)]
            print(f"delta vs host utc/local: {deltas[0]:.0f}s / {deltas[1]:.0f}s (window {elapsed + 60:.0f}s)")
            ok = min(deltas) <= elapsed + 60
            if text[16:19] != DAYS[(m100.weekday() + 1) % 7]:
                print(f"weekday mismatch: M100 says {text[16:19]}, expected {DAYS[(m100.weekday() + 1) % 7]}")
                ok = False
    if not ok and lcd:
        print("--- Model 100 screen ---")
        for i in range(8):
            print("|" + bytes(lcd[i * 40:(i + 1) * 40]).decode("latin1") + "|")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
