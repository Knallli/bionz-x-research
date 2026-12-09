# E9628 - the three VPH_LINE vtable methods are slots of line-out sequencer, HDMI output and export-interface vtables (named by RTTI); no installer is found statically, and the trigger is not observed

- **Date:** 2026-12-09. **Scope:** CP side (offline Capstone and byte scans, read-only Ghidra `ghidra-cp` without save), and read-only AP shared-library strings (`appFw.so`) and emulator source. No camera, USB, SD, `/dev/mem`, firmware write, emulator edit, tracked-file edit or commit. **No accepted QEMU run in this record** (section 6).
- **Labels:** [O] observed (CP bytes, RTTI records, Ghidra read, AP or emulator string); [I] inference; [A] assumption (owner-reported where marked); [U] undetermined; [O-neg] zero hits or no match.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (SHA-256 `61b7fe5c...3559`); CP VA = file offset + `0x108000`; Ghidra address = VA.
- **Related:** E9627 (the three method addresses `0x6BEF0B`, `0x6C6873`, `0x6D0D2B` and the group helper `FUN_006bb1fc`), E9626 (input 15 and the router table), E9620 (the DevPanel vptr `0xD06140` used as a control here), E9606 (mode-set status bit 28), E0845 (cross-body evidence of the same VDF display family), E9211.
- **Notes (git-ignored):** `artifacts/a6700-boot/analysis/notes/e9628/e9628_vtable_chain.md`; the scripts `artifacts/a6700-boot/analysis/notes/e9628/scripts/` (`vt_scan.py`, `vt_scan2.py`, `vt_ctor_scan.py`, `vt_movw_loose.py`, `vt_a32_scan.py`, `vt_lit_scan.py`, `vt_control.py`, `vt_strings.py`).

## 0. Answer in short

1. [O] The three E9627 method addresses are slots of **four vtables of two VDF families**: the line-out sequencer family (`DevCmdSetLineOutSequencer` and its HDMI variant), the HDMI output family (`DevHdmiCmdOutvBase` and `DevHdmiCmdOutv`), and the subsystem export interface (`SubsystemExportIfImpl`). The class names come from the typeinfo records (section 1).
2. [O] `0x6BEF0B` (the E9627 slot-25 method) is slot 25 (offset `0x64`) of the line-out sequencer vtable. The HDMI variant inherits it unchanged: both vtables hold `0x6BEF0B` at slot 25. `0x6C6873` is slot 8 (offset `0x20`) of both HDMI output vtables. `0x6D0D2B` is slot 5 (offset `0x14`) of the export interface.
3. [O-neg] **No constructor or vptr installer was found** for any of the five vtables. Four code forms were scanned (Thumb movw/movt, A32 movw/movt, Thumb and A32 ADR, aligned literal words within +-0x40). A control shows this is normal for this image: the known DevPanel vptr `0xD06140` and the `fb` vptr `0xD06C04` (E9620) have no aligned literal word either. The constructor route is not usable with these tools [U].
4. [O] Shared-library lead for the **trigger**: the AP image defines `SET_LINE_OUT_STATE_ON_HDMI_CONNECT` and `SET_LINE_OUT_STATE_ON_HDMI_DISCONNECT` (`appFw.so` strings) beside `LINE_OUTPUT_RESOLUTION_*`. The CP has `VdfDisplayCmdSetLineOutPin` and `VDF::VphSetLineOutPrePrm` / `VphSetLineOutVbidCall`. So the line-out sequencer is most plausibly the **HDMI line-output state machine, driven by AP-side HDMI connect or disconnect state** [I]. The owner-reported setup has no HDMI cable [A], which would leave this path inactive in the captured state. No AP send was traced, so this is not evidenced as the trigger.
5. [I] **VPH_LINE and input 15:** no evidence that VPH_LINE drives router input 15. The emulator logs VPH_LINE (`+0x9A8`) as "log only" (`hw/arm/sony-a6700-cp.c` lines 2086, 2098 and 2340), and no INTID or router table names input 15 as a VPH line. The source of unit-2 input 15 stays [U] (E9627).

## 1. Vtable identities [O]

Method: from each slot, walk backwards and forwards over consecutive code pointers (Thumb `bit0 = 1`, inside the image). The word at address point - 8 is the offset-to-top (`0`), and the word at address point - 4 is a typeinfo pointer. The typeinfo name (Itanium RTTI, `N3VDF...E`) is read at typeinfo `+4`, and the base-class name at typeinfo `+8`.

