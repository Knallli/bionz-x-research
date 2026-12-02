# Page 0xF5412000: cp-pipe upper page, INTID 0x21 status/mask/config word file

Round 3 contract, static analysis only (worker `c-vph`). Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = file offset + `0x108000`). Labels: **[O]** observed in disassembly or a recorded run; **[I]** inference; **[U]** unknown.
Neighbour pages `0xF5410000` and `0xF5411000` are plain storage in the machine; `0xF5412000` is not.

## (a) Identity and evidence

- **[O]** Block of 19 registers (`+0x004`..`+0x05C`) accessed by a generated accessor family at `0x00B834DE..0x00B84938`
  (about 134 accessor functions, 265 sites, all by `movw`/`movt #0xF541` literal, e.g. `movw #0x2008` + `movt #0xF541` = `0xF5412008`).
  Each setter first calls the trace function `0x00B7ED80(index, 7, 0, 0, value)` (a per-field index: 0 = `+0x004` write, 1 = `+0x008` OR, 2 = `+0x008` EOR,
  3..0xA = `+0x014` bits, 0xB..0x15 = `+0x018` bits, 0x16..0x21 = `+0x01C` fields, 0x2A..0x3C = whole-word registers `+0x020..+0x05C`), then
  `ldr`, `bfi`/`bic`+`orr`, `str`, a read-back `ldr`, and `dsb`. The trace call is not a register access [I: logging].
- **[O]** One interrupt user: INTID `0x21` (INTNO slot 12, record `0x00E8B7A8`, thumb handler `0x00712E1A`).
- **[O]** Census: `page:0xf5412000` 19 registers, 265 sites (242 R, 129 W, 106 RMW), 134 accessor functions, 0 poll candidates.
  Reach: only `isr:0x21` at depth 1; the many setter functions are not reached statically (109 unresolved indirect transfers) [O].
- Evidence: E9510 (page range), E9522 (reach), census `cpmap_query page:0xf5412000` / `intid:0x021`; verifier note on INTID `0x21` (PASS) and register `+0x010` (PASS).
- Block meaning is **[U]**. The status/mask/timestamp structure of `+0x004`, `+0x008`, `+0x028/+0x02C`, `+0x030/+0x034` is **[I]**.

## (b) Current model status

- **[O]** `sony-a6700-cp.c:4313` creates `cp-pipe` at `0xF5410000`, size `0x2000` (storage only). `0xF5412000` is outside it, so **first touch falls to the catch-all `cp.unmapped`** (fail-closed). INTID `0x21` has no source in the machine (sim-priority: `isr-without-modelled-source:0x21`, P0).
- **[O]** No co-sim run has touched this page (no `0xF541 2xxx` hit in `artifacts/a6700-boot/analysis/notes` or any evidence record except E9510).
- **[I]** Because the only statically reached accessor is the ISR, a run stops here only if INTID `0x21` is raised by something else, or if an indirect caller of the setter family runs.

## (c) Register table

All registers are 32-bit. "Trace idx" is the first argument of `0x00B7ED80` in the setter.

