# E2798 - libmprctrl.so's per-mode unit tables, replayed as the same AllocUnitNew message: 53 units (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E0876](0876-dmm-exhaustive-avcam-and-userspace-unit-table-census.md) and
[E2772](2772-idtdmm-d2b-static-consumer-ceiling-and-table-index-sinks.md)
found that `libmprctrl.so` requests units from per-mode tables. Under E0886's
bar, 53 of those units were still `DECOMPILED`. The library is not loaded in the
7-binary VM. This record does three things:

1. It reads the tables by running the library's own table selector.
2. It shows that the library's request is the same AllocUnitNew message av-cam's synchronous wrapper sends, apart from fields that do not change the grant.
3. It replays each unit by sending that message into the original `dmm.ko`.

## Inputs

As in E2779–E2797, plus ILCE-6400 2.00 `lib/libmprctrl.so` from the extracted
`nflasha15` tree (not committed).

## The library (read in the code, checked by the test)

- **`DmmAccess::UnitTypeTableSelect(mode)`** (`.text+0x1f74c`). It checks `cmp r0, #0x2c` and then does `tbh`. The test runs this original function in a standalone Unicorn instance for every mode `0..0x2c`. Modes 5 and 8 return 0; the other 43 return a table address.
- **The tables.** Entries are 12 bytes. The unit is the word at `+0`, and a list ends at the entry whose `+0xa` halfword is `0xffff`. The 43 tables hold 61 distinct units. 53 of them were `DECOMPILED` D2B items; the other 8 were already `SPEC_READY` or are not D2B rows.
- **`DmmAccess::GetDmmExtList`** (`.text+0x20334`). For each entry it builds a message on queue `0x0061003c` and sends it. The send block runs only when `cmp.w sl, #0; beq` passes, so `sl` is 0 there. The message is:

| Offset | Value |
| --- | --- |
| `+0` | opcode 1 (`movs r1, #1; strh.w r1, [r8]`) |
| `+4` | the entry's unit (`ldr r3, [r5]; str.w r3, [r8, #4]`) |
| `+8` | `sl` (0) |
| `+0xc` | -1 |
| `+0x14` | a halfword cookie |
| `+0x16` | mode 1 (`movs r3, #1; strh.w r3, [r8, #0x16]`) |

av-cam's synchronous wrapper `0x63a7d834` (E2794) sends the same fields, with
`+8 = r1` (0 here) and `+0x14 = 0`.

## The cookie

With `+0x14` rewritten to 1 or `0x30` just before the send, `dmm.ko` echoes the
value back at reply `+6`, and the grant is unchanged. E2796 showed the same for
`+8`. So sending the library's message through av-cam's wrapper gives the same
grant the library's own send would get.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_libmprctrl_table_grants._send`. It calls `0x63a7d834(unit, 0, out)` on a fresh VM per unit and reads all extents from the 0x50-byte reply buffer. There is no replay contract (E2794). The library's own code is not executed.
- **Test:** `tests/test_idtdmm_d2b_libmprctrl_table_grants.py` (new, 4 tests, about 28 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_libmprctrl_table_grants -v
```

4 tests, OK. Run three times, all OK.

## Results

All 53 units are granted (status `0x8001`, handle `0x0403`, the requested
unit), with no ORIL slot stub hits.

- **Single extent (47 units):** for example `0x2bc`, `0x321`, `0x336` and `0x342` each get `0xF000000` B at `0x87000000`. `0x3ab` gets `0x1000` B and `0x8101a`–`0x8101d` `0x80000` B each. The test lists every unit's first extent.
- **Several extents (6 units):**

| Unit | Extents | Total |
| --- | --- | --- |
| `0x189` | 4 × `0xB00000` | `0x2C00000` |
| `0x328` | 4 × `0xD00000` | `0x3400000` |
| `0x329` | 4 × `0x2500000` | `0x9400000` |
| `0x8111f` | 6 × `0x4AAAAA` | `0x1BFFFFC` |
| `0x81120` | 2 × `0xE00000` | `0x1C00000` |
| `0x81123` | 3 × `0x800000` | `0x1800000` |

## Contract (53 units, `SPEC_READY`)

When `libmprctrl.so` builds the extent list for a mode whose table holds the
unit, it requests the unit in mode 1. The original `dmm.ko` answers that
message with the listed extents, which are the unit's allocation budget. As in
E2779, the PA is first placement on the VM's post-build state, and each unit
was replayed on a fresh VM.

## Assumptions and limits

- **A message-equivalent replay.** The library's code is not executed. The test checks, in the library's code, the fields its message carries, and shows that the two fields that differ (`+8`, `+0x14`) do not change the grant. That av-cam's sender and the library's sender reach `dmm.ko` the same way, through `0x635dd404` on queue `0x0061003c`, is an assumption here; only av-cam's path is replayed.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Which mode the camera is in**, and so which table is walked, is not shown.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 53 units listed in the test (`GRANTS`) go from `DECOMPILED` to
`SPEC_READY`.

D2B goes from 66.56% to 70.14%. The overall maturity goes from 68.03% to 71.43%
(624 items: 82 LOCATED, 292 DECOMPILED, 250 SPEC_READY). That figure assumes
E2783–E2797 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The other user-space senders E0872 lists: `libObj.so` (`DmmAccess::DmmAllocateAndOpen`, `DmmAllocate`, `OBJAVBBCBASECLASS::DmmCh::allocNew`), `libInfraMakeScenario.so`, `libInfraFsys.so`, `libupdaterufp.so` and `libInfraDlnaControl.so`. Each library's own copy of the request code needs checking the same way.
