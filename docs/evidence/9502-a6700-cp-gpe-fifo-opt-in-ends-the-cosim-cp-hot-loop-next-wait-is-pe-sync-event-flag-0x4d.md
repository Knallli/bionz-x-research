# E9502 - ILCE-6700 CP GPE FIFO opt-in `cp-gpe=fifo`: E9495 confirmed on the live co-sim (R2 = `0xF5500000`), the CP leaves the `0xBD7C3C` wait, and the next wait is the PE-unit sync on RTOS event flag `0x4D` (bit `0x01000000`), fed by GPE ISR INTID `0x7B`

Date: 2026-12-02. Scope: the E9495 confirming probe, one new opt-in device model on `sony-a6700-cp`, one private build, a qtest receipt, five bounded lockstep co-sims (WSL Debian, ext4 run directories) and a static decode of the next wait. No AP model change, no camera, no USB.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] E9495 is confirmed.** In the default co-sim (E9492 `co5` CP option set) CP vCPU 1 is at `PC 0x00BD7C3C`/`0x00BD7C3E` with `R2 = 0xF5500000` (unit 0), `R0 = 0x019CC484` (cache of unit 0, FIFO 0), `R1 = 0`, `R4 = 1`, `LR = 0x00BD7C17` (return address of the `bl 0xBD7678` inside `FUN_00BD7C02`), Thumb, SYS mode, from lockstep epoch 321 (guest 0.321 s) to the end of the run (section 4.1). E9495's alternative "any other R2" did not occur.
2. **[O] New opt-in `-machine sony-a6700-cp,cp-gpe=fifo`** (string property; `off` is the default, any value other than `off`/`fifo` is refused). With it on, device `a6700-cpgpe` maps unit 0 at `0xF5500000` and unit 1 at `0xF5510000`, 4 KiB each, with the E9206 FIFO accounting: read `+0x0` = 64 - (C-FIFO 0 + C-FIFO 1 fill), read `+0x60` = 64 - S-FIFO fill, writes to `+0x0`/`+0x120`/`+0x60` are queued and drained by a `QEMU_CLOCK_VIRTUAL` timer 1000 ns after the first word and logged as `NOT executed, no completion`; every other offset is plain storage. Depth 64 and the 1000 ns drain are **[A]** (E9206). No command is executed, no status or interrupt bit is produced.
3. **[O] With `cp-gpe=fifo` the CP leaves the loop.** The CP library performs the same sequence the AP did under E9206: the MM init writes, 73 C-FIFO packets (219 words, the PE init table plus one), each drained, then the PE-unit sync sequence `+0x10 <- 0x01000000`, `+0x0C <- 0x01000000`, packet `0x48000001, 0x00000001, 0xDECAFACE`. After that there is no further GPE access, no overflow, and no unit 1 access.
4. **[O] Where the CP goes next: all four CP vCPUs are in the RTOS idle `wfi`** (`0x005E94F4`, ARM state; sampled `PC 0x005E94F8`, `LR 0x005E94F4`) from epoch 573 to the end at 2 s. **The waiting task is blocked in the event-flag wait, not in a poll:** flag `0x4D` (GPE unit 0, core 0) has exactly one waiter, TCB `0x01A6CD2C`, with wait pattern `0x01000000`, mode 1 (OR wait) and state byte `0x2A`; the flag pattern is 0. Flags `0x4E`, `0x4F`, `0x50` have no waiter (section 4.3). No new unmapped access occurred: the 64 UNMAPPED first-seen lines are identical to the default run.
5. **[O] Cost.** The CP stops burning instructions: CP icount at guest 0.573 s is 189.6 M with `cp-gpe=fifo` against 286.1 M without; after the wait the CP executes about 7.5 M instructions per guest second (all cores idle). The CP TCG thread used 1.39 s user CPU for 2 guest s with `cp-gpe=fifo`, against 4.80 s for 0.6 guest s without, on the same binary (section 4.4).
6. **[O] Default off is unchanged.** On the new binary without the property the run is byte-identical to the same run on the previous binary `e9490-ff-5eaf870d` (CP `runctl.jsonl`, AP `uart0.log`, lockstep `timebase-samples.jsonl`, CP icount 299,584,887 at 0.6 s; CP `stderr.log` differs only in the run-directory path), no `a6700-cpgpe` line is printed, and vCPU 1 is still in the loop with `R2 = 0xF5500000`.
7. **[O static, I] Next boundary (not faked):** the completion the task waits for is a GPE interrupt. `FUN_00BD7990` (PE-unit sync) -> `FUN_00BD7EC6` -> `FUN_00BD75A2` = `wai_flg(0x4D/0x4F, mask, TWF_ORW)` [I name]; the CP GPE ISRs are INTNO entries INTID `0x7B..0x7E` (handlers `0x00BD725D`, `0x00BD72A5`, `0x00BD72E1`, `0x00BD7329`), each reading enable/status and posting `set_flg(0x4D..0x50, status)` (section 5). To complete the wait the model would have to execute the PE[0] sync and raise status bit `0x01000000` at `+0x14` with INTID `0x7B` asserted; that is a separate opt-in decision and is not implemented.

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (in every run's `cp/summary.json`); Ghidra `/cpapp-b.bin` on 8091, CP address = file offset + `0x108000`, read-only (decompile, `disassemble_bytes` with `dry_run=true`, `read_memory`); nothing renamed, retyped or saved |
| Probe binary | `~/qemu-a6700-build/bins/e9490-ff-5eaf870d/qemu-system-aarch64`, SHA-256 `5eaf870db588116561f73e4264dd935c50a822c1cfa418344f631966343daf2f` (the E9492 binary) |
| New binary | `~/qemu-a6700-build/bins/cpgpe-e79f40af/qemu-system-aarch64`, SHA-256 `e79f40afdb46bd4f41ed8e215f460e6d3b8f1379fe7a3459b519199957e81383`; plugins `artifacts/a6700-boot/plugins/cpgpe-e79f40af/` (also copied next to the binary). Built from QEMU 11.1.4 `~/qemu-a6700-build/src/qemu-11.1.4` in the new private tree `~/qemu-a6700-build/cpgpe-e9502` (new tree: task assignment). `bins/current` not changed |
| Sources in the build | `hw/misc/a6700-cpgpe.c` SHA-256 `214626becce4e2acbfe9fb4cef2ee70a266219959c69e92bcd1e8d447bbc61a1`; `hw/arm/sony-a6700-cp.c` SHA-256 `5a7bf9e974452510fddd6f91a22ff8a05a1d03f46ce59aa71428abaa7de98f57` (working tree at HEAD `7359bc97` plus uncommitted edits of other agents, copied by `install_machine.sh`) |
| Harness | `tools.research.a6700_link_harness`, lockstep, 1 ms quanta, cold boot; wrapper `artifacts/a6700-boot/analysis/notes/e9502/cosim.sh` (the E9492 `co5` option set of `~/a6700-runs/e9490-tools/cosim.sh`; with `SAMPLE=1` it adds a second CP QMP socket) |
| Observers | `notes/e9502/cpq_sample.py` (`query-status` + HMP `info registers` per CPU index); `notes/e9502/cpq_flag.py` (HMP `x` of the flag table and control blocks at one lockstep pause). Neither sends `stop`, `cont`, a write or a breakpoint |

## 3. Implementation

- New file `emulators/qemu-a6700/hw/misc/a6700-cpgpe.c` (sysbus device `a6700-cpgpe`, two MMIO regions, vmstate for snapshots, legacy reset). Stderr log of the first 2048 lines (writes, queued words, drains, overflows); the `+0x0` poll is not logged; everything also goes to `-d unimp`.
- `sony-a6700-cp.c`: one state field `cp_gpe`, one creation block after the `cp-jpeg` block (`object_property_add_child` path `/machine/cp-gpe-dev` for qtest; `sysbus_mmio_map_overlap` priority 1 above the catch-all), `cp_get_gpe`/`cp_set_gpe`, property registration. No other code touched.
- `install_machine.sh`: copy line and one meson line.
- **Not shared with the AP `A6700Gpe` [I]:** that struct and its functions are static to `sony-a6700.c` and carry AP-only execute, draw, SPC, scanout and IRQ state; reuse would need a refactor of the AP file that other agents are editing. The CP device repeats only the AP's default FIFO-only path (about 120 lines). The AP machine is unchanged.

## 4. Runs (WSL, `~/a6700-runs/e9502-*`, one co-sim at a time = 2 QEMU processes)

| Run | Binary | CP option | Budget | Observer | Verdict | Wall |
| --- | --- | --- | --- | --- | --- | --- |
| `probe` | `e9490-ff-5eaf870d` | default | 0.6 s | `cpq_sample.py` every 2 s | budget, 599 epochs | 16.0 s (harness log) |
| `gpe` | `cpgpe-e79f40af` | `cp-gpe=fifo` | 2 s | **none** (observer-free) | budget, 1999 epochs | 14.3 s |
| `gpeobs` | `cpgpe-e79f40af` | `cp-gpe=fifo` | 2 s | `cpq_sample.py` every 1.5 s | budget, 1999 epochs | 14.0 s |
| `gpeflag` | `cpgpe-e79f40af` | `cp-gpe=fifo` | 2 s | `cpq_flag.py` at epoch >= 1500 | budget, 1999 epochs | - |
| `off` | `cpgpe-e79f40af` | default | 0.6 s | `cpq_sample.py` every 2 s | budget, 599 epochs | 9.4 s |

The three `cp-gpe=fifo` runs are byte-identical in CP `runctl.jsonl` (`d903c641...`), `timebase-samples.jsonl` (`b5f007b5...`), AP `uart0.log` (`55c2192a...`) and CP `stderr.log` with the run path replaced (`81e20a73...`) [O]: the observers did not change the guest. The stop claim of section 1 item 4 therefore rests on the observer-free `gpe` run plus identical observer runs (E9211). `probe` and `off` agree the same way (section 1 item 6).

### 4.1 Probe registers (`probe`, CPU index 1, HMP AArch32 view)

Epoch 258: `PC 0x005E94F8` (idle, not yet in the loop). Epochs 321, 384, 447, 510, 573: `R0 019CC484 R1 00000000 R2 F5500000 R3 019CC454 R4 00000001 R12 00000001 SP 02B1FF28 LR 00BD7C17 PC 00BD7C3C` (`00BD7C3E` at epoch 321), `PSR 8000003F` (N, Thumb, SYS). Epoch 321 was sampled in a lockstep pause; the others while running (no stop is sent). The first sample (before the hand-off) still shows the AArch64 loader view.

### 4.2 GPE traffic with `cp-gpe=fifo` (`gpe/cp/stderr.log`, 307 `a6700-cpgpe` lines)

`+0x10 <- 0x79FFDE34`, `+0x104 <- 0x68F01C33` (first writes; values [U], probably uninitialised cache words), then the MM init `+0xC = 0, +0x10 = ~0, +0x100 = 0, +0x104 = ~0, +0x18 = 7, +0x58/+0x70/+0x74/+0x7C/+0x80/+0x84 = 0` (the E9206 table), 73 drains of 3 words each (`0x48020001, 0, 0xDECAFACE`, `0x48022001, 0x00080000, ...`), total 219 words, then `+0x10 <- 0x01000000`, `+0xC <- 0x01000000` and the packet `0x48000001, 0x00000001, 0xDECAFACE`. No overflow, no S-FIFO word, no unit 1 access [O-neg].

### 4.3 Event-flag state (`gpeflag`, epoch 1510, lockstep pause; HMP `x` with CPU index 1)

Flag table entry `0x01A7A8D0 + id*4` (from `FUN_005DDBD4`):

| Flag | Control block | Words 0..3 |
| --- | --- | --- |
| `0x4D` | `0x01A74A68` | `01A6CD2C 01A6CD2C 00E8B5FC 00000000` (wait queue head and tail = one waiter, attribute pointer, pattern 0) |
| `0x4E` | `0x01A74A78` | queue empty (points to itself), pattern 0 |
| `0x4F` | `0x01A74A88` | queue empty, pattern 0 |
| `0x50` | `0x01A74A98` | queue empty, pattern 0 |

Waiter TCB `0x01A6CD2C`: `+0x0C = 0x0004042A` (state byte `0x2A`, which `FUN_005DDBD4` stores when it blocks), `+0x44 = 0x01A74A68` (the flag control block), `+0x48 = 0x01000000` (wait pattern), `+0x4C = 1` (mode). These are the fields `FUN_005DDBD4` writes before it blocks (`iVar7 + 0x48 = waiptn`, `+0x4C = wfmode`, `+0x0C = 0x2A`) [O static].

### 4.4 CPU and instruction counts

| Run | Guest s | CP TCG thread user / sys (s) | CP icount (lockstep sample) |
| --- | --- | --- | --- |
| `probe` (old binary) | 0.6 | 11.30 / 0.19 | 286.08 M at epoch 573; 299.58 M at 0.6 s |
| `off` (new binary) | 0.6 | 4.80 / 0.10 | 299.58 M at 0.6 s |
| `gpe` (new binary) | 2.0 | 1.39 / 0.44 | 189.62 M at epoch 573; 200.28 M at 2 s |

Thread times come from `/proc/<pid>/task/*/stat` sampled once per second (the last sample can be up to 1 s early). The host ran other agents' QEMU processes at the same time, so the wall times and the old/new binary difference (11.30 s against 4.80 s for the same instructions; the new tree also has E9500) are not a controlled comparison [U]. The comparison between `off` and `gpe` is on the same binary.

## 5. Static decode of the next wait [O static unless labelled]

| Function | Role |
| --- | --- |
| `FUN_00BD7990(unit, fifo, reg, data, flags)` | PE register write with sync when `flags` bit 1 is set: for FIFO 0 `FUN_00BD7F40(unit, 0x01000000)` (cache `0x019CC49C[unit] |= bit`, write `+0x10` (clear), `FUN_00BD7582`, write `+0x0C` (enable)), the packet, `FUN_00BD7EC6(unit)` (wait), then clear the bit in the cache and write `+0x0C`, `+0x10`, `FUN_00BD7582`. FIFO 1 uses `+0x100/+0x104` and flag `0x4E/0x50` (`FUN_00BD7592`) |
| `FUN_00BD7B42(unit, reg, data)` | S-FIFO SP register write, then the same pattern with bit `0x10000000` and the `0xD000` sync |
| `FUN_00BD7EC6(unit)` | if the put mode is not 2 and the enabled mask minus `0x800` is non-zero: `FUN_00BD75A2(unit, mask)` then `FUN_00BD7582(unit, mask)` |
| `FUN_00BD75A2(unit, mask)` | `FUN_005DDBD4(unit ? 0x4F : 0x4D, mask, 1, &pattern)`: blocking event-flag wait, OR mode [I name `wai_flg`; the body checks the flag id range, mode bits, the wait queue and blocks the current task] |
| `FUN_00BD7582(unit, bits)` | `(*0x00C12CD4)(unit ? 0x4F : 0x4D, ~bits)` with `[0x00C12CD4] = 0x005DD8FC`: clear the bits [I name `clr_flg`] |
| INTNO entries `0x00E8C298 + k*0x1C` | `+0x0C` INTID `0x7B`, `0x7C`, `0x7D`, `0x7E`, `+0x14` handler `0x00BD725D`, `0x00BD72A5`, `0x00BD72E1`, `0x00BD7329` (same table layout as the JPEG entries of E9470) |
| ISR `0x00BD725C` (INTID `0x7B`) | `r4 = 0xF550000C`; reads status `+0x14` and enable `+0x0C`; if status is non-zero: `blx 0x005DD6B4(0x4D, status)` [I `set_flg`], clears enable bit `0x800` and bits `0x01111000` that fired, writes `enable & status` to `+0x10`. `0x00BD72A4` (INTID `0x7C`): the same with `+0x100/+0x108/+0x104`, flag `0x4E`, plus bit `0x40000000`. `0x00BD72E0`/`0x00BD7328`: unit 1 (`0xF551....`), flags `0x4F`/`0x50` [O bytes; Ghidra decoded this range as ARM, Capstone Thumb used] |

Inference: GPE unit u, core c drives INTID `0x7B + 2u + c` and its ISR posts flag `0x4D + 2u + c`. This is the CP counterpart of the AP's LIRO handlers (E9207), with an event flag instead of an OSAL queue. Whether the line is level and active-high is [U].

## 6. Tests

`tests/test_a6700_cpgpe_qtest.py` (real QEMU, `A6700_QEMU_TESTS=1`, `QBIN` = new binary): free counts and the shared C-FIFO count, S-FIFO count, unit independence, storage, drain after `clock_step 2000`, no status bit at `+0x14`, overflow drop and log, default-off window in the catch-all, unknown value refused. Result: 3 tests OK (0.35 s).

## 7. Failures and limits

- The first build attempt was started detached from a short `wsl` call and died with the session (empty log, no tree); the rerun as a tracked background job built cleanly.
- `cosim.sh` printed a harmless `mv` race message for the AP thread file in one run.
- `+0x10`/`+0x104` are plain storage here, not write-1-to-clear: nothing ever sets a status bit, so the difference is not visible yet. A completion model must make them W1C.
- The AP side was not compared beyond the identity checks above.
- One run per configuration; repeatability is shown only by the three identical `cp-gpe=fifo` runs and the identical `probe`/`off` pair.

## 8. Next boundary

The CP task waits for event flag `0x4D` bit `0x01000000`. The decoded producer is the GPE ISR on INTID `0x7B`, which needs status `+0x14` bit `0x01000000` with enable `+0x0C` set. The natural next opt-in (not done, needs a go-ahead) is the CP counterpart of AP `gpe-execute`: complete exactly the PE[0] <- 1 sync packet, set status `0x01000000` for core 0, make `+0x10`/`+0x104` W1C and drive INTID `0x7B..0x7E` from `(status & enable) != 0`. The S-FIFO SP sync (`0x10000000`, `FUN_00BD7B42`) would follow the same path. What the CP draws with its GPE (and whether any later wait depends on pixels) is [U].

## 9. Commands

```sh
# probe (old binary, default), with the read-only register sampler
cd ~/a6700-runs/e9502-tools
QBIN=~/qemu-a6700-build/bins/e9490-ff-5eaf870d/qemu-system-aarch64 SAMPLE=1 ./cosim.sh probe 0.6   # sampler: python cpq_sample.py ~/a6700-runs/e9502-probe 2
# build and freeze
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/cpgpe-e9502
# -> bins/cpgpe-e79f40af/, artifacts/a6700-boot/plugins/cpgpe-e79f40af/
# observer-free cp-gpe run, then observer runs and the default-off control
Q=~/qemu-a6700-build/bins/cpgpe-e79f40af/qemu-system-aarch64
QBIN=$Q CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=fifo" ./cosim.sh gpe 2
QBIN=$Q SAMPLE=1 CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=fifo" ./cosim.sh gpeobs 2     # + cpq_sample.py ... 1.5
QBIN=$Q SAMPLE=1 CP_MORE="--qemu-arg=-machine --qemu-arg=cp-gpe=fifo" ./cosim.sh gpeflag 2    # + cpq_flag.py ... 1500
QBIN=$Q SAMPLE=1 ./cosim.sh off 0.6                                                           # + cpq_sample.py ... 2
# qtest
A6700_QEMU_TESTS=1 QBIN=$Q $A6400_VENV/bin/python -m unittest tests.test_a6700_cpgpe_qtest -v
```

The `probe` run used the first version of `cosim.sh`, which always added the second QMP socket (the same as `SAMPLE=1` now). After the runs `ps` showed no QEMU, harness or sampler process of this record.
