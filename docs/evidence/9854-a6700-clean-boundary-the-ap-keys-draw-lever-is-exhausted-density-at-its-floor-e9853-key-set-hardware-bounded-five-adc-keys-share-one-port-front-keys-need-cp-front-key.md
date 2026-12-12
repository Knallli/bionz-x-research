# E9854 — clean boundary: the ap-keys draw lever is exhausted; density at its floor (E9853), key-set hardware-bounded (five ADC keys share one port, front keys need cp-front-key), chord dimension negligible — CORRECTED by E9855: the density-floor / lever-exhausted verdict is withdrawn (E9853 was a tap undercount; the corrected 1000 ms census is 5694, +50.3 % over E9852, so the density lever is live); the key-set / chord / sequence / frontier dimensions remain valid

**Date:** 2026-12-12
**Round:** E9854 (static analysis round — no run; concludes the draw-lever search)
**Type:** static hardware-contract analysis + quantitative negligibility analysis — no machine-code change, no run
**Predecessors:** E9853 (density floor; evidence `9853-…-4244-accepted-draws-…md`), E9848 (ap-keys model, E9448), E9806 (cp-front-key ⊥ cp-link)

> **CORRECTION (E9855, 2026-12-12) — the density-dimension conclusion and the overall
> "lever exhausted" verdict are SUPERSEDED; the key-set / chord / sequence / frontier
> dimensions remain valid.** E9854's verdict rested on E9853's "density at its floor"
> reading (acceptance-rate collapse 44.5 %, step increment shrinking to +12.0 %).
> E9855 established that the 44.5 % collapse was a **scanout-tap measurement artifact**
> (a 6×6 glyph buffer stole slot 1, starving buffer A `0x38fb4100`), not UI saturation.
> With the fixed tap (emulators `d35a721`), re-running the exact E9853 schedule yields
> **5694 accepted (A=2752, B=2942)** and the corrected E9852→E9853 step is **+50.3 %**
> (3788 → 5694), not +12.0 %. Density was therefore **not** at its floor, and the draw
> lever is **not** exhausted — the density dimension remains an autonomously live path
> (see evidence record E9855). The key-set hardware-bounded analysis (5 ADC keys share
> one port; front keys collapse into the blocked frontier), the chord negligibility
> (< 0.2 % — though its cited "44.5 % saturation" rationale is superseded), the
> sequence lacks-a-contract finding, and the frontier collapse (F31-H28/H31) are static
> analyses independent of the tap defect and **remain valid**.

## 1. Question

After E9853 put the draw lever's **density** dimension at its floor (acceptance-rate
collapse 96.3 % -> 44.5 %, step increment shrinking to +12.0 %), the question is
whether any remaining **key-set** dimension (richer keys, overlapping/chorded
presses, targeted sequences) can raise the co-sim scanout draw count. This round
answers it statically, from the ap-keys model's hardware contract.

## 2. The ap-keys hardware contract (static, [O] from the model code)

From `emulators/qemu-a6700/hw/arm/sony-a6700.c` (`a6700_ap_key_names[]`,
`a6700_ap_keys_load` / `a6700_ap_keys_fire`, the E9448 comment block):

- The five ADC keys **enter / up / left / down / right all share ONE ADC port
  `adc0.0`** (unit 0, port 0), each driving a distinct level band (enter
  0x000..0x05B, up 0x05C..0x111, left 0x112..0x1B7, down 0x1B8..0x257, right
  0x258..0x304). `a6700_adc_set_key_level(adc_dev, unit, port, level)` sets **one
  level per port** — a resistor-ladder key matrix (one ADC key-scan line), exactly
  the real camera's topology.
- **Consequence:** two ADC keys CANNOT be pressed simultaneously. A second press
  overwrites the first level on the shared port; `input.ko`'s 10 ms scan reads a
  single ADC level and classifies it as ONE key. Overlapping ADC keys are
  **physically inexpressible** — not a modeling gap.
- `custom` is the only independent line: **GPIO 17.18, active low**.
- Front keys **menu / play / power** are type-4 FRONT keys served by the
  `cp-front-key` stand-in, which **needs cp-peer and is mutually exclusive with
  cp-link** (E9806). Co-sim uses cp-link (real CP), so front keys are
  **unavailable in co-sim**. Their real-firmware producer is the CP key-state
  producer behind `0x90280132` — [U], the blocked frontier (F31-H28/H31; peer
  absent from every image, fabrication forbidden; E9841/E9842/E9844/E9849).

