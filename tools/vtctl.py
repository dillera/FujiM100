#!/usr/bin/env python3
"""Tiny client for VirtualT's remote-control socket (virtualt -p PORT).

Protocol: each command is one socket message (no trailing newline); VirtualT
replies with zero or more "\n"-terminated lines followed by "Ok".  Async
events (breakpoints, lcd_mon output) arrive as lines starting with "event,".

Usage:
    vtctl.py [--port 20000] [--delay S] [--listen S] CMD [CMD ...]

Examples:
    vtctl.py status "radix 16" "read_mem 62000 24"
    vtctl.py --delay 2 "lcd_mon on" "key enter" --listen 5
"""
import argparse
import socket
import sys
import time


def send(sock: socket.socket, cmd: str, timeout: float = 5.0) -> str:
    sock.sendall(cmd.encode("latin-1"))
    sock.settimeout(timeout)
    buf = b""
    while True:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        if buf.rstrip().endswith(b"Ok") or buf.rstrip().endswith(b"Ok>") or b"Error" in buf:
            break
    return buf.decode("latin-1")


def listen(sock: socket.socket, seconds: float) -> None:
    """Print anything VirtualT sends (async events) for `seconds`."""
    deadline = time.monotonic() + seconds
    sock.settimeout(0.5)
    while time.monotonic() < deadline:
        try:
            chunk = sock.recv(4096)
        except socket.timeout:
            continue
        if not chunk:
            break
        sys.stdout.write(chunk.decode("latin-1"))
        sys.stdout.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=20000)
    ap.add_argument("--delay", type=float, default=0.05, help="gap between commands")
    ap.add_argument("--listen", type=float, default=0.0,
                    help="after the commands, print async events for this many seconds")
    ap.add_argument("cmds", nargs="*")
    args = ap.parse_args()

    with socket.create_connection((args.host, args.port), timeout=5) as s:
        for cmd in args.cmds:
            reply = send(s, cmd)
            sys.stdout.write(f"> {cmd}\n{reply}\n")
            sys.stdout.flush()
            time.sleep(args.delay)
        if args.listen > 0:
            listen(s, args.listen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
