# E9773 — The LIF sub-state writer is decoded: `0x3FE3C0` owns `0x194FD18`, its 0xB→8 step waits for the CA-notify flag (queue `0x928708A9`) that never fires in co-sim, and the retry driver is SYS_EVENT code 2 through the indirect dispatcher `0x504018` (a third caller of `LIF::StateMachine` that the static caller list misses); next stop: the producer of the LIF SYS_EVENT codes

- **Frontier ids:** F31 (row F31-H18 decided; new row F31-H19, the current stop). Continues E9772.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9773/` (scripts `scan_stores_off8.py`, `e9773_finding_run.sh`, `e9773_cold_run.sh`; receipts `ap-const-search.txt`, `mailbox-store-scan.txt`).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, Thumb), offline queries of the `e9772-c1` trace (`a6700_trace who-wrote`), rung RAM reads, and two QEMU co-sim runs without gdbstub. No camera, USB, SD or `/dev/mem` access.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown.

## 1. Runs and identities

| Run | Binary | Inputs and options | Epochs | Rungs |
|---|---|---|---|---|
| `e9773-f1` (finding run from rung, gates + `--watch cp:0x194FD10+0x10:w` + `--trace cp`) | `bins/lensdet-1521a1ee` (preset `e9772-head`, rung ACCEPTED via exact-binary, sha256 `1521a1ee...`) | rung `e9772c-e34002`, CP Backup `ms-lg` (sha256 `942a3723...`) | 34002..34800, reached, 9.2 s | none |
| `e9773-c1` (bounded cold finding run, `--trace cp`, watches `cp:0x194FD10+0x10:w`, `cp:0x11E1300+0x10:w`) | `bins/lensdet-1521a1ee` | cold reason: the decisive window precedes every pinned rung and f1 showed the park; CP Backup `ms-lg`, models default on incl. `cp-lens-detect-open` | 1..22500, reached, 248 s | none |

Gate files: `artifacts/a6700-boot/gates/e9773_cp_gates.txt` (sha256 `7465b17bd8efcfe6...`, 11 gates), `e9773_cold_gates.txt` (sha256 `8a7eb2298438f1cc...`, 16 gates). Positive control `ctl_cp_sys_ev_notify` fired in both runs (141 / 3987 hits). Run dirs: `~/a6700-runs/e9773-f1`, `~/a6700-runs/e9773-c1`; RUN_NOTES paragraphs RN-2026-12-10-e9773-f1 / -c1.

## 2. The sub-state machine and its 0xB→8 step ([O], static)

- `LIF::StateMachine` (`0x3FD7BC`) owns the state word `0x194FD10`; the sub-state word `0x194FD18` is written only inside `FUN_003FE3C0` (single call site `bl` at `0x3FDE22`, caseD_2). In the detach cases (`0x3FE494`, dispatched on state−1 via `tbh`): sub-state 0 → lens-power-down teardown → sub-state 0xB (store `0x3FE648`); sub-state 0xB → `FUN_004001B4(0)`; when it returns 1: `0x194FDA4 = 0`, **sub-state := 8** (store `0x3FEA96`), else the retry counter `0x194FDA4` increments to 100 and the code logs the string at `0xF61E74` (power-off request TIME OUT) and returns without resetting anything.
- `FUN_004001B4` (CA-logic power request): with byte `0x194FD49 == 1` it returns 1 only when flag byte `0x1A64467 == 1` and `0x194FD4B == 0x194FD4A` (then `0x194FD4B == param` gives the immediate 1); otherwise it returns 0 (common fail path `0x400264`). With `FD49 == 0` it returns 1 directly. On a state change it posts a 5-byte message to CP queue `0x92870849`; that queue's receiver (`FUN_00BF1E0A`, registered by `FUN_00BF2288`) forwards to `FUN_00730C30`, the actuator side over queue `0x901502C7` (reply byte 0x23/0x24).
- Flag `0x1A64467` is zeroed by the register function `0x3FD6D0` (and the unregister function `0x3FD74C`) and set to 1 only by handler `0x3FD4C8`, registered on CP queue **`0x928708A9`** (buffer `0x194FD74`): the first message sets `0x194FD4A = 0x194FD4B = msg[3]` and the flag; later messages update `0x194FD4B` only.
- The only CP posting site of `0x928708A9` is `FUN_00BF3C4A` (posts a zeroed 20-byte message, so `msg[3] = 0` → after the first notify `0x4001B4(0)` would return 1 immediately), gated by `[msg+0x186] == 1`. `0xBF3C4A` sits with `0xBF3B9A` / `0xBF2EF2` in a **static handler table** (words at `0xE82450..0xE82458`, table start ≈ `0xE82234`, no RTTI, no construction site, no xrefs to the address; the holder region around `0xE81F88` does not decode in Ghidra). The handlers report pin state (`[msg+0x184]` index, `+0x185` value, `+0x186` valid) into a 12-byte state block and diff it against a snapshot getter (`FUN_00BFC69E`) — a CP board pin / CA-state monitor. Producer of that message: [U].

## 3. Timeline of the park ([O], `e9772-c1` lastw + `e9773-c1` gates)

- `e9772-c1` lastw (offline `a6700_trace who-wrote`): state last store `0x3FDBEA` (detach block, 0x13) ~22007; sub-state last store `0x3FE648` (0xB) ~22007, 3 stores total; retry counter 102 stores, last `0x3FECFE` value 0x64 ~22116. Mailbox `0x11E1300`: **1 store in the whole run** (boot init `0x6129BC`, value 0). `0x194FD49 = 1` from boot init ~332; tick gate `0x10D6AE4 = 1` from ~332 (`0x400D0A`); notify-flag word `0x1A64464`: last store is the register function's zero ~332 — **the flag is never set in the whole cold run**.
- `e9773-f1` [O-neg]: all 11 path gates zero in 34002..34800 (control fired) — from epoch 34002 the machine is fully parked; the decisive window is earlier.
- `e9773-c1` (epochs 1..22500): detach block and state-0x13 store once at 22038; sub-state 0xB once at 22038; `0x3FE3C0` entered 102 times and `0x4001B4` called 101 times in 22038..22139; retry counter hit the cap at 22138; sub-state 8, the notify handler, the flag store and the `0xBF3` handlers: zero hits in the whole run.

## 4. The retry driver: SYS_EVENT code 2 through `FUN_00504018` ([O])

- `e9773-c1` SM_ENTRY register split: **event 1 ×514** (r14 `0xA7A9A3`, `FUN_00A7A990`, the periodic tick under `0x10D6AE4 == 1`); **event 2 ×101** and events 8/9/10 ×1, all with **r14 `0x50408F`**.
- `0x50408E` is the indirect `blx r3` of **`FUN_00504018` — the SYS_EVENT dispatcher task** (string `SYS_EVENT START` at `0x504090`; it receives events with `FUN_005E15D0(queue, buf, -1)` and calls the registered handler with the event argument). `LIF::StateMachine` is a registered SYS_EVENT handler for codes 1/2/8/9/10 with argument 0xFF — this is why the static caller list (Ghidra: 2 callers) misses it. **Lesson: the caller census of a handler reached through the SYS_EVENT table is not complete from static xrefs alone.**
- In `StateMachine`, `case 2: break` falls straight into caseD_2, so each event-2 message runs `0x3FE3C0` once — the retry loop is event-2 driven, not event-1 driven. Event 1 in state 0x13 with sub-state ≠ 8 is a dead end by instruction-level path (`0x3FDAA6` → `0x3FDC86` → `0x3FDC9A` → `0x3FDD3C` mask `0x90001` → `0x3FDD54` → mailbox case 0 `0x3FDDA0`: `cmp r4,#0` → `b 0x3FDE96`).
- After the 100-cap timeout nothing re-drives the machine in the co-sim window: no event-2 producer posts again, the mailbox stays 0, the notify path never runs. On real hardware the re-drive is presumably an external action (AP link message, lens/user action) — [U].

