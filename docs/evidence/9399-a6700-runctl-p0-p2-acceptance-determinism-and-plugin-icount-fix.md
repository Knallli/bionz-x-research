# E9399 - ILCE-6700 run controller P0-P2 acceptance on build rc5: every case identical in two runs, plugin `icount=on` abort root-caused and fixed

Date: 2026-12-02. Scope: acceptance of `RUN_TERMINATION_PLAN.md` phases P0 (determinism baseline), P1 (budget, idle) and P2 (plugin fault and target gates, UART marker) on the combined private build `rc5`, observer-free (no gdbstub, no `-S`, no HMP, no single-stepping, no `--trace-int`, no PC sampler, no klog dump). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Slot 2 only; the M1 agent's QEMU on slot 1 was never touched.

Note (2026-12-02, consolidation): the owner removed `docs/a6700-cp/RUN_TERMINATION_PLAN.md` after implementation. References to it in this record (the plan's phases and sections) are kept as written; the phases are now documented by this record (P0-P2), E9396 (P4, its section 9 replaces the plan's implementation log), E9393 (lockstep boundary) and `docs/a6700-cp/FINDINGS.md` section (e).

## 1. Identities

| Item | Value |
| --- | --- |
| QEMU (rc5 first link) | `~/qemu-a6700-build/rc5/qemu-10.0.0/build/qemu-system-aarch64` SHA-256 `6a0d1c3d7ced55e06584a999c6394a104ee48f6343ec375617af4f9fa22483e7` (fresh clone, fresh runctl patch; self-test 8/8 OK; **aborts with plugin `icount=on`, section 2**) |
| QEMU (rc5, used by every acceptance run) | same path, after the incremental `ninja` with the section 2 core fix: SHA-256 `579a1d21a062f81b3eddfc6f09acf05bdd0877d818e35d2856eccb635118528e` (recorded as `qemu_sha256` in each `summary.json`); self-test re-run 8/8 OK |
| Plugin | `artifacts/a6700-boot/plugins/rc5/libpc_gate_trace.dylib` `80b10a57be2e2bd061f3eff1300cd6d3cad766117a85c0b2617d3ed99f2f8825` (unchanged by the fix; `libcp_log_trace.dylib` `6732815d...6cd4519`) |
| Patch script | `emulators/qemu-a6700/patch_plugin_runctl.py` (step 0: refuses a tree with the old 4-argument signature; step 1: plugin-gen.c fix). Tests: `tests.test_a6700_plugin_runctl_patch` 8 OK (old-signature refusal, cpu_index fix applied once) |
| AP inputs | machine opts `artifacts/a6700-boot/h28-base-opts.txt` (E9402 baseline, `43c26a95...`) [A: E9392 records `<OPTS>` only], eMMC `emmc-full-live2.img` `155f0afe...` (fresh qcow2 overlay per run), gates `gates/e9401_appfw_gates.txt` `63261a57...` |
| CP inputs | `cp-fw/cpapp-b.bin` `61b7fe5c...`, NOR image `artifacts/tests/a6700-nor-image/nor_flash.bin`, preloads as E9398 section 6; config E backup `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin` (+ `idt_cam.bin` at `0x9139000`, tdlaif 3, camtdl 5); config D backup `analysis/cp-preload-smoke/Backup-mapB.bin` (tdlaif 1, camtdl 1, no overlay, no idt_cam). Fault gate file `gates/rc_cp_fault.txt`: `cp_fault_store abs 44c536 stop=fault` |
| Drivers | `artifacts/a6700-boot/rc-acc-run.sh` (AP), `rc-acc-cp.sh` (CP), chains `rc-acc-chain.sh`, `rc-acc-chain2.sh`; run dirs `artifacts/a6700-boot/rc-acc-*` (git-ignored) |

## 2. The plugin `icount=on` abort (E9402 item, blocked P0): root cause and fix

