# 9841 — The H31 §2d static discriminator names the registration chain (a service-init walk `0x153354`, SIO as index `0x92`) and verifies both SIO driver tables dead

- **Date / round:** 2026-12-11, E9841 (after E9840 `e3a0fa7b2`).
- **Claim:** C9447. **Frontier:** F31-H31 (CP SIO, INVENTORY C13). No new gate run this
  round: the discriminator is static (project tools `a6700_refs`, `a6700_disasm`, Ghidra
  MCP read-only reads). Receipts = the tool invocations and outputs cited per item.
- **Question (from NEXT_SESSION E9841):** E9823 found "no boot caller" for the CP SIO
  driver API by DIRECT search only. E9839 proved a zero-caller function can still be
  created through a static table (`Board_Daemon_Task` via task-table record `0xE906CC`
  in table `0xE9049C`). Search the same hidden materialization forms for the SIO init
  entry points and decide: contract derivable -> model next step, or §2d(e) boundary.

## 1. Address discipline (verified; the round's method lesson)

Ledger/refs/gate addresses are **Ghidra addresses** (= guest VA; file offset =
addr − 0x108000; cp.toml header: "Addresses are Ghidra addresses (file offset +
0x108000), never with the Thumb bit"). Pass them DIRECTLY to `disasm cp --addr X` and
Ghidra `read_memory`. Empirical confirmation: `disasm cp --addr 0x578C14` reports
`off 0x470c14` and its output matches the E9822 ledger contract start-for-start; the
Ghidra reads at `0x11A7E2C` / `0x11A7EC8` / `0xE91700` match the refs pointer words
exactly. An earlier pass of this round added 0x108000 before disassembling and read
wrong locations (other functions' code) — those outputs are discarded, not reused.
Recorded as DEV_FRICTION F-238.

## 2. Search results (every item [O] unless marked [I])

1. **`Pbl_Sio_Start 0x578C14`** — disasm at the correct address: real prologue
   (`push {r4-r7,lr}; push.w {r8,sb,sl,fp}`) + `bl 0xBDC212` with (6, fp) +
   `blx 0x5F99A8` — matches the E9822 ledger contract ("registers 6 channels
   (0xBDC212(6, fp)) + interrupt enables via 0x5F99A8").
2. **Table `0x11A7E2C`** (Ghidra read `read_memory 0x11A7E2C len 8`): slot 0 =
   `0x578C15` (Pbl_Sio_Start|1 ✓), slot 1 = `0x00F14A55` — but disasm at `0xF14A54`
   shows string-like bytes, refs snap it "[slot-of-run-without-rtti]" + "may be
   instruction bytes", 17 data refs: slot 1 is NOT a clean function entry; the
   "slot 0 of 2" reading is suspect. The dead-table conclusion is independent of the
   slot count.
3. **Table `0x11A7EC8`**: slot 0 = `0x57A42D` (Sio_Packet_Send_Wait|1 ✓).
4. **Both tables dead:** `a6700_refs who 0x11A7E2C 0x11A7EC8` — 0 direct calls, 0
   tail calls, 0 movw/movt, 0 ldr-literal, 0 pointer words to base or interior; the
   region function `0x11A5C74` (literal pools end 0x11A7CDC / 0x11A7EB8) also has zero
   references. `a6700_refs reads --offset 0x11A7E2C --width 4`: **0 sites**. E9823's
   "debug command table `0x11A7E08`" region encompasses both tables.
5. **`Sio_Service_Handler 0x5795C4`** — only materialization: movw/movt immediate
   `0xBDC474 r2 = 0x5795C5` INSIDE `Sio_Service_Register 0xBDC424` (the register
   builds the (0x740017, 0x19CC890, 0x5795C5, 0) tuple itself; E9822 ledger).
6. **`Sio_Packet_Send_Wait 0x57A42C`** — only the dead table word `0x11A7EC8`; no
   other materialization form. Never runs in co-sim (E9822 ledger).
7. **`Sio_Service_Register 0xBDC424`** — E9822's "no direct references (reached
   indirectly)" is REFINED: refs now finds **1 direct bl — `0x1533EA` in fn `0x153354`**
   (refs flags the site "[capstone: undecodable]"; the clean disasm at the correct
   address discipline shows `89 f2 1b d8  bl #0xbdc424`). Indirect chain: record-table
   record **`0xE91700 = 0x153355`** -> fn `0x153354` -> this bl.
8. **fn `0x153354` = a sequential service-init walk** (disasm, correct discipline):
   prologue `push {r4,r6,r7,lr}`; repeating pattern `movs r0,#N; bl 0x1535bc;
   bl <service_init>` for indices 0x80, 0x91..0x9c+ — **SIO service registration =
   index 0x92**. `0x1535bc` = per-index helper building a 0x40-byte stack buffer via
   OSAL primitives 0x612934/0x612c9c ([I] message/record builder-poster). The
   neighbourhood `0xE916C0..0xE91710` (Ghidra read, byte-offset corrected) is a
   **stride-0x14 record table** `{ptr|1, -4, 1, …}` — the same class as the daemon task
   table `0xE9049C` (E9839); from `0xE91710` a near-sequential `0xFD05xx` pointer run
   (string-table-like). The walker of the record table is unindexed (OSAL mechanism,
   same [U] class as the daemon creator) — execution is receipt-proven: E9822 [O]
   hit=30 at `0x558884`, handler called 702x.

## 3. Decision (§2d)

- **Registration side: fully named and alive.** Record table (0xE91700 neighbourhood)
  -> fn `0x153354` (service-init walk, SIO = index 0x92) -> bl `0x1533EA` ->
  `Sio_Service_Register 0xBDC424` -> (0x740017, 0x19CC890, 0x5795C5) via
  `Osal_RegSyncMsgQueueCb 0x558884`. Ledger name added: `Service_Init_Walk 0x153354`
  (annotations add, evidence E9841); the `0xBDC424` comment corrected in place
  (E9822 "no direct references" refined by item 7).
- **Driver side: dead, contract NOT derivable from this image.** Both driver tables
  have zero indexed references and zero read sites (items 2–4); `Pbl_Sio_Start` 0 hits
  over 42000 cold epochs (E9821); `Sio_Packet_Send_Wait` never runs (E9822); E9823:
  the whole `pbl_sio_*` API is a debug command table (0x11A7E08 region). A hardware
  model would have **no grounded injection point** — the firmware never initializes the
  driver, and fabricating drain/completion would be fabricating protocol traffic
  (forbidden). This is §2d(e): record the boundary. INVENTORY C13 keeps its E9823
  OWNER DECISION GATE ((a) start debug-only or chain dead, (b) absent-peer handling,
  (c) data-path/ISR decode; "a register model alone is inert"). E9841 does not change
  that gate; it removes the last "maybe an indirect creator exists" doubt about the
  registration side and confirms the driver side has none either.
- **Next static step (no owner input needed): timeout-handler behaviour** — decode
  `Sio_Packet_Send_Wait 0x57A42C..0x57A570` ("ch%d timeout" paths at 0x57A4F6 /
  0x57A560) and the id-4 sender's handling of the send failure (`0x731D52`): does the
  display service retry/fall back (soft boundary) or is the wake hard-blocked (hard
  boundary)? That classifies the H31 boundary without touching the owner gate.

## 4. Reproducibility

Windows, repo root `C:/Users/rahns/Dev/AlphaPrism/prism-research`, venv python:

- `venv/Scripts/python.exe -m tools.research.a6700_refs who 0x578C14 0x57A42C 0xBDC424 --all`
- `venv/Scripts/python.exe -m tools.research.a6700_refs reads --offset 0x11A7E2C --width 4`
- `venv/Scripts/python.exe -m tools.research.a6700_disasm disasm cp --addr 0x578C14` (and
  `--addr 0x153354`, `--addr 0x1533C8`, `--addr 0xF14A54`)
- Ghidra MCP (port 8091, read-only, save=false): `read_memory` at 0x11A7E2C (len 8),
  0x11A7EC8 (len 4), 0xE916C0 (len 128), 0xE91700 (len 4).
- Notes: `notes/e9841/notes.md` (§0 decision rule, §2.1 items 1–8, §2.2 decision).