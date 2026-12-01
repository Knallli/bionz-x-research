# E9359 - ILCE-6700 CP: the idle state is paced by inputs the standalone CP never gets; its log is queued, not printed, and its wake sources are real timers; with the AP link attached it sends only HELLO

Date: 2026-12-02. Scope: after E9358 (the store loop is a STRD memset past the model DRAM; with the window backed, the boot idles). Question: what does the idle CP await, is the idle the expected end state, and why is no milestone line printed.

Outcome: the idle is not a dead tick. Two real timers wake the cores (PPI 30 and PBL INTID 413). The sequencer's queue is fed by CP-internal NB/ADAM code. The milestone text is enqueued to a log channel, not written to the UART, so an empty UART log does not mean nothing was printed. With the AP reference peer attached (mmio-stop off, 90 s), the CP sends only its HELLO. The idle is therefore consistent with a standalone CP that waits for AP-originated input, but that is [I]: the co-simulation that would supply it was not run.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and runs

| Run dir (`artifacts/a6700-boot/`) | Flags | Purpose | Result |
| --- | --- | --- | --- |
| `f25-e9359-trace` | flag-on SPI, `cp-dram-window` (E9358 dram-on command), `-trace pl011_* -trace arm_gt_* -trace gic_set_irq -trace gic_update_bestirq`, 60 s | UART, timer, GIC events | 0 `pl011_write`; PPI 30 and INTID 413 assertions; timer re-arms |
| `f25-e9359-link` | `a6700_link_harness --side cp --peer protocol`, mmio-stop on (harness default) | link attach | HELLO only; CP ends at 0.35 s on unmapped `0xF3A2F804` |
| `f25-e9359-link2` (+ `.peer.json`, `.runner.out`) | CP runner `--cp-link`, `--mmio-stop off`, AP-role `ProtocolAPSession`, 90 s | link attach, CP runs on | peer: `remote_hello` CP, 1 frame RX, 1 frame TX (HELLO); no WRITE, BELL, READ_REQ or ERROR |

Binary: the `f25-e9358-dram-on` build (`2eba972788c2...`); the link runs use the harness's CP command (E9254 options) and the same binary.

## 2. Producers of the sequencer queue [O]

- Queue `0x92F00954` (sequencer receive, `0x155328`; a second use at `0x155722`) and TSK_ADAM mailbox `0x92F00978` (`0x158462`, `0x1584C6`, `0x158538`, `0x62BD88`) are built by movw/movt pairs. The task table `0xE8E0FC` has no reference.
- Sender of `0x92F00954`: `snd_msg` wrapper `0x6292E2`. Direct callers: `0x154B42`, `0x154BBA`, `0x154C0E`, `0x154E10`, `0x155148` (NB/ADAM region next to the sequencer) and the `0x62908E..0x6298CA` group.
- So the sequencer queue is fed by CP-internal NB/ADAM code. No hardware IRQ or link ISR reaches it in the callers traced. [I] An AP request would need a path into the same queue; none was found [U].

## 3. The milestone sink [O]

- `0x153F90` (the printer of `ADAM_BOOT`): allocates a record from pool `0x559190`, formats it, and enqueues it with `0xBCFBBC` (`b.w 0x558CEC`) on channel `sb = 0x8F013A`. It does not write the UART.
- `pl011_write` count in the 60 s trace: 0. `cp-uart.log` is empty in every run.
- [I] The milestone lines are queued, and their consumer (a log task, sink not identified [U]) has not drained them in the idle state. The empty UART is therefore not a missing `ADAM_BOOT`/`ADAM_READY` line.

## 4. Wake sources [O]

- Physical generic timer (timer 0): GIC PPI 30 (`irq 30`), 44,651 assertions in 60 s; re-armed with `TVAL 0x7B0`, `0x7A070`, `0x7FFFFFFF`.
- PBL timer channel 0 compare-match: INTID 413 (SPI line 381) on all CPUs, 5,962 assertions in 60 s (about 100 Hz). The image's static INTNO table names it (entry 83, handler `0x5F29D8`), and `cp-timer-irq=on` wires it.
- No other INTID fires in 60 s. Each wake runs the handler and returns to `wfi`.

## 5. Link attach [O]

- HELLO is exchanged in both link runs. With `mmio-stop on` (harness default) the CP exits on its first unmapped write at 0.35 s.
- With `mmio-stop off` for 90 s, the CP sends only its HELLO. No WRITE into CP_RING, no BELL, no READ_RESP, no ERROR. It keeps taking unmapped device writes (`0xF3A2F804`, `0xF3830xxx`) and keeps running.

## 6. Interpretation

- [I] The standalone CP has no AP. Its progress needs AP-originated input (a link request or the sequencer's message). With no peer traffic it idles, with ticks. That idle is the expected state of a standalone CP, but it is not verified.
- [O-neg] Nothing in this record shows the idle is an emulator defect: the timers, the handler and the wake-ups behave as the image programs them.
- [U] Whether a real CP boot emits `ADAM_READY`-like output to the AP before any input. The co-simulation (`--side both`, AP QEMU plus CP QEMU) is the test; it was not run in this record.

## 7. Limits and failures

- The AP-role session is a scratch script in the session scratchpad (not in the repository); it reuses `tools.research.a6700_link_harness.ProtocolAPSession` and writes `.peer.json`.
- One run per row. The harness's `--side cp` stops at 0.35 s because of its `mmio-stop on` default; the `mmio-stop off` run is the one that answers the question.
- The unmapped device writes (`0xF3A2F804`, `0xF3830xxx`) are not named. They do not block the idle in these runs.

## 8. Next boundary

1. The first AP-originated frame the CP expects: decode the CP link RX dispatch (bell ISRs INTID 290/289 and the CP_RING reader) into queue `0x92F00954` or the sequencer.
2. The log consumer task and sink: the receiver of channel `0x8F013A`.
3. The co-simulation: `a6700_link_harness --side both` with the AP QEMU, to see whether AP traffic moves the CP off the idle.

## Commands

```text
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/f25-e9359-link --side cp --peer protocol --qemu-timeout 150
venv/bin/python <scratchpad>/f25/link_session.py artifacts/a6700-boot/f25-e9359-link2 $TMPDIR/f25e9359.sock 90   # CP runner (--mmio-stop off) + ProtocolAPSession
QBIN=... venv/bin/python -m tools.research.a6700_cp_run ... (E9358 dram-on command) with -trace pl011_* -trace arm_gt_* -trace gic_set_irq (QEMU command line from summary.json, timeout 60)
```

Claim C993 in `docs/map/sources/qemu-a6700.toml`. It qualifies the E9357 and E9358 idle statements: the idle is paced by absent AP input [I], and the empty UART does not show that no milestone was produced.

## 9. Repository state for the concurrent F12 work

The F12 agent's `sony-a6700.c` work is in the same tree and uses these CP flags concurrently. The CP binary and its flags stay stable: `cp-ospi-flash`, `cp-pc-sample`, `cp-dram-window` are all default off, and no CP default changed in E9357–E9359. This record changes no source. The CP sources and runner flags are committed in `39d41813` (E9358).