| Offset | Access | Bits the code tests, sets or clears; constants | Meaning | Accessors (site) | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x004` | R / W | ISR reads the whole word (`0x00B834DE`, site `0x00B834E6`, via `0x007147EA`) and tests bits 8, 9, 10, 0, 17, 1; ack writes the single bit that was tested (`0x00B834EE`, store `0x00B83510`, read-back `0x00B83512`, then `dsb`) | **interrupt status**, write-back clear | R `0x00B834DE`; W `0x00B834EE` (via `0x007147FC`) | [O] access, [I] W1C |
| `+0x008` | R / RMW | R whole word (`0x00B8351E`); RMW OR of an argument mask (`0x00B8352E`, sites `0x00B8354A`, `0x00B8355A`); RMW EOR of a mask (`0x00B8356C`, sites `0x00B83588`, `0x00B83598`). No site writes the whole word. | interrupt mask/enable; EOR makes the clear a toggle | `0x00B8351E`, `0x00B8352E`, `0x00B8356C` | [O] access, [I] meaning |
| `+0x010` | R | single reads: bit 12 (`0x00B835AA`), bit 9 (`0x00B835BE`), bit 7 (`0x00B835D2`), bits 6:4 (`0x00B835E6`), bit 3 (`0x00B835FA`), bits 2:0 (`0x00B8360E`). ISR uses bits 2:0 at `0x00712E8E`. | read-only state word (state or mode fields) | six getters | [O] (verifier PASS), [U] meaning |
| `+0x014` | RMW / R | 1-bit setters (trace idx 3..0xA): bits 29, 28, 17, 16, 13, 12, 1, 0 (`0x00B83622`, `0x00B83658`, `0x00B8368E`, `0x00B836C4`, `0x00B836FA`, `0x00B83730`, `0x00B83766`, `0x00B8379C`); single-bit getters `0x00B837D2..0x00B8385E` | configuration bits | as listed | [O] mechanics, [U] meaning |
| `+0x018` | RMW / R | 1-bit setters (trace idx 0xB..0x15): bits 28, 16, 14, 13, 12, 8, 5, 3, 2, 1, 0 (`0x00B83872`, `0x00B838A8`, `0x00B838DE`, `0x00B83914`, `0x00B8394A`, `0x00B83980`, `0x00B839B6`, `0x00B839EC`, `0x00B83A22`, `0x00B83A58`, `0x00B83A8E`) | configuration bits; ISR sets bits 1, 12, 13 | as listed | [O] mechanics, [U] meaning |
| `+0x01C` | RMW / R | field setters (trace idx 0x16..0x21): bit 31 (`0x00B83BA0`), 29, 28, 27, 25, 24, bits 22:20 (`0x00B83CE8`), bit 19, bits 17:16, bits 15:14, bit 13, bit 12 (`0x00B83DF6`); getters bits 6:4 (`0x00B8412E`) and bits 3:2 (`0x00B84142`) | configuration fields (most-used register: 78 R / 41 W / 38 functions) | as listed | [O] mechanics, [U] meaning |
| `+0x020` | W / R | whole word (trace idx 0x2A); W+read-back `0x00B8416A` (site `0x00B8418C`), R `0x00B8419A`, W/R `0x00B8696A` | [U] | as listed | [O] |
| `+0x028`, `+0x02C` | R | one 64-bit pair read by `0x00B841EA` (`+0x028` = low, `+0x02C` = high); ISR bit-1 path reads it at `0x007146A4` and keeps the pair in an object record | read-only 64-bit pair [I: latched timestamp or counter] | `0x00B841EA` (sites `0x00B841F4`, `0x00B841F2`) | [O] access, [I] meaning |
| `+0x030`, `+0x034` | W / R | `0x00B841FE(lo, hi)` writes `+0x034` then `+0x030` (trace idx 0x2C), read-back, `dsb`. ISR bit-17 path passes the pre-increment value of the 64-bit RAM counter at `0x01258818` (reset to 0 first when both words are `0xFFFFFFFF`, `0x00712EC6..0x00712ED6`). `+0x034` read by `0x00B84230`; W/R also at `0x00B869A0` | 64-bit value written by the CPU [I: sequence or timestamp] | as listed | [O] |
| `+0x038` | W / R | whole word (trace idx 0x2D); `0x00B84244` | [U] | `0x00B84244` | [O] |
| `+0x03C` | RMW / R | byte lanes (trace idx 0x2E..0x31): bits 31:24 (`0x00B84284`), 23:16 (`0x00B842BE`), 15:8 (`0x00B842F8`), 7:0 (`0x00B84332`); getters `0x00B8436A`, `0x00B8438E`, `0x00B843A0`; W/R `0x00B869C4` | [U] | as listed | [O] |
| `+0x040` | RMW / R | bits 31:28 (`0x00B843B0`), 23:16 (`0x00B843EA`), 15:12 (`0x00B84424`), 7:0 (`0x00B8445A`), trace idx 0x32..0x35 | [U] | as listed | [O] |
| `+0x044` | RMW / R | same layout as `+0x040`: `0x00B844DA`, `0x00B84514`, `0x00B8454E`, `0x00B84584`, trace idx 0x36..0x39 | [U] | as listed | [O] |
| `+0x048` | W / R | whole word (trace idx 0x3A); `0x00B84604`, R `0x00B84634`, W/R `0x00B869FA` | [U] | as listed | [O] |
| `+0x04C` | W / R | whole word (trace idx 0x3B); `0x00B84644` | [U] | `0x00B84644` | [O] |
| `+0x05C` | W / R | whole word (trace idx 0x3C); `0x00B84684`, R `0x00B846B4`, W/R `0x00B86A1E` | [U] | as listed | [O] |
| `+0x024` | W / R | census only: 3 R, 2 W in 3 accessor functions (setter, getter and a `0x00B869xx` duplicate); not disassembled here | [U] | see appendix | census counts only |

Complete census inventory (all 19 offsets) is in the appendix. The census also lists `+0x030`/`+0x038`/`+0x048`/`+0x04C`/`+0x05C` with 2 W + 3 R sites in 3 accessor functions each (setter, getter, and a `0x00B869xx` duplicate), which matches the rows above.

## (d) Access sequences

**Boot.** [O] Not reached from boot lists 1/2 or the phase task; only the ISR root `isr:0x21` (depth 1). Whether the setter family (0x00B834DE..0x00B84938, plus the second copies at `0x00B8696A..0x00B86A28`) runs at all is **[U]** (callers are indirect).

**ISR `0x00712E1A` (INTID `0x21`), in code order [O]:**
1. `0x0071418C()` returns the driver object `0x01258860` (lazy first-use init through `0x0071411C`, guard byte `0x01A1768B`).
2. `r4 = +0x004` (read, once for the whole ISR).
3. Bit 8 (`0x100`): ack `+0x004 := 0x100`; `0x0071445C(obj, 0)` sets `+0x018` bit 1 to 1 (`0x00B83A58(1)`).
4. Bit 9 (`0x200`): ack `0x200`; `0x00714498(obj, 0)` sets `+0x014` bit 12 := 1, bit 13 := 0, `+0x018` bit 13 := 1, then `+0x014` bit 13 := 1; then `0x00714484(obj, 0)` sets `+0x018` bit 12 := 1.
5. Bit 10 (`0x400`): ack only.
6. Bit 0 (`0x1`): ack `1`; `0x00B8360E` reads `+0x010 & 7`; if the value is 1, 2, 4, 5 or 6 (mask `0x76`), object byte `+0x4C := 1` (`0x00714742`).
7. Bit 17 (`0x20000`): ack; the 64-bit RAM counter `0x01258818` is zeroed if all-ones, written to `+0x030/+0x034` through `0x00B841FE`, then incremented.
8. Bit 1 (`0x2`): ack; `0x00714684(obj)`: two notifications (`0x005E21D8` or `0x005E2088` with argument `0x10`, chosen by `0x005E62B4 == 1`), reads the 64-bit pair at `+0x028/+0x02C`, reads `+0x01C` bits 6:4 (`0x00B8412E`), then tail-calls `0x00522360` or `0x005223C8(0x10)`.
9. Return. Bits other than 0, 1, 8, 9, 10, 17 are **never acknowledged** by this handler [O].

The ISR does not read `+0x008`.

**Runtime config:** [U] (setter family reached only through indirect calls).

## (e) Polls and waits

- **[O]** None. The census has 0 poll candidates on this page and the ISR contains no loop. The read-backs after each store are single reads (and `dsb`), not waits.
- The page contains no wait on a hardware-set bit; plain-storage read-back therefore cannot hang the CP here. The danger is the reverse (section (g)): a status bit that is set and not acked.
- Note: the `+0x400/+0x404/+0x408` accessors that wait or count belong to the neighbouring page `0xF5411000` (storage-modelled) and are outside this contract.

## (f) IRQ source

- INTID `0x21` (GIC input line `0x21 - 32 = 1`), thumb handler `0x00712E1A`. Source register `+0x004`; enable/mask `+0x008` [I]; ack by write-back of the single handled bit (W1C inferred) [O write, I semantic].
- The ISR handles bits 0, 1, 8, 9, 10, 17 only. Bit semantics: **[U]** for all (0/1 read `+0x010` or timestamps and notify; 8/9 flip configuration bits; 10 ack only; 17 sequence write-back).
- Edge or level: **[U]**. Because acks exist, level behaviour is the safe assumption.
- What it wakes: bit 1 notifies via `0x005E21D8/0x005E2088(0x10)` and `0x00522360/0x005223C8(0x10)` [O call, U effect]. Nothing waits on a flag from this ISR that was decoded.

## (g) Minimal MODEL SPEC (opt-in, default off, fail-closed)

1. Region `0xF5412000`, size `0x1000`; every offset not in the 19-entry list stays `cp.unmapped`.
2. Offsets `+0x004`, `+0x008`, `+0x010`, `+0x014`, `+0x018`, `+0x01C`, `+0x020`..`+0x05C`: storage with reads returning the last write, except:
   - `+0x004`: **write-1-to-clear** of the written bits (the ISR writes only the bit it saw; writing `0` clears nothing). Reads return the pending bits.
   - `+0x010`: read-only, reset 0; writes ignored (no code writes it).
   - `+0x028`/`+0x02C`: read-only 64-bit pair, reset 0 (no source known; a constant 0 is an [A]).
3. Interrupt: the line for INTID `0x21` is asserted only while `(+0x004 & mask) != 0` where `mask` is any non-zero set of the six handled bits (use `+0x008` as gate if the guest has written it; otherwise treat as enabled). **No bit outside `{0,1,8,9,10,17}` may ever be set** (the handler would never clear it and the level would storm).
4. Default: **no source**. The model raises nothing by itself; a status bit is set only by an explicit test hook or a later decoded event. Therefore the CP sees a quiet block, which is the same as today's behaviour once the page is mapped.
5. Unmodelled: pixel/pipeline function, the meaning of every configuration field, the timestamp source, `+0x010` content, and any event that would set bits 0/1/8/9/10/17.

Consequence of **plain storage** without W1C: the ISR's ack write would store the bit, leaving the status bit set; if the model raised the IRQ from that bit, the handler would loop forever. Plain storage with no IRQ source is harmless.

## (h) Open questions and probes

- **[U]** What event sets each status bit; whether INTID `0x21` is raised at all in a normal capture; whether the setter family runs at boot.
- **Probe 1 (needs-runtime):** page `0xF5412000`, register `+0x004`, expected: first access is the ISR read at `0x00B834E6` (so the run shows an IRQ source), or a setter-family write (`0x00B83510` store `+0x004`, `0x00B8354A` `+0x008` RMW) shows the config path; CP code `0x00B834DE`.
- **Probe 2 (needs-runtime):** register `+0x010` bits 2:0 at `0x00B83616`, expected values 1..6 during capture; CP code `0x00B8360E`.
- Static follow-up: callers of the setter family through the 109 unresolved indirect transfers (function tables near `0x00E7C164`, `0x00E7C2EC` in E9481 are a different family and not this one).

## Appendix: census inventory (generated from the map)

| Offset | R | W | RMW | Accessor fns | Census state |
| --- | ---: | ---: | ---: | ---: | --- |
| `+0x004` | 2 | 1 | 0 | 2 | LOCATED |
| `+0x008` | 7 | 4 | 4 | 3 | LOCATED |
| `+0x010` | 6 | 0 | 0 | 6 | DECODED |
| `+0x014` | 32 | 17 | 16 | 16 | LOCATED |
| `+0x018` | 44 | 23 | 22 | 22 | LOCATED |
| `+0x01C` | 78 | 41 | 40 | 38 | LOCATED |
| `+0x020` | 3 | 2 | 0 | 3 | LOCATED |
| `+0x024` | 3 | 2 | 0 | 3 | LOCATED |
| `+0x028` | 1 | 0 | 0 | 1 | LOCATED |
| `+0x02C` | 1 | 0 | 0 | 1 | LOCATED |
| `+0x030` | 3 | 2 | 0 | 3 | LOCATED |
| `+0x034` | 2 | 2 | 0 | 3 | LOCATED |
| `+0x038` | 3 | 2 | 0 | 3 | LOCATED |
| `+0x03C` | 16 | 9 | 8 | 8 | LOCATED |
| `+0x040` | 16 | 9 | 8 | 8 | LOCATED |
| `+0x044` | 16 | 9 | 8 | 8 | LOCATED |
| `+0x048` | 3 | 2 | 0 | 3 | LOCATED |
| `+0x04C` | 3 | 2 | 0 | 3 | LOCATED |
| `+0x05C` | 3 | 2 | 0 | 3 | LOCATED |
