# E9632 - libmpr.so M2D VIDEO_CODEC_* tag decompile and stAviMovieProf layout

2026-12-10. Offline static analysis of the packaged ILCE-6400 2.00 updater `libmpr.so`. No camera, USB, service mode, or network access. No proprietary firmware string text is reproduced below; only `[TAG]` identifiers, FourCC constants, ELF virtual addresses, instruction decodes, and struct offsets are recorded.

This record advances the 6 `VIDEO_CODEC_*` `LOCATED` tags of shard `M2D` (`M2D_mprlib_encoder_params.json`) to `DECOMPILED`: `VIDEO_CODEC_MPEG_1`, `VIDEO_CODEC_MPEG_2`, `VIDEO_CODEC_MPEG_4`, `VIDEO_CODEC_AVC`, `VIDEO_CODEC_AVC_BSF`, and `VIDEO_CODEC_UNKNOWN` (`M2D` tags: `6/27` `DECOMPILED`, `21/27` `LOCATED`).

## Inputs

| Input | Identity |
| --- | --- |
| Updater installer | `Update_ILCE6400V200.exe` (unpacked via `tools.research.unpack_firmware` / `ma1co/fwtool.py`) |
| `libmpr.so` | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so`, `12,740,352` B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `.text` | ELF VA `0x00193560`, size `0x007ca814` |
| SQLite index | `artifacts/analysis/libmpr-map/libmpr_map.sqlite` built via `python -m tools.research.libmpr_indexer build ... --out artifacts/analysis/libmpr-map` |
| Disassembler / ELF | Capstone (`CS_ARCH_ARM` + `CS_MODE_THUMB`), pyelftools, Python 3.15.2 |

## Commands

```bash
python -m tools.research.unpack_firmware "/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe"
python -m tools.research.libmpr_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so \
  --out artifacts/analysis/libmpr-map
