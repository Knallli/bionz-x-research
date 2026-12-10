# E8589 — `O9R` `ObjConverter` `OCNV` MonCmd tag contracts

Seven `UNMAPPED` `[TAG]` entries in shard `O9R` (`docs/libobj-map/shards/O9R_residue.json`) — `0-3` (`0x01077082`), `0-A` (`0x01077061`), `1-8` (`0x01076fea`), `GPS` (`0x01076f8f`, 2 occurrences), `Rotate` (`0x01076f8f`, 2 occurrences), `RotateImageSize` (`0x01076f8f`), and `RotateSize` (`0x01077007`) — all originate from the `OCNV` `MonCmd` subcommand usage strings in `.rodata` (`0x01076f8f..0x01077098`), paired with the 7-entry `.data.rel.ro` `MonLib::s_cmd` table at `0x0135b578..0x0135b5cb` (null-terminated at `0x0135b5cc`) registered by `ObjConverter_RegisterCommand` (`0x009b6abc` -> `0x009bd83c`). Static Thumb-2 disassembly of the subcommand handlers advances all seven tags from `UNMAPPED` to `DECOMPILED`.

## 1. Inputs and tools

| Item | Value |
| --- | --- |
| Firmware updater | `/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe` |
| Target binary | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so` |
| `libObj.so` SHA-256 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` (`20,860,436` B, ELF32 ARM LE) |
| Local index | `artifacts/analysis/libobj-map/libobj_map.sqlite` (built via `tools.research.libobj_indexer`) |
| Knowledge map queries | `ObjConverter`, `SetDisableTargetMedia`, `RotateImageSize`, `0x0101ce81` (`ObjConverter` returned `E8556` on `ObjConverterUtil::JpgCnvInfo`; the `OCNV` MonCmd tags had no prior entry) |

Commands run:

```sh
./venv/bin/python -m tools.research.libobj_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so \
  --out artifacts/analysis/libobj-map
./venv/bin/python -m tools.research.knowledge_map query ObjConverter
./venv/bin/python -m tools.research.knowledge_map query RotateImageSize
```

## 2. `OCNV` registration and subcommand table (`0x0135b578`)

- `ObjConverter_RegisterCommand` (`0x009b6abc`, 12 B) calls `0x009bd83c`, which registers `"OCNV"` (`0x01076f5e`) via `MonLib::MonCmdAdd` (`0x000ffa48` PLT) with dispatcher `0x009bc499` (`0x009bc498|1`, 28 B) and calls `MonLib::MonFlgAdd` (`0x00101278` PLT).
- `0x009bc498` loads the `0x0135b578` table pointer from GOT slot `0x01372154` (`_GLOBAL_OFFSET_TABLE_ + 0x7e34`) and tail-calls `MonLib::MonCmdParseSubCmd(table, argc - 1, argv + 1)` (`0x00103f20` PLT).
- Every subcommand handler resolves the active `ObjConverter` instance from the global pointer array at GOT+`0x8df0` (`0x01373110`) indexed by the active ID word at GOT+`0x5e88` (`0x013701a8`, range `0..2` set by `IdChange` `0x009bcf58`).

| Subcommand | `.data.rel.ro` entry | Handler VA (Thumb) | Associated `O9R` tag(s) | `MWF::ObjMsg` (`obj`, `cmd`) | Dispatch |
| --- | --- | --- | --- | --- | --- |
| `Info` | `0x0135b578` | `0x009bcebc` (`+1`) | — | — | Calls `0x009b8160(inst)` |
| `SndCnvInfo` | `0x0135b584` | `0x009bcd4c` (`+1`) | `Rotate` (1/2), `RotateImageSize`, `GPS` (1/2) | `(0x200c, 0x1002)` | `0x009b8940(inst, &msg)` |
| `SndDel` | `0x0135b590` | `0x009bcfd0` (`+1`) | `1-8` | `(0x200c, 0x1000)` | `0x009bf394(inst, [inst+0x11c], 0x1002, &msg)` |
| `SndReqDel` | `0x0135b59c` | `0x009bc94c` (`+1`) | `Rotate` (2/2), `RotateSize`, `GPS` (2/2) | `(0x200c, 0x1001)` (+ `(0x3a48, 0x10000002)` on `argc == 4`) | `0x009bf394(inst, [inst+0x10c], 0x2002, &msg)` |
| `SndNotify` | `0x0135b5a8` | `0x009bc5b8` (`+1`) | `0-A` | `(0x200c, 0x2000..0x2008 / 0x1003 / 0x1004)` | `0x009bf394(inst, [inst+0x11c], 0x1003, &msg)` |
| `IdChange` | `0x0135b5b4` | `0x009bcf58` (`+1`) | — | — | Updates `[0x013701a8]` (`0..2`) |
| `SndCmd` | `0x0135b5c0` | `0x009bc4bc` (`+1`) | `0-3` | `(0x3a48, 0x20000002 / 0x1000000d / 0x10000003 / 0x10000009 / 0)` | `0x009b8930(inst, &msg)` |

### 2.1 `SndCnvInfo` (`0x009bcd4c`, `Rotate`, `RotateImageSize`, `GPS`)

