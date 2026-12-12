# E9632 — Six X2C shooting and display scene record locations and ViewShootingInfoDispToInstance

Date: 2026-12-10

## Inputs and scope

Unpacked ILCE-6400 2.00 updater 00016147 (`Update_ILCE6400V200.exe`, 314,230,712 bytes)
via `tools.research.unpack_firmware`. Paths below are relative to
`firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked`.

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `lib/libObj.so` | 20,860,436 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `lib/viewUnified2.so` | 11,530,552 | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `share/app/viewFinderFrameRate.uxc` | 808 | `aaca585a7b1a601b40dde362843ae3fc9cf104d05179777cf99664ed9a898b8d` |
| `share/app/viewSLogDispAssist.uxc` | 848 | `9433c6da3bfbbd4399f38c7795f773ce25d492a8f7d4b5d2163a9a437eb030ca` |
| `share/app/viewShootingInfoDisp.uxc` | 2,452 | `43af9c89c2d43b6da364ac9273dd8ff17eb767e319f93ef1c26a285d854be5d0` |
| `share/app/viewRecDriveMode.uxc` | 1,320 | `791ebf2ca852e527fcb9f59180b5cb38b1d4370a838b3186c5df0be5da66bef0` |
| `share/app/viewExposureCompensation.uxc` | 1,388 | `9bf210340a70c211326a67d8db3a2c38c9d11500c5004079e35b5e56127af72e` |
| `share/app/viewDemoMoviePb.uxc` | 552 | `21a2fd71904bfa6fa734d0a3890406f24ec52b63336784bb18c619dbb52add7b` |

## Original-code mode-0 lookup replay

All six containers carry `uxc\x07` magic, `tag=0x08` (`table_mode=0`), and offset
tables starting at file offset `0x10`. On Unicorn 2.1.4 (Thumb mode,
256-instruction bound per call, no imported services or device access),
`libObj.so:0x0079d5a4` returned the expected record pointer for all 17 valid
slots, `0` for all 5 sparse (`0xffff`) slots, and `0` for all 6 first
out-of-range indices (28 calls total).

| Container | Valid/total | Base ID | Populated slots and file offsets |
| --- | ---: | --- | --- |
| `viewFinderFrameRate.uxc` | 2/2 | `0x7e170000` | `0:0x14 1:0x27c` |
| `viewSLogDispAssist.uxc` | 2/2 | `0x7e16c000` | `0:0x14 1:0xc0` |
| `viewShootingInfoDisp.uxc` | 2/3 | `0x7e044000` | `0:0x18 2:0x8e8` (slot `1` sparse) |
| `viewRecDriveMode.uxc` | 5/9 | `0x7e08c000` | `3:0x24 5:0x21c 6:0x350 7:0x3d8 8:0x484` (slots `0,1,2,4` sparse) |
| `viewExposureCompensation.uxc` | 3/3 | `0x7e012000` | `0:0x18 1:0x254 2:0x4c0` |
| `viewDemoMoviePb.uxc` | 3/3 | `0x7e02c000` | `0:0x18 1:0x58 2:0x1b8` |

Every valid record begins with a 64-byte header whose `res_id` equals
`0x7e000000 | (file_id << 13) | slot`, with little-endian words `2`, `9`, and
`0x38` at record-relative offsets `+0x0c`, `+0x14`, and `+0x1c`. Words `+0x24`
and `+0x28` match in every record; in `viewRecDriveMode.uxc` slot `3`, `+0x20`
is `0x1ae` while `+0x24` and `+0x28` are `0x1f3`.

Across five containers, one slot has an identical `0xac`-byte record span with
`+0x3c = 0x32000502`:
- `viewFinderFrameRate.uxc[1]`, `viewShootingInfoDisp.uxc[2]`, and
  `viewRecDriveMode.uxc[7]` are byte-for-byte identical after the 4-byte `res_id`.
- `viewSLogDispAssist.uxc[0]` and `viewExposureCompensation.uxc[2]` are
  byte-for-byte identical after the 4-byte `res_id`, differing from the three
  records above only at record-relative offsets `148..149` (`0x0000` vs
  `0x0280`, 640) and `153..154` (`0x0000` vs `0x01e0`, 480).

## `viewUnified2.so` factory disassembly

`viewUnified2.so` has `PT_LOAD` executable segment `off=0x0`, `vaddr=0x0`,
`filesz=0x8abbc4`. Disassembly with Capstone 5.0.7 (Thumb mode):

| ELF VA | Exported symbol | Observed sequence |
| --- | --- | --- |
| `0x00163310` | `ViewShootingInfoDispToInstance` (`dynsym` `0x00163311`, size `0x24`) | Saves `r4, r5, r7, lr`, allocates `0x1ac` bytes via `blx 0x0014f254`, passes `(obj, r1)` to `bl 0x00163154`, and returns `obj`. Cleanup block at `0x0016332a..0x00163330` calls `0x00150794` and `0x001506d8`. |
| `0x00163154` | (internal constructor) | Calls base constructor `blx 0x00156298` on `r4`, subobject constructor `blx 0x00153a34` on `r4 + 0x140`, installs three GOT-relative vtable pointers at `[r4]`, `[r4 + 0x28]`, and `[r4 + 0x140]`, and calls `blx 0x00152c64(r4, 0)`. |

## Grade and open questions

All six containers (`viewFinderFrameRate.uxc`, `viewSLogDispAssist.uxc`,
`viewShootingInfoDisp.uxc`, `viewRecDriveMode.uxc`,
`viewExposureCompensation.uxc`, `viewDemoMoviePb.uxc`) are promoted from
`UNMAPPED` to `LOCATED`. Full widget-bytecode decoding inside each `+0x38`
payload and runtime scene-ID selection inside `viewUnified2.so` remain open.

## Reproduction

Run from the repository root with Python 3.15.2, Capstone 5.0.7, and Unicorn 2.1.4:

```bash
venv/bin/python -m tools.research.unpack_firmware "/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe"
venv/bin/python -m tools.research.uxcscn_indexer build \
  --app-dir firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/share/app \
  --out artifacts/analysis/uxcscn-map
```
