# R1: SoC and CP identity for the ILCE-6700 (2026-12-02)

Scope: web plus local static research only. No QEMU, no builds, no code edits, no camera access, no large downloads (HEAD requests and small HTML pages only). Builds on [PUBLIC_SOURCES_SURVEY.md](../PUBLIC_SOURCES_SURVEY.md) sections 1-7; nothing from it is repeated except where a conclusion changes.

Evidence tags: **[W]** web today, **[L]** local firmware or GPL tree, static read, **[I]** inference, **[U]** unknown. "Public" means a public page. "Leak" means a non-public source. No leaked source was used; every local item is our own extracted firmware.

## Headline

1. **The CP is not the "AI processing unit".** `cpapp-b.bin` contains a driver and sequencer for a **third processor called "Adam"** that has an NPU, its own loader, its own DDR PHY and its own application package. The CP boots and feeds it over Octal-SPI plus GPIO handshakes. The CP-side AI code (`GetAdamRecognitionParam`, pose, face and scene-recognition commands, `[NPU%d]` buffer logs, "NPU CLK UP/DOWN") talks to Adam. [L]
2. The A6700 therefore has **three compute domains**: AP (CXD90057, AArch64 Linux), CP (AArch32 RTOS, an imaging front-end that firmware strings call "Cetus"), and **Adam** (the AI unit). [L][I]
3. No Sony part number for the CP or Adam is public. The Adam loader and the CP loader names are internal; no CXD number for either appears in any extracted firmware blob (static grep below).

## 1. Findings table

