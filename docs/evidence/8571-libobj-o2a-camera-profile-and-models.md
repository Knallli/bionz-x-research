# E8571 - libObj.so shard O2A: `CameraProfileServiceIf` and six `Model*ToInstance` exports

- **Date:** 2026-12-10
- **Scope:** offline, read-only static decode of `nflasha15_unpacked/lib/libObj.so` (ILCE-6400 updater 2.00, `0700_part_image`), SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` (`20,860,436` B, ELF32 ARM little-endian, load base `0`). No camera, USB, SD, or emulator execution; no original bytes were replayed.
- **Status:** eight `O2A` exports (`_ZN22CameraProfileServiceIf8activateEbh`, `_ZN22CameraProfileServiceIf12get_listInfoEhPNS_8ListInfoE`, `ModelExternalInputToInstance`, `ModelFirmupExtDvdToInstance`, `ModelFocusToInstance`, `ModelFocusRevisionToInstance`, `ModelFormatToInstance`, `ModelFtpConnectToInstance`) move `LOCATED -> DECOMPILED` with `evidence: ["E8571"]`. Nothing is raised to `SPEC_READY`.

## 1. Inputs and exact commands

- Input binary: `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so` (`60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`).
- Indexer command:
  ```bash
  venv/bin/python3 -m tools.research.libobj_indexer build \
    firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so \
    --out artifacts/analysis/libobj-map
  ```
- Knowledge map pre-check:
  ```bash
  venv/bin/python3 -m tools.research.knowledge_map query ModelCamera
  venv/bin/python3 -m tools.research.knowledge_map query O2A
  venv/bin/python3 -m tools.research.knowledge_map query CameraProfileServiceIf
  ```
- Static disassembly and ELF relocation/GOT/RTTI resolution: Capstone 5.0.7 Thumb-2/ARM decode and ELF32 `.rel.plt` / `.rel.dyn` / `.dynsym` / `.dynstr` inspection in `artifacts/analysis/re_o2a_8exports.py` and `artifacts/analysis/re_o2a_8exports_v2.py`.

## 2. `CameraProfileServiceIf` exports (`O2A`)

Both exports are 12-byte Thumb-2 tail-call thunks (`push {r7, lr}; add r7, sp, #0; pop.w {r7, lr}; b.w <target>`):

| Export | VAddr | Size | Target | PLT / MWF / OS Calls |
| --- | --- | ---: | --- | --- |
| `_ZN22CameraProfileServiceIf8activateEbh` | `0x003ca8ac` | 12 B | `0x003e32c8` | `dlopen`, `dlsym`, `dlclose`, `BackupManager::Bkup_Read`, `MWF::EventWrapper::{C1,SetSendId,SendAndRecv,D1}` |
| `_ZN22CameraProfileServiceIf12get_listInfoEhPNS_8ListInfoE` | `0x003ca8e8` | 12 B | `0x003e3420` | `MWF::EventWrapper::{C1,SetSendId,SendAndRecv,D1}`, `memcpy` |

### `_ZN22CameraProfileServiceIf8activateEbh` (`0x003ca8ac` -> `0x003e32c8`)
- `0x003e32c8` checks `r0` (`bool activate`):
  - If `r0 == 0`: tail-calls `0x003e30b4`, which loads the shared-library handle at GOT slot `0x0136ee40` (`0x0136a320 + 0x4b20`), resolves `infra_cameraProfile_exit` via `dlsym` (PLT `0x00101a2c`), calls it if non-null, calls `dlclose` (PLT `0x001012c8`), and clears `0x0136ee40` to `0`.
  - If `r0 != 0`: moves `r1` (`uint8_t`) into `r0` and tail-calls `0x003e30e8`. `0x003e30e8` closes any prior handle via `0x003e30b4`, calls `dlopen("libInfraCameraProfile.so", 1)` (PLT `0x00102930`), stores the handle at `0x0136ee40`, resolves and calls `infra_cameraProfile_init`, constructs `MWF::EventWrapper` (PLT `0x000ff8f4`), reads backup keys `0x01070a03`, `0x010704fd`, and `0x01070c11` via `BackupManager::Bkup_Read` (PLT `0x000fef48`), selects command ID `0x100c` or `0x1001` in `[r7, #0]` of a `0x28`-byte request buffer, sets target ID `0x015b043c` via `MWF::EventWrapper::SetSendId` (PLT `0x00101168`), and calls `MWF::EventWrapper::SendAndRecv(req, 0x28, nullptr, 0)` (PLT `0x00101794`) before destroying the `EventWrapper` (PLT `0x000feeb4`).

