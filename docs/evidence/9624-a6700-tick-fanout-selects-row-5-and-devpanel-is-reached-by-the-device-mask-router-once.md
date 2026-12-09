# E9624 - the MTG tick fan-out selects row 5 only, so the DevPanel queue is not fed by the tick; DevPanel receives its single forward through the device-mask router

- **Date:** 2026-12-09. **Scope:** CP side. Static reads from `cpapp-b.bin` (CP VA = file offset + `0x108000`), Ghidra read-only (decompile, xrefs, reads; no save), and gate-only runs with one observer-free control from rung `e9590`. No commit; no tracked file edited; no firmware or capture written.
- **Labels:** [O] observed (static bytes, ROM and RAM table reads, gate log); [I] inference; [A] assumption (owner-reported where marked); [U] undetermined; [O-neg] gate with 0 hits in a stated window.
- **Related:** E9623 (the walker and sweep chain and the tick counts), E9620 (the `0x0119` route and the DevPanel park), E9616 (the forward `0xF02E`), E9550 and E9551 (the MTG RECV tick model), E9211.
- **Note:** `artifacts/a6700-boot/analysis/notes/e9624/e9624_tick_fanout_selection.md`; launchers `artifacts/a6700-boot/analysis/notes/e9624/launch_g1.sh`, `launch_g2.sh`, `launch_ctl.sh`; gate file `artifacts/a6700-boot/gates/e9624_cp_gates.txt`.

## 0. Identities and owner-reported state

- CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`.
- Binary `mtgst-e9607eq-fed95516` (SHA-256 `fed95516e4355f8e...`). Rung `e9590` (epoch 32900) for `g1` and `ctl`. Rebind as in E9616 and E9623; no RAM or CPU setting changed; no cold boot.
- **[A] Owner-reported state of the live camera** (read-only capture `artifacts/dumps/a6700-live-2026-12-06-state-3/state/`): the monitor was folded with the display facing out, and no HDMI cable was connected at the capture. This is an owner report, not a measurement in this record.
- **[U]** The emulator has no HDMI hot-plug or detect model. `rg -i hdmi` on `sony-a6700-cp.c` returns no lines. The AP file has only the E9426 probe stand-ins and the cold-boot HDMI RPC replies (`cp-seq-reply`). So the HPD and detect value cannot yet be compared with "not connected". The tick path below reads no HDMI or HPD register [O-neg].

## 1. Selection logic (static, [O] unless marked)

1. **Event entry.** The MTG and sys-event path enters the dispatcher through per-event thunks of the form `movs r0,#k; b.w 0x1E396C` (k = event id). Thunks seen: event 0 `0x6A7894`, event 1 `0x6A789A`, event 9 `0x6A78A0`, event 2 `0x6A7A30`, event 3 `0x6A7A36`, event 4 `0x6A7A3C`, **event 5 `0x6A7A42`**, event 6 `0x6A7A48`, and event 8 `0x6A7AD8..0x6A7AE4`. The thunks sit in a switch block that is not a Ghidra function start, so the caller of each thunk is [U].
2. **Event-to-row map (ROM `0xD02B98`, 8-byte entries `(event, row)`):** (5,5), (7,7), (8,7), (0,0), (1,1), (2,2), (3,3), (4,4), (6,6), (9,8). So **event 5 -> row 5**, event 3 -> row 0 (as read in this record; see E9625 section 0 for the correction), and event 8 -> row 7. The ISR `0x1E396C` rejects event ids of 10 or more (`0x541` error path) and maps the rest through this table.
3. **Message.** [I] The ISR posts a type-0 message to the sys-event queue. The send is not decoded; the dispatch read shows the shape `[0, 0x62063392, 1, row]`, with row = 5 on every tick. `FUN_006A7920` receives it and calls the dispatcher `FUN_001E3494(msg, state[9])` (Ghidra decompile).
4. **Dispatcher, type 0 (fan-out of row r = msg[3]).** Row table: `0x16E7294 + r*0x40`, 16 slots of 4 bytes (queue ids, RAM). For each slot with key `!= 0`, it allocates a 0x2C-byte record from the row template `0x16E70DC + r*0x2C`, sets the slot's value, and sends to the slot key through `FUN_00558AC4` (OSAL send). Key `0xC001BD` is special: it is sent only when the mode byte `0x1A16D46` satisfies `(v & 0xFE) == 2`. Before the loop, `FUN_006B082A(r, RAM[0x16E74D4 + 4r])` updates the class-3 entries of the state table `0x10C2698`. Row 8 uses row 5 for the template lookup and the table `0xD02B68`.
5. **Dispatcher, types 1 and 2.** Type 1 (register): key `msg[1]` goes into the first free slot of row `msg[3]` (or updates an existing slot), and value `msg[2]` goes into the parallel array `0x10C1F0C + r*0x40`. The state-table entries `0x10C2698` with that key and state 10 are set to `CB4D20[r]` (`FUN_006B0CEA` is the same walk). Type 2 (unregister) clears the slot and resets the state to 10 (`FUN_006B0D94`). Types 3 and 4 set the mode byte `0x1A16D46` (3: 0 -> 1 or 2 -> 3; 4: `(v|2)==3` -> 2).
6. **Device-mask router (a separate path).** `FUN_001FE7B4(r0, mask, ...)` walks the ROM table `0xD06A78` (8-byte entries `(mask, queue)`, 5 used): `0xD06A78` (mask `0x9`, queue **`0x90590819` DevPanel**), `0xD06A80` (`0x22`, `0x9059081A`), `0xD06A88` (`0x4`, `0x9059081B`), `0xD06A90` (`0x40`, `0x9059081C`), `0xD06A98` (`0x10`, `0x905908DD`). It sends to each entry whose mask ANDs the caller's bitmap. The bitmap is the global `DAT_010C4D00` (image value `0x7`) in `FUN_006D0FA2` and `FUN_006D1600`, or a caller-supplied mask. About 61 call sites; the VDF command handlers pass their own masks.
7. **State table `0x10C2698`** (96 entries of 16 bytes: key, state, class, id). The DevPanel key `0x90590819` appears at entries 10, 72, 73, 81 and 82, with state 0. `CB4D20[0] = 0`, and `CB4D20` is the row-to-state map `[0,1,2,3,4,5,6,7,9,0]`. The other device keys follow the same pattern: `0x9059081B` state 1 (row 1), `0x9059081C` state 2 (row 2), `0x9059081D` state 3 (row 3), `0x905908DD` state 4 (row 4). [I] The DevPanel is therefore the row-0 device.

