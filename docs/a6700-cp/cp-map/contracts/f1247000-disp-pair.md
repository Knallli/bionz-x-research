# Page 0xF1247000: second instance of a two-channel output block (partner page 0xF1246000)

Round 3 contract (partial), static analysis only. Image `cpapp-b.bin` (SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`,
VA = file offset + `0x108000`). Labels: **[O]** observed, **[I]** inference, **[U]** unknown. Page state stays DECODED (see end).
Companions: [f1388000-scu.md](f1388000-scu.md), [f1250000-disp-panel.md](f1250000-disp-panel.md).

## (a) Identity and evidence

- **[O]** The code addresses two identical 5-register blocks, `0xF1246000` (channel 1) and `0xF1247000` (channel 2), reached as base `0xF1246000` and
  `base + 0x1000` (`0x007241F4`, `0x00723FDC`/`0x00723FF0`). The census sees `0xF1247000` (46 sites, 6 accessors) and treats `0xF1246000` as a
  separate page (not assigned here). Each accessor selects the channel with a mode argument `1`, `2` or `3` (`3` = both).
- **[I]** A paired per-channel output stage (reset/enable bit 5 pulse in `+0x4`, field in bits 13:8, flag bits in `+0x8`, bit 25 of `+0xC`), driven together with the
  SCU select groups `+0x000` and `+0x300` of `0xF1388000` (masks `8/0x10/0x18` and `0x2000/0x4000/0x6000` follow the same 1/2/3 coding).
  Function not named by any string; **[U]**.
- Evidence: E9510 (no range label: "unattributed device page"), E9522, census, disassembly below. Reached only from task `0xB1` at depth 13
  (`0x00723D28`) and tasks `0x47`/`0xB1`; the function `0x00724326` is the task entry (census "touched by task 0x47 entry 0x00724326").

## (b) Current model status

- **[O]** Unmodelled; first touch hits the `cp.unmapped` catch-all (fail-closed). Sim-priority P0 only because of a poll candidate that is a false positive (see (e)).

## (c) Register table (offsets from `0xF1247000`; the same layout at `0xF1246000`)

| Offset | Acc | Behaviour | Meaning | Accessors (site) | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x000` | RMW | `bic #1`, then `bic #3` written as two stores (`0x007241F8`, `0x00724200`, `0x00724208`, also `0x00724234..0x00724240` for the second channel) in the disable path; read in the dump `0x007242F0` | channel run/enable bits 1:0 (cleared in two steps) [I] | `0x00724028`, `0x007241B0`, `0x0072427A` | [O] |
| `+0x004` | RMW | `bic 0x3F00` then `orr 0x20` as two stores (`0x007241E2..0x007241F0`): bit 5 set after clearing the field in bits 13:8; also `\| 0x20` / `& ~0x20` pulse in `0x00723DAC..0x00723DC6`; `0x00723F72`: field `bits 7:3 \| bits 15:8 \| bits 23:16 \| bits 31:24` plus `(v & 3)`; `0x00723E14`: `(v & ~0x8C000) \| (arg << 14) \| 0x80000` | config/reset word | `0x00723D28`, `0x007241B0`, `0x0023128C`, `0x00231368` | [O] |
| `+0x008` | RMW | `bic 0x7800`, then flags `0x800` (`arg0 == 1`), `0x1000` (`arg1 == 1`), `0x2000` (`arg2 == 1`) (`0x002312EA..0x002312F4`) | per-channel flag nibble | `0x0023128C`, `0x0072427A` | [O] |
| `+0x00C` | RMW | `bic 0x0C000000` / `bic bit 25` (`0x00723DF0..0x00723DFE`, `0x0072420C..0x00724212`) | clock/pad enable bits 27:26, 25 | `0x00723D28`, `0x00724028`, `0x007241B0` | [O] |
| `+0x010` | R | dump read (`0x007240E4`, `0x00724300`) | [U] | `0x00724028`, `0x0072427A` | [O] |

## (d) Access sequences

1. `0x00723D28(cfg r0 (idx <= 9, group <= 0xF), mode r1)`: select table `0xD2B9A8` (mode 3) or `0xD2BC28`, record `[tbl + idx*0x40 + group*4]` must be non-zero; then for mode 3: SCU `+0x004 := 0x18`,
   SCU `+0x308 := 0x6000`, pulse bit 5 of `0xF1246004` and `0xF1247004` (set, clear), a delay (`0xBD1726`, count `0x32`), `+0xC` bits 27:26 handling, `+0x4` field programming.
   For mode 1 (`0x00723FA8`): SCU `+0x004 := 8`, `+0x308 := 0x2000`; for mode 2 (`0x00723E3A`): SCU `+0x004 := 0x10`, `+0x308 := 0x4000`.
2. `0x007241B0(mode)` disable: field clear, bit 5 set, `+0x0` bits cleared in two steps, `+0xC` bit 25 cleared.
3. `0x0023128C(cfg, mode)` / `0x00231368` (called from `0x00723EA2`, `0x00723EF8`, `0x007236FE`, `0x00723714`, `0x0072418E`): flag nibble programming (`+0x8`) and `+0x4`.
4. `0x0072427A` dump (`0x007237E2` caller): reads `+0x0`, `+0x4`, `+0x8`, `+0xC`, `+0x10`.

## (e) Polls and waits

- The census poll candidate `+0x004` at `0x00723E14` is **not a poll**: the loaded value is masked, OR-ed with `arg << 14 | 0x80000` and stored back (`0x00723E1A..0x00723ECA`). No other loop reads this page. **[O]**
- There is no wait on this page. The only delay is `0xBD1726` with count `0x32` (timer wait, not register-driven).
- **Correction 2026-12-12 (E9883): the sentence above is superseded.** `0x00724028` (video output unit enable) polls `+0x010` bit 0 (up to 10 reads, 10 ticks apart, unit 1 `0xF1246010`, unit 2 `0xF1247010`) after `+0x000 |= 1` and `+0x000 |= 2` and returns 4 on timeout. This part was marked not decoded in (h). `+0x010` is therefore not dump-only. Model `cp-vout-ready` ([A] ready condition `(+0x000 & 3) == 3`); see [E9883](../../../evidence/9883-a6700-cp-video-output-units-0xf1246000-7000-poll-a-ready-bit-cp-vout-ready-lets-the-first-osd-post-and-go-run.md).

## (f) IRQ source(s)

- None visible. **[U]**

## (g) Minimal MODEL SPEC

- Plain 32-bit storage for `0xF1246000..0xF1247FFF` (two pages, so that both channels exist); no side effects; read-back of what was written. Fail closed on width != 4.
  Status: no readiness behaviour is required by any code path seen. Unmodelled: pixel/serial output.

## (h) Open questions

- **[U]** Block function; whether `0xF1246000` has a distinct census contract needing the same model; the end of the `0x00724028` sequence (not fully decoded: its `+0x0`, `+0xC` RMW pairs at `0x00724076`..`0x00724152` follow the same bit-clear pattern).
- No needs-runtime probe is required for the CP to proceed.

State: left **DECODED** (not CONTRACT): functions `0x00724028` and `0x00231368` are not fully decoded and no runtime value for `+0x010` is known.
