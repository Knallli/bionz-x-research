# Family AIF-F300C000-ENABLE: pages 0xF300C000 and 0xF300D000

Worker c4h-aif-b, retry r4, static analysis only. Labels: **[O]** observed in disassembly; **[I]** inference; **[U]** unknown.
Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (VA = file offset + `0x108000`).

Status: **DECODED** (both pages). Accesses are word accesses (`ldr`/`str`) through literal bases, or through a
`page + idx*0x300` base in the table functions of section (c). No loop, no poll, no IRQ in the decoded functions.
CONTRACT is withheld until the caller of `0x00B54FB4` is identified (section h1) and an image-wide literal search is run.

## Instance table

| Page | Model status (read only) | Accessors (VA) | Census register keys | State |
| --- | --- | --- | --- | --- |
| `0xF300C000` | unmapped (no `cp_aif_family` entry; fail-closed at first touch) | `0x00B54E9A`, `0x00B54ECC`, `0x00B54FB4`, `0x00B54F44`, `0x00B54F86`, `0x00B54FC4`, `0x00B54FE0`, `0x00B54FFE`, `0x00B55018`, `0x00B55032`, `0x00B5504C`, `0x00B55066` (section c) | `+0x000` (LOCATED), `+0x004` (DECODED), `+0x008` (DECODED), `+0x00C` (LOCATED); tables at `+0x300`..`+0xA10` (section c3) | DECODED |
| `0xF300D000` | unmapped | `0x00B54EDE` | `+0x000` (LOCATED) | DECODED |

Note: `0x00B54EDE` is the function with the `F300D000` writes and the `F300C00C` accesses (the census lists it for
`0xF300C00C` and `0xF300D000`).

## (a) Identity and evidence

- **[O]** Two adjacent 4 KiB pages with a common block of control bits. Both pages are written by the same function
  family (`0x00B54E9A..0x00B55078`), and `0xF300C000` bit 16 is read by `0x00B54FB4`.
- **[I]** Block identity: an AIF enable/control block next to `0xF300B000` (the AIF port-enable page named in
  `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` around line 4509 and in `a6700-cpjpeg.c`). **[U]** whether `0xF300C000` is
  the same block or a different one; the bit-0 behaviour below does not use the `0xF300B000 + p*0x10` stride.
- No E-record names these pages; identity is inferred from adjacency. Evidence: the disassembly sites below.

## (b) Current model status

- **[O]** `sony-a6700-cp.c` maps neither `0xF300C000` nor `0xF300D000`. First touch goes to `cp.unmapped`
  (fail-closed).

## (c) Register table

Width 4 bytes. All accesses are word accesses (`ldr`, `str`). "RMW" below means a load, an ALU modification of that
value, and a store of the result (a real read-modify-write). A store of an immediate after a load is not an RMW.

### c1. Page `0xF300C000`, offsets `+0x000`, `+0x004`, `+0x008`, `+0x00C`

