# E9644 - MTG VFC2 counter contract (0xF5411484) and the opt-in model cp-vph-pnl-frame: in run e9644-m2 the AP leaves AWAIT<1>, and unit-2 input 15 is the VPH_PNL frame tick

- **Superseded in part by:** none. Corrects E9626 section 5 (items a and b) on the source of input 15; see section 6. Companion of E9643 (wide results, which left the counter open in its section 6) and E9645 (probes of the readiness and owner words).
- **Date:** 2026-12-09. **Scope:** offline decode of the MTG VFC block and its callers, one opt-in model change in the emulators checkout (emulators commit `29f2326`), one finding run `e9644-m2` (log-only gate run, no probe), and one refused attempt `e9644-m1`. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra write, or tracked-file edit beyond this record, the claim map, the annotation ledger, the frontier table, E9626 (superseded marker only) and the friction log.
- **Labels:** [O] observed (CP bytes, a decode, a gate line or the AP request log); [O-neg] gate with 0 hits in a stated window; [I] inference; [A] assumption; [U] undetermined.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; CP VA = file offset + `0x108000`. Model: emulators `29f2326` (`qemu-a6700/hw/arm/sony-a6700-cp.c`, `qemu-a6700/a6700_options.json`). Finding-run binary `bins/e9644-acf6d1a6`, SHA-256 `acf6d1a6842e2a30...`, loaded with a recorded rebind (`A6700_REBIND_QEMU`, `A6700_REBIND_DROPPED_OPTS`, `A6700_REBIND_DROPPED_CP_ARGS`). Rung `e9590` (epoch 32900).
- **Notes (git-ignored working notes, not tracked):** `artifacts/a6700-boot/analysis/notes/e9644/e9644_vfc2_contract.md` (the contract and run notes this record summarises), `artifacts/a6700-boot/analysis/notes/e9644/apreq_e9644-m2.txt` (AP request log of the finding run, 331 lines, numbered #241 to #571), gates `artifacts/a6700-boot/gates/e9644_cp_gates.txt`.
- **Related:** E9643 (section 6, the counter question), E9645 (readiness and owner probes), E9626 (sys-event 0 chain), E9551 (channel-7 counter, the pattern the model follows), E9598 (VPH sync INTIDs and router inputs 24 and 25), E9211 (observer-free rule).

## 0. Answers in short

1. [O] The release owner counter 0xF5411484 is MAIN_L of VFC2, a frame counter in the MTG VFC block. Its register layout, readers and writers are known (section 1). Boot init enables VFC2 (section 2).
2. [I] VFC2 counts VPH_PNL frames, and unit-2 router input 15 (sys-event 0) is the VPH_PNL frame sync. VFC3 counts VPH_LINE, and input 16 is VPH_LINE. This replaces the open source of input 15 in E9626 with an inference (section 6).
3. [O] The opt-in model `cp-vph-pnl-frame` (default off) advances VFC2 and raises input 15 on every VPH_PNL tick. In run `e9644-m2`, with no probe, the AP leaves AWAIT<1> [I, from the observations that follow]: DevPanel replies with status 0, 331 AP requests (17 in `e9643-sa`), and the UART reaches `rep_shooting`.
4. [I] F29's named blocker, the channel-2 counter model, is met by the opt-in model. The block moves to the known M0 lookahead state (FINDINGS M0, E9440). The next work item is the CP replies that stand-ins still answer (the M6 line of FINDINGS), not a new wait (section 8).

## 1. The VFC block is the MTG frame-counter block [O]

Source: the MTG register-name table at 0xE75174 (16-byte rows `{name, 0, 0, offset}`, names `MTG_REG_VFC*`), the accessors below, and the reader 0x52CE54.

| Address | Name (debug table) | Writers and readers [O] |
| --- | --- | --- |
| 0xF5411400 | MTG_REG_VFC_CONTROL | bit 0 0xB846E2; bit 4 0xB84726; bits 10:8 0xB8476A (also a tail call from 0x671D32 with 0 or 2); bit 16+k 0xB847AE, read 0xB847FA; bits 25:16 0xB8481C |
| 0xF5411404 | MTG_REG_VFC_EN | bit k set or clear through 0xB8485C(k, on); mask table 0xE77A14 = 1<<k, k 0..9 |
| 0xF5411408 | MTG_REG_VFC_RESET | bit k set 0xB84900(k); all bits 0xB8493E |
| 0xF541140C | MTG_REG_VFC_RESET_PCLK0 | register dump 0xB861E4 only |
| counter k base | 0xF5411410 + 0x38*(k & 3) + 0x100*(k >> 2), k = 0..9 | |
| +0x00 | VFCk_SUB | read by 0x52CE54 (& 0xFFFF, third output word) |
| +0x04 | VFCk_MAIN_L | read by 0x52CE54 (& 0xFFFFFF, second output word), read twice |
| +0x08 | VFCk_MAIN_H | read by 0x52CE54 (consistency check only) |
| +0x0C..+0x18, +0x1C..+0x28 | VFCk_INT0 / INT1 registers | writers 0x52D114, 0x52D300, 0x52D418; callers are debug and test tables only |
| +0x2C, +0x30 | VFCk_MAIN_LDVAL_L/H | 0x52D71C (debug and test only) |

Units: VFC0 0xF5411410, VFC1 0x448, **VFC2 0xF5411480 (SUB), 0xF5411484 (MAIN_L), 0xF5411488 (MAIN_H)**, VFC3 0x4B8, VFC4 0x510, VFC5 0x548, VFC6 0x580, VFC7 0xF54115B8/BC/C0 (the E9551 channel-7 counter), VFC8 0x610, VFC9 0x648. The tbb table of 0x52CE54 (cases 0..9) gives the same bases [O]. Debug commands name the index `[vsync]` [O].

Readers and writers [O]: VFC2 is read only by 0x52CE54, through the SYS_EVENT table (0x1E3A3A) and the test path 0x1A1C54; direct callers of 0x52CE54 use VFC 0, 7 or 9 only (25 call sites checked). VFC2 registers are written by no code outside the debug and test tables and the dump 0xB861E4. Enable and reset are written at 0x671C5E only (plus debug and test).

## 2. What drives VFC2

- [O] Boot init VTM_MtgInit (0x671C5E; the RECV configuration 0xB7B8FE that E9551 found applied in the rung runs from it) does: VFC_CONTROL bits 10:8 = 0, bit 0 = 0, bits 25:16 = 0, reset all (0xB8493E), then `MTG_VfcSetEnable(0,1)`, `(9,1)`, `(7,1)`, **`(2,1)`**, `(3,1)`.
- [I] Since 0xF5410A30 was found set by this function's callee in rung e9518 (E9551 section 3.1), VFC_EN bits 0, 2, 3, 7 and 9 are set in the rung. The run-start log of the model reads VFC_EN back (section 4).
- [O] SYS_EVENT notify 0x1E396C maps event to class (table 0xD02B98; event 0 is class 0) and class to VFC (table 0xD02AFC, 3-word rows `{vfc, class, next}`): class 0 -> VFC2, class 1 -> VFC3, class 2..4 -> VFC4..6, class 5 -> VFC7, class 6 -> VFC8, class 7 -> VFC9, class 8 skips the read. It then calls 0x52CE54(vfc) and sets status bit 0xB7F510 (table 0x1E3DB8[event]) in 0xF5410800 (bit 16 for event 0, bit 28 for event 5). Word 0 of the SYS_EVENT slot is MAIN_L[23:0] (E9643).
- [O] Class 5 is INTID 0xFB (RECV), which reads VFC7, the frame counter the E9551 model advances once per RECV tick. So for class 5 the sys-event of sync X reads the VFC of sync X [O/I].
- [O] MTG test command 0x1A25E0 (vtable 0x10BEBF8, slot 5, via 0x1A213C): case 0x24B reads VFC9 and VFC2 (index 8 and 1 of table 0x1A1C94), configures VPH_PNL (0xB7D3FA: 0xF54101B8/BC, period 0xB817FC, enable 0xB8179C(1)), waits, and reads VFC9 and VFC2 again. Case 0x24C does the same with VFC3 and VPH_LINE (0xB7D50C, 0xB81912, enable 0xB818B2(1)).
- [I] **VFC2 counts VPH_PNL frames; VFC3 counts VPH_LINE "frames"; VFC9 is the reference.**
- [O] Sys-event 0 is unit-2 router input 15 (E9626 router record 3); sys-event 1 is input 16.
- [I] **Unit-2 input 15 is the VPH_PNL frame sync, and input 16 is VPH_LINE** (sys-events 0 and 1 read VFC2 and VFC3). This replaces the open question of E9626 with an inference, and it moves the input-15 candidate of E9626 5a to input 16 (section 6).
- [O] Period: VPH_PNL register 0xF54109A0 = 0x800DBF23 at rung e9590 (the cp-vph-sync run-start log of `e9643-sa` and `e9643-na`): bit 31 on, 900,900 clocks, which is 33.367 ms at 27 MHz [A]. VPH_LINE 0xF54109A8 = 0x800DBF23 as well (enabled, same period). Unit-2 enable 0x7D (channels 0, 2, 3, 4, 5, 6; channel 6 is input 15, armed) [O].
- [U] The phase of input 15 against the cp-vph-sync input-24 pulse (E9598 [A] drives input 24 from the same VPH_PNL timer). The meaning of the VFC_CONTROL bits, the SUB counting (sub-frame clock), whether VFC_RESET self-clears, and status bit 16 of 0xF5410800 (read and stored only).

## 3. The model: `cp-vph-pnl-frame` (emulators `29f2326`)

Opt-in `[model]` option of machine `sony-a6700-cp`, default **off**, listed as an unverified model in `tests/test_a6700_default_on.py` (`unverified-model`) until verified.

| Item | Value | Tag |
| --- | --- | --- |
| Prerequisite | `cp-vph-sync=on` (its VPH_PNL timer and unit-2 status path). Refused together with `cp-evr-diag-pulse=15` (the stand-in; code check in `sony-a6700-cp.c`, emulators 29f2326). The commit message names `cp-evr-diag-input=15`, which is wrong. | [O] code |
| Source event | each cp-vph-sync VPH_PNL pulse (period ((0xF54109A0 & 0x3FFFFFF) + 1) clocks of 27 MHz [A]; 29.97 Hz at the rung [O]) | [I] |
| Counter | 0xF5411484[23:0] += 1, bits 31:24 kept, only while VFC_EN 0xF5411404 bit 2 is set | [I] |
| Input | then unit-2 input 15 through `cp_vphs_set_status` (the status bit of each enabled channel that selects 15; INTID 0x29 level) | [I] |
| Order | counter before the input pulse, as `cp-mtg-recv-tick` | [A] |
| Untouched | SUB 0xF5411480, MAIN_H 0xF5411488, INT0 and INT1, LDVAL, VFC_RESET (plain storage) | [U] |
| Reset value | plain storage (0 at rung e9590 [O]) | |
| Snapshot | blob `cp-vph-pnl-frame`, written only with the option on; existing struct layouts unchanged | |
| Log | run start: VFC_CONTROL, VFC_EN, VFC_RESET, the VFC2 words, the unit-2 input-15 flag, the channel-6 select and the enable | |

Not in the model: VPH_LINE -> VFC3 and input 16 (same evidence class, sys-event 1 to row 1). It is the follow-up row H10 of F29.

## 4. Finding run `e9644-m2`

- [O] Start at rung `e9590`; window epochs 32900 to 40000; wall time 74.6 s. The harness stopped the run at the epoch bound (QMP peer stop). It did not stop on a verdict, and no stop claim is made.
- [O] Options: `-machine cp-vph-pnl-frame=on`, `--trace cp` on both sides, gates from `e9644_cp_gates.txt`. No probe, no `cp-evr-diag-pulse`, no `cp-evr-diag-input`. The note records no gdb and no single-step.
- [O] The model ticked 212 frames at 29.97 Hz. VFC_EN stayed 0x28D (bit 2 set). VFC2 MAIN_L counted 1 to 0xC8, and each frame set unit-2 input 15 (channels 0x40, status 0x44).
- [O] CP gates: SYSV 213; STUB0 212 (r0 = 0 every time); W0STORE 425 (r6 alternated 5 and 0; r8 = 0 every time).
- [O] DevPanel path: DISP_DP 3; DPEXEC 3 (pc 0x6C746A, the owner gate passed); DP_REPLY 3 with r2 = 0 (status 0); DP_DEFER 0. SINK 7: two objects, 0x12016E0 (4 hits) and 0x12395D8 (3 hits), the last hit at about epoch 35396.
- [O] AP traffic: 331 requests by epoch 40000, against 17 in `e9643-sa`. The destination mix matches `probe-e9643-own` (338 requests, E9645).
- [O] The AP UART reaches `scr0039_boot -> rep_boot -> rep_shooting`, `dlg_etc019`, `scr0132_0001`, then the login table and `BSA_trace ... BTM_SetTraceLevel`. This is the sequence of `probe-e9643-own`. Runs `e9643-sa` and `e9643-na` print nothing after the snapshot.
- [I] The AP therefore leaves AWAIT<1> with the modelled counter and no probe or diagnostic stand-in. The direct check (`a6700_trace never-ran` on the AWAIT<1> return addresses) ran for more than 300 s and was stopped. The UART sequence and the request count are the evidence instead (section 7, item 3).
- [O] No stop in the window. The AP keeps issuing requests to the end bound, and the link is healthy at the end: the last request is #571 (`0x92b4086f`, len 0x5E0), served with READ_RESP status 0. Most of the late traffic is periodic `0x92a208fc` (len 0x60, ack-only row) and `0x92b4086f` (1504-byte notify, the existing drop-ack row).

## 5. Refused attempt `e9644-m1`

- [O] The first attempt of the same gate set was refused at pair load on pair identity. The refusal is not evidence and is not used by any claim.
- [U] The receipt of `e9644-m1` is not stored under `artifacts/` at the time of writing. The working note says it is kept, but no file with that id was found in the tree (search of `artifacts/` and `docs/` on 2026-12-09). Its content is therefore not restated here.

## 6. Correction to E9626 section 5 (input 15 and input 16)

E9626 section 5 listed the candidate sources of input 15. Two of its items are corrected here, and E9626 carries a superseded-in-part marker that points to this section:

- **5a (VPH_LINE generator, enable `0xB818B2`):** [I] VPH_LINE is input 16, not input 15. Its enable setter has 0 hits in the E9626 window, which is still [O-neg] (E9626 section 5a).
- **5b (VPH_PNL):** E9626 said "not input 15 by any evidence [O]". [I] VPH_PNL is input 15: VFC2 counts its frames (section 2), and the model of section 3 uses that source. This is an inference; the physical wiring is not verified (section 7, item 4).

The E9626 chain of section 1 (input 15 pulse, event 79, channel 6, delegate, notify, row 0) is unchanged.

## 7. Open items

1. [U] VPH_LINE -> VFC3 and input 16 stays unmodelled. Nothing in `e9644-m2` needed it. Proposed as row H10 of F29, low priority.
2. [U] Whether all SINK hits are released is not checked: the four hits on object 0x12016E0 (r14 0x6D10F3), and the three on 0x12395D8 (not in the open item of the working note, listed here for completeness).
3. [U] The `never-ran` check of the AWAIT<1> return addresses was stopped after more than 300 s. The exit from AWAIT<1> is therefore shown by the UART sequence and the request log only, not by a never-ran result.
4. [U] The physical wiring of input 15 (the SoC source of the VPH_PNL pulse) is not in the firmware. Section 2 gives the counter and table evidence only.
5. [U] The phase of input 15 against the input-24 pulse; the meaning of VFC_CONTROL bits; SUB counting; whether VFC_RESET self-clears; status bit 16 of 0xF5410800.

## 8. Frontier status and next boundary

- [I] The F29 blocker named in its statement, the channel-2 counter model, is met by the opt-in model (section 3). The frontier is marked resolved by it in `docs/a6700-cp/frontier/F29.toml` and as state `done` in the map. The resolution is for that blocker only: H5 (the input-15 wiring) stays open, and the default stays off until the model is verified.
- [I] The block moves to the known M0 lookahead state (FINDINGS M0, E9440). The next work item is the CP replies that stand-ins still answer (the M6 line of FINDINGS), not a new wait. The next frontier is opened separately as F30 by another research agent.
