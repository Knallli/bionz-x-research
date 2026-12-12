# E2803 - AllocUnitRendezvous requests through 0x63940c50: 0x293, 0x20221c and 0x6190e (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0872 cites av-cam's `0x63940c50` for four `DECOMPILED` units.
[E2789](2789-idtdmm-d2b-avcam-allocnewwait-selector-grants-replay.md) found
that it sends AllocUnitRendezvous (opcode `0xc`), not Share. This record replays
the Rendezvous requests whose unit and count are fixed at the call site.

## Inputs

As in E2779–E2802. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The path (read in the code, checked by the test)

- **`0x63940c50(this, unit, key, count, [sp] flag, [sp+4] rule)`** calls `0x6394040c(unit, key, count, flag, [sp] out, [sp+4] rule)`: `mov r5, r1; ldrh.w r1, [sp, #0x8c]; stm.w sp, {r0, r1}; mov r1, r2; mov r0, r5; mov r2, r3; ldr r3, [sp, #0x88]`.
- **`0x6394040c`** builds the message at `sp+0xc`:

| Offset | Value |
| --- | --- |
| `+0` | opcode `0xc` |
| `+4` | the unit |
| `+8` | the key |
| `+0xc` | the flag |
| `+0x16` | the count |

  It calls `dmm.ko` synchronously through `0x635dd770`, as AllocNew does. On the VM, `dmm_ctrl_AllocUnitRendezvousHdlr` answers.

## Sites (checked)

In `0x6391ae64`, the unit is set by `movw r1, #0x293` or a literal-pool word
(`0x20221c`), and the count by `movs r3, #1`. The key in `r2` is
`lsl.w ip, r0, #8` of a value computed at run time. The flag and rule come
from `r8` and `fp`. In `0x63911240`, `0x6190e` has the flag set to 0 and the
rule to 5. The test checks:
- the unit and count setters;
- that `r2` is set by the key setter;
- that no branch lands inside the block;
- that the last writes to `r1` and `r3` before the call are the setters.

| Unit | Sites |
| --- | --- |
| `0x293` | `0x6391bfe2`, `0x6391c41c`, `0x6391c838`, `0x6391cd9a` |
| `0x20221c` | `0x6391c8cc`, `0x6391ce2e` |
| `0x6190e` | `0x639121bc` |

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_rendezvous_grants._rendezvous`. It calls `0x6394040c(unit, key, 1, flag)` with `[sp]` = output and `[sp+4]` = rule; the second stack word is written into the harness call stack before the call. Each unit runs on a fresh VM with two variants: key `0x100`, flag 0, rule 5, and key `0x200`, flag -1, rule 0. There is no replay contract.
- **Test:** `tests/test_idtdmm_d2b_avcam_rendezvous_grants.py` (new, 3 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_rendezvous_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

| Unit | Grant (PA, size), both variants |
| --- | --- |
| `0x293` | `0x1C7C1180`, `0x184400` |
| `0x20221c` | `0x0A000000`, `0x6540` |
| `0x6190e` | `0x3C000000`, `0xD2F00` |

Each run returns 0 with handle `0x0403` and one extent. Each runs
`dmm_ctrl_AllocUnitRendezvousHdlr` once, with no ORIL slot stub hits. The key,
flag and rule do not change the grant.

## Contract (three units, `SPEC_READY`)

When the owner reaches its site, it requests the unit as a Rendezvous with
count 1. The original `dmm.ko` grants one extent of the listed size, which is
the unit's allocation budget. As in E2779, the PA is first placement on the
VM's post-build state. A second requester with the same key would share it;
that is not replayed here.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Key, flag and rule independence** is shown for two values of each only.
- **Left out:** `0x32b` (its count comes from a stack variable) and the `movne r1, r3` sites, whose unit is conditional.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x293`, `0x20221c` and `0x6190e` go from `DECOMPILED` to
`SPEC_READY`.

D2B goes from 72.44% to 72.64%. The overall maturity goes from 73.61% to 73.80%
(624 items: 82 LOCATED, 255 DECOMPILED, 287 SPEC_READY). That figure assumes
E2783–E2802 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

`0x32b`, and the av-cam id→unit switch and descriptor tables listed in E2801.
