# E2784 - Nine av-cam DMM units requested through the C++ AllocNew wrapper, granted by the original dmm.ko (D2B)

2026-12-09. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E2779–E2782 replayed units whose av-cam code calls `AllocNew` (`0x63940284`)
directly. Many av-cam requests instead go through a C++ wrapper,
`0x63940be4` (E0871). E2778 used it to route unit `0xE0B00`. This record
takes nine units whose wrapper call sites set every argument in the code just
before the call. It checks those arguments, replays each request through the
wrapper into the original `dmm.ko`, and follows each grant to its root extent
using the run-time records decoded in
[E2783](2783-idtdmm-d2b-pa0-grants-root-0x45a-base.md).

Eight units get one extent each and become `SPEC_READY`. The ninth, `0x14b`,
asks for count 0 and gets a handle with no extent, so it has no budget to state.
It stays `DECOMPILED`.

## Inputs

As in E2779–E2783: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs. The local `avcam_map.sqlite` index (not committed) gave the owning
functions' extents.

## Tools

- **VM and extent-chain reader:** `tests/test_idtdmm_d2b_avcam_root_base_grants` (E2783), one freshly built VM per unit.
- **Entry scan:** `tests/test_idtdmm_d2b_avcam_path_grants._entries` (E2780).
- **Test:** `tests/test_idtdmm_d2b_avcam_wrapper_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_wrapper_grants -v
```

4 tests, OK. Run three times, all OK.

## The wrapper (read in the code, checked by the test)

`0x63940be4`: `push {r4, r5, r6, lr}; sub sp, #0x78; mov r5, r1; mov r4, r0; ldrh.w r1, [sp, #0x88]; mov r0, r5; str r1, [sp]; mov r1, r2; mov r2, r3; add r3, sp, #8; bl AllocNew`.

The wrapper therefore takes `(this r0, unit r1, count r2, flag r3, rule [sp])`. It passes unit, count and flag on as `AllocNew`'s `r0`, `r1` and `r2`, and it passes the caller's stacked rule as a halfword. On success it writes the handle (`+0`), the extent count (`+2`, capped at 4 with a log), the unit (`+4`) and the extents into `this`. It saves `r4`–`r6`.

## Sites (checked by the test)

Each block below starts at the listed address and ends at the `bl 0x63940be4`. For every block, the test checks four things:

- the instructions shown;
- that the `bl` is a direct caller of the wrapper;
- that no branch in the owning function lands inside the block, apart from the listed exceptions;
- that no other instruction in the block writes `r1`, `r2`, `r3` or `r6`. A control that drops a known setter from the list makes this check fail.

| Unit | Owner | Block → site | Arguments set in the block |
| --- | --- | --- | --- |
| `0x113` | `0x6376abf4` | `0x6376ac36` → `0x6376ac48` | `movs r3, #5; movw r1, #0x113; str r3, [sp]; movs r2, #1; subs r3, #5` → count 1, flag 0, rule 5 |
| `0x14b` | `0x638f5e50` | `0x638f5e8e` → `0x638f5e9e` | `movw r1, #0x14b; add r5, sp, #8; movs r2, #0; movs r3, #5; mov r0, r5; str r3, [sp]; mov r3, r2` → count 0, flag 0, rule 5 |
| `0x31d` | `0x6377395c` | `0x6377399e` → `0x637739b0` | as `0x113` with `movw r1, #0x31d` |
| `0x331` | `0x63b2ab66` | `0x63b2ab74` → `0x63b2ab86` | as `0x113` with `movw r1, #0x331` |
| `0x338` | `0x63772e6c` | `0x63772ea2` → `0x63772eb4` | `mov.w r1, #0x338`, `movs r2, #0x11`, rule 5, `subs r3, #5` → count `0x11`, flag 0 |
| `0x346` | `0x63b3bc9e` | `0x63b3bca6` → `0x63b3bcb8` | as `0x113` with `movw r1, #0x346` |
| `0x3a6` | `0x6376bc44` | `0x6376bc7a` → `0x6376bc8c` | `movw r1, #0x3a6`, count `0x11`, flag 0, rule 5 |
| `0x3ec` | `0x637744b0` | `0x637744e6` → `0x637744f8` | `mov.w r1, #0x3ec`, count `0x11`, flag 0, rule 5 |
| `0x3ee` | `0x63774638` | `0x6377463a` → `0x6377464c`; retry `0x63774650` → `0x63774660` | `movs r2, #0x11; movw r1, #0x3ee; movs r3, #0; movs r6, #5; str r6, [sp]`; the retry repeats r1/r2/r3 and `str r6, [sp]` |

- **`0x14b` join.** `0x638f5e92` is also reached by `b` from `0x638f5e8c`. That path arrives with `r1 = r2 + 0x27` or `r1 = r3` (an `ite` before it), so the unit is `0x14b` only on the path that starts at `0x638f5e8e`. The test allows exactly that one entry. The remaining arguments are set after the join and are the same on both paths.
- **`0x3ee` retry.** `mov r5, r0; cbz r0, 0x63774678` skips the second call when the first returns 0. The retry runs only after a failure, with the same arguments. `r6 = 5` survives the first call because the wrapper saves `r6`.
- **`this`.** The sites pass a PC-relative global, or `sp + 8` for `0x14b`. The replay uses zeroed scratch memory instead (a declared input, as in E2778). The wrapper writes `this` and reads back only the bytes it wrote.

