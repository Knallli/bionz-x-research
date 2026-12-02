# ILCE-6700 findings hub (always current)

**Inventory first:** [INVENTORY.md](INVENTORY.md) is the maintained hardware/module table (AP, CP, Adam, aux MCU, with
emulator status, opt-ins, E-IDs and needed-for). Handoff and exact next steps: [NEXT_SESSION.md](NEXT_SESSION.md).

This page is the single place where everything found on the ILCE-6700 (`sony-a6700`, `sony-a6700-cp`) is summarised.
Consolidated on 2026-12-02 through E9444 (E9423-E9426, E9428, E9430-E9432 folded in earlier; added since: the M0 zero-sync lookahead loop E9429, E9433-E9436, E9440-E9444, the M6b-M6e records E9437-E9439 and the QEMU 11.1.4 cut-over record E9431; rows in (b), (c), (d), (e), (g)). **Latest milestone (E9444, PROBE):** the first firmware-rendered OSD content frame in an AP-only probe run (`zs11-r1`, draw #46). In flight and not yet recorded here: M6a cycle 3+ (CP replies for request A / cmd 4) and G14 OSD completion.
Facts come only from the records; labels [O] observed, [I] inference, [A] assumption, [U] unknown, [O-neg] negative
observation are kept as written there. Research notes R1-R5 use [W] web and [L] local static read.

How to keep it current: a worker that writes a record adds one line to section (g), updates its milestone line in (c),
its opt-in row in (b) and its INVENTORY row; a record that corrects another adds a line to (d) and marks the map claim.

## (a) Platform facts

| Fact | Source | Confidence |
| --- | --- | --- |
| **Three compute domains.** AP = CXD90057 (BIONZ XR by name), 4 x Cortex-A35, Linux 4.9 (`compatible = "cxd,cxd90057"`); CP = AArch32 RTOS imaging front end that its strings call **"Cetus"** (SLVS-EC sensor links, PQD tone curve, face/AF, Adam driver); **Adam** = the AI unit (NPU, own boot ROM "INTROM", loader, own DDR + Synopsys DDR PHY), booted and fed by the CP. The CP is not the AI unit. | R1 F1-F5 [L] | high (existence and roles); part numbers of CP and Adam unknown (no `CXD` string in any CP blob) |
| CP core class: ARMv7-A style short-descriptor MMU, 4 CPUs (`tomco.txt` `tmon_cpu=0x0F`); the model's Cortex-A15 (and `cortex-a53` loader-exec) is a model choice; no MIDR was read. | R1 F6, E9231 | high for class, [U] for the core |
| Adam core: AArch32 ARM-state, CP15-capable Cortex-A/R class (8-entry vector table at `0x0FEC0xxx`), not a Cortex-M. | R1 F4 | medium (class), none (exact core) |
| Links: AP-CP is PCIe, the CP is the **endpoint** (`PCIe_EP_*` in `loader_spi.bin`); CP-Adam is **Octal-SPI** plus three GPIO pairs (BOOT_RDY, BOOT_ERR, one more), not PCIe. No DT node for CP, Adam or OSPI in the GPL AP tree. | R1 section 5, E9409 G0/G2 | high |
| Memory: Micron `D8CZK` = `MT53E512M64D2NZ-46` LPDDR4X **4 GiB**; `D9XFN` = `MT53E256M64D4NZ-053` LPDDR4X **2 GiB** (decoder + DigiKey). AP runs `mem=4G` (dtsi 8 GiB is the family maximum). Assignment D8CZK -> AP, D9XFN -> CP by size only. | R2 | decode high; AP = D8CZK medium; CP = D9XFN low-medium |
| CP memory map: `tomco` memcfg declares RAM-like windows to `0xC0000000` (windows 0..3 sum 2 GiB); the model backs `cp.dram` `[0, 0x10000000)` (256 MiB) plus `cp.memcfg2..4`; opt-in `cp-dram-window` covers the E9358 overrun. Real CP DRAM extent is open. | R1 F7, R2 section 2, E9358 | [I] |
| Flash: one eMMC behind the AP SDHCI (`nflasha1..30` from `partinf.conf`); CP firmware `cpapp-b.bin` lives in `nflasha8`, the NB archive `default.nab` in `nflasha15`. Samsung 4 GB part (MID `0x15`, PNM `4FTE4R`). | R2 section 3, E9409 | partitions high; vendor/part low |
| Aux controllers: Darwin `MB9AF004BGL` Cortex-M3 power IC (side [U], power/key strings on the CP); Bonobo `R2J30503LG` H8 IS/lens MCU (CP SIO); two ST QFNs `STPMIC0b/ADFAC` (identity [U], CP audio SIO "Piroshki" candidate); Murata Type1DR Wi-Fi/BT (AP: UART3 + SDIO). None is behind the M0 waits [I]. | R3, survey section 7 | identities high for Darwin/Bonobo, [U] for ST; M0 relevance [I] |
| GPL kernel source (Ver.2.00, local only, git-ignored): `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/`. Contents used: `drivers/misc/pciedma/` (eDMA driver, **built into vmlinux**, `CONFIG_PCIEDMA=y`), `drivers/pci/dwc/` (`pcie-designware*`, `pcie-cxd900xx-ep.c`), `drivers/udif/mach-cxd900xx/` (`platform.c` UDIF device table incl. LDEC `0xF1055000`/INTID 224, hwtimer), `arch/arm64/boot/dts/cxd/` (`cxd90057.dtsi`, `-memmap.dtsi`, `_set*.dts`, `qemu.dts`, `fvp.dts`), `arch/arm64/configs/cxd90057_set_defconfig`. Sony's own `qemu.dts`/`fvp.dts` boot a generic board with one PL011 and no SoC peripherals. | R4 sections 0 and 6, R5, E9417 | [O] |
| Kernel modules: 120 `.ko` captured; of the 9 that `insmod_drv2` names but are not captured, `pciedma` is built in and 8 are truly absent (`pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`, `emg`, `sata_drv`, `msen_drv`); no absence stops the boot. | R5 section 1, C19 | [O]/[O-neg] |
| LDEC on the A6700: same register map, sequence and status values as the A6400/A6000 model; differences: base `0xF1055000`, INTID 224, input via DMA330 into a `0xFC000000` window [I]; only user `ux::core::Lz77Decoder` (libObj). Needed for the first content frame that shows UI art [I]; not the current blocker. | R5 sections 2-4 | [O] registers, [I] path and need |

## (b) Model contracts and opt-ins added this session

All are default-off properties; flag-off is byte-identical by construction unless a control run is cited. "PROBE" rows are
labelled stand-ins, not fidelity claims (AGENTS section 3: no canned replies for reply-required rows outside a probe).

| Property | Machine / place | Requires | E-ID | Status | Exact option string |
| --- | --- | --- | --- | --- | --- |
| `cp-link-pull` | AP | `cp-link` | E9395 | **verified in a run** (2 identical flag-on runs + flag-off control) | `cp-link-pull=on` |
| `cp-link-pull-defer` | AP | `cp-link-pull` | E9406 | **verified in a run** (1 run `m5b-d1`; flag-off = E9395 by construction) | `cp-link-pull=on,cp-link-pull-defer=on` |
| `cp-link-bell-out` | CP (`sony-a6700-cp`; sets gpio `p18-bell-mask=0xC`, `p18-latch-rdata`) | `cp-link` | E9410, E9412 | **verified in a run** (`m5c-b1` guard-ended at 12.66 s; `m5e-r2` to 40 s) | `a6700_cp_run --cp-link-bell-out` (harness: inside `--cp-extra`) -> `cp-link-bell-out=on` |
| `cp-link-bell-latch` | AP | `cp-link` | spec E9411, impl E9412 | **verified in a run** (`m5e-r2`), but 31 latched / 0 re-raised: necessity [U] | `cp-link-bell-latch=on` |
| `cp-link-defer-all` | AP | `cp-link`, `pcie-ep`, `pciedma` | E9417 section 9 | **built, unrun** (`bins/pdfix-e565efb7`) | `cp-link-defer-all=on` |
| `pciedma-irq-mask` | AP | `pcie-ep`, `pciedma` | E9417 section 9 | **built, unrun** | `pciedma-irq-mask=on` |
| `pciedma-strict` | AP | `pciedma-irq-mask` | E9417 section 9 | **built, unrun** | `pciedma-irq-mask=on,pciedma-strict=on` |
| `cp-adf-svc033f` | AP cp-peer | `cp-adf-status-reply` | E9362 (contract), E9414 (PROBE run) | **verified in a run** (zero payload stand-in; E9407: equals the real handler's reply for a zero payload [I]) | `cp-adf-status-reply=on,cp-adf-svc033f=on` |
| `cp-adf-so10-vdf` | AP cp-peer (acks `0x011b`, `0x0160`, `0x0150`) | `cp-adf-so10` (E9364) | E9418 | **verified in a run** (1 PROBE run) | `cp-adf-so10=on,cp-adf-so10-vdf=on` |
| `cp-adf-svc0165-zero` | AP cp-peer (12-byte zero-status reply) | `cp-adf-status-reply` | E9418 | **verified in a run** (PROBE stand-in) | `cp-adf-status-reply=on,cp-adf-svc0165-zero=on` |
| `cp-seq-probe-ackall` | AP cp-peer (acks every refused async row, no reply; tags sync rows) | cp-peer stage 3 | E9419 | **verified in a run** (lookahead PROBE, explicitly not a contract) | `cp-seq-probe-ackall=on` |
| `cp-hdmi-probe-zero` | AP cp-peer (12-byte zero-status replies to `0x909A015A` `0x010a`/`0x0101`/`0x0117`) | `cp-adf-status-reply`, stage 3 | E9426 | **verified in a run** (1 PROBE run, stand-in, not a CP reply) | `cp-adf-status-reply=on,cp-hdmi-probe-zero=on` |
| `cp-adf-probe-0329-zero` | AP cp-peer (`0x92840747` cmd `0x0329` len 40 -> 12 zero bytes) | `cp-adf-status-reply`, stage 3 | E9426 | **verified in a run** (1 PROBE run; fabricates "table registered") | `cp-adf-status-reply=on,cp-adf-probe-0329-zero=on` |
| `cp-adf-probe-0327-zero` | AP cp-peer (`0x92840747` cmd `0x0327` len 8 -> 28 zero bytes) | `cp-adf-status-reply`, stage 3 | E9426 | **verified in a run** (1 PROBE run; all capability flags zero) | `cp-adf-status-reply=on,cp-adf-probe-0327-zero=on` |
| `cp-link-snap` | AP and CP (migration blocker lifted only when on; read-only `cp-link-status` JSON; CP device vmstate blobs; shared `a6700-timebase` section with a no-warp `pre_save` guard) | `cp-link` (lockstep co-sim) | E9413 | **verified in a run** (rung `cosnap1` saved at epoch 5052; loaded run identical to the cold run at epoch 6000: both icounts, trace digest, AP UART; flag-off keeps the blocker) | AP `cp-link-snap=on` (appended by the harness to every lockstep plan); CP `a6700_cp_run --cp-link-snap --snapshot-drive` |
| `ldec` | AP (`a6700-ldec` at `0xF1055000`, INTID 224, window `0xFC000000`) | - | E9421 | **verified in a run** (E9443 `zs10-r1`: 25 jobs decoded, 0 refused, once the PL330 MFIFO fixes are on; port of the A6000/A6400 LZ77 model) | `ldec=on` |
| `cp-dma330` | CP (QEMU `pl330` x2 at `0xF1056000`/`0xF1057000`; event n -> INTID `0x138+n`/`0x159+n`, abort `0x158`/`0x179`; `0xF1058000` config pages storage [A]; replaces `cp-dma-window`) | - | E9428 | **verified in a run** (`adam-r8`: G5 loader DMA lands in the Adam window with the image's loader-body SHA-256) | `--cp-dma330` -> `cp-dma330=on` |
| `adam-stub` (+ `adam-stub-status=<path>`, `adam-stub-rdy-ns`) | CP (GPIO P8.4 -> P9.7 after 1 ms [A], P9.4 = 1 [A]; STIG `0x72`/`0x65` config regs + CRC-32; RDID capture window `0x20..0x3F` [A]; window `0xD4000000..0xDBFFFFFF` with write-opcode check, regions, register page, drive reg `0x01010C50`; status only from a declared [A] script; REFUSE -> runctl `adam-refuse`) | `cp-ospi-model`, `cp-ospi-flash`, `cp-dma330`; Backup map A rebuilt ([A], `a6700_cp_backup_overlay make-adam`/`make-mapb`) | E9423 (spec), E9428 | **verified in a run** (`adam-r8`, QEMU `adam-4ae933e1`: G2..G7 pass, stop at the G8 LoadFile wait; status script unread) | `--cp-dma330 --adam-stub --adam-stub-status <script>` (backup `Backup-caminit-overlay-6c7b-mapB-adam.bin` `fe17d65b...`) |
| `cp-rr-slice-ns=N` | CP (no-op QEMU_CLOCK_VIRTUAL timer on the absolute grid k*N; caps `-icount` round-robin slices at N/(2 ns*ncpu)) | `-icount` (no effect on guest state; MTTCG unaffected) | E9432 | **verified in a run** (`icx-r1`, `icx-c85134ca`, N = 1 ms: cores 1..3 leave the loader pen at both releases; G8 LoadFile wait as `adam-r8`) | `a6700_cp_run --rr-slice-ns 1000000` |
| `cp-link-peer-pull` | CP (`sony-a6700-cp`; DMAC bank B + link endpoint) | `cp-link`, `cp-dmac-model` | spec E9422, impl E9424 | **verified in a run** (`m6a-r1`: 55/55 AP request bodies, 0 aborts) | `a6700_cp_run --cp-link-peer-pull` -> `cp-link-peer-pull=on` |
| `cp-link-serve-pull` | AP (link endpoint; answers CP `READ_REQ` `AP_DRAM`) | `cp-link`, `pcie-ep`, `pciedma` | spec E9422, impl E9424 | **verified in a run** (`m6a-r1`: 55 served, 0 refused) | `cp-link-serve-pull=on` |
| `timebase-quantum-ns` (M1 lockstep) | both | harness `--timebase lockstep --quantum-us N` | E9393 | **verified** (skew 0; 13/15 identical) | harness option, not a `-M` string |
| `cp-seq-probe-zero-sync` | AP cp-peer (LOOKAHEAD PROBE: minimal OK replies for decoded waiting senders: ADF wait list, HDMI, dataflow pin manager `0x1000` cmd 0/1/2, DMM alloc/icdt/free/close/open/share/unit-size, UFP `0x912503D0`, digital level `0x912F0335`/`0x909C015B`; send-only rows stay ack-only; unknown families logged `UNKNOWN-FAMILY`) | `cp-seq-probe-ackall` | E9429, E9433-E9436, E9440 | **verified in runs** (one run per cycle; stand-ins, not CP replies; `run_i`, `set_value`, `process_power_on` return) | `cp-seq-probe-ackall=on,cp-seq-probe-zero-sync=on` |
| `pl330-dmaend-flush` | AP (both DMA330; pl330 property `x-a6700-dmaend-flush` from `patch_pl330_dmaend.py`: DMAEND flushes the channel's MFIFO data (TRM) and drops it with a correctly bounded loop) | - | E9441 (cause), E9442, E9443 | **verified in a run** (`zs10-r1`: 0 PL330 faults, LDEC input completes) | `pl330-dmaend-flush=on` |
| `gpe-draw-spc` | AP GPE (LOOKAHEAD PROBE: CME draws start on `PE[0xB00]`, `PE[0]` = sync only; SPC `0xB000` register sprites, `0x9000` fill and `0x1000` texture sprites on RGBA4444/RGBA8888, clip window SPC 3/4, blend factors [A]; refusals dump command words) | `gpe-draw` | E9444 | **verified in a run** (`zs11-r1`: 84 texture blits, first non-clear OSD frame) | `gpe-draw=on,gpe-draw-spc=on` |
| Plugin gate suffixes (`pc_gate_trace.c`) | plugin | per build id | E9415 (`regs=`, `deref=`, `deref2=`), E9418 (`deref=rel:<ELFVA>:LEN`), E9419 (`tkey`, `skip=N`, `after=GATE`, `max=N`, arg `reglist=on`) | **verified in runs** (E9415, E9418, E9419); no flag-off diff run for the E9419 suffixes [U] | gate line e.g. `X_027cde0c rel 26cde0c <sig> regs=x0,x1,x30 deref=x0+0x0:48`; `LOCK_* ... regs=x0 tkey deref=rel:0x138bf6e8:8 max=3000` |

Recipes in force (option files live under `artifacts/a6700-boot/`, git-ignored):
- **Co-sim M5 (E9412, run of record `m5e-r2`):** AP `--machine-opts "gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,cp-stub=on,pcie-ep=on,pciedma=on,crypt-window-wait=on,cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on,cp-link-bell-latch=on"`, CP `--cp-extra "<config E, E9394 section 7> --cp-link-bell-out"`, `--timebase lockstep --quantum-us 1000`. Next combined run adds `,cp-link-defer-all=on,pciedma-irq-mask=on,pciedma-strict=on` (E9417 binary).
- **AP-only M0 probes:** `h28-base-opts.txt` (E9402) -> `h28-033f-opts.txt` (+ `cp-adf-svc033f=on`, E9414) -> `g11-opts.txt` (+ `cp-adf-so10=on,cp-adf-so10-vdf=on,cp-adf-svc0165-zero=on`, E9418) -> `g12-opts.txt` (+ `cp-seq-probe-ackall=on`, E9419). Each set has its own ladder (`ap-033f`, `ap-033f-rg`, `ap-g11`, `ap-g12`). Lookahead loop: `g13l-opts.txt` + `cp-seq-probe-zero-sync=on` = `g14-opts.txt` (E9429..E9441) -> `g22/g23-opts.txt` (+ `pl330-dmaend-flush=on`, E9442/E9443) -> `g24-opts.txt` (+ `gpe-draw-spc=on`, E9444; ladder `ap-g24`, binary `g24-05768c7b`).

## (c) Milestone status (M0..M9)

| M | Current stop point | Next boundary |
| --- | --- | --- |
| **M0, AP-only (cp-peer stand-ins)** | G1..G7b hit, one redraw, one all-zero clear draw at 27.45 s (E9402, E9404). The frame-loop thread blocks in the `std::function` handler `FUN_029d79cc` = `scr0039_boot_controller::process_power_on` (E9405, E9415), a `condition_variable::wait` that no notify ends; the model lock is free at the end (E9419) [I]. With stand-ins `run_i` passes `0x0165` and sends `0x0150`; `process_power_on` never returns (E9419). **Wait object (E9420):** `process_power_on` -> `boot_start_seq` waits in `model_future::wait()` (bare condvar on a stack promise) for sequence id `0x20` = `model::sequence_boot`; the notifier is the end of `sequence_boot::run` (after `run_i` returns), no device input on that path [O static, I site]. **`run_i` first stops at the sync HDMI row `0x909a015a` cmd `0x010a`** (`hdmi_set_definition_hd`, acked without reply by ackall) [I strong]; then `0x0101` (`hdmi_init_resolution`), `0x0117` x5, `0x0329` (`regist_beep_signals_i`) and `0x0327` (`adf_get_func_i`) follow in code order [O decompile]. **E9426 PROBE (one run, zero-status stand-ins for HDMI `0x010a/0x0101/0x0117`, `0x0329`, `0x0327`):** `run_i` passes the whole HDMI block on its own thread (gates hit, 5 x `0x0117` answered); the wait is `boot_start_seq` (`FUT_WAIT x30` = ELF `0x2e48814`) [O]. It then stops before `await(4)` at the dataflow row **`0x905a0048` len 48** (src = run_i's qid; sender chain `FUN_035a7224` -> `FUN_0366e680` -> `FUN_0366dfd0`), acked by ackall without reply [O row, I wait]. No `RUN_I_ret`, `set_value`, `PPO_ret` or second redraw; no `SEQUENCE FATAL ERROR`; still one all-zero clear draw; `ldec=on` saw 0 jobs. Also unanswered: `0x032c` len 10, `0x020b`. | Decode `FUN_0366dfd0` and the `0x905a0048` contract (cmd, reply length), then `0x032c`; gate `FUN_0366dfd0`/`FUN_035a7224` with `tkey`; real HDMI/`0x0329`/`0x0327` CP replies stay [U]. |
| **M0, AP-only lookahead loop (zero-sync PROBE, E9429-E9444)** | With `cp-seq-probe-zero-sync` stand-ins: `run_i` passes HDMI, beep (`0x0329`/`0x032c` + DMM alloc/icdt/free with CP size `0xc800`), pin manager, UFP and digital level; `RUN_I_ret`, `set_value`, `PPO_ret` hit; the UI opens `rep_boot` -> `rep_shooting`, `dlg_etc019`, `scr0132_0001` (E9440). The first LDEC job stalled on QEMU PL330 gaps (DMAEND lockup, `pl330_fifo_tagged_remove` leaving stale bytes; E9441-E9443); with `pl330-dmaend-flush` 25 LDEC jobs decode and the frame loop redraws (E9443). With `gpe-draw-spc` the frame loop's SPC texture blits execute: **first non-clear content frame, the shooting-screen OSD** (E9444 `zs11-r1`, draw #46) [O]. A lookahead result: the CP replies are stand-ins and the blend byte order is [A]. | Texture format `0x21` with constant colour `0x740`/`0x741` (likely text), CME blend fills (`0xB01` 1/3), the async-draw completion interrupt; then real CP replies for every stand-in (M6). |
| **M0, co-sim (real CP)** | G1 hit once (12.15 G insns), G2 never, 0 GPE doorbells, 0 draws; `0x033f` never sent over the link; blocked upstream of G2 on CP replies (E9412). **Cause (E9422):** `cmd=0x300` is the eDMA start word (`LLE|CCS`), not a message; the 101 AP sends are 46 receive-acks + 55 AP requests; the CP runs ISR -> ring scan -> payload pull for each, but the CP DMAC model aborts all 55 bank-B pulls (AP DRAM source outside the peer ring pages), the firmware ignores the pull status, and the link has no CP->AP read path, so no AP request body reaches a CP service [O/I]. **E9424 (`m6a-r1`):** with `cp-link-peer-pull` + `cp-link-serve-pull` all 55 bodies reach the CP (0 bank-B aborts, 55 hashed pulls); the Adam event task answers `0x92F00962` (56 B to `0x830A097D`), but OptionInstall (request A, reply qid `0x8277096F`) and LIF (cmd 4, `0x811D619D`) send nothing; AP still G1 only, G2 0 hits. **E9437-E9439 (M6b-M6e):** the OptionInstall (`0x590498`) and LIF (`0x400AA4`) servers never run (E9437 [O-neg]); LIF needs Backup item `0x01250003` (map B only) and OptionInstall is started by the boot phase task; with the [A] map-A overlay the LIF tasks start but the CP takes an exception (E9438 m6c-r1), and with the Adam-only overlay the co-sim serves Adam G2..G8 and LoadFile until an adam-stub REFUSE at epoch 7238 (m6c-r2); the boot phase task stops in `0x7231B4` on the 20 absent group-`0x29A` ids (E9439), and after carrying them the next CP exception follows the touch-panel init (`0x01010002` absent). AP still G1 only. | Supply the remaining retail Backup items the CP boot phase reads (touch panel type `0x01010002` and later, [A] from map B) and an `adam-stub` contract for the post-LoadFile write (E9438); then re-check that the OptionInstall/LIF servers answer. |
| M1 time base | Lockstep build B3: skew 0 at every boundary; 13/15 runs identical, 2 slow runs diverge (host-time input [I], source [U]); harness default stays `host` (E9393). Used for every co-sim since. | Find the CP host-time input (around epoch 268); then flip the default after two equal-digest runs. |
| M2 abort | The ~17 s CPU 2 abort is the deliberate NULL store at `0x0044C536` after Backup item `0xFA006C` fails the window table `0x00CD0960` (config D); config E: no abort in 3 x 150 s (E9397, E9398). | Second candidate `0x8C1456` (seen once with `-d cpu`, not in 3 later runs): do not chase before the Adam gates. |
| M3 AP doorbell | Config E under lockstep: first bell at epoch 4474 precedes the first publish; the CP writes ring entries into the AP ring only after bells (E9394). | Closed into M5. |
| M4 CP ready | **Adam boot reaches G8 standalone (E9428 `adam-r8`):** with the map-A rebuild ([A]), `cp-dma330` and `adam-stub` the CP passes G2 (the E9398 code 5 was the map-A pin input), hw_init (after the RDID capture-window fix), G3..G7 (loader body SHA-256 = image, security, entry, boot 1, parameter blocks) and blocks in the LoadFile reply wait `0x62BE40` for `/system/adam_app.bin`, state word 1. | Co-sim: AP file service LoadFile on queue `0x80BD017A` (needs the E9422/E9424 CP->AP path), then G9..G17 with the declared [A] status script; `ADAM_READY` is not on the M6 path (E9423). |
| **M5 first CP-consumed row** | **Link transport closed (E9412):** pull + defer + CP bell-out + latch carry the AP to head 35 with 46 pulls, 0 Oops, 0 REFUSE, 0 dropped, to 40 s. History: paired pull = early done in the model, not the driver (E9406); BUG `pcie_dma.c:341` = early done (E9408, E9411); head 9 -> 12 with bell-out (E9410); model vs GPL audit and three fixes built (E9417). | The CP->AP payload pull is built and verified (E9424, `cp-link-peer-pull` + `cp-link-serve-pull`). Run it together with the E9417 trio in the next combined co-sim and rebuild the pair rung with that binary (BUG via non-validated pulls and the error-only stall are [I], unexercised). The harness check `ap-first-publish` fails since `m5c-b1` [U]. |
| M6 parity | Not started. E9407: the real `0x033f` reply equals the stand-in for a zero payload [I]; E9416: CP handler table for the queued rows. | Diff each stand-in against the real CP reply once the real CP answers rows. |
| M7 snapshot (**pulled forward, done**) | AP-only snapshots exact (E9396). **Co-sim pair snapshots (E9413):** saved at a quiescent lockstep boundary (epoch 5052, after the first AP publish); the loaded pair is identical to the cold run at epoch 6000 (AP icount 2,892,400,329, CP 195,570,228, trace digest, AP UART) [O]; about 102 s wall saved per co-sim run. Identity is per QEMU build, so each build needs one cold save run (about 2.3 min); a rung built before a new link flag cannot serve a run that needs that flag (E9422). | Longer windows and other rung points [U]; rebuild the rung after the E9422 pull and the E9417 trio land. |
| M8 CP device waits | Modelled behind `adam-stub` + `cp-dma330` (E9428): boot GPIOs (G2), OSPI hw_init (drive reg, RDID window [A]), DMA330 transfers and completion (G5, G7), register page (G6, boot request). Status registers (G11, G17) are served only from a declared [A] script and are not reached standalone. | Same boundary as M4 (G8 needs the AP file service). |
| M9 first content frame | **Reached in the AP-only lookahead probe (E9444):** 86 draws, 81 non-zero snapshots, 50 distinct hashes; draw #46 shows the shooting-screen OSD ("NO CARD RAW H-X.FINE 26M 4:2:2", AF ON, MECH, icon column) from the guest's own GPE commands and LDEC assets [O]. Not reached with real CP replies; no flag-off control run for `gpe-draw-spc` (owner run-minimization order). | Same frame with real CP replies (co-sim); the panel blend (`0x05040501`, mode 1) and the `0x21` glyph texture. |

## (d) Corrections and retractions

| Superseded reading | Correction | Map |
| --- | --- | --- |
| E9404/C1083: the frame loop blocks on the `0x033f` reply | E9405 (C1106): two separate stops; E9414: the zero reply releases the sequence, not the frame loop | C1083 marked |
| E9415/C1111: `run_i` holds the model lock | E9418 (C1127): `process_power_on` blocked before `run_i` ran; E9419 (C1130): the owner moves across at least six threads and the lock is free at the end; **E9420 (C1141): refuted as the wait object** (`model_future::wait()` releases the model lock and waits on the `sequence_boot` promise) | C1111 marked |
| E9419: the first blocking sync row of `run_i` is `0x0329` (`regist_beep_signals_i`) | E9420: `run_i` first stops at the HDMI sync row `0x010a` (`0x909a015a`, ring idx 38, the exact `hdmi_set_definition_hd` bytes); `0x0329` is later in the sequence | E9419 note |
| E9356: PRC_GET_FUNC is cmd `0x0328` | E9420: `adf_get_func_i` sends `0x0327` | E9356 note |
| E9412 section on the cold co-sim ("co-sim snapshot pending", E9396 "co-sim is cold") | E9413: co-sim pair snapshots exist behind `cp-link-snap`; auto start from pair rungs | - |
| E9395/C1081: head-9 stop = missing CP bell; "paired" pulls need a FIFO | E9406 (C1097): the model raised the done bit at issue, the driver serialises (no queue needed); E9411 (C1100/C1101): `m5-p1` has the BUG `pcie_dma.c:341` at 5.061 s | C1081 marked |
| E9410/C1095: 33 BELLs, 7 raises "coalesced"; stop = AP flag left set | E9411 (C1101): 26 BELLs discarded before `handshake_pulsed`, 0 coalesced; the stop is the AP Oops at 6.312 s | C1095 marked |
| E9411/C1100: Oops status `0x10001` = done + error | E9417 (C1118): `x26` is the driver's channel-0 mask; the BUG pass status is `stat_rd = 1` (a second RD done) | C1100 already carries the correction |
| E9411/C1104: `cp-link-bell-latch` spec, not built | E9412: implemented and run | C1104 marked |
| E9412/C1131: the AP traffic is one cycle (descriptor pull + "cmd 0x300" send), no other command | E9422 (C1136): `0x300` is the eDMA `DMA_CTRL1` start word (`LLE\|CCS`); the 101 sends are 46 receive-acks + 55 AP requests, whose CP payload pulls the CP DMAC model aborts | C1131 marked (by the E9422 agent) |
| E9287 6.1/6.3: the CP image names neither `0x92A208FC` nor `0x9092083F` and has no strict `0x92B4086F` pair (all three treated as CP-unnamed, ACK-only) | E9425: the window of 8 bytes missed the pairs. `0x9092083F` has a CP receive loop (`0x58AA20`), `0x92A208FC` a CP sender (`0xBF0272`), `0x92B4086F` a queue family with init `0xBE534C`; E9392 row 8 touch `0x807B002B` is not AP-local (arrives as dst `0x9101085C`) | E9287 text; map C1174, C1178 |
| `gates/rc_cp_fault.txt` gate `cp_fault_store abs 44c536 stop=fault` as an abort detector | E9428: the success path of FUN_0044C4D0 executes the same store; failure-only entry is `0x44C52C` (valid only for config-D receipts) | C1181 |
| E9356/E9357: RDID answered at every capture delay | E9428: the CP's calibration counts 2 per pass in a byte and fails (error 7) when all 256 delays pass; `adam-stub` uses a [A] window | C1181 |
| E9423 section 4.4 / G11 expectation (G5/G7 transfers arm the CRC check; one standalone run shows G11) | E9428: the CRC check is not armed by the G5/G7 transfers [O-neg]; G11 is after G8 in code order, so it needs the AP file service | E9423 note |
| E9423/E9428 "`adam-stub` not built" / E9398 "no Adam model" | E9428: `adam-stub`, `cp-dma330` and the Backup overlay are built and run (`adam-r8`) | INVENTORY C8, AD1-AD3 updated |
| E9428 `adam-r1`: icount pen race [U] | E9432: first `-icount` round-robin slice (12.5 M instructions) covers both loader releases; opt-in `cp-rr-slice-ns`; the co-sim quantum already bounds it | E9428 note |
| E9422 "no CP->AP read path, so no request body reaches a CP service" (as a standing condition) | E9424: with `cp-link-peer-pull` + `cp-link-serve-pull` all 55 bodies arrive (opt-in); default behaviour unchanged | C1136 context |
| E9418: `tpidr_el0` unreadable through the plugin | E9419: readable as upper-case `TPIDR_EL0`; new `tkey` suffix | (C1128 text) |
| E9402/C1068: plugin `icount=on` abort, scoreboard suspect | E9399 (C1070): QEMU 10.0.0 `plugin-gen.c` shared `cpu_index` constant; fixed by `patch_plugin_runctl.py` | C1068 marked |
| E9368 memcpy attribution, E9372 `0x5FB430` hint | E9397: the abort is the NULL store at `0x0044C536`; C1010 refined (only item `0x6C` matters for the ~17 s abort) | - |
| E9355, E9357, E9373: NB archive absent in every input | E9409: `default.nab` in `nflasha15`, served by the AP file service | (C1013 note in E9409) |
| E9356 rule wire id = name index + 502 | E9416 (C1116): the wire id is the builder constant; +502 holds for 30 rows only | - |
| E9404 gate D4 `FUN_027d24ac` | E9404: invalid (shared prologue); removed from later gate files | - |
| R4 "9 absent modules", "pciedma.ko absent"; map C25/F07 "pciedma.ko/pci_ep_zq.ko missing" | R5 / R4 section 9: `pciedma` is built in; only `pci_ep_zq` (and 7 others) truly absent | C25, F07 marked |
| Survey section 7: the AP is "likely under" `D9XFN` | R2: `D8CZK` (4 GiB) matches AP `mem=4G` [I medium]; `D9XFN` (2 GiB) the CP [I low-medium] | - |
| R3 section 5 / R4 section 5 / R5 section 3: M0 blocker = CP rows behind a model lock, `0x033f`/`0x0142` | E9418/E9419: the lock is not permanently held; with stand-ins the rows pass and `process_power_on` still does not return; with the real CP the AP stops before G2 (E9412) | - |
| NEXT_SESSION before 2026-12-02: "two lockstep runs equal digest" as M1 pass | E9393: 13/15 identical, 2 diverge; default not flipped | - |
| E9213 gpe-draw: `PE[0]` = draw start strobe; UI draws are `0xE000` CME sets | E9444: `PE[0xB00]` starts a CME draw, `PE[0]` is the sync request (0 = async); frame-loop UI draws use SPC sprites (`0xB`, `0x9`, `0x1`); fixed behind `gpe-draw-spc` (default path unchanged) | E9444 claim |
| E9442: the A6700 LDEC stream is not the A6400 chunk format | E9443: the byte-0 refusal was stale PL330 MFIFO data; 25 jobs decode with the same decoder | E9442 marked in place |
| E9438: the boot phase task stops at step `0x546168` | E9439 (C1202): `0x1A1830` logs twice; the stop is `0x722EBE` -> `0x7231B4` (failed Backup read of the 20 group-`0x29A` ids) | E9438 marked |
| E9424 section 6 / E9425: request A and cmd 4 get no reply because of a blocked allocation or CP gate [I] | E9437 (C1195): neither server task ever starts; `alloc_slow` 0 hits | E9424 note |
| E9430 "ladders built on 11.1.4 are canonical" (implicit) | E9431 (C1193): a ladder build can be non-canonical (`boot-uart` icount 145,058,153 vs 145,058,138); confirm every ladder build with one cold run or rebuild; the default `QBIN` is not switched | rule in (e) |
| E9429 rule "dataflow reply id == src means a waiter" | E9433: `0x020b` is send-only; replies only for senders decoded as waiting | E9429 |

## (e) Tooling and process rules in force

- **runctl verdicts** (`a6700_run`, `a6700_cp_run`, harness in runctl mode; [A6700_SESSION_SETUP.md section 3.0](../A6700_SESSION_SETUP.md)):
  `reached` 0, `idle` 10, `budget` 11, `fault` 20, `refused` 30, `guard` 40 (host guard: never a guest result), `error` 2.
  Determinism: all seven P0-P2 cases identical in two runs on rc5 (E9399); 120 s budget ends differ in icount (E9404).
  Idle threshold proposal (100 M per 5 s window) is not adopted (E9399 section 5). Use the machine icount, not the
  plugin counter (3.18 M drift, E9399).
- **Snapshot ladder and auto start** (E9396): rungs `boot-uart` (0.596 s), `appfw-G1` (23.32 s), `first-screen-G7b`
  (27.36 s); loads reach G7 at the cold guest_ns and icount. `a6700_run` in runctl mode auto-loads the latest eligible rung
  (overlay cloned), budget counted from guest 0, hits counted from the load point. `--cold REASON` forces a cold boot (reason
  recorded); `--require-snapshot` refuses a cold start; `--from-rung`, `--ladder` select. **Identity binding:** QEMU SHA,
  machine options (strict; the cp-stub flags live in the saved device struct), plugin SHA (`plugin_strict`, no override):
  any option or plugin change needs a new ladder (E9414, E9415, E9418, E9419); a savevm layout change refuses older snapshots
  (E9417 `A6700Pciedma` grew). Do not build a ladder while auto-start runs clone it.
- **Co-sim pair snapshots** (E9413, `a6700_cosim_snapshot`): lockstep plans always carry `cp-link-snap=on` (AP) and
  `--cp-link-snap --snapshot-drive` (CP) so every run shares one pair identity. Save with `--pair-save TAG` plus
  `--snapshot-at-epoch N` or `--snapshot-on <cross event>`; load with `--load-pair TAG`; by default a co-sim auto-starts from
  the latest pair rung whose identity matches and that lies before `--stop-at-epoch`, the budget end and every cross target
  (`--cold REASON` forces cold, `--require-snapshot` refuses cold). `--stop-at-epoch X` ends a run at boundary X (`reached`).
  Rungs live in `artifacts/a6700-boot/snapshots/cosim/TAG/`; `python -m tools.research.a6700_cosim_snapshot compare|list`.
  **One cold save run per QEMU build** (identity binds the QEMU SHA, runner arguments and input hashes). The save refuses a
  non-quiescent link (both sides), and a boundary where either clock is not `epoch * quantum`. Rung `cosnap1` (epoch 5052,
  binary `cosnap-b034b1a4`) predates the E9422 pull and the E9417 trio: build a new rung with the new binary.
- **Builds:** incremental in an existing private tree (`sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0
  ~/qemu-a6700-build/<existing>`), never a fresh tree without reason; then an immutable copy
  `~/qemu-a6700-build/bins/<id>-<sha8>/qemu-system-aarch64`; plugins in `artifacts/a6700-boot/plugins/<id>-<sha8>/`, found by
  build id (`build_id_of`, E9415; no flat fallback). A tree carrying the old 4-argument runctl patch is refused: restore
  `include/qemu/qemu-plugin.h` and `plugins/api.c` from the tarball first (E9417, E9418). Confirm a new property with
  `strings`. `install_machine.sh` applies `patch_plugin_runctl.py` (plugin-gen fix) and `patch_rr_resume.py`.
- **QEMU version** (E9430): **10.0.0 is current** (default `QBIN`, all ladders and pair rungs). **11.1.4 is ported and
  AP-verified**: tree `~/qemu-a6700-build/q11.1.4` (incremental: `build_qemu.sh ~/qemu-a6700-build/qemu-11.1.4
  ~/qemu-a6700-build/q11.1.4`), binary `bins/q11.1.4-8347f8b4`; cold AP run hits G1..G7b and the single clear draw
  (icount about 0.25 G lower than 10.0.0). Scripts pick anchors by the tree's `VERSION` (`qemu_tree.py`; 10.0 and 11.1
  only); shims in `hw/arm/a6700-qemu-compat.h` and `tools/a6700-plugin-compat.h` (plugin API v4/v7). **Verified in E9431:** plugin `--until` stop, savevm/loadvm with the RR resume patch (loaded G7 = cold G7 after one rung rebuild), CP config E (G2 code 5, no abort), co-sim pair at epoch 6000 (AP and final CP identical; CP icount +4 at epochs 5052/5053 after a pair load, bounded). **Ready for the default switch** (`a6700_run.py` line 77). **Ladder rule (E9431, C1193):** a ladder build can be non-canonical (one `boot-uart` build saved icount 145,058,153, seven others 145,058,138; loaded runs from the odd rung diverged from cold); after every ladder build, rebuild the rung if its `boot-uart` icount differs from the canonical value, or confirm one loaded run against a cold run. Lead: host-time timers in the icount budget (C1045, E9432) [I]. Cut-over is the orchestrator's decision; ladder rungs and pair rungs must be rebuilt for it (identity binds the QEMU SHA)
  and `a6700_run` still names `qemu-10.0.0` as default `QBIN` (lines 77-80). Source tarball signature verified GOOD (E9430
  section 2). Cut-over verification: E9431. **The default switch is deferred (not flipped) until the G14 OSD and M6a loops settle**; the E9431 item 4 PARTIAL (CP icount +4 at epochs 5052/5053) stays a bounded known difference.
- **GIC debug prints are opt-in via `A6700_GICDBG=1`** (default off; E9427): `patch_gic_dbg.py`, applied by
  `install_machine.sh`, gates the old `A6700GICDBG` stderr prints in `arm_gic.c`. Binary `bins/gicq-603a7935` (built in `rc4`,
  unrun); a new ladder is needed for it. TCG cache: no `tb-size` is set; the default is 1 GiB on this host, independent of guest RAM.
- **Standalone CP under `-icount` with `--idle 0`:** pass `--rr-slice-ns 1000000` (E9432). Without an early virtual
  deadline, the first round-robin slice (12.5 M instructions for core 0) covers both loader releases, and cores 1..3
  stay in the pen `0xFE0494CC` (`adam-r1`). Idle-window runs (10 ms poll) and the lockstep co-sim (1 ms quantum) are
  already bounded. The runner warns when the case applies. QEMU WFE is a yield, not a sleep.
- **Backup overlay tool** (E9428, `tools/research/a6700_cp_backup_overlay.py`; firmware-derived output stays under
  `artifacts/`, never committed): `make-adam` patches the six Adam pin ids in map A and appends the map-B runs of modules
  `0x2F0`/`0x2F1`/`0x30C`; `make-mapb` rebuilds map A from map B (sentinel in place, absent word repointed, no record relocated;
  a differing non-sentinel value refuses); `list-missing` reports the 5,405 map-B items map A lacks (5,106 no record, 299
  sentinel). Every rebuild is [A] (retail map-A producer [U]); carry over only ids a decoded reader needs, never a blanket
  copy. Tests: `tests/test_a6700_cp_backup_adam.py`. Receipts and the overlay hash go in the record, the file is not tracked.
- **Standalone CP flags for Adam work** (E9428, E9432): `--cp-dma330 --adam-stub --adam-stub-status <script>`, plus
  `--rr-slice-ns 1000000` under `-icount`; the status script is a declared [A] input, unread before G11. The runner can hang
  after a `budget` verdict (`adam-r8`) [U]; the plugin's AArch32 `regs=` reads "unreadable" [U].
- **Minimum QEMU runs:** static first; one run per question; no routine flag-off controls or second seeds (owner order,
  stated in E9405-E9419); every rerun gets a one-line reason in the record.
- **Detached runs with a wall cap:** a lockstep co-sim with traffic takes about 50-60 s wall per guest second (E9412:
  2,430 s for 40 s). Start long runs detached (new session) with `--max-wall`/`--qemu-timeout` above the need: the 10 min
  tool background limit killed `m5b-q1` (E9406) and a 900 s guard cut `m5c-b1` at 12.66 s (E9410). Stop with SIGTERM, check
  `ps`; external kills truncated `sn96c-l1` (E9396) and `m5e-r1` (E9412).
- **Thread key:** the plugin exposes `TPIDR_EL0` (upper case; also `TPIDR_EL1`, `TPIDRRO_EL0`, `sp`); suffix `tkey` logs it
  (E9419). The model-lock owner field `DAT_139bf6e8` holds `TPIDR_EL0 - 0x6f0` of the owner or 0 [I].
- **Gate files:** signatures must be file-unique (D4 failure, E9404), 8..32 bytes (`MAX_SIG 32`, E9418); default dump window
  64 hits per gate (use `max=N`, `after=GATE`); `deref=rel:` takes the ELF VA (Ghidra address minus `0x100000`).
- **Inputs:** pass absolute paths (relative NOR, eMMC and backup paths failed in E9397, E9399, E9402). The harness receipt
  shows constant CP inputs; the CP `summary.json` holds the true `--cp-extra` command (E9394).
- The deleted run-termination plan is replaced by E9399 (P0-P2 acceptance), E9396 (P4 snapshots, section 9 implementation
  log) and this section.

## (f) Open questions, ranked

1. **Which CP reply does the real-CP co-sim need before G2** (E9412)? Partly answered by E9422: the real CP does fetch every
   AP request body (55 bank-B pulls), but the model aborts them all (no CP->AP read path), so no reply can exist yet.
   **E9425 (static):** only two of the 55 rows wait for a CP reply, `0x90280964` request A (`initialize_time_manager`, reply 12 B to
   `0x8277096F`, `u32[+4]` must be 1) and `0x912503D0` cmd 4 (reply `{4,0}`); both CP servers are decoded (`0x590498`, `0x400AA4`),
   read no hardware and need no Adam state, so `ADAM_BOOT` suffices for them. Open: that either one gates G2 [U] (the frame-loop
   prologue before G2 is not decoded for such a wait; none of the 55 rows comes from `run_i`), the AP-side handling of the first CP
   reply to a waiting user-space queue (untested), and where A's `+4` word comes from (option store `0xBFC704()+0x1A8`).
2. **HDMI `0x010a`/`0x0101`/`0x0117` and `0x0329`/`0x0327` contracts**: `run_i` must return to notify the `process_power_on` future (E9420).
   E9426 passed these with zero-status stand-ins (fabricated; real CP values [U]); the new head is `0x905a0048` len 48
   (sender `FUN_0366dfd0`) and then `0x032c`, `0x020b`. **Update (E9429-E9440, PROBE):** zero-sync stand-ins for decoded waiting senders let `run_i`, `set_value` and `process_power_on` return; the real CP values of every stand-in stay [U] (M6 parity).
3. **Adam boot (E9423, static):** pins and G3 writer answered: G2 code 5 and G3 code 3 come from Backup map A (pin ids
   `0xFFFFFFFF`; modules `0x2F0`/`0x2F1` absent), map B holds P8.4/P9.7/P9.4 and the config; `adam-stub` contract specified,
   not built. Open: who builds the retail map A [U]; the Adam loader/app status values (G11 `0`, G17 `3`) are Adam's own
   computation [U] (declared [A] script only); an executing CP DMA330 is a prerequisite; `ADAM_READY` also needs the AP file
   service (G8).
   **E9428 update:** `adam-stub` is built and `adam-r8` passes G2..G7 standalone (map A rebuilt, [A]); the pin/G3 question is
   answered for the stub. Open: the retail map-A producer [U]; 5,405 map-B items are absent from map A (`list-missing`), and
   which of them a CP reader needs beyond `0x2F0`/`0x2F1`/`0x30C` is unknown; G8 needs the AP file service (LoadFile on
   `0x80BD017A`) in the co-sim, which needs the E9424 reply path to work first.
4. **Does the boot screen decode atlases** (gate `Lz77Decoder::decodeImpl`, R5 section 3)? Decides whether the LDEC device
   (E9421, built, unrun) is on the M0 path. **Answered (E9443, E9444):** yes, 25 LDEC jobs decode in the lookahead probe and feed the first OSD frame.
5. **E9417 trio unexercised:** BUG via non-validated pulls and the error-only INTID 198 stall are [I].
6. M1: the host-time input behind the 2/15 lockstep divergences (E9393); harness default flip. Lead (E9432, [I], unchecked):
   QEMU's icount slice limit also takes QEMU_CLOCK_REALTIME deadlines (`icount_get_limit`), so round-robin boundaries can
   follow host-time timers.
7. CP DRAM extent: 256 MiB model vs about 2 GiB (R1 F7, R2).
8. Co-sim snapshot (M7): done for one rung (E9413); open: longer windows, other rung points, the AP/CP blob-helper merge.
9. The `ap-first-publish` harness check failure since `m5c-b1` (E9412) [U].
11. G14 OSD completion (E9444): texture format `0x21` + constant colour `0x740`/`0x741`, CME blend fills `0xB01` 1/3, the async-draw completion interrupt, and the [A] blend byte order behind the 600x416 panel.
12. M6: the CP boot phase needs further retail Backup items (touch panel `0x01010002`) and an `adam-stub` post-LoadFile contract (E9438, E9439) before OptionInstall/LIF can reply.
10. CP core identity (MIDR scan, R1 section 7); second abort candidate `0x8C1456` / `0xFFFFFC06` (E9397, E9398), not before 1-3.

## (g) Evidence index (this session)

- [E9393](../evidence/9393-a6700-m1-lockstep-boundary-overshoot-idle-warp-and-lost-wakeup-stall.md) M1 lockstep: two overshoots fixed, lost-wakeup stall in the harness, skew 0, 13/15 identical.
- [E9394](../evidence/9394-a6700-m3-lockstep-cosim-config-e-bell-drives-cp-ring-writes-bank-b-pull-refused.md) M3: config E via `--cp-extra`, bell drives CP ring writes, bank-B pull of `0x01E1FEC0` refused, Adam state 5.
- [E9395](../evidence/9395-a6700-m5-cp-link-pull-ap-pulls-cp-announced-descriptors-over-the-link.md) M5: `cp-link-pull`, first CP READ_REQ, head 0 -> 9 (stop reading corrected by E9411).
- [E9396](../evidence/9396-a6700-ap-savevm-loadvm-identity-snapshot-ladder-and-auto-start.md) AP savevm/loadvm exact, three-rung ladder, auto start, `--cold REASON`.
- [E9397](../evidence/9397-a6700-cp-abort-pc-item-6c-window-table-null-store.md) M2: the ~17 s abort is the NULL store after Backup item `0xFA006C` misses the window table.
- [E9398](../evidence/9398-a6700-cp-config-e-three-runs-no-abort-adam-initialize-stops-at-gate-g2-code-5.md) M2/M4: config E, no abort in 3 x 150 s, state 5 = G2 BOOT_ERR.
- [E9399](../evidence/9399-a6700-runctl-p0-p2-acceptance-determinism-and-plugin-icount-fix.md) runctl P0-P2 acceptance, determinism, plugin `icount=on` core fix.
- [E9401](../evidence/9401-a6700-m0-view-vtable-and-first-screen-open-path.md) M0 static: `view` vtable, first screen `0x2cb` (scr0039 boot presenter).
- [E9402](../evidence/9402-a6700-m0-boot-screen-gates-g1-g7b-all-hit-only-clear-draw.md) M0: G1..G7b all hit, one clear draw.
- [E9404](../evidence/9404-a6700-m0-redraw-runs-once-draws-one-clear-then-frame-loop-stops-in-event-dispatch.md) M0: one redraw, one clear, loop stops in event dispatch (iteration 4).
- [E9405](../evidence/9405-a6700-m0-frame-loop-blocking-call-is-inside-a-std-function-handler-called-from-process-event.md) M0: the block is inside a `std::function` handler of `process_event`; `0x033f` not shown to be the wait.
- [E9406](../evidence/9406-a6700-m5b-pcieif-serializes-dma-model-completed-bank-b-at-issue-defer-done-until-read-resp.md) M5b: pcie-if serialises DMA; `cp-link-pull-defer`; head 0 -> 11, 0 fails.
- [E9407](../evidence/9407-a6700-cp-033f-handler-and-cp-to-ap-doorbell-trigger.md) static: `0x033f` handler needs no device input; the CP model had no CP -> AP bell.
- [E9408](../evidence/9408-a6700-cosim-m0-gates-real-cp-failed-receipt-ap-oops-at-5-059-s-missing-pull-defer.md) failed receipt: real-CP M0 run, AP Oops at 5.059 s (no defer).
- [E9409](../evidence/9409-a6700-cp-adam-ready-gate-list-and-nb-archive-source.md) M4 static: `ADAM_BOOT` -> `ADAM_READY` gate list, NB archive = `default.nab`, log channel is a sink.
- [E9410](../evidence/9410-a6700-m5c-cp-to-ap-doorbell-opt-in-p18-latch-bell-moves-ap-head-9-to-12.md) M5c: `cp-link-bell-out`, head 9 -> 12.
- [E9411](../evidence/9411-a6700-m5d-ap-stall-head-12-ap-kernel-oops-in-pciedma-irq-thread-from-early-done-not-the-p17-4-hold.md) M5d: head-12 stop is an AP Oops from early done; `cp-link-bell-latch` spec.
- [E9412](../evidence/9412-a6700-m5e-cp-link-bell-latch-implemented-combined-m5-m0-cosim-ap-consumes-cp-bells-to-head-35-no-oops-frame-loop-stalls-at-g1-real-cp.md) M5e + M0: latch built; combined co-sim to 40 s, head 35, 0 Oops; real-CP frame loop stops after G1.
- [E9413](../evidence/9413-a6700-cosim-pair-snapshot-quiescent-lockstep-boundary-save-load-identical-to-epoch-6000.md) M7: co-sim pair snapshot, `cp-link-snap`, quiescent boundary save/load identical to the cold run at epoch 6000, about 102 s saved per run.
- [E9414](../evidence/9414-a6700-m0-probe-033f-zero-reply-sequence-passes-frame-loop-handler-still-blocks-next-cp-row-0x0142.md) M0 PROBE: `0x033f` zero reply; head 29 on `0x0142`; frame loop unchanged.
- [E9415](../evidence/9415-a6700-m0-frame-loop-handler-is-scr0039-boot-process-power-on-blocked-on-model-lock-condvar-wait-inferred.md) M0: handler = `process_power_on` wrapper; model-lock wait inferred (weakened by E9418/E9419); plugin `regs=`/`deref=`.
- [E9416](../evidence/9416-a6700-cp-row-0x0142-and-queued-rows-triage.md) static triage: `0x0142` and neighbours send-only, `0x0165`/`0x0329` synchronous; wire ids from builders.
- [E9417](../evidence/9417-a6700-pciedma-model-vs-gpl-pcie-dma-audit.md) pciedma model vs GPL audit (D1-D13); `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` built.
- [E9418](../evidence/9418-a6700-m0-probe-run-i-rows-so10-vdf-and-0165-zero-reply-new-head-is-0x020b-len-40-run-i-blocks-at-0165.md) M0 PROBE: `cp-adf-so10-vdf`, `cp-adf-svc0165-zero`; head 32 on `0x020b`; `run_i` blocks at `0x0165`.
- [E9419](../evidence/9419-a6700-m0-probe-ackall-run-i-passes-0165-sends-0150-process-power-on-never-returns-0329-sync-row-acked-without-reply-tpidr-el0-is-readable.md) M0 PROBE: `cp-seq-probe-ackall`; `run_i` sends `0x0150`; `process_power_on` never returns; `TPIDR_EL0` readable.
- [E9420](../evidence/9420-a6700-m0-process-power-on-condvar-predicate-and-notifier.md) M0 static: `process_power_on` waits on the `sequence_boot` `model_future`; `run_i` first stops at HDMI row `0x010a`; C1111 refuted; `0x0327` correction.
- [E9423](../evidence/9423-a6700-adam-boot-contract-spec-for-opt-in-adam-stub.md) M4 static: Adam boot contract G0..G17 and the `adam-stub` spec; G2 code 5 / G3 code 3 come from Backup map A (pin ids `0xFFFFFFFF`, modules `0x2F0`/`0x2F1` absent).
- [E9430](../evidence/9430-a6700-qemu-11.1.4-port.md) tooling: QEMU 11.1.4 port (both machines build, seven patch scripts, `qemu_tree.py`, compat shims); cold AP run hits G1..G7b and the single clear draw; 10.0.0 stays default.
- [E9422](../evidence/9422-a6700-m6-cp-inbound-row-consumption-gap-cmd-0x300.md) M6 static: `cmd=0x300` = eDMA start word; 55 AP requests, all CP payload pulls aborted (no CP->AP read path); opt-in CP->AP pull spec.
- [E9425](../evidence/9425-a6700-m6-cp-service-delivery-and-pre-g2-request-triage.md) M6 static: CP delivery path after the pull (`osal_snd_msg(dst, buf)`), reply path, the CP service behind each of the 55 AP requests, the two reply-required rows, predicted next stop.
- [E9424](../evidence/9424-a6700-m6a-cp-peer-pull-all-55-ap-request-bodies-reach-the-cp-no-reply-to-option-install-or-lens-bl.md) M6a: opt-in CP peer pull (`AP_DRAM`); 55/55 AP request bodies reach the CP; no reply to request A or cmd 4; AP stops after G1.
- [E9421](../evidence/9421-a6700-ldec-opt-in-device-port-of-a6400-lz77.md) opt-in `ldec` device (`a6700-ldec`), port of the A6000/A6400 LZ77 model: built, unrun.
- [E9426](../evidence/9426-a6700-m0-probe-hdmi-0329-0327-sequence-boot-completion-run-i-passes-hdmi-and-stops-at-0x905a0048.md) M0 PROBE: HDMI/`0x0329`/`0x0327` zero stand-ins; `run_i` passes HDMI and stops at `0x905a0048` len 48; no `set_value`, no second redraw (ladders `ap-g13`, `ap-g13l`).
- [E9428](../evidence/9428-a6700-adam-stub-dma330-backup-overlay-cp-reaches-g8-loadfile-wait.md) M4/M8: Backup map-A rebuild ([A]; `make-adam`, general `make-mapb`, `list-missing` = 5,405 map-B items absent from map A), `cp-dma330`, `adam-stub`; six cycles to the standalone G8 LoadFile wait (loader body hash = image).
- [E9432](../evidence/9432-a6700-cp-icount-secondary-release-rr-slice.md) CP secondary release under `-icount`: loader mailbox + `sev`; first round-robin slice loses both releases (`adam-r1`); opt-in `cp-rr-slice-ns`; `icx-r1` reaches the `adam-r8` G8 wait under icount; co-sim unaffected (0 pen samples).
- [E9427](../evidence/9427-a6700-gicdbg-prints-opt-in.md) tooling: `A6700GICDBG` GIC stderr prints opt-in via `A6700_GICDBG=1`; `patch_gic_dbg.py`; built, unrun.
- [E9429](../evidence/9429-a6700-m0-lookahead-zero-sync-probe-cycle1-0x020b-reply-poisons-scoped-qid-appfw-asserts.md) M0 PROBE cycle 1: `cp-seq-probe-zero-sync`; a reply to send-only `0x020b` poisons the scoped qid, AppFw asserts.
- [E9433](../evidence/9433-a6700-m0-lookahead-zero-sync-probe-cycle2.md) cycle 2: decoded waiters only; `run_i` reaches `await(4)`; next DMM `alloc_core` unit `0x70817`.
- [E9434](../evidence/9434-a6700-m0-lookahead-zero-sync-probe-cycle3.md) cycle 3: alloc + icdt answered; next `free_core` `0x23`.
- [E9435](../evidence/9435-a6700-m0-lookahead-zero-sync-probe-cycle4.md) cycle 4: DMM helpers answered; CP size `0x200000` [A] fails the icdt size check.
- [E9436](../evidence/9436-a6700-m0-lookahead-zero-sync-probe-cycle5.md) cycle 5: size `0xc800`; beep buffers register, UFP answered; next digital level `0x912f0335`.
- [E9440](../evidence/9440-a6700-m0-lookahead-zero-sync-probe-cycle6.md) cycle 6: `run_i`, `set_value`, `process_power_on` return; UI screens open; first LDEC job stalls.
- [E9441](../evidence/9441-a6700-m0-lookahead-zero-sync-probe-cycle7.md) cycles 7-8: PL330 `LOCKUP_ERR` at DMAEND on an over-reading LDEC program (TRM: DMAEND flushes the MFIFO).
- [E9442](../evidence/9442-a6700-m0-lookahead-zero-sync-probe-cycle9-pl330-dmaend-flush.md) cycle 9: opt-in `pl330-dmaend-flush`; LDEC input completes; QEMU `pl330_fifo_tagged_remove` bug locks the eMMC DMA (format claim retracted by E9443).
- [E9443](../evidence/9443-a6700-m0-cycle10-pl330-fifo-drop-and-ldec-stream.md) cycle 10: correct MFIFO drop; 25 LDEC jobs, 15 redraws; GPE model refuses SPC/async/blend commands.
- [E9444](../evidence/9444-a6700-m0-cycle11-gpe-draw-spc-first-non-clear-osd-frame.md) cycle 11: opt-in `gpe-draw-spc`; first non-clear content frame (shooting-screen OSD).
- [E9431](../evidence/9431-a6700-qemu-11.1.4-cut-over-verification-ladder-identity-until-stop-cp-and-cosim-pair.md) tooling: QEMU 11.1.4 cut-over readiness: items 1-3 PASS (AP ladder after one rebuild, `--until` stop, CP config E), item 4 PARTIAL (co-sim pair identical at epoch 6000, CP icount +4 at epochs 5052/5053); non-canonical ladder rule; default `QBIN` not flipped.
- [E9437](../evidence/9437-a6700-m6b-cp-option-install-and-lif-servers-never-start-backup-map-a-gates.md) M6b: OptionInstall and LIF server tasks never start; LIF gated by Backup `0x01250003` (map B only).
- [E9438](../evidence/9438-a6700-m6c-map-a-overlay-co-sim-lif-start-crashes-the-cp-adam-g8-served-phase-task-stuck-in-0x546168.md) M6c: map-A overlay starts LIF and the CP takes an exception; Adam-only overlay serves G2..G8 in co-sim, adam-stub REFUSE at epoch 7238 (step attribution corrected by E9439).
- [E9439](../evidence/9439-a6700-m6d-m6e-boot-phase-task-fatal-on-backup-group-0x29a-then-touch-panel-type-missing-from-map-a.md) M6d/M6e: boot phase task fatal on the 20 Backup group-`0x29A` ids; next CP exception after the touch-panel type item `0x01010002` is missing from map A.
- Research (not evidence): [PUBLIC_SOURCES_SURVEY.md](PUBLIC_SOURCES_SURVEY.md) (section 7: PCB SY-1131 photos), [R1](research/R1-soc-and-cp-identity.md) SoC/CP/Adam identity, [R2](research/R2-memory-and-flash.md) memory and flash, [R3](research/R3-aux-controllers.md) aux controllers, [R4](research/R4-module-inventory.md) AP blocks and modules (section 9 addendum), [R5](research/R5-ldec-and-missing-modules.md) LDEC and the 9 modules.
