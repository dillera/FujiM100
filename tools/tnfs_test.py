#!/usr/bin/env python3
"""Drive FNCFG's TNFS browser on the emulator against a real TNFS server.

Types just the host name, checks the root listing appears, opens a
subdirectory, goes back Up, checks Up stops at the server root, quits, and
checks the host was remembered in FNHOST.DO.

Usage: python3 tools/tnfs_test.py [host] [subdir]
       (default fujinet.diller.org GAMES)

Requires: fujinet-nio running (scripts/start-nio.sh) with network access, and
VirtualT listening on the socket port (scripts/start-virtualt.sh).
"""
import os
import shutil
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vtctl import send  # noqa: E402
from cfg_test import dump, lcd, not_busy, step, wait_for  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("VT_PORT", "20000"))


def index_of(screen: list[str], name: str) -> str:
    for line in screen:
        if name in line:
            return line.split()[0]
    raise SystemExit(f"FAIL: {name} not on screen")


def main() -> int:
    host = sys.argv[1] if len(sys.argv) > 1 else "fujinet.diller.org"
    subdir = sys.argv[2] if len(sys.argv) > 2 else "GAMES"
    for name in ("FUJI.CO", "FNCFG.DO"):
        shutil.copyfile(os.path.join(ROOT, "m100", name), os.path.join(ROOT, "virtualt", name))

    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        send(s, "lcd_mon off")
        send(s, "radix 10")
        print(send(s, "status").strip())
        step(s, "load FUJI.CO", 3)
        step(s, "load FNCFG.DO", 4)
        step(s, "kill FNHOST.DO", 1)                       # start without a remembered host
        step(s, "key enter", 3)
        step(s, 'key "LOAD \\"FNCFG\\"" enter', 3)
        wait_for(s, not_busy, "LOAD to finish")
        step(s, 'key "RUN" enter', 3, "Browse a TNFS host")
        step(s, 'key "3"', 2, "TNFS host")
        screen = step(s, f'key "{host}" enter', 3, subdir)
        dump(screen)
        root_header = screen[0]
        if not root_header.startswith("/"):
            raise SystemExit("FAIL: root header should show '/'")
        screen = step(s, f'key "{index_of(screen, subdir)}"', 3, f"/{subdir}/")
        dump(screen)
        step(s, 'key "u"', 3, subdir)                          # back at the root
        screen = step(s, 'key "u"', 3, subdir)                 # Up at the root stays put
        if not screen[0].startswith("/ "):
            dump(screen)
            raise SystemExit("FAIL: Up climbed past the server root")
        step(s, 'key "q"', 2, "FujiNet CONFIG")
        # Back in, Enter alone should reuse the remembered host
        step(s, 'key "3"', 2, f"Enter = {host}")
        step(s, "key enter", 3, subdir)
        step(s, 'key "q"', 2, "FujiNet CONFIG")
        step(s, 'key "q"', 3)
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
