# E9629 - owner live dumps: no display or DevPanel activity is named in either capture, the AP send chain for 0x0119 is static and linear, and the real-camera 0x0119 completion is not decided

- **Superseded in part by:** E9637 section 7, item 3 (the park of the 0x0119 request is unconditional, so a real camera that dispatches the child must also release the entry through R1 or R2; section 2 here is narrowed, not withdrawn).
- **Date:** 2026-12-09. **Scope:** owner live AP captures (two dumps, read for counts and labels only; no dump content is copied here), static `appFw.so` decode (read-only Capstone, `tools.research.a6700_disasm`), and the existing records E9616 to E9628. No camera, USB, SD or `/dev/mem` access. No QEMU run. No tracked-file edit. No commit.
- **Labels:** [O] observed (dump count or label, offline decode, or an existing record); [I] inference; [A] owner-reported (the owner's account of the camera's physical state); [U] undetermined; [O-neg] zero hits.
- **Identities:** the owner dumps are `artifacts/dumps/a6700-live-2026-12-06-state-2/` and `...-state-3/` (kernel-only snapshot and warm-boot user-space snapshot). The AP image is `appFw.so`, Ghidra image base `0x00100000`; Ghidra address = ELF VA + `0x100000`.
- **Related:** E9616 (AP gates), E9618 (the child dispatch and `this+0x2EC`), E9620 (the parked `0x0119`), E9622 (the K byte), E9625 (the INTID and row tables), E9626 and E9627 (unit-2 inputs and the group helper), E9628 (LineOut and HDMI vtables). E9211.
- **Helpers (git-ignored, not tracked):** `artifacts/a6700-boot/analysis/notes/e9629/scripts/thr_ticks.py` (per-thread CPU ticks), `irq_delta.py` (per-IRQ deltas between two snapshots), `friction_add.py`.

## 0. Answer in short

1. [O] The two dumps are different kinds of capture. **state-2** is a kernel-only snapshot (192 process files, each with one thread, no user-space process), taken about 6625 s after kernel start. **state-3** begins with a `WARMBOOT` line (dmesg at 2.67 s) and holds the user-space `im.elf` process with 202 threads, taken 39.6 s to 50.7 s after kernel start. Neither dmesg contains a cold-boot start.
2. [O] No display, panel, vsync, HDMI or LCD name appears in either dmesg or in the interrupt listing. The only display-named AP threads are `SeqQueueHdmiCon` and `SeqQueueDispSwi`; both have 0 CPU ticks in state-3.
3. [O] The dumps cannot show a reply, a parked request or AWAIT<1> for 0x0119, and they contain no DevPanel line.
4. [O] The AP send chain for 0x0119 is static and linear: the AWAIT<1> child `0x3228b60` reads the panel mode from `this+0x2EC`, calls the category wrapper `0x3494bc4`, which calls the 0x0119 builder `0x34b198c`. No branch on a hardware input precedes the send in the child. The child has no direct caller (its caller is a table dispatch).
5. [I] So, on the evidence available, the AP does not skip the 0x0119 request in the captured state. Either the DevPanel reply is produced on the real camera, or the child is not dispatched there. The dumps do not decide between these.
6. [O] Unit-2 inputs 14, 15 and 16 feed rows 8, 1 and 0 (events 9, 1 and 0). None of these rows has an INTID of its own (E9625). Their subscribers are the notify stubs only, so the group names no hardware block.
7. [O-neg] No hardware model is supported. The source of unit-2 input 15 and its period remain unidentified. No run was made.

## 1. Live AP evidence

### 1.1 Dump identity [O]

