# E0895 — ILCE-6400 OpenGate v3: Physical HD PASS, 4K Wrap-Around Root Cause (`Patch B v3`), `5.1K-Safe v2` Horizontal 3:2 Crop, PAL `25p`, and Rebuilt `OpenGate.mod` E2E

- **ID:** E0895
- **Date:** 2026-12-10
- **Scope:**
  1. **Physical `ILCE-6400` 2.00 (`8.2.6.0`, `dd8f8d0c...` / `bb31351c...`) receipts:**
     - **HD `M10 Full-FOV` PASS:** `C0295.MP4` (`1920x1280` `DAR 3:2`), `C0298.MP4` (`4,198,024 B`), and `hd_ab_1` tear-free 3:2 LiveView (`21/21` sites applied/restored, monotonic `/proc/uptime`).
     - **4K `Patch B v2` silicon milestone:** `C0302.MP4` (`8,392,328 B`, `3840x2160`, `176/176` applied/restored, zero reboot, monotonic `/proc/uptime`); `1969 px` VBLANK wrap root-caused to `3392 - 312 = 3080` lines (`1970.8 px`) from live `/dev/mem` apply without mode re-entry (RTOS Cortex-A5 L1 D/I-cache coherency) + missing `SyncRCCalc` (`#177`).
  2. **Offline S1 (`Patch B v3`, 177 sites):** Exhaustive 125-row `IMX284 REGLIST_1` diff across all columns/builds, runtime clamp audit, Unicorn Cortex-A5 Thumb-2 verification of `SyncRCCalc` (`0x0392F93E`/`0x03920BEE` `0xD01E -> 0xBF00`), and full-system QEMU 4K 24p A/B verification ([og-4k-wrap-rootcause-spec.md](../avcam-map/og-4k-wrap-rootcause-spec.md)).
  3. **Offline S2 (`5.1K-Safe v2`, 28 sites):** Symmetric horizontal 3:2 crop (`6000x3376 -> 5064x3376 -> 3840x2160` + `tkhd 3840x2560`) with stock vertical `FE <= 3445` (`in_w = 2624`, `h_step_q12 = 5301`, `h_phase_q12 = 0 / 10200`), bidirectionally cross-translated (`dd8f8d0c <-> 90d515cf`) and verified in full-system QEMU 4K 24p A/B TCG MMIO trace ([og-5k1-hcrop-spec.md](../avcam-map/og-5k1-hcrop-spec.md)).
  4. **Offline S3 (`OpenGate.mod` rebuild):** `265`-site unified codegen (`Patch B v3` 177 + `5.1K-Safe v2` 28 + HD `M10` + PAL `25p` timing `OG_GRP_HD_M10_25P_TIME` 8 sites), `dar_4k_active = 1` enabled for both `6K Full-Gate` and `5.1K Safe`, rebuilt `OpenGate.mod` (`8,216 B`, `reloc_words = 1`) for both `8.2.6.0` and `8.2.5.7`.
  5. **Offline S4 (Verification):** Updated `tests/test_opengate_v3.py` (`67/67` unit tests PASS + `tools.kits.opengate_a6400 selftest` PASS) and full-system QEMU Mod Loader v2 E2E on rebuilt `OpenGate.mod` (`fb468c31...`): `SMNU` live tier switching (`dar4k=1` on `5.1K Safe`, `x=0` all steps, `STOCK` on `OFF`) and closed `C0001_v3.MP4` (`tkhd 1920x1280`, `ffprobe` `display_aspect_ratio=3:2`, `Lost CAMOUT_V=0`).
  6. **Strict offline boundary for S1–S4:** Zero physical camera, USB, Wi-Fi, or physical SD card access during S1–S4 investigation, builds, or verification.

---

## 1. Inputs and Built Artifact Identities