## 3. The expressible key-set is fixed; the remaining dimensions do not move the metric

In co-sim (cp-link mode) the ap-keys model can express exactly **6 keys**: 5 ADC
keys on the shared port `adc0.0` (one at a time) + 1 GPIO custom. This is what
E9847/E9851/E9852/E9853 already exercise. There is no richer expressible key-set
without either overlapping ADC keys (physically impossible) or front keys (blocked
frontier).

- **Chord dimension (custom + ADC) — quantitatively negligible.** The only
  expressible chord is custom + one ADC key (`notes/e9854/scripts/gen_schedule.py`
  designed such a schedule; NOT run). At a 2000 ms density over 45 pairs there are
  ~7-8 custom slots; chording every 3rd yields ~2-3 chords per run. Even if a chord
  rendered as two distinct frames, that is <= ~6 frames — **< 0.2 % of the 2961
  baseline**. E9853 already showed the binding constraint is the UI's genuine frame
  output (guest issued 9547 draws, the tap accepted 44.5 %): the UI churns frames
  faster than the display path presents them, so a handful of chords cannot raise the
  distinct-frame output. The UI response to a custom+arrow chord is also [U] (no
  contract for `input.ko`'s multi-source scan; E9448-E9452 show RIGHT/CUSTOM alone
  display "not available in Intelligent Auto", no evidence of chord shortcuts).
  Expected effect < 0.2 %, predicted null — a ~15-min run would be motion, not
  advance, so it was not run.
- **Key-sequence / pattern dimension — lacks a contract.** The cycle already repeats
  all 6 keys (covering the reachable single-key UI states); there is no contract for
  the UI state graph (which sequences reach which submenu), so a targeted sequence
  cannot be designed productively; and E9853 shows the UI frame output is the binding
  constraint regardless of sequence. Not pursued.

## 4. Verdict — the draw lever is exhausted

The ap-keys draw lever is **exhausted within the co-sim's hardware contract**: *[SUPERSEDED by E9855 — this verdict rested on E9853's artifactual density-floor reading; with the fixed tap the density lever still moves (+50.3 % step, 5694 accepted), so the lever is not exhausted. The key-set / chord / sequence dimensions below remain valid.]*

1. **Density dimension:** ~~at its floor~~ *[SUPERSEDED by E9855 — E9853 was a tap undercount; the corrected step is +50.3 % (3788 → 5694) and density was not at its floor; see the correction above.]* (E9853, receipt-backed: 4244 accepted draws,
   acceptance-rate collapse 44.5 %, step increment shrinking +87.2 -> +34.4 -> +27.9
   -> +12.0 %).
2. **Key-set richness:** hardware-bounded — 5 ADC keys share one port (no overlap),
   front keys need the blocked frontier producer (F31-H28/H31).
3. **Chord dimension:** quantitatively negligible (< 0.2 %, predicted null).
4. **Sequence dimension:** lacks a contract to design productively.

The remaining lever (a richer key-set via front keys) **collapses into the blocked
frontier** (F31-H28/H31: CP key-state producer, peer absent from every image,
fabrication forbidden). There is no remaining autonomously-testable dimension that
moves the co-sim scanout draw count. The co-sim has reached **4244 accepted draws /
9547 guest-issued / all three M0 co-sim gates** on the identical binary
(`e9846-spcdefon-58e42ff4`, no probe token).

## 5. Hand-over — next input needed

- **Owner input to unblock the frontier** (F31-H28/H31): the CP key-state / SIO /
  vcom peer is absent from every image; a model needs a firmware-derivable contract
  that does not exist (boundary established by E9841/E9842/E9844/E9849). Relaxing the
  fabrication limit (forbidden) or supplying peer firmware would be required.
- **Or accept the boundary:** the autonomous metric lever (co-sim scanout draw count)
  is exhausted at 4244 accepted draws; the M0 co-sim gate track reaches all three
  milestones. Progress now requires owner input, not another schedule round.

This is a clean hand-over per the playbook "When to stop and hand over": the last
finding is recorded, the stuck thing (the CP key-state / SIO / vcom peer) is named
with its frontier rows (F31-H28/H31) and addresses (`0x90280132`, `0x740017`,
`0x730BBA`), both repos are committed and pushed, and the next input needed (owner
decision on the frontier) is stated. One-line next-run command (only if a density
re-confirmation is wanted): see `docs/a6700-cp/NEXT_SESSION.md`.