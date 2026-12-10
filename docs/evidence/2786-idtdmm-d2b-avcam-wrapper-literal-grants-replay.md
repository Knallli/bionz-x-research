# E2786 - Seven av-cam wrapper requests whose unit is a PC-relative literal, granted by dmm.ko (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2784](2784-idtdmm-d2b-avcam-wrapper-grants-replay.md) and
[E2785](2785-idtdmm-d2b-avcam-wrapper-register-grants-replay.md) replayed
units requested through the C++ `AllocNew` wrapper `0x63940be4` whose unit is
an immediate (`movw`/`mov.w`). Many wrapper call sites load the unit from the
literal pool instead (`ldr r1, [pc, #imm]`).

A scan of the wrapper's direct call sites found ten whose `r1` is a constant
D2B unit still `DECOMPILED`. One of those is E2784's `0x14b`. Seven units have
every other argument fixed in the same block, and this record replays them.
All seven become `SPEC_READY`.

## Inputs

As in E2779–E2785: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs. The local `avcam_map.sqlite` index (not committed) gave the function
extents.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_wrapper_grants._replay` (E2784): the wrapper is called on zeroed scratch `this`, one fresh VM per unit, and the run-time extent chain is read as in E2783.
- **Checks:** the entry scan of E2780 and the writer check of E2785. The writer check requires the last write to each argument register before the call to be a listed setter.
- **Test:** `tests/test_idtdmm_d2b_avcam_wrapper_literal_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_wrapper_literal_grants -v
```

4 tests, OK. Run three times, all OK.

## Sites (read in the code, checked by the test)

For every block, the test checks:

- the listed instructions;
- that `ldr r1, [pc, #imm]` loads the unit's literal word;
- that the `bl` is a direct caller of the wrapper;
- that no branch in the owning function lands inside the block;
- that the last write to each argument register is a listed setter. A control that removes `mov r3, r7` from the `0x20600` setters is caught.

| Unit | Owner | Block → site | Count, flag, rule |
| --- | --- | --- | --- |
| `0x32217` | `0x63765450` | `0x63765452` → `0x63765462` | `movs r2, #1`; `movs r3, #5; str r3, [sp]; subs r3, #5` → 1, 0, 5 |
| `0x25416` | `0x63765450` | `0x637654b2` → `0x637654c0` | same pattern → 1, 0, 5 |
| `0x80024a67` | `0x63769ff8` | `0x63769ffa` → `0x6376a00a` | `movs r2, #0x11`; same pattern → `0x11`, 0, 5 |
| `0xe1800` | `0x638a9310` and `0x638a9440` | `0x638a931c` → `0x638a9328`; `0x638a944e` → `0x638a945a` | `movs r2, #1`; `movs r3, #5; str r3, [sp]; subs r3, #6` → 1, `0xffffffff`, 5 |
| `0x20500` | `0x63ac8e60` | `0x63ac8e92` → `0x63ac8ea4` | `bl 0x63d405b4; mov r3, r0; cbnz r0` (flag 0 on the fall-through); `movs r2, #5; str r2, [sp]; subs r2, #4` → 1, 0, 5 |
| `0x20600` | `0x63b3aa14` | `0x63b3aa1e` → `0x63b3aa32` | `ldr r7, [r5]; cbnz r7` (`r7` = 0); `movs r3, #5; movs r2, #1; str r3, [sp]; mov r3, r7` → 1, 0, 5 |
| `0x80020500` | `0x63b3ab10` | `0x63b3ab16` → `0x63b3ab2a` | `ldr r6, [r5]; cbnz r6` (`r6` = 0); same as `0x20600` with `r6` → 1, 0, 5 |

At the start of the `0x25416` block, `r3` still holds an earlier pointer. The block stores it once (`str r3, [r2]`), and then `movs r3, #5` replaces it.

## Replay results (wrapper on zeroed `this`, site arguments)

| Unit | Grant (PA, size) | Run-time extent chain to the root |
| --- | --- | --- |
| `0x32217` | `0x167BE000`, `0x54C` | `0x125` → root `0x4ec` (`0x14000000`) |
| `0x25416` | `0x167BB800`, `0x2800` | `0x13e` → root `0x4ec` |
| `0x80024a67` | `0xFE3D0000`, `0x9C4` | `0x6d` → `0x25` → root `0xc` (`0xFE000000`) |
| `0xe1800` | `0x10992300`, `0x100` | `0xe3` → `0x236` → root `0x1d` (`0x10000000`) |
| `0x20500` | `0x187D2E00`, `0x2F000` | `0x6a` → root `0x4ec` |
| `0x20600` | `0x16796000`, `0x25800` | `0x69` → root `0x4ec` |
| `0x80020500` | `0xFE413E80`, `0x5E000` | `0x6b` → `0x26` → root `0xc` |

- Every call returns 0. `AllocNew` is entered once, from the wrapper's site `0x63940bfa`, with the unit, count and flag. The handle is `0x0403` with one extent and the unit in `this`. None logs and none hits an ORIL slot stub. Only the declared harness imports are reached.
- `0xe1800` is requested with flag `0xffffffff`, like E2779's `0x3a8`, and is granted normally.

## Contract (seven units, `SPEC_READY`)

On the paths above, the owning function requests the unit through the wrapper with the listed count, flag and rule 5. The original `dmm.ko` grants one extent of the listed size, which is the unit's allocation budget. As in E2779, the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows.** Same as E2779–E2785. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **`this` is scratch**, as in E2784.
- **Path conditions not shown to occur.** For example, nothing shows that the globals tested by `0x20600` and `0x80020500` are 0 on a camera.
- **Linear disassembly** of each owning function; function extents come from the local index.
- ILCE-6400 2.00 only.

## Left out

- **`0x20221d`** (sites `0x6390ec76` and `0x6391195a`): count `r2` (`sb`/`r8`) and rule (`fp`/`sb`) come from registers set further back in two very large functions (`0x10dc` and `0x1f6c` bytes).

## Shard effect (`D2B` only)

`dmm-unit-0x32217`, `dmm-unit-0x25416`, `dmm-unit-0x80024a67`, `dmm-unit-0xe1800`, `dmm-unit-0x20500`, `dmm-unit-0x20600` and `dmm-unit-0x80020500` go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 60.68% to 61.16%. The overall maturity goes from 62.45% to 62.90%
(624 items: 82 LOCATED, 425 DECOMPILED, 117 SPEC_READY). That figure assumes
E2783–E2785 (#1360, #1368, #1369) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **`0x20221d`.** Trace its count and rule registers in the two large functions.
- **A value to check.** The `0x20600` grant on this VM, `0x16796000`, equals the value E0796 saw ILCE-7M3 4.04 av-cam write to IDT page offset `+0x17C4`. That is a different body and a VM-specific first placement, so this is only a lead. The match is not established as meaningful.
