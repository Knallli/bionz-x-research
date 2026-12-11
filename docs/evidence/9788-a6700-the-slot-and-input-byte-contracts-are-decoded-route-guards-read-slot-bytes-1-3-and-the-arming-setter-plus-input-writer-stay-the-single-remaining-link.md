# E9788 — the slot and input byte contracts are decoded; the arming setter plus input writer stay the single remaining link

- Date: 2026-12-11
- Round: E9788 (F31-H23: guard/setter family of the E9787 dispatcher)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference
- Inputs: `cpapp-b.bin` (Ghidra MCP read-only v7; functions 0xBFC9EE, 0xBFCAC8,
  0xBFCAA4, 0xBFCBC2, 0xBFCC1A, 0xBFCA2E, 0xBFCB9E, 0xBFCB1C, 0x590784;
  `a6700_binsearch consts`, `a6700_disasm`; static, no run).

## 1. Findings

### 1.1 [O] Slot entry contract (array 0x16B2150, stride 0x10, 0x42 entries)

| byte | role | accessors |
|------|------|-----------|
| +0 | pending flag | set by `Front_Event_Slot_Set 0xBFC9EE` (guard: +2 == 0); 20 callers (RM-hold family 0x58BC78/0x58BCB0/0x58BD68 plus the 0xBF board family) |
| +1 | **route-A dispatch guard** | `FUN_00BFCA2E(i)` (E9787 route A) |
| +2 | slot-free guard | read by 0xBFC9EE |
| +3 | **route-B dispatch guard** | `FUN_00BFCC1A(i)` (E9787 route B); media handler = pair index 6 -> guard byte 0x16B21B3 |
| +0x0C | retry counter | saturating increment `FUN_00BFCB9E(i, cap)`; clear `FUN_00BFCBC2(i)` |
| +0x0D | event state | `FUN_00BFCC66` (E9784) |

### 1.2 [O] Input record contract (array 0x16B2570, stride 8, 0x3a entries)

- `+0` state — reader `FUN_00BFCAC8(i)`.
- `+1` clear gate — `FUN_00BFCAA4(i)` clears +0 only when +1 == 0.
- `+2` enable — reader `FUN_00BFCB1C(i)` (E9787 input-scan guard).
- Construction sites of 0x16B2570: only the 0xBFC family; the 0x1458A8..0x148474
  binsearch hits are misalignment false positives (raw disasm at 0x1458A8 builds
  0x16BF000, not the input array).

### 1.3 [O] Incidental: FUN_00590784 is the HW-resource mode switch

Strings `ResHW__NmlBwlimitSel get/set/restore_err`; mode range 0..5; record groups
from table `0xE827C8` (record stride 0xC, register specs stepped from 0x1A12250-2);
current mode word = blob `0x11C6BE8` = blob+0x18. The blob's 7 records
{type, flag, 0xBB, 0x200003E, value} are therefore **mode records**, not a slot
mapping. Sole caller `FUN_004D8004`.

## 2. Conclusion

- [O] The E9787 dispatcher contract is now byte-complete on both arrays; the media
  handler 0xBFABAA fires when slot 6 byte +3 is set and pending routing reaches
  route B.
- [U] **single remaining link** for F31-H23: who arms route enables (slot bytes
  +1/+3 - no direct constant writer exists, setters compute through entry pointers)
  and who writes the input state (input record +0 and the 0x1A11Exx words). Until
  that writer is named, a co-sim model contract must not fabricate the event;
  the user authorization (2026-12-11) allows implementing the contract directly,
  default-on, once the driving source is decided.
- Ledger names added: `Input_State_Reader 0xBFCAC8`, `Input_Clear_Gate 0xBFCAA4`,
  `Slot_Retry_Clear 0xBFCBC2`, `Slot_Retry_Increment 0xBFCB9E`, `Route_A_Guard
  0xBFCA2E`, `Route_B_Guard 0xBFCC1A`, `Input_Enable_Reader 0xBFCB1C`,
  `Hw_Resource_Mode_Set 0x590784`.
## Addendum (E9792, 2026-12-11)

The input-state-writer half of the section-2 [U] is **resolved for boot** by
E9792: finding run e9792-c1 (watch on 0x16B2570+0x1D0) shows the array is
template-initialized by the board daemon, not hardware-written -
`Board_Daemon_Init 0x58CA84` -> `Board_Records_Install 0xBFCE40` ->
`Input_Record_Template_Install 0xBFC9B8` copies the image templates
(slot array `0x16B2150` <- `0xCE0E80` 0x420; input records `0x16B2570` <-
`0xCE12A0` 0x1D0), then `Input_Record_Commit 0xBFBD54`. The watch values match
the template byte-exact; entries 11/13/50 start state=1 (entry 50 = 0x32 = the
GPIO port-1 input). The runtime writer (setter family `0xBFCADE`/`0xBFCB34`)
never ran in the co-sim boot (0 gate hits over 34800 epochs) and stays [U],
sharply scoped. The 0x1A11Exx shadow words are written by the monitor's own
input scan (E9787), which never ran (no wake, E9790/E9791). The arming-setter
half of the [U] stands as recorded.
