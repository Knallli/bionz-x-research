# E9396 - ILCE-6700 AP savevm/loadvm on the real machine: loaded runs reach G7 at the cold guest_ns and icount; three-rung snapshot ladder; a6700_run auto start

Date: 2026-12-02. Scope: owner order "every A6700 run uses the QEMU optimizations, snapshots in particular". P4 snapshots on the real AP machine `sony-a6700` in run controller (runctl) mode. Covers the vmstate that was missing, three QEMU fixes needed for an exact load, the snapshot ladder, and automatic ladder starts in `a6700_run`. All runs are observer-free: no gdbstub, no single-stepping, no HMP, no PC sampler. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown. QEMU slot 3 only; the slot 1 and slot 2 QEMU processes were never touched. Claims C1084-C1085.

Implementation log: the run-termination plan file was removed after implementation (owner decision). This record therefore keeps the P4 implementation log entry in section 9.

## 1. Identities

| Item | Value |
| --- | --- |
| QEMU (final, every adopted run) | `~/qemu-a6700-build/snap/qemu-10.0.0/build/qemu-system-aarch64` SHA-256 `4c61eada25d3b5e1c3233a67982aaf285ed3270f293f05e2a3d8d266ee95b02a`. Private build of the current working tree (rc5-equivalent: runctl patch, `patch_plugin_runctl.py` gen fix, and this record's `patch_rr_resume.py`). Built incrementally in the private `snap` dir. The shared tree also carries log-only `A6700GICDBG` stderr prints in `arm_gic.c` (section 8). |
| QEMU (intermediate, failed receipts) | `67deab76...` (vmstate only), `28b000ab...` (+ runctl stop fix), `fabfeade...` (+ GIC once fix) |
| Plugins | `artifacts/a6700-boot/plugins/snap/libpc_gate_trace.dylib` `0cec30cb...`; `libcp_log_trace.dylib` `33f829e9...` |
| AP inputs | Same as E9399. Machine opts `artifacts/a6700-boot/h28-base-opts.txt`. eMMC base `emmc-full-live2.img`, 4 GiB, pinned by size+mtime in each manifest. Gates `gates/e9401_appfw_gates.txt` `63261a57...`. kernel/initrd/dtb/av-cam/Backup.bin SHA-256 in each `<tag>.manifest.json` `identity.inputs`. |
| icount | `shift=1,sleep=off`, single round-robin TCG thread, 4 vCPUs |
| Driver | `artifacts/a6700-boot/sn96-run.sh` (`a6700_run`, h28 opts, `--max-wall 1800`); run dirs `artifacts/a6700-boot/sn96*` (git-ignored) |
| Ladder | `tools/research/a6700_snapshot_ladder.toml`; overlay and manifests `artifacts/a6700-boot/snapshots/ap-boot/`; rung run dirs `artifacts/a6700-boot/ladder-runs/ap-boot/` |

## 2. Reference values (cold)

The E9399 P2b case is `--until G7_open_screen_i --gates e9401 --budget 90`, cold. Event at guest **27,096,975,600 ns**, icount **13,389,401,958**, vcpu 1, pc `0x7f6ec760c8`. It reproduces on this build: sn96d-c1 [O], and sn96-c1 on `67deab76` [O]. The UART event "Brought up 4 CPUs" (E9399 P2c) is at guest 595,767,566 ns, icount 297,883,783.

## 3. Vmstate added (per device)

Before this change, savevm on the AP machine refused because of the cp-peer migration blocker. Several devices also held guest-visible state outside any VMStateDescription.

Generic mechanism in `hw/arm/sony-a6700.c` (`A6700SnapBlob`, `a6700_snap_register`):
- Each instance saves its raw device struct, then its heap buffers, then its timers.
- Declared "keep" ranges preserve the live host handles across the copy: MemoryRegion, IRQ, pointers and the timer struct.
- The stream size is checked on load, so a layout change refuses the load and is never copied silently.
- Timers are saved with `timer_put`/`timer_get`, so the expiry is absolute guest time.

| Device (vmstate id) | Saved | Kept live (host handles) |
| --- | --- | --- |
| Register blocks `a6700-regs` (instance = base>>12, one per `a6700_create_regs` window) | struct + register buffer (`size` bytes) | `mr`, `r`, `crypt_window` |
| PCIe EP `a6700-pcie-ep`, PHY `a6700-pcie-phy` | struct (DBI/PHY register state) | `mr`, `dbi`, `phy` |
| PCIe DMA `a6700-pciedma` | struct + `A6700_PCIEDMA_SIZE` register buffer | `mr`, `irq`, `r`, `peer`, `link` |
| CP stub `a6700-cp-stub` (cp-stub with or without cp-peer) | struct + 4 page shadows (`A6700_CP_PAGE_SIZE` each) + `dmatx_shadow` (`A6700_CP_DMM_EXT_SIZE`) + `cp->timer` | `timer`, `p17_4`, `as`, `dmatx_shadow`, `pg[i].shadow` pointers |
| eMMC preinit handoff `a6700-emmc-handoff` (new `A6700EmmcHandoff`) | `done` + the patched `sdhci->dma_ready_deadline_ns` (pre_save/post_load) | `bus`, `sdhci` |
| GIC SPI-target handoff `a6700-gic-handoff` (new `A6700GicHandoff`) | `done` | `gic` |

Further changes:
- The function-static `static bool done` of the eMMC handoff is now the device field above; the handler skips preinit when `done` is set.
- `a6700_gic_spi_targets` now routes SPIs to CPU0 only at the first transition to running. It used to do this at every transition, so a load re-targeted SPIs the guest had already moved (section 4.2).
- The cp-peer migration blocker is removed, because its state is now in the stream.
- The **cp-link** blocker stays. A live AF_UNIX link to another QEMU cannot be snapshotted: the peer machine state and in-flight bytes live outside this process. This is the documented blocker for co-sim (`--cp-link`, M7 pending).
- Nothing guest-visible is dropped. The kept fields are host handles that are identical by construction in the loading process [I, matches the code].

## 4. Fixes needed for an exact load

With vmstate alone (`67deab76`), the loaded run reached G7 at a different guest time and icount (row L1 in section 6). Two causes were found and fixed. A third candidate was refuted.

### 4.1 Icount warp before the pause (runctl, `a6700-runctl.h`)

- [O] sn96-l1: the snapshot clock froze at 600 ms, but the stop event was at 595.77 ms.
- Cause [I, matches the code]: runctl stopped the vCPUs with `vmstop_request`. While the vCPUs were stopped and the runstate was still running, `main_loop_wait` ran `icount_start_warp_timer` and advanced the virtual clock to the next deadline before `savevm`.
- Fix: `a6700_rc_stop_now` calls `vm_stop(RUN_STATE_PAUSED)` from the main thread. From a vCPU thread it schedules `rc->stop_bh` and sets `cpu->stop` plus a kick for each CPU. The clock now freezes at the event: the save stops at icount 297,883,783, 0 instructions after the event [O].
- With this fix alone, the loaded G7 moved to 27,041,639,540 ns / icount 13,364,351,359 (sn96b-l1) [O]. That is still not the cold value.

### 4.2 GIC SPI targets re-routed on load (refuted as the cause)

The once-only routing above is correct on its own and is kept. However, sn96c-l2 on `fabfeade` gave exactly the sn96b-l1 values [O], so it was not the divergence.

### 4.3 TCG round-robin scheduler state (core patch `emulators/qemu-a6700/patch_rr_resume.py`)

Cause [I, matches the code and the fix result]:
- In single-thread rr TCG, each round gives every vCPU a slice of `limit/ncpus` instructions. `limit` is the distance to the nearest `QEMU_CLOCK_VIRTUAL` deadline, and the 100 ms rr kick timer is one of those deadlines.
- A runctl stop ends the round in the middle. The vCPU index, the instructions left in its slice, the round budget, the exit_request flags and the kick timer expiry live only in the rr thread, so they are lost at save.
- A loaded run starts a fresh round, so instruction interleaving between the vCPUs differs from the cold run from the first round on.

Fix (`patch_rr_resume.py`):
- Idempotent patch of `accel/tcg/tcg-accel-ops-rr.c` plus a new `include/qemu/rr-resume.h`. Every anchor must occur exactly once, otherwise nothing is patched.
- `RRResume {valid, idx, left, round, exit_mask, kick_expire}` records the interrupted round:
  - `left` = `icount_decr.u16.low + icount_extra`
  - `exit_mask` holds the exit_request flags
- Vmstate `a6700-tcg-rr` saves it; pre_save/post_load handle the kick timer expiry.
- On resume, the outer loop finishes the interrupted round:
  - it skips `account_warp`/`handle_deadline` once;
  - it uses the saved round budget;
  - it gives the first vCPU its remaining slice;
  - it restores the exit flags.
- `rr_wait_io_event` no longer deletes the kick timer while vCPUs are stopped.
- `a6700_rc_request_stop` notes the stop event (`tcg_rr_note_stop_event`) from the vCPU thread.
- Applied by `install_machine.sh` after `patch_plugin_runctl.py`.
- The runctl poll timer is rebased onto the absolute grid on load: `next_poll_ns = (now/poll+1)*poll`.

Result on `4c61eada`: the loaded run reaches G7 at exactly the cold guest_ns and icount (section 6) [O].

## 5. Ladder and auto start (tooling)

### Ladder (`tools/research/a6700_snapshot_ladder.toml`)

Rung budgets come from the E9399/E9402 cold data. Each rung is built with the E9401 gate plugin, so a `--gates` run loads the same instrumentation.

| Rung | Event | Budget | Parent |
| --- | --- | --- | --- |
| `boot-uart` | UART "Brought up 4 CPUs" (E9399 P2c, 0.596 s) | 60 s | cold |
| `appfw-G1` | `G1_frame_loop` | 60 s | `boot-uart` |
| `first-screen-G7b` | `G7b_post_open` | 30 s | `appfw-G1` |

- `[ladder] event_order` lists the cold-run order of known events (E9399 3/3.1): UART, G1, G2, G3, G7, G4, G5, G6, G6b, G7b. It lets a run target be placed relative to the rungs.

### `a6700_snapshot_ladder.select_start` and `eligible_rungs`

- They pick the latest fresh rung:
  - with the same identity (manifest compare, then `verify_for_load`);
  - before every target (`event_order`, or `--from-rung`);
  - whose event time lies before the budget end.
- With no target and no budget, no rung is picked.

### `a6700_run` in runctl mode, with neither `--load-snapshot` nor `--snapshot-on`

- It auto-loads the selected rung:
  - it clones the ladder overlay into the run dir (APFS clonefile `cp -c` / reflink), so the ladder overlay is never written;
  - it loads with `-S -loadvm TAG` and conts over QMP;
  - it treats the budget as an absolute end from guest 0 (`budget_s_requested` and `budget_s_effective` in `start_detail`).
- `--cold REASON` forces a cold boot, with the reason recorded.
- Without a rung, the runner prints a NOTICE that names `python -m tools.research.a6700_snapshot_ladder build` and boots cold. `--require-snapshot` turns that case into a refusal (SystemExit, QEMU never started).
- `summary.json` records `start` (`cold` / `snapshot:<tag>`), `start_reason` and `start_detail`. `snapshot_loaded.connect_wall_s` is the wall time from QEMU start to the QMP accept, including `-loadvm`.

### Co-sim

`a6700_run --cp-link/--qmp-external` and the link harness record `start: cold (co-sim, M7 pending)`, with no enforcement.

### Rule

The rule is in `emulators/qemu-a6700/AGENTS.md` section 2.

## 6. Runs (each justified in one line), results

Every run is single, under `--max-wall 1800`, with gates and h28 options. "Event" is the `run_verdict` event (guest_ns / icount).

| Run | Build | Kind | Result | Justification |
| --- | --- | --- | --- | --- |
| sn96-s1 | 67deab76 | save at UART | `reached` uart-stop 595,767,566 / 297,883,783; savevm OK | first savevm on the AP after the vmstate work (does it save at all) |
| sn96-l1 | 67deab76 | load boot-uart, `--until G7` | G7 at 27,097,130,992 / 13,412,065,691: **diverges** (failed receipt; snapshot kept in `sn96-failed-warp`) | identity check of the first save |
| sn96-c1 | 67deab76 | cold `--until G7` | G7 27,096,975,600 / 13,389,401,958 (= E9399) | tells a load bug apart from a changed build |
| sn96b-s1 / sn96b-l1 | 28b000ab | save + load after the warp fix | save 0 instructions after the event; load G7 at 27,041,639,540 / 13,364,351,359: **diverges** (failed, `sn96b-failed-gic`) | checks the warp fix (4.1) |
| sn96c-s1 / sn96c-l1-killed-ext / sn96c-l2 | fabfeade | save + load after the GIC fix | l1 SIGTERMed by a host process outside this work (Activity Monitor, pid 90433; kept as `sn96c-l1-killed-ext`); l2 = sn96b-l1 values exactly: **diverges**, GIC refuted (failed, `sn96c-failed-rr`) | checks the GIC hypothesis (4.2); l2 replaces the killed run |
| sn96d-s1 / sn96d-l1 | 4c61eada | save + load after the rr fix | load G7 **27,096,975,600 / 13,389,401,958, vcpu 1, pc 0x7f6ec760c8** = cold | identity check, repeat 1 (task: run it twice) |
| sn96d-c1 | 4c61eada | cold `--until G7` | 27,096,975,600 / 13,389,401,958 | cold reference on the final binary |
| sn96e-s1 / sn96e-l1 | 4c61eada | save + load | G7 27,096,975,600 / 13,389,401,958 = cold | identity check, repeat 2 (task); the sn96e-s1 snapshot was adopted as rung `boot-uart` (manifest `adopted_from`), so no separate save run |
| appfw-G1-1 | 4c61eada | ladder build: load boot-uart → G1 | `reached` G1_frame_loop 23,320,819,996 / 11,587,236,427; stop icount 11,587,236,439 | the one save run for rung 2 |
| first-screen-G7b-1 | 4c61eada | ladder build: load appfw-G1 → G7b | `reached` G7b_post_open 27,362,240,004 / 13,522,034,160; stop icount 13,522,034,173 | the one save run for rung 3 |
| sn96f-a1 | 4c61eada | auto start, `--until G7 --budget 90`, no `--cold` | picked `appfw-G1` (`first-screen-G7b` rejected: "G7 lies before rung"), budget 90 → 66.679 s from the load point, clonefile overlay; G7 27,096,975,600 / 13,389,401,958 = cold | the one identity check for the gate-type rung (UART type is covered by sn96d/e) and the auto-start smoke test |

- No run was repeated beyond this (owner run-minimisation order). The two identity repeats (sn96d, sn96e) were part of the original task.
- After each run, `ps` showed no `snap` QEMU process left [O].

### 6.1 Identity check (C1084)

- The UART-type rung `boot-uart` loaded twice (sn96d-l1, sn96e-l1) and the gate-type rung `appfw-G1` loaded once (sn96f-a1, auto-start). All three reach `G7_open_screen_i` at guest 27,096,975,600 ns, icount 13,389,401,958, vcpu 1, pc `0x7f6ec760c8`, which are the cold values (sn96d-c1 and E9399) [O].
- The G7b rung was not identity-checked separately: it is a gate-type rung like `appfw-G1` (owner order: one check per rung type).

### 6.2 Rung table (C1085)

| Rung | Event guest_ns / icount | vm-state size | Overlay after save | savevm wall | loadvm (QEMU start to QMP) | Build-run wall |
| --- | --- | --- | --- | --- | --- | --- |
| boot-uart | 595,767,566 / 297,883,783 | 186,705,820 B (178.1 MiB) | 187,236,352 B | 3.49 s | 2.7 s (as parent of appfw-G1) | 33.0 s |
| appfw-G1 | 23,320,819,996 / 11,587,236,427 | 365,114,116 B (348.2 MiB) | 557,383,833 B | 7.96 s | 2.66-2.9 s | 206.4 s |
| first-screen-G7b | 27,362,240,004 / 13,522,034,160 | 382,588,105 B (364.9 MiB) | 940,114,161 B | 8.67 s | not loaded yet | 43.8 s |

- Wall times were measured under host contention: the two other slots were running, and cold G7 took 134-249 s across runs.
- Free disk was about 21 GiB during the build; `min_free_gib` = 6.
- sn96f-a1 took 24.5 s wall from `appfw-G1` to G7. A cold run to G7 took 134-249 s [O, one auto-start run].

## 7. Tests

The focused modules only (no full suite): `tests.test_a6700_run`, `tests.test_a6700_snapshot_ladder`, `tests.test_a6700_snapshot`, `tests.test_a6700_runctl_run` and `tests.test_a6700_verdict`. 105 tests OK.

New tests in `test_a6700_snapshot_ladder` (fakes):
- eligible order;
- unknown target needs `event_order` or `--from-rung`;
- the budget end must follow the rung;
- `select_start` takes the latest rung of the same identity;
- no manifests means cold;
- the shipped definition has 3 rungs in `event_order` order.

New tests in `test_a6700_run` (fakes):
- auto start loads the latest rung from a run-dir clone with an adjusted budget;
- a target at or before the rung boots cold;
- `--cold` records its reason;
- no rung gives a NOTICE, and `--require-snapshot` refuses;
- `--cold` excludes the snapshot flags.

## 8. Limits and open issues

- [I] The lockstep timebase in co-sim stops the machine on the same pattern as the old runctl stop (pause while the runstate is running). The same icount warp may move its clock. Not checked here; co-sim is out of scope (cold, M7).
- [I] The pause/cont change (`vm_stop` from the main thread) also applies to CP runs and lockstep co-sim. The E9399 CP cases were not re-run on this build.
- [I] On load, the budget timer and the idle windows are rebased from the load point. Idle windows that span the load point are not identical to a cold run's windows. Fault/fail watches (`--fault-on`, `--fail-on-uart`) cover only the part after the load; the runner adds this note to `start_detail`.
- [A] Zero budget left, or a budget end exactly at the rung event: the selection requires the end to be strictly after the rung. The edge was not exercised by a run.
- [O] The ladder is built with the gate plugin. Plugin and no-plugin trajectories are equal at the UART rung (E9399 P2c both ways). They have been shown equal only up to guest 0.6 s, so a no-plugin run loading `appfw-G1` follows the plugin trajectory from 23.3 s on.
- Concurrency: a ladder `build` that writes the overlay while another run clones it would clone a half-written file [U]. Do not build the ladder while auto-start runs are active.
- No unit test for `patch_rr_resume.py`. It refuses on missing or duplicate anchors, and it is verified only through the identity runs.
- The shared QEMU tree carries log-only `A6700GICDBG` stderr prints in `arm_gic.c` from another workstream. They are in this binary and do not change guest state [I].
- The cp-link migration blocker stays (section 3). Co-sim snapshots need M7.

## 9. Implementation log (P4, replaces the removed plan's section 6 entry)

2026-12-02, E9396:
- P4 is on the real AP:
  - vmstate for regs/pcie-ep/phy/pciedma/cp-stub/eMMC/GIC handoff;
  - the runctl stop goes through `vm_stop` (no warp);
  - the rr resume core patch.
- The loaded run matches the cold G7 exactly: 2 UART-rung loads plus 1 gate-rung load.
- Ladder `boot-uart`/`appfw-G1`/`first-screen-G7b` built, sizes and times in 6.2.
- `a6700_run` auto-starts from the ladder (`--cold`, `--require-snapshot`, `--from-rung`, `--ladder`), and co-sim records cold.

## 10. Commands

```sh
# private build (incremental; patches applied by install_machine.sh: runctl, plugin gen fix, rr resume)
emulators/qemu-a6700/install_machine.sh ~/qemu-a6700-build/snap/qemu-10.0.0 && ninja -C ~/qemu-a6700-build/snap/qemu-10.0.0/build qemu-system-aarch64
# save at the UART line, then load and run to G7 (sn96-run.sh wraps a6700_run with QBIN, A6700_EMMC, h28 opts, --max-wall 1800)
venv/bin/python -m tools.research.a6700_run <rundir> --runctl --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt --stop-on-uart "Brought up 4 CPUs" --snapshot-on uart-stop --snapshot-tag boot-uart --budget 60
venv/bin/python -m tools.research.a6700_run <rundir> --runctl --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt --load-snapshot boot-uart --snapshot-dir <savedir> --until G7_open_screen_i --budget 90
# ladder
venv/bin/python -m tools.research.a6700_snapshot_ladder build
venv/bin/python -m tools.research.a6700_snapshot_ladder list
# auto start (sn96f-a1)
venv/bin/python -m tools.research.a6700_run <rundir> --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt --until G7_open_screen_i --budget 90
```
