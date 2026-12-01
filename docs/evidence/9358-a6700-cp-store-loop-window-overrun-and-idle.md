# E9358 - ILCE-6700 CP: the store loop at 0x612980 is a STRD memset whose span is outside the model's DRAM (window table row 1); backing it removes the overrun, and the boot then idles with no UART milestone

Date: 2026-12-02. Scope: the F25 question after E9357: what executes at `0x612980..0x6129CC` (the store loop that E9350 and E9357 recorded). Goal: find the executing code from inside QEMU (log-only), decode the clear's bounds, and continue to the next awaited point while it is inside the OSPI or NB path.

Outcome: the loop is a real memset (`strd`), not a mismatch: my earlier A32 reading of its words as branches was a decoding error. Its destination runs past the model's DRAM (`cp.dram` ends at `0x10000000`), and the CP's own window table row 1 claims `[0, 0x80000000)` as backed. An opt-in `cp-dram-window` backs that span and removes the overrun writes. The boot then idles (all four cores in `wfi`, with periodic wake-ups) from about 19 to 26 s guest, with no UART line and no further OSPI access. The boundary is outside OSPI and NB: the awaited event is not identified.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Identities

| Input / tool | Path | SHA-256 |
| --- | --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O] |
| CP machine source (log-only sampler, `cp-dram-window`) | `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` | committed with this record (see commit) |
| Runner | `tools/research/a6700_cp_run.py` | committed with this record |
| QEMU binary (dram-window build) | `~/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64` | `2eba972788c2...` (the `f25-e9358-dram-on` summary pins it) |

## 2. Method (observer-free; no gdbstub, no HMP, no single-step)

- **Log-only sampler** `cp-pc-sample=on` (default off): a QEMU virtual-clock timer every 0.5 s guest time prints each CPU's PC, LR, SP, r6, the word at `[r6]` and the 16 bytes at PC, read with `cpu_memory_rw_debug` (no state change).
- **QEMU translation log** `-d in_asm,nochain` (QEMU logging, not an observer of the guest state), run for 60 s from the same command line (`f25-e9358-asm`). It gives the instructions QEMU actually translated at each PC.
- **Window table** read from the image at VA `0x00CD0960` (four 0x20-byte records, E9297).

## 3. Findings

1. **[O] The loop is a STRD memset.** `0x612988: a0cc20f8 strdge r2, r3, [ip], #8`; the 16 STRD sites run 204,800 iterations (3,272,000 words). The file and the executed code agree. My earlier note read the word as a branch; that was a decoding error (bits 27..25 are `000`), and it is corrected in the F25 note.
2. **[O] The caller and its window walk.** `0x46DB50: ldr r1,[sp,#0x14]; blx 0x612934`. Before it, a 64-bit walk (`0x46DB1C..0x46DBA8`) over up to four 0x20-byte records finds the record that covers a 64-bit address; the clear's destination comes from that record.
3. **[O] The span is outside the model's DRAM.** The clear covers PA `0x10384B00..0x10FFFFFC` (13,088,000 B), identical in every run. `cp.dram` is `[0, 0x10000000)` (`cp_ram[]`), and `0x10000000..0x1B7FFFFF` is fail-closed.
4. **[O] Window row 1 claims that span.** Row 1 is src `0x8_00000000`, dst `0`, len `0x80000000`, so it names PA `[0, 0x80000000)` as backed. Row 0 maps `0x5_00000000` to `0x80000000` (len `0x80000000`).
5. **[O] Opt-in `cp-dram-window=on` removes the overrun.** It backs `[0x10000000, 0x80000000)` as RAM at overlap priority -1 (so `cp.memcfg2` at `0x1B800000` is kept). The `dram-on` run has zero catch-all writes to `0x10..`; the clear completes in RAM.
6. **[O] Idle after the clear, with or without the window.** From about 19 to 26 s guest all four CPUs sit at `0x5E94F8` (after `wfi` in the secondary-release loop `0x5E94D0..0x5E9508`). In the 150 s `dram-on` run about 295 of 297 samples show that PC; the others are brief wake-ups (CPUs 1 and 3 at `0x602F8C`, `0x602F68`, `0x5F395C`) that return to `wfi`.
7. **[O] No OSPI or NB activity after the controller init.** The last `OSPI-STIG` line is at about 7 s (the RDID sweep). No UART line in any run (`cp-uart.log` 0 bytes).
8. **[O-neg] The NB path is not entered.** No NB request, no `ADAM_READY`, no `CAM_INIT`.

## 4. Runs

| Run dir (`artifacts/a6700-boot/`) | Flags | Wall | Verdict | Notes |
| --- | --- | --- | --- | --- |
| `f25-e9358-pc` | flag-on SPI, `cp-pc-sample` | 100 s | timeout | the first sampler run; idle from about 0.5 s to ~7 s (boot), memset 7.5 to ~19 s, idle after |
| `f25-e9358-pc2-on` | flag-on SPI, `cp-pc-sample` | 80 s | timeout | same shape; memset ends about 22.1 s |
| `f25-e9358-pc2-off` | flag-off SPI, `cp-pc-sample` | 80 s | timeout | control; memset ends about 26.1 s; CONFIG poll 8957 reads as in E9355 |
| `f25-e9358-asm` | flag-on SPI, `-d in_asm,nochain` | 60 s | timeout (QEMU killed) | translation log of the clear: `qemu-in-asm.log` (13.7 MB) |
| `f25-e9358-dram-on` | flag-on SPI, `cp-pc-sample`, `cp-dram-window` | 150 s | timeout | zero catch-all writes to `0x10..`; idle with wake-ups |

All runs had no UART output, and no `ASSERT` or `OSPI-REFUSE` line.

## 5. Limits and open facts

- [U] Why the memset destination starts at `0x10384B00`: the walk's arithmetic and the record it picks are not decoded. The clear's length is `0x10FFFFFC - 0x10384B00 + 4`.
- [U] Whether the real CP has RAM over `[0x10000000, 0x80000000)`. Window row 1 says so; the tomco memcfg says `memcfg1` ends at `0x10000000`. The record does not decide it; the opt-in is an assumption [A] that the window table is the memory map.
- [U] The awaited event of the idle state. Candidate, not decoded: the sequencer `0x1551B4` waits on `rcv_msg(0x92F00954, -1)` (F25 NB note section 2), and a standalone CP runner sends nothing to it [I].
- One run per row. The flag-off control matches the flag-on writes (3,272,000) and the idle state.

## 6. Next boundary

1. Decode the producer of queue `0x92F00954` (its `snd_msg` callers and whether any CP task sends to it at boot). If none exists in the standalone runner, the awaited input is the AP-side request over the link (`cp-link`), and the next run needs the link peer.
2. The opcode-0x65 read at address `0x200` (`0x160D26`) and the indirect read path (`0x162404`) stay open until the boot reaches them.

## Commands

```text
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9358-dram-on <E9355 flags> --preload 0xfe049000=artifacts/a6700-boot/cp-fw/loader_spi.bin --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --cp-pc-sample --mmio-trace --no-hmp-sample --mmio-stop off --max-wall 150
QEMU translation log: the same command with "-d in_asm,nochain -D <run>/qemu-in-asm.log" inserted before "-display", under `timeout 60`.
```

Claim C992 in `docs/map/sources/qemu-a6700.toml`. It corrects the E9350 "memset-like" reading (now a confirmed STRD memset) and the E9357 "not established" for the loop code.
