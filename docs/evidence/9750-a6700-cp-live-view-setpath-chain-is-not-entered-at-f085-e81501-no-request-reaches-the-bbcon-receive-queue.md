# E9750 — The CP bbcon chain from the receive queue to the 0xB1 SetPath is decoded, and no request reaches it at f085-e81501 (run e9748-g1)

- **Frontier ids:** F31 (row F31-H8 updated, new row F31-H9). Continues E9745 and E9737.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9746/notes.md` and `artifacts/a6700-boot/analysis/notes/e9747/notes.md` (with its receipts `const_149.txt`, `const_b1_hits.txt`, `const_q747.txt`, `vcall1c_all.json`, `vcall1c_exechandler.json`). Working ids, not material evidence; this record consolidates them. The run name stays `e9748-g1` (the number E9748 was a working id of the gate file).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` plus one finding run (log-only gates, no gdbstub) whose result is taken from the coordinator brief. No camera, USB, SD or `/dev/mem`. Ghidra ports read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope stated), [I] inference, [A] assumption, [U] unknown.
- **Identities:** CP `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, sha256 as in E9737). Run `e9748-g1`: rung `f085-e81501`, preset `f085-head`, `--cp-opt cp-vph-pnl-frame=on`, gate file `artifacts/a6700-boot/gates/e9748_cp_gates.txt` (local, git-ignored; sha256 `00d149de10c25ffd34545974e1f60856aafca997eb01c4756c1ef759be0d13bd`), `--epoch 84000 --budget 85`. Command: `python -m tools.research.a6700_gate_run --rung f085-e81501 --preset f085-head --cp-opt cp-vph-pnl-frame=on --gates-cp artifacts/a6700-boot/gates/e9748_cp_gates.txt --epoch 84000 --budget 85`. The run store (WSL, run `e9748-g1`, summary `e9748-g1.gate.json`) is not visible on the host that wrote this record; the hit counts are taken from the brief [O from brief].

## 1. The decoded chain (static, [O] unless marked)

All addresses are CP image addresses (Thumb).

| # | Address | What it is |
|---|---|---|
| 1 | `0x1BBDD8` | `FunctionMessage.cpp` ReceiverTaskFunc (string `[DISP]:ReceiverTaskFunc dst_id`). Loops on `osal rcv` of queue `0x92840747` (`bl 0x559334`, r2 = -1) and reaches the businessif call at `0x1BBEEA` via a `tbh` on r5 (cases 0 and 1; table base `0x1BBEAA`). The old ledger name `CP_irq_demux_task_9284_0747` was a misnomer (E9663 saw the id table of this task; the function is the generic receiver). |
| 2 | `0x1BBEEA` | `bl 0x1C2204` with r0 = message, r1 = `sl`, r2 = 1 (case 0) or 0 (case 1), **r3 = 0** in both cases (`movs r3,#0` at `0x1BBEE8`). Selector source of r5 is [I]. |
| 3 | `0x1C2204` | `bbcon/api/bbcon_api_businessif.cpp` entry (string `0x1C29D4`). Reads the request type `ldrh [req,#2]`: `< 0x300` goes to a sub-switch at `0x1C22E0` (tbh at `0x1C22EE`), `0x300..0x346` to a tbh at `0x1C224C`, `0x400..0x42A` to a tbh at `0x1C23E6`, others to the FATAL default `0x1C29C0`. |
| 4 | `0x1C27BC` | Arm for request type **0x0149**: `movs r0,#0xb1; str r0,[sp,#0x1c]; b 0x1C28D2`. |
| 5 | `0x1C28D2` tail | Builds a 28-byte record: word0 = 0 (EventDispatcher index), word1 = 0xB1, word2 = `sl`, word4 = `req` only when the caller's r8 (= r3) is 1 (store `0x1C28DE`). Sends it with `bl 0x1C0E64` to queue **`0x92840748`**, length `0x1C`. |
| 6 | `0x1C0E64` | Sender: allocate (`0x559190`), copy (`0x612240`), OSAL send (`0x558AC4`) [names from call shape: I]. |
| 7 | `0x1C35A0` | `bbcon/tsk/tsk_bbcon_sequence.cpp` task: receives queue `0x92840748` (`bl 0x559334` at `0x1C35D0`, result checked at `0x1C35D4`), calls `0x1BE620(ctx, msg)` at `0x1C35EE`, then frees the buffer (`0x55928C`). |
| 8 | `0x1BE620` | `bbcon/EventDispatcher.cpp`: `idx = msg[0]`, `h = table[idx]` (`ctx + idx*4 + 4`); `h == 0` logs an error, else vcall slot 0 of `h` with `msg+4`. |
| 9 | `0x6879EE` | `ExecModeHandler` vtable `0xCF621C` slot 0 (word `0xCF621C` = `0x6879EF`): if `0x1C013C([this+0x14]) != 0` return 1, else vcall slot 1 (`0x687A0C`, body [U]). Slot 7 (`0xCF6238` -> `0x687958`) loads `[handler+4]` and tail-branches to `0x1BE59C`. |
| 10 | `0x1BE59C` | `BBconEventQueue::enqueue`: copies 6 words into the ring at `obj+4 + head*24`, head at `+0x4B8`, tail at `+0x4B4`, capacity 0x32 (string "Queue Full!" at `0x1BE5F8`). |
| 11 | `0x1BE66C` | `ExecModeHandler` slot 5 `executeEvent` (E9746): if `[msg+0xc] != 0` tail-branches to `0x1C0EF0` (ThroughEventExec dispatcher). Slot-5 word is `0xCF6230`. |
| 12 | `0x1C0EF0` -> `0x1C15C2` | Event `0xB1` arm: flag getter `0x68FC20`; flag != 1 goes to `0x1C1CE0` and the SetPath wrapper `0x1CBD5C` (E9745, E9746). |

