# E9317 — ILCE-7C QEMU: why live view ended in the S-Ele Refresh assert, and four model fixes

- **ID:** E9317
- **Date:** 2026-12-02
- **Claim:** In the `sony-a7c` machine, once av-cam's DRO/RCRAW wait was answered, live view started, but every CamCore sequence or ParamSet failed. Each failure requested an "S-Ele Refresh". After more than 10 of them, av-cam forced an exception at `0x6393c808` and `liro-kliro_101` oopsed at ~68 s guest time. Four hardware answers were missing:
  1. the `0xF3040110` stop-and-wait;
  2. the IIF0 SGC3 one-shot run bit (`0xF3120410`);
  3. a VPH AIF busy bit that stayed set for a whole frame;
  4. an SG raster that ran slower than the engine frame.

  With all four modelled, no CamCore error and no refresh request occurs, and the kernel no longer oopses. The full shooting screen appears (P mode, battery, grid). A few seconds later (~80 s) the camera shows «Camera Error. Turn power off then on.»; that cause is not yet known.
- **Status:** partly verified (QEMU only; no camera). The crash chain is closed; the stock Drive Mode screen is not yet reached.
- **Firmware:** ILCE-7C 2.00 `av-cam` as loaded in the emulator. All addresses below are guest virtual addresses in av-cam.
- **Builds on:**
  - [E9204](9204-ilce-7c-menu-after-liveview-and-focus-bracket.md) and [E9318](9318-ilce-7c-mod-loader-core-load-cpu-pin-and-menu-relayout.md).
  - The same SGC3 cause on the ILCE-6400: [E0817](0817-qemu-iif1-sgc-run-bit-unblocks-4k-movie-start.md).
  - The `F304` stop rule: [E0761](0761-qemu-f304-cpu2-wait-clear.md).
  - The 36 MHz SG clock: [E0568](0568-qemu-campig-dispatch-order-and-input-sync.md).
- **Code:**
  - `emulators/qemu-a7c/qemu-overlay/hw/arm/sony_a7c.c`: `A7C_F304_STOP`/`A7C_F304_BUSY` in the catch-all; `sg-clock-hz` on the SG.
  - `emulators/qemu-a7c/qemu-overlay/hw/misc/cxd90045_cam.c`: `sgc3_start_frame`/`sgc3_tick` and the `sg-clock-hz` property.
  - `emulators/qemu-a7c/qemu-overlay/hw/display/cxd90014_vph.c`: `vph_aif_done` and `aif-busy-us`.

## Method

- **Setup.** Panel run: `python3 tools/a7c_panel.py --card none --no-loader --env A7C_FRESH=1`.
- **gdb.** gdb attaches to the QEMU gdbstub (`gdbserver tcp::1234` from the monitor) at ~22–40 s guest time. Breakpoints print registers and continue.
- **Disassembly.** Static reading of the av-cam image loaded at `0x635c6000`, with `objdump -b binary -marm -Mforce-thumb`.

## Chain

### 1. `0xF3040110` (DRO/RCRAW path)
- `0x63d36b38` → `0x6379BA60` writes 0 to `0xF3040100`.
- av-cam then spins in `0x6379B89A..B8A6` until `+0x110` reads 0 (getter `0x6379BA9C`).
- The only writer of `+0x110` writes 1.
- Unanswered, CPU 2/3 stay busy and the UI never leaves the wait (E9318).
- **Model:** the ILCE-6400 rule from E0761. A 4-byte write of 0 to `+0x100` clears `+0x110`. This replaces the earlier opt-in self-clear (`A7C_DRO_SELFCLEAR`, removed).

### 2. CamCore sequence error `0x208`
- **Call path:**
  - `0x63948a86` calls `0x63d1b70e(id)`.
  - That reaches vtable method `0x63d1d504` of the object `0x6427fbac`.
  - It tail-calls `0x63d1c15a`, which stops all sub-units.
- **The check:**
  - At `0x63d1c270`, the sub-unit `[r4+4]` (`0x64159e78`, vtable `0x645ae340`, hardware base `0xF3120000`) is asked through vtable `+0x14` = `0x63d2398c`.
  - That returns `[0xF3120410] & 1`.
  - Non-zero gives `[obj+0x74] | 0x208`; `+0x47C` bit 0 would give `| 0x20A`.
- **Trace:**
  - av-cam writes `+0x410 = 1` at the start of every sequence (`0x6377b65b` → `0x63d238a2`).
  - The model cleared it only at the end of an SG1 raster.
  - 1 in 4–5 sequences failed (15 traced).
- **Model:** SGC3 ported from the qemu-a6400 IIF0 model.
  - `+0x410` bit 0 = run and bit 8 = repeat; `+0x418` = line latch; `+0x420` = V/H.
  - A start runs one raster of min(V·H / clock, 5 ms), then clears bit 0.
  - Status bits are not latched into `+0x48/+0x4C`.
  - `A7C_SGC3=0` restores plain storage.
