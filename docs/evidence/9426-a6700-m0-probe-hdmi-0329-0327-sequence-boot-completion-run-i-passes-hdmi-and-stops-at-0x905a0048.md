# E9426 - ILCE-6700 M0 PROBE (opt-in, never default, not a fidelity claim): zero-status stand-ins for HDMI `0x010a/0x0101/0x0117`, ADF `0x0329` and `0x0327` move `run_i` past the HDMI block; it stops at the next sync row `0x905a0048` (len 48) before `await(4)`, so `set_value` and `process_power_on` do not complete

Date: 2026-12-02. Scope: one labelled PROBE (C change, one incremental build, one ladder, ONE probe run, no rerun). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Plan source: E9420 sections 3-5 (and E9419). All stand-in replies fabricate a CP answer (status 0); they show how far the AP gets, not what the CP returns.

## 1. Answer (pass criteria of E9420 section 5)

| Criterion | Result |
| --- | --- |
| `HDMI_*` gates hit on `run_i`'s thread | **[O] yes.** `SB_RUN` (`sequence_boot::run`) `TPIDR_EL0 0x7f540e88d0`; `HDMI_DEF` (1), `HDMI_INIT` (1), `HDMI_0117` (5) all `TPIDR_EL0 0x7f540e88d0` (same thread). `ADF_GETFUNC` runs on `0x7f548e88d0`, `BEEP_0329` on `0x7f550e88d0` (own async threads). |
| The 4-task `await` returns | **[O-neg] no.** `AWAIT4_332dc28` 0 hits (signature misses 0), so `run_i` did not reach `await(c780, 8b84, c2bc, b1ec)`. |
| `run_i` returns / `set_value` | **[O-neg]** `RUN_I_ret`, `SETVAL_call`, `PROMISE_SET`, `UIREADY`, `AWAIT1`: 0 hits. |
| `FUT_WAIT` / `PPO_ret` | **[O]** `FUT_WAIT` 1 hit with `x30 = 0x7f6a388814` = module base `0x7f67540000` + ELF `0x2e48814` = **`boot_start_seq`'s call site**, so the waiting path is `boot_start_seq` (the second candidate of E9420 item 3 is excluded) [O, I for the rest]. `FUT_WAIT_ret` 0, `PPO_ret` 0 (the 8 `PPO_ret` signature misses are other pages). `PPO_029d6aa8` 1 hit (thread `0x7f674228d0`). `SB_RUN` ran at icount 588.75M, after `FUT_WAIT` at 534.40M [O]. |
| Second redraw | **[O-neg] no.** `G8_redraw` 1, `G8b/G8d/G8e` 1, `G8c` 10, `L5` 2, `L6` 2 (last frame-loop icount about 29.4M, as in E9419). |

## 2. What the probe replies did [O]

`model.log` (lines 397-442): every stand-in matched exactly and was published to the request's src queue; each reply is logged with its bytes.

- `0x0329` len 40 src `0x81cf61cf`: 12 zero bytes (1 reply). `0x0327` len 8 src `0x81cf61d1`: 28 zero bytes (1 reply).
- HDMI `0x909a015a` from run_i's qid `0x81cf61d0`: `0x010a` len 12 -> `00 25 0a 81 0c 00 01 00 00 00 00 00`; `0x0101` len 16 -> `00 25 01 81 ...`; `0x0117` len 12 x5 -> `00 25 17 81 ...` (acks 5/5; bound reached, none refused). The `0x0101` request header is `{0x2500, 0x0101, 0x0010, 1}` [O, disassembly of `FUN_035bb07c`], which the exact matcher uses.
- Order seen on the ring: `0x020b` (head 23, acked) , `0x0329`, `0x010a`, `0x0327`, `0x032c` len 10 src `0x81cf61cf` (ACKALL, no reply), `0x0101`, `0x0117` x5, then **`0x905a0048`**.

## 3. Next unanswered sync row (correctly decoded)

