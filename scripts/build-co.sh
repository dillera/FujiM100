#!/usr/bin/env bash
# Build a FujiNet .CO app with z88dk, top-aligned below the FNK kernel.
#
#   scripts/build-co.sh NAME src1.c [src2.c ...]   -> apps/build/NAME.CO
#
# Pass 1 links at a scratch address to measure the footprint (code + data +
# bss, from the map file's __tail). No atexit stack: the crt would lower SP by
# 2*CLIB_EXIT_STACK_SIZE and never restore it, so main's ret would go astray. Pass 2 re-links at
#   ORG = (KBASE - footprint) & 0xFF00
# so the app ends at or just below the kernel (docs/co-apps.md). The heap is
# capped at KBASE so malloc can never reach the kernel.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
Z88DK="${Z88DK:-$HOME/code/z88dk}"
export PATH="$Z88DK/bin:$PATH" ZCCCFG="$Z88DK/lib/config"
KBASE=$((0xDF00))   # FNK KBASE (m100/FNK.SYM): its scratch page DF00, code E000
LOWEST=$((0x8000))
NAME="$1"; shift
[ ${#NAME} -le 6 ] || { echo "app name must be 6 chars max (M100 file names)"; exit 1; }
OUT="$ROOT/apps/build"
mkdir -p "$OUT"
SRCS=("$@")
EXTRA=(${ZCC_EXTRA:-})

link() {  # $1 = ORG
    rm -f "$OUT/$NAME".*
    zcc +m100 -subtype=default -O2 -m \
        -pragma-define:CRT_ORG_CODE="$1" \
        -pragma-define:CRT_MAX_HEAP_ADDRESS=$KBASE \
        -pragma-define:CLIB_EXIT_STACK_SIZE=0 \
        -I"$ROOT/apps/include" "${EXTRA[@]+"${EXTRA[@]}"}" \
        "${SRCS[@]}" -o "$OUT/$NAME" -create-app
}
tail_of() { awk '$1=="__tail" {gsub(/\$/,"",$3); print $3}' "$OUT/$NAME.map"; }

link $((0x9000))
FOOT=$(( 0x$(tail_of) - 0x9000 ))
ORG=$(( (KBASE - FOOT) & 0xFF00 ))
[ $ORG -ge $LOWEST ] || { echo "$NAME: footprint $FOOT bytes does not fit below KBASE"; exit 1; }
link $ORG
TAIL=$(( 0x$(tail_of) ))
[ $TAIL -le $KBASE ] || { printf '%s: tail %04X past KBASE\n' "$NAME" $TAIL; exit 1; }
# appmake names the .CO after the output; normalise to NAME.CO
CO=$(ls "$OUT"/*.CO "$OUT"/*.co 2>/dev/null | grep -i "/$NAME\.co$" | head -1 || true)
[ -n "$CO" ] || CO=$(ls -t "$OUT"/*.[cC][oO] | head -1)
[ "$CO" = "$OUT/$NAME.CO" ] || mv "$CO" "$OUT/$NAME.CO"
printf '%s.CO: ORG %04X (%d), footprint %d bytes, tail %04X, free below kernel for files: %d bytes\n' \
    "$NAME" $ORG $ORG $FOOT $TAIL $((ORG - LOWEST))
