# E9480 - ILCE-6700 video-plane mix (NEXT_SESSION step 3): the panel image is composed and scanned out on the CP (VDF -> VPH, with the VFXMIX mixer), not by av-cam `vdt_flow_osd_mix`; register contract decoded statically, no model built, no AP-only path

Date: 2026-12-02. Scope: static decodes only (Ghidra `ghidra-cp` 8091 `cpapp-b.bin`, `a6700_strmap`, a literal-pool scan of `cpapp-b.bin`), plus a grep of the existing run logs. No build, no QEMU run, no machine change. Follows E9464 section 6 and E9286/E9290.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Question and result

Question (step 3): which block mixes the decoded playback YC plane with the OSD and reaches the panel, and what is its contract, so that decoded pixels can reach scanout.

Result:

- **[O static] The panel/EVF/HDMI output and its plane composition are CP functions.** The CP image carries the whole display stack: VDF (`VdfDisplayCmdSetPanelOut`, `VdfDisplayCmdSetOsdAlpha`, `VdfDisplayVphDrvCall.cpp`, `VdfInputVphDrvCall.cpp`), the panel/EVF driver (`[PNL]`, `AVBB_PANELEVF_BootInit`), the panel scanout engine **VPH** (`VPH UpdateOsd`, `VPH UpdateYuv`, `vph_dds_on`, `mtg_set_vph_pnl_*`), the mixer **VFXMIX** (`ddl_VfxmixTransferStart`, `VDF::VfxmixExecutorDevPanel/DevEvf/DevHdmi`) and the display read DMAs **DPLMON/DPLEXT**.
- **[I] E9464 section 6 is corrected:** av-cam `vdt_flow_osd_mix` (AP) is the AP OSD-layer effect step (E9286/E9290: VFX units `0xF3001000/0xF3011000/0xF3101000`, AP AIC ports `0xF30A1200..`), and its output is the OSD buffer that `osdTrans` hands to the CP (`0x9281074E` O1/O2 rows and the icdt/PCIe transfer, `cp-osd-reply` comment, E9449). The YC + OSD composition that the panel shows happens on the CP.
- **[O] AP-only has no guest path to this block.** In AP-only runs the CP is replaced by the `cp-peer` stand-in, so no CP code programs VPH or VFXMIX. The playback YC plane itself is produced by the CP JPEG codec (E9464). Step C is therefore not possible AP-only.
- **Step B decision: no model built.** The contract below is decoded to register offsets and bit positions, but the scanout register file of VPH, the VFXMIX blend semantics and both completion interrupts are [U]. A pixel mixer written now would fabricate composition (AGENTS.md section 4). The CP default is fail-closed, so the first real access will name the page (section 6).

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; Ghidra `/cpapp-b.bin` on 8091 (`a6700-cp`), image base `0x00108000`, ARM:LE:32:v7 (loader variant; Thumb code), 48,721 functions |
| `artifacts/a6700-boot/av-cam.bin` | SHA-256 `d31bdf03e736da47a1195170e8a72a00a3559ee594ac99799e070d5fa30080ad` (AP side, prior decodes E9286/E9290 only; not re-decoded here) |
| strmap | `a6700-cp:/cpapp-b.bin` (`ghidra__a6700-cp__cpapp-b.bin.sqlite`, 38,429 strings) |
| Tools | `python -m tools.research.a6700_strmap --compact search --program a6700-cp:/cpapp-b.bin`; Ghidra MCP `get_functions` / `read_memory` (read-only, nothing renamed or saved); a stdlib literal-pool scan (section 9) |

All CP addresses below are Ghidra addresses (file offset + `0x108000`, docs/A6700_ADDRESS_MAP.md).

## 3. CP AIC port table: the display-path DMA ports [O]

