# ILCE-7C FW 2.03 fast dev workflow

Use this workflow when developing, flashing, or testing Mod Loader v2 (`mlv2`) and
SMOD v2 mods on a physical `ILCE-7C` FW 2.03 (`a7c_203`).

## 1. Validate Offline Before Touching the Camera

1. Run the target-specific Unicorn harness (~1-2 s) before staging any `.mod` on hardware:
   - `MenuTouchFull`: `python mods/menu_touch_full/test_mtf_v2_unicorn.py <build_dir>`
   - `FilmSimulations` / `FilmPost`: `python mods/film_sims/live_picker/test_mod_v2_unicorn.py` and `python mods/film_sims/film_post_mod/test_mod_v2_unicorn.py`
   - `mlv2` core/guard: `python tools/native_camera/mlv2/test_mlv2_unicorn.py <build_dir>`
2. For UI/loader flow changes, verify in QEMU (`RECIPE=ilce_7c` with `savevm` snapshots via `warm.py`) before physical testing.

## 2. Avoid full 630 KiB transfers for single-mod changes

- The nine-mod `MLV2.TAR` totaled 645,120 bytes in 20 chunks of up to 32 KiB. The original estimate was about 44 s plus a power cycle.
- [E0846](evidence/0846-ilce-7c-203-live-mlv2-mtf-and-mods.md) records one rejected 93,416-byte `FilmSimulations.mod` transfer (`0x1000001c`) and successful 32 KiB chunks. The exact packet limit remains unknown.
- For RAM-only Senser sessions, build a **slim `MLV2.TAR`** containing only `guard + mlv2.req + core.bin` plus the 1 mod under test (~80-100 KiB, ~3 chunks), and wait 5 s quietly after `usb_ready` before `auth.stop()` to avoid the `guard` thread-count race (`E0846`).

## 3. Hot-Reload Single `.mod` Files Without Power-Cycling

When `mlv2` is already running and `tools/camera_debugger.py` (`feature 0x23`) is active:

```powershell
python -m tools.research.reload_mod --mod <path/to/ModName.mod>
```

- `reload_mod.py` automatically resolves the live `im.elf` PID via `/proc/*/comm` (`162` on `a7c_203`, `149` on `a6400`; pass `--pid <N>` only to override).
- Open or nudge `MENU` on the camera so the Sony UI thread processes `/tmp_bt/mlv2/reload`, cleanly switches the old copy `OFF`, loads the new `.mod`, and writes `reload_ok <base>` to `/tmp_bt/mlv2/reload.result` -- no power cycle, no `mlv2` reinstall, no `im.elf` freeze.

## 4. Native USB Debugger (`feature 0x23`) Status on `ilce_7c_203`

- Offline ELF normalization (`usb_debugger_compat.py`) proved `ilce_7c_203` `usb_extcmd.ko` (`14,796 B`, normalized SHA-256 `1083cadd...`) and `libusbcmd.so` (`15,996 B`, `23b94deb...`) match verified `zv_e10` (`zve10_usb_debugd.elf` + `usb_debug_launcher.so`).
- `ilce_7c_203` stays `qualification="reference"` / `bootstrap_mode="sd_boot_only"` until live-verified on physical hardware; once verified, prefer normal MSC (`054C:0D29`) + `camera_debugger.py` over Senser (`054C:0336`) to eliminate `auth.stop()` USB teardown (`E0084`).

## 5. Hardware Reset Prevention Checklist

- **Never** stage `SubmenuTest.mod` on a physical camera (its dummy `0x33000100` hook target crashes `im.elf`, `E0846`).
- Toggle active mods `OFF` in `MENU -> Mods` (especially `MovieNR`, `Cine422`, `WiFiSync`) before powering off so the camera shuts down cleanly without needing a battery pull.
