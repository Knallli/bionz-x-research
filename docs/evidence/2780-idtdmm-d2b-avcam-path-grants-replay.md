# E2780 - Six more av-cam DMM units granted by the original dmm.ko; arguments fixed on the calling path (D2B)

2026-12-09. Offline static path check and Unicorn replay for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2779](2779-idtdmm-d2b-avcam-site-grants-replay.md) replayed the ten units
whose `AllocNew` (`0x63940284`) sites set every argument just before the call,
and left out seven whose sites take an argument from earlier code. This record
follows each of those seven arguments back along the path that reaches the
call. Six turn out to be fixed in code and replay normally; they become
`SPEC_READY`. The seventh, `0x324`, replays to a grant at PA 0, which is not
explained, so it stays `DECOMPILED`.

## Inputs

As in E2779: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs.

## Tool

- **Harness and replay:** `tests/test_idtdmm_d2b_avcam_site_grants._grant`, as in E2779. Each unit gets its own freshly built VM.
- **Test:** `tests/test_idtdmm_d2b_avcam_path_grants.py` (new). For each site it checks three things:
  - the key instructions at fixed addresses (Capstone, Thumb);
  - that no branch in the owning function lands inside the segment from the argument's definition to the call, except the listed entries;
  - the `tbb` table in the `0x3af` function, decoded.

  It also checks the `0x5056e` literal.

## Command and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_path_grants -v
```

Result: 7 tests, OK. Run twice, both OK.

## Paths (read in the code, checked by the test)

| Unit | Owner function | Site | Why each argument is fixed | Count | Flag | Rule |
| --- | --- | --- | --- | --- | --- | --- |
| `0x218` | `0x637a315c` | `0x637a31c2` | A first `AllocNew` (`0x637a31aa`, unit from a table) runs with `movs r6, #5` as its rule. If it fails, `cbnz r0` at `0x637a31ae` is the only branch into `0x637a31b6..0x637a31c2`, which retries with unit `0x218`, `r1 = 1`, `r2 = 0` and `str r6, [sp]`. `AllocNew` pushes `r4–fp` in its prologue, so `r6` is still 5. | 1 | 0 | 5 |
| `0x275` | `0x63b20cc0` | `0x63b20d02` | `movs r2, #0` at `0x63b20cd8`; on the `bls` at `0x63b20ce0` (argument 2 minus 1 ≤ `0x14`) the path to the call does not write `r2`. `movs r3, #6; str r3, [sp]`. | 1 | 0 | 6 |
| `0x3af` | `0x63971cd8` | `0x63971d68` | `ldrb r3, [r5, #0x15]; cbnz r3` proves `r3 = 0`, and `adds r3, #5` then makes the rule 5. `ldrb.w r2, [r5, #0x70]; cmp r2, #0; bne` proves the flag is 0. The function's `tbb` (`0x63971d1e`) targets `0x63971d44`, `0x63971dde`, `0x63971df2` and `0x63971e0e`, all outside the segment. | 1 | 0 | 5 |
| `0x5056e` | `0x6383e8f2` | `0x6383e94a` | Mode byte `ldrb.w r3, [r7, #0x83]`: value 2 branches to `0x6383e936`, which loads `0x5056e`. Values 0, 1 and 3/other choose `0x2af`, `0x276` or `0x94c69`/`0x2fa` and join after `r0` is set. Every branch shares the constant tail `movs r3, #5; movs r1, #1; str r3, [sp]; movs r2, #0`. | 1 | 0 | 5 |
| `0x20f` | `0x63bb5a78` | `0x63bb5af8` | `ldrb r2, [r4, #0x1b]; cmp r2, #0xa; bhi`: above 10 the unit is `movw r0, #0x20f`; otherwise a table supplies it and joins at `0x63bb5ae0`. The tail is `movs r2, #0; movs r1, #1; movs r3, #5; str r3, [sp]`. | 1 | 0 | 5 |
| `0x2b6` | `0x638efa7c`, `0x638efd00` | `0x638efaea`, `0x638efd74` | Constants loaded just before the call: `mov.w r8, #1` / `mov.w fp, #1` → `r1`; `mov.w sb, #0` → `r2` (or `movs r2, #0`); `mov.w sl, #5` / `mov.w sb, #5` → `[sp]`. No branch enters either segment. | 1 | 0 | 5 |

