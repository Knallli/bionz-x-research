# E9443 - ILCE-6700 M0 cycle 10: with the opt-in PL330 MFIFO drop (E9442 step 2) the DMA330 faults are gone, 25 LDEC jobs decode and the appFw frame loop redraws 15 times; the scanout still shows one clear draw because the gpe-draw model refuses every later GPE command (SPC sprite type 0xB, PE[0]=0 async, 0xE3 blend fill)

Date: 2026-12-02. Scope: one cycle (one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. The zero-sync probe replies are stand-ins, not CP replies. Follows E9442.

## 1. Inputs

- Binary `bins/g23-0eb40831` (SHA-256 `0eb40831cd63d63ca275b2c412ed75461e2390fbc433c546cdd7719aefe393bf`), built in `rc3` with E9442's second `patch_pl330_dmaend.py` step (`a6700_pl330_fifo_drop_tag`) and the LDEC refusal stream-head log. Focused tests (`test_a6700_run`, `test_a6700_runctl_run`) 60 OK.
- Options `g23-opts.txt` = `g22-opts.txt` (E9442: `g14-opts.txt` + `pl330-dmaend-flush=on`). Ladder `ap-g23` (one cold boot: new binary). Gates `e9429_gates.txt`.

## 2. Run `zs10-r1` [O]

- Verdict `budget` at guest 207.42 s (wall 63.9 s), the event budget of 180 s from the `first-screen-G7b` rung; no `--fail-on-uart` marker hit (`Assertion`, `SEQUENCE FATAL ERROR`, `ALFReD dump`, `IGNORE: ch=`). Last UART line at guest 198.53 s (`uipc_stat_kernel.txt Created.`).
- DMA330: no `pl330-reg: FAULT` line and no eMMC timeout in the run [O-neg]. E9442's eMMC lockup after the LDEC job is gone with the correct MFIFO drop [I].
- LDEC: **25 jobs done, 0 refused** [O]. Job 1 `in_len 908 out_len 7680 sha256 9e89a927...`, job 2 `in 1735 out 7680 f66279bc...`, job 3 `in 826 out 7680 6ac57116...`, job 4 `in 1662 out 7680 40b7bfce...`, ..., job 24 `pages 124 in 22497 out 505856 10fd1e49...`, job 25 `in 422 out 2560 44eac61c...`. E9442's "malformed stream near byte 0" was the stale MFIFO data at the head of the stream, not a different A6700 format: with the stale bytes gone the A6000/A6400 chunk decoder accepts every stream [I].
- M0 gates (`pc_gates.log`, 39 of 44 reached): `PPO_ret` 1, `RUN_I_ret` 1, `SETVAL_call` 1, `PROMISE_SET` 1, `UIREADY` 1, `G7` 4, `G7b` 5, `G6b` 4, frame loop `L5` 671 / `L6` 670 / `G2` 670, **`G8_redraw` 15, `G8d_drawFramebuffer` 15**, `G8e_notifyDraw` 15, `MODEL_SYS_ERR` 0, `CONNECT_PIN` 0.
- GPE (`unimp.log.gz`): 56 CMF doorbells. One executed draw, `draw #1 fill16 op=0xe1 640x480 ... dst=0x38fb4100`. Refused: **41 x `sprite type 0xb at word 6 not modelled`**, **13 x `CMF command has PE[0]=0 (async), not executed`**, **1 x `fill op 0xe3 with blend/alpha 0xB01=0x1 not modelled`**.
- Scanout: one draw PNG, all zero, sha256 `34c69899...3b3f` (as in E9429-E9442). Copied to the session scratchpad `g14/`.

## 3. Finding

The CP-side boundary of the frame loop is passed in this probe setup: `process_power_on` returns, the UI opens screens and the frame loop redraws [O]. What the redraws submit never reaches DRAM because the fail-closed gpe-draw model (E9213) executes only `0xE000` register-set commands whose `PE[0]` start strobe is 1 [O]. The next boundary is the GPE command model, a device model gap, not a CP reply [I].

## 4. Next cycle (E9444)

Decode the refused GPE commands from `libgpe.so` (sprite types, `PE[0xB00]`, `PE[0]`, blend registers) and extend the draw model behind a new opt-in property.

## 5. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g23-0eb40831/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g23.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs10-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g23 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g23-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
```

Observer-free (plugin gates and logs only); not repeated (owner run-minimization order). Ladder and run overlays deleted after use (disk; receipts kept).
