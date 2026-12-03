# Page 0xF1250000: display/panel output configuration block ("disp" driver)

Round 3 contract, static analysis only. Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = file offset + `0x108000`). Labels: **[O]** observed, **[I]** inference, **[U]** unknown.
Companions: [f1388000-scu.md](f1388000-scu.md) (SCU, programmed in the same sequences), [f1247000-disp-pair.md](f1247000-disp-pair.md).

## (a) Identity and evidence

- **[I]** The block is the configuration/latch engine of the CP-side **display output driver**. Support: (1) the callers sit in the
  display-state apply function `0x00231CBC` / `0x00231984` and the `0x0072xxxx` helpers; `0x00231CBC` is reached from the VPH sync
  ISRs `0xC5` and `0xC6` (reach depth 5/6, `reach.sqlite fn_reach`; handlers `0x00BC7370`, `0x00BC72AA`, E9481); (2) the image pool
  directly next to the validity table `0xF31508` carries the driver API names `disp_set7seg`, `disp_setSign`, `disp_setIcon`,
  `api_setSS`, `api_setRemain`, `api_setSign`, `api_setFnum`, `api_setIcon`, `api_ctrlPowrer`, `api_ctrlBacklight` (a segment-type
  indicator and backlight API); the table at `0x10C7748` pairs those names with handler pointers (`0x00232265`, `0x00232311`,
  `0x0023236D`, `0x002323FD`, `0x00232505`). **[U]** whether the page is the segment-indicator controller or the main panel output
  stage; the name link is by adjacency, not by a code reference from the page accessors.
- **[O]** 37 registers, 57 sites, 12 accessor functions (census). Reached early: boot list 1 at depth 2 and the phase task at depth 3
  (E9522), plus task `0x49` at depth 2 (`0x00724DFA` via `0x007259D4`), and the VPH ISRs. Poll sites: `0x00724914`, `0x00724DB2`.

## (b) Current model status in the co-sim

- **[O]** Unmodelled: no region at `0xF125....` in `sony-a6700-cp.c` or `hw/misc/a6700-*.c`; first touch hits the catch-all
  `cp.unmapped` (fail-closed). Sim-priority class P0 (`early-boot-reach`, `isr-without-modelled-source:0xc5,0xc6`).

## (c) Register table (offsets from `0xF1250000`, all 32 bit)

Rows: `{ptr, AND-mask}` tables at `0x10C762C` (4 entries) and `0x10C764C` / `0x10C769C` / `0x10C76C4` give the register set the
driver dumps (and, for `0x10C764C`, also programs). Entries are 8-byte rows at offsets `0x00, 0x08, ...`; masks are quoted from the image.
Table `0x10C764C` (10 rows, ptr at `+8*i`): `+0x004, +0x0A4, +0x408, +0x014, +0x098, +0x09C, +0x038, +0x030, +0x02C, +0x008`.
Table `0x10C76C4` (17 rows): `+0x034, +0x010, +0x018, +0x050, +0x04C, +0x048, +0x060, +0x05C, +0x058, +0x054, +0x078, +0x040,
+0x03C, +0x044, +0x00C, +0x0C4, +0x0C8`. Table `0x10C769C` (6 rows): `+0x0A0, +0x0B4, +0x0B4, +0x404, +0x0A0, +0x034`.

