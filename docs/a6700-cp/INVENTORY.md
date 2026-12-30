# ILCE-6700 hardware and module inventory (current status)

One row per hardware block, per side (AP, CP, Adam, aux MCU), with its **current** emulator status. Facts that hold:
[FINDINGS.md](FINDINGS.md). Row history (every earlier status, option recipe, first run and recount) is preserved verbatim in
[docs/archives/inventory-history-2026-12.md](../archives/inventory-history-2026-12.md), which also carries the phase-1 edits of
2026-12-14 (live-camera notes in C1, C2, C3, C7, C21, C32, the memory rows). Seeds: [R4](research/R4-module-inventory.md)
(AP blocks, modules), [R5](research/R5-ldec-and-missing-modules.md), [R1](research/R1-soc-and-cp-identity.md),
[R2](research/R2-memory-and-flash.md), [R3](research/R3-aux-controllers.md). E-ids resolve with
`python -m tools.research.knowledge_map query E<id>`.

## How to maintain

- **A change to a device contract updates its model file under [models/](models/) in the same change**, and this index row if Status or Audit changes: the status, the option names the code accepts (`a6700_options.json`), the record. Replace the old text; do not append history (the record keeps it). Re-read the file right before editing; other agents edit it concurrently.
- The index holds one compact row per block (Status, Audit, model file). The text lives in the model file under `models/`: Identity, Status and options, Sources audited, Function coverage, Code, Open, Records. A subagent brief names the model file(s) to read, never this whole index.
- Status words (exactly one per row): **model** (device or contract model, default-on with an `=off` control, per `emulators/qemu-a6700/AGENTS.md` section 10 and `tests/test_a6700_default_on.py`), **stand-in** (host-made reply or input, default-on only where the frontier uses it, else opt-in; labelled in records), **opt-in** (alternative boot mode, probe, input-bound or harness-managed option, off by default), **stub** (storage-only or fixed-value window, no behaviour), **missing** (only the read-zero/log-only catch-all, or nothing). A **missing** row becomes a blocker as soon as the missing-model check of [SOLVER_PLAYBOOK.md section 2d](SOLVER_PLAYBOOK.md) matches it.
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown, [W] upstream lead. Do not upgrade an [I] when copying it.
- Bases are physical addresses; INTID = GIC SPI + 32. AP catch-alls: `a6700-soc` `0xF0000000..0xF1FFFFFF`, `a6700-f2` `0xF2000000..0xF5FFFFFF`, `a6700-pcie` `0xF6000000..0xF7FFFFFF` (read zero, log). CP default is fail closed (`cp.unmapped`); a page served by `cp-reg-store` plain storage returns what was written and never stops the run, so a polled bit there is a missing model, not a fault (E9883).
- Backlog item ids AP-xx / CP-xx are those of E6700019 (2026-12-13 dump-by-dump disposition).

## 1. AP (CXD90057, 4 x Cortex-A35, Linux 4.9)

