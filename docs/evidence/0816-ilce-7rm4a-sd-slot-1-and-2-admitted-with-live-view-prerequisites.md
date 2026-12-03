# E0816 — ILCE-7RM4A 1.13 in QEMU `sony-a7rm4a`: both PCIe SD slots work — the card stall was the capture pipeline, and slot 2's sub-micro presence bit is byte 2 bit 6

Date: 2026-12-01. Offline only: QEMU on a Linux host, with the boot inputs of
[E0812](0812-ilce-7rm4a-qemu-first-boot-dmp-and-submicro-ui.md) and the reader of
[E0813](0813-ilce-7rm4a-rear-keys-menu-and-two-function-pcie-card-reader.md). The public 1.13
updater was read as data and never executed. No camera, physical SD card or USB device was
involved. Resolves the slot part of C818.

Labels: [C] confirmed by a run receipt, disassembly or test, [I] inference, [A] assumption.

## 0. Short answer

1. **The E0813 stall was not the card path [C].** On an admitted card, menu *Format → Slot 1 →
   Enter* shows `Formatting memory card...` and then sends no SD command (QEMU `sdcard_*`
   trace). The kernel has no task blocked in the MMC drivers (`sysrq w`). av-cam's LOGB shows
   the media change waiting in `EntryStMediaChgWait` → `PrepareOff` → `GuardIsWaitSetStatus`
   (`M_CLOCK`): it waits for the capture pipeline to change state.
