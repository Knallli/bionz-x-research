# E9631 - the class-3 accessor `0x2B73D74` is a per-tick stack slot of the VdfDisplay executor, not a standing object; the DevPanel has no counterpart in the window, and the class-2 poster chain is the first unreached link

- **Superseded in part by:** E9635 section 6 item 3 (vt+8 of `0xD0480C` is `0x1F575C`, not `0x1F5910`; section 1.5 here is wrong; C9245). E9632 section 0, items 2 and 3 (the call to `0x6C3F56` exists, from `0x6C3DE6` in the UpdYuvPin `vt+0x14` method; the "no static callers" of section 4 is withdrawn); E9633 section 1.1 (the "factory command" label of section 1.1 is withdrawn). The per-tick accessor finding stands.
- **Date:** 2026-12-09. **Scope:** CP side only. Read-only decode of `cpapp-b.bin` (Capstone helpers and Ghidra on the CP image, no save, rename or retype) and one log-only gated co-sim run from rung `e9590` (epoch 32900) to epoch 60000. No camera, USB, SD, `/dev/mem`, firmware write, tracked-file edit or commit. No stop claim, so E9211 does not apply.
- **Labels:** [O] observed (decoded bytes, a Ghidra read or a gate line); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in a stated window.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (CP VA = file offset + `0x108000`). Gate binary `mtgst-e9607eq-fed95516`, rung `e9590`.
- **Run:** `e9634-g1` (gate file `gates/e9634_cp_gates.txt`, 5 CP gates, and the AP set `gates/e9616_ap_gates.txt`). Reached epoch 60000, exit 0, log only. Receipt and raw log in the WSL run root (not tracked).
- **Related:** E9630 (the park decision; its run `e9633-g1` and its "standing" wording are corrected here), E9633 (the 0x014F trigger chain, a different subject), E9623 (the walker and sweep), E9624 (tick fan-out: sys-event 5 to row 5), E9625 (row 3 and sys-event 0), E9621 (the callbacks that are stored but not invoked), E9627 and E9628 (the group helper and the line-out vtables), E9211.
- **Helpers (git-ignored, not tracked):** `artifacts/a6700-boot/analysis/notes/e9631/scripts/find_imm_pairs.py`, `find_ctor_inline.py`, `find_ptr_and_blx.py`, `find_vslot_loads.py`, `find_vcall_setter.py`; reused `notes/e9630/scripts/vt_slots.py` and `callsite_args.py`.

## 0. Answer in short

1. **The accessor is not standing [O].** Its address `0x2B73D74` is built again on every MTG tick: 814 constructor hits at the same address, 813 walker runs and 813 SysV handler runs in one window. It is a stack slot of the VdfDisplay executor frame, built by the executor at `0x6D102C` (LR `0x6D1031`) with class 1, then promoted to class 3 inside the same run. The word "standing accessor" used in E9630 section 6 and in the run note of E9633 is wrong and is corrected here (section 5).
2. **Builder chain, per tick [O]:** tick (sys-event 5, row 5) leads to the VdfDisplay queue, then the executor `0x6D100C`, then the constructor `0x6CEDE8` (class 1, `this` = VdfDisplay `0x1201540`), then the factory command (`vt+0x1C`), then validate, then the kind-1 arm, then the subsystem `vt+8` promotion `0x6D1154`, then the class setter `vt+0x8C` (`0x6CEE06`) with class 3, then the command `vt+8` SysV handler `0x1F5910`, then the accessor `vt+0x78(ref, 2, 0)`, then the walker `0x6D138C` on VdfDisplay (tag 2), then the sweep `0x6D1504` (`vt+0x38`).
3. **DevPanel counterpart: not present in the window [I].** No class-3 accessor bound to the DevPanel `0x1239438` is created: the promotion never runs with `this` = DevPanel, and the one constructor for DevPanel (the 0x0119 record) is class 1 and parks (E9630). A DevPanel promotion needs an executor kind-1 arm, which the K table never reaches for the 0x0119 record (E9630 section 1). The other class-not-1 source, the class-2 constructors, does not run in the window either. So there is no standing accessor in DevPanel row 0 to be released, and the counterpart is a route the co-sim never reaches (section 2).
4. **Row membership explains tag 2 on VdfDisplay but not on DevPanel [I].** Row 5 holds the VdfDisplay queue `0x9059000E`, and no row-5 slot holds `0x90590819`. DevPanel is in row 0, which is fed only by event 0 (E9625). The walk on VdfDisplay follows from the tick path, not from a property of DevPanel.
5. **First unreached link [I].** For DevPanel the release needs a class-not-1 record with `this` = DevPanel. Only a kind-1 execute (unreachable from the K table) or a class-2 SysV build can create one. The class-2 poster chain is `0x6B9F56` (inside `FUN_006B9D72`), called by `FUN_001FAFEC`, called by `FUN_006C3F56`. `FUN_006C3F56` has no static callers and no table references [U]. Although the tick path (813 events) runs, this chain does not run in the window. Its entry is the first unreached link.
6. **Hardware or software [I].** Not proven either way. The tick chain that walks VdfDisplay reads no hardware. The DevPanel gap is software: the K table and the absence of a kind-1 or class-2 record. Whether sys-event 0 (unit-2 input 15, with no co-sim source) feeds `FUN_006C3F56` is [U]: the notify stub `0x6A7894` puts a message on row 0, but no decoded code links that row-0 message to the class-2 poster. Input 15 is one candidate, not the frontier.

