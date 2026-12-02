# E9481 - ILCE-6700 CP VPH task decoded statically: plane commands are staged per output slot and applied once per frame on a VPH sync interrupt; AIC-port plane descriptors, OSD/YUV register groups, VPH status/IRQ registers and the INTIDs of VPH (0xA0, 0xC5, 0xC6) and VFXMIX (0x76..0x78, 0xEF..0xF1); slot 1 is the line/HDMI output, not the panel

Date: 2026-12-02. Scope: static decodes only (Ghidra `ghidra-cp` 8091 `/cpapp-b.bin`, read-only HTTP `get_functions`; `tools.research.cp_image_index`; `tools.research.a6700_disasm`; stdlib table reads). No QEMU run, no build, no code change. Follows E9480 sections 5, 7 and 8.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Question and result

Question (E9480 next step): decode the VPH task behind queue `0x906605A9` (command `0x20` OSD plane update, `0x22` YUV plane update) down to its MMIO writes at `0xF42A....`, give the register contract and the write order of one frame update, the VPH/VFXMIX interrupt numbers, and whether VFXMIX is on the panel path.

Result:

- **[O] The queue does not program hardware.** Its receiver `FUN_005430c4` only copies each command into a per-output staging record (base `0x02263BB0`, stride `0x488` per output slot) and converts the 64-bit buffer address to an AIF address. The hardware is programmed later by the frame-apply function `FUN_00BCC2C2`. The VPH task `FUN_0054F828` runs it when event flag `0x48` is set by a VPH sync interrupt (section 4).
- **[O] Output slot numbering:** VDF device P (panel) = slot 2, E (EVF) = slot 4, H (HDMI) = slot 1 (section 3). E9480's reading of the debug calls ("2, then 4 or 6, then 1" = panel, EVF, line) is confirmed. **Correction to the VPH-port naming of E9480 section 3 and C8551:** the VPH AIC ports `R1/R3/R7/R8/R9` serve **slot 1 (line/HDMI)**. The panel (slot 2) uses `R5` for OSD and, only when its reader type is 1, `R4/R10` for YUV (section 5.4).
- **[O] Plane DMA = generic AIC read ports.** Plane base, line bytes, two-level step/count and the field-2 option are written into AIC port blocks with the same port protocol as E9480 section 3 and E9290. The per-frame start is the port **GO** bit (`+0x00` bit 0). No separate VPH commit/latch register is written in the OSD or YUV apply paths [O-neg, section 6].
- **[O] Interrupts:**
  - VPH status INTID **`0xA0`** (status `+0x00A0`, write-back `+0x00A4`, enable `+0x00A8 = 0xF0`);
  - VPH sync INTIDs **`0xC6` (`VPH_NTSCV`)** and **`0xC5` (`VPH_PALV`)**;
  - `VFXMIX0..2` **`0x76..0x78`**;
  - `INT_NO_XSYNC_VFXMIX0..2` **`0xEF..0xF1`** (section 7).
- **[O-neg/I] VFXMIX is not a VPH stage.** No function on the VPH task's apply paths touches `0xF554....-0xF556....`. VFXMIX is a memory-to-memory mixer (R0, R1 -> W0) started at its own XSYNC interrupt, with per-device executors (DevPanel/DevEvf/DevHdmi). It can feed the panel only as a buffer producer upstream of VPH [I, not traced].
- **Decision:** a pixel-presenting VPH model is still not justified (section 9). The panel slot's reader type is a runtime setting, the non-type-1 YUV reader is not identified, and no co-sim run has reached the display path.

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (as E9480); Ghidra `/cpapp-b.bin` on 8091, base `0x00108000`; CP address = file offset + `0x108000` |
| Tools | Ghidra HTTP `GET /get_functions` (fields `decompiled_code`, `callees`, `refs`, `callers`; nothing renamed, retyped or saved; Ghidra scripting is disabled on the server and was not used); `python -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query {xref,mmio,callers}`; `python -m tools.research.a6700_disasm disasm ... --base 0x108000 --arch thumb --space vaddr`; a stdlib reader for the tables in section 7 |
| Call-graph walk | A breadth-first walk over Ghidra `callees` (callees restricted to `0x00500000..0x00BD0000`) collecting decompiler `refs` >= `0xF0000000`. The script is in the session scratchpad, not in the repo. Roots: `0x00BBCDBA` (depth 6, 147 functions), `0x00BBF900,0x00BC0A98` (depth 5, 373 functions), `0x00BCC2C2` (depth 3) |

