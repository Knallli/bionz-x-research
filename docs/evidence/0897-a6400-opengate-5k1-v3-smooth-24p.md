# E0897 — ILCE-6400 OpenGate `5.1K-Safe v3` Zero-Stutter 24p: Physical Stutter Isolation (`C0327`–`C0329`), 4-Stage `CamPig` Stage-2 Crop Root Cause (`44` Sites), Rebuilt `OpenGate.mod` (`315` Sites), and Offline Unicorn + QEMU MLv2 E2E

- **ID:** E0897
- **Date:** 2026-12-11
- **Scope:**
  1. **Physical `ILCE-6400` 2.00 (`8.2.6.0`, `dd8f8d0c...` / `bb31351c...`) 5.1K-Safe stutter root-cause isolation (`C0327.MP4` -> `C0328.MP4` -> `C0329.MP4`):**
     - **`C0327.MP4` (`5.1K-Safe v2`, 28 sites):** Produced a seamless centered 3:2 4K image (`5064x3376 -> 3840x2160`, `tkhd 3840x2560`), but exhibited an exact 5-frame cadence stutter (`23.98 / 5 = 4.8 fps`, `~208 ms` = `S-Ele Refresh` watchdog cadence).
     - **Variant 1 (`5k1_v3_cand1_rszonly.spec`, 5 sites -> `C0328.MP4`):** Patching only `RSZ6K` `h_step = 5301` + `h_phase` (`0x1D4000` L / `0xE7D8` R) + `S-Ele` guard while keeping `in_w = 3096` and Stage 3 `+0x00B30/+0x00B34` stock yielded **`48/48` unique frames at `23.98 fps`** (`MAE = 0.485..12.189` across all 47 consecutive frame pairs, monotonic uptime `1247.16 -> 1376.35`, `5/5` apply/restore) with a visible center seam — proving `RSZ6K` `h_step`/`h_phase` does **not** cause the stutter.
     - **Variant 2 (`5k1_v3_cand2_b30_rsz.spec`, 12 sites -> `C0329.MP4`):** Adding v2's `+0x00B30/+0x00B34` horizontal crop (`[117..772]` L / `[5..660]` R) and `RSZ6K in_w/crop_w = 2624` immediately eliminated the seam (`0` seam) and reproduced the stutter (`MAE = 0.032..0.364`, monotonic uptime `1396.27 -> 1434.69`, `12/12` apply/restore), isolating the stutter to cropping inside Stage 3 `+0x00B00`.
  2. **Offline H1 (`5.1K-Safe v3`, `44` sites):** Full `0x540`-byte `fe_rec` differential analysis across all 16 Sony stock records (`4K 24p`, `4K 30p`, dual-stripe `0x0E`/`0x11`) plus static Thumb-2 disassembly of the `0x00B00` (`0x63CD108C`), `0x00800`/`RSZ6K` (`0x6375F1CC`), and `0x00900` (`0x635C8080`) packers proved the exact 4-stage pre-`CamCore` horizontal pipeline and showed why v2 broke `+0x00B00` (`RIGHT +0x00B38 = 753 > +0x00B34 = 660` sync 372 px past line end + 448 px L/R skew). Moving the `3168 -> 2632` crop upstream to Stage 2 (`+0x00930/+0x00934`) restores 100% of Sony's Stage 3 (`+0x00B00`: `2632 -> 2624`, stock `x_start = 0/2`, `B38 = 635 < 655/657`) and Stage 4 (`RSZ6K`: `2624 -> 2016`, `h_step = 5301`, `h_phase = 0/10200`) invariants (`44/44` stock-verified on both builds, bidirectional round-trip identical, full-system QEMU 4K 24p TCG MMIO proved with `Lost CAMOUT_V = 0`, `fatal_logs.passed = true`; [og-5k1-hcrop-spec.md](../avcam-map/og-5k1-hcrop-spec.md)).
  3. **Offline H2 (`OpenGate.mod` rebuild, `OG_PATCH_COUNT = 315`):** Integrated the 44-site `5.1K-Safe v3` spec into `src/a6400/avcam/og_patch_specs.py` (`44/44` exact parity with H1 `.spec`, `0` overlap with `OG_GRP_4K_6K` or `OG_GRP_HD_*`), regenerated `mods/opengate_v3/generated_tables_ilce_6400{,_8257}.h` (`OG_PATCH_COUNT = 315`, `OG_PATCH_COUNT_4K_5K1 = 44`), and rebuilt both `OpenGate.mod` targets (`9,064 B`, `code_bytes = 8,348`, `reloc_words = 1`, `submenu_items = 4`, `0` forbidden relocs, `0` `__aeabi_*`).
  4. **Offline H3 (Verification):** Updated `tests/test_opengate_v3.py` (`68/68` unit/Unicorn tests PASS + `tools.kits.opengate_a6400 selftest` PASS) and re-ran full-system QEMU Mod Loader v2 `SMNU` E2E on rebuilt `OpenGate.mod` (`29960aa3...`), confirming `HD M10+LCD (0x17 = 23)` -> `6K v4+HD+LCD (0xe6 = 230)` -> `5.1K-Safe v3+HD+LCD (0x42 = 66)` -> `OFF STOCK` with `x=0` on every transition.
  5. **Strict offline boundary for H1–H3:** Zero physical camera, USB, Wi-Fi, or physical SD card access during H1–H3 analysis, builds, or verification.

