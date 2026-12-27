# FujiNet .CO apps on the Model 100 — memory map and boot design

Status (2026-12-27): steps 1-3 built and tested on the emulator: kernel `m100/FNK.ASM`
(loader, launcher, network calls, app keys; ABI 2), `FN` (`tools/mkfn.py` -> `m100/FN.DO`),
app build `scripts/build-co.sh`, C interface `apps/include/fnk.h` + fujinet-lib shim,
tests `tools/fnk_test.py`, `tools/launch_test.py` and `tools/net_test.py`. The 5cardstud
platform layer is next.
First target: `fujinet-5cardstud`, then other small FujiNet games.

Decisions (2026-12-27):

1. **32 KB machines only.**
2. **The launcher is assembly inside the kernel.** It is FN's core app, not a BASIC program.
3. **Stage-0 bootstrap push from fujinet-nio is both** a diagnostics-console command on the
   device and a `./scripts/fujinet` subcommand. fujinet-nio has no web UI today. If one
   is added, it calls the same code.
4. **App keys live in RAM on the Model 100**, in a key store inside the kernel's
   data area, not in fujinet-nio.

Diagram: [fnk-diagram.html](fnk-diagram.html) shows the memory map to scale and how the
launcher loads a `.CO` from TNFS (open it in a browser).

## The idea in one paragraph

A `.CO` in the Model 100's RAM file system costs its size **twice**: once as a file in
the file area, and again at its load address, where the ROM copies it when you run it.
Every game on the list is a network game, so it can only run with FujiNet present.
That means it never has to be a RAM file. The kernel's loader reads the `.CO` from
TNFS and writes it **directly to its load address**, then jumps to it. The games are
**overlays**: one runs at a time in a shared *app window*. Only the FujiNet kernel
(driver, network and file services, loader, launcher, key store) stays resident at a
fixed address, and every app calls it through a fixed jump table.

## Memory map (32 KB Model 100 / 102)

```
FFFF ┌──────────────────────────────┐
     │ ROM work area, LCD mirror    │  F5F0-FFFF  system RAM, never touch
F5F0 ├──────────────────────────────┤  ◀── MAXRAM (62960)
     │ RXBUF  decoded reply, 1264 B │  F100-F5EF  (existing)
F100 ├──────────────────────────────┤
     │ TXBUF  request, 256 B        │  F000-F0FF  (existing)
F000 ├──────────────────────────────┤
     │ FUJI driver  ABI v2          │  EC00-EFFF  (existing: INIT/XFER/SEND/RECV/CLOSE/SETCLK)
EC00 ├──────────────────────────────┤
     │ FNK data (768 B)             │  E900-EBFF  vars, TNFS host, launcher table, 7 app keys
E900 ├──────────────────────────────┤
     │ FNK code (2.25 KB)           │  E000-E8FF  jump table at E000, launcher UI,
     │                              │             network/file services, .CO loader
E000 ├──────────────────────────────┤
     │ FNK scratch (256 B)          │  DF00-DFFF  FURI, FCWD (never initialised)
DF00 ├──────────────────────────────┤  ◀── KBASE (57088) = lowest kernel byte
     │ APP WINDOW (one app at once) │  app ORG = (KBASE - footprint) & FF00
     │ code + data + bss of the app │  (top-aligned: small apps leave more RAM free)
ORG  ├──────────────────────────────┤  ◀── HIMEM while an app runs (CLEAR 256,ORG)
     │ BASIC stack, strings, vars   │
     │ free                         │
     │ RAM files (.DO .BA, FN.BA)   │  grow up from 8000
8000 └──────────────────────────────┘
0000-7FFF  ROM
```

Kernel: DF00-F5EF = 5,872 bytes. That leaves 8000-DEFF = **24,320 bytes** for RAM
files, BASIC and the app window together.

### Why these addresses

- **EC00 stays where it is.** `FNCFG.DO` and the tests already `CALL 60416…`. The new
  code goes *below* the driver, so driver ABI v2 doesn't change.
- **Code in E000-E8FF** (2,303 bytes used, E000-E8FE: **1 byte left**): jump table,
  signature `'F','K',ABI` at E02D (57389), launcher, services. The next code addition
  has to move the code (and the jump table) or shrink something.
