# E9634 — P1A completion: AIF channel init, base table, unit-1 replay

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631/E9632).
- **Method:** Capstone Thumb-2 disassembly + Unicorn 2.1.4 replay (`artifacts/analysis/spica/replay_p1a_rest.py`): registration stub `0x63a1b210` run twice in one instance, channel init `0x63a1b284` for units 0/1, monomial writer `0x63d709c4` re-run against a unit-1 object. Index queries on `artifacts/analysis/avcam-map/avcam_map.sqlite`. `knowledge_map query 0xF3810000 / SPICA` run before reading evidence (E9632 session). Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **Registration stub `0x63a1b210` (260 B):** pc-relative guard flag; first entry calls registrar `0x63633a90(0x63f5d9da, 0x645564cc)` and sets the flag to 1; second entry in the same instance returns immediately with no registrar call (replayed). The two arguments are rodata/data pointers (name/descriptor for the SPICA AIF registration).
- **Channel init `0x63a1b284` (sub-entry of the `0x63a1b210` block, tail-called from init `0x63a1b9f4` with `(obj+4, unit)`):** byte `[obj+0x19]=unit`; unit 0 writes channel ids `[+4]=0x35, [+8]=0x33, [+0xC]=0x34` and AIF window bases `[+0x1C]=0xF3811280`, `[+0x20]=0xF3811300-0x80`, `[+0x24]=0xF3811300`; unit 1 writes `0x38/0x36/0x37` and `0xF3911280/0xF3911300` likewise (literals at `0x63a1b2c0..0x63a1b2cc` resolved with Thumb PC-alignment; replayed struct contents match).
- **AIF windows `0xF3811000`/`0xF3911000`:** the `+0x1200/+0x1280/+0x1300` blocks are the per-channel AIF DMA control blocks consumed by the ids above; `0x63a1b210`'s only MMIO literal is `0xF3811300`/`0xF3911300` (index `mmio_ref`).
- **Base table `0x63E2374C`** (12-byte entries, first 8 decoded): `{0xF3002000, 0xF3002200+0x80*i, packed}` for i=0..5, then `{0xF3102000, 0xF3102200+0x80*i, packed}` — per-unit (0xF3002000 = unit 0 AIF, 0xF3102000 = unit 1) 0x80-spaced channel blocks; third word increments as `0x000,0x100,0x200,0x301,0x401,0x501…` (packed index/flags byte). The SPICA channel ids (0x33..0x38) are written as immediates by `0x63a1b284`, not read from this table in the sampled code; the table is the shared aif_drv base table (E0851).
- **Unit-1 monomial replay:** identical recorded words to unit 0 (`+0x100=0x11223344, +0x104=1000, +0x108=488, +0x11C=2000, +0x148=3161`, 20 writes) — layout byte-identical, base from `[obj+0x2c]`.
- **Unit-1 clkctl/SYSV:** E9632's unit-1 program replay recorded acquire ids `0x1F` (pbl, struct `{0x000C0004,0x00300010,0,0}`) and `0x28` (SYSV) with the identical write sequence on `0xF3910000`.

## Assumptions

- Registration stub replayed with the registrar stubbed (return via LR); guard flag lives in image RAM mapped writable.
- Base-table third-word packing interpreted from the eight decoded entries only; entries beyond the sampled eight follow the same 12-byte stride (table length not independently bounded here).

## Still open

- Consumer side of the AIF channel blocks (DMA completion signalling into SPICA IRQ at `+0x10/+0x14` — the submit path in E9632 covers the ack; channel-transfer completion is not traced).
- Registrar `0x63633a90` descriptor semantics for the two pointer arguments.

## Shard update

P1A remaining 11 objects → `SPEC_READY` with E9634 (plus E9632 already cited): mmio `0xf3811000`, `0xf3911000`; anchors `spica.unit0.monomials.start/end`, `spica.unit1.pbl_clkctl`, `spica.unit1.sysv_slot`, `spica.unit1.monomials.start/end`, `spica.base_table`; functions `0x63a1b210`, `0x63d709c4`. P1A shard is then 16/16 SPEC_READY.
