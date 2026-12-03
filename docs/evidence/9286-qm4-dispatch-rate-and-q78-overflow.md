# E9286 — QM-4 dispatch rate and the q78 destination budget: the WriteStill patch is present at the shutter in every no-entry run, a pre-window MENU open/close does not restore dispatch (2/6 vs 4/6), and the q78 single-pass overflow is the 620,589-byte original-slot budget, which a single q65 pass fits (587,871 B)

- **ID:** E9286
- **Date:** 2026-12-01
- **Claim:**
  1. **Arm design (a1/a2, N = 6 each, one boot = one sample).** Every run is a packaged
     `sony-a6400` capture boot (`NFC_RFDET_IDLE=1`, `EXTRA=norandmaps`, QEMU
     `3c9bff6e…a55b`) with the marker-bearing both-hooks tramplog build
     (`FilmPost_ilce6400_8257_tramplog.mod`, `d977d235…8010`, 37,964 B, flags `0x2C`) through
     MLV2 fw200. The mandatory MENU open that loads the core and the MENU close that follows it
     are identical in both arms. **a1** then inserts the card and fires at guest uptime 19.6-21.2 s
     with no further panel input. **a2b** does the same and, after the card is mounted and at
     guest uptime 16.3-16.8 s, adds one MENU open + close (the E9246 lever) before the window.
     Runs are sequential, so both arms share one host load. Every run also reads the live
     WriteStill prologue at the rebased patched VA immediately before the shutter (a3).
  2. **Dispatch rates.** **a1: 2/6 (33 %)** — `a1-r3` and `a1-r6` logged `fp_ws_enter`; r1/r2/r4/r5
     did not. **a2b: 4/6 (67 %)** — r2/r3/r4/r6 entered; r1/r5 did not. Fisher's exact test on
     2/6 vs 4/6 gives p ≈ 0.57, so this round **does not support** the hypothesis that a menu
     open/close before the shutter causes the no-entry mode; if anything the direction is
     opposite. The historical aggregate over the same flow (cp30 p1-p4, cp31 r1-r4, cp32 b1-b4,
     cp38 m/t/u, cp42 calib/pp8/pp9) is **12/33 = 36 %**, consistent with both arms. No arm was dropped.
  3. **Two extra a2 samples are a confound and are reported separately, not pooled.** The first
     a2 pass (`a2-r1`, `a2-r2`) ran the extra MENU *before* the card insert, which pushed the
     mount to guest 16.85/16.99 s and left only 4.0/3.3 s between mount and shutter; both
     no-dispatched (0/2). The ordering was corrected to a2b (menu after mount) so the only
     difference from a1 is the menu action. The 0/2 pilot is recorded in the table and is **not**
     used in the arm comparison.
  4. **a3 — the WriteStill patch is present at shutter time in every sample, including every
     no-entry run.** The live `libmpr.so` r-xp/rwxp segment that covers file offset `0x89BE9A` is read
     through the guest's `/proc/<pid>/mem` (12 bytes) at the live rebased VA and compared with the
     mod's hook template (`00bfdff800f0010000000000`, fixup 6) and the stock prologue
     (`b0b582b000af044608463a60`). In all **12** arm samples the 12 bytes are
     `00bfdff800f001<entry>0000`: the non-fixup prefix and the post-fixup tail match the template,
     and the entry word equals `mod_on|1` from that run's `mod_loader.log` (e.g. `a1-r1`
     `0x1ceac001` vs `mod_on 1ceac000`). The read is identical before and after the window, and
     every no-entry run (`a1-r1`, `a1-r2`, `a1-r4`, `a1-r5`, `a2b-r1`, `a2b-r5`, plus the
     two a2 pilots) holds the patched bytes. **Therefore the no-entry mode is not a missing patch: dispatch is skipped
     downstream of a correctly installed WriteStill hook**, and only the four call sites the hook
     cannot see (shutter decision, MPR::WriteStill caller, card write, release path) remain.
  5. **q78 overflow — correction of the budget identity.** `fp_skip ovfl` is logged as
     `log_skip(s, "ovfl", orig_size, total_mmap)` (`film_post_mod.c:1503`), and the encoder is
     given `dst_cap = orig_size` (`:1387`), accepted only when `cand <= orig_size` (`:1440`).
     The `00378000` in `fp_skip ovfl 0009782d:00378000` is therefore the **working mmap**, not a
     destination budget. Recomputing `total_mmap` (`:1205-1208`) for W=6000, H=4000,
     `orig_size=620,589`, cfg 0000, with the 32-bit struct sizes (jdec 12,224 / jenc 3,768 /
     pool 124 / warg 8 × 3 / stacks 24,576 / y_strip 768,000 / c_strip 384,000 / x_q8 24,000 /
     3 × plane 501,008 / nz 167,008 / x_coords 72,000 / y_coords 48,000 / acc 8,000 /
     out 620,592) gives 3,635,360 → rounded 3,637,248 = **0x378000 exactly**
     (`q78_accounting.log`). The destination budget is the original JPEG slot
     **`0x9782d` = 620,589 B**. E9278's phrase "3,780,000 B destination budget" is corrected here.
  6. **The q78 pass needs more than the slot.** In the E9278 q78 runs the pass reached the cap in
     the batch starting at `my0=01b8` (440), i.e. **≤ 448 of 500 MCU rows** encoded before the
     encoder overflowed (`m1/film_post_poll_15.log:4, :60, :61`; 56 `fp_batch` lines). A linear
     row-rate extrapolation gives **≥ 692,621 B** (620,589 × 500/448) for the full pass: the q78
     rung is ~72 KB over the slot. An offline harness that drives the same header-only encoder
     over the captured stock JPEG overflows at row 458/500 for q78 and 429/500 for q92
     (`q78_accounting.log`:3-4, `host_qsize.c`), reproducing the same "q78 does not fit"
     ordering. **The harness is not a fit predictor and is subordinate here:**
     `q78_accounting.log`:5 records the *same host model overflowing at q65 as well* (row
     468/500, `fits=0`), because it runs a header-only encode of the 819,200-byte stock
     capture with no look pipeline and no destination-constrained fallback, so its absolute
     sizes are not the guest's and it cannot separate fitting from non-fitting rungs — it
     only orders the three rungs by how early they overflow. The governing evidence for the
     fitting rung is the **guest** measurement, the 587,871 B q65 core in b1; the no-look
     host model is the weaker instrument.
  7. **b1 fix — a single quality-65 pass fits and is receipted.** Diagnostic build
     `FP_SINGLE_PASS + FP_BASE_Q=65` on the current tracked source
     (`build-base65/FilmPost_ilce6400_8257_base65.mod`, 40,432 B, `fb0387cc…de66`, flags `0x2C`,
     two hooks, RLC1 libmpr reference `0x07144000`; the tracked default build is unchanged).
     `q65-r3`: shutter 20.202375 s guest, `fp_jpg #0001 wh=1770x0fa0 sz=0009782d->0008f85f
     mm=001c1000 cfg=4000 nw=3 sl=1 ms=00285b`, no fault; the exported
     `DCIM/100MSDCF/DSC00001.JPG` has its main core at **DQT 100,352 / EOI 688,221 = 587,871 B
     (0x8f85f)**, decodes at 6000x4000 (`bd00f3b3…9fc3`). 587,871 ≤ 620,589 with a 32,718 B
     (5.3 %) margin, in **10,331 ms** (a single pass).
  8. **The q65 rung is the ladder's own accepted rung.** The production ladder built from the
     same source with the same cfg (`build-ladderlog`, 40,484 B, `4bbabaf2…71f2`) dispatched in
     `ladder-r2` (20.486202 s) and logged `fp_jpg … sz=0009782d->0008f85f mm=001c1000 cfg=4000
     nw=3 sl=1 ms=005dbf`, i.e. the **same 587,871 B** as the single q65 pass, in 23,999 ms
     (2.32 single-pass times). The q92 and q78 rungs therefore fail on the slot and q65 is the
     first rung that fits; the single q65 pass is **core byte-identical** to the ladder's output
     (SHA-256 `b4072756…d8fb73` over the `[DQT 100,352, EOI+2 688,223)` core, 587,871 B, in both
     exports — `q65-core-hash.txt`). The two whole-JPEG digests differ (`bd00f3b3…9fc3` vs
     `3a57a675…4067273`, `q65-r3/analysis.json`:94, `ladder-r2/analysis.json`:94), so identity is
     claimed for the core range only, not the whole file.
  9. **Configuration honesty.** This round's diagnostic builds carry the current tracked
     submenu defaults, so the guest logs **`cfg=4000`** (halation Off, 35mm ISO 250 grain,
     quality High 92) and the working mmap shrinks to `mm=001c1000` (no halation planes).
     E9278's accepted 584,455 B was `cfg=0000` (halation 35mm). The two sizes are different
     configurations, not a contradiction; the *rung* conclusion (q92 and q78 over the slot, q65
     fits) holds in both.