## 3. Command path and output slots [O]

| Step | Address | Behaviour |
| --- | --- | --- |
| OSD post | `FUN_00BA525A` | `FUN_00BA9FC4(desc)` (log/cache), then `FUN_00BAAC9C(0x906605A9, 0x20, desc, 0x40)` |
| YUV post | `FUN_00BA500E` | `FUN_00BA9BB0(desc)`, then `FUN_00BAAC9C(0x906605A9, 0x22, desc, 0x98)` |
| Message | `FUN_00BAAC9C` | allocates `len + 4`, word 0 = command, then the descriptor; sends with `FUN_00558AC4` |
| Drain | `FUN_00BA5D3A` (and `FUN_00BA5C76`) | reads the queue count (`FUN_005597A8`) and calls `FUN_005430C4(0x906605A9, 0x02263BB0)` per message; both are called first in `FUN_00BCC2C2` |
| Receiver | `FUN_005430C4` | switch over commands 1..`0x23`, `0xBC`, `0xBD`; each command sets a dirty byte and copies its payload into the slot record |

Commands `0x20` and `0x22` in the receiver (`p` = payload words, `S(s)` = `0x02263BB0 + s*0x488`):

| Cmd | Slot `s` | Dirty byte | Payload copy | Address conversion |
| --- | --- | --- | --- | --- |
| `0x20` OSD | `p[12]` (payload `+0x30`) | `S(s)+0x190` | 16 words to `S(s)+0x198` | `p[0..1]` (64-bit) looked up in the 4-record window table `0x00CD07E0` (E9470 section 3.6) and replaced in place by the AIF address; original kept at `0x02265BA0 + 8s` |
| `0x22` YUV | `p[26]` (payload `+0x68`) | `S(s)+0x38` | `0x98` bytes to `S(s)+0x40` | same, original kept at `0x02265B68 + 8s` |

An address outside all four windows logs `vph_command_rcv_api` and stores 0.

**Slot numbering [O]:** the VDF builders `FUN_001F6ACC` (YUV raw) and `FUN_001F71FC` (OSD) store the slot word from the VDF device id: 1 -> 2, 2 -> 4, 4 -> 1, 8 -> 5, `0x20` -> 6, others -> 7. `FUN_001F6CBC` logs `_VDF_P_UpdYuv` / `_VDF_E_UpdYuv` / `_VDF_H_UpdYuv` for device 1 / 2 / 4. So the panel is slot 2, the EVF slot 4 and HDMI slot 1.

The VPH driver has two code paths:

- slot 1, written as `param_1 == 1` in every apply function;
- slots 2..6, loops over `n = slot - 2 < 5` gated by a per-output reader type `*(0x019CA308 + 4n)`. Type 3 = output off. At most one output of type 0 and one of type 1 (`FUN_00545FB4`). The value is runtime state in `.bss` [U for the panel].

## 4. Task, event flags and frame apply [O]

- **Task** `FUN_0054F828`:
  - calls `FUN_00BCC1C8` once (initial applies);
  - then loops on `FUN_005DDBD4(0x48, mask 0x3F3F13, ...)` and clears the received bits.
  - It runs the frame apply `FUN_00BCC2C2` through `FUN_00BCC544`:
    - on event bit `0x100`;
    - on bits `0x3` only in VPH modes 6/7/8 (`FUN_00BAD1A0`).
  - Bits 16..19 call `FUN_00BAB8D8(0..3)`; bit `0x10` repeats `FUN_00BCC1C8`.
- **Event sources:**

  | Event `0x48` bit(s) | Source |
  | --- | --- |
  | `0x1` | `VPH_NTSCV` ISR `0x00BC7326` / `0x00BC733E` |
  | `0x2` | `VPH_PALV` ISR `0x00BC73EE` |
  | `0x10000..0x80000` | VPH ISR `0x00BC7524` from status bits 4..7 |
  | `0x100`, `0x200` | `0x00BC7294` / `0x00BC729E`, and `0x0054F368` |
  | `0x400`, `0x800` | `0x0054F368` |

  - `0x0054F368` is a callback registered at `0x00BC75EC` through `FUN_007957C4(0x14, ...)` [I: a timer or sync service].
  - The sources of the `0x00BC7294` / `0x00BC729E` setters are [U] (no direct call sites; pointer use not traced).
