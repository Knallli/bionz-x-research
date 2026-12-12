# E0894 — ILCE-6400 OpenGate v3 (`OpenGate.mod`): Unified `SMOD v2` + `SMNU` + `RLC1` Mod, QEMU Stop-Gates, Real `C0001.MP4` `3:2` DAR E2E, and Guarded Kit Upgrade

- **ID:** E0894
- **Date:** 2026-12-10
- **Scope:**
  1. Deterministic fail-closed patch-table codegen (`src/a6400/avcam/og_patch_specs.py`) emitting `234` non-overlapping scalar entries verified byte-for-byte against pinned `ILCE-6400` 2.00 `8.2.6.0` (`dd8f8d0c...` / `bb31351c...`) and `8.2.5.7` (`90d515cf...` / `40a86215...`) binaries (`0` unmatched), plus fail-closed `ilce_6400a` rejection.
  2. Offline full-system QEMU (`11.1.3`) stop-gates for Tier 2 (`4K 5.1K-Safe`, Gate 2A) and Tier 3 (`HD Mode 10`, Gate 2B: Candidate A `Patch A v4` 60 sites vs Candidate B `SyncRCCalc` 21 sites).
  3. Unified Path A `SMOD v2` + `SMNU` + `RLC1` mod (`mods/opengate_v3/`, `OpenGate.mod`, `7,656 B`, `reloc_words = 1`) built in WSL2 for both `ilce_6400` (`8.2.6.0`) and `ilce_6400_8257` (`8.2.5.7`).
  4. Cortex-A5 Thumb-2 Unicorn multi-target verification (`tests/test_opengate_v3.py`, `4/4 PASS`) and full-system QEMU Mod Loader v2 E2E (`SMNU` live tier switching + real closed XAVC S HD `PRIVATE/M4ROOT/CLIP/C0001.MP4` with `tkhd = 1920x1280` and `ffprobe` `display_aspect_ratio=3:2`).
  5. Guarded physical test kit upgrade (`tools/kits/opengate_a6400.py`, `tests/test_opengate_a6400_kit.py`, `40/40 PASS` + `SimDriver` offline `selftest`).
  6. **100% OFFLINE:** zero physical camera, USB, Wi-Fi, or physical SD card access.

---

## 1. Inputs and Built Artifact Identities

