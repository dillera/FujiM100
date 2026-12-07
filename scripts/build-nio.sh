#!/usr/bin/env bash
# Build fujinet-nio for the POSIX PTY profile (used by the VirtualT bench).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/fujinet-nio"
git submodule update --init --recursive --depth 1
./build.sh -cp "${1:-fujibus-pty-debug}"
