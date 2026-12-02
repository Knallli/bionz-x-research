# E9393 - ILCE-6700 co-sim M1 lockstep: two overshoot mechanisms (vCPU slice, idle warp) fixed in `a6700-timebase.h`; the "35 s per boundary" was a lost-wakeup stall in the harness, not slow boundaries; harness boundary rebuilt event-driven (about 1 ms of harness work per epoch); lockstep repeatability 13/15 runs identical, 2 slow runs diverge

Date: 2026-12-02. Scope: milestone M1 (one time base for the AP/CP co-sim), host-only (two QEMU processes, no camera, no USB). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on the decision note `artifacts/a6700-boot/analysis/notes/m1/2026-12-02_m1_timebase_decision.md` (no run existed when it was written). Does **not** flip the harness default (`--timebase host` stays).

## 1. Inputs and tool identities

| Item | Identity |
| --- | --- |
| QEMU tree | `~/qemu-a6700-build/m1fix` (private clone of `qemu-10.0.0`, tarball SHA-256 `22c07560...3896`), machine sources installed by `emulators/qemu-a6700/build_qemu.sh` |
| Binary B1 (`m1fix` v1; vmstop request + `cpu->stop` + kick on every vCPU) | SHA-256 `2da7be9ba04c7e3b1d90b2970ebf7fabb30816c4928cc7e07bcfb52197ba1886` |
| Binary B2 (adds `qemu_clock_enable(VIRTUAL,false)` in the callback: **self-deadlocks**, section 3.3) | SHA-256 `1f49333c3b2ffdcaa12c211d8ea0f517199de1d8b49a656da963733296b2c247` |
| Binary B3 (final: B1 plus a main-loop poll notifier that honours the stop before the idle warp) | SHA-256 `51198f6fd258b434b393d3d9aeb79dff6d600a3670f8bf89305c8270f0b7ef65`; `strings` shows `timebase-quantum-ns`; every receipt below marked B3 ran on it |
| (An intermediate diagnostic build with an env-gated `TBFIRE` trace printf, section 3.1, has no kept hash; its source is not in the tree.) | |
| Source | `emulators/qemu-a6700/hw/arm/a6700-timebase.h` (the final header comment was edited after the B3 build; code identical), `tools/research/a6700_timebase.py`, `tools/research/a6700_link_harness.py`, tests `tests/test_a6700_timebase.py`, `tests/test_a6700_boundary_nonblocking.py` |
| Firmware inputs | as `a6700_link_harness` defaults (AP stock 2.00 boot, CP `cpapp-b.bin` SHA-256 `61b7fe5c...3559`) |
| Plugins | the build also wrote `artifacts/a6700-boot/plugins/m1fix/*.dylib` (generated, untracked) |
| Receipts | `artifacts/a6700-boot/m1-v1`..`m1-v10`, `m1-t1`..`m1-t24` (git-ignored) |

Common command (QBIN = B3 unless stated; `<n>` is the run name):

```
QBIN=$HOME/qemu-a6700-build/m1fix/qemu-10.0.0/build/qemu-system-aarch64 \
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/m1-<n> \
  --side both --peer protocol --timebase lockstep --quantum-us 1000 \
  --qemu-timeout 300 --ap-extra "--max-wall <S>"
```

`<S>` is a host guard only: 300 (v1-v3), 90 (v5-v8), 60 (v9, v10), 20-40 (t-runs). With `--timebase icount` or no flag the two comparison runs differ only in that flag.

## 2. Finding A: the vmstop-only stop overshoots (v1, v2) [O]

- `m1-v1` and `m1-v2` (B0 = the pre-fix `m1` build, vmstop request only; hash not kept here): 275/274 epochs, AP minus CP skew `min -403130 ns / max +123120 ns` (v1) and `-984012 / +242896` (v2), first error `epoch 1: skew -3848 ns` / `-4624 ns`. Failure receipts, kept.
- Mechanism [I from `util/main-loop.c`, `accel/tcg/tcg-accel-ops-rr.c`]: the boundary timer runs in the vCPU thread under `-icount` (`TBFIRE` trace, section 3.1: `cur=1` at every fire); a deferred `qemu_system_vmstop_request()` lets the round-robin thread start another slice before the main loop honours it (0.1..177 us).
- Fix 1 (B1): the callback also sets `cpu->stop = true` and kicks every vCPU while it holds the BQL. A CP-only QMP probe stopped at every quantum with `vclock-ns` an exact multiple [O, from the earlier session; not re-run here].

