# E9864 — The AP doorbell line model `cp-link-bell-line` (F31-H7 implementation): one channel-0 BELL after the boot handshake is one P17.4 edge, 1:1 with the CP's sends in the window; the draw census falls to 7940 accepted, not attributed; H7 stays open

**Date:** 2026-12-12 · **Round:** E9864 · **Type:** machine model + one co-sim run (130k epochs) · **Repo:** research + emulators commit `9af59ce`

## Question

F31-H7 asks for the AP-side doorbell line: how does a CP doorbell (CP GPIO P18.3 / link BELL) become the AP interrupt on P17.4 (GIC INTID 92)? The earlier path was the cp-stub's stand-in (hold, latch, drop timer and an AP-memory read). Can it be replaced by a stateless line model derived from E9580 / E9647, and what does that do to the co-sim draw census?

## Design decision

The owner delegated the choice. The frontier row stays open because the physical stage between the CP's P18.3 and the AP GIC input is [U].

- [O] Option `cp-link-bell-line`, **default on**, `=off` restores the stub path (emulators `9af59ce`, `sony-a6700.c`, `a6700_options.json`). After the stub's boot handshake (`stub->handshake_pulsed`), one channel-0 link BELL (`p[0] == 0`) is one stateless 0-1-0 edge on P17.4 in the same instant (`qemu_set_irq(p17_4, 0/1/0)`, `bell_high` left false): the E9580 channel-1 rule applied to channel 0. No hold, latch, drop timer or AP-memory read.
- [O] Unchanged: the pre-handshake path, the cp-peer path, and the existing `cp-link requires cp-stub=on` check (the handshake stays a stand-in). The new option has its own start check: `cp-link-bell-line requires cp-link-bell=on (and cp-link)` (in the code; the round brief named `cp-stub` here, the code names `cp-link-bell` and `cp-link`; the code wins).
- [O] File-scope state only (`a6700_cp_bell_line`, `a6700_cp_bell_line_edges`); no saved struct changed; `a6700-layout-src check-source` neutral. The edge counter is not migrated and restarts at 0 in each process. Counter line printed at exit: `a6700-cp-counters: bell_line_edges N`.
- [I] The 1:1 edge per BELL is inferred from E9647 (every P17.4 edge in run e9646-l2 is one CP level change), not an observed contract. [U] the physical stage between CP P18.3 and the AP GIC input.
- No control with `=off` was made in this round.

## Run identity

- Run `~/a6700-runs/e9864-m2-bell-line-vph-ext-130k`; env `~/a6700-runs/e9864-bell-line.env`, derived from `e9859-repro.env` by substituting only the binary id, run token, scanout dir and `RUNPFX` (`notes/e9864/scripts/make_env.sh`); gates copied from `e9855-m2-keys-130k.cp_gates.txt`.
- Binary `~/qemu-a6700-build/bins/e9863-e9864-vph-ext-bell-line-75191520/qemu-system-aarch64` (sha256 prefix `75191520`; full `75191520731a6eeb503729af969df14934d5e12d1bf2d328cd4d281aeda8aff8` as stated in the round brief). The binary carries both emulators commits: `cp-vph-ext-window` (E9863, default on) and `cp-link-bell-line` (E9864, default on).
- Command: `bash tools/research/a6700_cosim.sh --env-file ~/a6700-runs/e9864-bell-line.env m2-bell-line-vph-ext-130k 3000 --stop-at-epoch 130000`; rung `e9581-e38000` (pair snapshot, `layout_rebind` null, loaded via the existing `A6700_REBIND_QEMU`), schedule `ap-keys-e9856.txt` (250 events), scanout dir `~/a6700-runs/e9864-scanout-bell`.

## Observations

- [O] `~/a6700-runs/e9864-m2-bell-line-vph-ext-130k/harness.json` (read here, read-only): `verdict "pass"`, `wall_seconds 826.9`, `failures []`, `checks.failed []`, `ap_exit "exit 0"`, `cp_exit "exit 0"`, `bridge.closed_by {"stop-epoch": 130000}`, `timebase.epochs 130000` (AP/CP skew 0 at every epoch boundary, final `ap_vclock_ns` 130000000000), peer mode `protocol`, `start "pair:e9581-e38000"`.
- [O] `bridge.counters.bells`: ap->cp 15628, cp->ap 15628 (matches the brief's `bell_in 15628 = bell_out 15628`); frames_in ap 345791 / cp 46883; writes ap->cp 314535; peer_pulls 5265 each way; `ignored 0`.
- [O] (from the round notes; counters in the run's runner logs, not re-extracted here) `bell_line_edges 9649`, equal to the CP's channel-0 BELL sends in the window (epochs 459..10107); stub counters pulses 0 / raises 183 / latched 127 / reraised 16 / latch_clear 15 (E9859: pulses 4135, raises 6229); dropped 0.
- [O] (from the round notes) 250/250 key events delivered; 37 "open screen" lines (E9859: 34); same final screen as E9859.
- [O] Draw census (notes analyzer, `analyze_e9859.py`): **7940 accepted** (guest draw_count 8734, acceptance 90.9 %, 955 distinct hashes).
- [O] Comparison: -21.7 % versus E9856 (10135), about -32 % versus E9859 (11676). E9859 set the same-schedule host-timing band at about +/-15 %; this sample is outside it.

## Attribution (not made)

- [U] Two model changes ride in one binary (`cp-vph-ext-window` and `cp-link-bell-line`), and the AP doorbell timing differs from the stub path (pulses 0 versus 4135, raises 183 versus 6229, but one edge per BELL, so far more edges). One sample. The census drop is NOT attributed to either change, and may include host-timing jitter beyond the E9859 band.
- The discriminating runs, named and not scheduled: the same window with `cp-link-bell-line=off`, and one with `cp-vph-ext-window=off` (single-variable each, same env otherwise). E9863 predicts the storage window is inert for control flow, so the bell line is the first suspect, but that is [I].

## Assumptions

- [A] A BELL received before `handshake_pulsed` keeps the stub's stand-in path; the handshake itself is a stand-in, not hardware.
- [A] The line is level-low at rest and a same-instant 0-1-0 edge is enough for the GIC edge/level setting used by the AP GPIO P17.4 path (as in E9580 for channel 1).

## Failures and gaps

- No `=off` control; no attribution of the census change.
- The counters line values (9649, raises 183, etc.) were taken from the round notes; the harness bridge counters were re-read.
- The stderr UNMAPPED log is capped at 64 addresses (friction), so it cannot show unmapped touches in this run.

## Repeatability

Same `--env-file` and command above on the same binary; E9859 showed a same-schedule total is reproducible only to about +/-15 %, so a single repeat will not match 7940 exactly. The edge-count identity (edges = channel-0 BELL sends in the window) is structural and should reproduce exactly.

## Next boundary

Row F31-H7 stays open: the model fixes the AP-side shape (one edge per BELL) but the physical stage between CP P18.3 and the AP GIC input, and whether the stub's boot handshake is real, remain [U]. Next run, if the census matters: the `cp-link-bell-line=off` control on this binary, then `cp-vph-ext-window=off`. The census is a tooling metric; no frontier row depends on it.
