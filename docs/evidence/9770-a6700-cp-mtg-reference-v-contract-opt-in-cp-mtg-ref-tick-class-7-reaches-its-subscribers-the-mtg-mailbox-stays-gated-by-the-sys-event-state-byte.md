# E9770 — MTG reference V: the retail firmware programs MTG_REG_REF_HD / REF_24, and the SYS_EVENT ISR expects class 7 every half frame period; opt-in model `cp-mtg-ref-tick`. With it class 7 runs, but the MTG mailbox stays gated by the SYS_EVENT state byte (op 3 / op 4), whose first sender is not found

- **Frontier ids:** F31 (row F31-H15 decided in two parts; new rows F31-H16, F31-H17). Continues E9769 and corrects one reading of it (section 2).
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9770/` (scripts, typed C, register map `mtg_reg_map.txt`, probe file).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` (sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, Ghidra VA = file offset + 0x108000) and of the AP user-space libraries; stored run `e9768-k1` (E9768); one finding run and one fenced probe run from rung `e9768k-e34002`. No camera, USB, SD or `/dev/mem`. Ghidra read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown, [PROBE] seen only in the fenced probe run (a sufficiency test, never evidence of firmware behaviour).

## 1. Runs and identities

| Run | Binary | Options added to preset `e9768k-head` | Epochs | Rungs |
|---|---|---|---|---|
| `e9770-r1` (finding run) | `bins/mtgref-d9570cc1` (sha256 `d9570cc11cc31def152ec293527ec5bfc468bed6bcbc7c992034bf0b6ffe4dcc`, emulators `d27de0c`, tree `f31camv/qemu-11.1.4`) | `cp-mtg-ref-tick=on` | 34002..37000, reached | `e9770r-e35000`, `-e36000`, `-e37000` |
| `e9770-probe-st2` [PROBE] | same | same, plus `--probe-poke` (`notes/e9770/probe/probe-e9770-st2.pokes`, sha256 `97844c04…903fb52c`) | 34002..37000, reached | none (probe runs save nothing) |

Command (both): `python -m tools.research.a6700_gate_run --rung e9768k-e34002 --preset e9768k-head --qbin <bins/mtgref-d9570cc1> --cp-opt cp-mtg-ref-tick=on --gates-cp artifacts/a6700-boot/gates/e9770_cp_gates.txt --gates-ap artifacts/a6700-boot/gates/e9767_ap_gates.txt --trace cp --watch cp:0x1A16D44+4:w --epoch 37000 --prefix e9770 --name <r1|probe-st2>`; `r1` adds `--save-tag e9770r --save-from 35000 --save-every 1000 --save-keep 3`. Gate file `e9770_cp_gates.txt` sha256 `30c7e6f0…b617f86c`; AP gate file sha256 `c24052b7…aeb9fd24`. Both runs carry the gate plugin (log-only); no gdb.

## 2. The MTG register names and the REF block ([O], static)

- The firmware's debug printers call `0xB67BC6(addr, 4, offset, "MTG_REG_…")`; 282 offset/name pairs are recovered (`notes/e9770/mtg_reg_map.txt`). Relevant: `+0x000 APB_REGSET`, `+0x004 REF_DET`, `+0x008 REF_HD`, `+0x00C REF_24`, `+0x010 REF_SD`, `+0x014 REF_INPUT`, `+0x01C REF_MON`, `+0x024 23PD_MON`, `+0x400/+0x404/+0x408 APB_INT_RAW_STATUS / MASK_STATUS / ENABLE`, `+0x800 SYN_FLD_STATUS`, `+0x840 SYN_REFHD_PERIOD`, `+0x848 SYN_REF24_PERIOD`, `+0x1000 SEL`, `+0x1010 / +0x1014 SEL_HD / SEL_24_PERIOD`, `+0x1400 VFC_CONTROL`, `+0x1404 VFC_EN`.
- **Correction of E9769 / C9375.** E9769 read `+0x840` as "the REFHD generator the firmware would need" and found it never accessed. `+0x840` is the SYN-side generator `SYN_REFHD_PERIOD` (only the debug command `mtg_ref_hd_onoff_test` `0xB76B8C` enables it). The reference block itself is `+0x004..+0x014`, and the retail init programs it: `VTM_MtgInit 0x671C5E -> 0xB7B534 -> 0xB7B568` (`SEL = 3`, `SEL_HD / SEL_24` periods) and `0xB7B5FA` (`REF_DET` v0 = {0, 0, sel 1}, v1 = {0, 0, sel 2}; `REF_HD`; `REF_24`).
- `0xB7B5FA` writes `REF_HD` = 1,801,799 for video systems {0, 3, 4, 7}, 1,799,999 for {2, 6}, 2,159,999 for {1, 5}, and `REF_24` = 2,252,249 or 2,249,999. With the 54 MHz clock of E9648 these are exactly the frame periods of 29.97 / 30.00 / 25 Hz and 23.976 / 24.000 Hz, so the register holds (frame period in clocks) - 1. The three alternatives fit no other clock in the 27 / 54 / 74.25 MHz family.
- Run `e9768-k1` MMIO table [O]: `+0x004 = 0x201`, `+0x008 = 0x1B7E47`, `+0x00C = 0x225DD9`, `+0x1000 = 3`, `+0x1010 = 0x1B7E47`, `+0x1014 = 0x225DD9`, `VFC_EN = 0x28D` (bit 9 set), `VFC_CONTROL` last value 0; `+0x000` is written 2,288 times (`0xB7EE4A`: bit 0 pulse, the register-set latch).

