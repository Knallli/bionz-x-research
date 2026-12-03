# Family AIF-AIC-PORT-TABLE: page 0xF3000000 (group G0..G3 port words)

Worker c4h-aif-b, static analysis only (no emulator run, no camera). Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`
(VA = file offset + `0x108000`). Labels: **[O]** observed in disassembly or in a table read from the image; **[I]**
inference; **[U]** unknown. Firmware strings are not reproduced; string-table entries are referred to by address only.

Status: **DECODED, not CONTRACT.** The page-level register set is produced by pointer tables whose full extent is not
enumerated (section h), and two accessor paths have an unresolved base (sections c and h).

## Instance table

| Page | Block | Model status (sony-a6700-cp.c, read only) | State | Notes |
| --- | --- | --- | --- | --- |
| `0xF3000000` (assigned) | AIC port words, groups G0..G3, table-driven | unmapped (no `cp_aif_family` / `cp_camtdl` entry; fail-closed at first touch) | DECODED | 73 table words in this page |
| `0xF3001000` (sibling, not assigned) | same table family, group G4..G7 | unmapped | not decoded here | 71 table words |
| `0xF3002000` (sibling, not assigned) | same table family, group G8..G11 | unmapped | not decoded here | 77 table words |
| `0xF3003000` (sibling, not assigned) | same table family, group G12.. | unmapped | not decoded here | 32 table words |

## (a) Identity and evidence

- **[O]** A 253-entry table of 32-bit register addresses at `0x010E4CE0` (`T1`). Every entry lies in `0xF3000000..0xF3003FFF`
  (73 + 71 + 77 + 32 = 253); there are no zero entries. A parallel table of 253 string pointers at `0x010E50D4` (`T2`)
  names each entry (CP string table; names not reproduced). The names identify AIC port words by group (G0..G12),
  unit and port index.
- **[O]** Further pointer tables reach the same page family: `0x010E44F8` (first entries `0xF3000080`, `0xF3000084`, ...,
  `0xF30000C0`, ...), `0x010E48EC` (first entries `0xF3000100`, ..., `0xF3000140`, ...), `0x010E495C` (first entries
  `0xF3000530`, `0xF3000540`, ...), and two stride-`0x2C` structure arrays at `0x00E57978` (first pointer `0xF3000E80`)
  and `0x00E57984` (first pointer `0xF3000EB0`). Each of the first three has more than 300 entries; all entries seen are
  in `0xF3000000..0xF3001FFF`. Their full extent is **not** enumerated (section h).
- **[O]** Identification as the AIC port family follows E9228 (AIF/AIC port page family) and E9237 (AIF/AIC port page
  table); this is consistent with the port-word names in `T2`. E9237 is cited from `knowledge_map` text and was not
  re-read in full.

## (b) Current model status

- **[O]** `sony-a6700-cp.c` creates no region for `0xF3000000..0xF3003FFF`. The `cp_aif_family_bases` list starts at
  `0xF3C11000`. First touch goes to the `cp.unmapped` catch-all (fail-closed).
- **[I]** The page is therefore absent from every measured co-sim stop so far; no E-record reports a touch of it.

## (c) Register table (page 0xF3000000)

Width 4 bytes. Rows are the 73 `T1` words in this page, by offset. Every row is read and written only through the
snapshot/restore loops of section (d); no per-register meaning is decoded yet. Role: **AIC port word** [O] (from the
`T2` name table), direction R/W [O] (both the read loop and the write-back loop touch every `T1` entry).

| Offset | T1 index | Group (from `T2`) | Offset | T1 index | Group |
| --- | --- | --- | --- | --- | --- |
| `+0x180` | 0 | G0 | `+0xD80` | 51 | G3 |
| `+0x184` | 1 | G0 | `+0xD84` | 52 | G3 |
| `+0x188` | 2 | G0 | `+0xDC0` | 53 | G3 |
| `+0x18C` | 3 | G0 | `+0xDC4` | 54 | G3 |
| `+0x190` | 4 | G0 | `+0xD88` | 55 | G3 |
| `+0x194` | 5 | G0 | `+0xD8C` | 56 | G3 |
| `+0x1C0` | 6 | G0 | `+0xDC8` | 57 | G3 |
| `+0x1C4` | 7 | G0 | `+0xDCC` | 58 | G3 |
| `+0x1C8` | 8 | G0 | `+0xD90` | 59 | G3 |
| `+0x1CC` | 9 | G0 | `+0xD94` | 60 | G3 |
| `+0x1D0` | 10 | G0 | `+0xDD0` | 61 | G3 |
| `+0x1D4` | 11 | G0 | `+0xDD4` | 62 | G3 |
| `+0x1D8` | 12 | G0 | `+0xD98` | 63 | G3 |
| `+0x1DC` | 13 | G0 | `+0xD9C` | 64 | G3 |
| `+0x1E0` | 14 | G0 | `+0xDD8` | 65 | G3 |
| `+0x1E4` | 15 | G0 | `+0xDDC` | 66 | G3 |
| `+0x580` | 16 | G1 | `+0xDA0` | 67 | G3 |
| `+0x584` | 17 | G1 | `+0xDA4` | 68 | G3 |
| `+0x588` | 18 | G1 | `+0xDE0` | 69 | G3 |
| `+0x58C` | 19 | G1 | `+0xDE4` | 70 | G3 |
| `+0x590` | 20 | G1 | `+0xDE8` | 71 | G3 |
| `+0x594` | 21 | G1 | `+0xDEC` | 72 | G3 |
| `+0x598` | 22 | G1 | | | |
| `+0x59C` | 23 | G1 | | | |
| `+0x5A0` | 24 | G1 | | | |
| `+0x5A4` | 25 | G1 | | | |
| `+0x5A8` | 26 | G1 | | | |
| `+0x5AC` | 27 | G1 | | | |
| `+0x5B0` | 28 | G1 | | | |
| `+0x5B4` | 29 | G1 | | | |
| `+0x5C0` | 30 | G1 | | | |
| `+0x5C4` | 31 | G1 | | | |
| `+0x5C8` | 32 | G1 | | | |
| `+0x5CC` | 33 | G1 | | | |
| `+0x5D0` | 34 | G1 | | | |
| `+0x5D4` | 35 | G1 | | | |
| `+0x5D8` | 36 | G1 | | | |
| `+0x5DC` | 37 | G1 | | | |
| `+0x5E0` | 38 | G1 | | | |
| `+0x5E4` | 39 | G1 | | | |
| `+0x980` | 40 | G2 | | | |
| `+0x984` | 41 | G2 | | | |
| `+0x988` | 42 | G2 | | | |
| `+0x98C` | 43 | G2 | | | |
| `+0x990` | 44 | G2 | | | |
| `+0x9C0` | 45 | G2 | | | |
| `+0x9C4` | 46 | G2 | | | |
| `+0x9C8` | 47 | G2 | | | |
| `+0x9CC` | 48 | G2 | | | |
| `+0x9D0` | 49 | G2 | | | |
| `+0x9D4` | 50 | G2 | | | |

Only the first table row group (G0, 16 words) and the G1 block in the same `0x580` page-half are in the
census register list (`+0x180`, `+0x1C0`...). Census register keys for this page (LOCATED, not in `T1`):
`+0x080`, `+0x100`, `+0x200`, `+0x230`, `+0x338`, `+0x530`, `+0x730`, `+0x800`, `+0x830`, `+0xE80`, `+0xE84`, `+0xEB0`.
Their status is in section (d).

Access width and alignment: all 4-byte aligned; read back through the same pointer.

Field semantics: **[U]**. The loops do not test or modify any bit of these words.

## (d) Access sequences in CP code order

1. **`0x0050C940` snapshot pass (read).** Loop over `T1` index 0..252 (`cmp #0xFD` at `0x0050CA48`, `bne` back to
   `0x0050CA34`): `r2 = T1[i]`; if non-zero, `r1 = *(T1[i])` (`ldr r1,[r1]` at `0x0050CA3C`), else `r1 = 0`; store `r1`
   into an array indexed by `i`. [O] Bounded: 253 iterations, counter exit.
