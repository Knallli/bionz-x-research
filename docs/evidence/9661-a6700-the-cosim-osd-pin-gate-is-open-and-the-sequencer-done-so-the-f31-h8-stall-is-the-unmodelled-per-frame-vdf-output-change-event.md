# E9661 — the co-sim OSD-pin gate is open and the sequencer is done; the F31-H8 content stall is the unmodelled per-frame VDF output-change event, not the startup gate

Scope: static research on `cpapp-b.bin` (Ghidra derived project `cp-annot-b78bcb7bd95b`, port 8093, read-only) plus the coordinator's offline RAM reads on pinned rungs. No QEMU run, no camera/USB/SD, no saves on shared ports. Supersedes part of E9659/E9660 (their co-sim conclusion, not their decoded mechanism).

## 1. Coordinator observation — the correction [O]

Coordinator `a6700_ram` read, 2026-12-09, rungs `f085-e81501` and `e9590` (offline RAM at the pinned rungs, no run; identical values on both rungs):

| word | address | value | meaning |
|---|---|---|---|
| ee_play | `0x01FEB51F` (display-task `+0x10BF`) | `0x01` | set |
| boot_fact_type | `0x01FEB588` (display-task `+0x1128`) | `8` | SnapShotBoot |
| OSD-pin sequencer control word | `0x01FEB558` (`+0x10F8`) | `2` | DONE |
| OsdPinIF hub vtable | `0x019CC1BC` | `0x00E7D6E4`, `+4 = 1` | initialized, connected |
| BEAppManager phase-2 gate | `0x016D25CC` | `0` | closed |

So in this co-sim the step-5 gate is **OPEN** (ee_play set AND boot_fact_type = 8 = SnapShotBoot) and the OSD-pin sequencer **finished** (control word 2) before epoch 32900. The E9659/E9660 reading "the gate stays closed on a cold-boot co-sim" is **refuted for this co-sim**; their decoded gate mechanism (`ee_play != 0 OR boot_fact_type ∈ {4,8}`, E9659/E9660) stands unchanged. The BEAppManager phase-2 gate word `0x016D25CC` is still 0.

## 2. What the DONE state does (static) [O]

- Step 5 `VDFDisp::OsdPinSeqStep` (`0x19C850`): `if (+0x10F8 == 2) return;` — the five sub-steps (`0x19C9A4`, `0x19CCEC`, `0x19D37C`, `0x19D8C4`, `0x19DA4C`) run only in states 0/1. In DONE the sequencer is inert.
- The 14-state handshake `VDFDisp::OsdPinHandshake14` (`0x19D37C`) is terminal at state `0xD` (case 0xD returns; posts nothing). It ran to completion before the window (E9652: hub connected at rung).
- The display dispatcher `VDFDisp::Dispatch5` (`0x66E848`) runs five submachines per received message: `LogoDisplayState`, `LogoHdmiState` (`0x19E9D8`), `SoundState`, `EePlayState` (`0x19DC18`), `OsdPinSeqStep`. `EePlayState` and `LogoHdmiState` post VDF commands to queue `0x9059000e`, **not** the OsdPinIF queue.

## 3. The per-update output-change event [O]

Event shape (coordinator): category `0x1000`, type `0x102`, event/kind 7, on dataflow queue `0x9080003B` (OsdPinIF endpoint `0x19CC278`).

Decoder `FUN_00566698` (OsdPinIF event kind): reads `param_3[0]` = category (must be `0x1000`), `param_3[1]` = type; maps type → kind: `0→0, 1→1, 2→3, 0x100→5, 0x101→6, **0x102→7**, 0x8100→2, 0x8101→4`. Kind 7 → post-connect dispatcher `0x566784` case 7 → `HandleReceivePinMsg` `0x566B08` → unit classifier `FUN_00bd576c` → `0x56727C` → fires hub `+0x80` pair → trigger `0xBD4933` → `[0x016AE0E4]` → `updateFrameBuffer` `0x16A3B8` → id-3 message → fbChange `+0x44` → `0x016D25CC = 1` → BEAppManager phase 2 consumes `+0x11C`.

> **Corrected in part (E9663, 2026-12-10).** The bullets below that call the handshake `0x19D37C` the only construction site of queue `0x9080003B` and place a category-`0x1000` post to that queue in its case 6 are wrong: the qid is also built at `0x565A62` (OsdPinIF constructor), `0x5667E8` (GetPin reply) and `0x5686DE` (task `0x5686C8`), and every message of the handshake goes through helper `0x19C1B4` to the module's own queue `0x90BF0274`. The per-frame event has no static CP sender, but the producer class is now named: `VDF::PinMemMgrCmdOsdNotifyOutputInfo` (E9663 section 3, issue path [U]). The RAM reads (section 1) and the open-gate finding stand.

## 4. Who produces the per-update event [O] / [I]