| dump | kernel uptime at capture | dmesg start | user space | interrupt window |
| --- | --- | --- | --- | --- |
| state-2 | 6625.32 s to 6660.48 s (35.16 s) | ring tail (timestamps near 1981 s), no WARMBOOT line; 164 `UDIF: resume` pairs and 20 LIRO lines (suspend and resume cycles) | none: 192 pid files, 1 thread each | 35.16 s |
| state-3 | 39.60 s to 50.66 s (11.06 s) | starts with `WARMBOOT` (2.67 s), then four CPUs brought up, `UDIF: resume start/end` for each module | `im.elf` (pid 534) with 202 threads, plus `AppFw`, `RemotePresenter`, `sshd`, `dhcpcd`, `init2` | 11.06 s |

- [O] The real AP boot path captured in state-3 is a warm-boot path that resumes modules and then starts user space. The sequence_boot code runs in user space (`im.elf` threads). Whether sequence_boot or sequence_cold_boot ran is not visible [U].

### 1.2 Thread evidence (state-3, the `im.elf` task list) [O]

- 202 threads, all in state `S`. A snapshot shows no stack or wait channel, so AWAIT<1> cannot be seen directly.
- 51 threads have nonzero user-plus-system ticks. Start times: `im.elf` 1.70 s, `AppFw` 3.97 s, the Seq queue family 4.40 s.
- Seq queues (34 threads): 8 ran. The ones that ran are `SeqQueueCommon` (106 ticks), `SeqQueueNetwork` (11), `SeqQueueMedia` (12), `SeqQueueVgaCach`, `SeqQueueGetVers`, `SeqQueueApo`, plus pool threads `SeqThreadPool2` and `SeqThreadPool3`. Zero ticks: `SeqQueueHdmiCon`, `SeqQueueDispSwi`, `SeqQueueSetYuvO`, `SeqQueueWaitSeq`, `SeqQueueSelfTim`, `SeqQueueAutoRev` and 20 other queues [O].
- The `AppFw` thread ran (172 ticks). The `im.elf` main thread has 979 system ticks against 32 user ticks [O]. The high system time is not explained by these files [U].
- [I] The zero-tick HDMI and display-switch queues are consistent with no HDMI work in the window. This does not show that the base LineOut class is idle (section 5).

### 1.3 Interrupt rates [O]

Window rates from two snapshots per dump. The PCIe lines are the AP side of the AP-CP link (the CP is the endpoint).

| line (label) | state-2 window (35.16 s) | state-3 window (11.06 s) |
| --- | --- | --- |
| 91 `pcie_ep_int_hi` | 306 (8.7/s) | 305 (27.6/s) |
| 92 `pcie_ep_int_lo` | 409 (11.6/s) | 416 (37.6/s) |
| 198 shared PCIe DMAC, PME and AER | 1403 (39.9/s) | 1410 (127/s) |
| 264 `liro-264` | 510 (14.5/s) | 509 (46/s) |
| 27 `arch_timer` (all CPUs) | 6802 (193/s) | 6746 (610/s) |
| 232 `hwtimer0` | 1617 (46/s) | 1600 (145/s) |
| 210 `mmc2` | 317 | 580 |

- [O] Every `liro-N` line other than 264 is zero or near zero in both windows. No liro line is named for display or vsync.
- [O] The 330d-* lines (113, 115, 119, 145, 152) are unnamed in the dumps; line 152 moves by 7 in state-3 and by 1 in state-2. Their function is unknown [U].
- [O] Comparison with the C9129 figures (60 and 81 per second for lines 91 and 92, 276 per second for line 198): those rates do not match either window here (state-3 gives 27.6, 37.6 and 127 per second). Cause [U]: a different dump, a whole-uptime average, or a different window. C9129 is not superseded by this record until that is settled.
- [I] The link rate is three to four times higher in state-3 than in state-2. The activity is not steady between the dumps.

### 1.4 Owner-reported physical state and the GPIO dump [A, O]

