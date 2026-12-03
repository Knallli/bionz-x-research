# E9273 — BM-4.2 batch-rate measurement: the q78 single pass runs at ~3 batches/s over a 63-batch pass and is ~6.4 s short of the ~36 s deadline

- **ID:** E9273
- **Date:** 2026-11-29
- **Claim:**
  1. **The build.** The q78 single-pass marker build plus per-batch logging (`#ifdef FP_BATCH_LOG` around the quality pass and the `my0` loop in the cp17 marker source): `artifacts/tests/qemu-cp32/baseq/FilmPost_ilce6400_8257_q78.mod`, `38,172 B`, `a0b0bac399874e93…`, flags `0x2C`, 2 hooks, RLC1 libmpr `0x07144000`; `FP_SINGLE_PASS` + `FP_BASE_Q=78` + `FP_BATCH_LOG`. Unicorn (`/tmp/uc-venv`, `--target ilce_6400_8257`): **5 pipeline checks PASS** (4:2:2 18473→7714, 4:2:0 15271→7069, grain-only 2.98, halation-only 77.7, headerless 17824→7052); the diag-probe assertion still fails on `fp_prb` because the marker source replaces `process_still_info` with logging.
  2. **Four captures at a 30-poll window** (`matrix.py`: `QM4_POLLS=30`, `QM4_POLL_S=2.0`; ≈60 wall-s ≈ 35-38 guest-s at the ~0.53 guest-s/wall-s this boot runs at, settle 30/32/34/33):

     | run | shutter (guest) | `fp_ws_enter` | batch lines | last `my0` | `fp_jpg` | JPEG | fault |
     |---|---|---|---|---|---|---|---|
     | b1 | 18.796049 | no | 0 | — | no | none | `36.288847` |
     | b2 | 19.898591 | no | 0 | — | no | none | `36.284053` |
     | b3 | 21.555783 | **yes** | **41** | `0x140` (320) | no | none | `35.113706` |
     | b4 | — | (in flight at report time) | — | — | — | — | — |

  3. **The rate is measured; the pass is larger than this record first said.** b3's log carries `fp_pass t=00 rows=01f4`, i.e. `jdec->mcus_y = 500` (at a 4000-px height that is `(4000 + 7) >> 3`, so vmax = 1: this capture path is **4:2:2 with 8-px MCU rows**, not 4:2:0). The pass is therefore `ceil(500/8) = 63` batches, and b3 completed 41 of them in 13.6 s → **~3.0 batches/s**, so a full pass is **≈20.8 s** against the **14.4 s** the deadline allowed at a 21.6 s shutter: **≈6.4 s short**, not 2-3 batches. (The earlier 375/8 ≈ 47 figure used `mcus_x`, the wrong axis; E9261's 32-batch estimate carried the same 4:2:0 assumption and is wrong on this axis too.)
  4. **Verdict.** QM-4 is **not** satisfied — no `fp_jpg`, no modified JPEG, no reopen — and the shortfall is now quantified at **≈6.4 s**. The arithmetic lever is the frame size, but less generously than first stated: at 12M (≈4242x2828) the same 4:2:2 path gives `mcus_y = 354` → **45 batches ≈ 15 s**, which fits only at the **early end** of the capture-valid window (a ~19 s shutter leaves ~17 s, i.e. ~2 s margin) — not comfortably.
  5. **Dispatch is not reliable — and it may be the first problem.** b1 and b2 dispatched nothing and still faulted at `36.29`/`36.28`; counting the chain's run directories (cp30 p1-p4, cp31 r1-r4, cp32 b1-b4) the no-entry set is p1/p2/p4 + r4 + b1/b2 = **6 of 12 runs = 50 %**. A lost dispatch masks any budget measurement, so this now ranks above the frame lever.
- **Status:** QM-4 / BM-4.2 remain open. The single-pass diagnostic flags (`FP_SINGLE_PASS`, `FP_BASE_Q`, `FP_BATCH_LOG`) are diagnostic-only and must not ship as production defaults.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, `90d515cf…`; E0785 media env + native `ulogio` + `norandmaps`; settle 30-34; `QM4_READY_MODE=none`; 30 polls at 2 s.
  - Mod `a0b0bac3…`; guard `7fbeb06a…`; core FNV `0x7f740492`.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp32/`):** `build_batchlog.sh`, `baseq/`, `matrix.py`, `matrix.log`; runs `b1-b4/` with `receipt.json`, `readiness.json`, `polls.json`, `film_post_poll_*.log`, `run1/serial.log`, `export_after/`.
- **Observation:**
  - b3's log: `fp_on cfg=0000`, `fp_ws_enter r0=…`, `fp_pass t=0 rows=…`, then 41 `fp_batch my0=…` lines with the last at `0x140`, and no `fp_jpg`/`fp_ws_after_process`.
  - b1/b2 logs: `fp_on cfg=0000` only, then the 36.28/36.29 nfc fault.
- **Conclusion and its limits:**
  - The rate measurement is solid for the one run that dispatched (b3); the other three add no rate data.
  - The ≈6.4 s shortfall rests on one dispatching sample; the rate (~3 batches/s) is firm, the exact margin is not.
  - b1/b2's no-dispatch failures mean the QM-4 attempts have two independent failure modes: no entry (**6/12 = 50 %** over cp30-cp32) and a **~6.4 s** shortfall when entry does happen.
  - No `fp_jpg`, modified JPEG, `mmap` record or reopen.
- **Next experiment:**
  1. **Dispatch reliability first (50 % loss):** compare `fp_on` state, the three hook sites and the shim cave at the moment of the shutter in entry versus no-entry runs; a menu open/close before the shutter (E0555: menu-exit triggers a recompute) is the cheapest candidate to retry.
  2. **Frame size second, with its margin stated:** 12M gives 45 batches ≈ 15 s, which fits only with a ~19 s shutter (~17 s budget, ~2 s margin); the attempt is unlikely to complete at a 21 s shutter.
  3. **nfc root-cause third:** a ~41 s deadline would fit the 63-batch full-size pass (~20.8 s) as well.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
