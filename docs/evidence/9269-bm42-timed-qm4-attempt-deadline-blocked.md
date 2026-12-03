# E9269 — BM-4.2 timed QM-4 attempt: the deadline route is blocked before the encode — with the full auto-on mod enabled, nine timed captures never reach `WriteStill`

- **ID:** E9269
- **Date:** 2026-11-29
- Correction: E9270 refutes this record's "no capture reaches `WriteStill`" reading — the shutter was fired at `8.3-14.6` s guest, before the ~19-22 s capture-valid point of mod-enabled boots, and a capture does write a JPEG once the shutter is that late.
- **Claim:**
  1. **The attempt.** Nine timed captures of the packaged `8.2.5.7` boot with the **full auto-on mod** (`artifacts/tests/qemu-cp16/FilmPost_ilce6400_8257_auto.mod`, `37,268 B`, `e0b8d481…`), installed through the E9265 pipeline (guard install → core load → `auto_on`/`mod_on` → `fp_on`), E0785 media env + native `ulogio` + `norandmaps`. Two readiness regimes: six attempts (t1-t6) with a bounded surconde readiness gate (fire on the first full-size frame, else at a 20 s / 25 s settle) and three corrected attempts (u1-u3) using the driver's own `wait_model_repair()` with the settle as its timeout. Every poll reads `/proc/uptime` together with `film_post.log`, so guest time is receipted instead of inferred.
  2. **Result: no capture in any attempt.** All nine runs report `Expected exactly one new DCIM JPEG, found 0`, and the mod log never holds any mod output beyond `fp_on cfg=0000` — no `fp_ws_enter`, no `fp_stage`, no `fp_my0`, no `fp_jpg`. The log file also carries interleaved kernel/console noise from the same `cat` (e.g. `AL_EMMC_SEQ … Warning : Software Tuning is forbiden for non-HS200 mode` in the early polls of t1 and u1), so "only `fp_on cfg=0000`" describes the mod's own lines, not the whole file. The encode therefore never began, and the corrected workload question (one quality pass ≈ 11 s, two ≈ 21 s, three ≈ 32 s) was never exercised.
  3. **Timing table.**

     | run | gate | shutter (guest) | polls | mod log | JPEG | fault |
     |---|---|---|---|---|---|---|
     | t1 | 2.03 s (liveview, 304088) | 9.430184 | 45 | `fp_on cfg=0000` | none | none |
     | t2 | 2.14 s (liveview) | 9.445539 | 45 | `fp_on cfg=0000` | none | none |
     | t3 | 2.03 s (liveview) | 8.523474 | 45 | `fp_on cfg=0000` | none | none |
     | t4 | 2.07 s (liveview) | 9.141827 | 45 | `fp_on cfg=0000` | none | none |
     | t5 | 2.03 s (liveview) | 8.277805 | 45 | `fp_on cfg=0000` | none | none |
     | t6 | 2.03 s (liveview) | 9.416845 | 45 | `fp_on cfg=0000` | none | none |
     | u1 | 18.97 s (liveview, 304088) | 14.639545 | 60 | `fp_on cfg=0000` | none | `nfc_rsrc_event_` `34.453359` |
     | u2 | 18.81 s (liveview, 304132) | 13.413703 | 60 | `fp_on cfg=0000` | none | `nfc_rsrc_event_` `36.169060` |
     | u3 | 17.37 s (liveview, 304132) | 13.897776 | 60 | `fp_on cfg=0000` | none | `nfc_rsrc_event_` `36.258349` |

     The six loose attempts never reached the deadline at all: with the mod and core resident the guest clock advances at roughly half a guest-second per wall second, and the 45-poll window ends at `27.82`-`28.74` s guest (last-poll `/proc/uptime`, t5 lowest, t1 highest) — still short of 36 s, so the window never reached the deadline. The three corrected attempts were watched to 60 polls and did reach it (two at `36.17`/`36.26`, one at `34.45`).
  4. **The blocker is upstream of the encode, and it is the second hook.** The loose gate fires on the first full-size frame (~2 s) and the strict `wait_model_repair()` returns at ~19 s, both at `304088`/`304132` non-black pixels, so the shutter fired at `8.3-9.4` s (loose, t-runs) and `13.4-14.6` s (strict, u-runs) guest. That splits the evidence: the t-run shutters are **1.7-2.9 s earlier** than the earliest capture-valid shutter on record (`11.16` s in cp21 run 1; the `11.7-12.7` s band elsewhere), so their missing captures are equally consistent with "too early" and they carry no weight for the mod hypothesis. Only the three u-runs — whose shutters are later than every capture-valid point — plus `cp22` arm C and E9260's four full runs are informative here. Enabled mods with **one** hook do capture: E9260's wsonly build entered `fp_ws_enter` 3/4 times with a `b14a3cb9…` JPEG, E9261's staged WriteStill-only auto-on builds dispatched 3/3 with JPEGs, and E9264 arm B (mod present, never enabled) captured `771094c6…`. What never reaches `WriteStill` is every **both-hooks** build: E9260's full1-4 (0/4), E9264 arm C (0/3), and these nine — and the mod used here (`e0b8d481…`) is the both-hooks auto build from E9259 claim 2. So the variable is **the EncodeStill patch at `0x079DFE1C`**, not `mod_on` and not the `WriteStill` hook.
  5. **No pass-count knob exists.** The quality-retry loop is `for (int t = 0; t < 3; ++t)` over a fixed ladder `q_tries[3] = {base_q, base_q > 78 ? 78 : base_q - 8, 65}` with `base_q = 96/85/92` by `qual_idx` (`mods/film_sims/film_post_mod/film_post_mod.c:1291-1294`), around the batch loop `for (int my0 = 0; my0 < jdec->mcus_y; my0 += FP_BATCH_MCUS)` (`:1300`) with `FP_BATCH_MCUS 8` (`:875`). There is neither a compile-time define nor a runtime field for the pass count; the number of passes is data-driven (the retry exists to bound output size). A single-pass diagnostic would therefore be new code, not a knob — outside this round's instruction.
  6. **Corrected workload (from the review, adopted here).** A 6000x4000 4:2:0 image has 250 MCU rows, i.e. **32 batches per pass**; at the ~3 batches/s E9261 measured, one pass ≈ 11 s, two ≈ 21 s, three ≈ 32 s. With a capture-valid shutter at ~12 s guest the route fits only at one or two passes; three cannot. None of that was reachable in this round.
  7. **Format.** The flow captures 3:2 6000x4000 only; the driver exposes no image-size control (`filmpost_arm_2c.py`, `filmpost_timed_2c.py`), so no smaller-format variant was used and none was added.
