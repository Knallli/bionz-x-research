# E0899: ILCE-7RM4A 1.13 SD-card `--run` installer path — upload-ready libJit.so (25 KiB) QEMU-revalidated, plus a fail-closed `--probe`

- **Date:** 2026-12-11
- **Status:** host-side installer code + offline unit tests + one QEMU inject run. **Not run on a
  camera.** The USB `SET_FILE2` wire transport and the Senser service-auth *level* are hardware-only
  and remain unverified (see §4). Firmware/camera binaries are never committed (the libJit.so stays in
  the scratchpad).
- **Builds on:** [E0896](0896-ilce-7rm4a-113-volatile-ram-route-in-qemu.md) (the SD-card volatile
  route validated in QEMU), [E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md) (codes +
  `cmd_mask 0x4000`), [E0898](0898-ilce-7rm4a-113-jiritsu-mode-gate-and-service-auth.md) (the
  `/tmp/jmode` gate + level-based Senser auth).
- **Motive:** make `tools/research/jiritsu_ram_install.py` able to drive the 7RM4A install end to end
  (not just `--check`), so the owner can attempt it from a Linux host — while keeping every step that
  carries real risk behind an explicit, fail-closed on-ramp.

Tags: [S] static/offline; [C] executed in QEMU. No camera.

## 1. The 66 KiB → 25 KiB libJit.so fix (one SET_FILE2 under the cap) [S][C]

The E0896 card-reading `libJit.so` was 66,316 B — 780 B over the conservative 64 KiB single-`SET_FILE2`
cap (E0846 rejected 93,416 B with `0x1000001c`). Its program headers showed the cause: the RW `LOAD`
segment sat at file offset `0xff7c` because the link used a 64 KiB max-page-size, leaving a ~43 KiB
zero gap. The loadable content is only ~23 KiB (`.text` 0x3f8 + `.rodata` 0x5495 + `.init_array`).

Rebuilding with `max-page-size=4096` (the value the repo already uses for the 7M3 companion binaries)
removes the gap. Reproducible recipe (toolchain: `arm-linux-gnueabi-gcc` 14.2):

```
arm-linux-gnueabi-gcc -O2 -ffreestanding -fno-builtin -fno-tree-loop-distribute-patterns \
  -march=armv7-a -mfloat-abi=softfp -nostdlib -fPIC -shared -I<ram_kit_dir> \
  -Wl,-soname,libJit.so,-Bsymbolic,-z,defs,-z,noexecstack,--build-id=none,-z,max-page-size=4096,--hash-style=both \
  tools/native_camera/mlv2/ram_kit_ilce7m3.c -o libJit.so
arm-linux-gnueabi-strip -s libJit.so
```

Result: **25,340 B** (stripped), same `.text`/`.rodata`/`.init_array`, comfortably one `SET_FILE2`.

## 2. QEMU re-validation with the upload-ready binary [C]

The rebuilt 25,340 B `libJit.so` (SHA-256 `4628aa29367e700f7a10d4e72178bd9295c22a5901f45f63ae45bf99364314db`)
was run through the E0896 `volatile_run.py inject` harness on the `sony-a7rm4a` machine (stock boot,
constructor fired via the `LD_PRELOAD` stand-in, MLV2.TAR on the Slot-1 card image):

```
STATE hooks=stock v1_build=-1 shim=zero        ; pre-install guard check
INSTALLED shim=04bbd800..04bbdc40 hooks=04bbdb51,04bbdba1,04bbdbb1
STATE hooks=v2 v1_build=-1 shim=shim           ; post-install guard check
A7RM4A_RAM_INSTALLED
A7RM4A_RAM_PERSISTENT_UNCHANGED
```

Identical outcome to E0896 (hooks `stock → v2`, shim installed, persistent state unchanged), so the
size fix did not change behavior. The harness exit code was 0 (`A7RM4A_RAM_INSTALLED` present).

## 3. Host installer: SD-card `--run` and a fail-closed `--probe` [S]

`jiritsu_ram_install.py` now models the 7RM4A as a **card-route** target (`card_route=True`):

- **Stage 2 card route** uploads *only* `libJit.so` via `SET_FILE2` (the dlopen trigger, E0897) and
  does **not** push `p000..pNNN` chunks — `MLV2.TAR` is read from the SD card by the loaded
  constructor. Success marker is `A7RM4A_RAM_INSTALLED` (markers are now per-target; the receipt
  preamble strip accepts both `A7M3_RAM_` and `A7RM4A_RAM_`).
- **`--check`** reports `route: "card"`, `chunk_count: 0`, `archive.uploaded_over_usb: false`, and a
  warning to put `MLV2.TAR` on the card.
- **`--probe`** (new, the recommended first on-camera step): enters service mode and sends
  `JIRITSU_MOUNT` then an immediate unmount — **uploads nothing, dlopens nothing**. It answers the one
  hardware-only question (does this body's service-auth level permit the Jiritsu layer, E0898) and
  **fails closed** if the camera refuses `MOUNT`. The only on-camera effect of a successful probe is
  the RAM marker `/tmp/jmode` + dir `/tmp/jiritsu`, cleared by a power cycle.

Offline unit tests (12 total in `tests/test_jiritsu_ram_install.py`) assert the card-route preflight
(no chunks, `cmd_mask 0x4000`, markers), the `A7RM4A_` receipt parsing/preamble strip, and that the
probe emits exactly `MOUNT` (0x4002) then unmount (0x4002) with no `SET_FILE2`/`SET_FILE_PATH`.

## 4. What is proven vs. hardware-only

- **Proven off-camera:** the host command sequence and bytes (unit-tested); the libJit.so is
  upload-ready (§1); the on-camera *effect* once the constructor runs — install + zero persistent
  writes (§2, QEMU).
- **Hardware-only, NOT verified:** (a) the Senser service-auth **level** that permits
  `@JIRITSU_MODE`/`MOUNT` on a real 7RM4A 1.13 (E0898) — `--probe` is the fail-closed test for exactly
  this; (b) the USB `SET_FILE2` wire transport, which QEMU cannot exercise (no Senser device; E0896
  used an `LD_PRELOAD` stand-in). These are the owner's steps, on a body they accept might not recover.

## 5. Scope / non-claims

- Nothing in §3/§4 was run against a camera. The only execution here is the §2 QEMU inject.
- `--run` for the 7RM4A is now wired and tested offline, but its first real-camera success is
  unproven; `--probe` must pass first.
