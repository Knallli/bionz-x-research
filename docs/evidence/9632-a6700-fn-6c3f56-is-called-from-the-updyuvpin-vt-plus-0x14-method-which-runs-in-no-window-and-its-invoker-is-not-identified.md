# E9632 - the class-2 poster head FUN_006c3f56 is called from the UpdYuvPin vt+0x14 method, which never runs in the window; its invoker is not identified, and the upward chain from the first index is refuted

- **Superseded in part by:** E9633 section 1 (cmd `0x014F` reaches the CP through DataflowInfra `SendVDF_UpdateYuv`, cmd `0x0300`, and does not construct a DevCmdUpdateYuvPin as decoded; the working hypothesis of this note set is not supported). The UpdYuvPin chain of this record is not contradicted.
- **Date:** 2026-12-09. **Scope:** CP side only. Linear decode (`tools.research.a6700_disasm`), read-only Ghidra on the CP image (no save), the index `tools.research.a6700_refs` (fixed in commit `c9953514b`, which made the index boundary-aware and verified its callers and vcall narrowing), and two log-only gated co-sim runs from rung `e9590` (epoch 32900) to epoch 60000, the second with positive controls. No camera, USB, SD, `/dev/mem`, firmware write, tracked-file edit or commit. No stop claim, so E9211 does not apply.
- **Labels:** [O] observed (decoded bytes, Ghidra read, index output that was verified by decode, or a gate line); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in a stated window.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (CP VA = file offset + `0x108000`). Gate binary `mtgst-e9607eq-fed95516`, rung `e9590`.
- **Related:** E9638 (the class-2 poster chain; its "no static callers" wording is corrected here), E9637 (the park), E9621 (the UpdYuv callbacks are stored and not invoked), E9612 (the sync and async state word), E9624 (the tick fan-out), E9627 and E9628 (the group helper and the line-out vtables), E9211.
- **Notes (git-ignored, not tracked):** `artifacts/a6700-boot/analysis/notes/e9632/e9632_fn_6c3f56_entry_and_trigger.md`; helpers `scripts/table_neighbourhood.py` and `scripts/record_table_scan.py`; the 483-site list `vcalls_0x14_updyuvpin.txt` (index output, not reproduced here). Gate files `artifacts/a6700-boot/gates/e9635_cp_gates.txt` and `e9635b_cp_gates.txt`.

## 0. Answer in short

1. **Direct caller of `FUN_006c3f56` [O].** The only code that calls `0x6C3F56` is at `0x6C3DE6` (`bl`, verified by linear decode). That `bl` sits in the method at `0x6C3D98` (`push {r4-r7,lr}`), which is **vtable slot +0x14** of `VDF::DevCmdUpdateYuvPin` (vtable `0xD057E0`, slot word `0xD057F4 = 0x6C3D99`) and of `VDF::DevHdmiCmdUpdateYuvPin` (vtable `0xD05F68`, slot word `0xD05F7C`). The call is conditional: the method makes two virtual calls (`vt+0x30` on its argument, then a status read) and calls `0x6C3F56(r8, r6, r4)` only when `(status & 0xF0) == 0x10`.
2. **Why Ghidra reports no callers [O].** Ghidra has no function at `0x6C3D98` and no cross-reference to it, although the vtable word points there. So `FUN_006c3f56` shows `caller_count 0`. That is an artifact of a vtable-only method that Ghidra has not defined. It is not evidence that the call is absent. **E9638 section 4 ("no static callers") is corrected by this item.**
3. **The class-2 chain below `FUN_006c3f56` is confirmed [O].** Ghidra: `FUN_001fafec` (body `0x1FAFEC..0x1FB26B`) has one caller, `FUN_006c3f56`; `FUN_006b9d72` has one caller, `FUN_001fafec`. The class-2 constructor site `0x6B9F56` is interior to `FUN_006b9d72` (index; the exact site is [I] until re-decoded). So the E9638 chain `FUN_006B9D72 <- FUN_001FAFEC <- FUN_006C3F56` holds.
4. **The other class-2 site `0x1FB350` is interior to `FUN_001fb2dc` [O]**, the `DevCmdUpdateYuvPin` vt+0x2C handler (vtable `0xD057E0` slot 11, word `0xD0580C`). `FUN_001fb2dc` has zero Ghidra callers, because it is also vtable-only.
5. **Trigger, as far as it is established [I].** `FUN_006c3f56` runs only if the UpdYuvPin or DevHdmi UpdYuvPin `vt+0x14` method runs with a status nibble of `0x10`. That method is entered only through a virtual call at slot `+0x14` on one of those objects. The index lists **483 generic `ldr rX,[rObj]; ldr rF,[rX,#0x14]; blx rF` sites** for that offset with no object-type narrowing [O]. The class-restricted search (`--local`) returns 0 [O]. The invoker is therefore not identified [U].
6. **Measured in the window: the chain never runs [O-neg].** In `e9635-g1` and `e9635-g2` (rung `e9590` to 60000; positive controls on in `g2`) the entries `0x6C3D98`, `0x6C3DE6`, `0x6C3F56`, `0x1FAFEC`, `0x1FB2DC`, `0x269DB0` and the task entries `0xBD74E6` and `0xBD754E` have 0 hits. The gate sits on the method entry, so any virtual call that targets `0x6C3D98` would hit, whatever the object. So no UpdYuvPin or DevHdmi UpdYuvPin `vt+0x14` call happens in the window.
7. **First unreached link [I].** The virtual invocation of `vt+0x14` on an UpdYuvPin or DevHdmi UpdYuvPin object (entry `0x6C3D98`). Everything below it (`0x6C3F56`, `0x1FAFEC`, `0x6B9D72`, and the class-2 constructors) is downstream and not reached.
8. **Frontier: software or hardware, not decided [U].** The software chain into the UpdYuv objects is already shown unreachable (E9621: the UpdYuv and VfxmixCb callbacks are stored by their arming code and never invoked; E9612: the sync and async state word `0x02268C2C` is RAM that the emulator does not model). The likely origin is an HDMI or YUV update event whose source the co-sim does not provide, so the leaning is "unmodelled source" [I]. No source is identified.