- **Status:** **QM-4 / BM-4.2 not satisfied.** The timed route did not reach the encode: the both-hooks auto build never reaches `WriteStill` (0/9 here, 0/3 in `cp22`'s arm C, 0/4 in E9260's full runs), while enabled one-hook builds do capture. No `fp_jpg`, no modified JPEG, no reopen.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - Mod: `artifacts/tests/qemu-cp16/FilmPost_ilce6400_8257_auto.mod`, `37,268 B`, `e0b8d481382c6a8648ace44b28f3f8eb6d563869c5c97edbfb978c8de5398c25` (flags `0x2C`).
  - Guard/core: `artifacts/tests/mlv2-fw200-build-1/{mlv2_guard_arm,mlv2.req}`, core FNV `0x7f740492`; loader log shows `core_load 7f740492`, `mod_on 1e7e0000`.
  - Runs: `QM4_SETTLE` 20/25 (t1-t6) and 24/25 (u1-u3); polls 45 (t) / 60 (u) at 1 s; `/proc/uptime` read in every poll.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp27/`):**
  - `filmpost_timed_2c.py`, `make_driver.py`, `patch_strict_gate.py`, `matrix.py`, `matrix2.py`, `matrix.log`, `matrix2.log`, `analyze.py`; runs `t1-t6/`, `u1-u3/` with `receipt.json`, `readiness.json`, `polls.json`, `film_post_poll_*.log`, `mod_loader_C_open1.log`, `run1/serial.log`, `export_after/`.
- **Method:**
  1. Stage guard + request + auto mod; install, open the menu until `auto_on`/`mod_on`, close it (E9265/cp22 arm C).
  2. Insert the 4 GiB SD, gate the shutter (bounded frame gate, or `wait_model_repair` with the settle as timeout), fire the two-stage shutter, then poll `/proc/uptime` + `film_post.log` every second.
  3. Eject, export, `verify_photo`, `fault_info`; classify the fault from the serial.
- **Observation:**
  - `auto_on`/`mod_on`/`fp_on` are present in every run; the loader log shows `core_load 7f740492` and `mod_on 1e7e0000`, so the mod is enabled and its hook page is resident (`06d00000-0759b000 r-xp` / `0759b000-0759c000 rwxp` / `0759c000-07900000 r-xp` for `libmpr.so`).
  - The `film_post.log` content is only `fp_on cfg=0000` in all nine runs, including the 60-poll ones that ran well past the deadline.
  - The three u-runs fault with the established `nfc_rsrc_event_` signature at `34.453359`, `36.169060`, `36.258349` — the same ~36 s deadline E9268 measured; no `UTIMER*` sample appeared.
- **Conclusion and its limits:**
  - The deadline route cannot be evaluated until the capture reaches `WriteStill` with the mod enabled: the failure is upstream (capture never fires), not an encode overrun.
  - Only the u-runs (shutters `13.4-14.6` s) are past every capture-valid point; the t-runs fired before it and are uninformative. The difference between the u-arms and the capturing one-hook arms is the presence of the EncodeStill patch, not the enablement state.
  - The change of readiness gate is a real variable: the strict gate fired at ~19 s wall where the loose gate fired at ~2 s, and both produced the same outcome, which is evidence that the gate is not the deciding factor.
  - Nine attempts, no capture: the null result is unambiguous even at n = 9.
  - No pass-count knob exists (claim 5); adding one would be new code.
  - No `fp_jpg`, modified JPEG, `mmap` record or reopen.
- **Next experiment:**
  1. **EncodeStill-only vs WriteStill-only, same auto-on path (the discriminator, running now as this round's successor):** build an EncodeStill-only mod (`0x079DFE1C`, resume `0x079DFE29`) with an `fp_es_enter` marker and run it against cp18's wsonly build for three captures each. If the EncodeStill hook never dispatches either, the second patch breaks the capture path without its handler running — the patch site itself; if it dispatches while the both-hooks build does not, the two patches interact.
  2. **Verify the hook while the menu is closed:** read both hook sites (`0x0759BE9A`, `0x0759BE1C`) on the enabled boot and confirm the RLC1-rebased jumps are intact when the shutter is pressed; E9260's full build logged no entry even though E9259 proved the patch applied, so "patched but never called" must be separated from "patched then self-reverted".
  3. **Only then re-run the timed attempt** with the corrected workload (32 batches/pass, ≤2 passes) and the guest-time instrumentation now in place; a slide of the settle toward the earliest capture-valid point is worth one variable, not more arms.
  4. If the capture cannot be made to fire with the mod on, the QM-4 receipt needs the mod's enable/deferred-activation path fixed first, and the nfc deadline root-cause becomes the parallel track rather than the fallback.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
