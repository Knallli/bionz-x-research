# AIF family 0x3x15000: pages 0xF3015000, 0xF3115000, 0xF3415000, 0xF3515000, 0xF3C15000

Static analysis only (no emulator run, no camera). Worker `c4h-aif-a`, round 4. Image `cpapp-b.bin`
(SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, VA = file offset + `0x108000`).
Labels: **[O]** observed in disassembly, data table or the E9350 trace receipt; **[I]** inference; **[U]** unknown.
Scratch receipts (scripts, field parser output, record dumps): `artifacts/analysis/cpmap/scratch-c4h-aif-a/`.

**Status: PARTIAL.** The code-visible accesses of the five pages are decoded below. The family is **not** a
complete contract: the RdcL0 group pages receive accesses through a runtime base (section (d)), and the E9350
trace shows offsets (`+0x100..+0x158`) that no static census key covers. Pages are left at DECODED, not CONTRACT.

## (a) Identity and evidence

- **[O]** Five pages in the AIF/AIC port-page range (census block label; range evidence E9228, E9237, E9264).
  They form two layouts that share one register window style:
  - **Group A**, `0xF3015000` and `0xF3115000`: a raw snapshot window at page offsets `+0x800..+0x854`, read by
    16 accesses that are byte loads (`ldrb`, 11 of them) and halfword loads (`ldrh`, 5 of them), with no masking
    (not 16 word loads; section (c1)). Both pages are read by one accessor `0x00305784`.
    `0xF3015000+0x000` is written once by `0x00BA9332`.
  - **Group B**, `0xF3415000`, `0xF3515000`, `0xF3C15000`: a 38-word L0 status block at `+0x800..+0x898`,
    read word-wise and bit-packed into RAM by one routine `0x00ABD714` (three bases r3/ip/lr, identical offsets).
    `0xF3515800` has one read-modify-write (bit 17) in `0x00AB4062`.
- **[O]** Group B pages are the `+0x5000` page of the three RdcL0 unit bases `0xF3410000`, `0xF3510000`,
  `0xF3C10000` (E9291 unit bases, QEMU comment at `sony-a6700-cp.c` ~L434). The `+0x000` RMW in section (d) uses
  `[unit base + 0x5000]` with the base loaded at runtime, which matches this layout [I].
- **[O]** Name table (CP-side, data only): 588 records of 16 bytes at VA `0x00E456E0..0x00E4B250`, each holding
  (register address, name pointer, width code, pad). 218 records fall in `0xF3415000`, 185 in `0xF3515000`,
  185 in `0xF3C15000`. For `0xF3415000` 94 records lie in the L0 block (`+0x800..+0x858`) at halfword
  granularity, which matches the halfword split of the code (e.g. `+0x810` bits 13:0 and `+0x812` bits 29:16 at
  `0x00ABD79C/0x00ABD790`). Names are not reproduced here; see `cus_records.txt` in the scratch directory.
  Names are [O] table bindings; their meaning is [I]. No name records lie in the L0 range of `0xF3515000` or
  `0xF3C15000`; the code layout is identical, so the binding there is [U].
- **[O]** A second data table at VA `0x00D66410..0x00D66E50` holds 287 records of (address, id):
  144 entries in `0xF3015000` (`+0x300..+0x4B8`) and 143 in `0xF3115000`. No code reference to it was found
  (section (h)).
- **[O]** AP-side corroboration (different image, `av-cam.bin` ILCE-6400, E5001): PQD0 `0xF3015800..0xF3015854`
  snapshot with the same byte/halfword widths as Group A here. This supports the Group A layout; it is not CP
  evidence.

### Image-wide scan (negative claims)

- **[O]** Literal words: the only 32-bit literal equal to a page or L0 block base is `0x00E45890` (inside the
  name table, not code).
- **[O]** Thumb-2 `MOVT` scan (`F2C0` pattern, all 4-aligned and 2-aligned positions) plus ARM `MOVT` scan: high
  halves `F301`, `F311`, `F341`, `F351`, `F3C1` resolved to: `0x305F76` and `0x305FE4` (Group A, this contract),
  `0xABD728`, `0xABD72C`, `0xABD730`, `0xAB49CC` (Group B, this contract), `0xBA9354` (Group A write),
  `0xBA9368` (`F3010304`, other page), `0xABD858`, `0xABD9B4`, `0xABDB10` (companion `+0x1A0` reads, below),
  plus other-page sites in `0x25C..`, `0x50A..`, `0x76..`, `0x77A..` (`F3410xxx`, `F3510xxx`, `F3C10xxx`, `F3010xxx`,
  `F3011xxx`, `F3511xxx`), which are other pages. The ARM scan has one `F3C1` hit, a conditional `MOVTNE` at
  `0x0112C4E8`, in a neighbourhood that does not decode as code (`0x0112C4C0` undecodable) [I]; not analysed further.
