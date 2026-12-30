# ILCE-6700 findings: current-truth digest

Only statements that hold now, each with its record(s). Labels are copied from the records: [O] observed,
[O-neg] negative observation, [I] inference, [A] assumption, [U] unknown, [W] upstream lead (not a6700
evidence). Everything this page used to hold (per-batch updates, the old opt-in table, all milestone
history, the correction table, process rules, the full evidence index) is preserved verbatim in
[docs/archives/findings-history-2026-12.md](../archives/findings-history-2026-12.md).

- Handoff, regression heads, binaries, next steps: [NEXT_SESSION.md](NEXT_SESSION.md).
- Device rows with their current emulator status: [INVENTORY.md](INVENTORY.md).
- Rules: [AGENTS.md](AGENTS.md); procedures: [A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md).
- Status of every a6700 record (current, historical, superseded, retracted, unreviewed): the record index of
  [docs/map/qemu-a6700.md](../map/qemu-a6700.md) (source: `[record_status]` in
  `docs/map/sources/qemu-a6700.toml`); `knowledge_map query E<id>` prints it. A record marked superseded
  or retracted is not cited here.
- Decoding notes (git-ignored `notes/` folders) and what of them is not yet durable:
  [NOTES_INDEX.md](NOTES_INDEX.md).

**Keeping it current.** A record that changes what holds edits the one statement here (and its INVENTORY
row), sets its status in the map record status layer, and runs `a6700_summaries --write`. A statement that
stops holding is deleted here, not struck through: the record and the archive keep it. Sections 1 and 8
are generated; edit `summary.toml`, the frontier table or the map, not the blocks.

## 1. Frontier and current batch (generated)

<!-- generated:a6700-update -->
<!-- Rendered by `python -m tools.research.a6700_summaries --write` from the records and the map; edit the sources, not this block. -->
**Update 2026-12-30 (E6700052-E6700076; map claims C6700050-C6700073; C6700059 retracted (superseded by C6700063); C6700060 retracted (superseded by C6700064); C6700061 retracted (superseded by C6700065); C6700062 retracted (superseded by C6700064)), current frontier:**

- **F33 (open):** Functions beyond the shooting screen: the still picture file and the lens. Facts: E6700061, E6700062, E6700063, E6700064, E6700065, E6700066, E6700067, E6700068, E6700069, E6700070, E6700071, E6700072, E6700073, E6700074, E6700075, E6700076. Hypotheses ([table](frontier/F33.toml), updated 2026-12-30):
  - Decided rows (statements in the table): refuted F33-H4, F33-H9; supported F33-H1, F33-H5, F33-H6, F33-H2, F33-H3, F33-H7, F33-H8.

Records in this batch (titles from the records):