## 1. The entry chain, verified link by link

| link | caller to callee | evidence | label |
| --- | --- | --- | --- |
| A | `0x6C3D98` (`vt+0x14` of DevCmdUpdateYuvPin and DevHdmi) to `0x6C3F56` (`bl` at `0x6C3DE6`) | linear decode of `0x6C3D98..0x6C3DF0`; the `bl` bytes are `00 f0 b6 f8` | [O] |
| B | vtable `0xD057E0` slot +0x14 (word `0xD057F4`) to `0x6C3D98` | index vtable `0xD057E0`; word `0xD057F4 = 0x6C3D99`; no Ghidra xref to `0x6C3D98` | [O] |
| C | `0x6C3F56` to `FUN_001fafec` (`0x1FAFEC`) | Ghidra callers of `0x1FAFEC` = `FUN_006c3f56` (count 1) | [O] |
| D | `FUN_001fafec` to `FUN_006b9d72` (`bl` at `0x1FB074`) | Ghidra callers of `0x6B9D72` = `FUN_001fafec` (count 1) | [O] |
| E | `FUN_006b9d72` to class-2 SysV constructor `0x6B9F56` (interior) | index interior site; not re-decoded | [I] |
| F | UpdYuvPin vt+0x2C (`0x1FB2DC`) to class-2 site `0x1FB350` | index interior site; Ghidra `0x1FB2DC` size 212 | [I] |
| G | any caller of `DevCmdUpdateYuvPin` vt+0x14 | 483 generic vcall sites, no narrowing | [U] |

The class-2 path therefore begins at `vt+0x14` of the UpdYuv objects, not at a free-standing function. This corrects E9638 section 4 and section 7 item 1, which expected a table or thread entry.

## 2. Refuted upward chain (index-derived, not used)

The index output for `0x6C3F56` gave two chains: `0x78F10A <- 0x78F73E <- 0x417C26 <- 0x6C3DE0 <- 0x6C3F56`, and `0x6B9D72 <- 0x1FAFEC <- 0x6C3FF4 <- 0x569DD0 <- 0x569AA8 <- task entries`. Decoding each link refutes them. **Both are refuted.**

- **Refuted:** `bl 0x417CBC -> 0x6C3DE0`. No BL is at `0x417CBC`; the bytes there are `ldrb.w`. The real BL is at `0x417CBA` (to `0xAA3216`). `0x6C3DE0` is not a function entry: Ghidra has no function at or containing it, and it lies inside the undefined method at `0x6C3D98`.
- **Refuted:** `bl 0x78F13A -> 0x78F73E` and `bl 0x78F800 -> 0x417C26`. No BL is at either address; the bytes are parts of `lsr.w` and `uxtah`. The `0x78F10A` "vtable slot" label came from 21 pointer words. Two of them (`0x239158`, `0x2E5838`) were checked and are Thumb instruction bytes, not data (`table_neighbourhood.py`).
- **Refuted:** `bl 0x569EBA -> 0x6C3FF4`. The real BL is at `0x569EB8` and targets `0xBD8170`. `0x6C3FF4` is interior to Ghidra's `FUN_006c3f56` (body `0x6C3F56..0x6C4791`, loop head `adds r6,#1`).
- **Not verified:** Ghidra has `FUN_0078edf2` and `FUN_0078f3b0` (containing `0x78F10A` and `0x78F73E`) as callees of `FUN_00269db0`, itself called by `FUN_00769128`. That is a Ghidra-level chain, unverified at the instruction level. `FUN_00269db0` does not run in the window [O-neg].

## 3. Task table, tasks 0xCE and 0xCF