- **[O]** The `MOV.W #0x5000` / `MOVW #0x5000` scan found the dynamic-base sites in section (d); all others are
  unrelated stack or RAM uses.
- Limit: a base assembled by `add` from a table entry is not covered by these scans (section (h)).

## (b) Current model status (QEMU `sony-a6700-cp.c`, read only)

- **[O]** None of the five pages is created. `cp_aif_family_bases` (9 entries, `CP_AIF_FAMILY_PAGES`) holds
  `F3C11000, F3822000, F3922000, F3C22000, F3832000, F3932000, F3C32000, F3580000, F3582000`. `CP_AIF_PORT0_BASE`
  is `F3411000` and `CP_AIF_PORT17_BASE` is `F3511000`. The RdcL0 family maps only `B` and `B+0x2000` for
  `B` in {`F3410000`, `F3510000`}. `B+0x5000` is therefore never mapped.
- **[O] First touch:** `cp.unmapped` catch-all. In the E9350 trace mode (`mmio-stop` off) reads return 0 and
  writes are dropped, and every access is logged.
- **[O] E9350 trace (35 s, flag set):** `0xF3415000`, `0xF3515000`, `0xF3C15000` each show 2 reads (value 0) and
  2 writes (value `0x1`, then `0x10000`) from PCs `0x0077A672`, `0x0077A678`, `0x0077A67C` at about 8.06 s guest
  time (`artifacts/a6700-boot/analysis/notes/f25/2026-12-01_mmio_trace_table.tsv`, rows 795, 828, 861).
  **No** access to `0xF3015xxx` or `0xF3115xxx` appears in that trace. **[O-neg]** for the 35 s window only.
- **[O] Companion reads:** `0xF3410000+0x1A0` (and `0xF3510000+0x1A0`) are plain pages of the RdcL0 family when
  `cp-rdcl0-groups` >= 1 (resp. 2). `0xF3C10000` is not mapped anywhere; the `+0x1A0` read in `0x00ABDB10` is
  therefore fail-closed.

## (c) Register tables

Access widths: Group A is byte/halfword; Group B is 32-bit `LDR` with bit-field extraction and byte stores.
"VA" is the deciding load. All entries [O] unless marked.

### c1. `0xF3015000` (PQD0) and `0xF3115000` (PQD1), identical 16-access byte/halfword window (`ldrb`/`ldrh`, not words)

| Page offset | Width | Dir | VA (PQD0 base) | VA (PQD1 base) | RAM copy (dest) | Meaning |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x000` | 32 | W | `0x00BA9358` (write value 1, one-shot) | - | - | [U] one-shot init write |
| `+0x800` | 8 | R | `0x00305F7E` | `0x00305FD4` (index `0x100000`) | RAM+0 | [U] |
| `+0x808` | 8 | R | `0x00305F82` | `0x00305FE8` | +1 | [U] |
| `+0x810` | 8 | R | `0x00305F86` | `0x00305FEC` | +2 | [U] |
| `+0x814` | 8 | R | `0x00305F8A` | `0x00305FF0` | +3 | [U] |
| `+0x818` | 8 | R | `0x00305F8E` | `0x00305FF4` | +4 | [U] |
| `+0x81C` | 8 | R | `0x00305F92` | `0x00305FF8` | +5 | [U] |
| `+0x820` | 16 | R | `0x00305F96` | `0x00305FFC` | +6 | [U] |
| `+0x824` | 8 | R | `0x00305F9A` | `0x00306000` | +8 | [U] |
| `+0x828` | 8 | R | `0x00305FA0` | `0x00306004` | +9 | [U] |
| `+0x830` | 8 | R | `0x00305FA6` | `0x0030600A` | +0xA | [U] |
| `+0x838` | 8 | R | `0x00305FAC` | `0x00306010` | +0xB | [U] |
| `+0x83C` | 8 | R | `0x00305FB2` | `0x00306016` | +0xC | [U] |
| `+0x848` | 16 | R | `0x00305FB8` | `0x0030601C` | +0xE | [U] |
| `+0x84C` | 16 | R | `0x00305FBE` | `0x00306022` | +0x10 | [U] |
| `+0x850` | 16 | R | `0x00305FC4` | `0x00306028` | +0x12 | [U] |
| `+0x854` | 16 | R | `0x00305FCA` | `0x00306030` | +0x14 | [U] |

- Bases: PQD0 `movw r0,#0x5800; movt r0,#0xF301` (`0x00305F6E/0x00305F76`); PQD1 `movw r1,#0x5808; movt r1,#0xF311`
  (`0x00305FE0/0x00305FE4`), with `+0x800` read through PQD0's base plus `0x100000`.
