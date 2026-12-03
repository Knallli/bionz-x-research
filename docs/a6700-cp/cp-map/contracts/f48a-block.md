# Pages 0xF48A0000..0xF48AC000 (F48A block): register map and accessor contract

Static-analysis round, workers `c4h-stor` and `retry-stor-vph` (R4 retry after verifier v13). Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, VA = file offset + `0x108000`, ARM/Thumb mixed.
Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown; **[A]** assumption a model must record.
Scope: pages `f48a0000`, `f48a1000`, `f48a2000`, `f48a3000`, `f48a4000`, `f48aa000`, `f48ab000`, `f48ac000`. Registers `0xF48A3010`..`0xF48A305C` (20 registers) belong to a second worker and are **not** decoded here. Page `0xF48A8000` is not in the census and is not covered.

Accessor rule used in this document: an accessor is the `ldr` or `str` instruction that reads or writes the register. For a read-modify-write (RMW) the accessor is the `str` that stores the merged value. `bfi`, `and`, `orr` and `movw` addresses are not accessors.

## (a) Identity and evidence

- **[O]** Census (`cpmap_query page:0xf48a0000` and siblings): 175 registers across the eight pages; 20 of them (`0xF48A3010`..`0xF48A305C`) are excluded by scope; 155 are in this worker's scope. Accessor functions for this block are in the 0xB46xxx..0xB50xxx and 0x0051xxxx ranges.
- **[O]** Driver: `0xB4E308` calls the accessor family of this block (`0xB46C54`, `0xB46C48`, `0xB46C60`, `0xB46C24`, `0xB46C30`, `0xB46C3C`, `0xB46C84`, `0xB46C6C`, `0xB46C78`, `0xB47928`, `0xB47A26`, `0xB47A86`, `0xB46DBC`, `0xB46F10`, `0xB46FD4`, `0xB46CB4`, `0xB46D42`, `0xB4705C`, `0xB4704A`, `0xB4706A`, `0xB46C9C`, `0xB46C90`). Driver call order is not fully reconstructed.
- **[O]** Census polls: two entries, both **false positives** (see (e)). No real hardware wait was found in this block.
- **[O]** Interrupt IDs and task footprints for these pages are empty in `cpmap.sqlite`.
- **Contradiction, recorded:** the research map labels this block an "HS block / stream-link". The F48A register evidence here does not support that label. E9510 is not a register-map source for this block; the R4 retry withdrew the earlier E9510 citations for the page maps, and no page or register below cites E9510. Stream-link instances in QEMU are at different addresses.
- **Contradiction, recorded:** the research map attributes the init path to `0xB46A82`. No direct F48A literal was found in `0xB46A82`; its callees `0xB46562` and `0x50F488` were not checked. The claim stays **unverified**.
- **Census constant mismatch:** `0xF48A2098` holds `0x80 - arg` (computed) on one path and `0x80` on another, so it is not a constant register. Recorded as computed.
- Evidence: `artifacts/analysis/cpmap/scratch-c4h-stor/all_fns.txt` (Capstone dump of 148 census functions plus tail), `dr_range.py`, `check_va.py`, generator `build_worker.py`, worker file `artifacts/analysis/cpmap/workers/r4/c4h-stor.json`. R4 retry: `artifacts/analysis/cpmap/workers/r4/retry-stor-vph.json` and the disassembly windows under `artifacts/analysis/cpmap/workers/r4/retry-scratch/`.

## (b) Model status

- **[O]** `sony-a6700-cp.c` `cp_create_regs`: `cp-hs` covers `0xF4800000`, size `0x10000` (ends `0xF480FFFF`). Pages `0xF48A....` fall outside it.
- **[O]** First touch of any F48A address falls to `cp.unmapped`, which is fail-closed.
- **[I]** Any model needs an explicit opt-in region. Register behavior beyond storage is not established (see (c)).

## (c) Register table by page

Notation: `W` written, `R` read, `RMW` read-modify-write. Accessor VAs are the `ldr` or `str` sites. Unlisted offsets in this page are in the census but not decoded (see (h)).

### Page F48A0000 (config, enable and bit fields)

