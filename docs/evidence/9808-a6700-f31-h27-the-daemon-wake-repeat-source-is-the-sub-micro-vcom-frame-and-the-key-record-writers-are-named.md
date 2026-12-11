# E9808 - ILCE-6700 AP+CP co-sim (static, single pass): row F31-H27 answered - the repeat source of the 0x902804B6 daemon wake is the sub-micro vcom frame (shared region 0x80000001, channel 0x15), the 0x016B2150 record writers are the already-named software families driven by the same chain, and the emulator models neither the vcom protocol nor the region

Date: 2026-12-12. Round E9808. No run this round (static row, playbook budget: ONE static pass,
ONE record). No camera, no USB, no SD, no host `/dev/mem`. Ghidra MCP read-only (port 8091,
`/cpapp-b.bin`). Machine code untouched.

## 1. Inputs and identities

- Image: `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (pinned lineage binary `lensdet-1521a1ee`
  firmware; Ghidra VA = file offset + `0x108000`).
- Tools: `tools.research.knowledge_map query` (map first: `0x902804B6`, `0x16B2150`),
  `tools.research.a6700_refs` (`who`, `vtable`), `tools.research.a6700_disasm`
  (`disasm --cp --space ghidra`, typed decode per F-214), `tools.research.a6700_binsearch consts
  --cp`, Ghidra cp MCP (`force_decompile`, `read_memory`, `search_strings`), rg over the
  emulators checkout. Helper: `notes/e9808/scripts/e9808_vcom_responder_scan.py`.
- Prior evidence cited (map-cited, not re-read in full): E9485/C8615 (vcom chain), E9790/C9400
  (daemon state machine), E9791/C9401 (boundary), E9792/C9402 (record install), E9801/E9804
  (B6/B7 pair, dormant chain), E9807/C9417 (key-state producer chain).

## 2. Observations [O]

1. `Display_Info_Msg_Send` 0x73218C decoded (Ghidra): gate `DAT_01A17847 == 1` -> alloc 0x100 on
   queue `0x902804B6` -> `memcpy` 0x100 B from `[0x016EF8D0]` (FUN_00612240) -> `osal_snd_msg`
   0x558AC4 to B6 -> gate cleared on success; failure reports via vcom command FUN_0072FCC8(0x10).
   Byte-for-byte the E9804 decode.
2. Exactly three callers (`a6700_refs who 0x73218C`): 0x23456A in `set_vcom_ptr` 0x2343E8,
   0x730BBE in 0x730BBA, 0x731F6C in 0x731F68.
   - The boot path is single-caller chained: `Liro_Start` 0x4AAF3C -> 0xAEEC16 -> 0x2342BC ->
     0x2343E8 (each `who` shows exactly one caller). `set_vcom_ptr` performs the region lookup
     `FUN_00730CD2(0x80000001, &size, &base)` and validates the returned base against a
     4-entry region-map table at `0xCD09E0` (Ghidra `read_memory` 128 B: region-id pattern
     `0x800000xx` words plus size fields present); a mismatch logs the string `set_vcom_ptr`
     (found at 0x234758) with code 4.
   - 0x730BBA is vtable `0xD324B0` slot 1 (no RTTI); 0x731F68 is display vtable `0x10C77DC`
     slot 56 (`a6700_refs vtable`/`who`, pointer words).
3. Slot bodies decoded: 0x730BBA = `Display_Info_Msg_Send` + FUN_0073225C; FUN_0073225C is the
   vcom frame diff/forward (compares frame fields +0x17E u16, +0x100, +0x102, +0x104 of
   `[0x016EF8D0]`, sends vcom commands 0x14F/0x150 via FUN_0072FCC8, uses the second region
   `[0x016EF8C0]`, id 0x80000002). 0x731F68 = `Display_Info_Msg_Send` + `DAT_016EFDD = 3` +
   gate `DAT_01A17841` clear.
4. Responder scan (bounded single pass, `notes/e9808/scripts/e9808_vcom_responder_scan.py`):
   the sync-service register FUN_00558884 has 81 bl sites in 64 functions; queue object
   `0x8F013A` has 218 movw/movt construction sites (general-purpose local queue). Intersection:
   3 functions (0x131960, 0x55BEF4, 0x55D218); typed decode of their registration calls shows
   they register handlers on OTHER queues (`0x80A20249`, `0x8F0313`, `0x19CA4B4`) and reference
   `0x8F013A` elsewhere only. No receive-handler registration on queue object `0x8F013A` exists
   in cpapp-b.bin via this function.
5. Emulator side (rg over `hw/arm/sony-a6700*.c` and `include/hw/arm/*.h` in the emulators
   checkout): zero hits for vcom, shared region, `0x80000001`, `0x8F013A`. The machine models
   neither the vcom protocol nor the shared region.

## 3. Inference [I]

(a) **The repeat source of the B6 daemon wake is the vcom frame arrival from the sub-micro
peer.** The daemon (0x58FD94) wakes only on a message posted by `Display_Info_Msg_Send`; the two
non-boot callers are vtable slots invoked per received vcom frame (E9485 [I], wrapper shapes now
independently confirmed), and the frame content is whatever the peer wrote into the shared
region `0x80000001` (256 B at region end - 0x180, pointer `[0x016EF8D0]`). In co-sim no peer
exists and the machine models no region (observation 5), so the single boot post is the only
wake - consistent with the E9804/E9805 receipts (daemon hits=1, monitor hits=0).
(b) **The 0x016B2150 record writers are the software families already named** (boot template
install E9792/C9402; `Front_Event_Slot_Set` 0xBFC9EE and the media/pin setter families
E9781/E9784/E9788) and they run inside the same daemon/monitor dispatch chain: no wake, no
dispatch, no record refresh. The residual [U] - the input-record (+0x16B2570) state writer,
hardware ISR path - stays scoped by E9792 (0 setter hits over 34800 epochs) and is not widened
by this round.
(c) Both halves converge on ONE model gap, now concretely named: the **sub-micro vcom peer** -
shared regions `0x80000001`/`0x80000002`, channel `0x15`, 256-B framed state, region map
`0xCD09E0`, send gate `0x1A17847`. This is the model decision (row F31-H28); the opt-in
`standin-*` delivery (playbook 2c item 4) remains the fallback.

## 4. Assumptions, failures, limits

- The per-frame invocation of vtable slots 1/56 by a receive path is carried as E9485's [I];
  this round confirmed the wrapper shapes and the caller sets but did not re-derive the receiver
  of those slots (timebox). The conclusion does not depend on it: even with a receive path, the
  frame CONTENT has no co-sim writer.
- Observation 4 is a negative over ONE register function; a different registration mechanism for
  queue `0x8F013A` could exist. It does not change the verdict: the region CONTENT writer is
  external to cpapp-b.bin either way (E9485 [O]/[I]).
- `a6700_binsearch consts` without `--file/--cp` scans the whole tree and exceeded the 120 s
  foreground limit (moved to background); with `--cp` it answers in seconds. DEV_FRICTION entry
  added.
- No run, no poke, no forced value; nothing in this record is a probe result.

## 5. Repeatability

```
python -m tools.research.knowledge_map query "0x902804B6"
python -m tools.research.a6700_refs --image artifacts/a6700-boot/cp-fw/cpapp-b.bin who 0x73218C
python -m tools.research.a6700_refs --image artifacts/a6700-boot/cp-fw/cpapp-b.bin vtable 0xD324B0
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x55BF70 --count 14 artifacts/a6700-boot/cp-fw/cpapp-b.bin
python notes/e9808/scripts/e9808_vcom_responder_scan.py
# Ghidra cp (8091): force_decompile 0x73218C / 0x730BBA / 0x731F68 / 0x73225C / 0x2343E8 /
#   0x730CD2 / 0x558CEC; read_memory 0xCD09E0 len 128; search_strings "vcom"
rg -n -i "vcom|shared.?region|0x80000001|8f013a" <emulators>/qemu-a6700/hw/arm/sony-a6700*.c
```

Claim C9418. Frontier: F31-H27 decided (supported); row F31-H28 opened (model decision: the
sub-micro vcom peer contract).