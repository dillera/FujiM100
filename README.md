# FujiM100 — Tandy Model 100/102 ↔ FujiNet-NIO over RS-232

Goal: connect a Tandy Model 100/102 to [FujiNet-NIO](https://github.com/fujinet-nio/fujinet-nio)
through its RS-232 port. Phase 1 is entirely virtual on a Mac — the
[VirtualT](https://sourceforge.net/projects/virtualt/) emulator's serial port is wired
to a POSIX build of `fujinet-nio`. Phase 2 moves the same client code to a real
Model 100 cabled to the RS-232 FujiNet-NIO ESP32 board.

How it all fits together, and why each piece is the way it is (driver, kernel, loading,
z88dk builds, fujinet-nio, the bench): [docs/ENGINEERING.md](docs/ENGINEERING.md).

## Status

**Assembly driver works (2026-12-06).** `m100/FUJI.CO` is an 8085 driver (670 bytes)
that talks SLIP-framed FujiBus directly to the UART, bypassing the ROM's 64-byte
RS-232 buffer. Verified on the emulator against the real daemon:

- `tools/co_test.py` — CLOCK_GET round trip, then **sets the Model 100 clock from
  FujiNet** (TIME$/DATE$/DAY$ end up at the daemon's local time, weekday included).
- `tools/big_test.py` — FileDevice directory listing, 407-byte reply received intact
  (16-bit length, checksum verified, every entry present).

- `tools/tnfs_test.py` — browses a live TNFS server (`fujinet.diller.org` by default) through the CONFIG app: host-only entry, descend, Up, remembered host.
- `tools/cfg_test.py` — drives the **CONFIG app** (`m100/FNCFG.DO`) screen by screen:
  info, clock set, browse `host:/`, download a file into a Model 100 RAM file,
  read it back from BASIC.

The earlier BASIC-only proof (`m100/FUJICLK.DO`, `tools/smoke_test.py`) still works.

## Layout

```
fujinet-nio/   git clone of fujinet-nio (POSIX build, fujibus-pty-debug profile)
virtualt/      git clone of VirtualT master, with local macOS patches (see patches/)
patches/       virtualt-macos-serial-threading.patch — the VirtualT fixes, as a diff
m100/          FUJI.ASM / FUJI.CO (the driver), FNCFG.DO (CONFIG app), FTEST.DO, FUJICLK.DO (tests)
tools/         asm85.py (8085 assembler), vtctl.py (VirtualT socket), co_test.py, big_test.py, cfg_test.py, smoke_test.py
scripts/       build-nio.sh, build-virtualt.sh, build-m100.sh, start-nio.sh, start-virtualt.sh
run/           runtime state: nio-pty/fujinet-data/fujinet.yaml (+ host:/ root), logs, PTY symlink
```

## Wire path

```
Model 100 (FUJI.CO) ──8085 UART emu──▶ VirtualT ──"Other host port"──▶ run/fujinet-m100.pty
                                                                              │ (symlink to /dev/ttysN)
                                                           PtyChannel ◀───────┘
                                                                │
                                           SLIP framer ─▶ FujiBusTransport ─▶ devices
                                           (fujinet-nio, profile "POSIX + FujiBus over PTY")
```

No bridge process is needed: fujinet-nio's PTY profile creates the pseudo-terminal
and symlinks it to a stable path (`channel.pty_path`), and VirtualT opens that path
directly as its host serial device. Baud rate is irrelevant on a PTY.

## Quick start

```bash
brew install fltk ninja cmake
scripts/build-nio.sh            # ./build.sh -cp fujibus-pty-debug (+ submodules)
scripts/build-virtualt.sh       # make with macOS-friendly link flags
scripts/build-m100.sh           # m100/FUJI.ASM -> m100/FUJI.CO (+ .LST, .SYM)

scripts/start-nio.sh            # terminal 1 — prints the PTY it created
scripts/start-virtualt.sh       # terminal 2 — opens the emulator window, socket on :20000
scripts/stop-virtualt.sh        # clean stop: writes virtualt/M100/RAM.bin (files, clock survive)

python3 tools/co_test.py        # driver: clock round trip + set the M100 clock
python3 tools/big_test.py       # driver: 400+ byte directory listing
python3 tools/cfg_test.py       # CONFIG app: every screen, incl. a file download
```

`tools/vtctl.py` sends raw commands to VirtualT's socket interface
(`status`, `load FILE`, `key "text" enter`, `read_mem ADDR N`, `dis ADDR N`, ...):

```bash
python3 tools/vtctl.py "radix 16" "dis EC00 20"          # disassemble the loaded driver
python3 tools/vtctl.py "radix 16" "read_mem FE00 320"    # the LCD text lives at FE00H
```

Talk to the daemon from the Mac side (same PTY):

```bash
cd fujinet-nio && ./scripts/fujinet -p ../run/fujinet-m100.pty fuji info
cd fujinet-nio && ./scripts/fujinet -p ../run/fujinet-m100.pty list host:/
```

## The Model 100 driver (m100/FUJI.ASM)

A polled transport: 19200 8N1, RST 6.5 masked so the ROM's RS-232 interrupt
handler never steals bytes, interrupts disabled while a frame is being received
(the IM6402 holds only one byte). UART setup mirrors the ROM's own `INZCOM`
(6EA6H): 8155 timer `0x4008` (153600/8 = 19200), command `0xC3`, port BA bits
3/6/7 cleared (RS-232 selected, DTR/RTS asserted), mode `0x1C` to port D8.
Receive polls `RIM` bit 5 (RST 6.5 pending = data ready) with a timeout.

```
CLEAR 256,60416
LOADM "FUJI"
CALL 60416                      ' INIT
```

| CALL | Name | Args (`CALL addr,A,HL`) | Does |
|------|------|-------------------------|------|
| 60416 | INIT | — | open port, mask ROM RS-232 ISR, clear STAT |
| 60419 | XFER | HL = N param bytes | fill length+checksum, send TXBUF as a SLIP frame, receive reply into RXBUF |
| 60422 | SEND | HL = N | send only |
| 60425 | RECV | — | receive one frame only |
| 60428 | CLOSE | — | drop DTR/RTS, unmask RST 6.5 |
| 60431 | SETCLK | — | CLOCK GetTimeFormat(simple) → ROM clock image (F923H) → chip via ROM 732AH |

Memory map and result variables:

```
EC00-EFFF  code                       F000 (61440) TXBUF: dev,cmd,lenL,lenH,cksum,descr,params...
F100-F5EF  RXBUF (61696, 1264 bytes)  decoded reply: dev,cmd,len(2),cksum,descr,status,payload...
60434 STAT   0 ok, 1 rx timeout, 2 bad checksum, 3 rx overflow, 4 >250 params,
             5 device status≠0 (SETCLK), 6 tx timeout, 7 short reply, 8 length mismatch
60435 RXLEN  (2 bytes)      60437 TMO  receive timeout in 0.1 s (default 30)      60438 VERS      60439 XFLAG
```

Sending a request from BASIC: POKE device at 61440, command at 61441, descr at
61445, params from 61446, then `CALL 60419,0,N`. The device status byte of the
reply is `PEEK(61696+6)`; payload starts at `61696+7`. Use XFER rather than
SEND+RECV from BASIC — the ROM resets the interrupt mask to its default (SIM 09H)
in places, and a reply arriving between two BASIC statements could be eaten by
the ROM's ISR. XFER has no such gap.

### Toolchain

Homebrew has no 8085 assembler and VirtualT's is GUI-only, so `tools/asm85.py` is a
small two-pass Intel-syntax assembler that writes `.CO` (6-byte header: start,
length, entry), a listing and a symbol file. Its output was checked instruction
by instruction against VirtualT's disassembler (`dis` over the socket).

## The CONFIG app (m100/FNCFG.DO)

A BASIC program in the spirit of FujiNet's CONFIG, built on the driver's `XFER`.
On the Model 100: `LOAD "FNCFG"` then `RUN` (it `LOADM`s FUJI.CO itself; both
files must be in RAM). Menu:

| Key | Screen | FujiBus traffic |
|-----|--------|-----------------|
| 1 | FujiNet info — firmware version and build profile | FUJI `GET_INFO` (0x70/0x01) |
| 2 | Set the Model 100 clock | driver `SETCLK` (CLOCK `GET_TIME_FORMAT`) |
| 3 | TNFS browser — type just a host (`fujinet.diller.org`) and it opens `tnfs://host/`; the host is remembered in `FNHOST.DO` so Enter reuses it. Anything with a `:` is taken as a full URI (`host:/`, `tnfs://host/path/`). 6 entries per screen, `N`/`P` pages, `U` parent (stops at the server root), digit opens; a directory descends, a file downloads into a RAM `.DO` file | FILE `LIST_PAGES` (0xFE/0x07), FILE `READ` (0xFE/0x03) in 1 KB chunks |
| 4 | Wi-Fi — adapter MAC, join status, `J` to join an SSID | WIFI `GET_ADAPTER_INFO`/`GET_JOIN_STATUS`/`TRY_JOIN` (0xF3) |
| Q | Back to the Model 100 MENU (closes the port) | driver `CLOSE` |

Downloads convert bare LF to CR LF so text lands as proper Model 100 `.DO`
files. Protocol details worth knowing when extending it: strings on the wire are
`u8 version, u16 len, bytes`; the ListPages reply is `ver, flags(bit0 more), u16,
u32 total, u16 page, u8 pagesize, u8 pagecount, [u8 count, u16 len, entries...]`
with entries `u8 flags(bit0 dir), u8 namelen, name, u32 size, u32 mtime`; the Read
reply is `ver, flags(bit0 eof), u16, u32 offset, u16 len, data`. Subroutine 9000
is the XFER wrapper (`D`=device, `C`=command, `P$`=params → `S`=status, `N`=length;
a non-zero device status comes back as `S=100+status`).

Model 100 BASIC constraints that shaped it: variable names are significant to two
characters, `AND`/`OR` operate on 16-bit integers (so byte splitting uses
`INT(V/256)` arithmetic), `LINE INPUT#` only works inside a program, and a `.DO`
file name is 6 characters.

## VirtualT changes (patches/virtualt-macos-serial-threading.patch)

Three fixes were required for VirtualT 1.8 on macOS; none are upstream.

| File | Problem | Fix |
|------|---------|-----|
| `src/serial.c` | Host port opened without `cfmakeraw()`, so the tty line discipline rewrote `0x0A`/`0x0D` inside binary frames | `cfmakeraw()` + `CLOCAL\|CREAD` on open |
| `src/remote.cpp` | stdin console spins forever printing `Command line too long` when stdin is at EOF (e.g. `</dev/null`), flooding the log | stop on `EOF` |
| `src/remote.cpp` | Socket thread called `Fl::wait()` to pace keystrokes/steps → AppKit aborts (`nextEventMatchingMask should only be called from the Main Thread`) | `remote_wait()` sleeps instead |
| `src/display.cpp` | `reset`/`cold_boot`/`model` from the socket thread reach `Fl::check()` via status-label updates → same abort | `vt_gui_check()` only pumps on the GUI thread |
| `src/display.cpp` | FLTK 1.4 on macOS reports a shifted punctuation key as the shifted character (`Fl::event_key()` = `"`, `:`, `?`, `{` ...), which has no slot in the Model 100 key matrix, so Shift+' typed nothing | `vt_unshift_key()` maps it back to the physical key and presses Shift; `VT_KEYDEBUG=1` logs every host key event |
| `src/m100emu.c` | RAM (`M100/RAM.bin`) and the emulated clock are only saved on a clean exit; SIGTERM/SIGINT called `bail()` and lost everything, and any crash lost the session | signals request a clean exit (second signal kills); RAM autosaved every `VT_AUTOSAVE_SECS` s (default 30, 0 off) from the emulation thread |

The fixes live as commits on the `fujim100-macos` branch of
[dillera/VirtualT2000](https://github.com/dillera/VirtualT2000), a fork of VirtualT's
SourceForge master (`e04db41`), which is what the `virtualt` submodule points at
(`.gitmodules` tracks that branch; `master` there mirrors upstream). The patch file is
the same diff against `e04db41` for anyone with a plain VirtualT checkout.

**RAM persistence:** VirtualT keeps the Model 100's 32 KB RAM in `virtualt/M100/RAM.bin`
across launches (loaded files, BASIC programs, clock). Stop it with
`scripts/stop-virtualt.sh`, File → Exit, or SIGTERM; killing it with SIGKILL loses at
most the last autosave interval. Delete `RAM.bin` for a factory-fresh machine.

Build quirks: the GNUmakefile's macOS branch tests for `/Developer/Tools/Rez` (long
gone) and `fltk-config --libs` referenced a stale libpng Cellar path, hence the
`LIBFILES`/`LDFLAGS` override in `scripts/build-virtualt.sh`.

## Model 100 notes (learned the hard way)

- File names are 6 characters plus a 2-character type. `LOAD "FUJITST"` is a `?NM Error`.
- `CALL addr,x,y` puts `x` in A and `y` in HL. `LOADM` needs `CLEAR n,start` first.
- The ROM mirrors the LCD text at FE00H (8 × 40); the clock image is at F923H
  (sec ones, sec tens, min, hr, day-of-month digits, weekday 0=Sun, month binary,
  year ones/tens — the year lives only in RAM, the uPD1990 chip has no year).
- BASIC-only serial: `MAXFILES=2`; `COM:` opened once `FOR OUTPUT AS 1` (`PRINT #1`)
  and once `FOR INPUT AS 2` (`INPUT$(1,2)`); `LOC(2)` raises `?FC` on COM;
  `"COM:98N1D"` = 19200 8N1, XON/XOFF disabled; the ROM receive ring buffer is
  64 bytes, hence the assembly driver.
- SLIP escapes `0xC0`→`DB DC` and `0xDB`→`DB DD`, so never read fixed lengths;
  the clock reply really did grow by a byte on the third run.
- VirtualT maps Model 100 baud code 1 (75 baud) to 57600 and 2 (110) to 115200 on the
  host, so `"COM:18N1D"`/`"COM:28N1D"` reach fast host rates if ever needed.

## fujinet-nio notes

- The daemon's timezone is `clock.timezone` in `fujinet.yaml` (POSIX string, set here to
  `EST5EDT,M3.2.0,M11.1.0` with `scripts/fujinet clock set-timezone-save ...`).
- Quirk: CLOCK `GetTimeFormat` only falls back to the configured timezone when the
  request has **no** tz_len byte. An explicit `tz_len = 0` (what the Python CLI
  sends) formats in UTC because the handler initialises `tz = "UTC"`
  (`src/lib/clock_device.cpp`, GetTimeFormat). The driver omits the byte.
- Host filesystem URI is `host:/`; its root is `run/nio-pty/fujinet-data`
  (big_test drops 12 SAMPLE files there so the listing exceeds 64 bytes).

## Next steps

1. **CONFIG app polish**: TNFS/HTTP host bookmarks, binary (`.CO`) downloads via
   `SAVEM`, upload of RAM files with FILE `WRITE`, faster chunk copying (a driver
   routine that converts RXBUF to a BASIC string would remove the PEEK loop).
2. **Real hardware** — build the `fujibus-gpio-rs232-uart-*` ESP32 profile and set
   `channel.uart.baud_rate` to 19200 (the Model 100 ROM's top speed); default is 115200.
   Transfer FUJI.CO to the Model 100 (TPDD or a terminal program), then the same
   `CLEAR/LOADM/CALL` sequence applies. The driver does not depend on VirtualT.
