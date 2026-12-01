# E9350 - ILCE-6700 CP: an opt-in `mmio-trace` logs every catch-all access; one observer-free 200 s run shows a sustained 0xF1054000 poll and a 13 s zero-clear of the unmapped 0x10xxxxxx gap, and no ADAM_BOOT anchor

Date: 2026-12-01. Scope: the F25 question (what the CP is waiting for after `ADAM_BOOT`). The static decode of the OSPI driver had stopped at its ops-table writer. This record adds a runtime observation that does not sample the PC: a logging flag on the CP machine's catch-all region, one trace run and one flag-off control.

Decision: the flag is added (default off, logging only, results unchanged). The trace shows the CP's long-lived poll and a large zero-clear, but the poll's device and producer are not identified and the boot-log anchor is absent. No device model is built; the open question is narrowed, not answered.

Labels: **[O]** observed (trace lines, code, receipts); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and identities

- Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O].
- Overlay `artifacts/a6700-boot/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin`, SHA-256 `3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e` [O] (the pin passed to the runner).
- Preloads (as E9342): `idt_cam.bin` `a418791bdaabde26582ff1ce3e3d2c68beb9282ba7da91d1ec14be73cd3d485b`, `DmmCfg.bin` `c1d7f0aa9032d4db816195985a15749970586a489b36a8ad43c335e54fba65cd`, `rec-table.bin` `752c323149fa7259a9a00c2251f68d313164c645000108f72d78e9ca89d857c8`, `bksb.bin` `933093817ce63fc153225392cd4945cf5abf60be955e612b2bfb22eecae0a534`, `loader_spi.bin` `314d372d0d2b9883c3b9dc04b40389edb3100e6d5ef529633cc427c3d0cab72e`, `MIS.bin` `4cd3e9bc3a0a4aec4793bff77e7ca4dccdba8637212cd632cdc5ecbe550daf98`; machine input `tomco.txt` `02b202a9b4fbf7bdcbe93d032bfe475a21859019a3c02d1766ac133a779650d3` [O].
- Machine source `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, SHA-256 `c129842d9eb80b2b193187e976bc42803e830823a3ed53b219c61edbeb74aed1` (with the new `mmio-trace` property) [O].
- Runner `tools/research/a6700_cp_run.py`, SHA-256 `c9d6885cb3604f97846baf22f747e2c19cf7adc4dc00d37cc39593eb25adcf4e` (with `--mmio-trace`; the E9342 runner hash `0f7d1dcd...` is superseded) [O].
- Binary `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-fbf65970`, SHA-256 `fbf659702baaab9227888015ab59bafa661efb7c6e0261b8961669c0a02706f9`, built with `emulators/qemu-a6700/install_machine.sh` and `ninja` in the QEMU 10.0.0 tree (ninja rc 0; the two machine objects recompiled) [O]. Baseline before the change: `qemu-system-aarch64-e1945e25`, SHA-256 `e1945e2514074e580e4ca58d01d1ddf62c2f42026932f7b17c74dbeb8f80fa5c` [O].

## 2. The flag

- `mmio-trace=on` (QEMU machine property, default off; runner flag `--mmio-trace`). Every catch-all read or write prints one line to stderr: `a6700-cp: MMIO-TRACE t_ns=<QEMU virtual clock ns> op=<read|write> addr=<hex> size=<n> val=<hex> pc=<hex>`. The access then takes the unchanged path: reads return 0, writes are discarded, and `mmio-stop=off` lets the guest continue. A cap of 4,000,000 lines ends logging with one line [O].
- Coverage limit [O]: only addresses that reach the catch-all are logged. Mapped RAM (including `0xD4000000..0xDFFFFFFF`, memcfg "du", mapped as RAM [A]) and mapped device models (for example the `a6700-gpio` block at `0xF101D000`) are not logged.
- Control [O]: with the flag off the runner's `summary.json` lists `mmio_trace: false` and no `MMIO-TRACE` line appears.

## 3. Runs [O]

Both runs use the E9342 machine flags, `--no-hmp-sample` (no HMP socket, no register sampling), `--mmio-stop off`, and `--timeout 200` (wall bound). No gdbstub, no `-S`, no single-stepping, no `--dump-klog`, no `--stop-on-uart` (the CP runner has no such gate). Commands:

```text
./venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25t-on  <E9342 flags> --no-hmp-sample --mmio-stop off --mmio-trace  --timeout 200
./venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25t-off <E9342 flags> --no-hmp-sample --mmio-stop off              --timeout 200
```

| Run | Flag | Runner verdict | Trace lines | Log size |
| --- | --- | --- | ---: | ---: |
| `f25t-on` | `mmio-trace=on` | timeout after 200 s (killed) | 3,292,184 (3,283,045 writes, 9,139 reads) | `stderr.log` 295,852,960 B |
| `f25t-off` | off | timeout after 200 s (killed) | 0 | `stderr.log` 19,603 B |

Control results [O]: both runs have 64 `UNMAPPED` lines, identical in content and order. The non-trace stderr lines are the same multiset (469 lines in each run). The `A6700GICDBG` lines (405 in each run) appear in a different order relative to the `UNMAPPED` lines, which is timing. The trace run advanced 35.2 s of guest virtual time in 200 s of wall time, so the 295 MB log slows the guest by roughly a factor of five; the control's pace was not measured.

The runner's `stop` field is the first `UNMAPPED` write (`0xf3410158`, PC `0x0076ca86`) in both runs. That is the runner's first logged access, not an execution stop.

## 4. Observations (guest virtual time)

Full ordered table: `artifacts/a6700-boot/analysis/notes/f25/2026-12-01_mmio_trace_table.tsv` (899 distinct non-sweep addresses, plus two sweep summary rows). Working note with the method: `artifacts/a6700-boot/analysis/notes/f25/2026-12-01_mmio_trace_cp.md`.

1. **0.381 s to about 0.39 s.** The first catch-all accesses are the AIF/AIC port pages, starting with the E9342 first `UNMAPPED` write `0xF3410158 = 1` from PC `0x76CA86`. [O]
2. **8.0005 s to 8.0009 s.** 13 accesses to `0x13C4F000..0x13C4F00F` (PCs `0x6122C0`, `0x62B16E..0x62B1AC`). The device is not identified. [O] [U]
3. **8.034 s to 8.062 s.** 9,952 writes to `0x11000000..0x1102E5F0`: 4,591 pointer-like values (each value is the next node address, for example `0x1101EF00 -> 0x11022A00 -> 0x11026500`), from PCs `0xB2AADC`, `0xB2AB6E`, `0xB2AB16`, `0xB2AB68`, and 5,361 zeros from PCs `0x612274`, `0x61227C`. [O] [I] (a pointer-chain table is initialised)
4. **8.0043 s to 35.194 s (end of the trace).** 8,957 accesses to `0xF1054000`. Four setup accesses come first, at 8.0043 s to 8.0044 s, from the driver code at `0x15F922..0x15F954` that loads the literal `0xF1054000` (`movw r0,#0x4000; movt r0,#0xf105`): read 0 (PC `0x15F936`), write `0x41` (PC `0x15F93C`, a read-modify-write `orr #0x41`), read 0 (PC `0x15F93E`), write `0x1` (PC `0x15F954`, `orr #1`). The same routine stores `0xF1054000` twice into the struct at `0x011E3170` with `strd` (`0x15F92E`), so `DAT_011E3170` and `DAT_011E3174` both hold `0xF1054000` [O]. The remaining 8,953 accesses are reads, every value `0x0`, all from PC `0x62D53E`. That PC is inside the generic masked-wait routine at `0x62D520` (`ldr r0,[r6]; ands r0,r4; cmp r0,sb`, with `r6` the register address, `r4` the mask and `sb` the expected value). The rate is about 330 reads per virtual second. The wait never sees its expected bits. [O]
5. **8.071 s to 21.267 s.** 3,272,000 zero-value writes to `0x10384B00..0x10FFFFFC`, every one from the loop PCs `0x612988..0x6129C4` (16 PCs, 204,500 iterations each; the `0x612934` region the F25 static note calls memset-like). This is a zero-clear of a 13 MB span inside the machine's unmapped gap `0x10000000..0x1B7FFFFF`. It is the largest share of the trace. [O] [I]
6. **35.197641 s to 35.197746 s (last 0.1 ms).** 15 reads of `0xF101C000`, `0xF101C020`, `0xF101C030` from PCs `0xBDABD8`, `0xBDACA8`, `0xBDAB6E`. These helpers compute `0xF101D000 (+0x20/+0x30) + (r0 << 12)`, so the addresses mean `r0 = 0xFFFFFFFF`, a port index of -1. The trace ends before any loop is established. [O] [I]

