# E9865 — The CP SIO controller model `cp-sio-xfer` (opt-in), derived from the firmware and the sibling a6400 `cxd90014_sio.c`: two model bugs (interrupt enable is B+0x10 bit 24; the strobe mask erased the start bit 29) were found by two cold runs, which stay as failed receipts

**Date:** 2026-12-12 · **Round:** E9865 · **Type:** static contract derivation + machine model + two cold co-sim runs (failed receipts) · **Repo:** research + emulators commits `c993ec3`, `d7327a5`, `116a8ea`, `453e0d5`

## Question

E9862 named the blocker of F31-H31: the SIO channel semaphore `0x74007F` is held by the unfinished first boot transfer of task `0x9A`, so the missing piece is the CP SIO controller's transfer completion (GIC INTID 444). What is the register contract of the SIO block at `0xF1005000 + ch*0x1000` as far as the firmware shows it, can a completion model be built from it, and does the model release the semaphore in a cold run?

## Inputs and tools (identity)

- Image `cpapp-b.bin`, Ghidra address = file offset + `0x108000`. Static decode through the shared Ghidra CP instance; the full contract is in the round note `artifacts/a6700-boot/analysis/notes/e9865/sio-controller-spec.md` (git-ignored; its corrections section is part of the facts below).
- Sibling reference (independent, same IP family, not vendor truth): emulators `qemu-a6400/qemu-overlay/hw/misc/cxd90014_sio.c` (a5000 lineage; a7c copy has 6 channels) and `qemu-a7c/docs/A7C_BRINGUP.md` 7.9/7.10 (see E9867).
- Machine commits (emulators checkout, not pushed): `c993ec3` (`cp-sio-xfer` + `cp-sio-idle`, default off), `d7327a5` (interrupt gate tests B+0x10 bit 24), `116a8ea` (bits 31/30 write-only strobes, `cp-sio-idle` default 0x00), `453e0d5` (bit 29 kept in the stored B+0x00 word; logs the first 32 B+0 writes per channel).

## Contract derived from the firmware (static)

- [O] Per-block start `0xBDC212`: busy check `0xBDBDAC` (returns -3 if bit 29 set), ack `0xBDBF4E` (B+0 |= bit 31), ack `0xBDBF6E` (B+0 |= bit 30), config `0xBDBCB4`, then start `0xBDBD6C`: B+0 |= `0x20000000` (bit 29). Start is the last write. Stop `0xBDBD8C` clears bit 29. Toggle `0xBDBF8E` sets/clears bit 27 (stop/close path only).
- [O] Channel open writes B+0x10 = `0x01000000` through `0xBDBB40(ch, 1)` (disassembly: `movw r2,#0x5010; movt r2,#0xf100; cmp r1,#0; it ne; movne.w r1,#0x1000000; str r1,[r2,r0]`). Per block `0xBDBCB4` rewrites B+0x04 mode bits 29:28, B+0x0C = (len-1)<<24 and B+0x40; divisor B+0x14/+0x18 from `0xBDBFFA`: div = ceil(47 MHz / (2*Hz)) - 1 (12 MHz gives div 1, 8.25 MHz gives div 2); TX/RX share the 256-byte window B+0x100.. (`0xBDBDFA` TX, `0xBDBEB2` RX).
- [O] ISR for INTID `0x1BC + ch` (444..449): handler `0xBDC364` -> `0xBDC36A`; status `0xBDBDC8`: B+0 bit 25 -> error (-1, bit-30 ack); else bit 29 set -> reads B+4 bit 31 (result 1 or -2) and the ISR calls the stop `0xBDBD8C`; then the bit-31 ack `0xBDBF4E`. The registered callback `0xBDC590` ignores the status and runs `0xBDC5E6` (semaphore release via `0xBDC6C4`). [I] Every interrupt is treated as "block done".
- [O] First boot message `0x3E2A40`, callback `0xA47BB8`: does not read an RX buffer or the status argument, so the idle level does not affect the display chain.
- [O-neg] No post-start poll loop of bit 29 among the four `0xBDBDAC` callers.
- [A] Idle RX level (0x00 default, 0xFF selectable by `cp-sio-idle`), ack bits self-clear, bits per byte (8), bit 27 meaning, B+0x14/+0x18 split. [U] Liro_Start chain to `0x3E2A40`; Bonobo/Piroshki users.

## Model (emulators)