## 1. Task 1: builder of the accessor, its class, its binding and its trigger

### 1.1 Constructor and class argument [O]

- The constructor `0x6CEDE8` stores `r2` (class) at `ref+0xC` and `r3` (`this`) at `ref+0x10` (`strd r2,r3,[r0,#0xc]`). It writes the MsgAccessor vtable `0xD06B34` at `ref+0` (movw/movt `0xD06B2C`, plus 8).
- Direct Thumb BL sites (`a6700_disasm xrefs`, `callsite_args.py`), 12 in all: class 1 at `0x1FA776`, `0x6B2B58`, `0x6B471A`, `0x6B743A`, `0x6B8F7E`, `0x6BF016`, `0x6BF1AE`, `0x6C738C` and `0x6D102C`; class 2 at `0x1FB350`, `0x6B9F56` and `0x6D1458`. No site passes class 3. No BLX site, tail call, literal word or inline movw/movt copy of the vtable reaches the constructor (`find_ctor_inline.py`, `find_ptr_and_blx.py`).
- So the class-3 value is written after construction, by the class setter `0x6CEE06` (vtable slot `+0x8C` of `0xD06B34`, a `str r1,[r0,#0xc]`).

### 1.2 Who calls the class setter with 3 [O]

- Static: `find_vcall_setter.py` lists 40 virtual calls through slot `+0x8C`. The one that passes class 3 is `0x6D1166`, inside the promotion function `0x6D1154`: `movs r1,#3; ldr r0,[r4]; ldr.w r2,[r0,#0x8c]; mov r0,r4; blx r2` (`r4` = the ref argument).
- Runtime (`e9634-g1`): `E9634_SETCLS` 1627 hits, with `r0 = 0x2B73D74` 814 times and `r0 = 0x2B7BD74` 813 times. Each has `r1 = 3`, old class `[ref+0xC] = 1`, and LR `0x6D116F` (the call at `0x6D116C`).

### 1.3 Who calls the promotion [O]

