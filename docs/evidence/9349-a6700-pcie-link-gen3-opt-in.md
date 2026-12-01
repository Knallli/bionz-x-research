# E9349 - ILCE-6700 AP: an opt-in `pcie-link-gen3` (LNKCAP max 8 GT/s, retrain sets the current speed) removes all 104 `pcie_set_link` speed errors; the boot still stops at the same UART line (two observer-free runs)

Date: 2026-12-01. Scope: the repeated `ERROR:pcie_set_link: current Link Speed does not match the target` line seen in the F28 boot (E9259, E9340, E9344). This record decodes the driver path first, then adds a default-off model and runs one flag-off control and one flag-on arm.

Decision: the link-speed contract is decoded from the AP kernel and modelled as an opt-in. The speed errors disappear. The boot's end point does not move, so F28 remains open and no further progress is claimed.

Labels: **[O]** observed (disassembly, table read, run receipts, UART); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and identities

* AP kernel `artifacts/a6700-boot/vmlinux.bin`, SHA-256 `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` [O]. Raw blob, disassembled with `tools.research.a6700_disasm disasm --space vaddr --base 0xffffff8008080000` (the base used by E9340) [O].
* Base image `artifacts/a6700-boot/emmc-full-live2.img`, SHA-256 `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8` [O].
* Machine source `emulators/qemu-a6700/hw/arm/sony-a6700.c`, working tree at the time of the build, SHA-256 `0bf1a475e6c170db40f0210f83c417521466ee1ed1e73e70ae1870d5fe77bcea` [O]. `cmp` against the installed copy in the QEMU 10.0.0 tree matched [O].
* Binary `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e58-linkgen3`, SHA-256 `e1945e2514074e580e4ca58d01d1ddf62c2f42026932f7b17c74dbeb8f80fa5c`, built with `emulators/qemu-a6700/build_qemu.sh` (ninja rc 0). `strings` finds `pcie-link-gen3` and its error text [O].

## 2. Driver decode (the survey is checked)

Every claim below was read from the disassembly of the AP kernel, not from the survey notes.

* `pcie_set_link(ch, target, ops)` (0xffffff800839ce20). It calls the get op `[ops+8]` (`read_link_speed`, 0xffffff800839d080) and returns at once if the result equals the target. Otherwise it calls the set op `[ops+0x10]` (`change_link_speed`, 0xffffff800839d108) and, if that returns 0, polls the get op until the result equals the target or a deadline passes (loop 0xffffff800839cf60..cf98, final check at 0xffffff800839cee8). A timeout prints `ERROR:pcie_set_link ... ch=%d, current=%d, target=%d` (0xffffff800839d00c) and returns -5 [O].
* `read_link_speed` reads the PCIe capability LNKSTA (`pcie_capability_read_word`, offset 0x12, DBI 0x82). It takes the low 4 bits as CLS. It returns `table32[CLS-1]` (table at 0xffffff80084f7498 = 1, 2, 3, so the value is CLS itself for CLS 1 to 3). For CLS 0 or above 3 it returns -14 [O].
* `change_link_speed` checks `target-1 <= 2`, then sets LNKCTL2 (offset 0x30, DBI 0xA0) bits 3:0 to `table16[target-1]` (table at 0xffffff80084f74b8 = 1, 2, 3, the identity) with the other bits kept. It then sets LNKCTL (offset 0x10, DBI 0x80) bit 5 (`orr #0x20`, Retrain Link) and returns 0 [O].
* No other register is read by this path. There is no link-up, DLL, LTSSM or L0 check in `pcie_set_link` or in the two ops. The only wait is the CLS poll and its deadline [O-neg]. The survey's "no DLL or LTSSM wait" holds for this function.
* Deadline values come from the ops structure at runtime (the timeout and retry fields). Their values are not read here [U].

The survey's address list and register map are correct. One detail is refined: `read_link_speed` returns `table32[CLS-1]`, which equals CLS for every legal value (1 to 3), and returns -14 for any other CLS [O].

## 3. Change (opt-in, default off)

Property `pcie-link-gen3` (requires `pcie-ep=on`, else exit). Only the DBI window of `pcie_i` at 0xF7000000 is affected.

1. LNKCAP (DBI 0x7C) reset value is `0x00100013` (max speed 3, 8 GT/s) when the flag is on, `0x00100011` otherwise [A]. The endpoint's LNKCAP (0x4C) follows the same rule [A].
2. A write to DBI 0x80 that sets LNKCTL bit 5 (the retrain bit): the bit clears again at once (self-clearing), and LNKSTA CLS (DBI 0x82 bits 3:0) becomes `min(LNKCTL2 target, LNKCAP max)` when the target is non-zero. A zero target leaves CLS unchanged [A, PCIe base specification behaviour]. Every other bit keeps storage semantics, and the handler is placed after the existing DBI 0x90 and 0x104 handling.
3. Mirror: the endpoint's LNKSTA reads the RC's CLS from the same DBI storage when the flag is on (`0x2010 | CLS` in place of `0x2011`). With the flag off it still returns `0x2011` [A].

Nothing else changed. The flag-off build is the regression control: `git diff --stat` shows only `sony-a6700.c` (90 insertions, 6 deletions) [O].

## 4. Runs [O]

Both runs use the same base image, the same binary, and the same observer-free gates: `tools.research.a6700_run` with `--stall-after 60 --max-wall 200 --keep-big-logs`. No gdbstub, no HMP, no `-S`, no single-stepping, no trace, no `--stop-on-uart` (the UART has no success marker for this stop). Both were started in parallel from one wrapper script.

