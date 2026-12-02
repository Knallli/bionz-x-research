# E9434 - ILCE-6700 M0 LOOKAHEAD PROBE cycle 3 (opt-in, never default, not a fidelity claim): DMM `alloc_core` (unit `0x00070817`) and its `icdt` resolve answered; the await task frees the buffer with `free_core` (type `0x23`), which is the next unanswered row

Date: 2026-12-02. Scope: one LOOKAHEAD PROBE cycle (C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. All replies are stand-ins, not CP replies. Follows E9433.

## 1. Model change (default off)

`a6700_cp_zsync_build` gains two DMM rows (contract comment in the source):
- **DMM-ALLOC**: `0x9061003C` len `0x28` `{u16 0x20, u32 unit (any), u32 0, u32 tmo -1, u32 0, u16 tag 0, u16 mode 1}` (the byte-exact unit-`0x63a` `cp-dmm-reply` contract still runs first). `alloc_core` (`0x350d2d8`) waits -1 and reads s16 `+2`, handle `+0xc`, address `+0x18`, size `+0x20` (analysis contract section 4, E9216). Reply: the decoded dmm.ko `0x8020` layout, unit echo `+0x10`, handle `0x8100 + k` [A] (never `0x8001/0x8002`), extent `0x39F00000` / size `0x200000` (the model's existing [A] constants).
- **DMM-ICDT**: `{u16 0x2a, u32 +8 handle, rest 0}` for a handle this probe issued -> the `0x802a` reply of `a6700_cp_icdt_build_reply` with the same [A] extent.

Binary `bins/g16-e8d72f67` (SHA-256 `e8d72f67ea3e936e8b6897675ee03cc41d64ab1cf607611b33aca7df3c02fbd5`), options `g16-opts.txt` (= `g14-opts.txt`), ladder `ap-g16` (one cold boot, reason: new binary), gates `e9429_gates.txt`. Focused tests 60 OK.

## 2. Run `zs3-r1` [O]

Verdict `idle` at guest 182.73 s, wall 62.3 s; last UART t = 168.43 s; no assert, no `SEQUENCE FATAL ERROR`, no `UIPC ERROR`.

- Replies 1..24 as in E9433 (same order and bytes). New: **#25 DMM-ALLOC** to `0x81cf61cf`: `20 80 00 00 00 00 00 00 01 00 00 00 00 81 00 00 17 08 07 00 00 00 00 00 00 00 f0 39 00 00 00 00 00 00 20 00 00 00 00 00` (handle `0x8100`). **#26 DMM-ICDT** to `0x828261cd` (the icdt dynamic id): handle `0x8100` resolved to `0x39F00000`/`0x200000`. So the buffer was allocated and handed to `interchip_transfer_async` [I: the resolve is its first step].
- **UNKNOWN-FAMILY: `0x9061003c` len 40 src `0x81cf61cd`**, raw `23 00 00 00 00 00 00 00 00 81 00 00 00 00 00 00 00 00 00 00 cd 61 02 00 + 16 zero` = `free_core` (`FUN_0360d4e8`) of handle `0x8100`, mode 2 (close+free), tag = low 16 bits of the src [O]. It waits -1 and reads nothing from the reply [O, decompile]. Acked without reply.
- Then the 1 Hz `0x92b4086f` stream, the updater cmd 4 (contract, `{4, 0}`), and **UFP `0x912503d0` cmd 0 len 20 src `0x811d61ce`** (acked without reply; the cycle-3 rule said "sender not decoded").
- Gates unchanged from E9433: `AWAIT4` 1; `AWAIT1`, `RUN_I_ret`, `SETVAL_call`, `PPO_ret` 0; `G8_redraw` 1, `L5`/`L6` 2. Scanout: one all-zero draw, sha256 `34c69899...3b3f` (transparent). LDEC 0, GPE 1 draw.

## 3. Static decode for cycle 4 [O, appFw read-only]

- DMM helpers (all `0x9061003C` when bit 15/pool 1, len `0x28`): `0x23` `free_core` `FUN_0360d4e8` waits, reads nothing; `0x25` `close_core` `FUN_0360d900` waits, reads nothing; `0x24` `dmm_open` `FUN_0360d6c4` waits, reads s16 `+2`, `+0xc`, `+0x18`, `+0x20`; `0x21` `dmm_alloc_share` `FUN_0360dc74` same reads; `0x18` `dmm_get_unit_size` `FUN_0360de94` waits, reads s16 `+2`, u32 `+0x10`; `0x2b` `dmm_free_without_cmp` `FUN_0360dae0` is send-only.
- `libupdaterufp.so` (disassembly `gates17/dis`): every `osal_snd_msg(0x912503D0)` except the tail call at `0x1734` is followed by `osal_rcv_msg_tmo(qid, -1)`; cmd 0 (len 20, `0x1dc0`) checks reply `+0 == 0`, `+4` status in {0, 2, 3, 4} (mask `0x1d`), then reads the version bytes `+8..+0x11`; cmd 1 (len 12, `0x1850`) needs `+0 == 1` and `+4 == 0`. CP handler `0x3FCB60` echoes the request with `+4` status (E9429).

Cycle 4 (E9435) adds the DMM helpers (`0x2b` no reply); cycle 5 adds UFP replies.

## 4. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g16-e8d72f67/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g16.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs3-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g16 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g16-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR"
```

Observer-free; not repeated (owner run-minimization order). Overlays of `ap-g16` and `zs3-r1` deleted after the run (disk; receipts kept).