| Register | Access | Meaning | Accessors |
|---|---|---|---|
| `F48A0000` | W | Word from arg (`movs r1,#0` / `movt` at `0xB47028`) | `0xB4702E` |
| `F48A0004` | W | Word from arg | `0xB47038` |
| `F48A0008` | W | Word from arg0 | `0xB47042` |
| `F48A000C` | W | Word from arg1 | `0xB47044` |
| `F48A0010` | W | Word from arg2 | `0xB47046` |
| `F48A0400` | W/R | 32-bit word = arg&1 (W); bit0 read (R) | `0xB46D88` (W), `0xB46D94` (R) |
| `F48A0410` | R | bit16 and bit24 tested | `0xB46DA4`, `0xB46DB4` |
| `F48A0800` | W | constant 1 (enable/start-type, [I]) | `0xB47074` |
| `F48A0810` | W | constant 1 (enable, [I]) | `0xB47066` |
| `F48A0814` | RMW | bits25:16 = arg[9:0] (`bfi` at `0xB47054`) | `0xB47058` |
| `F48A0C00` | W | bit0 = constant 1 | `0xB47932` (a second writer at `0xB505A6` was not re-verified in R4) |
| `F48A0C10` | RMW | bits1:0, bits26:16, bit8 from arg | `0xB47944`, `0xB47956`, `0xB47968` |
| `F48A0C14` | RMW | same field shape as C10 | `0xB4797A`, `0xB4798C`, `0xB4799E` |
| `F48A0C20` | W/R | Word from arg (W); read (R) | `0xB479AA` (W), `0xB479C2` (R) |
| `F48A0C24` | W | Word from arg | `0xB479B6` |
| `F48A0C30` | W | Word from arg | `0xB479CE` |
| `F48A0C34` | W | Word from arg | `0xB479DA` |
| `F48A0C38` | W | Word from arg | `0xB479E6` |
| `F48A0C3C` | W | Word from arg | `0xB479F2` |
| `F48A0C40` | W | Word from arg | `0xB479FE` |
| `F48A0C44` | W | Word from arg | `0xB47A0A` |
| `F48A0C48` | W | Word from arg | `0xB47A16` |
| `F48A0C4C` | W | Word from arg | `0xB47A22` |
| `F48A0C50` | W/R/RMW | Word from arg (W, `0xB47A2E`); read (`0xB47A52`); bits3:0 from arg (`0xB505C4`, not re-verified in R4) | `0xB47A2E`, `0xB47A52` |
| `F48A0C54` | W | Word from arg | `0xB47A3A` |
| `F48A0C58` | W | Word from arg | `0xB47A46` |

### Page F48A1000 (window-translated addresses, enables)

| Register | Access | Meaning | Accessors |
|---|---|---|---|
| `F48A1C00` | W | 32-bit str of a window-translated device address from a 32-bit input, table `0xCD0860` [I]; table path clears bits31:30 (`bic` at `0x513256`), fallback path (`bl 0x1531A0`) stores 0 | `0x0051325E` (in `0x005131F8`) |
| `F48A1C04` | W | Word from arg, full 32-bit, not masked (old value spilled and not merged) | `0xB503DC` |
| `F48A1C08` | RMW | bit0 from arg (`bfi` at `0xB50420`); value mirrored to CP RAM `0x019C0A48` (store `0xB50434`), then DSB (`0xB50436`) | `0xB50428` (RMW), `0xB50434` (mirror) |
| `F48A1C0C` | W | Window-translated address (as C00) | `0x005132F2` (in `0x0051328C`) |
| `F48A1C14` | R | Read by `ldr` at `0x005133C8` (in `0x005133AC`); value masked to 29:0 (`bic` at `0x005133CE`), re-translated through the window table; no writer in census | `0x005133C8` |
| `F48A1C18` | W | Window-translated address (as C00) | `0x00513386` (in `0x00513320`) |
| `F48A1C1C` | R | bits1:0 read (`and #3` after the load) | `0xB505DC` |
| `F48A1C2C` | RMW | bit0 from arg; mirrored to CP RAM (store `0xB50406`) | `0xB503FA` (RMW), `0xB50406` (mirror) |
| `F48A1C30` | RMW | bits7:0 from arg | `0xB50456` |
| `F48A1C34` | R | bits2:0 read (`and #7` after the load) | `0xB505F4` |
| `F48A1C60` | RMW | bit0 (`0xB50474`) and bit16 (`0xB50492`) from arg; bit16 mirrored to CP RAM (`0xB5049E`), then DSB (`0xB504A0`) | `0xB50474`, `0xB50492` |

