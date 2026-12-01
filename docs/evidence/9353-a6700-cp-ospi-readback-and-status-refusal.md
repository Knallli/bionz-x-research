# E9353 - ILCE-6700 CP: OSPI read-back words are plain storage; the boot stops at the undecoded command status `+0x90` (refusal)

Date: 2026-12-02. Scope: the F25 loop after E9351 (CONFIG idle model). Goal: decode the next awaited OSPI contract, extend the opt-in `cp-ospi-model`, run flag-on and flag-off with observer-free gates, and stop at the next real boundary.

> **Partly superseded by E9355 (2026-12-02).** The label `Adam_ExecStigCmd 0x161D90` is a mid-function block; the probable executor entry is 0x161C8C, and the wrapper and opcode source are in E9355. The refusal at +0x90 and the flag-off control are reproduced there.

Labels: **[O]** observed (bytes, disassembly, trace lines, receipts); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Identity and inputs

- Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O].
- Source `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` SHA-256 `d7a44d89927e08ad6b3938942c903ef157b28b592975adfb47c0a981a016a4ee` [O]; runner `tools/research/a6700_cp_run.py` SHA-256 `406260c1062216c6283e6413590836cb7b5a4e863409e949d3e436cff25e4805` [O].
- QEMU binary `qemu-system-aarch64` in the private tree `~/qemu-a6700-build/f25`, SHA-256 `8a56f9e7140e6dfc4c4f2124bd0486e620e399294e926fd99138b2e76815a82c` [O]. Built from `sony-a6700-cp.c` (above) and the HEAD `sony-a6700.c`. The working-tree `sony-a6700.c` was not used: it carries uncommitted work of another agent, and the CP runs do not touch the AP machine.
- Flag set: the E9351 set (loader-exec, pcie-ep respond, cp-timer-irq, dma/aif/f348/zpd/camtdl windows, backup overlay 6C+7B pinned by SHA-256 `3b6c1c4d...`, six preloads), with `--cp-ospi-model` for the flag-on pass.

## 2. Gates for the CP runner (tool change)

`tools/research/a6700_cp_run.py` gains the early-exit gates of `a6700_run`:
- `--stop-on-uart REGEX`, `--fail-on-uart REGEX` (repeatable), `--stall-after S`, and `--max-wall S` (alias of the old `--timeout`, same dest so existing callers work).
- The rules are `StopRules` and `LineTail` imported from `tools/research/a6700_run.py`, not copied. The runner reads `cp-uart.log` every 0.5 s while a gate is armed. A final drain after QEMU exits still counts a marker.
- Verdicts: `success-marker`, `fail-marker`, `stall`, `log-cap`, `timeout`, and `ospi-refuse` (new; set when the runner finds an `OSPI-REFUSE` line in stderr). `summary.json` gains `gates` and `ospi_refuse`.
- Caveat [O]: `cp-uart.log` has been empty in every receipt (E9350, E9351, E9353). A UART gate cannot fire and `--stall-after` is a wall gate, not a claim that the guest is stalled. Both runs below ended on that wall gate or on the refusal, not on a UART marker.
- The `--stall-kill` option named in older docs does not exist in this runner. Docs are corrected in this change.
- Tests: `tests.test_a6700_cp_*` (132), `tests.test_a6700_gates`, `tests.test_a6700_run`, all pass. No new test: the gate logic is the already tested `StopRules`.

## 3. Decode (offline, Capstone) [O] [I]

Full chain and offsets: `artifacts/a6700-boot/analysis/notes/f25/2026-12-02_f25_readback_and_status_wait.md`.

**a. Read-back waits.** `0x62D584` (write, then poll until the same word reads back) has 10 call sites in CSPI_SetConfig (0x160230). The offsets: +0x10, +0x04, +0x20, +0x08 (two sites), +0x58 (RMW), +0x14, +0x38, +0x00 (CONFIG RMW), and one site at 0x160712 that stays unresolved [U].

**b. Command control +0x90 (`Adam_ExecStigCmd`, 0x161D90).** Writes the command word to +0x90, then `cmd|1` (bit 0 start), then `TimeoutWaitReg(&+0x90, mask 2, expected 2, want 0)` at 0x161DCA: wait for bit 1 to CLEAR. The trace agrees (one read, 0). **Correction to E9351 section 4, which said "want 1":** the code sets `r3 = 0` at 0x161DB8. The result is read from +0xA0/+0xA4 (0x161DF6..0x161E06).

- Command word `0x05800600` (start `0x05800601`): opcode 0x05 in bits 31:24 [I], JEDEC RDSR in the Cadence-style STIG layout. The layout is not verified [U].
- Producer: the flash device behind the OSPI. No flash identity or status-register content is in any declared input [U].

**c. PHY init (`CSPI_PHY_Init`, 0x15FC88).** RMW of +0xB8 and +0xB4, then `TimeoutWaitReg(&+0xBC, mask 0x8000, expected 0x8000, want 1)` at 0x15FCDC: wait for PHY ready. No other code reads +0xBC [O]. Producer: hardware PHY, not decoded [U].

## 4. Model change (opt-in, default off)

