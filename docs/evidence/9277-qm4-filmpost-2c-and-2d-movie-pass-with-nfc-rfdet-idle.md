# E9277 — QM-4: with the upstream NFC RF-detect idle fix the FilmPost 2c capture re-encodes in QEMU (1 of 3 attempts), and the 2d movie flow writes a clip with no guest fault

- **ID:** E9277
- **Date:** 2026-11-30
- **Claim:**
  1. **The ~36 s `nfc_event.c:319` deadline did not occur with `NFC_RFDET_IDLE=1`.** Upstream `515d7a5b` (opt-in `nfc-rfdet-idle=on`, `run.sh` `NFC_RFDET_IDLE=1`) holds GPIO P0.6 (the NFC RF-detect input, Backup `0xF904DC/DD` = 0/6) high. In the packaged 8.2.5.7 capture boot with the full auto-on FilmPost mod loaded, `qm4-auto-3` ran to a guest uptime of at least **62.79 s** (the poll that read `fp_jpg`; idle time 102.15 s) with no `nfc_event.c:319` BUG, `vector exception` or `cxd4115-wdt` reboot (`fault.monitor = false`, `watchdog = false`, 0 matches for `nfc_event`/`BUG:` in `serial.log`), and `qm4-auto-2` ran to 57.76 s the same way. Earlier mod-enabled arms of this chain that reached the late window faulted with `nfc_rsrc_event_` at about 34-36.5 s guest time (E9264, E9268).
  2. **The full FilmPost encode completed and logged `fp_jpg`.** `qm4-auto-3` (`FilmPost_ilce6400_8257_auto.mod`, flags `0x2C`, two hooks, `--norandmaps`, settle 34): shutter at guest `19.681903 s`, and the guest log carries `fp_jpg #0001 wh=1770x0fa0 sz=0009782d->0008eb07 mm=00378000 cfg=0000 nw=3 sl=1 ms=00a60e sig=4d57,ffdb,ffd8`, first seen at guest uptime `62.79 s` (poll 40 of 41). That is the in-guest record of a 6000x4000 JPEG re-encoded from `620,589 B` to `584,455 B` in `0xA60E` = `42,510` ms with three workers and a peak mmap of **3,637,248 B** (3.47 MiB, inside the 3.5-4.5 MiB budget, `total_mmap_limit_ok = true`).
  3. **The exported JPEG differs from the stock capture.** The exported `DCIM/100MSDCF/DSC00001.JPG` is `6000x4000`, decodable, SHA-256 `8aabdc431008da62c8b093064a7a2980a1b85cd2bf2a170550478e291fcdeeaa`; the stock control `qemu-cp37/s3` (same boot recipe, no mod) is `c8eaf965c1b817104dc78a73d1861d709ab6a4fda0e60b4db062024ba6a1d812`. Both files are `819,200 B` because the slot is padded, so the re-encode is shown by the `fp_jpg` record and the pixel delta, not by the file size. Pillow `ImageChops.difference` of the two decodes: per-channel mean absolute difference **`[3.272, 0.888, 2.916]`**, extrema `[(0, 56), (0, 10), (0, 52)]`.
  4. **The 2d movie flow writes a clip.** `qemu_wbi_media_flows movie` with `NFC_RFDET_IDLE=1` on the rebuilt QEMU (which also carries upstream `0c70dea6`, the continuous 48 kHz PCM ring write pointer): `boot_wall_s = 25.0`, `recording_nonblack = 304,124`, `stopped_nonblack = 307,200`, `PRIVATE/M4ROOT/CLIP/C0001.MP4` `4,197,977 B` (SHA-256 `4e4e825638db8b9806113363b9d5064ddaccb6b9cedab398e127b43671c75cc0`; boxes `ftyp 28`, `uuid 148`, `mdat 4,194,128`, `moov 2,169`, `meta 1,504`) plus `C0001M01.XML`, `MEDIAPRO.XML`, `STATUS.BIN`, the AVCHD index files; 0 matches for `nfc_event`/`BUG:`/`Oops`/`UTIMER`/`cxd4115-wdt` in the run `serial.log`.
- **Status:** BM-4.2 / QM-4 are satisfied for **one** offline QEMU capture: the FilmPost WriteStill path runs and re-encodes under the loader. They are not satisfied as a reliable result: only one of three attempts produced `fp_jpg`.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`; native `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin`; `EXTRA=norandmaps` (libmpr r-xp base `0x06D00000`, patch page `0759b000-0759c000 rwxp`).
  - `qemu-system-arm` rebuilt from the overlay with upstream `515d7a5b` + `0c70dea6`: `~/sony-a6400-qemu-11.1.3/build/qemu-system-arm`, SHA-256 `e9434e66451d53e908ec6652b9d480e7479c6672dad19d2ebf5ac7fd9cb9fadb`. `test_qemu_nfc_rfdet_idle.py` + `test_qemu_audio_pcm_wp.py` 7/7 OK.
  - Mod `artifacts/tests/qemu-cp16/FilmPost_ilce6400_8257_auto.mod`, `37,268 B`, SHA-256 `e0b8d481382c6a8648ace44b28f3f8eb6d563869c5c97edbfb978c8de5398c25`, flags `0x2C`. `mods/film_sims/film_post_mod/build_macos.sh --target ilce_6400_8257 --auto-on` rebuilds the **identical** bytes (same SHA-256) from the current sources, so the diagnostic `#ifdef`s of E9271-E9273 leave the default build unchanged.
  - Env (all QM-4 runs): `NFC_RFDET_IDLE=1 QM4_SETTLE=32|32|34 QM4_POLLS=45 QM4_POLL_S=2.0 QM4_READY_MODE=none`; driver `artifacts/tests/qemu-cp29/filmpost_size_2c.py --mode mod --arm C --norandmaps --mod <auto mod>`, interpreter `/tmp/qm4-venv/bin/python`.
