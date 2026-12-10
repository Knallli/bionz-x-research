# E9737 — OSD pin forward chain and VEF NoMem path: no PinSend reaches PinMemMgr at f085-e81501

- **Frontier ids:** F31 (row F31-H8, context only). Continues E9668, E9670 and E9671.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9730` (coordinator), `e9727-verify` (second-model check), `e9731` (builder table), `e9733`, `e9734`, `e9736`; run `e9732-g4`. Working ids; not material evidence. This record is the re-check of the claims below against the image.
- **Date:** 2026-12-10. **Scope:** offline: host disassembly of `cpapp-b.bin` (`a6700_disasm`, `a6700_refs check/vtable`), the stored gate receipt of `e9732-g4` and a rung read taken from the notes. No new simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (Ghidra VA = file offset + 0x108000); rung `f085-e81501`; gate file `artifacts/a6700-boot/gates/e9732_cp_gates.txt` sha256 `46d3df0d8467a8b7c1615779d67998cf6731a2a5c570ed619bcd67aa1bddcb10`.

## 1. Verdict

| # | Claim of the notes | Verdict |
|---|---|---|
| a | `VDF::PinMemMgrCmdPinSend` (vtable `0xD06750`, slot 3 serializer `0x6CB22A`, slot 5 execute `0x6CB24C`) is the `{0x1000,0x102}` command | **CONFIRMED** [O] for the vtable, RTTI `N3VDF19PinMemMgrCmdPinSendE` and slot addresses (`a6700_refs vtable`); that the serializer writes `{0x1000,0x102}` is from the notes [O from notes] |
| b | `execute` reads the type from `[cmd+0x10]` and dispatches only types `<= 8` with `(1<<type) & 0x153` through selector `0x1FC424` | **CONFIRMED** [O]: `ldr r1,[r4,#0x10]` `0x6CB266`, `cmp r1,#8` / `bhi` `0x6CB268..0x6CB26A`, `movw r3,#0x153` / `tst` `0x6CB26E..0x6CB274`. Mask `0x153` accepts types 0, 1, 4, 6, 8 |
| c | Type 1 selects `VDF::VdfOsdPinManager` (`0x010B2160`, vtable `0xD06598`), whose slot 5 `0x6CA06E` calls `0x1FBFD0` | **CONFIRMED** for slot 5 and the call (`bl 0x1FBFD0` at `0x6CA164`, `a6700_refs vtable 0xD06598`); the type-1 to manager mapping through the `tbb` table at `0x1FC42C` is from the notes [O from notes] |
| d | `{0x2001,0xF01E}` is `VDF::PinMemMgrCmdOsdNotifyTimeInfo` (vtable `0xD062E0`, serializer `0x6C7ABC`, execute `0x6C7ADE`) and feeds accumulator `0x1FC1E4`, which sends route 8 | **CONFIRMED** for the vtable and slots; route 8 is `movs r1,#8` at `0x1FC3E8` followed by `bl 0x6C8338` at `0x1FC3EA` [O] |
| e | Route 8 is the only static caller index "8" | **WRONG** (E9727-verify claim 4): index 8 is an immediate at 7 call sites of `0x6C8338` (`0x6CA3C4`, `0x1FC3EA`, `0x6CA040`, `0x6C9CAA`, `0x6C9D66`, `0x6C9E60`, `0x6CA21C`) [O from verify note] |
| f | No PinSend builder in the known set sends type 1 | **CONFIRMED** for the set found by the `mov.w #0x1000` + `mov.w #0x102` pair heuristic [O from notes]: observed types 0 (x5), 2, 3 (x2), 8. Not a proof that no type-1 sender exists (builders taking cat/sub/type as arguments are not covered) [U] |
| g | In the 2500-epoch window of `e9732-g4` no PinSend reaches PinMemMgr | **CONFIRMED** [O-neg] with a live control (section 3) |
| h | The VEF SetPath item selects `PathProcessNoMem` by its own index field | **CONFIRMED** for the dispatch code in the notes' reading: PathManager slot 8 `0x6E9764` calls MsgAccessor slot 2 (`item+0x28`) and indexes the table at `0x10C581C` (1 = `PathProcessNoMem`, 5 = `PathProcessMap`) [O from notes; `0x6E9764` entry and the leading vcall re-read here]. That the index word is a "process kind" is [I] |
| i | The eye/panel GPIO reader feeds the SetPath index | **NOT SUPPORTED**: e9736 found the reader inside `VDFDisp::LogoDisplayState` (`0x19FC8C`), found no read of fields `+0x11..+0x15` there and no path to a `{0x2002,...}` send. Stays [I]/[U] |

## 2. Mechanism [O unless marked]

- Pin path: `PinSend {0x1000,0x102}` -> `PinSend::execute 0x6CB24C` -> selector `0x1FC424(type)` -> manager slot 5. For type 1 the manager is `VdfOsdPinManager` slot 5 `0x6CA06E` -> `0x1FBFD0`, which reserves a pending slot (`0x6CA45E`; slots at `mgr+0x50`, stride `0x28`, x4; expected mask at `+0x6C`; ring index byte `mgr+0x171`) and sends `{0x2001,0xF01A}` and `{0x2001,0xF01C}` to `0x90590818` [O from notes; log string "VDF OsdPin" at `0x1FC170`].
- Reply path: `{0x2001,0xF01E}` execute `0x6C7ADE` -> `0x1FC1E4` stores one value per type bit (1, 2, 4, 8, 0x10); when the collected mask equals `+0x6C` it fills the `0x102` element and sends route 8 (`0x1FC3EA`) [O for the send, rest from notes]. `OsdNotifyOutputInfo` (`{0x2001,0xF01D}`, execute `0x6C7A78`, fill `0x6CA2C8`) is a second route-8 path with no static caller (vtable dispatch) [O from verify note].
- VEF leg: the SetPath item is dispatched through `PathManager` slot 8 `0x6E9764` to `processTable[*(u16*)(item+0x28)]`; at rung `f085-e81501` the item `0x01254808` has header `{0x2002,0x0001,len 0x14,1}` at `+0x20` and index `1` at `+0x28`, so it is handled by `PathProcessNoMem` [O rung read, from the notes]. Index 5 (`PathProcessMap`) is the only other path that E9734 ties to a PinSend builder (`0x6D7346`, type 0, vtable send, no queue id) [O from notes].
- Rung state: all four `VdfOsdPinManager` pending slots (from `0x010B21B0`) hold id `0xFFFFFFFF`, mask 0, and the ring index byte `+0x171` is 0 at `f085-e81501` (and at `e9718-e30000`) [O rung read, from the notes]. [I] the init `0x6C9C02` set the index to 0 and no reservation ever followed.

## 3. Run facts [O]

Command (WSL, from the repo root):

```
A6700_EMMC=~/a6700-inputs/emmc-full.img A6700_PAIR_ROOT=~/a6700-store/cosim python -m tools.research.a6700_gate_run --rung f085-e81501 --preset f085-head --cp-opt cp-vph-pnl-frame=on --gates-cp artifacts/a6700-boot/gates/e9732_cp_gates.txt --epoch 84000 --budget 85 --prefix e9732 --name g4
```

Receipt `~/a6700-runs/e9732-g4.gate.json` (WSL): verdict `reached`, epochs 81501..84000 (13.99 s wall), harness failures 0, requested machine option `cp-vph-pnl-frame=on` present on the CP, log-only gates (no gdbstub). Hits: `E9732_PINSEND` (`0x6CB24C`) 0, `E9732_MGRSEL` (`0x1FC424`) 0, `E9732_OSDPIN` (`0x1FBFD0`) 0, `E9732_F01E` (`0x6C7ADE`) 0, `E9732_FWD` (`0x1FC1E4`) 0, `E9732_F01D` (`0x6C7A78`) 0; control `ctl_cp_sys_ev_notify` 299 (first 81502, last 83988). The AP gate log is missing from the receipt (`missing_logs.ap`); no AP gates were requested.

## 4. Inference, assumptions, unknowns

- [I] The whole VDF pin dataflow is idle in this window, not only the OSD pin: the selector `0x1FC424` has 5 callers and none ran. F31-H8 sits downstream of "no PinSend enters PinMemMgr", and the "OSD pin forward never started" reading follows from the empty slots.
- [I] The VEF SetPath item carries index 1 (NoMem) where a mapped path would carry 5; E9668 already showed that the item stays in flag 3 and the readiness scan skips it. The two facts are consistent, not shown to be causal.
- [A] The 2500-epoch window is representative of the idle state; anything that happens before epoch 81501 or after 84000 is not seen. A builder armed at boot (epoch < 35000) is invisible to it.
- [U] Who sends SetPath with index 5; who produces type-1 PinSend; what `0x90590818` is (CP task or AP link); the three no-RTTI builders `0x20A988`, `0x20AD7C`, `0x20B3CC` (queue `0x905A0048`) and their trigger; the eye/panel GPIO hypothesis (stays [I]: no static link from the GPIO reader to the path index).

## 5. Next boundary

Find who writes index 5 into the SetPath item (the producer of `{0x2002, sub 1}` records; E9734 found no scalar store to `item+0x28` in CP code, so a block copy from the message or a gated cold boot read of the item is needed) and which producer starts per-frame PinSend traffic (candidates: the three no-RTTI builders). A scan for builders that take cat/sub/type as arguments would close the type-1 gap in claim f.

## 6. Provenance

Map claims C9339 to C9343 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8 context; ledger entries for the names in claims b to d, tagged `E9737`.
