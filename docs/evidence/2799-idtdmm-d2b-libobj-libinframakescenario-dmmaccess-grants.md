# E2799 - libObj.so and libInfraMakeScenario.so units requested through libmprctrl's DmmAccess: 18 units (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E0872](0872-dmm-d1a-idt-consumer-d2a-parsers-and-userspace-unit-census.md)
attributes 18 `DECOMPILED` D2B units to `DmmAccess::DmmAllocateAndOpen` or
`DmmAccess::DmmAllocate`, called from `libObj.so` or `libInfraMakeScenario.so`.
Neither library contains that code. Both import it from `libmprctrl.so`, whose
request builder E2798 checked. This record checks the import path and each call
site, then replays the request as the same message, as E2798 did.

## Inputs

As in E2779–E2798, plus ILCE-6400 2.00 `lib/libObj.so`,
`lib/libInfraMakeScenario.so` and `lib/libmprctrl.so` from the extracted
`nflasha15` tree (not committed). PLTs and exports are read with
`tools/research/dmm_userspace_consumers.load_elf`.

## The request path (read in the code, checked by the test)

- **`libmprctrl.so` exports** `DmmAccess::DmmAllocateAndOpen` (`0x20240`) and `DmmAccess::DmmAllocate` (`0x20298`). Each calls `DmmAccess::DmmAllocateNEWAndOpen_body` through PLT entry `0x11484`:
  - `DmmAllocateAndOpen`: `movs r2, #1; movs r1, #0; mov r3, r2`, so `(unit, 0, kind 1, mode 1)`;
  - `DmmAllocate`: `movs r1, #0; movs r2, #1; mov r3, r1`, so `(unit, 0, kind 1, mode 0)`.
- **The body** keeps the unit in `sl` and the mode in `r8`, and switches on the kind (`subs r3, r1, #1; cmp r3, #4; tbb`). The test reads the table: kind 1 goes to `0x1fdfa`. That case writes opcode 1 at `+0`, the unit at `+4`, -1 at `+0xc`, 0 at `+0x14` and the mode at `+0x16`. This is av-cam's synchronous AllocUnitNew message; the `+8` field does not change the grant (E2796).
- **Call sites.** At each site, `blx` goes to a PLT stub that resolves to the right import, and `r0` is set to the unit just before. That is a `movw`/`mov.w` immediate or a literal-pool word, and nothing in between writes `r0`.

| Library | Import | Units (site) |
| --- | --- | --- |
| `libObj.so` | `DmmAllocateAndOpen` (PLT `0xfd2a8`) | `0x8372f` (`0x9a3cf0`), `0x80d61` (`0x9ba70c`), `0x84d6d` (`0x9a3318`), `0x22f` (`0x9b9554`), `0x230` (`0x9b9564`), `0x231` (`0x9b9574`), `0x238` (`0x9b9dc8`), `0x239` (`0x9b9dd8`), `0x29c` (`0x9b9d34`), `0x2c8` (`0x9b9584`), `0x2d3` (`0x9b9de8`), `0x2f7` (`0x9bb6e2`), `0x31c` (`0x8bb510`) |
| `libObj.so` | `DmmAllocate` (PLT `0x1021cc`) | `0x80561` (`0xdee6b4`), `0x27f` (`0xdee7b4`), `0x29b` (`0x9b9cd8`) |
| `libInfraMakeScenario.so` | `DmmAllocateAndOpen` (PLT `0x1bce8`) | `0x31a` (`0x1e0e6`), `0x31b` (`0x1e2c8`) |

## Tools

- **Replay.** Mode-1 units use E2798's `_send`, which sends the message through av-cam `0x63a7d834`. Mode-0 units use E2795's `_replay` through av-cam `0x637034dc`, followed by Open with E2791's arguments. Each run uses a fresh VM and no replay contract. The libraries' own code is not executed.
- **Test:** `tests/test_idtdmm_d2b_libdmmaccess_caller_grants.py` (new, 3 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_libdmmaccess_caller_grants -v
```

3 tests, OK. Run three times, all OK.

## Results

| Unit | Grant (PA, size) |
| --- | --- |
| `0x8372f` | `0x3E380000`, `0x20000` |
| `0x80d61` | `0x1891C000`, `0x20000` |
| `0x84d6d` | `0x09930000`, `0x10000` |
| `0x22f` | `0x1A100000`, `0x3FC000` |
| `0x230` | `0x1A500000`, `0xC8000` |
| `0x231` | `0x1A600000`, `0xF000` |
| `0x238` | `0x146A4000`, `0x151000` |
| `0x239` | `0x1A000000`, `0x10000` |
| `0x29c` | `0x1B0DE000`, `0x8000` |
| `0x2c8` | `0x1A100000`, `0xFD2000` |
| `0x2d3` | `0x1A000000`, `0x800000` |
| `0x2f7` | `0x1B0E6000`, `0x300000` |
| `0x31c` | `0x1A500000`, `0x7D000` |
| `0x31a` | `0x1A000000`, `0x500000` |
| `0x31b` | `0x1A57D000`, `0xA00000` |
| `0x80561` | at Open: `0x3E000000`, `0x40000` |
| `0x27f` | at Open: `0x15EF9000`, `0x1000` |
| `0x29b` | at Open: `0x1B0D2000`, `0xC000` |

Each mode-1 reply has status `0x8001`, the requested unit and one extent. Each
mode-0 reply has a handle and no extent, and the Open returns one extent. There
are no ORIL slot stub hits.

## Contract (18 units, `SPEC_READY`)

When the calling library reaches its site, it requests the unit through
`libmprctrl.so`'s `DmmAccess` in the listed mode. The original `dmm.ko` grants,
or places at Open, one extent of the listed size, which is the unit's
allocation budget. As in E2779, the PA is first placement on the VM's
post-build state.

## Assumptions and limits

- **A message-equivalent replay** (as E2798). The libraries' code is not executed. That their send reaches `dmm.ko` the same way as av-cam's is an assumption.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. The mode-0 units also rely on E2791's declared Open arguments.
- **Path conditions** before each call site are not examined.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 18 units listed above go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 70.14% to 71.36%. The overall maturity goes from 71.43% to 72.58%
(624 items: 82 LOCATED, 274 DECOMPILED, 268 SPEC_READY). That figure assumes
E2783–E2798 are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The remaining E0872 library senders, each with its own request code:
- `libBizFw.so` `OBJAVBBCBASECLASS::DmmCh::allocNew` (`0x205`, `0x243`, `0x28a`);
- `libInfraFsys.so` `mcmn_dmm_alloc` (`0x15b`);
- `libupdaterufp.so` `udtr_alloc_dmm` (`0x1b2`);
- `libInfraDlnaControl.so` (`0x23b`);
- `libInfraCacheMgr.so` (`0x82d0c`, `0x82d7e`);
- `libInfraMscServer.so` (`0x190800`);
- `libObj.so` table entries (`0x8004092e`, `0x40a2e`, `0x220b2e`).
