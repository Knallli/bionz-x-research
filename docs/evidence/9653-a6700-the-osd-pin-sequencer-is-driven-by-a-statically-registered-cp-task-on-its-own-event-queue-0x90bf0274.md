# E9653 - The OSD-pin sequencer is driven by a statically registered CP task on its own event queue 0x90BF0274; the 14-state handshake and the dispatcher chain are decoded

- **Frontier id:** F31 (`docs/a6700-cp/frontier/F31.toml`), row F31-H8 (the remaining [U]: what command/state drives the VDF OSD-pin sequence `0x19C850`/`0x19D37C` on real hardware). Continues E9652 (the hub/OsdPinIF chain) and E9647.
- **Superseded in part by:** none. Narrows the F31-H8 [U]: the driver is a static CP task, not an AP message and not an IRQ; the first external producer of the wake event stays [U].
- **Date:** 2026-12-09. **Scope:** static work only (typed Ghidra on the CP server 8091, read-only; offline byte scans of the pinned image). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write, or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed (a disassembly, a decode, a byte scan); [I] inference; [U] undetermined.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (SHA-256 per the annotation ledger header; Ghidra address = file offset + `0x108000`; the 8091 server uses these addresses directly). All addresses below are Ghidra addresses.

## 0. Verdict

The OSD-pin sequencer chain decoded by E9652 (`0x19D37C` case 6 posts the category-0x1000 pin message to queue `0x9080003B`) is driven by a **statically registered CP task** that blocks on its own event queue `0x90BF0274` and dispatches every received message through a five-step handler whose last step is the OSD-pin dispatcher. The queue is fed mostly by the same module (self-propagating events) plus a few external producers. What fires the *first* external event on real hardware remains [U]; it is not an AP message, not an IRQ handler and not an unmodelled register read.

## 1. The task and its table entry [O]

- Task entry `0x6701B4` (Thumb pointer `0x6701B5`) is referenced exactly once in the image: the task table word at Ghidra `0xE8E3A4` (file `0xD863A4`). The table stride is 40 bytes; the entry reads `{0x006701B5, 0x1D, 0x2000, 0x02B22000, 0, 0, 2, 2, 0, 0}`. Neighbours: `0x670059` (0x57, stack `0x02B20000`), `0x67089D` (0x0A, stack `0x02B24000`), `0x673729` (0x23, stack `0x02B26000`). The stack PA advances by the 0x2000 stack size per entry. The second word (0x1D here) is [U] (task id or priority).
- The entry is a 5-instruction stub (`push {r7,lr}`, `bl 0x66EB18`, `pop`, `b.w 0x66EB24`); the real body is `0x19BEFC` (reached through `0x66EB24`, which loads `&DAT_01FEA460` and branches). Ghidra merges the body into `FUN_006701B4` (size 606).

## 2. Task body `0x19BEFC` (decompiled as `FUN_006701B4`) [O]

1. `FUN_0066EB18` (init), then a string-buffer check against the string `"MainLoop Start"` at `0x19C19C`.
2. `FUN_0066E798(&DAT_01FEA460, 1, 0x14F, 0, buf)` — a message send with command `0x14F` and the `"MainLoop Start"` string. `FUN_0066E798` builds the message (`FUN_0066ED34` buffer setup, `FUN_0066EC12` send) and asserts the stack canary. The subsystem object is the static `DAT_01FEA460`.
3. Loop: block on queue **`0x90BF0274`** via `FUN_001A35D8(obj, 0x90BF0274, buf, -1)` (infinite timeout; a nonzero status is logged with code `0x195` and retried). Message type via `FUN_00677B34`: 1 = drain branch, 2 = process branch.
4. Process branch: payload copy `FUN_006779B2(buf, out, 0x140)`, then dispatch `FUN_0066E848(&DAT_01FEA460, &msg)`. The envelope validator `FUN_0019C594` checks the received word: sentinel `+2 == -0x8000`, error word `+0x1C == 0`, queue id match at `+0x18`/`+0xC` and category match; on mismatch it fills the error tuple `0x16E5A2C..0x16E5A34` and raises via `FUN_0066EB58`.
5. The task never exits the loop (the `do { } while(true)` has no break outside the drain path).

## 3. Dispatcher `FUN_0066E848` and the OSD-pin step [O]

`FUN_0066E848` calls five step handlers in order: `0x19F8E8`, `0x19E9D8`, `0x1A1050`, `0x19DC18`, and last **`0x19C850`** (the OSD-pin dispatcher of E9652).

`FUN_0019C850(obj, msg)` reads the state word `obj+0x10F8`:

- state 2: return (idle).
- state 1: run the five sub-steps `0x19C9A4`, `0x19CCEC`, `0x19D37C`, `0x19D8C4`, `0x19DA4C`; then require the completion window `+0x10FC == 7`, `+0x1100 == 0x11`, `+0x1104 == 0xD`, `+0x1108 == 3`, `+0x110C == 3` (notify code `0x6A`); otherwise fall through to state 2 with notify code 2.
- state 0 (or other): if byte `+0x10BF != 0` or `+0x1128 ∈ {8, 4}`, run the same five sub-steps, set state 1, notify code `0x51`; otherwise notify code `0x56` only.
- Every path ends in `FUN_0019C798(obj, 6, code, ...)`.

`+0x1104 == 0xD` is the terminal state of the sequencer below, so the state-1 check is "the 14-state handshake completed".

## 4. The 14-state sequencer `FUN_0019D37C` [O]

Switch on `obj+0x1104` (states 0..0xD). Each state posts a 0x18-byte category-`0x1000` message via `FUN_0019C1B4(obj, queue, &msg, 0x18)` and validates the counterpart with `FUN_0019C594`/`FUN_0019C6B0`:

| State | Posts to | Notes |
|---|---|---|
| 0 | `0x90590818` | start; sets `+0x1104 = 1` |
| 1 | `0x905A0048` | |
| 2 | (none; `FUN_0066E878` with the cached words `0x16E5AC0..0x16E5ADC`) | |
| 3 | `0x928D0783` | |
| 4 | `0x90590818` | |
| 5 | (none; `FUN_0066E878`) | |
| 6 | **`0x9080003B`** | the OsdPinIF dataflow queue of E9652 (case 6, as recorded there) |
| 7 | `0x90590818` | |
| 8 | (none; `FUN_0066E878`) | |
| 9 | `0x90590818` | |
| 10 | `0x905A0048` | |
| 0xB | (none; `FUN_0066E878`) | |
| 0xC | (none) | |
| 0xD | terminal (falls to the switch end) | |

Queue ids `0x90590818`, `0x90590819`, `0x9059000E` are adjacent in the `0x9059xxxx` family (DevPanel/VDF queues per E9625); [I] the sequencer talks to the same VDF/DevPanel subsystem family. `0x905A0048` has 7 construction sites, `0x928D0783` 11 (including the `0x62DCxx..0x62Exx` family), `0x9080003B` exactly 1 (this sequencer, E9652).

## 5. Producers of queue `0x90BF0274` [O]

A movw/movt pair scan of the whole image (empirical encoding rule validated against three Ghidra-decoded instructions) finds 19 construction sites:

- **Same module (self-propagation):** `0x19C1D4`, `0x19C3FC`, `0x19E8CE`, `0x19F126`, `0x19F346`, `0x66E8F6`, `0x66E990`, `0x66EAC4`, `0x66F134` — all reserve a message slot (`FUN_00677ADA` stores the queue key at `buf+0xC`) and send via `FUN_00677966`; their callers (`FUN_0019DC18`, `FUN_0019DECC`, `FUN_0019F09C`, `FUN_0066F0C0`, `FUN_0066FCA6`, `FUN_0019E9D8`) are the dispatcher steps and their callees. The module wakes itself.
- **External:** `0x4191C8` (5 callers: `0x4194C0`, `0x419544`, `0xAA7660`, `0xAA7694`, `0xAA76CA`), `0x6808B0`/`0x680B18` (via `0x6807DC`, `0x68083C`, `0x680ABE`; they build the message header bytes `[2]`/`[3]` after a `0xBCFBC4` queue lookup), root function `0x8BFE1C`, table-comparison sites `0x348AD8`, `0x34BE28`, `0x44D076` (compare/store against the queue id, not sends), and `0x67B31E` (a `0x559190` register/create with size 4).
- The task-start send `FUN_0066E798(..., 0x14F, ...)` (cmd `0x14F`, `"MainLoop Start"`) is the subsystem's own start notice on object `0x1FEA460`.

[U] Which external producer fires the first wake on real hardware (the candidates above are code-present, not run-observed). The E9652 [O-neg] result stands: none of the producer/init functions ran in the f142-r1 window, and the hub was already initialized and connected before it.

## 6. Consequence for F31-H8

The row's remaining [U] narrows to: the OSD-pin sequence is task-driven on CP-internal events; the missing trigger is an event into `0x90BF0274` from one of the external producers (or the VDF-side pin state machine feeding them), not an AP message, not an IRQ, not an unmodelled register. The next static boundary is the external producers' own callers (`0x4194C0`/`0x419544`/`0xAA76xx`, `0x6807DC`/`0x68083C`/`0x680ABE`, `0x8BFE1C`), then the DevCmdUpdateOsdPin path named in the F31-H8 discriminator.