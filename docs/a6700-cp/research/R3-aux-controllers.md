# R3 - ILCE-6700 auxiliary controllers (SY-1131): identity, bus, side, emulation need

Date: 2026-12-02. Scope: static/local read-only plus generic web lookups. No QEMU, no build, no code edit, no camera access. Labels: **[O]** observed locally (grep/dts), **[W]** web/public source, **[I]** inference, **[U]** unknown. Public-source identifications are leads, not verified contracts.

Local inputs: GPL kernel `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel` (read in place, tarball untouched); AP userland `artifacts/a6700-boot/analysis/usr_full` (appFw, libs, kmod); `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (CP VA = file offset + `0x108000`, per E9416); `artifacts/a6700-boot/av-cam.bin`; `bonobo.bin` (`artifacts/a6700-boot/analysis/cp-sa-block-9313/extract/`, 172,144 B, SHA-256 `7d4e8285...d9e9`). Starting context: PUBLIC_SOURCES_SURVEY.md section 7, E9415, E9416.

## 0. Summary of findings

1. **[O] The GPL device tree describes no auxiliary controller at all.** `cxd90057.dtsi` has 5 PL011 UARTs (`serial0..4` @ `0xF1000000 + 0x1000*n`, SPI 218..222), 5 PL022 SPI masters (`spi0..4` @ `0xF1017000..0xF101B000`, SPI 193..197, 1 CS each), 2 DesignWare I2C (`i2c0` `0xF1012000` SPI 216, 400 kHz; `i2c1` `0xF1013000` SPI 217), a `cxd,gpio` driver (`CONFIG_CXD_GPIO`), and no child node on any of them. `spidev.dtsi` (`sony,cxd90057` spidev children on spi1..4) exists but is not included by `cxd90057_set.dts` / `_set2` / `_ssp`. The only stdout is `serial0` at 460800. Grep for submicro, sysmicro, pmic, lens, bonobo, fm3, spansion, mb9af, stpm over `arch/arm64/boot/dts/cxd/` and `drivers/`: no hit except unrelated Qualcomm `spmi-pmic-arb`. So the AP side talks to these parts only from closed userland/kernel modules or from the CP, never via DT-described Linux drivers.
2. **[O] AP userland and `av-cam.bin` carry no name for any of these controllers.** `rg -a` for `submicro|sub_micro|sub-micro|sysmicro|micom|bonobo|mb9af|spansion|stpm|pmic` over all of `usr_full` (634 MB) hits only unrelated text (`gfm3_sbox` crypto table in `bsa_server`, dictionary and UI string files); `av-cam.bin` hits only `MCU[%d]` (JPEG MCU). This differs from the A6400/A7III family where av-cam owns the sub-micro link on SIO channel 3 (map: qemu-a6400 C03, C17, C917, C930). No A6700 string-level counterpart of "sub-micro" exists on the AP.
3. **[O] The CP firmware (`cpapp-b.bin`) is the side that names and drives Bonobo, the lens interface, gyro and the dials/keys.** Details in section 2.
4. **[I] None of the four controllers is behind the current M0 waits (E9415/E9416).** Those waits are CP VDF display rows (`0x0142`, `0x0165`) behind a model lock; see section 7.

## 1. AP and CP buses actually seen

| Item | Evidence | Class |
| --- | --- | --- |
| AP Linux modules with I2C use | `kmod/ioexp.ko`: strings `[IOE:R:E] %s() Initialize Error: I2C ch=%d,addr=%0x02x`, `boot_init_ioexp`, `ioexp_get/set(_data)`; `kmod/indctr.ko` has `indR_get_ioexp` / `indR_get_gpio` (indicator/LED GPIO via I/O expander or GPIO). I2C channel and address are not in strings (passed at runtime). | [O]; channel/addr [U] |
| AP userland device nodes | Only `/dev/ttyAMA3` (`bin/startBTCore.sh`, Bluetooth HCI UART) and `/dev/mem` (`bin/gpioctrl.elf`, GPIO port/bit poke); no `/dev/spidev*`, `/dev/i2c-*`, no other `ttyAMA`. | [O] |
| AP lens traffic | `libInfraLensCommunicator.so` exports `LensCommunicator` using `osal_reg_sync_msg_queue_cb`, `ReadBackup`, `GetMountedLensInfo`: lens data flows through the OSAL message queue / extcmd service, not a device node. | [O] |
| AP Wi-Fi/BT | `bcmdhd.ko`, `bt_firm.hcd`, `startBTCore.sh` (`/dev/ttyAMA3`): Broadcom/Infineon-class chipset, consistent with a Murata Type 1xx module. | [O] |
| CP buses | `AdamDriver` + `[AOSPI]` octal-SPI (`OctalSPI_Adam_*`), `[SIO_DEBUG]` PBL SIO driver (`pbl_sio_open/start/read_buffer`, `INT_NO_SIO0..5`), `LIF:` UART (`C_UART_INT_NO`, `CloseUart`, `UART_OVR_ERR`), `[AVIO][Piroshki]SIO Data`, `SB_SyncExtCtrl.cpp` "SB Sync Ext Ctrl SIO error". | [O] |

## 2. Per controller

### 2.1 Cortex-M3 "Darwin" (marking `9AF004 / H76 / 1C7`, power IC)

| Field | Value |
| --- | --- |
| Identity | Fujitsu/Spansion/Cypress FM3 `MB9AF004BGL` (marking `9AF004`), Arm Cortex-M3. OpenMemories "Power IC" table: `MB9AF004BGL`, name **Darwin**, "ARM Cortex-M3 core", ILCE-7, ILCE-6000, ... [W]. Same page: "The power IC is responsible for starting up the BIONZ processor. It also manages the real time clock." [W]. iFixit a7R II teardown lists Fujitsu MB9AF004 Cortex-M3 [W]. No public datasheet for `MB9AF004` itself was found (3 queries: part name, FM3 family, OpenMemories); the sibling FM3 families (MB9AF1xx/3xx, now Infineon/Cypress) are public, but the part is Sony-specific or unlisted. Datasheet URL: none found [U]. |
| Bus to AP/CP | Not documented publicly [U]. DT has no node [O]. Older bodies: the A6400-family "sub-micro" link is SIO ch3 + GPIO strobe/request/lock lines (qemu-a6400 C03, C917). Whether Darwin is the A6400 sub-micro is [U] (A6400 sub-micro identity is not in this repo's evidence). |
| AP or CP side | **Not the AP by string evidence** (no name or SIO-link strings in appFw/av-cam [O]). The CP holds power-sequence/key-scan strings: `MSG_ID_INFRABB_SYS_POWERON_REC_KEY_SCAN_STOP` (file `14784483`, `771028`), `[AdamDrv] powerOn command` (`1794460`), `<PowerOn> ... osal_snd_msg` (`2265488`, `14960754`), `Exec Power Off Req` (`14850482`), `[AppSequencer] Mode Dial Changed key:%d pos:%d` (`382152`), `modeDialPos %d_%d_%d_%d_%d_%d` (`382120`), `EvDial Read ERROR !!! EV_P:%x, EV_M:%x` (`2226076`). These show the CP (or a CP-reachable block) scans keys and dials; they do not name Darwin. [I] key/dial/power-state source is CP-visible. |
| Firmware refs | `cpapp-b.bin` offsets above (VA = +`0x108000`). No Darwin firmware blob in `/system` or `/cp` listing (E9209: `adam_app.bin`, `av-cam.bin`, `bonobo.bin`, `bt_firm.hcd`, `initrd.img`, `sabin/`, `vmlinux.bin`, `wole_app.bin`). |
| Emulation need | **Later / [U].** It is the plausible origin of power-switch state and RTC, but no AP or CP code path to it was located; the A6700 AP reads power state through the model/CP side (`key:%08x` in scr0039 comes from the model, E9415). Need decided only if a CP/AP decode finds a wait on it. |
| Known contract | None. A6400 sub-micro frame contract (SIO ch3, TLV slots A/B/C, strobe P0.8, request P2.5, CS P5.14) is a **lead only**, from E0792 [O in that family]. |
| Sources | https://openmemories.readthedocs.io/hardware.html ; iFixit a7R II teardown (as cited in PUBLIC_SOURCES_SURVEY.md section 1); local dts. |

### 2.2 Renesas `R2J30503LG` "Bonobo" (H8 core)

| Field | Value |
| --- | --- |
| Identity | Renesas `R2J30503LG`, OpenMemories "Image Stabilization" table: name **Bonobo**, "Renesas H8 core", DSC-RX100, ILCE-7M2, ... [W]. A Renesas web search for `R2J30503LG` returned nothing (R2J = Renesas custom/ASSP prefix; no public datasheet) [W]. Datasheet URL: none [U]. |
| Bus | CP-side SIO with a latch: `BonoboDSP_Send: Data latch failed!` (`3028592`), `[ch1]` (`3029048`), `[ch0]` (`3029088`); `BonoboDSP_Rcv: paritycheck_error!` (`15028414`); `[EC][CMR] Astra<->CMRBonobo SIO Com Err` (`3045200`); `CMRBonobo Abnormal Elec Currency Err` (`3045240`); `CMRBonobo Thermistor Err` (`15039942`) [O]. Two channels (ch0/ch1), parity-checked words. Exact SIO channel and pins: [U]. |
| AP or CP side | **CP.** Strings are CP-only (lens/EC job code `Lens_CMRNdMain.cpp`, `Lens_CMRNdInsertDrv.cpp` at `3043108`, `3040676`, `Lens_IrisMKGetBear3_Cam.cpp` `3051640`). The AP has no `bonobo` string [O-neg]. [I] In this firmware generation "Bonobo" is the lens-side ND/iris/stabilizer DSP-MCU reached by the CP, with a CMR (ND filter in/out) driver on top. |
| Firmware refs | Download flag `uc_BonoboDownloadOK` (`15035404`); interrupt handlers `FW: int_BONOBO_INT_REQ_Handler #%d stop` (`3827556`), `int_BONOBO_start_Handler` (`3828036`); `job_tc_set_Debug_Bonobo_dynamic_update` (`2990676`); `htp_bonobo_panda_ck_cp`, `htp_bonobo_panda_clk_divset_cp` (`15351219`, `15352311`); `CAM_BONOBO` (`15498673`); typeinfo `N6Camera6Device15CBonoboRingDialE` (`12302688`). **Frame-loop wait:** `FW: HS_Main: BONOBO flg timeout %dV #%d` (`15285639`) = a per-V wait on a Bonobo flag with a timeout (bounded, error log on expiry). Firmware blob: `bonobo.bin` in `/system`, 172,144 B, starts with a record table (first word `f9 84 00 00`, records with date-like bytes `17 02 03 13 3b 11`), consistent with a download image for the H8 [I]. |
| Emulation need | **Later** (needed when the CP runs frame housekeeping, `HS_Main`, and for any lens/IS init). Not on the M0 path [I]. When needed, minimum is: accept `bonobo.bin` download (`uc_BonoboDownloadOK` = true), return even-parity-correct words, raise `int_BONOBO_*` on request, set the "BONOBO flg" each V so `HS_Main` does not log timeouts. |
| Known contract | None beyond string facts above; protocol frame layout [U]. |
| Sources | https://openmemories.readthedocs.io/hardware.html ; local `cpapp-b.bin`, `bonobo.bin`. |

