# Page 0xF42A0000: VPH unit core (status INTID 0xA0, sync INTIDs 0xC6/0xC5, frame-apply task 0xB1)

Round 3 contract, static analysis only (worker `c-vph`). Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = file offset + `0x108000`). Labels: **[O]** observed in disassembly or a recorded run; **[I]** inference; **[U]** unknown; **[A]** assumption a model must record.
Companions: E9480 / E9481 (existing VPH and VFXMIX contracts, this document reconciles with them), the sub-pages `0xF42A1000`..`0xF42AE000` (AIC plane ports and plane groups) belong to other contracts.

## (a) Identity and evidence

- **[O]** The block is the CP's video-plane-handler (VPH) register unit. The CP image names the interrupt sources `VPH` (INTID `0xA0`), `VPH_NTSCV` (`0xC6`), `VPH_PALV` (`0xC5`) in its INTID name table `0x00E8CB98` (E9481 section 7); INTNO records `0x00E8C1F0`, `0x00E8C20C`, `0x00E8C228`.
- **[O]** Census (`page:0xf42a0000`): 269 registers (offsets listed in the appendix; 262 DECODED + 7 LOCATED before this round), 1403 sites (1370 R, 1243 W, 1210 RMW), 791 accessor functions, **0 poll candidates**, all base literals by `movw`/`movt` or `movs`/`movt`. The census does not list `+0x038`, `+0x0A0` and `+0x0A4` (their accessors use the `movs #imm8` + `movt #0xF42A` form) [O]; they are in the tables below.
- **[O]** Reach: roots `isr:0xC5`, `isr:0xC6` (depth 3) and `task:0xB1` (depth 3); not reached from boot lists 1/2; early boot unknown; 109 unresolved indirect transfers in the closure (the accessor wrappers `0x00BC9580..0x00BC9610` dispatch through the pointer tables `0x011A6088 + ...`, so many accessors are called indirectly) [O].
- Evidence: E9480, E9481 (sections 3..7), E9522 (finding 1: the sync ISRs do not read or clear `+0x38`), census `cpmap_query page:0xf42a0000`, disassembly cited per row.

## (b) Current model status

- **[O]** `sony-a6700-cp.c` has no region at `0xF42A....` and no VPH tick or sync source (`rg` for `F42A`, `vph`, `vsync` over `emulators/qemu-a6700`: only the unrelated comment at line 287 and the `cp-pipe` region at `0xF5410000`). A task brief mentioned a "VPH tick model in `sony-a6700-cp.c`"; **there is none** [O-neg]. INTIDs `0xA0`, `0xC5`, `0xC6` have no source (sim-priority: `isr-without-modelled-source:0xc5,0xc6`, P0).
- **[O]** First touch of any `0xF42A....` address falls to the catch-all `cp.unmapped` (fail-closed).
- **[O]** Do not confuse with the AP-side SYSV timing block at `0xF3402000` (`sony-a6700.c`, `A6700_SYSV_BASE`, INTID 69, opt-in `sysv-clock=on`): a different unit and interrupt; INTID 69 is not the VPH sync (`0xC5`/`0xC6`).
- **[I]** The VPH task `0x0054F828` (task `0xB1`) runs `0x00BCC1C8` once at start, which calls `0x00545FB4` (VPH init) and the first frame apply `0x00BCC2C2`. If the task is started, the **first VPH register touch is in that initial pass**. Within `0x00545FB4`, the earliest decoded unit access in code order is the `+0x0100` bit-field write through `0x00BCBAF6` (call site `0x00546030`), then `+0x00A8 = 0xF0` through `0x00BC95BA` (site `0x0054605E`); calls before `0x00546030` (`0x00B45942` x8, `0x00BA9332`) and the whole `0x00BACB02` init chain run earlier and their targets are [U].
- **[O]** Not touched in the 35.2 s E9350 mmio-trace run (no `F42A` receipt in any note under `artifacts/a6700-boot/analysis/notes`).

## (c) Register table

