# ILCE-6700 hardware and module inventory (maintained)

The single maintained inventory of the ILCE-6700 hardware blocks, per side (AP, CP, Adam, aux MCU), and their emulator
status. Hub: [FINDINGS.md](FINDINGS.md). Seeded on 2026-12-02 from [research/R4](research/R4-module-inventory.md) (34 AP
blocks, 120 modules, CP machine), [research/R5](research/R5-ldec-and-missing-modules.md) (LDEC, the 9 "missing" modules),
[research/R1](research/R1-soc-and-cp-identity.md) (CP and Adam), [research/R2](research/R2-memory-and-flash.md) (memory and
flash) and [research/R3](research/R3-aux-controllers.md) (aux controllers), then updated with E9393-E9419.

## How to maintain

- **Every agent that adds or changes a device contract (a new opt-in property, a register model, a status change) updates
  that block's row here in the same change**, with the property name, the E-ID and the new status. Re-read the file right
  before editing; other agents edit it concurrently.
- Status words (exactly one per row): **modelled** (QEMU device or contract model, on by default), **stub** (storage-only or
  fixed-value window, no behaviour), **probe opt-in** (behaviour behind a default-off property), **missing** (only the
  read-zero/log-only catch-all, or nothing). Log-only catch-alls count as missing. A row may add "in progress (E-ID)".
- Needed-for (one or more): **M0 boot screen**, **first content frame**, **M5 link**, **live view**, **never**, or [U].
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown. Do not upgrade an [I] when copying it here.
- Bases are physical addresses; INTID = GIC SPI + 32. Catch-alls under every AP row: `a6700-soc` `0xF0000000..0xF1FFFFFF`,
  `a6700-f2` `0xF2000000..0xF5FFFFFF`, `a6700-pcie` `0xF6000000..0xF7FFFFFF` (read zero, log). CP default is fail closed
  (`cp.unmapped` stops at the first touch unless `mmio-stop off`).

## 1. AP (CXD90057, 4 x Cortex-A35, Linux 4.9)

