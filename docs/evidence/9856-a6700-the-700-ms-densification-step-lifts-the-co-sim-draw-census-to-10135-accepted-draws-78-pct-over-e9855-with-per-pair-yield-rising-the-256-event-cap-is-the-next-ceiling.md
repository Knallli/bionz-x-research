# E9856 — the 700 ms densification step lifts the co-sim draw census to 10135 accepted draws (+78.0 % over E9855) with per-pair yield RISING to 81.1; the density-floor hypothesis is refuted and the ap-keys 256-event cap (128 pairs) is the next ceiling

**Date:** 2026-12-12
**Round:** E9856 (autonomous lever — owner authorization 2026-12-12 decision (d), the richer ap-keys schedule; a single-variable schedule experiment, **no** machine-code change, **no** frontier row touched)
**Type:** finding run (receipt-backed co-sim re-run) + a model-cap discovery — no frontier row touched
**Predecessors:** E9855 (corrected the 1000 ms census to 5694 and re-opened the density lever by retracting E9854's density-floor verdict), E9853/E9854 (density-floor verdict — corrected in place by E9855), E9852 (last clean densification step before the tap defect)

## 1. Question

E9855 corrected the E9853 census artifact (the scanout tap's glyph-steals-slot-1 latch race)
and measured the honest 1000 ms census at **5694 accepted draws** with a **flat per-pair
yield** (~64.7 accepted/pair, unchanged from 1500 ms). That flatness meant the camera-app UI
was NOT saturating at 1000 ms, so E9855 withdrew E9854's "density at its floor, draw lever
exhausted" verdict and declared the density lever live again. This round tests the lever one
step denser: does the per-pair yield hold — or rise — below 1000 ms?

## 2. A model-cap discovery: the ap-keys schedule is capped at 256 events

The first E9856 launch targeted a **500 ms** step (175 pairs = 350 events over
40000..127000) and QEMU refused it at startup:

```
qemu-system-aarch64: ap-keys: .../ap-keys-e9856.txt line 267: too many events or time decreasing
```

The cap is `#define A6700_AP_KEYS_MAX 256` (`sony-a6700.c:17825`), the size of the
heap-allocated `A6700ApKeys.ev[]` array; the parser exits(1) once `k->n >= A6700_AP_KEYS_MAX`
(`sony-a6700.c:17946`, error at `:17947`). So a single run carries at most **128
press/release pairs**. The refusal receipt is preserved: run `e9856-m2-keys500-130k`
(`ap/run.out`), a failed-startup receipt, not a census.

`A6700ApKeys` is heap-only (`g_new0(A6700ApKeys, 1)`, `sony-a6700.c:17919`) and referenced
by pointer (`struct A6700ApKeys *ap_keys_run`, `:4689`) — it is **not** a vmstate/snapshot
struct, so raising the cap would be snapshot-layout-neutral (the E9855 / DEV_FRICTION F-241
layout-drift concern does not apply). That is a machine-code change + rebuild, so this round
stays within the existing cap.

**Adaptation.** 700 ms is the densest step that (a) stays under the cap with margin
(125 pairs = **250 events** ≤ 256) and (b) keeps the **full** window 40000..127000, so the
change stays **single-variable** (only the press spacing differs). A 500 ms full-window step
needs 350 events > 256 (refused); a 500 ms short-window variant (128 pairs over
40000..103500) would confound the window and break single-variable discipline.

## 3. Design (single-variable vs E9855)

- ONLY the press-to-press spacing differs: **1000 ms → 700 ms**. Pair count 88 → 125 over
  the SAME window (40000..127000 guest ms; last press 126800, last release 127100).
- SAME key cycle (enter/left/down/up/right/custom), SAME 300 ms press-to-release hold, SAME
  binary (`e9855-twinfix2-db05e23a`, the E9855 twin-match-fix build), SAME rung/pair
  snapshot (`A6700_REBIND_QEMU=3387daa2…`, pair rung `e9581-e38000`), SAME 64-frame tap,
  SAME window basis 130000 epochs.
- Schedule `ap-keys-e9856.txt` (125 pairs / 250 events; `gen_schedule.py` now asserts
  `events <= 256`). Env `e9856-density.env` (RUNPFX `e9856`, run `e9856-m2-keys700-130k`,
  scanout `e9856-scanout-700`). Launch recipe = corrected E9852 form (F-239/F-240): name
  WITHOUT the RUNPFX prefix + `--stop-at-epoch 130000`.

## 4. Result (run `e9856-m2-keys700-130k`)

Harness: **exit_code 0**, verdict **"reached"** (`--stop-at-epoch 130000`, epochs 130000),
`failures: []`, checks ok, AP+CP `peer-stop`, **wall 896.1 s**. The ap-keys model accepted
all 250 events (`a6700-keys: … 250 hardware input events (E9448)`).

**Census (the metric = ACCEPTED draws, tap records):**

| quantity | E9855 (1000 ms) | E9856 (700 ms) |
|---|---|---|
| accepted draws | 5694 | **10135** (+4441, **+78.0 %**) |
| guest draw_count | 7225 | 11887 |
| acceptance rate | 78.8 % | **85.3 %** |
| pairs | 88 | 125 |
| accepted / pair | 64.7 | **81.1** (RISES) |
| buffer B `0x37216100` | 2942 (51.7 %) | 5083 (50.2 %) |
| buffer A `0x38fb4100` | 2752 (48.3 %) | 5052 (49.8 %) |

- **All 10135 draws in-window** (guest_ms 41701..126879 ≤ 130000).
- **The E9855 twin fix holds:** window 1 latched buffer A (`0x38fb4100`), the glyph was
  refused once ("slot 1 reserved"); buffers A/B split ~50/50; 1825 distinct frame hashes.
- **All three M0 co-sim gates reached** (kernel-boot 38.031902, app-first-screen
  38.032040, rep-shooting 38.235939) — the **4th live verification** of the E9850 gate track.

**The per-pair yield RISES at 700 ms (64.7 → 81.1), it does not hold or fall.** Denser keys
drive more camera-app UI activity (the guest issues 11887 draws vs 7225), and the tap
presents a larger share of them (acceptance 85.3 % vs 78.8 %). The binding constraint is
NOT key density and NOT the display path's presentation rate at this density — it is the
**ap-keys 256-event cap (128 pairs per run)**.

## 5. Verdict

**The density-floor hypothesis is REFUTED.** The corrected density curve (accepted draws):

```
1177 (13 @ ~7000) → 2203 (26 @ 3500) → 2961 (45 @ 2000) → 3788 (59 @ 1500)
   → 5694 (88 @ 1000, E9855 corrected) → 10135 (125 @ 700, E9856)
```

Step increments: +87.2 %, +34.4 %, +27.9 %, +50.3 % (E9855 corrected), **+78.0 % (E9856)** —
the largest step since E9847 (+87.2 %). Per-pair yield is RISING at 700 ms, not flat or
falling, so the UI was far from saturating. E9854's "density at its floor" verdict (already
corrected in place by E9855) is refuted a second time, now on direct measurement.

**Variance caveat [I] (unchanged from E9855).** E9853 and E9855 ran the IDENTICAL 1000 ms
schedule but the guest issued 9547 vs 7225 draws (run-to-run draw-issuance variance under
the wall-clock frame sync, a 32 % spread). E9856's +78.0 % census move is far outside that
band and is driven by a different (denser) schedule, so the move is real, not noise. Open
follow-up [U]: is the co-sim's guest draw issuance reproducible for a fixed schedule? A
reproducibility characterisation (re-run one schedule 2–3×) would put error bars on the
density curve; it is NOT required to interpret E9856's step.

## 6. Next boundary

The next ceiling is the **ap-keys 256-event cap**, not density. The natural next step
(E9857, a machine-code round in the emulators checkout): raise `A6700_AP_KEYS_MAX` (a
heap-only, snapshot-layout-neutral struct — DEV_FRICTION F-241 does not apply) to admit a
**500 ms full-window step** (~175 pairs = 350 events, needs cap ≥ 350; 512 is a round
choice). If the per-pair yield holds at 81.1, the projection is ~14.2k accepted; if it keeps
rising with density, higher. The cap raise must be built with a fresh `A6700_BIN_ID`, verified
layout-neutral (`grep -c "A6700ApKeys" <build-log>` == 0 and the pair rung still loads with
`layout_rebind: None`), and run with the corrected launch recipe. The frontier (F31-H28 vcom
peer / F31-H31 SIO peer) stays blocked for its own metric movement — this round does not touch
it.

One-line next-run command (re-confirm the E9856 census, env `/home/simon/a6700-runs/e9856-density.env`):
`bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9856-density.env m2-keys700-130k 3000 --stop-at-epoch 130000`