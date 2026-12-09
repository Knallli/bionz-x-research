# E9550 - ILCE-6700 CP static: INTID `0xFB` (the SYS_EVENT class-5 tick that both ADF readiness callbacks wait for) is the MTG "RECV" sync channel, not `INT_NO_ZPD_GENERAL`; its ISR is not register-free, its period is guest-programmed, and a derived opt-in contract can be written (start condition and boot mode still unknown)

Date: 2026-12-03. Static only: no emulator or QEMU run, no camera/USB/SD. Labels: **[O]** observed (bytes, tables, existing run logs), **[I]** inference (static decode), **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follow-up of E9519 section 7 (goal E9550); corrects parts of E9519 (section 1). No emulator, runner, cpmap or `docs/a6700-cp/` change.

**Superseded in part by:** E9625 section 0, item 3. The `INT_NO_ZPD_*` strings that this record refutes for INTID `0xFB` belong to INTIDs 5, 6 and 7 (a slot-indexed read). The INTID-indexed names apply: `0xF5` `O_V_SCK1_MONAB`, `0xF6` `O_V_SCK1_MONCD`, `0xF7` `O_V_SCK1_EXT`, `0xFB` `RECV`. The `RECV` identification and the contract of this record stand.

## 0. Verdict

| Question | Answer |
| --- | --- |
| Is INTID `0xFB` named `INT_NO_ZPD_GENERAL`? | **No (correction of E9519 [A]).** The name array `0x00E8CB98` is **INTID-indexed** (E9481/E9510 validation: `GPE0_INT0` at `0x7B`, `INT_JPEG0` at `0x8E`, `VPH` at `0xA0`, `FOPD_0` at `0x68`). `name[0xFB]` = pointer `0x00FD044E` = **`"RECV"`** (a tail-merged string inside `CAM_PERF_RECV` at `0x00FD0445`; 11 other entries use the same merge pattern, e.g. `CAM`, `CAM0`, `DST0_H`). E9519 aligned the array by **slot** (slot 7 -> name index 7). Index 7 is INTID 7 = `INT_NO_ZPD_GENERAL`, whose own INTNO slot is slot 60 (handler `0x00B4096D`); `INT_NO_ZPD_DETECT_END` / `_SCC_END` are INTIDs 5 / 6 (slots 58/59, handlers `0x00B40949` / `0x00B4095B`). The ZPD hypothesis of E9519 sections 0/5 is void. |
| What raises INTID `0xFB`? | **[I] the MTG (master timing generator) "RECV" sync channel**: the names `RECV`, `STMV`, `O_V_SCK1_MONAB/MONCD/EXT`, `REF_HD_X2`, `REF_24_X2` of INTIDs `0xFB`, `0xFD`, `0xF5..0xF7`, `0xCA`, `0xCD` are the sync channel names of the same MTG register set (`MTG_REG_SYN_RECV_PERIOD/WINDOW/HSMODE/HSPERIOD`, `MTG_REG_CDC_RECV_SEL/OFST`, `MTG_REG_SYN_STMV_*`, `MTG_REG_CDC_DPLMONAB/CD/EXT`, `REF_HD/REF_24`). The MTG register file is the CP "cp-pipe" page pair `0xF5410000` / `0xF5411000` (plain storage in the model, E9510). |
| Does the ISR read no register (E9519 [I])? | **Refuted.** The stub only does `movs r0,#5; b.w 0x1E396C`, but the notify routine **is** the ISR body and reads MTG state on every tick (section 3). All reads hit the already mapped plain-storage pages, so nothing stops the CP; but a constant-zero counter shows up as "missed ticks" statistics (section 3.3). The line itself has **no device ack** (section 2.3). |
| Period? | **[I] guest-programmed, not a firmware constant:** `RECV` period register `0xF5410A30` bits 21:0, enable bit 31, written by the video-timing manager from a 10-row table (section 4); values equal `27 MHz / frame rate` exactly (29.97 .. 11.988 Hz, i.e. 33.4 .. 83.4 ms); unit 27 MHz [I+A]. The mode row used at boot is **[U]**. |
| Is an evidence-backed contract possible now? | **Partly.** Derived from the firmware: line, period source and formula, enable bit, counter read-back, start preconditions (section 6). Not derivable yet: boot mode row, whether the RECV channel is programmed in the simulated boot, GIC trigger type. The only PROBE stand-in is a fixed period used when the guest never programs the register. |

