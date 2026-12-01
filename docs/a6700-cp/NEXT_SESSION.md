# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-03)

This is a handoff, not a result. Strategy: two-process AP+CP co-sim (option B of
`artifacts/a6700-boot/analysis/notes/strategy/2026-12-02_a6400_vs_a6700_approach_review.md`) with the
critical path M0..M9 below. Progress metric: the M0 gate list and the scanout draw count, not the ring
head. Newest records: E9392 (M0), E9376 (F17 bell), E9373 (log plugin and CP milestones), E9372 (abort
input matrix), E9365 (rowcheck), E9364 (cp-adf-so10). [`README.md`](README.md) is the navigation index.
Evidence labels: [O] observed, [I] inference, [A] assumption, [U] unknown.

## Owner rules for the next session
- At most 2 swarm agents run QEMU at once; the orchestrator assigns slots.
- Subagents are Sonnet 5.5 at medium effort.
- Never run the full test suite; focused test modules only.
- No real camera access for now.
- RAM is not a blocker: never limit or skip QEMU runs over memory.
- Clean up QEMU: SIGTERM the runners (never SIGKILL), verify with `ps`.
- Each parallel agent gets a reserved E-ID/claim range; only the consolidation agent writes status and this file.
- Tooling approved, not yet done: `a6700_run` exits nonzero on fail verdicts and uses the same verdict names as `a6700_cp_run`.

## Milestones (M0..M9)
| M | State | Next concrete step |
| --- | --- | --- |
| M0 end condition | Done (342a9118, 09f09b0e, E9392): per-draw scanout log, `a6700_run --scanout` summary, run_i gate list. Flag-off/flag-on validation pair pending. | Constructor scan for `view`: ADRP+ADD to vtable words 0x49fac88 / 0x49fac90 (vptr = vtable + 16), then decode `FUN_01a453d4` (view::create_screen, vtable slot 0x49faca8); build the ordered id/event list. |
| M1 one time base | Lockstep done (81c13fbd, `--timebase host\|icount\|lockstep`); validation pending (two lockstep runs, equal digest, skew 0; command in `notes/m1/2026-12-02_m1_timebase_decision.md`). | Run the validation, then flip the harness default after two passes; label host-time results [U]. |
| M2 audit HELLO | Abort is NOT caused by the link (E9372, C1004 refuted): it follows the missing overlay backup or `idt_cam.bin` preload; attach changes no CP-visible state. | Config D (missing inputs, no link) with `--cp-pc-sample-window 15000000000:18000000000 --cp-pc-sample`: abort PC and r1; then find which input data the table read uses. |
| M3 AP doorbell | Bell wired (0af515a1, E9376): 36 doorbells -> 36 CP INTID 290 bells, 35 WRITEs, harness 12/12; no flag-off control on the final binary. | Rerun the c9376f recipe with complete CP inputs (overlay backup + `idt_cam.bin` preload) + `--timebase lockstep` + `--cp-pc-sample`; check the INTID 290 handler 0xBD2330 and READ_REQ; flag-off control. |
| M4 CP ready | ADAM_BOOT reached, ADAM_READY (0x1548EC) not within 60 s; log channel 0x8F013A has no registered callback (E9373); plugin fixed (dab432b3). NB archive source open. | Rerun the plugin without the 558cec flood on full inputs for 150 s; settle the NB archive source (hash-pinned input or updater-derived NOR image, E9357). |
| M5 first CP-consumed row | Not started (needs M3/M4): CP READ_REQ for a published descriptor, handler runs, reply lands in the AP bank. | Pick a row with a statically known reply (head-27 0x0330 SET_VOLUME, 12 bytes) with every AP `cp-*` reply opt-in off. |
| M6 parity | Not started. | Diff each existing opt-in reply against the CP's real reply (E9362 zero payload first). Stop adding AP-side reply opt-ins for data-returning rows. |
| M7 snapshot | Not started. | Quiesced-link snapshot (or option C) once M6 holds. |
| M8 CP device waits | Not started. | Model only devices the co-sim CP blocks on, in the M0 gate order. |
| M9 first content frame | Not reached: one clear draw only. | Tap shows draw count > 1 with a non-uniform window from original appFw, observer-free, with flag-off control. |

