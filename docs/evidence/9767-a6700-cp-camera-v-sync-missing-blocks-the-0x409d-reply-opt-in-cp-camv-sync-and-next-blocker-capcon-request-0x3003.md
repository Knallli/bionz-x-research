# E9767 — The AP does start the rec-still transition from rung e9590; it stalls on the CP reply of command 0x409D, which needs the camera V interrupt on event unit 0 (missing hardware model). Opt-in model `cp-camv-sync`; next blocker: capcon request 0x3003

- **Frontier ids:** F31 (rows F31-H9 and F31-H10 refuted as stated; new rows F31-H12, F31-H13, F31-H14). Continues E9755.
- **Source notes:** none; gate files `e9766_*` and `e9767*` under `artifacts/a6700-boot/gates/` are working inputs of this record (E9766 is a run prefix only, not a record).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` and `appFw.so` (2.00), stored rung RAM reads, four finding runs from rung `e9590` (log-only gates, no gdbstub, no probe, no poke). No camera, USB, SD or `/dev/mem`. Ghidra ports read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope stated), [I] inference, [A] assumption, [U] unknown.
- **Identities:** CP `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`). AP `appFw.so` 2.00 (sha256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`); Ghidra VA = ELF VA + 0x100000. AP addresses below are Ghidra addresses unless marked ELF.
- **Runs (all: rung `e9590`, preset `f085-head`, `--cp-opt cp-vph-pnl-frame=on`, `--trace both`, `python -m tools.research.a6700_gate_run`):**

| Run | Binary (sha256) | Extra CP option | Epochs | CP gate file (sha256) | AP gate file (sha256) |
|---|---|---|---|---|---|
| `e9766-g1` | preset binary | - | 32900..36500 | `e9766_cp_gates.txt` `555bf161…04fb5510` | `e9766_ap_gates.txt` `0afc346d…dbf809bb` |
| `e9767-c1` | `bins/camv-64a8b813` (`64a8b813…cfe02525`, emulators `8f9a96b`) | `cp-camv-sync=on` | 32900..38000 | `e9767_cp_gates.txt` `a1a01b10…c891b637` | `e9767_ap_gates.txt` `c24052b7…aeb9fd24` |
| `e9767-c2` | `bins/camv-89f2ffab` (`89f2ffab…1a04b4ae`, intermediate tree) | `cp-camv-sync=on` | 32900..38000 | `e9767c2_cp_gates.txt` `fcc09432…2b876cab` | as c1 |
| `e9767-c3` | `bins/camv-d6ea5f05` (`d6ea5f05…84e471b2`, emulators `0724702`) | `cp-camv-sync=on` | 32900..38000 | as c2 | as c1 |

  All four: harness verdict `reached`, rung load accepted by layout comparison, positive control `ctl_cp_sys_ev_notify` hit. Runs c1 and c2 are failed model contracts (sections 4 and 5); their receipts are kept.

## 1. Corrections to E9755 (F31-H9, F31-H10)

1. **The AP does run the mode transition.** Run `e9766-g1` [O]: `sequence_mode_transition` is created with kind 0x25 (~35088), `run()` `0x35096EC` runs (~35111), `enter_rec_still_mode_proc` `0x35008FC` runs (~35130) and `vef_set_path` `0x35AE6F0` is called with value 1 (~35132). The CP receives the request of type 0x0149 and runs SendVEF (`0x1CBD5C`, ~35135). Run c3 repeats this at ~35105/35125/35128 and ~35134.
2. **So F31-H9 and F31-H10 are refuted as stated.** Their [O-neg] results (runs `e9748-g1`, `e9754-g1`) hold only for the window 81501..84000: the transition and the 0x0149 request happened about 46,000 epochs earlier. The E9755 reading "the AP never starts the transition; it waits on something after ~81684" is withdrawn. The assumption that the transition needs a "Map (5)" step first has no support.
3. Gate `E9767_HS_INT` (`0x4D07E8`) in the gate files of this record is not the int_HS handler; the int_HS handler is `0x4D0458` (section 3). `0x4D07E8` is the next function (registered on unit 2, input 0x13) and has 0 hits in all four runs [O-neg].

## 2. Where the AP stalls without the model [O unless marked]

