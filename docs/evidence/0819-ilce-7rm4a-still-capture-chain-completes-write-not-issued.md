# E0819 — ILCE-7RM4A 1.13 in QEMU `sony-a7rm4a`: a shutter press runs the whole still-capture chain (both exposures, every flag-`0x16` wait met) with `STILL_CAPTURE`, `FE_DMAC_POLL` and the IIF1 model, and the camera returns to live view with one image in its buffer; no file is written to the card

Date: 2026-12-02. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater (E0812). The updater was read as data and never executed. No camera, physical SD card or
USB device was involved. Continues the open part of C818 from
[E0816](0816-ilce-7rm4a-sd-slot-1-and-2-admitted-with-live-view-prerequisites.md). Reuses the
ILCE-7M3 capture analysis of
[E0800](0800-ilce-7m3-cammain-0x300e-waits-module1-capturemanager-raw-capture.md) and
[E0801](0801-ilce-7m3-power-off-capture-dfe-path-end-and-submicro-ram-access.md), and the IIF1
model of open PR #1096 (ILCE-6400 4K start; its own record is not part of this branch).

Labels: [C] confirmed by a run receipt, disassembly or test, [I] inference, [A] assumption.

## 0. Short answer

1. **[C] Without a capture model a full press takes no picture.** The E0816 recipe alone: the
   screen goes black and returns to live view; no capture wait is reached and nothing is written.
   With `STILL_CAPTURE=1` alone the screen stays at `Processing...`.
