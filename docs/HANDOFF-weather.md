# Handoff (updated 2026-12-27)

The design and the reasons behind it are in [ENGINEERING.md](ENGINEERING.md); the
kernel's tables in [co-apps.md](co-apps.md). This note is the current state.

## State

- **Pushed and in sync:** FujiM100 `main` (bf4ff51), fujinet-weather `m100` (e4a2a43),
  5cardstud `m100`, iss-tracker `m100`, virtualt `fujim100-macos`. fujinet-nio is on
  upstream `master`.
- **Kernel ABI 3:** KBASE DF00 (scratch page FURI/FCWD), 7 app-key slots at EA08, NOPEN
  URLs up to 237 characters, launcher N)ext fixed for apps 7-12. Code E000-E8FE: **1 byte
  free**.
- **fujinet-lib shim:** `network_json_parse` / `network_json_query` through
  TranslateConfigure (`fnk_xfer`, `FNK_RSTAT`).
- **Weather** (`fujinet-weather/m100`, `scripts/build-wx.sh [text|icon]`):
  - `WEATHR.CO` (14 KB, ORG A800): one 40x8 text page, four days.
  - `WXICON.CO` (17.2 KB, ORG 9B00): icons, two pages (N/P/SPACE/arrows, F/W), six days.
    Starts from the FN launcher beside FN.BA. Live builds are in
    `run/nio-pty/fujinet-data/m100/`.
- **Tests:** wx_test, wxicon_test, net_test, fnk_test, launch_test pass on the final
  kernel. iss_test, tnfs_test, co_test, big_test, cfg_test, smoke_test passed on ABI 3
  before the (same-size) launcher paging fix and were not rerun after it. 5cs_test
  passes only with FN.BA removed (RAM).
- **Bench:** VirtualT runs on a fresh RAM image since a WXICON crash (now fixed) corrupted
  the old one. FN.BA is installed; FNHOST.DO and FUJI.DO from the old image are gone.

## Running the weather tests

```
WX_FAKE=1 scripts/build-wx.sh            # both, against fakeom.py on 127.0.0.1:8099
python3 tools/wx_test.py                 # WEATHR: place, keys, L Zurich, U, Q
python3 tools/wxicon_test.py             # WXICON: both pages in LCD pixels
scripts/build-wx.sh && cp apps/build/W*.CO run/nio-pty/fujinet-data/m100/   # live again
```

The tests start fakeom.py themselves, reset VirtualT, and save/restore the app keys. Don't
run them while someone is using the VirtualT window. A test leaves the fake-server build in
the host folder: rebuild the live one after.

## Next

- Phase 2: real Model 100 + RS-232 FujiNet-NIO ESP32 board.
- Kernel room: the next code addition must move the code (ABI break) or shrink something.
- FN.BA is ~6.3 KB, mostly installer DATA: splitting the installer out would free RAM for
  every app (5 Card Stud needs it).
- Launcher: refresh the listing (listFlags bit2) so new .CO files show at once (now up to
  2 minutes, fujinet-nio's directory cache).
- Weather: a real clock for the 15-minute refresh (it counts key-loop ticks, so it runs
  slow); WEATHR could drop printf too (14 KB).

## Pitfalls to remember

- sccz80: `((uint8_t *)ADDR)[CONST]` miscompiles; use a `volatile` scalar macro.
- z88dk printf without flags support (bit 30 of CLIB_OPT_PRINTF) overruns on `%u`.
- `x / 8` in a uint8_t range test misbehaved in disp_gfx.c; use plain comparisons.
- A crashing app can corrupt VirtualT's RAM.bin: stop VirtualT, move RAM.bin aside, start,
  reinstall FN with `tools/launch_test.py`.
- VirtualT debugging: `set_break 0xADDR [ram write]`, `status`, `regs` over the socket.