| # | Block | Status | Audit | Model file |
| --- | --- | --- | --- | --- |
| A1 | GIC-400 | model | not audited | [A1](models/A1-gic-400.md) |
| A2 | ARMv8 generic timer | model | not audited | [A2](models/A2-arm-generic-timer.md) |
| A3 | PMU | missing | not audited | [A3](models/A3-pmu.md) |
| A4 | UART0..4 (PL011) | model | not audited | [A4](models/A4-uart-pl011.md) |
| A5 | SPI0..4 (PL022) | opt-in | not audited | [A5](models/A5-spi0-pl022.md) |
| A6 | I2C0/1 (DesignWare): master per the GPL driver (plan AE), `ap-ccg-hpi` target at 0x08 on i2c0 | model | partial | [A6](models/A6-i2c-designware.md) |
| A7 | SCU (clock, reset, OCTRL, WDT_MISC) | model | partial | [A7](models/A7-scu.md) |
| A8 | PBL hwtimer ch0..3 | model | not audited | [A8](models/A8-pbl-hwtimer.md) |
| A9 | PBL ADC | model | not audited | [A9](models/A9-pbl-adc.md) |
| A10 | WDT (timer ch16) | missing | not audited | [A10](models/A10-wdt.md) |
| A11 | GPIO ports 0..18 | model | partial | [A11](models/A11-gpio.md) |
| A12 | SIO ch0..2 | opt-in | partial | [A12](models/A12-sio.md) |
| A13 | LDEC (LZ77 decoder) | model | not audited | [A13](models/A13-ldec.md) |
| A14 | Memory Stick | missing | not audited | [A14](models/A14-memory-stick.md) |
| A15 | SDIF0/1, MMC | opt-in | not audited | [A15](models/A15-sdif-mmc.md) |
| A16 | eMMC0 (Arasan SDHCI) | model | not audited | [A16](models/A16-emmc0-sdhci.md) |
| A17 | crypt-emmc | stub | not audited | [A17](models/A17-crypt-emmc.md) |
| A18 | DMA330 x2 (PL330) | model | not audited | [A18](models/A18-dma330.md) |
| A19 | DDRC / DDR PHY | model | complete | [A19](models/A19-ddrc-ddr-phy.md) |
| A20 | USB wrapper / PHY | stub | not audited | [A20](models/A20-usb-wrapper-phy.md) |
| A21 | DWC3 core | opt-in | not audited | [A21](models/A21-dwc3.md) |
| A22 | FUSB OTG | missing | not audited | [A22](models/A22-fusb-otg.md) |
| A23 | PCIe pcie_i (RC) | model | not audited | [A23](models/A23-pcie-rc.md) |
| A24 | PCIe pcie_m0/m1/c/n | missing | not audited | [A24](models/A24-pcie-m-c-n.md) |
| A25 | PCIe eDMA channel 0 | model | partial | [A25](models/A25-pcie-edma.md) |
| A26 | SPAcc crypto | missing | not audited | [A26](models/A26-spacc.md) |
| A27 | FEC | missing | not audited | [A27](models/A27-fec.md) |
| A28 | eSRAM | model | not audited | [A28](models/A28-esram.md) |
| A29 | AP mask ROM (upper page) | stub | not audited | [A29](models/A29-ap-mask-rom.md) |
| A30 | GPE0/GPE1 (2D engine) | model | not audited | [A30](models/A30-gpe.md) |
| A31 | SYSV frame clock | model | not audited | [A31](models/A31-sysv-frame-clock.md) |
| A32 | Camera front-end and media blocks | missing | not audited | [A32](models/A32-camera-frontend.md) |
| A33 | NIC bridge | missing | not audited | [A33](models/A33-nic-bridge.md) |
| A34 | AP side of the CP link | model | not audited | [A34](models/A34-ap-cp-link.md) |
| A35 | AP-side CP stand-in (cp-peer) | stand-in | not audited | [A35](models/A35-ap-cp-stand-in.md) |
| A36 | Display output and video-plane mix | missing | not audited | [A36](models/A36-display-output.md) |
| A37 | AP key input path | stand-in | not audited | [A37](models/A37-ap-key-input.md) |
| A38 | SYSV camera V interrupt | model | not audited | [A38](models/A38-sysv-camv-irq.md) |
| A39 | AP CPU view of DRAM | model | not audited | [A39](models/A39-ap-cpu-dram-view.md) |
| A40 | SABIN vector units 0xF3070000 (`apsabin`) | model | partial | [A40](models/A40-ap-sabin.md) |
| A41 | AP rc resize engines 0xF30A0000 (`aprc`) | model | partial | [A41](models/A41-ap-rc.md) |
| A42 | AP JPEG units 0xF3020000 (`apjpeg`) | model | not audited | [A42](models/A42-ap-jpeg.md) |
| A43 | AP video encoder core 0xF3800000 (`imola`) | model | not audited | [A43](models/A43-ap-imola-encoder.md) |

