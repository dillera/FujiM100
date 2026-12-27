#!/usr/bin/env python3
"""Build m100/FN.DO: the Model 100's FujiNet entry point, as ASCII BASIC.

FN is two things in one file:

  lines 10-95    the MENU stub: CLEAR down to the kernel, run the launcher,
                 CLEAR down to the chosen app, run it, loop
  lines 1000+    the kernel installer: the code of FNK.CO (E000H) and
                 FUJI.CO (EC00H) as DATA, 6 bits per character

On a bare machine it arrives through the ROM's own serial loader
(RUN "COM:98N1ENN", fujinet-nio's bootstrap push), installs the kernel and
saves itself as FN.BA. Whenever the kernel is missing or older than the one
in its DATA (signature at KSIG), it reinstalls it, so a cold-started or
clobbered kernel heals on the next run of FN. The kernel's data area
(E900H-EBFFH: host, app keys) is never part of the DATA.

    tools/mkfn.py            -> m100/FN.DO
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M100 = os.path.join(ROOT, "m100")
PER_LINE = 45          # bytes per DATA line (60 characters)


def symbols(name: str) -> dict[str, int]:
    syms = {}
    with open(os.path.join(M100, name)) as f:
        for line in f:
            p = line.split()
            if len(p) >= 3 and p[1] == "EQU":
                syms[p[0]] = int(p[2].rstrip("H"), 16)
    return syms


def co_image(name: str) -> tuple[int, bytes]:
    with open(os.path.join(M100, name), "rb") as f:
        blob = f.read()
    start = int.from_bytes(blob[0:2], "little")
    length = int.from_bytes(blob[2:4], "little")
    return start, blob[6:6 + length]


def encode(chunk: bytes) -> str:
    """3 bytes -> 4 characters '0'..'o' (6 bits + 48). No quotes or commas."""
    padded = chunk + bytes(-len(chunk) % 3)
    out = []
    for i in range(0, len(padded), 3):
        v = padded[i] << 16 | padded[i + 1] << 8 | padded[i + 2]
        out += [chr(48 + (v >> s & 63)) for s in (18, 12, 6, 0)]
    return "".join(out)


def main() -> int:
    fnk, fuji = symbols("FNK.SYM"), symbols("FUJI.SYM")
    ksig = fnk["KSIG"]
    segs = [co_image("FNK.CO"), co_image("FUJI.CO")]
    with open(os.path.join(M100, "FNK.CO"), "rb") as f:
        fnk_blob = f.read()
    abi = fnk_blob[6 + ksig - segs[0][0] + 2]
    vers = segs[1][1][fuji["VERS"] - segs[1][0]]
    forg, ferr = fnk["FORG"], fnk["FERR"]
    kbase = segs[0][0]          # code and jump table (E000)
    ceiling = fnk["KBASE"]      # lowest kernel byte: BASIC must stay below it

    lines = [
        f"10 SCREEN 0,0:CLEAR 256,{ceiling}:ON ERROR GOTO 90",
        f"20 IF PEEK({ksig})<>70 OR PEEK({ksig + 1})<>75 OR PEEK({ksig + 2})<>{abi} OR "
        f"PEEK({fuji['BASE']})<>195 OR PEEK({fuji['VERS']})<>{vers} THEN GOSUB 1000",
        f"30 CALL {kbase}:A=PEEK({forg})+256*PEEK({forg + 1}):IF A=0 THEN CLS:MENU",
        f"40 CLEAR 256,A:ON ERROR GOTO 90:CALL {kbase + 3}:E=PEEK({ferr}):"
        f"IF E THEN PRINT \"Load error\";E:GOSUB 80",
        "50 GOTO 10",
        "80 FOR I=1 TO 1500:NEXT:RETURN",
        "90 IF ERL=40 THEN PRINT \"Not enough free RAM for this app\":GOSUB 80:RESUME 10",
        "95 PRINT \"Error\";ERR;\"in\";ERL:END",
        "1000 CLS:PRINT \"Installing the FujiNet kernel\":RESTORE 2000:READ N",
        "1010 FOR G=1 TO N:READ A,L",
        "1020 READ D$,K:S=0:FOR I=1 TO LEN(D$) STEP 4",
        "1030 C=ASC(MID$(D$,I,1))-48:D=ASC(MID$(D$,I+1,1))-48:"
        "E=ASC(MID$(D$,I+2,1))-48:F=ASC(MID$(D$,I+3,1))-48",
        "1040 B=C*4+INT(D/16):GOSUB 1100:B=(D AND 15)*16+INT(E/4):GOSUB 1100:"
        "B=(E AND 3)*64+F:GOSUB 1100:NEXT",
        "1050 IF S<>K THEN PRINT:PRINT \"Bad DATA in FN near\";A:END",
        "1060 PRINT \".\";:IF L>0 THEN 1020",
        # SAVE inside a running program ends it (back to Ok), so it comes last.
        "1070 NEXT:PRINT:PRINT \"Kernel installed. Select FN in the MENU.\":SAVE \"FN\"",
        "1100 IF L>0 THEN POKE A,B:A=A+1:L=L-1:S=S+B",
        "1110 RETURN",
        f"2000 DATA {len(segs)}",
    ]
    n = 2010
    for start, img in segs:
        lines.append(f"{n} DATA {start},{len(img)}")
        n += 10
        for i in range(0, len(img), PER_LINE):
            chunk = img[i:i + PER_LINE]
            lines.append(f'{n} DATA "{encode(chunk)}",{sum(chunk)}')
            n += 10
    for line in lines:
        assert len(line) < 250, line[:40]
    out = os.path.join(M100, "FN.DO")
    with open(out, "w", newline="") as f:
        f.write("\r\n".join(lines) + "\r\n")
    print(f"{out}: {len(lines)} lines, {sum(len(l) + 2 for l in lines)} bytes; "
          + ", ".join(f"{s:04X}+{len(i)}" for s, i in segs) + f", ABI {abi}, driver v{vers}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
