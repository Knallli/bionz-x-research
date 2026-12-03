# E9271 — BM-4.2 single-pass QM-4 endgame: the `FP_SINGLE_PASS` cap makes the mod skip on output overflow, so the receipt still does not exist

- **ID:** E9271
- **Date:** 2026-11-29
- **Claim:**
  1. **The diagnostic build.** `film_post_mod.c` and the cp17 marker-bearing tramplog source now carry an `#ifdef FP_SINGLE_PASS` that caps the quality ladder at one try (`t < 1` instead of `t < 3`, `film_post_mod.c:1294`). Built as `artifacts/tests/qemu-cp30/singlepass/FilmPost_ilce6400_8257_singlepass.mod`: `37,812 B`, `e0084e711e6815cb…`, **flags `0x2C`** (auto-on), **2 hooks** (`0x079DFE9A` orig `b0b582b000af044608463a60`, `0x079DFE1C` orig `b0b50c46054600af03c9a269`), RLC1 libmpr base `0x07144000`, and the tramplog markers (`fp_ws_enter`/`fp_ws_after_process`/`fp_orig`). Structural receipt from `verify_mod.py`; the default build compiles unchanged (`#ifdef`-only).
  2. **The Unicorn suite could not be run:** no interpreter on this host has the `unicorn` module (`ModuleNotFoundError` from `python3 -m mods.film_sims.film_post_mod.test_mod_v2_unicorn --target ilce_6400_8257`). The build script's own checks did pass (no `R_ARM_GOT/ABS32` relocations, no forbidden libc helpers, no NEON), and the structural verifier confirms flags/hooks/RLC1.
  3. **Four timed captures** (settle 32/34/32/33, no gate, 20-poll window, marker build):

     | run | shutter (guest) | `fp_ws_enter` | `after_process` | encode outcome | JPEG | fault |
     |---|---|---|---|---|---|---|
     | p1 | 20.007383 | no | no | — | none | `nfc`-class at `20.007383` (same instant as the shutter) |
     | p2 | 20.057363 | no | no | none | none | none |
     | p3 | 20.450292 | **yes** | **yes** | `fp_skip ovfl 0009782d:00378000` | none | `35.434422` |
     | p4 | 20.572960 | no | no | none | none | none |

  4. **p3 names the mechanism.** The handler entered, ran `process_still_info`, and logged `fp_skip ovfl 0009782d:00378000` — the mod's output-overflow guard fired and it **skipped the encode** instead of writing a JPEG, then returned to the original pipeline. With `FP_SINGLE_PASS` the ladder has no fallback: the first try (quality 92) is larger than the destination budget, and the retries that would have fit it (78, then 65) are compiled out. The cap therefore does not shorten the encode, it removes it.
  5. **Timing.** A ~20.0-20.6 s shutter leaves ~15.4 s to the 36 s deadline. One pass at ~11 s would fit, two passes at ~21 s would not — but the one pass that fits is exactly the one that overflows. p3 reached `after_process` at ~35.4 s and then faulted, so the deadline is still real for anything that does encode.

     **Superseded (2026-11-30, E9273/E9278):** the budget arithmetic is historical. E9273 measured the
     pass at ~3.0 batches/s over 63 batches ≈ 20.8 s, not ~11 s, so at a 21.56 s shutter it was ~6.4 s
     short of the ~14.4 s budget; and E9278 removed the ~36 s `nfc_event.c:319` deadline with the
     `nfc-rfdet-idle` option, so no post-shutter budget of this shape binds.
  6. **Verdict.** QM-4 is **not** satisfied: no `fp_jpg`, no modified JPEG, no reopen. The `FP_SINGLE_PASS` knob, as specified, is counterproductive because the two-pass ladder is what makes the output fit.

     **Superseded (2026-11-30, E9277/E9278):** the QM-4 verdict is superseded. With `nfc-rfdet-idle`
     (E9278; working ID E9246) two independent QM-4 captures re-encode in the guest and log `fp_jpg`
     (E9277 `ms=00a60e`, JPEG `8aabdc43…`; E9278 `ms=00a611`, JPEG `c289e7df…`, 620,589 → 584,455 B),
     so QM-4 is satisfied-with-remainder. This record's single-pass skip result stands; the
     counterproductivity of the knob is unchanged.