Kernel modules: 120 `.ko` captured; `pciedma` is built in; 8 named by `insmod_drv2` are absent and none of the absences stops
the boot ([R5](research/R5-ldec-and-missing-modules.md) section 1).

## 2. CP ("Cetus" imaging front end, AArch32, `sony-a6700-cp`)

| # | Block | Status | Audit | Model file |
| --- | --- | --- | --- | --- |
| C1 | CPU cluster, 4 cores | model | partial | [C1](models/C1-cpu-cluster.md) |
| C2 | GIC-400, PL011 x4 | model | not audited | [C2](models/C2-gic-pl011.md) |
| C3 | CP DRAM (wiring and windows) | model | not audited | [C3](models/C3-cp-dram-wiring.md) |
| C4 | SCU, clock, pipeline, WDT, HS/Bonobo, misc pages | stub | not audited | [C4](models/C4-scu-clock-pipeline.md) |
| C5 | PBL timer compare IRQ | model | not audited | [C5](models/C5-pbl-timer-irq.md) |
| C6 | CP PCIe DMAC | model | not audited | [C6](models/C6-cp-pcie-dmac.md) |
| C7 | CP PCIe endpoint | opt-in | partial | [C7](models/C7-cp-pcie-endpoint.md) |
| C8 | OctalSPI controller (to Adam) | model | not audited | [C8](models/C8-ospi-controller.md) |
| C9 | AIF/AIC, CAMTDL, F348, RDCL, ZPD, VPH windows | stub | not audited | [C9](models/C9-aif-f348-vph-windows.md) |
| C10 | CP link endpoint | model | not audited | [C10](models/C10-cp-link-endpoint.md) |
| C11 | CP GPIO (bell out, PRSNT pin) | model | partial | [C11](models/C11-cp-gpio.md) |
| C12 | CP loader exec (AArch64 EL3 stage) | opt-in | not audited | [C12](models/C12-cp-loader-exec.md) |
| C13 | CP SIO | model | not audited | [C13](models/C13-cp-sio.md) |
| C14 | CP view of the AP file service | missing | not audited | [C14](models/C14-cp-file-service.md) |
| C15 | CP DMA330 x2 (PL330) | model | not audited | [C15](models/C15-cp-dma330.md) |
| C16 | CP PBL ADC | model | not audited | [C16](models/C16-cp-pbl-adc.md) |
| C17 | CP key, eye, dial and touch inputs | model | not audited | [C17](models/C17-cp-gpio-keys.md) |
| C18 | CP to AP key path | model | not audited | [C18](models/C18-cp-key-path.md) |
| C19 | CP hardware JPEG codec, 5 units | model | not audited | [C19](models/C19-cp-jpeg.md) |
| C20 | CP GPE, 2 units x 2 cores | model | not audited | [C20](models/C20-cp-gpe.md) |
| C21 | CP MTG sync channel RECV | model | not audited | [C21](models/C21-cp-mtg-recv.md) |
| C22 | CP MTG reference V | model | not audited | [C22](models/C22-cp-mtg-ref-v.md) |
| C23 | CP PBL TPU counters (units 3..6) | model | not audited | [C23](models/C23-cp-pbl-tpu.md) |
| C24 | CP event-router unit 1 | model | not audited | [C24](models/C24-cp-event-router-u1.md) |
| C25 | CP IDT SA (seven interrupt banks; off = plain storage) | opt-in | not audited | [C25](models/C25-cp-idt-sa.md) |
| C26 | CP model-less register pages (PBL arbiter F3000000..F3002FFF, E6700041) | stub | not audited | [C26](models/C26-cp-model-less-pages.md) |
| C27 | CP VPH and unit-2 sync/timer chain | model | not audited | [C27](models/C27-cp-vph-u2-sync.md) |
| C28 | CP CetusSlvsecMphy (SLVS-EC M-PHY) | model | not audited | [C28](models/C28-cp-slvsec-mphy.md) |
| C29 | CP video output units | model | not audited | [C29](models/C29-cp-video-output.md) |
| C30 | HDMI CEC controller `0xF4810000` (`cp-cec`; earlier "transfer-engine page") | model | partial | [C30](models/C30-cp-transfer-engine.md) |
| C31 | CP lens detect and generic lens (`cp-lens`) | model | not audited | [C31](models/C31-cp-lens-detect.md) |
| C32 | CP SPI0 (PL022) slave and GPIO REQ/ACK | opt-in | not audited | [C32](models/C32-cp-spi0-slave.md) |
| C33 | CP eFuse block and DDR controller/PHY after it | model | partial | [C33](models/C33-cp-efuse-ddr.md) |
| C34 | CP FUSB GPIO-interrupt block (GPIOINT, 0xF1030000) | model | partial | [C34](models/C34-cp-gpioint.md) |
| C35 | CP CamCore register space (CAM0, CAM1, CAM2, CLV containers, 64 pages; L2 +0x810 pinned) | model | partial | [C35](models/C35-cp-camcore.md) |
| C36 | CP STP block (PBL STP engine, 7 units at 0xF4030000 + n*0x100000; unit 4 on the boot path) | model | partial | [C36](models/C36-cp-stp.md) |
| C37 | CP HDMI TX block (0xF1280000..0xF129FFFF as one device, cp-hdmitx; 0xF12C0000 and 0xF1348000 owner [U]) | model | partial | [C37](models/C37-cp-hdmitx.md) |
| C38 | CP panel, mixer and video plane | model | not audited | [C38](models/C38-cp-panel.md) |
| C39 | CP still development units (`cp-camcore-events`) | model | not audited | [C39](models/C39-cp-still-development.md) |
| C40 | CP OPD unit and sensor exposure (`cp-opd`) | model | not audited | [C40](models/C40-cp-opd-exposure.md) |
| C41 | CP SPI master and PL080 DMA (`cp-aspi`) | model | not audited | [C41](models/C41-cp-spi-master-pl080.md) |
| C42 | CP movie live view path | model | not audited | [C42](models/C42-cp-movie-live-view.md) |
| C43 | CP audio DMA `0xF48A1000` (`cp-audio`) | model | not audited | [C43](models/C43-cp-audio.md) |

