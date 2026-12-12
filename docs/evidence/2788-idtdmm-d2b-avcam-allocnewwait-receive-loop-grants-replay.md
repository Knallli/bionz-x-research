# E2788 - av-cam AllocNewWait requests serviced by dmm.ko's own receive loop: 11 units granted (D2B)

2026-12-10. Offline static checks and Unicorn replays for shard `D2B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access.

E2779–E2787 replayed units that av-cam requests through AllocNew
(`0x63940284`), which calls `dmm.ko` synchronously. About 50 `DECOMPILED` D2B
units are requested another way:

- through the context wrapper `0x638e7830(ctx, unit, mode, out)`;
- which calls `0x63d3681a(unit, 0, mode, -1, out)`;
- which calls AllocNewWait `0x63940dc8`.

AllocNewWait sends its request to `dmm.ko`'s UIPC queue `0x0061003c` and then
waits for the reply. On the 7-binary VM, nothing runs `dmm.ko`'s receive
thread, so the call returns -3. E2787 recorded this as a boundary.

This record adds one declared, opt-in replay contract that runs that thread. It
replays the units whose call sites fix the unit and mode 1. Eleven units become
`SPEC_READY`.

## Inputs

As in E2779–E2787: ILCE-6400 2.00 `av-cam.bin` (`90d515cf…`), `dmm.ko`
(`c5cb6257…`), `DmmConfig.bin` (`3e68b4f4…`) and the rest of the 7-binary VM's
inputs. The local `avcam_map.sqlite` index (not committed) gave the function
extents.

## The path (read in the code, checked by the test)

- **`0x638e7830`** leaves early if its context already holds 10 handles. Otherwise it calls `0x63d3681a` with `r0` = unit, `r1` = 0, `r2` = the mode (unchanged), `r3` = -1 and `[sp]` = out. On success it records the handle and mode 2 in the context and increments the context's count. The only write to `r2` before the call is on the "context full" path, which logs and returns.
- **`0x63d3681a`** passes the mode on in `r2` and adds `[sp, #4]` = 5, then calls `0x63940dc8`.
- **`0x63940dc8`** (AllocNewWait) builds a message with the unit at `+4` and the mode at `+0x16`. It loads queue id `0x0061003c`, sends with `0x63cd3b8a` (a tail call to ORIL `0x635dd3e8`), then receives with `0x63cd3b98` (a tail call to ORIL `0x635dd43c`, timeout -1). Mode 1 requires at least one extent in the reply.
- **`dmm.ko`'s `dmm_ctrl_Main`** calls `dmm_uipc_RcvMsg` (relocation at `.text+0x702c`). If there is no message, it receives again (`bne #0x700c`). Otherwise it dispatches through `.text+0x6b20` and loops.

## The contract (`DMM_RECEIVE_LOOP`, declared, opt-in)

The contract applies only when ORIL `0x635dd43c` is entered with the return
address `0x63940e58`, which is AllocNewWait's own reply receive. The replay
then does the following:

1. It saves the CPU context.
2. It runs `dmm.ko`'s original `dmm_ctrl_Main` in ARM state, with SP in the harness thread block `0x01F02000`. That block is an existing 8 KiB block of the harness's thread area; its `thread_info.task` is the same VM task as every other call, including `dmm_module_InitModule`. The test checks that the task word is equal.
3. It stops when `dmm_ctrl_Main` enters `dmm_uipc_RcvMsg` for the second time, that is, when it is back waiting for its next message.
4. It restores av-cam's context, and av-cam's receive then runs normally.

The harness writes no reply, handle or grant. `dmm.ko` receives the request,
runs `dmm_ctrl_AllocUnitNewHdlr` and sends the reply itself. The only new
memory mapping is a 4 KiB page at `0x40000000`, in an unmapped gap of the VM,
used only as the return address. In real firmware this would be a scheduler
switching to `dmm.ko`'s thread. The contract models one such switch, at the one
place av-cam waits.

## Tools

- **Replay:** `tests/test_idtdmm_d2b_avcam_allocnewwait_grants._replay`, a fresh VM per run. For `0x638e7830` units it calls the wrapper on a zeroed scratch context with mode 1. `0x26f` is called directly through `0x63d3681a` with its site arguments. Run-time extent chains are read as in E2783.
- **Checks:** the entry scan of E2780 and the writer check of E2785, per site.
- **Test:** `tests/test_idtdmm_d2b_avcam_allocnewwait_grants.py` (new, 7 tests).

## Commands and results

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_idtdmm_d2b_avcam_allocnewwait_grants -v
```

7 tests, OK, in about 10 s for 16 VMs. Run three times, all OK.

## Controls

| Run | Result |
| --- | --- |
| `0x26f` without the contract | returns -3, `dmm_ctrl_AllocUnitNewHdlr` is not reached, and the kernel import `schedule` is reached (av-cam blocks) |
| `0x2b4` | `0x10B3C580`, `0xC00000`: **equal to its live QEMU `/proc/udm/dmm_units` row** (E0878: pa `0x10b3c580`, sz `0xc00000`). Chain `0x3c2` → root `0x1d` |
| `0xe0b00` | `0x1096C700`, `0x1000`. The size equals its live QEMU row (E0878: sz `0x1000`); the PA differs (live `0x10971700`), as first placement on a different state can |
| `0x195` (config `R0=0`) | `dmm.ko` queues the request (`dmm_ctrl_CmdEnqueue`, `hwtimer_mod_timer`) and sends no grant. av-cam's wait returns -3. Same rule-0 limit as E2787's `0x166` |

In every serviced run, `dmm_ctrl_Main` runs once, `dmm_uipc_RcvMsg` is entered
twice and the run stops at `dmm_uipc_RcvMsg`. There are no ORIL slot stub hits,
and the spin-lock calls are balanced.

## Sites and grants

Every site block sets the unit and mode 1 directly before the call. No branch
lands inside the block, and the last write to each argument register is the
listed setter. `ldr` sites load the unit's literal word.

| Unit | Sites (owner: block → call) | Grant (PA, size) | Run-time chain |
| --- | --- | --- | --- |
| `0x121` | `0x635cd450`: `0x635cd49a` → `0x635cd4aa` | `0x1A000000`, `0x4800000` | `0x15f` → root `0x2f` |
| `0x12e` | `0x635cd450`: `0x635cd548` → `0x635cd550` | `0x1B295000`, `0x300000` | `0x16c` → root `0x2f` |
| `0x1c3` | `0x638c6b18`: `0x638c6c20` → `0x638c6c28`; `0x638ddd40`: `0x638dddf0` → `0x638dddf8`; `0x638dde58`: `0x638dde70` → `0x638dde7a` | `0x12306000`, `0x18000` | `0x20d` → `0x2af` → root `0x1d` |
| `0x173617` | `0x638c81d0`: `0x638c8254` → `0x638c825a`; `0x638d5a54`: `0x638d5e0a` → `0x638d5e10`; `0x638d6248`: `0x638d626e` → `0x638d6274` | `0x13C9E000`, `0x400` | `0x57` → `0x2b1` → root `0x1d` |
| `0x170417` | `0x638d1da0`: `0x638d1dee` → `0x638d1df4` | `0x121A9A00`, `0xAE2E0` | `0x54` → root `0x1d` |
| `0x30700` | `0x638cf534`: `0x638cf56a` → `0x638cf570` | `0x167C5200`, `0xCB700` | `0x60` → root `0x4ec` |
| `0x17d` | `0x638d40d0`: four blocks ending `0x638d4142`, `0x638d4174`, `0x638d419a`, `0x638d41be` | `0x17C00000`, `0x2F000` | `0x1bb` → root `0x4ec` |
| `0x1e5` | `0x638d83e8`: `0x638d8434` → `0x638d843c` | `0x11E0D000`, `0x15800` | `0x23c` → root `0x1d` |
| `0x1e6` | `0x638d83e8`: `0x638d845e` → `0x638d8466` | `0x11E22800`, `0x6400` | `0x23d` → root `0x1d` |
| `0x173762` | `0x638ddd40`: `0x638ddd4e` → `0x638ddd54` | `0x12A56000`, `0xC000` | `0x4e` → `0x2b0` → root `0x1d` |
| `0x26f` | `0x638aea84`: `0x638aeabe` → `0x638aeacc`, `0x638aeada` → `0x638aeae8` (direct to `0x63d3681a`) | `0x17D4B000`, `0x20BF80` | `0x329` → root `0x4ec` |

In each run, the call returns 0. The reply has status `0x8001`, kind `0x55`,
handle `0x0403` and one extent. `dmm.ko` sends one reply and queues nothing.
There are no log calls, and only declared harness imports are reached
(E2784's set plus `_find_first_zero_bit_le`). For the `0x638e7830` units, the
context records handle `0x0403` with mode 2 and a count of 1.

`0x12e`'s grant equals E2782's AllocNew replay of the same unit. This replay
uses the path av-cam actually takes.

## Contract (eleven units, `SPEC_READY`)

When the listed owner reaches the site, it requests the unit in mode 1 through
`0x638e7830` (`0x26f`: through `0x63d3681a`). Serviced by `dmm.ko`'s own receive
loop, the original `dmm.ko` grants one extent of the listed size, which is the
unit's allocation budget. As in E2779, the PA is first placement on the VM's
post-build state.

## Assumptions and limits

- **Replay, not live rows.** E0886 asked for live QEMU for D2B, so promoting by replay is a reviewer judgement. Here the replay also depends on the declared `DMM_RECEIVE_LOOP` contract. The `0x2b4` control equals a live row in PA and size, which supports the contract but does not replace live verification.
- **One switch, one thread.** The contract runs `dmm.ko`'s loop once, on the VM's single task, with no other thread competing. Timers never fire, and requests that `dmm.ko` queues (`0x195`) are never retried.
- **The context is scratch.** The context-full branch is not taken because the scratch context has a count of 0.
- **Path conditions not shown to occur.** The test does not show that each owner reaches its site on a camera.
- **Linear disassembly** of each function. Function extents come from the local index.
- ILCE-6400 2.00 only.

## Left out

- **Mode 0 sites** (for example `0x50b0b`, `0x50b0c`, `0x170d0b`, `0x170d0c`, `0x29a`, `0x2a8`, `0x2a9`, `0x2aa`, `0x2ab`, `0x23d`, `0x131`, `0x1e0`, `0x50b2e`, `0x22b`). These get a handle with no extent, like E2784's `0x14b`, so no budget is shown.
- **Sites whose unit or mode is a register** (for example `0x2ad`, `0x30700`'s other sites, `0x130` and `0x173617` at `0x638c6fd6`).
- **`0x195` and `0x167`**, which are queued under rule 0.

## Shard effect (`D2B` only)

`dmm-unit-0x121`, `0x12e`, `0x1c3`, `0x173617`, `0x170417`, `0x30700`, `0x17d`,
`0x1e5`, `0x1e6`, `0x173762` and `0x26f` go from `DECOMPILED` to `SPEC_READY`.
`dmm-unit-0x195` stays `DECOMPILED`, with the queuing added to its note.

D2B goes from 61.22% to 61.97%. The overall maturity goes from 62.96% to 63.67%
(624 items: 82 LOCATED, 413 DECOMPILED, 129 SPEC_READY). That figure assumes E2783–E2787 (#1360, #1368, #1369, #1371, #1385)
are merged first.

## Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged.

## Next boundary

- **Register-argument sites** of `0x638e7830` and `0x63d3681a`, by tracing the unit or mode in each owner.
- **Mode 0.** What later call attaches memory to a mode-0 handle.
- **`0x639411e8`** (behind `0x63d368e8`, unit `0x320`), which uses the same queue and could use the same contract.
