# E9861 - The clean 400k-epoch re-run completes under the raised 256 MiB log cap and measures 51440 accepted draws (+176.1 % over the E9858 peak, +52.4 % over E9860's partial) with no floor exhaustion inside the 40-396 s window; the duration lever is not exhausted

**Date:** 2026-12-12

## Round identity and question

E9861 is the **clean re-run of the exact E9860 window** after the one tooling change
the E9860 round named as the next decision: the host log cap `LOG_CAP_BYTES` is raised
64 -> 256 MiB (env override `A6700_LOG_CAP_BYTES`, bytes) in
`tools/research/a6700_run.py` and `tools/research/a6700_runctl_run.py`. No machine
code changes: the binary `e9857-keycap-7a58bcbc` is reused, emulators stay at
`c0322c4`. The CP stderr is bounded normal model trace (cp-dmac/cp-link, ~251 KB/s
guest, E9860), so lowering verbosity would need an invasive machine-code change and
destroy the trace evidence; raising the host-protection cap is the minimal lever.

SINGLE-VARIABLE vs E9860: only the HOST cap differs. The schedule
(`ap-keys-e9860.txt`, 510 pairs / 1020 events, keys 40000..396300 guest ms),
binary, rung `e9581-e38000`, tap 64, 700 ms spacing / key cycle / 300 ms hold and
`--stop-at-epoch 400000` are identical. Two purposes: (a) confirm the cap fix lets a
long run complete, (b) probe the E9860 finding that the E9858 floor is run-specific
(does the high regime sustain toward 400 s?).

The metric is the **accepted-draw census** (tap records in `draws.jsonl`), NOT the
guest-side `draw_count`.

## Pre-run prediction (recorded before launch, falsifiable)

Recorded in `notes/e9861/notes.md` before launch. Primary claim [falsifiable]: the
run completes without a log-cap guard abort (stderr ~100 MiB at 400 s guest, under
256 MiB). Point prediction ~45000 accepted, band 30000..55000 (E9860's 148.7/s over
360 s would give ~53600; a late floor lowers it). Thresholds on the total: guard
abort again = cap fix failed; >=45000 = high sustained for most of the window;
33760..45000 = high with a floor inside the window; <33760 = floored earlier than
E9860's cutoff. Clean completion with stderr < 256 MiB confirms the cap fix
regardless of the total.

## Inputs and tool identities

| item | identity |
|---|---|
| QEMU binary | `~/qemu-a6700-build/bins/e9857-keycap-7a58bcbc/qemu-system-aarch64`, sha256 `7a58bcbca19e72004d680d455453723441def20716e243a3cec0f8af9389c444` |
| emulators checkout | `c0322c4` (unchanged) |
| key schedule | `artifacts/a6700-boot/keys/ap-keys-e9860.txt`, sha256 `e0509b98b72be28490a56be703eca13da82edd0e1a4a34fa0c71a5dacc1b2eef` (510 pairs, 1020 events) |
| env | `~/a6700-runs/e9861-clean.env`, sha256 `ce36ef99ec6479de47fac58130fa3c30d4823f07847e6f1ea6507baaafd4d337` (derived from `e9860-floor.env` by `notes/e9861/scripts/make_env.sh`) |
| gate track | `~/a6700-runs/e9861-m2-keys700-floor-400k.cp_gates.txt`, sha256 `4a43fa7c6c7007daf5e363a6416884f7d29e5dbf874b73eda5dc8aa887e72d41` (copy of the e9855 track) |
| run receipt | `~/a6700-runs/e9861-m2-keys700-floor-400k/harness.json`, sha256 `95095088948e50348877c52e8075c44b38a79130cef7d4dd1c316a16e4c82727` |
| CP stderr (gzipped by log_store after exit) | `cp/stderr.log.gz`; original 104644967 bytes, original sha256 `312e2f1c61e1378b10753fcccb341a6dedf78b68d9ea97108e1c831136653fe9`, gz sha256 `1e38b012a40caac68959baa5e71c6960853d7f8f72b04ad7ea919795235419ed` |
| draw census | `~/a6700-runs/e9861-scanout-floor/draws.jsonl`, sha256 `3cc0d62eab2ab2d937f210a2cd4f9187d810aa4fe1406c2d3713c9d3065ce2c6` |
| analyzer | `notes/e9861/scripts/analyze_e9861.py`, sha256 `919f31a3c92f211d7f7853327dd7fa696504d36575f652033901eab145e346d4` |

