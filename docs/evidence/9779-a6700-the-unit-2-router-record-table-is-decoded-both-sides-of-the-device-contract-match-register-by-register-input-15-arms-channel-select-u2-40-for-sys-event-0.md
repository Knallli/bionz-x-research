# E9779 — the unit-2 router record table is decoded; both sides of the device contract match register by register (input 15 arms channel-select u2[0x40] for sys-event 0)

- Date: 2026-12-11
- Round: E9779 (F29-H5 static pass; no new run — offline static decode only)
- Frontier: `docs/a6700-cp/frontier/F29.toml` row F29-H5 (discriminator step "match the R-numbering against the emulator unit-2 input map")
- Labels: [O] observed/static decode, [O-neg] observed negative, [I] inference, [U] unknown

## 1. Question

F29-H5 (restated, E9644): unit-2 router input 15 is the VPH_PNL frame sync feeding sys-event 0.
The E9663 discriminator asked for the reader of the PBL AIC port-name table at `0xFA53CC`
(port index map) and a match of the R-numbering against the emulator DevPanel unit-2 input map
(input 15 <-> VPH_R?, input 16 <-> VPH_LINE) in the emulators checkout.

## 2. Firmware side: the router record table is a decoded static initializer [O]

- `a6700_binsearch consts 0x16E7074 --cp --only-hits` → exactly one construction site,
  `0x6A8074`, inside `FUN_006A7FE0` (caller_count 0, registered init). Typed decode (Ghidra v7,
  variant_ambiguous noted): the function fills the **unit-2 router record table** — six records
  of 0x14 bytes at `0x16E7038/0x16E704C/0x16E7060/0x16E7074/0x16E7088/0x16E709C`, each
  preceded by a 5-word header `{record_ptr, A, B, C, 1}` at `0x16E6FD0..0x16E7034`, and a
  table head `{5, 0x13, 0x54, 1}` at `0x16E6FC0`.
- Record `0x16E7074` (input 15, E9626): header `(A=0x16, B=0x4F, C=1)`; handler field
  `&LAB_006A7894`. The stub (`a6700_disasm disasm`) is `movs r0, #0; b.w 0x1E396C` —
  **`VDF_SysEventNotifyIsr(0)` = sys-event 0**. The E9626 beam ("sys-event 0 is unit-2 router
  input 15") is therefore confirmed firmware-side at the handler level. Neighbour stubs:
  `0x6A789A` → sys-event 1, `0x6A78A0` → sys-event 9. `LAB_0062ACA8` =
  `ldr r2,[r0,#8]; mov r0,r1; bx r2` (vcall trampoline sentinel).
- Walker `FUN_006A78A6` (caller `FUN_001E3258`, VDF region): six iterations of stride 5 words,
  calling `FUN_00795736(A, B, …)` per header; the input-15 record gets `(0x16, 0x4F, 1)`.
- `FUN_00795736` (typed decode): guard `A < 0x18 && (A>>3) == (B>>5)` (table group == unit),
  then `FUN_00795698((A>>3)*0x120 + 0x17059EC + (A&7)*0x24, B % 0x20)`. For input 15:
  A=0x16 → group 2, port 6; B=0x4F → **B%32 = 15, exactly input 15**, and B>>5 = 2, the group.
- `FUN_00795698` (typed decode) is an **interrupt-controller programmer**, not an input reader:
  from the device block reached through `DAT_00D4E3EC[port_id]` it calls
  `FUN_00270E00(port, channel, B%0x20)` (channel select) and `FUN_00270E94(port, sel, …)`
  (input enable), then clears the mask word at `+0xc` and sets the enable word at `+0x10`
  with bit `1 << (channel & 0xff)`.
- `FUN_00270E00` / `FUN_00270E94` (typed decode): switch tables writing exactly
  `DAT_00D4E3EC[port] + 0x40 + 4*ch` (8 cases) and `+ 0x60 + 4*sel` (32 cases).

## 3. Emulator side: same registers, read-only check [O]

`emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, `cp_vphs_set_status` (~line 2209): the pulse
path tests `u2[0x10>>2] & BIT(ch)` (channel enable), `u2[(0x40>>2)+ch] == in` (channel select)
and `u2[(0x60>>2)+in] != 0` (input enable), then sets the status word `u2[0x04>>2]` and
refreshes lines toward INTID 0x29. The firmware writes precisely these registers:
`u2[0x40+ch] := 15` for the sys-event-0 record, the enable/mask words at `+0x10/+0xc`.
**The unit-2 device contract is verified register by register on both sides**, without any
value being forced in the model (the emulator input numbering and the firmware record agree by
construction, not by patching).

## 4. Port-name table (pin naming): still [U], not gating [O-neg][U]

- `a6700_disasm strings-at` at `0xFA53CC`: contiguous names `PBL_AIC_PORT_G13_VPH_R1/R3/R4/R5…`
  (and `PBL_AIC_PORT_G11_JPG3_R0` at `0xFA5200`); pointer table around `0x10E53E0/0x10E5478`
  (`a6700_refs who`: one pointer word each, no code references).
- `a6700_binsearch consts 0x10E5000 --cp` → four literal-pool word hits at file offsets
  `0xCDE317/0xCDE513/0xCDE797/0xCDE993`; Ghidra reports **no analysed function** at the
  containing addresses (`0xDE5CB0`, `0xDE6317` — data region; the linear indexer mis-files the
  strings under `0xFA3ADE`). Word equality there is a known false-positive pattern
  (cf. `0xC0DE54`, `0x3B810A`). The reader of the name table stays **[U]**.
- Scope note: the remaining question is package-pin naming (which silicon wire drives
  FRC2/unit-2 input 15) — recorded in C9293 as the physical source of the VPH_PNL pulse.
  It does not gate the simulation: the firmware↔emulator contract runs through the decoded
  device registers, not the names.

## 5. Conclusion

- [O] The unit-2 router record table, its walker, its arming path and its device-register
  writes are decoded (functions: init `0x6A7FE0`, walker `0x6A78A6`, per-record arming
  `0x795736`/`0x795698`, register writers `0x270E00`/`0x270E94`).
- [O] Input 15 → sys-event 0 holds at handler level; input numbering agrees with the emulator
  model on both sides of the device contract.
- [U] Physical PBL AIC port behind unit-2 input 15 (name-table reader not found; data region
  unanalysed). Not gating for co-simulation progress.
- Tools used: `a6700_binsearch consts`, `a6700_refs who`, `a6700_disasm strings-at/disasm`,
  Ghidra MCP (read-only, program cpapp-b.bin, variant v7). No new run, no machine-code change.