- RAM destinations: PQD0 block at `0x019EFD92`, PQD1 block at `0x019EFDA8` (`0x00305F72/0x00305FD6`).
- Accessor `0x00305784`. Its other loads are from `sb = 0x019EFF70` (RAM flags) and descriptor pointers; it is a
  logger that copies these two blocks.
- The AP-side E5001 window has the same widths and offsets (section (a)).

### c2. `0xF3415000`, `0xF3515000`, `0xF3C15000`: L0 status block (38 words)

Bases: r3 = `0xF3415800` (`movw` at `0x00ABD718`, `movt` at `0x00ABD728`), ip = `0xF3515800` (`0x00ABD720`, `0x00ABD72C`),
lr = `0xF3C15800` (`0x00ABD724`, `0x00ABD730`). All reads are `LDR`. Offsets are block-relative; add `0x800` for the page offset and the same
for the other two pages. Field lists are bit positions the code extracts; meanings are [U].

| Word | Bit fields extracted (store width) | First VA |
| --- | --- | --- |
| `+0x000` | bits 5:0 (B), bit 16, bit 17, bit 18, bit 19 (B) | `0x00ABD7DC` |
| `+0x004` | bits 1:0 (B), bit 2, bit 3, bit 4, bit 5 (B) | `0x00ABD7D0` |
| `+0x008` | bits 12:0 (H) | `0x00ABD778` |
| `+0x00C` | bits 11:0 (H), bits 27:16 (H) | `0x00ABD760` |
| `+0x010` | bits 13:0 (H), bits 29:16 (H) | `0x00ABD79C` |
| `+0x014` | bits 5:0 (B) | `0x00ABD7C4` |
| `+0x018` | bits 7:0 (B), bits 18:16 (B) | `0x00ABD7B0` |
| `+0x01C` | bits 2:0 (B), bit 8 (B), bits 6:4 (B) | `0x00ABD734` |
| `+0x020` | bits 7:0 (B) | `0x00ABD7A8` |
| `+0x024` | bits 8:0 (H) | `0x00ABD7F4` |
| `+0x028` | bits 8:0 (H) | `0x00ABD800` |
| `+0x02C` | bits 8:0 (H) | `0x00ABD7B8` |
| `+0x030` | bits 15:0 (H) | `0x00ABDD84` |
| `+0x034` | bits 15:0 (H) | `0x00ABDD8C` |
| `+0x038` | bits 13:0 (H) | `0x00ABDB20` |
| `+0x03C` | bits 13:0 (H) | `0x00ABDB2C` |
| `+0x040` | bits 13:0 (H) | `0x00ABDB38` |
| `+0x044` | bits 8:0 (H), bits 24:16 (H) | `0x00ABDB44` |
| `+0x048` | bits 8:0 (H), bits 24:16 (H) | `0x00ABDB5C` |
| `+0x04C` | bits 8:0 (H), bits 24:16 (H) | `0x00ABDB74` |
| `+0x050` | bits 8:0 (H), bits 24:16 (H) | `0x00ABDB8C` |
| `+0x054` | bits 8:0 (H), bits 24:16 (H) | `0x00ABDBA4` |
| `+0x058` | bits 8:0 (H), bits 24:16 (H) | `0x00ABDBBC` |
| `+0x05C` | not read | - |
| `+0x060` .. `+0x098` (15 words, step 4) | four bytes each: bits 7:0, 15:8, 23:16, 31:24 (B) | `0x00ABDDD8` (`+0x060`), ..., `0x00ABE01C` (`+0x098`) |