## 2. Dynamic evidence (gated observer runs, log only, E9211)

Runs (all binary `mtgst-e9607eq-fed95516`; no QEMU or RAM or CPU setting changed):

| run (WSL run root, not tracked) | rung | gates | window | result |
| --- | --- | --- | --- | --- |
| `e9624-g1` | e9590 | `e9624_cp_gates.txt` (log only) | to epoch 60000 | reached (`--stop-at-epoch 60000`); `TICKISR` ended at icount 725,342,737 |
| `e9624-ctl` | e9590 | none (observer-free control, E9211) | to epoch 60000 | reached (`--stop-at-epoch 60000`) |
| `g2` (not run) | rung `e9575-e32500` with the same gates (`launch_g2.sh`), to catch boot-time registrations (type 1) that g1 cannot see | **refused** by the pair identity check: the rung was saved with QEMU `25e5b486...` and different AP and CP machine options, which the rebind recipe does not cover (`a6700-link-harness: pair rung ... does not match this run; refusing to load`) | not run | The pre-32900 registration window is not reachable with this recipe. Open (section 5). |

Observed in `g1` (final, to epoch 60000; the sends total matches E9623 a2: 813 ticks and 31,597 sends):

- [O] `E9624_TICKISR` (`0x1E396C`) with r0 = **5** on every hit. The MTG tick is event 5.
- [O] `E9624_DISP` (`0x1E3494` entry): every message identical, type 0 and row 5 (`data=00000000 62063392 01000000 05000000`). The gate counter reported 566 hits at its last report, against the 813 ticks of E9623 a2 (not reconciled; see section 5).
- [O] `E9624_ROW` (row base at `0x1E36EA`, with r2 = `0x16E73D4` = `0x16E7294 + 5*0x40`): 813 of 813 reads identical. Row 5 slots are `0x9284074C`, `0x90590818`, `0x905A0048`, `0x91670464`, `0x9058003F` and `0x9059000E`; slots 6 to 15 are zero. **`0x90590819` is not in row 5, and row 5 does not change in the window.**
- [O] `E9624_SND` (OSAL send, 31,597 hits): destinations per tick include `0x9059000E` (814), `0x90590818` (813, via row 5), `0x9058003F`, `0x9284074C` and `0x91670464`. **`0x90590819` appears once**, as the `0xF02E` forward at icount 1,902,768.
- [O] No row other than row 5 is processed: the `E9624_ROW` base is always `0x16E73D4`. The row-0 slots, where DevPanel would sit, are never read in the window [O-neg].
- [O] `E9624_ROUTER` (`0x1FE7B4`): one call in the window, r1 = **`0x1`** (mask), at icount 1,897,635, from the `0x0101` path (`E9624_D2FE4` hit 1: r0 = `0x2001`, r1 = `0x101`, icount 1,895,306). `E9624_RSEND` (`0x1FE610`) at 1,897,651 has r0 = `0xD06A78` (table entry 0) and r3 = **`0x90590819`**. So DevPanel is reached by the mask router with bit 0 set, not by the tick.
- [O] `E9624_D2FE4` hit 2: r1 = `0xF02E` (the 20-byte record), at icount 1,902,768 (matches E9620).
- [O] `E9624_B082A` (class-3 updater): r0 = 5 on every call (row 5 only).
- [O-neg] No type 1 or type 2 dispatch in the window (only type 0, row 5). No event other than 5 reaches the ISR in `g1` [O-neg for events 0 to 4 and 6 to 9, epochs 32900 to 60000].

