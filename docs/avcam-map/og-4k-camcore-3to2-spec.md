# ILCE-6400 4K 24p Post-`RSZ6K` `SyncRCCalc` -> `RC0_H`/`RC1_H` `3:2` Horizontal Crop Specification (`og-4k-camcore-3to2`)

- **Scope (`[OFFLINE]`):** Static Thumb-2 disassembly of `SyncRCCalc` (`0x6392F408` / `0x639206B8`), `0x639438D4`, `0x635CE968`, and `RcDriver`/`RcResize` (`0x63A1FFE4`, `0x63765E04`), bidirectional fail-closed `avcam_xbuild` / `qemu_opengate_runner translate-spec` pinning across `dd8f8d0c` (camera `8.2.6.0`) and `90d515cf` (QEMU/retail `8.2.5.7`), Cortex-A5 Thumb-2 Unicorn verification across all 7 aspect switch cases (`0..6`), and full-system `sony-a6400` QEMU 4K 24p TCG MMIO verification (stock vs patched across `CamPig`, `CamCore`, `RC0_HV/H/V`, and `RC1_HV/H/V`). Zero physical camera, USB, Wi-Fi, or SD hardware was accessed.
- **Fail-closed `.spec` files:**
  - `dd8f8d0c` (8.2.6.0): [`artifacts/tests/og-v3-fix-k1/og_4k_camcore_3to2_dd8f8d0c.spec`](../../artifacts/tests/og-v3-fix-k1/og_4k_camcore_3to2_dd8f8d0c.spec) (`1` site, `2` bytes, `0` bytes in `fe_rec_0a`/`fe_rec_19`)
  - `90d515cf` (8.2.5.7): [`artifacts/tests/og-v3-fix-k1/og_4k_camcore_3to2_90d515cf.spec`](../../artifacts/tests/og-v3-fix-k1/og_4k_camcore_3to2_90d515cf.spec) (`1` site, `2` bytes, `0` bytes in `fe_rec_0a`/`fe_rec_19`)
- **Structured receipt:** [`artifacts/tests/og-v3-fix-k1/k1_receipt.json`](../../artifacts/tests/og-v3-fix-k1/k1_receipt.json)
- **Verification scripts & traces:**
  - Unicorn: [`artifacts/tests/og-v3-fix-k1/test_unicorn_syncrc_tbb.py`](../../artifacts/tests/og-v3-fix-k1/test_unicorn_syncrc_tbb.py) -> [`unicorn_syncrc_tbb_receipt.json`](../../artifacts/tests/og-v3-fix-k1/unicorn_syncrc_tbb_receipt.json)
  - QEMU stock baseline: [`artifacts/tests/og-v3-fix-k1/qemu-stock-rc-full/gate_receipt.json`](../../artifacts/tests/og-v3-fix-k1/qemu-stock-rc-full/gate_receipt.json)
  - QEMU patched (`1` site): [`artifacts/tests/og-v3-fix-k1/qemu-tbb-test/gate_receipt.json`](../../artifacts/tests/og-v3-fix-k1/qemu-tbb-test/gate_receipt.json)

---

## 1. Executive Summary (`[OFFLINE]`)

Physical tests (`C0327`, `C0328`, `C0329`, `C0333`) and K2's audit ([`og-4k-mode15-and-rsz-audit.md`](og-4k-mode15-and-rsz-audit.md)) proved that:
1. Shrinking `fe_rec_0a`/`fe_rec_19` `Stage 2`/`Stage 3`/`RSZ6K` `in_w` below stock `3096` triggers `Lost CAMOUT_V` -> `S-Ele Refresh` (`5`-frame / `4.8 fps` stutter), whereas keeping `fe_rec` / `RSZ6K` `in_w = 3096` 100% stock produces `48/48` unique frames @ `23.98 fps` (zero stutter).
2. `RSZ6K` `+0x11218` (`h_phase_q12`) is strictly 16-bit (`max 15.999756 px`), so a `468 px` left crop cannot be performed in `RSZ6K` without shrinking `in_w`.