## 5. The awaited-register candidate

- The only long-lived poll in the catch-all is observation 4, at `0xF1054000`, for about 27 s of guest time, with the value 0 each time [O].
- The masked-wait routine `0x62D520` has three BL callers in the image (BL/BLX target scan of the whole image): `0x15FCDC`, `0x160916`, `0x161DCA`. They lie in the OSPI/loader driver area that the F25 static note covers, near the `0x161862` write to the OSPI candidate `0xD5010800` [O] [I].
- Two call sites decode fully [O]. `0x160916` takes its register base from `DAT_011E3174` (struct `0x011E3170`, offset +4) and polls that word for mask `0x80000000` with expected value `0x80000000`. `0x161DCA` takes the same base at `+0x90` and polls mask 2 with expected 2; address `0xF1054090` does not appear in the trace [O-neg]. The value of `DAT_011E3174` is now observed as `0xF1054000` (section 4, item 4). The `0x160916` poll (offset 0, mask bit 31) therefore matches the trace [I].
- The third caller, `0x15FCDC`, takes its base from a struct offset that this decode did not resolve; it could also poll offset 0 of `0xF1054000`. The active caller at 8.0 s is [U].
- Not established: the device behind `0xF1054000` (E9234 lists it only as "a different peripheral"); the producer of bit 31 or of the bits the driver sets (0x41, then bit 0); which caller is active. The candidate is therefore not an identified awaited register.