- [A] Owner-reported for both dumps: monitor folded against the body, display facing out and visible, no HDMI cable.
- [O] The GPIO register snapshot differs between state-2 and state-3 in six RDATA rows and one WDATA row, on the ports 00, 04, 10, 17 and 18. The differences are single-bit changes. The bit values are not copied here.
- [O] Port 18 is the port the co-sim uses for the CP bell (`p18-bell-mask`). The changed bit on port 18 is not one of the model's bell bits [I].
- [U] The dumps carry no port-to-function mapping, so the panel or hinge source cannot be named from them. The owner state cannot be linked to a bit [U].

## 2. Did 0x0119 complete on the real camera

- [O] No dmesg, interrupt or thread line in the dumps names DevPanel, panel reverse or the 0x0119 reply.
- [O] The Seq queue that carries the sequence work (`SeqQueueCommon`) ran, and the display queues did not.
- [I] The owner's camera boots and shows the display [A]. If the AP blocked forever in AWAIT<1>, user space would not reach a live display. So on the real camera either the DevPanel reply arrives, or the child is not dispatched. This is an argument, not an observation.
- [U] Whether state-3 is before or after the child. The dump is 39 s to 50 s after start, and the child is at the 213 M icount point of the co-sim (E9618), which the dump cannot date.

## 3. What the AP sends around 0x0119 (static, `appFw.so`)

| step | ELF VA | what it does | label |
| --- | --- | --- | --- |
| sequence_boot run | `0x3230fd8` (vtable slot 2) | reads `+0x20c..+0x228`, logs, calls run_i | [O] E9618 |
| run_i | `0x322dfa4` | 3085 instructions; calls the logger, `0x0371c050`, `0x03328e50` and others, and an 0x0329 sender path | [O] listing |
| 0x0329 sender | `0x322b710`, called once from `0x322c6ac` | sends class-2004 ADF 0x0329 before the panel send (E9618: 18 hits, icount 34 M to 205 M) | [O] E9618, E9616 |
| AWAIT<1> child | `0x3228b60` | `ldr w0,[x0,#0x2ec]` (panel mode of the sequence object) into a local; `bl 0x3494bc4`; `ret` | [O] decode |
| category wrapper | `0x3494bc4` | `bl 0x3618384` (logger, id 0x41), then `bl 0x34b198c` | [O] |
| 0x0119 builder | `0x34b198c` | builds the 28-byte message: command 0x0119, length 0x1c; msg+0xC zeroed (E9622) | [O] E9622 |
| second caller | `0x346a2cc` via `0x346a354` | calls `0x3494bc4` after a `cbnz w0` guard and a `cbz w6`, log id 0x43 | [O] decode; caller role [U] |

- [O] `+0x2EC` is the mode value that E9618 found at 2 before rung e9575-e32500. The child reads it, and the mode table of E9622 turns it into the body bytes. All modes park in the DevPanel (K = 0; E9622).
- [O] Before 0x0119, the 0x0329 sends occur (18 in the co-sim). After 0x0119, no ADF send is observed in the parked path. AWAIT<1> blocks run_i until the child returns, so later ids are not sent in the co-sim. The ids that follow in run_i are not decoded here [U].
- [O-neg] No conditional branch on a hardware input or GPIO reading in the child before the send.
- [U] Which dispatcher reaches the child (table or vtable slot), and so whether the real camera dispatches it. No direct xref to `0x3228b60` exists.
- [U] Who writes `this+0x2EC` (the E9618 candidates remain open).
- Not done: an enumeration of run_i's ADF sends after the AWAIT point. That needs a per-call id trace and is the next static step.

## 4. Unit-2 inputs 14, 15 and 16

| input | event | router record | row | state (`CB4D20[row]`) | INTID | stub |
| --- | --- | --- | --- | --- | --- | --- |
| 14 | 78 (sys-event 9) | channel 4 (slot 20) | 8 | 9 | none | `0x6A78A1` |
| 15 | 79 (sys-event 0) | channel 6 (slot 22) | 0 | 0 | none | `0x6A7895` |
| 16 | 80 (sys-event 1) | channel 5 (slot 21) | 1 | 1 | none | `0x6A789B` |

