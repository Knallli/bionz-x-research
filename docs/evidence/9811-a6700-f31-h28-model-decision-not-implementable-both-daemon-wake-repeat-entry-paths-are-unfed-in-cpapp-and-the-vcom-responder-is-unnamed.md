# E9811 - ILCE-6700 AP+CP co-sim (static, single pass): the F31-H28 model decision could NOT be implemented - the vcom region lookup is an OSAL sync service on QID 0x13A whose boot-time responder returned base 0x051CC720 (CP-local DRAM) but whose entry is unserviceable at epoch 36004, and BOTH repeat entry paths into Display_Info_Msg_Send are unfed in cpapp (the slot-1 object has no constructor, dispatcher cases 0..4 have no producer, no vcom task exists), so E9485's carried per-frame-receiver inference has no static anchor; row F31-H30 opened to name the responder and the receiver

Date: 2026-12-12. Round E9811. Owner standing authorization 2026-12-12 (NEXT_SESSION owner
rules): simulator-side actions and model decisions pre-authorized; real camera excluded.
Static single pass (no run this round; the two [U] identities need a boot-window receipt and
are scoped into row F31-H30). No camera, no USB, no SD, no host `/dev/mem`. Ghidra MCP
read-only (port 8091). Machine code untouched.

## 1. Inputs and identities