- [E6700052](../evidence/6700052-a6700-boot-to-shooting-screen.md) ILCE-6700 simulator: the power-on runs through Adam and the CP-Darwin link to the camera's shooting screen, and reports the SD slot as the card option says
- [E6700053](../evidence/6700053-a6700-panel-live-view.md) ILCE-6700 simulator: the panel shows the camera's shooting screen over a moving colour test pattern
- [E6700054](../evidence/6700054-a6700-camera-timing-epochs-determinism.md) ILCE-6700 simulator: camera V at 54 MHz, short launcher epochs while the CP link is live, and repeatable runs
- [E6700055](../evidence/6700055-a6700-operator-inputs-panel.md) ILCE-6700 simulator: keys, dials, touch, eye sensor, hinge and the panel's reversal work on the firmware's own paths
- [E6700056](../evidence/6700056-a6700-clock-change-power-off.md) ILCE-6700 simulator: the CP clock change completes, and power-off runs up to the AP's wait for the C2M_OFF line; the supply is not cut yet
- [E6700057](../evidence/6700057-a6700-wifi-bluetooth.md) ILCE-6700 simulator: the BCM4339 Wi-Fi and Bluetooth halves are modelled, default on, and idle
- [E6700058](../evidence/6700058-a6700-still-capture-raw-frame.md) ILCE-6700 simulator: S2 with a card runs the capture sequence and writes a full raw frame of the test pattern into CP RAM
- [E6700059](../evidence/6700059-a6700-playback-card-picture.md) ILCE-6700 simulator: PLAY shows the card's JPEG picture with date and number; the picture is turned by 180 degrees
- [E6700060](../evidence/6700060-a6700-power-off-by-switch.md) ILCE-6700 simulator: the power switch ends in "powered-off", a setting is kept on the second start, and the start keys are UP at 3.0 s and ENTER at 4.0 s
- [E6700061](../evidence/6700061-a6700-playback-upright-live-view-open.md) ILCE-6700 simulator: playback is upright with the camera's resting posture; live view still does not return from playback
- [E6700062](../evidence/6700062-a6700-still-capture-blade-sensor-curtain-events.md) ILCE-6700 simulator: still capture passes the SGC1 start, the link training and the blade check, and still ends in the camera error screen because the curtain events are missing (NOT WORKING)
- [E6700063](../evidence/6700063-a6700-lens-interface-static-decode.md) ILCE-6700 CP: the lens interface (UART, pins, frame format, power-up handshake, start-up commands) decoded statically; no model
- [E6700064](../evidence/6700064-a6700-shot-ends-without-camera-error.md) ILCE-6700 simulator: a shot ends without the camera error screen (shutter unit model and SGC1 stop); no development yet
- [E6700065](../evidence/6700065-a6700-playback-return-to-live-view-ap-engines.md) ILCE-6700 simulator: live view returns after playback; the AP's av-cam runs the VGA-cache resize on AP engines
- [E6700066](../evidence/6700066-a6700-integration-check-and-review-of-the-shot-and-return-models.md) ILCE-6700 simulator: integration check of the merged shutter, SGC1 and AP engine models, and open review findings
- [E6700067](../evidence/6700067-a6700-still-development-jpeg-file-and-quick-shots.md) ILCE-6700 simulator: a shot is developed and written as ARW and JPEG, and shots follow each other over the CP's SPI link to Adam
- [E6700068](../evidence/6700068-a6700-generic-lens-aperture-focus-drive.md) ILCE-6700 simulator: a generic lens with aperture and focus drive; autofocus does not work
- [E6700069](../evidence/6700069-a6700-automatic-exposure-opd.md) ILCE-6700 simulator: automatic exposure closes its loop over the OPD unit; F11 does not settle
- [E6700070](../evidence/6700070-a6700-movie-live-view-and-encoder-core.md) ILCE-6700 simulator: movie live view runs and the encoder core answers; photo after movie does not work
- [E6700071](../evidence/6700071-a6700-uhs-card-link-stop-and-lockstep-skew.md) ILCE-6700 simulator: a 64 GiB UHS-I card, and two stops of the co-simulation fixed
- [E6700072](../evidence/6700072-a6700-integration-checks-and-reviews.md) ILCE-6700 simulator: integration checks and reviews since E6700066, and what they do not cover
- [E6700073](../evidence/6700073-a6700-movie-recording-end-to-end.md) ILCE-6700 simulator: a movie is recorded to a finalized MP4 on the card
- [E6700074](../evidence/6700074-a6700-autofocus-af-s.md) ILCE-6700 simulator: single-shot autofocus (AF-S) locks on the test scene
- [E6700075](../evidence/6700075-a6700-simulator-host-speed.md) ILCE-6700 simulator: the same 42 guest seconds take 254 s from ROM and 183 s from the checkpoint
- [E6700076](../evidence/6700076-a6700-live-picture-exposure-gamma-photo-after-movie.md) ILCE-6700 simulator: exposure latch, tone curve, and a photo after a movie
<!-- /generated:a6700-update -->

## 2. Platform facts

