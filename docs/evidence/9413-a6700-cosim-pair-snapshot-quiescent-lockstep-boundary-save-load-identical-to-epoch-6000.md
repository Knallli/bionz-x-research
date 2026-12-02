# E9413 - ILCE-6700 co-sim pair snapshot: AP+CP saved at a quiescent lockstep boundary (epoch 5052, right after the first AP publish) and loaded; the loaded run is identical to the cold run at epoch 6000 (both icounts, trace digest, both UART segments); 102 s wall saved per co-sim run to that point

Date: 2026-12-02. Scope: co-sim tooling (M7 pulled forward), host-only (two QEMU processes). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9396 (AP vmstate blobs, `vm_stop` stop, rr resume patch, ladder and auto start), E9393 (lockstep stop through the main-loop poll notifier, no warp), E9399 (runctl), E9406 (recipe with `cp-link-pull-defer`). Claims C1146-C1149.

## 0. Verdict

| Question | Answer |
| --- | --- |
| Can the AP+CP pair be saved consistently at a lockstep boundary after the link handshake? | **Yes [O].** Run `e9413-cold1` saved rung `cosnap1` at epoch 5052 (guest 5.052 s), the first boundary after `link-first-ap-publish`; the boundary was quiescent on the first try (0 boundaries skipped). |
| Does a loaded pair follow the cold run? | **Yes, to the bit for every checked signal [O]** (section 4): at epoch 6000, AP icount 2,892,400,329 and CP icount 195,570,228 in both runs; trace digest of the 948 sample rows after the rung equal; AP UART bytes after the save offset equal (699 B); CP UART empty in both. |
| Clock warp in the stop path (open E9396 issue)? | **Not present under lockstep [O]:** at the save both clocks are exactly `5052 * 1 ms` (QMP `vclock-ns`), both qcow2 entries record `vm-clock 5.052000000 s`, and the machine-side `pre_save` of the time base refuses any save whose clock is not the boundary (section 1.2). |
| Wall time | Cold: 108.1 s from start to the saved boundary, 139.3 s total (incl. 6.2 s savevm). Loaded: both machines resumed at 5.83 s, epoch 6000 at 27.9 s total. **About 102 s saved per co-sim run** that needs the state at epoch 5052 (section 5). |

## 1. Design [O source]

### 1.1 Quiescence (both sides check it)

At a lockstep boundary both machines are paused and the bridge has drained and flushed the link (`LockstepClock.advance`). A pair save needs, at that boundary (`a6700_cosim_snapshot.quiescence`):

1. both clocks exactly `epoch * quantum`;
2. each machine endpoint `quiescent` (new read-only QOM property `cp-link-status`, JSON): open, HELLO done, not failed, `rx_len 0` (no partial inbound frame), `txq_len 0` (no outbound backlog), `nparts 0` / no half-built WRITE batch; AP only: no bank-B pull waiting for its READ_RESP (`dma->link_pull.used`);
3. machine `tx_seq` == bridge peer `recv_next` and machine `rx_seq` == bridge peer `send_next` (every frame sent was received, both directions);
4. bridge: 0 held (deferred) frames, 0 partial-frame bytes in either reader, no outstanding READ_REQ (and, after E9422, no outstanding CP peer pull).

A boundary that fails any check is recorded (first 32) and skipped; the saver tries the next boundary, up to 2000, then refuses. Independently, each machine's `pre_save` refuses a non-quiescent link (`savevm` fails with an `error_report`), so a harness bug cannot save a mid-frame link.

### 1.2 Machine changes (opt-in `cp-link-snap`, both machines; default off keeps the migration blocker)