- **Source / receipts (git-ignored `artifacts/tests/qemu-nfc-unblock-2026-11-30/`):**
  - `qm4-auto/` (serial log only: the driver was cancelled after the Oops), `qm4-auto-2/` and `qm4-auto-3/` (`receipt.json`, `readiness.json`, `polls.json`, `film_post_poll_*.log`, `run1/serial.log`, `export_before/`, `export_after/`); `movie-2d/` (`receipt.json`, `run/serial.log`, `export_movie/`); `build-macos/`, `build-macos-plain/`, `build-macos-qemu/`, `unicorn-8257/unicorn.log`.
  - Stock control: `artifacts/tests/qemu-cp37/s3/`; the `cp37` matrix `d1`/`s1`/`s2` (no new JPEG) are preserved failed receipts of the release-ignored mode below.
- **Method:**
  1. Apply upstream `515d7a5b` + `0c70dea6` to the overlay, `setup-qemu.sh`, `ninja qemu-system-arm`, run the two qtests.
  2. Run the QM-4 driver three times in sequence with `NFC_RFDET_IDLE=1`; one QEMU at a time so icount timing is not perturbed.
  3. Read `film_post.log` through the serial shell each 2 s poll, export the SD tree after the run, decode with Pillow and compare with the stock control.
  4. Run the 2d flow once with the same env; verify the exported tree and MP4 boxes.
- **Observation:**
  - `qm4-auto` (settle 32): `Internal error: Oops: 80000017 [#1] PREEMPT SMP` in `UTIMER3` (pid 87), `LR free_cb+0x29c/0x4d8 [osal_uipc]`, PC `0x0`, at **guest 20.65 s** (before dispatch). This is the intermittent `osal_uipc free_cb` class of E0789/E9262, not the NFC BUG. The driver then looped on the monitor prompt; the run was cancelled by hand.
  - `qm4-auto-2` (settle 32): no kernel fault, serial timestamps to **57.76 s**, `fp_on cfg=0000` only (no `fp_ws_enter`, no `fp_jpg`), shutter at `17.616011 s`, exported tree had no new JPEG (`found 0`): the release-ignored / no-dispatch mode already recorded in E9273/E9274, unchanged by the NFC option.
  - `qm4-auto-3` (settle 34): as in Claim 2-3.
  - Unicorn (`/tmp/uc-venv`) `--target ilce_6400_8257` on the macOS-built `FilmPost_ilce6400_8257.mod` (SHA-256 `cca86ce5495198210c12db83218d16e4a5dabfbc8ac78ebc89ad5d5ee0034483`, the E9255 build): `ALL UNICORN CHECKS PASSED (peak_mmap=524288 B)`; `TestUpdaterLibmprPrologues` 4/4.
- **Assumptions / failures kept:**
  - The `NFC_RFDET_IDLE` model sets only the idle level of one input pin; no NFC chip or SIO link exists, as upstream states.
  - The capture source is the QEMU synthetic-bar model, not a sensor; the default `cfg=0000` applies Halation 35 mm and grain, so the pixel delta is a pipeline-ran signal, not a Fujifilm look and not a colorimetric result.
  - Which quality try (92 / 78 / 65) produced the result is not logged by the shipped build; `ms=0xA60E` (42.5 s) is longer than one measured ~20.8 s pass (E9273), consistent with more than one pass but not proof of it.
  - No fresh-restart reopen (`--verify-reopen`) was run, so playback of the re-encoded file is not shown.
- **Conclusion and its limits:**
  - This record credits upstream only for the NFC idle level (`515d7a5b`) and the PCM write pointer (`0c70dea6`); the FilmPost pipeline is this chain's own work (E9255-E9275).
  - One success in three attempts, one `UTIMER3` Oops and one no-dispatch run: reliability is not shown. The Oops class and the 50 % no-dispatch mode remain open.
  - Nothing here touches a camera, USB or an SD card; nothing was written inside `emulators/qemu-a6400/data/`.
- **Next experiment:**
  1. Repeat `qm4-auto-3` at n >= 6 on the same build to get a dispatch / completion rate, and add `--verify-reopen` to the next successful run.
  2. Log the quality try in a diagnostic build to explain the 42.5 s.
  3. Run the Live Picker with the loader in the same boot (BM-7.2) now that the guest survives past 60 s.