### Page F48A2000 (packed configuration, tables, start sequence)

| Register | Access | Meaning | Accessors |
|---|---|---|---|
| `F48A2008` | W | Word from arg (store through base `0xF48A2374` minus `0x36C`) | `0xB4772A` |
| `F48A2020` | W | Packed word from descriptor (`0xB470CE`), byte-lane replicated (`0xB4720C`), arg field (`0xB47246`) | `0xB470CE`, `0xB4720C`, `0xB47246` |
| `F48A2024` | W | Same family as 2020 | `0xB470DE`, `0xB47214`, `0xB4724A` |
| `F48A2028` | W | Same family as 2020 (2028 path conditional) | `0xB47104`, `0xB47232`, `0xB4724E` |
| `F48A202C` | W | Same family as 2020 (conditional) | `0xB47114`, `0xB47236`, `0xB47252` |
| `F48A2060` | W/R | Word written by loop `0x0050FEBC` (`0x0050FFA6`); read by `0xB478B6` as class selector [I] | `0x0050FFA6`, `0xB478EE` |
| `F48A2098` | W | `0x80 - arg` in `0xB471DC`; `0x80` conditional in `0x0050FFE0` (computed, not constant) | `0xB471DC`, `0x0050FFE0` |
| `F48A209C` | W | arg (`0xB471DE`); 0 conditional (`0x0050FFE6`) | `0xB471DE`, `0x0050FFE6` |
| `F48A21D4` | W | Computed scale word [I] | `0x005104CE` |
| `F48A21F4` | W | Computed scale word [I] | `0x005104E0` |
| `F48A21F8` | W | Computed scale word [I] | `0x005104EE` |
| `F48A2224` | W | Computed scale word [I] | `0x005104FC` |
| `F48A227C` | W | Computed scale word [I] | `0x00510530` |
| `F48A22C4` | W/R | Six-word table copied from CP ROM `0xE6CB68` by the loop at `0xB47186` (store `0xB47192`, `str.w r2,[r3,#0x2A4]`); `0x0051048C` reads and rewrites 22C4..22CC in a bounded loop, **not** a wait | `0xB47192`, `0x00510836`, `0x00510866` |
| `F48A22CC` | W | Computed (mode-gated) in `0x005109CC` [I] | `0x00510AEE` |
| `F48A22D0` | W | Rewritten by `0x0051048C` loop | `0x00510862` |
| `F48A22D8` | W | Written in `0x005109CC`; rewritten by the loop | `0x00510AEA` |
| `F48A22DC` | W | Pair A entry 0 (arg==0) | **not in census row**; see (h) |
| `F48A22E0` | W | Pair A entry 1 (arg==0) | **not in census row**; see (h) |
| `F48A22E4` | W | Pair A entry 2 (arg==0) | **not in census row**; see (h) |
| `F48A22EC` | W | Pair B entry 0 (arg!=0) | **not in census row**; see (h) |
| `F48A22F0` | W | Pair B entry 1 (arg!=0) | `0x00B47828`, `0x00510E3E` |
| `F48A22F4` | W | Pair B entry 2 | **not in census row**; see (h) |
| `F48A233C` | W | arg (`0xB471CA`); second store `str.w r0,[ip,#0x31C]` at `0xB4717C` (the `0x80` value of r0 there is from the earlier note, not re-verified in R4) | `0xB471CA`, `0xB4717C` |
| `F48A2360` | W | Channel-table word: 8 (arg==0) or `0x14` (arg!=0) | `0xB47874` |
| `F48A2364` | W | Channel-table word: 9 or `0x14` | `0xB4787E` |
| `F48A2368` | W | Channel-table word: `0xA` or `0x14` | `0xB47888` |
| `F48A236C` | W | Channel-table word: `0xB` or `0x14` | `0xB47892` |
| `F48A2370` | W | Channel-table word: `0xC` or `0x14` | `0xB4789E` |
| `F48A2374` | W | `0x15` (`0xB4770C`); 2 or 8 (`0xB47856`) [I] | `0xB4770C`, `0xB47856` |
| `F48A2378` | W | `0x16`; 3 or 9 [I] | `0xB47710`, `0xB47862` |
| `F48A237C` | W | `0x17`; `0x14` [I] | `0xB47714`, `0xB47868` |
| `F48A2380` | W | `0x18`; `0x14` [I] | `0xB47718`, `0xB4786A` |
| `F48A2384` | W | `0x19`; `0x14` [I] | `0xB4771C`, `0xB4786C` |
| `F48A2388` | W | `0x1A`; `0x14` [I] | `0xB47720`, `0xB4786E` |
| `F48A238C` | W | `0x15`/`0x0E`/`0x17` class-dependent (`0xB47738`, `0xB47782`, `0xB47794`) | as listed |
| `F48A2390` | W | `0x16`/`0x0F`/`0x18` class-dependent (`0xB4773C`, `0xB47796`) | as listed |
| `F48A2394` | W | constant `0x14` | `0xB478A6` |
| `F48A2398` | W | constant `0x14` | `0xB478A8` |
| `F48A239C` | W | constant `0x15` (`str r0,[r1,#0x3C]`) | `0xB478AA` |
| `F48A23A0` | W | constant `0x16` | `0xB478AC` |
| `F48A23A4` | W | constant `0x14` | `0xB478AE` |
| `F48A23A8` | W | constant `0x14` | `0xB478B0` |
| `F48A23AC` | W | constant `0x14` (`str r2,[r1,#0x4C]`) | `0xB478B2` |
| `F48A23C0` | R | Copied out with 23C4..23D0 by `0xB476CC` into a u16 array (bounded copy) | `0xB476DA` |
| `F48A23E0` | W | `*arg`: the 32-bit word loaded from the argument pointer (`ldr r0,[r0]` at `0xB47256`), not arg itself | `0xB47260` |
| `F48A2400` | RMW | bit0 set after programming (start-type, [I]) | `0xB47AB4` |
| `F48A2404` | RMW | bit8 cleared (`0xB47A94`) then set (`0xB47ABC`): **start doorbell [I]** | `0xB47A94`, `0xB47ABC` |
| `F48A2408` | W | constant `0x00020001` | `0xB47A9C` |
| `F48A2440` | W | constant `0x09000002` | `0xB47AA4` |
| `F48A2444` | W | constant `0xF30C000C`; shape not explained [U] | `0xB47AAC` |
| `F48A2C00` | W/RMW | bit0 (`0xB46F70`) and bit1 (`0xB46F82`) from arg; word (`0xB46F8E`); bit4 from arg bit0 (`0xB46FE2`, and a second RMW store at `0xB500B4`) | `0xB46F70`, `0xB46F82`, `0xB46F8E`, `0xB46FE2`, `0xB500B4` |
| `F48A2C04` | RMW | Packed from 5 descriptor bytes: bits1:0 <- b0, bits5:4 <- b1, bit8 <- b2, bit9 <- b3, bit12 <- b4. The old word is loaded at `0xB46F1E` (`ldr.w r2,[ip]`), the mask `0x1333` is cleared (`bics` at `0xB46F3E`), fields are merged, and the result is stored at `0xB46F5C`. Other bits are kept. | `0xB46F5C` |
| `F48A2C10` | W/RMW | bits0,1,2 from arg (`0xB46FA0`, `0xB46FB2`, `0xB46FC4`); word (`0xB46FD0`) | `0xB46FA0`, `0xB46FB2`, `0xB46FC4`, `0xB46FD0` |
| `F48A2C14` | W/RMW | bits0,1,2 from arg (`0xB46FF4`, `0xB47006`, `0xB47018`); word (`0xB47024`) | `0xB46FF4`, `0xB47006`, `0xB47018`, `0xB47024` |

