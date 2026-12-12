# ILCE-6700 simulator milestones (consolidated 2026-12-03, through E9553)

What the `sony-a6700` / `sony-a6700-cp` QEMU simulator has achieved so far, newest first inside each track, each with its
evidence and, where a firmware-rendered image exists, the image. Everything here is an offline QEMU contract with opt-in
models, **not** firmware compatibility and not a statement about the camera. Labels: [O] observed, [I] inference,
[A] assumption. PROBE = a labelled stand-in, not a device model. The hub with all stop points and corrections is
[FINDINGS.md](FINDINGS.md); the next step is in [NEXT_SESSION.md](NEXT_SESSION.md). Dates are the dates of the records.

## Images (firmware-rendered, from real runs; none is a mock-up)

All frames are 640x480 RGBA4444 OSD layers (alpha is transparent where the OSD draws nothing, so a viewer may show them on
black or white), drawn by the unmodified appFw/libgpe GPE commands through the `gpe-draw-spc` model, captured by the log-only
`display-scanout` tap and converted with `tools.research.a6700_scanout` / `a6700_fbdump`. The UI language is German because
that is the firmware's default. The CP replies in these AP-only runs are stand-ins (PROBE), and the blend byte order is [A].

| Image (tracked) | Run, evidence | What it shows | SHA-256 |
| --- | --- | --- | --- |
| ![First firmware-rendered OSD content frame](images/e9444-zs11-r1-draw046-shooting-osd.png) `images/e9444-zs11-r1-draw046-shooting-osd.png` | run `zs11-r1`, binary `bins/g24-05768c7b`, ladder `ap-g24`, draw #46; [E9444](../evidence/9444-a6700-m0-cycle11-gpe-draw-spc-first-non-clear-osd-frame.md) | the shooting-screen OSD ("NO CARD RAW H-X.FINE 26M 4:2:2", AF ON, MECH, icon column) drawn from 25 LDEC-decoded images; first non-clear content frame | `b5f4ce91...bc15` |
| ![NTSC notice dialog](images/e9445-zs12-r1-draw059-ntsc-notice-dialog.png) `images/e9445-zs12-r1-draw059-ntsc-notice-dialog.png` | run `zs12-r1`, draw #59 (draw #110's window hash is identical); [E9445](../evidence/9445-a6700-m0-cycle12-decoded-blend-glyphs-presented-osd-buffer.md) | the presented OSD buffer: the NTSC notice dialog ("Läuft in NTSC.", `dlg_etc019`) after 110 draws with 0 refused GPE commands | `c0eb5736...98b9` |
| ![Shooting OSD after MENU and PLAY](images/e9452-menu3-r1-draw1805-shooting-osd-after-menu-and-play.png) `images/e9452-menu3-r1-draw1805-shooting-osd-after-menu-and-play.png` | run `menu3-r1`, binary `bins/g32-77d623be`, ladder `ap-g32`, OSD buffer B draw #1805 (frame 1765 of 1,766 draws); [E9452](../evidence/9452-a6700-m0-input-gpe-spc-texture-wrap-main-menu-navigated-across-pages-menu-back-and-play-no-card-screen.md) | the shooting OSD (RAW, H-X.FINE, 26M, 4:2:2, AF-C, grid) after the key script opened the MENU, navigated it, closed it, entered and left PLAY | `12b6975f...6098` |

Not tracked (no image exists in the repository or artifacts): the main-MENU frames of E9452 (pages 35..42/56), the "85 shots"
card frame of E9462 and the NTSC-dismissed frames of E9450 were saved only as PNGs in an earlier session scratchpad
(`g14/`, named in the records); the scanout directories of those runs hold only the first draws (frame cap). The raw
scanout frames of the E9444/E9445/E9452 runs are git-ignored under `artifacts/a6700-boot/<run>/scanout/`; the three PNGs
above are byte copies. **No co-sim frame exists yet:** E9551 observed an OSD present in co-sim (gate `OSD_PRESENT`, swap 1,
640x480) but did not dump it; see "Next frame" at the end.

## Milestones

### Co-simulation (real CP firmware + AP firmware, two QEMU processes, lockstep)

