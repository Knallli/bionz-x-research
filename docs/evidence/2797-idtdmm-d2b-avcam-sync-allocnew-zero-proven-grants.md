# E2797 - Synchronous AllocUnitNew sites with register arguments proven 0: 3 units (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2795](2795-idtdmm-d2b-avcam-sync-allocnew-wrappers-0x637038a0-0x637034dc.md)
and [E2796](2796-idtdmm-d2b-avcam-sync-allocnew-fixed-and-register-r1-grants.md)
left out some sites because an argument comes from a register. At each site
here, that register is the value the code has just tested and branched away on
when it was not 0, as in E2785. So the argument is 0 on the path to the call.

## Inputs

As in E2779–E2796. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## Sites (read in the code, checked by the test)

| Unit | Wrapper | Site (owner) | Proof that the argument is 0 | Arguments |
| --- | --- | --- | --- | --- |
| `0xe2c51` | `0x637038a0` | `0x63702c50` (`0x63702c12`) | `ldr r7, [sp, #0x7c]; cmp r7, #0; bne` | `r1 = r3 = r7` |
| `0xe2c51` | `0x637038a0` | `0x63702dd4` (`0x63702d1a`) | `mov r7, r0; cmp r0, #0; bne.w` | `r1 = r3 = r7` |
| `0xe2c51` | `0x637038a0` | `0x63703038` (`0x6370300c`) | `ldr r6, [sp, #0x90]; cmp r6, #0; bne` | `r1 = r3 = r6` |
| `0x299` | `0x637038a0` | `0x6370c96a` (`0x6370c86a`) | `mov r1, r0; cmp r0, #0; bne` | `r3 = r1` |
| `0x299` | `0x637038a0` | `0x6370f978` (`0x6370f8c6`) | `ldrh.w r1, [sp, #0x8e]; cmp r1, #0; bne.w` | `r3 = r1` |
| `0x299` | `0x637038a0` | `0x63c9c280` (`0x63c9c270`) | `cbnz r1` | `r3 = r1` |
| `0x299` | `0x637038a0` | `0x63c9c294` (`0x63c9c270`) | `ldr r1, [r4, #0x60]; cbnz r1` | `r3 = r1` |
| `0x274` | `0x63a7d558` | `0x63a82ede` (`0x63a82e88`) | none needed: `movs r3, #1` | `r1 = r6` (`+8`, which does not change the grant, E2796) |

For `0x637038a0`, `r3 = 0` gives mode `0 | 1 = 1`. `0x63a7d558` writes mode
`0x10` when `r3 != 0` (`cbz r6` falls through to `movs r2, #0x10;
strh r2, [r3, #0x16]`); otherwise it writes `r3`. The unit setters are `movw`
or literal-pool loads, which the test checks. No branch lands inside any block,
and the last writes to `r0`, `r1` and `r3` are the listed setters.

## Tools

- **Replay:** E2796's `_replay`, with no replay contract. It uses a fresh VM per unit and reads `dmm.ko`'s reply from the message sent with ORIL `0x635dd404`. For mode `0x10`, the handle is then opened with E2791's declared Open arguments.
- **Test:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_zero_proven_grants.py` (new, 3 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_sync_allocnew_zero_proven_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

| Unit | Grant (PA, size) |
| --- | --- |
| `0xe2c51` | `0x10991300`, `0x100` |
| `0x299` | `0x1B3CE000`, `0x7E9000` |
| `0x274` | mode `0x10`: a handle with no extent; Open places `0x14000000`, `0x40000` |

Every reply has status `0x8001` and handle `0x0403`, and there are no ORIL slot
stub hits. Mode `0x10` behaves like mode 0: a handle first, memory at Open.

## Contract (three units, `SPEC_READY`)

On the listed paths, the owner requests the unit with these arguments. The
original `dmm.ko` grants one extent of the listed size, or places it at Open.
That size is the unit's allocation budget. As in E2779, the PA is first
placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. `0x274` also relies on E2791's declared Open arguments.
- **What mode `0x10` means** beyond "a handle first" is not shown.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0xe2c51`, `0x299` and `0x274` go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 66.36% to 66.56%. The overall maturity goes from 67.84% to 68.03%
(624 items: 82 LOCATED, 345 DECOMPILED, 197 SPEC_READY). That figure assumes
E2783–E2796 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The user-space library senders (E0872), starting with `libmprctrl.so`'s
per-mode unit tables.
