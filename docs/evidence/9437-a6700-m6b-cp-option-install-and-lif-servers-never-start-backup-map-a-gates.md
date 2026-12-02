# E9437 - ILCE-6700 co-sim M6b: the CP servers for request A (OptionInstall `0x590498`) and cmd 4 (LIF `0x400AA4`) never start; LIF is gated by Backup item `0x01250003`, which exists only in map B; OptionInstall is started from the boot phase task (`tsk_init` step `0xE0` -> task `0x10` -> `0x670172` -> `0x66D87E` -> `0x58CA84` -> `0xBFD6EE` `act_tsk(0xF7)`)

Date: 2026-12-02. Scope: M6 cycle 2 (one co-sim run plus static decode). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follows E9424 (cycle 1). Claims C1195-C1197.

## 0. Answer

| Question | Answer |
| --- | --- |
| Why no reply to request A / cmd 4 (E9424)? | **Neither server task ever runs [O-neg].** Run `m6b-r1` (E9424 recipe, binary `m6b-058fe5f1`, CP gates on both servers): `opt_task_entry 0x590498`, `opt_rcv_ret`, `opt_reqA`, `opt_alloc_ret`, `opt_send_ret`, `lif_task_entry 0x400AA4`, `lif_rcv_ret`, `lif_handler`, `lif_reply` all 0 hits to guest 40 s; `alloc_slow 0x557A30` 0 hits (the allocation hypothesis of E9424 is refuted). The bodies still arrive: 55/55 pulls, 0 aborts, `cp_rx_after_pull 0x55F77E` 55 hits [O]. The messages wait in their local queues (`0x0964`, `0x03D0`) with no receiver [I, E9425 section 2.1]. |
| LIF server start condition | **[O static]** `0x400CC0..0x400D62`: `0xBCCC92(0x01250003, &b)` reads Backup group `0x125` index 3; byte 1 -> `[0x010D6AE4] = 1`, byte 2 -> 2, else unchanged; `0x400D5A cmp [0x010D6AE4], #1; bne` skips `0x400D62 bl 0xA7A964`, which starts three tasks through `0xB27816(desc)` (descriptors `0x0194FEBC`, `0x0194FEDC`, `0x0194FEFC`; the last one is built by `0xA7ACC0..0xA7AD2C`: entry `0x400AA5`, prio `0x6D`; `lif_desc_build 0xA7AD06` hit once in `m6b-r1`). The cmd-4 handler tests the same word `[0x010D6AE4] == 1` (E9425 row 11). |
| Value of item `0x01250003` | **Absent in map A, `0x01` in map B [O]** (BK4 layout of E9219/E9233: directory at block `+0x100`, `{u16 count, u32 first}`; records at `+0x1432`, 6 bytes `{u16 tag, u24 off, u8 type}`; payload at block base + off). Block 0 (map A, file `0x0`) group `0x125`: count 0. Block 1 (map B, file `0xE4000`) group `0x125`: count 12, index 3 = record at file `0x1121AA`, type 1, payload `0x01`. Same in the stock `Backup.bin` and the config-E overlay. E9233: no CP code selects a block, so which block is map A is an input question [A]. |
| OptionInstall start chain | **[O static]** `0xBFD6EE` (OptionInstall init) calls `0x5E2A60(0xF7)` (`act_tsk`, strings `[AVINIT] ... act_tsk(%x) os_rtn = %d`); task `0xF7` is the static task-table entry with function `0x590499` (table of `0x28`-byte records around `0xE8E0EC..0xE90CAC`, id `0xF7` at entry word `0xE9076C`). `0xBFD6EE` is called only from `0x58CACE` in `0x58CA84` ("Front resource" init list), called only from `0x66D90E` in the boot list `0x66D87E` (milestone logger `0x6700AC` before each step), called only from `0x670188` in `0x670172`, the body of static task `0x10` (entry word `0xE8E354`), activated only by `0x1A1830` (`act_tsk(0x10)`), called only from `tsk_init` (`USER_TSK_INIT2` `0x153354`, E9238) at step id `0xE0` (`0x15358A`), after steps `0xC0` (`0xBFE328`) and `0xD0` (`0xB06B64`). Whether `m6b-r1` reached step `0xE0` was not gated in this run [U]; cycle 3 gates it. |
| CP state | all four cores sampled in the idle loop `0x5E94F8` in `m6a-r1` (E9424), so the CP secondaries are released in the lockstep co-sim [O]; every task is blocked [I]. |