## 5. Producer searches ([O-neg], scopes given)

- `a6700_binsearch consts` for `0x92870849`, `0x928708A9`, `0x901502C7` over AP user space (`usr_full`: bin/lib/kmod/...) and over `av-cam.bin` (`--arch arm+thumb`): no construction sites (receipt `ap-const-search.txt`; the tool takes `--file`, not a positional path — the first failed attempt is kept in the receipt). Caveat: `lib/appFw.so` is AArch64; the consts scan decodes Thumb only and saw mov-half partials only (6 sites for `0x92870849`), so an AP-side producer via appFw.so is not excluded.
- Mailbox `0x11E1300` base-window store scan (`scan_stores_off8.py`, whole image, receipt `mailbox-store-scan.txt`): no `movw`/`movt`-base store sites; combined with the lastw record (1 store, boot init) the mailbox writer is not a literal-base store in this image — [U] whether it is written at all on real hardware (it may be a service-only command block; cases 4..9 force LIF states directly).

## 6. Conclusions and next boundary

- **F31-H18 decided:** the writer of `0x194FD18` is `0x3FE3C0` (only), the 0xB→8 step waits for the CA-notify flag (`0x1A64467` via queue `0x928708A9`), the retry driver is SYS_EVENT code 2 via the indirect dispatcher `0x504018`, and in the co-sim lineage neither the notify producer nor any post-timeout re-drive exists. E9772's "event 1 moves on only when sub-state is 8" is corrected: event 1 is the dead end; event 2 is the retry driver.
- **F31-H19 (new stop):** name the producer of SYS_EVENT code 2 (and 8/9/10) for the LIF handler — gate the SYS_EVENT post path (`0x1E396C`, the control gate) with `regs=r0,r1,r14` over a bounded run through the 22038..22139 window (cold, as no rung covers it), and find the registration site that subscribes `StateMachine` to codes 1/2/8/9/10. Then: what re-drives LIF after the timeout on real hardware.
- Repeatability: `e9773-f1` and `e9773-c1` are single runs; their gate files and run specs are preserved. The static claims are reproducible from the cited addresses.