# ILCE-6400 4K `Mode 15` (`0x13`) & `RSZ6K` / `DFE` `in_w = 3096` Audit (`og-4k-mode15-and-rsz-audit`)

- **Scope (`[OFFLINE]`):** Static binary and SQLite structural analysis of both `dd8f8d0c` (8.2.6.0 physical camera build: `artifacts/hardware/av-cam-camera-original.bin`) and `90d515cf` (8.2.5.7 QEMU/map build: `artifacts/qemu-a6400/capture-20261117/run/av-cam.bin`), Thumb-2 disassembly of the `RSZ6K` (`+0x00800/+0x11200`), `Stage 2` (`+0x00900`), `Ifmt0` (`+0x00300`), `S-Ele Refresh` (`0x639077DC`), `Lost CAMOUT_V` (`0x63907D00`), and `GetInfo_MainLsi` (`0x63909DAC` / `0x63D4DA60`) routines, `DFE Ifmt0/Ifmt1` (`0xFC0A13xx..1Exx`) register-list inspection, and full-system QEMU stock 4K 24p MMIO trace verification (`artifacts/tests/og-v3-fix-s2/qemu-stock-4k24p/trace.jsonl`). Zero physical camera, USB, Wi-Fi, or SD hardware was accessed.
- **Structured audit receipt:** [`artifacts/tests/og-v3-fix-k2/k2_audit_receipt.json`](../../artifacts/tests/og-v3-fix-k2/k2_audit_receipt.json)
- **Analysis scripts:** [`artifacts/tests/og-v3-fix-k2/`](../../artifacts/tests/og-v3-fix-k2/)

---

## Executive Verdict & Recommendation for K3

1. **`Mode 15` (`4K 30p`, `drive_key = 0x13`, `4896x2760`) is conclusively DUAL-STRIPE (`Ch = 2`, `L = 2744`, `R = 2736`) and CANNOT perform a `3:2` crop (`4140x2760 -> 3840x2160`) in `RSZ6K` without shrinking `in_w`:** both `LEFT` (`+378 px -> 0x0017A000`) and `RIGHT` (`+41.11 px -> 0x000291C0`) overflow `RSZ6K`'s 16-bit `h_phase_q12` register (`max 15.999756 px`). While `Mode 15` can be re-timed/routed to `24p`, it loses `-33.2%` sensor area (`11.43 MP` vs `17.10 MP`, `1.22x` crop) and still requires post-`RSZ6K` `CamCore` cropping anyway.
2. **`RSZ6K` (`+0x11200..+0x1121C`) has NO integer `x_start` register, and hardware `+0x11218` (`h_phase_q12`) is strictly 16-bit (`[15:0]`, Q4.12, `0..15.999756 px`):** proven by `0x6375F1AC`/`0x6375F1CC` disassembly and physical `C0328.MP4` (`RIGHT 0x0000E7D8 = 14.49 px` worked with bit 15 set; `LEFT 0x001D4000 = 468.0 px` discarded bits `[31:16]`, wrapping to `0x4000 = 4.0 px ~= 0`).
3. **Why both v2 (`C0327`/`C0329`) and v3 (`C0333`) triggered `S-Ele Refresh` (`4.8 fps`) when shrinking `in_w` from `3096` to `2624`:** `Lost CAMOUT_V` (`0x63907D00` -> latch `0x644B02B9 := 1`) directly invokes `0x639077DC` (`FW: S-Ele Refresh!`), which resets the sensor/pipeline on a 5-frame (`208 ms`, `4.8 fps`) cadence. Both v2 (in Stage 3 `+0x00B00`: `RIGHT +0x00B38 = 753 > +0x00B34 = 660`, `372 px` past line end, `448 px` L/R skew) and v3 (in Stage 2 `+0x00900`: `RIGHT +0x00938 = 1567` and `+0x0093C = 1549 > +0x00934 = 1353`, `428/392 px` past line end, `392 px` L/R skew) violated the same `HD_sync < x_end` hardware invariant one stage apart.
4. **No pre-`RSZ6K` `DFE`/`Ifmt0` `x_start` shift exists for 4K 24p (`in_w = 3096`):** `DFE Ifmt0/Ifmt1` (`0xFC0A13xx..1Exx`) frames the full `6080 px` sensor line (not per-stripe); `CamPig +0x00300` (`fe+0x108..+0x140`) is **not executed** in 4K 24p (`0` MMIO writes in `qemu-stock-4k24p/trace.jsonl`); and `Stage 1 (+0x00400)` has only `64 px` of horizontal margin (`3232 -> 3168`).
5. **Recommendation for K3:** **Adopt K1's post-`RSZ6K` `CamCore` (`SyncRCCalc` / `Q14StepPhase` / `CamCore +0x150CC..+0x150D8`) 3:2 crop exclusively.** It leaves `100%` of `FE` / `DFE` / `Stage 1–3` / `RSZ6K` untouched (`0` bytes changed in `fe_rec`), guarantees zero `S-Ele Refresh` stutter and zero seam (matching stock Clear Image Zoom / Digital Zoom), and preserves the full `5064x3376` (`17.10 MP`) 24p readout. No pre-`RSZ6K` `.spec` is emitted because none can beat K1.

