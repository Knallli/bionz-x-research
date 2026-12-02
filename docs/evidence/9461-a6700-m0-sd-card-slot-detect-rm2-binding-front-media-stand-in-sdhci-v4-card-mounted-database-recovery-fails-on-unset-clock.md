# E9461 - ILCE-6700 M0 memory card, cycles 1-3: SD slot decode (card detect, write protect, `/nondev/rm2` = mmca), opt-in SD slot model with a constructed card, the CP front-media notify stand-in, SD Host Controller v4 block count and 64-bit ADMA2; the firmware mounts the card, then its image-database recovery fails because the clock is unset

Date: 2026-12-02. Scope: static decodes, a hash-pinned host fixture, model changes in builds `g33`..`g39` (QEMU 10.0.0 `rc3` up to `g37`, QEMU 11.1.4 `q11.1.4` from `g38`), 9 AP-only LOOKAHEAD runs (`sd8-r1`..`sd15-r1`; `sd1`..`sd7` were pre-record probes whose overlays were deleted). Follows E9452 (PLAY showed "Keine Speicherkarte eingesetzt."). Continued in E9462.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Static decode: the removable slot [O]

- **Controller:** the udif table gives mmc0 = `0xF10D2000` (size `0x2000`), IRQ 212 = SPI 180 (E9284). `mmc_drv.ko` `mmc_hwconf_get_ipid` maps device 0 (mmca) to IP 0, the first udif MMC resource [I order]. The AP DTB has only an empty `emmc0` node.
- **Card detect** (`mcmn_drv.ko`):
  - `mcmnd_insmedia_arch_init` maps PA `0xF1388F44` (4 bytes, in the SCU block `0xF1388000`).
  - `mcmnd_insmedia_arch_getinsll` maps root ids to bits: `0x20` (mmca) bit 24, `0x21` (mmcb) bit 26, `0x10` (MS) bit 16. `0xA0`/`0xA1` are GPIO port 7 pins 6/2. `0xB0`/`0xB1` use Backup `0xF90853..56` (`0xFFFFFFFF` = constant 1).
  - The reader (`.text` `0xff78`) works by kind: 1 = register bit, 2 = `gpio_get_data_bit`, 3 = 0, 4 = 1. Bit 31 of the kind word inverts.
  - **SD is inserted when bit 24 reads 0 (active low)** (`FUN_001104a8`). Write protect for mmca is bit 25 (`getwpsw`: protected when the raw bit is set); for mmcb it is bit 27.
- **rm binding** (`mcmnd_rmcfg_init`; table at Ghidra `0x115354`, entries `{idx, kind, root, Backup key, name}`) with this body's Backup:
  - `D9013E` = 2: **mmca is slot 2 = `/nondev/rm2`**. This closes the E9294 open item: the run UART shows `Media DevicePath=[/nondev/rm2]` for media `0x1000`.
  - Others: `D9013F` = 3 (mmcb, slot 3), `D90141` = 1 (MS, slot 1), `D90142` = 2, `D90143` = 3.
- **Media-in event chain:**
  1. CP `FUN_00af2cac` (Thumb) allocates 7 bytes on `0x8028017C` and sends `{0x02, 0, 0, b3, b4, b5, b6}` to AP qid `0x8028017C`.
  2. The AP kernel thread `RMCMND-RM` (`mcmn_drv.ko` `FUN_00100eb0`) receives it. It logs the first one ("First Event From Front"), stores the last one, and forwards it to the notify id set by UIPC cmd 3 (`0x80AF618E`, from libInfraMediaDetect `ThreadRM`).
  3. libInfraMediaDetect `ParseInternalMessage` names the fields: b3 = EnFlag RM1/RM2/RM3 (bits 0/1/2); b4..b6 = rm1..rm3 `{hold bit 0, port_state bit 1, RemoveCnt bits 4..7}`.
  4. appFw `UIBIZ_KEY_MEDIA_INOUT*`, then libInfraMediaMount (the only importer of `mcmn_drv_setmediapower`), then power, then mount.
