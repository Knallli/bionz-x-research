# E9200 - ILCE-6700 (BIONZ XR / CXD90057) offline firmware 2.00 decrypt and partition identity

Date: 2026-11-27. The firmware acquisition is **strictly offline**: the official Sony
`BODYDATA.DAT` update file was decrypted and unpacked on the host. No camera, USB, SD,
flash, service mode, `/dev/mem`, Jiritsu or mode switch was used to obtain any firmware
byte. One earlier **read-only** USB identity query (PMCA-RE `info`, Mass Storage) is
recorded in §5 for provenance; it transferred no firmware and changed no camera state.

No firmware bytes are published. All inputs and outputs stay under the git-ignored
`artifacts/firmware/a6700-2.00/` directory; this record keeps names, sizes, hashes and
build strings only.

## 1. Why

The ILCE-6700 is a Sony **BIONZ XR** body, a different platform from the BIONZ X
(`CXD90045`) a6400/a6400A/a6100 that this repository targets. Before any BIONZ XR work
can be scoped, the firmware must be in hand and its identity fixed. The a6400A route
(E0643) used Jiritsu over USB to read live partitions from the running camera; this
record instead shows that the **official update decrypts offline** with the gen-4
(`CXD90057`) scheme, which makes a factory image available without touching the camera.

## 2. Inputs

| Input | Bytes | SHA-256 | Role |
| --- | ---: | --- | --- |
| `BODYDATA.DAT` (Sony ILCE-6700 update Ver.2.00, official download) | 1,024,017,848 | `d3c7db5b9b40c89b11ecf03addf0f6ff1d9b917acf9f55e46360462e86db847c` | `\x89UFU\r\n\x1a\n` container: `DATV`, `PROV`, `UDID`, `FDAT`, `DEND` chunks |

The `UDID` chunk lists 13 Sony USB product IDs the update accepts, including `0x0E76`
(the ILCE-6700 Mass Storage PID observed in §5). The `FDAT` chunk (~1.02 GiB) holds the
whole payload; sampled byte entropy was ~7.997/8, i.e. encrypted.

## 3. Decrypt and unpack

