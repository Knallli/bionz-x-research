# E9787 — the board dispatcher is named: monitor task 0xBFC908 scans inputs and dispatches the 0xE82270 pair table; the front-media handler is route-B entry 6

- Date: 2026-12-11
- Round: E9787 (F31-H23: the E9776 [U2] receiver/dispatcher link)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference
- Inputs: `cpapp-b.bin` (Ghidra MCP read-only v7; functions 0xBFC908, 0x58C2B0,
  0xBFC306, 0xBFC644, 0xBFC416, 0xBFC4CE; static, no run).

## 1. Findings

### 1.1 [O] FUN_00BFC908 = the periodic board monitor task

Zero callers (registered task entry). Per tick: `FUN_00BFD7F2()`; once ever
(`DAT_01A69416 == 0`) it posts `Board_Event_Post(2, 0, 0x1E, 0xA3, 0, 0)` and sets
the flag; then `FUN_00BFC264()` state gate — when 0: input scan
`FUN_0058C2B0(&blob+0x08)` (table 0xE820A0), dispatch route B
`FUN_00BFC644(&blob+0x10)` and route A `FUN_00BFC306(&blob+0x10)` (state word via
`FUN_00BFC69E`, the E9781 reader), then panel updates `FUN_00BFAE7C()`/
`FUN_00BFC416`/`FUN_00BFC4CE` over the 0x100-byte buffer 0x19D71E4 with checksums
via `FUN_00BFCF10`. The blob words are the tables: +0x08 = 0xE820A0, +0x10 = 0xE82270.

### 1.2 [O] FUN_0058C2B0 = the input scan / diff machine

Two families inside one function:
1. Pair-table dispatch over table 0xE820A0 (records at +i*8+0xC, guard
   `FUN_00BF CB1C(i)`, loop 1..0x39, call `(0x1A11DF4, state)`; NULL entry posts
   `(0,1,0x1B,0x95)`).
2. The input diff machine: current input words (0x1A11E08/0C/24/52..., 0x1A11E44..59)
   compared against the previous-value words (0x1A11F5E/59/5A..., 0x1A11F60..90); on
   a change it calls `FUN_00BFCAA4(idx)` (clear) / `FUN_00BFCBC2(idx2)` (set) on the
   slot family and posts `Board_Event_Post` with codes 0x95..0x9A (e.g. slot indices
   0x27, 0x2B, 8/9/10, 2..4, 0x17..0x25, 0x28..0x2F pairs). The guard state
   `(_DAT_01ACDD9C & 3)` selects mount-variant behaviour (1 vs 2).

### 1.3 [O] The 0xE82270 table is an 8-byte pair table with two dispatch routes

Route A `FUN_00BFC306`: guard `FUN_00BFCA2E(i)`, handler at pair word +0, call
`(i, state, 0x1A11DF4)`; NULL posts `(0,1,0x1B,0x94)`/`(0,1,0x1B,0x96,i)`.
Route B `FUN_00BFC644`: guard `FUN_00BFCC1A(i)`, handler at pair word +4, call
`(i, &0x10BA3B0)`; NULL posts `(0,1,0x1C,0x9E)`.
Decoded entries (i from 1): Route A = 0xBFA37A (2), 0xBFA3A0 (3), 0xBF8B18 (4),
0xBFA9C0 (7), 0xBFA9E8 (8), 0xBFAA0C (9), 0xBF96AC (10), ...; Route B = 0xBF8C92
(5), **0xBFABAB (6) = Front_Media_Event_Handler**, 0xBF92EC (11), 0xBF6686 (12),
0xBF796E (13), ... (the sparse zero gaps in the earlier flat dump are unused pair
words, not lost entries).

## 2. Conclusion

- [O] E9776 [U2] (the pin/media family receiver/dispatcher) is **closed**: the
  consumer is the periodic monitor task `Board_Monitor_Task 0xBFC908` (ledger), whose
  input scan `Board_Input_Scan 0x58C2B0` sets the slot events on input changes and
  whose dispatch routes call the 0xE82270 pair-table handlers.
  `Front_Media_Event_Handler 0xBFABAA` fires as the **route-B entry at pair index 6**
  when its pending guard (`FUN_00BFCC1A`, slot-family checker) passes.
- [U] the single remaining link for F31-H23: which input word (a 0x1A11Exx field of
  the diff machine) carries the media/card state and which hardware writes it
  (GPIO poll, PBL word, or an AP-originated update); the blob's 7 records
  {type, flag, 0xBB, 0x200003E, value} are the candidate mapping.
- Ledger names added: `Board_Monitor_Task 0xBFC908`, `Board_Input_Scan 0x58C2B0`,
  `Board_Dispatch_Route_A 0xBFC306`, `Board_Dispatch_Route_B 0xBFC644`.