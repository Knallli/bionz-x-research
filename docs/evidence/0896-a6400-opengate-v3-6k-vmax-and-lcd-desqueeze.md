# E0896 — ILCE-6400 OpenGate v4: Physical `5.1K-Safe v2` 4K `3:2` PASS, `6K-FullGate` DFE Ceiling Root Cause (`Patch B v4`, `209` Sites), Rear LCD/EVF Desqueeze (`OG_GRP_LCD_DESQUEEZE`), and Rebuilt `OpenGate.mod` E2E

- **ID:** E0896
- **Date:** 2026-12-10
- **Scope:**
  1. **Physical `ILCE-6400` 2.00 (`8.2.6.0`, `dd8f8d0c...` / `bb31351c...`) menu-recorded 4K receipts (`C0310.MP4`, `C0311.MP4`):**
     - **`5.1K-Safe v2` PASS (`C0310.MP4`):** Clean 4K `3840x2160` (`tkhd 3840x2560`, `DAR 3:2`) horizontal 3:2 crop (`6000x3376 -> 5064x3376 -> 3840x2160`, stock vertical `FE <= 3445`) with zero wrap-around, zero VBLANK band, and clean `frame0` capture (`artifacts/tests/og-v3-phys/menu_4k_frames/C0310_frame0.png`).
     - **`6K-FullGate v3` diagnostic (`C0311.MP4`):** Menu-recorded `3840x2560` (`DAR 3:2`) after `Playback -> Movie` re-init proved `CamPig`/`CamCore` `v_step_q12 = 6888` (`4016 -> 2160`) and `Y_START = 30` **worked on physical silicon**, while a 26-row solid-black VBLANK band at rows `1830..1855` (`1830 / 2160 * 4016 = 3402` lines ~= stock `3396` active lines) and frame repeat at row `1862..2159` (`1862 / 2160 * 4016 = 3461.9` lines ~= `3466` lines) isolated the remaining vertical wrap to unpatched DFE front-end `3395`/`3466` ceilings (`artifacts/tests/og-v3-phys/menu_4k_frames/C0311_frame0.png`).
  2. **Offline F1 (`Patch B v4`, `209` sites = `177` Patch B v3 + `32` DFE `U32` sites):** Exhaustive binary scan + diagnostic QEMU 4K 24p MMIO trace proved `DrvSGC0` (`0xFC0A1120 = 0x02DA1007`, `731x4104`) and `SGC1` (`0xF3120220 = 0x02DA0803`, `731x2052`) already ran at `VMAX = 2052` under Patch B v3, while the DFE register-list applier (`0x63798458` / `str @ 0x63798466`) loaded 5 unpatched stock 4K 24p/25p DFE sub-tables (`DrvSGC1` 3 + `Ifmt0` 11 + `Ifmt1` 13 + `DFE_D6` 4 + `DFE_70` 1 = 32 `U32` sites) from descriptor `0x6454B828`. Verified 32/32 in Unicorn on both builds and 36/36 in full-system QEMU 4K 24p ([og-6k-vmax-spec.md](../avcam-map/og-6k-vmax-spec.md)).
  3. **Offline F2 (`OG_GRP_LCD_DESQUEEZE`, `2` `U16` sites):** Mapped LiveView video-plane aspect scaling to `av-cam.bin` `VphCalcPanelAutoAspectBars` (`90d515cf`: `0x63D753C0` / `dd8f8d0c`: `0x63D86E1A`), programming VPH `0xF3440430` (`out_w x out_h`), `0xF3445004` (`hbar`), and `0xF3445008` (`vbar`). Minimal 2-site `U16` conditional branch patch (`0xD007 -> 0xD005` for rear 16:9 LCD `640x480 -> 540x480` [50 px L/R pillarbox]; `0xD003 -> 0xD005` for 4:3 EVF `1024x576 -> 1024x682` [`vbar=43,43`] and 4:3 LCD `640x360 -> 640x428`) verified 10/10 in Unicorn on both builds + bidirectional `2/2 function-exact` translation + QEMU `/dev/mem` apply/restore ([og-lcd-desqueeze-spec.md](../avcam-map/og-lcd-desqueeze-spec.md)).
  4. **Offline F3 (`OpenGate.mod` v4 rebuild):** Unified `299`-site codegen (`OG_GRP_ALL = 0x00FF`: `4K_6K = 209`, `4K_5K1 = 28`, `HD_M10_CORE = 16`, `HD_M10_UNCROP = 40`, `HD_M10_24P_TIME = 4`, `HD_SYNCRCCALC = 1`, `HD_M10_25P_TIME = 8`, `LCD_DESQUEEZE = 2`), replaced `cfg[3]` with 4-choice `3/2 Output: DAR+LCD | DAR Only | LCD Only | OFF` (default `DAR+LCD`), rebuilt `OpenGate.mod` (`8,808 B`, `reloc_words = 1`) for both `8.2.6.0` and `8.2.5.7`.
  5. **Offline F4 (Verification):** Updated `tests/test_opengate_v3.py` (`68/68` unit/Unicorn tests PASS + `tools.kits.opengate_a6400 selftest` PASS) and full-system QEMU Mod Loader v2 E2E on rebuilt `OpenGate.mod` (`26f5a6e3...`): `SMNU` live tier switching (`0x17` -> `0xe6` [230 sites] -> `0x32` [50 sites] -> `OFF` `STOCK`, `x=0` all transitions) and closed `C0001_v4.MP4` (`tkhd 1920x1280`, `ffprobe` `display_aspect_ratio=3:2`, `Lost CAMOUT_V=0`).
  6. **Strict offline boundary for F1–F4:** Zero physical camera, USB, Wi-Fi, or physical SD card access during F1–F4 investigation, builds, or verification.

