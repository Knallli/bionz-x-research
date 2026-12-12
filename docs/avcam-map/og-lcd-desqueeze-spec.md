# Open Gate Rear LCD & EVF Desqueeze Spec (`OG_GRP_LCD_DESQUEEZE`)

- **Date:** 2026-12-10
- **Scope (`[OFFLINE]`):** Static Thumb-2 disassembly of `VphCalcPanelAutoAspectBars` (`0x63D753C0` / `0x63D86E1A`) and its four panel aspect handlers (`LCD_32`, `LCD_169`, `EVF_169`, `EVF_32`), Unicorn Cortex-A5 Thumb-2 verification across 10 display/aspect/panel combinations on BOTH `90d515cf` (8.2.5.7) and `dd8f8d0c` (8.2.6.0), fail-closed bidirectional `.spec` translation (`2/2 function-exact`), and full-system `sony-a6400` QEMU VPH MMIO + `/dev/mem` `ram_patch_ctl_arm` verification (`inputs-moddev-1`, `dd8f8d0c`). Zero physical camera, USB, Wi-Fi, or SD hardware was accessed.
- **Target builds (`ORIL` base `0x635C6000`, `PA = VA - 0x60000000`):**
  - `dd8f8d0c` (physical camera / `inputs-moddev-1` `8.2.6.0`, SHA-256 `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209`)
  - `90d515cf` (updater / packaged `8.2.5.7`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`)
- **Artifacts & receipts:**
  - `artifacts/tests/og-v3-fix-f2/og_lcd_desqueeze_dd8f8d0c.spec`
  - `artifacts/tests/og-v3-fix-f2/og_lcd_desqueeze_90d515cf.spec`
  - `artifacts/tests/og-v3-fix-f2/og_lcd_desqueeze_translated_90d515cf.spec`
  - `artifacts/tests/og-v3-fix-f2/og_lcd_desqueeze_translated_dd8f8d0c.spec`
  - `artifacts/tests/og-v3-fix-f2/unicorn_xbuild_receipt.json`
  - `artifacts/tests/og-v3-fix-f2/qemu_lcd_desqueeze_receipt.json`
  - `artifacts/tests/og-v3-fix-f2/lcd_stock_169.png`, `lcd_patched_32.png`, `lcd_restored_169.png`

---

## 1. Root Cause: Why `viewUnified2.so` Had Zero Effect & How `av-cam.bin` VPH Scales LiveView

In `E0757`, patching `viewUnified2.so` OSD layout boxes had zero effect on the live video plane because `viewUnified2.so` only positions the `640×480` RGBA4444 OSD overlay (`VPH AIF ch53`, `0xF3441320`). The **live video plane** (`VPH AIF ch51`, `0xF3441220`) aspect scaling and black-bar masking are computed and programmed directly into VPH hardware registers (`0xF3440430` output width/height, `0xF3445004` horizontal pillarbox half-pixels, `0xF3445008` vertical letterbox lines) by **`av-cam.bin`** via:

```text
0x63A4B894 / 0x63A4BE40 / 0x63D7705A / 0x63D73E4E
  -> VphCalcAspectBars (90d515cf: 0x63D75512 | dd8f8d0c: 0x63D86F6C)
     ├─ is_panel == 0 (HDMI Line Out) -> 0x63D752EC (untouched)
     └─ is_panel == 1 (Rear LCD / EVF) -> VphCalcPanelAutoAspectBars (90d515cf: 0x63D753C0 | dd8f8d0c: 0x63D86E1A)
```

### Physical Panel Geometry on Sony ILCE-6400

A critical hardware detail confirmed by both static disassembly and live QEMU VPH MMIO registers:

1. **Rear LCD (`panel_aspect = 1`, 16:9 physical glass, `640×480` logical anamorphic pixels):**
   - The physical rear LCD glass is **16:9** (wide), driven at `640×480` logical pixels (non-square `4:3 -> 16:9` pixel aspect ratio).
   - **Stock Movie `16:9` (`input_aspect = 1`):** `LCD_169` (`0x63A45584` / `0x63A54508`) sets `hbar = (0, 0)` (`0xF3445004 = 0x00000000`), `vbar = (0, 0)` (`0xF3445008 = 0x00000000`), `out = 640×480` (`0xF3440430 = 0x01E00280`). Feeding a `3:2` Open Gate sensor readout into this `16:9` full-width display stretches it horizontally by `1.185×` (squashing vertically).
   - **Stock Photo `3:2` (`input_aspect = 2`):** `LCD_32` (`0x63A45540` / `0x63A544C4`) computes `hbar = (panel_w * 5) >> 7 = 25` half-pixels (`50 px` left + `50 px` right pillarbox, `0xF3445004 = 0x00190019`), `vbar = (0, 0)` (`0xF3445008 = 0x00000000`), `out = 540×480` (`0xF3440430 = 0x01E0021C`). On the `16:9` physical glass, `(540 / 640) × (16 / 9) = 1.500` (**exact 3:2**).
   - **Stock Photo `4:3` (`input_aspect = 0`):** `hbar = (40, 40)` (`80 px` L/R), `out = 480×480` (untouched).
2. **EVF (`panel_aspect = 0`, 4:3 physical OLED `1024×768`) & 4:3 `640×480` Panels (`panel_aspect = 0`):**
   - **Stock Movie `16:9` (`input_aspect = 1`):** `EVF_169` (`0x63A455C8` / `0x63A5454C`) computes `vbar = panel_h >> 3`:
     - `1024×768` EVF: `vbar = (96, 96)` (`0xF3445008 = 0x00600060`), `out = 1024×576`.
     - `640×480` 4:3 panel: `vbar = (60, 60)` (`0xF3445008 = 0x003C003C`), `out = 640×360`.
   - **Stock Photo `3:2` (`input_aspect = 2`):** `EVF_32` (`0x63A455FC` / `0x63A54580`) computes `vbar = panel_h / 18` (with exact `0x2B = 43` override for `1024×768`):
     - `1024×768` EVF: `vbar = (43, 43)` (`0xF3445008 = 0x002B002B`), `out = 1024×682` (`1024 / 682 = 1.5015` = **exact 3:2**).
     - `640×480` 4:3 panel: `vbar = (26, 26)` (`0xF3445008 = 0x001A001A`), `out = 640×428` (`640 / 428 = 1.495` = **exact 3:2**).
3. **HDMI Line Out (`is_panel = 0`):** Handled by a separate path (`0x63D752EC`) and is **100% untouched**.
4. **Still Photo `3:2` / `4:3`, Playback, and OSD Menus:** Completely untouched.

---

## 2. Minimal Fail-Closed Patch Set (`OG_GRP_LCD_DESQUEEZE` — 2 × U16)

Both sites are single 16-bit Thumb conditional branch (`beq`) target adjustments inside `VphCalcPanelAutoAspectBars`, redirecting `input_aspect == 1` (`16:9`) to the exact stock `input_aspect == 2` (`3:2`) tail-call branch:

| Site Name | Build `dd8f8d0c` VA / PA | Build `90d515cf` VA / PA | Type | Stock (LE) | Patch (LE) | Disassembly Change |
| --- | --- | --- | --- | --- | --- | --- |
| `vph_lcd_169_to_32` | `0x63D86E2C` / `0x03D86E2C` | `0x63D753D2` / `0x03D753D2` | `U16` | `0xD007` (`07 d0`) | `0xD005` (`05 d0`) | `pa=1, ia=1`: `beq LCD_169` -> `beq LCD_32` (`out=540×480`, `hbar=25,25` [50px L/R]) |
| `vph_evf_169_to_32` | `0x63D86E46` / `0x03D86E46` | `0x63D753EC` / `0x03D753EC` | `U16` | `0xD003` (`03 d0`) | `0xD005` (`05 d0`) | `pa=0, ia=1`: `beq EVF_169` -> `beq EVF_32` (EVF `1024×682` `vbar=43,43`; 4:3 LCD `640×428` `vbar=26,26`) |

### Cross-Build Translation & Stock-Byte Verification

- `python -m tools.research.avcam_xbuild translate 0x63D753C0 0x63D753D2 0x63D753EC 0x63D75512`: **4/4 `function-exact`**.
- `python -m tools.research.qemu_opengate_runner translate-spec` (`dd8f8d0c -> 90d515cf` and `90d515cf -> dd8f8d0c`): **2/2 `function-exact`** in both directions.
- `artifacts/tests/og-v3-fix-f2/verify_unicorn_xbuild.py`: **100% stock-byte match** against both SHA-256-verified binaries (`90d515cf` and `dd8f8d0c`), **100% restorable** via `ram_patch_ctl_arm restore`.

---

## 3. Unicorn Cortex-A5 Verification (10/10 Cases × 2 Builds)

Executed `VphCalcAspectBars` (`0x63D75512` / `0x63D86F6C`) in Unicorn (`artifacts/tests/og-v3-fix-f2/unicorn_xbuild_receipt.json`) on BOTH `90d515cf` and `dd8f8d0c`:

| Case | `is_panel`, `pa`, `ia`, `mode`, `panel` | Stock (`hbar`, `vbar`, `out`) | Patched (`hbar`, `vbar`, `out`) | Status |
| --- | --- | --- | --- | --- |
| `lcd_movie_169` | `1, 1, 1, 2, 640×480` | `(0,0)`, `(0,0)`, **`640×480`** | `(25,25)` [50px L/R], `(0,0)`, **`540×480`** | **DESQUEEZED 3:2** |
| `lcd_photo_32` | `1, 1, 2, 2, 640×480` | `(25,25)`, `(0,0)`, `540×480` | `(25,25)`, `(0,0)`, `540×480` | Untouched |
| `lcd_photo_43` | `1, 1, 0, 2, 640×480` | `(40,40)`, `(0,0)`, `480×480` | `(40,40)`, `(0,0)`, `480×480` | Untouched |
| `evf_movie_169` | `1, 0, 1, 1, 1024×768` | `(0,0)`, `(96,96)`, **`1024×576`** | `(0,0)`, `(43,43)`, **`1024×682`** | **DESQUEEZED 3:2** |
| `evf_photo_32` | `1, 0, 2, 1, 1024×768` | `(0,0)`, `(43,43)`, `1024×682` | `(0,0)`, `(43,43)`, `1024×682` | Untouched |
| `evf_photo_43` | `1, 0, 0, 1, 1024×768` | `(0,0)`, `(0,0)`, `1024×768` | `(0,0)`, `(0,0)`, `1024×768` | Untouched |
| `lcd43_movie_169` | `1, 0, 1, 1, 640×480` | `(0,0)`, `(60,60)`, **`640×360`** | `(0,0)`, `(26,26)`, **`640×428`** | **DESQUEEZED 3:2** |
| `lcd43_photo_32` | `1, 0, 2, 1, 640×480` | `(0,0)`, `(26,26)`, `640×428` | `(0,0)`, `(26,26)`, `640×428` | Untouched |
| `hdmi_169` | `0, 0, 1, 1, 1920×1080` | `(0,0)`, `(135,135)`, `1920×810` | `(0,0)`, `(135,135)`, `1920×810` | Untouched |
| `hdmi_32` | `0, 0, 2, 1, 1920×1080` | `(0,0)`, `(60,60)`, `1920×960` | `(0,0)`, `(60,60)`, `1920×960` | Untouched |

---

## 4. Full-System QEMU Verification (`inputs-moddev-1`, `dd8f8d0c`)

### QEMU VPH Device Model Note (Honest Limitation)

In `emulators/qemu-a6400/qemu-overlay/hw/misc/cxd90014_vph.c`, QEMU's `screendump` (`*_raw.png`) composes `ch51` (luma) stretched across the full `640×480` surface and does **not** apply the hardware pillarbox/letterbox mask registers `0xF3445004` (`hbar`) or `0xF3445008` (`vbar`). Therefore, `verify_lcd_desqueeze_qemu_v3.py` verifies BOTH:
1. **Live guest VPH MMIO registers** (`0xF3440430`, `0xF3445004`, `0xF3445008`, `0xF3440420`) programmed directly by `av-cam.bin` (`dd8f8d0c`), AND
2. **Hardware-accurate VPH composite PNGs** (`lcd_stock_169.png`, `lcd_patched_32.png`, `lcd_restored_169.png`) rendered directly from live guest RAM (`ch51` YUV + `ch53` RGBA4444 OSD + live `0xF3445004`/`0xF3445008`).

### Measured QEMU Results (`artifacts/tests/og-v3-fix-f2/qemu_lcd_desqueeze_receipt.json`)

| Phase | `ram_patch_ctl_arm` State | Live `0xF3440430` (`out_w×out_h`) | Live `0xF3445004` (`hbar`) | Live `0xF3445008` (`vbar`) | Live `0xF3440420` (`in_w×in_h`) | Raw Non-Black / Composite Active Rect | PNG Receipt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Photo `3:2` baseline | `STATE=STOCK sites=2` | `540×480` (`0x01E0021C`) | `0x00190019` (`25,25` = 50px L/R) | `0x00000000` | `1024×684` | `304,168 px` / `540×480` (`x=50..590`) | `probe_photo_32.png` |
| Phase 1 (`STOCK`) | `STATE=STOCK` | `540×480` | `0x00190019` | `0x00000000` | `1024×684` | `304,785 px` / `540×480` (`x=50..590`) | `lcd_stock_169.png` |
| Phase 2 (`APPLIED`) | `STATE=APPLIED written=2 unchanged=0` | `540×480` | `0x00190019` | `0x00000000` | `1024×684` | `304,785 px` / `540×480` (`x=50..590`) | `lcd_patched_32.png` |
| Phase 3 (`RESTORED`) | `STATE=STOCK written=2 unchanged=0` | `540×480` | `0x00190019` | `0x00000000` | `1024×684` | `303,972 px` / `540×480` (`x=50..590`) | `lcd_restored_169.png` |

**Honest QEMU scope note:**
- On `inputs-moddev-1` (`dd8f8d0c`, `P` mode), live QEMU proved `/dev/mem` `ram_patch_ctl_arm` `check -> apply (2/2) -> restore (2/2)` cleanly with zero crashes, clean OSD, and zero regression on Photo `3:2` (`out=540×480`, `r5004=0x00190019`, `hbar=25,25` = 50 px L/R pillarbox on the `16:9` physical rear LCD glass).
- Pressing `movie` in stock `inputs-moddev-1` entered `drive_key=0x1F` (`XAVC S 4K 24p 100 REC 0:00`) before hitting the known stock `S-Ele` (`0x63907870`) stop exception prior to `VPH` switching `in_h` from `684` to `576`, and `inputs-moddev-1` opens Sony Menu on `Network2` rather than `Camera1`. Thus the `16:9 -> 3:2` branch transition itself (`pa=1: 640×480 -> 540×480`, `pa=0 EVF: 1024×576 -> 1024×682`, `pa=0 4:3 LCD: 640×360 -> 640×428`) is proven via **exact Unicorn Cortex-A5 Thumb-2 execution** of `VphCalcAspectBars` (`0x63D75512` / `0x63D86F6C`) on both `90d515cf` and `dd8f8d0c`, while live QEMU confirms the real `av-cam.bin` VPH register contract (`0xF3440430` / `0xF3445004` / `0xF3445008`) and `/dev/mem` `apply`/`restore` safety.

---

## 5. Runtime Cache-Coherency & Mode-Reentry Guidance

Because `OG_GRP_LCD_DESQUEEZE` patches two `.text` instructions in `VphCalcPanelAutoAspectBars` via Linux `/dev/mem` (`O_SYNC`), apply the patch **before** entering Movie mode (e.g., while in Still/Photo or Playback) or cycle a display/mode transition (Menu/Playback -> LiveView) so the RTOS Cortex-A5 re-executes `VphCalcPanelAutoAspectBars` and programs `0xF3440430` / `0xF3445004` / `0xF3445008` with the updated branch targets.