| Item | Size (B) | SHA-256 |
| --- | ---: | --- |
| Captured `av-cam.bin` (`ILCE-6400` 2.00, `8.2.6.0`) | 16,803,048 | `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209` |
| Captured `libmpr.so` (`ILCE-6400` 2.00, `8.2.6.0`) | 12,665,872 | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` |
| Retail `av-cam.bin` (`ILCE-6400` 2.00, `8.2.5.7`) | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Retail `libmpr.so` (`ILCE-6400` 2.00, `8.2.5.7`) | 12,740,352 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Rebuilt `artifacts/tests/og-v3-8260/OpenGate.mod` (`ilce_6400`, `8.2.6.0`) | 8,216 | `fb468c31ed7c7eeafabc94e901ed153c96b368378186b6f083bb124f62949bd2` |
| Rebuilt `artifacts/tests/og-v3-8257/OpenGate.mod` (`ilce_6400_8257`, `8.2.5.7`) | 8,216 | `edc9f7eebb084e1ffb8a743553f606a6539d108b060b13ca857121d61975ba3d` |
| `artifacts/tests/og-v3-verify/C0001_v3.MP4` (QEMU MLv2 HD `3:2` E2E) | 4,197,521 | `2023ed6949196a69d5cbd6ccaf2d10a5672000899ac00fbce6d349b7669fdb5c` |

---

## 2. Physical `ILCE-6400` (`8.2.6.0`) Receipts

### 2.1 HD `M10 Full-FOV` PASS (`C0295.MP4`, `C0298.MP4`, `hd_ab_1`)

- **OpenGate v3 `C0295.MP4`:** Physical `ILCE-6400` recorded clean `XAVC S HD` `1920x1080` with live `libmpr.so` `tkhd` rewrite producing `1920x1280` (`DAR 3:2`).
- **A/B receipt (`artifacts/tests/og-v3-phys/hd_ab_1/report.json`, `hd_m10_cand_b_dd8f8d0c.spec`, 21 sites):**
  - Preflight/apply/restore: `STATE=STOCK sites=21` -> `STATE=APPLIED written=21 unchanged=0` -> `STATE=STOCK written=21 unchanged=0` -> `STATE=STOCK sites=21`.
  - Monotonic `/proc/uptime`: `8552.88` -> `8565.25` -> `8578.42` (`monotonic: true`).
  - `A_stock`: `C0296.MP4` (`4,198,024 B`), LiveView `1024x576` (`66,620 B`).
  - `B_patched`: `C0298.MP4` (`4,198,024 B`), tear-free 3:2 LiveView `1024x576` (`70,741 B`).

### 2.2 4K `Patch B v2` Silicon Milestone (`C0302.MP4`, `4k_6k_ab_1`)

- **A/B receipt (`artifacts/tests/og-v3-phys/4k_6k_ab_1/report.json`, `patch_b_v2_dd8f8d0c.spec`, 176 sites):**
  - Preflight/apply/restore: `STATE=STOCK sites=176` -> `STATE=APPLIED written=176 unchanged=0` -> `STATE=STOCK written=176 unchanged=0` -> `STATE=STOCK sites=176`.
  - Monotonic `/proc/uptime`: `8819.24` -> `8833.88` -> `8849.24` (`monotonic: true`, zero reboot).
  - `A_stock`: `C0301.MP4` (`8,392,328 B`, `3840x2160`), LiveView `1024x576` (`49,888 B`).
  - `B_patched`: `C0302.MP4` (`8,392,328 B`, `3840x2160`), LiveView `1024x576` (`54,001 B`).
- **Observed 4K wrap-around in `C0302.MP4` vs `C0301.MP4`:**
  - Rows `0..1968`: 1:1 vertical match with stock (`MAE = 5.22`, `dy = +4 px` -> `RSZ6K v_step_q12` remained at stock `5818`, not `6888`).
  - Rows `1969..1998`: `30` solid-black VBLANK rows (`mean < 8`).
  - Rows `1999..2159`: `161` wrapped top-of-frame rows from `Y_START = 30`, matching `3392 - (342 - 30) = 3080` lines -> `3080 * (2160 / 3376) = 1970.8 px ~= 1969 px`.

---

## 3. Offline S1: 4K Wrap-Around Root Cause & `Patch B v3` (177 Sites)

Full specification in [docs/avcam-map/og-4k-wrap-rootcause-spec.md](../avcam-map/og-4k-wrap-rootcause-spec.md); receipts in `artifacts/tests/og-v3-fix-s1/`.

1. **Exhaustive 125-row `IMX284 REGLIST_1` diff (`0x6454C484` `dd8f8d0c` / `0x6452D3A4` `90d515cf`, `0` cross-build column diffs):**
   - `col 11` (4K 24p `6000x3376`) vs `col 10` (4K 30p `4896x2760`) differs in **only 4 rows** (`rows 10..13`, `reg 0x000A..0x000D`: `Y_START`/`Y_SIZE`).
   - `col 11` vs `col 3/4` (full-gate 3:2 `6000x4000`) differs in **24 rows**; all 19 beyond row 1 (`0x0001`) and rows 10..13 are readout/binning (`0x0000/02/17/19/1B/4B/4E/7C`), SLVS-EC lane drive (`0x0030..33`), PDAF/OB (`0x0042..43/0803`), movie-shared pairs (`0x0061..62 = 4436`, `0x0069..6A = 4466 > 4020`), and 4K clocking (`0x0997 = 0x15`). `REGLIST_2` (`0x64200EB4`) has `0` rows. **No missing vertical/VMAX register in `REGLIST_1`.**
2. **Runtime clamp audit:** `REGLIST_APPLY_FN` (`0x6379D618`), `RT_T14_POPULATE_FN` (`0x63CF0018`), and its 3 sibling populators (`0x63CEFF4E`, `0x635C8838`, `0x635C8A48`) perform direct table copies with **zero `3396` clamps**.
3. **Root cause of `C0302.MP4` `1969 px` wrap:**
   - **RTOS L1 D/I-cache coherency on live apply:** Applying `/dev/mem` (`O_SYNC`) patches while already in 4K Movie (`drive_key = 0x1F`) does not invalidate the RTOS Cortex-A5's L1 caches; `fe_rec_0a`/`fe_rec_19` (`in_h = 3392`, `v_step_q12 = 5818`) and `.text` patches remain stale while `REGLIST_1` (`Y_START = 30`) takes effect on REC restart (`3392 - 312 = 3080` lines = `1970.8 px`). **Operational fix:** apply Patch B v3 in Still/Playback before entering 4K Movie (or cycle `Movie -> Playback -> Movie` after applying).
   - **`SyncRCCalc` (`#177`, `syncrccalc_nocrop`):** Adds `dd8f8d0c` `PA 0x0392F93E` / `90d515cf` `PA 0x03920BEE` (`U16 0xD01E -> 0xBF00`, `beq -> nop`). Unicorn Cortex-A5 Thumb-2 (`unicorn_syncrccalc_receipt.json`) confirms `(0, 312, 6000, 3376) -> (0, 0, 6000, 4000)` + flags `0xE0/E4/FC/100 = 1` on both builds.
