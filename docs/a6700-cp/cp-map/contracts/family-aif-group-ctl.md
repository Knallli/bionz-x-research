# Family AIF-GROUP-CTL: pages 0xF3410000, 0xF3510000, 0xF3610000, 0xF3820000, 0xF3830000

Worker c4h-aif-b, retry r4 (static analysis only, no emulator). Labels: **[O]** observed in disassembly or in a recorded
run (E9299); **[I]** inference; **[U]** unknown. Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **DECODED** for all five pages. The code-visible accesses listed in section (c) are checked by disassembly.
CONTRACT is withheld: the object-based `+0x158` accesses (section h1) and the reach of the constructors are not
proven complete by a literal-base census.

## Instance table

| Page | Model status (read only) | Offsets seen (code) | First accesses in code | State |
| --- | --- | --- | --- | --- |
| `0xF3410000` (RdcL0 group 0, CAM0) | **opt-in** `cp-rdcl0-groups>=1` (plain pages `0xF3410000` and `+0x2000`) | `+0x000`, `+0x008`, `+0x158` (object), `+0x1A0`, `+0x414`, `+0x41C`, `+0x420` | `0x0050AA10` read then immediate store; `0x0076CA86` write `+0x158`; `0x00ABD85C` read `+0x1A0`; `0x0025CEAA` write `+0x414`; `0x0025D16E`, `0x0025D170` read `+0x41C`, `+0x420` | DECODED |
| `0xF3510000` (RdcL0 group 1, CAM1) | **opt-in** `cp-rdcl0-groups>=2` | `+0x000`, `+0x008`, `+0x1A0`, `+0x414` | `0x0050AA10` read then immediate store; `0x00ABD9B8` read `+0x1A0`; `0x0025CF0E` write `+0x414` | DECODED |
| `0xF3610000` | unmapped (fail-closed) | `+0x000`, `+0x008` | `0x0050AA10` read then immediate store | DECODED |
| `0xF3820000` (CamTdl group, L1) | unmapped; E9299 "not mapped yet" | `+0x000`, `+0x008`, `+0x158` (object), `+0x414`, `+0x514`, `+0x614`, `+0x714`, `+0x814`, `+0x914`, `+0x41C`, `+0x420`, `+0x820`, `+0x900`, `+0x910`, `+0x918`, `+0x91C`, `+0x920` | `0x0050AA10`; `0x0025CEB4`, `0x0025CEC0..CECC`, `0x0025CED8`; object write `0x0076C0EC`; dumper reads `0x0025D1E4`, `0x0025D2E8`, `0x0025D30C..0x0025D326` | DECODED |
| `0xF3830000` (CamTdl group, L2) | unmapped | `+0x000`, `+0x008`, `+0x018`..`+0x02C` (dumper), `+0x400` (dumper), `+0x414`, `+0x514`, `+0x614`, `+0x714`, `+0x814`, `+0xA14` | `0x0050AA10`; `0x0025CEE0..CEF8`, `0x0025CF04`; dumper `0x0025D34A..0x0025D366`, `0x0025D38C` | DECODED |

## (a) Identity and evidence

- **[O]** `0x0050AA10` is a group-control initialiser for the five pages (verifier PASS for the `+0x000`/`+0x008` pairs):
  it calls 73 table entries (`cmp r4,#0x49` loop over the table at `0x00E6C7C8`) through callees `0x0051EF4C`, `0x005F99A8`,
  `0x005E7D7C`, then performs the `+0x000`/`+0x008` pairs of the pages (table (c)). Each store of a constant is preceded by
  a read whose value is only copied to the stack (`str rX,[sp,#4]`); the constant is not merged with the read value.
- **[O]** `0x0025CE64` is an enable pass: it writes the value 1 (`movs r0,#1` at `0x0025CE72`) to `+0x414`/`+0x514`/`+0x614`/
  `+0x714`/`+0x814`/`+0x914`/`+0xA14` of the pages in table (c). The function's verifier FAIL concerns its later loops for
  other pages; the straight-line writes for these five pages are re-checked here (disassembly `0x0025CE64..0x0025CF2C`).