- **Status:** QM-4 / BM-4.2 remain open. Receipt absent.

  **Superseded (2026-11-30, E9277/E9278):** receipts now exist (two `fp_jpg` captures under
  `nfc-rfdet-idle`); the status above is the record's state at its own round.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, `90d515cf…`; E0785 media env + native `ulogio` + `norandmaps`; settle 32-34, `QM4_READY_MODE=none`, 20 polls at 1 s.
  - Mod `e0084e71…` (single-pass); guard/core unchanged (`7fbeb06a…`, core FNV `0x7f740492`); every run logged `core_load`/`mod_on`/`auto_on`.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp30/`):** `build_singlepass.sh`, `singlepass/`, `matrix.py`, `matrix.log`; runs `p1-p4/` with `receipt.json`, `readiness.json`, `polls.json`, `film_post_poll_*.log`, `run1/serial.log`, `export_after/`.
- **Observation:**
  - p3's log tail: `fp_on cfg=0000` / `fp_ws_enter r0=0009ece8 …` / `fp_skip ovfl 0009782d:00378000` / `fp_ws_after_process`.
  - p1 faulted at the very instant of the shutter (`20.007383`), i.e. before the handler could log — a distinct early failure from the ~36 s deadline.
  - p2 and p4 show no dispatch at all and no fault: the shutter produced nothing at those two runs despite the same 20.06/20.57 s timing.
- **Conclusion and its limits:**
  - The single-pass cap is refuted as a route: it converts a two-pass encode into a skip.
  - Dispatch at a ~20.5 s shutter is confirmed again (p3), matching E9270's m1, but dispatch is not sufficient — the encode must also fit its buffer.
  - n = 4 with one informative run; the no-dispatch p1/p2/p4 runs are unexplained (p1 faulted early, p2/p4 nothing).
  - No `fp_jpg`, modified JPEG, `mmap` record or reopen.
- **Next experiment:**
  1. **Lower the first-try quality instead of capping the ladder** (`FP_BASE_Q=78`, a one-line diagnostic): a q=78 first pass should fit the destination budget *and* finish in ~11 s, which is the only combination the ~36 s deadline allows. This is the direct consequence of the `fp_skip ovfl` receipt.

     **Superseded (2026-11-30, E9273/E9278):** q78 is not "the only combination the deadline allows".
     E9273 measured the pass at ~20.8 s against ~14.4 s of budget at a 21.56 s shutter, and E9278
     removed the deadline; q78 also still overflows. E9278's m1/m2/m4 logged 56 batches then
     `fp_skip ovfl 0009782d:00378000` on the q78 build (`a0b0bac3…`, E9273's `FP_BATCH_LOG` rebuild),
     so the lever does not fit the buffer either (E9272's claim-4 correction). The step itself was
     carried out and is recorded in E9272.
  2. If q=78 still overflows, the destination budget (3,780,000 bytes) is the binding constraint and the lever is the frame size (fewer MCU rows) or a larger output buffer, not the pass count.
  3. The `nfc_event.c:319` deadline root-cause remains the fallback and the only route that makes the ladder irrelevant.

     **Superseded (2026-11-30, E9278):** the root-cause is no longer a fallback or "the only route".
     The `nfc-rfdet-idle` option implements it (E9278, working ID E9246; upstream `515d7a5b`): the
     same-build control with the option off faults at `36.219241` s and the treated runs do not, so
     the ladder does not have to be made irrelevant. Item 2's budget constraint holds and is what
     E9278's q78 runs hit.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
