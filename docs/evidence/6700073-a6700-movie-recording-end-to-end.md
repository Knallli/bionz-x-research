# E6700073 - ILCE-6700 simulator: a movie is recorded to a finalized MP4 on the card

**Date:** 2026-12-30 · **Type:** CP, AP and encoder device models; co-sim runs.

**Record key to finalized `C0010.MP4` works. The encoder is a command-level stand-in: since `2ed7ad6` a HEVC clip shows
the test scene in 32x32 blocks (section 3.4); the sound is an
artificial tone (section 3.7).** Emulators `main` at `200bcaa`. Sections 1 to 4 describe `9898120` unless they name another commit.

Labels: [O] observed in a run, dump or source; [O-neg] negative observation; [I] inferred; [A] assumed; [U] unknown.
Run names are directories under `artifacts/a6700-runs/` (git-ignored).

## 1 Result

- [O] `int-movthm-11` (ROM boot, 64 GB card): `C0010.MP4`, 3840x2160 at 59.94p, HEVC; 330 of 330 pictures decoded
  with AVAssetReader without patching; presentation times without gaps; sound track; thumbnail shows the test scene;
  three quick photos, PLAY and a photo after the movie are on the card (ARW and JPEG). The picture was still grey.
- [O] `int-movpic-3` (branch state `c156a45`): 450 of 450 pictures decode and show the scene with the moving box; bar
  colours within 9/255 of the panel.
- [O] `int-crash-2` (`907595a`, ROM boot, AF lens): AF-S photo, three quick photos, PLAY, movie (330 of 330 pictures
  decode), photo after it. Five ARW and five JPEG files, clip and thumbnail are on the card; no exception.
- [O] The card must meet the camera's speed class: runs with the small card wrote no movie (`int-movthm-7`).

## 2 What was missing, in the order found

| Stop | Contract that was added | Seen in |
| --- | --- | --- |
| The change to recording mode never commits: the VFX look-table job times out | PL080 memory-to-memory channels run their linked list and raise the terminal count (`9e5a057`, `03bf488`) | [O] `int-rec-3`, `int-rec-5` |
| The AP gets no frames back; record pictures are never due | The AP sys-V count is loaded from the CP's receive-tick counter at its start strobe and counts +1 per tick; the CP latches that tick into unit-2 channel-3 capture (`b323544`, `b5f4f20`) | [O] `int-due-2` |
| The recording-allowed state comes many seconds late | CP audio DMA takes its byte rate from the frame-format register while running (`cdfa4dd`); its frame counter follows the receive tick (`a942189`) | [O] `int-aud-4`: audio pin about 1 s after the key |
| No encoder start completion | The AP SABIN audio jobs started from the unit's local window end on channels 0 and 2 (`6fd4fd6`) | [O] `int-start-7` |
| The sound encoder never produces data | The sound program `PR_LPCME` runs at command level from the unit doorbell (`d3c575a`, `be5dfc3`, `e97418f`) | [O] `int-lpcm-6`: time code advances |
| The clip writer's copy never returns | A `DMAMOV` to DAR completes the channel's transfers and drops its MFIFO residue (`1141e55`) | [O] `int-lpcm-13`, `int-lpcm-14` |
| The sound stop never completes | STOP drains every full access unit and flags the last one with data with the AAUG end bit; result `0x44` waits for ring space (`a055ea3`, `63cba0e`) | [O] `int-lpcm-19` |
| The writer waits for the movie thumbnail | CP resize from a one-plane compressed 10-bit YC source (`a8d8a34`); the recording picture at port `+0x380` of `0xF4000000` / `0xF4100000` is drawn when the thumbnail resize reads it (`1dd09a2`) | [O] `int-movthm-1`, `int-movthm-4` |
| Some pictures are skipped by the clip's edit list | HEVC units in reorder order with decode time two frames before presentation time, matching the camera's GOP (`2575f71`); per-parameter-set lengths in `nal_info` (`5d6e6b7`) | [O] `int-movthm-10` |
| The clip's parameter sets are empty | The crypt-eMMC window exists only for the eMMC SDHCI and DMA330 #1; DMA330 #0, SD, LDEC and WLAN see DRAM at those addresses (`9898120`) | [O] `int-movthm-11` |

## 3 Contracts

### 3.1 Encoder (`imola`)

- [O code] Reply `0x13` carries the free command buffers; reply `0x0f` carries the channel id; every mailbox gets
  its events, and the event ring wraps at the slot count of its header (`8165216`).
- [O code] Commands `0x1e`, `0x1f` (picture, with a stop request) and `0x21` are answered with their events. The
  model writes a constant grey H.264 or HEVC stream in the firmware's size, profile, level and rate
  (`eec4e8b`, `478e9a0`). `nal_info` field meanings and the 4-byte length framing are [I]; several HEVC parameter
  block value meanings are [A].

### 3.2 Sound program

- [O code] The driver's only notice to the DSP is its write of unit register `+0x0C`; parameters, result slots and
  the PCM, ES and AAUG rings are in shared memory. The host consumes an AAUG entry only when the ES write pointer
  moved, so an end marker without data is never consumed [O `int-lpcm-17`, `int-lpcm-18`].
- [I] 16-bit samples of the MP4 LPCM type are byte-swapped (the writer declares big-endian PCM); other types are
  copied [U].