## 1. Inputs and run [O]

| Item | Identity |
| --- | --- |
| Build | incremental `rc2`; adds the AP serve-pull table to the E9413 pair snapshot (blob `a6700-serve-pull`, only with `cp-link-snap`); frozen `bins/m6b-058fe5f1` SHA-256 `058fe5f1b49255d984be699e8557904d34e631110fb6eb65b1e15a8589db035d`; plugins `plugins/m6b-058fe5f1/` (`libpc_gate_trace` `0cb1809a...`) |
| CP gates | `gates/m6b_cp_gates.txt` `030b4349...` (E9424 set + both servers, `osal_snd_msg 0x558AC4`, `alloc_slow 0x557A30`, `adam_ev_rcv_ret 0x15DEBE`) |
| Run | `artifacts/a6700-boot/m6b-r1`: E9424 recipe, CP PC-sample window 12.5-14.5 s, `--pair-save m6b --snapshot-on link-first-ap-publish` (rung saved at epoch 5052, savevm 3.5 s/3.3 s), cold; harness 57468, runners 57473/57474, QEMU 57481 (CP)/57482 (AP); verdict `budget` at 40 s; all processes gone afterwards. Harness `fail` from `ap-first-publish` (as E9412) and one timebase skew line (`epoch 17456: skew -80 ns`) [O, cause U]. Receipts: `harness.json` `bf2befdb...`, `cp/stderr.log` `82e24f4e...`, `ap/model.log` `c45bd7da...` |
| AP | G1 once (icount 12,177,151,359, identical to `m6a-r1`), G2 0 hits; 1 `BUG` string (the wlan `DEBUG MODE` line) [O] |
| Gate tooling | `regs=r0` on the CP reads `unreadable`: the CP vCPUs are `cortex-a53` in AArch32, the plugin sees AArch64 register names. `regs=x0` (cycle 3) resolves but returned a constant `0x108000` [O], so register dumps on the CP are not usable; hit counts and icounts are. |

## 2. Limits

- `0x5E2A60` is named `act_tsk` from its error string; the task-table indexing (id `0xF7` -> `0xE9076C`) is consistent for ids `0xF7` and `0x10` but the table base is not referenced by any decoded instruction [I].
- The block choice (map A vs map B) is not derivable from CP code (E9233). Any run with map-B values in map A is a labelled [A] input (E9428 `make-adam`, `make-mapb`).

## 3. Next boundary

Cycle 3: the `mapAfix` overlay (`make-mapb`, Adam ids + `0x01250003`, [A]) with the E9428 Adam opt-ins and gates on the `tsk_init` steps, the phase task, the Front init, OptionInstall init and both servers (E9438).

## 4. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc2
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/m6b-r1 ... (E9424 recipe) --pair-save m6b --snapshot-on link-first-ap-publish   # QBIN bins/m6b-058fe5f1, CP --gates gates/m6b_cp_gates.txt --cp-pc-sample-window 12500000000:14500000000
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr 0x400CC0 --count 40   # also 0x400D20, 0xA7A940, 0xA7ACC0, 0xBFD6C0, 0x58CA60, 0x66D880, 0x670100, 0x1A17E0, 0x153440, 0x153562
python3 (scratchpad): Thumb bl/b.w target scan and movw/movt pair scan of cpapp-b.bin (callers of 0xA7A964, 0xBFD6EE, 0x58CA84, 0x66D87E, 0x670172, 0x1A1830; writers of 0x010D6AE4)
python3 (inline): BK4 lookup of group 0x125 index 3 in Backup.bin and the config-E overlay, block bases 0x0 and 0xE4000
```
