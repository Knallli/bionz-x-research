# E0893 - Shell and Wi-Fi tools on ILCE-6400 2.00 build 8.2.6.0 for script authors, and WL_REG_ON there

Date: 2026-12-10. Offline static analysis of firmware files. No camera, no emulator. The files come from one owner's read-only flash dump of an ILCE-6400 2.00 on build 8.2.6.0, the same partition set as the ILCE-6400 column of [E0707](0707-firmware-dump-sets-a6100-a6400.md). Nothing from the dump is committed. Updated the same day with one observation on the owner's physical camera (WiFiSync station mode, under "What this means for WiFiSync").

Labels: [C] confirmed from the files, [P] observed on the owner's physical camera, [I] inference.

This record fills the gap [E2763](2763-busybox-shell-and-wifi-tools-per-body-and-wl-reg-on.md) lists under "Not established" ("the ILCE-6400 8.2.6.0 file set was not listed"). It uses E2763's method and its rows, so the three builds can be read side by side. It does not change E2763.

## Short answer

- [C] BusyBox is v1.29.3 (built 2018-12-07) with 192 applets. It is the same file as the one the [WiFiSync universal study](../plans/wifisync-universal-study.md) lists for this build (SHA-256 prefix `e68d416a`).
- [C] BusyBox has a `udhcpc` applet, but no file or link named `udhcpc` exists anywhere on the root or `/usr` partition. A script reaches it as `busybox udhcpc`.
- [C] `/usr/sbin/pump` is a second DHCP client (functions `pumpDhcpRun`, `pumpDhcpRenew`, message `No DHCP reply received`). No `dhclient` or `dhcpcd` exists.
- [C] `wl`, `wpa_supplicant`, `wpa_cli`, `iw` and `dhd` are in `/usr/bin`; `dhcpd` (ISC 4.3.6-P1) and `pump` are in `/usr/sbin`.
- [C] There is still no `tee`, `head`, `awk`, `seq`, `stat` or `which`. `printf` exists, but only as an ash built-in, as on the ILCE-6400A. The ash built-ins are the same 40 as on the ILCE-6400A: no `command`, no `source`.
- [C] WL_REG_ON is port group 9, bit 18 here too: Backup units `0x00F905ED` = 9 and `0x00F905EE` = 18 in the owner's `Backup.bin` and `Backup.bak`. Sony's `initializePort_bcm4339` sits at the same offset (`0x6AA8`) with the same size (176 bytes) as on 8.2.5.7 and issues the same `/dev/gpio` ioctl `0xC0104702` with the same request layout and mode 17.

## Inputs

| Body                     | File                                                                        |       Bytes | SHA-256                                                            |
| ------------------------ | --------------------------------------------------------------------------- | ----------: | ------------------------------------------------------------------ |
| ILCE-6400 2.00 (8.2.6.0) | `nflasha7` (root file system, ext2)                                         |   8,388,608 | `f65cb8467e55f057309defc25466185ab0d847e21f2217d27068ebd32e482bd5` |
| ILCE-6400 2.00 (8.2.6.0) | `nflasha15` (`/usr`, ext2)                                                  | 314,572,800 | `70d2613fcd24b13cfc4d75e98f435171fdfc50a6bc64d408e2df42ffb8197064` |
| ILCE-6400 2.00 (8.2.6.0) | `/bin/busybox`                                                              |     396,600 | `e68d416a6cd5ce45714033593e41139ce07a2d1784aaae422db6ebd327c4904e` |
| ILCE-6400 2.00 (8.2.6.0) | `/usr/lib/libWlanResource.so`                                               |      35,204 | `8f7e405108ad69f7662795fcdcb04de8cd453dc6329170be63887dc48dea092e` |
| ILCE-6400 2.00 (8.2.6.0) | `Backup.bin` and `Backup.bak` of the settings partition (`nflasha2`, FAT12) |             | not published (camera settings)                                    |

Identity [C]: `/version.txt` is `38111_06.2021081003`, and the two image hashes equal the ILCE-6400 values in [E0707](0707-firmware-dump-sets-a6100-a6400.md) (section 6), which ties the set to the Sony CE Linux 8.2.6.0 kernel banner recorded there. `wl`, `wpa_supplicant`, `wpa_cli`, `iw`, `dhcpd`, `pump`, `dhd`, `cat` and `sysctl` each carry `GCC: (20181205 (Sony CE Linux 8.2.6.0)) 4.5.1` in `.comment`; BusyBox has no such string. `nflasha15` is taken to be `/usr` as in [E0001](0001-platform-and-loader.md) (`mount.conf`) and [E0014](0014-boot-selection-and-root-device.md) (`init`) [I for this build: not seen mounted].

## Method

