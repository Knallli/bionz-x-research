# E2808 - Three user-space AllocUnitNew builders that E2771 missed: four units granted (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2771](2771-idtdmm-d2b-further-userspace-dmm-builders.md) listed user-space
functions that build AllocUnitNew. To check that list, I scanned every
ILCE-6400 2.00 library under `/lib` for code that loads `dmm.ko`'s queue word
`0x0061003c` with a PC-relative `ldr`. It found three exported builders that
E2771 did not list, with four `DECOMPILED` units. The scan ran from a scratch
script; the test checks each builder found.

## Inputs

As in E2800 and E2805: the ILCE-6400 2.00 libraries (read with
`tools.research.dmm_userspace_consumers.load_elf`) and the seven-binary VM.
Neither is committed.

## The builders (read in the code, checked by the test)

Each builder takes an `osal_valloc_msg_wait` buffer of 0x18 bytes on queue
`0x0061003c`. It reaches the stores below only when that call returned 0. It
fills the buffer:

| Offset | Value |
| --- | --- |
| `+0` | opcode 1 |
| `+4` | the unit (`r1`) |
| `+8` | 0 |
| `+0xc` | -1 |
| `+0x14` | 0 |
| `+0x16` | mode 1 |

It then sends the message with `osal_snd_msg` to `0x0061003c`.

| Library | Builder (export) | Unit kept in | `+0x14` |
| --- | --- | --- | --- |
| `libInfraMscServer.so` | `MassStorageServer::UsbSyncAllocPhysBuffer` (`0x76e8`) | `r8` | stored 0 |
| `libInfraRemote.so` | `usb_sync_alloc_phys_buffer` (`0xe900`) | `r6` | stored 0 |
| `libInfraCacheMgr.so` | `Canvas::AllocMemory` (`0x14f94`) | `r8` | `0x14928` is `memset(msg, 0, 0x18)` |

## Callers and units

| Unit | Library | Path |
| --- | --- | --- |
| `0x190800` | libInfraMscServer | Two call sites through the PLT (`0x6c14`, `0x6c92`) load it into `r1` from a literal. |
| `0x3a9` | libInfraRemote | `MrpwObjectManager::Init`: `movw r1, #0x3a9` before the call at `0xea92`. |
| `0x82d0c` | libInfraCacheMgr | `Canvas::CreateCanvas` (`0x153b4`) loads it when `[this+0x18]` is 0. |
| `0x82d7e` | libInfraCacheMgr | `Canvas::CreateCanvas` loads it when `[this+0x18]` is not 0. |

`Canvas::CreateCanvas` passes the unit (`r1 = sb`) to `Canvas::AllocCanvas`
(`0x15422`). That function keeps it in `r6` and passes it as `r1` to
`Canvas::AllocMemory` (`0x1528c`). E0876 had seen these two units in
`Canvas::GetCanvasInfo`, which only reports them.

## Tools

- **Replay:** E2800's `_send`. av-cam `0x63a7d834` sends each unit, once as av-cam builds the message and once with the libraries' fields written into it just before the send. The libraries' code is not executed.
- **Test:** `tests/test_idtdmm_d2b_missed_userspace_builder_grants.py` (new, 4 tests, about 4 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_missed_userspace_builder_grants -v
```

4 tests, OK. Run three times, all OK.

## Results

Both runs of each unit give status `0x8001` and the same single extent, with no
ORIL slot stub hits:

| Unit | Grant (PA, size) |
| --- | --- |
| `0x190800` | `0x1A000000`, `0x80000` |
| `0x3a9` | `0x16115000`, `0x200` |
| `0x82d0c` | `0x1A258000`, `0x400000` |
| `0x82d7e` | `0x1A658000`, `0x800000` |

## Contract (4 units, `SPEC_READY`)

When these builders are called with these units along the paths shown, the
original `dmm.ko` grants one extent of the listed size, which is the unit's
allocation budget. As in E2779, the PA is first placement on the VM's
post-build state.

## Assumptions and limits

- **Message-equivalent replay.** The libraries are not executed. The test shows that their fields do not change the grant.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **The scan covers literal loads only.** A builder that gets the queue another way would not be found.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 4 units go from `DECOMPILED` to `SPEC_READY`. D2B goes from 76.56% to
76.83%. The overall maturity goes from 77.52% to 77.77% (624 items: 82
LOCATED, 193 DECOMPILED, 349 SPEC_READY). That figure assumes E2783–E2807 are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

The scan also found DMM code in `libInfraMtpServer.so`
(`mtpw_objmgr_InitManager`), `libInfraHdmi.so` (`MemoryManagerHandler`) and
`libBizFw2.so` (`DmmCh`). Whether those build AllocUnitNew for `DECOMPILED`
units is not checked here.
