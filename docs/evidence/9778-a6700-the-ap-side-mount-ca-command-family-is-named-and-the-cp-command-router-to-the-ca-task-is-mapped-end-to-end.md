# E9778 — the AP-side mount/CA command family is named and the CP command router to the CA task is mapped end to end (av-cam front sub-commands 0x902808C1..C4 -> CP service vtable -> 0x47 router -> 0x49 handlers -> CA dispatcher 0x465978 -> queue 0x901502C7)

Date: 2026-12-11. Round: F31-H22 static pass (no new run). Subject: `cpapp-b.bin` (Ghidra MCP read-only, variant v7) + already-decoded AP evidence.

## 1. Question

Row F31-H22 (opened by E9777): name the AP-side firmware op that issues the first mount/CA command
into the CP command path (CP endpoint family `0x46/0x49`, senders `CA_Command_Send_A/B 0x72FAB8/0x72FBDC`).

## 2. Findings

### 2.1 AP side `[O]` — already decoded, reused with identity match

From E9216 / `artifacts/a6700-boot/analysis/cp-unresolved-idx19-20-decode.md` /
`a6700-power-micro.md` §3.2:

- The **front/CA key relay** in `av-cam.bin`: relay `0x2FB2B0` (VA `0xffffffc0012fb2b0`) builds a
  36-byte envelope (`osal_valloc_msg_wait(0x902808AD, 0x24, 1)`, payload copy, sub-command id at
  `+0x20`, `osal_snd_msg(0x902808AD)`, no src — descriptor src is the poison `0xA5A5A5A5`).
- **Five senders:** `0x2f9b14` -> `0x902808C4` (len 0xC), `0x2f9ba4` -> `0x902808C1` (len 4),
  `0x2f9c34` -> `0x902808C3` (len 4), `0x2f9d44` -> `0x902808C2` (len 8), `0x2f9dd0` ->
  `0x902802CB` (ADC query, len 6). None waits for a reply.
- Routing rule (E9216 §7.1): bit 28 set = CP-forwarded space; `0x902808AD` = CP service `0x08AD`
  of subsystem `0x1028`.

### 2.2 CP side `[O]` — new this round (Ghidra v7 typed decode + project tools)

- `a6700_binsearch consts 0x902808AD --cp`: **exactly one construction site**, `0x5903DE` —
  `FUN_005903D4` is the **front-key relay receive loop**: blocking
  `osal_rcv_msg_tmo(0x902808AD, buf, -1)` (`0x559334` at `0x5903FE`), sub-command read from
  `msg[0x20]` (`ldr r0,[r8,#0x20]!` at `0x590426`), payload copy via `0x612240`, and telemetry only
  via `Board_Event_Post(0,1,0x25,0xB3/0xB4)`. **No send to `0x901502C7` inside this loop.**
- `Board_Services_Register` also registers the front sub-command queue: `0x902808C1` -> handler
  `FUN_00BF21C6` (r8 built at `0xBF22E8`, buffer `0x1ACEB70`); `FUN_00590498` builds `0x90280964`
  (the OptionInstall queue of the 0x59 command-server family).
- `FUN_00AF7E88` (0xAF region) is the **service vtable builder**: it stores handler pointers
  (`0x4774Dx`, `0x47779x`, `0x477C1x`, `0x47815x`, `0x4775Fx`, `0xAFxxxx`, `0x4777Dx`, ...) into
  slots `+0xD0..+0x13C` of the 0xAF service module object (disasm `0xAF8160..0xAF81D2`).
- The 0x47 router cases (`0x477DCC..0x477E46` `b.w` -> `FUN_0047BA54`; `0x477790` `b.w` ->
  `FUN_0047C474`) call the registered 0x49 handlers (`FUN_004914D8` has direct calls from
  `0x47BB28`/`0x47C49A`; `a6700_refs who 0x4914D8`).
- **`FUN_00465978` is the CA command dispatcher**: 17 callers — 14 of the registered 0x49 handler
  family (`0x4914D8..0x492700`) plus 3 of the 0xAF family (`0xAFC7C4`, `0xAFCA52`, `0xAFCC92`); its
  callees include `CA_Command_Send_A/B` (`0x72FAA0`, `0x72FB56`) and the `0x72Exx` helpers, i.e. it
  posts into queue `0x901502C7`.

### 2.3 The named AP->CP->CA chain (static, `[O]` + `[I]` order)

av-cam front sub-commands (`0x902808C1..C4`, `0x902802CB`) -> CP service vtable (`0xAF7E88`) ->
0x47 router -> registered 0x49 handlers -> `CA_Command_Dispatch 0x465978` -> `CA_Command_Send_A/B`
-> queue `0x901502C7` -> CA task (`FUN_0073225C` board-word diff -> `CA_Notify_Send`, E9777).
`[I]` the first wake on real hardware is one of the five front sub-command relays (or an
OptionInstall request) issued by av-cam.bin during its boot/CA-key init; which exact op fires first
in time is a run question, not a static one — the candidate set is exactly the five named senders.

## 3. Limits and unknowns

- `[U]` which of the five front sub-commands (or the OptionInstall A/B pair) is the **first in time**
  on real hardware — needs an AP-side run gate (av-cam `0x2FB2B0` send or the CP `0x5903FE` recv).
- `[U]` the exact vtable slot -> command-code mapping inside the 0x47 router (the table builder is
  mapped, the per-slot command ids are not yet decoded).
- No new run was made; all findings are static (Ghidra typed decode + `a6700_binsearch`/`a6700_refs`/
  `a6700_disasm`) or reuse identity-matched prior decode (E9216, `cp-unresolved-idx19-20-decode.md`).
- The co-sim consequence stands as recorded in E9777: the AP stage of the co-sim does not reach the
  av-cam relay issue, so the CP CA task is never woken; the CP chain itself needs no model.

## 4. Next boundary

Decide in the emulators checkout whether the AP stage is advanced toward the av-cam relay issue
(the honest route: the AP frontier rows), or record this end-to-end map as the documented
AP/CP contract boundary. Ledger names added: `CA_Command_Dispatch` (`0x465978`),
`Front_Key_Relay_Loop` (`0x5903D4`), `CA_Service_Vtable_Build` (`0xAF7E88`),
`Front_SubCmd1_Handler` (`0xBF21C6`).

## 5. Addendum (same day): sender context is on-demand, not boot init

`[O]` Ghidra `av-cam-a6700.elf` (AArch64 v8A): `FUN_ffffffc0012f9ac8` (contains the sub-command-4
sender at `0x12f9ae4`, size 148, caller_count 0 — a registered handler) is parameter-driven:
`param_1 == 1` clears `0x1b9ef00/02` and `0x1b9eef8`, sets `0x1d26b6c = 3`, then
`FUN_0012f8d40(2,0,7,0x27,0,0)` + `FUN_00102e9f8(0x30,1)`; `param_1 == 0` calls
`FUN_00102ea0c(0x30,0)` + `FUN_0012f8d40(2,0,7,0x28,0,0)`. It is an on-demand front-key/CA op
handler, **not** a boot-init path. The four other construction sites (`0x12f9b78/c00/d18/dc0`)
fall in no analysed Ghidra function range in either `av-cam-a6700.elf` or `-v2.elf`; their contexts
stay `[U]`, and the first-in-time question stays a run/hardware question (§3).