- `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra VA = file offset + `0x108000`; file size
  0x11102B8 - the 0x16EFxxxx pointer words are BSS, past EOF, hence absent from image scans).
- Rung `e9772c-e36004` (store `\\wsl.localhost\Debian\home\simon\a6700-xfs\store`, tool
  `a6700_ram`).
- Emulators checkout `C:/Users/rahns/Dev/AlphaPrism/emulators` (`hw/arm/sony-a6700-cp.c`,
  read-only this round).
- AP rootfs `artifacts/a6700-boot/analysis/usr_full/` (380 files scanned).
- Prior: E9808/C9418 (wake repeat source = vcom peer [I]), E9810/C9420 (cases 0..4 unfed),
  E9809/C9419 (armed routing), E9485/C8615 (vcom chain, per-frame [I]), E9802 (receive thread).
- Tools: `knowledge_map query`, `a6700_refs` (who/vtable/reads/writes), `a6700_disasm`,
  `a6700_binsearch consts --cp`, `a6700_ram`, Ghidra cp `force_decompile`, capstone scans.
  Ad-hoc helpers: `notes/e9811/scripts/e9811_sync_reg_scan.py`,
  `notes/e9811/scripts/e9811_qid_owner_scan.py` (DEV_FRICTION entry 2026-12-12).

## 2. Observations [O]

1. **Region lookup `FUN_00730CD2` decoded**: handle `0x8F013A` = movw #0x13A + movt #0x8F
   (QID **0x13A**, vcom sync service) at 0x730CF6/0x730D00; msg = `{op 0xB, ch 0x15, id, 0, 0}`
   (0x10 B alloc); sync via `FUN_00BCFBC4` (stores queue handle at msg−0xC) +
   `FUN_00BCFBBC` = `osal_snd_sync_msg 0x558CEC`; response: base = msg+8, size = msg+0xC.
2. **`osal_snd_sync_msg` = direct local call**: QID resolve `FUN_00BCF53A` (radix tree
   `0x11DF8D0`; unregistered QIDs created on demand with handler NULL → error −1020), then
   `[state+8](msg, state, entry)` — no queue traffic, same core.
3. **`set_vcom_ptr 0x2343E8` full decode**: lookup(0x80000001) → map-validate against
   `0xCD09E0` (stride 32 B, entry word[0] = 0x80000000 pattern; the compare uses the SIZE
   against word[0], so validation fails and the code-4 warning `s_set_vcom_ptr` is NON-FATAL —
   the base is still used): `[0x016EF8D0] = base + delta − 0x180`, delta = 0 on map miss.
   Same for `0x80000002` → `[0x016EF8C0]`; zero fallbacks `0x019EA380`/`0x019EA500`;
   `FUN_00612934(ptr, 0x180)` clears both frame areas; gates 46=0/47=1; boot post; then
   `FUN_005586A4(0x902804C0, 0x16EFD48, 0x732736, 0)` registers the vcom COMMAND-RESPONSE
   handler (queue QID 0x4C0). `0x732736` decodes: op-0x163 report path, event ids
   0x20000500/0x30100, gates 0x1A1783D/3E — not a frame receiver.
4. **Rung facts**: `[0x016EF8D0] = 0x051CC5A0` → the boot lookup SUCCEEDED once: base =
   0x051CC720, inside `cp.dram` ([0, 0x10000000), `sony-a6700-cp.c:679`) — the "shared
   region" is CP-local DRAM. Frame content zeros. At epoch 36004 the QID-0x13A radix chain:
   `[0x11DF8D0] = 0x01CF7AC0` → level1[4] = 0x01CF7B00 → level2[2] = entry 0x01CF8D80
   (exists; +0xC = 0x01CF8D00, +0x18 = 0x01D1EB80, **+0x14 = 0** → a sync call NOW returns
   −1020; the state at 0x01D1EB80 reads all zeros). Live at boot, unserviceable at 36004.
5. **No vcom receiver in cpapp**: task table `0xE9049C` (stride 0x50; 24 entries: 0x5814F5,
   0x58209D, 0x145899, 0x583775, 0xBEB8EB, 0xBEB8DD, 0x58A36D, 0x58FD95 (daemon), 0xBFD51D,
   0x590499, 0xBFD84D, 0xBFE489 ×3, 0xC036E7, 0xC0985F, 0x5F609C ×2, 0x6283A0 ×2, 0x6283B4
   ×2, 0x152DCC, 0x5FA384) contains NO 0x73xxxx entry. `CA_Task_Loop 0x732136` (display
   vtable `0x10C77DC` slot 66) is one-shot (frame diff + gate reset). Slot-1 object (vtable
   `0xD324B0` = {0x73061E, 0x730BBA, 0x73069A}): binsearch "none builds 0xD324B0", no image
   data word, handle 0x8F013A constructed exactly once (0x506478 — an alloc+report path, not
   a registration). Sibling slots are live elsewhere (0x73061E ×18 pointer words, 0x73069A
   ×28) but this vtable has no constructor.
6. **AP negative for region id 0x80000001**: 0 hits over 380 AP files (Thumb movw/movt lib/
   bin/sbin; aarch64 movz/movk kmods). Emulator: `cp-peer` = AP-side DMAC pull (CpDmac bank
   1), zero references to QID 0x13A / vcom / 0x80000001.

## 3. Verdict [I]

The F31-H28 model decision cannot be responsibly implemented: the per-frame receiver that
would invoke slot 1 (0x730BBA) is not named anywhere in cpapp, and E9810 closed dispatcher
cases 0..4 (no producer) — **both repeat entry paths into `Display_Info_Msg_Send` are unfed
in this firmware generation**. E9485's carried [I] "per-received-frame vtable slots" therefore
has no static anchor and is marked as unconfirmed here (corrected in place by this record,
not by rewriting E9485). The QID-0x13A responder existed at boot (base 0x051CC720 returned)
but is unserviceable at epoch 36004 (+0x14 = 0). The wired vcom channel is the
command/response path (FUN_0072FCC8 sends; responses → queue QID 0x4C0 → 0x732736).

## 4. Assumptions, failures, limits

- The radix-chain walk from the rung is index-arithmetic [O] but the entry/state reading may
  still mis-offset the struct layout (the +0x14 = 0 finding is the raw word, the semantic
  mapping comes from the decompiler).
- "No constructor" covers movw/movt construction, image data words, and the 0x8F013A handle
  sites; an adr/add-from-pc or table-copied vtable pointer is not excluded.
- The AP region-id scan covers constant construction only (both architectures).
- No run this round; the two [U] identities (boot-time responder, receiver) are scoped into
  row F31-H30 with a boot-window gated run + trace query as the discriminator.

## 5. Repeatability

```
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x730CD2 --count 40 artifacts/a6700-boot/cp-fw/cpapp-b.bin
# Ghidra cp (8091): force_decompile 0x730CD2 / 0x558CEC / 0x2343E8 / 0x732736 / 0x732136 / 0x5586A4
python -m tools.research.a6700_ram --rung e9772c-e36004 --store "\\\\wsl.localhost\\Debian\\home\\simon\\a6700-xfs\\store" --cp 0x016EF8D0 --len 16 --words
python -m tools.research.a6700_binsearch consts 0xD324B0 --cp
python -m tools.research.a6700_refs --image artifacts/a6700-boot/cp-fw/cpapp-b.bin vtable 0xD324B0
python notes/e9811/scripts/e9811_qid_owner_scan.py
```

Claim C9421. Frontier: F31-H28 owner_note deepened (model decision not implementable yet);
row F31-H30 opened (static: name the QID-0x13A responder and the slot-1 receiver).