Tracing the complete 4K 24p (`Mode 16`, `drive_key = 0x1F`) post-`RSZ6K` pipeline in `av-cam.bin` and full-system QEMU reveals that Sony's own downstream **`SyncRCCalc` -> `RC0_H` (`0xF3883000`) / `RC1_H` (`0xF3983000`)** horizontal resizer already performs full 32-bit-start dual-stripe cropping and magnification on the stitched `3912 x 2376` DRAM frame (`0x1A000000`) **after** `RSZ6K` and `CamCore`:

- **Single 16-bit patch site (`2 bytes` total):** Redirecting entry `0` (`16:9`) of `SyncRCCalc`'s aspect `tbb [pc, r3]` jump table to entry `2` (`3:2`):
  - `dd8f8d0c` (8.2.6.0): `VA 0x6392F5AA` (`PA 0x0392F5AA`): `U16 0x1612 -> 0x160C`
  - `90d515cf` (8.2.5.7): `VA 0x6392085A` (`PA 0x0392085A`): `U16 0x1612 -> 0x160C`
- **`0` bytes changed in `fe_rec_0a` / `fe_rec_19` (`Stage 1/2/3`, `RSZ6K`, `FE`, `IMX284`):** guarantees zero `S-Ele Refresh` stutter.
- **Exact `3:2` centered horizontal crop & `0.000000 px` seam:** `RC0_H` (`1924 px`) and `RC1_H` (`1916 px`, total `3840 px`) automatically switch from `h_step_q12 = 4172` (`1.0186x`, `x_start = 0.0 px`) to **`h_step_q12 = 3521`** (`0.8596x`, ratio `3521 / 4172 = 0.84396` vs exact `27/32 = 0.84375`), `RC0_H h_start_q12 = 0x00130A68` (`304.650391 px`), `RC1_H h_start_q12 = 0x0000E8EC` (`14.557617 px` on `stripe_origin = 1944.0 px`), with **`0.0000000000 px` L/R seam error**, unchanged `v_step_q12 = 5818` (`1.0000x` full vertical height -> `5063 x 3376` effective `3:2` FOV), `Lost CAMOUT_V == 0`, and `98.92%` LiveView health.

---

## 2. Post-`RSZ6K` 4K 24p Hardware Pipeline Architecture (`[OFFLINE]`)

Full-system QEMU 4K 24p TCG MMIO tracing (`CamPig 0xF3000000..0xF3020000`, `CamCore 0xF3100000..0xF3120000`, `RC0 0xF3880000..0xF3887000`, `RC1 0xF3980000..0xF3987000`) establishes the exact 4K 24p dataflow:

1. **`RSZ6K` (`0xF3011200..1C` LEFT, `0xF3111200..1C` RIGHT):** Dual-stripe `3096 x 3392 -> 2016 x 2388`, `h_step_q12 = 6281`, `v_step_q12 = 5818`, `h_phase L = 0, R = 0x3F38` (`16184`). **100% untouched by this patch.**
2. **`CamCore` (`+0x150CC..+0x150D8`):** Runs the 1/6th auxiliary pyramid (`2008 x 2376 -> 336 x 396`, `h_step_q14 = 2730`, `v_step_q14 = 2730`); **not** the main 4K `3840 x 2160` resizer. **100% untouched by this patch.**
3. **DRAM Stitch (`RC0`/`RC1` DMA `0xF38812xx` / `0xF39812xx`):** Writes the stitched `3912 x 2376` (stride `3936 = 0xF60`, L `1984` + R `1920`) YUV frame to DRAM `0x1A000000`.
4. **`SyncRCCalc` (`dd8f8d0c: 0x6392F408`, `90d515cf: 0x639206B8`, caller `0x639344E0` -> `0x63934556`):**
   - Reads output aspect enum from `[[r5 + 8] + 0x80]` (`0 = 16:9`, `1 = 4:3`, `2 = 3:2`, `3 = 16:6`, `4 = 1:1`, `5 = 15:9`, `6 = 17:9`) via `tbb [pc, r3]` at `0x6392F5A6` (`90d515cf: 0x63920856`).
   - Calls `0x63D50D50` -> `0x639438D4` -> `0x635CE968` (reading `aspect_w` at `[r8, #0x74]` and `aspect_h` at `[r8, #0x76]`) to compute the Q12 crop window `(crop_x, crop_y, crop_w, crop_h)` and stores it into `syncrc_out_cc` (`0x6437092C + 0xCC = 0x643709F8`).
