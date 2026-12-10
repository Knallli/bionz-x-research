# E2781 - Ten av-cam DMM units selected by a unit table or a mode byte, granted by the original dmm.ko (D2B)

2026-12-09. Offline static checks, a whole-image writer scan and Unicorn
replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2780](2780-idtdmm-d2b-avcam-path-grants-replay.md) replayed `0x20f` and
`0x5056e` from two av-cam functions that pick their unit before a constant
`AllocNew` tail. Those functions select further units: an 11-word unit table
and a mode switch. This record checks the selections, shows that no code writes
the table through an address it forms from constants, and replays ten more
units through av-cam's `AllocNew` into the original `dmm.ko`. The ten units
become `SPEC_READY`. One of them, `0x276`, matches a physical allocation on a
live ILCE-6400 exactly.

## Inputs

As in E2779/E2780: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`), the rest of the 7-binary VM's
inputs, and the local `artifacts/analysis/avcam-map/avcam_map.sqlite` index
(not committed) for function extents.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_site_grants._grant` (E2779), one freshly built 7-binary VM per unit.
- **Writer scan:** `tools/research/avcam_table_writers.py` (new). It runs the Thumb-2 dataflow of `tools/research/dmm_unit_consumers.py` over every code function and reports two things:
  - registers that hold a constant address within a slack of a VA range;
  - any store through such a register that could land in the range: a plain store whose base plus offset is in the range, or any indexed store or `stm`.

  It adds one fold the shared analyzer lacks: `add rX, pc` with constant `rX` becomes `rX + address + 4`. Without it the first whole-image run found no reference at all, not even the table's known reader (see Failures).
- **Test:** `tests/test_idtdmm_d2b_avcam_table_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_table_grants -v
.\venv\Scripts\python.exe -m tools.research.avcam_table_writers --avcam <av-cam.bin> --db artifacts/analysis/avcam-map/avcam_map.sqlite --lo 0x63e419fc --hi 0x63e41a28 --slack 0x400 --out artifacts/analysis/e2781/table_writers_run1.json
```

- Test: 7 tests, OK. Run twice, both OK.
- Writer scan: 58,144 functions, 0 analysis errors, 3 referencing functions (`0x63bb4610`, `0x63bb52ec`, `0x63bb5a78`), 0 possible writers. Two runs gave byte-identical receipts (SHA-256 `66600f837287b86c99e8632febe13193fc142d3f994206da1f1c67490ade1eba`); the receipt stays under `artifacts/` and is not committed.

## Selections (read in the code, checked by the test)

- **Unit table (function `0x63bb5a78`).**
  - The code: `ldrb r2, [r4, #0x1b]; cmp r2, #0xa; bhi` to the default `0x20f`, otherwise `ldr r3, =…; add r3, pc; ldr.w r0, [r3, r2, lsl #2]`.
  - The table: it sits at `0x63e419fc`, in a writable `data` region of the image, and holds the 11 words `0x20f, 0x210, 0x211, 0x212, 0x213, 0x214, 0x215, 0x216, 0x5056e, 0x50504, 0x50505`. The words are the same in the VM after its build, which runs av-cam's 632 initialisers.
  - The tail: both paths join a constant tail of count 1, flag 0, rule 5 (E2780).
- **Mode switch (function `0x6383e8f2`).** The mode byte is `ldrb.w r3, [r7, #0x83]`; every value joins the same constant tail (count 1, flag 0, rule 5).

  | Mode byte | Code | Unit |
  | --- | --- | --- |
  | 0 | `cbz r3` → `movw r0, #0x2af` | `0x2af` |
  | 1 | `cmp r3, #1; beq` → `movw r0, #0x276` | `0x276` |
  | 2 | E2780 | `0x5056e` |
  | 3 | E2779 | `0x2fa` |
  | other | — | `0x94c69` |

## Writer scan

The question is whether any code could change the table, which would make the unit at an index not fixed.

- **Range checked:** the scan covers `[0x63e419fc, 0x63e41a28)` with a slack of `0x400`. The slack catches a containing structure addressed from a nearby base.
- **References found:** three functions hold an address in or near the range. Only one is in the range itself: `0x63bb5a78`, the table's reader. One more passes `0x63e41a28`, the first byte after the table, to an indirect call at `0x63bb4b30`.
- **Stores found:** none of them stores into the range. There is no plain store with base plus offset in the table, and no indexed store or `stm` from a nearby base.

