# E9503 - ILCE-6700 CP GPE sync completion opt-in `cp-gpe=sync`: status `+0x14`, W1C `+0x10`/`+0x104`, level INTID `0x7B..0x7E`; the ISR sets event flag `0x4D`, the GPE task finishes the PE and SP init on both units, and the CP goes idle with no GPE flag waiter

Date: 2026-12-02. Scope: one static decode (ISR, SP sync path), one extension of the E9502 device, one private build, a qtest receipt, seven bounded lockstep co-sims (WSL Debian, ext4 run directories). No AP model change, no camera, no USB.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] New value `-machine sony-a6700-cp,cp-gpe=sync`** (= `fifo` + device property `sync=on` on `a6700-cpgpe`). It completes only the two syncs the guest actually sends: the C-FIFO packet `0x48000001, 0x00000001` (PE[0] <- 1; reg 0, count 1, data 1, exact match) sets status bank c bit `0x01000000` (c = C-FIFO index: `+0x0` -> bank 0 `+0x14`, `+0x120` -> bank 1 `+0x108`), and the S-FIFO word `0xD000` sets bank 0 bit `0x10000000`. Completion happens at the drain (1000 ns after the first queued word, [A] E9206). Every other C-FIFO packet and every S-FIFO SP write (`0xB000 | reg << 16 | count - 1` + data) is counted and logged NOT executed; a non-header word is logged as NOT executed and skipped. No PE/SP register value is applied, no pixel is written, no other status bit is produced.
2. **[O static] Registers in `sync` mode:** `+0x14`/`+0x108` read the status banks (writes ignored and logged, read-only [A]); `+0x10`/`+0x104` are write-1-to-clear on bank 0/1 and keep the written value for readback [A]; `+0x0C`/`+0x100` are the enables (storage). IRQ line of bank c = `(status_c & enable_c) != 0`, re-evaluated after each completion and each write to `+0x0C/+0x10/+0x100/+0x104`.
3. **[O static, I] INTID mapping:** unit u, bank c drives INTID `0x7B + 2u + c` = GIC input line `0x5B + 2u + c` (SPI = INTID - 32, as for the CP timer, DMAC, link and JPEG lines). The task that waits in E9502 is unit 0 bank 0 (flag `0x4D`) -> INTID `0x7B` (line 91); unit 1 bank 0 (flag `0x4F`) -> INTID `0x7D` (line 93).
4. **Level [I], active-high [A].** The ISR removes the source itself before it returns (drops the fired enable bits, writes `enable & status` to the clear register), which is the level pattern; the live run shows exactly that order (section 4.2). With an edge configuration the GIC would still see one rising edge per completion.
5. **[O] The flag is set and the GPE task proceeds.** Observer-free 2 s co-sim: unit 0 PE sync completes, INTID `0x7B` goes high, the guest ISR writes `+0x0C <- 0` and `+0x10 <- 0x01000000` (line low). The task then runs 8 SP syncs on unit 0 (each: `+0x10`, `+0x0C <- 0x10000000`, SP write, `0xD000`, line high, ISR W1C, line low), `+0x18 <- 6`, `+0xFC`, `+0x2E0`, `+0x2E4`, then initialises unit 1 the same way (MM init, PE init table, PE sync, 8 SP syncs on INTID `0x7D`), then on both units `+0x2E8 <- 0`, one PE[0] <- 1 without enable (status set, no line, cleared by the next `+0x10` W1C) and one waited PE sync; unit 0 also gets `+0x70 <- 0x3A8D3000`, `+0x74 <- 0x7F`, `+0x80 <- 1` (the CMF ring base, entries, enable of the AP's E9213 naming [I]). Per unit: 266 words accepted, 3 PE-unit sync completions, 8 SP sync completions, 10 line raises, 0 unknown words; no `+0x78` doorbell, no bank-1 status, no overflow [O-neg].
6. **[O] Where the CP goes next:** after the last GPE access (before epoch 510) all four CP vCPUs are in the RTOS idle `wfi` (`PC 0x005E94F8`, `LR 0x005E94F4`) at every sample from epoch 510 to 1944. At epoch 1510 all four GPE flags `0x4D..0x50` have empty wait queues and pattern 0. The GPE task TCB `0x01A6CD2C` has state byte `0x00` (E9502: `0x2A` = flag wait), stale `+0x44 = 0x01A74A88` (flag `0x4F`), `+0x48 = 0x10000000`, `+0x50 = 0x10000000` (its last wait was the unit 1 SP sync and was released), links `+0x00/+0x04 = 0x01A6ACA0` pointing at a queue head that is empty (points to itself), saved SP `0x02B1FEEC`, saved PC `0x005E939C` (dispatcher context restore). **What the task is waiting on now is [U]**: no GPE register is polled, no new UNMAPPED access occurs (the 64 first-seen lines are identical to E9502), and no GPE flag has a waiter. The next CP GPE user (CMF doorbell `+0x78`, draw packets) did not appear within 2 s.
7. **[O] `fifo` and default off are unchanged.** On the new binary `cp-gpe=fifo` (2 s) and default off (0.6 s) are byte-identical to E9502 `gpe` and `off` (CP `runctl.jsonl`, `timebase-samples.jsonl`, AP `uart0.log`, CP `stderr.log` with the run path removed); CP icount 200,280,020 and 299,584,887 at the budget, as in E9502.
8. **[O] AP unchanged within 2 s:** AP `uart0.log` of every `sync` run is byte-identical to the `fifo` run (`55c2192a...`). CP icount at 2 s: 206,456,998 (`sync`) against 200,280,020 (`fifo`).

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; CP address = file offset + `0x108000`; Capstone Thumb for `0x00BD7xxx`, Ghidra `/cpapp-b.bin` (8091) read-only decompiles of `FUN_005E612C` and `FUN_0055A304`; nothing renamed or saved |
| Binary | `~/qemu-a6700-build/bins/cpgpe-sync-e943e155/qemu-system-aarch64`, SHA-256 `e943e155f1a37ce07b7537350f27b981765518d2d44f2864c272bd29696f0b29`; plugins `artifacts/a6700-boot/plugins/cpgpe-sync-e943e155/` (also next to the binary). QEMU 11.1.4, private tree `~/qemu-a6700-build/cpgpe-e9503`, log `~/qemu-a6700-build/build-cpgpe-e9503.log`. `bins/current` not changed |
| Sources in the build | `hw/misc/a6700-cpgpe.c` SHA-256 `2d9bc9ae028d7acc0b2cbea2f95adf8a83d961cafa473d38a7f65ee70b0e48f2`; `hw/arm/sony-a6700-cp.c` SHA-256 `c63c11198fd6d0daf6201acb08b33c8752ebe6423cab8138eff8af00a1582dd6` (working tree with other agents' uncommitted edits, incl. E9465 pull split) |
| Harness | `tools.research.a6700_link_harness`, lockstep, 1 ms quanta, cold; wrapper `artifacts/a6700-boot/analysis/notes/e9503/cosim.sh` (copy of the E9502 wrapper with the `e9503-` run prefix) |
| Observers | `notes/e9502/cpq_sample.py` (HMP `info registers`), `notes/e9503/cpq_tcb.py` (flags + TCB `0x01A6CD2C`), `notes/e9503/cpq_x.py` (HMP `x`), summary `notes/e9503/regs_summary.py`. None sends `stop`, `cont`, a write or a breakpoint |

## 3. Static decode [O static unless labelled]

- **ISR INTID `0x7B` (`0x00BD725C`, Thumb):** `r4 = 0xF550000C`; `r1 = [r4 + 8]` (status `+0x14`), `r5 = [r4]` (enable `+0x0C`); `cbz r1` -> return; `set_flg`-like `blx 0x005DD6B4(0x4D, status)` [I name]; `r6 = enable & status`; if `r6` bit 11: `+0x0C <- enable & ~0x800`; if `r6 & 0x01111000`: `+0x0C <- enable & 0xFEEEEFFF`; `+0x10 <- r6`. `0x00BD72A4` (INTID `0x7C`): base `0xF5500100`, flag `0x4E`, plus bit `0x40000000`. INTNO entries `0x00E8C298 + k*0x1C`: words `0xFFFFFFE1, 1, 1, 0x7B, 0, 0x00BD725D, 0` and `..., 2, 2, 0x7C/0x7D/0x7E, ...`; the `1,1`/`2,2` words are [U] (possibly a target-CPU mask; the E9470 JPEG entries have the same shape).
- **SP sync `FUN_00BD7B42`:** S-FIFO put via `[0x011A75D0 + unit*4]` of `0xB000 | (reg & 0xF) << 16`, then the data word, optional `0xDECAFACE` (`[0x011A75B8 + unit*4]`), then `FUN_00BD7F40(unit, 0x10000000)` — the **bank-0** path (`+0x10`, `+0x0C`, flag `0x4D/0x4F`), not `+0x104/+0x108` — then `FUN_00BD7A12(unit, 0xD000)`, optional terminator, `FUN_00BD7EC6`, `FUN_00BD7F84` (clear the cached enable bit). So the task statement's "S-FIFO sync bit at `+0x108`" does not hold for this library; the model sets it in bank 0.
- **`FUN_00BD7EC6`:** `FUN_00BD7678(unit, 0, 2)` (C-FIFO wait, the E9495 loop site) first, then, if the cached enable minus `0x800` is non-zero, `FUN_00BD75A2` (flag wait) and `FUN_00BD7582` (flag clear).
- `FUN_005E612C` (holder of return address `0x005E625C` on the parked task's stack) is a scheduler path (per-CPU control block `0x01A79E3C[cpu]`, spinlock `0x01ACF0F4`, `FUN_005DC6C0` picks the next task, `FUN_005E9348` switches). `FUN_0055A304` (`0x0055A469` on the stack) is a memory-pool allocator that can block in `tslp_tsk` (`prepare_sleep`, `do_sleep_tmo` strings). Whether those frames are live or stale is [U].

## 4. Runs (WSL, `~/a6700-runs/e9503-*`)

| Run | CP option | Budget | Observer | Verdict | Wall |
| --- | --- | --- | --- | --- | --- |
| `sync` | `cp-gpe=sync` | 2 s | **none** (observer-free) | budget, 1999 epochs | 13.4 s |
| `syncobs` | `cp-gpe=sync` | 2 s | `cpq_sample.py` every 1.0 s | budget | 14.5 s |
| `syncflag` | `cp-gpe=sync` | 2 s | `cpq_tcb.py` at epoch >= 1500 | budget | 13.8 s |
| `syncx` | `cp-gpe=sync` | 2 s | `cpq_x.py` at epoch >= 1500 | budget | 13.8 s |
| `fifo` | `cp-gpe=fifo` | 2 s | none | budget | 13.9 s |
| `off` | default | 0.6 s | none | budget, 599 epochs | 9.9 s |

The four `sync` runs are byte-identical in CP `runctl.jsonl` (`6960694de44f...`), `timebase-samples.jsonl` (`1bdfbfee5075...`), AP `uart0.log` (`55c2192afe2c...`) and CP `stderr.log` with the run path removed (`54ffe866a96c...`): the observers did not change the guest, and the stop claim of item 6 rests on the observer-free `sync` run (E9211). `fifo` and `off` ran in parallel (four QEMU processes).

### 4.1 Identity of `fifo` and default off (new binary against E9502 runs)

| File | E9502 `gpe` / E9503 `fifo` | E9502 `off` / E9503 `off` |
| --- | --- | --- |
| CP `runctl.jsonl` | `d903c641c7d3` / same | `9661c701e91e` / same |
| `timebase-samples.jsonl` | `b5f007b5829f` / same | `456d9312bf48` / same |
| AP `uart0.log` | `55c2192afe2c` / same | `c68758f65932` / same |
| CP `stderr.log`, run path removed | `879c29a10529` / same | `ea1b45f7c66f` / same |

Default off prints no `a6700-cpgpe` line; `fifo` prints the same 307. Outside the `a6700-cpgpe` lines and the one machine banner line, the `sync` CP `stderr.log` equals the E9502 `fifo` log.

### 4.2 GPE traffic with `cp-gpe=sync` (`sync/cp/stderr.log`, 897 `a6700-cpgpe` lines, below the 2048 cap)

First completion on unit 0: `+0x10 <- 0x01000000` (W1C), `+0x0C <- 0x01000000`, three queued words, `cfifo0 PE-unit sync (PE[0] <- 1) complete: status +0x14 |= 0x01000000`, drain summary, `bank 0 INTID 0x7b (GIC input 91) line 1`, then the guest's ISR `+0x0C <- 0x00000000` (line 0) and `+0x10 <- 0x01000000` (W1C, status 0), then the library's own `+0x0C <- 0` and `+0x10 <- 0x01000000` (`FUN_00BD7990` tail). The SP syncs show the same ISR order with bit `0x10000000` (not in the ISR's one-shot mask, so the enable stays until `FUN_00BD7F84` clears it).

### 4.3 Registers and task state (`syncobs`, `syncx`)

Epoch 321: vCPU 1 at `0x00BD7C62` (`R0 = 0xF5510000`, `R2 = 0x48022001`: unit 1 PE init in progress). Epochs 510..1944: all four vCPUs `PC 0x005E94F8`. `syncx` at epoch 1510: the 16 queue heads `0x01A6AC80 + 8k` (k = 0..15) all empty; TCB `0x01A6CD2C` words `01a6aca0 01a6aca0 00e8e34c 00040400 00000000 01a6ac20 02b1feec 005e939c ... 005e3ea4 01a74a88 10000000 00000001 10000000`; flag table entries `0x01A7AA04..0x01A7AA10` -> control blocks `0x01A74A68..0x01A74A98`, all with empty queues and pattern 0.

## 5. Tests

`tests/test_a6700_cpgpe_qtest.py` new `test_sync_completion_status_irq_and_w1c` (qtest `irq_intercept_out /machine/cp-gpe-dev sysbus-irq`): an ordinary packet and an unknown word complete nothing; the PE[0] <- 1 packet sets `+0x14 = 0x01000000` only after the drain and raises IRQ 0; `+0x14` writes are ignored; W1C `+0x10` lowers it; the SP write + `0xD000` sets `0x10000000` and the line follows the enable; unit 1 C-FIFO 1 sets `+0x108` and raises IRQ 3 (INTID `0x7E`), W1C `+0x104` lowers it; log lines. The refusal test now expects `off, fifo, sync`. Result with `QBIN` = the new binary: 4 tests OK (0.47 s).

## 6. Failures and limits

- Two control runs started with `( ... &)` inside a short `wsl -lc` call died with the session before QEMU started (no run directory); rerun with `&` + `wait` in one session. Same cause as E9502 section 7.
- The PE[0] <- 1 write without enable (one per unit) also sets the status bit [A: the hardware sets status independent of the enable]; the guest clears it with the next `+0x10` W1C before enabling, so it never raises a line here.
- Level vs edge and polarity are not measured (GIC `ICFGR` for INTID `0x7B..0x7E` was not read) [U].
- One configuration per question; repeatability only through the four identical `sync` runs and the identical controls.

## 7. Next boundary

The CP GPE init path is complete on both units; the next CP-side wait is not on a GPE flag. Next steps: (a) survey all CP RTOS tasks (TCB array and per-task state byte, wait object at `+0x44`) at a lockstep pause to name the task(s) that are blocked and on what, starting from the GPE task TCB `0x01A6CD2C` (state `0x00`, stale links to the empty head `0x01A6ACA0`); (b) a longer `sync` co-sim to see whether a CMF doorbell (`+0x78`) or a draw packet ever arrives, which would be the next fail-closed boundary of this device (the model does not execute either).

## 8. Commands

```sh
# build and freeze
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/cpgpe-e9503
# -> bins/cpgpe-sync-e943e155/, artifacts/a6700-boot/plugins/cpgpe-sync-e943e155/
Q=~/qemu-a6700-build/bins/cpgpe-sync-e943e155/qemu-system-aarch64
cd ~/a6700-runs/e9503-tools     # cosim.sh, cpq_*.py copied from notes/e9502 and notes/e9503
QBIN=$Q CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=sync" ./cosim.sh sync 2
QBIN=$Q SAMPLE=1 CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=sync" ./cosim.sh syncobs 2   # + cpq_sample.py ~/a6700-runs/e9503-syncobs 1.0
QBIN=$Q SAMPLE=1 CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=sync" ./cosim.sh syncflag 2  # + cpq_tcb.py ~/a6700-runs/e9503-syncflag 1500
QBIN=$Q SAMPLE=1 CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=sync" ./cosim.sh syncx 2     # + cpq_x.py ... 1500 0x01A6AC00:64 0x02B1FE80:64 0x01A6CD2C:32 0x01A7A8D0:4
QBIN=$Q CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=fifo" ./cosim.sh fifo 2 & QBIN=$Q ./cosim.sh off 0.6 & wait
# qtest
A6700_QEMU_TESTS=1 QBIN=$Q $A6400_VENV/bin/python -m unittest tests.test_a6700_cpgpe_qtest -v
```

After the runs `ps` showed no QEMU, harness or observer process of this record.
