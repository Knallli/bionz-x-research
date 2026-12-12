# E0900: ILCE-7RM4A 1.13 first physical `--run` — probe/auth, `SET_FILE2` upload, launcher exec and GET_FILE2 receipt all proven on hardware; card-read fails EIO

- **Date:** 2026-12-11
- **Status:** **first execution on a physical ILCE-7RM4A 1.13.** The fail-closed `--probe` passed
  (`jiritsu_mount_ok: true`); the USB `SET_FILE2` wire transport, the `dlopen` trigger, the on-camera
  launcher, and the GET_FILE2 receipt read-back were all exercised successfully on real hardware for
  the first time. The install did **not** complete: the card-read step fails with `EIO` on both card
  slots, so `MLV2.TAR` is never read and no loader is installed. Nothing persistent was written
  (`preload=absent`, no hooks); the route is RAM-only and a power cycle returns stock. Firmware/camera
  binaries are never committed (the `libJit.so` and `MLV2.TAR` stay in the host scratchpad, E0829).
- **Builds on:** [E0899](0899-ilce-7rm4a-113-card-route-run-installer-and-qemu-revalidation.md) (the
  host installer `--run`/`--probe` + QEMU revalidation this run executes),
  [E0896](0896-ilce-7rm4a-113-volatile-ram-route-in-qemu.md) (the SD-card volatile route in QEMU),
  [E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md) (codes + `cmd_mask 0x4000`),
  [E0898](0898-ilce-7rm4a-113-jiritsu-mode-gate-and-service-auth.md) (the `/tmp/jmode` gate +
  level-based Senser auth).
- **Motive:** attempt the volatile install on the owner's physical body and record what the hardware
  does — closing the two hardware-only unknowns E0899 §4 left open, and surfacing a new blocker QEMU
  could not.

Tags: [P] executed on the physical camera; [S] static/offline. The camera is the owner's ILCE-7RM4A
on FW 1.13, driven from a Fedora 45 host over USB.

## 1. Setup

- **Host:** Fedora 45, `tools/research/jiritsu_ram_install.py` run from the repo, USB via
  `pyusb` + `libusb-package` and the pinned Sony-PMCA-RE checkout. Camera enumerated in Mass Storage
  mode as `054c:0d9d`; service mode as `054c:0336`.
- **Cards:** two SD cards inserted, one per slot (both ~119 GB) — so the EIO below is on two real,
  populated slots, not an empty-slot artifact.
- **Kit (rebuilt this session; see note):** `MLV2.TAR` 727,040 B, SHA-256
  `5f3aa8790c651407702a22f0225250896b0ff505cdfd178317ac4316218f5d1d`; card-reading `libJit.so`
  25,344 B, SHA-256 `290e08318683ae4330dc6aaec2068e0033b36e4533dd6bc7cfa6439e96a9d00f` — under the
  64 KiB single-`SET_FILE2` cap (E0899 §1). The card copy of `MLV2.TAR` was verified byte-identical to
  the pinned digest before `--run`.
- **Build note (reproducibility):** the kit was built with `build_wsl.sh --target ilce_7rm4a` in an
  `ubuntu:latest` container (`gcc-arm-linux-gnueabi` 14.2 + `libc6-dev-armel-cross`), matching CI's
  `runs-on: ubuntu-latest`. The Fedora host's own `gcc-arm-linux-gnu` is unusable here: no ARM glibc
  sysroot (the static guard needs `<dirent.h>`) and it is `--enable-default-pie`, which adds a
  `.interp` section the packager rejects. The resulting `libJit.so` is 4 B larger than E0899's
  25,340 B (gcc-minor padding); the SHA differs accordingly, and the `MLV2.TAR` digest is freshly
  pinned into this `libJit.so`.

## 2. `--probe` — service auth permits the Jiritsu layer [P]

```
jiritsu_mount_ok: true
note: MOUNT accepted -> this body's service auth level permits the Jiritsu layer; a full install is plausible.
enter_service_s: 3.68
```

This closes E0899 §4(a): on this body, the Senser service-auth **level** permits `@JIRITSU_MODE` /
`MOUNT`. The probe uploaded nothing and `dlopen`ed nothing; its only effect was the RAM marker
`/tmp/jmode`, cleared by a power cycle.

## 3. `--run` — wire transport, launcher and receipt all work on hardware [P]

Host stage-2 completed cleanly and the launcher ran inside the camera:

```
[stage2] JIRITSU_MOUNT ok
[stage2] libJit.so SET_FILE2 ok (25344 B)
[stage2] libJit.so FILE_DELETE2 ok
...
A7M3_RAM_LAUNCH_START pid=2572 kit=/tmp_bt/kit
A7M3_RAM_PRE preload=absent setting_manifest=8c2db03f…57c5
A7M3_RAM_READY im_pid=162
```

Three E0899 hardware-only items are now proven:

