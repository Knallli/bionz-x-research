# ILCE-7RM4A 1.13 volatile RAM install — runbook

How to attempt the **volatile (RAM-only) Mod Loader v2 install** on an ILCE-7RM4A running FW 1.13
from a Linux host, using the SD-card route. Nothing here has run on a physical 7RM4A; the parts that
can be checked off-camera are, the parts that cannot are called out.

> **Hardware risk.** [E0896](evidence/0896-ilce-7rm4a-113-volatile-ram-route-in-qemu.md) demonstrated cold-boot
> reversion in QEMU. Even `--probe` enters service mode. Neither safe entry nor recovery
> has been verified on a physical ILCE-7RM4A. A failed attempt could leave the camera unusable.

## What this route does

The dlopened `libJit.so` ([E0895](evidence/0895-ilce-7rm4a-113-jiritsu-set-file2-first-install-route-candidate.md),
[E0897](evidence/0897-ilce-7rm4a-113-jiritsu-command-code-map.md)) mounts a tmpfs on `/tmp_bt`, reads
`MLV2.TAR` **from the SD card**, and installs the loader into RAM. In QEMU the before/after checks matched for
selected top-level `/setting` files and `/etc/ld.so.preload`. They cannot rule out
intermediate writes. The host sends only the ~25 KiB `libJit.so` over USB.

## Host prerequisites (Linux)

- **USB access to the camera.** Either run the tool with `sudo`, or add a udev rule for Sony's
  vendor id and re-plug:
  ```
  # /etc/udev/rules.d/99-sony-senser.rules
  SUBSYSTEM=="usb", ATTR{idVendor}=="054c", MODE="0660", GROUP="plugdev"
  ```
- **Camera in Mass Storage mode**, so it enumerates as `054c:0d9d` (confirm with `lsusb | grep 054c` —
  this is read-only and safe).
- **An SD card** with `MLV2.TAR` written to its root.
- The repo checked out; the vendored PMCA USB stack is used automatically (no system libusb needed).

## Build the kit (one-time, off-camera)

`MLV2.TAR` is produced by the normal MLV2 packager. The card-reading `libJit.so` must be linked with
`max-page-size=4096` so it is one `SET_FILE2` under the 64 KiB cap
([E0899](evidence/0899-ilce-7rm4a-113-card-route-run-installer-and-qemu-revalidation.md)):

```
arm-linux-gnueabi-gcc -O2 -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns \
  -march=armv7-a -mfloat-abi=softfp -nostdlib -fPIC -shared -I<ram_kit_dir> \
  -Wl,-soname,libJit.so,-Bsymbolic,-z,defs,-z,noexecstack,--build-id=none,-z,max-page-size=4096,--hash-style=both \
  tools/native_camera/mlv2/ram_kit_ilce7m3.c -o libJit.so
arm-linux-gnueabi-strip -s libJit.so   # ~25 KiB; must be < 64 KiB
```

The `libJit.so` and `MLV2.TAR` are camera binaries — keep them out of the repo (E0829 policy).

## Step 0 — offline preflight (no USB)

```
python3 -m tools.research.jiritsu_ram_install --target a7rm4a \
    --archive MLV2.TAR --libjit libJit.so
```
Expect `route: "card"`, `chunk_count: 0`, `cmd_mask: 0x4000`, a valid `libjit` digest, and the
"MLV2.TAR is read from the card" note. This touches no USB.

## Step 1 — read-only enumeration (safe)

Plug the camera in (MSC mode) and confirm:
```
lsusb | grep 054c      # expect 054c:0d9d  (ILCE-7RM4A mass storage)
```
No service mode, no claim, no writes.

## Step 2 — `--probe` (service-mode check before `--run`)

```
python3 -m tools.research.jiritsu_ram_install --target a7rm4a --probe
```
This probe enters service mode and requests a mount and unmount without uploading or
loading a library. [E0898](evidence/0898-ilce-7rm4a-113-jiritsu-mode-gate-and-service-auth.md) describes the expected `/tmp/jmode` marker.
The probe checks mount permission only. It cannot confirm upload or installation.

- `"jiritsu_mount_ok": true` means the mount request succeeded.
- `"jiritsu_mount_ok": false` means the mount failed. **Stop here.**

## Step 3 — `--run` (the install; only if step 2 said `true`)

With `MLV2.TAR` on the card and the camera in MSC mode:
```
python3 -m tools.research.jiritsu_ram_install --target a7rm4a --run \
    --archive MLV2.TAR --libjit libJit.so --output receipt.json
```
The tool enters service mode, `MOUNT`s, uploads `libJit.so` (the `dlopen` trigger), and waits. Success
is the launcher marker `A7RM4A_RAM_INSTALLED`. In QEMU this produced `hooks: stock → v2`, shim
installed, with matching before/after checks of the preload file and selected
top-level `/setting` files (E0896/E0899).

Add `--poll-receipt` to read the launcher receipt back over `GET_FILE2` instead of a quiet wait — note
the receipt traversal is **not** verified on the 7RM4A yet, so the tool warns and falls back to the
quiet wait if the read fails.

## Reverting

- E0896 restored stock state after a cold boot in QEMU. Physical recovery remains unverified.
- `MLV2.OFF` prevents the card reader from loading the archive at startup
  (`tools/native_camera/mlv2/card_read.c`). It cannot stop a running mod.
- The SD card still holds `MLV2.TAR`; remove it if you want no trace on the card.

## Proven vs. hardware-only

| Part | Status |
| --- | --- |
| Host command sequence + bytes | Offline unit-tested (`tests/test_jiritsu_ram_install.py`) |
| `libJit.so` upload-ready (≤ 64 KiB) | Built + QEMU-revalidated (E0899) |
| Volatile install and cold-boot reversion | QEMU only (E0896, E0899) |
| Command codes, `cmd_mask 0x4000`, `/tmp/jmode` gate | Static disassembly (E0897, E0898) |
| **Senser service-auth level for `@JIRITSU_MODE`** | **Hardware-only — not verified. `--probe` tests it, fail-closed.** |
| **USB `SET_FILE2` wire transport** | **Hardware-only — QEMU has no Senser device.** |

## Risk, in one line

A successful probe does not establish that the camera can recover after a failed installation.
