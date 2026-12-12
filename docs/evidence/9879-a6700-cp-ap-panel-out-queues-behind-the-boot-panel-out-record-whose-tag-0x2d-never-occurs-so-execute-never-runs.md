# E9879 - the AP panel-out command (ADF 0x0118) reaches the CP and is queued behind the boot panel-out record whose pool tag 0x2D never occurs, so Execute never runs; the out-select value 5 is a type-0x21 constant (corrects E9877)

**Date:** 2026-12-12 · **Round:** E9879 (follow-up of E9877, next boundary 1 to 3) · **Type:** static analysis plus two gated QEMU runs from a saved rung (`gate-e9879-r1`, `gate-e9880-r1`); no machine change, no camera access, no probe.

Labels: [O] observed (bytes, trace, run data), [I] inferred, [A] chosen, [U] unknown.

Id note: `knowledge_map next-ids` printed E9881 as the next free evidence id because notes folders `e9878` to `e9881` exist (`e9880` and `e9881` belong to other workers) and no record file exists for E9878 to E9880. This record uses **E9879**, the id of the working notes that hold the facts. The run names `gate-e9879-r1` and `gate-e9880-r1` keep their own numbers.

## Inputs and tools

- CP image `cpapp-b.bin` (Thumb, VA = file offset + `0x108000`). Binary tag `e9874-pull-slots-c27060da` (sha256 `c27060da40d5f9beeeb11ace32bca171da098f4ca8e25f9d63823378d77b7a0b`), preset `e9874-head`, `--like gate-e9874-cold` (same CP options), rung `e9874c-e20000` (healthy, not pinned by these runs; pinned earlier by E9877), `--trace cp`, epochs 20000..36000, no probe.
- Run 1 `gate-e9879-r1`: 200.8 s wall; CP gate file `e9879.cp_gates.txt` (the 67 old gates plus 26), AP gate file `e9879.ap_gates.txt` (osal send REGS window started with `after=E9874_AP_SET_PANEL_OUT max=60`). Run 2 `gate-e9880-r1`: 206.9 s wall; `e9880.cp_gates.txt` (run 1 set plus 12: `ACT_ENTRY`, `CNT_REC`, `CNT_RET`, `VT1C8`, `PHASE`, `EXEC`, `EVT`, `EVT_B`, `P2_MATCH`, `P2_RUN`, `SETOUTSEL_R14`, `SEQ`), same AP gates. Gate files and scripts are git-ignored data under `artifacts/a6700-boot/analysis/notes/e9879/scripts/`.
- Tools: `a6700_trace` (`never-ran`, `callers`, `who-wrote`), `a6700_refs`, `a6700_disasm`, `a6700_ram` on the rungs `e9874c-e20000` and `e9874c-e40000`, `a6700_cp_waits` (after installing `capstone` in the WSL repository interpreter, 2026-12-12; `--store` with the store root). Working notes (git-ignored): `notes/e9879/{panel-out-path,outsel-boot-value,run-gate-e9879-r1,activate-type90,phase2-trigger,run-gate-e9880-r1}.md`.

## 1 The AP command and the CP receive path [O/I]

- [O] The AP sends ADF command `0x0118` (`vdf_set_panel_out`, header `{0x200D, 0x0118, len 0x16, flag 0x8001}`, send-only) twice to queue `0x92840747`. Run `gate-e9879-r1`, AP message bytes `0d20 1801 1600 0180`, payload `03 00 01 00 00 00 00 00 00 01 00 00 01 00 ...`.
- [O] Path on the CP: DISP receiver task `0x1BBDD8` (loop `0x1BBE9E`) to the forwarder `0x1C2204`, jump table `0x1C22EA`, case `0x1C26A4` (cmd `0x0118` to function id `0x73`; cmd `0x0119` to `0x24`, `0x1C26AA`). The case runs twice. Then bbcon event `0x73` (`0x1BF5D2`), AsyncTask job `0x48` (`0x1A9514`), and `SendVDF_SetPanelOut` `0x1B605C` (SendVdfUtility.cpp). It logs `[DISP]:panel/evf/projector/...`, builds `{0x2001, 0x0100, len 0x10, flag 1}` and sends it with DFWRAP `0x69A72E` to DataflowInfra queue `0x9059000E`, then waits synchronously (`0x69A7A0`, timeout -1) for a 12-byte reply.
- [O] CP request payload `00 01 00 01 00 00 01 00` (request 1; request 2 ends `00 00`). [I] Fields by the log labels: panel 0, evf 1.
- [O] Replies: request 1 never gets one in the window; request 2 gets `{0x2001, 0x1100, len 0xc}` with status 2, path `0x1B6450` (r5 = -1), and the AP gets `0x1118` carrying -1. [I] The status 2 follows request 1 being outstanding (overlap rejection); not decided.
- [O] The path is not the F29 park: that is the `0x0119` message of the tag-2 walk (`{0x2001, 0x0101}`), a different command. The F29 flag `[[fb+4]+0x30]` is 0 in the rung (`cp-vph-pnl-frame` is on in the run spec) and the `0x0119` chain runs (`0x6C746A` x3, `0x1C1112` x3, `0x6C7280` x3).

