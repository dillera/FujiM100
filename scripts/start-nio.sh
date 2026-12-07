#!/usr/bin/env bash
# Start fujinet-nio (PTY profile). State lives in run/nio-pty/fujinet-data/.
# The PTY is symlinked at run/fujinet-m100.pty (channel.pty_path in fujinet.yaml).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/fujinet-nio/build/fujibus-pty-debug/fujinet-nio"
[ -x "$BIN" ] || { echo "build first: scripts/build-nio.sh"; exit 1; }
mkdir -p "$ROOT/run/nio-pty/fujinet-data"
YAML="$ROOT/run/nio-pty/fujinet-data/fujinet.yaml"
if [ ! -f "$YAML" ]; then
    # First run writes defaults; seed just the key we need so the PTY path is stable.
    printf 'channel:\n  pty_path: "%s/run/fujinet-m100.pty"\n' "$ROOT" > "$YAML"
fi
cd "$ROOT/run/nio-pty"
exec "$BIN" 2>&1 | tee nio.log
