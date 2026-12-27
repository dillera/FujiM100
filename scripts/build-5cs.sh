#!/usr/bin/env bash
# Build 5 Card Stud for the Model 100 (5cardstud submodule, src/m100) as an
# FNK app: apps/build/5CSTUD.CO. Extra zcc flags go in ZCC_EXTRA, e.g.
#   ZCC_EXTRA='-DDEFAULT_SERVER_ENDPOINT="http://127.0.0.1:8080/"' scripts/build-5cs.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
S="$ROOT/5cardstud/src"
python3 "$S/m100/mkfont.py" > "$S/m100/font.h"
export ZCC_EXTRA="-DBUILD_M100 ${ZCC_EXTRA:-}"
exec "$ROOT/scripts/build-co.sh" 5CSTUD \
    "$S"/*.c "$S"/m100/*.c "$S/m100/m100.asm" \
    "$ROOT/apps/lib/fujinet-shim.c" "$ROOT/apps/lib/fnk.asm"
