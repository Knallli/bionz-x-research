# Page 0xF13A8000: two-channel command/status controller (ARM-mode driver at 0x0109F9C8..0x010A03A8)

Round 3 contract (partial), static analysis only. Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = file offset + `0x108000`). Labels: **[O]** observed, **[I]** inference, **[U]** unknown. Page state stays DECODED.

## (a) Identity and evidence

- **[O]** All code is **ARM mode**, in `0x0109F9C8..0x010A03A8`, an area with no static caller in the reach graph (`fn_reach` empty for `0x010A0228`,
  `0x0109FFB4`, `0x0109FB60`); the base `0xF13A8000` is a literal-pool word at `0x010A032C` (loaded by `0x010A023C`, `0x010A02F0`, `0x010A0304`; the same value also sits at `0x010A03CC`, load site not checked). Re-checked r4 by disassembly.
- **[O]** Contradiction to the E9510 range label "GIC-400 distributor/CPU interface": the registers used (`+0x20`, `+0x2C`, `+0x100`, `+0x108`, `+0xD00..+0xD0C`) do
  not have GICD/GICC semantics (no `CTLR`, `ISENABLER`, `IAR`, `EOIR`; `+0x100` and `+0x108` carry a 4-bit state nibble with the values `0xE`, `0xF`, `8`, `9`, `0`).
  Treat the label as an unverified range guess. **[U]** real identity. Observation [I]: two channels (0, 1), a 6-byte value written to `+0xD08/+0xD0C`
  (bytes `b0,b1` in `+0xD08` bits 31:16, `b2..b5` in `+0xD0C`) and a busy status in `+0xD00` look like a station-address/command interface of a link controller.
- Evidence: E9510 (label), E9522 (not reached), census (8 registers, 15 sites, 7 accessors).

## (b) Current model status

- **[O]** Unmodelled; first touch hits the `cp.unmapped` catch-all (fail-closed). P0 only through "4 poll candidates", all bounded (below).

## (c) Register table (offsets from `0xF13A8000`, 32 bit)

| Offset | Acc | Behaviour | Meaning | Accessors (site) | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x020` | W | `3` (`0x0109FBEC`, fn `0x0109FBA8` reset/init) | init/reset command | `0x0109FBA8` | [O] |
| `+0x02C` | W | `1` (channel 0 done, `0x0109F9D8`), `2` (channel 1 done, `0x0109FA14`), then the callback in the channel object is called (`blx r5`) | **completion token** | `0x0109F9C8`, `0x0109FA04` | [O] |
| `+0x100` | R | `& 0xF` nibble state of **channel 0**: see (e); `tst #0xF` at `0x0109FFFC` (`0x010A00FC` in `0x010A00B4`); reached only when the channel word `[r0]` is 0 | channel 0 state nibble | `0x0109FFB4`, `0x010A00B4`, `0x010A0228` (r0 == 0 path) | [O] |
| `+0x108` | R | same for **channel 1** (`0x010A0060`, `0x010A0160`, `0x010A0288/0x029C`, `0x010A02F4`); reached when `[r0]` != 0 (`0x0109FFF0`/`0x010A00F0`: `cmp r2,#0`) | channel 1 state nibble | `0x0109FFB4`, `0x010A00B4`, `0x010A0228` (r0 != 0 path) | [O] |
| `+0xD00` | R | `!= 0` -> returns code `8` ("busy", `0x0109FFE0..0x0109FFEC`); polled in `0x010A01F8` for `== 1` | command status: 1 = busy/in progress; the poll is in `0x010A01B8` only, not in `0x0109FB60` | `0x0109FFB4`, `0x010A00B4`, `0x010A01B8` | [O] |
| `+0xD04` | W | `0` (`0x0109FB9C`, unconditionally after the data word); also `0x010A021C` (`strne`, value 0, only when the poll in `0x010A01B8` ended with `+0xD00 != 1` and the count was not exhausted) | command clear | `0x0109FB60`, `0x010A01B8` | [O] |
| `+0xD08` | W | `(b1 << 24) \| (b0 << 16)` of a 6-byte record (`0x0109FB74`); in `0x010A01B8`: `(b1<<24) \| (b0<<16) \| (arg<<8) \| 1` (`0x010A01D4`) | command word, bit 0 = start | `0x0109FB60`, `0x010A01B8` | [O] |
| `+0xD0C` | W | `b2 \| (b3<<8) \| (b4<<16) \| (b5<<24)` (`0x0109FB94`, `0x010A01F4`) | data word | `0x0109FB60`, `0x010A01B8` | [O] |