- **Result:** 15/15 sequences returned 0.

### 3. Refresh flag and the assert
- **The assert:**
  - `0x6393c774` checks the counter `0x643fe0dc`; above 10 it stores to address 0 (`0x6393c808`). That is the oops in `liro-kliro_101`.
  - Otherwise it logs «S-Ele Refresh!» and increments the counter.
  - The counter decays only after 20 calls without a refresh request.
- **What requests a refresh:** the flag `0x64547231`, set by `0x6393cb0c`.
- **Callers seen:**
  - `0x63948a96`: the sequence error above.
  - `0x63947120`: «CamCore ParamSetError», code in `r5` at `0x63947114`.

### 4. ParamSet error `0x2206`: VPH AIF59
- **Call path:**
  - `0x63d1d8bc` ← `0x63d1d176` ← `0x63777800` (unit `[obj+0x2c]` = `0x2200`; error = `0x2200 | 6`).
  - The unit's check `0x63d1eeb0` → `0x63d1edb8` → `0x6377a950` calls `pbl_aif_set_func`.
- **The refusal:** `pbl_aif_set_func` refuses a busy channel. `0x639fa1a8` → `0x639f8c68` reads AIF `+0x00` bit 0.
- **Channel:** AIF59 is `0xF3441300`, VPH channel 53, `reg0 = 3` (7/7 failures).
- **Cause:** the VPH model cleared AIF bit 0 only at the next 60 Hz vsync. av-cam arms the channel right after vsync, so it read busy for almost the whole 16.7 ms frame.
- **Model:**
  - Bit 0 drops 2 ms after the arm (`aif-busy-us`, env `A7C_VPH_AIF_BUSY_US`; 0 = old behaviour).
  - The layer latch `aif_started` is unchanged.
- **Transfer time:** not measured [?].

### 5. ParamSet error `0x2206`: front-end AIF1/4/5
- **The busy channels:** next, AIF1/4/5 at `0xF3002280/2400/2480` read busy (`reg0 = 3/0x803`; `+0x04` bit 31 set). That is the frame-synced front-end AIF (`fe_aif`, 6 channels) at `0xF3002000`.
- **SG1 state:** running in repeat mode (`0xF3120210 = 0x101`) with `+0x220 = 0x018f0e0f`, i.e. 400 × 3600 = 1,440,000 clocks.
  - At the a6400's inferred 36 MHz that is a 40 ms frame, slower than the 33,367 µs engine frame.
  - So a channel armed by one ParamSet was not done at the next.
- **Model:** the E0568 inference rule (SG clock such that the live-view raster equals the engine frame), applied to the A7C geometry.
  - 1,440,000 / 33,367 µs = **43.157 MHz** (`sg-clock-hz` = 43,156,837; env `A7C_SG_CLOCK_HZ`).
  - With equal periods, exactly one frame end falls between two ParamSets.
- **Clock:** inferred, not measured [?].

## Observation (n = 1 per step, same command line)

| Run | Models | First failure (gdb) | Refresh / assert | Result at ~70–80 s |
| --- | --- | --- | --- | --- |
| a | `F304` self-clear only | `0x208` in 1/4 sequences | > 10 / yes | oops at 68 s |
| b | + SGC3 | sequences 15/15 OK; ParamSet `0x2206`, AIF59 busy | > 10 / yes | oops at 69 s |
| c | + VPH AIF busy 2 ms | ParamSet `0x2206`, AIF1/4/5 busy | > 10 / yes | oops at 68 s |
| d | + SG clock 43.157 MHz | none seen | none / no | no oops; shooting screen (P, battery 81 %, grid, F--) at 76 s, then «Camera Error. Turn power off then on.» (~80 s; seen in 2/2 runs) |

Run d was repeated once with gdb breakpoints on `0x63948a8a`, `0x63947114` and `0x6393cb0c`. None reported an error up to the shooting screen (~76 s guest time).

## Alternative explanations

- **SGC3 and AIF timings.** The SGC3 one-shot and the AIF transfer time are models that the firmware's checks presuppose; neither was observed on hardware.
- **A slower real sensor.** A real A7C SG clock might be 36 MHz, with a live-view mode slower than 30 fps. In that case av-cam must pace ParamSet differently, and the 43.157 MHz value would only hide a missing pacing signal.
- **The new Camera Error.** It may come from one of these models (for example a status that real hardware latches and the model does not) or from an unrelated missing answer.

## Next experiment

Find the source of «Camera Error»:
- Break on the error-dialog request, or on writes to the camera error state.
- Repeat the same run with `A7C_SGC3=0`, `A7C_VPH_AIF_BUSY_US=0` and `A7C_SG_CLOCK_HZ=36000000` one at a time. This shows whether the dialog depends on one of the new models.

Then retest MENU → Shooting → Drive Mode (goal: BRK Focus in the A6700 position; see E9204).
