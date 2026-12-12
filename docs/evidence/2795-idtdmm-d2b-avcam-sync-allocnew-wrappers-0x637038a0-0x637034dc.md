# E2795 - Two more synchronous AllocUnitNew wrappers (0x637038a0, 0x637034dc): 7 units, control equals its live row (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

[E2794](2794-idtdmm-d2b-avcam-sync-allocnew-wrapper-grants-replay.md) replayed
two av-cam wrappers that build an AllocUnitNew message and send it with the
synchronous ORIL call `0x635dd404`. This record surveys every synchronous send
to `dmm.ko`'s queue and replays two more AllocUnitNew wrappers.

## Inputs

As in E2779–E2794. The local `avcam_map.sqlite` index (not committed) gave the
function extents.

## Survey (scratch scan, not part of the test)

`0x635dd404` has 328 direct call sites in av-cam. In 49 functions, the call
uses queue `0x0061003c`. Their opcode, taken from the first immediate stored at
message `+0`, groups them as follows. Opcode names come from `dmm.ko`'s dispatch
table (E2791).

| Opcode | Functions |
| --- | --- |
| 1 AllocUnitNew | `0x636da348`, `0x636dabc8`, `0x637034dc`, `0x637038a0`, `0x6373380c`, `0x63733a54`, `0x639e6668`, `0x639f9190`, `0x63a197cc`, `0x63a7d558`, `0x63a7d834` |
| 2 Share | `0x637037e0`, `0x63733994`, `0x637339e8`, `0x63a7d758`, `0x63a7d7b8` |
| 4 Free | `0x636da04c`, `0x636dac78`, `0x636f0830`, `0x636f089c`, `0x639f904c`, `0x63a1984c` |
| 5 Open | `0x637035a4`, `0x63703714`, `0x6373387c`, `0x63733938`, `0x63a7d5d8`, `0x63a7d6b0` |
| 6 Close | `0x63703674`, `0x637338f4`, `0x63a7d660` |
| `0xc` Rendezvous | `0x63733ac8` |
| `0xd` FreeRendezvous | `0x63703980`, `0x63733b70`, `0x63733cac`, `0x63a7d8b4`, `0x63a7da44` |
| not found by this rule | `0x638bc594`, `0x638bc600`, `0x638bc648`, `0x638bc6a0`, `0x63a047c8` |

E2794 covered `0x63a7d834` and `0x63733a54`. This record covers `0x637038a0`
and `0x637034dc`.

## The wrappers (read in the code, checked by the test)

- **`0x637038a0(unit, r1, out, r3)`.** It writes opcode 1 at `+0`, the unit at `+4`, `r1` at `+8`, -1 at `+0xc` and the mode `r3 | 1` at `+0x16`, then sends to queue `0x0061003c` with `0x635dd404`. Before and after the send, it calls through an object that `0x637303a8` returns. On the VM that runs without error.
- **`0x637034dc(unit, r1, out)`.** It writes the same fields, but mode 0. As in E2791, the memory is placed when the handle is opened.

The test checks the stores and that the queue words are literal-pool words
holding `0x0061003c`.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_more_grants._replay`, one fresh VM per unit. Mode-0 units are then opened with `Open 0x63940978(handle, 0, 0xffffffff, out, 5)`, E2791's declared arguments. No replay contract is needed for these sends (E2794).
- **Test:** `tests/test_idtdmm_d2b_avcam_sync_allocnew_more_grants.py` (new, 5 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_sync_allocnew_more_grants -v
```

5 tests, OK. Run three times, all OK.

## Control

`0xe1700` through `0x637038a0` (with `r1 = r3 = 0`) replays to PA
`0x1096B700` and `0x100` B. That **equals its live QEMU `/proc/udm/dmm_units`
row** (E0878).

## Sites and results

At each site:
- the unit is set in `r0` (`movw`/`mov.w`, or a literal-pool word) and `r1` by `movs r1, #0`, or `mov.w r1, #-0x1010102` for `0x50b3f`;
- for `0x637038a0`, `r3` is set by `mov r3, r1`, so the mode is 1;
- no branch lands inside the block, and the last writes to the argument registers are those setters.

The local index puts a function start at `0x6370a0a2`. The code that sets
`0x184` begins two instructions earlier, at `0x6370a09c`, and the test reads it
from there.

| Unit | Wrapper, site(s) | Mode | Grant (PA, size) |
| --- | --- | --- | --- |
| `0x184` | `0x637038a0`: `0x6370a0aa` | 1 | `0x1B258000`, `0x3DE000` |
| `0x2d6` | `0x637038a0`: `0x6370ebec` | 1 | `0x0A6A4000`, `0x1FA400` |
| `0x2e2` | `0x637038a0`: `0x6370ec48` | 1 | `0x0A15E000`, `0x1C2000` |
| `0x141716` | `0x637038a0`: `0x6372b6d6` | 1 | `0x10993300`, `0x84` |
| `0x1e1` | `0x637038a0`: `0x6372deb4` | 1 | `0x10B1B6C0`, `0x240` |
| `0x240b2e` | `0x637034dc`: `0x6372f46c`, `0x6372f514`, `0x6372f5ba` | 0, then Open | `0x14E90000`, `0x96000` |
| `0x50b3f` | `0x637034dc`: `0x636ff2d8` | 0, then Open | `0x3C000000`, `0x3FC000` |

- **Mode-1 units:** each call returns 0 with handle `0x0403` and one extent. The VM serves it through `dmm_uipc_SyncRcvMsg`, and `dmm_ctrl_Main` is not entered.
- **Mode-0 units:** the allocation returns a handle with no extent. The Open runs `dmm_ctrl_OpenUnitHdlr` and returns status `0x8005` with one extent.
- No run hits an ORIL slot stub.
- `0x240b2e` opens at `0x14E90000` with `0x96000` B, as E2791's `0x50b2e` did. That is the address D1B records for VPH channel 51: a lead only.

## Contract (seven units, `SPEC_READY`)

When the owner reaches its site, it requests the unit through the wrapper. The
original `dmm.ko` grants (mode 1) or, at Open, places (mode 0) one extent of
the listed size, which is the unit's allocation budget. As in E2779, the PA is
first placement on the VM's post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. The mode-0 units also rely on E2791's declared Open arguments.
- **The `+8` field** (`r1`) is 0 or `0xfefefefe` at the promoted sites; its meaning is not shown.
- **Linear disassembly**, function extents from the local index, with the one correction above. ILCE-6400 2.00 only.

## Left out

Sites whose `r1` or unit is a register: `0xe2c51`, `0x299`, `0x50b3f`'s other
forms, `0x60b0d` (`0x6373380c`), `0x274` (`0x63a7d558`) and `0x2f8`. The other
AllocUnitNew wrappers in the survey are also left out: `0x636da348`,
`0x636dabc8`, `0x639e6668`, `0x639f9190` and `0x63a197cc`.

## Shard effect (`D2B` only)

`dmm-unit-0x184`, `0x2d6`, `0x2e2`, `0x141716`, `0x1e1`, `0x240b2e` and
`0x50b3f` go from `DECOMPILED` to `SPEC_READY`.

D2B goes from 65.48% to 65.95%. The overall maturity goes from 67.00% to 67.45%
(624 items: 82 LOCATED, 354 DECOMPILED, 188 SPEC_READY). That figure assumes
E2783–E2794 (#1360 … #1404 and the E2794 PR) are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **The remaining opcode-1 wrappers** and the register-argument sites listed above.
- **The opcode-2 (Share) and opcode-5 (Open) senders' callers**, to tie each mode-0 handle to the Open that places it.
