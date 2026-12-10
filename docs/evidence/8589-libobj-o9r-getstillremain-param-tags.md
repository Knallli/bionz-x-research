# E8589 — `O9R` `GetStillRemain` parameter tags and `ObjCntMgr` (`0x3700/0x1031`) receiver contract

Nine `UNMAPPED` `[TAG]` entries in shard `O9R` (`docs/libobj-map/shards/O9R_residue.json`) — `CropType` (`0x0101ce81`, 5 occurrences), `DimensionType` (`0x0101ce81`, 5 occurrences), `DualRecSize` (`0x0101cf5a`, 1 occurrence), `FileFormat` (`0x0101ce81`, 5 occurrences), `JpgQuqlity` (`0x0101ce81`, 5 occurrences), `MovieAspect` (`0x0101cf5a`, 1 occurrence), `PanoramaDirection` (`0x0101cee9`, 1 occurrence), `PanoramaSize` (`0x0101cee9`, 1 occurrence), and `PbCapSize` (`0x0101d021`, 1 occurrence) — belong to the `GetStillRemain` `MonCmd` subcommand usage strings (`.data.rel.ro` table `0x01355c60..0x01355c9c`, sender side documented in [E8504](8504-libobj-o2c-getstillremain.md)) and map directly to the `MWF::ObjMsg(0x3700, 0x1031)` parameter contract decoded here on the receiver side in `ObjCntMgr` (`RTTI` `9ObjCntMgr`, vtable `0x01356010`). Static Thumb-2 disassembly advances all nine tags from `UNMAPPED` to `DECOMPILED`.

## 1. Inputs and tools

| Item | Value |
| --- | --- |
| Firmware updater | `/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe` |
| Target binary | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so` |
| `libObj.so` SHA-256 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` (`20,860,436` B, ELF32 ARM LE) |
| Local index | `artifacts/analysis/libobj-map/libobj_map.sqlite` (built via `tools.research.libobj_indexer`) |
| Disassembly | Capstone 5.0.7 (`CS_ARCH_ARM`, `CS_MODE_THUMB`) over ELF sections `.text`, `.rodata`, `.data.rel.ro`, `.rel.plt`, `.dynsym` |

Commands run:

```sh
python3 -m tools.research.libobj_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so \
  --out artifacts/analysis/libobj-map
python3 -m tools.research.knowledge_map query 0x0101ce81
python3 -m tools.research.knowledge_map query MovieAspect
python3 -m tools.research.knowledge_map query DimensionType
python3 -m tools.research.knowledge_map query O9R
```

## 2. `.rodata` tag locations and `.data.rel.ro` subcommand table

In `.rodata` (`0x00e39c88..0x0118ed8a`), the bracketed tag tokens appear in the five `GetStillRemain` `MonCmd` short usage strings (`0x0101ce81`, `0x0101cee9`, `0x0101cf5a`, `0x0101cfcd`, `0x0101d021`) and their paired detailed usage blocks (`0x0101bd27`, `0x0101bf07`, `0x0101c058`, `0x0101c295`, `0x0101c4e3`). Each 12-byte `.data.rel.ro` record `{name_va, handler_thumb_va, usage_va}` in `0x01355c60..0x01355c9c` references one short usage string:

| `.data.rel.ro` entry | Subcommand handler (Thumb) | Usage `.rodata` VA | Mode (`0x1067`) | `O9R` tags in usage string |
| --- | --- | --- | ---: | --- |
| `0x01355c60` | `0x00885b80` (`+1`) | `0x0101ce81` | `0` | `JpgQuqlity`, `FileFormat`, `CropType`, `DimensionType` |
| `0x01355c6c` | `0x00885960` (`+1`) | `0x0101cee9` | `1` | `JpgQuqlity`, `FileFormat`, `CropType`, `DimensionType`, `PanoramaDirection`, `PanoramaSize` |
| `0x01355c78` | `0x008856ec` (`+1`) | `0x0101cf5a` | `3` | `JpgQuqlity`, `FileFormat`, `CropType`, `DimensionType`, `DualRecSize`, `MovieAspect` |
| `0x01355c84` | `0x00885624` (`+1`) | `0x0101cfcd` | `4` | `JpgQuqlity`, `FileFormat`, `CropType`, `DimensionType` |
| `0x01355c90` | `0x008854b4` (`+1`) | `0x0101d021` | `5` | `JpgQuqlity`, `FileFormat`, `CropType`, `DimensionType`, `PbCapSize` |

Note: `JpgQuqlity` is the literal tag spelling in `.rodata` (mapped to `MWF::ObjMsg` parameter ID `0x105c`). As documented in [E8504](8504-libobj-o2c-getstillremain.md), the five handlers parse arguments via shared parser `0x0088516c` and dispatch `MWF::ObjMsg(0x3700, 0x1031)` via `MWF::ObjIf::IssueCommandAsync` (`0x000fd9b8`) to the `MWF::ObjIf` returned by vtable `+0x3c` of the selected `.bss` slot in `0x01425344[*(0x01425334)]`.

