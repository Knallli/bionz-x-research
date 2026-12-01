# E9351 - ILCE-6700 CP: an opt-in `cp-ospi-model` for the OctalSPI CONFIG word at 0xF1054000 passes the idle wait; the boot then stalls on a readback wait at +0x14

> **Superseded in part by E9353 (2026-12-02).** Section 4 said the `+0x90` command wait is for bit 1 set (want 1); the code sets want 0 at 0x161DB8, so it waits for bit 1 to clear. The `+0x14` readback in section 5 is passed by E9353 (plain read-back storage), and the next boundary is the `+0x90` command status (refused, exit 2).

Date: 2026-12-01. Scope: the F25 question after E9350 (the CP polls 0xF1054000 forever). Static decode of the wait chain
(working note: `artifacts/a6700-boot/analysis/notes/f25/2026-12-01_ospi_wait_decode.md`), one opt-in device model at
the CP machine's register block, and one flag-on / flag-off observer-free run pair.

Labels: **[O]** observed (bytes, disassembly, trace lines, receipts); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Identity and inputs

- Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O].
- Source `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` (new `cp-ospi-model` property, default off). Runner `tools/research/a6700_cp_run.py` (new `--cp-ospi-model`, default off). [O]
- Binary that ran the pair: `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-ospi-e9351`, SHA-256 `430b71aa6aac4dd3556687dd18260d6d9df7747d11c454db70a4889110c9c9f6` [O]. Built in the private tree `~/qemu-a6700-build/f25` (QEMU 10.0.0 source, `install_machine.sh`, configured with `--disable-pvg` because the macOS 27 SDK no longer builds the PVG code of the default configure). The default build tree was not used.
- After the runs, the source only changed a comment (`E9352` -> `E9351`). A rebuild gives SHA-256 `010464a4bb3dcbabf2074c40fd98a63ed86da7972d1e5baed6a0f8e7d79ea34e` [O]; the code is unchanged, but the binary hash differs and the new binary was not re-run. The receipts cite `430b71...`.

## 2. The model (opt-in, default off)

- Region `0xF1054000`, 4 KiB, added only with `cp-ospi-model=on`.
- CONFIG `+0x00`: reads return the stored bits with **bit 31 = 1** (controller idle). Writes store every bit except bit 31. [A] No command engine exists, so no command is in flight; the bit is the state of the modelled controller, not a reply to a request.
- Decoded reason for the bit (E9351 static note section 2): `CSPI_WaitForControlerReady` (0x1608F8) polls `+0x00` mask `0x80000000` expected `0x80000000` through TimeoutWaitReg (0x62D520). [O]
- Every other offset is fail-closed: it takes the catch-all path (`UNMAPPED` line, read returns 0, write is dropped). No flash, DMA or indirect data source is modelled. [A]

## 3. Static decode (summary; details in the note)

- `0x62D520` TimeoutWaitReg (reg, mask, expected, want, timeout): 257 reads per round, a delay per round, exit with 0 on match and 4 on timeout. Error string `[AOSPI]: TimeoutWaitReg error %d L%d@%s` at VA 0xF09D49, referenced by the three call sites 0x15FCE6, 0x160920, 0x161DD4. [O]
- `0x62D584` write-then-readback wait: loops until the register equals the value just written. [O]
- The timeout is struct `0x011E3170 +0x2C` = 1,000,000 (from caller `0x156128`). The wait cannot time out within a 200 s run. [O] [I]
- Driver chain: `0x629AF2` -> `0x156128` (OSPI init call with 5, 0x3FFFFF, 1e6) -> `0x161F3C` -> `0x15F854` (init: CONFIG |= 0x41, then bit 0, then CSPI_SetConfig(1) at `0x160230` -> CSPI_WaitForControlerReady). [O]
- ADAM_BOOT: the string is at VA 0xF079CF; no movw/movt or literal-pool reference to it exists in the image. The link to the `E ADAM_BOOT` boot line is **not established**. [O-neg] [U]
- Offsets (E9351 note section 4): `+0x04/+0x08` instruction configs, `+0x10` read capture, `+0x14` device size (written then readback-verified), `+0x18` status read into struct+0x24, `+0x58`, `+0x90`/`+0x94` command control (write arg, write `cmd|1`, wait for bit 1 set). Names of the offsets for `+0x04..+0x20` follow the `set <reg> timeout` strings and the caller chain [I]; the Cadence-style layout is consistent with these offsets [I], not verified.

