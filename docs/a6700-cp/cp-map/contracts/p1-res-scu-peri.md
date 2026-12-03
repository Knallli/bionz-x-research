# CP P1 pages: RES, SCU and PERI device pages (worker c4h-res, round 4; retry applied, see worker `retry-res.json`)

Static analysis only (no emulator run, no camera, no USB). Image `cpapp-b.bin`
(SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, VA = file offset + `0x108000`,
image end `0x1200000`). Labels: **[O]** observed in the disassembly or a recorded run; **[I]** inference;
**[U]** unknown. Worker file: [../../../../artifacts/analysis/cpmap/workers/r4/c4h-res.json](../../../../artifacts/analysis/cpmap/workers/r4/c4h-res.json).

Companions: [f1247000-disp-pair.md](f1247000-disp-pair.md) (pair of `0xF1246000`), [f13a8000-chan-ctl.md](f13a8000-chan-ctl.md),
[f1388000-scu.md](f1388000-scu.md). The GIC page `0xF13A1000` was already decoded and verified (SGI registers, census
item `0xF13A1000+0xF00`) and is not repeated here.

## Summary for the simulator developer

1. **The only poll on these pages is bounded.** The `0xF1248000`/`0xF1248100` channel pair is waited on with a
   bit-25 poll of `+0x008` capped at 10 001 reads (section `0xF1248000`). The census "poll candidates" on this page
   (67 rows) are mostly read-modify-write sites, not waits; they are listed as false positives below.
2. **No IRQ source is identified on these pages.** The PL011 interrupt mask at `0xF1000038` (ARM, port-indexed)
   is set and cleared by two helpers; the INTIDs of those interrupts are not decoded here.
3. **Byte access matters.** `0xF1280420` (state byte, expected value 2, then written 3) and the four byte
   registers of `0xF128C080..0xF128C098` are accessed with `ldrb`/`strb`; a word model would be wrong.
4. **`0xF500E000` is written once to 2** in a gated start path (`0x00BA9332`), together with four stores into the
   AIF/SCU range that were already known from the AV-CAM work. [O] The same stores exist in this image.
5. **`0xF138A000` is a block of plain storage, guarded stores and indexed families, with no poll**: 27 `movw`/`movt` base sites in 26 accessor entry points (union of two static scans; see the page section). The read-only status words `+0x500..+0x50C` are read by a `tbb` reader and by four single loads. Guards: arg0 <= 3 for the `+0x010` store, the 13 indexed families and the reader.

## Census corrections recorded here

- **[O] `0xF1248100` is the second channel of the same table, not a second page.** The pointer table at
  `0x00DC7900` holds `0xF1248000`, `0xF1248100`, `0xF4800300`, `0xF4800800`, `0xF4800900`. The channel loop at
  `0x0038E3EC` uses entries 0 and 1 (its nibble mask selects the channel). The second channel's registers are
  therefore at `page + 0x100 + offset` (for example bit 25 of `0xF1248108`). The census keys for `+0x100..+0x1FF`
  on this page are absent; that is an accessor-discovery gap, not evidence that they are unused.
- **[O] The census "poll candidates" at `0x0038E494`, `0x0038E49A`, `0x0038E50A`, `0x0038E512`, `0x0038E6CE`
  (bit 25 only, see below), `0x0038E70A`, `0x0038E712`, `0x0038E72C`, `0x0038E732`, `0x0038E74A`, `0x0038E750`,
  `0x0038ED12`** are read-modify-write sequences (`ldr`, `orr`/`bic`/`bfi`, `str`) with no loop back-edge.
  The only wait in these functions is at `0x0038E6CE`.
- **[O] `0xF1030000` is the GPIO port-19 block ("GPIOINT")**, not an RDATA register. The GPIO port array is `0xF101D000 + 0x1000*port` (QEMU model at `sony-a6700-cp.c:4733`). The port-19 branch of the dump `0x00626AE4` reads `+0x000/+0x010/+0x020/+0x030/+0x050` and prints INV, TTS, HE, LE, OEMASK with the format at `0xFD0E16` (round 4 correction: the earlier cite `0xFD0E20` is the string tail). The generic dump labels DIR, RDATA, INEN, PORTSEL, WDATA belong to the other ports. The earlier census row "RDATA at `+0x10`" is withdrawn for this page.

---

## Page 0xF1246000 (channel 1 of the output pair) - LOCATED

- **Identity [I]:** the second channel of the `0xF1246000/0xF1247000` output pair (see companion). Same 5-register
  layout (`+0x000`, `+0x004`, `+0x008`, `+0x00C`, `+0x010`).
- **Model:** unmapped; first touch hits `cp.unmapped` (fail-closed).
- **Registers:** not re-decoded here; the accessors are the pair's (`0x00723D28`, `0x007241B0`, `0x00724028`,
  `0x0072427A`, `0x0023128C`, `0x00231368`), which the companion contract already documents as DECODED-partial.
  Census keys stay LOCATED.