- **[O]** RdcL0 group pages (`0xF3410000`, `0xF3510000`) and the CamTdl pages (`0xF3820000`, `0xF3830000`) receive a
  write of 1 to `+0x158` through an object pointer (not a literal base), at `0x0076CA86` (`str.w r5,[r4,#0x158]`, `r5 = 1`) and
  `0x0076C0EC` (`str.w ip,[r1,#0x158]`). E9291 section 9 and E9299 record the measured first stops at `0xF3410158` and
  `0xF3820158`. Identity of the objects: E9291 (RdcL0 group object) and E9299 (CamTdl group).
- Evidence records: E9228 (AIF port page family), E9264 (TDL group AIF pages), E9291 (RdcL0 groups), E9299 (`0xF3820158`
  first stop, `0xF3410158` N=0 stop), E9257 (remaining AIF family pages). These are cited from `knowledge_map` text.

## (b) Current model status

- `0xF3410000` / `0xF3510000`: `cp-rdcl0-groups` (opt-in). Measured: with N=1 and the E9281 section 12 flags, the stop moves
  to the write `0xF3820158` (E9299), which is the first touch of `0xF3820000`.
- `0xF3610000`, `0xF3820000`, `0xF3830000`: not mapped. `0xF3820000` is the next measured stop after the RdcL0 group.

## (c) Register table

Width 4 bytes (`ldr`/`str` word accesses) unless stated. A "read then store c" entry means: one load whose value is only
logged or copied, followed by a store of the immediate constant `c`. The stored value does **not** depend on the read value
(no read-modify-write, no merge). Readbacks after a store are separate loads. Registers are listed by the access sites.

