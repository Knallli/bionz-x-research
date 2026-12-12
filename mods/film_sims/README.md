# Fujifilm Film Simulations & FilmPost (Flagship)

| | |
| :--- | :--- |
| **Status** | **Verified on camera (device tested, Flagship):** `ILCE-6400` 2.00 (`8.2.5.7`, Mod Loader v2 — `FilmSimulations.mod` 13 looks + `KEY_POWER_OFF` H01 auto-restore + `FilmPost.mod` Follow-mode single-shot / RAW+JPEG burst / detach in [E0822](../../docs/evidence/0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md), Movie `PP8` 13 looks in [E0823](../../docs/evidence/0823-a6400-8257-physical-hardware-movie-film-sims.md)). **Emulator only:** `ILCE-6400` 2.00 (`8.2.6.0`, Unicorn + packaged QEMU Follow-mode IPC [E9316](../../docs/evidence/9316-m4-filmsims-round4-hardening-and-qemu-follow-ipc.md)), `ILCE-6400A` 1.01 (`FilmPost_ilce6400a.mod`), `ILCE-7C` 2.03 (`mods/ilce_7c_203/FilmSimulations.mod`, Unicorn [E0833](../../docs/evidence/0833-a7c-203-and-a7m3-404-filmsim-filmpost-and-video-mod-ports.md), [E0840](../../docs/evidence/0840-a7c-203-a7m3-404-lvm2-filmsim-and-movienr-packages.md)), `ILCE-7M3` 4.04 (`mods/ilce_7m3/FilmSimulations.mod`, Unicorn [E0833](../../docs/evidence/0833-a7c-203-and-a7m3-404-filmsim-filmpost-and-video-mod-ports.md), [E0840](../../docs/evidence/0840-a7c-203-a7m3-404-lvm2-filmsim-and-movienr-packages.md)) |
| **Tested on** | `ILCE-6400` 2.00 (`8.2.5.7`, `oril_id 644d3380`), 2026-12-02 ([E0822](../../docs/evidence/0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md), [E0823](../../docs/evidence/0823-a6400-8257-physical-hardware-movie-film-sims.md)) |
| **Author** | [taylptrsn](https://github.com/taylptrsn) |
| **Known issues** | `FilmSimulations.mod` hooks `EventManager::push` so it cannot be ON alongside another `EventManager::push` mod (`tgl_err 2`); Movie `PP8` recorded MP4 color parity and Movie `PP Off` hardware verification remain open ([E0823](../../docs/evidence/0823-a6400-8257-physical-hardware-movie-film-sims.md)) |
| **Not tested yet** | Physical camera runs on `ILCE-6400` `8.2.6.0`, `ILCE-6400A` 1.01, `ILCE-6100` 1.00, `ILCE-7C` 2.03, and `ILCE-7M3` 4.04; recorded MP4 parity in Movie `PP8` on `ILCE-6400` `8.2.5.7` |
| **How to revert** | Toggle OFF in `MENU → Mods`, or power off (RAM-only; automatically restores stock Photo `COLOR_A0_PA` and Movie tables on `OFF` and `KEY_POWER_OFF`, hazard H01) |
| **What to send back** | Camera model/firmware, `/tmp_bt/mods/film_sim_live.log` (and `film_post.log`), and paired Stock vs Look `.ARW`/`.JPG` captures via a [physical test report](../../.github/ISSUE_TEMPLATE/physical-test-report.yml) |

---

## Overview

**Fujifilm Film Simulations** (`FilmSimulations.mod`) and its companion **FilmPost** (`FilmPost.mod`) bring calibrated, reversible in-camera film looks, grain, halation, Color Chrome, and clarity to Sony BIONZ X cameras through Mod Loader v2.

- **13 built-in film looks:** `Acros`, `Astia`, `Classic Chrome`, `Classic Neg`, `Eterna Bleach Bypass`, `ETERNA`, `Gold 200`, `Nostalgic Neg`, `Portra 400`, `Pro Negative`, `Reala Ace`, `Velvia`, and `Vision3 800T` (plus `Stock`).
- **Unified Photo & Movie Live View ribbon (`FilmSimulations.mod`):**
  - Starts collapsed as a HUD-safe simulation badge (`FS` / `P8`) when toggled ON in `MENU → Mods`, with zero ISP writes until a look is picked.
  - Automatically detects `PP Off` (Stills & Movie Standard), `PP8` (Movie S-Log3 / S-Gamut3.Cine with live `COLOR_B8` + `cc_out` double-buffer updates), or other Picture Profiles (`PP BYPASS`).
  - Keeps independent Stills vs `PP8` look memory, gates Still-only `[Grain]` / `[Hal]` chips in `PP8`, and restores both pipelines on `OFF` or `KEY_POWER_OFF` (H01).
  - Publishes `/tmp_bt/mods/fuji_recipe_state.bin` so `FilmPost.mod` follows the active look automatically.
- **In-camera JPEG post-processing (`FilmPost.mod`):**
  - Hooks JPEG encode to apply configurable film grain, halation, Color Chrome, clarity, and toning.
  - Defaults to **Follow FilmSim** mode with zero-cost bypass whenever `FilmSimulations.mod` is on `Stock` or OFF, and supports `Follow FilmSim | Manual | Off` via its `MENU → Mods` submenu.
- **Customizable offline:** Build, inspect, and export custom `.bzlook` presets and `.mod` packages in [BIONZ Look Lab](../../docs/BIONZ_LOOK_LAB.md).

## Supported Targets

| Target | Build | Status |
| :--- | :--- | :--- |
| `ILCE-6400` 2.00 (`8.2.5.7`) | `mods/film_sims/FilmSimulations.mod` · `mods/film_sims/film_post_mod/FilmPost.mod` | **Verified on camera (device tested)** ([E0822](../../docs/evidence/0822-a6400-8257-physical-hardware-filmsims-and-mlv2-post-menu-fix.md), [E0823](../../docs/evidence/0823-a6400-8257-physical-hardware-movie-film-sims.md)) |
| `ILCE-6400` 2.00 (`8.2.6.0`) | `mods/film_sims/FilmSimulations.mod` · `mods/film_sims/film_post_mod/FilmPost.mod` | **Emulator only** (Unicorn + QEMU Follow-mode IPC, [E9316](../../docs/evidence/9316-m4-filmsims-round4-hardening-and-qemu-follow-ipc.md)) |
| `ILCE-6400A` 1.01 | `mods/film_sims/film_post_mod/FilmPost_ilce6400a.mod` | **Emulator only** |
| `ILCE-7C` 2.03 | `mods/ilce_7c_203/FilmSimulations.mod` · `mods/film_sims/film_post_mod/FilmPost.mod` | **Emulator only** (Unicorn, [E0833](../../docs/evidence/0833-a7c-203-and-a7m3-404-filmsim-filmpost-and-video-mod-ports.md), [E0840](../../docs/evidence/0840-a7c-203-a7m3-404-lvm2-filmsim-and-movienr-packages.md)) |
| `ILCE-7M3` 4.04 | `mods/ilce_7m3/FilmSimulations.mod` · `mods/film_sims/film_post_mod/FilmPost.mod` | **Emulator only** (Unicorn, [E0833](../../docs/evidence/0833-a7c-203-and-a7m3-404-filmsim-filmpost-and-video-mod-ports.md), [E0840](../../docs/evidence/0840-a7c-203-a7m3-404-lvm2-filmsim-and-movienr-packages.md)) |
| `ILCE-7RM4A` 1.13 | ISP Studio `--targets a7rm4a_113` (with `MenuTouchFull`) | **Verified on camera (device tested):** all 13 looks selectable in live view over the USB-chunk volatile route ([E0904](../../docs/evidence/0904-ilce-7rm4a-113-filmsimulations-on-hardware.md)) |

## Install & Usage

1. Use the [Mod Manager](../../docs/MOD_MANAGER_GUI.md) (`scripts/launch_mod_manager.bat` / `scripts/launch_mod_manager.sh`) or stage `FilmSimulations.mod` and `FilmPost.mod` via Mod Loader v2 (`E:\mods\` or `/tmp_bt/mods/`).
   **Loader requirement:** the shipped universal `FilmSimulations.mod` needs a TGT1-capable Mod Loader v2 core (current Mod Manager builds). After enabling it, `mod_loader.log` should contain an `oril_id` line (`644f1000` = ILCE-6400 8.2.6.0 build, `644d3380` = 8.2.5.7); if that line is absent the loader predates target selection and the mod cannot arm or draw correctly — update the loader. Diagnostics are in `/tmp_bt/mods/film_sim_live.log` (an `oril_mismatch` line there carries the ORIL word actually read from your camera).
2. In `MENU → Mods`, toggle **Fujifilm Film Simulations (Photo & Movie)** **ON** (and optionally **Film Post (Grain, Chrome & Clarity)** **ON**).
3. In Live View, open the collapsed badge (`FS` / `P8`) to cycle looks with the D-pad or touch ribbon; press `ENTER` to lock or `MENU` to disarm.
4. Toggle **OFF** in `MENU → Mods` or power off normally (`KEY_POWER_OFF`) to restore all stock ISP tables cleanly.

## Log error codes

All logs are `tag value` lines (value hex); the template log is prefixed with monotonic milliseconds.
Send back `mod_loader.log` **and** `film_sim_live.log` (plus `film_post.log` for FilmPost issues).

Loader (`/tmp_bt/mods/mod_loader.log`):

| Line | Meaning |
| :--- | :--- |
| `oril_id <b8>` | Running sub-build read from the camera (`644f1000` = ILCE-6400 8.2.6.0, `644d3380` = 8.2.5.7, `64696c80` = ILCE-7M3 4.04, `64588400` = ILCE-7C 2.03) |
| `oril_err 1/2/3` | ORIL read failed: 1 = `/dev/mem` open, 2 = page mmap, 3 = header magic/version mismatch |
| `tgt_nomatch <oril>` | No TGT1 target in the universal `.mod` matches this body (mod marked invalid) |
| `tgt_nolib <i>` | TGT1 hook library `i` is not mapped in this process |
| `tgl_err 2` | Hook target bytes differ — another patch is present (conflicting mod on the same hook) |
| `tgl_err 3` | Mod file could not be opened at load (not fatal; often an SD/rescan timing issue — toggle again) |
| `tgl_err 4/5/6` | 4 = mapping failed, 5 = short read, 6 = code FNV mismatch (corrupt or wrong file) |
| `tgl_err 7` | Hook revert failed while enabling |
| `tgl_err 8/9` | 8 = RLC1 relocation failed, 9 = TGT1 trailer corrupt / word patch failed |
| `mod_fnv <fnv>` | FNV-1a of the just-loaded mod's code (matches the shipped file's header) |

Template (`/tmp_bt/mods/film_sim_live.log`):

| Line | Meaning |
| :--- | :--- |
| `oril_id <b8>` | Arm-time identity actually read from the camera (compare with the payload target) |
| `oril_mismatch <b8>` | Preflight refused to arm. Value is the B8 word read (`644f1000` vs `644d3380` = sub-build mismatch), or a stage sentinel: `fffffffc` no target descriptor, `fffffffd` mmap failed, `ffffffe` `/dev/mem` open failed |
| `oril_skip` | Pre-ORIL skeleton accepted without the check (old build) |
| `tgt <idx:bank>` | Loader-selected universal target index and sensor bank |
| `off_state <packed>` | Snapshot at OFF: pipe \| menu_hidden<<2 \| peek<<3 \| armed<<4 \| target<<8 \| bank<<12 \| (live_view+1)<<16. `live_view+1`: 0 = not live view, 1 = unknown/ViewManager unavailable, 2 = live view |
| `lcc_err <n>` | LCC1 install stage that failed (first failure only; LCC1 then stays disabled this session): 1–3 status/vtable reads, 4 vtable signature mismatch, 5–6 EC_DIR read/mismatch, 7–8 tail-RAM window fill check (8 = window not `0xAAAAAAAA` fill), 9–10 SHM zero/blob write, 11–12 blob readback, 13–14 vtable patch write, 15 descriptor bounds, 16–19 SHM descriptor/originals write, 20 header write, 21–24 SHM readback, 25 bypass write, 26 control write |

## Attribution

- Created and calibrated by **[taylptrsn](https://github.com/taylptrsn)**.