- **Frame apply `FUN_00BCC2C2`, in order:**
  1. optional debug marker (section 5.1, `+0x0038` bit 11 = 1);
  2. drain the queue into the slot records (`FUN_00BA5D3A`, `FUN_00BA5C76`);
  3. mode handling `FUN_00BA5D96`;
  4. per-slot state `FUN_00BA5E14`, `FUN_00BA5F06`;
  5. ...
  6. **YUV planes** `FUN_00BA6B34`:
     - slot 1: `FUN_00BBF1A8(1, S(1)+0x40, 0x02263D9C, ...)`, then the plane builder `FUN_00BBF900` and the GO step `FUN_00BC0A98` (`FUN_00BC0A98` is reached from `FUN_00BA869A` and `FUN_00BC0B56`);
     - slots 2..6: `FUN_00BA6922(s)` -> `FUN_00BBF1A8(s, ...)` and `FUN_00BC0B56(s)`;
  7. ...
  8. **OSD planes** `FUN_00BA73FE`:
     - slot 1: `FUN_00BBCDBA(S(1)+0x198, dirty)`;
     - slots 2..6: `FUN_00BA6CEA` -> `FUN_00BBD168(S(s)+0x198, dirty)`;
  9. clear all dirty bytes `FUN_00BA7430`;
  10. status logging `FUN_00BA7A24` (reads `+0x1004`, `+0x1520..+0x1528`, `+0x0460/+0x0464`, `+0x0048..+0x0090`, `0xF42A2004`, `0xF42A3004` and logs them; no writes);
  11. debug marker off.

## 5. VPH register contract (unit `0xF42A0000`) [O offsets/fields, I/U semantics as labelled]

### 5.1 Unit-level registers

| Offset | Access (writer/reader) | Value [O] | Meaning |
| --- | --- | --- | --- |
| `+0x00A0` | read in the VPH ISR (`FUN_00BC95B2` -> `0x00B9FFE0`) | status | interrupt status; bits 4..7 -> event `0x48` bits 16..19 [O] |
| `+0x00A4` | `FUN_00BC95B6` -> `0x00B9FFEA`, written with the value read from `+0x00A0` at the end of the ISR | status | clear by write-back [I: write-1-to-clear] |
| `+0x00A8` | `0x00B9FFF4`, once in init `FUN_00545FB4` (`0x0054605E`) | `0xF0` | interrupt enable for status bits 4..7 [I] |
| `+0x0038` low 16 | `FUN_00BA9380(val, nbits, shift)` via shadow `0x02267730` -> `0x00B9FDFE` (`pkhbt` keeps the high half) | bit 11 = 1/0 around the frame apply, bit 9 in the NTSCV ISR, bit 10 in the PALV ISR, only when `FUN_00BB749E() == 1` | debug timing markers [I] (the same gate sets `0xF3015000 = 1`, `0xF3000338 = 0xFFFF` in `FUN_00BA9332`); not a commit |
| `+0x0100` | `FUN_00BCBAF6(rec)` (init `FUN_00545FB4`; mode switch `FUN_00BAD0B8`) | 7 one-bit fields: bits 0, 12, 16, 20, 24, 28, 29 from `rec[6], [5], [4], [3], [2], [1], [0]` | output path enables [I] |
| `+0x0108` | `FUN_00BCBB42(x)` = `x << 4`; `FUN_00BCBB4C` = `(old bit 4) << 4 | 1` | bit 4 select, bit 0 trigger | path-switch kick, mode switches only [I] |
| `+0x002C` | `FUN_00BC94EE` in `FUN_00BAD064` | `0x11` | [U] |
| `+0x0110`, `+0x012C`, `+0x0130`, `+0x0134`, `+0x019C` | mode switch `FUN_00BAD0B8` (`FUN_00BCC194`, `FUN_00BCBE3A`, `FUN_00BCBE56/5A`, `FUN_00BCBE5E`, `FUN_00BCBDCC`) | bit fields | [U] |

### 5.2 AIC plane read ports (generic accessors, port block `P`)

