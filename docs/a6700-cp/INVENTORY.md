# ILCE-6700 hardware and module inventory (maintained)

The single maintained inventory of the ILCE-6700 hardware blocks, per side (AP, CP, Adam, aux MCU), and their emulator
status. Hub: [FINDINGS.md](FINDINGS.md). Seeded on 2026-12-02 from [research/R4](research/R4-module-inventory.md) (34 AP
blocks, 120 modules, CP machine), [research/R5](research/R5-ldec-and-missing-modules.md) (LDEC, the 9 "missing" modules),
[research/R1](research/R1-soc-and-cp-identity.md) (CP and Adam), [research/R2](research/R2-memory-and-flash.md) (memory and
flash) and [research/R3](research/R3-aux-controllers.md) (aux controllers), then updated with E9393-E9432 (E9423-E9426, E9428, E9430, E9432 folded in on 2026-12-02) and the M0 lookahead loop E9429-E9444 (A13, A18, A30, A35).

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
| A13 | LDEC (LZ77 decoder) | `0xF1055000` (4 KiB), INTID 224 (SPI 192); input window `0xFC000000` (64 KiB) [I] | closed `ldec.ko` (`7663d343...`, `Etools-LDEC_191H`); user `ux::core::Lz77Decoder` in `libObj.so` | UI atlas decode (`image_0{0,1,2}_32_IPSX.uxc`) | **probe opt-in, verified in a run** (E9443 `zs10-r1`: 25 jobs decoded, 0 refused, once `pl330-dmaend-flush` is on; the decoded images are the texture sources of the E9444 OSD frame) | `ldec` (default off) | R5, E9421, E9443, E9444 | first content frame (reached in the lookahead probe, E9444) | none for M0; the E9442 "different stream format" reading is retracted (E9443) |
| A14 | Memory Stick | `0xF10D1000`, INTID 220 | closed `ms_drv.ko` (`msen_drv.ko` absent) | MS slot | **missing** | - | - | never | none |
| A15 | SDIF0/1, MMC | `0xF10D2000`/`0xF10D4000` INTID 212/214; `0xF10D8000` INTID 210 | closed `mmc_drv.ko`, `mmc_core.ko` (`sata_drv.ko` absent) | SD card, Wi-Fi SDIO | **missing** | - | - | live view (SD) [I], never for M0 | none |
| A16 | eMMC0 (Arasan SDHCI) | `0xF10D6000` (+0x2000), INTID 208; vendor page `0xF10D7000` [U] | closed `emmc.ko` | rootfs, `/setting`, `Backup.bin` | **modelled** (`generic-sdhci` + patched card, ADMA2-64) | - | E9202 | M0 boot screen | none |
| A17 | crypt-emmc | regs `0xF10E0000`, PIO window `0xF8000000` (64 MiB) | closed `crypt-emmc.ko` | eMMC pass-through | **stub** (no AES-XTS, key = zero OTP) | `crypt-window-wait` | E9202 | M0 boot screen | none |
| A18 | DMA330 x2 (PL330) | `0xF1056000` SPI 80..87, `0xF1057000` SPI 113..120 | closed `dma330.ko` | eMMC DMA; LDEC input path (R5) | **modelled** (QEMU `pl330`; abort IRQs not wired) + **opt-in fix** `pl330-dmaend-flush`: DMAEND flushes the channel's MFIFO (TRM; QEMU stalled into `LOCKUP_ERR` on dma330.ko's over-reading LDEC program) and drops it with a correctly bounded loop (QEMU `pl330_fifo_tagged_remove` leaves stale bytes); patch `patch_pl330_dmaend.py` | `pl330-dmaend-flush` (default off) | E9202, R5, E9441, E9442, E9443 | M0 boot screen | abort line shares the event-0 SPI (E9442: a fault floods `IGNORE: ch=8`) [I] |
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
| A30 | GPE0/GPE1 (2D engine) | `0xF3090000` INTID 54/55, `0xF3190000` INTID 56/57 | closed (`liro.ko` -> `av-cam.bin`, `libgpe.so`, `grm_ma.ko`; `grm_gles.ko` truly absent) | UI drawing | **probe opt-in** (C-FIFO execution, S-FIFO ack, draw ops) + `gpe-draw-spc` (E9444 LOOKAHEAD PROBE: CME start on `PE[0xB00]`, `PE[0]` sync only, SPC `0xB`/`0x9`/`0x1` sprites, blend [A]): first non-clear OSD frame | `gpe-execute`, `sfifo-complete`, `gpe-draw`, `gpe-draw-spc`; tap `display-scanout` (log-only) | E9206, E9207, E9210, E9392, E9404, E9443, E9444 | M0 boot screen, first content frame | texture format `0x21` + constant colour `0x740`/`0x741`, CME blend fills `0xB01` 1/3, async completion interrupt (`CMF::DoCallback`) |
| A31 | SYSV frame clock | `0xF3402000`, INTID 69 | closed (`av-cam.bin`) | frame loop / VD | **probe opt-in** (16.67 ms tick is a placeholder) | `sysv-clock` | E9212 | M0 boot screen | verify the rate when a content frame exists |
| A32 | Camera front-end and media blocks | `0xF2000000..0xF5FFFFFF` (CamPig `0xF3000000`, CamCore `0xF3010000`, ...) | closed (`av-cam.bin`) | sensor pipeline | **missing** on AP (log-only) | - | E9202 | live view | none for M0 |
| A33 | NIC bridge | `0xF1500000` (SMC 1..3) | built-in `nic.c` (GPL) | EL3 service | **missing** | - | - | [U] | none |
| A34 | AP side of the CP link (P17.3/P17.4 IRQ 91/92, P18.8/P18.9 doorbell, link chardev) | GPIO pins in A11 | closed `pcie-if.ko` (INTID 92 handler `FUN_00103d18`, rising + oneshot) | doorbells both ways | **probe opt-in** | `cp-stub`, `cp-link=<chardev>` (runner adds it), `cp-link-bell` (E9376), `cp-link-bell-latch` (E9412), `cp-link-snap` (E9413: lifts the migration blocker; pair save/load identical to cold at epoch 6000; link state in vmstate blobs `a6700-cp-link-ctl`, `a6700-cp-link`, `a6700-link-bell-wire`), `cp-link-serve-pull` (E9424: serves CP `READ_REQ` `AP_DRAM` for exact AP request slots; 55/55 in m6a-r1) | E9241, E9376, E9410, E9411, E9412, E9413, E9424 | M5 link, M6 | none for the transport (E9412, E9424); the AP waits on CP replies to request A / cmd 4 (E9424) |
| A35 | AP-side CP stand-in (cp-peer reply contracts; not hardware) | CP ring rows, 62 slots | n/a (replaces the CP in AP-only runs) | answers `run_i` rows | **probe opt-in** (fire-and-forget acks, decoded replies, labelled PROBE stand-ins) | `cp-peer`, `cp-peer-stage=3`, `cp-adf-status-reply` + about 40 `cp-*` rows (h28 set); this session: `cp-adf-svc033f` (E9362, probe E9414), `cp-adf-so10` (E9364), `cp-adf-so10-vdf`, `cp-adf-svc0165-zero` (E9418), `cp-seq-probe-ackall` (E9419), `cp-hdmi-probe-zero`, `cp-adf-probe-0329-zero`, `cp-adf-probe-0327-zero` (E9426 PROBE: exact-header zero-status replies, bound 2 / 5 for `0x0117`, each reply logged), `cp-seq-probe-zero-sync` (E9429-E9440 LOOKAHEAD PROBE: minimal OK replies for decoded waiting senders of known families, send-only rows ack-only, unknown families logged `UNKNOWN-FAMILY`) | E9362, E9364, E9414, E9418, E9419, E9426, E9429, E9433-E9436, E9440 | M0 boot screen (AP-only probes; with zero-sync `run_i`, `process_power_on` return and the UI opens) | real-CP replies for every stand-in (M6); still UNKNOWN: imaging `0x90030001` PIDs `0x4051/0x40c5/0x4102/0x40ed/0x4139`, `0x91170319`, `0x9088076b` (not blocking, E9440) |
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
| C1 | CPU cluster, 4 cores | `tmon_cpu=0x0F` | RTOS (uITRON-style OSAL) | everything | **modelled** (Cortex-A15 AArch32 by choice; loader-exec uses `cortex-a53`); identity [U]: no MIDR read. Secondary release is the loader's mailbox + `sev` (no SGI/SCU/power register, E9432); under `-icount` with no deadline before 100 ms the first round-robin slice loses both releases, so standalone icount runs without an idle window need `cp-rr-slice-ns` (co-sim quantum already bounds it) | `cp-cores=4`, `cp-rr-slice-ns` (`--rr-slice-ns`, E9432) | E9231, E9244, E9432, R1 F6 | M5 link | static MIDR/MPIDR scan of `cpapp-b.bin` (R1 section 7) |
| C2 | GIC-400, PL011 | CBAR `0xF13A0000`, `0xF1000000` | - | IRQs, console (milestones go to log channel `0x8F013A`, a pure sink, E9409) | **modelled** | - | E9359, E9409 | M5 link | none |
| C3 | CP DRAM | model `cp.dram` `[0, 0x10000000)` (256 MiB) + `cp.memcfg2..4`; tomco memcfg windows sum 2 GiB | - | code, data, link descriptors (`0x01E1xxxx`, `0x01C72xxx`) | **modelled** (256 MiB block; extent open) | `cp-dram-window` (E9358) | E9358, E9395, R1 F7, R2 | M5 link | test a 2 GiB hypothesis (R2: D9XFN = 2 GiB [I low-medium]) against the CP window table before enlarging; keep opt-in |
| C4 | SCU, clock `0xF5400000`, pipeline `0xF5410000`, WDT `0xF1052000`, PCIe PHY, I2C, ADC, HS/Bonobo `0xF4800000`, dev `0xF483/484/485/493` | listed | CP drivers | housekeeping | **stub** (plain storage; WDT expiry not modelled); not involved in the secondary-core release (loader mailbox + `sev`, E9432) | various window flags | E9228-E9247, E9432 | M5 link | none until a CP wait names one |
| C5 | PBL timer compare IRQ | INTID 413 | OS tick | timers (PPI 30 too) | **probe opt-in** | `cp-timer-irq` | E9359 | M5 link | none |
| C6 | CP PCIe DMAC | `0xF6780000`, INTID 403 | `PCIDMA_INIT` | link DMA | **probe opt-in** (contract C1..C16; bank B serves only the four peer ring pages: all 55 AP-request payload pulls from AP DRAM aborted in m5e-r2, E9422; with `cp-link-peer-pull` all 55 are served by READ_REQ `AP_DRAM`, 0 aborts, E9424) | `cp-dmac-model` (required by `cp-link`); `cp-link-peer-pull` (E9424; `a6700_cp_run --cp-link-peer-pull`) | E9239, E9246, E9422, E9424 | M5 link, M0 boot screen (co-sim) | none for the request bodies (E9424); next: why the CP servers `0x590498`/`0x400AA4` do not reply (E9424 section 6) |
| C7 | CP PCIe endpoint | EP side of the link | `loader_spi.bin` `PCIe_EP_*` | link bring-up | **probe opt-in** | `cp-pcie-ep=respond` (`--pcie-ep-respond`) | E9222, R1 | M5 link | none |
| C8 | OctalSPI controller (to Adam) | `0xF1054000` | `OctalSPI_Adam_*`, driver loop `0x162314`, `OctalSPI_Adam_hw_init` `0x15F854`, `sys_adam_ospi_initialize` `0x161F3C` | Adam loader/app transfer (G5) | **probe opt-in** (config idle, RDSR/RDID, PHY ready; with `adam-stub`: config regs `0x100`/`0x200` (`72`/`65`, inverse ext byte `+0xE0[7:0]`), write-opcode check `+0x08`, RDID capture window `0x20..0x3F` [A] (an ID at all 256 delays fails the CP's calibration, E9428), direct window `0xD4000000..0xDBFFFFFF` as the stub region; without `adam-stub` the window is still plain RAM) | `cp-ospi-model` (E9351), `cp-ospi-flash` + NOR image (E9357; no Adam input), `adam-stub` (E9428) | E9351, E9353, E9355, E9357, E9409, E9423, E9428 | first content frame [I] (via Adam) | none for the boot transfers (`adam-r8` passes hw_init and G5..G7) |
| C9 | AIF/AIC, CAMTDL, F348, RDCL ports, ZPD | `0xF3411000..`, `0xF3480000`, `0xF5800000` | camera pipeline | sensor/display paths | **stub** (opt-in storage groups) | `cp-aif-window`, `cp-aif-window2`, `cp-aif-family 9`, `cp-camtdl-window`, `cp-camtdl-ports 5`, `cp-tdlaif-ports 3`, `cp-f348-window`, `cp-zpd-window` | E9228, E9245, E9247 | live view | none |
| C10 | CP link endpoint (ring `0x03F80000`, AP page `0x403F80000`, inbound bell INTID 290/289) | - | ring send/receive, `0xBD2380` ring-back | AP-CP messages | **probe opt-in** (WRITE/READ_REQ/READ_RESP/BELL frames; serves `CP_POOL` reads from CP DRAM) | `cp-link` (needs `cp-dmac-model`); `--cp-link-snap` + `--snapshot-drive` (E9413: CP device vmstate blobs `cp-regs`, `cp-zpd`, `cp-pcie-ep`, `cp-dmac`, `cp-ospi`, `cp-mmio`, `cp-pc-sample`, `cp-link-bell-out`, `cp-link-ctl`, `cp-link`, shared `a6700-timebase`; pair save/load verified) | E9226, E9240, E9395, E9413, E9422, E9424, E9425 | M5 link, M0 boot screen (co-sim) | CP `READ_REQ` space `AP_DRAM` implemented (`cp-link-peer-pull`, E9424): 55/55 AP request bodies delivered in m6a-r1; the Adam event task answered `0x92F00962` (56 B to `0x830A097D`), but OptionInstall (request A) and LIF cmd 4 sent no reply (E9424). Once bodies arrive the CP delivers with `osal_snd_msg(dst, buf)` (`0x55F8BE`) and services reply through the remote hook `0x019CA468` into the PCIEIF send tasks, which already published 46 CP messages in m5e-r2 (E9425); no model change is needed on the CP side for the 55 rows |
| C11 | CP GPIO (`a6700-gpio` at `0xF101D000`), incl. P18.3/P18.2 bell out | port 18 pins 3/2 | `0xBD2380` read-invert toggle (direction bit never set, dir `0x0` x24) | CP -> AP doorbell; Adam boot GPIOs (C13) | **probe opt-in** (bell out with latch read-back [A]) | `cp-link-bell-out` (E9410; sets `p18-bell-mask 0xC`, `p18-latch-rdata`) | E9407, E9410, E9412 | M5 link | none for the bell; Adam pins in AD2 |
| C12 | CP loader exec (AArch64 EL3 stage) | `0xFE049000`; mailbox `0xFE005000` (byte `+0x1C+cpu`, entry `+0xC+4*cpu`), pen `0xFE0494C0..DC` (WFE = QEMU yield) | `loader_spi.bin` | CP boot | **probe opt-in**; icount release verified with `cp-rr-slice-ns=1000000` (`icx-r1`, E9432) | `cp-loader-exec` (`--loader-exec`) | E9222, E9244, E9432 | M5 link | none |
| C13 | CP SIO (`INT_NO_SIO0..5`, `pbl_sio_*`) | [U] | `[SIO_DEBUG]`, Bonobo, Piroshki audio | aux MCUs | **missing** (channel mapping [U]) | - | R3 | live view | decode only when a CP wait names it |
| C14 | CP view of the AP file service (LoadFile, DMM) | queue `0x80BD017A`, DMM qid `0x2A` | `FUN_0062be3a`/`0x62BE40` | `adam_app.bin`, `default.nab` | **missing** (no AP reply in any run) | - | E9409 | first content frame [I] (Adam) | needed at G8 only after G2/G3 pass |
| C15 | CP DMA330 x2 (PL330) | `0xF1056000` / `0xF1057000`; event n -> INTID `0x138+n` / `0x159+n`, abort -> `0x158` / `0x179`; channel config `0xF1058000..0xF1059FFF` | init `0xBD9C38`, job `0x572BFC`, DBGINST path `0xBD9BCA..0xBD9C1E`, ISR `0xBD98FC` | Adam loader/app/NB transfers; other CP DMA | **probe opt-in** (QEMU `pl330`, AP pattern; no CR0..CRD read by the driver [O-neg]; channel config pages storage [A]); `cp-dma-window` stays the storage-only alternative | `cp-dma330` (`--cp-dma330`, E9428) | E9227, E9236, E9428 | first content frame [I] (via Adam) | verified for the G5/G7 Adam transfers (`adam-r8`); other CP users of the pl330 not yet checked |

CP firmware services reached by the 55 AP requests of `m5e-r2` (E9425; run natively, no device model, not table rows): UPM-comm server `0x58AA20` (qid `0x9092083F`, state mirror, no reply), touch task `0x1EA684` (`0x9101085C`, per-type device ops only when `[0x016E758C] != 0`, no reply), SIRCS task `0x57AB1C` (`0x92A007EC`, driver op table `0x01ACDB3C` [U]), relay/sink `0x5903D4` (`0x902808AD`), Adam driver event task `0x15DE8C` (`0x92F00962`, observed events only set flags), OptionInstall time-manager server `0x590498` (`0x90280964`, **reply required**, from option struct `0xBFC704()`), lens-BL server `0x400AA4` (`0x912503D0`, **reply required**, cmd 4 -> `{4,0}`). None reads Adam state, a sensor or Bonobo. Sender-only in the CP: `0x92A208FC`, `0x928708F7`, `0x916C0738`. Possible device dependencies [U]: touch controller (C-row not yet assigned) and SIRCS driver ops; neither is needed while the TP state word is 0.

## 3. Adam (AI unit, booted by the CP over OSPI)

Adam is modelled only from the CP side: opt-in `adam-stub` (E9428, contract E9423 section 5; no Adam code executes).
Gate list `ADAM_BOOT` -> `ADAM_READY` in E9409 section 3, refined in E9423 section 3. With the rebuilt Backup (map A from
map B, [A]), `cp-dma330` and `adam-stub` the standalone config-E CP passes G2..G7 and waits at G8 (LoadFile `adam_app.bin`,
`0x62BE40`) [O gates, `adam-r8`]; the earlier stop `0x010BC9EC = 5` (E9398) was the map-A pin input (E9423). G8 onward
needs the AP file service (co-sim).

| # | Block | Base / interface | Firmware | Use | Emulator status | Opt-in | E-IDs | Needed for | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AD1 | Adam core (AArch32 Cortex-A/R class, CP15) + INTROM + NPU | own address space (loader `0x0FEC0000`, NB `0x17800000`) | loader package in `cpapp-b.bin` (VA `0xC2EA00`), `/system/adam_app.bin` (`436c2426...`), `default.nab` (`1c3d9c7a...`) | AI recognition | **probe opt-in** (`adam-stub`: CP-side contract only, no Adam execution; loader received with body SHA-256 `66527256...` = image, boot 1 accepted) | `adam-stub`, `adam-stub-status=<path>`, `adam-stub-rdy-ns` (E9428) | E9409, E9423, E9428, R1 F1-F4 | first content frame [U]; live view (AF); not M6 [I, E9423 section 9] | co-sim: AP file service LoadFile `adam_app.bin` (G8) |
| AD2 | Adam boot GPIOs: P8.4 out (boot request), P9.7 in (BOOT_RDY), P9.4 in (BOOT_ERR, active low [I]) | CP `a6700-gpio` `0xF101D000`: SET `0xF1025044` bit 4; RDATA `0xF1026010` bits 7 and 4 (pin ids from Backup `0xF90B0C..15`, map B values 8/4, 9/7, 9/4) | `0x628D00..0x628E2C`, driver `0xBDAB7E..0xBDB0FA` | G2: P9.4 must read 1 right after P8.4 set, P9.7 nonzero within 100 one-tick polls | **probe opt-in** (G2 passes in `adam-r3..r8` with the rebuilt Backup [A]; P9.7 after 1 ms [A], P9.4 = 1 [A]) | `adam-stub` + Backup `make-adam`/`make-mapb` (E9428) | E9398, E9409, E9394, E9423, E9428 | first content frame [I] | none (retail map-A producer [U]) |
| AD3 | Adam register page and status word over the OSPI direct window | Adam `0x0101B000` boot request (write 0), `0x0101B004` status (DMA read), `0x0101B010` entry, `0x0101B070..7C` security, `0x01010800` bank, `0x01010C50` drive (write-only, < 1<<22, E9428); CP window `0xD4000000 + adam` | `0x153B68` (G11, G17), `0x628D7E`, `0x628DCA`, `0x628DE6`, hw_init `0x15FC04` | loader status `0xFFFFFFFF` -> `0`; app status `<2`, `2`, `3` | **probe opt-in** (security, entry, boot 1 observed in `adam-r8`; status words only from a declared [A] script, not yet read: G11 follows G8) | `adam-stub` + `adam-stub-status=<path>` (E9428) | E9409, E9423, E9428 | first content frame [I] | G11/G17 need the co-sim past G8; status values remain Adam's own computation [U] |
| AD4 | Adam DDR + Synopsys DDR PHY | own | loader DDR training code | Adam memory | **missing** | - | R1 F3 | never as a model [I] (internal to Adam) | none |

Backup flag byte `0x01A12471 = 1` is the second blocker behind G2 (G3, code 3) [I, E9398]; writer `0x62C730` -> `0x54FF0C`,
which fails because Backup modules `0x2F0`/`0x2F1` (Adam config, six items) are absent from map A and present in map B
[O, E9423].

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
| CP (C1-C15) | 3 | 2 | 8 | 2 | 15 |
| Adam (AD1-AD4) | 0 | 0 | 3 | 1 | 4 |
| Aux (X1-X5) | 0 | 0 | 0 | 5 | 5 |
| **Total** | **10** | **7** | **21** | **22** | **60** |

Against R4's 34 rows (modelled 7, stub 5, probe opt-in 8, missing 14): LDEC (A13) moved from missing to probe opt-in
(E9421; verified in a run since E9443); A34 now carries the link opt-ins; A35 (CP stand-in, probe opt-in) and A36 (display output,
missing) are new rows. Recount on 2026-12-02 after E9424-E9432: unchanged (the new opt-ins sit on rows that were already probe opt-in:
A34/A35, C1, C6, C8, C10, C12, C15, AD1-AD3). Recount after E9429-E9444 and E9437-E9439: unchanged (GPE A30, LDEC A13, PL330 A18 and A35 gained opt-ins on rows that were already probe opt-in or modelled; the Backup-item findings of E9437-E9439 add no row and change no class). C14 (AP file service, LoadFile) stays **missing** and is the next row to
change (needed at G8). Recount with a short script that matches `^\| (AD|A|C|X)\d+ \|` rows and the first
`**modelled|stub|probe opt-in|missing**` cell (BSD `grep -E` mishandles `\|`).