- **CP side, for M6 [O]:** caller `FUN_00af2bb2` keeps the media state at CP `0x019D71D4`. b3 = src+0x10; b4..b6 = `(old & 0x0C) | (src+0x11..0x13 & mask)`. It is called on state values 3/2/1 from `FUN_00af4c66` (BL sites `0xaf2c38`, `0xaf2c70`, `0xaf2c98`). The source of `src` is [U].
- **SD Host Controller v4** (`mmc_drv.ko`):
  - `mmc_hw_set_adma` (non-UHS-II path `0x281d0..0x28214`) writes the block size to `0x04`, **the block count as a 32-bit write to `0x00`**, the table address to `0x58`/`0x5C` and the mode to `0x0C`.
  - The UHS-II path uses `0x80`/`0x84`/`0x9C`.
  - The driver sets Host Control 2 bit 12 (Host Version 4 Enable, read-modify-write `|0x1000` at `0x141a8`) and bit 13 (64-bit addressing, `|0x2000` at `0x14164`).
  - Its ADMA2 table has 16-byte entries `{attr 0x21 | len << 16, addr lo, addr hi, 0}`, with the last entry `|2` (`0x2cd90..0x2ce10`).

## 2. Fixture and model changes

- **Card image** (`tools/research/a6700_sd_fixture.py`):
  - A sparse 4 GiB MBR + FAT32 SDHC image (`qemu_media.create_sdhc_fat32_image`): partition at LBA 8192, 64 sectors per cluster, label `SONY_SDHC`.
  - It holds `DCIM/100MSDCF/DSC00001.JPG` and `DSC00002.JPG`. These are generated 1920x1280 colour-bar test patterns with a number, baseline 4:2:2, with minimal Exif (Model "TEST PATTERN", DateTimeOriginal). No camera data and no photograph is used.
  - Deterministic; the image SHA-256 `e7929fc45472152685705c533544ba4edae304c7201a526ec02fea4029997f33` is pinned and re-verified by a rebuild.
  - JPEG SHA-256: `055471d791e1dbba1d958307901679c4fcecea9efb68502049d17bf1f99cd357`, `bddb7faa030a3a576a51f6ecbbe83a306f58a62d56b75cd32748bec05e4ffad2`.
- **`a6700_run`:**
  - With `A6700_SD=<image>` it adds `-drive if=sd,index=1,format=qcow2` on a per-run qcow2 overlay `sd.qcow2`. QEMU refuses a read-only SD drive, and savevm needs a snapshot-capable drive. A load run clones the snapshot dir's `sd.qcow2`.
  - The image is part of the identity inputs.
  - `A6700_QEMU_TRACE=ev1,ev2` adds QEMU trace events to the `--unimp` log (diagnostic).
- **`sony-a6700.c`** (all opt-in, default off):
  - `sd-slot`: a second `generic-sdhci` at `0xF10D2000`, IRQ SPI 180 (logged), with an `sd-card` on `IF_SD` index 1. The capabilities are an [A] copy of the eMMC controller's.
  - `sd-card-detect` (requires `sd-slot`): the SCU word `0xF1388F44` reads bits 24/25 = 0 (inserted, not protected); the first reads are logged.
  - `cp-front-media=<ms>`: a LOOKAHEAD stand-in for the CP front-media notify (section 1). One 7-byte `{02 00 00 02 00 02 00}` (EnFlag RM2, rm2 port_state 1 [A]) goes to AP qid `0x8028017C` at that guest time.
  - The SD slot sets `v4-blkcnt32=on`.
- **`patch_sdhci_v4_blkcnt.py`** (new, in `install_machine.sh`), adds property `v4-blkcnt32` (default false). With it:
  1. HC2 bits 12/13 are latched even though the slot is not UHS-I. QEMU otherwise drops every HC2 write.
  2. With v4 enabled, `0x00` is the 32-bit block count.
  3. ADMA2 with bits 12 and 13 walks the table as ADMA2-64.
  - Trees patched by the first version are migrated: the property order is restored so `patch_sd_emmc.py` stays idempotent. The first order made a reinstall define `adma64-16byte` twice, and `g38` aborted at class init (QOM duplicate property).

