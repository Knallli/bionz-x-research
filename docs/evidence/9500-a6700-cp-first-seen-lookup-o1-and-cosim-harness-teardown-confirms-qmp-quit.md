# E9500 - ILCE-6700 co-sim speed and teardown: O(1) CP unmapped first-seen lookup (identical output) and a co-sim harness that confirms QMP quit and always ends

Date: 2026-12-02. Scope: the two follow-ups of E9492. (1) `cp_first_seen` in `sony-a6700-cp.c` scanned its full 64-entry list on every unmapped CP access (13.4 % of the CP vCPU thread). (2) The lockstep harness did not exit after its verdict in 2 of 4 E9492 runs. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. Answer

1. **[O] The first-seen change is output-identical and 15.7 % cheaper on the CP vCPU thread.** Bounded co-sim, 4 guest s, binary without (`e9500-before-0ec27cb9`) and with (`e9500-after-7ab4480a`) the change, built from the same snapshot of the working tree: the CP `stderr.log` (88 lines, 64 `UNMAPPED` first-seen lines) is byte-identical after the run directory name is normalised; both `runctl.jsonl`, `uart0.log`, the skew trace hash `20bb551b...` and the verdict (`budget`, 3999 epochs, CP icount 1,999,584,887) are identical. CP TCG thread CPU 106.8 s before, 90.1 s after; run wall 126.6 s before, 110.0 s after (section 3.1).
2. **[O] Why the harness outlived its verdict:** after the terminal verdict the harness sent QMP `quit`, closed the QMP sockets at once, and then waited on each runner with the full QEMU deadline (`qemu_timeout` plus 30 s margin). A QEMU that was still running after `quit` therefore held the harness until a human sent SIGTERM; the receipts of `e9490-co2` and `e9490-co5` show it: no `cp runner exit` (`co2`) or `ap runner exit` (`co5`) line, the runner killed in the `finally` path (`killed true`, returncode 143), and a verdict line 45 s and 200 s after the bridge ended.
3. **[I] Why the QEMU stayed up:** `quit` was fire-and-forget and the socket was closed immediately. QEMU discards QMP commands that are queued but not yet dispatched when the client's socket closes, so a busy main loop can lose the `quit`. The runs do not prove this (section 4); the fix does not depend on it.
4. **[O] Fix (host tooling only):** the harness now waits for each machine's own EOF after `quit` (`LockstepClock.await_quit`), resends `quit` once if a machine stays up, gives a runner `POST_QUIT_RUNNER_GRACE_S` (30 s) to exit, then terminates its process group SIGTERM first, and records everything it had to clean up (`receipt["cleanup"]`, `timebase.quit_outcomes`, per-process `signals`). 8 bounded co-sims with the fixed harness (`pb1`, `pa1`, `pb2`, `pa2`, `x1`..`x4`) all exited with the verdict line within 1 s of the CP runner exit; `quit_outcomes` was `closed` for both machines in every one, `cleanup` empty, no signals.

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host | Windows 11 + WSL2 Debian (E9478 host); runs on ext4 under `~/a6700-runs/e9500-*` |
| Tree | `~/qemu-a6700-build/src/qemu-11.1.4`; machine sources snapshotted to `~/e9500-src/{before,after}` (same repository working tree of 2026-12-02, including other agents' uncommitted `sony-a6700*.c` work); only `cp_first_seen` differs |
| Private builds | `~/qemu-a6700-build/cpfs-e9500` (after), `~/qemu-a6700-build/cpfs-e9500-before` (before), via `build_qemu.sh` |
| `bins/e9500-before-0ec27cb9` | SHA-256 `0ec27cb91da8f77f8fe4cda6c664f9414fe7b7a30a7586e79aa4d9c16e85ece7` |
| `bins/e9500-after-7ab4480a` | SHA-256 `7ab4480a7bf84114cacf6c5c5fc8835d03c08fc52a4e8e42a7b9d92905549452` |
| Plugins | `artifacts/a6700-boot/plugins/e9500-{before,after}-*/` (`libpc_gate_trace.so` `8d64b391...`, same bytes as E9478/E9490) |
| Harness | `tools.research.a6700_link_harness` lockstep, 1 ms quanta, `--cold`, CP and AP options of E9492 `co5` (`~/a6700-runs/e9500-cosim.sh`, a copy of the E9490 launcher with the run prefix changed) |
| `bins/current` | unchanged (`det-b69f3fc7`) |

## 3. Results

### 3.1 Change 1: `cp_first_seen` (`emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`) [O]

The old function scanned `seen[0..logged)` for `addr`, then returned `false` when the list was full, otherwise appended and returned `true`. The new one returns `false` first when `logged == CP_MAX_LOGGED` (the old code returned `false` for every address in that state, seen or not) and keeps a one-entry cache of the last address found in the list (a hit returns `false`, as the scan did). The list, its order, the append rule and the limit behaviour are unchanged, so the guest never sees a difference and the log lines (written only when the function returns `true`, or when `cp_mmio.stop`, which short-circuits it) are the same. The static `last_hit` is only touched under the same BQL path as the list itself.

| Run (4 guest s, concurrent pair) | Binary | Wall | CP TCG thread utime + stime | AP TCG thread |
| --- | --- | --- | --- | --- |
| `pb2` | before | 126.6 s | 105.80 + 1.04 = 106.8 s | 7.50 + 1.04 s |
| `pa2` | after | 110.0 s | 89.11 + 0.97 = 90.1 s | 7.24 + 1.21 s |

Last `/proc/<pid>/task` samples (0.5 s period, `*.cp.threads`), so up to 0.5 s short; both runs executed the same instructions (CP icount 1,999,584,887). CPU time: -15.7 %; wall: -13.1 %. The two runs shared the host (16 CPUs), so wall is indicative; CPU time per thread is the comparison. A first pair of 2 guest s (`pb1`, `pa1`) gave the same verdict and 64 `UNMAPPED` lines; its `pa1` thread sample was lost to a sampler race.

Identity (run directories `e9500-pb2` vs `e9500-pa2`):

| File | Result |
| --- | --- |
| `cp/stderr.log` (88 lines incl. 64 `UNMAPPED` lines) | identical after `sed s/e9500-p[ab]2/RUN/` (md5 `d51ee5e2...`); the raw files differ only in the run path inside the `runctl on` line |
| `cp/runctl.jsonl`, `ap/runctl.jsonl` | SHA-256 prefixes `9b17e36d643b`, `ea39ca054e40`, same in both |
| `ap/uart0.log`, `cp/cp-uart.log` | same hashes (`ff8c3cee...`, empty) |
| `harness.json` | verdict `budget`, epochs 3999, skew max 0 ns, `trace_sha256` `20bb551b2e54...`, bridge counters equal |

### 3.2 Change 2: harness teardown (`tools/research/a6700_link_harness.py`, `a6700_timebase.py`) [O]

- `QmpClient.wait_closed(timeout)`: reads until the machine closes the socket.
- `LockstepClock.await_quit(timeout=QUIT_WAIT_S=10)`: after `quit_all()`, waits for each machine's EOF; resends `quit` once; outcome per machine `closed`, `closed-after-resend` or `still-running`; kept in `quit_outcomes` and `summary()`.
- Harness `finally`: calls it before closing the sockets and logs `QMP quit outcomes: {...}`; a non-`closed` outcome adds a `cleanup` row.
- `wait_runner(..., grace)`: after a sent `quit` a runner gets `POST_QUIT_RUNNER_GRACE_S` = 30 s (not the whole QEMU deadline); then `ProcessSet.kill` (SIGTERM to the runner group first, SIGKILL only after its 10 s grace) and a `cleanup` row `no exit after QMP quit`. This is a note, not a verdict failure: the guest verdict comes from `runctl`.
- `ProcessSet.kill_all()` rows now carry `signals` (for example `["SIGTERM"]`).

Receipts: `x1`..`x4` (1 guest s, `after` binary, two at a time): wall 21.8, 21.3, 19.2, 18.9 s; `harness verdict: budget`; `quit outcomes {'ap': 'closed', 'cp': 'closed'}`; processes `killed false, signals []`; `ps` showed no QEMU or runner of this record afterwards. `pb3`/`pa3` were started by mistake as a third and fourth concurrent co-sim and stopped within 25 s with SIGTERM to their harnesses (`killed true, signals [SIGTERM]`, returncode 143, verdict `error: the link ended without a runctl verdict`); they are not used above.

Tests (no QEMU): `tests/test_a6700_quit_teardown.py` (socket-pair fakes: EOF confirmation, dropped first quit and one resend, never-closing machine reported `still-running` with exactly one resend, SIGTERM-first cleanup rows). Run together with `test_a6700_timebase`, `test_a6700_boundary_nonblocking`, `test_a6700_link_harness`: 83 tests OK on Windows and in WSL.

## 4. Limits

- **[U] The root cause of the lost `quit` is not proven.** Item 3 of section 1 is an inference from the receipts (a runner survived with its QEMU after `quit`; the harness then blocked in the runner wait). A standalone attempt to reproduce quit-then-close against an idle QEMU did not start (connection refused before the socket listened) and was not retried. The old harness hung in 2 of 4 E9492 runs; the 8 fixed runs show no hang, which is consistent with (not proof of) the cause, and the old harness was not rerun on the new binaries for a control.
- Whether a `still-running` machine is also cleaned up depends on the runner: the harness terminates the runner group (the runner's SIGTERM handler stops its QEMU, per the runner rules); no run needed it, so that branch is covered by the SIGTERM test of `ProcessSet` only.
- CPU numbers come from one before/after pair on a shared host; the repeat of the pair was not run (rule: one run per question).
- The CP loop itself (C8630-C8633) is untouched; with its contract the first-seen cost would vanish with the loop.

## 5. Next boundary

Keep the `still-running` path observable: if a later co-sim ever records `cleanup` or `closed-after-resend`, that run is the first direct receipt of the dropped quit.

## 6. Commands

```sh
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/cpfs-e9500[-before]   # PLUGIN_OUT=~/e9500-src/plugins-<v>
QBIN=~/qemu-a6700-build/bins/e9500-<before|after>-<sha8>/qemu-system-aarch64 ~/a6700-runs/e9500-cosim.sh pb2 4   # likewise pa2; x1..x4 use 1
.\venv\Scripts\python.exe -m unittest tests.test_a6700_quit_teardown tests.test_a6700_timebase tests.test_a6700_boundary_nonblocking tests.test_a6700_link_harness
```
