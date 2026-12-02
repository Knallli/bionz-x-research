# E9405 - ILCE-6700 M0: the frame-loop thread blocks inside the `std::function` event handler that `presenter_controller_manager::process_event` (D1) invokes through `FUN_027cde0c`; the handler target and its wait object are not named, and 0x033f is not shown to be that wait

Date: 2026-12-02. Scope: one question, from E9404: which call does the frame-loop thread block in inside D2 (`FUN_027d20b0`) and D1 (`process_event`, `FUN_027d1584`), what does it wait on, and is that the reply to the 0x033f request (sender queue `0x81cf61d1`)? Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. The map had no entry for `0x027d1584` (`knowledge_map query`); the nearest entries were C1083 (E9404), C990 (E9356), C1041 (E9392).

## 1. Answer

1. **[O] Last gated call of the loop thread (vCPU 1):** D2 -> D1 -> `FUN_027cde28` (the slot dispatcher for event groups 0/1/5 and 3) -> `FUN_0371a9d4` ("[PROFILE][PROCESS_EVENT][START]" helper) -> **`FUN_027cde0c` at icount 13,565,001,337**, which is a 28-byte trampoline `if (*(slot+0x10)==0) std::__throw_bad_function_call(); (**(slot+0x18))(slot, event)`. This is the invocation of a registered `std::function` event handler of one presenter slot. After it nothing on this path fires: **`FUN_0371abd4` (the matching "end of handler" call) has 1 hit in total, at icount 13,529,789,900 (D1 of iteration 1)**; the second `FUN_0371a9d4`/`FUN_027cde0c` pair (icount 13,564,997,859 / 13,565,001,337) never reaches it. **The call is the `std::function` handler invoked at `0x027cde24`** (`br` inside `FUN_027cde0c`; that is also the exact PC the thread is inside).
2. **[U] Which handler and which wait object.** The handler target is stored at runtime in `slot+0x18` and is indirect; it cannot be read from Ghidra and no run produced it (section 5). No message queue, event flag or semaphore address was observed. The queue that matters (`osal_rcv_msg_tmo`/`osal_wai_sem_tmo`/`pthread_cond_timedwait` thunk hits cannot be split by thread with this plugin, section 3.3).
3. **[I] Whether it is the 0x033f reply: not supported, probably not.** The 0x033f row and its neighbours are sent by `model::sequence_boot::run_i` on thread `SeqQueueCommon` (E9392/C1041: about 50 synchronous infra calls, CP-bound senders without timeout). The three consecutive reply queues in the CP model log are `0x81cf61cd` (VDF `set_timecode`, idx 27), `0x81cf61d0` (ADF `0x0330`, idx 26) and `0x81cf61d1` (`0x033f`, idx 28) [O, model.log lines 805-811], that is, the dynamic reply ids of one sequence thread, created within a few calls. The frame-loop thread's own receive queue (the timed receive in the poll `FUN_01a0c5b0`) was not decoded; no evidence ties `0x81cf61d1` to it. Therefore E9404's reading "the loop thread blocks on the reply of that CP request" (C1083, [I]) is **weakened**: two separate facts remain, (a) the frame-loop thread stops inside a presenter handler (this record, [O]), (b) the sequence thread waits on an unmodelled CP reply (E9392/C1041 [I], model.log [O]). Whether (a) waits on state that (b) would have produced (a shared lock, a flag set by the sequence, a second CP request issued from the handler) [U].

## 2. Identities

