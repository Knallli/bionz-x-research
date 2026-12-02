# E9463 - ILCE-6700 cold-boot determinism: the main-loop icount warp was the host-time input; warp moved into the rr thread, RTC pinned

Date: 2026-12-02. Scope: E9460 found that two cold AP boots to G7 on `bins/q11-a-990609c7` (QEMU 11.1.4, `-icount
shift=1,sleep=off`) gave different guest_ns and icount, while loaded runs were reproducible. This record finds the host-time
inputs statically, fixes them, and verifies with two cold runs and one cold-vs-loaded check. QEMU slot 3. ID note: written as E9461, renumbered to E9463 because the M0 memory-card record took E9461/E9462 concurrently. Labels: **[O]**
observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] Two cold runs to G7 are now identical.** On the patched binary `det-b69f3fc7`, both cold runs reach
   `G7_open_screen_i` at guest **26,920,034,784 ns / icount 13,149,742,544**, vcpu 0, pc `0x7f532930c8`. Another agent's
   QEMU (`g40-38f44dd7`) was running when `c1` started, so the host was not idle.
2. **[O] Cold equals loaded.** A ladder built fresh on the same binary (`boot-uart` icount 145,058,138, the E9431 canonical
   value) gives a loaded run from `appfw-G1` that reaches G7 at the same guest_ns, icount, vcpu and pc as the two cold runs.
   It is also the E9460 loaded value (26,920,034,784 / 13,149,742,544) [O]. E9460's cold runs never reached that value; the
   rung they loaded from was saved by one cold run that happened to take the same path [I].
3. **Host-time input found and fixed [O source, I mechanism]: the `-icount sleep=off` idle warp runs in the main-loop thread
   and races with the round-robin vCPU thread** (section 3). The fix is a new core patch, `patch_icount_det.py`, which is
   applied by `install_machine.sh` to 11.1 trees and is on by default. A second input, QEMU_CLOCK_REALTIME deadlines in
   the icount slice limit, is removed in the same patch (no such timer was shown to be armed in these runs [U]).
4. **RTC [O-neg static]: not a guest input today.** Neither `sony-a6700` nor `sony-a6700-cp` creates an RTC device
   (`rg -i rtc` over `emulators/qemu-a6700/hw`: no match; the AP's devices are pl330, pl011, GIC, sdhci/eMMC/SD, dwc3, ldec
   and the a6700 timer/ADC/SYSV/GPIO models, all on QEMU_CLOCK_VIRTUAL). The runners still pass a fixed `-rtc
   base=2026-01-01T00:00:00,clock=vm`, as ordered, so that a future RTC model cannot read host time. The base is part of
   every snapshot identity and every pair identity (section 4).

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Verification binary | `~/qemu-a6700-build/bins/det-b69f3fc7/qemu-system-aarch64`, SHA-256 `b69f3fc78ebf72ed84ca722e875e9222f0d8288732efeab29e0b9413db8b39c3`; built incrementally in tree `q11.1.4b` (no ninja was running in either tree), `strings` shows `A6700_ICOUNT_MAINLOOP_WARP` |
| Plugins | `artifacts/a6700-boot/plugins/det-b69f3fc7/` (`libpc_gate_trace` `0ab2fb20...`, `libcp_log_trace` `3003d3ab...`, unchanged from the `q11-b-90a82000` build) |
| Tree sources (SHA-256 prefix) | `sony-a6700.c` `3053461e` (= the repository working tree at build time), `sony-a6700-cp.c` `a3ef5508`, `a6700-runctl.h` `4540505a`, patched `tcg-accel-ops-rr.c` `16b24926`, patched `icount-common.c` `2a9b7d0e`; `patch_icount_det.py` `4dc36c40` as built (the repository copy is now `0a66d931`: only the record ID in comments changed from E9461 to E9463; the C code is identical, and an already patched tree reports `already applied`), `patch_rr_resume.py` `00f2fe28` (unchanged) |
| Machine options / gates | `artifacts/a6700-boot/h28-base-opts.txt`, `gates/e9401_appfw_gates.txt` (same as E9460); eMMC base `emmc-full.img` |
| RTC | `-rtc base=2026-01-01T00:00:00,clock=vm` in every command (summary field `rtc`) |
| Run directories (git-ignored) | `artifacts/a6700-boot/det461/` (`c1`, `c2`, `l1`, `ladder-build.log`, `run_cold.sh`, `ladder.toml`); scratch ladder `ap-det461` in `snapshots/ap-det461/` (manifest identity `1339dee988a3`, `rtc` field set) |

