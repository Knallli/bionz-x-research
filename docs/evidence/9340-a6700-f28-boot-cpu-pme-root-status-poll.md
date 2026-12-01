# E9340 - ILCE-6700 AP: the F28 boot-CPU DesignWare config loop is the PME root-status poll (root port own config 0x90)

Date: 2026-12-01 (run 17:23 to 17:30 UTC, one guest of this agent, bounded at 360 s wall, stopped by SIGTERM).
Follows E9337, which left the caller and the awaited value open (C139). This record resolves the caller
chain and the polled register to a best-supported candidate and states the next boundary. No camera, USB,
SD, `/dev/mem`, gdbstub, single-stepping or exec/in_asm trace. No emulator source change. Observer: the QEMU
HMP socket (`info registers -a`, `x/Ngx`, `x/Nwx`); the VM never pauses. Other guests (F25 CP run, F12
`svc0127` run) were running on the host during this run; the stall is wall-clock timed and host load was not
controlled. The guest timeline is icount-based.

## 1. Question

E9337 showed that CPU#0 spins in `dw_pcie_read.part.0` and `dw_pcie_write` during the stall, with no caller
and no awaited value. Which caller repeats the DesignWare config access, which config register and offset
does it poll, and what condition does it wait for?

## 2. Inputs and identities

| Item | Identity |
| --- | --- |
| QEMU binary | `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161` (QEMU 10.0.0), same as E9337 |
| Machine flags | E9334/E9337 ctl4 flags, unchanged (`-smp 4 -m 4G`, `-icount shift=1,sleep=off`, `-monitor unix:...,server=on,wait=off`) |
| Kernel / DTB / initrd / Backup / av-cam | `artifacts/a6700-boot/{vmlinux.bin,cxd90057.dtb,initrd.img}`, `run/fat/Backup.bin`, `av-cam.bin` (unchanged) |
| eMMC | qcow2 overlay `artifacts/a6700-boot/f28-ctl5/emmc.qcow2` on `emmc-full-live2.img` |
| Symbols | `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt` (base `0xffffff8008080000`) |
| Parser (generic, tested) | `tools/research/qemu_hmp_regs.py`, unit test `tests/test_qemu_hmp_regs.py` (11 tests, constructed text, pass) |
| Sampler (session scratchpad, outside the repository) | `hmp_pcsample_v2.py`, run by `run_f28ctl5.sh` (both in the session scratchpad) |
| Run directory | `artifacts/a6700-boot/f28-ctl5/` (`pcsample.json`, `uart0.log`, `sampler.out`, `ended.txt`) |

## 3. Method (observer, labelled)

- Same HMP sampling as E9337 (`info registers -a` per sample). Added for CPU#0 only, inside the DW range
  `[0xffffff80082c5c40, 0xffffff80082c5f40)`: a histogram of `(X00, X01, X30)` and the PC.
- Every 400th such sample walked the AArch64 frame chain from the live `X29` with `x/2gx` (`[fp]` and `[fp+8]`,
  up to 10 frames, bounded span), and read the output slot `*X02` with `x/1wx`. 152 walks, 0 monitor errors.
- Labels: `x` reads are virtual RAM reads through the monitor CPU MMU (observer). Reads of MMIO are not
  issued: `x` could trigger device side effects, so the DBI registers themselves were not read.
- Limit: `X00`/`X01` are arguments only at the function entry and at the timed load (`0x...5c8c`, `0x...5c90`).
  Other PCs (`0x...5c9c` and later) see clobbered `X0`, so only the `X00` values for those PCs are noise; the
  dominant `0xffffff8009400090` value comes from the valid PCs. `*X02` is sampled between calls and is not a
  reliable per-read value (section 5).

## 4. Run and observation [O]

