# E9452 - ILCE-6700 M0 input cycle 5: SPC texture wrap (libgpe BitBlitSPC reg 1 masks) under `gpe-draw-spc`; the firmware main MENU is navigated across Network pages 35..42, MENU closes it ("back"), and PLAY opens playback ("Keine Speicherkarte eingesetzt.") and returns

Date: 2026-12-02. Scope: one static decode, one model change (build `g31`), one diagnostic-constant change (build `g32`), two ladders, TWO runs (`menu2-r1`, `menu3-r1`; the second only because the scanout tap cap of 1024 files cut `menu2-r1` at 80 s). LOOKAHEAD PROBE as in E9451 (`cp-front-key`, the E9451 Backup key overlay, E9429 zero-sync, `cp-osd-bound=4096`). Follows E9451.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Static decode: libgpe `BitBlitSPC` texture wrap [O]

These are disassembly addresses in `libgpe.so` (rootfs15 `/lib`); `x19` is the blit parameter block.

- `0xba84..0xbab0`: when `param+0x75 != 0`, `PE[0x462]` is the texture origin: the source base plus `(src_y * stride + src_x) * bpp`.
- `0xbc4c..0xbca0`: the u mask is `0x1fff` when the destination width (`+0x10`) equals the texture width (`+0x48`). Otherwise it is `texw - 1`, which must be a power of two (`tst w28, w0`; otherwise the `0xbe3c` path). The v mask uses the heights (`+0x14`, `+0x4c`) the same way.
- `0xbca4..0xbcd8`: `PE[0x473] = 0`, `PE[0x474] = (texw-1) << 16 | (texh-1)`.
- `0xbcdc..0xbcf8`: **SPC reg 1 = umask | vmask << 16** (the "texture wrap masks" of E9444). Then `cslMakeSimpleSprite` with u = v = 0.
- Applied to the E9451 refusal (`reg1 = 0x1fff001f`, `PE[0x474] = 0x001f0001`): a 32x2 texture tile is repeated across a 458x2 destination.

## 2. Change (inside the existing opt-in `gpe-draw-spc`)

- `a6700_gpe_spc_sprite()`: if SPC reg 1 was written and either mask is not `0x1FFF`, the texel is `origin + ((u+dx) & umask, (v+dy) & vmask)` [I].
  - The masks must be `2^n-1`, and the tile must lie in DRAM within the stride; otherwise the sprite is refused ("wrapped texture: ...").
  - Identity masks (`0x1fff1fff`, every E9444..E9450 blit) take the unchanged pre-E9451 path.
- Binary `bins/g31-d891e0c8` (SHA-256 `d891e0c8fdd4fff6bfbc73fe3884198c0c0ddabf1df83e433c923a23b87b2c86`), ladder `ap-g31`, run `menu2-r1`.
- Then `A6700_SCANOUT_MAX_FRAMES` 1024 → 4096. This is the clamp of the diagnostic draw tap's file count and has no guest effect.
  - Binary `bins/g32-77d623be` (SHA-256 `77d623be355c765608158592eb970c45ca0f710338312e3775a21c02c7ce1a1e`), ladder `ap-g32`, run `menu3-r1`.
- Options `g30-opts.txt` for both. Key schedule `keys/ap-keys-menu.txt`:
  - enter 40 s, MENU 48, down 56, down 62, left 68, down 74, down 80, right 86, down 92;
  - MENU 98, MENU 106, PLAY 114, down 124, PLAY 132;
  - each release follows 300 ms later.

## 3. Runs [O]

| Run | Binary | Verdict | Draws | GPE refusals | Screens |
| --- | --- | --- | --- | --- | --- |
| `menu2-r1` | g31 | budget at guest 177.38 s, wall 117.7 s | 1,630 (1,014 blit16, 293 blit8to16, 178 fill16-blend, 145 fill16) | 0 | 16 opens |
| `menu3-r1` | g32 | budget at guest 177.38 s, wall 106.1 s | 1,766 (1,078 / 353 / 187 / 148) | 0 | 16 opens, the same sequence |

- In both runs the front-key stand-in served about 15,265 replies with 0 trips. 37 / 38 key events reached `App::input_infra_callback`.
- `menu2-r1` wrote raw snapshots only for draws up to its 1024-file cap (frames after 80 s are missing). It is kept as the first receipt of the navigation.
- The two runs differ in draw count (1,630 vs 1,766) and in final icount (33,192,633,225 vs 33,210,780,179) with the same guest budget. They are not instruction-deterministic across the two binaries [O]. No repeat was run to separate the cause.
- Screens (`menu3-r1` UART):
  `scr0132_0001 -> rep_menu -> scr7001_1003 -> scr7001_1002 -> scr7001_1003 -> rep_shooting -> scr0132_0001 -> rep_menu -> scr7001_1003 -> rep_playback -> dlg_dbl019 -> rep_shooting -> scr0132_0001`.
- **Firmware frames (`menu3-r1`).** Each frame is the last presented draw before the next key. The PNGs are in the session scratchpad `g14/`:

