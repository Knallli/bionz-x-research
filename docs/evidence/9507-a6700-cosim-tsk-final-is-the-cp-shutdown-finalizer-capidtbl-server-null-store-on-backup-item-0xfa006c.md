# E9507 - ILCE-6700 co-sim: tsk_final is the CP shutdown finalizer and is not on the boot path; E9465's phase-task stop was the GPE init, and with `cp-gpe=sync` the capidtbl server task 0xE5 starts, then data-aborts at `0x5816d2` because Backup item `0x00FA006C` ([A] overlay value `0x5_00000000`) is used both as a physical address (CAM_INIT) and, by its low word, as a CP virtual address (capidtbl server)

Date: 2026-12-02. Host: Windows PC, QEMU in WSL Debian, run directories on ext4 `~/a6700-runs/e9507-*`. Scope: the E9465 follow-up "why does `tsk_final` not run, and what does the CP wait for after the GPE init (E9503)". Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Static work is read-only (Ghidra 8091 `/cpapp-b.bin`, nothing renamed or saved; Capstone). No C source change, no build, no camera, no USB.

## 0. Answer

| Question | Answer |
| --- | --- |
| Why does `tsk_final` (`0x15373c`) not run? | **It is not a boot step; it runs only at system finalize (shutdown).** [O static] It is entry 0 of the 5-entry **UFI** ("User Finalize") routine table at `0xE91578` (stride 0x14; count `[0xE915DC] = 5`; entries `0x15373D`, `0x551D0D`, `0xBD3133`, `0xBD1CCD`, `0xBCF32D`), launched by `0x628A78` -> `0x628478(table, names, count, "UFI B"/"UFI E")`. `0x628A78` is called only from `0x6283A0` (`bl 0x628294; bl 0x628A78; b 0x627F20`), the entry of the four per-CPU tasks **0x109..0x10C** (static records `0xE90A34 + k*0x28`, prio 0). `0x628294` (string `system_exit_wait`) is `wai_flg(0x55, 1, TWF_ORW)` (`0x5DDBD4`), then prints "Start User Finalize". [O live, both runs] tasks 0x109..0x10C are all in state `0x2A` (flag wait) on control block `0x01A74AE8` (= flag `0x55`), pattern 1, mode 1. No direct `set_flg(0x55, ...)` (`0x5DD6B4` with `r0 = 0x55`) exists in ARM or Thumb code [O-neg static]; its producer is [U] (by the string, the system-exit path [I]). Its counterpart **UIN** table `0xE915F4` (count `[0xE9170C] = 14`) is launched from `0x6283B4` (tasks 0x10D..0x110); its last entry is `tsk_init` (`0x153355`) - the E9223 "14 UIN init routines". |
| Then who waits on `0x00BF04EE`? | **`tsk_init`, not the boot phase task.** [O static] The only caller of `0x66ddf2` (which creates `0x00BF04EF`/`0x00BF04EE` and waits on `0x00BF04EE` twice) is `0x153598` inside `tsk_init`. [O receipts] In E9465 `e9465-r3` gate `L1_140` (`0x66de60`, inside `0x66ddf2`) hit on **vCPU 0 at seq 410, before `phase_task` (seq 411, vCPU 1)**; in this run `e9507-g1` the same ordering (`L1_140` seq 410 vCPU 0; `phase_task` seq 411 vCPU 1). The second `0x00BF04EE` wait is the by-design park of `tsk_init` until finalize [I], so `tsk_final` is never needed during boot. **This corrects E9465 (C8656):** the "phase task stops on its second wait for `0x00BF04EE`" attribution came from reading the list-1 gate names out of sequence. |
| Where did the phase task really stop in E9465? | [O receipt `e9465-r3/cp/pc_gates.log`] its last list-1 return gate is `L1_086` (`0x66dbf4`, return of `0x6700AC`); `L1_087` (return of **`0xBD7492`**, the CP GPE init called at `0x66dbf4`) has 0 hits. That is the E9495 C-FIFO free-count hot loop (`0xBD7C3C`, vCPU 1), the boundary that E9502/E9503 later closed with `cp-gpe=fifo`/`sync`. |
| What does the CP do after the GPE init with `cp-gpe=sync`? | [O `e9507-g1`, gates] phase task 0x10 completes list 1 (`ph_r_list1` icount 172.84 M) and list 2 (`list2_entry`, `list2_acttsk_e5_r` 172.90 M, `ph_r_list2` 173.12 M) and goes dormant (TCB `0x01A6CD2C` state `0x00`; this is E9503's "state 0x00" task: it is the phase task, entry `0x670172`, prio 4, finished). Task **0xE5** (`capsrv_entry 0x5814f4`, 173.51 M) sends cmd 0x1000 to the CP `0x9004015E` server and gets the reply at 234.96 M (`capsrv_r_1000`), sends cmd 0x1001 (`capsrv_r_1001` 236.25 M) and enters its init path (`capsrv_init 0x5816c2`). |
| New stop (evidenced) | **CP data abort in task 0xE5 at `0x005816d2` (`strd r0, r1, [r5]`, r5 = 0) at guest 5.42 s** (CP icount 273.7 M, epoch 5422); the exception monitor parks the other three cores (`em_exc_hdl 0x625528` = "Exception detected from other core", hits 3; park loop `0x62556c`). [O live HMP, `e9507-g1` and `e9507-obs`] CPUs 0..2 `PC 0x00625570` svc32; CPU 3 abt32 in the monitor (`PC 0x005FB4xx`, `LR 0x005F4EF4`); abort frame at `0x01B24FB4`: `r0..r12 = 0x400, 0x3FF, 1, 8, 0, 0, 0x02F90016, 0x02CE0FF8, 0x02CEAE80, 0x40000000, 0x92850750, 0x00F00000, 0x00FCD9FD`, `sp 0x02CE0F68`, `lr 0x0055A0F5`, `pc 0x005816D2`. |
| Why r5 = 0 | [O static + live stack] `r5 = 0x5F278C(out[0])` (`0x581522`), where `out = {[sp+0x30], [sp+0x34]}` is the cmd-0x1000 reply payload copied by `0xBDFB16` (`0xBDFBE4`: reply `+8/+0xC`). Live: `[0x02CE0F98] = 0x00000000`, `[0x02CE0F9C] = 0x00000005`. `0x5F278C(va)` returns `va` only when the page walk `0x605A10` succeeds and bit 2 is clear, else 0, so `va = 0` gives 0 and the `strd` writes to address 0. The payload comes from the `0x9004015E` server (`0x44C58C`, case 0x1000 at `0x44C622`), which forwards the `0xD00F` answer built by `0xAC5708` -> `0xAC7B9A`: `FUN_00BCCEDA(0x00FA006C)` = **Backup item `0x00FA006C`** as `{lo, hi}` (Ghidra shows the id as a string pointer `0x00FA006C`; the bytes are `movs r0,#0x6c; movt r0,#0xfa` at `0xAC43DA`). The run's Backup (caminit overlay, E9300/E9397 [A]) holds `00 00 00 00 05 00 00 00` = `0x5_00000000` [O `a6700_cp_backup_overlay check`]. |
| The input contract | [O static] CAM_INIT `FUN_0044C4D0` treats the item as a **64-bit physical address** and translates it with the window rows at `0x00CD0960` (`{phys, va, -, size}`: `0x5_00000000 -> 0x80000000` size `0x7E000000`; `0x8_00000000 -> 0` size `0x80000000`; `0xFE000000 -> 0xFE000000` and `0xFE800000 -> 0xFE800000`, size `0x500000`), then stores `0x400` at the result. The capidtbl server uses **only the low word as a CP VA** and writes the same header (`0x400, 0x3FF, 0x3FF, 0x3FF`) there. **Both consumers agree only if the value lies in row 1 (`0x8_xxxxxxxx`, VA = low word) or rows 2/3 (identity)** [I]. The [A] overlay value `0x5_00000000` (row 0) satisfies CAM_INIT and fails the capidtbl server; it is therefore falsified as the retail value [I]. The real value of the item is [U] (map A has none; E9297 Q1). |
| AP | [O `e9507-g1`, 40 s] G1 hit; **`MPR_Init_entry` and every `mpr::capidtbl` gate 0 hits; G2 0 hits.** With the CP dead from 5.42 s on, the AP does not reach `mpr::Init` at all (E9465 reached it at ~28 s with a live CP). The AP is a downstream victim of the CP abort here, not a separate boundary. |
| Pass criterion | **Not met.** Next boundary (evidenced, observer-free): CP task 0xE5 NULL store at `0x005816d2` caused by Backup item `0x00FA006C` = `[A] 0x5_00000000`; the missing fact is the retail payload of item `0x00FA006C` (or another Backup source for it). |

## 1. CP RTOS layout used for the survey [O static unless labelled]

- `act_tsk` `0x005E2A60` (ARM): id range `1..[0x00E91750]` (`0x118`); TCB pointer `[0x01A7A458 + id*4]`; id 0 = current task via the per-CPU block `[0x01A79E3C + cpu*4]` (`+0x40` = in-ISR/dispatch-disabled word). State byte `+0x0C == 0` (dormant) -> start: `0x005DC60C` sets `+0x18 = stack base + size`, `+0x1C = 0x005E9544` (task start trampoline), `+0x0C = 1`, then links the TCB into the queue `[+0x14] + 0x60 + prio*8` and sets the two-level u16 bitmaps (`+0x14`, `+0x16 + group*2`) of that block; otherwise `+0x0F |= 1` (queued activation, `E_QOVR` if already set).
- `0x005DC6C0` (pick next): highest-priority non-empty queue via the bitmaps (lower number = higher priority).
- TCB fields: `+0x00/+0x04` links, `+0x08` static record (record `+0x08` entry|1, `+0x0C` base priority, `+0x10` stack size, `+0x14` stack base; table base `0xE90494`, stride `0x28`, record(id) = `0xE90494 + (id - 0xE5)*0x28`), `+0x0C` state, `+0x0E` current priority, `+0x14` the per-CPU block the task is bound to (`0x01A6A3A8`, `0x01A6AC20`, `0x01A6B498`, `0x01A6BD10` for CPUs 0..3), `+0x18` saved SP, `+0x1C` saved PC, `+0x44` wait object, `+0x48` wait pattern, `+0x4C` wait mode. State codes: `0x00` dormant, `0x01` ready/running, `0x2A` event-flag wait (E9502); `0x0A`, `0x12`, `0x5A` are other wait kinds [U names].

## 2. CP task survey [O live, read-only HMP `x`]

`artifacts/a6700-boot/analysis/notes/e9507/cpq_tasks.py` over a second CP QMP socket. Receipts copied to `notes/e9507/obs.tasks.epoch6526.txt` (`e9507-obs`, lockstep pause at epoch 6526) and `notes/e9507/g1.tasks.epoch35314.txt` (`e9507-g1`, epoch 35314); both show the same state histogram:

| State | Count | Notes |
| --- | --- | --- |
| `0x00` dormant | 45 | incl. phase task 0x10 (finished both boot lists) |
| `0x01` ready/running | 9 | incl. 0xE5 (capsrv, CPU 3, the aborting task), 0x116 (per-CPU kernel task `0x5FA384` on CPU 3) and four never-dispatched `0xB277DC` workers (saved PC `0x005E9544`) |
| `0x0A` | 141 | queue/message waits [I]: incl. UIN tasks 0x10D..0x110 (`0x6283B4`) and the `0x5F609C` per-CPU tasks |
| `0x2A` flag wait | 21 | incl. UFI tasks 0x109..0x10C on flag `0x55` (`system_exit_wait`) |
| `0x5A` | 61 | [U] (sleep/delay kind [I]) |
| `0x12` | 3 | per-CPU kernel tasks 0x113..0x115 (`0x5FA384`) |

`tsk_init` (`0x153354`) and `tsk_final` (`0x15373c`) are not task entries; they are routines of the UIN/UFI tables run by the per-CPU tasks `0x6283B4`/`0x6283A0` [O]. All 280 TCB pointers are non-null.

## 3. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| Binary | `~/qemu-a6700-build/bins/cpgpe-sync-e943e155/qemu-system-aarch64`, SHA-256 `e943e155f1a37ce07b7537350f27b981765518d2d44f2864c272bd29696f0b29` (E9503; carries the E9465 pull split and `cp-gpe`; harness teardown E9500 in the Python tooling). No new binary, no build |
| Plugin (g1 only) | `artifacts/a6700-boot/plugins/cpgpe-sync-e943e155/libpc_gate_trace.so` `8d64b391...` |
| CP image | `cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; CP address = file offset + `0x108000` |
| Backup [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld.bin` `1390c6f8dd5f5b97ee4c67d446421682f9f1cb5207a692a2c3c43adccbcf374e` (item `0xFA6C` record off24 `0x6DBB4`, payload `00 00 00 00 05 00 00 00`) |
| Gates (g1) | CP `gates/e9465_cp_gates_r4.txt` `f0470163...`, AP `gates/e9465_ap_gates.txt` `18762e30...` (unchanged E9465 lists) |
| Launcher | `artifacts/a6700-boot/analysis/notes/e9507/cosim.sh` (`5bf0f8af...`): the E9465 `r4` option set (AP `...,cp-link-serve-pull-split=on,ldec=on`; CP Backup, `--mmio-stop off`, CAMTDL 5, TDLAIF 3, OSPI model + flash, DRAM window, `idt_cam` preload, bell-out, peer pull, `cp-link-peer-pull-split=on`) plus `-machine cp-gpe=sync`; `GATES=1` adds the gate lists, `SAMPLE=1` a second CP QMP socket |
| Helpers | `notes/e9507/cpq_tasks.py` (task survey), `cpq_hmp.py` (HMP `info registers`/`x`), `movwt_scan.py` (Thumb + ARM movw/movt + literal scan), `imm16_scan.py`, `setflg_scan.py`, `armdis.py`; all read-only, none sends stop/cont/write/breakpoint |
| Pair rung | none created (gate lists are part of the pair identity; every run cold with a reason) |

## 4. Runs [O] (lockstep, quantum 1 ms, cold)

| Run | Observer | Budget | Verdict | Receipts |
| --- | --- | --- | --- | --- |
| `e9507-g1` | pc_gate_trace on both sides + read-only CP QMP (HMP reads at epochs ~7 k..35 k) | 40 s | budget, 39999 epochs, harness pass 12/12 checks; 13.7 min wall | `harness.json` `bded1f49...`, `cp/pc_gates.log` `39364c41...`, `ap/pc_gates.log` `353988fb...`, `cp/stderr.log` `06eeea60...`, `ap/uart0.log` `2a488c84...` |
| `e9507-of` | **none** (no plugin, no extra QMP; E9211 stop claim) | 7 s | budget, 6999 epochs, 48.3 s | `harness.json` `e757c4ef...`, `cp/stderr.log` `0e302b02...` |
| `e9507-obs` | read-only CP QMP only: task survey at the first pause >= epoch 6500 (got 6526), `info registers` x4, abort frame `x` | 7 s | budget, 6999 epochs | `harness.json` `e097c0bd...`; `notes/e9507/obs.*` |

`e9507-of` and `e9507-obs` are byte-identical in CP `runctl.jsonl` (`31172bd8...`), `timebase-samples.jsonl` (`b246f325...`), AP `uart0.log` (`d2592c0c...`), AP `runctl.jsonl` (`7ea61294...`) and CP `stderr.log` with the run name normalised (`76dbe31b...`): the QMP reads did not change the guest, so the `obs` register/memory reads describe the observer-free run (same method as E9503). The abort frame in `obs` is word-identical to `g1`. After the runs `pgrep` showed no `e9507` QEMU or harness process (another agent's `e9505` QEMU was running and was not touched).

## 5. Limits

- The `0x9004015E` server's case-0x1000 flow (`0x44C622` -> dynamic id `0x559CB0(0x2A, 5, ...)` -> `0xD00F` request -> wait -> forward) is decoded from Capstone; the hop that runs `0xAC5708` (which task receives the `0xD00F` request) is not gated [I from the code path and the matching payload `{0, 5}`].
- The producer of flag `0x55` is [U]; "finalize = shutdown" is [I] from the strings `system_exit_wait` / `Start User Finalize` and the UIN/UFI symmetry.
- CP state codes other than `0x00`/`0x01`/`0x2A` are not named [U]; the survey reports them raw.
- One observer-free run for the stop; the gated run reached the same abort (same frame), so repeatability is 3/3 configurations, 1 run each.
- The AP did not reach `mpr::Init`, so the AP side of E9465 (op 1 / `0x8285074F`) was not re-exercised with a live capsrv.

## 6. Next boundary

1. **Backup item `0x00FA006C`**: obtain the retail payload (map A of a real Backup, or another identity-matched source) and check it against both consumers (row 1 `0x8_xxxxxxxx` or rows 2/3). Only then rerun this configuration; any chosen value without a source is an `[A]` PROBE and must be labelled as such. With a consistent value, the next steps are capsrv init (`0xBCCDCA` reads of `0x02F90017`/`0x02F90019`, cmd 0x1002), `rcv(0x92850750)`, the op-1 reply to `0x8285074F`, then G2.
2. Retire `tsk_final` as a boot gate: it belongs to shutdown; the `0x00BF04EE` wait at `0x66de66` is `tsk_init`'s park.

## 7. Commands

```text
python -m tools.research.knowledge_map query tsk_final | 0x01A6CD2C | 0x00FA006C
mcp ghidra-cp force_decompile /cpapp-b.bin 0x5E2A60 0x5DBD58 0x5DC60C 0x5DC6C0 0x625528 0x5F278C 0x559CB0 0xAC5724 0xBCCEDA   # read-only
python -m tools.research.a6700_disasm disasm cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch thumb --addr <0x66de00|0x66dbdc|0x5814f4|0x5816c2|0xbdfb16|0xbdfbb0|0x44c580|0x44c984|0xac7ba0|0xac43d4>
python -m tools.research.a6700_disasm xrefs cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch <thumb|arm> --max-bytes 0x2000000 <0x66ddf2|0xac7b9a|0x628a78|0x6283a0>
python notes/e9507/movwt_scan.py cp-fw/cpapp-b.bin 0x108000 0xE91480 0xE91760     # ARM refs 0x628A84.., 0x628428..
python notes/e9507/armdis.py cp-fw/cpapp-b.bin 0x108000 0x628294 0x628340
python notes/e9507/setflg_scan.py cp-fw/cpapp-b.bin 0x108000 0x5dd6b4 0x55        # no hit
python -m tools.research.a6700_cp_backup_overlay check analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld.bin
GATES=1 SAMPLE=1 notes/e9507/cosim.sh g1 40 --cold "E9507 tsk_final gates with cp-gpe=sync (gate list is part of the pair identity)"
notes/e9507/cosim.sh of 7 --cold "E9507 observer-free stop claim (E9211): no gates, no plugins, no second QMP"
SAMPLE=1 notes/e9507/cosim.sh obs 7 --cold "E9507 read-only QMP twin of e9507-of"   # + cpq_tasks.py SOCK OUT --min-epoch 6500, cpq_hmp.py
```