| Fact | Records | Confidence |
| --- | --- | --- |
| **Three compute domains.** AP = CXD90057 (BIONZ XR), 4 x Cortex-A35, Linux 4.9 (`compatible = "cxd,cxd90057"`); CP = AArch32 RTOS imaging front end, called **"Cetus"** in its strings (SLVS-EC sensor links, PQD, face/AF, Adam driver); **Adam** = the AI unit (NPU, own boot ROM "INTROM", own DDR + Synopsys PHY), booted and fed by the CP. The CP is not the AI unit. | [R1](research/R1-soc-and-cp-identity.md) F1-F5 | high for existence and roles; CP and Adam part numbers [U] |
| **AP CPUs and RAM:** 4 CPUs and 4 GiB, as on the live camera; the emulator defaults to `-smp 4 -m 4G` (AP-06, AP-10). | [E6700012](../evidence/6700012-a6700-ap-live-hardware-map-udm-gic-clocks-scu-gpio.md), [E6700019](../evidence/6700019-a6700-emulator-backlog-session-audit-ap01-ap18-cp01-cp06-default-on-models-per-dump-coverage.md) | [O] |
| **CP core class:** ARMv7-A short-descriptor MMU, 4 CPUs (`tomco.txt` `tmon_cpu=0x0F`). Live: TTBCR written once as 0 (TTBR0 only), DACR 0x55, no LPAE, no MPU; the architected counter is read through CP15. MIDR never read; the model's Cortex-A15 is a model choice. | [R1](research/R1-soc-and-cp-identity.md) F6, [E9231](../evidence/9231-a6700-cp-resource-contract.md), [E6700014](../evidence/6700014-a6700-cp-live-mmu-map-second-image-0x01097000-and-dram-extent.md) | class [O]; core [U] |
| **Adam core:** AArch32 ARM-state, CP15-capable Cortex-A/R class (8-entry vector table at `0x0FEC0xxx`), not a Cortex-M. | [R1](research/R1-soc-and-cp-identity.md) F4 | class medium, exact core [U] |
| **AP-CP links:** PCIe with the CP as **endpoint** (RC `pcie_i`; live: unrolled iATU, OB0 MEM window `0xDFFE0000` identity, 2.5 GT/s x4, endpoint 1556:1100 with one unassigned 64-bit BAR2, PCIe address = CP address for DRAM, 1 GiB aliasing). At cold boot the AP pushes the CP over **SPI0** (AP master, CP slave, GPIO REQ/ACK) through the CP ROM monitor [I]. CP-Adam is **Octal-SPI** plus boot GPIOs, not PCIe. | [E9409](../evidence/9409-a6700-cp-adam-ready-gate-list-and-nb-archive-source.md), [E6700013](../evidence/6700013-a6700-ap-pcie-root-complex-and-cp-endpoint-iatu-link-caps-bar2.md), [E6700006](../evidence/6700006-a6700-ap-cp-spi0-boot-path-darwin-and-sio-static-decode.md), [E6700007](../evidence/6700007-a6700-bodydata-updater-body-spicom-cp-spi-boot.md), [E6700003](../evidence/6700003-a6700-ap-cp-spi0-link-pl022-slave-rom-monitor-harness.md) | PCIe [O]; push path [I] |
| **Memory:** Micron `D8CZK` = LPDDR4X 4 GiB (AP, `mem=4G`) and `D9XFN` = LPDDR4X 2 GiB (CP, by size only). CP DRAM: the first GiB is readable through PCIe and the live tables map write-back RAM to `0x1B7FFFFF` and wider windows above it; whether DRAM exists above 1 GiB is [U]. The emulator maps CP DRAM above 256 MiB through `cp-dram-window` and `cp-live-windows` (CP-02); `cp.memcfg4` is Device (CP-03). | [R2](research/R2-memory-and-flash.md), [E9358](../evidence/9358-a6700-cp-store-loop-window-overrun-and-idle.md), [E6700014](../evidence/6700014-a6700-cp-live-mmu-map-second-image-0x01097000-and-dram-extent.md), [E6700019](../evidence/6700019-a6700-emulator-backlog-session-audit-ap01-ap18-cp01-cp06-default-on-models-per-dump-coverage.md) | decode high; AP part medium; CP part low-medium; first GiB [O] |
| **Flash:** one eMMC behind the AP SDHCI (`nflasha1..30` from `partinf.conf`); CP firmware `cpapp-b.bin` in `nflasha8`, NB archive `default.nab` in `nflasha15`. Boot areas `nflashaB0`/`nflashaB1` captured read-only; `nflashaB1` is all zero. | [R2](research/R2-memory-and-flash.md), [E9409](../evidence/9409-a6700-cp-adam-ready-gate-list-and-nb-archive-source.md), [E6700009](../evidence/6700009-a6700-emmc-boot-area-readonly-capture.md) | partitions high; eMMC vendor low |
| **Aux controllers:** Darwin `MB9AF004BGL` Cortex-M3 power IC on AP SIO channel 0 (`darwin_core.bin` runs in the `sony-a6700-darwin` machine); Bonobo `R2J30503LG` H8 IS/lens MCU on CP SIO; two ST QFNs (identity [U]); Murata Type1DR Wi-Fi/BT (AP UART3 + SDIO). | [R3](research/R3-aux-controllers.md), [E6700011](../evidence/6700011-a6700-ap-darwin-sio-link-and-darwin-m3-machine.md), [E9873](../evidence/9873-a6700-bonobo-sio-peer-protocol-derived-from-the-cp-parser-cp-sio-peer-bonobo-removes-the-411fd2-assert-and-the-ap-reaches-rep-shooting.md) | Darwin/Bonobo high, ST [U] |
| **GPL kernel 2.00 (local, git-ignored):** `pciedma` is built into vmlinux (`CONFIG_PCIEDMA=y`); `pcie-cxd900xx-ep.c`, the UDIF device table (LDEC `0xF1055000`/INTID 224) and Sony's own `qemu.dts`/`fvp.dts` (one PL011, no SoC peripherals) are in it. | [R4](research/R4-module-inventory.md), [R5](research/R5-ldec-and-missing-modules.md), [E9417](../evidence/9417-a6700-pciedma-model-vs-gpl-pcie-dma-audit.md) | [O] |
| **Kernel modules:** 120 `.ko` captured; of the 9 that `insmod_drv2` names but are not captured, `pciedma` is built in and 8 are absent (`pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`, `emg`, `sata_drv`, `msen_drv`); no absence stops the boot. | [R5](research/R5-ldec-and-missing-modules.md) | [O]/[O-neg] |
| **LDEC:** same register map, sequence and status values as the A6400/A6000 block; base `0xF1055000`, INTID 224; input through DMA330; it decodes the UI atlases of the first OSD frame. | [R5](research/R5-ldec-and-missing-modules.md), [E9421](../evidence/9421-a6700-ldec-opt-in-device-port-of-a6400-lz77.md), [E9443](../evidence/9443-a6700-m0-cycle10-pl330-fifo-drop-and-ldec-stream.md) | [O] |
| **Display composition is CP-side:** YC + OSD composition and scanout run on the CP (VDF/VPH/VFXMIX); the AP step is the OSD-layer effect whose output goes to the CP. | [E9480](../evidence/9480-a6700-video-plane-mix-is-cp-side-vph-vfxmix-contract-no-ap-only-path.md), [E9481](../evidence/9481-a6700-cp-vph-task-register-contract-frame-apply-irqs-slot-map.md) | [O static] |
| **CP timebase:** CNTPCT runs at 2,000,000 Hz (two checks); the 60 Hz frame words advance at 59.93/s (16.68 ms); the period register fits 54 MHz for 59.94 Hz and 27 MHz for the 29.97 Hz camV record; which clock it runs at is [A]. | [E6700015](../evidence/6700015-a6700-cp-timebase-2-mhz-frame-clock-and-hot-runtime-variables.md) | [O], clock [A] |
| **CP debug facilities:** a TOPPERS-style shell (command table `0x011C709C`) exists but never starts (`tomco.txt` `console_enable=N`, start flag `0x019DBB64` = 0); CP printf output goes to the klog ring at `0x000E0000` (magic `GOLK`), read on the AP as `/proc/klog`. `sndcmd.elf` is the only AP-to-CP command path found (no peek/poke). | [E6700016](../evidence/6700016-a6700-cp-debug-shell-gated-off-command-table-klog-ring-and-tomco-keys.md) | [O] |
| **CP live MMU:** one live L1 table at `0x01AD4000`; the only executable run is `0x00128000 +0xAEB000`; a second bare-metal image at `0x01097000` (own L1 `0x010A3000`, role [I]); a third table at `0x13C58000` is stale or unfinished [I, low]. | [E6700014](../evidence/6700014-a6700-cp-live-mmu-map-second-image-0x01097000-and-dram-extent.md) | [O]; roles [I] |
| **AP input path:** wheel ADC thresholds are raw 10-bit codes; C1 is a GPIO key; the front word carries S1, AF-ON, PLAY, MENU; key messages are 20 bytes on AP queue `0x807A0020`. The key table in use in service mode is Backup map A (6 records), not map B (42). | [E6700017](../evidence/6700017-a6700-ap-input-path-adc-raw-thresholds-gpio-front-word-and-key-message-producers.md), [E9566](../evidence/9566-a6700-live-state-snapshots-and-backup-generation-check.md), [E9448](../evidence/9448-a6700-m0-input-ap-keys-adc-gpio-levels-reach-infrainput-and-the-app-ui-frame-loop-parks-on-the-ninth-osd-present.md) | [O] |
| **CP key scan:** the CP does not scan UI keys or send key frames; it pulls mode dial, drive mode (own PBL ADC `0xF1040000`, queue `0x00720018`) and the EV dial pair (queue `0x00410025`, served outside the CP [I]). | [E9447](../evidence/9447-a6700-cp-key-dial-scan-contract.md) | [O static], AP server [I] |
| **Backup map A on this body:** no local flash copy holds a retail map-A value for the items the co-sim needs (`0x00FA006C`, `0x00FA007B`, ...); the map-B values used as map-A overlays are [A]. | [E9311](../evidence/9311-a6700-bk4-retail-7b-values.md), [E9513](../evidence/9513-a6700-backup-item-0xfa006c-is-the-cp-capidtbl-base-map-b-0x8-09000000-passes-capsrv-and-mpr-init.md), [E9566](../evidence/9566-a6700-live-state-snapshots-and-backup-generation-check.md) | [O]; overlays [A] |