## 6. What this run does not establish

- **No `E ADAM_BOOT` anchor [O-neg].** The boot log is in RAM and reaches the host only through the HMP `pmemsave` dump (`--dump-klog`), which was not used. `cp-uart.log` is empty in this configuration. No access is logged from the sequencer at `0x15401C`, so the trace cannot be placed after the E line. The driver setup at 8.0043 s is not tied to `ADAM_BOOT` [U].
- **No `ADAM_READY`, no BOOT_RDY or INTROM reading, no OSPI register access.** Mapped device models and DRAM are not logged (section 2). The 15 GPIO-range reads at the end are the only pin accesses in the catch-all [O-neg] for the rest.
- **The OSPI base is not confirmed or refuted.** `0xD5010800` lies in the RAM window `0xD4000000..0xDFFFFFFF` in this machine, so this trace cannot show accesses to it [O] [I].
- **The zero-clear of `0x10384B00..0x10FFFFFC`** is recorded as observed. Whether the firmware needs that span to be RAM, and whether the loop is a dependency of the poll, is [U].

## 7. Assumptions and failures

- [A] The QEMU virtual clock (`qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)`) is the guest time reported in the table. Under TCG it advanced 35.2 s in 200 s of wall time with the trace on; the factor is a property of the logging cost, not of the firmware.
- [A] The PC attribution for the Thumb routines (`pc` is `regs[15]`, the instruction that made the access) is exact for direct loads and stores.
- Failures: none in the runs. Both reached the 200 s wall bound and the runner returned 0. The `summary.json` `command` arrays record the full paths and the flags actually used [O].

## 8. Repeatability

One trace run and one control, same binary, same flags. The GIC line order differs between the runs; the other stderr content does not. The 0xF1054000 poll and the zero-clear are one run each; a rerun should reproduce them if the flags and the image are unchanged, but this record does not claim that.

## 9. Next boundary (static first; no model)

1. Identify the active caller of `0x62D520` after the 8.0043 s setup: `0x160916` (offset 0, mask bit 31, matches the trace) or `0x15FCDC` (base not resolved). Static, read-only: decode the struct offset at `0x15FCB0..0x15FCD8`, and the function that owns `0x15F8F0..0x15F95E` (the setup writes) and its caller.
2. Decode the producer of bit 31 for the register at `0xF1054000` (and what `0x41` and bit 0 request). No device model until the producer and its reply semantics are decoded (AGENTS section 9; no canned replies).
4. Find the caller that passes `r0 = -1` into the pin helpers `0xBDABCE` and `0xBDAB64` (the pin object's port from its config key); it may be a config-key gap, not a device fault.
5. Only with a per-run go-ahead: one `--dump-klog` run to anchor observations 1 to 6 to the `E ADAM_BOOT` line (an HMP dump, not a sampler; E9211 applies).

## 10. Commands

- `sh emulators/qemu-a6700/install_machine.sh ~/qemu-a6700-build/qemu-10.0.0`, then `ninja -j<n> qemu-system-aarch64` in `~/qemu-a6700-build/qemu-10.0.0/build` (rc 0). Copy to `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-fbf65970`.
- The two runs above (E9342 flag set, `--no-hmp-sample --mmio-stop off`, `--timeout 200`, `--mmio-trace` on the trace run only).
- Aggregation: `python3 -I artifacts/a6700-boot/analysis/notes/f25/2026-12-01_mmio_trace_agg.py artifacts/a6700-boot/f25t-on/stderr.log <prefix>`.
- Disassembly (Capstone, static): `venv/bin/python -m tools.research.a6700_disasm disasm <image> --space vaddr --base 0x108000 --arch thumb --addr <ADDR> --len <N>` for `0x62D4F0`, `0x62D520`, `0x1608F0`, `0x161D90`, `0xBDAB50`, `0xBDB050`.
- Caller scan: a Thumb BL/BLX target scan of the image (script kept in the session scratchpad, not in the repository).
- Unit tests: `tests/test_a6700_cp_mmio_trace.py` (default command has no trace option; flag appends `mmio-trace=on` last; `mmio-stop` is not changed).
