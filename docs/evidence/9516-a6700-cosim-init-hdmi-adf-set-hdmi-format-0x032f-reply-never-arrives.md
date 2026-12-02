# E9516 - ILCE-6700 co-sim: cold-boot step `0x323A450` is `sequence_cold_boot::init_hdmi()`; the AP blocks in `send_and_wait_cmp_i` waiting forever for the reply to `adf_set_hdmi_format` (`0x92840747` cmd `0x032F`); the CP accepts and forwards the request but no reply ever reaches the AP

Date: 2026-12-02. Host: Windows PC, QEMU in WSL Debian, run directories on ext4 `~/a6700-runs/e9516-*`. Scope: the E9513 next boundary (which callee of cold-boot step `0x323A450` does not return). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Static work is read-only (`aarch64-linux-gnu-objdump`, `tools.research.a6700_disasm`, `ghidra-cp` decompile, scratch scanners). Nothing was renamed or saved in Ghidra. No C source change, no build, no opt-in added, no camera, no USB.

## 0. Answer

| Question | Answer |
| --- | --- |
| What is step `0x323A450`? | [O static, appFw `e65fd595...`, ELF VA; Ghidra = +`0x100000`] `void model::sequence_cold_boot::init_hdmi()` (the function's own assert string at `0x407AF70`). It calls `0x3494504(&fmt, &status)`; on status 0 it calls `0x3495AC4(&x, &status2)` and returns; on a non-zero status it logs `SEQUENCE FATAL ERROR`, runs `usleep(100000)` and calls `0x356ECD4` (`__assert_fail` wrapper, no return). |
| Which call does not return? | **[O gates g1/g2, matched byte-for-byte by the observer-free run `e9516-of`]** `IH_entry` -> `W26_entry` (`0x3494504`, wrapper lock id `0x26`) -> `W26_r_lock` -> `HF_entry` (`0x34B2FC4`, `adf_set_hdmi_format`, `[x0] = 0` -> format byte 0) -> `SW_entry` (`0x34AD058` = `send_and_wait_cmp_i`; `x0 = 0x92840747`, len `0xA`, out len `0xC`, body `0d 20 2f 03 0a 00 01 80 00 00`) -> `SW_r_valloc` (0) -> `SW_r_snd` (`osal_snd_msg` = 0, AP icount 14,186,979,846). **`SW_r_rcv` 0 hits**: the thread blocks in `osal_rcv_msg_tmo(qid, &msg, -1)` at `0x34AD2B0` (no timeout). `HF_r_sendwait`, `W26_r_hdmifmt`, `IH_r_3494504`, `W7d_entry` (`0x3495AC4`), `ADF7d_entry` (`0x34BA344`), the fatal path (`IH_fatal_after_usleep`, `FATAL_356ecd4`), `CB_r_done` and G2 all have 0 hits up to 60 s guest time (AP icount 29,798,132,201). So the blocked call is `0x3494504` -> `adf_set_hdmi_format` -> the reply wait; `0x3495AC4`, `usleep` and `0x356ECD4` are never reached. |
| What does it wait for? | [O static] A 12-byte reply (`send_and_wait_cmp_i` copies 12 bytes, mapper `0x34AADA8` reads the status word `u32[+0x08]`) on the AP's scoped reply qid (`src 0x81CF61CE` in this boot) for the ADF request `{u16 0x200D, u16 0x032F, u16 0x000A, u16 0x8001, u8 fmt=0, u8 0}` sent to the CP-bound queue `0x92840747`. This is the same row that the AP-only stand-in `cp-seq-reply` answers with status 0 (E9216). Here the real CP is the only possible producer. |
| Did the request reach the CP? | **[O, `e9516-of` CP `stderr.log`]** yes: AP request #63 (`dst 0x92840747 src 0x81cf61ce len 0xa`) is pulled into CP DRAM `0x1E1E8C0` (DONE #64, first bytes `0d 20 2f 03 0a 00 01 80 00 00`) and its ring slot is acked back. **[O-neg]** No CP->AP ring write addressed to `0x81CF61CE` follows in the 60 s; the later CP->AP traffic is the periodic `0x80920871` len `0xD0` stream. The CP log after the request has no `UNMAPPED`, refused or exception line. |
| What does the CP do with it? | **[O gates g1/g2, path order; CP register dumps unusable, see Limits] [I static for roles]** DISP receiver task 0x20 (entry `0x685A5E` -> `0x1BBDD8`, `rcv(0x92840747, -1)` at `0x1BBDF4`) receives it once (`disp_rcv_ret` 1 hit, CP icount 441,450,928 - the only `0x92840747` message in 60 s). Static decode of that path for cmd `0x032F` with an unknown src: `r5 = 8`, `r4 = 0` -> `wai_sem(5)` (`0x1D8EF8`; `disp_sem5_ret` hit, so it returned) -> tbh case 8 -> `0x1C2204(msg, src, 0, 1)` (`fwd_entry` hit), which maps ADF cmd `0x032F` to function id `0xC5` (tbh at `0x1C2248`, case `0x2F` -> `0x1C2526`) and sends a 28-byte function message `{0, 0xC5, src, -, msg}` to `0x92840748` (`0x1C0E64`, `fwd_send_ret` hit). bbcon sequence task 0x21 (entry `0x687D5E`, `rcv(0x92840748)` at `0x1C35D0`) receives it (`seq_rcv_ret`), dispatches through the EventDispatcher `0x1BE620` (indirect `bx r2` at `0x1BE630`, `seq_disp`) and **returns** after about 36.8 k instructions (`seq_disp_ret`, icount 441,492,559). Static: with a message pointer present the handler is `0x1C0EF0`, case `0xC5` (tbh at `0x1C0F12`) -> `0x1C18DE`: `r5 = 0x1C7F78(adf_msg)`; on 0 it frees the AP request (`0x55928C(0x92840747, msg)`) **without replying**; on non-zero it logs and calls `0x689972` (error path). `0x1C7F78` builds a 12-byte infra message `{u16 0x2004, u16 0x0304, u16 0x000C, u16 1, u8 fmt}` (log `[AUDIO]: format = 0x%08x`, `SendADF_OutSetHDMI...`) and sends it with `0x69A72E(dst 0x9058003F, msg, 0xC, reply 0x928407B9)` (osal alloc `0x559190` + send `0x558AC4` through `0x679082`). |
| Who should answer, and with what? | [O static] The ADF-OUT command dispatcher `FUN_00174750` (vtable slot at `0xCF087C`; switch on u16 at message `+0x0A`, tbb at `0x17476C`) sends cmd `0x0304` to **`FUN_00174A10` (`[ADF]SetHdmiFormat hdmi=%x`)**: `fmt < 2` -> `0x654E70` (stores 4 bytes, returns 0) else status `0xE002`; then `0x65D794(obj, 3)` (`[ADF][ADF_PROC]ProcHdmiAudioMon`, which posts infra event `0x20110007` and, when its flags are clear, calls a virtual method `+0x24` of the object `FUN_00516110(1)` with request `0x13D`); then it replies `{0x2004, 0x8304, 0xC, 1, status}` from identity `0x9058003F` to the request's reply qid. [I] That `0x8304` completion returns to `0x928407B9` (task 0x28, loop `0x685A6E`); the DISP path (`0x1BBE5E` known-src arm for `0x9058003F`) then produces the 12-byte reply to the AP. **[O-neg]** `disp_rcv_ret` has exactly 1 hit and `seq_rcv_ret` exactly 1 hit in 60 s, so no completion re-enters either DISP queue. |
| Missing producer: CP, device model or Backup/reply value? | **CP side, between the `0x0304` send and the `0x8304` completion [I].** The AP side and the link are complete: the AP sent, the link delivered, the CP accepted and forwarded. No AP-side value is missing and no stand-in reply is justified: the producer is the real CP firmware. Which of the three CP hops stops is **[U]**: (a) the `0x0304` message is not received (no task drains `0x9058003F`; the CP census has no static waiter for that qid, and its consumer is the infra agent framework, receives such as `0x1A35D8`), (b) `FUN_00174A10` runs but blocks in `0x65D794`'s virtual call on `FUN_00516110(1)` (HDMI audio-monitor query `0x13D`, possibly a hardware wait), or (c) the `0x8304` completion is produced but not routed to `0x928407B9`/the AP. `0x1C7F78`'s send status is not observed (CP register dumps unusable). [I] The error branch `0x689972` would send an AP reply, and none appears, so the send most likely succeeded. |
| CP mass research (cp-map) | [O `cpmap_query`] Tasks `0x20` and `0x21` are `LOCATED`, verifier `PASS` (records `0x00E8E5D4`/`0x00E8E5FC`, entries `0x685A5E`/`0x687D5E`, from the legacy E9510 shard). Functions `0x1BBDD8`, `0x1C7F78`, `0x1A35D8`, `0x668A0E` are `not in the map`/`unverified`. No shard has an HDMI, ADF-OUT or `0x9058003F` entry. The legacy C shard lists `0x92840747` (`0x1BBDF4`) and `0x928407B9` (`0x685A9A`) as task-0x20 waits ([I] labels there). |
| Opt-in fix? | **None implemented.** No bounded, evidence-backed contract exists: the reply must come from the CP's own ADF-OUT agent. An AP-side zero reply would be the fabricated `cp-seq-reply` stand-in (PROBE in AP-only), which the co-sim must not use. |

## 1. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| QEMU | `~/qemu-a6700-build/bins/cpgpe-sync-e943e155/qemu-system-aarch64` `e943e155f1a37ce07b7537350f27b981765518d2d44f2864c272bd29696f0b29` (E9503/E9507/E9513). No build |
| Plugin | `artifacts/a6700-boot/plugins/cpgpe-sync-e943e155/libpc_gate_trace.so` `8d64b391...` |
| CP image | `cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (VA = file offset + `0x108000`) |
| AP library | `analysis/usr_full/lib/appFw.so` `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3` |
| Backup [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin` `a8736fb2...1056` (E9513), unchanged |
| Launcher | `artifacts/a6700-boot/analysis/notes/e9516/cosim.sh` `1b5714e3...` = E9513 `cosim.sh` with the run prefix `e9516-` and default gate lists `e9516_*`; option set unchanged (E9465 r4 + `cp-gpe=sync`) |
| AP gates | `gates/e9516_ap_gates.txt` `b2bb8b7c...`: E9465 list verbatim + 16 `IH_*`/`W26_*`/`HF_*`/`SW_*`/`W7d`/`ADF7d`/`FATAL` gates, signatures read from appFw by `notes/e9516/mk_gates.py` (`a04eed06...`) |
| CP gates g1 | `gates/e9516_cp_gates.txt` `509f40c2...`: E9465 r4 list + `disp_*` (x-register names) |
| CP gates g2 | `gates/e9516_cp_gates_g2.txt` `d15250f2...`: E9465 r4 list + `disp_*`, `fwd_*`, `seq_*` (r-register names) |

## 2. Runs [O] (lockstep, quantum 1 ms, cold, 60 s budget; all three run concurrently)

| Run | Why | Observer | Verdict | Receipts |
| --- | --- | --- | --- | --- |
| `e9516-g1` | locate the non-returning callee (AP) and whether the CP DISP task receives the request | pc_gate_trace both sides | budget, harness pass | `harness.json` `7ae03b28...`, `ap/pc_gates.log` `7e8fc399...`, `cp/pc_gates.log` `5e994386...` (copies in `notes/e9516/logs/`) |
| `e9516-of` | E9211 observer-free control for the stop claim | none | budget, harness pass | `harness.json` `0125bbf7...`, `cp/stderr.log` `d87d5195...` |
| `e9516-g2` | follow the CP path past the DISP task (started after g1 showed the DISP receive) | pc_gate_trace both sides | budget, harness pass | `harness.json` `9b2bf07e...`, `ap/pc_gates.log` `61d8c8cd...`, `cp/pc_gates.log` `f01e796b...` |

All three runs are **byte-identical** in AP `uart0.log` (`9d38cf90...`, 30,407 B), AP `runctl.jsonl` (`99c0fb74...`) and CP `runctl.jsonl` (`91673db8...`), and end at AP icount 29,798,132,201 (same as E9513). Versus E9513's runs, `uart0.log` differs in one line only (the FAT-fs `cnflasha22` mount timestamp, 15.731268 vs 15.741449 s), and the AP request buffer address differs (`0x4081fb1c0` vs `0x4081fb240`); the end icount and the stop are the same. [U] the cause of that one-line difference (both are cold boots from fresh overlays). After the runs `ps` showed no QEMU or harness process.

## 3. Limits

- **CP register dumps are unusable with this plugin build**: AArch32 CP gates log `x0 = 0x108000` for every gate with `x` names (g1) and `unreadable` with `r` names (g2); a `sp`-based deref read 0 where a stored `0xC5` is expected. All CP conclusions use hit order and counts plus static decode. The send status of `0x1C7F78`, the dispatched handler address at `0x1BE630` and the message words are therefore [I], not [O].
- The ADF-OUT agent's receive loop for `0x9058003F` and the object behind `FUN_00516110(1)` are not decoded. Indirect dispatch (vtables at `0xCF086C`, EventDispatcher) is invisible to the reference scan (H24).
- One 60 s budget. The stop claim rests on the observer-free run `e9516-of` (no reply on the wire, the same end state as the gated runs).

## 4. Next boundary

Single missing fact: **does the CP ADF-OUT handler `FUN_00174A10` run, and does it send its `0x8304` completion?** Cheapest way: one combined gated run, loaded from a pair rung if one matches this binary, with CP gates at `0x1C7F78` return, `FUN_00174750` entry, `FUN_00174A10` entry, the `0x65D794` virtual call and return, the `0x678F98` reply send inside `0x174A10`, the task-0x28 receive return `0x685A9E` and the DISP known-src arm `0x1BBE5E`. CP register reads must be fixed in `pc_gate_trace` (AArch32 register names) first, or the gates must rely on hit order only. Do this only if static decoding of the `0x9058` infra agent's receive loop (`0x1A35D8` family) and `FUN_00516110` does not settle it.

## 5. Commands

```text
python -m tools.research.knowledge_map query 0x92840747 | adf_set_hdmi_format | init_hdmi | 0x9058003F
python -m tools.research.cpmap_query 0x92840747 task:0x20 task:0x21 0x1bbdd8 0x1c7f78 0x1a35d8 fn:0x668a0e
aarch64-linux-gnu-objdump -d -C --start-address=<0x323a450|0x3494504|0x34b2fc4|0x34ad058|0x3495ac4|0x356ecd4> analysis/usr_full/lib/appFw.so
python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch thumb --addr <0x685a5e|0x1bbdd8|0x1bbfa6|0x1bc080|0x1bc46a|0x1c2204|0x1c28d2|0x1c35b8|0x1be620|0x1c0ef0|0x1c18de|0x1c7f78|0x69a72e|0x174750|0x695a70>
ghidra-cp force_decompile 0x679082 0x174a10 0x654e70 0x65d794 0x668a0e (read-only)
python artifacts/a6700-boot/analysis/notes/e9513/id_scan.py artifacts/a6700-boot/cp-fw/cpapp-b.bin 0x108000 0x9058003F
python artifacts/a6700-boot/analysis/notes/e9516/mk_gates.py
GATES=1 notes/e9516/cosim.sh g1 60 --cold "E9516 gated: init_hdmi 0x323A450 callees + CP DISP receiver gates"
notes/e9516/cosim.sh of 60 --cold "E9516 observer-free twin (E9211) of e9516-g1"
CP_GATES=gates/e9516_cp_gates_g2.txt GATES=1 notes/e9516/cosim.sh g2 60 --cold "E9516 gated g2: CP DISP forward + bbcon sequence task gates (r-names)"
```