| run | arm | shutter (guest s) | mount (guest s) | dispatch | hook bytes at shutter | fault |
|---|---|---|---|---|---|---|
| a1-r1 | a1 | 20.440764 | 7.604592 | none | `00bfdff800f001c0ea1c0000` | none |
| a1-r2 | a1 | 20.428989 | 7.335229 | none | `00bfdff800f001008e1e0000` | `liro-kliro_51` vector 0x0 at the shutter |
| a1-r3 | a1 | 20.553214 | 7.542465 | **enter** | `00bfdff800f001009e1d0000` | none |
| a1-r4 | a1 | 20.415347 | 7.577098 | none | `00bfdff800f001c01d1e0000` | none |
| a1-r5 | a1 | 20.448017 | 7.236030 | none | `00bfdff800f00100cb1e0000` | none |
| a1-r6 | a1 | 20.426397 | 7.511192 | **enter** | `00bfdff800f001c05d1f0000` | none |
| a2b-r1 | a2b | 20.403027 | 7.463113 | none | `00bfdff800f001407c1e0000` | none |
| a2b-r2 | a2b | 20.324371 | 7.412572 | **enter** | `00bfdff800f001903e1e0000` | none |
| a2b-r3 | a2b | 20.506649 | 7.190038 | **enter** | `00bfdff800f001c04a1d0000` | none |
| a2b-r4 | a2b | 20.478493 | 7.439040 | **enter** | `00bfdff800f001605b1d0000` | none |
| a2b-r5 | a2b | 20.280624 | 7.624905 | none | `00bfdff800f001c03d1e0000` | none |
| a2b-r6 | a2b | 20.413345 | 7.503425 | **enter** | `00bfdff800f001c02d1e0000` | none |
| a2-r1 (pilot) | a2 | 20.916615 | 16.852569 | none | `00bfdff800f001305d1d0000` | none |
| a2-r2 (pilot) | a2 | 20.303739 | 16.985082 | none | `00bfdff800f001901e1e0000` | none |
| ladder-r2 | B ladder | 20.486202 | 7.264355 | **jpg** 587,871 B | `00bfdff800f001405e1d0000` | none |
| q65-r3 | B q65 | 20.202375 | 7.227848 | **jpg** 587,871 B | `00bfdff800f001307d1d0000` | none |

  The entry word in each hook read equals that run's `mod_on|1`; the source table is
  `dispatch-summary.tsv`.
