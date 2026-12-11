# E9777 — the CA-notify chain is fully named: the LIF flag producer sends 26 B to `0x928708A9` after a board-word diff in the CA task; the first wake of queue `0x901502C7` is an AP command, so the co-sim stop is recorded as the boundary

Date: 2026-12-11. Round: F31-H21 close-out (static pass only, no new run).
Subject: `cpapp-b.bin` (sha256 per E9775/E9776 context), Ghidra MCP read-only (program `cpapp-b.bin`, variant v7, `variant_ambiguous` noted), `tools.research.a6700_refs`, `tools.research.a6700_binsearch`, offline trace queries on the existing `e9773-h19` run.

## 1. Question

Row F31-H21 (E9775/E9776): name the pin-family dispatcher / the board op that calls
`Board_Event_Post 0xBF2A46` with a pin payload, then decide the single model contract for a
lens-mount board event (default on, no value forced) or record the modelled stop as the boundary.

## 2. Findings (all `[O]` static via Ghidra typed decode unless noted)

### 2.1 `Board_Event_Post` caller census (offline tool, `a6700_refs who 0xBF2A46`)

153 call sites: 114 in the `0xBF` board region, 26 in the `0x58/0x59` command-server family
(including `0x590498` = OptionInstall/request A from E9437), the rest scattered. Helper:
`artifacts/a6700-boot/analysis/notes/e9773/scripts/h21_post_caller_families.py`, raw JSON in the
run notes. The AP can reach the poster through OptionInstall commands; ~38 board-internal ops call
it directly.

### 2.2 The CA-notify sender `FUN_00BF3D9E` (named here: **`CA_Notify_Send`**)

Typed decode (Ghidra v7):

- `FUN_00559190(0x928708A9, &DAT_01ACEB30, 0x1A, 1)` — sends a 26-byte message from buffer
  `0x1ACEB30` to **queue `0x928708A9`** (the LIF notify queue whose registered handler `0x3FD4C8`
  sets the flag `0x1A64467`, E9773).
- Message form: `word0 = 2`, `byte3 = value >> 24`, `byte4 = op` (bytes 1-2 zero).
- On success: `FUN_00BCFBBC(0x928708A9)` (commit), then `Board_Event_Post(2|0, flag, 0x12, 0x6F/0x70,
  payload+4, 1)` board telemetry; on send failure `Board_Event_Post(0, 1, 0x12, 0x6E, {0x1C}, 1)`.
- Callers: `Board_PinState_Handler 0xBF3C4A` (table `0xE82454`) and `FUN_00BF3E5A`.

### 2.3 The accumulator wrapper `FUN_00BF3E5A`

