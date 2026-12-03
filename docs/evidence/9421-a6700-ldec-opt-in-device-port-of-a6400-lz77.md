# E9421 - ILCE-6700 opt-in `a6700-ldec` device (machine property `ldec`, default off): port of the A6000/A6400 LDEC LZ77 model to QEMU 10, built, UNRUN

Date: 2026-12-02. Scope: static design plus one incremental build and one host-side decoder test. **No QEMU guest run** (R5 plan steps 8-10 are open). Labels: [O] observed, [I] inference, [A] assumption, [U] unknown.

## 1. Answer

1. **[O] Device built.** `a6700-ldec` (`emulators/qemu-a6700/hw/misc/a6700-ldec.c`, decoder header `a6700-ldec-lz77.h`) compiles in the `rc2` tree without a warning in its objects; `strings` on the binary shows the `ldec` machine property and its description. The device is **not exercised** by any guest run: status "probe opt-in, built, unrun".
2. **[O] Default unchanged by construction.** The device is created only inside `if (ms->ldec)`. With the property off there is no region and the `0xF1055000` window stays in the `a6700-soc` log-only catch-all; `0xFC000000` stays unmapped. A regression control run has **not** been made [U].
3. **[O] Host test.** `tests/test_a6700_ldec_lz77.py` compiles the header with `cc` and decodes six consecutive chunk starts of `image_02_32_IPSX.uxc` (`0xf7cc, 0xfb43, 0x1013c, 0x104a7, 0x10a9c, 0x10e50`): all six 4,096-byte outputs equal the repository A6400 decoder `ldec_lz77_decode` (E0657 contract). Two negative cases pass: a truncated chunk is "incomplete" (no output, no error), a too-small cap is malformed.

## 2. Design (source: R5 sections 2 and 4)

| Item | Implementation | Label |
| --- | --- | --- |
| Regs `0xF1055000` (0x1000), 32-bit only | `+0x04` bit 0 hold (1 = drop job and clear status; a 0 write after a hold starts the job), `+0x0C` pages, `+0x10` dst PA, `+0x24` bit 0 abort, `+0x28/+0x2C` storage, `+0x30` acknowledge = W1C on the status, `+0x34` status 1 = done, read-only | [O] ldec.ko `hw_ldec_set/_process/_stop` |
| IRQ | sysbus IRQ 0 -> GIC input 192 (INTID 224, SPI 192), level = (status != 0) | [O] GPL `platform.c` |
| Input window `0xFC000000` (0x10000) | sysmem overlap priority 1, so `a6700.dma-view-all` (PL330 view) reaches it; 1..8 byte writes; offset must equal stream position mod `0x10000` | [I] window role |
| Strict refusal | wrong position, write with no running job, any window read, write to `+0x34`, `+0x0C/+0x10` writes while running: one log line with the guest PC (or `pc=none(dma-context)` when the write comes from the PL330 and there is no current vCPU), returns `MEMTX_ERROR`, drops the job; **no status is ever invented** (`+0x34 = 4` is never produced) | root fail-closed rule |
| Decode | A6400 stream format. Resumable form of `lz77_stream` (A6000): decodes whole chunks, resumes at the last chunk boundary. Stricter than its sources: back-reference before the output start and output past the cap are malformed (A6000 filled zeros / truncated) | [A] completion rule |
| Completion | a virtual-clock timer (1 us after the last window write) tries the decode; when the input ends on a chunk boundary and `out_len` is in `((pages-1)*4096, pages*4096]`, the output is written to `+0x10` **through the `a6700.dma-view` alias** (link property `dma`), status = 1, IRQ raised | [A] carried from A6000/A6400 |
| Receipts (stderr = `model.log`, also the `-d unimp` log) | `job N start: pages dst`; `job N first window write: off size pc t`; `job N done: pages dst in_len out_len window_writes sha256`; `REFUSED ...` lines | |
| First PL330 program | the `pl330-reg: exec pc/op` lines of the `-d unimp` log between `job N start` and `job N first window write` are the DMA330 program; the device cannot read the program itself (the PL330 model does not expose it) | [U] until the first run |
| Snapshots | qdev `VMStateDescription` (as the DWC3 and SDHCI models): registers, job flags, stream length, the received stream bytes (`VMSTATE_VBUFFER_UINT32`) and the timer. The decoder output is rebuilt from the saved stream after a load. `a6700_snap_register` was **not** used: it is a static helper inside `sony-a6700.c` for non-qdev models, and this device is a qdev device with a vmstate | [I] |
| Not modelled | cache maintenance, `+0x00` semantics, abort mid-DMA, concurrent jobs (the driver serialises with `hw_ldec_lock`) | |

## 3. Diff anchors

- `emulators/qemu-a6700/hw/misc/a6700-ldec.c` (new), `a6700-ldec-lz77.h` (new).
- `emulators/qemu-a6700/install_machine.sh`: two `cp` lines and one `meson.build` line (`files('../misc/a6700-ldec.c')`, same pattern as the DWC3 file).
- `emulators/qemu-a6700/hw/arm/sony-a6700.c` (local edits only): field `bool ldec` (line 3732), getter/setter (13711-13723), creation after the two `a6700_create_pl330` calls (15672-15686), class property `ldec` (15867-15873).
- `tests/test_a6700_ldec_lz77.py` (new).

## 4. Identities

QEMU `~/qemu-a6700-build/bins/ldec-61e908e6/qemu-system-aarch64` SHA-256 `61e908e6e6b640ffe40b61999e2a87ead4ab2733315c29429a535e6e2a29d203` (incremental build in the existing `rc2` tree; the tree also contains the other agents' uncommitted `sony-a6700.c` edits of that moment). Plugins copied to `artifacts/a6700-boot/plugins/ldec-61e908e6/` (`libcp_log_trace`, `libpc_gate_trace`, unchanged sources). Inputs for the test: `image_02_32_IPSX.uxc` (8,990,140 bytes). Driver facts: `ldec.ko` SHA-256 `7663d3437220722858edfe024e75928648e40cd9345b0d6ee5ff3bf359c62f7e` (R5).

## 5. Limits and next boundary

- **Unrun.** No guest run, no regression control, no check that the PL330 write sizes, the `{len, src, dst}` element or the `0xFC000000` window role match [I]. R5 steps 8-10 are the next boundary: one observer-free run from the ladder rung with `ldec=on` and a PC gate on `Lz77Decoder::decodeImpl` (libObj `0x173ccc`).
- Expected next rows (written before the run): first `decodeImpl` hit, then `job 1 start: pages N dst 0x...`, PL330 `exec` lines, `job 1 first window write: off 0x0`, then `job 1 done ... sha256`, then `hw_ldec_wait` returning 0 (no `-110`).
- The completion rule and the output-length rule are [A]; the hardware end condition is [U].

## 6. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc2
strings ~/qemu-a6700-build/bins/ldec-61e908e6/qemu-system-aarch64 | rg 'Opt-in CXD90057 LDEC'
venv/bin/python -m unittest tests.test_a6700_ldec_lz77 -v
```

> Update (pre-PR review): `tests/test_a6700_ldec_lz77.py` was removed from the tracked tests because it needed an extracted proprietary atlas (git-ignored `artifacts/`); the decoder remains covered by the constructed-fixture tests in `tests/emulator/test_cxd_peripherals.py`.
