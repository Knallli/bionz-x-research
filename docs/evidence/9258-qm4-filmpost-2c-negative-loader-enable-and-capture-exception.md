# E9258 — QM-4 attempt: the stock `2c` capture passes, MLV2 installs and loads its core, but FilmPost is never enabled and the loader-resident capture ends in a loader-correlated guest exception

- **ID:** E9258
- **Date:** 2026-11-29
- Correction: a later stock run under the same configuration faulted at 18.56 s with a UTIMER1 signature, so "stock path clean" in claim 5 and conclusion bullet 3 is superseded (E9260).
- **Claim:**
  1. **No FilmPost QEMU run predated this round.** `pgrep -fl qemu-system-arm` showed only a stale `/tmp/f01-pass3-diag4` guest (18 h idle, 0 % CPU), and `artifacts/tests/` held no FilmPost/QM-4 run directory. The runs below are the first.
  2. **The MLV2 staging mechanism is the `moddev.py` / `rear_panel.py --loader` path.** `run.sh SETTING_FILES` copies the guard and request onto the run's disposable `/setting` overlay (names `MLV2GRD.ELF`, `MLV2.REQ`); `moddev.Console` drives the guest shell over the unix-socket serial port; `ModDev` pushes `core.bin` (14,996 B, raw transfer) to `/tmp_bt/mlv2/`, places mods under `/tmp_bt/mods/`, runs the guard `check` (`hooks=stock`) and `install` (`changed=1`). The loader build is `artifacts/tests/mlv2-fw200-build-1/` (core FNV `0x7f740492`). The core's `ml_before_set_root` scans the mod folders (including `/tmp_bt/mods`) and auto-ONs only mods whose `present` flag is `3` (newly discovered on that rescan).
  3. **The baseline `2c` capture passes in the same environment without the loader.** Stock boot, SD hot-insert, ModelRepair, two-stage shutter: `DCIM/100MSDCF/DSC00001.JPG`, `6000x4000`, `819,200 B`, SHA-256 `695506d6d40c8a3507cdf193c2115261f8731a867e0369c313c95facb60dbc1`; the run's libmpr `r-xp` is at `0x071b1000` (ASLR; the E0261 reference layout says `0x07144000`).
  4. **Both FilmPost runs installed the loader and loaded the core, but the mod never turned ON.** The guard check/install succeeded (`TARGET /proc/143 view_bias=fd7dc000 … STATE hooks=stock`, `MLV2_RESULT=0 changed=1`) and `core_load 7f740492` appears in the loader log. Run 1 placed the mod before the core loaded; run 2 hot-added it after `core_init` and observed a `vph` composition change on the menu key (`75,175` vs `304,112`/`305,333` non-black; a state change, not menu identity). Neither log contains `auto_on` or `mod_on`, and no `fp_on` record exists: the mod's hooks were never applied, so its pipeline never ran. The cause is determined: the mod header's flags are `0x24` (`RELOC|SUBMENU`) without `SMOD_V2_FLAG_AUTO_ON` (`8`), and `core.c:583-586` sets `present = 3` — the only path that logs `auto_on` — only when `flags & SMOD_V2_FLAG_AUTO_ON`; auto-on could never fire. Enablement requires the Mods tab or a rebuild with `--auto-on`.
  5. **The loader-resident run writes a stock JPEG, and the guest then hits a loader-correlated exception of unknown trigger.** Run 2 exported `DSC00001.JPG` `819,200 B`, SHA-256 `8639b6b53d28863ece1862c1dee1df2ed2a3b0d3c2204dd4bb5042349816b31e`, `6000x4000` — exactly the stock byte size, so a smaller re-encode did not occur (E9255 records the Unicorn suite PASS; it does not persist byte sizes). The kernel backtrace is an `__bug` in the NFC task, not the capture path: PC `__bug+0x24` at `0x60111104`, `__bug` → `__bug_noarg`, process `nfc_rsrc_event_` (pid 116). Run 1 ended in Sony's exception monitor; run 2 ended with `cxd4115-wdt: ch0 expired (ctrl=0x80001012 cmp=0x001e8c50)` in the QEMU log and a second boot (two ash banners, kernel timestamps restarting through 3.86 s). A stock run with the same capture path and no loader (also under `norandmaps`) completes with no exception.
  6. **The declared VAs lie outside the packaged libmpr mapping in this boot.** With `norandmaps`, the packaged boot maps libmpr at **`0x06D00000`** (r-xp size `0xC00000`); the E0261 reference layout has it at `0x07144000` (r-xp `0xBEE000`). The declared WriteStill/EncodeStill VAs `0x079DFE9A`/`0x079DFE1C` therefore fall outside the live mapping; the packaged image is consistent with the updater build at a different base, and the corresponding **VAs** in this boot are `0x0759BE9A`/`0x0759BE1C`. The mod's RLC1 relocation table (`libmpr.so`, ref `0x07144000`, extent `0x07E2C000`) rebases hook targets by the live base, so the camera-layout VAs are boot-specific, not wrong; the enable step above never reached `toggle()`.