Port numbers index the AIC table `0x010E3920` (12-byte entries `{port block, dir, hw port, seq, pad, unit base}`). Names follow the strmap order (`PBL_AIC_PORT_G13_VPH_*`). E9480 listed these port blocks only; the 0xE9.. indices below are new here.

| Index | Name | Block | Used by [O] |
| --- | --- | --- | --- |
| `0xE9` | VPH_R1 | `0xF42A1280` | slot 1 YUV strip 0 |
| `0xEA` | VPH_R3 | `0xF42A1380` | slot 1 OSD |
| `0xEB` | VPH_R4 | `0xF42A1400` | slots 2..6 YUV strip 0 (type 1) |
| `0xEC` | VPH_R5 | `0xF42A1480` | slots 2..6 OSD (any type) |
| `0xED` | VPH_R7 | `0xF42A1580` | slot 1 YUV strip 1 |
| `0xEE` | VPH_R8 | `0xF42A4200` | slot 1 YUV strip 2 |
| `0xEF` | VPH_R9 | `0xF42A4280` | slot 1 YUV strip 3 |
| `0xF0` | VPH_R10 | `0xF42A4300` | slots 2..6 YUV strip 1 (type 1) |

Port register writes (`FUN_00B45370` -> `FUN_00B44680`, `FUN_00B4557A`/`FUN_00B4499A`, `FUN_00B45814` -> `FUN_00B44BA6`, GO `FUN_00B4568C` -> `FUN_00B44A36`). `d` is the 0x18-byte port descriptor and `z` the size record.

| Port reg | Value | Plane meaning (OSD `FUN_00BBDE96`, YUV `FUN_00BC1B58`) |
| --- | --- | --- |
| `P+0x00` | `(d[0]&3)<<1 | (d[1]&1)<<3 | (d[2]&1)<<4` (+ `d[3]` bit 5 on write ports; mode bits 11/12, 16..19 for modes 3/4) | `d[0] = 1` -> bit 1 set; `d[1]` = horizontal-reverse flag (OSD: descriptor mode 1 or 3 starts at line end - 8) [I]; mode 0 (linear) |
| `P+0x20` | `d+0x08` | AIF plane address bits 0..23 (`FUN_00BC2112`: `lo & 0xFFFFFF`) |
| `P+0x18` | `d+0x0C` | AIF address bits 24..33 (`lo >> 24 | (hi & 3) << 8`) |
| `P+0x24` | `d+0x10` | line bytes (OSD: bytes-per-pixel x width) [I] |
| `P+0x0C` | `d+0x14` | write ports only (not used here) |
| `P+0x28` / `P+0x2C` | `z.step0` / `z.count0` | OSD: `+0x14` / `+0x18` of the plane record (`FUN_00BBDC40`); YUV: strip `[-3]` / `[-2]` |
| `P+0x30` / `P+0x34` | `z.step1` / `z.count1` | OSD: 0 / `+0x2C` (`0x5F` or 0); YUV: 0 / 0 |
| `P+0x38..+0x44` | 0 | unused levels |
| `P+0x14` bit 8 | `FUN_00B45814` | second-field flag (OSD record `+0x1C`; YUV strip `[-1]` low byte) [I] |
| `P+0x00` bit 0 | `FUN_00B44A36` after busy check `P+0x00` bit 0 == 0 (`FUN_00B44AAA`) | **GO**, per frame |

Plane address arithmetic (OSD, `FUN_00BBDC40`) [O]:
- start = base + `y*stride + x` (descriptor halfwords `+0x08` stride, `+0x0C` x, `+0x0E` y; `+0x10` width, `+0x12` height). Width and height are forced to 640 x 480 when the mode word that `FUN_00BBE3DE` writes (`uStack_30` of `FUN_00BBCE90`) is 1 [O]; that mode's meaning is [U].
- line step = `2*bpp*stride - bpp*width` in the two-field case, otherwise `bpp*stride - bpp*width`.
- vertical flip: start at the last line, negative step.
- Exact count semantics (`count0 = 2`, `count1 = 0x5F` in the forced 640 x 480 case) are [U].

### 5.3 Slot 1 (line/HDMI) OSD layer (`FUN_00BBCDBA` -> `FUN_00BBCE90`)