| # | Claim | Source | Confidence | Public / leak |
|---|---|---|---|---|
| F1 | `cpapp-b.bin` has Adam driver strings: `AdamDriver: BOOT_ERR asserted (INTROM)`, `BOOT_RDY timeout`, `Failed to transfer loader binary`, `Failed to set security reg`, `OSPI CMD Write cetus:0x%08X -> adam:0x%08X`, `proxy/adam_proxy_ospi.cpp`, `controller/adam_gpio_controller.cpp`, `OctalSPI_Adam_hw_init`, `Adam_SoftReset`. Adam is a separate device with a boot ROM ("INTROM"), a loader stage and an app stage. | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (`strings -n 6`); E9409 gate list G0..G15 | high | local firmware (ours) |
| F2 | Adam is the AI unit: `AdamSequencer: Adam CMD exec NPU CLK UP/DOWN`, `[NPU%d] in_buf_info/out_buf_info`, `AmS_PoseDetectParamTrans`, `SetRecogCmdSceneRecognitionParam`, `SetRecogCmdPoseReidReidsimParam`, `GetAdamRecognitionParam`, `Xed[nb:%d]...`, `Xhd[nb:%d target:%d]...`; the NB archive is `/usr/data/ai_dict/default/default.nab` (E9409: header `0x414E` "NA", 15 entries, 31,331,088 B, sha256 `1c3d9c7a...8271`). "ai_dict" is the AI dictionary. | same | high that Adam runs NN workloads; medium that it is exactly Sony's "AI processing unit" (the marketing term) | local firmware |
| F3 | Adam has its own DDR: the loader package in the CP image (VA `0xC2EA00`, 109,448 B, magic `0xFF00FF00`, load `0x0FEC0000`, E9409 G4) contains Synopsys DDR PHY training code: `dwc_ddrphy_apb_wr`, `dwc_ddrphy_phyinit_userCustom_*`, `ddrmemc_apb_*`, `DDRPHY Training Time: %d[us]`, `retarget_crg_initialise`. | carved from `cpapp-b.bin` at file offset `0xB26A00` into the scratchpad (not in repo), `strings` | high | local firmware |
| F4 | Adam core class: the loader starts with an 8-entry ARM-state vector table (`ldr pc,[pc,#0x18]` x8, vector words at `0x0FEC0xxx`) and the reset code reads `SCTLR` with `mrc p15,0,r0,c1,c0,0`. That is an AArch32 ARM-state Cortex-A or Cortex-R class core with CP15, not a Cortex-M. Exact core: **[U]**. | same carve, `xxd -s 32` | medium (class); none (exact core) | local firmware |
| F5 | The CP's own image names its sensor and pipeline side "Cetus": `Camera::Imager::CetusSlvsecDriver` / `CetusSlvsecLink` / `CetusSlvsecMphy` (SLVS-EC lanes and PHY, `start timeout`), `PQD: [Black] <Cetus2> CalcOffsetLevel()`, `PQD: [ToneCurve] <Cetus>`, `ConvCetusVA2AdamPHYS: addr < cetus_va_base` (a CP virtual address base converted to an Adam physical address). So "Cetus" is the internal name of the imaging domain that the CP runs in. The loader strings `SEQ_E:Assert Cetus error request` (`loader_spi.bin`) agree. | `cpapp-b.bin`, `loader_spi.bin` | medium-high [I] | local firmware |
| F6 | CP core family: E9231 decodes an **ARMv7 short-descriptor** table walk in cpapp (AArch32, ARMv7-A style, not an MPU). `tomco.txt` says `tmon_cpu=0x0F` (four CPUs). The repo's default model is Cortex-A15 AArch32; the loader-exec path uses `cortex-a53`. Neither is a verified identification: **no MIDR value was read from firmware or hardware** [U]. | E9231, E9244, `tomco.txt` | high (ARMv7-A, 4 cores); none (exact core) | local firmware |
| F7 | CP memory per `tomco.txt`: `memcfg` 0x00400000@0x04C00000, 0x07000000@0x09000000, 0x24800000@0x1B800000 (all `:uc`), 0x40000000@0x80000000 (`:uc`), 0x0C000000@0xD4000000 (`:du`). Sum of the first four is 1,732 MiB across `[0x04C00000, 0xC0000000)`. The co-sim DRAM `[0, 0x10000000)` is therefore smaller than what the CP's memory map declares (already open as E9358 `cp-dram-window`). Whether those ranges are CP-private DRAM or windows onto AP memory is [U]. | `artifacts/a6700-boot/cp-fw/tomco.txt`; E9358 | high (text); [U] meaning | local firmware |
| F8 | Public marketing: ILCE-6700 has "BIONZ XR" plus an "AI processing unit"; TechRadar says the A6700 pairs "the same Bionz XR processor and AI-powered chip as the A7R V and ZV-E1". No part numbers. | https://techradar.com/cameras/mirrorless-cameras/the-new-sony-a6700-brings-cutting-edge-ai-powered-autofocus-to-aps-c ; https://www.sony.co.in/interchangeable-lens-cameras/products/zv-e1/feature1 | high (marketing only) | public |
| F9 | Reviewers disagree on whether the A7R V's AI unit is separate silicon (Stuff.tv: "entirely separate silicon"; TechRadar: "inside the BIONZ XR processor"). Sony's own text does not say. | https://www.sony.eu/presscentre/sonys-new-alpha-7rv-camera-offers-next-generation-autofocus-technologies-using-an-advanced-ai-processing-unit ; https://techradar.com/news/the-sony-a7r-vs-ai-powered-autofocus-could-make-it-hard-to-miss-a-shot | low (secondary) | public |
| F10 | Gizmodo Japan: the A7 V's **BIONZ XR2** integrates the AI processor and the image-processing engine; "before integration, BIONZ XR and the AI unit were mounted separately (A1 II, A7R V and others)". Author's explanation, not Sony's. Yanko Design and PetaPixel say the same for the A7 V. | https://www.gizmodo.jp/2025/12/a7-v-ai.html ; https://www.yankodesign.com/2025/12/02/sony-alpha-7-v-integrates-ai-processing-into-its-imaging-engine-rewrites-full-frame-expectations/amp/ ; https://petapixel.com/2025/12/02/sony-a7-v-has-new-33mp-partially-stacked-sensor-and-faster-processor | medium (consistent with F1-F3) | public (secondary) |
| F11 | Alpha Rumors translation of a Sony interview on digitalcamera.jp (A1, Jan 2021): "In α9 a front-end LSI and BIONZ were used in combination. This time the BIONZ XR itself has a built-in LSI. Two BIONZs cover Type A and Type B"; "the image processing engine is two BIONZ XR that I started using from 7S III". Machine-translated, second-hand. | https://www.sonyalpharumors.com/new-sony-a1-real-life-hands-on-report/amp/ | medium-low | public (secondary) |
| F12 | GPL kernel tarball sizes (Content-Length, HEAD only): ILCE-6700 Ver.2.00 109,976,756; ILCE-7RM5 Ver.4.00 109,985,028; ILCE-7CM2 Ver.2.01 109,975,591; ILCE-7CR Ver.2.01 109,977,662; ZV-E1 Ver.2.02 109,978,999; ILCE-1M2 Ver.4.00 109,985,499 (+ `linux-kernel-u` 108,790,863); ILCE-9M3 Ver.4.00 109,988,015; ZV-E10M2 Ver.1.02 109,974,352; **ILCE-7M5 (A7 V, BIONZ XR2) Ver.2.00 151,536,976**. Same size class (about 110 MB) for all BIONZ XR bodies; the XR2 body is 38 percent larger, which fits a different SoC generation [I]. Compatible strings were **not** read (would need the archives). | https://oss.sony.net/Products/Linux/DI/ILCE-7RM5_Ver400.html ; ...ILCE-7M5_Ver200.html ; `prodgpl.blob.core.windows.net/download/DI/...` | high (sizes); [U] (compatibles) | public |
| F13 | Sony does not publish CXD numbers for the camera AI unit; searches for Sony Semiconductor Solutions material, patents and ISSCC papers on a BIONZ XR AI unit found only the IMX500 stacked-sensor AI (a different product). | searches in 3 variants (see section 6) | high (negative) | public |

