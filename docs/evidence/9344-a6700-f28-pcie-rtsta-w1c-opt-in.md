# E9344 - ILCE-6700 AP: opt-in `pcie-rtsta-w1c` (DBI 0x90 root status, PCIe-spec W1C) removes the F28 PCIe PME stall loop

Date: 2026-12-01. One guest of this agent at a time, observer-free (`tools.research.a6700_run`: no gdbstub, no HMP,
no single-stepping). Follows E9340 (caller and polled register identified) and the E9340 section 8 proposal. No camera,
USB, SD, `/dev/mem`. Emulator change is default-off and fail-closed. Another agent's CP guest was on the host during
the control run (host load not controlled; the guest timeline is icount-based).

## 1. Question

E9340 proposed that `pcie_pme_work_fn` on the boot CPU waits for root-port PME Status (DBI 0x90) to clear, and that the
model's plain-RAM storage keeps it set. Verify the loop exit condition and the capability base from the Image, then test
whether a PCIe-spec W1C model for bits 16/17 of 0x90 (opt-in) moves the stall at the `[UDTR_MEDIA] end` endpoint.

## 2. Static verification (kernel Image, read-only) [O for bytes, I where marked]

Tools: `tools.research.a6700_disasm disasm artifacts/a6700-boot/vmlinux.bin --arch arm64 --space vaddr --base 0xffffff8008080000`.

| Item | Observation [O] |
| --- | --- |
| Loop exit | `pcie_pme_work_fn` (0xffffff80082c0a88) loops on `tbz w0,#0x10` (0xffffff80082c0b04, PME Status bit 16) and `tbz w0,#0x11` (0xffffff80082c0ac8, PME Pending bit 17). The loop leaves to the unlock/return path (0xffffff80082c0bf0) when bit 16 and bit 17 are both clear, when the read returns all-ones (`cmn w0,#1`, 0xffffff80082c0afc), or when the flag at +0x30 of the service data is set (`ldr w0,[x20,#0x30]`, 0xffffff80082c0ae0). |
| Read | `pcie_capability_read_dword(port, 0x20)` (`mov w1,#0x20`, 0xffffff80082c0af0). `pcie_capability_read_dword` (0xffffff80082a4a28) adds `dev->pcie_cap` (a byte at dev+0x4c, `ldrb` at 0xffffff80082a4a34) to the offset, so the register is `pcie_cap + 0x20`. |
| Clear | `pcie_clear_root_pme_status` (0xffffff80082be8a0) calls `pcie_capability_clear_and_set_dword(dev, 0x20, clear=0, set=0x10000)` (0xffffff80082be8b4). This is a read-modify-write that sets bit 16. |
| Capability base 0x70 | [I, derived from [O] values]: the observed config access in E9340 is `dbi_base + 0x90` with the page-aligned DBI base (`ioremap` of 0xF7000000), so the low 12 bits 0x090 are the offset. Offset 0x20 plus `pcie_cap` = 0x90 gives `pcie_cap = 0x70`. The model's root-port preload (`PCIe cap v2, root port` at 0x70, a7c:1423) is consistent. |
| Other wake sources | [I] The loop needs no interrupt to exit or continue: it re-reads the register. The PME IRQ only queues the work item (the 8.2 s backtrace shows the work item ran). No MSI or IRQ is required for the loop. |

Consequence [I]: with storage semantics, the RMW sets bit 16 and the bit stays set, so the loop never leaves. This is the
observed stall (E9340). The PCIe base spec defines bit 16 as RW1C and bit 17 as RO; the owner request said "W1C for 16 and 17".
This implementation follows the spec for bit 17 (RO, always 0 because no PME is latched). The deviation is noted here.

## 3. Implementation (default off, fail-closed)

- `emulators/qemu-a6700/hw/arm/sony-a6700.c`: property `pcie-rtsta-w1c` (machine option, default off). It requires
  `pcie-ep=on` and exits with an error otherwise (checked: `-M sony-a6700,pcie-rtsta-w1c=on` without pcie-ep fails at start).
- The W1C block is in `a6700_regs_write`, gated on the flag, the pcie_i DBI base and offset 0x90 only. Bit 16 is W1C,
  bit 17 is RO, other lane bits keep storage. Nothing sets bit 16 or 17 (no PME model).