| Register | Writer | Value [O] |
| --- | --- | --- |
| port `0xEA` (VPH_R3) | `FUN_00BBDE96` | section 5.2 |
| `0xF42AE030` | `FUN_00BC7D32` | field-2 address bits 0..23 (record `+0x20`) [I] |
| `0xF42AE038` bit 0 | `0x00B9B760` | second-field flag (same as port `+0x14` bit 8) |
| `0xF42AE038` bits 8..10 | `FUN_00BC7D48` | 0 in this path |
| `+0x0184` bit 1 | `FUN_00BA45FA` (via `0x00BCBDC4`) | 1 when the OSD apply succeeds, else 0 -> OSD layer enable [I] |
| `+0x0448` | `0x00B9BD88`, `FUN_00BC7E4A` | bits 0..11 = width (`0x280` in the forced case); bits 16..25 = plane record `+0x70` [U] |
| `+0x044C` bits 0..10, `+0x0414` bit 0, `+0x041C` bit 0 | `0x00BC7E5E`, `0x00BC7E46`, `0x00BC7E62` | [U] |
| `+0x018C`, `+0x0190` | `FUN_00BCC12E` | two 13-bit pairs: output rectangle [I] |
| per division `i` < 4: `+0x045C` / `+0x04BC` / `0xF42AE25C` / `0xF42AE2BC` bits 0..11 | `FUN_00BC807C` (+ function table `0x00E7C2EC`) | division width [I] |
| scaler block `0xF42A6500 + 0x200*i`: `+0x04` (2 x 13 bit), `+0x10` (2 x 15 bit), `+0x14` (14), `+0x18` (16), `+0x1C` (17), `+0x20` (12) | `FUN_00BC8B5E` | scaler coefficients. The ratio is `(out << 13) / in` (`0x2000` = 1.0) per axis (`FUN_00BBD54C`) [O]; field meaning [U] |
| `0xF42A6x38` bits 0, 1, 8, 12; `0xF42A6x3C` bits 0, 4, 8, 16..18; `0xF42A6x0C` bits 8, 12 | `FUN_00BC8D28`, `FUN_00BC8D92`, `FUN_00BC8DFC/E1C` | scaler mode bits [U] |
| `0x00B9BBA2`, `0x00B9BD9A` thunks | `FUN_00BBCE90` end | plane record `+0x18 != 0`, `+0x12` [U] |
| GO port `0xEA` | `FUN_00BBCDBA` | when the stored descriptor `0x02293A68` is valid |

### 5.4 Slots 2..6 (panel = 2, EVF = 4)

- **OSD** (`FUN_00BBD168` -> the same `FUN_00BBCE90`/`FUN_00BBDE96` with `param_1 = s`):
  - port **`0xEC` (VPH_R5)**;
  - the field-2 registers go through the type-indexed table `0x011A5CF0` (stride `0x24`):

    | Reader type | Field flag | Address low 24 | Bits 8..10 |
    | --- | --- | --- | --- |
    | 0 | `0xF42AE028` bit 0 | `0xF42AE020` | `0xF42AE028` bits 8..10 |
    | 1 | `0xF42AE058` bit 0 | `0xF42AE050` | `0xF42AE058` bits 8..10 |

  - types 2 and 3 have 9-entry rows at `0x011A5D38` / `0x011A5D5C` [U].
- **YUV** (`FUN_00BC1B58` / GO `FUN_00BC0A98`):
  - only reader type 1 uses VPH AIC ports, `0xEB` (R4) then `0xF0` (R10);
  - for any other type the port list is zero and `FUN_00B45370(0, ...)` addresses table entry 0, which has no port block [O]. So the non-type-1 YUV reader is not a VPH AIC port [O]. Which block reads it is [U] (candidate: DPLMON `0xF4C06200..`, "monitor" readers, [I]).
- The panel's reader type `*(0x019CA308)` is [U].

### 5.5 Slot 1 YUV (`FUN_00BBF900`, `FUN_00BC1B58`, GO `FUN_00BC0A98`)

Up to 4 strips (count = plane record word 2). Ports in order `0xE9`, `0xED`, `0xEE`, `0xEF`. GO is issued per strip whose enable word (record `+0x11C + 0x30*i`) is non-zero.

