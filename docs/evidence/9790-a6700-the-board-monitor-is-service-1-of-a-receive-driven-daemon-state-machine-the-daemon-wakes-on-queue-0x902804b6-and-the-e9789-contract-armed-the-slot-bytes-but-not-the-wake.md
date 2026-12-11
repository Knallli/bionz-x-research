# E9790 — the board monitor is service #1 of a receive-driven daemon state machine; the daemon wakes on queue 0x902804B6 and the E9789 contract armed the slot bytes but not the wake

- Date: 2026-12-11
- Round: E9790 (F31-H23: the E9789 [U] — what schedules the board monitor task)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference, [A] contract/model assumption
- Inputs: `cpapp-b.bin` statics (`a6700_refs` who 0x58FD94/0x58FD95/0x73218C/
  0x730BBA/0x731F68/0x902804B6/0xBFC8E0; `a6700_disasm` 0x58FD94/0x58FE50/
  0x732160; `a6700_binsearch consts`; Ghidra MCP read-only v7 on 0x73218C,
  0x2343E8, 0x730BBA, 0x731F68, 0xBFC8E0; capstone ARM-mode decode of the
  0x58FD38 region); run `e9789-c1` trace (cov.bin reader
  `e9789_cov_probe.py`, no new run).

## 1. [O] The daemon task and its receive loop

`0x58FD94` (Thumb) is the board daemon task. It is **statically registered in
the task table `0xE9049C`** (pointer word `0xE906CC = 0x58FD95`; the E9510
census task table), so the scheduler always creates it. Body:

- start: `Board_Event_Post(2, 0, 0x22, 0xAC)`; clears the words
  `0x16B28BC`/`0x16B28C4`; state gate `[0x19D7244] <= 2`.
- **receive**: `osal_rcv_msg_tmo(0x902804B6, buf, -1)` — an unbounded block on
  queue `0x902804B6`.
- per message: post `(2, 0, 0x22, 0xAD)`; mount variant from
  `([0x1ACDD9C] & 3)` (slot base `0x16B29D0` vs `0x16B28D0`); copy/commit and
  release of the message; then the **state-machine dispatch**: the state word
  `0x19D7244` indexes the 16-entry table `0xE82790`
  (`ldr r0,[r1,r0,lsl#2]` + `blx r0`, args `(0x1ACDD88, buf)`).
- return <= 1: state = return value; otherwise the `0xBFD7B4` snapshot copy
  (0x28 B from `0x1ACDEAC8`). Then timestamp/counter maintenance
  (`0x19D724C/0x19D7258/0x19D725C/0x19D7264`, `0x16B28B8/0x16B28C8`).

## 2. [O] Table 0xE82790 is a state-to-handler map, not a creation vtable

All 16 entries (`0xBFC8E1..0xBFD41D`) are referenced only through the table
(a6700_refs: pointer word only). Slot **#0 `0xBFC8E0`** = panel-update service
(`FUN_00BFBE50` gate, `FUN_00BFBE2E`, panel update `0xBFC416(&0x11C6BD8,0,0)`;
returns the gate state). Slot **#1 = `Board_Monitor_Task 0xBFC908`** (E9787).
The E9787 "periodic registered task" reading is corrected: the monitor is
**service #1 of the daemon state machine**, reached only when a wake message
arrives while the state word is 1.

## 3. [O] Mixed-mode discovery: 0x58FD38 is ARM code

The daemon init `0x58CA84` calls `blx #0x58FD38`, which **switches to ARM
mode** — the region decodes cleanly as A32 (capstone ARM): a readiness check
`0xBCCD8A(0x28001C, 0x19D7240, 4)` plus `0xBCCD8A(0x28001B, 0x1A69428, 1000)`;
on mismatch it writes `*0x19D7240 = 0`; ends `bx lr` at `0x58FD90`. The Thumb
daemon task starts directly behind at `0x58FD94`. The "undecodable region" of
E9789 was a Thumb-mode misread of ARM code.

## 4. [O] The wake producer for queue 0x902804B6

`0x73218C` is the only message producer (binsearch: 2 construction sites of
the qid — the daemon itself and this producer):

- gate `0x1A17847 == 1`; alloc 0x100 (`FUN_00559190`); copy from
  `*_DAT_016EF8D0` (a pointer; vcom init defaults it to `0x19EA380`);
  `osal_snd_msg 0x558AC4(0x902804B6, msg)`; success clears the gate; error
  paths post `(0x1E/0x1F, 2, code)` via `FUN_0072FCC8(0x10, ...)`.
- callers: **vcom init `0x2343E8`** (sets the gate, sends ONE boot info
  message, clears it), `0x730BBA` (interface slot 1 of table `0xD324B0`;
  send + `0x73225C`), `0x731F68` (callback slot 56 of table `0x10C77DC`;
  send + `0x16EFDB = 3`, flag check `0x1A17841`). Both latter callers have
  zero static callers — runtime interface dispatch.

## 5. [O] Coverage receipts from run e9789-c1 (no new run needed)

| address | role | executed |
|---------|------|----------|
| `0x58FD38` | ARM readiness check | x1 (ic 165114051) |
| `0x2343E8` | vcom init | x1 (ic 169052546) |
| `0x73218C` | wake producer | x1 (ic 169131622) — the boot info message |
| `0x58FD94` | daemon task | x1 (ic 172748330) |
| `0xBFC8E0` | service #0 (panel update) | x1 (ic 172751447) |
| `0x559334` | osal_rcv_msg_tmo | 114765 calls over the run |
| `0xBFC996` | service #2 | never |
| `0x730BBA` | display interface sender | never |

The state machine ran exactly ONE cycle (boot info message -> panel update)
and blocked again. The E9789 contract armed the slot-6 bytes at CP guest 16 s,
but no wake message ever arrived on `0x902804B6`.

## 6. Verdict and the narrowed remaining link

The E9789 [U] ("what creates/schedules the board monitor task") is dissolved:
nothing schedules it — it is service #1 behind the daemon's receive loop, and
the daemon was always registered and running. The chain stops at the **wake**:

- **[U] (F31-H23): what sends wake messages on `0x902804B6` in normal
  operation** (the hardware trigger behind `0x730BBA` / `0x731F68` — display
  frame events? key events?), and how the model contract delivers a wake
  hardware-faithfully (replicate the osal queue internals in the machine model
  vs. find the real firmware trigger path). Contract v2 needs one of these or
  a reasoned modelled boundary.

## 7. Repeatability

- Statics: `a6700_refs who`, `a6700_disasm disasm --cp`, `a6700_binsearch
  consts`, Ghidra MCP (read-only v7), capstone ARM decode of 0x58FD38.
- Coverage: `e9789_cov_probe.py` over `/home/simon/a6700-runs/e9789-c1/cp/trace`.