# E9626 - sys-event 0 is the unit-2 router's input 15, registered by a boot-time table; input 15 never pulses in the window and its hardware source is not identified

- **Date:** 2026-12-09. **Scope:** CP side only. Offline Capstone decode and xrefs (`tools.research.a6700_disasm`, read-only), and log-only gate runs from rung `e9590` (epoch 32900) to epoch 60000, with one run that was refused and one that failed at the harness. No camera, USB, SD, `/dev/mem`, firmware write, emulator source edit, or tracked-file edit. No commit.
- **Labels:** [O] observed (CP bytes decoded or a gate line of a run); [I] inference; [A] assumption (owner-reported where marked); [U] undetermined; [O-neg] gate with 0 hits in a stated window.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; CP VA = file offset + `0x108000`. Gate binary `mtgst-e9607eq-fed95516` (SHA-256 `fed95516...`), rebind recipe of E9616.
- **Related:** E9625 (sys-event 3 and row 3; section 6 item 1 asked who raises event 0, answered in part here), E9624 (tick fan-out), E9623 (release walker), E9620 (the parked `0x0119` record), E9598 (VPH sync INTIDs, router inputs 24 and 25), E9606 (mode-set status bit), E9211 (observer-free control rule).
- **Notes (git-ignored working notes, not tracked):** `artifacts/a6700-boot/analysis/notes/e9626/e9626_event0_chain.md` and `e9626_input15_results.md`; gate files `artifacts/a6700-boot/gates/e9626_cp_gates.txt`, `e9626b_cp_gates.txt`, `e9627_cp_gates.txt`, `e9628_cp_gates.txt`, `e9629_cp_gates.txt`; launchers in `notes/e9626/` (`launch_g1.sh` to `launch_g5.sh`).
- **Superseded in part by:** E9627 section 0 (`0x6BB230` is not a function entry; the group helper is `FUN_006bb1fc`, and it has three direct vtable-method callers, so section 5.1 and section 9 item 2 here are withdrawn); E9644 section 6 (section 5 items a and b here: input 15 is VPH_PNL [I], input 16 is VPH_LINE [I]). The rest of this record stands.
- **Scope of this record:** the record covers the static chain that feeds sys-event 0 and the four gate runs that followed from it (the input-15 follow-up). The VPH_LINE, channel-table and owner-state questions that the follow-up raised are in E9627 to E9629 and the records after them.

## 0. Corrections and identities

1. [O] The event-0 delegate is a **boot-time static record**, not a runtime registration. Builder `0x6A7FE0` (no direct caller; reached through a pointer table) writes a RAM table at `0x16E6FC4` of six 20-byte records `(slot, event, flag, object)`. Its loader `0x6A78A6` has one direct call site, `0x1E32EE` (frame task). The loader had 0 hits in the window, so the six registrations were made before rung `e9590`.
2. [O] Slot decode (`0x795736`): unit = slot >> 3, channel = slot & 7, input = event & 31. Entry = `0x17059EC + unit*0x120 + channel*0x24`; callback record copy at entry+0x10 (fn at +0x10, stub pointer at +0x18). Unit 2 has base `0xF4850000`.
3. [O] The object `0x16E7074` is registered as `(slot 22, event 79, flag 1)`, that is unit 2, channel 6, input 15. The runtime record at `0x1705D04` agrees (section 3, Q4).
4. [O] The only router registration seen in the window is slot `0x12`, event `0x58` (VPH NTSC, input 24, E9598), at icount 2,378,871. It did not come from the loader.
5. [O] **Correction to the first pass of this note set.** The first run plan for the input-15 follow-up (`e9627-g3`) was refused at pair load because its pinned rung identity recorded a checkout path that no longer resolved. That refusal is not evidence. The re-run of the same gate set reached epoch 60000 (section 6). Read the refusal as a run-root identity problem only.

## 1. Answer in short

