# E9398 - ILCE-6700 CP (M2/M4): three observer-free config-E runs of 150 s show no data abort; the Adam driver state word `0x010BC9EC` is 5 in all three, so `Adam::Driver::Initialize` fails at gate G2 (BOOT_ERR) and never reaches `ADAM_READY`

Date: 2026-12-01. Scope: milestones M2 and M4, standalone `sony-a6700-cp` (no link, host-time clock, so guest time is about host time and timings stay [U] as in E9372). Measurement only: no static decode beyond naming which E9409 gate a value or PC belongs to. Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

Outcome:
- Q1: the CPU 2 abort at `0x008C1456` (DFAR `0x0295E35C`, E9397 `m2-e`) did **not** recur: 0 of 3 runs, and no other Data or Prefetch Abort either [O-neg].
- Q2: in all three runs the word `0x010BC9EC` reads **5** at guest 150 s. Per the E9409 gate table that is the failure code of G2 (the BOOT_ERR pin check at `0x153ED0..0x153F00`) [I from the static table]. The sampled PCs show no task waiting inside an Adam gate; all four CPUs spend 61 to 99.5 % of the last 30 s in the OS idle `0x005E94F8` [O].
- Q3: the stop state is identical across the three runs (same word, same neighbouring words, same idle PC, same boot-time log tail); only timing-dependent items differ (section 3.3).