Run `~/a6700-runs/e9861-m2-keys700-floor-400k/`; scanout dir
`~/a6700-runs/e9861-scanout-floor/` (pre-created, F-244; the run dir did not
pre-exist, F-235).

## Exact command and policy

    bash tools/research/a6700_cosim.sh --env-file ~/a6700-runs/e9861-clean.env \
        m2-keys700-floor-400k 3000 --stop-at-epoch 400000

(WSL, prism-research tree; the F-239/F-240 launch form: run name without the RUNPFX
prefix plus `--stop-at-epoch`.) Launch at 2026-12-12 13:26:46 CET, runspec
`--budget 3000` guest-s, `--max-wall 7200`. One launch, no relaunch, no gdb, no
probe options (observer-free). Analysis: `python3 notes/e9861/scripts/analyze_e9861.py`
over the finished receipts.

## Observation [O]

**Run end state: complete, clean.** `run_verdict`: name `reached`, exit_code 0,
ended_by `stop-epoch`, event epoch 400000 (guest_ns 400000000000), reason
`--stop-at-epoch 400000`, both runners `peer-stop`; wall 3451.9 s; `failures []`;
`layout_rebind None`; harness `0 of 10 checks failed`. **No guard fired.**

**Cap fix [O]:** the CP `stderr.log` finished at **104644967 bytes (99.8 MiB)**,
below the new 256 MiB cap and above the old 64 MiB cap (67108864). The run
passed the point where E9860 was aborted (stderr 67114732 bytes at ~267 s guest)
and continued to 400 s guest. The primary pre-registered claim holds.

**Census (guest window 41.7..396.3 s):** **51440 accepted** draws, guest
`draw_count` 55761, acceptance 92.3 %, overall 145.0/s, 7012 distinct sha256,
buffer A 25853 (50.3 %) / B 25587 (49.7 %).

| metric | E9858 | E9860 (guard-aborted) | E9861 (complete) |
|---|---|---|---|
| accepted draws | 18634 | 33760 | **51440** |
| window | 41.7..246.6 s | 41.7..266.9 s | 41.7..396.3 s |
| overall rate | ~91/s | 149.9/s | 145.0/s |
| distinct sha256 | n/a here | 3590 | 7012 |
| acceptance | n/a here | 95.6 % | 92.3 % |

Delta vs E9860: +52.4 %; vs E9858: +176.1 %. Prediction ~45000 (band
30000..55000): actual 51440, inside the band and above the >=45000 threshold.

**10 s bins from 40 s (accepted draws per bin):**

    40-160 s : 634 1195 1571 1711 1449 1463 1769 975 834 1018 1645 1890
    160-280 s: 1787 1476 2011 1579 1479 922 764 1336 1482 1726 1926 1772
    280-400 s: 1581 1597 1597 1972 1816 1792 1763 1579 1013 739 904 673

**Phase structure:** before 150 s: 14264 draws over 41.7..150.0 s (131.7/s, 3047
distinct); after 150 s: 37176 draws over 150.0..396.3 s (150.9/s, 5143 distinct).
No E9858-style floor (a sustained ~39-42/s with ~332 distinct full-screen frames)
appears. Two dips are visible: bins 220-240 s (922, 764; recovered within 30 s) and
the final bins from 360 s (1013, 739, 904, 673 per 10 s, i.e. ~67-100/s, the
lowest sustained stretch of the run but still above the E9858 floor rate). The last
bin ends with the final key press at 396.3 s. 50 s sub-windows from 150 s:
174.9, 119.7, 172.0, 178.8, 98.2 draws/s (early average 147.3/s, late average
149.7/s, ratio 1.02).