- [O] Reproduced on rc5 with the AP command (`a6700_run`, h28 opts, gates, `--budget 5`): QEMU `exit -6`, `arm_mmu_idx_el: code should not be reached`, UART last at 0.315 s (`rc-acc-t1`). It also aborts with a gate file holding one never-matching gate (`rc-acc-t2`), so only the plugin's inline per-vCPU counter (`qemu_plugin_register_vcpu_tb_exec_inline_per_vcpu`) is needed [O].
- [O] lldb backtrace (`rc-acc-t3/lldb.out`): `arm_mmu_idx_el(el=8)` called from `helper_rebuild_hflags_a64(env, el=8)` inside a translated TB; a valid EL is 0..3.
- [I, matches the code] Cause is a QEMU 10.0.0 core bug, not the plugin or guest: `accel/tcg/plugin-gen.c` `gen_cpu_index()` returns the **shared** `tcg_constant_i32(current_cpu->cpu_index)` whenever `CF_PARALLEL` is off (every `-icount` run, single-threaded TCG), and `gen_plugin_u64_ptr()` then runs `tcg_gen_muli_i32(cpu_index, cpu_index, entry_size)` **in place** on it. For vCPU 1 the shared constant 1 becomes 8 (entry size 8); the EL argument 1 of `rebuild_hflags` is the same constant temp and is corrupted to 8 (matches `el=8`). vCPU 0 (constant 0) is unaffected, which is why a 1-vCPU machine never shows it. The first translation of such a TB on vCPU 1 (guest 0.315 s, secondary CPU bring-up) trips it.
- Fix (core patch, `patch_plugin_runctl.py`, `apply_gen_fix`): multiply into a fresh `tcg_temp_ebb_new_i32()`; idempotent, anchor must occur once. Applied to the existing rc5 tree and rebuilt incrementally (`ninja qemu-system-aarch64`, 4 steps). After the fix the same command runs 5 guest s and ends `budget` (`rc-acc-t4`, exit 11) [O]. The earlier E9402 conclusion "scoreboard corrupts vCPU state, not analysed" is replaced by this cause (C1068 `[U]` closed by C1070).

## 3. Acceptance matrix (each case twice, rc5 `579a1d21`; compared with `a6700_verdict.same_result` and by whole `runctl.jsonl` verdict line)

Guard `--max-wall 1800` everywhere; no guard fired. `guest_ns` and `icount` are the machine values at the event; "stop" is where the vCPUs stopped.

| Case | Config | Run 1 | Run 2 | Same |
| --- | --- | --- | --- | --- |
| P0 AP gates, `--budget 60` | h28 + G1..G7b, plugin icount=on | `budget` exit 11, end guest 60.000000000 s, icount 14,828,936,016, pc `0xffffff8008097988`; 128.4 s wall | identical; 114.7 s wall | yes |
| P0 per-gate `first_icount` (plugin counter) | see 3.1 | 9/9 gates hit | identical, byte-identical GATE lines including `sig_miss` | yes |
| P1b AP `--budget 8` | h28, no gates | `budget` exit 11, guest 8.0 s, icount 3,931,701,424, pc `0xffffff8008097988` | identical | yes |
| P2b AP `--until G7_open_screen_i` | h28 + gates, `--budget 90` | `reached` exit 0, event `G7_open_screen_i` guest 27,096,975,600 ns, icount 13,389,401,958, vcpu 1, pc `0x7f6ec760c8`, plugin_icount 13,392,581,915; stop at 27,096,975,656 ns, icount 13,389,401,986 (28 insns after event = rest of the TB) | identical | yes |
| P2c AP `--stop-on-uart "Brought up 4 CPUs"` | h28, `--budget 60` (line is in `m0g-1/uart0.log` at kernel time 0.595 s) | `reached` exit 0, event `uart-stop` guest 595,767,566 ns, icount 297,883,783, vcpu 0, pc `0xffffff80082f4ad4`; stop at icount 297,883,783 (0 after) | identical | yes |
| P1a CP config E, default idle (5 s window), `--budget 300` | standalone CP, `-icount shift=1,sleep=off` | `idle` exit 10, event `idle-window` guest 10,020,000,000 ns, icount 934,956,119, vcpu 0; all four vCPUs halted at `0x005E94F8` (LR `0x005E94F4`), stop icount 934,956,119 (0 after); 1.8 s wall | identical | yes |
| P2a CP config D, `--fault-on cp_fault_store` | standalone CP + `abs 44c536 stop=fault` | `fault` exit 20, event `cp_fault_store` guest 6,749,710,712 ns, icount 909,457,482, vcpu 2, pc `0x0044C536`, plugin_icount 910,223,058; stop at guest 6,749,710,710 ns, icount 909,457,481; 1.6 s wall | identical | yes |

### 3.1 P0 per-gate first events (plugin counter, equal in both runs)

| Gate | hits | vCPU | first_icount |
| --- | --- | --- | --- |
| G1 frame loop | 1 | 1 | 11,589,964,093 |
| G2 msg poll | 4 | 0 | 13,392,392,752 (last 13,564,907,912) |
| G3 first screen req | 1 | 1 | 13,392,581,303 |
| G7 open_screen_i | 1 | 1 | 13,392,581,915 |
| G4 open_screen_ii | 1 | 1 | 13,392,581,995 |
| G5 controller ctor | 1 | 1 | 13,392,582,041 |
| G6 boot presenter | 1 | 1 | 13,469,495,096 |
| G6b create_screen | 1 | 1 | 13,519,526,734 |
| G7b post open | 1 | 1 | 13,525,250,579 |

