# E9639 — P2B completion: VDF entry replayed (both validator branches)

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9638).
- **Method:** Unicorn 2.1.4 original-code replay (`artifacts/analysis/ycpin/replay_vdf_full.py`) of VDF entry `0x6371483C` with external callees stubbed/recorded: `prm_gen` forced to return 0 (passes the entry `cbz`), validator `0x63713AA8` returning a mapped dummy object whose `[+0x118]` vtable slot points at a `bx lr` stub returning a pointer to the configured sl word; getter `0x63709498`→dummy, `0x63C9DE82`→1, memcpy `0x63AB8098` implemented (dst,src,len), all other external calls→dummy page. Two runs: sl=2 (valid) and sl=9 (invalid >8).
- **Labels:** [C] observed. [I] inference.

## Observed

- Entry structure (disassembly): reshuffles args into `prm_gen(0x63714040)` (r0=orig r2, r1=orig r0, r2=orig r3, r3=orig r1, stack globals + byte arg); if prm_gen returns nonzero → error path (`0x63714BD0`). If zero: validator `0x63713AA8(orig_r3, global1, global2)` returns an object; `[obj]` vtable `+0x118` function is called with `r0=orig_r3`; result word `sl=[r0]`; `sl>8` → error path `0x63714B88`; else bit tests `(1<<sl)&0xD4`, `&0x100`, `&2` select dispatch branches.
- **sl=2 replay completes** (return 0x5): prm_gen → validator → vtable118 → getter `0x63709498` → `0x63C9DE82` (=1) → memcpy `0x63AB8098(dst=stack, src=0x641C1184, len=0x8C)` → five vtable118 calls → `0x63CA91FC(0xEEEEEEEE, 0x3000, 0x5000000D, 0x643)`.
- **sl=9 replay completes** (return 0x0 via error path): prm_gen → validator → vtable118 → `0x63CA91FC(…, 0x63E)` → vtable118 → `0x636F88F0` → `0x63C9DAC4` → `0x63C964E2` → vtable118 → `0x636F88C0`.
- No encoder state field, pin payload, or MMIO register is touched on either path; earlier stub-all run (E9635) reached the same prm_gen/validator sequence. The VDF cluster remains a display-side homonym for YC_PIN naming; this entry's contract is: YUV parameter generation, object validation (`sl≤8` gate), then display dispatch — it does not carry the encoder pin.

## Assumptions

- Stub returns steer branches (prm_gen=0 required to reach validation; validator object/dummy page synthetic; memcpy implemented for real). Recorded call arguments are those on the stubbed paths only.

## Still open

- Validator `0x63713AA8` object semantics and vtable119+ dispatch callees' internal behaviour (stubbed here).
- Whether any VDF caller passes pin-related fields in the input struct (caller contexts from live QEMU in E0863 fire every frame regardless).

## Shard update

`yc-pin.vdf-update` → `SPEC_READY` with E9639. P2B shard is then 3/3 SPEC_READY.