## 1. Inputs and identities

| Item | Value |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` (as E9510); VA = file offset + `0x108000`; Ghidra = VA; program `cpapp-b.bin` on `ghidra-cp` (8091), read-only queries |
| Tools | scratch Python (raw word/halfword reads, Capstone Thumb2/ARM decode, movw/movt pair scan; not committed), `ghidra-cp get_functions` (decompile, callers), `a6700_disasm xrefs`, `knowledge_map query`, `cpmap_query intid:`/`page:` (read only), `ghidra-appfw search_strings` |
| Existing run data mined | `artifacts/a6700-boot/**/stderr.log` with `A6700GICDBG` lines: 252 files, e.g. `e9408-r1/cp/stderr.log`, `analysis/f25/a-dump40`, `analysis/run-idtcam-01` (older standalone CP boots, 405 GIC lines each, identical sets); `analysis/notes/e9519/cp_pc_gates.log`; `analysis/notes/f25/2026-12-01_mmio_trace_table.tsv` (catch-all only) |
| Model read | `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`: GICv2 dist `0xF13A1000`, input line = INTID - 32 (so INTID 251 = line 219), `cp-pipe` plain-storage region `0xF5410000`, size `0x2000` (line 4313), doorbell hold precedent line 2802 |
| Runs made | **none** |

## 2. INTID `0xFB`: table, registration, enable, trigger

### 2.1 Table row [O]

INTNO table `0x00E8B658` (stride `0x1C`, 195 slots), slot 7 at `0x00E8B71C`: words `{0xFFFFFFE1, 4, 8, 0xFB, 0, 0x006A7A43, 2}`. Same shape for slots 5/6 (INTIDs `0xF5`/`0xF6`, `4, 8`), slot 4 (`0xF7`, `1, 1`), slot 10 (`0xFD`, `2, 2`), slots 8/9 (`0xCD`/`0xCA`, `2, 2`). Handler stubs (Thumb): `0x6A7A30` -> notify(2) for `0xF5`, `0x6A7A36` -> 3 for `0xF6`, `0x6A7A3C` -> 4 for `0xF7`, `0x6A7A42` -> **5 for `0xFB`**, `0x6A7A48` -> 6 for `0xFD`, `0x6A7A4E` / `0x6A7A9A` -> class-7 path for `0xCA` / `0xCD` [O]. **Corrected names (INTID-indexed):** `0xF5` `O_V_SCK1_MONAB`, `0xF6` `O_V_SCK1_MONCD`, `0xF7` `O_V_SCK1_EXT`, `0xFB` `RECV`, `0xFD` `STMV`, `0xCA` `REF_HD_X2`, `0xCD` `REF_24_X2`. E9519 gave `INT_NO_ZPD_DETECT_END`, `_SCC_END`, `0xF7` unnamed, `_GENERAL` to `0xF5`, `0xF6`, `0xF7`?, `0xFB`; those names belong to INTIDs 5, 6, 7.

### 2.2 Enable [O + I]

`0x1E3258` (SYS_EVENT task 0x33) calls `0x6A78F0(0xFB)`, `(0xCA)`, `(0xCD)` at `0x1E32DC..0x1E32E8`. Decompile `0x6A78F0`: `clear pending (0x603184, GICD_ICPENDR +0x280)`, then `0x5D8C0C(id)` = range check + `ena_int` (`0x5E9ACC` -> `0x602E84`, which stores `1 << (id & 31)` at dist `+0x100 + (id >> 5) * 4` = GICD_ISENABLER; it requires a registered handler word) [I static]; on failure it logs error `0xE5`. **[O]** the old standalone CP boots record exactly these writes: in `e9408-r1/cp/stderr.log` line 289 `dist write off=11f val=8` (INTID 251 = byte `0x11F` bit 3), then line 291 `off=119 val=4` (`0xCA`), line 295 `off=119 val=20` (`0xCD`), in the order of the code. The 69 INTIDs enabled in those runs are the same in all of the 252 logs that have GIC debug lines. The line is therefore **enabled at SYS_EVENT task start** and only its source is missing.

### 2.3 Trigger type and acknowledge [O-neg, I, A]

- **[O-neg]** In all 252 logs the only ICFGR writes are words `0xC08` and `0xC0C` (INTIDs 32..63, value 0); no write to `0xC3C..0xC3F` (INTID 240..255) or any `0xC1x..0xC3x` word. The firmware therefore does **not** program the trigger type of INTID 251 in the observed boot; it stays at the GIC reset/model default (the QEMU `arm_gic` default for SPIs is **[U]**, not read here).
- **[A]** INTNO word 6 is `2` for 28 handlers (all pulse-like sync/GPIO/lens lines: `0xFB`, `0xFD`, `0xF5..0xF7`, `0xCA`, `0xCD`, VPH `0xC5/0xC6`, VFXMIX `0xEF..0xF1`, GPIO) and `0` for 165 block-style handlers whose ISR acks a status register (CAM/FOPD/IDT/IIF/GPE `0x7B` (the E9503 level-sensitive contract)/JPEG `0x8E`). The split matches GICD_ICFGR "edge = 0b10", i.e. the table would declare `0xFB` edge-triggered; the code that applies word 6 was not found (no code reference to the table base exists, raw word, movw/movt and Thumb literal scans all empty), so this stays **[A]**.
- **[I]** There is no acknowledge: the stub and notify routine never write a status register of the source, and the MTG interrupt-status registers `+0x400/+0x404/+0x408` (`MTG_REG_APB_INT_RAW_STATUS/MASK_STATUS/ENABLE`) are touched only by the debug-shell handlers `0xB6D9xx`-`0xB6DDxx` and the self-tests `0x5297F0`, `0x529AC8`, `0x52B42C` via the accessors `0xB7EA16/0xB7EA88/0xB7EAD0/0xB7EB02/0xB7EB14/0xB7EB46/0xB7EB58/0xB7EB8A` (callers exhaustively checked with xrefs; indirect callers are invisible, H24). A level line held until a clear would storm; the source must be a one-shot pulse (hardware auto-clears) and a model must be edge-like.

## 3. What the ISR reads (corrects E9519 "reads no register")

`0x1E396C(id)` runs in ISR context (`0x5E62B4` / `0x5E2088` / `0x5E21D8` mask and restore interrupts around it). id 5 -> class 5 (table `0x00D02B98` rows `{5,5},{7,7},{8,7},{0,0}..{6,6},{9,8}`), channel row `0x00D02AFC` `{7, key 5, 6}` -> channel index **7**. In the class-5 path (not the class-7 path) it reads, all on `cp-pipe` pages:

| Read | Address | Use [I static] |
| --- | --- | --- |
| channel-7 counter block (`0x52CE54(7)`) | `0xF54115B8` (halfword) and `0xF54115BC` (24-bit) | frame counter `cur`; compared with the previous tick: if `(prev + 1) & 0xFFFFFF != cur` the miss count `[0x016E74D4 + 4*class]` is incremented (statistics only; previous value initialised to -1 at `0x1E331C`, so the first tick is never a miss) |
| ref/sync enable bit `0xB7F510(0x1C)` | `0xF5410800` bit 28 | stored in the per-class record (`+8` halfword) |
| `0x52CD58(7, ..)` -> `0xB7E04A` | `0xF5410210` (`MTG_REG_CDC_RECV_SEL`, bits 3:0) and `0xF5410214` (`MTG_REG_CDC_RECV_OFST`, bits 21:0 and 31) | key selects the expected-period row of table `0x00D02BE8` (see 4.2); the offset is converted `x * 180 / 16 * 0x026D60DD >> 37` (about `x / 300.5`: 27 MHz to 90 kHz) into the record |
| `0xB7F196` | `0xF5410024` | two fields stored in the record |
| time stamp `0x5F976C` thunk `0xBD16E0` | a 64-bit system timer | jitter statistics (`0x6B04E6`, `0x6B082A`, `0x6B0682`) |

Gate byte `0x01A16D46` (E9519 / adf-readiness-chain "state gate") only selects log events `0x6A7EC4` in `0x1E3C50..0x1E3CE8`; every path joins at `0x1E3CE8` and reaches the allocation + send at `0x1E3D28..0x1E3D7E` [I static, disassembly]. With plain-storage zeros the ticks work, the counter reads 0 each time, and from the second tick on the miss statistic grows by 1 per tick. No stall, but a model that supplies an incrementing counter is cleaner.

## 4. Source and period

### 4.1 MTG registers [O bytes, I names]

All writers live in the video-timing manager (functions logged with string ids `0x670912`/`0x67101A`):

| Item | Value |
| --- | --- |
| Init chain | `0x671096` -> `0x67153C` -> `0x671B52` -> `0x671C5E` (table lookups `0x00CF42CC`, `0x00CF4330`, then `0xB7B8FE(idx)`, `0xB7B2EC`, `0xB7B412`, `0xB7B9B2`, `0xB7B380`, `0xB7B47E`, `0xB8476A`.., `0xB8485C(0/9/7/2/3, 1)` (enable blocks), `0xB7BB02`, sets `[0x01A684BE] = 1`) |
| RECV config writer | `0xB7B8FE(idx)` -> `0xB828B6(&tbl_E777C4[idx])`: `0xF5410A30[21:0] = period`, `0xF541080C` bit 24 = hsmode (`word1`), `0xF5410A34[21:0] = word2` (window, `2` in every row); `0xB8294E(&tbl_E7783C[idx])` (half-period / hs registers); `0xB82856(1)`: `0xF5410A30` bit 31 = 1 (**enable**), then `0xB7EE4A` if `[0x01A684BE] == 1` |
| Format change path | the manager task (`0x672E4E`, queue `0x90C00857`) subscribes to class 5 (`0x672E18`: `{1, 0x90C00857, 2, 5}` to `0x928C0786`) and waits for class-5 ticks (`0x6734D0`, blocking receive) to apply a new format at a frame boundary (`0x672FDE` -> `0x6731B6` / `0x1A1B28` for cases 6..9 with the same table family) |
| Debug names | `0xB75330..` (the debug handlers) print `MTG_REG_SYN_RECV_PERIOD` for `0xF5410A30`; `MTG_REG_SYN_ABB_PERIOD` is `0xF5410A18` (written by the `0xB822E0`/`0xB82340` family, a different channel) |

### 4.2 Period table [O bytes, I unit]

`tbl_E777C4[idx]` period word (value = clocks - 1) for idx 0..9: `0x000DBF23`, `0x00107ABF`, `0x00112A87`, `0x00112EEC`, `0x001B7E47`, `0x0020F57F`, `0x0022550F`, `0x00225DD9`, `0x000DBB9F`, `0x001B773F` = 900,900 / 1,080,000 / 1,125,000 / 1,126,125 / 1,801,800 / 2,160,000 / 2,250,000 / 2,252,250 / 900,000 / 1,800,000 clocks. At 27 MHz these are exactly 29.97, 25, 24, 23.976, 14.985, 12.5, 12, 11.988, 30 and 15 Hz (33.367, 40, 41.667, 41.708, 66.733, 80, 83.333, 83.417, 33.333, 66.667 ms) **[I]**: the unit is **[I+A] 27 MHz**: it follows from the exact ratios and from the firmware's own 27 MHz -> 90 kHz conversion constant (section 3). `tbl_E7783C[idx]` repeats the value in word 1. The format -> idx map (`0x00CF42CC`: formats 0..11 -> idx `{0,0,0,3,0,0,1,1,1,1,1,2}`; `0x00CF4330` second column) and the format used at boot are **[U]**.

Expected-period table read by the ISR (`0x00D02BE8`, 4-word rows `{k,k,k,us}`): 16,666 / 20,000 / 20,833 / 20,833 / 16,666 / 20,000 / 20,833 / 20,833 / 16,666 / 16,666 us for key 0..9, key = CDC_RECV_SEL read-back mapped by `0x00E779A4/A8` [I]. The AUDIOIP readiness threshold `counter * 0x512F6C() >= 0xA0` uses `0x10` or `0x14` (table `0x00512FAC` `{0x10, 0x14, 0x14, 0x14}`, index from `0x6A7AE8(5,..)`, default `0x10`) = 16 or 20 [A: ms per tick]; the log text is `ABB SYSND InitComp cnt:%d`. These 16/20 ms values equal the expected-period table (16.666 / 20.0 ms) but are **1/2 or 1/4** of the RECV period table; which of the two the tick actually has is **[U]** (a firmware that counts 16 ms units per tick would be 2x off at idx 0 if the RECV period is 33.4 ms). Either way 8..10 ticks make AUDIOIP ready (0.13 .. 0.33 s guest).

## 5. Other consumers of class 5 (rate and meaning) [I static]

| Consumer | Site | Use |
| --- | --- | --- |
| ADF | `0x669C8C`: `{1, 0x9058003F, 1, 5}` | tick handler `0x666990` (E9519) |
| video-timing manager | `0x672E18`: `{1, 0x90C00857, 2, 5}`; wait loop `0x672E4E` | format change applied after the tick; `0x6730DC` finishes (`FUN_00672f6a` returns `(target frame count + 0xFFFFFF) & 0xFFFFFF`: the tick message carries the 24-bit frame counter) |
| VDF / other | `0x6B1292`, `0x6C51E8`, `0x6C6520` | subscriptions with `0x928C0786` (same class 5) |

So class 5 is the **system frame tick of the MTG RECV channel**; the same hardware also feeds classes 2/3/4/6 (`0xF5/0xF6/0xF7/0xFD`) and the class-7 path (`0xCA`/`0xCD`, `REF_HD_X2`, `REF_24_X2`). The AUDIOIP and AVIO chains are just frame-paced software.

## 6. Contract proposal for INTID `0xFB`

| Element | Proposal | Class | Evidence |
| --- | --- | --- | --- |
| INTID / line | CP INTID 251 = GIC input line 219 (INTID - 32), INTNO slot 7, handler stub `0x6A7A43` | **[O]** | table row `0x00E8B71C`; model line = INTID - 32 (`sony-a6700-cp.c`) |
| Name | `RECV` (MTG RECV sync); **not** `INT_NO_ZPD_GENERAL` | **[O]** name pointer, **[I]** channel meaning | section 0, 2.1 |
| Source block | MTG RECV channel inside cp-pipe `0xF5410000`/`0xF5411000` | **[I]** | register names, writers `0xB828B6/0xB82856`, readers in the ISR |
| Enable (firmware side) | GICD_ISENABLER write at SYS_EVENT task start (`0x1E32DC`), preceded by ICPENDR clear | **[O]** (old runs, `off=11f val=8`), **[I]** code | section 2.2 |
| Source enable (hardware side) | `0xF5410A30` bit 31 (set by `0xB82856(1)` at the end of the format apply `0xB7B8FE`) | **[I]** | `0xB82856`, `0xB7B8FE`; actually written in a simulated boot **[U]** |
| Period | `((reg(0xF5410A30) & 0x3FFFFF) + 1)` clocks of 27 MHz, re-read at every start/restart; zero or disabled = no ticks | **[I]** formula, **[A]** 27 MHz | section 4 |
| Boot period | one of 10 rows (33.4 .. 83.4 ms) or `16.7/20/20.8 ms`; which is **[U]** | **[U]** | section 4.2 |
| Trigger | one-shot pulse (hold the input high for a short fixed time, 1 ms precedent `sony-a6700-cp.c:2802`, then low); no acknowledge register | **[I]** no ack, **[A]** edge, hold width | section 2.3 |
| ICFGR | not programmed by firmware; GIC default **[U]** | **[O-neg]** | section 2.3 |
| Counter | `0xF54115BC[23:0]` += 1 per tick (continuity check), `0xF54115B8` halfword free | **[I]** | section 3 |
| Readbacks | `0xF5410210/214/800/24`: plain storage content, as written by the guest | **[I]** | section 3 |
| First tick | not before: task 0x33 started (INTID enabled), the manager/ADF subscriptions made (the message is dropped otherwise: no subscriber, `0x1E3494` op 0 loops over an empty table), `0xF5410A30` bit 31 set | **[I]** | `0x1E3494`, section 4.1 |
| PROBE stand-in | if `0xF5410A30` is never programmed in the simulated boot: fixed period (default 33.367 ms = row 0, or 16.667 ms), labelled PROBE, recorded in the run; must not be reported as a device model | **[A]** | needed only if gate shows no write |
| Consequence | AUDIOIP ready after 8..10 ticks, AVIO after 13 ticks (section 7), so ADF mode 2 after 13 ticks (0.22 .. 1.1 s guest at 16.7 .. 83.4 ms) | **[I]** | E9519 + section 7 |

## 7. Remaining AVIO unknowns (item 5) [I static, no run]

| Item | Result |
| --- | --- |
| Guard `0x6F7272(obj)` (`0x216860`) | returns 1 iff the halfword `[[obj+8] + 0x2C]` is 0 **and** the halfword `[[obj+4] + 0x40]` is 0 (helpers `0x6F71A8`, `0x6F6DFC`): RAM error/busy flags of the Glee shadow objects, no MMIO. Zero-initialised RAM passes. Not passing only after a firmware error write. |
| Step function `0x2170B4(step)` | steps `0, 3..0xC`: no-op, return 0. Step 1 ("Glee power init"): about 250 RAM-shadow setter calls (`0x6F8xxx`..`0x7020xx` pairs), `0x6F847A()` selects a branch, **returns 0 unconditionally** (variable set before the last calls). Step 2: three calls (`0x6FB6C8(0)`, `0x6FC078(1)`, `0x6FBF04(1)`), returns 0. Any other step: returns 1 and logs `[AVIO] glee_drv_init`. A Thumb movw/movt scan of `0x6F6000..0x702000` and `0x214000..0x218000` finds no `0xF0..0xF7` constant (indirect accesses invisible). So the 13 records complete with status 0 in 13 consumer ticks. `0x2169DC` sets `[0x01A16F03] = 1` when the record byte is 1. |
| Query code `0xB` (`0x214748` -> jump table entry 11 at `0x214986`) | calls `0x21DF40(inner[+0x14], out, mode)` with `mode = 9 if [0x01A16F2C] != 0 else 8`; the answer is a capability array: words 0..7 default 1; mode 8 clears words 2, 4, 5, 7; mode 9 clears words 2 and 7; return 0. Word 0 stays 1, so `0x666A24` stores `(word0 == 0) = 0` as AUDIOIP flag `[obj+4]` -> the **8..10 tick counter path** (not the 1-tick path). `[0x01A16F2C]` is a RAM shadow byte. |
| Backup item `0x5E028A` | value domain unchanged from E9519 (`0x20`, `0x60`, `0x202`, `0x240`, `0x242`, `0x302`, `0x602`; anything else, including a failed read, selects the `0x20` object). The ILCE-6700 value stays **[U]**: nothing in the image, the strings or the repository ties a value to a body. The selection decides which object `0x21B164` returns, but the decoded callbacks, the guard and the step function above contain no MMIO or Backup read, so **no ready-state difference is expected between the seven objects for the ADF tick path** [I static, 0x20 object only decoded]. |

## 8. AP side and run data

- **[I]** No AP -> CP path to INTID 251: the only AP/CP interrupt lines in the model are the link bells (INTIDs 289/290) and the PCIe DMAC (403); `0x6031F4` (GICD_ISPENDR set) has exactly one caller (`0x5FE62C`, generic, argument unresolved) and no SGI sender was found [H24 caveat]. `ghidra-appfw search_strings "(?i)vsync|frame.?sync|recv_tick"` on `appFw.so`: 0 matches [O-neg, appFw only, kernel not searched]. The AP therefore has no equivalent periodic event tied to this tick by code; its UART shows only the stalled init_hdmi (E9518/E9519, AP log empty after the rung).
- **[O-neg]** The older run data can say nothing about MTG programming: `cp-pipe` is a mapped plain-storage window, so neither `UNMAPPED` lines nor the catch-all trace (`f25` table: 0 rows for `F541....`) record its accesses; E9518/E9519 gate lists contain no address in `0x67xxxx`/`0xB7B8FE`/`0xB828B6`. Whether `0x671C5E` ran in the simulated boot is **[U]**. The only run evidence is the GIC enable (section 2.2).

## 9. Limits

- Names of INTID-indexed entries beyond the checked ones were not all verified; the INTID 5/6/7 INTNO rows were read directly.
- The consumer of the INTNO table (which applies word 6 and the handler pointer) was not found; trigger type is **[A]** at best.
- MTG channel assignment of `0xF5`, `0xF6`, `0xF7`, `0xFD`, `0xCA`, `0xCD` rests on names only [I].
- The unit 27 MHz and the 16/20 ms relation are **[I+A]**; the RECV period table and the expected-period table differ by 2x/4x (section 4.2).
- Static decode of about 250 AVIO setter functions was not done; only the movt scan.
- `docs/a6700-cp/cp-map/contracts/adf-readiness-chain.md` (not edited, owned by another agent) repeats the `INT_NO_ZPD_GENERAL` name and the "reads no device register" statement; its section 1 needs the corrections of this record.

## 10. Next boundary

1. **One run from rung `e9518-e28500`** with an opt-in model (section 6) and these gates: `0x671C5E`, `0xB7B8FE`, `0xB828B6` (record `r0`, the table row address, to read the idx/period), `0xB82856` (`r0`), `0x1E3258`, `0x1E3494` (op word), `0x1E396C`, `0x1E3D7E` (send), `0x669D1A`, `0x666990`, `0xB5106A`, `0x512F18` + `0x512F1C` (counter/period product), `0xB52DCA`, `0x21463C`, `0x216848`, `0x2169DC`, `0x2170B4` (return in `r0` at the return site), `0x6F7272` (return), `0x66694C`, `0x6669C8`, `0x193AA4`, `0x193B94`, `0x672E4E`, `0x672FDE`, plus the E9518 HDMI-parked gates (`0x666E40`, `0x19457C`).
2. Parameters: `cp-mtg-recv-tick=on` (default off); period source = the guest value in `0xF5410A30`; PROBE `period-ns` fallback only if the first gate shows no write; hold 1 ms; counter at `0xF54115BC` incremented per pulse.
3. Pass: ADF mode becomes 2 (`0x193AA4`), the parked `0x0304` HDMI message drains (`0x19457C`, `0x194674`); fail: the first gate with 0 hits names the next unknown.

## 11. Files

`docs/evidence/9550-...md`, `docs/map/sources/qemu-a6700.toml` (E9550 in `records`, claims C8837..C8845; C8830, C8835 superseded by C8837, C8836 by C8844). No other file changed.