The generic AIC/AIF port table is `DAT_010e3920`, stride 12 bytes: word 0 = port register block, byte 4 = direction (0 read, 1 write), byte 5 = port number in the unit. The accessors use word 0 directly: `FUN_00b44aaa` (busy = `+0x00` bit 0), `FUN_00b44b0a` (`+0x04` bit 31), `FUN_00b44a36` (GO: `+0x00 |= 1`), `FUN_00b44680` (config `+0x00`, `+0x0C`, `+0x18`, `+0x20`, `+0x24`), `FUN_00b4499a` (four {count u16, stride u32} pairs at `+0x28..+0x44`), `FUN_00b44e46` (`+0x60`: two 12-bit fields). This is the same port protocol E9290 decoded on the AP (`+0x00` bit 0 GO/busy cleared by hardware [I], `+0x04` bit 31 flag).

Port indices follow the `PBL_AIC_PORT_*` name order [I]; the order is cross-checked by JPG0 (index `0xD1`) resolving to `0xF55A1200`, inside E9464's codec unit `0xF55A0000` [O].

| Name (strmap) | Index | Port block(s) |
| --- | --- | --- |
| `G10_VFXMIX0_R0/R1/W0` | `0xBE..0xC0` | `0xF5540200`, `0xF5540280`, `0xF5540380` |
| `G10_VFXMIX1_R0/R1/W0` | `0xC1..0xC3` | `0xF5550200`, `0xF5550280`, `0xF5550380` |
| `G10_VFXMIX2_R0/R1/W0` | `0xC4..0xC6` | `0xF5560200`, `0xF5560280`, `0xF5560380` |
| `G11_JPG0..4_R0/W0` | `0xD1..0xDA` | `0xF55A1200/1280` .. `0xF55E1200/1280` |
| `G11_DCVP_R0/W0` | `0xDB..0xDC` | `0xF54C1200/1280` |
| `G12_DPLMON_R0..R3` | `0xDD..0xE0` | `0xF4C06200`, `0xF4C06280`, `0xF4C06300`, `0xF4C06380` |
| `G12_DPLEXT_R2/R3` | `0xE1..0xE2` | `0xF4C46300`, `0xF4C46380` |
| `G13_VPH_R1,R3,R4,R5,R7` | (table `0x010e440c..0x010e443c`) | `0xF42A1280`, `0xF42A1380`, `0xF42A1400`, `0xF42A1480`, `0xF42A1580` |
| `G13_VPH_R8,R9,R10` | (table `0x010e4448..0x010e4460`) | `0xF42A4200`, `0xF42A4280`, `0xF42A4300` |

Related tables [O]: DCD (decompression) units for the display readers at `0x010e7ad8..0x010e7b0c` (`0xF42A2000`, `0xF42A8000`, `0xF42A3000`, `0xF42A9000`, `0xF42AC000`, `0xF42AD000`, `0xF42AA000`, `0xF42AB000` for VPH; `0xF4C30000..0xF4C33000` for DPLMON; `0xF4C48000/0xF4C49000` for DPLEXT), each with a `+0x100` page in the table at `0x00e77bf4..0x00e77c28`; names `PBL_DCD_IP_VPH_R0..R10`, `PBL_DCD_IP_DPLMON_R0/R2/R4/R6`, `PBL_DCD_IP_DPLEXT_R0/R1`.

## 4. VFXMIX (CP mixer): driver and registers [O offsets, I/U semantics]

**Entry:** `ddl_VfxmixTransferStart` = `FUN_00b93850` (strings `0x00fbaaa7`, `0x00fbaaf9`, `0x00fbab42`); its only caller is `FUN_006cc93c` <- `FUN_006bc5f6` <- `FUN_001fa68c` (`VDF::VfxmixExecutor`, logs `[VDF]S_Vfxmix`/`E_Vfxmix`, reached through a vtable, so 0 direct callers [O]). Classes `VfxmixExecutorDevPanel/DevEvf/DevHdmi` (RTTI `0x00cb6b60`, `0x00cb6760`, `0x00cb6920`).

**Instances:** 3 (`uVar2 < 3`), base `0xF5540000 + n*0x10000` [O]. Register pointer tables (one word per instance):

