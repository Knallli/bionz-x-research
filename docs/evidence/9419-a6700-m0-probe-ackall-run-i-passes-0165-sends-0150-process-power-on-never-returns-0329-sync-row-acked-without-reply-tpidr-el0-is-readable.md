# E9419 - ILCE-6700 M0 PROBE (lookahead, opt-in, not a contract or fidelity claim): `cp-seq-probe-ackall` acks every uncontracted async row as send-only; `run_i` passes `0x0165` and sends `0x0150`, `process_power_on` never returns, the frame loop is unchanged

Date: 2026-12-02. Scope: one labelled PROBE (one ladder build, one probe run, no rerun). Question (E9418): with head-of-line blocking removed, how far does the AP get, who owns the model lock, does `process_power_on` return, does the frame loop move?

## 1. Answer

1. **[O] Ring and acked rows.** The CP ring head moved 29 -> 32 (E9418 rows) and then through five generic ACKALL rows (probe log line `ACKALL PROBE`, model.log 395-427): head 32 `0x9059000e` len 40 src `0x81cf61cd`; head 36 `0x92840747` cmd `0x0329` len 40 src `0x81cf61d0` (**SYNC row acked without reply**); head 38 `0x909a015a` len 12 src `0x81cf61cd` (bytes `00 25 0a 01 0c 00 01 00 ...`, cmd word `0x010a`); head 40 `0x92840747` cmd `0x0327` len 8 src `0x81cf61d1`; head 43 `0x912503d0` len 20 src `0x811d61ce` (all zero payload). Each was hit once (no AP retry [O]). Between them the existing contracts handled `0x0165` (head 35, zero-status stand-in reply), `0x0150` (head 37, so10-vdf ack), `0x9101085c` len 8 and `0x912503d0` len 8 cmd 4. After head 43 only the periodic `0x92b4086f` len 1504 stream arrives (about one row per virtual second, ring head wrapped 61 -> 0 at virtual 110 s, head 11 at the end; 259 acks total, `refused 0`).
2. **[O] `run_i` passes `0x0165` and sends `0x0150`.** Gates `RUN_I_0332dfa4` seq 43,834, `S_0165_3330510` seq 47,835, `S_0150_33305a0` seq 48,359 (all hit once; E9418: `S_0150` 0 hits). Thread key of `run_i`, `S_0165`, `S_0150`: `TPIDR_EL0 = 0x7f5914d8d0` (all three). No later row from `run_i` is visible after head 43 [O-neg for the ring; `run_i` has no return gate, so whether it finished is [U]].
3. **[O] Thread key.** The plugin register list on this build exposes `TPIDR_EL0` (upper case; E9418 asked for lower case `tpidr_el0` and wrongly concluded it was unreadable), plus `TPIDR_EL1`, `TPIDRRO_EL0`, `TPIDR_EL2`, `TPIDR_EL3`, and `sp`. New plugin suffix `tkey` logs them.
4. **[O] Owner field (`DAT_139bf6e8`, ELF `0x138bf6e8`).** The deref holds `TPIDR_EL0 - 0x6f0` of a thread while it owns the lock, and 0 when no thread owns it ([I] meaning, [O] the 8-byte values at all 64 wait hits match this form). At the dumped `condition_variable::wait` hits (`0x186b450` is the PLT thunk `wait(unique_lock*)` [O, Ghidra]) the owner was `0x7f6c4878d0` (hits 4-20), then at **hit 21 (icount 534,717,470) the `process_power_on` thread `TPIDR_EL0 0x7f6c4878d0` (also the thread of PPO entry, seq 924, x0 `0x7f75159cf0`) waits while the owner is `0x7f5814d8d0`**; hits 22-23 show owner `0x7f5914d8d0` = **`run_i`'s thread**. Owner is therefore **not one thread**: it moves through `0x7f5814d8d0`, `0x7f5914d8d0`, `0x7f5294d8d0`, `0x7f6a8cd8d0`, `0x7f5b14d8d0`, `0x7f5a14d8d0`, and is 0 (free) at wait hits 27-53 and 63-67 (last at wall 61.06 s, icount 1.91G). **The lock is free at the end, so a permanently held model lock does not explain the stop** (this weakens E9415's inference; [I]). The PPO thread's wait is a condition-variable wait that no notify ended [I].
5. **[O] `process_power_on` does not return.** New return gate `PPO_ret_029d79f4` (ELF `0x28d79f4`, after the `bl` at Ghidra `0x029d79f0` in `FUN_029d79cc`): 0 hits (8 signature misses from other pages with the same low 12 bits), 117 s guest. `PPO` entry hit once.
6. **[O] Frame loop unchanged.** `L5_mode` 3, `L6_tail` 3, `L1/L3` 3, last icount about 39.6M; `G8_redraw` 1, `G8b` 1, `G8d` 1, `G8e` 1, `G8c` 10; `X_027cde0c` 2. No second redraw.
7. **[O] Scanout / GPE.** `a6700-gpe0: CMF doorbell <- 0x1` twice, one `draw #1 fill16 op=0xe1 640x480 dst=0x38fb4100` (guest 27.42 s). `summary.json`: `draws_logged 1`, `clear_draws 1`, `non_clear_draws 0`, `content_frame_reached false`, sha256 `34c69899...b3830` (same as E9418), `all_zero 1`: the PNG is a fully transparent black 640x480 frame, nothing visible.
8. **[O] Final stop:** runctl verdict `budget` at guest 117.36 s, vCPU 0 idle WFI (`pc 0xffffff8008097988`), wall 79.3 s.
9. **First blocking sync row [I]:** `0x0329` (head 36, src `0x81cf61d0`, sender `regist_beep_signals_i`, E9416: `send_and_wait_cmp_i`, no timeout) acked without reply, so its AP thread waits forever. `0x0327` len 8 src `0x81cf61d1` (same src as the `0x033f` request; likely a synchronous get, **[U]** not decoded) is the second candidate. Whether either thread holds the model lock the PPO thread waited for at hit 21 is [U] (no gate on `FUN_035b3a38`, and the lock was free later).

