# Page 0xF3490000: CetusSlvsec link / MPHY block (partial contract, page stays DECODED)

Round 3, static analysis only. Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = offset + `0x108000`). Labels: **[O]** observed, **[I]** inference, **[U]** unknown.

## (a) Identity

- **[O]** The image's own log strings in the accessors name this block: `CetusSlvsecLink::stop timeout.%d` (string at `0x0038E25C`,
  used by the poll function), `CetusSlvsecLink status lane %d:%d cma%X %X sync%X %X`, `CetusSlvsecMphy::initialize Err:
  mInitializedLane=%x initLane=%x`, and per-lane error dumps `err%X %X of%X hdr%X rdy%X stb%X ali%X skw%X` (strings
  `0x0038E384`, `0x0038E3B8`). So the block is the **SLVS-EC link receiver and M-PHY** of the image-sensor interface [I from
  the names].
- Accessors (census, 36 sites, 5 functions): `0x0038E29A` (20 reads: status dump), `0x0096FFA0` (10 writes: lane
  configuration), `0x0096FF64` (4 writes: enable), `0x0038DDB8` (1 write), `0x0038E208` (poll).
- Lane tables: `0x00CC6700` (5 entries, indexed by `[arg+4] <= 4`) and `0x00CC6720` (9 entries); `0xFFFF` when out of range.

## (b) Model status

Unmapped; first touch hits `cp.unmapped`. Not reached statically (reach-summary: `not reached statically`, no roots). The only
caller chain found by image-wide `bl` scan [O]: `0x00390A6E`/`0x00390B6E`/`0x00390D1C` -> `0x0096FECC` (link stop/teardown:
lane config `0x0096FFA0` for both lanes, then the poll `0x0038E208` for lane 1 then lane 0, then `0x0038EFAC`); init
`0x0096FE5C..0x0096FEB2` -> `0x0096FF64` (no caller found for `0x0096FE3C`; it is likely entered through a pointer table [U]).

## (c) Register table (offsets in page; widths 4)

| Offset | Access | Code facts | Accessor | Label |
| --- | --- | --- | --- | --- |
| `+0x600`, `+0x604` | W | both := 1 by the enable function (after `0x0051EF4C(0x94)`) | `0x0096FF64` | [O] |
| `+0x03C`, `+0x13C` | W | := 0xA (written after `0x0051EF4C(0x95)`) | `0x0096FF64` | [O] |
| `+0x6D0` / `+0x6D4` | W | := 1 = **stop request** for lane 0 / lane 1 (`r1 == 0` writes `+0x6D0`, `r1 == 1` writes `+0x6D4`) | `0x0038E208` (store `0x0038E22A`) | [O] |
| `+0x6E0` | R | **poll register**: lane 0 busy = bit 8, lane 1 busy = bit 10 | `0x0038E208` (load `0x0038E23E`) | [O] |
| `+0x608` (base `+0x50` plus `0x5B8`); base `+0x50` plus `0x5D0`/`0x5D8` = `+0x620`/`+0x628` (computed, not in census) | W | lane configuration (mask `0x100` for lane 0 or `0x400` for lane 1 written to `+0x608` per lane) | `0x0096FFA0` | [O] values, [U] meaning |
| `+0x07C..+0x0F8`, `+0x17C..+0x1F8` (stride 4/0x100 groups: `+0x7C`, `+0x80`, `+0x98`, `+0x9C`, `+0xA0`, `+0xB0`, `+0xB4`, `+0xC0`, `+0xF4`, `+0xF8` and the same at `+0x100`) | R | per-lane status dump read for the log (masked with 1, 3 or 0xF) | `0x0038E29A` | [O] reads, [U] fields |
| `+0x4A8`, `+0x4AC`, `+0x5A8`, `+0x5AC` | R | error/count words for the log (masked 1 or 0xF) | `0x0038E29A` | [O] |
| `+0x630`, `+0x66C`, `+0x674`, `+0x67C`, `+0x684`, `+0x608`, `+0x610`, `+0x618` | W | lane/PHY configuration writes | `0x0096FFA0`, `0x0038DDB8` | [O] access, [U] values (computed) |

## (e) Poll

**Stop wait** `0x0038E208` (loop `0x0038E232..0x0038E24E`): after writing the stop request, reads `+0x6E0` up to **201 times**
(`cmp r2,#0xc9`), exits as soon as the lane busy bit (bit 8 for lane 0, bit 10 for lane 1) reads 0, and logs
`stop timeout` and returns after 201 reads otherwise. **Bounded**; plain storage (reads 0) exits at once. [O] The function also
returns immediately when `[ctx+4] > 4`.

## (g) Minimal model spec (opt-in)

Proposed `cp-slvsec`: 4 KiB plain storage, reset 0; `+0x6E0` bits 8 and 10 read 0 (never busy); `+0x6D0/+0x6D4` plain storage.
Not modelled: lane training, status, error counters (the dump reads return 0). Any lane-status polls added later must be
bounded in the image: the only one found is bounded.

## (h) Open

- Callers of `0x0096FE3C`, task ownership and trigger of the stop path `0x0096FECC` [U] (callers `0x00390A6E`,
  `0x00390B6E`, `0x00390D1C` are in the `0x0039xxxx` range, unlabelled).
- Exact bit meanings of the dump registers and the lane configuration values [U]. This page therefore stays DECODED for the
  registers listed here and is **not** promoted to CONTRACT.
- Needs-runtime probe: page `0xF3490000`, register `+0x6E0`, expected: bit 8/10 clear within 201 reads after `+0x6D0/+0x6D4 := 1`;
  CP code `0x0038E23E`.
