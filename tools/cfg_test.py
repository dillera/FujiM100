#!/usr/bin/env python3
"""Drive the FNCFG CONFIG app on the emulator through VirtualT's socket and
check each screen on the LCD (the ROM mirrors the display at FE00H):

  info screen      -> firmware + profile shown
  clock screen     -> "Clock set"
  file browser     -> host:/ listing, download SAMPLE01.TXT as SAMPLE.DO
  back in BASIC    -> read SAMPLE.DO and check its first line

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
HOST_ROOT = os.path.join(ROOT, "run", "nio-pty", "fujinet-data")


def read_bytes(reply: str, n: int) -> list[int]:
    for line in reply.splitlines():
        toks = line.split()
        if len(toks) >= n and all(len(t) == 2 for t in toks[:n]):
            try:
                return [int(t, 16) for t in toks[:n]]
            except ValueError:
                continue
    return []


def lcd(s: socket.socket) -> list[str]:
    send(s, "radix 16")
    data = read_bytes(send(s, "read_mem FE00 320"), 320)
    send(s, "radix 10")
    return [bytes(data[i * 40:(i + 1) * 40]).decode("latin1") for i in range(8)] if data else []


def dump(screen: list[str]) -> None:
    for line in screen:
        print("|" + line + "|")


def wait_for(s: socket.socket, pred, what: str, timeout: float = 60) -> list[str]:
    """Poll the LCD until pred(screen) holds; BASIC is slow and the ASCII
    program LOAD alone takes many seconds."""
    deadline = time.time() + timeout
    while True:
        screen = lcd(s)
        if screen and pred(screen):
            return screen
        if time.time() > deadline:
            print(f"timed out waiting for {what}; screen:")
            dump(screen)
            raise SystemExit("FAIL")
        time.sleep(0.5)


def step(s: socket.socket, cmd: str, pause: float, expect: str | None = None) -> list[str]:
    print(">", cmd)
    send(s, cmd)
    time.sleep(pause)
    if expect is None:
        return lcd(s)
    return wait_for(s, lambda scr: any(expect in line for line in scr), repr(expect))


def not_busy(screen: list[str]) -> bool:
    return not any("Wait" in line for line in screen)


def main() -> int:
    for name in ("FUJI.CO", "FNCFG.DO"):
        shutil.copyfile(os.path.join(ROOT, "m100", name), os.path.join(ROOT, "virtualt", name))
    sample = os.path.join(HOST_ROOT, "SAMPLE01.TXT")
    if not os.path.exists(sample):
        with open(sample, "w") as f:
            f.write("FujiNet M100 sample file 01\n")

    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        send(s, "lcd_mon off")
        send(s, "radix 10")
        print(send(s, "status").strip())
        step(s, "load FUJI.CO", 3)
        step(s, "load FNCFG.DO", 4)
        step(s, "key enter", 3)                                  # MENU -> BASIC
        step(s, 'key "LOAD \\"FNCFG\\"" enter', 3)
        wait_for(s, not_busy, "LOAD to finish")               # tokenizing takes a while
        step(s, 'key "RUN" enter', 3, "FujiNet CONFIG")
        # Info
        step(s, 'key "1"', 4, "Firmware:")
        step(s, 'key "1"', 0, "Profile :")
        step(s, "key enter", 2, "FujiNet CONFIG")
        # Clock
        step(s, 'key "2"', 6, "Clock set:")
        step(s, "key enter", 2, "FujiNet CONFIG")
        # Files: a full URI (anything with ':') bypasses the TNFS host shortcut
        step(s, 'key "3"', 2, "TNFS host")
        screen = step(s, 'key "host:/" enter', 7, "SAMPLE01.TXT")
        index = next(line.split()[0] for line in screen if "SAMPLE01.TXT" in line)
        step(s, f'key "{index}"', 3, "Save as")
        step(s, "key enter", 8, "Saved SAMPLE.DO")
        step(s, "key enter", 3, " open ")                       # back to the listing
        step(s, 'key "q"', 2, "FujiNet CONFIG")
        step(s, 'key "q"', 4)                                   # MENU
        # Verify the downloaded file from BASIC
        step(s, "key enter", 3)
        # A$="" first: the app leaves A$ holding the last downloaded chunk, which
        # would make a stale value look like a successful read.
        step(s, 'key "CLOSE:A$=\\"\\"" enter', 2)
        screen = step(s, 'key "OPEN \\"SAMPLE\\" FOR INPUT AS 1:A$=INPUT$(27,1):PRINT A$:CLOSE" enter', 2,
                      "FujiNet M100 sample file 01")
    dump(screen)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
