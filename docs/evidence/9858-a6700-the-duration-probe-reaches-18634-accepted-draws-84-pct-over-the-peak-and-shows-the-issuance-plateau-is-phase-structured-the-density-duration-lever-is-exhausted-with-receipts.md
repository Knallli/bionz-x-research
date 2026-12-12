# E9858 - The duration probe reaches 18634 accepted draws (84 pct over the peak) and shows the issuance plateau is phase-structured: the density/duration lever is exhausted with receipts

**Date:** 2026-12-12
**Predecessors:** E9857 (the cap raise 256→1024 + the 500 ms step, 9320 accepted, the density ladder exhausted), E9856 (the 700 ms peak, 10135 accepted), E9855 (the scanout-tap twin fix; honest census), E9850 (the co-sim gate track).
**Run:** `e9858-m2-keys700-long-250k` (WSL, receipts under `/home/simon/a6700-runs/`), binary `e9857-keycap-7a58bcbc` (NO rebuild — the E9857 cap raise; lineage recorded-rebind accepted, all other identity keys strict), pair rung `e9581-e38000`, scanout `/home/simon/a6700-runs/e9858-scanout-long`, env `/home/simon/a6700-runs/e9858-long.env`.
**Machine code:** none this round — measurement-only round (research-only commit; the emulators checkout stays at `c0322c4`).

## 1. Why this round: the plateau's shape decides the next lever

E9857 measured the spacing ladder exhausted (700 ms peak 10135, 500 ms 9320,
issuance plateaus at ~11.6k per 130 s window). The open question was the SHAPE
of the plateau: RATE-limited (the accepted rate stays stationary per guest
second, so a longer window scales the census) or CONTENT-limited (the UI winds
down, so the lever is fully exhausted). The pre-run prediction
(`notes/e9858/scripts/predict_rate.py`, run BEFORE launch) binned both
baselines: E9856 119.0/s overall (bins collapse to 41/23 per second in the
last ~20 s), E9857 109.2/s (dips mid-window then recovers) — the two bin
shapes DIFFER, so the rate tracks the UI-state trajectory, which varies run to
run. Stationary projection: ~22.6k–24.6k over the 207 s key window.

**Decision thresholds recorded pre-run** (`notes/e9858/notes.md`): ≥ 20k
accepted = RATE-limited (the window is the lever); 15k–20k = partial decay
(one more extension round, then stop); < 15k = CONTENT-limited (the lever is
exhausted; next frontier = display-path modelling or the CP-JPEG codec model).

## 2. Design (single-variable vs E9856, the peak run) [A]

Only the DURATION changes: keys 40000..246500 (296 pairs = 592 events ≤ the
1024-event cap raised by E9857; 512 would not admit it), stop-epoch 250000.
SAME spacing (700 ms — the peak density), key cycle (enter/left/down/up/right/
custom), 300 ms hold, rung `e9581-e38000`, 64-frame tap, binary lineage
(`e9857-keycap-7a58bcbc` = E9855 twin fix + the cap raise; the cap raise is
enabling infrastructure — inert at ≤ 256 events, exercised here at 592).
Assumption: the E9855/E9857 binary lineage does not alter guest behavior at
the baseline window (E9857 verified the cap raise inert below 256 events;
this run's 40..127 s region should reproduce E9856's profile — it does, §3).

## 3. Run receipts [O]

- Launch `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9858-long.env m2-keys700-long-250k 3000 --stop-at-epoch 250000`
  (WSL, prism-research tree): **LAUNCH_EXIT=0, verdict pass, wall 1909.7 s,
  failures [], layout_rebind None.**
- Parser: **592 hardware input events accepted** (`a6700-keys: ... 592 hardware
  input events (E9448)`) — the cap raise is exercised live; the old 256 cap
  would have refused at startup (E9856 receipt).
- **592/592 key events fired**, scheduled==guest at every event; last #592 at
  guest 246.800 s = "left release" (cycle index 295 mod 6 = 1 = "left" ✓).
- All 10 content checks ok: 606618 AP→CP WRITE frames forwarded (cumulative,
  rung-restored counters), bridge HELLO both sides, no refusals / unserved
  reads, no link ERROR, no DMA fail, AP+CP peer-stop (QMP request), link
  reopened quiescent both sides.
- Gates (harness `ap/gates.json`): **all three M0 gates reached** —
  kernel-boot 38.031902, app-first-screen 38.032040, rep-shooting 38.235939,
  verdict "all gates reached" — 6th live E9850 gate-track verification.

## 4. Census: 18634 accepted, the rate profile is phase-structured [O]

`notes/e9858/scripts/analyze_e9858.py` (metric = accepted draws, tap records):

- **Accepted draws: 18634 = +8499 (+83.9 %) over the E9856 peak 10135 — NEW
  CENSUS PEAK**, at 2.42x the baseline key span. Guest draw_count 21615;
  acceptance 86.2 %; yield/pair 63.0.
