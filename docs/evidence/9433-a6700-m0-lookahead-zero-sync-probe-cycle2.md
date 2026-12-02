# E9433 - ILCE-6700 M0 LOOKAHEAD PROBE cycle 2 (opt-in, never default, not a fidelity claim): replies only to senders decoded as waiting; `run_i` passes HDMI, beep `0x0329`/`0x032c`, the pin-manager `get_infra_pin` rows and reaches `await(4)` for the first time; next unanswered row is a DMM `alloc_core` for unit `0x00070817`

Date: 2026-12-02. Scope: one LOOKAHEAD PROBE cycle (static scan, C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. All replies are zero-status stand-ins, not CP replies. Follows E9429.

## 1. Static sender classification [O]

A Capstone scan of appFw (`e65fd595`, `.text`) takes every function that builds a `0x200d`/`0x2500`/`0x2001`/`0x1000` header with `mov`/`movk` immediates and calls a send primitive directly: `send_and_wait_cmp_i` `0x35ad058` (waits), `send_no_wait_i` `0x35ade48` and `send_no_wait_with_main_thread_i` `0x35acb20` (no wait), dataflow send `0x35ce2bc` and receive `0x35ce4e8`. 111 functions; it agrees with every hand-decoded sender (`0x0165`, `0x0327`, `0x0329`, `0x032c`, `0x033f` wait; `0x020b` `FUN_035b141c`, `0x0142`, `0x015a`, `0x0145`, `0x011b`, `0x0160`, `0x0150` no wait).

- ADF `0x200d` waiting cmds (74): `0x0110 0x0111 0x0119 0x011a 0x011e 0x011f 0x0120 0x0128 0x012e 0x0134 0x0138 0x013d 0x0140 0x0146 0x0147 0x0149 0x014c 0x014f 0x0152 0x0153 0x0156 0x015e 0x015f 0x0161..0x0166 0x0169 0x016a 0x016f..0x0172 0x0323..0x0331 0x0336..0x033a 0x033e 0x033f 0x0341..0x0347 0x0400..0x0402 0x0404..0x0406 0x0408 0x0409 0x0427 0x0428` (`0x0147`, `0x014c`, `0x0323`, `0x0337`, `0x033e` from functions with two cmd candidates, all waiting).
- ADF send-only (14): `0x0116 0x011b 0x0145 0x0150 0x0154 0x0155 0x0159 0x0429` (`send_no_wait_i`), `0x0118 0x0142 0x015a 0x0160 0x033b 0x0500` (main-thread variant).
- HDMI `0x2500`: every sender found waits (`0x0101`, `0x0102`, `0x0109`, `0x010a`, `0x0203`, `0x0225`).
- Dataflow `0x2001`: the only senders found (`0x020b`, `0x0116`) are send-only. Dataflow `0x1000`: `get_infra_pin`/`connect`/`disconnect` wait (E9429 section 1).
- Limit (H24): senders that build headers from memory or call through pointers are not found; their cmds stay UNKNOWN-FAMILY.

## 2. Model change (cycle 2, default off)

`a6700_cp_zsync_build` now: ADF replies only to the 74 waiting cmds (send-only list: no reply; anything else: `ADF-undecoded-sender`, UNKNOWN-FAMILY); dataflow `0x2001` `0x020b`/`0x0116`: no reply, other `0x2001` cmds UNKNOWN; dataflow `0x1000` cmds 0/1/2: reply (cmd 0 echoes the pin); UFP: no reply (only cmd 4 has a waiting sender and its own contract). Bounds [A] 64 per (dst, cmd), 2048 total, 256 keys. Binary `bins/g15-075d2921` (SHA-256 `075d29216b6bca0f8a81a67135c87e5eead816ac59d800ca1916f3ddfbb17010`), options `g15-opts.txt` (= `g14-opts.txt`), ladder `ap-g15` (one cold boot, reason: new binary), gates `e9429_gates.txt`.

## 3. Run `zs2-r1` [O]

Verdict `idle` at guest 182.73 s (runctl idle window, vCPU 0 WFI `0xffffff8008097988`), wall 58.1 s; last UART t = 168.43 s. No `Assertion`, no `SEQUENCE FATAL ERROR`, no `UIPC ERROR`. `MODEL_SYS_ERR` 0.

- Probe replies sent (24, all with full bytes in `model.log`): `0x020b` correctly **not** answered (`ZSYNC no reply ... decoded send-only`). ADF `0x92840747`: `0x032c` len 10 x9 (src `0x81cf61cf`, `0x81cf61d0`; args `07 01`, `07 02`, `07 03`, `07 08`, `07 07`, `07 09`, `05 04`, ...), `0x0329` len 40 x7 beyond the two E9426 stand-ins (64 zero bytes each). Dataflow `0x1000` cmd 0 `get_infra_pin` len 48 x8 to `0x905a0048`, `0x90590818` (x3), `0x91670464`, `0x909a015a` (x2), `0x9058003f` (56-byte replies echoing the pin; `GET_PIN` gate 8 hits, `CONNECT_PIN` 0 [O-neg]: the topology step found every pin already in the wanted state [I]).
- E9426 stand-ins ran as before (HDMI `0x010a`, `0x0101`, `0x0117` x5, `0x0327`, `0x0329` x2).
- Gates: `HDMI_DEF` 1, `HDMI_INIT` 1, `HDMI_0117` 5, `BEEP_0329` 9, `BEEP_032C` 9, `PINSTEP` 1, `PIN_TOPO` 1, **`AWAIT4_332dc28` 1 (first time)**; `AWAIT1`, `RUN_I_ret`, `SETVAL_call`, `PROMISE_SET`, `UIREADY`, `FUT_WAIT_ret`, `PPO_ret` 0 [O-neg]. Frame loop: `G8_redraw` 1, `L5`/`L6` 2 (unchanged; no second redraw).
- UNKNOWN-FAMILY rows: one, **`0x9061003c` len 40 src `0x81cf61cf`** (head 2 of the second lap), raw `20 00 00 00 17 08 07 00 00 00 00 00 ff ff ff ff 00 00 00 00 00 00 01 00 + 16 zero bytes` = DMM `alloc_core` (type `0x20`, unit `0x00070817`, tmo -1, tag 0, mode 1). The `cp-dmm-reply` contract matches only unit `0x63a`, so it was refused and ACKALL acked it without reply. Known family, no reply: UFP `0x912503d0` cmd 0 len 20 src `0x811d61cd` (all-zero body).
- **Next stop [I]:** one of the four `await` tasks of `run_i` waits for the DMM alloc reply (src `0x81cf61cf` is the task qid seen on the beep rows); nothing else was queued after it.
- Scanout: one draw, `fill16 op=0xe1 640x480`, all zero, sha256 `34c69899...3b3f` (transparent; nothing visible). LDEC jobs 0. GPE 2 doorbells, 1 draw.

## 4. Next cycle

Cycle 3 (E9434): zero-sync DMM family: `alloc_core` of any unit (byte shape as above) -> the decoded `0x8020` reply (`a6700_cp_dmm_build_reply` layout, unit echo, handle `0x8100 + k` [A], extent/size the model constants [A]); `icdt` `0x2a` resolve of those handles -> the `0x802a` reply.

## 5. Commands

```text
venv/bin/python <scratchpad>/sendscan.py artifacts/a6700-boot/analysis/usr_full/lib/appFw.so   # static scan (ad hoc, read-only)
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g15-075d2921/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g15.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs2-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g15 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g15-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR"
venv/bin/python -m unittest tests.test_a6700_run tests.test_a6700_runctl_run -q   # 60 OK
```

Observer-free (plugin gates only); not repeated (owner run-minimization order). The directory name `e9430-r1` was already used by another agent (QEMU 11.1.4 port), so this cycle's run is `zs2-r1`. The `ap-g15` overlay and the run overlay were deleted after the run (disk; receipts kept).