Hit order G1, G2, G3, G7, G4, G5, G6, G6b, G7b as E9402; base `0x7f6c5a5000` (one base, 0 changes; differs from E9402's `0x7f380e3000`: the appFw base moves per boot/binary load, so only the module-relative gate is stable [O]). `sig_miss` G2 5, G3 19, G6 167,123, others 0, equal in both runs. [O] The plugin counter G7 `13,392,581,915` equals the P2b event's `plugin_icount`; the machine event icount (`13,389,401,958`) is 3.18 M lower, the known drift of the plugin's own counter against the machine count (aborted TBs re-executed after an I/O recompile, section 6 of the plan) [O]; use the machine value as the stop claim and the plugin value only for gate-to-gate ordering.

## 4. Determinism verdict (P0 question)

- [O] **All seven pairs are identical**: verdict, event name, `guest_ns`, `icount`, `plugin_icount`, vCPU, pc, end icount, stop icount, waiting PCs, and for P1a the per-window stats. No nondeterminism source was found in this matrix: AP boot to G7b (13.4 G instructions, 4 vCPUs), AP budget end, UART marker, CP idle and CP fault, with the plugin and the runctl poll timer active, are repeatable at TB granularity on one host. Wall time differs (128.4 s vs 114.7 s for P0) and is not part of the result.
- [I] Under `-icount shift=1,sleep=off` with a single round-robin TCG thread and no host-time input (no HMP, no gdb, link bridge not used, `a6700_cp_peer_tick` not exercised because the AP runs here have no `--cp-link`), virtual time is a function of executed instructions only. [U] Not covered: runs with the link bridge (P3), a different host load profile than the two runs here (both ran alone on slot 2 while the M1 agent used slot 1), other hosts (Linux, Windows) and long budgets. The AP cases ran at most 60 to 90 guest seconds.
- [O] Control for the instrumentation: the same boot without plugin is not compared here (E9402 `m0g-ctl` ran without runctl); runctl and plugin timing baselines are new, as the plan says.

## 5. Calibrated idle thresholds (P1a, config E, 5 s windows, 10 ms polls, `runctl.jsonl`)

| Window | polls | idle polls | idle ratio | instructions | ratio_ok (>=95 %) | insns_ok (<50 M) |
| --- | --- | --- | --- | --- | --- | --- |
| 0 (0.01-5.01 s, boot) | 501 | 328 | 65.5 % | 892,059,376 | no | no |
| 1 (5.02-10.02 s, idle) | 501 | 499 | 99.6 % | 37,821,786 | yes | yes |

- [O] Idle rate in the idle window is 7.6 M insns per guest second (tick handlers on 4 vCPUs); the boot window is 23.6x higher; the idle ratio has a 34 point gap (65.5 % vs 99.6 %).
- Proposal [I, one configuration, two windows]: keep `runctl-idle-ratio` 95 (gap 34 points, margin 4.6 points below the observed 99.6 %); raise `runctl-idle-max-insns` from 50 M to **100 M per 5 s window** (20 M per guest second): the observed idle window is 37.8 M (the 50 M default leaves only 32 % headroom, a second periodic task would flip it to `budget`), the busy window 892 M is 8.9x above 100 M. Keep the 5 s window. Not adopted in code; the values are tuning values [A] until config D/other firmware windows or a snapshot-restored run give more data. Also record that `idle` fires at the first window that passes, so minimum idle verdict time is two windows (window 0 is always the boot).
- [O] Waiting PCs at idle: all four vCPUs halted at `0x005E94F8` (the OS idle WFI, LR `0x005E94F4`), consistent with E9398/C1066 sampler data (observer) without any sampler. The `hot_pcs` list at the decision names the two busiest windows' PCs (`0x60EE70`, `0x60F058`, `0x5DBDD8..E8`), polls 81 and 34 max [O].

## 6. Exact-stop checks

- [O] Plugin target (AP P2b): the stop lands after the rest of the event TB, `insns_after_event 28`, identical in both runs; event icount is the exact count through the gate instruction (machine count minus `tail_insns`, plan section 6).
- [O] UART marker (P2c): stop icount equals event icount, `insns_after_event 0`; pc = the store instruction of the newline.
- [O] Fault gate on the NULL store (P2a): the vCPU does not run on after the event. The faulting `str` at `0x0044C536` is aborted by the data abort (DFAR 0, E9397): the stop state is the abort vector, vCPU 2 `pc 0x00128190`, `LR_abt 0x0044C53E` = fault PC + 8 (AArch32 rule, [I] as in E9397), the other three vCPUs halted at `0x5E94F8`. `stop_icount` 909,457,481 is one below the event icount 909,457,482 and `insns_after_event` is `-1`: the event counts the gate instruction (counted at TB start), but the aborted store is not retired, so the stop is exact at the abort entry. [O] The CP gate on an AArch32 `abs` address works (even address rounded as documented), as plan 3.2 assumed [I].
- [O-neg] The runner stdout line `stop write addr=0xf3a2f804 size=4 pc=0x0054017c` / `0xf3410158 ... 0x0076ca86` printed with the verdict is the first-UNMAPPED record of the `mmio-stop off` catch-all (E9397/E9398 wording), not the stop cause.
- [U] Not exercised: `refused` verdict (CP `UNMAPPED` with `mmio-stop on` and runctl), WFE budget, snapshot load, link harness.

## 7. Failed and superseded receipts (kept)

- `rc-acc-t1`, `rc-acc-t2`, `rc-acc-t3` (abort reproduction and lldb), `rc-acc-t4` (post-fix smoke) under `artifacts/a6700-boot/`.
- `failed-rc-acc-cp-relpath/`: CP configs launched with repository-relative input paths; QEMU exited 1 at 0.3 s (`cannot read artifacts/tests/a6700-nor-image/nor_flash.bin`, runner verdict `error`, exit 2), no guest ran. Cause [I]: the relative path reaches QEMU unresolved (same pitfall as E9397 `m2-d`); the runner's cwd handling was not read. Absolute paths were used afterwards. Fixing that is open (section 8).
- First rc5 link (`6a0d1c3d`) passed the self-test but is superseded by `579a1d21` for the acceptance runs.

## 8. Open issues

1. `a6700_cp_run` should absolutize `--cp-ospi-flash`, `--preload` and backup paths (or fail early with the path) instead of a delayed QEMU error.
2. Idle thresholds above are calibrated from one CP configuration; a second firmware state (config D after the abort is not idle) and the AP idle case are not measured.
3. The core patch (cpu_index temp) is needed for any 4-vCPU `-icount` plugin with an inline per-vCPU op; it must stay in `patch_plugin_runctl.py` (and upstream QEMU 10.0.0 is affected). An unpatched QEMU still aborts with plugin `icount=on`; `pc_gate_trace` should warn or use a per-TB callback counter when `qemu_plugin_runctl_event` is not available [I, not implemented].
4. P3 (link harness verdicts), P4 (snapshots), `refused` and WFE-budget acceptance remain.
5. Determinism beyond 90 guest seconds and under host load was not tested.

## 9. Commands

```text
# build (fresh clone, shared tree only read):
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc5      # QBIN 6a0d1c3d..., plugins/rc5/
python3 emulators/qemu-a6700/patch_plugin_runctl.py ~/qemu-a6700-build/rc5/qemu-10.0.0            # plugin-gen.c fix
(cd ~/qemu-a6700-build/rc5/qemu-10.0.0/build && ninja qemu-system-aarch64)                          # QBIN 579a1d21...
A6700_QEMU_TESTS=1 A6700_RUNCTL_QBIN=<QBIN> A6700_RUNCTL_PLUGIN=<plugins/rc5/libpc_gate_trace.dylib> \
  venv/bin/python -m unittest tests.qemu_integration.test_a6700_runctl_selftest                     # 8 OK, both links
# AP (rc-acc-run.sh: QBIN, A6700_EMMC=<abs emmc-full-live2.img>, --machine-opts "$(cat h28-base-opts.txt)", --max-wall 1800):
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/rc-acc-p0-N   --gates gates/e9401_appfw_gates.txt --budget 60
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/rc-acc-p1b-N  --budget 8
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/rc-acc-p2c-N  --stop-on-uart "Brought up 4 CPUs" --budget 60
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/rc-acc-p2b-N  --gates gates/e9401_appfw_gates.txt --until G7_open_screen_i --budget 90
# CP (rc-acc-cp.sh, absolute paths, common flags of E9398 section 6 minus --trace-int/--cp-pc-sample/--dump-*, --max-wall 1800):
venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/rc-acc-p1a-N <config E flags> --budget 300
venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/rc-acc-p2a-N <config D flags> --gates gates/rc_cp_fault.txt --fault-on cp_fault_store --budget 300
```
