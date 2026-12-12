# ILCE-6400 `av-cam.bin` 6K Full-Gate DFE Timing & Vertical Wrap Fix (`Patch B v4`, `209` Sites)

- **Scope (`[OFFLINE]`):** Exhaustive binary constant scan of `dd8f8d0c` (8.2.6.0) and `90d515cf` (8.2.5.7), diagnostic and verification full-system WSL2 QEMU 4K 24p TCG MMIO traces across `DrvSGC0` (`0xFC0A11xx`), `DrvSGC1` (`0xFC0A12xx`), `Ifmt0`/`Ifmt1` (`0xFC0A13xx..1Exx`), `DFE_D6` (`0xFC0ADxxx`), `DFE_70` (`0xFC0A7xxx`), `SGC1` (`0xF3120xxx`), `CamPig` (`0xF30112xx`), and `CamCore` (`0xF31112xx`), plus Cortex-A5 Thumb-2 Unicorn verification of the DFE register-list applier on both builds. Zero physical camera, USB, Wi-Fi, or SD hardware was accessed.
- **Physical camera build (`dd8f8d0c` / 8.2.6.0):** `artifacts/hardware/av-cam-camera-original.bin` (`SHA-256: dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`, ORIL `0x035C6000 0x644F1000 0x000D0798`, `PA = VA - 0x60000000`).
- **Retail / QEMU map build (`90d515cf` / 8.2.5.7):** `artifacts/qemu-a6400/capture-20261117/run/av-cam.bin` (`SHA-256: 90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL `0x035C6000 0x644D3380 0x000CEE64`, `PA = VA - 0x60000000`).
- **Receipts & scripts (`artifacts/tests/og-v3-fix-f1/`):**
  - Exhaustive constant scan: [`timing_constant_scan.json`](../../artifacts/tests/og-v3-fix-f1/timing_constant_scan.json) ([`scan_timing_constants.py`](../../artifacts/tests/og-v3-fix-f1/scan_timing_constants.py))
  - Diagnostic QEMU 4K 24p Patch B v3 trace: [`diag_patch_b_v3/diag_receipt.json`](../../artifacts/tests/og-v3-fix-f1/diag_patch_b_v3/diag_receipt.json), [`diag_patch_b_v3/parsed_trace.json`](../../artifacts/tests/og-v3-fix-f1/diag_patch_b_v3/parsed_trace.json) ([`run_f1_diag_qemu.py`](../../artifacts/tests/og-v3-fix-f1/run_f1_diag_qemu.py))
  - Dual-build Unicorn verification & spec builder: [`patch_b_v4_unicorn_receipt.json`](../../artifacts/tests/og-v3-fix-f1/patch_b_v4_unicorn_receipt.json) ([`build_and_verify_v4.py`](../../artifacts/tests/og-v3-fix-f1/build_and_verify_v4.py))
  - Verified Patch B v4 specs (`209` sites): [`patch_b_v4_dd8f8d0c.spec`](../../artifacts/tests/og-v3-fix-f1/patch_b_v4_dd8f8d0c.spec), [`patch_b_v4_90d515cf.spec`](../../artifacts/tests/og-v3-fix-f1/patch_b_v4_90d515cf.spec)
  - Full-system QEMU 4K 24p Patch B v4 verification receipt: [`verify_patch_b_v4/receipt.json`](../../artifacts/tests/og-v3-fix-f1/verify_patch_b_v4/receipt.json) ([`run_f1_verify_v4_qemu.py`](../../artifacts/tests/og-v3-fix-f1/run_f1_verify_v4_qemu.py))

---

## 1. Executive Summary of Root Cause

In physical ILCE-6400 menu-recorded `C0311.MP4` (`Patch B v3`, `177` sites, after Playback->Movie re-init):
- `CamPig`/`CamCore` `v_step_q12 = 6888` (`4016 -> 2160`) and `Y_START = 30` **worked** on physical silicon.
- However, rows `1830..1855` were 26 solid-black VBLANK rows (`1830 / 2160 * 4016 = 3402` lines, matching stock `3396` active lines = `1826.5 px`), and rows `1862..2159` repeated the top of the frame (`1862 / 2160 * 4016 = 3461.9` lines, matching `3466` lines = `1864.2 px`).

Offline binary scanning and full-system QEMU 4K 24p MMIO tracing under Patch B v3 (`diag_patch_b_v3`) prove the exact hardware root cause:

1. **`DrvSGC0` (`0xFC0A1120`) and `SGC1` (`0xF3120220..0420`) ALREADY ran at `VMAX = 2052` (`4104` lines) under Patch B v3:**
   - Exhaustive binary scan confirms zero other `(862, 1740)` or `(827, 1740)` timing pairs exist outside `TIMING_NTSC`/`TIMING_PAL`.
   - Under Patch B v3 in QEMU 4K 24p (`drive_key = 0x1F`), `0x63CE8C36` wrote `DrvSGC0 0xFC0A1120 = 0x02DA1007` (`hmax - 1 = 730 -> 731`, `vmax - 1 = 4103 -> 4104 = 2 * 2052`), and `0x63CD46F8` / `0x63771270` / `0x637717DE` wrote `SGC1 0xF3120220 = 0x02DA0803` (`731 x 2052`), `0xF3120320 = 0x05F70FE2` (`4066`), and `0xF3120420 = 0x03370FE2` (`4066`).
2. **The DFE front-end register-list applier (`0x63798458` / `str r2, [r3]` @ `0x63798466`) loaded 5 UNPATCHED stock 4K 24p/25p DFE sub-tables from descriptor `0x6454B828`:**
   - **`DrvSGC1` (`0x63E202E8`):** `0xFC0A1224 = 0x00000D8A` (**`3466`**), `0xFC0A1244 = 0x02F80D8A` (**`3466`**), `0xFC0A125C = 0x02F80D88` (**`3464`**) — directly explaining the **`~3462..3466` line frame wrap** (`1862 px`)!
   - **`Ifmt0` (`0x63E1FDF0`) & `Ifmt1` (`0x63E1E0FC`):** `0xFC0A1C20/1C44/1D44/1D74/1E88/1ECC = 3395` (**`3396 - 1`**), `0xFC0A1320/1344/1354/13BC/1C50/1C74/1420/1434/1D20/1D50/1E74/1E90 = 3451`, `0xFC0A143C = 3446`, `0xFC0A135C/137C/1454 = 3443`, plus `0xFC0A1C14/1D14 = 0x013C0101` (`hi = 316 = Y_START - 26`) — directly explaining why **active lines terminated at `3396` (`~1827..1830 px`) followed by VBLANK**!
   - **`DFE_D6` (`0x63E1EB40`):** `0xFC0AD620/D62C = 3446`, `0xFC0AD63C = 3444`, `0xFC0AD314 = 0x0009FE4F` (`654,927 = 190 * 3447 - 3`).
   - **`DFE_70` (`0x63E1EE14`):** `0xFC0A7018 = 0x0027F060` (`2,617,440 = 760 * 3444`, DFE output buffer stride x height).
3. **Why QEMU did not catch this earlier:** QEMU's `cxd90045_dfe.c` models `DrvSGC0` (`0xFC0A1120`) and `RdcW0`, not `DrvSGC1` (`0xFC0A1224`) or `Ifmt0/1` (`0xFC0A1C20`). On physical silicon, these 32 registers clamp the DFE output frame to `3396` active / `3466` total lines and wrap the `760 * 3444` DFE buffer even when `DrvSGC0`, `IMX284`, `SGC1`, and `CamPig`/`CamCore` all run at `4016`/`4104`.

---

## 2. Three-Way Hardware Formula Verification (`4K30` vs `4K24` vs `6K Full-Gate`)

Cross-checking the 4K 24p/25p DFE descriptor (`0x6454B828`) against 4K 30p (`0x6454BECC`, `Y_START = 650`, `Y_SIZE = 2780`, `dy = -616` vs 4K 24p) and Full-Gate Still (`0x6454BFF8`, `Y_SIZE = 4032`, `Y_START = 26`) proves every one of the 32 registers is an exact linear function of `Y_SIZE` (`dy = +624`: `3396 -> 4020`) and `Y_START` (`-312`: `342 -> 30`):

| Register Group | Formula (from `Y_SIZE` / `Y_START`) | 4K 30p (`2780` / `650`) | 4K 24p/25p Stock (`3396` / `342`) | 6K Full-Gate (`4020` / `30`) |
|---|---|---:|---:|---:|
| `DrvSGC1` `0xFC0A1224`, `1244` | `Y_SIZE + 70` | `2850` (`0x0B22`) | `3466` (`0x0D8A`) | **`4090` (`0x0FFA`)** |
| `DrvSGC1` `0xFC0A125C` | `Y_SIZE + 68` | `2848` (`0x0B20`) | `3464` (`0x0D88`) | **`4088` (`0x0FF8`)** |
| `Ifmt0`/`1` `1320/1344/1354/13BC/1C50/1C74/1420/1434/1D20/1D50/1E74/1E90` | `Y_SIZE + 55` | `2835` (`0x0B13`) | `3451` (`0x0D7B`) | **`4075` (`0x0FEB`)** |
| `Ifmt1` `143C`, `DFE_D6` `D620/D62C` | `Y_SIZE + 50` | `2830` (`0x0B0E`) | `3446` (`0x0D76`) | **`4070` (`0x0FE6`)** |
| `DFE_D6` `0xFC0AD63C` | `Y_SIZE + 48` | `2828` (`0x0B0C`) | `3444` (`0x0D74`) | **`4068` (`0x0FE4`)** |
| `Ifmt0`/`1` `135C/137C/1454` | `Y_SIZE + 47` | `2827` (`0x0B0B`) | `3443` (`0x0D73`) | **`4067` (`0x0FE3`)** |
| `Ifmt0`/`1` `1C20/1C44/1D44/1D74/1E88/1ECC` | `Y_SIZE - 1` | `2779` (`0x0ADB`) | `3395` (`0x0D43`) | **`4019` (`0x0FB3`)** |
| `Ifmt0`/`1` `0xFC0A1C14`, `1D14` (`hi16`) | `Y_START - 26` | `624` (`0x02700101`) | `316` (`0x013C0101`) | **`4` (`0x00040101`)** |
| `DFE_D6` `0xFC0AD314` | `190 * (Y_SIZE + 51) - 3` | `537,887` (`0x0008351F`) | `654,927` (`0x0009FE4F`) | **`773,487` (`0x000BCD6F`)** |
| `DFE_70` `0xFC0A7018` | `760 * (Y_SIZE + 48)` | `2,149,280` (`0x0020CBA0`) | `2,617,440` (`0x0027F060`) | **`3,091,680` (`0x002F2CE0`)** |

---

## 3. Patch B v4 Site Delta (`177 -> 209` Sites, Dual-Build Stock-Verified)

Patch B v4 consists of all `177` sites of Patch B v3 **plus 32 `U32` DFE register-table value sites** (100% stock-byte verified on both `dd8f8d0c` and `90d515cf`):

- Table bases (`dd8f8d0c` / `90d515cf`):
  - `dfe_drvsgc1`: `0x63E202E8` / `0x63E0DD60`
  - `dfe_ifmt0`: `0x63E1FDF0` / `0x63E0D868`
  - `dfe_ifmt1`: `0x63E1E0FC` / `0x63E0BB74`
  - `dfe_d6`: `0x63E1EB40` / `0x63E0C5B8`
  - `dfe_70`: `0x63E1EE14` / `0x63E0C88C`

| # | Group | MMIO Reg | `dd8f8d0c` PA | `90d515cf` PA | Stock (`U32`) | Patched (`U32`) |
|---:|---|---|---|---|---:|---:|
| 178 | `dfe_drvsgc1` | `0xFC0A1224` | `0x03e202fc` | `0x03e0dd74` | `0x00000d8a` | `0x00000ffa` |
| 179 | `dfe_drvsgc1` | `0xFC0A1244` | `0x03e2032c` | `0x03e0dda4` | `0x02f80d8a` | `0x02f80ffa` |
| 180 | `dfe_drvsgc1` | `0xFC0A125C` | `0x03e2035c` | `0x03e0ddd4` | `0x02f80d88` | `0x02f80ff8` |
| 181 | `dfe_ifmt0` | `0xFC0A1320` | `0x03e1fe0c` | `0x03e0d884` | `0x064f0d7b` | `0x064f0feb` |
| 182 | `dfe_ifmt0` | `0xFC0A1344` | `0x03e1fe44` | `0x03e0d8bc` | `0x05f50d7b` | `0x05f50feb` |
| 183 | `dfe_ifmt0` | `0xFC0A1354` | `0x03e1fe64` | `0x03e0d8dc` | `0x05f40d7b` | `0x05f40feb` |
| 184 | `dfe_ifmt0` | `0xFC0A135C` | `0x03e1fe74` | `0x03e0d8ec` | `0x05f50d73` | `0x05f50fe3` |
| 185 | `dfe_ifmt0` | `0xFC0A137C` | `0x03e1feb4` | `0x03e0d92c` | `0x05f00d73` | `0x05f00fe3` |
| 186 | `dfe_ifmt0` | `0xFC0A13BC` | `0x03e1ff34` | `0x03e0d9ac` | `0x0d7b0000` | `0x0feb0000` |
| 187 | `dfe_ifmt0` | `0xFC0A1C14` | `0x03e1ff84` | `0x03e0d9fc` | `0x013c0101` | `0x00040101` |
| 188 | `dfe_ifmt0` | `0xFC0A1C20` | `0x03e1ff94` | `0x03e0da0c` | `0x0d430000` | `0x0fb30000` |
| 189 | `dfe_ifmt0` | `0xFC0A1C44` | `0x03e1ffc4` | `0x03e0da3c` | `0x0d430000` | `0x0fb30000` |
| 190 | `dfe_ifmt0` | `0xFC0A1C50` | `0x03e1ffe4` | `0x03e0da5c` | `0x0d7b0030` | `0x0feb0030` |
| 191 | `dfe_ifmt0` | `0xFC0A1C74` | `0x03e2002c` | `0x03e0daa4` | `0x0d7b0030` | `0x0feb0030` |
| 192 | `dfe_ifmt1` | `0xFC0A1420` | `0x03e1e110` | `0x03e0bb88` | `0x064e0d7b` | `0x064e0feb` |
| 193 | `dfe_ifmt1` | `0xFC0A1434` | `0x03e1e128` | `0x03e0bba0` | `0x05ef0d7b` | `0x05ef0feb` |
| 194 | `dfe_ifmt1` | `0xFC0A143C` | `0x03e1e138` | `0x03e0bbb0` | `0x05ef0d76` | `0x05ef0fe6` |
| 195 | `dfe_ifmt1` | `0xFC0A1454` | `0x03e1e168` | `0x03e0bbe0` | `0x05ef0d73` | `0x05ef0fe3` |
| 196 | `dfe_ifmt1` | `0xFC0A1D14` | `0x03e1e1b0` | `0x03e0bc28` | `0x013c0101` | `0x00040101` |
| 197 | `dfe_ifmt1` | `0xFC0A1D20` | `0x03e1e1b8` | `0x03e0bc30` | `0x0d7b0000` | `0x0feb0000` |
| 198 | `dfe_ifmt1` | `0xFC0A1D44` | `0x03e1e1e8` | `0x03e0bc60` | `0x0d430000` | `0x0fb30000` |
| 199 | `dfe_ifmt1` | `0xFC0A1D50` | `0x03e1e200` | `0x03e0bc78` | `0x0d7b0000` | `0x0feb0000` |
| 200 | `dfe_ifmt1` | `0xFC0A1D74` | `0x03e1e230` | `0x03e0bca8` | `0x0d430000` | `0x0fb30000` |
| 201 | `dfe_ifmt1` | `0xFC0A1E74` | `0x03e1e270` | `0x03e0bce8` | `0x0d7b0000` | `0x0feb0000` |
| 202 | `dfe_ifmt1` | `0xFC0A1E88` | `0x03e1e298` | `0x03e0bd10` | `0x05ef0d43` | `0x05ef0fb3` |
| 203 | `dfe_ifmt1` | `0xFC0A1E90` | `0x03e1e2a8` | `0x03e0bd20` | `0x0d7b0000` | `0x0feb0000` |
| 204 | `dfe_ifmt1` | `0xFC0A1ECC` | `0x03e1e320` | `0x03e0bd98` | `0x05ef0d43` | `0x05ef0fb3` |
| 205 | `dfe_d6` | `0xFC0AD620` | `0x03e1eb54` | `0x03e0c5cc` | `0x05f00d76` | `0x05f00fe6` |
| 206 | `dfe_d6` | `0xFC0AD62C` | `0x03e1eb64` | `0x03e0c5dc` | `0x05ef0d76` | `0x05ef0fe6` |
| 207 | `dfe_d6` | `0xFC0AD63C` | `0x03e1eb74` | `0x03e0c5ec` | `0x3ffe0d74` | `0x3ffe0fe4` |
| 208 | `dfe_d6` | `0xFC0AD314` | `0x03e1ebd4` | `0x03e0c64c` | `0x0009fe4f` | `0x000bcd6f` |
| 209 | `dfe_70` | `0xFC0A7018` | `0x03e1ee30` | `0x03e0c8a8` | `0x0027f060` | `0x002f2ce0` |

---

## 4. Offline Verification Receipts (Unicorn & Full-System QEMU 4K 24p)

### 4.1 Unicorn Cortex-A5 Thumb-2 Proof (`patch_b_v4_unicorn_receipt.json`)
- Executed the firmware's own DFE register-list applier (`0x63798458` in `dd8f8d0c`, `0x63789740` in `90d515cf`) over all 5 patched DFE sub-tables on both builds.
- **Result:** `32/32` target MMIO registers written with exact patched 6K Full-Gate values on **both** `dd8f8d0c` and `90d515cf` (`0` mismatches).

### 4.2 Full-System QEMU 4K 24p (`dd8f8d0c`) A/B Proof (`verify_patch_b_v4/receipt.json`)

| Subsystem / Register | Patch B v3 (`177` sites, `diag_patch_b_v3`) | Patch B v4 (`209` sites, `verify_patch_b_v4`) |
|---|---|---|
| Tiny applier status | `OG_APPLY_OK` (`177/177`) | **`OG_APPLY_OK` (`209/209`)** |
| `DrvSGC0` `0xFC0A1120` | `0x02DA1007` (`731 x 4104`) | **`0x02DA1007` (`731 x 4104`)** |
| `SGC1` `0xF3120220 / 0320 / 0420` | `0x02DA0803` (`2052`) / `4066` / `4066` | **`0x02DA0803` (`2052`) / `4066` / `4066`** |
| `DrvSGC1` `0xFC0A1224 / 1244 / 125C` | `3466 / 3466 / 3464` (**STALE STOCK**) | **`4090 / 4090 / 4088` (`0x0FFA / 0x0FF8`)** |
| `Ifmt0` `0xFC0A1320 / 1C14 / 1C20` | `3451 / 316 / 3395` (**STALE STOCK**) | **`4075 / 4 / 4019` (`0x0FEB / 0x00040101 / 0x0FB3`)** |
| `Ifmt1` `0xFC0A1420 / 1D14 / 1D44 / 1ECC` | `3451 / 316 / 3395 / 3395` (**STALE STOCK**) | **`4075 / 4 / 4019 / 4019`** |
| `DFE_D6` `0xFC0AD620 / D63C / D314` | `3446 / 3444 / 0x0009FE4F` (**STALE STOCK**) | **`4070 / 4068 / 0x000BCD6F`** |
| `DFE_70` `0xFC0A7018` | `0x0027F060` (`760 * 3444`, **STALE**) | **`0x002F2CE0` (`760 * 4068`)** |
| `CamPig` & `CamCore` `in_h / v_step_q12` | `4016 / 6888` (`0x1AE8`) | **`4016 / 6888` (`0x1AE8`)** |
| Expected timing/DFE register match | `4/36` (`32` stale stock DFE writes) | **`36/36` (`0` mismatches, `0` stale `1740`/`3395`..`3466` hits)** |
| `Lost CAMOUT_V` / `fatal_logs.passed` | `0` / `true` | **`0` / `true`** |
| LiveView non-black (during / after REC) | active | **`305,163 px` / `306,960 px`** |
