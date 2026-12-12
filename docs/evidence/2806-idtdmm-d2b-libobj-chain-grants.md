# E2806 - Eight more libObj.so units, through a second own builder and two call chains (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0883 and E2769 cite eight `DECOMPILED` units with libObj call sites. Each call
reaches a builder only through a short chain. This record reads each chain and
replays the units the same way as
[E2805](2805-idtdmm-d2b-libobj-allocunit-builder-grants.md).

## Inputs

As in E2799–E2805: ILCE-6400 2.00 `libObj.so` and the seven-binary VM. Neither
is committed.

## The paths (read in the code, checked by the test)

### libObj's second own builder: `0x83f4c0(unit, ...)`

It has one caller, `0x83e744`, which passes `0x164` in `r0`. The builder fills
an `osal_valloc_msg_wait` buffer and sends it with `osal_snd_msg`. Both calls
take the queue from the word at `0x83f57c`, which holds `0x0061003c`.

| Offset | Value |
| --- | --- |
| `+0` | opcode 1 |
| `+4` | the unit |
| `+8` | 0 |
| `+0xc` | `0x7530` |
| `+0x14` | 0 |
| `+0x16` | mode 1 |

### The libBizFw chain

1. `0x19956e(a, b, unit, d)` passes its third argument as the fourth argument of `0x199470`.
2. `0x199470(a, b, buf, unit)` first requests `0xe0b00` (a literal) through `0x199404`. Only if that succeeds does it request its fourth argument the same way.
3. `0x199404(this, out, unit)` calls `DmmCh::allocNew(this+4, msg, unit, -1 + 2)`. That is E2800's libBizFw builder, in mode 1.

The callers:

| Unit | Call site | Into |
| --- | --- | --- |
| `0x220` | `0x12895e` | `0x19956e` |
| `0x284` | `0x128b6a` | `0x19956e` |
| `0x28c` | `0x12ae7e` | `0x19956e` |
| `0x28b` | `0x12c9c4` | `0x199470` |

### The libInfraMediaCommon chain

`0x159c20(obj, n, unit)` calls `mcmn_dmm_alloc(unit, 0, obj+0xc)`. That is
E2800's libInfraMediaCommon builder, in mode 4.

- **`0x150d0c` and `0x1511fc`:** each passes `0x160`.
- **`0x15624c`:** passes `0x3a3`, `0x3a4` or `0x160`, chosen by a byte (1, 2, or anything else) under an IT block.

For every call site, the test checks that the register holding the unit is
not overwritten between where it is set and the call. At `0x15624c` it checks
from where the branches join.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_lib_own_builder_grants._send` (E2800). av-cam `0x63a7d834` sends each unit, once as av-cam builds the message and once with the builder's differing fields written into it just before the send. libObj is not executed.
- **Test:** `tests/test_idtdmm_d2b_libobj_chain_grants.py` (new, 3 tests, about 9 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_libobj_chain_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

Both runs of each unit give status `0x8001` and the same single extent, with no
ORIL slot stub hits. The sizes match E0884's Unicorn budgets.

| Unit | Grant (PA, size) | E0884 budget |
| --- | --- | --- |
| `0x164` | `0x1A000000`, `0x3000` | |
| `0x220` | `0x1BF4B800`, `0xC8000` | 819200 B |
| `0x284` | `0x1C200000`, `0x1C2100` | 1843456 B |
| `0x28b` | `0x1A190000`, `0xC8000` | 819200 B |
| `0x28c` | `0x1A000000`, `0xC8000` | 819200 B |
| `0x160` | `0x1A000000`, `0x4000000` | 67108864 B |
| `0x3a3` | `0x8A000000`, `0x4000000` | 67108864 B |
| `0x3a4` | `0xA7000000`, `0x4000000` | 67108864 B |

E0886 had called `0x220`, `0x28b` and `0x28c` "0B-budget leaves". The replay
gives each a 0xC8000-byte grant.

## Contract (8 units, `SPEC_READY`)

When libObj requests one of these units along the path shown, the original
`dmm.ko` grants one extent of the listed size, which is the unit's allocation
budget. As in E2779, the PA is first placement on the VM's post-build state.

## Assumptions and limits

- **Message-equivalent replay.** libObj and the builder libraries are not executed. The test shows that the builders' differing fields do not change the grant.
- **The libBizFw chain** reaches its unit only after `0xe0b00` succeeds. The replay sends the unit on its own; `0xe0b00` is itself granted (E2788).
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Which paths run** on a camera is not shown.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 8 units go from `DECOMPILED` to `SPEC_READY`. D2B goes from 75.68% to
76.22%. The overall maturity goes from 76.68% to 77.20% (624 items: 82
LOCATED, 202 DECOMPILED, 340 SPEC_READY). That figure assumes E2783–E2805 are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **libObj's descriptor tables** for `0x40a2e`, `0x8004092e` and `0x220b2e` (E0876), and `0x200` through the Dataflow path `0x50d2e0`.
- **The av-cam descriptor tables** `0x63e29e68`, `0x64525f80` and `0x63ddf6xx`.
