# E9567 - ILCE-6700 co-sim: bounded observations of the `sequence_boot` and queue-0 worker waits

- **Date:** 2026-12-06. **Scope:** simulator only (no camera, USB, SD or `/dev/mem` access). Static decode of `appFw.so` plus
  six gated co-sim runs, all loaded from the same pair rung `e9553-e29500` (binary `mtg-e9552-25e5b486`, `cp-mtg-recv-tick=on`,
  `cp-gpe=sync`), none saved a rung and none used a gdbstub or single-stepping.

> **Correction (2026-12-08).** [E9572](9572-a6700-e9567-stall-correction-queue-0-worker-returns-and-sequence-boot-runs-only-at-icount-1718-m-in-forward-run-to-epoch-40000.md)
> supersedes the indefinite wait inferred below. In the forward run from the same rung to epoch
> 40000, the AP pulled a 12-byte reply to request #104, queue-0 worker run #11 returned at about
> 1,079 M relative instructions, and `sequence_boot::run` started at about 1,718 M. G6 ended before
> the reply pull. G3 already recorded the pull and the following request #105.

- **Related:** E9553 (the open boundary this closes), E9552, E9551, E9516 (`send_and_wait_cmp_i` wait on a CP reply), E9420
  and E9415 (`model_future::wait`, `sequence_boot`), E9426 (AP-only PROBE stand-ins), E9211 (observer-free rule), E9566.
- **Data policy:** the run directories and gate logs live under the git-ignored `artifacts/` tree and in the local run area;
  this record carries addresses, counts and names only.
- **Labels:** [O] observed; [I] inference; [A] assumption; [U] undetermined.
- **Run names:** the six gate runs are called G1..G6 below (their local directory names are not E-IDs).

## 1. Result in one paragraph