- `enter_rec_still_mode_proc` waits in `model::i_sequence::await<unsigned,unsigned>` `0x33754A0` (call at ELF `0x340264C`); the return site ELF `0x3402650` has 0 hits in all four runs [O-neg, windows above].
- The awaited async step is the one that logs `'EV CamReady'` (`0x34F6640`). It calls, in order: `0x3598C44` (wrapper of `infra_wrapper_imaging::detail::set_crank_control_mode` `0x3601F24`), `0x34F22CC`, `0x3598C84`, `0x3598A84`, then the log call.
- `set_crank_control_mode` sends a synchronous request `{0x409D0005, ...}` to CP queue `0x90030001` (`0x35F2360`). In `e9766-g1` it is sent at ~35285 and its return gate (ELF `0x35020A8`) has 0 hits to epoch 36500 [O-neg].
- CP side: ReceiverTaskFunc `0x4A7DC4` (queue `0x90030001`) routes message type 5 to the dispatcher `0x351BA0` (handler table `0x10CA508`, 0x14 per entry `{pid, exec, 0, 0, check}`; flag table `0xD7182C`). Command 0x409D = `SET_CRANK_CONTROL_MODE`: check `0x356E84`, exec `0x34D08C`. The exec registers a **deferred reply** with `0x3491A0(pid, seq, src, cb 0x34D141)`: record "next" at `0x15C0080`.
- The deferred reply needs two per-frame steps:
  - `0x8BF768` (called from VD_Pre `0x4CB524` at `0x4CBB08`) moves "next" to "current" (`0x15C0070`);
  - `0x8BFB7E` (called from `0xB03798`, the function behind `0xB131E6`) calls the callback and sends the reply through `0x8BF428`. `0xB131E7` is posted to the worker object `0x19B6224` by HS_Main `0x4CDF60` at `0x4CED94`.
- VD_Pre and HS_Main are registered by the camera V handler **CamV `0x4CAB38`** (`SyncTask.cpp`; strings `'FW: CamV [%d]'`, `'int_HS0'`), which "Liro Start" `0x4AAF3C` registers at `0x4AB5CE` with `0x795736(slot 0, event 0x16, 1, {.., 0x4CAB39, ..})`: **event unit 0 (`0xF4830000`), channel 0, input 22**.
- Rung RAM (`e9590` and `f085-e81501`, `a6700_ram`): `0xF4830040 = 0x16`, `0xF48300B8 = 1`, `0xF4830010 = 0x29`, status 0; the CamV once-byte `0x1A679DB = 0`; at `f085-e81501` the record `0x15C0080 = {0x409D0001, 0x80000027, 0x80020002, 0x34D141}`: the reply was still pending 46,000 epochs later. In `e9766-g1` no gate of CamV, VD_Pre, HS_Main, `0x8BF768`, `0x8BFB7E` or `0x34D140` has a hit [O-neg].
- [I] **Blocker: nothing raises the camera V event on unit 0 (INTID 0x25), so the CP never completes the deferred reply of 0x409D and the AP's rec-still entry never finishes.** This is a missing hardware model, not a firmware state.

## 3. Event unit and SyncTask decoding (static, [O])

- Three identical units `0xF4830000 / 0xF4840000 / 0xF4850000` (table `0xD4E3EC`); init `0x795804`. Per unit: `+0x04` status, `+0x08` write-1-to-clear, `+0x0C` mask, `+0x10` enable, `+0x20+4k` channel latch, `+0x40+4k` input select, `+0x60+4i` input control, `+0xE0` counter (read by `0x7955DE`), `+0xF4` timer status, `+0xF8` timer enable, `+0xFC` timer write-1-to-clear, `+0x110+8k` timer mode, `+0x114+8k` timer value (`0x271178`).
- Event ISR `0x7958BE(unit)` (stubs `0x7958B8/0x795914/0x79591A` = INTID 0x25/0x27/0x29, name table `0xE8CB98`: `INT_NO_FRC0..2`): reads status, clears it, calls each channel's handler through `0x7956F6`, which passes the **channel latch** (`0x2710E0`: `+0x20+4k`) in r1.
- Timer ISR `0x795926(unit)` (stubs `0x795920/0x795984/0x79598A` = INTID 0x26/0x28/0x2A, `INT_NO_RTG0..2`): per set bit of `+0xF4` stops the timer, clears it and calls the slot handler through `0x795A4E`, which passes the **armed value** (`[slot+8]`) in r1.
- `0x7957C4(slot, value, mode, record)`: unit = slot / 10, timer = slot % 10; stores value and mode.
- CamV arms timer 1 with `0x7957C4(1, latch + [timing+0x34] * n, 1, {.., 0x4D0459, ..})` (`0x4CB136..0x4CB16A`, n = 1, or 2 when byte `0x19B62E8` is set).
- **int_HS `0x4D0458`** (strings `'int_HS%lu'`, `'FW: int_HS timing error %d/%dV->%d/%dV'`): HS count `0x10E02CC += 1`; re-arms itself with `0x7957C4(1, armed value + [timing+0x34] * n, 1, ..)` while the count is below 7 (3 when the byte is set); every second count bumps byte `0x1698961`, and once `2 + that byte >= byte 0x1698960` (4 at the rung) it sets byte `0x1698968 = 1`.
- CamV at each event: expects HS count 7 (or 3), else logs `'FW: HS jump %d %d/%dV'` (`0x4CADE0..`); then stores count 0, `0x1698961 = 0`, `0x1698968 = 0` (`0x4CAE1C..0x4CAE30`).
- HS_Main posts the reply step only when byte `0x1698968` is non-zero (`ldr r0,[r4,#0x2c]; ldrb r0,[r0,#8]; cmp r0,#0; beq.w 0x4CED98` at `0x4CEBAE..0x4CEBB8`, r4 = `0x16A3CF0`, `[0x16A3D1C] = 0x1698960`).
- Timing record (pointer at `0x16A3CF4` = `0x1695970`, rung e9590 RAM): `+0x2C = 33366`, `+0x30 = 8341`, `+0x34 = 4170`, `+0x24 = 3003`, `+0x28 = 750`. [I] `+0x2C` is the camera V period in us (33,366.67 us = 900,900 / 27 MHz); `+0x34` = period / 8.
- MTG camera generators by the firmware's debug command table: CAMLV `+0x878`, CAM0_1 `+0x888`, CAM0_2 `+0x898`, CAM1_1 `+0x8A8`, CAM1_2 `+0x8B8`, DMYCAMLV/0/1 `+0x8C8/+0x8D8/+0x8E8`; bit 31 = on (`0xB7FD66`), period bits 25:0 (`0xB7FDC6`). All hold `0x800DBF23` at both rungs. VFC counter 0 (`0xF5411414`) is read first by CamV (`0xB0B7FE` -> `0x52CE54(0)`).

