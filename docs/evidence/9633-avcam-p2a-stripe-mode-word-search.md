# E9633 — P2A stripe mode-word (`0xF3011204`/`0xF3111204`) access-path search

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631/E9632).
- **Method:** index queries on `artifacts/analysis/avcam-map/avcam_map.sqlite` (`mmio_ref`, `literal_ref`); Capstone Thumb-2 disassembly of the CamPig packer `0x6375FA98` and sampled helpers `0x635D9B28`/`0x63CD07E4`. `knowledge_map query CamPig / 0xF3011204` run before reading evidence. Read-only.
- **Labels:** [C] observed. [I] inference.

## Question

P2A anchors `stripe.left.mode_word` (`0xF3011204`) and `stripe.right.mode_word` (`0xF3111204`) are `LOCATED` with zero literal loads (E0874/SPC30): which field of the `0x1204..0x10` group is the encode size, and who writes it?

## Observed

- **Zero direct references confirmed independently:** index `mmio_ref` and `literal_ref` both return no rows for `0xF3011204`, `0xF3111204`, `0xF3011208`, `0xF301120C`, or `0xF3011210`. The neighbouring NR_STL CLAMP words (`0xF301118C/0xF3011198`, `0xF311118C/0xF3111198`) are the only stripe-window addresses with literal/MMIO refs, in the diagnostic dumpers `0x6395103a`/`0x63951512`/`0x6395162a` (E0869).
- **CamPig packer `0x6375FA98` (the `CamCore +0x15018..` writer per the CamPig v_step spec) contains zero `+0x204`/`+0x1204` accesses** in its 0x340-byte span: it builds a stack descriptor (stores to `[sp+0..0x8c]`, reads `[r0+0x1b8]` in_h_padded) and calls `0x635D9B28` once and `0x63CD07E4` eight times. Those sampled callees are arithmetic helpers, not register writers: `0x635D9B28` is a clz-based restoring-division routine; `0x63CD07E4` is a clamp/saturate helper storing clamped results through stack pointers. The packer's own MMIO-bound stores are its tail `[r4+0..0x1c]` descriptor writes.
- Therefore the `0x1204` group is **not** written by a direct store in the sampled packer path [C for the sampled span]. Access remains descriptor/base-pointer driven [I]: the stripe bases themselves also have zero literal loads (`0xF3011000`/`0xF3111000` literal_ref empty), so writers reach the window through computed/channel base pointers (cf. C5004's CamCore0 `0xF3010000` constructor family `0x63CC13E0`+, which was SPEC_READY-mapped at page level in the S2C shard but whose per-offset field map for `+0x1204` is not in this image's index).

## Assumptions

- Index `mmio_ref`/`literal_ref` capture literal-addressed accesses only; computed addressing is invisible to them (same limitation as E0874's scan).
- Packer span taken as 0x340 bytes per the CamPig v_step spec citation; instructions after the sampled span were not classified.

## Still open

- The actual writer(s) of the `+0x1204` group and which word carries in_h/v_step/stride — needs tracing the CamCore descriptor base pointers (constructor family `0x63CC13E0`+) or a QEMU MMIO-write trace on the `0xF3011204` address (the QEMU harness already observes computed values `in_h=4016`, `v_step_q12=6888` at `0xF3011204..10`/`0xF3111204..10` for Patch B; firmware-side writer identity is the missing half).
- Whether `0x1204` and `0x1208/0x120C/0x1210` are one packed geometry word or separate fields.

## Shard update

P2A items `stripe.left.mode_word` and `stripe.right.mode_word` remain `LOCATED` (this record narrows the access mechanism but does not decode the field); E9633 added to both items' evidence.
