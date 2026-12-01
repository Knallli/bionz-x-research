# E9337 - ILCE-6700 AP: during the F28 stall the boot CPU spins in DesignWare PCIe config accessors; the secondaries are idle

Date: 2026-12-01 (run 17:12:xx to 17:20:50Z, one guest, bounded at 480 s wall, stopped by SIGTERM).
Follows E9334, which identified the `pen` loop as the stall PC. This record samples the boot CPU during the
stall and retracts that identification for the stall window. No camera, USB, SD, `/dev/mem`, gdbstub,
single-stepping or exec/in_asm trace. No emulator source change. Observer: the QEMU HMP socket (labelled below).

## 1. Question

After `[UDTR_MEDIA] end` the uart is flat (E9330, E9334). Which PCs does the boot CPU (CPU#0) execute in that
window, and what does it wait for? E9334 could not answer: its exec log never reached the stall (ctl2) or had
no PC sampler (ctl3).

## 2. Inputs and identities

| Item | Identity |
| --- | --- |
| QEMU binary | `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161` (QEMU 10.0.0), sha256 `d40181614eb9358a719c958475c5050b0187a6c95bc45f8b426fe78d32c0b59f` (verified this session) |
| Machine flags | identical to E9334 ctl3 (`sony-a6700,gpe-execute=on,...,cp-adf-status-reply=on`, `-smp 4 -m 4G`, `-icount shift=1,sleep=off`); the only differences are no `-d`/`-dfilter` and `-monitor unix:<run>/mon.sock,server=on,wait=off` in place of `-monitor none` |
| Kernel / DTB / initrd / Backup / av-cam | `artifacts/a6700-boot/{vmlinux.bin,cxd90057.dtb,initrd.img}`, `run/fat/Backup.bin`, `av-cam.bin` (unchanged) |
| `kemco.emu.txt` | copied from `f28-ctl1/`, sha256 `cef03b71a07c09a7b6de4a18bd7aa6676271a3ac229d12dcce15278e40cf8688` |
| eMMC | qcow2 overlay `artifacts/a6700-boot/f28-ctl4/emmc.qcow2` on `emmc-full-live2.img` (sha256 `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8`) |
| Symbols | `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt` (base `0xffffff8008080000`) |
| Sampler | `hmp_pcsample.py` (session scratchpad, outside the repository), run by `run_f28ctl4.sh` (same scratchpad) |

## 3. Method (observer, labelled)

- The guest was started with the E9334 flags. QEMU's HMP was attached to a unix socket. A Python client sent
  `info registers -a` in a loop (no pause command; the VM runs throughout) and parsed `CPU#n` and `PC=` for each CPU.
- The sampler kept bounded state only: per-CPU PC counters (all of the run and the stall window), a stall flag
  (uart size unchanged for 30 s, and the stall start is the last size change), the last 2000 CPU#0 PCs outside the
  pen range with consecutive duplicates merged, and the first raw HMP response (4 KiB).
- Limits of the method: HMP sampling is an observer. Each sample is a monitor round trip (about 182k samples in
  480 s, so the samples are dense but not per-instruction). Counts are proportional to host time spent at a PC, not
  to instructions. The first raw response showed the monitor echoes typed text with escape codes; the parser only
  reads `CPU#` and `PC=` and was not affected.
- The `run.out` stderr grew to 17 MB (guest-side device log lines); it was truncated to its first 1 MiB after the
  run. The uart log is 34,916 B and 454 lines.

## 4. Run and observation [O]

| Item | Value |
| --- | --- |
| Wall / samples | 480.0 s, 182,312 samples, 0 errors, `final` written |
| uart | 34,916 B, 454 lines; last line `[UDTR_MEDIA] end`; flat from guest time about 30 s, through the 480 s bound |
| Stall start (sampler) | 117.5 s wall (uart flat for 30 s) |
| Stall-window samples | 525,848 CPU samples (about 131k per CPU) |

Stall-window histograms (top-50 PCs per CPU, grouped by kallsyms symbol):

| CPU | Top-50 sum | Largest symbols |
| --- | --- | --- |
| 0 (boot) | 120,352 | `dw_pcie_read.part.0` 87,664; `dw_pcie_write` 27,402; `arch_counter_get_cntvct` 885; `tmonitor_ts` 515; `dw_pcie_valid_device` 487 |
| 1 | 128,726 | `cpu_do_idle` 123,665 (`0xffffff8008097988`, the wfi idle loop) |
| 2 | 130,589 | `cpu_do_idle` 124,437; `arch_timer_set_next_event_virt` 3,818 |
| 3 | 131,216 | `cpu_do_idle` 117,113; `arch_timer_set_next_event_virt` 10,912 |

Hottest CPU#0 PCs in the stall window: `0xffffff80082c5c8c` 56,198; `0xffffff80082c5e1c` 27,402;
`0xffffff80082c5c90` 26,297; `0xffffff80082c5c9c` 5,169. The last 2000 non-pen CPU#0 PCs (consecutive duplicates
merged) are `dw_pcie_read.part.0` 1,260, `dw_pcie_write` 472, `dw_pcie_rd_conf` 20, `_raw_spin_lock_irqsave` 15,
`dw_pcie_valid_device` 15, `pcie_capability_reg_implemented` 13.

