# E2794 - av-cam wrappers that send AllocUnitNew synchronously: 15 units granted, no contract needed (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E0883](0883-dmm-deep-consumer-bk4-userspace-and-multibody-census.md) listed
DMM consumers behind the av-cam functions `0x63a7d834` and `0x63733a54`. Both
build an AllocUnitNew message themselves and send it with a synchronous UIPC
call. On the 7-binary VM, `dmm.ko` serves that call directly, so these units
can be replayed without E2788's receive-loop contract.

## Inputs

As in E2779–E2793. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The wrappers (read in the code, checked by the test)

`0x63a7d834(unit, r1, out)` and `0x63733a54(unit, r1, out)` have the same body:

1. **Build the message.** They allocate a 0x50-byte message for queue `0x0061003c` (`0x635dd4ac`; the queue id is a literal-pool word the test checks). Then they write opcode 1 at `+0`, the unit at `+4`, `r1` at `+8`, flag -1 at `+0xc` and mode 1 at `+0x16`.
2. **Send it.** They send it with ORIL `0x635dd404`.
3. **Copy the reply.** From the same buffer they copy the handle to `out+4`, the extent count to `out+6` and the first extent to `out+0xc`.

On the VM, `0x635dd404` to that queue is served synchronously by
`dmm_uipc_SyncRcvMsg` → `dmm_ctrl_SyncMsg` → `dmm_ctrl_AllocUnitNewHdlr`. In
these runs `dmm_ctrl_Main` is never entered.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_grants._sync_replay`. It calls the wrapper with the site's unit and `r1 = 0` on a fresh VM per unit, and reads the run-time chain as in E2783.
- **Test:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_grants.py` (new, 5 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_sync_allocnew_grants -v
```

5 tests, OK. Run three times, all OK.

## Control

`0x276` is requested through `0x63a7d834` at `0x63a829ba`. It replays to PA
`0x14300000` and `0x200000` B. That equals the grant E2781 recorded through
AllocNew, and the physical E0148 allocation.

## Sites and results

At every site, the unit is set in `r0` (`movw`/`mov.w`, or a literal-pool
word) and `r1` by `movs r1, #0` right before the call. No branch lands between
the setters and the call, and the last writes to `r0` and `r1` are those
setters. Two scanned sites were left out because a branch lands inside their
block: `0x295` at `0x63a8bbf2` (it has another clean site), and `0x2f8`, whose
only site passes `r1` from a register.

| Unit | Wrapper, site(s) | Grant (PA, size) | Run-time chain |
| --- | --- | --- | --- |
| `0x272` | `0x63a7d834`: `0x63a8442c`, `0x63a85058`, `0x63a85aae`, `0x63a88448` | `0x10994400`, `0x1000` | `0x32c` → `0x25f` → root `0x1d` |
| `0x295` | `0x63a7d834`: `0x63a889d4` | `0x1A000000`, `0x1FA400` | `0x38e` → `0x33` → root `0x2f` |
| `0x2de` | `0x63a7d834`: `0x63a8946e` | `0x1A000000`, `0x3F4800` | `0x3f9` → `0x33` → root `0x2f` |
| `0x2c9` | `0x63a7d834`: `0x63a89638` | `0x1A000000`, `0x1400000` | `0x3de` → `0x33` → root `0x2f` |
| `0x2ca` | `0x63a7d834`: `0x63a89648` | `0x1B400000`, `0xA00000` | `0x3df` → `0x33` → root `0x2f` |
| `0x2cb` | `0x63a7d834`: `0x63a89658` | `0x1BE00000`, `0x300000` | `0x3e0` → `0x33` → root `0x2f` |
| `0x2cd` | `0x63a7d834`: `0x63a8a0b2` | `0x1C100000`, `0x96000` | `0x3e2` → `0x33` → root `0x2f` |
| `0x2cc` | `0x63a7d834`: `0x63a8a268` | `0x3C000000`, `0x3F4800` | `0x3e1` → `0x26e` → root `0x31` |
| `0x2d5` | `0x63a7d834`: `0x63a8a2ac` | `0x16115200`, `0x380` | `0x3ed` → root `0x4ec` |
| `0x319` | `0x63733a54`: `0x6373d65a` | `0x1B62F800`, `0x400000` | `0x44f` → `0x33` → root `0x2f` |
| `0x186` | `0x63733a54`: `0x6373deb2` | `0x1A000000`, `0xD8000` | `0x1c4` → `0x33` → root `0x2f` |
| `0x13260d` | `0x63733a54`: `0x6373e766` | `0x1B13F100`, `0x184200` | `0xff` → `0x33` → root `0x2f` |
| `0x61940` | `0x63733a54`: `0x6374674e` | `0x3C000000`, `0xFD200` | `0x8d` → `0x26e` → root `0x31` |
| `0x149` | `0x63733a54`: `0x63cb8cb4`, `r3 == 5` | `0x1A785000`, `0x1FE000` | `0x187` → `0x33` → root `0x2f` |
| `0x14a` | `0x63733a54`: `0x63cb8cb4`, `r3 == 3` | `0x1A000000`, `0x785000` (its E0884 budget, 7,884,800 B) | `0x188` → `0x33` → root `0x2f` |

`0x149` and `0x14a` share one join block in `0x63cb8c80`. The selector checks
`r3` and sets `r0` to `0x149` (`r3 == 5`) or `0x14a` (`r3 == 3`). No branch lands
inside the join block, which sets `r1 = 0` and leaves `r0` alone.

Every call returns 0 with handle `0x0403` and one extent. Each run reaches
`dmm_uipc_SyncRcvMsg` and `dmm_ctrl_AllocUnitNewHdlr` once. There are no ORIL
slot stub hits, and only E2784's declared harness imports are reached. Several
units start at `0x1A000000` or `0x3C000000`; each is a first placement on a
fresh VM.

## Contract (15 units, `SPEC_READY`)

When the owner reaches its site, it requests the unit through the wrapper in
mode 1, and the original `dmm.ko` grants one extent of the listed size, which
is the unit's allocation budget. As in E2779, the PA is first placement on the
VM's post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. These replays need no harness contract beyond the 7-binary VM itself.
- **`r1` is 0 at every promoted site.** What the `+8` field means is not shown.
- **Path conditions not shown to occur**, for example `r3 == 5` for `0x149`.
- **Linear disassembly**, function extents from the local index. ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x272`, `0x295`, `0x2de`, `0x2c9`, `0x2ca`, `0x2cb`, `0x2cd`,
`0x2cc`, `0x2d5`, `0x319`, `0x186`, `0x13260d`, `0x61940`, `0x149` and `0x14a`
go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 64.47% to 65.48%. The overall maturity goes from 66.04% to 67.00%
(624 items: 82 LOCATED, 361 DECOMPILED, 181 SPEC_READY). That figure assumes
E2783–E2793 (#1360, #1368, #1369, #1371, #1385, #1388–#1391, #1403, #1404) are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **`0x637038a0`** (units `0x184`, `0x2d6`, `0x2e2`, `0x141716`, `0x1e1` with `r1 = 0`; more with register arguments). It sends the same message with mode `r3 | 1` and calls through an object before and after the send.
- **`0x63a7d558`** (`0x274`) and the sites with `r1` in a register (`0x2f8`).
