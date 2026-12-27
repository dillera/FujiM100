# FujiM100 engineering notes: what was built, and why

This document maps the whole stack that lets a Tandy Model 100 / 102 use a FujiNet
(fujinet-nio) over its RS-232 port, and records the reasons behind each decision. It is
the "why" companion to:

- [README.md](../README.md): bench setup, the driver's CALL table, VirtualT patches
- [co-apps.md](co-apps.md): kernel memory map, jump table, boot chain, per-app build
- [fnk-diagram.html](fnk-diagram.html): the memory map and .CO load path, drawn to scale
- [HANDOFF-weather.md](HANDOFF-weather.md): current state and next steps

```
 Model 100 / 102 (8085, 32 KB RAM, ROM BASIC)                  Mac (bench)           real hardware
 ┌────────────────────────────────────────────┐
 │ apps (.CO, C via z88dk): 5CSTUD ISSTRK      │
 │   WEATHR WXICON NETTST HELLO                │
 │ fujinet-lib shim (apps/lib) + fnk.asm stubs │
 ├────────────────────────────────────────────┤
 │ FNK kernel E000 (asm): launcher, .CO loader,│
 │   network/file services, app-key store      │
 │ FUJI driver EC00 (asm): FujiBus+SLIP, UART  │
 ├────────────────────────────────────────────┤      VirtualT ── PTY ──      ESP32 RS-232
 │ RS-232, 19200 8N1                           │ ──────────────────────▶ fujinet-nio ◀─ (phase 2)
 └────────────────────────────────────────────┘                          (POSIX build)
```

## 1. Goal and the shape of the solution

The Model 100 had no FujiNet client. fujinet-nio is a rewrite of the FujiNet firmware whose
devices speak FujiBus packets, SLIP-framed, over any byte channel, so a serial port is
enough. The work is the Model 100 side: a driver, a resident kernel, a loader, a C
library surface, and ports of existing FujiNet apps.

Two phases: everything first on the Mac (VirtualT emulator wired to a POSIX fujinet-nio
through a PTY), then real hardware (a Model 100 cabled to the RS-232 FujiNet-NIO ESP32
board). Every protocol choice is kept to fujinet-nio's documented protocol so the same
bytes work on the PTY now and on the ESP32 UART later.

## 2. The wire: FujiBus over SLIP on the Model 100's UART

**Decision: a polled driver, interrupts off for the whole exchange** (`m100/FUJI.ASM`).
- The Model 100's IM6402 UART holds one received byte. The ROM's own RS-232 handler
  (RST 6.5) would take bytes for BASIC's COM: buffer. The driver masks RST 6.5 and polls
  RIM bit 5 (RST 6.5 pending = data ready).
- `XFER` keeps interrupts off from the first request byte to the last reply byte. The
  ROM's timer interrupt (RST 7.5) re-enables RST 6.5 (SIM 09H) whenever it runs, so a
  reply byte landing between "send" and "receive" was eaten by the ROM. Sending and
  receiving as one call closes that gap (commit 07bfbab).
- UART setup is copied from the ROM's `INZCOM` (6EA6H) so the hardware is set exactly as
  the ROM would set it: 19200 8N1, the speed both the ROM and the ESP32 board handle.
- Buffers sit at the top of user RAM: TXBUF F000 (256 B), RXBUF F100-F5EF (1264 B). 1264
  bytes holds a 1 KB file chunk plus headers and a 5 Card Stud state reply (~420 B).
- The driver fills in the frame length and checksum; callers fill device, command,
  descriptor and parameters. Errors come back in STAT (60434), the device status in
  RXBUF+6.

**Decision: one transport for BASIC and machine code.** The driver is CALLable from BASIC
(`CALL 60419,0,N`), which let the first apps (CONFIG, `m100/FNCFG.DO`) and the bench tests
be written in BASIC before any C existed.

## 3. Machine language and the toolchain

- **Own assembler (`tools/asm85.py`).** Homebrew has no 8085 assembler, and VirtualT's is
  GUI-only. A small two-pass Intel-syntax assembler writes the `.CO` (6-byte header:
  start, length, entry), a listing and a symbol file. Its output was checked against
  VirtualT's disassembler. The `.SYM` files are the single source of addresses for
  `tools/mkfn.py` and every test (`SYM["FKEYS"]`, `SYM["KBASE"]`...), so moving a
  variable never needs a second edit.
