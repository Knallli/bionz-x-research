# E9882 - the PanelEvf channel drivers waited for bit 0 of `0xF1250000 +0x0B0` that `cp-reg-store` kept at 0; the new default-on model `cp-disp-latch` lets the mode change return 0 and the boot panel-out record finish (cold run `gate-e9882-cold`); the next blocker is the EVF channel notification `{4}`

**Date:** 2026-12-12 · **Round:** E9882 (follow-up of E9881) · **Type:** static decode of `cpapp-b.bin`, one hardware model (emulators `c381ddc`, local), one gated cold run to epoch 2500; no camera access, no probe.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown.

Id note: `knowledge_map next-ids` printed E9883; this record uses **E9882**, the id of its working notes `notes/e9882/panelevf-drivers.md` and `run-gate-e9882-cold.md` (git-ignored).

## Inputs and tools

- CP image `cpapp-b.bin` (VA = file offset + `0x108000`); rung `e9874c-e40000` and run `gate-e9874-cold` for the static side (`a6700_trace never-ran`, `mmio --range`); typed C of the named functions from the derived Ghidra (`decomp/`).
- Run `gate-e9882-cold` (`~/a6700-runs/gate-e9882-cold`): binary `e9882-disp-latch-0c6162af` (sha256 prefix `0c6162af2dee4d35`), emulators `c381ddc` on top of `d39046a` (both local, not pushed); preset `e9874-head` with `--qbin` override (F-090 warning only), `--cold`, CP options of the preset (`cp-vph-pnl-frame cp-camv-sync cp-mtg-ref-tick cp-sio-window cp-sio-xfer cp-sio-peer-bonobo`) plus default-on `cp-disp-latch`; CP Backup `ms-lg-ring`; `bonobo.bin` preload at `0x9108000`. Gate file `gate-e9882-cold.cp_gates.txt` (97 gates: the e9874 set plus 29 new, sha256 prefix `1ce93818f842a0ee`), AP gates `e9874_ap_gates_merged.txt`, `--trace cp`, `--trace-insn cp:69dc64+0x3c0`, stop at epoch 2500 (verdict `reached`). Gate plugin and trace plugin of preset `e9874-head`.

## 1 The generic channel driver [O/I]

- [O] The five PanelEvf channels are instances of one generic channel driver (task body `0x1D9A84`): an event-driven state machine with 7 states, a 10-event table at `0xCF7710` (state*10 + event; Thumb stubs `0x69BC5A..0x69BD2A`), a receive step `0x1D93AC` (`osal_rcv_msg_tmo` on the channel mailbox, then table dispatch), a callback table at `obj+0x88..` and a device flag at `obj+0x138`. Channel objects (rung `e9874c-e40000`): `0x01200030` (task `0x2C`, mailbox `0x027D0727`, flag `0xD`), `0x01200190` (task `0x2D`, `0x027D072A`, flag `0xE`), `0x012002F0` (task `0x2E`, `0x027D0728`, flag `0xF`), `0x01200450` (task `0x2F`, `0x027D0729`, flag `0x10`), `0x012005B0` (task `0x30`, `0x027D072B`, flag `0x12`). Only `0x2C` (mailbox `0x727`, the EVF child) and `0x2E` (mailbox `0x728`, the DevPanel child) received a command. The framework has no strings that name a channel; the Panel/EVF assignment comes from the child sequencers (E9881).
- [O] The command handler in state 2 (`0x69DC8E`) records the command, sets its own bit in the shared flag `0x11` (`0x69C316`), waits for all five bits (`0x69C366`, pattern `0x1F`) and runs the long handler `0x1D9D2C`: request code 1 plus `wai_flg(obj+0x138, 0x40)` (`0x69DF62`), code 2 plus `0x02`, code 3 plus `0x04`, code 4 plus `0x08`; then the reply `0x69BF76` (status 3, then 0).
- [O] The driver itself touches no MMIO, GPIO, SIO or I2C and arms no timer (framework code `0x1D9xxx/0x69Cxxx/0x69Dxxx` has only osal calls) [I; a per-callee scan of the callback stubs was not done, U]. The device layer behind it is the VPH display DDS service (`vph_dds_get_memory`, `vph_dds_on` in the init `0x546168`).

## 2 Who sets the bit the Panel task waits for [O]

