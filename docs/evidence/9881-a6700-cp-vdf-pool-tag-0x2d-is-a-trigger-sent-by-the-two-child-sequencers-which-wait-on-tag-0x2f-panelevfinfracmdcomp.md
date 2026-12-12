# E9881 - VDF pool tags: tag 0x2D is a Trigger sent by the two child sequencers of the boot panel-out record, which wait on tag 0x2F (`PanelEvfInfraCmdComp`)

**Date:** 2026-12-12 · **Round:** E9881 (answers the E9879 next boundary) · **Type:** static decode of `cpapp-b.bin` plus offline queries on `gate-e9874-cold`, `gate-e9880-r1` and the rungs `e9874c-e20000` / `e9874c-e40000`; no run, no camera, no machine change.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown.

Id note: `knowledge_map next-ids` printed E9883; this record uses **E9881**, the id of its working notes `notes/e9881/vdf-tags.md` (git-ignored, with `scripts/`).

## Inputs and tools

CP image `cpapp-b.bin` (Thumb, VA = file offset + `0x108000`); `a6700_trace callers 0x6CEF26`, `sends`, `never-ran`; rung reads of `e9874c-e40000` (epoch 40000); static scans of the senders (`scan_r1.py`, `senders.py`).

## 1 What a tag is [O]

A tag is the wait kind of a pooled VDF record: byte `rec+8` (second kind byte `rec+9`). `VDF::SubsystemFactory::walkPoolByTag` `0x6D138C` marks every pool record whose kind equals the tag, then runs phase 2 for it. The thunk `0x6CEF34` is the tail `bx r3` inside `VDF::MsgAccessor::forwardWalk` `0x6CEF26` (accessor vtable `0xD06B34` slot `+0x78`); `a6700_trace callers 0x6CEF26` gives every call site. Tag table (all sites call `forwardWalk`; counts in `gate-e9874-cold`):

| tag | call site | count | meaning |
|---|---|---|---|
| 0x2 | `0x1F5980` (SystemCmdSysv Execute) | 3575 | one per sys-event notify (the ISR `0x1E396C` posts to `0x9059000E`) [I] |
| 0x2 | `0x1F8A1E` (DevPanelCmdOutv Execute) | 10725 | tag-2 walk gated by `[[fb+4]+0x30] == 0` (runs because `cp-vph-pnl-frame` is on) |
| 0x25 | `0x1F8A06` (same function) | 10725 | first-stage walk of every Outv execute |
| 0x6 | `0x6CB0E2` (PinMemMgrCmdPinSendComp) | 4 | pin send completion [I] |
| 0x9 | `0x1F3108` | 1 | one-shot at epoch ~370, not identified |
| 0x30 | `0x6B3986` / `0x6B39C2` (SetPanelBrightness Execute) and `PanelEvfInfraCmdComp` | 2 + 3 | brightness command completion |
| 0x2F | `PanelEvfInfraCmdComp` `0x1FE578` only (payload `+4 == 0x10000000`) | 0 (before E9882) | device completion of the PanelEvf out-select command |

## 2 Tag 0x2D [O/I]