| # | Block | Base / IRQ | Driver | Stock firmware use | Emulator status | Opt-in properties | E-IDs | Needed for | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A1 | GIC-400 | GICD `0xF13A1000`, GICC `0xF13A2000` (GICH/GICV not mapped) | built-in `irq-gic` (GPL) | all IRQs | **modelled** | - | E9202 | M0 boot screen | none |
| A2 | ARMv8 generic timer | PPI 13/14/11/10, 2 MHz | built-in (GPL) | kernel tick | **modelled** | - | E9202 | M0 boot screen | none |
| A3 | PMU | SPI 240..243 | built-in (GPL) | perf only | **missing** | - | - | never | none |
| A4 | UART0..4 (PL011) | `0xF1000000 + 0x1000*n`, INTID 250..254 | built-in `amba-pl011` (GPL) | console; UART3 = BT HCI `/dev/ttyAMA3` | **modelled** (+ UART tap for runctl) | - | E9202, E9399 | M0 boot screen | none |
| A5 | SPI0..4 (PL022) | `0xF1017000..0xF101B000`, SPI 193..197 | built-in `spi-pl022`, `spidev` (GPL) | no AP user seen (R3) | **missing** | - | - | never [I] | none |
| A6 | I2C0/1 (DW) | `0xF1012000` SPI 216, `0xF1013000` SPI 217 | built-in (GPL); users `ioexp.ko`, `indctr.ko` (closed) | I/O expander, indicators | **missing** | - | - | [U] | decode `ioexp.ko` channel/address only if a wait shows up |
| A7 | SCU (clock/reset/OCTRL/WDT_MISC) | `0xF1388000` | built-in `clk-cxd-900xx`, `reset-cxd900xx` (GPL) | boot clocks | **stub** (set/clear alias storage; PLL ready as separate contract) | - | E9202, E9208 | M0 boot screen | none |
| A8 | PBL hwtimer ch0..3 | `0xF1042000 + 0x1000*n`, INTID 232..235 | built-in `hwtimer.c` (GPL; compiled out in Sony's QEMU/FVP targets) | av-cam PBL timer waits | **modelled** (`a6700-timer`, 4 MHz) | `hwtimer-irq` | E9208, E9211 | M0 boot screen | none |
| A9 | PBL ADC | `0xF1040000..0xF1041FFF`, INTID 264/265 | closed (`input.ko` path [I]) | key scan | **probe opt-in** (released value `0x3FF` derived, latency [A]) | `adc-complete` | E9212 | M0 boot screen [I] | none |
| A10 | WDT (timer ch16) | `0xF1052000`, INTID 230/231 | built-in `wdt.c` (GPL) | watchdog | **missing** (no expiry model: a hang never resets) | - | - | never | none |
| A11 | GPIO ports 0..18 | `0xF101D000 + 0x1000*n`, INTID 88..111 | built-in `gpio-sn.c` (GPL); `gpioctrl.elf` via `/dev/mem` | keys, FUSB VBUS, CP handshake P17.3/P17.4, doorbell P18.8/P18.9 | **probe opt-in** (port latches, port 17 drives 26 IRQ lines; key polarity undecoded) | `gpio-model`; device props `p18-bell-mask` (default `0x300`), `p18-latch-rdata` (E9410) | E9212, E9376, E9410 | M0 boot screen, M5 link | check key polarity against `process_power_on`'s power/dial read (E9415) |
| A12 | SIO ch0..2 | `0xF1005000 + 0x1000*n`, INTID 261..263 | closed [U] | AP user not identified | **missing** | - | - | [U] | none until a wait names it |
| A13 | LDEC (LZ77 decoder) | `0xF1055000` (4 KiB), INTID 224 (SPI 192); input window `0xFC000000` (64 KiB) [I] | closed `ldec.ko` (`7663d343...`, `Etools-LDEC_191H`); user `ux::core::Lz77Decoder` in `libObj.so` | UI atlas decode (`image_0{0,1,2}_32_IPSX.uxc`) | **probe opt-in** (built, unrun; E9421, binary `ldec-61e908e6`) | `ldec` (default off) | R5, E9421 | first content frame [I]; not the current blocker | gate `Lz77Decoder::decodeImpl` (libObj `0x173ccc`) in one run to decide whether the boot screen decodes atlases (R5 section 3) |
| A14 | Memory Stick | `0xF10D1000`, INTID 220 | closed `ms_drv.ko` (`msen_drv.ko` absent) | MS slot | **missing** | - | - | never | none |
| A15 | SDIF0/1, MMC | `0xF10D2000`/`0xF10D4000` INTID 212/214; `0xF10D8000` INTID 210 | closed `mmc_drv.ko`, `mmc_core.ko` (`sata_drv.ko` absent) | SD card, Wi-Fi SDIO | **missing** | - | - | live view (SD) [I], never for M0 | none |
| A16 | eMMC0 (Arasan SDHCI) | `0xF10D6000` (+0x2000), INTID 208; vendor page `0xF10D7000` [U] | closed `emmc.ko` | rootfs, `/setting`, `Backup.bin` | **modelled** (`generic-sdhci` + patched card, ADMA2-64) | - | E9202 | M0 boot screen | none |
| A17 | crypt-emmc | regs `0xF10E0000`, PIO window `0xF8000000` (64 MiB) | closed `crypt-emmc.ko` | eMMC pass-through | **stub** (no AES-XTS, key = zero OTP) | `crypt-window-wait` | E9202 | M0 boot screen | none |
| A18 | DMA330 x2 (PL330) | `0xF1056000` SPI 80..87, `0xF1057000` SPI 113..120 | closed `dma330.ko` | eMMC DMA; LDEC input path (R5) | **modelled** (QEMU `pl330`; abort IRQs not wired) | - | E9202, R5 | M0 boot screen | log the first LDEC PL330 program when `ldec` runs |
| A19 | DDRC / DDR PHY | `0xF105A000 + 0x1000*n`; PHY `0xF105E000..` | built-in `ddr.c` (GPL) | PM | **stub** (DDRC storage; PHY under catch-all) | - | E9202 | never | none |
| A20 | USB wrapper / PHY | `ss_usb` `0xF1080000`, `phy_cr` `0xF10A0000` | built-in `dwc3-of-cxd.c`, `cxd-phy.c` (GPL) | USB | **stub** (`phy_cr` missing) | - | E9202, E9283 | never for M0 | none |
| A21 | DWC3 core | `0xF10C0000`, INTID 216 | built-in `dwc3` + closed gadget stack | USB gadget | **probe opt-in** (`0xF10CC000` device only) | `dwc3-gadget` | E9283 | never for M0 | F26 DWC3 M2 needs the owner's go-ahead |
| A22 | FUSB OTG | extcon, regs at `0xF10C0000` | built-in `drivers/usb/f_usb/` (GPL) | VBUS detect | **missing** (GPIO page in A11) | - | E9212 | never | none |
| A23 | PCIe `pcie_i` (RC) ctrl/cfg/PHY | ctrl `0xF7000000` (0x380000), cfg `0xDFFC0000`, PHY `0xF11C0000` (model PHY at `0xF11E0000`), INTID 198 | built-in DW core (GPL); closed `pci_ep_cp.ko`, `pcieatu.ko`, `pcie-if.ko` (`pci_ep_zq.ko` truly absent, R5) | AP-CP link | **probe opt-in** (DBI storage, LTSSM/link-up, bus-1 endpoint `1556:1100`) | `pcie-ep`, `pcie-rtsta-w1c` (E9344), `pcie-link-gen3` (E9349) | E9202, E9259, E9344, E9349, E9417 | M5 link | none |
| A24 | PCIe `pcie_m0/m1/c/n` | `0xF6800000`/`0xF6C00000`/`0xF7400000`/`0xF6400000` | same as A23 | disabled in DT | **missing** (log-only) | - | E9202, E9417 D12 | never [I] | none |
| A25 | PCIe eDMA channel 0 | `0xF7380000`, INTID 198 (shared, level) | GPL `drivers/misc/pciedma/` **built into vmlinux** (`CONFIG_PCIEDMA=y`, R5); consumer closed `pcie-if.ko` | all AP-CP transfers | **probe opt-in** (ch 0 only, bank A/B, link pull, deferred done) | `pciedma` (needs `pcie-ep`); `cp-link-pull` (E9395); `cp-link-pull-defer` (E9406); `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` (E9417, built, unrun) | E9249, E9395, E9406, E9411, E9412, E9417 | M5 link | run the E9417 trio once in the next co-sim; fixes 4-5 (`pciedma-gpl-ctrl1`, window `0x1400`) only when needed |
| A26 | SPAcc crypto | `0xF7FC0000`, SPI 189 | closed `elp*.ko`, `crypto_kapi.ko` | on demand | **missing** | - | - | never [I] | none |
| A27 | FEC | `0xF10DA000`, SPI 191 | closed `dev_fec.ko`, `drv_fec.ko` | on demand | **missing** | - | - | never [I] | none |
| A28 | eSRAM | `0xFE000000` (16 MiB) | n/a | boot code, IPC buffers | **modelled** (RAM) | - | E9202 | M0 boot screen | none |
| A29 | Fuse/OTP | `0xFFFFB000` | read by `crypt-emmc.ko` | key bytes | **stub** (zeros, never a guessed key) | - | E9202 | M0 boot screen | none |
| A30 | GPE0/GPE1 (2D engine) | `0xF3090000` INTID 54/55, `0xF3190000` INTID 56/57 | closed (`liro.ko` -> `av-cam.bin`, `libgpe.so`, `grm_ma.ko`; `grm_gles.ko` truly absent) | UI drawing | **probe opt-in** (C-FIFO execution, S-FIFO ack, draw ops) | `gpe-execute`, `sfifo-complete`, `gpe-draw`; tap `display-scanout` (log-only) | E9206, E9207, E9210, E9392, E9404 | M0 boot screen, first content frame | none: the one clear draw comes from here; content waits upstream (E9419) |
| A31 | SYSV frame clock | `0xF3402000`, INTID 69 | closed (`av-cam.bin`) | frame loop / VD | **probe opt-in** (16.67 ms tick is a placeholder) | `sysv-clock` | E9212 | M0 boot screen | verify the rate when a content frame exists |
| A32 | Camera front-end and media blocks | `0xF2000000..0xF5FFFFFF` (CamPig `0xF3000000`, CamCore `0xF3010000`, ...) | closed (`av-cam.bin`) | sensor pipeline | **missing** on AP (log-only) | - | E9202 | live view | none for M0 |
| A33 | NIC bridge | `0xF1500000` (SMC 1..3) | built-in `nic.c` (GPL) | EL3 service | **missing** | - | - | [U] | none |
| A34 | AP side of the CP link (P17.3/P17.4 IRQ 91/92, P18.8/P18.9 doorbell, link chardev) | GPIO pins in A11 | closed `pcie-if.ko` (INTID 92 handler `FUN_00103d18`, rising + oneshot) | doorbells both ways | **probe opt-in** | `cp-stub`, `cp-link=<chardev>` (runner adds it), `cp-link-bell` (E9376), `cp-link-bell-latch` (E9412), `cp-link-snap` (E9413: lifts the migration blocker; pair save/load identical to cold at epoch 6000; link state in vmstate blobs `a6700-cp-link-ctl`, `a6700-cp-link`, `a6700-link-bell-wire`) | E9241, E9376, E9410, E9411, E9412, E9413 | M5 link | none: M5 transport passes all E9411 signatures to 40 s (E9412) |
| A35 | AP-side CP stand-in (cp-peer reply contracts; not hardware) | CP ring rows, 62 slots | n/a (replaces the CP in AP-only runs) | answers `run_i` rows | **probe opt-in** (fire-and-forget acks, decoded replies, labelled PROBE stand-ins) | `cp-peer`, `cp-peer-stage=3`, `cp-adf-status-reply` + about 40 `cp-*` rows (h28 set); this session: `cp-adf-svc033f` (E9362, probe E9414), `cp-adf-so10` (E9364), `cp-adf-so10-vdf`, `cp-adf-svc0165-zero` (E9418), `cp-seq-probe-ackall` (E9419) | E9362, E9364, E9414, E9418, E9419 | M0 boot screen (AP-only probes) | stop adding stand-ins; decode `0x0329`/`0x0327` (E9419) and the real-CP replies (E9412) |
| A36 | Display output (panel/EVF/HDMI latch) | not in DT or UDIF [U] | [U] | scan-out | **missing** (the scanout tap reads guest DRAM; host observation only) | tap `display-scanout` | E9392, R4 gap 3 | first content frame | identify the latching block only after a non-clear draw exists |

### 1.1 Kernel modules (R4 section 4, R5 section 1)

- 120 `.ko` captured (E9321). `insmod_drv2` names 9 not in the set: **`pciedma` is built into vmlinux** (`CONFIG_PCIEDMA=y`,
  its code runs: E9411 BUG at `pcie_dma.c:341`); **8 are truly absent** (`pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`, `emg`,
  `sata_drv`, `msen_drv`) [O-neg]. None of the absences stops the emulation: the insmod failures end by 5.29 s and init
  continues (C19) [O]. `pci_ep_zq` has no known consumer [U]. R4's "9 absent" and the map's C25/F07 wording "pciedma.ko
  missing" are superseded (R4 section 9).

## 2. CP ("Cetus" imaging front end, AArch32, `sony-a6700-cp`)

Layout from `tomco.txt` memcfg and CP firmware decode, not a DT. CP image `cpapp-b.bin` `61b7fe5c...` (Ghidra VA = file offset
+ `0x108000`). Config E (complete inputs) is the reference set (E9398 section 6).

| # | Block | Base / IRQ | Driver (CP firmware) | Stock firmware use | Emulator status | Opt-in properties / runner flags | E-IDs | Needed for | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | CPU cluster, 4 cores | `tmon_cpu=0x0F` | RTOS (uITRON-style OSAL) | everything | **modelled** (Cortex-A15 AArch32 by choice; loader-exec uses `cortex-a53`); identity [U]: no MIDR read | `cp-cores=4` | E9231, E9244, R1 F6 | M5 link | static MIDR/MPIDR scan of `cpapp-b.bin` (R1 section 7) |
| C2 | GIC-400, PL011 | CBAR `0xF13A0000`, `0xF1000000` | - | IRQs, console (milestones go to log channel `0x8F013A`, a pure sink, E9409) | **modelled** | - | E9359, E9409 | M5 link | none |
| C3 | CP DRAM | model `cp.dram` `[0, 0x10000000)` (256 MiB) + `cp.memcfg2..4`; tomco memcfg windows sum 2 GiB | - | code, data, link descriptors (`0x01E1xxxx`, `0x01C72xxx`) | **modelled** (256 MiB block; extent open) | `cp-dram-window` (E9358) | E9358, E9395, R1 F7, R2 | M5 link | test a 2 GiB hypothesis (R2: D9XFN = 2 GiB [I low-medium]) against the CP window table before enlarging; keep opt-in |
| C4 | SCU, clock `0xF5400000`, pipeline `0xF5410000`, WDT `0xF1052000`, PCIe PHY, I2C, ADC, HS/Bonobo `0xF4800000`, dev `0xF483/484/485/493` | listed | CP drivers | housekeeping | **stub** (plain storage; WDT expiry not modelled) | various window flags | E9228-E9247 | M5 link | none until a CP wait names one |
| C5 | PBL timer compare IRQ | INTID 413 | OS tick | timers (PPI 30 too) | **probe opt-in** | `cp-timer-irq` | E9359 | M5 link | none |
| C6 | CP PCIe DMAC | `0xF6780000`, INTID 403 | `PCIDMA_INIT` | link DMA | **probe opt-in** (contract C1..C16; bank B serves only the four peer ring pages: all 55 AP-request payload pulls from AP DRAM aborted in m5e-r2, E9422) | `cp-dmac-model` (required by `cp-link`) | E9239, E9246, E9422 | M5 link, M0 boot screen (co-sim) | add opt-in CP->AP payload pull (deferred bank B, READ_REQ `AP_DRAM`, exact match of an AP-published descriptor), spec E9422 section 4 |
| C7 | CP PCIe endpoint | EP side of the link | `loader_spi.bin` `PCIe_EP_*` | link bring-up | **probe opt-in** | `cp-pcie-ep=respond` (`--pcie-ep-respond`) | E9222, R1 | M5 link | none |
| C8 | OctalSPI controller (to Adam) | `0xF1054000` | `OctalSPI_Adam_*`, driver loop `0x162314` | Adam loader/app transfer (G5) | **probe opt-in** (config idle, RDSR/RDID, PHY ready; DMA write path and completion flag `0x153E18` not modelled) | `cp-ospi-model` (E9351), `cp-ospi-flash` + NOR image (E9357) | E9351, E9353, E9355, E9357, E9409 | first content frame [I] (via Adam) | model only after G2/G3 pass (E9398) |
| C9 | AIF/AIC, CAMTDL, F348, RDCL ports, ZPD | `0xF3411000..`, `0xF3480000`, `0xF5800000` | camera pipeline | sensor/display paths | **stub** (opt-in storage groups) | `cp-aif-window`, `cp-aif-window2`, `cp-aif-family 9`, `cp-camtdl-window`, `cp-camtdl-ports 5`, `cp-tdlaif-ports 3`, `cp-f348-window`, `cp-zpd-window` | E9228, E9245, E9247 | live view | none |
| C10 | CP link endpoint (ring `0x03F80000`, AP page `0x403F80000`, inbound bell INTID 290/289) | - | ring send/receive, `0xBD2380` ring-back | AP-CP messages | **probe opt-in** (WRITE/READ_REQ/READ_RESP/BELL frames; serves `CP_POOL` reads from CP DRAM) | `cp-link` (needs `cp-dmac-model`); `--cp-link-snap` + `--snapshot-drive` (E9413: CP device vmstate blobs `cp-regs`, `cp-zpd`, `cp-pcie-ep`, `cp-dmac`, `cp-ospi`, `cp-mmio`, `cp-pc-sample`, `cp-link-bell-out`, `cp-link-ctl`, `cp-link`, shared `a6700-timebase`; pair save/load verified) | E9226, E9240, E9395, E9413, E9422 | M5 link, M0 boot screen (co-sim) | CP sends no READ_REQ and the bridge refuses one: add CP `READ_REQ` space `AP_DRAM` + AP-side server (E9422 section 4) |
| C11 | CP GPIO (`a6700-gpio` at `0xF101D000`), incl. P18.3/P18.2 bell out | port 18 pins 3/2 | `0xBD2380` read-invert toggle (direction bit never set, dir `0x0` x24) | CP -> AP doorbell; Adam boot GPIOs (C13) | **probe opt-in** (bell out with latch read-back [A]) | `cp-link-bell-out` (E9410; sets `p18-bell-mask 0xC`, `p18-latch-rdata`) | E9407, E9410, E9412 | M5 link | none for the bell; Adam pins in AD2 |
| C12 | CP loader exec (AArch64 EL3 stage) | `0xFE049000` | `loader_spi.bin` | CP boot | **probe opt-in** | `cp-loader-exec` (`--loader-exec`) | E9222, E9244 | M5 link | none |
| C13 | CP SIO (`INT_NO_SIO0..5`, `pbl_sio_*`) | [U] | `[SIO_DEBUG]`, Bonobo, Piroshki audio | aux MCUs | **missing** (channel mapping [U]) | - | R3 | live view | decode only when a CP wait names it |
| C14 | CP view of the AP file service (LoadFile, DMM) | queue `0x80BD017A`, DMM qid `0x2A` | `FUN_0062be3a`/`0x62BE40` | `adam_app.bin`, `default.nab` | **missing** (no AP reply in any run) | - | E9409 | first content frame [I] (Adam) | needed at G8 only after G2/G3 pass |

## 3. Adam (AI unit, booted by the CP over OSPI)

No Adam model exists. Gate list `ADAM_BOOT` -> `ADAM_READY` in E9409 section 3; observed stop: state word `0x010BC9EC = 5`
(G2 BOOT_ERR) in every config-E run (E9398 standalone, E9394 co-sim) [O value, I gate mapping].

| # | Block | Base / interface | Firmware | Use | Emulator status | Opt-in | E-IDs | Needed for | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AD1 | Adam core (AArch32 Cortex-A/R class, CP15) + INTROM + NPU | own address space (loader `0x0FEC0000`, NB `0x17800000`) | loader package in `cpapp-b.bin` (VA `0xC2EA00`), `/system/adam_app.bin` (`436c2426...`), `default.nab` (`1c3d9c7a...`) | AI recognition | **missing** | - | E9409, R1 F1-F4 | first content frame [U]; live view (AF) | decide whether an Adam stub is needed for the boot screen (E9412: AP blocks upstream of G2 on real-CP replies) |
| AD2 | Adam boot GPIOs (BOOT_RDY, BOOT_ERR, third pair) | three CP GPIO pin pairs (G0 `0x628D00`, ids from `0xF90B0C..15`) | `adam_gpio_controller.cpp` | G2: BOOT_ERR must read 1, BOOT_RDY nonzero within 100 ticks | **missing** (pins read low -> code 5) | - | E9398, E9409, E9394 | first content frame [I] | name the pins behind G2 (code 5 vs 4), then an opt-in contract with every value [A] |
| AD3 | Adam loader/app status registers over OSPI | OSPI (C8) | `GetRegStatus02` (G11), app status poll (G17) | status 0, then app status 3 | **missing** | - | E9409 | first content frame [I] | after AD2 |
| AD4 | Adam DDR + Synopsys DDR PHY | own | loader DDR training code | Adam memory | **missing** | - | R1 F3 | never as a model [I] (internal to Adam) | none |

Backup flag byte `0x01A12471 = 1` is the second blocker behind G2 (G3, code 3) [I, E9398].

## 4. Aux MCUs and modules (R3; CP-side or irrelevant for M0)

| # | Part | Marking / identity | Bus, side | Emulator status | E-IDs / source | Needed for | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| X1 | "Darwin" power IC, Cortex-M3 | `9AF004` = Fujitsu/Cypress `MB9AF004BGL` [W, high] | [U]; power/key/dial strings sit on the CP, none on the AP | **missing** | R3 2.1 | [U]: only if a decode shows a wait on power/key/RTC | none |
| X2 | "Bonobo" IS/lens MCU, Renesas H8 | `R2J30503LG` [W, high] | CP SIO ch0/ch1 with latch + parity, `int_BONOBO_*` | **missing** (CP HS/Bonobo window is stub storage) | R3 2.2 | live view | accept `bonobo.bin` download etc. when CP housekeeping runs |
| X3 | Two ST QFNs | `STPMIC0b` / `ADFAC` [U]; audio candidates [I] | CP audio SIO ("Piroshki") | **missing** | R3 2.3 | never as a model [I] | none |
| X4 | Wi-Fi/BT module "Type1DR" (Murata) | Broadcom/Infineon class (`bcmdhd.ko`, `bt_firm.hcd`) | AP: BT on UART3, WLAN SDIO | **missing** | R3 2.4 | never | none |
| X5 | I/O expander behind `ioexp.ko` | [U] | AP I2C (A6) | **missing** | R3 1 | [U] | none |

## 5. Memory and storage (R2)

| Item | Identity | Assignment | Emulator |
| --- | --- | --- | --- |
| Micron `D8CZK` | `MT53E512M64D2NZ-46 WT:B`, LPDDR4X 4 GiB [W, high] | AP DRAM (`mem=4G`) [I, medium] | AP `-m 4G` at `0x4_0000_0000` (**modelled**); dtsi 8 GiB is the family maximum [I] |
| Micron `D9XFN` | `MT53E256M64D4NZ-053 WT:B`, LPDDR4X 2 GiB [W, high] | CP DRAM (memcfg windows sum 2 GiB) [I, low-medium] | CP `cp.dram` 256 MiB (C3) |
| eMMC | one device behind the AP SDHCI, split into `nflasha1..30` by `partinf.conf` [L, high]; Samsung 4 GB `KLM4G1FETE-B041` [low, MID/PNM shape only] | AP | 4 GiB image (A16); CP firmware `cpapp-b.bin` lives in `nflasha8` |
| CP SPI boot flash | very low (one model comment) | CP | constructed NOR image for the OSPI model (E9357), not a proven device |

## 6. Counts (2026-12-02)

| Side | modelled | stub | probe opt-in | missing | rows |
| --- | --- | --- | --- | --- | --- |
| AP (A1-A36) | 7 | 5 | 10 | 14 | 36 |
| CP (C1-C14) | 3 | 2 | 7 | 2 | 14 |
| Adam (AD1-AD4) | 0 | 0 | 0 | 4 | 4 |
| Aux (X1-X5) | 0 | 0 | 0 | 5 | 5 |
| **Total** | **10** | **7** | **17** | **25** | **59** |

Against R4's 34 rows (modelled 7, stub 5, probe opt-in 8, missing 14): LDEC (A13) moved from missing to probe opt-in
(E9421, built, unrun); A34 now carries the link opt-ins; A35 (CP stand-in, probe opt-in) and A36 (display output,
missing) are new rows. Recount with
`grep -E '^\| (A|C|AD|X)[0-9]+ \|' docs/a6700-cp/INVENTORY.md | grep -c '| \*\*<status>\*\*'`.
