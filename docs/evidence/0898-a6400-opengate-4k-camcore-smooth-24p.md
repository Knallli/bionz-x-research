# E0898 — ILCE-6400 Smooth 24p 4K Open Gate (`5.1K-Safe K1`): 1-Site Post-`RSZ6K` `SyncRCCalc` -> `RC0_H`/`RC1_H` 3:2 Crop (`0` `fe_rec` Bytes), Mode 15 / `RSZ6K` / `S-Ele` Audit, Rebuilt `OpenGate.mod` (`277` Sites), and Offline Unicorn + QEMU E2E

- **ID:** E0898
- **Date:** 2026-12-11
- **Scope (`[OFFLINE]`):** Zero physical camera, USB, Wi-Fi, or physical SD card access occurred in this record.
  1. **Offline K2 (`og-4k-mode15-and-rsz-audit.md`):** Conclusively ruled out `Mode 15` (`4K 30p`, `0x13`, `4896x2760`) and any pre-`RSZ6K` `DFE`/`Ifmt0`/`Stage 1–3` horizontal crop, and proved the exact `HD_sync < x_end` hardware invariant violation behind the 5-frame (`4.8 fps`) `S-Ele Refresh` stutter observed in physical `5.1K-Safe v2` (`C0327`/`C0329`) and `v3` (`C0333`).
  2. **Offline K1 (`og-4k-camcore-3to2-spec.md`):** Isolated a **1-site `U16` post-`RSZ6K` `SyncRCCalc` `tbb [pc, r3]` patch** (`0x0392F5AA` on `dd8f8d0c` / `0x0392085A` on `90d515cf`, `0x1612 -> 0x160C`) with **`0` bytes modified in `fe_rec_0a`/`fe_rec_19`**. Verified via Cortex-A5 Thumb-2 Unicorn across all 7 aspect switch cases (`0..6`) and full-system `sony-a6400` QEMU 4K 24p TCG MMIO tracing: `RSZ6K` and `CamCore` stay 100% bit-for-bit identical to stock, while downstream `RC0_H` (`0xF3883000`, `1924x2376`) and `RC1_H` (`0xF3983000`, `1916x2376`) automatically perform a centered `3:2` crop (`h_step_q12 = 3521`, `v_step_q12 = 5818`, `RC0_H h_start = 304.650391 px`, `RC1_H h_start = 14.557617 px` on `stripe_origin = 1944.0 px`) with **`0.0000000000 px` L/R seam error**, `Lost CAMOUT_V == 0`, and `98.92%` LiveView.
  3. **Offline K3 (`OpenGate.mod` rebuild, `OG_PATCH_COUNT = 277`):** Replaced the 44-site `fe_rec` `OG_GRP_4K_5K1` group in `src/a6400/avcam/og_patch_specs.py` with K1's 1-site `SyncRCCalc` `tbb[0]` patch, updated `compute_want_mask()` in `mods/opengate_v3/opengate_v3.c` to mask `OG_GRP_HD_SYNCRCCALC` OFF whenever `OG_GRP_4K_5K1` is active (while keeping `OG_GRP_HD_SYNCRCCALC` ON for `4K=OFF + HD=M10` and `4K=6K + HD=M10`), regenerated both C headers (`OG_PATCH_COUNT = 277`, `OG_PATCH_COUNT_4K_5K1 = 1`), and rebuilt both `OpenGate.mod` binaries (`8,464 B`, `code_bytes = 7,748`, `reloc_words = 1`, `submenu_items = 4`, `0` forbidden relocs, `0` `__aeabi_*`).
  4. **Offline K4 (Verification):** Updated `tests/test_opengate_v3.py`, passed **68/68** unit/Unicorn tests (`4.513s`) and `tools.kits.opengate_a6400 selftest` (exit `0`), and passed full-system QEMU Mod Loader v2 `SMNU` live tier switching (`artifacts/tests/og-v3-fix-k4/qemu_mlv2_panel_e2e_k4_receipt.json`, `1m27s`, `x = 0` on all 5 transitions, `mask = 0x96` for `5.1K Safe + HD M10`, `mask = 0x82` [`w = 3`] for `5.1K Safe + LCD`, and `STOCK` on `OFF`).