Per strip `i` [O]:
- strip DCD registers `0xF42AE010` / `E070` / `E080` / `E090` = 24-bit value (`FUN_00BC7C26`, plus function table `0x00E7C164 + 0x24*i`);
- `0xF42AE01C` / `E07C` / `E08C` / `E09C` bits 0..9 (`FUN_00BC7C60`, table `0x00E7C174..`).

Geometry and scaler groups written by the walk [O offsets, U meaning]:

| Group | Registers |
| --- | --- |
| input plane | `+0x6000..+0x6094` (`+0x6004/+0x6014/+0x6018` 13-bit pairs, `+0x6040..+0x6068` 12-bit fields with bit 28 enables, `+0x6050` 3 x 7 bit, `+0x6080..+0x6094`) |
| strip scalers | `+0x6x04..+0x6x78` (x = 1..4) |
| strip window | `+0x6E00 + 0x20*i` (`+0` bit 4, `+4` 13 bit, `+8` 7 bit) |
| mode | `+0x6D00..+0x6D14` |
| layer / mix | `+0x0240..+0x0274` (bits 0..1, 12, 24) |
| — | `+0x0194/+0x01AC/+0x01B0`, `+0x0450..+0x0458`, `+0x04A8..+0x04B4`, `0xF42AE248..E2B4`, `+0x0CC0..+0x0DD8` (4-bit / 12-bit / 13-bit fields), `+0x035C/+0x03DC/0xF42AE15C/E1DC` (17-bit `<< 3`), `+0x7070` |

## 6. One frame update, write order (slot 1, the fully decoded case) [O order, I timing]

1. VDF posts `0x22` and/or `0x20` to `0x906605A9` (any time).
2. A VPH sync interrupt (`0xC6` or `0xC5`) sets event `0x48` bit 0 or 1, or the `0x100` source fires. The VPH task wakes and runs `FUN_00BCC2C2`.
3. The queue is drained into the slot records; buffer addresses become AIF addresses.
4. YUV: for each strip,
   - busy check `P+0x00` bit 0;
   - `P+0x00`, `P+0x24`, `P+0x20`, `P+0x18`, then `P+0x28..+0x44`, `P+0x14` bit 8;
   - strip DCD registers `0xF42AE0x0/0xF42AE0xC`;
   - the geometry and scaler groups of 5.5;
   - **GO** `P+0x00` bit 0 for each enabled strip port.
5. OSD:
   - geometry and scaler (`+0x0448/+0x044C`, division widths, `0xF42A6x00` blocks, `+0x018C/+0x0190`);
   - port `0xEA` descriptor as in step 4;
   - `0xF42AE030/E038`;
   - `+0x0184` bit 1 (layer on/off);
   - **GO** port `0xEA`.
6. Dirty bytes are cleared, and the status registers are read for logging.
7. Afterwards the VPH ISR (`0xA0`) reads `+0x00A0`, posts event bits 16..19 for status bits 4..7 and writes the status back to `+0x00A4`.

- **[O-neg]** No commit, update or latch register is written after the port GO bits in this path. The walks rooted at `FUN_00BBCDBA` and `FUN_00BBF900/FUN_00BC0A98` contain no write-only "update" bit other than the port GO bits and `+0x0184` bit 1.
- **[I]** The VPH registers and port descriptors take effect at the next VPH frame sync, because the apply runs just after a sync interrupt. That the hardware double-buffers them is [U].

## 7. Interrupt numbers [O]

**Name table [O].** `0x00E8CB98` is an array of string pointers indexed by INTID. It is validated by `INT_JPEG0..4` at INTIDs `0x8E..0x92`, which equal E9470's INTNO entries.

**Registration [O].** INTNO entries have E9470's layout: 0x1C bytes, `+0x00 = 0xFFFFFFE1`, `+0x0C` INTID, `+0x14` Thumb handler. A scan of the whole image for that layout gives:

| INTID | Name (table) | INTNO entry | Handler | Entry `+0x04/+0x08`, `+0x18` | Behaviour [O] |
| --- | --- | --- | --- | --- | --- |
| `0xA0` | `VPH` | `0x00E8C1F0` | `0x00BC7525` | 2, 2, 0 | reads `+0x00A0`, sets event `0x48` bits 16..19 from status bits 4..7, writes status to `+0x00A4` |
| `0xC6` | `VPH_NTSCV` | `0x00E8C20C` | `0x00BC72AB` | 2, 2, 2 | sets event `0x48` bit 0 (frame tick), debug marker bit 9 |
| `0xC5` | `VPH_PALV` | `0x00E8C228` | `0x00BC7371` | 2, 2, 2 | sets event `0x48` bit 1, debug marker bit 10 |
| `0x76..0x78` | `VFXMIX0..2` | `0x00E8C0D8`, `0x00E8C0F4`, `0x00E8C110` | `0x00B93C7B`, `0x00B93E01`, `0x00B93E07` | 2, 2, 0 | `0x00B93C80(n)`: notifies `0x2800000` code `0xF6` and `0x2600000` code 2 with a result from `0x005E21D8`/`0x005E2088(n + 0x46)` [U: completion or error] |
| `0xEF..0xF1` | `INT_NO_XSYNC_VFXMIX0..2` | `0x00E8C12C`, `0x00E8C148`, `0x00E8C164` | `0x00B93E0D`, `0x00B93E75`, `0x00B93E7B` | 2, 2, 2 | `0x00B93E12(n)`: if the instance is armed (`0x011A18BC + 12n`, `+8 == 1`): state 3 (`FUN_00540A54`), **GO on its enabled ports** (`0x00B93EC8` -> `FUN_00B943A6`), notify `0x2900000` code 1, state 0; otherwise notify code 2 |

GIC input = INTID - 32. The meaning of the entry words `+0x04/+0x08/+0x18` (`+0x18` = 2 on the sync interrupts) is [U]; edge/level is [A].

## 8. VFXMIX and the panel path

- **[O-neg]** None of the 147 + 373 + 83 functions reached from the VPH apply roots references `0xF5540000..0xF556FFFF`. The VPH task neither programs nor waits for VFXMIX.
- **[O]** VFXMIX has two read ports and one write port per instance (E9480). Its transfer is armed by `ddl_VfxmixTransferStart` and started by GO at its `XSYNC_VFXMIX` interrupt (section 7). VDF has `VfxmixExecutorDevPanel/DevEvf/DevHdmi`.
- **[I]** VFXMIX is a memory-to-memory mixer that VDF can use for any output. Its W0 buffer reaches the panel only if VDF then names that buffer in a VPH plane update (`0x22`/`0x20`). That hand-off is not traced, so whether the panel image in a given mode passes through VFXMIX is [U].

## 9. Model decision

Not justified yet for pixel presentation:
- (a) the panel slot's reader type (`0x019CA308`) is runtime state, and for types other than 1 the YUV reader is not a VPH AIC port and is unidentified;
- (b) the plane geometry counts and the scaler and DCD fields are [U];
- (c) no CP co-sim run has reached `0xF42A....` (E9480 section 6, still [O-neg]).

Minimal scope once a co-sim run stops `UNMAPPED` on a VPH page (opt-in, default off, fail closed for every offset not listed):

1. **Interrupt and frame-tick core:**
   - a storage-only register file for `0xF42A0000..0xF42AFFFF`;
   - `+0x00A0` status, `+0x00A4` write-back clear, `+0x00A8` enable;
   - the sync interrupts `0xC6`/`0xC5` raised at the MTG `VPH_PNL`/`VPH_LINE` period the guest programs. The period register values are [U], so a fixed period would be an [A] to record.
   - This alone lets queued plane commands be applied by the real CP task.
2. **AIC plane ports `0xE9..0xF0`:**
   - GO (`+0x00` bit 0) is cleared only after the described read has been performed from guest memory (E9290 rule);
   - descriptor fields as in section 5.2;
   - no pixels are shown until a GO has been seen.
3. **Presentation:** later, only for a slot whose reader is fully decoded (slot 1, or type 1), after a run confirms the count semantics. The panel (slot 2) needs its type first.

## 10. Unknowns and next boundary