- **Status:** **q78 is root-caused, not fixed:** the full pass needs ≥ 692,621 B against the
  620,589-byte original slot, so the q78 rung remains structurally unfit for that slot. The q65
  **diagnostic configuration** produces a fitting single pass (587,871 B, 10,331 ms, core
  byte-identical to the ladder's), but it dispatched in only **1 of 3** base65 boots (`q65-r2`
  was a clean no-dispatch), so it is a fitting rung, not a reliability fix. **A is bounded, not
  solved** — the no-entry mode persists at 2/6 (a1) and 4/6 (a2b), the WriteStill patch is
  proven present in every no-entry sample, and the menu-interaction hypothesis is neither
  supported nor excluded at this N. QM-4 remains a reliability item: 6 of 12 arm samples did
  not dispatch, and the B arm contributes a clean no-dispatch of its own (`q65-r2`).
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, `90d515cf…`; packaged inputs
    fingerprint unchanged in every run (`data_dir_unchanged: true`).
  - QEMU `qemu-system-arm` `3c9bff6e3e96e3c526b5c85398c40760e5ca17f6ff83d2efe669328fa2daa55b`
    (`$HOME/sony-a6400-qemu-11.1.3/build/qemu-system-arm`); **no rebuild this round**.
  - MLV2 fw200 `artifacts/tests/mlv2-fw200-build-1`; tramplog mod `d977d235…8010`;
    ladderlog `4bbabaf2…71f2` (40,484 B); base65 `fb0387cc…de66` (40,432 B); both diagnostic
    builds have flags `0x2C`, two hooks (`0x079DFE9A`/`0x079DFE1C`), and the tracked tree is
    unmodified (`FP_BATCH_LOG`, `FP_SINGLE_PASS`, `FP_BASE_Q` are `#ifdef`-only).
  - Guest `cfg=4000` in the B runs (tracked submenu default: halation Off); `cfg=0000` in the
    E9278 q78/u2 comparison.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp44/`):** `run_arm.py` (arm driver),
  `matrix_dispatch.sh` / `matrix_dispatch2.sh` (arms), `matrix_b.sh` (B), `build_diag.sh`
  (diagnostic builds under `build-ladderlog/`, `build-base65/`), `host_qsize.c` +
  `host_qsize_m1.log`, `mmap_probe.c` + `q78_accounting.log`, `dispatch-summary.tsv`,
  `dispatch-matrix.log`, `dispatch2-matrix.log`, `b-matrix.log`, `q65-core-hash.txt` (MED-1
  core SHA-256 comparison), and the per-run directories
  `a1-r1..r6/`, `a2b-r1..r6/`, `a2-r1..r2/`, `ladder-r1..r3/`, `q65-r1..r3/` with
  `analysis.json`, `serial.log`, `driver.log`, `polls.json`, `film_post_poll_*.log`,
  `mod_loader_open1.log`, `export_after/`.
- **Method:** `python -m tools.research.qemu_packaged_runner`'s `PackagedSession` plus a CP-44
  arm driver: boot → liveview gate → MLV2 install → MENU open (core load) → MENU close → card
  insert → (a2b only: MENU open+close at 16.3-16.8 s guest) → hook-site read → shutter at
  19.6-21.2 s guest → 20 × 1 s polls (stop on the marker) → eject → export → `verify_photo`
  plus DQT/EOI core measurement. B runs use `--stop-on jpg`, 90 × 2 s polls. Observer-free: no
  gdbstub and no TCG plugin in any run (E9211).
- **Observation:**
  - `dispatch-matrix.log` / `dispatch2-matrix.log` carry every run's JSON summary; a1-r3 and
    a1-r6 print `"dispatch": "enter"`, r1/r2/r4/r5 `"none"`; a2b r2/r3/r4/r6 print `"enter"`,
    r1/r5 `"none"`.
  - `q65-r3` log: `fp_mode manual`, `fp_on cfg=4000`, `fp_jpg #0001 … sz=0009782d->0008f85f
    mm=001c1000 cfg=4000 nw=3 sl=1 ms=00285b`; `ladder-r2` the same line with `ms=005dbf`.
  - B-arm attempt account (6 boots, 2 dispatched, each build **1 of 3**): `q65-r1` (UTIMER2
    fault, 21.824175 s, no dispatch), `q65-r2` (**clean — no fault — and still no dispatch**:
    `q65-r2/analysis.json`:92-100 has `"dispatch": "none"`, `fp_jpg_lines: 0`, and
    `"photo": {"error": "Expected exactly one new DCIM JPEG, found 0"}`), `q65-r3` (dispatch,
    587,871 B core); `ladder-r1` (UTIMER3, 21.817222 s, no dispatch), `ladder-r2` (dispatch,
    587,871 B core), `ladder-r3` (`uipc_dumper` process fault at 20.387279 s, no dispatch).
    `q65-r2` is therefore a no-dispatch independent of any fault, i.e. the QM-4 reliability
    mode is present in the B arm too, not only in the a1/a2b arms.
  - The base65 and ladderlog builds were built with `build_diag.sh`; the Unicorn suite on
    `build-ladderlog` passes all five pipeline checks (4:2:2, 4:2:0, grain-only, halation-only,
    headerless; `ALL UNICORN CHECKS PASSED`, peak_mmap 524,288 B).
- **Conclusion and its limits:**
  - **A:** the no-entry mode is a dispatch skip, not a missing patch. At N = 6 per arm **both a
    benefit and a harm from the pre-window menu open/close remain unresolved**: the observed
    2/6 vs 4/6 difference is not statistically significant (Fisher's exact p ≈ 0.57) and a
    sample this size cannot exclude a real effect in either direction, so the menu-interaction
    hypothesis is neither supported nor ruled out at this N (see the N ≥ 12 item below). The
    remaining call sites are the shutter decision and the capture/release path inside av-cam;
    reading them needs a shutter-time observer the current harness does not have.
  - **B:** the overflow is a destination-capacity failure against the **620,589-byte original
    slot**, not against the 3,637,248-byte working mmap (recomputed to the logged `0x378000`).
    A single q65 pass fits (587,871 B, 10,331 ms) and its main core is byte-identical to the
    production ladder's accepted core (SHA-256 `b4072756…d8fb73` over `[DQT, EOI+2)` in both
    exports — `q65-core-hash.txt`; the whole-file digests differ, so only the core range is
    claimed), so the q92/q78 rungs are the ones that fail. This is a fitting diagnostic
    configuration, **not a q78 fix**: q78 still needs ≥ 692,621 B and remains unfit for the
    slot.
  - The single-pass q65 build is a **diagnostic configuration**, not a proposal to replace the
    ladder: the ladder already delivers the same 587,871 B, and the nfc-rfdet-idle fix removed
    the ~36 s deadline that the single-pass flag was invented for.
  - Both arms used the tramplog (non-encoding) build, whose only difference from the shipping
    build is the markers; the dispatch rate for the encoding builds in E9278/cp42 (3/5, 1/3,
    2/7) is consistent with the 40 % aggregate.
  - One fault class (`liro-kliro_51`, UTIMER2/3) rides on top of the sample and is recorded, not
    chased: 4 of 20 boots faulted, one of them at the shutter.
- **Next experiment:**
  1. Instrument the shutter decision (rear-panel input → av-cam event) at the instant of the
     release to tell "event dropped" from "capture request refused"; the WriteStill hook cannot
     observe either.
  2. Repeat a1/a2b at N ≥ 12 per arm only if a mechanism-level discriminator cannot be built;
     the current rates cannot separate a 33 % from a 67 % mode.
  3. If a single-pass encode is ever wanted for a different reason, use q65 and state the
     configuration (`cfg`), because the accepted rung depends on the halation/grain settings.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
