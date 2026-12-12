# E9849 — the H31 SIO data-path static decode maps the register window, accessor families and reachability, and confirms the functional boundary (driver start debug-only, completion peer external, no firmware-derivable completion contract)

**Date:** 2026-12-12 · **Round:** E9849 · **Type:** static decode (no machine code, no run) · **Repo:** research only (no emulators change)

## Question

NEXT_SESSION's E9849 plan was a purely static decode of the H31 `[U]`: "who is the
peer of the service queue `0x740017`, what does the SIO data-path do, and does the
`[U]` resolve into a firmware-derivable contract?" E9823's stated "next static step"
was "the transfer helpers behind `0x57A42C` + the ISR for INTID 444..449 + the
register offsets' data-path roles." This round discharges that static step.

## Inputs and tools (identity)

- Image: `cpapp-b.bin` (the pinned-rung CP application firmware, resolved via
  `tools.research.a6700_address_map`).
- Tools: `tools.research.a6700_refs` (`mmio --census`, `who`, `strings`); Ghidra MCP
  available read-only but not required (a6700_refs covered the decode).
- No run and no machine code (static round per the NEXT_SESSION E9849 plan). Linear
  capstone sweeps were NOT used as evidence (F-214); every claim below is from the
  repository tools' structured output.

## Observation 1 — SIO register-window map (MMIO census, prefix `0xF100`)

`a6700_refs mmio --census --prefix 0xF100` over the SIO window `0xF1005000..0xF100B000`
(six channel blocks, stride `0x1000`, as modelled by `cp-sio-window` in E9848):

| Block | Base | Code-referenced offsets | Ref count |
|---|---|---|---|
| 0 | `0xF1005000` | `+0x0`, `+0x8`, `+0x10`, `+0x100` | 16, 2, 1, 2 |
| 1 | `0xF1006000` | `+0x4` | 1 |
| 2 | `0xF1007000` | `+0x0` | 1 |
| 3 | `0xF1008000` | `+0x4` | 1 |
| 4 | `0xF1009000` | `+0x0` | 1 |
| 5 | `0xF100A000` | `+0x4` | 1 |

Block 0 is the hot block (`+0x0` carries 16 references across 16 functions). Single
references at `0xF10072DC`, `0xF1007843`, `0xF100A03D`, `0xF100A802` fall outside the
six-block stride and are likely adjacent devices; they are not attributed here.

Note: the code-referenced block-0 offsets (`+0x0/+0x8/+0x10/+0x100`) are the data-path
view from the census; E9823's block-0 register set (`+0x0/+0x4/+0xC/+0x40`) reflects a
different (hardware-layout or encoding) view. Both are recorded; neither is retracted.

## Observation 2 — accessor families

Two firmware families reference the SIO window:

- **`pbl_sio_*` driver family** (`0x578900..0x57A620`): `0x578A04`, `0x578B58`,
  `0x578C14` (Pbl_Sio_Start), `0x578EB4`, `0x578FA8`, `0x579084`, `0x57912C`,
  `0x579194` (ena_int), `0x579A8C`. This is the debug command API (E9823: command
  table `0x11A7E08`, terminator `0x11A7E6C`, zero direct callers).
- **`0xBDBxxx` register-helper family** (small functions, 11–19 instructions, zero
  string references): `0xBDBB62`, `0xBDBCB4`, `0xBDBCEC`, `0xBDBD6C`, `0xBDBD8C`,
  `0xBDBDAC`, `0xBDBDC8`, `0xBDBDFA`, `0xBDBEB2`, `0xBDBF32`, `0xBDBF4E`, `0xBDBF6E`,
  `0xBDBF8E`, plus call-sites `0xBDBFFA`, `0xBDC0DE`, `0xBDC212`.

## Observation 3 — reachability (who calls the accessors)

`a6700_refs who` over the helper entrypoints:

- **`0xBDC212` (channel-registration): 12 direct calls, ALL inside fn `0x578C14`
  (Pbl_Sio_Start)** (`0x578C2C`, `0x578C66`, `0x578CC0`, `0x578D18`, `0x578D6E`, ...).
  Channel-registration is reachable only from Pbl_Sio_Start.
- **`0xBDBFFA`: 5 direct calls** — `0x578A28`/`0x578ACA` (fn `0x578A04`, pbl driver),
  `0x579282` (fn `0x579194`, ena_int), `0x579C1C` (fn `0x579A8C`, pbl family),
  `0xA8BAEE` (fn `0xA8BAB0`).
