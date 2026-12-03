# Page 0xF35A0000: PRC0 control block (INTID 0x75)

Round 3 contract, static analysis only. Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = file offset + `0x108000`). Labels: **[O]** observed in disassembly or a recorded run; **[I]** inference; **[U]** unknown.
Companion: [f35a1000-aif-prc-port.md](f35a1000-aif-prc-port.md) (the unit's AIC port page).

## (a) Identity and evidence

- **[O]** The block is the control register file of the **PRC0** processing unit. The image's own log strings name
  `PRC0_R0`, `PRC0_W0`, `aif_set_func prc_r0`, `set prc_r0 during processing` and `IntSrc(%d) is not supported` in the
  driver `0x00277C9C..0x00278228` / `0x00799E..0x0079A140`; the data port page is `0xF35A1000` (ports 173/174).
- **[O]** All page accesses are by literal `movw/movt #0xF35A` in 11 functions (census: 15 registers, 26 sites).
- **[O]** Interrupt: handler `0x00277D6C` for INTID `0x75` (INTNO table slot 51, record `0x00E8BBEC`, mode thumb).
- Evidence: E9228 table row, E9237, E9510 item 4, E9522, census `cpmap_query page:0xf35a0000`, disassembly cited per row.

## (b) Current model status

- **[O]** Unmodelled: no region in `sony-a6700-cp.c` or `hw/misc/a6700-*.c` contains `0xF35A....`; first touch hits the
  catch-all `cp.unmapped`. INTID `0x75` has no source in the machine (sim-priority: `isr-without-modelled-source:0x75`, P0).
- **[O]** Not touched in the 35.2 s E9350 mmio-trace run. Not reached from boot lists 1/2; only the ISR root `isr:0x75` (depth 1).

## (c) Register table

| Offset | Width / access | Bits the code tests, sets or clears; constants | Meaning | Accessors (site) | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x000` | W | writes `4` (single value) | command/abort request, issued only in the stop path | `0x0079A11E` (`0x0079A126`) | [O] value, [I] meaning |
| `+0x004` | R / W | read `& 0xF`; write `r1 & 0xF` | **interrupt status**; the ISR writes back the 4-bit value it read (the only acknowledge the code performs); W1C clearing is inferred | read `0x0079A102` (`0x0079A108`), write `0x0079A110` (`0x0079A11A`) | [O] access, [I] W1C
| `+0x008` | W | `r1 & 0xF` (start passes `6`); also `0` | **interrupt mask / enable** (bits 1 and 2 enabled at start, all cleared at stop) | `0x0079A12A` (`0x0079A134`), `0x0079A138` (`0x0079A140`) | [O] values, [I] meaning |
| `+0x100` | W | `1` at open; `0` at stop (one store, before the `+0x110` wait loop) | unit run/enable | open `0x00799FB2` (`0x0079A00E`), stop `0x0079A056` (`0x0079A060`, called at `0x00799F0E`) | [O] |
| `+0x108` | RMW | open: bit 8 cleared, then bit 0 := argument (1) | unit option word (bit 8 clear, bit 0 enable) | `0x00799FB2` (`0x00799FF8`, `0x00799FFE`, `0x0079A010`, `0x0079A016`) | [O] |
| `+0x110` | RMW / R | bit 0 set at start (`orr #1`); stop reads `!= 0` | **go / busy**: CP sets bit 0 to start; the stop loop waits for the whole word to read 0 | set `0x0079A064` (`0x0079A06C`, `0x0079A072`), read `0x0079A076` (`0x0079A07E`) | [O] access, [I] self-clearing |
| `+0x11C` | W | `0` | cleared at open | `0x00799FB2` (`0x0079A000`) | [O] |
| `+0x120` | RMW / R | `bfi` bits 23:16 := `0xA0`; bits 9:0 := width value (`cfg+8`, max 1023); `0x27822C` reads it and masks bits 9:0 (`bfc #10,#22`) | line/transfer width (bits 9:0), constant `0xA0` in bits 23:16 [I: burst or latency setting] | `0x00277F74` (`0x00277F8C..0x00277F9E`), read `0x0027822C` (`0x00278252`) | [O] |
| `+0x124` | W | value `cfg1[0x10]` | transfer count / size word [I] | `0x0079A088` (`0x0079A090`) | [O] write, [U] meaning |
| `+0x128` | W | translated address low word of plane 0 | plane 0 base address | `0x0027822C` (`0x00278318`) | [O] |
| `+0x12C` | W | plane 1 low word (`cfg+0x18..`), width/2 recorded | plane 1 base | `0x0027822C` (`0x0027837E`) | [O] |
| `+0x130` | W | plane 2 low word | plane 2 base | `0x0027822C` (`0x002783E8`) | [O] |
| `+0x134` | W | plane 3 low word | plane 3 base | `0x0027822C` (`0x0027844C`) | [O] |
| `+0x138` | W | plane 4 low word | plane 4 base | `0x0027822C` (`0x002784B0`) | [O] |
| `+0x13C` | W | mask: bit 0 plane 0, +2, +4, +8, +0x10 for planes 1..4 present | plane enable mask | `0x0027822C` (`0x002784B6`) | [O] |

Address translation for `+0x128..+0x138`: the input 64-bit address is matched against the four-record table `0xCD07E0`
(stride `0x20`: src `+0x00`, dst `+0x10`, len `+0x18`, the same SA table of E9308); the low word goes to the register
and the high word's bits 1:0 go to `0xF35A1298` bits 9:8 (see companion). A miss logs and stores 0.

(The earlier worker note for `0x0027822C` that said "stores r5 to F35A1128" is wrong: the base is `0xF35A0000`, the
register is `+0x128` here.)

## (d) Access sequences

1. **Open** `0x00799FB2` (lock `0x00557028`, caller `0x00799ED2`): `+0x108` bit 8 clear, `+0x11C = 0`, port W0 mode
   write (`0xF35A1280`), `+0x100 = 1`, `+0x108` bit 0 := arg.
2. **Start** `0x00277C9C` (callers `0x0029F9B6`, `0x002A75D0`, `0x004744EA`, `0x004C5A0E`): slot check against the object
   (`0x0079A052`, mismatch returns 3) -> `0x00277F74` (`+0x120` bits 23:16/9:0) -> `0x0027822C` (`+0x128..+0x13C`,
   port `+0x298`) -> `0x00277DF8` -> port 173 enable (`0x0079A0C2`) -> `+0x124` -> callback install: if the callback slot
   `0x0170B3BC` is non-zero and the unit is busy (`+0x110` != 0) the code logs a registration error and keeps the old
   callback, else `+0x008 := 6` and the slot := callback -> `+0x110 |= 1`.
3. **Stop** `0x00799EEA` (callers `0x0029FB16`, `0x00474440`, `0x004B0400`, `0x007E1270`): slot check
   (`0x0079A052` vs argument; mismatch returns 3) -> `+0x100 := 0` **once** (`bl 0x0079A056` at `0x00799F0E`, before the loop)
   -> loop `0x00799F12..0x00799F1A` that only re-reads `+0x110` (`bl 0x0079A076`) until it reads 0 -> if the port busy query
   `0x0079A098` returns 1: `+0x000 = 4` (`0x0079A11E`, `0x00799F34`) -> port-stop wait `0x0079A0C8` (called unconditionally,
   companion page) -> loop `0x00799F46..0x00799F4E` until `+0x004 & 0xF == 0` -> `+0x008 = 0` (`0x0079A138`) -> callback
   slot `0x0170B3BC := 0` -> `0x0051EC50(0x51)` -> `0x0079A03A` sets slot id `0xFFFF`.
4. **ISR** INTID `0x75`, handler `0x00277D6C` (below).

## (e) Polls and waits

| Loop | VAs | Exit condition | Bounded? | Required read sequence | Plain storage |
| --- | --- | --- | --- | --- | --- |
| **busy-clear** | `0x00799F12..0x00799F1A` | body is only `bl 0x79A076` (reads `+0x110`); loops while `+0x110 != 0`. `+0x100 := 0` is written once before the loop (`0x00799F0E`), not inside it | **No** (no counter or timer) | after the single `+0x100 = 0` write, `+0x110` must read 0 (immediately or after N iterations) | **HANG**: `+0x110` bit 0 was set by the start (`0x0079A072`) and nothing in the CP clears it, so a stop after a start spins forever. A model must clear `+0x110` bit 0 on `+0x100 := 0` or on completion. Safe if stop is never preceded by a start. |
| **status-clear** | `0x00799F46..0x00799F4E` | `bl 0x79A102`; loops while `(+0x004 & 0xF) != 0` | **No** | status must read 0; no ack in the loop, the ISR must clear bits | plain storage reads 0 -> exits. With a model that sets bits, the ISR (or a W1C model) must clear them. |
| port stop (companion) | `0x0079A0EA` | bit 31 of `0xF35A1284` | **No**, conditional | see companion page | safe |
| port 173 stop | generic `0xB4595A` | bit 31 of `0xF35A1204` | **Yes**, budget `0x64` timer units | see companion | safe |

## (f) IRQ source

- **INTID `0x75`**, handler `0x00277D6C`. **[O]** body: `status = +0x004 & 0xF` (read via `0x0079A102`); acknowledge by
  writing the same value back (`0x0079A110`); `cb = [0x0170B3BC]`; if `cb == 0` return; if status bit 1 is set call
  `cb(code)` with `code = 4` when the object byte `+9` equals 1 (`0x0079A094`), else `2`; if status bit 2 is set call
  `cb(4)`; if `status & 6 == 0` log "IntSrc not supported" and return. Bits 0 and 3 are never acted upon.
- **[O]** Enabled sources: `+0x008 = 6` -> bits 1 and 2 only.
- **[U]** What the callback wakes (the callback is installed by the start function's caller) and the GIC trigger type
  (level vs edge) are not decoded. No enable of INTNO `0x75` was found by a `movs r0,#0x75; bl/blx` scan (7 hits, none
  is an enable call), so the enabling site is [U] (a table-driven or generic enable).

## (g) Minimal model spec (opt-in, fail-closed)

Proposed opt-in `cp-prc0=on` (4 KiB at `0xF35A0000`, default off, fail-closed otherwise). Behaviour:

1. Storage for `+0x100`, `+0x108`, `+0x11C`, `+0x120`, `+0x124`, `+0x128..+0x13C`; no side effects.
2. `+0x004` 4-bit status, **write-1-to-clear** ([I], model choice: the code only writes back the value it read); `+0x008` 4-bit mask (storage). IRQ line (INTID `0x75`, level) =
   `(status & mask) != 0` and `status != 0`; do **not** raise with status 0 (the handler would dispatch with an
   unsupported source).
3. `+0x110`: bit 0 is set by a guest write; **cleared by hardware** when `+0x100` is written 0 (stop) and, optionally, on
   completion; reads return the stored value. Without this rule the stop loop `0x00799F12` is infinite.
4. Default engine behaviour: no transfer, so the status stays 0 and no IRQ is generated. If a completion event is wanted,
   set status bit 1 (end of read) or bit 2 (end of write) once after `+0x110 |= 1` and then raise INTID `0x75`.
5. Not modelled: pixel processing, plane DMA, the translation of plane addresses (the registers are plain words).

## (h) Open questions and needs-runtime probes

- Probe 1: page `0xF35A0000`, register `+0x110`, expected: bit 0 clears after `+0x100 := 0`, CP code `0x00799F12`
  (decides model rule 3).
- Probe 2: page `0xF35A0000`, register `+0x004`, expected: bits 1/2 set on completion and cleared by write-back, CP code
  `0x00277D6C`.
- Which client tasks call start/stop and what callback they install ([U], callers listed in (d)).
- Meaning of `+0x120` bits 23:16 (`0xA0`), `+0x124`, `+0x000 = 4`.
