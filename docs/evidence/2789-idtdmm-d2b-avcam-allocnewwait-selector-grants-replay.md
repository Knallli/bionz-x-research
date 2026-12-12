# E2789 - AllocNewWait sites whose unit comes from a selector: 0x14c granted, 0x236 and 0x23e queued under rule 0 (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2788](2788-idtdmm-d2b-avcam-allocnewwait-receive-loop-grants-replay.md)
replayed AllocNewWait requests whose unit is a constant at the call site.
[E2767](2767-idtdmm-d2b-avcam-dmm-unit-consumer-dataflow-scan.md) found three
more sites whose unit is the return value of a small selector function. This
record checks those sites and their selectors, and replays the units with
E2788's declared `DMM_RECEIVE_LOOP` contract.

## Inputs

As in E2779–E2788: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs. The local `avcam_map.sqlite` index (not committed) gave the function
extents.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_allocnewwait_grants._replay` (E2788), called through `0x63d3681a(unit, 0, mode 1, -1, out)`, one fresh VM per unit.
- **Test:** `tests/test_idtdmm_d2b_avcam_allocnewwait_selector_grants.py` (new, 5 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_allocnewwait_selector_grants -v
```

5 tests, OK. Run three times, all OK.

## Sites and selectors (read in the code, checked by the test)

At each site, the block sets `r1` = 0, `r2` = 1 (mode 1), `r3` = -1 and
`[sp]` = a stack buffer, and passes the selector's result as the unit in `r0`.
No branch lands inside the block, and the last write to each argument register
is the listed setter. The register holding the selector's result is not written
between the selector call and the block.

| Site | Owner | Selector | Units it can return (condition) |
| --- | --- | --- | --- |
| `0x638af89e` | `0x638af810` | `0x638af2d8` | `0x23e` if `[ctx+0x200] == 0x1b`; `0x236` for other values except 9 (9 goes to a `tbb` on `[ctx+0x6fd8]`) |
| `0x638af28a` | `0x638af22c` | `0x638af138` | among others `0x14c` if `[ctx+0x200] == 6` and `[ctx+0x9c4] != 2`; `0x236` if it is 2; `0x23e` if `[ctx+0x200] == 0x1b` |
| `0x638af0fe` | `0x638af0c8` | `0x638af08c` | `0x236` (global state word not 0 or 1), `0x50505` or `0x5056e` |

The test checks the selector instructions that produce these returns.

## Replay results

| Unit | Result |
| --- | --- |
| `0x14c` | granted: one extent of `0x5FF800` B at `0x845FF800`. Chain `0x18a` → `0x39` → root `0x12` (`0x80000000`, attribute `0x01000002`). The size equals E0884's decoded budget (6,289,408 B) |
| `0x236` | queued: `dmm_ctrl_CmdEnqueue` and `hwtimer_mod_timer`, no reply. av-cam's wait returns -3 |
| `0x23e` | queued, as `0x236` |
| `0x50505`, `0x5056e`, `0x1df` (controls) | granted `0x1800000`, `0x3000000` and `0x3000000` B. These are the sizes E2779 and E2782 recorded through AllocNew |

`0x236` and `0x23e` have the E0884 rule mask `0x303e`, which excludes rule 0.
The VM's current allocation rule is 0 (E2787), so `dmm.ko` queues them, like
E2788's `0x195`.

## Contract

- **`0x14c` (`SPEC_READY`):** when `0x638af138` returns `0x14c`, `0x638af22c` requests it in mode 1 through AllocNewWait. The original `dmm.ko`, serviced by its own receive loop, grants one extent of `0x5FF800` B, which is the unit's allocation budget. As in E2779, the PA is first placement on the VM's post-build state.
- **`0x236` and `0x23e` (stay `DECOMPILED`):** under rule 0 they are queued, not granted. A grant needs a rule in mask `0x303e`.

## A correction to E2787

E2787 called `0x63940c50` (cmd `0xc`) a "share wrapper". `dmm.ko`'s dispatch
table (`.rodata+0x80`, indexed by opcode; see E2791) maps opcode `0xc` to
`dmm_ctrl_AllocUnitRendezvousHdlr`, and opcode 2 to `..._AllocUnitShareHdlr`.
So `0x63940c50`/`0x6394040c` send **AllocUnitRendezvous**, not Share. The
E2787 conclusion that it was not a quick replay is unchanged.

## Assumptions and limits

- **Replay, not live rows**, and E2788's declared contract. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Path conditions not shown to occur**, for example `[ctx+0x200] == 6` for `0x14c`.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x14c` goes from `DECOMPILED` to `SPEC_READY`. `dmm-unit-0x236` and
`dmm-unit-0x23e` stay `DECOMPILED`, with notes.

D2B goes from 61.97% to 62.04%. The overall maturity goes from 63.67% to 63.73%
(624 items: 82 LOCATED, 412 DECOMPILED, 130 SPEC_READY). That figure assumes E2783–E2788 (#1360, #1368, #1369, #1371, #1385,
#1388) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **Rule-gated units.** av-cam sends SetAllocRule (opcode `0x14`) from `0x63941064`. Tracing where and with which rule would show when `0x236`, `0x23e`, `0x166`, `0x167` and `0x195` can be granted.
