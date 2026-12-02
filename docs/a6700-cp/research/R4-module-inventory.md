# R4: ILCE-6700 AP hardware blocks, drivers and emulator coverage (2026-12-02)

Scope: static, read-only. No QEMU, no build, no camera. Question: which AP (CXD90057) hardware blocks and
drivers exist, which does `sony-a6700` model, fake or lack?

Labels: **[O]** observed in a file I read, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 0. Inputs and how the counts were derived

| Input | Path |
| --- | --- |
| GPL DT sources | `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/arch/arm64/boot/dts/cxd/` (`cxd90057.dtsi`, `cxd90057-memmap.dtsi`, `cxd90057_set.dts`, `cxd90057_set2.dts`, `usb_ss.dtsi`, `spidev.dtsi`, `qemu.dts`, `fvp.dts`) |
| Sony UDIF platform table (non-DT blocks) | `.../drivers/udif/mach-cxd900xx/platform.c`, `include/mach/{platform,irqs,regs-*}.h` |
| Camera's own DTB (decompiled) | `artifacts/firmware/a6700-2.00/kernel/cxd90057.dts` (matches the GPL `.dtsi`; same bases and SPI numbers) |
| Module set | 120 `.ko` in `artifacts/a6700-boot/analysis/usr_full/kmod/` (E9321); load scripts `artifacts/firmware/a6700-2.00/rootfs7/sbin/initrc/insmod_drv1`, `insmod_drv2`, `usr_full/bin/{load_crypto_ko,load_fec_ko,usb_insmod}.sh`, `usr_full/wifi-scripts/*` |
| Emulator | `emulators/qemu-a6700/hw/arm/sony-a6700.c` (AP), `sony-a6700-cp.c` (CP machine) |

Conventions: DT `interrupts = <0 N 4>` is GIC SPI N, so INTID = N + 32. Sony's `irqs.h` uses INTIDs. The
GPL tree has **no** `cxd90057.dts` board file other than `cxd90057_set*.dts`/`_nfs*.dts`; "board dts" is `cxd90057_set.dts`
(adds `usb_ss.dtsi`) and `_set2.dts` (no USB, boot args). The GPL `.dtsi` marks all five `pcie_*` and `pcie_*_ep`
nodes `status = "disabled"` (the camera DTB too); the closed `pci_ep_cp.ko` still probes a bus-1 endpoint at boot
(E9202 section 4e), so the status flag is not the whole story [I].

Status words for the emulator column: **modelled** (QEMU device or contract-derived model, default on),
**stub** (storage-only or fixed-value window, no behaviour), **probe opt-in** (behaviour exists but only behind
a machine property, default off), **missing** (nothing but the `a6700-soc` read-zero/log-only catch-all, or no
mapping at all). "Log-only" catch-alls are counted as missing.

## 1. Catch-alls that every row below sits under (emulator)

| Window | Name in `sony-a6700.c` | Behaviour |
| --- | --- | --- |
| `0xF0000000`..`0xF1FFFFFF` (32 MiB) | `a6700-soc` | read zero, log every access, lowest priority (`create_unimplemented_device`, line 14947) |
| `0xF2000000`..`0xF5FFFFFF` | `a6700-f2` | same; added because `libgpe.so` DrawCompGpe1_core0 aborted on `0xF3400280` |
| `0xF6000000`..`0xF7FFFFFF` | `a6700-pcie` | same; added after `dw_pcie_read` aborted on `0xF7000000` (E9202 4f) |
| `0xDFFC0000` (+0x20000), `0xDFFE0000` (+0x10000) | `a6700-pcie-i-cfg`, `-range` | same; superseded when `pcie-ep=on` |
| `0xFE000000`..`0xFEFFFFFF` | `a6700-fe` + 16 MiB RAM `a6700.esram` | RAM wins (priority 1) |

Anything not in a row below is under one of these, so "missing" means "reads zero, writes ignored, access logged".

## 2. AP block table

Key to "loaded by stock?": **yes** = named in a stock init script (`insmod_drv1/2`, `usb_insmod.sh`, etc.);
"yes (mach)" = built into the kernel/UDIF (no module). "Source?" refers to the GPL tree.