## 2 The Activate emits DevCmd type 0x90 [O/I]

- [O] `VdfDisplayCmdSetPanelOut` (vtable `0xD03DC0`): slot 4 (kind 1, Activate) `0x6B3FFA` ran 3 times at boot (epochs 358..377) and once per AP request (2 in run 1, epoch ~33518 for the second); slot 5 (kind 2, Execute) `0x1F2838` ran 3 times at boot only and **0 times** after. Sequencer `0x1F98C8`, `SetOutSel` `0x6CFA8C` and the OSD post `0xBA525A` have 0 hits in both runs.
- [O] Gate `EMIT` (`0x6B420A` family): r1 = `0x90` for both requests. The Activate stores `M+8 := 0xB` (vt+0x74) on the accessor record M and chooses the type: `p[0] == 0 && p[1] == 0` gives `0x21`; else if `cnt != 0 || vt[0x1C8]() == 1` gives `0x90`; otherwise by payload `0x11`, `0x31` or `0x41`. Here `p[0] = 0`, `p[1] = 1`, `sb = sl = 0`.
- [O] `vt[0x1C8]` (`0x6CF522`: `return [[dev+0x18]+0x1C0]`) returns 0 (word `0x01205BB8` = 0 in both rungs; gate `VT1C8` r0 = 0 twice). `cnt` (`0x6B42E0`, the count of queued class-`0x2001` cmd-`0x0100` records) is 2 for every call (gate `CNT_RET`). So `cnt != 0` is the cause of type `0x90`.
- [I] Type `0x90` is a "decide at Execute" marker: Execute `0x1F2838` begins with `type = vt[0x30](); if type != 0x90 goto ...`, re-evaluates the payload and writes the final type `0x11`, `0x31` or `0x41` itself. The sequencer `0x1F98C8` only handles `0x10..0x50`. So `0x90` is not the cause; the open question is why the execute phase never runs.

## 3 Why Execute never runs: the record chain and the pool tag [O/I]

- [O] Run 2 `ACT_ENTRY`: the accessor record M is `0x01205890` for both requests. `CNT_REC`: the counted records are not M. Request 1 counts `0x012016E8` and `0x01201D28`; request 2 counts `0x012016E8` and `0x01201E68`. All have header `{0x2001, 0x0100}`. Records `0x01201D28` and `0x01201E68` have `+8 = 0x0B` (earlier AP requests, activated). **Record `0x012016E8`: `+8 = 0x2D`, `+0xC = 0x00220002`, payload all zero (same in rung `e9874c-e40000`): the boot SetPanelOut record (type `0x21`, `SetOutSel(0)` then `SetOutSel(5)`), still pending.**
- [O] Phase 2 mechanism (static): `0x6D100C` (called from the receive loop `0x1FF35C` / `0x1FF410`) builds a MsgAccessor with phase 1 and calls the handler (`0x6B226E`), which is the Activate. `VDF::SubsystemFactory::walkPoolByTag` `0x6D138C` (vtable `0xD07598` slot `+0x34`, reached through the jump thunk `0x6CEF34`, 6722 calls; r1 is a pool tag) walks the pending record list and builds the phase-2 accessor (`0x6D1458`, then `0x6B226E`, then Execute) for a record whose `+8` equals the tag (also `+9`, or `+0xA == 1`). Arms for tags `0xB`, `0x1A`, `0xC`, default `0x6D1436`.
- [O] Tags seen at the walk (gate `EVT`): `0x2` and `0x25` (42 per pool object, 3 pools), `0x6` x2, `0x2E`, `0x30`, `0x34` once each. **Tags `0x2D` and `0x0B`: 0 hits** (`EVT_B` 0 hits). Phase 2 ran 9 times (`P2_RUN`), only for records matching tags `0x2E` (x3), `0x34`, `0x6` (x2), `0x2` (x3); none of the panel-out records. `PHASE` x757 are phases 1 and 3 of other records.
- [I] The boot record waits for tag `0x2D`, which never occurs, so it stays at the head of the cmd-`0x0100` chain. Every AP request counts it (`cnt = 2`), takes type `0x90` and waits for tag `0x0B` behind it. Request 1's reply is never built (the reply follows its Execute), so the second request meets the outstanding one (status 2).
- [O] `a6700_cp_waits` (rung `e9874c-e40000`, run joined): the DataflowInfra task `0x3A` (entry `0x6B990A`, queue `0xE`) is idle on `osal_rcv_msg`; AsyncTask worker `0x1E` waits in `rcv_mbf` (mbf 3) at the `SendVDF_SetPanelOut` reply wait (job `0x48`) [I]. The record is in its list; nobody drives phase 2.
- [U] Who emits tag `0x2D` (and `0x0B`): no direct call with r1 = `0xB` through slot `+0x34` was found; the caller of the thunk `0x6CEF34` is not a direct BL. Display-driver notifications (panel or EVF output switched, output-path vsync) are a guess, not decided.