### Page F48A3000 (descriptor copy, 14-bit fields, flags)

| Register | Access | Meaning | Accessors |
|---|---|---|---|
| `F48A3000` | W | Zero-extended byte `*(P+0x2A)`, where `P = ldr [0x019BFE28]` (`ldr.w r0,[ip]` at `0xB46D28`, `ldrb.w r0,[r0,#0x2A]` at `0xB46D2C`) [O] | `0xB46D30` |
| `F48A3004` | W | constant 1 (`0xB46D5A`) and constant 0 (`0xB46D68`) | `0xB46D5A`, `0xB46D68` |
| `F48A3008` | W | constant 0 (`0xB46D3E`) and constant 1 (`0xB46D4C`) | `0xB46D3E`, `0xB46D4C` |
| `F48A300C` | W | Zero-extended halfword from descriptor +0x00 (`ldrh r1,[r0]` at `0xB46CD2`) | `0xB46CD4` |
| `F48A3400` | W/R | 32-bit str (`0xB50580`). Low 15 bits come from the stack halfword (bit 15 = 0, `bfc` at `0xB50572`); upper 16 bits come from the stack word, not established in this window. Mirrored to CP RAM `0x019C0A48` (store `0xB5058C`), then DSB; readback `ldr` at `0xB50582`. | `0xB50580`, `0xB5058C`, `0xB50582` |
| `F48A3800`..`F48A383C` | W/RMW | bits13:0 from arg, bits31:14 kept (old word spilled and reloaded through the stack); one setter per register, 16 registers, stride 4 | `0xB50202` (3800), `0xB50220` (3804), `0xB5023E` (3808), `0xB5025C` (380C), `0xB5027A` (3810), `0xB50298` (3814), `0xB502B6` (3818), `0xB502D4` (381C), `0xB502F2` (3820), `0xB50310` (3824), `0xB5032E` (3828), `0xB5034C` (382C), `0xB5036A` (3830), `0xB50388` (3834), `0xB503A6` (3838), `0xB503C4` (383C) |
| `F48A3900` | W | bit0 from arg (RMW store `0xB500D2`); bit8 from arg (store not re-verified in R4) | `0xB500D2` |
| `F48A3904` | W/RMW | bit0, bit4, bit20, bits14:12, bit24 from arg (not re-verified in R4) | `0xB50106`, `0xB50124`, `0xB50142`, `0xB50160`, `0xB50196` |
| `F48A3908` | W/R | bit0 from arg (`0xB501B4`), mirrored to CP RAM, then DSB; bit0 read (`0xB501E2`) (not re-verified in R4) | as listed |
| `F48A3C00`..`F48A3C28` | W | Word from arg (`str r0,[r1]`) in `0xB46C24..0xB46C84`: `0xB46C2C`, `0xB46C38`, `0xB46C44`, `0xB46C50`, `0xB46C5C`, `0xB46C68`, `0xB46C74`, `0xB46C80`, `0xB46C8C`; flag bit set in `0xB46BEA` | see (c) flag table |
| `F48A3C0C` | RMW | bit0 from arg (RMW store `0xB5004E`) | `0xB5004E` |
| `F48A3C14` | W/RMW | Word from arg (`0xB46C5C`); bit0 from arg (RMW store `0xB5008A`) | `0xB46C5C`, `0xB5008A` |
| `F48A3C20` | RMW | bit0 from arg (RMW store `0xB5006C`) | `0xB5006C` |

