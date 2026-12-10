# E9633 - ADF 0x014F (vdf_update_yuv) reaches the CP through DataflowInfra SendVDF_UpdateYuv (class 0x2001, cmd 0x0300), and its AP senders are playback, auto-review and capture sequences, not boot; none is reached in the co-sim window

- **Date:** 2026-12-09. **Scope:** static read-only work on the CP image (`cpapp-b.bin`, CP VA = file offset + `0x108000`; read-only Ghidra on the CP program, never saved) and the AP image (`appFw.so`, ELF VA = Ghidra address - `0x100000`; strmap and read-only Ghidra). Two log-only gated co-sim runs from rung `e9590` (epoch 32900) to epoch 60000, with positive controls. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit. No stop claim, so E9211 does not apply. An observer-free control was not run.
- **Labels:** [O] observed (decoded bytes, linear scan, Ghidra or strmap output, gate line or run log); [I] inference; [A] assumption (owner-reported where marked); [U] undetermined; [O-neg] zero hits in a stated window (a gate-window claim, not a control claim).
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`; AP image `appFw.so` (strmap `a6700-appfw-full:/appFw.so`). Gate binary `mtgst-e9607eq-fed95516`, rung `e9590`.
- **Related:** E9587 (the VDF loop and its default branch), E9584 (the DISP receiver and the 0x0119 route, which share the table with 0x014F), E9588 and E9589 (the 0x0101 route to queue `0x90590819`), E9616 (the AP gate set and the 0x0329 family), E9638 (corrected here, section 1.1), E9632 (the UpdYuvPin entry; its working hypothesis is not supported, section 1.2), E9621 (the UpdYuv callbacks are stored and not invoked), E9637 (the DevPanel park), E9629 (the 0x0119 send chain).
- **Notes (git-ignored):** `artifacts/a6700-boot/analysis/notes/e9633/e9633_014f_trigger_chain.md`; scripts under `notes/e9633/scripts/` (`movw_scan.py`, `tbh_lookup.py`, `const_pair_scan.py`, `gen_gates.py`, `adrp_add_scan.py`); gate files `artifacts/a6700-boot/gates/e9636_ap_gates.txt`, `e9636_cp_gates.txt`, `e9636_ap_g2_gates.txt`, `e9636_cp_g2_gates.txt`.

## 0. Answer in short

1. **CP: 0x014F does not map to DevCmdUpdateYuvPin directly [O].** The DISP block and the forwarder route it to a function id whose handler sends a DataflowInfra message (class `0x2001`, cmd **`0x0300`**) to queue `0x9059000E`. Creation of a DevCmdUpdateYuvPin object is not on this route as decoded [U]. The working hypothesis carried from E9632 ("0x014F creates or invokes DevCmdUpdateYuvPin") is therefore not supported as written.
2. **AP: two 0x014F senders, both behind virtual sequence methods [O].** (a) `vdf_update_yuv` (`FUN_035bca4c`), called from the playback and face-list layer (`sequence_playback_base::update_yuv`, `sequence_playback::update_yuv`, the zoom family and the face-list draw functions). (b) `vdf_update_yuv_for_auto_review` (`FUN_035ae55c`), called from the capture and review layer (`sequence_auto_review::run` and `display_yc_proc`, `sequence_capture_custom_white_balance::run`, `sequence_capture_individual_face::end_draw_review_proc`). Neither is on the sequence_boot path.
3. **Co-sim: no AP entry on either path is reached in the window [O-neg].** Fourteen distinct E9636 gates (10 AP, 4 CP), all with `sig_miss=0`, give zero hits in `e9636-g1` and `e9636-g2`. Positive controls in the same runs fired (section 4.1).
4. **First unreached link [I].** The virtual invocation of `update_yuv` or `run` on a sequence_playback, sequence_auto_review or capture-review object. Which event starts those sequences is not identified [U].
5. **Frontier [I].** AP software sequence state with an input event as the likely origin. The window contains no capture, no playback entry and no auto-review. Hardware is not shown as the cause [U]. No hardware model is proposed (section 6).

## 1. CP side: the route of cmd 0x014F

| step | what | evidence | label |
| --- | --- | --- | --- |
| 1 | DISP receiver task `0x1BBDD8` (E9584 name; enclosing function per the fixed `a6700_refs`) reads cmd at msg+2 and selects range `0x100..0x2FF` | E9584 section 2, re-checked: `0x14F > 0x128`, `0x14F - 0x129 > 0x0A`, which falls to the same branch as 0x0119 | [O] |
| 2 | DISP table `tbh` base `0x1BC13E` (TBH instruction `0x1BC13A` + 4); index `0x4F` gives target `0x1BC46A`, the same DISP block as cmd 0x0119 | `tbh_lookup.py IMAGE 0x108000 0x1BC13E 0x19 0x4F`: indices 0x19 and 0x4F both give `0x1BC46A` | [O] |
| 3 | forwarder `0x1C2204` (base `0x1C22EE`); index `0x4F` gives `0x1C27E0`: `movs r0,#0xae; str r0,[sp,#0x1c]` (function id **0xAE**) | `tbh_lookup.py`; index 0x19 reproduces `0x1C26AA` (function id 0x24, cmd 0x0119) | [O] |
| 4 | sequence switch `0x1C0EF0` (table base `0x1C0F16`); index `fid - 0x1F = 0x8F` gives case `0x1C154E` | `tbh_lookup.py`; index 5 reproduces `0x1C1112` (function id 0x24) | [O] |
| 5 | case `0x1C154E`: `bl 0x1CB7AC(msg)`; `r5 == 0` goes to `0x1C14A0` (exit, **no reply**); nonzero logs `SendVDF error` and sends the error record (`0x68906A`) | linear decode `0x1C154E..0x1C1572` | [O] |
| 6 | `0x1CB7AC` is `InfraBB::Function::SendVDF_UpdateYuv(void *)` (string referenced by `adr` at `0x1CBA78`) | byte read of the image | [O] |
| 7 | builds a message with header word `0x03002001` (class `0x2001`, **cmd `0x0300`**) and length word `0x00010018`, then `bl 0x69A72E` (DFWRAP) with destination `movt r0,#0x9059` and reply or source queue `0x928407B9` | decode `0x1CB7C6..0x1CB7D6` and `0x1CBA10..0x1CBA20` | [O] header and queue; [I] the low half of the destination `0x9059000E` (same DFWRAP as 0x0119) |
| 8 | consumer: the VDF loop `0x1FF234` on queue `0x9059000E` (E9587). For kind 2 with source `0x928407B9` the default branch sets class `0x2001`, cmd **`0xF005`**, length 8 and calls the executor `0x6D100C` (E9587 section 2.2) | E9587 (static); E9588 and E9589 (the 0x0101 request on the same path reached `0x90590819`) | [O] E9587; [I] that the 0x0300 record takes the same branch |
| 9 | what the F005 command object does with cmd 0x0300 | not decoded; E9587 says the cmd word is read inside the F005 object and is not statically resolved | [U] |