2. **`0x0050C940` write-back pass (write + read-back).** Loop over `i` (`cmp #0xFD` at `0x0050CF9A`, back-branch
   `0x0050CF9C`): `r2 = T1[i]`; if non-zero, `*(T1[i]) = value[i]` (`str r3,[r2]` at `0x0050CF90`), then `r2 = *(T1[i])`
   (read-back, `0x0050CF92`) stored to a stack slot. The value array is at `sp+0x10` (`r8`, set at `0x0050CF08`). [O]
   Bounded: 253 iterations.
3. **`0x0050D010` pass pair.** Read pass with the same `T1` (`ldr r1,[r1]`, `0x0050D166`, loop at `0x0050D172`,
   `cmp #0xFD`), then write-back pass (`str r3,[r2]` at `0x0050D42A`, read-back `0x0050D42C`, loop `cmp #0xFD` at
   `0x0050D434`). [O]
4. **`0x0050C52C`** reads `0xF3000080` and `0xF3000100` (`ldr r0,[r3]` at `0x0050C5A8`, `0x0050C604`, `0x0050C6EE`...)
   through the `0x010E44F8` and `0x010E48EC` tables. [O] Not decoded further (see section h).
5. **`0x004AE574`** (`0xF3000E80` / `0xF3000E84`): for 4 entries, `[ptr] := 0x00000101` (`str.w sl,[r2]` at
   `0x004AE5CC`) and `r3 = [ptr+4]` (`ldr r3,[r2,#4]` at `0x004AE5C4`), where `ptr` comes from the `0x00E57978` structure
   array (`ldr r2,[r1],#4` at `0x004AE5C0`). Entry selection: a bit test against a byte at `fp+0x63` (`ldrb.w r1,[fp,#0x63]`
   at `0x004AE5B4`, `tst` at `0x004AE5B8`, `beq` skips the write). [O] One write and one read per selected entry, bounded by
   `cmp #4` at `0x004AE5D0`.