- **Scratch page DF00-DFFF** (ABI 3): `FURI` and `FCWD`, which are rebuilt on every use
  (LAUNCH copies FHOST to FCWD, COSEL fills FURI), so they need no initialisation. Moving
  them out of E900 made room for 7 app-key slots. KBASE = DF00 is the app ceiling;
  FN's CLEAR, build-co.sh and the COSEL check follow it (`KBASE` in `m100/FNK.SYM`).
- **Data at E900-EBFF**, separate from code, so a reinstall never wipes it. The
  launcher initialises it when the `'FN'` signature is missing or `FABI` is not the
  kernel's ABI (a layout change wipes the host and the keys once). The
  authoritative addresses are in `m100/FNK.SYM`:

  | Addr | Size | What |
  |------|------|------|
  | E900 | 2 | signature `'F','N'` |
  | E902 | 1 | `FABI` |
  | E903 | 2 | `FORG` (59651): the launcher's pick, 0 = quit |
  | E905 | 2 | network handle |
  | E907 | 4 | `FOFF`: file/network offset (u32) |
  | E90B | 6 | `.CO` header of the selected app (start, length, entry) |
  | E912 | 1 | `FERR` (59666): last status |
  | E911 | 1 | `FEOF` (59665): last FREAD/NREAD hit the end |
  | E913 | 9 | CORUN state, launcher page/count/more, saved SP |
  | E91C | 1 | `FNOPN`: 1 while a network session is open |
  | E91D | 2 | `FTRY`: NREAD NotReady retries left |
  | E920 | 64 | `FHOST`: launcher base URI, e.g. `tnfs://host/m100/` |
  | E960 | 168 | launcher entries (6 x 28) |
  | EA08 | 483 | app-key store: 7 slots x (creator u16, app, key, len, value[64]) |
  | DF00 | 128 | `FURI`: selected app's URI (also input scratch), scratch page |
  | DF80 | 128 | `FCWD`: launcher's current directory, scratch page |

- **Apps are top-aligned to KBASE.** Each app is linked with
  `ORG = (KBASE - footprint) & 0xFF00`, KBASE = DF00. Their ORGs differ, but every app ends at or
  just below the kernel. z88dk's `.CO` length includes bss (it runs to `__tail`), so
  COSEL's end <= KBASE check covers the whole app.
- **RXBUF stays 1264 B.** A 5cardstud state reply is ~420 B, and the loader reads TNFS
  in 1 KB chunks plus header. Both fit. (On the PTY bench this needed a fujinet-nio
  fix: `PtyChannel::write` dropped the rest of a frame on `EAGAIN` once macOS's ~1 KB
  PTY queue was full.)

### Rough budget for 5cardstud

The shared C is ~1,800 lines. sccz80's 8085 output is bulky (no IX/IY, no relative
jumps), so expect **10–14 KB** including the M100 screen/input layer. Measure it on
the first build. At 14 KB the ORG is ≈ A800, which leaves 8000-A7FF (10 KB) for RAM
files, BASIC and its stack.

## FNK jump table (E000, 57344)

Fixed once published; new calls take the next slot. Apps check the ABI byte at
E02F (57391) before calling anything newer. Status codes come back in A and `FERR`:
0 ok, 1-8 driver STAT, 80H+n device status n, 20H short `.CO` header, 21H `.CO` does
not fit below the kernel, 22H HIMEM above the app's start, 23H file ended early,
24H nothing selected, 25H URI too long (NOPEN: over 237), 26H open not accepted,
27H no network session open, 28H read reply out of step (offset echo or length),
29H app-key store full, 2AH app-key value over 64 bytes, FFH not implemented.

| Addr | Name | In | Out | Status |
|------|------|----|-----|--------|
| E000 | `LAUNCH` | — | `FORG` = chosen app's ORG, 0 = quit (port closed) | built |
| E003 | `CORUN`  | the app `COSEL` chose | streams it in 1 KB chunks, CALLs its entry, restores SP, closes the port, returns | built |
| E006 | `COSEL`  | HL→URI (NUL-term) | reads and checks the `.CO` header, `FORG` = start | built |
| E009 | `NOPEN`  | HL→URL (`N:`/`Nn:` prefix skipped), A=method (1 GET … 5 HEAD) | A=status; closes an open session first | built |
| E00C | `NREAD`  | HL→buf, DE=max (capped at 1024; offset kept in `FOFF`) | HL=count, `FEOF`, A=status; retries NotReady up to 2000 times | built |
| E00F | `NCLOSE` | — | A=status (no-op without a session) | built |
| E012 | `FREAD`  | HL→URI, DE→buf, BC=max (≤1024), offset in `FOFF` | HL=count, `FEOF`, `FOFF` advanced | built |
| E015 | `XFER`   | as EC03 | as EC03 | built (passthrough) |
| E018 | `KGET`   | HL→{creator u16,app,key}, DE→buf (64) | A=len, FFH = none | built |
| E01B | `KPUT`   | HL→{creator,app,key}, DE→value, A=len (0 deletes) | A=status | built |
| E01E | `EXIT`   | — | closes the session and the port, ROM MENU | built |

