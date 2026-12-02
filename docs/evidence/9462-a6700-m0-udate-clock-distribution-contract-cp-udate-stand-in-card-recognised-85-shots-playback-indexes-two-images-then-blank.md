# E9462 - ILCE-6700 M0 memory card, cycle 4: the udate clock distribution contract (AP `udate.ko` and CP `cpapp-b.bin`), the `cp-udate` LOOKAHEAD stand-in; the database is recreated, the shooting screen shows the card with 85 shots, and PLAY indexes both test JPEGs but shows a blank screen

Date: 2026-12-02. Scope: static decodes, one model change (build `g40`, QEMU 11.1.4), one ladder rebuilt once (non-canonical first build), ONE run (`sd16-r1`). Follows E9461.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Static decode: where the AP date comes from [O]

- **Client.** `libmpr` `mpr::time::GetLTM` (Ghidra `0x3789a0`) sends `osal_snd_sync_direct(0x0090013D, {len 0x30, cmd 2})`.
  - On success it copies the reply: `+0x14` = u16 year, u8 month, u8 day; `+0x18` = hour, min, sec; `+0x1C` = u16 ms; `+0x24`/`+0x28` = tz/dst.
  - The only module with `movz #0x13d; movk #0x90` among the AP kernel modules is `udate.ko` (`.text 0x1834`). `libosal_udate.so` is another client.
- **`udate.ko` init** (`FUN_00103580`, `udate_init_clock`):
  - The module parameters `udate_year..udate_sec`, `udate_td`, `udate_dst`, `udate_unset` are not passed by `/sbin/initrc/insmod_drv2` (`insmod /usr/kmod/udate.ko`).
  - It reads the Backup clock items, an 8-byte PA from Backup `0xFA00A5` (= `0x4_03E2_10E8`) and one non-cached word there.
  - It never loads a date. It only sets tz/dst and the status byte (3, or 2 "UNSET" when the word is non-zero and the clock-set flag `0x900010` is 0). This Backup has `0x900010` = 0.
  - `udate_get_localtime` computes a running time only when the status byte is 1, so `GetLTM` gets status 0 with an all-zero date [O run, E9461 `sd15-r1`].
- **The date arrives by distribution.** Thread `UDATE_INTERSYNC` (`udate_distribution_thread`) receives 44-byte messages on `0x9005C5` (`0x809005C5` from other CPUs):

| cmd (+0x00) | AP action |
| --- | --- |
| 1 | `FUN_001019b0(src, kind = u16 +0x28)`: valloc 44 bytes on the sender qid (src `0x809005C5`); request `{cmd 2, +0x04 status, +0x08 = 1 reply wanted, +0x0C = dynamic id 0x2a/0x90 \| 0x80000000}` (`udate_snd_msg_wait`); blocks on that id; then `udate_set_distribute_clock(reply +0x10 date, +0x20 tz, half the round trip, kind)` and, when kind != 4, a send-only `{cmd 4, kind}` to the sender |
| 2 | serve: `udate_get_localtime(+0x10, +0x20)`, status at +0x04, reply to +0x0C (`FUN_00101bc0`) |
| 3 | Backup write `0x90000D` |
| 4 | `udate_distribution_done_notified` |
| 5 | `Backup_sync_subsystem(0x90)` |
| 6 | exit |

- **Date struct** (`+0x10`, 16 bytes; `udate_set_distribute_clock`, `FUN_00100028`): u16 year, u8 month, day, hour, min, sec, -, u16 ms, -, u8 flag `+0x0C` (0 in a distributed reply; `udate_get_localtime` clears it).
- **CP side [O]** (capstone Thumb on `cpapp-b.bin` file offsets):
  - `0x0044EB90` loops over a per-CPU table (`0x011A717C`) and sends the same 44-byte frame `{cmd = arg0, +0x08 = reply flag, +0x28 = arg1}` to `0x809005C5 | cpu << 28`, with `osal_set_msg_src` `0x909005C5`.
  - `0x0044E68A` and `0x0044E756` use `0x909005C5`, the CP's own queue.
  - So the CP runs the mirror of the AP's udate distribution.
  - [U] for M6: which cmd and kind the CP sends at boot, and its clock source (RTC/sub-micro).

## 2. Change: `cp-udate=<ms>` (opt-in, default 0 = off), build `g40`

Labelled LOOKAHEAD stand-in for the CP half of section 1, in the cp-peer stub (stage 3, channel 0, mode 0):

1. At guest `cp-udate` ms, publish one 44-byte `{cmd 1, kind 0 [A]}` to AP qid `0x809005C5` with src `0x909005C5`.
2. A row to `0x909005C5` of 44 bytes with `w0 = 2`, `w1 = 0`, `w2 = 1` and bit 31 set in `w3` is acked and answered. The answer is the request frame with status 0, date **2026-12-02 12:00:00 [A]**, tz/dst 0 [A] and flag 0, sent to the reply qid `w3`.
3. A row with `w0 = 4`, `w2 = 0` (send-only done) is acked only.
4. Any other shape keeps the classifier's verdict.

