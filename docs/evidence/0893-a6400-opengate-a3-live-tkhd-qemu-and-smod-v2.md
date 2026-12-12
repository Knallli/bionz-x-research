# E0893 — ILCE-6400 OpenGateA3 (Path A): Live QEMU Proof of `libmpr.so` `tkhd` Serializer (`+0x827B24`) and Relocatable `SMOD v2` Mod

- **ID:** E0893
- **Date:** 2026-12-08
- **Scope:**
  1. Full-system offline `sony-a6400` QEMU (`11.1.3`) trace and emulator-only DAR injection on the captured `ILCE-6400` 2.00 (`8.2.6.0`) firmware (`av-cam.bin` `dd8f8d0c...`, `libmpr.so` `bb31351c...`) recording stock `XAVC S HD` `C0001.MP4` via `tools/research/verify_tkhd_qemu.py` + `emulators/qemu-a6400/tools/inject_trace.c`.
  2. Cross-compiled relocatable `SMOD v2` mod `mods/opengate_a3/` (`OpenGateA3.mod`) for both `ilce_6400` (`8.2.6.0`) and `ilce_6400_8257` (`8.2.5.7`), verified end-to-end in Cortex-A5 Thumb-2 Unicorn (`tests/test_opengate_a3.py`).
  3. Zero physical camera, USB, Wi-Fi, or physical SD card access.

## 1. Inputs and Built Artifact Identities

| Item | Size (B) | SHA-256 |
| --- | ---: | --- |
| Captured `av-cam.bin` (`8.2.6.0`) | 16,803,048 | `dd8f8d0cc74ad4b70100e5728cf8b159b5155e7fb50eaf1147b99c9054740209` |
| Captured `libmpr.so` (`8.2.6.0`) | 12,665,872 | `bb31351cbd546d88e8ff9bef006db75bd1dabfe3d2f67f359f04155cff9ab8af` |
| Retail `av-cam.bin` (`8.2.5.7`) | 16,674,456 | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| Retail `libmpr.so` (`8.2.5.7`) | 12,740,352 | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `artifacts/tests/og-a3-8260/OpenGateA3.mod` (`ilce_6400`) | 1,724 | `6d4aeaaf378784470f09ec7e48e4c70377a1f07a0ef519d0c8a731a743c23727` |
| `artifacts/tests/og-a3-8257/OpenGateA3.mod` (`ilce_6400_8257`) | 1,604 | `a2a5aa0d2363ec5140f18a46785d6d39020cfd57881d0eac159e682bcafdcb6e` |

## 2. Live QEMU Proof of `+0x827B24` on `XAVC S HD` Clip Close (OFFLINE)

1. **Watch-only run (`cap-hd4`, `libmpr.so` ASLR base `0x06DE3000`):**
   - Switched captured `inputs-moddev-1` from `XAVC S 4K` to `XAVC S HD` via Sony menu (`Movie1 1/9 -> File Format -> XAVC S HD`) and recorded `PRIVATE/M4ROOT/CLIP/C0001.MP4` (`12,586,269 B`, `ftyp/uuid/mdat/moov/meta`).
   - Confirmed **`9` hits** each on `tkhd_ser` (`+0x827B24`), `tkhd_r5` (`+0x827B44`), `tkhd_bld` (`+0x827DB8`), and `caller2` (`+0x82121C`), plus `1` hit on `fourcc_sel` (`+0x81FDD8`), matching 3 tracks (video/audio/meta) × 3 serialization passes (size, offset, write).
   - Video track 1 descriptor (`r5 = 0x002602B0`) carried `[r5+0x5C] = 0x07800000` (`1920.0`) and `[r5+0x60] = 0x04380000` (`1080.0`); audio (`0x00260470`) and metadata (`0x00260630`) carried `0, 0`. Emitted `C0001.MP4` `tkhd` Track 1 matched `1920.0 × 1080.0`.
2. **Emulator-only DAR injection (`cap-hd4-inject`, `libmpr.so` ASLR base `0x06DC9000`):**
   - `inject_trace` wrote `m:r5+60=05000000` (`1280 << 16`) at `+0x827B44` (`9` hits).
   - Exported `C0001.MP4` (`8,391,901 B`, `ftyp/uuid/mdat/moov/meta`) carried `tkhd` Track 1 = **`0x07800000 × 0x05000000` (`1920.0 × 1280.0`, exact 3:2 DAR)**.

## 3. `OpenGateA3.mod` Build & Unicorn Verification (OFFLINE)

- `mods/opengate_a3/` (`opengate_a3.c`, `opengate_a3_trampoline.S`, `build_v2_wsl.sh`) implements Path A (Anamorphic 3:2 Open Gate + live `tkhd` DAR):
  - Keeps stock `1920×1080` (HD) and `3840×2160` (4K) encoder/DMM/VPI/dual-pipe geometry untouched (zero Gate B / `SaFuncDrv` / dual-pipe conflicts).
  - Applies safe `FE <= 3445` `av-cam.bin` patches (`HD Mode 10` `0x44` + `PA_RT_T14_M10` `1820->2275` + `ExlHelper` 3:2 + `S-Ele` crash guard `0x603F->0xBF00`) behind fail-closed ORIL descriptor (`hdr[46]`/`hdr[47]`) and stock-word preflight.
  - Hooks `libmpr.so` `+0x827B24` (`8.2.6.0`) / `+0x836FA4` (`8.2.5.7`) with a 12-byte PIC prologue (`2de9f04fb7b004af4ff00008`), single relocation word (`ml_ret_tkhd_ser` in `libmpr.so`, zero false relocations via `--data-symbol AV_PATCHES --no-reloc 0x0800f04f`), rewriting video-track `tkhd` v0 dimensions `1920×1080 -> 1920×1280` and `3840×2160 -> 3840×2560` while leaving `0×0` tracks untouched and restoring `desc+0x60` after `orig()` returns.
- `C:\Python314\python.exe -m unittest tests.test_opengate_a3 -v`: **2/2 PASS** across both `8.2.6.0` and `8.2.5.7` at relocated ASLR base `0x06D56000` (fail-closed bad-ORIL check, `oga3_on`, HD/4K/audio `tkhd` emission via real `libmpr.so` bytes, and 100% byte-identical `oga3_off` restoration).

## 4. Limits and Next Boundary

- Offline QEMU + Unicorn only; no physical camera clip has been recorded yet.
- Next step (requires explicit user GO): supervised RAM-only physical A/B test of `artifacts/tests/og-a3-8260/OpenGateA3.mod` on `ILCE-6400` `8.2.6.0` in HD 24p and 4K 24p (`ffprobe` DAR = `3:2` + visual FOV check + `OFF` restore + monotonic `/proc/uptime`).