| Offset | Width | Access sites (ldr / str) | Bits the code tests, sets or clears | Meaning | Accessor function | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x000` | 4 | ldr `0x00B54EA2`, `0x00B54EAA`, `0x00B54EB2`, `0x00B54EBA`, `0x00B54EC2`, `0x00B54ED4`, `0x00B54FBC`; str `0x00B54EB0`, `0x00B54EC0`, `0x00B54EC8`, `0x00B54EDA` | **bit 0**: tested; if set, cleared (`0x00B54EB0`), then set again (`0x00B54EC8`, end value 1). **bit 4**: tested; if set, cleared (`0x00B54EC0`). **bit 0** cleared at stop (`0x00B54EDA`). **bit 16**: read only (`ubfx #16,#1`) by `0x00B54FB4`. | control: bit 0 = enable/start, bit 4 = acknowledge/clear-request; bit 16 = status [I] | `0x00B54E9A` (start, 3 RMW sequences), `0x00B54ECC` (stop, 1 RMW), `0x00B54FB4` (status) | [O] bits and directions, [I] meanings |
| `+0x004` | 4 | ldr `0x00B54F50`, `0x00B54F60`, `0x00B54F6C`, `0x00B54F78`; str `0x00B54F5C`, `0x00B54F68`, `0x00B54F74`, `0x00B54F80` | bits 31:28 replaced by arg0 (`bic #0xF0000000`, `orr ... lsl #28`); bits 25:24 by arg1 (`bfi #0x18,#2`); bit 23 by arg2 (`bfi #0x17,#1`); bits 22:0 by arg3 (`bfi #0,#0x17`). Each field write is a load, ALU step, store. | field write (mechanics only) | `0x00B54F44` (`push`/`pop`, 4 RMW steps) | [O] (verifier PASS, DECODED record) |
| `+0x008` | 4 | ldr `0x00B54F8E`, `0x00B54F9A`, `0x00B54FA6`; str `0x00B54F96`, `0x00B54FA2`, `0x00B54FAE` | bits 4:0 := arg0 (`bfi #0,#5`), bits 12:8 := arg1 (`bfi #8,#5`), bits 20:16 := arg2 (`bfi #16,#5`). | 3 five-bit fields | `0x00B54F86` (3 RMW steps) | [O] bit positions, [I] meanings |
| `+0x00C` | 4 | ldr `0x00B54F12`, `0x00B54F1A`; str `0x00B54F20` | bit 0: tested (`tst #1`, `0x00B54F14`); if clear, set (`orr #1`, `0x00B54F1C`). | enable of the F300C00C unit [I] | `0x00B54EDE` (arg0 == 1 path) | [O] |

### c2. Page `0xF300C000`, fixed-address accessor sites

Function `0x00B54FB4` reads `+0x000` (`0x00B54FBC`) and returns bit 16. No other function in c1 touches `+0x008` except `0x00B54F86`.

### c3. Page `0xF300C000`, indexed tables (`idx` = arg0, valid for `idx <= 2`; `idx > 2` returns 0 or does nothing)

The index scale is `idx * 0x300` (`add.w r0,r0,r0,lsl #1` then `lsls r0,r0,#8`). Byte offsets:

| Base (VA of the literal) | Address | Access | Function (VA) | Sites | Label |
| --- | --- | --- | --- | --- | --- |
| `F300C400` | `F300C400 + idx*0x300` | RMW: bit 0 := arg1 (`bfi #0,#1`) | `0x00B54FC4` | ldr `0x00B54FD6`, str `0x00B54FDC` | [O] |
| `F300C430` | `F300C430 + idx*0x300 + sub*4`, `sub = arg1 <= 0xF` | store of arg2 (`r2`) | `0x00B54FE0` | str `0x00B54FFA` | [O] |
| `F300C300` | `F300C300 + idx*0x300` | load, returned | `0x00B54FFE` | ldr `0x00B55014` | [O] |
| `F300C304` | `F300C304 + idx*0x300` | load, returned | `0x00B55018` | ldr `0x00B5502E` | [O] |
| `F300C308` | `F300C308 + idx*0x300` | load, returned | `0x00B55032` | ldr `0x00B55048` | [O] |
| `F300C30C` | `F300C30C + idx*0x300` | load, returned | `0x00B5504C` | ldr `0x00B55062` | [O] |
| `F300C310` | `F300C310 + idx*0x300` | load, returned | `0x00B55066` | ldr `0x00B5507C` | [O] |

Meaning of the table registers: [U]. The `0x00B54FE0` store and the `0x00B54FC4` RMW use the same `idx` scale.

### c4. Page `0xF300D000`, offset `+0x000`

Function `0x00B54EDE(arg0)` loads `+0x000` once (`ldr r2,[r1]`, `0x00B54EE8`, r1 = `0xF300D000`), then:

| Path | Loads | Stores (value written) | Label |
| --- | --- | --- | --- |
| arg0 == 1 | `0x00B54EF2`, `0x00B54EFA`, `0x00B54F02` (each step re-reads the word) | `0x00B54EF0` (`r2 | 0x10000`, bit 16), `0x00B54EF8` (`| 0x100000`, bit 20), `0x00B54F00` (`| 1`, bit 0), `0x00B54F08` (`| 0x10`, bit 4) | [O] |
| arg0 != 1 | `0x00B54F2A`, `0x00B54F32`, `0x00B54F3A` | `0x00B54F28` (`r2 & ~1`, bit 0 cleared), `0x00B54F30` (`| ~0x10`, bit 4 cleared), `0x00B54F38` (`| 0x10000`, bit 16 set), `0x00B54F40` (`| 0x100000`, bit 20 set) | [O] |

