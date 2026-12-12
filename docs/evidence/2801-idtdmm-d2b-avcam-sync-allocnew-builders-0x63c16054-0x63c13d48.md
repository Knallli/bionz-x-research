# E2801 - Two more av-cam synchronous AllocUnitNew builders (0x63c16054, 0x63c13d48): 8 units (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0872 and E0876 cite av-cam consumers `0x63c16054` and `0x63c13d48` for eight
`DECOMPILED` D2B units. Both build an AllocUnitNew message. On the 7-binary VM,
both reach `dmm.ko` through ORIL `0x635dd404` on queue `0x0061003c`, served by
`dmm_uipc_SyncRcvMsg` as in E2794.

## Inputs

As in E2779–E2800. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## The builders (read in the code, checked by the test)

- **`0x63c16054(out, unit, mode, flag, [sp])`.** It builds the message on its stack and sends it through `0x6363a5d0`:

| Field | Value | Instruction |
| --- | --- | --- |
| `+0` | opcode 1 | `strh.w r3, [sp, #0x74]` |
| `+4` | the unit (`r1`) | `str r5, [sp, #0x78]` |
| `+0xc` | the flag (`r3`) | `str r7, [sp, #0x80]` |
| `+0x14` | cookie `0x1111` | `strh.w r3, [sp, #0x88]` |
| `+0x16` | the mode (`r2`) | `strh.w r6, [sp, #0x8a]` |

  It first looks the unit up with `0x6363a67c` and sends only when that lookup fails, which is the case on a fresh VM.
- **`0x63c13d48(ctx, unit, out)`.** It fills a descriptor on its stack: the unit at `[sp, #4]`, 1 at `[sp, #0xc]`, 0 at `[sp, #0x10]`. Then it calls `0x63c14106`, which builds opcode 1, the unit at `+4`, `+0xc` from the descriptor and cookie `0x1111` at `+0x14`. The mode is `0x6362e054(ctx, 1)`: with `subs r1, #1; cmp r1, #2` and `ldrh.w r0, [r3, r1, lsl #1]`, it reads a halfword table at `0x63e443ec`, whose initial words are `{1, 2, 4}`. Index 0 gives mode 1.

## Sites (checked)

| Unit | Wrapper | Site (owner) | Arguments |
| --- | --- | --- | --- |
| `0x34c` | `0x63c16054` | `0x6364f9c2` (`0x6364f99c`) | `r4 = 0x34d`, then `cmp r1, #1; it eq; moveq.w r4, #0x34c`; `r1 = r4`, `r2 = 1`, `r3 = -1` |
| `0x34d` | `0x63c16054` | `0x6364f9c2` | as above, when the argument is not 1 |
| `0x34e` | `0x63c16054` | `0x63c236be` (`0x63c2369e`) | `movw r1, #0x34e`, `r2 = 1`, `r3 = 0` |
| `0x37d` | `0x63c16054` | `0x639d8cb8` (`0x639d8c94`) | `movw r1, #0x37d`, `r2 = 1`, `r3 = 0` |
| `0x37e` | `0x63c16054` | `0x639d8bd0` (`0x639d8bac`) | `movw r1, #0x37e`, `r2 = 1`, `r3 = 0` |
| `0x37f` | `0x63c16054` | `0x639d8aa0` (`0x639d8a7c`) | `movw r1, #0x37f`, `r2 = 1`, `r3 = 0` |
| `0x386` | `0x63c13d48` | `0x63c13dd8` (`0x63c13dcc`) | `movw r1, #0x386` |
| `0x365` | `0x63c13d48` | `0x63c13df4` (`0x63c13de2`) | `movw r1, #0x365` |

Between the setters and the call, no instruction writes the watched argument
registers: `r1`–`r3` for `0x63c16054`, and `r1` for `0x63c13d48`, whose `r2`
is its output pointer.

## Tools

- **Replay:** E2796's `_replay`, which calls the wrapper with the site's arguments on a fresh VM and reads `dmm.ko`'s reply from the message sent with `0x635dd404`. There is no replay contract.
- **Test:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_builder_grants.py` (new, 3 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_sync_allocnew_builder_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

| Unit | Grant (PA, size) |
| --- | --- |
| `0x34c` | `0x1C00C800`, `0x24000` |
| `0x34d` | `0x1C030800`, `0x24000` |
| `0x34e` | `0x1C054800`, `0x3800` |
| `0x37d` | `0x1C004800`, `0x1000` |
| `0x37e` | `0x1C05C800`, `0x24000` |
| `0x37f` | `0x1C05B800`, `0x800` |
| `0x386` | `0x1A000000`, `0x2000000` |
| `0x365` | `0x1A000000`, `0x14FA000` |

Each reply has status `0x8001`, handle `0x0403`, the requested unit and one
extent, and there are no ORIL slot stub hits.

## Contract (eight units, `SPEC_READY`)

When the owner reaches its site, it requests the unit in mode 1 through the
wrapper. The original `dmm.ko` grants one extent of the listed size, which is
the unit's allocation budget. As in E2779, the PA is first placement on the
VM's post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **The mode table at `0x63e443ec` is assumed to keep its initial words.**
- **`0x63c16054` sends only when its lookup misses.** If the unit is already held, it returns the cached result instead.
- ILCE-6400 2.00 only.

## Also looked at (no change)

- **`0x639bae00`** (`0x36b` and four more units) sends four messages, and the replies carry unit `0x3a1`. It is not a simple request for its argument.
- **`0x63dac56c`** (`0x3aa`, `0x28d`) returns 1 on the VM without sending.
- **The `0x636c9004` switch** (about 40 units) maps an id to a unit that its callers store into objects for later use.
- **The `0x63e29e68` table** (about 30 units) holds video-mode descriptors with no literal-pool reference.

## Shard effect (`D2B` only)

The eight units above go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 71.77% to 72.31%. The overall maturity goes from 72.96% to 73.48%
(624 items: 82 LOCATED, 260 DECOMPILED, 282 SPEC_READY). That figure assumes
E2783–E2800 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The `0x636c9004` switch callers and the av-cam descriptor tables (`0x63e29e68`,
`0x64525f80`, `0x63ddf6xx`).
