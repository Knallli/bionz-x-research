# E9810 - ILCE-6700 AP+CP co-sim (static, row F31-H29 REFUTED): no shipped producer sends any CA id 0..4 into CP queue 0x901502C7 - the CAIF-Com family sends fixed ids >= 0x20, the queue-key constant is absent from av-cam.bin, all AP kmods and 254 AP userland files, so the armed byte0=1 routing of E9809 is real but unfed and the vcom peer frame (E9808) is the only daemon-wake producer

Date: 2026-12-12. Round E9810. Owner standing authorization 2026-12-12 (NEXT_SESSION owner
rules): simulator-side actions pre-authorized; real camera excluded. Static single pass (no run:
the row's discriminator is static; the E9809 run receipts already bound the execution side).
No camera, no USB, no SD, no host `/dev/mem`. Ghidra MCP read-only (port 8091).

## 1. Inputs and identities

- `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra VA = file offset + `0x108000`).
- `artifacts/a6700-boot/av-cam.bin` (AP-side imaging firmware, Thumb).
- `artifacts/a6700-boot/analysis/usr_full/` (extracted AP rootfs: `lib/`, `bin/`, `kmod/`, ...).
- Prior: E9809 (claim C9419, run `gate-e9809-dispatch-c1`), E9808 (C9418), E9777 (C9387),
  E9778 (C9388), E9776 (C9386).
- Tools: `knowledge_map query`, `a6700_refs who`, Ghidra cp `force_decompile`,
  `a6700_disasm --cp --space ghidra`, ad-hoc capstone scans
  (`notes/e9810/scripts/e9810_caid_sites.py`, `e9810_ap_const_scan.py`, DEV_FRICTION entry
  2026-12-12 - no project tool covers a multi-image constant-construction scan over the AP
  rootfs; `a6700_binsearch consts` is cpapp-scoped).

## 2. Observations [O]

1. **`CA_Command_Dispatch` 0x465978 is the CAIF-Com SndEvent router**: strings
   `FW::CaifCom::SndEvent::...`, entry trace `FUN_00B27856(4, 0x22, param_1, 0x901509A2)`;
   param_1 = event id 0..0x12, one case per event; unknown ids abort via `FUN_00B287B4`.
   Only case 0xF -> 0x72FAA0 and 0x10 -> 0x72FB56 reach queue 0x901502C7.
2. **The wrappers send FIXED ids**: 0x72FAA0 = `movs r0, #0x20; bl 0x72FAB8` (byte0 = 0x20);
   0x72FB56 = `movs r0, #0x21; bl 0x72FAB8` (byte0 = 0x21). Both tail into Send_A 0x72FAB8
   (E9777's "Send_B" label for 0x72FB56 is imprecise - corrected here). Relay 0x72FC7A switches
   its param: 0 -> Send_B(0x27), 1 -> Send_B(0x28), else Send_B(0x29); its callers (0x7328D6,
   CA-frame family) pass 0..2.
3. **`CA_Power_Request_Send` 0x730C30**: the success path builds a 16-byte struct and reports via
   vcom command 0x10 (`FUN_0072FCC8(0x10, &local_8)`) - it does NOT queue-send; only the failure
   path queue-sends status byte 0x23/0x24 to 0x901502C7 (matching dispatcher cases 0x23/0x24 ->
   gates 0x1A17856/57).
4. **Every static sender into 0x901502C7 uses byte0 >= 0x20** (0x20, 0x21, 0x23, 0x24, 0x27,
   0x28, 0x29). No shipped code sends byte0 0..4.
5. **Constant scans for 0x901502C7 - all negative:** av-cam.bin (capstone Thumb movw/movt pairs,
   0 hits; `CaifCom` string absent); all AP kmods (aarch64 adrp+add construction, 0 hits);
   all AP userland `lib/` + `bin/` (254 files, Thumb movw/movt, 0 hits); `CaifCom` absent from AP
   userland (the CAIF-Com family is CP-only).

## 3. Verdict [I]

**F31-H29 refuted (statically).** The hypothesis "an AP-side op issues CA command id 1 into
0x901502C7" has no producer in any shipped image. The armed routing found by E9809 (byte0=1 ->
wake slot 0x731F68 under rung index state 4/2) is real but unfed: dispatcher cases 0..4 are
routing that nothing in this firmware generation sends. Convergence: E9809 run (zero wake-slot
hits, 240 dispatcher hits = the >= 0x20 CAIF-Com family), E9776 (zero sends on 0x901502C7 in the
whole run), and the four negative scans. The real-hardware daemon wake source stays the sub-micro
vcom peer frame (E9808), which drives the SAME `Display_Info_Msg_Send` through vtable 0xD324B0
slot 1 (0x730BBA), not through the command queue. **The alternative to the F31-H28 model decision
("the AP command path already delivers") is closed**: remaining paths are the F31-H28 owner model
decision (vcom peer contract in the emulators checkout, default-off) or the opt-in `standin-*`
fallback (playbook §2c item 4).

## 4. Assumptions, failures, limits

- The AP kmod scan covers the adrp+add construction only, not register-splitted or
  table-carried constants; the av-cam/userland scans cover movw/movt pairs only.
- `[U]` an indirect writer of 0x1A17846/47 outside the E9809 movw/movt census remains open (the
  B7 receiver stays the candidate for the rung's runtime gate values).
- This is a static negative over construction patterns, not a proof of absence; the empirical
  co-sim negatives (E9776 whole-run, E9809 window) bound the risk independently.

## 5. Repeatability

```
python -m tools.research.a6700_refs --image artifacts/a6700-boot/cp-fw/cpapp-b.bin who 0x465978
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x72FAA0 --count 8 artifacts/a6700-boot/cp-fw/cpapp-b.bin
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x72FC7A --count 14 artifacts/a6700-boot/cp-fw/cpapp-b.bin
python notes/e9810/scripts/e9810_ap_const_scan.py   # kmods adrp+add; lib/bin variant inline in notes
```

Claim C9420. Frontier: F31-H29 refuted (evidence_against E9810); F31-H28 owner_note updated.