| Offset | Access | Pages and values | Accessor (VA) and site | Meaning | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x000` | read, then store c | F3410000: c=`0x1377` (load `0x0050AAA4`, store `0x0050AAAE`); F3510000: c=`0x1377` (load `0x0050AACC`, store `0x0050AAD0`); F3610000: c=`0x1377` (load `0x0050AAEA`, store `0x0050AAEE`); F3820000: c=`0x1F37` (load `0x0050AB10`, store `0x0050AB14`); F3830000: c=`0x1FF7` (load `0x0050AB78`, store `0x0050AB7C`) | `0x0050AA10` | group control word 0 [I] | [O] sites; [U] fields |
| `+0x008` | read, then store c | F3410000: c=`0x0777` (load `0x0050AA92`, store `0x0050AA96`); F3510000: c=`0x0777` (load `0x0050AAC0`, store `0x0050AAC4`); F3610000: c=`0x0777` (load `0x0050AADE`, store `0x0050AAE2`); F3820000: c=`0x1F37` (load `0x0050AAFC`, store `0x0050AB04`); F3830000: c=`0x1FF7` (load `0x0050AB6C`, store `0x0050AB70`) | `0x0050AA10` | group control word 1 [I] | [O] sites; [U] fields |
| `+0x158` | W (value 1) | F3410000 (`0x0076CA86`, `str.w r5,[r4,#0x158]`, object base); F3820000 (`0x0076C0EC`, `str.w ip,[r1,#0x158]`, object base) | object pointer `r4`/`r1` | [U] field; first stop in E9291/E9299 | [O] instruction, [O] recorded stop |
| `+0x1A0` | R | F3410000 (`0x00ABD85C`, bit 15 -> struct byte, verifier PASS); F3510000 (`0x00ABD9B8`, `ubfx #15,#1` -> struct byte) | `0x00ABD714` (same reader) | status-like bit 15 [I] | [O] |
| `+0x414` | W (value 1) | F3410000 (`0x0025CEAA`, `str.w r0,[r1,#0x3FC]`, r1 = `0xF3410018`); F3510000 (`0x0025CF0E`, r1 = `0xF3510018`); F3820000 (`0x0025CEB4`, r1 = `0xF3820018`); F3830000 (`0x0025CEE0`, r1 = `0xF3830018`) | `0x0025CE64` | enable of unit 0 [I] | [O] |
| `+0x514` | W (value 1) | F3820000 (`0x0025CEC0`, `str.w r0,[r1,#0xF8]`, r1 = `0xF382041C`); F3830000 (`0x0025CEEC`, r1 = `0xF383041C`) | `0x0025CE64` | enable of unit 1 [I] | [O] |
| `+0x614` | W (value 1) | F3820000 (`0x0025CEC4`, `[0xF382041C+0x1F8]`); F3830000 (`0x0025CEF0`) | `0x0025CE64` | [I] | [O] |
| `+0x714` | W (value 1) | F3820000 (`0x0025CEC8`, `[0xF382041C+0x2F8]`); F3830000 (`0x0025CEF4`) | `0x0025CE64` | [I] | [O] |
| `+0x814` | W (value 1) | F3820000 (`0x0025CECC`, `[0xF382041C+0x3F8]`); F3830000 (`0x0025CEF8`) | `0x0025CE64` | [I] | [O] |
| `+0x914` | W (value 1) | F3820000 (`0x0025CED8`, `[0xF3820900+0x14]`) | `0x0025CE64` | [I] | [O] |
| `+0xA14` | W (value 1) | F3830000 (`0x0025CF04`, `[0xF3830820+0x1F4]`) | `0x0025CE64` | [I] | [O] |
| `+0x41C`, `+0x420` | R | F3410000 (`0x0025D16E` `ldr r5,[r6]`, `0x0025D170` `ldr r6,[r6,#4]`, r6 = `0xF341041C`); F3820000 (`0x0025D1E4` `ldr r6,[r5]`, `0x0025D1E6` `ldr r4,[r5,#4]`, r5 = `0xF382041C`) | debug routine containing `0x0025D156..0x0025D170` and `0x0025D1C4..0x0025D1E6` (entry not decoded [U]) | debug-dump values [I] | [O] |
| `+0x820` | R | F3820000 (`0x0025D2E8`, `ldr.w r5,[sb,#-0xE0]`, sb = `0xF3820900`) | same debug routine, after the `0x0025D2C6` block | [U] | [O] |
| `+0x900`, `+0x910`, `+0x918`, `+0x91C`, `+0x920` | R | F3820000 (`0x0025D30C` `ldr.w r0,[sb]`; `0x0025D316` `[sb,#0x10]`; `0x0025D31E` `[sb,#0x18]`; `0x0025D322` `[sb,#0x1C]`; `0x0025D326` `[sb,#0x20]`; sb = `0xF3820900`, set at `0x0025D2CA..0x0025D2CE`) | same debug routine; `0x0025D30C` value is the gate (`cbz`) | [U] | [O] |
| `+0x018`, `+0x01C`, `+0x020`, `+0x028`, `+0x02C`, `+0x048` | R | F3830000 (`0x0025D35A` `ldr.w r0,[r8]`, `0x0025D35E` `[r8,#4]`, `0x0025D362` `[r8,#8]`, `0x0025D366` `[r8,#0xC]`, `0x0025D352` `[r8,#0x10]`, `0x0025D356` `[r8,#0x30]`; r8 = `0xF3830018`, set at `0x0025D34A..0x0025D34E`) | same debug routine (`0x0025D34A..0x0025D388`) | [U] | [O] |
| `+0x400` | R | F3830000 (`0x0025D38C`, `ldr.w r0,[r8,#0x3E8]`, r8 = `0xF3830018`) | same debug routine | [U] | [O] |

Note: the debug routine's loads from struct bases (`r4`, `r5` before the `0x0025D2C6` block) are RAM accesses and are not
listed here.

## (d) Access sequences in CP code order

1. **Group init (per page):** `0x0050AA10` loops over `0x00E6C7C8` (73 entries, through callees `0x0051EF4C`, `0x005F99A8`,
   `0x005E7D7C`), then performs the `+0x000`/`+0x008` pairs of the five pages (table (c)). Readbacks follow each store.
2. **Enable pass:** `0x0025CE64` (straight-line block from `0x0025CE78`, then loops for other pages). For these five pages
   the writes are in the order: F3410 `+0x414`, F3820 `+0x414..+0x814` and `+0x914`, F3830 `+0x414..+0x814` and `+0xA14`,
   F3510 `+0x414`; the F3610 pair is not written here.
3. **Object-based first touch:** `0x0076CA86` (RdcL0) and `0x0076C0EC` (CamTdl) write `+0x158` of the object's page.
4. **Readers:** `0x00ABD714` reads `+0x1A0` of F3410000 and F3510000 (and other RdcL0 pages).
5. **Debug dump:** the debug routine (`0x0025D156..0x0025D38C`) reads `+0x41C`/`+0x420` of F3410000 and F3820000, the
   `+0x820`/`+0x900..+0x920` words of F3820000 and the `+0x018..+0x02C`/`+0x400` words of F3830000. It only reads.

Reach: `0x0050AA10`, `0x0025CE64`, `0x00ABD714` are not reached statically from any root [census]. **[U]** tasks.

## (e) Polls and waits

- **None on these five pages.** `0x0050AA10` has a 73-entry loop over a table (counter exit) and readbacks; no exit depends
  on a device word. `0x0025CE64`'s later loops read other pages only. The debug routine's `cbz` gates test a value that is
  read once; they do not loop. The census "0 poll candidates" for these pages is consistent with this reading.

## (f) IRQ sources

None identified on these pages. **[U]** the group's IRQ (if any) is not referenced by these functions.

## (g) Minimal model spec (opt-in, fail-closed)

- `0xF3410000` and `0xF3510000`: keep the existing `cp-rdcl0-groups` plain storage (reset 0). Bit 15 of `+0x1A0` reads 0
  (plain storage). `+0x158` is plain storage (write 1 accepted).
- `0xF3610000`, `0xF3820000`, `0xF3830000`: plain 4 KiB storage, reset 0, word access. The `+0x000`/`+0x008` pairs read back
  the stored constant (no merge). The write-1 registers (`+0x414`...`+0xA14`) store the written value. No side effect.
- Unmodelled: field meanings of `+0x000`/`+0x008`/`+0x158`/`+0x1A0`; any interrupt; the object construction that sets
  `+0x158` (E9291 section 9); the debug-dump reads (plain storage returns 0 until written).

## (h) Open questions and needs-runtime probes

1. **[U] Census gap for object-based accesses.** `+0x158` is absent from the census register lists of `0xF3410000` and
   `0xF3820000` (base is an object pointer, not a literal). Other object-based accesses to these pages may exist. A
   reach-closure over the RdcL0 and CamTdl constructors (E9291 section 2, `FUN_0076D154`, `FUN_0076C0B2`) would list them.
2. **Probe p3 (needs-runtime, optional).** Page `0xF3820000`, register `+0x158`, expected: write 1 accepted and read back
   as 1 (after `0x0076C0EC`); CP code `0x0076C0EC`. Already measured as the stop in E9299, so this is a consistency check.
3. **[U] Field meanings** of `+0x000` and `+0x008` (constants `0x1377`, `0x0777`, `0x1F37`, `0x1FF7`). Mechanics only.
4. **[U] F3510000 `+0x158`.** Not measured. Expected to follow F3410000 (same constructor class). Probe if needed.
5. **[U] Debug routine identity.** The entry of the routine containing `0x0025D156..0x0025D38C` is not established here; its
   callers are unknown.
