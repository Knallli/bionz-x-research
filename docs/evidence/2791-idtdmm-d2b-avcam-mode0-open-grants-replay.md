# E2791 - Mode-0 AllocNewWait units get their memory at Open: 14 units, control 0x2b5 equals its live row (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2788](2788-idtdmm-d2b-avcam-allocnewwait-receive-loop-grants-replay.md) left
out the mode-0 sites of `0x638e7830(ctx, unit, mode, out)`: `dmm.ko` answers
mode 0 with a handle and no extent, so no budget was shown. This record finds
where the memory comes from. It comes from a later Open of the handle. The
record replays both steps for 14 units.

## Inputs

As in E2779–E2790. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The Open path (read in the code, checked by the test)

- **`dmm.ko` dispatch table.** In `.rel.rodata`, the handler pointers from `.rodata+0x80` are indexed by opcode: `+0x84` (1) `dmm_ctrl_AllocUnitNewHdlr`, `+0x94` (5) `dmm_ctrl_OpenUnitHdlr`, `+0xe4` (`0x19`) `dmm_ctrl_GetUnitMaxAllocHdlr`. The test checks these three. The rest of the table (read, not tested) is: 2 Share, 3 Reuse, 4 Free, 6 Close, `0xc` Rendezvous, `0x13` GetUnitInfo, `0x14` SetAllocRule.
- **av-cam Open `0x63940978`.** It stores opcode 5 at message `+0xc` and the handle at `+0xe`, and calls `dmm.ko` synchronously through `0x635dd770`, like AllocNew.
- **An opener.** `0x638b5e0e(obj, handle)` calls `Open(handle, 0, 0xffffffff, out, rule 5)` at `0x638b5e28`, then maps the returned PA (`[sp+0x18]` → `0x635dd850`). Among Open's 52 direct callers, `r1 = 0, r2 = -1` is the most common form (25 sites).
- **Side note.** `0x63d368e8` (unit `0x320`, E2783) sends opcode `0x19`, GetUnitMaxAlloc. Replayed with E2788's contract (its receive site instead of AllocNewWait's), it returns a count: 10 for `0x320`, 1 for the units tried. So it is a query, not an allocation.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_mode0_open_grants._alloc_then_open`. On one fresh VM per unit, it calls `0x63d3681a(unit, 0, mode 0, -1, out)` with E2788's `DMM_RECEIVE_LOOP`, then `Open(handle, 0, 0xffffffff, out2, 5)`.
- **Test:** `tests/test_idtdmm_d2b_avcam_mode0_open_grants.py` (new, 5 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_mode0_open_grants -v
```

5 tests, OK. Run three times, all OK.

## Control

`0x2b5` is requested in mode 0 at `0x638b5b3a` (`0x638b5ab8`), and its handle is
saved for later use. Allocated in mode 0 and then opened, it receives PA
`0x1173C580` and `0xF000` B. That **equals its live QEMU `/proc/udm/dmm_units`
row** (E0878: pa `0x1173c580`, sz `0xf000`).

## Sites and results

Every site block sets the unit in `r1` (`movw`/`mov.w`, or a literal-pool word)
and `movs r2, #0` immediately before `bl 0x638e7830`. No branch lands inside
the block, and the last write to `r1` and to `r2` is that setter.

| Unit | Sites | Open grant (PA, size) |
| --- | --- | --- |
| `0x50b0b` | `0x635cd792`, `0x638c4b72`, `0x638d35ba`, `0x638d6cec`, `0x638d8f1a` | `0x19136800`, `0x3F4800` |
| `0x29a` | `0x638c202e` | `0x3EAFB000`, `0x280` |
| `0x2aa` | `0x638c2d1a` | `0x3EAFB280`, `0xF00` |
| `0x2ab` | `0x638c6130`, `0x638c62d6` | `0x11E79C00`, `0xA0800` |
| `0x170d0b` | `0x638c8998`, `0x638c9384`, `0x638c9c6e` | `0x16E0E000`, `0x151000` |
| `0x50b0c` | `0x638c8dc8`, `0x638d6be6` | `0x11DFA000`, `0x9800` |
| `0x170d0c` | `0x638c90b6`, `0x638c99e4`, `0x638c9b24` | `0x1774C000`, `0x8000` |
| `0x23d` | `0x638cf2a6` | `0x1174B580`, `0x2000` |
| `0x131` | `0x638d2d46` | `0x1A000000`, `0x4E4000` |
| `0x2a9` | `0x638d31f6` | `0x1BD95000`, `0x455380` |
| `0x2a8` | `0x638d32c0` | `0x11FC9A00`, `0x80000` |
| `0x1e0` | `0x638d3606` | `0x1B195000`, `0x100000` |
| `0x50b2e` | `0x638d7056` | `0x14E90000`, `0x96000` |
| `0x22b` | `0x638d8fe4` | `0x17784000`, `0x7D00` |

In every run:

- **The allocation** returns 0, handle `0x0403` and no extent. `dmm_ctrl_AllocUnitNewHdlr` runs once, and only declared imports are reached.
- **The Open** returns 0 with reply status `0x8005`, kind `0x55`, handle `0x0403` and one extent. There are no ORIL slot stub hits.

The E2783 extent-record scan does not find these opened extents as run-time
extent records, so no chain is recorded here.

## Contract (14 units, `SPEC_READY`)

The owner requests the unit in mode 0 through `0x638e7830`. When that handle is
opened with `Open(handle, 0, 0xffffffff, out, 5)`, the original `dmm.ko` places
one extent of the listed size, which is the unit's allocation budget. As in
E2779, the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows**, and E2788's declared contract. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. The `0x2b5` control equals a live row.
- **The Open call for each unit's handle is not traced.** The Open arguments are those of `0x638b5e0e` and the most common caller form. Whether every owner opens with these arguments is not shown.
- **No chain.** See above.
- **A lead only.** `0x50b2e` opens at `0x14E90000`, the address D1B's `vph-ch51-buffers` item records for VPH channel 51 (E0796, E0870). That match is not examined here.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Left out

- **`0x167`** (mode 0 at `0x638d7712`, through `0x63d3681a`) is queued under rule 0 (E2788). It gets no handle, so there is nothing to open.
- **`0x209`** (E2772 table-index sink `0x639ae0c4`, mode 0, calls `0x63940dc8` directly) and **`0x12d`/`0x132`** (mode 0 at `0x638af55c`, unit from selector `0x638af368`) need their own site checks.

## Shard effect (`D2B` only)

`dmm-unit-0x50b0b`, `0x29a`, `0x2aa`, `0x2ab`, `0x170d0b`, `0x50b0c`,
`0x170d0c`, `0x23d`, `0x131`, `0x2a9`, `0x2a8`, `0x1e0`, `0x50b2e` and `0x22b`
go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 62.44% to 63.39%. The overall maturity goes from 64.12% to 65.02%
(624 items: 82 LOCATED, 392 DECOMPILED, 150 SPEC_READY). That figure assumes E2783–E2790 (#1360, #1368, #1369, #1371, #1385,
#1388 and the E2789 and E2790 PRs) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **Who opens each handle**, and with which arguments.
- **The opened extents' run-time records**, for chains.
- **`0x209`, `0x12d` and `0x132`**, as above.
