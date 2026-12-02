# E9397 - ILCE-6700 CP M2: the ~17 s CPU 2 abort is the deliberate NULL store of `FUN_0044C4D0` after Backup item 0xFA006C fails the window table at 0x00CD0960

Date: 2026-12-01. Scope: milestone M2 (audit HELLO), following E9372. Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation. Standalone `sony-a6700-cp`, no link, host-time clock (guest time is host time here, so timings are [U] as in E9372).

Outcome: the abort PC is `0x0044C536` (Thumb `str r1, [r0]` with `r0 = 0`, `r1 = 0x400`), inside `FUN_0044C4D0`. It is not a memcpy and not a table read: it is the firmware's own error idiom after a lookup of a 64-bit address (Backup item `0x00FA006C`) in a four-row window table at `0x00CD0960` finds no row. The missing input is the Backup item 0x6C payload (supplied by the caminit overlay), not the `idt_cam.bin` preload.

## 1. Identities [O]
- QEMU `/Users/simon/qemu-a6700-build/m1/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `fe5095437c411a6c5e2c46ae566b23bf81a19b462aad7527da4f4d1fb25597b4` (HEAD `834d4ec2` build, used read-only, not rebuilt).
- CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, base `0x108000`.
- Backups: `analysis/cp-preload-smoke/Backup-mapB.bin` (`dd907143...`, no item 0x6C/0x7B overlay) and `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin` (`3b6c1c4d...`). Preload `analysis/idt-cam-preload-9315/idt_cam.bin` (`a418791b...`) at `0x9139000`. NOR image `artifacts/tests/a6700-nor-image/nor_flash.bin` (`8c279736...`).
- Run directories (all `artifacts/a6700-boot/m2-*`, git-ignored): `m2-d`, `m2-d2` (failed receipts, see section 5), `m2-d3` (config D + PC sampler), `m2-d4`..`m2-d6` (failed gdb attempts), `m2-d7` (config D + exception-stub register log), `m2-e`, `m2-e2`, `m2-g`, `m2-h` (controls).

## 2. Method
Common base (the E9358 set of f25b-D/E): `--mmio-stop off --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window --cp-aif-window2 --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-ospi-model --cp-ospi-flash <nor_flash.bin> --cp-dram-window --trace-int --no-hmp-sample`, preloads `0x9a08e00=cp-fw/DmmCfg.bin`, `0xfe040050=analysis/cp-loader-exec/rec-table.bin`, `0xfe048800=.../bksb.bin`, `0xfe049000=cp-fw/loader_spi.bin`, `0xfe080000=cp-fw/MIS.bin`. Config D: `--backup Backup-mapB.bin --cp-tdlaif-ports 1 --cp-camtdl-ports 1`. Config E (complete inputs): `--backup Backup-caminit-overlay-6c7b-mapB.bin --cp-tdlaif-ports 3 --cp-camtdl-ports 5 --preload 0x9139000=idt_cam.bin`.
- `m2-d3`: `... --cp-pc-sample --cp-pc-sample-window 15000000000:18000000000 --max-wall 100` (driver `run_m2.sh` in the session scratchpad; it wraps `venv/bin/python -m tools.research.a6700_cp_run <rundir> ...` with `QBIN` set).
- `m2-d7`, `m2-e`, `m2-g`, `m2-h`: the same plus `--max-wall 40|45 --qemu-arg=-dfilter --qemu-arg=0x1282f0..0x1282ff --qemu-arg=-d --qemu-arg=int,guest_errors,cpu_reset,cpu`. This is a log-only tap: QEMU prints the full register file each time a translation block starting in the range `0x1282f0..0x1282ff` (the firmware's data-abort vector stub, section 3) is entered. No gdbstub, no stepping, no HMP. It adds log I/O, so it is an observer of timing only.
- `m2-e2`: config E with `--max-wall 60`, without the `cpu` logging and the dfilter.

## 3. Findings
### 3.1 The abort [O]
Config D (`m2-d3`, `m2-d7`, `m2-g`): exactly one `Taking exception 4 [Data Abort] on CPU 2`, ESR `0x25` (`0x9600007f`), DFSR `0x807`, DFAR `0x0`. Register dump at stub entry (`m2-d7`, repeated identically in `m2-g`):
`R00=0 R01=0x400 R02=0x0044C544 R03=3 R04=0 R05=0xFE800000 R06=0xFFFFFFFF R07=0x02C49EE8 R08=0x0196F0E0 R09=0 R10=0x92A2482F R11=0x00F00000 R12=0 R13=0x01B13000 R14=0x0044C53E R15=0x001282F0`.
`R14 = lr_abt = fault PC + 8` gives fault PC `0x0044C536` [I, ARM data-abort return rule; the instruction at that address matches r0/r1 exactly [O]]. The 1 ms sampler (`m2-d3`, 6164 samples, 1426 of them CPU 2 in the idle poll `0x1521FC`) does not catch the abort itself, because the handler and the following code run within one tick; it does show CPU 2 repeatedly inside the lookup loop `0x005FB418..0x005FB46C` (a different function, with `r6 = 0x00E8A834`, nonzero) in the window 15 to 18 s. That loop is not the faulting code [O]; the memcpy attribution of E9368 is refuted for this abort and so is the `0x5FB430` hint of E9372 section 4.

### 3.2 Static decode [O], offline Capstone and Ghidra MCP `ghidra-cp` (port 8091, program `/cpapp-b.bin`) both worked
`FUN_0044C4D0` (called by `FUN_00AC4DE0`, entry `0x44C4D0`, Thumb):
- `movs r0,#0x6c; movt r0,#0xfa; bl 0xBCCEDA` = `FUN_00BCCEDA(0x00FA006C)`: Backup item lookup (module `0xFA`, item `0x6C`), returns 8 payload bytes as a 64-bit value, or `0` when the item is absent or not size 8.
- The value `V` (`r1:r0`) is compared against four 32-byte rows at `0x00CD0960`: row start u64 at `+0`, destination u64 at `+8`, length u64 at `+0x18`. Static rows from `cpapp-b.bin`: row0 start `0x5_00000000` -> `0x80000000` len `0x7E000000`; row1 start `0x8_00000000` -> `0` len `0x80000000`; row2 start `0xFE000000` len `0x500000`; row3 start `0xFE800000` len `0x500000`.
- A hit computes `V - start + dst`; if the high word is 0 it calls `FUN_005F278C(low)` and stores the result at `param_1 + 4`, then writes `0x400` through it.
- No row hit (loop exits after 4 rows): `FUN_001531A0(lo, hi, "Initialize", 3)` (log) then `r0 = 0; str r1, [r0]` with `r1 = 0x400` at `0x44C52C..0x44C536`. A deliberate NULL store [I]. Register evidence: `R02 = 0x44C544` = the string "Initialize", `R03 = 3` (the log level argument), `R05 = 0xFE800000` = row3 start (the last row tested), `R00 = 0`, `R01 = 0x400`.
This matches the NULL-store reading already in E9297/E9312 (`check` for item 0x6C names the consumer `FUN_0044C4D0`).