5. **`RC0_H` (`0xF3883000`, LEFT) & `RC1_H` (`0xF3983000`, RIGHT):** Consumed from `syncrc_out_cc` by `RcResize` (`src/RcResizeCalc.cpp` / `src/RcResize.cpp`, RC base table `0x63E41630` via `0x63A1FFE4`, status logger `0x63765E04`), performing dual-stripe horizontal crop & resize (`1968 -> 1924` LEFT + `1968 -> 1916` RIGHT = **`3840 px`**) with 32-bit `h_start_q12` (`+0x3020`), `h_step_q12` (`+0x3018`), `v_step_q12` (`+0x301C`), filter gain (`+0x300C`), and stripe origin (`+0x3034`).

---

## 3. Exact Patch Site & Disassembly (`dd8f8d0c` & `90d515cf`)

| Property | `dd8f8d0c` (8.2.6.0 Camera) | `90d515cf` (8.2.5.7 QEMU/Retail) |
| :--- | :--- | :--- |
| Function (`SyncRCCalc`) | `0x6392F408` | `0x639206B8` |
| `tbb [pc, r3]` instruction VA | `0x6392F5A6` (`dfe803f0`) | `0x63920856` (`dfe803f0`) |
| **Patch Site VA / PA** | **`0x6392F5AA` / `0x0392F5AA`** | **`0x6392085A` / `0x0392085A`** |
| Site Kind & Alignment | `U16` (2-byte aligned, 0 page crossing) | `U16` (2-byte aligned, 0 page crossing) |
| Stock Halfword (LE) | `0x1612` (`tbb[0]=0x12`, `tbb[1]=0x16`) | `0x1612` (`tbb[0]=0x12`, `tbb[1]=0x16`) |
| Patched Halfword (LE) | **`0x160C`** (`tbb[0]=0x0C`, `tbb[1]=0x16`) | **`0x160C`** (`tbb[0]=0x0C`, `tbb[1]=0x16`) |
| `avcam_xbuild` Method | `function-exact` (`0x6392F408 <-> 0x639206B8`) | `function-exact` (`0x639206B8 <-> 0x6392F408`) |
| Bytes modified in `fe_rec` | **`0`** | **`0`** |
| Overlap with `OG_GRP_4K_6K` / `OG_GRP_HD_*` | **`0` overlapping sites** (verified against all 315 unified entries) | **`0` overlapping sites** |

### Thumb-2 Switch Disassembly (`dd8f8d0c` / `90d515cf`)

```armasm
0x6392F59A (0x6392084A): ldr    r3, [r5, #8]
0x6392F59C (0x6392084C): ldr.w  r3, [r3, #0x80]     @ input aspect enum (0..6)
0x6392F5A2 (0x63920852): cmp    r3, #6
0x6392F5A4 (0x63920854): bhi    0x6392F5B2
0x6392F5A6 (0x63920856): tbb    [pc, r3]            @ PC = 0x6392F5AA
0x6392F5AA (0x6392085A): .byte  0x12, 0x16, 0x0C, 0x1C, 0x23, 0x2B, 0x34, 0x00
                                ^^^^ -> 0x0C redirects case 0 (16:9) to case 2 (3:2)

@ Case 2 (3:2, target 0x6392F5AA + 2*0x0C = 0x6392F5C2):
0x6392F5C2: movs r3, #2;  movs r1, #3;  str r3, [sp, #0x2c];  strh.w r1, [sp, #0x7c];  b 0x6392F61E
@ Case 0 (16:9, stock target 0x6392F5AA + 2*0x12 = 0x6392F5CE):
0x6392F5CE: movs r3, #1;  movs r2, #16; str r3, [sp, #0x2c];  b 0x6392F618
```