- The six-word BASEBAND_EVENT that `executeEvent` receives is `record + 4`: `[+0] = 0xB1`, `[+4] = sl`, `[+0xc] = req` (valid only when r8 = 1). [O]
- **Payload caveat [O] / [I]:** both `0x1BBEEA` call sites pass r3 = 0, so the store at `0x1C28DE` is skipped and `[msg+0xc]` stays a stale stack word for requests coming from ReceiverTaskFunc. The other caller of `0x1C2204` is at `0x691F48` in fn `0x691E8A`; whether it passes r3 = 1 was not examined [U]. The E9746 reading "payload = request" holds only for r3 = 1 callers.
- `0x1C1D8C` (reached from `0x1C0258`) is a reply switch that sends ids `0xAD..0xB3` through the local send `0x68939E`. Its `0xB1` arm (`0x1C1F9E`, `movs r2,#0xb1; bl 0x68939E`) does not produce the SetPath. [O]
- The old E9746 statement that queue `0x92840748` is not supported is corrected: it is the output queue of the businessif sender (`0x1C28EC` -> `0x1C0E64`), consumed by `tsk_bbcon_sequence`. [O]

## 2. Flag word `0x01A1677C` (E9746) [O unless marked]

- Getter `0x68FC20` returns the byte at `0x01A1677C`. Writers: `0x1D3CF4` (stores its argument, in fn `0x1D3C68`, which logs "CameraLess Debug : ON/OFF" and "Set_CameraLess_Debug"; only caller `0x69A1FE` in fn `0x69A1EE`) and `0x68EE1E` (stores 1 in fn `0x68ECFE`, only when config key `0x02840001` read by `0x1D82A8` has bit 0 set; `0x68ECFE` is reached from `0x1CD880` "InfraBB Start(%d)" through `0x68ECE2`). Readers: `0x1C15C2`, `0x1CDAA4` and `0x1CDB22` (in fn `0x1CD924` `InfraBB::MetaTcManager::MetaTcMgrTask`), `0x1B1D82` (fn `0x1B1B1C`, not analysed), `0x1D2ED0` (fn `0x1D2634`).
- **Run data [O]:** `a6700_ram --rung f085-e81501 --cp 0x01A1677C` gives flag = 0, so the SetPath branch (`bne.w 0x1C1CE0`) is the one that would be taken. The meaning of value 1 (local send `0x68939E`, no SetPath) and the "CameraLess" attribution of the flag are [I]: the name comes from the string of one writer, not from a typed field.