- **ROM routines over reimplementation.** The kernel and apps use the ROM for the screen
  (CHROUT 4B44, CLS 4231, CURPOS 427C), the keyboard, the clock (732A) and the LCD
  (753B select, 74F6 write, font at 7711). Less code, and the behaviour matches the
  machine. One exception: 743C does SIM 09H (unmasks RST 6.5), so it is not called.
- **Model 100 quirks that shaped the code:** HIMEM is at F5F4; `CLEAR` is the only safe way
  to move it (it also moves BASIC's stack); `SAVE` inside a running program ends it; the
  ROM's sound routine reprograms the timer the UART uses (re-run driver INIT after it).

## 4. Loading FujiNet onto the machine

**The problem:** a bare Model 100 has nothing but ROM BASIC. **The decision:** one BASIC
program, `FN`, that is the MENU entry, the launcher's BASIC half, and the kernel installer
(`tools/mkfn.py` generates `m100/FN.DO`).

- **Stage 0 (once):** the ROM can load and run ASCII BASIC from the serial port
  (`RUN "COM:98N1ENN"`). The sender streams `FN.DO` plus 0x1A. On the bench,
  `tools/vtctl.py load`. A raw-push command in fujinet-nio and a cassette WAV are planned
  alternatives (co-apps.md, "Stage 0").
- **The installer:** the kernel and driver bytes are DATA lines, 3 bytes per 4 printable
  characters (6 bits + 48, no quotes or commas), each line with a checksum, POKEd into
  place. FN then `SAVE`s itself (tokenized) and the ASCII copy is killed.
- **Self-healing:** FN's line 20 checks the kernel signature (`'F','K',ABI` at E02D) and the
  driver (JMP at EC00, version byte). A cold start or a clobbered kernel reinstalls itself
  the next time FN runs.
- **Why BASIC does the CLEAR:** loading an app moves HIMEM. Only BASIC's `CLEAR` does that
  safely, and it also moves BASIC's stack below the new HIMEM. So the asm launcher returns
  the chosen app's ORG, and two BASIC lines do `CLEAR 256,ORG : CALL CORUN`.

## 5. The kernel (FNK)

**Decision: apps are overlays streamed from the network, never RAM files.** A `.CO` kept as
a Model 100 file costs its size twice (as a file, then again at its load address). All the
target apps need FujiNet anyway, so the kernel reads the `.CO` straight from TNFS/HTTP/host
into its load address and calls it. One app is resident at a time in the "app window"
below the kernel.

- **Fixed jump table at E000** (LAUNCH, CORUN, COSEL, NOPEN/NREAD/NCLOSE, FREAD, XFER,
  KGET/KPUT, EXIT). Apps link only to these addresses (`apps/lib/fnk.asm`), so the kernel
  can change underneath them. An ABI byte in the signature lets FN and apps check
  compatibility.
- **Code and data kept apart:** code E000-E8FF, persistent data E900-EBFF. A kernel
  reinstall never wipes the saved host or app keys. DATINI initialises the data area only
  when the `'FN'` signature is missing or (since ABI 3) the layout's ABI byte differs.
- **Apps are top-aligned to KBASE** (`scripts/build-co.sh`). A small app leaves more RAM
  for files and BASIC, and COSEL's single check "end <= KBASE" covers code, data and bss.
- **Network services follow fujinet-nio's NetworkDevice exactly:** one session, handle in
  FNHND, the running offset in FOFF; NREAD retries NotReady (bounded) because opens
  complete asynchronously; `N:` / `Nn:` prefixes are stripped so ported code can keep
  fujinet-lib style device specs.
- **The launcher is asm, in the kernel:** host prompt, directory paging through FileDevice
  ListPages with a `*.CO` filter done by the device (the Model 100 never sees other files),
  digits to pick, U)p, H)ost, C)lock.

