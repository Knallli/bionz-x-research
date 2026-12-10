# E9663 — static re-check of the E9662 notes: the per-frame output-change producer class is named (VDF::PinMemMgrCmdOsdNotifyOutputInfo, issue path [U]); the AP exclusion holds only for appFw.so; the CP interrupt dispatch table is functional; the ExtFl 0x82C..0x87F family is external-flash menu plumbing (corrects E9655)

- **Frontier ids:** F31 (rows F31-H6, F31-H7, F31-H8) and F29 (row F29-H5). Continues E9661 (queue `0x9080003B`, per-frame output-change producer).
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9662/notes.md` and `handoff.md` (written by a smaller local model; not material evidence). Every claim of the notes was re-checked below with the static tools; what did not hold is marked. Scripts under `artifacts/a6700-boot/analysis/notes/e9662/scripts/`: `movs_movt_scan.py`, `queue_names.py` (from the notes) and `e9663_*.py` (this re-check).
- **Date:** 2026-12-10. **Scope:** static only. No simulator run, no camera, USB, SD or `/dev/mem`; shared Ghidra ports 8089-8092 were not opened (read-only CLI tools on the pinned binaries only).
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities (sha256):** `artifacts/a6700-boot/cp-fw/cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (Ghidra address = file offset + `0x108000`); `usr_full/lib/appFw.so` `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`; `usr_full/lib/libObj.so` `a8103e850d638df2939536fb1a2fcc041320920aa3c024f7db48bc4b5b07b8a9`; `usr_full/lib/AdjChkConfig.so` `aa02a0a7977bc7d08cc5b6c7b2f14ac324046448c5b08bdd2faf203d03928b8d` (all under `artifacts/a6700-boot/analysis/`).

## 1. Verdict per claim

| # | Claim of the notes | Verdict |
|---|---|---|
| 1 | The AP side is ruled out as the producer of the per-frame type-0x102 event | **Downgraded.** The appFw.so facts hold; the notes' "no other AP ELF builds the qid" is **false**: `libObj.so` and `AdjChkConfig.so` build `0x9080003B` too (section 2). No AP sender of type `0x102` was found [O-neg, bounded]; the exclusion is [I], not [O-neg]. |
| 2 | CP producer class `VDF::PinMemMgrCmdOsdNotifyOutputInfo` (typeinfo `0xCB6D80`, vtable `0xD062B4`, Execute `0x6C7A78` -> fill `0x6CA2C8`); queue objects resolve by low-16 index | **Holds** for the class, vtable, Execute slot and the index lookup [O]. **Downgraded:** "fills `37C_DataflowInfra_Entry_OsdNotifyOutput`, received as kind 7" is a name-level association [I]; the fill keys a pin slot on `0x100` (section 3). Issue path [U]. |
| 3 | INTID table `0xCF5DA8` is functional (task `0x1BBDD8`, walker `0x68755E`, 8-byte stride, 123 slots) | **Holds**, with two corrections: the id range is not `0x100..0x17B` (it spans `0x100..0x501`), and the handler layer is not the whole story (section 4). |
| 3b | F31-H7: no software toggle detection, E9580 pure line model stays the contract | **Downgraded to [I], row stays open**: only the handler layer shows no detection; the layer that produces the `{intid, payload}` messages is not in the application image [U]. |
| 3c | "F31-H6 owner question text" | **Mislabelled.** The question (doorbell count over 1 s) belongs to F31-H7 (doorbell line contract); F31-H6 (VFC2 pairing) keeps its own owner read. Recorded on H7. |
| 4 | F29-H5: ids `0x82C..0x87F` are external-flash menu plumbing, not event-source configuration | **Holds** [O]/[I] (section 5). E9655's reading is corrected. |
| 5 | Six cp.toml ledger names | Five hold, one renamed (section 6). |

## 2. AP side (claim 1)

Re-check commands (repo root, `./venv/Scripts/python.exe`): `-m tools.research.a6700_binsearch qid 0x9080003B`; `-m tools.research.a6700_disasm disasm <elf> --addr A --vaddr`; `-m tools.research.a6700_disasm xrefs <elf> A`; scripts `e9663_ap_adrp_readers.py`, `e9663_ap_type_consts.py`.

