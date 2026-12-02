# E9442 - ILCE-6700 M0 cycle 9: opt-in `pl330-dmaend-flush` (TRM DMAEND) lets the LDEC input DMA finish both pages (908 bytes); the A6700 LDEC stream is not the A6400 chunk format (refused at byte 0); QEMU's `pl330_fifo_tagged_remove` leaves stale MFIFO bytes that then lock up the eMMC DMA

**Superseded in part (E9443):** "the A6700 LDEC stream is not the A6400 chunk format" is retracted. The refused byte 0 was stale MFIFO data from QEMU's `pl330_fifo_tagged_remove`; with the correct drop, 25 LDEC jobs decode with the same chunk decoder.

Date: 2026-12-02. Scope: one cycle (C change + QEMU patch script, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). Labels as in E9429. The zero-sync probe replies are stand-ins, not CP replies. Follows E9441.

## 1. Change (default off)

- `emulators/qemu-a6700/patch_pl330_dmaend.py` (new, run by `install_machine.sh` after `patch_pl330_log.py`): pl330 device property `x-a6700-dmaend-flush` (default false); with it, `pl330_dmaend` no longer stalls on the channel's MFIFO data (it still waits for the channel's queued read and write instructions) and then removes the channel's MFIFO entries (ARM DMA-330 TRM: DMAEND "flushes data from the MFIFO").
- `sony-a6700.c`: machine property **`pl330-dmaend-flush`** (default off) passes the flag to both DMA330 controllers in `a6700_create_pl330`; with it off the pl330 property is never set.
- Binary `bins/g22-494f4af9` (SHA-256 `494f4af90db8bb72c9376e2a9bd7b85ead926815a3cdb9e52acec0fe03ef0516`), options `g22-opts.txt` = `g14-opts.txt` + `pl330-dmaend-flush=on` (device creation, so it is in the ladder), ladder `ap-g22` (one cold boot: new binary and options). Focused tests 60 OK.

## 2. Run `zs9-r1` [O]

- LDEC: `job 1 start: pages 2 dst 0x10a703c0`, first window write at guest 30.88 s, `progress: inlen 384 ...` after page 1, then page 2 (second DMAGO of the same program address) **reaches DMAEND without a fault** and the stream grows to **908 bytes**; then `REFUSED job 1: malformed stream near byte 0 (inlen 908, out 0 of 8192); no status produced`. The ported A6000/A6400 decoder (chunk kinds `0x0F` stored / `0xF0` compressed) does not accept the first byte, so the A6700 stream format differs from that model [O for the refusal, I for the format].
- The next DMA330 program after the LDEC job (the eMMC crypt-window read, `DBGINST0 0x7a20700` = channel 7, program `0x103b4c20`: `DMAMOV SAR 0xf8100000`, `DAR 0x0cf60000`, loops of `DMAWFP; DMALDPB; DMAST`) faults with **`LOCKUP_ERR` at its `DMAST` (`pc 0x103b4c57`)**; the same fault appears in E9441's runs after the LDEC job. Cause [O, QEMU source `hw/dma/pl330.c`]: `pl330_fifo_tagged_remove` loops `for (n = 0; n < s->num; n++)` while decrementing `s->num` for each removed entry, so it removes only part of a channel's entries; the LDEC channel's leftover bytes stay at the MFIFO head, and the write queue serves only the head tag (`pl330_queue_find_insn(&s->write_queue, pl330_fifo_tag(&s->fifo), true)`), so the eMMC store never gets data [I for the chain].
- Then `dma330_int_cb(2494): IGNORE: ch=8` floods the console from guest 37.24 s (about 815,000 dropped printk messages) until the runner's 64 MiB `uart0.log` cap ends the run at 631 s wall (verdict `guard`, not a guest result). Likely the level abort line of the faulted controller, which the model wires to the same SPI as event 0 (`a6700_create_pl330`), so the driver handles the abort as an event of channel 8 and ignores it [I].
- UI as in E9440: `scr0039_boot -> rep_boot -> rep_shooting`, `dlg_etc019`, `scr0132_0001`. Scanout: one all-zero draw, sha256 `34c69899...3b3f` (transparent).

## 3. Next cycle (E9443)

Second step of `patch_pl330_dmaend.py` (own marker): with the flag set, DMAEND removes the channel's MFIFO entries with a loop bounded by the entry count at entry (`a6700_pl330_fifo_drop_tag`); the default path keeps QEMU's function. The LDEC refusal line now prints the first 48 stream bytes so the A6700 format can be decoded. Run with `--fail-on-uart "IGNORE: ch="` so an interrupt storm ends the run.

## 4. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g22-494f4af9/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g22.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs9-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g22 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g22-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump"
```

Observer-free; not repeated (owner run-minimization order). Overlays deleted after use (disk; receipts kept).