## Other open frontiers
- F12 per-row opt-ins are frozen. `cp-adf-so10` (E9364) was only tested on superset builds. Checker `a6700_cosim_rowcheck` (E9365): rowcheck identities need `ap-send-trace`, which needs cp-peer and conflicts with cp-link.
- F28: the last UART line follows `uipc_oom` from `osal_valloc_msg_wait`/`osal_dynamic_id` (message-pool exhaustion, [I]); revisit after the co-sim drains messages (`notes/f28/2026-12-01_f28_stall_wait_static.md`).
- F27 paused: rm2 binding closed, SD-slot plan (not applied) in `notes/f27/2026-12-01-sd-slot-plan.md`.
- F26 (DWC3 M2) needs the owner's explicit go-ahead.

## Uncommitted work at consolidation
- `.mcp.json.bak-2026-12-01` (untracked, device-local backup, owner: Simon, leave untracked). Nothing else was uncommitted.
- QEMU build check: `emulators/qemu-a6700` HEAD builds in a private tree (see the consolidation report); the shared `~/qemu-a6700-build/qemu-10.0.0` holds older installed machine sources but remains a usable clone source.

# Older handoffs (history, newest first)

## HANDOFF (E9362): F12 head 28 -> 29 with the 0x033f opt-in; next row is the 1504-byte stream to 0x92B4086F

- **Done.** Opt-in `cp-adf-svc033f` (default off, needs `cp-adf-status-reply=on`) answers the row `0d 20 3f 03 08 00 01 80` with a 24-byte reply (status 0 at +8, zero payload from the boot-state RAM observation). Flag-on AP run: head 28 -> 29; flag-off: 28. Record [E9362](../evidence/9362-a6700-f12-head28-0x033f-system-sound-address-opt-in-head-29.md), claim C994.
- **Next.** Decode the 1504-byte stream to `0x92B4086F` (src `0x00A1E057`): AP sender, CP queue and consumer, any flow control. Use `ap-send-trace-dst=0x92B4086F` on the flag-on arm.
- **Open.** The CP bell abort (E9363, F25) and the co-sim doorbell (E9361) are the CP-side ring question; they do not block the AP-side row work.

## HANDOFF (E9355): F25 STIG status wait stops at the flash data source; no model

- **Done.** Offline decode corrects the E9353 label: 0x161D90 is a mid-function block; the probable executor is 0x161C8C (wrapper 0x161EC0). Observer-free runs reproduce the boundary (flag-on refuses +0x90 after the RDSR start; flag-off stalls on the CONFIG idle poll). Record: [E9355](evidence/9355-a6700-cp-stig-status-data-source-boundary.md), claim C989.
- **Blocked.** No declared input is the OSPI flash image or a flash ID/status source, so the +0x90 status and the +0xBC PHY-ready bit have no producer (AGENTS section 9: no canned status). No model.
- **Next (static).** Decode the caller graph of 0x161C8C and 0x161EC0 to list the flash opcodes. The data source needs a user-supplied flash dump with a hash before any model.

## HANDOFF (E9359): the idle CP is paced by AP input; the milestone text is queued, not printed

- **Done.** Timer wakes are real (PPI 30; PBL INTID 413 at about 100 Hz). The sequencer queue 0x92F00954 is fed by CP-internal NB senders (0x6292E2 callers 0x154B42..0x155148). Milestone text goes to log channel 0x8F013A (printer 0x153F90), not the PL011. With the AP-role reference peer and mmio-stop off, the CP sends only HELLO in 90 s. Record: [E9359](evidence/9359-a6700-cp-idle-producers-log-sink-and-link-attach.md), claim C993.
- **Flags for the concurrent F12 work.** `cp-ospi-flash`, `cp-pc-sample`, `cp-dram-window` are default off; the CP binary and flags are stable since 39d41813.
- **Next.** Co-simulation (`a6700_link_harness --side both`) to see whether AP traffic moves the CP off the idle; decode the CP link RX dispatch (bell INTID 290/289) and the log channel 0x8F013A receiver.

