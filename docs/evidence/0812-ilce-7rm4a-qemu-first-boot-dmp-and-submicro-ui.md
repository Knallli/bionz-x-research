# E0812 — ILCE-7RM4A 1.13 in QEMU `sony-a7rm4a`: first boot, four per-body poll contracts, `DMP_2D_Initialize`, and the body's own sub-micro frames

Date: 2026-12-01. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater package, which was read as data and never executed. No camera, USB device, SD card or
service mode was involved. Builds on the profile records
[E0570](0570-ilce-7rm4a-offline-sourced-profile.md), [E0645](0645-ilce-7rm4a-getmodelinfo-extcmd-chain-identical.md),
[E0646](0646-ilce-7rm4a-physical-usb-identity-and-getmodelinfo.md) and
[E0678](0678-ilce-7rm4a-usb-pids-are-bk4-preset-units.md). The method follows the ILCE-7M3
bring-up ([E0790](0790-ilce-7m3-qemu-boot-pcie-fe-dmac-dfe-ddr.md),
[E0792](0792-ilce-7m3-submicro-frames-and-off-by-key-power-off.md)). No address was taken from
that body or any other: every contract below was read from this body's own kernel and
`av-cam.bin`.

Labels: [C] confirmed by a run receipt or disassembly, [I] inference, [A] assumption.

## 0. Short answer

1. **The machine had never been booted. With no options it stops at the PCIe link poll [C].**
   2/2 boots hit `kernel BUG at arch/arm/mach-cxd900x0/pcie_ctl.c:428!` (`PCIe1 timeout_error`)
   at 0.82 s and 0.93 s. Both also print `CRCDC timeout:addr=f2a31000` at 0.213 s.
2. **Four existing opt-in models are enough to pass `DMP_2D_Initialize`, and each contract was
   confirmed in this body's own images [C].** The models are `crcdc-model`, `pcie-linkup`,
   `dfe-ddr-ready` and `dfe-ddr-lp`. With all four, 3/3 observer-free boots reach
   `DMP_2D_Initialize : 0` at about 0.81–0.84 s of guest time (wlan allocator line). They show no
   kernel BUG, Oops or panic and stay up past 65.9 s of guest time.
3. **This body does not need `fe-dmac-poll` [C].** On the a7 III, `pollingWait_Denali_0E8`
   reads Denali INT_STATUS through FE-DMAC channel 5. On this build it reads it directly:
   `0x63D29E64` is `ldr r0, [r0]; bx lr`.
4. **Without `dfe-ddr-lp`, one 2 s poll times out [C].** `pollingWait_Denali_060`
   (`0x637A33A8`, id 1, expecting `0x240000`) took its timeout branch after `0x1E8482` ticks.
   DMP moved from about 0.81 s to about 2.8 s (probe receipt, 1 boot each way). Across all
   linkup + DDR boots without LP, DMP fell at 1.31–1.36 s or 2.78–2.84 s (§5).
5. **The body's sub-micro frames are in its own warm-boot image at PA `0x034433A4` [C].** A
   CRC scan of this body's `nflasha5` finds exactly one A/C/B cluster. It sits at the same PA
   as the a6400 block of E0651. That is a scan result on this image, not a copied value.
   `qemu_packaged_inputs --body ilce_7rm4a` now pins it.
6. **With the powered frames and `pcie-rootport`, the original firmware draws its own screen
   [C].** The OSD shows "There is the latest software version. / Body: ILCE-7RM4A / Ver. 0.00 /
   Don't show this again. / OK". The 640×480 frame is identical in 3/3 boots (SHA-256
   `e2f93571…`). Without `pcie-rootport` the powered boot BUG()s at `pcie.c:841` after
   `pcie_slot_ctrl: can not open /sys/bus/pci/slots/2/power` (1 boot).

## 1. Inputs and tools