## 2. Q1: Is the CP the "AI processing unit"?

**No, by firmware evidence.** [L] The AI work in `cpapp-b.bin` goes to a distinct device, Adam (F1-F3). The CP programs it, boots it, loads its app (`/system/adam_app.bin`, served by the AP's file service per E9409 G8) and its NN archive (`default.nab`), and exchanges "recognition parameters" with it. Adam has a boot ROM (`INTROM`), loader, DDR PHY training and an NPU clock control. A chip that the CP has to power-sequence, reset, boot over OSPI and train DRAM for is not the CP.

- **Part number:** unknown for both the CP and Adam. No `CXD` string appears in any extracted CP-side blob (section 5). The AP is `CXD90057` per the GPL device tree. Sony does not publish these numbers [W].
- **CPU core:**
  - CP: AArch32 ARMv7-A style (short-descriptor MMU), four CPUs per `tomco.txt`; exact core unknown (F6).
  - Adam: AArch32 ARM-state, CP15-capable Cortex-A/R class (F4). The NPU is not a CPU; its architecture is not visible in these strings.
- **Memory:**
  - CP: see F7 (TOMCO map up to 1.7 GiB of declared ranges; model has 256 MiB).
  - Adam: own DDR controller plus Synopsys DDR PHY (F3); size and type unknown. Its loader and app load at `0x0FEC0000` and `0x17800000` in Adam's address space (E9409 G4, section 2.1).
- The two Micron-marked packages on SY-1131 (`D9XFN`, `D8CZK`, survey section 7) cannot be matched to AP, CP or Adam from photos. With three compute domains and two visible memory packages, at least one package must serve two chips, or a third memory sits somewhere not photographed (side A blank package) [I].

## 3. Q2: Which bodies share AP and CP?

Public evidence is thin and I did not download any archive.

- **Same SoC kernel family (size class about 110 MB):** ILCE-6700, 7RM5, 7CM2, 7CR, ZV-E1, 1M2, 9M3, ZV-E10M2 (F12). The ILCE-7M4 (survey section 3) and ILCE-7SM3 are in the same class. All of these index pages are public and need no login.
- **Marketing statements:** Sony says the A6700, A7R V and ZV-E1 share the "same BIONZ XR + AI processing unit" pairing (F8); FX30, A7C II, A7CR, A9 III and A1 II use the same pairing in Sony's press material (the task brief; not re-verified here).
- **A7 V (ILCE-7M5):** BIONZ XR2 with the AI unit integrated (F10). Its kernel tarball is 151.5 MB, much larger than the rest, so it is **not** the same AP/CP/Adam arrangement [I]. Do not use A7 V material for the A6700 model.
- **Compatible strings:** not listed on any index page. Our own 6700 tree has only `compatible = "cxd,cxd90057"` (survey section 1) and **no** DT node for the CP, Adam or the OSPI link (grep over `arch/arm64/boot/dts/cxd` for `adam|npu|ospi|octal|cetus` returned nothing). The CP and Adam are not described in the GPL AP device tree at all, because they are reached through the closed `pcie-if.ko`/`pci_ep_*.ko` modules. [L]
- **To confirm cheaply:** the survey's open item (ILCE-1M2 `linux-kernel-u`, 108.8 MB, needs owner go-ahead) is still the best lead for a second-kernel story. A `.config` or DTS diff of two bodies would show whether any DT mentions `cetus`/`adam`; I expect not.

## 4. Q3: How does BIONZ XR split work across its chips?

- **Public evidence:** F11 (a9: front-end LSI plus BIONZ; A1: BIONZ XR with a built-in LSI, two BIONZ XR per camera) and F10 (separate AI unit up to A1 II and A7R V, integrated from A7 V). No Sony source describes the partition of functions inside a BIONZ XR package, and none names which chip is the "front-end LSI" for the A6700. The a6700 is not mentioned in the interview.
- **Inference from the A6700 firmware [I]:**
  - The AP (CXD90057, "BIONZ XR" by name) runs Linux, the GUI (`im.elf`), the GPE and file/DMM services.
  - The CP runs the imaging front end: sensor SLVS-EC receivers, pipeline and tone-curve (PQD) code, face/AF tasks, and the Adam driver. This matches the "front-end LSI" role of the older a9 interview. It is the best candidate for what Sony's "two chips" means (AP plus CP), but this is an inference and unconfirmed.
  - Adam is the separate AI unit (F2). For the A6700 the answer to "one BIONZ XR chip plus an AI unit, or something else?" is therefore **AP + CP + Adam**; whether Sony counts AP and CP together as "BIONZ XR" is unknown.
- **Not supported:** the idea that the CP is the AI unit; the idea that the CP is a second BIONZ XR chip of the A1 kind (the A1's two BIONZ XR chips are a different, 50 MP, dual-engine arrangement and not shown to equal our CP).

## 5. Q4: Local identity strings (static, read-only)

Inputs: `artifacts/a6700-boot/cp-fw/{cpapp-b.bin, loader_spi.bin, mini_ldr.bin, pcie_phy_fw.bin, cpImg.dat, MIS.bin, DGU.bin_, tomco.txt}`. Tools: `strings -n 6` and `rg`. Nothing was written to the repo.

- `rg 'cxd[0-9]'` over `cpapp-b.bin` strings: **no matches**. No Sony part number for the CP or Adam is in the image.
- Core-name strings (`cortex`, `armv7/8`, `cr52`, `a35`, `a53`, `tensilica`, `xtensa`, `hexagon`, `mediatek`, `renesas`): **no matches** in `cpapp-b.bin`.
- RTOS: C++ plus an OSAL/ITRON-style API (`osal_*`, `act_tsk`, `clr_flg`, `twai_flg`, `set_flg`, `ID_TSK_ADAM_DRV`): a µITRON-style kernel [I]. No third-party RTOS name found.
- `Adam*` strings: driver (`AdamDriver`), sequencer (`AdamSequencer`), parameter manager (`AdamPrmMgr`), `AdamAppBackupMapper`, `AdamLoaderBackupMapper`, `ADAM_BOOT/ADAM_DELAY/ADAM_READY/ADAM_ODL_APP/ADAM_DRAM_INIT` stage prints, `/system/adam_app.bin`, `/system/adam_test_nb.bin`.
- `NPU` strings: `[NPU%d] in_buf_info[%d]`, `out_buf_info`, `AdamSequencer: TEST: NPU Clock Up/Down Test`, `NPU CLK UP/DOWN`.
- `Cetus` strings: F5; `loader_spi.bin`: `SEQ_E:Assert Cetus error request`, `PCI:phy state ... data link state`, `PCIe_EP_GetPhyStatus` (EP mode, so the CP side of the link is the PCIe **endpoint**).
- Adam loader (carved at VA `0xC2EA00`): Synopsys DDR PHY training and a DDR memory controller; no vendor or core name.
- `mini_ldr.bin` and `loader_spi.bin` carry ADC, PCIe and DGU strings; no part names.
- Adam transport: **Octal-SPI** (`OctalSPI_Adam_*`, `[AOSPI]`) plus three GPIO pairs (BOOT_RDY, BOOT_ERR and one more, E9409 G0/G2), not PCIe. The AP-to-CP link is PCIe (already modelled); the CP-to-Adam link is a separate OSPI bus.

## 6. Search log (approaches tried per question, max 3 each)

- **Q1 part number:** (a) "BIONZ XR AI processing unit separate chip teardown a6700 / a7R V / ZV-E1"; (b) "ZV-E1 BIONZ XR AI processing unit CXD90 chip"; (c) "Sony CXD90 AI processing unit camera NPU SSS". Result: marketing only, plus the IMX500 sensor (unrelated). Teardown (a6700 main board) search: no chip list.
- **Q1 Japanese:** "ソニー BIONZ XR AIプロセッシングユニット 別チップ ..." gave the Gizmodo Japan statement (F10). No developer interview found.
- **Q2:** `oss.sony.net` category page and per-body pages (HTML plus HEAD on tarballs). No compatible strings are published outside the archives.
- **Q3:** "BIONZ XR front-end LSI" gave the Alpha Rumors interview translation (F11).
- Stop reason: three approaches per question reached; no further web search is likely to yield a part number.

## 7. Implications for the co-sim

1. **The AP/CP split stands.** The CP is a separate AArch32 domain linked by PCIe to the AP, which matches the model. [L]
2. **A missing machine: Adam.** The CP's "ADAM_BOOT to ADAM_READY" stall (E9372/E9409) is a wait on a third device (GPIO handshakes, an OSPI controller and loader status register, plus the AP's file service for `adam_app.bin` and `default.nab`). It is not a CP/AP link defect. The model needs **an Adam stub**, not a CP core change: BOOT_RDY/BOOT_ERR GPIO levels, OSPI loader/status transactions (G2, G5-G7, G11, G13), and a "ready" completion. Keep it opt-in and fail-closed per AGENTS.md (no silent success): the stub only answers the specific documented gates. This confirms E9409's gate list from the identity side.
3. **Core assumption (F6):** the CP core is an AArch32 ARMv7-A-style core, four CPUs. The a15 default and the a53 loader-exec model are both unproven; MIDR was never read. A cheap static check: look for `mrc p15,0,rX,c0,c0,0` (MIDR) and `c0,c0,5` (MPIDR) uses in `cpapp-b.bin` and what they compare with. Until then, keep "Cortex-A15 or A53 AArch32" labelled as model choice, not identity.
4. **Memory assumption (F7):** the TOMCO `memcfg` declares RAM-like ranges up to `0xC0000000`, larger than the co-sim's `[0, 0x10000000)`. This agrees with the E9358 observation that a store loop overruns cp.dram. Resolve before assuming CP DRAM equals 256 MiB. Options: model them as CP DRAM (`cp-dram-window`) or as windows onto AP memory over the PCIe link; photo and firmware evidence cannot say which [U].
5. **Link assumption:** AP to CP over PCIe (EP side on the CP) holds. CP to Adam is OSPI, so no second PCIe link is needed.
6. **Do not use A7 V (XR2, 151 MB kernel) material** for CP/Adam behavior; it integrates the AI unit.
7. **Open items (not done here):** (a) static MIDR/MPIDR scan of `cpapp-b.bin`; (b) Adam loader disassembly (the carve is in the session scratchpad, reproducible from `cpapp-b.bin` offset `0xB26A00`, length 109,448) to identify the SoC family from its register map (CRG, DDRMEMC bases) without a part number; (c) `linux-kernel-u` diff only with owner go-ahead; (d) Micron FBGA decoder lookup for `D9XFN` and `D8CZK` (still needs one manual lookup each).
