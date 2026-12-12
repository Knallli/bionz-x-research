# Postmortem & Hardening Guide: Mod Loader v2, FilmSimulations, and MenuTouchFull (2026-12-10)

This document catalogs the six archetypes of bugs encountered and fixed during the `ILCE-6400` (`8.2.5.7` / `8.2.6.0`) rollout of Mod Loader v2 (`mlv2-layout-build-6`), `FilmSimulations.mod`, `FilmPost.mod`, and `MenuTouchFull.mod`, along with concrete hardening measures and a reusable audit prompt.

---

## 1. The 6 Error Archetypes

### Archetype 1: Loader / Mod Feature-Contract Skew (Silent Capability Downgrade)
- **Symptom:** Universal `FilmSimulations.mod` toggled `ON` in `MENU -> Mods`, logged `oril_mismatch 00000000` (later `oril_mismatch 644d3380`), and never armed on `8.2.5.7` — or armed with zero hooks and no HUD badge on `8.2.6.0`.
- **Root Cause:** Shipped universal mods used `SMOD_V2_FLAG_TARGETS` (`0x40`, `TGT1` trailer, header `hook_count = 0`), but the published GitHub Release (`mlv2-layout-build-5`, `CTX_VERSION 4`) predated `TGT1`. The old loader ignored the `TGT1` trailer, installed **0 hooks**, and left `target_idx = 0` in BSS.
- **Why it slipped through:** Developers tested with locally built `core.bin` from current source, while Windows/macOS Mod Manager users downloaded the stale `mlv2-layout-build-5` release.
- **Fix Applied:**
  - Added `tgt1_capable` / `excl_capable` / `ctx_v4_migration` capability detection in `src/a6400/mod_manager/tools_bundle.py`.
  - `camera_service.py` checks `TGT1` and `EXC1` capabilities separately. `install_mlv2.py` uses a shared core marker for both. `reload_mod.py` performs that shared check when core bytes are available.
  - Implemented `CTX_VERSION 4 -> 6` live upgrade migration in `tools/native_camera/mlv2/core.c` and published `mlv2-layout-build-6`.

### Archetype 2: Sub-Build / Target Identity Mismatch on Non-Universal Mods
- **Symptom:** `MenuTouchFull.mod` showed `ERR` (`tgl_err 00000002`, no `mod_on`) on a clean cold-booted `ILCE-6400` FW 2.00 (`8.2.5.7`) running `mlv2-layout-build-6`.
- **Root Cause:** `mods/menu_touch_full/MenuTouchFull.mod` (`3,860 B`, `RLC1`-only, no `TGT1`) was compiled for `8.2.6.0` (hooks `0x06309d48` / `0x06309e54`), whereas retail `8.2.5.7` `libObj.so` has those functions `+0x78` higher (`0x06309dc0` / `0x06309ecc`). Both `catalog.py` and the release served the `8.2.6.0` file for `ilce_6400`.
- **Why it slipped through:** `ILCE-6400 FW 2.00` has two distinct sub-builds (`8.2.5.7` retail updater vs `8.2.6.0` factory/CE Linux) with non-uniform symbol deltas (`-0x78`, `-0x70`, `-0x80`, `+0x940`). Single-target `RLC1` mods only rebase by library load address, not intra-library sub-build deltas.
- **Fix Applied:** Built and shipped `mods/ilce_6400_8257/MenuTouchFull.mod`, uploaded `MenuTouchFull_8257.mod` to `mlv2-layout-build-6`, and updated `catalog.py` to prefer `mods/ilce_6400_8257/MenuTouchFull.mod` for `ilce_6400`. *(Long-term: convert `MenuTouchFull.mod` to a `TGT1` universal mod covering both `8.2.6.0` and `8.2.5.7`.)*

### Archetype 3: Over-Broad / Environment-Dependent UI & State Gates
- **Symptom:** `FilmSimulations.mod` armed cleanly on `8.2.6.0` (`oril_id 644f1000`, `live_auto`), yet the `FS` badge never appeared on Live View while an older `c765e2341` build with identical addresses worked on the exact same camera.
- **Root Cause:** `query_live_view_state()` regressed twice:
  1. `9aac9f102` changed `has_live` to `last_live_idx == last_nonnull_idx`, hiding the badge whenever any neutral auxiliary view sat above `view/STLREC`.
  2. `68c28034b` restored `has_live`, but added `view/USBAUTO`, `view/USBMASSSTORAGE`, `view/USBMTP`, and `view/COMMON_DEDICATED_SCREEN_BASE` with immediate `return 0`, hiding the badge whenever a background USB/base view remained in `ViewManager` below `view/STLREC`.
  3. Replacing immediate `return 0` with `last_block_idx = i` briefly allowed `remote_ctrl == 1` to bypass `MENU`/`Playback`/`USBMASSSTORAGE` until `last_block_idx < 0` was added.
