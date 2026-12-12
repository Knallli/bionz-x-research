# E2792 - Mode-0 AllocNewWait units chosen by selectors or a table, opened: 8 units (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2791](2791-idtdmm-d2b-avcam-mode0-open-grants-replay.md) showed that a mode-0
AllocNewWait request gets a handle, and that Open (opcode 5) of that handle
places the memory. E2791 covered sites where the unit is a constant at the
call. This record covers three more mode-0 request sites, where the unit comes
from a selector function or a table.

## Inputs

As in E2779–E2791. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## Sites (read in the code, checked by the test)

**`0x638af55c` in `0x638af49c`.** `r0` is the return value of selector
`0x638af368`. On the path through the selector's `0x638af3b6` block, that is
`0x12d` if `[ctx+0x6fc4] == 3` and `0x132` otherwise.

- `r8` keeps a copy of it.
- Two paths reach the call. When `r5 == 0`, `0x638af52a` branches to `0x638af558` with `r1 = r2 = r5 = 0`, and `r0` still holds the selector result. Otherwise the block at `0x638af54e` sets `r1 = 0`, `r0 = r8` and `r2 = r1`.
- `r3 = -1` in both cases, so the request is mode 0.
- When `[ctx+0x6c44] == 1`, a third path loads `r0` from memory and calls the share entry `0x63d36734` instead. It is not this request.

The test checks:
- that `r0` is not written on the two paths that lead to the call;
- that `r8` is not written either;
- that the only branch into the call block is the one from `0x638af52a`;
- that the block's last writes to `r0`–`r3` are its setters.

**`0x638af7b0` in `0x638af6d2`.** The argument `r1` selects the unit into `r5`:

| `r1` | Unit in `r5` |
| --- | --- |
| `0xd` | from selector `0x638af674`: `0x144` if `[ctx+0x200] == 7`, `0x224` if `[ctx+0x38] == 2`, else `0x50d16` |
| `0xe` | from selector `0x638af698`: `0x133` if `[ctx+0x200] == 7`, `0x170d0b` if it is `0x15`, `0x223` if `[ctx+0x38] == 2`, else `0x50d17` |
| `0x17`, `0x22`, `0x31` | `0x2b7`, `0x196`, `0x155`, each after a call to `0x63d26b32` with `r0 = 5` |

The call block at `0x638af7a2` sets `r1 = 0`, `r0 = r5`, `r2 = r1` and
`r3 = -1`, so the request is mode 0. The test checks:
- that `r5` is not written from each selector case to the call;
- that no branch lands inside the block;
- that the block's last writes to `r0`–`r3` are its setters.

**Table-index sink `0x639ae0c4`** ([E2772](2772-idtdmm-d2b-static-consumer-ceiling-and-table-index-sinks.md)).

- It loads `r0 = [0x63e220dc + 4 * r1]` and calls `0x63940dc8(unit, 0, 0, -1, out, 5)` directly. These are the arguments `0x63d3681a` passes in mode 0.
- The table starts `0x207, 0x209`.
- Both callers (`0x639a78b8` and `0x639a7a0a`) set `movs r1, #1`, so the unit is `0x209`.

## Tools

- **Replay:** E2791's `_alloc_then_open`: AllocNewWait in mode 0 with E2788's declared `DMM_RECEIVE_LOOP`, then `Open(handle, 0, 0xffffffff, out, 5)` on the same VM, one fresh VM per unit.
- **Test:** `tests/test_idtdmm_d2b_avcam_mode0_selector_open_grants.py` (new, 4 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_mode0_selector_open_grants -v
```

4 tests, OK. Run three times, all OK.

## Results

| Unit | Site | Open grant (PA, size) |
| --- | --- | --- |
| `0x12d` | `0x638af55c` | `0x1A000000`, `0x4A9C00` |
| `0x132` | `0x638af55c` | `0x24000000`, `0x2BF4000` |
| `0x144` | `0x638af7b0` (`0xd`) | `0x1A000000`, `0x1194D00` |
| `0x224` | `0x638af7b0` (`0xd`) | `0x1A000000`, `0x1800000` |
| `0x50d16` | `0x638af7b0` (`0xd`) | `0x1A000000`, `0xC00000` |
| `0x133` | `0x638af7b0` (`0xe`) | `0x1A000000`, `0x1195000` |
| `0x223` | `0x638af7b0` (`0xe`) | `0x1A000000`, `0x1800000` |
| `0x209` | sink `0x639ae0c4` | `0x3E79A400`, `0xA0000` |

- **Mode-0 allocation:** every one returns handle `0x0403` with no extent.
- **Open:** every one returns status `0x8005`, kind `0x55` and one extent, with no ORIL stub hits and only declared imports.
- **The same base:** several of them share the base `0x1A000000`. Each is a first placement on a fresh VM, and the selectors make them alternatives.
- **Queued:** `0x2b7`, `0x196` and `0x155` are queued by `dmm.ko` (`dmm_ctrl_CmdEnqueue`) on the VM's rule 0 and get no handle.

## Contract (eight units, `SPEC_READY`)

When the listed owner selects the unit, it requests it in mode 0 through
AllocNewWait. When that handle is opened as E2791 describes, the original
`dmm.ko` places one extent of the listed size, which is the unit's allocation
budget.

## Assumptions and limits

- **Replay, not live rows**, plus E2788's contract and E2791's declared Open arguments. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **The Open call for each handle is not traced** (as in E2791). No chains are recorded.
- **Path conditions not shown to occur.** For example, nothing shows which `[ctx+0x200]` and `[ctx+0x38]` values a camera uses.
- **The table is assumed to keep its initial words**, as E2772 states.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Left out

- **`0x207`** (table index 0). Its only caller takes the index from memory (E2772).
- **`0x2b7`, `0x196` and `0x155`**, queued under rule 0. Each is preceded by `0x63d26b32(5, …)`; what that call does is the next boundary.

## Shard effect (`D2B` only)

`dmm-unit-0x12d`, `0x132`, `0x144`, `0x224`, `0x50d16`, `0x133`, `0x223` and
`0x209` go from `DECOMPILED` to `SPEC_READY`. `0x2b7`, `0x196` and `0x155` get
notes.

D2B goes from 63.39% to 63.93%. The overall maturity goes from 65.02% to 65.53%
(624 items: 82 LOCATED, 384 DECOMPILED, 158 SPEC_READY). That figure assumes
E2783–E2791 (#1360, #1368, #1369, #1371, #1385, #1388, #1389, #1390, #1391) are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **`0x63d26b32(5, …)`** before the rule-gated cases, and av-cam's SetAllocRule sender `0x63941064` (opcode `0x14`).
