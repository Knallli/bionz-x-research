# E2804 - The av-cam id → unit switch 0x636c9004 and its request: 37 units granted, 6 refused (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0883 cites about 40 `DECOMPILED` units as cases of a `tbh` switch at
`0x636c9004`. [E2801](2801-idtdmm-d2b-avcam-sync-allocnew-builders-0x63c16054-0x63c13d48.md)
found that the switch only maps an id to a unit, and that its callers use the
result later. This record follows one caller through to the request it sends,
and replays every id.

## Inputs

As in E2779–E2803. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The path (read in the code, checked by the test)

1. **The switch `0x636c9004(ctx, id, out)`.** It does `subs r1, #1; cmp r1, #0x3a; bhi.w`, then `tbh [pc, r1, lsl #1]` with its table at `0x636c9010`. Each case loads the unit into `r3` (a literal-pool word or `movw`/`mov.w`) and reaches the shared tail `0x636c91aa`: `str r3, [r2]; movs r0, #0; bx lr`. Ids out of range give `0xe0b00`. The test reads each case's unit from the image.
2. **The caller `0x63c69cee(ctx, id, out1, out2, [sp])`.** It calls the switch with `r1 = id` and `r2 = sp+0x68`. It then loads `[sp, #0x68]`, stores it at the head of a descriptor at `sp+0x5c`, and calls `0x636ca324` with that descriptor in `r1`.
3. **The builder `0x636ca324`.** It builds AllocUnitNew at `sp+0x208` and sends it through `0x63a92a88`. On the VM that reaches ORIL `0x635dd404` on `dmm.ko`'s queue, and `dmm.ko` serves it synchronously. The fields:

| Offset | Value | Instruction |
| --- | --- | --- |
| `+0` | opcode 1 | `movs r0, #1; strh.w r0, [sp, #0x208]` |
| `+4` | the descriptor's unit | `ldr r3, [r7]; str r3, [sp, #0x20c]` |
| `+0xc` | -1 | `str r3, [sp, #0x214]` |
| `+0x14` | a halfword cookie | `strh.w r2, [sp, #0x21c]` |
| `+0x16` | a halfword mode | `strh.w r3, [sp, #0x21e]` |

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_unit_switch_grants._request`. It calls `0x63c69cee` with each id on a fresh VM, with no replay contract. It records the request actually sent and reads `dmm.ko`'s reply from the same buffer.
- **Test:** `tests/test_idtdmm_d2b_avcam_unit_switch_grants.py` (new, 4 tests, about 31 s for 46 VMs).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_unit_switch_grants -v
```

4 tests, OK. Run three times, all OK.

## Results

Every request sent carries opcode 1, the switch's unit and mode 4. Mode 4
grants like mode 1 (E2800).

**Controls**, which match earlier records:

| Id | Unit | Grant (size) | Earlier record |
| --- | --- | --- | --- |
| 1 | `0xe0b00` | `0x1000` | E2788 |
| 4 | `0x50b0b` | `0x3F4800` | E2791 (at Open) |
| 5 | `0x50b0c` | `0x9800` | E2791 (at Open) |

**Granted** (37 units, one extent each, status `0x8001`, handle `0x0403`):