| # | Block (dts node / base / IRQ) | Compatible | Driver | Source? | Loaded by stock? | Emulator status | Evidence | Needed for first frame? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | GIC-400 `interrupt-controller@f13A0000`; GICD `0xF13A1000`, GICC `0xF13A2000`, GICH `0xF13A4000`, GICV `0xF13A6000`; PPI 9 | `arm,gic-400` | built-in `irq-gic` (+ `mach-cxd900xx/gic.c`) | yes | yes (mach) | **modelled**: QEMU `arm_gic` rev 2, security ext, 448 SPIs; only DIST+CPU mapped, GICH/GICV not mapped [O] | E9202 | yes: every IRQ |
| 2 | ARMv8 generic timer (PPI 13/14/11/10, 2 MHz) | `arm,armv8-timer` | built-in | yes | yes (mach) | **modelled**: QEMU CPU timers wired to PPIs, `cntfrq` 2 MHz, `has_el3/el2` | E9202 | yes: kernel tick |
| 3 | PMU (SPI 240..243) | `arm,armv8-pmuv3` | built-in | yes | yes | **missing**: no PMU IRQ wiring in `sony_a6700_init` [O] | none | no (perf only) |
| 4 | UART0..4 `serial@f1000000+0x1000*n`, SPI 218..222 (INTID 250..254) | `arm,pl011`, `arm,primecell` | built-in `amba-pl011` | yes | yes (mach) | **modelled**: 5 x `pl011_create`, SPI `0xDA+i`, plus UART tap (host console) | E9202 | yes: console; UART3 is the Bluetooth HCI port (`/dev/ttyAMA3`, R3) |
| 5 | SPI0..4 `0xF1017000..0xF101B000`, SPI 193..197 | `arm,pl022`, `arm,primecell` (child `sony,cxd90057` spidev) | built-in `spi-pl022`, `spidev` | yes | yes (mach); no `/dev/spidev*` user seen (R3) | **missing** | none | no [I]: no AP user (R3 section 1) |
| 6 | I2C0 `0xF1012000` SPI 216; I2C1 `0xF1013000` SPI 217 | `snps,designware-i2c` | built-in `i2c-designware` | yes | yes (mach); `ioexp.ko`, `indctr.ko` use I2C (R3) | **missing** on AP (CP machine has plain storage `cp-i2c`) | none | [U]: `ioexp.ko` init is in `insmod_drv2`; no boot-screen dependency shown |
| 7 | SCU `scu@F1388000` (size 0x2000): clock `0x0..0x300`, reset `0x300..0x380`, OCTRL, WDT_MISC `+0x3A0` | `cxd900xx,scu`, `syscon`, `simple-mfd`; `cxd,900xx-clock`; `cxd900xx,reset` | built-in `clk-cxd-900xx`, `reset-cxd900xx` | yes | yes (mach) | **stub**: `a6700-scu` 4 KiB, set/clear alias storage (+0/+4/+8) [O]; PLL readiness handled as a separate contract (E9208) | E9202, E9208 | yes |
| 8 | PBL hwtimer ch0..3 `0xF1042000+0x1000*n`, INTID 232..235 (SPI 200) | none (UDIF table, `hwtimer.c`) | built-in `hwtimer.c`; **removed from the table when `ARCH_CXD900XX_QEMU`/`FVP`** (platform.c line 59) | yes | yes (mach) | **modelled**: `a6700-timer`, 4 ch, 4 MHz base, always created | E9208, E9211 | yes: boot PLL/timer spin |
| 9 | PBL ADC `0xF1040000..0xF1041FFF`, INTID 264/265 | none | closed (`input.ko` path [I]) | no | yes (`input.ko`) | **probe opt-in** (`adc-complete`); released value `0x3FF` is derived, latency assumed | E9212-area, see source comment | likely: key scan by av-cam (all keys read pressed otherwise) |
| 10 | WDT: timer ch16 `0xF1052000`, INTID 230 (`WDOG_INT`) / 231; `WDT_MISC` `0xF13883A0` | none | built-in `wdt.c` | yes | yes (mach) | **missing** on AP; CP machine has plain storage, **expiry not modelled** | CP source comment | no |
| 11 | GPIO ports 0..18 `0xF101D000+0x1000*n`, INTID 88..111 (+218/219) | none (UDIF `gpio-sn.c`, `CONFIG_CXD_GPIO`) | built-in | yes | yes (mach); also `gpioctrl.elf` via `/dev/mem` | **probe opt-in** (`gpio-model`): port latches, port 17 drives 26 IRQ lines; INEN/FUNC not gating; key polarity undecoded | E9212 | likely: FUSB VBUS, key GPIOs, CP handshake P17.4 |
| 12 | SIO ch0..2 `0xF1005000+0x1000*n`, INTID 261..263 | none | closed (user of UDIF `sio`) [U] | no | [U] | **missing** | none | [U]; AP user not identified; CP uses SIO for Bonobo/audio (R3) |
| 13 | LDEC `0xF1055000`, INTID 224 | none | closed `ldec.ko` | no | yes (`insmod_drv2`) | **missing** | none | likely [I]: on the a6400, `im.elf` decompresses UI atlases through `/dev/ldec` (map: a6400 L3 record); same module is loaded here |
| 14 | MS (Memory Stick) `0xF10D1000`, INTID 220 | none | closed `ms_drv.ko`, `msen_drv.ko` | no | yes (listed; `msen_drv.ko` not in the captured set) | **missing** | none | no |
| 15 | SDIF0/1 `0xF10D2000`/`0xF10D4000`, INTID 212/214; MMC `0xF10D8000`, INTID 210 | none | closed `mmc_drv.ko`, `sata_drv.ko` (listed), `mmc_core.ko` (Wi-Fi SDIO) | no | yes (`mmc_drv.ko`) | **missing** | none | no (SD card, Wi-Fi) |
| 16 | eMMC0 `emmc0` / UDIF `emmc0` `0xF10D6000` (+0x2000), INTID 208 (SPI 176); vendor page `0xF10D7000` | `arasan,sdhci` (empty DT node) | closed `emmc.ko` ("arasan_sdhci.c") | no | yes (`insmod_drv1`: `emmc.ko tbl=... tune_en=0`) | **modelled**: QEMU `generic-sdhci` (caps `0x156CC8B0`, ADMA2-64 16-byte patch) + patched `emmc` card with boot-config `0x08`, EXT_CSD rev 8; `0xF10D7000` unidentified | E9202 | yes: rootfs, `/setting`, `Backup.bin` |
| 17 | crypt-emmc regs `0xF10E0000` (0x1000) + PIO window `0xF8000000` (64 MiB) | none (UDIF `cmmc`) | closed `crypt-emmc.ko` | no | yes | **stub**: regs are storage, window RAM or tracking MMIO (`crypt-window-wait` opt-in); no AES-XTS, key = zero OTP | E9202 4d | yes: eMMC reads (pass-through) |
| 18 | DMA330 x2 `mdma@F1056000` SPI 80..87, `mdma@F1057000` SPI 113..120; Sony abort INTIDs 144/177 | `arm,pl330`, `arm,primecell` (mdma1 `ok`, mdma0 `disabled`) | closed `dma330.ko` (`phy_inst_area=0x4102E4000`); in-tree `pl330.c` is not the one used | partial (`pl330.c` exists, `dma330.ko` is Sony's) | yes (`insmod_drv1`) | **modelled**: QEMU `pl330` x2 (logging patch), DMA view aliases DRAM at 0; abort IRQs not wired [O] | E9202 | yes: eMMC DMA |
| 19 | DDRC `0xF105A000+0x1000*n` (4), DDR PHY `0xF105E000+...` | none (UDIF `ddrc`) | built-in `ddr.c` (PM) | yes | yes (mach) | **stub**: `a6700-ddrc` 16 KiB storage; DDR PHY under catch-all | E9202 | no |
| 20 | USB wrapper `usbs`: `ss_usb` `0xF1080000` (0x1000), `phy_cr` `0xF10A0000` (0x1C000) | `cxdchip,dwc3` | built-in `dwc3-of-cxd.c`, `cxd-phy.c` | yes | yes (mach) | **stub** (`a6700-usbphy` 4 KiB storage at `0xF1080000`); `phy_cr` missing | E9202, E9283 | no (USB not needed for screen) |
| 21 | DWC3 core `usb@0` `0xF10C0000` (0x11000), SPI 184 (INTID 216) | `snps,dwc3` | built-in `dwc3` + closed gadget stack (`usb_f_uvc`, `usbg_*`, `usb_extcmd`, `usb_portMonitor`, ...) | partial | yes (`usb_insmod.sh`; `insmod_drv2` lists `usb_portMonitor`, `usbg_sen`, `usb_extcmd`) | **probe opt-in** (`dwc3-gadget`): `cxd90045-dwc3` device at `0xF10CC000` only; xHCI/host range unmodelled | E9283 | no |
| 22 | FUSB OTG `fusb_otg` (extcon, no reg), `fusb_dwc3regs` `0xF10C0000` (0x11000); FUSB gpio page `0xF102E000` = GPIO port 17 | `linux,extcon-fusb_otg`, `snps,fusb_dwc3regs` | built-in `drivers/usb/f_usb/` | yes | yes (mach) | **missing** (GPIO page covered by row 11) | E9212 | no |
| 23 | PCIe `pcie_i` ctrl `0xF7000000` (0x380000), cfg `0xDFFC0000`, PHY `0xF11C0000`, SPI 166 (INTID 198) | `snps,dw-pcie`; EP twin `cxd900xx-pcie-ep` | built-in `pcie-designware*.c`, `pcie-cxd900xx-ep.c`; **closed** `pci_ep_cp.ko`, `pci_ep_zq.ko`, `pcieatu.ko`, `pcie-if.ko` | partial (DW core + `pcie-cxd900xx-ep.c` yes; the four `.ko` no) | yes (`insmod_drv2`); `pci_ep_zq.ko` is **not in the captured 120** | **probe opt-in** (`pcie-ep=on`): DBI storage + RW1C/gen3 sub-contracts, PHY at `0xF11E0000` (LTSSM/link-up/PERST/ASPM bits), a bus-1 endpoint (1556:1100) for `pci_ep_cp` | E9202, E9259, E9337, E9344, E9349 | likely for M5 (AP<->CP link); not for M0 [I] |
| 24 | PCIe `pcie_m0` `0xF6800000` SPI 168; `pcie_m1` `0xF6C00000` SPI 170; `pcie_c` `0xF7400000` SPI 172; `pcie_n` `0xF6400000` SPI 174 (+PHYs `0xF1140000/80000/F1200000/F1100000`) | `snps,dw-pcie` | same as row 23 | partial | disabled in DT; [U] if any is brought up | **missing** (log-only `a6700-pcie` window) | E9202 4f | no (peripheral/ expansion ports) [I] |
| 25 | PCIe DMA channel 0 `0xF7380000` (DMA_OFFSET `0x380000`), INTID 198 | none | **GPL** `drivers/misc/pciedma/` -> `pciedma.ko`; closed `pcie-if.ko` is the consumer | **yes** | yes (`insmod_drv2` first line) but **`pciedma.ko` absent from the captured set** (NEXT_SESSION section on pci_ep_zq) | **probe opt-in** (`pciedma=on`, needs `pcie-ep`): ch0 only, bank A/B issue, fail-closed copy, errors at bit 16+q | E9249, E9396 | M5 yes (AP<->CP descriptor path); M0 no |
| 26 | SPAcc crypto `spacc@F7FC0000` (0x40000), SPI 189 | `snps,designware-elpmem` | closed `elppdu/elpmem/elpspacc/elpspaccusr/crypto_kapi.ko` | no | yes (`load_crypto_ko.sh`, on demand) | **missing** | none | no [I] |
| 27 | FEC `fec@F10DA000` (0x2000), SPI 191 | `dev,fec` | closed `dev_fec.ko`, `drv_fec.ko` | no | yes (`load_fec_ko.sh`) | **missing** | none | no [I] |
| 28 | eSRAM `0xFE000000` 16 MiB (UDIF `ESRAM`) | `iomap` DT node | n/a | n/a | yes (mach) | **modelled** as RAM (priority 1 over the catch-all) | E9202 | yes: boot code/IPC buffers |
| 29 | Fuse/OTP `0xFFFFB000` (key bytes `0xFFFFB800..BBFF`) | none | read by `crypt-emmc.ko` | no | yes | **stub**: read-only zeros, never a guessed key | E9202 | yes (reads must not abort) |
| 30 | GPE0/GPE1 (graphics/2D engine) `0xF3090000` / `0xF3190000`, INTID 54/55 and 56/57 | none | closed (`liro.ko` -> `av-cam.bin`; `libgpe.so`, `grm_gles.ko` listed but absent) | no | `liro` loaded by `im.elf` [O E9207]; `grm_ma.ko` yes, `grm_gles.ko` listed, not captured | **probe opt-in** (`gpe-execute`, `sfifo-complete`, `gpe-draw`): C-FIFO packet execution, PE-unit sync, S-FIFO ack; FIFO-only by default | E9206, E9207, E9210 | **yes**: the one clear draw today comes from here |
| 31 | SYSV frame clock `0xF3402000`, INTID 69 (SPI 37) | none | closed (`av-cam.bin`) | no | via `av-cam` | **probe opt-in** (`sysv-clock`): free-running counter/phase, 16.67 ms tick is a placeholder, not a verified rate | E9212 | yes: frame loop / VD |
| 32 | Camera front-end and media blocks `0xF2000000..0xF5FFFFFF` (e.g. CamPig `0xF3000000`, CamCore `0xF3010000`, RCRAW `0xF3031000`, clock/reset `0xF3400000`, `0xF3410000`) | none | closed (`av-cam.bin`, CP firmware) | no | via `av-cam` | **missing** on AP (`a6700-f2` log-only). CP machine models them as plain storage windows (AIF, CAMTDL, F348, ZPD) | E9202 comment; CP source | boot screen: unlikely [I]; live view: yes |
| 33 | NIC bridge `0xF1500000` (`CXD900XX_NIC_BASE`, `regs-smc.h`, SMC calls 1..3) | none | built-in `drivers/misc/nic.c` (`CONFIG_NIC_CXD900XX`) | yes | yes (mach) | **missing** (SMC/EL3 service is the image's own EL3 stub; NIC window under catch-all) | none | [U] |
| 34 | AP side of the CP link: GPIO P17.4 handshake, `pcie-if` doorbell P18.8/P18.9, `cp-link` chardev | none | closed `pcie-if.ko`, `pci_ep_cp.ko` | no | yes | **probe opt-in**: `cp-stub`, `cp-peer` (fire-and-forget acks), `cp-link-dev` + `cp-link-bell` (E9376), `cp-link-pull`; default off | E9249, E9376, E9395 | **yes for M5**; M0 waits on CP display rows (R3 section 5) |

**Counts (34 AP rows):** modelled 7 (rows 1, 2, 4, 8, 16, 18, 28), stub 5 (7, 17, 19, 20, 29), probe opt-in 8
(9, 11, 21, 23, 25, 30, 31, 34), missing 14 (3, 5, 6, 10, 12, 13, 14, 15, 22, 24, 26, 27, 32, 33).

## 3. CP machine (`sony-a6700-cp`), AP-visible contract only

Not a DT-described SoC: layout is from `tomco.txt` memcfg and CP firmware decode. Default behaviour is
**fail closed** (catch-all `cp.unmapped` exits with status 2 on first touch, priority -1000). All items are [A]/[I]
unless the source comment says [O].

| Block | Base | Status |
| --- | --- | --- |
| GIC-400 (CBAR `0xF13A0000`), PL011 `0xF1000000` | same bases as AP | modelled (QEMU) |
| SCU `0xF1388000`, clock `0xF5400000` (64 KiB), pipeline `0xF5410000`, WDT `0xF1052000`, PCIe PHY `0xF11C0000`, I2C `0xF1012000`..+5 pages, ADC `0xF1040000/1000`, HS/Bonobo `0xF4800000`, dev `0xF483/484/485/493`, DMA `0xF1056000/7000` | listed | **stub** (plain storage, no hardware-set status bits; WDT expiry not modelled) |
| PBL timer compare IRQ (INTID 413) | n/a | probe opt-in (`cp-timer-irq`) |
| PCIe DMAC `0xF6780000`, INTID 403 | | stub; probe opt-in `cp-dmac-model` (E9239 contract C1..C16) |
| OSPI (Adam link) `0xF1054000` | | model present, opt-in [see source] |
| AIF/CAMTDL/F348/RDCL ports, ZPD `0xF5800000` | `0xF3411000`.. | stub storage windows, opt-in groups (E9228, F23) |
| CP link ring `0x03F80000`, AP page `0x403F80000`, INTID 290/289 | | probe opt-in (E9376, E9395) |
| CP loader mode `cp-loader-exec` (AArch64 EL3 `0xFE049000`) | | probe opt-in |

## 4. Kernel modules (120 captured) vs. hardware

Totals [O from the file listing]: 120 `.ko` captured (E9321). Stock scripts name more than were captured:
**`insmod_drv2` names 9 modules absent from the 120**: `pciedma`, `pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`,
`emg`, `sata_drv`, `msen_drv` (confirmed against `ls usr_full/kmod`, and NEXT_SESSION lines 160-172/308). `insmod_drv1`
loads 4 from the initrd (`devno`, `dma330`, `crypt-emmc`, `emmc`).

Grouping by hardware (loaded = named in a stock script unless noted):

| Group | Modules (captured) | Hardware | Emulator state |
| --- | --- | --- | --- |
| Boot storage | `devno`, `dma330`, `crypt-emmc`, `emmc` | rows 16-18 | load and run (E9202) |
| IPC/OS shim | `osal_utm`, `osal_uipc`, `osal_ulogio`, `utimer`, `backup`, `dmm`, `udate`, `kikilog`, `upm`, `icdt` | no own register block (software services over kernel/DRAM) | run in the emulator as far as the boot reaches (UIPC boundary E9212); `liro` loaded by `im.elf` |
| PCIe/CP link | `pcie-if`, `pci_ep_cp`, `pcieatu` (+ absent `pciedma`, `pci_ep_zq`) | rows 23, 25, 34 | `pci_ep_cp` probes; `pciedma`/`pci_ep_zq` missing -> E9202 stop |
| Video/graphics | `liro`, `grm_ma`, `stream`, `stream2`, `ldec`, `codec_drv`, `mcmn_drv` (+ absent `grm_gles`) | rows 13, 30, 32 | GPE modelled opt-in; `ldec`, codec missing |
| Input/indication | `input`, `ioexp`, `indctr` (+ absent `accel`, `mag`, `emg`; `compass` has 0 functions) | ADC row 9, I2C row 6, GPIO row 11 | ADC/GPIO opt-in, I2C missing |
| USB | `usb_portMonitor`, `usbg_sen`, `usb_extcmd`, `usb_buspwr`, `usbg_buspower`, `usb_current`, `usb_f_uvc`, `usb_f_mass_storage`, `usb_f_uac2`, `usbg_stillimage`, `usbg_storage`, `g_*`, `libcomposite`, `xhci-*`, USB-class modules | rows 20-22 | `usb_portMonitor` init fails with ENOMEM (E9205); DWC3 only opt-in |
| Storage bus | `mmc_drv`, `ms_drv`, `nvme-core`, `nvme`, `sd_mod`, `sr_mod`, `scsi_mod` | rows 14, 15 | missing |
| Crypto | `elppdu`, `elpmem`, `elpspacc`, `elpspaccusr`, `crypto_kapi`, `arc4`, `ccm` | row 26 | missing |
| FEC | `dev_fec`, `drv_fec` | row 27 | missing |
| Wi-Fi/net | `bcmdhd`, `mmc_core`, `mmcioWrapper`, `wlanIrq`, `wlanMemoryAllocator`, `cdc_*`, `r8152`, `asix`, ... | SDIO via row 15; BT on UART3 | missing (not boot-critical) |
| Audio/V4L2 | `snd*`, `videodev`, `videobuf2-*`, `v4l2-*` | none (software) | n/a |

## 5. Top gaps ranked by likely impact on M0 / M5

M0 = first content frame; M5 = AP pulls CP descriptors over the link (E9395). Observed M0 blocker today: CP display rows
(`0x0142`, `0x0165` PANEL_RESOLUTION) behind a model lock, CP stops at `ADAM_BOOT` (E9372, R3 section 5). The AP-side
hardware gaps below are therefore secondary to the CP side for M0; they matter for what comes after it.

1. **PCIe link stack is opt-in only and partial (rows 23, 25, 34).** For M5 it is the whole path. `pciedma.ko` (GPL source
   in-tree: `drivers/misc/pciedma/`, 12 files) and `pci_ep_zq.ko` are not in the captured module set, so the stock `insmod`
   of both fails by construction; the emulator models only DMA channel 0 and one endpoint. Only the ch0 bank A/B path was
   decoded. The other four controllers (row 24) are log-only.
2. **LDEC (row 13).** `ldec.ko` is loaded, the block `0xF1055000` / INTID 224 is a log-only zero window. If `im.elf` uses
   it for UI atlas decompression as on the a6400 [I], any content frame that shows UI art needs a real decoder or a
   replayed result. This is the most likely AP-side blocker on the way from "one clear" to "UI frame".
3. **Display scan-out/OSD output hardware (not in any DT, not in UDIF).** No register block for the panel/EVF/HDMI
   output is named in the GPL tree. The emulator's `display-scanout` tap reads guest DRAM; it is a host observation, not
   a device [O]. What actually latches a frame (and raises its IRQ) is unidentified [U]; SYSV (row 31) is a placeholder
   frame clock.
4. **Camera front-end F2xx window (row 32).** All of `0xF3000000..0xF3FFFFFF` except SYSV and GPE is read-zero log-only
   on the AP. Not needed for the boot screen [I]; needed for live view and any av-cam init that polls these blocks.
5. **ADC/GPIO key scan polarity (rows 9, 11).** Both are opt-in and based on a partly decoded key table; "all pressed" is
   the default for GPIO. A wrong default changes which boot branch `process_power_on` takes (power switch/dial read via the
   model, R3 section 5).

Lower priority: SPI/I2C/SIO (5, 6, 12; no AP users seen in R3), WDT (10, no expiry model, which also means a hang never
resets), PMU (3), NIC (33), SPAcc/FEC (26, 27), MS/SD (14, 15), USB beyond gadget (20-22).

## 6. Where Sony's own `qemu.dts` and `fvp.dts` show how they simulated the SoC

Both are in `arch/arm64/boot/dts/cxd/`. Both are [O] and both are **thin**:

| Item | `qemu.dts` (`CXD900XX QEMU`, `CONFIG_ARCH_CXD900XX_QEMU`) | `fvp.dts` (ARM Foundation v8 + GICv2) | Our `sony-a6700` |
| --- | --- | --- | --- |
| Machine | stock QEMU **`virt`**-style map | ARM Foundation Platform (includes `foundation-v8.dtsi`) | custom machine at the **real** CXD90057 map |
| CPUs | 2 x Cortex-A53, **PSCI via HVC** | from foundation-v8 (A53 x4 class) | 1..4 x Cortex-A35, **spin-table** (`cpu-release-addr` patched by the image's EL3 stub) |
| RAM | 1 GiB at `0x40000000` | 64 MiB at `0x80000000` (`fvp.dts`) | RAM at `0x400000000` (real map, 8 GiB DT) |
| GIC | `arm,cortex-a15-gic` at `0x08000000` + v2m | `0x2c001000` (GICv2 with GICH/GICV) | GIC-400 at `0xF13A1000` |
| UART | one PL011 at `0x09000000`, SPI 1 | foundation-v8 PL011 | five PL011 at `0xF1000000`, SPI 218..222 |
| Peripherals | **none** other than the UART | **none** beyond the Foundation model's own | SCU, timers, eMMC, PL330 x2, GPIO, GPE, PCIe... |
| Boot | `root=/dev/ram0`, `ramdisk_size=1024576`, `rootfstype=ext2`, initrd `0x41000000..0x81000000`, `init=/sbin/init malloc.debug=1` | `root=/dev/ram0`, `rootfstype=ext2`, initrd `0x81000000..0x81800000` | squashfs/ext2 initrd at `RAM+0x10000000`, `/sbin/init` from the real image |
| PCI | `CONFIG_PCI` off in `qemu_defconfig` | n/a | `pcie_i` in the DT, modelled opt-in |
| MMC | `CONFIG_MMC` off | n/a | eMMC present |

What this reveals [I]:

- **Sony never simulated the SoC peripherals.** Their QEMU/FVP configs boot the CE Linux kernel and the UDIF/OSAL layer on
  a generic board with a PL011 only. There is no Sony-authored model of the SCU, hwtimer, GPIO, eMMC, DMA330, PCIe, USB, GPE
  or camera blocks to compare against; our contracts are the only models, derived from observation.
- **What Sony chose to drop is informative.** `platform.c` line 59 compiles out hwtimer ch0..3 for the QEMU and FVP
  targets (they use the ARM generic timer instead), and `hwtimer.c` leaves that array empty. The timers that
  our `a6700-timer` models (row 8) are real-hardware-only; the Sony simulation proves the kernel and OSAL **do not need
  them to tick**, only av-cam's PBL timer waits (E9208/E9211) do. This supports keeping that model as an
  observation-derived contract and not as a kernel requirement.
- `qemu_defconfig` keeps `CONFIG_CXD_GPIO=y`, `CONFIG_CXD_TIMER=y`, `CONFIG_OSAL_UDIF*`, but turns **MMC and PCI off**:
  Sony's simulation ran without storage and without the PCIe stack, i.e. with an initrd-only rootfs. Our machine's eMMC
  path and PCIe model go well beyond what Sony ever ran.
- `qemu.dts` uses **PSCI/HVC** for CPU bring-up; the real part uses **spin-table plus an EL3 stub** (the image's own EL3 code
  hands the kernel the DTB at `RAM_BASE+0x2000`, E9202). Our choice (EL3 enabled, stub from the image) follows the real
  part, not Sony's simulation.
- The UDIF `udif_devices` table is the one place that lists every non-DT block (rows 8-15, 17, 19) with base and IRQ;
  `fvp`/`qemu` builds include WDT, GPIO, LDEC, MS, SIO, DMA330, cmmc, FUSB, PCIe PHY and DDRC in that table. Whether those
  windows were ever backed in Sony's simulation is not visible in the source [U]; the DTs above have no node for them.

## 7. Web lookups for unfamiliar compatible strings (generic queries only)

| Compatible | Lookup | Result |
| --- | --- | --- |
| `snps,designware-elpmem` | search for the string and "Elliptic Technologies SPAcc crypto engine linux driver" | No match for the string itself. The IP family is Synopsys **SPAcc** (Elliptic Tech, now Synopsys; "Security Protocol Accelerator"); an upstream driver is under review as `drivers/crypto/dwc-spacc` with binding `snps,dwc-spacc.yaml` ([LKML thread](https://lkml.iu.edu/2509.3/07556.html), [patchew v17](https://patchew.org/linux/20260720113740.64960-1-pavitrakumarm@vayavyalabs.com/)). `elpmem`/`elppdu`/`elpspacc` in Sony's module names match the Elliptic naming [I]. |
| `arm,pl330` / `dma330.ko` | search "ARM CoreLink DMA-330 technical reference manual" | **ARM CoreLink DMA-330** (DDI 0424D). Sony ships its own driver (`dma330.ko`) with microcode loaded via `phy_inst_area=`; the emulator's QEMU `pl330` is the closest public model ([ARM DMA-330](https://www.arm.com/products/silicon-ip-system/embedded-system-design/dma-330), [DT binding](https://www.kernel.org/doc/Documentation/devicetree/bindings/dma/arm%2Cpl330.yaml)). |
| `arasan,sdhci` | not searched further: the in-tree driver lists `arasan,sdhci-8.9a/-5.1/-4.9a`; Sony's node is the bare `arasan,sdhci` handled by the closed `emmc.ko`; capability bits observed in E9202 (ADMA2-64, 1.8 V switch). | Arasan SD/eMMC 5.1 host class [I] |
| `dev,fec`, `cxd900xx-pcie-ep`, `cxdchip,dwc3`, `snps,fusb_dwc3regs`, `linux,extcon-fusb_otg` | vendor-specific; the GPL tree holds the drivers (`pcie-cxd900xx-ep.c`, `dwc3-of-cxd.c`, `drivers/usb/f_usb/`). `dev,fec` has no GPL source (closed `dev_fec.ko`/`drv_fec.ko`); "FEC" is probably forward error correction, not Fast Ethernet Controller, given the camera context [A]. | no public IP datasheet |
| `arm,pl011`, `arm,pl022`, `snps,designware-i2c`, `snps,dw-pcie`, `snps,dwc3`, `arm,gic-400` | standard, in-tree drivers | not searched |

## 8. Search log (approaches per question)

- Module list: (1) `knowledge_map query a6700` / `.ko` (E9321 says 120 modules, no names); (2) `ls usr_full/kmod`;
  (3) `initrc/insmod_drv1,2` plus the other load scripts. The loader of `liro.ko` is `im.elf` (E9207 section 1), not a script.
- Sony `qemu.dts`/`fvp.dts`: read in full; UDIF behaviour by `grep ARCH_CXD900XX_QEMU` over `drivers arch include`.
- Emulator inventory: `create_unimplemented_device`/`sysbus_mmio_map` greps plus the per-device block comments; the CP
  machine by `cp_create_regs` and `#define CP_*`.
- Not done: no live check that each opt-in property still exists in the current binary (static only); no per-module
  disassembly (strmaps exist per E9321); `0xF10D7000` (eMMC vendor page) and the display output block stay [U].

## 9. Addendum (2026-12-02, R5): correction of the "9 absent modules" claim

Source: [R5](R5-ldec-and-missing-modules.md) section 1. **Superseded statements:** section 4 ("`insmod_drv2` names 9 modules absent from the
120"), row 25 ("`pciedma.ko` absent from the captured set"), the PCIe/CP link group row ("`pciedma`/`pci_ep_zq` missing -> E9202 stop") and
section 5 item 1 ("`pciedma.ko` ... not in the captured module set, so the stock `insmod` of both fails by construction").

- **`pciedma` is built into vmlinux, not a missing module** [O]: GPL `drivers/misc/pciedma/Kconfig` is `bool` (default y), the
  defconfig has `CONFIG_PCIEDMA=y`, the kernel image carries `pcie_dma.c` strings, `pcidma_*` symbols and the exports `pcidma_transfer_async` /
  `pcidma_connect` that `pcie-if.ko` and `pci_ep_cp.ko` import. Its `insmod` line fails with file-not-found and is harmless; this is the
  driver whose code ran in emulation (E9411 BUG at `pcie_dma.c:341`). Row 25 "source: yes" stands; "loaded by stock" is "built in", not `insmod`.
- **8 modules are truly absent** [O-neg]: `pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`, `emg`, `sata_drv`, `msen_drv` (no file, no kernel
  symbol or string, no importer). None of them stops the emulation: the failures end by 5.29 s and init continues (map claim C19). The earlier
  "E9202 stop" wording for `pciedma`/`pci_ep_zq` is wrong; there is no stop from missing modules. `pci_ep_zq` has no known consumer [U];
  `grm_gles` does not appear in any captured binary [I].
- The map claim C25 / frontier F07 text "because pciedma.ko/pci_ep_zq.ko are missing" is stale for `pciedma` (it runs from the kernel) and not
  re-verified for `pci_ep_zq` (not in `docs/map/sources/qemu-a6700.toml` edits here; flagged for the owner).
- Row 13 (LDEC) is expanded in R5 sections 2-4: base/IRQ confirmed from GPL `platform.c` (`0xF1055000`, `IRQ_LDEC = 224`), the register map is
  identical to the A6400/A6000 model, the data path is DMA330 into a `0xFC000000` window [I], the only user is `ux::core::Lz77Decoder` in
  `libObj.so`. The Section 5 "gap 2" ranking stays; its "needed" question for M0 is answered conditionally in R5 section 3.