## 4 The out-select value 5 is a constant of type 0x21 [O/I] (corrects E9877)

- [O] `SetOutSel` `0x6CFA8C`: `r0 = [this+8]; if (r1 & 0xFF00) [r0+0x70] |= r1 else [r0+0x70] = r1`. `IsOutSel` `0x6CFA9E`: low byte of `[[this+8]+0x70]` is an enumerated mode; masks 1..8 test `(w & 0xFF) == mask`; masks `0x100..0x800` are true iff mode 1, or mode 4 with the flag bit. Word 5 (mode 5) fails every test of `0x6B9968`.
- [O] `a6700_refs vcalls --offset 0x408 --arg1 5` lists exactly three `movs r1,#5` sites: `0x1F9C5C` (0 hits), `0x6BE78C` (0 hits), `0x6BFA5E` (2 hits, the boot). The boot calls (epochs 377 and 379, objects `0x123D8B8` and `0x1234F28`) come from sub-step `0x6BFA1E` at `0x6BFA5C`. `0x1F98C8` selects the sub-step from `(cmd->vt[0x30]() & 0xF0) >> 4` (index 1 selects `0x6BFA1E`); in it type `0x21` gives `SetOutSel(0)` then `SetOutSel(5)`; type `0x22` goes to `0x6BFAC8`.
- [I] 5 is the CP's boot default for an all-zero payload (no output selected), not a device read and not a wrong input; the AP command is the one meant to replace it (mode 1, or mode 4 plus flag `0x100` or `0x200`). The boot request builder that issued the three boot `Execute` runs (epochs 358..377) is [U]; it is not `0x1B605C`.

## 5 Prediction against outcome

Run 1: the shape of the two requests and the error status held; "the Activate emits type 0x21 or 0x11" was wrong (0x90); "the first request is activated at 29891" was wrong in detail (activated promptly, never replied). Run 2: `cnt != 0` and `vt1C8 = 0` held; "the counted record is the request's own" was false (earlier records); no tag `0xB`, Execute, sequencer and `SetOutSel` 0 held.

## Superseded and corrected

- **E9877 section 3 and C9493 (statement "the boot `SetOutSel(5)` comes from command id 0x14 at 0x1F9C56"):** it was already marked refuted in E9877 by the 0-hit gate; this record gives the source: the constant of the type-`0x21` handler `0x6BFA1E`, called with `r1 = 5` at `0x6BFA5E`. A dated correction note is added to the E9877 record.
- **E9877 Next boundary 1 ("what the CP does with the DevPanel queue message"):** answered in sections 1 to 3.
- **`notes/e9878/notes.md` (local worker model), conclusion superseded:** only its evidence table (hit counts, the out-select word `0x012146C8` = 5, last writer pc `0x6CFA9A` from `a6700_trace who-wrote`) is cited. Its reading that the two AP panel-out messages "ran" `0x6BF5A0` and stop at `IsOutSel` (class c) mixes up the SetOsdLayout receive (a different command, three hits at epoch 30358) with the panel-out path and does not answer the panel-out question.

## Failures and limits

Both runs reached their stop epoch (exit 0; exception monitor 0, abort handler 0, assert `0x411FD2` 0; positive control `ctl_cp_sys_ev_notify` 3836 in run 1). No rung was saved; `e9874c-e20000` stays healthy. `a6700_cp_waits` first failed (no `capstone` in the WSL interpreter, symlinked store unreadable from the Windows venv); fixed by installing `capstone` and passing `--store`. The cp_waits rung is the baseline `e9874c-e40000`, not the state after the run. Only one run per gate set (no repeat); the observer-free control rule (E9211) applies to "stops" claims: the "Execute never runs" claim rests on gate hit counts of runs without gdbstub (`a6700_gate_run`), which is the gated harness path, which this record assumes is observer-free [A]; no separate run without gates was made.

## Next boundary

Frontier F31-H35 stays open: the boot panel-out VDF record with tag `0x2D` never executes and the emitter of tag `0x2D` is unknown. Next tool call: a static search for the callers of `walkPoolByTag` `0x6D138C` through the thunk `0x6CEF34` (indirect calls, vtable slot `+0x34` of the factory) and for the creator of tag-`0x2D` records (in progress as notes `e9881`; not part of this record).

**Note 2026-12-12 (E9881, E9882):** the open question "who emits tag 0x2D" is answered: tag 0x2D is a Trigger sent by the two child sequencers of the boot record, which wait on tag 0x2F (`PanelEvfInfraCmdComp`), see E9881. The boot record finishes once the display output block status `0xF1250000 +0x0B0` is modelled (`cp-disp-latch`), see E9882. The sentence "the emitter of tag 0x2D is unknown" above is superseded.
