# E2796 - Fixed-unit synchronous AllocUnitNew wrappers and register-r1 sites: 6 units (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2795](2795-idtdmm-d2b-avcam-sync-allocnew-wrappers-0x637038a0-0x637034dc.md)
listed eleven av-cam functions that send AllocUnitNew (opcode 1) synchronously
to `dmm.ko`'s queue. This record covers four more of them, and shows that the
message's `+8` field does not change the grant. That second finding makes two
register-argument sites replayable.

## Inputs

As in E2779–E2795. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The wrappers (read in the code, checked by the test)

| Wrapper | Unit | Notes |
| --- | --- | --- |
| `0x636dabc8` | `0x159` (`movw r3, #0x159; str r3, [r0, #4]`) | mode 1; after the reply it checks `cmp.w r2, #0x10000` on the size |
| `0x636da348` | `0x3cd` (`movw r3, #0x3cd; str r3, [r0, #4]`) | mode 1; it checks `cmp r1, #0x10` on the size |
| `0x639f9190(index, kind)` | `0x50e16` (literal word) | mode 1; `+0xc = 0x2710`; afterwards it stores the result through `0x639f872c(index)`, which accepts index 0 or 1 |
| `0x63a197cc(r0, unit, out1, out2, [sp])` | `r1` | mode `[sp] | 1` |

`0x63a0f960` (in `0x63a0f900`) calls `0x63a197cc` with `r1 = 0x397` and
`[sp] = 0x10`, so the mode is `0x11`. The only branch into that block lands at
the shared tail `0x63a0f958`, from the `0x396` case. `r1` is written only by its
setter on the `0x397` path.

All queue ids are literal-pool words holding `0x0061003c`. The test checks
these.

## The `+8` field

`0x63a7d834` and `0x6373380c` store their `r1` argument at message `+8`. Each
unit below was replayed with `r1 = 0` and `r1 = 0x5a5a5a5a`, and the replies
are identical. E2794's `0x272` was also checked during this work with `r1` = 1,
`0xfefefefe` and `0x12345678`; that run is not part of the test. So sites that
pass `r1` in a register are replayable:

| Unit | Wrapper | Sites | `r1` |
| --- | --- | --- | --- |
| `0x2f8` | `0x63a7d834` (mode 1) | `0x63a86ccc` | `mov r1, r4` |
| `0x60b0d` | `0x6373380c` (mode 0: `movs r5, #0` … `strh.w r5, [r8, #0x16]`) | `0x6373f984`, `0x6373f9a8`, `0x6373f9cc`, `0x637401c8` | `mov r1, r5` / `mov r1, r7` |

At each site the unit setter (`mov.w`/literal-pool load) and the `r1` setter
are checked. No branch lands inside the block, and they are the last writes.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_fixed_grants._replay`. It records the message buffer each wrapper passes to ORIL `0x635dd404` and reads `dmm.ko`'s reply from it: status at `+0`, handle at `+4`, extent count at `+8`, unit at `+0xc`, PA at `+0x10` and size at `+0x14`. It uses a fresh VM per run, and no replay contract (E2794). `0x60b0d`'s handle is then opened with E2791's declared Open arguments.
- **Test:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_fixed_grants.py` (new, 4 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_sync_allocnew_fixed_grants -v
```

4 tests, OK. Run three times, all OK.

## Results

| Unit | Grant (PA, size) | Note |
| --- | --- | --- |
| `0x159` | `0x1A000000`, `0x10000` | equals E0884's budget (65,536 B) and the size the wrapper checks |
| `0x3cd` | `0x3EAFC180`, `0x10` | equals E0884's budget (16 B) and the size the wrapper checks |
| `0x50e16` | `0x15EF8000`, `0x680` | called with index 0, kind 0 |
| `0x397` | `0x12049A00`, `0x160000` | mode `0x11` |
| `0x2f8` | `0x11DF9000`, `0x1000` | same for both `r1` values |
| `0x60b0d` | `0x3C000000`, `0x34BC00` (at Open) | the mode-0 reply has no extent; both `r1` values give the same reply and Open |

Every reply has status `0x8001`, handle `0x0403` and the requested unit. There
are no ORIL slot stub hits.

## Contract (six units, `SPEC_READY`)

When the owner calls the wrapper (or, for `0x2f8`, `0x60b0d` and `0x397`,
reaches the listed site), the original `dmm.ko` grants one extent of the listed
size, or places it at Open. That size is the unit's allocation budget. As in
E2779, the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. `0x60b0d` also relies on E2791's declared Open arguments.
- **The `+8` field is shown not to matter** for these units and values only.
- **`0x50e16`'s owners** (`0x639fd288`, `0x639fd7dc`) pass an index and kind that the test does not check; the request itself is fixed inside the wrapper.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Left out

`0x274` (`0x63a7d558` takes its mode from `r3`), `0xe2c51` and `0x299`
(`0x637038a0` sites with register arguments), and the wrappers `0x639e6668`
(the unit comes from a structure) and `0x63a7d558`.

## Shard effect (`D2B` only)

`dmm-unit-0x159`, `0x3cd`, `0x50e16`, `0x397`, `0x2f8` and `0x60b0d` go from
`DECOMPILED` to `SPEC_READY`.

D2B goes from 65.95% to 66.36%. The overall maturity goes from 67.45% to 67.84%
(624 items: 82 LOCATED, 348 DECOMPILED, 194 SPEC_READY). That figure assumes
E2783–E2795 (#1360 … #1411) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The left-out sites above, and tying each mode-0 handle to the Open call that places it.
