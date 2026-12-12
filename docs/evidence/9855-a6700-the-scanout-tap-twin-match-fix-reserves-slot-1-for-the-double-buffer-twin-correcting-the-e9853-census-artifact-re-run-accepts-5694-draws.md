# E9855 — the scanout-tap twin-match fix reserves slot 1 for the FBRM double-buffer twin, correcting the E9853 glyph-steals-slot-1 census artifact; the E9853-schedule re-run accepts 5694 draws (A=2752 / B=2942), retracting the density-floor verdict

**Date:** 2026-12-12
**Round:** E9855 (autonomous lever — re-opened after the E9854 hand-over; a measurement-integrity fix in the emulators checkout, **not** a frontier row)
**Type:** machine-code fix (emulators `d35a721`, layout-neutral) + verification re-run — no frontier row touched
**Predecessors:** E9853 (density-floor verdict — corrected in place by this round), E9854 (lever-exhausted hand-over — density dimension corrected in place), E9846 (`gpe-draw-spc` default-on), E9852 (last honest densification step)

## 1. Question

E9853 reported **4244 accepted draws** against **9547 guest-issued** (an acceptance rate
of 44.5 %, down from 96–98 % at every lower density) and read the collapse as [I] "UI
saturation — the guest churns frames faster than the display pipeline can present them"
(E9853 §4). E9854 built its "density at its floor, draw lever exhausted" verdict on that
reading. Before accepting the hand-over, this round re-examined the collapse as a
potential **tap measurement defect** rather than a guest ceiling.

**Finding (root cause).** The defect was in the scanout tap, not the guest. The tap
latches at most two FBRM windows (`A6700_SCANOUT_MAX_SURFACES = 2`). In E9853 a 6×6 glyph
buffer (`0x10a7b980`, rgba8888, stride 80) won the **slot-1 latch race at draw #7**
(epoch 41647) — *before* the second 640×480 display buffer (`0x38fb4100`, buffer A) was
drawn. Every later draw to buffer A was then refused "no free surface (two windows
latched)", so the census counted only buffer B (`0x37216100`): 4242 of 4244 accepted draws
went to B, 2 to the glyph, and **zero to buffer A**. The 44.5 % "acceptance rate" was the
tap rejecting half of the display buffers, not the guest churning.

**Evidence (E9853 `model.log.gz`, [O]):**

- `latched window 0 base=0x37216100 640x480 rgba4444 stride=640 at draw #2` (buffer B)
- `latched window 1 base=0x10a7b980 6x6 rgba8888 stride=80 at draw #7` (glyph steals slot 1)
- `draw #8 … 68x6 dst=0x10a7b98c … refused: overlaps latched window 1 … different layout`
- `draw #13 op=0x01 dst=0x10a7d780 refused: no free surface (two windows latched)`
- E9853 `draws.jsonl` `base_pa`: `0x37216100`=4242, `0x10a7b980`=2, `0x38fb4100`=**0**.

**Contrast ([O]).** E9846 / E9847 / E9852 all latched window 1 = `0x38fb4100` (the real
second display buffer) at draw #24 — only E9853 let the glyph win slot 1. E9852's honest
A/B split was 50.0 % / 50.0 % (1895 / 1893). The defect is a **latch race**: whichever
distinct window appears first as a "second window" takes slot 1; in E9853 that was the
glyph, because the denser schedule drew it before buffer A.

## 2. The fix (emulators `d35a721`, layout-neutral)