### 3.3 Input source [I from O]
`V` is Backup item `0x00FA006C`. Backup-mapB carries the all-ones sentinel for it [O: `venv/bin/python -m tools.research.a6700_cp_backup_overlay check <backup>` on both files: mapB item 0xFA6C payload `ff*8`, V=0xffffffffffffffff, "window: none -> FUN_0044C4D0 takes the NULL path (str r1,[r0]) at 0x0044C536"; overlay payload `00 00 00 00 05 00 00 00`, V=0x5_00000000, window 0]; the all-ones value is in no window row and matches `R06 = 0xFFFFFFFF` in the dump. The idt_cam preload is not involved in this abort: config G (mapB plus preload) aborts at the identical PC with identical registers [O]; config H (overlay, no preload) shows no abort in 45 s [O-neg, wall-limited; E9372 H aborted within 60-70 s, so a later, different abort is possible and is not decoded here, [U]].
This refines C1010 ("either input missing"): for the ~17 s abort only the item 0x6C overlay matters [O + I]; the idt_cam preload governs the next gate (item 0x7B / `IdtTopCheckSaVersion`, E9315).

### 3.4 Control, complete inputs [O]
- `m2-e2` (config E, no cpu log): 0 Data Aborts in 60 s. `m2-h`: 0 in 45 s.
- `m2-e` (config E with the `cpu` register log): one Data Abort on CPU 2 that is NOT the NULL store: ESR `0x25/0x9600003f`, DFSR `0x5`, DFAR `0x0295E35C`, `R14 = 0x008C145E` so fault PC `0x008C1456` (Thumb `ldm.w r1,{r2,r3,ip,lr}` in a 16-byte-row table accessor: `r1 = 0xD7390C + [struct+8]*16`; the index word is about `0x1EEAA5`, out of range). `R00=0x02C49EC0 R01=0x0295E35C R12=0x017BD3B4`. It did not recur in `m2-e2` without log I/O, so it is host-timing dependent or log-induced [U]; it is a second abort candidate for the next run (index source unknown, [U]).
- Therefore "no abort with complete inputs" (E9372, runs E/F) holds for the NULL store; it is not a proof of an abort-free boot (see `m2-e`).

## 4. Limits
- Guest time of the abort is not measured: the sampler does not catch it and `qemu.log` has no timestamps; "about 17 s" is from E9368/E9372 [U]. `m2-d3` is observer-free apart from `--trace-int` and the log-only sampler; it is not a stop claim.
- The fault PC is derived from `lr_abt`, which the log prints at the vector stub; no gdb was used.
- The static `check` is a resolver on the file, not proof of the runtime item lookup value (`FUN_00BCCEDA` returned value not read at runtime); the register dump is consistent with it.
- Timing claims stay [U] (host clock; no lockstep, M1).

## 5. Failed receipts (kept)
- `m2-d`: NOR image given as a relative path, QEMU could not open it (no guest ran). `m2-d2`: ran with `--mmio-stop` on (default) and stopped at the first UNMAPPED write `0xF3A2F804` pc `0x54017C` before the abort. Both superseded by `m2-d3`.
- `m2-d4`..`m2-d6`: gdbstub attempt (breakpoint `0x1282F4`) stopped repeatedly at `0xFE04CCD8` in the AArch64 loader and never reached the CP application; abandoned (gdb diverts a debug exception in the loader). Replaced by the log-only dfilter tap.

## 6. Repeatability
`m2-d3`, `m2-d7`, `m2-g` (three runs, one with a different preload set) give one NULL-store abort each with identical registers in `m2-d7`/`m2-g` (compare `m2-d3`'s DFSR/DFAR/ESR). Control `m2-e2` and `m2-h` give none; `m2-e` gave the second abort once.

## 7. Next boundary
1. Read the runtime return of `FUN_00BCCEDA(0xFA006C)` (breakpoint-free: `--cp-pc-sample-probe` or the dfilter tap on `0x44C4EE`) to close the static-vs-runtime gap.
2. Decode the `0x8C1456` accessor's caller and the source of the index word at `struct+8` (config E, `m2-e` recipe), then decide whether the `m2-e` abort recurs under `--timebase lockstep` (M1) [U].
3. Run config H beyond 70 s with the same dfilter tap to decode the later (item 0x7B) abort named in E9372.
4. Start M3/M4 reruns from config E (complete inputs) as NEXT_SESSION says.
