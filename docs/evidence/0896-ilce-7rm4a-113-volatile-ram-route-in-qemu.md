# E0896: ILCE-7RM4A 1.13 — the volatile RAM route loads Mod Loader v2 from the SD card into `im.elf` memory in QEMU, with `/setting` and `/etc/ld.so.preload` unchanged, and a cold boot reverts to stock

- **Date:** 2026-12-11
- **Status:** QEMU `sony-a7rm4a` run receipts and offline checks only. **No camera. No service mode
  (Senser/Jiritsu), no USB device and no real internal storage were involved.** Every guest write
  went to a disposable qcow2 overlay of the packaged eMMC image or to guest RAM.
- **Emulator:** QEMU 11.1.3 + the `sony-a6400` overlay (machine `sony-a7rm4a`), `RECIPE=ilce_7rm4a`,
  packaged boot inputs from `tools.research.qemu_packaged_inputs --body ilce_7rm4a` (manifest
  `body = ilce_7rm4a`), guest kernel `3.0.27_nl-rt106+`. Firmware and packaged inputs are never
  committed.
- **Motive:** [E0828](0828-ilce-7rm4a-one-switch-recipe-and-mod-loader-v2.md) §5 named the one open
  blocker for real-body use: the persistent install writes the loader once to `/setting` and
  `/etc/ld.so.preload`, and a bad `ld.so.preload` write is the one plausible brick. [E0808]
  (0808-ilce-7m3-volatile-ram-launcher-libjiritsu-404-and-hooked-smod-in-qemu.md) showed a
  **volatile** alternative on the ILCE-7M3: load the same loader into RAM each session and write
  nothing boot-critical, so power-off reverts. This record ports and validates that route for the
  ILCE-7RM4A 1.13 in QEMU.

Labels: **[C]** confirmed by a QEMU run receipt or an offline check here, **[I]** inference,
**[A]** assumption / stand-in.

## 0. Short answer

- **[C] The volatile route works on `sony-a7rm4a` in QEMU.** On a stock boot (no persistent install,
  no loader), the freestanding `libJit.so` constructor mounts a tmpfs on `/tmp_bt`, writes the kit
  (card reader + launcher) to `/tmp_bt/kit`, and runs `tools/native_camera/mlv2/ram_launch_ilce7rm4a.sh`.
  The launcher reads `MLV2.TAR` from the Slot‑1 card (`/dev/mmca1`, 250:11), checks the pinned
  SHA‑256, and runs `guard check` (stock) → `guard install` → `guard check` (v2/shim). Receipt:
  `A7RM4A_RAM_INSTALLED`, then `A7RM4A_RAM_PERSISTENT_UNCHANGED`.
- **[C] Nothing persistent changed.** The launcher recorded `/etc/ld.so.preload` and a `/setting`
  manifest before and after: `preload=absent` both times, and the `/setting` manifest SHA‑256 was
  **byte‑identical** before and after (`a9a9eeee…`). An independent post‑check agreed: no
  `/etc/ld.so.preload`, and the only new mount was the volatile `tmpfs /tmp_bt` (`size=4096k`).
- **[C] A cold boot returns to stock.** A fresh boot of the same packaged inputs with no injection
  showed no `/tmp_bt` mount and no `/etc/ld.so.preload`. Because the injected run provably made zero
  persistent writes (manifest before == after, preload absent), power‑off reverts the body.
- **[A] The service transport is a stand-in.** QEMU has no Senser/Jiritsu device, so the `libJit.so`
  `DT_INIT` constructor was fired the way E0808 did on the 7M3: `LD_PRELOAD=<tmpfs>/libJit.so
  /bin/busybox true` from the stock root console. [E0895](0895-ilce-7rm4a-113-jiritsu-set-file2-first-install-route-candidate.md)
  is the static evidence that on a camera `libJiritsu` `SET_FILE2` → `dlopen` fires this same
  constructor.
- Not re-shown here: the "Mods" tab UI and a mod toggling. That was already demonstrated for this
  loader on `sony-a7rm4a` in [E0893](0893-ilce-7rm4a-113-avcam-libobj-libmpr-mod-ports.md) (eight
  mods ON/OFF from the Mods tab) via a `/setting`-staged guard; E0896 adds only the volatile
  first-install path. Here the loader is confirmed live by the guard state (`hooks=v2 shim=shim`)
  and by the staged kit and mods (section 3).

## 1. Inputs and artifacts

Built here (host clang + the single-object linkers of the E0807/E0828 toolchain); build outputs are
not committed:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `MLV2.TAR` (guard, `mlv2.req`, `core.bin`, HelloA7M3/HelloAction/HelloOptions `.mod`) | 102,400 | `dd37de531cc9ef96394dbed0050343d00df0cb0ed23739ca2f24236ff4c1e8ec` |
| `mlv2_card_read.elf` (card reader, 32-bit LE ARM) | 12,756 | `a7d940bf4e32c14bc8c0ac9ea2ad9af654765c50ff1904717017dba6884fa381` |
| `ram_launch_ilce7rm4a.sh` embedded in the kit (digest pinned with `set --`) | 8,697 | `f2ca12da8d66276570735e74dbedcfebec488d538acb7c1db7b387ffa0f7af3d` |
| `libJit.so` (freestanding, no `DT_NEEDED`, `DT_INIT`/`INIT_ARRAY` constructor) | 66,316 | `64591e58d1351e13184aa574d9dfc4b7f65b3018d4a11c0c7831501ae286585e` |

