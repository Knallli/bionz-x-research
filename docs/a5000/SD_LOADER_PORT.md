# ILCE-5000 (CXD90014): SD-card mod loading, auto-boot and Mod Manager — survey and port plan

Status: **survey + build** (2026-12-12). Working, emulator-verified a5000 code now exists for two of
the three: the SD mod **loader** ([`mods/a5000/mods_loader`](../../mods/a5000/mods_loader/README.md) —
discovers, applies and shows mods as toggle rows on the stock Application tab) and SD **auto-boot**
([`mods/a5000/sd_boot`](../../mods/a5000/sd_boot/README.md)), on top of the RAM-only menu rows in
[`mods/a5000/mods_menu`](../../mods/a5000/mods_menu/README.md). This note records what Mod Loader v2,
SD auto-boot and the Mod Manager do for the `CXD90045` bodies, the emulator facts gathered for the
a5000, what each a5000 part now does, and what remains (Mod Manager). A first real feature mod —
enabling the Wireless tab's grayed "View on TV" item — is implemented and emulator-verified. All
a5000 work is emulator only; nothing has been run on a camera.

Labels: **[E]** emulator, **[S]** static analysis, **[I]** inference. Body: none (emulator only).

## How the repository does each today (all `CXD90045`)

- **Mod Loader v2** (`tools/native_camera/mlv2/`): a shim in the zero tail of `libtestcmd.so`, a
  position-independent core from `/tmp_bt/mlv2/core.bin`, a guard that installs with `im.elf`
  threads frozen (`mlv2_guard.c`), and per-target `*_layout.py` files. Mods are `SMOD v2` files
  (`mlv2.h`) read from `mods/` on the card. The menu build appends a fake **7th "Mods" tab** and is
  written around the `CXD90045` menu (`core.c` `core_before_set_root`, which accepts only a 6- or
  7-child root; `PAS_MenuListTab`, the 7th-tab rectangle tables). There is no `CXD90014` layout.
- **SD auto-boot** (`sd_boot*.sh`, `sd_boot_hook.c`, `card_read.c`): a hook added to
  `/etc/ld.so.preload` over a `CXD90045` service mode (Jiritsu USB) spawns a worker that reads
  `MLV2.TAR` from the card by parsing FAT/exFAT off the raw block device (major 250). Evidence
  (E0681) is QEMU plus offline only.
- **Mod Manager** (`tools/mod_manager_gui.py`, `src/a6400/mod_manager/`): the supported bodies are
  hard-coded in `SUPPORTED_CATALOG_TARGETS`, `TARGET_MLV2_LAYOUTS`, `SUPPORTED_MLV2_TARGETS`,
  `USB_DEBUGGER_TARGETS` and the UI option list. Every transport is a `CXD90045` one (native USB
  debugger, Senser, Jiritsu); there is no telnet/adb transport.

The a6000 (`CXD90014`) uses none of the three; it has only the RAM-only `mm_install.py` menu rows.
The a5000 is in the same position.

## Emulator facts for the a5000 card path

Gathered in the `sony-a5000` QEMU machine with an SD image attached (`A5K_SD`, FAT), firmware 1.10:

- [E] The card is a **FUSE mount at `/android/mnt/sdcard`** (`FuFsys … fuse.FuFsys rw` in
  `/proc/mounts`), owned by `im.elf`, not a Linux VFS `vfat` mount. It is **read-write**: creating
  `MODS/` and writing then reading a file back works. This matches the a5000 RE note
  `storage/0001` (libInfraFuFsys bridges the engine Fsys to `/android/mnt/sdcard`).
- [E] The raw card block devices exist too: `/dev/mmca` (250:10) and `/dev/mmca1` (250:11), as in
  the a5000 RE note `boot/0017`.
- [E] `im.elf` links **glibc 2.11.2** with `libdl` and `libpthread` already mapped — so a preload
  `.so` can use `dlopen`/`pthread` rather than being limited to raw syscalls.
- [E] `string_korean.uxc` is a read-only private mapping inside `im.elf` (the menu rows relabel
  unreferenced strings there).
- [E] `/setting/mode` exists and is empty (no `dmode`, no `env.txt`); `/setting` is writable.
- [S] There is no `/tmp_bt` on the a5000; the writable tmpfs seen is `/android` (and `/tmp`).

## What a `CXD90014` (a5000) port of each would need

### 1. Load mods from the card in the MENU (loader)