Each path is a chain of RMW steps (the value of each store is the previous load with one bit change). Bits are [O]
(from the `orr`/`bic` immediates); their meanings are [I] at most.

## (d) Access sequences in CP code order

1. **`0x00B54EDE(arg0)`** (F300D000 control). `arg0 == 1`: path 1 of c4, then `0xF300C00C` bit 0 set if clear
   (`0x00B54F0A..0x00B54F20`). `arg0 != 1`: path 2 of c4; the `0xF300C00C` step is skipped (the path ends at `0x00B54F42`).
2. **`0x00B54E9A()`** (F300C000 start, no argument). Test bit 0; if set, clear it; test bit 4; if set, clear it; then set
   bit 0. Result: bit 0 = 1, bit 4 = 0. [O]
3. **`0x00B54ECC()`** (F300C000 stop). Clear bit 0. [O]
4. **`0x00B54F86(arg0, arg1, arg2)`** (F300C008 fields). Three field writes as in c1.
5. **`0x00B54F44(arg0..arg3)`** (F300C004 fields). Field writes as in c1.
6. **`0x00B54FB4()`** (F300C000 status read). Returns bit 16 of `F300C000`. [O]
7. **Table accessors** `0x00B54FC4`, `0x00B54FE0`, `0x00B54FFE`, `0x00B55018`, `0x00B55032`, `0x00B5504C`, `0x00B55066` (section c3).

Reach: none of these functions is reached statically from any root (cpmap reach). **[U]** callers.

## (e) Polls and waits

- **None found** in the decoded functions. They are straight-line or have a single bounded index test (`cmp #2`). No back-branch
  exists in the functions above. The census "0 poll candidates" for these pages is consistent with this reading.
- **Caller-side wait [U].** `0x00B54FB4` returns bit 16 of `F300C000`. The caller and any loop around it are not
  identified; if the caller loops until bit 16 is 1, the model must return 1 after the matching start (section g).

## (f) IRQ sources

None identified in these functions. **[U]** whether bit 16 or bit 4 raises an interrupt; no INTID is referenced here.

## (g) Minimal model spec (opt-in, fail-closed)

- Map `0xF300C000` and `0xF300D000` as plain 4 KiB storage, reset 0, word access. The indexed tables of c3 are inside
  `0xF300C000` (highest used address `0xF300CA6C`, from `0x00B54FE0`).
- Reads return the last written value (plain storage). Bit 16 of `F300C000` is not set by hardware in the model
  (it stays as written), and no other side effect.
- If the caller of `0x00B54FB4` is found to poll bit 16, the model must make bit 16 follow the start sequence
  (set when bit 0 is set and the start sequence has run) or the poll never ends; see probe (h1).
- Unmodelled: the meaning of every bit, the `0xF300B000` relation, and any interrupt.

## (h) Open questions and needs-runtime probes

1. **Probe p1 (needs-runtime).** Page `0xF300C000`, register `+0x000` bit 16, expected: the caller of `0x00B54FB4`
   reads bit 16 only after `0x00B54E9A` (start) has run and the caller then proceeds without a loop; CP code
   `0x00B54FB4`. Question: is there a loop around `0x00B54FB4`? Static census: none in this page; caller unknown.
2. **Probe p2 (needs-runtime).** Page `0xF300D000`, register `+0x000`, expected: bits 16 and 20 set after `0x00B54EDE(1)`,
   bits 0 and 4 set; after `0x00B54EDE(0)` bits 0 and 4 clear, bits 16 and 20 set; CP code `0x00B54EDE`.
3. **[U]** Relation of `F300C000` to the AIF port-enable page `F300B000` (see section a).
4. **[U]** Field meanings of `+0x008` and `+0x00C`, and of the c3 table registers.
5. **[U] Image-wide literal search.** The accessors above were found from the census and the decoded base literals; a
   full search for the `F300C`/`F300D` base literals (movw/movt and movs+movt forms) is not recorded here.
