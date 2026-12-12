# E2787 - The av-cam AllocNew selector 0x63ac54f0: 0x347 granted, 0x166 refused by the rule-0 limit (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2779](2779-idtdmm-d2b-avcam-site-grants-replay.md) replayed unit `0x3a8` at
AllocNew site `0x63ac5528` in `0x63ac54f0`. The same block chooses between
three units, depending on the function's first argument. The other two,
`0x347` and `0x166`, were still `DECOMPILED`. This record replays both:
`0x347` becomes `SPEC_READY`. `0x166` is refused by `dmm.ko` for a reason the
replay shows, and stays `DECOMPILED`.

## Inputs

As in E2779–E2786: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs. The local `avcam_map.sqlite` index (not committed) gave the function
extents.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_selector_grants._replay`. It builds a fresh VM per unit (E2783's `_build_vm`), reads `dmm_ext_ctrl_GetCurrentAllocRule`, then calls av-cam AllocNew `0x63940284` with the site's arguments. It hooks `dmm.ko`'s limit comparison (`.text+0xa8fc`) and the extent search's shared exit (`.text+0xad04`). The run-time extent chain is read as in E2783.
- **Checks:** the entry scan of E2780 and the writer check of E2785.
- **Test:** `tests/test_idtdmm_d2b_avcam_selector_grants.py` (new).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_selector_grants -v
```

6 tests, OK. Run three times, all OK.

## The selector (read in the code, checked by the test)

In `0x63ac54f0`, `r6` is set once from the first argument (`mov r6, r0`). The
leaf `0x63ac54d4` called next does not write it. Then:

| Address | Instruction | Effect |
| --- | --- | --- |
| `0x63ac5508` | `cbz r6, #0x63ac5518` | `r6 == 0`: go to `mov.w r0, #0x3a8` |
| `0x63ac550a` | `movw r0, #0x347` | |
| `0x63ac550e` | `cmp r6, #1; it ne` | `r6 == 1` keeps `0x347` |
| `0x63ac5512` | `movne.w r0, #0x166` | any other `r6`: `0x166` |
| `0x63ac5516` | `b #0x63ac551c` | to the join block |
| `0x63ac551c`–`0x63ac5526` | `movs r3, #5; movs r1, #1; str r3, [sp]; mov.w r2, #-1; add r3, sp, #8` | count 1, flag `0xffffffff`, rule 5, output on the stack |
| `0x63ac5528` | `bl #0x63940284` | AllocNew |

The test checks these instructions. It also checks that only the selector's
own two branches land in the range up to the call, and that no branch lands in
the join block. In the join block, the last write to each of `r1`–`r3` is a
listed setter, and `r0` is not written. A control that drops
`mov.w r2, #-1` from the setters is caught.

The selector's three direct callers each pass a constant:

| Caller site | Owner | Argument | Unit |
| --- | --- | --- | --- |
| `0x63d89d58` | `0x63d89d4e` | `movs r0, #0` | `0x3a8` (E2779) |
| `0x63d89d64` | `0x63d89d4e` | `movs r0, #1` | `0x347` |
| `0x63ac5654` | `0x63ac5604` | `movs r0, #2` | `0x166` |

## Replay results (AllocNew with the site's arguments)

| Unit | Result | Run-time extent chain |
| --- | --- | --- |
| `0x347` | returns 0, handle `0x0403`, one extent `0x0A000000`, `0x3000000` B | `0x30` → `0x2e` → root `0xf` (`0x0A000000`) |
| `0x166` | returns -4, handle 0, no extent | none |

- **`0x347`** receives all of extent `0x30`. E2779's `0x3a8` receives `0x4f0` (`0x1800000` B), the child of `0x30` at the same address. The limit check runs once per level: `0x30` (limit 2), `0x2e` (limit 1) and `0xf` (limit 1). In each, the use count is 0 and the rule is 0. The search exit is reached three times with status 0. There are no log calls and no ORIL slot stub hits, and only the declared harness imports are reached.
- **`0x166`** is refused. `dmm_ext_ctrl_GetCurrentAllocRule` returns 0 and reports rule 0. In the code, `dmm_ext_ctrl_AllocExtent` stores its three arguments and then calls `dmm_ext_ctrl_GetCurrentAllocRule` on the third (`.text+0xb71c`–`0xb724`), which overwrites it with the current rule. The limit check then runs once, for candidate extent `0x33`, with use count 0 and rule 0. The limit read at `.text+0xa8f8` (`ldrb r2, [r2, #0x10]`, a byte per rule) is 0. `cmp r0, r2; bhs` sets bit 4, and the search exits with status `0xfeff` (`movwne r7, #0xfeff` at `.text+0xa994`). AllocNew logs once and returns -4.
- **The limit row of extent `0x33`** is 1 under rules 1–5 and 12–13, and 0 under every other rule, including 0. That matches E0870's reading of `0x166`'s configuration (`R0=0, R5=1`).

## Contract

- **`0x347` (`SPEC_READY`):** when `0x63ac54f0` is called with first argument 1 (by `0x63d89d64`), it requests `0x347` with count 1, flag `0xffffffff` and rule 5. The original `dmm.ko` grants one extent of `0x3000000` B, which is the unit's allocation budget. As in E2779, the PA is first placement on the VM's post-build state.
- **`0x166` (stays `DECOMPILED`):** under allocation rule 0, `dmm.ko` refuses it. Whether a camera is in a rule with a nonzero limit when `0x63ac5654` calls the selector is not shown. Nothing here sets the rule.

## Assumptions and limits

- **Replay, not live rows.** Same as E2779–E2786. E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **The VM's current allocation rule is 0.** That is the post-build state of this VM, not a camera observation.
- **The limit and exit hooks are offsets into `dmm.ko` `.text`.** The test checks the instructions there, and that `.text` is loaded at `0x01200000`.
- **Path conditions not shown to occur.** For example, nothing shows when the global halfword tested at `0x63ac5500` is 0, or when `0x63d89d4e`'s flag bytes are set.
- **Linear disassembly** of each function. Function extents come from the local index.
- ILCE-6400 2.00 only.

## Also looked at (no change)

- **AllocNewWait `0x63940dc8`** (behind `0x63d3681a`) and **`0x639411e8`** (behind `0x63d368e8`, unit `0x320`) send their request through the OSAL queue `0x0061003c`, not the synchronous `0x635dd770`. Called on this VM, `0x63d3681a` returns -3 before reaching `dmm.ko`. The VM does not service that queue, so units requested only that way need a new, declared VM contract.
- **The share wrapper `0x63940c50`** (cmd `0xc`, for example `0x293`, `0x32b`, `0x6190e` and `0x20221c`) shares an existing allocation. It needs that allocation set up first.

## Shard effect (`D2B` only)

`dmm-unit-0x347` goes from `DECOMPILED` to `SPEC_READY`. `dmm-unit-0x166` stays
`DECOMPILED`, with the refusal added to its note.

D2B goes from 61.16% to 61.22%. The overall maturity goes from 62.90% to 62.96%
(624 items: 82 LOCATED, 424 DECOMPILED, 118 SPEC_READY). That figure assumes
E2783–E2786 (#1360, #1368, #1369, #1371) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **Rule-0 refusals.** Other `DECOMPILED` units whose configuration has `R0=0` may be refused the same way. A census of the per-rule limit rows would show which units can be replayed only under another rule. Replaying them would need a declared, opt-in rule setting.
- **The OSAL-queue entry points** `0x63940dc8` and `0x639411e8`, as above.
