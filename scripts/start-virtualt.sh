#!/usr/bin/env bash
# Start VirtualT (Model 100) with the remote-control socket on port 20000 and
# its RS-232 port wired to the fujinet-nio PTY.
#
# VirtualT reads ~/Library/Preferences/virtualt./virtualt.prefs. We seed the
# three keys we need if the file does not exist yet:
#   Path     - working dir (ROMs/ lives here); without it macOS pops a chooser
#   ComMode  - 3 = "Other host port"
#   ComOther - device path (our PTY symlink)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${VT_PORT:-20000}"
PREFS="$HOME/Library/Preferences/virtualt./virtualt.prefs"
[ -x "$ROOT/virtualt/virtualt" ] || { echo "build first: scripts/build-virtualt.sh"; exit 1; }
if [ ! -f "$PREFS" ]; then
    mkdir -p "$(dirname "$PREFS")"
    cat > "$PREFS" <<EOF
; FLTK preferences file format 1.0
; vendor: virtualt.
; application: virtualt

Path:$ROOT/virtualt/
ComMode:3
ComCmd:
ComPort:
ComOther:$ROOT/run/fujinet-m100.pty
ComIgnoreFlow:1
EOF
fi
[ -L "$ROOT/run/fujinet-m100.pty" ] || echo "warning: $ROOT/run/fujinet-m100.pty missing - start fujinet-nio first"
cd "$ROOT/virtualt"
# Keep stdin open: VirtualT 1.8 has a stdin console (patched here to stop on EOF,
# but a live pipe is still the tidiest).
tail -f /dev/null | exec ./virtualt -p "$PORT" "$@"