4. **Full-system QEMU 4K 24p (`dd8f8d0c`, `inputs-moddev-1`) A/B proof (`qemu_patch_b_{v2,v3}/receipt.json`):**
   - Applying Patch B v3 (`177/177`, `OG_APPLY_OK`) in LiveView (`drive_key = 0x03`) before pressing `movie` (`0x03 -> 0x1F`) programs BOTH `CamPig` (`0xF3011204..10`) and `CamCore` (`0xF3111204..10`) to `in_w = 3096, in_h = 4016, crop_w = 3096, crop_h = 4016, out_w = 2016, out_h = 2388, h_step_q12 = 6281, v_step_q12 = 6888 (0x1AE8)`, `Lost CAMOUT_V == 0`, `fatal_logs.passed == true`, LiveView `303,870 px` (`98.92%`).

---

## 4. Offline S2: `5.1K-Safe v2` 28-Site Horizontal 3:2 Crop

Full specification in [docs/avcam-map/og-5k1-hcrop-spec.md](../avcam-map/og-5k1-hcrop-spec.md); receipts in `artifacts/tests/og-v3-fix-s2/`.

- **Geometry (`6000x3376 -> 5064x3376 -> 3840x2160` + `tkhd 3840x2560`, `FE <= 3445` 100% stock vertical):**
  - Both stripes (`0xF3011204..18` LEFT & `0xF3111204..18` RIGHT): `in_w = crop_w = 2624` (`0x0A40`, 32-px aligned), `out_w = 2016` (stock), `h_step_q12 = 5301` (`0x14B5`, `6281/5301 = 1.18487x` vs `6000/5064 = 1.18483x`), `v_step_q12 = 5818` (stock), `in_h = 3392` (stock).
  - Pre-`RSZ6K` horizontal cropper: LEFT `0xF3000B30..34 = (117, 772)` (`px 468..3091`, `h_phase_q12 = 0`); RIGHT `0xF3100B30..34 = (5, 660)` (`px 20..2643`, `h_phase_q12 = 10200 = 0x27D8` — exact 1/4096-px seam match at `out_x = 1912`).