## 4. Runs (observer-free)

Both runs: `tools.research.a6700_cp_run`, E9342 flag set (loader-exec, pcie-ep respond, cp-timer-irq, dma/aif/f348/zpd/camtdl windows, backup overlay 6C+7B pinned by SHA-256, six preloads), `--no-hmp-sample`, `--mmio-stop off`, `--timeout 200`. No gdbstub, no `-S`, no single-stepping, no HMP, no PC sampling. Both ran at the same time.

| Run | Directory | Flags | Verdict | UART bytes | Trace lines |
| --- | --- | --- | --- | ---: | ---: |
| control | `artifacts/a6700-boot/f25-ospi-off` | off (trace off) | timeout 200 s (killed) | 0 | 0 (64 UNMAPPED lines, cap) |
| model | `artifacts/a6700-boot/f25-ospi-on` | `--cp-ospi-model --mmio-trace` | timeout 200 s (killed) | 0 | 3,292,359 MMIO-TRACE lines (plus 64 UNMAPPED lines) |

## 5. Observations

1. **First difference, UART:** none. The `cp-uart.log` is empty in both runs (as in E9350). The first difference is in the trace and the access sequence. [O]
2. **Flag-on, 0xF1054000 block (guest virtual time from the trace):** at 8.3118 s the driver reads CONFIG (`0x80000000`), writes `0x80000041` (bit 31 dropped by the model), reads twice, and `CSPI_WaitForControlerReady` returns (the poll passes at once). [O] (The control's setup is at 8.0043 s in E9350; the 0.3 s offset is not explained. [U])
3. **Flag-on, next awaited accesses:** `+0x18` read (returns 0, struct+0x24); `+0x58` read-modify-write (`0x1604BE`/`0x1604D8`, both unmapped); `+0x14` write `0x901003` at `0x1605D8`, then the readback wait `0x62D584` polls `+0x14` from PC `0x62D5AC`: **8,953 reads, all value 0**, the same count as E9350's poll. [O] The readback value is the word just written, so a plain read-back register would satisfy this wait. [I]
4. **Flag-off control:** the 64-line UNMAPPED cap is reached before `0xF1054000` is logged (trace off), so its `0xF1054000` poll is only visible through E9350's trace run. No new control-side claim is made. [O-neg]
5. **Next awaited address:** `0xF1054014` (device-size readback, the readback wait at `0x62D5AC` from `0x1605DE`). [O]

## 6. Assumptions, failures, limits

- [A] The IDLE bit is the state of a modelled controller with no command in flight; it is not a decoded reply. The model does not clear it.
- [A] The `+0x14` readback is not modelled; the block is fail-closed there.
- [U] The meaning of `+0x18`, `+0x58` and `+0x90` bit 1 (done or in progress). The command path needs a flash source, which is not declared.
- [U] The ADAM_BOOT anchor. An HMP dump would be needed (not used; E9211 applies).
- Failures: none in the runs. Both reached the 200 s wall bound and the runner returned.
- Repeatability: one pair. The 8.31 s vs 8.00 s start difference is not reproduced.

## 7. Next boundary

1. Model the `+0x14` readback as plain read-back storage for the config words the readback waits check (`+0x04..+0x20`, `+0x58`, `+0xB0`), with the same fail-closed rule for the rest. [I] This is the decoded contract (write equals readback). It is not built yet.
2. The next unmodelled wait is `+0x90` bit 1 (command completion), which needs a command engine and a flash data source. No device model until that producer is decoded (AGENTS section 9).
3. One `--dump-klog` run (HMP dump, per-run go-ahead) to place the 8.31 s access on the `E ADAM_BOOT` line.

## Commands

```text
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-ospi-off <E9342 flags> --no-hmp-sample --mmio-stop off --timeout 200
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-ospi-on <E9342 flags> --cp-ospi-model --mmio-trace --no-hmp-sample --mmio-stop off --timeout 200
```

Claim C985 in `docs/map/sources/qemu-a6700.toml`.