The gen-4 `CXD90057` FDAT scheme and its keys come from the `a7iv` branch of
[DavidBuchanan314/fwtool.py](https://github.com/DavidBuchanan314/fwtool.py), reused here
through [OlliV/fx30_fw](https://github.com/OlliV/fx30_fw) (`tools/decrypt_fdat.py`,
`tools/fdat_to_tar.py`, commit `bfebe07`). The same `CXD90057_k8` key that decrypts the
FX30 update also decrypts the ILCE-6700 update unchanged:

- block 0 first 512 bytes AES-128-ECB (common Sony key), remainder AES-256-CBC
  (`CXD90057_k8`); per-block `u16 checksum, u16 size|0x8000(last)` header; CBC IV in the
  chunk trailer.
- `decrypt_fdat.py BODYDATA.DAT fdat.bin` -> `header magic: b'UDTRFIRM'`,
  `ok, last-flag True bytes 1020017152`. Every block checksum matched.
- `fdat_to_tar.py fdat.bin firmware.tar` -> `version 2.00  model 0x20030001
  region 0x00000000`, firmware tar at `0x132200`, 1,018,763,264 bytes.

## 4. Partition identity

`firmware.tar` carries the Sony updater tree (`0100_config`, `0110_backup`,
`0300_partconf`, `0640_darwin`, `0650_prfile/PMBP`, `0700_part_image`, ...).
`0300_partconf/partinf.conf` (generated 2022/02/09) names the partitions; five partition
images are present under `0700_part_image/dev/`:

| Image | Bytes | Signature | partinf.conf role | SHA-256 |
| --- | ---: | --- | --- | --- |
| `nflasha3` | 32,762,880 | FAT (`mkfs.fat`) | SYSTEM (Main) | `19ea9c502eac74558cf296a02c3a78e555b6575929aff0e1ab7a72fbaf4602ed` |
| `nflasha5` | 248,637,568 | `WBI2` | Warm Boot Image | `f0f728ac06680e9e237383606d3b920ceebc94ee5a6bd5e00eba2929f88eba48` |
| `nflasha7` | 5,222,400 | ext (`0x53EF`) | Rootfs | `57d151c0fa87f0be54c541635b59bc4e5b2423c56ebdf51a50d6992a92bd4b52` |
| `nflasha8` | 25,008,128 | FAT (`mkfs.fat`) | CP Data | `f12fa3699da841786b9d55314c7e05c8fa27c2d1b60a0274e40026b4399a91ed` |
| `nflasha15` | 673,741,824 | ext (`0x53EF`) | usr | `8dfa61a10f3c91f39e13fc640ad022afcd697168a9d3a3d15353a0ad1e70f872` |

> **Partition inventory follow-up (2026-11-28).** [E9201](9201-a6700-camera-partition-capture-via-jiritsu.md)
> records 16 nonzero-size partitions, including the five update images above. Of the 11
> absent from the update, E9201 read ten from the camera and deliberately left the known
> `nflasha23` (PMBP, 64 MiB) unread under E0222.

Identity facts read from the images:

- **SoC:** `nflasha5` strings include `CXD90057`, `cxd90057`, `cxd90057_d/_xp/_e`, i.e.
  **BIONZ XR** (`CXD90057`), not the a6400's `CXD90045`.
- **Kernel:** `Linux version 4.9.337-scel+ (jp10239@dic-build-scm-u20-005) (gcc 6.4.0,
  Sony CE Linux 14.0.1.0) #1 SMP PREEMPT Sat May 24 03:39:03 JST 2025` (a6400 ran
  `3.0.27`, Sony CE Linux `8.2.6.0`).
- **Build:** `nflasha7` contains `32001_06.2025052401`; FDAT header `version 2.00`,
  `model 0x20030001`.
- **Jiritsu present as a partition (observation, not a live route):**
  `partinf.conf` lists `/dev/nflasha6` as **Jiritsu**, 25 MB. The partition exists in
  the BIONZ XR layout, but it was not read here and no live Jiritsu/Senser exchange on
  the ILCE-6700 was attempted or verified. The offline decrypt did not need it.

## 5. Read-only USB provenance (no firmware transfer)

`Sony-PMCA-RE` (`pmca-console.py info`, commit `a82f5ba`, the revision this repo pins in
E0508) over Mass Storage returned Model `ILCE-6700`, and Firmware `2.00`. The camera serial is
personal device data and is not recorded here. `info` resets the USB link and briefly
detaches the camera's SD volume; no vendor command beyond identity was issued.

## 6. Tooling

- Host: Python in a scratch virtual environment; `pycryptodomex`, `pyusb`, libusb.
- `OlliV/fx30_fw` `bfebe07` (decrypt/unpack scripts); keys/algorithm from
  `DavidBuchanan314/fwtool.py` `a7iv`; `ma1co/Sony-PMCA-RE` `a82f5ba`.
- Reproduce (inputs under `artifacts/firmware/a6700-2.00/`, both strictly local):

```bash
python decrypt_fdat.py BODYDATA.DAT fdat.bin
python fdat_to_tar.py fdat.bin firmware.tar
tar xf firmware.tar -C extracted 0700_part_image
```

## 6a. Offline Jiritsu/Senser presence (strings only, no hardware)

`7zz` (read-only) listed `nflasha15` and extracted two libraries into a scratch directory:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `lib/libJiritsu.so` | 233,416 | `f515adb30e562b98b5b4dfb4f9925221b78f8a2ccad1e8dfba62a42d4157db0e` |
| `lib/libsencore.so` | 385,520 | `62241744565abf87a683c94ea8e22357aaf3d5b10adecb0821f0a42192409ba7` |

Observation (strings only): `libJiritsu.so` names `JIRITSU_GET_FILE`, `GET_FILE2`,
`GET_FILELIST`, `GET_FILE_HASH`, `SET_FILE`, `SET_FILE2`, `SET_FILE_PATH`, the upload path
`/tmp/jiritsu/*` and `/dev/nflasha6`. `libsencore.so` names `senser_usb_mode_start`,
`senser_normal_mode_start`, `CORE_START MODE:SENSER`, `/ramdsk/dev/mode`, an RSA public-key
authentication path (`SEN_SSL_DecryptData_Using_RSA_PublicKey`) and `USB Event:
COMPLETE_AUTHENTICATION`. **Inference only:** the command set matches the a6400A. No
service-mode entry sequence, key or handler behavior for `CXD90057` was derived; no live
Jiritsu/Senser exchange was attempted. Service-mode entry on the ILCE-6700 remains
unverified (hazard H02), so no live partition read is scoped.

Offline disassembly (radare2, `libJiritsu.so` `f515adb3…`, **aarch64**, not the a6400's
ARM32; symbols `sym.adj_cmd_get_file` `0x9324`, `adj_cmd_get_file2` `0xa1b8`,
`adj_cmd_set_file2` `0x986c`, `get_jiritsu_area_filename` `0x8f1c` are present). Reading of
`adj_cmd_get_file` (observation, partial): in mode 0 it calls `sys_mount("/dev/nflasha6",
"/tmp/jiritsu")` and then opens a path from `get_jiritsu_area_filename(area_id)` (area table
of `0x22` entries, `/tmp/jiritsu/*.jit` names such as `tmmc.jit`). Inference: `GET_FILE`
reads named files from the mounted Jiritsu partition, **not** arbitrary `/dev/nflasha*`
block devices, so it is not a general read-only partition dump route on its own. Not
analyzed: the request-supplied suffix appended at `0x9460` (path-traversal behavior),
`GET_FILE2`, and any Senser entry condition. Offsets differ from a6400 and are not
transferable.

## 7. Boundaries and next

- **Proprietary.** `BODYDATA.DAT`, `fdat.bin`, `firmware.tar` and the extracted images
  are never committed, attached or published; cite hashes, sizes and build strings only
  (same rule as the dump-set hazard H01 in the firmware-dumps map).
- **Not an a6400 emulator input.** The repository's QEMU/Unicorn machines model BIONZ X
  (`CXD90045`, kernel 3.0.27, WBI1). The ILCE-6700 is BIONZ XR (`CXD90057`, kernel 4.9,
  WBI2). These partitions do not run on the existing machines unmodified; they are a
  research baseline, not a verified emulator payload.
- **Not fully walked.** The ext2/ext4 contents of `nflasha7` and `nflasha15` were not
  enumerated (no `e2fsprogs`/`debugfs` on the host); the `*.sum` integrity files were not
  verified against the images; whether a firmware newer than 2.00 exists was not checked.
- **Next boundary:** decide whether BIONZ XR is in scope. If so, walk `nflasha15`
  (`lib/`, main app) and `nflasha7`, and compare `WBI2` boot-image structure against the
  a6400 `WBI1` and against the FX30/A7 IV references before any emulator or camera step.