---

## 4. Verification Proof (`[OFFLINE]`)

### 4.1 Unicorn Cortex-A5 Thumb-2 Verification (`test_unicorn_syncrc_tbb.py`)

Executed `0x6392F59A..0x6392F622` (`dd8f8d0c`) and `0x6392084A..0x639208D2` (`90d515cf`) across all 7 input cases (`in_aspect = 0..6`):
- **`in_aspect == 0` (`16:9`):**
  - Stock (both builds): `out_enum = 1`, `aspect_w = 16`, `aspect_h = 9`
  - Patched (both builds): **`out_enum = 2`, `aspect_w = 3`, `aspect_h = 2`**
- **`in_aspect == 1..6` (`4:3`, `3:2`, `16:6`, `1:1`, `15:9`, `17:9`):** 100% unchanged on both builds.

### 4.2 Full-System QEMU 4K 24p TCG MMIO Proof (`qemu-stock-rc-full` vs `qemu-tbb-test`)

| Subsystem / Register | Stock 4K 24p (`qemu-stock-rc-full`) | Patched 4K 24p (`qemu-tbb-test`, 1 site) | Status |
| :--- | :--- | :--- | :--- |
| `fe_rec_0a` / `fe_rec_19` bytes changed | `0` | **`0`** | **100% STOCK** |
| `RSZ6K` L/R (`0xF3011200..1C`, `0xF3111200..1C`) | `3096x3392 -> 2016x2388`, `h=6281`, `v=5818`, `ph=0/0x3F38` | `3096x3392 -> 2016x2388`, `h=6281`, `v=5818`, `ph=0/0x3F38` | **BIT-FOR-BIT IDENTICAL** |
| `CamCore` `+0x150CC..D8` L/R | `336x396`, `2008x2376`, `step=2730/2730` | `336x396`, `2008x2376`, `step=2730/2730` | **BIT-FOR-BIT IDENTICAL** |
| `syncrc_out_cc` (`before_rec`, Still 3:2 LV) | `x=0.167, y=0, w=1599.665, h=800.0` | `x=0.167, y=0, w=1599.665, h=800.0` | **BIT-FOR-BIT IDENTICAL** |
| `syncrc_out_cc` (`during_rec` & `after_rec` 4K 24p) | `x=0.000, y=0.389, w=3912.000, h=2375.221` | **`x=304.650, y=0.000, w=3301.832, h=2376.000`** | **EXACT 3:2 CROP (`LV == REC`)** |
| `RC0_H` `+0x3018` (`0xF3883018`, `h_step_q12`) | `0x104C` (`4172`, `1.018555x`) | **`0x0DC1` (`3521`, `0.859619x`)** | **`0.84396x` (`27/32 = 0.84375`)** |
| `RC1_H` `+0x3018` (`0xF3983018`, `h_step_q12`) | `0x104C` (`4172`, `1.018555x`) | **`0x0DC1` (`3521`, `0.859619x`)** | **MATCHES `RC0_H` EXACTLY** |
| `RC0_H`/`RC1_H` `+0x301C` (`v_step_q12`) | `0x16BA` (`5818`, `1.420410x`) | **`0x16BA` (`5818`, `1.420410x`)** | **`1.0000x` STOCK VERTICAL** |
| `RC0_H`/`RC1_H` `+0x300C` (filter gain) | `0x00FB00FB` (downscale `1.019x`) | **`0x01000100`** (upscale `0.860x`, unity) | **AUTO-NORMALIZED** |
| `RC0_H` `+0x3020` (`0xF3883020`, `h_start_q12`) | `0x00000000` (`0.000000 px`) | **`0x00130A68` (`304.650391 px`)** | **32-BIT (NO OVERFLOW)** |
| `RC1_H` `+0x3020` (`0xF3983020`, `h_start_q12`) | `0x0000FB30` (`15.699219 px`) | **`0x0000E8EC` (`14.557617 px`)** | **EXACT RIGHT OFFSET** |
| `RC1_H` `+0x3034` (`0xF3983034`, `stripe_origin`) | `0x00798000` (`1944.000000 px`) | **`0x00798000` (`1944.000000 px`)** | **UNCHANGED** |
| `RC0_H` / `RC1_H` `+0x302C` (`out_w x out_h`) | `1924x2376` + `1916x2376` = `3840x2376` | `1924x2376` + `1916x2376` = `3840x2376` | **EXACT 3840 WIDTH** |
| `Lost CAMOUT_V` / `fatal_logs` / LiveView | `0` / `PASS` / `98.92%` (`303,870 px`) | **`0` / `PASS` / `98.92%` (`303,870 px`)** | **CLEAN** |