## 3. Answer

**Selection logic.** The tick does not select by queue. It selects by row. The MTG tick (event 5) carries row 5, and the dispatcher sends to the 16 queue ids registered in row 5: VdfDisplay `0x9059000E`, PinMem `0x90590818`, and four others. The DevPanel `0x90590819` is in no row-5 slot, so no tick record reaches it.

**Why `0x90590819` is not selected.** [I] The DevPanel is the row-0 device (state 0 in `0x10C2698`, `CB4D20[0] = 0`). Row 0 is fed by the event that maps to it in ROM (see the correction in E9625 section 0 for the event number). The tick (event 5) and row 0 are different sources. The DevPanel is instead reached through the device-mask router (mask `0x9` for DevPanel), which is how the `0x0119` request gets to it (E9620, and this run's `D2FE4`, `ROUTER` and `RSEND`).

**Under what condition a real camera would select it.** [I] When the row-0 source fires, the dispatcher sends a record to every row-0 slot, including the DevPanel, if the DevPanel key is registered in row 0 at that time. Two unknowns: (a) whether the DevPanel key is in row 0 at runtime (not read in `g1`; `g2` would show the boot registration, but it was refused); (b) which hardware source raises that event (the thunk caller is [U]).

## 4. Hardware status and proposal

- [O] No register read on the tick path. The tick selection is table driven, from RAM rows and ROM tables.
- [U] Whether the row-0 event source reads a panel, EVF or HDMI status bit. The owner-reported state (monitor folded, display out, no HDMI; [A]) is the expected input if the source is an HDMI or panel detect.
- No model is proposed, and no stand-in or reply is added (AGENTS section 10). If the source is found to depend on a device status, the register, bits and expected value must be cited from the sender before any model is designed.

## 5. Failures, limits and open questions

- **Failed receipt:** `g2` was refused by the pair identity check (section 2). The boot-time registration window is therefore not observed.
- **Tally discrepancy:** `E9624_DISP` and `E9624_TICKISR` report 566 hits at the last counter report, while `E9624_ROW` reports 813 of 813 reads and E9623 a2 reports 813 ticks. The discrepancy is not resolved here; the 813 figure is the one used in E9623.
- The event-to-row reading in section 1, item 2, is corrected in E9625 section 0 (event 3 maps to row 3, not row 0).
- [U] Is the DevPanel key registered in row 0 at runtime? (`E9624_DISP` type 1 in `g2`.)
- [U] Who raises the row-0 event? The thunk `0x6A7A36` (event 3) and the event-0 stub `0x6A7894` both have [U] callers.
- [U] The HDMI and HPD path has no emulator model. The owner-reported no-HDMI state can be checked only after such a model exists.
- [U] Whether the real camera raises the row-0 event at all in the same mode as the owner's monitor-folded state.