---

## Part A — `Mode 15` (`4K 30p`, `drive_key = 0x13`, `4896x2760`) Audit

### A.1 Conclusive Dual-Stripe Proof (`dd8f8d0c` & `90d515cf`)

Both firmware builds are **byte-identical** (`0 / 0x540` byte diffs on both `fe_rec` records, identical `CONFIG_TABLE` / `SIZE_ROWS` / `TIMING_NTSC` / `TIMING_PAL`):

| Property | `Mode 15` (`4K 30p`, `0x13`, col 10) | `Mode 16` (`4K 24p`, `0x1F`, col 11) |
| --- | --- | --- |
| `CONFIG_TABLE` channels (`Ch`) / bits | **`2` (dual-stripe)** / 11-bit | `2` (dual-stripe) / 11-bit |
| `SIZE_ROWS` active Bayer (`W x H`) | `4896 x 2760` (`13.51 MP`, `16:9`) | `6000 x 3376` (`20.26 MP`, `16:9`) |
| `TIMING_NTSC` `(H, V)` @ 36 MHz | `(840, 1430)` = `29.9700 Hz` | `(862, 1740)` = `24.0019 Hz` |
| `TIMING_PAL` `(H, V)` @ 36 MHz | `(900, 1600)` = `25.0000 Hz` | `(862, 1740)` = `24.0019 Hz` |
| `fe_rec` LEFT (`dd8f8d0c` / `90d515cf`) | `0x63E13454` / `0x63E00ECC` (`0` diffs) | `0x63E14E94` / `0x63E0290C` (`0` diffs) |
| `fe_rec` RIGHT (`dd8f8d0c` / `90d515cf`) | `0x63E13ED4` / `0x63E0194C` (`0` diffs) | `0x63E15E54` / `0x63E038CC` (`0` diffs) |
| `Stage 1` (`+0x00400`) `in -> out` | L `2880 -> 2816`, R `2848 -> 2784` | L/R `3232 -> 3168` |
| `Stage 2` (`+0x00900`) `in -> out` | L `2816 -> 2816` (`+16` pad), R `2784 -> 2784` (`+16` pad) | L/R `3168 -> 3104` |
| `Stage 3` (`+0x00B00`) `in -> out` | L `2832 -> 2744` (`[4..689]`), R `2800 -> 2736` (`[12..695]`) | L/R `3104 -> 3096` (`[0..773]`, `[2..775]`) |
| `RSZ6K` (`+0x11204..10`) `in -> out` | L `2744x2776`, R `2736x2776` `-> 2224x2388` | L/R `3096x3392 -> 2016x2388` |
| `RSZ6K` `h_step_q12 / v_step_q12` | `5038 / 4761` (`1.22998x / 1.16235x`) | `6281 / 5818` (`1.53345x / 1.42041x`) |
| `RSZ6K` `h_phase_q12` (`+0x11218`) | L `0`, R `1824` (`0x0720` = `0.4453125 px`) | L `0`, R `16184` (`0x3F38` = `3.951172 px`) |
| `CamCore` stitch `out_x` (`+0x00AB0`) | `1776` (`L=[12..2027]`, `R=[2028..3987]`, total `3976`) | `1912` (`L=[8..1975]`, `R=[1976..3919]`, total `3912`) |

