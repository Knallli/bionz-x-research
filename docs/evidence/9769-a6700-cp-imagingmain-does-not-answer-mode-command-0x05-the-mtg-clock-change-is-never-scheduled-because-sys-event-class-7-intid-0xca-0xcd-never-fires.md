# E9769 — ImagingMain does not answer the mode-sequencer command 0x05: the MTG clock change it waits for is requested but never scheduled, because the MTG task receives no SYS_EVENT class-7 message (INTID 0xCA `REF_HD_X2` / 0xCD `REF_24_X2` never fire). New blocker F31-H15; the hardware source of the two interrupts is unknown

- **Frontier ids:** F31 (new row F31-H15). Continues E9768.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/f31h14/` (scripts); no new run: all run data is from `e9768-k1` (E9768: cold co-sim, epochs 1..42000, CP window trace, gate file `e9768_cp_gates.txt` sha256 `5f5a9afe…3e512f46`, binary `bins/camv-d6ea5f05`, CP Backup input `...-6cB-ms.bin` `e6229f49…40aa1d1c9`) and its rungs `e9768k-e34002` / `e9768k-e41009`.
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` (sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, Ghidra VA = file offset + 0x108000), `a6700_trace never-ran / who-wrote / mmio` on the stored run, `a6700_ram` on stored rungs. No camera, USB, SD or `/dev/mem`. Ghidra read-only.
- **Labels:** [O] observed, [O-neg] observed negative (run `e9768-k1`, epochs 1..42000, unless another scope is given), [I] inference, [A] assumption, [U] unknown.

## 1. ImagingMain (module 1) and the ready byte ([O])

- Module 1 of the mode sequencer is ImagingMain (`ImagingMain.cpp`). Its response u16 is `[0x16A3CFC]+0xBA4 = 0x16965C4` (object `0x1695A20`), written each frame at `0x4D01BE` in VD_CamOut `0x4D0114` from `0x4B3808(0x16A3CF0)`.
- For request 0x105 (switch default `0x4B3C18`) `0x4B3808` reports the request value only when the timing record matches the object (`[+0x3C] == obj[+0x3B4]`, byte `[+0x38] == obj[+0x3B0]`) and the ready byte `obj+0x93F` (`0x169635F`) is not 0. The byte is 0 from ~33408 on; the block `0x4B391C` stops running at ~33384 and `0x4B3936` runs 257 times.
- The ready byte is the result of `0xB0E832(fp+0x13F0, fp+0x10EC)`, stored at `0x4CCB78` in VD_Pre: equality of the applied imaging-mode record A (`0x1696050`) and the target record B (`0x1695D4C`). At `e9768k-e34002` and `e9768k-e41009`: B word 0 = `0x5000`, `+0x2C = 0x4C24C5`; A word 0 = 1, `+0x2C = 0x4C2739` (A last written at ~33374). VD_Pre then takes `0x4CCC42`: the countdown `timing[+0x48]` (`0x16959B8`) is `0xFFFFFFFF`, larger than `obj[+0x9C4] + 1`, so it waits (`0x4CCC54` x257). The mode-change start `0x4D1C14` ran only once (~5346).

## 2. ClockControl and the MTG clock change ([O])

- `timing+0x48` is copied by `SyncTask_SampleCamV` `0xB0B7FE` (at `0xB0B8C2`) from the countdown word `0x19A200C`. ClockControl `0x4B1840` (per frame, x1098) sets it: 0 when the MTG reports the requested clock as current, `frame - [0x19A2004]` when a change is scheduled, `0xFFFFFFFE` (log `0x2042`) when the MTG frame word is -1, and `0xFFFFFFFF` (log `0x2017`, store `0x4B191E`) when it is `0xFFFF0000` = not scheduled. ClockControl globals: `0x19A1FF4` current, `0x19A1FF8` requested (1), `0x19A1FFC` state (1), `0x19A2000` applied, `0x19A2004`, `0x19A2008`, `0x19A200C` countdown; main function `0x4B1418(mode, clk, flag)`.
- MTG driver object `0x11FEB68` (getter `0x67132C`): `+0x18` state (2 = idle, 3/4 = change scheduled, 5 = second kind), `+0x1C` current clock, `+0x20` requested clock, `+0x30` pending byte, `+0x31`, `+0x38` scheduled frame (`0xFFFFFFFF` after init, `0xFFFF0000` = requested and not scheduled), `+0x49/+0x4A` flags, `+0x74` mode.
- Status query `0x673B06 -> 0x670D12 -> 0x6717A4(mtg, sync)` returns `+0x38` when it is -1 or `0xFFFF0000`, else the frame number converted with the VFC counters.
- Request path: `0x6738F2(3, clk) -> 0x6701DE -> 0x67021A -> 0x6703C2` ran once at ~33432: `0x67176E` turns `+0x38` from -1 into `0xFFFF0000`, `0x67149E` stores `+0x20 = 1`, pending `+0x30 = 1`. Rung `e9768k-e34002`: `+0x18 = 2`, `+0x1C = 0`, `+0x20 = 1`, `+0x30 = 1`, `+0x38 = 0xFFFF0000`. Nothing changes afterwards (last stores at ~33432).
- The pending request is consumed only by the MTG task `0x1A19B0` (started from `0x67089C` at ~340): a loop on `0x6732DE(.., -1)` = receive on mailbox `0xC001BD`; when the pending byte is set it calls the worker `0x67286C`, whose first step `0x672A90` computes the switch frame and stores it in `+0x38` (state 2 -> 3), then waits for that frame, applies the clock (`0x672B56 -> 0x671614`) and finishes in `0x672C0C -> 0x672CA2 -> 0x671698`.
- [O-neg] the task entered the receive once (~340) and never returned: `0x1A19DC`, `0x1A1A00`, `0x67286C`, `0x672A90`, `0x671560`, `0x671614`, `0x671698`, `0x672C0C` never ran.