- [O] appFw.so builds `0x9080003B` (movz/movk pair) at exactly three sites: `0x1899038` (one-shot registration function `0x1898C58`, writes the entry `0x145B64E0` = `{qid, ..., 1, 3, 0}`) and `0x356D558` / `0x356D980` (the two queue-name tables; the qid is named `GRM`, string pool `0x40DA515`).
- [O-neg] An ADRP-to-page-`0x145B6000` scan of appFw.so `.text` finds no `+0x4E0` user outside the registration function range `0x1898C58..0x189E000`; the other ADRP sites outside it (`0x356EDEC..`, `0x35721EC..`) use other page offsets. So no per-entry static reader. [U] A walker that iterates the whole table by base and stride would not form `+0x4E0`; "registration metadata only" stays [I].
- [O] `0x356E590` builds the 0x20-byte struct `{0x90590818, 0, 2, 1, 0x91670464, 0, 1, 4}` at `sp+0x40`, calls `0x34CED74` (error string `...error disconnect:VDF to SCALAR`, line `0x27B`) and then `0x34CE8A0` (`...error connect...`, line `0x283`), tag string `0x40DA5A8` `set_remote_status_pin_topology`; returns 0 or 2 in `*x1`. [I] It reconnects VDF to SCALAR; it never builds `0x9080003B` and carries no per-frame data. This part of the claim holds.
- **Correction [O]:** the qid is also built by other AP ELFs.
  - `libObj.so` `0xE3FC8` (movz/movk): the constructor `0xE3FC4` passes it as `w3` to the base constructor `0xE2F40` and stores a vtable; called from `0xE02A8`.
  - `AdjChkConfig.so` `0x93EC` and `0x9E30` (static table writes beside `0x909A015A`) and `0xDDB4` (`cmp w0, #0x9080003B`: a qid comparison, a reader).
  - The same `libObj.so` holds two message builders, `0xE2F6C` and `0xE3090`, that write the halfword header `{0x1000, type 0, len 0x18, 2}` plus a reply buffer header `{0x1000, 0x8000, 0x20, 2}` (callers `0xEECA0`, `0xEEC74`). [I] That is the AP requester of the GetPin exchange: type 0 = decoder kind 0, reply type `0x8000` (matches the CP reply layout of E9662 section 4).
  - A constant scan of `libObj.so` for `mov w,#0x102` near `#0x1000` finds one unrelated site (`0x1AF850`, a `csel` of 2/0x102 into a struct halfword); `AdjChkConfig.so` has none. [O-neg, bounded: the scan sees only immediate moves.] No AP sender of type `0x102` found.
- Verdict: the AP is the GetPin requester and topology client of the topic [I]; the evidence that it does not also post the per-frame type-`0x102` event is [O-neg, bounded] only. The F31-H8 producer is the CP VDF pin driver by section 3 [I].

## 3. CP side (claim 2)

Commands: `-m tools.research.a6700_disasm disasm cp --cp --addr A`, `-m tools.research.a6700_refs strings/who`, `-m tools.research.a6700_binsearch consts`, scripts `movs_movt_scan.py`, `e9663_cp_vdf_vtables.py`.

