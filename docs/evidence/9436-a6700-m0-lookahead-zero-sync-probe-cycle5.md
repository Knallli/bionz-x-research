# E9436 - ILCE-6700 M0 LOOKAHEAD PROBE cycle 5 (opt-in, never default, not a fidelity claim): with the CP allocation size `0xc800` all four beep buffers transfer and register (`regist_beep_signals` completes), the updater UFP rows are answered, and the next unanswered row is the digital-level service `0x912f0335`

Date: 2026-12-02. Scope: one LOOKAHEAD PROBE cycle (static decode, C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. All replies are stand-ins, not CP replies. Follows E9435.

## 1. Static decode [O, appFw read-only]

- **`regist_beep_signals`** (`model::sequence_boot::regist_beep_signals(beep_sound_id_t, uint64_t)`, `FUN_0332b710`, file `sequence/sequence_boot.cpp`): per beep id it allocates DMM unit `0x70817` in the AP pool (`FUN_0359f524(0x70817)`), then in the CP pool (`0x1_00070817` -> `0x9061003C`, assert line `0xb0d`), maps the AP buffer through `/dev/mem` (`FUN_0359f724`, `0xb35`), reads the beep file into it (`FUN_0359f7a4`, `0xb67`), transfers AP -> CP with `len` = the CP allocation size (`FUN_03598864`, `0xb99`), unmaps and frees the AP buffer (`0xbc0`, `0xbde`), and registers the CP phys with ADF `0x0329`/`0x032c` (`FUN_03595404`, `FUN_03595444`, `0xc3e`, `0xc72`). Every failure ends in `SEQUENCE FATAL ERROR` + `notify_model_system_error`. E9435's assert was line `0xb99` (the transfer). Same unit id in both pools -> same size [I]; the AP unit size `0xc800` is what icdt reported for the source.
- **`libupdaterufp`** senders all wait (E9434 section 3).
- **`0x912f0335`** = digital-level service: `FUN_035b72ec` builds `{u32 3 or 4, 0...}` (24 bytes) and calls `send_and_wait_cmp_i(0x912f0335, req, 0x18, out, 0x18)`; status 0 -> OK through table `0x41a62f8`, otherwise `Digital Level Error` [O].
- Constant destinations of all `send_and_wait_cmp_i` call sites (direct `bl`, `w0` from `movz/movk`): `0x909a015a` 12, `0x909c015b` 2, `0x912f0335` 1, `0x92840747` 79; none of them has a send-only call site [O, scan; H24 limit for indirect calls].

## 2. Model change (cycle 5, default off)

DMM stand-in size `A6700_CP_ZS_DMM_SIZE = 0xc800` [A] in the alloc, icdt-resolve and helper replies (the `cp-dmm-reply`/`cp-icdt-reply` contract constants are unchanged); UFP: every cmd 0..4 with a `0x11D` src gets the request echoed with `+4` status 0 (cmd 0: version bytes `+8..+0x11` zero). Binary `bins/g18-a721862a` (SHA-256 `a721862a4d2c6b7502155f3e161f8fe5d833d07b5c5be202a58826e39d31cd70`), options `g18-opts.txt` (= `g14-opts.txt`), ladder `ap-g18` (one cold boot: new binary), gates `e9429_gates.txt`. Focused tests 60 OK.

## 3. Run `zs5-r1` [O]

Verdict `idle` at guest 182.73 s (vCPU 0 WFI), wall 43.4 s; last UART t = 168.42 s; **no `Assertion`, no `SEQUENCE FATAL ERROR`**, `MODEL_SYS_ERR` 0.

- ZSYNC replies: 53. By row: ADF `0x032c` len 10 x18 (src `0x81cf61cd` 9, `0x81cf61cf` 6, `0x81cf61d0` 3), ADF `0x0329` len 40 x16, ADF `0x032a` len 10 x1 (new), DMM-ALLOC x4 (handles `0x8100..0x8103`, size `0xc800`), DMM-ICDT x4, dataflow `0x1000` get_pin x8, UFP cmd 0 (20 bytes, all zero) and cmd 1 (`01 00 00 00 00 00 00 00 00 00 00 00`), all to the request src. No `free_core` row this time (the transfers succeeded, so the error path's free is not taken [I]).
- No reply by rule: `0x020b` (decoded send-only).
- **UNKNOWN-FAMILY: `0x912f0335` len 24 src `0x81cf61cd`**, raw `03 00 00 00` + 20 zero bytes (digital level, request value 3). Acked without reply; the await task waits there [I].
- Gates: `BEEP_0329` 18, `BEEP_032C` 18 (twice E9434's 9), `AWAIT4` 1; `AWAIT1`, `RUN_I_ret`, `SETVAL_call`, `PROMISE_SET`, `UIREADY`, `PPO_ret` 0 [O-neg]. Frame loop: `G8_redraw` 1, `L5`/`L6` 2 (no second redraw).
- Scanout: one draw, `fill16 op=0xe1 640x480`, all zero, sha256 `34c69899...3b3f` (transparent; nothing visible). LDEC jobs 0. GPE 2 doorbells, 1 draw.

## 4. Next cycle

Cycle 6 (E9440): a `BB-WAIT` family for the remaining `send_and_wait_cmp_i` destinations `0x912f0335` and `0x909c015b` (64 zero bytes; the svc909c contract still runs first).

## 5. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g18-a721862a/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g18.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs5-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g18 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g18-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR"
```

Observer-free; not repeated (owner run-minimization order). Overlays of `ap-g18` and `zs5-r1` deleted after the run (disk; receipts kept).
