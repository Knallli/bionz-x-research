# E9860 - The 400k-epoch duration extension is guard-aborted by the stderr.log 64 MiB host cap at ~267 s guest; it sustains a diverse high draw rate with no floor exhaustion inside the window, challenging the E9858 deterministic-floor reading, and the cap is a tooling ceiling on the duration lever

**Date:** 2026-12-12

## Round identity and question

E9860 is a config-only round (no machine code, no tool change; the binary
`e9857-keycap-7a58bcbc` is reused unchanged; emulators stay at `c0322c4`). It is
the "floor extension" round: a single-variable duration extension of the E9858
700 ms density schedule, from E9858's 250 k-epoch window to a 400 k-epoch window,
to test whether the co-sim draw census scales with the window and whether the
E9858 "floor" (the low-rate exhaustion regime after 150 s guest) is a stable
property or a run-specific one.

The metric under test is the **accepted-draw census** (tap records in
`draws.jsonl`), NOT the guest-side `draw_count`.

## Pre-run prediction (recorded before launch, falsifiable)

SINGLE-VARIABLE vs E9858: only the DURATION differs. Identical: 700 ms spacing
(E9856 peak density), key cycle enter/left/down/up/right/custom, 300 ms hold,
rung `e9581-e38000`, tap 64, binary `e9857-keycap-7a58bcbc`. E9860 schedule:
510 press/release pairs (1020 events, under the 1024 cap), window 40000..396300
guest ms, `--stop-at-epoch 400000`. E9858 was 296 pairs over 40000..246500. The
first 296 E9860 pairs share E9858's exact timestamps and key cycle, so the key
input is identical up to 246.5 s guest. Prediction: ~25000 accepted draws, band
21000..29000. Thresholds (pre-registered on total accepted): >=23000 floor
rate-stable (census scales with window); 19000..23000 partial decay beyond ~97 s;
<19000 collapse; <16000 SANITY FAIL (mis-wired extension). Recorded in
`notes/e9860/notes.md` before launch.

## Run identity and receipts

- Env `/home/simon/a6700-runs/e9860-floor.env` (derived from `e9858-long.env` by
  targeted sed in `notes/e9860/scripts/make_env.sh`; binary id preserved; 0 stale
  `e9858` refs; scanout dir pre-created per F-244).
- Run `/home/simon/a6700-runs/e9860-m2-keys700-floor-400k/`; scanout
  `/home/simon/a6700-runs/e9860-scanout-floor/`; gates copied from
  `e9855-m2-keys-130k.cp_gates.txt` -> `e9860-m2-keys700-floor-400k.cp_gates.txt`.
- Schedule `artifacts/a6700-boot/keys/ap-keys-e9860.txt` (510 pairs, 1020 events).
- Launch (WSL, prism-research tree): `bash tools/research/a6700_cosim.sh
  --env-file /home/simon/a6700-runs/e9860-floor.env m2-keys700-floor-400k 3000
  --stop-at-epoch 400000` (bash_bg job-1797074572946).
- Rebind confirmed from `runner.out`: `ap-keys=...ap-keys-e9860.txt`,
  `display-scanout=on`, `scanout-dir=...e9860-scanout-floor`, `gpe-draw=on`,
  binary `3387daa2135eb4ff..` -> `7a58bcbca19e7200..`, `-loadvm e9581-e38000`.

## Census and guard-abort verdict