1. [O] **Chain, static (each link [O] unless marked):** unit-2 input 15 pulse (event 79) -> channel 6 status bit (`+0x04`, bit 6) -> INTID `0x29` (INT_NO_FRC2) -> unit dispatch `0x7958BE` -> status `0x795642` -> channel callback `0x7956F6` (`blx` fn `0x62ACA9`, record `entry+0x10`) -> delegate `0x62ACA8` (`ldr r2,[r0,#8]; mov r0,r1; bx r2`) with record `0x16E7074` -> stub `0x6A7894` (`movs r0,#0; b.w 0x1E396C`) -> notify(0) -> ROM `(0,0)` -> row 0 `0x16E7294` -> DevPanel `0x90590819`.
2. [O-neg] **First unreached link: the unit-2 input-15 pulse (event 79).** In the gate run `g1` (rung `e9590` to epoch 60000) channel 6 never fires: no `CHAN` hit with r6 = 6, `ENA` only for bit 2, `STUB0` 0 hits, the `0x16E7074` delegate 0 calls. The notify ISR received only event 5 (813 of 813). The same result holds in `g3`, `g4b` and `g5` (section 3).
3. [U] **Root: not identified.** The firmware records only the event number of each input. The source of the pulse is hardware wiring, and no register, bit or period for it was found.
4. [O] Event 0 is one of three stub-bearing unit-2 inputs: input 14 -> event 9, input 15 -> event 0, input 16 -> event 1 (section 2). They share a block of the source hardware [I].
5. [O-neg + O] Upstream of channel 6, the VPH_LINE enable setter `0xB818B2` (a candidate input-15 generator) has 0 hits in the window, so that candidate is also not active (section 5, item a).

## 2. Static chain: the six router records

| record | slot | unit / channel | event | input | object | stub at +8 | notify |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 19 (`0x13`) | 2 / 3 | 84 (`0x54`) | 20 | `0x16E7038` | none | - |
| 1 | 14 (`0xE`) | 1 / 6 | 62 (`0x3E`) | 30 | `0x16E704C` | none | - |
| 2 | 5 | 0 / 5 | 29 (`0x1D`) | 29 | `0x16E7060` | none | - |
| 3 | 22 (`0x16`) | 2 / 6 | 79 (`0x4F`) | 15 | `0x16E7074` | `0x6A7895` (event 0) | event 0 -> row 0 |
| 4 | 21 (`0x15`) | 2 / 5 | 80 (`0x50`) | 16 | `0x16E7088` | `0x6A789B` (event 1) | event 1 -> row 1 |
| 5 | 20 (`0x14`) | 2 / 4 | 78 (`0x4E`) | 14 | `0x16E709C` | `0x6A78A1` (event 9) | event 9 -> row 8 |

- [O] Each record is 20 bytes at `0x16E6FC4 + 0x14*i` (slot at `base+4`, event at `+8`, flag at `+0xC`, object at `+0x10`). The object's `+0` is `0x62ACA8` and its `+8` the stub pointer (builder `0x6A8074..0x6A808C`).
- [O] Entry for unit 2 channel 6 = `0x1705D04`; its callback copy `0x1705D14`, stub pointer `0x1705D1C`. The callback record `0x1705C84` used in `g1` is unit 2 channel 2 (`0x1705C74 + 0x10`).
- [O] Stub `0x6A7894` has no direct caller (indirect only). `0x62ACA8` has no direct caller; its indirect callers are the two records below.
- [O] Stub pointers `0x6A7895`, `0x6A789B` and `0x6A78A1` are written by the builder; the events they feed are 0, 1 and 9 respectively.

## 3. Dynamic evidence

Rung `e9590` (epoch 32900). Gate runs are log-only (E9211 applies to stop claims; none is made here).

- [O] `g1`: `E9626_NOTIFY` r0 = 5 on all 813 hits; `ISR_EV5` 813; `ROW0` 813 (row 0 bytes `0x90590819`, `0x9059081A`, then zeros). `STUB0`, `STUB1` and `STUB9` 0 hits [O-neg].
- [O] Per unit-2 IRQ (812 hits), in order: `THUNK29` (`0x79591A`, r0 = 2) -> `DISP` (`0x7958BE`, r0 = 2) -> `STATUS` (r0 = 4) -> `CLR` (`0x795610`, r0 = 2, r1 = 4) -> `CHAN` (r6 = 2) -> `CBK` -> `CBKCALL` (r0 = `0x1705C84`, fn `0x62ACA9`) -> `DELEG` (r0 = `0x1705C84`; `+8` = `0x00BC72AB`, the VPH sync ISR `0xBC72AA`, E9598).
- [O] So the only router callback that ran in the window is unit 2 channel 2 (VPH NTSC input 24). Channel 6 never ran.
- [O] A second delegate call site (`DELEG` r0 = `0x1705FD8`, 2428 times) has `+8` = `0x0054F369` (Thumb `0x54F368`). It is the RTG timer callback, not event 0 (section 4, Q3 in the follow-up).

### 3.1 Follow-up gate runs (input-15 mining; full detail in section 6)