## 3. Run e9748-g1 [O from brief]

- Positive control `ctl_cp_sys_ev_notify`: 299 hits. `E9748_SETPATH_EXEC` (`0x6E6BA0`): 150 hits, the parked boot item, as in e9742.
- **Zero hits [O-neg, window epochs 81501..84000, log-only, rung f085-e81501, cp-vph-pnl-frame=on]** at all 14 chain gates: G1 `0x1BBDF4` (ReceiverTaskFunc after the receive), G2 `0x1BBEEA`, G3 `0x1C2204`, G4 `0x1C27BC` (0xB1 arm), G5 `0x1C28DE`, G6 `0x1C0E64`, G8 `0x1C35D4`, G9 `0x1BE620`, G10 `0x6879EE`, G11 `0x687A0C`, G12 `0x1BE59C`, G13 `0x1BE66C`, G14 `0x1C0EF0`, SENDVEF `0x1CBD5C`.
- `cp_waits` (E9744 notes, same rung): task `0x020` (entry `0x685A5E`) sleeps on queue `0x747` and task `0x021` on queue `0x748`. [I] These are the bbcon receive and sequence tasks (queues `0x92840747` and `0x92840748`); the entry `0x685A5E` is a wrapper that reaches `0x1BBDD8` [U, not decoded].
- [I] The live-view SetPath chain is not entered because no request reaches the bbcon receive queue `0x92840747` in the window. G1 is the earliest gate and it has no hit, so the zeros downstream follow from it; the downstream gates carry no independent information about the chain's correctness. The zero at G1 does not say who should have posted the request: the CP queue `0x92840747` is a common CP input (265 construction sites of the constant, E9747) and the type-0x0149 producer is not identified.
- Limit: one window of 2500 epochs from one rung; absence is not shown for other windows or configurations.

## 4. Producer of request type 0x0149 [U]

- `a6700_binsearch consts 0x149 --cp --only-hits`: 23 sites (`const_149.txt`). None lies within 0x300 bytes of a `0x747` send; the one in the bbcon area (`0x6886B2`, fn `0x6886A0`) is a log tag (`movw r1,#0x149; bl 0x69A4CE(4, 0x28, ...)`), not a message type. [O-neg, static]
- [I] The 0x0149 type is either copied from another message or arrives by AP uipc through a CP forwarder. Next static step (assigned to E9749): the writer of `[req+2]` among the CP senders of queue `0x92840747`.
- Not resolved: caller `0x691F48` (r3), ExecModeHandler slot 1 body `0x687A0C` and filter `0x1C013C`, the dequeue consumer of the `BBconEventQueue` ring (the caller of slot 5), and the AP name for 0x0149.

## 5. Tool friction

Logged in `docs/a6700-cp/DEV_FRICTION.md` (F-177 to F-183); the old note section lists are superseded by those entries.

## 6. Ledger

Names added or changed in `docs/map/annotations/cp.toml` (evidence E9750) are listed in the commit message. Items kept out of the ledger because the name would be a guess: the flag semantics ("CameraLess" is one writer's string), the slot-1 body `0x687A0C`, the helper names behind `0x1C0E64` (`0x559190`, `0x612240`, `0x558AC4`; shape-only, [I]).

## 7. Next boundary

Find the producer of request type `0x0149` (writer of `[req+2]` among the CP senders to queue `0x92840747`), and whether the AP sends it through uipc. Do not repeat the chain run until a producer hypothesis exists; a run without a change in the input path returns the same zeros.

## 8. Provenance

Map claims C9349 to C9353 (`docs/map/sources/qemu-a6700.toml`); frontier rows F31-H8 and F31-H9.