## 3. Live camera state

Two read-only capture sessions, both owner-authorised; captures are git-ignored.

- **2026-12-06, service mode, playback gallery** ([E9566](../evidence/9566-a6700-live-state-snapshots-and-backup-generation-check.md)): 9 user processes, `im.elf` with 204 threads and
  the emulator's arguments; `im.elf` maps 25 `/dev/mem` ranges (reading them is still a `/dev/mem` access,
  E0647). The interrupt comparison work list (leads L1 to L5: `liro-264/265`, edge versus level lines,
  boot-time IRQ producers, drivers that did not probe, PCIe endpoint rates) is in E9566 section 8 and must
  be re-checked against the current binary before any model change. Tool: `a6700_state_compare`.
- **2026-12-13, Wi-Fi diagnostic shell** ([E6700012](../evidence/6700012-a6700-ap-live-hardware-map-udm-gic-clocks-scu-gpio.md) to [E6700018](../evidence/6700018-a6700-cp-stamps-freeze-and-ui-hang-after-cp-over-pcie-snapshot-during-menu-use-cause-unresolved.md)): AP hardware map (udm table, GIC-400
  enables and SPI routing, clocks, SCU words, GPIO layout), PCIe RC and CP endpoint, CP MMU and DRAM extent,
  CP timebase, CP debug shell gate, AP input path. Every dump item was dispositioned in [E6700019](../evidence/6700019-a6700-emulator-backlog-session-audit-ap01-ap18-cp01-cp06-default-on-models-per-dump-coverage.md); the
  resulting default-on models are listed in NEXT_SESSION "Current state" item 3 and in INVENTORY.
