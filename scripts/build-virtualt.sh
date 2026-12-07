#!/usr/bin/env bash
# Build VirtualT on macOS (Apple Silicon) against Homebrew FLTK.
#
# The upstream GNUmakefile's macOS branch keys off /Developer/Tools/Rez (gone
# since Xcode 4) and `fltk-config --libs` can reference a stale libpng Cellar
# path, so we override the link line and add /opt/homebrew/lib.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
command -v fltk-config >/dev/null || { echo "brew install fltk first"; exit 1; }
cd "$ROOT/virtualt"
make -j"$(sysctl -n hw.ncpu)" \
    LIBFILES='-lstdc++ $(FLTKLIB) -L/opt/homebrew/lib -lm -lpthread' \
    LDFLAGS='-L/opt/homebrew/lib' "$@"
ls -la virtualt vt_client