A loader running inside `im.elf` that scans a card folder for `SMOD v2` mods, builds the menu rows
from that list with the method already proven in `mods/a5000/mods_menu` (rows and extra pages on the
Application tab, not a 7th tab), and applies a mod's hooks when its row is switched ON.

By design the Application tab *is* the mods area — this is why the row/page method from
`mods/a5000/mods_menu` was reused rather than a 7th "Mods" *tile* (as the `CXD90045` Mod Loader adds).
A separate tile would also be a viewUnified2 UI-widget change, not a node-tree edit. **[S]** `cmnViewSettingNodesNumOfRootDefault`
(CautionConfig `0x1913a4`) is 199 — the count of flat root *setting nodes*, not the six top tiles —
and `cmnViewSettingNodesRootDefault` (`0x191088`, 796 bytes) is relocated pointers (zero in the file),
so the tile grid is drawn by the UI layer (the `CXD90045` port needs `PAS_MenuListTab` and 7th-tab
rectangle tables), and a new tile needs an icon bitmap asset plus grid-geometry RE. Splicing rows onto
the stock Application tab reaches the same rows with none of that, which is why it is the chosen form.

- Reuse: the `SMOD v2` format (`mlv2.h`) and the row/option/page encoding in `mm_install.py`.
- New for the a5000: read the folder through the FUSE mount at `/android/mnt/sdcard` (the engine
  Fsys owns the card; a worker thread inside `im.elf` is the natural place), rather than the
  `CXD90045` `/tmp_bt` + raw-FAT path. The `core.c` 7th-tab build does not apply.

**Partly implemented**: [`mods/a5000/mods_loader`](../../mods/a5000/mods_loader/README.md) builds a
preload `.so` that, loaded into `im.elf` by the autostart, scans `/android/mnt/sdcard/MODS` and
`/setting/a5k/mods` and **discovers and validates SMOD v2 mods** (header check, logged). Verified end
to end in the emulator: with a hook-free test mod in `/setting/a5k/mods`, a cold boot logged
`discovered … A5KTest.mod` / `code_size 216` with `im.elf` and the MENU UI healthy (receipt
[`docs/evidence/external-a5000-mods/README.md`](../evidence/external-a5000-mods/README.md) §6).

**Menu rows for the discovered mods work** (opt-in via `/setting/a5k/mods/MENU_ROWS`): the deferred
worker builds a toggle row for each discovered mod on the **Application tab of Sony's own MENU**,
labelled with the mod's name, and applies the mod when the row is switched **On**. This is an
in-process port of [`mods/a5000/mods_menu`](../../mods/a5000/mods_menu/README.md) (`mm_install.py`):
the row value handlers live in the loader `.so`, so the five `CmnViewProcessDataMgr` vtable slots
point straight at them (no code cave), and the row/option/page `CmnViewSettingNode`s are built in one
anonymous mapping and spliced onto the live Application tab; library offsets are resolved from
`/proc/self/maps`. Verified end to end in the emulator — two mods (`Blackout`, `FreeCapture`) appeared
as named rows under "Application List"/"Introduction" with the stock On/Off options; switching one On
logged `menu_on …/FreeCapture.mod` and `testmod-on-in-im.elf` (the mod's `on(2)` ran inside `im.elf`),
the row's value flipped On, and the whole MENU/UI stayed healthy (receipt
[`docs/evidence/external-a5000-mods/README.md`](../evidence/external-a5000-mods/README.md) §7).

**Auto-apply also works** (opt-in via `/setting/a5k/mods/APPLY_WORKER`, no menu rows): the worker maps
each auto-on mod RWX, verifies its FNV-1a and runs its `on(2)`. Verified in the emulator (receipt §6).
Two fixes were needed for both paths: a per-CPU `ml_cacheflush` instead of `ml_flush_all`'s affinity
juggling (hangs off the main thread), and PIC mod code (`-fpie`, so the mod runs at the loader's mmap
base). The constructor-time apply path stays off (too early; it wedges `im.elf`).

Switching a row **Off** runs the mod's `off(2)`, restores every hook's original bytes and unmaps the
code; switching On again re-applies. The full On/Off/On cycle was verified in the emulator with a
hook-free mod (receipt §7).