---

## 1. Inputs and Built Artifact Identities

| Item | Size (B) | SHA-256 |
| --- | ---: | --- |
| Captured `av-cam.bin` (`ILCE-6400` 2.00, `8.2.6.0`) | 16,803,048 | `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209` |
| Captured `libmpr.so` (`ILCE-6400` 2.00, `8.2.6.0`) | 12,665,872 | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` |
| Retail `av-cam.bin` (`ILCE-6400` 2.00, `8.2.5.7`) | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Retail `libmpr.so` (`ILCE-6400` 2.00, `8.2.5.7`) | 12,740,352 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Rebuilt `artifacts/tests/og-v3-8260/OpenGate.mod` (`ilce_6400`, `8.2.6.0`) | 8,808 | `26f5a6e30e99b119b6edbb01e3ffce837a146628644a1a058996db35acb90941` |
| Rebuilt `artifacts/tests/og-v3-8257/OpenGate.mod` (`ilce_6400_8257`, `8.2.5.7`) | 8,808 | `9aabd2ae0b3e07ffde1ea79d9e405647590a257903d7aab9f3152ea88dda28bf` |
| `artifacts/tests/og-v3-verify/C0001_v4.MP4` (QEMU MLv2 HD `3:2` E2E) | 4,197,521 | `43f81fcd2cd3a60b31d489bedd72587400e29ead88c564b163948b964c36e258` |

---

## 2. Physical `ILCE-6400` (`8.2.6.0`) Menu-Recorded 4K Receipts

1. **`5.1K-Safe v2` PASS (`C0310.MP4`, `artifacts/tests/og-v3-phys/menu_4k_frames/C0310_frame0.png`):**
   - Recorded directly via Sony `MODS -> Open Gate` menu (`5.1K Safe`, `28` sites + `tkhd` 3:2 DAR rewrite) on physical `ILCE-6400` (`8.2.6.0`).
   - Produced clean `3840x2160` H.264 with `tkhd 3840x2560` (`DAR 3:2`), true `5064x3376` (`3:2`) horizontal crop, zero vertical wrap-around, and zero VBLANK artifact.
   - Companion A/B receipt (`artifacts/tests/og-v3-phys/4k_5k1_v2_ab/report.json`): `pre=STATE=STOCK sites=28`, `apply=STATE=APPLIED written=28 unchanged=0`, `restore=STATE=STOCK written=28 unchanged=0`, monotonic `/proc/uptime` (`12905.76 -> 12956.40 -> 12998.75`).
2. **`6K-FullGate v3` Diagnostic (`C0311.MP4`, `artifacts/tests/og-v3-phys/menu_4k_frames/C0311_frame0.png`):**
   - Recorded via Sony `MODS -> Open Gate` menu (`6K Full-Gate`, `Patch B v3` `177` sites) after `Playback -> Movie` mode re-init, producing `3840x2560` (`DAR 3:2`).
   - **Proved `v_step_q12 = 6888` worked on silicon:** rows `0..1829` showed full 3:2 vertical compression (`4016 -> 2160`) starting from `Y_START = 30`.
   - **Isolated DFE front-end ceiling:** rows `1830..1855` were 26 solid-black VBLANK rows (`1830 / 2160 * 4016 = 3402` lines ~= stock `3396` active lines), and rows `1862..2159` repeated the top of the frame (`1862 / 2160 * 4016 = 3461.9` lines ~= `3466` lines).
   - Companion A/B receipt (`artifacts/tests/og-v3-phys/4k_6k_v3_ab/report.json`): `pre=STATE=STOCK sites=177`, `apply=STATE=APPLIED written=177 unchanged=0`, `restore=STATE=STOCK written=177 unchanged=0`, monotonic `/proc/uptime` (`13007.31 -> 13058.10 -> 13100.04`).

---

## 3. Offline F1: `Patch B v4` (`209` Sites = `+32` DFE Register-Table Sites)

Full specification in [docs/avcam-map/og-6k-vmax-spec.md](../avcam-map/og-6k-vmax-spec.md); receipts in `artifacts/tests/og-v3-fix-f1/`.

1. **Root cause proven in `diag_patch_b_v3` QEMU 4K 24p TCG MMIO trace:**
   - `DrvSGC0` (`0xFC0A1120 = 0x02DA1007`, `731 x 4104 = 2 * 2052`) and `SGC1` (`0xF3120220 = 0x02DA0803`, `731 x 2052`; `0xF3120320/0420 = 4066`) **already** ran at `VMAX = 2052` under Patch B v3 (exhaustive scan confirmed zero other `(862, 1740)`/`(827, 1740)` pairs in `av-cam.bin`).
   - The DFE register-list applier (`0x63798458` / `str r2, [r3]` @ `0x63798466`) loaded 5 unpatched stock 4K 24p/25p DFE sub-tables from descriptor `0x6454B828` (`Y_SIZE = 3396 -> 4020`, `dy = +624`; `Y_START = 342 -> 30`, `dy = -312`):
     - **`DrvSGC1` (`0x63E202E8`, 3 `U32`s):** `0xFC0A1224/1244 = 3466 -> 4090 (0x0FFA)`, `0xFC0A125C = 3464 -> 4088 (0x0FF8)` — directly caused the `~3462..3466`-line frame wrap (`row 1862`).
     - **`Ifmt0` (`0x63E1FDF0`, 11 `U32`s) & `Ifmt1` (`0x63E1E0FC`, 13 `U32`s):** active V-end `0xFC0A1C20/1C44/1D44/1D74/1E88/1ECC = 3395 -> 4019 (0x0FB3)` — directly caused VBLANK at `~3396..3402` lines (`row 1830`); V-total/window `3451/3446/3443 -> +624` (`4075/4070/4067`); Y-crop `0xFC0A1C14/1D14 = 0x013C0101 (316) -> 0x00040101 (4)`.
     - **`DFE_D6` (`0x63E1EB40`, 4 `U32`s):** `0xFC0AD620/D62C = 3446 -> 4070`, `0xFC0AD63C = 3444 -> 4068`, `0xFC0AD314 = 0x0009FE4F (190*3447-3) -> 0x000BCD6F (190*4071-3)`.
     - **`DFE_70` (`0x63E1EE14`, 1 `U32`):** `0xFC0A7018 = 0x0027F060 (760*3444) -> 0x002F2CE0 (760*4068)`.
2. **Dual-build Unicorn verification (`patch_b_v4_unicorn_receipt.json`):** `32/32` DFE MMIO writes matched expected 6K values on both `dd8f8d0c` and `90d515cf`; `209/209` sites 100% stock-byte verified.
3. **Full-system QEMU 4K 24p verification (`verify_patch_b_v4/receipt.json`):** `OG_APPLY_OK 209/209`, **`36/36`** `DrvSGC0`/`DrvSGC1`/`Ifmt0`/`Ifmt1`/`DFE_D6`/`DFE_70`/`SGC1` registers matched, `0` stale `1740`/`3395..3466` hits, `CamPig`/`CamCore` `in_h = 4016`, `v_step_q12 = 6888`, `Lost CAMOUT_V = 0`, `fatal_logs.passed = true`, LiveView `305,163 -> 306,960` non-black px.

---

## 4. Offline F2: Rear LCD & EVF Desqueeze (`OG_GRP_LCD_DESQUEEZE`, `2` Sites)

Full specification in [docs/avcam-map/og-lcd-desqueeze-spec.md](../avcam-map/og-lcd-desqueeze-spec.md); receipts in `artifacts/tests/og-v3-fix-f2/`.

1. **Root cause & hardware geometry:**
   - LiveView display-plane (`VPH AIF ch51`) aspect scaling is computed by `av-cam.bin` `VphCalcPanelAutoAspectBars` (`90d515cf`: `0x63D753C0` | `dd8f8d0c`: `0x63D86E1A`), called by `VphCalcAspectBars` (`0x63D75512` | `0x63D86F6C`), programming VPH `0xF3440430` (`out_w x out_h`), `0xF3445004` (`hbar` half-px), and `0xF3445008` (`vbar` lines).
   - Rear LCD (`pa=1`, 16:9 physical glass, `640x480` logical anamorphic pixels): stock Movie `16:9` (`ia=1`) outputs `640x480` (`hbar=0,0`); Photo `3:2` (`ia=2`) outputs **`540x480`** (`hbar=25,25` = 50 px L/R pillarbox, `(540/640)*(16/9) = 3:2`).
   - 4:3 EVF (`pa=0`, `1024x768`): stock `16:9` outputs `1024x576` (`vbar=96,96`) vs `3:2` **`1024x682`** (`vbar=43,43`); 4:3 `640x480` panel: `640x360` -> **`640x428`** (`vbar=26,26`).
2. **Minimal 2-site `U16` patch (`OG_GRP_LCD_DESQUEEZE = 1 << 7`):**
   - `vph_lcd_169_to_32`: `dd8f8d0c` PA `0x03D86E2C` / `90d515cf` PA `0x03D753D2`, `U16 0xD007 -> 0xD005` (`beq LCD_169 -> beq LCD_32`).
   - `vph_evf_169_to_32`: `dd8f8d0c` PA `0x03D86E46` / `90d515cf` PA `0x03D753EC`, `U16 0xD003 -> 0xD005` (`beq EVF_169 -> beq EVF_32`).
   - Bidirectional `translate-spec` (`dd8f8d0c <-> 90d515cf`): **`2/2 function-exact`** both ways.
3. **Verification:**
   - **Unicorn Cortex-A5 (`unicorn_xbuild_receipt.json`):** **`10/10 PASS`** on both `dd8f8d0c` and `90d515cf` (`lcd_movie_169`: `640x480 -> 540x480 [hbar 25,25]`; `evf_movie_169`: `1024x576 -> 1024x682 [vbar 43,43]`; `lcd43_movie_169`: `640x360 -> 640x428 [vbar 26,26]`; Photo `3:2`/`4:3` & HDMI `1920x1080` 100% untouched).
   - **Full-system QEMU (`qemu_lcd_desqueeze_receipt.json`, `dd8f8d0c`):** `/dev/mem` `ram_patch_ctl_arm` `STATE=STOCK (sites=2)` -> `STATE=APPLIED (written=2, unchanged=0)` -> `STATE=STOCK (written=2, unchanged=0)`, zero crash, clean OSD, Photo `3:2` baseline confirmed untouched (`out=540x480`, `0xF3445004=0x00190019`, `0xF3445008=0x00000000`, `nb=304,785`). (Honest QEMU note: `cxd90014_vph.c` ignores `0xF3445004`/`0xF3445008` in raw `screendump`, and `inputs-moddev-1` stops on stock `S-Ele` before VPH switches to `16:9` during Movie entry, so QEMU verified `/dev/mem` apply/restore + untouched Photo `3:2` while Unicorn verified the exact `16:9 -> 3:2` branch transition on both builds.)

---

## 5. Offline F3: Rebuilt `OpenGate.mod` v4 (`299` Sites, `3/2 Output` 4-Choice Submenu)

- Updated `src/a6400/avcam/og_patch_specs.py` and regenerated `mods/opengate_v3/generated_tables_ilce_6400{,_8257}.h`:
  - **`OG_PATCH_COUNT = 299`** (`OG_GRP_ALL = 0x00FF`): `4K_6K = 209` (Patch B v4), `4K_5K1 = 28` (5.1K-Safe v2), `HD_M10_CORE = 16`, `HD_M10_UNCROP = 40`, `HD_M10_24P_TIME = 4`, `HD_SYNCRCCALC = 1`, `HD_M10_25P_TIME = 8`, `LCD_DESQUEEZE = 2`.
  - `mods/opengate_v3/opengate_v3.c`: replaced `cfg[3]` `MP4 3/2 DAR` with 4-choice **`3/2 Output: DAR+LCD | DAR Only | LCD Only | OFF`** (default `DAR+LCD`), preserving 4 SMNU option items (6 rows on `1/1` page). `compute_want_mask()` includes `OG_GRP_LCD_DESQUEEZE` only when `3/2 Output` is `DAR+LCD` or `LCD Only` AND at least one 3:2 gate (`4K Gate != OFF` or `HD Gate != OFF`) is active; restores `OG_GRP_LCD_DESQUEEZE` to stock when `Mod Status == OFF`, both gates are `OFF`, or `3/2 Output` is `DAR Only`/`OFF`.
- Built in WSL2 (`reloc_words = 1` `ml_ret_tkhd_ser` in `libmpr.so`, `submenu_items = 4`, `0` forbidden relocs, `0` `__aeabi_*`):
  - `artifacts/tests/og-v3-8260/OpenGate.mod`: `8,808 B` (`code_bytes = 8,092`, `ml_ret_tkhd_ser @ 0xbb0 -> 0x0796BB31`), SHA-256 `26f5a6e30e99b119b6edbb01e3ffce837a146628644a1a058996db35acb90941`.
  - `artifacts/tests/og-v3-8257/OpenGate.mod`: `8,808 B` (`code_bytes = 8,092`, `ml_ret_tkhd_ser @ 0xbb0 -> 0x0797AFB1`), SHA-256 `9aabd2ae0b3e07ffde1ea79d9e405647590a257903d7aab9f3152ea88dda28bf`.

---

## 6. Offline F4: Unicorn, Kit, and Full-System QEMU MLv2 E2E Verification

1. **Unit & Unicorn test suite (`68/68 PASS` in `4.512s`):**
   - Command: `PYTHONPATH=.\src;.\venv\Lib\site-packages C:\Python314\python.exe -m unittest tests.test_opengate_v3 tests.test_opengate_a6400_kit tests.test_og_table_codegen tests.test_og_patch_specs tests.test_qemu_opengate_runner -v`
   - Covers: `OG_PATCH_COUNT == 299` (`4K_6K = 209`, `4K_5K1 = 28`, `HD_M10_25P_TIME = 8`, `LCD_DESQUEEZE = 2`), 4-choice `3/2 Output` `SMNU` (`DAR+LCD | DAR Only | LCD Only | OFF`), `OG_GRP_LCD_DESQUEEZE` gating (applied for `DAR+LCD` and `LCD Only` when a gate is ON; NOT applied for `DAR Only`, `OFF`, or both gates `OFF`), 100% byte-identical `OFF` restore, fail-closed bad-ORIL and 1-byte mismatch rejection, live tier switching with populated `.bss`, and 40/40 kit tests.
2. **Guarded kit `selftest` (`SimDriver`):**
   - Command: `PYTHONPATH=.\src;.\venv\Lib\site-packages C:\Python314\python.exe -m tools.kits.opengate_a6400 selftest` — exit `0` (`check: READY -> apply: STAGED -> verify: APPLIED -> putback: STOCK -> export` + negative checks).
3. **Full-system QEMU MLv2 `SMNU` Live Tier Switching (`artifacts/tests/og-v3-verify/qemu_mlv2_panel_e2e_v4_receipt.json`, `1m20s`, `PASS`):**
   - Rebuilt `OpenGate.mod` (`26f5a6e3...`) loaded via `mlv2-ui-build-2`:
     - `OGV3_ON w=00000017 a=00000000 x=00000000 mask=000000b4 dar4k=0 darhd=1 act=1` (`23` sites = 21 HD M10 + 2 LCD desqueeze)
     - `OGV3_CFG rw=00000017 w=000000e6 a=00000000 x=00000000 mask=000000b5 dar4k=1 darhd=1 act=1` (restored `23`, applied **`230`** sites = 209 6K v4 + 19 non-overlapping HD + 2 LCD desqueeze)
     - `OGV3_CFG rw=000000e6 w=00000032 a=00000000 x=00000000 mask=000000b6 dar4k=1 darhd=1 act=1` (restored `230`, applied `50` sites = 28 5.1K v2 + 20 non-overlapping HD + 2 LCD desqueeze)
     - `OGV3_OFF w=00000032 a=00000000 x=00000000 mask=00000000 dar4k=0 darhd=0 act=0` (restored all `50`, `kit_final_state = STOCK`)
4. **Full-system QEMU MLv2 + Real `XAVC S HD` `C0001_v4.MP4` (`artifacts/tests/og-v3-verify/qemu_mlv2_movie_e2e_v4_receipt.json`, `PASS`):**
   - Rebuilt `OpenGate.mod` (`26f5a6e3...`) installed via `mlv2_guard` (`MLV2_RESULT=0 changed=1`), enabled in `SMNU` (`OGV3_ON w=00000017 x=00000000 mask=000000b4 dar4k=0 darhd=1 act=1`), recorded closed `C0001_v4.MP4` (`4,197,521 B`, `sha256=43f81fcd...`):
     - `opengate_v3.log`: 3x `HOOK k act=1 w=07800000 h_in=04380000 h_out=05000000 r=00000000`.
     - `tkhd` Track 1: **`1920x1280`** (`0x07800000 x 0x05000000`); Track 2 & 3: `0x0` untouched.
     - `ffprobe`: `codec_name=h264`, `width=1920`, `height=1080`, `sample_aspect_ratio=27:32`, **`display_aspect_ratio=3:2`**, `avg_frame_rate=24000/1001`, `duration=0.500500`.
     - `Lost CAMOUT_V = 0`.

---

## 7. Limits and Next Boundary

- **Physical 6K Full-Gate v4 + LCD/EVF Desqueeze re-test pending explicit user GO:** Physical `ILCE-6400` (`8.2.6.0`) validation of rebuilt `OpenGate.mod` v4 (`26f5a6e3...`) for `6K Full-Gate` (`Patch B v4`, `209` sites including the `+32` DFE `DrvSGC1`/`Ifmt0`/`Ifmt1`/`DFE_D6`/`DFE_70` fixes) and `3/2 Output` (`DAR+LCD` rear LCD `540x480` pillarbox & EVF `1024x682` desqueeze) remains the next physical step.
