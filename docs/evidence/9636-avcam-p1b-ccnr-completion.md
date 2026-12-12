# E9636 — P1B CCNR/APL completion: setters, wrapper, block writer, dispatcher, geometry leaves replayed

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9635).
- **Method:** Capstone Thumb-2 disassembly + Unicorn 2.1.4 replay (`artifacts/analysis/spica/replay_p1b.py`): six bfi setters, wrapper `0x63751296`, block writer `0x6375160a`, dispatcher `0x6374f870`, and geometry leaves in the `0x6374f870` blob, all on dummy MMIO RAM at `0xF3850000`/`0xF3950000`/`0xF3A50000` with ordered write recording. External helpers stubbed/recorded (memcpy implemented; block helpers `0x63CB94CE`/`0x63CB95B4`/`0x63CB9776`/`0x63CB9938` stubbed). `knowledge_map query CamPig` run before reading the CamPig v_step spec. Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **Bank-select leaf pattern (all geometry/scalar setters):** entry is a `cmp r1,#1` cascade with no pushing — selector 0 → base `0xF385xxxx`, 1 → `0xF395xxxx`, 2 → `0xF3A5xxxx`, other → return with no write. Replayed leaves (value `0xCAFEBABE`): `0x6374F9CC`→`+0x24` (out_width), `0x6374F9F4`→`+0x28` (out_height), `0x6374FA1C`→`+0x2C` (out_pitch), `0x63750158`→`+0x14`, `0x63750180`→`+0x18` (sram_in0), `0x637501A8`→`+0x1C`, `0x637501D0`→`+0x20` (frame0), `0x637501F8`→`+0x24`, `0x63750220`→`+0x28` (sram_in1), `0x63750248`→`+0x2C` (frame1), `0x63750338`→`+0x48`, `0x63750360`→`+0x50` (aux), `0x6375054C`→`+0xA0`, `0x63750578`→`+0xA4` (luma_plane) — offsets relative to the `0xF3850400`-family bases loaded per leaf (effective unit-0 addresses `0xF3850024` … `0xF38504A4` as recorded). Selector 3 writes nothing in every leaf.
- **Six bfi setters** (`0x6375144A/92/DE`, `0x6375152A/72/BE`): entry is the preceding `cmp r1,#1` at va−2; selector ≤2 picks bank base from a pc-relative table, selector >2 falls back to bank 0. Each writes 10 words (x2 bfi passes: byte `[src+2i+1]`→bits 8-15, then `[src+2i]`→bits 0-7) at bank offsets `+0x0200/+0x0230/+0x0260` (first trio) and `+0x1000/+0x1030/+0x1060` (second trio). Replay with src bytes 0..19 recorded packed words (e.g. word0 `0x100`, word1 `0x300`→final `0x302` shape) on all three banks.
- **Wrapper `0x63751296`:** loads four per-bank window bases (`+0x1100/+0x1200/+0x1300/+0x1400`), calls block helpers `0x63CB94CE`/`0x63CB95B4`/`0x63CB9776` with `(base, src)` and tail-jumps `0x63CB9938(base1400, src)`; selector 3 returns immediately with no calls (replayed all banks).
- **Block writer `0x6375160A`:** per-bank bases `+0x1800/+0x1900/+0x1A00/+0x1B00/+0x1F00`; memcpy chunks `(dst1800←src+0x000,0xF0)`, `(1900←+0xF0,0xD4)`, `(1A00←+0x1C4,0xF4)`, `(1B00←+0x2B8,0xE4)`, `(1F00←+0x39C,0x44)`… replayed with implemented memcpy on bank 0 (destination words verified in dummy RAM).
- **Dispatcher `0x6374F870`:** searches a 0x24-stride entry table (base via pc-literal at `0x6374F8FC` plus index word at `0x6374F900`, dereferenced pointer `0x64528B6C`) for entry with `[+0x14]==arg0`, `[+0x18]==arg1`, flags `[+0x04]&0x10`; on match sets byte `[entry+0x20]=1` and calls `0x635DD6A4(halfword[entry], [entry+0x1C], orig_r2, orig_r3, orig_stack_arg)` (replayed matched entry 2). No-match path logs `0x169` and tail-calls the registered callback in r7.
- **Descriptor table `0x64529AE0`** (12-byte entries decoded): `{0xF3850024,0xF3950024,0x0004053A}, {0xF3850028,…,0x0004053B}, {0xF385002C,…,0x0004053C}, {0xF3850030,…,0x00040544}, {0xF3850060,…,0x00040549}, {0xF3850084,…,0x0004055E}, {0xF38500E8,…,0x0004055F}, {0xF38500EC,…,0x00040560}, {0xF38500F0,…,0x00040561}, {0xF38500F4,…,0x00040562}` — per-register unit0/unit1 address pairs with packed third words (index/flags byte in low byte). Only the F3A5 (selector-2) bank lacks table pairs in the sampled entries; setters reach it via their own literals.
- **Height limits:** no compare against 2160/4000/3376 exists in the setter/wrapper/block-writer paths sampled (writes are unconditional per bank selector); geometry values come from caller descriptors. This confirms SPC19/SPC20's map at replay level: the nine E0825 CCNR registers are written by these leaves (`+0x24/+0x28/+0x2C` on the `0xF3850000` base; `+0x418/+0x420/+0x428/+0x42C/+0x450/+0x4A4` on the `0xF3850400` bases).

## Assumptions

- Fake descriptor/source buffers with distinct patterns; helper stubs return 0 (block helpers recorded by (dst,src) only, their internal writes not modelled).
- Dispatcher replay used the real image table (read-only) with stubbed log/dispatch callees.

## Still open

- Internal behaviour of block helpers `0x63CB94CE` family (chunk sizes/order inside each `+0x1100..+0x1400` window).
- Semantic naming of the `+0x14/+0x1C/+0x24/+0x48/+0xA0` lo-word neighbours of the anchored registers (each has its own leaf; only anchored offsets were promoted).

## Shard update

All 26 P1B objects → `SPEC_READY` with E9636 (6 mmio pages by replayed bank coverage, 11 anchors by leaf/setter/table replay, 9 function credits by replay).