- **`0xBDC0DE`: 1 direct call** — `0x579BDA` (fn `0x579A8C`, pbl family).

fn `0xA8BAB0` (the `0xA8B..0xA8C` region): no string references, 62 instructions; its
callers are all in the same `0xA8B`/`0xA8C` family (`0xA8BA06`, `0xA8BB5E`, `0xA8BB8A`,
`0xA8BFBA`, `0xA8C1B4`, `0xA8C45A`). Its co-sim activity is `[U]` (static round — no
trace run was performed).

## Observation 4 — driver start is debug-only (dead in co-sim)

Pbl_Sio_Start (`0x578C14`), ena_int (`0x579194`) and channel-registration (`0xBDC212`)
all belong to the `pbl_sio_*` debug command API (E9823: zero boot callers; E9821 run
`gate-e9821-sio-cold`: `pbl_sio_start` never invoked even over 42000 cold epochs).
This round's reachability check confirms channel-registration (`0xBDC212`) is called
only from Pbl_Sio_Start. The data-path gated behind driver start is therefore
functionally dead in co-sim.

## Observation 5 — the peer of `0x740017`

- **Dispatch peer (CP-internal):** the service-queue `0x740017` receiver is handler
  `0x5795C4` (radix dispatch, ran 702x in co-sim per E9812). It posts to the outbound
  queue `0x74007F..83` and does not touch SIO registers directly.
- **Completion peer (external):** the outbound queue `0x74007F..83` has no consumer
  (`pbl_sio_start` never runs). Completion requires the external SIO bus peer (X2
  Bonobo / X1 Darwin, E9821/E9823) to drain the queue and return SUCCESS. The peer
  firmware is not present in any available image (`ghidra_mcp status`: cpapp-b.bin,
  im.elf, kernel, 120 .ko, libraries — no Bonobo/Darwin). The completion peer protocol
  is therefore not firmware-derivable from the available inputs.

## Conclusion

- **Structural `[U]` RESOLVED:** the SIO register-window map (block offsets), the
  accessor families (`pbl_sio_*` + `0xBDBxxx` helpers) and the reachability
  (`0xBDC212` ← Pbl_Sio_Start only; `0xBDBFFA` ← pbl driver / ena_int / `0x579A8C` /
  `0xA8BAB0`; `0xBDC0DE` ← `0x579A8C` only) are now decoded. This discharges E9823's
  "next static step" (the register offsets' data-path roles).
- **Functional boundary CONFIRMED:** the data-path is gated behind a driver start that
  is debug-only (dead in co-sim); the outbound queue has no consumer; the completion
  peer is external (not firmware-derivable). No functional SIO completion model can be
  built from firmware-derived inputs. The register-window model (`cp-sio-window`,
  E9848, default-off/inert) remains the maximal buildable artifact. The H31 wake chain
  stays HARD-blocked (E9842).
- **`0xA8BAB0` caveat:** the only potentially-active reachability into the helper
  family is via fn `0xA8BAB0` (activity `[U]`); even if active, its accesses are to
  plain storage (`cp-sio-window`) and move nothing (E9848 run: no UNMAPPED stop, AP→CP
  publish unchanged). It does not unblock the wake.

## Assumptions and failures

- `[A]` fn `0xA8BAB0` activity is `[U]` (static round — no trace run); recorded as a
  caveat, it does not change the conclusion.
- No probe run this round (static decode per the NEXT_SESSION E9849 plan).
- The odd offsets (`0xF10072DC`/`843`, `0xF100A03D`/`802`) are not attributed (likely
  adjacent devices); they are out of scope for the six-block SIO stride.

## Repeatability

- `python -m tools.research.a6700_refs mmio --census --prefix 0xF100` (register map).
- `python -m tools.research.a6700_refs who 0xBDC212` / `who 0xBDBFFA` / `who 0xBDC0DE`
  / `who 0xA8BAB0` (reachability).
- `python -m tools.research.a6700_refs strings 0xA8BAB0` (no strings).
- Image identity via `tools.research.a6700_address_map`.

## Next boundary

The H31 functional contract (the peer completion protocol) is not firmware-derivable
(the peer is external). To unblock: (a) an owner decision permitting peer-protocol
fabrication (currently forbidden by the fabrication limits), (b) new firmware/images
containing the SIO peer (Bonobo/Darwin), or (c) a host-side SIO peer model with a
decoded message format (not available — the protocol is undecoded from current
inputs). The frontier row F31-H31 records this. `cp-sio-window` (E9848) is the maximal
buildable artifact.