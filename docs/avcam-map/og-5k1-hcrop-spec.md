# ILCE-6400 `av-cam.bin` 4K 5.1K-Safe Horizontal 3:2 Crop (`og-5k1-hcrop` v3) Specification

- **Scope (`[OFFLINE]`):** Full `0x540`-byte `fe_rec` differential analysis across all 16 Sony stock `fe_rec` records (`4K 24p` L/R, `4K 30p` L/R, dual-stripe `0x0E`/`0x11`), static Thumb-2 disassembly of the `0x00B00` (`0x63CD108C`), `0x00800`/`RSZ6K` (`0x6375F1CC`), and `0x00900` (`0x635C8080`) shadow packers, fail-closed bidirectional cross-build translation (`dd8f8d0c` <-> `90d515cf`), and full-system `sony-a6400` QEMU 4K 24p TCG MMIO + HMP + LiveView verification. Zero physical camera, USB, Wi-Fi, or SD hardware was accessed.
- **Physical camera build (`dd8f8d0c` / 8.2.6.0):** `artifacts/hardware/av-cam-camera-original.bin` (`SHA-256: dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`, ORIL `0x035C6000 0x644F1000 0x000D0798`, `PA = VA - 0x60000000`).
- **Retail / QEMU map build (`90d515cf` / 8.2.5.7):** `artifacts/qemu-a6400/capture-20261117/run/av-cam.bin` (`SHA-256: 90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, ORIL `0x035C6000 0x644D3380 0x000CEE64`, `PA = VA - 0x60000000`).
- **Verified v3 `.spec` files (`44` sites):**
  - [`artifacts/tests/og-v3-fix-h1/og_5k1_v3_dd8f8d0c.spec`](../../artifacts/tests/og-v3-fix-h1/og_5k1_v3_dd8f8d0c.spec) (`44` sites, 100% stock-verified)
  - [`artifacts/tests/og-v3-fix-h1/og_5k1_v3_90d515cf.spec`](../../artifacts/tests/og-v3-fix-h1/og_5k1_v3_90d515cf.spec) (`44` sites, fail-closed `avcam_xbuild` translation + round-trip verified)
- **Full `0x540` `fe_rec` diff & MMIO map:**
  - [`artifacts/tests/og-v3-fix-h1/fe_rec_full_diff.txt`](../../artifacts/tests/og-v3-fix-h1/fe_rec_full_diff.txt)
  - [`artifacts/tests/og-v3-fix-h1/fe_mmio_complete_map.txt`](../../artifacts/tests/og-v3-fix-h1/fe_mmio_complete_map.txt)
- **QEMU A/B receipts:**
  - Patched 5.1K-Safe v3 4K 24p: [`artifacts/tests/og-v3-fix-h1/qemu-5k1-v3/gate_receipt.json`](../../artifacts/tests/og-v3-fix-h1/qemu-5k1-v3/gate_receipt.json)
  - Stock 4K 24p A/B control: [`artifacts/tests/og-v3-fix-s2/qemu-stock-4k24p/gate_receipt.json`](../../artifacts/tests/og-v3-fix-s2/qemu-stock-4k24p/gate_receipt.json)

---

## 1. Root Cause of v2's 5-Frame Cadence Stutter & Verified 4-Stage `CamPig` Pipeline

On physical `ILCE-6400`, v2 (28 sites) produced a seamless centered 3:2 4K image (`5064x3376 -> 3840x2160`), but stuttered on an exact 5-frame cadence (`23.98 / 5 = 4.8 fps`, `208 ms` = `S-Ele Refresh` watchdog), while isolating `h_step`/`h_phase` alone (`in_w = 3096` stock) gave `48/48` unique frames at `23.98 fps` with zero stutter.

Diffing all `0x540` bytes (`336` dwords / `672` halfwords) across Sony's stock dual-stripe `fe_rec` records (`4K 24p` L=`0x63E14E94` / R=`0x63E15E54`, `4K 30p` L=`0x63E13454` / R=`0x63E13ED4`, and `0x0E`/`0x11`), decoding all 11 active MMIO copy routines (`0x6452B96C..0x6452BD44`), and disassembling the `0x00B00` (`0x63CD108C`), `0x00800`/`RSZ6K` (`0x6375F1CC`), and `0x00900` (`0x635C8080`) packers proves the exact 4-stage pre-`CamCore` horizontal pipeline in 4K 24p:

```text
IMX284 / DFE (3232 px/stripe, stock)
  -> Stage 1: +0x00400 (fe+0x190..+0x1E0): 3232 px, crops [9..800] L / [11..802] R (4px)   -> 3168 px
  -> Stage 2: +0x00900 (fe+0x218..+0x268): 3168 px (+0x920=1583, +0x12070=3168/4752),
              crops +0x00930/+0x00934 (2px units) [0..1551] L / [32..1583] R               -> 3104 px
  -> Stage 3: +0x00B00 (fe+0x3B8..+0x3F0): 3104 px (+0xB20/B2C=775, +0xB80=3104, +0xB38=753),
              crops +0x00B30/+0x00B34 (4px units) [0..773] L / [2..775] R                  -> 3096 px
  -> Stage 4: +0x00800/+0x11200 RSZ6K (fe+0x1E4..+0x214): 3096 px (+0x820/82C=773,
              +0x884/+0x11204/+0x11208=3096), resizes h_step=6281                          -> 2016 px
  -> Downstream (+0x00E00/+0x13000, +0x00A00, +0x00C00/+0x15018, +0x00D00/+0x150CC):       -> 2016/2020/2008 px
```

**Why `+0x00920/+0x0092C/+0x00938/+0x0093C/+0x12070` (`1583` vs `1391` in 4K 30p) are UPSTREAM:**
- In stock `4K 30p`, the sensor/DFE itself only outputs `2880`/`2848` px per stripe, so Stage 1 outputs `2816`/`2784` px into Stage 2 (`+0x00920 = 1407`/`1391`, `+0x12070 = 2816`/`2784`).
- In `4K 24p`, the sensor/DFE outputs `3232` px -> Stage 1 outputs `3168` px into Stage 2 (`+0x00920 = 1583`, `+0x12070 = 3168/4752`), so Stage 2's **input** registers (`+0x00920`, `+0x0092C`, `+0x00938`, `+0x0093C`, `+0x00980`, `+0x12070`) MUST stay at `3168` (`1583`).

**Why v2 violated `0x00B00` hardware invariants and triggered `S-Ele Refresh`:**
- In Sony's `0x00B00` packer (`0x63CD108C`), `+0x00B20/+0x00B2C/+0x00B38/+0x00B80` are always sized to `W_b00` (`B38_h = (W_b00 >> 2) - 1 - 22`), LEFT always starts at `B30 = 0` (or `4` when padded), RIGHT always ends at `B34 = B20_h` (`775`), and `B38_h < B34_h` holds across all 16 Sony stock records.
- v2 left Stage 2 (`+0x00930/+0x00934`) and Stage 3's input (`+0x00B20/+0x00B2C/+0x00B38/+0x00B80`) at `3104` (`775`/`753`), and forced a 468-pixel crop inside `+0x00B30/+0x00B34`:
  1. **RIGHT `+0x00B38 = 753 > +0x00B34 = 660`:** The `0x00B00` HD/VD sync position (`753`) sat 93 quads (372 px) past the cropped line end (`660`).
  2. **448-px L/R horizontal skew in `+0x00B00`:** LEFT `B30 = 117` vs RIGHT `B30 = 5` (112 quads vs stock 2 quads / 8 px).
  3. **Stale `0x00B00` header & input width:** `fe+0x080/+0x088/+0x090` and `MMIO +0x00B20/+0x00B2C/+0x00B38/+0x00B80` remained at `3104` (`775`/`753`).

---

## 2. v3 Architecture: Crop `3168 -> 2632` in Stage 2 (`+0x00930/+0x00934`), Run Stage 3 (`+0x00B00`) at `2632 -> 2624`

Moving the horizontal crop one stage upstream into Stage 2 (`+0x00930/+0x00934`, 2-pixel units) restores **100% of Sony's `0x63CD108C` (`0x00B00`) and `0x6375F1CC` (`0x00800`/`RSZ6K`) packer invariants** with zero Bayer CFA shift (`% 4 == 0`) and exact `1/4096`-px seam continuity:

1. **Stage 1 (`+0x00400`, `3232 -> 3168`):** 100% stock.
2. **Stage 2 (`+0x00900` / `+0x12000`, `3168 -> 2632`):**
   - Input registers (`+0x00920/+0x0092C = 1583`, `+0x00938 = 1567`, `+0x0093C = 1549`, `+0x00980 = 0/1428`, `+0x12070 = 3168/4752`): 100% stock.
   - LEFT `+0x00930/+0x00934` (`fe+0x226/+0x22A`): `0 -> 234` (`px 468`), `1551 -> 1549` (`px 3099`), output width = `(1549 - 234 + 1) * 2 = 2632` px (`global X in [468, 3100)`).
   - RIGHT `+0x00930/+0x00934` (`fe+0x226/+0x22A`): `32 -> 38` (`global X = 2932`), `1583 -> 1353` (`global X = 5563`), output width = `(1353 - 38 + 1) * 2 = 2632` px (`global X in [2932, 5564)`).
3. **Stage 3 (`+0x00B00`, `2632 -> 2624` — 100% exact `0x63CD108C` match):**
   - Input width (`+0x00B20/+0x00B2C = 657`, `+0x00B80 = 2632`, header `fe+0x080/+0x088/+0x090 = 2632/2632/2620`).
   - `+0x00B30` (`x_start_4px`): **LEFT = `0` (100% stock!), RIGHT = `2` (100% stock!)** — exact 8-px L/R skew, identical to stock.
   - `+0x00B34` (`x_end_4px`): LEFT = `655` (`global X in [468, 3092)`), RIGHT = `657` (`global X in [2940, 5564)`), output width = `2624` px on both stripes.
   - `+0x00B38` (`HD/VD sync`): `657 - 22 = 635` (`0x027B`) on both stripes (`635 < 655` and `635 < 657`).
4. **Stage 4 (`+0x00800/+0x11200 RSZ6K`, `2624 -> 2016` — 100% exact `0x6375F1CC` match):**
   - `+0x00820/+0x0082C` hi16 = `655`, `+0x00884/+0x11204/+0x11208` = `2624`, `+0x1120C` = `2016x2388` (stock), `+0x11210` = `5301/5818`, `+0x11218` = `0` (L) / `10200 = 0x27D8` (R).
   - Seam at `out_x = 1912`: `468 + 1912 * 5301 / 4096 = 2942.490234375 = 2940 + 10200 / 4096` (`0.000000 px` error).
5. **Vertical geometry:** 100% stock (`in_h = 3392`, `out_h = 2388`, `v_step_q12 = 5818`, `FE <= 3445`, zero overlap with `FE_ALL_OFFSETS`).

---

## 3. Complete 44-Site v3 Patch Table (`dd8f8d0c` & `90d515cf`, 100% Stock-Verified)

All 44 sites translate bidirectionally (`dd8f8d0c <-> 90d515cf`) via `tools.research.qemu_opengate_runner translate-spec` (`data-bracketed: 41`, `function-exact: 2`, `function-aligned: 1`, `0` unmatched) with 100% stock-byte verification on both binaries and zero overlap with `OG_GRP_4K_6K` (`FE_ALL_OFFSETS`) or `OG_GRP_HD_*`.

Relative to v2 (28 sites): `+0x3C6` (`MMIO +0x00B30` hi16) is **removed** (2 sites restored to stock `0` / `2`), and **18 new horizontal sites** (9 per stripe: `+0x080`, `+0x088`, `+0x090`, `+0x226`, `+0x22A`, `+0x3BA`, `+0x3C2`, `+0x3CE`, `+0x3E0`) are **added** (net `+16` sites -> `44` total).

| # | `dd8f8d0c` VA (`PA = VA-0x60000000`) | `90d515cf` VA (`PA = VA-0x60000000`) | Kind | Stock | Patched | Status | Role |
|---:|---|---|---|---:|---:|---|---|
| 1 | `0x63E14EBC` (`0x03E14EBC`) | `0x63E02934` (`0x03E02934`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_0a+0x028` `rsz_in_w` |
| 2 | `0x63E14EC4` (`0x03E14EC4`) | `0x63E0293C` (`0x03E0293C`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_0a+0x030` `rsz_in_w` copy |
| 3 | `0x63E14ECC` (`0x03E14ECC`) | `0x63E02944` (`0x03E02944`) | `U16` | `0x0C0C` (`3084`) | `0x0A34` (`2612`) | v2 | `fe_rec_0a+0x038` `rsz_in_act` |
| 4 | `0x63E14F14` (`0x03E14F14`) | `0x63E0298C` (`0x03E0298C`) | `U16` | `0x0C20` (`3104`) | `0x0A48` (`2632`) | **NEW v3** | `fe_rec_0a+0x080` `b00_in_w` |
| 5 | `0x63E14F1C` (`0x03E14F1C`) | `0x63E02994` (`0x03E02994`) | `U16` | `0x0C20` (`3104`) | `0x0A48` (`2632`) | **NEW v3** | `fe_rec_0a+0x088` `b00_in_w` copy |
| 6 | `0x63E14F24` (`0x03E14F24`) | `0x63E0299C` (`0x03E0299C`) | `U16` | `0x0C14` (`3092`) | `0x0A3C` (`2620`) | **NEW v3** | `fe_rec_0a+0x090` `b00_in_act` |
| 7 | `0x63E1507A` (`0x03E1507A`) | `0x63E02AF2` (`0x03E02AF2`) | `U16` | `0x0305` (`773`) | `0x028F` (`655`) | v2 | `fe_rec_0a+0x1E6` `MMIO +0x00820` hi16 `(in_w>>2)-1` |
| 8 | `0x63E15082` (`0x03E15082`) | `0x63E02AFA` (`0x03E02AFA`) | `U16` | `0x0305` (`773`) | `0x028F` (`655`) | v2 | `fe_rec_0a+0x1EE` `MMIO +0x0082C` hi16 `(in_w>>2)-1` |
| 9 | `0x63E1508C` (`0x03E1508C`) | `0x63E02B04` (`0x03E02B04`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_0a+0x1F8` `MMIO +0x00884` `in_w` |
| 10 | `0x63E15094` (`0x03E15094`) | `0x63E02B0C` (`0x03E02B0C`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_0a+0x200` `MMIO +0x11204` `RSZ6K in_w` |
| 11 | `0x63E15098` (`0x03E15098`) | `0x63E02B10` (`0x03E02B10`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_0a+0x204` `MMIO +0x11208` `RSZ6K crop_w` |
| 12 | `0x63E150A0` (`0x03E150A0`) | `0x63E02B18` (`0x03E02B18`) | `U16` | `0x1889` (`6281`) | `0x14B5` (`5301`) | v2 | `fe_rec_0a+0x20C` `MMIO +0x11210` `RSZ6K h_step_q12` |
| 13 | `0x63E150BA` (`0x03E150BA`) | `0x63E02B32` (`0x03E02B32`) | `U16` | `0x0000` (`0`) | `0x00EA` (`234`) | **NEW v3** | `fe_rec_0a+0x226` `MMIO +0x00930` hi16 `x_start_2px` (`px 468`) |
| 14 | `0x63E150BE` (`0x03E150BE`) | `0x63E02B36` (`0x03E02B36`) | `U16` | `0x060F` (`1551`) | `0x060D` (`1549`) | **NEW v3** | `fe_rec_0a+0x22A` `MMIO +0x00934` hi16 `x_end_2px` (`w=2632`) |
| 15 | `0x63E15184` (`0x03E15184`) | `0x63E02BFC` (`0x03E02BFC`) | `U32` | `0x00000001` | `0x00000000` | v2 | `fe_rec_0a+0x2F0` `MMIO +0x00F3C` `output_aspect` `3:2` |
| 16 | `0x63E1524E` (`0x03E1524E`) | `0x63E02CC6` (`0x03E02CC6`) | `U16` | `0x0307` (`775`) | `0x0291` (`657`) | **NEW v3** | `fe_rec_0a+0x3BA` `MMIO +0x00B20` hi16 `(b00_w>>2)-1` |
| 17 | `0x63E15256` (`0x03E15256`) | `0x63E02CCE` (`0x03E02CCE`) | `U16` | `0x0307` (`775`) | `0x0291` (`657`) | **NEW v3** | `fe_rec_0a+0x3C2` `MMIO +0x00B2C` hi16 `(b00_w>>2)-1` |
| 18 | `0x63E1525E` (`0x03E1525E`) | `0x63E02CD6` (`0x03E02CD6`) | `U16` | `0x0305` (`773`) | `0x028F` (`655`) | updated v3 | `fe_rec_0a+0x3CA` `MMIO +0x00B34` hi16 `x_end_4px` (stock `x_start=0`, `w=2624`) |
| 19 | `0x63E15262` (`0x03E15262`) | `0x63E02CDA` (`0x03E02CDA`) | `U16` | `0x02F1` (`753`) | `0x027B` (`635`) | **NEW v3** | `fe_rec_0a+0x3CE` `MMIO +0x00B38` hi16 `(b00_w>>2)-1-22` |
| 20 | `0x63E15274` (`0x03E15274`) | `0x63E02CEC` (`0x03E02CEC`) | `U16` | `0x0C20` (`3104`) | `0x0A48` (`2632`) | **NEW v3** | `fe_rec_0a+0x3E0` `MMIO +0x00B80` `b00_in_w` |
| 21 | `0x63E15E7C` (`0x03E15E7C`) | `0x63E038F4` (`0x03E038F4`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_19+0x028` `rsz_in_w` |
| 22 | `0x63E15E84` (`0x03E15E84`) | `0x63E038FC` (`0x03E038FC`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_19+0x030` `rsz_in_w` copy |
| 23 | `0x63E15E8C` (`0x03E15E8C`) | `0x63E03904` (`0x03E03904`) | `U16` | `0x0C0C` (`3084`) | `0x0A34` (`2612`) | v2 | `fe_rec_19+0x038` `rsz_in_act` |
| 24 | `0x63E15ED4` (`0x03E15ED4`) | `0x63E0394C` (`0x03E0394C`) | `U16` | `0x0C20` (`3104`) | `0x0A48` (`2632`) | **NEW v3** | `fe_rec_19+0x080` `b00_in_w` |
| 25 | `0x63E15EDC` (`0x03E15EDC`) | `0x63E03954` (`0x03E03954`) | `U16` | `0x0C20` (`3104`) | `0x0A48` (`2632`) | **NEW v3** | `fe_rec_19+0x088` `b00_in_w` copy |
| 26 | `0x63E15EE4` (`0x03E15EE4`) | `0x63E0395C` (`0x03E0395C`) | `U16` | `0x0C14` (`3092`) | `0x0A3C` (`2620`) | **NEW v3** | `fe_rec_19+0x090` `b00_in_act` |
| 27 | `0x63E1603A` (`0x03E1603A`) | `0x63E03AB2` (`0x03E03AB2`) | `U16` | `0x0305` (`773`) | `0x028F` (`655`) | v2 | `fe_rec_19+0x1E6` `MMIO +0x00820` hi16 `(in_w>>2)-1` |
| 28 | `0x63E16042` (`0x03E16042`) | `0x63E03ABA` (`0x03E03ABA`) | `U16` | `0x0305` (`773`) | `0x028F` (`655`) | v2 | `fe_rec_19+0x1EE` `MMIO +0x0082C` hi16 `(in_w>>2)-1` |
| 29 | `0x63E1604C` (`0x03E1604C`) | `0x63E03AC4` (`0x03E03AC4`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_19+0x1F8` `MMIO +0x00884` `in_w` |
| 30 | `0x63E16054` (`0x03E16054`) | `0x63E03ACC` (`0x03E03ACC`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_19+0x200` `MMIO +0x11204` `RSZ6K in_w` |
| 31 | `0x63E16058` (`0x03E16058`) | `0x63E03AD0` (`0x03E03AD0`) | `U16` | `0x0C18` (`3096`) | `0x0A40` (`2624`) | v2 | `fe_rec_19+0x204` `MMIO +0x11208` `RSZ6K crop_w` |
| 32 | `0x63E16060` (`0x03E16060`) | `0x63E03AD8` (`0x03E03AD8`) | `U16` | `0x1889` (`6281`) | `0x14B5` (`5301`) | v2 | `fe_rec_19+0x20C` `MMIO +0x11210` `RSZ6K h_step_q12` |
| 33 | `0x63E16064` (`0x03E16064`) | `0x63E03ADC` (`0x03E03ADC`) | `U32` | `0x00003F38` (`16184`) | `0x000027D8` (`10200`) | v2 | `fe_rec_19+0x210` `MMIO +0x11218` `RSZ6K h_phase_q12` (seam) |
| 34 | `0x63E1607A` (`0x03E1607A`) | `0x63E03AF2` (`0x03E03AF2`) | `U16` | `0x0020` (`32`) | `0x0026` (`38`) | **NEW v3** | `fe_rec_19+0x226` `MMIO +0x00930` hi16 `x_start_2px` (`global X=2932`) |
| 35 | `0x63E1607E` (`0x03E1607E`) | `0x63E03AF6` (`0x03E03AF6`) | `U16` | `0x062F` (`1583`) | `0x0549` (`1353`) | **NEW v3** | `fe_rec_19+0x22A` `MMIO +0x00934` hi16 `x_end_2px` (`w=2632`) |
| 36 | `0x63E16144` (`0x03E16144`) | `0x63E03BBC` (`0x03E03BBC`) | `U32` | `0x00000001` | `0x00000000` | v2 | `fe_rec_19+0x2F0` `MMIO +0x00F3C` `output_aspect` `3:2` |
| 37 | `0x63E1620E` (`0x03E1620E`) | `0x63E03C86` (`0x03E03C86`) | `U16` | `0x0307` (`775`) | `0x0291` (`657`) | **NEW v3** | `fe_rec_19+0x3BA` `MMIO +0x00B20` hi16 `(b00_w>>2)-1` |
| 38 | `0x63E16216` (`0x03E16216`) | `0x63E03C8E` (`0x03E03C8E`) | `U16` | `0x0307` (`775`) | `0x0291` (`657`) | **NEW v3** | `fe_rec_19+0x3C2` `MMIO +0x00B2C` hi16 `(b00_w>>2)-1` |
| 39 | `0x63E1621E` (`0x03E1621E`) | `0x63E03C96` (`0x03E03C96`) | `U16` | `0x0307` (`775`) | `0x0291` (`657`) | updated v3 | `fe_rec_19+0x3CA` `MMIO +0x00B34` hi16 `x_end_4px` (stock `x_start=2`, `w=2624`) |
| 40 | `0x63E16222` (`0x03E16222`) | `0x63E03C9A` (`0x03E03C9A`) | `U16` | `0x02F1` (`753`) | `0x027B` (`635`) | **NEW v3** | `fe_rec_19+0x3CE` `MMIO +0x00B38` hi16 `(b00_w>>2)-1-22` |
| 41 | `0x63E16234` (`0x03E16234`) | `0x63E03CAC` (`0x03E03CAC`) | `U16` | `0x0C20` (`3104`) | `0x0A48` (`2632`) | **NEW v3** | `fe_rec_19+0x3E0` `MMIO +0x00B80` `b00_in_w` |
| 42 | `0x6376F4F2` (`0x0376F4F2`) | `0x637607DA` (`0x037607DA`) | `U16` | `0x2101` | `0x2100` | v2 | `ExlHelper_CalcCrop` caller 1: `movs r1, #1 -> #0` (`3:2`) |
| 43 | `0x63CE28AE` (`0x03CE28AE`) | `0x63CD0EE2` (`0x03CD0EE2`) | `U16` | `0x2101` | `0x2100` | v2 | `ExlHelper_CalcCrop` caller 2: `movs r1, #1 -> #0` (`3:2`) |
| 44 | `0x63907870` (`0x03907870`) | `0x638F8B20` (`0x038F8B20`) | `U16` | `0x603F` | `0xBF00` | v2 | `S-Ele` refresh guard (`str r7, [r7] -> nop`) |

---

## 4. Full-System QEMU 4K 24p A/B Verification (`[OFFLINE]`)

Executed in WSL2 on `sony-a6400` QEMU (`11.1.3`, `inputs-moddev-1` `dd8f8d0c` 8.2.6.0, `libtcg_trace.so` observing `0xF3000000:0xF3020000` + `0xF3100000:0xF3120000`) -> [`artifacts/tests/og-v3-fix-h1/qemu-5k1-v3/gate_receipt.json`](../../artifacts/tests/og-v3-fix-h1/qemu-5k1-v3/gate_receipt.json):

| Metric | Stock 4K 24p A/B Control (`qemu-stock-4k24p`) | **5.1K-Safe v3 (`qemu-5k1-v3`)** |
| --- | --- | --- |
| Live `/dev/mem` apply | none (`STOCK`) | **`OG_APPLY_OK applied=0x2c skipped=0x0` (`44/44`)** |
| Active `drive_key` / `mode_idx` | `0x1F` / `16` (4K 24p) | **`0x1F` / `16` (4K 24p)** |
| LEFT/RIGHT `0xF3x00920/92C` / `+0x12070` | `1583` / `3168, 4752` | **`1583` / `3168, 4752` (100% stock from `+0x00400`)** |
| LEFT `0xF3000930..34` (`x_start_2px`, `x_end_2px`) | `0`, `1551` (`w=3104`) | **`234` (`px 468`), `1549` (`w=2632`, stock V)** |
| RIGHT `0xF3100930..34` (`x_start_2px`, `x_end_2px`) | `32`, `1583` (`w=3104`) | **`38` (`global 2932`), `1353` (`w=2632`, stock V)** |
| LEFT/RIGHT `0xF3x00B20/B2C/B38/B80` | `775 / 775 / 753 / 3104` | **`657 / 657 / 635 / 2632` (0 stale `3104/775/753`)** |
| LEFT `0xF3000B30..34` (`x_start_4px`, `x_end_4px`) | `0`, `773`, `3391` (`w=3096`) | **`0` (STOCK), `655`, `3391` (`w=2624`, `B38=635 < 655`)** |
| RIGHT `0xF3100B30..34` (`x_start_4px`, `x_end_4px`) | `2`, `775`, `3391` (`w=3096`) | **`2` (STOCK), `657`, `3391` (`w=2624`, `B38=635 < 657`)** |
| LEFT/RIGHT `0xF3x00820/82C` / `+0x884` | `773` (`0x0305`) / `3096` (`0x0C18`) | **`655` (`0x028F`) / `2624` (`0x0A40`)** |
| LEFT/RIGHT `0xF3x11204..10` (`in`, `crop`, `out`, `step`) | `3096x3392`, `3096x3392`, `2016x2388`, `6281/5818` | **`2624x3392`, `2624x3392`, `2016x2388`, `5301/5818`** |
| LEFT / RIGHT `0xF3x11218` (`h_phase_q12`) | `0` / `16184` (`0x3F38`) | **`0` / `10200` (`0x27D8`)** |
| LEFT / RIGHT `0xF3x00F3C` (`output_aspect`) | `1` (`16:9`) | **`0` (`3:2`)** |
| `Lost CAMOUT_V` serial count / `fatal_logs` | `0` / `passed: true` | **`0` / `passed: true`** |
| LiveView `during_rec` (`total` / `top35%` / `bot65%`) | `303,870 px` (`98.92%` / `99.03%` / `98.86%`) | **`303,870 px` (`98.92%` / `99.03%` / `98.86%`)** |
| LiveView `after_rec` (`total` / `top35%` / `bot65%`) | `306,960 px` (`99.92%` / `100.0%` / `99.88%`) | **`306,960 px` (`99.92%` / `100.0%` / `99.88%`)** |

### Handoff Note for H2 (`og_patch_specs.py` / `OpenGate.mod`)

- Replace v2's 28-site `OG_GRP_4K_5K1` (`TIER2_5K1_FE_0A_HCROP_SITES` / `TIER2_5K1_FE_19_HCROP_SITES`) with all **44 sites** in Section 3 (20 `fe_rec_0a` + 21 `fe_rec_19` + 2 `ExlHelper_CalcCrop` + 1 `S-Ele` guard).
- Note that `+0x3C6` (`MMIO +0x00B30` hi16) is **removed** from both tables (stays stock `0` / `2`), `+0x3CA` (`MMIO +0x00B34` hi16) changes to `0x028F` (`655`, L) and `0x0291` (`657`, R), and 9 new offsets per stripe (`+0x080`, `+0x088`, `+0x090`, `+0x226`, `+0x22A`, `+0x3BA`, `+0x3C2`, `+0x3CE`, `+0x3E0`) are added.
- Zero byte overlap with `OG_GRP_4K_6K` (`FE_ALL_OFFSETS`) or `OG_GRP_HD_*`; `dar_4k_active = 1` (`tkhd 3840x2560`, `DAR 3:2`) remains enabled for both `6K Full-Gate` and `5.1K Safe`.