- [O] `g3` (`E9627`, VPH_LINE and VPH_PNL setters, MTG group handler, delegate and router writes with LR): reached 60000. `CHAN` 812 hits, all r6 = 2. `NOTIFY` 813, all r0 = 5. `STUB0` 0. Channels 4, 5 and 6 (inputs 14, 16 and 15) never ran.
- [O] `g4b` (channel loop, channels 0 to 2): reached 60000. The loop visits channels 0 to 2 on each dispatch; the status word clears after the last pending bit, so bits for channels 4 to 6 are never set.
- [O] `g5` (channel-record readback at the dispatch loop top, channels 3 to 7 by fixed offset): reached 60000; 812 reads of the channel-6 record, identical each time.
- [O-neg] Across `g1`, `g3`, `g4b` and `g5`: no write of the channel-6 select or flag, no enable of bit 6, no `CHAN` with r6 = 6, no event-0 stub in epochs 32900 to 60000.

## 4. Channel-table state at rung e9590 (g5)

- [O] Unit 2 channel 6 record `0x1705D04`, read at every dispatch: input `0x0F` (15), flag 1, callback fn `0x62ACA9`, stub pointer `0x006A7895`. This matches loader record 3, so the boot-time table write landed.
- [O] Other channels at the same read: channel 3 input 20, no stub; channel 4 input 14, stub `0x6A78A1` (event 9); channel 5 input 16, stub `0x6A789B` (event 1); channel 0 input 19, stub `0x4D07E8` (a boot registration not in the loader table, [U] who wrote it); channel 1 and channel 7 unregistered (input `0xFF`, flag 0); channel 2 VPH NTSC, input 24.
- [U] Not read: the MMIO enable bit 6 (`+0x10`), the input-select at `+0x58` and the input flag at `+0x9C` of unit 2 at the rung. The gate plugin cannot dereference absolute MMIO addresses. So the record is present; whether the hardware enable is set at the rung is open. It does not matter for a pulse that never arrives (section 3, first bullet).

## 5. Candidate sources of input 15 (all unverified)

a. **VPH_LINE generator** (cp-pipe `+0x9A8`, bit 31 enable, period bits): enable read-modify-write at `0xB818B2` [O]. Direct callers [O]: `0x6CC5FC`, `0xB73550` (inside MTG group handler `0xB73530`; op 2 enables a group through `0x6115F4` and then calls `0xB818B2`), `0xB7830E`, `0x1A25CA`, `0x1A3090`. Writers `0xB8576A` (plain store) and `0xB818B8` [O]. In the window the entry `0xB818B2` has 0 hits, so none of the five callers ran [O-neg]. Whether the line generator reaches input 15 is [U]. A per-line pulse would fire the callback about 15 kHz, which a single DevPanel release does not show; the line generator is therefore an unlikely direct source unless it is gated [I].
b. **VPH_PNL** (`+0x9A0`, enable writer `0xB8179C`; callers `0x1A2444`, `0x1A2F56`, `0x6CC63C`, `0xB73318`, `0xB78200` [O]). The emulator drives inputs 24 and 25 from it (E9598). It is not input 15 by any evidence [O]; its setter has 0 hits in the window [O-neg].
c. **Panel or hinge GPIO** [A, owner-reported; section 7]. The CP GPIO model pins are unwired (`sony-a6700-cp.c` around line 5344: "its IRQ lines stay unwired"). The owner dump `artifacts/dumps/a6700-live-2026-12-06-state-3/state/udm_gpio.txt` is an AP-side register snapshot with no pin names, so it is not a source for the pin-to-router wiring [O]. Pin-to-router wiring is [U].
d. **RTG timers** (INTID `0x2A`, unit-2 timer block): a separate line. They do not feed router input 15 by any evidence [I].

### 5.1 Unit-2 input mux [O]

- The per-channel select writer `0x270E00` takes the unit base from table `0xD4E3EC` and writes `+0x40+4*ch`. Its only caller is the registration routine `0x795698` (via `0x795736`). The per-input flag writer `0x270E94` writes `+0x60+4*input`, with the same callers.
- So the firmware chooses which input drives a channel, but never chooses the source of an input line. The source of unit-2 input 15 is SoC wiring that the firmware does not record [O for the writers; [I] for the consequence].
- Event numbering [I]: router event = 64 + input for unit 2. Event 79 = input 15, event 80 = input 16, event 78 = input 14, event 88 = input 24 (VPH NTSC), event 89 = input 25 (PAL). The sys-events 0, 1 and 9 are the notify stubs reached from these three router inputs, not router events themselves.
- The VPH_LINE path is reached through the group wrapper chain `0x6CC5C8 / 0x6CC5E0 / 0x6CC5F8` from the group helper `FUN_006bb1fc` (entry `0x6BB1FD`). The helper was first read at the wrong address (`0x6BB230`, which is inside a `movt`); E9627 section 0 corrects this. The helper has three direct callers, all vtable methods, so "no direct caller" is withdrawn [O]. Which runtime object dispatches to them is [U]; the executor path blocked by status bit `0xF5410800` bit 28 (E9606) is a candidate [I].

