# E9343 - `a6700_run` early-exit gates (success, fail, stall, max-wall) and the stall window for kernel boots

Date: 2026-12-01. Scope: tooling only. `tools/research/a6700_run.py` gains observer-free stop gates, a
verdict field and a bounded run log; one unit test; the session-setup subsection. Two observer-free
guest runs of the E9334 configuration exercised the stall gate. No camera, USB, SD, `/dev/mem`, gdbstub,
single-stepping, HMP socket or exec/in_asm trace. No emulator source change; `sony-a6700.c` untouched.

Labels: **[O]** observed (run output, test run); **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Inputs and identities

| Item | Identity |
| --- | --- |
| QEMU binary | `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-d4018161` (QEMU 10.0.0), the E9334 binary. Chosen over the newest snapshot so the known stall is reproduced on its own binary. |
| Base eMMC | `artifacts/a6700-boot/emmc-full-live2.img` through `A6700_EMMC`, fresh qcow2 overlay per run |
| Machine flags | E9334/E9337 flags (`gpe-execute=on` ... `cp-adf-status-reply=on`), `-smp 4 -m 4G`, `-icount shift=1,sleep=off`, `-monitor none` |
| Kernel / DTB / initrd / Backup / av-cam | `artifacts/a6700-boot/{vmlinux.bin,cxd90057.dtb,initrd.img}`, `run/fat/Backup.bin`, `av-cam.bin` (unchanged) |
| Run directories | `artifacts/a6700-boot/e9343-stall-gate-01/` (stall 20 s), `artifacts/a6700-boot/e9343-stall-gate-02/` (stall 120 s) |

## 2. What changed (`tools/research/a6700_run.py`)

- `--stop-on-uart REGEX` (success-marker), `--fail-on-uart REGEX` (repeatable, fail-marker; no default
  patterns: the tool had none, and the `go.sh` tripwire regex lives only in untracked run templates).
- `--stall-after S` (stall; off by default): no new uart bytes for S s, measured from the last byte growth
  (partial lines count).
- `--stall-kill` is kept and reported as `head-freeze` (gate-table deadline miss, unchanged logic).
- `--max-wall S` (default 120 s, was 200 s); `--timeout` is kept as the old alias.
- log-cap: `uart0.log` or `run.out` above 64 MiB ends the run (a cap by stopping, since QEMU holds the
  file descriptor and a truncate would leave a sparse file that keeps growing). This verdict is an addition
  to the list the owner named.
- `verdict`, `verdict_reason`, `returncode` and `stop_rules` in `summary.json`; `verdict=...` on stdout.
- The QEMU process tree is terminated with TERM, a 5 s grace period and then KILL (POSIX process group);
  Windows uses `taskkill /T /F`. The stop rules are pure (`StopRules`), with the clock passed in.
- The old gate thread became `monitor()` in the main thread, so one tailer serves gates and stop rules.

## 3. Verification

- `./venv/bin/python -m unittest tests.test_a6700_run tests.test_a6700_gates -q`: 18 tests OK. The new
  test `test_stop_rules_on_synthetic_streams` covers fail-over-success precedence, the stall boundary
  (19.9 s silent does not fire, 20 s fires), max-wall, log-cap, head-freeze pass-through and the
  all-off default. [O]
- `--help` renders the new flags. [O]

### 3.1 Run 01: stall after 20 s (`e9343-stall-gate-01`)

Command: `--stop-on-uart NO_SUCH_MARKER_E9343 --stall-after 20` (negative control: the stop cannot come
from the marker). Result: `verdict=stall`, `no uart bytes for 20.2 s`, wall 74.8 s, last guest stamp
t=15.440859 (`FAT-fs (cnflasha22) ... not properly unmounted`), 429 lines, 33,559 B. QEMU was terminated
(no QEMU process of this run left). [O]

The guest did not stop there. Silence of 20 s at guest t=15.44 s was a slow phase, not the end.

### 3.2 Run 02: stall after 120 s (`e9343-stall-gate-02`)

Same command with `--stall-after 120 --max-wall 300`. The uart reached `[UDTR_MEDIA] end` after 454
lines and 34,916 B, the same endpoint as E9337 ctl3/ctl4 (E9337 section 2 table: 34,916 B, 454 lines). It then
stayed flat. Result: `verdict=stall`, `no uart bytes for 120.1 s`, wall 239.4 s, returncode 0 (QEMU exit
on TERM). The stall starts at about 119 s wall, close to E9337's stall start at 117.5 s wall. [O] for the
byte count, line count, verdict and wall times; the wall time of the last line is [I] from the 120 s
window. Repeatability: one run per arm; no repeat. [A]

### 3.3 Map check

`./venv/bin/python -m tools.research.knowledge_map check` fails before and after this change with
`9342-a6700-caminit-observer-free-180-300.md belongs to no map area`. The cause is the uncommitted
`docs/map/sources/qemu-a6700.toml` edit of another agent, which this record does not touch. This record
is not registered in any `records` list, for the same reason. [O]

## 4. Conclusions

1. The stop gates work: a stall is detected and QEMU is terminated, with the verdict and the wall time
   written to `summary.json`. [O]
2. **The 20-30 s stall window suggested in the request is too short for this boot.** A 20 s silence at
   guest t=15.44 s was followed by more output, so `--stall-after 20` gives a false stall there. The
   session-setup doc and the tool help recommend 120 s or more for kernel boots. [O] for run 01 and run 02.
3. The E9334 stall reproduces from the same binary and base image as E9337 (34,916 B, 454 lines, endpoint
   `[UDTR_MEDIA] end`). [O]

## 5. Next boundary

- Use `--stall-after 120 --max-wall 300` for the E9334 stall in the F28 work instead of a 480 s timeout.
- A success marker for a specific milestone is still missing. The F28 next step is the boot-CPU PC sampling
  of E9337, which needs an observer and therefore its own go-ahead; the gates here do not change that.
- Map registration of this record waits for the `qemu-a6700.toml` edit of the other agent to be committed.