6. **`0x00A6104A`** snapshot of six port words into a RAM structure at `0x01944EC4` (`strb` flag at `0x00A61076`):
   `0xF3000530` via `ldr r1,[r2,r1]` (`0x00A6107A`, `r2 = 0xF3000800`, `r1 = 0xFFFFFD30`), `0xF3010500` (`0x00A61088`),
   `0xF3010540` (`0x00A6108E`), `0xF3010550` (`0x00A61094`), `0xF3000830` (`ldr r1,[r2,#0x30]`, `0x00A6109A`),
   `0xF3000800` (`0x00A610A0`). [O] Reads only. (The `0xF3010...` words belong to page `0xF3010000`.)
7. **`0x00BA9332`** init writes (per run condition `0x00BA933C..0x00BA9348`): `0xF3000338 := 0x0000FFFF` (`0x00BA9362`),
   `0xF3010304 := 0x0000FFFF` (`0x00BA936C`), `0xF3010344 := 0x0000FFFF` (`0x00BA936E`), plus writes to `0xF3015000` and
   `0xF500E000` (other pages). [O]
8. **`0x00A5EFD0`** (census words `0xF3000200`, `0xF3000230`, `0xF3000730`, `0xF3010200`, `0xF3010240`, `0xF3010250`,
   `0xF3010700`, `0xF3010740`, `0xF3010750`) takes its base pointer from a call `bl 0x00A5A162` (`0x00A5EFDA`) and its
   accesses use a `movw` 0x10000 offset (`0x00A5F126`). **[O] base not literal; census "origin" is an offset.** Not
   resolved here.

Reach: not reached statically from any root (cpmap reach); the callers of `0x0050C940` and `0x0050D010` are **[U]**.

## (e) Polls and waits

- **No device poll in this family.** The census flags on `+0x180` (`0x0050CA3C`, `0x0050CF90`, `0x0050D166`,
  `0x0050D42A`) and `+0xE84` (`0x004AE5C4`) are **false positives**: each is the body of a bounded counter loop (253 or 4
  iterations) whose exit does not depend on the value read.
- Plain-storage read-back is safe for all loops above: no loop waits for a device value.

## (f) IRQ sources

None identified in this page. **[I]** The unit's status/interrupt words are on other pages (not in this family).

## (g) Minimal model spec (opt-in, fail-closed; not implemented)

- Map the 4 KiB pages `0xF3000000`, `0xF3001000`, `0xF3002000`, `0xF3003000` as plain storage, reset 0, word access,
  **only if** the snapshot/restore loops are to run past boot. Otherwise leave fail-closed.
- Reads return the last value written; no side effects.
- Unmodelled: the register semantics (all bits), the table extents above 253 words, the unresolved sites in
  sections (d)4 and (d)8.

## (h) Open questions and probes

1. **Table extents [U].** Enumerate `0x010E44F8`, `0x010E48EC`, `0x010E495C`, `0x00E57978` and `0x00E57984` to their
   end (all have more than 300 entries; the first three are longer than `T1`). Then check which pages they cover.
2. **Unresolved base `0x00A5EFD0`** (section d8): trace the callee `0x00A5A162` before any census key of this page under
   `0xF3010000` is decoded.
3. **Callers and task of `0x0050C940` / `0x0050D010` [U].** Needed to know whether the snapshot runs during boot.
4. **Needs-runtime probe (optional, low priority).** Page `0xF3000000`, register `+0x000..+0x0E4` (any `T1` word),
   expected: writes accepted and read back unchanged; CP code `0x0050CF90`. Not required for the simulator unless the
   snapshot is reached.
5. Census gap: `T1` lists 73 words for this page but the census register list has 13 keys. The remaining 60 `T1` words
   are not in the census keys yet (they are LOCATED only through `T1`).