### `_ZN22CameraProfileServiceIf12get_listInfoEhPNS_8ListInfoE` (`0x003ca8e8` -> `0x003e3420`)
- `0x003e3420` zeroes an 18-byte (`0x12`) local `ListInfo` struct via `0x003e2f76` (`[0..17] = 0`), checks service status via `0x003e32e8` (which queries `0x003e2f90` and maps codes `0..2` or returns `7`), and on `0`:
  - Constructs `MWF::EventWrapper` (PLT `0x000ff8f4`), sets `SetSendId(0x015b043c)` (PLT `0x00101168`), populates a `0x28`-byte request buffer with command ID `0x1004` (`[r7, #0]`), `1` (`[r7, #4]`), `idx` (`uint8_t`, `[r7, #0xc]`), and output pointer `r7 + 0x28` (`[r7, #0x10]`), and invokes `MWF::EventWrapper::SendAndRecv(req, 0x28, nullptr, 0)` (PLT `0x00101794`).
  - On `SendAndRecv == 0` and `[r7, #8] == 0`, copies 2 header bytes (`[r7, #0x28..0x29]`) and 15 payload bytes (`0x0f` from `r7 + 0x37`) into the local `ListInfo` buffer, maps the result via `0x003e3314` (table for `0..9`, else `7`), destroys `EventWrapper` (PLT `0x000feeb4`), and copies `0x12` bytes to `ListInfo* out` (`r1`).

## 3. Six `Model*ToInstance` export factories (`O2A`)

All six factories share the standard `Model*` factory prologue/epilogue (`operator new` PLT `0x000fd974`, constructor call, `str r5, [r4, #0x20]`, landing pad `operator delete` PLT `0x000fef74` + `__cxa_end_cleanup` PLT `0x000fee50`):

| Export | VAddr | Size | `new` size | Constructor | GOT slot (`R_ARM_RELATIVE`) | Vtable group `V` | RTTI name |
| --- | --- | ---: | ---: | --- | --- | --- | --- |
| `ModelExternalInputToInstance` | `0x00550a2c` | 34 B | `0x90` | `0x00550a04` | `0x0136f8f0` | `0x013458f0` | `18ModelExternalInput` |
| `ModelFirmupExtDvdToInstance` | `0x00551b78` | 34 B | `0x90` | `0x00551b50` | `0x0136e058` | `0x01345968` | `17ModelFirmupExtDvd` |
| `ModelFocusToInstance` | `0x00553050` | 36 B | `0x2c0` | `0x00552ffc` | `0x01370b00` | `0x013459d0` | `10ModelFocus` |
| `ModelFocusRevisionToInstance` | `0x00554144` | 34 B | `0xb0` | `0x0055411c` | `0x0136db8c` | `0x01345ac8` | `18ModelFocusRevision` |
| `ModelFormatToInstance` | `0x00556990` | 34 B | `0xdc` | `0x00556968` | `0x01373d5c` | `0x01345bb0` | `11ModelFormat` |
| `ModelFtpConnectToInstance` | `0x0055a4ac` | 36 B | `0x1e8` | `0x0055a42c` | `0x0136cf54` | `0x01345c18` | `15ModelFtpConnect` |

- Each constructor calls the base constructor `0x003fe58c` and installs two vptrs from `V`: `[this+0x00] = V + 8` and `[this+0x24] = V + 0x5c`.
- `ModelExternalInput` (`0x00550a04`), `ModelFirmupExtDvd` (`0x00551b50`), `ModelFocusRevision` (`0x0055411c`), and `ModelFormat` (`0x00556968`) perform no additional field initialization beyond the base constructor and vptr stores.
- `ModelFocus` (`0x00552ffc`) additionally initializes four embedded subobjects: `+0x84` via `0x00552da4` (zeroing 3 regions and setting fields `+0x40=3`, `+0x44=4`, `+0x7c=2`), `+0x228` via `0x00552dec`, `+0x294` via `0x00552e12` (`-1, -1, -1` + 3 zero bytes), and `+0x2b4` via `0x00552fec` (`0x00552fde`).
- `ModelFtpConnect` (`0x0055a42c`) zeroes `[this+0x84..0xa4]` and `[this+0x1c0..0x1e4]`, and initializes embedded subobject `[this+0x1a8]` via `0x0035aa40` (`0x0035aa32`).

## 4. Assumptions and open boundaries

- No original instructions were executed; all eight items are graded `DECOMPILED` only (not `SPEC_READY`).
- The `r1` argument stored at `[obj+0x20]` is inferred to be `ModelManager*` from E8526/E8570; no runtime caller of the factories was traced.
- Runtime behavior of `libInfraCameraProfile.so` (`infra_cameraProfile_init`/`exit`) and the receiver of `MWF::EventWrapper::SetSendId(0x015b043c)` are outside `libObj.so` and remain open.

## 5. Shard effect

In `docs/libobj-map/shards/O2A_model_camera_media.json`:
- The 8 exports above move `LOCATED -> DECOMPILED` with `evidence: ["E8571"]`.
- `functions` counts update from `located: 120, decompiled: 64` to `located: 112, decompiled: 72` (`0 + 112 + 72 + 4 = 188 == total`).
