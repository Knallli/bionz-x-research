# E2785 - Three av-cam wrapper requests whose register argument is fixed in the same function, granted by dmm.ko (D2B)

2026-12-09. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2784](2784-idtdmm-d2b-avcam-wrapper-grants-replay.md) replayed nine units
requested through the C++ `AllocNew` wrapper `0x63940be4`. It left three sites
out because one argument is a register rather than a constant: `0x323` (rule
`r7`) and `0x2b2`/`0x348` (flag `r3 = r4`). Reading the owning functions
shows that each register is fixed earlier in the same function. No caller
needs to be traced. This record checks that and replays the three requests.
All three become `SPEC_READY`.

## Inputs

As in E2779–E2784: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs. The local `avcam_map.sqlite` index (not committed) gave the function
extents.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_wrapper_grants._replay` (E2784): the wrapper is called on zeroed scratch `this`, one fresh VM per unit, and the run-time extent chain is read as in E2783.
- **Entry scan:** `tests/test_idtdmm_d2b_avcam_path_grants._entries` (E2780).
- **Test:** `tests/test_idtdmm_d2b_avcam_wrapper_register_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_wrapper_register_grants -v
```

5 tests, OK. Run three times, all OK.

## How each register is fixed (read in the code, checked by the test)

**`0x323`, function `0x6377395c`.**

- **First call.** Block `0x637739d8` → site `0x637739f6`: `movw r1, #0x323; … movs r7, #5; … movs r2, #0x11; movs r3, #0; str r7, [sp]; bl 0x63940be4`. That gives count `0x11`, flag 0 and rule 5. The block is reached by `beq` from `0x637739cc` and by falling through from a log call. No branch lands inside it.
- **Retry.** `mov r6, r0; cbz r0, 0x63773a24` skips the second call when the first succeeds. On failure, site `0x63773a0a` repeats `movw r1, #0x323; movs r2, #0x11; movs r3, #0; str r7, [sp]`.
- **Why `r7` survives.** The wrapper body (`0x63940be4..0x63940c4a`, `push {r4, r5, r6, lr}` … `pop {r4, r5, r6, pc}`) never writes `r7`; the test checks this. Its callees (`AllocNew` and the log routine) are assumed to follow AAPCS, under which `r7` is callee-saved. That is an assumption, and only the retry depends on it.

**`0x2b2`, function `0x63b3ab90`.**

- **The flag.** `ldr r4, [pc, …]; add r4, pc; ldr r4, [r4]; cmp r4, #0; bne 0x63b3ac18`. On the fall-through, `r4` is 0.
- **The rest.** `cbnz r0, 0x63b3abae` then either skips forward inside the block or takes the other path, which logs and leaves with `b 0x63b3ac18`. Block `0x63b3ab9a` → site `0x63b3abc0` sets `movs r3, #5; movw r1, #0x2b2; str r3, [sp]; movs r2, #1; mov r3, r4`. That gives count 1, flag 0 and rule 5.
- **Entry scan.** The only branch landing inside the block is that forward `cbnz` from within it.

**`0x348`, function `0x63b3aa92`.**

- **The flag.** `ldr r4, [r5]; cbnz r4, 0x63b3aaea`, so on the fall-through `r4` is 0.
- **The rest.** Block `0x63b3aaaa` → site `0x63b3aac0`: `movs r3, #5; mov.w r1, #0x348; str r3, [sp]; movs r2, #1; mov r3, r4`. That gives count 1, flag 0 and rule 5. No branch lands inside the block.

**Writer check.** For each block and each argument register (`r1`, `r2`, `r3`, plus `r7` or `r4`), the last write before the call must be one of the listed setters. Earlier writes are allowed: in the `0x323` block, `r2` and `r3` first hold a PC-relative address for an unrelated store, then the setters overwrite them. A control that removes `mov r3, r4` from the `0x2b2` setters is caught. Linear order is enough here. Each block is entered only at its start, and its one in-block branch (`0x2b2`'s `cbnz r0`) jumps forward over instructions that write only `r0`.

## Replay results (wrapper on zeroed `this`, site arguments)

| Unit | Count, flag, rule | Grant (PA, size) | Run-time extent chain to the root |
| --- | --- | --- | --- |
| `0x323` | `0x11`, 0, 5 | `0xFE4CE000`, `0x61A80` | `0x460` → `0x54d` → `0x569` → `0x27` → root `0xc` (`0xFE000000`) |
| `0x2b2` | 1, 0, 5 | `0x16118480`, `0xA80` | `0x3c0` → root `0x4ec` (`0x14000000`) |
| `0x348` | 1, 0, 5 | `0x17B08800`, `0x25800` | `0x48a` → root `0x4ec` |

- Every call returns 0. `AllocNew` is entered once, from the wrapper's site `0x63940bfa`, with the unit, count and flag. The handle is `0x0403` with one extent and the unit in `this`. None logs and none hits an ORIL slot stub. Only the declared harness imports are reached.
- `0x323` and E2784's `0x3ee` share the `0x54d → 0x569 → 0x27` chain and get the same first PA on a fresh VM. Each replay uses its own VM, so the two grants are not placed relative to each other.

## Contract (three units, `SPEC_READY`)

On the paths above, the owning function requests the unit through the wrapper with the listed count, flag 0 and rule 5. The original `dmm.ko` grants one extent of the listed size, which is the unit's allocation budget. As in E2779, the PA is first placement on the VM's post-build state.

## Failures

- **First writer check too strict.** It flagged every write to a watched register in the block, so the `0x323` block failed on the scratch loads into `r2`/`r3` that the setters later overwrite. The check now looks only at the last write before the call, and a control confirms it still catches a missing setter.

## Assumptions and limits

- **Replay, not live rows.** Same as E2779–E2784. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **AAPCS for the wrapper's callees** (`r7` preserved), which only the `0x323` retry relies on.
- **`this` is scratch**, as in E2784.
- **Path conditions not shown to occur.** For example, nothing shows that the global read by `0x2b2`/`0x348` is ever 0 on a camera. The contract is what is requested and granted when the path is taken.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x323`, `dmm-unit-0x2b2` and `dmm-unit-0x348` go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 60.48% to 60.68%. The overall maturity goes from 62.26% to 62.45%
(624 items: 82 LOCATED, 432 DECOMPILED, 110 SPEC_READY). That figure assumes
E2783 (#1360) and E2784 (#1368) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **Other wrapper sites.** Of the wrapper's 47 direct sites (E0871), check which remaining ones carry a D2B unit that is fixed in its own function.
