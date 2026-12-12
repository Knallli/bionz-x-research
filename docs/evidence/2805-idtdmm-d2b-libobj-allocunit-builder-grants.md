# E2805 - libObj.so's own AllocUnitNew builder 0x9640c8: eight units granted (D2B)

2026-12-11. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E0883 and E0884 cite eight `DECOMPILED` units with `libObj.so` call sites to
`0x9640c8`. That function is not one of the libmprctrl `DmmAccess` entries that
[E2799](2799-idtdmm-d2b-libobj-libinframakescenario-dmmaccess-grants.md)
covered, or one of the imported builders that
[E2800](2800-idtdmm-d2b-userspace-own-builder-grants.md) covered. It is
libObj's own, local builder.

## Inputs

As in E2799 and E2800: ILCE-6400 2.00 `libObj.so` (read with
`tools.research.dmm_userspace_consumers.load_elf`) and the seven-binary VM.
Neither is committed.

## The builder `0x9640c8(this, unit, out)` (read in the code, checked by the test)

It allocates 0x18 bytes (`_Znwj`) and fills them:

| Offset | Value | Instruction |
| --- | --- | --- |
| `+0` | opcode 1 | `movs r3, #1; strh r3, [r5]` |
| `+4` | the unit (`r1`) | `str.w sl, [r5, #4]` |
| `+8` | 0 | `str.w sb, [r5, #8]` |
| `+0xc` | -1 | `str.w r8, [r5, #0xc]` |
| `+0x14` | 0 (halfword) | `strh.w sb, [r5, #0x14]` |
| `+0x16` | mode 1 | `strh r3, [r5, #0x16]` |

It then copies the message into an `osal_valloc_msg_wait` buffer and sends it
with `osal_snd_msg`. Both calls take the queue from the literal at `0x964350`,
which holds `0x0061003c`, `dmm.ko`'s queue. It then waits in `osal_rcv_msg_tmo`.

## The callers

Each caller passes the unit as a constant in `r1`:

| Unit | Call site | Where `r1` is set |
| --- | --- | --- |
| `0x1bb` | `0x9643cc` | `movw r1, #0x1bb` |
| `0x1ba` | `0x9643e0` | `mov.w r1, #0x1ba` |
| `0x23a` | `0x964f76` | `movw r1, #0x23a` |
| `0x2f9` | `0x964faa` | `movw r1, #0x2f9` |
| `0x22d` | `0x9644e8` | `movw r1, #0x22d` (`tbb` case 2) |
| `0x50b79` | `0x9644e8` | literal (`tbb` case 0, third argument 1) |
| `0x145` | `0x9644e8` | `movw r1, #0x145` (case 0, third argument 2) |
| `0x50b58` | `0x9644e8` | literal (case 0, any other third argument) |

`0x964410` first requests `0xe0b00`. When its fourth argument is 1, a `tbb` on
its second argument selects one more unit. Case 1 gives `0x50b3f`, case 3
`0x232` and case 4 `0x243`; those units are not part of this slice. The test
decodes the `tbb` table.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_lib_own_builder_grants._send` (E2800). av-cam `0x63a7d834` sends each unit, once as av-cam builds the message and once with libObj's fields (`+8`, `+0xc`, `+0x14`, `+0x16`) written into it just before the send. libObj's own code is not executed: this is a message-equivalent replay, as in E2798 and E2800.
- **Test:** `tests/test_idtdmm_d2b_libobj_allocunit_builder_grants.py` (new, 3 tests, about 7 s).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_libobj_allocunit_builder_grants -v
```

3 tests, OK. Run four times, all OK.

## Results

Both runs of each unit give status `0x8001` and the same single extent, with no
ORIL slot stub hits:

| Unit | Grant (PA, size) | E0884 budget |
| --- | --- | --- |
| `0x1ba` | `0x3E560000`, `0x4000` | |
| `0x1bb` | `0x3E564000`, `0x80` | |
| `0x23a` | `0x3E4C0000`, `0x10000` | |
| `0x2f9` | `0x1B9E6000`, `0x300000` | |
| `0x22d` | `0x3C000000`, `0x3FC000` | |
| `0x145` | `0x20192000`, `0x4` | 4 B |
| `0x50b58` | `0x1A000000`, `0x2E92800` | 48834560 B (`0x2E92800`) |
| `0x50b79` | `0x1A000000`, `0x2BF4000` | 46088192 B (`0x2BF4000`) |

The sizes match E0884's Unicorn budgets where it recorded them.

## Contract (8 units, `SPEC_READY`)

When libObj's builder `0x9640c8` is called with one of these units, it sends
AllocUnitNew in mode 1. The original `dmm.ko` grants one extent of the listed
size, which is the unit's allocation budget. As in E2779, the PA is first
placement on the VM's post-build state.

## Assumptions and limits

- **Message-equivalent replay.** libObj's code is not executed. The message's fields are written into av-cam's message just before the send, and the test shows that they do not change the grant.
- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement.
- **Which callers run** on a camera, and with which arguments at `0x964410`, is not shown.
- ILCE-6400 2.00 only.

## Shard effect (`D2B` only)

The 8 units go from `DECOMPILED` to `SPEC_READY`. D2B goes from 75.14% to
75.68%. The overall maturity goes from 76.17% to 76.68% (624 items: 82
LOCATED, 210 DECOMPILED, 332 SPEC_READY). That figure assumes E2783–E2804 are
merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **libObj's other DMM paths** for `0x164` (`0x83f4c0`) and `0x200` (`0x50d2e0`).
- **The descriptor tables** `0x63e29e68`, `0x64525f80` and `0x63ddf6xx`. They reach requests only through C++ virtual calls.