Other facts [O]:
- The forwarder table index for 0x014F is the table that E9584 used for 0x0119 (`0x1C22EE`, indices `0x00..0x73`). Cmd 0x032F uses another table (not needed here).
- The per-command CP handler table is per command, not per class. The AP header is `0x200D` for both 0x014F and 0x0119.

### 1.1 Correction: `vt+0x1C` of the VdfDisplay subsystem factory is not a command factory

- `a6700_refs vtable 0xD07598` (fixed tool, python engine after a bad index cache was deleted): class `VDF::SubsystemFactory` (RTTI `N3VDF16SubsystemFactoryE`); slot `+0x10` = `0x6D100C` (the executor) and slot `+0x1C` = `0x6D1564` [O].
- Disassembly of `0x6D1564..0x6D1864` tests state fields at `0x10C4CC4` (`ldrb` at `+0x30`, `+0x44`, `+0x45`, `+0x54..0x57`, compared with 0, 1, 2, 4, 0x10, 0x40, 0x80 and 0xF) and calls `0x628C46` and `0x69F004` [O]. It is a status or flag routine as decoded so far. No command switch on 0x0300, 0x0101 or 0x014F appears in the first `0x300` bytes [O].
- **E9638 section 1.1 called `vt+0x1C` "the factory command". That label is withdrawn** [I]: the role of `0x6D1564` is [U]. Superseded in part by this item: E9638 section 1.1 and the factory wording of E9637 section 1 (step 3), which relied on it. The factory returns the command object for the record, and the record's behaviour is unchanged.

