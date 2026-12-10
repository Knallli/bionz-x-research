# E2782 - Six av-cam DMM units selected by a keyed list or a mode byte, granted by the original dmm.ko (D2B)

2026-12-09. Offline static checks, a whole-image writer scan and Unicorn
replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2780](2780-idtdmm-d2b-avcam-path-grants-replay.md) replayed `0x218` as the
fallback request of function `0x637a315c`. That function's first request takes
its unit from a keyed list, which E2780 and
[E2781](2781-idtdmm-d2b-avcam-table-and-mode-grants-replay.md) left as the next
boundary. E2781 also left `0x94c69`, the last value of a mode switch.

This record decodes the list, checks it for writers with
`tools/research/avcam_table_writers.py` (E2781), and replays the six units not
yet covered through av-cam's `AllocNew` into the original `dmm.ko`. They become
`SPEC_READY`.

## Inputs

As in E2779–E2781: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`), the rest of the 7-binary VM's
inputs, and the local `avcam_map.sqlite` index (not committed).

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_site_grants._grant` (E2779), with one freshly built VM per unit.
- **Writer scan:** `tools/research/avcam_table_writers.py` (E2781), unchanged.
- **Test:** `tests/test_idtdmm_d2b_avcam_list_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_list_grants -v
.\venv\Scripts\python.exe -m tools.research.avcam_table_writers --avcam <av-cam.bin> --db artifacts/analysis/avcam-map/avcam_map.sqlite --lo 0x63e140f4 --hi 0x63e14124 --slack 0x400 --out artifacts/analysis/e2782/list_writers_run1.json
```

- Test: 8 tests, OK. Run twice, both OK.
- Writer scan: 58,144 functions, 0 analysis errors, 25 functions holding an address within `0x400` of the list (neighbouring data falls inside the slack; `0x637a315c` is the list reader), 0 possible writers: no plain store lands in the list and no indexed store or `stm` uses a nearby base. Two runs gave byte-identical receipts (SHA-256 `522ed149468266a13ae281ee79e3f102ac9cba87b05c5a558e821fb48b982fff`); the receipt stays under `artifacts/` and is not committed.

## Selections (read in the code, checked by the test)

**The keyed list (function `0x637a315c`).**

- **Copy.** `ldr.w lr, =…; add lr, pc`, then three `ldm`/`stm` pairs copy 48 bytes from `0x63e140f4` (a writable `data` region) to `sp + 0x78`. The list is the same in the VM after its build.
- **Key.** `r6` is the caller's `r1`: when that is 0 the key is the byte at `[global, #6]`, otherwise it is `0xff` (`cmp r6, #0; ite eq; moveq r6, r3; movne r6, #0xff`).
- **Search.** `mov r1, r3; ldr r2, [r3], #4; cmp r2, r6; beq; cmp r2, #0; bne`. It steps 4 bytes at a time and stops at a word equal to the key, or at 0.
- **Request.** `movs r6, #5; movs r2, #0; str r6, [sp]; ldr r0, [r1, #4]; movs r1, #1; bl AllocNew`. So the unit is the word after the stopping word, with count 1, flag 0, rule 5.
- **List contents.**

  | Key | Unit |
  | --- | --- |
  | `0x05` | `0x21a` |
  | `0x06` | `0x219` |
  | `0x07` | `0x218` (E2780) |
  | `0x08` | `0x217` |
  | `0xff` | `0x1df` |
  | `0x00` (terminator) | `0x50d17` |

- **Only reached after the copy.** The search loop is entered only from `0x637a325e`, right after the copy, and by its own back-edge. The copy block is entered only from `0x637a318c`. The test checks both with the branch-entry scan of E2780.
- **Why only key words can match.** Every unit word is above `0xff`, and the key is a byte or `0xff`, so only key words can stop the search. When no key matches, the search stops at the terminator and requests `0x50d17`.

**Mode "other" (function `0x6383e8f2`).** For a mode byte other than 0–3, `ldr r0, =0x94c69` at `0x6383e914` stands. `cmp r3, #3` with `it eq; moveq r0, r3` only replaces it for mode 3. The code then joins the constant tail at `0x6383e93c` (count 1, flag 0, rule 5; E2780).

## Writer scan

As in E2781, the list sits in writable data, so the unit for a key is fixed only if no code changes the list. The scan covers `[0x63e140f4, 0x63e14124)` with slack `0x400` over every code function. The test also runs a control on `0x637a315c`: the probe sees the copy source at `0x637a323a` and no store.

## Replay results (count 1, flag 0, rule 5)

| Unit | Selected by | Grant (PA, size) |
| --- | --- | --- |
| `0x21a` | list key 5 | `0x1A000000`, `0x400000` (4 MiB) |
| `0x219` | list key 6 | `0x1A000000`, `0x800000` (8 MiB) |
| `0x217` | list key 8 | `0x1A000000`, `0x2000000` (32 MiB) |
| `0x1df` | list key `0xff` | `0x1A000000`, `0x3000000` (48 MiB) |
| `0x50d17` | list terminator (no key matched) | `0x1A000000`, `0xC00000` (12 MiB) |
| `0x94c69` | mode byte other than 0–3 | `0x3E000000`, `0x753000` |

- Every request returns 0 with handle `0x0403` and one extent. None logs and none hits a slot stub. Only the declared harness imports are reached.
- **Cross-check.** The `0x94c69` grant, `0x753000` = 7,680,000 bytes, equals the configured budget that E0884 decoded independently from `DmmConfig.bin`.

## Contract (each of the six units, `SPEC_READY`)

The owner function selects the unit as shown and requests it with count 1, flag 0 and rule 5. The original `dmm.ko` grants one extent of the listed size, which is the unit's allocation budget. No code that forms the list's address from constants writes to it. As in E2779, the PA is first placement on the VM's post-build state.

## Failures

- **`0x324` remains unexplained.** E2780 left its grant at PA 0 open. Two more units on the same `0x45b → 0x45a` tail were replayed here to test whether the root extent is the cause:
  - `0x320` also lands at PA 0, with size `0x2EF9200`;
  - `0x12e` lands at `0x1B295000`, size `0x300000`.

  So a shared root with no base does not explain it. `0x324` and `0x320` stay `DECOMPILED`, and the data point is added to `0x324`'s note.

## Assumptions and limits

- **Replay, not live rows.** Same as E2779–E2781: the evidence is a replay of the original code, not a live QEMU row.
- **Scan reach.** The writer scan sees only addresses formed from constants. A list pointer that arrives through memory or an argument is not seen, and neither are writes by other processors or DMA.
- **Key and mode values not traced.** Which key or mode value a given camera state produces is not traced.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

Six items go from `DECOMPILED` to `SPEC_READY`: `dmm-unit-0x21a`, `dmm-unit-0x219`, `dmm-unit-0x217`, `dmm-unit-0x1df`, `dmm-unit-0x50d17` and `dmm-unit-0x94c69`.

D2B goes from 59.47% to 59.87%. The overall maturity goes from 61.30% to 61.68%
(624 items: 82 LOCATED, 444 DECOMPILED, 98 SPEC_READY). That figure assumes the
stacked PRs (E2774–E2781) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **PA 0 grants (`0x324`, `0x320`).** Read the VM's `dmm.ko` extent records for the chains of `0x324`/`0x320` and `0x12e` after the build, and compare which extent supplies the base.
- **Other selection tables.** The same table-plus-writer-scan method applies to any av-cam function that loads its `AllocNew` unit from data.
