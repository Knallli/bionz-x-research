# E9797 — the cp-vph-line-frame model is implemented default-on; the e9797-c1 receipt confirms VFC3 counts VPH_LINE frames 1:1 at 59.94 Hz and unit-2 input 16 is raised per frame

- Date: 2026-12-11
- Round: E9797 (F29-H10 decision round; machine code in the emulators checkout + one discovery run)
- Frontier: `docs/a6700-cp/frontier/F29.toml` row F29-H10 (open -> supported)
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown
- Inputs: run `e9797-c1` receipts (`/home/simon/a6700-runs/e9797-c1/cp/stderr.log`,
  RUN_EXIT=0; QBIN `fm-e9789` sha `dbbf7561c4c898c4899d0bba`, the emulators
  working tree carrying the new `cp-vph-line-frame` model, committed as the
  E9797 emulators commit `d28b5af` on top of `da38918`), code reads in
  `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, the E9795 contract decode, and
  the emulators `AGENTS.md` section 10 integration rule.

## 1. [O] Why the model is implemented now (the E9795 deferral is reversed)

E9795 decoded the input-16 contract and deferred the model ("no row needs input
16; the sys-event-1 effect is inert in co-sim"). This round implements it
default-on:

- The objective sanctions model decisions in the emulators checkout (default-on
  contracts); the user pre-authorized model contracts with default-on
  (2026-12-11).
- emulators `AGENTS.md` section 10: a new hardware model needs one firmware-derived
  contract and is integrated default ON at once. E9795 supplied that contract.
- The blob is registered only with the option on, so older rungs still load (the
  build reports the declared rebind); the discovery run uses `--cold` (no rung).

## 2. [O] The model (code reads, sony-a6700-cp.c)

- Constants: `CP_VLF_CNT_OFF 0x14BC` (MTG_REG_VFC3_MAIN_L), `CP_VLF_VFC 3`,
  `CP_VLF_INPUT 16`. VFC3 MAIN_L = `0xF54114BC` is confirmed [O] by
  `FUN_0052CE54`: `switch(param_1)` case 3 reads `(ushort)_DAT_f54114bc`; the
  counter layout is `0x410 + 0x38*(k&3) + 0x100*(k>>2)` with +4 = MAIN_L.
  `VFC_EN 0xF5411404` bit k = counter k; the boot init `0x671C5E` enables
  counters 0, 9, 7, 2, 3, so bit 3 is set at boot.
- `struct CpVphLineFrame {vph, frames, counted}`; `cp_vph_line`; `cp_vlf_frame()`;
  `cp_vlf_vm_state()`; `cp_vlf_create()` (blob `"cp-vph-line-frame"`). The counter
  idiom mirrors `cp_vpf_frame`: `*cnt = (*cnt & 0xFF000000) | ((*cnt+1) &
  0x00FFFFFF)`, guarded by `VFC_EN` bit 3 and `VPH_LINE` bit 31.
- [A] The model rides the shared `cp-vph-sync` tick: firmware enables VPH_LINE
  with the same period word `0x800DBF23` as VPH_PNL (e9792-c1 receipt
  `+0x9a8 = 0x800dbf23`), so the frame is gated on bit 31 of `0xF54109A8` itself
  rather than a second timer. A VPH_LINE pulse while VPH_PNL is disabled would
  need a second timer and is out of contract.
- `CP_DEFON_VPH_LINE_FRAME = 1u << 6` + the `CP_DEFON_DROP` guard; property
  `cp-vph-line-frame` default `true` (`=off` is the control); two validation
  `error_report`s; `instance_init` default `true`. With the defaults
  (`vph_sync = true`, `evr_diag_input = -1`) the drop never fires, so default-on
  runs behave exactly like explicit-on runs (as E9793 established for VPH_PNL).

## 3. [O] Receipt analysis (e9797-c1, cold boot, preset e9772-head)

The `cp-vph-line-frame` model receipts in the CP stderr log (31 lines):

- Model on (default-on): `sony-a6700-cp: cp-vph-line-frame=on (E9797): ...` and
  the effective-options `model_on` list includes `cp-vph-line-frame`;
  `cp-evr-diag-pulse = -1` (no collision with the diagnostic stand-in).
- Run start (reset): `VFC_EN 0x0`, `VFC3 MAIN_L 0x0`, `VPH_LINE 0xF54109A8=0x0`,
  unit 2 input 16 flag 0x0, channel 5 select 0x0, enable 0x0, frames 0.
- `VFC_EN 0x28d` = bits {0,2,3,7,9} -> bit 3 (VFC3) set, matching the boot init.
- VFC3 MAIN_L counts 1:1 with the frame number: frame 1 -> 0x1, ..., frame 8 ->
  0x8, frame 100 -> 0x64, frame 200 -> 0xc8, ..., frame 2000 -> 0x7d0. One
  increment per VPH_LINE frame; the 24-bit wrap is not reached in the window.
- Frame period: the frame 100 -> 200 and frame 1000 -> 1100 deltas are both
  exactly 1 668 333 300 / 100 = 16 683 333 ns = **59.94 Hz** = 54 MHz /
  900 900 clocks — the shared VPH_PNL period word; the E9648 clock model is
  receipt-confirmed end to end (the rate is [O]; the 54 MHz attribution stays
  [I], no constructed constant in the firmware). The frame-2000 timestamp
  33 683 908 384 ns equals E9793's VPH_PNL frame-2000 exactly (shared period).
- unit-2 input 16 raised per frame: channels 0x20 (channel 5) set, status 0x60 on
  frame 1 then 0x64 (bits 2,5,6) thereafter — consistent with E9795 (input 16 <->
  record 0x16E7088 <-> sys-event 1 on unit-2 channel 5).

## 4. Decision

F29-H10 is **decided (supported)**:

- The contract (MTG VFC3 `0xF54114BC[23:0]` = VPH_LINE frame counter, +1 per
  frame; unit-2 router input 16 = VPH_LINE frame sync, sys-event 1) is
  implemented as `cp-vph-line-frame` (default-on) and receipt-confirmed at
  59.94 Hz with VFC3 MAIN_L counting 1:1 with the frame.
- This reverses the E9795 deferral under the owner's model-contract
  pre-authorization and the emulators `AGENTS.md` section 10 rule. The E9795
  decode and evidence stand; this record supersedes only the deferral.
- The physical wiring behind unit-2 input 16 (which VPH debug point feeds it)
  stays open at F29-H5 (a mux config, not a table lookup; cross reference).
- Residual [U]: the exact VPH_LINE source pin and the DevPanel-row-1 consumer
  (not reached in co-sim). Residual [A]: riding the shared VPH_PNL tick.

## 5. [O] The option-manifest generator is pre-existingly broken (deferred)

`a6700_options.json` is generated by `options_manifest.py`, which reads each
property's group tag (the first token of its description) and refuses unknown
tags. The tree carries a pre-existing invalid tag: `cp-front-media`'s
description starts with `[contract]` (introduced by `1aadf24` / E9789 without
regenerating the manifest), so the generator has been broken since and the
committed manifest already lags the source. Regenerating it for
`cp-vph-line-frame` would require fixing that tag (`cp-front-media` is a
`uint32`, so `[param]` is the fitting group and is what the manifest already
records) plus a rebuild and re-run for source/binary/receipt consistency. That
touches another feature's property and is out of scope here, so the manifest is
left as-is and `cp-vph-line-frame` will enter it at the next regeneration once
the `[contract]` tag is fixed in a dedicated round. The research focused checks
do not read the manifest for this (`test_a6700_default_on.py` parses the source;
`test_a6700_layout.py` uses fixtures).

## 6. Repeatability

- Receipts: `grep "a6700-cp-vph-line-frame" /home/simon/a6700-runs/e9797-c1/cp/stderr.log`.
- Code: `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` — `cp_vlf_frame`,
  `cp_vlf_vm_state`, `cp_vlf_create`, `CP_DEFON_VPH_LINE_FRAME`,
  `cp_set_vph_line_frame`, `instance_init` (`vph_line_frame = true`).
- Run: `notes/e9773/scripts/e9797_run.sh` (cold, preset e9772-head, QBIN
  fm-e9789 sha dbbf7561..., fixture e9783-ilce6700-sd.raw, ms-lg backup,
  epoch 34800, RUN_EXIT=0).