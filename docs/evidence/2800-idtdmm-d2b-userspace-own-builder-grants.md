# E2800 - User-space libraries with their own AllocUnitNew builders: 6 units (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2771](2771-idtdmm-d2b-further-userspace-dmm-builders.md) and E0872 list user-space
libraries that build their own AllocUnitNew (opcode 1) message for `dmm.ko`'s
queue. This record checks four of them and their callers. Each message is then
replayed as E2798 does. The fields where a library's message differs from
av-cam's are shown not to change the grant.

## Inputs

As in E2779–E2799, plus ILCE-6400 2.00 `lib/libupdaterufp.so`,
`lib/libInfraDlnaControl.so`, `lib/libInfraMediaCommon.so`,
`lib/libInfraFsys.so`, `lib/libBizFw.so` and `lib/libObj.so` from the
extracted `nflasha15` tree (not committed).

## Builders (read in the code, checked by the test)

| Builder (export) | Unit source → `+4` | Other fields |
| --- | --- | --- |
| `libupdaterufp.so` `udtr_alloc_dmm` (`0x1d2c`) | `r0` → `r8` → `str.w r8, [r0, #4]` | opcode 1, `+8` = `sb`, `+0xc = 0x7530`, mode 1 |
| `libInfraDlnaControl.so` `DlnaControl::dmm_alloc_unit` (`0x323e8`) | `r0` → `sb` → `str.w sb, [r8, #4]` | opcode 1, `+0xc = -1` (`sl`), `+0x14 = 0`, mode 1 |
| `libInfraMediaCommon.so` `mcmn_dmm_alloc` (`0xa8e0`) | `r0` → `r8` → `str.w r8, [r7, #0x10]` (the message starts at `r7+0xc`) | opcode 1, `+0xc = 0x2710`, mode 4 |
| `libBizFw.so` `OBJAVBBCBASECLASS::DmmCh::allocNew` (`0x35c18`) | `r2` → `r5` → `str r5, [r7, #4]` | opcode 1, `+0x10` from the object, mode `r3` |

## Callers (checked)

At each call site, `blx` goes to a PLT stub resolving to the builder. The unit
register is set right before the call, and nothing in between writes it.

| Unit | Calling library, site | Setters |
| --- | --- | --- |
| `0x1b2` | `libupdaterufp.so` `0x172e` | `mov.w r0, #0x1b2` |
| `0x23b` | `libInfraDlnaControl.so` `0x30730` | `movw r0, #0x23b` |
| `0x15b` | `libInfraFsys.so` `0x29cac` → `mcmn_dmm_alloc` | `movw r0, #0x15b` |
| `0x205` | `libObj.so` `0x128d82` → `allocNew` | `movw r2, #0x205`; `r3 = -1 + 2 = 1` (mode 1) |
| `0x243` | `libObj.so` `0x117b38` → `allocNew` | `movw r2, #0x243`; `r3 = 1` |
| `0x28a` | `libObj.so` `0x12afec` → `allocNew` | `movw r2, #0x28a`; `r3 = 1` |

## Tools

- **Replay:** `tests/test_idtdmm_d2b_lib_own_builder_grants._send`. It sends the unit through av-cam `0x63a7d834` twice, each on a fresh VM:
  1. as av-cam builds the message;
  2. with the library's differing fields written into the message just before the send: `+0xc = 0x7530` for `0x1b2`; `+0xc = 0x2710` and mode 4 for `0x15b`; a non-zero `+0x10` for the `allocNew` units.
- There is no replay contract. The libraries' code is not executed.
- **Test:** `tests/test_idtdmm_d2b_lib_own_builder_grants.py` (new, 3 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_lib_own_builder_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

Both sends give the same reply for every unit: status `0x8001`, the requested
unit and one extent. There are no ORIL slot stub hits.

| Unit | Grant (PA, size) |
| --- | --- |
| `0x1b2` | `0x0A000000`, `0x200000` |
| `0x23b` | `0x1BCE6000`, `0x400000` |
| `0x15b` | `0x1A000000`, `0x400000` |
| `0x205` | `0x1174E000`, `0x2000` |
| `0x243` | `0x1A000000`, `0xFD2000` |
| `0x28a` | `0x0AE8D000`, `0x400` |

Mode 4 (`mcmn_dmm_alloc`) grants like mode 1.

## Contract (six units, `SPEC_READY`)

When the calling library reaches its site, it requests the unit through its
builder. The original `dmm.ko` grants one extent of the listed size, which is
the unit's allocation budget. As in E2779, the PA is first placement on the
VM's post-build state.

## Assumptions and limits

- **A message-equivalent replay** (as E2798). The libraries' code is not executed. The test checks each library's message fields and shows that the differing ones do not change the grant. That each library's send (synchronous, or `osal_snd_msg` followed by a receive) reaches `dmm.ko` like av-cam's is an assumption.
- **`allocNew`'s `+0xc`** is not identified. `+0xc` was shown not to matter for two other values; that it does not matter for this one is an assumption.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

`dmm-unit-0x1b2`, `0x23b`, `0x15b`, `0x205`, `0x243` and `0x28a` go from
`DECOMPILED` to `SPEC_READY`.

D2B goes from 71.36% to 71.77%. The overall maturity goes from 72.58% to 72.96%
(624 items: 82 LOCATED, 268 DECOMPILED, 274 SPEC_READY). That figure assumes
E2783–E2799 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The remaining library-cited units:
- `libInfraCacheMgr.so` `Canvas` (`0x82d0c`, `0x82d7e`);
- `libInfraMscServer.so` `UsbSyncAllocPhysBuffer` (`0x190800`);
- `libObj.so` table or `.rodata` entries (`0x8004092e`, `0x40a2e`, `0x220b2e`).