| Build | QEMU | SHA-256 | Change |
| --- | --- | --- | --- |
| g33 | 10.0.0 | `0ca8dbe568ec19a7715e97b99afd2f6bef370da7ecea9594d8bfe6262917e19d` | SD slot, detect with bit 24 = 1 (wrong polarity) |
| g34 | 10.0.0 | `5048846294149fcb0b2086fd834111bbbddf219555565911d347fd0b2e8e7e43` | polarity fixed (active low), detect/IRQ logs |
| g35 | 10.0.0 | `e7dd2bacf38a45395ec5ed32f3ce6e9d08e0d98070af8c7d139bb50bb12fdb36` | `cp-front-media` |
| g36 | 10.0.0 | `9cdbb5c4866f8e28369b48a97ae9add7c8ca0496cd0ab49867fb95b2322cde86` | `v4-blkcnt32` step 1 (no effect: HC2 write dropped) |
| g37 | 10.0.0 | `77a2c198372bf8e1287317ec5de9fc4b768b8c9031a6b2623d49b88140b881e9` | HC2 bit 12 latch |
| g38 | 11.1.4 | `52a240d0...` (deleted) | aborted at start: duplicate `adma64-16byte` |
| g39 | 11.1.4 | `990609c7f8b6aa602f4462e7aeff3745ae10937ebbe732e76ff13ce2b57d0f0f` | property order, ADMA2-64 under v4 + bit 13 |

Options `g35-opts.txt` (SHA-256 `52c402fd...`) = `g30-opts.txt` + `ap-keys=keys/ap-keys-play.txt,sd-slot=on,sd-card-detect=on,cp-front-media=16000`. Backup = E9451 key overlay (`0f5a8efe...`). Keys: ENTER 40 s, PLAY 56, RIGHT 70, RIGHT 80, LEFT 90, PLAY 100; each release follows 300 ms later.

## 3. Runs [O]

All runs load `first-screen-G7b` from their build's ladder, are observer-free, and end with verdict `budget`.

| Run | Build | Observation |
| --- | --- | --- |
| `sd8-r1` | g35 | "First Event From Front" at 16.0 s, card detect read 3x (`0x00000000`), SDHCI SPI 180 raised; `[MMC0][SD] ... BUS MODE: HIGH_SPEED`; dialog `dlg_avi023` "Wiederherstellung der Bilddatenbankdatei fehlgeschlagen." (image database recovery failed); shooting OSD shows a database `ERROR` icon; PLAY: `scr7105_0003_noimage` "Keine Bilder in dieser Ansicht.", `index[-1] num[0]`. The card overlay holds a corrupt `PRIVATE` tree written over the root cluster and the DCIM directory |
| `sd9-r1` | g36 | identical screens; 41 SD descriptors, all single-block |
| `sd10-r1` | g36 | `A6700_QEMU_TRACE=sdcard_*`: every CMD18 ends with CMD12 and no data. QEMU `sdhci_do_adma` ends a block-count-enabled transfer with `blkcnt` 0. The firmware then writes a fresh FAT and root over the image: it read zeros |
| `sd11-r1` | g37 | multi-block reads start (`mmca: mmca1`), but `mmcd_transnfer err` and 2 card re-inits follow, then `UNABLE_TO_USE_MS_RECORDING_MEDIA_SLOT1` and `dlg_med016`: the second descriptor was fetched at `+8` (ADMA2-32 stride) |
| `sd12-r1` | g39 | 11.1.4. Card mounted; 79 CMD25 writes, about 10 MB; the overlay FS is consistent and holds `DCIM` plus a new `PRIVATE/DATABASE/DATABASE.BIN` (9,670,656 bytes) and an empty `PRIVATE/M4ROOT`. The database has no file entries, and `dlg_avi023` and `noimage` remain. A single eMMC write timeout (`AL_EMMC_SEQ write_block_retry 1/3`) is new on 11.1.4 and recovered [O]; cause [U] |
| `sd13-r1` | g39 | gates on libmpr: `GetRepairTimeForReCreate` runs `FindDcfFolder` and `FindDcfObject`, then `Repair` runs `_Repair`. `ProvisionalRepairDcf` and `RegisterDcfRecordInfoOnSidb` are never reached |
| `sd14-r1` | g39 | return gates: `ReCreate`, then `CreateDBFile` = 0, `MkMultiDir` = 0, `MakeMediaPro` = 3. Inside it, `FUN_0025cde4` (MEDIAPRO writer) = 3. Final icount equals `sd13-r1` with a different gate set |
| `sd15-r1` | g39 | writer vtable `+0x348` (`0x161648`, the date-time formatter) returns `0x67`. Its buffer holds `000-00-...`: the LocalTime has year 0 |