- [O] Build-site census of `0x9080003B` in cpapp-b.bin (the six `movt #0x9080` sites): `0x19D3A2/0x19D3B4` (handshake `0x19D37C`, register `sl`), `0x565A62/0x565A6C` (`OsdPinIF` constructor: `str.w r0,[r4,#0xB0]`), `0x5667E8/0x5667EA` (`HandlePinEventGetPin` `0x5667C8`, passes the qid to `0x677ADA` and `0x677A8C`, writes `{0x1000, 0x8000, 0x20, 2}`), `0x5686DE/0x5686EC` (task `0x5686C8`, `r1` of `0x1A35D8(0x019CC40C, qid, 0x19CC278, -1)`); the other two `movt #0x9080` sites (`0x569374`, `0x569588`) belong to a different qid `0x90800911`. `a6700_binsearch consts --cp` (movw/movt only) reports one site; the notes' reason (movs/movz low halves are missed) holds, see friction.
- [O] `0x19C1B4`, the handshake send helper, attaches every message to the module's own queue `0x90BF0274` (`movw/movt` at `0x19C1D4/0x19C1D8`, then `0x677A8C`); `r1` is payload. In `0x19D37C` the register `sl` (the qid) is overwritten with `1` (`0x19D464`) and `6` (`0x19D5D6`) inside the cases, and every call is `bl 0x19C1B4`. **Correction of E9661 section 4 [O]:** the handshake does not post to queue `0x9080003B`; the claim "the only construction site is the handshake, case 6 posts the category-0x1000 message to `0x9080003B`" is wrong about the destination. The sole CP sender found to `0x9080003B` is the GetPin reply (type `0x8000`, which is no decoder kind). The per-frame type-`0x102` event still has no static CP sender [O-neg].
- [O] Decoder `0x566698`: halfword `[msg+0]` must be `0x1000`; types `0 -> kind 0`, `1 -> 1`, `2 -> 3`, `0x100 -> 5`, `0x101 -> 6`, `0x102 -> 7`, `0x8100 -> 2`, `0x8101 -> 4`, else `0xE`. Post-connect dispatcher `0x566784` (tbb, 8 cases): kind 0 -> `0x5667C8`, 3 -> `0x5668D4`, 4 -> `0x566988`, 6 -> `0x566A4C`, 7 -> `0x566B08` (log `OsdPinIF::HandleReceivePinMsg() Receive Output Change Notify Handle[0x%04x]`); kinds 1, 2, 5 return without action. Pre-connect dispatcher `0x566BD4`: kinds 0, 1, 2, 5 and 7 are active (0 -> `0x5667C8`, 1 -> `0x566C1C`, 2 -> `0x566D2C`, **5** -> `0x566DDC`, 7 -> `0x566E84`); the notes' "case 3 = `0x566DDC`" is wrong.
- [O] The class: typeinfo `0xCB6D80` (`N3VDF31PinMemMgrCmdOsdNotifyOutputInfoE`), vtable header `0xD062AC` (`0`, `&typeinfo = 0xD062CC`), methods `0xD062B4..0xD062C8` = `0x6C7A50`, `0x6C7A52`, `0x1FBA38` (shared base slot), `0x6C7A56`, `0x6C7A66`, `0x6C7A78`; typeinfo `0xD062CC = {0xE85FC4, 0xCB6D80, 0xD0623C}` with the shared base `PinMemMgrCmd` typeinfo `0xD0623C`. `0x6C7A78` (`this, cmd`): virtual call `[[cmd]+8]`, `0x6C9B28`, then `0x6CA2C8(r0, cmd)`; a non-zero result is logged through `0x6D2ED2` (id `0x20A`, line `0x5F`). Sibling commands (`CmdOsdNotifyTimeInfo`, `CmdRecv`, `CmdUpdateYuv`, `CmdYcNotifyOutputRequest`, ...) follow in `0xD062F8..0xD063F8`. The notes' VdfOsdPinManager vtable address `0xD0658C` is off: its typeinfo is `0xD065B0` and its methods end there (`0x6C84A4`, `0x6CA676`, `0x6C9B32`, `0x6C9BDA`, `0x6C9EAA`, `0x6CA06E`).
- [O] `0x6CA2C8`: calls `0x6C80D8`, `0x6C82D8`, `0x678CC2`; when its local flag is zero it calls `0x6CA414`, scans a 64-entry table of `0x14`-byte records (`[+4] == 0x100`), writes `{1, <0x18-byte copy of the command info>, 3 x zeroed 0x18 blocks, ...}` into the slot, posts through `0x6C8338` / an object vcall (`0x6D2768`) and ends with `0x1FC180`. It is a pin-slot fill from the command [O]; **"it fills the 37C entry that OsdPinIF receives as kind 7" is [I]** (name match `NotifyOutputInfo` / `OsdNotifyOutput`, receive log `Receive Output Change Notify` at kind 7). The slot key `0x100` is the VDF pin-type, but `0x100` is also the decoder type of kind 5, which `0x566784` drops: the pairing of this command with type `0x102` is [U] and is the first thing a run or a code read of `0x6C8338` must settle.
- [O] Dynamic addressing: `0x559334` masks the qid (`uxth`) and calls `0xBCF53A`, which refuses an index above `0x3F` and reads the queue object from the 64-slot table at `0x11DF7C0` (`[0x11DF7C0 + 4*idx + 8]`); `0x1A35D8` calls `0x559334`. So a sender can reach the topic by queue index without the constant [O]; whether one does is [U].
- [O-neg] No literal data word `0x9080003B` in cpapp-b.bin; no construction of the vptrs `0xD062B4` / `VdfOsdPinManager` / `DevCmdUpdateOsdPin` in the decoded range (weak negative: linear sweep, see friction).

## 4. Interrupt dispatch table and the doorbell (claim 3)

