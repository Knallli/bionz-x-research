# E9859 - The 700 ms reproducibility re-run measures 11676 accepted draws (+15.2 % over E9856), exposing a host-timing error bar on the density census, while the remaining frontier is recorded as a clean technical boundary

**Date:** 2026-12-12

## Round identity and question

E9859 bundles two outcomes and no machine code (the binary
`e9857-keycap-7a58bcbc` is reused unchanged; emulators stay at `c0322c4`):

1. **Reproducibility re-run** of the E9856 700 ms density schedule on the
   cap-raised binary — the open `[U]` carried since E9856/E9857 ("is the co-sim's
   guest draw issuance reproducible for a fixed schedule?") — to put a second
   sample under the density-peak census and confirm the E9857 cap raise is inert
   at <=256 events.
2. **Clean-boundary record**: the §2d/§2c status of every remaining frontier row
   (display path A36, vcom H28, SIO H31, CP-JPEG playback C19), synthesized into
   the finding that the autonomous metric-moving work is exhausted.

The metric under test is the **accepted-draw census** (tap records in
`draws.jsonl`), NOT the guest-side `draw_count`.

## Pre-run prediction (recorded before launch, falsifiable)

The re-run re-creates E9856's exact conditions — schedule `ap-keys-e9856.txt`
(250 events, 40000..127100 guest ms, 700 ms spacing, the
enter/left/down/up/right/custom cycle, 300 ms hold), rung `e9581-e38000`, tap 64,
`--stop-at-epoch 130000` — on the cap-raised binary. SINGLE-VARIABLE vs E9856:
only the binary differs (`e9855-twinfix2-db05e23a` -> `e9857-keycap-7a58bcbc`;
the cap raise 256->1024 is structurally inert at 250 events because 250 <= 256
and the array is heap-only / layout-neutral). Prediction: the lockstep co-sim on
a fixed schedule should reproduce E9856's **10135 within +/-5 %**. Thresholds:
+/-5 % (9628..10641) REPRODUCIBLE; +/-5..20 % mild host-timing nondeterminism
(record the band, do not chase); > +/-20 % significant, investigate before the
boundary stands.

## Run identity and receipts

- Env `/home/simon/a6700-runs/e9859-repro.env` (derived from the proven
  `e9858-long.env` by targeted sed in `notes/e9859/scripts/make_repro_env.sh`;
  binary id preserved; 0 stale `e9858` refs; scanout dir pre-created).
- Run `/home/simon/a6700-runs/e9859-m2-keys700-repro-130k/`; scanout
  `/home/simon/a6700-runs/e9859-scanout-repro/`; gates copied from
  `e9855-m2-keys-130k.cp_gates.txt`.
- Launch (WSL, prism-research tree): `bash tools/research/a6700_cosim.sh
  --env-file /home/simon/a6700-runs/e9859-repro.env m2-keys700-repro-130k 3000
  --stop-at-epoch 130000` (bash_bg job-1797071868795).
- **First launch failed (LAUNCH_EXIT=40)**: `scanout-dir=... is not an existing
  directory; the machine never creates it` (QEMU exit status 1 at 0.1 s). The
  scanout dir is a host-side output dir QEMU never mkdirs; the established
  E9856-E9858 derivation scripts all `mkdir -p "$SCANOUT"` and this fresh script
  initially omitted it (one launch burned). Fixed; relaunch healthy.
- **Verdict: exit_code 0, ended_by stop-epoch, wall 891.4 s, failures [],
  layout_rebind None, all 10 content checks ok.** 250/250 key events fired at
  their scheduled guest times (last `#250 right release @127.100 s`; cycle index
  124 mod 6 = 4 = "right"). All three M0 gates reached (kernel-boot 38.031902,
  app-first-screen 38.032040, rep-shooting 38.235939) — the **7th live E9850
  gate-track verification** (E9852/E9853/E9855/E9856/E9857/E9858/E9859).

## Census and reproducibility verdict

**E9859: 11676 accepted** (draw_count 13339, acceptance 87.5 %, overall rate
136.6/s, guest window 41.7..127.2 s, 2812 distinct sha256; buffer B 51.0 % /
A 49.0 % — the E9855 twin fix holds).

**Delta vs E9856 (10135): +15.2 %** -> the pre-defined **MILD NONDETERMINISM
band (+/-5..20 %)**. The pre-run +/-5 % determinism expectation was NOT met: the
co-sim is not perfectly deterministic.

| metric | E9856 | E9859 | delta |
|---|---|---|---|
| accepted draws | 10135 | 11676 | +15.2 % |
| draw_count | 11887 | 13339 | +12.2 % |
| acceptance | 85.3 % | 87.5 % | +2.2 pt |
| distinct sha256 | 1825 | 2812 | +54 % |
| 1st/2nd-half ratio | 0.79 | 1.34 | — |

The two samples are **not a scalar rescale**: the temporal profiles differ
(E9856 10 s bins [608 1429 1566 1197 1953 1446 1293 412 231], hard window-tail
decay; E9859 [790 853 945 1696 1705 1826 1522 1149 1190], sustained) and the
content differs (2812 vs 1825 distinct frames). E9856's UI exhausted near the
window tail; E9859's did not.

**Interpretation [I]:** host-timing jitter in the AP<->CP link shifts the guest
UI-state trajectory at key-press time, so an identical schedule produces a
different draw sequence. The density-census TOTAL is reproducible to ~+/-15 %;
the temporal profile and content are NOT reproducible sample-to-sample. This is
an honest error bar on every density-curve point (each is a single sample). It
does NOT reopen the density/duration levers: E9859 (11676) is below the E9858
long-window peak (18634), the ordering of the curve points is unchanged, and
E9858's floor (sustained ~39/s over 97 s, 332 distinct frames) is a robust
long-window behavior, not a sampling artifact. Re-running for a luckier sample
would be number-padding (forbidden), not a lever.

**Cap-raise inertness [I]:** confirmed. 250 events <= the old 256 cap, so both
caps accept the whole schedule and the array is heap-only (E9857: layout-neutral,
`layout_rebind: None`). The +15.2 % delta is nondeterminism, not the binary: a
cap-raise effect would be a consistent offset, whereas the observed difference is
profile/content divergence (trajectory jitter).

## Clean-boundary record — §2d/§2c status of every remaining frontier row

The scanout draw metric is at the guest-UI content ceiling (E9858: 18634
accepted, floor ~39/s with 332 distinct frames = the fixed key cycle exhausts the
reachable menu space; density AND duration levers exhausted with receipts, E9857
+ E9858). The M0 gate list is complete (3/3). E9859 settles whether ANY remaining
autonomously-buildable, non-inert, metric-moving model exists:

- **Display path (INVENTORY A36 — VPH scanout / VFXMIX): INERT, model gated.**
  §2d contract DECODED (E9480/E9481: VPH scanout `0xF42A0000`, task queue
  `0x906605A9`, commands `0x20`/`0x22`, output slots panel=2/EVF=4/line=1,
  applied by `FUN_00BCC2C2` after the VPH sync interrupt; VFXMIX
  `0xF5540000 + n*0x10000`, INTIDs `0x76`-`0x78`) — but the INVENTORY gates the
  model: "scan-out ... stays downstream of the vcom-peer per-frame trigger
  (F31-H28): a scan-out model now is inert"; "model only after M6 co-sim stops
  UNMAPPED on `0xF42A`". No run has ever faulted on `0xF42A`. §2c item 1 (the
  missing vcom trigger) is covered by the E9813-E9821 stand-in rounds (cause
  identified: missing CP SIO completion -> H31). Building a VPH/VFXMIX model now
  yields a zero-activity model — forbidden as a way to advance execution.
  Collapses into the H28 boundary.
