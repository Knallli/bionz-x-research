# E9498 - ILCE-6700 cold-boot bimodality root-caused: the RCU thread's force-quiescent kick cuts the first round-robin slice at a host-timed instruction count; patch_rr_rcu_det.py removes it

Date: 2026-12-02. Scope: E9493 found that cold AP runs to `G7_open_screen_i` on the WSL host land on one of two fixed identities, split within the first 66 us of guest time, despite `patch_icount_det.py` (E9463). This record finds the remaining host-time input, fixes it with a new core patch, and validates the fix with repeated cold runs. Host: Windows 11 / WSL2 Debian (E9478), 16 CPUs; other agents' QEMU processes ran during every run of this record. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] Divergence point.** The boot CPU's (vCPU 0) first round-robin slice is ended by a cross-thread `exit_request`. In the reference trajectory the first slice ends at global icount **33,428** (pc `0xffffff8008096b80`, a deterministic same-thread exit), after the boot CPU has printed its first three `printk` lines. In the second trajectory it ends earlier, at a host-dependent count (observed: 0, 144, 16,930, 28,204, 28,552, 28,557). The round then gives vCPUs 1-3 their first slice: each runs 78 instructions of the image's EL3 parking code (`0x0` reset trampoline to the `wfe` loop at `0x4000800e0`) and halts. Those 234 instructions (468 ns of virtual time) are inserted before the boot CPU's counter read for the "Boot CPU" line instead of after it, so its timestamp becomes `[0.000066]` instead of `[0.000065]` (E9493 item 4).
2. **[O] Root cause.** The early exit request comes from QEMU's `call_rcu` thread: `call_rcu_thread` -> `synchronize_rcu` -> `wait_for_readers` (util/rcu.c:104) forces the grace period and calls every reader's force-RCU notifier; the round-robin notifier `rr_force_rcu` calls `rr_kick_next_cpu()`, which sets `exit_request` on whichever vCPU is running at that host moment. `wait_for_readers` forces as soon as 30 callbacks are queued, after 5 sleeps of 10 ms host time, or during `drain_call_rcu()`. Machine init queues enough callbacks that the first grace period after `cont` is forced at once [I from the observed timing: the kick lands within the first 33,428 instructions in 9 of 20 short control runs]. Whether it lands before or after the boot CPU's 33,428th instruction depends only on host thread scheduling.
3. **[O] It is the only host-timed kick of the whole boot.** In a full diagnostic cold run to G7 the only cross-thread `cpu_exit` calls after the VM started were (a) the deterministic kick from `resume_all_vcpus` -> `qemu_clock_notify` (main thread, before the vCPU thread runs) and (b) one force-RCU kick (call_rcu thread). That run reached the second identity, 26,918,698,888 ns / 13,116,356,579 / pc `0x7f3eae80c8`.
4. **[O] Fix: `emulators/qemu-a6700/patch_rr_rcu_det.py`, default on**, applied by `install_machine.sh` to 11.1 trees right after `patch_icount_det.py`. While `icount_det_active()` holds (icount on, `sleep=off`, no record/replay, `A6700_ICOUNT_MAINLOOP_WARP` not `1`) and `A6700_RR_RCU_KICK` is not `1`, `rr_force_rcu()` returns without kicking. Default on because it removes a host-scheduling input and nothing else [I]: the grace period still ends, at the end of the current slice (under icount every slice ends after at most one round budget, which is derived from QEMU_CLOCK_VIRTUAL deadlines including the 100 ms virtual round-robin kick timer), and an idle round-robin thread waits outside any RCU read-side section. `A6700_RR_RCU_KICK=1` restores the upstream kick (comparison only).
5. **[O] Validation.** On `bins/e9498-rcudet-cc372390` (built from the repository sources, no diagnostics): **18 of 18 full cold runs to G7 reach the reference identity** 26,920,034,784 ns / icount 13,149,742,544 / vcpu 0 / pc `0x7f532930c8`; the control on the same binary with `A6700_RR_RCU_KICK=1` reaches the second identity 26,918,698,888 / 13,116,356,579 / `0x7f3eae80c8` in 1 of 6 runs (section 6). On the diagnostic build with the patch: 20 of 20 short runs on the reference start; with `A6700_RR_RCU_KICK=1`: 9 of 20 on the second start, each of them with the force-RCU kick and none of the reference ones (section 5).

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| QEMU source | `~/qemu-a6700-build/src/qemu-11.1.4` (tarball SHA-256 `2ec793f6...`, the pin in `build_qemu.sh`), cloned to the private tree `~/qemu-a6700-build/det2-e9498/qemu-11.1.4` (new tree: a private build was required; full build) |
| Baseline binary (repository sources, without the fix) | `bins/e9498-base-82a0a414`, SHA-256 `82a0a4148a3148cd82aa76cb45c5c2807622eafce8e32f6cb7576772c0c09838`; plugins `artifacts/a6700-boot/plugins/e9498-base-82a0a414/`. Not used for runs in this record (the reference binary `wsl-det-5a2f33eb` was used for the pre-fix rate) |
| Diagnostic binary | the same tree with temporary logging (section 4), not frozen, removed before the final build |
| **Final binary** | **`~/qemu-a6700-build/bins/e9498-rcudet-cc372390/qemu-system-aarch64`, SHA-256 `cc372390669678539909ade075fbcc64f5d0cf25fc1a1abdd33fa5b923ae646b`**; `strings` contains `A6700_RR_RCU_KICK`; no diagnostic strings |
| Final plugins | `artifacts/a6700-boot/plugins/e9498-rcudet-cc372390/`: `libpc_gate_trace.so` `8d64b391...` (= E9478), `libcp_log_trace.so` `23dad599...`, `libspin_ff.so` `1ed5b350...`, `libloop_watch.so` `6818d096...` |
| Tree sources of the final build (SHA-256 prefix) | `sony-a6700.c` `15520bfdb85082df`, `sony-a6700-cp.c` `5a7bf9e974452510` (both equal to the repository working tree at build time; another agent edits them concurrently), patched `tcg-accel-ops-rr.c` `88d023558cdff1d4`, `icount-common.c` `500ce4dcc30d5f77`, `hw/core/cpu-common.c` `6012b7264674d135` (unmodified), `util/rcu.c` `3e4c5e57c126e26f` (unmodified) |
| Patch scripts | `patch_rr_rcu_det.py` `96c579472e32eb00`, `patch_icount_det.py` `0a66d931e8bcc14f`, `patch_rr_resume.py` `00f2fe2899d2b862`, `install_machine.sh` `d1e53c7d7bbf087c` (includes other agents' uncommitted additions) |
| Pre-fix reference binary | `bins/wsl-det-5a2f33eb` (E9478), SHA-256 `5a2f33eb...` |
| Machine options / gates | `artifacts/a6700-boot/h28-base-opts.txt`, `gates/e9401_appfw_gates.txt` (as E9463/E9478); `-rtc base=2026-01-01T00:00:00,clock=vm` |
| eMMC base | ext4 copy `~/a6700-runs/e9490-inputs/emmc-full.img` via `A6700_EMMC`; SHA-256 `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d`, equal to `artifacts/a6700-boot/emmc-full.img` (both hashed in this session) |
| Run directories (ext4, not shared) | `~/a6700-runs/e9498-*`; helper scripts in `~/a6700-runs/e9498-tools/` (`short.sh`, `short_rr.sh`, `cold.sh`, `batch.sh`, `validate.sh`, `bg.sh`, `rrlog.c`) |

## 3. Static audit [O source, QEMU 11.1.4 + repository patches]

| # | Candidate | Finding |
| --- | --- | --- |
| 1 | Expired QEMU_CLOCK_VIRTUAL timers run by the main loop | Not possible under icount: `qemu_clock_run_all_timers()` skips clocks for which `qemu_clock_use_for_deadline()` is false, which is QEMU_CLOCK_VIRTUAL with icount (util/qemu-timer.c:687). Confirms E9463 section 3 item 4 [O-neg]. |
| 2 | `qemu_timer_notify_cb` from a non-vCPU thread | Arming a VIRTUAL timer outside the vCPU thread queues `async_run_on_cpu(first_cpu, do_nothing)` and thereby `cpu_exit()`. After start this happened only once, from `resume_all_vcpus` (main thread, BQL held, before the vCPU thread's first slice) [O, section 5]; deterministic. |
| 3 | PL011 transmit | `pl011_write_txdata` uses `qemu_chr_fe_write_all` (synchronous); no watch, no timer. The first UART output is not a host-timed input [O-neg static]; this rules out the E9493 candidate. |
| 4 | Machine models | No `qemu_bh`, REALTIME/HOST clock, host thread or `run_on_cpu` in `emulators/qemu-a6700/hw` except the runctl and timebase stop paths (`a6700-runctl.h:353,380,778`, `a6700-timebase.h:152`), which act only at a stop [O static]. |
| 5 | Secondary CPUs | Not powered off: all four vCPUs start at the reset trampoline; vCPUs 1-3 park in the image's EL3 `wfe` loop at `0x4000800e0` after 78 instructions each and are then halted (runctl `waiting` rows) [O]. Under round-robin icount they share the one virtual clock, so the position of their 234 instructions within the boot CPU's stream changes every later counter read until both trajectories have parked them. |
| 6 | **RCU force-quiescent notifier** | `rr_cpu_thread_fn` registers `rr_force_rcu` -> `rr_kick_next_cpu()` with `rcu_add_force_rcu_notifier`. `wait_for_readers()` calls it from the `call_rcu` thread on a host-timed schedule (30 queued callbacks, 5 x 10 ms `g_usleep`, or `drain_call_rcu`), whether or not the vCPU thread is in a read-side section. **The cause** (section 5). |

## 4. Method

1. **Short-run discriminator.** A cold run with `--budget 0.2` (no `--until`) takes under one second of wall time; the third UART line tells the start apart: `[0.000065]` reference, `[0.000066]` second. The `0.005` budget gives the same split (`a1`-`a12`), but its earlier virtual deadline changes slice budgets, so the series below use `0.2`.
2. **Pre-fix rate on `wsl-det-5a2f33eb`:** `a1`-`a12` (budget 0.005): 4 of 12 second; `b1`-`b12` (budget 0.2): 3 of 12 second; my private build was compiling on 16 jobs during these runs, so the host was loaded. E9493's 2 of about 17 was measured with less load [I: the rate depends on load].
3. **Plugin attempt.** A per-instruction plugin (`rrlog.c`, loaded through the E9490 `qbin-args.sh` wrapper) showed that the boot CPU's first run ends at instruction 33,439 in the reference and much earlier in the second trajectory (`r1`-`r10`), but its vCPU labels were not reliable for the parked CPUs, so the cause was taken from QEMU-side logging instead.
4. **Diagnostic build (temporary, private tree only):** `hw/core/cpu-common.c` `cpu_exit()` printed a `backtrace()` when called from a thread other than the target vCPU's while the VM was running; `tcg-accel-ops-rr.c` printed every slice end (cpu, budget, left budget, `tcg_cpu_exec` result, `exit_request`, `icount_get_raw()`, halted, pc), both behind `A6700_E9498_DIAG=1`. Addresses were resolved with `addr2line`. Both files were restored from copies taken before the change, and the final build (section 2) carries none of it.

## 5. Runs: cause [O]

| Series | Binary | N | Reference start | Second start | Cross-thread kicks after start |
| --- | --- | --- | --- | --- | --- |
| `e1`-`e6` (budget 0.2) | diagnostic, no fix | 6 | 5 (first slice ends at 33,428) | 1 (`e2`: first slice ends at icount 0) | reference: 1 (`resume_all_vcpus`); `e2`: 2 (+ `rr_kick_next_cpu` <- `notifier_list_notify` <- `wait_for_readers` (rcu.c:104) <- `call_rcu_thread`) |
| `g1diag` (full cold run to G7) | diagnostic, no fix | 1 | - | 1: G7 at 26,918,698,888 ns / 13,116,356,579 / pc `0x7f3eae80c8`; first slice ended at icount 0 | 2 over the whole boot (the same two) |
| `f1`-`f20` (budget 0.2) | diagnostic + `patch_rr_rcu_det.py` | 20 | **20** (all first slices end at 33,428) | 0 | 1 in every run |
| `k1`-`k20` (budget 0.2) | same binary, `A6700_RR_RCU_KICK=1` | 20 | 11 (all with 1 kick, first slice 33,428) | 9 (all with 2 kicks; first slice ends at 0 in five runs, and at 144, 16,930, 28,204, 28,552) | as stated |

The second start occurs exactly in the runs with the force-RCU kick (11 of 11), and never without it (36 of 36 runs without it) [O]. Earlier diagnostic runs `d1`-`d8` (logging capped by the deterministic kicks of machine init) gave the same first-slice split (`d1` 33,428 reference; `d5` 28,557 and `d7` 144 second).

## 6. Validation of the final binary [O]

Full cold runs to `G7_open_screen_i` with the reference command (section 8), three at a time, on `bins/e9498-rcudet-cc372390`, with other agents' QEMUs on the host. Series `v`: fix active (default). Series `c`: the same binary with `A6700_RR_RCU_KICK=1` (control).

| Series | Runs | `A6700_RR_RCU_KICK` | Third UART line | G7 identity (guest ns / icount / vcpu / pc) | Wall per run |
| --- | --- | --- | --- | --- | --- |
| `v1`-`v18` | 18 | unset (fix active) | `[0.000065]` in 18 | **reference in 18 of 18**: 26,920,034,784 / 13,149,742,544 / 0 / `0x7f532930c8` | 89.7-94.8 s (`v1`-`v15`), 120.6-122.9 s (`v16`-`v18`, more host load) |
| `c1`-`c6` | 6 | `1` (upstream kick) | `[0.000066]` in 1 (`c3`), `[0.000065]` in 5 | reference in 5; **second in 1** (`c3`): 26,918,698,888 / 13,116,356,579 / 0 / `0x7f3eae80c8` | 84.7-86.2 s |

Every run ended `reached` (exit 0, QEMU terminated by runctl). No other identity was observed in this record (25 full runs and 91 short runs in total, all binaries; the short-run directories of the first calibration runs `t0` were reused) [O]. Strength [I]: without the fix the second start occurred in 9 of 20 short runs and in 1 of 6 plus 2 of about 17 (E9493) full runs; at the lowest of these rates (about 12 %) 18 straight reference runs have a probability of about 10 %, at the short-run rate about 0.002 %; the mechanism of section 5 is the main evidence, the full-run series confirms that the final binary behaves like the diagnostic one.

## 7. Consequences

- **[I]** On binaries with `patch_rr_rcu_det.py` a cold run that misses the reference identity is again a finding, as E9463 intended; C8627's "one run that misses the reference identity is not evidence against a change" applies only to binaries without it.
- **[I]** The second identity is not one trajectory by construction: the kick can land at any instruction of the boot CPU's first slice, and the observed 26,918,698,888 / 13,116,356,579 value is the value for kicks before the first counter reads. Kicks between the boot CPU's counter reads could give further identities; E9460's three unpatched cold values fit this. Not tested.
- **[I]** The E9431 non-canonical `boot-uart` rung (icount 145,058,153 once in 8 builds) and the E9431 co-sim CP `+4` transient fit the same mechanism (a forced grace period during a round where more than one vCPU is runnable); not tested.
- **[I]** The co-sim harness and the CP machine run the same round-robin loop, so the fix applies to both; in a co-sim the main loop and the RCU thread are busier, so the old kick was more likely there. No co-sim was run.
- **[I]** Snapshot rungs and pair rungs are per binary (QEMU SHA in the identity), so rungs of earlier binaries are untouched; a rung built on an older binary may have recorded either start.

## 8. Commands

```sh
# private build (repository sources) and freeze
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/det2-e9498
#   -> bins/e9498-rcudet-cc372390/ (binary + plugins), artifacts/a6700-boot/plugins/e9498-rcudet-cc372390/
# environment of every run
export A6700_EMMC=$HOME/a6700-runs/e9490-inputs/emmc-full.img QBIN=<binary>
# short discriminator (~/a6700-runs/e9498-tools/short.sh NAME 0.2)
$A6400_VENV/bin/python -m tools.research.a6700_run ~/a6700-runs/e9498-NAME --runctl --cold "E9498 cold-boot bimodality probe (NAME)" \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --budget 0.2 --max-wall 600
sed -n 3p ~/a6700-runs/e9498-NAME/uart0.log
# full cold run (~/a6700-runs/e9498-tools/cold.sh NAME; batch.sh PREFIX N runs three at a time)
$A6400_VENV/bin/python -m tools.research.a6700_run ~/a6700-runs/e9498-NAME --runctl --cold "E9498 cold-boot identity check (NAME)" \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --until G7_open_screen_i --budget 60 --max-wall 1800
# control: the same with A6700_RR_RCU_KICK=1
```

Focused tests: `tests/test_a6700_rr_rcu_det_patch.py` (6 tests: applies once and guards the kick, rerun is a no-op, missing `patch_icount_det.py` or `patch_rr_resume.py` refuses, changed anchor refuses without writing, `install_machine.sh` applies it after `patch_icount_det.py` inside the 11.1-only block): OK.

## 9. Limits and unknowns

- **[U]** Why the second start is rarer on macOS (E9463 saw none in its runs) is not known; it was not tested there.
- **[U]** Whether `wait_for_readers` forced because of the callback count or because of `drain_call_rcu` was not logged; the timing (at the first slice) fits the count [I].
- **[A]** A grace period that waits for the end of a slice does not starve anything that matters for these runs: memory freed by RCU callbacks is reclaimed one slice later. A guest that keeps one vCPU in one slice for a long host time (a slice is at most one round budget) delays reclamation by that time. Not measured.
- The fix does not cover `-icount sleep=on`, record/replay, or MTTCG runs (`mttcg_force_rcu` is untouched); none of them is used by the a6700 runners.
- `bins/current` was not repointed and no ladder was rebuilt; the orchestrator decides.

## 10. Next boundary

1. Repoint `bins/current` (orchestrator) and rebuild the `ap-boot` ladder on a binary with the patch; check `boot-uart` icount 145,058,138.
2. One co-sim pair save/load on such a binary to see whether the E9431 CP `+4` transient is gone.
3. Rebuild the q11.1.4 / q11.1.4b trees incrementally so that other agents' binaries carry the patch (`install_machine.sh` applies it).
