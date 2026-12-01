# E9316 - A6700 CP `CAM_INIT`: the E9315 `idt_cam.bin` preload configuration, run observer-free to 20 s and 90 s, keeps the IDT TOP gate open; `CAM_INIT` completion is not observed

Date: 2026-12-01. Two observer-free QEMU `sony-a6700-cp` runs (`tools/research/a6700_cp_run.py`,
SHA-256 `0f7d1dcd28b74e4a1c34669b028283d4901067866cc3bfc9771b604bab5660d3`, unchanged since
E9315) on the pinned snapshot `qemu-system-aarch64-226a2520`, plus one failed first attempt that
is kept as a receipt. No gdbstub, no single-stepping, no camera, USB, SD, `/dev/mem`, service
mode, firmware write or Ghidra call. The record is committed on the current branch with explicit
paths only (no `artifacts/`); it is not pushed.

Labels: **[O]** observed (a klog/dump byte, a run receipt, a file byte, a command); **[O-neg]**
negative observation; **[I]** inference from [O]; **[A]** assumption or chosen value; **[U]**
unknown.

Builds on [E9315](9315-a6700-bk4-idt-cam-preload.md) (the same configuration, with 20 s and 40 s
windows and the gate/page dumps), [E9312](9312-a6700-caminit-6c7b-overlay.md) (the 6C+7B overlay),
[E9313](9313-a6700-bk4-0x3d-producer.md) (the `/system` file `sabin/idt_cam.bin` at `0x8_09139000`)
and [E9309](9309-a6700-bk4-idt-top-statemachine.md) (the IDT TOP gate `0x17AF0D8`).

## Summary

- **Repeatable with the observer off.** Arm 1 (dump at 20 s) and arm 2 (dump at 90 s) dump
  `0x17AF0D8 = 1` and `0x17AF0E0 = 0xB03B003D`, and a `0x09139000` page equal to the first 4096
  bytes of `idt_cam.bin` [O]. Both gate windows and both pages are byte-identical across the arms,
  and byte-identical to E9315 `run-idtcam-01` [O].
- **No guest fault in either arm.** Neither klog has a register dump, exception syndrome or
  `pc: 0x002f95a6`; neither `stderr.log` has `2f95` or `IDT` text [O-neg]. The first UNMAPPED
  access in both arms is still the CAM0 RdcL0 write `0xF3410158` at PC `0x0076CA86`, and the 64
  UNMAPPED lines are identical across arms [O]. Under `--mmio-stop off` these are logged, not
  stops.
- **Boot progress.** Arm 1's boot-time log ends at `1: 2F0 B  ADAM_BOOT` (the begin line). Arm 2's
  ends at `1: 2F0 E  ADAM_BOOT`, the end line, after `2: 3 M  LC start.` [O]. Inference: the
  `ADAM_BOOT` end between 20 s and 90 s is guest progress [I]. E9315 saw the same end line at 40 s.
- **`CAM_INIT` completion is not observed.** No `CAM_INIT` marker appears in either arm's
  boot-time log, klog, or `cp-uart.log` (which is 0 bytes in both arms) [O-neg]. Absence of a
  marker through 90 s is not proof that `CAM_INIT` never completes: the marker's existence, its
  log sink and the logging path are [U] (section 10).
- **Stop.** Both arms end on the runner's own dump-then-quit condition, `exit_status 0`, verdict
  `exited`. Their `summary.json` `stop` field is the first UNMAPPED write (`0xf3410158`, PC
  `0x0076ca86`), which is not an execution stop [O]. This record does not claim that CP execution
  stops or blocks at any PC.

## 0. Scope, tool attribution, and what was not run

| Question | Answered by | Result |
| --- | --- | --- |
| Does the E9315 configuration keep the gate open with no observer at 20 s and 90 s? | `arm1/gate.bin`, `arm2/gate.bin` [O] | yes: `0x17AF0D8 = 1` in both |
| Does the preload survive to the dump at 90 s? | `arm1/p09139000.bin`, `arm2/p09139000.bin` [O] | yes: byte-equal to `idt_cam.bin[:4096]` in both |
| Does the `0x002F95A6` NULL read recur? | klog, stderr and summary of both arms [O-neg] | no |
| Does boot progress past the `ADAM_BOOT` begin line? | `arm2/boottime.strings.txt` [O] | yes, by 90 s; not by 20 s |
| Is `CAM_INIT` completion observed? | boot-time log, klog, `cp-uart.log` of both arms [O-neg] | no |

