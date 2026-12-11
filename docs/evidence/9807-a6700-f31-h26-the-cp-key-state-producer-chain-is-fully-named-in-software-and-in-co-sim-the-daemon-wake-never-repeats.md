# E9807 — F31-H26 answered: the CP key-state producer chain is fully named in software (template memcpy, daemon on 0x902804B6, monitor dispatch, RAM key-event table 0x016B2150) and in co-sim the daemon wake never repeats, so key state never refreshes

Record: E9807 (2026-12-12). Round E9807 of the a6700 frontier chain, row
F31-H26 (`docs/a6700-cp/frontier/F31.toml`, opened by E9806): name the hardware source of the CP
key-state struct behind front-key service `0x90280132`, and decide whether the co-sim can drive
it without the `cp-peer` stand-in.

**Run kind:** static only (Ghidra cp 8091 read-only, `a6700_refs`, `a6700_disasm`,
`a6700_binsearch`). No run, no camera.

## 1. Inputs and identities

- Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra VA = file offset + `0x108000`).
- Tools: `a6700_refs` (P-002 index; `who`, `writes`, `reads`), `a6700_disasm disasm --space ghidra`
  (F-214: typed decode via Ghidra/Capstone at verified boundaries), `a6700_binsearch consts --cp`
  (F-129 movw/movt materialisation), Ghidra MCP `force_decompile`/`disassemble_function`.
- Runtime receipts reused: E9804 probe gates (`E9804_DAEMON_TASK 0x58FD94` hits=1 at icount
  172748350; `E9804_MONITOR_TASK 0xBFC908` hits=0), E9805 c2 (`Display_Info_Msg_Send 0x73218C`
  hits=1), record E9804/E9805.

## 2. Observations

[O] The working key-state struct is global `0x010BA3B0` (`FUN_00bfc69e` returns it); the front-key
copy `FUN_00bf97c8` reads flag `+0x15` and words `+0x18..+0x27`.

[O] `a6700_refs writes`/`reads` for those fields: **0 sites** (the index is blind to the getter
pattern `bl FUN_00bfc69e` + offset). All 26 direct callers of `FUN_00bfc69e`
(`a6700_refs who`): register-aware scan of their disassemblies found **no store to +0x15 or
+0x18..+0x27** through the returned pointer.

[O] `a6700_binsearch consts`: nothing builds `0x010BA3B0`, `0x010BA3C5`, `0x010BA3C8`. The getter
materialises `0x010BA1F8` (movw/movt + add 0x1B8); that constant is built at exactly 4 sites, all
in the 0xBFC6xx board family.

[O] Decompile (Ghidra cp):
- `FUN_00bfc69e()` -> `&DAT_010ba3b0`; `FUN_00bfc704()` -> `&DAT_010ba1f8` (template);
  `FUN_00bfc6ec()` -> `&DAT_010ba040`.
- `FUN_00bfc6ac()`: `memcpy(DAT_010ba040, DAT_010b9e88, 0x1B8)`; `memcpy(DAT_010ba3b0,
  DAT_010ba1f8, 0x1B8)`; then `FUN_00bfca46()`, `FUN_00bfca64()`, `FUN_00bfcb98()`.
- `FUN_00bfc644 <Board_Dispatch_Route_B>(table)`: for idx 1..0x40, when `FUN_00bfcc1a(idx)` is
  valid, calls `[*table + idx*8 + 0xc](idx, &DAT_010ba3b0)`.

[O] `a6700_refs who 0x00bfc644`: exactly one caller, 0xBFC956 inside `FUN_00bfc908
<Board_Monitor_Task>`. Board_Monitor_Task uses device table `0x011C6BE0` (word0 = handler array
`0x00E82270`); on device-not-ready it calls `FUN_00bfc6ac` (template init) and dispatches; after
dispatch it hashes the struct (`FUN_00bfd5ac(struct, 0, 0x1B8)`) and calls `FUN_00bfc306`.

