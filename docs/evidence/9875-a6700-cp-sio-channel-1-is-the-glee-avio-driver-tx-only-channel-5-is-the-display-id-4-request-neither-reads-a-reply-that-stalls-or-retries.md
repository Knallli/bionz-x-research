# E9875 - CP SIO channel 1 is driven by the Glee (AVIO) driver (TX only), channel 5 by the display id-4 request; idle replies cause no timeout, retry or give-up on either

**Date:** 2026-12-12 · **Round:** E9875 · **Type:** static analysis plus offline queries on the existing run `gate-e9873-cold`; no run, no camera. The work was done by a local worker model; this record states which addresses were re-checked by the persister.

Labels: [O] observed (bytes, trace, run data), [I] inferred, [U] unknown.

## Inputs and tools

- Run `gate-e9873-cold` (CP trace `meta.json`: format a6700-trace v2, `"writers": false`, so `a6700-trace writers` has no data), `cpapp-b.bin` (base `0x108000`), tools `a6700_trace mmio --range`, `never-ran`, `a6700_refs who/tree/strings`, `a6700_disasm`, `knowledge_map`. Working note (git-ignored): `artifacts/a6700-boot/analysis/notes/e9875/notes.md` and its `scripts/`.
- Options of that run: `cp-sio-window`, `cp-sio-xfer`; the stand-in peer `cp-sio-peer-bonobo` serves channel 4 only; channels 1 and 5 return the idle fill (all zero) and the transfer model still completes each block and raises the interrupt.
- Re-checked by the persister with `a6700_refs strings` / `who` (names and call sites): `glee_drv_initialize` `0x216FA8` (string `[AVIO][glee_drv]glee_drv_initialize(): Error:0x%x, Line:%d` at `0x21701C`, and its call `bl 0x701EC6` at `0x21704E`), `sys_sio_start` `0x579C28` (string at `0x579C50`), worker `0x57996C` (string `SYS_EVENT_START` at `0x5799A0`). Not re-checked: the callback `0x7020A6` body, `0x731C3C`, `0x731D52` registration, the per-channel record addresses.

## Channel map [O unless marked]

- Window `B = 0xF1005000 + ch*0x1000`, INTID `0x1BC + ch` (444..449). Channel 1 = `0xF1006000` (INTID 445), channel 5 = `0xF100A000` (INTID 449). Start bit `B+0` bit 29 (set at `0xBDBD6C`), length `B+0x0C = (len-1) << 24`, divisor `B+0x14`, interrupt enable `B+0x10` bit 24.
- Shared driver chain: task wrapper per channel (`0xBDC4D4` ch1, `0xBDC520` ch5) -> worker `0x57996C` -> `0xBDC556` (`Sio_Service_StartXfer`, C9468) -> `0x579C28` (`sys_sio_start`) -> block config `0xBDBCB4`, TX copy `0xBDBDFA`/`0xBDBE70`, start `0xBDBD6C`. Completion: ISR `0xBDC364` -> `0xBDC590` -> `0xBDC5E6` (re-issues the next block through `0x579C28` at `0xBDC65E`, or signals the semaphore and tail-calls the per-request callback `[desc+0x3C]`). Request entry `Sio_Service_Handler 0x5795C4`.
- Channel 0: boot messages (entry `0x3E2A40` is the Bonobo send, callback `0xA47BB8` ignores RX/status for the boot message); 3 boot blocks (E9870).
- Channel 1: 3575 blocks started and completed, 0 cancelled; first block len 2, then len 112, divisor 5, about 228.8 us, about 60 blocks/s. Callback `desc+0x3C = 0x7020A6`, registered by `0x701EC6` (`r0 = 0x7020A7` at `0x701FA6`), which is called from `glee_drv_initialize` `0x216FA8` and from `0x6F90DE` [O refs]. Callback ran 3575 times. RX window reads: 0 (the per-channel RX flag `[0x1A68CF5+1]` gates the read off). The callback clamps the status (`>= 5` -> 6) and calls an indirect function; it never looks at RX data. [I] Channel 1 is the Glee (AVIO) chip; its exact function is [U] (strings `[AVIO][GleePower]SetFreq()`, `glee_drv_init`, `[AVIO][glee_reg]GLEE Register:`), and the 112-byte TX payload is not decoded.
- Channel 4: Bonobo (E9873), 378 blocks.
- Channel 5: 3572 blocks (1786 requests x 2 blocks, len 128, divisor 2, about 130.7 us), 0 cancelled. Callback `desc+0x3C = 0x731C3C`, registered by `Display_Id4_SioRequest_Handler 0x731D52` (at `0x731ED8`; also by `0x731466` and `0x731F94`). `0x731D52` ran 1786 times and `0x731C3C` ran 1786 times, once per request. RX window reads: 3572 (once per block completion, gated by `[0x1A68CF5+5] != 0`). [I] Channel 5 is the display id-4 SIO link.
- Never ran: `0xBDC57E` (the start-error path) 0 hits; total blocks 7525 = 3575 + 3572 + 378 = hits of `0x579C28` and `0xBDC5E6`.

## What the firmware does with idle replies [I from O counters]

- Channel 1: the reply is never read, so no mismatch can occur; the firmware keeps sending at about 60 blocks/s; no retry, restart or give-up path runs.
- Channel 5: the reply is read into a buffer and passed on, but the re-arm runs on every completion (1786 of 1786). The compare target of the RX bytes (if any) was not decoded [U]. The E9872 escalation states (5 = 30 timeouts, 6 = more than 5 restarts) are not reached because the interrupt fires for every block and there is no timeout path in the idle case.
- Consequence [I]: building a channel 1 or channel 5 peer model is not justified by a downstream dependency on a reply visible in this run. Whether any other consumer reads the channel 5 RX buffer for a decision is [U].

## Unknowns and limits

1. Exact device function of Glee; 2. whether channel 5 RX bytes are compared and the mismatch action; 3. the periodic poster that sustains about 60 blocks/s (`glee_drv_initialize` runs once; the loop above it was not pinpointed); 4. `0x6129C4` (function `0x61276A`), the boot-time first writer of both descriptor callback fields; 5. that `0x701EC6` hardcodes channel 1 (the channel is implicit in the task and queue); 6. a per-write writer-pc histogram (no `writers.bin`, set `A6700_TRACE_WRITERS=1` in a run to get one). The brief's figure of about 244 blocks per channel is not reproduced: the run shows 3575 and 3572 (244 and 242 were the counts of the shorter `gate-e9871-cold` run).

## Failures and repeatability

No failed receipts beyond the limits above. Repeatable offline from the run `gate-e9873-cold` with the commands in the note; friction: `a6700-linklog` has no built binary and the run spec carries no `ap_args` field (DEV_FRICTION).

## Supersedes

Nothing. Refines INVENTORY C13 (device names for channels 1 and 5) and the E9873 channel statement "ch1 244, ch5 242" (shorter run).

## Next boundary

None required for the display path: the SIO channels complete and re-arm. The open display question is the CP out-select state (record E9877, F31-H35).