- [O] `0x1BBDD8` builds `0x92840747` (`movw #0x747` at `0x1BBDE2`, `movt #0x9284` at `0x1BBDE8`), blocks in `0x559334(qid, &msg, -1)`, posts a category-`0x284` message through `0x69A484`, and calls `0x68755E` at `0x1BBF92`; `0x1C2204` calls it at `0x1C221A` (`a6700_refs who 0x68755E`).
- [O] `0x68755E`: `r2 = [r0,#2]` (a halfword of the message), table base `0xCF5DA8`, 8-byte stride, at most `0x7B` = 123 entries, `ldrh [ip, r1, lsl #3]` compared with `r2`, handler word at `+4`, `blx`. The table decodes to 123 `{halfword id, pad, handler}` entries (`0xCF5DA8..0xCF6180`, then a zero entry and object pointers). The ids are **not** `0x100..0x17B`: `0x100..0x173` (54 entries), `0x300..0x322` (35), `0x400..0x42A` (32), `0x500` and `0x501` (2); all 123 ids are distinct (id `0x122` = INTID 290 -> handler `0x1BDE15`, matching E9656). E9656/C9312 ("44 pairs, `0x100..0x168`") read only the first 44 entries.
- [I] Names with "irq" assume the ids are GIC INTIDs; they are verified only for `0x122`. The ids `0x300..0x501` may be other event classes [U].
- [U] The producer of the `{id, payload}` messages on `0x92840747` is not in the application image (a linear movt census is a weak negative, see friction); the GIC/ISR layer (`ARM_GICD`/`ARM_GICC` strings at `0x601720..0x601CF0`) is not decoded.
- **F31-H7 [I]:** the handlers do no pin-level read or previous-level compare (E9656) and the dispatcher is a plain id lookup, so no software toggle detection exists at the handler layer. Software detection in the ISR layer below is not excluded, and the GIC trigger configuration of INTID 290 was not found. The E9580 pure line model is the consistent reading but not proven; the row stays open.
- **Owner question (belongs to F31-H7, not H6; camera, needs go-ahead):** "On a live ILCE-6700, do the `/proc/interrupts` counts of the doorbell line (`pcie_ep_int_lo`) track the CP BELL count 1:1 over 1 s while the ring queue drains, i.e. does the hardware turn each CP P18.3 level change into exactly one AP-visible edge?"

## 5. F29-H5 (claim 4)