CORUN and EXIT close a session the app left open.
| E021-E02A | reserved × 4 | | | |

C side: `apps/include/fnk.h` declares `fnk_nopen/nread/nclose/kget/kput/exit` (asm
stubs in `apps/lib/fnk.asm`, sccz80 smallc convention) and the status bytes
`FNK_FERR`/`FNK_FEOF`/`FNK_ABI`. The **fujinet-lib shim** (`apps/lib/fujinet-shim.c` with
`apps/include/fujinet-{platform,network,fuji,err}.h`) provides `network_init/open/read/close`,
`fn_network_error`, `fuji_set_appkey_details` and `fuji_read_appkey/fuji_write_appkey`,
which is everything 5cardstud's shared `network.c` and `appkey.c` call. `network_read`
blocks until `len` bytes or end of data, like fujinet-lib's. The shim is single-session:
the devicespec of read/close is ignored. Not yet: `network_write`, `network_status`,
POST/PUT bodies, HTTP status (Info).

## Boot chain

```
 Stage 0  (once)        RUN "COM:98N1ENN" (or the cassette, below) delivers FN
 Stage 1  FN  (MENU)    SCREEN 0,0 : CLEAR 256,57088 ; kernel missing/old -> reinstall
 Stage 2  launcher      CALL 57344: host/directory screens, pick a .CO -> FORG
 Stage 3  FN            CLEAR 256,FORG : CALL 57347 (CORUN streams it in and runs it)
 Stage 4  app           runs; when main() returns, CORUN returns to FN -> launcher again
```

### FN — one program, three jobs (`tools/mkfn.py` -> `m100/FN.DO`)

FN is the MENU entry, the launcher's BASIC half, and the kernel installer:

- lines 10-95: the stub. Only BASIC's `CLEAR` moves HIMEM safely; it also moves
  BASIC's stack and string space below the new HIMEM. Loading an app while BASIC's
  stack sat under E000 would overwrite the stack the loader runs on. So the asm
  launcher does the UI and returns the chosen ORG, and two BASIC lines do the `CLEAR`
  and the `CALL`. The app runs on BASIC's stack, now safely below its ORG.
- line 20 checks the kernel signature at E02D (`'F','K',ABI`) and the driver at EC00.
  If either is missing or older than FN's DATA, it reinstalls the kernel. A cold
  start or a clobbered kernel therefore heals itself on the next run of FN.
- lines 1000+ and the DATA: the code of FNK.CO and FUJI.CO, 6 bits per character
  (about 1.33x the binary). The data area is never part of it, so the host and app
  keys survive a reinstall. The install takes a few minutes in BASIC.
- **`SAVE` inside a running program ends it** (tested on the emulator), so the
  installer prints "Kernel installed. Select FN in the MENU." and then does
  `SAVE "FN"` as its last statement. After that, FN is a MENU entry.
- if `CLEAR 256,FORG` fails (RAM files in the way), line 90 says so and goes back to
  the launcher.

### The launcher (asm, in FNK)

- First run asks for the host: `fujinet.diller.org` becomes
  `tnfs://fujinet.diller.org/m100/`; anything with a `:` is taken as the base URI
  (`host:/m100/` on the bench). It is kept in the data area; `H` changes it.
- FILE `LIST_PAGES` with the filter `*.CO`, sorted, directories first, 6 per page:
  digits run an app or open a directory, `N`/`P` page, `U` up (never above the base),
  `C` sets the clock (driver SETCLK), `Q`/ESC quits to MENU.
- On a pick, COSEL validates the header (start >= 8000H, start+len <= KBASE, entry
  inside the image) before anything is written; CORUN checks start >= HIMEM.

