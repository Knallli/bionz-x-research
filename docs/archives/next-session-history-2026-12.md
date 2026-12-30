# ILCE-6700 NEXT_SESSION history (through 2026-12-14)

Archived verbatim from `docs/a6700-cp/NEXT_SESSION.md` on 2026-12-14, when that file was cut to a short
handoff. Nothing below was edited. Relative links below are relative to `docs/a6700-cp/` (the file's
original folder), e.g. `FINDINGS.md` means `../a6700-cp/FINDINGS.md` and `../evidence/` means `../evidence/`.
E-, C- and F-ids resolve with `python -m tools.research.knowledge_map query <id>`.

---

# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-13, current through E6700001; sections below the frame-path blocker were consolidated 2026-12-09 through E9635 and extended per round)

**Read first:** [FINDINGS.md](FINDINGS.md) (the always-current hub: platform facts, opt-in table, milestone stop points,
corrections, tooling rules, ranked open questions, E-ID index) and [INVENTORY.md](INVENTORY.md) (hardware/module table with
emulator status). This file is only the handoff: where each track stops, what is pending, and the exact next steps.
Evidence labels: [O] observed, [I] inference, [A] assumption, [U] unknown. [README.md](README.md) indexes the older CP reports.

**Repository split (2026-12-09):** the machine sources, QEMU patches, plugins and panel now live in the sibling clone
`../emulators` (`AlphaPrism-dev/emulators`, same `emulators/qemu-a6700/` paths); this repository keeps runners, tests, records
and maps. Edit emulator code only there, and split spanning work into two linked pull requests:
[A6700_SESSION_SETUP.md section 0](../A6700_SESSION_SETUP.md#0-repository-layout-split-of-2026-12-09).

Strategy: two-process AP+CP co-sim with the critical path M0..M9 (FINDINGS section (c)). Progress metric: the M0 gate list and
the scanout draw count, not the ring head.

## Current state (set 2026-12-13, E6700001; read this before the sections below)

**Live CP session, 2026-12-13 (offline analysis, no co-sim run).** The live camera's CP was read through the AP's
PCIe window. Facts: [FINDINGS.md, live section](FINDINGS.md#live-cp-state-2026-12-13-wifi-shell-session). Handoff points:
(1) the CP's stamp and FIFO producer chain stopped between snapshots s2 and s9 while the clock kept running; the cause
is open. (2) CP DRAM's first GiB is readable and the 256 MiB model is too small; the extent above 1 GiB is open.
(3) The endpoint's real BAR2 and link values differ from the model. (4) The CP debug shell never starts on this
camera (`console_enable=N`). Corrections are in [FINDINGS (d)](FINDINGS.md#d-corrections-and-retractions).

**Milestone: the first co-sim frame.** Resume run `gate-e670001-h38-resume-r2` (rung `e9883c-e32000`,
binary `e9883-vout-ready-c5911a99`, preset `e9883-head`, scanout tap via `--ap-opt`, epoch 60000) shows
**25 non-clear firmware draws on two OSD surfaces** (guest 36.378-36.448 s) after the single OSD post
`0xBA525A` x1 and GO `0xB44A36` x1, each with a pixel capture and sha256 (E6700001, C6700001). Both real
firmwares are on the default path. F31-H38's "no scanout draw is shown" is refuted; the single post
produces a frame [I]. The AP `sequence_display_setup::run()` completes for object `0x10c1780` on the
mode-0 property-update path (`[this+0x1d0]=0`); `set_lcd_brightness` and `vdf_update_yuv` stay 0.

**Open (F31-H38 continued):** name the sequence after `sequence_display_setup` and what the AP waits
for after the GO; trace the GPE-command issuer to decide whether the draws are the AP UI stack coming
alive (superseding the F31-H24 blocker below) or a CP-side boot display. **Open (F31-H37):** the 8
`E9883_F481_*` late-dispatch gates fired 94 times this run (records exist; deref values not decoded).
**Tooling:** the scanout tap records guest_time_ns only; add wall_ns per draw. The frame-path blocker
section below is historical (set through E9804, corrections through E9870); the display path has since
progressed via E9879-E9883 (panel-out, cp-vout-ready, first post+GO) and E6700001 (first draws).

## CP boot track: AP<->CP SPI0 link (set 2026-12-13, E6700002 to E6700011)

Separate from the frame path above: the co-sim still preloads the CP; this track is about booting the CP the way the
camera does.

- **E6700002 (2026-12-13):** with the opt-in `cp-bootrom` (A7IV Cetus ROM [W]) and `cp-ospi-nor`, the ROM boots the a6700
  `loader_nor` ("NOR Loader Ver.00.68") from a constructed NOR image. Table A stops in `Init SPI` (err -310 = the step's
  own error after the empty-bank pin lookup failed; stream SPI notes) and table B (`LdrBkup 0x51005C = 2`) faults in
  `PCIe 1st` (translation fault before the 36-bit TCR switch). The same change added default-on [W] models (`scu-decode`,
  `tca`, `xreset-req`, `cp-uart`); its "defaults unchanged" was wrong (correction in the record). Owner decision
  2026-12-13: they stay default-on, as a recorded exception (`docs/RELATED_REPOSITORIES.md`).
- **E6700006 (static, stream DOCS) qualifies E6700002's reason:** `loader_nor` takes table B when `0x51005C == 2` **or**
  CP BOOTMODE bit 2 (ROM SPI-monitor strap) is set, so table B is the pushed-over-SPI path, not a NOR cold path; table A
  (NOR cold boot) has `SPI 1st`, the slave of the AP loader's GPIO REQ/ACK "init com" handshake (A7IV AP loader decode,
  [W]). **E6700007 (stream DECRYPT)** adds a6700 facts: stock Backup `0x4B0003 = 2` (`MP_EMMC_CP_NONE`), `nor_ldr.img` in
  `nflasha8`, updater `spicom.elf` (ROM-monitor master) and `ud_spicom_boot.elf` (AP SCU `+0xF1C`/`+0xF20` writer).
  Reading [I]: the a6700 CP is pushed by the AP through the ROM monitor at every cold boot and then runs table B.
- **Frontier (not yet a frontier file): booting both chips the camera's way. Boundaries of 2026-12-13** (all
  opt-in; machine code on the `ilce7m4re/{spi,boot,fix,webui}` worktree branches, **integration into the `emulators`
  checkout pending**):
  - *Integration update 2026-12-13:* FIX/WEBUI/SPI/BOOT (E6700003, E6700004, E6700005, E6700008) are merged into the
    emulators working tree (uncommitted), `merge_report.md`: build `merged` (sha256 `513cd932…95de2`), all controls
    reproduced (mg-ctl 145,058,138; mg-fix 11,356,163,527; mg-cpctl; mg-wu; mg-spi2; mg-rom11; mg-xts2). MIRA and DARWIN
    (E6700010, E6700011; branches `ilce7m4re/{mira,darwin}`): integration pending (MERGE2).
  - *Update 2026-12-13:* MIRA and DARWIN are merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge2_report.md`, build `254fe841…3ada`; runs m2-ctl 145,058,138; m2-rom11 = mg-rom11; m2-w-raw; m2-c-plain/m2-c-raw; m2-dw; m2-dw-raw (encrypted boot0 + SPAcc + Darwin reach Wake DDR).
  - **Frontier update 2026-12-13 (E6700010, E6700011): both tracks now converge on the DDR controller/PHY contract.**
    - **AP ROM boot (E6700011):** with the opt-in `darwin-link` and the Darwin machine `sony-a6700-darwin` running the
      unmodified `darwin_core.bin`, the loader gets one real Darwin status frame (command 0x10, valid CRC), **passes
      `DwnCom:InitCom` and `Setup PCIe`, and stops in step 8 "Wake DDR"** polling the unmodelled DDR PHY status
      `0xF105E400`, then `0xF105F400` (run `dw-rom2`; core 0 `0xFE042508`). With `darwin-link` unset the AP is unchanged
      (`dw-ctl2` 145,058,138; `dw-rom3` = `mg-rom11`).
    - **CP SPI push (E6700003, unchanged):** stops before DDR too, at the eFuse block `0xF13B8000`, after which the pushed
      code programs the DDR controller/PHY `0xF105E000..0xF1061FFF`.
    - **Raw boot0 (E6700010):** the encrypted live boot0 now boots through the Mira ROM [W] without the plaintext fixture:
      warm path via the SPAcc job engine (`spacc-engine`, 368 AES-256-XTS jobs, key fingerprint = offline), cold path via
      the eMMC boot operation (`emmc-boot-op`, core patch `patch_sd_boot_op.py`); both reach the same loader stop as the
      fixture. `emmc-rom-sleep` replaces the Standby stand-in with real Sleep.
    - **ROM UART boot mode (E6700010):** `ap-uart-boot` with upstream `push_payload.py` unchanged delivers the upstream
      fastboot payload (76 records); the ROM starts it at `0xFE020000`. The fastboot session over the DWC3 host socket gets
      no reply [U] (unresolved).
    - The bullets below are the state before this update; they are kept as written.
  - **AP ROM boot (E6700004):** `ap-rom-boot` + `emmc-rom-warm` with the A7IV Mira ROM [W] and the live a6700 boot0
    (E6700009, converted offline to a plaintext-marker boot0 [A] with `tools/native/a6700-ap-boot`) start **eMMC Loader
    Ver.00.76**, which runs GPIO/eMMC/SPI0 init and **stops with -305 at step `DwnCom:InitCom`**: its Darwin state read
    (`0xFE053A78`) over **AP SIO ch0 `0xF1005000`** gets all-zero data because Darwin is not modelled. Wake DDR and the
    SPI CP push are never reached. The raw (encrypted) boot0 stops earlier, in the ROM: the SPAcc probe fails on the warm
    path, and the eMMC boot operation (CMD0 `0xFFFFFFFA`) gets no data on the cold path.
  - **CP SPI push (E6700003):** with the opt-in slave PL022 (`cp-spi0-slave`, `cp-spi0-link`) and the host harness
    `tools.research.a6700_spi0_link` as the AP, the A7IV Cetus ROM [W] enters its SPI monitor and takes the a6700 spicom
    sequence (`nor_ldr.img` at `0xFE040000`, `loader_spi.bin` at `0xFE049000`, ENTRY); the pushed DGU code **stops
    fail-closed at the eFuse block `0xF13B8000`** (`UNMAPPED read 0xF13B8003`; read-only `EFUSE_CHIPID`/`EFUSE_TYPEID`
    inputs, 7 reads, no writes), and the next records program the **DDR controller/PHY `0xF105E000..0xF1061FFF`**. No model
    added (owner decision: model eFuse + DDR fail-closed together, or keep DGU behind a stand-in).
  - **SPI 1st (E6700003):** the 0xC0-byte command-1 layout is decoded from the a6700 AP loader, but its runtime fields
    (9 AP globals, the date word, 0x80 bytes of PMIC/Darwin register data) are [U]; the harness refuses to invent them.
    An emulated AP loader that gets past `DwnCom:InitCom` would produce them without a capture.
  - E6700002's `-310` is the `Init SPI` step's own error (empty pin bank), not a REQ timeout (`-407`); with the map-B pin
    ids `loader_nor` programs the slave as decoded (CPSR 6, CR0 `0x01CF`, CR1 4/6).
  - Controls: with every new option off the AP `boot-uart` icount stays 145,058,138 (E6700003, E6700004, E6700008) and
    the default G1 head and CP stop are unchanged (E6700005, which also added the `=off` controls `timer-count-reset`,
    `usbphy-sram-bypass`, `cp-scu-straps`).
- **Next (update 2026-12-13, after E6700010/E6700011):** (1) the DDR controller/PHY contract `0xF105E000..0xF1061FFF`,
  shared by both tracks (AP "Wake DDR" polls `0xF105E400`/`0xF105F400`; CP after eFuse `0xF13B8000`), derived from the AP
  loader's Wake DDR step and the CP DDR records, fail-closed, no invented training results; the CP eFuse model goes with it
  (owner decision of E6700003 still applies); (2) then the AP loader's own SPI0 push to the CP (replacing the host harness);
  (3) the fastboot DWC3 session: one read of DCTL/DEVTEN/GEVNTADR with the payload in `dwc3_event_poll` (E6700010). Items
  (1) and (2) of the list below are done (E6700011, E6700010).
- **Next (scheduled by the coordinator, as written before E6700010/E6700011):** (1) a Darwin model on AP SIO ch0 (contract: E6700006 section 4, the
  `darwin_core.bin` frame format and commands; target: past -305 in `DwnCom:InitCom`); (2) a Mira serial-bootrom backdoor
  emulation, a SPAcc decrypt (DDT job) engine and the eMMC boot operation, so the raw a6700 boot0 boots without the
  plaintext fixture; then Wake DDR and the AP loader's own SPI0 push to the CP (replacing the host harness), and the
  eFuse/DDR contract on the CP side.
- **Open:** (1) does `PCIe 1st` also fault on the real pushed path (whole `nor_ldr.img` staged at `0xFE040000`)? (2) does
  the AP loader's `SPI 1st` run on the push path (CP table B has no SPI step)? (3) which Backup map the AP loader selects
  and the a6700 AP strap value [U] (E6700004). (4) SIO bit 29: self-clearing [W] versus the `cp-sio-xfer` latch [A]
  (E6700006 section 5); the Darwin model must pick one. (5) where `loader_nor` logs (all CP UART files empty).
- **Tooling of the round:** per-run web UI and live keys (E6700008, setup section 3.8), SPI0 link harness (setup
  section 3.6), ROM-boot inputs (setup section 3.7), ROM UART boot / SPAcc engine / eMMC boot operation and the push venv
  `artifacts/toolchains/push-venv` (E6700010, setup section 3.9), Darwin machine and link (E6700011, setup section 3.10).

## Frame-path blocker (historical; set 2026-12-11 through E9804, corrections through E9870)

**Blocker:** the co-sim AP UI stack is idle at the `/ #` prompt, so nothing ever delivers to the CP display
update-request queue `0x902804B7` (row F31-H24; E9800 to E9802: no repository input constructs a send to
it [O-neg, static]). Without that delivery the receiver `Display_Update_Req_Poll 0x731962` never sets the
wake gates `0x1A17846/47`, the wake producer `0x73218C` stays gated, and the board daemon chain of F31-H23
(E9782 to E9792) does not advance. This is the frame path, not a side frontier: there is still no co-sim
frame, only AP-only OSD frames. **[E9836 correction: the "idle at the / # prompt" premise is
outdated - with the E9448 ap-keys schedule the co-sim UI navigates (26/26 events, LEFT@48000 opens
scr7036_0009), yet nothing still posts to 0x902804B7 and the CP display-service executor never
starts (all four E9804 gates HIT=0 over 130000 epochs, including the periodic monitor task); see the
E9836 entry below.]
**[E9837 correction: content presentation does NOT need this chain - with `gpe-draw-spc=on` the
co-sim draws 1637 doorbells and >=1280 real SPC draws (incl. a 640x480 full-screen fill) while all
four gates stay HIT=0; the content-frame path is open via the GPE/CMF route. See the E9837 entry
below.]**
**[E9862 correction (2026-12-12): the display wake chain does not bottom out at an external vcom peer. The id-4 SIO request blocks on semaphore 0x74007F, held from boot by the unfinished first SIO transfer of task 0x9A; the missing piece is the CP SIO controller transfer completion (INTID 444), a hardware model. 0x730BBA is a table-record method reached from display state (3,2), and the firmware re-arms DDB=2 itself (0x731F62). See the E9862 entry below and F31-H28/H31.]**
**[E9870 current state (2026-12-12): with the SIO completion model the cold boot passes the first SIO transfer (INTID 444, semaphore 0x74007F signalled 3 times) and the CP then takes a data abort in Bnb_DwnldReq 0x3E8728 (config key 0xFA0009 outside all four windows of 0xCD0960); the display chain is not judged. Blocker on the cold path: F31-H32; the OSD post gap on the warm path: F31-H33. See the E9865-E9870 entries below.]**

**E9820 update (item 12):** the AP-command wake path is now CLOSED as one-shot per display state - the
wake-slot handler `0x731F68` advances the descriptor index DDB 2->3 at `0x731F7A`, so CA id-1 after the
first wake is unsupported (default handler `0x730D80`); a second id-1 wake is impossible by firmware design.
A CP-internal runtime B7 producer DOES exist (the Board daemon event loop via a resolved queue handle -
E9802 corrected in place), though the per-frame display-update driver is still the vcom peer. The path to
daemon re-dispatch is unchanged: the vcom peer model (default-off, owner decision) or the boundary.

**E9825 update (2026-12-11): the C13/SIO model is INERT for the draw metric; do NOT spend a round on the SIO
wake chain for the co-sim frame.** [O] FINDINGS (c) M0 row: the shooting OSD already draws; PLAYBACK is the
hard boundary ("no OSD draws at all" - the AP has no JPEG decoder, pixels come from the CP hardware JPEG codec,
"the path is M6 co-sim plus a CP JPEG device model"); "the panel image is the av-cam vdt_flow_osd_mix of OSD +
YC plane (VFX), not modelled." [O] INVENTORY: C13 (CP SIO) missing but its own row says "a register model
alone is inert"; A36 (Display output / scan-out VPH/VFXMIX, "first content frame") missing but "model only
after M6 co-sim stops UNMAPPED on 0xF42A...."; there is NO vcom-peer INVENTORY row. [I] The co-sim frame path
is blocked by (1) the absent vcom peer (per-frame display-update driver, E9812; no firmware contract, no
INVENTORY row -> owner fabrication decision) and (2) the unmapped CP scan-out pages (A36, gated on M6). The
SIO id-4 wake-repeat (F31-H31/C13) is downstream of B7 (never posted) and debug-only, so a C13 SIO model
cannot move the co-sim scanout draw count. Next input needed: the owner decision on the vcom peer (model it
default-off with [A] peer behaviour, or accept the boundary), or a directive to build the gated A36 scan-out
model / the inert C13 model anyway.

**E9827 update (2026-12-11, co-sim draw-path probe): the co-sim AP reaches the UI (`rep_shooting`), so the draw gap is the rendering configuration, not the boot; the e9590 rung cannot be reused for the co-sim draw test (resuming it with the rendering opts hangs the AP). a cold boot with the opts also fails to reach the UI (it sticks in a media-path query loop, no rep_shooting and no draws by epoch 50000), so the rendering-opts path is blocked by a co-sim-specific AP boot/execution failure. Details in notes/e9821 sections 13-14.** [O] e9644-m2 (epoch 40000, verdict "reached") ap/uart0.log shows `rep_boot -> rep_shooting`, `scr0132_0001`, BSA_trace - the co-sim AP is past boot and reaches the UI screen phase, correcting any "still booting" reading; its verdict is `peer-stop` at 74.6 s (harness QMP quit, not a crash). [O] its AP machine options had `gpe-execute=on,gpe-draw=on` but NOT `gpe-draw-spc` / `pl330-dmaend-flush` - the two rendering opts the AP-only content-frame runs used (zs11/zs12 110 draws, nav14 1,078, menu3 1,766; g24-opts.txt, E9443/E9444). [I] M9's "same frame with real CP replies (co-sim)" counts the same AP-side GPE draws, so the rendering configuration is a missing piece for the co-sim draw count; the `0x902804B7` vcom-peer path above is the CP display-output layer, a separate concern from the AP-side GPE draw count. [O] probe gate-e9827-draw-c2 loaded the e9590 rung WITH `--ap-opt gpe-draw-spc=on --ap-opt pl330-dmaend-flush=on` (rung load ACCEPTED via layout-compare, both opts confirmed on the AP QEMU command line), the co-sim epoch ran 32900->50000 (129.5 s), but the AP never executed (uart 0 bytes, `gate_reached: none`, no `a6700-gpe0` in device_prefixes, runctl guest_ns only +1.3 ms then silence) while the CP side advanced the epoch alone - resuming a snapshot saved without the rendering opts hangs the AP ~1 epoch after resume. [I] confounder: the probe ran binary `1075b4b1` (mb-03e91ef, preset-native) while e9644-m2 used `acf6d1a6` (e9644) via explicit rebind, so the hang is likely but not proven attributable to the rendering opts alone. **Cold run gate-e9827-draw-cold (cold boot + the rendering opts) DONE - NEGATIVE (notes/e9821 s14): clean epoch 0->50000 (lockstep skew 0, 313 s wall), the AP booted to media detection (`[UDTR_MEDIA] /nondev/rm2`, epoch ~37612) but never reached the UI (`rep_shooting` count 0, uart stuck repeating the `udtr_get_media_path` loop, `device_prefixes a6700-gpe0: 9` - no content draws). The run command was:** `wsl -e bash -lc 'cd /mnt/c/Users/rahns/Dev/AlphaPrism/prism-research && ~/venvs/bionz-x/bin/python -m tools.research.a6700_gate_run --preset e9590-head --cold "co-sim draw probe: rendering opts need a snapshot saved with them; the e9590 rung hangs on resume (notes/e9821 s13)" --cp-backup 6cB --epoch 50000 --name gate-e9827-draw-cold --ap-opt gpe-draw-spc=on --ap-opt pl330-dmaend-flush=on'`; [I] with the probe (s13), both co-sim attempts WITH the rendering opts failed (resume: AP hung; cold: AP stuck in a media-path loop), while e9644-m2 (resume, NO opts) reached rep_shooting and the AP-only draw runs used the same opts fine - the evidence points at the rendering opts breaking the co-sim (real-CP) AP boot; [U] not fully isolated (the probe had a binary confounder). **Next run (optional disambiguation, ~5 min):** the same cold run WITHOUT the rendering opts - `wsl -e bash -lc 'cd /mnt/c/Users/rahns/Dev/AlphaPrism/prism-research && ~/venvs/bionz-x/bin/python -m tools.research.a6700_gate_run --preset e9590-head --cold "disambiguation: cold co-sim WITHOUT rendering opts" --cp-backup 6cB --epoch 50000 --name gate-e9827-draw-noopt'`; if the AP reaches rep_shooting the rendering opts are definitively the cause, if it sticks in the same udtr_get_media_path loop the cold config / co-sim boot is (and the e9590 resume masked it).

**E9828 update (2026-12-11, cold co-sim disambiguation): the rendering opts are REFUTED as the cause of the cold co-sim failure - the no-opts cold config crashes deterministically at link-bridge boundary 29024 during media detection; the cold co-sim media-detection link exchange is the real blocker, and the e9590 resume (a snapshot past media detection) masked it. Details in notes/e9821 section 15, evidence 9828, claim C9434.** [O] `gate-e9827-draw-noopt` (cold, no `--ap-opt`) crashed at boundary 29024 - `timebase: link delivery not acknowledged after 1000 polls: ['ap has 3880 outbound link bytes queued in the machine', 'ap sent 1007 frames, bridge read 1006']` - after the AP reached media detection (`stella`, `udtr_get_media_path` x2, `/nondev/rm2`); the run was additionally degraded ~22x by my own concurrent 4 GB emmc scan starving the bridge. [O] `gate-e9827-draw-noopt2` (clean re-run, no concurrent I/O, healthy 6.21 ms/epoch) crashed at the SAME boundary 29024 with the same signature (3880 B queued, 1237 sent / 1236 read) - **deterministic (2/2), not contention**. [O] `gate-e9827-draw-cold` (with the opts, E9827 s14) passed 29024 and ran to completion at epoch 50000 (peer-stop), but the AP stuck at media detection: exactly 4 `udtr_get_media_path` retries (identical, `/nondev/rm2`) then the uart went silent (line 397 = the last `[UDTR_MEDIA] end`), ap_icount burning ~500K inst/epoch (silent poll-wait), `a6700-gpe0: 9`, no `rep_shooting`. [I] the rendering opts are refuted: the no-opts config fails worse (bridge crash), the with-opts config fails at media detection (stall); the opts only shift WHEN the AP reaches media detection (no-opts ~29024, with-opts ~37612), hence when/whether the bridge check fires. [I] the real cold co-sim blocker is the **media-detection link exchange** (the AP's outbound link frame(s) during media detection are not acknowledged by the bridge / the AP silently waits for a media reply that never arrives). [I] e9644-m2 (resume) reached `rep_shooting` because the snapshot AP was already PAST media detection - the resume masks the cold failure. [U] what the stuck AP outbound frame is; whether the CP media service answers it in the current config (6cB + binary `1075b4b1`); the udtr daemon origin (its strings are not in the raw-searchable AP images; the emmc rootfs is compressed). **Next run (decode the media-detection link exchange; do NOT re-run no-opts - the crash is deterministic):** an offline link-trace query around the stall epoch (needs a run launched with the link trace), or gate the AP-side link send at runtime to identify the udtr daemon, or diff the config against the e9590-era boot that passed media detection; the resume+draw test (resume e9590 no-opts on the current binary, count `a6700-gpe0`) remains the nearest path to an actual co-sim draw count. F31 open rows (H7/H25/H28/H31) are unchanged by this finding.

**E9829 update (2026-12-11, resume-draw run): the e9590 resume hang is attributable to binary `1075b4b1`, NOT the rendering opts - E9827 s13's inference is corrected in place; on the current preset-native build BOTH co-sim paths to the UI are blocked. Details in notes/e9821 section 16, evidence 9829, claim C9435.** [O] `gate-e9829-resume-draw` (`--rung e9590 --cp-backup 6cB --epoch 50000`, **no** `--ap-opt`; exit 0; rung load ACCEPTED via layout-compare on binary `1075b4b1`) ran epoch 32900->50000 in 98.9 s (5.78 ms/epoch, skew 0) but the AP **never executed**: ap/uart0.log = 0 bytes at **both** run paths, `device_prefixes {}` (no `a6700-gpe0`), runctl last AP entry `link-tx` @ +1.3 ms -> silence; the CP advanced the epoch alone. [O] Identical to the probe `gate-e9827-draw-c2` (which hung WITH the opts) - this run hung WITHOUT them. [O] Contrast: e9644-m2 (resume, no opts, binary `acf6d1a6`) reached `rep_shooting`, `a6700-gpe0: 30`. [I] **the hang is caused by binary `1075b4b1`, not the rendering opts** (`1075b4b1`+opts hangs; `1075b4b1`+no-opts hangs; `acf6d1a6`+no-opts works) - the rendering-opts hypothesis for the resume hang is refuted; E9827 s13 is corrected. [I] On the current binary **both** co-sim paths to the UI are blocked (cold: media stall per E9828; resume: binary hang); the only UI-reaching resume is `acf6d1a6`, and even there boot-level draws only (gpe0: 30, no content draws - M9 "Not reached with real CP replies"). **Next run (nearest to a draw - the working resume path with the rendering opts):** rebind to `acf6d1a6` and resume e9590 WITH the rendering opts, count `a6700-gpe0` - `wsl -e bash -lc 'cd /mnt/c/Users/rahns/Dev/AlphaPrism/prism-research && A6700_REBIND_QEMU=acf6d1a6842e2a301ac1a24e8ec7ad688609ed4c2cfdf6c0d7c6e479c5d54919 ~/venvs/bionz-x/bin/python -m tools.research.a6700_gate_run --preset e9590-head --rung e9590 --cp-backup 6cB --epoch 50000 --name gate-e9830-resume-e9644-opts --ap-opt gpe-draw-spc=on --ap-opt pl330-dmaend-flush=on'` (rebind details per e9644-m2: it also accepted the CP runner token `cp-vph-pnl-frame=on`; see ~/a6700-runs/e9644-m2.out - one change per run, so first reproduce e9644-m2 without the opts if the rebind needs the token). Alternative thread: the cold media-detection link exchange (E9828 s15). [U] why `1075b4b1`'s snapshot-resume stalls ~1.3 ms after resume (regression vs `acf6d1a6`, or a rung/binary incompatibility the layout-compare does not catch). F31 open rows (H7/H25/H28/H31) unchanged - this resolves an E9827 [U], not a frontier row.

**E9830 update (2026-12-11, resume+opts draw run): the rendering opts (gpe-draw-spc, pl330-dmaend-flush) BREAK AP guest execution on the co-sim resume path - the "co-sim + rendering opts -> content draws" hypothesis (E9827 s13/s14) is refuted. Details in notes/e9821 section 17, evidence 9830, claim C9436.** [O] `gate-e9830-resume-e9644-opts` (rebind `acf6d1a6`: `A6700_REBIND_QEMU=3387daa2...` = the RUNG's sha as the waive key, plus `QBIN=bins/e9644-acf6d1a6/qemu-system-aarch64` as the target binary - note the E9829 entry's suggested `A6700_REBIND_QEMU=acf6d1a6...` was the wrong mechanism; e9644-m2's CP rebind config; plus `A6700_REBIND_AP_OPTS=gpe-draw-spc=on,pl330-dmaend-flush=on`; `--rung e9590 --cp-backup 6cB --epoch 40000`; `--dry-run` validated first: rung load ACCEPTED via declared-in-spec, `added_ap_opts` applied; exit 0, reached, epoch 32900..40000 in 40.1 s): the AP guest **did not execute** - ap/uart0.log = **0 bytes** at both run paths (e9644-m2: 892 bytes with Linux resume timestamps 32.95 s and screen transitions `scr0039_boot -> rep_boot -> rep_shooting -> scr0132_0001`), `a6700-gpe0` doorbells **0** (e9644-m2: 30), no `rep_shooting`; the machine's link/pciedma still ran to epoch 39349 then `chardev closed` (normal end), epoch rate normal - the CP advanced alone (same signature as the `1075b4b1` hang). [O] The single variable is the AP opts. [O] Full 2x2: `1075b4b1`+opts hangs; `1075b4b1`+no-opts hangs; `acf6d1a6`+opts AP guest does not run (this run); `acf6d1a6`+no-opts AP guest runs (e9644-m2). The only working configuration is `acf6d1a6` + no opts. [I] the rendering opts independently break AP guest execution on resume (demonstrated on `acf6d1a6`, where resume works without them); the opts do not enable content draws, they stop the AP; this refines E9829 (fills its missing `acf6d1a6`+opts cell - E9829's "not the opts" holds only for the `1075b4b1` binary hang). [I] the co-sim draw gap (30 boot-level vs AP-only 110-1766) is not closable via rendering opts on the resume path. **Next run (nearest to a draw, avoiding the opts dead-end):** extend the WORKING resume to a longer window and count draws - reuse gate-e9830's exact rebind (every `QBIN` + `A6700_REBIND_QEMU/CP_ARGS/DROPPED_CP_ARGS/DROPPED_OPTS` value is recorded in `~/a6700-runs/gate-e9830-resume-e9644-opts.runspec.json`), DROP `A6700_REBIND_AP_OPTS`, and set `--epoch 50000 --name gate-e9831-resume-e9644-long`; the question is whether `a6700-gpe0` accumulates past 40000 (window-limited) or stays ~30 (activity-limited). Alternative threads: the cold media-detection link exchange (E9828 s15); the F31-H28 owner decision (frame path). [U] the mechanism by which the opts break resume (gpe-draw-spc vs pl330-dmaend-flush singly or together; crash vs stall vs never-start); whether the 30 GPE draws are window- or activity-limited. F31 open rows (H7/H25/H28/H31) unchanged - this refutes an E9827 hypothesis and refines E9829, not a frontier row.

**E9831 update (2026-12-11, resume-confound isolation): the co-sim resume silence is a LAUNCH-CONFIGURATION CONFOUND, not binary/opts/barrier - E9829's attribution and E9830's 2x2 conclusion are corrected in place; the env-file recipe WITH the plugin set is the working resume path. Details in notes/e9821 sections 18/18.2, evidence 9831, claim C9437.** [O] `gate-e9831-resume-e9644-long` (`acf6d1a6`, no opts, barrier off, epoch 50000) and `gate-e9832-resume-e9644-barrier` (+ `--machine-barrier`, barrier ACTIVE holds=149): both SILENT with the identical signature (`dma_start` pc `0xffffff8008321f04`, vcpu 2, guest_ns 32901314536) as the two `1075b4b1` runs - binary, opts and barrier do not discriminate; all four Dec-11 gate_run resumes share one signature. [O] The pc resolves via `vmlinux-kallsyms.txt` to inside `dma_start` (+0x84); e9644-m2's continuation pc `0xffffff80082f6734` is inside `gpio_set_data_bit`. [O] Same-day Dec-11 COLD runs through the same harness executed the AP (uart ~31 KB) - the silence is resume-specific, not harness/host/date. [O] `e9833-m2-repro` (CURRENT code, env-file path: `e9644-m2.env` with the run names rewritten + `CP_BACKUP=<6cB>` appended; `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9833-repro.env m2-repro 3000 --load-pair e9590 --stop-at-epoch 40000`): exit 0, reached, epoch 40000 - the AP EXECUTED with uart **892 bytes, byte-identical to e9644-m2** (`rep_shooting`, `a6700-gpe0: 30`, bridge 807/807 + 2420/2420, device_prefixes identical minus the barrier device); `machine_barrier: null` - the barrier is exonerated in BOTH directions (works without it; gate-e9832 was silent with it on). [I] The confound is the launch configuration: working = env-file path WITH the plugin set (CP gate-trace mb-03e91ef + 27 gates; AP/CP window-trace); silent = every gate_run resume (no plugins/gates, either barrier state). The AP/CP invocations are otherwise identical; prime suspect = passive TCG plugin overhead shifting the AP/CP interleaving of the +1.3 ms resume link handshake ([U] unproven - the isolation run decides). [I] E9829's "attributable to 1075b4b1" and E9830's "the opts break resume" are REFUTED (corrected in place in the evidence files and claims C9435/C9436); the rendering opts are neither proven nor exonerated for resume, and E9830's refutation of "opts -> content draws" loses its support. [O] Launch frictions (correct tool behavior): without `CP_BACKUP` the env path resolves the NEW default backup `6cB-ms-lg` (`942a3723...`) and the strict pair-identity check refuses vs the rung's `6cB` (`a8736fb2...`) - the explicit backup is mandatory for this rung; a refused launch leaves the runspec file and "run names are used once" forces its removal before a same-name retry. **Next run (nearest to a draw, on the proven recipe):** the 50000 draw test - copy `/home/simon/a6700-runs/e9833-repro.env` with the run names rewritten to `m2-long50k` (keep the plugins + `CP_BACKUP=<6cB>`; ONE change vs the repro: the stop epoch), launch `bash tools/research/a6700_cosim.sh --env-file <new-env> m2-long50k 3000 --load-pair e9590 --stop-at-epoch 50000`; the question: does `a6700-gpe0` accumulate past 40000 (window-limited) or stay 30 (activity-limited)? Then the plugin isolation: the repro env with `GATES=0`, `AP_MORE` emptied and the CP plugin tokens removed, fresh name `m2-noplugin` - silent -> plugin/timing is the discriminator; runs -> the gates or the spec path. Do NOT use gate_run for resume AP-execution questions until the isolation decides (the E9830 entry's suggested `gate-e9831-resume-e9644-long` ran and joined the silent set). Alternative threads: the cold media-detection link exchange (E9828 s15); the F31-H28 owner decision (frame path). F31 open rows (H7/H25/H28/H31) unchanged - this corrects two prior claims, not a frontier row.

**E9832 update (2026-12-11, 50000 draw test): the co-sim resume draws are WINDOW-LIMITED - gpe0 accumulates 30 -> 55 between epoch 40000 and 46306 (the documented [U] is answered), and the extended window blocks at boundary 46307 on the SAME 3880-byte stuck outbound AP->CP frame as the cold media-detection crash (E9828 boundary 29024). Details in notes/e9821 section 19, evidence 9832, claim C9438.** [O] `e9833-m2-long50k` (the E9831 repro env, ONE change `--stop-at-epoch 50000`; bg job-1797023381584): verdict error (exit 2) at boundary 46307, epochs 46306 - but the AP EXECUTED from 32900 to 46306; `a6700-gpe0: 55` (+25 over the 30-at-40000 baseline) -> **window-limited**, the co-sim resume draw count moved past e9644-m2. [O] uart 892 B saturated (UI settled by ~epoch 35000: `BSA_trace`/`BTM_SetTraceLevel`, `Login Failures` table); runctl last AP `link-tx @ guest_ns 41163607238, pc 0xffffff80082f6778` (inside `gpio_set_data_bit`). [O] Crash: `boundary 46307: link delivery not acknowledged after 1000 polls: ap has 3880 outbound link bytes queued, ap sent 3796 frames, bridge read 3795` - the identical 3880-byte stuck frame as the cold 29024 crash (E9828/C9434: 3880 B, ap sent 1007/1237, bridge read 1006/1236). [I] The 3880-byte AP->CP frame is a RECURRING message the bridge/CP never acks under 6cB + acf6d1a6; it blocks BOTH co-sim paths (cold ~29024 media detection, resume ~46307 UI settled) - a single root-cause candidate connecting the two faces of the draw gap. [U] what the frame is; why the CP never acks it (CP media/link reply peer liveness - connects to F31-H28); determinism of the 46307 crash on resume (single observation, not re-run per s5); the run was launched WITHOUT `--trace cp` (no offline CP link trace). **Next run (the new shared blocker):** identify the 3880-byte outbound frame - relaunch the repro window WITH `--trace cp` for an offline link query and/or gate the AP-side link send around the stall epoch; determine CP-side ack liveness (the F31-H28 owner decision). The full 50000 window is blocked until the 46307 frame is resolved; the plugin isolation (`m2-noplugin`, E9831 s18.2 next-run (2)) stays pending as the mechanism question. Draw metric state: co-sim resume gpe0 30 -> 55 (at 46306) - MOVED, window-limited; M9 "content draws with real CP replies" still Not reached. F31 open rows (H7/H25/H28/H31) unchanged - this answers an E9829/E9830 [U] and surfaces a shared blocker, not a frontier row.

**E9833 update (2026-12-11, static identification of the 3880-byte frame): the stuck frame is a 3840-byte bulk AP->CP DRAM-copy burst (+ 40-byte header) whose link-txq backlog - "peer is not taking bytes" - outlives the boundary 1000-poll delivery cap on BOTH paths (cold 29024 + resume 46307): one mechanism. Refines E9828/C9434 (the cold blocker is not media-detection-specific). Details in notes/e9821 section 20, evidence 9833, claim C9439.** [O] Resume receipt (e9833-m2-long50k): at epoch 46306 `link route bank A ... A1 AP send -> CP ring LOW window page 0 slot 53`, then a `WRITE #1408..#1664 to peer: parts 1 bytes 3840` burst (AP PAs 0x3a79a800.., stride 0x3C000), then `peer is not taking bytes: frame buffered (3880 bytes pending, 1 buffered so far)`; the CP side RECEIVED `DRAM-WRITE #384..#576 [PA 0x3a7b9700.. len 3840] (2209280 bytes in total)` (CP DRAM stride 0x3C000 offset 0x1EF00, first bytes zero); the bridge delivered many `WRITE (space CP_DRAM) epoch=46306` before the boundary-46307 watchdog. [O] Cold convergence (gate-e9827-draw-noopt lines 1956-1959): identical `WRITE ... bytes 3840` + `peer is not taking bytes (3880 bytes pending)` + `discarding 3880 backlog`. [O] Code: txq bytes are lag-not-error (F-142), drained via a main-loop POLLOUT watch while paused; `advance()` polls drain->flush->check to MAX_BARRIER_POLLS=1000, no timer wait; `CP_LINK_TXQ_MAX` 8192 (~2 frames), `CP_LINK_MAX_PAYLOAD` 0x1000 (3840 fits). [I] Mechanism: the AP's bulk strided DRAM-copy burst fills the 8 KiB link txq faster than the bridge/peer consumes; the last frame buffers; at the (paused) boundary the 1000-poll delivery check cannot drain the backlog -> watchdog. [U] why the txq does not drain while paused (socket full? POLLOUT not firing on the paused main loop? bridge delivery blocked?) - needs machine-side/runtime investigation; [U] what the 3840-byte copy is / its AP-side sender. **Next run/action (mechanism, in order):** (1) machine-side investigation of the txq POLLOUT drain while paused (emulators `cp_link_txq_drain`, F-142) - does the watch fire on the paused main loop, does the socket become writable for the bridge; (2) identify the AP sender of the 3840-byte strided copy (AP-side link-send trace around the stall epoch, or vmlinux analysis of the `link route bank A` / `A1 AP send` path); (3) only after that, consider harness-side options (MAX_BARRIER_POLLS / boundary tuning) - a widened cap that masks a real delivery deadlock is a weakened guard, not a fix. No new run this round (static + existing receipts). Draw metric unchanged (the 50000 window is still blocked at 46307). F31 open rows (H7/H25/H28/H31) unchanged - this refines E9828/E9832, not a frontier row.

**E9834 update (2026-12-11, static narrowing of the drain path while paused): the only path that can drain the AP link txq backlog during the lockstep-boundary pause is the F-142 POLLOUT watch (`a6700_link_txq_writable`) - the `tx_timer` retry is `QEMU_CLOCK_VIRTUAL` (frozen while paused) and the send-path drain is inert (vCPUs stopped). It empirically does not drain (txq_len constant 3880 over 1000 barrier polls, cold 2/2); the socket is empty/writable at the boundary, so a fired watch's write should succeed. The static read is sound, so resolution needs an instrumented run to separate "watch never fires while paused" from "its write returns <=0". Details: evidence 9833 addendum, notes/e9821 section 21.** [O] AP-side txq is in `sony-a6700.c` (`a6700_link_txq_buf` GByteArray, `A6700_LINK_TXQ_BOUND` 8 MiB L5173; push L14079, drain L14111, writable L14133, watch-arm L14126, tx_timer L14909) - not the CP-side 8192 twin. [I] Neither playbook s2c (missing producer) nor s2d (missing model) applies: the link device + txq are modelled; this is a machine-mechanism/runtime-behaviour question. **Next run/action (instrumented experiment - SUPERSEDED by the E9835 entry below: the answer was the binary lineage, both stalled binaries predate the F-142 fix; no instrumented run needed):** (1) add opt-in env-gated diagnostic logging to the AP-side txq watch/drain path in `sony-a6700.c` (log watch add/fire + drain call + write result n + txq_len); (2) build incrementally (`build_qemu.sh`, PRIVATE_DIR; logging-only -> no snapshot-layout change); (3) run the proven resume recipe (copy `e9833-long50k.env`, QBIN=instrumented binary - rebind makes QBIN free: layout-rebind.json declares fed95516 but the recipe runs acf6d1a6) and reproduce the stall at 46307; read the watch behaviour; (4) fallback: cold gate_run at 29024. Only after the mechanism is understood, consider a fix (machine-side watch fix, or a harness-side boundary drain pump); a widened poll cap that masks a real deadlock is a weakened guard. Draw metric unchanged (the 50000 window is still blocked at 46307).

**E9835 update (2026-12-11, lineage identification + confirmation run): the E9832-E9834 shared blocker IS F-142 - both stalled binaries predate the fix; the existing layout-verified `f142-2c928aee` completes the WHOLE 50000 window (verdict reached, 0/10 checks failed, a 100-frame/147440-byte backlog drains at the boundary); gpe0 55 confirmed as the true full-window high-water. The 46307/29024 barrier failure is resolved for the resume path. Details: notes/e9821 section 22, evidence 9835, claim C9440.** [O] The recipe QBIN acf6d1a6 was frozen Dec 9 20:01 from the e9644 tree (da2db32-dirty): its txq code has NO POLLOUT watch (the drain re-arms only the QEMU_CLOCK_VIRTUAL timer, frozen while paused). b879ffa (20:36, "drain the outbound backlog while paused", E9646/F30-H1) added the watch 35 minutes later and its commit message names this exact failure ("3880 backlog bytes could never drain and the delivery barrier failed closed"). The cold-run binary 1075b4b1 (tree 03e91ef, 18:18) also lacks F-142. [O] `bins/f142-2c928aee` (Dec 9 20:35, tree 29f2326-dirty = cp-vph-pnl-frame + F-142 WIP): tree sources byte-identical to b879ffa; rung e9590 layout identity PASSED (build-f142b.log, verifier db91caf7ecb0fbf5; the first attempt f142-a34c9f2d had LAYOUT DRIFT and was refused); plugin API 7 + identical qemu_plugin_h_sha256 + identical gate-trace plugin sha as e9644. [O] Confirmation run `e9835-m2-f142-50k` (proven env recipe, ONE semantic change = QBIN; rebind accepted "3387daa2.. -> 2c928aee.."): verdict reached (exit 0) epoch 50000, 0 of 10 checks failed; epoch 40703 buffered a 100-frame/147440-byte burst into the txq and the boundary DRAINED it (0 discarding, 0 overflow, 0 "not acknowledged", partial_frame_bytes_at_boundary_max 0); bridge parity exact (tx ap 3920/cp 4604 = rx 4604/3920, bells 1307/1307, peer_pulls 1059/1059); uart 892 B, rep_shooting x2; gpe0 55 = full-window high-water (no further draws burst->50000: the settled UI has no content activity in this window). [I] The window is UNBLOCKED: the remaining draw gap to AP-only (110-1766) is the static UI + the frame-path/vcom-peer question (F31-H28), not the link blocker. M9 "content draws with real CP replies": still Not reached. [O] The burst epoch moved 46306 -> 40703 and the CP burst pattern changed (contiguous 0xF00 vs strided 0x3C000): 29f2326 committed cp-vph-pnl-frame (e9644 carried it WIP) - the f142 run is NOT epoch-comparable to the e9644 run; the E9833 burst-identity [U] is background now. [U] Cold-path confirmation on an F-142 binary (29024 should vanish too; cold has its own E9827 media-detection history - a cold f142 run decides). **NEW WORKING RESUME RECIPE (E9835):** env `/home/simon/a6700-runs/e9835-f142.env` (QBIN=`bins/f142-2c928aee/qemu-system-aarch64`, RUNPFX=e9835, CP_BACKUP=6cB explicit) + `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9835-f142.env m2-f142-50k 3000 --load-pair e9590 --stop-at-epoch 50000`; the old acf6d1a6 recipe stays valid only for stall reproduction. **Next run (cold confirmation):** a cold boot on the f142 binary past epoch 29024 - does cold complete on F-142 and does it reach rep_shooting or hit the E9827 media-detection stall? (gate_run cold path with the f142 QBIN rebind, or a cold variant of the env recipe - check the gate_run QBIN/rebind acceptance first.) F31 open rows (H7/H25/H28/H31) unchanged - this resolves the blocker chain, not a frontier row.

**E9836 update (2026-12-11, ap-keys co-sim run + H25 discriminator): the co-sim UI RESPONDS to hardware keys and navigates (26/26 ap-keys events at their scheduled guest times; LEFT@48000 opens the drive-mode menu scr7036_0009), but the GPE presentation stops at epoch 41349 regardless of input (52 draws, all 35637->41349), the CP display-service executor NEVER STARTS (all four E9804 gates HIT=0 including the PERIODIC monitor task), and the SPC/CME content draw path is config-gated behind the gpe-draw-spc probe (E9444, default off per E9605) that no co-sim recipe ever carried while every AP-only content-draw ladder (g22+ -> zs11/zs12/nav14/menu3, 110-1766 draws) had it on. The H25 "idle UI" premise is corrected; the E9804 AP-side-inactivity attribution is superseded (addendum in the 9804 record). Details: notes/e9821 section 23.1, evidence 9836, claim C9441.** [O] Run `e9836-m2-keys-130k` (proven f142 recipe + `ap-keys-m0.txt` schedule, window 130000): verdict reached, 0/10 checks failed, 664 s wall. Not LDEC (34 atlas jobs done, the last at t=52.58 s DURING navigation - menu content exists; the E9441 PL330 lockup does not occur in co-sim), not osdTrans (zero 0x2001/0x6003 lines), not the link (0/10, doorbells + periodic requests served to the end), zero "SPC command refused" (the path is never evaluated without the probe). The draw lever is NOT the input (55 -> 52: the ENTER@40000 NTSC-dismiss delta [I]). [O] The receipt finally carries an AP trace (`ap/trace` cov.bin 12.7M + edges + irq + dumps; `cp/trace` 107M) - the e9804 prescout "no stored run carries an AP trace" is outdated. [I] The draw gap now has ONE named config difference (gpe-draw-spc) and one CP-side difference (real replies vs stand-ins). **Next run (E9837, the decisive one-token control):** same recipe + `gpe-draw-spc=on` -> do the draws track the key events? Copy `/home/simon/a6700-runs/e9836-keys.env` to `e9837-spc.env`: add `gpe-draw-spc=on` to BOTH `AP_STANDINS` and `A6700_REBIND_AP_OPTS` (comma-separated), set `RUNPFX=e9837`, rename the run-name tokens (`keys-130k` -> `keys-spc-130k`) in the `CP_GATES`/`AP_MORE`/`CP_MORE` lines (gate file: copy `e9836-m2-keys-130k.cp_gates.txt` to `e9837-keys-spc-130k.cp_gates.txt`), copy the env to `/home/simon/a6700-runs/`, then `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9837-spc.env m2-keys-spc-130k 3000 --load-pair e9590 --stop-at-epoch 130000` (dry-run first; delete the dry-run harness dir before the real launch - F-235). If yes: the gap is the SPC config gate -> the default-on-vs-probe model decision follows from the E9444/E9445 decode. If no: the AP trace names the frame-loop wait after 41349. Successor static thread either way: who starts the display-service executor (refs who/tree on the task entries 0x58fd94/0xBFC908).

**E9837 update (2026-12-11, one-token control run): gpe-draw-spc=on MOVES THE CO-SIM DRAW LEVER - 1637 doorbells (vs 52) across every key interval and >=1280 real SPC draws (fill16 640x480 full-screen, fill16-blend, blit16-spc, blit8to16-spc), zero SPC refusals, 0/10 checks, exit 0 - the presentation gap WAS the SPC config gate. The E9804 display-chain gates stay HIT=0 while content presents: the chain is not a precondition for the draws (H25 strengthened, H28 framing changed - content draws no longer wait on the vcom peer). E9830's "opts break resume" is definitively dead. M9 "same frame with real CP replies (co-sim)" reached WITH THE PROBE TOKEN (caveats: probe lineage per E9605, inherited cp-stub=on, pixel-identity unverified). Details: notes/e9837/notes.md, evidence 9837, claim C9442.** [O] Run `e9837-m2-keys-spc-130k` (e9836 recipe + `gpe-draw-spc=on` via AP_STANDINS + A6700_REBIND_AP_OPTS, window 130000): 751.8 s wall; doorbells across every key interval 39999..128299 + 19 post-last-key; bounded draw log #1..#64 then #256/#512/#768/#1024/#1280; uart 11 screens (menu open/exit + NEW exclusionreason_2line x2); LDEC 73 done; ALLOC0/PULL 1068 -> 4825; txq "peer is not taking bytes" 1396 lines absorbed by the F-142 drain (bridge parity kept). Pre-launch code check (notes/e9837): the option is machine-level, not snapshotted, the spc_* fields always exist in A6700Gpe -> layout-neutral for rung e9590 and the option survives the load; the SPC path is a superset of the legacy type-0xE parser. [I] Model decision point: promoting gpe-draw-spc to default-on would override the explicit E9605 owner classification -> owner input; until then the documented recipe carries the opt-in token. **Next run (E9838, pixel verification + the true scanout metric):** e9837-spc.env + `display-scanout=on` (debug token, same waiver channel) in BOTH AP_STANDINS and A6700_REBIND_AP_OPTS -> the scanout raw+JSON frame capture verifies "same frame" against the AP-only M9 frame and gives the true scanout draw count. Steps: copy the env to `/home/simon/a6700-runs/e9838-scanout.env` (RUNPFX=e9838, run-name token -> m2-scanout-130k in the CP_GATES/AP_MORE/CP_MORE lines; gate file copy `e9837-m2-keys-spc-130k.cp_gates.txt` -> `e9838-m2-scanout-130k.cp_gates.txt`), PRE-LAUNCH check that display-scanout adds no snapshotted state (same layout-neutrality question as gpe-draw-spc - the scanout object is created at init from `ms->display_scanout ? &ms->scanout : NULL`, sony-a6700.c:18787), dry-run first (delete the dry-run harness dir, F-235), then `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9838-scanout.env m2-scanout-130k 3000 --load-pair e9590 --stop-at-epoch 130000`.

**E9838 update (2026-12-11, scanout-tap run): the TRUE co-sim scanout draw count is measured — 1452 accepted draws (draw_count 1488, 1648 doorbells) with the pixel content captured and verified. Details: notes/e9838/notes.md, evidence 9838, claim C9443.** [O] Run `e9838-m2-scanout-130k` (E9837 recipe + `display-scanout=on`, `scanout-dir=/home/simon/a6700-runs/e9838-scanout`, `scanout-console=off`; actual env file: `/home/simon/a6700-runs/e9838-scanout.env`): exit 0, 739.3 s wall (no tap penalty vs E9837's 751.8 s), 0/10 checks; `draws.jsonl` 1452 accepted draws into the two latched 640x480 rgba4444 windows (blit16-spc 1068, fill16-blend 204, fill16 160, blit8to16-spc 20; all GPE0), 286 distinct window hashes, 64 raw captures (limit exhausted at epoch 35889 — "later draws are counted but not written", by design E9392/E9451), is_content captures, PNG conversion via the project tool `a6700_fbdump`, colour diversity 87/14 distinct 16-bit colours ([I] a mostly light UI frame with dialog elements, not garbage). Consistency vs E9837: keys 26/26 identical epochs, uart 11 screens same sequence, base gates IDENTICAL, ALLOC0/PULL +4, ZERO E9804 HIT lines (H25 continuity — the chain stays dormant while content presents); deltas: doorbells +11 (+0.67%, not a regex artifact — E9837 strict=loose=1637) and ONE guest `PCIe:STALL:dw_pcie_read` warning at guest 56.83 s (guest continued). [I] Mechanism: the tap's per-draw host readback+sha+file I/O runs at the draw-completion point BEFORE the status bit is raised; with sysv-clock that host latency stretches the virtual-time completion latency -> epoch-level counts jitter ~±1%; with the tap on, the pixel-level metric (accepted draws, window hashes) is the stable one. No AP-only scanout reference exists -> M9 pixel identity stays [U]; the co-sim side is now captured. **Next run (E9839, full-window capture coverage):** the same env + `scanout-max-frames=512` (cap 4096; the default 64 was exhausted at 35889) appended to BOTH AP_STANDINS and A6700_REBIND_AP_OPTS -> raw captures across the whole window (the menu and exclusionreason states become pixel-checkable). Steps: copy the env to `/home/simon/a6700-runs/e9839-scan512.env` (RUNPFX=e9839, run-name token -> m2-scan512-130k in the CP_GATES/AP_MORE/CP_MORE lines; gate file copy `e9838-m2-scanout-130k.cp_gates.txt` -> `e9839-m2-scan512.cp_gates.txt`), pre-create a FRESH `/home/simon/a6700-runs/e9839-scan512` (the machine never creates it; draws.jsonl is an exclusive create), dry-run first (delete the dry-run harness dir, F-235; wsl.exe argument paths need MSYS_NO_PATHCONV=1 or a script file), then `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9839-scan512.env m2-scan512-130k 3000 --load-pair e9590 --stop-at-epoch 130000`. Documented alternatives: the H25 successor static thread (refs who/tree on the task entries 0x58fd94/0xBFC908 — who starts the display-service executor), the AP-only pixel-reference decision (an AP-only run with the same schedule + tap for the M9 identity comparison), and the `gpe-draw-spc` default-on promotion (owner input; E9605 classification).

**E9839 update (2026-12-11, scan512 run + H25 executor-start static): the TRUE co-sim scanout draw census is stable at equal tap volume, and the H25 "executor never starts" reading is CORRECTED — the daemon starts at boot, runs one cycle, then blocks; the wake is blocked upstream by H28+H31. Details: notes/e9839/notes.md, evidence 9839, claims C9444/C9445.** [O] Run `e9839-m2-scan512-130k` (E9838 recipe + `scanout-max-frames=512`): exit 0, 0/10 checks, 857.6 s wall; 512 raw+json captures (surf0 266 / surf1 246, 187 distinct raw_sha256, 314 MB) covering epochs 35663..62408 (cap hit; E9838: 64 frames to 35889) — raw coverage EXTENDED but NOT full-window (later states have per-draw JSON hashes only; full-window RAW would need ~1300 frames at proportional I/O cost; a targeted short-window run is the cheaper tool for one screen); draws.jsonl 1223 accepted (280 distinct hashes; draw_count 1299; doorbells 1426). Consistency: keys 26/26 identical epochs, uart 11 screens same sequence, base gates IDENTICAL, E9804 gates hits=0. Deltas: doorbells -13.5% vs E9838 — [I] the 448 extra raw writes (+275 MB) at the draw-completion point under sysv-clock lockstep steal guest execution (host-I/O contention); **correction: the census is stable at EQUAL capture volume only — cross-run count comparisons require equal `scanout-max-frames`**. [O] STATIC (no run): Board_Daemon_Task = static task-table record 0xE906CC in table 0xE9049C (creator [U], zero indexed references); Board_Monitor_Task = vtable 0xE82790 slot 1 ("service #1 of the daemon state machine", panel updates 0xBFC416/0xBFC4CE — A36-supported, NOT a task); ledger e9789-c1 [O]: the daemon "executed once, one cycle ... then blocked again" in `osal_rcv_msg_tmo 0x559334(0x902804B6, buf, -1)` — the entry-gate HIT=0 of the resume runs is the expected signature of a LIVING blocked task; the wake never arrives because 0x73218C's non-boot callers are the dead vcom receiver 0x730BBA (H28) and the id-1 wake 0x731F68 whose SIO request 0x740017 times out (H31/E9821) — **H25's dormancy collapses into H28+H31; no independent blocker remains**. H25 stays open on its original question (the IPC/UI sender to 0x902804B7, E9791 boundary; E9805/E9806 candidates); in-place addenda in the e9836/e9837 records. **Next run (E9840, the cheap liveness discriminator):** a CP-only COLD gate run with the E9804 gate file — the entry gate alone answers whether Board_Daemon_Task is created at boot in the current firmware lineage ([I] says yes; a cold run makes it [O]). Precedent: `gate-e9821-sio-cold` (CP-side cold, 42000 epochs). Shape: `./venv/Scripts/python.exe -m tools.research.a6700_gate_run --preset e9590-head --cold "H25 liveness: Board_Daemon_Task creation at boot in the current lineage" --cp-backup <6cB> --epoch 42000 --name e9840-cold-daemon --dry-run` (check `--help` for the CP-gates-file argument; E9804 gates from `e9839-m2-scan512-130k.cp_gates.txt`; then without `--dry-run`). Documented alternatives: the AP-only pixel reference for M9 identity (needs a stand-in config design for the AP-only path with the same key schedule) and the `gpe-draw-spc` promotion (owner input).

**E9840 update (2026-12-11, cold liveness discriminator): the E9839 H25 correction is confirmed [O] on the current lineage — the daemon task entry hits exactly once (epoch 339), the single boot message at 331, the monitor never dispatches, and no UI wake request is ever posted. Details: notes/e9840/notes.md, evidence 9840, claim C9446.** [O] Run `gate-e9840-cold-daemon` (`gate_run --preset e9590-head --qbin f142-2c928aee --cp-backup 6cB --cp-opt cp-vph-pnl-frame=on --gates-cp <E9804 four> --cold … --epoch 42000`): exit 0, 0/12 checks, 305.2 s; `gate_run --summarize`: DAEMON_TASK hit=1 @339 (entered exactly once over 42000 epochs = created at boot, one cycle, then blocked forever — a periodic executor would re-enter), WAKE_PRODUCER hit=1 @331 (the boot info message, eight epochs before the daemon entry — the e9789-c1 sequence confirmed), MONITOR_TASK + WAKE_POLL zero (F-005 caveat on the vtable-slot address form noted; the same zeros hold in all resume runs), control 2498 hits (F-041 alive). Cold f142 boot viability resolved [O] (no 29024/46307-class crash). The wake stays blocked upstream by H28+H31 exactly as the E9839 static predicted; the H25 original question (IPC/UI sender to 0x902804B7, E9791 boundary) stays open. F31-H25 row updated (evidence_for += E9840; owner_note + discriminator E9840 done); 9839 record in-place addendum.

**E9841 update (2026-12-11, F31-H31 §2d static discriminator): the CP SIO registration chain is named — `Service_Init_Walk 0x153354` (record-table record 0xE91700 class, SIO service = index 0x92) -> bl 0x1533EA -> `Sio_Service_Register 0xBDC424` -> `Osal_RegSyncMsgQueueCb 0x558884` (receipt-proven, E9822 hit=30) — and both SIO driver tables verify dead across every indexed form. The §2d(e) boundary is recorded; the E9823/E9824 owner gate is unchanged. Details: notes/e9841/notes.md, evidence 9841, claim C9447.** [O] Static search (no run): `Pbl_Sio_Start 0x578C14` exists only at table `0x11A7E2C` slot 0 (= 0x578C15; the disasm matches the ledger contract start-for-start) + slot 1 = 0x00F14A55 is string-like (not a clean function entry — the 'slot 0 of 2' reading is suspect); `Sio_Packet_Send_Wait 0x57A42C` only at `0x11A7EC8`; both tables + region fn 0x11A5C74: 0 direct/tail/movw-movt/ldr/pointer-word references, `reads --offset 0x11A7E2C --width 4` = 0 sites. The E9822 'no direct references' on `0xBDC424` is refined: a direct bl caller exists (fn 0x153354 = sequential service-init walk, indices 0x80, 0x91..0x9c+, SIO = index 0x92; materialized through record-table record 0xE91700, stride-0x14 {ptr|1,-4,1,..} class, cf. daemon task table 0xE9049C; the walker is an unindexed OSAL mechanism [U], execution receipt-proven). Ledger: `Service_Init_Walk 0x153354` added + the 0xBDC424 comment corrected in place, applied live (5.91 s). §2d verdict: the model has NO grounded injection point — the firmware in this image never initializes the driver, and fabricating drain/completion would fabricate protocol traffic (forbidden); the INVENTORY C13 row keeps the E9823 owner decision gate ((a) start debug-only or chain dead, (b) absent-peer handling, (c) data-path/ISR decode). Address discipline verified: ledger/refs/gate addresses are Ghidra addresses (file offset = addr − 0x108000, cp.toml header), passed directly to disasm/read_memory (F-238).

**E9842 update (2026-12-11, F31-H31 timeout-handler decode): the soft/hard sub-question is DECIDED — HARD boundary.** The id-4 display-request path is one-shot per wake event: a send failure posts {0xE, 2, status} via `Error_Msg_Post 0x72FCC8` (bounded FIFO `0xD30F4C`, consumer [U]: 0 read sites) and returns `0xFF` — NO retry, NO re-send; success with non-zero status byte posts {0xF, 2, status} (the 0x20F report) + DDB [0x16EFDDB]=2; clean success frees + DDB=2 only (the wake comes from the completion-callback path, wake slot `0x731F68` -> `0x73218C`, which requires the SIO peer). Single epilogue `0x731E2E` returns 0xFF on every path. Recovery needs a NEW wake event (SIO peer response or UI post to 0x902804B7), both blocked upstream (H28+H31); the receipt backs the no-retry reading (E9822: id-4 send x1 over 12000 epochs, each send blocking ~5000 epochs — a retry loop would produce several). Details: notes/e9842/notes.md, evidence 9842, claim C9448. Ledger: `Error_Msg_Post 0x72FCC8` added; the `0x731D52` comment refined in place. The debug wrapper `0x57A42C` contract is recorded for completeness (timeout constant 5,000,000, completion flag `[0x11A8004]`, always returns 0 — dead path, never runs).

**E9843 update (2026-12-11, the M9 AP-only pixel-identity caveat): the documented reference is STRUCTURALLY UNAVAILABLE — reclassified as a boundary.** The documented E9843 step was "an AP-only run with the same schedule + tap" as the pixel-identity reference. Investigation (receipts: ladder manifests + the run recipes): (1) the only AP ladders are the STALE **def binary** (73c528d7, created 2026-12-02 on macOS), not f142 (2c928aee) — no f142 AP ladder exists anywhere, a fresh ladder build would be required; (2) AP-only relies on `cp-stub=on` + ~30 `cp-*-reply` stand-ins (the E9429 zero-sync probes = fabricated CP replies, probe quality), while co-sim uses the real CP 6cB; (3) the AP-ladder rung `first-screen-G7b` (early boot) and the co-sim pair `e9590` (epochs 35663..130000) are different AP start states -> divergent UI timelines -> per-draw hashes do not align. A strict "co-sim frame == AP-only frame" identity check is **not testable on this harness**; the genuine-OSD question is answered instead by the E9838 pixel census (is_content, 88%/100% nonzero) + the E9445 precedent. The M9 caveat is reclassified from "[U] no reference" to "[boundary] structurally unavailable". Details: notes/e9843/notes.md, evidence 9843, claim C9449.

**E9844 update (2026-12-11, F31-H28 vcom receiver): the E9839 record-table pattern finds NO constructor — the dead-receiver verdict stands.** Per the between-iterations rule (the open row nearest a decisive static result), the E9839 creation pattern (the check that REVIVED the daemon task 0x58FD94 via the record 0xE906CC in table 0xE9049C) was applied to the H28 per-frame vcom receiver 0x730BBA — E9811 had called it dead ("vtable has no constructor, the task table has no vcom entry") but PREDATES the E9839 record-table insight. Result [O, a6700_refs]: 0x730BBA has exactly ONE pointer-word reference — its own vtable slot (0xD324B4, vtable 0xD324B0 slot 1); the vtable 0xD324B0 has NO constructor ("materialized by:" empty); the vtable base 0xD324B0 has zero references in every indexed form. Contrast: the sibling slots 0x73061E/0x73069A carry 18/28 pointer words (0x730BBA is uniquely isolated). This REINFORCES E9811/E9812 ("the receiver is dead in this generation"); the H28 boundary holds, the row stays open on the owner gate (model the vcom peer default-off, or accept the boundary). Per E9837, H28 is NOT a frame-path blocker, so the draw count does not move either way. Details: notes/e9844/notes.md, evidence 9844, claim C9450.

**E9845 update (2026-12-11, the §2d missing-model check on the INVENTORY): no autonomously-buildable model moves the metric — the frontier is blocked on owner decisions.** The between-iterations rule ("a stop with a matching INVENTORY missing row is not a boundary: the next step is the model") requires this check before a handoff. The §2d check over every INVENTORY `missing` row (buildable autonomously AND moves the M0 gate list or the scanout draw count?): **A36** (scan-out — the row that would most directly add draws) is **INERT** ("a scan-out model now is inert" — downstream of the dead vcom-peer trigger H28; the VPH sync side is already modelled via `cp-vph-sync`, the INTID 0xC6/0xC5 IRQ core is a dead path). **C13** (CP SIO, H31's matching row) is **OWNER-GATED** (E9841: no grounded injection point, "a register model alone is inert"; E9842: HARD). A12 (no AP user), C14 (needed only at G8), the rest never-for-M0 / perf-only / no contract; A15/A37 are already probe opt-in. **Finding: the "next step is the model" rule cannot be satisfied autonomously — the C13/A36 models require owner decisions.** This is the playbook's blocked condition. The handoff state (evidence gathered / attempted paths / exact blocker / next input needed) is in evidence 9845 + notes/e9845. Owner decisions needed: (a) SIO peer modeling (H31/C13), (b) vcom peer modeling (H28), (c) the `gpe-draw-spc` default-on promotion (E9605). Documented AUTONOMOUS alternative: a richer `ap-keys` schedule (input authorship — moves the draw count, requires user go-ahead).

**E9846 update (2026-12-12, owner authorization 2026-12-12 — gpe-draw-spc default-on promotion): the promotion is IMPLEMENTED and VERIFIED — the co-sim content draw path is DEFAULT behaviour, moving the draw lever WITHOUT the probe token.** The 2026-12-12 user directive removed all owner gates; the gpe-draw-spc default-on promotion (owner decision (c)) was implemented autonomously. CODE (emulators `sony-a6700.c`): new default-on bit `A6700_DEFON_GPE_DRAW_SPC = 1u << 11`, `A6700_DEFON_DROP(!ms->gpe_draw, gpe_draw_spc, ...)` (the `=off` control is preserved; it drops to inert when `gpe-draw=off`), the setter marks `defon_explicit`, `s->gpe_draw_spc = true` in `instance_init`, the property tag `[stand-in]` -> `[model]`; `a6700_options.json` regenerated (gpe-draw-spc group stand-in -> model); `test_a6700_default_on.py` updated (11/11 OK). LAYOUT-NEUTRAL (a machine-level option, not snapshotted — the `spc_*` fields always exist in `A6700Gpe`), so rung e9590 loads via declared-in-spec; the layout drift is tolerated under the env rebind (`identity_diff` waives the binary change, P-004). VERIFICATION RUN `e9846-m2-spcdefon-130k` (the E9838 recipe with `gpe-draw-spc=on` REMOVED, QBIN `bins/e9846-spcdefon-58e42ff4`, window 130000, tap 64 frames): exit 0, reached, 0/10 checks, 887.3 s; the machine's effective options list `gpe-draw-spc` in `model_on` with NO token. Draw census: **1177 accepted draws** (blit16-spc 776, blit8to16-spc 40, fill16-blend 207, fill16 154; 1133 changed, 103 distinct hashes), **final draw_count 1208**, first/last draw epoch 41293/129515 ms, **1361 CMF doorbells**, 64 raw captures. DECISION RULE MET: the draw metric moves WITHOUT the token (1177/1208/1361 vs the E9836 no-SPC baseline draw_count 0, 52 base doorbells) — the content draw path is default behaviour and no longer rides the E9605 stand-in waiver. -19% CAVEAT [I]: E9846 is ~19% below E9838 (1452/1488/1648, same recipe + token on the OLDER f142-2c928aee); E9846 runs newer main 5a2b564 with more default-on CP frame models — pipeline pacing, not a promotion failure (gpe-draw-spc verifiably on, blit16-spc dominant); the first-draw epoch moved later (41293 vs 35663). The promotion goal is met; the absolute count vs E9838 is a binary-version re-baseline. Details: notes/e9846/notes.md, evidence 9846, claim C9452.

**E9847 update (2026-12-12, owner authorization 2026-12-12 — the richer ap-keys schedule): the densified host-input schedule nearly DOUBLES the co-sim draw census — 2203 accepted draws (vs the E9846 m0 baseline 1177), final draw_count 2266, 2373 CMF doorbells, 619 distinct frame hashes — with NO machine-code change.** Owner decision (d), design in notes/e9846/notes.md §3. SCHEDULE (artifacts/a6700-boot/keys/ap-keys-e9847.txt, git-ignored local fixture): 26 press/release pairs ~3500 ms apart (40000-127800 guest ms, inside the 130000-epoch window), key cycle enter/left/down/up/right/custom, 300 ms press-to-release, MAP-A keys only (front keys MENU/PLAY/POWER excluded — cp-front-key needs cp-peer, mutually exclusive with cp-link, E9806). The run reused the E9846 default-on binary (QBIN bins/e9846-spcdefon-58e42ff4); the lever is purely the richer host-input schedule, which drives more UI state transitions through the GPE draw path than the sparse 13-pair m0 schedule. RUN e9847-m2-keys-130k (the E9838/E9846 recipe, env /home/simon/a6700-runs/e9847-keys.env, window 130000, scanout tap 64 frames, CP_BACKUP 6cB): exit 0, reached (stop-epoch), 130000 epochs, 10/10 checks ok, failures [], 941.8 s wall, AP-to-CP publish 227104 WRITE frames. Like-for-like draw census versus the E9846 m0 baseline (SAME binary, SAME 64-frame tap): accepted draws 1177 -> 2203 (+87%), final draw_count 1208 -> 2266, CMF doorbells 1361 -> 2373, distinct window hashes 103 -> 619, blit16-spc 776 -> 2025 (fill16 107, fill16-blend 59, blit8to16-spc 12), first/last draw epoch 41293/127728 ms. M0 GATE LIST UNCHANGED (kernel-boot reached at guest 38.03 s; next gate shell-up pending) — the lever moved the draw metric, not the gate frontier. VERDICT: the denser varied key schedule converts more host input into UI state transitions and GPE draw work, roughly doubling the accepted-draw census on the identical binary; the draw metric (the progress measure) advances without any machine-code change or probe token. The H25/H28/H31 frontier rows are unchanged (a host-input config round). Details: notes/e9847/notes.md, evidence 9847, claim C9453.

**E9848 update (2026-12-12, owner authorization 2026-12-12 — the CP SIO register window, decision (a)): the `cp-sio-window` model is built default-off (opt-in) and confirmed inert — firmware never touches the window; the E9847 census difference is co-sim host-contention variance, not a model effect.** This round built decision (a) (SIO modeling), NOT the vcom peer (b) that the E9847 next-run block recommended. Deviation rationale: the vcom peer's receiver `0x730BBA` is dead (no constructor/vtable, E9811/E9844), so a vcom-peer model would rest purely on an `[A]` peer-behaviour assumption with no firmware-derivable contract, and that loop already carries three negative stand-in rounds (E9813/E9817/E9821) that playbook §2c forbids repeating; the SIO register window (C13/H31) is instead a concrete firmware-derivable artifact (E9823: base `0xF1005000`, six blocks stride `0x1000`, INTIDs `0x1BC..0x1C1`). CODE (emulators `sony-a6700-cp.c`, +38, committed+pushed first as `c7a7f96`): struct field, getter/setter, property `[model]` default off, gated call-site `cp_create_regs(sysmem, "cp-sio-window", 0xF1005000, 0x6000, false)` + live banner; no GIC wiring; layout-neutral (default-off ⇒ no blob created). `test_a6700_default_on.py` CP_OPT_IN += cp-sio-window (11/11 OK). NO runner code change — activated via the existing `--qemu-arg=-machine --qemu-arg=cp-sio-window=on` pass-through (E9362), the same pattern E9847 used for cp-vph-pnl-frame. Build `bins/e9848-siowin-2680e46a`. RUN `e9848-m2-siowin-130k` (env `e9848-siowin.env` derived from `e9847-keys.env`, SAME `ap-keys-e9847.txt` 26-pair schedule, window 130000, tap 64): exit 0, verdict pass, 10/10 checks ok, 130000 epochs, no UNMAPPED stop, 1278.2 s wall; the banner + `model_on` confirm cp-sio-window on (29 models; E9847's 28, identical otherwise). M0 GATES UNCHANGED (kernel-boot 38.03 s, shell-up pending). DRAW CENSUS: 1558 accepted / 1769 draw_count / 1866 doorbells / 295 distinct hashes vs E9847's 2203/2266/2373/619 (-29%/-22%/-21%/-52%) — co-sim host-contention variance [I], NOT a model effect: the run executed under host contention (wall +36 %, epoch rate halved at times, recovering when parallel host commands stopped), AP→CP publish unchanged (228485 vs 227104), and cp-sio is inert (firmware never touches the window — E9821/E9823/E9825 hits=0). A clean on/off control was NOT run, so the inertness claim rests on the static evidence, not the census. The round's value = the built decision-(a) artifact + confirmed inertness, not metric movement (E9825: a register model alone would be INERT). H31 stays HARD-blocked (peer absent, data-path/ISR `[U]`); H28 vcom peer stays open (§2c). Details: evidence 9848, claim C9454, notes/e9848.

**E9849 update (2026-12-12, H31 SIO data-path static decode): structural `[U]` RESOLVED (register-window map + accessor families + reachability decoded), functional boundary CONFIRMED — the completion peer is external (not firmware-derivable), the driver start is debug-only/dead, so no functional SIO completion model is buildable. All four 2026-12-12 owner first-actions are now addressed or blocked; the frontier is technically blocked for autonomous metric movement (clean-boundary hand-over state, playbook 'When to stop and hand over').** This round discharged the E9823 'next static step' (the register offsets' data-path roles) via a purely static decode (a6700_refs mmio census + who reachability on cpapp-b.bin; no machine code, no run, no fabrication). RESULTS: (1) register-window map decoded — block 0 (0xF1005000) code-referenced offsets +0x0 (16 refs/16 fn)/+0x8/+0x10/+0x100, blocks 1/3/5 +0x4, blocks 2/4 +0x0 (six blocks stride 0x1000; odd singles 0xF10072DC/843, 0xF100A03D/802 unattributed). (2) Two accessor families: pbl_sio_* (0x578900..0x57A620, debug API) + a 0xBDBxxx register-helper family (11-19 instr, no strings). (3) Reachability (a6700_refs who): channel-registration 0xBDC212 is called 12x ALL inside Pbl_Sio_Start 0x578C14; 0xBDBFFA from pbl driver 0x578A04 / ena_int 0x579194 / 0x579A8C / 0xA8BAB0; 0xBDC0DE only from 0x579A8C; fn 0xA8BAB0 (0xA8B..C region, no strings) activity [U] (no trace run), touches plain storage only, does not unblock the wake. (4) The data-path is gated behind driver start (Pbl_Sio_Start / ena_int / channel-registration = debug-only/dead, E9823/E9821) → the structural [U] is resolved but the functional contract is NOT: the completion peer of 0x740017 is EXTERNAL (X2 Bonobo/X1 Darwin, absent from all images, not firmware-derivable); the dispatch peer is CP-local (handler 0x5795C4, active). CONCLUSION: no functional SIO completion model is firmware-derivable; cp-sio-window (E9848) is the maximal buildable artifact; the H31 wake chain stays HARD-blocked (E9842). Details: notes/e9849/notes.md, evidence 9849, claim C9455.

**Hand-over state (2026-12-12, post-E9849): the frontier is technically blocked for autonomous metric movement — every 2026-12-12 owner first-action is addressed or blocked, and the §2d missing-model check (E9845) found no autonomously-buildable model that moves the metric.** (1) SIO peer (H31/C13): E9848 built the register window (inert), E9849 decoded the data-path → functional boundary confirmed (completion peer external, driver start dead). (2) vcom peer (H28): dead receiver 0x730BBA (no constructor/vtable, E9811/E9844), no derivable contract, fabrication forbidden, §2c blocks a fourth stand-in round (E9813/E9817/E9821). (3) gpe-draw-spc default-on: DONE (E9846). (4) richer ap-keys schedule: DONE (E9847, 2203 accepted draws). The progress metric (M0 gate list + scanout draw count) last moved at E9847 (draws 1177→2203); E9848/E9849 were boundary/contract-deepening rounds that deliberately did not move it (E9825: a register model alone is inert; the wake chain is HARD-blocked). NEXT INPUT NEEDED (one of): (a) an owner decision permitting peer-protocol fabrication (currently forbidden by the fabrication limits), (b) new firmware/images containing the SIO peer (Bonobo/Darwin) or the vcom peer, (c) a directive to pursue a documented config lever (a further ap-keys densification — input authorship, moves the draw count, diminishing returns + host-noisy per E9848) or an inert model (A36) despite the boundary. The next agent should start from frontier row F31-H31 (or H28), which names the stuck thing, its address (outbound queue 0x74007F..83 / dead receiver 0x730BBA), and the next input. CITATION COMPLETION (2026-12-12, post-E9849): the formal §2d missing-model citation for the H31 boundary is now recorded in evidence 9849 (four signs with tool output - sign 1 synchronous-send-by-timeout + sign 2 driver-never-runs hold, signs 3/4 do not on the live path; missing-row scrutiny: X2 Bonobo is the matching missing row but its peer protocol is not firmware-derivable, A12/X1/A36/C4 do not apply, C13 register window already built inert per E9848; the §2d(c) three facts; §2c item 1 dispositioned from the E9842 HARD-boundary decode + the three stand-in rounds rather than re-run), and INVENTORY X2 next-action is set to the blocker per §2d(e). This makes the E9849 external-peer conclusion playbook-valid ("a conclusion without that citation is not recorded"); the hand-over state and the next-input options above are unchanged.

**E9850 finding (2026-12-12, metric alignment — an OWNER DECISION is required; NOT taken unilaterally): the M0 gate list is structurally inapplicable to the co-sim and cannot be advanced there by any firmware-derived model or simple config change.** Root cause (definitive; supersedes the earlier "serial-coverage under-count" hypothesis in notes/e9850): the gate table (`tools/research/a6700_gates.py`) was authored for (i) an interactive shell boot and (ii) a stub-CP endpoint-chain bring-up. In the camera-app co-sim NO gate after kernel-boot ever fires — verified over every e9848 run log (`ap/uart0.log`, `ap/run.out.gz`, `ap/model.log.gz`, `harness.log`): `BusyBox v1.34.1`, `PCI host bridge to bus 0000:00`, `PCI bridge to [bus 01-ff]`, `pci 0000:01:00.0`/`pci_ep_cp_probe`, `handshake windows done`, `doorbell toggle`, `pciedma: first copy`, `replied cmd 4` are ALL 0 occurrences (sanity: `open screen:` = 16 in uart0.log, so the grep works). Three independent reasons: (1) shell-up — the camera-app boot produces no BusyBox banner on the captured serial; (2) the PCIe kernel gates — their enumeration messages fall in the un-captured 0–38 s serial window (uart0.log starts at `[ 38.03] FAT-fs`; the AP has no `-append`, the DTB `cxd90057.dtb` has `stdout-path=serial0:460800n8` and no `bootargs`, vmlinux.bin has no embedded `console=`/`init=`); (3) cp-handshake/pcieif-send/dma-copy/cp-reply — stub/link MODEL strings (`sony-a6700.c:11965` handshake, `:13151/14000/15578` first copy, `:11791` replied cmd 4; and the `doorbell toggle` marker is STALE — the model prints `first P18.x doorbell` at `:4298`), which the real-CP-over-cp-link co-sim never prints. kernel-boot fires by design on the first timestamped line (`UART_TS`), so the list parks permanently at shell-up ("no deadline" → running forever). `ap.uart_transfer_fail = 0` rules out a capture bug. **An earlycon re-run is NOT the fix** (it would recover only reason 2; reasons 1 and 3 are independent). **OWNER DECISION needed** (metric semantics — changing it unilaterally would change the goal's own progress metric and brush the "no weakened guards to advance execution" invariant): (a) ADD a co-sim gate track whose markers actually fire in a co-sim run (first `open screen:` transition, `rep_shooting`, cp-link handshake/bell, a real-CP progress string), keeping the existing boot-chain gates for standalone AP runs — recommended if the gate list should stay a co-sim metric; (b) declare the gate list N/A for the co-sim and track progress by the scanout draw census alone (the metric that moves: E9846 1177 → E9847 2203 accepted draws); (c) split reporting (M0 gate list from standalone AP boot runs, co-sim as a draw-count metric). The frontier (F31-H25/H28/H31) and the draw lever are unchanged by this finding. Details: notes/e9850/notes.md.

**E9850 RESOLUTION (2026-12-12, option (a) implemented per the 2026-12-12 owner authorization "no owner gates, everything may be implemented autonomously" + the goal's "config decision that moves the M0 gate list"): the co-sim gate track is built — the M0 gate list is now applicable and advancing in the co-sim.** The E9850 finding above is resolved by option (a) (the recommended one): `tools/research/a6700_gates.py` gains a dedicated co-sim milestone track (`COSIM_GATES`/`cosim_gates()`: kernel-boot, app-first-screen on the first `open screen:` transition, rep-shooting on `open screen:.*rep_shooting`, 60 s deadlines) and `tools/research/a6700_run.py` selects it for `--cp-link` runs (the harness passes `--cp-link` to the AP runner, `a6700_link_harness.py:664`); the boot-chain table is UNCHANGED for standalone AP runs. This is additive metric calibration, NOT a guard weakening (execution + safety limits untouched, no fabricated traffic, the co-sim track fires only on real camera-app serial milestones). VERIFICATION: `tests.test_a6700_gates` 14/14 (3 new CosimGateTrackTests), `test_a6700_gate_run`+`test_a6700_gate_hits` 90 OK, `test_a6700_gate_threads` 8 OK; offline replay of the REAL e9848 `uart0.log` (`notes/e9850/scripts/replay_cosim_gates.py`, 47 lines): the boot-chain track parks at kernel-boot/shell-up ("waiting for shell-up; no deadline") while the co-sim track reaches kernel-boot (38.031902), app-first-screen (38.032040), rep-shooting (38.235939) → "all gates reached". METRIC EFFECT: the M0 gate list now advances in the co-sim (parked-at-kernel-boot → all camera-app boot milestones reached); the scanout draw count is unchanged by this tooling round. Frontier rows F31-H25/H28/H31 unaffected (this is a metric/tooling resolution, not a frontier decision). Details: evidence 9850, claim C9456, notes/e9850/notes.md. **Next step:** the metric is fixed; the frontier (F31-H31/H28) still needs owner input (peer firmware, or an explicit fabrication-limit relaxation) — there is no autonomous frontier lever. An optional confirmation co-sim run would show the new track in `ap/gates.json` end-to-end (e.g. from WSL: `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9848-siowin.env e9850-m2-gatetrack-130k 3000`), but the offline replay on real e9848 data already verifies the gate logic.

**E9851 — ap-keys densification step 2: 45 pairs @ 2000 ms → 2961 accepted draws (+34.4 % over E9847), diminishing per-pair returns (2026-12-12).** The E9848/E9849 hand-over had deferred "further ap-keys densification — diminishing returns + host-noisy" WITHOUT measuring it at a second step. E9851 ran the single-variable densification (45 pairs @ 2000 ms vs E9847's 26 @ ~3500 ms; same key cycle enter/left/down/up/right/custom, 300 ms hold, binary e9846-spcdefon-58e42ff4, rung 3387daa2/e9590, 64-frame tap, window basis 130000 epochs): **2961 accepted draws / 3017 draw_count / 20 AP screen transitions vs E9847's 2203/2266/16 = +758 accepted (+34.4 %).** Densification curve (accepted draws): E9846 m0 13 pairs = 1177 → E9847 26 = 2203 (+87 %) → E9851 45 = 2961 (+34.4 %); draws/pair 90.5 → 84.7 → 65.8 (the measured diminishing returns — the UI saturates at 2000 ms spacing, keys coalesce mid-render). The E9847 "MAP-A ceiling" was a schedule-density artefact, not a hard cap. CAVEAT: the launch OMITTED `--stop-at-epoch 130000` + double-prefixed the run name (DEV_FRICTION F-239/F-240), so the run was killed manually past the window with no harness verdict — but the in-window census is COMPLETE (window filter epoch<=130000: 2961 of 2961 draws; plateau 0 draws after 128500 ms; last draw 128494 ms; 0 PCIeDMAC fails; 64 frame captures), verified by the goal-allowed OFFLINE TRACE QUERY (notes/e9851/scripts/analyze_e9851.py), not a clean stop-epoch verdict. CORRECTED one-line launch (name WITHOUT the RUNPFX prefix, WITH the stop-epoch): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9851-keys.env m2-keys-130k 3000 --stop-at-epoch 130000`. The frontier (F31-H31/H28) still needs owner input (peers absent from all images, fabrication forbidden); the draw lever is the remaining autonomous metric lever, now with a measured density curve. — E9851 close-out (2026-12-12), research repo on main (evidence 9851, claim C9457).

**E9852 — ap-keys densification step 3: 59 pairs @ 1500 ms → 3788 accepted draws (+27.9 % over E9851), per-pair yield flat, receipts closed (2026-12-12).** The density lever was tested below 2000 ms for the first time (single-variable vs E9851: 59 pairs @ 1500 ms over 40000..127000, same cycle/binary/rung/tap): **3788 accepted draws / 3933 draw_count / 22 transitions vs E9851's 2961/3017/20 = +27.9 % accepted**, ALL draws in-window (last 125627 ms). Density curve: 1177 → 2203 → 2961 → 3788 (+87 %, +34.4 %, +27.9 % steps). **Per-pair reading CORRECTED (refines E9851):** draws/pair is nearly flat E9851→E9852 (65.8 → 64.2) while the pair count rose +31 % and the total +27.9 % — the per-pair drop happened at the 3500→2000 ms step, NOT at 2000→1500; the camera-app key-density floor is NOT reached at 1500 ms. **The CORRECTED launch recipe closed the E9851 receipt gap** (name WITHOUT the RUNPFX prefix + `--stop-at-epoch 130000`, F-239/F-240): run exit 0, wall 826.0 s, harness verdict **pass** (stop-epoch 130000, reached, content-checks 10/10, failures []), and the **FIRST LIVE verification of the E9850 co-sim gate track** (`ap/gates.json`: kernel-boot 38.031902, app-first-screen 38.032040, rep-shooting 38.235939, "all gates reached"; guest_time 40.155753 = the last timestamped uart line — kernel messages end at boot, consistent). Next-run one-liner (after regenerating a 1000 ms schedule + e9853 env per notes/e9852/scripts): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9853-keys.env m2-keys-130k 3000 --stop-at-epoch 130000`. The frontier (F31-H31/H28) still needs owner input; the draw lever is the remaining autonomous metric lever, now scaling nearly proportionally to the pair count down to 1500 ms. — E9852 close-out (2026-12-12), research repo on main (evidence 9852, claim C9458).

**E9853 — ap-keys densification step 4: 88 pairs @ 1000 ms → 4244 accepted draws (+12.0 % over E9852), acceptance rate collapses to 44.5 % — the density lever nears its floor (2026-12-12).** The density lever was measured below 1500 ms for the first time (single-variable vs E9852: 88 pairs @ 1000 ms over 40000..127000, same cycle/binary/rung/tap): **4244 accepted draws / guest-issued `draw_count` 9547 / 28 transitions vs E9852's 3788/3933/22 = +12.0 % accepted**, ALL draws in-window (last 127124 ms). Density curve: 1177 → 2203 → 2961 → 3788 → **4244**, step increment **shrinking** (+87.2 % → +34.4 % → +27.9 % → **+12.0 %**). **NEW observation — acceptance-rate collapse (96.3 % → 44.5 %):** the guest issued 2.42× the draws (9547 vs 3933) but the tap accepted < half — at 1000 ms the UI churns faster than the display path can present (intermediate/animation draws coalesce); per-pair yield dropped 25 % (64.2 → 48.2). **The camera-app key-density floor is located near 1000 ms** — the density lever is nearing its ceiling. The corrected recipe again gave a clean `pass` verdict (stop-epoch 130000, reached, checks 10/10, wall 868.8 s) + the **second live verification of the E9850 co-sim gate track** ("all gates reached"). Next-run one-liner (after regenerating a 500 ms schedule + e9854 env per notes/e9853/scripts — predicted diminishing; the richer/overlapping key set is the higher-value untested dimension): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9854-keys.env m2-keys-130k 3000 --stop-at-epoch 130000`. The frontier (F31-H31/H28) still needs owner input; the draw lever is the remaining autonomous metric lever, now near its floor. — E9853 close-out (2026-12-12), research repo on main (evidence 9853, claim C9459). [E9855 correction: the 44.5 % acceptance collapse was a scanout-tap slot-1 artifact (a glyph starved buffer A 0x38fb4100), not UI saturation; the corrected 1000 ms census is 5694 and the density lever was not at its floor.]

**E9854 — clean boundary: the ap-keys draw lever is exhausted (static analysis, 2026-12-12).** No run — this round analyzed the draw lever's remaining key-set dimension statically from the ap-keys model's hardware contract ([O] sony-a6700.c): the five ADC keys (enter/up/left/down/right) **all share ONE ADC port adc0.0** (resistor-ladder key matrix, one level at a time) → overlapping ADC presses are **physically inexpressible**; custom (GPIO 17.18) is the only independent line; front keys (menu/play/power) need cp-front-key ⊥ cp-link (E9806) → **unavailable in co-sim**, their producer is the **blocked frontier** (F31-H28/H31, peer absent). The expressible key-set is **fixed at 6 keys** (already exercised by E9847-E9853). The **chord dimension** (custom+ADC, the only expressible chord) is **quantitatively negligible** (~2-3 chords/run, <0.2 % of the 2961 baseline; E9853 showed the UI frame output is the binding constraint) — designed (`notes/e9854/scripts/gen_schedule.py`) but **NOT run** (predicted null = motion, not advance). The sequence dimension lacks a UI-state-graph contract. **Verdict: the draw lever is EXHAUSTED** — density at floor (E9853: 4244 accepted, acceptance collapse 44.5 %), key-set hardware-bounded, chord negligible, sequence lacks contract; the remaining lever (richer key-set via front keys) **collapses into the blocked frontier**. The co-sim has reached **4244 accepted draws / 9547 guest-issued / all three M0 co-sim gates** on the identical binary (no probe token). **Hand-over: the autonomous metric lever is exhausted — continuing needs OWNER INPUT** (unblock the frontier F31-H28/H31: peer absent from every image, fabrication forbidden) **or accept the boundary**. One-line next-run command (only if a density re-confirmation is wanted): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9853-keys.env m2-keys-130k 3000 --stop-at-epoch 130000`. — E9854 close-out (2026-12-12), research repo on main (evidence 9854, claim C9460). [E9855 correction: the density-floor / lever-exhausted verdict is withdrawn — E9853 was a tap undercount, the corrected census is 5694 (+50.3 % over E9852), so the density lever is live; the key-set / chord / sequence / frontier dimensions remain valid.]

**E9855 — scanout-tap twin-match fix: the E9853 acceptance-rate collapse was a measurement artifact; the corrected 1000 ms census is 5694 (+50.3 % over E9852), the density lever is NOT at its floor (2026-12-12).** The E9854 hand-over ("draw lever exhausted, owner input needed") was RE-OPENED by re-examining the E9853 44.5 % acceptance collapse as a potential tap defect rather than a guest ceiling. ROOT CAUSE ([O], E9853 model.log.gz + draws.jsonl): the scanout tap latches at most two FBRM windows; a 6×6 glyph buffer (0x10a7b980) won the slot-1 latch race at draw #7 — BEFORE the second 640×480 display buffer (0x38fb4100, buffer A) was drawn — so every draw to buffer A was refused "no free surface" and the census counted only buffer B (4242 of 4244 accepted to B, 0 to A). The 44.5 % "collapse" was the tap rejecting half the display buffers, not UI saturation. FIX (emulators `d35a721`, layout-neutral): `a6700_scanout_draw` reserves slot 1 for the FBRM double-buffer twin of window 0 (identical width/height/stride/bpp, different base); a non-twin window does not latch and the refusal names it, reusing the existing `refused.third` counter (no struct/vmstate change; pair rung `e9581-e38000` still loads with `layout_rebind: None`). VERIFICATION (re-run of the EXACT E9853 schedule, 88 pairs @ 1000 ms, binary `e9855-twinfix2-db05e23a`, run `e9855-m2-keys-130k`, exit 0, verdict pass, all three M0 gates): window 1 now latches buffer A (0x38fb4100) at draw #45, the glyph is refused by the new check, buffers A/B are genuine twins (identical first-snapshot sha256 34c69899, both start blank), and the **accepted census rose to 5694 (A=2752, B=2942, ~50/50) vs E9853's 4244 (B only) = +50.3 % over E9852's 3788, NOT +12.0 %**. Corrected density curve: 1177 → 2203 → 2961 → 3788 → **5694**. The E9853 density point (4244) is RETRACTED; E9854's "density at floor / draw lever exhausted" verdict is WITHDRAWN — the density lever is live again (further densification below 1000 ms or schedule refinement is autonomously testable). E9854's key-set / chord / sequence / frontier dimensions (static, tap-independent) remain valid. CAVEAT [I]: E9855's guest issued 7225 draws vs E9853's 9547 for the identical schedule (run-to-run draw-issuance variance under the wall-clock frame sync), so 5694 is receipt-backed but variance-bounded; open follow-up [U]: is the co-sim's guest draw issuance reproducible for a fixed schedule? The frontier (F31-H28/H31) stays blocked for its own metric movement — E9855 does NOT touch the frontier (the tap fix is a measurement-integrity lever in the emulators checkout). Next-run one-liner (re-confirm the corrected census, or push density below 1000 ms; env `/home/simon/a6700-runs/e9855-twinfix.env`, schedule `ap-keys-e9855.txt`): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9855-twinfix.env m2-keys-130k 3000 --stop-at-epoch 130000`. — E9855 close-out (2026-12-12), emulators `d35a721` + research repo on main (evidence 9855, claim C9461).

**E9856 — ap-keys densification step 5: 700 ms press spacing lifts the co-sim draw census to 10135 accepted draws (+78.0 % over E9855) with per-pair yield RISING to 81.1; the density-floor hypothesis is refuted and the ap-keys 256-event cap (128 pairs) is the next ceiling (2026-12-12).** E9855 re-opened the density lever (honest 1000 ms census 5694, flat per-pair yield ~64.7). This round tested one step denser. **CAP DISCOVERY:** the first launch targeted a 500 ms step (175 pairs = 350 events) and QEMU refused it at startup (`ap-keys: line 267: too many events or time decreasing`) — the cap is `#define A6700_AP_KEYS_MAX 256` (sony-a6700.c:17825, the heap-allocated `A6700ApKeys.ev[]`, parser exit :17946) = at most 128 pairs per run (receipt: failed run `e9856-m2-keys500-130k`). `A6700ApKeys` is heap-only (NOT a vmstate struct), so raising the cap is snapshot-layout-neutral (F-241 does not apply) — a machine-code change queued as a possible E9857. **ADAPTATION:** 700 ms is the densest step under the cap with margin (125 pairs = 250 events) that keeps the FULL window, so the change stays single-variable (only spacing). **Design (single-variable vs E9855):** only spacing 1000→700 ms, pairs 88→125, SAME window/key cycle/300 ms hold/binary (e9855-twinfix2-db05e23a)/rung (e9581-e38000)/tap (64)/window basis 130000; run `e9856-m2-keys700-130k`, exit 0, verdict "reached" (stop-epoch 130000), failures [], wall 896.1 s, 250 events accepted. **RESULT:** **10135 accepted draws = +4441 (+78.0 % over E9855)** — the largest step since E9847; acceptance rate 85.3 % (up from 78.8 %), guest draw_count 11887, **per-pair yield ROSE to 81.1 (from 64.7)** — denser keys drive more camera-app UI activity and the tap presents a larger share. base_pa ~50/50 (B 5083 / A 5052) — the E9855 twin fix holds (window 1 latched buffer A, glyph refused once). All 10135 draws in-window (guest_ms 41701..126879). All three M0 co-sim gates reached (4th live E9850 gate-track verification). **VERDICT: the density-floor hypothesis is REFUTED** — per-pair yield RISES at 700 ms (UI far from saturating); corrected density curve 1177 → 2203 → 2961 → 3788 → 5694 → **10135**; the binding constraint is the ap-keys 256-event cap (128 pairs), NOT key density. Caveat [I]: E9856's +78.0 % is far outside the same-schedule variance band (E9853 vs E9855 differed 32 % on the identical 1000 ms schedule), so the move is real. **Next (E9857, machine-code):** raise `A6700_AP_KEYS_MAX` (heap-only, snapshot-layout-neutral) to admit a 500 ms full-window step (~175 pairs = 350 events, needs cap ≥ 350; 512 a round choice); projection ~14.2k if the per-pair yield holds at 81.1. The frontier (F31-H28/H31) is untouched. Next-run one-liner (re-confirm the E9856 census): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9856-density.env m2-keys700-130k 3000 --stop-at-epoch 130000`. — E9856 close-out (2026-12-12), research repo on main (evidence 9856, claim C9462).

**E9857 — ap-keys cap raise 256 → 1024 (machine code, layout-neutral) + density step 6 (500 ms): census 9320 accepted (−8.0 % vs E9856's 10135), guest issuance PLATEAUS (11594 vs 11887, −2.5 %, inside the 32 % same-schedule band) — the density ladder is exhausted with receipts, the peak stands at E9856's 10135; vcom owner decision (delegated): boundary ACCEPTED (2026-12-12).** The cap (`A6700_AP_KEYS_MAX` 256 = 128 pairs) was the ladder's binding constraint, discovered by E9856. Raised to 1024 — `A6700ApKeys` is heap-only (NOT a vmstate struct) and the layout identity hashes the struct-DEFINITION text (the macro symbol is unchanged) → snapshot-layout-neutral; verified at build (`grep -c A6700ApKeys` = 0 in the build log, record-bin identities match the E9855 machine-identity.json; the DRIFT warnings are all pre-existing pre-E9846 option/blob deltas) and at run (`layout_rebind: None` on `e9581-e38000`). 1024 (not 512) is deliberate headroom: the E9858 duration probe needs 592 events. **Run** `e9857-m2-keys500-130k` (binary `e9857-keycap-7a58bcbc`): exit 0, wall 862.4 s, failures [], all 10 checks ok (314133 AP→CP frames), **350/350 events fired** (last at scheduled==guest 127.300 s — the full window completed). **Census:** 9320 accepted (−8.0 %), acceptance 80.4 %, yield/pair 53.3, issuance/pair 66.3, distinct frames 1201 (vs 1825 — UI consolidation at the denser spacing), buffers ~50/50 (B 4685 / A 4635, the E9855 twin fix holds), all draws in-window (41727..127080). **Issuance trajectory 7225 → 11887 (+64.5 %) → 11594 (−2.5 %) = PLATEAU** — issuance rises with density up to ~125 pairs, then saturates; −2.5 % is inside the 32 % same-schedule variance band [I], so: plateau, not decline. **Verdict: the density ladder is exhausted with direct receipts bracketing the plateau** (700 ms = peak 10135; 500 ms = 9320); above ~700 ms spacing the binding constraint is the guest app's issuance rate, NOT the schedule cap and NOT the display path. E9854's static exhaustion verdict (retracted by E9855) is now receipt-backed by a different route. **Owner decision (vcom peer, delegated in the user message of 2026-12-12): the boundary is ACCEPTED** — no default-off assumed-behaviour model, no fourth stand-in round (dead receiver 0x730BBA E9844; external peer E9808/E9810; three stand-in rounds already refuted E9813–E9820 + §2c counterexample; B6 fabrication rejected E9791; the chain is not a draw-path blocker E9837/E9839). Recorded in the F31-H28 owner_note (the row stays open as the recorded boundary). **Next (E9858): the duration probe** — is the plateau rate-limited (per time) or content-limited (per key cycle)? Extend the window at the PEAK 700 ms density: stop-epoch 250000, keys 40000..247000 → 296 pairs = 592 events ≤ 1024 (the raised cap admits it). If the saturation rate persists → accepted draws scale toward ~2x the peak; if the UI winds down → the lever is fully exhausted and the next frontier is display-path modelling (scanout pages A36/VPH/VFXMIX, M6-coupled) or the CP-JPEG codec device model (playback). Wall estimate ~28 min (bounded). Secondary (named, not scheduled): a reproducibility re-run of the 700 ms schedule on the cap-raised binary (error bars on the plateau + the ≤256-event inertness check). Next-run one-liner (after deriving the E9858 schedule + env per evidence 9857 §6): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9858-long.env m2-keys700-long-250k 3000 --stop-at-epoch 250000`. — E9857 close-out (2026-12-12), both repos on main (evidence 9857, claim C9463, emulators cap-raise commit).

**E9858 — duration probe at the peak 700 ms density: census 18634 accepted (+83.9 % over E9856's 10135 — NEW PEAK) and the issuance plateau is PHASE-STRUCTURED (high-content phase → sustained ~39/s floor = UI-content exhaustion) — the density/duration lever is exhausted with receipts (2026-12-12).** E9857 measured the spacing ladder exhausted (700 ms peak 10135, 500 ms 9320); this round answered the plateau's SHAPE (rate-limited vs content-limited). **Design (single-variable vs E9856, the peak run):** only the DURATION differs — keys 40000..246500 (296 pairs = 592 events ≤ the 1024 cap raised by E9857; the old 256 cap would have refused at startup), stop-epoch 250000; SAME spacing (700 ms peak)/key cycle/300 ms hold/rung (`e9581-e38000`, `layout_rebind: None`)/tap (64)/binary lineage (`e9857-keycap-7a58bcbc` — NO rebuild; inert at the baseline window: the 40..127 s region reproduces E9856's profile). **Run** `e9858-m2-keys700-long-250k`: exit 0, verdict pass, wall 1909.7 s, failures [], all 10 checks ok (606618 AP→CP frames, bridge clean, AP+CP peer-stop), **592/592 events fired** (scheduled==guest at every event, last #592 at 246.800 s = "left release"). **All three M0 gates reached** (kernel-boot 38.031902 / app-first-screen 38.032040 / rep-shooting 38.235939 — 6th live E9850 gate-track verification). **Census: 18634 accepted = +8499 (+83.9 %) over the E9856 peak — NEW CENSUS PEAK** at 2.42x the key span; draw_count 21615, acceptance 86.2 %, yield/pair 63.0, buffers ~50/50 (A 9463 / B 9171, the E9855 twin fix holds), all draws in-window (41701..246596), 3397 distinct frames. **The rate profile is the finding: phase-structured, not stationary** — HIGH phase 40..150 s (134.7/s, 10 s bins 62..187 peaking 186.7/s, 3126 distinct frames, varied content) then **FLOOR phase 150..247 s (41.9/s, sustained 97 s, NO recovery; only 332 distinct hashes, top reused 137x, median = max nonzero_pixels 307200 = full 640×480 screens)**; first/second half ratio 0.35, overall 90.9/s. **Floor = UI-CONTENT EXHAUSTION [I]:** the fixed key cycle drives the guest app into a state where presses land against a small near-fixed frame vocabulary — guest-APP content behavior, NOT a hardware gap, NOT a missing INVENTORY row (the hardware path stays healthy at 86 % acceptance through the floor; §2d missing-model check: no hardware model would change the floor). **Verdict:** the pre-run band (15k–20k = partial decay) places 18634 there, but the floor probe REFINES the pre-run rule with mechanism (recorded transparently, not a silent goalpost move): the high phase is the entire window value and E9858 already captured it; an extension round would add only ~39/s floor repetitions (near-fixed content) = number-padding without new information — NOT scheduled; the owner may still direct it. **THE DENSITY/DURATION LEVER IS EXHAUSTED WITH RECEIPTS** (spacing ladder E9846–E9857 + duration ladder E9858 + phase characterization); **the census peak STANDS at 18634**. **Next (E9859, named not scheduled):** (1) owner-directed floor extension (~400k epoch, 510 pairs = 1020 events ≤ 1024, ~50 min wall, ~+9k floor repetitions → ~28k) only if the owner wants the metric number; (2) the next real frontier = hardware-model gaps — display-path modelling (scanout pages A36/VPH/VFXMIX, M6-coupled) or the CP-JPEG codec device model (playback), both needing §2d treatment first; (3) a 700 ms reproducibility re-run on the cap-raised binary (error bars + ≤256-event inertness check, open from E9857). Next-run one-liner (option 3, after deriving the env from e9856-density.env with QBIN switched to e9857-keycap-7a58bcbc, schedule ap-keys-e9856.txt): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9858-repro.env m2-keys700-repro-130k 3000 --stop-at-epoch 130000`. — E9858 close-out (2026-12-12), research repo on main (evidence 9858, claim C9464; emulators untouched at c0322c4).

**E9859 — 700 ms reproducibility re-run: census 11676 accepted (+15.2 % over E9856's 10135) lands in the mild-nondeterminism band, so the co-sim carries a ~±15 % host-timing error bar on the density census — and the remaining frontier (display path / vcom / SIO / JPEG playback) is recorded as a clean technical boundary (2026-12-12).** This round bundled the open `[U]` from E9856/E9857 ("is the guest draw issuance reproducible for a fixed schedule?") with the §2d/§2c status check of every remaining frontier row; NO machine code (binary `e9857-keycap-7a58bcbc` reused; emulators stay at `c0322c4`). **Reproducibility run** (single-variable vs E9856, the density peak): the E9856 700 ms schedule (`ap-keys-e9856.txt`, 250 events, 40000..127100 guest ms, enter/left/down/up/right/custom cycle, 300 ms hold) re-run on the cap-raised binary — only the binary differs (the cap raise 256→1024 is structurally inert at 250 ≤ 256 events, heap-only/layout-neutral); SAME rung (`e9581-e38000`, `layout_rebind: None`)/tap (64)/window (`--stop-at-epoch 130000`)/gates. Run `e9859-m2-keys700-repro-130k`: exit 0, verdict pass, wall 891.4 s, failures [], all 10 checks ok, 250/250 events fired (last #250 "right release" @127.100 s), **all three M0 gates reached** (kernel-boot 38.031902 / app-first-screen 38.032040 / rep-shooting 38.235939 — 7th live E9850 gate-track verification). **Census: 11676 accepted** (draw_count 13339, acceptance 87.5 %, rate 136.6/s, 2812 distinct frames, buffers ~50/50 — the E9855 twin fix holds). **Delta +15.2 % vs E9856 (10135) = the pre-defined MILD NONDETERMINISM band (+/-5..20 %)** — the pre-run ±5 % determinism expectation was NOT met: the co-sim is not perfectly deterministic. The two samples are NOT a scalar rescale: the temporal profiles differ (E9856 10 s bins [608 1429 1566 1197 1953 1446 1293 412 231], first/second-half ratio 0.79, hard window-tail decay; E9859 [790 853 945 1696 1705 1826 1522 1149 1190], ratio 1.34, sustained) and the content differs (2812 vs 1825 distinct hashes, +54 %). **Interpretation [I]:** host-timing jitter in the AP<->CP link shifts the guest UI-state trajectory at key-press time, so an identical schedule produces a different draw sequence; the census TOTAL is reproducible to ~±15 % but the profile/content are NOT reproducible sample-to-sample. This is an honest error bar on every density-curve point (each a single sample); it does NOT reopen the density/duration levers (E9859 11676 < E9858's 18634 peak; the curve ordering is unchanged; E9858's floor — sustained ~39/s over 97 s — is robust long-window behavior, not a sampling artifact; re-running for a luckier sample would be number-padding, forbidden). Cap-raise inertness confirmed (the delta is trajectory jitter — profile/content divergence — not a consistent binary offset). **Clean-boundary record (§2d/§2c status of every remaining row):** display path (INVENTORY A36, VPH scanout `0xF42A0000` / VFXMIX) — contract DECODED (E9480/E9481) but the model is GATED and INERT ("a scan-out model now is inert", downstream of the vcom-peer per-frame trigger F31-H28; "model only after M6 co-sim stops UNMAPPED on 0xF42A", which never occurs); vcom peer (F31-H28) — dead receiver `0x730BBA` (E9844), external sub-micro peer absent from every image, fabrication forbidden, three stand-in rounds refuted (E9813-E9821), owner decision boundary ACCEPTED; CP SIO (F31-H31, C13) — id-4 handler `0x731D52` sends synchronously to `0x740017`, every path 0xFF no retry (E9842), external completion peer (X2 Bonobo / X1 Darwin) absent (E9841 §2d(e)), `cp-sio-window` built inert (E9848); CP-JPEG playback (C19) — the `cp-jpeg` model is ALREADY BUILT (default-off, qtest-verified, E9470), the named next boundary (C8593) is a playback-decode run but playback needs SD + playback-mode navigation (unreachable from rep-shooting) and its pixels are CP-side YC outside the AP-OSD census (C8549) — metric-irrelevant. **Synthesis: every remaining frontier row is a TECHNICAL boundary** (inert / absent / metric-irrelevant); §2d has been run on every row and §2c item 1 (fenced probe) for the vcom trigger is covered by E9813-E9821; no matching INVENTORY missing row compels a buildable-now model. **THE AUTONOMOUS METRIC-MOVING WORK IS EXHAUSTED — a clean technical boundary** (purely technical blocker, no owner gate; the 2026-12-12 authorization is respected). **The census peak STANDS at E9858's 18634.** Next options (none a clean metric lever): accept the ceiling (default); cp-jpeg playback run (C8593, metric-irrelevant model validation); key-sequence exploration (speculative, no UI-state-graph contract); floor extension on owner directive only (number-padding, E9858 verdict). One-line next-run command (only if another reproducibility/error-bar sample is wanted; env `e9859-repro.env`, schedule `ap-keys-e9856.txt`): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9859-repro.env m2-keys700-repro-130k 3000 --stop-at-epoch 130000`. — E9859 close-out (2026-12-12), research repo on main (evidence 9859, claim C9465; emulators untouched at c0322c4).

**E9860 — the 400k-epoch duration extension is guard-aborted by the stderr.log 64 MiB host cap at ~267 s guest; it sustains a diverse high draw rate with NO floor exhaustion inside the window (33760 accepted, +81.2 % over E9858's 18634), so the exhaustion onset is RUN-SPECIFIC — challenging the E9858/E9859 "deterministic / robust floor" reading — and the stderr cap is a TOOLING ceiling on the duration lever, not a firmware boundary (2026-12-12).** No machine code (binary `e9857-keycap-7a58bcbc` reused; emulators stay at `c0322c4`). **Design (single-variable vs E9858):** only the DURATION differs — 510 pairs (1020 events <= the 1024 cap) over keys 40000..396300, `--stop-at-epoch 400000`; SAME 700 ms spacing / key cycle (enter/left/down/up/right/custom) / 300 ms hold / rung (`e9581-e38000`, `layout_rebind: None`) / tap (64) / binary; the first 296 E9860 pairs share E9858's exact timestamps and key cycle, so the key input is identical up to 246.5 s guest. **Run** `e9860-m2-keys700-floor-400k` (env `e9860-floor.env`, scanout `e9860-scanout-floor` pre-created per F-244): **GUARD-ABORTED, not a clean completion.** At guest epoch ~267164 (wall 2298.7 s) the CP runner host guard fired `stderr.log is 67114732 bytes (cap 67108864)` — the CP stderr crossed the hardcoded `LOG_CAP_BYTES = 64*1024*1024` (`tools/research/a6700_run.py:132`, `a6700_runctl_run.py:38`; a default-valued parameter with NO CLI flag or env override; a deliberate host-protection run-ender). The guard quit both QEMU via QMP; the bridge saw `Connection reset by peer` (a consequence, not a cause); AP runner exit 0 (peer-stop), CP runner exit 40 (guard), verdict `guard (cp runner host guard)`, `run_verdict.exit_code=40`, `checks.failed=['bridge-no-error']`, wall 2310.3 s; the guard note records `no UNMAPPED stop` (the guest was healthy). **All three M0 gates were reached earlier** (kernel-boot 38.031902 / app-first-screen 38.032040 / rep-shooting 38.235939). **Partial census (40-267 s): 33760 accepted** (draw_count 35297, acceptance 95.6 %, rate 149.9/s, 3590 distinct hashes, buffers ~50/50 — A 17142 / B 16618, the E9855 twin fix holds); the 10 s bins run ~100-195/s with NO collapse (the last bin is truncated by the guard). **Finding — the E9858 floor did NOT reproduce:** at the SAME guest time (~245 s, inside the identical-key-input region) E9860 had 30242 draws vs E9858's ~18634 total (+62 %); E9858's FLOOR (150-247 s) was 41.9/s, 332 distinct hashes, full-screen frames (median=max nonzero_pixels 307200) = UI-content exhaustion, but E9860's 150-267 s region ran 146.8/s with 1093 distinct hashes and partial-screen frames (median nonzero_pixels 44773) — still HIGH, not exhausted — and was cut off at 267 s before any exhaustion. So the exhaustion/floor onset is **run-specific** (nondeterministic under host timing), NOT a fixed property at 150 s; this refines/challenges the E9857/E9858 "density/duration lever exhausted at the floor" and E9859 "E9858's floor is robust long-window behavior" readings. **CAVEATS:** single comparison; E9860 aborted at 267 s so any floor beyond is unobserved; E9859 already showed a ~±15 % host-timing error bar at 130 k epochs and divergence can accumulate over a longer window. **New constraint — the stderr.log 64 MiB cap is a TOOLING ceiling on the duration lever:** the CP stderr that crossed it is normal model trace (cp-dmac kick/control/issue/copy/done/clear + cp-link WRITE/READ_REQ/BELL/part, ~725899 lines, ~251 KB/s guest), NOT error spam; at that rate the cap ends any run at ~267 s guest (E9858 247 s fit under it; E9860 400 s intended hit it at 267 s); resolving it (raise `LOG_CAP_BYTES` — 400 s guest needs ~100 MiB — or reduce CP trace verbosity for long runs) is a **tooling change, not a firmware boundary**. **Verdict:** the pre-registered prediction (~25000, band 21000-29000) was overshot (33760, +81.2 %) because E9860 sustained HIGH with no floor inside the window; the >=23000 "rate-stable" threshold is met, but the honest reading is "no floor reached within the window", not "floor scales with window". **No frontier row is closed**; emulators unchanged (`c0322c4`); no annotation-ledger entries. One-line next-run command (reproducibility test of the run-specific-floor finding — re-run E9858's exact 250 k window, which fits under the cap, after deriving a repro env from `e9858-long.env` with a fresh run name; F-235 the run dir must NOT pre-exist): `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9860-floorepro.env m2-keys700-long-250k-repro 3000 --stop-at-epoch 250000`. Alternative (enables clean long-duration runs): resolve the stderr.log 64 MiB ceiling (raise `LOG_CAP_BYTES` or reduce CP trace verbosity) — a tooling decision. — E9860 close-out (2026-12-12), research repo on main (evidence 9860, claim C9466; emulators untouched at c0322c4).

**E9861 — the clean 400k-epoch re-run completes under the raised 256 MiB log cap and measures 51440 accepted draws (+52.4 % over E9860's partial 33760, +176.1 % over the E9858 peak 18634) with NO floor exhaustion inside the 41.7-396.3 s window; the duration lever is NOT exhausted (2026-12-12).** No machine code (binary `e9857-keycap-7a58bcbc` reused; emulators stay at `c0322c4`). **Design (single-variable vs E9860):** only the host cap differs: `LOG_CAP_BYTES` 64 -> 256 MiB (env `A6700_LOG_CAP_BYTES`) in `a6700_run.py` / `a6700_runctl_run.py`; friction entry F-245 implemented and removed. Same schedule (510 pairs, keys 40000..396300), rung, tap and `--stop-at-epoch 400000`. **Result:** exit 0, `ended_by stop-epoch` at epoch 400000, wall 3451.9 s, 0 of 10 checks failed, no guard; CP `stderr.log` 104644967 bytes (99.8 MiB, past the old 64 MiB cap). Census 51440 accepted (draw_count 55761, 92.3 %, 145.0/s, 7012 distinct hashes); 14264 draws before 150 s (131.7/s), 37176 after (150.9/s); 19455 draws beyond E9860's 267 s cutoff (151.1/s). Pre-registered prediction ~45000 (band 30000-55000) met; threshold >=45000 holds. A late decline from ~360 s (10 s bins 1013, 739, 904, 673) stays above the E9858 floor rate; cause unresolved. The E9858 floor is run-specific (confirmed by a second long run); the E9858/E9859 "levers exhausted" reading is superseded. No frontier row closed. Next boundary: a window beyond 400 s guest (longer spacing within the 1024-event cap) to test whether the late decline is exhaustion; owner call on the ~1 h wall cost. Evidence [E9861](../evidence/9861-a6700-the-clean-400k-re-run-completes-under-the-256-mib-log-cap-and-measures-51440-accepted-draws-176-pct-over-the-e9858-peak-with-no-floor-exhaustion.md); claim C9467.

**E9862 — static re-check of the F31-H28/H31 'every route dead, peer external' conclusion: it does not hold; semaphore 0x74007F is held by the unfinished boot SIO transfer, so the missing piece is the CP SIO controller transfer completion, not a vcom peer (2026-12-12).** No run, no machine code. 0x730BBA is fn1 of record 42 in the 16-byte table at 0xD3220C (missed by E9812/E9844), reached from state (DDA=3,DDB=2) via 0x731898 (not reached in e9860). 0x740017 handler 0x5795C4 waits on the binary semaphore 0x74007F (type table 0xE7EF64 +4; +4/+8 are semaphores, corrects E9822) with a 5000-tick timeout; the semaphore is held by Liro_Start (task 0x9A) since its first boot transfer (callback 0xA47BB9) never completed because INTID 444 (ISR 0xBDC364) is never delivered (corrects E9821: the 5348..10326 timeout is the second boot send). 0x731F62 re-arms DDB=2 whenever the sync call returns 0. 0xCD09E0 is an address-window table (corrects E9808). Register contract partly decoded (base 0xF1005000 + ch*0x1000, start bit 29, 256-byte window at +0x100, CP is clock master, CS is a CP GPIO). [U] the block-done status bit. Rows stay open. Evidence [E9862](../evidence/9862-a6700-the-sio-semaphore-held-by-the-unfinished-boot-transfer-corrects-the-every-route-dead-peer-external-reading.md).

**E9863 — CP VPH: the CP touches 101 VPH registers in co-sim (the A36 'never touched' gate text was a capped-log artifact); `cp-vph-ext-window` (default on, emulators e637776) is inert for control flow; frame apply never reruns because every sync pulse clears the timer-callback counter (2026-12-12).** Run e9864 read-backs are nonzero but coverage of 0xBCC544, 0xBA525A, 0xBA500E, 0xB44A36, 0xBC7524, 0xB93850 is unchanged. The chain needs 6 callbacks (~25 ms) against a 16.68 ms sync period (arm count 41201 = 3 per sync); candidate gaps: the `cp-vph-sync` period (54 MHz since E9648) or unit-2 timer delay semantics. OSD data is consumed (`lockAndUpdateOsdTransData` 0x16B500, corrects E9647); pixel scan-out is not buildable. Evidence [E9863](../evidence/9863-a6700-vph-ext-window-storage-is-inert-the-cp-touches-101-vph-registers-and-the-frame-apply-loop-never-reruns-because-the-sync-chain-resets.md).

**E9864 — `cp-link-bell-line` (F31-H7 implementation, default on, emulators 9af59ce): one channel-0 BELL after the boot handshake is one P17.4 edge; 9649 edges = the CP sends, 1:1; census 7940 accepted (-21.7 % vs E9856), NOT attributed (confounded with cp-vph-ext-window, no =off control); H7 stays open (2026-12-12).** Run e9864-m2-bell-line-vph-ext-130k, verdict pass, wall 826.9 s. Discriminating runs, named not scheduled: same window with `cp-link-bell-line=off`, and with `cp-vph-ext-window=off`. Evidence [E9864](../evidence/9864-a6700-cp-link-bell-line-one-bell-one-p17-4-edge-1-to-1-with-9649-edges-census-7940-accepted-unattributed-h7-stays-open.md).

**Next step (set by E9862-E9864):** a firmware-derived CP SIO controller completion model (INTID 444+ch, record E9865) that releases the boot semaphore 0x74007F; then the VPH sync-period / unit-2 timer delay question (E9863); then the `=off` controls for the E9864 census drop.

**E9865 — the CP SIO controller model `cp-sio-xfer` (opt-in; emulators c993ec3, d7327a5, 116a8ea, 453e0d5) from the firmware contract and the sibling a6400 SIO; two cold runs were lost to model bugs and stay as failed receipts (2026-12-12).** Contract: start = B+0 bit 29 (last write), enable = B+0x10 bit 24 (0x01000000), bits 31/30 write-only strobes, ISR 0xBDC364, completion 0xBDC5E6/0xBDC6C4. Run 1 (gate-e9865-sio-cold): block completed, INTID 444 not raised (gate tested bit 0). Run 2 (gate-e9865c-sio-cold): no block start (the strobe mask erased bit 29). Both: display chain unchanged. Evidence [E9865](../evidence/9865-a6700-cp-sio-xfer-controller-model-from-firmware-and-the-sibling-a6400-sio-two-cold-runs-lost-to-model-bugs.md).

**E9866 — VPH unit-2 timers are compare values on a free-running 1 us counter and sync inputs 24/25 fire at every second VPH_PNL tick (emulators 81de1da, 74bc0a5, default on) (2026-12-12).** Run e9866-m2-vph-timing-130k (binary b14390cf, verdict pass): callbacks 6.99 per sync, 0xBCC544 x2754, frame apply 0xBCC2C2 x2756 (2 before), census 9236 accepted; OSD post 0xBA525A and GO 0xB44A36 still never run. Evidence [E9866](../evidence/9866-a6700-vph-unit-2-timers-are-compare-values-and-sync-fires-per-frame-frame-apply-runs-2756-times.md).

**E9867 — survey of the sibling simulators and the Sony GPL kernel (2026-12-12).** SIO, event router and GPIO match the sibling a6400 models; no bell stage, MTG 0x9A0 clock or VPH scan-out ports exist locally; ranked port list of 10. Evidence [E9867](../evidence/9867-a6700-survey-of-the-sibling-simulators-and-the-sony-gpl-kernel-as-model-references-and-the-ranked-port-list.md).

**E9868 — OSD post gate: CP-internal output-select state set by AP commands the co-sim AP never sends; corrects E9863 (0x6C746A does not take the defer branch 0x6C7624) (2026-12-12).** IsOutSel 0x6CFA9E needs [[fb+8]+0x70] set by SetOutSel 0x6CFA8C through 0x1F98C8 (vdf_set_panel_out); second gap: OsdPinIF notify 0x566B08 never runs; no receiver of queues 0x92900779..7C found. Row F31-H33. Evidence [E9868](../evidence/9868-a6700-the-osd-post-gate-is-cp-internal-state-set-by-ap-display-commands-the-co-sim-ap-never-sends-corrects-e9863.md).

**E9869 — architecture facts (2026-12-12).** Separate AP/CP DRAM, GIC, timers, an RC/EP PCIe link and overlapping peripheral addresses: two QEMU machines stay the base [I]; the split-caused problems are transport-level. No decision record for the split exists; the hybrid option (shared memory backends, line-level GPIO) is noted, not decided. Evidence [E9869](../evidence/9869-a6700-architecture-facts-two-qemu-machines-are-the-base-and-split-problems-are-transport-level.md).

**E9870 — sibling-derived CP ports (cp-adc, cp-tpu, cp-reg-store 12 pages, cp-evsel-u1 default on; cp-idt-sa opt-in; emulators a92abc1, 116ecab, 06cb486, 84cf668, e61dce5) and the cold run gate-e9870-cold (binary e9b8b45e) (2026-12-12).** SIO works (3 blocks on channel 0, INTID 444, 0x74007F signalled 3 times, 0xA47BB8 ran); then the CP takes a data abort at icount 169,910,197 in Bnb_DwnldReq (0x3E8728): the value for key 0xFA0009 is outside all four windows of 0xCD0960, the base stays 0, 0xA50832 reads 0x29070; the exception monitor polls PL011 FR (20.9 M reads; UART model correct; ADC/TPU/reg-store not implicated). The AP stalls at [UDTR_MEDIA] end; the display handler 0x731D52 is not reached, so F31-H31 is not judged. The source of the key value is OPEN [U] (F31-H32). Rungs e9870c-e10000..e60000 are from a hung state: do NOT pin them. Evidence [E9870](../evidence/9870-a6700-sibling-derived-cp-ports-and-cold-run-sio-completes-then-bnb-dwnldreq-key-fa0009-aborts-the-cp.md).

**Next step (set by E9883, 2026-12-12; supersedes the E9882 next step below):** state: record E9883 (the notes had no record file; `knowledge_map next-ids` printed E9884), claims C9504-C9506, frontier F31-H35 decided `supported` (the AP display commands gap is closed), F31-H37 updated (open), F31-H38 opened. Default change: the model `cp-vout-ready` (video output units `0xF1246000` / `0xF1247000`, `+0x010` bit 0) is default on; the first cold run with it, `gate-e9883-cold` (60000 epochs), shows EVF channel 2 at state 4, the AP panel-out executing, `SetOsdLayout` accepted, and the first OSD post `0xBA525A` x1 and GO `0xB44A36` x1 in the co-sim cold path. Lineage: preset `e9883-head` (binary `e9883-vout-ready-c5911a99`, rungs `e9883c-e2000..e60000` in the store, pinned `e9883c-e32000`); it includes the opt-in `cp-sio-xfer` and `cp-sio-peer-bonobo`, so the default path does not reach it. Emulators commits (see the push note of the commit): `c381ddc` (`cp-disp-latch`), `d39046a` (`timebase-boundary`), `3e53b79` (`cp-vout-ready`). Next blockers: (1) F31-H38: after one post and one GO the AP never calls `vdf_update_yuv` or the brightness setup and no scanout draw is shown; add a scanout tap or counter to the next run, gate the AP sequence after `sequence_display_setup`, find what the AP waits for after the GO. (2) F31-H37: the CP is saturated from epoch ~30250 (worker loop `0xBE6714`, bulk register service `0xBEF4D8` / `0xBEF59A`, status `0xF4810094` reads 0); decode the descriptors of the callers of `0xBE59E6` / `0xBE5A3A` and read the `E9883_F481_*` gates. The E9882 text below is kept for history.

**Next step (set by E9882, 2026-12-12; supersedes the E9879 next step below):** state: records E9880 (run speed), E9881 (VDF tags) and E9882 (channel drivers, `cp-disp-latch`), claims C9499-C9503, frontier F31-H35 updated (open) and F31-H37 opened. Default change: the model `cp-disp-latch` (display output block `0xF1250000`, status `+0x0B0`) is default on. Local, NOT pushed emulators commits: `c381ddc` (cp-disp-latch) and `d39046a` (machine property `timebase-boundary`, one-command boundary poll; research side `tools/research/a6700_timebase.py` is committed). The cold run `gate-e9882-cold` (binary `e9882-disp-latch-0c6162af`, epoch 2500) showed the mode change returning 0, tags `0x2F` and `0x2D`, the boot panel-out record finishing (inferred), Execute x7 and the out-select word 5 -> 0 -> 4. The old rungs (`e9874c-*`) are NOT inert under `cp-disp-latch`: a new lineage is needed (cold run with the combined binary, a new preset, rungs in the store with `--like`); it is being produced by the next step. The rungs `e9882c-*` sit in the repository snapshots folder, are not pinned and are not a lineage. Next blockers: (1) F31-H35: EVF task `0x2C` waits flag `0xD` pattern `0x8` for the vph_dds notification `0x30000001` {4} of DDS channel 2 (state pair `+0x6C`/`+0x70` 1/1, needs 4/3); classify the twelve never-run `BAE05A` callers statically. (2) F31-H37: the CP uses its whole budget after epoch ~30250 (driver `0xBE2AE8..0xBEF61A` polling `0xF4810094`); decide retry storm or normal, because it dominates the run time. The E9879 text below is kept for history.

**Next step (set by E9879, 2026-12-12; supersedes the E9877 next step below):** state: no default change, no machine change, no commit in the emulators repository. Record E9879 (claims C9496-C9498, F31-H35 stays open) answers the E9877 boundary: the AP panel-out cmd 0x0118 reaches the CP (DISP 0x1BBDD8, forwarder case 0x1C26A4, `SendVDF_SetPanelOut` 0x1B605C to 0x9059000E) and is queued behind the boot panel-out VDF record 0x012016E8 (+8 = 0x2D, pool tag), which never executes: `walkPoolByTag` 0x6D138C (thunk 0x6CEF34) never sees tag 0x2D or 0x0B, so Activate 0x6B3FFA emits the deferred type 0x90 and Execute 0x1F2838 never runs; the out-select value 5 is the constant of the type-0x21 handler 0x6BFA1E (corrects E9877). Runs `gate-e9879-r1` and `gate-e9880-r1` (rung `e9874c-e20000`, preset `e9874-head`) reached epoch 36000, no rung saved. NEXT (one step, static, no run): find the callers of `walkPoolByTag` through the thunk 0x6CEF34 and the creator and emitter of tag-0x2D records (and of tag 0x0B); in progress as notes e9881, not part of the record. Only after that, one gated run if the emitter is an event that needs a model. The E9877 text below is kept for history.

**Next step (set by E9877, 2026-12-12; supersedes the E9873 next step below):** state: the co-sim cold path now passes the harness verdict. The `PCIeDMAC transfer fail` lines were the AP pciedma model evicting announced descriptors (record E9877, claim C9492, F31-H36 supported); the default-on `cp-link-pull-slots` (emulators `8c4f62d`, pushed) removes them (run `gate-e9874-cold`: 0 refusals, verdict pass, binary `e9874-pull-slots-c27060da`, preset `e9874-head`, rung `e9874c-e20000` pinned in the store `PINNED` file). The AP is at `rep_shooting`, runs `sequence_display_setup::run` twice and sends `vdf_set_panel_out`; the CP panel sequencer `0x1F98C8` is not re-triggered and the three `SetOsdLayout` commands (`0x6BF5A0`, epoch 30358) are rejected by `0x6B9968` because the out-select word `[[obj+8]+0x70]` is 5 and lacks bit `0x100` (claim C9493, F31-H35 open). SIO channel 1 (Glee) and 5 (display id-4) never stall on idle replies (E9875, C9494); the SLVS-EC M-PHY poll `0xF1248xxx` is a non-blocking lead (C9495, INVENTORY C28). NEXT (one gated finding run from `e9874c-e20000`, preset `e9874-head`, no probe): gates (a) on the consumer of the DevPanel queue `0x92840747` (what the CP does with the AP panel-out message), (b) `0x6CFA8C` with `r14` plus the other `+0x408` call sites (`0x1F930C`, `0x1F936A`, `0x1F940C`, `0x1F94C4`, `0x1AF01C`, `0x157752`, `0x4B4954`) to find the boot caller that passes 5 (`0x1F9C56`, the id `0x14` constant, has 0 hits), (c) a watch on the word `[[obj+8]+0x70]` for its writer after boot; keep `0x6BF5A0`, `0x6B9968`, `0x6BF5EE`, `0x1F71FC`, `0xBA525A`, `0xB44A36` and the AP DSETUP gates. Open and not decided: why the AP is about 10 guest seconds behind the epoch clock. The E9873 text below is kept for history.

**Next step (set by E9873, 2026-12-12; supersedes the E9872 next step below):** state: the `0x411FD2` NULL store is a deliberate watchdog on the Bonobo download state (record E9873, claim C9488, F31-H34 supported). The Bonobo SIO reply protocol the CP parser accepts is derived and replayed offline (C9489); with the opt-in `cp-sio-peer-bonobo` plus `cp-sio-xfer` the cold run `gate-e9873-cold` (preset `e9871-head`, binary `e9873-bonobo-peer-9a262e63`) completes four downloads, has 0 hits at the assert, runs the CP to epoch 60000 and the AP reaches `rep_boot -> rep_shooting` (C9490). The harness verdict is FAIL (`no-dma-fail`: 61 `PCIeDMAC transfer fail` lines at AP uptime 12 s, F31-H36 open, cause [U]); the rungs `e9873c-*` have no layout sidecar and are not pinned. The model is not default: without the option the cold path still ends at the `0x411FD2` watchdog of E9872; no default change was made. Local emulators commits (12, not pushed; `git -C ../emulators log --oneline -13` minus the older `e637776`): `c993ec3` cp-sio-xfer + cp-sio-idle, `81de1da`, `74bc0a5`, `d7327a5`, `116a8ea`, `453e0d5`, `a92abc1`, `116ecab`, `06cb486`, `84cf668`, `e61dce5`, `1ab64ee` (cp-sio-peer-bonobo). NEXT: F31-H35, the OSD post `0xBA525A` / GO `0xB44A36` still 0 hits with the AP at `rep_shooting` (the E9868 gate). Add gates on the CP command receive path, `0x6BF5A0`, `0x6C0468` and an AP gate on appFw `FUN_0334dd84` (`model::sequence_display_setup::run()`, static lead E9876), then one gated finding run from a rung before the screen change; decides whether the AP never sends the display commands or the CP drops them. In parallel (no run needed): read the AP log around uptime 12 s for the PCIeDMAC failures (F31-H36). The draw census was not taken.

**Next step (set by E9872, 2026-12-12; supersedes the E9871 next step below):** state: Backup `ms-lg-ring` (slot-ring layout of `ms-lg`, [A], coordinator decision after owner delegation) is now the DEFAULT Backup (`ms-lg` stays selectable via `--cp-backup ms-lg`; preset `e9871-head`; `ms-lg` rungs e9772c-* need their preset) and `bonobo.bin` is preloaded at CP PA `0x09108000` through the run-spec field `cp_preloads`. The cold run `gate-e9871-cold` (record E9872, claims C9485-C9487) passes `Bnb_DwnldReq` (six restarts, error 6, boot continues; F31-H32 supported) and runs the display id-4 chain for the first time (121 hits), then takes a deliberate NULL store at pc `0x411FD2` at epoch 4418 (row F31-H34, open, cause [U]). Rungs `e9871c-*` are post-abort and must not be pinned. NEXT: static analysis of the function around `0x411BEA..0x411FDA` (name it; callers and event source; writers of byte `0x01955C31` and of countdown `[0x10D81A4]`; producer of `0xFF`); no run before that. The draw census of this run was not obtained.

**Next step (set by E9871, 2026-12-12; supersedes the E9865-E9870 next step below):** the key 0xFA0009 source is resolved statically (record E9871, claims C9482-C9484): Backup map A (block a at CP PA 0x04000000) holds the all-ones sentinel, block b holds 0x8_09108000 = the bonobo.bin placement. (1) OWNER DECISION on which Backup block is map A (F31-H32; opt-in cp-backup-slot or the slot-ring overlay), (2) then preload bonobo.bin (artifacts/a6700-boot/analysis/cp-sa-block-9313/extract/bonobo.bin) with `--cp-preload 0x9108000=<path>` and ONE short cold run past icount 169.9 M with gates 0x3E8748, 0x731D52, 0x731C3C. Nothing is implemented yet; no memory is mapped.
**Next step (set by E9865-E9870; supersedes the E9862-E9864 next step above):** (1) resolve statically where the value of config key 0xFA0009 comes from (DmmCfg.bin preload, AP link message, or the SIO payload; writers via `find_fa0009.py`, entry decode via 0xBCD466/0xBCD4FC/0xBCD530), (2) implement the missing piece as an input or a firmware-derived model (never map 0x29070, never fill the value to advance), (3) then ONE short cold run past icount 169.9 M with gates 0x3E8748 (regs r0,r1), 0x731D52, 0x731C3C to judge F31-H31. No new rung is pinned until the CP survives the Bnb request. Parallel static work: F31-H33 (does the AP send vdf_set_panel_out / vdf_set_osd_layout, and the OsdPinIF event producer); the `=off` controls of E9864 remain unscheduled. Emulators commits of this round (not pushed from this repository): c993ec3, d7327a5, 116a8ea, 453e0d5, 81de1da, 74bc0a5, a92abc1, 116ecab, 06cb486, 84cf668, e61dce5 (plus the earlier e637776 and 9af59ce).

**What is allowed here** (see [SOLVER_PLAYBOOK.md section 2c](SOLVER_PLAYBOOK.md)):

- A fenced simulator probe (`--probe-poke`, run name `probe-*`, a fork from a snapshot rung, QEMU only): allowed
  without a per-probe owner yes (owner decision 2026-12-11); a lead only, never evidence, a model or a rung. A
  probe never touches the real camera; the camera rules of the root `AGENTS.md` are unchanged.
- An opt-in stand-in named `standin-*` with a decoded message format: allowed (root `AGENTS.md` section 4,
  explicit opt-in policy), never default-on.
- A default-on fabricated reply or wake: not allowed.

**Next steps, in this order:**

1. **Sufficiency probe — RUN by E9804 (done; result below).** The gate file
   `artifacts/a6700-boot/gates/e9804_probe_gates.txt` anchors `E9804_WAKE_POLL` at `0x731962` and keeps the
   chain gates `0x73218C` / `0x58FD94` / `0xBFC908`; the poke file
   `artifacts/a6700-boot/gates/e9804_wake_pokes.txt` stores `01 01` at `0x1A17846:2` once at the first poll
   entry, the two bytes that `0x731962` stores on a successful receive (`strb #1` at `0x731998` / `0x7319A2`,
   F31-H24 row, E9804). Run was
   `python -m tools.research.a6700_gate_run --preset e9772-head --rung e9772c-e36004 --gates-cp
   artifacts/a6700-boot/gates/e9804_probe_gates.txt --probe-poke artifacts/a6700-boot/gates/e9804_wake_pokes.txt
   --name probe-f31h24-wake` (from WSL, repo root; run dir `/home/simon/a6700-runs/gate-probe-f31h24-wake`).
   **Result (E9804, lead only):** all four chain gates hits=0 over 36004->60000 (icount 7.68e9) while the
   control gate `0x1E396C` logged 4314 hits; the poke never fired because its anchor PC never executes —
   the display-service chain is dormant end to end and the gate-byte poke is unreachable/insufficient (the
   daemon waits for a MESSAGE on `0x902804B6` that only the dormant producer posts). Record:
   [E9804](../evidence/9804-a6700-the-f31-h24-wake-probe-ran-the-poke-anchor-is-unreachable-and-the-display-service-chain-is-dormant-end-to-end.md),
   claim C9414. Playbook 2c: item 1 run; item 3 applies.
2. **Work the AP side — DONE by E9805 (row F31-H25; result below).** Question was "what does the co-sim AP
   UI stack wait for". `a6700-ap-tasks` (rebuilt; `--store ~/a6700-store`) named 49 modules and the full
   im.elf thread set (~1100 threads): every UI thread parks in `osal_rcv_msg_tmo` (uipc ioctl) or a futex
   wait — the stack is initialised and idle, not stuck. The decisive experiment was a COLD run with the
   opt-in `ap-keys` schedule (`gate-e9805-apkeys-c2`; the warm rung fork is refused by the identity fence,
   P-004 waives diagnostic-group options only): **keys drive UI navigation on the real CP** (ENTER
   dismisses the NTSC notice, LEFT opens the drive-mode menu `scr7036_0009` — the E9450 behaviour, no
   stand-in) while the AP keeps sending (kernel osal SND 82749 hits; destinations `0x8f013a`/`0x910043`/
   `0x80c2019f`/`0x807a0020`; the only `0x9028xxxx` send is the E9780 relay `0x902808ad`) and **never posts
   `0x902804B7`**; the CP wake chain runs only its single boot cycle. [I] The wake producer is not the UI
   reacting to keys in this stack state. Record: [E9805](../evidence/9805-a6700-f31-h25-key-input-drives-ui-navigation-on-the-real-cp-but-no-ui-activity-ever-posts-the-display-wake-0x902804b7.md),
   claim C9415.
3. **Next experiment — ATTEMPTED by E9806, structurally unreachable in co-sim (receipts kept).** The
   E9451/E9452 recipe cannot engage on the co-sim lineage: `cp-front-key` requires `cp-peer` (the
   in-process AP-only producer), which the machine refuses alongside `cp-link` (the co-sim typed frame
   transport); the `ap-keys` front-key bits feed only the stand-in word; the real CP front-key server
   `FUN_0058b6e4` reads unmodelled key state [U] (E9451 M6). The playback branch of the wake-producer
   candidate list closes as "unreachable in co-sim without a model decision" (also: `--sd-card`
   `cp-front-media` is not in the pinned `lensdet-1521a1ee` binary). Records: [E9806](../evidence/9806-a6700-f31-h25-playback-experiment-attempted-the-play-state-is-structurally-unreachable-in-co-sim-cp-front-key-requires-cp-peer-mutually-exclusive-with-cp-link.md),
   claim C9416.
4. **Row F31-H30 ANSWERED by E9812 (claim C9422) — the wake chain bottoms out at a producer
   that does not exist in this firmware generation.** Static first: `FUN_00BCF53A` indexes
   FOUR radix levels (E9811's three-level walk read the wrong entry — the QID-0x13A entry
   0x01CF7B80 IS live at epoch 36004); responder chain = entry 0x01CF7B80 -> state
   0x01D00340 -> dispatcher 0xBCF7D4 -> channel handler 0x55B188 (cpapp's own OSAL sync
   service, not an external peer). Then ONE cold boot-window run `gate-e9812-responder`
   (log-only, epoch 40000, receipts under `/home/simon/a6700-runs`): `set_vcom_ptr` runs
   once, ALL 8 region lookups succeed, fallback gates 0/0 (rung-consistent base
   0x051CC5A0 in cp.dram), handler alive with 87 calls — but slot-1 0x730BBA and wake
   slot 0x731F68 never fire (0 hits) and the whole 18-vtable farm 0xD32210..0xD324C0 has
   no constructor in the image. **The per-frame receiver does not exist in this generation;
   E9485's per-received-frame [I] is refuted** (record left uncorrected, C9422 supersedes).
   `tomco.txt` is the CP sub-core configuration, not an external image. Records:
   [E9810](../evidence/9810-a6700-f31-h29-refuted-no-shipped-producer-sends-any-ca-id-0-to-4-into-cp-queue-0x901502c7-the-vcom-peer-frame-is-the-only-daemon-wake-producer.md),
   [E9811](../evidence/9811-a6700-f31-h28-model-decision-not-implementable-both-daemon-wake-repeat-entry-paths-are-unfed-in-cpapp-and-the-vcom-responder-is-unnamed.md),
   [E9812](../evidence/9812-a6700-f31-h30-answered-the-qid-0x13a-responder-is-cpapp-s-own-live-osal-sync-service-and-the-slot-1-receiver-is-proven-dead-in-this-firmware-generation.md),
   claims C9420/C9421/C9422.
5. **Opt-in `standin-wake-cmd` IMPLEMENTED and RUN by E9813 (claim C9423) — first attempt
   is negative: the CP ring scan is index-driven.** The playbook §2c item 4 stand-in is now
   machine code: emulators `5b21ae5` adds `standin-wake-cmd` (default off; only
   `cp-dmac-model=on` required) which at the fire epoch writes the fabricated command slot
   and raises the CP doorbell line directly on the GIC input (1 ms hold, no `cp-link`
   chardev needed). Run `gate-standin-e9813-wake-c2` from rung `e9772c-e36004` (log-only):
   the stand-in FIRES (body at shadow off `0x1e000`, slot at CP PA `0x3f82420`, doorbell
   raised) but the wake is NOT delivered — WAKESLOT `0x731F68` / WAKESEND `0x73218C` /
   DAEMON `0x58FD94` / MONITOR `0xBFC908` all hits=0 while DISPATCH `0x234768` = 240
   (E9809 baseline) and RXPOST = 248. **Root cause (static, typed per F-214):** the ring
   scan `FUN_00BD25AE` does not scan slots for a ready flag — it is index-driven. It reads
   a ring-control base from `[ring_state+4]`, loads the index pair `A = LE32[base+0..3]`,
   `B = LE32[base+4..7]`, returns no slot when `A==B`, else computes
   `slot = base + ((r4|r3)<<5)` with scatter mask `0x7FFE0` on `(A+1)<<2`. Rung read
   (`a6700_ram`, `e9772c-e36004`): `[0x3F80000] = [0x3F80004] = 0x36` (empty). Scatter
   inverse-verified against the run's real AP slots: base `0x3F80000`, index+1 115/116/117
   -> `0x3860/0x3880/0x38A0` = the logged `slot CP PA 0x3f83860/0x3f83880/0x3f838a0` (x4
   each). [I] The fixed-PA slot is not the computed `scatter(A+1)` and the index pair is
   unchanged, so the scan never sees it. Record:
   [E9813](../evidence/9813-a6700-the-e9813-standin-wake-cmd-fires-and-raises-the-decoded-doorbell-line-but-the-cp-ring-scan-0xbd25ae-is-index-driven-and-does-not-consume-the-out-of-band-slot.md),
   claim C9423.
6. **E9814 traced the ring scan and the E9240 protocol (claim C9424); next action — resolve
   the scan's runtime base, then revise the stand-in to the tail-driven ring.** Static pass:
   the scan `0xBD25AE` is confirmed on the receive path (callers `0x55F558`/`0x55FC6C` in
   `0x55F42C`) and is a read-only getter (`base = [ring_state+4]`, `A = LE32[base+0]`,
   `B = LE32[base+4]`, empty when `A==B`, else `*out = base + scatter(A+1)`). The scan base
   is the runtime pointer `[r4+0x30]` (the receive thread sets `ring_state = sb = r4+0x2c`,
   `0x55F442`), NOT the static `0x3F80000` E9813 assumed — E9813's scatter match measured
   the AP WRITE positions, not the scan read base. Live rung `e9772c-e36004`: the
   page+0x0/+0x4 pair (54/54) is DISTINCT from the E9240 HIGH tail `+0x2004` (26) and
   receive index `+0x3CE4` (26). Per [E9240 §5.4](../evidence/9240-a6700-cp-ap-link.md) the
   AP→CP ring is TAIL-DRIVEN (tail `+0x2004`, slot `+0x2020 + off(tail)`, flag `+0x3CE8 =
   1`, then doorbell; indices mod 62). [I] The E9813 stand-in wrote a fixed-PA slot without
   tail/flag, so the CP consumer read the slot at the current tail position and missed it.
   Next: locate the receive context `r4` on the rung, read `[r4+0x30]`, confirm the bound
   page/window; then revise `standin-wake-cmd` to write the tail `+0x2004`, the slot at the
   tail's scatter position, and the flag `+0x3CE8` — or record the boundary that the ring
   index protocol is the model gap. Record:
   [E9814](../evidence/9814-a6700-the-cp-ring-scan-0xbd25ae-is-confirmed-on-the-receive-path-but-its-base-is-the-runtime-pointer-and-the-e9240-high-window-tail-is-a-distinct-index-set.md),
   claim C9424. F31-H28 stays open (a "peer repair" has nothing to repair, E9812); the
   alternative is an owner model decision on a NEW CP-side producer of `Display_Info_Msg_Send`
   or on the command/response channel (queue QID 0x4C0, events 0x20000500/0x30100, handler
   0x732736). Rows F31-H25 (key/UI navigation) and F31-H7 (camera approval) stay open as
   side rows.
7. **E9815: the tail-driven stand-in fix LANDED and delivered the wake chain through
   `Display_Info_Msg_Send` (claim C9425); next action — the owner decision on the daemon
   re-dispatch hop.** E9814's `[U]` is resolved: the scan base is `[record+0x30]` = the
   record's HIGH-head pointer; spawn chain `0xBD2E22` -> `0xBD2426/0xBD244C` ->
   `0xBD27A6/0xBD27BC` -> `0x55F42C`, service `0xC3` <-> ring idx 0 (the ring the live AP
   writes), 0xC2/0xC8/0xC7 <-> idx 1/2/3. Exact slot formula `HIGH_head + f(n)`,
   `f(n) = 1024*(n>>3) + 32*(n&7)` — verified against the E9572 log as f(51/52/53);
   the consumer acks `(n mod 62)` to `+0x3CE4` and blocks on the osal wait `0x8F00013A`
   between scans. The fix (emulators `71ae877`): the stand-in reads the live tail, computes
   `n = tail+1` (refusing `>= 62` and the wrap edge per E9240 rule 5), writes the descriptor
   at `0x03F82000 + f(n)`, advances the tail, publishes the flag `+0x3CE8`, then rings the
   BELL; `standin-wake-cmd-slot-pa` default 0 = compute mode. Run
   `gate-standin-e9815-wake-c1` (verdict reached): fire log "live tail 26 -> n 27, slot at
   CP PA 0x3f82c60"; gates SCAN 2, RXPOST 1, DISPATCH 720, WAKESLOT 1, WAKESEND 1,
   CONTROL 5752, **DAEMON 0, MONITOR 0** — the chain SCAN -> RXPOST -> DISPATCH case 1 ->
   WAKESLOT -> WAKESEND fired ONCE at epoch 36004 (single consumption, RXPOST never
   repeats). The boundary moved: the wake IS delivered through `Display_Info_Msg_Send`;
   the daemon re-dispatch (`0x58FD94`/`0xBFC908`) still needs the unnamed vcom peer
   (E9811) / an owner model decision (E9812) — F31-H28's pass criterion (monitor hits > 1)
   is NOT met. Record:
   [E9815](../evidence/9815-a6700-the-tail-driven-standin-fix-delivers-the-wake-chain-through-display-info-msg-send-the-daemon-redispatch-stays-dead.md),
   claim C9425. **Next action:** the owner decision on the daemon re-dispatch hop — model
   a NEW CP-side producer of `Display_Info_Msg_Send` in the emulators checkout
   (default-off contract, never a fabricated B6 message per E9791) or decide the boundary
   stands. Also landed this round: the F-233 fix (`a6700_ram --cp/--ap` is repeatable now).
8. **E9816: the E9815 daemon boundary is REFUTED — the stand-in wake WAS delivered to the
   daemon (claim C9426); next action — observe the SECOND wake (monitor dispatch + key-state
   refresh).** E9815's DAEMON/MONITOR gates were misplaced: the entry gate `0x58FD94`
   cannot count internal-loop wakes (the task blocks and loops INSIDE the function,
   `rcv(B6, timeout -1)`), and MONITOR `0xBFC908` is `table[1]` only (state-dependent).
   The corrected-gate re-run of the same stand-in (`gate-standin-e9816-wake-c1`, verdict
   reached, CONTROL 5752 identical to E9815) shows the full chain at epoch 36004:
   GUARD_PASS -> ALLOC_OK -> POST_TRY -> POST_OK (B6 post SUCCEEDED; guard byte
   `0x01A17847` cleared — one-shot wake semantics confirmed at runtime) -> RCV_RET ->
   RCV_OK -> DISPATCH -> DISP_T0 (`table[0]` `0xBFC8E0` at state 0); no failure path ran.
   The decoded state machine: `table[0]` is a readiness check returning the next state;
   state -> 1 is the DEFAULT (mode word `[0x01ACDD9C]&3`, any mode except 2-with-busy) ->
   the NEXT wake dispatches Board_Monitor_Task. The B7 receiver `0x731962` (poll timeout 0)
   re-arms the guard ([46]=[47]=1) — this closes E9809's [U] and keeps the vcom frame as
   the REPEAT source (E9808/E9810 unchanged). Record:
   [E9816](../evidence/9816-a6700-the-standin-wake-was-delivered-to-the-daemon-all-chain-gates-fire-including-the-b6-post-and-the-table0-dispatch-e9815s-daemon-zero-was-a-gate-misplacement.md),
   claim C9426; the E9815 record is corrected in place (blockquote). **Next action:**
   observe the SECOND wake — a stand-in extension in the emulators checkout (guard re-arm +
   re-fire; an owner-pre-authorized model decision) with gates on MONITOR/DISP_T0/DISPATCH
   to confirm the monitor dispatch and the key-state refresh (E9807 chain: per-key handlers
   -> `0x016B2150`). F31-H28 stays open; its old criterion 'monitor hits > 1' mis-states
   the state machine (monitor is a second-wake event by construction).
9. **E9817: the second-fire stand-in was injected exactly but the guest NEVER consumed it —
   consumption leaves the HIGH head +0x2000 at 26, so the scan stays pinned at n = head+1
   (claim C9427); next action — E9818: name the head-advance mechanism.** The new option
   `standin-wake-cmd2` (emulators, default off) re-arms the guard pair `0x01A17846/47` to 1
   (the B7 receiver `0x731962` success shape — forcing the state the missing vcom producer
   would produce, 2c item 1 inside the item 4 lineage) and fires one more tail-driven slot.
   Run `gate-standin-e9817-wake-c1` (verdict reached, CONTROL 5752 identical =
   deterministic): fire 1 unchanged; fire 2's producer side exact (not-idle warning
   `head 26 != tail 27` — consumption never advanced the head; slot f(28) = `0x3f82c80`,
   tail -> 28, flag + doorbell) but **no chain hit after seq 12** — the scan (pinned at
   n = 27, consumed) never looks at f(28). New facts: the B7 receiver IS called once in the
   window (icount 294314, epoch 36010; result not gated — partial E9816 [U] answer) and
   RXPOST hit a second time (icount 143917, NOT the wake path; identity [U]). Record:
   [E9817](../evidence/9817-a6700-the-second-standin-fire-was-injected-exactly-but-the-guest-never-consumed-it-the-high-head-word-stays-at-26-and-the-scan-is-pinned-to-head-plus-1.md),
   claim C9427. **Next action (E9818):** static — `a6700_binsearch consts --cp` for the
   0x03F82000 construction pattern + typed decode of the ack path `0x55F5AA..0x55F5B6` /
   scan call sites `0x55F558`/`0x55FC6C` / empty path `0x55FC86` for the head-advance (or
   receive-index-driven) consumption; run — gates on SCAN `0xBD25AE` + RXPOST + a rung save
   to read back head/tail/receive-index/flag after both fires. F31-H28 stays open; the
   repeat stand-in needs the named head-advance mechanism before it can deliver.
10. **E9818: there is NO head-advance on the CP side — the head-advance mechanism of item 9
    is named as non-existent in every decoded CP path (claim C9428); next action — E9819:
    name the rung-26 writer and settle the repeat protocol with a rung-save run.** The
    full receive-thread decode (`0x55F42C..~0x560160`), the helpers `0xBD2E8C`/`0xBD2288`/
    `0xBD22F0`, the scan wrappers `0xBD2620`/`0xBD265C` and the second ring consumer family
    `0x55EF6C`/`0x55F07C`/`0x55E86C` contain **no store to the scan first index
    `[0x03F82000]`** — E9240's [U] strengthened from one scan to five functions + helpers.
    The consumer position tracker is the recv-index `+0x3CE4`, acked per entry and echoed
    to the **AP-page LOW tail `+0x4`** by the reply frame (DMAC bank B body fetch + bank A
    echo: slot -> shadow, recv-index -> shadow+0x4, HIGH const -> shadow+0x1ce8 + link
    WRITE to `0x403f80c60`-ish/`+0x4`/`+0x1ce8` + CP->AP BELL P18.3). NEW from the E9817
    receipt re-analysis: fire2's slot f(28) **was DMAC-processed** (echo frame #3245 to the
    AP page) but the wake chain never fired on it; RXPOST#2 precedes fire2 (epoch 36004)
    and is not f(28)'s post. Mode-0 record `0x016ADE20`: +0x30 = 0x03F82000 (scan base IS
    the HIGH head word), +0x50 = 0x03F83CE8 (flag pointer); mode-1 window 0x03FA2000 idle.
    Record:
    [E9818](../evidence/9818-a6700-there-is-no-head-advance-on-the-cp-side-the-full-consumer-decode-finds-no-writer-of-the-scan-first-index-the-consumer-position-is-the-recv-index-acked-to-ap-page-low-tail.md).
    **Next action (E9819):** static — decode the three head=26-writer candidates (ring
    init/registration writing record+0x30; doorbell ISR INTID 290; DMAC-done ISR INTID
    403 / fn around `0x560D74`); run — the same stand-in binary with gates on SCAN
    `0xBD25AE`, the DMAC issue pcs `0xBD2F44`/`0xBD2F5E` and the second consumer
    `0x55EF6C`, **plus a rung save** (`a6700_gate_run --save-tag/--save-from` ~epoch
    40000) and a full ring-word readback (CP HIGH head/tail/const/recv/flag, slots
    f(27)/f(28), LOW head/tail, record words, AP-page equivalents) to settle RXPOST#2,
    the echo correspondence and the 54-vs-26 index sets at one epoch. The repeat stand-in
    must write the scan first index itself (head = n-1) or the writer must be named first.
11. **E9819: the head-advance mechanism is caught live — the consumption helper `0xBD24F2`
    advances head mod-62 at `0xBD259C`; both fire slots WERE consumed (stamps 0); only the
    first produced a wake chain (claim C9429). Item 10's "non-existent" is corrected in
    place.** The watched run `gate-standin-e9819-wake-c1` (rung `e9772c-e36004`, binary
    `cc1e9159`, watch `0x3F82000+8`/`0x3F83CE0+8`) catches `W1 0x3f82000 = 0x1b/0x1c pc
    0xbd259c` + recv acks 27/28 (`0x55f5ac`): **both** stand-in fire slots were consumed
    (ack + head advance). The writer is the consumption helper `0xBD24F2` (wrapper
    `0xBD24EC` forces r2=1): `head := (head+1) mod 62` (magic `0x84210843`), byte-wise
    store `0xBD259C..A6`, called from the receive-thread post-success path `0x55FAD8`
    (after the `slot+0x14` stamp) and from fn `0x5607E8` at `0x560848`. E9814's `0xBD25AE`
    label is the getter (a separate function) — E9818's sweep started there and never
    entered the advance helper (root cause of the wrong "no head-advance"). Boot story:
    head starts 0, 26 boot consumptions -> rung 26 = "all consumed". E9817 corrected:
    f(28) **was** consumed (the warning was read at injection time; fire2 precedes all
    consumption DMAC activity per the stderr order). Rung `e9819-head` (epoch 40000,
    stand-in line): HIGH 28/28, recv 28, flag 0, stamps `slot+0x14` = 0 (success) on BOTH
    slots, AP-page `+0x4` = 28 (echoed recv-index). Gates: SCAN 3, RXPOST 2, DMAC_FETCH 2
    (one per slot), CONSUMER2 0, wake/daemon chain 1 (fire1 only), CONTROL 5752 identical.
    **The remaining blocker is the missing second wake chain — R1 vs R2:** R1: RXPOST#2
    (icount 143917, after fire2 and fetch#2) is f(28)'s post but the CA-queue handler never
    routed it to dispatcher case 1; R2: RXPOST#2 is unrelated and the post branch (behind
    the state-word check `0x019CA550` at `0x55F888..96`) was skipped while ack+advance ran
    unconditionally. Record:
    [E9819](../evidence/9819-a6700-the-head-advance-mechanism-is-caught-live-the-consumption-helper-0xbd24f2-advances-head-mod-62-at-0xbd259c-both-fire-slots-were-consumed-but-only-the-first-posted.md).
    **Next action (E9820):** the R1/R2 discriminator — gate `0x55F890` (post-branch entry)
    + the state-word stores `0x55F7F6`/`0x55F948`/`0x55FA42`/`0x55FA68`/`0x55FC00`, watch
    `0x019CA550` rw, and gate the CA-queue handler side (dispatcher `0x234768` + the
    case-1 entry toward `0x731F68`). R1 predicts the dispatcher dequeues message #2 without
    reaching case 1; R2 predicts no post-branch entry after fetch#2. The rung-readback
    baseline is pinned (28/28/28, stamps 0/0), so one gated warm fork settles it.

12. **E9820: the second wake is firmware one-shot semantics - the wake-slot handler `0x731F68`
    advances the descriptor index DDB 2->3 at `0x731F7A`, so CA id-1 is unsupported (default handler
    `0x730D80`) after the first wake; E9819's R1/R2 are both superseded and E9802's "no sender" is
    corrected in place (claim C9430).** The run `gate-standin-e9820-post-c1` (verdict reached, epoch
    60000, 0/10 checks failed, rung `e9820-post`) + trace watch/sends + rung readback + static decode
    settle the R1/R2 discriminator. **R2 refuted:** the post ran (RXPOST/SLCHK/POSTRES hits=2, path
    P-A `sl==0` -> `osal_snd_msg`; the sends log shows `osal_snd_msg(0x901502c7) x2` from `0x55f8c2` =
    fire1+fire2). **R1 refined:** the dispatcher dequeued message #2 as id-1 (context write `0x234782`
    ic 154407 word0=1, TBB byte0=1 ic 154573) but routed it to the **default handler `0x730D80`** (the
    second `0x73099E` read ic 154593 is the handler's context read via `0x73098E`, then report id `0x15E`
    via `0x72FCC8`, return 0xFF; WAKE_SLOT/WAKE_ENTRY stayed 1). **Root cause:** the descriptor index
    byte `[0x16EFDDB]` changed 2 -> 3 between fire1 (ic 48035) and fire2 (ic 154573) - the dispatcher
    `0x234768` routes `handler = LE32[LE32[0xD324CC + [0x16EFDDA]*4] + [0x16EFDDB]*0x14 + byte0*4]`; the
    wake slot `0x731F68` exists only in row 2 (DDB=2, `LE32[0x10C78BC]=0x731F69`); in row 3 (DDB=3)
    byte0=1 is the default (`LE32[0x10C78D0]=0x730D81`). **The wake-slot handler `0x731F68` ITSELF
    writes DDB:=3 at `0x731F7A`** (`strb r1,#3,[r0,#0xf]`, r0=0x016EFdcc) straight after `bl 0x73218C`
    (Display_Info_Msg_Send), conditionally clearing gate byte `0x01A17841` - processing the CA id-1 wake
    in row 2 advances the display descriptor index to row 3 (one-shot per state). The descriptor table
    is static (`0x10C7890+0xA0` byte-identical across rungs); the wake family exists only in row 2
    byte0=1 (only `0x731F68` calls `0x73218C`; `0x731F94`/`0x732136` are different handlers) - after the
    advance no CA id in row 3/4 wakes. **The second id-1 wake is impossible after the state advance -
    firmware design, not a model defect.** Steady state: the display service periodically sends CA id-4
    (`0x73036a x719`; 719+2 = 721 dispatcher hits, fully accounted). **New fact correcting E9802:** the
    Board daemon event loop is a runtime CP-internal producer to `0x902804B7` (`osal_snd_msg x1` ic
    109121, call site `0x58fff2 bl 0x558AC4` with a RESOLVED queue handle - not a literal, why E9802's
    sweep missed it - then `Board_Event_Post(0,1,0x22,0xAF)`); event reporting (once per window), not a
    per-frame driver; the per-frame driver is still the vcom peer. Record:
    [E9820](../evidence/9820-a6700-the-second-wake-is-firmware-one-shot-semantics-the-wake-slot-handler-0x731f68-advances-the-descriptor-index-ddb-2-to-3-at-0x731f7a-so-ca-id-1-is-unsupported-after-the-first-wake.md).
    **Next action (E9821):** the AP-command wake path is CLOSED as one-shot per display state; the path
    to daemon re-dispatch is unchanged - the owner model decision (vcom peer contract, default-off,
    emulators checkout) or the boundary record. [U]: whether the daemon B7 send is a frame driver or
    event reporting (static xref of the daemon's B7 handle / the `0x559190` receive source pending).

13. **E9821: the display-wake repeat loop is a CP-initiated SIO transfer, not an external vcom push
    (row F31-H31, claim C9431); the E9820 "one-shot" reading is half right.** Handler `0x731D52`
    (display-table id 4) polls B7, builds a request for service `0x740017` and sends it synchronously via
    `0xBCFBBC` (`0x731EEA`); after the return it reports status `0x20F`, frees the message and writes DDB
    `[0x016EFDDB]=2` (`0x731F62`) itself. The completion callback `0x731C3C` (the id-1 producer for the wake
    slot) never ran in the E9820 receipt [agent trace, re-query before relying on it]; the emulator has no CP
    SIO model. The Board daemon answers every B6 wake with one B7 post (`0x58FFF2`), so the loop is
    self-sustaining once the transfer completes. The opt-in `standin-wake-rewind` (default off) gave no second
    wake in run `gate-standin-e9821-rewind-c1` (both ring messages are consumed after both fires). **Next
    action:** static `a6700_refs find INT_NO_SIO` / MMIO refs on the driver behind queue `0x740017`
    (`pbl_sio_start 0x578C14`), then one log-only gate run from rung `e9772c-e36004` with gates
    `0x731EE8/0x731F36/0x731C3C/0x578C14` and `a6700_trace mmio --unmodelled` + `irqs --enabled-never-raised`
    over epochs 36010..41007; model decision after that (CP SIO completion, default-on with `=off`, RX = idle
    level as an explicit assumption). Record: [E9821](../evidence/9821-a6700-the-display-wake-repeat-loop-is-a-cp-initiated-sio-transfer-whose-completion-callback-never-runs-the-stand-in-rewind-fired-too-early.md).

14. **E9822: the `0x740017` receiver IS named (a CP-local radix-dispatched SIO service that runs in co-sim) and
    the id-4 timeout mechanism is explained (row F31-H31, claim C9432); E9821's "far side" reading is corrected
    in place.** Static init fn `0xBDC424` registers service `0x740017` via `Osal_RegSyncMsgQueueCb 0x558884`
    (KEY 0x17 into radix `0xBCEF53A`, dispatcher `0xBCF7D5`, handler `0x5795C4` = the `[SIO]` service handler,
    context base `0x19CC890`); the registration ran in co-sim (`gate-e9821-reg-cold` hit=30). Run
    `gate-e9822-xfer-cold` (cold, epoch 12000): 702 sync sends to `0x740017` (`0x701FFB` x699 fn `0x701EC6`,
    `0x3E2B93` x2, id-4 `0x731EEF` x1, all `r2=r3=0`); handler `0x5795C4` called 702x all via radix `0xBCF7F3`,
    exactly one carrying the id-4 msg (`r0=0x1E1D358`); id-4 send ic 357410883 -> return status 3 at ic
    590340514 (~5000 epochs); callback `0x731C3C` hits=0. Handler semantics: copy `0x30` B to context slot
    `0x19CC894+type*0x40`, `msg[0x38]` -> `[0x19CCA14+type*4]`, post outbound queue (type table `0xE7EF64`:
    type 0..4 -> `0x74007F..83`, reply `0x74001A..1E`) via `0x557294`, free msg, ret 2. The sync send dispatches
    LOCALLY via radix (the transport branch `0x558DD4`/`0x55E924` is the other qid range: XFER 358 hits from
    `0x347F2D`/`0x6A7F79`, none on `0x740017`). **The id-4 request is posted to an outbound queue that has no
    consumer** (`pbl_sio_start 0x578C14` never runs) -> ~5000-epoch timeout; the wake never fires because the
    transfer never leaves the CP. Static register window: driver family `0x578900..0x57A620` builds
    `0xF1005000/5008/5100/6004/7000/8004/9000/A004` (movw+movt; `0x578C74` inside `pbl_sio_start`);
    `INT_NO_SIO0..4` strings at `0x5792CC/0x5798EC/0x579934/0x579D68/0x579DA8`; transfer fn `0x57A42C`
    ('send sio packet'/'callback wait'/'ch%d timeout'/'ret (%d) response %llu[us]') has no MMIO. **Correction:**
    dispatch is CP-local; the far side (INVENTORY X2 Bonobo / X1 Darwin) is the SIO-bus peer for transfer
    completion, not dispatch; the vcom region peer (F31-H28) and the SIO bus peer are distinct. Ledger: add
    `Osal_RegSyncMsgQueueCb`, `Sio_Service_Register`, `Sio_Service_Handler`, `Pbl_Sio_Start`,
    `Sio_Packet_Send_Wait`. **Next action (E9823):** one static pass - decode the SIO channel/ISR functions
    (`pbl_sio_open 0x5789xx`, the `ena_int`/`dis_int` family, `0xBDC212`) for per-register semantics of the
    `0xF1005000` window, the `INT_NO_SIO0..4` -> GIC mapping and the start order; then the model decision (CP SIO
    completion, default-on with `=off`; the SIO peer X1/X2 is absent from every input, so the reply stays `[A]`
    (idle level) or an opt-in stand-in - owner decision). Record:
    [E9822](../evidence/9822-a6700-the-740017-sio-service-handler-is-registered-by-a-static-init-function-and-runs-in-cosim-the-display-request-waits-on-an-sio-consumer-queue-that-has-no-receiver.md).
15. **E9823 (2026-12-11, section 2d(c) static pass): the start question of F31-H31 is resolved - the ENTIRE
    `pbl_sio_*` driver API is a DEBUG COMMAND TABLE with no boot-path caller.** [O] `pbl_sio_set_func/close/start/write_buffer/read_buffer/get_status/clear_buffer` +
    the `send data & interrupt` test cmd `0x579194` form a command/debug table at `0x11A7E08` (name/fn/text
    triples); `a6700_refs who` on `pbl_sio_start 0x578C14` and `pbl_sio_open 0x578A04`: **0 direct calls,
    0 b.w/movw-movt/ldr literal, 1 pointer word each** (the table) - no boot-path caller in `cpapp-b.bin`;
    the command shell never runs in co-sim, so the SIO driver never starts. [O] `pbl_sio_start` initialises
    6 channel register blocks `0xF1005000..0xF100A000` (stride `0x1000`) via `0x579318(addr,4)` + channel
    registration `0xBDC212`; `ena_int 0x579194` maps `INT_NO_SIO0..5` -> GIC INTID 444..449 via `0x5D8C0C`.
    [O] The SIO service queue ids (`0x74007F..83`, `0x74001A..1E`) are referenced ONLY by the type table
    `0xE7EF64` (binsearch: 0 construction sites); the outbound display-wake queue has **no production drain**.
    [I] The wake cannot complete: no drain + absent SIO peer (X2 Bonobo / X1 Darwin) -> the request is never
    transmitted, sync send returns by timeout. [I] MODEL GATE: hardware contract partly derived (data-path/ISR
    `[U]`); a register model alone is INERT (start unreachable + peer absent). **Owner decision required:**
    (a) start the SIO driver at boot in co-sim or is the start debug-only/chain dead, (b) absent peer (model
    peer MCU / `[A]` idle-level stand-in / boundary - never default-on fabricated reply), (c) decode
    data-path/ISR for a completion model that still cannot complete without (a)+(b). Next static step if
    directed: the transfer helpers behind `0x57A42C` + the ISR for INTID 444..449 + the register offsets'
    data-path roles. Record: [E9823](../evidence/9823-a6700-the-cp-sio-driver-api-is-a-debug-command-table-with-no-boot-caller-the-outbound-display-wake-queue-has-no-production-drain-register-window-and-intids-named.md).
16. **E9824 (2026-12-11, continuation): NO grounded stand-in injection point exists; the frame path stops at an
    owner model decision.** [O] `a6700_binsearch consts 0x74001C` (reply queue type 2): **0 construction
    sites** (only the type-table literal `0xE7EF98`); the reply queues `0x74001A..1E` are referenced only by
    the type table `0xE7EF64` - no code receives on them. [O] The completion-callback slot base `0x19CCA14`
    is RAM/.bss (outside the flat image) with no static construction site; handler `0x5795C4` stores the
    callback pointer there (`msg[0x38] -> [0x19CCA14+type*4]`) and the invocation runs through the absent SIO
    RX. [I] A stand-in would have to fabricate the **entire SIO RX + peer mechanism** (drain outbound,
    fabricate a reply, post to the reply queue, invoke the callback) - that is protocol-traffic fabrication,
    an owner decision, never a default-on reply. [I] Every firmware route to a repeated display update is dead
    in this generation + co-sim: vcom per-frame receiver dead/no constructor (E9812); second id-1 wake
    impossible/firmware one-shot DDB 2->3 (E9820); SIO id-4 driver debug-only/no boot caller/no production
    drain/no reply receiver/peer absent (E9821-E9823); AP UI initialised/idle, keys drive nav but never post
    `0x902804B7` (E9805), playback branch structurally unreachable (E9806). Section 2d + 2c item 1 tried;
    three stand-ins (E9813/E9817/E9821) negative. **STOP: blocked - the model contract needs an owner
    decision.** Next input needed: the owner decides (a) model the SIO peer/RX or the vcom peer as default-off
    emulators hardware, (b) build an opt-in stand-in that fabricates the SIO completion, or (c) accept the
    boundary. Addendum folded into [E9823](../evidence/9823-a6700-the-cp-sio-driver-api-is-a-debug-command-table-with-no-boot-caller-the-outbound-display-wake-queue-has-no-production-drain-register-window-and-intids-named.md).

Not a next step: a further static sender search for `0x902804B7` (three records exist).

## F31 live-view path (E9768–E9772): earlier stops

- F31-H14 is decided (E9768): the capcon request 0x3003 got no reply because the CP mode-sequencer table had no
  configuration rows; six Backup items (`0x300A5..0x300A8`, `0x30101`, `0x3015E`) are absent from map A. With the map-B
  values added ([A] input `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms.bin`, sha256 `e6229f49…40aa1d1c9`,
  made by `a6700_cp_backup_overlay make-mapb --base <...-6cB.bin> --ids 300a5,300a6,300a7,300a8,30101,3015e
  --grow-block0`) the sequencer accepts 0 -> 2 and sends its first twelve module commands (cold run `e9768-k1`).
- The table is built at about epoch 5316, so the old rungs (`e9590`, `f085-*`, `e9768-e353xx`) cannot be used for this
  path. The earlier `ms` lineage used `e9768k-e33001` before the 0x3003 request and `e9768k-e34002` after it.
  E9768 used `f085-head` for the cold run. A later resume example with the `ms` preset is
  `python -m tools.research.a6700_gate_run --preset e9768k-head --rung e9768k-e34002 --name <n> --gates-cp <file>`
  (preset `e9768k-head` = binary `bins/camv-d6ea5f05`, `cp-vph-pnl-frame=on`, `cp-camv-sync=on`, Backup `ms`). The
  old rungs (`e9590`, `f085-*`) are history: they load only with `--cp-backup 6cB` and are refused by name
  otherwise ([A6700_SESSION_SETUP section 3.2](../A6700_SESSION_SETUP.md)).
- Earlier stop (E9769, row F31-H15): module 1 (ImagingMain) never answers command 0x05. It waits for the MTG clock
  change, which is requested at ~33432 and never scheduled: the MTG task `0x1A19B0` blocks on mailbox `0xC001BD`, which
  gets SYS_EVENT class 7 only; class 7 comes from INTID `0xCA` / `0xCD` (`REF_HD_X2` / `REF_24_X2`), which nothing raises,
  and its delivery also needs SYS_EVENT op 3 / op 4 (state byte `0x1A16D46`), which nothing sends.
- E9770 (static route; the owner declined a camera read for F31-H15): the interrupt source is the MTG reference
  block `MTG_REG_REF_HD +0x008` / `REF_24 +0x00C`, which the retail init `0xB7B5FA` programs with the frame period in
  54 MHz clocks; the ISR expects class 7 every half frame period. Opt-in model `cp-mtg-ref-tick` (emulators
  `d27de0c`, binary `bins/mtgref-d9570cc1`, default off, contract and labels in E9770 section 4). The reading of
  `+0x840` in E9769 was wrong (that is the debug-only `SYN_REFHD_PERIOD`).
- Earlier stop (run `e9770-r1`, row F31-H16): with the model on, class 7 is dispatched and reaches genlock and
  `MTG::FinishChangeClock`, but the MTG mailbox `0xC001BD` is still not served because the SYS_EVENT state byte
  `0x1A16D46` stays 0. The byte belongs to a time-stamp exchange with the remote queue `0x80C2019F`: op 3 starts it,
  op 4 acknowledges. No op 3 arrives and its sender is not found (no constant-id sender on the CP or the AP).
- E9771 investigated the sender of op 3 (three candidates in F31-H16). The earlier example starts
  from the pinned rung `e9770r-e35000` (saved by `e9770-r1` with `cp-mtg-ref-tick=on`):
  `python -m tools.research.a6700_gate_run --preset e9768k-head --rung e9770r-e35000 --qbin
  <bins/mtgref-d9570cc1> --cp-opt cp-mtg-ref-tick=on --gates-cp artifacts/a6700-boot/gates/e9770_cp_gates.txt ...`.
- Probe lead only (row F31-H17, `e9770-probe-st2`, never evidence): with the byte forced to 2 the clock change is
  scheduled, the AP answers one op 4, the mode sequencer advances three steps and then waits on module index 2
  (response 0x320, request 0x323).
- **E9771 (F31-H16 decided):** the sender of op 3 is `av-cam.bin` on the AP. Its handler of interrupt 0x20
  (`0x11b651c`, the camera V interrupt) tests SYSV `+0x000` bit 8 (`0xF3402000`), acknowledges it and sends
  `{3, 0x80C2019F, 4}` to `0x928C0786`; task 2 (`0x11b5b60`) checks the latency of the CP time stamp and sends op 4.
  The AP machine had no source on INTID 32. Model `sysv-camv-irq` (emulators `8198e43`, default on; contract and
  [A] rows in E9771 section 3). The same commit makes `cp-vph-pnl-frame`, `cp-camv-sync` and `cp-mtg-ref-tick`
  default on (owner decision 2026-12-10), so the new binary needs none of them on the command line.
- **Earlier stop (run `e9771-r2`, row F31-H17, no probe):** op 3 at ~35002, op 4 at ~35022, 132 time stamps, the MTG
  clock change scheduled at ~35036, the mode sequencer advances three steps (35076..35143) and then fails 61 times
  on module index 2 (response 0x320, request 0x323) up to epoch 37200.
- **E9772** traced the response at index 2 through `SetModeResponse 0xB02F56` to the answer from `0x344DC0`.
  The earlier `ms` example starts from `e9771r-e37000`:
  `python -m tools.research.a6700_gate_run --preset e9771-head --rung e9771r-e37000 --name <n> --gates-cp <file>
  --trace both` (preset `e9771-head` = binary `bins/camvirq-f078a560`, Backup `ms`). The older rung
  `e9770r-e35000` loads under this binary only with `A6700_REBIND_QEMU=<its binary sha256>` (a new default-on
  option is not inert for the layout identity).
- Open side question (E9771 section 7): after op 4 the firmware re-enables INTID 69 and expects one SYSV interrupt
  per frame, but the level model keeps the line low once `+0x008` bit 8 is cleared. Not a blocker in the window.
- AP-side kernel gates: `artifacts/a6700-boot/gates/e9771_apk_gates.txt` gates `osal_uipc.ko` entry points at
  run-time addresses; `x30` then names the sender, including code in `av-cam.bin` (linear address
  `0xffffffc001000000` + file offset). Method for "who owns a queue": [SOLVER_PLAYBOOK.md](SOLVER_PLAYBOOK.md).
- **E9772 (F31-H17 decided):** module index 2 is module 3; its answer function
  `0x344DC0` answers command 0x23 only when capture status byte 2 (`0x167C372`) is 1, the lens interface (LIF)
  status flag. Both mounted and empty-mount states can set it, as can pending flags (E9772 section 2).
  LIF saw a lens because the lens GPIO pairs (`0x1939BC4..BE8`) come from Backup ids
  `0xF90AA4..AAD`, which map A lacks. New [A] input: named Backup `ms-lg` (`ms` plus the 14 map-B lens GPIO items);
  new model `cp-lens-detect-open` (emulators `e072020`, default on): P17.21 reads 1, empty mount.
- **Current stop (cold co-sim `e9772-c1`, F31-H18, no probe, epochs 1..38000).** [O] Rung `e9772c-e36004`
  shows LIF state 0x13 with sub-state 0xB and module 3 answering 0x320 to 0x323.
  The per-hit module IDs for later failures were not read. In states 0x13 and 0xF1, event 1 at `0x3FD7BC` requires
  `0x194FD18` to hold 8, `0x194FD49` to hold 1 and `0x3FE3C0` to return 2 (E9772 section 6).
  **Next step.** Decode the writers of `0x194FD18`
  (static: `a6700_binsearch consts 0x194FD10 --cp`, the LIF functions `0x3FD4E8..0x400748`), then one finding run:
  `python -m tools.research.a6700_gate_run --preset e9772-head --rung e9772c-e34002 --name <n> --gates-cp <file>
  --watch cp:0x194FD10+0x10:w` (preset `e9772-head` = binary `bins/lensdet-1521a1ee`, Backup `ms-lg`; rungs
  `e9772c-e34002`, `e9772c-e36004`). The `e9771r-*` rungs belong to the Backup `ms` and do not fit this lineage.
  `ms-lg` is the default Backup (owner decision 2026-12-10); `ms` rungs (e9768k, e9770r, e9771r) need their
  preset or `--cp-backup ms`.
- **E9773 (F31-H18 decided):** the writer of `0x194FD18` is `0x3FE3C0` only (single call site `0x3FDE22`);
  its 0xB→8 step (store `0x3FEA96`) needs `FUN_004001B4(0)` = 1, which with `0x194FD49 = 1` needs the notify
  flag `0x1A64467` set by handler `0x3FD4C8` on CP queue `0x928708A9` — the only CP sender is `FUN_00BF3C4A`
  (static handler table at `0xE82450`, a pin/CA-state monitor) and it never runs in the co-sim lineage (flag never
  set in the whole cold run). The retry driver is **SYS_EVENT code 2 through the indirect dispatcher
  `FUN_00504018`** (`SYS_EVENT START`, `blx r3` at `0x50408C`): event 2 ×101 in epochs 22038..22139 drove the
  100-cap retry to the `TIME OUT` log `0xF61E74`, after which nothing re-posts. Event 1 in state 0x13 with
  sub-state ≠ 8 is a dead end (mask `0x90001`; mailbox `0x11E1300` written once by boot init only).
  **Lesson:** the static caller census of a SYS_EVENT-registered handler is incomplete — `0x3FD7BC` has a third
  caller that only the run registers reveal (r14 `0x50408F`). Runs: `e9773-f1` (rung `e9772c-e34002`, all gates
  zero — the machine is parked from 34002), `e9773-c1` (bounded cold to 22500, `--trace cp`, 248 s).
- **Current stop (row F31-H19, no probe):** the producer of the LIF SYS_EVENT codes (2, 8, 9, 10) and of the
  pin/CA-state message is unknown; no re-drive exists after the timeout. **Next step:** find the registration
  call that subscribes `0x3FD7BC` to codes 1/2/8/9/10 (static: xrefs of the dispatcher's registration function /
  the handler-table writer around the SYS_EVENT infrastructure at `0x1E396C`), then one bounded cold run through
  22038..22200 with `regs=r0,r1,r14` on the post path `0x1E396C` to name the posting task. The window precedes
  every pinned rung, so a cold bounded run is required (reason recorded in the run note). One line, adapted from
  `notes/e9773/scripts/e9773_cold_run.sh` (WSL; put the new gate file with `0x1E396C regs=r0,r1,r14` in place):
  `$PY -m tools.research.a6700_gate_run --cold "E9773-H19: name the SYS_EVENT code-2 producer for the LIF handler; window 22038..22139" --preset e9772-head --qbin "$HOME/qemu-a6700-build/bins/lensdet-1521a1ee/qemu-system-aarch64" --cp-backup ms-lg --gates-cp artifacts/a6700-boot/gates/e9773_h19_gates.txt --watch cp:0x194FD10+0x10:w --trace cp --epoch 22200 --prefix e9773 --name h19`
- **E9774 (F31-H19 decided; the H19 discriminator's `0x1E396C` was the VDF notify ISR, corrected):** the
  producer of the LIF SYS_EVENT codes is the LIF module itself. `LIF_PostSysEvent 0xA7AC44(code, arg)` builds the
  message {wrapper `0xa7acb3`, 0, `0x3fd7bd`, code, arg} and posts via `SysEvent_PostMessage 0x503F14` into the
  self queue id **0x29** (LIF task block `0x194febc`); `LIF_Init 0x400CC0` + stubs `0xA7967E`/`0xA7AF22/2A` post
  codes 2/6/8/9/10 once at init; the 101 code-2 retries re-post from `0x3F9F48 -> 0x3FC20C -> 0x3FD404`
  (mount-error-check family) on the worker stack `0x1b06efc`. After the retry cap the chain stops: the park is
  firmware behaviour awaiting an external re-drive; in co-sim the lens is modelled empty and stable, so neither
  re-drive exists. Runs `e9773-h19` / `e9773-h19b` (bounded cold 22500, gates `e9773_h19_gates.txt` /
  `e9773_h19b_gates.txt`); helper scripts `h19_sends_window.py`, `h19_value_scan.py`, `h19_stack_owners.py`.
- **Current stop (row F31-H20, static first, no run yet):** the empty-mount LIF semantics — with `0x194FD49 = 1`
  the 0xB→8 step needs the CA-notify flag, and `FUN_00BF3C4A`'s 12-byte pin-state block has no known producer.
  **Next step (static):** `a6700_binsearch consts 0x194FD40 --cp` for the FD48..FD4B block, typed C of the writers
  of `0x194FD49/4A/4B` (does FD49=0 make `FUN_004001B4` return 1 — idle without the flag?), and the decode of the
  `0xBF3B9A/0xBF3C4A/0xBF3D9E` family (what feeds the pin-state block). Only if a device/board event is
  implicated: one bounded cold run from the same window.
  **DECIDED by E9775:** FD49=1 is the map-B retail value (item `0x1250007`, carried since E9446) and FD4A/FD4B
  start at 0 (item `0x51003A`), so the CA-notify flag is the only blocker of the 0xB→8 step. The producer is the
  CP board daemon: init `FUN_00BF17DE` on the E9437 boot chain via `FUN_0058CA84`, poster `FUN_00BF2A46` →
  CP queue `0x008F013A` (op mask from config blob `0x11C6BD0`; sole table reference `0x11C6BE0` → handler table
  `0xE82270`), handler `FUN_00BF3C4A` diffs the pin byte against snapshot `0x1A69195..99` and posts the CA-notify
  to queue `0x928708A9` on change. In co-sim the daemon is silent after boot — the park is correct modelled
  behaviour. Ledger: `Board_Config_Load`, `Board_Event_Post`, `Board_PinState_Handler`, `LIF_State_Clear_Init`.
- **Current stop (row F31-H22, progressed by E9778):** the AP-side mount/CA command family is
  **named** — the av-cam.bin front/CA key relay (`0x2FB2B0` -> queue `0x902808AD`; five senders:
  sub-commands `0x902808C1..C4` + ADC query `0x902802CB`) — and the CP command router is mapped end
  to end: `CA_Service_Vtable_Build 0xAF7E88` -> 0x47 router -> registered 0x49 handlers ->
  `CA_Command_Dispatch 0x465978` -> `CA_Command_Send_A/B` -> queue `0x901502C7` -> CA task (E9777
  chain). `Front_Key_Relay_Loop 0x5903D4` receives the relay on CP (telemetry only).
  **Next step (run question):** which of the five front sub-commands (or OptionInstall A/B) is the
  first in time on real hardware — a bounded run with a gate on av-cam `0x2FB2B0` (AP side) or CP
  `0x5903FE` (CP side) settles it; the per-slot command ids of the 0x47 router stay `[U]` until then.
  Ledger since E9777/E9778: `CA_Notify_Send`, `CA_Accumulator_Notify`, `CA_Task_Board_Handler`,
  `CA_Task_Loop`, `CA_Power_Request_Send`, `Board_Command_Loop`, `CA_Command_Send_A/B`,
  `CA_Command_Dispatch`, `Front_Key_Relay_Loop`, `CA_Service_Vtable_Build`,
  `Front_SubCmd1_Handler`.
- **F31-H22 progressed (E9780, static, no run):** the AP-side issuer is **named** — the five
  av-cam relay senders are mode-dispatch handlers of the **Front Resource MP** command family:
  `FUN_0x2F9268` registers six ids on base `0x82C40000`
  (`0x82C40153/02E1/046F/04D3/08B0/08C5` → handlers `0x2F9B78/0x2F9AE4/0x2F9C00/0x2F9D18/
  0x2F9A50/0x2F9DA0` → the five relay queues) from **`Front Resource MP Initialize`
  `0x2FB160`** in the av-cam LIRO init chain (entry `0x72388`). The concrete AP op is
  **`InfraMediaDetectThreadRM::SetRMDATAHold`** (libInfraMediaDetect.so, unstripped):
  `MWF::EventWrapper::SetSendId(0x82C40153)` + `SendAndRecv(len 4)` — the AP op waits; av-cam
  answers with the status byte at `[msg+2]`. `RM::Init` sends `0x80CF016D` instead, not
  constructed in av-cam (routes elsewhere, `[U]`). Remaining `[U]`: senders of the other five
  ids, MWF routing, and whether the co-sim AP stage starts the RM thread (run question).
- **F31-H22 progressed (E9781, static, no run):** the **CP landing is decoded** —
  `Front_SubCmd1_Handler 0xBF21C6` mode 1 (SET; `SetRMDATAHold` always sends mode 1:
  `mov w2,#1` + `strb`) locks `0xBFCB92`, dispatches `Front_RM_Hold_Dispatch 0x58BCB0`
  (hold kind `msg[1]` 0..3 → bits into `[0x10B9E88+0x14]`; `Front_Event_Slot_Set
  0xBFC9EE(7/8/9)` on the `0x16B2150` array), unlocks, posts
  `Board_Event_Post(2,0,4,0xC,msg+3,1)`; the slot checkers (14 sites in `0xBFCCxx`) have
  9 callers incl. `Board_PinState_Handler 0xBF3C4A` (E9777 CA-notify feeder) — **the
  AP→CP→board-pin chain is structurally complete and needs no model**. New ledger program
  **`ap:av_cam`** (user-authorized 2026-12-11): Front Resource MP family + six sub-command
  handlers named; CP ledger: `Front_RM_Hold_Dispatch`, `Front_Resource_State_Block`,
  `Front_Event_Slot_Set`. Remaining F31-H22 `[U]`: whether the co-sim AP stage starts
  `InfraMediaDetectThreadRM` and issues `SetRMDATAHold` (run question: gate av-cam
  `0x2FB2B0` or CP `0xBF21C6`).
- **F31-H22 decided (E9782, receipt-backed bounded cold run + static, committed):** the
  Board_Services_Register table (0xBF2288, 28 registrations) maps **all five** av-cam relay
  queues onto board-daemon handlers (C2 `0xBF2A22`, C3 `0xBF1D7A` shared with `0x90280312`
  + `Board_Event_Post(2,0,3,0xB)`, C4 `0xBF219E`, ADC `0xBF2066`; four of five call
  `Front_Event_Slot_Set`) — the C-family slot map is closed. Cold gate run **e9782-c1**
  (epoch 34800, verdict reached, icount 1.9e9): **0 hits** at `0xBF21C6`/`0x58BCB0`/
  `0xBF3C4A`, BOARD_POST 12 boot-only hits, control 6198 hits; the AP app stack runs without
  an SD fixture — **the co-sim AP never issues SetRMDATAHold in its boot window** (bounded
  negative). Chain structurally complete, no model needed; boundary recorded.
  **New row F31-H23 (open):** SD/media-detect activation run (sd-slot + fixture à la M0/E9461,
  same gates) would exercise the chain for the first time.
- **F31-H23 progressed (E9783, runs e9783-c1/c2 + static, committed):** the M0 SD contract
  was activated in co-sim — still 0 hits at the C1 landing. Root cause: the
  `cp-front-media` stand-in lives in the **cp-peer stub path** and is inert in co-sim
  (cp-peer off, real CP; stage gate 2<3). The **real CP trigger is decoded**:
  `Front_Media_Event_Handler 0xBFABAA` (registered callback) copies `msg[0x10..0x13]`
  (EnFlag, rm1..rm3) into media state `0x19D71D4..DA`, switches on the slot-family event
  state (1/2/3) and sends via `Front_Media_Notify_Send 0xBFACAC` (AP qid `0x8028017C`,
  then `Board_Event_Post` op 0x13). Tool fix (user-authorized): `a6700_gate_run --sd-card`
  (+test). Open: the CP hardware source behind the media event (sensor GPIO/register) —
  model it in the CP machine, or record the boundary; the AP-side fixture alone cannot
  fire a CP-originated notify.
- **F31-H23 progressed (E9784, static, committed):** the board-event dispatch furniture is
  named: `Front_Media_Event_Handler 0xBFABAA` = table entry `0xE822A4` of the handler
  table `0xE82270` (blob `0x11C6BD0`: op masks, 7 records); event rides transport queue
  `0x92A2482F` (copier `0xBF12CA` registered at `0x58B48C`, tags
  `0x9200111/0x9200114/0x9200125` -> board state `0x1ACDD3C..` -> re-post `0x8F013A`);
  event state = slot byte `+0x0D` (reader `0xBFCC66`); RM-hold guard `0x1ACDE30` from
  config key `0x28001F==3`. Remaining links (next round): the hardware source posting the
  tagged messages (22 candidate sites of `0x92A2482F`) and the `0x8F013A` consumer
  dispatching via the `0xE82270` table.
- **F31-H23 progressed (E9785, committed):** the dark chain is explained - the M0 SD
  recipes (`g30`/`g35-opts.txt`) are **AP-only** (`cp-peer-stage=3`), the stand-in was
  never exercised in co-sim; the c2 AP media layer does reach `/nondev/rm2` (udtr x4,
  MIRA host line, `rep_shooting`); the card-detect counters are `LOG_UNIMP` (invisible
  by default - absence is no evidence). **Next round: the scoped model decision**
  (emulators, opt-in default off): co-sim front-media emitter - one-shot timer when
  `cp-front-media>0 && cp-peer off`, publishing the E9453 7-byte notify the way a real
  CP post would (ring entry into the shadow + existing bell path).
- **F31-H23 corrected + progressed (E9786, committed):** the E9784 transport reading is
  superseded — `0x92A2482F` is a **sync service mailbox** (alloc `0x28` -> descriptor-
  pointer command `0x920111/114/125` -> call `0xBCFBBC` -> result -> release; no
  `osal_snd_msg`; c2 telemetry 277761 records: **zero sends**), `0xBF12CA` is the
  `Board_State_Query_Service` copying board state `0x1ACDD3C..` OUT, and the querier
  `0x3FD7BC` is the **LIF sub-state machine itself**. E9784 [U1] dissolved; the single
  open link: the `0x8F013A` consumer / `0xE82270` table dispatcher and the media-message
  source (`msg[0x10..0x13]` to `0xBFABAA`). User authorization 2026-12-11: model
  contracts may be implemented directly, **default-on allowed**.
- **F31-H23 progressed (E9787, committed):** the dispatcher [U2] is closed —
  `Board_Monitor_Task 0xBFC908` (periodic) runs `Board_Input_Scan 0x58C2B0` (diffs
  input words `0x1A11Exx` vs `0x1A11Fxx` → slot events + `Board_Event_Post`
  0x95..0x9A) and pair-table dispatch routes A `0xBFC306` / B `0xBFC644` over
  `0xE82270`; `Front_Media_Event_Handler 0xBFABAA` = **route-B entry at pair index
  6**. Single remaining link: which input word carries the media/card state and
  what hardware writes it.
- **F31-H23 progressed (E9788, committed):** guard/setter family byte-complete —
  slot `0x16B2150`: +0 pending (`0xBFC9EE`), +1 route-A guard (`0xBFCA2E`), +3
  route-B guard (`0xBFCC1A`), +0x0C retry (`0xBFCB9E`/`0xBFCBC2`), +0x0D state;
  input `0x16B2570`: +0/+1/+2 (`0xBFCAC8`/`0xBFCAA4`/`0xBFCB1C`). Blob 7 records =
  HW-resource **mode** records (`0x590784`), not slot mapping. Remaining: arming
  setter for +1/+3 + input-state writer (pointer-computed, no constant sites).
- **F31-H23 progressed (E9789, committed):** the model contract is **implemented and
  fires** — emulators `1aadf24` adds CP property `cp-front-media` (ms; slot-6 bytes
  `0x16B21B0`/`B3`/`BD` + route-B buffer `0x10BA3C0` + `error_printf` receipt);
  `--sd-card` passes `cp-front-media=16000`. Finding run `e9789-c1` (34800 epochs):
  receipt lands; coverage shows the daemon init ran to completion (`Board_Config_Load`
  ×1, `Board_Services_Register` ×1, `Board_Event_Post` ×12 at boot) **but no block of
  `Board_Monitor_Task 0xBFC908` ever executes — the task body is never scheduled** in
  the co-sim boot (4/4 gates zero, control 6198). Statics: Route B's only caller is the
  monitor task; `0xBFC909` = **vtable slot 1** of interface table `0xE82790`; daemon
  init `0x58CA84` (named `Board_Daemon_Init`, posts 0x9F/0xA0) calls the undecodable
  `0x58FD38` region via `blx` = the task-creation candidate. Single remaining link
  (supersedes the E9788 setter [U]): **what creates/schedules the monitor task**
  (created suspended and message-woken? capability flag?). Next probe: gate the
  interface-query region (`0x58FD94`/`0x58FEA8`) at boot, or trace which object owns
  vtable `0xE82790`. Note: the RAM watch cannot see `address_space_rw` writes by
  construction — an observation gap, not a failure proof. QBIN for the contract:
  `/home/simon/qemu-a6700-build/fm-e9789/qemu-11.1.4/build/qemu-system-aarch64`.
- **F31-H23 progressed (E9790, committed):** the E9789 scheduling [U] is
  **dissolved** — `Board_Monitor_Task 0xBFC908` is **service #1** of the
  receive-driven `Board_Daemon_Task 0x58FD94` (static task-table entry
  `0xE906CC` in `0xE9049C`; `osal_rcv_msg_tmo(0x902804B6, buf, -1)`; state word
  `0x19D7244` indexes the 16-entry table `0xE82790`, #0 = panel update).
  `0x58FD38` (init's `blx` target) is **ARM-mode** readiness code — mixed-mode
  firmware, the E9789 "undecodable region" was a Thumb misread. Sole wake
  producer `Display_Info_Msg_Send 0x73218C` (callers vcom-init `0x2343E8`,
  display interface `0x730BBA`, callback `0x731F68`) ran **once** (boot info
  message): e9789-c1 coverage shows the state machine ran exactly one cycle
  then blocked — the contract armed slot bytes but **never woke the daemon**.
  Single remaining link: the hardware wake trigger behind `0x730BBA`/`0x731F68`
  and the hardware-faithful wake delivery for contract v2 (osal queue internals
  vs. the real firmware trigger path).
- **F31-H6 DECIDED by E9793 (receipts + code reads, no new run):** the
  `cp-vph-pnl-frame` contract accepted at [I-strong]; e9792-c1 receipts show
  constant 16.683 ms frames (59.94 Hz = 54 MHz / 900 900 — the E9648 clock
  model receipt-confirmed end to end), VFC2 counting one per frame, unit-2
  input 15 set. The default-on flip is anchored in `instance_init` (owner
  decision 2026-12-10) and the DEFON drop never fires with the defaults.
  Camera discriminator not performed (no camera access) — recorded as
  unavailable. Residual [A]/[U] items accepted as not rung-relevant; the
  physical input-15 wiring stays open at F29-H5.
- **F31-H13 DECIDED by E9794 (static decode, no new run):** the
  `cp-camv-sync` camera generator clock is **27 MHz** — anchored by the
  firmware's own camera V timing record (`FUN_00b0b746` via `FUN_00b0b682`
  holds 33366 us = 900,900 / 27e6 and reproduces all three C9366 fields).
  E9648's 54 MHz reading is the VPH_PNL/RECV output side (same period word,
  different domain: 33.366 ms camera vs 16.683 ms output). The input-22
  prescale alternative was considered and set aside. Camera discriminator not
  performed (no camera access). Emulators `da38918` upgrades the
  `CP_CAMV_CLK_HZ` comment (comment-only). Residual [U]/[A] not rung-relevant.
- **F29-H10 progressed by E9795 (static decode, no new run; row later decided by E9797):**
  the unit-2 router walker `FUN_006A78A6` reads each 5-word header as
  `(A, B, C, record_ptr)` — records bind by the ptr field, not index — so
  **input 16 ↔ record `0x16E7088` ↔ sys-event 1** (stub `0x6A789A`) on unit-2
  **channel 5** (A&7=5), enabled by unit-2 enable 0x7D bit 5 → **armed at boot**
  (confirms E9644 [O] at the record/channel level; input 15 ↔ `0x16E7074` ↔
  sys-event 0 unchanged from E9779, only the header word-order description is
  corrected). Firmware enables VPH_LINE with the same period word 0x800DBF23 as
  VPH_PNL (e9792-c1 receipt `+0x9a8 = 0x800dbf23`); the model logs it "log only".
  [I-strong] contract: VFC3 counts VPH_LINE frames, input 16 raised per tick
  (E9644 s2). **Model NOT implemented** — deferred by the row's discriminator (no
  row depends on input 16; the sys-event-1 effect is inert in co-sim). Implement
  mirroring `cp-vph-pnl-frame` (second VPH tick on `0xF54109A8`, VFC3 MAIN_L
  increment, `cp_vphs_set_status(vph,16)`) when a row needs input 16.
- **F29-H5 progressed by E9796 (static decode, no new run, row stays open):**
  the PBL AIC port-name tables behind input 15 are **located** — a chip-wide
  debug string table (VA `0xFA3B53..`) plus a **258-entry pointer table**
  (VA `0x10E50D4..0x10E54DC`). The eight VPH pins are
  **G13_VPH_R{1,3,4,5,7,8,9,10}** (indices 233-240) plus a DCD_IP_VPH_R set.
  The router addresses input 15 as **(group 2, channel 15)** (B=0x4F=2·32+15)
  while the VPH pins are group **G13** and the table has 258 entries vs 32
  router inputs, so [I] the router numbering is **separate** from the AIC index
  and the input-15 source is a **hardware mux config, not a table lookup** (why
  E9779 found no reader). [U] narrowed (source is one of eight G13_VPH pins;
  tables located; link is a mux) not resolved. Pin naming, not gating.
- **F29-H10 DECIDED by E9797 (model implemented default-on + e9797-c1 discovery run, `RUN_EXIT=0`; supersedes the E9795 deferral):** the `cp-vph-line-frame` model is implemented in `sony-a6700-cp.c` (emulators, default-on, `CP_DEFON_VPH_LINE_FRAME = 1<<6`) and the run receipt confirms the contract end to end — it advances MTG **VFC3 MAIN_L `0xF54114BC`** (low 24 bits) and pulses **unit-2 input 16** per VPH_LINE tick, riding the shared `cp-vph-sync` tick [A] (VPH_LINE shares VPH_PNL's period word 0x800DBF23). e9797-c1 (`--preset e9772-head`, `--epoch 34800`, QBIN `fm-e9789` sha `dbbf7561…`, `--cold`; `--gates-cp`/`--trace` omitted per F-100 — the model self-logs to CP stderr): `VFC_EN 0x28d` bit 3 set (matching the boot-init enable at `0x671C5E`), **VFC3 counts 1:1 with frames** (frame 2000 → `0x7d0`), frame period exactly **16 683 333 ns = 59.94 Hz = 54 MHz / 900 900 clocks** (E9648 clock model receipt-confirmed), **input 16 raised every frame** (channels 0x20 = channel 5, status 0x60 then 0x64) per E9795. Row → `supported`. Reverses the E9795 deferral under the owner model-contract pre-authorization + emulators AGENTS.md section 10. Physical wiring behind input 16 (exact VPH_LINE source pin, DevPanel-row-1 consumer) stays open at F29-H5. **Option manifest not regenerated** — `options_manifest.py` is pre-existingly broken by `cp-front-media`'s invalid `[contract]` tag (E9789); the `[contract]`→`[param]` fix is deferred to a dedicated round.
- **F29-H4 REFUTED by E9798 (static decode, no run):** `SystemCmdPinRequestDisconnect` (P3) is
  registered-but-dead command plumbing in cpapp-b.bin and cannot release the parked 0x0119 entry. The
  vtable `0xE85B48` (slot 5 = the execute wrapper `0x5A542C` carrying the ungated tag-2 walk `0x5A5512`)
  is materialized only by the load-time initializer `0xC1244E` into registry slot `0x19DA1B8` (array
  `0x19DA18C..0x19DA1F0`; descriptor table `0x11C6E30` entry index 10); no object-construction site
  exists (consts `0xE85B40` = 1, `0xE85B48` = 0), the descriptor getter `0xC12436` has zero direct
  callers, and the registry consumers are lookup infrastructure only (`FUN_00C0EA54`, `FUN_00C0EAB4`).
  This corrects the E9643/C9278 "singleton" reading and resolves E9643/C9279's [I] "sender is a
  SystemFactory lookup": no runtime lookup sends it. With P3 eliminated the live release-capable walks
  reduce to **P1** (DevPanel execute `0x1F8884`, gated by `[[fb+4]+0x30]` — resolved by the
  `cp-vph-pnl-frame` counter model, E9644/E9793) and **P2** (SystemCmdSysv execute `0x1F5910`, ungated).
  Residual [U] (narrow): register-indirect dispatch and AP-side/dynamic senders not fully excluded.
- **Option manifest FIXED and regenerated by E9799 (tooling round, closes the E9797 deferral):**
  the `cp-front-media` description tag `[contract]` (the only invalid tag in a 167-tag scan) became
  `[param]` in the emulators checkout; `options_manifest.py` regenerates `a6700_options.json`
  (`cp-front-media` -> param, `cp-vph-line-frame` -> model now in it; `--check` passes). Frozen
  rebuild `bins/tagfix-e9799-4066c806` (sha `4066c806…`, emulators `d28b5af` + the tag edit) and
  consistency run **e9799-c1** (preset `e9772-head`, `ms-lg`, sd-card fixture, epoch 34800, `--cold`,
  exit 0, 0/12 checks failed) reproduce the e9797-c1 receipts byte-identically modulo ns timestamps
  (front-media arm; 29 VPH_LINE lines; VFC3 MAIN_L 1:1; period exactly 16 683 333 ns). Record:
  [E9799](../evidence/9799-a6700-the-cp-front-media-contract-tag-is-fixed-to-param-the-option-manifest-regenerates-and-the-tagfix-binary-reproduces-the-e9797-c1-receipts.md).
- **F29 next boundary (after E9803):** the frontier statement blocker is met (E9644: AP leaves
  AWAIT<1> with `cp-vph-pnl-frame`); **F29-H1 is closed `not-reached` by E9803** (static: the
  owner vtable `0xD32E50` of the four `+0x5C` readiness stores is never constructed or stored in
  any shipped CP image — 0 movw/movt pairs, 0 whole-file LE literals in `cpapp-b.bin` and 9
  siblings, 0 ghidra-space xrefs; the nearby `0xD32E04`/`0xD32E2C` constants are table
  dispatches — so the stores are statically unreachable and no rebuilt accessor exists; with H2
  held and sufficiency shown, no progress depends on H1. Record:
  [E9803](../evidence/9803-a6700-f29-h1-is-not-reached-the-owner-vtable-0xd32e50-is-never-constructed-in-any-shipped-cp-image.md)).
  Remaining open rows are F29-H5 (input-15 physical mux wiring — narrowed by E9796, pin naming
  not gating) and F29-H7 (a CP-side K = 3 producer — AP writes K = 0 in every mode, E9622).
  No run is implied by any of them today.
- **F31-H24 OPENED by E9800 (static, no run): the display update-request producer is scoped
  outside the scanned AP set.** Whole-tree `a6700_binsearch qid` of `usr_full`: 0 pairs of
  `0x902804B7` (appFw.so's 22 lone low halves stay unpaired at window 32); `av-cam.bin`: 0 sites —
  and av-cam is **excluded** because it builds the sibling CP relay qids `0x902808AD`/`0x902808C1`
  as constants (the E9780 relay/handler sites); `vmlinux.bin`: 0 sites. The av-cam `0x4B7` key
  sites (families `0x4A7/0x4A8/0x4B7` at `0x1033D40`, `0x2A6..0x4B7` at `0x21A190`) post AP-local
  report records to `0x8F013A` (packer `0x1033980`, post helper `0x1033818`, header `{2, 0x283,
  type, 0x10}`, service `0x910042`) — a different ID space. The CP wake producer's caller
  `0x730BBA` is a bare display-service vtable entry, so display operations enter the CP as
  dispatched commands. Ranked candidates [I]: sub-micro (the L3 lineage names sub-micro `ObjPower`
  `0x0059000E` as an external producer class; no sub-micro firmware is a repository input), a
  run-time-built AP qid (needs an AP osal send-waist gate), or a CP-internal relay. Next:
  name the CP-side router behind the display-service vtable (`CA_Service_Vtable_Build 0xAF7E88` /
  the 0x47->0x49 router is the family precedent). Record:
  [E9800](../evidence/9800-a6700-every-ap-image-is-negative-for-the-display-update-request-qid-0x902804b7-and-av-cam-is-excluded-by-its-own-sibling-qid-constants.md).
- **F31-H24 PROGRESSED by E9801 (static, no run): the CP-side dispatch is named end to end.**
  `Board_Command_Loop 0x2341EC` (recv on `0x901502C7`) -> dispatcher `0x234768`
  (five words into global `0x01258C00`, `tbb` over msg byte 0, 50 cases) ->
  resolver `0x2347CE` (index bytes `[0x16EFDDE]`/`[0x16EFDFB]` into the
  multi-level handler table `0x00D324CC`, `blx` handler; the display vtable
  pointers `0x10C77DC..` sit at the level-1 base, interface entry `0x730BBB`
  at `0xD324B4`). `0x731962` decoded: the wake gates `0x1A17846/47` are set
  **only on a successful recv from `0x902804B7`** (empty poll -> status
  `0x148`) — the queue delivery is the single open link. E9791's index bytes
  corrected in place (`DEA/DEB` -> `DDE/DFB`). Next: the CP uipc/link
  receive dispatch (frame -> queue-key routing; the `osal_qid` hook
  `[0x19CA468]` is the lead) and the AP-side display command family carrying
  destination key `0x04B7` (module `0x028`). Record:
  [E9801](../evidence/9801-a6700-the-cp-side-dispatch-from-the-ap-command-queue-to-the-display-service-is-fully-wired-and-the-wake-delivery-to-0x902804b7-stays-the-single-open-link.md).
- **F31-H24 DECIDED by E9802 (static, no run; boundary branch of the
  discriminator satisfied, row -> `supported`):** the delivery mechanism is
  named and every candidate is eliminated. (1) Delivery (E9425 re-cited,
  CP-side consistency checked): the CP receive thread `0x55F42C` posts from
  the AP slot `dst` field (`+0xC`) into a queue **lazily created** by
  `0xBCF53A` - no CP-side registration exists or is needed. (2) Typed decode
  (Ghidra assert-string recovery): appFw.so's 22 lone `0x4B7` sites are a
  `ds_screen_id` (`scr7251_0005_controller::open_screen`, clusters
  `0x23554D0/E8/F0` + `0x2D34F84/9C/AC`) or FTP ids
  (`infra_wrapper_mpr::set_ftp_transfer_target`) - **not queue keys**; the
  CP's two lone sites are an id switch/lookup (`0x20F7BE` -> `0x6DE39A`) and
  a log id (`0x2B0BC6`). (3) No data literal `B7 04 28 90` exists in the SD
  fixture, cp-fw overlays, av-cam.bin or vmlinux.bin (control consistent). (4)
  av-cam's osal stubs are load-time-resolved LIRO imports (`br x2` via the
  table at `[base+0x20]`) - the transport is host-side (appFw `osal_snd_msg`
  -> pcie-if.ko, E9416/E9422). No repository input constructs a send to
  `0x902804B7`; the producer lies outside the scanned inputs (AP kernel UIPC /
  host osal run-time routing [U], sub-micro firmware, or run-time config).
  Advancing the wake needs sub-micro firmware, a kernel UIPC routing decode
  (new frontier), or a camera observation; a default-on fabrication stays
  rejected (E9791), a fenced probe and an opt-in `standin-*` do not (see
  "Current frame-path blocker" at the top). Ledger: `LIRO_Import_Table_Base` (ap:av_cam),
  `scr7251_0005_controller_open_screen` (ap:appfw). Record:
  [E9802](../evidence/9802-a6700-the-delivery-mechanism-is-named-and-every-0x4B7-candidate-is-typed-decoded-as-a-non-sender-the-producer-is-proven-absent-from-every-repository-input.md).
- **F31-H23 DECIDED at the E9792 follow-through (modelled boundary, status
  `supported`):** the chain is structurally complete and contract-armed;
  every CP-side link is named (E9782-E9790); the hardware-side bytes are
  written by the implemented `cp-front-media` contract (E9789, emulators
  `1aadf24`); the input arrays are template-initialized by the board daemon
  at boot (E9792). The daemon advance is a display-service stimulus: the wake
  producer `0x73218C` is gated by `0x1A17847`, whose setter `0x731962` is fed
  from the IPC/UI layer (queue `0x902804B7` has no static sender, E9791);
  on real hardware that activity accompanies UI operations, and the co-sim
  AP UI stack is idle at the `/ #` prompt (L3 producers not connected), so no
  wake ever arrives. Corrected 2026-12-11: three things were conflated here.
  A default-on fabricated wake or reply is not allowed. A fenced probe that
  forces the wake gates once is allowed (a lead only, never evidence). An
  opt-in `standin-*` delivery with the decoded message format is allowed
  (root `AGENTS.md` section 4), never default-on. Building a full osal
  message on the host is costly (E9791), which is a cost and not a
  boundary: the probe pokes the gate bytes instead. The idle AP UI stack is
  the current frame-path blocker, not a different frontier (see "Current
  frame-path blocker" at the top of this file).
- **F31-H23 progressed (E9791, committed):** the wake plumbing is named —
  `0x902804B7` is the display update-request queue (receiver
  `Display_Update_Req_Poll 0x731962` sets the producer gates `0x1A17846/47`;
  **no static sender** — the IPC/UI layer feeds it; UI resolver `0x2347CE`).
  osal injection as a model is **rejected** (dynamic heap + radix registry
  `0x11DF8D0` + locks = deep OS emulation); a fenced probe on the gate bytes
  and an opt-in `standin-*` stay allowed (corrected 2026-12-11). Input record `0x16B2570` complete: +0 state
  (reader `0xBFCAC8`, clear `0xBFCAA4` gated +1), +2 enable (setter
  `0xBFCADE`/clear `0xBFCAFC` gated +3), +3 operating gate, +4 flag
  (`0xBFCB34`/`0xBFCB52`/search `0xBFCB6C`); the +0 state writer stays [U].
  Dispatch is monitor-only. **Modelled boundary recorded:** real-hardware
  wakes come from UI operations; the co-sim AP UI stack is idle (L3 producers
  not connected) — contract v2 needs a real hardware trigger (input
  writer/ISR), AP-side UI activity (L3 frontier), or stays bounded.
- **F31-H23 progressed (E9792, committed):** the input-state-writer [U] is
  **resolved for boot** — finding run `e9792-c1` (watch `0x16B2570+0x1D0`,
  34800 epochs): the array is template-initialized by the board daemon,
  `Board_Daemon_Init 0x58CA84` → `Board_Records_Install 0xBFCE40` →
  `Input_Record_Template_Install 0xBFC9B8` (slot array `0x16B2150` ←
  `0xCE0E80` 0x420; input records `0x16B2570` ← `0xCE12A0` 0x1D0), then
  `Input_Record_Commit 0xBFBD54`. Watch values match the template byte-exact;
  entries 11/13/50 start state=1 (50 = 0x32 GPIO port-1). Runtime setter
  family: 0 hits, stays [U]. **Correction:** the watch stream is `watch.bin`
  (WatchRec 48 B), not `rbw.bin` — E9789 corrected in place; contract
  `address_space_rw` writes still bypass the TB hooks. The E9791 wake boundary
  stands.
- **F29-H5 progressed (E9779, static, no run):** the unit-2 router record table of cpapp-b.bin is
  decoded — init `FUN_006A7FE0` (six 0x14-byte records at `0x16E7038..0x16E709C`), record
  `0x16E7074` (input 15) header `(0x16, 0x4F, 1)` with handler stub `0x6A7894` =
  `VDF_SysEventNotifyIsr(0)` — sys-event 0 confirmed at handler level (E9626 beam holds);
  walker `FUN_006A78A6` arms records via `FUN_00795736`/`FUN_00795698`, which write
  `DAT_00D4E3EC[port]`: channel select `+0x40+4*ch := B%32` (**15 exactly**), input enable
  `+0x60+4*sel`, mask `+0xc` / enable `+0x10`. The emulator `cp_vphs_set_status` tests exactly
  `u2[0x10]/u2[0x40+ch]/u2[0x60+in]` — the device contract is verified register by register on
  both sides (claim C9389); the model needs no change. Remaining `[U]`: the physical PBL AIC
  port name behind input 15 (name-table reader not found; `0xDE5xxx` literal hits are an
  unanalysed data region — FP pattern); pin naming is not gating for co-simulation.
  Ledger since E9779: `Unit2_Router_Record_Init`, `Unit2_Router_Record_Arm`,
  `Unit2_Irq_Controller_Program`, `Frc_Channel_Select_Write`, `Frc_Input_Enable_Write`.

Earlier state (E9767):

- From rung `e9590` the AP starts the rec-still transition at about epoch 35105 and sends the live-view SetPath; F31-H9 and
  F31-H10 are refuted (they held only for the window 81501..84000).
- Without a camera V model the AP stalls on the CP reply of command 0x409D (F31-H12). The opt-in model `cp-camv-sync`
  (emulators `0724702`, default off, contract and labels in E9767 section 4, row F31-H13) supplies the camera V event on
  event unit 0. Run with `--cp-opt cp-vph-pnl-frame=on --cp-opt cp-camv-sync=on`; binary `bins/camv-d6ea5f05`.
- Earlier stop (run `e9767-c3`, F31-H14): the AP blocks in the capcon request 0x3003 (`0x3598A84` -> `0x360278C`) sent at
  about epoch 35342; the CP capcon sequence accepts it and never makes a reply pending.
- E9768 identified the writer of the pending reply ID at `0xB03010`. See F31-H14 above.

## Live camera data (E9566, 2026-12-06): start here for live-state work

Summary: [FINDINGS.md](FINDINGS.md) section "Live camera state"; map: `python -m tools.research.knowledge_map query E9566`
(entity `source.a6700-live-state`, claims C9123-C9128, frontier F04, hazard H27). The captures are the owner's own
and git-ignored (`artifacts/dumps/a6700-live-2026-12-06-state-3/state/`; state-2 is the earlier run without
app-process maps); another researcher captures their own body with `a6700_jiritsu_dump --state`
([A6700_DUMPING_GUIDE.md](../A6700_DUMPING_GUIDE.md) section 6). Compare with an emulator console capture:
`python -m tools.research.a6700_state_compare` (first result: E9566 section 8, leads L1-L5 in FINDINGS).
The next emulator run made for any question also types `cat /proc/interrupts /proc/modules /proc/mounts` and
`cat /proc/<im.elf pid>/task/*/stat` on its console so the comparison is like for like (no run for this alone).

## Owner rules for the next session

- **Standing authorization (owner, 2026-12-12, given in German, English rendering): "You have my
  go for everything. Just not for things on the real camera."** Every simulator-side action is
  pre-authorized without a per-incident yes: probes, runs, model contracts and model decisions in
  the emulators checkout, stand-ins, and the frontier chain work. **Real-camera access is
  explicitly excluded** and keeps the root `AGENTS.md` rules and the per-incident go-ahead
  requirement of this section.
- Never run the full test suite; focused test modules only.
- **No real camera access without a new owner go-ahead recorded here with date and wording.** Each go-ahead covers one
  run; power-cycle the camera before every run and never start a second run in the same boot (hazard H27).
  - Used, 2026-12-06 (given in German, English rendering): "One run of `a6700_jiritsu_dump --state` on the ILCE-6700
    authorised, without `--state-input-modes`. No further camera access." Run state-2 (E9566 section 6).
  - Used, 2026-12-06 (given in German, English rendering): "While the dump runs the gallery is shown with a photo; you
    may start the second run, then I will look again." Run state-3 (E9566 section 7).
  - Open after state-3: its helper-file cleanup is confirmed only by the pre-check of a further run (E9566 section 9).
    The tool's own cleanup check has never succeeded on this body; `cleanup.verified: false` and exit 1 are expected.
  - `--state-input-modes` (writes the `input.ko` print mode) needs its own go-ahead, and only after the timeout of the
    `liro_adc`/sub-micro synchronous requests is decoded or a hung query can no longer block the worker's stop file
    (E9566 section 4.1). A Backup read from process memory is a separate step with its own go-ahead; `im.elf` maps
    its large ranges from `/dev/mem`, so that path is not exempt from E0647 (C9126).
- Make as few emulator runs as possible (owner, 2026-12-02): they cost the most wall time. Answer
  from existing data first (earlier rundirs: `uart0.log`, runctl and gate logs, CP/AP logs;
  `artifacts/a6700-boot/analysis/notes/<E-ID>/`; evidence records; Ghidra; `cpmap_query`). When a
  run is unavoidable, put all gates and plugins into one run, load a snapshot or ladder rung instead
  of a cold boot, and reuse an existing observer-free control when it already covers the claim.
  Every record lists the runs it made and why each was needed.
- Forward from the last working snapshot (owner, 2026-12-02; used by E9551-E9553): no separate verify or control runs;
  every run is also the run for the next question. Load the latest frontier rung, run forward with
  all gates needed, and take rolling snapshots during the run (at milestone gate hits or every N G
  instructions); the last one before the new stall becomes the next rung. Plugin gates
  (`pc_gate_trace`, `loop_watch` report) are observer-free under E9211 (only gdbstub and
  single-stepping are not; E9516 measured gated and ungated runs byte-identical), so a gated run is
  the control. A rung is checked by the next run that loads it (its log up to the blocker must match
  the run that made it), never by an extra run. Pin each rung's identity (binary, overlays, opt-ins,
  icount); a change that acts before it invalidates it, and the next needed run rebuilds it.
  Definition and reuse: docs/A6700_SESSION_SETUP.md, `artifacts/a6700-boot/ladders/`.
- RAM is not a blocker: never limit or skip QEMU runs over memory.
- Minimum QEMU runs: static first, one run per question, no routine flag-off controls or second seeds; a rerun needs a
  one-line reason in its record.
- Builds: incremental in an existing private tree, then an immutable copy in `~/qemu-a6700-build/bins/<id>-<sha8>/` with its
  plugins in `artifacts/a6700-boot/plugins/<id>-<sha8>/` (FINDINGS (e)).
- AP-only runs start from a snapshot ladder (auto start; `--cold REASON` otherwise). Co-sim runs auto-start from a pair rung
  (E9413) after one cold `--pair-save` run per QEMU build (about 2.3 min; saves about 102 s per later run). Use
  `--stop-at-epoch` for bounded co-sim runs; `--cold REASON` needs a reason.
- GIC debug prints are off by default; set `A6700_GICDBG=1` in the run environment to get them (E9427).
- Long runs start detached with a wall cap above the need (lockstep co-sim with traffic: about 60 s wall per guest second).
  Stop with SIGTERM (never SIGKILL on a runner), verify with `ps`.
- Each parallel agent gets a reserved E-ID/claim range; only the consolidation agent writes status, FINDINGS and this file.
  Every agent that changes a device contract updates its INVENTORY row in the same change.

## Where each track stops (details and sources in FINDINGS (c))

| Track | Stop point | Run of record |
| --- | --- | --- |
| M0 AP-only (zero-sync stand-ins, **PROBE**) | **E9444 (`zs11-r1`, binary `bins/g24-05768c7b`, ladder `ap-g24`, opts `g24-opts.txt`): first firmware-rendered OSD content frame, draw #46 = shooting-screen OSD, 86 draws, 81 non-zero snapshots, 25 LDEC jobs.** PNG (git-ignored): `artifacts/a6700-boot/zs11-r1/scanout/surf0-c0045-draw0000000000000046-640x480-rgba4444.png`. Stand-in CP replies, blend byte order [A]: not a fidelity claim. Refused: texture format `0x21`, CME blend fills `0xB01` 1/3; async completion not modelled | E9444 `zs11-r1` |
| M0 AP-only input and UI (**PROBE**, stand-in CP replies) | **E9445 (`zs12-r1`):** OSD complete: 110 draws, 0 refused, decoded blend/glyphs, double-buffered OSD A/B (0x40F/0x40E), presented frame = NTSC dialog. **E9448-E9450:** AP hardware keys via opt-in `ap-keys` (ADC/GPIO levels, `input.ko`'s own scan); NTSC dialog dismissed, drive-mode menu navigated; opt-ins `cp-osd-bound`, GPE zoom sprite. **E9451/E9452 (`menu3-r1`, binary `g32-77d623be`, ladder `ap-g32`):** front-key service `0x90280132` (AP->CP sync query) with the `cp-front-key` stand-in, hash-pinned key-table overlay (`tools/research/a6700_backup_keys_overlay.py`), GPE texture wrap: main MENU opens, 7 pages navigated, MENU back, PLAY no-card screen; 1,766 draws, 0 refused | E9445, E9448-E9452 |
| CP key/dial scan (static, E9447) | The CP does not scan UI keys; it pulls only mode dial and drive mode (own PBL ADC) and the EV dial pair via AP queue `0x00410025`; UI keys are AP-side. Producer behind `0x90280132` still [U] | E9447 |
| **M0 co-sim past `init_hdmi` (E9516-E9553, [A] overlay + opt-in `cp-mtg-recv-tick`)** | **E9551 (`e9551-r2`, binary `bins/mtg-e9551-1853a081`):** ADF mode 2, the parked `0x032F`/`0x0304` frame drains, the CP replies, the AP leaves `init_hdmi` and reaches the first screen request, boot presenter, redraw, `drawFramebuffer` and an OSD present (640x480). **E9552:** the Icdt q=5 refusal is a side effect. **E9553 (OPEN): the AP UI main thread stalls in `scr0039_boot_controller::process_power_on` for type-3 event `0x01000081` (`process_event` hit 3 at plugin icount 569,238,642); `model_future::wait` 0 hits; the last blocking primitive is ungated.** Frontier rung `e9553-e29500` (saved by `bins/mtg-e9552-25e5b486`, about 70 M instructions before the stall [I], not yet loaded) | E9516-E9519, E9550-E9553 |
| **M0 co-sim past the capidtbl (E9507, E9513, [A] overlay)** | **E9513:** with map-B value `0x8_09000000` as map-A item `0x00FA006C`, capsrv `0xE5` passes `0x5816d2`, the op-1 reply reaches the AP, `mpr::Init` completes (capidtbl/memory/dbg), no CP exception in 60 s; **G2 not reached: AP in cold-boot step `0x323A450` (resolved by E9516: it is `init_hdmi`; see the next row)**. E9507 (stop with the old [A] value): NULL store at `0x5816d2`; `tsk_final` is the shutdown finalizer | E9465, E9507, E9513 |
| M0 co-sim (real CP, earlier) | G1 only, G2 never, 0 draws. All 55 AP request bodies reach the CP (E9424); **E9446 (M6f-M6i): the real CP answers request A (`+4 = 3`), request B and cmd 4 (`{4, 0}` x2)** after the [A] map-A overlay carries the touch-panel ids, blob `0x01250005` and the LENS_DATA area (`make-mapb --grow-block0`); the LIF server fault was fixed by those Backup items; no CP exception for 40 s; the AP still stops at G1 (G2 0 hits). Earlier: E9437-E9439 (OptionInstall/LIF never started; group-`0x29A` ids; adam-stub REFUSE at epoch 7238 in the Adam-only overlay) | E9437-E9439, E9446 `m6i-r1` |
| M5 link transport | Closed: pull + defer + bell-out + latch, head 35, 46 pulls, 0 Oops to 40 s | E9412 `m5e-r2` |
| M4/M8 CP ready (standalone) | **G2..G7 pass, stop at the G8 LoadFile wait** (`/system/adam_app.bin`, `0x62BE40`) with `--cp-dma330 --adam-stub` and the rebuilt Backup (map A, [A]); also under `-icount` with `--rr-slice-ns 1000000` | E9428 `adam-r8`, E9432 `icx-r1` |
| M1 time base | Lockstep skew 0, 13/15 identical; harness default still `host` | E9393 |

## Built but not yet run (pending receipts)

- **E9470 `cp-jpeg`** (binary `bins/jpeg-5d559c92`): built and qtest-verified, never run by firmware. **E9502/E9503 `cp-gpe=fifo|sync`** and the **E9465 pull split** are run (see FINDINGS (b)).
- **E9551 `cp-mtg-recv-tick`** (binary `bins/mtg-e9551-1853a081`): run (`e9551-r2`, derived mode); its PROBE property `cp-mtg-recv-period-ns` was never used. Rungs it wrote that carry the model state (`e9551-e36500`, `e9551-e37000`) have been **deleted** (E9553 section 5); the `e9553-*` rungs replace them. **E9552:** log-only refusal line (`bins/mtg-e9552-25e5b486`). **E9517:** AArch32 view patch and rolling pair rungs, run.
- **E9417 trio** `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` (binary `bins/pdfix-e565efb7`, plugins
  `plugins/pdfix-e565efb7/`). Its savevm layout differs from older binaries (older AP snapshots do not load).
- **E9421 `ldec`** device (`a6700-ldec`, binary `ldec-61e908e6`), unrun; R5 plan steps 8-10 open.
- **E9427** `A6700_GICDBG` opt-in (binary `bins/gicq-603a7935`, unrun; the first run records the off-state line count).
- **E9424 pull flags** `cp-link-peer-pull` (CP) and `cp-link-serve-pull` (AP): run in `m6a-r1` (55/55). **E9426 probes**
  `cp-hdmi-probe-zero`, `cp-adf-probe-0329-zero`, `cp-adf-probe-0327-zero`: run once (PROBE stand-ins).
  **E9428/E9432** `cp-dma330`, `adam-stub` (+ `-status`, `-rdy-ns`), `cp-rr-slice-ns`: run standalone (`adam-r8`, `icx-r1`).
- **In flight (the shared C files and the harness are still being edited):** G14 memory card + playback and M6a co-sim to G2 with real CP replies (further Backup items, adam-stub post-LoadFile contract). Landed since E9444 (each run once): `ap-keys`, `cp-osd-bound`, `cp-front-key`, GPE zoom sprite and texture wrap (E9448-E9452); key overlay file `a6700_backup_keys_overlay.py`. A co-sim pair rung must be rebuilt with the final binary (one cold save run).
- **Landed since E9432 (opt-ins, all run once):** `cp-seq-probe-zero-sync` (E9429-E9440), `pl330-dmaend-flush` (E9441-E9443), `gpe-draw-spc` (E9444), `ldec` (E9443).
- **QEMU 11.1.4 (E9430, E9431):** verified: AP ladder (after one rebuild; a ladder build can be non-canonical, so confirm each with one cold run), plugin `--until`, CP config E; co-sim pair identical at epoch 6000 with a bounded CP icount +4 at epochs 5052/5053. **11.1.4 is the default `QBIN` since 2026-12-02 (E9460):** `bins/current` -> `bins/det-b69f3fc7` since the E9463 cut-over (was `bins/q11-a-990609c7`); trees `q11.1.4` (G14) and `q11.1.4b` (M6a), incremental only; 10.0.0 trees frozen. The `ap-boot` ladder is rebuilt on it; every co-sim pair rung must be rebuilt (one cold `--pair-save` per binary). Cold runs to G7 vary under host load on this binary, so prefer loaded runs and repeat before a stop claim. **E9463:** fixed by `patch_icount_det.py` (rr-thread warp; `bins/det-b69f3fc7` is now the default: cold == cold == loaded at G7 = 26,920,034,784 ns / 13,149,742,544, re-confirmed by one loaded run on the rebuilt `ap-boot` ladder); the next incremental builds of `q11.1.4`/`q11.1.4b` carry it; snapshot and pair identities now include the `-rtc` base, so rebuild ladders and pair rungs on a patched binary. The `ap-boot` ladder is rebuilt on it; all three rungs are fresh on it (`first-screen-G7b` 27,184,244,574 ns / 13,281,847,439, built once disk space returned).
- **E9413 landed** (co-sim pair snapshots, M7 done): rung `cosnap1` (epoch 5052) exists but belongs to binary `cosnap-b034b1a4`.

## Earlier plans and updates (2026-12-03 to 2026-12-09)

[F29](frontier/F29.toml) was resolved by E9644. The proposed runs below
are historical. Use [F31](frontier/F31.toml) for the open question.

**Hypothesis table first (2026-12-09, RE pipeline review recommendation 5).** F29's candidate explanations are rows in [frontier/F29.toml](frontier/F29.toml) (H1 readiness reset, H2 owner mismatch, H3 P2 SysV, H4 P3 PinRequestDisconnect, H5 input-15 hardware model, H6 ordering before the park, H7 R2 K = 3, H8 the 0x3E014D sends, refuted by E9640). Pose every next question against a row, cheapest discriminator first, wide questions (waits, never-ran, enabled-never-raised IRQs) before writer chases; raw Thumb-2 vtable reading uses typed decompiler output; the census percentage is not a goal. Camera ground truth only as one justified request to the owner once the table cannot be split otherwise. Run `python -m tools.research.frontier_check` after editing the table. The step lists below predate the table; where they differ, the table wins.

**Late update 2026-12-09 (E9634-E9635 committed as records; map claims C9233-C9247; C9222 retracted by C9240; F29 now names the flag gate), read first.** The research notes are untracked: `artifacts/a6700-boot/analysis/notes/e9634/` (E9634; its runs are named `e9637-*`) and `notes/e9635/` at the repository root (E9635). Records: [E9634](../evidence/9634-a6700-a-diagnostic-input-15-pulse-reaches-the-devpanel-walker-with-tag-0x25-and-does-not-release-the-parked-0x0119-entry.md) (the opt-in input-15 diagnostic stand-in reaches the DevPanel walker with tag 0x25 and does not release the parked entry; the pulse is not a hardware model); [E9635](../evidence/9635-a6700-both-devpanel-walk-tags-are-literals-in-devpanelcmdoutv-and-the-tag-2-release-walk-is-gated-by-a-firmware-flag-that-stays-nonzero.md) (both walk tags are literals of DevPanelCmdOutv execute `0x1F8884`; the tag-2 release walk is gated by the CP firmware flag `[[fb+4]+0x30]`, zero only at epoch 32901, before the park; the AP stays in AWAIT<1>). Corrections: the tag 0x25 is not the notify message (E9634 withdrawn); the SysV execute is vt+0x14 of `0xD0480C` = `0x1F5910` (`0xD047E0` is SystemCmdInit, vt+8 is `0x1F575C`); "no arm writes kind 1" holds only for the 0x0119 dispatch.
- **Frontier F29 (open), next boundary:** the writer of the zero flag. Each step needs its own go-ahead: a log-only gate from rung `e9590` on `0x1F8922` (the only zeroing path; branch condition undecoded) and `0x1F88F0` (`cmp r0,#4`), with the `vt+0xC4` result of `[[fb+4]+0x3C]`. Then an observer-free control before any stop claim (E9211). Gate set to start from: `artifacts/a6700-boot/gates/e9635_tag_max_cp_gates.txt`.
- **Run identities (E9635):** `e9635-g4` is the control; `e9635-g5` is a valid but capped diagnostic (`max=50000`); `e9635-g6` is authoritative (uncapped); `e9635-g3` is not used because `CP_MORE` was empty. **E9634:** the control and the gated and observer-free runs are in its record; the three failed receipts (`a1ms`, `a16ms`, `ctl`) are kept.
- **Binary caveat (E9634):** the diagnostic binary `bins/e9634-12005d8-on-e9607eq` is not built from HEAD. HEAD refuses rung `e9590` (AP `A6700CpStub` struct size 76376 in the snapshot against 76400), so any new run needs that binary or a rung rebuilt for HEAD.
- **Not done in this change:** no run and no tracked machine-code edit. The README and the status SVG were not regenerated: the status snapshot moves only for substantive milestones (AGENTS section 5), and it still names E9633.

**Late update 2026-12-09 (E9626-E9633 committed as records; map claims C9214-C9232; F29 updated; C9211 retracted).** The research notes are git-ignored, under `artifacts/a6700-boot/analysis/notes/e9626..e9633/`. Records: [E9626](../evidence/9626-a6700-sys-event-0-is-unit-2-input-15-from-a-boot-table-and-input-15-never-pulses-in-the-window.md) (sys-event 0 is unit-2 input 15, registered at boot; input 15 never pulses); [E9627](../evidence/9627-a6700-vph-line-enable-is-reached-only-through-the-group-helper-at-0x6bb1fd-and-unit-2-status-is-read-only.md) (the VPH_LINE enable is reached only through the group helper `FUN_006bb1fc`, not entered; the unit-2 status has no firmware store; `0x6BB230` was a wrong address); [E9628](../evidence/9628-a6700-the-three-vph-line-methods-are-slots-of-line-out-sequencer-and-hdmi-output-vtables-with-rtti-names-and-no-installer-found.md) (the three callers are slots of line-out and HDMI vtables; no installer found; the HDMI connect state is a lead); [E9629](../evidence/9629-a6700-real-camera-dumps-show-no-display-named-activity-and-the-0x0119-send-chain-is-static-and-linear.md) (owner dumps name no display activity; the 0x0119 send chain is linear); [E9637](../evidence/9637-a6700-the-devpanel-parks-the-0x0119-request-by-a-kind-table-with-no-device-state-and-release-needs-a-class-2-or-k3-record.md) (the park is a kind table with no device state; release needs a class-2 or K = 3 record); [E9638](../evidence/9638-a6700-the-class-3-accessor-is-rebuilt-per-mtg-tick-by-the-vdfdisplay-executor-and-devpanel-has-no-standing-counterpart.md) (the class-3 accessor is per tick, not standing); [E9632](../evidence/9632-a6700-fn-6c3f56-is-called-from-the-updyuvpin-vt-plus-0x14-method-which-runs-in-no-window-and-its-invoker-is-not-identified.md) (the class-2 poster is called from UpdYuvPin `vt+0x14`, which runs in no window; the index chains are refuted); [E9633](../evidence/9633-a6700-cmd-0x014f-goes-through-dataflowinfra-sendvdf-updateyuv-and-its-ap-senders-are-playback-auto-review-and-capture-sequences-none-reached-in-the-window.md) (cmd `0x014F` goes through DataflowInfra `SendVDF_UpdateYuv`, cmd `0x0300`; its AP senders are playback, auto-review and capture methods, not boot). **Next boundary (F29), each step needing its own go-ahead:** (1) a log-only gate from rung `e9590` on the UpdYuvPin object constructors `0x6C4E28` and `0x6C6BFC`, then the vtable-slot load for that object, to find the invoker of `vt+0x14`; (2) the event-to-source table for unit-2 input 15 (E9637 section 8), the only route to the sys-event 0 source; (3) the command switch of the F005 object for cmd `0x0300` (E9633 section 7); (4) the AP start point of the playback, auto-review and capture sequences (E9633 section 5). Observer-free control before any stop claim (E9211). No host reply may be added for the AWAIT<1> request (AGENTS section 4). **Earlier late update 2026-12-09 (E9621-E9625; superseded by the update above where they differ):** The research notes are git-ignored, under `artifacts/a6700-boot/analysis/notes/e9621..e9626/`. Records: [E9621](../evidence/9621-a6700-vfxmixcb-and-updyuv-callbacks-are-stored-by-arming-code-and-no-executed-site-invokes-them.md), [E9622](../evidence/9622-a6700-k-is-the-ap-enum-byte-msg0c-that-every-mode-zeroes-and-await1-has-no-timeout.md), [E9623](../evidence/9623-a6700-release-walker-runs-only-from-a-sysv-execute-on-the-handle-not-from-the-devpanel-subsystem.md), [E9624](../evidence/9624-a6700-tick-fanout-selects-row-5-and-devpanel-is-reached-by-the-device-mask-router-once.md) and [E9625](../evidence/9625-a6700-sys-event-3-feeds-empty-row-3-and-devpanel-row-0-is-fed-by-sys-event-0.md). Map claims C9205-C9213; frontiers F29 and F30 updated; E9620 carries supersede lines.

- **[E9622](../evidence/9622-a6700-k-is-the-ap-enum-byte-msg0c-that-every-mode-zeroes-and-await1-has-no-timeout.md):** K = rec+0x24 is AP byte msg+0x0C. The AP writes 0 for every mode, so every panel mode parks. Panel mode 2 (F30) is therefore not on the hang path. AWAIT<1> has no timeout.
- **[E9623](../evidence/9623-a6700-release-walker-runs-only-from-a-sysv-execute-on-the-handle-not-from-the-devpanel-subsystem.md):** the release walker is reached only through a SystemCmdSysv execute on the MsgAccessor handle, which the sys-event fan-out delivers to other subsystems. The DevPanel never gets it. Corrects E9620 sections 2.2, 3.2 and 5, and E9622 section 6 (`0x6C3862` is the MsgAccessor getter, not a sweep).
- **[E9624](../evidence/9624-a6700-tick-fanout-selects-row-5-and-devpanel-is-reached-by-the-device-mask-router-once.md):** the fan-out sends to every key in one row of table `0x16E7294`, selected by event id through ROM `0xD02B98`. In the co-sim only event 5 (MTG RECV, INTID `0xFB`) fires, which feeds row 5. The DevPanel's one send comes through the device-mask router. Its event-3 row-0 reading is corrected by E9625.
- **[E9625](../evidence/9625-a6700-sys-event-3-feeds-empty-row-3-and-devpanel-row-0-is-fed-by-sys-event-0.md):** event 3 maps to row 3, which is empty. The E9624 claim "event 3 → row 0" is refuted, and the `INT_NO_ZPD` names of E9519/E9550 do not apply to these INTIDs. DevPanel `0x90590819`/`0x9059081A` sit in **row 0**, fed by **sys-event 0** [O]. The DPLMONCD (INTID `0xF6`) pulse design is in its section 7 and is not implemented.
- **Frontier (E9626, in progress; not written as a record):** what raises sys-event 0.
  - Event 0 has no INTID handler. Its stub is reached through RAM objects built by `0x6A7FE0` (object `0x16E7074`, table `0x16E6FC4`).
  - Run `e9626-g1` reached epoch 60000. `e9626-g2` was stopped incomplete.
  - Resume from the notes in `notes/e9626/` if present. Otherwise restart the brief: decode `0x6A7FE0`, find the stub's invokers, and gate them from rung `e9590`.
- **Owner state at the live capture [A]:** monitor folded with the display facing out, no HDMI connected.

**Update 2026-12-09 (E9598-E9620).** The current boundary is the CP release of the `0x0119` reply. Map claims C9179-C9204 (C9176 and C9178 retracted); frontiers F29 and F30; hazards H28 and H29.

- **Frontier.** The AP waits in AWAIT<1> on the reply to command `0x0119` (E9617, E9582). The CP parks that reply in DevPanel pool entry `0x1239720` of subsystem `0x1239438` (E9620 section 2). Release needs the subsystem sweep `0x6D1504`, which runs only after the head walker has flagged the entry, which runs only when a second VDF message arrives on queue `0x90590819`. That message would be the VfxmixCb (VFXMIX object `+0x2C`) or the UpdYuv (`obj+0x88`) completion. Neither runs in any run, and their invoker is not located. **Research in progress as E9621 (not in this handoff).**
- **What the 12-08 handoff got wrong.** The kind-3 wait for the `0xF02E` record (E9596, E9597) is not supported: the release is the sweep and walker chain (E9620 section 4, item 3). The `0x0329` request is class 2004, not UpdateYuv (E9616). The VPH sync INTIDs `0xC5`/`0xC6` are event-router callbacks, not GIC lines (E9598). The forwarded `0xF02E` kind is 1; the DevPanel handler writes kind 2 (E9615).
- **What runs now (all opt-in or default as noted).** `cp-vph-sync` (E9598, commit `9ac696237`): the sync ISR runs from the first pulse. `cp-mtg-status` (default on, E9607, commit `324d6504b`): the VPH registration and its timer callbacks run from rung `e9594`, with 116 local-queue sends. Default-on hardware models (E9605, `f7efe1cba`). Deterministic resume for the listed windows (E9613, `93f497dbe`). GPIO key 17.18 defaults released (E9619, `e7dc2f07a`). The chain still stops before the callbacks (E9620).
- **Next steps (ranked; each run needs its own go-ahead).**
  1. Static, no run: decode the invoker of VfxmixCb (`obj+0x2C`) and of the UpdYuv callback (`obj+0x88`), and the predicates of `FUN_006BBBDE` (`vt+0x56C`, `thunk_FUN_00BA8A9C`). This is E9621.
  2. One log-only gate run with those invokers gated, from rung `e9590` (the E9611 to E9620 rung) with the `mtgst-e9607eq` binary (E9620 section 4, item 4: the ch1 binary lacks the VPH model). Observer-free control before any stop claim (E9211).
  3. The writer of panel-reverse mode 2 (`this+0x2EC`, E9618, frontier F30): bracket the first epoch where it reads 2 with a cold co-sim, rolling rungs and log-only gates on the candidate stores, then one data watchpoint from the rung before it. The physical monitor input is not identified (E9603); the owner's closed-monitor report is an assumption.
  4. The ring consumer of `0x008F013A` (E9610 section 7) is a lower-priority check; it is not on the `0x0119` release path as decoded.
  5. Do not add a host reply for the AWAIT<1> request (AGENTS section 4).
- **Rungs.** `e9590` (epoch 32900, pinned; the start of E9611 to E9620, with the E9612 rebind). `e9594` (epoch 34000, pinned; the VPH chain runs from it with `mtgst-e9607eq`, E9607). `e9605` (epoch 34000; HEAD binary `defon-e9605`; its ISR is absent because channel 2 is masked, E9609). `e9609-e34200` (pinned; E9609 section 3). `e9575-e32500` (pinned; E9618 and E9619). Rungs are caches; check the store GC rules (H28) and pin `A6700_EMMC` explicitly (H29) before each run.
- **Repository.** E9598-E9620 records, the map claims and this handoff are added in one commit. E9596 and E9597 carry superseded-by lines.

**Update 2026-12-08 (E9572-E9597), superseded in its frontier and next-step bullets by the 2026-12-09 update above.** The frontier moved from the E9553 stall to the `run_i` receive, then to AWAIT<1>, and from there to the cmd `0x0101` request that the AWAIT<1> child waits for. The CP-side chain of that request is decoded through E9597.

- **Result.** A forward run from `e9553-e29500` (E9572) shows that the E9567 queue-0 chain is not a permanent block: worker run #11 returns at icount 1,079 M and `sequence_boot::run` starts at 1,718 M. The E9567 "no CP reply" reading was a window artifact (claims C9139-C9140; C9131 is retracted). E9575 shows `run_i` passing R0 to R5 at about 106 M per CP round trip, then blocking in the DataflowInfra `connect_infra_pin` receive; the real CP writes that reply to ring channel 1 and the AP never pulls it (E9575, E9576). Two AP opt-ins address the transport side, `cp-link-bell-pulse` (E9577, first build) and `cp-link-bell-ch1-pin` (E9580), committed as `86c3b8886`. E9581 (both opt-ins, rung `e9575-e32500`): 0 holds, channel-1 reply delivered, `run_i` steps 2 to 8 M, and the stop moves to AWAIT<1> (E9581).
- **Result, E9587-E9597.** The consumer of queue `0x9059000E` is the VDF subsystem loop at `0x1FF234`; it never sends (E9587). The cmd `0x0101` executor forwards the request to queue `0x90590819` (no synchronous completion, unlike `0x0118`), and a second VDF loop instance (subsystem `0x1239438`) parks the reply in its pool (E9588). The drain of that pool never runs, because no second message reaches `0x90590819` (E9589). The flag-on run from the pinned rung `e9590` does not complete `0x0101` (DFCOMP stays at 41 to epoch 40000, E9590). The flag-off control does not reach AWAIT<1> in the same window (E9591; gated, not a gate-free run). The AP mode table is corrected, and no mode changes the CP routing (E9592). E9581, E9585 and E9588 do not diverge; the E9586 claim of no reply to request #168 is retracted (E9593). With the opt-ins on, the Icdt q=5 transfers reach CP DRAM without refusal (E9594), but they are not the direct blocker (E9595). The senders of `0x90590819` are the VDF UpdYuv and VfxmixCb callbacks, reached through VPH sync interrupts `0xC5` and `0xC6`, which the QEMU model never raises (E9596). A gated run from `e9590` shows that neither the two ISRs nor the callbacks run to epoch 34500 (E9597). Map claims C9159-C9178.
- **New open boundary.** The CP parks the `0x0101` completion in a deferred `0xF02E` record that waits for a kind-3 event from the VPH sync path (E9596 section 4). In E9597 the record's matcher has no hit and its kind dispatch has one. The VPH sync interrupts (INTIDs `0xC5` and `0xC6`, ISRs `0xBC7370` and `0xBC72AA`) and the UpdYuv and VfxmixCb callbacks do not run in the window, because the QEMU model raises no VPH sync interrupt and maps only the first VPH page as plain storage (E9596 section 5; E9597 section 2). This hardware-model gap is the current boundary. Two smaller questions stay open: the AP-side origin of mode 2 (the writer of `this+0x2ec` is not found, E9592 section 1), and the caller of the two local-queue sends of E9597 that do not pass through `0x6B0A96` (E9597 section 4). No host reply may be added for the AWAIT<1> request (AGENTS section 4).
- **Next steps (ranked, owner go-ahead per run).** (1) **E9598, in progress:** model the VPH sync path as an opt-in (INTIDs `0xC5` and `0xC6` raised from the VPH sync status, the first VPH page carrying its status bits, no reply written by hand). Then one gated run from `e9590` with `artifacts/a6700-boot/gates/e9596_cp_gates.txt`, to see whether the ISRs, the UpdYuv and VfxmixCb callbacks and the `0xF02E` matcher are reached. The working tree already holds uncommitted `cp-vph-sync` hunks in `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, referenced as E9598 and E9599; they are not reviewed in these notes. (2) Identify the callers of `FUN_006B0AEE` other than `FUN_006B0A96` (E9597 section 4). (3) The writer of `this+0x2ec` (E9592 section 5, item 1). (4) A gate-free run of the flag-off window (E9591) before the claim that the AWAIT<1> stop needs the opt-ins is recorded as observed (E9211; E9585 section 4). Any stop claim needs one observer-free run first.
- **Frontier rungs.** `e9590` (epoch 32900, pinned; flag-on binary `bins/ch1-e9580-3387daa2`, SHA-256 `3387daa2135eb4ffbb832f0d5b209ef8d9f71da81e6890b1f66eeebc02092fa9`) is saved before the 0x0119 build (about epoch 32,940 by the E9593 mapping). It is the start for the VPH work: E9597 launches from it with `artifacts/a6700-boot/analysis/notes/e9597/launch.sh`. `e9594` (epoch 34000, pinned; binary `bins/icdt-e9594-f81609a0`, SHA-256 `f81609a05e3c4c11040ca65a3f0d312a89c9044acc187ddd46f7d501b9a1ad1e`, with `cp-link-icdt-dma` and `cp-link-dram-write`) is the start for runs that need the Icdt data in CP DRAM; load it with `artifacts/a6700-boot/analysis/notes/e9594/launch.sh`. `e9575-e32500` stays pinned as the base of both. For that base, the rebind is `A6700_REBIND_QEMU=25e5b486ff17aa3d126ec3d533ffbd24507133c190f0aff2b6d9adc3295020a1`, `A6700_REBIND_CP_ARGS=""` and `A6700_REBIND_AP_OPTS=cp-link-bell-pulse=on,cp-link-bell-ch1-pin=on`. `~/a6700-store/cosim/PINNED` lists the three rungs.
- **Frontier rung of E9585 (superseded by E9590).** The earliest kept rung of E9585, `e9585-e33600`, lies after the AWAIT<1> entry (about epoch 32,937, E9585 section 3.4; claims C9153-C9154). The rung before the request that E9585 could not keep is now `e9590` at epoch 32900. The retention rules of the E9583 storage section still apply before each run.
- **Storage rules (E9583).** `A6700_PAIR_ROOT` (WSL `~/.profile`) points to `~/a6700-store/cosim`. Rungs are caches, and each run's launcher records how to rebuild them. `~/a6700-runs` and `~/a6700-store` are symlinks into an XFS reflink loop volume (`~/a6700-xfs`, sparse image with discard). Because of that, rung load and finalize run on the harness's reflink-or-copy path (the clone method is not logged; E9585 section 4): a 2.4 s resume and a 0.05 s finalize (E9585: 2.359 s and 0.054 s), against 72.5 s and 241.2 s for E9581, whose rungs were on the Windows-mounted checkout, not on ext4 (claim C9152). The run-disk defect is fixed (`9d3dab5e2`). Before each run: `python -m tools.research.a6700_store_gc --runs ~/a6700-runs --pair-root ~/a6700-store/cosim --apply --ensure-free 100 --free-path /mnt/c`. It keeps run disks of the newest 3 runs and the newest 2 rungs per family, plus `PINNED`.
- **Commits and caveats.** The opt-ins are committed (`86c3b8886`), as are the co-sim tooling (`7aa93240e`) and the GC and gate-thread tools (`0d9264959`). The frozen binaries still carry uncommitted E9553-E9566 hunks from the co-sim tree, so they are not reproducible from HEAD alone (E9580 section 6). The "uncommitted" statements of E9577 and E9580 are superseded by these commits.
- **Working tree (not reviewed here).** `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` has 398 uncommitted inserted lines, with `cp-vph-sync` hunks that cite E9598 and E9599. They are not part of the records E9587-E9597. The E9594 opt-ins are committed as `6e17e8836`. The records E9587-E9597, the E9586 correction and the map claims C9159-C9178 are uncommitted in this checkout.
- **Superseded.** The E9567 next step (gate the CP receiver for `0x92840747` to find why request #104 gets no reply) is superseded: the reply exists in the window (E9572 section 4), and the open question is now command `0x0119` (above).

State: with the E9513 [A] map-A value `0x8_09000000` for Backup item `0x00FA006C` and the opt-in `cp-mtg-recv-tick=on` (E9551), the AP leaves `init_hdmi`, reaches the first screen request and presents the OSD. Its UI main thread then stalls inside `scr0039_boot_controller::process_power_on` for type-3 event `0x01000081` (E9552, E9553); the Icdt q=5 refusal is a side effect and not on the critical path. Chain E9516 -> E9553 and the superseded intermediate hypotheses (router drop E9517, Backup item `0x5E028A` E9518, `INT_NO_ZPD_GENERAL` E9519): FINDINGS (c) and (d).

1. **Update 2026-12-06 (E9567), SUPERSEDED by the Update 2026-12-08 block above (its "no CP reply" conclusion is corrected by E9572):** the E9553 boundary was closed by six gated runs: the UI thread waits for the `sequence_boot` promise; `sequence_boot::run` never runs because it is queued behind a queue-0 sequence whose worker waits forever in `osal_rcv_msg_tmo(0x81cf61cf, -1)` inside `send_and_wait_cmp_i` (AP request #104 to `0x92840747`, no CP reply). Next run: gate the CP receiver for `0x92840747` and decode request #104 (E9567 section 6). The gate recipe below is superseded.
   **E9553 open boundary (the next run; one combined run, no separate verify):** load rung **`e9553-e29500`** (saved by `bins/mtg-e9552-25e5b486`; about 8.4 GB; about 70 M plugin instructions before the third `process_event` entry [I]; the loading run must show `D1` hit 3 at about 69 M plugin icount after the load, which is the check of that placement). Fallbacks: `e9553-e29250` (earlier), `e9518-e28500` (older; needs the E9551 rebind variables, see below). With the same binary and CP arguments as the saving run no rebind should be needed [I]; if the loader asks, use `A6700_REBIND_QEMU` / `A6700_REBIND_CP_ARGS` as in `artifacts/a6700-boot/analysis/notes/e9552/cosim_from_e9518.sh`. Launcher to copy: `artifacts/a6700-boot/analysis/notes/e9553/cosim.sh` (E9553 section 6: `GATES=1 .../cosim.sh <run> 120 --load-pair e9553-e29500 --stop-at-epoch 30500 --pair-save e9553b ...`). Gate in that run (E9553 section 4):
   - `process_power_on` entry (ELF `0x28d6aa8`, `regs=x0`, `tkey`), `FUN_01a0b00c`, and the returns of `FUN_0306f680` / `FUN_0306f630`, to learn the branch;
   - the model_api calls `FUN_02f3a648`, `FUN_02f3b3d8`, `FUN_02f3d9e8`, `FUN_02f3dcb0`, `FUN_02ec9378`, `FUN_01ace098`, `FUN_01ad7488` (last callee);
   - the libc wait entries (`pthread_cond_wait`, futex wrappers, `sem_wait`, `nanosleep`) by symbol-resolved signature in the libc/libstdc++ mappings, or the kernel futex entry with the PID (gate lines take at most 8 tokens; `max=` on `tkey regs deref deref2` lines is too many: E9553 r1);
   - bundle the CP research-map probe gates in the same run if they are wanted at all (`artifacts/a6700-boot/gates/cpmap_r5_probe_gates.txt`, not run; PCs only, `regs=` are placeholders);
   - take rolling rungs (`--pair-save TAG --pair-save-every 250 --pair-keep N`) so the last rung before the next stall is the next frontier.
   If the last callee is a model_api call that starts a sequence, decode the sequence and the future it waits on (E9420 method). Pass: the thread's last callee and the wait primitive with its address are known.
2. **Frame/pixels path (only when a run stops `UNMAPPED` on `0xF42A....`):** VPH/VFXMIX model (E9480/E9481, E9510, census E9522/E9523): opt-in, fail closed: first the IRQ/frame core (`+0x00A0/A4/A8` is the verified status core, E9522; the `+0x38` claim of E9510 is refuted), INTIDs `0xC5/0xC6` at the guest-programmed MTG period (the E9551 tick model is the precedent), then AIC plane ports; VFXMIX is a memory-to-memory producer upstream of VPH. Use the 128 strong pages of E9510 plus the census P0 items, not the raw lead scan.
3. **cp-jpeg into playback (E9464/E9470):** one co-sim playback decode with `cp-jpeg=on` (needs step 1 and a card); expected `tsk_jpeg` code 2 + AIF bit 4. Pixels reach the panel only through step 2.
4. **Adam G8+ in co-sim:** AP file service answers LoadFile `/system/adam_app.bin` (`0x80BD017A`), then G9..G17 (E9428; needs step 1).
5. **Icdt q=5 transfer (E9552, not on the critical path):** needs the CP `osdTrans 0x2002` consumer decoded (cpmap area `osdTrans`; contract questions in E9552 section 5) before any CP-DRAM write space or address translation is considered. Static work, census level.
6. **Replace the AP-only stand-ins with real CP replies** (`cp-seq-probe-zero-sync`, `cp-front-key`, `cp-front-media`, `cp-udate`, `ap-keys` stay PROBE until then). Per E9485 the five E9446 rows need no CP reply; the front-key producer is a sub-micro "vcom" frame; `0x92F00962` needs Adam event `0x13`. Retail value of item `0x00FA006C` stays [A] (E9513).
7. **CP census resume list** (`docs/A6700_CP_RESEARCH_MAP.md`, "Resume here"; E9526 section 4): second pass for ISP/VPH large pages and RES gaps, census denominator rebuild with the 31 gap registers (E9525), the 41-task needs-runtime batch, and the page-level escalation list.
8. M1: host-time input of the remaining lockstep divergences (E9393 section 7), then flip the harness default.

Rung state (E9553 section 5): kept `e9553-e29500` (pre-stall [I]) and `e9553-e29250`; `e9518-e28500` kept until a run has loaded `e9553-e29500`; deleted `e9551-e37000` (post-stall) and the other `e9553-*` rungs. Each kept rung is about 8.4 GB (AP overlay plus CP state): check free disk (about 6 GiB minimum for a ladder build) before saving more. `bins/current` still points to `wsl-def-63f23667` (not repointed); the E9551/E9552/E9553 results come from `bins/mtg-e9552-25e5b486` (lineage `aa32v-07a4879c` + `cp-mtg-recv-tick` + the log-only refusal line) with plugins `artifacts/a6700-boot/plugins/mtg-e9551-1853a081/`.

Speed tooling (WSL, all identity-checked against the reference cold G7 = 26,920,034,784 ns / icount 13,149,742,544): keep the eMMC base image on ext4 (`A6700_EMMC`); `loop_watch` (`--loop-watch action=report` to find a spin and its polled addresses, `action=ff,stores=fixpoint,ram=<ranges>` to skip time-only loops, `action=stop` to end a run) and `spin_ff` for the eMMC wait loop (E9491, E9501, E9505); `cp-gpe=sync` removes the CP spin in co-sim (E9502/E9503). Check every new stop with `loop_watch report` before assuming an idle loop is real.

Host notes: **Windows + WSL (current):** Ghidra 12.2 + MCP on Windows; QEMU 11.1.4, plugins and all runners in WSL Debian with runs on ext4; default `bins/current` -> `wsl-def-63f23667` (cold G7 identity in 84.5 s, loaded 11.9 s; ladder `artifacts/a6700-boot/ladders/ap-boot-wsl.toml`, all rungs canonical). `install_machine.sh` applies `patch_rr_rcu_det.py`, `patch_sd_inserted_fast.py`, `patch_plugin_icount_ff.py` by default. **Mac host: rebuild the 11.1 trees and the ladders before switching** (a binary without `patch_rr_rcu_det` can land on the second cold trajectory, E9493/E9498; snapshot and pair identities are per binary).

Co-sim run rules: detached, `--max-wall` at least 3000 s (about 30-42 s wall per guest second on the WSL host, E9492), `--stop-at-epoch` for bounded runs; the binary must carry `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict`, the pull flags and the pull split (check with `strings`); the CP machine adds `cp-gpe=sync` and, for the E9551 frontier, `cp-mtg-recv-tick=on` (the rung `e9553-*` carries its timers, so it loads only with the option on). Co-sim runs from E9516 on use the E9516 configuration (`cp-gpe=sync`, the `-6cB` Backup overlay `a8736fb2...1056`).

## Other open frontiers (unchanged, one line each)

- F12 per-row opt-ins are frozen; `a6700_cosim_rowcheck` identities need `ap-send-trace` (cp-peer only) (E9364, E9365).
- F28: the last UART line follows `uipc_oom` (message-pool exhaustion [I]); revisit after the co-sim drains messages.
- F27 paused (SD-slot plan not applied). F26 (DWC3 M2) needs the owner's explicit go-ahead.
- Map claim C25 / frontier F07 ("pciedma.ko missing") are stale for `pciedma` (built in, R5); marked in the map.

## Repository state at consolidation

| Item | Value |
| --- | --- |
| Branch | `feat/a6700-tooling-crossplatform` (pushed to the `origin` fork only, never `upstream`); records E9393-E9553 and the research files are committed locally in logical commits (consolidation of 2026-12-03 is the last commit; pushed/opened as pull requests by the orchestrator); shared C files and the harness still being edited by M6a/G14 may be left uncommitted (see the ship report) |
| Map | `docs/map/sources/qemu-a6700.toml` claims through C9204 (E9598-E9620; C9176 and C9178 retracted by C9179 and C9202); superseded claims marked in place (FINDINGS (d)); one claim text with link-like markup broke the link check and was reworded |
| Full suite | not run this session (owner rule); focused modules per record |
| Device-local | `.mcp.json.bak-2026-12-01` (untracked backup, leave untracked) |

## Session hygiene

- Run `venv/bin/python -m tools.research.a6700_preflight` first; read `docs/A6700_SESSION_SETUP.md` sections 2.7 and 3 before
  Ghidra or QEMU work, and `docs/A6700_ADDRESS_MAP.md` for conversions (appFw Ghidra = ELF VA + `0x100000`; CP Ghidra = file
  offset + `0x108000`).
- Ghidra (`ghidra_mcp status --all`): 8089 `a6700-headless` (incl. `/cp/cpapp-b.bin`, `/pcie-if.ko`), 8090 `a6700-appfw-full`,
  8091 `a6700-cp`, 8092 loaders on demand; MCP servers `ghidra`, `ghidra-appfw`, `ghidra-cp`; read-only queries only.
- Preserve failed receipts. No camera, USB, SD or host `/dev/mem` access in simulator work.
- Older handoffs (E9336-E9362) were removed from this file; they are in the records and in git history.

---

# Moved from NEXT_SESSION.md on 2026-12-30 (handoff of 2026-12-25, through E6700072)

**The simulator is not complete.** The section "State after E6700072" wins where the rest of this file differs.

## State after E6700072 (2026-12-25, emulators `fd47a9d`)

**`fd47a9d` as a whole has had no co-simulation run** (host tests and boot head only), and simulator runs are paused by
the owner ([E6700072](../evidence/6700072-a6700-integration-checks-and-reviews.md)). What was seen, each on the build of
its own package:

- Developed pictures as ARW and JPEG on the card with the RAW + JPEG setting, quick shots, the SPI link to Adam
  ([E6700067](../evidence/6700067-a6700-still-development-jpeg-file-and-quick-shots.md)). Runs need that stored setting.
- Generic lens (switch at MF), aperture, focus drive ([E6700068](../evidence/6700068-a6700-generic-lens-aperture-focus-drive.md)).
- Automatic exposure ([E6700069](../evidence/6700069-a6700-automatic-exposure-opd.md)).
- Movie live view and encoder core ([E6700070](../evidence/6700070-a6700-movie-live-view-and-encoder-core.md)).
- 64 GiB UHS-I card ([E6700071](../evidence/6700071-a6700-uhs-card-link-stop-and-lockstep-skew.md)).

Do not work on main: photo after the movie position, autofocus, a steady F11, HEIF, recording, audio. The branches
`fc-dgain`, `en-sacore` and `fb-af7` are **unproven** and not on main.

Next, when the owner lifts the pause: one integration branch of the three; one run at MF (photos, F11, movie, photo
after movie) and one at AF.

**Static survey of 2026-12-29** (no run, no code; stopped after 6 of 25 areas, not reviewed):
[R6](research/R6-static-gap-scouts-2026-12-29.md). Before the MF run, build in the DSP stop handshake (R6 section 2),
without which photo after movie most likely hangs one step later, and the playback fill address (section 3), which today
overwrites AP memory. Before the AF run, settle the scan direction (section 4).

## What works

From ROM, the way the camera boots: shooting screen with colour live view (a test pattern), menus, keys, dials, touch,
eye sensor, hinge, SD card, idle Wi-Fi and Bluetooth (E6700052 to E6700057); playback of card pictures, upright
(E6700059, E6700061); return from playback to live view, also through MENU (E6700065); a shot that ends in live view
with the buffer count 1 and no camera error screen (E6700064, with assumed MCU revision and shutter times; files since
E6700067); power-off by the switch with the setting kept (E6700060). Stand-ins and assumptions are labelled in
those records (test scene, battery stand-in `darwin-battery-sim`, pin levels). All new models are default on with `=off`.
Speed: a run resumes its own boot at 6.0 s; the running simulator needed 8.7 host s per guest s when measured, more on a
loaded host or with traces (E6700051).

## How to run

```sh
(cd ../emulators/emulators/qemu-a6700 && PRISM_RESEARCH_ROOT=<this checkout> sh a6700-build)   # prints QBIN=
export A6700_QBIN=<that QBIN>
python -m tools.research.a6700_sd_fixture --out <card.img>                                     # once
caffeinate -i python -m tools.research.a6700 power-on --run-dir <fresh> --sd-card <card.img> --keys <keys> --budget 17
```

Standard start keys, the first two lines of every key file (ENTER alone switches the camera off; E6700060):

```
3000 up tap 100
4000 enter tap 100
```

`caffeinate` is macOS; a host that sleeps kills a run. The first run of a new binary or option set boots for real (leave
it untraced to store the boot checkpoint). Keep runs short and ask one question per run.

## Open work, in order

1. **Integration run** of emulators main and the three unproven branches (E6700072); needs the owner's word to run.
2. **Photo after movie:** F33-H8 (E6700070 section 3).
3. **Autofocus:** F33-H9, the kept peak and the path to the focus mark (E6700068 section 4).
4. **Exposure:** F11 (E6700069 section 3), digital gain, movie metering, brightness jumps between quick shots.
5. **Smaller:** HEIF (no HEVC encoder), thumbnail lower lines, recording, dark green frames, AP SABIN programs, empty
   exposure value after a second start (run `po-18`), battery number, long stability run, selfie touch axis (needs one
   real-camera observation), Wi-Fi op_mode and scans (E6700057), `boot-uart` head on the current HEAD.
   Older, not scheduled: R2 acceptance step 3 (E6700031 section 7); F12 frozen, F26 (owner go-ahead per run), F27 paused.