| Table | Register | Writer | Fields [O] |
| --- | --- | --- | --- |
| `0x011a1874` | `+0x1004` | `FUN_00b9335a` | bit 7, bit 8 |
| `0x011a1880` | `+0x107C` | `FUN_00b9335a` | bits 24..28 (5 bits) |
| `0x011a188c` | `+0x1080` | `FUN_00b9342c`, `FUN_00b9351a` (shadow `0x019c9f48 + 4n`) | bits 0..2, 4..6, 16..17, 20; bits 24..25 |
| `0x011a1898` | `+0x10B8` | `FUN_00b9335a` | bits 0..8 (9 bits), 12..14, 16, 20, 24, 28..30 |
| `0x011a18a4` | `+0x1100` | `FUN_00b93336` / `FUN_00b944b8` (shadow `0x019c9f54 + 4n`) | bits 0, 1, 3, 5, 6, 8, 21, 28 |
| `0x011a18b0` | `+0x1118` | `FUN_00b93560` via `FUN_00b9413c` | bit 0 (written 1 before each start) |

**Sequence of one transfer** (`FUN_00b93850`) [O]:

1. Find the acquired instance (`FUN_00b937d6`, table `0x011a18c0`, stride 12).
2. Validate three 0x60-byte layer records: format 1 or 2, width <= `0x800`, height check, rectangle inside the canvas, alignment by format.
3. State machine per instance at `0x019c9ff4 + 4n` (`FUN_00540a54`: 0 -> 1 -> 2 -> 3 -> 0; command 4 = cancel, logs `REGISTER_SET_CANCEL`).
4. Mode registers: `FUN_00b93f34` picks effect `0x10000` (path `FUN_00b944a2`, constants `0x00ce0d48..0x00ce0d5c`) or effect `0` with sub-mode `param[0x4a]` 1 or 2 (path `FUN_00b944b8`, constants `0x00ce0d28..0x00ce0d3c`).
5. `+0x1118 = 1` (`FUN_00b9413c(0, n)`).
6. DMA descriptors (`FUN_00540bc0` -> `FUN_00b94156`): for each of the three ports (R0, R1, W0) with layer format 1 = 32 bpp or 2 = 16 bpp:
   - start address = 64-bit base (`+0x10/+0x14`) + ((y + offset) * stride + x) * bpp / 8, translated through the 4-entry address window table `0x00cd07e0` (error string `dgis_VfxmixAifSetDmaSize`);
   - line bytes = width * bpp / 8, line count = height - 1, line gap, a vertical-flip variant when `+0x08 == 1`;
   - written by `FUN_00b45370` (port config), `FUN_00b4557a` (sizes), `FUN_00b45860` (stored request), `FUN_00b4594e` (`+0x60` pair).
7. Busy checks (`FUN_00b942d0`: six reads each of `+0x00` bit 0 and `+0x04` bit 31 per port), then **GO** on each enabled port (`FUN_00b943a6` -> `FUN_00b4568c` -> `FUN_00b44a36`).

**Completion [U]:** the strings `INT_NO_XSYNC_VFXMIX0..2` (`0x00fcf5e0`, `0x00fcf5f5`, `0x00fcf60a`) and the VDF callbacks `[VDF]E_VfxmixCb`/`H_VfxmixCb`/`P_VfxmixCb` (`FUN_001fb90c`, `FUN_001fb948`) exist; the INTID and the status register are not decoded. The MTG sync generator has per-instance VFXMIX timing (`MTG_REG_SYN_VFXMIX0..4_PERIOD/WINDOW/HSMODE`, `FUN_00b7231c..`), so a VFXMIX frame is sync-paced [I].

**Semantics [U]:** which port carries the YC plane and which the OSD, the blend formula, the role of the 9-bit `+0x10B8` field (alpha [I] by width only), the output format of W0, and whether VFXMIX's output feeds VPH or only the EVF/HDMI path.

## 5. VPH (CP panel scanout) [O API, U registers]

