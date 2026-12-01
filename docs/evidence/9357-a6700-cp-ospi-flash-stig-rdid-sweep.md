# E9357 - ILCE-6700 CP: a constructed NOR image and an opt-in OSPI flash device (RDSR, RDID, PHY-ready); the boot passes the controller init and then stops in an unmapped store loop

Date: 2026-12-02. Scope: the F25 loop after E9356 (the flash data source). Goal: build the NOR flash image from the declared update layout, decode the flash command set from the driver, add an opt-in `cp-ospi-flash` model, and run flag-off and flag-on observer-free with the loader choice tested both ways.

Outcome: the flash model answers the three commands the driver issues during controller init (RDSR, 256 RDID for the capture-delay sweep, and the PHY-ready poll). The boot then passes CSPI_SetConfig and the sweep and enters a store loop outside the OSPI block. The indirect read path and the NB archive are not reached, so the flash image bytes are not read by any run yet.

Labels: **[O]** observed (bytes, disassembly, trace, receipt); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Identities and inputs

| Input | Path | SHA-256 |
| --- | --- | --- |
| CP image `cpapp-b.bin` | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O] |
| NOR loader tar (member of update `firmware.tar`) | `0750_nor_loader/loader_nor.tar` | `1edaab7c63196e84a941f5f2ad9595705e20d3e934735d9bcb20279b57f86d8a` [O] |
| `pformat_config.txt` / `loader_nor.bin` (in the tar) | read by the builder | `21cd5b29...` / `5887ce4e...` [O] |
| Constructed NOR image (33,554,432 B, 0xFF fill) | `artifacts/tests/a6700-nor-image/nor_flash.bin` | `8c27973600deb427858038b388a9d9426c52385b76320fd8b6fcb71ad7db41ed` [A layout size] |
| Builder | `tools/research/a6700_nor_image.py` | `6c98d53b370d601f3e276a2b5c705c8efe46eb7d730aa56735990a42c13b603e` |
| Constructed loader slice (`loader_nor.bin` at 0x9000) | `artifacts/tests/a6700-nor-image/loader_nor.bin` | `5887ce4e...` (equal to the package member) [O] |
| Loader SPI (control preload) | `artifacts/a6700-boot/cp-fw/loader_spi.bin` | `314d372d0d2b9883c3b9dc04b40389edb3100e6d5ef529633cc427c3d0cab72e` [O] |
| CP machine source | `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` | `d65a0155c270255393ca8f92d8f641f4f70925bcec1e45424de673347fa9205e` |
| Runner | `tools/research/a6700_cp_run.py` | `f927a10c06567253055809a533f36dd6b058b99ba016d0fea160ad3ee76ac8f2` |
| QEMU binary (final) | `~/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64` | `a970992cdd605e0f8f1857d93cedcbf06fdcf4eef33442e0f1b150e364eaad4e` |

Earlier binaries in this record: `6cfd2d01...` (first flash build), `9e055798...` (request trace), `c884ed35...` (RDID model, before the plain storage). Each run's `summary.json` pins its binary.

Label note: the source comments and the `OSPI-REFUSE` text say "E9356" for this F25 work. That slot was taken by F12's record during the session (E9356 is F12's head-28 record), so this record is E9357 and the code labels are not renumbered (no rebuild for comment-only changes).

## 2. The NOR image (constructed fixture)

- `tools/research/a6700_nor_image.py build` reads `pformat_config.txt` from the NOR tar (read from the update tar, no extraction to disk), refuses any pinned hash mismatch, and lays each file_param at `start * 512` (the pformat unit, [O] from `awake_memaddr = 0xFE040800` at start 4). Overlaps and oversize members are refused (unit tests `tests/test_a6700_nor_image.py`, 3 tests, pass).
- Placed: DGU (sector 4, 24336 B, `cp-fw/DGU.bin_`), loader_nor (sector 72, 94176 B), MIS (sector 512, 119296 B), pcie PHY (sector 768, 16384 B), cpapp-b (sector 4096, 17892024 B). Unsourced: LdrBkup (sector 68, [O-neg]), left erased. The size (32 MiB, the smallest power of two above the extent) is [A]: no device size is declared.
- `check` re-hashes the image and every placed member against the manifest: OK.

## 3. Driver decode (offline, Capstone and a call-site scan) [O] [I]

Full notes: `artifacts/a6700-boot/analysis/notes/f25/2026-12-02_stig_rdid_sweep_and_store_loop.md` (git-ignored).