| Offset | Acc | Code behaviour | Meaning | Accessors (site) | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x004` | R | dummy read (`0x00725206`, `0x0072521E`); table mask `0xFFFFFFFE` (bit 0 owned) | enable/run bit 0 [I] | `0x007251E4`, `0x00725214` | [O] |
| `+0x008` | R / W | dump read (table `0x10C764C` at byte `0x48`, deref `0x00725242`), mask `0xFFFF0000`; also one of the ten pointer-table stores of the `0x0072494E` loop (section d4) | [U] | `0x00725214` (`0x00725242`) read; loop store `0x007249A8` | [O] |
| `+0x00C` | R | dump, mask `0xFFFFFFFC` | [U] | `0x0072525C` (`0x0072529E`) | [O] |
| `+0x010` | R | dump, mask `0xFFFFFEF0` | [U] | `0x0072525C` (`0x0072526A`) | [O] |
| `+0x014` | R | dump, mask `0xFFFFFFE0` | [U] | `0x00725214` (`0x0072522A`) | [O] |
| `+0x018` | R | dump, mask `0xFF00FF00` | [U] | `0x0072525C` | [O] |
| `+0x02C` | R | dump, mask `0xFFFFFFE0` | [U] | `0x00725214` (`0x0072523E`) | [O] |
| `+0x030` | R | dump, mask `0xFFFFFFFC` | [U] | `0x00725214` (`0x0072523A`) | [O] |
| `+0x034` | W (R in dump) | `1` if the mode word `[0x16EF4B4]` is `0x20` or `0x21` (`0x00724EC8` after `0x00724EB2`), else `0` | data-port enable [I] | `0x00724DFA`, `0x0072525C` | [O] |
| `+0x038` | RMW | bit 15 (`0x8000`) cleared (`0x00724EC0..EC4`) when the mode word is not `0x20/0x21` | option bit [U] | `0x00724DFA` | [O] |
| `+0x03C..+0x060` | R | dump (masks `0xFFFFC000`, `0xFFFFE000`, `0xFFFFFC00`, ...); `+0x03C` is read only by `0x0072525C` (byte `0x60` of `0x10C76C4`, deref `0x00725296`) | [U] | `0x0072525C` | [O] |
| `+0x068` | RMW / W | `\| 0xF7F00` (`0x00724EAE`) if mode word is `0x20/0x21`, else `0` (`0x00724EB8`) | per-mode enable mask | `0x00724DFA` | [O] |
| `+0x06C` | W | per-record packed word `(b0 & 0x3F) \| (b1 << 8) ... ` composed at `0x00724EE4..0x00724F06`, one write per record (`sl` records) | **record/command word port** | `0x00724DFA` (`0x00724F06`) | [O] |
| `+0x070` | W | 32-bit little-endian word from 4 bytes of the stream (`0x00724E3C`), tail word (`0x00724E88`) | **data FIFO port** (byte stream in) | `0x00724DFA` | [O] |
| `+0x074` | R | bit 0, bit 2 tested (`0x00724F20`, `tst #4` and `lsls #0x1f`) | **status**: bit 2 = error (calls `0x00724F9E(4)`), bit 0 = ready/done [I] | `0x00724DFA` | [O] |
| `+0x078` | R | dump | [U] | `0x0072525C` | [O] |
| `+0x094` | RMW | bits 1:0: `bic #3`, then `orr 2` if `[0x1A17699] != 0`, `orr 1` if arg == 0 (`0x007248A4`, `0x007248B8`, `0x007248CC`, `0x007248E6`, `0x00724928`, `0x00724948`) | output-state bits: bit 1 = "second source / active" (from byte `[0x1A17699]`), bit 0 = enable [I] | `0x00724896`, `0x007248BE`, `0x007248EA` | [O] |
| `+0x098`, `+0x09C` | R | dump, mask `0xFC00FC00` | [U] | `0x00725214` | [O] |
| `+0x0A0` | W / R | write of table value `& table mask 0xFFFFFFF0` after mode lookup (`0x00724BE6`, `0x00724DA6`); `R` in dump (`0x00725202`, `0x0072524E`) | mode/format word, bits 3:0 owned | `0x0072494E`, `0x00724D4E` | [O] |
| `+0x0A4` | R | `& 3` (`0x007249C4`) | status field bits 1:0 [I] | `0x0072494E` | [O] |
| `+0x0B0` | R (**poll**) | see (e) | latch/ready status | `0x007248EA`, `0x00724D4E` | [O] |
| `+0x0B4` | R | dump, mask `0xFFFFFFFC` | [U] | `0x00725214` | [O] |
| `+0x0C0` | R | OR-accumulated into `[0x16EF4B8]` by `0x00724F9E` and `0x0072507C` (bit 10 tested) | error/status accumulator [I] | `0x00724F9E`, `0x0072507C` | [O] |
| `+0x0C4`, `+0x0C8` | R / W | `+0xC8 := 0` in `0x007247E6` (`str r1,[r0]` at `0x007247EE`); `+0xC4` is read only by `0x0072525C` (byte `0x78` of `0x10C76C4`, deref `0x007252A2`); `+0xC8` read by `0x0072525C` (byte `0x80`, `0x007252A8`) | [I] counters cleared by the init stub | `0x007247E6` (`0x007247EE`), `0x0072525C` (`0x007252A2`, `0x007252A8`) | [O] |
| `+0x404`, `+0x408` | R (`+0x408` also written by the `0x0072494E` loop) | `+0x408`: direct read `ldr r3,[ip]` at `0x00724A10` (`ip` = `0xF1250408`, set at `0x007249B4`/`0x007249C0`); dump reads: `+0x408` via table `0x10C764C` at byte `0x10` (deref `0x00725226`), `+0x404` via table `0x10C769C` at byte `0x18` (deref `0x00725256`) | [U] | `0x0072494E`, `0x00725214` | [O] |

## (d) Access sequences

1. **Init stub** `0x007247E6`: `+0xC8 := 0`.
2. **Output enable** `0x00724896(arg)` / `0x007248BE(arg)`: RMW `+0x94` as above (callers in `0x00231xxx`).
3. **Latch with ready wait** `0x007248EA` (callers `0x00231ACC`, `0x00231E68`): choose `mask = {4, 0x84, 0xA84}[ [0x16EF4AC] ]`, `mask |= 0x10`; poll
   `+0xB0` up to 11 reads for `(v & mask) == mask`; then `+0x94` RMW as in step 2.