- The **only** construction site of queue constant `0x9080003B` in `cpapp-b.bin` is the one-shot handshake `0x19D37C` (case 6) (`a6700_binsearch consts 0x9080003B --cp` → 1 site). [O]
- The send helper `FUN_0019C1B4` is called only from `0x19D37C`, `EePlayState 0x19DC18` and `LogoHdmiState 0x19E9D8`; the latter two post to `0x9059000e`, not `0x9080003B`. [O]
- The hub `+0x80` pair is fired only at `0x56727C` (LAB_00567480, `param_6 != 0`) and `0x566E84` (connect); both are reached only via messages on queue `0x9080003B`. [O]
- No CP INTID handler posts to `0x9080003B` (E9656: the INTID handlers post category-`0x284` events to queue `0x8F013A`). [O]

**Therefore**, after the one-shot connect handshake, **no CP software path produces the type-0x102 output-change event**. [I] The per-frame producer is external to the CP OSD-pin/display software family: the VDF display pipeline (frame-buffer switch / OSD output) raises the output-change notify, delivered as the category-0x1000/type-0x102 DataflowInfra message to the OsdPinIF endpoint. The co-sim does not model this hardware event, so the message never appears and the chain stalls. The class family (`VDF::PinMemMgrCmdOsdNotifyOutputInfo`, `VDF::VdfOsdPinManager`, `cpgrm::fbm::RingBuffer<DataflowInfra_StdOsd, PIN_OSD_NOTIFY_OUTPUT_INFO, 64>` at `0x026362E4`) places the producer in the VDF OSD-pin/pin-memory pipeline; their typeinfo strings (`0xCB6F90`, `0xCB6653`) have **no code construction sites**, so the drive path is not pinned by name. [U]

## 5. Who else writes 0x016D25CC / BEAppManager+0x44 [O]

- `0x016D25CC`: **sole writer `0x16AEB0`** (`str r0, [r5]`, r5 = `0x016D25CC` built at `0x16AE98`), inside the fbChange body, gated by the fbChange flag `+0x44`. r5 is reassigned to a different object at `0x16AF0A` (`mov r5, r0` after `bl 0x16A534`), so the later `[r5]` stores (`0x16AF10/18/22/48`) target another struct, not the gate word. The other `0x016D25CC` references are reads (`0x16AEA6`, `0x16AF00`, `0x16AF92`). No other writer.
- BEAppManager `+0x44` (fbChange): **sole setter `0x16BB36`** (`strb 1`, `processMsgFrameBuffer 0x16BA1C`, reached only from the id-3 message); `main()` only clears it. No other writer.
- Both require the hub output-change event to fire. The chain is single-threaded: no alternative writer exists to open phase 2.

## 6. FOR COORDINATOR

The simulator must deliver the **per-frame VDF output-change event**: the category-`0x1000` / type-`0x102` DataflowInfra message on queue `0x9080003B` (OsdPinIF endpoint `0x19CC278`, hub `0x019CC1BC`). Without it, `updateFrameBuffer` (`0x16A3B8`) never runs, fbChange/`0x016D25CC` stay 0, BEAppManager phase 2 never consumes `+0x11C`, and the AP's OSD batch is never completed (the ~5.6 s retry cadence). This is a **hardware/model gap**, not a firmware gate: the startup gate is open and the sequencer is done. The exact hardware source (the VDF register/IRQ that raises the output-change notify per frame-buffer switch) is `[U]` statically — the VdfOsdPinManager/PinMemMgr typeinfo strings have no code construction sites, so the drive path is not pinned by name.

## 7. Next boundary

- Static (no run): pin the VDF output-change hardware source — the register/IRQ that raises the OSD output-change notify per frame-buffer switch. Candidates: the VDF frame-output interrupt, or a PinMemMgr notify register. The typeinfo-only class family means the producer must be found via the dataflow sender/endpoint, not by name.
- Run (needs go-ahead): from pinned rung `f085-e81501`, gate the producer/hub chain (`0x566698`, `0x566B08`, `0x56727C`, `0x16A3B8`, `0x16AEB0`) to confirm no producer fires and to capture what (if anything) raises the event. One finding, one run.

## 8. Provenance

- Static decode (Ghidra MCP `ghidra_derived`, read-only): `0x19C850`, `0x19D37C`, `0x66E848`, `0x19DC18`, `0x19E9D8`, `0x566698`, `0xbd576c`, `0x566B08`, `0x566784`, `0x56727C`, `0x19C1B4`; disasm `0x16ADE0..0x16B130` (fbChange body), `0x16AE90..0x16AF60`.
- CLI: `a6700_refs who` (0x19C1B4, 0x19C9A4, 0x19CCEC, 0x6701B4, 0x66E848, 0x678F98, ring/notify stubs, 0x16AEB0), `a6700_binsearch consts 0x9080003B / 0x016D25CC / 0xCB6D80 / 0xCB6F90 / 0xCB6653`, `a6700_refs find OsdNotifyOutput`.
- Coordinator `a6700_ram` read 2026-12-09, rungs `f085-e81501` / `e9590` (offline RAM, no run).
- Map claim C9317. Frontier F31-H8 owner_note updated; E9659 §3 and E9660 §3 carry superseded notes.