| Date | Milestone | Evidence |
| --- | --- | --- |
| 2026-12-12 | **First OSD post and GO in the co-sim cold path with both real firmwares; no frame captured yet.** The default-on `cp-vout-ready` (video output units `0xF1246000`/`0xF1247000`, `+0x010` bit 0) lets EVF channel 2 reach state 4; the AP `vdf_set_panel_out` executes, `SetOsdLayout` is accepted, the OSD builder runs x2, then the OSD post `0xBA525A` x1 (about epoch 35320) and the GO `0xB44A36` x1 (about 35353), both 0 before (cold run `gate-e9883-cold`, 60000 epochs, binary `e9883-vout-ready-c5911a99`, pinned rung `e9883c-e32000`). The lineage includes the opt-in `cp-sio-xfer` and `cp-sio-peer-bonobo`: the default path does not reach it. The run had no scanout counter and the AP never calls `vdf_update_yuv`, so no draw is shown (F31-H38) | [E9883](../evidence/9883-a6700-cp-video-output-units-0xf1246000-7000-poll-a-ready-bit-cp-vout-ready-lets-the-first-osd-post-and-go-run.md) |
| 2026-12-03 | **The AP leaves `init_hdmi`, reaches the first screen request, the boot presenter, the redraw and an OSD present with the real CP.** The opt-in, default-off `cp-mtg-recv-tick` raises CP INTID `0xFB` (the MTG RECV sync tick) from the guest-written period register `0xF5410A30`; ADF mode becomes 2, the parked HDMI-format frame drains and the CP replies. Preceded by the static chain E9516 (blocked step is `init_hdmi`), E9518 (frame parked in ADF mode 0; E9517 router hypothesis refuted), E9519/E9550 (tick source and its corrected name). Open boundary: the AP UI thread then stalls in `scr0039_boot_controller::process_power_on` for event `0x01000081` (E9552, E9553); the Icdt q=5 refusal is a side effect | [E9516](../evidence/9516-a6700-cosim-init-hdmi-adf-set-hdmi-format-0x032f-reply-never-arrives.md), [E9518](../evidence/9518-a6700-cosim-hdmi-adf-request-framed-kind-1-queued-by-adf-not-ready-mode-0-no-source-router-drop-readiness-callbacks-never-fire.md), [E9519](../evidence/9519-a6700-cosim-adf-readiness-callbacks-wait-for-sys-event-class-5-tick-from-unmodelled-intid-0xfb-audioip-and-avio-chains-decoded.md), [E9550](../evidence/9550-a6700-cp-intid-0xfb-is-mtg-recv-sync-not-zpd-general-class-5-tick-contract-proposal.md), [E9551](../evidence/9551-a6700-cosim-mtg-recv-tick-model-unblocks-adf-mode-2-hdmi-parked-frame-drains-and-ap-leaves-init-hdmi-next-boundary-icdt-pcidma-q5-refused.md), [E9552](../evidence/9552-a6700-cosim-icdt-q5-refusal-is-a-side-effect-ap-ui-main-thread-stalls-inside-presenter-process-event-on-type-3-event-0x01000081-not-on-the-present-semaphore.md), [E9553](../evidence/9553-a6700-cosim-ap-ui-thread-stall-is-the-process-event-std-function-handler-scr0039-boot-controller-process-power-on-for-type-3-event-0x01000081-not-model-future-wait-last-ungated-wait-open.md) |
| 2026-12-02 | **Real CP capsrv and `mpr::Init` pass in co-sim** ([A] map-A overlay = the camera's own map-B value `0x8_09000000` for Backup item `0x00FA006C`): the 4 KiB op-1 reply reaches the AP, `mpr::Init` completes its capidtbl/memory/dbg steps, no CP exception in 60 s (matched by an observer-free run). Chain: E9465 (pull split) -> E9507 (`cp-gpe=sync`; NULL store on the previous [A] value; `tsk_final` is the shutdown finalizer) -> E9513 | [E9465](../evidence/9465-a6700-cosim-capidtbl-op1-4kib-pull-split-cp-capidtbl-server-task-never-started-tsk-final-gate.md), [E9507](../evidence/9507-a6700-cosim-tsk-final-is-the-cp-shutdown-finalizer-capidtbl-server-null-store-on-backup-item-0xfa006c.md), [E9513](../evidence/9513-a6700-backup-item-0xfa006c-is-the-cp-capidtbl-base-map-b-0x8-09000000-passes-capsrv-and-mpr-init.md) |
| 2026-12-02 | The real CP answers the AP's request A (`+4 = 3`), request B and cmd 4 (`{4, 0}` x2) with [A] map-A overlays; all 55 AP request bodies reach the CP (pull model) | [E9424](../evidence/9424-a6700-m6a-cp-peer-pull-all-55-ap-request-bodies-reach-the-cp-no-reply-to-option-install-or-lens-bl.md), [E9446](../evidence/9446-a6700-m6f-m6i-request-a-and-cmd-4-answered-by-the-real-cp-lif-needs-lens-data-area-and-blob-0x01250005.md) |
| 2026-12-02 | **M5 link transport closed:** pull + defer + CP bell-out + latch carry the AP to ring head 35 with 46 pulls, 0 Oops, 0 REFUSE, to 40 s | [E9412](../evidence/9412-a6700-m5e-cp-link-bell-latch-implemented-combined-m5-m0-cosim-ap-consumes-cp-bells-to-head-35-no-oops-frame-loop-stalls-at-g1-real-cp.md) |
| 2026-12-02 | Co-sim pair snapshots (M7): AP+CP saved at a quiescent lockstep boundary; the loaded pair is identical to the cold run at epoch 6000, about 102 s wall saved per run. Rolling pair rungs (`--pair-save-every`) and a recorded identity rebind for rebuilt binaries came with E9517/E9551 | [E9413](../evidence/9413-a6700-cosim-pair-snapshot-quiescent-lockstep-boundary-save-load-identical-to-epoch-6000.md), [E9517](../evidence/9517-a6700-cosim-hdmi-adf-out-message-received-by-agent-0x9058003f-and-dropped-by-source-router-0x1943f0-aa32-register-view-and-rolling-pair-rungs.md), E9551 |

### CP machine standalone (real AArch64 EL3 loader + CP firmware)

| Date | Milestone | Evidence |
| --- | --- | --- |
| 2026-12-02 | **CP Adam boot gates G2..G7 pass and the CP waits at G8** (LoadFile of `/system/adam_app.bin`, `0x62BE40`) with `cp-dma330`, `adam-stub` and the rebuilt Backup (map A, [A]); also under `-icount` with `--rr-slice-ns 1000000` (E9432). Note: G8 is reached, not passed; the AP file service that answers LoadFile does not exist in co-sim yet | [E9428](../evidence/9428-a6700-adam-stub-dma330-backup-overlay-cp-reaches-g8-loadfile-wait.md), E9432 |
| 2026-12-02 | `cp-gpe=fifo` / `cp-gpe=sync` end the CP GPE hot loop and complete GPE init on both units; the CP idles with no GPE waiter | E9502, E9503 |
| 2026-12-03 | CP static census (E9520-E9526): 40.90 % overall after round 5 (partial); verified register/function-level contracts and 19 declared P0 items for the simulator; the ADF readiness chain and the INTID `0xFB` correction came out of it | [E9520](../evidence/9520-a6700-cp-static-census-tooling-ghidra-extents-sweep-table-indirect-pages-and-fixed-denominators.md), [E9525](../evidence/9525-a6700-cp-static-census-round-4-haiku-page-families-adf-p0-overrides-and-verified-failure-patterns.md), [E9526](../evidence/9526-a6700-cp-static-census-round-5-partial-haiku-register-function-level-icdt-cp-side-gate-list-and-resume-list.md) |

### AP-only (CP replaced by labelled stand-ins: PROBE, not fidelity claims)

| Date | Milestone | Image / evidence |
| --- | --- | --- |
| 2026-12-02 | **MENU navigation and PLAY:** the front-key service `0x90280132` (AP->CP sync query) with the `cp-front-key` stand-in and a hash-pinned key overlay: the main MENU opens, 7 pages (35..42/56) are navigated, MENU closes, PLAY shows the no-card screen; 1,766 draws, 0 refused | `images/e9452-...png` above; [E9451](../evidence/9451-a6700-m0-input-front-key-0x90280132-sync-query-contract-backup-key-overlay-and-cp-front-key-stand-in-menu-opens-then-a-wrapped-texture-sprite-is-refused.md), [E9452](../evidence/9452-a6700-m0-input-gpe-spc-texture-wrap-main-menu-navigated-across-pages-menu-back-and-play-no-card-screen.md) |
| 2026-12-02 | **Hardware-key input:** opt-in `ap-keys` sets only PBL-ADC result levels and GPIO input lines; `input.ko`'s own scan classifies them; the NTSC dialog is dismissed and the drive-mode menu is navigated (1,078 draws, 0 refused) | [E9448](../evidence/9448-a6700-m0-input-ap-keys-adc-gpio-levels-reach-infrainput-and-the-app-ui-frame-loop-parks-on-the-ninth-osd-present.md), E9449, E9450 |
| 2026-12-02 | **Memory card:** the firmware detects, powers, initialises and mounts a synthetic hash-pinned card (`sd-slot`, `sd-card-detect`, `cp-front-media`, `cp-udate`), recreates its database and shows 85 remaining shots. Playback stops at the missing CP JPEG codec (E9464) | E9461, E9462 (frame not saved in the repository), [E9464](../evidence/9464-a6700-m0-playback-contract-cp-hardware-jpeg-codec-path-decision-co-sim-boundary.md) |
| 2026-12-02 | **Complete OSD:** 110 draws, 0 refused GPE commands, decoded blend and glyph textures, double-buffered OSD A/B (MA units `0x40F`/`0x40E`); the presented buffer is the NTSC notice dialog | `images/e9445-...png`; E9445 |
| 2026-12-02 | **First firmware-rendered OSD content frame** (draw #46): `gpe-draw-spc` executes the frame loop's SPC sprites; 25 LDEC jobs decode (after `pl330-dmaend-flush`) | `images/e9444-...png`; E9444, E9443 |

### Determinism, snapshots, host

| Date | Milestone | Evidence |
| --- | --- | --- |
| 2026-12-02 | **Windows + WSL host:** QEMU 11.1.4 built in WSL Debian reproduces the cold G7 identity (26,920,034,784 ns / icount 13,149,742,544); Ghidra and MCP on Windows; loop fast-forward tooling (`spin_ff`, `loop_watch`) | [E9478](../evidence/9478-a6700-windows-wsl-host-bring-up-cross-host-cold-boot-identity.md), E9490-E9505 |
| 2026-12-02 | **Cold-boot determinism:** the host-timed idle warp moved into the rr thread and the RTC pinned (E9463); the second WSL trajectory is removed by `patch_rr_rcu_det.py` (18 of 18 cold G7 runs, E9498) | E9463, E9493, E9498 |
| 2026-12-02 | **AP snapshot ladder** (`boot-uart`, `appfw-G1`, `first-screen-G7b`): loaded runs reach G7 at the cold guest time and icount; automatic ladder start in `a6700_run` | E9396 |
| 2026-12-03 | Static-analysis speed pass: `a6700_disasm xrefs` fast engine (25-100x), `knowledge_map` listing and cache, strmap/preflight, `cpmap` scan/sweep; Git-vs-Syncthing split for cross-host work | commits `7d6694f4`, `4ed78ee5`, `cfd0eaad`, `43f93b18`, `ff8d2e4a`; [HOST_SWITCHING.md](../HOST_SWITCHING.md) |

## Next frame (not produced; no run was started for this document)

E9551 passed `OSD_PRESENT` (swap 1, 640x480) in co-sim but the run had no scanout tap, and its rungs were deleted (E9553
section 5), so no co-sim frame exists. The next run that touches the frontier should add the log-only tap in the same run
(owner rule: one combined run): `--scanout --scanout-png --scanout-max-frames 256` for `a6700_run`, or for the co-sim AP
machine the options `display-scanout=on,scanout-dir=<new absolute directory>,scanout-max-frames=256`; the summary then
carries the PNG paths. **Caveat [I]:** machine options are part of the AP snapshot identity, so rung `e9553-e29500` (saved
without the tap) will probably refuse the added options; check with `python -m tools.research.a6700_cosim_snapshot compare`
before launching. A no-instruction alternative after loading that rung with `-S` (precedent: E9551 section 3.1): read the
OSD A buffer (MA unit `0x40F`, `0x38fb4100`, 614,400 bytes, [I] from E9445) with HMP `pmemsave` and convert with
`python -m tools.research.a6700_fbdump convert <raw> --format rgba4444 --width 640 --height 480 --stride 640 --out <png>`
(E9445 command). Whether buffer A is already drawn at epoch 29500 is [U].
