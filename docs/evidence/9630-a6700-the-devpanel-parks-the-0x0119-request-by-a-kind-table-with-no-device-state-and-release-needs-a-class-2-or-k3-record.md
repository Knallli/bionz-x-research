# E9630 - the CP parks the ADF 0x0119 request in the DevPanel pool by a kind table that reads no device state; release needs a class-2 (walker-bearing) record or a K=3 record, and neither is produced in the co-sim

- **Date:** 2026-12-09. **Scope:** CP side only. Offline decode (`tools.research.a6700_disasm`, Thumb, `--space ghidra --base 0x108000`), read-only Ghidra on the CP image, and one log-only gated co-sim run from rung `e9590` (epoch 32900) to epoch 60000. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit. No stop claim, so E9211 does not apply.
- **Labels:** [O] observed (decoded bytes, vtable words, a gate line); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in a stated window.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (CP VA = file offset + `0x108000`); Thumb bit set on vtable entries, so code addresses below are even. Gate binary `mtgst-e9607eq-fed95516`, rung `e9590`.
- **Run:** `e9633-g1` (gate file `gates/e9633_cp_gates.txt`, 13 CP gates, and the AP set `gates/e9616_ap_gates.txt`). The run prefix `e9633` is the number of the gate set; this note was written under E9630. Receipt and raw log are in the WSL run root (not tracked).
- **Related:** E9620 (the parked record and its first stop), E9622 (the K byte), E9623 (the walker and sweep), E9624 and E9625 (tick fan-out, sys-event 3 and row 0), E9626 and E9627 (unit-2 input 15 and the group helper), E9629 (owner dumps), E9631 (the accessor builder; corrects the word "standing" used here).
- **Superseded in part by:** E9635 section 6 item 4 ("no arm writes kind 1" holds for the SetPanelReverse dispatch only; the DevPanelCmdOutv class-1 arm `0x6BD50C` writes kind 1 on each notify-generated record; claim C9222 is retracted by C9240). E9631 (the accessor at `0x2B73D74` is rebuilt on every tick and is not standing; sections 6 item 3 and 7 item 5 here). E9631 also says the DevPanel counterpart is not a standing object. The rest of this record stands.
- **Helpers (git-ignored, not tracked):** `artifacts/a6700-boot/analysis/notes/e9630/scripts/vt_slots.py`, `callsite_args.py`.

## 0. Answer in short

