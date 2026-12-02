# E9445 - ILCE-6700 M0 cycle 12: encoder-decoded blend factors, CME blend fills and the 8-bit glyph texture leave 0 refused GPE commands; the OSD is double-buffered (MA units 0x40F/0x40E) and the last presented buffer shows the NTSC notice dialog over the dimmed shooting OSD; PE[0]=0 draws are fire-and-forget (no completion expected)

Date: 2026-12-02. Scope: one cycle (C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order), plus one compile-only cleanup build. LOOKAHEAD PROBE: the E9429 zero-sync CP stand-ins stay on, so no fidelity claim. Follows E9444; corrects two E9444 points (section 5).

## 1. Static decode (libgpe.so rootfs15 `/lib`, sha256 prefix `f2d0ab0b6c2c2b07`; libObj.so sha256 prefix `a8103e850d638df2`) [O unless marked]

- **Blend factors, from the encoders.**
  - Per-pixel blend flag set (BitBlitSPC param `+0x70`): `PE[0x760]` = 1, or 3 with `PE[0x774]` = alpha when alpha != 0xFF; `PE[0x770]` = `0x05040501` (`0xbbbc..0xbc0c`, `0xbd8c`).
  - Flag clear and alpha != 0xFF: `PE[0x760]` = 1, `PE[0x770]` = `0x09080901`, `PE[0x772]` = `PE[0x773]` = alpha (`0xbdac..0xbe20`).
  - Flag clear and alpha 0xFF: `PE[0x760]` = 0 (`0xbe28`).
  - FillRect CME mirrors these in `0xB01`..`0xB06`:
    - mode 1: `0xB02 = 0x09080901`, `0xB04 = 0xB05` = alpha (`0xc218..0xc268`);
    - mode 3: `0xB02 = 0x05040501`, `0xB06` = alpha (`0xc2e0..0xc32c`);
    - mode 2: `0xB02 = 0x0c000100`.
  - So factor codes 4/5 are source alpha and 1 - source alpha, and 8/9 are the constants in `0x772`/`0x773` (`0xB04`/`0xB05`). Mode bit 1 scales the source alpha by `0x774` (`0xB06`).
  - E9444's [A] (4/5 = constant, 8/9 = source alpha) is retracted. The byte order `{src alpha, dst alpha, src colour, dst colour}` stays [I]: it makes both values non-premultiplied source-over. Factor `0x0c` and mode 2 are not modelled.
- **CME blend fill:** op `0xE3` is FillRect format 0 (16 bit) with a blend mode (`0xc500`); `PE[0xB07]` holds the RGBA4444 colour (`0xc1b4..0xc1dc`).
- **8-bit texture** (format 2, code `0x21`, table `0x15a20`):
  - BitBlitSPC writes `PE[0x730]` = param+0x77 & 0xF, `PE[0x740]` = param+0x76 & 0xF and `PE[0x741]` = byte-reversed param+0x6C (`0xbb30..0xbb9c`). Only format 3 gets the CLUT helper `0xb31c`, so format 2 is a plain 8-bit texture [I].
  - Model [A]: bits 3..0 of `0x740` select R, G, B, A from the constant colour `0x741` (0xRRGGBBAA), the other channels from the texel.
  - The run's text commands use `0x740 = 0xe`, `0x741 = 0xddddddff` (light grey, alpha from the texel); `0x730 != 0` is refused.
- **"Async" completion (point 3 of the brief):**
  - PE[0] = 0 is written only when the async flag is set and the callback is NULL. In that case neither `DrawCompRequestInterrupt` (`0xb160`, arms `0x01111000`) nor `CMF::SetCallback` runs (FillRectSPC `0xb7c0..0xb81c`, FillRect `0xc450..0xc4a8`). Every other draw writes PE[0] = 1 and arms the interrupt.
  - The DrawComp thread (`0xe18c`) receives the `SetCallback` count on queue `0x8082088B`, then waits in `cglWaitIntrMC` for any armed bit except `0x800` on queue `0x820888` (`IntrWaitBitCore` `0x15558`). It then signals the semaphore and posts `{5, 0, count}` to the draw queue `0x80820884`, where `Gperm::Main` calls `DoCallback`.
  - Linux has no GPE driver (E9206): the LIRO (`av-cam.bin`) handler posts `enable & status` to those queues (E9207).
  - So the interrupt contract is the PE-sync bit raised for PE[0] = 1, which the model already raises (bit `0x01000000` [A], E9213). PE[0] = 0 commands expect no completion [I].
- **Presented buffer:** `grm::ExternalOSDIF` `FUN_00210e90` (libObj ELF VA `0x110e90`) copies the present message.
  - Message layout: +4 swap flag, +8 the frame identity, +0xC colour pref, +0x10 width/height, +0x14 rect.
  - It sends `MpOsdTransSetMpOsdData` (cmd `0x1003`) to av-cam `osdTrans` `0x8280084D`, or the no-swap update `0x8280084E`.

## 2. Change

`sony-a6700.c`, all under the existing opt-in `gpe-draw-spc` (default path unchanged):
- `A6700GpeBlend` with the decoded factor codes and modes 0/1/3.
- `0xE3` CME blend fills (`a6700_gpe_cme_blend_fill`).
- Format code `0x21` textures (`a6700_gpe_tex8`).
- A wider per-draw log line.

Run binary `bins/g25-5a063e11` (SHA-256 `5a063e111cdf1ad7c6c995499694d89a28dd42a6cf8731826f0d10cde80f4c52`). It also carried a short-lived opt-in `gpe-async-irq` that raised bit `0x00100000` for PE[0] = 0 commands [A]. The run showed nobody arms or waits for it (section 3), so it was removed again. The compile-only cleanup binary is `bins/g26-4bd21387` (SHA-256 `4bd21387e46821a611912a83f8c845a333d0153516c382d3507b91d7588b37a2`, no `gpe-async-irq` string).

