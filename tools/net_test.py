#!/usr/bin/env python3
"""FNK step 3: network calls and app keys, through the fujinet-lib shim.

  - serves net.bin (3000 bytes: several 300-byte network_reads, and more
    than one 1 KB NREAD chunk) over HTTP on 127.0.0.1:8099
  - loads the current FUJI.CO + FNK.CO, selects host:/m100/NETTST.CO and runs it
  - NETTST: GET net.bin (length + byte sum must match), GET a missing file
    (returns the error page, does not hang), app key absent / written / read back / deleted
  - after the app: no session left open (FNOPN 0), key store slot freed

Requires fujinet-nio + VirtualT (scripts/start-*.sh) and
  scripts/build-co.sh NETTST apps/nettest/nettest.c apps/lib/fujinet-shim.c apps/lib/fnk.asm
"""
import functools
import json
import http.server
import os
import random
import re
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from m100bench import Bench, HOST_ROOT, ROOT  # noqa: E402
from fnk_test import SYM  # noqa: E402

PORT = 8099
COSEL, CORUN = 57350, 57347


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("  http:", fmt % args)


def serve(directory: str) -> http.server.ThreadingHTTPServer:
    srv = http.server.ThreadingHTTPServer(
        ("127.0.0.1", PORT), functools.partial(Quiet, directory=directory))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main() -> int:
    data = bytes(random.Random(100).randrange(256) for _ in range(3000))
    www = tempfile.mkdtemp(prefix="nettest")
    with open(os.path.join(www, "net.bin"), "wb") as f:
        f.write(data)
    with open(os.path.join(www, "data.json"), "w") as f:
        json.dump({"current": {"temperature_2m": 21.5}, "daily": {"time": ["2026-12-27", "2026-12-28"]}}, f)
    srv = serve(www)

    os.makedirs(os.path.join(HOST_ROOT, "m100"), exist_ok=True)
    shutil.copyfile(os.path.join(ROOT, "apps", "build", "NETTST.CO"),
                    os.path.join(HOST_ROOT, "m100", "NETTST.CO"))

    b = Bench()
    b.to_basic()
    b.basic("CLEAR 256,57088")
    print("driver:", b.load_co(os.path.join(ROOT, "m100", "FUJI.CO")))
    print("kernel:", b.load_co(os.path.join(ROOT, "m100", "FNK.CO")))
    b.write(SYM["FNOPN"], b"\0")
    nkeys = SYM["NKEYS"] * SYM["KSLOT"]
    saved_keys = b.read(SYM["FKEYS"], nkeys)   # the user's app keys: put back after
    for i in range(0, nkeys, 23):
        b.write(SYM["FKEYS"] + i, bytes(min(23, nkeys - i)))

    b.write(SYM["FURI"], b"host:/m100/NETTST.CO\0")
    b.basic(f"CALL {COSEL},0,{SYM['FURI']}")
    err, org = b.read(SYM["FERR"], 1)[0], b.peek16(SYM["FORG"])
    assert err == 0, f"COSEL FERR={err:02X}"
    b.basic("CLS")
    b.type(f"CLEAR 256,{org}:CALL {CORUN}:PRINT \"FERR\";PEEK({SYM['FERR']})")
    screen = b.wait_re(r"FERR \d+ *$", timeout=180)
    b.dump(screen)
    text = "\n".join(screen)
    srv.shutdown()

    m = re.search(r"GET len (\d+) sum (\d+)", text)
    assert m, "GET line missing"
    want = (len(data), sum(data) & 0xFFFF)
    assert (int(m[1]), int(m[2])) == want, f"GET got {m[1]}/{m[2]}, want {want}"
    assert "init 0" in text, "network_init failed"
    # fujinet-nio hands back the body whatever the HTTP status (here the
    # server's error page); the status needs the Info command (not in FNK yet).
    m404 = re.search(r"404 (.*)", text)
    assert m404 and f"len {len(data)} " not in m404[1], "missing file returned the real one"
    assert "key0 0 0" in text, "key must start absent"
    assert "key1 player-m100" in text, "key did not read back"
    assert "key2 0" in text, "key was not deleted"
    assert "json 21.5 2026-12-28" in text, "JSON query through TranslateConfigure"
    assert "NETTEST DONE" in text and "FERR 0" in text, "app did not finish cleanly"
    assert b.read(SYM["FNOPN"], 1) == b"\0", "session left open"
    for i in range(0, nkeys, 23):
        b.write(SYM["FKEYS"] + i, saved_keys[i:i + 23])
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