## 3. Finding B: a second overshoot, the idle warp (B1 still skews) [O, I]

### 3.1 Observation
With B1 and both machines: `m1-t3`/`m1-t4`/`m1-t5` (16-20 s runs) had `skew -333333 ns` at epochs 16, 33, 50 (`-666666`, `-999999`, then repeating) and alternating `0 / -999999` later. A per-boundary re-read in `m1-t5` (`DIAG skew re-read`): `ap v=16666667 ep=16`, `cp v=17000000 ep=16`; `v` read twice gave the same value, query-status `paused`. `16666667 ns` is 1/60 s: the AP's own 60 Hz timer. STOP counts were one per boundary on both machines (`stops ap=15 cp=15` at epoch 16) [O-neg for a duplicate STOP].
A temporary `TBFIRE` printf (`m1-t6`, `ap/run.out`) showed the timebase timer firing exactly on time (`TBFIRE ep=16 now=16000000 next=16000000 cur=1`) while the machine was later read at 16666667: the stop landed after the clock had moved to the next timer deadline.

### 3.2 Mechanism [I, source-confirmed, effect-confirmed by the fix]
`main_loop_wait()` (`util/main-loop.c:595-599`) calls `icount_start_warp_timer()` right after the poll, before `qemu_main_loop()` reaches `qemu_vmstop_requested()`. With the vCPUs already stopped (`all_cpu_threads_idle()` true) and the run state still "running", `-icount ...,sleep=off` advances `qemu_icount_bias` by the earliest timer deadline (`accel/tcg/icount-common.c:293-345`). The boundary timer is re-armed at the next boundary, so the AP's 60 Hz timer is earlier: the clock jumps to 16666667. The CP has no such near timer and only warps to its own next boundary.

### 3.3 Fix attempts
1. `qemu_clock_enable(QEMU_CLOCK_VIRTUAL, false)` in the callback (B2, `m1-t7`..`m1-t11`): [O] both machines hang at start. `sample` of the CP process (`m1-t11`): `rr_cpu_thread_fn -> timerlist_run_timers -> a6700_timebase_fire -> qemu_clock_enable -> qemu_event_wait` (the call waits for running timer callbacks, including the caller). Two QEMU processes (`m1fix`, pids 74433/74434, runners already gone) ignored SIGTERM/SIGINT/SIGHUP because the main thread was stuck on the BQL held by the deadlocked vCPU thread; they were removed with SIGKILL, the only SIGKILL of the session and only on those two own pids. Failure receipts `m1-t7`..`m1-t11`.
2. Final (B3): a `Notifier` on `main_loop_poll_add_notifier()`; after the poll (state not `FILL`) it calls `qemu_vmstop_requested()` and `vm_stop()` itself, so the run state is paused before `icount_start_warp_timer()`. Registered only when the quantum is non-zero.
[O] `m1-t12` (B3, 289 epochs): skew 0 at every boundary, errors `[]`. All B3 lockstep runs below have skew exactly 0 at every boundary.

## 4. Finding C: the throughput problem was a lost-wakeup stall, not slow boundaries [O]

### 4.1 The 35 s per boundary was an artifact
`m1-v3` ran 8 epochs (9 ms guest) and then nothing for the remaining 290 s of its 300 s wall. The same signature reproduced with timing instrumentation: `m1-t2` (old protocol, B1): epochs 1-8 took 2.0-2.8 ms of harness work each (`total 0.0020..0.0028 s`), all within 20 ms of wall, then no epoch 9 for 25 s. So `300 s / 8 epochs` was a stall, not a per-boundary cost.

### 4.2 Cause [O + I]
`m1-t3` with an idle diagnostic printed `DIAG idle: paused={'ap': False, 'cp': True} ap: paused v=7000000 ... ep=6` while the AP was really paused (`query-status`). The AP's STOP event had been read into the `QmpClient` buffer while it waited for the reply of the `cont` command; the socket was then empty, so `select()` never reported it, and `LockstepClock.both_paused()` inspected only queued events, not the buffered bytes. The relay waited on `RELAY_STEP_S = 0.25 s` select timeouts that could not help; only a later QMP command (the diagnostic's own) parsed the buffer. In `m1-t3` that diagnostic unblocked two stalls (`run_wait 0.264 s`, `0.261 s`); without it the stall is permanent, which is `m1-v3` and `m1-t2`. The blocking link reads (`READ_STEP_S`) were not the cause (no run reached a partial frame).