| Piece | AP (`sony-a6700.c`) | CP (`sony-a6700-cp.c`) |
| --- | --- | --- |
| property | `cp-link-snap` (bool), `cp-link-status` (read-only str) | same |
| blocker | removed only with `cp-link-snap=on`; else unchanged | same |
| endpoint vmstate | ctl section `a6700-cp-link-ctl` (marker, pre_save quiescence refusal, post_load marks `resume`) + blob `a6700-cp-link` (raw struct; host handles kept: chardev, stub, dma, link, timers; `tx_timer` absolute) + `a6700-link-bell-wire` per channel | ctl `cp-link-ctl` + blob `cp-link` (kept: chr, dmac, bell, timers; `tx_timer`, `bell_timer[0..1]` absolute) |
| reopen | chardev OPENED with `resume` set: no reset, no HELLO; logs `chardev opened after a snapshot load` | same |
| time base | `a6700-timebase.h` (shared): section `a6700-timebase` (quantum, epoch, next_ns, quantum timer absolute); `pre_save` refuses unless `now == next_ns - quantum` and the clock is `epoch * quantum` (the no-warp guard), `post_load` refuses a quantum mismatch | same header |

The new opt-in state of E9406/E9410/E9412 (`cp-link-pull`, `-pull-defer`, `-bell-out`, `-bell-latch`) lives in structs that already had or now have blobs: AP `a6700-pciedma` (link_pull, pull_desc, defer fields), AP `a6700-cp-stub` (bell latch fields), CP `cp-link-bell-out` per channel [O source].

### 1.3 CP device vmstate (new; same blob mechanism as E9396, `a6700-snap.h`)

The CP had no vmstate for its own devices. QEMU devices (GIC, generic timers, PL011, CPUs, RAM) migrate with their own sections. New blobs (raw struct + listed buffers + absolute timers; host handles kept across the load; size-checked):

| Blob | Instance | Kept host fields | Buffers / timers |
| --- | --- | --- | --- |
| `cp-regs` | MMIO base >> 12, one per register window | `mr`, `r` | register array `r` (window size) |
| `cp-zpd` | 0 | `mr`, `r` | `r` (`CP_ZPD_PAGE`) |
| `cp-pcie-ep` | 0 | `mr` | - |
| `cp-dmac` | 0 | `mr`, `peer`, `link`, `irq` | peer shadow (`CP_DMAC_PEER_SIZE`) |
| `cp-ospi` (with `cp-ospi-model`) | 0..4 | - | config, words, cmd, rd_lo, rd_hi globals |
| `cp-mmio` | 0 | - | `cp_mmio` global (counters) |
| `cp-pc-sample` (with `cp-pc-sample`) | 0, 1 | - | samples (timer `cp_pc_timer`, absolute), fast-until |
| `cp-link-bell-out` (with cp-link-snap) | channel | `l` | - |
| `cp-link-ctl`, `cp-link` | 0 | see 1.2 | see 1.2 |
| `a6700-timebase` | 0 | - | quantum timer |

The CP has no disk, so the CP runner adds `-drive if=none,id=cpsnap,format=qcow2,file=<run>/cp-snap.qcow2` (`--snapshot-drive`, 1 MiB qcow2 made with `qemu-img create`) as the vmstate store, and `--load-snapshot TAG` adds `-loadvm TAG -S`.

### 1.4 Harness (`a6700_link_harness`, new module `a6700_cosim_snapshot`)

