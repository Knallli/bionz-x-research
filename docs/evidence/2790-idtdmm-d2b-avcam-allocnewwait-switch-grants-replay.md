# E2790 - The av-cam AllocNewWait switch in 0x638c1a4c: six units granted at their E0884 budgets (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2767](2767-idtdmm-d2b-avcam-dmm-unit-consumer-dataflow-scan.md) found a `tbb`
switch in `0x638c1a4c` that picks the unit for one `0x638e7830` call. This
record checks the switch and replays its six D2B units with
[E2788](2788-idtdmm-d2b-avcam-allocnewwait-receive-loop-grants-replay.md)'s
declared `DMM_RECEIVE_LOOP` contract.

## Inputs

As in E2779–E2789. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## Tools

- **Replay:** E2788's `_replay` through `0x638e7830` on a zeroed scratch context, mode 1, one fresh VM per unit.
- **Test:** `tests/test_idtdmm_d2b_avcam_allocnewwait_switch_grants.py` (new, 4 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_allocnewwait_switch_grants -v
```

4 tests, OK. Run three times, all OK.

## The switch (read in the code, checked by the test)

`0x638c1a4c` loads `v = [r4+0x6368]`, computes `r2 = v - 1`, leaves for `r2 > 5`
and runs `tbb [pc, r2]`. The test reads the 6-byte table at `0x638c1a7e`:

| `v` | Case | Unit in `r1` |
| --- | --- | --- |
| 1 | `0x638c1b04` | `0x270` |
| 2 | `0x638c1b0a` | `0x2e1` |
| 3 | `0x638c1a84` | `0x326` |
| 4 | `0x638c1a8a` | `0x33d` if `[r3+0x64] == 0`, `0x33e` if it is 1 |
| 5 | `0x638c1ad2` | `0x345` if `[r3+0x64] == 0`, `0x3cb` if it is 1 (not D2B items) |
| 6 | `0x638c1af0` | `0x3a7` |

Each case sets `r1` and branches to the join block `0x638c1b14`, which sets
`r0` = context, `r2` = 1 and `r3` = output, then calls `0x638e7830` at
`0x638c1b1a`. The test checks:

- that no branch lands inside the join block;
- that the join block does not write `r1`;
- that within each case block, `r1` is written only by the unit setter;
- a negative control: dropping the `0x33e` setter is caught.

## Replay results

| Unit | Grant (PA, size) | E0884 budget | Run-time chain |
| --- | --- | --- | --- |
| `0x270` | `0x0A000000`, `0x357000` | 3,502,080 B (equal) | `0x32a` → `0x30` → `0x2e` → root `0xf` |
| `0x2e1` | `0x0A000000`, `0x4623000` | 73,543,680 B (equal) | `0x400` → `0x3` → `0x2e` → root `0xf` |
| `0x326` | `0x0A000000`, `0x6E400` | 451,584 B (equal) | `0x463` → `0x30` → `0x2e` → root `0xf` |
| `0x33d` | `0x0A000000`, `0x295800` | 2,709,504 B (equal) | `0x47b` → `0x2` → `0x30` → `0x2e` → root `0xf` |
| `0x33e` | `0x0A000000`, `0x295800` | 2,709,504 B (equal) | `0x47c` → `0x2` → `0x30` → `0x2e` → root `0xf` |
| `0x3a7` | `0x0A000000`, `0x6AE00` | 437,760 B (equal) | `0x4ef` → `0x30` → `0x2e` → root `0xf` |

Every call returns 0 with reply status `0x8001`, handle `0x0403` and one
extent. `dmm.ko` queues nothing, there are no log calls, and only E2788's
declared imports are reached. All six share the base `0x0A000000`. Each is a
first placement on a fresh VM, so they are alternatives, as the switch makes
them, not simultaneous allocations.

## Contract (six units, `SPEC_READY`)

When `[r4+0x6368]` selects a case (and, for `v` = 4, `[r3+0x64]` selects
`0x33d` or `0x33e`), `0x638c1a4c` requests the unit in mode 1 through
`0x638e7830`. The original `dmm.ko`, serviced by its own receive loop, grants one
extent of the listed size, which is the unit's allocation budget and equals
E0884's decoded budget.

## Assumptions and limits

- **Replay, not live rows**, and E2788's declared contract. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **The context is scratch** (E2788). Which `v` a camera uses in which mode is not shown.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x270`, `0x2e1`, `0x326`, `0x33d`, `0x33e` and `0x3a7` go from
`DECOMPILED` to `SPEC_READY`.

D2B goes from 62.04% to 62.44%. The overall maturity goes from 63.73% to 64.12%
(624 items: 82 LOCATED, 406 DECOMPILED, 136 SPEC_READY). That figure assumes E2783–E2789 (#1360, #1368, #1369, #1371, #1385,
#1388 and the E2789 PR) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **The case values.** Which camera modes set `[r4+0x6368]` to 1–6.