## 4. Model `cp-camv-sync` (emulators `8f9a96b`, `0724702`; opt-in, default off)

Contract, with the label of each value:

- [O] input 22 of unit 0, channel select / enable / control taken from the register words; level lines INTID 0x25 (status & enable & ~mask) and 0x26 (timer status & timer enable); write-1-to-clear registers.
- [A] the source of input 22 is the V sync of MTG CAM0_1 (`0xF5410888`, on while bit 31). The firmware does not name the wiring; all camera generators carry the same word, so the choice only sets the phase.
- [I] one event per `(reg & 0x3FFFFFF) + 1` clocks of **27 MHz** = 33,366,666 ns, from the firmware's own period (section 3) and run c2 (section 5). This is not the 54 MHz reading of E9648 for VPH_PNL/RECV; whether the camera generators run on half that clock or input 22 sees every second period is [U].
- [I] VFC counter 0 `MAIN_L[23:0] += 1` per event while `VFC_EN` bit 0 is set (bit 0 of `VFC_CONTROL` is `sync_sel_camv`, `0xB846E2`).
- [O] latch and timer value share one time base (the firmware arms `latch + k * interval`, section 3). [A] that base is the unit counter `+0xE0`, free-running in 1 us steps [I] from 0 at the model's first run start; an event stores the counter in the latch of each channel it sets; a timer expires when the counter equals its value. Whether the hardware restarts the counter at an event is [U]; the firmware arithmetic holds in both cases. Timer mode bits (seen: 1, 3, 0x41) are not decoded [U]; every non-zero mode is treated as a compare.
- Nothing else is created: no other input, unit 1 and unit 2 unchanged, no reply, no memory write. Snapshot blob `cp-camv-sync` only with the option on. `tests/test_a6700_default_on.py` lists it as `unverified-model`.

## 5. Runs with the model

**c1 (first contract: timer value = delay from the write, period 16,683 us) [O]:** CamV x305, VD_Pre x305, HS_Main x609, latch `0x8BF768` x305; the reply was registered (~35416) and latched (~35419). [O-neg] `0x8BFB7E`, `0x34D140`, `0xB03798`, `0xB131E6` never ran; `0x4CEBBC` never ran (the branch at `0x4CEBB8` always skipped). Model log: timer 1 armed with 4170, 8340, 12510 within one frame -> the value is a compare value, not a delay. int_HS fired twice per frame.

**c2 (compare timers, period still 16,683 us) [O]:** int_HS x1216 (4 per event), `0x4CADE0` ('HS jump' path) x304 for 304 events, `0x4CEBBC` 0 hits. The firmware expects 7 int_HS per event at 4170 us, so the event period is 33,366 us.

**c3 (final contract) [O]:**

