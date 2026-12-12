# E0904: ILCE-7RM4A 1.13 — FilmSimulations runs on a physical camera (all 13 looks selectable)

- **Date:** 2026-12-11
- **Status:** [D] physical hardware. **FilmSimulations (the live picker) runs on a real ILCE-7RM4A
  (FW 1.13)** over the USB-chunk volatile route: with Sony's Touch Operation On and `MenuTouchFull`
  loaded, the live-view ribbon arms and **all 13 film-simulation looks are selectable**. RAM-only; a
  battery pull reverts. Camera binaries stay out of the repo (E0829).
- **Builds on:** [E0903](0903-ilce-7rm4a-113-modstablook-first-ported-mod-on-hardware.md) (first ported
  mod on hardware), [E0902](0902-ilce-7rm4a-113-usb-chunk-route-physical-install-ok.md) (the USB-chunk
  install), [E0894](0894-ilce-7rm4a-113-filmsimulations-target-profile.md) (the `a7rm4a_113`
  FilmSimulations target profile, until now QEMU-derived), [E0893](0893-ilce-7rm4a-113-avcam-libobj-libmpr-mod-ports.md).

Tags: [D] dynamic, physical camera (ILCE-7RM4A, FW 1.13). Single body, operator Dominik Strebel.

## 1. Result

`FilmSimulations.mod` (ISP Studio, target `a7rm4a_113`, 13 looks, `movie_pp8_embedded`) was packed with
`MenuTouchFull.mod` into `MLV2.TAR`, installed over the USB-chunk route, and **runs on the physical
camera**: with Touch Operation On the live-view film-sim ribbon arms and every look (Acros, Astia,
Classic Chrome, Classic Neg, Eterna, Eterna Bleach Bypass, Gold 200, Nostalgic Neg, Portra 400, Pro
Negative, Reala Ace, Velvia, Vision3 800T) is selectable. This confirms the QEMU-derived `a7rm4a_113`
CC/EC profile (E0894) against real silicon — the camera's ORIL matched the target (no `tgt_nomatch`).

This is the most complex mod in the 7RM4A set and the third ported mod proven on hardware (after

![FilmSimulations live-view ribbon on a physical ILCE-7RM4A 1.13 with Velvia selected (REALA ACE | VELVIA | VISION3 800T), the A:STD/GRN:REC/HAL:REC look/grain/halation badges, PP OFF, 60M RAW FINE, two cards.](0904-filmsim-hardware/filmsimulations-velvia-ilce7rm4a.jpg)

*Rear LCD, EXIF/GPS stripped and cropped to the screen: the live FilmSimulations ribbon with **Velvia** selected, flanked by Reala Ace and Vision3 800T; A:STD/GRN:REC/HAL:REC and A/B badges; PP OFF; 60M RAW FINE on an ILCE-7RM4A with two cards (1483/1454).*
ModsTabLook E0903), and the first that exercises the full chain: the SMOD v2 TGT1 target match in
`core.c`, `MenuTouchFull`'s touch hooks, and the live picker writing the colour tables.

## 2. Build + package

ISP Studio is built on the host (Rust). Its golden fixtures under `artifacts/tests/bionz-golden/`
(gitignored, synthetic — not `av-cam.bin` bytes) are regenerated with
`python apps/lut-converter/tools/export_golden.py` (needs numpy); the `include_str!` of those files is a
compile-time dependency of `bionz-core`.

```
# host (Rust): the live picker, target-specific
cd apps/isp-studio
cargo run -p bionz-cli -- live-mod --targets a7rm4a_113 -o OUT/FilmSimulations.mod ../../mods/film_sims/presets
# container (gcc-arm-linux-gnueabi 14.2): touch + kit, then pack both
bash mods/menu_touch_full/build_mtf_v2_wsl.sh OUT/mtf --target ilce_7rm4a
python3 -m tools.research.package_mlv2_sd --build OUT --target ilce_7rm4a \
    --mod OUT/FilmSimulations.mod --mod OUT/mtf/MenuTouchFull.mod
```

- `FilmSimulations.mod` SHA-256 `70c71e879849dd819c0416e1b68c9def5d6575c0299742971532d993aa14656d`
  (103,144 B, target `a7rm4a_113`).
- `MenuTouchFull.mod` SHA-256 `53781e8b0a07f8e12f8f7e6d905640d7bd5667ac92e6da364e61fc78ba02650f`
  (3,848 B). NB: this differs from the `mods/ilce_7rm4a/README.md` snapshot (3,688 B / `e7157718…`) —
  the mod source has evolved since that table; the current build is what ran here.
- `MLV2.TAR` SHA-256 `be3507e0aa569172eccf55a11876304111b90043135bf6d23059a123deb7c9b5` (829,440 B, 52
  chunks). Members: `guard`, `mlv2.req`, `core.bin`, `FilmSimulations.mod`, `MenuTouchFull.mod`.
- reader-free USB `libJit.so` SHA-256
  `be2305c315cd276c11b167e4b99bd1f72db3dd0b36236ccf6b645befafa395e6` (17,152 B).

## 3. Route fix: FilmSimulations is a colour mod

The card-route launcher (`ram_launch_ilce7rm4a.sh`) already sorts `FilmSimulations.mod` into the
`Color/` subfolder (where `core.bin` keeps at most one colour mod ON), but the USB launcher
(`ram_launch_ilce7m3_usb.sh`, derived from the 7M3) listed only `Arrivederci/FilmSims3D/RecipeLab`. Its
colour-mod case now includes `FilmSimulations.mod`, so the USB route places it in `Color/` as the card
route does.

## 4. Operational note

The first install attempt of this bundle showed the Mods tab with no selectable film sims; a clean
battery pull + fresh reinstall of the **identical** bundle, with Touch Operation On, worked. No
on-camera log was captured on the first attempt, so the first-attempt miss is not pinned down — but a
clean RAM state before `--run` (and Touch Operation On for the touch-armed picker) is the reliable
recipe, consistent with the suspend-to-RAM / stale-`/tmp_bt` behaviour in E0902.

A read-only `--get-file <remote_path>` mode was added to `tools/research/jiritsu_ram_install.py`
(service auth + MOUNT + GET_FILE2, no upload/dlopen) to pull on-camera logs such as
`../../tmp_bt/mods/mod_loader.log` and `film_sim_live.log` after an install. Offline-tested only; not
yet exercised on hardware (the working run arrived before a log pull was needed).

## 5. Scope / non-claims

- One body, one working run. Movie `PP8` recorded-clip colour parity and paired Stock-vs-Look captures
  were not collected; only live-view selectability was confirmed.
- Revert is a battery pull (RAM-only). No `/setting` or flash change.
- `--get-file` is offline-tested only.
