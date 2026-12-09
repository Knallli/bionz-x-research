# E9647 - F31 static pass: H3 refuted as benign (ABB audio DMA access pointer), H4 supported (the stub regenerates one AP edge per real CP doorbell toggle), H2 osdTrans consumer and 17 gates prepared, new H7 doorbell line contract

- **Frontier id:** F31 (`docs/a6700-cp/frontier/F31.toml`). The notes, commits and gate file call it F30 (F30 is the older map frontier of E9618 and E9622). Continues E9646 (the opening of F31 and the run `e9646-l2` that this pass reads).
- **Superseded in part by:** none. Corrects the E9646 working note on the F31-H3 error path: the register read of 0 is on the match branch, not the error branch (section 1.3).
- **Date:** 2026-12-09. **Scope:** static work only. Typed Ghidra (derived server 8093, read-only except through `annotations add`), offline trace queries (`a6700_trace never-ran` and `callers`) on the existing run `e9646-l2` (window about 32900 to 40715), GPL kernel source for the GPIO and GIC drivers, and a dry-run of the gate file (`a6700_gate_run --dry-run`, accepted, nothing launched). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed (a disassembly, a decode, a count or a trace query); [O-neg] observed absent (never ran in the stated window); [I] inference; [I-strong] inference that the note rates as strong (kept as the note's own rating, not upgraded); [A] assumption; [U] undetermined.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra address = VA; base 0x108000 on file offset 0). Ghidra derived server 8093 (`cp-annot-b78bcb7bd95b`). Trace source: run `e9646-l2` (receipts in WSL `~/a6700-runs/e9646-l2/`, see E9646).
- **Notes (git-ignored):** `artifacts/a6700-boot/analysis/notes/e9647/e9647_f30_static.md` (the note this record summarises), `neverran_abb_tick.txt`, `neverran_cpbell.txt`, `neverran_hbrw.txt`, `neverran_hbrw_callers.txt`, `neverran_osdtrans.txt`, and `scripts/` (`tq.sh`, `bells.sh`, `bells2.sh`, `bells3.sh`, `ledger_add.sh`, `ledger_add_rest.sh`).
- **Gates:** `artifacts/a6700-boot/gates/e9647_cp_gates.txt` (not run; dry-run accepted).
- **Commits:** `5cc4cc1f1` (F30 table update, now F31.toml), ledger commit `60d6ef374` (note:E9647 entries; the record id is now used in place of the note id).
- **Related:** E9646 (run and stop), E9644 (model and counter), E9576, E9577, E9580, E9581 (bell rules of the stub, from the note), E9411 (`cp-link-bell-latch`), E9215, E9216 (stub origin), E9211 (observer-free rule).

## 0. Verdicts

| Row | Verdict | Short reason |
|---|---|---|
| F31-H3 | refuted as an F31 blocker (benign); the E9646 error-path reading is wrong | `0xF48A1014` is the ABB audio-baseband HBRW DMA channel-0 "access pointer now". A read of 0 matches range entry 1 (identity window) and returns 0 with no log. The error branch 0x50FDE2 never ran [O]. Neither register is on the osdTrans path. |
| F31-H4 | supported, as an edge regenerator and not an edge source | 385 CP doorbell toggles = 385 CP P18.3 level changes = 385 AP `BELL ch 0` = every P17.4 edge. No latch re-raise, no 200 ms drop, no retry edge. The "52 re-pulses" of E9646 is a log-throttle count. |
| F31-H2 | prepared: CP consumer found and gated | CP task 0xD4 receives 0x9281074E. `osdTrans::CmdProcessorApp` 0x56D7D0 answers 0x2001 with 0x7001 from a double-buffer slot. On 0x2002 it translates the buffer address, releases the slot and calls `updateOsdTrans`. None of the 0x2002 path ran in e9646-l2. |
| F31-H7 | new, open | CP-to-AP doorbell is a level toggle, AP INTID 92 is rising-edge. A 1:1 model needs a hardware stage the firmware does not declare. |

## 1. F31-H3: the HBRW block and its register contract

### 1.1 Block identity [O]

- The driver's own error strings (strings 0x50FB88 to 0x50FE90) name six functions: `Abb_DrvHbrwRegistParamRingBufferAddressAndSize`, `..GetRingBufferAddressAndSize`, `..RegistParamAccessPointerAddressInitial`, `..GetAccessPointerAddressInitial`, `Abb_DrvHbrwGetAccessPointerAddressNow` (0x50FD98, the per-frame reader; the E9646 ledger name lacked `Now`), and `..RegistParamStopPointerAddress`.
- Debug command table at 0x10E7A40: `masctrl` "[MASTER_CTRL]MasterCtrl" with master 0 = HBW0, 1 = AHBR1, 2 = AHBRW2, 3 = AHBRW3 and start/stop (handler 0x515F64, command 0x145); `resync` "[RESYNC_AHB]ResyncAhb".
- Owner class `Abb` (RTTI `3Abb`, vtable 0xE6D3A8). Neighbour strings include `acl_abb_sysnd_*` (system sound ring) and `[AIP][ABB_WRAP]`. [I-strong] ABB is the audio baseband and HBRW its host-bus read/write DMA masters.

### 1.2 Register map (channel ch 0..3 at 0xF48A1000 + 0x400*ch) [O from the accessors]

| Offset | Access | Field | Accessor |
|---|---|---|---|
| +0x00 | W/R | ring buffer base, bus address & 0x3FFFFFFF | 0x50FB10 / 0x50FBB8 |
| +0x04 | W/R | ring buffer size (bytes) | 0x50FB10 / 0x50FBB8 |
| +0x0C | W/R | access pointer initial (bus) | 0x50FC60 / 0x50FD00 |
| +0x14 | R | access pointer now (bus, bits 29:0) | 0x50FD98 |
| +0x18 | W | stop pointer (bus) | 0x50FE24 |
| +0x1C | R | status word | 0xB46DE4 |
| +0x30 | W | master start (1) / stop (0) [I: `MasterCtrl` arg2] | 0xB46DF2 |

Address tables: CPU to bus at 0xCD0860; bus to CPU at 0xCD0B60 (4 entries of {u64 from, u32 to, pad, u64 size}): bus 0x1_00000000 to CPU 0x80000000 (0x7E000000), **bus 0 to CPU 0 (0x80000000, identity)**, 0x3_FE000000 to 0xFE000000, 0x3_FE800000 to 0xFE800000 [O].

Other ABB registers: 0xF48A0C20 (channel-format mode), 0xF48AB044 + 0x400*ch (read by 0xB46E1E), 0xF48ABE00/04 (written by 0xB46C90/0xB46C9C), and **0xF48ABE14** (read by 0xB46CA8) [O].

### 1.3 What the per-frame reads do

- `0xF48A1014`: the ABB tick (`Abb` vtable slot 7, 0xB5106A, then 0xB5122C, 0xB536A6, 0xB4E16C) ends with `_DAT_019c0058 = Abb_DrvHbrwGetAccessPointerAddressNow(0)`, a snapshot of the HBW0 write position [O].
- With the register at 0: entry 0 fails (0 < 0x1_00000000), entry 1 matches (0 <= 0 < 0x80000000), and the result is 0 - 0 + 0 = 0 with **no error log** [O, disassembly 0x50FDBA to 0x50FDF6].
- Coverage in e9646-l2 [O, `neverran_hbrw.txt`]: match branch 0x50FDF0 ran x235; **error branch 0x50FDE2 NEVER RAN**; 0xB4E16C x235; 0xB46CA8 x235. `neverran_hbrw_callers.txt`: 20 of 21 ring-setup and start callers never ran in the window (among them 0x50FB10, 0x50FBB8, 0x50FC60, 0x50FD00, 0x50FE24 and 0xB46DF2), and 0x511C18 (sound-ring user) never ran.
- Readers of 0x19C0058: none found besides the two writers [O-neg / I].
- `0xF48ABE14`: read by 0xB510FA to 0xB52774 when `Abb+0x66C` is 0 or 4 and `Abb+0x670 != Abb+0x674`. Only a change of the value enters the phase logic: a delta of 800 sets phase 1, then 0x51464C expects 801 for phases 1 to 4, otherwise it logs `[AIP][ABB_WRAP][ERR]FiveSequence Illegal PhaseValue(Mid)` and sets state 3 [O]. Coverage: 0xB52774 x235 (the check stays armed); **0x51464C NEVER RAN** (the value never changed) [O-neg].
- Tick source [O]: 0xB5106A is called only from 0x66699E (x235), the event-4 handler registered by 0x666896, dispatched from the per-frame queue 0x3F. So the Abb tick runs at the VPH_PNL rate in the co-sim (235 ticks for 235 frames).

### 1.4 Contract, producer and the rate conflict

- `0xF48A1014` (+0x14 of channel 0): the current DMA position of the HBW0 write master inside the ring registered at +0x00/+0x04, starting at +0x0C, after start (+0x30 = 1). Producer: hardware (the ABB audio input DMA advancing with the sample clock) [I-strong]. Not an AP-written value and not a frame counter. Expected value: a bus address inside the registered ring [I].
- `0xF48ABE14`: a sample-position counter latched at the ABB sync. The five-sequence 800, 801, 801, 801, 801 = 4004 samples per five ticks equals 48,000 x 5 x 1001 / 60,000, i.e. 48 kHz samples per 59.94 Hz tick [I-strong; the unit 48 kHz is an assumption [A]]. Producer: hardware [I].
- **Rate conflict (H6 cross-check, open):** the Abb tick is the per-frame event that runs at the VPH_PNL rate in the co-sim (29.97 Hz with `cp-vph-pnl-frame`). A 29.97 Hz tick would see deltas of 1601 or 1602, which the check treats as an error. Either the real tick runs at 59.94 Hz, or the latch is not per tick, or the unit is not 48 kHz [U]. This bears on the 27 MHz / 29.97 Hz reading of the VPH_PNL period in E9646 section 4 (an exact 59.94 Hz count would need 54 MHz). The camera read proposed for H6 would settle it as well.

### 1.5 Does the error path matter for the OSD hand-off (F31-H2)? [I-strong: no]

The error branch does not run. The only consumer of the snapshot is ABB code. The osdTrans path (section 3) never references 0xF48A****, 0x19C0058 or the `Abb` object, and no shared callee was found in 0x56D7D0, 0x16A2EC or 0x16B37C. With the value 0 the system-sound loopback (0x511C18) would compute a wrong read position, but it did not run in the window and is audio only.

### 1.6 Model spec (draft; not recommended now)

The register contract is derived, but the advance rule needs values the rung does not carry. The ring base, size, initial pointer and start bit are written before rung e9590 to a region the rung does not model, so a model loaded from the rung starts with no ring [O-neg: no write in the window]. The 0xF48ABE14 rate also conflicts with the co-sim tick rate (1.4). A naive model would turn a silent idle into ABB_WRAP errors. The spec is kept as `cp-abb-hbrw` (default off, unverified, not recommended) and is not implemented.

## 2. F31-H4 and F31-H7: cp-stub and the P17.4 doorbell

### 2.1 Origin [O]

- Emulators `0b8a42f` (2026-11-29, the opt-in co-processor message stub: P17.4 / INTID 92 handshake and one updater reply), `1dc3987` (read-only ring observer), `4e54e8e`. Records E9214, E9215, E9216, then E9225, E9226, E9229 (cp-link). Bell rules: E9411 (`cp-link-bell-latch`), E9576, E9577, E9580, E9581 (`cp-link-bell-pulse`, `cp-link-bell-ch1-pin`), default-on by owner decision on 2026-12-08.
- Code (`emulators/qemu-a6700/hw/arm/sony-a6700.c`): `a6700_cp_stub_tick` (handshake windows 5.05 to 5.25 s and 6.0 to 6.2 s), `a6700_cp_peer_bell_drop` (lowers P17.4 once both AP attention words are clear, or after 200 ms), `a6700_cp_peer_bell_raise` (pulse when already high, otherwise raise), and the link BELL handler. `cp-link` refuses to start without `cp-stub=on`.
- CP side (`sony-a6700-cp.c`): every level change of CP P18.3 sends one BELL frame.

### 2.2 Every AP edge has a CP doorbell behind it [O counts, I mapping]

From `e9646-l2` (model.log of the AP, cp stderr.log of the CP; `scripts/bells2.sh`, `bells3.sh`):

| Event | Count |
|---|---:|
| CP firmware doorbell 0xBD2380 executions (trace, about 32900 to 40713) | 385 (`neverran_cpbell.txt`: 0x55FC52 x335, 0x560478 x50) |
| CP `doorbell P18.3 -> 0/1: BELL ch 0` (strictly alternating) | 385 |
| AP `BELL ch 0 kind 1 level 1 -> P17.4` | 385 |
| AP `bell pulse P17.4` lines | 52 (log lines for n 1..50, 100, 200) |
| AP `doorbell P17.4 raised` lines | 2 |
| AP `re-raised from latch`, `BELL latched`, `held 200 ms ... dropped`, `retry: AP flag still set` | 0 |

- 0xBD2380 [O]: reads the doorbell pin and writes the inverse, one level toggle per ring. Four CP init-path functions in the same file never ran in the window (`neverran_cpbell.txt`: 0x55E8EC, 0x55E8B0, 0x55F42C, 0x56016C) [O-neg]; 0x55E8B0 is the cold-boot "PCIeIF trigger" init and is not reached from rung e9590.
- With the handshake done and no latch, a BELL either pulses (line high) or raises (line low). The re-raise and retry paths are the only edges without a BELL, and they logged 0 [I from the code, O counts]. So pulses plus raises = 385. The log throttles (pulse: n <= 50 or n % 100 == 0; raise: bells <= 32 or % 100) give 200 <= pulses <= 299 and raises >= 101 [O/I]. **E9646's "52 re-pulses" is the throttled line count, not the edge count.**
- Verdict: the stub regenerates one AP rising edge per real CP doorbell toggle and adds none. What remains a stand-in is the line contract: (a) the hold-high and drop rule reads AP guest memory (the two attention words) to choose the line level; (b) a CP level toggle becomes an AP rising edge. This is F31-H7.

### 2.3 Can the stub be replaced? (F31-H7)

- Candidate replacement (name proposed in the note: `cp-link-bell-wire`, or an extension of `cp-link-bell-ch1-pin` to channel 0): one CP level change gives one 0-1-0 edge on AP P17.4 (INTID 92), with no hold, no latch, no watchdog and no AP-memory read. The channel-1 rule of E9580 already does this for P17.3. [O] pcie-if registers INTID 92 as rising-edge, oneshot (C1102), and the ISR clears the attention words itself, so the hold has no effect on an edge-configured line [I]. Expected run effect: none, same edges at the same instants [I].
- [O] GPL kernel source (`drivers/udif/mach-cxd900xx`, ilce-6700-v200): `gpio.c` maps port 17 (GPIO_INT) pin b to IRQ `IRQ_GPIO_BASE` 88 + b, so P17.4 = INTID 92 is a plain GIC SPI. `gic.c` offers only edge (`IRQF_TRIGGER_RISING`) or level-high, with no both-edge mode. So no AP software setting turns a toggle into one interrupt per ring [O].
- Blockers: (1) [U] the physical CP P18.3 to AP P17.4 path. A toggle into a rising-edge input sees every second ring unless a hardware stage sits in front of the GIC input. No image declares it (C1102: the real GPIO trigger setup is unknown). Otherwise the AP sees every second ring and catches up by draining its queue on the next one [I]. (2) Code coupling: `cp-link` requires `cp-stub=on`, and the P17.4 IRQ lives in the raw-saved `A6700CpStub`; a model needs the line outside the stub, and new state must stay out of the raw-saved struct (snapshot compatibility).
- Discriminators (static first, camera last): the CP receiver of the AP toggle (AP P18.9 to CP INTID 290): if its ISR reads the pin level and compares it with the last level, the designers expect a level input and the AP side is probably the same; if it configures INTID 290 as an edge and never reads the pin, an edge-per-toggle hardware stage is the consistent reading and the E9580 rule is the contract. Last resort (camera, needs owner go-ahead): `/proc/interrupts` `pcie_ep_int_lo` over one second against a CP ring count.
- Until F31-H7 is decided the stub stays, labelled "edge regenerator, 1:1 with real CP doorbells". It does not block H2.

## 3. F31-H2 preparation: the CP consumer of osdTrans

### 3.1 Chain [O]

1. CP task 0xD4, entry 0xBD893A: `loop { rcv(0x9281074E) -> 0xBD8638 -> free }` (sleeping in `osal_rcv_msg` on queue 0x74E).
2. 0xBD8638 drains the message into the 0x400-byte buffer and calls `osdTrans::CmdProcessorApp` vfunction 0x56D7D0. For 0x1002 it also calls `osdTrans::OsdTransferMsgCtrl::WaitAndExecuteUpdateExec` 0x56D6FC.
3. `process`, by u16 cmd:
   - **0x2001** (0x56D84C): calls the `cpgrm::DoubleBufferManager` vfunction (0xBD83AA) to lock a slot and pick the write slot, and keeps `{handle, u64 bus address, size}`. It replies `{u16 0x7001, u32 handle at +8, u64 addr at +0x10, u32 size at +0x18}` to the request source. This matches the AP reader's use of +8, +0x10 and +0x18 (cp-9281074e-decode.md, 4.2).
   - **0x2002** (0x56D80A): translates the kept bus address through the four ranges at 0xCD0960. A miss logs `do_proc` (0x56D846) and leaves r5 = 0, and 0x56D904 then dereferences r5 + 8 (NULL) [O]. On a hit it checks the page attribute, logs `CPGRM_OSD_RCV`, unlocks the slot (0xBD83DA) and calls the callback registered in `CpApp::BEAppManager` slot 1.
   - 0x2000 (0x56D8D0): a second callback, registered via 0xBD8742, posts type 1 to queue 0x92900778 [O].
4. The 0x2002 callback is `CpApp::AppUpdateIf::updateOsdTrans` 0x16A2EC, which posts `{2, u16 id}` to CP queue 0x92900778. `CpApp::BEAppManager::processMsgMix` 0x16B37C case 2 (0x16B43E) reserves in the TransDataMgr (0x16DBBC) and sets `this+0x11C = 1`. The function that consumes this flag (`lockAndUpdateOsdTransData`) was not located [U].

### 3.2 State in e9646-l2 [O, `neverran_osdtrans.txt`]

0xBD8638, 0x56D7D0 and the 0x2001 arm (0x56D84C, 0x56D856, 0x56D88A) ran once each at about 40709. Every 0x2002 site (0x56D80A, 0x56D846, 0x56D8FE, 0x56D900, 0x56D950, 0x56DA40, 0x56D920), 0x16A2EC, 0x16DBBC, 0x56D6FC and 0x56D8D0 never ran. 0x16B37C ran x249 for other message types. So after 40709 the slot is locked and only a 0x2002 releases it [I]. Of the 17 addresses, 11 never ran.

### 3.3 Discriminators for the next run (not run here)

- D1: after the q=5 transfer completes, the AP sends 0x2002 on 0x9281074E: gate hits `E9647_OT_PROC` (cmd 0x2002), then `E9647_OT_2002`, `E9647_OT_CPU` (r5 != 0), `E9647_OT_REL`, `E9647_OT_CB` (r1 = 0x16A2ED), `E9647_OT_UPD`, `E9647_BE_OSD`.
- D2: if a second 0x2001 arrives before a 0x2002, `E9647_OT_ACQ` hits twice without `E9647_OT_REL` between: task 0xD4 blocks on the slot lock [I].
- D3: an `E9647_OT_DOPROC` hit means the 0x7001 address is outside 0xCD0960; the CP then faults at 0x56D904. Read the u64 at the reply's +0x10: hi word 8 is expected for CP DRAM (E9646 saw PA 0x3A64xxxx) [I].
- D4: the destination watch from the 0x7001 reply tells who reads the transferred data. This is not gated; the buffer reader is not located [U].
- Gate file: `artifacts/a6700-boot/gates/e9647_cp_gates.txt`. The note says 18 gates; the file has 17 distinct `E9647_*` names (24 non-empty lines). Dry-run accepted, nothing launched.

## 4. Ledger (`annotations add cp`, live on 8093, evidence `note:E9647`)

Functions: 0x50FD98 renamed `Abb_DrvHbrwGetAccessPointerAddressNow` (comment corrected: no error log for 0); 0x50FB10, 0x50FBB8, 0x50FC60, 0x50FD00, 0x50FE24 (`Abb_DrvHbrw*` from the firmware's own strings); 0x56D6FC `osdTrans::OsdTransferMsgCtrl::WaitAndExecuteUpdateExec`; 0x16A2EC `CpApp::AppUpdateIf::updateOsdTrans`; 0x16B37C `CpApp::BEAppManager::processMsgMix`. Comments on 0xB52774, 0x51464C, 0xBD893A, 0x56D84C, 0x56D80A and 0xBD2380. The note reports `annotations check` with 0 errors and `drift cp` with 0 differences.

## 5. Conflicts, corrections and open items

- **H6 conflict:** E9646 section 4 gives a static argument for `cp-vph-pnl-frame` and calls it closed statically; section 1.4 here keeps the Abb five-sequence rate cross-check open (1601 or 1602 deltas at 29.97 Hz). Neither record closes F31-H6.
- **Correction of E9646 (H3):** the E9646 note read the 0 return of `0xF48A1014` as the error path. The error branch never ran; the 0 comes from the identity range match. The E9646 H3 entry is superseded in part by section 1 here.
- **Correction of E9646 (H4):** "52 re-pulses" is the throttled log count; the edge count is 385.
- **Open, [U]:** the physical P18.3 to P17.4 path and the stage before the GIC input (H7); the consumer of the OSD buffer (`lockAndUpdateOsdTransData` not located); the 0x2002 path itself (not run); the rate of the Abb tick (H6).
- **Not verified:** the gate count (18 in the note, 17 distinct names in the file); the ledger comments were not re-checked after the F31 renumbering.

## 6. Next boundary

- Run after the E9646 transport fix (a separate emulator and harness change): one finding run past 40715 on the gates of section 3.3, from the nearest pinned rung. No such run is recorded here.
- Static: the CP receiver of the AP toggle (INTID 290 configuration and ISR) for H7.
- Camera (owner go-ahead, read-only): one `/proc/interrupts` read against a CP ring count, and the VFC2 read from E9646 section 4 for H6.