- CamV x152, VD_Pre x152, HS_Main x608, int_HS x1063 (7 per event), `0x4CEBBC` x152, `0xB131E6` x152, `0x8BFB7E` x152. [O-neg] 'HS jump' path `0x4CADE0` and int_HS timing-error path `0x4D068A`: 0 hits.
- 0x409D: dispatched and registered at ~35236, callback `0x34D140` x1 at ~35295, reply `{1, 0x409D, seq 0x80000027, status 0xF000}` sent through `0x8BF428`. AP: `set_crank_control_mode` returns (ELF `0x35020A8` x1, ~35294) and the return site ELF `0x33F68DC` ran.
- AP continues: `0x34F22CC` and `0x3598C84` return (ELF `0x33F68E4`, `0x33F690C` ran); the CP dispatches 0x4000 (SET_SYSTEM_FREQUENCY / SET_MOVIE_FORMAT handler `0x348F30`, deferred, reply at ~35333) and 0x4072 (`CheckSetOUCrankMode`, ~35340).
- [O-neg] ELF `0x33F6920` (return of `0x3598A84`), ELF `0x33F6934` and the await return ELF `0x3402650` never ran to epoch 38000. AP UART shows `open screen: dlt01 -> rep_shooting`, `rep_shooting -> scr0132_0001`. No frame reaches the display path in the window.
- [O-neg, events not modelled] `0x4CB300` (unit 0 event 0x19), `0x4CB4A8` (unit 1 input 23) and `0x4D07E8` (unit 2 input 0x13): 0 hits.

## 6. Next blocker: capcon request 0x3003 [O unless marked]

- `0x3598A84` calls detail `0x360278C`: synchronous request `{u16 type 0, u16 id 0x3003, arg}` to CP queue `0x90030001` through `0x35F2360` (the same sender as 0x409D). Sent at ~35342; never answered in the window [O-neg].
- CP: ReceiverTaskFunc `0x4A7DC4` routes type 0 (and 2) to `0x4AA3AC` (`api/capcon_api_businessif.cpp`, `'CapconExec'`): id `0x3000 + n` indexes a jump table; 0x3003 -> event code 2 (`0x4AA460`, ran x1 at ~35342), posted as `{0, 2, arg, src}` to queue `0x900302D9`.
- `tsk_capcon_sequence` (`0x4AA9E0`, `tsk/tsk_capcon_sequence.cpp`) receives that queue and calls the event dispatcher `0x4A81D8` -> handler `0xB03D54` (vtable `0xE55D50`, object `0x199E6CC`). For the 0x3003 event the handler took the "accepted" path (`0xB03DB6`, `0xB03DD6`, drain `0xB03E18`) at ~35344.
- The reply function `CapconReply` `0x4AA6C4` (`api/capcon_api_cam.cpp`) never ran [O-neg]. One of its two callers is the per-HS reply step `0xB03798`: it sends a capcon reply only when `0xB03036()` returns a non-zero pending id; the blocks `0xB037A6..0xB037BA` never ran in 152 calls [O-neg], so no capcon reply became pending. The other caller is `0x469D7A` in fn `0x469958` (not decoded).
- An earlier type-0 request at ~35193 took the immediate path (`0xB03DB0`).
- [U] the name and meaning of request 0x3003, what the capcon sequence does for event code 2, and which condition makes `0xB03036()` return the pending id (a state of the capture sequence, a further sync event such as the never-raised unit-0 event 0x19 / unit-1 input 23 / unit-2 input 0x13, or a sensor-side reply).

## 7. Limits

- The camera V period, the wiring of input 22 and the counter behaviour are [I]/[A] as listed; no camera read was made. The model is opt-in for that reason.
- One window (to epoch 38000) per run; no rung was saved from c3.
- `e9766-g1` AP gates used a log cap on the message poll; counts of capped gates are lower bounds.

## Tool friction

F-190 to F-196 in `docs/a6700-cp/DEV_FRICTION.md` (range syntax of `a6700_trace`, `never-ran` inside a block, event-unit register views, build base path, `--rel-gate`, one address per `a6700_refs` call and missing Ghidra functions, model time base only testable by a run).

## Provenance

- Static: `a6700_disasm`, `a6700_refs`, `a6700_strmap`, `a6700_binsearch`, Ghidra MCP `force_decompile` (read-only) on the identities above.
- RAM and registers: `a6700_ram --rung e9590 | f085-e81501`.
- Runs: stored under the WSL run root as `e9766-g1`, `e9767-c1`, `e9767-c2`, `e9767-c3` with their `.gate.json`, `.runspec.json`, gate logs, traces and CP `stderr.log` (model log).
- Trace queries: `a6700_trace never-ran | who-wrote | sends` on those runs.