1. Complete read-only walk of both ext2 images with `debugfs -R "ls -p <dir>"`, and `debugfs -R "stat <link>"` for each symbolic link target. This covers `/bin`, `/sbin`, `/usr/bin` and `/usr/sbin`, which E2763 lists, and every other directory of the two partitions, for the search for other DHCP clients. Files were copied out with `debugfs -R "dump ..."` into a scratch folder outside the repository.
2. BusyBox applet table, version and ash built-ins: E2763's Python, unchanged (its "Reproduce" block). The REA MCP string search (Ghidra 12.1.4 provider) was tried first. It returned the version string `BusyBox v1.29.3 (2018-12-07 16:14:33 JST)`, but its string inventory holds only a few of the packed applet names (no `udhcpc`, `dmesg` or `tail`), so it cannot give the table.
3. Tool versions: REA `search_strings` on each binary. Where REA's inventory had no version string (`iw`, `wl`), `strings` was used as a fallback.
4. `initializePort_bcm4339` (`_Z22initializePort_bcm4339v` in `.dynsym`, read with `readelf`): REA decompilation and procedure metadata (Ghidra) in place of E2763's capstone listing. The call targets, constants and request layout were compared with E2763's description.
5. Backup units read with the repository's `BK4PresetState.read_unit()` after opening the settings partition with `guest_vfat.VfatImage`. Only the two units below were printed, from both copies; `select_setting_backup` picks `Backup.bak` (higher save count) on this dump.

## Results

### Commands a script may expect [C]

The 8.2.5.7 column repeats E2763 where E2763 has the row; "not in E2763" marks rows this record adds.

| Command                                                             | ILCE-6400 2.00 (8.2.6.0)                      | ILCE-6400 2.00 (8.2.5.7), from E2763                                                          |
| ------------------------------------------------------------------- | --------------------------------------------- | --------------------------------------------------------------------------------------------- |
| BusyBox                                                             | v1.29.3 (built 2018-12-07), 192 applets       | v1.13.4 (built 2017-04-15), 90 applets                                                        |
| `tee`                                                               | absent                                        | absent                                                                                        |
| `printf`                                                            | ash built-in only                             | absent (no applet, no binary, no built-in)                                                    |
| `head`, `awk`, `seq`, `stat`, `which`                               | absent                                        | absent                                                                                        |
| `timeout`                                                           | applet, no link                               | absent                                                                                        |
| `tail`, `killall`, `wc`, `cut`, `sort`, `xargs`, `expr`, `readlink` | applets, no link                              | applets, no link in `/bin`                                                                    |
| `sysctl`                                                            | `/sbin/sysctl` (separate binary, 8,562 bytes) | absent                                                                                        |
| `ifconfig`, `insmod`, `rmmod`, `lsmod`, `route`                     | `/sbin` links to BusyBox                      | same                                                                                          |
| `dmesg`, `usleep`                                                   | `/bin` links to BusyBox                       | not in E2763                                                                                  |
| `sha256sum`, `md5sum`                                               | applets, no link                              | not in E2763                                                                                  |
| `cat`                                                               | `/bin/cat` separate binary (25,172 bytes)     | `/bin` link to BusyBox                                                                        |
| `udhcpc`                                                            | applet, no link anywhere                      | not in E2763 (no applet: [mods/wifisync/README.md](../../mods/wifisync/README.md), STA notes) |
| `udhcpd`, `dumpleases`, `dhcprelay`                                 | applets, no link                              | not in E2763                                                                                  |
| `pump`                                                              | `/usr/sbin/pump`                              | not in E2763 (present: same WiFiSync note)                                                    |
| `dhclient`, `dhcpcd`                                                | absent from both partitions                   | not in E2763                                                                                  |
| `wpa_cli`                                                           | `/usr/bin/wpa_cli`                            | `/usr/bin/wpa_cli`                                                                            |
| `iw`                                                                | `/usr/bin/iw`                                 | `/usr/bin/iw`                                                                                 |
| `wl`, `wpa_supplicant`                                              | `/usr/bin`                                    | `/usr/bin`                                                                                    |
| `dhcpd`                                                             | `/usr/sbin/dhcpd`                             | `/usr/sbin/dhcpd`                                                                             |

Wi-Fi and DHCP binaries on 8.2.6.0:

| File                      |     Bytes | SHA-256 prefix     | Version                                                                          |
| ------------------------- | --------: | ------------------ | -------------------------------------------------------------------------------- |
| `/usr/bin/wl`             | 1,150,237 | `3bedea84a29db43a` | no version string found [C]                                                      |
| `/usr/bin/wpa_supplicant` |   758,196 | `35c899cc11593780` | `wpa_supplicant v2.1-devel` [C]                                                  |
| `/usr/bin/wpa_cli`        |    56,048 | `384402015ee29673` | `wpa_cli v2.1-devel` [C]                                                         |
| `/usr/bin/iw`             |   119,232 | `3722bfd63bdbf97a` | 3.8 [I: the only version-shaped string; `iw version %s` is the format]           |
| `/usr/bin/dhd`            |   236,456 | `6c0996816824ec3e` | not read                                                                         |
| `/usr/sbin/dhcpd`         | 1,544,299 | `b345342e28e5689b` | ISC DHCP Server `4.3.6-P1` [C for the strings; I that the second is its version] |
| `/usr/sbin/pump`          |    66,129 | `e088f94f7584759b` | no version string found [C]                                                      |

`pump` [C]: its default configuration is `/etc/pump.conf`, its control socket is `/tmp_network/run/pump.sock`, and the `/usr` partition carries `lib/netconf/pump.conf`, `pump_dns.conf`, `pump_wired.conf` and `pump_wired_dns.conf`. Its symbol table names `pump.c`, `dhcp.c` and auto-IP helpers (`pumpAutoipRun`). Which Sony component starts it, and with which file, was not traced. None of Sony's twelve `/usr/wifi-scripts` names `pump` or `udhcpc` (`run_supplicant.sh` only prepares `dhcpd.leases`).

Links [C]: 56 links point to BusyBox: 42 in `/bin`, 13 in `/sbin` and `/usr/bin/mkfifo`. Every linked name is an applet. The other links in these four directories are `/usr/bin/ulogio` to `ulogio.elf` and the three `iptables` names in `/usr/sbin` to `iptables-multi`.

- `/bin`: `ash` `chgrp` `chmod` `chown` `cp` `cpio` `date` `dd` `dmesg` `echo` `egrep` `false` `fgrep` `grep` `gunzip` `gzip` `kill` `ln` `login` `ls` `mkdir` `mknod` `mktemp` `mount` `mv` `pidof` `ping` `ping6` `pwd` `rm` `rmdir` `sed` `sh` `sleep` `sync` `tar` `touch` `true` `umount` `uname` `usleep` `zcat`;
- `/sbin`: `freeramdisk` `getty` `halt` `ifconfig` `insmod` `lsmod` `pivot_root` `poweroff` `reboot` `rmmod` `route` `swapoff` `swapon`;
- `/usr/bin`: `mkfifo`.

BusyBox applets (192), as printed by E2763's Python:

```text
[ [[ acpid arch ash base64 basename beep blkdiscard blockdev bootchartd bunzip2 bzcat cat chgrp
chmod chown chroot cmp conspy cp cpio cut date dd dhcprelay dirname dmesg dnsdomainname dumpleases
echo egrep env expr factor fallocate false fatattr fgconsole fgrep flock freeramdisk fsfreeze fstrim
fsync ftpd ftpget ftpput fuser getty grep groups gunzip gzip halt hexedit i2cdetect i2cdump i2cget
i2cset ifconfig ifdown ifplugd ifup insmod ionice iostat ipneigh kill killall klogd link linux32
linux64 linuxrc ln logger login ls lsmod lsof lspci lsscsi lsusb lzcat lzma lzop md5sum mkdir
mkdosfs mke2fs mkfifo mkfs.ext2 mkfs.vfat mknod mkpasswd mktemp modinfo modprobe mount mpstat mv
nanddump nandwrite nbd-client nl nproc ntpd nuke partprobe paste pidof ping ping6 pivot_root pmap
poweroff powertop pstree pwd pwdx readlink reboot resume rev rm rmdir rmmod route run-init
scriptreplay sed setfattr setpriv setserial sfdisk sh sha1sum sha256sum sha3sum sha512sum shred shuf
sleep smemcap sort ssl_client stty svc svok swapoff swapon switch_root sync syslogd tail tar taskset
tc test timeout touch traceroute6 true truncate tunctl ubiattach ubidetach ubimkvol ubirename
ubirmvol ubirsvol ubiupdatevol udhcpc udhcpd uevent umount uname uniq unlink unshare unxz usleep
vconfig volname wc whois xargs xxd xz xzcat zcat
```

ash built-ins (40) [C]: `.` `:` `[` `alias` `bg` `break` `cd` `chdir` `continue` `echo` `eval` `exec` `exit` `export` `false` `fg` `hash` `help` `history` `jobs` `kill` `let` `local` `printf` `pwd` `read` `readonly` `return` `set` `shift` `test` `times` `trap` `true` `type` `ulimit` `umask` `unalias` `unset` `wait`. This is E2763's "both" list plus `history` and `printf`, the same set as the ILCE-6400A 1.01. Neither `command` nor `source` is a built-in.

### What this means for WiFiSync [I]