| label | address point | run (pointers) | E9627 slot | typeinfo name | base class | slot index |
| --- | --- | --- | --- | --- | --- | --- |
| A | `0xD050AC` | `0xD050AC..0xD05124` (31) | `0xD05110` -> `0x6BEF0B` | `N3VDF25DevCmdSetLineOutSequencerE` | `N3VDF8DevCmdIfE` | 25 (offset `0x64`) |
| B | `0xD05DD8` | `0xD05DD8..0xD05E50` (31) | `0xD05E3C` -> `0x6BEF0B` | `N3VDF29DevHdmiCmdSetLineOutSequencerE` | `N3VDF25DevCmdSetLineOutSequencerE` | 25 (offset `0x64`) |
| C | `0xD05D48` | `0xD05D48..0xD05D78` (13) | `0xD05D68` -> `0x6C6873` | `N3VDF18DevHdmiCmdOutvBaseE` | `N3VDF10DevCmdOutvE` | 8 (offset `0x20`) |
| D | `0xD05D90` | `0xD05D90..0xD05DC0` (13) | `0xD05DB0` -> `0x6C6873` | `N3VDF14DevHdmiCmdOutvE` | `N3VDF18DevHdmiCmdOutvBaseE` | 8 (offset `0x20`) |
| E | `0xD0754C` | `0xD0754C..0xD07578` (12) | `0xD07560` -> `0x6D0D2B` | `N3VDF21SubsystemExportIfImplE` | `N3VDF17SubsystemExportIfE` | 5 (offset `0x14`) |

- [O] The typeinfo vptr is `0xE85FC4` for all five (the `__si_class_type_info` family). The E9627 slot addresses lie inside these runs, so the E9627 slots are confirmed.
- [O] The first entries of runs A and B are `0x6B22AE, 0x6BF3F4 / 0x6C6904, 0x1F8680 (validate tail-call, offset 8), ...`. Index 4 (offset `0x10`) of run A is `0x6BE540`, matching the "kind dispatch at vt[+0x10]" of E9620 for the DevPanel object. So the same VDF base-class layout applies here [I].

## 2. What the slot-25 method does [O, I]

- [O] `0x6BEF0A` (entry `0x6BEF0B`) is the method that calls the group helper `FUN_006bb1fc` (E9627 section 1). Its body is the VPH_LINE enable path of E9627.
- [O] Both sequencer vtables (A and B) hold the same pointer at slot 25, so the HDMI variant inherits the method and overrides nothing at that slot.
- [I] Slot 25 is therefore a line-out sequencer step common to the base and HDMI classes: the group enable of the line-out sequence. It reaches VPH_LINE through the group wrapper `0x6CC5F8`.

## 3. Who calls slot 25, and the trigger [U]

- [O-neg] A search for `ldr rX,[rY,#0x64]` over the whole image returns about 300 sites, mostly stack loads. The call sites cannot be narrowed without the object class at each site, so this route was not completed.
- [O] The E9627 run (`e9630-g6`, rung `e9590`, log only) recorded **0 entries** at `0x6BEF0A`, `0x6C6872` and `0x6D0D2A`, and 0 at the helper `0x6BB1FC`. None of the three methods ran in epochs 32900 to 60000.
- [I] The methods are reached only through VDF dispatch of a line-out sequencer object (slot 25 of class A or B). That dispatch must be preceded by an AP or CP event that creates or selects such an object. None was observed.
- [I] Candidate triggers, ranked by evidence:
  a. **AP HDMI connect or disconnect state** (`SET_LINE_OUT_STATE_ON_HDMI_CONNECT`, `..._DISCONNECT`, `appFw.so` strings) [I]. Not verified: no AP send was traced to the CP, and the owner setup has no HDMI cable [A].
  b. **Panel-reverse or mode-set path (E9606 bit 28)**: not supported. E9606 places bit 28 on the per-tick mode request (`0x1F5A72`, `0xBACE52`), a different chain from the group helper. No link to slot 25 was found.
  c. **CP-internal state** (the MTG tick or the VPH sync): not supported by any observed entry. E9627 and E9630 show no path into the helper.

## 4. The VPH_LINE relation [O, I]