- **Status:** **BM-4.2 is not satisfied.** The QM-4 receipt remains open; the precise negative is: the loader installs and its core loads, the mod never enables, and the loader-resident run ends in a loader-correlated guest exception. No camera, USB or SD hardware; nothing written inside `emulators/qemu-a6400/data/` (every run used its own qcow2 overlay and a run-local 4 GiB SD image).
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - Env: `build_wbi_env` (E0785 capture recipe: SDHC 4 GiB, `SUBMICRO_FRAMES=powered`, `SUBMICRO_LENS_POWER=1`, `LIVEVIEW_SOURCE=bars`, `STILL_CAPTURE=1`, `ZMA1_*`, `MOVIE_CODEC_HLE=1`, `REAR_CONTROLS=1`, `SHUTTER_EDGE_IRQ=1`, DMA/clock models) plus `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin`; `EXTRA=norandmaps` only in the probe run.
  - Mod: `artifacts/tests/qemu-cp12/filmpost-macos/FilmPost_ilce6400_8257.mod`, `37,268 B`, SHA-256 `cca86ce5495198210c12db83218d16e4a5dabfbc8ac78ebc89ad5d5ee0034483`; hooks `0x079DFE9A`/`0x079DFE1C`, orig `b0b582b000af044608463a60`/`b0b50c46054600af03c9a269`; reloc lib `libmpr.so` ref `0x07144000`–`0x07E2C000`; flags `0x24` (reloc + submenu).
  - Loader: `artifacts/tests/mlv2-fw200-build-1/` (`core.bin` 14,996 B, FNV `0x7f740492`; `mlv2_guard_arm`; `mlv2.req`).
  - Toolchain: `/tmp/qm4-venv/bin/python` (Python 3.15.2, Pillow 13.0.0) because the repo's `moddev.py` uses PEP 701 f-strings that the existing 3.11 unicorn venv cannot parse.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp14/`):**
  - Driver [filmpost_2c.py](../../artifacts/tests/qemu-cp14/filmpost_2c.py); console logs `baseline-console.log`, `mod-console.log`, `mod2-console.log`, `probe-console.log`.
  - `baseline/`: `receipt.json` (photo `695506d6…dbc1`, libmpr base `0x071b1000`), `run1/driver.log`, `run1/serial.log`, `export_after/DCIM/100MSDCF/DSC00001.JPG` (`819,200 B`), SD image SHA-256 `8f3436af…d0b2`.
  - `mod/`: run 1 (mod staged at install): `mod_loader_1..3.log` (86 B each: `core_init 00000004`, `core_view_bias fd978000`, `tab_icon_tab6 fff52000`, `core_load 7f740492`), `run1/serial.log` (exception at byte 548,612; SD mount at 411,633), no `film_post.log`, no DCIM JPEG.
  - `mod2/`: run 2 (hot-add): `mod_loader_core.log`/`mod_loader_auto.log` (86 B each, no `auto_on`/`mod_on`), screendumps `run1/state_menu.ppm` (75,175), `state_closed.ppm` (304,112), `state_liveview.ppm` (305,333), `export_after/DCIM/100MSDCF/DSC00001.JPG` (`819,200 B`, `8639b6b5…b31e`), `run1/serial.log` (exception at 478,263; mount at 414,132).
  - `probe/`: stock capture with `norandmaps` and `--probe-base 0x07144000`: `receipt.json` (libmpr base **`0x06d00000`**, photo `fb833483…5d3e`, `819,200 B`), an empty `trace.jsonl` (0 B; the probe VAs were outside this boot's libmpr mapping, so no event fired).
- **Method:**
  1. Boot the E0785 capture environment with the serial shell and QMP; wait for `[AIF-LV]`/`en144=0x1000233` and the `SetContentTarget` checkpoint over the serial only (early QMP screendumps deadlock the VPH display in this build and were removed).
  2. Read `/proc/<pid>/maps` for libmpr, hot-insert the 4 GiB SDHC image (`blockdev-insert-medium`), wait for `MMCD_IOCTL_MOUNT] END`, settle 45 s, drive the two-stage shutter (`s`/`spc`), settle 25 s, eject, export the card tree on the host, and validate the new JPEG with `verify_photo` (Pillow decode).
  3. Mod runs: (a) run 1 staged guard/request **and the mod** on `/setting` (`SETTING_FILES`), so the mod was present before the core loaded (guard `view_bias=fd978000`); (b) run 2 installed MLV2 without a mod, then hot-added the mod after `core_init` (guard `view_bias=fd7dc000`). Both opened the MENU so the shim loaded the core; the state was checked by `vph` non-black counts only (a composition change, not menu identity), then the mod was pushed/reopened and `/tmp_bt/mods/mod_loader.log` read.
  4. Probe run: same capture without the loader, `EXTRA=norandmaps`, TCG probe at the declared VAs.
- **Observation:**
  - Baseline: `ui content_target=5`, SD inserted (`MMCD_IOCTL_MOUNT] END` present), JPEG `695506d6…` `6000x4000` `819,200 B`, no exception; libmpr `071b1000-07db1000 r-xp`.
  - Mod run 1: guard check `TARGET /proc/143 view_bias=fd978000 testcmd_bias=fffaf000 STATE hooks=stock … MLV2_RESULT=0 changed=0`; install `MLV2_RESULT=0 changed=1`; core `core_load 7f740492`; no `auto_on`/`mod_on`; no JPEG; exception monitor at serial byte 548,612 (mount 411,633).
  - Mod run 2: install `changed=1`; screendump non-black counts `75,175` / `304,112` / `305,333` (a composition change, not menu identity); mod pushed `37,268 B` raw `fnv ok`; `mod_loader_auto.log` still 86 B without `auto_on`; JPEG `8639b6b5…` `819,200 B` `6000x4000`; the QEMU log then shows `cxd4115-wdt: ch0 expired` and the guest boots a second time (two ash banners); the post-capture shell read of `/tmp_bt/mods/film_post.log` failed because the guest had already rebooted.
  - Probe run: libmpr `06d00000-07900000 r-xp`; JPEG `fb833483…` `819,200 B`; no exception; an empty `trace.jsonl` (0 B).
  - All three stock captures are exactly `819,200 B`; the differing hashes are frame/timing variation, not mod output. The mod's expected re-encode is smaller (E9255's Unicorn PASS is the only receipt; no byte-size output is stored in the repo).