- **Polls/IRQ:** none found in the pair's accessors (companion section (e)).
- **Open:** the companion's own open items (`0x00724028`, `0x00231368`).

## Page 0xF1248000 (channel block pair, module open/close) - DECODED

- **Identity [O]:** two per-channel device blocks, `0xF1248000` and `0xF1248100`, taken from the pointer table
  `0x00DC7900` (entries 0 and 1). The owner is the module open/close function `0x0038E3EC` (Thumb, 539
  instructions). The function also pulses SCU `0xF1388004`/`0xF1388314` (bits 21 and 20), which belongs to the
  SCU page contract, not to this page.
- **Model:** unmapped (fail-closed). Reach: not reached statically from any root (cpmap_query).
- **Register table (channel base `B` = `0xF1248000` or `0xF1248100`, offsets below are relative to `B`):**

| Offset | Width | Access | Bits and constants | Meaning | Accessor / site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x000` | 4 | RMW | enable path: bit 7 set (`orr #0x80`), bit 5 set; disable path: bits 7 and 5 cleared; bits 11:9 field set to `0x2` or `0x4` (`0x200`/`0x400`, selected by the arg-0 value 1); bit 15 set (`orr #0x8000`) in the second pass | channel enable/mode word [I] | `0x0038E4B6..0x0038E4F4`, `0x0038E506..0x0038E512`, `0x0038E72C..0x0038E732` | [O] bits, [I] meaning |
| `+0x008` | 4 | R, RMW | **bit 25 tested (poll, see (e))**; bit 23 cleared (`bic #0x800000`, `0x0038E74A..0x0038E750`); bit 23 set in the enable pass (`0x0038E494..0x0038E49A`, `orr #0x800000`) | bit 25 = channel-ready status [I]; bit 23 = channel run/config [I] | `0x0038E6CE` (read, test), `0x0038E494`, `0x0038E74A` | [O] bits, [I] meaning |
| `+0x00C` | 4 | RMW | not decoded further (census poll row at `0x0038EA70/0x0038ED12` is RMW) | [U] | `0x0038EA70`, `0x0038ED12` | [U] |
| `+0x02C` | 4 | RMW | bits 13:6 := `0x40` (enable) or `0x42` (disable), `bfi #6,#8` | channel timing/size field [I] | `0x0038E4D2`, `0x0038E4FC` | [O] bits, [I] meaning |
| `+0x0FC` | 4 | RMW | bit 0 set (`orr #1`) for each enabled channel | channel start/go bit [I] | `0x0038E70A..0x0038E712` | [O] bit, [I] meaning |

Other offsets of this page (`+0x040`, `+0x048`, `+0x04C`, `+0x050`, `+0x054`, `+0x0C0`, `+0x0C4`, `+0x0C8`, `+0x0D0`,
`+0x0D8..0x0E8`) appear in the census with accessor functions `0x0038EA70` and `0x0038EFAC` that were not decoded in
this round: [U].

- **(d) Access order (`0x0038E3EC`, from its entry):** SCU open pulse; delay helper `0x00BD1726`; bit-25 poll of each enabled channel (`0x0038E6B4..0x0038E6DA`); then the RMW loops
  `0x0038E486..0x0038E4A0` (enable), `0x0038E4AC..0x0038E518` (per-channel `+0x000/+0x02C`), `0x0038E6FE..0x0038E71A`
  (`+0x0FC` go), `0x0038E720..0x0038E738` (`+0x000` bit 15), `0x0038E73E..0x0038E756` (`+0x008` bit 23 clear).
  The function's caller is not in the reach graph [U].
- **(e) Polls and waits:**

| Loop | VAs | Exit | Bounded | Value a model must return | Plain storage read-back |
| --- | --- | --- | --- | --- | --- |
| **channel ready poll** | `0x0038E6B4..0x0038E6DA` (read at `0x0038E6CE`) | `tst +0x008, #0x2000000`; `bne` exit when bit 25 set | **Yes**: counter `r5 = 0x2711` (10 001 iterations per channel), one loop per channel with the enable nibble set | bit 25 = 1 within 10 001 reads of `+0x008` | reads 0 -> 10 001 iterations, then `bl 0x00B287B4` (log/error call [I]), then the function continues; the co-sim does not hang here |

  Wait-to-start helper `0x00BD1726` (called before the poll, `0x0038E696`) is a timer helper [I]; its return
  value is logged only when non-zero.

- **(f) IRQ sources:** none identified on this page. [U] whether the channel raises an interrupt.
- **(g) Minimal model spec (opt-in, fail-closed):**
  1. Map `0xF1248000..0xF1248FFF` and `0xF1248000+0x100..` (second channel) as 32-bit storage (word access only; a byte access is an error).
  2. `+0x008` bit 25 reads 1 once the channel's `+0x0FC` bit 0 has been written 1 (or 1 by default if the model
     does not care about readiness); default 0 is also acceptable because the wait is bounded and only logs.
  3. All other bits are plain read-back storage.
  4. Not modelled: the output engine, the `+0x0D8..+0x0E8` group, and the `0x0038EA70/0x0038EFAC` paths.