Machine options for both runs: the E9348 `ON` set (`gpe-execute=on,...,cp-img-set-ack=on,pcie-ep=on,pciedma=on,cp-peer=on,cp-peer-stage=3,...,cp-adf-status-reply=on,...,cp-adf-svc9004=on`, the 13 `cp-adf-img*`/`svc*` opt-ins and `cp-adf-svc0330=on`), plus `pcie-rtsta-w1c=on` as the owner asked. The only difference between the two runs is `pcie-link-gen3=off` (control) and `pcie-link-gen3=on` (arm).

Note: E9348's head-28 run did not include `pcie-rtsta-w1c=on`. Both arms here include it, so the comparison is between the two arms only, not with E9348.

| run dir | flag | verdict | guest time at last UART | `pcie_set_link` speed errors | UART lines | CP reply gate (guest s) |
| --- | --- | --- | --- | --- | --- | --- |
| `artifacts/a6700-boot/l3-off` | `pcie-link-gen3=off` | `stall` at 186.4 s wall: no UART bytes for 60.2 s; QEMU terminated | 168.460655 | 104 (first 10.037062, last 88.664880) | 392 | 14.751 |
| `artifacts/a6700-boot/l3-on` | `pcie-link-gen3=on` | `stall` at 169.4 s wall: no UART bytes for 60.4 s; QEMU terminated | 168.440671 | 0 | 288 | 14.511 |

Both runs have the same last UART line, `uipc_stat_kernel.txt Created.` (168.46 s and 168.44 s), and the same gate list. Both end with the gate `pcieif-send` waiting (due 245.332 s guest) [O].

## 5. Findings

1. [O] The flag-on arm produces no `pcie_set_link` speed error. The flag-off control produces the 104 lines that E9259 and E9344 record, so the link-speed retry is the only source of those lines.
2. [I] The poll exits on its first read with CLS equal to the target (3). That is inferred from the absence of error lines and of any retry. The register value itself was not read (no observer), so the readback is [I].
3. [O] After normalising timestamps and pointer values, the 290 non-error UART lines of each run form the same multiset. Only their order differs: `dosfsck` follows `usbcore` at about 11.4 s in the flag-on arm and comes after the 104 retries in the control. The `wlanMemoryAllocator` DEBUG line moves from 11.89 s (control) to 13.48 s (flag-on). The timing shift runs in both directions, so this is not a uniform speed-up.
4. [O] The CP reply gate reaches at 14.511 s guest in the flag-on arm against 14.751 s in the control (about 0.24 s earlier). That is one pair of runs, so it is not a repeated measurement.
5. [O] The boot does not move further. The end point is the same UART line, and the wait that follows is the same `pcieif-send` gate in both arms. The F28 boundary of E9344 and E9348 stands.
6. [O] The wall time to the stall verdict is 186.4 s (control) and 169.4 s (flag-on). The two runs were parallel on one host, so this is not a speed claim.

## 6. Failures, limits, repeatability

* [O] No run failed. Both reached the observer-free stall gate with rc 0.
* [A] LNKCAP max 3, the zero-delay training and the endpoint's mirror of the RC CLS are assumptions. None was checked against hardware.
* [A] A retrain that trains to the lower of target and max, with no delay, is a model choice, not a measured link behaviour.
* [U] Whether the kernel reads LNKSTA again later and expects a DLL or width value that this model does not set. The width field (NLW) is unchanged at 1 [O].
* [U] The meaning of `pcieif-send` (the gate that stops both runs) and whether it depends on the link speed. It is not decoded here.
* [U] Whether the guest ever writes the endpoint's own LNKCTL retrain bit. The mirror in this model is one-way (RC to endpoint) and the endpoint's LNKCTL stays plain storage.
* Repeatability: one pair. A rerun with the same command should reproduce 104 and 0 speed errors; not repeated in this record.

## 7. Next boundary

1. Decode the `pcieif-send` wait (the stop gate due at 245.332 s guest) statically, starting from the AP-side sender after `uipc_stat_kernel.txt Created.`, and record the sender, queue and reply contract as E9339 did for the CP rows.
2. If that wait is a register-level device wait, model it from the decoded driver (AGENTS section 9). No canned replies.
3. Optional: a flag-on run with one LNKSTA readback (an HMP-free observer would perturb the run, so only a post-run check of the model state is possible) to turn the [I] in finding 2 into an observation.

## 8. Commands

* `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0` (rc 0), then `cp` of `build/qemu-system-aarch64` to the snapshot name above.
* `venv/bin/python -m tools.research.a6700_disasm disasm --space vaddr --base 0xffffff8008080000 --addr <ADDR> --count <N> artifacts/a6700-boot/vmlinux.bin` for 0xffffff800839ce20, 0xffffff800839d080, 0xffffff800839d108, 0xffffff800839d00c, 0xffffff800839cf60 and the tables.
* `venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/l3-off --machine-opts "<ON set>,pcie-rtsta-w1c=on,pcie-link-gen3=off" --stall-after 60 --max-wall 200 --keep-big-logs` with `A6700_EMMC` and `QBIN` set to the inputs above, and the same command with `pcie-link-gen3=on` for `l3-on`. Both launched in parallel.
* Count: `rg -c 'pcie_set_link: current Link Speed' <run>/uart0.log`.