2. **With three live-view prerequisites the stock firmware uses the card [C, 3/3].**
   `IDT_CAM` (this body's own `idt_cam.bin`), `LIVEVIEW_SOURCE=bars` and `EVSEL_LATE_US=500`
   are enough. The firmware:
   - programs VPH channel 51, so the bars chart appears under the full shooting OSD;
   - writes `PRIVATE/M4ROOT/MEDIAPRO.XML` (`systemKind="ILCE-7RM4A"`), `STATUS.BIN`,
     `PRIVATE/AVCHD/BDMV/{INDEX,MOVIEOBJ}.BDM`, the `CLIP`/`SUB`/`THMBNL`/`GENERAL` and
     `PLAYLIST`/`CLIPINF`/`STREAM` folders, and `AVF_INFO`;
   - shows SLOT 1 with **177** shots remaining (`3:2 60M FINE`).
3. **Exactly those three are required [C].** In 19 leave-one-out runs, dropping
   `LIVEVIEW_SOURCE`, `EVSEL_LATE_US` or `IDT_CAM` leaves the card unwritten. Dropping any of
   the other 16 options tried (the a6400 "F01" set, `IMAGER_THERMISTOR`, `IDT_REG_READBACK`)
   does not.
4. **Slot 2's presence bit is sub-micro slot A byte 2 bit 6 [C].** A sweep of byte 2 bits
   0–4, 6 and 7 for a card in `pcie-sd1` powered the reader only for bit 6. Bit 5, which E0813
   assumed by symmetry, was tried twice and has no effect. With bit 6 the driver initialises
   the card as `hw_id:0x1`, and the firmware writes the same tree to it (3/3).
5. **Both slots together [C, 1/1].** Slot 1 and slot 2 hot-inserted one after the other are
   both written, and the shooting screen shows SLOT 1 with 177 shots (slot 1 is the default
   recording medium).
6. **Open:** a full shutter press does not take a picture (the count stays 177); that is the
   capture pipeline, as on the a7 III (E0800, E0801). A card already present at cold boot was
   not re-tested with the prerequisites.

## 1. Inputs and changes

| item | value |
| --- | --- |
| repository | branch `qemu/ilce-7rm4a-sd-slots` on top of E0813 `b3893add` |
| `idt_cam.bin` (this body, packaged `sabin`) | `45ffdff1354dd236111572df69b63e902c3d4603e0a04016706de6b163794778`, 176,528 B; the ILCE-6400 / 7M3 file is `d21e2c0b…` |
| card | blank 4 GiB SDHC FAT32 (`qemu_media create-sdhc`), one qcow2 overlay per run |

Changes, all opt-in:

- `run.sh` `IDT_CAM`: the gate now also admits the ILCE-7RM4A 1.13 pair (av-cam `44e0c17b…`
  with kernel `8d028964…`), and for that pair only with its own `idt_cam.bin` (`45ffdff1…`).
  The hash is pinned per pair (`IDT_SHA`), and the other pairs keep `d21e2c0b…`. The file is
  loaded at PA `0x20152000`: this body's av-cam logs `[IDT]: IDT : Init NG : address =
  20152000` without it [C, run receipt]. A static literal for that address was not found in
  its av-cam; the address is computed.
- QEMU reader (E0813): a card in function 1 now sets slot A byte 2 **bit 6** (was bit 5).
- QEMU reader: with `sd-uhs-u3=on` the reader's SDHCIs advertise UHS-I and its cards Class 10
  / U3, as on `mmc0`. This is not used by the recipe below (see §3).

Recipe (E0812 + E0813 options plus the three prerequisites; cards inserted at run time with
QMP `blockdev-change-medium` on `pcie-sd0` / `pcie-sd1`):

```sh
MACHINE_NAME=sony-a7rm4a A6400_PACKAGED_DATA_DIR=<inputs> RUN_DIR=<new> ULOGIO= \
CRCDC_MODEL=1 PCIE_LINKUP=1 DFE_DDR_READY=1 DFE_DDR_LP=1 PCIE_ROOTPORT=1 REAR_CONTROLS=1 \
SUBMICRO_FRAMES=<inputs>/submicro-frames-powered.bin SUBMICRO_FRAMES_SHA=<sha> \
PCIE_CARD_READER=1 PCIE_CARD_READER_DEVICE=0x8750+0x8751 \
IDT_CAM=<inputs>/idt_cam.bin LIVEVIEW_SOURCE=bars EVSEL_LATE_US=500 \
QEMU_EXTRA="-icount shift=0,sleep=on -qmp tcp:127.0.0.1:<port>,server=on,wait=off \
  -drive if=none,id=pcie-sd0 -drive if=none,id=pcie-sd1" bash run.sh
```

## 2. Diagnosis of the E0813 stall

| run | change | result |
| --- | --- | --- |
| i1, i2 | Format on an admitted slot 1 card (i2 with `sdcard_*`/`sdhci_*` traces) | `Formatting memory card...`; no SD command after the mount-time reads (last: `CMD18 0x2820`, `CMD12`, `CMD13`); IRQ 240 count frozen at 55 |
| i2 | `sysrq w` during the stall | no task in `mmc_drv`/`mcmn_drv`; `liro-kliro_3` waits in `i2c_xfer` |
| i3 | + `TOUCHSCREEN=1` (I2C transfers complete) | same stall, so I2C is not the cause |
| i3 | LOGB decoded during the stall | `ConectMe 0xffffff01`, `EntryStMediaChgWait`, `PrepareOff`, `GuardIsWaitSetStatus`, `M_CLOCK` |
| i5 | card `speed-class=10` | same as E0813 (`----`, no write) |
| i4 | card U3 on the non-UHS reader | the card reports S18A (`card_ocr 0x1FFFF00`); three UHS-I attempts fail, then OSD `Unable to read memory card. Reinsert memory card. Slot 1` |
| i6 | `SD_UHS_U3=1` (UHS-I reader) | `UHS-I SDR MODE`, then after `CMD19` tuning the card stays in `sendingdata` and every following command times out (QEMU SDHCI tuning limit, not pursued) |
| i8 | `IMAGER_THERMISTOR IDT_REG_READBACK LIVEVIEW_SOURCE=bars` | `GetImagerTemperature` errors gone; `IDT : Init NG` stays; no write |
| i9 | + `IDT_CAM` (own file) | IDT error gone; `CS0/1 combination not found` and `HS_Root#3 wait timeout` remain; YUV layer off; no write |
| i10 | + the a6400 "F01" set (E0795 §4) | channel 51 programmed (`base=0x23400000`, 1066 lines); card written; SLOT 1, 177 shots |

The LOGB ring (PA `0x03085000`, `0x478000`) was decoded with an inferred layout. Each record
has `u32 size`, `u16 0x0083`, `u16 module`, `u32 sequence`, `u32 0`, `u16 level`,
`u16 kind`, `u32 line`, then 20 bytes of text or values, for `size + 16` bytes in total [I].

## 3. Which options are needed

Leave-one-out from the i10 set (16 F01 options plus `IDT_CAM`, `IMAGER_THERMISTOR`,
`IDT_REG_READBACK`): a card hot-inserted in slot 1, 70 s later the card overlay size. "Written"
means the overlay grew from 196,672 B to 8,454,144 B.

| dropped | written |
| --- | --- |
| `LIVEVIEW_SOURCE` | **no** |
| `EVSEL_LATE_US` | **no** |
| `IDT_CAM` | **no** |
| `SUBMICRO_LENS_POWER`, `EMOUNT_LENS`, `SHUTTER_EDGE_IRQ`, `CAMPIG_ENABLE_READBACK`, `SGC1_EVENT_A`, `WORK_DMA`, `DDRB_CONTROL`, `DFS_CONTROL`, `PERIPHERALS`, `CLKRST_MODEL`, `HDMI_PLUGGED`, `AUDIO_IO`, `P2S_CH1`, `PL330_DMA`, `IMAGER_THERMISTOR`, `IDT_REG_READBACK` | yes (each) |

The three together, without anything else from the list: written 3/3 (min1–min3), SLOT 1
with 177 shots and the bars chart.

## 4. Slot 2

| run | slot A byte 2 bit for `pcie-sd1` | reader powered / card written |
| --- | --- | --- |
| sd12 (E0813), slot2a, slot2b | 5 | no |
| s2bit16–19, 20, 23 | 0, 1, 2, 3, 4, 7 | no |
| s2bit22 | **6** | yes: `detect_uhs() hw_id:0x1`, `High Speed mode`, card written |
| fs2-1 … fs2-3 (final build) | 6 | yes, 3/3 |
| fboth (final build) | slot 1 bit 4, then slot 2 bit 6 | both written; SLOT 1, 177 shots |
| fs1-1, fs1-2 (final build) | — (slot 1 only) | yes, 2/2 |

The sweep used a temporary, uncommitted debug build that read the slot 2 bit from an
environment variable. The final build hard-codes bit 6, and the fs/fboth runs used that build.

## 5. Assumptions and limits

- [A] `LIVEVIEW_SOURCE=bars` and `EVSEL_LATE_US=500` are a6400 front-end models. Their
  register contracts were not re-derived from this body's images; they are required here by
  observation (§3). Their exact per-body contracts are the next item to confirm.
- [I] Which code reads slot A byte 2 bits 4 and 6 on this body is not identified. The
  link-mode-1 decoders of E0813 are idle (mode 0).
- [C] The remaining-shot count, 177, is the firmware's own computation for a 4 GiB card at
  `3:2 60M FINE`. It was not checked against the camera.
- The UHS-I path (`SD_UHS_U3=1`) fails in QEMU's SDHCI tuning emulation; the recipe uses High
  Speed cards.
- A shutter press did not record a picture.

## 6. Regression

- `tests/test_qemu_a7m3_liveview_prereqs.py` `RunShIdtCamGateTests`: the pinned default hash
  and the input and staged-copy checks are unchanged in meaning. A new test checks that the
  ILCE-7RM4A pair pins its own `45ffdff1…` file inside its own branch.
- `tests/test_qemu_a7rm4a_card_reader.py`: unchanged; it passes with the final build.