Binary `bins/g40-38f44dd7`, SHA-256 `38f44dd71e80b3e9499e4d98337924ee06f51bcb4ab868f149bf136b0adda29e`, QEMU 11.1.4. Options `g40-opts.txt` (SHA-256 `753d64907d4ed885099072fe567d664c7e89f55415f0e2a66186b286048fd61f`) = `g35-opts.txt` + `cp-udate=15500`. Card image, Backup and key schedule as in E9461.

## 3. Ladder and run [O]

- **Ladder `ap-g40`, first build:**
  - The build-run log shows the protocol end to end: `udate cmd 1 ... published`, then the AP's cmd-2 row, then `replied udate cmd 2 ... to reply qid 0x80906192` (udate replies 1).
  - Its `boot-uart` icount was **145,058,153** instead of the E9431 canonical **145,058,138**. The build is kept as `ladder-runs/ap-g40-noncanon1`, and the rebuild gives 145,058,138.
  - Rungs: `appfw-G1` 23,122,218,688 ns / 11,325,707,790; `first-screen-G7b` 27,126,301,524 ns / 13,249,541,479.
- **`sd16-r1`** (load `first-screen-G7b`, `--gates e9453_nav3_mp_gates.txt`, budget 110): verdict `budget` at guest 137.13 s, 98.8 s wall, icount 29,101,403,846.
  - Gates: `MP_348_ret` = 0, `MakeMediaPro` = 0, `ProvisionalRepairDcf` reached. No `dlg_avi023`.
  - Screens: `rep_boot -> dlg_etc019`, `dlt01 -> scr0008_0003 -> rep_shooting -> scr0132_0001`, then PLAY: `rep_playback`, UART **`index[1] num[2]`**, `rep_playback -> rep_single_playback`. RIGHT/LEFT and PLAY then switch `rep_single_playback <-> rep_playback`.
- **Frames** (OSD plane, session scratchpad `g14/`):
  - `play-00-shooting-card-85-shots.png` (draw 165, 44.87 s): the shooting OSD shows **the card icon with 85 remaining shots** (RAW + X.FINE, 26M), no "Keine Speicherkarte" notice, no database ERROR icon.
  - `play-x1-sd12-database-recovery-failed-no-clock.png` is the E9461 failure for comparison.
- **After PLAY [O]:**
  - The OSD is cleared once (draw 166, 56.05 s, all zero). There are **no further draws** until the end at 137 s, although the screens change on keys.
  - The AP sends to the CP, after PLAY, among others: `0x92B4086F` (1504 bytes, src `0x00A1E05E`, w0 `0x2300`, 4x) and `0x9088076B` (488 bytes, w0 `0xF`). The stub only acks them ("CP-side effect not modelled; message dropped after ack").
  - **Superseded (E9464 section 2):** both rows are periodic (in `pb2-r1`, `0x92B4086F` 29x before PLAY and 11x after; `0x9088076B` 54x before and 1x after). They are not playback requests.

## 4. Findings

- **Milestone (a) reached (AP-only lookahead) [O]:** the firmware recognises the inserted card, recreates its image database and shows the card with a remaining-shot count on the shooting screen.
  - Stand-ins (labelled): the front-media notify (E9461) and the udate clock distribution; both are CP-side needs in AP-only mode.
  - No UI message and no input event is injected.
- **Database and DCF registration work on the fixture:**
  - Playback finds 2 images (`index[1] num[2]`) and opens single-image playback for the synthetic JPEGs.
  - The `DCIM/100MSDCF` tree, the 8.3 names and the PIL JPEGs are accepted by the firmware [O]. Whether Exif fields were read is [U].
- **Boundary for (b):** single-image playback draws nothing (not even its OSD). The playback requests to the CP are unanswered [O].
  - [I] The JPEG decode and the image plane are CP-side (the CP image pipeline), consistent with the AP's playback path ending at CP queues `0x92B4086F`/`0x9088076B`. **Superseded by E9464:** those rows are periodic; the decode is the CP hardware JPEG codec under CP software (E9464 sections 4-5).
  - Their contract is not yet decoded [U].

## 5. Limits

- The date, tz and kind are [A]. The stand-in sends cmd 1 once at 15.5 s. The real CP trigger (boot, after `udate_set_date`, or another cmd) is [U].
- The first ladder build was non-canonical (section 3). Every number here is from the rebuilt ladder.
- One run. The blank playback screen is a stop observation from an observer-free run (`sd16-r1`, no gdb). The stop's cause (which wait) is [U].

## 6. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-11.1.4 ~/qemu-a6700-build/q11.1.4    # g40
export A6700_SD=$PWD/artifacts/tests/a6700-sd-fixture/card-4g.img A6700_BACKUP=$PWD/artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin QBIN=~/qemu-a6700-build/bins/g40-38f44dd7/qemu-system-aarch64
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g40.toml build      # twice (first non-canonical)
A6700_QEMU_TRACE=sdcard_normal_command venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/sd16-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g40 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g40-opts.txt)" --gates artifacts/a6700-boot/gates/e9453_nav3_mp_gates.txt --scanout --scanout-png --scanout-max-frames 4096 --budget 110 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
```