All registers are 32-bit unless noted. The table covers every register whose code shows hardware-relevant behaviour (status, enable, sync, debug marker); all other registers of the page are configuration storage and are inventoried in the appendix (offset and R/W/RMW counts, 269 of 269). The configuration groups with their field layout are in the second table (from E9481 sections 5.1..5.5 plus this round's readings).

### Unit-level and status registers

| Offset | Access | Bits tested, set or cleared; constants | Meaning | Accessors (site) | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x038` | RMW | low half rewritten, high half kept (`pkhbt r0,r0,r2`) | debug timing markers: low 16 bits mirror RAM halfword `0x02267730` (bit 11 around the frame apply, bit 9 in the NTSCV ISR, bit 10 in the PALV ISR), written by every call of `0x00BA9380`: unconditionally from the two sync ISRs (`0x00BC72DE`, `0x00BC73A4`); from the frame apply `0x00BCC2C2` only at `0x00BCC2D8` and `0x00BCC390`, which are gated by `0x00BB749E() == 1` (re-checked r4) | `0x00B9FDFE` (movs/movt, sites `0x00B9FE04..0x00B9FE0A`), via `0x00BC95BE` from `0x00BA9380` | [O] access, [I] meaning |
| `+0x0A0` | R | ISR tests bits 4, 5, 6, 7 (`tst #0x10`, `lsls #26/25/24`) | **VPH interrupt status** | `0x00B9FFE0` via `0x00BC95B2` (ISR call `0x00BC7528`) | [O] |
| `+0x0A4` | W | writes back the value read from `+0x0A0` (all bits, not only 4..7) | status clear [I W1C] | `0x00B9FFEA` via `0x00BC95B6` (tail call `0x00BC756E`) | [O] access, [I] meaning |
| `+0x0A8` | W | constant `0xF0` written once, init `0x00545FB4` at `0x0054605E` | interrupt enable of status bits 4..7 [I] | `0x00B9FFF4` via `0x00BC95BA` | [O] value, [I] meaning |
| `+0x048` | R / W | R single-bit reads of bits 16, 10, 9, 4 (`0x00B9FE0E/1C/2A/38`); W whole word (`0x00B9FF04`) | unit status/control word, **consumers of the bit reads not found** (no direct callers; reached through indirect pointer tables) | as listed | [O] access, [U] meaning |
| `+0x068` | R / W | R bit 16 (`0x00B9FE46`, direct `b.w` at `0x00BC95D6`); W whole word (`0x00B9FF54`) | [U] | as listed | [O] |
| `+0x088` | R / W | R bits 16, 10, 9, 4 (`0x00B9FEA4/B2/C0/CE`); W whole word (`0x00B9FFA4`) | [U] | as listed | [O] |
| `+0x04C`, `+0x06C`, `+0x08C` | R / W | whole-word getters (`0x00B9FF18`, `0x00B9FF68` direct `b.w` at `0x00BC95A2`, `0x00B9FFB8`) and setters (`0x00B9FF0E`, `0x00B9FF5E`, `0x00B9FFAE`) | [U] | as listed | [O] |
| `+0x028`, `+0x02C`, `+0x040`, `+0x044`, `+0x050`, `+0x054`, `+0x05C`, `+0x060`, `+0x064`, `+0x074`..`+0x084`, `+0x090`, `+0x094`, `+0x09C` | W | one whole-word setter each (`0x00B9FEDC`..`0x00B9FFD6`), no read-back in code; `+0x050` and `+0x090` are read once by the status logger | word-per-register block of the unit | `0x00B9FEDC..0x00B9FFD6` | [O] |
| `+0x070` | RMW | 3-bit fields at bits 22:20 (`0x00B9FE54`), 18:16 (`0x00B9FE64`), 14:12 (`0x00B9FE74`), 10:8 (`0x00B9FE84`), 2:0 (`0x00B9FE94`) | [U] | as listed | [O] |
| `+0x0100` | W (whole word, not RMW) | seven 1-bit fields composed from a 7-entry record by `0x00BCBAF6` into bits 29, 28, 24, 20, 16, 12, 0 (`orr` chain, no read of the register), then a plain `str r0,[r1]` in `0x00BA4D94` (`movw #0x100`, `movt #0xF42A`; tail-called from `0x00BCBB3A`); init `0x00545FB4` and mode switch `0x00BAD0B8` | output-path enables [I] | `0x00BCBAF6` | [O] (E9481) |
| `+0x0108` | W | `x << 4` (`0x00BCBB42`) or `(old bit 4) << 4 | 1` (`0x00BCBB4C`) | path-switch select (bit 4) and trigger (bit 0), mode switches only [I] | as listed | [O] (E9481) |
| `+0x002C` | W | constant `0x11` (`0x00BC94EE` from `0x00BAD064`) | [U] | | [O] (E9481) |
| `+0x0460`, `+0x0464` | RMW | `+0x460` bits 26:16 (get `0x00B9BE3C`, set `0x00B9BE4C`) and bits 11:0 (get `0x00B9BE5E`, set `0x00B9BE6E`); `+0x464` bits 23:16 (`0x00B9BE80`, `0x00B9BE90`); both read whole by logger `0x00BA7A42` | geometry fields [U] | as listed | [O] mechanics |
| `+0x0184` | RMW | bit 1 := 1 when the OSD apply succeeds, else 0 | OSD layer enable [I] | `0x00BA45FA` via `0x00BCBDC4` | [O] (E9481) |
| `+0x1004`, `+0x1520`..`+0x1528`, `0xF42A2004`, `0xF42A3004`, `0xF42A5218` | R | read only, in logger `0x00BA7A42` (end of frame apply) and `0x00BA84F8`; values logged, never branched on | status logging | `0x00BA7A42`, `0x00BA84F8` | [O] |

### Configuration groups (write-mostly; hardware behaviour not required by the CP code)

| Group | Offsets | Fields (from E9481 and the census) | Writers |
| --- | --- | --- | --- |
| geometry and scaler (OSD, slot 1) | `+0x0448`, `+0x044C`, `+0x0414`, `+0x041C`, `+0x018C`, `+0x0190`, `+0x045C`/`+0x04BC`, `+0x6500 + 0x200*i` | widths 12-bit, 13-bit pairs, scaler coefficients (E9481 5.3) | `0x00BBCDBA` walk |
| strip window/DCD, YUV (slot 1) | `+0x6000..+0x6094`, `+0x6x04..+0x6x78`, `+0x6E00 + 0x20*i` (`+0` bit 4 / bit 8 / bit 0, `+4` 13-bit, `+8` two 7-bit), `+0x6D00..+0x6D14`, `+0x0240..+0x0274`, `+0xE010/E070/E080/E090`, `+0xE01C/E07C/E08C/E09C` | E9481 5.5; field bit positions for `+0x6D00..+0x6D14` and `+0x6E00..+0x6E68` confirmed here (`0x00BA01AE..0x00BA02F2`, `0x00B9FFFE..0x00BA019C`) | `0x00BBF900` walk |
| field-2 / reader-type tables | `0xF42AE028`/`E058` (bits 10:8 RMW, bit 0 RMW and read), `0xF42AE020`/`E050` (24-bit address), `0xF42AE030`, `0xF42AE038` | E9481 5.4 | `0x00B9B70E`, `0x00B9B730`, `0x00B9B81E`, `0x00B9B840` |
| AIC plane ports | `0xF42A1280`, `1380`, `1400`, `1480`, `1580`, `4200`, `4280`, `4300` | port register protocol, **GO = `+0x00` bit 0**; the busy check (`0x00B44AAA`) is a single read (`and #1`), not a loop | separate contracts (AIC) |

## (d) Access sequences

**Init (task `0xB1` start, `0x0054F828`):** `0x00BCC1C8` -> `0x00BACB02` (large init fan-out, mostly RAM) -> `0x00545FB4`: `+0x0100` via `0x00BCBAF6`; `+0x00A8 := 0xF0`; then `0x00BCC2C2` once. Which VPH registers the fan-out touches before `0x00545FB4` is [U].

**Runtime (per frame), in the order that makes the CP apply a frame [O]:**
1. VPH sync interrupt, INTID `0xC6` (handler `0x00BC72AA`, arg `r0`) or `0xC5` (`0x00BC7370`). The handlers call the log/marker helper `0x006B0A5C(0x34/0x36/0x3A)` (gated by the RAM table `0x010C2694` entry `+0xC == 1`), RMW the RAM marker (bit 9 or 10 of `0x02267730`) in `0x00BA9380`, which then tail-calls `0x00BC95BE` -> `0x00B9FDFE` and writes `+0x38` (`ldr`/`pkhbt`/`str`) on every pulse; this ISR path is not gated by `0x00BB749E()` (re-checked r4 at `0x00BC72DE`, `0x00BC73A4`), update RAM state (`0x00BAD48E..0x00BAD4E2`), and: set flag `0x48` bit 0 (NTSCV) or bit 1 (PALV) through `0x00BCC5D8` (conditions: `0x00BAD506() == 0` and `0x00545E48(0) == 0`, or the `0x00BAD4BE` branch), and **start the sub-frame timer chain** (next item). They read and clear no VPH register (E9522 finding 1) [O].
2. Timer chain [O]: `0x00BC7420` clears counter `0x019CA2F8` and sets mode word `0x019CA2FC = 1`; `0x00BC7500(arg, type)` stores `type` into `0x019CA2FC` and arms a one-shot callback through `0x00BC75EC` -> timer service `0x007957C4(0x14, delay, callback 0x0054F369)` with `delay = arg + 0x104A` (NTSC) or `arg + 0x1388` (type 2, PAL). Callback `0x0054F368` increments the counter modulo 8 and acts, by counter value after increment: 1 -> event `0x400`; 2 -> event `0x200` (marker `0x37`); 3 -> `0x400`; 4 -> event `0x800` (plus `0x00BC743A(0x800)`, markers `0x35`, `0x38`); 5 -> `0x400`; 6 -> **event `0x100` (frame apply)**, marker `0x39`; 7 -> `0x400`. It re-arms itself while the counter is <= 6 (delay again `0x104A`/`0x1388`, plus the callback argument). The ratio 4170:5000 equals the NTSC:PAL frame period (16.68 ms : 20 ms) [I]; the delay unit is [U].
3. Task `0xB1` wakes on flag `0x48` (mask `0x3F3F13`): bit `0x100` -> `0x00BCC2C2`; bits `0x3` -> `0x00BCC2C2` only in VPH modes 6/7/8 (`0x00BAD1A0`); bit `0x10` -> `0x00BCC1C8` again; bits 16..19 -> `0x00BAB8D8(0..3)`. `0x200`, `0x400`, `0x800` are consumed by the same wait (their handlers are [U], not decoded here).
4. `0x00BCC2C2` order and register writes: E9481 section 4 and section 6 (port GO bits, `+0x0184` bit 1; no VPH commit/latch register [O-neg]; end: logger reads, marker off).
5. VPH status ISR (INTID `0xA0`, `0x00BC7524`): `r4 = +0x0A0`; for each of bits 4..7 set, flag `0x48` |= `0x10000 << (bit-4)`; then `+0x0A4 := r4` and return (the same value including unhandled bits).

**Reachability:** all of the above is reached from `task:0xB1` and `isr:0xC5/0xC6` only; not from boot lists 1/2.

## (e) Polls and waits

- **[O]** The page contains **no poll loop** (census: 0 poll candidates; the VPH ISRs, the task and `0x00BCC2C2` have no loop on a register of this page). The only waits are RTOS waits: task `0xB1` `wai_flg(0x48, ...)` (blocks until a source sets a flag bit; bounded only by events) and the timer service.
- **[O]** The AIC port busy check `0x00B44AAA` (`+0x00` bit 0 of an AIC port) is a single read in the apply path; it is not on this page. The GO write `0x00B44A36` sets bit 0 and does not wait.
- **Plain-storage read-back:** every register reads back the last write; no code on this page waits for a hardware-set bit, so plain storage cannot hang the CP **here**. The effect of plain storage on the status core: `+0x0A0` stays 0, so the VPH ISR (if ever raised) wakes nothing.

## (f) IRQ sources

| INTID | Name | Handler | Source register / ack | What it wakes |
| --- | --- | --- | --- | --- |
| `0xA0` | `VPH` | `0x00BC7524` | status `+0x0A0` bits 4..7; enable `+0x0A8 = 0xF0`; ack by writing the read value to `+0x0A4` [I W1C] | flag `0x48` bits 16..19 (mask `0x10000`..`0x80000`) -> task `0xB1` -> `0x00BAB8D8(0..3)`. Bits 0..3 and 8+ are never acknowledged by name; the write-back covers them |
| `0xC6` | `VPH_NTSCV` | `0x00BC72AA` | **no register**: no read, no ack; the source is the sync pulse itself [O] | flag `0x48` bit 0; arms the timer chain of section (d) |
| `0xC5` | `VPH_PALV` | `0x00BC7370` | same | flag `0x48` bit 1; arms the chain with type 2 |

INTNO record words (`+0x04/+0x08/+0x18`) = 2, 2, 2 on the sync interrupts, 2, 2, 0 on `0xA0` [O]; their meaning (edge/level) is [U]. Because the sync handlers have **no ack register**, the line must be modelled as a pulse/edge. GIC input = INTID - 32 (`0xC6` -> 166, `0xC5` -> 165, `0xA0` -> 128).

## (g) Minimal MODEL SPEC (opt-in, default off, fail-closed)

1. Region `0xF42A0000..0xF42AFFFF` (64 KiB), accepting accesses only at offsets that appear in the appendix inventory plus `+0x038`, `+0x0A0`, `+0x0A4` (and the sub-page offsets of the other VPH contracts); anything else stays `cp.unmapped`.
2. Storage: 32-bit registers read back the last write (bit-field RMW works unchanged).
3. Status core: `+0x0A0` = pending status bits (reset 0); a write to `+0x0A4` **clears** the written bits; `+0x0A8` is plain storage. Default: no source sets a status bit, so INTID `0xA0` never fires. A test hook may set bits 4..7 and raise INTID `0xA0` level-high while `(+0x0A0 & +0x0A8) != 0` (the ISR writes the full status back, which clears everything).
4. **Frame tick (the only behaviour needed to run the real VPH task):** a periodic one-shot pulse of INTID `0xC6` (NTSC) with period 16.68 ms (60/1.001 Hz) of guest time, derived from the CP clock; **[A]** the period and the choice of `0xC6` over `0xC5` are assumptions to be recorded in the model. Do not raise `0xC5` unless a PAL mode is programmed.
5. The sync pulse requires the CP's timer service (`0x007957C4`, the PBL timer channel modelled in `sony-a6700-cp.c`) to deliver the sub-frame callbacks; without it the apply (`0x100`) never runs. A host shortcut that sets flag `0x48` bit `0x100` directly is not an acceptable substitute (it would be a host decision in place of firmware behaviour); if the timer service is unavailable, record that the apply is not reached.
6. `+0x038`: plain storage (marker). Reads of `+0x048`, `+0x068`, `+0x088` bits 16/10/9/4 return the stored word (no hardware source known).
7. Unmodelled: pixel presentation, DMA from the AIC ports (GO semantics belong to the AIC/E9290 contract), VFXMIX, panel reader type, scaler and strip effects, the real frame period source, status bits 0..3 and 8+ of `+0x0A0`.

**Plain-storage consequence summary:** with storage only and no tick, the VPH task idles forever on flag `0x48` and no frame is applied (silent, not a hang). With the tick but without the CP timer service, the same. With both, `0x00BCC2C2` runs with every read returning the last written value (no busy/hardware wait on this page), which is sufficient to complete the apply.

## (h) Open questions and probes

- **Completeness:** this contract is partial. The status (`0xA0`), sync (`0xC5`/`0xC6`) and timer behaviour is described from the code paths above, but the consumers of events `0x200`, `0x400` and `0x800` in the `0x0054F828` dispatch are undecoded, so the model cannot yet be called complete for those events.

- **[U]** Whether task `0xB1` is created in the co-sim boot path (the first run that creates it will stop `cp.unmapped` at its first VPH register; the stop PC identifies the earliest init access).
- **[U]** The time unit of the delays `0x104A`/`0x1388` and the VPH timer service id `0x14`; the meaning of events `0x200`, `0x400`, `0x800` (consumers in `0x0054F828`'s dispatch, not decoded here).
- **[U]** Whether bits 0..3 of `+0x0A0` are ever set by hardware (enable `0xF0` excludes them).
- **Probe 1 (needs-runtime):** page `0xF42A0000`, register `+0x0A0`, expected: reads 0 or bit 4..7 only when the real VPH raises INTID `0xA0`; CP code `0x00B9FFE0` (via ISR `0x00BC7524`).
- **Probe 2 (needs-runtime):** register `+0x038` bit 11, expected: toggles 1 then 0 across one `0x00BCC2C2` when `0x00BB749E() == 1`; CP code `0x00BA9380` / `0x00B9FDFE`.
- **Probe 3 (needs-runtime):** with a tick model, the sequence of events `0x400, 0x200, 0x400, 0x800, 0x400, 0x100, 0x400` should arrive in this order, `0x100` the sixth callback after the sync; CP code `0x0054F368`.
- **Reconciliation:** E9481 (sections 4..7) is consistent with these observations; this round adds the sub-frame timer chain (items 1..2 of section (d)), which resolves the E9481 [U] "`0x100`/`0x200` event sources": they are the timer callback `0x0054F368`, armed by the sync ISRs. E9481's note that `0x0054F368` is "a callback registered at `0x00BC75EC` through `0x007957C4(0x14, ...)`" is confirmed. No contradiction with E9480, E9481 or E9522 was found; the E9510 item 5 refutation (E9522) holds.

## Appendix: census inventory (generated from the map)

| Offset | R | W | RMW | Accessor fns | Census state |
| --- | ---: | ---: | ---: | ---: | --- |
| `+0x000` | 12 | 8 | 8 | 8 | DECODED |
| `+0x004` | 12 | 8 | 8 | 8 | DECODED |
| `+0x008` | 12 | 8 | 8 | 8 | DECODED |
| `+0x00C` | 12 | 8 | 8 | 8 | DECODED |
| `+0x010` | 12 | 8 | 8 | 8 | DECODED |
| `+0x028` | 2 | 3 | 2 | 2 | DECODED |
| `+0x02C` | 0 | 1 | 0 | 1 | DECODED |
| `+0x030` | 8 | 8 | 8 | 4 | DECODED |
| `+0x040` | 0 | 1 | 0 | 1 | DECODED |
| `+0x044` | 0 | 1 | 0 | 1 | DECODED |
| `+0x048` | 5 | 1 | 0 | 6 | DECODED |
| `+0x04C` | 1 | 1 | 0 | 2 | DECODED |
| `+0x050` | 1 | 1 | 0 | 2 | LOCATED |
| `+0x054` | 0 | 1 | 0 | 1 | DECODED |
| `+0x05C` | 0 | 1 | 0 | 1 | DECODED |
| `+0x060` | 0 | 1 | 0 | 1 | DECODED |
| `+0x064` | 0 | 1 | 0 | 1 | DECODED |
| `+0x068` | 2 | 1 | 0 | 3 | LOCATED |
| `+0x06C` | 1 | 1 | 0 | 2 | DECODED |
| `+0x070` | 9 | 8 | 8 | 5 | LOCATED |
| `+0x074` | 0 | 1 | 0 | 1 | DECODED |
| `+0x078` | 0 | 1 | 0 | 1 | DECODED |
| `+0x07C` | 0 | 1 | 0 | 1 | DECODED |
| `+0x084` | 0 | 1 | 0 | 1 | DECODED |
| `+0x088` | 5 | 1 | 0 | 6 | LOCATED |
| `+0x08C` | 1 | 1 | 0 | 2 | DECODED |
| `+0x090` | 1 | 1 | 0 | 2 | LOCATED |
| `+0x094` | 0 | 1 | 0 | 1 | DECODED |
| `+0x09C` | 0 | 1 | 0 | 1 | DECODED |
| `+0x0A8` | 0 | 1 | 0 | 1 | DECODED |
| `+0x100` | 2 | 3 | 2 | 2 | DECODED |
| `+0x108` | 1 | 1 | 0 | 2 | DECODED |
| `+0x110` | 2 | 2 | 2 | 1 | DECODED |
| `+0x114` | 1 | 0 | 0 | 1 | DECODED |
| `+0x118` | 1 | 0 | 0 | 1 | DECODED |
| `+0x11C` | 5 | 0 | 0 | 5 | DECODED |
| `+0x120` | 3 | 0 | 0 | 3 | DECODED |
| `+0x128` | 4 | 0 | 0 | 4 | DECODED |
| `+0x12C` | 1 | 1 | 0 | 2 | DECODED |
| `+0x130` | 4 | 4 | 4 | 2 | DECODED |
| `+0x134` | 22 | 22 | 22 | 11 | DECODED |
| `+0x140` | 2 | 1 | 0 | 3 | DECODED |
| `+0x144` | 15 | 14 | 14 | 8 | DECODED |
| `+0x148` | 6 | 4 | 4 | 4 | DECODED |
| `+0x14C` | 4 | 4 | 4 | 2 | DECODED |
| `+0x150` | 4 | 4 | 4 | 2 | DECODED |
| `+0x154` | 9 | 6 | 6 | 6 | DECODED |
| `+0x158` | 2 | 2 | 2 | 1 | DECODED |
| `+0x15C` | 24 | 24 | 24 | 12 | DECODED |
| `+0x160` | 6 | 4 | 4 | 4 | DECODED |
| `+0x164` | 5 | 4 | 4 | 3 | DECODED |
| `+0x168` | 6 | 4 | 4 | 4 | DECODED |
| `+0x16C` | 9 | 6 | 6 | 6 | DECODED |
| `+0x170` | 2 | 2 | 2 | 1 | DECODED |
| `+0x180` | 1 | 1 | 0 | 2 | DECODED |
| `+0x184` | 16 | 16 | 16 | 8 | DECODED |
| `+0x188` | 4 | 4 | 4 | 2 | DECODED |
| `+0x18C` | 4 | 4 | 4 | 2 | DECODED |
| `+0x190` | 2 | 2 | 2 | 1 | DECODED |
| `+0x194` | 6 | 6 | 6 | 3 | DECODED |
| `+0x198` | 6 | 6 | 6 | 3 | DECODED |
| `+0x19C` | 22 | 22 | 22 | 11 | DECODED |
| `+0x1A0` | 4 | 4 | 4 | 2 | DECODED |
| `+0x1A4` | 6 | 6 | 6 | 3 | DECODED |
| `+0x1A8` | 2 | 2 | 2 | 1 | DECODED |
| `+0x1AC` | 14 | 14 | 14 | 7 | DECODED |
| `+0x1B0` | 12 | 8 | 8 | 8 | DECODED |
| `+0x1B4` | 4 | 4 | 4 | 2 | DECODED |
| `+0x1B8` | 4 | 4 | 4 | 2 | DECODED |
| `+0x1C0` | 2 | 1 | 0 | 3 | DECODED |
| `+0x1C4` | 15 | 14 | 14 | 8 | DECODED |
| `+0x1C8` | 6 | 4 | 4 | 4 | DECODED |
| `+0x1CC` | 4 | 4 | 4 | 2 | DECODED |
| `+0x1D0` | 4 | 4 | 4 | 2 | DECODED |
| `+0x1D4` | 9 | 6 | 6 | 6 | DECODED |
| `+0x1D8` | 4 | 4 | 4 | 2 | DECODED |
| `+0x1DC` | 24 | 24 | 24 | 12 | DECODED |
| `+0x1E0` | 6 | 4 | 4 | 4 | DECODED |
| `+0x1E4` | 5 | 4 | 4 | 3 | DECODED |
| `+0x1E8` | 6 | 4 | 4 | 4 | DECODED |
| `+0x1EC` | 9 | 6 | 6 | 6 | DECODED |
| `+0x1F0` | 2 | 2 | 2 | 1 | DECODED |
| `+0x200` | 10 | 10 | 10 | 5 | DECODED |
| `+0x204` | 2 | 2 | 2 | 1 | DECODED |
| `+0x208` | 6 | 6 | 6 | 3 | DECODED |
| `+0x20C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x210` | 10 | 10 | 10 | 5 | DECODED |
| `+0x214` | 2 | 2 | 2 | 1 | DECODED |
| `+0x218` | 6 | 6 | 6 | 3 | DECODED |
| `+0x21C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x220` | 11 | 10 | 10 | 6 | DECODED |
| `+0x224` | 2 | 2 | 2 | 1 | DECODED |
| `+0x228` | 6 | 6 | 6 | 3 | DECODED |
| `+0x22C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x230` | 10 | 10 | 10 | 5 | DECODED |
| `+0x234` | 2 | 2 | 2 | 1 | DECODED |
| `+0x238` | 6 | 6 | 6 | 3 | DECODED |
| `+0x23C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x240` | 11 | 10 | 10 | 6 | DECODED |
| `+0x244` | 2 | 2 | 2 | 1 | DECODED |
| `+0x248` | 6 | 6 | 6 | 3 | DECODED |
| `+0x24C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x250` | 10 | 10 | 10 | 5 | DECODED |
| `+0x254` | 2 | 2 | 2 | 1 | DECODED |
| `+0x258` | 6 | 6 | 6 | 3 | DECODED |
| `+0x25C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x260` | 10 | 10 | 10 | 5 | DECODED |
| `+0x264` | 2 | 2 | 2 | 1 | DECODED |
| `+0x268` | 6 | 6 | 6 | 3 | DECODED |
| `+0x26C` | 8 | 8 | 8 | 4 | DECODED |
| `+0x270` | 6 | 6 | 6 | 3 | DECODED |
| `+0x274` | 2 | 2 | 2 | 1 | DECODED |
| `+0x278` | 6 | 6 | 6 | 3 | DECODED |
| `+0x27C` | 6 | 6 | 6 | 3 | DECODED |
| `+0x284` | 1 | 0 | 0 | 1 | DECODED |
| `+0x288` | 1 | 0 | 0 | 1 | DECODED |
| `+0x28C` | 1 | 0 | 0 | 1 | DECODED |
| `+0x2A0` | 4 | 4 | 4 | 2 | DECODED |
| `+0x2A4` | 4 | 4 | 4 | 2 | DECODED |
| `+0x2C0` | 6 | 6 | 6 | 3 | DECODED |
| `+0x2C4` | 0 | 1 | 0 | 1 | DECODED |
| `+0x2C8` | 8 | 8 | 8 | 4 | DECODED |
| `+0x2D0` | 6 | 6 | 6 | 3 | DECODED |
| `+0x2D4` | 0 | 1 | 0 | 1 | DECODED |
| `+0x2D8` | 8 | 8 | 8 | 4 | DECODED |
| `+0x2E0` | 6 | 6 | 6 | 3 | DECODED |
| `+0x2E4` | 0 | 1 | 0 | 1 | DECODED |
| `+0x2E8` | 8 | 8 | 8 | 4 | DECODED |
| `+0x2F0` | 6 | 6 | 6 | 3 | DECODED |
| `+0x2F4` | 0 | 1 | 0 | 1 | DECODED |
| `+0x2F8` | 8 | 8 | 8 | 4 | DECODED |
| `+0x300` | 6 | 4 | 4 | 4 | DECODED |
| `+0x304` | 6 | 4 | 4 | 4 | DECODED |
| `+0x308` | 4 | 4 | 4 | 2 | DECODED |
| `+0x30C` | 15 | 12 | 12 | 9 | DECODED |
| `+0x310` | 2 | 2 | 2 | 1 | DECODED |
| `+0x318` | 3 | 2 | 2 | 2 | DECODED |
| `+0x31C` | 3 | 2 | 2 | 2 | DECODED |
| `+0x340` | 4 | 4 | 4 | 2 | DECODED |
| `+0x344` | 4 | 4 | 4 | 2 | DECODED |
| `+0x34C` | 6 | 6 | 6 | 3 | DECODED |
| `+0x350` | 2 | 2 | 2 | 1 | DECODED |
| `+0x358` | 2 | 2 | 2 | 1 | DECODED |
| `+0x35C` | 2 | 2 | 2 | 1 | DECODED |
| `+0x380` | 6 | 4 | 4 | 4 | DECODED |
| `+0x384` | 6 | 4 | 4 | 4 | DECODED |
| `+0x388` | 4 | 4 | 4 | 2 | DECODED |
| `+0x38C` | 15 | 12 | 12 | 9 | DECODED |
| `+0x390` | 2 | 2 | 2 | 1 | DECODED |
| `+0x398` | 3 | 2 | 2 | 2 | DECODED |
| `+0x39C` | 3 | 2 | 2 | 2 | DECODED |
| `+0x3C0` | 4 | 4 | 4 | 2 | DECODED |
| `+0x3C4` | 4 | 4 | 4 | 2 | DECODED |
| `+0x3CC` | 6 | 6 | 6 | 3 | DECODED |
| `+0x3D0` | 2 | 2 | 2 | 1 | DECODED |
| `+0x3D8` | 2 | 2 | 2 | 1 | DECODED |
| `+0x3DC` | 2 | 2 | 2 | 1 | DECODED |
| `+0x400` | 4 | 4 | 4 | 2 | DECODED |
| `+0x404` | 2 | 2 | 2 | 1 | DECODED |
| `+0x408` | 2 | 2 | 2 | 1 | DECODED |
| `+0x410` | 4 | 4 | 4 | 2 | DECODED |
| `+0x414` | 2 | 2 | 2 | 1 | DECODED |
| `+0x41C` | 2 | 2 | 2 | 1 | DECODED |
| `+0x420` | 5 | 4 | 4 | 3 | DECODED |
| `+0x424` | 6 | 4 | 4 | 4 | DECODED |
| `+0x428` | 4 | 4 | 4 | 2 | DECODED |
| `+0x42C` | 2 | 2 | 2 | 1 | DECODED |
| `+0x430` | 6 | 4 | 4 | 4 | DECODED |
| `+0x434` | 4 | 4 | 4 | 2 | DECODED |
| `+0x438` | 6 | 4 | 4 | 4 | DECODED |
| `+0x440` | 4 | 4 | 4 | 2 | DECODED |
| `+0x444` | 4 | 4 | 4 | 2 | DECODED |
| `+0x448` | 4 | 4 | 4 | 2 | DECODED |
| `+0x44C` | 2 | 2 | 2 | 1 | DECODED |
| `+0x450` | 2 | 2 | 2 | 1 | DECODED |
| `+0x454` | 4 | 4 | 4 | 2 | DECODED |
| `+0x458` | 4 | 4 | 4 | 2 | DECODED |
| `+0x45C` | 4 | 4 | 4 | 2 | DECODED |
| `+0x460` | 7 | 4 | 4 | 5 | LOCATED |
| `+0x464` | 7 | 4 | 4 | 5 | LOCATED |
| `+0x468` | 6 | 4 | 4 | 4 | DECODED |
| `+0x470` | 6 | 4 | 4 | 4 | DECODED |
| `+0x47C` | 4 | 4 | 4 | 2 | DECODED |
| `+0x480` | 2 | 2 | 2 | 1 | DECODED |
| `+0x4A0` | 4 | 4 | 4 | 2 | DECODED |
| `+0x4A4` | 4 | 4 | 4 | 2 | DECODED |
| `+0x4A8` | 4 | 4 | 4 | 2 | DECODED |
| `+0x4B0` | 4 | 4 | 4 | 2 | DECODED |
| `+0x4B4` | 2 | 2 | 2 | 1 | DECODED |
| `+0x4BC` | 4 | 4 | 4 | 2 | DECODED |
| `+0x4C0` | 3 | 2 | 2 | 2 | DECODED |
| `+0x4C8` | 4 | 2 | 2 | 3 | DECODED |
| `+0x500` | 14 | 14 | 14 | 7 | DECODED |
| `+0x504` | 4 | 4 | 4 | 2 | DECODED |
| `+0x508` | 4 | 4 | 4 | 2 | DECODED |
| `+0xA00` | 14 | 14 | 14 | 7 | DECODED |
| `+0xA04` | 4 | 4 | 4 | 2 | DECODED |
| `+0xA08` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC04` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC08` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC0C` | 8 | 8 | 8 | 4 | DECODED |
| `+0xC10` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC14` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC18` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC1C` | 8 | 8 | 8 | 4 | DECODED |
| `+0xC20` | 16 | 16 | 16 | 8 | DECODED |
| `+0xC24` | 8 | 8 | 8 | 4 | DECODED |
| `+0xC28` | 6 | 6 | 6 | 3 | DECODED |
| `+0xC2C` | 6 | 6 | 6 | 3 | DECODED |
| `+0xC30` | 6 | 6 | 6 | 3 | DECODED |
| `+0xC34` | 6 | 6 | 6 | 3 | DECODED |
| `+0xC38` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC3C` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC40` | 6 | 4 | 4 | 4 | DECODED |
| `+0xC44` | 6 | 4 | 4 | 4 | DECODED |
| `+0xC48` | 6 | 4 | 4 | 4 | DECODED |
| `+0xC50` | 6 | 4 | 4 | 4 | DECODED |
| `+0xC54` | 6 | 4 | 4 | 4 | DECODED |
| `+0xC58` | 6 | 4 | 4 | 4 | DECODED |
| `+0xC60` | 3 | 2 | 2 | 2 | DECODED |
| `+0xC64` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC80` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC84` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC88` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC8C` | 6 | 6 | 6 | 3 | DECODED |
| `+0xC90` | 4 | 4 | 4 | 2 | DECODED |
| `+0xC94` | 2 | 2 | 2 | 1 | DECODED |
| `+0xC9C` | 6 | 6 | 6 | 3 | DECODED |
| `+0xCA0` | 14 | 14 | 14 | 7 | DECODED |
| `+0xCA8` | 6 | 6 | 6 | 3 | DECODED |
| `+0xCAC` | 6 | 6 | 6 | 3 | DECODED |
| `+0xCB0` | 6 | 6 | 6 | 3 | DECODED |
| `+0xCB4` | 4 | 4 | 4 | 2 | DECODED |
| `+0xCC0` | 4 | 4 | 4 | 2 | DECODED |
| `+0xCC4` | 4 | 4 | 4 | 2 | DECODED |
| `+0xCC8` | 2 | 2 | 2 | 1 | DECODED |
| `+0xCD0` | 4 | 4 | 4 | 2 | DECODED |
| `+0xCD4` | 4 | 4 | 4 | 2 | DECODED |
| `+0xCD8` | 2 | 2 | 2 | 1 | DECODED |
| `+0xCE0` | 2 | 2 | 2 | 1 | DECODED |
| `+0xD04` | 4 | 4 | 4 | 2 | DECODED |
| `+0xD08` | 2 | 2 | 2 | 1 | DECODED |
| `+0xD0C` | 8 | 8 | 8 | 4 | DECODED |
| `+0xD10` | 4 | 4 | 4 | 2 | DECODED |
| `+0xD14` | 4 | 4 | 4 | 2 | DECODED |
| `+0xD18` | 2 | 2 | 2 | 1 | DECODED |
| `+0xD1C` | 8 | 8 | 8 | 4 | DECODED |
| `+0xD20` | 16 | 16 | 16 | 8 | DECODED |
| `+0xD24` | 8 | 8 | 8 | 4 | DECODED |
| `+0xD28` | 6 | 6 | 6 | 3 | DECODED |
| `+0xD2C` | 6 | 6 | 6 | 3 | DECODED |
| `+0xD30` | 6 | 6 | 6 | 3 | DECODED |
| `+0xD34` | 6 | 6 | 6 | 3 | DECODED |
| `+0xD38` | 4 | 4 | 4 | 2 | DECODED |
| `+0xD3C` | 4 | 4 | 4 | 2 | DECODED |
| `+0xD40` | 6 | 4 | 4 | 4 | DECODED |
| `+0xD44` | 6 | 4 | 4 | 4 | DECODED |
| `+0xD48` | 6 | 4 | 4 | 4 | DECODED |
| `+0xD50` | 6 | 4 | 4 | 4 | DECODED |
| `+0xD54` | 6 | 4 | 4 | 4 | DECODED |
| `+0xD58` | 6 | 4 | 4 | 4 | DECODED |
| `+0xD60` | 3 | 2 | 2 | 2 | DECODED |
| `+0xD64` | 2 | 2 | 2 | 1 | DECODED |
| `+0xDC0` | 4 | 4 | 4 | 2 | DECODED |
| `+0xDC4` | 4 | 4 | 4 | 2 | DECODED |
| `+0xDC8` | 2 | 2 | 2 | 1 | DECODED |
| `+0xDD0` | 4 | 4 | 4 | 2 | DECODED |
| `+0xDD4` | 4 | 4 | 4 | 2 | DECODED |
| `+0xDD8` | 2 | 2 | 2 | 1 | DECODED |