| Item | Value |
| --- | --- |
| QEMU | `~/qemu-a6700-build/rc5/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `579a1d21a062f81b3eddfc6f09acf05bdd0877d818e35d2856eccb635118528e` (`qemu_sha256` in each `summary.json`) |
| Plugin | `artifacts/a6700-boot/plugins/rc5/libpc_gate_trace.dylib`, SHA-256 `80b10a57be2e2bd061f3eff1300cd6d3cad766117a85c0b2617d3ed99f2f8825` (`icount=on`) |
| Module | `usr_full/lib/appFw.so` SHA-256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3` (ILCE-6700 2.00); gates module-relative (ELF VA = Ghidra address - `0x100000`); base `0x7f6c5a5000` in both gate runs |
| Gate files | `artifacts/a6700-boot/gates/m0_g9_gates.txt` SHA-256 `26bdee07698ffd130837ab32ae666a2e748a796c876183397b977c5c7cba6880` (30 `C_*` callee gates, 16-byte signatures); `m0_g9b_gates.txt` `0eddb51065b08a1e42812d84dc69f3fdcc4e15facda166fda27aef86c1984887` (L/D gates of E9404, 24..32-byte `X_*` gates, osal/pthread thunks, plus the `C_*` gates that proved useful). Every signature was checked for **file-wide uniqueness in the appFw.so bytes** (count of the signature == 1); signatures that were not unique (for example `FUN_027ad788`, dup 2) were left out or lengthened. D4 of E9404 is not used |
| Machine options, eMMC | `artifacts/a6700-boot/h28-base-opts.txt` (`43c26a95...`), `emmc-full-live2.img`, fresh qcow2 overlay per run (as E9404) |
| Runs | `artifacts/a6700-boot/e9405-r1b` (gates `m0_g9`), `e9405-r2` (gates `m0_g9b`) (runctl, budget 120 s, `--idle 10`, `--scanout`); `e9405-r1` (failed start), `e9405-o1`, `e9405-o2` (observer probes, section 5); all git-ignored |

## 3. Method and results

### 3.1 Static (read-only Ghidra MCP `/appFw.so`, `get_functions`) [O for the call graph and decompile, I for roles]

- D2 `FUN_027d20b0` (`presenter_controller_manager::process_input_event`, assert strings at `cons/presenter_controller_manager.cpp:0x1fb`): loop around `FUN_01a07a28`, `FUN_01a0cfc0`, `FUN_01a06490`, `FUN_027ae5dc/6fc`, `FUN_01a05efc`, **D1 `FUN_027d1584`**, `FUN_022f62c0`. It has no sleep or wait on the path except the assert path (`usleep(100000)` + `FUN_0366ecd4`, never taken here: `usleep` thunk `0x0186b610` has 0 hits).
- D1 `FUN_027d1584` (`presenter_controller_manager::process_event`, 63 callees): per presenter slot (`plVar24` loop): `FUN_03717fe4` (log, entry) -> switch on `*param_2` (event kind): kinds 0/1/5 -> `FUN_027cde28`; kind 2 -> vfunc `+0x80` repeated; kind 3 -> vfunc `+0x88` or the `FUN_0371a9d4` / `FUN_027cde0c` / `FUN_0371abd4` triple; kind 4 -> vfunc `+0x78` -> `FUN_03718078` (log, exit). The tail also calls `osal_snd_sync_direct(0x910042, &req)` (D1 `0x027d1f8c` region): a clock read whose result `local_158` is compared with `0x62f5`/`92000`/... (the 25 ms tick), not a CP request [I, from the decompile; the message id `0x910042` target was not decoded].
- `FUN_027cde28` (3.4 KB): maps the event id (`FUN_022f62c0`, `FUN_022f6308`: group and index) to one of about 40 presenter slots and calls, in this order, `FUN_0371a9d4(profile id)` (profile START printf when enabled, then `thunk_FUN_0371c71c`), **`FUN_027cde0c(slot+8+idx*0x20, event)` (the `std::function` call)**, and `FUN_0371abd4(...)` (profile END). `FUN_027cde0c` is a pure trampoline: `if (slot[+0x10]==0) std::__throw_bad_function_call(); return (*(slot+0x18))(slot, event)` [O, decompile]. The handlers are registered at runtime, so the real callee is indirect (H24: no xref).
- Blocking primitives in appFw's own import table (thunks): `osal_rcv_msg_tmo` `0x0186b500` (24 xrefs), `osal_wai_sem_tmo` `0x0186b010` (1), `osal_snd_sync_msg` `0x0186c740` (32), `osal_snd_sync_direct` `0x0186ab60` (19), `pthread_cond_timedwait` `0x0186ae10` (1), `pthread_mutex_lock` `0x0186cbd0` (17), `usleep` `0x0186b610`. None is called from D2/D1 directly except the `osal_snd_sync_direct(0x910042)` clock read and the assert `usleep`.