- [O] The command table at `0xE51508` has 16-byte records `{cmd_id, name_ptr, type, 0}` (the notes' "12-byte" is wrong; E9655 section 4 had 16), 32 records `0x82C..0x87F` (`0xE51508..0xE516F8`) ending at `{0x880, "dummy"}`, plus a second group at `0xE51C98` (`0x858..0x87C`: `ExtFlEvSftAbsRangeExist`, `ExtFlEvSfGpFunc`, `ExtFlEvSfGpAbsRangeExistMax`, `ExtFlEvSfGpExist`, `ExtFlEvSftGpAllFunc`, `ExtFlEvSftGpAllExist`). Names: `ExtFlMLvlGpMLvlSelSet{1..4}{Sel,Set,SetValue,SetValue2}`, `ExtFlEvSfGpEvSftSelSet{0..4}{EvSftSel,SetValue,SetValue2}`, `ExtFlEvSftGpAllEvSftSelSet{Sel,SetValue,SetValue2}`. The ids `0x867/0x868/0x869` repeat over the slot sets `0..4`, so the slot is in the request, not the id.
- [O] Corroborating menu-check strings: `CheckSetExtFlashManualLevelSetting` `0x35AA84`, `CheckSetExtFlashEvShiftValue` `0x35AD08`, `CheckSetExtFlashEvShiftGpAllValue` `0x35AE64`, `ExtFlRetReqId` `0xF8FF20`. [I] `ExtFl` = external flash, `MLvl` = manual level, `EvSft` / `EvSf` = EV shift, `Gp` = group.
- **Correction of E9655 sections 3, 4, 6 and C9311 [I]:** the family is external-flash menu command plumbing, not "event-source selection per input slot" and not the CP input-wiring mechanism. It is consistent with E9658 (the display task drops the messages). F29-H5 loses this lead.
- [O] The CP wiring vocabulary for the VPH inputs is the PBL AIC port names `PBL_AIC_PORT_G13_VPH_R1/R3/R4/R5/R7/R8/R9/R10` (from `0xFA53CC`, e.g. `0xFA53CC` = `PBL_AIC_PORT_G13_VPH_R1`) and `PBL_DCD_IP_VPH_R0/R1/R4/R6..R10` (`0xFA7948..`). [I, lead] Input 15 (VPH_PNL frame tick) is plausibly one of these; the mapping is [U]. Next static step: the reader of the name table at `0xFA53CC`, then a match against the emulator DevPanel unit-2 input map (emulators checkout).

## 6. Ledger names (claim 5)

`git diff docs/map/annotations/cp.toml` (uncommitted by the earlier session) added six `[[function]]` entries; each was checked against the disassembly:

| Address | Name | Verdict |
|---|---|---|
| `0x5667C8` | `OsdPinIF::HandlePinEventGetPin` | holds (own log string `OsdPinIF::HandlePinEventGetPin() reply id[0x%x]`; case 0 of both dispatchers) |
| `0x566784` | `OsdPinIF::PostConnectPinMsgDispatch` | holds (tbb dispatcher, kinds 0, 3, 4, 6, 7; matches the existing label) |
| `0x566BD4` | was `...HandleReceivePinMsgDispatch` | **renamed** `...PreConnectPinMsgDispatch`: it is the pre-connect executor (existing label: executor `0xBD5532`), not the `HandleReceivePinMsg` handler `0x566B08` |
| `0x68755E` | `CP_irq_table_dispatch` | holds as an id-table dispatch; "irq" verified for id `0x122` only [I] |
| `0x1BBDD8` | `CP_irq_demux_task_9284_0747` | holds (task on queue `0x92840747`, calls `0x68755E`); "irq" [I] as above |
| `0x6CA2C8` | `VDF_PinMemMgrCmdOsdNotifyOutputInfo_fill` | holds as a pin-slot fill called from the command's Execute slot; the 37C association is [I] |

Evidence field of all six: E9663.

## 7. Corrections of earlier records

- **E9655** (sections 3, 4, 6; claim C9311, retracted by C9320): the `0x82C..0x87F` family is external-flash menu plumbing (section 5).
- **E9656** (claim C9312, retracted by C9319): the table `0xCF5DA8` has 123 entries, ids `0x100..0x501`, and is the functional dispatch table of task `0x1BBDD8`; the "44 entries, `0x100..0x168`" reading is incomplete. The handler-shape finding stands.
- **E9661** (section 4; claim C9317): "the only construction site of `0x9080003B` is the handshake case 6" is wrong (three further sites; the handshake posts to `0x90BF0274`); "the per-frame producer is external to the CP software family" is replaced by the named VDF command class (sections 3, 8). The RAM reads and the open gate/DONE finding stand.

## 8. Next boundary and the coordinator gate list (nothing was run)

- Static: who enqueues a `PinMemMgrCmdOsdNotifyOutputInfo` command (the PinMemMgr command bus; `VdfOsdPinManager` method `0x6CA690` builds `{0x2001, 0xF01A, 0x28, 1}` frames), what the object vcall in `0x6CA2C8` / `0x6C8338` posts, and whether its type is `0x102`. Also the readers of capture register `0x01FF2594` and the category-`0x284` messages (E9656 [U]).
- Run (needs go-ahead; one finding run from rung `f142-e80000`, CP trace): gates `0x5667C8`, `0x6C7A78`, `0x6CA2C8`, `0x6C9B28`, `0x677ADA` with a qid check (expect no hit for the GRM topic from the pin driver), `0xBCF53A` with index `0x3B`. On hardware the pair `0x6C7A78`/`0x6CA2C8` per frame is expected before a kind-7 delivery; in the co-sim all are expected silent. Observer-free control (E9211) applies to any stop claim.
- Camera: the F31-H7 owner question in section 4.

## 9. Assumptions, failures, repeatability

- [A] The pinned `cpapp-b.bin` and `usr_full` are the identity of the E9661 session. [A] The disassembly tools decode Thumb-2 correctly at the cited addresses (spot checks against raw bytes).
- Failures: the first combined `a6700_binsearch qid ... && consts ...` call exceeded the foreground limit (it completes in the background); a numpy-based scan failed (no numpy in the venv) and was rewritten with `array`. Nothing was left running.
- Repeat with the commands of sections 2 to 5 and the scripts under `artifacts/a6700-boot/analysis/notes/e9662/scripts/` (`e9663_cp_tables.py`, `e9663_cp_vdf_vtables.py`, `e9663_cp_extfl_table.py`, `e9663_ap_adrp_readers.py <elf> 0x145B6000 0x4E0`, `e9663_ap_type_consts.py libObj.so AdjChkConfig.so`).

## 10. Provenance

Map claims C9318 to C9321 (`docs/map/sources/qemu-a6700.toml`); frontier rows F31-H6, F31-H7, F31-H8 and F29-H5 updated; ledger `docs/map/annotations/cp.toml` (six functions, `annotations apply cp`). The notes folder `e9662` holds the source notes and receipts; `knowledge_map find E9662` lists it.
