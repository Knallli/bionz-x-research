# E9641 — P2A stripe mode words: writer leaf and mode-switch dispatcher replayed

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9640).
- **Method:** Capstone Thumb-2 disassembly + Unicorn 2.1.4 replay (`artifacts/analysis/spica/replay_p1b.py` leaf sweeps; inline dispatcher replay) of channel getter `0x63CBE090`, mode dispatcher `0x63CC1490`, and leaf `0x63CC1482` on original code with dummy MMIO. Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **Channel getter `0x63CBE090`:** `ldr r0,[r0,#4]; bx lr` — returns the channel base pointer stored at `[obj+4]`. Sibling setters `0x63CBE094` (`str r1,[r0,#4]`) store it.
- **Leaf `0x63CC1482`:** `add.w r0,r0,#0x10000; add.w r0,r0,#0x204; str r1,[r0]; bx lr` — writes caller value (all sampled callers pass 1) at `getter_base + 0x10204`.
- **Mode dispatcher `0x63CC1490`** (obj=r0→r5, selector r1≤4 via `tbb`): per case it calls getter then a sequence of leaf setters with r1=1/0. Replayed with `[obj+4]=0xF3001000` dummy base: writes recorded at `0xF3011204` (=1 for cases 1/2/4, =0 for cases 0/3), `0xF3011104`, `0xF300111C`, `0xF300117C`, `0xF3001178`, `0xF3001118` with case-dependent values — i.e. `+0x204` word at stripe-window base `0xF3001000` is a **mode-dependent enable bit**, not the encode size. With `[obj+4]=0xF3101000` the same leaf addresses the right stripe (`0xF3111204`) by the identical arithmetic (eval by construction; replayed left only).
- **Scan context:** a sweep of all 2,708 indexed functions in `0x63CB0000..0x63CE5000` found 20 `+0x204`-immediate accesses; the sampled sites are this leaf family (bank-select `add.w #0x10000` + offset adds) and unrelated stack/struct offsets. No literal load of `0xF3011204`/`0xF3111204` exists (E9633), consistent with base-pointer addressing via the getter.

## Assumptions

- Replay preset `[obj+4]=0xF3001000` (stripe-left channel base); the channel-base provenance (which constructor/descriptor stores that pointer for the left stripe object) was not traced in this slice.
- Cases 0–4 are the dispatcher's r1 selector values as replayed; their mode names are not identified here.

## Still open

- Encode-size field within the `+0x204..+0x210` group (the +0x204 word is an enable bit; neighbouring words were not written by the sampled dispatcher path — QEMU-computed geometry values at `0xF3011204..10` from the harness remain the encoder-side reference).
- Channel-object provenance: constructor/descriptor that stores `0xF3001000`/`0xF3101000` into `[obj+4]` for stripe objects.

## Shard update

`stripe.left.mode_word` and `stripe.right.mode_word`: `LOCATED` → `DECOMPILED` with E9633 + E9641 (writer leaf, getter arithmetic, and mode-switch replay proven; encode-size field and channel provenance still open, so not SPEC_READY).
