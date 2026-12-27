#!/usr/bin/env python3
"""FN end to end on the emulator: install, launcher, run an app, come back.

  1. wipe the kernel (code and data area) -> FN must reinstall it
  2. LOAD "FN.DO" : RUN  -> installer, SAVE "FN", launcher asks for the host
  3. host:/m100/ -> listing shows HELLO.CO and SUB/ (only *.CO and directories)
  4. open SUB/, see HI2.CO, U)p back
  5. pick HELLO.CO -> loads, runs ("HELLO from FNK"), key -> back in the launcher
  6. Q -> MENU, which now lists FN.BA

Requires fujinet-nio + VirtualT (scripts/start-*.sh), apps/build/HELLO.CO and
m100/FN.DO (tools/mkfn.py).
"""
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT, last_line  # noqa: E402


def entry_key(screen: list[str], name: str) -> str:
    for line in screen:
        if name in line:
            return line.split()[0]
    raise SystemExit(f"FAIL: {name} not listed")


def main() -> int:
    m100 = os.path.join(HOST_ROOT, "m100")
    os.makedirs(os.path.join(m100, "SUB"), exist_ok=True)
    hello = os.path.join(ROOT, "apps", "build", "HELLO.CO")
    shutil.copyfile(hello, os.path.join(m100, "HELLO.CO"))
    shutil.copyfile(hello, os.path.join(m100, "SUB", "HI2.CO"))
    with open(os.path.join(m100, "README.TXT"), "w") as f:
        f.write("not an app: the *.CO filter must hide this\n")
    shutil.copyfile(os.path.join(ROOT, "m100", "FN.DO"), os.path.join(ROOT, "virtualt", "FN.DO"))

    b = Bench()
    b.cmd("kill FN.BA")
    b.cmd("load FN.DO")                   # (socket load drops VirtualT to MENU)
    time.sleep(2)
    b.to_basic()
    b.basic("CLEAR 256,57344")
    b.write(0xE000, bytes(64))            # kernel code gone ...
    b.write(0xE900, bytes(32))            # ... and its data area (forces the host prompt)
    b.type('LOAD "FN.DO"')
    time.sleep(1)
    b.wait_for(lambda scr: last_line(scr) == "Ok", "LOAD", 90)
    b.basic('KILL "FN.DO"')               # the tokenized copy in BASIC is all we need
    t0 = time.time()
    b.type("RUN")
    b.wait_text("Installing the FujiNet kernel", 30)
    b.wait_text("Kernel installed", 600)
    b.wait_for(lambda scr: last_line(scr) == "Ok", "SAVE", 30)   # SAVE ends the program
    print(f"installed in {time.time() - t0:.0f} s")
    b.type("RUN")                         # same as selecting FN.BA in the MENU
    b.wait_text("TNFS host", 60)
    b.type("host:/m100/")
    screen = b.wait_text("Q)uit", 30)
    b.dump(screen)
    assert not any("README" in l for l in screen), "filter let a non-.CO file through"
    b.type(entry_key(screen, "SUB/"), enter=False)
    screen = b.wait_text("HI2.CO", 30)
    b.type("u", enter=False)
    screen = b.wait_text("HELLO.CO", 30)
    b.type(entry_key(screen, "HELLO.CO"), enter=False)
    screen = b.wait_text("Press a key", 60)
    b.dump(screen)
    assert any("HELLO from FNK" in l for l in screen)
    b.type(" ", enter=False)
    screen = b.wait_text("Q)uit", 30)     # back in the launcher, host remembered
    b.type("q", enter=False)
    screen = b.wait_text("Select:", 30)
    b.dump(screen)
    assert any("FN.BA" in l for l in screen), "FN did not save itself"
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