**ABI 3 (2026-12-27): the key store had to grow.** It had 3 slots of 69 bytes (creator u16,
app, key, len, value[64], fujinet-lib's app-key shape); 5 Card Stud used all three, and the
weather app needs two. The kernel code area had 9 bytes free. The decision was to *move
data, not add code*: FURI and FCWD are rebuilt on every use (COSEL fills FURI, LAUNCH copies
FHOST to FCWD), so they moved to a never-initialised scratch page at DF00. That freed
E900-EBFF for 7 key slots at EA08. KBASE became DF00, so apps lose 256 bytes, and FN's
CLEAR, build-co.sh and COSEL follow the `KBASE` symbol. The only new code is the FABI check
in DATINI (8 bytes), leaving 1 byte. The same release raised NOPEN's URL limit from 200 to
237 characters: the frame is 13 bytes plus the URL against the driver's 250-byte parameter
limit, so this was a constant change. The forecast URL with imperial units is 233.

**Launcher paging fix (same size).** With a 1000-byte budget, fujinet-nio returns pages 0
and 1 of 6 entries in one reply, and its `more` bit then means "more after those", which
is 0. N)ext never reached apps 7-12. FMORE now also counts a second returned page.

**The next code addition needs room:** either move the code (and the jump table, an ABI
break) or shrink something. FN.BA itself is ~6.3 KB, mostly installer DATA; splitting the
installer out would give every app more RAM (5 Card Stud only fits on a nearly empty
machine).

## 6. fujinet-nio: what the Model 100 relies on

- **NetworkDevice (0xFD):** Open (method, flags: follow redirects, URL), Read (handle,
  offset, max), Close, and **TranslateConfigure (0x07)** for JSON. The device parses the
  JSON and a JSON Pointer selects a value. A scalar comes back as text, an object as
  `name\nvalue\n...`, an array one element per line. An 8085 never parses JSON: the weather
  app reads a whole `/current` object or a `/daily/...` array in one query.
- **FileDevice:** ReadFile in 1 KB chunks (the loader), ListPages (the launcher).
- **Clock:** GetTimeFormat sets the Model 100's clock (driver SETCLK); omit tz_len to get
  local time (an explicit 0 gives UTC).
- **Quirks worked around:** HTTP bodies come back whatever the status (a 404 is the error
  page); a translation that is not ready answers NotReady (the shim retries); ListPages'
  directory cache lives 120 s and is refreshed on use, so a newly copied `.CO` can stay
  invisible in the launcher for 2 minutes (listFlags bit2 would refresh it).