The census lists `+0xD00` as read only twice; `0x010A01F8` is a third read the census missed (base from a literal pool register `ip`).
Other state words (`[0x01A..]` objects at pool values `0x010A03B8..0x010A03CC`) hold channel objects, not registers.

## (d) Access sequences

1. Init `0x0109FBA8`: clears the channel object words (`+0x10`, `+0x14`, `+0x18`, `+0x24`, `+0x04`, `+0x00`), stores three callback words, `+0x20 := 3`.
2. Channel start `0x0109FFB4` / `0x010A00B4`: these are **not** per-channel functions. Both take a request object in `r0` whose first word selects the channel (`[r0] == 0`: channel 0, `+0x100`; otherwise channel 1, `+0x108`) and both can serve either channel. They differ only in the operation code handed to `0x0109FC40` (`r1 = 3` in `0x0109FFB4`, `r1 = 4` in `0x010A00B4`; `0x010A0034`, `0x010A0134`) and in the constants stored in the channel object (`1,3,1` vs `1,4,2`). Sequence: classify `0x0109FC08` (result 7 -> return it); `+0xD00 != 0` -> return `8`; selected `+0x100`/`+0x108` low nibble nonzero -> return `9`; else fill the channel object, call `0x0109FC40`, then `0x0109FF84`.
3. Timeout supervisor `0x010A0330` (invoked with `r1 = 0x2710` = 10000 loops): channel 0 object state word `==1` -> `0x010A0228(0, 10000)`; channel 1 state `==1` -> `0x010A0228(1, 10000)`; result passed to the registered callback.
4. Completion `0x0109F9C8` (ch0) / `0x0109FA04` (ch1): `+0x2C := 1|2`, callback, clear object state.
5. Command write `0x010A01B8(arg, rec6, count)`: `+0xD08`, `+0xD0C` writes, then the bounded `+0xD00` poll (section e), `+0xD04 := 0` on the success exit. `0x0109FB60(rec6)` only writes `+0xD08`, `+0xD0C`, `+0xD04 := 0` (no read of `+0xD00`, no poll).

## (e) Polls and waits

| Loop | VAs | Exit condition | Bounded? | Required read sequence | Plain storage |
| --- | --- | --- | --- | --- | --- |
| **ch state wait** (`0x010A0228(ch, n)`) | `0x010A0258..0x010A027C` (ch0), `0x010A029C..0x010A02C0` (ch1), reads at `0x010A0244/0258/0268/0308`, `0x010A02F4` | first read `nibble == 0xE` -> loop up to `n` times until nibble is `0xF` or `8`; any other first nibble goes straight to classification | **Yes**: `n` reads (10000 from `0x010A0330`) | nibble `0xE` then `0xF`/`8` (success path), or `0`/`8`/`9` directly | plain storage nibble 0 -> classification returns **1** immediately (no hang) |
| result codes of `0x010A0228` | `0x010A0280`, `0x010A0320` | `2` = timeout (counter reached 0); `1` = nibble in `{0, 8, 9}` or the `0x010A01B8` command did not return 1; the helper path runs for any other nibble | - | - | returns `1` |
| **cmd-busy** | `0x010A01F8..0x010A0208` | `+0xD00 != 1` | **Yes**: count in `r2` | `+0xD00` reads `!= 1` | passes (0) |

## (f) IRQ source(s)

- **[U]** None visible: no INTID table row names this page (E9522 `isr_roots: 0`); completion is delivered by callbacks and `+0x2C`.

## (g) Minimal MODEL SPEC

- Plain 32-bit storage with `+0x100` and `+0x108` reading `0` and `+0xD00` reading `0`. The CP then never waits (bounded polls return immediately). Fail closed on width != 4.
  No IRQ. Unmodelled: any channel traffic; a model that returns `0xE` first would make the CP spin up to 10000 reads before timing out (result `2`), so do not return `0xE` without a following `0xF`/`8`.

## (h) Open questions

- **[U]** Real block identity; who calls the driver (no static caller; likely an indirect callback table in the data area near `0x010A03B8`).
- Probe (needs-runtime, only if the code is reached): page `0xF13A8000`, register `+0x100`, expected nibble sequence `0xE`, then `0xF` or `8`, CP code `0x010A0258`.

State: left **DECODED**: identity unknown, reach unknown, the classification helpers `0x0109FC08/0x0109FC40/0x0109FF84` not decoded.