- Binary: `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-rtsta-w1c`, sha256
  `b31261241eed53687165980639485abe4db2924b9cc532bb93e0f714dd05b4b0`, QEMU 10.0.0, built with `install_machine.sh` and `ninja`
  from `~/qemu-a6700-build/qemu-10.0.0`. Option string present in the binary (strings check).
- Unit test: none added (owner rule: no per-change test; a source-string test was written and removed before commit).

## 4. Runs (observer-free, `tools.research.a6700_run`)

Machine options: E9340/ctl5 flags (`gpe-execute=on,...,cp-adf-status-reply=on`), with and without `pcie-rtsta-w1c=on`.
eMMC: `A6700_EMMC=artifacts/a6700-boot/emmc-full-live2.img` (the eMMC used by ctl5). Stop rules: `--stall-after 40`
(wall seconds without new uart bytes), `--max-wall 200`, `--fail-on-uart "Kernel panic|Oops:|BUG: "`. No fail marker fired.

| Run | Directory | Last uart line | Lines / bytes | `[UDTR_MEDIA] end` | PCIe:STALL | pcie_pme_work_fn | Call trace | Stop |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control (flag off, new binary) | `f28-rtsta-control/` | `[UDTR_MEDIA] end` (line 454) | 454 / 34,916 | line 454 | 3 | 6 | 3 | stall at 142.0 s wall (40.4 s flat) |
| `pcie-rtsta-w1c=on` | `f28-rtsta-w1c/` | `[  168.730634] [K]****** uipc_stat_kernel.txt Created.` | 389 / 30,706 | line 388 (end), then one new line | 0 | 0 | 0 | stall at 164.3 s wall (40.3 s flat) |

- The control reproduces E9340 exactly: 454 lines, 34,916 bytes, same endpoint.
- With the flag on, the PME work loop, the PCIe stall trace and the backtraces are absent. The boot progresses one line
  past `[UDTR_MEDIA] end` to `uipc_stat_kernel.txt Created.` at guest 168.73 s (the control never prints this line).
  The stream diverges earlier (line 207 differs by timing text), and the flag-on run has 65 fewer lines in total.
  `pcie_set_link` errors: 104 control, 101 flag-on.
- The flag-on uart then stays flat until the 40 s gate. Whether this is a hang or only a pause is not established:
  the coordinator's measurement (E9334 config) shows guest pauses of 20 s or more. This record calls it a stall
  by the gate only, not a proven hang.

Superseded receipts (wrong eMMC base: the runner default `emmc-full.img` was used by mistake; preserved, not evidence for this claim):
- `f28-rtsta-w1c-WRONG-EMMC-BASE/` (360 s wall, no gates): flag on, last line `uipc_stat_kernel.txt Created.` at 168.71 s, flat to 360 s.
- `f28-rtsta-control-WRONG-EMMC-BASE/`: flag off, stalled at 15.5 s with a `Call trace` and FAT unmount text; not comparable.

Process deviation: the first flag-on run used a fixed 360 s wall cap. The owner later asked for gate-based stops. The
control and the second flag-on run use `--stall-after 40 --max-wall 200`.

## 5. Findings

1. [O] The loop exit condition is bits 16 and 17 both clear (section 2). [I] The capability base is 0x70.
2. [O] With the opt-in W1C model for DBI 0x90, the PCIe PME work loop and its stall trace are gone, and the boot advances past
   the old endpoint by one uart line. [O] the default-off control reproduces E9340.
3. [O] The new stop point (guest 168.73 s, `uipc_stat_kernel.txt Created.`) is a different wait. The awaited condition after
   that line is not identified.

## 6. Limits

- Single run per arm on the correct eMMC, plus the superseded wrong-base runs. Host load was not controlled.
- The stall after 168.73 s is a 40 s wall-clock flat window, not a proven hang (see section 4).
- Bit 17 handling follows the spec (RO), not the owner's literal "W1C for 17".
- The 0x70 capability base is [I] (section 2), not read from the root-bridge config dump.

## 7. Next boundary

- Identify the code that prints `uipc_stat_kernel.txt Created.` and the next awaited step (static, Image and model logs; no run).
- Repeat the flag-on run with `--stall-after 60 --max-wall 200` only if the next step needs it, and record a second control
  with the same gates.
