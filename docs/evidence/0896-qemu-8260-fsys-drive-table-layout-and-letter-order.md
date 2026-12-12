# E0896: Emulator g_fsys drive-table layout and letter order (ILCE-6400 8.2.6.0)

2026-12-10. Emulator only for the drive-table read; updated the same day with one observation on the owner's physical camera (Limits). In the `sony-a6400` QEMU machine running the ILCE-6400 2.00 build (8.2.6.0) from the owner's own flash copy, Sony's Fsys drive table `g_fsys` had internal flash on `A:` and the SD card on `B:`: `A:` = `/dev/nflasha23`, `B:` = `/dev/mmca`. That is the reverse of the physical ILCE-6400 in [E0222](0222-physical-sd-volume-device-association.md) (`A:` = `/dev/mmca`, `B:` = `/dev/nflasha23`). The record layout E0222 used (letter at record +0x0B, device name at +0x954) holds here too, and the device name's length is the byte at +0x973. The WiFiSync drive lookup on branch `wifisync/sd-drive` relies on this layout and found the card on `B:`.

Labels: [P] observed on the owner's physical camera; [I] inference.

## Inputs (owner inputs, not committed)

- The owner's ILCE-6400 2.00 flash copy (build 8.2.6.0, body code 38111), staged as a QEMU eMMC overlay with Mod Loader v2. It comes from one body; its hashes and file names are not recorded here.
- `libInfraFsys.so` from that build: 411,504 bytes, SHA-256 `0cc7cd1f4cce3cbcc4359b3be9781bfb361f8cf828ec53cb703bee4a943e77c9` (the file pinned by the `ilce6400-fw200-8260`, `ilce6100-fwunk-8260`, `ilce6600-fw110-8260` and `ilce7rm3a-fwunk-8260` WiFiSync profiles). `g_fsys` is its exported `.dynsym` object at `st_value` 0xA9998, 32,424 bytes.
- A 4 GiB FAT card image inserted over QMP before the first guest instruction, with `100MSDCF/DSC00001.JPG` to `DSC00006.JPG` (21,003 to 25,988 bytes).
- Run settings as in the lane's `cmd.txt`: `-icount shift=0,sleep=on`, `SD_UHS_U3=1`, `PERIPHERALS=1`, `STILL_CAPTURE=1`, `LIVEVIEW_SOURCE=bars`, Wi-Fi over a passt stream netdev.

## Method

Read-only. For the `im.elf` process (the one that maps `/usr/lib/libInfraFsys.so`), the guest shell of the QEMU panel ran `busybox dd if=/proc/<pid>/mem bs=4 skip=<addr/4> count=<n> | busybox xxd -p`: the 26 drive pointers at `g_fsys`, then for each non-zero pointer the 16-byte record header and the 32 bytes at record +0x954. No ptrace, no call into Sony code, no write. Two boots:

| Run | Mod | `libInfraFsys.so` base in `im.elf` | `g_fsys` | Samples (guest uptime) |
| --- | --- | --- | --- | --- |
| a3-table | upstream WiFiSync (unchanged) | 0x04C2D000 | 0x04CD6998 | 2 (12.05 s, 109.97 s) |
| a3-sdb | WiFiSync from `wifisync/sd-drive` commit 396145909 | 0x06C91000 | 0x06D3A998 | 33 (13.80 s to 33.54 s) |

## Result

In every complete sample of both boots exactly `A:` and `B:` were mounted, with the same records:

| Letter | Record (offset from `g_fsys`) | Byte at +0x0B | String at +0x954 | Byte at +0x973 |
| --- | --- | --- | --- | --- |
| A | +0x15B8 | `0x41` (`A`) | `/dev/nflasha23` | 14 |
| B | +0x3EE8 | `0x42` (`B`) | `/dev/mmca` | 9 |

The record offsets were the same in both boots although `libInfraFsys.so` loaded at different addresses (`g_fsys` is base + 0xA9998 in both). In a3-sdb the last sample's `B:` record could not be read: the panel answered HTTP 503 as the run ended. The other 32 `B:` reads and all 33 `A:` reads match the table.

The WiFiSync build in a3-sdb, which reads these records (letter +0x0B, device +0x954, length +0x973) and takes the one drive whose device is `/dev/mmca`, logged `fsys_table 32424` (the object was found and mapped) and `sd_drive 66` (`B:`), then read `wifisync.cfg` from the card (`config_sd 1792`). It queued the six JPEGs; a host client synced all six and each file's SHA-256 matched the card. No `ws_sta.cfg` save was logged; that save is the mod's only Fsys write.

## Limits

- Emulator only for the table read. Whether the `A:`/`B:` order comes from the emulator (for example the time the card appears relative to the internal-flash mount) or from 8.2.6.0 itself is not known. [I] E0222's camera ran the 8.2.6.0 `libmpr.so` ([E0757](0757-opengate-a1-captured-libmpr-hooks-and-fast-loop-kit.md):15, `bb31351c…`, the 8.2.6.0 hash in `docs/plans/wifisync-universal-study.md:290`), and E0222's physical body had the card on `A:`.
- [P] 2026-12-10, the owner's physical ILCE-6400 2.00 (8.2.6.0) body, card in the slot from power-on: `main`'s WiFiSync (fixed `A:`, `build_wsl.sh` output of `37b4f88d0`, `4b582710…`) logged `config_sd 303` and `dcim_find_rc 0` at ON and served the card's photos. [I] So `A:` was the card on that body. `g_fsys` was not read there, and the drive-by-device build did not run there. So far the card on `B:` has been seen only in this emulator.
- One `libInfraFsys.so` (8.2.6.0). The 8.2.5.7, ILCE-6400A and ILCE-7M3 files were not read, and Fsys family B (ILCE-7C, ZV-E10) uses other structure offsets ([WiFiSync porting notes](../WIFISYNC_PORTING.md)). The WiFiSync lookup therefore reads the table only on this file and keeps `A:` on every other profile and on a body with no profile.
- Only the bytes named above were interpreted. The other header bytes and the rest of each record were not.
- The run logs stay outside the repository with the owner: they come from the owner's flash copy.