### Stage 0 — getting FN onto a bare machine

**Serial (primary).** The ROM loads and runs ASCII BASIC from RS-232:
`RUN "COM:98N1ENN"`, then the sender streams `FN.DO` followed by `0x1A`. Senders:
- emulator bench: `tools/vtctl.py "load …/FN.DO"`, then `LOAD "FN.DO"` + `RUN`
  (what `tools/launch_test.py` does);
- fujinet-nio raw bootstrap push (to build): `m100 boot [path]` on the diagnostics
  console and `./scripts/fujinet m100-boot [path]`, one core routine that pauses
  SLIP on the channel, writes the file raw plus `0x1A`, then resumes FujiBus;
- meanwhile, any PC terminal program.

**Cassette (alternative, idea 2026-12-27).** The Model 100 can also `CLOAD` from its
cassette port, so a WAV played from a phone or laptop into the cassette cable can
deliver FN with nothing on the serial side. Plan: `tools/mkcas.py` writes FN in the
Model 100 cassette format as audio. Cassette BASIC is normally tokenized, so it needs a
tokenizer (e.g. hackerb9/tokenize); loading the ASCII form from `CAS:` may also work.
The exact cassette bit encoding and whether VirtualT emulates the cassette port still
have to be checked, so this probably has to be proven on real hardware.

## TNFS layout

```
tnfs://<host>/m100/
    FN.LST          optional: FILE|Name|description per line, for the launcher
    5CSTUD.CO       6+2 file names (the ROM's limit, keep it even though TNFS doesn't care)
    BATSHP.CO
    FUJTZE.CO
    FNBOOT.DO       stage-0 payload; the bootstrap push can read it from here
```

## Build (per app)

`scripts/build-co.sh NAME src.c ...` -> `apps/build/NAME.CO`. It needs z88dk built
from source (not in Homebrew; `~/code/z88dk`, `./build.sh -p m100` with
`C_INCLUDE_PATH`/`LIBRARY_PATH` pointing at Homebrew for gmp).

1. Pass 1 links at 9000H and reads `__tail` from the map: footprint = code + data + bss.
2. Pass 2 links at `ORG = (0xDF00 - footprint) & 0xFF00` and checks `__tail <= DF00`.
3. Pragmas: `CRT_MAX_HEAP_ADDRESS=0xDF00` (z88dk's default heap limit F500 is inside
   the kernel) and `CLIB_EXIT_STACK_SIZE=0`. z88dk's crt lowers SP for the atexit
   table and never restores it, so `main`'s final `ret` jumped to garbage. CORUN also
   saves and restores SP around the app as a second guard.
4. z88dk's `+m100` crt keeps the stack it's entered with (`TAR__register_sp = -1`),
   returns with `ret` when `main` ends, and the code uses 8085 undocumented opcodes
   (LDSI, LHLX, SHLX...), which VirtualT runs. Confirm on the real 80C85.
5. Copy `NAME.CO` to the server's `m100/` directory (tests copy to `host:/m100/`).
6. Console output: `\n` is a bare line feed on the M100 LCD (no carriage return), so
   text after it continues in the same column. `\r` is the newline: z88dk's
   `fputc_cons` prints CR LF for it, so `\r\n` leaves a blank line.
7. Network apps add `apps/lib/fujinet-shim.c apps/lib/fnk.asm` to the sources, e.g.
   `scripts/build-co.sh NETTST apps/nettest/nettest.c apps/lib/fujinet-shim.c apps/lib/fnk.asm`.

## 5cardstud port surface

Only the platform layer is new. The rest is shared C:

| Piece | M100 |
|-------|------|
| `network.c` | MSX version as is, over the fujinet-lib shim |
| `appkey.c` | `KGET/KPUT` via the shim (player name) |
| `graphics.c` | 40×8 text LCD (240×64). Cards as 2-char glyphs from the ROM's graphic chars (80H–FFH). 8 seats won't all fit, so show your hand + pot + active player, with a scrolling seat list |
| `input.c` | ROM keyboard (arrow keys, F-keys for moves) |
| `sound.c` | ROM `BEEP`/`SOUND` |
| `util.c` | timers from the ROM's tick or the clock |

## Build order