- **(h) Open items:** `+0x00C`, `+0x040..+0x0E8` semantics; the second-channel register range `+0x100..+0x1FF`
  (accessor discovery gap); the caller of `0x0038E3EC` and whether it runs before the co-sim's next stop. Runtime probe
  (needs-runtime, not run): page `0xF1248000`, register `+0x008`, expected bit 25 = 1 after `+0x0FC` bit 0 written, CP
  code `0x0038E6CE`.

## Page 0xF1280000 (state byte at `+0x420`) - DECODED

- **Identity [I]:** a RES block with one byte-wide state field at `+0x420`. The accessor is `0x00587320`
  (Thumb), entered only with argument 2 (`cmp r0,#2`, `0x0058732A`).
- **Model:** unmapped (fail-closed). Reach: not reached statically.

| Offset | Width | Access | Bits and constants | Meaning | Site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x420` | **1 (byte)** | R, then W | reads `ldrb`, tests bits 1:0 against 2 (`and #3; cmp #2; beq`); if not 2, logs the value and continues; then writes `3` (`strb`) unconditionally | state byte: expected 2 on entry, then 3 [I] | `0x0058737E..0x0058739C` | [O] |

- **(e) Polls:** none (no loop; the census "0 poll candidates" is correct). A model must return 2 on the first read
  only if the code path is to skip the log; any other value only causes a log line and the write of 3 still happens.
- **(g) Model spec:** byte-wide storage at `0xF1280420`, reads return the last written value (default 0). No IRQ.

## Page 0xF1284000 - LOCATED

- **Identity:** RES page, one register `+0x2D8`, written once in `0x005897FC` (Thumb, 144 instructions). The function
  starts with a call `0x005DDBD4` (argument `0x54`) and a loop with calls `0x005DD8FC` and `0x005F6DEC`; only the
  head was read. [U] meaning and value. Not decoded.

## Page 0xF128C000 (byte block at `0xF128C080`) - DECODED

- **Identity [O]:** the base is `0xF128C080` (`movw r5,#0xC080; movt r5,#0xF128` in `0x00587320`). Census page
  `0xF128C000` holds the registers `+0x080..+0x098`. Accessor functions `0x00587320` (init path, arg 2) and
  `0x00587408` (not decoded here; census 6 read/write sites on this page), `0x0022BFA0` (1 site, not decoded).
- **Model:** unmapped (fail-closed).

| Offset | Width | Access | Bits and constants | Meaning | Site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x080` | 1 | W | value `0x69` (`strb`) | command/channel tag byte [U] | `0x0058733C` | [O] |
| `+0x084` | 1 | W, R | written with the return value of `0x0061147C(0, arg)`; read back at `0x005873A6` as the second argument of the log call | status/result byte [I] | `0x00587346` (W), `0x005873A6` (R) | [O] |
| `+0x090` | 1 | R | read at `0x005873A0`, combined into the log value (`orr r2,r0,r1,lsl #8` with `+0x094`) | field byte [U] | `0x005873A0` | [O] |
| `+0x094` | 1 | R | read at `0x0058739E` (combined as above) | field byte [U] | `0x0058739E` | [O] |
| `+0x098` | 1 | W | value `1` (`strb`) | enable/ready byte [I] | `0x00587352` | [O] |

- **(e) Polls:** none. `0x0061147C` is a call with the arg `r1 = 0`, not a poll loop [I].
- **(g) Model spec:** byte-wide plain storage over `0xF128C080..0xF128C09F`, read-back of the last written value, default 0.
  Byte width only; a word write to these bytes is an error. No IRQ.

## Page 0xF138A000 (plain-storage block with guarded and indexed accessors) - DECODED

- **Identity [U]:** the block at `0xF138A000`. The E9510 label "SCU (wait-set polls, RESET set/clear)" is not confirmed: no poll and no RESET set/clear pattern appears at any site below.
- **Scan (round 4 retry, static, no emulator):**
  1. Function-list scan (`scratch-r4-retry/scan_r4.py`, output `scan_r4_out.json`): every instruction of the 48,717 Ghidra functions with a mode (4 ambiguous skipped) is decoded in its own mode. `movw`/`movt` pairs and literal-pool loads give 22 base sites with value `0xF138A...`.
  2. Raw pair scan of the whole image (`scan_raw.py`, output `scan_raw_out.json`): `movw Rd` followed by `movt Rd` within three instructions, with no other write to `Rd` in between, gives 27 base sites.
  - The union is **27 base-materialisation sites** (`movt` addresses), all Thumb. Scan 1 is a subset of scan 2. The verifier's "nine accessors" is wrong.