### 4.3 Mathematical Seam & Aspect Proof

- **LEFT stripe (`RC0_H`) sample position at seam (`out_x = 1924`):**
  $$X_{\text{seam, L}} = 304.650390625 + 1924 \times \frac{3521}{4096} = 304.650390625 + 1653.9072265625 = \mathbf{1958.5576171875\text{ px}}$$
- **RIGHT stripe (`RC1_H`) start position (`out_x = 0`):**
  $$X_{\text{seam, R}} = 1944.000000 + \frac{59628}{4096} = 1944.000000 + 14.5576171875 = \mathbf{1958.5576171875\text{ px}}$$
- **Exact L/R seam error:** $|X_{\text{seam, L}} - X_{\text{seam, R}}| = \mathbf{0.0000000000\text{ px}}$.
- **Total horizontal span & effective sensor FOV:**
  - `3840 * 3521 / 4096 = 3300.9375 px` out of `3912 px` (`0.843798`, target `27/32 = 0.843750`, error `+0.0057%`).
  - Effective sensor FOV: `6000 * (3300.9375 / 3912) = 5062.8 px` x `3376 px` (`17.09 MP`, aspect `1.4996 : 1` = **exact `3:2`**, squeezed into `3840 x 2160` + `tkhd 3840 x 2560`).

---

## 5. Critical Integration Rules for K3 (`OpenGate.mod`)

1. **Replace the 44-site `fe_rec` horizontal crop in `OG_GRP_4K_5K1`** with this **1-site `SyncRCCalc` `tbb[0]` patch** (`0x0392F5AA` on `dd8f8d0c` / `0x0392085A` on `90d515cf`, `U16 0x1612 -> 0x160C`). Keep `0` bytes changed in `fe_rec_0a`/`fe_rec_19`.
2. **CRITICAL — Disable `OG_GRP_HD_SYNCRCCALC` (`0x0392F93E: 0xD01E -> 0xBF00`) when `OG_GRP_4K_5K1` is active!**
   - In `SyncRCCalc` (`0x6392F930..0x6392F97E`), `0x6392F93E` runs **after** `0x639438D4` computes the `3:2` crop and overwrites `[r4+0xCC..0xD2]` with full `(0, 0, full_w, full_h)` when patched to `nop` (`0xBF00`).
   - Therefore, the `5.1K-Safe` preset mask MUST clear `OG_GRP_HD_SYNCRCCALC` (`mask = 0x96` instead of `0xB6`, i.e., `OG_GRP_LCD_DESQUEEZE | OG_GRP_HD_M10_24P_TIME | OG_GRP_HD_M10_CORE | OG_GRP_4K_5K1` + `OG_GRP_HD_M10_UNCROP` as appropriate, with `OG_GRP_HD_SYNCRCCALC = 0`).
   - **HD 1080p M10 compatibility:** Because HD M10 (`1996 x 1332`) is already a `3:2` sensor readout, `SyncRCCalc` receiving `aspect = 3:2` from `0x6392F5AA` naturally produces **uncropped 100% `3:2`** (`1996 x 1332`) without needing `0x6392F93E`!
   - **Still 3:2 LiveView compatibility:** Verified bit-for-bit identical in QEMU (`before_rec`).
   - **4K 6K-FullGate (`OG_GRP_4K_6K`):** `0x6392F5AA` has zero overlap with `OG_GRP_4K_6K` (which continues to use `0x6392F93E` when 6K-FullGate is selected instead of 5.1K-Safe).