- Buffers ~50/50: A `0x38fb4100` 9463 (50.8 %) / B `0x37216100` 9171 (49.2 %);
  the E9855 twin fix holds (window 1 latched buffer A once, glyph refused
  once). All 18634 draws in-window (guest_ms 41701..246596 ≤ 250000).
- Distinct frame sha256: 3397.

**The rate profile is the finding.** 10 s bins (accepted/s):

| guest s | 40 | 50 | 60 | 70 | 80 | 90 | 100 | 110 | 120 | 130 | 140 | 150 | 160 | ... | 240 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| rate/s | 62 | 143 | 159 | 174 | 119 | 76 | 104 | 121 | 162 | 187 | 153 | 63 | 39 | ... | 33 |

- **HIGH phase 40..150 s:** 14588 draws at 134.7/s; bins 62..187 (peak
  186.7/s at 130..140 s); 3126 distinct shas; nonzero_pixels median 44840
  (varied content — fresh UI). The 40..127 s region reproduces the E9856
  baseline profile (the binary lineage is inert at the baseline window, §2).
- **FLOOR phase 150..247 s:** 4046 draws at 41.9/s; **sustained 97 s, no
  recovery** (unlike E9857's transient mid-window dip); first half 134.6/s vs
  second half 47.3/s (ratio 0.35); overall 90.9/s.

## 5. Floor characterization [O] + interpretation [I]

`notes/e9858/scripts/floor_probe.py` samples the two phases:

- HIGH: 3126 distinct shas (top reused 376x), nonzero_pixels min 0 / median
  44840 / max 307200 — varied, fresh content.
- FLOOR: **only 332 distinct shas over 4046 draws (top reused 137x)**;
  nonzero_pixels median = max = **307200 = the full 640×480 buffer**; uniform
  160 / clear 160 / all-zero 137; 28/138 key slots empty.

**Interpretation [I]:** the floor is **UI-content exhaustion** — the fixed key
cycle drives the guest app into a state where presses land against a small
near-fixed vocabulary of full-screen frames at ~39/s. It is guest-APP content
behavior (menu-space exhaustion), NOT a hardware-model gap and NOT a missing
INVENTORY row: the hardware path (key ADC, display, tap) stays healthy at 86 %
acceptance through the floor. §2d missing-model check: no hardware model would
change the floor (it is the guest's UI state machine), so this is a clean
content boundary of the lever, not a buildable gap.

## 6. Verdict

- Pre-run threshold: 18634 ∈ [15k, 20k) = **partial decay band**. The pre-run
  rule said "one more extension round, then stop"; the floor probe REFINES
  that rule with mechanism (recorded transparently, not a silent goalpost
  move): the high phase (~110–150 s of fresh content) is the entire window
  value and E9858 already captured it (+83.9 % over the previous peak at 2.42x
  the key span). An extension round would add only floor-phase repetitions
  (~39/s × extra seconds, near-fixed content, top frame reused 137x) —
  number-padding without new information — so the round does NOT schedule it.
  The owner may still direct it (the metric would move; the research question
  is already answered).
- **The density/duration lever is EXHAUSTED with receipts**: the spacing
  ladder (E9846 1177 → E9847 2203 → E9851 2961 → E9852 3788 → E9855 5694 →
  E9856 10135 → E9857 9320) + the duration ladder (E9858 18634) + the phase
  characterization. The census peak STANDS at **18634**.

## 7. Next lever (E9859 options, named not scheduled)

1. **Owner-directed floor extension** (number-padding): window to ~400k epoch
   (510 pairs = 1020 events ≤ 1024), ~50 min wall; expected ~+9k floor
   repetitions → ~28k. Only if the owner wants the metric number.
2. **Next real frontier (hardware-model gaps)**: display-path modelling —
   scanout pages A36/VPH/VFXMIX unmapped, coupled to M6; or the CP-JPEG codec
   device model (playback hard-blocked, no AP JPEG decoder). Both need §2d
   treatment first (INVENTORY missing rows).
3. Reproducibility re-run of the 700 ms schedule on the cap-raised binary
   (error bars + ≤256-event inertness check) — still open from E9857 [U].

## 8. Reproduce

- Prediction: `~/venvs/bionz-x/bin/python /mnt/c/Users/rahns/Dev/bionz-x-research/notes/e9858/scripts/predict_rate.py`
- Schedule: `./venv/Scripts/python.exe notes/e9858/scripts/gen_schedule.py`
- Env: `wsl -e bash -lc 'bash /mnt/c/Users/rahns/Dev/bionz-x-research/notes/e9858/scripts/make_env.sh'`
- Launch: `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9858-long.env m2-keys700-long-250k 3000 --stop-at-epoch 250000`
- Census: `~/venvs/bionz-x/bin/python /mnt/c/Users/rahns/Dev/bionz-x-research/notes/e9858/scripts/analyze_e9858.py`
- Floor: `~/venvs/bionz-x/bin/python /mnt/c/Users/rahns/Dev/bionz-x-research/notes/e9858/scripts/floor_probe.py`