---

## 1. Inputs and Built Artifact Identities

| Item | Size (B) | SHA-256 |
| --- | ---: | --- |
| Captured `av-cam.bin` (`ILCE-6400` 2.00, `8.2.6.0`) | 16,803,048 | `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209` |
| Captured `libmpr.so` (`ILCE-6400` 2.00, `8.2.6.0`) | 12,665,872 | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` |
| Retail `av-cam.bin` (`ILCE-6400` 2.00, `8.2.5.7`) | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Retail `libmpr.so` (`ILCE-6400` 2.00, `8.2.5.7`) | 12,740,352 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Rebuilt `artifacts/tests/og-v3-8260/OpenGate.mod` (`ilce_6400`, `8.2.6.0`) | 8,464 | `a667caf9ff9874531e5aa47bb66c3896ca1524be3e9917c9ee1b76cfc4190fa7` |
| Rebuilt `artifacts/tests/og-v3-8257/OpenGate.mod` (`ilce_6400_8257`, `8.2.5.7`) | 8,464 | `0f4234a6e7973994ebf5d2eb7ede34789c6fa8f16500258fe26a964f6725fc91` |

---

## 2. Offline K2: Why `fe_rec` Must Stay 100% Stock (`Mode 15`, `RSZ6K`, and `S-Ele Refresh` Root Cause)

Full audit in [docs/avcam-map/og-4k-mode15-and-rsz-audit.md](../avcam-map/og-4k-mode15-and-rsz-audit.md); structured receipt in `artifacts/tests/og-v3-fix-k2/k2_audit_receipt.json`.

1. **Exact `S-Ele Refresh` (`4.8 fps`) root cause in v2 (`C0327`/`C0329`) and v3 (`C0333`):**
   - `Lost CAMOUT_V` (`0x63907D00` -> `0x63907B74` latch `*(uint8_t *)0x644B02B9 := 1`) directly invokes `0x639077DC` (`FW: S-Ele Refresh!`), resetting the sensor/pipeline on a 5-frame (`208 ms`, `23.98 / 5 = 4.8 fps`) cadence.
   - Both `5.1K-Safe v2` (Stage 3 `+0x00B00`: `RIGHT +0x00B38 = 753 > +0x00B34 = 660`, sync `372 px` past line end, `448 px` L/R skew) and `5.1K-Safe v3` (Stage 2 `+0x00900`: `RIGHT +0x00938 = 1567` and `+0x0093C = 1549 > +0x00934 = 1353`, sync `428/392 px` past line end, `392 px` L/R skew) violated the identical `HD_sync < x_end` hardware invariant one stage apart when shrinking `in_w` from `3096` to `2624`.
   - Keeping `fe_rec_0a` / `fe_rec_19` (`Stage 1–3` and `RSZ6K` `in_w = 3096`) 100% stock preserves Sony's verified `CAMOUT_V` timing and prevents `S-Ele Refresh` (as already proved physically by `C0328.MP4`: `48/48` unique frames @ `23.98 fps`).
2. **`RSZ6K` (`+0x11200..+0x1121C`) cannot crop horizontally without shrinking `in_w`:**
   - Disassembly of `0x6375F1AC`/`0x6375F1CC` (`dd8f8d0c: 0x6376DEC4/0x6376DEE4`) confirms there is no integer `x_start` register; hardware `+0x11218` (`h_phase_q12`) is strictly 16-bit (`[15:0]`, Q4.12, `max 15.999756 px`), confirmed physically by `C0328.MP4` (`RIGHT 0x0000E7D8` worked; `LEFT 0x001D4000` discarded bits `[31:16]`, wrapping to `0x4000 = 4.0 px`).
3. **`Mode 15` (`4K 30p`, `0x13`, `4896x2760`) & pre-`RSZ6K` `DFE`/`Ifmt0` ruled out:**
   - `Mode 15` is conclusively dual-stripe (`Ch = 2`, `L = 2744`, `R = 2736`, `0/0x540` diffs across both builds); a `3:2` crop (`4140x2760`) overflows 16-bit `+0x11218` on both `LEFT` (`+378 px = 0x0017A000`) and `RIGHT` (`+41.11 px = 0x000291C0`), while sacrificing `-33.2%` sensor area (`11.43 MP` vs `17.10 MP`).
   - `DFE Ifmt0/1` (`0xFC0A13xx..1Exx`) frames the single full `6080 px` line; `CamPig +0x00300` (`fe+0x108..+0x140`) is not executed in 4K 24p (`0` MMIO writes in `qemu-stock-4k24p/trace.jsonl`); and `Stage 1 (+0x00400)` has only `64 px` margin (`3232 -> 3168`).

---

## 3. Offline K1: 1-Site Post-`RSZ6K` `SyncRCCalc` -> `RC0_H`/`RC1_H` 3:2 Crop

Full specification in [docs/avcam-map/og-4k-camcore-3to2-spec.md](../avcam-map/og-4k-camcore-3to2-spec.md); receipts in `artifacts/tests/og-v3-fix-k1/`.

- **Single fail-closed patch site (`2 bytes` total, `0` bytes in `fe_rec_0a`/`fe_rec_19`):**
  - `dd8f8d0c` (`8.2.6.0`): `U16 PA 0x0392F5AA` (`VA 0x6392F5AA`, `SyncRCCalc` `0x6392F408`): `0x1612 -> 0x160C` (`tbb [pc, r3]` entry `0` [`16:9`] redirected to entry `2` [`3:2`]).
  - `90d515cf` (`8.2.5.7`): `U16 PA 0x0392085A` (`VA 0x6392085A`, `SyncRCCalc` `0x639206B8`): `0x1612 -> 0x160C`.
  - Bidirectional `qemu_opengate_runner translate-spec`: `function-exact` (`1/1`) both ways, `0` page crossings, `0` overlap with all unified table entries.
- **Unicorn Cortex-A5 Thumb-2 proof (`artifacts/tests/og-v3-fix-k1/unicorn_syncrc_tbb_receipt.json`):**
  - PASS on both `dd8f8d0c` and `90d515cf`: case `0` (`16:9`) switches `(out_enum=1, 16:9) -> (out_enum=2, 3:2)`; cases `1..6` (`4:3`, `3:2`, `16:6`, `1:1`, `15:9`, `17:9`) remain 100% unchanged.
- **Full-system QEMU 4K 24p TCG MMIO proof (`qemu-stock-rc-full` vs `qemu-tbb-test` on `90d515cf`):**
  - `RSZ6K` (`0xF3011200..1C`, `0xF3111200..1C`) and `CamCore +0x150CC..D8`: **100% bit-for-bit identical to stock** (`3096x3392 -> 2016x2388`, `h_step = 6281`, `v_step = 5818`, `h_phase = 0 / 0x3F38`).
  - `Still 3:2 LV (before_rec)`: **100% bit-for-bit identical to stock** (`x = 0.167, w = 1599.665, h = 800.0`).
  - `syncrc_out_cc` (`during_rec` & `after_rec` 4K 24p): stock `(x = 0.0, y = 0.389, w = 3912.0, h = 2375.22)` -> patched **`(x = 304.650, y = 0.0, w = 3301.832, h = 2376.000)`** (`LV == REC`).
  - `RC0_H` (`0xF3883000`, `1924x2376`) & `RC1_H` (`0xF3983000`, `1916x2376`, total `3840x2376`):
    - `h_step_q12` (`+0x3018`): stock `4172` (`0x104C`) -> patched **`3521`** (`0x0DC1`, ratio `0.84396` vs exact `27/32 = 0.84375`).
    - `v_step_q12` (`+0x301C`): **`5818`** (`0x16BA`, `1.0000x` stock vertical).
    - `RC0_H h_start_q12` (`+0x3020`, 32-bit HW register): `0x0 -> 0x00130A68` (`304.650391 px`).
    - `RC1_H h_start_q12` (`+0x3020`) on `stripe_origin = 1944.0 px` (`+0x3034`): `0xFB30 -> 0x0000E8EC` (`14.557617 px`).
    - **Exact L/R seam:** `304.650390625 + 1924 * 3521 / 4096 = 1958.5576171875 px == 1944.0 + 14.5576171875 px` (**`0.0000000000 px` seam error**).
    - Effective sensor FOV: `5062.8 x 3376` (`17.09 MP`, `1.4996:1` exact `3:2`, squeezed into `3840x2160` + `tkhd 3840x2560`).
  - `Lost CAMOUT_V == 0`, `fatal_logs.passed == true`, LiveView `during_rec = 98.92%` (`303,870 / 307,200`).

---

## 4. Offline K3: `OpenGate.mod` Integration & `OG_GRP_HD_SYNCRCCALC` Masking

- **Why `OG_GRP_HD_SYNCRCCALC` MUST be masked OFF when `OG_GRP_4K_5K1` is active:**
  - `OG_GRP_HD_SYNCRCCALC` (`PA 0x0392F93E` / `0x03920BEE`: `0xD01E -> 0xBF00`) executes **after** `SyncRCCalc`'s `0x639438D4` crop calculation and overwrites `[r4+0xCC..0xD2]` with full `(0, 0, 3912, 2376)`, which would defeat K1's `3:2` crop if left enabled alongside `OG_GRP_4K_5K1`.
  - In `mods/opengate_v3/opengate_v3.c`, `compute_want_mask()` clears `OG_GRP_HD_SYNCRCCALC` whenever `OG_GRP_4K_5K1` is set (`if (mask & OG_GRP_4K_5K1) mask &= ~OG_GRP_HD_SYNCRCCALC;`), while keeping `OG_GRP_HD_SYNCRCCALC` active when `4K Gate == OFF` or `4K Gate == 6K Full-Gate` with `HD Gate == M10`. Because HD M10 (`1996x1332`) is natively `3:2`, K1's `SyncRCCalc` `tbb[0]` redirect (`16:9 -> 3:2`) also keeps HD M10 100% uncropped without needing `0x0392F93E`.
- **Rebuilt tables & `SMOD v2` binaries (`OG_PATCH_COUNT = 277`, `OG_PATCH_COUNT_4K_5K1 = 1`):**
  - Group counts across both `ilce_6400` (`dd8f8d0c`) and `ilce_6400_8257` (`90d515cf`): `4K_6K = 209`, `4K_5K1 = 1`, `HD_M10_CORE = 16`, `HD_M10_UNCROP = 40`, `HD_M10_24P_TIME = 4`, `HD_SYNCRCCALC = 1`, `HD_M10_25P_TIME = 8`, `LCD_DESQUEEZE = 2` (total `277`, `0` FE bytes in `4K_5K1`, `0` overlap).
  - `artifacts/tests/og-v3-8260/OpenGate.mod`: `8,464 B` (`code_bytes = 7,748`, `reloc_words = 1` `ml_ret_tkhd_ser @ 0xbb8 -> 0x0796BB31`, `submenu_items = 4`), SHA-256 `a667caf9ff9874531e5aa47bb66c3896ca1524be3e9917c9ee1b76cfc4190fa7`.
  - `artifacts/tests/og-v3-8257/OpenGate.mod`: `8,464 B` (`code_bytes = 7,748`, `reloc_words = 1` `ml_ret_tkhd_ser @ 0xbb8 -> 0x0797AFB1`, `submenu_items = 4`), SHA-256 `0f4234a6e7973994ebf5d2eb7ede34789c6fa8f16500258fe26a964f6725fc91`.

---

## 5. Offline K4: Unit, Unicorn, Kit, and Full-System QEMU MLv2 `SMNU` E2E Verification

1. **Unit & Cortex-A5 Thumb-2 Unicorn suite (`68/68 PASS` in `4.513s`):**
   - Command: `$env:PYTHONPATH = "$PWD;$PWD\src;$PWD\venv\Lib\site-packages"; C:\Python314\python.exe -m unittest tests.test_opengate_v3 tests.test_opengate_a6400_kit tests.test_og_table_codegen tests.test_og_patch_specs tests.test_qemu_opengate_runner -v`
   - Verified for both `ilce_6400_8260` (`dd8f8d0c`, `0x0392F5AA`) and `ilce_6400_8257` (`90d515cf`, `0x0392085A`) at relocated ASLR `libmpr.so` base `0x06D56000`: `OG_PATCH_COUNT == 277`, `OG_GRP_4K_5K1 == 1` (`U16 0x1612 -> 0x160C`), `OG_GRP_HD_SYNCRCCALC` suppressed when `4K=5.1K + HD=M10` (`mask = 0x96` with 24p, `0x86` with 30p) and active when `4K=OFF + HD=M10` (`mask = 0xb4`), `dar_4k_active = 1` (`tkhd 3840x2560`), fail-closed ORIL/mismatch rejection, populated `.bss` live tier switching, and 100% byte-identical `OFF` restore.
2. **Guarded kit `selftest` (`SimDriver`):**
   - Command: `$env:PYTHONPATH = "$PWD;$PWD\src;$PWD\venv\Lib\site-packages"; C:\Python314\python.exe -m tools.kits.opengate_a6400 selftest` — exit `0` (`READY -> STAGED -> APPLIED -> STOCK -> export` + negative checks).
3. **Full-system QEMU MLv2 `SMNU` Live Tier Switching (`artifacts/tests/og-v3-fix-k4/qemu_mlv2_panel_e2e_k4_receipt.json`, `1m27s`, `PASS`):**
   - Command: `wsl -e bash -c "cd '/mnt/c/Users/Administrator/Desktop/a6400 project' && python3 -u artifacts/tests/og-v3-fix-k4/run_mlv2_panel_e2e_k4.py"`
   - Loaded rebuilt `artifacts/tests/og-v3-8260/OpenGate.mod` (`a667caf9...`) against `inputs-moddev-1` (`dd8f8d0c...`, matching E0894/E0897 runner) via `mlv2-ui-build-2` (`SMNU` rendered with 4 items, `x = 0` on every transition):
     - `OGV3_ON w=00000017 a=00000000 x=00000000 mask=000000b4 dar4k=0 darhd=1 act=1` (`23` sites = `16` HD M10 + `1` `HD_SYNCRCCALC` + `4` 24p + `2` LCD)
     - `OGV3_CFG rw=00000017 w=000000e6 a=00000000 x=00000000 mask=000000b5 dar4k=1 darhd=1 act=1` (restored `23`, applied `230` sites = `209` 6K v4 + `19` non-overlapping HD + `2` LCD)
     - `OGV3_CFG rw=000000e6 w=00000017 a=00000000 x=00000000 mask=00000096 dar4k=1 darhd=1 act=1` (restored `230`, applied **`23`** sites = `1` `4K_5K1` [`0x0392F5AA`] + `16` HD M10 + `4` 24p + `2` LCD; `OG_GRP_HD_SYNCRCCALC` bit `0x20` masked OFF!)
     - `OGV3_CFG rw=00000017 w=00000003 a=00000000 x=00000000 mask=00000082 dar4k=1 darhd=0 act=1` (restored `23`, applied **`3`** sites = `1` `4K_5K1` [`0x0392F5AA`] + `2` LCD)
     - `OGV3_OFF w=00000003 a=00000000 x=00000000 mask=00000000 dar4k=0 darhd=0 act=0` (restored all `3`, `kit_final_state = STOCK`)
   - Note: `90d515cf` (`8.2.5.7`, `0x0392085A`) is verified both by K1's full-system QEMU 4K 24p TCG MMIO run (`qemu-tbb-test`) and by `tests/test_opengate_v3.py` Cortex-A5 Unicorn E2E on `artifacts/tests/og-v3-8257/OpenGate.mod` (`0f4234a6...`).

---

## 6. Limits and Next Boundary

- **Supervised physical 2.5s motion test on `ILCE-6400` (`8.2.6.0`) pending explicit user GO:** Deploy rebuilt `artifacts/tests/og-v3-8260/OpenGate.mod` (`a667caf9...`, `277` sites) under explicit user GO and record a 2.5s panning/motion 4K 24p clip with `4K Gate = 5.1K Safe` to confirm on silicon: (1) `>= 58/60` unique frames @ `23.98 fps` (zero `S-Ele Refresh` stutter), (2) `0` visible center seam across panning motion, (3) exact `3:2` framing (`3840x2160` + `tkhd 3840x2560`), and (4) clean `OFF -> STOCK` restore.
