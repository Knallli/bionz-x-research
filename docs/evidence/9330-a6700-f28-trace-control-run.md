# E9330 - ILCE-6700 AP: control run for the E9290 TB trace (F28, C105)

Date: 2026-12-01 (run started 16:37:26Z). One QEMU guest (mine), no camera, USB, SD, `/dev/mem`,
gdbstub or single-stepping. Emulator behaviour unchanged (no source edit). Observer: QEMU TCG
`-d exec,nochain -dfilter` (translation-block logging only).

## 1. Question

E9290 section 9 found no `Trace` line for the VFX comp handler `0x11c4114`, start `0x11c3550` and
callback `0x11c42e4`, and called the result inconclusive because `-dfilter` was never shown to emit
lines for PCs that do execute. This record adds that control, re-runs the same filter in the same
run, and states whether the VFX PCs executed within the bound.

## 2. Inputs and identities

| Item | Identity |
| --- | --- |
| QEMU binary (E9290 run 2 binary, verified this session) | `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161`, sha256 `d40181614eb9358a719c958475c5050b0187a6c95bc45f8b426fe78d32c0b59f` |
| Argument base | `artifacts/a6700-boot/analysis/run-cp-adfstatus-011a1/summary.json` `command` (the QEMU binary field of that summary is `bf959792...`; E9290 section 9.2 substituted `d4018161`, as done here) |
| Added options | `-d exec,nochain -D <dir>/tb.log -dfilter <list>` |
| Run dir | `artifacts/a6700-boot/f28-ctl1/` |
| `kemco.emu.txt` | copied from `analysis/run-vfx-tbtrace1b/`, sha256 `cef03b71a07c09a7b6de4a18bd7aa6676271a3ac229d12dcce15278e40cf8688` |
| Kernel / DTB / initrd / Backup / av-cam | `vmlinux.bin`, `cxd90057.dtb`, `initrd.img`, `run/fat/Backup.bin`, `av-cam.bin` (unchanged paths of the summary) |
| eMMC | new qcow2 overlay `f28-ctl1/emmc.qcow2` on `emmc-full-live2.img` (sha256 `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8`) |
| Kernel symbols | `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt` / `.elf`, base `0xffffff8008080000` (`docs/A6700_SESSION_SETUP.md` 2.3: matches `/proc/kallsyms`) |
| Guest PC basis | the TB `pc` printed by QEMU is the guest virtual PC; `-dfilter` matches it (E9290 9.1, [I] there, tested here for both bases) |
| Strings | `tools.research.a6700_strmap search "UDTR_MEDIA"` (strmap, commit 24a7ea66): `[UDTR_MEDIA] %s` etc. in `legacy:lib/libupdatermedia.so`. Used only to identify the last UART marker. |

Filter list (7 ranges):
`0xffffff8008630808+0x40` (kernel `start_kernel`), `0xffffff80080d8688+0x40` (kernel `cpu_startup_entry`),
`0xffffffc00102fc68+0x40` (av-cam task-1 call site, E9210 gdbstub hit at 9.4857 s),
`0xffffffc0012ef5b0+0x40` (`FUN_12ef5b0`, PBL ADC open, E9210 gdbstub hit at 9.4857 s),
`0xffffffc0011c4114+0x400`, `0xffffffc0011c3550+0x400`, `0xffffffc0011c42e4+0x200` (the E9290 VFX PCs).

## 3. Control choice [O/I]

- `start_kernel` and `cpu_startup_entry` run exactly once per boot on the boot CPU (`rest_init` path),
  so they must execute in any run that reaches the kernel. The uart gate `kernel-boot` in the E9290
  summary is at guest 5.8e-5 s (run-cp-adfstatus-011a1 `summary.json`).
- `0xffffffc00102fc68` and `0xffffffc0012ef5b0` are av-cam PCs in the same guest-VA basis as the VFX
  PCs. E9210 observed them with gdbstub hardware breakpoints at guest 9.4857 s (E9210 section 4).
  That validates the av-cam VA basis independently of the trace plugin, although E9210 used a
  different boot configuration and an observer.

## 4. Run and observation [O]

| Observation | Value |
| --- | --- |
| Wall start | 16:37:26Z (`f28-ctl1/started.txt`) |
| `uart0.log` at ~2.5 min wall | 33,559 B, last stamp `[ 15.440859] FAT-fs (cnflasha22)` (same as E9290 run 2) |
| `uart0.log` at ~5 min wall | 34,916 B, last line `[UDTR_MEDIA] end` (same size as E9290 run 1) |
| `uart0.log` at 5 to 13 min wall | unchanged (34,916 B) |
| QEMU CPU at 13 min | 98.8 % (process alive, executing) |
| `tb.log` | 2,648 B, 33 `Trace` lines, all from control or av-cam ranges |
| Hits by exact PC in `tb.log` | `start_kernel` `0xffffff8008630808`: 1; `cpu_startup_entry` `0xffffff80080d8688`: 4; `0xffffffc00102fc68`: 1; `0xffffffc0012ef5b0`: 2 |
| VFX PCs `0xffffffc0011c4114`, `0xffffffc0011c3550`, `0xffffffc0011c42e4` | **0 hits** |
| Device lines | `a6700-gpe0` CMF ring and `draw #1 fill16 op=0xe1 640x480 dst=0x38fb4100 dstride=640` (the E9290 single draw) |
| Stop | I sent SIGTERM at 13 min wall (`kill -TERM`, pid 25564; QEMU was gone 3 s later). `f28-ctl1/ended.txt` records it. A 30-min watchdog subshell from the launch command is still sleeping; it checks the dead pid and does nothing. |