## Replay results (wrapper on zeroed `this`, site arguments)

| Unit | Count | Grant (PA, size) | Run-time extent chain to the root (E2783 records) |
| --- | --- | --- | --- |
| `0x113` | 1 | `0xFE471E80`, `0x2300` | `0x151` → `0x26` → root `0xc` (`0xFE000000`) |
| `0x14b` | 0 | none (handle `0x0403`, 0 extents) | none |
| `0x31d` | 1 | `0x17CCB000`, `0x80000` | `0x453` → root `0x4ec` (`0x14000000`) |
| `0x331` | 1 | `0x1A000000`, `0x19CD000` | `0x46e` → `0x33` → root `0x2f` (`0x1A000000`) |
| `0x338` | `0x11` | `0xFE32D500`, `0xC800` | `0x476` → `0x25` → root `0xc` |
| `0x346` | 1 | `0x17AE3000`, `0x25800` | `0x488` → root `0x4ec` |
| `0x3a6` | `0x11` | `0x17CBC000`, `0xF000` | `0x4ee` → root `0x4ec` |
| `0x3ec` | `0x11` | `0x1991F800`, `0x18000` | `0x544` → root `0x4ec` |
| `0x3ee` | `0x11` | `0xFE4CE000`, `0x18000` | `0x54b` → `0x54d` → `0x569` → `0x27` → root `0xc` |

- Every call returns 0. `AllocNew` is entered exactly once, from the wrapper's site `0x63940bfa`, with the site's unit, count and flag. The handle is `0x0403`, `this` holds the unit, and `0x14b` is the only unit with no extent. None logs and none hits an ORIL slot stub. Only the declared harness imports are reached (`__memzero`, `memset`, `memcpy`, `hwtimer_read_clock_cpu`, and balanced `_raw_spin_lock`/`_raw_spin_unlock`).
- **Configured chains differ in places.** The shard notes give the configured chains from E0870. For `0x113` that is `0x151 → 0x39 → 0x3a6`, for `0x331` it is `0x46e → 0x33 → 0x1f1`, and for `0x338` it is `0x476 → 0x25 → 0x2a1 → 0x4ec`. The run-time records end at a different root, as E2783 found for `0x12e`'s extent `0x16c`. The test records the run-time chains. Why the configured resolver differs is not examined here.

## Contract (eight units, `SPEC_READY`)

For `0x113`, `0x31d`, `0x331`, `0x338`, `0x346`, `0x3a6`, `0x3ec` and `0x3ee`: the owning function sets the unit, the count, flag 0 and rule 5 as shown and calls the wrapper. The wrapper requests the unit from `AllocNew`, and the original `dmm.ko` grants one extent of the listed size, which is the unit's allocation budget. As in E2779, the PA is first placement on the VM's post-build state.

## Failures

- **`0x14b` not promoted.** Count 0 gets a handle with no extent, so the replay gives no budget. The extent `0x189` that the shard lists for this unit is not exercised. What a count-0 request is for is not traced.
- **`dmm_unit_lookup` not run.** `tools/research/dmm_unit_lookup.py` needs `artifacts/inventory/baseline.json`, which this worktree does not have. The configured sizes were therefore not cross-checked. The run-time chain records are the evidence used.

## Assumptions and limits

- **Replay, not live rows.** Same as E2779–E2783. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **`this` is scratch.** The site's own object is not modelled. This does not change the `AllocNew` request, but a wrapper that later reads fields of its own object would be outside this replay.
- **Path conditions not shown to occur.** Which camera state reaches each block is not traced.
- **Linear disassembly** of each owning function, as in E2780. The function extents come from the local index.
- ILCE-6400 2.00 only.

## Left out (an argument comes from the caller)

These need their caller's argument traced back one call:

- `0x323` at `0x63773a0a`: rule is `r7`.
- `0x2b2` at `0x63b3abc0` and `0x348` at `0x63b3aac0`: flag `r3` is `r4`.

## Shard effect (`D2B` only)

Eight items go from `DECOMPILED` to `SPEC_READY`: `dmm-unit-0x113`, `dmm-unit-0x31d`, `dmm-unit-0x331`, `dmm-unit-0x338`, `dmm-unit-0x346`, `dmm-unit-0x3a6`, `dmm-unit-0x3ec` and `dmm-unit-0x3ee`. `dmm-unit-0x14b` stays `DECOMPILED`, with a note.

D2B goes from 59.94% to 60.48%. The overall maturity goes from 61.75% to 62.26%
(624 items: 82 LOCATED, 435 DECOMPILED, 107 SPEC_READY). That figure assumes
E2783 (PR #1360) is merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **Caller-argument wrapper sites:** `0x323`, `0x2b2`, `0x348` (above).
- **Configured vs run-time chains.** Compare the E0870 resolver's chains with `dmm.ko`'s run-time records across all replayed units.