- The read wrapper `0x161BC0` builds the 0x18-byte request that the STIG executor `0x161C8C` reads. Request fields: `[+8]` opcode, `[+4]` read bytes, `[+9]` address bytes, `[+0]` address, `[+0xB]` dummy (12), `[+0xC]` read flag, `[+0x10]` read buffer. Command word: opcode `<<24`, bit 23 read enable, bits 22:20 read bytes minus one, bit 19 address enable, bits 17:16 address bytes minus one, bits 11:7 dummy, bit 0 start. Result at `+0xA0`/`+0xA4` [O for the code; [I] for the Cadence naming].
- Three call sites: RDSR (`0x160882`, opcode 0x05, 1 or 2 bytes), RDID (`0x15FDFE`, opcode 0x9F, 4 address bytes, 4 bytes read), and opcode 0x65 at address 0x200 (`0x160D26`, not reached in any run).
- RDID is the identity check of a 256-step capture-delay sweep (`0x15FD7A..0x15FE38`). The check compares the low 24 bits with `0x003A80C2` (`0x15FE12`). The sweep writes each delay into `+0xB4[6:0]` and records pass or fail per delay, then centres the passing window. [O] for the code; [I] that it is read-capture or DLL calibration.
- PHY ready: `CSPI_PHY_Init` (`0x15FC88`) sets `+0xB4` bit 30 and waits for `+0xBC` bit 15 (`0x15FCDC`). [O]

## 4. The model (`cp-ospi-flash`, opt-in, default off; needs `cp-ospi-model=on` and `cp-ospi-flash-image=PATH`)

- **STIG engine at +0x90.** A write with bit 0 set executes at the write. The opcodes are decoded: **0x05 (RDSR)** returns the status register; **0x9F (RDID)** returns `0x003A80C2` in `+0xA0`. Each shape is checked (read enable, read bytes); any other opcode, or any other shape, refuses (`OSPI-REFUSE`, exit 2). [O] for the decode; [A] for the device state:
  - status register `0x00` (WIP clear, no protection) [A];
  - JEDEC ID `C2 80 3A` [A]: the value the driver's own check accepts. The part's ID is in no input [O-neg].
- **Capture sweep.** The RDID answers the same ID at every delay. This is a no-timing-model assumption [A]; the sweep's result is a function of the driver's arithmetic over an all-pass window.
- **PHY ready.** `+0xBC` bit 15 reads 1 once `+0xB4` bit 30 has been set [A]. It is a PHY-ready contract derived from the enable write, not a measured DLL lock.
- **Plain storage, reset 0** for `+0x94`, `+0xA8`, `+0xAC`, `+0xB0`, `+0xB4`, `+0xB8`, `+0xE0`, `+0xE4` [A]. The `+0xE0`/`+0xE4` reads feed CSPI_SetConfig case 0x0B as configuration data (`0x15FDE8`). No status meaning is decoded, so they are not a device status.
- **Trace only** (`mmio-trace=on`): `OSPI-REQ` prints r4, sp, the saved return address and the 0x18-byte request (guest memory read, no guest state change), and `OSPI-STIG` prints each executed command.
- **Flag off** is unchanged: flag-off control `f25-e9356-off-spi` reproduces E9355 (CONFIG poll, 8957 reads of 0 at PC 0x62D53E).
- The NOR image is loaded at realize (33,554,432 B, printed) but **not read**: no indirect or DMA read path is decoded.

## 5. Runs (observer-free: `--mmio-stop off --no-hmp-sample`, gates `--stall-after 60 --max-wall 200`, no gdbstub, no HMP, no single-step)

Common flags: the E9355 set (`--loader-exec`, `--pcie-ep-respond`, the window flags, `--cp-tdlaif-ports 3 --cp-camtdl-ports 5`, backup overlay 6C+7B pinned to `3b6c1c4d...`, preloads DmmCfg, rec-table, bksb, MIS, idt_cam), plus the loader at 0xFE049000.

| Run dir (artifacts/a6700-boot/) | Loader | Flag | Verdict | What happened |
| --- | --- | --- | --- | --- |
| `f25-e9356-off-spi` | loader_spi | off | stall, 60 s | CONFIG idle poll 8957 reads of 0 (matches E9355); the flow continues into the store loop (below) |
| `f25-e9356-on-spi` | loader_spi | on | ospi-refuse | RDSR `0x05800600` answered; refused at the RDID `0x9fbb0600` |
| `f25-e9356-on-spi-b` | loader_spi | on | ospi-refuse | trace run: request struct printed; refused at the RDID |
| `f25-e9356-on-spi-c` | loader_spi | on | stall, 60 s | RDSR + 256 RDID (the sweep) + PHY-ready read at `+0xBC` (0x8000, one read) + SetConfig; then the store loop; `+0xE0`/`+0xE4`/`+0xB0` catch-all reads (0) |
| `f25-e9356-on-spi-d` | loader_spi | on | stall, 60 s | final binary: as `-c`, with `+0xE0`/`+0xE4`/`+0xB0` as plain storage; 257 `+0x90` starts (1 RDSR, 256 RDID), 779 reads of `+0xE0`; no UART |
| `f25-e9356-off-nor` | loader_nor slice | off | stall, 60 s | zero catch-all accesses; no UART |
| `f25-e9356-on-nor` | loader_nor slice | on | stall, 60 s | zero catch-all accesses; no UART |
| `f25-e9356-nor-intr2` | loader_nor slice | on, `--trace-int` | stall, 60 s | QEMU log: CPU resets and one PL011 write at `0xF100001C` ("Bad offset 0x1c"); no exception |