Not run: no gdbstub, no single-stepping, no Ghidra call, no full test suite, no
camera/USB/SD/`/dev/mem`/service mode, no firmware write. The map build, map check and the
`tests.test_knowledge_map` run are part of the same commit; their results are in the commit message.

The first arm-1 attempt is kept as `FAILED-arm1-aflen-attempt/`. Its failure is [O] from the
runner traceback printed to the shell during that attempt: `OSError: AF_UNIX path too long` raised
in `dump_klog` at `s.connect(str(rundir / "hmp.sock"))`. The runner resolves the rundir to an
absolute path, and that socket path exceeded the macOS limit. The rerun used short run directories
(`f25-a1-*`, `f25-a2-*`, later moved into `arm1/` and `arm2/`). The traceback itself is not in the
preserved artifacts: `FAILED-arm1-aflen-attempt/stderr.log` (19,603 B, GIC debug lines) has no
`OSError`, `AF_UNIX`, `too long` or `Traceback` text (checked, 0 matches). The preserved directory
holds a 0-byte `cp-uart.log`, a leftover `hmp.sock` socket file and an empty `stdout.log`. Its
partial output is not used as evidence.

## 1. Inputs and identities (SHA-256, full)

| Input | Size | SHA-256 | Role |
| --- | ---: | --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | 17,892,024 | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | CP image |
| `artifacts/a6700-boot/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin` | 2,351,065 | `3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e` | 6C+7B overlay (E9312) |
| `artifacts/a6700-boot/analysis/idt-cam-preload-9315/idt_cam.bin` | 167,312 | `a418791bdaabde26582ff1ce3e3d2c68beb9282ba7da91d1ec14be73cd3d485b` | `0x003D` block (E9315, git-ignored) |
| `artifacts/a6700-boot/cp-fw/DmmCfg.bin` | 43,972 | `c1d7f0aa9032d4db816195985a15749970586a489b36a8ad43c335e54fba65cd` | preload at `0x09A08E00` |
| `artifacts/a6700-boot/analysis/cp-loader-exec/rec-table.bin` | n/a | `752c323149fa7259a9a00c2251f68d313164c645000108f72d78e9ca89d857c8` | preload `0xFE040050` |
| `artifacts/a6700-boot/analysis/cp-loader-exec/bksb.bin` | n/a | `933093817ce63fc153225392cd4945cf5abf60be955e612b2bfb22eecae0a534` | preload `0xFE048800` |
| `artifacts/a6700-boot/cp-fw/loader_spi.bin` | n/a | `314d372d0d2b9883c3b9dc04b40389edb3100e6d5ef529633cc427c3d0cab72e` | preload `0xFE049000` |
| `artifacts/a6700-boot/cp-fw/MIS.bin` | n/a | `4cd3e9bc3a0a4aec4793bff77e7ca4dccdba8637212cd632cdc5ecbe550daf98` | preload `0xFE080000` |
| `artifacts/a6700-boot/cp-fw/tomco.txt` | n/a | `02b202a9b4fbf7bdcbe93d032bfe475a21859019a3c02d1766ac133a779650d3` | machine input |
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-226a2520` | 33,972,000 | `226a2520c8f78dfb1d9dc206b1678d217a29d25f9a6b2ea60ad6510e1983b9b1` | QEMU binary (`QBIN`) |
| `tools/research/a6700_cp_run.py` | n/a | `0f7d1dcd28b74e4a1c34669b028283d4901067866cc3bfc9771b604bab5660d3` | runner (same hash as E9315) |

Output receipts (git-ignored, under `artifacts/a6700-boot/f25-observer-free-20261201T145024Z/`):

| Arm | `summary.json` | `gate.bin` | `p09139000.bin` | `klog.bin` | `boottime.bin` |
| --- | --- | --- | --- | --- | --- |
| `arm1/` (dump 20 s) | `55515f33ebdfa6b2c70d6c3c884e86d8f20161a30b35b4b106515fe11948df78` | `28964bee32a2cfb423335d33e65548dc1e4586736be36ddba8667d3eacc038a0` | `1d6534d2f243e4db90ee1718cceed7179e9231d971eb23a17ee5a4cc2088a2d1` | `5902e873368d7eb902e05276cbf2fdbf6102f4e11e29534d41da2f1c6233a30c` | `a9aedea0c1c0935a78f1e0d0242941c4df2a46dc359e323e8a1931f6a3fa370d` |
| `arm2/` (dump 90 s) | `2f73b4406125098047b72f6cfc2b5e42592b011cc4e27512796dee3657806d53` | `28964bee32a2cfb423335d33e65548dc1e4586736be36ddba8667d3eacc038a0` | `1d6534d2f243e4db90ee1718cceed7179e9231d971eb23a17ee5a4cc2088a2d1` | `d6d6cc9ca424cc78ae79f2185a25d28b3c02e7fceabb666e7db6809eee6d8cf0` | `5cdc6b8a7b400dd6396d924e99965a574ecf0786d669df4bc8d0790aca540337` |

`gate.bin` and `p09139000.bin` are identical across the two arms and to E9315 `run-idtcam-01`
(`28964bee…`, `1d6534d2…`) [O]. The two `klog.bin` buffers differ (section 4).

## 2. Flag set and command

The machine flags are E9315 section 2 exactly: `--loader-exec --pcie-ep-respond --cp-timer-irq
--cp-dma-window --cp-aif-window --cp-aif-window2 --cp-aif-family 9 --cp-f348-window
--cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5`, six `--preload`
entries (`0x9a08e00`, `0xfe040050`, `0xfe048800`, `0xfe049000`, `0xfe080000`, `0x9139000`),
`--cores 4 --no-hmp-sample --mmio-stop off --dump-klog`, the 6C+7B overlay with its SHA-256, and
`--dump-mem 0x9139000:0x1000:p09139000 --dump-mem 0x17AF0D0:0x20:gate`. Both `summary.json`
`command` arrays record the same `-M` string, `-smp 4`, `-display none`, `-no-reboot` and
`-monitor unix:hmp.sock,server,nowait` [O].

The bounds differ by arm: arm 1 uses `--timeout 45 --dump-after 20`; arm 2 uses `--timeout 101
--dump-after 90`. Arm 2 raises the dump instant to 90 s and the timeout above it. The runner quits
at the dump, so the timeout only bounds a run that never reaches the dump [A]. The runs used
`./venv/bin/python -m tools.research.a6700_cp_run` from the repository root. Both runs' stdout went
to `/dev/null`, so the runner's printed summary line is lost (`summary.json` survives).

The `summary.json` `uart_log` and `-serial file:` entries name
`artifacts/a6700-boot/f25-a1-20261201T145024Z/cp-uart.log` and `…/f25-a2-…/cp-uart.log`. Those
directories do not exist on disk; the arm directories hold the surviving receipts [I: the run
directories were renamed or moved after the run].

## 3. The decisive dumps

`gate.bin` is the 32-byte window `0x17AF0D0..0x17AF0EF` (E9309 globals inside). It is identical in
both arms, and identical to E9315 `run-idtcam-01` [O]:

```text
00000000: 0000 0000 0000 0000 0100 0000 0000 0000
00000010: 3d00 3bb0 0000 0000 d182 7d00 0000 0000
```

| Offset | Address | Value | Meaning (E9309) |
| --- | --- | --- | --- |
| `+0x08` | `0x17AF0D8` | `0x00000001` | IDT TOP mode gate (`== 1` required) |
| `+0x10` | `0x17AF0E0` | `0xB03B003D` | 32-bit word read at `P` |
| `+0x18` | `0x17AF0E8` | `0x007D82D1` | exit-callback slot 0 |

`p09139000.bin` is byte-equal to `idt_cam.bin[:4096]` in both arms [O, `cmp` exit 0]. Because the
page is byte-equal in both arms and the gate is open at 90 s, the preload is still resident at
the 90 s dump [O].

## 4. The `0x002F95A6` NULL read does not recur; the early klog is not byte-identical across arms

- [O-neg] Neither klog has a register dump, `Snapshot Debug Image Saved`, `[Exception Syndrome]`,
  `pc: 0x002f95a6`, or any `2f95` byte. Neither `stderr.log` has `2f95` or `IDT` text [O-neg].
- [O] Both klogs are the 131,072-byte fixed window with 481 non-zero bytes, last non-zero at
  index `0x1E6`, and both hold only early-boot lines (`Initialize kprint log`, `start_task>`,
  `uipc_*`, the `[ADC_DEBUG]` pairs). The `klog.strings.txt` files contain no `ADAM` or
  `CAM_INIT` text [O-neg].
- [O] The two klogs are **not** byte-identical (156 differing bytes of 131,072). The decoded
  `[ADC0]`/`[ADC1]` timeout values differ (`1610`/`1076` us in arm 1, `1714`/`1108` us in arm 2).
  The other differing bytes were not decoded [U]. The klog is therefore not a byte-deterministic
  receipt; the gate, page, boot-time log and UNMAPPED list are the repeatable receipts [O].
- [O] The UNMAPPED lines in both `stderr.log` files are identical (`cmp` exit 0). The first is
  `a6700-cp: UNMAPPED write addr=0xf3410158 size=4 val=0x1 pc=0x0076ca86`; the last is
  `... write addr=0xf3510000 size=4 val=0x1000 pc=0x0076d16a`. There are 64 in each arm, the same
  CAM0 RdcL0 write as the E9315 baseline [O].

## 5. Boot progress: `ADAM_BOOT` ends between 20 s and 90 s

| Arm | Last lines of `boottime.strings.txt` |
| --- | --- |
| arm 1 (20 s) | `2: 125 M  LIF Init`, `2: 15 E  CAIF Task Initialize`, `1: 2F0 B  ADAM_BOOT`, `2: 3 M  LC start.` |
| arm 2 (90 s) | the same lines, then `1: 2F0 E  ADAM_BOOT` |

The earlier lines (kernel init, `USER_TSK_INIT1`/`2`, `tsk_init` call and act lines, `upm_cp`
task init) are identical in both arms [O]. Arm 2's log is one line longer (93 vs 92 lines) [O].

[I] The `ADAM_BOOT` end line appears between 20 s and 90 s, so the guest advances past the begin
line in that window. E9315 saw the same end line at 40 s. The end line is the last boot-time
marker in both arms; no later marker exists in the log.

## 6. The end condition is the runner's dump-then-quit window

- Both runs end when `dump_klog` sends `quit` on the private HMP socket after the `pmemsave`,
  so QEMU exits. `exit_status 0`, verdict `exited`, in both arms [O].
- The `stop` field is the first UNMAPPED write (`0xf3410158`, PC `0x0076ca86`) in both arms
  [O]. Under `--mmio-stop off` the access is logged and the run continues. It is not an execution
  stop, and this record does not treat it as one [O-neg, AGENTS.md E9211].
- No blanket timeout fired: `exited` rather than a timeout verdict in both arms [O]. The arms do
  not expose a numeric virtual time or wall time (the runner's printed summary line went to
  `/dev/null`) [U].
- H21: no generic head-freeze watcher is applicable to a CPU instruction stream here; the window
  is bounded by the runner's dump-then-quit, not by a guest-owned event [I].

## 7. Verdict

With the observer off, the E9315 configuration keeps the IDT TOP gate `0x17AF0D8` at 1, keeps
the cached word `0x17AF0E0 = 0xB03B003D`, keeps the `0x09139000` page resident, and does not
produce a `0x002F95A6` NULL read or an exception, through a 90 s window [O]. The boot-time log
advances past the `ADAM_BOOT` begin line to its end line in that window [O, with [I] for the
guest progress]. No `CAM_INIT` marker appears in any receipt, so `CAM_INIT` completion is **not
observed** [O-neg]. Whether `CAM_INIT` completes is [U]; it is not contradicted by any abort or
fault in the window.

## 8. Checks

Checks run for this record (read-only, no QEMU):

```text
cmp arm1/p09139000.bin <(head -c 4096 idt_cam.bin)                  # arm1 == idt_cam[:4096]
cmp arm1/gate.bin arm2/gate.bin                                       # exit 0
cmp arm1/p09139000.bin arm2/p09139000.bin                             # exit 0
cmp <(grep UNMAPPED arm1/stderr.log) <(grep UNMAPPED arm2/stderr.log) # exit 0
grep -ci '2f95\|IDT' arm1/stderr.log arm2/stderr.log                  # 0 0
grep -c UNMAPPED arm1/stderr.log arm2/stderr.log                      # 64 64
grep -ci 'abort\|fault' arm1/stderr.log arm2/stderr.log               # 0 0
wc -c arm1/cp-uart.log arm2/cp-uart.log                               # 0 0
```

Map check: `./venv/bin/python -m tools.research.knowledge_map build` and `check` are run in the
same change, and `./venv/bin/python -m unittest tests.test_knowledge_map -q` is the only test run.
Their results are recorded in the commit message's change set, not here.

## 9. Commands

```sh
cd "$(git rev-parse --show-toplevel)"
export QBIN=$PWD/artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-226a2520
# arm 1 (dump 20 s, timeout 45) and arm 2 (dump 90 s, timeout 101): the E9315 section 2 flag set
# with the rundir and the two bounds as the only differences
./venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/f25-a1-20261201T145024Z \
  --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window --cp-aif-window2 \
  --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5 \
  --preload 0x9a08e00=artifacts/a6700-boot/cp-fw/DmmCfg.bin \
  --preload 0xfe040050=artifacts/a6700-boot/analysis/cp-loader-exec/rec-table.bin \
  --preload 0xfe048800=artifacts/a6700-boot/analysis/cp-loader-exec/bksb.bin \
  --preload 0xfe049000=artifacts/a6700-boot/cp-fw/loader_spi.bin \
  --preload 0xfe080000=artifacts/a6700-boot/cp-fw/MIS.bin \
  --preload 0x9139000=artifacts/a6700-boot/analysis/idt-cam-preload-9315/idt_cam.bin \
  --cores 4 --timeout 45 --no-hmp-sample --mmio-stop off --dump-klog --dump-after 20 \
  --cp-backup-overlay artifacts/a6700-boot/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin \
  --cp-backup-overlay-sha256 3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e \
  --dump-mem 0x9139000:0x1000:p09139000 --dump-mem 0x17AF0D0:0x20:gate