## Replay results

Each request goes through av-cam's `AllocNew` into the original `dmm.ko`:

| Unit | Grant (PA, size) |
| --- | --- |
| `0x218` | `0x1A000000`, `0x1000000` (16 MiB) |
| `0x275` | `0x16116C80`, `0x200` |
| `0x3af` | `0x1A000000`, `0x2000000` (32 MiB) |
| `0x5056e` | `0x96000000`, `0x3000000` (48 MiB) |
| `0x20f` | `0x1A000000`, `0x2000000` (32 MiB) |
| `0x2b6` | `0x0A000000`, `0x980000` |

- Every request returns 0 with handle `0x0403` and one extent. None logs, and none hits a slot stub.
- Only the declared harness imports are reached (`__memzero`, `memset`, `memcpy`, `hwtimer_read_clock_cpu`, `_raw_spin_lock`, `_raw_spin_unlock`).

## Contract (each of the six units, `SPEC_READY`)

The owner function requests the unit with the listed arguments on the path shown. The original `dmm.ko` grants one extent of the listed size, which is the unit's allocation budget. As in E2779, the PA is first placement on the VM's post-build state, not a run-time address.

## Failures

- **First run of the entry check.** For `0x5056e` it reported two branches into the segment (`0x6383e92e`, `0x6383e934` → `0x6383e938`). They are the mode-0 and mode-1 branches joining after `r0` is set to `0x2af` or `0x276`. They are now listed as allowed entries, with the reason given in the test.
- **`0x324` not promoted.** Its path fixes the arguments: `r5` is a call result that `cmp r0, #0; bne` proves is 0, giving count 1, flag 0 and rule 5. But the replay grants `0x1800000` bytes at **PA `0x0`**. A block at physical address 0 is not plausible for a 24 MiB buffer. The likeliest reading is that an extent on its chain (`0x461 → 0x45b → 0x45a`, E0870) has no base in the VM. That is not checked, so the unit stays `DECOMPILED`. The test records the grant.

## Assumptions and limits

- **Replay, not a live QEMU row.** Same as E2779: the gap E0886 recorded for D2B is answered by a replay of original code with the path's own arguments.
- **Path conditions are not shown to occur.** Whether a given mode actually takes the path (for example mode byte 2 for `0x5056e`, a failing first `AllocNew` for `0x218`, byte > 10 for `0x20f`) is not traced. The contract is what is requested and granted when the path is taken.
- **Linear disassembly.** The entry check disassembles each owning function linearly with Capstone. Data inside a function could hide a branch; the one jump table found (`tbb` in the `0x3af` function) is decoded explicitly.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

Six items go from `DECOMPILED` to `SPEC_READY`: `dmm-unit-0x218`, `dmm-unit-0x275`, `dmm-unit-0x3af`, `dmm-unit-0x5056e`, `dmm-unit-0x20f` and `dmm-unit-0x2b6`. `dmm-unit-0x324` stays `DECOMPILED`.

D2B goes from 58.39% to 58.79%. The overall maturity goes from 60.27% to 60.66%
(624 items: 82 LOCATED, 460 DECOMPILED, 82 SPEC_READY). That figure assumes the
stacked PRs (E2774–E2779) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **`0x324` at PA 0.** Read the VM's `dmm.ko` extent records for `0x461`, `0x45b` and `0x45a` after the build, to see which has no base and whether the kernel or a later step sets it.
- **Table-selected units.** The `0x20f` and `0x218` functions select other units from tables (the word table addressed at `0x63bb5ad2..0x63bb5ad6`, indexed by `[r4, #0x1b]`, and the first `AllocNew`'s `[r1, #4]`). Those tables name more D2B owners that can be replayed the same way.