## 3. Receiver-side contract: `ObjCntMgr` (`0x0087b4f0`, `0x3700/0x1031`)

Static disassembly of internal `.ARM.exidx` function `0x0087b4f0` (`ObjCntMgr`, vtable `0x01356010`, RTTI `0x01356624` `9ObjCntMgr`) shows the receiver for `MWF::ObjMsg(0x3700, 0x1031)`:

1. `0x0087b506` calls `MWF::ObjMsg::GetMessageId()` (`0x00102690` PLT) and dispatches `0x1031` at `0x0087b64a` (`beq.w 0x87c33a`).
2. `0x0087c33a..0x0087c48a` zeroes a 32-byte (`0x20`) parameter struct at `[r7+0x24..r7+0x44)` and reads `uint32` (`MWF::Param::Type 8`) parameters via `MWF::ObjMsg::GetParam(uint32, MWF::Param::Type)` (`0x001000f0` PLT) and `MWF::ParamStd_Template<uint32, Type 8>::GetValue()` (`0x000fe20c` PLT):

| Struct offset | Param ID | Tag / Role | Required | Modes |
| --- | --- | --- | --- | --- |
| `+0x00` (`[r7+0x24]`) | `0x1067` | Mode (`0`=Still, `1`=Panorama, `3`=Movie, `4`=Golfshot, `5`=PBCap) | Yes | All |
| `+0x04` (`[r7+0x28]`) | `0x105c` | `JpgQuqlity` (JPEG quality) | Yes | All |
| `+0x08` (`[r7+0x2c]`) | `0x1084` | Raw quality | Yes | All |
| `+0x0c` (`[r7+0x30]`) | `0x105d` | `FileFormat` | Yes | All |
| `+0x10` (`[r7+0x34]`) | `0x106d` | `CropType` (defaults to `0` if absent) | No | All |
| `+0x14` (`[r7+0x38]`) | `0x106e` | `DimensionType` (defaults to `0` if absent) | No | All |
| `+0x18` (`[r7+0x3c]`) | `0x1002` / `0x1068` / `0x1070` / `0x106f` | `StillSize` (`0`) / `PanoramaDirection` (`1`) / `DualRecSize` (`3`) / `PbCapSize` (`5`) | Yes (`0,1,3,5`) | Mode-specific |
| `+0x1c` (`[r7+0x40]`) | `0x105b` / `0x1069` / `0x1071` | `StillAspect` (`0`) / `PanoramaSize` (`1`) / `MovieAspect` (`3`) | Yes (`0,1,3`) | Mode-specific |

3. **Error path (`0x0087c48e..0x0087c52c`):** If a required parameter is missing, `0x0087c4b4` constructs `MWF::ObjMsg(0x3700, 0x1032)` (`0x000fff98` PLT), adds `0x1001 = 2` (`int32`, `Type 7`), `0x1057` (`[r7+0x80]`, initialized from `[this+0x58]`), and `0x1010 = 0` (`uint32`, `Type 8`), and sends the reply via `[this+0x04]->vtable[+0x0c]`.
4. **Success path (`0x0087e894..0x0087e8b6` -> `0x0087c49a..0x0087c4b0`):** Packs the 8-word struct into `(r1, r2, r3)` + 5 stack words and invokes `ObjCntMgr` vtable slot `+0x8c` (`0x0135609c` -> `0x008b39ac`, which switches on `Mode` `0..5` via `tbb` at `0x008b39ee` to validate/log all fields). It then calls `0x008b482c([this+0x50], 0x10, 0xff, 0)` and `0x008b4970([this+0x50], param_struct)`, where `0x008b4970` copies the 32-byte struct (`ldm`/`stm` x2) into `[subobj+0xb8 .. +0xd8)`.

## 4. Assumptions, limits, and open questions

- **Static disassembly ceiling (`HOBJ03`):** All nine tags are marked `DECOMPILED`, not `SPEC_READY`. No Unicorn execution replay was run against `libObj.so`.
- **Unmapped internal functions:** `0x0087b4f0`, `0x008b39ac`, `0x008b482c`, and `0x008b4970` are unexported internal `.ARM.exidx` functions in `O9R`; `O9R` `functions` counts are unchanged.
- **Open:** How the `[this+0x50]` state-machine handler for event `0x10` consumes `[subobj+0xb8..+0xd8)` to compute remaining shot/recording capacity, and how `MovieAspect` (`0x1071`), `DualRecSize` (`0x1070`), and `CropType` (`0x106d`) interact with `ModelMovieRec` / `InfMovieEncoder` Open Gate dimension handoffs.