**The run did NOT complete the 400 k window.** At guest epoch ~267164 (wall
2298.7 s) the CP runner's host guard fired: `stderr.log is 67114732 bytes (cap
67108864)`. The guard quit both QEMU instances via QMP (`QMP quit outcomes:
{'ap': 'closed', 'cp': 'closed'}`); the bridge then saw `Connection reset by
peer` (a consequence of the quit, not a cause), the AP runner exited 0
(peer-stop), the CP runner exited 40 (guard), harness verdict `guard (cp runner
host guard)`. `run_verdict.exit_code=40`, `checks.failed=['bridge-no-error']`,
wall 2310.3 s. The guard note records `no UNMAPPED stop` — the guest was healthy;
this is purely the log-size ceiling. All three M0 gates were reached earlier
(kernel-boot 38.031902, app-first-screen 38.032040, rep-shooting 38.235939).

Partial-window census (40-267 s): **accepted=33760**, draw_count=35297,
acceptance=95.6 %, overall 149.9/s, 3590 distinct sha256, buffer A 17142 (50.8 %)
/ B 16618 (49.2 %). The 10 s bins run ~1000-1950 per bin (~100-195/s) with NO
collapse; the last bin is truncated by the guard (the analyzer's 250-300 s
"56.3/s" is a truncation artifact: 2816 draws over the ~17 s actually run).

## Finding: the E9858 floor did not reproduce — onset is run-specific

At the SAME guest time (~245 s, inside the first 296 pairs whose timestamps and
key cycle are identical to E9858) E9860 had 30242 draws vs E9858's ~18634 total
(+62 %). E9858's FLOOR (150-247 s) was 41.9/s, 332 distinct hashes, full-screen
frames (median=max nonzero_pixels 307200) = UI-content exhaustion. E9860's
150-267 s region instead ran 146.8/s with 1093 distinct hashes and partial-screen
frames (median nonzero_pixels 44773) — still HIGH, not exhausted — and was cut
off at 267 s before any exhaustion. So the exhaustion/floor is NOT a fixed
property at 150 s; its onset is run-specific (nondeterministic under host
timing). This challenges the E9857/E9858 "density/duration lever exhausted at the
floor" reading. CAVEATS: single comparison; E9860 aborted at 267 s so any floor
beyond is unobserved; E9859 already showed a +/-15 % host-timing error bar at
130 k epochs and divergence can accumulate over a longer window. The analyzer's
"FLOOR" label (split at 150 s) is a misnomer for E9860 — there is no floor inside
the window.

## New constraint: the stderr.log 64 MiB cap is a tooling ceiling on the duration lever

The cap is `LOG_CAP_BYTES = 64 * 1024 * 1024`, a hardcoded module constant
(`tools/research/a6700_run.py:132`, `tools/research/a6700_runctl_run.py:38`),
consumed as a default-valued parameter (`log_cap: int = LOG_CAP_BYTES`) with NO
CLI flag or env override; the grep for `add_argument|environ|getenv` finds none.
It is a deliberate host-protection run-ender ("uart0.log / run.out above this end
the run (log-cap)"). The CP stderr that crossed it is normal model trace —
cp-dmac (kick/control/issue/copy/done/clear bank A/B) and cp-link
(WRITE/READ_REQ/BELL/part), ~725 899 lines, ~251 KB/s guest — not error spam. At
that rate the 64 MiB cap ends any run at ~267 s guest. E9858 (247 s guest) fit
under it; E9860 (400 s intended) hit it at 267 s. So the duration lever is capped
at ~267 s guest by a HOST logging guard, not by a firmware contract. Resolving it
(raise LOG_CAP_BYTES, or reduce CP trace verbosity for long runs) is the next
decision — a tooling change, not a firmware boundary.

## Verdict and next options

Pre-registered prediction ~25000 (band 21000-29000); actual 33760 overshot the
band (+81.2 % vs E9858) because E9860 sustained HIGH with no floor inside the
window — the prediction assumed E9858-like floor scaling. The >=23000
"rate-stable" threshold is met, but the honest reading is "no floor reached
within the window", not "floor scales with window".

Next options (decision for the following round):

1. **Resolve the stderr ceiling** to enable a clean long-duration run: raise
   `LOG_CAP_BYTES` (a bounded host-side increase; 400 s guest needs ~100 MiB) or
   reduce CP trace verbosity (disable/gate the cp-dmac/cp-link stderr traces for
   long runs). Then re-run the 400 k window to observe whether E9860 eventually
   exhausts and to get a full-window census.
2. **Accept ~267 s as the practical duration ceiling** and treat the floor as
   run-specific; the density/duration lever is then bounded by tooling, and the
   frontier moves to the remaining open rows (H25/H28/H31/H7).
3. **Reproducibility check**: re-run the E9858 250 k window on the current binary
   to see whether ITS floor reproduces or whether E9858's 150 s exhaustion was
   itself the run-specific outlier.

No frontier row is closed by this round; E9860 records a guard-aborted partial
run, a challenge to the E9858 floor reading, and a newly discovered tooling
ceiling. Emulators unchanged (`c0322c4`); no annotation-ledger entries (no new
firmware entities named).