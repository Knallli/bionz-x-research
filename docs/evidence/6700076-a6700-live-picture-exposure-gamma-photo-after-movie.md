# E6700076 - ILCE-6700 simulator: exposure latch, tone curve, and a photo after a movie

**Date:** 2026-12-30 · **Type:** CP scene, ISP tone curve, AP handover; co-sim runs.

**The bright frame after a quick pair is gone, the panel applies the camera's tone curve, and the shutter works again
after the movie position.** Emulators `a6700-int` at `9898120` (local).

Labels: [O] observed in a run, dump or source; [O-neg] negative observation; [I] inferred; [A] assumed; [U] unknown.

## 1 Still pictures and exposure

- [O] `int-mf-1`: the stills of the run reach the card, F11 and F2.8 JPEG brightness within 2 %, thumbnails have their
  black bars (`a176b41`, `30a1ea3`), and the zoom noise reduction start and stop complete (CP SA cores end a known
  program, `ec8429f`; ZNR stop handshake `3af3e7c`). The photo after the movie was still missing.
- [O] The same run: one live frame 1.43 times too bright after a quick pair. A live picture takes the shutter of the
  sensor frame before and the gain at once; shutter and gains count from the sensor frame start (`a2a60c9`,
  `f2a70fd`); [O] no outlier in `int-rec-2`.

## 2 Tone curve

- [O code] The live and movie CamCore units hold a 128-point curve (`0xF3x3BD00`, octave segment shifts at `+0xC0C`,
  black at `+0xC40`). [I] linear interpolation between knots.
- [O] The model folds it into the exposure table of live view, movie layer, still JPEG and thumbnail (`07786d1`);
  statistics and RAW stay linear.
- The photo path's curve input is 0.25 of the OPD level [A] (`431ee1f`), the movie path takes the full input
  (`51cbad8`) [I], which puts Log middle grey at about 0.41. [O] `int-gam-1`, `int-gam-2`: panel mean luma 0.32 to
  0.43 in photo; the movie picture is visible instead of almost black.
- [U] The s709 look: the VFX look tables and the 3D LUT are loaded by the firmware but their order, size and content
  are not decoded and not applied.

## 3 Photo after the movie

- [O] `int-reg-1`: a third JPEG after the movie, at 32 s. The AP's video state machine no longer waits for frames
  that never retire: the sys-V count and the CP tick share one time base (E6700073 section 2).
- [O-neg] The audio completion of E6700070 (the zoom noise reduction start) was necessary but not sufficient: with it
  (`int-mf-1`) the shutter stayed disabled.

## 4 Open

- [U] The camera's own exposure for AF frames and the s709 look.