- **[O]** VPH unit at `0xF42A0000` (port blocks `0xF42A1200..`, `0xF42A4200..`, DCD units `0xF42A2000..0xF42AD000`, section 3). MTG timing: `MTG_REG_SYN_VPH_PNL_PERIOD/WINDOW`, `MTG_REG_SYN_VPH_LINE_*` (`FUN_00b732f4`, `FUN_00b7338c`, `FUN_00b7352c`, `FUN_00b735c4`).
- **[O]** Plane API: OSD update `FUN_006ccd44` -> `FUN_00ba525a` posts command `0x20` with a 0x40-byte descriptor to the VPH task queue `0x906605A9` (`FUN_00baac9c`); YUV update `FUN_006cc978` -> `FUN_00ba500e` posts command `0x22` with a 0x98-byte descriptor to the same queue. `FUN_00ba9fc4` only logs and caches the OSD descriptor (per output slot, `0x022685f0 + slot*0x70`).
- **[O]** The VDF debug path `FUN_001f47f4` (`VPH UpdateOsd`, case `0xE3`/`0xE6`) builds an OSD descriptor with a 64-bit buffer address, **640 x 480** (`0x280`, `0x1E0`) and the same window size, and calls the API three times with output select 2, then 4 or 6, then 1 [I: the three outputs, panel/EVF/line]. `VPH UpdateYuv` uses 640 x 480 too in that debug path.
- **[U]** The VPH register file (plane base, stride, format, alpha, enable, commit and vsync bits) is programmed by the VPH task behind queue `0x906605A9`; that task was not decoded in this cycle. `ddl_vph_check_memtype` (`FUN_00545b5c`) classifies buffer addresses through the window tables `0x00cd0fe0`, `0x00cd08e0`, `0x00cd0960`, `0x00cd0f60`.
- **[U]** DPLMON (`0xF4C06200..`, 4 read ports, MTG `DPLMONAB/CD/E/F`) and DPLEXT (`0xF4C46300..`): display readers whose relation to VPH is not decoded.

## 6. CP machine state and run evidence

- **[O static, grep]** `sony-a6700-cp.c` maps none of `0xF42A0000..`, `0xF4C00000..0xF4C7FFFF` or `0xF5540000..0xF556FFFF`. The CP catch-all is fail-closed (first access prints `UNMAPPED` and exits 2), so the first real VPH/VFXMIX/DPL access in a co-sim run will stop with its address. That is the correct default; no window was added.
- **[O-neg]** No `*.log` under `artifacts/a6700-boot/` contains an `UNMAPPED` line for `0xF42A....`, `0xF554..`-`0xF556..`, `0xF4C0....` or `0xF4C4....`: no CP run so far has reached the display path. The top `UNMAPPED` addresses in those logs are the CamCore RdcL0 pages (`0xF3820158`, `0xF3410158`, E9291).
- **[O]** The AP scanout tap (`display-scanout`, E9271/E9392/E9445) shows the AP OSD buffers (MA units `0x40F/0x40E`). That stays a host-side view of the OSD plane, not the panel.

## 7. Contract for a future CP display model (to implement after M6 reaches it) [A shape, O offsets]

Order follows the expected first access. Every item is an opt-in property on `sony-a6700-cp`, default off, fail-closed for every unlisted offset.