- Sums: 23 words in `+0x000..+0x058`, 15 words in `+0x060..+0x098`: 38 words, 102 loads per page (census count).
- The `+0x060..+0x098` words are read four times, once per byte (`LDR`, then `LSRS` by 0/8/16/24, then `STRB`).
- Bases r3, ip, lr have identical offset lists (verified by script).

### c3. Extra accesses on Group B pages (dynamic base, section (d))

- `+0x000` of each page: `bit 0` set and `bit 16` set, by `0x0077A66C` (`ldr r1,[r0,#4]` then `[r1+0x5000]`).
- `+0x800` of `0xF3515000`: `bit 17` set, by `0x00AB49C8..0x00AB49D6`.
- E9350 trace also shows 33 rows in `0xF3415100..0xF3415158` (word offsets `+0x100..+0x158`; reads of 0,
  writes of 0, 1, 2, `0x1000`, and `0x02C49EB8` at `+0x158` from PC `0x0077A752`). Code for `+0x100`: `0x0077A650`
  loads `[base+0x5100]`, sets the low halfword from r1 and keeps the old upper half
  (new = r1 | (old & `0xFFFF0000`), `0x0077A650..0x0077A664`). The read PC `0x0077A6A8` belongs to the same
  routine family. Other `+0x5xxx` sites (`0x5008`, `0x5170`, `0x5300..0x5394`) are in `0x0077A8E0..0x0077A944`
  and `0x0077C194..0x0077C77C`. The `+0x158` write routine (`0x0077A752`) is not decoded. Page membership of all
  these routines is [I] (runtime base `[r0+4]`).

## (d) Access sequences in CP code order

- **`0x00BA9332`** (one-shot init, straight-line): if `bl 0x00BB749E` returns 1 and byte `0x02267732` is 0:
  `F3015000 := 1`; `F3000338 := 0xFFFF`; `F3010304 := 0xFFFF`; `F3010344 := 0xFFFF`; `F500E000 := 2`; flag := 1.
  Direct callers: `0x00545FD2`, `0x00BCC2CE`.
- **`0x00305784`** (PQD dump): mode in `r8` (0/1/2) selects the logger pointer; then copies PQD0 (`+0x800..+0x854`),
  then PQD1 (`+0x800..+0x854`). Direct callers: `0x0030558C`, `0x00305698`, `0x003056BE` (containing function not in
  the census map).
- **`0x00ABD714`** (L0 snapshot): reads the Group B blocks for r3/ip/lr, interleaved with the companion words
  `0xF34101A0`, `0xF35101A0`, `0xF3C101A0` (bit 15 of each to RAM; `movt` at `0x00ABD858`, `0x00ABD9B4`, `0x00ABDB10`;
  `ldr` at `0x00ABD85C`, `0x00ABD9B8`, `0x00ABDB14`). Writes RAM struct `0x0206BA40`. Direct callers:
  `0x00ABD44A`, `0x00ABD496` (not in the census map).
- **`0x00AB4062`**: RMW of `0xF3515800` bit 17 when RAM byte `[r6+0xF]` bit 1 is set (checked before and after
  `bl 0x0077AB38`). Direct caller `0x00AB3694`.
- **`0x0077A66C`** (not in the census map): `[unit base + 0x5000] |= 1`, then `|= 0x10000`, with the base from
  `[r0+4]`. Second routine `0x0077A8E0`: `[base+0x5000] |= 1`, then `[base+0x5008]`. Caller `0x008C3816`.
- Reach (census, static): `0x00BA9332` is reached from task `0xB1` depth 3; the other accessors are
  "not reached statically". Their callers are not in the census map, so the reach of the runtime-base routines
  is **[U]**. The E9350 trace shows the `0x0077A66C` RMW executing at about 8.06 s guest time.

## (e) Polls and waits

- **None found.** `0x00ABD714` has no branch at all (1195 instructions, one `POP`). `0x00305784` has only forward
  branches around the logger calls and no loop around device loads. `0x00AB4062` has one backward branch
  (`0x0AB47E8 -> 0x0AB47D2`), a 4-entry search over RAM records, with no device access. `0x00BA9332` has no loop.
- Read-value sensitivity: the Group B and Group A code copies values without branching on device data. The only
  branches on a device-derived value are in `0x00AB4062`, and those use a RAM byte.