## 4. Findings

- **The card is recognised, powered, initialised and mounted by unmodified firmware** [O]. The path: front-media notify, then card detect, then `mmc_drv` SD init (default then high speed), then `mmca1`, then rm2.
- Two QEMU SDHCI gaps blocked the data path; both are now opt-in on the SD slot only: the v4 32-bit block count, and v4 64-bit ADMA2. The eMMC controller is unchanged.
- **Recovery chain** (libmpr):
  - `_Repair` calls `ReCreate`. `ReCreate` creates `PRIVATE/DATABASE/DATABASE.BIN` (`sidb::CreateDBFile`), then `PRIVATE/M4ROOT` and `MEDIAPRO.XML` (`MakeMediaPro`). Only after both does it call `ProvisionalRepairDcf`, which registers the DCF files.
  - `MakeMediaPro` takes the time from `mpr::time::GetLTM`, a sync to `0x0090013D` served by the kernel module `udate.ko`. That reply is status 0 with year 0, so the XML date validation (`0x161410`) fails with `0x67`, and the MEDIAPRO, DCF registration and database steps all fail.
  - The DCF scanner itself accepts the fixture names [I]: `FUN_002001bc` needs 12 characters, 4 alphanumerics plus 4 digits, a non-zero number, and the extension. This was confirmed in E9462.
- **The clock is a CP-side need** (decoded in E9462). This Backup has the clock-set flag `0x900010` = 0.

## 5. Limits

- The SD controller capabilities, the stand-in content (RM2, port_state 1) and the send time are [A]. The real CP producer of `src` in section 1 is [U].
- The ADMA descriptor high word (4) is dropped by the ADMA2-32 path before `g39`. The DMA view aliases DRAM at 0, so the data lands at the same RAM [I].
- `sd1`..`sd7` (detect polarity and media gate traces) are not preserved as receipts; their findings are re-observed in `sd8-r1`.
- The eMMC write timeout in `sd12-r1` is a single, recovered event [O]; whether it repeats is not measured.

## 6. Commands

```text
venv/bin/python -m tools.research.a6700_sd_fixture        # pinned image, exit 3 on SHA mismatch
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-11.1.4 ~/qemu-a6700-build/q11.1.4   # g39 (g33..g37: rc3 + ninja)
export A6700_SD=$PWD/artifacts/tests/a6700-sd-fixture/card-4g.img A6700_BACKUP=$PWD/artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin QBIN=~/qemu-a6700-build/bins/g39-990609c7/qemu-system-aarch64
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g39.toml build    # boot-uart icount 145,058,138 = E9431 canonical
A6700_QEMU_TRACE=sdcard_normal_command,sdcard_app_command venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/sd12-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g39 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g35-opts.txt)" --gates artifacts/a6700-boot/gates/e9448_nav3_gates.txt --scanout --scanout-png --scanout-max-frames 4096 --budget 110 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
# sd13..sd15: same with --budget 12 and gates e9453_nav3_mpr_gates.txt / e9453_nav3_recreate_gates.txt / e9453_nav3_mp_gates.txt
```

Run overlays (`emmc.qcow2`) were deleted after each run; the `sd.qcow2` overlays are kept as receipts.
