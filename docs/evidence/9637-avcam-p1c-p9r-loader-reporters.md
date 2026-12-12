# E9637 — P1C tap record + P9R loader/reporters: loader and frame-copy replayed

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9636).
- **Method:** Capstone Thumb-2 disassembly + Unicorn 2.1.4 replay (`artifacts/analysis/spica/replay_p1c_p9r.py`) of loader `0x6398e8a8`, frame-copy `0x63d3d5da`, VD_Pre chain `0x63927134`, TapStep reporter `0x63992540`, and formatter `0x6393ff0c`, with recorded stubs (strncpy/memcpy/memset implemented; helper `0x63AB9ECC` takes (dst,len,src) at these call sites). Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **Loader `0x6398e8a8` replayed (mode==4 branch):** with mode struct `[+4]=4`, the four path slots in the destination struct receive exactly `/usr/sabin/spica_musashi_mov_4k_y_tap_step1.bin` (+0x00), `…_c_tap_step1.bin` (+0x60), `…_y_tap_step2.bin` (+0xC8), `…_c_tap_step2.bin` (+0x128) via `0x63AB9ECC` (dst,len,src) copies, and size words land at `+0xC0=48000`, `+0xC4=40000`, `+0x188=48000`, `+0x18C=40000`. Matches SPC09/SPC16 loader layout.
- **Frame-copy `0x63d3d5da` replayed:** entry two-instruction copy `ldm r3,{r0-r3}; stm.w r6,{r0-r3}` transfers the 16-byte block (recorded dst bytes equal src pattern `a0..af`), then field-by-field copies follow (disassembly). This is the +0x5AC consumer copy from SPC23/E0869.
- **VD_Pre chain `0x63927134`:** replay with gate word `[0x64350eb4]=4` preset stopped on an unmapped read in original code before any stubbed call (fake-arg field dereference); the `0x64351E44` store was not reached. Not promoted on this evidence; E0846's static census remains the writer-side record.
- **TapStep reporter `0x63992540`:** disassembly confirms SPC11's contract — zoom/threshold raw words at `[r0+0x768]/[+0x76C]`, binary32 divide, threshold multiply by the pool constant, tap select (zoom<threshold → 1 else 2), gate byte compare `cmp r3,#0xb` at `0x63992592`, then formatter call `0x6393FF0C` with stack args (thresh double at `[sp]`, raw zoom/threshold at `[sp+8]/[sp+0xC]`). Replay with gate byte preset to 11 faulted on an invalid instruction before the formatter call (fault isolation incomplete; likely an SSE/VFP encoding step under Unicorn), so the format path itself was not re-executed here — E2128's native execution of both windows + formatter (772 trials reproduced, whole 129-byte buffer compared) remains the execution evidence for the reporter contracts.
- **Formatter `0x6393FF0C`:** replayed with vsnprintf stubbed: both log branches exercised — class 1 (`0x6393F794(1, buf, len)`) unconditionally, then class 3 when budget `[global] < 0x9FF0-len`, counter advanced by `len+0x10`. Recorded calls `[(1, ""), (3, "")]` with len 0 because the vsnprintf callee was stubbed; formatting itself is covered natively by E2128, not by this run.

## Assumptions

- Loader destination struct is caller-supplied (real caller passes the loader global object); offsets/sizes recorded are dest-relative.
- Reporter/formatter promotions rest on E2128 native execution plus this record's disassembly/replay of the loader, frame-copy, and formatter control paths — not on a fresh end-to-end reporter replay.

## Still open

- VD_Pre store replay (needs faithful caller argument struct; stopped on fake-arg deref).
- TapStep reporter replay fault isolation (invalid instruction before formatter call).
- Noise reporter `0x63993C14` not replayed in this slice (E2128 covers it natively).

## Shard update

P9R: `loader.global`, `loader.spica_4k_sizes`, `report.tap.format`, `report.noise.format`, `report.logger` anchors and functions `0x6398E8A8`, `0x63992540`, `0x63993C14` → `SPEC_READY` with E9637 (loader/frame-copy replayed here; reporters/formatter per E2128 + gate disassembly). P1C `tap.4k.record` remains `DECOMPILED` with E9637 added (writer store not replayed; loader + frame-copy halves proven here, census in E0846).
