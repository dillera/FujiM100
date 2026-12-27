# Handoff: weather port + JSON queries (2026-12-27)

## Goal

Port https://github.com/dillera/fujinet-weather to the Model 100 as an FNK app,
the same way as the ISS tracker (`iss-tracker/` submodule, `m100` branch, code in
`m100/`, build script in `scripts/`, emulator test in `tools/`). Ask the user for
the screen layout before building it.

## Where things stand

- Pushed and in sync: FujiM100 `main`, 5cardstud `m100`, iss-tracker `m100`,
  virtualt `fujim100-macos`. `fujinet-nio` is on upstream `master` (fa908ca: the
  PTY fix, PR #51, is merged).
- The bench runs the rebuilt fujinet-nio daemon (from `master`) and a restarted
  VirtualT. `scripts/build-nio.sh` exits non-zero only because of 6 known test
  failures (macOS image hashes; socket tests blocked in the sandbox). The binary
  is fine.
- **Uncommitted** (FujiM100 working tree; JSON queries now pass `net_test.py`):
  - `apps/lib/fujinet-shim.c`: `network_json_parse` / `network_json_query`
  - `apps/lib/fnk.asm`: `fnk_xfer(nparams)` stub (kernel XFER passthrough, E015)
  - `apps/include/fnk.h`: TXBUF/RXBUF/DSTAT/NHND/NOPN/FOFF constants, `fnk_xfer`
  - `apps/include/fujinet-network.h`: the two JSON prototypes
  - `apps/nettest/nettest.c`: JSON check (`/current/temperature_2m`, `/daily/time/1`)
  - `tools/net_test.py`: serves `data.json`, asserts `json 21.5 2026-12-28`;
    saves the kernel key store, clears it for the run and restores it.
  - This note.

## The weather app

- Each platform is its own port. The closest model is `osic1p/src` (~2,300
  lines: main, wx, net, keys, disp, scr, icons).
- APIs, all keyless: `http://ip-api.com/json/?fields=status,city,countryCode,lon,lat`,
  `https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&format=json&name=`
  and `https://api.open-meteo.com/v1/forecast?latitude=...`.
- JSON is parsed **on the device** via fujinet-lib `network_json_parse` /
  `network_json_query(devicespec, "/json/pointer", buf)`. fujinet-nio does this
  with NetworkDevice **TranslateConfigure (0x07)**: `ver, u16 handle, u8 type
  (1 = Json), u8 flags, lp_u16 selector` (a JSON Pointer, RFC 6901). The reply is
  `ver, flags (bit0 = result available), u16 0, u16 handle, u32 translatedSize`.
  It re-runs on the cached body. Reads then return the translated bytes from
  offset 0. If the body is not complete yet, Read answers NotReady
  (docs/network_device_protocol.md, about lines 280-450 and 881).
- App keys: the OSI port stores its place (`KEY_PLACE 0x10`) and options
  (`KEY_OPTS 0xC0`). **Done (kernel ABI 3):** FURI/FCWD moved to a scratch page at
  DF00 (KBASE = DF00, apps lose 256 bytes), and the key store at EA08 now has 7 slots.
  No kernel code was added except an FABI check in DATINI (1 code byte left). All apps
  were rebuilt. All bench tests pass.
- **5 Card Stud only fits on a nearly empty machine.** With FN.BA, FNHOST.DO and
  FUJI.DO in RAM, `CLEAR 256,9A00` gives ?OM, and the old 9B00 failed the same way.
  `5cs_test.py` passes only after `KILL "FN.BA"`; `launch_test.py` reinstalls it (reset
  VirtualT first).

## Decisions (user, 2026-12-27)

- Weather screen: **one dense text page**, no paging, no graphics: current
  conditions on the top 3 lines, then a 4-5 day forecast table.
- Key store: **grow it** (done, above).

## The JSON bug (fixed)

`tools/net_test.py` failed with `json  r-1 e86`. The wire was fine; sccz80
miscompiled `FNK_RXBUF[6]` (a constant index into a constant cast pointer): in
the retry test it became `ld hl,0`, and after the loop it read address 0000. The
shim now uses `FNK_RSTAT` (`*(volatile uint8_t *)0xF106`). `net_test.py` passes
(`json 21.5 2026-12-28`); the first query gets one NotReady retry while the body
arrives, then Reads follow.

Run: `scripts/build-co.sh NETTST apps/nettest/nettest.c apps/lib/fujinet-shim.c apps/lib/fnk.asm`
then `python3 tools/net_test.py` (needs the daemon and VirtualT up:
`scripts/start-nio.sh`, `scripts/start-virtualt.sh`).

## The weather app (built, 2026-12-27)

- `fujinet-weather` submodule (`main`; port on local branch `m100`, not pushed):
  `m100/src` = main.c (one 40x8 page), wx.c and keys.c (from the C1P port), net.c
  (shim JSON queries), scr.asm (ROM CURPOS/CHROUT/CLS, delay). `scripts/build-wx.sh`
  -> `apps/build/WEATHR.CO` (13.6 KB, ORG A900).
- `tools/wx_test.py` (needs `WX_FAKE=1 scripts/build-wx.sh`) runs the C1P rig's
  `fakeom.py` on 8099: own place + imperial, both keys, L Zurich (UTF-8 folded), U
  metric, Q. **Passes.** A live build was run once on the bench: real data in 10 s.
- Kernel NOPEN now takes URLs up to 237 characters (was 200; one constant). The
  forecast URL with imperial units is 233.
- z88dk's `getk` gives ENTER as LF (0x0A), not CR.
- No real clock: the 15-minute refresh counts 50 ms key-loop ticks, so it runs a
  little slow (network time is not counted).

## The icon version (2026-12-27, user asked: icons, two pages)

- `WXICON.CO` (17.2 KB, ORG 9B00): `m100/src` split into app.c (logic) +
  disp_text.c (WEATHR) / disp_gfx.c (WXICON); mkicons.py -> icons.c (13 pictures at
  32 px, 10 day pictures at 24 px). `scripts/build-wx.sh [text|icon]`.
  `tools/wxicon_test.py` checks both pages in LCD pixels (text with the ROM font,
  each icon against mkicons.py). **Passes**, as do wx_test, net_test, fnk_test,
  launch_test. Ran from the FN launcher beside FN.BA, and live against the real APIs.
- Pitfalls hit (also in memory): z88dk printf without bit 30 (flags) crashed in
  `sprintf("%u")`; `x / 8` in picture() drew one page only; a crash corrupts RAM.bin.
- Kernel fix (same size): the launcher's N)ext never reached apps 7-12 (fujinet-nio
  returns two pages in the 1000-byte budget, so `more` was 0).