- [O] CP strings in the VDF video path: `VDF::VphSetLineOutPrePrm`, `VDF::VphSetLineOutVbidCall`, `MSG_ID_INFRABB_VIDEO_DISP_SET_LINE_OUT`, and `[DISP]:SET_LINE_OUT1..3`. So "LineOut" is the video output, not the audio line-out (the audio family is `SequenceAsync_SetAudio*`).
- [O] Cross-body: E0845 (ILCE-6400, ZV-E10 and ILCE-7C images) lists `VdfDisplayCmdSetLineOutPin.cpp` and `VdfDisplayCmdSetPanelOutPin.cpp` beside `VphUpdateYuvCall` in the same VDF display path, with the same unresolved static callers. The family is shared across bodies. No body image ties LineOut to a router input or an INTID [O-neg].
- [O-neg] No INTID or router name for input 15 or for the VPH line exists in any CP table, and no body's evidence names an input-15 source.
- Conclusion: the link "VPH_LINE enable -> input 15 pulse" is not evidenced. The E9627 candidate list stays open. The line-out sequencer is a display-output state path whose hardware output is unknown [U].

## 5. Tools and static receipts

- Scripts (`artifacts/a6700-boot/analysis/notes/e9628/scripts/`, read-only, image path only):
  - `vt_scan.py`: vtable run extent and slot index for the five slots.
  - `vt_scan2.py`: RTTI typeinfo vptr, class name and base name for each address point, and literal words equal to the address point.
  - `vt_ctor_scan.py`: Thumb movw/movt pairs (gap at most 24 bytes) and Thumb ADR T1/T3 that materialise an address point. Result: 0 sites for all five.
  - `vt_movw_loose.py`: movw with the matching low half, movt with the matching high half (either order, gap at most 64 bytes). Result: 0 same-register pairs. The 11 movw sites checked by hand pair with other high halves (`0xCF`, `0x180`, `0x11C`, `0x16E`, `0x1A1`), so they are not these vtables.
  - `vt_a32_scan.py`: A32 movw/movt and A32 ADR. Result: 0 sites.
  - `vt_lit_scan.py`: aligned data words within +-0x40 of each base. Hits are neighbouring vtables and RTTI data, not installers.
  - `vt_control.py`: control words for the known vptrs `0xD06140` (DevPanel), `0xD06C04` (fb) and `0xD0480C` (E9620). `0xD06140` and `0xD06C04` have 0 aligned words, so the absence above is normal for this image.
  - `vt_strings.py`: printable strings by term (`LineOut`, `SendVDF`, `Hdmi`, `VPH`, `INT_`).
- Ghidra `ghidra-cp` (read-only, no save): `list_open_programs` (one program, `cpapp-b.bin`); `list_class_members DevCmdSetLineOutSequencer` (0 members; the project has no class namespace); `search_instructions ldr #0x64]` (about 300 matches over 831,079 instructions, mostly stack loads, not used further).

## 6. Runs

- No accepted run in this record. The trigger is unresolved, and no gate target is established that E9630's three entry gates did not already cover with 0 hits (section 3).
- [O] Failed receipt in the same note set: `e9628-e9628-g4`, a channel-loop gate with nine registers, was **refused at load** (`bad regs=`, plugin limit of 8 registers) and exited at 0.0 s. It is not evidence and is recorded in E9626 section 6.

## 7. Next boundary

1. [A/I] Trace the AP HDMI connect and disconnect path: find the AP call that sends `SET_LINE_OUT_STATE_ON_HDMI_CONNECT` to the CP, and its queue id. Then one log-only gate from rung `e9590` on the VDF dispatch entry, logging the object vptr, to see whether any line-out class (A to E above) is executed in the window. Needs its own go-ahead.
2. [U] Who installs the five vtables. The installer is probably a copy from a template object, because no literal or movw/movt form exists. The next static step is a search for loads of `0xD050AC` as a table entry that the aligned-word scan did not cover.
3. [U] Callers of slot 25 with the object class: a dataflow query over the dispatch that reads `[obj]` and then `[+0x64]`, with the object's vptr identified at each site, instead of the raw offset search.
4. Not proposed: a VPH_LINE or input-15 model. The emulator keeps VPH_LINE as log-only [O], and no evidence names input 15.

## 8. Open questions

1. [U] Does the AP send the HDMI connect or disconnect state to the CP, and does it reach the line-out sequencer (the only CP path to slot 25 found so far)?
2. [U] Which object class receives the E9627 calls? Classes A or B for `0x6BEF0B`; C or D for `0x6C6873`; E for `0x6D0D2B`.
3. [U] Is the line-out sequencer on the E9606 mode-set path? The static reading above does not support it.