- [O] `cp-sio-xfer` (default off, requires `cp-sio-window`): a write that stores bit 29 as a 0->1 edge on an idle channel starts a block; a timer of `8*len*2*(div+1)/47e6` s ([A] 8 bits/byte; fallback 100 us) completes it, overwrites the first `len` window bytes with the idle level, and raises GIC input `INTID - 32` if B+0x10 bit 24 is set. Bit 31 drops the line; bit 30 clears bit 25; bits 31/30 are write-only strobes (`v & 0x1FFFFFFF`), as in the sibling; the done latch (bit 29) is kept until the ISR's stop. The divisor timing is an extension without an independent source (the sibling completes instantly).
- [O] Alignment with the sibling (spec section "Alignment"): the first draft stored bits 31/30 sticky, dropped the line on either, and cleared bit 25 / B+4 bit 31 at completion; these were changed to the sibling behaviour (commit `116a8ea`). No disagreement with the a6700 firmware was found: the ISR stops the block for every non-error result, so a second start sees 0 -> 1.

## Failed receipt 1: `gate-e9865-sio-cold`

- Run `~/a6700-runs/gate-e9865-sio-cold`; binary `~/qemu-a6700-build/bins/e9865-e9866-sio-xfer-vph-timing-b14390cf` (sha256 prefix `b14390cf`, commit `c993ec3` in it); cold, preset `e9772-head`, `--cp-backup ms-lg`, `--cp-opt cp-sio-window=on --cp-opt cp-sio-xfer=on`, `--epoch 60000`; recipe copied from `gate-e9840-cold-daemon`. Wrapper script only disables the F-224 property pre-check (friction).
- [O] Verdict reached at epoch 60000 (513.3 s wall, skew 0). AP uart 411 lines against 409 in the E9840 baseline, same milestones. Model lines: ch 0 block 1 start at 339331140 ns (len 8, div 1, 5446 ns, B+0 `0xf8000000`, B+4 `0x71000000`, B+0x10 `0x1000000`) and complete at 339336586 ns, then "INTID 444 not raised (B+0x10 bit 0 clear)". Gates: `0xBDC556`/`0x579C28` 1 hit at epoch 332; ISR `0xBDC364`, `0xBDC5E6`, `0xBDC6C4`, `0xA47BB8` 0 hits; `0x731D52` at epoch 5346 and the timeout path `0x731F62` at 10297 (about 4950 epochs later, as before).
- [O] Result: the model completed the block but never raised the interrupt, behaviour identical to the baseline. Cause (model bug 1): the model gated the line on B+0x10 bit 0, the firmware writes bit 24. The note's first reading was [I] from the observed value; the disassembly above confirms it. Fix `d7327a5`.

## Failed receipt 2: `gate-e9865c-sio-cold`

- Run `~/a6700-runs/gate-e9865c-sio-cold`; binary `e9865c-sio-strobes-e2a7ed13` (bit-24 gate and strobe alignment, commits `d7327a5` and `116a8ea`); same recipe, gates extended by `0x557294`, `0xBDBD8C`, `0xBDC590`, `0x730A4E`, `0x7308F8`.
- [O] Verdict reached (514.8 s, skew 0), AP uart 411 lines. SIO counters: ch0..ch5 started 0, completed 0; no block start line. The boot transfer was still issued (`0xBDC556`, `0x579C28` at epoch 332) but the model saw no start. `0x557294` never saw r0 = `0x74007F` (0 of 211231 hits); display chain identical to run 1.
- [O] Cause (model bug 2, found from the code after the run): with bits 31/30 masked as strobes, the mask also erased start bit 29 from the stored B+0x00 word, so the 0 -> 1 edge test never fired. Fix `453e0d5` keeps bit 29 in the stored word and logs the first 32 B+0 writes per channel. The first note's reading ("start requires bit 29 but the write also carries strobe bits") is [I] that the code check confirmed.

## Result of the fixes

The fixed model is exercised in the E9870 cold run (see E9870): the B+0 write sequence for the first block is `0x80000000` ack, `0x40000000` ack, `0x18000000`, `0x98000000` ack, `0x58000000` ack, `0x38000000` start; three blocks on channel 0 complete, INTID 444 is raised, and `0x74007F` is signalled three times.

## Assumptions

- [A] Idle level, ack self-clear, bits per byte, divisor-derived duration (see above). [A] CP GIC accepts SPI index 412..417 (INTID 444..449); not verified in code, but INTID 444 was raised and the ISR ran in the E9870 run.

## Failures and gaps

- Two cold runs (about 17 minutes of wall time) were lost to model bugs. A hand trace of the firmware's own write sequence (B+0x10 = `0x01000000`; the first B+0 start word) before the first run would have shown both. Recorded as friction.
- Both runs needed `gate_run_wrap.py` (F-224 false alarm on `cp-vph-pnl-frame`); neither recorded a trace.
- No `=off` control and no repeat of either run; no observer-free control was needed (no gdb).

## Repeatability

Same recipe and binaries as named above. The failed receipts are expected to reproduce structurally (no INTID 444 in run 1, no block start in run 2).

## Next boundary

Run the corrected model on a cold boot (done in E9870) and judge the display chain only from the point where the CP survives the boot transfer.
