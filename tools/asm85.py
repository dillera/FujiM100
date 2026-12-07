#!/usr/bin/env python3
"""asm85.py - a small two-pass Intel 8085 cross assembler that writes
Tandy Model 100 .CO files.

Why this exists: Homebrew has no 8085 assembler, and VirtualT's assembler is
only reachable from its GUI IDE. The 8085 instruction set is tiny, so a
self-contained assembler keeps the toolchain reproducible.

Syntax (classic Intel style):

    LABEL:  MVI  A,0C3H      ; comment
            LXI  H,TXBUF+6
            JMP  $+3
    TXBUF   EQU  0F000H
            ORG  0EC00H
            DB   1,2,"text",'c'
            DW   LABEL
            DS   16          ; reserve (no bytes emitted)
            END  ENTRY       ; optional execution address

Numbers: 123, 0F000H (hex, must start with a digit), 0xF000, 10101010B,
'c', $ (current address). Operators: + - * / % & | ^ ~ << >> and parens;
HIGH(x), LOW(x).

.CO format: 6-byte header = start address, byte length, entry address (all
little-endian u16), followed by the image. Trailing DS space is not emitted,
so buffers declared after the code do not bloat the file.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

REG8 = {"B": 0, "C": 1, "D": 2, "E": 3, "H": 4, "L": 5, "M": 6, "A": 7}
RP = {"B": 0, "D": 1, "H": 2, "SP": 3}
RP_PSW = {"B": 0, "D": 1, "H": 2, "PSW": 3}
CC = {"NZ": 0, "Z": 1, "NC": 2, "C": 3, "PO": 4, "PE": 5, "P": 6, "M": 7}

SIMPLE = {
    "NOP": 0x00, "HLT": 0x76, "RLC": 0x07, "RRC": 0x0F, "RAL": 0x17, "RAR": 0x1F,
    "DAA": 0x27, "CMA": 0x2F, "STC": 0x37, "CMC": 0x3F, "RET": 0xC9, "PCHL": 0xE9,
    "XCHG": 0xEB, "XTHL": 0xE3, "SPHL": 0xF9, "EI": 0xFB, "DI": 0xF3,
    "RIM": 0x20, "SIM": 0x30,
}
ALU_R = {"ADD": 0x80, "ADC": 0x88, "SUB": 0x90, "SBB": 0x98,
         "ANA": 0xA0, "XRA": 0xA8, "ORA": 0xB0, "CMP": 0xB8}
ALU_I = {"ADI": 0xC6, "ACI": 0xCE, "SUI": 0xD6, "SBI": 0xDE,
         "ANI": 0xE6, "XRI": 0xEE, "ORI": 0xF6, "CPI": 0xFE}
# Conditional jump/call/return bases: opcode = base | cc << 3
COND = {"J": 0xC2, "C": 0xC4, "R": 0xC0}
ABS16 = {"JMP": 0xC3, "CALL": 0xCD, "LDA": 0x3A, "STA": 0x32, "LHLD": 0x2A, "SHLD": 0x22}
DIRECTIVES = {"ORG", "EQU", "DB", "DW", "DS", "END", "DEFB", "DEFW", "DEFS"}


class AsmError(Exception):
    pass


class Assembler:
    def __init__(self) -> None:
        self.symbols: dict[str, int] = {}
        self.mem: dict[int, int] = {}
        self.pc = 0
        self.org: int | None = None
        self.entry: int | None = None
        self.pass_no = 1
        self.listing: list[str] = []
        self.undefined: set[str] = set()

    # ---- expressions -------------------------------------------------
    _num_re = re.compile(
        r"'(.)'|0[xX]([0-9A-Fa-f]+)|([0-9][0-9A-Fa-f]*)[hH]\b|([01]+)[bB]\b|([0-9]+)\b")

    def _subst(self, expr: str) -> str:
        def num(m: re.Match) -> str:
            if m.group(1) is not None:
                return str(ord(m.group(1)))
            if m.group(2) is not None:
                return str(int(m.group(2), 16))
            if m.group(3) is not None:
                return str(int(m.group(3), 16))
            if m.group(4) is not None:
                return str(int(m.group(4), 2))
            return str(int(m.group(5)))
        out = self._num_re.sub(num, expr)
        out = out.replace("$", str(self.pc))
        return out

    def eval(self, expr: str) -> int:
        expr = expr.strip()
        if not expr:
            raise AsmError("empty expression")
        text = self._subst(expr)
        names: dict[str, object] = {
            "HIGH": lambda x: (x >> 8) & 0xFF,
            "LOW": lambda x: x & 0xFF,
        }
        for ident in set(re.findall(r"[A-Za-z_.][A-Za-z0-9_.]*", text)):
            if ident in names:
                continue
            key = ident.upper()
            if key in self.symbols:
                names[ident] = self.symbols[key]
            elif self.pass_no == 1:
                self.undefined.add(key)
                names[ident] = 0
            else:
                raise AsmError(f"undefined symbol {ident}")
        try:
            val = eval(text, {"__builtins__": {}}, names)  # noqa: S307 - restricted namespace
        except Exception as e:  # pragma: no cover - surfaced as assembly error
            raise AsmError(f"bad expression '{expr}': {e}") from e
        if not isinstance(val, int):
            raise AsmError(f"expression '{expr}' is not an integer")
        return val

    # ---- emission ----------------------------------------------------
    def emit(self, *bs: int) -> list[int]:
        out = []
        for b in bs:
            b &= 0xFF
            if self.pass_no == 2:
                if self.pc in self.mem:
                    raise AsmError(f"address {self.pc:04X} assembled twice")
                self.mem[self.pc] = b
            out.append(b)
            self.pc = (self.pc + 1) & 0xFFFF
        return out

    def byte(self, expr: str) -> int:
        v = self.eval(expr)
        if self.pass_no == 2 and not -128 <= v <= 255:
            raise AsmError(f"value {v} does not fit in a byte")
        return v & 0xFF

    def word(self, expr: str) -> tuple[int, int]:
        v = self.eval(expr)
        if self.pass_no == 2 and not -32768 <= v <= 0xFFFF:
            raise AsmError(f"value {v} does not fit in 16 bits")
        return v & 0xFF, (v >> 8) & 0xFF

    # ---- parsing -----------------------------------------------------
    @staticmethod
    def split_operands(s: str) -> list[str]:
        ops, cur, depth, quote = [], "", 0, None
        for ch in s:
            if quote:
                cur += ch
                if ch == quote:
                    quote = None
            elif ch in "'\"":
                quote = ch
                cur += ch
            elif ch == "(":
                depth += 1
                cur += ch
            elif ch == ")":
                depth -= 1
                cur += ch
            elif ch == "," and depth == 0:
                ops.append(cur.strip())
                cur = ""
            else:
                cur += ch
        if cur.strip():
            ops.append(cur.strip())
        return ops

    @staticmethod
    def strip_comment(line: str) -> str:
        out, quote = "", None
        for ch in line:
            if quote:
                out += ch
                if ch == quote:
                    quote = None
            elif ch in "'\"":
                quote = ch
                out += ch
            elif ch == ";":
                break
            else:
                out += ch
        return out.rstrip()

    def assemble_line(self, raw: str, lineno: int) -> None:
        line = self.strip_comment(raw)
        if not line.strip():
            self.listing.append(f"{'':4} {'':14} {raw.rstrip()}")
            return
        label = None
        m = re.match(r"^([A-Za-z_.][A-Za-z0-9_.]*)\s*:?(\s|$)", line)
        if m and (line[0] not in " \t"):
            label = m.group(1).upper()
            line = line[m.end(1):].lstrip(": \t")
        parts = line.split(None, 1)
        mnem = parts[0].upper() if parts else ""
        operands = self.split_operands(parts[1]) if len(parts) > 1 else []

        if mnem == "EQU":
            if not label:
                raise AsmError("EQU needs a label")
            val = self.eval(operands[0])
            if self.pass_no == 1 and label in self.symbols and self.symbols[label] != val:
                raise AsmError(f"symbol {label} redefined")
            self.symbols[label] = val & 0xFFFF
            self.listing.append(f"{'':4} ={val:04X}{'':9} {raw.rstrip()}")
            return

        if label:
            if self.pass_no == 1:
                if label in self.symbols:
                    raise AsmError(f"duplicate label {label}")
                self.symbols[label] = self.pc
            elif self.symbols.get(label) != self.pc:
                raise AsmError(f"phase error on label {label}")

        start_pc = self.pc
        emitted: list[int] = []
        if mnem:
            emitted = self.instruction(mnem, operands)
        hexs = " ".join(f"{b:02X}" for b in emitted)
        self.listing.append(f"{start_pc:04X} {hexs:14} {raw.rstrip()}")

    def instruction(self, mnem: str, ops: list[str]) -> list[int]:
        n = len(ops)

        def need(k: int) -> None:
            if n != k:
                raise AsmError(f"{mnem} expects {k} operand(s), got {n}")

        if mnem == "ORG":
            need(1)
            self.pc = self.eval(ops[0]) & 0xFFFF
            if self.org is None:
                self.org = self.pc
            return []
        if mnem in ("DS", "DEFS"):
            need(1)
            if self.pass_no == 1:
                saved = set(self.undefined)
                size = self.eval(ops[0])
                if self.undefined - saved:
                    raise AsmError("DS size must not use forward references")
            else:
                size = self.eval(ops[0])
            self.pc = (self.pc + size) & 0xFFFF
            return []
        if mnem in ("DB", "DEFB"):
            out: list[int] = []
            for op in ops:
                if len(op) >= 2 and op[0] == op[-1] and op[0] in "\"'" and len(op) > 3:
                    out += self.emit(*[ord(c) for c in op[1:-1]])
                else:
                    out += self.emit(self.byte(op))
            return out
        if mnem in ("DW", "DEFW"):
            out = []
            for op in ops:
                out += self.emit(*self.word(op))
            return out
        if mnem == "END":
            if n == 1:
                self.entry = self.eval(ops[0]) & 0xFFFF
            return []

        if mnem in SIMPLE:
            need(0)
            return self.emit(SIMPLE[mnem])
        if mnem == "MOV":
            need(2)
            d, s = self.reg8(ops[0]), self.reg8(ops[1])
            if d == 6 and s == 6:
                raise AsmError("MOV M,M is HLT")
            return self.emit(0x40 | d << 3 | s)
        if mnem == "MVI":
            need(2)
            return self.emit(0x06 | self.reg8(ops[0]) << 3, self.byte(ops[1]))
        if mnem == "LXI":
            need(2)
            return self.emit(0x01 | self.rp(ops[0]) << 4, *self.word(ops[1]))
        if mnem in ("LDAX", "STAX"):
            need(1)
            rp = self.rp(ops[0])
            if rp > 1:
                raise AsmError(f"{mnem} only takes B or D")
            return self.emit((0x0A if mnem == "LDAX" else 0x02) | rp << 4)
        if mnem in ALU_R:
            need(1)
            return self.emit(ALU_R[mnem] | self.reg8(ops[0]))
        if mnem in ALU_I:
            need(1)
            return self.emit(ALU_I[mnem], self.byte(ops[0]))
        if mnem in ("INR", "DCR"):
            need(1)
            return self.emit((0x04 if mnem == "INR" else 0x05) | self.reg8(ops[0]) << 3)
        if mnem in ("INX", "DCX", "DAD"):
            need(1)
            base = {"INX": 0x03, "DCX": 0x0B, "DAD": 0x09}[mnem]
            return self.emit(base | self.rp(ops[0]) << 4)
        if mnem in ABS16:
            need(1)
            return self.emit(ABS16[mnem], *self.word(ops[0]))
        if mnem in ("PUSH", "POP"):
            need(1)
            key = ops[0].upper()
            if key not in RP_PSW:
                raise AsmError(f"bad register pair {ops[0]}")
            return self.emit((0xC5 if mnem == "PUSH" else 0xC1) | RP_PSW[key] << 4)
        if mnem in ("IN", "OUT"):
            need(1)
            return self.emit(0xDB if mnem == "IN" else 0xD3, self.byte(ops[0]))
        if mnem == "RST":
            need(1)
            v = self.eval(ops[0])
            if not 0 <= v <= 7:
                raise AsmError("RST takes 0-7")
            return self.emit(0xC7 | v << 3)
        # Conditional J/C/R: JNZ, CZ, RNC ...
        if mnem[0] in COND and mnem[1:] in CC:
            cc = CC[mnem[1:]]
            if mnem[0] == "R":
                need(0)
                return self.emit(COND["R"] | cc << 3)
            need(1)
            return self.emit(COND[mnem[0]] | cc << 3, *self.word(ops[0]))
        raise AsmError(f"unknown mnemonic {mnem}")

    def reg8(self, s: str) -> int:
        key = s.strip().upper()
        if key not in REG8:
            raise AsmError(f"bad register {s}")
        return REG8[key]

    def rp(self, s: str) -> int:
        key = s.strip().upper()
        if key not in RP:
            raise AsmError(f"bad register pair {s}")
        return RP[key]

    # ---- driver -----------------------------------------------------
    def run(self, lines: list[str], name: str) -> None:
        for pass_no in (1, 2):
            self.pass_no = pass_no
            self.pc = 0
            self.listing = []
            for i, raw in enumerate(lines, 1):
                try:
                    self.assemble_line(raw, i)
                except AsmError as e:
                    raise AsmError(f"{name}:{i}: {e}\n    {raw.rstrip()}") from None

    def image(self) -> tuple[int, bytes]:
        if not self.mem:
            raise AsmError("nothing assembled")
        lo, hi = min(self.mem), max(self.mem)
        return lo, bytes(self.mem.get(a, 0) for a in range(lo, hi + 1))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("-o", "--output", help=".CO output path (default: source with .CO)")
    ap.add_argument("--bin", help="also write the raw image here")
    ap.add_argument("--lst", help="listing file (default: alongside output, .LST)")
    ap.add_argument("--sym", help="symbol file (default: alongside output, .SYM)")
    ap.add_argument("--entry", help="override entry address expression")
    ap.add_argument("--max-end", help="fail if the image end exceeds this address (e.g. 0F5F0H)")
    args = ap.parse_args()

    with open(args.source, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    asm = Assembler()
    try:
        asm.run(lines, args.source)
        start, img = asm.image()
        entry = asm.entry if asm.entry is not None else start
        if args.entry:
            entry = asm.eval(args.entry) & 0xFFFF
        if args.max_end:
            limit = asm.eval(args.max_end)
            if start + len(img) > limit:
                raise AsmError(f"image ends at {start + len(img):04X}, past limit {limit:04X}")
    except AsmError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    out = args.output or os.path.splitext(args.source)[0] + ".CO"
    base = os.path.splitext(out)[0]
    header = bytes([start & 0xFF, start >> 8, len(img) & 0xFF, len(img) >> 8, entry & 0xFF, entry >> 8])
    with open(out, "wb") as f:
        f.write(header + img)
    if args.bin:
        with open(args.bin, "wb") as f:
            f.write(img)
    with open(args.lst or base + ".LST", "w") as f:
        f.write("\n".join(asm.listing) + "\n")
    with open(args.sym or base + ".SYM", "w") as f:
        for k in sorted(asm.symbols, key=asm.symbols.get):
            f.write(f"{k:<16} EQU {asm.symbols[k]:04X}H   ; {asm.symbols[k]}\n")
    print(f"{out}: start {start:04X}H ({start}), length {len(img)} bytes, "
          f"end {start + len(img) - 1:04X}H, entry {entry:04X}H ({entry})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