## HANDOFF (E9358): the store loop is a STRD memset past cp.dram; the boot then idles

- **Done.** The loop at 0x612980 is `strdge r2,r3,[ip],#8` x16 (my earlier branch reading was wrong; QEMU's translation log confirms it). Its span 0x10384B00..0x10FFFFFC is above the model DRAM, and window row 1 claims PA [0,0x80000000). Opt-in `cp-dram-window` (default off) backs that span; the overrun writes disappear. Log-only `cp-pc-sample`. Record: [E9358](evidence/9358-a6700-cp-store-loop-window-overrun-and-idle.md), claim C992.
- **Blocked.** After the clear, all four CPUs idle in `wfi` (periodic wake-ups only), with no UART line and no OSPI or NB access. The awaited event is not identified.
- **Next.** Decode the producer of queue `0x92F00954` (sequencer receive) and whether a standalone CP run ever sends to it; if only the AP link does, the next run needs the link peer.

## HANDOFF (E9357): F25 OSPI flash model on a constructed NOR image; the boot stops in a store loop outside OSPI

- **Done.** `tools/research/a6700_nor_image.py` builds the NOR image from the update pformat (hash-checked, 5 members at sector offsets, LdrBkup unsourced). Opt-in `cp-ospi-flash` (default off; `a6700_cp_run --cp-ospi-flash IMAGE`) answers the controller init's RDSR (0x05) and RDID (0x9F; the driver's ID check constant `C2 80 3A`, [A]), and the RDID is a 256-step capture-delay sweep. PHY ready (+0xBC) follows the +0xB4 enable [A]. Record: [E9357](evidence/9357-a6700-cp-ospi-flash-stig-rdid-sweep.md), claim C991.
- **Loader.** `loader_spi.bin` reaches the OctalSPI driver. `loader_nor.bin` (pformat `enc = 1`) makes no device access with either flag; its stop cause is not established.
- **Blocked.** After the controller init the flag-on boot enters a store loop at PCs 0x612980..0x6129C4 (outside OSPI). The file bytes there are A32 branches, not stores, so the executing code is not established. No run reads the NOR image, so the indirect read (0x162404) and the NB archive are not reached.
- **Next.** One observer-free run that logs the RAM word at the trace PC for the catch-all accesses (logging only) to settle the loop's code. Then the opcode 0x65 read at address 0x200 (0x160D26) and the indirect read path.

## HANDOFF (E9356): F12 head 28 row 0x033f is SYS_GET_SYSTEM_SOUND_ADDRESS (static); no opt-in