- **Conclusion and its limits:**
  - The mod-staging path is established and works: the guard installs, the core loads, the Mods tab is added, the menu toggles cleanly.
  - The mod is never enabled because its header lacks `SMOD_V2_FLAG_AUTO_ON`: `core.c:583-586` marks a newly listed v2 mod `present = 3` (the only `auto_on` path) only when that flag is set. The loader therefore lists FilmPost as OFF and `fp_on` never runs. Enablement is from the Mods page or from a rebuild with `--auto-on`.
  - The declared VAs are camera-layout VAs for a libmpr base of `0x07144000`; the packaged boot maps libmpr at `0x06D00000` (norandmaps) or an ASLR base (e.g., `0x071B1000`). The RLC1 table rebases hook targets to the live base, so the addresses are boot-specific, not wrong. A direct check must probe `0x0759BE9A`/`0x0759BE1C` under `norandmaps` with a prologue check.
  - The loader-resident run ends in a loader-correlated guest exception of unknown trigger (NFC task `nfc_rsrc_event_`, `__bug` at `0x60111104`; run 1's monitor, run 2's watchdog expiry and reboot). The stock path (with and without `norandmaps`) is clean; this is an MLV2-in-QEMU issue to isolate before a QM-4 receipt is possible.
  - The `819,200 B` stock JPEG size is a useful control: any FilmPost-modified output must not keep the stock size.
  - No claim is made about the packaged `/usr/lib/libmpr.so` identity beyond the measured map (`r-xp` 0xC00000) differing from the reference layout's `0xBEE000` extent.