| Item | Value |
| --- | --- |
| Wall / samples | 360.0 s, 125,437 samples, 0 errors, `final` written |
| uart | 454 lines, same endpoint as E9337 (`[UDTR_MEDIA] end`, flat) |
| Stall start (sampler) | 159.7 s wall (uart flat for 30 s) |
| Stall-window samples | 279,140 (CPU#0 61k in DW range) |
| `PCIe:STALL:dw_pcie_read` (slow-read log, `dw_pcie_read.part.0` timed path) | 3 lines, guest 8.2, 8.6, 11.6 s only; none in the stall window |

Per-CPU stall top PCs: CPU#0 `dw_pcie_read.part.0` 46,764 and `dw_pcie_write` 14,033 (of its top-20); CPU#1 to
CPU#3 `cpu_do_idle` (`0xffffff8008097988`) about 62k to 65k each (wfi), with `arch_timer` and small kernel
PCs. The secondaries are idle again, as in E9337.

CPU#0 DW-range polls, grouped by the return address X30 (the caller inside the DW accessors):

| X30 (return into) | Count | Meaning from disassembly |
| --- | --- | --- |
| `dw_pcie_read+0x2c` (`0xffffff80082c5dbc`) | 43,511 + 3,079 | wrapper for `dw_pcie_read.part.0` |
| `dw_pcie_wr_own_conf+0x3c` (`0xffffff80082c6fdc`) | 14,012 + 12 + 8 + 2 | own-config write (root bridge, bus 0 dev 0) |
| `dw_pcie_rd_own_conf+0x3c` (`0xffffff80082c6f94`) | 137 + 13 | own-config read |

The dominant argument is `X00 = 0xffffff8009400090` with `X01 = 4` (32-bit). `dw_pcie_wr_own_conf` computes
`addr = *(pci->dbi_base) + where` (`ldur x0,[x0,#-0x18]`; `add x0,x0,w6,sxtw`) and calls `dw_pcie_write`
(`0xffffff80082c5dc8`). So the polled address is `dbi_base + 0x90`, the root bridge's own config at offset 0x90
(`[O]` for the address and the code path; the `dbi_base` value itself is not identified).

Read/write ratio on that address: about 3 reads for every write (43.5k reads from the wrapper, 14.0k writes).

Walks (152, 0 errors), chain of symbols from the innermost frame outward (`?` = no kallsyms match): the most
frequent chains start `dw_pcie_read`, `dw_pcie_read`, then `dw_pcie_wr_conf` or `dw_pcie_rd_own_conf`; one chain
reached `dw_pcie_read`, `dw_pcie_rd_conf`, `dw_pcie_wr_conf`, `pci_bus_write_config_dword.part.2`, then `?`.
The frame chain is short and noisy beyond the PCI core, so the upper caller is not resolved by walks alone.

## 5. Identification [O for the bytes; I for the caller and the register meaning]

1. **Caller chain into the PCI core** [O for `pci_bus_write_config_dword.part.2` in the chain; I for the rest]:
   `dw_pcie_wr_conf` (pci_ops write, `0xffffff80082c7518`) is reached from `pci_bus_write_config_dword.part.2`
   (`0xffffff80082a4ca0`), and the own-config path is reached from `dw_pcie_wr_conf`.
2. **The boot-CPU context is a kworker** [O]: the earlier backtrace in the same uart (guest 8.21 s, before the
   stall) is `Comm: kworker/0:1`, `Workqueue: events pcie_pme_work_fn`, through
   `pcie_clear_root_pme_status` (`0xffffff80082be8b8`) into `pcie_capability_clear_and_set_dword`
   (`0xffffff80082a4dd8`), which is the same write path.
3. **The polling function is `pcie_pme_work_fn` (`0xffffff80082c0a88`)** [I]: its disassembly has a loop
   (`0xffffff80082c0ac8`: `tbz w0,#0x11`, i.e. bit 17; `0xffffff80082c0b04`: `tbz w0,#0x10`, i.e. bit 16),
   with calls into the config accessors and a `b`-back to the loop head. Reading the root status register
   (`PCI_EXP_RTSTA`) and checking PME Status (bit 16) and PME Pending (bit 17) is the expected pattern.
4. **Register at 0x90** [I]: `pcie_clear_root_pme_status` writes the root status at capability offset 0x20.
   With the PCIe capability at 0x70 (standard for the DWC root complex config header; not verified in this
   record), `0x70 + 0x20 = 0x90`. That matches the polled offset. This is an inference; the capability base
   is the open point.
5. **Machine model** [O, read-only check of `emulators/qemu-a6700/hw/arm/sony-a6700.c`, not edited]: the DBI
   block is plain storage at `0xF7000000` (size `0x1000`; `A6700_PCIE_I_DBI_BASE`, `A6700_PCIE_I_DBI_SIZE`). The
   file has no case for root-status offset `0x90`, no write-1-to-clear handling for the root status, and no
   PME (`pme`) model. Own-config reads of offsets `>= 0x70` on the root bridge are not decoded by the endpoint
   capability path (that path covers only `0000:01:00.0`); a non-decoded dword reads 0 (fail-closed comment).

Consequence [I]: the root status register is ordinary storage, so a guest write of `0x00010000` (PME Status
W1C) would read back as `0x00010000` and the PME Status bit would not clear. If the kernel expects PME Status to
clear after W1C, the loop never exits, which is the observed stall.

## 6. Findings

1. **The awaited condition is root-port PME status, not link training** [I, supported by sections 4 and 5].
   The loop polls `dbi+0x90` (root status, PCIe capability +0x20 under a 0x70 capability base) inside
   `pcie_pme_work_fn` on `kworker/0:1` (CPU#0). The link-speed errors (`pcie_set_link`, 104 lines) end at guest
   29.9 s and do not recur in the stall; the slow-read log (`PCIe:STALL`) stops at 11.6 s. [O]
2. **The candidate hypotheses in E9337 are narrowed**: link state (LNKSTA) is not the polled register;
   all-ones device enumeration is not seen (`X00` is one fixed address, and the function returns a 32-bit
   value rather than all-ones loops); a bus/devfn scan is not the repeating access. [I]
3. **The value read is not decoded.** `*X02` samples were `0x0` (60), `0xffffffc0` (47) and `0xffffff80` (6); they
   are sampled between calls, not per read. The awaited bit state (PME Status 16, PME Pending 17) is therefore
   not observed directly. [O for the samples; open for the meaning]
4. **The PME service is the first kernel path that touches this register**: the 8.2 s backtrace is the same
   write path. What raised the first PME event is open; the model does not raise PME (no `pme` handling in
   `sony-a6700.c`). [O for the absence in the model]

## 7. Limits

- One run of this sampler (plus one extra run of the E9337 method earlier). The walk chain is short, the
  upper PCI-core caller is not fully resolved, and frames beyond `pci_bus_write_config_dword.part.2` are `?`.
- `dbi_base` is not identified (the VA `0xffffff8009400000` is an ioremap address, not a physical base).
- The capability base (0x70) and the RTSTA bit meanings are standard PCIe facts applied to this kernel without
  a decoded source; they are [I] until the pme.c loop exit condition is read from the kernel build.
- Host load: other guests were running during this run (section header).

## 8. Smallest opt-in experiment (proposal, not implemented)

No emulator change was made. Proposed next step, default off:

- Add an opt-in property (for example `pcie-rtsta-w1c=on`) that models root-status offset `0x90` in the DBI
  block: bit 16 (PME Status) is write-1-to-clear; bit 17 (PME Pending) is read-only and reads 0 unless the model
  latches a PME (not latched by default). Leave all other DBI storage unchanged.
- The value a real device returns for a W1C write of `0x00010000` to root status is `0x00000000` in bits 16 and
  17 by the PCIe base specification (RW1C PME Status, RO PME Pending). That value is from the spec, not from this
  kernel; before relying on it, read the `pcie_pme_work_fn` loop exit condition from the Image (the tests at
  `0xffffff80082c0ac8` and `0xffffff80082c0b04`) and confirm the capability base 0x70 from the config header
  in the `dw_pcie` config sequence.
- Expected observation for that experiment: CPU#0 leaves the DW loop (no PC in `0xffffff80082c5c40..5f40` in the
  stall window) and the uart moves past `[UDTR_MEDIA] end`. If the uart stays flat, the next awaited bit is
  not the PME status and the walk must be repeated with the exit condition in view.
- Caveat: this is a behaviour change to a machine model file owned by the F12 agent. It needs a go-ahead and a
  separate opt-in run; it is not run here.

## 9. Repeatability and next boundary

- Repeatability: the stall reproduced at the same uart endpoint (454 lines) and at the same dominant PCs as
  E9337 (`0xffffff80082c5c8c` / `5e1c`), with a different wall start (159.7 s here, 117.5 s in E9337).
- Next boundary: read the `pcie_pme_work_fn` loop exit condition from the Image (no run), and confirm the
  capability base from the root-bridge config sequence. Then the opt-in experiment in section 8.

## 10. Commands

```
./venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/vmlinux.bin --arch arm64 \
  --space vaddr --base 0xffffff8008080000 --addr 0xffffff80082c0a88 --count 150
./venv/bin/python -m unittest tests.test_qemu_hmp_regs -q
bash <scratchpad>/run_f28ctl5.sh      # BOUND 360; sampler: hmp_pcsample_v2.py (observer)
truncate -s 1048576 artifacts/a6700-boot/f28-ctl5/run.out
```