| item | value |
| --- | --- |
| host | Linux 7.0.0-44-generic, a KVM guest reporting "QEMU Virtual CPU version 2.5+", 16 vCPUs |
| repository base | `main` `0f1417c3` |
| QEMU | v11.1.3 `005c61c0…` via `setup-qemu.sh` + `patches/qemu-v11.1.3-sony-a6400.patch` (`79f9fd8c…`) + `qemu-overlay/`; `configure --target-list=arm-softmmu --enable-sdl --enable-plugins --disable-werror` (system pixman 0.46.4, SDL 2.32.10, slirp 4.9.1, libfdt) |
| observer | `emulators/qemu-a6400/tools/tcg_trace.c` built by `python -m tools.research.qemu_tcg_trace build` (the repository's gcc 15.2 `-Werror` build, `libtcg_trace.so` `875dede4…`) |
| updater | `Update_ILCE7RM4AV113.exe` `545fdf6cf5009a4d077e8626313974c9ba5ee3741039c3d976c15d85b1246aa1` (E0570) |
| container | `sony_updater_payload` → CAB at `0x71A2C` (`Update_ILCE7RM4AV113.cab` `5a17cb77…`, 368,793,670 B); `7z e` of `FirmwareData_ILCE7RM4AV113.dat` `13e10d77347e4fd079d6ceca381e7c9c9dd74dd6de3ab5e44b4c9b6c8c78238b`; `fwtool.py unpack` into a fresh directory |
| cross-check | the fresh unpack is byte-identical to the earlier E0570 extraction (partitions 3/5/7/15, `vmlinux.bin`, `av-cam.bin`, `initrd.img`) |
| kernel | `vmlinux.bin` `8d02896458cd8927d3122d72548852d274c21962f5130faba71361ad10f44905`, image VA base `0x60108000` (`linux_banner` `0x603D1028` − file offset `0x2C9028`), 24,514 kallsyms |
| `av-cam.bin` | 17,561,044 B, `44e0c17bde9477fca8e2b3b6c2b0c93f309491a78134a4ec230dceeecb9c49fa`, ORIL at VA `0x635C6000`; indexed with `tools.research.avcam_indexer index` (60,252 functions, 174 MMIO pages) |
| `mmc_drv.ko` | `/usr/kmod/mmc_drv.ko` `2db1e4a8bbafbeb7bbe9e292de4df18947c7231bd430b2a46c5c5a81a3915a6d` |
| mtools | `mcopy` 4.0.49 from the distribution `.deb`, extracted to user space (`apt-get download` + `dpkg -x`); no system change |

### 1.1 Packaged boot inputs (`qemu_packaged_inputs --body ilce_7rm4a`)

| output / partition | bytes | SHA-256 |
| --- | --- | --- |
| `nflasha3` /system, packaged | 30,492,672 in 50,331,648 | `2cee3124b893dc20de23158ffa5e18c86759273d73dc9f92c8f3a34e3039b6e1` |
| `nflasha5` /wbi, packaged | 35,200,864 in 62,914,560 | `a8a41120c2bc85bb17cd58d022a69bc3acfe067478647bc0815c39bd97fb70b7` |
| `nflasha7` /rootfs, packaged | 5,132,288 in 8,388,608 | `b21f288a0235466a52927d5dfdb8de665dab80d48d47b73b75c17523ba780c3b` |
| `nflasha15` /usr, packaged | 236,483,584 in 314,572,800 | `31523aac3c3f92db180fb50003a37e918f9a4d593766dd880650a60a131e51b8` |
| `emmc.img` | 2,147,483,648 | `9fb95b0713791eb4c0b60828291e184dc80bda93adf0bcd4bf3621e89847fcca` |
| `idt_cam.bin` | 176,528 | `45ffdff1354dd236111572df69b63e902c3d4603e0a04016706de6b163794778` |
| `setting.tar` | 1,464,320 | `26881c8b6dacfd69063e7e719d3e99adc754665ba7576b970349bc67e3944019` |
| `submicro-frames-packaged.bin` | 384 | `346921ff9dadd4176cca98d9d68b2dc2f0975384863d5fdfb2a8b3b98645ee9c` |
| `submicro-frames-powered.bin` | 384 | `af03f8b0b5920b2e7757bbc969d40d22446a63a7255de7d768ce6a1209cd31a4` |

The four packaged partitions were read back from `emmc.img` at `8 MiB + start` and are
byte-identical to the package. A second build into another new directory gave the same output
hashes. All inputs and outputs stay outside the repository.

## 2. Sub-micro frame scan of the packaged `nflasha5`

As in E0792, every section of the WBI was decoded with `tools.research.wbi_memory`. Every
offset whose first byte is `0x20/0x21/0x30/0x31/0x60` was tested with `verify_frame_crc`
(`src/a6400/execution/submicro_link.py`). Of 651 sections, 187 offsets pass, and exactly
one place has slot A, C and B at +0, +0x80 and +0x100:

| PA | type | content |
| --- | --- | --- |
| `0x034433A4` | `0x20` slot A | CRC ok, byte 28 = `0x01` [I: power lever ON, as read on the ILCE-7C and a7 III] |
| `0x03443424` | `0x60` slot C | CRC ok |
| `0x034434A4` | `0x30` slot B | CRC ok; TLVs `01`, `02`, `03` = `00 40 00 02` (hibernate), `0B`, `10`, `14` |
| `0x034435C8` | `0x21` CPU→micro A | CRC ok |
| `0x034436C8` | `0x31` CPU→micro B | CRC ok |

The PA equals the ILCE-6400 2.00 block (E0651). The ILCE-7M3 4.04 block sits `0x11000` lower
(E0792), so equal addresses are not a platform rule. The table keeps a separate
`ilce_7rm4a` entry, and the build still checks all three CRCs.

## 3. Contracts read from this body's images

### 3.1 Kernel (`vmlinux.bin` `8d028964…`)

| contract | where | read |
| --- | --- | --- |
| CRCDC | `0x6011FA94..0x6011FAD4` | `str 1, [0xF2A31000 + 0x30]`, `dsb sy`, then a counted poll of `+0x30` `tst #1`; prints `CRCDC timeout:addr=%p` (`0x60452901`) |
| PCIe controller table | `pcie_ctl_init` `0x60122E90` | `.bss` table `0x60500AC0`: ch0 DBI `0xF0140000`, ch1 DBI `0xF0180000`, ctrl = DBI + `0x20000` (`0xF0160000`, `0xF01A0000`) |
| PCIe link poll | `pcie_ctl_start` `0x60122B24` | reads ctrl via `0x601225D0` and `tst #0x40000000` at `0x60122BB4`; on timeout `printk` and BUG with line `0x1AB` (427) |
| PCIe INTA | `f_pcie2_dme_map_irq` `0x60121470` | `irq = ((ch + 0x1D) << 3) + ((pin − 1 + slot) & 3)`: channel 1 INTA → GIC 240 |
| kemco | boot cmdline | `pcie.ch0_enable=Y pcie.ch1_enable=Y` (both channels) |

### 3.2 `av-cam.bin` (`44e0c17b…`)

| function | address | read |
| --- | --- | --- |
| "DFE DDR3 Init" error log | `0x637A32E8` | references `IMG:DFE DDR3 Init osal_usleep Error %d` (`0x63F71FF4`) |
| `pollingWait_Denali_0E8(id, mask)` | `0x637A3328` | reads `0xFC01C0E8` through `0x63D29E64` (`ldr r0,[r0]; bx lr`, a direct read) until `value & mask`; timeout `0x1E8481` ticks; format `0x63F7201B` |
| `pollingWait_DdyPhy_F20(id)` | `0x637A3368` | reads `0xFC02CF20` until bit 0 is **clear**; same timeout; format `0x63F7204F` |
| `pollingWait_Denali_060(id, state)` | `0x637A33A8` | reads `0xFC01C060` until `(value & 0x3F0000) == state`; same timeout; format `0x63F72083` |
| LP command | `0x637A4070` | `+0x044 = 0`, `+0x05C = 0x20203`; then either `+0x070 = 0x30000`, `+0x060 = 0x16E`, wait id 0 for `0x330000`, or `+0x060 = 0x066`, wait id 1 for `0x240000` |
| tick source | `0x63D23F80` | `b.w 0x63783B44` |

Call sites seen at run time (probe receipt, §5): `Denali_0E8` id 0 mask `0x8` (from
the calls that return to `0x637A4018` and `0x637A4040`) and ids 1/2/3 mask `0x10000`. `DdyPhy_F20`
is called 10 times: ids 0, 1, 2, 3, 5, then 0, 1, 2, 3, 4. `Denali_060` id 1 with `0x240000`. The `avcam_indexer` call graph
lists 3 of the 5 `Denali_0E8` sites; the two mask-`0x8` sites came from the probe.

These are the register contracts the existing `dfe-ddr-ready` (`+0x0E8` bits 16|3,
`+0xF20` bit 0 clear) and `dfe-ddr-lp` (`0x066 → 0x24`, `0x16E → 0x33` in bits 21:16) models
implement. No machine code changed.

## 4. Commands

From `emulators/qemu-a6400`, with `I` the inputs directory and `R` a new run directory:

```sh
MACHINE_NAME=sony-a7rm4a A6400_PACKAGED_DATA_DIR=$I RUN_DIR=$R/<new> \
SUBMICRO_PAGE= ULOGIO= [CRCDC_MODEL=1] [PCIE_LINKUP=1] [DFE_DDR_READY=1] [DFE_DDR_LP=1] \
[PCIE_ROOTPORT=1 [PCIE_CARD_READER=1]] TIMEOUT=<s> bash run.sh < /dev/null
```

The sub-micro boots replace `SUBMICRO_PAGE=` with
`SUBMICRO_FRAMES=$I/submicro-frames-powered.bin SUBMICRO_FRAMES_SHA=af03f8b0…`. Screens were
taken with QMP `screendump` (`device=vph`, `head=0`) over `-qmp tcp:127.0.0.1:<port>`.
`run.sh` keeps its default `-icount shift=0,sleep=on`. `ULOGIO=` is empty because the default
path names a ZV-E10 file that this host does not have.

## 5. Results

All boots are observer-free unless marked. "Last" is the last kernel timestamp printed
before the timeout.

| options | boots | result |
| --- | --- | --- |
| none | 2 | BUG `pcie_ctl.c:428` at 0.82 / 0.93 s; CRCDC timeout at 0.213 s |
| `crcdc` + `linkup` | 2 | no CRCDC timeout, no PCIe BUG; LIRO `entry_main` 2/2, DMP 1/2 within 300 s of wall time; guest slow (≈ 5.5 s of guest time in 300 s) |
| `crcdc` + `linkup`, traced (`tcg_trace` probes) | 1 | `Denali_0E8` (id 0, mask `0x8`) and `DdyPhy_F20` (id 0) were each entered once; no later call of either was reached within 180 s of wall time (probes on entries only) |
| `crcdc` + `linkup` + `ddr-ready` | 3 | DMP 3/3 at 2.78–2.81 s; no BUG/Oops; last 12.8 s (300 s runs) and 65.9 s (360 s run) |
| + `rootport` | 2 | DMP at 1.31 / 2.80 s; last 65.9 s; no BUG/Oops |
| + `rootport` + `card-reader` | 2 | DMP at 1.35 / 1.36 s; last 65.9 s; `mmc_pci_sd_probe: Not found a corresponding slot` |
| + `rootport` + `card-reader` + `ddr-lp` | 1 | DMP at 0.81 s; last 65.9 s |
| `ddr-ready`, probes on entries and timeout branches, without / with `ddr-lp` | 1 + 1 | without: `t060` hit (r0 `0x1E8482`), DMP 2.84 s; with: no timeout branch hit for any of the three polls, DMP 0.81 s |
| **`crcdc` + `linkup` + `ddr-ready` + `ddr-lp`** | **3** | **DMP 3/3 at 0.81 / 0.84 / 0.81 s (about 21 s of wall time); 0 BUG/Oops/panic; last 65.91 / 65.92 / 65.90 s** |
| same + powered frames | 1 | `pcie_slot_ctrl: can not open /sys/bus/pci/slots/2/power: err=-2`, BUG `pcie.c:841` at 0.98 s, exception monitor |
| same + powered frames + `rootport` | 1 + 3 | no BUG/Oops; last 65.9 s; `pcie_slot_ctrl:write: err=-22`; OSD channel 53 gets 640×480 buffers (`lb 0x500`), `en144` 0x230 → 0x3000232; the screen of §0.6 in 3/3 (one boot dumped at 90 s and 180 s, two at 120 s; all four PPMs `e2f93571aebdbc3dce27fb6e67bd6dbcb7dae4ed17c26765a81d9eded538eea3`) |
| same + powered frames + `rootport` + `card-reader` | 1 | no BUG/Oops; last 65.9 s; same `mmc_pci` errors |

After DMP the final-option boots print `[HW_WRAPPER][ERR] Legacy_ops is NULL!! (hw_id = 1)`
and `mmc_pci_slot_get_target: Unused. ch = 1` at about 10.8–12.8 s. After that they print only
the periodic `AL_EMMC_SEQ … Software Tuning is forbiden for non-HS200 mode` warnings.

## 6. Observation, inference and limits

- **Observed:** outcome counts, serial logs, probe hits (entry registers and timeout branches),
  `tcg_trace` rings, the OSD frame and its hash.
- **Static:** every contract in §3 was read from this body's `vmlinux.bin` and `av-cam.bin`.
- **Inferred:** without `dfe-ddr-ready`, each 2 s poll spins on MMIO reads that end translation
  blocks under `-icount`, which explains the slow guest [I]. Slot A byte 28 = `0x01` means
  "power lever ON" [I]. "Ver. 0.00" (also seen on the a7 III, E0794, source untraced there):
  the packaged image carries no `1.13` value we could find. `/version.txt` on `nflasha7` is a
  build tag (`39103_07.2026013101`), which `backup.ko` reads through `version_file_read`. The
  updater's `libupdaterbody.so` exports
  `FlagFirmwareInformationHandler::setVersion(unsigned)`, `CompleteUpdate(...)` and
  `setModeID1`, and `backup.ko` has `backupfile_save_ID1` [C, static symbols and strings]. The
  displayed version is therefore most likely written by the updater when an update completes
  (into Backup ID1). A packaged image that the updater never ran on keeps the default 0 [I;
  the store and the reader were not disassembled].
- **Assumptions:** the DDR flags are constant and DFE DRAM is not modelled [A, the
  `dfe-ddr-ready` assumption]. The powered frames change only slot B TLV `0x03`, as in E0651 [A].
- **Not adopted:** `fe-dmac-poll` (§0.3). `pcie-card-reader`: the reader appears on the bus,
  but this body's `mmc_drv` (`1217:8520/8750/8751` in its ID table; `Slot 0` and `Slot 1` both
  "PCI Bus") does not bind it to a slot. The qemu-a7c/a7 III endpoint placement is therefore
  not this body's contract.