4. **Mode program** `0x0072494E` (caller `0x00231AEA`, no static root): reads `+0xA4 & 3` and `+0x408`, writes table-selected `+0xA0`, programs the pointer-table
   registers through `[0x10C764C..]`. The loop `0x0072499C..0x007249AA` runs ten times (`i = 0..9`): `r5 = [0x10C764C + 8*i]` (`ldr.w r5,[r6,r3,lsl #3]`),
   `r4 = [r2]` with `r2` advanced by `0x1C` per word, and `str r4,[r5]` at `0x007249A8` writes each of `+0x004, +0x0A4, +0x408, +0x014, +0x098, +0x09C,
   +0x038, +0x030, +0x02C, +0x008`. The source record (`r2 = 0xD2C308 + [0x16EF4A8]*0x118 + [0x16EF4A4]*4`) is not decoded [U]. So the table is a
   restore/program list; the dump functions below are the read side only.
5. **Mode apply with ready wait** `0x00724D4E(mode r0 <= 6, sel r1 <= 5)` (callers `0x00231B3E`, `0x00231BA8`, `0x00725996`, ISR path depth 6): validity byte
   `[0xF31508 + r1*7 + r0]` must be non-zero else return `-1`; `+0xA0 := table[..] & mask`; poll `+0xB0` bit 0 clear; copy remaining table words (4) to the
   pointer-table registers.
6. **Data transfer** `0x00724DFA(buf, len, ...)` (caller `0x007259E6`, task `0x49` depth 2): byte stream -> `+0x70` (4 bytes per word), tail bytes, `+0x34/+0x68` enable by
   mode word `[0x16EF4B4]`, then record words to `+0x6C`, then waits on `+0x74` (bit 2 error, bit 0 done) with a message timeout `0x1F4` through `0x00558F38`.
7. **Dumps** `0x007251E4`, `0x00725214`, `0x0072525C`: read-only register dumps (no caller). `0x00725214` walks tables `0x10C764C` and `0x10C769C`;
   `0x0072525C` walks `0x10C76C4`. Neither writes a register (all accesses are `ldr`). Writers: the `0x0072494E` loop (d4) and the `0x00724D4E` copy (d5).

## (e) Polls and waits

| Loop | VAs | Exit condition | Bounded? | Required read sequence | Plain storage |
| --- | --- | --- | --- | --- | --- |
| **latch-ready** | `0x00724914..0x00724922` | `(+0xB0 & mask) == mask`, `mask = {0x14, 0x94, 0xA94}` by `[0x16EF4AC] = {0, 1, other}` | **Yes**: counter `r3 <= 9` (11 reads) | bits of the mask read 1 within 11 reads | reads 0 -> falls through after 11 reads (no hang; the CP does not check success) |
| **apply-busy** | `0x00724DB2..0x00724DBC` | `(+0xB0 & 1) == 0` | **No** | bit 0 reads 0 after the `+0xA0` write | passes (`+0xB0` reads 0 by default) |
| data-done | `0x00724F20..0x00724F34` (in `0x00724DFA` loop) | `+0x074` bit 0 / bit 2 | bounded by the message timeout `0x1F4` per iteration, loop count [U] | bit 0 set after the FIFO write | reads 0 -> takes the timeout/message path (`0x00558F38`) [I] |

## (f) IRQ source(s)

- **[U]** The page has no INTID of its own in the census. It is touched from the VPH sync ISRs `0xC5`/`0xC6` (E9481) and tasks `0x49`, `0xB1`, `0x10`.
  The status `+0x074` implies an interrupt or completion event ([I]); no register-to-INTID binding is visible in code.

## (g) Minimal MODEL SPEC

1. Region `0xF1250000` size `0x1000`, plain 32-bit storage with `+0xB0` reading `0xFFFFFFFF & (written mask view)`: simplest rule: `+0xB0` returns `0x94 | 0x14 | 0xA94 = 0xA94 | 0x14` with bit 0 clear (always ready, never busy). Fail closed on width != 4.
2. `+0x74` returns bit 0 = 1 (done), bit 2 = 0 (no error) after any `+0x70`/`+0x38` write; `+0xC0` reads 0.
3. Everything else stores/returns the written value. No IRQ. Unmodelled: the actual output (no panel pixels).

## (h) Open questions and needs-runtime probes

- **[U]** Whether the page is the segment-indicator controller or the display stage; whether `+0xB0` has a different value set when a real panel is present.
- Probe: page `0xF1250000`, register `+0xB0`, expected the mask bits `{0x14, 0x94, 0xA94}` set within 11 reads after `+0x94` bit 0 set, CP code `0x00724914` (needs-runtime).
- Probe: page `0xF1250000`, register `+0x74`, expected bit 0 after the FIFO fill, CP code `0x00724F20` (needs-runtime).
