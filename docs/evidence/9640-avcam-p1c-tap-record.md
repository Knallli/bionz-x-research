# E9640 — P1C tap record completion: writer store segment replayed

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9639).
- **Method:** Unicorn 2.1.4 replay (`artifacts/analysis/spica/replay_vdpre.py` full-entry attempts + inline store-segment replay) of VD_Pre `0x63927134` and its store segment at `0x639295A0`, with the loader/frame-copy halves already replayed in E9637. Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **Full VD_Pre entry replay** (gate `[0x64350eb4]=4` preset, global struct fields preset to fake pointers): runs to completion (return 0) but takes early branches and does **not** reach the store — the compared global field `[+0x9BC]==4` gate at `0x639271D8` and subsequent mode field checks steer away with synthetic structs. Recorded as a stopped/partial replay (fault-driven page mapping used for zero globals in earlier attempts; final setup presets release the entry path but not the deep store path).
- **Store segment replay (`0x639295A0` entry, crafted regs):** first instruction `stm.w r7,{r0,r1,r2,r3}` with r7=`0x64351E44`, r0–r3 = combined LoadMgr entries `{0x11110000, 88000, 0x22220000, 88000}` writes exactly those four words to `0x64351E44` (verified in Unicorn RAM). Execution then continues into the segment's logging/helper calls (stubbed/recorded: `0x63D3D7BE`, `0x63D3D11E`, `0x635DCF30`, `0x63D26E90`, `0x63B8C85C`, …) and faults later on a synthetic-field dereference — after the store. Combined with E9637 (loader fills the source descriptor struct; frame-copy `0x63D3D5DA` copies the 16 bytes at +0x5AC every frame) and E0846's census (no other statically encoded reader), the tap record contract — writer store at `0x639295A0`, layout `{addr0, size0+size1, addr2, size2+size3}`, frame-copy consumer — is replay-proven end to end except the VD_Pre entry conditions that gate reaching the segment.

## Assumptions

- Store-segment replay enters mid-function with crafted registers (r7=record address, r5=zeroed src struct); the store instruction and surrounding segment code are original.
- VD_Pre entry replay used synthetic global structs; its early-exit branches are recorded, not promoted.

## Still open

- VD_Pre entry conditions gating the store segment (field at `[global+0x9BC]==4` and follow-on mode checks) under real objects.
- Downstream consumer beyond the frame-copy destination `[r4+0x5AC]` (E0846/E0863: no statically encoded reader in the sampled range; QEMU copies it per frame).

## Shard update

P1C `tap.4k.record` → `SPEC_READY` with E9640 + E9637.