## Replay results (count 1, flag 0, rule 5)

| Unit | Selected by | Grant (PA, size) |
| --- | --- | --- |
| `0x210` | table index 1 | `0x1A000000`, `0x1000000` (16 MiB) |
| `0x211` | table index 2 | `0x1A000000`, `0x800000` (8 MiB) |
| `0x212` | table index 3 | `0x1A000000`, `0x400000` (4 MiB) |
| `0x213` | table index 4 | `0x1A000000`, `0x200000` (2 MiB) |
| `0x214` | table index 5 | `0x1A000000`, `0x100000` (1 MiB) |
| `0x215` | table index 6 | `0x1A000000`, `0x80000` (512 KiB) |
| `0x216` | table index 7 | `0x1A000000`, `0x40000` (256 KiB) |
| `0x50504` | table index 9 | `0x96000000`, `0xC00000` (12 MiB) |
| `0x2af` | mode 0 | `0x1A000000`, `0x1800000` (24 MiB) |
| `0x276` | mode 1 | `0x14300000`, `0x200000` (2 MiB) |

- **Grant details.** Every request returns 0 with handle `0x0403` and one extent. None logs and none hits a slot stub. Only the declared harness imports are reached.
- **A halving series.** With `0x20f` (32 MiB, E2780), table indexes 0–7 halve from 32 MiB to 256 KiB, so the index byte selects a buffer size.
- **Physical cross-check for `0x276`.** On a live ILCE-6400, [E0148](0148-dmm-rule5-unit-allocation-verified.md) allocated `0x276` with rule 5 and got PA `0x14300000`, size `0x00200000` (handle `0x08d0`, recorded there as the JPEG sequence buffer). The replay gives the same PA and size. The handle differs because handles depend on earlier allocations.

## Contract (each of the ten units, `SPEC_READY`)

The owner function selects the unit as shown and requests it with count 1, flag 0 and rule 5. The original `dmm.ko` grants one extent of the listed size, which is the unit's allocation budget. The table that selects `0x210`–`0x216` and `0x50504` is not written by any code that forms its address from constants. As in E2779, the PA is first placement on the VM's post-build state. For `0x276` it also equals the live allocation.

## Failures

- **First whole-image scan saw nothing.** The shared analyzer turns `add rX, pc` into an unknown value, so the first run (with a hand-written probe) reported zero references across 58,144 functions. That cannot be right, because `0x63bb5a78` reads the table. The fold for `add rX, pc` was added in the new tool (not in the shared module). A control run on `0x63bb5a78` now sees its read at `0x63bb5ad6`, and the test keeps that control.
- **A test that compared two constants.** The first version of the `0x276` cross-check compared the expected grant with the physical row, both constants. It now compares the replay result.

## Assumptions and limits

- **Replay, not a live QEMU row.** This is the same judgement as E2779/E2780. `0x276` is the exception, with a physical row.
- **The writer scan's reach.** It sees addresses formed from constants inside a function. A pointer to the table that arrives through memory or an argument is not seen, and neither are writes by other processors or DMA.
- **Not covered: which index or mode occurs.** Which index or mode value a given camera state produces is not traced.
- **Left out of this slice:** `0x94c69` (mode "other"), to keep the slice at ten. `0x50505` and `0x5056e` were already covered.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

Ten items go from `DECOMPILED` to `SPEC_READY`: `dmm-unit-0x210`, `dmm-unit-0x211`, `dmm-unit-0x212`, `dmm-unit-0x213`, `dmm-unit-0x214`, `dmm-unit-0x215`, `dmm-unit-0x216`, `dmm-unit-0x50504`, `dmm-unit-0x2af` and `dmm-unit-0x276`.

D2B goes from 58.79% to 59.47%. The overall maturity goes from 60.66% to 61.30%
(624 items: 82 LOCATED, 450 DECOMPILED, 92 SPEC_READY). That figure assumes the
stacked PRs (E2774–E2780) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **`0x94c69`** (mode "other" in `0x6383e8f2`), with the same tail.
- **The `0x218` function's list.** Its first `AllocNew` takes the unit from a searched list (`[entry, #4]`). Decoding that list and checking it for writers with the same tool would give more owners.
- **`0x324` at PA 0** (E2780).
