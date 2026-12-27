#!/usr/bin/env bash
# Build the ISS tracker for the Model 100 (iss-tracker submodule, m100/) as an
# FNK app: apps/build/ISSTRK.CO
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
S="$ROOT/iss-tracker/m100/src"
python3 "$S/mkmap.py" > "$S/map.h"
python3 "$S/mkfont.py" > "$S/font.h"
exec "$ROOT/scripts/build-co.sh" ISSTRK "$S/main.c" "$S/lcd.asm" \
    "$ROOT/apps/lib/fujinet-shim.c" "$ROOT/apps/lib/fnk.asm"