| Id | Unit | Grant (PA, size) |
| --- | --- | --- |
| `0x8` | `0x152a48` | `0x0A000000`, `0x2000000` |
| `0xa` | `0x161148` | `0x0A000000`, `0x1000000` |
| `0xb` | `0x160b48` | `0x0A000000`, `0x2000000` |
| `0xd` | `0x152b48` | `0x0A000000`, `0x2000000` |
| `0xf` | `0x152b02` | `0x0A000000`, `0x400000` |
| `0x10` | `0x153154` | `0x1A000000`, `0x96000` |
| `0x11` | `0x153156` | `0x1B479000`, `0x12C000` |
| `0x12` | `0x153152` | `0x1AA3C800`, `0x96000` |
| `0x13` | `0x153155` | `0x1A096000`, `0x9A6800` |
| `0x14` | `0x153157` | `0x1B5A5000`, `0x9A6800` |
| `0x15` | `0x153153` | `0x1AAD2800`, `0x9A6800` |
| `0x16` | `0x153216` | `0x0A000000`, `0x1200000` |
| `0x17` | `0x155316` | `0x0C000000`, `0x100000` |
| `0x1a` | `0x80153316` | `0xFE000000`, `0x271780` |
| `0x1b` | `0x152a02` | `0x0A000000`, `0x400000` |
| `0x1c` | `0x152a49` | `0x0A000000`, `0x3200000` |
| `0x1d` | `0x155502` | `0x0A000000`, `0x400000` |
| `0x1e` | `0x17c` | `0x0A000000`, `0x800000` |
| `0x1f` | `0x1a5` | `0x0A000000`, `0x2000000` |
| `0x21` | `0x1b3` | `0x0A000000`, `0x3000000` |
| `0x22` | `0x1b4` | `0x0A000000`, `0x3000000` |
| `0x25` | `0x257` | `0x11E53C00`, `0x9800` |
| `0x26` | `0x235` | `0x0A000000`, `0x800000` |
| `0x28` | `0x28f` | `0x0AE8F400`, `0x480000` |
| `0x29` | `0x28e` | `0x0A000000`, `0x3000000` |
| `0x2a` | `0x290` | `0x0B30F400`, `0x200000` |
| `0x2b` | `0x291` | `0x0B50F400`, `0x320A0` |
| `0x2c` | `0x14f` | `0xFE271780`, `0x400` |
| `0x2d` | `0x15a` | `0x1B595000`, `0x400000` |
| `0x2e` | `0x2ba` | `0x0A000000`, `0x4800000` |
| `0x2f` | `0x2bb` | `0x0A000000`, `0x4800000` |
| `0x36` | `0x2f2` | `0x0A000000`, `0x2800000` |
| `0x37` | `0x2f1` | `0x0A000000`, `0x2800000` |
| `0x38` | `0x294` | `0x0AF88F00`, `0xFD400` |
| `0x39` | `0x33b` | `0x0A000000`, `0x5400000` |
| `0x3a` | `0x33c` | `0x0A000000`, `0x5400000` |
| `0x3b` | `0x3a5` | `0x11D70000`, `0x20000` |

There are no ORIL slot stub hits. Many grants start at `0x0A000000`; each is a
first placement on a fresh VM, and the switch makes them alternatives.

**Refused:** ids `0x30`–`0x35` (`0x261`, `0x260`, `0x25f`, `0x25e`, `0x25d`,
`0x25c`) get handle `0xffff` with no extent, and `0x63c69cee` returns an error.
A scratch run during this work repeated `0x261` and `0x25c` after SetAllocRule
with each rule av-cam can set (1, 2, 4, 5, `0xc`, `0xd`; E2793), and they were
refused every time. This fits the configuration: E0870 reads each of these units' configured extent (for example 783 for `0x25c` and 793 for `0x261`) as missing from the ILCE-6400 2.00 `DmmConfig.bin`, with no rules (`nRules=0`). So `dmm.ko` has no extent to place them in on this body.

## Contract (37 units, `SPEC_READY`)

When `0x63c69cee` is called with the listed id, it requests the switch's unit in
mode 4. The original `dmm.ko` grants one extent of the listed size, which is the
unit's allocation budget. As in E2779, the PA is first placement on the VM's
post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Which ids a camera passes** to `0x63c69cee`, and through which of the switch's 15 callers, is not shown. The replay drives the one caller read here, with each id.
- **The mode** comes from a halfword the builder reads at run time; it was 4 in every run.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 37 units in the "Granted" table go from `DECOMPILED` to `SPEC_READY`.
`0x25c`–`0x261` stay `DECOMPILED`, with the refusal in their notes.

D2B goes from 72.64% to 75.14%. The overall maturity goes from 73.80% to 76.17%
(624 items: 82 LOCATED, 218 DECOMPILED, 324 SPEC_READY). That figure assumes
E2783–E2803 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **The refused units `0x25c`–`0x261`:** whether another body's `DmmConfig.bin` defines their extents.
- **The descriptor tables** `0x63e29e68`, `0x64525f80` and `0x63ddf6xx`.