1. **Why it parks [O].** The DevPanel command never takes the execute branch for the AP request. Three tables route it, and none reads device state:
   - The record's accessor is built with class `ref+0xC = 1` (the executor's constructor call at `0x6D102C`, with `movs r2,#1` at `0x6D101C`). The validate classifier (`ref->vt+0xC` = `0x6CEE16`, then `ref->vt+0x90` = `0x1FE8E0`) returns 1, so validate calls the DevPanel dispatch `cmd->vt+0x10` = `0x6C7280`.
   - The dispatch branches only on `K = rec+0x24` (the AP's `msg+0x0C` enum, copied unchanged through the 0xF02E forward), and writes a reply kind for each K it accepts: `2` (K 0 or 1), `0x3E` (K 2), `0x1A` (K 3, after the matcher `0x6C7324`). K >= 4 is a silent error return.
   - The executor branches on the kind: `0` returns, `1` executes (the only complete-now branch), anything else goes to the reply sink `0x6D2416`, which parks the record.
   The dispatch never writes kind 1, so "complete at once" is not reachable for this command. The AP wrapper zeroes `msg+0x0C` for all six panel modes (E9622), so K = 0 on every request and the outcome is the same each time.
2. **What the park is not [O].** No condition on busy, power, init, panel-ready, a pending sequence or a previous command is tested on this path. The only device-side read is `fb->vt+0xA0` = `0x6CF124` = `[[fb+4]+4]`, whose value is written into the reply status (`rec+0x10 = value + 1`) after the kind has been chosen. It is not a branch.
3. **What releases a parked entry [O].** Two routes exist in the code, and both need a second message on queue `0x90590819`:
   - **R1, walker plus sweep.** The walker `0x6D138C` (subsystem `vt+0x34`) sets `E+0xa` when `E+8 == tag` and `E+0xb` when `E+9 == tag`. The sweep `0x6D1504` (subsystem `vt+0x38`) releases an entry with `(E+0xa == 1 or E+0xb == 1) and E+0xd == 0` (`0x6D251E`). The walker is reached only through the accessor `vt+0x78` (`0x6CEF26`), which forwards to the walker only when the accessor's class is not 1.
   - **R2, K = 3 matcher.** A record with K = 3 runs the matcher `0x6C7324`, which completes a parked entry with kind `0x1A`, class `0x2001`, command `0xF02E` and `E+0xE == 1`.
4. **First unmet precondition [I].** R1 is the designed route for kind-2 replies: the walker tests the tag against the kind, so tag 2 is the completion signal for kind-2 parks. Its precondition is a class-not-1 record on the DevPanel subsystem with walker tag 2. Those records come from the row-0 feed, sys-event 0 (E9625). The writer of sys-event 0 is the notify stub `0x6A7894` (E9626), registered as unit-2 channel 6, input 15 (event 79). Input 15 is a hardware event-router input with no firmware writer (E9627 section 2).
5. **Does the writer run in the co-sim [O-neg].** No. Input 15 never pulses in the window (E9626 g1, E9627 g3, E9630 g6). The model has no source for it: `sony-a6700-cp.c` pulses only event inputs 24 and 25 (the E9598 VPH sync), and the other event inputs stay plain storage.
6. **Root [I].** An unmodelled source for unit-2 input 15 (channel 6, INTID `0x29`). The register, bit and INTID are decoded (unit-2 base `0xF4850000`, status `+0x04` bit 6, read-only in firmware). The source and its period are not, so no default-on model can be designed from evidence (section 8).
7. **Real camera [I].** The same request reaches the same park on the real camera, because the AP wrapper and the K table do not depend on the camera. So the real camera must also release the entry through R1 or R2, and a second message must arrive there that does not arrive in the co-sim. E9629 section 2 is narrowed accordingly (section 7, item 3).

## 1. Decision chain, executor to sink (value on the 0x0119 record in the co-sim)

Executor `0x6D100C` (subsystem class vtable `0xD07598`; DevPanel subsystem `0x1239438`).

| step | address | what it does | value on the 0x0119 record | label |
| --- | --- | --- | --- | --- |
| 1 | `0x6D101E` | zero `rec+8` (kind), `rec+0xC`, `rec+0x10` | 0 | [O] |
| 2 | `0x6D102C` | build accessor `ref` at `sp+0xC` with `0x6CEDE8(r1 = rec, r2 = class 1, r3 = this, stack = 0)` | `ref+4 = rec`, `ref+0xC = 1`, `ref+0x10 = this` | [O] decode; class 1 is the constant at `0x6D101C` |
| 3 | `0x6D1040` | command object `r6 = [this+0x3FB8]->vt+0x1C(...)` (the factory) | `0x16E826C` (DevPanelCmdSetPanelReverse) | [O] E9616; factory slot [O] |
| 4 | `0x6D1048` | `cbz r6` leads to an error (`0x67ACC0` log) | non-zero | [O] |
| 5 | `0x6D104A..58` | validate `r6->vt+8` = `0x1F8680` with `(r6, ref, fb = [this+0x4150])` | the dispatch's result; `cbz` continues | [O] |
| 6 | `0x1F8680` | `ref->vt+0xC` = `0x6CEE16`, then `ref->vt+0x90` = `0x1FE8E0` (classifier of `ref+0xC`): `1 -> 1`, `2..4 -> 2`, else `0xFF` (error `0x1F86BC`) | `1` | [O] |
| 7 | `0x1F86A0` | class 1 leads to `r6->vt+0x10` = dispatch `0x6C7280` (class 2 would be `vt+0x14` = execute `0x6C746A`) | dispatch | [O] |
| 8 | `0x6C7298` | `K = [payload + 4]`, payload = `ref->vt+8()` = `rec+0x20` (so K = `rec+0x24`) | 0 | [O] E9620 `KIND_VAL` |
| 9 | `0x6C729A..0x6C72A2` | `K < 2` to `0x6C72C2`; `K == 2` to `0x6C72F8`; `K == 3` to `0x6C72A4` (matcher, then kind `0x1A`); else to `0x6C7310` (K >= 4, error exit `0x6C73F6`, return 1) | `K < 2` | [O] |
| 10 | `0x6C72C2..0x6C72F6` | `ref->vt+0x74(2)` (kind := 2, via `0x6CEF18`, which writes only when `ref+0xC == 1`); `status = fb->vt+0xA0() + 1` (`0x6CF124`); `ref->vt+0x40(rec, status)`; `ref->vt+0x3C(0)` | kind 2 | [O] E9620 `KIND01_ARM` |
| 11 | `0x6D109E..0xA8` | executor reads the kind (`0x6CEF06` = `rec+8`): 0 returns 0; 1 calls `subsys->vt+8` (execute); other calls `subsys->vt+0xC` (reply `0x6D1197`) | kind 2 leads to reply | [O] |
| 12 | `0x6D2416` | sink: pool allocation `0x6D24B2`; `0` leads to failure `0x6D2482`; else copies the record into the pool entry and sends via the pool `vt+4` | allocation ok (co-sim) leads to a park in `E = 0x1239720` | [O] E9620 `POOL_SINK_OK` |

Arm table for the dispatch (all K values):

| K (`rec+0x24`) | kind written | matcher | return | outcome |
| --- | --- | --- | --- | --- |
| 0 or 1 | 2 | no | 0 | park (reply sink) |
| 2 | `0x3E` | no | 0 | park |
| 3 | `0x1A` | `0x6C7324(this, ref, fb, 0x1A, 1)`: completes a parked entry with kind `0x1A`, class `0x2001`, command `0xF02E`, `E+0xE == 1`; otherwise `0x6C73E0` (not decoded) | 0 | completes a matching parked entry, else park |
| >= 4 | none (`rec+8` stays 0) | no | 1 | validate error; executor returns 0 with no park and no reply |

No arm writes kind 1 [superseded in part by E9635 section 6 item 4: true for the SetPanelReverse dispatch only]. The execute route `0x6C746A` (command `vt+0x14`) is reachable from the DevPanel dispatch only through a class-2 accessor (the second arm of validate), which the 0x0119 record never gets.

## 2. Conditions the park decision tests

| condition | tested at | RAM field | who writes the field | writer runs in co-sim | label |
| --- | --- | --- | --- | --- | --- |
| executor accessor class | `0x1F8680` via `0x1FE8E0` | `ref+0xC` (accessor, not RAM) | the constructor call site: `0x6D101C` writes 1 for this path | yes (the executor runs for every DevPanel record) | [O] |
| factory result non-null | `0x6D1048` | `[this+0x3FB8]` (factory object) | CP init (E9614 registries) | yes (object `0x16E826C` built, E9616) | [O] |
| K (AP enum) | `0x6C7298` | `rec+0x24` (forward body byte 4, `M+0x0C`) | the AP wrapper `0x34B198C`, which zeroes `msg+0x0C` (`strb wzr,[x29,#0x5c]` at `0x34B1A28`) for all modes (E9622) | yes; K = 0 in every run (E9620 `KIND_VAL`) | [O] |
| K >= 4 error | `0x6C72A2` | as above | as above | no (K = 0) | [O] |
| kind (park, execute or none) | `0x6D109E..0xA8` | `rec+8` | zeroed at `0x6D101E`, then written by the dispatch arms (2, `0x3E`, `0x1A`) | yes | [O] |
| device status value | `0x6C72D2` (arm K < 2) | `[[fb+4]+4]` (`fb = [this+0x4150] = 0x123D8B8`) | not decoded (E9620 [U]); 0 in the co-sim | yes; the value only sets `rec+0x10` (reply status) | [O] read, [U] writer |
| sink pool slot | `0x6D24B2` | pool free list (`0x1239720`) | pool init | yes | [O] |
| walker flags `E+0xa/b` | `0x6D1440`, `0x6D144A` | `E+8` / `E+9` against the tag | the walker, when run with tag 2 | **no** for DevPanel (E9620, E9623) | [O-neg] |
| sweep flag `E+0xd` | `0x6D152A` | `E+0xd` | `0x6CEF36` sets `rec+0xd = 1` only when `ref+0xC` is not 1 or 3; the dispatch record has class 1, so `rec+0xd` stays 0 | n/a (stays 0) | [O] |
| matcher (K = 3) | `0x6C7324` | parked `E+0x18/+0x1A/+0x8/+0xE` | a K = 3 record | **no**: no K = 3 record in any run | [O-neg] |

Not a condition on this path: busy, power, init, panel-ready, a pending sequence, a previous ADF (`0x0329`), GPIO, SPI or I2C, DMA, interrupt. The dispatch and the executor read none of them [O]. The arm table covers `0x6C7280..0x6C7322`, the K = 3 matcher at `0x6C7324`, the accessors `0x6CEF06..0x6CEF36`, and the executor `0x6D100C..0x6D10F4`.

## 3. The second-message routes and who sends them

| route | needs | decoded sender | in co-sim | label |
| --- | --- | --- | --- | --- |
| R1: walker tag 2 plus sweep | a class-not-1 accessor on the DevPanel subsystem (`vt+0x78` leads to the walker). The walker, after flagging `E`, builds an accessor for `E` with class 2 (`0x6D1458`), asks the factory for the command (`vt+0x1C`) and runs its validate (`vt+8`), so the class-2 arm reaches the execute `vt+0x14` for the parked record | class-2 constructor sites: `0x6D1458` (inside the walker), `0x6B9F56` and `0x1FB350` | not seen for DevPanel (E9620: the walker ran 93 times, all for `0x1201540`) | [O] sites; [I] `0x6B9F56` is a sys-event ring (8 slots of `0x130` bytes at `0x6B9EF0`) that posts a class-2 record |
| R1 source | sys-event 0 on row 0 (DevPanel key `0x90590819`) | notify(0) from stub `0x6A7894` (`movs r0,#0; b.w notify`), delegate `0x16E7074`, input 15 of unit-2 channel 6 (E9626) | no: input 15 never pulses | [O-neg] |
| R2: K = 3 forward | a DevPanel record with payload byte 4 = 3 | none decoded; the AP sends enum 0 (E9622); the VFXMIX and UpdYuv callbacks that E9620 suspected have no invoker (E9621) | no K = 3 record in any run | [O-neg] |

The MTG tick (sys-event 5, row 5) fans out to the VdfDisplay key `0x9059000E`, not to DevPanel row 0 (E9624). So the walker runs seen in the co-sim are on `0x1201540` only [O].

## 4. First unmet precondition and its writer

- **Precondition:** a second DevPanel message that releases the parked 0x0119 entry: R1 (a tag-2 SysV record on `0x1239438`) or R2 (a K = 3 record).
- **Which is first [I]:** R1. The walker's tag equals the kind of the parked entry (2), so the walker is the designed completion for kind-2 parks. R2 needs an enum-3 record, which no AP request carries (the AP zeroes the enum), so R2 would need a CP-side sender that is not identified.
- **Writer of R1 [O]:** the sys-event 0 raiser. Chain: unit-2 event-router input 15 (channel 6, event 79) leads to INTID `0x29`, which leads to the channel callback (the stub `0x6A7894`), which leads to notify(0), then row 0, then a SysV record, then the class-2 accessor, then the walker. The router's status word is set by the input pulse (firmware only reads and clears it, E9627 section 2). The writer of the input pulse is **hardware**: no firmware site writes unit-2 `+0x04`, and event 79 maps to no INTID of its own (E9625, E9629 section 4).
- **Co-sim [O-neg]:** the pulse never occurs in the window (E9626 g1, E9627 g3, E9630 g6, and section 6 here).

## 5. Why the K table is the design, not a fault [I]

The DevPanel subsystem is a reply-only sink for this request. Its kind table sends every accepted record to the reply path, and the release is a system event. A record that completed at once would need the kind-1 execute on DevPanel, which the handler does not write. So the design reads as "the panel-reverse reply is held until a system event on DevPanel (sys-event 0, tag 2) completes it." The decoded tables fit that reading. It is not proven: no decoded code states the intent, and the physical meaning of sys-event 0 is not identified [U].

## 6. Gated run `e9633-g1` (log only, rung `e9590`, stop 60000)

Run `e9633-g1`: reached (exit 0, stop 60000), rung `e9590`, binary `mtgst-e9607eq-fed95516`, gates `e9633_cp_gates.txt` and `e9616_ap_gates.txt`. Log-only, no stop claim, so E9211 does not apply. Harness receipt and raw log are in the WSL run root (not tracked).

| gate | hits (window 32904..59998) | registers and dereferences | reading | label |
| --- | --- | --- | --- | --- |
| E9633_VALID | 1 (icount 1903264, epoch about 32931) | `r1 = 0x2B79D74`, deref `[ref+0xC] = 1` | the DevPanel 0x0119 record is validated once, with class 1 | [O] |
| E9633_VBR_DISP | 1 | `r6 = 0x16E826C` (DevPanelCmdSetPanelReverse) | dispatch arm taken | [O] |
| E9633_DISP | 1 (icount 1903299) | `r1 = 0x2B79D74`, `r2 = 0x123D8B8` (fb) | dispatch entered once | [O] |
| E9633_VBR_EXEC | 0 | | execute arm never taken | [O-neg] |
| E9633_DPEXEC | 0 | | DevPanel execute (`0x6C746A`) never runs | [O-neg] |
| E9633_STUB0 | 0 | | input-15 notify stub never runs | [O-neg] |
| E9633_FBSTAT | 1 | `r0 = fb`, deref `[fb+4]` | status read once (the value only feeds `rec+0x10`) | [O] |
| E9633_K | 1 | deref of `[fb+0]` | **gate mis-specified**: `r5` is `fb` in the dispatch, not the payload as in E9620, so this run does not read K; K = 0 stands from E9620 `KIND_VAL` | [O] (gate error noted) |
| E9633_CTOR | 1628 | every `r2 = 1` (class 1) | no class-2 constructor runs in the window: `0x6D1458`, `0x6B9F56` and `0x1FB350` have 0 hits | [O] |
| E9633_CLASSIFY | 3255 | `r1 = 1` (1628) and `r1 = 3` (1627) | the classifier sees class 1 and class 3 | [O] |
| E9633_WALK | 813 | every `r0 = 0x1201540` (VdfDisplay), `r1 = 2` (tag) | the walker runs only on VdfDisplay, never on DevPanel `0x1239438` | [O] |
| E9633_ACC78 | 813 | accessor `0x2B73D74`, class 3 | **wording corrected by E9631**: the accessor is not standing; it is a per-tick stack slot of the VdfDisplay executor, built and promoted on each tick | [O] |
| E9633_SWEEP | 1627 | `r0 = 0x1201540` (814), `0x123D990` (813) | sweeps run on VdfDisplay and on a third subsystem `0x123D990`, not on DevPanel | [O] |

Reading:
1. The decode holds in the co-sim. The 0x0119 record is validated with class 1, dispatched once, sent to the reply path, never executed, and no input-15 stub hit occurs. It is parked and never released in the window.
2. The walker runs in the window (813 times, tag 2), but only on VdfDisplay. The count equals the notify count of the same window (813 in the E9630 g6 gate set), so it is most likely the MTG tick fan-out [I]. Section 3's earlier figure (93 walker runs in 36000 epochs, from E9620) refers to a different window and is not a count for this run.
3. **Superseded in part by E9631** for the word "standing": the accessor at `0x2B73D74` is rebuilt on each tick, so R1 needs no standing accessor bound to DevPanel. A DevPanel-bound class-not-1 record needs a kind-1 execute (not reached) or a class-2 poster (not reached) (E9631 section 2).
4. Nothing in the run contradicts the static park decision. Nothing shows a release.

## 7. Corrections to earlier records

1. **E9620 section 2.2** ("the DevPanel subsystem needs another message on `0x90590819` ... any kind") is refined: the second message must be a class-2 (walker-bearing) record for R1, or a K = 3 record for R2. A message that is not walker-bearing does not release the entry (E9623 and the table in section 3).
2. **E9622 section 2** (the arm table) stands. Its reading that the kind 0 or 1 arm is the reply needs the added fact that the executor's validate sends class 1 to the dispatch, so the arms are reached for every record of this command.
3. **E9629 section 2** ("either the DevPanel reply arrives, or the child is not dispatched") is narrowed. The park is unconditional for this request, so a real camera that dispatches the child must also release the entry through R1 or R2.
4. **E9620 section 2.1** said validate uses the record's kind byte. Validate uses the accessor class `ref+0xC`, set to 1 by the executor. The kind byte is the executor's branch after validate.
5. **Section 6 item 3 of this record** (the "standing" accessor) is superseded by E9631 section 5, item 1.

## 8. Root and model design

- **Root [I]:** an unmodelled source for unit-2 event-router input 15 (channel 6, event 79, INTID `0x29`), which feeds the sys-event 0 route to DevPanel row 0.
- **Evidenced:** unit-2 base `0xF4850000`; channel 6 status bit `+0x04` bit 6 (read-only in firmware); INTID `0x29` (`INT_NO_FRC2`); the stub `0x6A7894`; the registration by table builder `0x6A7FE0` at rung `e9590` (E9626).
- **Not evidenced:** the source (what raises the input), its period or trigger, and whether the source is active at boot on the real camera.
- **Design:** not written. A default-on model needs the period and trigger, and a stand-in pulse would be a host-written completion, which the brief forbids. A future opt-in property would follow `cp-vph-sync` (E9598): an event-router unit with a source process, default-on only after the evidence.
- **Evidence that would make it designable [U]:**
  1. The owner's dumps: test whether one of the unnamed `330d-*` IRQ lines (E9629 section 1.3) is the unit-2 FRC line (INTID `0x29`), by counting changes at boot rather than in the current window only (counts only; no dump content in tracked files).
  2. A static search of the CP image for the source of event 79: the event-to-source table, the ROM tables read by builder `0x6A7FE0`, and writes to `0xF4850040+4*6` and `0xF4850060+4*15`.
  3. A gate on the unit-2 ISR entry, which the E9598 model logs, to see whether the source ever sets bit 6 in the co-sim.

## 9. Open questions

1. [U] The writer of the factory object `[this+0x3FB8]` and whether it returns a different command for other records.
2. [U] The source of unit-2 input 15 and its trigger (section 8).
3. [U] What builds the class-2 SysV records (`0x6B9F56` ring, `0x1FB350`), and whether the sys-event 0 raise reaches them. The ring at `0x6B9EF0` is the best lead. (E9631 section 4 traces the poster chain.)
4. [U] The owner of `fb` (`[this+0x4150] = 0x123D8B8`, vptr `0xD06C04`) and the writer of `[[fb+4]+4]` (status only).
5. [U] `0x6C73E0` (the matcher's else path), and `0x6C7500` and `0x6C768A` (execute, not reached for this record).
