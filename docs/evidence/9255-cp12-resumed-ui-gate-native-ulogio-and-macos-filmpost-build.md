# E9255 — CP-12 resumed: the native a6400 `ulogio.bin` is the right input, the macOS toolchain builds `FilmPost_ilce6400_8257.mod`, and the event-hub capture still needs a per-configuration push VA

- **ID:** E9255
- **Date:** 2026-11-29
- **Claim:**
  1. **E9254 was wrong about which `ulogio.bin` is needed.** The native a6400 configuration already ships in this checkout as [`artifacts/tests/ulogio-a6400-wbi.bin`](../../artifacts/tests/ulogio-a6400-wbi.bin) (`3,772 B`, SHA-256 `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44`, header `LGNM181H_Dslr-Diadem`; E0043/E0678). Staged as `/setting/ulogio.bin` it loads `osal_ulogio.ko` and boots the live-view path on the packaged 8.2.5.7 machine (E0785/E0786/E0789), so no ZV-E10 file is required. The earlier search missed it because it matched the literal filename `ulogio.bin` and the ZV-E10 digest `5def1fa8…`, and because no map claim named the native file; `qemu-a6400` claim **C975** now links it.
  2. **The macOS clang@22/lld@22 route builds the 8.2.5.7 FilmPost mod.** With `-mno-movt`, `-fpie`, the `$d:`-safe packer and the same pack arguments as `build_wsl.sh`, the build produces `FilmPost_ilce6400_8257.mod` (`37,268 B`, SHA-256 `cca86ce5…4483`) and the Unicorn suite passes for `--target ilce_6400_8257`, including the RLC1 resume-literal assertion.
  3. **The event-hub capture is still open, with a clarified gate.** With the native `ulogio.bin` and the E0785 media environment the hub's host side is up (`ulogiod` loads, `[AIF-LV]` frames and `[VPH]` `ch51` with `en144=0x1000233`), but six MENU keys and the power lever produced **0** push hits at the probed address and **0** flush hits. The fixed libObj base in this configuration is **`0x057DC000`** (stable across two boots), not the minimal configuration's `0x055D4000`, so the probe at `0x0601C598` was not verified against the guest image in the same boot; no event id or ordering claim is made.
- Correction: the required `ulogio.bin` is the native `artifacts/tests/ulogio-a6400-wbi.bin` (`3,772 B`, `a7b1aa19…0a44`); the ZV-E10 copy is unnecessary and E9254 is superseded.