## 3. Adam (AI unit, booted by the CP over OSPI)

Adam is a model from plan AI phase 1 (E6700042, owner decision 2026-12-16, default on): two cortex-a7 cores, the register page and the boot GPIOs. Plan AI2 (E6700044, default on under `adam`) adds the devices the loader needs: GIC, timers, UART, copy engine, DDR, DDR controller, PHY and the CP 0xF8 RAM. The model text is in [AD1](models/AD1-adam-core.md) to [AD5](models/AD5-adam-peripherals.md). Plan AO and plan AP (E6700049) add the SP804 x4 with per-timer interrupts, the NPU, JNP, AIF and key-block pages, the NB archive writes, the 0x93 read request and the DDRC bit 31; plan AQ (E6700050) adds the Adam GIC idle-EOIR rule. Status and Audit of the rows below are unchanged.

| # | Block | Status | Audit | Model file |
| --- | --- | --- | --- | --- |
| AD1 | Adam core, INTROM, NPU | model | not audited | [AD1](models/AD1-adam-core.md) |
| AD2 | Adam boot GPIOs P8.4 / P9.7 / P9.4 | model | not audited | [AD2](models/AD2-adam-boot-gpios.md) |
| AD3 | Adam register page and status word | model | not audited | [AD3](models/AD3-adam-register-page.md) |
| AD4 | Adam DDR, DDR controller and DWC PHY | model | not audited | [AD4](models/AD4-adam-ddr-phy.md) |
| AD5 | Adam GIC, timers, UART, copy engine and clock/GPIO pages | model | not audited | [AD5](models/AD5-adam-peripherals.md) |

## 4. Aux MCUs and modules