## 3. Static search for host-time inputs [O source]

Done in the order of the brief, over `emulators/qemu-a6700` and the 11.1.4 tree (`~/qemu-a6700-build/q11.1.4/qemu-11.1.4`).

| # | Candidate | Finding |
| --- | --- | --- |
| 1 | RTC | No RTC device on either machine (above). `system/rtc.c` defaults `rtc_clock = QEMU_CLOCK_HOST`, but only RTC devices read it. The dtb has no `rng-seed`/`kaslr-seed` in `/chosen`, so `qemu_fdt_randomize_seeds` changes nothing. Not guest-visible [O-neg static]. |
| 2 | Models | Every `timer_new_ns`/`qemu_clock_get_ns` in `sony-a6700.c`, `sony-a6700-cp.c`, `a6700-*.h` and `hw/misc/a6700-ldec.c` uses QEMU_CLOCK_VIRTUAL; no `CLOCK_REALTIME`, `CLOCK_HOST`, `g_get_*time`, `gettimeofday`, `time()` or guest-random call. runctl poll/budget and timebase timers are virtual. No model needed changing. |
| 3 | Chardev / serial / QMP | `-serial file:` takes no input. In runctl mode the runner's QMP traffic is a connect, `qom-get runctl-verdict` and `quit`, all read-only. These do not change guest state by themselves, but **each one wakes the main loop at a host-timed moment**, and that feeds item 4. |
| 4 | Icount warp | **The cause.** `main_loop_wait()` calls `icount_start_warp_timer()` after every main-loop wake-up (`util/main-loop.c:603`). With `sleep=off` it adds "next virtual deadline minus now" to `qemu_icount_bias` when `all_cpu_threads_idle()` (`accel/tcg/icount-common.c:292ff`). The rr thread runs a slice with the BQL released (`tcg-accel-ops-rr.c:437-448`). A vCPU that executes WFI sets `halted` inside `cpu_exec()`, but its executed instructions reach `timers_state.qemu_icount` only later, in `icount_process_data()` (line 446). A main-loop wake-up in that window sees every vCPU idle and a stale clock. The warp then overshoots the deadline by the unaccounted instructions. Its `qemu_clock_notify()` also queues `async_run_on_cpu(first_cpu)` and kicks the current vCPU at a host-timed point (`system/cpu-timers.c:240-264`). Main-loop wake-ups come from host events: QMP, thread-pool completions of the qcow2 eMMC, and the rr thread's own `qemu_notify_event()` (rr line 380), which can be handled late under load. Expired VIRTUAL timers are **not** run by the main loop under icount (`qemu_clock_use_for_deadline`), so the warp is the only main-loop path that changes virtual time. |
| 4b | Slice limit | `icount_get_limit()` (`tcg-accel-ops-icount.c:37`) also takes QEMU_CLOCK_REALTIME deadlines (the E9432 lead). Any armed realtime timer would cut round-robin slices at host-timed instruction counts. On macOS qcow2 has no cache-clean timer (the default interval is 0 outside Linux), `-display none` has no GUI refresh timer, and monitor event throttle timers are created only for throttled events [I: none armed here; not measured]. |
| 5 | Plugins | `pc_gate_trace.c` reads `CLOCK_MONOTONIC` only for the `wall_ns=` log field; its runctl event runs in the vCPU thread. No guest-visible host time. |