`DAT_019D7198 = 1`; shifts the input byte into the second pin accumulator `_DAT_019D7194`
(sibling of `0xBF3C4A`'s `0x19D718C`); calls `CA_Notify_Send(_DAT_019D7194, 1)`. Single caller:
`FUN_0073225C`.

### 2.4 The CA task and its board-word diff `FUN_0073225C` / `FUN_00732136`

- `FUN_00732136` (caller_count 0 — registered task body) per iteration: `FUN_0073225C()` then
  dispatches the pending command slot `0x1258BE8` via `FUN_00233E00` (ops `0x10/0x11/0x12/0x15/0x16`;
  sends on `0x90040193`).
- `FUN_0073225C`: `FUN_00506B1C(0x901502C7, &msg, 4)` — receive on queue `0x901502C7`. Only on
  success does it read the board word `[_DAT_016EFD14+7]` bit 1, diff it against `0x1A17858/0x1A17859`,
  and on change call `FUN_00BF3E5A(bit)`. Board raw data comes from `_DAT_016EF8D0` (+0x100 firmware
  string, +0x102 lens count, +0x104/+0x105 lens descriptors copied via `FUN_00612240` into table
  `0x16EFD08`, up to 12 slots).
- `FUN_00730C30`'s only caller is `CA_Power_Request_Handler 0xBF1E0A` — E9772's chain hop is
  confirmed as the sender into `0x901502C7`.

### 2.5 Producers and consumers of queue `0x901502C7` (`a6700_binsearch consts`, 30 sites)

- **Senders:** `FUN_00730C30` (CA power, from `0xBF1E0A`); `FUN_0072FAB8` / `FUN_0072FBDC` (slot via
  `0x506B1C`, fill `[0]=op, [4..8]=0`, send via `0x558AC4`). `FUN_0072FAB8` callers: `FUN_0072FAA0`,
  `FUN_0072FB56` — both called by **`FUN_00465978`** (the 0x46/0x49 AP-command family; `FUN_00465AA8`
  builds the queue at `0x465B54`, callers `0x4914D8..0x4922A4`). `FUN_0072FBDC` callers: `FUN_00233F4C`
  ← `FUN_00234768` (0x23 module receive dispatch) and `FUN_0072FC7A` (indirect, caller_count 0).
  The `0x44Dxxx`/`0xACxxxx` sites are error-log context (`FUN_00B28750`), not sends — verified by
  callee lists.
- **Consumers:** `FUN_0073225C` (4-byte receive, board-word diff) and the 0x23 module loop
  `FUN_002341EC` (blocking `FUN_00559334(0x901502C7, …, -1)`, 20-byte messages dispatched via
  `FUN_00234768`, fills the lens block `_DAT_016EF8D0`; exits on op byte `0xF8`).
- `FUN_007308F8` (polled first by the 0x23 loop) is a state-machine step, not a GPIO poller — it
  always returns 0xFF. **No CP-native hardware wake exists on this path.**

### 2.6 Co-sim consistency (`[O-neg]`, offline query on `e9773-h19` sends.bin)

Zero sends on `0x92870849`, `0x928708A9` and `0x901502C7` in the whole run (E9776 addendum) —
exactly the expected signature of the loop below never closing.

## 3. The fully named chain

1. LIF `FUN_004001B4` sends 5 B to queue `0x92870849` — but only while the flag `0x1A64467` is
   already 1 (E9773); with the flag 0 it returns 0 before sending.
2. `CA_Power_Request_Handler 0xBF1E0A` (registered by `Board_Services_Register 0xBF2288` at
   `0xBF248C`, buffer `0x1ACEB0C`) → `FUN_00730C30` → send into queue `0x901502C7`.
3. CA task `0x732136` → `FUN_0073225C` receives on `0x901502C7` → board word `[_DAT_016EFD14+7]`
   bit 1 diff vs `0x1A17858/59` → on change `FUN_00BF3E5A(bit)` → `CA_Notify_Send`.
4. `CA_Notify_Send 0xBF3D9E` sends 26 B `{2, value>>24, op}` from `0x1ACEB30` to queue
   `0x928708A9` (+ board telemetry `0x12`/`0x6E..0x71`).
5. LIF handler `0x3FD4C8` receives on `0x928708A9` and sets `0x1A64467 = 1` (E9773) →
   `FUN_004001B4` proceeds → LIF sub-state 0xB → 8.

The **first wake** of the loop on real hardware is a message on `0x901502C7` from the AP-command
family (`0x46/0x49` → `0x72FAB8/0x72FBDC`) or the pin-table dispatch (`0xBF3C4A`); both are
inert in the co-sim: the AP stage of the co-sim never reaches the mount/CA command issue (its own
frontier), and the pin dispatcher never receives a board event.

## 4. Model decision (row F31-H21)

**Recorded as the modelled boundary, not forced.** Simulating the first wake on the CP side would
mean fabricating an AP-issued command — host-written navigation, which the fidelity invariants
forbid; the AP co-sim's own frontier (its command-issue stage) is the honest next row, opened as
**F31-H22**. The CP-side chain above is firmware behaviour, fully named, and needs no contract:
when an AP command wakes the CA task with a changed lens/mount word, the flag sets and LIF leaves
0xB by its own logic. `[U]` the exact AP-side op that issues the first mount/CA command (row
F31-H22), and the pin-table dispatcher consumer of `0xE82270` (secondary trigger route, not needed
for the boundary decision).

## 5. Assumptions and limits

- `[A]` Ghidra v7 variant assumption as everywhere in this program family (typed decode, not a
  linear sweep; F-214 respected).
- `[A]` `0x506B1C` = non-blocking/timed receive-slot fetch and `0x559190` = pool send, inferred from
  call shapes and the E9774/E9775 osal naming; the queue ids are exact.
- No new run was made: the decisive evidence is static plus the existing `e9773-h19` trace queries.
- The `[U]` physical pin source behind the lens block `_DAT_016EF8D0` (written by the 0x23 receive
  path, i.e. command-fed on CP) stays unknown; it does not gate the boundary decision.

## 6. Next boundary (row F31-H22)

Name the AP-side firmware op that issues the first mount/CA command into the CP command path
(endpoint family `0x46/0x49` on CP; AP-side counterpart via the CP IPC/syscall interface), verified
statically in the AP images (`usr_full/{bin,lib}`, `vmlinux.bin`) and, if the static pass is
ambiguous, by a bounded run with an AP-side gate on the CP IPC send.

Receipts: none new (offline). Helper: `h21_post_caller_families.py` under
`artifacts/a6700-boot/analysis/notes/e9773/scripts/` (git-ignored, Syncthing-carried).