[O] Board_Monitor_Task has exactly one reference: pointer word at `0xE82794` in the board state
table `0xE82790 = {0xBFC8E0, 0xBFC908, 0xBFC996}`. That table is materialised exactly once, at
0x58FE8C+0x58FE96, inside **Board_Daemon_Task `0x58FD94`**: `ldr r0,[table,state]; blx r0`, state
word at `0x019D7244`. Before dispatching, Board_Daemon_Task blocks in `osal_rcv_msg_tmo (0x559334)`
on queue **`0x902804B6`** (movw 0x4B6 + movt 0x9028 at 0x58FDE6..0x58FDF2).

[O] Handler table (`notes/e9807/scripts/keytable_scan.py`): device table 0x011C6BE0 -> array
0x00E82270; 17 distinct handlers over 64 key slots (the rest 0), e.g. key 5 -> 0xBFABAA =
`Front_Media_Event_Handler` (E9801 family), key 4 -> 0xBF8C92, key 10 -> 0xBF92EC.

[O] Handler sample `FUN_00bf92ec` (key 10) reads the key-event getter `FUN_00bfcc66`, struct bytes
+0x29..+0x2C, and updates RAM global `0x01A11DE4`. `FUN_00bfcc66` reads byte `+0xD` of the
16-byte record at **`0x016B2150 + idx*16`** — a RAM key-event record table, not an MMIO register.
`a6700_binsearch consts 0x016B2150`: materialised in the 0xBFC9BC..0xBFCA64 board family,
including `FUN_00bfca46`/`FUN_00bfca64` — the same two functions `FUN_00bfc6ac` calls.

## 3. Inference

[I] The CP key state behind `0x90280132` is produced by a SOFTWARE chain, not a hardware register
read by the front-key server: template `0x010BA1F8` --(memcpy, `FUN_00bfc6ac`)--> working struct
`0x010BA3B0`; runtime refresh = Board_Daemon_Task (blocked on `0x902804B6`) -> state dispatch ->
Board_Monitor_Task -> Board_Dispatch_Route_B -> per-key handlers reading the RAM key-event record
table `0x016B2150`. The hardware source of the `0x016B2150` records stays [U] (E9451 M6 family),
one level below the named chain.

[I] CO-SIM CONSEQUENCE (E9804/E9805 receipts): Board_Daemon_Task executed exactly once (boot) and
blocks in `osal_rcv_msg_tmo` on `0x902804B6`, which nothing ever posts again (the only observed
B6 sender family is `Display_Info_Msg_Send`, hits=1 at boot); Board_Monitor_Task hits=0. The key
state therefore never refreshes in co-sim: the front-key server answers template values forever,
and even a hypothetical front-key injection could not reach the key-state struct. The playback
branch stays closed — with the deeper, better-named reason: the daemon wake never repeats.

## 4. Assumptions, failures, limits

- [U] The producer of the `0x016B2150` records (MMIO/SIO/Darwin read) and the sender family that
  must re-post `0x902804B6` are not named; they open row F31-H27.
- The `who`/`writes` index blindness to getter patterns and register-computed offsets is a tool
  limit (documented in the tool's own limits text); this round worked around it with caller scans
  and constant materialisation searches, not by weakening the tools.
- `a6700_refs writes --built` (boundary sweep) did not complete within 10+ minutes on this image
  (no output, CPU-bound); the direct queries answer in 0.04 s. DEV_FRICTION entry written.
- No value forced; no camera; static only.

## 5. Repeatability

Every site above is reproducible with the commands in
`artifacts/a6700-boot/analysis/notes/e9807/notes.md` §1-§4 and the two helper scripts
`notes/e9807/scripts/keytable_scan.py`, `notes/e9807/scripts/taskdesc_scan2.py` (read-only image
scans). Ghidra addresses are VA space of the read-only cp project (8091).