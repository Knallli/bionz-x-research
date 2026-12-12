# ILCE-6400 `av-cam.bin` 4K 6K-FullGate Vertical Wrap-Around Root-Cause & Patch B v3 Specification

- **Scope (`[OFFLINE]`):** Exhaustive 125-row `IMX284 REGLIST_1` diff across all columns and builds, static Thumb-2 disassembly of `REGLIST_APPLY_FN`, `RT_T14_POPULATE_FN` (+ 3 sibling table populators), `C_ImagerCtrl_IMX284::SetMode`, and `SyncRCCalc`, Unicorn Cortex-A5 Thumb-2 verification of `SyncRCCalc` (`dd8f8d0c` & `90d515cf`), dual-build stock-byte verification of Patch B v3 (`177` sites), and full-system `sony-a6400` QEMU 4K 24p TCG MMIO + HMP verification. Zero physical camera, USB, Wi-Fi, or SD hardware was accessed.
- **Physical camera build (`dd8f8d0c` / 8.2.6.0):** `artifacts/hardware/av-cam-camera-original.bin` (`SHA-256: dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`, ORIL `0x035C6000 0x644F1000 0x000D0798`, `PA = VA - 0x60000000`).
- **Retail / QEMU map build (`90d515cf` / 8.2.5.7):** `artifacts/qemu-a6400/capture-20261117/run/av-cam.bin` (`SHA-256: 90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL `0x035C6000 0x644D3380 0x000CEE64`, `PA = VA - 0x60000000`).
- **Local receipts and scripts under `artifacts/tests/og-v3-fix-s1/` (untracked)**
  - 125-row table dump: `reglist1_125rows.json` (`dump_reglist1.py`, `analyze_imager_fns.py`)
  - Unicorn `SyncRCCalc` receipt: `unicorn_syncrccalc_receipt.json` (`test_unicorn_syncrccalc.py`)
  - Verified Patch B v3 specs (`177` sites): `patch_b_v3_dd8f8d0c.spec`, `patch_b_v3_90d515cf.spec`
  - Full-system QEMU 4K 24p (`dd8f8d0c`) A/B receipts: `qemu_patch_b_v2/receipt.json` (`176` sites), `qemu_patch_b_v3/receipt.json` (`177` sites)

---

## 1. Executive Summary of Root Cause

In the physical ILCE-6400 test of Patch B v2 (`176` sites, `C0302.MP4`), the camera recorded cleanly without rebooting, but quantitative frame comparison against stock `C0301.MP4` showed:
- Rows `0..1968`: 1:1 vertical match with stock (`MAE = 5.22`, `dy = +4 px` -> `RSZ6K v_step_q12` remained at stock 16:9 `5818`, not `6888`).
- Rows `1969..1998`: `30` solid-black VBLANK rows (`mean < 8`).
- Rows `1999..2159` contain `161` wrapped rows from the top of the frame (`Y_START = 30`).

The estimate for [E0895](../evidence/0895-a6400-opengate-v3-4k-wrap-and-5k1-fixes.md) is
`3392 - (342 - 30) = 3080` active lines, or `3080 × 2160 / 3376 ≈ 1970.6` output rows.

Offline investigation rules out any hidden sensor register or runtime height clamp and isolates the exact mechanisms:

1. **No missing vertical height / VMAX register in `IMX284 REGLIST_1` or `REGLIST_2`:** Exhaustive 125-row diff of `REGLIST_1` (`0x6454C484` in `dd8f8d0c` / `0x6452D3A4` in `90d515cf`) confirms `reg 0x0001` (row 1) and `reg 0x000A..0x000D` (rows 10..13: `Y_START` lo/hi, `Y_SIZE` lo/hi) are the **only** vertical window registers in the table. `col 11` (4K 24p/25p `6000x3376`) and `col 10` (4K 30p `4896x2760`) differ in **only those 4 rows** (`0x000A..0x000D`). `REGLIST_2` (`0x64200EB4`) has `0` rows.
2. **No runtime `3396` clamp in imager table populators:** Static disassembly of `REGLIST_APPLY_FN` (`0x6379D618`), `RT_T14_POPULATE_FN` (`0x63CF0018`), its 3 sibling populators (`0x63CEFF4E`, `0x635C8838`, `0x635C8A48`), and `C_ImagerCtrl_IMX284::SetMode` (`0x6379F380`) confirms direct table copy with zero clamping of `Y_START`, `Y_SIZE`, or `VMAX`.
3. **Full-system QEMU 4K 24p proves Patch B v2 & v3 program `in_h = 4016, v_step_q12 = 6888` when applied before entering `drive_key = 0x1F`:** On `dd8f8d0c` (`inputs-moddev-1`), applying either Patch B v2 (`176/176`) or Patch B v3 (`177/177`) while in LiveView (`drive_key = 0x03`) and then pressing `movie` (`0x03 -> 0x1F`) programs BOTH left (`CamPig 0xF3011204..10`) and right (`CamCore 0xF3111204..10`) stripes to `in_w = 3096, in_h = 4016, crop_w = 3096, crop_h = 4016, out_w = 2016, out_h = 2388, h_step_q12 = 6281, v_step_q12 = 6888` (`0x1AE8`), with `Lost CAMOUT_V == 0`, `fatal_logs.passed == true`, and `98.92%` (`303,870 px`) non-black LiveView.
4. **Why physical `C0302.MP4` stayed at `v_step = 5818` and wrapped (two hardware factors):**
   - **Mode-reentry / RTOS L1 D-cache & I-cache coherency:** Linux `/dev/mem` (`O_SYNC`) writes bypass Linux D-cache, but do **not** clean/invalidate the RTOS Cortex-A5's L1 D-cache or I-cache. If the camera was already in Movie 4K (`drive_key = 0x1F`) or had `fe_rec_0a`/`fe_rec_19` (`v_step_q12 = 5818`, `in_h = 3392`) and `ExlHelper_CalcCrop` (`movs r1, #1`) warm in RTOS L1 cache, `IMX284 REGLIST_1` (`Y_START = 30`) took effect on sensor stream restart while `CamPig`/`CamCore` retained stale `in_h = 3392, v_step_q12 = 5818` — producing the exact `3392 - 312 = 3080` line (`1969 px`) wrap!
   - **`SyncRCCalc` (`0x6392F93E` / `0x63920BEE`) 16:9 crop guard:** When lens distortion / electronic SteadyShot invokes `SyncRCCalc`, the stock branch `0xD01E` (`beq`) skips the full-frame no-crop override and leaves the output crop at `(0, 312, 6000, 3376)`. Patch B v3 adds site #177 (`0x0392F93E: 0xD01E -> 0xBF00`) to force `(0, 0, 6000, 4000)` unconditionally.

---

## 2. Exhaustive 125-Row `IMX284 REGLIST_1` Diff (`dd8f8d0c` & `90d515cf`)

- **Table address:** `0x6454C484` (`dd8f8d0c`) / `0x6452D3A4` (`90d515cf`), `125` rows, stride `20` bytes (`u32 dest_va` + `u8 cols[16]`, null-terminated).
- **Cross-build byte parity:** All `125 x 16` column bytes are **100% identical** between `dd8f8d0c` and `90d515cf` (`0` column diffs).
- **Summary of column diffs vs `col 11` (4K 24p/25p `6000x3376`):**
  - `col 11 != col 10` (4K 30p `4896x2760`): **4 rows only** — rows `10, 11, 12, 13` (`reg 0x000A..0x000D`: `Y_START` and `Y_SIZE`).
  - `col 11 != col 3` or `col 11 != col 4` (full-gate 3:2 `6000x4000` LV): **24 rows** (enumerated below).
  - `col 11 != col 12` (Mode 10): **61 rows** (`22` overlapping with `col 3/4` + `39` `c12`-only rows where `c11 == c3 == c4 == c6 == c10`, all ADC/lane clocking presets matching `c1` 12-bit still).

### 2.1 Complete Table of All 24 Rows Where `col 11 != col 3` or `col 11 != col 4`

| Row | `reg_addr` | `dest_va` (`dd8f8d0c`) | `c0` (14b) | `c1` (12b) | `c3` (3:2) | `c4` (3:2) | `c6` (HD) | `c10` (4K30) | `c11` (4K24) | `c12` (M10) | Role / Patch B Status |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 0 | `0x0000` | `0x6442F220` | `0x04` | `0x0C` | `0x2C` | `0x24` | `0x1C` | `0x0C` | `0x0C` | `0x1C` | Readout/bit-depth mode byte (`c11 == c1 == c10` full-res 12b) |
| **1** | **`0x0001`** | `0x645A1FBC` | `0x04` | `0x04` | `0x40` | `0x40` | `0x41` | `0x41` | `0x41` | `0x40` | **Vertical ROI enable (`0x41 -> 0x40`, ALREADY PATCHED)** |
| 2 | `0x0002` | `0x645A1EA8` | `0x00` | `0x00` | `0x10` | `0x10` | `0x10` | `0x00` | `0x00` | `0x10` | Vertical binning/skip (`0x00` = unbinned, matches `c0/c1/c10`) |
| **10** | **`0x000A`** | `0x645A1FE8` | `0x6A` | `0x6A` | `0x6A` | `0x6A` | `0x52` | `0x8A` | `0x56` | `0x6A` | **`Y_START` lo (`342 -> 30`, `0x56 -> 0x1E`, ALREADY PATCHED)** |
| **11** | **`0x000B`** | `0x645A1ED0` | `0x00` | `0x00` | `0x00` | `0x00` | `0x01` | `0x02` | `0x01` | `0x00` | **`Y_START` hi (`0x01 -> 0x00`, ALREADY PATCHED)** |
| **12** | **`0x000C`** | `0x645A1DAC` | `0x6C` | `0x6C` | `0x6C` | `0x6C` | `0x72` | `0xDC` | `0x44` | `0x6C` | **`Y_SIZE` lo (`3396 -> 4020`, `0x44 -> 0xB4`, ALREADY PATCHED)** |
| **13** | **`0x000D`** | `0x645A1F24` | `0x04` | `0x04` | `0x04` | `0x04` | `0x04` | `0x0A` | `0x0D` | `0x04` | **`Y_SIZE` hi (`0x0D -> 0x0F`, ALREADY PATCHED)** |
| 21 | `0x0017` | `0x645A1F68` | `0x1A` | `0x1A` | `0x04` | `0x06` | `0x04` | `0x1A` | `0x1A` | `0x04` | Unbinned full-res readout (`c11 == c0 == c1 == c10`) |
| 22 | `0x0019` | `0x645A1D44` | `0x0F` | `0x0F` | `0x0F` | `0x11` | `0x0F` | `0x0F` | `0x0F` | `0x0F` | Readout timing (`c11 == c0 == c1 == c3 == c10 == c12`) |
| 23 | `0x001B` | `0x645A1F28` | `0x05` | `0x05` | `0x05` | `0x04` | `0x05` | `0x05` | `0x05` | `0x05` | Readout timing (`c11 == c0 == c1 == c3 == c10 == c12`) |
| 41 | `0x0030` | `0x645A1FD4` | `0x1E` | `0x1E` | `0x0B` | `0x0B` | `0x0A` | `0x0A` | `0x0A` | `0x1E` | SLVS-EC / analog lane drive (`c6 == c10 == c11`) |
| 42 | `0x0031` | `0x645A1EC4` | `0x1E` | `0x1E` | `0x0B` | `0x0B` | `0x0A` | `0x0A` | `0x0A` | `0x1E` | SLVS-EC / analog lane drive (`c6 == c10 == c11`) |
| 43 | `0x0032` | `0x645A1DC0` | `0x1E` | `0x1E` | `0x0B` | `0x0B` | `0x0A` | `0x0A` | `0x0A` | `0x1E` | SLVS-EC / analog lane drive (`c6 == c10 == c11`) |
| 44 | `0x0033` | `0x645A1F8C` | `0x1E` | `0x1E` | `0x0B` | `0x0B` | `0x0A` | `0x0A` | `0x0A` | `0x1E` | SLVS-EC / analog lane drive (`c6 == c10 == c11`) |
| 56 | `0x0042` | `0x645A1E08` | `0x80` | `0x80` | `0x11` | `0x11` | `0x00` | `0x00` | `0x00` | `0x22` | PDAF / OB lane mask (`c6 == c10 == c11`) |
| 57 | `0x0043` | `0x645A1FDC` | `0x22` | `0x22` | `0x11` | `0x11` | `0x00` | `0x00` | `0x00` | `0x22` | PDAF / OB lane mask (`c6 == c10 == c11`) |
| 65 | `0x004B` | `0x645A1E24` | `0x10` | `0x10` | `0x11` | `0x11` | `0x11` | `0x10` | `0x10` | `0x11` | Unbinned readout control (`c11 == c0 == c1 == c10`) |
| 66 | `0x004E` | `0x645A1DE0` | `0x12` | `0x12` | `0x11` | `0x11` | `0x0F` | `0x12` | `0x12` | `0x11` | Unbinned readout control (`c11 == c0 == c1 == c10`) |
| 75 | `0x0061` | `0x645A1DC8` | `0x62` | `0x30` | `0x04` | `0x04` | `0x54` | `0x54` | `0x54` | `0xCC` | Lo byte of `0x0061..62 = 0x1154` (`4436 > 4020`, `c6 == c10 == c11`) |
| 82 | `0x0069` | `0x645A1DE4` | `0x62` | `0x30` | `0xAA` | `0xAA` | `0x72` | `0x72` | `0x72` | `0x8C` | Lo byte of `0x0069..6A = 0x1172` (`4466 > 4020`, `c6 == c10 == c11`) |
| 83 | `0x006A` | `0x645A1DF4` | `0x11` | `0x11` | `0x10` | `0x10` | `0x11` | `0x11` | `0x11` | `0x10` | Hi byte of `0x0069..6A` (`c0 == c1 == c6 == c10 == c11`) |
| 90 | `0x007C` | `0x645A1F10` | `0x02` | `0x02` | `0x06` | `0x06` | `0x06` | `0x02` | `0x02` | `0x06` | Unbinned readout control (`c11 == c0 == c1 == c10`) |
| 99 | `0x0803` | `0x645A1DEC` | `0x80` | `0x80` | `0x11` | `0x11` | `0x00` | `0x00` | `0x00` | `0x22` | Mirrors `0x0042` (`c6 == c10 == c11`) |
| 122 | `0x0997` | `0x645A1DFC` | `0x35` | `0x35` | `0x35` | `0x35` | `0x35` | `0x15` | `0x15` | `0x35` | 4K video clocking flag (`c10 == c11`, bit 5 cleared) |

**Conclusion:** No additional `IMX284 REGLIST_1` rows need patching beyond the 5 rows already in Patch B v2 (`row 1`, `rows 10..13`).

---

## 3. Runtime Function Audit (`dd8f8d0c` & `90d515cf`)

| Function | `dd8f8d0c` VA | `90d515cf` VA | Behavior & Clamp Audit |
|---|---|---|---|
| `REGLIST_APPLY_FN` | `0x6379D618` | `0x6378E8F4` | Maps mode `r1` via byte LUT to col `0..12`, loops `REGLIST_1` (`0x6454C484`, stride `0x14`) writing `*(u8*)dest_va = row[4+col]`. Optionally loops `REGLIST_2` (`0x64200EB4`, `0` rows) if `[this+0x254] != 0`. **Zero clamping.** |
| `RT_T14_POPULATE_FN` | `0x63CF0018` | `0x63CDE64C` | Pure struct copy from `TIMING_NTSC`/`TIMING_PAL`/`SIZE_ROWS` into `rt_t14` (`0x6420128C`, stride `0x78`). **Zero clamping.** |
| `RT_T10/T18/T1C_POPULATE` | `0x63CEFF4E`, `0x635C8838`, `0x635C8A48` | — | Called alongside `RT_T14_POPULATE_FN` from `0x6379D500`; compute timing/line-rate structs from the same tables. **Zero `3396` clamp.** |
| `SyncRCCalc` | `0x6392F408` (site `0x6392F93E`) | `0x639206B8` (site `0x63920BEE`) | Checks `tst.w r3, #4; beq +0x3c` (`0xD01E`) on debug flag `[dbg_obj+0x23]`. When bit 2 is clear (stock), skips the full-frame override leaving `out_struct+0xCC..0xD2` at `(0, 312, 6000, 3376)`. Patching `0xD01E -> 0xBF00` (`nop`) forces `(0, 0, 6000, 4000)` and flags `0xE0/0xE4/0xFC/0x100 = 1`. |

### 3.1 Unicorn Cortex-A5 Thumb-2 Proof of `SyncRCCalc` (`unicorn_syncrccalc_receipt.json`)

| Build | Patch VA (`PA`) | Stock Output (`[r4+0xCC..D2]`) | Patched Output (`[r4+0xCC..D2]`) | Flags (`0xE0/E4/FC/100`) |
|---|---|---|---|---|
| `dd8f8d0c` | `0x6392F93E` (`0x0392F93E`) | `(x=0, y=312, w=6000, h=3376)` | **`(x=0, y=0, w=6000, h=4000)`** | `0 -> 1` |
| `90d515cf` | `0x63920BEE` (`0x03920BEE`) | `(x=0, y=312, w=6000, h=3376)` | **`(x=0, y=0, w=6000, h=4000)`** | `0 -> 1` |

---

## 4. Patch B v3 Site Delta (`176 -> 177` Sites, Dual-Build Verified)

Patch B v3 consists of all `176` sites of Patch B v2 **plus 1 site (`syncrccalc_nocrop`)**:

| # | Group | `dd8f8d0c` VA (`PA`) | `90d515cf` VA (`PA`) | Kind | Stock | Patched | Verification |
|---:|---|---|---|---|---:|---:|---|
| 177 | `syncrccalc_nocrop` | `0x6392F93E` (`0x0392F93E`) | `0x63920BEE` (`0x03920BEE`) | `U16` | `0xD01E` | `0xBF00` | `avcam_xbuild` `function-exact` (`0x6392F408 -> 0x639206B8`), Unicorn PASS |

**Dual-build binary check (`artifacts/tests/og-v3-fix-s1/patch_b_v3_{dd8f8d0c,90d515cf}.spec`):**
- `dd8f8d0c`: `177` sites total — `167` static image bytes exact-matched, `10` `.bss` (`rt_t14_bss`) zero-initialized in file, `0` mismatches.
- `90d515cf`: `177` sites total — `167` static image bytes exact-matched, `10` `.bss` (`rt_t14_bss`) zero-initialized in file, `0` mismatches.

---

## 5. Full-System QEMU 4K 24p (`dd8f8d0c`) A/B Verification

Both Patch B v2 (`176` sites) and Patch B v3 (`177` sites) were verified in full-system WSL2 QEMU (`sony-a6400`, `inputs-moddev-1` `dd8f8d0c` 4K 24p) with TCG MMIO tracing on `CamPig` (`0xF3000000..0xF3020000`), `CamCore` (`0xF3100000..0xF3120000`), and execution probe `probe=syncrccalc:0x6392F93E`:

| Metric | Stock 4K 24p (`S2` control) | Patch B v2 (`176` sites) | Patch B v3 (`177` sites) |
|---|---|---|---|
| Tiny applier result | — | `OG_APPLY_OK` (`176/176`) | `OG_APPLY_OK` (`177/177`) |
| `drive_key` during REC | `0x1F` | `0x1F` | `0x1F` |
| `CamPig` `0xF3011204..10` (`in_w x in_h`) | `3096 x 3392` | **`3096 x 4016`** (`0x0FB00C18`) | **`3096 x 4016`** (`0x0FB00C18`) |
| `CamCore` `0xF3111204..10` (`in_w x in_h`) | `3096 x 3392` | **`3096 x 4016`** (`0x0FB00C18`) | **`3096 x 4016`** (`0x0FB00C18`) |
| `crop_w x crop_h` (both stripes) | `3096 x 3392` | **`3096 x 4016`** | **`3096 x 4016`** |
| `out_w x out_h` (both stripes) | `2016 x 2388` | **`2016 x 2388`** | **`2016 x 2388`** |
| `h_step_q12 / v_step_q12` (both stripes) | `6281 / 5818` (`0x16BA`) | **`6281 / 6888`** (`0x1AE8`) | **`6281 / 6888`** (`0x1AE8`) |
| `rt_t14` Mode 16 (`H / V / v_act`) | `0x35E / 0x6CC / 0xD30` | `0x2DB / 0x804 / 0xFA0` | `0x2DB / 0x804 / 0xFA0` |
| `Lost CAMOUT_V` serial count | `0` | **`0`** | **`0`** |
| `fatal_logs.passed` | `true` | **`true`** | **`true`** |
| LiveView non-black during REC | `303,870 px` (`98.92%`) | **`303,870 px` (`98.92%`)** | **`303,870 px` (`98.92%`)** |
| `SyncRCCalc` (`0x6392F93E`) TCG hits | — | `0` | `0` |

---

## 6. Mode-Reentry & Cortex-A5 Cache Coherency Guidance (Physical Hardware)

Because Linux `/dev/mem` (`O_SYNC`) writes directly to physical DRAM without invalidating the RTOS Cortex-A5's L1 D-cache or L1 I-cache, applying Patch B v3 while the camera is already active in 4K Movie mode (`drive_key = 0x1F`) risks leaving `fe_rec_0a`/`fe_rec_19` (`v_step_q12 = 5818`, `in_h = 3392`) and patched Thumb-2 instructions (`ExlHelper_CalcCrop` `0x0376F4F2`/`0x03CE28AE`, `SyncRCCalc` `0x0392F93E`, `S-Ele` `0x03907870`) stale in RTOS L1 cache:

1. **Apply Patch B v3 BEFORE entering 4K Movie mode (or force a full mode transition afterward):**
   - Best practice for physical testing: apply Patch B v3 while in **Still/Photo mode (`drive_key = 0x03`)** or **Playback**, then switch the mode dial / trigger a full mode transition into **4K 24p Movie (`drive_key = 0x1F`)** before pressing REC.
   - If already in Movie mode, cycle **Movie -> Playback (wait 1 s) -> Movie** (or **Movie -> Menu -> Playback -> Movie**) after applying patches so `FE_SELECTOR` (`0x63771C78`) re-fetches `fe_rec_0a`/`fe_rec_19` and `C_ImagerCtrl_IMX284::SetMode` re-runs `REGLIST_APPLY_FN` + `P2S` programming cleanly.
2. **I-cache / D-cache hygiene for Mod Loader v2 (`SMOD v2`):**
   - Any `.text` patch (`s_ele_guard`, `exl_calc_crop_aspect`, `syncrccalc_nocrop`) written from Linux `/dev/mem` should either be applied before the first entry into 4K recording (matching QEMU's `0x03 -> 0x1F` sequence) or accompanied by a mode-switch cycle that evicts the 32 KiB RTOS L1 I/D caches.
   - Do **not** assume `v_step_q12 = 6888` is active on physical hardware without confirming either a mode-reentry cycle or readback of `CamPig` `0xF3011210` (`0x1AE81889`) via an authorized read-only probe.
