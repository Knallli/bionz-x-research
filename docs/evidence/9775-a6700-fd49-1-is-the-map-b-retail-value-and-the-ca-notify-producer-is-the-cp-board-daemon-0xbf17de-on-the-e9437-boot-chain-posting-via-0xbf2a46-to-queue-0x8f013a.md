# E9775 — F31-H20 decided: FD49=1 is the map-B retail value (Backup item 0x1250007, carried since E9446) and FD4A starts at 0, so the CA-notify flag is the only blocker of the 0xB->8 step; the producer of that flag is the CP board daemon (init `FUN_00BF17DE` on the known E9437 boot chain via `FUN_0058CA84`, poster `FUN_00BF2A46` -> CP queue `0x008F013A`, handler table `0xE82270`, config blob `0x11C6BD0`); on real hardware a lens pin change re-drives LIF, in co-sim the family stays silent after boot

- **Frontier ids:** F31 (row F31-H20 decided; new row F31-H21, the current stop). Continues E9773/E9774.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9773/notes.md` §15.1-§15.3 (scripts
  `h20_backup_items.py`, `h20_lineage_125.py`, `h20_table_dump.py`, `h20_handler_hits.py`,
  `h20_table_xref_scan.py`, `h20_cfgtable_refs.py`, `h20_queue8f_refs.py`; output
  `h20-backup-items.txt`, `h20-cfgtable-refs.txt`).
- **Date:** 2026-12-11. **Scope:** offline static decoding of `cpapp-b.bin` (Ghidra VA = file offset
  + 0x108000, Thumb), the overlay lineage files under `artifacts/a6700-boot/analysis/caminit-overlay/`,
  and offline queries of the existing `e9773-h19` trace. No new QEMU run; no camera/USB/SD access.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown.

## 1. FD49/FD4A/FD4B are Backup values; FD49=1 is the retail value ([O])

- `FUN_00A78B50` (LIF init branch, caller `FUN_00A75756` <- `LIF_Init 0x400CC0`) fills the FD40..FD5C
  block: `FUN_00BCCC92(0x51003A, &cStack)` -> `FD4A = (cStack != 0)`, `FD4C = cStack`, `FD4B = FD4A`;
  `FUN_00BCCC92(0x1250007, &FD49)`; `FUN_00BCCC92(0x1250008, &0x1A0CA0A)`.
- Values in the co-sim Backup `ms-lg`: `0x1250007` type 1 payload `01 00 3c 00` -> **FD49 = 1**;
  `0x51003A` type 1 payload all zero -> **FD4A = FD4B = FD4C = 0**.
- Lineage scan (`h20_lineage_125.py`): module `0x125` first appears in the `-lif` overlay step; E9446
  records `make-mapb --ids ...,0x1250003,0x1250007,0x1250008,0x1250009,...` with "[A], decoded readers"
  — every carried id comes from **map B** (the camera's own Backup). `0x1250003` (board type) already
  arrived in `mapAfix` (E9428).
- **Therefore the empty-mount path "FD49=0 -> `FUN_004001B4` returns 1 without the flag" is not the
  retail path**: with the camera's own values FD49=1, and the 0xB->8 step of the sub-state machine
  (E9773) needs the CA-notify flag `0x1A64467`. With FD4A=FD4B=0 and arg 0, the flag is the **only**
  blocker (`FUN_004001B4`: flag==1, FD4B==FD4A, FD4B==arg -> return 1 immediately).

## 2. The CA-notify producer is the CP board daemon ([O], static)

- `FUN_00BF17DE` (board config load): reads Backup items `0x2800xx`/`0x5100xx` into the `0x1ACDxxx`
  block, calls `FUN_00BF2BD2` (item check against table `0xE81CA4`), ends with
  `FUN_00BF2A46(0,1,0,0,0,0)` when the board word says so. **Its caller is `FUN_0058CA84` — the
  already-documented E9437 boot chain** (`tsk_init` step `0xE0` -> `0x670172` -> `0x66D87E` ->
  `0x58CA84` -> `0xBFD6EE` `act_tsk(0xF7)`), so the daemon is part of the normal CP boot. [O]
- `FUN_00BF2A46(op, ?, idx, val, ptr, len)` (80 callers across the `0xBF`/`0x58`/`0x59` families) is the
  **board-event poster**: guard `[0x19D7184] == 1`; op gate `(1 << op) & [0x11C6BD4] & 0x1f`; board word
  bit `[0x1ACDD88].1` must be set; then a type-2 buffer is allocated, the payload copied, and
  **`FUN_00558AC4(0x008F013A, buf)` sends on CP queue `0x008F013A`**; the failure path releases a
  type-0xF message on queue `0x008F0312`. The queue ids are built by `movw r8,#0x13a; movt r8,#0x8f`
  at `0xBF2AEA` (direct disasm; see DEV_FRICTION F-214 for the scan bug). [O]