The guest cannot be timed from the host here: `-monitor none`, `-icount shift=1,sleep=off`, and the
uart stamps stop at 15.44 s. Guest time at the stall is therefore unknown.

## 5. Findings

1. **The method is not blind for these PCs.** Four control PCs (kernel, av-cam) produced `Trace` lines
   in the same run, with the same `-dfilter` syntax and the same VA basis as the VFX ranges. So a zero
   count for a PC means that PC was not entered in the observed execution, not that the filter cannot
   see it. This closes the question E9290 left open ("does `-dfilter` emit lines for these PCs?"): yes,
   for PCs that run.
2. **E9290's "window ends at 15.4 s" was a wall-clock artifact.** E9290 run 2 was killed at 120 s wall,
   while the guest was still executing. Here the same configuration reached `[UDTR_MEDIA] end` at about
   5 min wall, and E9290 run 1 (315 s wall) ends at the same marker. The guest then runs for at least
   8 more minutes without a further UART line. The bound is therefore the guest stall at `[UDTR_MEDIA] end`,
   not guest 15.4 s.
3. **Answer to the E9290 question (within this bound):** the VFX comp handler, its start and the callback
   are **not executed** within the observed execution (about 13 min wall; the guest stalls at
   `[UDTR_MEDIA] end`). This is a negative for the observed window, not for the boot. The OSD/VFX path
   sits after the stall. E9290 section 9 "inconclusive" is replaced by "method sees executed PCs; the
   VFX PCs are not reached before the stall".
4. The E9290 trace did not reveal a comp count value or a GO write. No new claim on the done source.

## 6. Limits

- TCG with `-icount shift=1,sleep=off`; `-d exec,nochain` disables TB chaining and slows the guest.
  Wall bounds are not guest time bounds.
- One control run, one configuration. The VFX PCs' VA basis is validated by the av-cam hits, not by
  a PC inside `0xffffffc0011c...` itself.
- E9210 hits came from gdbstub breakpoints in a different (patched eMMC) boot. They are used as
  "known to execute" only, and this run is the first that checks them under `-dfilter`.
- Host memory was tight (3.1 GiB available at start, another guest running). The run finished without
  swap-induced stop.
- Not established: what the guest waits on at `[UDTR_MEDIA] end`; whether a longer or snapshot-based
  window reaches the OSD path.

## 7. Exact commands

```
./venv/bin/python -m tools.research.a6700_preflight          # WARN: memory 3.1 GiB, other QEMU running
shasum -a 256 artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161
qemu-img create -f qcow2 -b <abs>/emmc-full-live2.img -F raw artifacts/a6700-boot/f28-ctl1/emmc.qcow2
<d4018161> -M sony-a6700,<flags of summary.json> -smp 4 -m 4G -display none -no-reboot \
  -serial file:<dir>/uart0.log -monitor none -kernel .../vmlinux.bin -dtb .../cxd90057.dtb \
  -device loader,file=<dir>/kemco.emu.txt,addr=0x400001000,force-raw=on \
  -device loader,file=.../initrd.img,addr=0x408000000,force-raw=on \
  -drive if=sd,format=qcow2,file=<dir>/emmc.qcow2 \
  -device loader,file=.../run/fat/Backup.bin,addr=0x404000000,force-raw=on \
  -device loader,file=.../av-cam.bin,addr=0x401000000,force-raw=on \
  -icount shift=1,sleep=off -d exec,nochain -D <dir>/tb.log -dfilter <7 ranges above>
kill -TERM <pid>   # at 13 min wall, guest stalled
grep -c '^Trace' <dir>/tb.log ; grep -c <PC> <dir>/tb.log   # per-PC counts in section 4
```

## 8. Repeatability and next boundary

- Repeatability: E9290 run 1 and run 2 and this run show the same uart stall at `[UDTR_MEDIA] end`
  (sizes 34,916 B). Not repeated more than once in this session.
- Next boundary (not started): determine what the guest waits on after `[UDTR_MEDIA] end` (read-only
  static path from that marker, or a bounded run with a longer wall window that stays observer-free),
  then repeat the VFX-PC filter only over a window that reaches the OSD path. The proposed tool change
  (none needed now) is to log guest time in the run summary, since the uart stamps are the only clock.