Flag words written by `0xB46BEA` (0/1, from arg bits 0,1,2,4,5,6,8,9): `F48A3C00`, `3C04`, `3C08`, `3C10`, `3C14`, `3C1C`, `3C24`, `3C28`.

### Page F48A4000, F48AA000, F48AB000, F48AC000

| Register | Access | Meaning | Accessors |
|---|---|---|---|
| `F48A4800` | W | arg & 3, as a 32-bit str (`and r0,r0,#3` at `0xB46DC0`); bits31:2 written 0 | `0xB46DCA` |
| `F48AA000` | W | Word from arg | `0xB46EF4` |
| `F48AA004` | W | Word from arg | `0xB46F00` |
| `F48AA008` | W | Word from arg | `0xB46F0C` |
| `F48AA020` | W | Word; `0xB46EC8` loop copies 11 words `F48AA020..F48AA048` from the CP-image table row `0xE6C8EC + arg*0x2C` (`mla r0` at `0xB46ED2`; load `ldr.w r3,[r0,r1]`; store `str r3,[r1,r2]` at `0xB46EE2`) | `0xB46EE2` |
| `F48AA100` | W | Word from arg | `0xB46E34` |
| `F48AA114` | RMW | bit0 (`0xB46E46`) and bit1 (`0xB46E58`) from arg | `0xB46E46`, `0xB46E58` |
| `F48AA118` | RMW | bit0 (`0xB46E6A`) and bit1 (`0xB46E7C`) from arg | `0xB46E6A`, `0xB46E7C` |
| `F48AA124` | RMW | bit0 (`0xB46E8E`) and bit1 (`0xB46EA0`) from arg | `0xB46E8E`, `0xB46EA0` |
| `F48AA128` | RMW | bit0 (`0xB46EB2`) and bit1 (`0xB46EC4`) from arg | `0xB46EB2`, `0xB46EC4` |
| `F48ABC00` | W | constant 0 (`str r2,[r1,r0]` at `0xB46DD0`, address `F48A4800 + 0x7400`) | `0xB46DD0` |
| `F48ABE00` | W | Word from arg | `0xB46C98` |
| `F48ABE04` | W | Word from arg | `0xB46CA4` |
| `F48ABE14` | R | Read | `0xB46CB0` |
| `F48AC008` | W | Word from arg | `0xB47A5E` |
| `F48AC00C` | W | Word from arg | `0xB47A6A` |
| `F48AC018` | W | Word from arg | `0xB47A76` |
| `F48AC01C` | W | Word from arg | `0xB47A82` |