- Every lockstep plan now adds `cp-link-snap=on` (AP) and `--cp-link-snap --snapshot-drive` (CP), in plain, save and load runs alike, so all share one pair identity. Non-lockstep plans are unchanged.
- Save: `--pair-save TAG` with `--snapshot-at-epoch N` or `--snapshot-on <cross event>`. A `PairSaver` hook runs inside `advance` after the boundary sample (both paused): quiescence proof, then `savevm TAG` over the harness QMP on both machines, recording icounts, UART offsets and the bridge state (peer sequence numbers, counters, cross hits). After both QEMUs exit, `finalize_rung` writes `artifacts/a6700-boot/snapshots/cosim/TAG/`: `ap/emmc.qcow2` (clone) plus an a6700_snapshot manifest (so `a6700_run` verifies it before `-loadvm`), `cp/cp-snap.qcow2` (clone), `pair.manifest.json` (identity, options, epoch, proof, bridge state, qcow2 entries). An existing rung is never overwritten.
- Pair identity: QEMU sha256, quantum, the runner arguments without run-specific options (paths, budget, targets, wall guards, log handling), sha256 of every file named in them, and the AP snapshot identity digest (E9396).
- Load: `--load-pair TAG` or, by default, auto start from the latest rung whose identity matches and that lies before `--stop-at-epoch`, the budget end and every cross target (`--cold REASON` forces cold, `--require-snapshot` refuses cold; machine targets/fault gates force cold with the reason recorded, like the E9396 ladder). The harness clones the CP drive, starts both runners with `--load-snapshot`, restores the bridge peers (`Peer.restore_state`, no HELLO), waits until both endpoints report `opened` and `quiescent`, checks `timebase-epoch == N` and `vclock-ns == N * Q` on both (`LockstepClock.resume_loaded`), then `cont` both. Runner budget: `budget - N * Q` (runctl re-arms it at the load point), so the absolute end stays the cold run's (`runctl.jsonl`: `budget_ns 10948000000` at load guest 5.052 s) [O].
- `--stop-at-epoch X` ends a lockstep co-sim at boundary X (verdict `reached`, `ended_by stop-epoch`).
- `python -m tools.research.a6700_cosim_snapshot compare COLD LOADED` prints the identity table; `list` lists rungs.

## 2. Runs [O]

