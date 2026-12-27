#!/usr/bin/env bash
# Assemble the Model 100 side: the FUJI driver (EC00H), the FNK kernel (E000H),
# then generate FN.DO (MENU stub + kernel installer) from their images/symbols.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 "$ROOT/tools/asm85.py" "$ROOT/m100/FUJI.ASM" -o "$ROOT/m100/FUJI.CO" --max-end 0F000H
python3 "$ROOT/tools/asm85.py" "$ROOT/m100/FNK.ASM" -o "$ROOT/m100/FNK.CO" --max-end 0E900H
python3 "$ROOT/tools/mkfn.py"
