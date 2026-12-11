# E9795 - the VPH_LINE / input-16 contract is decoded: input 16 binds record 0x16E7088 to sys-event 1 on armed channel 5, and the model stays deferred without a consumer

**Date:** 2026-12-11
**Frontier row:** F29-H10 (progressed; row stays OPEN)
**Kind:** static decode (Ghidra `cpapp-b.bin`, read-only) + existing run receipt
**Status of the model:** NOT implemented this round - deferred by the row's own discriminator.

## Question

Row F29-H10 (priority `low`): "VPH_LINE -> VFC3 and unit-2 router input 16
(sys-event 1, DevPanel row 1) are unmodelled. VFC3 would count VPH_LINE frames,
and input 16 would be raised by each VPH_LINE tick, as input 15 is raised by
VPH_PNL (E9644 section 2, [I])." Owner_note: "no row yet needs input 16".
Discriminator: `kind = "trace-query"`, "a run is needed only if a row starts to
depend on input 16". Camera access is unavailable this session, so the static
route is taken.

## Prior state

- E9644 [O]: unit-2 enable 0x7D (channels 0,2,3,4,5,6); "channel 6 is input 15,
  armed"; SYS_EVENT notify handler `0x1E396C` maps event 0 -> class 0 -> VFC2 and
  event 1 -> class 1 -> VFC3; "sys-event 0 is input 15, sys-event 1 is input 16" [O].
- E9644 [I]: VFC2 counts VPH_PNL frames, VFC3 counts VPH_LINE frames (test-case
  `0x24B` pairs VFC9+VFC2 with VPH_PNL enable `0xB8179C(1)`; test-case `0x24C`
  pairs VFC3+VPH_LINE enable `0xB818B2(1)`).
- E9779 decoded the unit-2 router record table (`FUN_006A7FE0`, ledger
  `Unit2_Router_Record_Init`): six 0x14-byte records at `0x16E7038..0x16E709C`,
  record `0x16E7074` (input 15) -> `VDF_SysEventNotifyIsr(0)`. Its header-layout
  description ("{record_ptr, A, B, C, 1}") did not reconcile with the walker.

## Finding 1 - the walker resolves the record-table layout [O]

`FUN_006A78A6` (ledger `Unit2_Router_Record_Arm`) is the ground truth for how the
arm records are read. It sets `puVar3 = 0x16E6FC8`, strides 5 words, and each
iteration calls `FUN_00795736(puVar3[-1], *puVar3, puVar3[1], puVar3[2])` =
**(A, B, C, record_ptr)**, skipping the 5th word of each 5-word header. Records
bind by the ptr field (4th word), **not** by index. Reading the six groups:

| iter | A | B | input (B%32) | channel (A&7) | group (A>>3) | record | handler |
|------|------|------|------|------|------|--------------|--------------|
| 0 | 0x13 | 0x54 | 20 | 3 | 2 | 0x16E7038 | - |
| 1 | 0x0e | 0x3e | 30 | 6 | 1 | 0x16E704C | - |
| 2 | 0x05 | 0x1d | 29 | 5 | 0 | 0x16E7060 | - |
| 3 | 0x16 | 0x4f | **15** | 6 | 2 | 0x16E7074 | **sys-event 0** |
| 4 | 0x15 | 0x50 | **16** | 5 | 2 | 0x16E7088 | **sys-event 1** |
| 5 | 0x14 | 0x4e | 14 | 4 | 2 | 0x16E709C | sys-event 9 |

So **[O] input 16 <-> record `0x16E7088` <-> sys-event 1** (handler stub
`0x6A789A` = `VDF_SysEventNotifyIsr(1)`), on **unit-2 channel 5** (A&7 = 5,
group 2). Unit-2 enable 0x7D = bits {0,2,3,4,5,6}; **bit 5 is set, so input 16
is armed at boot.** This confirms E9644 [O] ("sys-event 1 is input 16") at the
record/channel level. The (A,B,C) values for the input-15/16 records agree with
E9779's stated values; only the header word-order description differs - the
walker reads {A, B, C, ptr} with ptr as the 4th word, not the 1st.

## Finding 2 - firmware enables VPH_LINE (existing receipt) [O]

`cp/stderr.log` of the `e9792-c1` run (the current default-on tree): firmware
writes `MTG +0x9a8 = 0x000dbf23`, then `+0x9ac = 0x00000001` (window), then
`+0x9a8 = 0x800dbf23` (enable bit 31 set). So firmware **enables VPH_LINE with
the same period word 0x800DBF23 (900,900 clocks) as VPH_PNL**. The cp-vph-sync
model logs VPH_LINE "log only [A]" and does not tick it. VPH_LINE lives in the
VPH block (`0xF54109A8`, adjacent to VPH_PNL `0xF54109A0`), so the E9648/E9794
54 MHz VPH-family reading applies (16.683 ms tick), symmetric to VPH_PNL.

## Contract and disposition

**[I-strong] contract (E9644 s2 + this decode):** VFC3 counts VPH_LINE frames and
input 16 is raised by each VPH_LINE tick, symmetric to the verified VPH_PNL /
input-15 model (`cp-vph-pnl-frame`, E9644/E9793). The wiring is now confirmed [O]
at the record/channel level (input 16 armed on channel 5, bound to sys-event 1);
the counting semantics (VFC3 <- VPH_LINE) stay E9644 [I] from the test-case
pairing and the SYS_EVENT class table (event 1 -> class 1 -> VFC3).

**Disposition - model deferred, row stays OPEN.** The row's owner_note and
discriminator defer this work: "no row yet needs input 16", "a run is needed only
if a row starts to depend on input 16". The sys-event-1 effect (VFC3 read +
status bit at `0xB7F510`) is inert in the co-sim window - no consumer raises or
reads it. Implementing the model now would be speculative work against the row's
own framing, and the verification run (the discriminator's trace-query) cannot
show any behaviour change while the effect is inert. The contract is therefore
recorded here as decoded and confirmed; the model implementation + verification
run are deferred until a row depends on input 16.

**Implementation sketch for when it is needed** (mirrors `cp-vph-pnl-frame`): a
second VPH tick source on `0xF54109A8` (period `cp_vphs_period_ns`, 54 MHz), on
each tick increment VFC3 MAIN_L (while the matching VFC_EN bit is set) and call
`cp_vphs_set_status(vph, 16)`; gate behind a DEFON contract, default-on per the
owner decision, with a bounded finding run and receipt.

## Limits

- Static decode only; Ghidra MCP is read-only and reports `variant_ambiguous`
  (ARM v7 assumed). The record/channel binding is [O] from the walker; the
  VFC3-counts-VPH_LINE semantics remain [I] (E9644).
- No run was performed (the discriminator is conditional and no row depends on
  input 16). No machine-code change this round.
- The header word-order clarification does not retract E9779's key results
  (input 15 -> record 0x16E7074 -> sys-event 0); it only corrects the layout
  description.
