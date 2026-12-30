# C35 CP CamCore register space (CAM0, CAM1, CAM2, CLV containers, 64 pages)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-16 by E6700040 (plan AG); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Units: four CamCore containers, each with an L0 group (CamHead, CTRL-L0, 3x RdcL0), an L1 group (CamArc, CamCas, CamCtrl, RdcL1), an L2 group (CamNrs, CamSig, CamLrc, CamDev, CamCtrl, RdcL2), the 0x773BD0 sub-blocks, and the CLV aux page and FOPD page.
  - CAM0: L0 `0xF3410000`, L1 `0xF3820000`, L2 `0xF3830000`.
  - CAM1: L0 `0xF3510000`, L1 `0xF3920000`, L2 `0xF3930000`.
  - CAM2 (plan AJ, E6700045): L0 `0xF3610000` (channel 2 slot, `+0x200000` of CAM0's L0 base), L1 `0xF3A20000`, L2 `0xF3A30000` [O bases, I naming].
  - CLV: L0 `0xF3C10000`, L1 `0xF3C20000`, L2 `0xF3C30000`, aux `0xF3C00000`; FOPD `0xF3581000`.
- Construction: `FUN_0077311A` (ctx CAM0 +0x0, CAM1 +0xB70, CLV +0x16E0), from `FUN_00760B70` <- `Liro_Start` 0x4AAF3C.
- Stop it replaces (af-det3, af-det4, build dcbc649): `UNMAPPED write addr=0xf3410158 val=0x1 pc=0x0076ca86`, the last store of the CamHead constructor `FUN_0076CA60` (`str.w r5,[r4,#0x158]`).
- Clocks, resets, interrupt sources and nets: [U]. Interrupt ids enabled without a source: 0x30..0x34, 0xBC, 0x68..0x6B [O enable calls, I no boot wait].

## Status and options

- Status (as recorded): **model** (`cp-camcore`, default on; `=off` leaves all 64 pages unmapped, the state of the stop above).
- Options (`=off` control, default on; names checked against a6700_options.json): `cp-camcore`.
- `cp-rdcl0-groups` (opt-in, E9291) is ignored with one log line while `cp-camcore=on`; its two pages per group are in this family.
- Layout: a file-scope static (`cp_camcore`) and a file-scope hook; no struct field, no qdev property change beyond the bool, no VMSTATE change (`check-source --base HEAD`: layout-neutral).

## Sources audited

- Static census `cp-camcore-census.md` (plan AG, scratchpad of the session, method in E6700040 section 2): sections 2.1-2.4 (39 pages unmapped by default) and section 4 (same-unit pages).
- Constant-propagation walk over `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_512MiB.bin`; first-touch order equals the measured prefix of cp-run-251 (E9281 §12) [O].
- `cp-rdcl0-contract.md` for the L0 group (CamHead, CTRL-L0, RdcL0 offsets) [O decode].
- E9291 §4.5 corrected: +0x158 belongs to the CamHead constructor, not to RdcL0 [O].

## Page table

The 64 pages are a static table (`cp_camcore_pages`, sony-a6700-cp.c) of plain 4 KiB 32-bit register files: reset 0, reads return the last write, byte and half writes merge (the `cp_create_regs` plain storage).

| Group | Pages | Labels |
| --- | --- | --- |
| CAM0 L0 | F3410000 F3412000 F3413000 F3414000 F3415000 F3416000 F3417000 | [O] F3410000, F3412000 (run-251); [I] F3413000 (RdcL0 slot 8), F3414000, F3415000 (CUC/VATR reads), F3416000; F3417000 LUT [I] |
| CAM0 L1 | F3820000 F3823000 F382C000 | [O] (run-251 / cp-run-224) |
| CAM0 L2 | F3830000 F3833000 F3837000 F3839000 F383A000 F383B000 | [O] F3830000 (+0x810 pinned), F3833000; [I] the rest |
| CAM1 L0 | F3510000 F3512000 F3513000 F3514000 F3515000 F3516000 F3517000 | [O] F3510000, F3512000; [I] the rest; F3517000 LUT [I] |
| CAM1 L1 | F3920000 F3923000 F392C000 | [I] |
| CAM1 L2 | F3930000 F3933000 F3937000 F3939000 F393A000 F393B000 | [I] F3930000 (+0x810 pinned) and the rest |
| CAM2 L0 | F3610000 F3612000 F3613000 F3614000 F3615000 F3616000 F3617000 | [O] F3610000 (+0x108 at boot), F3615000 (+0x5C04/+0x5CA8 at boot), F3617000 (LUT, boot copy 0xAB4A16); [I] F3612000, F3613000, F3614000, F3616000 (plan AJ) |
| CAM2 L1 | F3A20000 F3A23000 F3A2C000 | [I] parity with CAM1 (plan AJ) |
| CAM2 L2 | F3A30000 F3A33000 F3A37000 F3A39000 F3A3A000 F3A3B000 | [I] F3A30000 (+0x810 pinned) and the rest (plan AJ) |
| CLV | F3C00000 F3C10000 F3C12000 F3C13000 F3C14000 F3C15000 F3C16000 F3C17000 F3C20000 F3C30000 F3C33000 F3C37000 F3C39000 F3C3A000 F3C3B000 | [I] all; F3C30000 (+0x810 pinned); F3C17000 LUT, boot copy 0xAB4A16 [O] (plan AJ) |
| FOPD | F3581000 | [I] FUN_0076E540 (the F3580000 object's +0x1400 register, E9280 W25) |

Total 64 = 39 census pages unmapped by default (sections 2.1-2.4) + 6 same-unit pages of section 4 (B+0x3000 and B+0x5000 of the three L0 groups) + 19 plan AJ pages (CAM2 L0 six, CAM2 L1 three, CAM2 L2 six, the four LUT pages). F3C13000 is [I] by analogy with F3413000 and F3513000 (not in census section 4). The LUT page +0x7000 of each L0 unit is the 512-word table copied at boot (0xAB4A16); the +0x8000 pages are address-only and not mapped.

Units already mapped and outside this family: B+0x1000 of each L0 group (F3411000, F3511000, F3C11000) and the other port pages of `cp-aif-window`, `cp-aif-window2`, `cp-aif-family`, `cp-f348-window`, `cp-camtdl-window`, `cp-tdlaif-ports`, `cp-camtdl-ports`. The family never maps B+0x1000.

## Pinned word

The L2 +0x810 word of F3830000, F3930000, F3A30000 (plan AJ, parity) and F3C30000 is the only non-storage word.

- `FUN_00262E34` (0x262E9A..0x262EB2) sets bit 0 (`orr #1`, 0x262E9E), spins at 0x262EA8 while bit 0 is set, then spins at 0x262EB2 while bit 16 is set [O code, I semantics].
- Plain storage would keep bit 0 set and the CAM_INIT thread would wedge at 0x262EA8 with no UNMAPPED line.
- Model: `cp_camcore_written` (called from `cp_regs_write` after the store) clears bits 0 and 16 of the stored word on all four L2 groups. Both read 0; the operation completes at once [A: no timing known].
- +0x808 (RMW, `|=1`/`&=~1`) and +0x800, +0x880 stay storage.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| FUN_0077311A construction of CAM0, CAM1, CLV (L0/L1/L2 writes, RMW reads) | census §2; run-251 prefix | Liro_Start (boot path) | yes | [O] for the measured pages, [I] for the rest |
| FUN_00262E34 poll of L2 +0x810 | census §3.1; disassembly | CAM_INIT | yes | [O code, I semantics] |
| CamHead +0x410 (slot 4 sets bit 0, slot 5 reads bit 0, slot 6 reads bit 16; stop loop 0x76CACA..0x76CAD4) | cp-rdcl0-contract §2/§3 | CamHead stop, later | yes | [O] storage, not pinned: the stop loop exits on reset 0 (bit 16 never set) |
| +0x41C / +0x420 (debug dump FUN_0025CE64 only) | cp-rdcl0-contract §2 | debug only | yes | [O] storage, reads 0 |
| RdcL0 slot 8 writes (+0x3900/+0x3904/+0x3F08..+0x3F14) | cp-rdcl0-contract §2 | later | yes | [I] storage, F3413000 |
| CUC/VATR reads (+0x5808..+0x582C, FUN_00ABD714) | census §4 | later | yes | [I] storage, F3415000 |
| 0x773BD0 sub-blocks (FUN_002634A4, 00263654, 00263600, 00263140) | census §2.1 | construction, parameter-dependent | yes | [I] storage (census §3 item 7) |
| Interrupt output of any CamCore block | enables only | — | no | [U] |
| F3C24000 (census §4, probably literal-pool constants) | census §4 | — | no | [U] |
| F3000000, F3010000, F341A000 (census §6) | low confidence, not CamCore | Liro_Start late inits | no | [I] not part of this model |

## Frame events and still frame (cp-camcore-events, cp-sgc-irq; emulators, 2026-12-24)

- L0 events [O code, I INTIDs]: handlers `0x2667B8` (CAM0, INTID 0x32) and `0x2667F8` (CAM1, 0x33) service the three containers of their camera like `0x266838` does CLV (status +0x68/+0x6C, write 1 to clear; bit 26 start, bit 27 end; enable +0x70). Only L0 is raised, and only for the still frame.
- L1 start words `+0x410` / `+0x510` of CamCore0/1 and CLV (`0xF3C20410` / `0xF3C20510`, emulators `907595a`) are load
  requests that clear at once [I]; if CLV keeps them set, its next start fails the check at `0x76C14C` [O] (E6700073
  section 3.5).
- Raw ports [O]: ch30 `0xF3411380`, ch31 `0xF3511380`, programmed for the still with line 0xC40, gap 0xC40, 4168 lines, address space 1 (CP PA 0x80000000), starts 0 and 0xC40: two halves of one 6272-byte picture.
- Still frame [A trigger]: at the next SGC frame start with a raw port started, its L0 PIG events enabled and the sensor link up. Readout = period x lines / V total (SGC1 +0x1020[13:0]) [I]. Start event, then at the end the port data, the end event, GO cleared (ch32/ch33 too, on-chip link [I]), then SGC group B.
- SGC1 enable and stop (`cp-sgc-irq`; emulators `827c079`, E6700064): `+0x1000` bit 0 enables the generator; after the
  firmware clears it (routine `0x2668D0`) the model stops at the next frame start and clears `+0x1010` bit 16
  (running), which the firmware polls [O code and run ef-2; stop timing I]. The `+0x100C` run bit no longer stops it.
- Data: the sensor scene (test pattern) as RGGB, black 512, white 16383 [O tags of the camera's own raw files], in Sony compressed raw, 8 bit per pixel (`hw/misc/a6700-arw2.h`, format [W]; tone curve points [O]); [I] that the port writes the file's strip format, [A] nearest-code rounding.
- SGC groups A/B are anchored to the live view frame (camera V, B 3/4 period later [A]) while the sensor streams, to the still frame during its readout, else free-running at 59.94 Hz [A].
- Run rw-1 (2026-12-24, S2): both halves written; an independent decoder shows the test picture; `0x492C74` and `0x492C20` ran. The ZPD pre-read events (`0xF5800904/908`, INTID 0xA2) of the still frame start and end with it; next stop is the ReadEndBase wait (FOPD end, PRC, Trans end; run rw-3). Emulators `572d568`, `7de8ac5`.

## Code

- hw/arm/sony-a6700-cp.c: the page table `cp_camcore_pages` and its comment block (after `cp_rdcl0_group_bases`), the hook `cp_camcore_written` (before `cp_regs_read`), the call in `cp_regs_write`, the family creation after the RdcL0 loop in `sony_a6700_cp_init_body`, the property (`cp_get_cp_camcore`/`cp_set_cp_camcore` and the `cp-camcore` registration) in the class init.

## Not modelled

- Interrupt sources (INTIDs listed above): no boot-path wait is known [I]; whether the first front-media notify needs one is [U] (not traced).
- Hardware meaning of every word: the RdcL0 kick at +0x2004 (self-clear [U]), the `+0x158/+0x15C`, `+0x104/+0x154` and `+0x100/+0x150` pairs (W1C-style [I], no reader found), `0x80000000` and `0xFED` values.
- DMA, transfer, clock gating, status bits: none found in the construction chain [O/I].
- F3C24000 [U]; F3000000, F3010000, F341A000 (census §6, low confidence).

## Open

- Acceptance: pending (one power-on run, E6700040 section 5). The `=off` path is verified by the inert log line and unit tests only (no control run started).
- Who calls CamHead slots 2..6 and RdcL0 slots 3/4/8, and when [U].
- Parameter-dependence of the 0x773BD0 sub-blocks (census §3 item 7) [U].

## Records

- E6700040
- E6700064 (SGC1 stop)
- E6700045 (plan AJ: CAM2 pages, the four LUT pages and the F3A30000 pinned word)

## Still job ends (cp-camcore-events; emulators 98b73ce, 2026-12-24)

For the still frame only. No statistics, detections or other outputs are written: formats [U].

- SGC1 compare [O registers, I interrupt timing]: `0xF3481050/1054` (line in the low half, `0x3FFE3FFE` = none) raise XSYNC_CAM0_BLANK, INTID 0xBC, a pulse; its handler `0x772716` runs the "Trans end" callback `0x492D24`.
- FOPD unit 0 [O]: the still job subscribes FopdCam0PigInterruption: status `0xF3580764`, enable `+4`, bit 28 start, bit 29 end, INTID 0x68. [I] they are the still frame's start and end. Source ports ch164/165 lose GO.
- PRC [O registers]: status `0xF35A0004` (write 1 to clear), enable `+8`, bit 1 job end, INTID 0x75. [A] a job started before the still frame ends with that frame. Live view jobs get no end: ending them started the Adam face path and a CP fatal stop (run dv-2) [O].
- IDT unit 3 [O registers]: start `0xF3590310`, status `+0x304`, enable `+0x308`, INTID 0x6F; status 1 runs the object detection callback. [I] the status latches only for an enabled unit. [A] 5 ms job time.
- Runs dv-3..dv-5 (S2): ReadEndBase and the OPD wait pass and the CP capture sequence ends [O]. The panel then shows the camera error screen, as in run rw-3 before this change (first at guest 13.6 s) [O]; no develop stage runs [O]. Who raises the error: [U].
- SGC1 start request `+0x1010` bit 0 (emulators `89646bf`): [O] set before the run write `+0x100C`; a start with `+0x100C` bit 0 clear first requires it to read 0 and logs "SGC1 start failed" otherwise (`0x266CE0`), and the stop loops on it. [I] the hardware clears it when it takes the start: at once without `+0x100C` bit 0, else at the next frame start. Run dw-3: no start failure [O]; the camera error screen remains [O].