- `0x6D1154` is slot `+8` of the subsystem class vtable `0xD07598`. The VdfDisplay vptr is `0x00D07598` (a dereference of `[0x1201540]` in the walker gate).
- Runtime: `E9634_PROMO` 1627 hits, with `this = 0x1201540` (813 + 1) and `this = 0x123D990` (813), LR `0x6D10BF` (the executor's kind-1 call at `0x6D10BC`).
- The executor's kind-1 arm (`0x6D109E..0x6D10BF`) calls `subsys->vt+8(subsys, cmd, ref)`, where `cmd` is the factory product `r6` from `vt+0x1C` at `0x6D1040`.

### 1.4 The constructor site per tick [O]

- `E9634_CTOR` 1628 hits: `r0 = 0x2B73D74`, `r1 = rec 0x1205890`, `r2 = 1`, `r3 = 0x1201540` (VdfDisplay), LR `0x6D1031` (814 hits); `r0 = 0x2B7BD74`, `r1 = 0x1241CE0`, `r3 = 0x123D990` (813); and once `r0 = 0x2B79D74`, `r1 = 0x123D788`, `r2 = 1`, `r3 = 0x1239438` (DevPanel, the 0x0119 record, icount 1,902,858).
- The ref is the executor's `sp+0xC` slot (`add r6,sp,#0xc` at `0x6D1026`), at the same stack address on each tick [I]. The DevPanel ref `0x2B79D74` sits in another stack frame.

### 1.5 SysV handler and the walker [O]

- The command object `cmd = 0x10C3AB4` (for VdfDisplay) has `vt+8` = `0x1F5910` [wrong: vt+8 is `0x1F575C`, E9635 section 6 item 3]. That function's strings are `SystemCmdSysv.cpp`, `VDF__IsClkChange` and `PanelSysvPrmGen` (Ghidra `FUN_001F5910`, decompiled read-only). Its parameters are `param_1 = cmd`, `param_2 = ref` and `param_3 = fb = [VdfDisplay+0x4150] = 0x12059C0`.
- Runtime `E9634_SYSV`: 813 hits, all with `r0 = 0x10C3AB4`, `r1 = 0x2B73D74`, `r2 = 0x12059C0`, LR `0x6D117F`, and `[ref+0xC] = 3` at entry.
- The handler calls `ref->vt+0x78(ref, 2, 0)` (`0x1F5974..0x1F5980`). That forwards to the walker `0x6D138C` with `this = 0x1201540` and tag 2 (`E9634_WALKVT` 813 hits, LR `0x1F5983`).
- The sweep `0x6D1504` runs after the walker (LR `0x6D1189`, inside the promotion) [O, E9633].

### 1.6 Trigger [I]

- The executor runs 813 times in the window, once per MTG tick (E9624: 813 ticks; sys-event 5 to row 5 to the VdfDisplay queue `0x9059000E`). The chain therefore runs per tick, not at boot. The counts are observed; the link between tick and executor is inferred.
- Whether the `0x2B73D74` slot was used before rung `e9590` is not observable: no earlier rung with the E9590 identity is stored.
- The one-off promotion `0x16E7614` (icount 1,897,441, LR `0x6D10BF`, `this = 0x1201540`) runs about 194,000 instructions before the mask-router send to DevPanel (`0x1FE7B4` at icount 1,897,635 and `0x1FE610` at 1,897,651, E9624), and before the DevPanel constructor (icount 1,902,858) [O]. Its command handler is not identified [U].

## 2. Task 2: does DevPanel have a counterpart?

| candidate counterpart | evidence | label |
| --- | --- | --- |
| standing class-3 accessor with `this` = DevPanel `0x1239438` | no SETCLS on a DevPanel ref; no PROMO with `this` = `0x1239438`; only one DevPanel constructor (class 1, the 0x0119 record) | [O-neg] |
| executor kind-1 arm on DevPanel (the promotion trigger) | the K table writes kinds 2, `0x3E` and `0x1A` only; the executor zeroes `rec+8` first (E9630 section 1, E9622); the `0x6C746A` execute never runs (E9633) | [O] and [I] (structurally unreachable for this record) |
| class-2 SysV build with `this` = DevPanel (walker-bearing) | class-2 constructor sites `0x6D1458`, `0x6B9F56` and `0x1FB350` do not run in the window; the poster chain `FUN_006C3F56` (no static callers) does not run | [O-neg]; entry [U] |
| row-0 notify to the DevPanel queue | row 0 is fed by event 0 only; no event 0 in the window (E9625, E9633 STUB0) | [O-neg] |

**Verdict [I].** The counterpart that would release the entry, a DevPanel class-not-1 record, is created only through routes the co-sim does not reach: the kind-1 arm (not produced by the decoded K table) or the class-2 poster chain (entry not identified). Nothing is created in DevPanel's name in the window, so there is no standing object in row 0. The claim that the DevPanel counterpart is a standing accessor is withdrawn.

## 3. Task 3: row membership and tag 2

- Row 5 (`0x16E73D4`) at runtime holds `0x9284074C`, `0x90590818`, `0x905A0048`, `0x91670464`, `0x9058003F` and `0x9059000E` (E9624 section 2; re-read identical in E9625 g3). VdfDisplay is `0x9059000E`. DevPanel `0x90590819` is not in row 5 [O].
- `0x90590818` (the adjacent key) is a row-5 member, not DevPanel. Whether it can carry a DevPanel record is [U]; no evidence in this session.
- The walker runs on VdfDisplay only because the tick is routed to VdfDisplay's queue. The DevPanel queue is reached by the mask router (E9624), so row membership explains the asymmetry [I].

## 4. Task 4: sys-event 0 and the class-2 poster

- Row 0 is fed by event 0 (ROM `(0,0)`), whose stub is `0x6A7894` and whose channel is unit-2 input 15 (E9626, E9627).
- The class-2 poster chain: constructor site `0x6B9F56` is inside `FUN_006B9D72` (Ghidra), called by `FUN_001FAFEC`, called by `FUN_006C3F56` [O, Ghidra callers]. `FUN_006C3F56` has no static callers and no pointer-table or ARM BLX references (`find_ptr_and_blx.py`) [O]. Its entry is not identified [U].
- The other class-2 site `0x1FB350` was not traced in this session [U]. The walker's own class-2 site `0x6D1458` runs only inside the walker.
- The row-0 notify does not connect to the class-2 chain in any decoded code. The hardware-side question (whether sys-event 0 reaches this chain) therefore cannot be closed here. No string search for row 0 or event 0 was run in the CP image [U].

## 5. Corrections to earlier records

1. **The "standing class-3 accessor `0x2B73D74`" wording is wrong.** The address is the executor's per-tick stack slot, rebuilt and promoted on each tick (section 1). It appears in E9630 section 6 (run `e9633-g1`, gate `E9633_ACC78`) and in E9630 sections 6 and 9, which inherit the wrong word. The DevPanel-bound "standing accessor" that E9630 asked for does not exist as an object. Superseded in part by this record: E9630 section 6 item 3 and section 7 item 5 (the "standing" wording), and the E9630 header line.
2. The class-3 and tick statement of the run note stands: the tick (813 ticks, sys-event 5) drives the executor, the promotion and the SysV handler.
3. E9630 section 4 (R1: "the sys-event 0 writer runs the class-2 accessor") is refined: the class-2 route and the kind-1 route are both unreached, and neither is shown to be fed by row 0.
4. The CTOR gate of run `e9633-g1` reported class-1 constructions only in the window. That is confirmed: no class-2 or class-3 constructor runs.

## 6. Runs

| run | gates | window | verdict | receipt |
| --- | --- | --- | --- | --- |
| `e9634-g1` | `e9634_cp_gates.txt` (5 CP) and `e9616_ap_gates.txt` | rung `e9590` to 60000 | reached (exit 0), log only | WSL run root (not tracked): harness receipt, gate JSON and raw log |
| dry run | same | none | validated, nothing launched | printed by the harness `--dry-run` |

Hit counts: `E9634_SYSV` 813, `E9634_SETCLS` 1627, `E9634_CTOR` 1628, `E9634_PROMO` 1627, `E9634_WALKVT` 813.

## 7. Open questions

1. [U] The entry of `FUN_006C3F56` (the class-2 poster chain) and what calls it. A table or thread entry is likely. Next: a log-only gate on `0x6C3F56` and `0x6B9F56`, with LR and `r0..r3` at entry, to see whether either runs in a window that contains an event-0 pulse. None occurs in the current co-sim.
2. [U] The identity of the one-off VdfDisplay command `0x16E7614` (icount 1,897,441) and of the `0x123D990` command `0x16E82F4`. Their `vt+8` handlers are not identified.
3. [U] The DevPanel vptr and its `vt+8`. The DevPanel subsystem is presumed to share class vtable `0xD07598` (the executor path is the same), but no runtime read confirmed it [I].
4. [U] Whether the other class-2 site `0x1FB350` is reached by any input (not traced).
5. [U] Whether `0x90590818` (row 5) can carry a DevPanel record.
6. [U] The meaning of the SysV command object `0x10C3AB4` (identity against the E9614 DevCmd tables).