- **Done.** Static decode: wire 0x033f = `MSG_ID_INFRABB_ADF_SYS_GET_SYSTEM_SOUND_ADDRESS` (CP name index 329, wire = index + 502). CP handler `0x66a68a` replies u32 status (0 / 0xefff) and 8 bytes at CP RAM `0x01A1463F`. Record: [E9356](../evidence/9356-a6700-f12-head28-0x033f-system-sound-address-identity.md), claim C990. The E9354 `adf_get_func` guess is superseded.
- **Single missing fact.** The 8 bytes at CP RAM `0x01A1463F` (sound id 0x12, base `0x01A1462D`) and their writer. Cheapest: a static writer search (done for `movw 0x462d`: no hit), then a log-only CP probe of those 8 bytes at `0x66a68a` (needs a `sony-a6700-cp.c` opt-in, F25's file).
- **Not changed.** No emulator change, no run; the E9354 controls still stand (head 28).

## HANDOFF (E9354): F12 head 28 row 0x033f: sender not identified, no reply opt-in

- **Done.** Log-only opt-in `ap-send-trace-dst-w0` (default 0, needs `ap-send-trace-dst`) limits the thread dump to sends with a given payload word 0. Run `h28-st2` on `qemu-system-aarch64-h28-w0` dumps the 0x033f send, but no thread waits on the qid 0x81cf61cd at send time, so the sender is not named. Controls: `cp-vdf-timecode=off` stays at head 27, flag-on without trace stays at head 28. Record: [E9354](../evidence/9354-a6700-f12-head28-0x033f-sender-and-trace-filter.md), claim C988. Partial notes: `artifacts/a6700-boot/analysis/notes/f12/2026-12-01_head28_0x033f_sender.md`.
- **Not decided.** `0x033f` is data-returning (sony-a6700.c section 9.1), so a constant reply is not provable. No opt-in.
- **Next.** Trace the 0x033f waiter with a dump taken while the thread is blocked (a later row, or the reply side), or decode the CP ADF handler for cmd 0x033f. A constant reply is an opt-in only if the CP handler is hardware-independent; device reads need a register model (AGENTS section 9).

## HANDOFF (E9352): F12 head 28 sender traced and answered; the boot stops at a new head 28

- **Done.** Log-only opt-ins `ap-send-trace` (A1 sends with vCPU, kernel and EL0 context) and `ap-send-trace-dst=<qid>` (user-thread dump plus EL0 stack scan) name the `0x9059000e len 52` sender: appFw `vdf_srvc_set_timecode` (Ghidra 0x35b14a8) from `model::sequence_boot::run_i` on thread `SeqQueueCommon`, blocked in `ReceiveASync` with no timeout (28-byte body + 0x18 DataflowInfra header = 52). CP `VDF::VdfSrvcCmdSetTimeCode` (Validate 0x6b8de2, Execute 0x6b8e48) replies id 0x1205 with constant status 0. Opt-in `cp-vdf-timecode` (default off, needs `cp-peer=on`, exact 52-byte template) acks and sends the 36-byte reply. Binary `qemu-system-aarch64-f12-vdftc` (SHA-256 `d4ebcff7...`). Runs `vt-on`/`vt-ontr`: head 27 -> 28; control `vt-ctl`: stays at 27. Record: [E9352](../evidence/9352-a6700-f12-vdf-set-timecode-sender-trace-and-opt-in.md), claim C986.
- **Still [I]/[A].** The CP reply writer `ctx->vtbl[0x88]` is not located; the reply header fields beyond the length and status are inferred.
- **Next row (head 28).** `dst=0x92840747 len=8 src=<same qid>` payload `0d 20 3f 03 08 00 01 80` (ADF cmd 0x033f), refused by the SEQ tripwire. The ring is full (62 slots) in both arms. Next: run with `ap-send-trace=on,ap-send-trace-dst=0x92840747` to name the sender, then decode the CP ADF 0x033f handler before any opt-in.

## STATIC NOTE (F25 OSPI driver behind queue 0x92F0094C, no record, no model)

- **Not decoded, so no model was built.** Contract-level facts found [O]: the driver receive loop is at 0x162314 (`rcv_msg(0x92F0094C, -1)`), then `DAT_01A1248B = 1`, `0x162D18` (driver init), `0x16288C`. It builds DMA descriptors from a scatter list (0x162404..0x162592, bus-address windows 0x10000000/0x14000000/0x18000000/0x1C000000 in `0x161694`). `0x1620E8` only sets driver state flags (`DAT_01A1248A/B/C`), no register write. The work is dispatched through a runtime ops table at `DAT_016C73AC` (`blx [0x16C73AC]` at 0x162428, loads at 0x16266E, 0x162706, 0x1627A2). The 0x00F0xxxx constants in the window are rodata assert strings (for example 0x162B5E), not MMIO.
- **Missing facts** (none decoded): (1) the OSPI register base, which is not a literal in 0x162000–0x164800 and must come from the ops table or a device record; (2) the writer of the ops table `0x16C73AC/B0` (a literal-pool scan found no word, so it is a movw/movt store elsewhere, not yet located; the init at 0x162D18 writes only `0x16C73B4/B8/BC/C0`, via OSAL create calls); (3) the register writes and the DMA-complete IRQ that sets event flag group 1 pattern 1; (4) the loader status register behind `DAT_011DE384` (0 accepted, 2 busy, 3 ready); (5) the BOOT_RDY/INTROM port and bit values from the config keys (the GPIO model `a6700-gpio` at 0xF101D000 exists in `sony-a6700-cp.c:2837`, with pins reset low, so the BOOT_RDY poll result is not decided by this model).
- **Update (offline Capstone, no Ghidra or REA):** the whole-image scan finds no constant-address store to the ops slot `0x16C73AC`/`0x16C73B0`; the only exact-address sites are four reads. The slot is probably written through a computed or argument base. The only MMIO-class constant in the driver window is `0xD5010800` (0x16185E, written at 0x161862), unconfirmed as the OSPI base. Details are in the git-ignored analysis notes index (`artifacts/a6700-boot/analysis/notes/`).
- **Remaining gap (exact):** (a) the writer of `0x16C73AC` (computed-base or argument store, or a runtime value); (b) the OSPI register base and offsets, with `0xD5010800` unconfirmed; (c) the DMA-complete IRQ and its ISR that sets group 1 pattern 1; (d) the loader status register `DAT_011DE384` and the BOOT_RDY/INTROM config-key mapping. No model; no E-record.

## HANDOFF (E9349): AP link-speed retries removed by an opt-in model; the boot end point is unchanged

- **Done.** The `pcie_set_link` retries (`ERROR:pcie_set_link ... current=1, target=3`, 104 per boot) are decoded from the AP kernel: the poll reads LNKSTA CLS, and the set op writes LNKCTL2 and the retrain bit (tables are identities). Opt-in `pcie-link-gen3` (default off, needs `pcie-ep=on`): LNKCAP max 3, retrain sets CLS to min(target, max) and self-clears. Binary `qemu-system-aarch64-e58-linkgen3`. Flag-off control: 104 errors; flag-on: 0. Both stop at `uipc_stat_kernel.txt Created.` and the `pcieif-send` gate. Record: [E9349](../evidence/9349-a6700-pcie-link-gen3-opt-in.md), claim C983.
- **Not changed.** F28 boundary, gate `pcieif-send` (due 245.332 s guest). The timing shift runs both ways (dosfsck earlier, the wlan line later), so this is not a speed-up.
- **Next.** Decode the sender of the `pcieif-send` wait statically (the AP side after the uipc line). Do not treat the link model as a fix for F28.

## HANDOFF (E9348): cp-adf-svc0330 acks the cmd 0x0330 row; the boot stops at head 28

- **Done.** Opt-in `cp-adf-svc0330` (default off, needs `cp-adf-status-reply=on`, stage 3): exact row `0d 20 30 03 0a 00 01 80 {00..10} 00`, LOW ack and the 12-byte status-0 reply. Binary `qemu-system-aarch64-e57-svc0330` (SHA-256 `23f274e8...`). Flag-on run `r40-on`: head 27 -> 28, one reply published. Flag-off control `r40-ctl`: stays at head 27. Record: [E9348](../evidence/9348-a6700-svc92840747-cmd-0330-opt-in-head-28-boundary.md), claim C982.
- **Still [A].** The cmd 0x0330 -> `FUN_00653988` dispatch. Ghidra reports zero direct callers; the descriptor key table is not decoded.
- **Next row (head 28).** `dst=0x9059000e len=52 src=0x81cf61cd`, refused by the peer allow-list. Superseded by E9352 (sender and reply decoded).
- **Next (static).** Decode the sender of that row (read-only Ghidra `a6700-cp` or strmap). Ack only if it is send-only. If it is reply-required and the reply is not statically provable, stop and document. If the wait is a hardware register, plan the device model (AGENTS section 9).

## HANDOFF (E9347): F12 cmd 0x0330 SET_VOLUME reply is constant (static, no run)

- **Found.** The CP volume function `FUN_00176240` (string `[ADF]SET_VOLUME Err msg->vol` at `0x1762e8`) is called only by `FUN_00653988`, which then always calls `FUN_006539A0`. That sends a 12-byte reply `04 20 11 83 0c 00 01 00 00 00 00 00` to the request reply id; status `u32[+8] = 0` on every path. The audio/vtable call inside the volume function does not reach the reply. Record: [E9347](../evidence/9347-a6700-f12-cmd-0330-set-volume-cp-handler-static.md), claim C981. Decision (a) of the F12 rule.
- **Inferred, not proven.** The dispatch of cmd `0x0330` to `FUN_00653988` (only pointer `0xcf0908`, in an undecoded 0x1c-byte record table).
- **Next (code, one change).** Add `cp-adf-svc0330` (default off, requires `cp-adf-status-reply=on`), mirroring `cp-adf-svc9284` in `sony-a6700.c`: exact `w0 = 0x0330200D`, `w1 = 0x8001000A`, `raw[8] <= 0x10` [A], `raw[9] == 0`, stage 3, bound 8, reply words `0x83112004`, `0x0001000C`, `0`. Rebuild, then one observer-free `tools.research.a6700_run --stop-on-uart <marker> --stall-after 60 --max-wall 200` on the flag-on binary, plus a flag-off control. Record the head past 27 and the next refused row.

## HANDOFF (E9346): the `/proc/osal/uipc` read handler (static, no run)

- **Found.** `uipc_stat_kernel.txt Created.` comes from the `uipc_dumper` kthread `FUN_001023f0` (sole caller of `FUN_00102228`), which sleeps in `schedule_timeout` between dumps. The read handler `FUN_001018f8` has no device or MMIO callee and no success-path printk. Its possible waits are the `user_ctl` mutex, a sync send to a user-process queue (reply wait not decoded), and bounded `msleep`. Record: [E9346](../evidence/9346-a6700-f28-proc-osal-uipc-read-handler-static.md), claim C980. E9345 omitted `osal_snd_sync_msg` from `FUN_00102228`'s callees; corrected in E9345 section 8.
- **Not found.** No awaited register and no expected success-path UART line, so no run was made.
- **Next (static).** Decode the queue send op at `queue+0x10` (`__osal_snd_sync_msg`, `0x103f40`), find the writer of `DAT_0010c888`, and find where `user_ctl` process nodes are registered. Run only if one names a concrete register or line.

## HANDOFF (E9345): what follows `uipc_stat_kernel.txt Created.` (static, no run)

- **Found.** The line is printed by `FUN_00102228` in `usr_full/kmod/osal_uipc.ko`, the OSAL UIPC stat dump. It
  creates `/tmp/uipc_stat_kernel.txt`, prints the line, then copies `/proc/osal/uipc` into the file in 128-byte
  steps. No printk follows on success, so the flat UART is expected from this code. Record: [E9345](../evidence/9345-a6700-f28-uipc-stat-dump-after-created-static.md), claim C979.
- **Not found.** No device register or MMIO is named. The possible wait is the `/proc/osal/uipc` read handler
  (not decoded yet). No confirming run was made, because the F28 rule requires a named awaited register.
- **Next.** Decode the `/proc/osal/uipc` read handler in `osal_uipc.ko` (static). Run only if it names a concrete
  register, using `--stop-on-uart` and `--stall-after 60` on the `emmc-full-live2` base.

## HANDOFF (E9344): F28 root-status W1C moves the boot one line

- **Done.** The opt-in `pcie-rtsta-w1c` (default off, requires `pcie-ep=on`) makes DBI
  0x90 bit 16 (PME Status) write-1-to-clear and bit 17 (PME Pending) read-only. The
  `pcie_pme_work_fn` poll loop is gone with the flag. The boot moves one uart line past
  `[UDTR_MEDIA] end` to `uipc_stat_kernel.txt Created.` (guest 168.73 s), then stays flat
  for 40 s wall. The control stops at the 454-line, 34,916-byte endpoint. Record: [E9344](../evidence/9344-a6700-f28-pcie-rtsta-w1c-opt-in.md), claim C977.
- **Caveat.** A 40 s flat window is a gate, not proof of a fix or of a hang. The awaited
  condition after `uipc_stat_kernel.txt Created.` is not identified.
- **Next.** Identify the code that prints `uipc_stat_kernel.txt Created.` and the next
  awaited step (static: Image and model logs, no run). Then rerun with
  `tools.research.a6700_run --stop-on-uart <marker> --stall-after 60` or longer, because
  the boot pauses at least 20 s (E9343).

## Recent handoffs (E9336–E9343)

- **F12, 0x0330 (E9341).** The head-27 `0x92840747` cmd `0x0330` receiver is the CP-side
  ADF audio output path in `cpapp-b`: the string `[ADF]SET_VOLUME Err msg->vol` sits at
  `0x1762e8`, next to the SET_OUTPUT error strings and `SendComp replyId`. The status
  path is not decoded (no function boundary at `0x1762e8` in the raw image). No ACK was
  added. Do not send a zero reply to a reply-required row. Sender and reply contract:
  [E9339](../evidence/9339-a6700-svc92840747-cmd-0330-set-volume-reply-contract.md); receiver:
  [E9341](../evidence/9341-a6700-svc92840747-cmd-0330-cp-handler-ownership.md).
- **F25, CAM_INIT (E9342).** Observer-free runs to 180 s and 300 s keep the IDT TOP gate
  `0x17AF0D8` at 1. The boot log is byte-identical to E9316 and ends at `ADAM_BOOT`. No
  CAM_INIT completion is observed. The blocker after the `ADAM_BOOT` end is not located:
  it needs a PC-sampling observer, which needs its own go-ahead. Record: [E9342](../evidence/9342-a6700-caminit-observer-free-180-300.md), claim C976.
- **Tooling (E9343).** `tools/research/a6700_run.py` gains `--stop-on-uart`, `--fail-on-uart`,
  `--stall-after`, `--max-wall` (default 120 s) and a `verdict` field in `summary.json`.
  The 20 s stall gate fired at guest 15.44 s while the guest continued, so 20 s is too
  short. Record: [E9343](../evidence/9343-a6700-run-early-exit-gates.md), claim C978.
- **F12, earlier (E9338–E9339).** The head-56 `0x909A015A` cmd `0x0127` row is acked as an
  opt-in ACK under `cp-adf-svc909a-0127`. The head-27 `0x0330` sender is a verified blocking
  RPC with a 12-byte reply and status `u32[+0x08]` (0 = success).

## Repository state

| Item | Value |
| --- | --- |
| Branch | `feat/a6700-tooling-crossplatform` (not pushed) |
| Map | newest registered record E9351; records E9340–E9351 are registered in `docs/map/sources/qemu-a6700.toml` (claims C975–C985) |
| Full suite | Not re-run for E9340–E9344. Newest green receipt: `artifacts/a6700-boot/analysis/full-suite-e9304-dev-rerun.log`, `Ran 4537 tests`, `OK (skipped=500)`. Guardrails green: `tests.test_knowledge_map`, `tests.test_research_status_sync`, `tests.test_agents_md_archive_integrity`, `tests.test_repository_layout` |
| QEMU binaries | `artifacts/a6700-boot/qemu-snapshots/`. Each receipt pins its binary hash in its own record. The E9344 build is `qemu-system-aarch64-rtsta-w1c` |

`artifacts/` is git-ignored. The run directories and snapshots on this host are the
receipts.

## Ranked next steps

1. **F28 boundary after `uipc_stat_kernel.txt Created.`** Static first (Image, model logs,
   no run). Then one observer-free run with `--stop-on-uart` and `--stall-after 60` or
   longer. Never accept a flat window as a stop without that run.
2. **F12 reply status.** Decode the `0x0330` status path from the `0x1762e8` handler
   string (E9341). Only with a deterministic, codec-independent status may a default-off
   exact opt-in be added. Otherwise stop at head 27.
3. **F25 blocker after `ADAM_BOOT`.** E9350: the catch-all trace (`mmio-trace=on`, observer-free)
   shows a sustained `0xF1054000` poll from the masked-wait routine `0x62D520` (callers in the
   OSPI/loader area); the device, its producer and the boot-log anchor are open. Static next steps
   are in E9350 section 9. E9351 registers the CONFIG idle model. E9353 (C987) adds plain read-back storage for the ten readback waits (all match) and refuses the next polled status: the `+0x90` command status after the RDSR start (opcode 0x05 [I]), which needs a flash status producer that no declared input provides. The PHY-ready bit `+0xBC` bit 15 comes after it. A boot-log anchor needs an HMP dump (go-ahead); PC sampling needs a
   go-ahead too (E9211).
4. **F17 two-side link run.** A real `--side both` run on a host with at least 8 GiB
   free, or with reduced machine RAM: the E9255 refusal was 6.02 GiB of guest RAM against
   5.59 GiB reclaimable. Keep the CP guest alive past the first AP bank-A publish, then
   record the relocated WRITE, the CP `READ_RESP` and the lockstep ack.

Still open, not ranked here: F26 DWC3 M2 needs a diagnostic go-ahead (`-d unimp` plus a
read trace changes the observer); F27 needs the `Backup_read_multi` decode and the
root-`0x20` stand-in record; F23 continues the W1–W25 windows from the `0xF3820000`
census. Do not start M2 before the go-ahead.

## Known limits to keep visible

- The map's `deep_reviewed` list (`docs/map/sources/qemu-a6700.toml`) covers E9205–E9244,
  E9259, E9290–E9304 and E9308–E9316. E9245–E9258, E9260–E9289 and E9305–E9307 were
  registered from their opening, result and correction passages only.
- The E9295 WRITE frames show that the link received them. They do not show AP
  acceptance or ordering (H20).
- The eMMC CID value and the rm2 root binding are simulator stand-ins `[A]`, not
  hardware evidence.
- The VFX completion source has no receipt; the earlier 'blocked on VFX' claim
  (E9286) is not backed by a run (E9290 section 3.3).
- The `sabin/idt_cam.bin` preload is loaded from the pinned `/system` file, not a CP
  store. It is an AP/loader input and the E9315 result holds only for that input.
- The F28 PME model (E9344) is an opt-in contract for the root-status word only. It is
  not a claim about real PCIe hardware.

## Reproduce the current CP state

Use a fresh run directory. Exact flags and hashes are in each record: E9344 (the
`pcie-rtsta-w1c` runs), E9315 (the preload run and its no-preload control), E9295 (the
link bell run with `--cp-link`), E9291 (the RdcL0 census order), E9297 (the CAM_INIT
static check). The expected fail-closed stop with the E9281 flag set and no
`cp-rdcl0-groups` is `0xF3410158` at PC `0x0076CA86` (the RdcL0 group, not an AIF block).

## Session hygiene

- One QEMU-owning agent per gdb port; the CP runner uses no gdbstub.
- Read `docs/A6700_SESSION_SETUP.md` §2.7/§3 before Ghidra or QEMU work, and
  `docs/A6700_ADDRESS_MAP.md` for address conversions.
- Ghidra (`ghidra_mcp status --all`): 8089 `a6700-headless` (incl. `/cp/cpapp-b.bin`,
  `ARM:LE:32:v7`, base `0x108000`), 8090 `a6700-appfw-full`, 8091 `a6700-cp`
  (`/cpapp-b.bin`), 8092 AArch64 loaders on demand; MCP servers `ghidra`, `ghidra-appfw`,
  `ghidra-cp`.
- Preserve failed receipts. No camera, USB, SD or host `/dev/mem` access in ordinary
  simulator work.