- **`0x905a0048` len 48 src `0x81cf61d0` (run_i's own thread qid)**, head 40, acked by ACKALL without reply (model.log 445-448) [O]. Raw first 32 bytes: `d0 61 cf 81 | a0 a0 a0 a0 | 01 00 30 00 | 18 00 00 00 | 30 00 00 00 | cf 01 00 00 | 00 10 00 00 | 18 00 02 00` (dataflow header: reply qid, `0xa0a0a0a0`, u16 1, total length `0x30`, `0x18`, length `0x30`, then `0x1cf`, `0x1000`, `0x00020018`). The `+26` rule of E9420 section 4 yields 0 here because `+24` is not the `0x2001` header; the cmd of this family is not yet decoded [U].
- Sender chain [O static, Ghidra appFw]: `FUN_035a7224` (`run_i` step after the 5 HDMI `0x0117` rows) = `FUN_03718384(0x23,6)`; `FUN_0366e680`; `FUN_03718444(0x23,6)`. `FUN_0366e680` takes a mutex (`DAT_146b00c0`) and, from the state struct (`param_1[1]` and others), picks one of about 15 tables (`DAT_146b....`) and calls `FUN_0366dfd0`, the dataflow sender [I that it sends `0x905a0048`: the src qid and the position after the 5 `0x0117` rows match; no gate on `FUN_0366dfd0`]. That the thread waits for a reply is [I] (src is its own qid, no later gate hit on its thread, `AWAIT4` not reached).
- Other rows acked without reply, **candidates for further blocking [U]**: `0x92840747` cmd `0x032c` len 10 src `0x81cf61cf` (the beep thread; E9420 listed a further CP call after `0x0329`, `FUN_03595444`), `0x9059000e` cmd `0x020b` len 40 src `0x81cf61cf`, `0x912503d0` len 20 (all-zero-ish) src `0x811d61cd`. After head 43 only the periodic `0x92b4086f` len 1504 stream arrives (as in E9419).

## 4. Scanout, LDEC, GPE, errors [O]

- Scanout: `a6700-gpe0: CMF doorbell <- 0x1` twice, **one draw**: `draw #1 fill16 op=0xe1 640x480 dst=0x38fb4100` (guest 27.48 s). `summary`: `draws_logged 1`, `clear true`, `nonzero_pixels 0`, `all_zero true`, `uniform true`, sha256 `34c69899...fa3b3f` (identical to E9418/E9419). The PNG (`scanout/surf0-...-rgba4444.png`, 640x480, 1271 bytes) is a fully transparent black frame; nothing visible; no non-clear draw, no content frame.
- LDEC: device present (`ldec=on`), **0 LDEC jobs** (no `a6700-ldec` log line) [O-neg]: the UI atlas decode is not reached, as the frame loop does not redraw.
- GPE: 3 `a6700-gpe0` lines (2 doorbells, 1 draw).
- `SEQUENCE FATAL ERROR`: 0 in `uart0.log` and `model.log` [O-neg]. UART shows only two `[UDTR_MEDIA]` blocks (`/nondev/rm2`).
- Final stop: runctl verdict `budget` at guest 117.42 s (90 s budget after the 27.42 s rung), vCPU 0 idle WFI (`pc 0xffffff8008097988`), wall 64.9 s, `peer heartbeat` every 5 virtual s, `refused 0` at the heartbeats shown.

## 5. Tool and model changes (all default off)

`emulators/qemu-a6700/hw/arm/sony-a6700.c` (local edits only; M6a edits the link code in the same tree and `sony-a6700-cp.c` was mid-edit during the first link, which failed on an undefined `cp_peer_pull_try` and succeeded on the immediate retry once their definition landed; the built binary contains whatever the other agents had in the tree at that moment):

- `cp-hdmi-probe-zero` (`0x909A015A` cmd `0x010a` len 12, `0x0101` len 16, `0x0117` len 12; exact `u16 0x2500`, header length field == row length, `u16 1`), `cp-adf-probe-0329-zero` (`0d 20 29 03 28 00 01 80`, len 40 -> 12 zero bytes), `cp-adf-probe-0327-zero` (`0d 20 27 03 08 00 01 80`, len 8 -> 28 zero bytes). All need `cp-adf-status-reply=on`, stage 3; bound [A] 2 replies per kind, 5 for `0x0117`; reply src qid = request dst, reply dst = request src. One new action `A6700_CP_ACT_PROBEZ`; contracts run before ACKALL, so these rows are no longer tagged "SYNC row acked without reply". Every reply is logged (`PROBEZ ack ...` and `replied E9426 PROBE ... bytes:`).
- ACKALL probe-log `cmd` decode per E9420 section 4: u16 at `+2` for `0x200d`/`0x2500`; u16 at `+26` for `u32 +4 == 0xa0a0a0a0` with `>= 28` bytes; u32 at `+0` for dst `0x912503d0`; raw dump widened from 24 to 32 bytes. Result in this run: `0x909a015a` rows now print their cmd; `0x9059000e` prints `0x020b`; the `0x905a0048` row prints `0` (different header, section 3).
- Flag-off byte identity: by construction (the helper returns false when the three flags are off; the enum value is appended before `VDFTC`, which shifts later enum numbers only inside this unit). No flag-off diff run [U].

## 6. Snapshot decision

- The preferred route (load the g12 `first-screen-G7b` rung, set the new flags after load) is **not valid**: the ladder identity contains the QEMU binary SHA-256 and the machine-option list, both changed. The identity check was left strict; no relaxation was made.
- First ladder `ap-g13` (opts `g13-opts.txt` = g12 + the three flags) was built (boot-uart 40.8 s, appfw-G1 254 s, G7b 36 s wall). It was then found that `ldec=on` creates a sysbus device at machine init and so must be in the ladder, so a second ladder `ap-g13l` (opts `g13l-opts.txt` = g13 + `ldec=on`) was built (27 s, 169 s, 38 s). **Two cold boots instead of the one requested; `ap-g13` is unused.** Both reached the same guest times (27.42 s at G7b).

## 7. Identities and commands

QEMU `~/qemu-a6700-build/bins/g13-095c1dd1/qemu-system-aarch64` SHA-256 `095c1dd1246d819c8ff68364e193124099bbbc5d1c6dcd68f0a1b953aeeb5626` (incremental, existing `rc3` tree). Plugin `artifacts/a6700-boot/plugins/g13-095c1dd1/libpc_gate_trace.dylib` `1b68eb47...72d4` (unchanged source). Options `g13l-opts.txt` (SHA-256 `4e4b41d9...ea9b`), gates `gates/e9426_gates.txt` (`6c9b07dd...2255`; 22 E9419 frame-loop gates plus the 16 gates of E9420 section 5, each with `tkey`, `FUT_WAIT` with `regs=x0,x30`). appFw `e65fd595...`. Runs: `artifacts/a6700-boot/e9426-r1` (probe), ladder logs `artifacts/a6700-boot/e9426/`.

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g13-095c1dd1/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g13l.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/e9426-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g13l --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g13l-opts.txt)" --gates artifacts/a6700-boot/gates/e9426_gates.txt --scanout --scanout-png --budget 90 --log-level summary --max-wall 3600
venv/bin/python -m unittest tests.test_a6700_run tests.test_a6700_runctl_run -q   # 60 OK
```

Observer-free: plugin gates only (no gdbstub, no stepping). The QEMU process was ended by the runner; `ps` shows no QEMU of this run.

## 8. Limits and next boundary

- **PROBE, not repeated (owner run-minimization order):** no flag-off control, no second seed. Stop claims are from one observer-free run; "waits for a reply" for `0x905a0048` is [I].
- Zero replies for `0x0329`/`0x0327`/HDMI are fabricated; the AP accepted them without a fatal error (status 0 read as success) but the real CP values are [U].
- Next: decode `FUN_0366dfd0` (sender, cmd/reply contract of `0x905a0048` len 48, reply length) and decide a reply; gate `FUN_0366dfd0`, `FUN_035a7224` and `FUN_03595444` (the `0x032c` row) with `tkey` to see which thread waits; then `AWAIT4`, `RUN_I_ret`, `SETVAL_call`, `PPO_ret` and a second redraw remain the pass criteria.
