# R6: static gap survey of the simulator (2026-12-29, stopped early)

Read-only survey of the integration branch `a6700-int` (emulators `bc2ea48`), without any simulator run and without a
code change. 25 areas were planned. **6 finished, 6 were stopped part-way, 13 never started**, and the planned
cross-check of all proposals did not take place. So every design below is **one reader's result, not reviewed**: check the
decisive address before implementing. Labels: [O] observed, [I] inferred, [A] assumed, [U] unknown.

Detailed notes (local, git-ignored): `artifacts/a6700-work/sw/<area>.md`.

| State | Areas |
| --- | --- |
| Finished | integration, movie-return, recording, heif, audio, playback |
| Stopped part-way | autofocus, exposure, still-modes, ap-display, usb; wireless (just begun, no finding) |
| Not started | storage, ap-core, cp-core, cp-errors, darwin, power, adam, sensor-imu, lens, ui-menus, stability, speed, harness |

## 1. What matters most

1. **Photo after movie will most likely hang again** with the current integration branch, one step later (section 2).
   The fix is about 50 lines and should go in before run MF, otherwise that run is likely to show only this.
2. **Playback overwrites AP memory at a wrong address** on every picture display (section 3). About 25 lines.
3. **The autofocus lens model probably scans in the wrong direction** for one command form (section 4). Settle this before
   run AF.
4. The rest of the integration branch held up against firmware code and existing traces; one small defect (section 5).
5. A movie recording cannot start today, for three decoded reasons (section 6).

Suggested order: sections 2, 3, 5, then the autofocus direction, then the 10-bit resize (section 7), then recording.

## 2. Photo after movie: `cp-znr-handshake` (value 5, about 50 lines)

- `cp-sacore` should deliver the missing reply 98 A3: interrupt ids, start order and the A3 condition match the firmware [O],
  that its program-name check passes is [I].
- After A3 the ZoomNrEe driver streams (phase 3). Its stop (0xB54B78) writes 2 to the word at shared block + 0x1F8, then
  waits for 3 (0xB54CFA) **without a timeout** [O]. The CP has one writer of that word, 0x518888 (values 0 and 2), and one
  reader, 0x518630 [O]. Only the DSP program can write 3, and no model does. Then `adf_proc_set_path` 0x0323 hangs at
  sequencer state 10 as before [I, strong].
- Design: while program MN_SAZNRSA07 runs on its core, a 2 at [core + 0x110] + 0x1F8 becomes 3. One timer (10 ms [A]) from
  the recognised start until +0x00 bit 0 clears; timer and core index in a CP-only checkpoint section; reset deletes it.
- Run check: path word 0x11EEC04 goes 1, 2, 3, 0; 0x518AE8 runs; shutter enable 0x196EE48 = 1; second photo on the card.
- Not provable statically: the photo path restart after a movie, and the AP part up to `EnableCapture`.

## 3. Playback

- **`sabin-fill-address` (value 5, about 25 lines, decoded).** Word +0 of the SA_FILL_0x01 block is the image address >> 2
  (built at av 0x011ad814, CP twin 0x6a80f0) [O]. `a6700_apsabin_job` uses it unshifted and ignores the x/y offsets. In run
  eb-7 the fill went to 0x34700000 instead of 0xD1C00000: 614,400 bytes at a wrong place for each of five buffers.
- **`sabin-rotate90` (value 4, about 120 lines).** Portrait pictures need the program SA_ROT900x02 (av 0x011ad8a4, CP
  0x6a8150). Neither side knows it, so the job never ends. Direction counter-clockwise [I], chroma resampling [A].
- **`imola-decode-protocol` (value 4, about 420 lines).** Movie and HEIF playback need decoder commands 0x28 to 0x2E and
  events 4, 5, 8, 9, 10. Real files also need an H.264/HEVC decoder on the host: owner decision (section 10).
- Index view, zoom, delete and rotate were never exercised in a run; no further missing unit was found.