- **vcom peer (F31-H28): CLEAN BOUNDARY (accepted).** Dead receiver `0x730BBA`
  (E9844/C9450: no constructor; vtable `0xD324B0`). The per-frame display
  trigger's producer is an external sub-micro peer absent from every image
  (Ghidra: no peer firmware in any of the 147 programs). Fabrication forbidden.
  Three stand-in rounds refuted (E9813-E9821; §2c counterexample). Owner decision
  (delegated 2026-12-12, within the no-owner-gate authorization): boundary
  ACCEPTED (F31-H28 owner_note).
- **CP SIO peer (F31-H31, INVENTORY C13): CLEAN BOUNDARY (hard).** id-4 handler
  `0x731D52` sends synchronously to `0x740017`; every path returns `0xFF`, no
  retry (E9842/C9448). The completion peer is external (X2 Bonobo / X1 Darwin),
  absent from all images (E9841 §2d(e): not derivable; no grounded injection
  point). `cp-sio-window` built default-off, confirmed inert (E9848).
- **CP-JPEG playback (INVENTORY C19, C8591-C8593): model EXISTS, run
  metric-irrelevant.** The `cp-jpeg` model is already built (default-off,
  qtest-verified, contract decoded by E9470). The named next boundary (C8593) is
  a co-sim playback-decode run, but playback needs an SD card AND playback-mode
  navigation (unreachable from rep-shooting mode, no UI-state-graph contract),
  and playback pixels are CP-side YC on the VPH panel (inert) and outside the
  scanout tap's AP-OSD view (C8549). Not a metric lever.

**Synthesis:** every remaining frontier row is a TECHNICAL boundary — inert
(display path, no vcom trigger ever fires it), absent (vcom / SIO completion
peers external, fabrication forbidden), or metric-irrelevant (JPEG playback is
CP-side YC). §2d has been run on every remaining row; §2c item 1 (fenced probe)
for the vcom trigger is covered by E9813-E9821. No matching INVENTORY *missing*
row compels a buildable-now model (A36 gated/inert, C19 built, H28/H31
external-peer). **The autonomous metric-moving work is exhausted** — a clean
boundary per the playbook "When to stop and hand over", with a purely technical
blocker (no owner gate; the 2026-12-12 authorization is respected).

## Verdict and next options

The density peak STANDS at E9858's 18634 (E9859's 11676 is below it). The
density/duration levers remain exhausted. The census now carries a measured
~+/-15 % host-timing error bar (E9859). Next options (none is a clean metric
lever): (1) accept the ceiling (default); (2) cp-jpeg playback run (C8593 —
metric-irrelevant model validation, needs SD + playback navigation); (3)
key-sequence exploration (speculative, no UI-state-graph contract); (4)
floor extension on owner directive only (number-padding, E9858 verdict).

— E9859 close-out (2026-12-12), research repo on main (claim C9465; emulators
untouched at `c0322c4`). Notes: `notes/e9859/` (untracked).