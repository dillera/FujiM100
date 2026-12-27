"""Shared helpers for driving the Model 100 on VirtualT's socket.

The ROM mirrors the LCD text at FE00H (8 x 40), so "the screen" is a memory read.
"""
from __future__ import annotations

import os
import re
import socket
import time

from vtctl import send

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("VT_PORT", "20000"))
HOST_ROOT = os.path.join(ROOT, "run", "nio-pty", "fujinet-data")   # host:/


def last_line(screen: list[str]) -> str:
    """The last non-blank LCD row: where BASIC's prompt or a result shows up."""
    for line in reversed(screen):
        if line.strip():
            return line.strip()
    return ""


class Bench:
    def __init__(self, port: int = PORT) -> None:
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        send(self.s, "lcd_mon off")
        send(self.s, "radix 10")          # radix is sticky across sessions

    def drain(self) -> None:
        self.s.setblocking(False)
        try:
            while self.s.recv(4096):
                pass
        except (BlockingIOError, OSError):
            pass
        finally:
            self.s.setblocking(True)
            self.s.settimeout(5)

    def cmd(self, c: str) -> str:
        return send(self.s, c)

    # ---- memory
    def read(self, addr: int, n: int) -> bytes:
        out = bytearray()
        while n:
            k = min(n, 256)
            for _ in range(4):
                # A late reply to an earlier command can arrive first: drain
                # it, and retry if the reply is still short.
                self.drain()
                reply = send(self.s, f"read_mem {addr} {k}")
                vals = []
                for line in reply.splitlines():
                    toks = line.split()
                    if toks and all(t.isdigit() for t in toks):
                        vals += [int(t) for t in toks]
                if len(vals) >= k:
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError(f"short read_mem at {addr}: {reply!r}")
            out += bytes(vals[:k])
            addr += k
            n -= k
        return bytes(out)

    def write(self, addr: int, data: bytes) -> None:
        for i in range(0, len(data), 24):   # VirtualT commands max ~128 chars
            chunk = data[i:i + 24]
            send(self.s, f"write_mem {addr + i} " + " ".join(str(b) for b in chunk))
        if self.read(addr, len(data)) != data:
            raise RuntimeError(f"write_mem verify failed at {addr:04X}")

    def load_co(self, path: str) -> tuple[int, int, int]:
        """Write a .CO image straight to its load address (bench shortcut for
        what FNBOOT does on a real machine). Returns (start, length, entry)."""
        with open(path, "rb") as f:
            blob = f.read()
        start, length, entry = (int.from_bytes(blob[i:i + 2], "little") for i in (0, 2, 4))
        self.write(start, blob[6:6 + length])
        return start, length, entry

    def peek16(self, addr: int) -> int:
        return int.from_bytes(self.read(addr, 2), "little")

    # ---- screen and keys
    def lcd(self) -> list[str]:
        data = self.read(0xFE00, 320)
        return [data[i * 40:(i + 1) * 40].decode("latin1") for i in range(8)]

    def dump(self, screen: list[str] | None = None) -> None:
        for line in screen or self.lcd():
            print("|" + line + "|")

    def wait_for(self, pred, what: str, timeout: float = 30) -> list[str]:
        deadline = time.time() + timeout
        while True:
            screen = self.lcd()
            if pred(screen):
                return screen
            if time.time() > deadline:
                print(f"timed out waiting for {what}; screen:")
                self.dump(screen)
                raise SystemExit("FAIL")
            time.sleep(0.3)

    def wait_text(self, text: str, timeout: float = 30) -> list[str]:
        return self.wait_for(lambda scr: any(text in line for line in scr), repr(text), timeout)

    def wait_re(self, pattern: str, timeout: float = 30) -> list[str]:
        rx = re.compile(pattern)
        return self.wait_for(lambda scr: any(rx.search(line) for line in scr), pattern, timeout)

    def type(self, text: str, enter: bool = True) -> None:
        esc = text.replace("\\", "\\\\").replace('"', '\\"')
        send(self.s, f'key "{esc}"' + (" enter" if enter else ""))

    def key(self, name: str) -> None:
        send(self.s, f"key {name}")

    def basic(self, line: str, expect: str | None = None, timeout: float = 30) -> list[str]:
        """Type a direct-mode BASIC line; wait for `expect` (default: a fresh Ok)."""
        print(">", line)
        self.type(line)
        time.sleep(0.5)
        if expect:
            return self.wait_text(expect, timeout)
        return self.wait_for(lambda scr: last_line(scr).startswith("Ok"), "Ok", timeout)

    def to_basic(self) -> None:
        """From MENU (or a stopped program), get to a BASIC Ok prompt with a clear screen."""
        if any("Select:" in l for l in self.lcd()):
            self.type("BASIC")             # MENU accepts a typed file name
            time.sleep(1.5)
        self.type("CLS")
        time.sleep(0.5)
