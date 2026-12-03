# E9274 — BM-4.2 image-size menu discovery: MENU opens File Format directly (why the blind sequence failed); the 12M lever is not yet set

- **ID:** E9274
- **Date:** 2026-11-29
- **Claim:**
  1. **The menu opens inside File Format.** A navigation walk with screendumps at every step (`d1_menu`, `d2_after_center`, `d3_down1`, …) shows: MENU → 75,175 non-black (menu up, liveview 305,333); the first `center` opens the **File Format option list** (RAW / RAW & JPEG / JPEG, JPEG selected) at 49,472 non-black; the subsequent `down` presses move the highlight *inside that list* (RAW & JPEG, then RAW). This is the concrete reason the earlier blind `MENU → down×2 → center` sequences did not reach Image Size: the first `center` had already entered the File Format list.
  2. **The page's value column is visible behind the submenu:** `/14` (page indicator), `EG` (File Format = JPEG), `ine` (a quality row), **`4M`** (Image Size), `3:2` (Aspect Ratio). So the Camera1 page order is File Format, quality, Image Size, Aspect — and the Image Size value reads **4M** in this stock boot.
  3. **That reading conflicts with the encode — but the two come from different boots.** The `rows=01f4` figure (`fp_pass t=00 rows=01f4`, `mcus_y = 500` → a 4000-px 24M height) is from `artifacts/tests/qemu-cp32/b3`, the q78 marker build in its own boot; the d1 walk's logs contain **zero** `fp_pass`/`fp_batch` lines. So the conflict is between the *menu default* and the *capture path*, not within one run, and it has to be settled by one stock capture at the menu's own setting.
  4. **One corrected attempt was made and aborted.** With the navigation corrected (`down` on the page **before** `center`; `rows=2`, `opts=1`), the run timed out in the driver's `wait_ui` gate (`no [AIF-LV] / en144=0x1000233 liveview line in driver.log`) and produced no capture, so no size change and no `rows=` receipt exist. The lever is therefore **not set**, and E9273's 12M arithmetic (mcus_y = 354 → 45 batches ≈ 15 s, ~2 s margin at a ~19 s shutter) remains a projection.
  5. **The stock discriminator was attempted and produced no capture.** A truly stock boot (`QM4_STOCK=1`: no loader, no mod, `--mode baseline --arm A`; receipt `mod: null`) navigated MENU → down×2 → center → down×1 → center → MENU and returned to liveview (screendump 304,927 non-black), then fired at `13.394425` guest and captured **nothing** (`found 0`, fault `36.621741`). No JPEG means no dimensions, so the 4M-vs-500-rows question is still unresolved; the navigation may leave the body in a state where the shutter is ignored.

- **Status:** QM-4 / BM-4.2 remain open. The frame-size lever is **unproven** (one stock discriminator attempt captured nothing); the 50 % dispatch loss and the ~6.4 s full-size shortfall (E9273) are unchanged.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, `90d515cf…`; the d1 walk used `--mode baseline` but the receipt shows it staged the **auto mod** (`FilmPost_ilce6400_8257_auto.mod`, `e0b8d481…`, arm C, `mod_on`/`auto_on`, `fp_on cfg=0000`) through the MLV2 loader, with **no guard** installed — not a stock, mod-free boot.
  - Attempt run used the q78 marker build (`a0b0bac3…`) with `QM4_SIZE=1`, `QM4_SIZE_ROWS=2`, `QM4_SIZE_OPTS=1`, settle 32.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp33/`):** `discover.py`, `d1/explore.json`, `d1/run1/d{0,1,2,3}*.ppm|png` (the frames read for claims 1-2), `size_test.py`, `sz1/` (aborted attempt), logs.
- **Observation:**
  - `explore.json` non-black counts: `d0_live` 305,333; `d1_menu` 75,175; `d2_after_center` 49,472; `d3_down1` … `d6` each ≈28-29 KB PNG (option list frames).
  - The right-hand column of every frame carries the page values listed in claim 2; the Image Size slot reads `4M`.
- **Conclusion and its limits:**
  - The row order and the failure mode of the earlier blind sequences are now documented with image evidence.
  - The Image Size value (4M) and the capture's MCU rows (500) disagree, so setting a smaller size may not change the encode at all — that is the question the next run must answer, and it is cheaper than more attempts.
  - One corrected attempt aborted at `wait_ui`; that is a driver/boot interaction, not evidence about the menu.
  - No `fp_jpg`, modified JPEG or reopen.
- **Next experiment:**
  1. **Settle the 4M-vs-500-rows conflict with one stock capture (cheapest discriminator):** boot **stock** (no mod, no loader), navigate MENU → down×2 → center (Image Size list) → select a smaller size → MENU, then take one ordinary capture and read `photo.width/height` from the receipt — 4M ≈ 2736x1824 versus 24M 6000x4000. No marker build is needed; the dimensions alone decide whether the setting reaches the capture path.
  2. If it does (rows ≈ 354), run the four attempts with an earliest-possible shutter (~19 s) and the ~2 s margin in mind.
  3. If it does not, the frame lever is unavailable and the remaining routes are the 50 % dispatch loss (E9273 next-step 1) and the `nfc_event.c:319` deadline.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