## 1. Identities [O]
- QEMU `/Users/simon/qemu-a6700-build/m1/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `fe5095437c411a6c5e2c46ae566b23bf81a19b462aad7527da4f4d1fb25597b4` (read-only, not rebuilt; `summary.json` of each run records the prefix `fe509543`).
- CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; backup `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin` `3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e`; preload `analysis/idt-cam-preload-9315/idt_cam.bin` (`a418791b...`) at `0x9139000`; NOR image `artifacts/tests/a6700-nor-image/nor_flash.bin` (`8c279736...`) [O, same files as E9397 config E].
- Run directories (git-ignored): `artifacts/a6700-boot/m4-q1`, `m4-q2`, `m4-q3`, each with `summary.json`, `qemu.log`, `stderr.log` (PC-SAMPLE lines), `g_010BC.bin` / `g_01A12.bin` / `g_02674.bin` (4 KiB memory windows), `boottime.bin`, `klog.bin`.
- Driver and analysis scripts: `artifacts/a6700-boot/analysis/notes/m4/2026-12-02_run_m4_configE_gate_probe.sh`, `2026-12-02_m4_runs_analyze.py` (git-ignored; shape in section 6).

## 2. Method
Config E exactly as E9397 (the `m2-e2` command set), run through `tools.research.a6700_cp_run` with these differences, all log-only:
- Abort detector: the existing `--trace-int` (`-d int,guest_errors,cpu_reset`, the same flag `m2-e2` used). A Data or Prefetch Abort shows as `Taking exception 4/3 [Data Abort|Prefetch Abort]` in `qemu.log`. No `-d cpu`, no `-dfilter`, no `-d in_asm`, so no per-instruction or per-block logging [O].
- Wait-PC sampler: `--cp-pc-sample --cp-pc-sample-window 115000000000:148000000000` (guest ns; the 1 ms sampler plus the standing 0.5 s ticks). It prints PC, LR, SP and registers per CPU to `stderr.log`; it does not stop or step the guest.
- State read: `--no-hmp-sample --dump-klog --dump-after 150 --dump-mem 0x010BC000:0x1000:g_010BC --dump-mem 0x01A12000:0x1000:g_01A12 --dump-mem 0x02674000:0x1000:g_02674`. The runner opens a private HMP socket only at 150 s wall, runs `pmemsave` for the windows, then `quit`. The VM is not stopped before the read; the read happens once, after the 150 s of execution, so it observes the final state only [O]. The addresses are used as physical addresses, equal to the CP image VA (identity map [A], supported by the data: the word at `0x010BC9EC` is a small code and its neighbours are valid code pointers, section 3.2).
- No gdbstub, no `-S`, no single-stepping, no `--mmio-trace`, no QMP, no icount. `--max-wall 175` backstop. Runs were sequential; my QEMU is the only `m4-q*` process; the other agent's QEMU (`m1fix` binary, slot 1) was not touched.
- Guest time at the read: last sampler tick `t_ns` = 150.518 s (`m4-q1`), 150.003 s (`m4-q2`), 150.506 s (`m4-q3`) [O]. So wall 150 s is guest 150 s here.

## 3. Findings
### 3.1 Q1: abort recurrence [O-neg]
| Run | `Data Abort` | `Prefetch Abort` | `qemu.log` `Taking exception` lines (almost all `[IRQ]`) | runner verdict |
| --- | --- | --- | --- | --- |
| `m4-q1` | 0 | 0 | 111,890 (CPU0 81,349; CPU1 18,529; CPU2 1,141; CPU3 10,871) | exited |
| `m4-q2` | 0 | 0 | 45,698 | exited |
| `m4-q3` | 0 | 0 | 151,999 | exited |
No abort of any kind in 3 x 150 s. The `0x8C1456`/DFAR `0x295E35C` abort of `m2-e` (45 s, `-d cpu` register log) did not reappear. [I] It was either induced by the heavy `cpu` logging (host-timing dependent) or a rare race; 0/3 at 150 s is no proof of absence [U]. The NULL store `0x44C536` is also absent, as in E9397 `m2-e2` (the overlay is in the input set).

### 3.2 Q2: the stop gate and the waiting PC
State words read at 150 s, identical bytes in all three runs [O] (`g_010BC.bin` offset `0x9E0..0x9FF`):
`0x010BC9E0..E7 = 0`, `0x010BC9E8 = 0x016C08EC`, **`0x010BC9EC = 0x00000005`**, `0x010BC9F0 = 0x0000FFFF`, `0x010BC9F4 = 3`, `0x010BC9F8 = 0x016C5B90`, `0x010BC9FC = 0x01A1246E`.
Related words: backup flag byte `0x01A12471 = 1` (E9409 G3 reads it via `0x62C724`); config struct `0x0267475C..0x02674777` all zero (so the E9409 path byte `0x0267475D` is 0, i.e. `default.nab`, and the delay byte `0x0267475C` is 0, i.e. no `ADAM_DELAY`) [O].

Mapping to E9409 (names only, no new decode):
- The state word is 1 at start and 0 only after `ADAM_READY` (`0x1548EC`). A value of 5 is the E9409 G2 failure code "BOOT_ERR asserted" (code 4 would be the BOOT_RDY timeout) [I from the static table]. Which pin read decides it, and what the emulated GPIO returns, is [U] (E9409 G0: the pin identities are not decoded).
- With the state at 5 the later gates are skipped (E9409: `state < 2` condition at `0x1540A2`; "OSPI boot failed" path `0x15479E`; Initialize returns at `0x154786` after printing the end `ADAM_BOOT` line) [I]. `boottime` is consistent: all three runs contain both `2F0 B ADAM_BOOT` and `2F0 E ADAM_BOOT`, followed only by `LC start.` [O].
- Therefore G3 (flag `0x01A12471 = 1`) and everything after it (G4 loader package, G5 OSPI DMA completion `0x153CD0`, G8 LoadFile reply wait `0x1541E0`, G11, G14, G17, G18) were **not** reached and are not the stop gate [I]. The flag value 1 would also fail G3 (code 3) if G2 passed; this is a second blocker behind G2 [I, [U] whether the stock hardware sets it].
- The PC samples (last 30 s, per CPU, share of samples at `0x005E94F8` with LR `0x005E94F4`, the OS idle loop named in E9358/C992):

| CPU | `m4-q1` | `m4-q2` | `m4-q3` |
| --- | --- | --- | --- |
| 0 | 4842/7978 (60.7 %) | 9915/12004 (82.6 %) | 13567/14281 (95.0 %) |
| 1 | 6007/7978 (75.3 %) | 10713/12004 (89.2 %) | 13897/14281 (97.3 %) |
| 2 | 7666/7978 (96.1 %) | 11844/12004 (98.7 %) | 14209/14281 (99.5 %) |
| 3 | 6934/7978 (86.9 %) | 11115/12004 (92.6 %) | 14023/14281 (98.2 %) |

  The remaining samples are the IRQ vector/handler (`0x1281F0`, `0x1282xx`, `0x5E957C`) and short task code at `0x602F68`/`0x602F8C` (LR `0x5F9EEC`/`0x5F9D88`), `0x6252D8`, `0x5F395C` and, once, `0x0BCF3B6` [O]. None of these PCs is an Adam gate address (G2 `0x153ED0..`, G5 `0x153CD0`, G8 `0x1541E0`, G11 `0x15434A`, G17 `0x15466C`); the sequencer task is not sampled blocked in a gate, because a blocked task has no PC of its own [I]. After the failed Initialize the sequencer sits in the receive loop on queue `0x92F00954` (E9409 `0x155328`) [I], whose producers are absent [E9359, U].
- What the stop waits for: nothing in the Adam gates, because G2 already failed. The input that decides G2 is the Adam boot GPIO state (BOOT_ERR must read 1; BOOT_RDY must go nonzero within 100 one-tick polls, E9409 G0/G2), which no declared input provides (E9409 section 5 item 3) [I]. The first missing contract is therefore the GPIO levels of those pins, ahead of the OSPI DMA completion (G5), the AP LoadFile reply (G8) and the Adam status registers (G11, G17).

### 3.3 Q3: repeatability
Identical in all three: no abort, `0x010BC9EC = 5`, the whole `0x010BC9E0..9FF` window, `0x01A12471 = 1`, zero config struct, idle PC `0x5E94F8` dominant on every CPU, `boottime` tail `ADAM_BOOT` end then `LC start.`, 64 distinct UNMAPPED catch-all lines per run.
Differences, all timing-dependent [I]:
- Idle share and IRQ counts (section 3.1/3.2) differ by about 3x between runs.
- `klog` `[ADC_DEBUG] [ADC0] timeout` is 8465 us, 64769 us, 2518 us (and ADC1 3078, 78649, 2784 us); both `pbl_adc_open` return `-7` in each run.
- The `3: pcieif_blog_ready` line sits at boot-time line 33, 35, 41 of the three runs.
- UNMAPPED set: `m4-q2` has two reads at `0xFFFFFC06` and `0xFFFFFC08` (size 2, logged pc 0; a PC sample at the same tick shows CPU 3 at `0x00BCE30C`, LR `0x005F9D88`, `r6 = 0xFFFFFC06`) and lacks the two writes `0xF3510000 (0x1000)` / `0xF3510008 (0x400)` from pc `0x0076D16A/0x0076D164` that `m4-q1` and `m4-q3` have. The first-unmapped stop record therefore reads `0xF3410158` (pc `0x0076CA86`) in q1/q3 and `0xFFFFFC06` in q2 (it is only a record, `mmio-stop off`). The `0xFFFFFC06` pointer is -1018 as a pointer, an error-code-like value dereferenced once; its source is not decoded [U]. It did not change the final state.

## 4. Limits
- The 4 KiB reads happen once at 150 s through the monitor's `pmemsave`; no time series of `0x010BC9EC` exists, so "5 from the start" vs "5 after an earlier value" is [U] (the E9409 rule that the first failing step stores while the word is 1 supports "first error is final" [I]).
- The VA equals PA assumption for `0x010BC9EC` is [A]; the matching pointers in the neighbouring words support it but do not prove it.
- That code 5 is the G2 BOOT_ERR code rests on the E9409 static table, not on a decode in this record [I]. If the table is wrong, the stop is still "Initialize ended with state 5, no later gate observed".
- The detector is `-d int` text; a fault that the CPU model does not take as an exception would not show [U]. Three runs of 150 s only.
- QEMU runs on host time, no lockstep (M1): timing differences between runs are not compared against any real-time contract.

## 5. Failed receipts
None. All three runs completed (runner verdict `exited`, no timeout kill). The stop kinds in `summary.json` are the first unmapped catch-all access, not a failure.

## 6. Commands
```text
# driver (annotated copy in analysis/notes/m4/2026-12-02_run_m4_configE_gate_probe.sh), RD = artifacts/a6700-boot/m4-q1|m4-q2|m4-q3
QBIN=/Users/simon/qemu-a6700-build/m1/qemu-10.0.0/build/qemu-system-aarch64 \
venv/bin/python -m tools.research.a6700_cp_run $RD \
  --backup artifacts/a6700-boot/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin \
  --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window --cp-aif-window2 --cp-aif-family 9 \
  --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5 --mmio-stop off \
  --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window \
  --trace-int --no-hmp-sample --cp-pc-sample --cp-pc-sample-window 115000000000:148000000000 \
  --dump-klog --dump-after 150 --dump-mem 0x010BC000:0x1000:g_010BC --dump-mem 0x01A12000:0x1000:g_01A12 \
  --dump-mem 0x02674000:0x1000:g_02674 --max-wall 175 \
  --preload 0x9a08e00=artifacts/a6700-boot/cp-fw/DmmCfg.bin --preload 0xfe040050=artifacts/a6700-boot/analysis/cp-loader-exec/rec-table.bin \
  --preload 0xfe048800=artifacts/a6700-boot/analysis/cp-loader-exec/bksb.bin --preload 0xfe049000=artifacts/a6700-boot/cp-fw/loader_spi.bin \
  --preload 0xfe080000=artifacts/a6700-boot/cp-fw/MIS.bin --preload 0x9139000=artifacts/a6700-boot/analysis/idt-cam-preload-9315/idt_cam.bin
# (the real driver passes absolute paths)
venv/bin/python -I artifacts/a6700-boot/analysis/notes/m4/2026-12-02_m4_runs_analyze.py artifacts/a6700-boot/m4-qN
```
After each run the runner stopped its QEMU; `ps` showed no `m4-q*` process (verified after run 1 and after runs 2 and 3).

## 7. Next boundary
1. Name the pin reads behind G2 (code 5 vs 4): decode which pin `0x628D10` and the BOOT_ERR read use and what the emulated GPIO returns for them (E9409 G0 pin identities are [U]); then an explicit opt-in contract with every value [A], never a canned success.
2. Behind G2, the flag byte `0x01A12471 = 1` (G3, code 3) is the next blocker; find its writer before modelling G5.
3. Only after G2/G3 pass do the E9409 gates G5 (OSPI DMA completion), G8 (AP LoadFile reply, needs the AP side) and G11/G17 (Adam status registers) become observable with the same probe; re-run this recipe (it is repeatable and cheap) after each contract.
4. Whether `0xFFFFFC06` in `m4-q2` and the `0x8C1456` abort of E9397 share a cause (an out-of-range index or error code used as a pointer) is open [U]; do not chase it before the gate path above.