| Item | Size (B) | SHA-256 |
| --- | ---: | --- |
| Captured `av-cam.bin` (`ILCE-6400` 2.00, `8.2.6.0`) | 16,803,048 | `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209` |
| Captured `libmpr.so` (`ILCE-6400` 2.00, `8.2.6.0`) | 12,665,872 | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` |
| Retail `av-cam.bin` (`ILCE-6400` 2.00, `8.2.5.7`) | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Retail `libmpr.so` (`ILCE-6400` 2.00, `8.2.5.7`) | 12,740,352 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `artifacts/tests/og-v3-8260/OpenGate.mod` (`ilce_6400`, `8.2.6.0`) | 7,656 | `28d857acadb893ff52ddfd3ce10a9c9abc8797c5d854ce5fb1a158c54ab233e7` |
| `artifacts/tests/og-v3-8257/OpenGate.mod` (`ilce_6400_8257`, `8.2.5.7`) | 7,656 | `8ce576a62317f29d3c4ca784d90b674ebdfd79d203138525633a2ec25bde07b1` |
| `artifacts/tests/og-v3-verify/C0001.MP4` (QEMU MLv2 HD `3:2` E2E) | 4,197,521 | `dca117f75e276aee3c1b523a28b1960166b8834aaf72e638ee38cfcfdb4513b8` |

---

## 2. Deterministic Patch-Table Codegen (W1)

- `src/a6400/avcam/og_patch_specs.py` gained `build_tier2_5k1_safe_spec()`, `build_patch_a_v4_spec()` (all 9 HD 24p exits + 3 25p + 3 30p/60p + `S-Ele` guard + `CamCore 0x44` uncrop / `ExlHelper` / `col 12`), `build_syncrccalc_bypass_spec()`, and `export_c_header()` (`python -m src.a6400.avcam.og_patch_specs export-c-header --target ... --out ...`).
- Emits deterministic self-contained `og_patch_entry_t OG_PATCHES[]` (`pa`, `stock`, `patched`, `width` in `{1, 2, 4}`, `optional`, `group_mask`) plus pinned `ORIL_DATA_VA_EXP`, `ORIL_DATA_SZ_EXP`, `LIBMPR_TKHD_HOOK_VA`, `LIBMPR_TKHD_RET_VA`, and `LIBMPR_TKHD_PROLOGUE` (`2de9f04fb7b004af4ff00008`), with fail-closed binary stock-byte, zero-overlap, and 4 KiB page-boundary checks.
- **Site counts (identical 1:1 on both `ilce_6400` `8.2.6.0` and `ilce_6400_8257` `8.2.5.7`, `0` unmatched):**
  - `OG_PATCH_COUNT`: **234** unique non-overlapping scalar entries (`3,744 B` in `.rodata`, `0` relocations)
  - `OG_GRP_4K_6K` (Tier 1 Patch B v2): **176**
  - `OG_GRP_4K_5K1` (Tier 2 4K 5.1K-Safe: 4 `output_aspect = 0` + 1 `S-Ele` guard): **5**
  - `OG_GRP_HD_M10_CORE` (Tier 3 HD Mode 10 exits: 9 24p + 3 25p + 3 30p/60p + `S-Ele` guard): **16**
  - `OG_GRP_HD_M10_UNCROP` (Patch A v4 `CamCore 0x44` uncrop + `ExlHelper` + `col 12`): **40**
  - `OG_GRP_HD_M10_24P_TIME` (Mode 10 24p lockstep timing ROM + `.bss` `optional = 1`): **4**
  - `OG_GRP_HD_SYNCRCCALC` (`SyncRCCalc` bypass: `PA 0x0392F93E` on `8.2.6.0` / `PA 0x03920BEE` on `8.2.5.7`): **1**
- **`ilce_6400a` (`1.01`) fail-closed boundary:** Rejected with `ValueError` (zero guessed addresses; no extracted/pinned `av-cam.bin`, `avcam_xbuild` mapping, or `libmpr.so` `tkhd` hook VA is available locally).
- **Tests:** `tests/test_og_table_codegen.py` (`7` tests) + `tests/test_og_patch_specs.py` (`6` tests) -> `13/13 PASS`; WSL `arm-linux-gnueabi-gcc -mthumb -mcpu=cortex-a5 -fpie -Os -Wall -Wextra -Werror` clean (`0` relocations).

---

## 3. Offline QEMU Stop-Gates (W2)

- `tools/research/qemu_opengate_runner.py` was extended so `analyze_mmio_trace` reports `in_w`, `in_h`, `crop_w`, `crop_h`, `out_w`, `out_h`, `h_step_q12`, `v_step_q12`, and per-bank `geometry` (`tests/test_qemu_opengate_runner.py`: `8/8 PASS`).

### Gate 2A — Tier 2 (`4K 5.1K-Safe`, `OG_GRP_4K_5K1`, 5 sites)

- **Outcome:** `output_aspect = 0` (`4` sites + `S-Ele` guard) **does not horizontally crop `6000x3376 -> 5064x3376`** when `FE` remains stock (`FE <= 3445`).
- Disassembly of `ExlHelper_CalcCrop` (`0x63CE2232` in `dd8f8d0c` / `0x63CD0866` in `90d515cf`), `Q14StepPhase` (`0x635C8518`), and dual-stripe `RSZ6K` (`+0x11204..+0x11210`) confirms `in_w = 3096`, `crop_w = 3096`, `out_w = 2016`, `h_step_q12 = 6281`, `in_h = 3392`, `v_step_q12 = 5818` (`16:9`) remain unchanged.
- Live QEMU receipt (`artifacts/tests/og-v3-qemu-gates/gate2a-5k1-sd/gate_receipt.json`): `5/5` applied cleanly (`OG_APPLY_OK`), `Lost CAMOUT_V = 0`, `PA 0x044B02B9 = 0x00`, LiveView clean (`306,630 px`, `99.71%` top-35% / `99.87%` bottom-65%).
- **Architectural consequence:** `OpenGate.mod` enforces **`dar_4k_active = 0`** whenever `4K Gate == 5.1K Safe` (or `OFF`), so uncropped `16:9` 4K is never falsely stretched to `3:2` in `tkhd`. `dar_4k_active = 1` activates **only** when `4K Gate == 6K Full-Gate` and `MP4 3/2 DAR == Auto`.

### Gate 2B — Tier 3 (`HD Mode 10`, XAVC S HD 24p, Full-System QEMU `C0001.MP4`)

| Metric | Candidate A (`Patch A v4`: `CORE\|UNCROP\|24P_TIME`, 60 sites) | **Candidate B (`SyncRCCalc`: `CORE\|SYNCRCCALC\|24P_TIME`, 21 sites) — WINNER** |
| --- | --- | --- |
| Live `/dev/mem` apply | `60/60` (`OG_APPLY_OK`) | `21/21` (`OG_APPLY_OK`) |
| `drive_key` / `mode_idx` during REC | `0x44` / `0x0A` (Mode 10 active) | `0x44` / `0x0A` (Mode 10 active) |
| `.bss` `rt_t14[10]` (`0x04201748`/`7A8`) | `0x08E3` / `0x08E3` (`2275`, 24p lockstep) | `0x08E3` / `0x08E3` (`2275`, 24p lockstep) |
| `CamPig RSZ6K` (`0xF3011204..10`) | `in=2008x1336`, `crop=2008x1336`, **`out=2008x1336` (step mismatch)**, `h_step_q12=5089`, `v_step_q12=4590` | `in=2008x1336`, `crop=2008x1336`, **`out=1616x1192` (exact match: `2008/1616*4096=5089`, `1336/1192*4096=4590`)** |
| **`PA 0x044B02B9` (`Lost CAMOUT_V` latch)** | **TRIPPED `0x01`** (`0x044B02B8`: `0x00010000 -> 0x01010000 -> 0x01010100`) | **CLEAN `0x00`** (`0x00010000` before/during/after REC) |
| `Lost CAMOUT_V` serial log | `0` | `0` |
| LiveView during REC (`top35%` / `bot65%`) | `302,788 px` (`98.99%` / `98.33%`, zero tear) | `302,788 px` (`98.99%` / `98.33%`, zero tear) |
| Closed `C0001.MP4` | `4,197,521 B`, `1920x1080` H.264 High@L4.1 | `4,197,521 B`, `1920x1080` H.264 High@L4.1 |
| Receipt | `artifacts/tests/og-v3-qemu-gates/gate2b-cand-a-idt/gate_receipt.json` | `artifacts/tests/og-v3-qemu-gates/gate2b-cand-b-idt/gate_receipt.json` |

- **Decision:** Locked `OG_HD_M10_MASK = OG_GRP_HD_M10_CORE | OG_GRP_HD_SYNCRCCALC` (`21` sites with `OG_GRP_HD_M10_24P_TIME`, `17` without).

---

## 4. Unified `SMOD v2` + `SMNU` + `RLC1` Mod (`mods/opengate_v3/`, W3)

- Built in WSL2 via `mods/opengate_v3/build_v2_wsl.sh` (`-mthumb -mcpu=cortex-a5 -mno-unaligned-access -fpie -Os -Wall -Wextra -Werror`; zero forbidden ELF relocations, zero `memcpy`/`memset`/`__aeabi_*` helpers).
- **Packing (`pack_mod_v2`):** `code_bytes = 6,940`, `hooks = 1`, `submenu_items = 4` (6 rows with `< Back` + `Mod Status` on a single `1/1` page: `4K Gate`, `HD Gate`, `M10 Timing`, `MP4 3/2 DAR`), `size = 7,656 B`, **`reloc_words = 1`** (`ml_ret_tkhd_ser @ 0xb40 -> 0x0796BB31` on `8.2.6.0` / `0x0797AFB1` on `8.2.5.7` inside `libmpr.so`, zero false relocations via `--data-symbol OG_PATCHES --no-reloc 0x0800f04f`).
- **Fail-closed safety:** Verifies `ORIL` header (`ORIL_DATA_VA_EXP`, `ORIL_DATA_SZ_EXP`) and every target site (`width` 1/2/4, `optional` `.bss`) before any write via `O_RDWR | O_SYNC` single-page `mmap2` + `dsb` + readback; live tier switches (`ogv3_cfg`) restore the previous `applied_mask` to stock (`x == 0`) before applying the new mask; logs `OGV3_ON`, `OGV3_CFG`, `OGV3_OFF`, and `HOOK k ...` to `/tmp_bt/mods/opengate_v3.log`.

---

## 5. Unicorn & Full-System QEMU MLv2 E2E Verification (W4)

1. **Cortex-A5 Thumb-2 Unicorn Multi-Target E2E (`tests/test_opengate_v3.py`):**
   - **4/4 PASS** across both `8.2.6.0` (`28d857ac...`) and `8.2.5.7` (`8ce576a6...`) at relocated `libmpr.so` ASLR base `0x06D56000`:
     - Fail-closed bad-ORIL and 1-byte stock-mismatch aborts (zero writes).
     - Independent `dar_4k_active` / `dar_hd_active` gating (`5.1K Safe` leaves `3840x2160` untouched; `HD OFF` leaves `1920x1080` untouched).
     - Live tier switching (`HD -> 6K+HD -> 5.1K+HD -> OFF`) restores 100% byte-identical `av-cam.bin` on `OFF`.
     - Real `libmpr.so` `tkhd` serializer emits exact `3840x2560`, `1920x1280`, and untouched `0x0` audio/meta boxes, restoring `desc+0x60`.
     - `SMNU` and `RLC1` (`reloc_count == 1`) header checks.
2. **Full-System QEMU MLv2 `SMNU` + Live Tier Switch (`artifacts/tests/og-v3-verify/qemu_mlv2_panel_e2e_receipt.json`):**
   - Real `OpenGate.mod` (`28d857ac...`) loaded via `mlv2-ui-build-2` (`rear_panel.py`, `inputs-moddev-1`) passed in `1m19s`, `x=00000000` on every transition, `kit_final_state=STOCK`:
     - `OGV3_ON w=00000015 a=00000000 x=00000000 mask=00000034 dar4k=0 darhd=1 act=1` (21 HD sites)
     - `OGV3_CFG rw=00000015 w=000000c4 a=00000000 x=00000000 mask=00000035 dar4k=1 darhd=1 act=1` (restored 21, applied 196 6K+HD sites)
     - `OGV3_CFG rw=000000c4 w=00000019 a=00000000 x=00000000 mask=00000036 dar4k=0 darhd=1 act=1` (restored 196, applied 25 5.1K+HD sites, `dar4k=0`)
     - `OGV3_OFF w=00000019 a=00000000 x=00000000 mask=00000000 dar4k=0 darhd=0 act=0` (restored all 25 sites)
3. **Full-System QEMU MLv2 + Real `XAVC S HD` `C0001.MP4` E2E (`artifacts/tests/og-v3-verify/qemu_mlv2_movie_e2e_receipt.json`):**
   - Real `OpenGate.mod` (`28d857ac...`) installed via `mlv2_guard` (`MLV2_RESULT=0 changed=1`), enabled in Sony `Open Gate` `SMNU` (`4K Gate = OFF`, `HD Gate = M10 Full-FOV`, `Mod Status = ON`), switched to `XAVC S HD`, and recorded closed `PRIVATE/M4ROOT/CLIP/C0001.MP4` (`4,197,521 B`, `sha256=dca117f75e276aee3c1b523a28b1960166b8834aaf72e638ee38cfcfdb4513b8`):
     - `/tmp_bt/mods/opengate_v3.log`: `OGV3_ON w=00000015 ... mask=00000034 dar4k=0 darhd=1 act=1`, followed by `HOOK k act=1 w=07800000 h_in=04380000 h_out=05000000 r=00000000` (3x on real clip close).
     - `tkhd` Track 1: **`1920x1280`** (`0x07800000 x 0x05000000`); Track 2 (Audio) & Track 3 (Meta): `0x0` untouched.
     - `avc1` / SPS: `1920x1080` H.264 High@L4.1 (`profile_idc=100`, `level_idc=41`).
     - `ffprobe`: `codec_name=h264`, `width=1920`, `height=1080`, `sample_aspect_ratio=27:32`, **`display_aspect_ratio=3:2`**.
     - `Lost CAMOUT_V = 0`, `fatal_logs.passed = true`.

---

## 6. Guarded Test Kit Upgrade (W5)

- `tools/kits/opengate_a6400.py` upgraded from legacy `OpenGateA1.mod` to unified `OpenGate.mod` (`/tmp_bt/mods/OpenGate.mod`, `/tmp_bt/mods/opengate_v3.log`, `libmpr.so` `+0x827B24` `tkhd_ser_tramp` prologue `2de9f04fb7b004af4ff00008`).
- Parses `OGV3_ON`, `OGV3_CFG`, `OGV3_OFF`, and `HOOK k ...` (16.16 fixed-point decode); checks for stale legacy conflicts (`OpenGateA1.mod`, `OpenGateA2.mod`, `OpenGateA3.mod`, `OpenGate32.mod`, `OpenGateSensor.mod`); performs zero `/dev/mem` DRAM writes; supports optional read-only `ro_page` telemetry (`--ro-page`, `--ro-page-go`) gated by `tools.devmem_policy.classify(..., catching=True)` (`PA 0x044B02B9 == 0x00`, `PA 0x04200B64..0x04200B70`).
- **Verification:** `tools.kits.opengate_a6400 selftest` (`SimDriver`) exit `0` (`check: READY -> apply: STAGED -> verify: APPLIED -> putback: STOCK -> verify: STOCK -> export` + negative `MIXED` / bad SHA-256 / stale legacy mod / shifted hook / `tcp_debugd` without `OP_MEM` checks); `tests/test_opengate_a6400_kit.py`: **`40/40 PASS`**.

---

## 7. Limits, Assumptions, and Post-Swarm Physical Validation Ladder

- **Scope boundary:** All verification in E0894 is offline (static checks, Cortex-A5 Unicorn, full-system `sony-a6400` QEMU, and `SimDriver`). No physical `ILCE-6400` clip has been recorded with `OpenGate.mod` yet.
- **Supervised physical validation ladder (requires explicit user GO, strictly ascending risk, A/B stock vs patched clips, `PA 0x044B02B9 == 0x00`, `ffprobe`, and `OFF` + monotonic `/proc/uptime` check at each step):**
  1. **P1 — Preflight (`check`):** Confirm `VERDICT: READY`, `libmpr.so` `+0x827B24` stock bytes match, Mod Loader v2 active, zero stale legacy mods.
  2. **P2 — `HD M10 Full-FOV` (lowest risk, stock `FE[4]`):** Enable `HD Gate = M10 Full-FOV`, `4K Gate = OFF`; record 10s XAVC S HD 24p; confirm zero tear/blackout, taller 3:2 vertical FOV vs stock HD, `ffprobe` `1920x1080` with `DAR 3:2` (`tkhd 1920x1280`).
  3. **P3 — `4K 5.1K-Safe` (zero `FE` mutation, `FE <= 3445`):** Enable `4K Gate = 5.1K Safe`; record 10s XAVC S 4K 24p; confirm `PA 0x044B02B9 == 0x00`, stock `16:9` `tkhd` (`dar_4k_active = 0`), clean LiveView.
  4. **P4 — `4K 6K-FullGate` (`Patch B v2`, 176 sites + `S-Ele` NOP guard):** Enable `4K Gate = 6K Full-Gate`; record 10s XAVC S 4K 24p; confirm `PA 0x044B02B9 == 0x00`, zero bottom wrap-around, tallest 3:2 vertical FOV, `ffprobe` `3840x2160` with `DAR 3:2` (`tkhd 3840x2560`).
  5. **P5 — Clean teardown (`OFF` + `putback` + `export`):** Confirm `STATE=STOCK`, staged `/tmp_bt/mods/OpenGate.mod` removed, monotonic `/proc/uptime`, responsive debugger.
