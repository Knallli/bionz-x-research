# E9352 - F12 head 28: the log-only opt-in ap-send-trace identifies the 0x9059000E len 52 sender (VDF set_timecode, a blocking wait); the opt-in cp-vdf-timecode answers it and the head moves 27 -> 28 (observer-free runs)

Date: 2026-12-01. Scope: frontier F12 after E9348 and E9349. The row `dst=0x9059000e len=52` had no known producer (static notes in the F12 notes index: no 52-byte sender found; a gdb breakpoint observer failed because the appFw load base changes per run). This record adds two default-off opt-ins to `sony-a6700.c`, identifies the sender from inside the emulator, decodes the reply contract on both sides, answers the row, and runs a flag-off control.

Decision: the sender and its reply contract are decoded, and the reply status is a constant decided by the CP code, not by hardware. The row is answered by a new opt-in. The head moves from 27 to 28. The new head-28 row is `0x92840747 len 8 cmd 0x033f`, refused by the existing SEQ tripwire.

Labels: **[O]** observed (run receipts, disassembly, byte matches); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and identities

* Base image `artifacts/a6700-boot/emmc-full-live2.img`, SHA-256 `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8` (E9349) [O, not recomputed].
* AP kernel `artifacts/a6700-boot/vmlinux.bin`, SHA-256 `bf878384...b16da` (E9349), symbols from `vmlinux-kallsyms.txt` [O].
* AP `appFw.so` (rootfs15 `lib/`), SHA-256 `e65fd595...b0ef3` (F12 producer-search note); `dataflowInfraFramework.so` and `libosal_uipc.so` from the same `lib/` [O].
* CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c...23559` (E9348), Ghidra address = file offset + 0x108000 [O].
* QEMU 10.0.0 private tree `~/qemu-a6700-build/f12/qemu-10.0.0` (tarball SHA-256 `22c07560...f3896`, `install_machine.sh`, `sony-a6700-cp.c` taken from HEAD), so the shared tree of the concurrent F25 work was not touched [O].
* Binaries (all in `artifacts/a6700-boot/qemu-snapshots/`), each built from the working-tree `sony-a6700.c` at that step, `cmp` equal to the installed copy:
  * `qemu-system-aarch64-f12-sendtrace` `e5e616aa9df3...` (trace v1), `-sendtrace2` `6d31de278bdb...` (thread dump), `-sendtrace3` `67a83a55c061...` (EL0 stack scan);
  * `qemu-system-aarch64-f12-vdftc` SHA-256 `d4ebcff70760c51e05c2f2b7fc76c3438ae13028f9c3711cd54f6674d42170b7`, from `sony-a6700.c` SHA-256 `b97515ed0e192fb78b83cb744c3fc74e710cd92508fcde368de4d1e47ddd6f36`. `strings` finds `ap-send-trace`, `ap-send-trace-dst` and `cp-vdf-timecode` [O].

## 2. Change 1: `ap-send-trace` and `ap-send-trace-dst` (log-only, default off)

* `ap-send-trace=on` (requires `pcie-ep`, `pciedma`, `cp-peer`): on every A1 ring send (AP send -> shadow HIGH window, reached from the AP vCPU's MMIO write that issues the bank-A list), log the descriptor, up to 64 payload bytes, guest virtual time, the vCPU's EL, PC (from `cpu_unwind_state_data` on `mem_io_pc`), LR, SP, FP, x0-x7, TTBR0, the current task comm, the kernel frame chain and the EL0 `pt_regs` with an EL0 frame chain. Each user frame carries 32 code bytes `[a-24, a+8)` and the nearest ELF header found by a backward scan over present pages (96 MiB bound). Bound: 512 sends.
* `ap-send-trace-dst=<qid>` (requires `ap-send-trace=on`): when a send has this dst, also walk every user thread and log its state, comm, EL0 `pt_regs` and EL0 frame chain read through its own page tables (`mm->pgd`). A thread whose syscall registers carry the send's src qid also gets an EL0 stack scan: every word in `[sp, sp+16 KiB)` that points just after a BL/BLR is printed as a return candidate. Bound: 4 dumps.
* Read-only: a private stage-1 walk (4 KiB granule, TCR_EL1 T0SZ/T1SZ); every physical read is limited to AP DRAM, so no MMIO is touched and no access flag is set [O, code]. With icount the extra host time does not move virtual time [I].
* Kernel layout constants, each read from the AP vmlinux [O]: SP_EL0 = current task (`__switch_to` 0xffffff80080879c0); comm at task+0x538 (`__get_task_comm` 0xffffff8008191f7c); EL0 `pt_regs` size 0x140 at the stack top (vector 0xffffff800808140c); tasks list +0x288, signal +0x580, thread_head +0x10, thread_node +0x440, state +0x20 (`show_state_filter` 0xffffff80080c7e48..e98); mm +0x2d8, flags +0x34 (`get_task_mm` 0xffffff800809d338); mm->pgd +0x40 (`check_and_switch_context` 0xffffff8008097540); saved kernel SP +0x7f8 (`cpu_switch_to` 0xffffff8008082460); `init_task` 0xffffff800868c500 (kallsyms). THREAD_SIZE 16 KiB is [A]; the EL0 `pstate` check validates each `pt_regs` read.

## 3. Runs that identify the sender [O]

Machine options for every run: the E9349 `l3-on` set (the E9348 set with `cp-adf-svc0330=on`, plus `pcie-rtsta-w1c=on`, `pcie-link-gen3=on`), plus the flags in the table. Runner `tools.research.a6700_run`, `--stall-after 60 --max-wall 200 --keep-big-logs`, no gdbstub, no HMP, no `-S`, no single-stepping. All runs end by the stall gate with the last UART line `uipc_stat_kernel.txt Created.` (guest 168.44 to 168.48 s).

| run dir | extra flags | binary | head at the end |
| --- | --- | --- | --- |
| `st1-on` | `ap-send-trace=on` | sendtrace | 27, row 0x9059000e refused |
| `st1-off` | `ap-send-trace=off` | sendtrace | 27, row 0x9059000e refused |
| `st2-on` | `ap-send-trace=on,ap-send-trace-dst=0x9059000e` | sendtrace2 | 27 |
| `st3-on` | same | sendtrace3 | 27 |

(`st-on`/`st-off` are failed starts kept as receipts: the overlay creation failed on a relative `A6700_EMMC` path; no QEMU ran.)

Findings:

1. [O] Every A1 send (212 in `st1-on`) is issued by the kernel thread `pcieif_snd` (kernel chain ending in `ret_from_fork`, no EL0 `pt_regs`). The ring DMA is asynchronous to the sending process, so the user sender is not current at the DMA.
2. [O] The full 52-byte payload of the row (`st1-on` #152, idx 27): `<src> a0a0a0a0 0100 3400 18000000 34000000 00000000 | 0120 0502 1c00 0100 01 00.. (zeros)`. It is a DataflowInfra message: a 0x18-byte header (reply id = src, marker `0xa0a0a0a0`, count 1, total 0x34, header length 0x18, next offset 0x34) and a 28-byte body `{u16 0x2001, u16 0x0205, u16 0x001c, u16 1, u8 1, zeros}`.
3. [O] The thread dump (`st2-on`) finds one user thread, `SeqQueueCommon`, whose syscall registers hold the header (`x6 = 0xa0a0a0a0_81cf61cd`, `x7 = 0x18_0034_0001`, syscall `ioctl`). In `st3-on` the same thread is in state 1 (sleeping) and its EL0 stack scan gives this chain. Every frame was matched offline to exactly one ELF by its 32 code bytes, and every appFw frame gives the same base (`0x7f41956000`):
   * `libosal_uipc.so` 0x3c9c, 0x65a4 -> `dataflowInfraFramework.so` 0x33bac (inside `DataflowInfraReceiver::ReceiveASync(uint, DataflowInfraMsg*, uint)` 0x33b74)
   * appFw ELF VA 0x34ce534 (Ghidra 0x35ce534, in `FUN_035ce4e8`, after its call of `ReceiveASync`)
   * appFw 0x34b1568 (Ghidra 0x35b1568, in `FUN_035b14a8` = `infra_wrapper_bb::detail::vdf_srvc_set_timecode`, after its call of `FUN_035ce4e8`)
   * appFw 0x3494a70 (Ghidra `FUN_03594a44`, the wrapper) <- 0x32303c4 (Ghidra 0x33303c4, in `FUN_0332dfa4` = `model::sequence_boot::run_i`) <- 0x3230ff0 (`FUN_03330fd8`, sequence_boot entry, `boot_factor` log) <- 0x329158c <- 0x361b6e4 <- `libosal_utm.so` 0x1184 (thread start).
4. [O] So the sender is `vdf_srvc_set_timecode`, called from the boot sequence `model::sequence_boot::run_i` on thread `SeqQueueCommon`, and that thread is blocked in `ReceiveASync` at the time of the dump.

## 4. Sender and reply contract (static, AP side) [O]

* `vdf_srvc_set_timecode` (Ghidra 0x35b14a8): builds the 28-byte body at x29+0x60 (`0x2001`, `0x0205`, `0x1c`, `1`, `sel = 1` at +8, all other fields zero; byte +0x10 `is_valid` is set to 1 only on the branch at 0x35b160c), allocates a reply qid (`osal_dynamic_id`, class 2), sends with `FUN_035ce2bc` (len 0x1c, dst 0x9059000e, src = reply qid), then calls `FUN_035ce4e8(&buf, 12, reply qid)`, frees the qid (`FUN_035aba6c`), and maps `u32 buf+8` through `FUN_035abe0c` (0 is the success path at 0x35abf04; 1 maps to error 0x91). The log strings at 0x41a68b1 and 0x41a83a8 name the function.
* `FUN_035ce4e8`: `DataflowInfraReceiver::ReceiveASync(qid, &msg, 0xffffffff)` then `DataflowInfraMsg::GetMsg(buf, 12)`. The timeout `0xffffffff` is the no-timeout path (0x33b94). So the row is reply-required and the sender blocks until the reply arrives.
* `ReceiveASync` (dataflowInfraFramework.so 0x33b74): copies up to 0x180 bytes; a message with `0xa0a0a0a0` at +4 is type 1 (dataflow); without it, type 2 (raw). `GetMsg` (0x32280) type 1: needs `u16 +8 != 0`, takes the sub-message at `+[+0xc]`, refuses if its `u16 +4` exceeds the requested 12, and copies that many bytes. The caller reads only `u32 +8` of the copied body.
* The static notes missed this sender because its length is 0x1c (28), and the ring adds the 0x18 header (28 + 24 = 52). The earlier notes list `FUN_035b14a8` as the 28-byte sender; this record links it to the 52-byte row.

## 5. CP handler (static) [O] and the reply wire [I]/[A]

* RTTI `N3VDF21VdfSrvcCmdSetTimeCodeE` (Ghidra 0xcb5d10), typeinfo 0xd046e4 (base `VDF::VdfServiceCmdIf`), vtable 0xd046c8: `Handle` 0x6b8238 (phase 1 -> Validate, phase 2 -> Execute), `GetId` 0x6b8dd2 (`0x2001`, `0x0205`, matches the AP body), `Validate` 0x6b8de2, `Execute` 0x6b8e48.
* `Validate`: if `body[0xc] >= 3`, `body[0] == 0` or `body[1] >= 2`, it replies id 0x1205 with status 1 and stops; otherwise it continues. The AP body always has `body[0] = 1`, `body[1] = 0`, `body[0xc] = 0`, so the check passes for this sender [O, both sides].
* `Execute`: calls 0x6b8e70 (forwards the time code to another task with a `0xf0332001` message; its return value is discarded), then always calls `ctx->vtbl[0x88](ctx, 0x1205, &status, 4)` with `status = 0`. No device register is read on this path. The status is a constant 0 [O].
* Reply wire: the writer behind `ctx->vtbl[0x88]` is not located [U]. The body `{0x2001, 0x1205, 0x000c, 1, u32 0}` is [I]: the same VDF service builds its own 12-byte messages as `{0x2001, 0x12xx, 0x000c, 1, u32}` (0x6b8480, 0x6b4604) and sends them through `SetDataflowMsg` 0x6778b4. That function [O] writes the header `{reply id 0, 0xa0a0a0a0, u16 count 1, u16 0x18+len, u32 0x18, u32 0x18+len}` and requires `body u16 +4 == len`. The sixth header word (0) is [A]. The AP reads only the length and `u32 +8`, so the [I]/[A] fields do not reach the caller [O, AP code].

## 6. Change 2: `cp-vdf-timecode` (default off, fail-closed)

* Property `cp-vdf-timecode` (requires `cp-peer=on`; stage 3 only). With it off, the destination keeps the generic `destination not in the allow-list` refusal, byte for byte.
* Matcher: `dst == 0x9059000E`, `len == 0x34`, the full 52 payload bytes equal the decoded template (header word 0 must equal the descriptor src; byte +0x28 `is_valid` may be 0 or 1, the two values the AP code can write; every other byte exact). `src == 0` is refused. Bound 8 acks [A].
* Action: consume, LOW ack, and a 36-byte reply through the shared publisher to `dst = request src`, `src = 0x9059000E`: header `00000000 a0a0a0a0 0100 2400 18000000 24000000 00000000`, body `0120 0512 0c00 0100 00000000`.

Expected next row, written before the run: after the reply, `sequence_boot::run_i` continues; the next refused row was predicted to be the already queued `0x92840747 len 8` row (`0d 20 3f 03 08 00 01 80`, cmd 0x033f, seen after #152 in `st1-on`) [I].

## 7. Runs with the opt-in [O]

Same base, same gates, binary `qemu-system-aarch64-f12-vdftc`, three runs in parallel from one script.

| run dir | extra flags | verdict | head | 0x9059000e row | last UART line |
| --- | --- | --- | --- | --- | --- |
| `vt-ctl` | `cp-vdf-timecode=off` | stall at 176.6 s wall | 27 (`head 26->27`) | refused ("destination not in the allow-list", trips 1..16) | `uipc_stat_kernel.txt Created.` 168.440647 |
| `vt-on` | `cp-vdf-timecode=on` | stall at 175.1 s wall | 28 (`head 27->28`) | acked (1/8), replied once, status 0, to qid 0x81cf61cd | same, 168.440656 |
| `vt-ontr` | `cp-vdf-timecode=on,ap-send-trace=on` | stall at 175.3 s wall | 28 | same as `vt-on` | same, 168.440656 |

Flag-on receipts (`vt-on/model.log`): the AP pulled the reply and acked it (`absorbed AP receive-ack ... msg buffer 1 dst=0x81cf61cd delivery status 0, payload pulled=1; retired`, absorbed 33 -> 34). The next arrival at idx 28 is `dst=0x92840747 len=8 src=0x81cf61cd pay16: 0d 20 3f 03 08 00 01 80`, refused by the SEQ tripwire (`not the adf_set_hdmi_format 0x032f row`, trips 1, 2, 4, ... 54). The heartbeat ends at `shadow head=28 tail=27`: the 62-slot ring has wrapped and is full in both arms (control `head=27 tail=26`).

## 8. Findings

1. [O] The 0x9059000E len 52 row is `infra_wrapper_bb::detail::vdf_srvc_set_timecode`, called by `model::sequence_boot::run_i` on thread `SeqQueueCommon`. The thread blocks in `ReceiveASync` with no timeout, so the row is reply-required.
2. [O] The CP handler `VdfSrvcCmdSetTimeCode` replies with the constant status 0 for this sender's constant body; the status does not depend on hardware.
3. [O] With `cp-vdf-timecode=on` the row is acked and answered, the AP retires the reply, and the head moves 27 -> 28. With it off the boot stays at 27 with the same refusal as E9348/E9349.
4. [I] The next row comes from the same thread: it carries the same src qid 0x81cf61cd (freed after the reply and allocated again) and arrives right after the reply is retired. It matches the prediction. Its sender is not traced in this record.
5. [O] The log-only trace does not change the outcome: `st1-on` and `st1-off` both stop at head 27; `vt-on` and `vt-ontr` give the same head, the same reply line and the same last UART line.
6. [O] The UART end point is unchanged in all arms. The pcieif-send gate (E9349) remains the AP-side end; this record does not claim more boot progress than one ring head.
7. [I] Side note: the CP `SetDataflowMsg` 0x6778b4 that E9347 cites for the cmd 0x0330 reply also writes the dataflow header, while `cp-adf-svc0330` publishes the 12-byte body raw. The AP accepts both shapes (the type-2 raw path copies the same 12 bytes), so E9348 still holds; the raw form is a wire difference, not a contract change.

## 9. Failures, limits, repeatability

* [O] Failed starts `st-on`, `st-off` (relative image path) are kept.
* [O] Run-to-run variation: the dynamic src qid of the row is 0x81cf61cd or 0x81cf61d0 across runs, with and without the trace (also in E9348/E9349). The matcher therefore takes the src from the descriptor and checks header word 0 against it.
* [O] The EL0 frame-pointer chain of the leaf syscall frame is not a valid frame record (the second frame word is a stack address); the stack scan is what gives the chain. The scan lists return candidates, including stale ones (for example appFw 0x34b153c, a call of `osal_dynamic_id`); the chain in section 3 uses only the candidates that match the call sites of the decoded functions.
* [U] The CP reply writer (`ctx->vtbl[0x88]`), the reply's sixth header word and its reply-id field; the CP dispatch from the ring qid to `VdfSrvcCmdSetTimeCode` (the 0x10c2728 table record of the notes, idx 0xa) is not decoded. The link rests on the RTTI class name, the `GetId` pair (0x2001, 0x0205) and the matching AP log strings [I].
* [A] Bound 8; THREAD_SIZE 16 KiB; zero for the sixth reply header word.
* Repeatability: one control and two flag-on runs with the same binary; all reproduce the stated head. Not repeated further.

## 10. Next boundary

1. Head 28: `0x92840747 len 8 cmd 0x033f` (`0d 20 3f 03 08 00 01 80`, src = the sequence_boot reply qid). Trace its sender with `ap-send-trace-dst=0x92840747` (the thread dump plus stack scan) and decode its reply contract and the CP ADF handler for cmd 0x033f before any opt-in.
2. The ring is full (62 pending slots) in both arms; whether the GPS rows to 0x92b4086f (len 1504) need a CP consumer to free the ring is open [U].
3. Optional: locate `ctx->vtbl[0x88]` on the CP to turn the reply-wire [I] into an observation.

## 11. Commands

* Build: `install_machine.sh ~/qemu-a6700-build/f12/qemu-10.0.0` (from a staging copy with `sony-a6700-cp.c` at HEAD), `../configure --python=... --target-list=aarch64-softmmu --disable-docs --disable-user --disable-tools --disable-guest-agent --disable-gtk --disable-sdl --disable-vnc --disable-opengl --disable-curses --disable-werror --disable-pvg`, `ninja qemu-system-aarch64`, then `cp` to the snapshot names above. The first configure without `--disable-pvg` failed (apple-gfx); kept in `~/qemu-a6700-build/f12/build0.log`.
* Runs: `A6700_EMMC=<abs>/emmc-full-live2.img QBIN=<abs>/<binary> venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/<dir> --machine-opts "<l3-on set>,<extra flags>" --stall-after 60 --max-wall 200 --keep-big-logs`.
* Frame resolution: a scratch script searched the logged 32 code bytes in every AArch64 ELF of rootfs15 and `analysis/usr_full`, then converted the file offset to ELF VA through the PT_LOAD headers; one hit per frame.
* Disassembly: `venv/bin/python -m tools.research.a6700_disasm disasm --space ghidra --addr <A> artifacts/a6700-boot/analysis/usr_full/lib/appFw.so`; `--arch thumb --base 0x108000 --space vaddr` for cpapp-b; `--space vaddr --base 0xffffff8008080000` for vmlinux.