## 4. Autofocus (part-way)

Offline judge on y2 memory (`sw/autofocus-tmp/judge2.py`, no simulator), scene 0x1700:

- The kept peak was found at 0x16FD in descending sweeps. The value used for the lens depth decides what follows [O offline]:
  - Default depth 2: the spacing limit is 8 units, our lens moves 48 per V. `eval_decide` (0x9B1076) returns -2, which is
    a **request for a second, fine scan**, not a failure. This corrects the "-1/-2 = give up" note of fb part 20.
  - Depth 0x40 written into the records and scan state forced to 4: the drive target 0x15CCD28 becomes 0x16FD, so the path
    from the peak to the lens move works offline. With state 3 the target stays 0x1600. That the real sequence is in state 4
    here is [I].
- **Scan direction.** The builder 0x9C293C uses two forms: flags 2 = start behind the current position, down to the lower
  limit; flags 6 = start just below it, **up** to the upper limit [I from code]. Our model always drives to the upper
  position first and scans down. The commands read from the existing traces had flags 6 at both presses. Proposed: go to the start position, then scan in the
  commanded direction.
  Contrary evidence: ascending sweeps offline gave wrong peaks (0x18F0 for scene 0x1700). The harness data come from a
  descending run, so this is **inconclusive**, not a confirmation.
- The scan speed code in command 0x1F is ignored by the model. Obeying it (about 6 to 24 units per V [I]) goes with the
  two-pass scan. Declaring a large depth so that one pass is enough would be a tuned stand-in.
- The fine second pass could not be reproduced offline. Open: AF-C, touch focus, AF as the default.

## 5. Integration branch check

Checked and in order: thumbnail frame stage, `cp-sacore`, `cp-audio`, encoder hold, focus result registers, checkpoint state.
Only `cp-dgain` has run before.

- **`fopd-pair-latch` (value 2, about 10 lines, decoded).** `cp_cev_fopd_frame()` tests the SVR gate separately at start and
  end. If SVR changes within a frame, the CP gets an end without a start and records the previous frame id twice. Latch the
  decision at the start.
- Run AF will probably have SVR = 0 [I], so "one record per id" passes trivially. Testing the gate needs a slow shutter.
- A still does not take the live digital gain from +0x4410 (en-46) [O]. A dark F11 JPEG in run MF would be this gap and would
  not refute `cp-dgain`.
- Run MF may need about 2,300 s of its 3,600 s limit; start it alone.
- Drop the `a6700-scene` log of `bc2ea48` before anything goes to main.

## 6. Movie recording

- **`imola-channel-protocol` (value 3, about 70 lines, decoded).** Three faults stop every start: command 0x13 is answered
  with 0 free command buffers; every channel gets id 0 (the id is reply bits 23..16); events exist only for mailbox 0 and stop
  at the slot count.
- **`imola-avc-stream` (value 5, about 330 lines, mostly decoded).** Start 0x1E, picture 0x1F and stop 0x21 with their
  messages, and a valid H.264 stream written on the host, as the ILCE-6400 model does. The clip would show a grey picture: the
  encoder input format is unknown.
- `imola-hevc-stream` (value 2, hypothesis): XAVC HS, needs CABAC.
- [U] What the record key does with the 64 GiB card: no run has pressed it since. Muxer, file writer and the transfer out of
  the encoder need no further device.

## 7. HEIF

- The encoder is the Imola core on the AP, the same as for movies [O].
- **10-bit resize (value 3, 50 to 80 lines; found by two readers).** `a6700_aprc_resize` refuses the 10-bit job 4040 x 1080
  bytes to 3232 x 1080 (runs fi-9, en-77) and keeps GO, so the encoder is never reached. The CP engine already has
  `cp_rc_10to8` / `cp_rc_8to10`; share it, with the reverse direction. This alone gives no file.