- **Accessor entry points: 26.** 21 are Ghidra function entries. 5 are not in the Ghidra list (`0x00BCDAD4`, `0x00BCDAE0`, `0x00BCDAEC`, `0x00BCDB30`, `0x00BCDB92`); each follows a `bx lr` or `pop {..., pc}` in the disassembly.

Constant-offset sites (ldr/str sites only; base `F138A000` unless noted):

| Offset | Width | Access | Entry | Guard | Meaning | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x000` | 4 | W: `str r0,[r1]` at `0x00BCDADC` | `0x00BCDAD4` | none | arg0 stored | [O] site, [U] meaning |
| `+0x008` | 4 | W: `str r0,[r1]` at `0x00BCDAE8` | `0x00BCDAE0` | none | arg0 stored | [O] site, [U] meaning |
| `+0x00C` | 4 | W: `str r0,[r1]` at `0x00BCDAF4` | `0x00BCDAEC` | none | arg0 stored | [O] site, [U] meaning |
| `+0x010` | 4 | W: `str r0,[r1]` at `0x00BCDB04` | `0x00BCDAF8` | `cmp r0,#3` (`0x00BCDAF8`), `bhi 0x00BCDB06` (`0x00BCDAFA`): the store runs only when arg0 <= 3 | arg0 stored | [O] guard, [U] meaning |
| `+0x010` | 4 | R: `ldr r0,[r0]` at `0x00BCDB10` | `0x00BCDB08` | none | value returned | [O] site, [U] meaning |
| `+0x014` | 4 | W: `str r0,[r1]` at `0x00BCDB1C` | `0x00BCDB14` | none | arg0 stored | [O] site, [U] meaning |
| `+0x014` | 4 | R: `ldr r0,[r0]` at `0x00BCDB28` | `0x00BCDB20` | none; `and r0,r0,#1` at `0x00BCDB2A` returns bit 0 | bit 0 read | [O] |

Indexed families. Thirteen entries share one shape: a `cmp r0,#3` / `bhi` guard on arg0, a base `B` built by `movw`/`movt`, and an access at `B + (arg0 << 8)` (`lsls r0,r0,#8`, then `[Rb, r0]`). `B` runs from `F138A100` to `F138A130` in steps of 4 (13 values):

| Base `B` | Entry | Access | Kind |
| --- | --- | --- | --- |
| `F138A100` | `0x00BCDB30` | `str r1,[r2,r0]` at `0x00BCDB3E` | W |
| `F138A104` | `0x00BCDB42` | `str r1,[r2,r0]` at `0x00BCDB50` | W |
| `F138A108` | `0x00BCDB54` | `str r1,[r2,r0]` at `0x00BCDB64` (value `uxtb r1,r1` at `0x00BCDB5E`) | W |
| `F138A10C` | `0x00BCDB68` | `str r1,[r2,r0]` at `0x00BCDB7A` | W |
| `F138A110` | `0x00BCDB7E` | `str r1,[r2,r0]` at `0x00BCDB8E` | W |
| `F138A114` | `0x00BCDB92` | `str r1,[r2,r0]` at `0x00BCDBA4` (value `bic r1,r1,#0xF` at `0x00BCDB9C`) | W |
| `F138A118` | `0x00BCDBA8` | `ldr r0,[r1,r0]` at `0x00BCDBB6` | R |
| `F138A11C` | `0x00BCDBBE` | `ldr r0,[r1,r0]` at `0x00BCDBCC` | R |
| `F138A120` | `0x00BCDBD4` | `ldr r0,[r1,r0]` at `0x00BCDBE2` | R |
| `F138A124` | `0x00BCDBEA` | `ldr r0,[r1,r0]` at `0x00BCDBF8` | R |
| `F138A128` | `0x00BCDC00` | `ldr r0,[r1,r0]` at `0x00BCDC0E` | R |
| `F138A12C` | `0x00BCDC16` | `ldr r0,[r1,r0]` at `0x00BCDC24` | R |
| `F138A130` | `0x00BCDC2C` | `ldr r0,[r1,r0]` at `0x00BCDC3A` | R |

The guard (`cmp r0,#3` / `bhi`) is present at each of the 13 entries (checked by halfword). Index values 0..3 therefore reach `B`, `B+0x100`, `B+0x200`, `B+0x300`. All accesses are 32-bit.

Read-only status words `+0x500..+0x50C`:

- Reader `0x00552674`: `cmp r0,#3` / `bhi` (`0x00552674`, `0x00552676`; `movs r0,#0` at `0x0055268C` for index > 3), then `tbb [pc,r0]` (`0x00552680`) with base `F138A500` (`movw/movt` at `0x00552678`, `0x0055267C`). Cases: `ldr r0,[r1]` at `0x00552688` (+0x500), `ldr r0,[r1,#4]` at `0x00552690` (+0x504), `ldr r0,[r1,#8]` at `0x00552694` (+0x508), `ldr r0,[r1,#0xC]` at `0x00552698` (+0x50C).
- Single loads at entries `0x00BCDC42`, `0x00BCDC4E`, `0x00BCDC5A`, `0x00BCDC66`: `ldr r0,[r0]` at `0x00BCDC4A` (+0x500), `0x00BCDC56` (+0x504), `0x00BCDC62` (+0x508), `0x00BCDC6E` (+0x50C).
- No store to `+0x500..+0x50C` appears in either scan.