**Hooks are ASLR-aware now.** The a5000 loads libraries at a different base every boot
(`viewUnified2.so` observed at `0x1410e000`, `0x137c2000`, `0x1426b000`), so a fixed absolute
`target_addr` — the model inherited from the fixed-address `CXD90045` bodies — cannot work. The loader
reads `SmodV2Hook.pad[0]` as a library selector (0 = absolute, 1 = viewUnified2, 2 = CautionConfig;
documented in `mlv2.h`, `pad[0] = 0` keeps CXD90045 behaviour byte-for-byte) and, when non-zero,
resolves the library's runtime base from `/proc/self/maps` (`resolve_bases`) and patches
`base + target_addr`. Verified in the emulator with a **no-op hook** (`tmpl == orig_bytes`, 4 bytes)
into a live `viewUnified2` function (`PAS_BtnImageTp::cast`, `vu+0x2c7d44`): toggling the row On
logged `menu_on` + `testmod-on-in-im.elf` — i.e. the relocated address matched the original bytes and
the hook applied (a wrong relocation would have failed the `orig_bytes` compare and logged
`menu_on_fail`); Off reverted it; `im.elf` stayed healthy (receipt §8).

Still open — **real feature mods**: the relocation + apply/revert engine is proven, but each feature
still needs its own reverse-engineered hook site and a non-identical patch (the verified hook is a
no-op). The libraries are richly symboled (`viewUnified2.so` exports 1406 functions, 2766 dynsyms;
`CautionConfig.so` 10344), so finding sites is tractable; choosing a feature, writing its patch and
verifying the effect in the emulator is per-feature work. The `RLC1`/`SMNU`/`TGT1`/`EXC1` trailers are
also not yet handled by the a5000 loader.

An attempt to auto-pick a clean *byte-patch* feature site found the a5000 menu logic is not built from
small per-item gates. **[S]** Scanning the `viewUnified2`/`CautionConfig` exported symbols for a trivial
constant-return accessor (`movs r0,#imm; bx lr`) that could be inline-patched returned none. **[S]**
Decompiling the menu value/gray accessor with Ghidra (`FUN_00193670`, 6642 bytes, the function the
`CmnViewProcessDataMgr` vtable slots at `0x19442b`/`0x1943d3`/`0x1944ef` point into) shows it is one
large `switch(prop_id)` that reads each setting with `BackupManager::Bkup_Read(key, &out)` — i.e. menu
state lives in backup storage behind a shared dispatcher, not in standalone per-feature gates.

Rather than byte-patch that dispatcher, feature mods reuse the vtable interception the menu loader
already installs. A feature mod's `on(reason, api)` receives a small API; `api->force_value(id, v)` and
`api->force_ungray(id)` register overrides that the loader's own `getValue`/`isGray`/`isInvalid`
handlers apply to a *stock* ProcId, and that are dropped when the row is switched Off. No mid-function
detour, so no wedge risk.