Binary: `~/qemu-a6700-build/bins/cosnap-b034b1a4/qemu-system-aarch64` (sha256 `b034b1a4bdd42276...`), incremental build of the `snap` tree (contains the other agents' sony-a6700.c hunks at build time). Recipe E9406 (defer on): `--side both --peer protocol --timebase lockstep --quantum-us 1000`, machine options E9395 set + `cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on`, the E9395 `--cp-extra` with `--max-wall 3600`, `--ap-extra "--max-wall 3600 --log-level summary"`, `--budget 16 --idle 0 --stop-at-epoch 6000 --qemu-timeout 3600 --no-compress-logs`. Script: run detached with `nohup`.

| Run | Extra | Result |
| --- | --- | --- |
| `artifacts/a6700-boot/runs/e9413-cold1` | `--pair-save cosnap1 --snapshot-on link-first-ap-publish` | verdict `reached` (epoch 6000), rung written; receipt `fail` only on the content check `ap-first-publish` ("(CP, LOW) is not an AP-produced descriptor ring"), which the E9412 runs `m5e-r1`/`m5e-r2` also fail [O]: a pre-existing check mismatch with the M5 recipe, not caused by this change |
| `.../e9413-load1-failed-no-cp-clone` | `--load-pair cosnap1` | **tooling failure [O]:** the harness did not clone the rung's CP drive, the CP runner refused (`--load-snapshot needs .../cp-snap.qcow2`), the harness waited in its connect window; I stopped it with SIGTERM after 10 min. Fixed (clone before spawning); receipt kept |
| `.../e9413-load2` | `--load-pair cosnap1` (the one allowed rerun) | verdict `reached` (epoch 6000), receipt `pass`, 10/10 checks (handshake checks replaced by `ap-link-reopened`/`cp-link-reopened`) |

## 3. Quiescence proof at the save (rung `cosnap1/pair.manifest.json`) [O]

| Item | AP | CP |
| --- | --- | --- |
| `vclock-ns` | 5,052,000,000 | 5,052,000,000 |
| endpoint opened / ready / failed | true / true / false | true / true / false |
| `rx_len` / `txq_len` / `nparts` | 0 / 0 / 0 | 0 / 0 / 0 |
| pull outstanding | false | n/a |
| machine `tx_seq` / `rx_seq` | 6 / 12 | 12 / 6 |
| bridge peer `recv_next` / `send_next` | 6 / 12 | 12 / 6 |
| bridge held / partial | 0 / 0 | 0 / 0 |
| outstanding READ_REQ | none | none |
| qcow2 snapshot entry | vm-state 210,219,505 B, vm-clock 5.052000000 s | vm-state 64,099,870 B, vm-clock 5.052000000 s |

Link counters at the rung: WRITE ap->cp 1, cp->ap 9; READ ap->cp 2, cp->ap 2; BELL ap->cp 2. Cross events before the save: `link-first-cp-publish` 4594, `link-first-cp-read-req` 5051, `link-first-cp-reply-in-ap-bank` 5051, `link-first-ap-publish` 5052. Rung size: AP 201 MB, CP 62 MB. Both loaded endpoints logged `chardev opened after a snapshot load: endpoint restored (ready 1, tx_seq 6, rx_seq 12)` (AP) / `(tx_seq 12, rx_seq 6)` (CP); 1 status poll until both were open.

## 4. Identity at epoch 6000 [O]

`python -m tools.research.a6700_cosim_snapshot compare artifacts/a6700-boot/runs/e9413-cold1 artifacts/a6700-boot/runs/e9413-load2` -> `identical: true`, exit 0.

| Signal | Cold (`e9413-cold1`) | Loaded (`e9413-load2`) |
| --- | --- | --- |
| last sample | epoch 6000, AP/CP vclock 6,000,000,000 ns, skew 0 | same |
| AP icount at epoch 6000 | 2,892,400,329 | 2,892,400,329 |
| CP icount at epoch 6000 | 195,570,228 | 195,570,228 |
| sample rows after the rung (epochs 5053..6000) | 948 | 948 |
| trace sha256 of those rows | `a78f6a94603dd372...` | `a78f6a94603dd372...` |
| AP UART after the save offset (14,898 B) | 699 B, sha256 `7b82a361fc8f724e...` | 699 B, same sha256 |
| CP UART | 0 B | 0 B |
| skew errors | 0 | 0 |

Scope [I]: identity is shown for 948 epochs (0.948 s guest) after one rung on one binary; it covers link traffic (the first AP publish, two AP READ_REQs and BELLs fall into the window before the rung, CP WRITEs after it). Longer windows and other rung points are [U].

## 5. Timings [O]

| Phase | Cold save run | Loaded run |
| --- | --- | --- |
| harness start -> resume/first boundary | ~2 s (QMP connect, HELLO) | 5.83 s (both `-loadvm`, reopen, epoch check, cont) |
| harness start -> epoch 5052 | 108.1 s | 5.83 s (start state) |
| savevm (AP / CP) | 3.23 s / 2.94 s | - |
| rung finalize (clonefile + manifests) | 0.17 s | CP drive clone (clonefile) |
| epochs 5053..6000 | ~25 s | ~22 s |
| total to epoch 6000 | 139.3 s (incl. 6.2 s savevm) | 27.9 s |

Speedup: a co-sim that needs the state at epoch 5052 or later saves 108.1 - 5.8 = **about 102 s per run**; a run to epoch 6000 drops from about 133 s (cold without the save) to 27.9 s (about 4.8x). Longer runs save the same 102 s absolute.

## 6. Bug found and fixed after the runs [O]

The saver hook ran before the boundary's cross-event observation, so the rung's hit list lacks `link-first-ap-publish` (its counter is 1). The loaded run then reported `link-first-ap-publish` at epoch 5053 (a restored counter seen as a new hit) [O, `e9413-load2/harness.json`]. Fixed: the hook first records the boundary's cross events; `select_rung`/`--load-pair` and `bridge_restore` also treat an event whose counter fired by the rung as already hit (covers `cosnap1`). Not rerun (owner order: minimum QEMU runs); unit tests cover the fix.

## 7. Open issues

- The pair identity is per binary: every QEMU build needs one cold save run (~2.3 min for this rung).
- The AP keeps its own static copy of the blob helpers; the CP uses `a6700-snap.h`. Merging them is a cleanup.
- `ap-first-publish` content check fails on the M5 recipe (also in E9412 runs); untouched here.
- A runner that exits during the harness connect window is only noticed at the end of that window (seen in `e9413-load1`; the window is 940 s for a load). Pre-existing harness behaviour.
- Quiescence can stall a save for many boundaries in traffic-dense phases (bounded to 2000, then refused); here it held on the first try.