Entry `0x0055269C` (not a site of the table above): `cmp r0,#3` / `bhi` (`0x005526A0`, `0x005526A6`), then `add.w r0,r1,r0,lsl #8` (`0x005526AC`, `r1 = F138A510`), then `ldr r0,[r0,r2]` at `0x005526B4` with `r2 = 0xFFFFFBF0`. The address is therefore `F138A100 + (arg0 << 8)`, the same family as above. The join at `0x005526FE` is reached from several paths, one of which passes `adds r1,#0x28` at `0x005526FC`; it is not decoded here and no site in it is cited.

- **(e) Polls:** none (no loop in any entry). **(f) IRQ:** none.
- **(g) Model spec:** word-access storage only. Plain 4-byte storage at `F138A000..F138A014` (read-back of the last write; `+0x014` read returns bit 0 only as the code does). Plain storage over the 13 families at `F138A100..F138A433` (index 0..3 in steps of `0x100`). The `F138A114` family masks bits 3:0 and the `F138A108` family keeps 8 bits, as in the code. Read-only `F138A500..F138A50F`, default 0 (no writer seen).
- **(h) Open:** identity (E9510 label); callers of the 26 entries (reach not computed here); the source of `+0x500..+0x50C` [U]; the `0x005526FE` join.

## Page 0xF13A1000 (GIC distributor) - DECODED (already verified; cross-reference)

Census item `0xF13A1F00` (GICD_SGIR) is DECODED and verifier PASS. Not repeated.

## Page 0xF13B1000 (table-initialising block) - DECODED (partial)

- **Identity:** `0x010A8078` (ARM, 16 sites) loads the base `0xF13B1FFF` from a literal (`0x010A8180`) and uses
  negative offsets: `+0x000` (`0xF13B1000`) and `+0x004` (`0xF13B1004`). The rest of the function writes RAM tables
  through pointers in the literal pool; those stores are not device writes [I].
- **Model:** unmapped (fail-closed).