The runs were started with `--cp-ospi-flash <abs path to nor_flash.bin>` (relative paths fail: QEMU runs in the run directory).

## 6. Findings

1. **[O] The driver's flash command set in the init path is RDSR (0x05), RDID (0x9F), and the opcode 0x65 at address 0x200 (`0x160D26`, not reached).** The last is the next command after the sweep if the boot gets there.
2. **[O] RDID is a capture-delay sweep.** Its only identity test is `0x003A80C2` (LE, low 24 bits). The model returns that value [A]. It does not prove the physical part.
3. **[O] The loader choice.** `loader_spi.bin` is the loader that reaches the OctalSPI driver. `loader_nor.bin` (the pformat's `enc = 1` member) makes no device access in either flag state and only writes the reserved PL011 offset 0x1C before stalling. Its entropy (6.58 bits/byte) is code-like, so `enc` is not visible as ciphertext in the bytes. Decision: keep `loader_spi.bin` for the runner; the NOR loader's stop cause is [U].
4. **[O] A store loop follows the controller init.** After the sweep and SetConfig, the flag-on run writes zeros to `0x10384B50..` from PCs `0x612980..0x6129C4` (E9350 records the same loop in flag-off runs). **The file bytes at those VAs are not that loop:** the 16 words are the A32 word `0xA0CC20F8` (a conditional branch) repeated, and the memset entry `0x612934` decodes as A32 in the file. The memset reading in E9350 (from the F25 static note) is therefore not supported by the file bytes. So the executing code there is not the cpapp-b bytes at those VAs, or the trace PC is not the executing instruction. [U]
5. **[O] No run reads the NOR image.** The indirect read / DMA path (`0x162404`) is not reached, so the constructed image is not yet a data source for any access.

## 7. Assumptions, failures, limits

- [A] NOR device size 32 MiB (power of two above the placed extent); no device size is declared, and the driver's capacity byte `0x3A` is not checked against it.
- [A] JEDEC ID `C2 80 3A` (the driver's own accepted value); [A] SR `0x00`; [A] RDID answers at every capture delay; [A] PHY ready after the enable write; [A] plain storage (reset 0) for `+0xB0`, `+0xE0`, `+0xE4`.
- [U] The meaning of `+0xE0`/`+0xE4` (possibly an OP-extension or DLL-observable register) and the opcode-0x65 semantics.
- [U] The executing code at `0x612980..0x6129CC` (overlay or copy, or a wrong trace PC).
- [U] Why `loader_nor.bin` stops after the PL011 write (needs a PC, which this stage does not sample).
- Failures kept: one run with a relative `--cp-ospi-flash` path exited at launch (`nor-intr`, QEMU could not open the image; directory kept as the receipt for the path rule). The `-spi` run before the request trace refused at the RDID (receipt kept).
- Repeatability: one run per row. Each row is a single observer-free run; the flag-off control is the E9355 reproduction (8957 reads).

## 8. Next boundary

1. **The store loop at 0x612980 (not OSPI).** Its executing code is not the file bytes there. Cheapest: add the RAM word at the trace PC to the catch-all trace (logging only, like `OSPI-REQ`) and rerun flag-on, observer-free, once.
2. **The opcode-0x65 read at address 0x200 (`0x160D26`)**, if the boot reaches it, then the indirect read path (`0x162404`) that reads the NOR image.
3. **The NB archive `/log/adam_na.bin`** is absent from every input (E9355, F25 note). Its error path is not decoded (AdamDriver "Failed to load"), and the boot does not reach it in these runs.

## Commands

```text
venv/bin/python -m tools.research.a6700_nor_image build
venv/bin/python -m tools.research.a6700_nor_image check --manifest artifacts/tests/a6700-nor-image/manifest.json
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9356-on-spi-d <E9355 flags> --preload 0xfe049000=artifacts/a6700-boot/cp-fw/loader_spi.bin --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --mmio-trace --no-hmp-sample --mmio-stop off --stall-after 60 --max-wall 200
QBIN=$HOME/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-e9356-off-spi <E9355 flags> --preload 0xfe049000=artifacts/a6700-boot/cp-fw/loader_spi.bin --mmio-trace --no-hmp-sample --mmio-stop off --stall-after 60 --max-wall 200
# the four-case set of section 5: flag off/on x loader_spi / loader_nor slice (same flags, varied loader and --cp-ospi-flash)
venv/bin/python -m unittest tests.test_a6700_nor_image tests.test_a6700_gates tests.test_a6700_run -q
venv/bin/python -m unittest discover -s tests -p 'test_a6700_cp_*.py' -q
```

Claim C991 in `docs/map/sources/qemu-a6700.toml`. It extends the F25 chain (C987 and C989) and does not retract them: C989's "no data source" is superseded for the flash identity and status (the constructed image and the driver-decoded commands), and C987's +0x90 refusal is now answered by the opt-in model.