In `a6700_scanout_draw()` (`sony-a6700.c`), **slot 1 is now reserved for the FBRM
double-buffer twin of window 0** — identical geometry (width, height, `stride_px`, bpp),
different base. A window whose geometry does not match window 0's does not latch into slot
1; the `idx < 0` refusal names it ("not the double-buffer twin of window 0 … slot 1
reserved"). The refusal **reuses the existing `refused.third` counter**, so there is **no
struct-field change and the layout identity is intact** (no `a6700-layout` drift, vmstate
unchanged, pair rungs still load — verified: the run loaded `pair:e9581-e38000` with
`layout_rebind: None`, identical to E9853).

A size-floor heuristic was considered and **rejected**: the `0x10a7xxxx` region holds
several small UI buffers, so a ≥16 px floor could still let a non-display buffer steal
slot 1. The twin-geometry requirement is exact and firmware-derived (FBRM double-buffering
pairs two identically-shaped buffers).

**Build.** `A6700_BIN_ID=e9855-twinfix2` → binary
`~/qemu-a6700-build/bins/e9855-twinfix2-db05e23a/qemu-system-aarch64`. Layout-neutrality
verified: `grep -c "A6700Scanout" <build-log>` = 0. (The first attempt, `e9855-twinfix`,
added a `twin` field to the refusal struct and tripped a `struct A6700Scanout: definition
changed` drift on both ap and cp — reverted; the existing counter was reused instead.)

## 3. Verification re-run (E9853 schedule, fixed binary)

The exact E9853 schedule was re-run: 88 pairs @ 1000 ms over 40000..127000 guest ms
(`ap-keys-e9855.txt` = a copy of `ap-keys-e9853.txt`), same binary lineage, same rung
(`e9581-e38000`) / pair snapshot, same 64-frame tap; **only the twin-match fix differs**.
Run `e9855-m2-keys-130k`, wall 878.2 s, exit 0, verdict `pass`, all checks ok, all three
M0 co-sim gates reached (the third live verification of the E9850 gate track).

**Results ([O], E9855 `draws.jsonl` + `model.log.gz`):**

| Quantity | E9853 (defect tap) | E9855 (fixed tap) |
|---|---|---|
| **accepted draws (metric)** | 4244 | **5694** |
| — buffer B `0x37216100` | 4242 | 2942 (51.7 %) |
| — buffer A `0x38fb4100` | **0** | **2752 (48.3 %)** |
| — glyph `0x10a7b980` | 2 | 0 |
| window 1 latch | glyph `0x10a7b980` @ #7 | **buffer A `0x38fb4100` @ #45** |
| guest-issued `draw_count` | 9547 | 7225 |
| acceptance rate | 44.5 % (artifact) | 78.8 % |

- **The fix works as designed:** `latched window 1 base=0x38fb4100 640x480 rgba4444
  stride=640 at draw #45 epoch=42102` (buffer A, not the glyph). The glyph (draw #7) is
  refused by the new check: `refused: not the double-buffer twin of window 0
  (base=0x37216100 640x480 rgba4444 stride=640), slot 1 reserved`.
- **Buffers A and B are genuine double-buffer twins:** A's first snapshot (draw #45) has
  sha256 `34c69899…` (all_zero=1, uniform=1), **identical to B's first snapshot** (draw
  #2) — both start blank and diverge as content is drawn.
- **The A/B split is ~50/50** (2752 / 2942), matching E9852's honest double-buffer pattern.

## 4. Census correction and the density curve

The E9853 density point (4244) is **retracted** as a measurement artifact. The honest
census for the 88-pair @ 1000 ms schedule is **5694** (E9855). The corrected density
curve (accepted draws — the metric, FINDINGS section (c)):

| Round | Pairs @ spacing | Accepted | Step |
|---|---|---|---|
| E9846 | 13 @ ~7000 ms | 1177 | — |
| E9847 | 26 @ 3500 ms | 2203 | +87.2 % |
| E9851 | 45 @ 2000 ms | 2961 | +34.4 % |
| E9852 | 59 @ 1500 ms | 3788 | +27.9 % |
| E9853 (retracted) | 88 @ 1000 ms | ~~4244~~ | ~~+12.0 %~~ |
| **E9855 (corrected)** | 88 @ 1000 ms | **5694** | **+50.3 % over E9852** |

The corrected E9852→E9853 step is **+50.3 %** (3788 → 5694), not +12.0 %. The density
lever was **not** nearing its floor — E9854's "density at its floor" and "draw lever
exhausted" verdicts are **retracted** (the E9853 and E9854 records carry in-place
corrections; their key-set / chord / sequence / frontier dimensions, which are static
analyses independent of the tap defect, remain valid).

**Caveat [I] — run-to-run variance.** E9855's guest issued **7225** draws against E9853's
**9547** for the identical schedule. The guest's draw issuance is not perfectly
reproducible under the wall-clock frame sync (`sysv-clock=on`): animation / transition
draws vary between runs. So 5694 is a **receipt-backed but variance-bounded** census —
the corrected step (+50.3 %) is directionally robust (5694 ≫ 3788), but the exact value
carries run-to-run uncertainty. The fix does not change guest logic (the tap is a passive
observer); the variance is a property of the emulation, not of the fix.

## 5. Verdict

- **The E9853 acceptance collapse was a scanout-tap measurement artifact**, not a guest
  UI ceiling. The tap's slot-1 latch race let a 6×6 glyph starve the second display
  buffer; the twin-match fix reserves slot 1 for the FBRM double-buffer twin and restores
  buffer A to the census. [O — census + latch logs]
- **The honest 1000 ms census is 5694 accepted draws** (A=2752, B=2942), +50.3 % over
  E9852. The density lever still moves; it was not at its floor. [O]
- **The fix is layout-neutral** (reuses `refused.third`; no struct / vmstate change; pair
  rungs still load with `layout_rebind: None`). emulators `d35a721`. [O]
- **E9854's non-density dimensions remain valid:** key-set hardware-bounded (5 ADC keys
  share one port; front keys collapse into the blocked frontier F31-H28/H31), chord
  negligibility (< 0.2 %), sequence lacks-a-contract. These are static analyses
  independent of the tap defect. [O/I]

## 6. Next boundary

- The frontier remains blocked for its own metric movement (F31-H28 vcom dead receiver
  `0x730BBA`; F31-H31 SIO completion peer external, absent from every image; the front-key
  producer `0x90280132` collapses into the same rows). **E9855 does not touch the
  frontier** — the tap fix is a measurement-integrity lever in the emulators checkout,
  autonomously actionable without owner / peer input.
- The **density lever is live again**: further densification (below 1000 ms) or schedule
  refinement can be tested autonomously. E9854's "500 ms predicted diminishing" was based
  on the retracted saturation reading and should be re-evaluated against the corrected
  curve.
- Open follow-up [U]: **is the co-sim's guest draw issuance reproducible for a fixed
  schedule?** The 9547 vs 7225 variance indicates it is not (wall-clock frame sync). A
  reproducibility characterisation would tighten the density curve's error bars.