- **Incident ([E6700018](../evidence/6700018-a6700-cp-stamps-freeze-and-ui-hang-after-cp-over-pcie-snapshot-during-menu-use-cause-unresolved.md), cause [U]):** a CP-over-PCIe snapshot series taken while the menu was in use was
  followed by an OSAL uipc OOM (qid `0x806800F5`), frozen CP stamps and FIFO counters between snapshots s2
  and s9 (the OS tick and 60 Hz frame words kept running), and a UI hang. Rule: snapshot only when idle.

## 4. Emulator model state

- **Policy:** every ILCE-6700 hardware model and every stand-in the frontier runs use is default-on with an
  `=off` control; probes, lookahead stand-ins, debug and trace options and boot-mode alternatives stay off
  (canonical text: `emulators/qemu-a6700/AGENTS.md` section 10). The per-option classification is pinned by
  `tests/test_a6700_default_on.py`; option groups are in `a6700_options.json` (emulators checkout).
  Owner decisions: [AGENTS.md](AGENTS.md#standing-owner-decisions-ilce-6700).
- **Darwin I2C and MFS (plan Z, [E6700036](../evidence/6700036-a6700-darwin-generic-mfs-core-i2c-bus-and-devices-and-mfs2-wire-plan-z.md), 2026-12-16):** the Darwin FM3 MFS core covers channels 0..7; the MFS3 I2C bus carries the PMBus rail controllers (0x60, 0x68), the PMIC (0x77 for backup variant 3), the charger (0x6B), the USB-PD controller (0x08) and the power monitor (0x40). The MFS2 line is a labelled stand-in with an absent peer. Acceptance run z-accept2 (build a48b2cd7b880-71aabb12): all I2C traffic ACK, no REFUSE; the next stop is the AP backup transfer (plan AA). Models: [X6](models/X6-darwin-mfs.md) to [X13](models/X13-mfs2-peer.md).
- **What is modelled, per device:** [INVENTORY.md](INVENTORY.md). The old per-option opt-in table (option
  strings, recipes, first runs) is history: archive section (b).
- **Regression heads and binary state:** [NEXT_SESSION.md](NEXT_SESSION.md) ("Regression heads",
  "Binaries"). A default-on head that moves is a signal, not a failure, as long as the `=off` control
  reproduces its value ([E6700019](../evidence/6700019-a6700-emulator-backlog-session-audit-ap01-ap18-cp01-cp06-default-on-models-per-dump-coverage.md)).
- **Determinism (E6700054):** builds with patch 0028 repeat bit for bit; earlier builds are not comparable. Older rule: cold-boot identity holds only on binaries with `patch_rr_rcu_det.py` (the RCU force-kick
  of the first round-robin slice made it bimodal) ([E9493](../evidence/9493-a6700-cold-boot-identity-is-bimodal-on-the-wsl-host-second-trajectory-in-2-of-17-runs.md), [E9498](../evidence/9498-a6700-cold-boot-bimodality-root-cause-rcu-force-kick-cuts-the-first-rr-slice.md)). AP-only and co-sim pair snapshots
  load exactly ([E9396](../evidence/9396-a6700-ap-savevm-loadvm-identity-snapshot-ladder-and-auto-start.md), [E9413](../evidence/9413-a6700-cosim-pair-snapshot-quiescent-lockstep-boundary-save-load-identical-to-epoch-6000.md)); identity is per QEMU build.

## 5. Milestone stop points

The simulator boots the way the camera does (ROM, loader, kernel, application, CP, Adam, Darwin; no preloaded state).

| Function | Where it stands | Records |
| --- | --- | --- |
| Boot to the shooting screen | Reached, with the CP-Darwin link, Adam ready and the SD slot empty or filled by `--sd-card`. | [E6700052](../evidence/6700052-a6700-boot-to-shooting-screen.md) |
| Panel and live view | Moving colour test pattern under the shooting screen. The scene and the RAM layout are stand-ins [A]. | [E6700053](../evidence/6700053-a6700-panel-live-view.md) |
| Camera timing, repeatability | Camera V 54 MHz [I]; repeated runs of one build identical. | [E6700054](../evidence/6700054-a6700-camera-timing-epochs-determinism.md) |
| Keys, dials, touch, eye, hinge | Work through the firmware. Selfie touch axis [U]. | [E6700055](../evidence/6700055-a6700-operator-inputs-panel.md) |
| Power-off | The switch ends in "powered-off"; a setting is kept on the second start. | [E6700060](../evidence/6700060-a6700-power-off-by-switch.md) |
| Wi-Fi, Bluetooth | Modelled and idle. | [E6700057](../evidence/6700057-a6700-wifi-bluetooth.md) |
| Still capture | RAW + JPEG setting: development (stand-in pixel math [A]), ARW and JPEG on the card, six shots in a row (on the branch builds; fd47a9d has no co-simulation run). HEIF writes no file. | [E6700067](../evidence/6700067-a6700-still-development-jpeg-file-and-quick-shots.md), [E6700072](../evidence/6700072-a6700-integration-checks-and-reviews.md) |
| Exposure | Follows the camera's exposure control at F2.8; F11 does not settle. | [E6700069](../evidence/6700069-a6700-automatic-exposure-opd.md) |
| Movie position | Live view runs; no recording, no audio; the shutter stays disabled after the return to photo. | [E6700070](../evidence/6700070-a6700-movie-live-view-and-encoder-core.md) |
| SD card | A card above 32 GiB is UHS-I U3/V30. | [E6700071](../evidence/6700071-a6700-uhs-card-link-stop-and-lockstep-skew.md) |
| Playback | Card JPEG shown upright; live view returns, also through MENU. | [E6700059](../evidence/6700059-a6700-playback-card-picture.md), [E6700061](../evidence/6700061-a6700-playback-upright-live-view-open.md), [E6700065](../evidence/6700065-a6700-playback-return-to-live-view-ap-engines.md) |
| Lens | Generic lens, aperture and focus drive, switch at MF by default. Autofocus does not work. | [E6700068](../evidence/6700068-a6700-generic-lens-aperture-focus-drive.md) |
| Speed | Boot checkpoint; running simulator about 9 host s per guest s when recorded. | [E6700051](../evidence/6700051-a6700-boot-checkpoint-cec-poll-and-run-speed.md) |

Older co-sim tracks (preloaded CP, stand-in replies, M1 to M9) are history: archive and the records of the map.

## 6. Withdrawn readings that keep coming back

Record-level supersessions and partial corrections are in the map record status layer (record index of
[qemu-a6700.md](../map/qemu-a6700.md), column "Status"); withdrawn claims are rendered there under "Do not
rely on". The full correction table of the old hub is archive section (d). The ones most often re-derived:

- INTID `0xFB` is the MTG `RECV` sync tick, not `INT_NO_ZPD_*` (those names belong to INTIDs 5 to 7)
  ([E9550](../evidence/9550-a6700-cp-intid-0xfb-is-mtg-recv-sync-not-zpd-general-class-5-tick-contract-proposal.md), [E9625](../evidence/9625-a6700-sys-event-3-feeds-empty-row-3-and-devpanel-row-0-is-fed-by-sys-event-0.md)).
- `pciedma` is built into the kernel, not a missing module (map C25/F07 are stale for it)
  ([R5](research/R5-ldec-and-missing-modules.md)).
- GPE: `PE[0xB00]` starts a CME draw and `PE[0]` is the sync request (0 = no completion); frame-loop UI
  draws are SPC sprites ([E9444](../evidence/9444-a6700-m0-cycle11-gpe-draw-spc-first-non-clear-osd-frame.md), [E9445](../evidence/9445-a6700-m0-cycle12-decoded-blend-glyphs-presented-osd-buffer.md)).
- The live endpoint's PCI Express capability is at `0x70` (LNKSTA at `0x82`, `0x1041`); the older
  `0x40`/`0x50` offsets were capability-list entries ([E6700013](../evidence/6700013-a6700-ap-pcie-root-complex-and-cp-endpoint-iatu-link-caps-bar2.md)).
- The CP DRAM default of 256 MiB is below the live map; it is not the real size ([E6700014](../evidence/6700014-a6700-cp-live-mmu-map-second-image-0x01097000-and-dram-extent.md)).
- The co-sim draw-density "lever exhausted" verdicts are withdrawn ([E9855](../evidence/9855-a6700-the-scanout-tap-twin-match-fix-reserves-slot-1-for-the-double-buffer-twin-correcting-the-e9853-census-artifact-re-run-accepts-5694-draws.md), [E9861](../evidence/9861-a6700-the-clean-400k-re-run-completes-under-the-256-mib-log-cap-and-measures-51440-accepted-draws-176-pct-over-the-e9858-peak-with-no-floor-exhaustion.md)).
- `0x300` on the AP-CP link is the eDMA `DMA_CTRL1` start word, not a message ([E9422](../evidence/9422-a6700-m6-cp-inbound-row-consumption-gap-cmd-0x300.md)).
- Ghidra "Function not found" or `caller_count 0` is not a negative result (vtable-only methods; rule in
  [AGENTS.md](AGENTS.md#hard-rules)).

## 7. Open questions

Ranked in [NEXT_SESSION.md](NEXT_SESSION.md) and [F33](frontier/F33.toml). Further [U] items are listed in the records
E6700052 to E6700063.

1. **Live camera items:** BAR2 base and size; the role of the second image at `0x01097000`; the clock of the MTG
   period register on the camera ([E6700014](../evidence/6700014-a6700-cp-live-mmu-map-second-image-0x01097000-and-dram-extent.md)).
2. **Retail Backup values:** map-A values the models fill from map B [U] ([E9513](../evidence/9513-a6700-backup-item-0xfa006c-is-the-cp-capidtbl-base-map-b-0x8-09000000-passes-capsrv-and-mpr-init.md)).
3. **CP DRAM extent above 1 GiB** and the CP core identity (MIDR) [U] ([R1](research/R1-soc-and-cp-identity.md)).
4. **Not modelled or not working:** stabiliser position, IMU, audio, movie recording, HEIF, autofocus, photo after the movie position. The simulator is not complete ([E6700072](../evidence/6700072-a6700-integration-checks-and-reviews.md)).

## 8. Current records (generated)

Every a6700 record whose map status is `current` (it backs a statement above, a NEXT_SESSION item, an
INVENTORY row or an open frontier row). All other records: the record index of
[qemu-a6700.md](../map/qemu-a6700.md).

<!-- generated:a6700-index -->
193 records with status `current`:

E9202, E9208, E9211, E9212, E9228, E9231, E9239, E9245, E9247, E9283, E9311, E9344, E9349, E9351, E9358, E9359,
E9362, E9364, E9365, E9393, E9395, E9396, E9397, E9398, E9399, E9406, E9409, E9410, E9411, E9412, E9413, E9417,
E9419, E9421, E9422, E9423, E9424, E9425, E9428, E9429, E9431, E9432, E9440, E9441, E9443, E9444, E9445, E9446,
E9447, E9448, E9451, E9452, E9461, E9462, E9464, E9465, E9470, E9480, E9481, E9493, E9498, E9502, E9503, E9507,
E9513, E9550, E9551, E9566, E9580, E9607, E9619, E9625, E9644, E9647, E9663, E9767, E9768, E9770, E9771, E9772,
E9797, E9804, E9805, E9808, E9813, E9814, E9815, E9816, E9819, E9820, E9821, E9822, E9823, E9836, E9837, E9838,
E9839, E9840, E9846, E9848, E9855, E9861, E9862, E9863, E9864, E9865, E9866, E9867, E9868, E9870, E9872, E9873,
E9876, E9877, E9880, E9882, E9883, E6700001, E6700002, E6700003, E6700004, E6700005, E6700006, E6700007, E6700008, E6700009, E6700010, E6700011,
E6700012, E6700013, E6700014, E6700015, E6700016, E6700017, E6700018, E6700019, E6700020, E6700021, E6700022, E6700023, E6700024, E6700025, E6700026, E6700027,
E6700028, E6700029, E6700030, E6700031, E6700032, E6700033, E6700034, E6700035, E6700036, E6700037, E6700038, E6700039, E6700040, E6700041, E6700042, E6700043,
E6700044, E6700045, E6700046, E6700047, E6700048, E6700049, E6700050, E6700051, E6700052, E6700053, E6700054, E6700055, E6700056, E6700057, E6700058, E6700059,
E6700060, E6700061, E6700062, E6700063, E6700064, E6700065, E6700066, E6700067, E6700068, E6700069, E6700070, E6700071, E6700072, E6700073, E6700074, E6700075,
E6700076.
<!-- /generated:a6700-index -->