- **USB `SET_FILE2` wire transport** (E0899 §4(b)): the 25,344 B `libJit.so` transferred and the
  staged file was deleted (`FILE_DELETE2 ok`). QEMU could not exercise this (no Senser device).
- **`dlopen` trigger + launcher execution:** the constructor fired; the launcher reached
  `A7M3_RAM_READY` and located `im.elf` (pid 162), with `preload=absent` confirming a clean pre-state.
- **GET_FILE2 receipt read-back:** the `--poll-receipt` parent-traversal
  (`../../tmp_bt/mlv2/receipt`), flagged "not yet physically verified" in E0899, succeeded (41 poll
  attempts returned the full receipt). This is how the blocker below was observed.

## 4. The blocker — card read fails EIO on both slots, independent of USB LUN [P]

The launcher could not read the package: `A7M3_RAM_PACKAGE_UNAVAILABLE rc=143` (`rc=143` = SIGTERM —
the launcher's `timeout 8` killed the stalled read). The `A7M3_RAM_CARD_WHY_LAST` dump:

```
/dev/mmca1: opened mode=0061ff rdev=0000fa0b (expected device) sector0=READ_ERROR -> filesystem not recognized
  probe /dev/mmca1 block    size=0200 seek=0 read=-05      ( -5 = EIO )
  probe /dev/mmca1 block    size=1000 seek=0 read=-05
/dev/mmcb1: opened mode=0061ff rdev=0000fa1f (expected device) sector0=READ_ERROR -> filesystem not recognized
  probe /dev/mmcb1 block    size=0200 seek=0 read=-05
```

Both slot block devices are enumerated at the correct size (`mmca10p1` = 250:11 and `mmcb30p1` =
250:31, ~119 GB each), and the static nodes map correctly (`/dev/mmca1` rdev `0xfa0b` = 250:11 =
`mmca10p1`). But every raw read returns `-5` (EIO) at sector 0, before any FAT32/exFAT parsing in
`card_read.c` begins (`read_sectors(fd, buf, 0, 1, 0)`).

**LUN-independent.** The run was repeated with USB **LUN: Single** and **LUN: Multi**; the receipts are
byte-identical (same EIO on both `mmca1` and `mmcb1`). The mass-storage LUN count is not the lever.

## 5. Analysis

- The partition **geometry is cached** (learned at card insertion) but the **data path is dead** in the
  state the loader runs in: nodes open, capacity is known, reads EIO.
- The camera's own mount table in this state lists **only internal `nflasha*` flash** (`/tmp`, `/etc`,
  `/system`, `/setting`, `/lens`, `/cert`, `/log`) — **no SD card is mounted**, even though `im.elf`
  (pid 162) is running.
- Most consistent reading: in the post-service-mode state the SD host controller is enumerated but not
  clocked for data transfer, so raw reads fail regardless of how many slots MSC exports. QEMU never
  caught this because E0896/E0899 fed `MLV2.TAR` as a plain image with no real SD controller.
- The card route (read `MLV2.TAR` from the SD on-camera) is therefore blocked on this hardware. It is
  a **transport** problem, not a camera-setting one.

## 6. Safety / non-claims

- **Nothing persistent was written.** `preload=absent`, no hooks were installed (the launcher aborted
  at the card read), `/etc/ld.so.preload` untouched, `/setting` unchanged. The route is RAM-only; a
  power cycle returns the body to stock. The camera was power-cycled after the runs and behaved
  normally.
- Service mode was entered four times on this body (one probe, three runs) with no adverse effect, but
  this does **not** generalize — service-mode entry remains the one real-risk step (E0899 risk line).
- The card-read failure is specific to this body/FW/card set observed here; it is not a claim about all
  7RM4A bodies.

## 7. Next

Switch the 7RM4A off the card route and push `MLV2.TAR`'s bytes **over USB** (the chunked `SET_FILE2`
→ `/tmp_bt` reassembly the a7m3 route already uses; `plan_usb_chunks` exists host-side), with a 7RM4A
loader variant that reads the uploaded archive from `/tmp_bt` instead of the SD. That removes the
dependency on the service-mode SD read path this run proved is unreadable.

## 8. Update to E0899 §4 ("proven vs hardware-only")

| Item | E0899 | E0900 (this run) |
| --- | --- | --- |
| Senser service-auth **level** (4a) | unverified | **proven** — `jiritsu_mount_ok: true` |
| USB `SET_FILE2` wire transport (4b) | unverified | **proven** — `libJit.so` uploaded + deleted |
| `dlopen` trigger + launcher exec | QEMU only | **proven on hardware** (`A7M3_RAM_READY`) |
| GET_FILE2 receipt parent-traversal | unverified | **proven** — 41-attempt read returned receipt |
| On-camera SD card read of `MLV2.TAR` | QEMU only (image) | **fails on hardware — EIO, LUN-independent** |
| Full install (`A7RM4A_RAM_INSTALLED`) | QEMU only | **not reached** (blocked at card read) |
