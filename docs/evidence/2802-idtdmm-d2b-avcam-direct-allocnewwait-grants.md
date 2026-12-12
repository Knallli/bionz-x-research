# E2802 - Two direct AllocNewWait call sites: 0x278 and 0x174f60 (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2788](2788-idtdmm-d2b-avcam-allocnewwait-receive-loop-grants-replay.md)
replayed AllocNewWait requests made through `0x638e7830` and `0x63d3681a`. Two
more av-cam functions call AllocNewWait `0x63940dc8` directly. E0876 and E0872
cite them.

## Inputs

As in E2779–E2801. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## Sites (read in the code, checked by the test)

| Unit | Owner | Block → call | Arguments |
| --- | --- | --- | --- |
| `0x278` | `0x6395a990` | `0x6395a99e` → `0x6395a9b2` | `mov.w r0, #0x278; movs r1, #0; movs r2, #1; mov.w r3, #-1`; `[sp]` = `sp+8`, `[sp, #4]` = 5 |
| `0x174f60` | `0x63afc08c` | `0x63afc090` → `0x63afc0a2` | `ldr r0, [pc, #0x64]` (literal `0x174f60`); `movs r1, #0; movs r2, #1`; `movs r3, #5; subs r3, #6` (-1); `[sp, #4]` = 5 |

Both are `(unit, 0, mode 1, -1, out, rule 5)`. These are the arguments
`0x63d3681a` passes to `0x63940dc8`. The test re-checks `0x63d3681a`'s
forwarding instructions from E2788. No branch lands inside either block, and
the last writes to `r0`–`r3` are the listed setters. `0x6395a990` reaches its
block only when `0x6393f1dc(9)` returns non-zero; that path condition is not
examined.

## Tools

- **Replay:** E2788's `_replay` through `0x63d3681a` with the site's arguments, using the declared `DMM_RECEIVE_LOOP` contract, a fresh VM per unit, and the run-time chain as in E2783.
- **Test:** `tests/test_idtdmm_d2b_avcam_direct_allocnewwait_grants.py` (new, 3 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_direct_allocnewwait_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

| Unit | Grant (PA, size) | Run-time chain |
| --- | --- | --- |
| `0x278` | `0x09940000`, `0x25800` | `0x336` → root `0x1b` (`0x09916000`) |
| `0x174f60` | `0x16115C80`, `0x400` | `0x130` → root `0x4ec` (`0x14000000`) |

In both runs, `dmm.ko`'s receive loop runs once and stops back at
`dmm_uipc_RcvMsg`. The reply has status `0x8001`, handle `0x0403` and one
extent. There are no ORIL slot stub hits.

## Contract (two units, `SPEC_READY`)

When the owner reaches its site, it requests the unit in mode 1 through
AllocNewWait. The original `dmm.ko`, serviced by its own receive loop, grants
one extent of the listed size, which is the unit's allocation budget. As in
E2779, the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows**, plus E2788's declared contract. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Path conditions not shown to occur.**
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x278` and `dmm-unit-0x174f60` go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 72.31% to 72.44%. The overall maturity goes from 73.48% to 73.61%
(624 items: 82 LOCATED, 258 DECOMPILED, 284 SPEC_READY). That figure assumes
E2783–E2801 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

AllocUnitRendezvous (`0x63940c50` → `0x6394040c`, units `0x293`, `0x32b`,
`0x6190e` and `0x20221c`), whose key argument is computed at run time.