| Offset | Width | Access | Bits and constants | Meaning | Site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x000` | 4 | W | value 0 (`str r1,[r2,#-0xFFF]` with `r1 = 0`) | clear/reset word [I] | `0x010A8090` | [O] |
| `+0x004` | 4 | R | bits 4:0; loop count = ((bits 4:0) + 1) x 32 (`and #0x1F; add #1; lsl #5`) | size field of a table clear [I] | `0x010A8080..0x010A8088` | [O] bits, [I] meaning |
| `+0x100..+0x41C` | 4 | W/R | not decoded (census: single accessor sites) | [U] | `0x010A8078`, `0x010A81E8` | [U] |

- **(e) Polls:** none. **(f) IRQ:** none. **(g) Model spec:** plain storage; `+0x004` returns the written value; `+0x000` reads back 0.

## Page 0xF13B2000 - LOCATED

- **Identity:** three census registers (`+0x000` R/W, `+0x004` W, `+0x00C` R) via `0x010A8078` (3 sites) and
  `0x010A81E8` (1 site). Not decoded in this round. [U].

## Page 0xF500E000 (single start word) - DECODED

- **Identity:** the write to `0xF500E000` is part of a start routine `0x00BA9332` (Thumb). The routine calls
  `0x00BB749E`; when it returns 1 and the byte at `0x02267732` is 0, it writes `0xF3015000 = 1`,
  `0xF3000338 = 0xFFFF`, `0xF3010304 = 0xFFFF`, `0xF3010344 = 0xFFFF`, `0xF500E000 = 2`, then sets the byte at
  `0x02267732` to 1. [O] The same four AIF/SCU stores are in the AV-CAM mapping (E7004, same function shape); they
  belong to the AIF pages, not to this page.
- **Model:** unmapped (fail-closed). Reach: from task `0xB1` at depth 3 (census).

| Offset | Width | Access | Value | Meaning | Site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x000` | 4 | W | `2` | start/mode word [I] | `0x00BA937A` | [O] |

- **(e) Polls:** none. **(f) IRQ:** none. **(g) Model spec:** plain 4-byte storage; a read returns the last value written.

## Page 0xF5A02000 (ARM, configuration words) - DECODED (partial)

- **Identity:** the base `0xF5A02000` is the literal of `0x0109E7F8` (`0x0109E810`) and of `0x0109E814` (literal
  `0x0109E848`, both verified). Census reads at `+0x900..+0xA00` are in functions not decoded here.
- **Model:** unmapped (fail-closed).

| Offset | Width | Access | Value | Meaning | Site (function) | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x804` | 4 | W | `0x11` | config word [U] | `0x0109E800` (`0x0109E7F8`) | [O] |
| `+0x80C` | 4 | W | `0x111` | config word [U] | `0x0109E808` (`0x0109E7F8`) | [O] |
| `+0x810` | 4 | W | `0x11` | config word [U] | `0x0109E838` (`0x0109E814`) | [O] |
| `+0x814` | 4 | W | `0x11` | config word [U] | `0x0109E82C` (`0x0109E814`) | [O] |
| `+0x818` | 4 | W | `1` | config word [U] | `0x0109E83C` (`0x0109E814`) | [O] |
| `+0x81C` | 4 | W | `1` | config word [U] | `0x0109E830` (`0x0109E814`) | [O] |
| `+0x820` | 4 | W | `0x111` | config word [U] | `0x0109E840` (`0x0109E814`) | [O] |
| `+0x824` | 4 | W | `0x111` | config word [U] | `0x0109E834` (`0x0109E814`) | [O] |

- **(e) Polls:** none. **(f) IRQ:** none.
- **(g) Model spec:** plain 4-byte storage. The `0x0109E814` function calls `0x0109E7F8` first, so both sets are written
  together in the start path. Other `+0x900..+0xA00` words (census DECODED for `+0x800`, `+0x808`, `+0x918`,
  `+0xA00`, `+0x804`, `+0x80C`) are the census rows [O] and are not re-decoded here.
- **(h) Open:** meaning of the `0x11`/`0x111`/`1` patterns [U]; the caller of `0x0109E814`.

## Page 0xF5A03000 (ARM, configuration and read words) - DECODED (partial)

- **Identity [I]:** the page is referenced through three base literals, each checked in the disassembly:
  - `F5A03000` at `0x0109F0B0`, loaded by `ldr r3,[pc,#0x14]` at `0x0109F094`.
  - `F5A03200` at `0x0109EEF4`, loaded by `ldr r3,[pc,#0x14]` at `0x0109EED8` (the base is `F5A03200`, so the offsets below are `+0x50` and `+0x58` from it, which are `+0x250` and `+0x258` from the page).
  - Two thunk literals, not decoded: `F5A03044` at `0x0109EEC8` (thunk `0x0109EEC0`: `ldr r0,[pc]`, `b 0x0109EBC4`) and `F5A03228` at `0x0109EED4` (thunk `0x0109ECC`: `ldr r0,[pc]`, `b 0x0109EE84`).
- **Model:** unmapped (fail-closed).

| Offset | Width | Access | Value / bits | Meaning | Site (function) | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x100` | 4 | W: `str r2,[r3,#0x100]` at `0x0109F09C` (`r2 = 1` from `0x0109F098`) | `1` | enable/start word [I] | `0x0109F094` | [O] |
| `+0x110` | 4 | R: `ldr r2,[r3,#0x110]` at `0x0109F0A0`; W: `str r2,[r3,#0x110]` at `0x0109F0A8` | bit 0 set (`orr #1` at `0x0109F0A4`) | enable bit, RMW [I] | `0x0109F094` | [O] |
| `+0x250` | 4 | R: `ldr r2,[r3,#0x50]` at `0x0109EEDC` (base `F5A03200`); value stored to the caller's pointer `r0` by `str r2,[r0]` at `0x0109EEE0` | full word | field [U] | `0x0109EED8` | [O] |
| `+0x258` | 4 | R: `ldr r3,[r3,#0x58]` at `0x0109EEE4` (base `F5A03200`); `ubfx r3,r3,#0,#20` at `0x0109EEE8`; stored to the caller's pointer `r1` by `str r3,[r1]` at `0x0109EEEC` | bits 19:0 | field [U] | `0x0109EED8` | [O] |

- **(e) Polls:** none. `0x0109F094` is straight-line to `bx lr` at `0x0109F0AC`; `0x0109EED8` is straight-line to `bx lr` at `0x0109EEF0`.
- **(f) IRQ:** none identified.
- **(g) Model spec:** plain 4-byte storage. `+0x100` and `+0x110` are read-back storage with the bit-0 RMW. `+0x250` and `+0x258` are read-only, default 0 (the second value is masked to 20 bits by the code).
- **(h) Open:** meaning of the words [U]; the callers of `0x0109EED8` and `0x0109F094` (not in the reach graph); the thunk targets `0x0109EE84` and `0x0109EBC4` (not decoded; they receive `F5A03228` and `F5A03044` in `r0`). Withdrawn from round 4: the "9 writes in `0x0109EEF8`" claim. `0x0109EEF8` is the prologue of a separate function (`stmdb sp!`), not part of this page's code.

## Page 0xF8100000 (PCIe loader/DMAC, first word) - DECODED

- **Identity:** the literal `0xF8100000` (verified at `0x0109E490`) is the base of `0x0109E40C` (ARM), a
  PCIe loader/DMAC programming routine (E9239 range label). Verified only for the single word below.
- **Model:** unmapped (fail-closed).

| Offset | Width | Access | Value | Meaning | Site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x0CC` | 4 | W | `0` | clear word [I] | `0x0109E424` | [O] |

- **(e) Polls:** none. **(f) IRQ:** none. **(g) Model spec:** plain storage.

## Page 0xF811E000 (PCIe loader/DMAC, descriptor pair) - DECODED

- **Identity:** base `0xF811E700` = `0xF811E000 + 0x700` after `add r4,#0x1E000` (from `0xF8100000`) and `add r4,#0x700`
  in `0x0109E40C` (verified: `0x0109E454`).
- **Model:** unmapped (fail-closed).

| Offset | Width | Access | Value | Meaning | Site | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x700` | 4 | W | argument 0 (`sb`) | descriptor word 0 [U] | `0x0109E458` | [O] |
| `+0x704` | 4 | W | argument 1 (`r8`) | descriptor word 1 [U] | `0x0109E45C` | [O] |

- The helper `0x0109E350` operates on RAM words passed through the stack (not device registers); a stack/ring index
  update with `bic #0x1F`, `add #0x20` [I]. Not device access.
- **(e) Polls:** none. **(f) IRQ:** none. **(g) Model spec:** plain storage for both words.

## Page 0xF1000000 (PL011-style port array, interrupt mask at +0x038) - DECODED (partial)

- **Identity [I]:** port array `F1000000 + (port << 12)`. The port index is read from RAM word `0x019EA014`: `ldr r1,[r1]` at `0x00152248` (set helper `0x00152238`) and at `0x0015226C` (clear helper `0x0015225C`). The value of that RAM word is [U].
- **Model:** partial (PL011 for port 0 only; `sony-a6700-cp.c:4467`).
- **Function mode:** both helpers are ARM functions in the Ghidra function list. An earlier claim that Thumb decode is invalid here is withdrawn; it was not needed.

| Offset | Width | Access | Bits | Meaning | Site (function) | Label |
| --- | --- | --- | --- | --- | --- | --- |
| `+0x038` (IMSC, port block) | 4 | RMW set: `ldr r1,[r2,r1,lsl #12]!` at `0x0015224C`, `orr r0,r1,r0` at `0x00152250`, `str r0,[r2]` at `0x00152254` | `IMSC |= arg0` | interrupt-mask set [I] | `0x00152238` | [O] |
| `+0x038` (IMSC, port block) | 4 | RMW clear: `ldr r1,[r2,r1,lsl #12]!` at `0x00152270`, `bic r0,r1,r0` at `0x00152274`, `str r0,[r2]` at `0x00152278` | `IMSC &= ~arg0` | interrupt-mask clear [I] | `0x0015225C` | [O] |

Other offsets on this page were materialised by the scans (union 15 sites on the page, Thumb and ARM) but not decoded in this round: `+0x004` (`0x00151E74`, `0x001522AC`), `+0x018` (`0x00151FE8`, `0x0015219C`, `0x001521C8`, `0x001521F8`, `0x00152304`; loads at `0x00152024`, `0x0015204C`, `0x00152070` in `0x00151FA8`), `+0x03C` (`0x00152224`), `+0x028` and `+0x02C` (Thumb function `0x00BDF21E`, `ldrh.w`/`strh.w`), `+0x044` (`0x0015228C`, `str r0,[r1,r2]` with port shift, `0x00152298`), and `+0x048` (Thumb function `0x00BDF398`). Their register meanings are [U].

- **(e) Polls:** none. **(f) IRQ:** the mask controls the UART interrupts; the INTIDs are not decoded here [U].
- **(g) Model spec:** only if the model needs the mask: standard PL011 IMSC (already modelled for port 0); other ports need the RAM index to be known. The RAM index value is [U].

## Page 0xF101D000 (GPIO port array) - DECODED (partial)

- **Identity:** GPIO port array `0xF101D000 + 0x1000*port`, modelled (`sony-a6700-cp.c:4733`).
- **New in this round:** port 0 `+0x038` is written with the constant `3` (plain store) in `0x00C037E2`, after the
  store of its argument to SCU `0xF540B000` (not this page). [O] Meaning [U] (function select word or enable).
- **Read-only dump:** the GPIO dump `0x00626AE4` reads the ports other than 19 at `+0x00/+0x10/+0x20/+0x30/+0x40`
  (loop `0x00626B54`), each gated by the struct word `[arg0 + 4]` (`0xFF` or the port number). Port 19 has its own
  branch (see `0xF1030000`). [O]
- **Polls:** none. **IRQ:** none decoded.

## Page 0xF1030000 (GPIO port 19, "GPIOINT" block, read-only dump) - DECODED (read-only)

- **Identity [O]:** port 19 of the GPIO array `F101D000 + 0x1000*port`. The port-19 branch of the dump function `0x00626AE4` builds `F101D000` (`movw` at `0x00626CD4`, `movt` at `0x00626CDC`) and loads the block base as `0x13000` (`mov r0,#0x13000` at `0x00626CD8`). The branch prints the title "-- GPIOINT Setting ----------" (string referenced at `0x00626CCC`).
- **Model:** unmapped (fail-closed).

Reads, all in `0x00626AE4` (ARM), port-19 branch:

| Offset | Width | Access | Field | Format argument | Site |
| --- | --- | --- | --- | --- | --- |
| `+0x000` | 4 | R: `ldr r4,[r1,r0]` (`r1 = F101D000`, `r0 = 0x13000`) | INV | arg 1 (`mov r1,r4` at `0x00626D0C`) | `0x00626CE0` |
| `+0x010` | 4 | R: `ldr r2,[r0]` (`r0 = F1030010`) | TTS | arg 2 (`r2` unchanged) | `0x00626CEC` |
| `+0x020` | 4 | R: `ldr r3,[r0,#0x10]` (`r0 = F1030010`) | HE | arg 3 (`r3` unchanged) | `0x00626CF0` |
| `+0x030` | 4 | R: `ldr r1,[r0,#0x20]` (`r0 = F1030010`) | LE | stack arg 0 (`stm sp,{r1,r8}` at `0x00626D08`) | `0x00626CF4` |
| `+0x050` | 4 | R: `ldr r8,[r0,#0x40]` (`r0 = F1030010`) | OEMASK | stack arg 1 (`r8`) | `0x00626CF8` |

- **Label source (correction):** the format string is at `0xFD0E16`: `"INV:%08x, TTS:%08x, HE:%08x, LE:%08x, OEMASK:%08x\n"`. It is loaded by `movw r0,#0xE16` (`0x00626CFC`) and `movt r0,#0xFD` (`0x00626D00`) and passed to the logger `bl 0x005F9874` at `0x00626D18`. The string at `0xFD0E20` is its tail (`TTS...`). The earlier cite of `0xFD0E20` is replaced. The labels come from the port-19 branch of `0x00626AE4`, not from the generic dump labels below.
- **Generic dump (ports other than 19, same function, not this page):** the loop at `0x00626B54` reads `F101D000 + (port << 12)` (`ldr r2,[r0,r1,lsl #12]!`), then `+0x010`, `+0x020`, `+0x030`, `+0x040` (`0x00626B60`, `0x00626B68`, `0x00626B6C`, `0x00626B74`). The format at `0x00626E34` prints `DIR`, `RDATA`, `INEN`, `PORTSEL`, `WDATA` in that order. Each port is printed only when the struct word `[arg0 + 4]` equals `0xFF` or the port number (`0x00626B30`–`0x00626B44`). Port 19 is handled after the loop by its own gate: `[arg0 + 4]` must equal `0xFF` or `0x11` (`0x00626CB0`–`0x00626CC0`).
- **(e) Polls:** none. **(f) IRQ:** none decoded (GPIO interrupt status not decoded).
- **(g) Model spec:** plain reads returning the model's own value (default 0). The dump needs no behaviour from the model to proceed.
- **(h) Open:** the callers of `0x00626AE4` and whether the struct gate is ever satisfied at run time [U]; the `0x00626CB0` gate is [I] from the instructions, not run.

## Pages in scope but not decoded this round (LOCATED)

| Page | Reason |
| --- | --- |
| `0xF1248000` (census rows `+0x048/+0x04C/+0x054/+0x0D0/+0x0C8/+0x0C0/+0x0FC/...`) | accessors `0x0038EA70`, `0x0038EFAC` not decoded; the census polls there are RMW |
| `0xF1284000` `+0x2D8` | single write in `0x005897FC`; function body not decoded past its prologue |
| `0xF13B2000` | accessor `0x010A81E8` not decoded |
| `0xFFFFF000` (LDR) | mask/literal-like constants; residue rows already recorded; `+0xFFC/+0xFF4/+0xFF8` not decoded |
| `0xF1246000` | pair companion (see above) |

## Open questions and needs-runtime probes (not run)

1. `0xF1248000` +0x008 bit 25: expected 1 after `+0x0FC` bit 0 set; CP code `0x0038E6CE` (poll). Probe only if the
   co-sim shows a stop at `0x0038E6CE`.
2. `0xF138A000` +0x500..+0x50C: which status source writes them [U]; CP code `0x00552674`.
3. `0xF500E000` +0x000 = 2: confirm `0x00BB749E` returns 1 in the co-sim (it gates the start).
4. `0xF1280420` byte: expected 2 on the first read, then 3; CP code `0x0058737E`.
5. Value of the PL011 port-index word at RAM `0x019EA014` [U] (its loads are verified: `0x00152248`, `0x0015226C`).