- [O] The unit-2 router is entered through INTID `0x29` (INT_NO_FRC2, E9626 section 1) for every pulse. That INTID name is the only block name the firmware records for this router.
- [O] Rows 0, 1 and 8 have no INTID handler and no INTNO slot. Their subscribers are the notify stub pointers written by the builder `0x6A7FE0` (E9625 section 2). The invoker of those stub pointers is not found [U].
- [O] Channels 4 and 5 (inputs 14 and 16) and channel 6 (input 15) are never pulsed in the co-sim window (E9626 g3, E9637 g6).
- [I] The three inputs share a block of the source hardware. The firmware writes only the channel select and the input flag (E9627 section 2).
- [U] No subscriber of rows 1 and 8 is named by any decoded record. "Display or panel modules" as subscribers is not supported by a decoded path.

## 5. Check of E9628's claim (LineOut and HDMI idle without HDMI)

- [O] E9628: the VPH_LINE caller `0x6BEF0B` is slot 25 of `DevCmdSetLineOutSequencer`, and the HDMI variant inherits it unchanged. So the base class is not HDMI-only.
- [O] The HdmiCon and DispSwi queues have zero ticks in the real capture (section 1.2). That is consistent with no HDMI work.
- **Verdict: not verified and not refuted.** The base-class slot-25 path is reached without HDMI, and an idle HDMI queue does not idle the base class. The claim "idle without HDMI" needs the dispatch of slot 25 on the base class, which is not decoded (E9628 section 3) [U].

## 6. Sys-event 0 and the release gap

- [O] E9622 and E9620: even if sys-event 0 fires and sends a message to the DevPanel queue, the parked DevPanel record is released only by the sweep at the tail of a kind-1 execute. No DevPanel arm writes kind 1. So a sys-event 0 message releases the record only if it produces kind 1 on the DevPanel subsystem, which is not decoded [U].
- [I] The unit-2 input-15 pulse is the first link, but it is not sufficient on its own. The release chain is a second gap.
- [O-neg] No evidence names the hardware source of input 15, its period, or a register bit that raises it. No candidate is better supported than the others (E9626 section 5, E9627, E9628).

## 7. Hardware model

- [O-neg] Not warranted. A model needs the register (unit-2 base `0xF4850000`, channel-6 status bit at `+0x04`, bit 6, read-only per E9627), the INTID (`0x29`, already the router entry) and the period. The source is unnamed, so any pulse model would be a stand-in, which the brief forbids.
- [I] If a model is later justified by a real-camera capture, the candidate measurement is the PCIe link activity (lines 91, 92 and 198). That is measured here, but it is not the router input.

## 8. Runs

- No run in this record. The existing runs already answer the in-window questions: E9626 g1, E9627 g3, E9628 g4b, E9629 g5 and E9637 g6 (rung `e9590`) show 0 hits for channel 6, the VPH_LINE setter and its three callers, and 813 notify(5) hits. The send chain (0x0329 and 0x0119) is in those runs (E9618 and E9620).
- [I] A future run to test the sys-event 0 release cannot use the co-sim alone, because the sys-event 0 source is not modelled. The child dispatch question is already answered in the co-sim (CHILD_ENTRY 1 hit, E9618).
- No stop claim was made, so E9211 did not apply.

## 9. Open questions

1. [U] Is the AWAIT<1> child dispatched on the real camera (table or vtable, and under what condition)?
2. [U] The writer of `this+0x2EC`, and its value on the real camera (the dumps cannot show it).
3. [U] The ids sent after the AWAIT point in run_i (not decoded).
4. [U] The hardware source of unit-2 input 15 and its period. The port 18 change in the dumps is unmapped.
5. [U] The subscribers of rows 1 and 8.
6. [U] Whether a sys-event 0 message produces kind 1 on the DevPanel subsystem (the release gap, section 6).
7. [U] The C9129 rates (60, 81 and 276 per second) against the window rates in section 1.3.