- **`0x11C6BD4` is the second word of the config blob at `0x11C6BD0`** (value 7 = ops 0/1/2 enabled) —
  the blob's only reference in the whole image is the struct word `0x00E82270` at `0x11C6BE0`
  (`h20_table_xref_scan.py`: exactly one hit in region `0xE82200..0xE82480`); the blob rows
  `{pin, 0x0200003E, port}` with recurring 0xBB/0xBD/0xF9 and 0x4E0/0x340 read as a pin/board
  assignment table, and `0x1A69417` (paired with both function pointers) sits in the same data region
  as the pin-state snapshot `0x1A69195..01A6919A`. [O + I]
- `FUN_00BF3C4A` (handler, table entry `0xE82454`; siblings `0xBF3B9A` at `0xE82450`, `0xBF2EF2` at
  `0xE82458`): reads `[msg+0x184]` = pin index, `[msg+0x185 + idx*2]` = pin byte, gated by
  `[msg+0x186] == 1`; shifts the byte into `0x19D718C` and diffs against the snapshot
  `0x1A69195..01A69199` (`FUN_00BF3C10`); **on change it posts the nullified 20-byte message via
  `FUN_005597A8(0x928708A9, ...)` — the CA-notify that the LIF handler `0x3FD4C8` consumes — and
  re-posts `(2, 0, 0x12, 0x6D)` to its own poster**. [O]

## 3. In co-sim the daemon is silent after boot ([O-neg, scope: e9773-h19 trace])

- lastw: the snapshot region `0x1A6918C..0x1A6919A` and the block `0x19D718C..0x19D7198` are written
  only during boot (`0x6129C0` boot burst / `0xBF2BEC` edge, ic ~11.9e6 / ~164.6e6) and never again —
  consistent with E9773's zero hits for the `0xBF3*` handlers across the whole cold run.
- No function in the image stores at offset `+0x184`/`+0x185` width 1 (`a6700_refs writes --summary`):
  the board struct's pin array is filled by a copy or register-offset path, not immediate stores.
  The physical pin source (a GPIO scan task or an unmodelled CP interrupt) stays **[U]**.

## 4. Conclusions and next boundary

- On real hardware the post-TIME_OUT re-drive is the board daemon: a lens mount/unmount changes a pin,
  the scan delivers the board struct, `FUN_00BF3C4A` sets the notify flag `0x1A64467`, and the next
  event-2 retry passes the 0xB->8 step of `LIF_SubState_Machine` (`FUN_004001B4` returns 1 with
  FD4A=FD4B=arg=0). In co-sim no message is ever built for queue `0x8F013A`, so the flag never sets
  and the park after the 100-retry TIME OUT is the correct behaviour of the modelled environment. [I]
  **Corrected by E9776:** records ARE built for that id — it is local QID `0x013A`, the busiest queue of
  the run (35886 sends from 84 producers, telemetry classes 0xC0/0x289) — but no board-event record
  (class 0x28, `Board_Event_Post`) is ever posted, and the pin handler never runs, so the flag never
  sets and the conclusion stands.
- F31-H20 **decided**. Remaining unknowns: what fills the board struct (`[msg+0x184..0x186]`) on real
  hardware, and the exact receiver/dispatcher of queue `0x8F013A` that calls the table-`0xE82270`
  handlers with the big struct pointer.
- Next boundary (row F31-H21): name the receiver/dispatcher of queue `0x008F013A` and the pin-array
  filler (per-function decode of the `0xBF` family callers of the poster; the task table `0xE9049C`
  for the owning task), then decide the single model contract for a lens-mount board event in the
  `emulators` checkout (default-on, no value forced) or record the modelled stop as the boundary.
- Repeatability: all findings are offline; the scripts above re-run the scans against the committed
  images. The run data used is the existing `~/a6700-runs/e9773-h19` trace (receipt
  `~/a6700-runs/e9773-h19.gate.json`).