| # | Block | Status | Audit | Model file |
| --- | --- | --- | --- | --- |
| X1 | Darwin power IC, Cortex-M3 (Base Timer 0x40025000 and `base-timer`, E6700050) | model | partial | [X1](models/X1-darwin.md) |
| X2 | Bonobo IS/lens MCU, Renesas H8 | model | partial | [X2](models/X2-bonobo.md) |
| X3 | Two ST QFNs | missing | not audited | [X3](models/X3-st-qfns.md) |
| X4 | Wi-Fi/BT module Type1DR (Murata) | model | partial | [X4](models/X4-wifi-bt.md) |
| X5 | I/O expander behind ioexp.ko | missing | not audited | [X5](models/X5-io-expander.md) |
| X6 | Darwin FM3 MFS core, channels 0..7 (UART, CSIO master and slave, I2C mode) | model | partial | [X6](models/X6-darwin-mfs.md) |
| X7 | Darwin I2C bus (MFS3 master) and device table | model | partial | [X7](models/X7-darwin-i2c-bus.md) |
| X8 | PMBus rail controllers 0x60 and 0x68 (4 pages, PEC, NVM image) | model | partial | [X8](models/X8-pmbus-rails.md) |
| X9 | Darwin PMIC at the variant address (0x77 on this board) | model | partial | [X9](models/X9-pmic.md) |
| X10 | Charger 0x6B ("Borscht", BQ25703A by register layout) | model | partial | [X10](models/X10-charger-bq25703a.md) |
| X11 | USB-PD controller 0x08 (Cypress CCG over HPI); Darwin instance and AP instance on i2c0 (`ap-ccg-hpi`, plan AE) | model | partial | [X11](models/X11-pd-ccg.md) |
| X12 | Power monitor 0x40 (INA226 register map) | model | partial | [X12](models/X12-pwrmon.md) |
| X13 | Darwin MFS2 wire and absent peer | stand-in | partial | [X13](models/X13-mfs2-peer.md) |

Physical controls (owner reference, 2026-12-10): no hardware path for the Photo/Video/S&Q ring is mapped; control state
during the live dumps was mode dial A, ring on Photo, power on (archive section 4).

## 5. Memory, storage and shared links

| # | Block | Status | Audit | Model file |
| --- | --- | --- | --- | --- |
| M1 | AP DRAM, Micron D8CZK | model | partial | [M1](models/M1-ap-dram-d8czk.md) |
| M2 | CP DRAM, Micron D9XFN | model | partial | [M2](models/M2-cp-dram-d9xfn.md) |
| M3 | eMMC | model | not audited | [M3](models/M3-emmc.md) |
| M4 | CP SPI boot flash | opt-in | not audited | [M4](models/M4-cp-spi-boot-flash.md) |
| L1 | AP to CP PCIe (iATU, 0xB_ window, MEM link, PRSNT) | opt-in | partial | [L1](models/L1-ap-cp-pcie.md) |
| L2 | SPI0 boot link (AP PL022 master, CP PL022 slave) | opt-in | partial | [L2](models/L2-spi0-boot-link.md) |
| L3 | AP to Darwin SIO link | opt-in | partial | [L3](models/L3-ap-darwin-sio-link.md) |

## 6. Counts (2026-12-25, the first bold status word of each row; the test recounts them from the table above)

| Side | model | stand-in | opt-in | stub | missing | rows |
| --- | --- | --- | --- | --- | --- | --- |
| AP (A1-A43) | 24 | 2 | 4 | 3 | 10 | 43 |
| CP (C1-C43) | 35 | 0 | 4 | 3 | 1 | 43 |
| Adam (AD1-AD5) | 5 | 0 | 0 | 0 | 0 | 5 |
| Aux (X1-X13) | 10 | 1 | 0 | 0 | 2 | 13 |
| Memory (M1-M4) | 3 | 0 | 1 | 0 | 0 | 4 |
| Shared links (L1-L3) | 0 | 0 | 3 | 0 | 0 | 3 |