2. **[C] With `STILL_CAPTURE=1 FE_DMAC_POLL=1` the first exposure completes** (E0801's "option
   A"): `setComplexCallBack(cond 0x13)` arms the DFE path-end factors, the callback
   `0x63D8E666` sets flag `0x16` bit `0x200`, and the waits `0x200`, `0x2`, then `0x18000` (cond
   `0x20`) are met. The next CamCore start then fails with **`CamCore Start Error 0x8208`** on
   every frame (243 times in run c5) and the screen stays at `Processing...`. This is the IIF1
   SGC3 run bit that PR #1096 found on the ILCE-6400 in 4K.
3. **[C] Adding the IIF1 model (`-global cxd90045-campig.iif1-model=on`), the whole capture chain
   runs, 5/5 runs with exactly this recipe (7 runs in all):** no CamCore error, two exposures (P mode picks 30 s at ISO 12800 on the bars
   source, so Long Exposure NR takes a dark frame), then the waits `0x440` (RAW compressor + read),
   `0x10`, `0x10` and `0x4000`. No `WaitCallback` times out. The sequence of the 20 waits and 6
   callback registrations is identical in every run.
4. **[C] Then the picture is not written.** `CaifCom_WaitMkOpenEndCallback` (flag `0x13` bit
   `0x200000`, 500 ms) times out once and execution continues. The camera returns to live view;
   the shot counter drops 177 → 176 once (run c10), then the top line shows one image in the
   buffer with an animated access bar. Twenty minutes later (about 170 s of guest time) the card
   still has no `DCIM` and its overlay has not grown. LOGB shows the recording state going
   `start rec` → `EntryStRec` → `PrepareOff` and later back to `EntryStStby` → `PrepareOn`.
   `sysrq w` shows every av-cam task idle in `trcv_mbf` / `tslp_tsk` (one `twai_flg` with a
   timeout) and `bdev_mmca` idle: nothing is blocked, and no write request is pending.
5. **[I] Next boundary:** the hand-off from the processed image to the file writer (libObj /
   recording side), not the capture front end.

## 1. Inputs, build and tools

| item | value |
| --- | --- |
| repository | branch `qemu/ilce-7rm4a-still-capture` = `main` `2ad65df9` + PR #1096's model commit (`523f5fae`, cherry-picked unchanged) |
| `av-cam.bin` (1.13) | `44e0c17bde9477fc…` (E0812) |
| `idt_cam.bin` (this body) | `45ffdff1354dd236…` (E0816) |
| powered sub-micro frames | `af03f8b0b5920b2e…` (E0812) |
| card | blank 4 GiB SDHC FAT32 `8f3436af3c8e8b61…`, one qcow2 overlay per run, hot-inserted in `pcie-sd0` |
| `qemu-system-arm` | `f01f5afe4cb5b7d7…`, 103,612,664 B (overlay of this branch, QEMU 11.1.3) |
| TCG plugin `emulators/qemu-a6400/tools/tcg_trace.c` | `875dede4cfcf53f0…`; passive `probe=` / `deref=` only |
| IIF1 qtest | `emulators/qemu-a6400/tests/test_qemu_iif1_model.py`: 6/6 pass on this build |

Base recipe: E0816 (`CRCDC_MODEL PCIE_LINKUP DFE_DDR_READY DFE_DDR_LP PCIE_ROOTPORT REAR_CONTROLS`,
powered frames, `PCIE_CARD_READER=1 PCIE_CARD_READER_DEVICE=0x8750+0x8751`, `IDT_CAM`,
`LIVEVIEW_SOURCE=bars`, `EVSEL_LATE_US=500`, `-icount shift=0,sleep=on`). Plan per run: wait for
`DMP_2D_Initialize`, 80 s, `down` + `ret` on the version notice (200 ms holds), 30 s, insert the
card (QMP `blockdev-change-medium`), 70 s, half press (`s`, 3 s hold), full press (QMP `send-key`
`s`+`spc` together, 1.5 s hold), then screendumps for 4 min (runs c0–c10) or 21 min (c12–c15),
LOGB `pmemsave` and, from c11, `sysrq w` on the serial shell.

Capture recipe (this record):

```sh
<E0816 recipe> STILL_CAPTURE=1 FE_DMAC_POLL=1 \
QEMU_EXTRA="… -global cxd90045-campig.iif1-model=on" bash run.sh
```

**Guest time.** Under `-icount shift=0` this host runs the guest about 7× slower than wall time:
at the end of run c13 (1,475 s wall) the kernel clock read 201.9 s. A 30 s exposure plus its dark
frame therefore takes several wall minutes.

## 2. Static: this body's capture waits [C]

Disassembly of `av-cam.bin` at VA base `0x635C6000` (capstone); string references are
`ldr rX,[pc,#…]; add rX,pc` pairs.

| role | ILCE-7RM4A 1.13 | ILCE-7M3 4.04 (E0801) |
| --- | --- | --- |
| `WaitCallback(pattern)` = `twai_flg(0x16, pattern, 0, &out, 3000 ms)`; on timeout logs `FW: WaitCallback Timeout Error by waiting flg pattern %x` and waits again without a timeout | `0x6391A698` (call at `0x6391A6BC`, log at `0x6391A6CC`) | `0x63918608` |
| `setComplexCallBack(cond, cb)` | `0x637A2CB8` (called from the DFE start `0x6379EC86` at `0x6379ECA8`) | `0x637A6594` |
| path-end callback for cond `0x13`: event `(4, 0xF01E, 0x200)`, `set_flg(0x16, 0x200)` | `0x63D8E666` | `0x63D3B5B4` (cond `0x12`) |
| DfeTop factor words read by the DFE interrupt code | `0xFC0A0014` / `0xFC0A002C` (enables `+0x18` / `+0x30`), all in `0x637A2844` | same addresses |
| `CaifCom_WaitMkOpenEndCallback`: `twai_flg(0x13, 0x200000, …, 500 ms)`, logs `TimeOut %d ms` and continues | around `0x6391A36C` | — |
| av-cam logger (format in `r0`, used as the probe) | `0x63982008` | `0x6396ABC0` |
| event tracer `(type, id, value, 0)`, 286 call sites | `0x63D99BC0` | — |

Most `IMG:`/`FW:` log calls are gated by a per-module level byte; the probe on the logger sees only
the enabled ones.

## 3. Runs [C]

Counts from the plugin probes (`WaitCallback` calls, `setComplexCallBack` calls, `WaitCallback`
timeouts, `CamCore Start Error`). "Chain" = all 20 waits through `0x4000`.

| run | options beyond the E0816 recipe | waits / setcc / timeouts / CamCore | screen after the press | card |
| --- | --- | --- | --- | --- |
| c0 | — (no probes) | — | black, then live view | not written |
| c1, c3 | `STILL_CAPTURE` | 0 / 0 / 0 / 0 (c3) | `Processing...` | not written |
| c2, c4 | `STILL_CAPTURE DFE_SENSOR DFE_PATH_END` | 4 / 1 / 0 / 0 (c4): stops after cond `0x13` | `Processing...` | not written |
| c5 | `STILL_CAPTURE FE_DMAC_POLL` | 13 / 3 / 0 / **243** | `Processing...` | not written |
| c6 | c5 + `IMAGER_THERMISTOR` | 4 / 1 / 0 / 0; the callback runs, no further wait | `Processing...` | not written |
| c7, c10, c11, c13, c14 | c5 + **`iif1-model`** | **20 / 6 / 0 / 0** (chain; c11 without the setcc probe) | live view, one image in the buffer | not written |
| c8 | c7 + `IMAGER_THERMISTOR` | 20 / 6 / 0 / 0 (chain) | live view, one image in the buffer | not written |
| c9 | c8 + the a6400 F01 set (E0795 §4, incl. `MOVIE_CODEC_HLE`, `ZMA1_*`) | 20 / 6 / 0 / 0 (chain) | live view, one image in the buffer | not written |
| c12, c15 | same options as c9 | 0 / 0 / 0 / 0 | black (c12) | not written |

The chain, identical in c7–c11, c13 and c14 (waits as `WaitCallback` patterns, `setcc` as cond
→ callback):

```
0x100 0x2 0x100 0x100  setcc 0x13→0x63D8E667  0x200 0x2  setcc 0x20→0x63D8E6A7  0x18000
0x100 0x2  setcc 0x20  0x18000
0x100 0x100  setcc 0x13  0x200 0x2  setcc 0x20  0x18000  setcc 0x20  0x18000
0x440 0x10 0x10 0x4000   → CaifCom_WaitMkOpenEndCallback TimeOut 500 ms
```

The first exposure logs `IMG:!!!ZIT ERROR!!! SA Function Start Done Received But SA int_fact Er…`,
`ZIT_SaStart 0x2D0` and `buildLongExpCapData_DDC: Error mergeSA` once; the chain continues.
`0x440` is the pattern E0801 names for the RAW compressor (`0x40`) and the FOPD read (`0x400`);
on the ILCE-7M3 it timed out under option B, here it is met.

Other observations:

- c10 only: from about 2 min after the press, `VD_Sequence: VD_Pre wait timeout`, `VD_Post wait
  timeout` and `FATAL! ImageParam_Sync.cpp:209` repeat (507 times by the end), with `Image::Create
  ImageParam NULL` (5). Not seen in c13 or c14 over 21 min with the same options.
- c12 and c15 (the full F01 set) start no capture at all; c9 with the same options does. The F01
  set is therefore not deterministic here (1/3) and is not part of the recipe.
- The card overlays stay at 8,454,144 B, the size after the stock tree is written at insertion
  (E0816): the capture writes nothing.

## 4. After the capture (c11, c13, c14) [C]

- `/proc/mounts` lists no SD card filesystem (as in E0816, the card tree is written without a VFS
  mount on the Linux side).
- `sysrq w` 20 min after the press lists the `liro-kliro_*` (av-cam) tasks (26 in c13, whose
  console capture is shorter; 76 in c14), all in `trcv_mbf`, `tslp_tsk` or `tsk_thread_helper`,
  except one in `twai_flg` with a hardware-timer timeout in c13; `bdev_mmca` sleeps in `udif_bdev_thread`; the HDMI/CEC, `i2c_uipc`, `evq(sircs)` and
  `uipc_dumper` threads are in their idle waits. No task waits on the card.
- LOGB (module `0x0A`, c13 dump at the end of the run) shows `start rec` → `EntryStRec` →
  `PrepareOff` → `GuardIsWaitSetStatus` at the press, and later `GuardIsWaitSetStatus` →
  `EntryStStby` → `PrepareOn` → `GuardIsWaitSetStatus`: the recording state machine returns to
  standby although no file was written.

## 5. Limits and open items

- The 30 s exposure comes from the AE reading no light ([I]: the statistics hardware behind the
  `ZIT_SaStart` error is not modelled). It makes Long Exposure NR take a dark frame. Faster
  shutter speeds and NR off were not tested.
- The IIF1 model is PR #1096's. Its behaviour (run bit cleared after one raster, capped at 5 ms)
  is inferred there, not measured. This record only shows that the ILCE-7RM4A still capture needs
  it at the second CamCore start.
- Not identified: the consumer of the processed image that should issue the file write, and the
  meaning of the one-image buffer indicator beyond what the stock OSD shows.
- One machine, one host. No camera comparison.

## 6. Next experiment

Trace the hand-off after `WaitCallback(0x4000)`: probe the event tracer `0x63D99BC0` and the
`snd_mbf`/`set_flg` wrappers from the end of the chain to find the message that should reach the
recording side, and compare it with the ILCE-6400 F01 RAW+JPEG flow (E0789), where the file is
written.
