#!/usr/bin/env bash
# Build Weather for the Model 100 (fujinet-weather submodule, m100/) as FNK
# apps: apps/build/WEATHR.CO (one text page, four days) and WXICON.CO
# (pictures, two pages, six days). WX_FAKE=1 builds both against
# fujinet-weather/osic1p/rig/fakeom.py on 127.0.0.1:8099 (tools/wx_test.py).
#   scripts/build-wx.sh [text|icon]      (default: both)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
S="$ROOT/fujinet-weather/m100/src"
FAKE=""
[ -n "${WX_FAKE:-}" ] && FAKE="-DWX_FAKE"
COMMON=("$S/app.c" "$S/wx.c" "$S/net.c" "$S/keys.c" "$S/scr.asm"
        "$ROOT/apps/lib/fujinet-shim.c" "$ROOT/apps/lib/fnk.asm")
WHICH="${1:-both}"
if [ "$WHICH" != icon ]; then
    ZCC_EXTRA="$FAKE" "$ROOT/scripts/build-co.sh" WEATHR "$S/disp_text.c" "${COMMON[@]}"
fi
if [ "$WHICH" != text ]; then
    python3 "$S/mkicons.py"
    ZCC_EXTRA="$FAKE -DDAYS=6" "$ROOT/scripts/build-co.sh" WXICON "$S/disp_gfx.c" "$S/icons.c" "${COMMON[@]}"
fi