| Key (guest s) | Draw (t) | Content | File |
| --- | --- | --- | --- |
| - (before 48) | 360 (47.57) | shooting OSD | `nav-menu-00-shooting-before-menu.png` |
| MENU (48) | 546 (48.49) | **main MENU** "Netzwerk > Verb/PC-Fernb", page **35/56**, items "Smartph.Verbindung" .. "Fernb.-Aufn.einstlg", footer "Seite", "MENU Ende" | `nav-menu-01-menu-open-p35-verb-pc.png` |
| DOWN (56) | 633 | "Netzwerk > Creators' Cloud", page **37/56** | `nav-menu-02-down-p37-creators-cloud.png` |
| DOWN (62) | 735 | "Netzwerk > Wi-Fi", page **38/56** | `nav-menu-03-down-p38-wifi.png` |
| LEFT (68) | 922 | focus in the sub-menu list, "3 Creators' Cloud" selected, 37/56 | `nav-menu-04-left-list-p37.png` |
| DOWN (74) | 1036 | list, "6 Verkabeltes LAN", **40/56** | `nav-menu-05-down-list-p40-lan.png` |
| DOWN (80) | 1132 | list, "7 USB-LAN/Tether", **41/56** | `nav-menu-06-down-list-p41-usb-lan.png` |
| RIGHT (86) | 1219 | "Netzwerk > Netzwerkoption", **42/56**, "Flugzeug-Modus Aus" selected | `nav-menu-07-right-p42-netzwerkoption.png` |
| DOWN (92) | 1305 | the same page, selection on "Root-Zertif. import." | `nav-menu-08-down-p42-item3.png` |
| MENU (98) | 1454 (105.48) | MENU closed ("back"): shooting OSD | `nav-menu-09-menu-back-shooting.png` |
| MENU (106) | 1541 | the MENU reopens at the last position (42/56, "Root-Zertif. import.") | `nav-menu-10-menu-reopens-p42.png` |
| PLAY (114) | 1545 (114.06) | playback: "Keine Speicherkarte eingesetzt." (no card), static until 132 s (no draws 114.06..132.04) | `nav-menu-11-play-no-card.png` |
| PLAY (132) | 1805 | shooting OSD again | `nav-menu-13-play-back-shooting.png` |

- The DOWN at 124 s, during playback, gives no visible change.
- Frame identity: `nav-menu-08` and `-10`, and `nav-menu-09` and `-13`, have identical PNG hashes (`7d00794a…`, `954c8455…`).

## 4. Findings

- **Milestone reached (AP-only lookahead) [O]:**
  - The main MENU opens with MENU.
  - Seven Network pages are shown and navigated, from 35/56 to 42/56: across item pages with DOWN, into the sub-menu list with LEFT, back into a page with RIGHT.
  - MENU closes the MENU, and the MENU reopens at the remembered position.
  - PLAY enters playback, which reports the missing card, and PLAY returns to shooting.
  - Every frame is drawn by unmodified firmware through the GPE model.
- Input contract [O]:
  - wheel keys use AP ADC levels (E9448);
  - MENU and PLAY use only the stand-in CP reply to the firmware's own sync query (E9451);
  - no UI message or input event is injected.
- The main MENU opens on "Netzwerk" (page 35), not page 1. That position is the [U] persisted menu state of this Backup / eMMC image.
- The SPC wrap masks are needed for the MENU's tiled 32x2 texture (the separator lines and bars [I]).

## 5. Limits

- The wrap semantics are [I] from the encoder, with nearest sampling. The `0xbe3c` (non-power-of-two) path is not modelled and would refuse visibly.
- The front-key reply, the Backup key overlay and the zero-sync replies are stand-ins (E9451, E9429).
- Draws that go only to offscreen buffers are not in the scanout list. Frames are OSD-plane snapshots, not a composed panel.
- `menu3-r1` was run once; `menu2-r1` covers the same path up to 80 s with a different draw count (section 3).

## 6. Commands

```text
cp emulators/qemu-a6700/hw/arm/sony-a6700.c ~/qemu-a6700-build/rc3/qemu-10.0.0/hw/arm/ && ninja -C ~/qemu-a6700-build/rc3/qemu-10.0.0/build qemu-system-aarch64   # g31, then g32
export A6700_BACKUP=$PWD/artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin
QBIN=~/qemu-a6700-build/bins/g31-d891e0c8/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g31.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/menu2-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g31 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g30-opts.txt)" --gates artifacts/a6700-boot/gates/e9448_nav3_gates.txt --scanout --scanout-png --scanout-max-frames 1024 --budget 150 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
QBIN=~/qemu-a6700-build/bins/g32-77d623be/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g32.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/menu3-r1 ... (as above with ap-g32 and --scanout-max-frames 4096)
frames: a6700_fbdump.convert_to_rgba(raw, 'rgba4444', 640, 480, 640), alpha-composited on black, last draw before each next key
```

Observer-free. The run overlays and the `ap-g31` snapshot dir were deleted after use; `ap-g32` is kept as the current ladder. The `menu2-r1` scanout raws were gzipped in place.