- **Status:** Corrections applied and verified; Phase C complete; BM-2.2 still open on the push-VA verification. No camera, USB or SD access; nothing written inside `emulators/qemu-a6400/data/`.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - ZV-E10 v2.03 updater (downloaded this round from `https://support.d-imaging.sony.co.jp/download/NEX/EJc11e9c0d/Update_ZVE10V203.exe?fm=jp`): `firmware/downloads/Update_ZVE10V203.exe`, `376,353,248 B`, SHA-256 `386970919b758b59de849cd954efd31de00e5f9e435056ce99a7c212a4aca584` (= E0477's ZV-E10 row). Its `0800_appli/setting/ulogio.bin` is `3,796 B`, SHA-256 `5def1fa8…b7e` — a different, unnecessary file; kept as a receipted download.
  - Media-gate boot environment (E0785 recipe): `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin`, `SUBMICRO_FRAMES=submicro-frames-powered.bin` (`7dfdd07a…`), `SUBMICRO_LENS_POWER=1`, `EMOUNT_LENS=none`, `LIVEVIEW_SOURCE=bars`, `STILL_CAPTURE=1`, `ZMA1_STARTUP/JPEG_FILL/JPEG_DECODE=1`, `MOVIE_CODEC_HLE=1`, `PERIPHERALS=1`, `CLKRST_MODEL=1`, `WORK_DMA=1`, `DDRB_CONTROL=1`, `DFS_CONTROL=1`, `P2S_CH1=1`, `PL330_DMA=1`, `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`, `HDMI_PLUGGED=0`, `AUDIO_IO=1`, `REAR_CONTROLS=1`, `EXTRA=norandmaps`, plus QMP and the plugin probes `push:0x0601C598`/`hot:0x635DEB36`/`flush:0x638FFBFC|0x639004F4|0x638FF564`.
  - Toolchain: Homebrew `clang 22.1.8` (`/opt/homebrew/opt/llvm@22/bin`), `ld.lld` from `/opt/homebrew/opt/lld@22/bin/ld.lld` (the `llvm@22` keg has no `ld.lld`), sysroot-free `--target=thumbv7-linux-gnueabi`.
- **Source (new/changed):**
  - `docs/evidence/9222-…` — correction block added; superseded headline.
  - `docs/map/sources/qemu-a6400.toml` — claim **C975** added (native `ulogio-a6400-wbi.bin`, E0785/E0786/E0789); map rebuilt.
  - `BM_BLOCKERS_TODO.md` — blockers 1–3 marked resolved/decided with the native file, macOS route and D1+D3 decision (`MASTER_PLAN.md` is **not** in this checkout).
  - `mods/film_sims/film_post_mod/fp_jpeg.h` — `FP_NO_LOOP_DIST` now `#if defined(__GNUC__) && !defined(__clang__)` (clang defines `__GNUC__` but rejects the GCC-only attribute under `-Werror`).
  - `mods/film_sims/film_post_mod/film_post_mod.c` — `blend_overlay_u8` marked `unused` (clang `-Wunused-function`; the function is currently unreferenced).
  - [build_filmpost_macos.sh](../../artifacts/tests/qemu-cp12/build_filmpost_macos.sh) — new staged build script (clang + ld.lld + the `build_wsl.sh` checks and pack arguments).
  - Receipts (git-ignored `artifacts/tests/qemu-cp12/`): `payload/` (cab + `FirmwareData_ZVE10V203.dat`), `payload/extract/` (ZV-E10 tree), `ulogio.bin` (ZV-E10 copy), `gate/`, `gate2/`, `gate3/`, `verify/`, `filmpost-macos/`; logs `unpack.log`, `cab.log`, `fwtool.log`, `fwtool2.log`.
- **Method:**
  1. Verify the native file (size, SHA-256, header) and read E0785/E0786 for the proven media recipe.
  2. Boot the media recipe with the native `ulogio.bin`, the fixed-address probes and the serial shell; read `0x04353570`, the libObj base, and probe counts; then six MENU keys (`send-key`) and `qom-set /machine power-off=true` with a 120 s hold.
  3. Build `FilmPost_ilce6400_8257.mod` with clang/lld and run `test_mod_v2_unicorn.py --target ilce_6400_8257`.
  4. (ZV-E10 path, kept for the record) `7zz` → cabinet → `sony_updater_payload.py` → `fwtool.py unpack` with `pyyaml`/`pycryptodome` added to the scratch venv `/tmp/uc-venv`.
- **Observation:**
  - Gate boots (`gate/`, `gate2/`, `gate3/`): `ulogiod init failed` **absent**, `[AIF-LV]` frames present, `[VPH] ch51 base=0x14fbc000 … en144=0x1000233`, `hot` 522–539→2887, `push` **0**, `flush` **0**; `libObj_pid 143`, `base 0x057dc000` in both `gate2` and `gate3`; `0x04353570` read `0x0300` (t=20 s) and `0x0302` (t=45 s). The README calls `0x04353570` the **module-3 report**, so E0665's module-1 `0x0118` marker is a different word; this boot's gate is `ulogiod` loaded + live view on.
  - BM-2.2 slice (`gate3/events.txt`): `menu 1..6` → `hot 607…2483`, `push 0`; `pre-off push=0`, `power lever OFF`, `post-off push=0 flush=0`. Trace `1,?` bytes (2,017,803 B) with no `push` row.
  - Push-VA verification attempt (`verify/`): the shell found a transient pid `92` that had exited before `grep /proc/92/maps` ran, so no prologue read was captured; `verify/summary.json` records the race (`base null`).
  - Build: `FilmPost_ilce6400_8257.mod` `37,268 B`, SHA-256 `cca86ce5495198210c12db83218d16e4a5dabfbc8ac78ebc89ad5d5ee0034483`; ELF `film_post.elf` `9c262ef4…7251`; RLC1 relocation at `0x61bc` = `0x079dfe29` (the EncodeStill resume literal). Unicorn suite output: five PASS lines and `[ilce_6400_8257] ALL UNICORN CHECKS PASSED (peak_mmap=524288 B, 19 log records emitted)`.
  - ZV-E10 extraction: `Update_ZVE10V203.exe` → `sony_updater_payload.py` (PackMan cabinet) → `7zz x` → `FirmwareData_ZVE10V203.dat` → `fwtool.py unpack` (needs `pyyaml`, `pycryptodome`) → `…/0800_appli/setting/ulogio.bin` `3,796 B` SHA-256 `5def1fa8…b7e`.
- **Conclusion and its limits:**
  - The `ulogio` gate is resolved by an in-repo file; E9254's external-input conclusion is superseded.
  - The macOS route replaces WSL for this mod; the two source adaptations are compiler-guard only and keep GCC parity.
  - BM-2.2 remains unanswered: the probe address was derived for the minimal configuration (`0x055D4000`) and the media configuration places libObj at `0x057DC000`, so `0x0601C598` is unverified there; a zero at an unverified address is not evidence about the hub.
  - `MASTER_PLAN.md` §4.2 is not in this checkout; the D1+D3 decision is taken from the user's statement.
- **Next experiment:**
  1. Re-run the media boot with the shell-only probe (`members.py` method) and read 12 bytes at `base+0x842598` for the media configuration; if it differs, derive the offset per configuration (the maps' segment file offset is in the same read) and relaunch with that VA.
  2. With a verified push VA, repeat the MENU/power-off slice; if the hub still never fires under `send-key`, drive the same MENU through the vph touch path (`rear_panel.py`) that E0785/E0786 used, and capture pushes there.
  3. cc_out capture (E9249/E9252 plan) only after a push hit proves the hub runs; then BM-3.5's movie variant and emission.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