### 4.3 Wall-time breakdown (harness work per phase, `LockstepClock.summary["wall_s"]`)
| Run | Protocol | Epochs | Bridge wall | run (guest executes) | sample | drain | cont | harness work / epoch |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| m1-v3 (before) | blocking, 2 status per round, sync cont | 8 | about 297 s | n/a (stalled) | n/a | n/a | n/a | stall |
| m1-t2 (before, B1) | same | 8 | 25 s | stalled | - | - | - | 2.0-2.8 ms until the stall |
| m1-t3 (before, B1, diagnostic unblocks) | same | 1208 in 12 s | 12 s | 8.86 s | 2.13 s | 0.011 s | 0.59 s | 2.3 ms |
| m1-v7 (after, B3) | event-driven | 286 | 1.43 s | 1.03 s | 0.377 s | 0.004 s | 0.004 s | 1.35 ms |
| m1-v6 (after, B3) | event-driven | 286 | 1.12 s | 0.875 s | 0.224 s | 0.002 s | 0.002 s | 0.80 ms |
Epochs per wall second after the fix: 54 (v5, slow host), 255 (v6), 199 (v7), 88 (v8, slow host); 286 epochs of an AP that executes 500000 instructions per epoch (AP and CP both busy) is 143 M instructions, so the epoch rate is set by guest execution (`run` is 76-90 % of the bridge time), not by the barrier.

### 4.4 Boundary protocol changes (no step waits on a timer)
- `QmpClient`: `_absorb`/`_next_reply` central reader; `send_requests` (several commands in one packet), `gather` (reads **every** reply even when one is an error, so a failed `query-replay` cannot desynchronise the stream), `batch`; `cont` is sent with `expect_reply=False` and its reply is discarded when it arrives (`pending_replies`, errors kept in `deferred_errors` and reported in `errors`). One guard constant `GUARD_S = 60 s` bounds a hung machine; replies are waited for with `select()` on the socket.
- `LockstepClock`: `poll()` parses buffered messages before every wait; `sample()` is one pipelined round trip to both machines (`query-status`, `vclock-ns`, `query-replay`); a machine not `paused` at the sample is an error; `connect()` reconciles the initial pause (a STOP event is queued in the same BQL section that sets the paused state, so after the status reply it is already in the queue and is dropped); `wall_s` per phase and `qmp_deferred_errors` in the receipt; boundary log line only for epochs 1-4, every 1000th and anything over 50 ms; `SkewRecorder.sink` writes every sample to `timebase-samples.jsonl` in the harness directory.
- `a6700_link_harness.py`: `FrameReader` assembles whole frames from `recv(..., MSG_DONTWAIT)` (EAGAIN ends a drain; a partial frame stays buffered; EOF at a frame boundary is a clean machine exit, EOF inside a frame is an error); the bridge relay loop calls `clock.poll()` then waits in `select()` on link and QMP sockets with the run deadline (or, in icount mode, the next sample) as the only timeout; `RELAY_STEP_S` is no longer used on the bridge path; `partial_frame_bytes_at_boundary_max` in the bridge summary. `READ_STEP_S` still applies to the single-machine peer sessions (`ProtocolPeerSession`, `ProtocolAPSession`), which are outside the lockstep path.
- Tests (focused, not the full suite): `tests/test_a6700_timebase.py` (11), `tests/test_a6700_boundary_nonblocking.py` (14: reader partial/EAGAIN/EOF, drain over socket pairs incl. a frame split across two boundaries, pipelined batch with an error reply, fire-and-forget cont, STOP behind a reply), `tests/test_a6700_link_harness.py` (existing): `venv/bin/python -m unittest tests.test_a6700_boundary_nonblocking tests.test_a6700_timebase tests.test_a6700_link_harness` -> 65 tests OK.

## 5. Validation (B3, lockstep, quantum 1000 us) [O]