python -m tools.research.knowledge_map query VIDEO_CODEC_AVC
python -m tools.research.knowledge_map query M2D
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
python -m tools.research.libmpr_dashboard --out docs/libmpr-map
python -m tools.research.render_libmpr_status --write
python -m unittest tests.test_libmpr_phase0 -q
python -m tools.research.ci_check --summary
```

## Results

### 1. Sole references in `libmpr.so` (`0x0025ba4c..0x0025ba60` in `0x0025b754`)

Every `VIDEO_CODEC_*` tag in `M2D` has exactly one 32-bit `R_ARM_RELATIVE` literal-pool reference in `libmpr.so`, all contiguous inside the Thumb-2 monitor handler at `0x0025b754` (table entry `0x0025b755` at `0x00c12fe8`):

| Tag | `.rodata` VA | Literal-pool VA | Dispatch value (`[r7, #0xf0]`) |
| --- | --- | --- | --- |
| `VIDEO_CODEC_MPEG_1` | `0x0096aeda` | `0x0025ba4c` | `0` (`cbz r3, #0x25b98a`) |
| `VIDEO_CODEC_MPEG_2` | `0x0096aeef` | `0x0025ba50` | `1` (`cmp r3, #1; b #0x25b98e`) |
| `VIDEO_CODEC_MPEG_4` | `0x0096af04` | `0x0025ba54` | `2` (`cmp r3, #2; beq #0x25b992`) |
| `VIDEO_CODEC_AVC` | `0x0096af19` | `0x0025ba58` | `3` (`blt #0x25b996`) |
| `VIDEO_CODEC_AVC_BSF` | `0x0096af2b` | `0x0025ba5c` | `4` (`cmp r3, #4; beq #0x25b99a`) |
| `VIDEO_CODEC_UNKNOWN` | `0x0096af41` | `0x0025ba60` | `0xfe` (`cmp r3, #0xfe; b #0x25b99e`) |

Any other value falls through to `0x0025b9a2..0x0025b9b8` and prints the hex fallback (`0x%08X`).

### 2. `stAviMovieProf` struct layout (`0x54` bytes at `r7 + 0xb8` in `0x0025b754`)

`0x0025b754` calls `0x0026f596` (wrapper tail-calling `0x002aeae0`) at `0x0025b828` with stack output buffer `r7 + 0xb8` (`r7 = sp + 0x10`). From `0x0025b8c4..0x0025bc84` and initializer `0x001f50a2`:

| Offset | `r7`-rel (`0x0025b754`) | Size | Field | Notes |
| --- | --- | --- | --- | --- |
| `+0x00` | `r7 + 0xb8` | `0x12` | `cDirPath` | Zeroed via `memset` at `0x001f50ea` |
| `+0x12` | `r7 + 0xca` | `0x0d`/`0x0e` | `cFileName` | Zeroed via `memset(..., 0xd)` at `0x001f50f4` |
| `+0x20` | `r7 + 0xd8` | `8` | `nFileSize` | `uint64_t` (`strd` at `0x001f50fc`) |
| `+0x28` | `r7 + 0xe0` | `4` | `nWidth` | `uint32_t` |
| `+0x2c` | `r7 + 0xe4` | `4` | `nHeight` | `uint32_t` |
| `+0x30` | `r7 + 0xe8` | `8` | `nDuration` | `uint64_t` (`strd` at `0x001f5100`) |
| `+0x38` | `r7 + 0xf0` | `4` | `emVideoCodec` | `uint32_t` (init `2` at `0x001f5106`) |
| `+0x3c` | `r7 + 0xf4` | `4` | `emProfileIndication` | `uint32_t` (`0..3` via `tbb` at `0x0025b9d0`) |
| `+0x40` | `r7 + 0xf8` | `4` | `nLevelIndication` | `uint32_t` (init `0x28` at `0x001f511c`) |
| `+0x44` | `r7 + 0xfc` | `4` | `emFrameRate` | `uint32_t` (`0..11` via `tbb` at `0x0025bacc`) |
| `+0x48` | `r7 + 0x100` | `1` | `bIsProgressiveValid` | `uint8_t` bool |
| `+0x49` | `r7 + 0x101` | `1` | `bIsProgressive` | `uint8_t` bool |
| `+0x4c` | `r7 + 0x104` | `4` | `emInterlaceType` | `uint32_t` (`0..2`, init `2`) |
| `+0x50` | `r7 + 0x108` | `4` | `emAudioCodec` | `uint32_t` (`0..3`, `0xfe`, init `8` at `0x001f5112`) |

### 3. Upstream producer chain and FourCC-to-codec mapper (`0x0020070c`)

`0x002aeae0` invokes `0x001b3750` (`0x002aed20`), which calls `0x001f50a2` (`0x001b37d4`), which calls `0x001f1e02` (`0x001f55ee`) with out-pointers to `&stAviMovieProf.nWidth` (`+0x28`), `&nHeight` (`+0x2c`), `&emVideoCodec` (`+0x38`), `&emProfileIndication` (`+0x3c`), `&nLevelIndication` (`+0x40`), `&emFrameRate` (`+0x44`), `&bIsProgressiveValid` (`+0x48`), `&bIsProgressive` (`+0x49`), `&emInterlaceType` (`+0x4c`), and `&emAudioCodec` (`+0x50`).

`0x001f1e02` calls `0x0020070c` (`0x001f1ece`) to map a 32-bit FourCC to `*emVideoCodec`:

- `0x6d703476` (`mp4v`) -> `0`
- `0x61766331` (`avc1`) -> `1`
- `0x4d503256` (`MP2V`) -> `3`
- `0x4d564320` (`MVC `) -> `4`
- `0x68766331` (`hvc1`) -> `6`
- default -> `2`

Immediately after `0x0020070c`, `0x001f1ed8` checks `emVideoCodec == 1 || emVideoCodec == 4` (`avc1` or `MVC `) to decode `emProfileIndication` (`0x64` -> `0`, `0x4d` -> `1`, `0x80` -> `2`, else `3`) and `nLevelIndication`. For context, the sibling audio mapper `0x002006d8` (called at `0x001f1f6c`) maps `0x44414333` (`DAC3`) -> `0`, `0x4c50434d` (`LPCM`) -> `1`, `0x6d703461` (`mp4a`) -> `2`, else -> `8`.

## Assumptions and open questions

- **Enum-table divergence:** `0x0020070c` writes `1` for `avc1` and `3` for `MP2V`, whereas the `[AVI][MON]` formatter `0x0025b754` labels `1` as `VIDEO_CODEC_MPEG_2` and `3` as `VIDEO_CODEC_AVC` (and `6` for `hvc1` hits the hex fallback). Whether a separate translation occurs in another caller or `0x0025b754` uses a legacy enum table was not tested at runtime.
- **No Unicorn replay:** Static Thumb-2 disassembly only; items are promoted to `DECOMPILED` (not `SPEC_READY`).
- **Remaining `M2D` tags:** The 5 `AUDIO_CODEC_*` tags (`0x0096b215..0x0096b270`, also formatted in `0x0025b754` via `[r7, #0x108]`) and 16 other `M2D` tags remain `LOCATED` for follow-up slices.