- **28 sites** (25 `fe_rec_0a`/`fe_rec_19` + 2 `ExlHelper_CalcCrop` + 1 `S-Ele` guard): 100% stock-verified & bidirectionally translated (`dd8f8d0c <-> 90d515cf`), zero overlap with `OG_GRP_4K_6K` vertical offsets or `OG_GRP_HD_*`.
- **Full-system QEMU 4K 24p A/B proof (`qemu-5k1-hcrop/gate_receipt.json` vs `qemu-stock-4k24p/gate_receipt.json`):** `28/28` applied (`OG_APPLY_OK`), `Lost CAMOUT_V = 0`, `fatal_logs.passed = true`, `PA 0x044B02B9 = 0x00` during REC, LiveView `303,870 px` (`98.92%` / `99.03%` top / `98.86%` bot), `0` CamPig wrap warnings.

---

## 5. Offline S3: Rebuilt `OpenGate.mod` (`265` Sites, PAL `25p`, `dar_4k_active = 1`)

- Updated `src/a6400/avcam/og_patch_specs.py` and regenerated `mods/opengate_v3/generated_tables_ilce_6400{,_8257}.h`:
  - **`OG_PATCH_COUNT = 265`** (`OG_GRP_ALL = 0x007F`): `4K_6K = 177` (Patch B v3), `4K_5K1 = 28` (5.1K-Safe v2), `HD_M10_CORE = 16`, `HD_M10_UNCROP = 40`, `HD_M10_24P_TIME = 4`, `HD_SYNCRCCALC = 1`, `HD_M10_25P_TIME = 8` (4 `TIMING_PAL[10]` ROM + 4 `.bss rt_t14[10]` `optional=1`, `660x2180 -> 600x2400`).
  - `mods/opengate_v3/opengate_v3.c`: enables `dar_4k_active = 1` for **both** `6K Full-Gate` and `5.1K Safe` when `MP4 3/2 DAR == Auto`; wires 4-choice `M10 Timing` (`24p (23.98)` | `25p (PAL)` | `30p (29.97)` | `Stock`); `preflight_mask` permits mutually-exclusive `optional=1` `.bss` timing variants at `rt_t14[10].v1/v2`.
- Built in WSL2 (`reloc_words = 1` `ml_ret_tkhd_ser` in `libmpr.so`, `submenu_items = 4`, `0` forbidden relocs, `0` `__aeabi_*`):
  - `artifacts/tests/og-v3-8260/OpenGate.mod`: `8,216 B`, SHA-256 `fb468c31ed7c7eeafabc94e901ed153c96b368378186b6f083bb124f62949bd2` (`reloc @ 0xb80 -> 0x0796BB31`).
  - `artifacts/tests/og-v3-8257/OpenGate.mod`: `8,216 B`, SHA-256 `edc9f7eebb084e1ffb8a743553f606a6539d108b060b13ca857121d61975ba3d` (`reloc @ 0xb80 -> 0x0797AFB1`).

---

## 6. Offline S4: Unicorn, Kit, and Full-System QEMU MLv2 E2E Verification