## 3. Period evidence for class 7 ([O], static)

- The ISR `VDF_SysEventNotifyIsr 0x1E396C` gets its expected period for event ids 7 / 8 through `0x52CD58` case 9 (rate id 1 for REF_HD, 3 for REF_24), table `0xE779A4` and the period table `0xD02BE8`: 16,666 us (60 Hz family), 20,000 us (50 Hz family), 20,833 us (REF_24).
- Each value is half the frame period of section 2: 900,900 clocks of 54 MHz = 16,683 us, 1,080,000 = 20,000 us, 1,126,125 = 20,854 us. This is the "X2" of the interrupt names `INT_NO_MTG_REF_HD_X2` (INTID 0xCA) and `INT_NO_MTG_REF_24_X2` (INTID 0xCD) (name array `0xE8CB98`).
- The ISR reads VFC counter 9 (`0xD02AFC` row {9, 7, 8}; `MTG_VfcGetValue 0x52CE54` case 9: `0xF5411648` SUB, `0xF541164C` MAIN_L) and checks `(previous + 1) & 0xFFFFFF == MAIN_L`; a mismatch only increments the counter at `0x16E74D4 + 4 * class`. For class 7 it also samples `SYN_FLD_STATUS` bits 4 and 5 and `23PD_MON`.
- Class-7 subscribers at rung `e9768k-e34002` (row `0x16E7454`): `0x9284074C`, `0x00C001BD` (MTG task), `0x92330662` (the genlock executor `0x2283F0`). The reference V is therefore shared by the MTG clock change and genlock.

## 4. Contract of `cp-mtg-ref-tick` (emulators `d27de0c`, default off)