- Flag `0xF` bit `0x40` of the Panel channel is set by `0x1D9558` (the channel's device-event handler) case `0x30000001` with payload 1, through `SetFlag` `0x69C0F6` (`set_flg` `0x5DD46C`, task context). The message is posted by the vph_dds device layer `0xBAE05A` to `0x5452A0` to `0x69BD62` (a direct call, not a queue) when the DDS bring-up state machine (global `0x02268F7C`, state function `0xBAE896`) reaches state 7. In the rung it is at state 6: the mode-3 request `0xBAA8A8(3)` is answered by the mode manager task `0x49` (entry `0x231984`) with an error callback (-6), because the hardware mode change `0x0072494E` times out polling `0xF12500B0` bit 0 (10 reads, all 0).
- [O] Flag `0x11` bit 0: `set_flg(0x11, obj+0x13C)` from `0x69C316` inside the Panel task's own command handler, only after its `0x40` wait ended. The EVF task `0x2C`'s wait on flag `0x11` is therefore a barrier that depends on the Panel wait [I].
- [O] The earlier gate (E9881) watched `0x5DD6B4` = `iset_flg` (ISR variant). `0x5DD46C` is `set_flg` (task context). "No `set_flg` seen" did not cover task-context setters.
- [O] Coverage in `gate-e9874-cold`: ran `0x1DA13C`, `0x69DF62`, `0x1D9558`, `0x54F828`, `0xBA8852`, `0xBAE1B2`, `0x231CBC`, `0x72494E`, `0xBAA8A8`, `0xBAA9A8` (error branch). Never ran: `0xBAE05A`, `0x5452A0`, `0xBAE8DE`, `0xBAA9E4` (success branch of the callback), `0x725992`.

## 3 Missing-model check (playbook 2d) [O]

- Signs: timeout instead of completion (the mode change returns 1 after 10 reads, `+0x0B0` all 0 at pc `0x724C30`); success callback branch never ran; a polled unmodelled register: `0xF1250000` is `cp-reg-store` plain storage, which `a6700_trace mmio --unmodelled` counts as modelled, which is why the E9881 list did not show it.
- INVENTORY C26 (`0xF1250000`, stub) is the blocker from this record on. The static contract `docs/a6700-cp/cp-map/contracts/f1250000-disp-panel.md` (round 3) said `+0xB0` has bit 0 clear always; that rule makes `0x72494E` fail, because the mode change polls bit 0 SET after the start write. The contract's latch-ready mask table ({`0x14`, `0x94`, `0xA94`} by `+0x0A4 & 3`) is confirmed here.
- Siblings: `qemu-a6400/qemu-overlay/hw/{misc,display}/` and `src/a6400/devices/*.py` have no `0xF1250000` or DDS or latch register; the GPL kernel tree of ILCE-6700 has no hit for the base or `vph_dds` (searched those places only) [O-neg]. No existing CP option maps `0xF1250000` apart from `cp-reg-store`.

## 4 Contract of the mode change and the model [O firmware / A model]

Firmware `0x0072494E` (disassembly `0x724C16..0x724CB0`) [O]: (1) write `+0x004 := 1` (`0x724C26`; also table row 0 of `0x10C764C`, loop at `0x7249A8`); (2) poll `+0x0B0` bit 0 (up to 10 reads, `0x558F38` timed wait of `0x140` ticks between reads; timeout returns 1); (3) poll `+0x0B0` bit 2 (up to 10 reads, 13 ticks apart; timeout returns 2); (4) both seen: RMW `+0x094` and return 0. Other readers of `+0x0B0`: `0x7248EA` (`(v & m) == m`, m in {4, 0x84, 0xA84} | 0x10, 10 reads), `0x724DB2` (waits bit 0 CLEAR, unbounded, after a `+0x0A0` write). Before the start, the function copies register rows from the record at `0xD2C308 + ...` to `0xF1250000` (offsets `+0x004`, `+0x0A4`, `+0x408`, `+0x014`, ... `+0x0B4`, and `+0x0B8` x13 rows) and reads `+0x0A4 & 3`.

Model `cp-disp-latch` (emulators `c381ddc`, local, default on, state in the existing page, layout-neutral but not inert for pinned rungs) [A]: `+0x0B0` reads `ready[min(+0x0A4 & 3, 2)]` ({`0x14`, `0x94`, `0xA94`}), OR bit 0 when a start is pending; a write of `+0x004` with bit 0 set marks the start pending; the first read consumes it. This satisfies polls 2 and 3 and `0x7248EA` at once and `0x724DB2` after the first read. No interrupt and no timing (the ticks are guest sleeps). [A] That bit 0 is a pulse rather than a level, and its length, are decided by no code; a level that stays set would hang `0x724DB2` [I]. The exit counter `cp_disp_latch_pulses` is not printed (gap).

## 5 The run `gate-e9882-cold` [O]

Prediction written before the run (notes section 6) against outcome:

| prediction | outcome |
|---|---|
| `0x72494E` returns 0 | `MODE_EXEC` x1, `MODE_START` x1 (`0x724C26`), `MODE_CB` x1 with r0 = 0 (before: error branch); mode requests 2 then 3 |
| `0xBAE05A` runs, `0x5452A0` posts `0x30000001` | `VDDS_NOTIFY` x2, `VDDS_POST` x2 (`r1 = 0x30000001`, r2 = 1; DDS channels 0 and 2); `0x02268F7C` = 7 in rung `e9882c-e2300` (was 6) |
| `set_flg` on the Panel object bit `0x40`, barrier opens | `DEVFLAG_SET` x4 (`0x012002F0` bit `0x40` from `0x5452FD`, `0x01200030` bit `0x40` from `0x5452FD`, and the init bits); `0x69C316` and `0x69C366` ran |
| PanelEvfInfraCmdComp runs, tags `0x2F` and `0x2D`, boot record finishes | see below |

1. Verdict: reached epoch 2500; abort handler `0x625C00` and monitor `0x5F4E74`: 0 hits [O]. AP uart 176 lines at epoch 2500 (the 411-line baseline belongs to a 60000-epoch run; not comparable).
2. `PanelEvfInfraCmdComp` `0x1FE578` ran x4 (before: 0); `forwardWalk` caller `0x1FE5DA` x4 from epoch ~1876 = tag `0x2F` [O: `a6700_trace callers 0x6CEF26`]. The `E9882_FWD` / `WALKPOOL` gates were capped at `max=400` and filled with tags 2 and `0x25` before ~1876, so their r1 histogram does not show `0x2F` (my cap).
3. Tag `0x2D`: [O] `OtherBlockAccessor::send` `0x1FE904` callers `0x6BFF06` x2 (first ~1876), `0x1F9882` x1, `0x6BCD78` x1; the site `0x6BFB0C` predicted in E9881 never ran, nor did the other predicted sites. [I] Tag `0x2D` occurred through these Trigger records (the capped gate cannot show the tag).
4. Boot panel-out record: parent re-entry `0x6B4BA6` x1 (~1876), `0x6B4BAA`, `0x6B4BE0`, `0x6B4BF0`, `0x6B4C10` ran (never before); `Execute 0x1F2838` x7, sequencer `0x1F98C8` x8 (2 at the same point before) [O]. [I] The parent completed its stage clean-up; not proved by a record-state read [U].
5. Out-select word: `SetOutSel` `0x6CFA8C` x5: `r1 = 5` (r14 `0x6BFA61`, x2, the boot children), then `r1 = 0` (r14 `0x6BFEBB`, x2, new) then `r1 = 4` (r14 `0x1F9995`, the sequencer case, new) [O]. The word is no longer left at 5. (E9879: 5 is the type-`0x21` constant; stays.)
6. Frame-path gates: OSD post `0xBA525A`, GO `0xB44A36`, OSD builder `0x1F71FC`: 0 hits; `E9870_FRAME_APPLY` x63, `VPH_DISPATCH` x61, display chain `0x731D52` / `0x731C3C` / `0x731F62` x63 (unchanged) [O].

## 6 The new first blockage [O at epoch 2300, rung `e9882c-e2300`]

- Task `0x2C` (EVF channel `0x01200030`, mailbox `0x027D0727`) is parked in `wai_flg` flag `0xD` (cb `0x01A74668`), pattern `0x8`, flag value `0x40000`: it sent request code 4 to the DDS and waits for notification `0x30000001` with payload 4 (`0x1D9558` case 4, `SetFlag` bit `0x8`). The Panel task `0x2E` is back in `osal_rcv_msg` (queue `0x728`).
- DDS channel 2 (per-channel records at `0x2268C40 + ch*0xA8`): present flag 1, `+0x6C` = 1, `+0x70` = 1. The code-4 notification needs the pair (`+0x6C`, `+0x70`) = (4, 3): `0xBADF48` branch `local_1c == 4 && local_20 == 3` calls `BAE05A(ch, 3, 4, ...)` [I: decompile]. The writers are the `BAE05A` callers with `param_5`/`param_6 == 1`; `0x54676C` and `0x546A18` ran, and `0x5465D0`, `0x546B08`, `0xBAABD0`, `0xBAE35C`, `0xBAE400`, `0xBAE480`, `0xBAE69E`, `0xBAE8FC`, `0xBAE9AA`, `0xBAEAB0`, `0xBAEB32`, `0xBAECFE` never ran [O: never-ran].
- AP: did not reach `rep_shooting` in this 2500-epoch window; no conclusion.

## Assumptions, failures, limits

- [A] Model semantics of bit 0 (above). One run, no repeat. The rungs `e9882c-*` were written into the repository's `artifacts/a6700-boot/snapshots/cosim` (the run was launched without `--like`), not into the store, and are not pinned. Old rungs are not inert under `cp-disp-latch` (the register state differs for the page), so a new lineage is needed (cold run, new preset, combined binary with `d39046a`).
- Tooling friction: `--trace-insn` keeps only the last range given; `--preset` with `--qbin` prints the F-090 warning and takes the preset plugin (no `--plugin`); a per-gate `max=` cap hides later hits of periodic functions.

## Supersedes

- E9881 section 4 ("the producer is a device or peer task that nothing in the co-sim raises"): the producer is the mode manager task `0x49` through the DDS notify, gated by a status bit of `0xF1250000`.
- The contract file `f1250000-disp-panel.md` rule "`+0xB0` bit 0 clear always" (for the mode change).

## Next boundary

1. The EVF channel notification `0x30000001` payload 4 for DDS channel 2 (pair `+0x6C`/`+0x70` = 4/3): classify the never-run `BAE05A` callers in `0x546xxx` and `0xBAxxxx` and find what starts the 2 -> 3 -> 4 progression (F31-H35).
2. A new lineage for the combined binary (`c381ddc` on `d39046a`) with its own preset and rungs in the store.