- The bench VirtualT now runs on a fresh RAM image (the old one was corrupted by
  the crash; a copy with FNHOST.DO and FUJI.DO is in the session scratchpad, not
  kept). FN.BA is reinstalled.

## Next

- Commit FujiM100 + push the `m100` branch of fujinet-weather (ask the user).
- Launcher: new files are hidden for up to 2 minutes (fujinet-nio's directory
  cache); setting listFlags bit2 (refresh) on page 0 would fix it (needs code bytes).
- FN.BA is ~6.3 KB of mostly installer DATA: splitting the installer out would give
  every app (5 Card Stud especially) much more room.

## Facts worth keeping

- VirtualT `RIM` returns bit 3 inverted (its IM bit 3 = interrupts *disabled*).
  Always `EI` after a DI section; never decide from RIM. With interrupts off, keys
  are never delivered and a socket `key` command blocks (VirtualT looks hung).
- Graphics apps leave the ROM's text mirror (FE00) blank. Tests read the app's
  cell buffer from the map file and compare `lcd_dump` pixels (VirtualT fork).
- z88dk +m100 console: `\r` = CR LF; don't use `\r\n`.
- fujinet-nio hands back the HTTP body whatever the status (a 404 is the error
  page).
- Diagram of the memory map and the .CO load path: `docs/fnk-diagram.html`.