| Run | Epochs | Skew min/max | Errors | `trace_sha256` (first 8) | AP `model.log` | CP `stderr.log` | frames (ap->cp / cp->ap writes) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| m1-v5 | 292 | 0 / 0 | [] | 9e4cc0b8 | identical to v6-v8 | identical to v6 (13,814 B) | 0 / 0 |
| m1-v6 | 286 | 0 / 0 | [] | b644ad78 | same | same | 0 / 0 |
| m1-v7 | 286 | 0 / 0 | [] | b644ad78 | same | same | 0 / 0 |
| m1-v8 | 276 | 0 / 0 | [] | 0f81301b | same | same | 0 / 0 |
| m1-t14..t24 (11 runs, full-sample files) | 286 each | 0 / 0 | [] | b644ad78 | - | - | 0 / 0 |
- Pass criteria of the note: skew 0 and `errors` empty: **met in every B3 lockstep run** (v5-v8, t12-t24). Equal frame counters: equal but trivially (0). Equal AP/CP model-log event order: met (`ap/model.log` byte-identical across v5-v8, CP `stderr.log` identical v5 vs v6). Equal trace digest: **not met for the formal pairs (v5, v6) and (v7, v8)**; v6 equals v7 and equals the 11 `t` runs, so 13 of 15 B3 lockstep runs with a sample stream are identical (`cmp` on `timebase-samples.jsonl`: t14 vs t15..t24, v7 vs t14) and **2 diverge: v5 (292 epochs) and v8 (276)**.
- v8 vs v7 (full samples): identical through epoch 268; from epoch 269 `cp_icount` is lower than `vclock/2` by about 61 k instructions (`134438924` vs `134500000`), i.e. the CP executed a different path from about 268 ms; the AP samples stay equal. The CP exit (the same unmapped write `0xF3A2F804`, `pc 0x0054017c`, `mmio-stop`) therefore lands at epoch 292 (v5), 286 (13 runs) or 276 (v8).
- The two diverging runs are the two slowest (bridge wall 5.41 s and 3.12 s versus 0.78-1.43 s for the other 13) [O]. **Host-time dependence of one machine is therefore likely [I]; its source is [U]** (the machine models contain no host clock call, `grep` of `emulators/qemu-a6700` for `CLOCK_REALTIME/HOST`, `clock_gettime`, `g_get_*time`, RTC: only the plugin's own logging; candidates are QEMU core timers on the realtime clock or the chardev path). No claim of determinism beyond "13/15" is made.
- Comparison runs (B3, same harness, `--ap-extra "--max-wall 60"`): `m1-v9` `--timebase icount`: 60 samples, skew `min -741 ms / max +5529 ms` (AP ahead), 19 AP->CP WRITE frames reached the CP, CP did not abort (still running at 300 s), AP vclock 10.08 s versus CP 4.55 s at the last sample; `m1-v10` host (default): CP exited at the same unmapped write (CP `summary.json` verdict `exited`, stop `0xF3A2F804` pc `0x0054017c`), 0 frames, 60.5 s wall.

## 6. What lockstep changes for the co-sim [O, I]
- With 1:1 virtual clocks the CP reaches its unmapped-write stop at CP guest time about 286 ms (13/15 runs) while the AP is still early in its boot (AP `model.log` 664 B, 0 frames), so the lockstep run ends **before the AP's first publish**; in the `icount` run the AP is about 2x ahead in virtual time and 19 frames arrive without the CP stop. So an equal-rate barrier is not enough for M0/M4 as configured [I]; a CP/AP virtual-time ratio or offset (or fixing the CP stop first, E9397 family) is an open design choice, not decided here [U]. Why the CP stop does not occur in the `icount` run is [U].
- Guest-visible link latency in lockstep is the model parameter 0..quantum (1 ms here); not measured, because no frame crossed.

## 7. Failures kept, assumptions, next boundary
- Kept failures: `m1-v1`, `m1-v2` (overshoot), `m1-v3` (stall), `m1-v4` (interrupted by the earlier agent's cancel, not a receipt, its processes were already gone), `m1-t7`..`m1-t11` (B2 deadlock). `m1-t1`..`t6` carry the temporary diagnostics (`DIAG` lines in `harness.log`, removed from the code).
- [A] The STOP event of a pause is queued before the status reply that shows `paused` (monitor commands and `do_vm_stop` run under the BQL); the reconciliation in `connect()` relies on it. [A] The `-icount shift=1,sleep=off` mapping of 2 ns per instruction is identical on both machines.
- [U] The source of the 2/15 divergences; whether partial frames can cross a boundary (`partial_frame_bytes_at_boundary_max` was 0 in all runs, but no run carried frames); the lockstep behaviour with traffic (READ_REQ/READ_RESP settling inside one boundary has the unit tests above only).
- Next boundary: (1) find the host-time input of the diverging CP path (per-epoch PC sample of the CP around epoch 268 under `timebase-samples.jsonl` plus the cp-pc plugin, observer-light); (2) choose the CP/AP rate offset so the AP's first publish precedes the CP stop, then run the frame-bearing lockstep pair; (3) only then flip the harness default (two passing equal-digest runs on the final build are still required by the note).