[O] The AP UI main thread (P) is not blocked in a kernel futex of the kind first suspected, nor on `osal_snd_sync_direct(0x910042)`
(that is the utimer clock-read queue, E9211). P waits in `model::model_future::wait` (appFw ELF `0x3137d14`) for the
`model::sequence_boot` promise, from `boot_start_seq` (`FUN_02f4783c`, ELF `0x2e4783c`; return address ELF `0x2e48814`).
[O] `sequence_boot` (type `0x20`) is created and enqueued, but `sequence_boot::run` (`FUN_03330fd8`, ELF `0x3230fd8`) is
never called. [I] It is queued behind another sequence on the serial queue 0 (`SeqQueueCommon`; types >= 30 map to queue 0),
whose worker thread is blocked in `osal_rcv_msg_tmo(0x81cf61cf, -1)` inside `send_and_wait_cmp_i`, i.e. waiting for a CP reply
that never arrives. [U] Which sequence holds queue 0, and the message id of the last AP request (#104).

## 2. Observations [O]

| Run | Question | Result |
|---|---|---|
| G1 (kernel futex gates) | what P waits on | P's only futex wait is a contended on-stack mutex (icount 72.05 M), woken by another thread; P keeps running to about 478 M |
| G2 (+ syscall gates) | is P in `ppoll`, `epoll`, `read`, `nanosleep`? | no gated blocking syscall; last P syscalls are `ioctl` on fd 3, one `read` of `/dev/urandom`, one `FUTEX_WAKE` |
| G3 (window to epoch 32500) | is there a stall at all? | yes: from icount 572.96 M P waits with `FUTEX_WAIT_PRIVATE` on a stack address (cond + 0x28) to the end of the run (1.507 G); the rest of the guest keeps running (6,278 `ioctl`) |
| G4 (libpthread gates) | `sem_wait`? | `sem_wait`, `sem_timedwait`, `sem_post`: 0 hits (the earlier `sig_miss` hits were other prologues); the wait is `TH_cvwait` -> `pthread_cond_wait` on cond `0x7f68585400` called from `model_future::wait` |
| G5 (sequence chain gates) | is `sequence_boot` created and run? | `FUN_02de924c` (queue check, passes the `DAT_08e22a18 != 0` guard) at icount 525.3 M; `create_sequence` hit 3 at 525.3 M; table `[0x20]` and ctor `FUN_033db620` at 559.96 M with x1 = `0x20`; `run`, `run_i`, promise set (`FUN_03237150`): 0 hits |
| G6 (worker gates) | who runs queue 0? | enqueue `FUN_033c78d4`: 46 hits (the `0x20` enqueue is hit 45); worker run call 18 hits, post-run 15; worker `0x7f5524d8d0` has 11 run calls and 10 post-run hits, its last run starts at about 979.4 M and does not return and ends in `osal_rcv_msg_tmo(0x81cf61cf, 0xffffffff)` with caller ELF `0x34AD2B4` (inside `send_and_wait_cmp_i`, `0x34AD058`) |

[O] The last AP request in the model log is #104: destination `0x92840747`, source `0x81cf61cf` (the queue the worker waits on),
length `0xa`. The CP gate `cp_rx_after_pull` had 37 hits; the CP ADF/HDMI gates of the E9465 list had 0 hits.
[O] Two other queue workers (`0x7f48a4d8d0`, `0x7f5424d8d0`) also have one unfinished run each (sequence identity [U]).
[O] AP UART at the end: one more `pcie_set_link` error line and two `[UDTR_MEDIA]` blocks (`Media DevicePath=[/nondev/rm2]`); no UI text.

## 3. Static decode [O static]

- `FUN_01a0b00c` (ELF `0x190b00c`) is a table getter (index global `0x4f21310`, table `0x363b680`); its 11 hits are call sites in
  `process_power_on`, not a wait loop.
- `FUN_02f4783c` is `boot_start_seq` (`model_api.cpp`): it builds a stack promise `{ready, result, condition_variable}`
  (`FUN_03237130`), queues the type-`0x20` element (`FUN_02de924c` -> `FUN_02de74f4` `create_sequence` -> `PTR_FUN_048eccb8[0x20]`
  -> `FUN_02dc09fc` -> ctor `FUN_033db620` -> enqueue `FUN_033c78d4`), then waits once (unlooped) for `ready == 1`.
- The promise is set by `sequence_boot::run` (`FUN_03330fd8`) after `run_i` and the UI-ready gate `FUN_027cf5e8`
  (that gate's file signature did not match: unverified).
- The queue manager has 30 slots, one worker each (list `+0x10`, mutex `+0x28`, condvar `+0x58`, running sequence `+0x88`);
  the worker loop `FUN_03391494` waits while its list is empty, pops, and calls `sequence::run` through the vtable. The workers
  are created at cold-boot init (`FUN_0338b440`) before P's `create_sequence`; the loaded rung is after that phase.
- Correction of an earlier reading: `FUN_02d1b0bc` is a scope-guard constructor, not a lock.

## 4. Corrections to earlier records

- E9553 reported 0 hits for `model_future::wait` and attributed the stall to an ungated primitive. With the gate at ELF
  `0x3137d14` and a correct unique signature it has one hit (P, icount 572.95 M). The E9420/E9415 attribution (`sequence_boot`
  promise) is restored for the current stop; E9553's row should be read with this record.
- A static hypothesis that the wait was a glibc `sem_wait` on a stack semaphore (futex value 0) is refuted by G4.
- The E9426 PROBE properties `cp-hdmi-probe-zero`, `cp-adf-probe-0329-zero`, `cp-adf-probe-0327-zero` and `cp-adf-status-reply`
  are AP-machine properties that require `cp-peer=on` (AP-only mode). Passing them to the CP machine aborts the CP QEMU
  (`Property ... not found`); they cannot answer a request in the real two-process co-sim. Failed receipt kept (no guest ran).
- Tooling notes: the `pc_gate_trace` plugin accepts only 8..32 signature bytes per `rel` gate (a 64-byte signature aborts the
  AP at plugin load, failed receipt); a pair-rung load that adds CP machine options needs `A6700_REBIND_QEMU` set to the rung's
  recorded QEMU SHA-256 and `A6700_REBIND_CP_ARGS` set to only the added contiguous tokens; the runner gzips large gate logs.

## 5. Assumptions and limits

- [A] Thread attribution uses `TPIDR_EL0` from `tkey`; the kernel gates do not log the user return address.
- [U] The sequence that owns queue 0, the message id carried by request #104, and whether the CP receives it but does not
  answer or never receives it.
- Each gate run is a single trajectory from one rung; no second seed was run (owner rule: minimum runs).

## 6. Next boundary

One co-sim run from `e9553-e29500`: gate the CP receiver for destination `0x92840747` (ADF router/notify gates of the E9551
list, plus the CP-side handler of the `0x0329`/`0x0327` rows) and capture the request body of #104 from the AP ring, then
decide whether the real CP model must reply (contract) or the request is parked (ADF mode, E9518). Default no-response stays.
