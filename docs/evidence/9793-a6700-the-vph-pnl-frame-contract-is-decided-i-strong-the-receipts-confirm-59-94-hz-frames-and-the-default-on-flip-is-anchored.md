# E9793 — the VPH_PNL frame contract is decided [I-strong]: the receipts confirm 59.94 Hz frames and the default-on flip is anchored

- Date: 2026-12-11
- Round: E9793 (F31-H6 decision round; no new run, no code change)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H6 (open -> supported)
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown
- Inputs: run `e9792-c1` receipts (`/home/simon/a6700-runs/e9792-c1/cp/stderr.log`,
  29 model receipts; the run used the current emulators tree, HEAD `1aadf24`,
  QBIN `fm-e9789` sha `c859537b1bd7ac45`), code reads in
  `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` (instance_init defaults,
  `cp_defon_resolve`, property setters), the row's own owner_note decision rule.

## 1. [O] Receipt analysis (e9792-c1)

The `cp-vph-pnl-frame` model receipts in the CP stderr log:

- Frame intervals are constant: frame 1 at 333 925 718 ns, frame 2 at
  350 609 050, frame 3 at 367 292 384, frame 4 at 383 975 716 — deltas
  16 683 332 / 16 683 334 / 16 683 332 ns. Frames 1900 -> 2000:
  (33 683 908 384 − 32 015 575 084)/100 = 16 683 333.0 ns/frame — the rate
  holds across the whole run.
- 16.683 ms = **59.94 Hz** = 54 MHz / 900 900 clocks — the E9648 clock model
  is receipt-confirmed end to end (the rate is [O]; the 54 MHz attribution
  stays [I] as in E9648, no constructed constant in the firmware).
- VFC2 MAIN_L counts 1, 2, 3, 4 ... 0x76c (frame 1900), 0x7D0 (frame 2000) —
  one increment per VPH_PNL frame, 24-bit wrap not yet reached in the window.
- Unit-2 input 15: channels 0x40 set, status alternates 0x40/0x44 — the frame
  event reaches the router input as the contract states.

## 2. [O] The default-on flip is anchored (code reads)

- `sony_a6700_cp_instance_init` sets `vph_pnl_frame = true` under the owner
  decision comment "2026-12-10: hardware models are integrated default on
  (=off is the control)". The flip the row asked for is already in the tree;
  the presets pass `cp-vph-pnl-frame=on` explicitly, which is now redundant
  (the `e9771-head` preset description already says "default on").
- Equivalence of the default and explicit paths [I, code read]:
  `CP_DEFON_DROP(!s->vph_sync || s->evr_diag_input == CP_VPF_INPUT,
  vph_pnl_frame, ...)` drops the model only when the prerequisite `vph_sync`
  is off or the diagnostic stand-in owns input 15; the defaults are
  `vph_sync = true` and `evr_diag_input = -1`, so the drop never fires and
  `defon_explicit` only guards against that drop. Default-on runs therefore
  behave exactly like the explicit-`on` runs the receipts come from.

## 3. Decision

F31-H6 is **decided (supported)** on the row's own rule: "Without camera
access, the remaining [A]/[U] items do not affect any run from the rung, and
the coordinator decides the default-on flip."

- The contract (VFC2 `0xF5411484[23:0]` = VPH_PNL frame counter, +1 per frame
  from a fixed source; unit-2 router input 15 = VPH_PNL frame sync) is
  accepted at [I-strong] (E9646 pairing via the MTG test command cases
  0x24B/0x24C; E9648 clock family) with receipt-backed 59.94 Hz operation.
- The default-on flip is anchored (owner decision 2026-12-10, code read above).
- The camera discriminator (owner read of `0xF5411484`/`0xF54109A0` twice,
  1 s apart) was **not performed** — no camera access in this session; it is
  recorded as unavailable, not as passing.
- Residual model assumptions accepted as not rung-relevant (the row's own
  reading): counter-before-pulse order [A]; increment edge and phase against
  input 24 [U]; SUB/VFC_RESET and reset-timing semantics [U].
- The physical wiring behind unit-2 input 15 stays open at F29-H5 (cross
  reference; this row decides the model contract, not the board wiring).

## 4. Repeatability

- Receipts: `grep "a6700-cp-vph-pnl-frame" /home/simon/a6700-runs/e9792-c1/cp/stderr.log`.
- Code: `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` — instance_init
  (`vph_pnl_frame = true`), `cp_defon_resolve`, `cp_set_vph_pnl_frame`.