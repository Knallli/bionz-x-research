# E0903: ILCE-7RM4A 1.13 — ModsTabLook is the first ported mod to run on a physical camera

- **Date:** 2026-12-11
- **Status:** [D] physical hardware. **First ported ILCE-6400 mod proven on a real ILCE-7RM4A (FW
  1.13).** Installed volatile over the USB-chunk route (E0902); the Mods tab shows the MODS artwork
  instead of the ★, and toggling the mod OFF restores the ★. Camera binaries stay out of the repo
  (E0829).
- **Builds on:** [E0902](0902-ilce-7rm4a-113-usb-chunk-route-physical-install-ok.md) (the USB-chunk
  volatile install proven on this body), [E0829](0829-ilce-7rm4a-ilce-6400-mods-port-in-qemu.md) /
  [E0893](0893-ilce-7rm4a-113-avcam-libobj-libmpr-mod-ports.md) (the mod ports, until now QEMU/Unicorn
  only), [E0522] (ModsTabLook / the `ModsTabLook` SMOD v2 hook).

Tags: [D] dynamic, physical camera (ILCE-7RM4A, FW 1.13). Single body, operator Dominik Strebel.

## 1. Result

`ModsTabLook` (`mods/ilce_7rm4a/README.md`) was built, packed alone into `MLV2.TAR`, installed over the
USB-chunk route, and **runs on the physical camera**: the Mods tab draws the MODS artwork in place of
the sixth-tab ★ (the mod is `--auto-on`), and switching it OFF in the Mods tab reverts the tab to the
★. This is exactly the ON/stock behaviour E0829 recorded in QEMU (`sony-a7rm4a`), now confirmed on
hardware. RAM-only; a power cycle reverts everything.

Until this run, **every** 7RM4A mod port (E0829/E0893: ModsTabLook, MenuTouchFull, RearLcd60fps,
DcvSoft, SLog3Ext, BitrateBoost, Arrivederci, MovieNR, Cine422, FilmPost, SilentShutterUnlock, ModsUI,
FilmSimulations) was emulator/Unicorn-validated only. ModsTabLook is the first to execute on real
silicon, which also exercises the SMOD v2 apply path (the `libObj.so` alcor index-lookup hook,
`MODS_TAB_LOOK`) on this body.

## 2. Build + package (ubuntu:latest container, gcc-arm-linux-gnueabi 14.2)

```
bash mods/mods_tab_look/build_mtl_v2_wsl.sh OUT/mtl --target ilce_7rm4a
python3 -m tools.research.package_mlv2_sd --build OUT --target ilce_7rm4a --mod OUT/mtl/ModsTabLook.mod
```

- `ModsTabLook.mod` SHA-256 `827984d4ed3f203662166a10d17c4079d77351669cde243d9497997bdbc78c2c`
  (1,996 B) — **byte-identical to the QEMU-validated build** in `mods/ilce_7rm4a/README.md`. The icon
  is embedded in the mod (`mods_tab_look_trampoline.S` `.incbin mods_tab_icon.rle`), so no separate
  `ModsTabIcon.rle` member is needed on this route.
- `MLV2.TAR` SHA-256 `8dac0b2f5e535f3daf61a5dd2dad47242a88b6cef447e61b15f3bd0a51c01fb5` (716,800 B, 45
  chunks). Members: `guard`, `mlv2.req`, `core.bin`, `ModsTabLook.mod` (no demo mods).
- reader-free USB `libJit.so` SHA-256
  `c198aa70e7bb159b5f672bee38b0ebee774df44e75dfacf28ea96a7258eab999` (17,152 B).

## 3. Packaging note

`package_mlv2_sd.py`'s `ilce_7rm4a` branch still bundles only the three hookless demo mods by default
(`HelloA7M3/Action/Options`) — the comment there ("No released mods for this body yet") predates this
run. A real mod is packed with `--mod <file>` (which replaces the default bundle). Now that ModsTabLook
is hardware-proven, wiring the real `mods/ilce_7rm4a` ports into the default `ilce_7rm4a` bundle is a
reasonable follow-up.

## 4. Scope / non-claims

- One mod, one body, one run. The other ports remain QEMU/Unicorn-only until each is run on hardware.
- As on the successful bare install (E0902 §5), `--poll-receipt` returns `null` on success because the
  guard freezes `im.elf` during the hook install; the on-camera Mods tab artwork is the success signal.
- Revert is a battery pull (RAM-only). No `/setting` or flash change.