## (d) Access sequences

- **[O]** Driver `0xB4E308` is the entry for configuration writes in this block. Its call list is in (a). Order of calls within the driver is not fully reconstructed, so no sequence is claimed here beyond the start sequence below.
- **[O] Start sequence `0xB47A86`:** `F48A2400` bit0 set (RMW); `F48A2404` bit8 cleared then set (doorbell); `F48A2408` = `0x00020001`; `F48A2440` = `0x09000002`; `F48A2444` = `0xF30C000C`. This is the only ordered sequence found.
- **[O] Descriptor copy `0xB46CB4`:** the argument is stored at CP RAM `0x019BFE24` (`str r0,[r3]`, `0xB46CCC`) and reloaded at `0xB46D16` for the `+0x22..+0x28` copies. The byte source pointer `P` is loaded from `0x019BFE28` (`0xB46D28`). The copy writes halfwords to `F48A300C..F48A305C` (`0xB46CD4..0xB46D26`) and the byte to `F48A3000` (`0xB46D30`). Writes to `F48A3010..305C` belong to the second worker and are out of scope.
- **[O] Window translation** (`0x005131F8`, `0x0051328C`, `0x00513320`, `0x005133AC`): 32-bit input translated through table `0xCD0860` (four windows of 0x20 bytes) into `F48A1C00` (`0x51325E`), `F48A1C0C` (`0x5132F2`) and `F48A1C18` (`0x513386`); `F48A1C14` is read back (`0x5133C8`) and re-translated. The table is in CP RAM and is the only dependency.
- **Reach unknown:** runtime callers of `0xB4E308` are not identified. No claim is made about boot order or whether the driver runs at all.

## (e) Polls

- **[O] No real hardware poll in this block.**
- **False positive 1:** `0x0051048C` at `0x00510836`: a table read of `F48A22C4`, bounded loop (cmp `#3`), not a wait.
- **False positive 2:** `0xB476CC` at `0xB476DA`: bounded 5-word copy from `F48A23C0`..`F48A23D0` into a u16 array, not a wait.
- **Negative-claim scope:** only the 148 census functions plus the 0x510xxx tail were disassembled. Callers outside this set and loops that generate stores were not exhaustively checked. "No poll" means none in the census set.
- **Bounded loops:** `0x0051048C` (3+3 entries, `F48A22C4..22D8`); `0x0050FEBC` fill of the F48A2 configuration; `0xB47078` copy loop over `F48A22C4..22CC`; `0xB46EC8` copy of 11 words into `F48AA020..F48AA048`; `0xB47186` six-word copy into `F48A22C4..22D8`.

## (f) Interrupts

- **[O]** No interrupt source identified for these pages. INTID and task footprints are empty in `cpmap.sqlite`.
- **[O]** The RTOS IPC send `0xB4EBC8` (message type `0x69`, length <= `0xFE0`) appears in the driver neighbourhood. It is an RTOS message, not a device wait, and is not a source for these registers.

## (g) Minimal opt-in model spec

This is a specification only. Nothing in `emulators/` has been changed.

1. **Storage:** plain read/write storage for the eight pages, behind an explicit opt-in region. Default behavior stays fail-closed (`cp.unmapped`).
2. **Start pulse:** log writes to `F48A2400` and `F48A2404`. Do not model side effects until a runtime probe confirms them.
3. **Mirror writes** (`0x019C0A48` plus DSB) are CP RAM stores, not device accesses. No device model needed.
4. **Window translation:** needs CP RAM table `0xCD0860` only. No device state.
5. **No polls, no IRQs:** the model needs no wait or interrupt source from this block.