**[E] First feature mod, verified.** `mods/a5000/mods_loader/feature_mod.c` enables the Wireless tab's
"View on TV" item, which the firmware grays out with no connection present (ProcId `0xAF`, taken from
`cmnViewSettingPropertyListViewOnTvRoot` in `CautionConfig` — the id-`0xD` triple; its id-`0x0` label
resid is the string "TV에서 보기"). With the mod Off the item is gray ("this function is currently
unavailable" on select); switching its row On logged `feature-on-viewontv-ungray` + `menu_on` and the
Wireless tab then showed "View on TV" selectable (white) while the two sibling items the mod does not
target ("Send to Smartphone", "Send to Computer") stayed gray; Off logged `feature-off` + `menu_off`
and dropped the override. `im.elf` healthy throughout (receipt §9).

Further feature mods that need a *non-identical byte patch* (not just a stock-item override) would
detour such a dispatcher, intercepting one `case`/`prop_id` and tail-calling the original (the SMOD v2
jump-template + `orig_bytes` trampoline supports this), with the effect confirmed in the emulator —
which, being card- and sensor-less, cannot exercise every feature. That remains per-feature RE.

### 2. Start at power-on (sdboot)

The a5000 RE (`boot/0003` of Oein/a5000-cfw) shows `/sbin/init` reads `/setting/env.txt` and honours
`LD_PRELOAD` only when `/setting/mode/dmode` exists, and the preload is inherited into `im.elf`.
Both files live on `/setting` (rw FAT, NAND-backed, reboot-recoverable), so a hook `.so` placed there
and named in `env.txt`, with `dmode` present, is the entry point — the a5000 equivalent of the
`CXD90045` `/etc/ld.so.preload` route.

**This part is implemented**: [`mods/a5000/sd_boot/install_autostart.py`](../../mods/a5000/sd_boot/README.md)
installs and removes exactly that autostart plumbing (it writes only `/setting/env.txt`,
`/setting/mode/dmode` and copies a caller-supplied `.so` under `/setting`; it carries no payload of
its own and writes no firmware byte). Its config builders are covered hermetically by
`tests/test_a5000_sd_boot.py`, and the tool was **verified end to end in the emulator** with a benign
marker `.so`: after `install` and a cold reboot of the same NAND, the marker's constructor had run
inside `im.elf` (`/setting/a5k/boot_marker.txt` written) and `marker.so` was mapped in
`/proc/<im.elf>/maps`; `--remove` cleared both files (receipt
[`docs/evidence/external-a5000-mods/README.md`](../evidence/external-a5000-mods/README.md) §5). This
is the same `env.txt` + `dmode` mechanism the a5000 project documents (`boot/0003`, 2026-12-08).

What is still open is the **payload** this autostart would load: the in-`im.elf` mod loader of
step (1). Writing `/setting` is a NAND change, so on a real camera this route is governed by the
prism-loader repo's hardware-verification and recovery rule, not this one.

### 3. Mod Manager

The a5000 must **not** be added to the `CXD90045` target lists, for two grounded reasons:

- **It would be a forbidden compatibility claim.** `docs/ADDING_A_BIONZX_CAMERA.md` forbids a profile
  that "claims execution or compatibility for a body that has never been run". Every body in
  `SUPPORTED_MLV2_TARGETS` (`src/a6400/mod_manager/tools_bundle.py`, `catalog.py`) has a real,
  reverse-engineered `TARGET_MLV2_LAYOUTS` entry with its own hook addresses (`ilce_6400a`:
  `set_root 0x134F58A4`; `ilce_6100`: `0x15B92C0C`; etc., in `camera_service.py`). A body not in
  `TARGET_MLV2_LAYOUTS` **silently falls back to `ilce_6400`'s `CXD90045` addresses**
  (`camera_service.py` `resolve_bases`, `.get(target_id, TARGET_MLV2_LAYOUTS["ilce_6400"])`), which are
  wrong for the a5000 (`CXD90014`, different libraries) — so registering without a real a5000 layout is
  both false and broken.
- **It is architecturally the wrong model.** The Mod Manager drives the Mod Loader v2 **core** (the
  `set_root` menu hook, the 7th-tab `core.c`) over `CXD90045` USB transports (native debugger, Senser,
  Jiritsu). The a5000 uses none of these: its loader is the SD-boot autostart + `mods_loader` preload
  built here, which splices rows onto the stock Application tab in-process (no 7th tab, no `set_root`
  hook) and reads mods from `/setting`/the FUSE card mount, not a USB transport. The a5000's
  "Mod Manager equivalent" already exists as that loader; it does not belong in the `CXD90045` lists.

An honest a5000 entry in the manager would need a real a5000 `TARGET_MLV2_LAYOUTS` (the hook-site RE
above), an a5000 transport, and a run on hardware — none of which exist.

This is the repository's written policy, not a judgement call. `docs/ADDING_A_BIONZX_CAMERA.md`'s
"What we will not merge" list names, verbatim, "A profile that claims execution or compatibility for a
body that has never been run", and the same document records that the a5000 is **emulator-only** and is
deliberately kept **out of `DEFAULT_REGISTRY`**, in `CXD90014_REGISTRY`. Putting the a5000 into the
Mod Manager's user-facing supported lists would present it to users as a camera they can run mods on,
which is exactly that claim — all a5000 work here is emulator-only, nothing has run on hardware.

The one Mod Manager path that is *mechanism*-compatible with the a5000 is SD-card staging
(`sd_sync.py`): it copies `*.mod` files to `<card>/mods/` (target-agnostic) and separately exports the
`CXD90045`-only `MLV2.TAR` SD-boot image. The file copy would land mods where an a5000 card loader can
read them, but staging files is not the same as a *supported target*: it still needs a verified a5000
catalog and a hardware run before the manager may advertise the a5000, so no `SUPPORTED_*` entry is
added. The a5000's actual mod manager is the on-camera Application-tab menu built here.

## Not claimed

(1) **SD mod loading and the Mods-menu rows are built and verified in the emulator**
(`mods/a5000/mods_loader`, receipt §§6–7); (2) SD auto-boot is built and verified
(`mods/a5000/sd_boot`, receipt §5). Real hooked feature mods and (3) Mod Manager registration are not
done, for the grounded reasons above. Nothing has been run on a real camera.
