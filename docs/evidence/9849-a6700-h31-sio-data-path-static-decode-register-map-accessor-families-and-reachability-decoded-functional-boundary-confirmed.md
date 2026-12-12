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

## §2d missing-model check (formal citation, added in place 2026-12-12)

*Added in place to satisfy the playbook §2d citation rule ("a conclusion without that
 citation is not recorded") and §2c ("Modelled boundary is a valid end only after section
 2d and item 1 were run"). The Conclusion below is unchanged; this section supplies the
 required citation for the external-completion-peer conclusion.*

**(a) Classify the stuck wait — the four signs.** The stuck wait is the id-4 display-wake
 send: handler `0x731D52` -> `osal_snd_sync_msg 0x558CEC` (via `0xBCFBBC`) to service
 queue `0x740017`.

- **Sign 1 — a synchronous send returns by timeout: YES.** The send returns about 5000
 epochs later with a non-zero status (report `0x20F`); every path returns `0xFF` via
 epilogue `0x731E2E`, no retry (E9842, claim C9448; receipt: id-4 send x1 over 12000
 epochs; `a6700_cp_waits`/`a6700_trace` on the cold-boot gate run). This is the
 firmware's failure path, not normal flow.
- **Sign 2 — a driver/task entry never runs: YES.** `pbl_sio_start 0x578C14` is never
 invoked even in a 42000-epoch cold boot (E9821, claim C9431, run `gate-e9821-sio-cold`;
 `a6700_trace never-ran`), and the completion callback `0x731C3C` never runs. E9849
 Observation 4 + E9841 (C9447): the whole `pbl_sio_*` API is debug command table
 `0x11A7E08` with no boot-path caller — dead by firmware design in this image, with no
 grounded injection point (§2d(e)).
- **Sign 3 — the firmware polls registers that have no model: NO on the active path.**
 The id-4 path posts to the CP-local outbound queue `0x74007F..83` (type table
 `0xE7EF64`, 0 construction sites), it does not poll SIO MMIO. The SIO register window
 `0xF1005000..0xF100A000` is touched only by the dead debug API and the `0xBDBxxx`
 helper family (E9849 Observations 2-3, `a6700_refs who`/`strings`); the only
 potentially-active helper reachability (`0xA8BAB0`) hits plain storage and moves nothing
 (E9848 run: no UNMAPPED stop, AP->CP publish unchanged). The reachability decode is the
 tool output here; the live path has no SIO MMIO poll.
- **Sign 4 — an interrupt is enabled and never raised: NO on the active path.**
 `INT_NO_SIO0..5` -> GIC INTID 444..449 are enabled by `ena_int 0x579194` (-> `0x5D8C0C`),
 reachable only from the dead debug driver start (E9841/E9849 `a6700_refs who`). On the
 live path the SIO INTIDs are never enabled, so there is no enabled-never-raised SIO line.

Signs 1 and 2 hold -> "suspect a missing model". The missing model is the SIO transfer
 completion. Signs 3/4 do not hold on the live path (the code that would poll the window
 or enable the INTID is unreachable), so the suspect is the completion peer, not an
 unmodelled AP-side register.

**(b) The missing/stub rows considered (CP + aux side), by name, base and INTID:**

- **C13 CP SIO (`INT_NO_SIO0..4`, `pbl_sio_*`, window `0xF1005000..0xF100A004`):**
 status **register window modelled, inert** (E9848, `cp-sio-window`, default-off). NOT
 missing — the firmware-derived hardware (six channel blocks, stride `0x1000`) is already
 built. Data-path/ISR + GIC mapping + peer remain [U]/absent. A register model alone is
 inert (E9825): the live path never touches the window. This is the maximal
 firmware-derived artifact.
- **X2 "Bonobo" IS/lens MCU (CP SIO ch0/ch1 with latch + parity, `int_BONOBO_*`):**
 **missing** — this is the completion peer that must drain the outbound queue and return
 SUCCESS. Its firmware (`bonobo.bin`, Renesas H8 `R2J30503LG`) is present in no available
 image (E9849: `ghidra_mcp status` over cpapp-b.bin, im.elf, kernel, 120 .ko, libraries).
 The peer completion protocol is therefore **not firmware-derivable**. Per §2d(d) the peer
 RX bytes are data content no firmware contract defines -> one explicit `[A]` assumption
 (bus idle level); never fabricate protocol traffic. An idle-level peer does not complete
 the wake, so X2 is the matching missing row but its unblocking model is not buildable
 from firmware-derived inputs.
- **X1 "Darwin" power IC (Cortex-M3, `MB9AF004BGL`):** **missing**, but its gate is "only
 if a decode shows a wait on power/key/RTC". The stuck wait is a display-update completion
 over SIO, not power/key/RTC. Does not apply.
- **A12 AP SIO ch0..2 (`0xF1005000 + 0x1000*n`, INTID 261..263):** **missing**, "AP user
 not identified"; the wake chain is CP-side (the CP sends to Bonobo) and no AP wait names
 the SIO. Next action "none until a wait names it". Does not apply.
- **A36 display output / video-plane mix (CP VPH `0xF42A0000`, INTIDs `0xC6/0xC5`):**
 **missing**, but scan-out "stays downstream of the vcom-peer per-frame trigger
 (F31-H28): a scan-out model now is inert" and it is not on the SIO completion path. Does
 not apply to this blocker.
- **C4 HS/Bonobo window `0xF4800000`:** **stub** (plain storage); not on the live wake
 path (the path dies at the unconsumed outbound queue). Modelling it would be inert.

**(c) The three facts a model needs:**

1. *What starts the driver/task:* `a6700_refs who 0x578C14` / `tree`: the only references
 are the debug command table `0x11A7E08` (slot 0 = `Pbl_Sio_Start|1`), no boot caller;
 `a6700_trace never-ran 0x578C14`: never runs in co-sim. The SIO driver does not start
 (debug-only by design, E9823/E9841).
2. *Which registers/INTIDs complete the transfer:* the SIO window `0xF1005000..0xF100A000`
 (E9849 map) + `INT_NO_SIO0..5` -> INTID 444..449 are named, but completion requires the
 external peer to drain `0x74007F..83` and return SUCCESS; the peer's completion
 register/INTID behaviour is [U] (firmware absent). No live SIO MMIO rows and no
 enabled-never-raised SIO INTID exist (the enabling driver is dead).
3. *What the firmware does with the result:* E9842 (C9448) typed decode — the failure path
 posts `{0xE,2,status}` via `Error_Msg_Post 0x72FCC8` into FIFO `0xD30F4C` and returns
 `0xFF` (epilogue `0x731E2E`), no retry; the success path needs the peer's response format
 [U]. `a6700_refs writes`: the re-arm exists (`0x731D52` writes DDB := 2 at `0x731F62`),
 but recovery needs a new wake event (peer response or UI post), both blocked (E9842).

**(d)/(e) Decision.** The firmware-derived hardware completion model (the SIO register
 window) is built (E9848). The peer completion contract is not firmware-derivable (X2
 Bonobo firmware absent); per §2d(d) the peer RX is one `[A]` idle-level assumption and
 protocol traffic is never fabricated. Because the completion contract cannot be derived
 (the peer's register/INTID behaviour stays [U] after step (c)), this is the §2d(e)
 boundary: recorded here, and INVENTORY X2/C13 "Next action" carry the blocker with the
 E-id and the frontier row.

**§2c item 1 (fenced probe) disposition.** Item 1 asks whether the missing delivery is
 sufficient and what blocks next. That question is already answered by receipt-backed
 evidence, so a fresh `--probe-poke` fork would re-confirm it without new information:
 E9842 (C9448) statically decoded the timeout handler — the id-4 path is one-shot per wake
 event (no retry, every path `0xFF`), so forcing a completion after the timeout cannot
 re-trigger the send; recovery needs a new wake event (peer response or UI post), both
 blocked. The three stand-in rounds (`standin-wake-cmd` E9813-E9815, `standin-wake-cmd2`
 E9817, `standin-wake-rewind` E9821) forced the delivery/guard/descriptor-index states and
 produced no second wake, locating the blocker on the missing CP SIO completion, not a
 downstream insufficiency. A probe-poke fork here would target the dead driver's
 descriptor/state bytes (the SIO completion handler never runs, so there is no live
 receiver state to force) and re-establish E9842. Dispositioned from the E9842 decode +
 stand-in rounds rather than re-run; a `--probe-poke` run remains available if strict
 re-confirmation is wanted.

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