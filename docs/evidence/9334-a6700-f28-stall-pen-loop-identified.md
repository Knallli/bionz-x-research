# E9334 - ILCE-6700 AP: what the F28 stall after `[UDTR_MEDIA] end` is not, and a secondary-CPU pen loop

Date: 2026-12-01 (runs 17:01Z and 17:09Z). Two QEMU guests, run one after the other, both mine, each bounded
at 480 s wall and stopped by me with SIGTERM. No camera, USB, SD, `/dev/mem`, gdbstub or single-stepping.
Emulator behaviour unchanged (no source edit). Observers: `-d exec,nochain` streamed through a FIFO into a
bounded histogram (f28-ctl2) and `-d in_asm` restricted by `-dfilter` (f28-ctl3).

## 1. Question

E9330 (C105) showed that the VFX completion PCs do not execute before the uart stalls at `[UDTR_MEDIA] end`,
and that the guest then spins at about 98 % host CPU. E9330 did not say what the guest executes in that spin.
This record asks: which guest PCs run during the stall, which code they are, and what they wait for.

## 2. Inputs and identities

| Item | Identity |
| --- | --- |
| QEMU binary | `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161`, sha256 `d40181614eb9358a719c958475c5050b0187a6c95bc45f8b426fe78d32c0b59f` (verified this session) |
| Machine flags | exact list of E9330 (`sony-a6700,gpe-execute=on,...,cp-adf-status-reply=on`, `-smp 4 -m 4G`, `-icount shift=1,sleep=off`), taken from the E9330 process command |
| Kernel / DTB / initrd / Backup / av-cam | `artifacts/a6700-boot/{vmlinux.bin,cxd90057.dtb,initrd.img}`, `run/fat/Backup.bin`, `av-cam.bin` (unchanged paths) |
| `kemco.emu.txt` | copied from `f28-ctl1/`, sha256 `cef03b71a07c09a7b6de4a18bd7aa6676271a3ac229d12dcce15278e40cf8688` |
| eMMC | new qcow2 overlays `f28-ctl2/emmc.qcow2` and `f28-ctl3/emmc.qcow2` on `emmc-full-live2.img` (sha256 `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8`) |
| Kernel symbols | `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt`, base `0xffffff8008080000` |

Launch scripts (outside the repository): `run_f28ctl2.sh` and `run_f28ctl3.sh` in the session scratchpad; the
FIFO histogram reader `pchist.py` is in the same scratchpad.

## 3. Runs

### 3.1 f28-ctl2: exec trace into a bounded histogram [O]

- `-d exec,nochain -D tb.fifo` (named pipe), reader keeps only counters (total, ~60 s window, last 400 PCs).
- Stopped by SIGTERM at the 480 s bound (`ended.txt`, 17:01:17Z).
- Result: 126,405,420 translation-block lines; 11,394 distinct PCs; **uart only 60 lines / 5,050 B**. The run did not reach
  `[UDTR_MEDIA] end` (E9330 reached it at about 5 min). The exec log slowed the guest far more than E9330's
  `-dfilter` did, so this run is not a control for the stall window.
- Hottest PCs by count: `0xffffff80084a6174`, `…a6180`, `…a6184` (about 30.2 M each), then kernel PCs about 2.0 M each.
  The last 400 PCs are the three-block loop repeated (section 4).

### 3.2 f28-ctl3: `-d in_asm` for the loop range only [O]

- Same machine flags, `-d in_asm -dfilter 0x4004a6170+0x20`, no exec trace. Bound 480 s, SIGTERM at 17:09:52Z.
- uart: 36,128 B, 474 lines. `[UDTR_MEDIA] end` appears 3 times. The last line is at guest-uart stamp 170.200842 s
  (`[K]****** uipc_stat_kernel.txt Created.`). The log is flat from then until the 480 s bound. That repeats the
  E9330 stall (flat after `[UDTR_MEDIA] end`), at a different wall time (about 170 s of uart output versus about 5 min in E9330).
- Secondary CPUs booted: `CPU1/2/3: Booted secondary processor` at stamps 0.455 s, 0.526 s, 0.596 s; `SMP: Total of 4 processors activated`.
  So the earlier note "cpu 1..3 offline" does not describe this configuration.
- `asm.log` (688 B) shows the translated block, which is the only instruction evidence:

```
0x4004a6174:  f9400064  ldr  x4, [x3]
0x4004a6178:  eb00009f  cmp  x4, x0
0x4004a617c:  54000100  b.eq #0x4004a619c
0x4004a6180:  d503205f  wfe
0x4004a6184:  17fffffc  b    #0x4004a6174
```

## 4. Identification [O for the bytes, I for the mapping]