- **Why it slipped through:** Dev testing used Wi-Fi hot-push (no USB views in `ViewManager`) and Unicorn tests only exercised `["view/STLREC"]` in isolation.
- **Fix Applied:** Topmost-category-wins (`last_live_idx >= 0 && last_live_idx > last_block_idx`), `remote_ctrl` gated by `last_block_idx < 0`, and Unicorn tests covering both USB-on-top (blocked) and USB-below-live / auxiliary-on-top (allowed).

### Archetype 4: Low-Context / Hardcoded Failure Diagnostics
- **Symptom:** Support logs said only `oril_mismatch 00000000` (hardcoded `0`), with no `bc`, no expected `b8`/`bc`, no `target_idx`, no `mod_fnv` in `mod_loader.log`, and no log line identifying which view blocked Live View.
- **Root Cause:** Early error paths logged constant `0u` and omitted the expected-vs-actual pair and shipped binary identity.
- **Fix Applied:**
  - `oril_mismatch` now logs actual `b8` (or stage sentinel `fffffffe`/`fffffffd`/`fffffffc`), plus `oril_bc`, `oril_want_b8`, `oril_want_bc`, and `oril_tgt`.
  - `core.c` now logs `mod_fnv` alongside `mod_on` so support can immediately verify which `.mod` binary is running.
  - `query_live_view_state()` logs one-shot `vm_blk` (`block_idx<<16 | block_slot<<8 | live_slot`) + `vm_blk_vid` when a non-menu/non-playback block view overrides an active live view.

### Archetype 5: Incomplete Target Porting & Build-Pipeline Drift
- **Symptom:** `8.2.6.0` had zeroed `render_end_va`/`ppf_submit_va`/`pa_to_va_va`/`view_mgr_va`/`id_gen_get_va` in `bionz-preset/src/lib.rs`; single-target `bionz-cli` emit path dropped `LCC1`; `build_wsl.sh` failed on CRLF and missing `companion/`/`card/` dirs; `append_str` broke WSL GCC `-Werror=unused-function` while macOS clang tolerated it.
- **Root Cause:** Multiple build paths (WSL GCC vs macOS clang, single-emit vs universal-emit) and partial target tables without compile-time/CI completeness assertions.
- **Fix Applied:** Ported all 5 verified `8.2.6.0` `libObj.so` offsets, routed single-target `FilmSimulations.mod` builds through the 1-target universal emitter (`TGT1` + `LCC1`), normalized `.sh` line endings to LF, added `mkdir -p`, and removed dead `append_str`.

### Archetype 6: Release / Catalog / Spec Desynchronization
- **Symptom:** `catalog.py`, `tools_bundle.py`, `tools/mod_manager.spec`, `package_mlv2_sd.py`, and GitHub Release assets disagreed on which `.mod` or `core.bin` belonged to which body/sub-build.
- **Fix Applied:** Audited and synchronized `catalog.py`, `tools_bundle.py`, `mod_manager.spec`, and `package_mlv2_sd.py`, and verified live HTTP 200 + SHA-256 downloads for every pinned release asset.

---

## 2. How to Audit & Harden Against Future Regressions

1. **Enforce Fail-Closed Capability Matrix in CI & Mod Manager:**
   - Every `.mod` in `mods/` must be parsed by `smod.py` in CI; assert that every `TGT1` mod has `hook_count == 0`, non-zero hooks/words for every declared target, and valid FNV-1a trailers.
   - Every Mod Manager install/reload path must check `loader_capabilities >= mod_requirements` (`TGT1`, `EXC1`, `RLC1`, `SMNU`) before writing to `/tmp_bt/mods/`.
2. **Eliminate Sub-Build Ambiguity (`8.2.5.7` vs `8.2.6.0`):**
   - Prefer `TGT1` universal `.mod`s for any mod targeting `ILCE-6400 FW 2.00` (including `MenuTouchFull.mod`).
   - For any remaining single-target mod, encode the target ORIL or sub-build in metadata and verify the camera's ORIL before install (never silently serve an `8.2.6.0` binary to an `8.2.5.7` camera).
3. **Test Real-World View/Transport Combinations in Unicorn:**
   - Every HUD/overlay mod must test at least: `[STLREC]`, `[STLREC, AUX]`, `[USBAUTO, STLREC]`, `[USBMTP, STLREC]`, `[COMMON_DEDICATED_SCREEN_BASE, STLREC]`, `[STLREC, GLOBAL_MENU]`, `[STLREC, SINGLEPB]`, `[STLREC, USBMASSSTORAGE]`, and `remote_ctrl=1` + `[STLREC, GLOBAL_MENU]`.
