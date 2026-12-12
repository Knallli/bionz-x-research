# E0901: ILCE-7RM4A 1.13 USB-chunk route — replaces the EIO-blocked card route (offline-tested; now PROVEN on hardware — see E0902)

- **Date:** 2026-12-11
- **Status:** host variant + reader-free USB loader build + offline unit tests. The reader-free
  `libJit.so` compiles (17,152 B, under the 64 KiB `SET_FILE2` cap) and all 14 unit tests pass. **Not yet run in QEMU or on a camera at the time of writing.** 
  **Update (2026-12-11): the first physical `--run --target a7rm4a_usb` succeeded — Mods tab live on an ILCE-7RM4A 1.13; see [E0902](0902-ilce-7rm4a-113-usb-chunk-route-physical-install-ok.md).** Camera binaries (`libJit.so`, `MLV2.TAR`) stay out of the repo
  (E0829).
- **Builds on:** [E0900](0900-ilce-7rm4a-113-physical-run-probe-ok-card-read-eio.md) (the physical run:
  auth/`SET_FILE2`/launcher/receipt proven, card read fails EIO),
  [E0811] the 7M3 USB-chunk route proven end-to-end on hardware,
  [E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md) (the command-code map).
- **Motive:** E0900 showed the card route's on-camera SD read returns EIO on both slots in the
  post-service-mode state (LUN-independent). Move the 7RM4A to the **USB-chunk transport** the 7M3
  already uses, which pushes `MLV2.TAR` into the loader's own tmpfs and never reads the SD.

Tags: [S] static/offline. No QEMU, no camera.

## 1. Why this avoids the E0900 blocker

The card route depends on the on-camera launcher reading `MLV2.TAR` from `/dev/mmca1`/`/dev/mmcb1`;
E0900 proved that read fails EIO. The USB-chunk route removes the read entirely: the dlopened
`libJit.so` mounts its own `/tmp_bt` tmpfs, runs `ram_launch_ilce7m3_usb.sh`, and the host pushes
`MLV2.TAR` as `p000..pNNN` chunks over `SET_FILE2` into `../../tmp_bt/mlv2`, where the launcher
reassembles and SHA-verifies them. Every primitive it needs was proven on this body in E0900: service
auth, `SET_FILE2` writes, and `SET_FILE_PATH` + `../../tmp_bt` parent-traversal (the receipt read).
The identical flow is proven end-to-end on 7M3 hardware (E0811).

**Persistence is unchanged (RAM-only).** `/tmp_bt` is `mount -t tmpfs size=4096k`; the 727 KB archive
lives and reassembles in RAM, never on flash. Only the ~17 KB `libJit.so` dlopen trigger transiently
lands at `/tmp/jiritsu/libJit.so` (flash) and is deleted — a smaller footprint than the card route's
25 KB reader-carrying `libJit.so`.

## 2. The change

- **Host** (`tools/research/jiritsu_ram_install.py`): new target **`ilce_7rm4a_usb`**
  (`card_route=False`, aliases `a7rm4a_usb`/`a7r4a_usb`/`a7riv_usb`). It reuses the existing chunk
  machinery (`plan_usb_chunks`, chunk upload, `A7M3_RAM_USB_DONE` markers). The card target
  `ilce_7rm4a` is kept for the record; its `get_file2_parent_traversal_verified` is flipped to `True`
  (E0900 proved the receipt read on hardware).
- **Loader** (`tools/native_camera/mlv2/ram_kit_ilce7m3.c`): a new `-DMLV2_RAM_KIT_USB` compile mode
  writes only the launcher into `/tmp_bt/kit` (no `mlv2_card_read.elf`), since the USB route needs no
  SD reader. The default (card) build is unchanged.
- **Packager** (`tools/native_camera/mlv2/make_ram_kit.py`): `--no-reader` builds `ram_kit_blobs.h`
  with `RAM_KIT_LAUNCHER` only (no `RAM_KIT_READER`), still pinning the archive SHA-256 into the
  launcher.

## 3. Build recipe (reproducible; ubuntu:latest container, gcc-arm-linux-gnueabi 14.2)

```
python3 tools/native_camera/mlv2/make_ram_kit.py \
    --archive MLV2.TAR --no-reader \
    --launcher tools/native_camera/mlv2/ram_launch_ilce7m3_usb.sh \
    --out build/ram_kit_blobs.h
arm-linux-gnueabi-gcc -O2 -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns \
  -march=armv7-a -mfloat-abi=softfp -nostdlib -fPIC -shared -DMLV2_RAM_KIT_USB -Ibuild \
  -Wl,-soname,libJit.so,-Bsymbolic,-z,defs,-z,noexecstack,--build-id=none,-z,max-page-size=4096,--hash-style=both \
  tools/native_camera/mlv2/ram_kit_ilce7m3.c -o libJit.so
arm-linux-gnueabi-strip -s libJit.so
```

Result (from the `MLV2.TAR` built this session, SHA-256
`5f3aa8790c651407702a22f0225250896b0ff505cdfd178317ac4316218f5d1d`): reader-free `libJit.so`
**17,152 B**, SHA-256 `bda8a047b88131330406ba50c03521f1aed86fbbb3c518debc153e67911b7590`; pinned USB
launcher SHA-256 `efe97d8a0e67fdf04c8527014b127bccc6b532cfc0b36b60b6aa84a4cd7e7c01`. For the 727 KB
archive the host plans **46 chunks** (`p000`–`p045`, 16,000 B each).

## 4. Tests

`tests/test_jiritsu_ram_install.py` (14 total, all pass):
- `test_ilce_7rm4a_usb_route_plans_chunks`: the target resolves (`card_route=False`,
  `A7M3_RAM_USB_DONE` markers, `../../tmp_bt/mlv2` stage), preflight reports `route: usb-chunk`,
  `uploaded_over_usb: true`, and chunks cover the archive.
- `test_make_ram_kit_no_reader_usb_variant`: `--no-reader` emits `RAM_KIT_LAUNCHER` only (no
  `RAM_KIT_READER`), with the archive digest pinned; the card build still embeds the reader.
- `test_ilce_7rm4a_target_spec_and_aliases` updated for the E0900 parent-traversal fact.

## 5. Scope / non-claims

- Nothing here was run in QEMU or on a camera. The first 7RM4A USB `--run` is unproven; the evidence is
  that the pieces compile, plan correctly, and reuse a hardware-proven transport (E0811) plus
  primitives proven on this body (E0900).
- The card route is retained, not deleted; `ilce_7rm4a` still describes it.

## 6. Next

QEMU `sony-a7rm4a` USB-stimulus revalidation (fed by the `Update_ILCE7RM4AV113.exe` firmware), then a
physical `--run --target a7rm4a_usb` with `--poll-receipt`, expecting `A7M3_RAM_USB_DONE`.
