# E2807 - Five av-cam sites whose unit, mode or count reaches the request through a register (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2788](2788-idtdmm-d2b-avcam-allocnewwait-receive-loop-grants-replay.md) set
aside AllocNewWait sites "whose unit or mode is a register". A scan of the call
sites of the request wrappers used in E2788–E2801 found four `DECOMPILED` units
where that register is fixed by the code just before the call. A fifth, `0x32b`,
is the Rendezvous site that E2803 left out because its count comes from a stack
variable.

## Inputs

As in E2779–E2806. The local `avcam_map.sqlite` index (not committed) gave the
call sites and function extents.

## The sites (read in the code, checked by the test)

| Unit | Site (owner) | Callee | How the register is fixed |
| --- | --- | --- | --- |
| `0x130` | `0x638d2d5a` (`0x638d2d0c`) | AllocNewWait `0x638e7830(ctx, unit, mode, out)` | `mov r2, r0` copies an earlier AllocNewWait's result into the mode; `cmp r0, #0; bne.w` lets only 0 through. Mode 0. |
| `0x2ad` | `0x638c614a` (`0x638c60fc`) | AllocNewWait `0x638e7830` | `mov r2, r0; cbz r0` after the request for `0x2ab`. Mode 0. |
| `0xe1600` | `0x6364fe5e` (`0x6364fe34`) | E2801's builder `0x63c16054` | Literal unit; `r2 = 1` (mode 1), `r3 = 0`. The stack argument is the result of `0x63c15e50`. |
| `0x6193f` | `0x63719876` (`0x63719836`) | E2795's wrapper `0x637038a0(unit, r1, out, r3)` (mode `r3 \| 1`) | `moveq r0, r3` with `r3 = 0x6193f` (the other branch gives `0x50b3f`). `r1` and `r3` come from a result that `cmp r0, #0; bne.w` lets through only when it is 0. |
| `0x32b` | `0x638fd7e4` (`0x638fd140`) | E2803's AllocUnitRendezvous `0x63940c50(this, unit, key, count, [sp] flag, [sp+4] rule)` | Flag 0 and rule 5; the count is `[sp, #0x2c]`, which the owner writes only at `0x638fd7ba` (`movls r3, #0x11` / `movhi r3, #1` on a global) and `0x638fd7c0` (`movs r1, #1`). The key is a run-time value. |

For each site, the test checks that no other branch in the owner function lands
between the instruction that fixes the register and the call. Indirect jumps
(`tbb`/`tbh`) are not followed; none of the owners use them in these windows.

## Tools

- **Replays.** None of the library code below is new; this record reuses earlier helpers:
  - `0x130` and `0x2ad`: E2791's `_alloc_then_open`, which runs AllocNewWait in mode 0 under E2788's declared `DMM_RECEIVE_LOOP` contract and then Open (`0x63940978(handle, 0, -1, out, 5)`) in the same VM.
  - `0xe1600`: E2796's `_replay` of `0x63c16054`, with the stack argument set to 0 and to `0x12345678`.
  - `0x6193f`: E2795's `_replay` of `0x637038a0`, with `r1 = 0`.
  - `0x32b`: E2803's replay of `0x6394040c`, with the count as a parameter. It runs with counts 1 and `0x11`, each with three key/flag/rule variants.
- **Test:** `tests/test_idtdmm_d2b_avcam_register_site_grants.py` (new, 6 tests, about 5 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_register_site_grants -v
```

6 tests, OK. Run three times, all OK.

## Results

There are no ORIL slot stub hits in any run.

| Unit | Result | Grant (PA, size) |
| --- | --- | --- |
| `0x130` | Alloc: handle, no extent. Open: status `0x8005`, one extent. | `0x1A4E4000`, `0x9C8000` |
| `0x2ad` | Alloc: handle, no extent. Open: status `0x8005`, one extent. | `0x11FBAC00`, `0x7680` |
| `0xe1600` | Status `0x8001`, one extent; the same with either stack argument. | `0x1098C700`, `0x180` |
| `0x6193f` | One extent. | `0x3C000000`, `0x1FA400` |
| `0x32b` | Handle `0x0403`, one extent; the same for both counts and every variant. | `0xFE060000`, `0x10A400` |

## Contract (5 units, `SPEC_READY`)

At these sites the original `dmm.ko` gives each unit one extent of the listed
size: at Open for the mode-0 units, and at the request for the other three. That
size is the unit's allocation budget. As in E2779, the PA is first placement on
the VM's post-build state.

## Assumptions and limits

- **Declared contract.** The two mode-0 replays use E2788's declared `DMM_RECEIVE_LOOP` contract, as E2791 did.
- **Branch check.** It covers direct branches in the owner function only.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 5 units go from `DECOMPILED` to `SPEC_READY`. D2B goes from 76.22% to
76.56%. The overall maturity goes from 77.20% to 77.52% (624 items: 82
LOCATED, 197 DECOMPILED, 345 SPEC_READY). That figure assumes E2783–E2806 are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The remaining `DECOMPILED` units are mostly ones with no static owner (119), or
ones reached through descriptor tables and C++ virtual calls.
