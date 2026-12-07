#!/usr/bin/env bash
# Stop VirtualT cleanly so it writes virtualt/M100/RAM.bin (the Model 100's
# RAM image, reloaded on the next launch) and the emulated clock.
#
# The socket "terminate" command ends the emulation loop; a plain SIGTERM does
# the same with the patched build. Falls back to SIGKILL after a grace period.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${VT_PORT:-20000}"
if ! pgrep -x virtualt >/dev/null; then
    echo "VirtualT is not running"
    exit 0
fi
python3 "$ROOT/tools/vtctl.py" --port "$PORT" terminate >/dev/null 2>&1 || pkill -TERM -x virtualt
for _ in $(seq 1 50); do
    pgrep -x virtualt >/dev/null || { echo "VirtualT stopped; RAM saved to virtualt/M100/RAM.bin"; exit 0; }
    sleep 0.2
done
echo "VirtualT did not exit; killing it (RAM since the last autosave is lost)"
pkill -KILL -x virtualt