# arm 2: the same, with --timeout 101 --dump-after 90 and rundir artifacts/a6700-boot/f25-a2-20261201T145024Z
# (short rundirs: the runner's hmp.sock path under the timestamp directory exceeded the AF_UNIX limit)
```

The rundir paths in the `summary.json` files are not these paths (section 2); the arms were
moved into `arm1/` and `arm2/` after the run [I].

## 10. Limits

- Model result, not device behaviour. `0x09139000` is a model address supplied by a preload, and
  the retail placement and loader consumption of `idt_cam.bin` remain [U] (E9313 section 5).
- The runner's printed summary line and wall times were lost (`stdout` to `/dev/null`); no wall
  time or numeric virtual time is claimed.
- The early klog is not byte-identical between arms (section 4). The gate, page, boot-time log and
  UNMAPPED list are the repeatable receipts.
- The `CAM_INIT` marker's existence, log sink and logging path are [U]. The E9312 section 5 CP log
  sink is also [U]. So "no `CAM_INIT` marker" is a negative observation about these logs only and
  is not a statement that `CAM_INIT` does not complete.
- The `summary.json` `uart_log`/`-serial` paths do not exist on disk (section 2). The arm
  directories are the surviving receipts.
- The first attempt's `OSError` text is not in the preserved receipt (section 0); it is [O] only
  from the runner traceback shown during that attempt.
- A 90 s window is a chosen bound [A]. The run ends at the dump, so a fault after the dump instant
  is not excluded [U].

## 11. Next boundary

The gate stays open to 90 s; `ADAM_BOOT` reaches its end line; `CAM_INIT` completion is not
observed. The next receipt needs a longer bound (for example 180 to 300 s), with the same
dump-then-quit end, so that the boot-time log and klog can show whether a `CAM_INIT`-side line
or a later boot marker appears.

A guest-owned end condition is the stronger boundary: a data abort after the `0x7B` check, or the
first post-check `IdtTopSetStateCommand` that reads gate `0x17AF0D8`. E9315 section 11 named
`--mmio-stop on` on the first UNMAPPED access after the check, but the first UNMAPPED access
(the RdcL0 write at `0xF3410158`) happens before the check, so `--mmio-stop on` would stop
there and not after the check. That route needs a different end condition [I]. Until a receipt
with a guest-owned end exists, the honest statement is: the gate is open, no abort is observed
through 90 s, `ADAM_BOOT` ends, and `CAM_INIT` completion is [U].