Earlier in the run the uart also showed 104 `ERROR:pcie_set_link: current Link Speed does not match the target:
ch=0, current=1, target=3` lines between guest 10.04 s and 29.93 s (the same count as E9259; the link model is
static 2.5 GT/s x1, see the emulator comment near `a6700_pcie_ep_cfg`).

## 5. Identification [O for the bytes, I for the mapping]

- `0xffffff80082c5c40` is `dw_pcie_read.part.0` (Image file offset `0x245c40`, disassembled with
  `tools.research.a6700_disasm disasm --space vaddr --base 0xffffff8008080000`). It is a single config read with no
  internal loop: it saves DAIF, reads `cntvct_el0`, performs one `ldr w1,[x0]` (MMIO), reads `cntvct_el0` again,
  calls a helper at `0xffffff800839bdc8` (next to `tmonitor_ts`; not identified), and returns status `0x87` or a value by comparing the elapsed
  count with `0x3e7` ticks. The hot PCs `…5c8c` (mrs cntvct), `…5c90` (MMIO load) and `…5c9c` are inside it.
  `dw_pcie_write` (`0xffffff80082c5e1c`) has the same shape (`ldrh` path at `…5d10`).
- A byte scan of the Image for BL instructions found direct callers only for `dw_pcie_read.part.0`
  (`0xffffff80082c5db8`, `0xffffff80082c5f10`). `dw_pcie_rd_conf` and `dw_pcie_write` have no direct BL caller:
  they are reached through indirect `pci_ops`. The caller that repeats the access is therefore **not resolved** here.
- Inference: the boot CPU is in a repeated PCIe config-access sequence (DesignWare root-complex DBI/config space,
  bus 1 probing or link checks), not in a `wfi`. The samples show that it never idles.
- Secondaries CPU#1 to CPU#3 are in `cpu_do_idle` (wfi) for about 91 to 96 % of their top-50 counts. The E9334 `pen` loop
  (`0xffffff80084a6174`) is absent from the stall window, so **E9334's identification of the stall PC as `pen` is
  retracted for the stall window**. The `pen` loop still holds for the early secondary boot (E9334 section 4).

## 6. Findings

1. **The boot CPU's stall-window PCs are the DesignWare config accessors** (`dw_pcie_read.part.0` /
   `dw_pcie_write` / `dw_pcie_valid_device`), with `arch_counter`/`tmonitor` delay helpers. [O]
2. **The secondaries are idle (wfi) in the stall window**, so the stall is not a secondary-CPU wait. [O]
3. **What the boot CPU waits for is open.** The loop is a busy repeat of config accesses with no sleep, so it
   would wait for a condition checked on each access: a link state (LNKSTA / the Gen3 target of E9259), a
   bus/device present check, or a DBI status bit. Which of these is not shown here. [I]
4. The earlier `pcie_set_link` failures (104 lines, guest 10 to 30 s) end before the stall and do not themselves
   explain a stall that lasts to the 480 s bound. Whether the config loop continues the same retry pattern is open. [I]

## 7. Limits

- One run, one observer (HMP socket sampling). No repeat with a different sampler.
- The sampler records PCs only. The argument registers (X00 to X03, X30 link register) and the awaited address are
  present in the raw HMP output but were not parsed; the caller and the awaited value are therefore open.
- The Image load address (`0x400080000`) is inferred (E9334), and the kallsyms mapping relies on it being the same
  build.

## 8. Commands

```
shasum -a 256 artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161
qemu-img create -f qcow2 -b <abs>/emmc-full-live2.img -F raw artifacts/a6700-boot/f28-ctl4/emmc.qcow2
<d4018161> -M sony-a6700,<E9334 flags> -smp 4 -m 4G -display none -no-reboot -serial file:<dir>/uart0.log \
  -monitor unix:<dir>/mon.sock,server=on,wait=off -kernel .../vmlinux.bin -dtb .../cxd90057.dtb ... -icount shift=1,sleep=off
python3 -I hmp_pcsample.py <dir>/mon.sock <dir>/uart0.log <dir>/pcsample.json 480     # observer
./venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/vmlinux.bin --arch arm64 --space vaddr \
  --base 0xffffff8008080000 --addr 0xffffff80082c5c40 --count 40
# offline: BL scan of vmlinux.bin for dw_pcie callers (read-only, Python)
```

## 9. Repeatability and next boundary

- Repeatability: the stall reproduced at the same uart point (454 lines, 34,916 B) in ctl3 and ctl4; the wall times
  differ (about 117 s here).
- Next boundary: identify the caller of the DW config loop and the awaited value. Smallest opt-in experiment, no
  emulator change: extend the HMP sampler to parse `X00`–`X03` and `X30` for CPU#0 and, from the stack, read the
  return chain (`SP`-relative guest reads through the monitor `x` command, labelled as an observer), then map the
  return addresses with kallsyms. Then decode the awaited address against the DBI/LNKSTA register contract (E9259).
