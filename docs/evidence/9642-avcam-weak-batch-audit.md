# E9642 — Weak-batch audit: TapStep/AIF-submit strengthened, noise/VD_Pre limits recorded

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9641).
- **Method:** Unicorn 2.1.4 replays (`artifacts/analysis/spica/replay_audit.py`, inline noise-reporter attempt) on Cortex-A9 model with `FPEXC.EN` set (the earlier invalid-instruction fault at the first `vmov` was the default ARM926 model's missing VFP, not a code defect). Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

- **TapStep reporter `0x63992540` now completes** (previously faulted at `vmov` on the default ARM926 model): with gate byte preset to 11 at the resolved global struct (`p2=0x6433BC70`, `[+0x11]`), zoom/threshold raw words `0x3F400000/0x3FA00000` at record `+0x768/+0x76C`, the entry reaches the formatter call with fmt `0x63F296FE` ("YC: SA SPICA TapStep:%d, Zoom:%f, ZoomTH:%f, [Zoom]%d/%d"), tap-select r1=2, and stack raw words intact. This closes the E9637 reporter-replay gap for the tap window; E2128's native 772-trial execution remains the formatting evidence.
- **Formatter `0x6393FF0C` direct run:** completes through both log branches (class 1 unconditional, class 3 budget-gated with counter advance). vsnprintf callee was stubbed in this run, so logged strings recorded empty — formatting itself rests on E2128.
- **AIF submit `0x63A1B314`:** completes with helpers stubbed: extent helper `0x63D708DC(chan=obj, field=[desc+4], size=([desc+0x28]*[desc+0x2C])<<1 = 0xC084 for the fake descriptor 111×222)` then submit `0x639B1198(chan=[obj+8]=0xF3811200, desc, size)`. This proves the submit contract targets the `0xF3811200`-family windows with extent-sized descriptors; the window writes themselves occur inside the stubbed `0x639B1198`, so P1A AIF-page promotion rests on this trace plus E0874 decode and E6004's earlier boundary replays (disclosed here rather than upgraded silently).
- **Noise reporter `0x63993C14`:** still stops on an unmapped read after the float helpers (`0x63D40D10`/`0x63D40D20`) and `0x63948988` calls, before any formatter call, under both zero-return and dummy-pointer stub variants. Not replay-proven here; its SPEC_READY state rests on E2128 native execution (SPC13) as recorded in E9637.
- **VD_Pre full entry:** deeper gate presets (`[global+0x9BC]=4` at the `0x639271C4` global chain) move execution past the first gate but it still stops on a synthetic-field dereference at `0x6392737E` before the store segment. E9640's segment replay remains the tap-record evidence; entry conditions are still open.

## Shard update

Evidence append only (no state changes): E9642 added to P9R `report.tap.format`, `report.noise.format`, `report.logger`, functions `0x63992540`/`0x63993C14`, and P1A mmio `0xf3811000`/`0xf3911000`.
