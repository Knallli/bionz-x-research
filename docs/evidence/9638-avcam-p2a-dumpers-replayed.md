# E9638 — P2A dual-stripe dumpers replayed: NR_STL CLAMP banks pinned

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9637).
- **Method:** Unicorn 2.1.4 replay (`artifacts/analysis/spica/replay_p2a.py`) of the three diagnostic dumpers on original code with dummy MMIO banks preset to address-as-value words and the formatter `0x6393FF0C` stubbed/recorded. Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **NR_STL dumpers `0x63951512` / `0x6395162A`** (280 B each, identical structure): each completes with 10 formatter calls — ARC0/ARC1 CLAMP (4 words from banks at `0xF301118C` / `0xF311118C`, the NR_STL0/1 CLAMP banks), ARC offsets (`0xF3000880` / `0xF3100880`), NR_STL0/1 CLAMP at `0xF3014A00` / `0xF3114A00`, NR_STL offsets (`0xF3000684` / `0xF3100684`), SIG_STL offsets (`0xF3000784` / `0xF3100784`). Recorded arguments equal the preset bank words in order. First call's stack argument is the incoming `*r3` cell value (sentinel `0xAAAA0001` in replay), subsequent calls read bank words directly.
- **HEAD dumper `0x6395103A`** (1,240 B): completes with 30 formatter calls covering SNR_0/1 (`0xF3003480`/`0xF3103480` banks), OPB_0/1 block groups (`0xF3003D04…` / `0xF3103D04…` families), DCL_0/1 Clamp (`0xF300318C` / `0xF310318C`), ZDL offsets, and CHO fields — all arguments recorded from the preset banks in order.
- No writable MMIO behaviour is exercised by the dumpers (reads only via the pc-relative bank pointers); the stripe windows `0xF3011000`/`0xF3111000` are read as register banks_[C].

## Assumptions

- Formatter stubbed (recorded fmt + args, returned 0); bank contents are synthetic address-pattern words, so argument identity, not values, is the evidence.
- Incoming r3 cell sentinel accounts for the first call's stack argument in each dumper.

## Still open

- `stripe.left/right.mode_word` (`0xF3011204`/`0xF3111204`) writer identity — E9633 (descriptor/base-pointer path; QEMU write trace is the remaining route).
- Whether each stripe carries its own SPICA/CCNR job or one job with two descriptors (handoff/completion signalling not in these dumpers).

## Shard update

P2A mmio pages `0xf3011000`/`0xf3111000`, anchors `stripe.left.in_h`, `stripe.left.v_step`, `stripe.right.in_h`, `stripe.right.v_step`, and functions `0x6395103A`/`0x63951512`/`0x6395162A` → `SPEC_READY` with E9638. Mode-word anchors remain `LOCATED` (E9633).
