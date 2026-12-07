#!/usr/bin/env python3
"""Large-reply test for the assembly driver: list the daemon's host directory
(FileDevice LIST, dev 0xFE cmd 0x02) from the Model 100 and check that the
whole reply landed in RXBUF intact. With a dozen files in the host root the
reply is several hundred bytes, far beyond the ROM's 64-byte RS-232 buffer.

The BASIC program is generated here so the request bytes come from the
reference Python client (fujinet_tools.fileproto), not hand-typed.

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
RESULT_ADDR = 61600
TXBUF, RXBUF = 61440, 61696
URI = "host:/"

BASIC = """10 CLEAR 256,60416
20 LOADM "FUJI"
30 CALL 60416
40 R=61600:FOR I=0 TO 7:POKE R+I,0:NEXT
50 POKE 61440,254:POKE 61441,2:POKE 61445,0
60 FOR I=0 TO {last}:READ B:POKE 61446+I,B:NEXT
70 DATA {data}
80 CALL 60419,0,{count}
90 S=PEEK(60434):N=PEEK(60435)+256*PEEK(60436)
100 PRINT "STAT";S;"LEN";N
110 POKE R,S:POKE R+1,N-256*INT(N/256):POKE R+2,INT(N/256):POKE R+3,1
"""


def build_list_req(uri: str, start: int, max_payload: int) -> bytes:
    """Same bytes as fujinet_tools.fileproto.build_list_req (kept inline so this
    test does not need pyserial): u8 version=1, u16 uriLen, uri, u16 start,
    u16 maxPayloadBytes."""
    u = uri.encode()
    return bytes([1, len(u) & 0xFF, len(u) >> 8]) + u + start.to_bytes(2, "little") \
        + max_payload.to_bytes(2, "little")


def calc_checksum(data: bytes) -> int:
    chk = 0
    for b in data:
        chk += b
        chk = ((chk >> 8) + (chk & 0xFF)) & 0xFFFF
    return chk & 0xFF


def read_bytes(reply: str, n: int) -> list[int]:
    for line in reply.splitlines():
        toks = line.split()
        if len(toks) >= n and all(len(t) == 2 for t in toks[:n]):
            try:
                return [int(t, 16) for t in toks[:n]]
            except ValueError:
                continue
    return []


def read_mem(s: socket.socket, addr: int, n: int) -> list[int]:
    out: list[int] = []
    while len(out) < n:
        chunk = min(256, n - len(out))
        got = read_bytes(send(s, f"read_mem {addr + len(out)} {chunk}"), chunk)
        if not got:
            break
        out += got
    return out


def main() -> int:
    req = build_list_req(URI, 0, 1000)
    prog = BASIC.format(last=len(req) - 1, data=",".join(str(b) for b in req), count=len(req))
    with open(os.path.join(ROOT, "virtualt", "FLIST.DO"), "w", newline="\r\n") as f:
        f.write(prog)
    shutil.copyfile(os.path.join(ROOT, "m100", "FUJI.CO"), os.path.join(ROOT, "virtualt", "FUJI.CO"))
    # Make sure the listing is well past the ROM's 64-byte buffer.
    for i in range(1, 13):
        path = os.path.join(HOST_ROOT, f"SAMPLE{i:02d}.TXT")
        if not os.path.exists(path):
            with open(path, "w") as f:
                f.write(f"FujiNet M100 sample file {i:02d}\n")
    expected_names = sorted(os.listdir(HOST_ROOT))

    with socket.create_connection(("127.0.0.1", PORT), timeout=5) as s:
        send(s, "lcd_mon off")
        send(s, "radix 10")
        print(send(s, "status").strip())
        send(s, f"write_mem {RESULT_ADDR} 255 255 255 0")
        for cmd, pause in [
            ("load FUJI.CO", 3),
            ("load FLIST.DO", 4),
            ("key enter", 4),
            ('key "LOAD \\"FLIST\\"" enter', 5),
            ('key "RUN" enter', 10),
        ]:
            print(">", cmd)
            send(s, cmd)
            time.sleep(pause)
        send(s, "radix 16")
        res = read_mem(s, RESULT_ADDR, 4)
        stat, n = res[0], res[1] | res[2] << 8
        done = res[3] == 1
        frame = read_mem(s, RXBUF, n) if 0 < n <= 1264 else []
        lcd = read_mem(s, 0xFE00, 320)
        send(s, "radix 10")

    print(f"BASIC finished: {done}   STAT={stat}   RXLEN={n}")
    ok = done and stat == 0 and len(frame) == n and n > 64
    if ok:
        head = frame[:7]
        print("header:", " ".join(f"{b:02X}" for b in head))
        tmp = list(frame)
        tmp[4] = 0
        ok = (head[0], head[1]) == (0xFE, 0x02) and head[2] | head[3] << 8 == n \
            and calc_checksum(bytes(tmp)) == frame[4] and head[6] == 0
        print("checksum:", "ok" if calc_checksum(bytes(tmp)) == frame[4] else "BAD")
    if ok:
        payload = bytes(frame[7:])
        names = [nm for nm in expected_names if nm.encode() in payload]
        print(f"entries found in payload: {len(names)}/{len(expected_names)}")
        ok = names == expected_names
    if not ok and lcd:
        print("--- Model 100 screen ---")
        for i in range(8):
            print("|" + bytes(lcd[i * 40:(i + 1) * 40]).decode("latin1") + "|")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