---

## 1. Inputs and Built Artifact Identities

| Item | Size (B) | SHA-256 |
| --- | ---: | --- |
| Captured `av-cam.bin` (`ILCE-6400` 2.00, `8.2.6.0`) | 16,803,048 | `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209` |
| Captured `libmpr.so` (`ILCE-6400` 2.00, `8.2.6.0`) | 12,665,872 | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` |
| Retail `av-cam.bin` (`ILCE-6400` 2.00, `8.2.5.7`) | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Retail `libmpr.so` (`ILCE-6400` 2.00, `8.2.5.7`) | 12,740,352 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Rebuilt `artifacts/tests/og-v3-8260/OpenGate.mod` (`ilce_6400`, `8.2.6.0`) | 9,064 | `29960aa3dbd0ee775d0c768b5375dbb1a62fa1ad011e9bf1ca01480b1aa404dc` |
| Rebuilt `artifacts/tests/og-v3-8257/OpenGate.mod` (`ilce_6400_8257`, `8.2.5.7`) | 9,064 | `099ad0ae368e81bb6b71eb21ba773e2443a86daf138fcb588e1edb425171cf91` |

---

## 2. Physical `ILCE-6400` (`8.2.6.0`) Stutter Isolation Receipts

| Run | Spec / Sites | Clip | Result | Uptime / Restore Receipt |
| --- | --- | --- | --- | --- |
| Baseline `5.1K-Safe v2` | 28 sites (`OpenGate.mod` v4) | `C0327.MP4` (`artifacts/tests/og-v3-phys/latest_5k1/`) | Seamless centered 3:2 4K (`3840x2160`, `tkhd 3840x2560`), but **5-frame cadence stutter** (`23.98 / 5 = 4.8 fps`, `~208 ms` `S-Ele Refresh` watchdog) | Menu-recorded on physical `8.2.6.0` |
| **Variant 1** (`RSZ6K` only) | `5k1_v3_cand1_rszonly.spec` (5 sites: `h_step = 5301`, `h_phase = 0x1D4000 / 0xE7D8`, `S-Ele` guard; stock `in_w = 3096` & `+0x00B30/+0x00B34`) | `C0328.MP4` (`artifacts/tests/og-v3-phys/5k1_v3_cand1/summary.json`) | **`48/48` unique frames @ `23.98 fps`** (`MAE = 0.485..12.189`, zero stutter), visible center seam — proved `RSZ6K` `h_step`/`h_phase` does not cause the stutter | `STATE=STOCK -> APPLIED (5/5) -> STOCK (5/5)`, monotonic `1247.16 -> 1376.35` |
| **Variant 2** (`+0x00B30/+0x00B34` + `RSZ6K`) | `5k1_v3_cand2_b30_rsz.spec` (12 sites: v2 `+0x00B30/+0x00B34` `[117..772]` L / `[5..660]` R + `RSZ6K in_w/crop_w = 2624`) | `C0329.MP4` (`artifacts/tests/og-v3-phys/5k1_v3_cand2/summary.json`) | **0 seam**, immediately reproduced low-MAE / 5-frame stutter (`MAE = 0.032..0.364`) — pinned the stutter directly to cropping inside Stage 3 `+0x00B00` | `STATE=STOCK -> APPLIED (12/12) -> STOCK (12/12)`, monotonic `1396.27 -> 1434.69` |

---

## 3. Offline H1: 4-Stage `CamPig` Pipeline Root Cause & `5.1K-Safe v3` (`44` Sites)

Full specification in [docs/avcam-map/og-5k1-hcrop-spec.md](../avcam-map/og-5k1-hcrop-spec.md); receipts in `artifacts/tests/og-v3-fix-h1/`.

1. **Exact 4-stage pre-`CamCore` horizontal pipeline in 4K 24p** (proven by diffing all `0x540` bytes across all 16 Sony stock `fe_rec` records and disassembling packers `0x63CD108C` [`+0x00B00`], `0x6375F1CC` [`+0x00800`/`RSZ6K`], and `0x635C8080` [`+0x00900`]):
   - **Stage 1 (`+0x00400`):** `3232 -> 3168` px/stripe (stock).
   - **Stage 2 (`+0x00900` / `+0x12000`):** input registers (`+0x920/+0x92C = 1583`, `+0x938/+0x93C`, `+0x12070 = 3168/4752`) are **upstream** of crop and MUST stay `3168` (`1583`). Stock crops `+0x930/+0x934` (`[0..1551]` L / `[32..1583]` R) -> `3104` px.
   - **Stage 3 (`+0x00B00`):** stock input `3104` (`+0xB20/+0xB2C = 775`, `+0xB80 = 3104`, `+0xB38 = 753 = 775 - 22`), crops `+0xB30/+0xB34` (`[0..773]` L / `[2..775]` R) -> `3096` px.
   - **Stage 4 (`+0x00800/+0x11200 RSZ6K`):** `3096 -> 2016` px (`h_step = 6281`).
2. **Why v2 stuttered:** v2 left Stage 2 and Stage 3's input/sync registers at `3104` (`775`/`753`) and forced a 468-px crop inside `+0xB30/+0xB34`, placing RIGHT `+0xB38 = 753 > +0xB34 = 660` (HD/VD sync 93 quads / 372 px past the cropped line end) and introducing a 448-px L/R skew (`B30 = 117` L vs `5` R) in `+0x00B00`.
3. **v3 fix (`44` sites = 20 `fe_rec_0a` + 21 `fe_rec_19` + 2 `ExlHelper_CalcCrop` + 1 `S-Ele` guard):**
   - Crop `3168 -> 2632` in Stage 2 (`+0x930/+0x934`: L=`[234..1549]`, R=`[38..1353]`), keeping Stage 2 input registers (`1583`/`3168`) 100% stock.
   - Run Stage 3 (`+0x00B00`) at `2632 -> 2624` with **100% stock `x_start` (`L=0, R=2`)**, `x_end = 655` (L) / `657` (R), `+0xB20/+0xB2C = 657`, `+0xB80 = 2632`, and exact `+0xB38 = 657 - 22 = 635` (`635 < 655/657`).
   - Run Stage 4 (`RSZ6K`) at `2624 -> 2016` (`h_step = 5301`, `h_phase = 0` L / `10200 = 0x27D8` R, stock vertical `in_h = 3392`, `v_step = 5818`, `0.000000 px` seam error at `out_x = 1912`).
   - Delta vs v2 (`28` sites): removed `+0x3C6` (2 sites restored to stock `0`/`2`), updated `+0x3CA` (`655`/`657`), and added 18 new horizontal sites (9 per stripe: `+0x080`, `+0x088`, `+0x090`, `+0x226`, `+0x22A`, `+0x3BA`, `+0x3C2`, `+0x3CE`, `+0x3E0`).
   - Zero overlap with `OG_GRP_4K_6K` (`FE_ALL_OFFSETS`) or `OG_GRP_HD_*`; `44/44` bidirectional round-trip identical across `dd8f8d0c` and `90d515cf`.
4. **Full-system QEMU 4K 24p TCG MMIO proof (`artifacts/tests/og-v3-fix-h1/qemu-5k1-v3/gate_receipt.json`):**
   - `OG_APPLY_OK applied=0x2c skipped=0x0` (`44/44`), active `drive_key = 0x1F` / `mode_idx = 16` (4K 24p).
   - Stage 2: L/R `+0x920/92C = 1583`, `+0x12070 = 3168/4752` (stock); L `+0x930/934 = [234..1549]`, R `[38..1353]` (`w = 2632`).
   - Stage 3: L/R `+0xB20/B2C/B38/B80 = 657/657/635/2632` (0 stale `3104/775/753`); L `+0xB30/B34 = [0..655]`, R `[2..657]` (`w = 2624`).
   - Stage 4: L/R `RSZ6K = 2624x3392 -> 2016x2388`, `h_step/v_step = 5301/5818`, `h_phase = 0` (L) / `10200` (R), `output_aspect = 0` (`3:2`).
   - `Lost CAMOUT_V = 0`, `fatal_logs.passed = true`, LiveView `during_rec = 303,870 px (98.92%)`, `after_rec = 306,960 px (99.92%)`.

---

## 4. Offline H2: Rebuilt `OpenGate.mod` (`OG_PATCH_COUNT = 315`, `4K_5K1 = 44`)

- Updated `src/a6400/avcam/og_patch_specs.py` (`TIER2_5K1_FE_0A_HCROP_SITES` 19 + `TIER2_5K1_FE_19_HCROP_SITES` 20 -> `build_tier2_5k1_safe_spec()` = **44 sites**, `SPEC_PARITY_OK: 44/44` exact match with H1 `og_5k1_v3_dd8f8d0c.spec`).
- Regenerated `mods/opengate_v3/generated_tables_ilce_6400.h` and `mods/opengate_v3/generated_tables_ilce_6400_8257.h`:
  - **`OG_PATCH_COUNT = 315`** (was `299`), **`OG_PATCH_COUNT_4K_5K1 = 44`** (was `28`), all other group counts unchanged (`4K_6K = 209`, `HD_M10_CORE = 16`, `HD_M10_UNCROP = 40`, `HD_M10_24P_TIME = 4`, `HD_SYNCRCCALC = 1`, `HD_M10_25P_TIME = 8`, `LCD_DESQUEEZE = 2`).
- Rebuilt both targets in WSL2 (`build_v2_wsl.sh`, `reloc_words = 1`, `submenu_items = 4`, `0` forbidden relocs, `0` `__aeabi_*`):
  - `artifacts/tests/og-v3-8260/OpenGate.mod`: `9,064 B` (`code_bytes = 8,348`, `ml_ret_tkhd_ser @ 0xbb0 -> 0x0796BB31`), SHA-256 `29960aa3dbd0ee775d0c768b5375dbb1a62fa1ad011e9bf1ca01480b1aa404dc`.
  - `artifacts/tests/og-v3-8257/OpenGate.mod`: `9,064 B` (`code_bytes = 8,348`, `ml_ret_tkhd_ser @ 0xbb0 -> 0x0797AFB1`), SHA-256 `099ad0ae368e81bb6b71eb21ba773e2443a86daf138fcb588e1edb425171cf91`.

---

## 5. Offline H3: Unicorn, Kit, and Full-System QEMU MLv2 `SMNU` E2E Verification

1. **Unit & Unicorn test suite (`68/68 PASS` in `4.763s`):**
   - Command: `PYTHONPATH=.\src;.\venv\Lib\site-packages C:\Python314\python.exe -m unittest tests.test_opengate_v3 tests.test_opengate_a6400_kit tests.test_og_table_codegen tests.test_og_patch_specs tests.test_qemu_opengate_runner -v`
   - Covers `OG_PATCH_COUNT == 315` (`4K_6K = 209`, `4K_5K1 = 44`, `HD_M10_25P_TIME = 8`, `LCD_DESQUEEZE = 2`), Cortex-A5 Thumb-2 Unicorn E2E across all tier/output combinations on both `8.2.6.0` and `8.2.5.7` at relocated ASLR `libmpr.so` base `0x06D56000`, live tier switching (`6K -> 5.1K-Safe v3 -> HD -> OFF`) with populated `.bss`, 100% byte-identical `OFF` restore, fail-closed bad-ORIL and 1-byte mismatch rejection, and 40/40 kit tests.
2. **Guarded kit `selftest` (`SimDriver`):**
   - Command: `PYTHONPATH=.\src;.\venv\Lib\site-packages C:\Python314\python.exe -m tools.kits.opengate_a6400 selftest` — exit `0` (`check: READY -> apply: STAGED -> verify: APPLIED -> putback: STOCK -> export` + negative checks).
3. **Full-system QEMU MLv2 `SMNU` Live Tier Switching (`artifacts/tests/og-v3-verify/qemu_mlv2_panel_e2e_v5_receipt.json`, `1m25s`, `PASS`):**
   - Rebuilt `OpenGate.mod` (`29960aa3...`) loaded via `mlv2-ui-build-2`:
     - `OGV3_ON w=00000017 a=00000000 x=00000000 mask=000000b4 dar4k=0 darhd=1 act=1` (`23` sites = 21 HD M10 + 2 LCD desqueeze)
     - `OGV3_CFG rw=00000017 w=000000e6 a=00000000 x=00000000 mask=000000b5 dar4k=1 darhd=1 act=1` (restored `23`, applied `230` sites = 209 6K v4 + 19 non-overlapping HD + 2 LCD desqueeze)
     - `OGV3_CFG rw=000000e6 w=00000042 a=00000000 x=00000000 mask=000000b6 dar4k=1 darhd=1 act=1` (restored `230`, applied **`66`** sites = 44 `5.1K-Safe v3` + 20 non-overlapping HD + 2 LCD desqueeze)
     - `OGV3_OFF w=00000042 a=00000000 x=00000000 mask=00000000 dar4k=0 darhd=0 act=0` (restored all `66`, `kit_final_state = STOCK`)

---

## 6. Limits and Next Boundary

- **Physical `5.1K-Safe v3` smooth-24p + `6K Full-Gate v4` + LCD/EVF Desqueeze test pending explicit user GO:** Physical `ILCE-6400` (`8.2.6.0`) validation of rebuilt `OpenGate.mod` (`29960aa3...`, `315` sites) to confirm zero-stutter `23.98 fps` recording on `5.1K-Safe v3` (`44` sites) alongside `6K Full-Gate v4` (`209` sites) and `3/2 Output` (`DAR+LCD`) remains the next physical step.
