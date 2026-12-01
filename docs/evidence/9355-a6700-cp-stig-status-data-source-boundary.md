# E9355 - ILCE-6700 CP: the OSPI STIG status wait has no declared flash producer; the boot stays refused at +0x90, and the STIG label is corrected

Date: 2026-12-02. Scope: the F25 loop after E9353 (read-back storage, refusal at the +0x90 command status). Goal: decode the STIG command path and the flash opcodes, extend `cp-ospi-model` with a flash device model fed by real flash data, run flag-on and flag-off observer-free, and iterate while the next boundary is inside the OSPI/flash block. Outcome: the stop condition holds before any model change. No flash data source is declared, so no device model was built.

Labels: **[O]** observed (bytes, disassembly, receipts); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Identity and inputs

- Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O].
- QEMU `qemu-system-aarch64` in the private tree `~/qemu-a6700-build/f25`, SHA-256 `8a56f9e7140e6dfc4c4f2124bd0486e620e399294e926fd99138b2e76815a82c` [O]. The same binary as E9353. No rebuild, and the AP machine source was not used.
- Runner `tools/research/a6700_cp_run.py` (unchanged in this record). Tomco and backup overlay pinned as in E9353 (overlay SHA-256 `3b6c1c4d...`).
- Repository state: no model or tool change. The E9355 work is a decode, a note and two runs.

## 2. Static decode (offline Capstone, [O] unless marked)

Full notes: `artifacts/a6700-boot/analysis/notes/f25/2026-12-02_f25_stig_entry_and_data_source_stop.md` (git-ignored), script `2026-12-02_stig_callsites.py` in the same folder.

1. **Correction to E9353 (claim C987).** The label `Adam_ExecStigCmd 0x161D90` is a block label inside a function. No Thumb BL or BLX in the image targets 0x161D90 (full scan: 0 direct callers). The 0x161D7E branch and the bytes at 0x161D90 show it is a mid-function label. The nearest prologue before it is `push {r4-r7,lr}` at 0x161C8C, with no other prologue between the two. The probable executor entry is 0x161C8C [I]. Its direct BL callers are 0x161C16 and 0x161F02 [O].
2. **Wrapper.** 0x161EC0 builds an 0x18-byte request on the stack. It stores its first argument at `[sp+8]` (the opcode byte) and calls 0x161C8C with `sp` [O]. It has no direct BL caller in the image [O].
3. **Command word and opcode source.** The executor reads the opcode from `[r4+8]` (`ldrb`, 0x161D90) and the argument from `[r4]` (written to +0x94 at 0x161DA8). It writes `(opcode<<24)|mode` to +0x90, then `|1` to start [O]. The opcode is caller data, so its values are not decoded from this block.
4. **Opcode list.** Not decoded. The complete caller graph of 0x161C8C and 0x161EC0 is not resolved (no direct caller for the wrapper; a table or tail-merge is possible) [U]. Only 0x05 is observed at runtime, and it is RDSR-like [I].
5. **Data source.** No declared input is the OSPI flash image. `images/nflasha8.bin` is a FAT12 volume with the eleven `cp-fw/` files (E9230 section 1), and those files are loaded by the runner to fixed CP addresses, not read through the OctalSPI [O]. The NB archive source (device window 0x17800000) has "its file offset in the dump not established" in the F25 notes [O]. No flash identity, JEDEC ID, SFDP table or status-register content is in any input [O-neg].

## 3. Runs (observer-free, gates `--stall-after 60 --max-wall 200`, `--mmio-trace`, `--no-hmp-sample`, `--mmio-stop off`)

| Run | Directory | Verdict | Boundary |
| --- | --- | --- | --- |
| flag-on (`--cp-ospi-model`) | `artifacts/a6700-boot/f25-e9355-on` | `ospi-refuse`, exit 2, 8.22 s guest | read of +0x90 at PC 0x62D53E, after the start write `0x05800601` at 0x161DC0 |
| flag-off control | `artifacts/a6700-boot/f25-e9355-off` | stall (60.3 s, no UART) | CONFIG idle poll at 0xF1054000: 8957 reads of 0, PC 0x62D53E |

- The flag-on trace reproduces E9353: CONFIG read `0xC09806C1` (bit 31 from the model), +0x90 write `0x05800600` (PC 0x161DAE), +0x90 write `0x05800601` (PC 0x161DC0), then the refused read.
- The flag-off control reproduces the E9351/E9350 idle poll (8957 reads, E9350's count 8953 at the same PC).
- `cp-uart.log` is empty in both runs [O-neg]: no UART milestone (ADAM_READY, CAM_INIT, ADAM_ODL_APP) was observed.

## 4. Decision

- AGENTS section 9 forbids a canned status. A set +0x90 bit 1 (command done) or a set +0xBC bit 15 (PHY ready) would be a fabricated hardware status when no flash producer is declared. The model would also need a flash contents source, which is absent [O].
- The stop rule (a missing data source) holds at the flash status. No model change, no default change, and no flag-on run beyond the reproduction in section 3.

## 5. Assumptions, failures, limits

- [A] The executor entry 0x161C8C is the probable entry, not verified by Ghidra or by a run.
- [U] The opcode list (flash ID, RDSR, READ, ENTER-4BYTE) is not decoded.
- [U] The wrapper 0x161EC0 has no direct caller in the image; its caller is unknown.
- [U] The PHY-ready producer (+0xBC bit 15) is not decoded.
- Failure in the working path: one run directory was created by a mistyped invocation (a 20 s default-wall run) and removed before the reproduction runs. The run dirs in section 3 are the only receipts.
- Repeatability: one flag-on and one flag-off run, both reproducing E9353 and E9350.

## 6. Next boundary

1. The flash status producer behind the OctalSPI (device identity and the RDSR result). It needs a declared flash image or a dump of the flash device with its SHA-256. No such input exists here. AGENTS section 9 applies.
2. After that, the PHY-ready bit (+0xBC bit 15, CSPI_PHY_Init 0x15FCDC) needs its producer decoded.
3. Static (no run): decode the caller graph of 0x161C8C and 0x161EC0 (indirect-call table scan first) to list the opcodes.

## Commands

```text
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9355-on <E9351 flags> --cp-ospi-model --mmio-trace --no-hmp-sample --mmio-stop off --stop-on-uart 'CAM_INIT|ADAM_READY|ADAM_ODL_APP' --fail-on-uart 'ASSERT|Assertion' --stall-after 60 --max-wall 200
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9355-off <E9351 flags> --mmio-trace --no-hmp-sample --mmio-stop off --stop-on-uart 'CAM_INIT|ADAM_READY|ADAM_ODL_APP' --fail-on-uart 'ASSERT|Assertion' --stall-after 60 --max-wall 200
venv/bin/python -I artifacts/a6700-boot/analysis/notes/f25/2026-12-02_stig_callsites.py artifacts/a6700-boot/cp-fw/cpapp-b.bin
```

`<E9351 flags>` = `--image cp-fw/cpapp-b.bin --tomco cp-fw/tomco.txt --cores 4 --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window --cp-aif-window2 --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5 --cp-backup-overlay analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin --cp-backup-overlay-sha256 3b6c1c4d...` plus the six `--preload ADDR=PATH` items (DmmCfg 0x9a08e00, rec-table 0xfe040050, bksb 0xfe048800, loader_spi 0xfe049000, MIS 0xfe080000, idt_cam 0x9139000).

Claim C989 in `docs/map/sources/qemu-a6700.toml`. Corrects the E9353 label (C987) in place: 0x161D90 is a block label, not the entry.