## 2. Contract / tool changes (all default off)

- **`cp-seq-probe-ackall`** (`sony-a6700.c`, stage 3): a row the classifier refused, with status 1, async (mode 0), channel 0 and a payload in AP DRAM, is acked with no reply (act `A6700_CP_ACT_ACKALL`). Bound 4096; log at the first 3 hits of each distinct (dst, cmd, len, src) and then at powers of two. Known sync cmds (`0x0165`, `0x0329`, `0x033f`, `0x0330`, `0x016a`, static list from E9416) are tagged "SYNC row acked without reply". Explicit contracts (`0x033f`, `0x0165` replies) run first. [O] limitation: the logged `cmd` of a non-`0x200d` row is raw[10..11], which is wrong for dataflow rows (head 32 shows `0x0028`, and `0x909a015a` shows 0); take the raw bytes. The head-32 row has the dst, len and src of E9418's `0x020b` row [I].
- **Plugin `pc_gate_trace.c`:** suffixes `tkey`, `skip=N`, `after=GATE`, `max=N` and argument `reglist=on`; gates without them take the old code path (default window 64 hits). Not checked by a flag-off diff run [U]; the `rc3` build and 60 focused tests pass.

## 3. Identities

QEMU `~/qemu-a6700-build/bins/g12-c4c915cd/qemu-system-aarch64` SHA-256 `c4c915cd57836781369e93c7904e7619ce3b7ec549807ddc15decf8a79d65546` (incremental, existing `rc3` tree); plugin `artifacts/a6700-boot/plugins/g12-c4c915cd/libpc_gate_trace.dylib` `1b68eb47...72d4`. appFw `e65fd595...`. Options `artifacts/a6700-boot/g12-opts.txt` (E9418 set + `cp-seq-probe-ackall=on`); ladder `ladder-g12.toml` `ap-g12`, cold boot only for the new options (rung `first-screen-G7b` at guest 27,362,240,004 ns, same as E9418). Gates `gates/e9419_gates.txt` (63 gates). Run `artifacts/a6700-boot/e9419-r1`.

## 4. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g12.toml build
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/e9419-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g12 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g12-opts.txt)" --gates artifacts/a6700-boot/gates/e9419_gates.txt --scanout --scanout-png --budget 90 --log-level summary --max-wall 3600
venv/bin/python -m unittest tests.test_a6700_run tests.test_a6700_runctl_run -q   # 60 OK
```

Observer-free: plugin only.

## 5. Limits

- PROBE, not repeated (owner run-minimization order): no flag-off control, no second seed. ACKALL acks reply-required rows (`0x0329`, possibly `0x0327`) without reply by design; the result says how far the AP gets, not that the CP contract is right.
- Dump cap: `max=3000` for ctor/dtor was spent on the first 3,103 hits, all from thread `0x7f6c4878d0` (ctor = dtor there); per-thread balance of the other 11,700 entries is unknown, so "two unreleased" (14,800 vs 14,798) is not attributed.
- The frame-loop thread identity is not keyed (L/G gates had no `tkey`); only the PPO thread is.

## 6. Next boundary

Decode and reply for `0x0329` (and `0x0327`); gate `FUN_035b3a38`/`run_i` return with `tkey` to learn which thread waits on them and whether the PPO thread's condvar is signalled by it.
