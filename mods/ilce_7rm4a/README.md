# Sony ILCE-7RM4A FW 1.13 (`39103_07.2026013101`): ILCE-6400 mods

The 1.13 `viewUnified2.so` carries the ILCE-6400 menu code (E0828), so these ILCE-6400 `SMOD v2`
mods build for `--target ilce_7rm4a`. They load under Mod Loader v2 target `ilce_7rm4a`
([E0828](../../docs/evidence/0828-ilce-7rm4a-one-switch-recipe-and-mod-loader-v2.md)). The site
list, checks and QEMU runs are in
[E0829](../../docs/evidence/0829-ilce-7rm4a-ilce-6400-mods-port-in-qemu.md).

**Mostly emulator/Unicorn only. `ModsTabLook` (E0903) and `FilmSimulations` + `MenuTouchFull` ([E0904](../../docs/evidence/0904-ilce-7rm4a-113-filmsimulations-on-hardware.md)) now run on a physical ILCE-7RM4A; the rest have not run on hardware yet.** No packages are
committed here: build them from the sources (commands below).

| Mod | Build | Size (B) | SHA-256 (prefix) | What QEMU showed |
| :--- | :--- | ---: | :--- | :--- |
| `ModsTabLook` | `bash mods/mods_tab_look/build_mtl_v2_wsl.sh OUT --target ilce_7rm4a` | 1,996 | `827984d4…` | MODS tab artwork instead of the ★; **proven on hardware (E0903)** |
| `MenuTouchFull` | `bash mods/menu_touch_full/build_mtf_v2_wsl.sh OUT --target ilce_7rm4a` | 3,688 | `e7157718…` | Tab, row, popup option, outside-tap close, page swipe (needs Sony's `Touch Operation` On) |
| `RearLcd60fps` | `bash mods/rear_lcd_60fps/build_v2_wsl.sh OUT --target ilce_7rm4a` | 768 | `71a4616d…` | Hook and live apply ON/OFF; the `0x01071489` override never fired in the emulator |
| `DcvSoft` | the ILCE-6400 package [`mods/ilce_6400_8257/DcvSoft.mod`](../ilce_6400_8257/DcvSoft.mod) | 2,344 | `481713ef…` | Three halved tables bind-mounted on `/usr/sabin` (the 1.13 tables are byte-identical) |

These were ported from the 1.13 images
([E0893](../../docs/evidence/0893-ilce-7rm4a-113-avcam-libobj-libmpr-mod-ports.md)). Each passes its Unicorn
check, and each switched ON and OFF under Mod Loader v2 in QEMU (`sony-a7rm4a`) with its own status
line reporting success and the stock values restored on OFF:

| Mod | Build | Size (B) | SHA-256 (prefix) | Limits |
| :--- | :--- | ---: | :--- | :--- |
| `SLog3Ext` | `bash mods/slog3_ext/build_wsl.sh OUT -DTARGET_ILCE7RM4A_113=1` | 1,652 | `ea8aeaa2…` | |
| `BitrateBoost` | `bash mods/bitrate_boost/build_wsl.sh OUT -DTARGET_ILCE7RM4A_113=1` | 4,816 | `75a4dee1…` | |
| `Arrivederci` | `bash mods/arri_isp/arrivederci/build_v3_wsl.sh OUT --from-v5-mod --target ilce_7rm4a` | 1,744 | `1a3fb963…` | gamma only (no sabin, no RefAdr) |
| `MovieNR` | `bash mods/movie_nr/build_wsl.sh OUT -DTARGET_ILCE7RM4A_113=1` | 4,640 | `e7e489d1…` | |
| `Cine422` | `bash mods/cine422/build_wsl.sh OUT --target ilce_7rm4a` | 7,024 | `965f3d1f…` | 4K only; no 1080p bypass |
| `FilmPost` | `bash mods/film_sims/film_post_mod/build_wsl.sh OUT --target ilce_7rm4a` | 43,724 | `551252c6…` | QEMU: processed the JPEG of one shutter press |
| `SilentShutterUnlock` | `bash mods/silent_shutter_unlock/build_v2_wsl.sh OUT --target ilce_7rm4a` | 1,308 | `45475d83…` | no DefInh: PP / Picture Effect items may stay greyed; no blocked pair tried in QEMU |
| `ModsUI` | `bash mods/mods_ui/build_v2_wsl.sh OUT --target ilce_7rm4a` | 28,868 | `3c323704…` | in QEMU it once overlaid Sony's rows on first entry and once stayed active after the menu closed (E0893 §7) |

Sizes and hashes are from GCC 14.2; other compilers give other hashes.

Check the 1.13 sites against your own copy of the firmware (it is never committed):

```bash
ILCE7RM4A_LIB_DIR=<1.13 /usr/lib> python -m unittest tests.test_mods_ilce7rm4a_ports tests.test_mlv2_ilce7rm4a_layout \
    tests.test_silent_shutter_unlock_ilce7rm4a
F=<extracted firmware.tar_unpacked>
ILCE7RM4A_AVCAM=$F/0700_part_image/dev/nflasha3_unpacked/av-cam.bin \
ILCE7RM4A_BK4=$F/0110_backup/SYSASTRA-DSLR/MGA/CX88900_ALLLANG.bin \
ILCE7RM4A_SABIN=$F/0700_part_image/dev/nflasha15_unpacked/sabin \
    python -m unittest tests.test_ilce7rm4a_avcam_mods
```

## FilmSimulations

Target key `a7rm4a_113`
([E0894](../../docs/evidence/0894-ilce-7rm4a-113-filmsimulations-target-profile.md)). Pack it with ISP Studio:

**Proven on hardware (E0904):** all 13 looks selectable in live view on a physical ILCE-7RM4A 1.13 (Touch Operation On, with `MenuTouchFull`).

```bash
cd apps/isp-studio
cargo run -p bionz-cli -- live-mod --targets a7rm4a_113 -o OUT/FilmSimulations.mod ../../mods/film_sims/presets
FILMSIM_7RM4A_MOD=OUT/FilmSimulations.mod python ../../mods/film_sims/live_picker/test_mod_v2_unicorn.py \
    TestShippedFullFrameFilmSimulations
```

The picker is armed by touch, so it needs `MenuTouchFull` and Sony's `Touch Operation` On. In QEMU,
picking Acros by touch changed the PP Off tables and, in PP8, slot 7, record 31 and both CC buffers.
OFF restored every table. Tap the badge slightly above the bottom edge. The movie (PP8) matrix is B-table slot 7 on this
body, not B8; the profile points `color_b8_pa` at slot 7.

## Installing on a camera (volatile RAM route)

These mods load under Mod Loader v2. The first-write transport on 1.13 is the Senser/Jiritsu
`SET_FILE2` → `dlopen` route ([E0895](../../docs/evidence/0895-ilce-7rm4a-113-jiritsu-set-file2-first-install-route-candidate.md),
[E0897](../../docs/evidence/0897-ilce-7rm4a-113-jiritsu-command-code-map.md),
[E0898](../../docs/evidence/0898-ilce-7rm4a-113-jiritsu-mode-gate-and-service-auth.md)), driving the
SD-card volatile route validated in QEMU ([E0896](../../docs/evidence/0896-ilce-7rm4a-113-volatile-ram-route-in-qemu.md),
[E0899](../../docs/evidence/0899-ilce-7rm4a-113-card-route-run-installer-and-qemu-revalidation.md)).
The step-by-step host procedure — prerequisites, the fail-closed `--probe`, `--run`, and how to
revert — is the [volatile install runbook](../../docs/ILCE_7RM4A_VOLATILE_INSTALL_RUNBOOK.md).

**`ModsTabLook` (E0903) and `FilmSimulations` + `MenuTouchFull` (E0904) have now run on a physical 7RM4A over the USB-chunk route (E0902); the other mods have not run on hardware yet.** The install itself is RAM-only and a power cycle reverts it;
the service-mode entry it needs is the one hardware-only, brick-adjacent step — run `--probe` first.

## What to send back from a camera

For each mod:
- whether ON and OFF worked;
- for `RearLcd60fps`, `/tmp_bt/mods/rear_lcd_60fps.log` with Display Quality High (`hits` and `ovr` above 0 mean the override ran);
- for `MenuTouchFull`, which gestures worked;
- for `ModsUI`, whether the menu draws and `/tmp_bt/mods/modsui.log` (`maps_ok`);
- for `FilmSimulations`, `/tmp_bt/mods/film_sim_live.log` after picking a look with PP Off and with PP8;
- for `SilentShutterUnlock`, which menu items stay greyed with Silent Shooting ON;
- for the movie mods, a short clip per setting and the bitrate `mediainfo` reports.

Use the [physical test report](../../.github/ISSUE_TEMPLATE/physical-test-report.yml).