4. **Diagnostic-First Error Logging Standard:**
   - Never log hardcoded `0` on a failure path. Always log `(actual, expected, selector/stage)` on preflight failure and `mod_fnv` on load.
5. **Cross-Toolchain & Release-Pin CI Gate:**
   - Keep `.sh` files LF-only (`.gitattributes`), compile with `-Wall -Wextra -Werror` on GCC in CI, and add a unit test asserting that every `catalog.py` `candidate_paths` entry exists, parses cleanly via `parse_smod`, and matches its declared target's hook addresses.

---

## 3. Reusable Agent Audit Prompt

Copy and paste the prompt below to run a full-repo audit for all 6 archetypes:

```text
Audit this repository (`bionz-x-research`) for all 6 error archetypes documented in
`docs/POSTMORTEM_2026-12-10_MLV2_FILMSIMS_MTF.md`. Do not modify files until you
present a prioritized findings table (P0/P1/P2) with exact file paths, line numbers,
and verification evidence.

Check every item below systematically:

1. Loader / Mod Contract Skew (Archetype 1):
   - Parse every committed `.mod` file under `mods/` using `src/a6400/mod_manager/smod.py`.
   - List each mod's version, flags (`RLC1`, `SMNU`, `TGT1`, `EXC1`, `AUTO_ON`, `ACTION`),
     `hook_count`, `code_size`, `bss_size`, and target count.
   - Verify that every install/reload path (`camera_service.py`, `install_mlv2.py`,
     `reload_mod.py`, `flash_ram_fast.py`, `package_mlv2_sd.py`) checks loader capabilities
     (`tgt1_capable`, `excl_capable`, `reload_capable`, `ctx_v4_migration`) and fails closed
     if the running or pinned `core.bin` lacks a required feature.
   - Verify `MLV2_RELEASE_TAG` and `MLV2_RELEASE_ASSETS` in `tools_bundle.py` match the
     required capabilities for every shipped mod in `catalog.py`.

2. Sub-Build & Target Identity Mismatches (Archetype 2):
   - For every body with multiple sub-builds (especially `ILCE-6400 FW 2.00`: `8.2.5.7` vs
     `8.2.6.0`), inspect every non-`TGT1` `.mod` in `catalog.py` and `mods/`.
   - Check each mod's hook target addresses and `orig_bytes` against the body/sub-build
     profiles in `apps/isp-studio/crates/bionz-target/profiles/` and `tools/fw_profiles/`.
   - Flag any mod that ships an `8.2.6.0`-only binary where `8.2.5.7` is expected (or vice
     versa), or any `TGT1` target entry with zeroed hook/symbol addresses.

3. UI / ViewManager / State Gate Regressions (Archetype 3):
   - Audit every `ViewManager` / `query_live_view_state` / `block_view_ids` / `live_view_ids`
     check across all mods (`mods/film_sims/`, `mods/menu_touch_full/`, etc.).
   - Verify positional/topmost semantics, check that `remote_ctrl` or debug flags cannot
     bypass `MENU`/`Playback`/`USBMASSSTORAGE` blocks, and check whether Unicorn tests cover
     USB-below-live, auxiliary-above-live, and block-above-live stacks.

4. Low-Context Failure Diagnostics (Archetype 4):
   - Grep all C mod sources under `mods/` and `tools/native_camera/mlv2/` for `log_line(`
     and `ml_log(` error paths that log a hardcoded `0` or omit actual-vs-expected values.
   - Flag any preflight or gate failure that cannot be diagnosed from `mod_loader.log` and
     the mod's log alone.

5. Build-Pipeline & Cross-Toolchain Drift (Archetype 5):
   - Check all `build_*.sh` scripts for CRLF line endings, missing `mkdir -p`, or divergent
     compiler flags between `build_wsl.sh` and `build_macos.sh`.
   - Check that every committed `.mod` and `*.json` template asset matches its current C/Rust
     source (no stale prebuilt binaries or dead `-Werror` functions).

6. Release / Catalog / Spec Synchronization (Archetype 6):
   - Cross-check `src/a6400/mod_manager/catalog.py`, `tools/mod_manager.spec`,
     `tools/research/package_mlv2_sd.py`, and `tools/native_camera/mlv2/flash_ram_fast.py`
     so every target's bundled mods, paths, and pinned hashes agree.

Return:
- A P0 / P1 / P2 findings table with exact file:line citations and reproduction/evidence.
- Concrete proposed fixes and the exact unit/Unicorn tests to run for each fix.
```