| Item | Label |
|---|---|
| INTID 0xCA fires every `((REF_HD & 0x3FFFFFF) + 1) / 2` clocks of 54 MHz, INTID 0xCD every `((REF_24 & 0x3FFFFFF) + 1) / 2`, re-read at every tick | [I] from sections 2 and 3 |
| One event advances VFC9 `0xF541164C[23:0]` by 1 while `VFC_EN` bit 9 is set | [I] (the ISR's continuity check) |
| VFC9 counts REF_24 when `VFC_CONTROL` bits 10:8 ("sync_sel_refv", `0xB7A350`) = 2, else REF_HD | [A] (the firmware writes 0 or 2 at `0x671D32`; the values are not named) |
| A reference runs while its period register is set; no enable bit; free-running | [A] (`REF_DET` fields sel / auto_status / freerun are not decoded; whether the real block follows an external reference input is [U]) |
| One-shot pulse, edge trigger | [A], same form as INTID 251 (`cp-mtg-recv-tick`); the ISR acknowledges no register |

Nothing else is created (no status bit, no reply, no memory write). The model stays opt-in.

## 5. Finding run `e9770-r1` ([O]; [O-neg] for epochs 34002..37000)

- The firmware had already enabled both interrupts in the GIC (enable bit set at the first tick). Stub `0x6A7A4E` (REF_HD) ran 179 times from epoch 34018, stub `0x6A7A9A` (REF_24) 143 times; VFC9 advanced by 1 per REF_HD tick (`VFC_CONTROL` select 0).
- Class 7 is dispatched: the dispatcher's class-7 call `0x673D84` and `MTG::FinishChangeClock 0x672C0C` ran 179 times, and the genlock executor `0x2283F0` ran 179 times.
- [O-neg] The MTG task is not served: the dispatcher reached the state-byte test `0x1E3728` 179 times and never sent; `MTG::ReceiveSyncEvent 0x6732DE`, `ChangeClockWorker 0x67286C` and `ScheduleChangeFrame 0x672A90` never ran; no store to `0x1A16D44..0x1A16D47` (watch); dispatcher ops 3 (`0x1E35BC`) and 4 (`0x1E35E8`) never ran; the timestamp sender `0x6A7EC4` never ran.
- The stop is unchanged in form: `ClockControl::Request 0x4B1418` is retried 90 times, `CheckReturnAllModlueResponse` fails 90 times on module 1 (response 0x100, request 0x105).

So the first half of F31-H15 (nothing raises INTID 0xCA / 0xCD) is answered by the model; the second half (the state byte) is the remaining blocker.

## 6. The state byte `0x1A16D46` and its protocol ([O] static unless marked)

- The byte is written only by the dispatcher `0x1E3494`: op 3 (0 -> 1, 2 -> 3) and op 4 (1 or 3 -> 2). Class-0 notifications reach subscribers `0x00C001BD` and `0x90C00857` only while the byte is 2 or 3 (`0x1E3728`); every other subscriber is always served.
- The ISR uses the same byte: in state 1 or 3 a class-5 tick sends a 0x18-byte time-stamp message (kind 3) through `0x6A7EC4` to the remote queue `0x80C2019F` with source `0x928C0786`; in state 2 it sends kind 5 at every class-5 tick and kind 3 every 60 frames. `osal_snd_msg 0x558AC4` routes ids of this form through the inter-processor hook `0x55E924`. Op 3 is therefore a start request and op 4 the peer's acknowledge of a time-stamp exchange with a peer queue of module 0xC2, index 0x19F.
- [O-neg] No retail CP code sends op 3 or op 4 by a constant queue id: every construction site of `0x928C0786` is a subscribe / unsubscribe (ops 1 / 2), the ISR notify (op 0) or a source compare, except the debug chain `int_vfxmix` (`0x529774 -> 0xB7B864`, registry `0x16ABBF0` empty at the rung). 1,222 send sites use a computed id and are not excluded.
- [O-neg] No AP binary (user-space `bin` and `lib`, kernel modules, both root file systems, `vmlinux.bin`) builds `0x928C0786` / `0x808C0786` or a queue with index 0x19F as a destination. [O] `0x80C2019F` appears in the AP as one of five ids that `DataflowInfraReceiver::ReceiveSync / ReceiveASync` and `DataflowInfraSender::SendSync` (`dataflowInfraFramework.so`; the same list in `libInfraAvbbc.so` and `libObj.so`) treat as raw-message peers. [I] the AP peer of the exchange is a DataflowInfra receiver; a reply to the message source needs no constant.
- [PROBE] In `e9770-probe-st2` (byte forced to 2 at the first class-7 dispatch) the CP sent 178 time-stamp messages to `0x80C2019F` from epoch 34033 and one op 4 arrived at epoch 34037 through the inter-processor relay (`0x55F8C2`), i.e. from the AP. This supports the op 4 half of the reading above; it says nothing about op 3.
- [U] Who sends the first op 3, and why it is absent up to epoch 42000 of `e9768-k1`.

## 7. Sufficiency test `e9770-probe-st2` ([PROBE], not evidence)

With the byte at 2 from epoch 34018: `MTG::ReceiveSyncEvent` runs 179 times, the worker and `ScheduleChangeFrame` run once at 34018, module 1 then answers 0x105 and the mode sequencer advances three steps (epochs 34075..34142, nine further module commands: 0x281, 0x323, 0x480, 0x580, 0x702, 0x920, 0x118, 0xA82, 0x282). The next wait fails 85 times on module index 2 (response 0x320, request 0x323). This names the next blocker behind the state byte; it must be re-found without the probe before it is recorded as a stop.

## 8. Assumptions, failures, repeatability, next boundary

- Assumptions: section 4 [A] rows; the 54 MHz clock is [I] from E9648 and from the three-way fit of section 2. The CP Backup input is the `ms` overlay ([A] input of E9768).
- Failures and limits: the op 3 sender was searched by constant ids only; the AP sender of op 4 is not identified (the AP send gate `E9767_AP_OSAL_SND` saw no send to `0x928C0786`, so the reply leaves the AP on another path). The `REF_DET` fields and the `VFC_CONTROL` reference select values are not decoded. `E9770_REFV_MSG` (`0x1D780C`) had no hit; the address was not re-checked.
- Repeatability: both runs start from the pinned rung `e9768k-e34002` with a deterministic binary; neither was repeated (one run per question).
- Next boundary (F31-H16): find the first sender of SYS_EVENT op 3. Candidates and their discriminating steps: (a) an AP DataflowInfra peer that starts the time-stamp exchange later in its start-up: one run from `e9770r-e35000` with `--trace both` and an AP gate on the kernel inter-processor send path, to see whether any AP message for `0x928C0786` exists; (b) a CP sender with a computed id: `a6700_trace sends --queue 0x928C0786` on a longer window plus a static pass over the callers of `0x558AC4` whose id comes from a table that holds `0x928C0786`; (c) the op 3 belongs to a start-up step that the co-sim skips: compare with the AP boot sequence gates of E9767.