**Overlap with E9860:** E9861 has 31985 accepted draws before 267 s (E9860: 33760,
-5.3 %, inside the +/-15 % host-timing band E9859 measured) and **19455 draws
beyond 267 s** (267.6..396.3 s, 151.1/s). Since the first 296 pairs share E9858's
and E9860's timestamps and key cycle, the first 246.5 s are identical key input
across the three runs.

## Interpretation [I]

- The 64 MiB cap was the only reason E9860 ended early: with it raised, the same
  window completes with exit 0. The duration lever is NOT exhausted at 400 s guest
  for this schedule; the E9858 reading "levers exhausted at 18634" is superseded.
- Two long runs (E9860, E9861) with the same input sustained ~145-150/s over
  windows where E9858 floored at ~42/s, so the floor onset is run-specific
  (confirms E9860's finding) rather than a deterministic property at 150 s.
  The mechanism (host-timing jitter shifting the guest UI trajectory) is inferred
  from E9859, not isolated here.
- The census scales roughly linearly with the window (about 145/s) while the
  distinct-frame count grows (7012 vs 3590), so the long window reaches more UI
  content, not only repeats.
- The late decline from 360 s may be the onset of content exhaustion or a normal
  dip like 220-240 s; one sample cannot distinguish them [U].

## Assumptions and unknowns

- [A] The `tools.research.a6700_run` and runctl cap are the only host guards on
  the CP `stderr.log`; no other host cap fired.
- [U] Whether a longer window (>400 s guest, would need a new schedule beyond the
  1024-event cap or a longer pair spacing) continues or collapses after 360 s.
- [U] Run-to-run spread of the total at this length: one sample; E9859 measured
  +/-15 % at 130 k epochs.
- Census numbers come from the analyzer over `draws.jsonl` (tap records), not
  the guest draw counter.

## Failures and deviations

None in the run. The prior working session was interrupted while the run was in
flight; the run itself was not touched (no relaunch, no QEMU started by this
close-out). Pre-launch: nothing failed (E9859's missing-scanout-dir launch failure
was avoided: the scanout dir was pre-created).

## Repeatability

Rerun with the command above after `bash notes/e9861/scripts/make_env.sh`
(env, gates, scanout dir). The accepted total is not reproducible to better than
~+/-15 % (E9859); the cap fix is deterministic. `A6700_LOG_CAP_BYTES` overrides
the cap per run (default 268435456).

## Tooling change delivered

`LOG_CAP_BYTES` default 64 -> 256 MiB in `tools/research/a6700_run.py` and
`tools/research/a6700_runctl_run.py`, env override `A6700_LOG_CAP_BYTES`; module
docstring and `docs/A6700_SESSION_SETUP.md` (`log-cap` row) updated; friction
entry F-245 implemented and removed from `docs/a6700-cp/DEV_FRICTION.md`.
`tests.test_a6700_run` and `tools.research.a6700_tests` pass.

## Verdict and next boundary

Pre-registered primary claim confirmed (clean completion, stderr 99.8 MiB < 256 MiB);
total 51440 is at or above the >=45000 threshold: **HIGH sustained past 267 s, new
clean census peak** (E9858 18634 -> E9860 partial 33760 -> E9861 51440). No
frontier row is closed (F31-H25/H28/H31/H7 stay the recorded technical
boundaries); this round moves the draw-count metric only. Next boundary: a window
beyond 400 s guest (needs a longer schedule within the 1024-event cap, e.g. wider
spacing, or a cap raise) to see whether the decline from 360 s is exhaustion; and
whether any further census growth is worth the ~1 h wall cost is an owner call.
Emulators unchanged (`c0322c4`); no annotation-ledger entries (no new firmware
entities named).

— E9861 close-out (2026-12-12), research repo on main (claim C9467). Notes:
`notes/e9861/` (untracked).