### 3.2 Dynamic gate table (run `e9405-r2`; `e9405-r1b` identical on every shared gate, see 4)

Gates on the path, ordered by **last** icount (plugin counter; vCPU of first hit 1 for all of them):

| Gate | Ghidra | Hits | First icount | Last icount |
| --- | --- | --- | --- | --- |
| L3 poll post | `01a0c6e0` | 4 | 13,392,411,775 | 13,564,925,496 |
| D2 | `027d20b0` | 2 | 13,529,665,749 | 13,564,925,550 |
| `FUN_027ae5dc` / `FUN_027ae6fc` | | 8 / 4 | 13,525,174,485 / ..514 | 13,564,931,733 / ..758 |
| `FUN_01a05efc` | | 2 | 13,529,704,828 | 13,564,931,768 |
| **D1 process_event** | `027d1584` | 3 | 13,529,704,863 | 13,564,931,803 |
| `FUN_03717eac` | | 3 | 13,529,704,871 | 13,564,931,811 |
| `FUN_02de66d0` | | 3 | 13,529,727,908 | 13,564,941,099 |
| `FUN_01a06198` | | 3 | 13,529,737,571 | 13,564,942,958 |
| `FUN_01a05c38` | | 3 | 13,529,738,145 | 13,564,943,428 |
| `FUN_01a05d4c` | | 3 | 13,529,738,156 | 13,564,943,439 |
| `FUN_03717fe4` (slot loop entry log) | | 3 | 13,529,738,191 | 13,564,943,474 |
| **`FUN_027cde28`** | | 2 | 13,529,786,302 | 13,564,997,796 |
| `FUN_022f62c0` / `FUN_022f6308` (in `027cde28`) | | 2 / 4910 | 13,529,786,306 / 13,414,478,075 | 13,564,997,800 / 13,564,997,813 |
| **`FUN_0371a9d4`** (profile START) | | **2** | 13,529,786,365 | 13,564,997,859 |
| **`FUN_027cde0c`** (`std::function` call) | | **2** | 13,529,789,869 | **13,565,001,337** |
| **`FUN_0371abd4`** (profile END) | | **1** | 13,529,789,900 | **13,529,789,900** |
| `FUN_03718078` (slot loop exit log) | | 2 | 13,529,793,451 | 13,554,651,272 |