- `imola-still` (about 350 lines, hypothesis; command 0x20) and `hevc-intra-writer` (about 1,300 lines). Raw I_PCM would be
  64 MB against a 7 MiB target, so a real encoder is needed.

## 8. Audio

- `cp-audio-frame-counter` (value 3, about 55 lines): 0xF48ABE14 must advance per V, 0x320 once and then 0x321 four times
  (0xB527B0, 0x51464C) [O]. Today it stays 0. Whether the tick follows the camera V or the panel V is [U].
- `cp-audio-system-sound` (value 2, about 90 lines): beeps use port 3 at 0xF48A1C00, polled, no interrupt. Bytes per frame [U].
- `ap-audio-codec-core` (value 3, about 400 lines, hypothesis): AAC/LPCM programs on the AP units, needed for sound in clips.
- The codec needs no model. The AP blocks 0xF30A0000 and 0xF31A0000 are resize units, **not audio** (corrects en part 19).

## 9. Other partial results

**Exposure.**
- The gain register is written one sensor frame after the SHR of the same exposure, in both ramp directions [O in traces,
  per the reader]. The model combines both at once, so one frame mixes the new shutter with the old gain. Live view then holds
  its last frame during a shot, which would explain the brightness jumps between quick shots [I].
- Proposed: combine the SHR of the previous frame with the current gain; digital gain follows the processed frame. Unfinished:
  the alternating SHR low byte 0x02 on every other V.
- Still readout: the timing register gives 1120 x 4362 clocks. At 72 MHz (inferred from live view, 326 x 3680 = 16.7 ms) that
  is 67.9 ms; the model uses a fixed 16.68 ms [I]. Check the effect on drive speed and long exposures first.

**Still modes.**
- Only Compressed RAW is covered. Uncompressed and Lossless L go through the AP raw unit "SRW" (0xF3050000, 0xF3060000,
  0xF3160000); lossless also through "LLC" (0xF30D0000, INTID 0x7B, 512 x 512 tiles) [O code]. Neither has a model, so these
  settings would stop a shot [I].
- SRW reads the raw out of CP memory over PCIe. JPEG sizes M and S, bracketing, bulb and noise reduction were not finished.

**Display.**
- The white line at the left edge is the test scene's own border, not a defect [O code].
- The movie picture is 404 lines high at offset 38 of a 480-line raster (0xF42A7008, 7014, 7018). The panel output uses the
  window as the whole frame, so the OSD is stretched [O registers].
- With the eye at the finder the CP stops the LCD and enables the finder output (unit 1, 0xF1246000); the model does not
  separate the two [I from run da-9].
- Photo live view uses a BT.601 matrix, movie BT.709; the model always uses 709, so playback colours may be off [I].
- Proposed: raster geometry, finder output, panel colour, and skipping the compose when picture and OSD are unchanged
  (about 4 % host time [I]). Dark green frames: cause open; the video plane's mute (0xF42A7108) was the last lead.

**USB.** From the memory dump of 2026-12-13, no camera access:
- The core is a DWC_usb31, 1.70a, in dual-role mode with 16 endpoints; gadget interrupt 216 [O]. The identity in our model is
  **refuted**; the register values are in `sw/usb.md`.
- `usb_beets` runs in device mode 2, not 1 [O]. With 1 the driver never reads who is attached.
- The port controller's interrupt pin (P17.15) is active low and idles at 1 [O]; ours has the opposite polarity.
- The AP GPIO interrupt stage 0xF1030000 (inversion, edge selection) has no model [O]. Pins 11 and 12 interrupt on both edges.
- A complete attach sequence with timestamps is in `sw/usb.md` section 4 and can serve as the reference for a model.

## 10. Owner decisions

1. Lift the pause for run MF and run AF, preferably after sections 2 to 5 are built in.
2. HEIF: about 1,700 lines for one file format, while RAW + JPEG works.
3. Playing real movie files: accept a host video decoder (for example libavcodec) as a dependency?
4. Sound: audible output on the host, and an invented microphone signal for the level meter?
