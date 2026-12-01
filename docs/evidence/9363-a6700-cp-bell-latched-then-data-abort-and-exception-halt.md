# E9363 - ILCE-6700 CP: a publish plus INTID 290 bell is latched by the GIC but not dispatched; the bell is followed by a NULL data abort on CPU 2 and an exception halt on the other cores

Date: 2026-12-02. Scope: the next boundary after E9361 (the AP never rings the bell in the co-sim). Question: does the CP need the bell, and what does the CP do with it. Numbered E9363 because F12 uses E9362 for its own runs.

Outcome: the bell works on the wire and reaches the GIC, and the bell is not what the CP needs to leave idle. A publish plus bell makes the CP take a NULL-pointer data abort on CPU 2, and the other cores then halt in the exception-halt loop that the earlier `wfe` spin was. Without link traffic there is no abort (150 s), so the abort is caused by the publish/bell path. Step 2 (log channel consumer) is not reached in this run.

Labels: **[O]** observed; **[I]** inference; **[U]** unknown.

## 1. Runs

| Run dir (`artifacts/a6700-boot/`) | Input | Extra | Result |
| --- | --- | --- | --- |
| `e9362-bell` | AP-role peer: first publish (32-byte descriptor from the co-sim WRITE #1, tail 1, flag 1) at 25 s, then edge BELL ch 0 | E9358 CP flags, `mmio-stop off`, 150 s | CP logs `BELL ch 0 -> INTID 290`; no handler sample |
| `e9362-trace` | same | + `-trace gic_update_bestirq -trace gic_set_irq` | INTID 290 latched and selected; CPU 0 mask 0 / running 0 |
| `e9362-int` | same | + `--trace-int` | `Taking exception 4 [Data Abort] on CPU 2`, `DFAR 0x0`, DFSR 0x807 |
| `e9362-noint`, `e9362-noint150` | no link | `--trace-int`, 60 s / 150 s | no data abort, no halt |

Binary: the `f25-e9358-dram-on` build (`2eba972788c2...`) plus the runner `--qemu-arg` pass-through (log-only, committed with this record). The publish test script is a scratch file in the session scratchpad (`bell_inject.py`, not committed).

## 2. Findings

1. **[O] The bell reaches the GIC.** `gic_set_irq irq 290 level 1` then `level 0` (the trace prints INTIDs).
2. **[O] It is selected but not taken.** `gic_update_bestirq cpu 0 irq 290 ... cpu priority mask 0 cpu running priority 0`. CPU 0's priority mask is 0 and an active priority-0 interrupt is not completed (2,847 CPU 0 entries with mask 0 and running 0; CPUs 1..3 normally show mask 248, running 256).
3. **[O] A NULL data abort follows on CPU 2.** ESR `0x25/0x9600007f`, DFSR `0x807` (translation fault), DFAR `0x0`, right after an IRQ return to sys mode at PC `0x5E957C`.
4. **[O] The wfe spin is the exception halt.** After the abort, CPUs 0, 1 and 3 sit at `0x62556C` (`wfe`). The code before the wait calls `0x5F9874` with the strings `"Exception detected from other core"` and `"%s loc\n"`, so the loop is the halt path of the exception handler, not a lock or an event wait. The earlier `[r6]` values are not a lock word.
5. **[O-neg]** No sample of the INTID 290 handler `0xBD2330` (289: `0xBD2348`) in any run; no `Exception detected` and no data abort without the bell (150 s).
6. **[O-neg]** No CP reply to the AP and no milestone line in any of these runs; `cp-uart.log` is empty.

## 3. What this means for the CP's need for a bell

- [I] The bell is not the trigger that leaves the idle state (E9358/E9359: the idle has no exception). Delivering it crashes the CP, which means the CP's bell or ring consumer needs state that the publish alone does not provide. That state (a control block, or a ring pointer that the AP would set before the bell, or a peer-ready word) is not set in the standalone CP.
- [I] Whether the real AP sets that state, and rings the bell only after it, is not answered by the co-sim: the AP's bank-A route flushes WRITEs and does not call the bell (E9361 section 4). The AP's doorbell is therefore not the decisive trigger in this configuration.

## 4. Limits

- The abort's faulting PC and the NULL pointer's source are not located; QEMU's exception log has no PC. The next step is a log-only exec window or a translation-fault hook, then decode of the handler `0xBD2330` / state machine `0x54F368` / `0xBC7370`.
- One run per row for the bell and trace variants.
- The log channel `0x8F013A` receiver (owner step 2) was not reached in these runs.

## 5. Repository and processes

- Runner `tools/research/a6700_cp_run.py`: `--qemu-arg` (repeatable raw QEMU argument, log-only) is added here. Defaults unchanged; no CP model behaviour changed.
- Process cleanup: all runs in this record exited on their own. The live QEMU processes at the end (pids 59986, 59987, run dirs `qemu-snapshots/...-e9362-svc033f`) are F12's, and were not touched.

## Commands

```text
venv/bin/python <scratchpad>/f25/bell_inject.py artifacts/a6700-boot/e9362-int <socket> 90 25        # E9362_INT=1 adds --trace-int
venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/e9362-noint150 <E9358 flags> --trace-int --max-wall 150 --stall-after 60
```