## (h) Open questions and probe specs

1. **Block identity:** which hardware block F48A is. The "HS block / stream-link" research-map label is not supported by this round's evidence. Needs a runtime or cross-reference check against the QEMU stream-link instances.
2. **Init `0xB46A82`:** the research-map claim that it writes this block is unverified. Check callees `0xB46562` and `0x50F488` for F48A literals.
3. **Start doorbell probe:** does a write to `F48A2404` bit8 (set after clear) trigger anything observable? Needs a read-only runtime probe, or confirmation from a recorded run.
4. **`F48A3400` readback:** 32-bit, not 16-bit. Low 15 bits come from the stack halfword (bit 15 = 0); the upper 16 bits come from a stack word whose source is not established in this window. Confirm the readback and the upper half from a recorded run.
5. **`F48A1C14` status:** the read-only status register; determine its meaning from a recorded run. No writer in census.
6. **Undecoded registers:** `F48A2070`, `2074`, `2078`, `207C`, `2088`, `2094`, `2100`, `2104`, `2105`, `21D8`, `221C`, `2220`, `2244`, `224C`, `2254` are in the census but not decoded here. `F48A221C`/`2220` are written from `0x00510B68`, which branches into unresolved helpers `0xB4DD24`, `0xB4DD3C`, `0xB4DD30`.
7. **Pair A/B writers:** `0xF48A22DC`, `22E0`, `22E4`, `22EC`, `22F4` have writers (`0xB4781C`, `0x00510DC4`) but no row in the census table (see (i)). Helper `0xB477BE` is unresolved.
8. **Unresolved helpers:** `0xB4C16A` (class value for `0xB47782`), `0x1531A0` (window no-window fallback), `0x612934` (before `0x00510C90`).
9. **`F48A8000`:** not in the census; not covered here.
10. **`F48A2444` shape:** `0xF30C000C` is not explained.
11. **Not re-verified in the R4 retry:** rows marked "as listed" or citing `bfi`/ALU addresses (`F48A0C50` bits3:0 at `0xB505C4`, `F48A3900` bit8, `F48A3904`, `F48A3908`, `F48A2060`, `F48A2098`, `F48A21xx`, `F48A22xx`, `F48A238C`, `F48A2390`). Their accessors need the same store-site check before they are relied on.

## (i) Census gaps, discrepancies and R4 retry corrections

- **Not in census (writes decoded, no row):** `F48A22DC`, `F48A22E0`, `F48A22E4`, `F48A22EC`, `F48A22F4`. Their writers are decoded above, but they are missing from the `registers` table, so the worker JSON does not carry them as DECODED.
- **Loop-generated stores missed:** the `0x0050FEBC` fill and the `0xB47078` copy loop store to offsets the census undercounts. Skipped in the worker file with that reason.
- **`vstr`/IP-relative stores missed:** some stores use vector or PC-relative forms the census does not index.
- **Census poll flags:** `F48A22C4` and `F48A23C0` are flagged as polled; both are false positives (see (e)).
- **R4 retry corrections (verifier v13 FAILs and related rows):**
  - Page maps for `F48A0000`, `F48A1000`, `F48A2000`, `F48A3000`, `F48A4000`, `F48AA000`, `F48AB000`, `F48AC000` now cite the store sites of the disassembly. E9510 is no longer cited for any page.
  - `F48A1C04` is a full-word store of arg; the earlier stack-spill reading is kept as a note only. `F48A1C08`, `F48A1C2C`, `F48A1C30` and `F48A1C60` are RMW, not plain writes.
  - `F48A3000` is a zero-extended byte from `*(P+0x2A)` (`ldrb.w`), not a halfword; the halfword copies go to `+0x00C..+0x05C`.
  - `F48A3400` is a 32-bit store, not a 16-bit word.
  - `F48AA020..F48AA048` are 11 words copied from the CP-image table row `0xE6C8EC + arg*0x2C` by a loop ending at `F48AA048` (verified v16); the `+0x04C` end was wrong. Do not call table-walk loops over the CP image an argument-buffer copy.
  - `F48A4800` is `arg & 3` stored as a full word.
  - `F48A23E0` is `*arg`, not arg.
  - The `F48A1C14`, `F48A1C1C` and `F48A1C34` accessors cited ALU instructions. The reads are at `0x5133C8`, `0xB505DC` and `0xB505F4`.