- `dhcp_client` in `mods/wifisync/wifisync_ap.sh` first tries `type udhcpc`, which finds nothing here unless ash runs unlinked applets by bare name, and then looks for `udhcpc` in the output of `/bin/busybox` run without arguments. That list should contain `udhcpc` on this build, so STA mode should take the `"$BUSYBOX" udhcpc` path without `static_ip`. This was not run on its own; see the next bullet.
- [P] 2026-12-10, on the owner's physical ILCE-6400 2.00 (8.2.6.0) body: WiFiSync (`main` at `37b4f88d0`, `build_wsl.sh` output `4b582710…`) in station mode, with no `static_ip`, joined a WPA2-Personal network and got an address by DHCP on its first ON (`/status` `mode sta`, `ap_rc 0`, `sta_fallback 0`). It kept the same address after two power-switch OFF/ON cycles. [I] Without `static_ip`, `up` has no route to an address except `dhcp_client`, so one of its two checks found `udhcpc`; which one, and the `udhcpc` lines in `ap.log`, were not read.
- The comment above `tune` ("nor the ILCE-6400's `printf`") holds for 8.2.5.7 only. `tee` is absent on all three builds, so the plain redirection `tune` uses is still the right approach.
- `wpa_cli` is present, so the `ap_completed` check is available on this build, as on 8.2.5.7.

### WL_REG_ON [C]

|                           | ILCE-6400 2.00 (8.2.6.0)           | ILCE-6400 2.00 (8.2.5.7), from E2763 |
| ------------------------- | ---------------------------------- | ------------------------------------ |
| `0x00F905ED` (port group) | 9 in `Backup.bin` and `Backup.bak` | 9 in all 11 presets                  |
| `0x00F905EE` (port bit)   | 18 (`0x12`) in both                | 18 in all 11 presets                 |
| `initializePort_bcm4339`  | `0x6AA8`, 176 bytes                | `0x6AA8`, 176 bytes                  |

The 8.2.6.0 function opens `/dev/gpio` with flags 2 (`O_RDWR`), stores 0 at request `+0`, the low byte of `Backup_read_4Byte(0x00F905ED)` at `+4`, of `Backup_read_4Byte(0x00F905EE)` at `+8`, and `0x11` (17) at `+12`. It skips the ioctl and calls `NetworkTraceRecordErrorWlanResource` with line `0x33F` when either byte is `0xFF`, otherwise it calls `ioctl(fd, 0xC0104702, &req)`. When `GetWifiCh()` returns 1 or 2 it then calls a local helper with 10,000 and then 1,000. This matches E2763's description of the ILCE-6400 2.00 copy, including the error-trace line. The library file differs from the 8.2.5.7 one (SHA-256 prefix `8f7e4051` against `1892e768`); the two function bodies were not compared byte for byte.

These two units are the only Backup values read for this record.

## Reproduce

```sh
img7=nflasha7.img; img15=nflasha15.img          # root and /usr partitions of the dump
debugfs -R "cat /version.txt" "$img7"            # 38111_06.2021081003
for d in /bin /sbin; do debugfs -R "ls -l $d" "$img7"; debugfs -R "ls -l $d" "$img15"; done
debugfs -R "dump /bin/busybox busybox" "$img7"
python - busybox                                 # E2763's Reproduce block, unchanged
debugfs -R "dump /lib/libWlanResource.so libWlanResource.so" "$img15"
readelf -W --dyn-syms libWlanResource.so | grep initializePort_bcm4339
```

`debugfs` opens images read-only unless `-w` is given. The `/usr` partition's `/bin` and `/sbin` are `/usr/bin` and `/usr/sbin` on the camera.

## Not established

- Whether ash runs unlinked applets by bare name (BusyBox's standalone-shell option), so whether a bare `udhcpc` works; and that `busybox` without arguments prints its applet list on this build. Neither was run on its own; on the camera one of the two let WiFiSync's `dhcp_client` find `udhcpc` (see "What this means for WiFiSync"), but which one is not known.
- Any behaviour: `udhcpc`, `pump`, `wpa_cli` and the rest were read for presence and version only.
- Which Sony component starts `pump`, with which configuration file, and whether a script can use it for STA mode. The `pump` of 8.2.5.7 was not read for this record.
- Versions of `wl` and `pump` (no version string in the files); `iw` 3.8 is an inference.
- The ILCE-6100 and ILCE-7RM3A, which the WiFiSync study lists with the same BusyBox file (`e68d416a`), were not read here; the applet table should be the same there [I].
- The kernel driver behind `/dev/gpio`, and whether the WL_REG_ON values in other owners' 8.2.6.0 settings match (only one dump was read).
- Other camera-side scripts in this repository were not audited for these commands.