- Requires `argc == 6` (`Size`, `Rotate`, `RotateImageSize`, `Exif`, `GPS`).
- Parses `argv[1]` (`Size`) via `StrUtil::StrICmp` (`0x0010135c` PLT) for `"0"`..`"4"` (mapping to `0..4`, else `0xff`; note that the usage string mentions `0-3` while the handler also accepts `"4"`).
- Parses `argv[2..5]` via `StrUtil::StrChar2Int` (`0x001041ac` PLT) into four non-zero booleans (`uint8_t`).
- Builds `MWF::ObjMsg(0x200c, 0x1002)` (`0x000fff98` PLT) with:
  - `PARAMID 0x1084`: `ParamStd_Template<uint32_t, Type 8>(0)`
  - `PARAMID 0x1008`: `MWF::Struct` (`0x001023d8` PLT, 8 bytes, count 1): `{ uint32_t size; uint8_t rotate; uint8_t rotate_image_size; uint8_t exif; uint8_t gps; }`
- Dispatches via `0x009b8940(inst, &msg)` (if `[inst+0xcb]` is zero calls `0x009b3c6c`, otherwise enqueues to `MWF::ObjMsgQueue` at `inst+0x140` and sends `(0x3a48, 0x10000003)` to `[inst+0x18]`).

### 2.2 `SndDel` (`0x009bcfd0`, `1-8`)

- Requires `argc == 2`; parses `N = StrUtil::StrChar2Int(argv[1][0])`.
- Builds `MWF::ObjMsg(0x200c, 0x1000)` with `PARAMID 0x1081` (`uint32_t N`) and 16 `ParamArray_Template` vectors of length `N` (`Type 38` `uint32_t[]` for IDs `0x1001`, `0x107e`, `0x1080`, `0x1003..0x1006`, `0x1083`, `0x101a..0x101c`; `Type 43` `uint16_t[]` for IDs `0x1014`, `0x1019`; plus `0x1015..0x1017` `uint32_t[]`).
- Dispatches via `0x009bf394(inst, [inst+0x11c], 0x1002, &msg)`.

### 2.3 `SndReqDel` (`0x009bc94c`, `Rotate`, `RotateSize`, `GPS`)

- Supports two `argc` forms:
  - `argc == 4` (`Handle`, `Size`, `Num`): parses `Num` (`argv[3]`) and `Handle` (`argv[1]`) via `StrUtil::StrHexToUInt32` (`0x000ff140` PLT) and `Size` (`argv[2]`) via `StrChar2Int`; sends `MWF::ObjMsg(0x200c, 0x1001)` with `0x1081 = Num`, `0x107e = handle[Num]`, `0x1080 = 1..Num`, `0x1009 = Size` via `0x009bf394(inst, [inst+0x10c], 0x2002, &msg)`, then sets `[inst+0xcb] = 1` and sends `(0x3a48, 0x10000002)` via `0x009b8930`.
  - `argc == 8` (`Handle`, `Size`, `Rotate`, `RotateSize`, `Exif`, `GPS`, `Num`): loops `Num` times, sending per-item `MWF::ObjMsg(0x200c, 0x1001)` with 1-element arrays `0x1081 = 1`, `0x107e = Handle`, `0x1080 = idx (1..Num)`, `0x100a = Size`, and `Type 39` `bool[]` flags `0x100b` (`Rotate`), `0x1082` (`RotateSize`), `0x100c` (`Exif`), `0x100d` (`GPS`) via `0x009bf394(inst, [inst+0x10c], 0x2002, &msg)`.

### 2.4 `SndNotify` (`0x009bc5b8`, `0-A`)

- Requires `argc == 2`; matches `argv[1]` case-insensitively against `"0"`..`"9"` and `"A"`:
  - `"0"`..`"4"` -> `MWF::ObjMsg(0x200c, 0x2000..0x2004)`
  - `"5"`, `"6"` -> `MWF::ObjMsg(0x200c, 0x2005 / 0x2006)` + `PARAMID 0x2001` (`uint32_t 1`)
  - `"7"` -> `MWF::ObjMsg(0x200c, 0x2007)` + `PARAMID 0x1000` (`uint32_t 0`) + `PARAMID 0x2000` (`NULL`)
  - `"8"` -> `MWF::ObjMsg(0x200c, 0x2008)`
  - `"9"` -> `MWF::ObjMsg(0x200c, 0x1003)`
  - `"A"` -> `MWF::ObjMsg(0x200c, 0x1004)`
- Dispatches via `0x009bf394(inst, [inst+0x11c], 0x1003, &msg)`.

### 2.5 `SndCmd` (`0x009bc4bc`, `0-3`)

- Requires `argc == 2`; matches `argv[1]` against `"0"`..`"3"`:
  - `"0"` -> `MWF::ObjMsg(0x3a48, 0x20000002)`
  - `"1"` -> `MWF::ObjMsg(0x3a48, 0x1000000d)`
  - `"2"` -> sets `[inst+0xcb] = 1` and `MWF::ObjMsg(0x3a48, 0x10000003)`
  - `"3"` -> `MWF::ObjMsg(0x3a48, 0x10000009)`
  - unmatched -> `MWF::ObjMsg(0x3a48, 0)`
- Dispatches via `0x009b8930(inst, &msg)` (calls `(*[inst+0x18])->vtable[+0xc]`).

## 3. Assumptions, limits, and open questions

- **Static disassembly ceiling (`HOBJ03`):** All seven tags are marked `DECOMPILED`, not `SPEC_READY`. No Unicorn execution replay was run against `libObj.so` for these `OCNV` handlers.
- **Unmapped internal functions:** The `.ARM.exidx` handler functions remain unexported internal functions in `O9R`; `O9R` `functions` counts are not modified here.
- **Open:** Receiver-side `ObjConverter` message handlers for `0x200c/{0x1000..0x1004, 0x2000..0x2008}` and `0x3a48/{0x10000002, 0x10000003, 0x10000009, 0x1000000d, 0x20000002}` and downstream `libmpr.so` conversion/delivery calls remain open.