**Stock `Mode 15` seam verification:** At `out_x = 1776`, `LEFT` samples `1776 * 5038 / 4096 = 2184.4453125 px`; `RIGHT` starts at `fe+0x0EC (2136) + Stage3_x0 (12 * 4 = 48) + h_phase (1824 / 4096 = 0.4453125) = 2184.4453125 px` (`0.000000 px` error).

### A.2 Can `Mode 15` Achieve `3:2` (`4140x2760 -> 3840x2160`) Without Shrinking `in_w`?

**No — strictly impossible in `RSZ6K`:**
- Centered `3:2` crop width at `H = 2760`: `crop_w = 2760 * 3 / 2 = 4140 px`, requiring a left/right margin of `X_L0 = (4896 - 4140) / 2 = 378 px`.
- Required `h_step_q12 = round(5038 * 4140 / 4896) = 4260` (`1.04004x`).
- **LEFT stripe overflow:** `X_L0 = 378 px -> h_phase_q12 = 378 * 4096 = 1,548,288 = 0x0017A000`. Hardware `+0x11218` is 16-bit (`max 0xFFFF = 15.999756 px`), so `0x0017A000` wraps to `0xA000 = 10.0 px`!
- **RIGHT stripe overflow:** At `out_x = 1776`, `X_seam = 378 + 1776 * 4260 / 4096 = 2225.109375 px`, which is `+41.109375 px` past `RIGHT`'s stock `RSZ6K` origin (`2184 px`) -> `h_phase_q12 = 41.109375 * 4096 = 168,384 = 0x000291C0` — **overflows 16-bit `+0x11218` on `RIGHT` as well!**

### A.3 Can `Mode 15` Be Routed & Timed for `24p`?

