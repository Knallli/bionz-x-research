# E9440 - ILCE-6700 M0 LOOKAHEAD PROBE cycle 6 (opt-in, never default, not a fidelity claim): with the digital-level row answered, `run_i` returns, `set_value` and the promise fire, `process_power_on` returns and the UI opens `rep_boot` -> `rep_shooting` (+ `dlg_etc019`, `scr0132_0001`); the first LDEC job starts and never completes; eMMC reads then time out and the kernel crashes; still one clear draw only

Date: 2026-12-02. Scope: one LOOKAHEAD PROBE cycle (static scan, C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. All replies are stand-ins, not CP replies. Follows E9436. (IDs E9437..E9439 were taken by other agents while this cycle ran.)

## 1. Model change (default off)

`BB-WAIT` family in `a6700_cp_zsync_build`: rows to `0x912F0335` (digital level, `FUN_035b72ec`) and `0x909C015B` (only those its own svc909c contract does not take) with a reply-qid src get 64 zero bytes. Basis [O, scan in E9436 section 1]: these are the only remaining constant destinations of `send_and_wait_cmp_i` call sites, none with a send-only site. Binary `bins/g19-54e2e640` (SHA-256 `54e2e640ff7c690b97a0c4f0396b73d8d7333aaff0c1b0be5eccedc4f324419f`), options `g19-opts.txt` (= `g14-opts.txt`), ladder `ap-g19` (one cold boot: new binary), gates `e9429_gates.txt`. Focused tests 60 OK.

## 2. Run `zs6-r1` [O]

- ZSYNC replies: 57 (the 53 of E9436, then `BB-WAIT` `0x912f0335` cmd 3 len 24 to `0x81cf61cd`, DMM `0x18` get_unit_size, ADF `0x0119` len 28 x2 to `0x81cf61ce`).
- **M0 sequence completes for the first time** (gate icounts after the G7b rung): `AWAIT1` 1094.14 M, **`RUN_I_ret` 1094.20 M, `UIREADY` 1094.20 M, `SETVAL_call` 1094.20 M, `PROMISE_SET` 1, `FUT_WAIT_ret` 1, `PPO_ret` 1098.45 M** (`process_power_on` returns) [O].
- **The frame loop runs on** [O]: `L1`/`L3`/`L5`/`L6` 44 hits, `G2_msg_poll` 44, `L2` 97; screens open again (`G7_open_screen_i` 4, `G4` 4, `G5` 4, `G6b` 4, `G7b_post_open` 2). UART (`im.elf` log): `open screen: scr0039_boot -> rep_boot`, `rep_boot -> rep_shooting`, `rep_boot -> dlg_etc019`, `rep_shooting -> scr0132_0001`. `PINSTEP_35a7224` 560 hits (pin-manager step re-run on the screen changes).
- **Still only one draw** [O]: `G8_redraw` 1, `G8d_drawFramebuffer` 1; scanout one `fill16 op=0xe1 640x480` all-zero draw, sha256 `34c69899...3b3f` (transparent, nothing visible). GPE: 2 doorbells, 1 draw.
- **LDEC [O]: first job ever on the A6700 model**: `a6700-ldec: job 1 start: pages 2 dst 0x10a703c0`, `job 1 first window write: off 0x0 size 8 pc=0xffffff80004b7c88 (dma330.ko) t=30.861 s`; no `done`, no `REFUSED`, no `dropped`/`aborted` line afterwards. The model has no progress log, so whether the input stalled or the `[A]` completion rule (whole chunks and output inside the last page) was not met is [U].
- **eMMC failure [O]**: from guest 37.25 s `AL_SDHCI_EMMC ... hw_data_wait() err = -110`, three host resets and `read_block_retry` 1/3..3/3, then `ALFReD dump information` (eMMC emergency dump) and a kernel exception report (`kalcnflasha10`, `Unknown/Uncategorized at 0x0`). After that the vCPUs never idled (0 idle polls) and the run ended on the **3600 s wall guard** at guest 182.7 s (verdict `guard`, not a guest result). Link to LDEC [I]: `dma330.ko` serves both the LDEC input and eMMC transfers (INVENTORY A18), and the eMMC timeouts start 6.4 s after the LDEC job started its DMA330 transfer and never completed.
- UNKNOWN-FAMILY rows (ack only): `0x90030001` (imaging PID set rows, src `0x80020002`, PIDs `0x4051`, `0x40c5`, `0x4102`, `0x40ed` len 12 and `0x4139` len 184), `0x91170319` len 4 and `0x9088076b` len 488/28/20/16 (src poison `0xa5a5a5a5`: senders without a reply qid). None of them sits on a thread observed waiting [I].
- No `Assertion`, no `SEQUENCE FATAL ERROR`, `MODEL_SYS_ERR` 0.

## 3. Next cycle

Cycle 7 (E9441) is a diagnostic cycle: a bounded LDEC progress log line per decode attempt (`inlen`, window writes, decode position, output size; log only, no behaviour change) and `--unimp` (PL330 programs and faults) in the run, stopping at the eMMC emergency dump (`--fail-on-uart "ALFReD dump"`).

## 4. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g19-54e2e640/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g19.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs6-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g19 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g19-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR"
```

Observer-free; not repeated (owner run-minimization order). Overlays of `ap-g19` and `zs6-r1` deleted after the run (disk; receipts kept).