- The CP task table is at `0xE90000` (62 records, found by `record_table_scan.py`). A record is `{entry, priority, stack_size = 0x2000, stack_base}`. The id column the scan prints is the priority (for example `0x99` = 153), not a handler id. The same rows appear in the cp-map shard (`docs/a6700-cp/cp-map/shards/RES.json`, keys `task:0xce`, `task:0xcf`, `task:0xd0`).
- Task `0xCE` (entry `0xBD74E6`, priority 153, stack `0x02CB1000`) and task `0xCF` (entry `0xBD754E`, priority 30, stack `0x02CB3000`) are in state `0x5A`, with wait objects `0x01A79BE0` and `0x01A79C08`, and `w4c = 1` [O, the epoch-35314 task listing].
- The same two rows are **identical** at epoch 6526 [O]. Both tasks were blocked from early boot through the whole listing range and were not woken before epoch 35314.
- The state byte `0x5A` is not decoded in the notes (the task helper documents `0x2A` as event-flag wait and `0x00` as dormant only). The `wptn` field of `0xCE` (`0x02CB2ED8`) lies inside its own stack, which suggests a receive into a stack buffer, a mailbox-style wait [I].
- The wait objects `0x01A79BE0` and `0x01A79C08` are CP RAM. The index scans the image only, so its lookup of these addresses returns a false far entry [O]. Their identity (mailbox id and sender) is **not established** [U].
- Ghidra has no function at `0x569AA8`, `0x569DD0` or `0xBD74E6`. The entry itself decodes as `push; bl 0x569A28; pop; b.w 0x569AA8` (linear decode [O]). The link from these task bodies to `FUN_006c3f56` is therefore **not established** [U]. Both tasks are blocked and their gates never hit, so they are not on the window's path either way [O-neg].

## 4. What the window does and does not show

- In `e9635-g2` (epochs 32900 to 60000), the method entry `0x6C3D98` has 0 hits, the call site `0x6C3DE6` 0, `0x6C3F56` 0, `0x1FAFEC` 0, `0x1FB2DC` 0, `0x269DB0` 0, and `0xBD74E6` and `0xBD754E` 0. The `g1` gates give the same zeros.
- The MTG tick chain (E9624: 813 ticks through the VdfDisplay executor, E9638) runs, but it does not touch these entries. The tick does not reach UpdYuvPin `vt+0x14`.
- Nothing shows a release of the DevPanel entry (the 0x0119 park, E9637). This record does not change the E9637 verdict. It names the upstream entry of the class-2 poster that E9637 needed.

## 5. Runs and receipts

| run | gates | window | verdict | positive controls | receipt |
| --- | --- | --- | --- | --- | --- |
| `e9635-g1` | `e9635_cp_gates.txt` (8 CP) and `e9616_ap_gates.txt` | rung `e9590` to 60000, about 6 min wall | reached (exit 0) | none | WSL run root (not tracked): harness receipt, gate JSON, raw log |
| `e9635-g2` | `e9635b_cp_gates.txt` (8 CP plus 3 controls) and the AP set | rung `e9590` to 60000, about 6 min wall | reached (exit 0) | `E9635_CTL_PROMO` 1627, `E9635_CTL_CTOR` 1628, `E9635_CTL_SYSV` 813, identical to E9634 (E9638) | WSL run root (not tracked) |

- Both runs are log only (no stop), with the preset `e9590`. The control hits confirm that the gate path is live in this run. So the zeros of `g2` are valid for these entries, and `g1` agrees with them.
- No failed receipt in this record. The index-derived chain of section 2 is refuted by decoding, not by a run.

## 6. Helpers

- `table_neighbourhood.py ADDR [ADDR ...] [--radius N]`: read-only dump of the 32-bit words around a Ghidra address, to tell a data pointer from Thumb instruction bytes.
- `record_table_scan.py START END [--stride 0x28] [--flags 0x2000]`: read-only scan for 40-byte `{fn, id, flags, token}` records (used to find the task table at `0xE90000`; the printed id is the task priority).
- `vcalls_0x14_updyuvpin.txt`: index output of the vcall search for slot offset `0x14`, class `DevCmdUpdateYuvPin` (483 sites).

## 7. Open questions

1. [U] The invoker of the UpdYuvPin and DevHdmi UpdYuvPin `vt+0x14` (entry `0x6C3D98`), and which object is passed. A gate on all 483 sites is not feasible. The next step is to gate the UpdYuvPin object constructors (`0x6C4E28`, `0x6C6BFC`) to get the object address, then gate the vtable-slot load for that object.
2. [U] The condition `(status & 0xF0) == 0x10` in `0x6C3D98`: the producer of the status word of `r6`, through `vt+0x30` on its argument.
3. [U] The identity of the wait objects `0x01A79BE0` (task `0xCE`) and `0x01A79C08` (task `0xCF`), the state `0x5A`, and the sender of their wake-up. A RAM-aware read of the CP mailbox table would answer this, which the index cannot.
4. [U] Whether the task entries `0xBD74E6` and `0xBD754E` lead to the class-2 route at all. The link `0x569AA8` to `0x6C3D98` is not verified (section 2).
5. [U] The HDMI or YUV event source that would call UpdYuvPin `vt+0x14` on a real camera (the E9612 state word; the E9629 display dumps).