1. **Unit & Unicorn test suite (`67/67 PASS` in `3.840s`):**
   - Command: `PYTHONPATH=.\src;.\venv\Lib\site-packages C:\Python314\python.exe -m unittest tests.test_opengate_v3 tests.test_opengate_a6400_kit tests.test_og_table_codegen tests.test_og_patch_specs tests.test_qemu_opengate_runner -v`
   - Covers: `OG_PATCH_COUNT == 265` (`4K_6K = 177`, `4K_5K1 = 28`, `HD_M10_25P_TIME = 8`), 4-choice `M10 Timing` `SMNU` (`25p (PAL)`), `dar_4k_active == 1` for `5.1K-Safe v2` (`tkhd 3840x2560`), fail-closed bad-ORIL and 1-byte stock-mismatch rejection, live tier switching with populated `.bss`, and 40/40 kit tests.
2. **Guarded kit `selftest` (`SimDriver`):**
   - Command: `PYTHONPATH=.\src;.\venv\Lib\site-packages C:\Python314\python.exe -m tools.kits.opengate_a6400 selftest` — exit `0` (`check: READY -> apply: STAGED -> verify: APPLIED -> putback: STOCK -> export` + negative checks).
3. **Full-system QEMU MLv2 `SMNU` Live Tier Switching (`artifacts/tests/og-v3-verify/qemu_mlv2_panel_e2e_receipt.json`, `1m20s`, `PASS`):**
   - Rebuilt `OpenGate.mod` (`fb468c31...`) loaded via `mlv2-ui-build-2`:
     - `OGV3_ON w=00000015 a=00000000 x=00000000 mask=00000034 dar4k=0 darhd=1 act=1` (21 HD M10 sites)
     - `OGV3_CFG rw=00000015 w=000000c4 a=00000000 x=00000000 mask=00000035 dar4k=1 darhd=1 act=1` (restored 21, applied 196 6K v3 + HD sites)
     - `OGV3_CFG rw=000000c4 w=00000030 a=00000000 x=00000000 mask=00000036 dar4k=1 darhd=1 act=1` (restored 196, applied 48 5.1K v2 + HD sites, **`dar4k=1`**)
     - `OGV3_OFF w=00000030 a=00000000 x=00000000 mask=00000000 dar4k=0 darhd=0 act=0` (restored all 48, `kit_final_state=STOCK`)
4. **Full-system QEMU MLv2 + Real `XAVC S HD` `C0001_v3.MP4` (`artifacts/tests/og-v3-verify/qemu_mlv2_movie_e2e_v3_receipt.json`, `PASS`):**
   - Rebuilt `OpenGate.mod` (`fb468c31...`) installed via `mlv2_guard` (`MLV2_RESULT=0 changed=1`), enabled in `SMNU` (`OGV3_ON w=00000015 x=00000000 mask=00000034 dar4k=0 darhd=1 act=1`), recorded closed `C0001_v3.MP4` (`4,197,521 B`, `sha256=2023ed69...`):
     - `opengate_v3.log`: 3x `HOOK k act=1 w=07800000 h_in=04380000 h_out=05000000 r=00000000`.
     - `tkhd` Track 1: **`1920x1280`** (`0x07800000 x 0x05000000`); Track 2 & 3: `0x0` untouched.
     - `ffprobe`: `codec_name=h264`, `width=1920`, `height=1080`, `sample_aspect_ratio=27:32`, **`display_aspect_ratio=3:2`**, `avg_frame_rate=24000/1001`.
     - `Lost CAMOUT_V = 0`.

---

## 7. Limits and Next Boundary

- **Physical 4K re-test pending explicit user GO:** Physical `ILCE-6400` (`8.2.6.0`) validation of rebuilt `OpenGate.mod` (`fb468c31...`) for `5.1K Safe` (28-site horizontal 3:2 crop + `tkhd 3840x2560`) and `6K Full-Gate` (`Patch B v3`, 177 sites, applied in Still/Playback before entering 4K Movie or with `Movie -> Playback -> Movie` mode re-entry) remains the next physical step.