- The five-word encoding was searched (read-only) in the loaded images: exactly one match in `vmlinux.bin`, at file
  offset `0x426174`. It is absent from `av-cam.bin`, `initrd.img`, `run/fat/Backup.bin` and `kemco.emu.txt`.
- Inference: the Image is loaded at PA `0x400080000` (arm64 `text_offset` 0x80000 on DRAM base 0x400000000). Then
  `0x400080000 + 0x426174 = 0x4004a6174`, which is the observed PC. This is consistent with the DRAM base of
  `pciedma` (`0x400000000+0x100000000`), but the load address is not verified from the image header.
- `vmlinux-kallsyms.txt` has a symbol `pen` at exactly `0xffffff80084a6174` (offset 0). Its VA-to-PA mapping of the
  Image matches the PA above (inference: the kernel's linear mapping; the same kallsyms base as E9290/E9330).
- The code is the arm64 secondary holding-pen poll: load a release word, compare it with a CPU id, branch out when
  equal, otherwise `wfe` and retry. The awaited condition is `[x3] == x0`, where `x3` is the release-word address and
  `x0` the value that releases this CPU. The register values were not captured, so the exact address and value are
  open.

## 5. Findings

1. **The E9330 stall is not explained by this loop, and the loop is not the userland wait.** The `pen` loop is a
   secondary-CPU boot wait. In f28-ctl2 it accounts for most of the 126 M blocks, while the uart is still at
   `0.315 s` (before secondaries boot at `0.455 s`). In ctl3 the secondaries do boot. So in ctl2 the spin is the secondaries
   waiting for release, slowed by the exec log. [I]
2. **What the boot CPU executes during the E9330 stall is still unknown.** Neither run recorded the PCs of the boot CPU
   after `[UDTR_MEDIA] end`: ctl2 never reached it, and ctl3 had no PC sampler. [O]
3. **The 98 % host CPU of E9330 is not established as this loop.** Secondary CPUs in `pen` would burn icount and host
   time, but the boot-CPU stall PC was not sampled. [I]
4. **Observer cost.** A per-TB exec log written to a FIFO slowed the guest so much that the uart reached only
   `0.315 s` in 8 min (ctl2). The `-dfilter` run of E9330 reached `[UDTR_MEDIA] end`. Wall-time bounds therefore depend
   on the observer. [O]

## 6. Limits

- One ctl2 run and one ctl3 run; no repeat. `icount` makes guest time follow instructions, so wall timings differ between
  observers, not guest state, but this was not measured.
- The PA-to-file mapping of the Image (`0x400080000`) is inferred, not read from the header.
- The register values `x0`/`x3` at the `pen` loop are not known.
- `tb.fifo` (named pipe) and `reader.err` are the only extra files; no unbounded log was written.

## 7. Exact commands

```
shasum -a 256 artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161
qemu-img create -f qcow2 -b <abs>/emmc-full-live2.img -F raw artifacts/a6700-boot/f28-ctl2/emmc.qcow2
mkfifo f28-ctl2/tb.fifo ; python3 -I pchist.py f28-ctl2/tb.fifo f28-ctl2/pchist.json &
<d4018161> -M sony-a6700,<E9330 flags> -smp 4 -m 4G -display none -no-reboot -serial file:<dir>/uart0.log -monitor none \
  -kernel .../vmlinux.bin -dtb .../cxd90057.dtb -device loader,file=<dir>/kemco.emu.txt,addr=0x400001000,force-raw=on \
  -device loader,file=.../initrd.img,addr=0x408000000,force-raw=on -drive if=sd,format=qcow2,file=<dir>/emmc.qcow2 \
  -device loader,file=.../run/fat/Backup.bin,addr=0x404000000,force-raw=on \
  -device loader,file=.../av-cam.bin,addr=0x401000000,force-raw=on -icount shift=1,sleep=off \
  -d exec,nochain -D <dir>/tb.fifo                                  # ctl2, bound 480 s
<d4018161> ... -d in_asm -D <dir>/asm.log -dfilter 0x4004a6170+0x20   # ctl3, bound 480 s
# offline: five-word search over vmlinux.bin (python, read-only); kallsyms lookup of 0xffffff80084a6174 -> pen
```

## 8. Repeatability and next boundary

- Repeatability: the stall after `[UDTR_MEDIA] end` reproduced in ctl3 (2nd run of this configuration in the session).
- Next boundary: capture the **boot-CPU** PCs in the stall without a slowing observer. Smallest opt-in experiment: a
  reader that drops the `pen` PCs (`0x4004a6174`, `…a6180`, `…a6184`) and keeps the rest, or an exec `-dfilter` that
  excludes the pen range (not a `-dfilter` option; needs the reader). Then decode the boot-CPU loop and its awaited
  address. No emulator change is proposed in this record.