### 1.2 Where a DevCmdUpdateYuvPin would come from (open)

- The E9632 gate on `0x6C3D98` (vt+0x14 of UpdYuvPin) remains the entry of the class-2 poster chain. Whether cmd `0x0300` reaches a DevCmdUpdateYuvPin constructor is [U]. The static decode of the F005 object (step 9) is the next CP item.

## 2. AP side: the two 0x014F senders and their callers

### 2.1 Wrappers

| sender | ELF / Ghidra | header, cmd, length | direct caller | label |
| --- | --- | --- | --- | --- |
| `vdf_update_yuv` (`FUN_035bca4c`) | ELF `0x34bca4c` / Ghidra `0x35bca4c` | `0x200D`, **`0x014F`**, `0xA0` (E9616) | `FUN_03593dc4` (trace 9); call at ELF `0x3493dec` (`a6700_disasm xrefs`, one caller) | [O] |
| `vdf_update_yuv_for_auto_review` (`FUN_035ae55c`) | ELF `0x34ae55c` / Ghidra `0x35ae55c` | `0x200D`, **`0x014F`**, flag `0x8001` (`mov w0,#0x14f` at `0x35ae5ec`; `mov w0,#-0x7fff` at `0x35ae5f4`) | `FUN_03593d84` (ELF `0x3493dac`) | [O] |

### 2.2 Callers, named by strmap

- `FUN_03593dc4` (trace-9 sender) is called from `FUN_035124e8` (`sequence_playback_base::update_yuv(const ds_yc_info&, bool)`, string `EV UPYUV:STILL`), from `FUN_03512244` (`sequence_playback::update_yuv`), from `FUN_035185d4` (vtable of `sequence_playback_zoom`), from `FUN_03326210` (`sequence_auto_review::display_yc_proc_with_histgram`), from `FUN_0334e584` (`erase_individual_face_list`), from `FUN_0334eb28` (`draw_individual_face_list`), from `FUN_0335049c` (`draw_individual_face_list_face_memory`), and from `FUN_03353a48` and `FUN_03354700` (unnamed, one string each) [O]. The vtable-membership claims come from data-ref edges [O].
- `FUN_03593d84` (auto-review sender) is called from `FUN_03325c10` (`sequence_auto_review::display_yc_proc`), `FUN_03331c44` (`sequence_capture_custom_white_balance::run`, vtable slot), `FUN_03332328` (`sequence_capture_individual_face::end_draw_review_proc`), `FUN_033333f8` (unnamed; caller at `0x33335ec`) and `FUN_03326d64` (`sequence_auto_review::run`, vtable slot) [O].
- Every upstream caller is a virtual method on a sequence class. The indirect call sites are not resolved by strmap (27,077 indirect sites program-wide) [O limit]. So the trigger is the dispatch of the sequence object's update or run method [I].

### 2.3 What the upstream link needs

- The trigger is a call of one of those virtual methods on a live sequence object [I]. The objects are created by the sequence manager. Their construction and the event that starts them are not located [U].
- Constructor search for the `sequence_playback`, `sequence_auto_review` and `sequence_capture_custom_white_balance` vtables: an ADRP and ADD scan of `appFw` finds no code that writes the vtable base `0x4E3B460` (or base plus `0x10`), `0x4E35088` or `0x4E356C8`. So the vptr is written by a route that the scanner does not see [U]. The scanner itself was validated: it found the ELF string reference `0x408C140` at `0x34122D4` and `0x34123B0` [O].

## 3. Earlier AP chain (E9616) and where 0x014F sits in it

- The 0x0329 builder chain (`FUN_035b3a38` <- `FUN_03595404` <- `FUN_0332b710`) is not the 0x014F chain [O, E9616].
- The `sequence_boot run_i` child `FUN_03328b60` (AWAIT<1>, E9629) is reached in the window (control `E9582_CHILD_AWAIT1`, 1 hit) and calls the 0x0119 chain, not the 0x014F senders [O].
- None of the decoded callers in section 2.2 is the sequence_boot path. A direct link from sequence_boot `run_i` to the 0x014F senders was not checked [U].

## 4. Gated runs

