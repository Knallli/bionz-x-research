# E9823 - The CP SIO driver API is a debug command table with no boot-path caller; the outbound display-wake queue has no production drain; the register window and INTIDs are named

Date: 2026-12-11. Round E9823 (continues the F31-H31 SIO thread, E9821/E9822; claim **C9433**).
Tools: `tools.research.a6700_disasm` (typed Thumb decode, `--cp --space ghidra`), `a6700_refs who`,
`a6700_binsearch consts`, `a6700_ram` (rung `e9772c-e36004`), `a6700_trace` (run-side, on the E9821/E9822
receipts). No camera, USB, SD, or host `/dev/mem` access. This round is the playbook §2d(c) static pass on
row F31-H31 (missing-model check, INVENTORY row C13).

## Question

E9822 named the `0x740017` SIO service handler and showed the id-4 display-wake request is posted to an
outbound queue that has no consumer. This round runs the §2d missing-model check: what starts the SIO
driver, which registers and INTIDs complete the transfer, and what the firmware does with the result.

## Observations [O]

1. **The entire `pbl_sio_*` driver API is a command/debug table, with no boot-path caller.** The table at
   `0x11A7E08` (name/fn/text triples, terminated by `0x0` at `0x11A7E6C`; rung read) lists
   `pbl_sio_set_func 0x578A04`, `pbl_sio_close 0x578B58`, `pbl_sio_start 0x578C14`,
   `pbl_sio_write_buffer 0x578EB4`, `pbl_sio_read_buffer 0x578FA8`, `pbl_sio_get_status 0x579084`,
   `pbl_sio_clear_buffer 0x57912C`, and the `send data & interrupt` test command `0x579194` (command names
   at `0xFC1B67..0xFC1BE9`). `a6700_refs who` on `pbl_sio_start 0x578C14` and on `pbl_sio_open 0x578A04`:
   **0 direct calls, 0 b.w, 0 movw/movt, 0 ldr literal, 1 pointer word each** (the table). No boot-path
   caller exists in `cpapp-b.bin`. In co-sim the command shell never runs, so the SIO driver never starts.
2. **`pbl_sio_start 0x578C14` (full decode) initialises the controller.** It registers 6 channels via
   `0xBDC212(n, fp)` and writes 32-bit SIO controller registers via `0x579318(addr, 4)`: channel block 0
   (`0xF1005000`) at `+0x0/+0x4/+0xC/+0x40`, block 1 (`0xF1006000`) at `+0x0/+0x4/+0x8`, and so on. The
   register window is **6 channel blocks `0xF1005000..0xF100A000`, stride `0x1000`**. Config/log calls go
   through `0x5F99A8`. No task-creation call appears in the decoded span.
3. **`INT_NO_SIO0..5` map to GIC INTID `0x1BC..0x1C1` (444..449).** The `ena_int` family `0x579194` uses a
   6-case TBB to map each `INT_NO_SIO_n` to its INTID and enables it via the interrupt-enable `0x5D8C0C(INTID)`
   (returns `os_rtn`); debug strings at `0xFC1CEA/0xFC1D20/0xFC1D56/0xFC1D8C/0xFC1DC2`
   (`ena_int(INT_NO_SIO0..4)`). The
   `dis_int` strings are at `0x5798EC/0x579934` (SIO0/SIO1).
4. **The SIO service queue ids are referenced ONLY by the type table `0xE7EF64`.** `a6700_binsearch consts`
   for `0x74007F`, `0x740080`, `0x74001A`: **0 construction sites**; the only literals are the type-table
   entries (`0xE7EF68`, `0xE7EF7C`, `0xE7EF70`). No code builds an outbound or reply queue id as a receive
   or drain target. `recv-cold` (E9821): no receive on the outbound queues `0x74007F..83`.
5. **Run side (E9821/E9822 receipts).** `pbl_sio_start 0x578C14` hits=0 over 42000 epochs; the completion
   callback `0x731C3C` hits=0; no access to `0xF1005000..0xF1008000` (`a6700_trace mmio --range`, E9821).
   The `0x9000/0xA000` blocks are start-gated in the same driver family, so no SIO register was touched.

## Inference [I]

- The display-wake request is posted to an outbound SIO queue whose only transfer code (`pbl_sio_*`) is a
  **debug command interface that never runs in co-sim**. There is **no production drain path** for the
  outbound queue inside `cpapp-b.bin` (no code builds the queue ids; no task receives on them). Combined
  with the absent SIO peer (INVENTORY X2 Bonobo / X1 Darwin / Piroshki audio), the wake chain cannot
  complete: the request is never transmitted, and the synchronous send returns by timeout (a failure path).
- The hardware controller contract is **partly** firmware-derived (register window, channel layout, INTIDs
  named) but **not fully**: the per-register data-path roles and the ISR are still `[U]`, and a register
  model alone would be **inert** because the driver start is debug-only-unreachable and the peer is absent
  (it would move no M0 gate and no scanout draw).

## Assumptions, failures, limits

- `[U]` per-register data-path semantics (which offset is TX data / RX data / status / control); the ISR for
  `INT_NO_SIO0..5` (GIC 444..449) and the status bits it tests and clears; what produced the boot-time
  one-hit receive on the reply queues `0x74001A..1E` (needs `r14` on the receive entry `0x559334`); whether
  a production SIO consumer exists outside `cpapp-b.bin` or the chain is dead in this firmware generation
  (cf. the E9812 vcom receiver); the channel/chip-select field of the id-4 request and which peer serves it.
- No new run was made this round; the run-side facts are the E9821/E9822 receipts.

## Model decision gate (owner decision required)

Completion of the wake chain needs an owner decision, because the hardware model cannot move it alone:

- **(a) Driver start.** `pbl_sio_start` has no boot-path caller (debug-table-only). Should co-sim start the
  SIO driver at boot as real hardware does, or is the start genuinely debug-only (and the request is
  expected to time out on real hardware too, which would make the chain dead)?
- **(b) Absent peer.** The SIO peer (Bonobo/Darwin) is absent from every input. Model the peer MCU, an
  `[A]` idle-level stand-in reply, or record the boundary? (Never a default-on fabricated reply.)
- **(c) Completion-model investment.** Decode the data-path/ISR for a completion model that still cannot
  complete without (a)+(b)?

Next static step if directed: decode the transfer helpers behind `0x57A42C` + the ISR for INTID 444..449 +
the register offsets' data-path roles, to finish the hardware contract.

## Repeatability

- Static: `a6700_disasm disasm --cp --space ghidra` at `0x578C14`, `0x579194`, `0x57A42C`; `a6700_refs who`
  at `0x578C14`, `0x578A04`, `0x11A7E2C`, `0xEE3DA2`; `a6700_binsearch consts --cp --only-hits` for
  `0x74007F/0x740080/0x74001A`; `a6700_ram --rung e9772c-e36004 --cp` at `0x11A7E10` (the command table)
  and `0xEE3D90`; `a6700_disasm strings-at` at `0xFC1B67..0xFC1BE9` (the command names).
- Run side: E9821 (`gate-e9821-sio-cold`, `gate-e9821-recv-cold`) and E9822 (`gate-e9822-xfer-cold`)
  receipts under `/home/simon/a6700-runs`.