`cp-ospi-model=on` (E9351) now also does:
- **Plain read-back storage** for +0x04, +0x08, +0x10, +0x14, +0x20, +0x38, +0x58 (the readback-verified words of section 3a) [A: stored as written; no status meaning].
- **Refusal** for an undecoded read of the polled status words +0x90 and +0xBC: the run ends with exit 2 and an `OSPI-REFUSE` line, instead of the catch-all zero. This is the decision of AGENTS section 3 ("refusal is a stop, not a guess").
- Other undecoded offsets keep the E9351 catch-all (read 0, write dropped).

## 5. Runs (observer-free, `--no-hmp-sample --mmio-stop off --mmio-trace`, gates `--stall-after 60 --max-wall 200`)

| Run | Directory | Binary | Verdict | Head |
| --- | --- | --- | --- | --- |
| flag-on, refusal build | `artifacts/a6700-boot/f25-e9353-on` | `8a56f9e7...` | `ospi-refuse`, exit 2, 8.19 s guest | refused read of **+0x90** at PC 0x62D53E (called from the STIG wait at 0x161DCA) |
| flag-off control | `artifacts/a6700-boot/f25-e9353-off` | `8a56f9e7...` | stall (60 s wall, no UART) | CONFIG idle poll, PC 0x62D53E, 8,953 reads of 0 |
| flag-on, zero-fill diagnostic (before the refusal) | `artifacts/a6700-boot/f25-e9352-on` | `23407c29...` | stall (60 s wall) | silent zero passed +0x90; PHY poll on +0xBC, 8,953 reads of 0 |

Earlier pre-relabel runs `f25-e9352-on-r2` (binary `3023e467...`) and `f25-e9352-off-r2` reproduce the same heads. Those run directories keep the old label.

## 6. Observations

1. **Read-back [O]:** the flag-on run passes all 10 readback waits. `2026-12-02_readback_check.py` gives match 10, mismatch 0. The E9351 boundary (8,953 polls at +0x14) is gone.
2. **Next awaited, flag-on refusal [O]:** the first undecoded polled read is +0x90 (bit 1, command in progress) at 8.19 s guest, right after the start write `0x5800601` at 0x161DC0. This is the same boundary E9351 named as "command completion".
3. **Silent pass in the zero-fill run [O]:** before this change, the catch-all zero passed the +0x90 clear-wait. The boot then reached the PHY wait (+0xBC) at 8.0022 s. That is a catch-all artifact, not a model result, and it is why the refusal was added.
4. **Control [O]:** with the flag off, the boot stops on the CONFIG idle poll (8,953 reads of 0 at 0x62D53E), as in E9351.
5. **Access table [O]:** `2026-12-02_ospi_access_table_on_refuse.tsv` lists every OSPI offset accessed before the refusal (count, first value, PCs).

## 7. Assumptions, failures, limits

- [A] Plain storage for the readback words. Their status meaning is not decoded.
- [A] The refusal ends the run; the model does not answer the +0x90 read.
- [U] Opcode 0x05 meaning and the Cadence offset names. These come from the strings and the caller chain only.
- [U] The +0x160712 readback site. Its `r1` comes from an earlier case entry.
- [U] The +0x18 status read still returns the catch-all zero silently. Its value goes to struct+0x24 and its meaning is open. The control and flag-on runs both pass it.
- [U] PHY-ready (+0xBC bit 15) producer. Not modelled because a set bit would be a fabricated hardware status.
- [O-neg] No UART output from the CP in any run, so no UART milestone (ADAM_READY, CAM_INIT) was observed.
- Write-only words (+0x0C, +0x1C, +0x3C, +0x64, +0x74, +0x80, +0xB0) are dropped by the catch-all. The driver reads most of them back only through the paths above, which the refusal ends before.
- Repeatability: one flag-on run and one control, plus one zero-fill diagnostic. The run directories are in `artifacts/` (git-ignored).

## 8. Next boundary

1. **OSPI command status (+0x90 bit 1) after the RDSR start.** Needs a flash device model (status register behind the OSPI, with its identity) and a decoded command completion. No flash data source is declared, so this is unavailable (AGENTS section 9). Stop here.
2. After that, the PHY-ready bit (+0xBC bit 15, CSPI_PHY_Init at 0x15FCDC) needs its hardware producer decoded.

## Commands

```text
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9353-on <E9351 flags> --cp-ospi-model --mmio-trace --no-hmp-sample --mmio-stop off --stop-on-uart 'CAM_INIT|ADAM_READY|ADAM_ODL_APP' --fail-on-uart 'ASSERT|Assertion' --stall-after 60 --max-wall 200
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9353-off <E9351 flags> --mmio-trace --no-hmp-sample --mmio-stop off --stop-on-uart 'CAM_INIT|ADAM_READY|ADAM_ODL_APP' --fail-on-uart 'ASSERT|Assertion' --stall-after 60 --max-wall 200
venv/bin/python -I artifacts/a6700-boot/analysis/notes/f25/2026-12-02_readback_check.py artifacts/a6700-boot/f25-e9353-on/stderr.log
```

Claim C987 in `docs/map/sources/qemu-a6700.toml`. Corrects E9351 section 4 (want 0, not want 1) in place.