- **Host speed:** under `-icount` this host is slow, about 21 s of wall time to DMP with the
  final options and about 120 s without LP. Boots were run two to four in parallel. Each
  outcome was judged from its own log, not from wall time.
- The boot without frames was not checked for an `OFF_BY_KEY` power-off as in E0792.

## 7. Next boundary

- The PCIe SD slots. `mmc_drv` declares two PCI slots on this body. `pcie_slot_ctrl` slot 2
  power writes fail with `-22`, and `mmc_pci` reports both channels unused. The next step is to
  read this body's `mmc_pci` slot table and the endpoint placement it expects.
- The firmware-update notice ("There is the latest software version"). Find what decides
  this screen and the version it prints, then the next screen after `OK`, which needs rear
  keys.

## 8. Regression

- `tests.test_qemu_packaged_inputs`: 13 tests pass, including the new `ilce_7rm4a` entry test.
- `tests.test_qemu_a7rm4a_boot` (new): with the four options, the machine answers each poll
  of §3 with the exit value the firmware waits for. The default machine leaves every one
  unanswered: CRCDC bit 0 stays 1, PCIe ctrl bit 30 stays 0, Denali `+0x0E8` reads 0, F20 bit 0
  stays 1, and LP commands are plain storage.
- No QEMU source changed. The `ilce_6400` and `ilce_7m3` builder entries are unchanged.