| run | rung and window | gate files | AP gates | CP gates | verdict | receipt |
| --- | --- | --- | --- | --- | --- | --- |
| `e9636-g1` | `e9590` to 60000, log only, preset `e9590` | `e9636_cp_gates.txt` (the e9635b base plus 4 new); `e9636_ap_gates.txt` (the e9616 base plus 6 new) | 6 new E9636 gates, **0 hits** | 4 new, **0 hits** | reached; 0 of 10 checks failed; epoch 60000 | WSL run root (not tracked): gate JSON, AP and CP gate logs |
| `e9636-g2` | same | `e9636_cp_g2_gates.txt` (the CP set); `e9636_ap_g2_gates.txt` (g1 plus 4 new auto-review and capture gates) | 10 new E9636 gates, **0 hits** | 4 new, **0 hits** | reached; 0 of 10 checks failed; epoch 60000 | WSL run root (not tracked) |

- The two runs have identical AP `HIT` line counts (21,344) and identical control counts: the result is repeatable [O].
- All E9636 rows (14 distinct gates) have `sig_miss=0` [O]. The gate set was validated by a dry run (15 CP and 235 AP gates; g2 has 239 AP) [O].
- Both runs were launched with `a6700_gate_run` at rung `e9590`, preset `e9590`, epoch 60000, prefix `e9636`, and ran in parallel. Wall time was about 7 minutes each [O].
- The earlier E9616 gates `E9616_AP_UPDYUV_TRACE9` and `E9616_AP_UPDYUV_WRAP` (0 hits in E9616) were in the base set of both runs and again gave 0 hits [O].
- Failed or refused receipts in this set: none. The launcher output files of the two runs are empty (the verdicts are in the run roots) [O].

### 4.1 Positive controls in the same runs

| control | hits (g1 / g2) | what it shows |
| --- | --- | --- |
| `E9616_AP_0329_TRACE_SITE`, `E9616_AP_0329_CALLSITE`, `E9616_AP_0329_BUILDER` | 1 / 1 each | the AP gate path and the sequence_boot sender family are live |
| `E9582_CHILD_AWAIT1`, `E9574_AWAIT1_ENTRY`, `E9582_GETTER_11F_RET` | 1 / 1 each | the AWAIT<1> child is live |
| `E9635_CTL_CTOR` 1628, `E9635_CTL_PROMO` 1627, `E9635_CTL_SYSV` 813 | identical to E9634 and E9635 | the CP gate path is live |

- Limit: no positive control exists for the playback or capture update path itself, because that path is not reached in this window. The zeros are therefore valid for "no entry of these functions in the window" (signatures matched, path live). They are not valid for "the functions cannot be reached in principle" [O, I].

## 5. First unreached link and frontier

1. [O-neg] All AP entries of the 0x014F senders and of their direct callers are unreached in the window (section 4 and the E9616 gates).
2. [I] The first unreached link is the virtual call that starts a sequence_playback, sequence_auto_review or capture-review `update_yuv` or `run`.
3. [U] What starts those sequences. Candidates, not verified: a playback or capture key or input, a shutter or review trigger after capture, a mode switch. The co-sim has hardware-key input (E9452), so a key event is possible in principle [I].
4. Frontier class: AP software state with an event dependency [I]. Not shown to be hardware [U]. The CP is not the sender of a trigger for these sequences in the decoded paths [A].
5. [A] Owner-reported physical state (monitor folded, display facing out, no HDMI cable) does not exercise these sequences by itself, and the capture state of the camera during the owner dumps is not known. The owner dumps cannot show whether the capture or review sequence ran.

## 6. Hardware model design

Not warranted by the evidence. No register, bit, INTID or period is shown for the trigger (section 5, item 3 is unknown). Revisit when the trigger source is named.

## 7. Open questions

1. [U] What cmd `0x0300` (DataflowInfra, class `0x2001`) does in the F005 object, and whether it creates a DevCmdUpdateYuvPin (decode the F005 object's command switch).
2. [U] Who owns the `SendVDF_UpdateYuv` consumer chain (`0x9059000E` after the default F005 branch), and whether the record reaches `0x90590819` as cmd `0x0101` does (E9588).
3. [U] The sequence event that starts the playback, auto-review or capture-review sequences in the co-sim, its input and its object constructors (the ADRP scan gave no vptr writes).
4. [U] The low half of the `0x0300` destination (`0x9059000E`) is inferred from the same DFWRAP as 0x0119 [I].