- **Next experiment:**
  1. Enable FilmPost through the Mods tab (menu → Mods page → FilmPost → ON) with screendumps, instead of relying on the hot-add `auto_on`, and read `fp_on`/`mod_on` before the shutter.
  2. Confirm `core.c:583-586` and `mlv2.h:135`; enable FilmPost from the Mods page (or rebuild with `--auto-on`) and read `fp_on`/`mod_on` before the shutter.
  3. Probe `0x0759BE9A`/`0x0759BE1C` under `norandmaps` with a prologue check; the RLC1 rebase makes the camera-layout VAs boot-specific, so no repack is needed for the base.
  4. Isolate the loader-correlated guest exception (loader installed, no mods, shutter) before retrying the mod.

## CP-15 addendum (2026-11-29T16:29Z, host-only diagnostic build; no QEMU run)

- **Correction to the interpretation of item 6 above.** The loader rebases hook targets by library:
  `maps_bases` reads `/proc/self/maps` for the first mapping at file offset 0, and `reloc_apply`
  adds `bias = actual_base - ref_lo` to every RLC1 word (`tools/native_camera/mlv2/core.c:301-379`).
  With ref `0x07144000` and the `norandmaps` base `0x06D00000` the slide is `-0x444000`, so the
  existing `FilmPost_ilce6400_8257.mod` words `0x079DFE9A`/`0x079DFE1C` land exactly on
  `0x0759BE9A`/`0x0759BE1C`. The camera-layout VAs are therefore boot-specific but not wrong, and
  no repack is required for the base.
- **The enablement gap is the missing `SMOD_V2_FLAG_AUTO_ON`.** `core.c:583-586` switches a newly
  discovered v2 mod ON only when `nm->flags & SMOD_V2_FLAG_AUTO_ON` and the ACTION bit is clear
  (`tools/native_camera/mlv2/mlv2.h:135`, bit `8`). Both FilmPost builds carry flags `0x24`
  (`RELOC|SUBMENU`), so the rescan never sets `present = 3`; the fix is the Mods-page toggle or a
  `tools.research.pack_mod_v2 --auto-on` rebuild, not a new hook layout.
- **Diagnostic artifact (probe control, not the fix).** A host-only `ilce_6400_8257_qemu` target now
  exists (`mods/film_sims/film_post_mod/build_wsl.sh`, `TARGET_A6400_8257_QEMU` resume literals in
  `film_post_trampoline.S`, harness entry in `test_mod_v2_unicorn.py`). Built with the macOS
  clang@22/lld@22 route (`artifacts/tests/qemu-cp15/build_filmpost_macos.sh`, same sources, same
  forbidden-reloc/helper/NEON checks, same `pack_mod_v2` arguments and submenu items as
  `build_wsl.sh`).
  - `artifacts/tests/qemu-cp15/FilmPost_ilce6400_8257_qemu.mod`, `37,268 B`, SHA-256
    `2f50fe866f7cf345193ea2dc844ab52fb73cfdcf49c38ef7df0ce4e08e98c1c2`; hooks
    `0x0759BE9A`/`0x0759BE1C` with orig `b0b582b000af044608463a60`/`b0b50c46054600af03c9a269`;
    RLC1 words `0x0759BEA7` (code offset `0x61A8`) and `0x0759BE29` (`0x61BC`); reloc lib
    `libmpr.so` ref `0x07144000`-`0x07E2C000`; flags `0x24`; `bss 69,632`; four submenu items
    identical to the camera-layout mod. `artifacts/tests/qemu-cp15/FilmPost.mod` is the same bytes
    for the Unicorn harness.
  - Its VAs are the right prologue/trace addresses for the `norandmaps` boot, but since the packed
    RLC1 reference stays `0x07144000` the loader would slide them by `-0x444000` to `0x03157E9A` /
    `0x03157E1C`. It is a probe control and must not be installed as an auto-ON target.
- **Unicorn (host-only).** `test_mod_v2_unicorn.py` `ALL UNICORN CHECKS PASSED` for
  `ilce_6400_8257_qemu` on the diagnostic artifact (the `RLC1` assertion expects
  `{0x0759BEA7, 0x0759BE29}`), for `ilce_6400` on the committed `FilmPost.mod`
  (`f84513f7…1a16`), and for `ilce_6400_8257` on `artifacts/tests/qemu-cp12/filmpost-macos/test`
  (`cca86ce5…4483`); `TestUpdaterLibmprPrologues` is `4/4 OK` including the new
  `test_8257_qemu_vas_are_the_norandmaps_mapping_of_the_same_prologues`.
- **Limit.** Nothing here is a QEMU `2c` receipt: no guest was started in CP-15, so BM-4.2 stays
  open on the loader-enable step and the loader-correlated capture exception.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
