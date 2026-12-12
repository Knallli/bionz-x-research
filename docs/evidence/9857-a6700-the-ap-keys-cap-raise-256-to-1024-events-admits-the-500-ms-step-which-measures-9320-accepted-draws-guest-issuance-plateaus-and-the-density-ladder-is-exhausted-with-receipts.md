# E9857 - The ap-keys cap raise 256 to 1024 events admits the 500 ms step, which measures 9320 accepted draws: guest issuance plateaus and the density ladder is exhausted with receipts

**Date:** 2026-12-12
**Predecessors:** E9856 (the 256-event cap discovery + the 700 ms peak, 10135 accepted), E9855 (the scanout-tap twin fix; retracted E9854's static verdict), E9846/E9847 (the densification ladder + gate track), E9844/E9841/E9842 (the vcom/SIO boundaries).
**Run:** `e9857-m2-keys500-130k` (WSL, receipts under `/home/simon/a6700-runs/`), binary `e9857-keycap-7a58bcbc`, pair rung `e9581-e38000`, scanout `/home/simon/a6700-runs/e9857-scanout-500`.
**Machine code:** emulators checkout, `sony-a6700.c` cap raise (committed with this round, emulators first).

## 1. Why this round: the cap is the ladder's binding constraint

E9856's first launch targeted a 500 ms schedule (175 pairs = 350 events) and QEMU
refused it at startup: `ap-keys: ...ap-keys-e9856.txt line 267: too many events or
time decreasing` (failed run `e9856-m2-keys500-130k`, receipt preserved). The cap
is `#define A6700_AP_KEYS_MAX 256` (`sony-a6700.c:17825`), the size of the
heap-allocated `A6700ApKeys.ev[]`, enforced by the parser at `:17946` = at most
128 press/release pairs per run. E9856 adapted to 700 ms (250 events) and landed
10135 accepted draws with a RISING per-pair yield (81.1 at 125 pairs, up from 64.7
at 88) - so the density ladder was bounded by this cap, not by the camera app's UI
activity. The owner authorization of 2026-12-12 covers the implementation
(decision (d), the draw lever); the fabrication limits are untouched (this is a
schedule-buffer size, no protocol content).

## 2. The change and why it is layout-neutral [O]

`A6700_AP_KEYS_MAX` raised 256 -> 1024 (= 512 pairs) with a reasoning comment at
the cap site. Two independent neutrality arguments, both verified:

1. **Snapshot neutrality:** `A6700ApKeys` is allocated with `g_new0` in
   `a6700_ap_keys_load` (`sony-a6700.c`) and is NOT a vmstate/snapshot struct, so
   the runtime size change (~80 B/event x 768 more events, ~60 KB heap) is
   invisible to every pinned rung.
2. **Layout-identity neutrality:** `build_info.py` hashes "every struct/union
   definition in the machine sources (comments and whitespace normalised)". The
   struct-DEFINITION TEXT still reads `ev[A6700_AP_KEYS_MAX]` - the macro SYMBOL
   is unchanged, only its value - so the `A6700ApKeys`/`A6700ApKeyEv` hashes are
   unchanged. The `#define` line is not a struct definition and is not hashed.
   Contrast DEV_FRICTION F-241 (E9855): a struct-FIELD change DID drift the
   identity.

Build receipts (`/home/simon/qemu-a6700-build/build-e9857-keycap.log`):
`BUILD_EXIT=0`; frozen bin `bins/e9857-keycap-7a58bcbc/qemu-system-aarch64` (+
tree.json, machine-identity.json); all 6 plugins built. **`grep -c A6700ApKeys`
= 0** (no struct drift). The LAYOUT DRIFT warning lines are all PRE-EXISTING
option/blob deltas of old pre-E9846 rungs (`gpe-draw-spc` default-on since E9846,
`cp-vph-line-frame`, `standin-wake-cmd-body-off`) plus the 12 rungs saved before
layout descriptors existed; none mentions A6700ApKeys. The record-bin identities
match the E9855 binary's machine-identity.json (`e9590: c02f02d3f24c5737`,
`e9768k-e33001: 00c699b1c5b36d0b`).

Cap value choice: 1024, not 512. 1024 covers the whole single-variable ladder
down to the 300 ms hold floor (~582 events over 40000..127000) AND the next
lever's window extension (the E9858 duration probe needs 592 events > 512); heap
cost trivial.

## 3. Run receipts [O]

Design (single-variable vs E9856): only the press spacing changes (700 -> 500 ms;
pairs 125 -> 175; events 250 -> 350 <= 1024). Same window (first press 40000,
last press 127000), key cycle (enter/left/down/up/right/custom), 300 ms hold,
rung `e9581-e38000`, 64-frame tap, window basis 130000. Schedule
`ap-keys-e9857.txt` (gen asserts events <= 1024); env
`/home/simon/a6700-runs/e9857-keycap.env` (targeted sed from e9856-density.env,
old binary id replaced, zero stale refs verified). Launch = corrected E9852
recipe (F-239/F-240): name without the RUNPFX prefix + `--stop-at-epoch 130000`.