- **Upstream fix:** PtyChannel::write dropped the rest of a frame on EAGAIN once macOS's
  ~1 KB PTY queue filled. Fixed and merged upstream (fujinet-nio PR #51); the submodule
  tracks upstream master.

## 7. C apps with z88dk

**Why z88dk:** it has a `+m100` target (8085 code, Model 100 crt), and the apps to port
(5 Card Stud, ISS tracker, weather) are C written against fujinet-lib. z88dk is not in
Homebrew; it is built from source in `~/code/z88dk`.

**Build (`scripts/build-co.sh`):** two passes. Pass 1 links at 9000 to measure the
footprint (code + data + bss, from `__tail`); pass 2 links at `(KBASE - footprint) & FF00`
and checks the tail. Pragmas: heap capped at KBASE (z88dk's default F500 is inside the
kernel), `CLIB_EXIT_STACK_SIZE=0` (the crt lowered SP for an atexit table and never restored
it, so `main`'s `ret` went astray; CORUN also saves and restores SP).

**Decision: a fujinet-lib shim, not a fujinet-lib port.** `apps/include/fujinet-*.h` and
`apps/lib/fujinet-shim.c` provide `network_open/read/close`, `network_json_parse/query` and
`fuji_read/write_appkey` on top of the kernel. Ported code compiles unchanged; the
device spec is accepted and ignored (one session). App keys live in the kernel's RAM store,
not on the device.

**Compiler and library pitfalls found (and how they were handled):**
- sccz80 miscompiles a constant index into a constant cast pointer
  (`((uint8_t *)0xF100)[6]` became `ld hl,0`, or a read of address 0). Read fixed addresses
  through a `volatile` scalar macro (`FNK_RSTAT`) or a pointer variable; check `zcc -a`
  output when a fixed-address read looks wrong.
- z88dk's classic printf links only the converters it detects in the format strings. With
  no width or flags in any format, bit 30 (flags handling) is left out, and even
  `sprintf("%u")` ran past its buffer and copied ROM over the app. WXICON avoids printf
  (`s_cat` / `s_num` in app.c); with printf, set `CLIB_OPT_PRINTF` with bit 30.
- `cur < p + size / 8` (uint8_t) drew only one page of each icon on the bench; plain
  comparisons work. Cause not pinned down; avoid that pattern.
- Console: `\r` prints CR LF; `\n` alone is a bare LF; `getk` gives ENTER as LF (0x0A).
- The crt keeps the stack it is entered with: apps run on BASIC's stack, below their ORG.

**RAM budget is the real constraint.** 8000-DEFF (24,320 bytes) holds RAM files, BASIC and
the app window. With FN.BA installed (~6.3 KB) an app must load at about 9A00 or higher,
so ~17 KB is the practical ceiling. Techniques used: drawing a screen a page at a time into
a 240-byte row instead of a 1920-byte frame; no printf; generating data (icons, fonts,
maps) as compact tables at build time.

## 8. The apps and their decisions

- **5 Card Stud** (`5cardstud` submodule, `m100` branch): the game's 5x5 cell font is drawn
  straight to the LCD controllers; interrupts are always re-enabled after LCD writes (the
  ROM scans the keyboard from its timer interrupt). 17.6 KB: fits only on a nearly empty
  machine.
- **ISS tracker** (`iss-tracker`, `m100`): a 200x64 world map generated from the C64
  port's, a blinking cross and a trail; wheretheiss.at JSON parsed in the app.
- **Weather** (`fujinet-weather`, `m100`; WEATHR.CO and WXICON.CO): ports the C1P
  version's data model (`wx.c`) and app-key format (`keys.c`, shared with the Adam port),
  with JSON parsed on the device. One `app.c`, two screens (`disp_text.c`, `disp_gfx.c`), so
  both versions share one tested core.
  - Text version: one dense 40x8 page, four days (the user's choice of layout).
  - Icon version: two pages (N/P/SPACE/arrows, F/W). Pictures are drawn from shapes by
    `mkicons.py` (sun, moon, cloud, drops, flakes, bolt, fog lines), sampled at pixel
    centres with a fixed line width, at 32 px (now) and 24 px (forecast). Letters are the
    ROM's own 5x7 font, doubled for the temperature. Generated pictures are easy to change
    and the test can regenerate them to check the LCD byte for byte.
  - Requests are split into three open-meteo URLs because of the URL limit, and the
    place's units (imperial for the US) are chosen from the first location found.

## 9. The bench and the tests

- **VirtualT** (fork `dillera/VirtualT2000`, branch `fujim100-macos`): macOS fixes (raw
  serial with `cfmakeraw`, FLTK calls only on the main thread, shifted punctuation, SIGPIPE
  ignored, RAM persistence with autosave), and `lcd_dump` for pixel checks. Its socket
  drives everything: `load`, `key`, `read_mem` / `write_mem`, `reset`, `set_break` (also
  `ram write` watchpoints), `regs`, `status`.
- **VirtualT quirks:** RIM bit 3 is inverted (never decide interrupt state from RIM; always
  EI after a DI section); keys are applied only in the RST 7.5 handler, so an app that
  leaves interrupts off hangs a socket `key`; a crashing app can corrupt system RAM, which
  the autosave keeps, after which every boot hangs the socket (recover with a fresh
  `RAM.bin`).
- **Tests are end to end on the bench** (`tools/*_test.py`, `tools/m100bench.py`): they load
  the driver and kernel, run apps through COSEL/CORUN exactly as FN does, and check the
  screen. Text apps are read from the ROM's text mirror (FE00); graphics apps from
  `lcd_dump` pixels compared against what the app should draw (5cs: its cell buffer;
  WXICON: the ROM font and `mkicons.py`'s pictures). Weather tests run the C1P rig's
  `fakeom.py`, so results are exact. Tests save and restore the user's app keys.
- The bench is shared with whoever uses the VirtualT window: a test's `reset` interrupts
  that session.

## 10. Open items

- Phase 2: real hardware (Model 100 + RS-232 FujiNet-NIO ESP32).
- Room for kernel code; a smaller FN (installer split out).
- Launcher: refresh the directory listing (new files hidden for up to 2 minutes).
- Stage 0 alternatives: fujinet-nio raw push, cassette WAV.