- [O] The record that blocks the AP's SetPanelOut chain, `0x012016E8`, is parked on kind `0x2D` by `VdfDisplayCmdSetPanelOut` Execute at `0x6B4B9C` (`vt+0x80(0x2D, 0)`, once at epoch ~377). It is the PARENT of two child commands that the same Execute posted to DataflowInfra `0x9059000E` with `0x6B50B0`: stage 1 = `DevPanelCmdSetPanelOutSequencer` (header `{0x2001,0xF00A}`), stage 2 = the EVF sequencer (`{0x2001,0xF00C}`). Pool state in rung `e9874c-e40000`: subsystem `0x1201540` holds the parent (kind `0x2D`), `0x1239438` holds child F00A (record `0x012395E0`, kind `0x2F`, type `0x22`), `0x1230AA8` holds child F00C (record `0x01230C50`, kind `0x2F`).
- [I] Tag `0x2D` is a Trigger (`VDF::SystemCmdTrigger`, `{0x2001,0xF002}`) that the CHILDREN send to DataflowInfra when they finish: `OtherBlockAccessor::send` `0x1FE904` (singleton `0x010C4C3C`) with r1 = `0x2D` and payload `{this+0xC, 5}` at `0x6BFB0C` (child type `0x22`, only after its own wake-up tag `0x2F` delivered a status that is not 1 or 2) and at other sites of the sub-steps and the sequencer. The parent's phase 2 clears the stage bit from `[fb+4]` (initial 3) at `0x6B4BAA..0x6B4BE0` and ends when both bits are cleared.
- [O] The children wait on kind `0x2F`. Kind `0x2F` has no constant sender: `OtherBlockAccessor::send` never gets r1 = `0x2F`. It comes from `VDF::PanelEvfInfraCmdComp` (vtable `0xD069D8`, header `{0x2001,0xF015}`, Execute `0x1FE578`): payload word `+4 == 0x10000000` gives tag `0x2F`, `== 0x20000000` gives tag `0x30`. The child sequencers send the `0x10000000` command to a PanelEvf infra channel with `0x6CDAA0` (mailboxes `0x027D0727..2B`, five channels; the Panel child to `0x027D0728` at ~378, the EVF child to `0x027D0727` at ~379) and wait for the channel's completion, which the DataflowInfra receive loop (`0x1FF3A2`, id range `0x027D0727..2B`) turns into the `PanelEvfInfraCmdComp` record.
- [O] That completion never arrives in the E9874 lineage: `0x1FE578` ran 0 times in `gate-e9874-cold` and `gate-e9880-r1`, `0x6BFAC8` never ran, no message with id `0x027D07xx` reaches queue `0x9059000E`. The channel objects `0x01200030`, `0x01200190`, `0x012002F0`, `0x01200450`, `0x012005B0` are each run by one generic driver task body `0x1D9A84` (tasks `0x2C..0x30`). In the rung task `0x2C` waits `wai_flg` flag `0x11` (pattern `0x1F`) and task `0x2E` waits flag `0xF` (pattern `0x40`).

## 3 Tag 0x0B [O/I]

AP SetPanelOut records get kind `0x0B` from Activate and type `0x90` because the stalled boot record is in the `0x0100` chain (E9879). Three emitters send Trigger `0x0B`: `0x6D0CC4`, `0x1FC8D0` (`[VDF]0_Sub0/1/2Pin` handler) and `0x6C7C58` (PinMemMgrCmdRecv Execute). [I] The `0x0B` mechanism is separate from `0x2D` (display pin/pipeline events); whether `0x0B` arrives with the boot record cleared is open [U].

## 4 Missing-model check (playbook 2d) [O/I]

- [O] The missing producer is the PanelEvf channel reply. `set_flg` was logged for neither flag `0x11` nor `0xF` with the gate that was used; that gate watched `iset_flg` (`0x5DD6B4`) only, so task-context setters (`set_flg` `0x5DD46C`) were not covered (see E9882).
- [O] `a6700_trace irqs --enabled-never-raised` cannot discriminate (the CP trace has no IRQ delivery in that table). INVENTORY has no row for the PanelEvf channel drivers.
- [I] Class A11 (waiting state machine whose release is an external event) feeding a possibly missing model.

## 5 Prediction (written before E9882) [I]

If the channel completion is produced: `0x1FE578` runs for the child and walks tag `0x2F`; the children re-enter `0x6BFA1E` at `0x6BFAC8` and send Trigger `0x2D`; the parent clears `[fb+4]` (3 to 0) and completes; the AP record count becomes 0 and Activate takes the `0x11` type path instead of `0x90`; Execute `0x1F2838` and the sequencer `0x1F98C8` run for the AP request and `SetOutSel` moves. E9882 tested this.

## Supersedes

- E9879 section 3 "[U] Who emits tag `0x2D`" and its next boundary (the emitter search): answered by sections 1 to 2 (a dated note is added to the E9879 record).
- The E9879 statement that the thunk caller "is not a direct BL" stays correct; the callers are listed by `a6700_trace callers 0x6CEF26`.

## Failures and limits

No run was made. The gate list for a later run (gates on `0x6CDAA0`, `0x1D93F2`, `0x1D9472`, `set_flg` and `iset_flg`, `wai_flg` `0x5DDBD4`, `0x1FF3A2`, `0x1FE578`) was written but not run here. Static findings marked [I] are not proved by a record-state read.

## Next boundary

Which peer or device completes the channel command (E9882).
