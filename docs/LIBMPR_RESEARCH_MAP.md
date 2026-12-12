# `libmpr.so` research map (Phase 0 output)

![libmpr.so deep-analysis progress](https://raw.githubusercontent.com/ivica00/bionz-x-research/status-assets/libmpr-status.svg)

This page tracks the **deep research required per area** of the
ILCE-6400 `libmpr.so` shared library (`MprIf` / `FeaCore` / `AviMMgr` / `XavcMRecFltMgr` /
MP4 & XAVC S multiplexers) across ten domain shards (`M1A`–`M1C`, `M2A`–`M2F`, `M9R`).
See the [tracked shard dashboard](libmpr-map/libmpr_progress.md) for current mapping
maturity. The 52.62 % in E0886 is the snapshot in §2.
For delivery verdicts, see the [claim coverage ledger](map/coverage.toml).

| Item | Value |
| --- | --- |
| Input (FW 2.00 updater) | `firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so` |
| SHA-256 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Size / format | `12,740,352` B, ELF32 ARM little-endian shared object (24 sections) |
| Physical camera build | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` (`12,665,872` B, `artifacts/dumps/a6400-live-lib/libmpr.so`) |
| Generated data | `artifacts/analysis/libmpr-map/` (`libmpr_map.sqlite`, `libmpr_index_report.json`, `libmpr_progress.md`) |

## 1. Reproduce the skeleton

```powershell
# Scan ELF -> SQLite map -> shards -> progress dashboard
.\venv\Scripts\python.exe -m tools.research.libmpr_indexer build `
    firmware\extracted_a6400\firmware.tar_unpacked\0700_part_image\dev\nflasha15_unpacked\lib\libmpr.so `
    --out artifacts\analysis\libmpr-map

# Read-only shard validation & SVG render
.\venv\Scripts\python.exe -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
.\venv\Scripts\python.exe -m tools.research.render_libmpr_status --write
```

## 2. Measured ELF profile and E0886 maturity snapshot (`52.62 %`)

This table preserves the E0886 grades. The [shard dashboard](libmpr-map/libmpr_progress.md)
uses the tracked grades for the same denominators.

| Metric | Weight | Maturity | Denominator | Notes |
| --- | ---: | ---: | ---: | --- |
| ELF ABI & Init | 15% | 76.67 % | **12** | ELF32 PHDR/GOT, 711 `.init_array` ctors, `.rel.plt`, `.ARM.exidx`, UIPC/XAVC/MprLib contracts (`5 SPEC_READY`, `7 DECOMPILED`) |
| Exported C++ API | 20% | 67.27 % | **3,020** | `.dynsym` defined `FUNC` symbols across 148 C++ classes (`549 SPEC_READY`, `2,471 DECOMPILED`) |
| `[TAG]` Subsystems | 15% | 25.00 % | **998** | Unique `[TAG]` tokens across `50,660` NUL-terminated `.rodata` strings (`998 LOCATED` via literal-pool, Thumb-1 `LDR`, and `.rel.dyn` xrefs) |
| `.ARM.exidx` Functions | 30% | 41.49 % | **37,576** | `36,842` unique PREL31 unwind starts in `.text` (`0x193560..0x95dd74`) + exported entry points (`1,423 SPEC_READY`, `14,659 DECOMPILED`, `21,494 LOCATED`, `0 UNMAPPED`) |
| External `UND` Imports | 20% | 57.31 % | **586** | `.dynsym` undefined external symbols (`539 DECOMPILED`, `47 LOCATED`; `16,641` `.text` `BL`/`BLX`->PLT callsites) |

### MP4 / XAVC S FourCC literal-pool hits in `.text` (Open Gate priority `M2B`)

`tkhd` (7), `stsd` (7), `avc1` (16), `moov` (9), `mdat` (9), `ftyp` (9), `uuid` (21), `meta` (14).

## 3. Domain Shards (`M1A`–`M9R`)

| Domain | Phase | Functions | Exports | Imports | Tags | ABI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `M1A` ELF ABI, `.init_array`, OSAL/UIPC & logging | 1 | 168 | 171 | 61 | 4 | 5 |
| `M1B` `MprIf`, `MprIfMcmd`, `FeaIf` & `FeaCore` API | 1 | 1,616 | 1,618 | 0 | 2 | 2 |
| `M1C` Storage, WFS file access & `DFB`/`CPR` buffers | 1 | 120 | 124 | 178 | 3 | 1 |
| `M2A` Sequence control, `AviMMgr` & `MMgr` state | 2 | 396 | 396 | 0 | 4 | 0 |
| `M2B` `XAVC S`, MP4 muxer, `tkhd`/`stsd` & Open Gate | 2 | 10 | 11 | 3 | 13 | 2 |
| `M2C` `AVCHD`, `M2PS` & MPEG-2 recording | 2 | 36 | 36 | 1 | 4 | 0 |
| `M2D` `MprLib`, `MprLibCore` & encoder parameters | 2 | 45 | 45 | 11 | 27 | 1 |
| `M2E` `IFO` metadata, `METAMGR`, chapters & XML | 2 | 170 | 170 | 5 | 4 | 1 |
| `M2F` Playback, `MON`, dubbing & HDMI output | 2 | 167 | 169 | 0 | 3 | 0 |
| `M9R` Residue: unclassified tags, exports, imports & functions | 2 | 34,848 | 280 | 327 | 934 | 0 |