1. ~~FNK loader + z88dk HELLO.CO from `host:/m100/`~~: done, `tools/fnk_test.py`.
2. ~~Launcher, FN stub/installer~~: done, `tools/launch_test.py` (install from a wiped
   kernel, browse, run HELLO, return, quit).
3. ~~`NOPEN/NREAD/NCLOSE`, `KGET/KPUT`, `fnk.h` + fujinet-lib shim~~: done,
   `tools/net_test.py` (NETTST.CO: 3000-byte HTTP GET in 300-byte reads, a missing file,
   app key absent / written / read back / deleted, no session left open).
4. **In progress:** 5cardstud M100 platform layer, `5cardstud/` submodule (fork
   dillera/fujinet-5cardstud, branch `m100`, code in `src/m100`), built by
   `scripts/build-5cs.sh` -> `apps/build/5CSTUD.CO` (~17 KB, ORG 9D00), test
   `tools/5cs_test.py`. The screen is 48x12 cells of 5x5 pixels drawn on the LCD
   through the ROM's controller routines (753BH select, 74F6H write), reusing the OSI
   C1P 48x12 seat tables. Works on the emulator: live table list from
   5card.carr-designs.com, joins an AI table, plays; the LCD matches the cell buffer
   pixel for pixel (VirtualT `lcd_dump`, added to the fork). **Open:** VirtualT stops
   answering its socket (and stops emulating, ~3% CPU) soon after the game starts
   drawing and using the network together; it did not happen while the LCD writes
   were not reaching the emulator. Needs a stack sample of the hung process.
   RAM: with FN.BA (~6 KB, mostly installer DATA) about 18 KB is free, the app needs
   17.2 KB; dropping the DATA after install would help.
5. fujinet-nio raw bootstrap push (console + CLI), cassette WAV, then real hardware.

### Step 3 notes (NetworkDevice 0xFD, fujinet-nio docs/network_device_protocol.md)

Learned while testing: fujinet-nio returns the HTTP body whatever the status, so a 404
reads as the server's error page (460 bytes from `python3 -m http.server`), not as an
error. Telling them apart needs the Info command (0x03, HTTP status), not in FNK yet.
`tools/net_test.py` serves its own files on 127.0.0.1:8099.

Requests go in TXBUF the same way as FILE ones (dev, cmd, descr 0 at +5, params
from +6; XFER via EC03). Reply payload starts at RXBUF+7; device status at RXBUF+6.

| Cmd | Request params | Reply payload |
|-----|----------------|---------------|
| Open 01 | `ver 1, method (GET=1 POST=2 PUT=3 DELETE=4 HEAD=5), flags (bit1 follow redirects), u16 urlLen, url, u16 headerCount=0, u32 bodyLenHint=0, u16 respHeaderCount=0` | `ver, flags (bit0 accepted), u16 0, u16 handle, u8 proto_flags` |
| Read 02 | `ver, u16 handle, u32 offset, u16 maxBytes` | `ver, flags (bit0 eof, bit3 available valid), u16 available, u16 handle, u32 offsetEcho, u16 dataLen, data` (data at RXBUF+19) |
| Close 04 | `ver, u16 handle` | `ver, 0, u16 0` |

- Status `NotReady` = 4 (StatusCode: Ok 0, DeviceNotFound 1, InvalidRequest 2,
  DeviceBusy 3, NotReady 4, IOError 5, Timeout 6, InternalError 7, Unsupported 8).
  Open may complete asynchronously: NREAD retries on NotReady (bounded) and reads
  until eof or dataLen 0. Check offsetEcho == offset.
- Keep the handle in `FNHND` (E905) and the running offset in `FOFF` (E907); NOPEN
  zeroes FOFF. Strip a leading `N:` from URLs (5cardstud builds `N:http://...`).
- Launcher paging: ListPages with a 1000-byte budget may return two pages; FMORE is
  set when a second page came along or `more` is set (fixed 2026-12-27: N)ext never
  reached apps 7-12 before).
- KGET/KPUT: 7 slots at FKEYS (EA08), 69 bytes each: creator u16, app, key, len,
  value[64]; len 0 = free slot.
- Bench: an HTTP server the daemon can reach (e.g. `python3 -m http.server` on the
  Mac). The daemon must run fujinet-nio's `fix/pty-write-eagain` branch (replies over
  ~1 KB); the submodule is checked out on it, while the superproject pins upstream.