- `LAUNCH_EXIT=0`; `run_verdict.exit_code` 0; wall **862.4 s**; `failures: []`;
  **`layout_rebind: None`** (start_reason "latest matching pair rung
  'e9581-e38000'") - the neutrality proof of argument 1+2 at run load.
- All 10 checks ok: peer-stop 857.2/857.7 s, link reopened, bridge handshake +
  routes, 314133 AP->CP WRITE frames, no link errors, no DMA fails.
- **350/350 key events fired** (`zcat ap/model.log.gz | grep -ac "a6700-keys: #"`
  = 350); last #350 at guest 127.300 s == scheduled 127.300 s; scheduled==guest
  at every event. The full window completed; the cap raise works end to end.
- Post-exit trap (DEV_FRICTION F-243): `run.out` is rotated to `run.out.gz`
  after exit; the post-run grep on `run.out` returned empty until the rotation
  was noticed.

## 4. Census: 9320 accepted, issuance plateaus [O] + variance [I]

Metric = ACCEPTED draws (tap records), not the guest `draw_count` (E9850/E9853/
E9855 precedent). Analyzer: `notes/e9857/scripts/analyze_e9857.py`.

| | E9855 (88p @1000 ms) | E9856 (125p @700 ms) | E9857 (175p @500 ms) |
|---|---|---|---|
| accepted | 5694 | **10135** | 9320 |
| guest draw_count | 7225 | 11887 | 11594 |
| acceptance | 78.8 % | 85.3 % | 80.4 % |
| accepted/pair | 64.7 | 81.1 | 53.3 |
| issuance/pair | 82.1 | 95.1 | 66.3 |
| distinct frames | - | 1825 | 1201 |

- E9857 vs E9856: accepted **-815 (-8.0 %)**; draw_count **-293 (-2.5 %)**;
  acceptance 85.3 % -> 80.4 %; yield/pair 81.1 -> 53.3.
- Buffers ~50/50: B `0x37216100` 4685 (50.3 %) / A `0x38fb4100` 4635 (49.7 %);
  the E9855 twin fix holds (window 1 latched buffer A, glyph refused once
  "slot 1 reserved"). All 9320 draws in-window (guest_ms 41727..127080).
- **Issuance trajectory:** 7225 -> 11887 (+64.5 %, 1000 -> 700 ms) -> 11594
  (-2.5 %, 700 -> 500 ms). Issuance rises with density up to ~125 pairs, then
  PLATEAUS. Distinct frames fall 1825 -> 1201: the UI content consolidates
  (repeated screens) at the denser spacing.
- **Variance [I]:** the same-schedule band is large - E9853 vs E9855 differed
  32 % on guest issuance (9547 vs 7225 draw_count) on the IDENTICAL 1000 ms
  schedule. E9857's -2.5 % issuance delta and -8.0 % accepted delta sit inside
  or near that band, so the honest reading is a **plateau** (statistically
  indistinguishable from flat), not a measured decline. The +64.5 % E9855 ->
  E9856 step is far outside the band and tracks the +42 % pair increase; it was
  real.

## 5. Verdict

- **The density ladder is exhausted with direct receipts bracketing the plateau.**
  700 ms (E9856, 10135) is the census peak; 500 ms (E9857, 9320) confirms no
  further gain. Above ~700 ms spacing the binding constraint is the guest app's
  issuance rate (UI consolidation), NOT the schedule cap and NOT the display
  path's presentation rate.
- E9854's static "exhausted" verdict was retracted by E9855 (the tap defect made
  its census unreadable); its conclusion is now receipt-backed by a different
  route - two measured densities bracket the plateau. The retraction stood
  correct at the time; this record supersedes nothing, it completes the arc.
- The cap raise is confirmed as ENABLING infrastructure (350 events parsed and
  fired, layout-neutral end to end, twin fix holds) and as headroom for the next
  lever; it is not itself a metric lever at <= 256-event schedules.
- The census peak STANDS at E9856's **10135 accepted draws**.

## 6. Owner decision (vcom peer) + the next lever

**Decision (user-delegated, 2026-12-12 message; F31-H28 owner gate):** the vcom
peer boundary is **ACCEPTED** - no default-off model with assumed behaviour, no
fourth stand-in round. Reasons, all previously recorded: the receiver `0x730BBA`
is dead in this generation (no constructor, isolated vtable slot -
E9811/E9812/E9844/C9450), so a modeled producer has no consumer; the peer is
external (sub-micro) and absent from every shipped image (E9808/E9810) - no
firmware-derived contract exists (playbook section 2d(e)); three stand-in rounds
already ran on this loop (E9813-E9820) and the section 2d re-check named the real
cause (H31, SIO completion timeout, external, hard boundary E9842) - the section
2c worked-case counterexample forbids a fourth; fabrication on B6 stays rejected
(E9791 + the goal's fabrication limit); and per E9837/E9839 the chain is not a
draw-path blocker. Recorded in the F31-H28 owner_note and NEXT_SESSION.

**Next lever (E9858 sketch): the duration probe.** The plateau's shape decides
the next move - is issuance RATE-limited (per time) or CONTENT-limited (per key
cycle)? Extend the window at the PEAK density (700 ms): stop-epoch 250000, keys
40000..247000 -> 296 pairs = 592 events <= 1024 (the raised cap admits it; 512
would not). If the saturation rate persists, accepted draws scale toward ~2x the
peak; if the UI winds down, the lever is fully exhausted and the next frontier is
display-path modelling (scanout pages A36/VPH/VFXMIX, M6-coupled) or the CP-JPEG
codec device model (playback). Wall estimate ~28 min (bounded). Secondary probe
(named, not scheduled): a reproducibility re-run of the 700 ms schedule on the
cap-raised binary - error bars on the plateau plus the <= 256-event inertness
check of the cap raise.

One-line next run (after deriving the E9858 schedule + env per the sketch):
`bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9858-long.env m2-keys700-long-250k 3000 --stop-at-epoch 250000`