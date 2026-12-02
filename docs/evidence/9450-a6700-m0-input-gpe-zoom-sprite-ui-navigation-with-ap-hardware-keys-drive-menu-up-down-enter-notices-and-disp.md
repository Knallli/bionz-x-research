# E9450 - ILCE-6700 M0 input cycle 3: GPE type-2 zoom sprite (cslMakeZoomSprite) under `gpe-draw-spc`; with AP hardware keys the firmware UI runs to the end of the budget: NTSC dialog dismissed, drive-mode menu opened and navigated (down/up/enter), "not available" notices, DISP cycle; the MAIN MENU stays unreachable (MENU is a sub-micro FRONT key)

Date: 2026-12-02. Scope: one C change (one build), one ladder, ONE run (`nav14-r1`), not repeated. LOOKAHEAD PROBE as in E9448/E9449: E9429 zero-sync stand-ins and `cp-osd-bound=4096`. Follows E9449.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Static decode [O]

- `cslSetCmSprite` (libgpe `0x141d0`): type `0x2000` sprites are 11 words. The full table is `0x0`:1, `0x1`/`0x9`:4, `0x2`:11, `0x4`:9, `0x6`:(h&7)+3, `0x7`:(h&7)+4, `0x8`:6, `0xB`/`0xE`:2((h&7)+1), `0xC`/`0xD`:1, `0xF`:(h&0xF)+2.
- `cslMakeZoomSprite` (libgpe `0x145c0`) fills u16 `h[0..21]`:
  - `h0` = `0x2000 | flags`;
  - `h2`/`h3` = destination x/y; `h4`/`h5` = width-1/height-1;
  - `h6`/`h7` = texture origin u/v; `h8`/`h9` = source extent-1;
  - `h12|h13<<16` = v step; `h14..15` / `h16..17` = u/v start (int32); `h18|h19<<16` = u step.
  - Start and step are source pixels × 2048 (11-bit fixed point) unless flag `0x20` is set.
  - With flag `0x10` and no `0x20`, the encoder adds `0.5/scale` to the start (a filtered mode [I]).
- The refused command of E9449 is a 61x6 zoom of a 33x6 RGBA4444 texture from `0x10a93100` (stride 48) into the MA buffer `0x10a9e6c0`, with u step `0x3E1` and v step `0x800`.

## 2. Change (inside the existing opt-in `gpe-draw-spc`)

- `a6700_gpe_spc_zoom()`: type-2 sprite, nearest texel clamped to the source extent [A]. Flag `0x10` is sampled as nearest [A]; flag `0x20` is refused. It uses the same texture state (`PE[0x461..0x464]`, 8-bit `0x740/0x741`), blend and SPC clip as the type-1 sprite, and counts as a blit.
- The parser accepts type `0x2` with 11 words. Every other unknown type still refuses.
- Binary `bins/g29-79eba638`, SHA-256 `79eba638aba54eb88b14fa002163c0ec891cac6bb039e315d04a69cf345f4cb1`. Options unchanged (`g28-opts.txt`). Ladder `ap-g29`. Focused tests 60 OK.

## 3. Run `nav14-r1` [O]

- Verdict `budget` at guest 177.4 s (wall 95.7 s); no refused GPE command.
- Appfw loop 553 iterations; 258 OSD presents; 35 key events to `App::input_infra_callback`.
- 1,078 draws, 1,045 into the presented windows: 771 `blit16-spc`, 170 `fill16-blend`, 84 `fill16`, 20 `blit8to16-spc`. Zoom draws go to offscreen MA buffers, e.g. `draw #256 zoom16-spc 61x6 ... start=553,1024 step=0x453,0x800`.
- Screens (UART): `rep_shooting -> scr0132_0001 -> scr7036_0009 -> rep_shooting -> scr0132_0001 -> exclusionreason_2line (x2) -> rep_shooting -> scr0132_0001`.
- Presented frames, every one drawn by the firmware through the GPE model. PNGs are in the session scratchpad `g14/`:

| Key (guest s) | Frame (draw, sha prefix) | Content | File |
| --- | --- | --- | --- |
| - (38) | 128 `58826f09` | NTSC notice "Running in NTSC." | `nav-01-ntsc-dialog.png` |
| ENTER (40) | 153 `dfbc4450` (41.04 s) | dialog gone, shooting OSD (AF-C) | `nav-02-enter-dialog-dismissed.png` |
| LEFT (48) | 266 `5698ae18` (49.37 s) | drive mode "Bildfolgemodus", "Einzelaufnahme" selected, single/Hi/self-timer column | `nav-03-left-scr7036.png` |
| DOWN (56) | 283 `c7c86028`, 337 `74f3bf06` | selection moves to "Selbstausl.(Einzel): 10 Sek." with the 10/5/2 s sub-option row | `nav-04a-down.png`, `nav-04b-down-settled.png` |
| UP (62) | 396 `5698ae18` | back to "Einzelaufnahme" (the same hash as draw 266) | `nav-05-up.png` |
| ENTER (68) | 442 `0edd8a7d` | menu closed, shooting OSD | `nav-06-enter.png` |
| RIGHT (76) | 590 `963173fa` | notice "Folgende/r Vorgang bzw. Einstellung ist nicht verfügbar. Aufn.-Modus: Intellig. Auto." (`exclusionreason_2line`) | `nav-07-right.png` |
| DOWN (84) | 660 | shooting OSD | `nav-08-down.png` |
| ENTER (90) | 731 `677b78f7` | shooting OSD with **AF-S** (was AF-C) | `nav-09-enter.png` |
| CUSTOM (98) | 812 `963173fa` | the same "not available" notice | `nav-10-custom.png` |
| ENTER (112) | 922 `f6e2fea8` | shooting OSD | `nav-11-enter.png` |
| UP (120) | 995 .. 1034 | DISP cycle: OSD reduced to "NO CARD" + grid, blinking | `nav-12a..d-up.png` |

## 4. Findings

- The milestone's input contract holds end to end without any message injection [O]:
  - the host sets PBL-ADC result levels and a GPIO line;
  - `input.ko`, InfraInput and appFw handle the key;
  - the UI renders the change.
- The NTSC dialog is dismissed; a menu-type screen (drive mode) opens; its selection moves down and back up; ENTER confirms and returns. Down, up and enter are shown on firmware frames.
- **MENU and "back" are not reachable [O for the table, U for the server]:**
  - This Backup's key table (map A) has no MENU (`0x1AB`).
  - The retail table (map B) maps MENU, PLAY and POWER to FRONT bits in the sub-micro reply to `0x90280132` ("front_key", 24 bytes, CAkey word `0x6000`).
  - No server for `0x90280132` is located. `input.ko` sends the request only when type-4 records exist.
  - So "open the MENU and navigate two MENU pages" needs (a) the map-B key unit served to the AP as a labelled Backup overlay [A] and (b) a sub-micro FRONT reply contract (`0x90280132`), whose producer is the missing fact.
- Center/ENTER on the shooting screen toggles the focus mode (AF-C → AF-S) [O]. RIGHT and CUSTOM are blocked in Intelligent Auto [O].

## 5. Limits

- Zoom sampling is nearest [A]. Draws that go only to offscreen buffers are not in the scanout list.
- Frames are OSD-plane snapshots, not a composed panel (E9445 section 4).
- CP replies are stand-ins (E9429, `cp-osd-bound`).
- One run, not repeated.

## 6. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3        # g29
QBIN=~/qemu-a6700-build/bins/g29-79eba638/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g29.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/nav14-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g29 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g28-opts.txt)" --gates artifacts/a6700-boot/gates/e9448_nav3_gates.txt --scanout --scanout-png --scanout-max-frames 1024 --budget 150 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
python -m tools.research.a6700_fbdump convert <raw> --format rgba4444 --width 640 --height 480 --stride 640 --out <png>
```

Observer-free; not repeated (owner run-minimization order). Overlays deleted after use (receipts kept).