## 4. Fixes

**Core patch `emulators/qemu-a6700/patch_icount_det.py`** (idempotent; needs `patch_rr_resume.py` first; anchors must be
unique; applied by `install_machine.sh` for 11.1 trees only, because 10.0 trees are frozen). It is active when
`icount_det_active()` holds: icount on, `sleep=off`, no record/replay, and `A6700_ICOUNT_MAINLOOP_WARP` not `1`.

- `icount_start_warp_timer()` returns at once, so the main loop never warps.
- `rr_wait_io_event()` warps instead, at a settled point: the BQL is held, every vCPU is idle, every slice is accounted, no
  vCPU stop is pending (`rr_any_vcpu_stopped()`), the VM is running, and the kick timer has been stopped (as upstream before
  its wait). The target is upstream's: the earliest non-external QEMU_CLOCK_VIRTUAL deadline. It then leaves the wait, and
  its own `icount_handle_deadline()` runs the due timers in the vCPU thread. With no deadline, or with the VM paused, it
  waits as before.
- `icount_get_limit()` ignores QEMU_CLOCK_REALTIME deadlines.
- **Default on [I: the old behaviour was host-time-dependent by construction]:** the outcome of the race depends on thread
  scheduling. `A6700_ICOUNT_MAINLOOP_WARP=1` restores upstream for comparison only.
- **Side effect [I]:** the stop-path guards of `a6700-runctl.h` (E9396) and `a6700-timebase.h` (E9393) existed only to keep
  the main-loop warp away from a stopping machine. They stay in place and are now redundant; the rr-thread warp checks
  `cpu->stop`/`stopped` itself.

**Runners (RTC):**

- `a6700_run`: `RTC_BASE_DEFAULT = "2026-01-01T00:00:00"`. `rtc_spec()` returns `base=<A6700_RTC_BASE or default>,clock=vm`,
  validated as `YYYY-MM-DD[THH:MM:SS]`. `--rtc-base ISO` exports `A6700_RTC_BASE` so that child runners inherit it.
  `build_qemu_cmd` passes `-rtc`, and `summary.json` records `rtc`.
- `a6700_cp_run`: the same `-rtc`, `--rtc-base` and summary field `rtc`.
- `a6700_link_harness`: `--rtc-base` is exported to both runners.
- **Identities:** `a6700_snapshot.collect_identity(rtc=...)` stores `rtc`, and `compare_identity` treats it as strict like
  `icount`. `ap_snapshot_identity` passes it, so AP rungs and the AP half of a pair are covered.
  `a6700_cosim_snapshot.pair_identity(rtc=...)` adds `rtc` to the pair identity. **Every existing rung and pair rung (no `rtc`
  field) now refuses to load**; it was stale anyway, because the QEMU SHA changes with this patch.

Tests (focused, not the full suite): `test_a6700_run` (`test_rtc_is_pinned_and_configurable`), `test_a6700_snapshot`
(`test_rtc_base_is_part_of_the_identity`), `test_a6700_cp_run`, `test_a6700_link_harness`, `test_a6700_snapshot_ladder` and
`test_a6700_cosim_snapshot` all pass: 68 + 121 tests OK, 4 skipped (real-QEMU tests).

## 5. Runs [O]

All runs were observer-free: runctl, no gdb, no HMP. Commands are in section 9.

| Run | Start | Result | Wall |
| --- | --- | --- | --- |
| `c1` | cold (`--cold` with reason) | `reached` G7 at guest 26,920,034,784 ns, icount 13,149,742,544, vcpu 0, pc `0x7f532930c8` | 51.9 s |
| `c2` | cold | identical to `c1` | 60.0 s |
| ladder `ap-det461` | `build --through appfw-G1` | `boot-uart` 595,720,400 / 145,058,138; `appfw-G1` 23,192,197,668 / 11,360,762,218 | 1.4 s + 53.5 s |
| `l1` | `--require-snapshot`, auto rung `appfw-G1` | identical to `c1`/`c2` | 8.9 s |