### 2.3 Two ST QFNs `STPM1C0? / STPMIC0b / AA329 / V5 / ADFAC` (TUN)

| Field | Value |
| --- | --- |
| Identity | Unresolved. Searches for the marking text with ST, Sony and camera context found no public part (3 query variants incl. survey's). ST has `STPMIC1` (44-pin WFQFN, STM32MP1 PMIC) but not a QFN-32/36 `STPMIC0`. `ADFAC` is a Sony-style custom code; `ADF` is the CP audio/data framework prefix (`[ADF]`, `ADF_SYS_SET_TABLE`, E9356/E9416). Candidates [I]: ST audio amplifier/DAC/ADC front end or a custom ST ASIC for audio ("ADF AC" = audio converter/codec) rather than a PMIC. Core: unknown (OpenMemories lists `STM32F031E6` Cortex-M0 "Genlock" for ILCE-7M3, but there is no evidence this is it). Datasheet: none [U]. |
| Bus | Unknown. If audio: I2S/TDM + I2C/SPI control. The CP has `[AVIO][Piroshki]SIO Data: %02X x6/x8` (`1142284`, `14814682`) and classes `AvioSeqQueueInputPiroshki`, `AvioSeqQueuePowerPiroshki`, `AvioSeqQueueOutputPiroshki` (`12259088..12259152`), `HibikiKanadePiroshki` (`12258608`): the audio path controls its chips over SIO from the CP [O]. **Piroshki** in OpenMemories is ROHM `BU76381GUW`, listed under Power IC (RX100), "Hibari and Piroshki are used together in some cases" [W]; the CP uses "Piroshki" as the audio/power-IC control class with `SetThrough(Audio)` modes `Outside(ABB)` / `Inside(PiroshkiOnly)` (`14815612`). It is not known whether either ST part is a Piroshki-class device on the A6700. |
| AP or CP side | CP for the audio SIO path [O]; the AP only sends `ADF_*` rows to the CP (E9356, E9416) [O]. |
| Firmware refs | See CP offsets above; `ADF_SYS_SET_TABLE` row `0x0329`, `ADF_SYS_GET_SYSTEM_SOUND_ADDRESS` `0x033f` (E9416). |
| Emulation need | **Later / never as a model.** The ADF rows must be answered by the CP firmware (E9416); the audio chips themselves matter only if the CP blocks on SIO audio setup (not seen). |
| Known contract | None. |
| Sources | https://openmemories.readthedocs.io/hardware.html ; local `cpapp-b.bin`; E9356, E9416. |

### 2.4 Wi-Fi/BT module "Type1DR" (SS4116022 / SS3228039)

| Field | Value |
| --- | --- |
| Identity | Murata Wi-Fi + Bluetooth module family `Type 1xx`; "1DR" not on Murata's public catalog (searched 2 queries). Nearest listed: `Type 1DX` (Infineon CYW4343W, SDIO v2.0 for WLAN, 4-wire UART + PCM for BT) [W]. Local firmware has `bcmdhd.ko`, `bt_firm.hcd`, `startBTCore.sh` (`/dev/ttyAMA3`): Broadcom/Infineon chip class [O]. Datasheet: none for 1DR. |
| Bus | BT HCI over PL011 `/dev/ttyAMA3` [O]; WLAN over SDIO [I from `bcmdhd`; DT shows an `arasan,sdhci` node and no wifi child]. |
| AP or CP side | **AP** [O]. |
| Firmware refs | `bin/startBTCore.sh`, `kmod/bcmdhd.ko`, `kmod/wlanIrq.ko`, `libInfraBluetooth*.so`. |
| Emulation need | **Never** for first frame. Only if boot waits on BT/WLAN init (not seen). |
| Known contract | Standard Broadcom HCI over UART. |
| Sources | Murata Type 1DX datasheet https://corporate.murata.com/products/productdata/8813651165214/type1dx.pdf ; local. |

## 3. Cross-reference to the A6400 "sub-micro"

The A6400 family's sub-micro is on SIO channel 3 and is polled by `av-cam.bin` with strobe/request/CS GPIOs (qemu-a6400 C03, C17, C917, C930; E0792). The A6700 AP has **no equivalent strings**, and no A6700 DT node. The A6700 split differs: key/dial/power-state text sits in the CP (`AppSequencer`, `EvDial`, `INFRABB_SYS_POWERON_REC_KEY_SCAN_STOP`, `AdamDrv powerOn`). [I] The A6700 "sub-micro-like" role (power key, dial, RTC, power-up sequencing) is either Darwin (MB9AF004) behind the CP, or the CP's own key scan with the AP seeing results through the CP link. It cannot be resolved from strings alone.

## 4. Which side talks to which

| Controller | AP | CP | Evidence |
| --- | --- | --- | --- |
| MB9AF004 Darwin | no string | key/dial/power-sequence strings (not named Darwin) | [O]/[I] |
| R2J30503LG Bonobo | none | yes: SIO, download, interrupt, per-V flag | [O] |
| ST QFN x2 | `ADF_*` request rows only | audio SIO (Piroshki class) | [O]/[I] |
| Type1DR | yes (`ttyAMA3`, bcmdhd) | no | [O] |

## 5. M0 wait comparison

- **E9415** (`scr0039_boot_controller::process_power_on`, ELF `0x28d79cc`/Ghidra `0x029d79cc`): the thread blocks (inferred) on the model-lock condition variable; owner thread is [U]. `process_power_on` reads "power switch and dial position" via the model, not by an aux-controller call [O in E9415]. No aux-controller string appears in that handler tree (no strings listed). [I] Not behind a Darwin/Bonobo/ST/Wi-Fi wait.
- **E9416** (`run_i` rows): the unanswered rows are VDF display/OSD CP rows (`0x0142` BLACK_FRAME_NOTIFY, `0x0165` PANEL_RESOLUTION synchronous, `0x0329`/`0x033f` ADF). `0x0165` needs "a live VDF display object" (`FUN_006cc6b6`). None involves Bonobo, lens, the power IC or the ST parts [O in E9416].
- Closest by name only: the CP's `HS_Main: BONOBO flg timeout` and the lens `LIF` waits (`LIF: [MOUNT_ERROR]: stp_alm(ID_ALM_LENS_BL_WAIT_POWER)` `3116160`, `LIF Wakeup End` `15048217`). These are per-frame/lens-mount logic, run only after the CP reaches camera operation (E9372: CP stops at `ADAM_BOOT`, not `ADAM_READY`), and are bounded by timeouts. [I] They are not what `run_i`/`process_power_on` wait on.

## 6. Minimal modelling plan

| Controller | Need | Minimal contract known |
| --- | --- | --- |
| Darwin (Cortex-M3) | later; only if a decode shows a wait on power/key/RTC state | none (A6400 sub-micro frames are a lead) |
| Bonobo (H8) | later; needed once CP housekeeping/lens runs | strings only (SIO ch0/ch1 with latch + parity, download OK flag, INT_REQ/start interrupts) |
| ST QFN pair | later or never | none; ADF rows answered by CP firmware |
| Type1DR | never for first frame | standard HCI/SDIO |

For boot to first frame (M0) no aux-controller model is justified by present evidence; the open M0 blockers are CP VDF rows and the AP model lock (E9415/E9416).

## 7. Open items and limits

- [U] Whether a power/RTC controller is wired to the AP (I2C/SPI) at all: `ioexp.ko` and `indctr.ko` use I2C/GPIO, but their channel/address were not decoded.
- [U] Which CP SIO channel each of Bonobo, Piroshki and the key/power path uses (`INT_NO_SIO0..5` and `pbl_sio_*` exist, mapping not decoded; `SB_SyncExtCtrl` SIO is separate).
- [U] Identity of the ST parts and of the large unmarked side-A package (the CP's `Adam` octal-SPI target is a candidate for the latter, not an aux MCU).
- Offsets quoted are file offsets into `cpapp-b.bin`; add `0x108000` for Ghidra VA (E9416 rule); strings could sit in a different segment if the rule differs, so verify before using as addresses.
- Web: OpenMemories hardware page quoted via a fetch; camera lists are truncated with "..." on the page. No datasheet was found for MB9AF004, R2J30503LG, the ST parts or Type 1DR.

## 8. Sources

- OpenMemories hardware notes: https://openmemories.readthedocs.io/hardware.html
- Murata Type 1DX datasheet: https://corporate.murata.com/products/productdata/8813651165214/type1dx.pdf
- iFixit Sony a7R II teardown (MB9AF004), as cited in PUBLIC_SOURCES_SURVEY.md
- Local: `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/arch/arm64/boot/dts/cxd/cxd90057.dtsi`, `spidev.dtsi`, `cxd90057_set.dts`, `arch/arm64/configs/cxd90057_set_defconfig`; `artifacts/a6700-boot/analysis/usr_full/kmod/ioexp.ko`, `indctr.ko`, `bin/startBTCore.sh`, `bin/gpioctrl.elf`, `lib/libInfraLensCommunicator.so`; `artifacts/a6700-boot/cp-fw/cpapp-b.bin`; E9209, E9356, E9415, E9416; qemu-a6400 map C03/C17/C917/C930.