Sources (committed): `tools/native_camera/mlv2/ram_launch_ilce7rm4a.sh`,
`tools/native_camera/mlv2/ram_kit_ilce7m3.c` (body-agnostic constructor),
`tools/native_camera/mlv2/make_ram_kit.py`, `tools/native_camera/mlv2/card_read.c`. The
`MLV2.TAR` digest the launcher pins (`dd37de53…`) equals the archive placed on the card.

**Card.** A 4 GiB SDHC image, one FAT32 (type 0x0C) partition at sector 8192, 32 KiB clusters,
SD‑formatter geometry (built with the vetted helpers of `emulators/qemu-a7rm3a/tools/make_sdcard.py`),
with `MLV2.TAR` in the root directory. The reader `card_read.c` opens `/dev/mmca1`, parses the FAT32
filesystem, and extracts `MLV2.TAR` to `card.tar`; the round-trip SHA‑256 equals `dd37de53…`.

## 2. Transport stand-in and the install receipt [C]

QEMU exposes the firmware's root `ash` on `ttyAM0` (`console=ttyAM0`, as E0808 relied on). The host
quieted console `printk` (the stock boot floods `ttyAM0` with `AL_EMMC_SEQ` warnings and the raw tty
has no flow control), staged `libJit.so` on a private tmpfs it mounted at `/mnt` (the stock rootfs
`/` is read-only ext2; `/tmp_bt` is left free for the constructor), verified its SHA‑256 on the guest
(`64591e58…`), and fired:

```
LD_PRELOAD=/mnt/libJit.so /bin/busybox true
```

`/tmp_bt/mlv2/receipt` (complete):

```
A7RM4A_RAM_LAUNCH_START pid=525 kit=/tmp_bt/kit
A7RM4A_RAM_PRE preload=absent setting_manifest=a9a9eeee10fc0227b6a486a2ae6ec2094f691fdcbf65cc20817c4765b74323de
A7RM4A_RAM_READY im_pid=157
card.tar: OK
TARGET /proc/157 view_bias=fe660000 testcmd_bias=0378a000
STATE hooks=stock v1_build=-1 shim=zero
...
FREEZE threads=191
STATE hooks=stock v1_build=-1 shim=zero
INSTALLED shim=08dec800..08decc40 hooks=08decb51,08decba1,08decbb1
RESUME count=191 result=0
STATE hooks=v2 v1_build=-1 shim=shim
A7RM4A_RAM_INSTALLED
A7RM4A_RAM_POST preload=absent setting_manifest=a9a9eeee10fc0227b6a486a2ae6ec2094f691fdcbf65cc20817c4765b74323de
A7RM4A_RAM_PERSISTENT_UNCHANGED
```

The shim base relocates to the live `im.elf` base and differs run to run (`0x04078800` in one run,
`0x08dec800` here), as E0808 noted for the 7M3. The guard froze 191 threads, installed, and resumed
with `result=0`; the pre/post guard states bracket the install (`stock` → `v2/shim`).

## 3. Volatile state and revert [C]

Independent post-install checks (guest, before teardown):

- `/etc/ld.so.preload`: **absent** (unchanged from `A7RM4A_RAM_PRE`).
- Mounts: the only addition is `tmpfs /tmp_bt tmpfs rw,nosuid,nodev,relatime,size=4096k,mode=700`.
- `im.elf` is `/proc/157`; the guard reported `hooks=v2 shim=shim` against it.
- Kit and mods present on the tmpfs, loader actively managing the card
  (`sd-managed` present, `sd-disabled`/`sd-stopped` absent):

```
/tmp_bt/kit/   mlv2_card_read.elf (12756)  mlv2_ram_launch.sh (8697)
/tmp_bt/mlv2/  core.bin (15848)  receipt (877)  sd-managed (0)
/tmp_bt/mods/  HelloA7M3.mod (528)  HelloAction.mod (528)  HelloOptions.mod (816)
```

**Cold boot.** A fresh boot of the same packaged inputs with no injection showed `/etc/ld.so.preload`
absent and no `/tmp_bt` mount. Combined with the proven zero persistent-write above (manifest and
preload identical before and after), this establishes that a power cycle reverts the body to stock.
(The cold boot used a fresh overlay of the same inputs rather than a reboot of the injected overlay;
the two are equivalent precisely because the route writes nothing persistent.)

## 4. Scope and what is not shown

- The faithful transport (Senser/Jiritsu `SET_FILE2` → `dlopen`) is **not** emulated; the constructor
  was fired by `LD_PRELOAD` from the stock console (stand-in, per E0808). E0895 is the static basis
  for the on-camera path.
- The "Mods" tab UI and a mod ON/OFF were not driven here; E0893 covers that for this loader on
  `sony-a7rm4a`. This record validates only that the volatile route installs the loader into RAM and
  writes nothing persistent.
- Nothing was run on hardware. No physical camera behaviour is claimed.