Before (E9460, binary `990609c7`, unpatched): cold 26,918,698,888 / 13,116,356,579 and 26,913,584,670 / 13,128,078,563 (plus a
third value); loaded 26,920,034,784 / 13,149,742,544.

## 6. Co-sim implication (C1045, static; no co-sim was run)

- **[I]** The CP machine runs in the same binary with the same rr loop under `-icount shift=1,sleep=off`, so the same race
  applies to it. In a lockstep co-sim the main loop of each machine wakes far more often than in an AP-only run: QMP sampling
  at every boundary, `cont`/`STOP` traffic, and link chardev reads. A CP that idles in WFI between boundaries is warped by
  whichever thread wins. E9393's 2/15 divergence came from the CP (the AP samples stayed equal), and the two diverging runs
  were the two slowest (host load). Both facts fit this mechanism. The patch removes it on both sides.
- **[I]** The E9431 item 4 transient (CP icount +4 at epochs 5052/5053 after a pair load) is a one-slice phase shift right
  after the resume; a host-timed warp at the first idle after `cont` can cause it. Not verified.
- **Not covered:** frame delivery on the link is relayed by the harness. In lockstep it happens between boundaries, so it is
  not a slice-level input. In `--timebase icount` or host mode it stays host-timed by design (`a6700_timebase.py`).
- **To M6a:** rebuild the pair rung on a binary that carries `patch_icount_det.py` (tree `q11.1.4b` already does; your next
  incremental build keeps it). Then check with one cold save and one loaded run whether E9393's divergence and the E9431 +4
  are gone. Pair identities now include `rtc`; old pair rungs refuse.
- **To G14:** your next incremental build of `q11.1.4` picks up the patch through `install_machine.sh`. Rebuild your ladders
  on it. AP snapshot identities now include `rtc`; old rungs refuse.

## 7. Limits

- Two cold runs and one loaded run at one target (G7). Repeatability at other events, in the CP-only runner and in co-sims is
  [U].
- The mechanism in section 3 is from source plus the before/after runs. The overshoot window was not observed directly; an
  instrumented build would perturb it (E9431 section 6). The fix removes the main-loop warp as a whole, so it does not
  depend on which wake-up source won in a given old run.
- Whether any realtime timer was armed in the old runs is [U]; the slice-limit change has no effect if none was.
- `det-b69f3fc7` is a verification binary. `bins/current` still points at `q11-a-990609c7` (unpatched). The orchestrator
  decides when to repoint it; the `ap-boot` ladder must then be rebuilt.

## 8. Repeatability and next boundary

- Next: the orchestrator decides the default binary, then the `ap-boot` ladder is rebuilt. M6a runs one co-sim pair
  save/load on a patched binary (section 6). E9460's rule "prefer loaded runs, repeat cold runs" can be relaxed for patched
  binaries once the default points at one.

## 9. Commands

```sh
# build (tree b, incremental; no ninja running)
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-11.1.4 ~/qemu-a6700-build/q11.1.4b
# cold runs (artifacts/a6700-boot/det461/run_cold.sh NAME), QBIN=~/qemu-a6700-build/bins/det-b69f3fc7/qemu-system-aarch64
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/det461/c1 --runctl \
  --cold "E9461 cold-boot determinism check (host-time inputs removed)" \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --until G7_open_screen_i --budget 60
# ladder (copy of a6700_snapshot_ladder.toml renamed ap-det461) and loaded run
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/det461/ladder.toml build --through appfw-G1
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/det461/l1 --runctl --ladder artifacts/a6700-boot/det461/ladder.toml \
  --require-snapshot --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" \
  --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt --until G7_open_screen_i --budget 60
```

After every run, `ps` showed no QEMU of this agent (pids 57210, 57518 and the ladder/`l1` QEMUs exited with their runners).