## 6. Runs and receipts

Run roots are in the WSL run root (not tracked). Every run used rung `e9590`, binary `mtgst-e9607eq-fed95516`, and no RAM or CPU setting change. No run was a cold boot.

| run | gates | window | result | use |
| --- | --- | --- | --- | --- |
| `e9626-e9626-g1` | `e9626_cp_gates.txt` (log only) | to 60000 | reached (exit 0) | section 3 |
| `e9626-e9626-g2` | `e9626b_cp_gates.txt` | to 60000 | **failed receipt**: harness error at 68.7 s wall, "QEMU quit on the harness's QMP request before this machine reached a verdict"; cause [U]; no stop claim rests on it | not used |
| `e9627-e9627-g3` | `e9627_cp_gates.txt` (VPH_LINE and VPH_PNL setters, MTG group handler, delegate and router writes with LR) | to 60000 | reached (14:33 to 14:38 local) | section 3.1 |
| `e9628-e9628-g4` | channel-loop gate with nine registers | **refused** at load (`bad regs=`, plugin MAX_REGS 8); exit at 0.0 s | not evidence | none |
| `e9628-e9628-g4b` | `e9628_cp_gates.txt` (loop-top deref, channel callbacks in six registers, notify, event-0 stub) | to 60000 | reached (14:38 to 14:44); the loop exits early, so channels 0 to 2 only | section 3.1 |
| `e9629-e9629-g5` | `e9629_cp_gates.txt` (loop-top fixed-offset reads, channels 3 to 7, r6 = 0 iterations) | to 60000 | reached (14:45 to 14:51) | section 4 |

- [O] No QEMU was running at the start of this record, and none was left running after it.
- [O] The first run table in the working notes listed `e9627-g3` as refused; that row is superseded by the re-run above (section 0, item 5).
- [O] The `e9626-e9626-g2` failure is a harness-level QMP quit, not a guest verdict. It carries no stop claim (E9211).

## 7. Owner-reported state [A]

- [A] Owner-reported at the live capture: monitor folded, display facing out, no HDMI connected. These facts do not identify the input-15 pin. HDMI is not modelled on this path (E9624 section 0).

## 8. Proposed model

None. The root is not identified, so no register, bit, INTID, period or trigger can be cited with evidence. A VPH_LINE or GPIO model now would be a guess and a stand-in, which the brief forbids. The design waits for (a) the VPH_LINE enable state in a window where it is reached (gate `E9627_VPHL_SET`, which has 0 hits so far) and (b) evidence for the input-15 wiring.

## 9. Open questions

1. [U] Is the MMIO enable bit 6 of unit 2 set at rung `e9590`? A gate cannot read MMIO absolute addresses; a register-relative read at the router's own block would.
2. [U] Which runtime object calls the three vtable methods that reach the group helper (E9627), and is that call on the blocked mode-set path (E9606)?
3. [U] The SoC wiring of unit-2 inputs 14, 15 and 16 (events 78, 79 and 80) and the source of input 15.
4. [U] Who wrote the channel-0 registration (input 19, stub `0x4D07E8`), which is not in the loader table?
5. [U] Who calls the second delegate record (`0x1705FD8`, stub `0x54F368`)? Its stub lies below the CP image base `0x108000`.
6. [U] Why did `e9626-e9626-g2` stop at 68.7 s (QMP quit)? No stop claim rests on it.

## 10. Next boundary

1. [O] The event-0 raiser is not a runtime function: the registrations are boot-time records. The next static step is the wiring of unit-2 input 15, which needs a hardware map or a register-relative read at the router's own block.
2. [A] An observer-free control (E9211) before any stop claim; none is made here.
3. [U] Whether the VPH_LINE configuration (group helper `FUN_006bb1fc`) runs at all in the boot path, or only on the blocked mode-set path. E9627 section 6 gives the first answer (no caller entered in the window).
