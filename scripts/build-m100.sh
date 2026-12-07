#!/usr/bin/env bash
# Assemble the Model 100 driver (m100/FUJI.ASM) into m100/FUJI.CO.
# The code must stay below F000H where TXBUF starts.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3 "$ROOT/tools/asm85.py" "$ROOT/m100/FUJI.ASM" -o "$ROOT/m100/FUJI.CO" --max-end 0F000H