- Consequence for a model: plain storage (reset 0) produces no hang and no branch change in the code shown.

## (f) IRQ sources

- **None identified.** No accessor of these pages is an ISR root in the census. No IRQ status or enable register
  appears among the 147 census keys. The image-wide base scan found no other reference. [I]

## (g) Minimal model spec (opt-in, fail-closed, not implemented)

Suggested flag `cp-aif-l0-status` (name is a suggestion).

1. Map exactly the five 4 KiB pages `0xF3015000`, `0xF3115000`, `0xF3415000`, `0xF3515000`, `0xF3C15000`
   as plain storage, reset 0, byte/halfword/word access, read-back. No status bit, no clock, no IRQ, no transfer.
2. Do not map `B+0x1000`, `B+0x2000` or any other page of these groups. `B+0x2000` is already mapped by the
   RdcL0 family under its own flag; do not duplicate it.
3. `+0x000` of Group B pages: bits 0 and 16 are read-modify-write targets; plain storage gives the expected result.
4. `F3515000+0x800` bit 17 RMW: plain storage.
5. `F3C10000` is needed as a plain page for the `+0x1A0` read in `0x00ABDB10`. This page is also accessed by other
   code (`0x0025CF6E`, `0x0025D85E`, `0x0025D8B0`, `0x0025E2E4`, `0x0050ABD6`, `0x0076D0FA`); it is outside this
   contract and must be decided separately.
6. Unmodelled: all field meanings, the `+0x100..+0x158` and `+0x300..+0x4B8` (and Group B `+0xA00..+0xEB4`)
   words, the dynamic-base routines `0x0077A650`, `0x0077A66C`, `0x0077A8E0`, `0x0077C194..0x0077C77C`, and the
   consumers of RAM struct `0x0206BA40`.

## (h) Open questions and needs-runtime probes

1. **Group B extent.** Which words beyond `+0x858` are real device accesses (census `+0x860..+0x898` is static; the
   `+0x100..+0x158` and `+0x5xxx` accesses are dynamic) [U]. Settle with the existing E9350 trace data plus one
   opt-in run that logs `0xF3415xxx` offsets (probe below).
2. **Callers** of `0x00ABD714`, `0x00305784`, `0x0077A66C`, `0x0077A8E0`, `0x0077C194..` and `0x00AB4062` [U].
3. **Table consumers.** The register-ID table (VA `0x00D66410`) and the name table (VA `0x00E456E0`) have no code
   reference by literal, `MOVW/MOVT` or `ADR` scan. Possible indexed walk from a computed base [U].
4. **Field meaning** for every bit listed in (c2): the names in the table are the only semantic hints [I].
5. `0x00BB749E` (the one-shot guard) is not decoded [U].

### Probe specs (needs-runtime)

- P1: page `0xF3415000`, word `+0x81C`, expected: first read at PC `0x00ABD734` when `0x00ABD714` runs; value 0 or
  device-side snapshot; log the caller chain to `0x00ABD44A/0x00ABD496`.
- P2: page `0xF3015000`, word `+0x800`, expected: read at PC `0x00305F7E` only if `0x00305784` runs; confirm whether
  boot reaches it.
- P3: page `0xF3415000`, words `+0x100..+0x158`, expected: the E9350 receipt already shows 33 accesses; the probe
  records the runtime base `[r0+4]` of routines `0x0077A650`, `0x0077A66C` and `0x0077A752` and the value written
  to `+0x158`.
- P4: page `0xF3015000`, word `+0x000`, expected: write `0x1` at PC `0x00BA9358` exactly once.
- P5: whether any CP access hits `0xF3015300..0xF30154B8` or `0xF3415A00..0xF3415EB4` during a bounded run.

## (i) Corrections to earlier notes

- The census page `0xF3415000` had verifier FAIL ("other offsets unread"). Confirmed: `0x00ABD714` reads
  `+0x838..+0x898` as well (through `+0x898`); the census 38-key count is right, but the key list extends to `+0x898`.
- `0xF3015000+0x000` is a write (value 1) by `0x00BA9332`, not a status read.
- The E9350 "page never touched" statement applies to `0xF35A1000` and `0xF35A0000` only; the five pages in this
  contract are touched in that trace (`+0x000` of Group B, and `+0x100..+0x158` of `0xF3415000`).