Options `g25-opts.txt` = `g24-opts.txt` + `gpe-async-irq=on`; ladder `ap-g25`. Gates `e9445_gates.txt` = `e9429_gates.txt` plus:
- `OSD_PRESENT_110e90` (libObj, `regs=x1 deref=x1+0x0:32`);
- `DRAWCOMP_WAKE_e1f0` and `GPE_DOCALLBACK_c5a8` (libgpe).

Focused tests: 60 OK for each build.

## 3. Run `zs12-r1` [O]

- Verdict `budget` at guest 207.42 s (wall 68.1 s), no failure marker. `PPO_ret` 1, `G8_redraw` 21, `L6` 262, `MODEL_SYS_ERR` 0.
- GPE: 115 doorbells, **110 draws, 0 refused commands** (no `refused` / `not modelled` line).
  - Draws: fills, `fill16-blend` (the 2-pixel rule-of-thirds grid lines and a full-screen dim fill), `blit16-spc` icons and the 600x416 panel, and 2 `blit8to16-spc` text draws (186x38 at 227,161, texture `0x10db03c0` stride 192).
  - 67 distinct window hashes. The tap stores raw frames for the first 64 draws only; later draws are hashes in `draws.jsonl`.
- `gpe-async-irq` raised `0x00100000` 16 times. Each time the interrupt enable was 0 and the guest never armed it before those commands; the bit was later cleared by the guest's `+0x10 <- 0x1111000` [O]. This confirms the fire-and-forget reading.
  - `DRAWCOMP_WAKE` 5 hits and `GPE_DOCALLBACK` 5 hits with `(gpe 0, core 0, count 1)`. Each follows a PE-sync interrupt (`status 0x01000000, enable 0x01111000`) [O].
- Presents (`OSD_PRESENT`, 20 hits):
  - 5 swap presents carry `{1, 1, 0x40F|0x40E, 1, 640x480, rect 0,0,640,480}` in the order 0x40F, 0x40E, 0x40F, 0x40E, 0x40F. The other 15 are no-swap updates with a zero body.
  - The draw sequence alternates in the same order: buffer A `0x38fb4100` (clear at 27.46 s), B `0x37216100` (32.27 s), A (33.04 s), B (34.08 s), A (35.03 s). Each swap present follows a full redraw.
  - So 0x40F = A and 0x40E = B [I: by alternation]. The +8 field is an MA unit id, not an address [O].
- **Presented frame:** the last swap present names 0x40F (A) after A's last redraw (draws 86..110). Draw #110's window hash equals draw #59's (`58826f09e7fd...`) [O]. That frame is the **NTSC notice dialog** (`dlg_etc019`):
  - the UI language is German; the text reads "Running in NTSC.";
  - light grey 8-bit glyph text on the 600x416 panel;
  - the panel sits over an opaque full-screen dim fill (first pixel `0x000f`);
  - the shooting OSD is under it.
- The shooting-OSD layer just before the dim (draw #56, `e06359d1...`) shows:
  - an orange "NO CARD", then RAW, H-X.FINE, 26M, 4:2:2 and the AF-C badge;
  - the green iAuto icon, the copyright, frame and focus-area icons;
  - the Bluetooth/remote and Wi-Fi icons;
  - AF ON, MECH, the two Av/Tv icons;
  - the grid lines.
- Frames in the session scratchpad `g14/`: `latest-full-osd.png` (the presented frame, draw 59 = 110), `latest-full-osd-shooting-layer.png` (draw 56) and all `e9445-zs12-r1-*` frames.

## 4. Composition [I/U]

The UI renders into two 640x480 RGBA4444 buffers: MA units 0x40F/0x40E, at `0x38fb4100`/`0x37216100` + `0x100`. libObj hands the chosen unit to av-cam `osdTrans`, whose `vdt_flow_osd_mix` -> VFX/AIF composes it with the video plane (display-output-path notes). That composition stage, the video plane (no sensor) and the panel scanout are not modelled. The scanout tap shows the presented OSD plane, not a composed panel image [U for the composition].

## 5. Corrections

- E9444 [A] blend factor codes (4/5 = constant, 8/9 = source alpha): retracted by the encoder decode above. E9444's dark 600x416 panel was this artifact; with the decoded codes the panel blends by its texture alpha.
- E9444 "async draws whose callback interrupt is not modelled": PE[0] = 0 draws have no callback and arm no interrupt. Draws with a callback use PE[0] = 1 and the modelled sync bit (5 observed callbacks).

## 6. Limits and next boundary

- Byte order of the blend factors [I]; factor code `0x0c` / mode 2 and `0x730 != 0` are unobserved and refused. The A/B unit mapping is by alternation [I]; raw frames are capped at 64 per run.
- The CP replies remain E9429 stand-ins (M6a works on real replies).
- Next: osdTrans/VFX/AIF composition (av-cam) for a panel image; a frame with real CP replies.

## 7. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3     # g25, later g26 (compile only)
QBIN=~/qemu-a6700-build/bins/g25-5a063e11/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g25.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs12-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g25 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g25-opts.txt)" --gates artifacts/a6700-boot/gates/e9445_gates.txt --scanout --scanout-png --budget 180 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
python -m tools.research.a6700_fbdump convert <raw> --format rgba4444 --width 640 --height 480 --stride 640 --out <png>
```

Observer-free (plugin gates and logs only); not repeated (owner run-minimization order). Ladder and run overlays deleted after use (disk; receipts kept).