1. **VPH OSD + YC planes (panel path first):** decode the VPH task (queue `0x906605A9`, commands `0x20` OSD and `0x22` YUV) down to its register writes on `0xF42A0000..` and the VPH read ports `R1..R10`. Model the scanout as reading only guest-programmed port descriptors (address, line bytes, count, stride from `+0x0C..+0x44` of each port block) at the MTG VPH_PNL period, and present the planes the guest enabled, in the guest-programmed order and alpha. Present nothing until a guest commit is seen.
2. **AIC port completion:** `+0x00` bit 0 is set by the guest (GO) and must be cleared by the model only when the DMA it describes has been performed from or to guest memory (E9290 rule: no clear after N polls).
3. **VFXMIX:** map `0xF5540000 + n*0x10000` (n = 0..2) with the six registers of section 4 as guest-visible storage plus the R0/R1/W0 ports; blend only after the `+0x1080/+0x10B8/+0x1100` semantics are decoded from the VDF executor (`FUN_001fa68c`) and its parameter tables `0x00ce0d28`/`0x00ce0d48`. Until then refuse (log and stop) on GO of a VFXMIX port.
4. **Interrupts:** decode `INT_NO_XSYNC_VFXMIX0..2` and the VPH vsync INTIDs from the CP GIC registration table before raising anything.
5. **Verification:** one co-sim run after M6 that reaches playback: the CP JPEG model (E9464 section 5) writes YC, the VDF YUV update names that buffer, and the VPH model presents a frame whose YC bytes hash-equal the codec output region; negative control: with the property off the CP stops `UNMAPPED` at the first VPH page.

## 8. Unknowns and next boundary

- [U] VPH register file and its vsync/commit handshake (the VPH task behind `0x906605A9`).
- [U] VFXMIX blend semantics, output format, and whether it is on the panel path or only EVF/HDMI.
- [U] INTIDs of `XSYNC_VFXMIX0..2` and the VPH frame interrupt.
- [U] How the AP OSD reaches CP memory in co-sim (the `0x9281074E` O1 handle and icdt transfer; E9449 notes it is not modelled).
- **Next boundary:** M6 co-sim must first reach the CP display path (NEXT_SESSION step 1). The cheapest next static step is the VPH task decode (queue `0x906605A9`, commands `0x20`/`0x22`) to the `0xF42A....` register writes.

## 9. Commands

```text
python -m tools.research.knowledge_map query vdt_flow_osd_mix
python -m tools.research.a6700_strmap --compact search --program a6700-cp:/cpapp-b.bin --regex -i "vfxmix|Mix Addr|OsdId|OSDBuffer|OsdTrans"
python -m tools.research.a6700_strmap --compact search --program a6700-cp:/cpapp-b.bin --regex "PBL_AIC_PORT_G(9|10|11|12)_|INT_NO_XSYNC"
python -m tools.research.a6700_strmap --compact search --program a6700-cp:/cpapp-b.bin --regex -i "vph"
python -m tools.research.a6700_strmap --compact search --program a6700-cp:/cpapp-b.bin --regex -i "dplmon|dplext"
# Ghidra MCP ghidra-cp (read-only): get_functions 0x00b93850, 0x00540a54, 0x00540bc0, 0x00b94156, 0x00b9413c, 0x00b942d0,
#   0x00b943a6, 0x00b937d6, 0x00b93f34, 0x00b93560, 0x00b4568c, 0x00b44aaa, 0x00b944a2, 0x00b944b8, 0x00b44a36, 0x00b44b0a,
#   0x00b45512, 0x00b93336, 0x00b9351a, 0x00b9342c, 0x00b45370, 0x00b4557a, 0x00b45860, 0x00b4594e, 0x00b44680, 0x00b4499a,
#   0x00b9335a, 0x00b447e2, 0x00b44e46, 0x001f47f4, 0x006cc93c, 0x006cc978, 0x006ccd44, 0x00ba525a, 0x00ba500e, 0x00545b5c,
#   0x00ba9fc4, 0x006bc5f6, 0x001fa68c
# read_memory 0x011a1840 (96 B), 0x010e4208 (108 B), 0x010e42ec (216 B), 0x010e43c0 (168 B), 0x010e3ff8 (120 B)
# literal-pool scan: every aligned u32 of cpapp-b.bin in [0xF4C00000,0xF4C80000), [0xF5540000,0xF5570000), [0xF4290000,0xF42C0000)
grep -rhoE --include="*.log" "UNMAPPED [a-z]+ addr=0x[0-9a-f]+" artifacts/a6700-boot | sort | uniq -c | sort -rn
```

Repeatability: all static facts re-derive from the commands above on the identified inputs. No run, no build, no test (no code changed).
