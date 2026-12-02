# E9441 - ILCE-6700 M0 LOOKAHEAD PROBE cycles 7 and 8 (diagnostic): the first LDEC job receives 384 bytes and stalls because QEMU's PL330 locks up at `DMAEND` with over-read MFIFO data; dma330.ko's program loads 504 bytes and stores 384, which real hardware completes (the TRM says DMAEND flushes the MFIFO)

Date: 2026-12-02. Scope: two diagnostic cycles (log-only changes, two incremental builds, two ladders, one run each plus one tooling rerun). Labels as in E9429. The zero-sync probe replies are stand-ins, not CP replies. Follows E9440.

## 1. Changes (log only, no behaviour change)

- Cycle 7: `emulators/qemu-a6700/hw/misc/a6700-ldec.c`: one bounded line per decode attempt while a job is not done (`job N progress: inlen, window_writes, dec_i, dec_o, out_cap, chunks_complete`), capped by the device's existing 64-line log budget. Binary `bins/g20-0f2d6d4c` (SHA-256 `0f2d6d4cd3dde2b5d33ff531df545165f6ac5afd381e16b2f6e435aae58ae03a`), ladder `ap-g20`.
- Cycle 8: `emulators/qemu-a6700/patch_pl330_log.py` gains a second step with its own marker (`pl330-args:`, so already patched trees get it): the argument bytes of every `DMAMOV` (`0xbc`) and `DMALP` (`0x20`/`0x22`). Binary `bins/g21-7885e4b9` (SHA-256 `7885e4b9d2aae3510837d7763319e2a3f4339973aedbabc35ad638aa6444a5ac`), ladder `ap-g21`. Options for both: `g20-opts.txt` = `g21-opts.txt` = `g14-opts.txt`. Focused tests 60 OK each.

## 2. Runs [O]

- `zs7-r1` (`--unimp`): stopped on `--fail-on-uart "ALFReD dump"` at guest 50.09 s (the eMMC emergency dump, as in E9440). `a6700-ldec: job 1 progress: inlen 384 window_writes 55 dec_i 0 dec_o 0 out_cap 8192 chunks_complete 0 (not done)`: the LDEC got 384 bytes, the first chunk is still incomplete, and no further input arrived. **Tooling failure:** the runner deletes `unimp.log` unless `--keep-big-logs` (66.6 MB deleted), so the PL330 trace was lost.
- `zs7-r2` (one rerun, reason: the diagnostic log was auto-deleted; same binary, rung and options plus `--keep-big-logs`): identical stop (guest 50.09 s) and LDEC line; `unimp.log.gz` kept. PL330 trace around the job: `DBGINST0 0xa20000` / `DBGINST1 0x1034a718` (DMAGO, program at `0x1034a718`), the exec trace `bc bc bc 04 bc 20 {04 08 38}x2 bc 04 08 bc 08 13(x102) bc 13 34 00`, then **`pl330-reg: FAULT flags 0x80000000 pc 0x1034a750`** (`LOCKUP_ERR` at the `DMAEND`). The driver's retry of the same program faults at once with `flags 0x2 pc 0x0` (`OPERAND_INVALID`, channel still faulted); the eMMC reads (`dma330.ko` too) then time out (`-110`) and the kernel dumps.
- `zs8-r1` (args logging): same stop. The program, decoded: `DMAMOV SAR 0x0e9e8000`, `DMAMOV DAR 0xfc000000`, `DMAMOV CCR 0x00bdc2f7` (src and dst 16 x 8 bytes), `DMALD` (128), `DMALP 2 {DMALD 128, DMAST 128}`, `DMAMOV CCR 0x00b9c2e7` (15 x 8), `DMALD` (120), `DMAST` (120), `DMAMOV CCR 0x009c42f1` (src 16 x 1, dst 8 x 1), `DMAST` (8), `DMAMOV CCR 0x00bc02f1`, `DMAWMB`, `DMASEV`, `DMAEND`.

## 3. Finding

- Loads 128 + 2 x 128 + 120 = **504 bytes**; stores 2 x 128 + 120 + 8 = **384 bytes**, which is exactly the LDEC `inlen` [O]. So every store reached the LDEC; the program's last load is an over-read the program never stores: with the MFIFO ordering, the stores take exactly bytes 0..383 (the transfer length is 384) [I].
- QEMU's `pl330_dmaend` (`hw/dma/pl330.c`) stalls while the channel still owns MFIFO data (`pl330_fifo_has_tag`), and `pl330_exec_channel` turns a stalled executing channel into `LOCKUP_ERR` [O, source]. The ARM DMA-330 TRM defines DMAEND as: after all DMA transfers of the channel are complete the channel stops, and "it also flushes data from the MFIFO" [O, TRM text]. So the lockup is a QEMU model gap, not guest behaviour [I].
- Consequence [I]: the LDEC driver never gets its per-page DMA completion and never sends page 2; the faulted DMAC then fails the eMMC transfers, which ends in the kernel dump of E9440.
- Scanout in all three runs: one all-zero draw, sha256 `34c69899...3b3f`. Frame loop and M0 gates as in E9440 up to the stop.

## 4. Next cycle (E9442)

Opt-in `pl330-dmaend-flush` (machine property, default off): sets the new pl330 device property `x-a6700-dmaend-flush` (added by `emulators/qemu-a6700/patch_pl330_dmaend.py`, run by `install_machine.sh`), with which `DMAEND` still waits for the channel's queued reads and writes and then discards its leftover MFIFO data (TRM). Flag off: the property is never set and QEMU's behaviour is unchanged.

## 5. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g20-0f2d6d4c/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g20.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs7-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g20 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g20-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --unimp --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump"
(zs7-r2: the same plus --keep-big-logs)
QBIN=~/qemu-a6700-build/bins/g21-7885e4b9/qemu-system-aarch64 ... ladder-g21.toml build; a6700_run artifacts/a6700-boot/zs8-r1 ... --snapshot-dir artifacts/a6700-boot/snapshots/ap-g21 ... --unimp --keep-big-logs ...
```

Observer-free (plugin gates and logs only); not repeated beyond the one tooling rerun (owner run-minimization order). Ladder and run overlays deleted after use (disk; receipts kept).
