# E9657 - The display task 0x6701B4 coordinates five parallel sub-state-machines on queue 0x90BF0274

- **Frontier id:** F31 (row F31-H8 context; the display coordinator structure). Continues E9653.
- **Date:** 2026-12-09. **Scope:** static work only (typed Ghidra on the CP server 8091, read-only). No simulator run, no camera, USB, SD, `/dev/mem`, firmware write, or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table.
- **Labels:** [O] observed; [I] inference; [U] unknown.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra address = file offset + `0x108000`). All addresses are Ghidra addresses.

## 1. The five dispatch steps [O]

`FUN_0066E848` (the dispatcher of task `0x6701B4`, queue `0x90BF0274`) calls five steps in sequence. Steps 1-4 were not decoded before; each is an independent sub-state-machine keyed by its own state word and message-sentinel class:

| Step | Function | State word | Message sentinels (u16) | Role |
|------|----------|-----------|--------------------------|------|
| 1 | `0x19F8E8` | `+0x10D4` / `+0x10D8` | `0x1100`, `0x1327` | logo/display state; posts to queue `0x9059000E`; category-3 log |
| 2 | `0x19E9D8` | `+0x10DC` / `+0x10E0` / `+0x10E4` | `0x1300`, `0x1400`, `0x8301`, `0x8041` | logo/HDMI state ("EV_LOGOdisplay_LOGO_ON", "HDMI_stop_comp"); posts to `0x9059000E`; category-4 log |
| 3 | `0x1A1050` | `+0x10E8` / `+0x10EC` | `0x8041`, `0x8201`..`0x8204` (`-0x7FBF`..`-0x7DFC`) | sound/audio state ("EV_LOGOdisplay_Sound_ON", "err_code"); 7 sub-states; category-5 log |
| 4 | `0x19DC18` | `+0x10F0` / `+0x10F4` | `0x1305`, `0x130B` | EE-playback/HDMI state ("is_Ee_Play", "HDMI_stop_comp"); posts to `0x9059000E` and `0x61003C`; category-7 log |
| 5 | `0x19C850` | `+0x10F8` / `+0x1100`..`+0x110C` | (OSD-pin handshake) | OSD-pin sequencer (E9653); 14-state handshake `0x19D37C` |

Each step reads its state word, filters the incoming message by its sentinel, and on a match advances its own state and emits log/event messages via `FUN_0066E7F0`/`FUN_0019C798` (category = step index+2) and `FUN_0019C1B4`/`FUN_0019C3DC` (queue posts).

## 2. Consequence [I]

- The "display task" is not a single machine but a **coordinator of five parallel sub-state-machines** (logo/display, logo/HDMI, sound, EE-playback, OSD-pin) sharing one event queue `0x90BF0274`. The OSD-pin sequencer (step 5) is one of five, not the whole task.
- The wake events on `0x90BF0274` are distributed across these five machines; the OSD-pin machine (step 5) is only one consumer class.
- The ExtFl/GP wiring commands (E9655, cmd ids `0x82C..0x87F`) are sent to `0x90BF0274` by `FUN_00680B18`/`0x6808B0`, but none of the five dispatch steps filters on the ExtFl message shape (they filter on the display/sound/EE sentinels above). So either the ExtFl config messages have a different consumer of `0x90BF0274`, or they are dropped by this task. Which consumer applies the router config is [U] and is the next F29-H5 step.

## 3. Ledger

Function names added for the four newly decoded steps: `VDFDisp::LogoDisplayState` (`0x19F8E8`), `VDFDisp::LogoHdmiState` (`0x19E9D8`), `VDFDisp::SoundState` (`0x1A1050`), `VDFDisp::EePlayState` (`0x19DC18`). Step 5 `0x19C850` was already named `VDFDisp::OsdPinSeqStep` in E9653.