## 3. The missing message: SYS_EVENT class 7 ([O])

- Mailbox `0xC001BD` is subscribed at SYS_EVENT class 7 (`0x67328E`, ~340; table `0x16E7294 + 7*0x40`, word `0x16E7458 = 0x00C001BD`, rung `e9768k-e34002`).
- The SYS_EVENT dispatcher `0x1E3494` (op 0 = broadcast) sends class-7 events to `0xC001BD` only when the state byte `0x1A16D46` is 2 or 3 (`0x1E3728`); op 3 moves the byte 0 -> 1 or 2 -> 3, op 4 moves 1 or 3 -> 2. The byte had no store in the run (value 0) and `0x1E3728` never ran. This corrects E9550 ("the byte only picks log events"): for the receivers `0xC001BD` and `0x90C00857` it gates the send.
- Class 7 is produced by event ids 7 and 8 (id table `0xD02B98`): ISR stubs `0x6A7A4E` (id 7, active when `[0x16E70B0] == 0`) and `0x6A7A9A` (id 8, when it is 1). INTNO table rows: `0xE8B768` = INTID `0xCA` -> `0x6A7A4F`, `0xE8B74C` = INTID `0xCD` -> `0x6A7A9B`; names `REF_HD_X2` / `REF_24_X2` (E9550). The SYS_EVENT task enables both at start (E9550). Neither stub ran [O-neg]; only id 0 (`0x6A7894`, x2498) and id 5 (`0x6A7A42`, x2498, the modelled RECV tick) ran.
- The class-7 notify path reads VFC counter id 9 (table `0xD02AFC`, row `{9, 7, 8}`) besides counter 0 [O static]; `MTG_REG_VFC_EN` is `0x28D` in the run (bits 0, 2, 3, 7, 9), so the firmware has counter 9 enabled [O].
- So: **the capcon reply for 0x3003 waits for ImagingMain, ImagingMain waits for the MTG clock change, and the MTG task never wakes because nothing raises INTID 0xCA (or 0xCD) and nothing sends SYS_EVENT op 3 / op 4** [I from the chain above; every link is [O]].

## 4. What is not known ([U]) and why this stops here

- **The hardware source of INTID 0xCA / 0xCD.** By name order of the MTG register strings (anchors CAMLV `+0x878`, CAM0_1 `+0x888` from E9767) the generator registers would be `MTG_REG_SYN_REFHD_PERIOD` `+0x840`, `REFHD_WINDOW` `+0x844`, `REF24_PERIOD` `+0x848`, `REFSD_PERIOD` `+0x850` [I]. Their on/off accessors exist (`0xB7F5AA` for `+0x840`, bit 31), but the only callers are debug-command tables (`0x119C008` slot 4, word `0x119D788`), and no access to `+0x840..+0x854` happened in the run [O-neg]. The retail firmware therefore does not enable a REFHD generator itself; with names like `MTG_REG_REF_DET`, `REF_INPUT`, `REF_MON` the two interrupts may be a reference input of the MTG rather than a generator output [I, weak]. Period, enable condition and wiring are [U]. A model "pulse while bit 31 of `+0x840` is set" would never fire, and any free-running tick would be a stand-in without a contract.
- **Who sends SYS_EVENT op 3 / op 4** (the delivery gate for `0xC001BD`) is not found; the MTG senders checked (`0x67342A`, `0x67347E`, `0xB67530`, `0xB67570`) do not build these ops [U].
- Whether the clock change (requested clock 1 against current 0) is expected in this state on the camera is [I]: the request comes from ClockControl through the regular path.
- **Owner question (one read-only observation, needs go-ahead; row F31-H15):** on an ILCE-6700 in photo live view, does the CP take interrupts 0xCA or 0xCD (about how many per second), and what do `0xF5410840`, `0xF5410848`, `0xF5411404` and the VFC counter 9 words (`0xF5411648..0xF5411650` [I]) read twice, 1 s apart? Without it the period and source cannot be derived from the firmware image alone.

## 5. Assumptions, failures, repeatability

- No new run and no model in this record. All [O] run facts come from one run (`e9768-k1`); static facts repeat with the listed addresses.
- Tool limits met: `a6700_trace who-wrote` is word-granular (byte `0x169635F` needed a movw scan), `a6700_trace watch` had no `watch.bin` for this run, the shared `ghidra-cp` project has no function at `0x1E396C` / `0x1A19B0` (linear disassembly used).
- **Next boundary:** the source of INTID 0xCA / 0xCD and of SYS_EVENT op 3 / 4 (F31-H15).