- [O] On vCPU 1, in iteration 4 of the frame loop, the gates fire in the order D2 -> D1 -> `03717eac` -> `02de66d0` -> `01a06198` -> `01a05c38` -> `01a05d4c` -> `03717fe4` -> `027cde28` -> `022f62c0`/`022f6308` -> `0371a9d4` -> `027cde0c` and then **stop**. The last gate hit of the thread is `027cde0c` at 13,565,001,337, which is 69,534 instructions after D1 entry; the guest runs to icount 15.75 G (120 s) without another hit of any D1/D2-only gate.
- [O] `0371a9d4` (2) and `027cde0c` (2) against `0371abd4` (1) and `03718078` (2, last 13,554,651,272 = iteration 3): the second handler call is entered and never completes; `03718078` also never runs for iteration 4's slot. The gate pairs close in iteration 1 and 3 and do not in iteration 4.
- [O-neg] No gate of the 63 D1 callees after `027cde0c` fires. Unique-signature gates cover only about half of the callees (the rest have shared prologues, section 3.4), so a call between `027cde0c` and the block that is not gated cannot be excluded; but the std::function call itself is entered and not left [O].
- [O] End state: all four vCPUs in `cpu_do_idle` `0xffffff8008097988`, AP 94-98 % idle polls from guest 30 s (E9404), so the thread is **blocked, not spinning** [I from the idle state: a spinning thread would keep a vCPU busy; windows 3..10 execute 152-155 M insns per 10 s, the other threads' timers].

### 3.3 Blocking-primitive thunks (shared by all threads) [O]

Last icounts: `osal_rcv_msg_tmo` 14,115,892,167 (48 hits, later than D1), `osal_wai_sem_tmo` 14,239,673,273 (771), `osal_snd_sync_msg` 14,306,604,097 (58), `osal_snd_sync_direct` 15,762,192,303 (13,010), `pthread_cond_timedwait` 15,756,288,172 (48), `pthread_mutex_lock` 15,762,186,623 (67,165), `osal_snd_msg` 15,762,189,572. They are used by many threads; the plugin records only the vCPU of the first hit and the last icount, so none of them can be attributed to the frame-loop thread. They say only that other threads keep running to the end of the budget.

### 3.4 Gates not usable [O-neg]

Signatures with `dup >= 2` in the file (shared prologues, for example `FUN_01a04e68`, `FUN_027ad788`, `FUN_03237990`) were not gated; `FUN_01a0cfc0`, `FUN_01a06490`, `FUN_01a07a28` and the `FUN_01a0520c` subtree were not gated except `01a0520c` itself (`X_01a0520c`: 2 hits, last icount 13,564,925,934, i.e. before D1 entry; it is not on the blocking path). Several `m0_g9` gates have 0 hits (`01a058e0`, `01a05960`, `01a06008`, `01a09394`, `01a0b024`, `01a43704`): those paths are not taken.

## 4. Repeatability

- `e9405-r1b` (gates `m0_g9`) and `e9405-r2` (gates `m0_g9b`) share D1, D2, L1..L6, `C_01a05efc`, `C_01a05d4c`, `C_022f62c0`, `C_022f6308`, `C_027ae5dc`, `C_027ae6fc`: first and last icount and hit counts are equal on all of them (D1 first 13,529,704,863 / last 13,564,931,803; D2 13,529,665,749 / 13,564,925,550; `022f62c0` last 13,564,997,800), and equal to E9404 for the shared L/D gates. Both runs end `budget` (exit 11) at guest 120 s, end icounts 15,753,479,504 and 15,753,680,483 (not bit-exact, as E9404 3.2). `scanout/draws.jsonl`: 1 clear draw in each. `model.log` lines 466-468 (two CMF doorbells, `draw #1`) and line 811 (the same cp-seq TRIPWIRE, ring head 28, `0x033f`, `src=0x81cf61d1`) are identical in both [O]. This is **2 runs with different gate files**, not two identical gate files; the shared-gate equality is the repeatability statement.
- First attempt `e9405-r1`: failed at start (`Property 'sony-a6700-machine.log-level' not found`: rc5 has no `log-level` property; `--log-level summary` cannot be used with rc5). The failed receipt is kept; the repeat runs use no `--log-level`, as E9404.

## 5. Observer probes and why they did not name the handler (failed receipts)

Attempt to read the std::function target with a gdbstub observer: `artifacts/a6700-boot/analysis/notes/e9405/bp_frameloop.py` (software breakpoint at `base + 0x26cde0c`, second hit, read `*(x0+0x18)`). **Observer**, never a stop claim.

- `e9405-o1` (no runctl/scanout, `build_qemu_cmd` defaults): the breakpoint never hit; the run diverged from the gate runs (CP tripwire at ring head 19, not 28) and was killed after about 25 min wall. [O-neg] The configuration is not equivalent to the runctl runs.
- `e9405-o2` (the exact command of `e9405-r2` re-pointed, no plugin, no qmp, `-gdb`, budget 40 s): the guest reached icount 14,537,876,454 at 40 s, past 13,565,001,337, and the breakpoint at `0x7f6ec72e0c` did **not** hit [O-neg]. Cause not analysed [U]: the module base without the plugin and with the gdbstub may differ from `0x7f6c5a5000` (not read back), or the gdbstub breakpoint did not catch the user-space address. The run was ended by me (SIGTERM, process group), no result.
- Owner order during this record: no more QEMU runs unless unavoidable. The two observer runs were the one unavoidable attempt and were cold (below); after they failed no further run was started.

**Why every run was cold (no `--load-snapshot`):** the AP ladder (`artifacts/a6700-boot/snapshots/ap-boot`, `appfw-G1`, `first-screen-G7b` at G7b icount 13,522,034,173) was built by another agent with QEMU `~/qemu-a6700-build/snap/...` SHA-256 `4c61eada25d3...`, not rc5 `579a1d21...`; `--load-snapshot` verifies the QEMU hash and refuses a mismatch, and the rc5 slot rule excludes the other binary. At the time of `e9405-r1b` and `e9405-r2` the ladder directory did not exist yet. No `--cold` flag exists in the runner; "cold" here means an ordinary boot from power-on.

## 6. Limits and next boundary

- [U] The handler address (`*(slot+0x18)`), the event kind/group of the 4th poll message, the presenter slot it is routed to, and the blocking primitive/object inside the handler. Static decode cannot give them (indirect, runtime registration); the gate plugin gives hit/icount only, no registers.
- [A] That every `X_`/`C_` gate hit belongs to the frame-loop thread: the first-hit vCPU is 1 for all of them and the gates are in functions only reached from D1/D2 (`027cde0c`, `0371a9d4`, `0371abd4` are also called from D1 case 3, still D1); `FUN_022f62c0`/`022f6308` are shared helpers, only their ordering next to `027cde28` is used.
- Next boundary (one measurement, owner approval for a run): a snapshot built with **rc5** at `G7b_post_open` (ladder helper, other agent's slot) so that one gdbstub observer run needs about 2 s of guest time to the 4th poll; at the second `027cde0c` hit read `x0` (slot), `*(x0+0x18)` (handler), `x1` event words, and `sp` for stack unwinding to the blocking thunk (the thunk gates of `m0_g9b` give their `x0`: queue id or semaphore). First read back the module base from `/proc/<pid>/maps` or gate the first hit of `FUN_027cde0c` to confirm `0x7f6c5a5000` is the same without the plugin. Then compare the handler's wait queue id with `0x81cf61d1`.
- Decision for the 0x033f contract is **not** changed by this record: the sequence-thread request stays reply-required and data-returning (E9356/E9362/E9407), no canned reply.

## 7. Commands

```text
# rc-acc-run.sh as E9404 (QBIN rc5, h28 opts, emmc-full-live2.img overlay per run)
sh artifacts/a6700-boot/rc-acc-run.sh e9405-r1  --gates .../m0_g9_gates.txt  --scanout --budget 120 --idle 10 --log-level summary   # failed start: rc5 has no log-level
sh artifacts/a6700-boot/rc-acc-run.sh e9405-r1b --gates artifacts/a6700-boot/gates/m0_g9_gates.txt  --scanout --budget 120 --idle 10   # exit 11 budget
sh artifacts/a6700-boot/rc-acc-run.sh e9405-r2  --gates artifacts/a6700-boot/gates/m0_g9b_gates.txt --scanout --budget 120 --idle 10   # exit 11 budget
# observers (not stop claims): PYTHONPATH=$PWD QBIN=rc5 A6700_EMMC=emmc-full-live2.img venv/bin/python artifacts/a6700-boot/analysis/notes/e9405/bp_frameloop.py artifacts/a6700-boot/e9405-o1|o2
```

Ghidra MCP (read-only, `/appFw.so`): `get_functions(0x027d20b0, 0x027d1584, 0x027cde28, 0x027cde0c, 0x0371a9d4, 0x0371abd4, 0x022f62c0, 0x022f6308, 0x01a05efc, 0x01a07a28, 0x01a05ae4, 0x01a06198, 0x01a05c38, 0x03717fe4, 0x02de66d0, decompiled_code/callees/callers)`, `find_functions(osal_, pthread_, sem_)`. Gate signatures were taken from `usr_full/lib/appFw.so` (file offset = ELF VA) with a uniqueness count. Processes: runner QEMUs ended by the runner at the budget; `o1`/`o2` QEMUs ended by SIGTERM; `ps` after the last action shows no QEMU of mine.
