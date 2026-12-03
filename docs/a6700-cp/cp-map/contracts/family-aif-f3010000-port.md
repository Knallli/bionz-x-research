# Family AIF-F3010000-PORT: page 0xF3010000 (AIC port words, group G4..G7 side)

Worker c4h-aif-b, static analysis only. Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown.
Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **DECODED, not CONTRACT.** Six census words are decoded (reads and two writes). Six census words sit behind a call-
derived base in `0x00A5EFD0`, whose base is not resolved (section c, rows marked "unresolved").

## Instance table

| Page | Model status (read only) | Census keys | State |
| --- | --- | --- | --- |
| `0xF3010000` | unmapped (`cp.unmapped`, fail-closed at first touch) | 11 (see table) | DECODED |

## (a) Identity and evidence

- **[O]** The page is the AIC port-word page of the same port family as `0xF3000000` (aic-port-table family): the port
  words are read and written by the same snapshot function `0x00A6104A` and init function `0x00BA9332`.
- **[I]** Identity as a group port page (G4..G7): inferred from the port-table family; the names are in the same CP string
  table (not reproduced here).

## (b) Current model status

- **[O]** No mapping in `sony-a6700-cp.c` for `0xF3010000`. First touch is a read at `0x00A61088` (or the write at
  `0x00BA936C` for `+0x304`), fail-closed.

## (c) Register table

| Offset | Access | Accessor (VA) and site | Bits and constants | Meaning | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x200` | R | `0x00A5EFD0` (`0x00A5F126`) | unresolved base (call-derived) | [U] | [O] site; base unresolved |
| `+0x240` | R | `0x00A5EFD0` (`0x00A5F134`) | unresolved base | [U] | [O] site; base unresolved |
| `+0x250` | R | `0x00A5EFD0` (`0x00A5F142`) | unresolved base | [U] | [O] site; base unresolved |
| `+0x304` | W | `0x00BA9332` (`0x00BA936C`) | `str r3,[r1]` with `r3 = 0x0000FFFF` | [U] (init value all-ones) | [O] |
| `+0x344` | W | `0x00BA9332` (`0x00BA936E`) | `str r3,[r1,#0x40]`, `r3 = 0x0000FFFF` | [U] | [O] |
| `+0x500` | R | `0x00A6104A` (`0x00A61088`) | `ldr r3,[r1]` with `r1 = 0xF3010500`, stored to structure `+0x2B8` | [U] | [O] |
| `+0x540` | R | `0x00A6104A` (`0x00A6108E`) | `ldr r3,[r1,#0x40]`, stored to structure `+0x2BC` | [U] | [O] |
| `+0x550` | R | `0x00A6104A` (`0x00A61094`) | `ldr r1,[r1,#0x50]`, stored to structure `+0x2C0` | [U] | [O] |
| `+0x700` | R | `0x00A5EFD0` (`0x00A5F18A`) | unresolved base | [U] | [O] site; base unresolved |
| `+0x740` | R | `0x00A5EFD0` (`0x00A5F190`) | unresolved base | [U] | [O] site; base unresolved |
| `+0x750` | R | `0x00A5EFD0` (`0x00A5F196`) | unresolved base | [U] | [O] site; base unresolved |

Notes on the table:

- `0x00A6104A` is the snapshot that reads six port words of two pages (`0xF3000530`, `0xF3000800`, `0xF3000830` on
  page `0xF3000000`; `0xF3010500`, `0xF3010540`, `0xF3010550` on this page) into a RAM structure at `0x01944EC4`
  (`strb` flag at `0x00A61076`). [O]
- `0x00BA9332` is the one-shot init of the port block: it writes `0xFFFF` to `0xF3000338`, `0xF3010304` and
  `0xF3010344`, `1` to `0xF3015000`, and `2` to `0xF500E000` (other pages), under a run condition (`0x00BA933C..0x00BA9348`).
  [O]
- `0x00A5EFD0` reads the census words `+0x200`, `+0x240`, `+0x250`, `+0x700`, `+0x740`, `+0x750`. Its base comes from the
  call `bl 0x00A5A162` (`0x00A5EFDA`) and the displacements use a `movw` of `0x10000` (`0x00A5F126`). The census origin
  "movw/movt" is an offset, not a literal base: **the six sites are not decoded** (section h1).

Field semantics: **[U]**. No bit is tested in any of the decoded sites.

## (d) Access sequences in CP code order

1. **Init (`0x00BA9332`).** Guarded by a run condition (`0x00BA933C` compare, `0x00BA9348` byte test). Writes `0xF3010304`,
   `0xF3010344` (both `0xFFFF`). [O]
2. **Snapshot (`0x00A6104A`).** Reads `0xF3010500`, `0xF3010540`, `0xF3010550` into the RAM structure. [O] Reads only.
3. **Port read function (`0x00A5EFD0`).** Reads the six call-based words listed above. [O] Base not resolved.

Reach: none of the functions is reached statically from any root [census]. **[U]** callers.

## (e) Polls and waits

- **None on the decoded sites.** `0x00A5EFD0` has a call-derived base and a call at entry; it has no wait on the words
  above. Its loops (if any) are not decoded here. The census "0 poll candidates" for the page is consistent with the decoded
  sites.

## (f) IRQ sources

None identified.

## (g) Minimal model spec (opt-in, fail-closed)

- Map `0xF3010000` as plain 4 KiB storage, reset 0, word access. The `0xFFFF` writes are stored; the snapshot reads return
  the stored value.
- Do not map `0xF3015000` or `0xF500E000` through this entry; they belong to other pages.
- Unmodelled: field meanings; the words of `0x00A5EFD0` until its base is resolved.

## (h) Open questions

1. **Unresolved base in `0x00A5EFD0` [U].** Trace the callee `0x00A5A162` (returns the base pointer that is stored at
   `0x01944EB4`). Until then the six census words stay LOCATED.
2. **[U]** Callers of `0x00A6104A` and `0x00BA9332` and the task that runs them.
3. **[U]** Meaning of the `0xFFFF` init writes (`0xF3000338`, `0xF3010304`, `0xF3010344`).