- [U] The panel's reader type `*(0x019CA308)` and, for types 0/2, the block that reads the panel YUV plane (DPLMON candidate [I]).
- [U] Port count/step semantics (`count0 = 2`, `count1 = 0x5F` for 640 x 480 OSD), `P+0x00` bits 1 and 3 exact meaning, the 24-bit `0xF42AE0x0` values (field-2 address [I]).
- [U] Scaler field semantics (`0xF42A6x00` blocks), `+0x0448` high field, `+0x0100`/`+0x0108` path bits, `+0x002C = 0x11`.
- [U] Hardware latching of VPH registers at frame sync; VPH status bits 0..3 and what event bits 16..19 drive (`FUN_00BAB8D8(0..3)`).
- [U] The `0x100`/`0x200` event sources' triggers (`0x00BC7294`, `0x00BC729E`, `0x0054F368`) and the MTG periods.
- [U] VFXMIX `0x76..0x78` interrupt meaning; whether VDF routes VFXMIX W0 to a VPH plane in playback.
- **Next boundary:**
  - static: the panel reader type writer (113 xrefs of `0x019CA308`, e.g. sites `0x0054354E`, `0x005453F6`, `0x005468A6`), and DPLMON programming (AIC indices `0xDD..0xE0`) from the type-0 path (`FUN_00BC7CAA`/`FUN_00BC7CEC` tables);
  - dynamic: M6 co-sim reaching the CP display path (first `UNMAPPED` on `0xF42A....`).

## 11. Commands

```text
python -m tools.research.knowledge_map query VPH
python -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query xref 0x906605a9
python -m tools.research.cp_image_index artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 query mmio --prefix 0xF42
python -m tools.research.cp_image_index ... query callers 0xbcc5d8   # event 0x48 setters
python -m tools.research.cp_image_index ... query callers 0xbcbb4c|0xbcbb42|0xbcbaf6|0xbc94ee|0xbc95ba|0xbc95be
python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr <A> --count N
#   A = 0x00bc7524, 0x00bc7370, 0x00bc72aa, 0x00bc7314, 0x00bc73d2, 0x00b93e0c, 0x00b93c7a, 0x00b93ec8, 0x00bc95b2, 0x00b9ffe0,
#       0x00bcc5d8, 0x0054f368, 0x00bc7270, 0x00546040, 0x00b9fdfe, 0x00ba9380, 0x00ba9332, 0x00bad064, 0x00b9b730, 0x00b9b702,
#       0x00b9b70e, 0x00b9b840, 0x00b9b812, 0x00b9b81e, 0x00bc75ec
# Ghidra HTTP (read-only): GET http://127.0.0.1:8091/get_functions?function=<A>&fields=decompiled_code,callers&program=/cpapp-b.bin
#   A = 0x00ba525a 0x00ba500e 0x00baac9c 0x00ba8770 0x00ba5d3a 0x00542f44 0x005430c4 0x00bcc2c2 0x005597a8 0x00bcc1c8 0x00bcc544
#       0x00ba5e14 0x00ba5f06 0x00ba73fe 0x00bbcdba 0x00bbce90 0x00ba45fa 0x00bbde96 0x00bc7d32 0x00bc7d48 0x00bbdfda 0x00bc807c
#       0x00bbdc40 0x00bc2112 0x00b45370 0x00b4557a 0x00b45814 0x00b44680 0x00b4499a 0x00b44ba6 0x00b4568c 0x00bbd47c 0x00bbd54c
#       0x00bc8b5e 0x00bcc12e 0x00bc8d28 0x00ba6b34 0x00ba7430 0x00bbf1a8 0x00bbf706 0x00bbf900 0x00bc0a98 0x00bc1b58 0x00bc7c26
#       0x00bc7c60 0x00bbf0e0 0x0054f828 0x00bcbaf6 0x00bcbb42 0x00bcbb4c 0x00bc94ee 0x00ba7a24 0x00ba7a42 0x001f6cbc 0x001f6acc
#       0x001f71fc 0x00ba6922 0x00bc7d4e 0x00bc7d7e 0x00546840 0x00ba6cea 0x00542f10 0x00542dc4 0x00b9a742 0x00545fb4 0x00546898
# Call-graph walks (Ghidra callees + refs >= 0xF0000000): roots 0x00bbcdba (d6), 0x00bbf900,0x00bc0a98 (d5), 0x00bcc2c2 (d3)
# Tables read from the image: AIC port table 0x010e3920 + 12*i for i = 0xD0..0xEF; INTID name array 0x00e8cb98 + 4*INTID;
#   INTNO entries (word0 0xFFFFFFE1) over the whole image; type table 0x011a5cf0 (4 x 0x24); VFXMIX state 0x011a18bc.
```

Repeatability: all facts re-derive from the commands above on the identified input. No run, no build, no test (no code changed).