- **Technically yes:** `GetInfo_MainLsi.cpp` 24p dispatcher (`0x63909DAC` in `dd8f8d0c` / `0x638FB05C` in `90d515cf`) selects `drive_key = 0x1F` via `movs r1, #0x1f` (`0x63909DD0`) and returns `0x1F`; redirecting to `0x13` and changing `TIMING_NTSC[15]` from `(840, 1430) = 29.9700 Hz` to `(1050, 1430) = 23.9760 Hz` (or `(840, 1787) = 23.9827 Hz`) yields exact `24p` timing.
- **Practically pointless:** Even routed to `24p`, `Mode 15` cannot crop in `RSZ6K` without shrinking `in_w` (Section A.2), so it still requires post-`RSZ6K` `CamCore` cropping — while throwing away **`-33.2%` pixel area** (`4140x2760 = 11.43 MP` vs `Mode 16`'s `5064x3376 = 17.10 MP`, a `1.22x` linear crop penalty).

---

## Part B — `LEFT RSZ6K` `in_w = 3096` `x_start` / Phase & `S-Ele Refresh` Audit

### B.1 Exact `RSZ6K` Register Layout & Hardware Bit-Width of `h_phase_q12` (`+0x11218`)

Disassembly of the `+0x00800`/`RSZ6K` MMIO copy loop (`0x6375F1AC` in `90d515cf` / `0x6376DEC4` in `dd8f8d0c`, offset table `0x6452B96C`, 13 words) and its shadow packer (`0x6375F1CC` in `90d515cf` / `0x6376DEE4` in `dd8f8d0c`) confirms the complete register set:

| `fe_rec` Offset | MMIO Offset | Packed Expression in `0x6375F1CC` (`90d515cf`) / `0x6376DEE4` (`dd8f8d0c`) | Notes |
| --- | --- | --- | --- |
| `+0x1E4` | `+0x00820` | `(((in_w >> 2) - 1) << 16) \| (v_half + 16)` | `0x00800` wrapper H/V total |
| `+0x1E8` | `+0x00828` | `0` | `0x00800` wrapper start |
| `+0x1EC` | `+0x0082C` | `(((in_w >> 2) - 1) << 16) \| v_half` | `0x00800` wrapper active |
| `+0x1F0..1F8` | `+0x00804/08/84` | `v_sub_flag`, `mode_flag`, `in_w_decim` | `0x00800` control + width |
| `+0x1FC` | `+0x11200` | `(v_decim << 16) \| h_decim` | `RSZ6K` decimation mode |
| `+0x200` | `+0x11204` | `(in_h_decim << 16) \| in_w_decim` | `RSZ6K` decimated input size |
| `+0x204` | `+0x11208` | `(in_h << 16) \| in_w` | `RSZ6K` raw input size |
| `+0x208` | `+0x1120C` | `(out_h << 16) \| out_w` | `RSZ6K` output size |
| `+0x20C` | `+0x11210` | `(v_step_q12 << 16) \| h_step_q12` | `RSZ6K` Q12 steps (`* 4096.0f`) |
| `+0x210` | **`+0x11218`** | `(uint32_t)(h_phase_px * 4096.0f)` | **`RSZ6K` `h_phase_q12` (16-bit HW `[15:0]`)** |
| `+0x214` | `+0x1121C` | `(out_w <= 1120) ? 1 : 0` | `RSZ6K` half-width buffer flag |

- **No separate integer `x_start` register exists:** Whole-image scan of `0x00011200..0x000112FF` confirms `0x6452B984..0x6452B99C` are the **only** `RSZ6K` MMIO registers programmed by firmware (`+0x11214` is unprogrammed; no register above `+0x1121C` is written).
- **Exact hardware width of `+0x11218` = 16 bits (`[15:0]`, Q4.12, `0..15.999756 px`):**
  - **Lower bound (`>= 16 bits`):** Physical `C0328.MP4` (Variant 1) programmed `RIGHT +0x11218 = 0x0000E7D8` (`59352 = 14.490234 px`, **bit 15 = 1**, bits `[31:16] = 0`) and shifted cleanly with exact seam alignment.
  - **Upper bound (`<= 16 bits`):** In the exact same `C0328.MP4` capture, `LEFT +0x11218 = 0x001D4000` (`1,916,928 = 468.0 px`, bits `[20:16] = 0x1D`, bits `[15:0] = 0x4000 = 4.0 px`) remained at `X ~= 0` (`4.0 px`), proving hardware `+0x11218` **discards bits `[31:16]`**.

### B.2 Why Shrinking `Stage 2` / `Stage 3` from `3096` to `2624` Triggered `S-Ele Refresh` (`4.8 fps`)

Disassembly of `0x63907D00` (`90d515cf: 0x638F8FB0`) and `0x639077DC` (`90d515cf: 0x638F8A8C`) establishes the exact watchdog chain:
1. `0x63907D00` detects `FW: Lost CAMOUT_V` and calls `0x63907B74`, which sets the sticky latch **`*(uint8_t *)0x644B02B9 = 1`**.
2. `0x63907D00` (`0x63907E80`) calls `0x639077DC` (`S-Ele Refresh` watchdog), which verifies active sensor channels (`0x638B83B4(1,1)` / `(2,2)` -> `0x63902008`), reads `*(uint8_t *)0x644B02B9` (`0x63907832..3C`), and when nonzero immediately logs **`FW: S-Ele Refresh!`** (`0x639078BA`) and resets the sensor/pipeline (`0x6379C1DC`, `0x63CEF6C4`, `0x63D4E472`). Each reset drops 4 frames while re-locking (`23.98 / 5 = 4.8 fps`, `208 ms` cadence).
3. **Why both v2 (`C0327`/`C0329`) and v3 (`C0333`) stalled `CAMOUT_V` while `C0328` (`in_w = 3096`) did not:**
   - **v2 (`Stage 3 +0x00B00` crop):** Left `+0x00B38 = 753 > RIGHT +0x00B34 = 660` (HD/VD sync `372 px` past line end) with `448 px` L/R skew.
   - **v3 (`Stage 2 +0x00900` crop):** Moving the crop upstream fixed `+0x00B00`, **but created the identical hardware violation inside Stage 2 (`+0x00900`)**: in `0x635C8080` (`+0x00900` packer), `+0x00938` (`1567`) and `+0x0093C` (`1549`) are HD/VD sync pulses generated by `0x63CD07E4` from the input width (`1583`). Shrinking `RIGHT +0x00934` (`x_end_2px`) from `1583` to **`1353`** placed both Stage 2 sync pulses **`428 px` (`1567 > 1353`) and `392 px` (`1549 > 1353`) past the cropped line end**, with **`392 px` L/R skew** (`LEFT +0x00930 = 234` vs `RIGHT +0x00930 = 38`).

### B.3 Can `DFE`/`Ifmt0` Shift `X_L0` While Keeping `Stage 1–3` / `RSZ6K` `in_w = 3096`?

**No — checked across all three upstream stages:**
1. **`DFE Ifmt0` / `Ifmt1` (`0xFC0A13xx..1Exx`, tables `0x63E1FDF0` / `0x63E1E0FC` in `dd8f8d0c`):** Operates on the **single full `6080 px` sensor line** (`1520` quads, `[8..1519]`), not per-stripe (`L` and `R` are not split here). Shifting `DFE Ifmt0` right by `468 px` shifts both stripes and clips the right edge of the sensor.
2. **`CamPig +0x00300` (`fe+0x108..+0x140`, copy loop `0x63762548` / `0x63771260`, caller `0x6375A3F4` / `0x6376910C`):** Although `fe+0x120..+0x138` (`+0x00338` Window 1 enable, `+0x0033C` Window 1 drop range, `+0x0034C` active start, `+0x0035C` Window 2 drop range) *is* a dual-window per-stripe splitter used in direct-sensor paths, full-system QEMU stock 4K 24p TCG MMIO tracing (`artifacts/tests/og-v3-fix-s2/qemu-stock-4k24p/trace.jsonl`) proves **`0` writes to `0xF30003xx` or `0xF31003xx`** (`0x63CBB6B0` skips `0x6375A3F4` because `[r4+4] == NULL` in 4K 24p). Instead, 4K 24p writes `fe+0x190..+0x1E0` directly to `Stage 1 (+0x00400)` via `0x6376ECFC` (`0x6375FFE4` in `90d515cf`, PC `0x6376ED10`).
3. **`Stage 1 (+0x00400)` (`fe+0x190..+0x1E0`):** Receives `3232 px` per stripe and outputs `3168 px` (`[9..800]` L, `[11..802]` R) — only **`64 px`** total horizontal margin, far below the `468 px` shift required.

---

## Architecture Comparison (For K3 Integration)

| Criterion | Mode 15 (`0x13`) `24p` Re-time | Pre-`RSZ6K` `fe_rec` Crop (v2 / v3) | Pre-`RSZ6K` `DFE`/`Ifmt0` Shift | **Post-`RSZ6K` `CamCore` (`K1`)** |
| --- | --- | --- | --- | --- |
| `fe_rec` / `RSZ6K` `in_w` modified? | Yes (still needs `CamCore` crop) | Yes (`3096 -> 2624`) | Not active in 4K 24p (`0` writes) | **No (`0` bytes changed in `fe_rec`!)** |
| Physical `S-Ele Refresh` stutter | N/A without `CamCore` | **FAILS (`4.8 fps`, `C0327`/`C0333`)** | N/A (dead path) | **ZERO stutter (`23.98 fps`, stock `FE`/`RSZ6K`)** |
| L/R seam continuity | Overflows 16-bit `+0x11218` on BOTH L & R | Seamless only at cost of stutter | N/A | **Exact zero-seam (`Q14StepPhase` / `CamCore`)** |
| Active 3:2 sensor area (`24p`) | `4140 x 2760` (`11.43 MP`, `-33.2%`) | `5064 x 3376` (`17.10 MP`) | `5064 x 3376` (`17.10 MP`) | **`5064 x 3376` (`17.10 MP`, full oversample)** |
| Verdict | Reject | Reject | Infeasible in 4K 24p | **RECOMMENDED FOR K3** |