### 3.3 PL330

- [O] The clip writer's program reads 128 bytes more per item than it writes (the known tail over-read, E9441).
  Over 70 items the residue fills the 4 KiB MFIFO and the channel locks up [O `int-lpcm-8` to `int-lpcm-12`].
- [I] A real DMA330 drops that residue at a `DMAMOV DAR`; the lane case is not proven on hardware. A replay of
  recorded driver programs showed no data loss from the rule (`int-movthm` package).

### 3.4 Picture source of the encoder

- [O] The picture address of an encode command is the CP's recording buffer (written at port `+0x380`) plus
  `0x9E400000`, for all five ring buffers; one plane, 4800 bytes per line at 3840x2160.
- [I] It is one buffer seen from two sides. [U] How the camera sets up that window.
- [A] Transport: the encoder model loads 68 sampled lines per picture over the simulator's memory link, and the CP model
  draws a line when it is loaded. The simulated PCIe window does not carry the picture.
- [A] A reordered unit shows the input of one frame before its display time.
- The HEVC writer codes one flat colour per 32x32 block, so fine detail is lost. H.264 clips stay grey.

### 3.5 Second start of the CLV unit

- [O `int-final-1`, `int-crash-1`] With an AF lens, the photo after the movie crashed the CP firmware. The start words
  `0xF3C20410` / `0xF3C20510` kept bit 0, so each new start failed the check at `0x76C14C` ("CLV Start Error
  `0x20608`"). After 11 failed sensor refreshes the firmware writes to address 0 on purpose (`0x4B364A`, "S-Ele Refresh
  ng force exception").
- [I] Both words are load requests that the unit clears, like the same words of CamCore0/1. The model does so since
  `907595a`; `int-crash-2` runs to its end without the exception.

### 3.6 Exposure after the movie

- [O `expo-d1`, `expo-t1`] With one result slot filled, the eight area light levels of the CP read zero from the lever
  back to photo until after the next still. The exposure key falls below the program table, the half press takes the
  maximum-gain row (sensor gain 15.8, digital gain 5.57: white live picture), and the photo gets ISO 160 at F2.8.
- [O] The CP keeps an address list for each of two result slots at the distance `0xA000`; the zones and the area
  rectangles repeat at that distance. [I] The unit fills the area sums (`+0x4F28`) of both slots, and the CP uses the
  second one after the movie. The model does so since `318b87f`.
- [O `int-expo-2`, `318b87f`] The photo after the movie has ISO 100 at F3.2 like the quick photos before it (JPEG mean
  92 against 89 to 90; it was 124), and the live picture is not white at the half press. Five ARW and five JPEG files,
  thumbnail, 330 of 330 clip pictures decode in order.

### 3.7 Sound: artificial microphone and picture times

- [A, owner decision 2026-12-30] The CP capture ring holds a steady tone, 1 kHz left and 500 Hz right at -20 dBFS, as
  two signed 16-bit samples per frame (format mode 1); other modes stay silent ([U] their sample layout).
- [O `int-mic-1`] The tone arrives in the clip with the right pitch, channel order and level. So the byte order of the MP4
  LPCM type (section 3.2) is right.
- [O `int-mic-2`, a counter as the signal] 16 samples were repeated after every 60 pictures. [O code] The writer cuts the
  sound at the picture times (`WaitForAudioInfoAccumulation`, libmpr `0xFA2CC`); the encoder model had rounded the
  picture time from 1501.5 to 1501 ticks of 90 kHz. The times now come from the exact frame rate (`d54475a`);
  [O `int-mic-3`] the tone has no break.

### 3.8 Scene from a host picture

- [A, owner decision 2026-12-30] `cp-scene-file` replaces the test pattern by pictures of a host file; `a6700 power-on
  --scene webcam` fills it from the Mac's webcam. A picture is held for one sensor frame, a still takes one.
- [O `cam-a`, synthetic file] Live view, AF-S and exposure work with it; JPEG and ARW of each shot show the same picture.
  The webcam itself has not been tried. Such runs are not deterministic and never use a boot checkpoint.

## 4 Refuted

- [O-neg] The missing pictures of the first clips were not a missing hardware element before the encoder start: the
  runs stopped before the late start, and the list filled because pictures were never due.
- [O-neg] The dropped `START_COMP` reply (`0x855d`) in `libInfraAvbbc` is not the start completion and its drop is
  not a fault; the completion is `0x8504`.
- [O-neg] A larger MFIFO or flushing at `DMAEND` does not fix the writer (the flush was already on).
- [O-neg] Encoding up to the stop sample alone does not complete the sound stop (`int-lpcm-16`).

## 5 Open

- H.264 clips are grey; HEVC detail below 32x32 pixels is not coded.
- The gain byte of the area sums is still read from a fixed CP RAM address. It follows the mode and is not stale after a
  movie [O `expo-d1`]; whether the real unit's sums depend on it is [U].
- A clip can end with up to about 24 ms of missing sound [O `int-merge-1`, 450 pictures; not in the 330-picture
  `int-mic-3`]: at STOP the sound model closes with the samples in the ring, and does not use the stop sample of the
  command [I].
- Sound formats other than 48 kHz, 16-bit stereo are not tried.
- Playing a clip in the camera needs a video decoder (decoder commands are not modelled); a host decoder is an
  owner decision.
