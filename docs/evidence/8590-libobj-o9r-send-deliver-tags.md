# E8590 — `O9R` `ObjConverter` MonCmd send/deliver/notify tag contracts

Seven `UNMAPPED` `[TAG]` entries in shard `O9R` ([O9R_residue.json](../libobj-map/shards/O9R_residue.json)) — `0-3` (`0x01077082`), `0-A` (`0x01077061`), `1-8` (`0x01076fea`), `GPS` (`0x01076f8f`, 2 occurrences), `Rotate` (`0x01076f8f`, 2 occurrences), `RotateImageSize` (`0x01076f8f`), and `RotateSize` (`0x01077007`) — all belong to a single 12-byte-per-entry `MonCmd` subcommand table in `.data.rel.ro` (`0x0135356c..0x013535cc`, null-terminated at `0x013535cc`) for `ObjConverter` (`ObjConverterParse.cpp`). Static Thumb-2 disassembly of the five handlers (`SndCmd`, `SndNotify`, `SndCnvInfo`, `SndReqDel`, `SndDel`) and `IdChange` advances all seven tags from `UNMAPPED` to `DECOMPILED`.

## 1. Inputs and tools

| Item | Value |
| --- | --- |
| Firmware updater | `/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe` |
| Target binary | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so` |
| `libObj.so` SHA-256 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` (`20,860,436` B, ELF32 ARM LE) |
| Local index | `artifacts/analysis/libobj-map/libobj_map.sqlite` (built via `tools.research.libobj_indexer`) |
| Knowledge map queries | `0x01076f8f`, `SendEventCommand`, `RotateImageSize` (all returned no prior entry) |

Commands run:

```sh
venv/bin/python -m tools.research.libobj_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so \
  --out artifacts/analysis/libobj-map
venv/bin/python -m tools.research.knowledge_map query 0x01076f8f
venv/bin/python -m tools.research.knowledge_map query SendEventCommand
venv/bin/python -m tools.research.knowledge_map query RotateImageSize
```

## 2. Subcommand table layout and dispatchers

Each `.data.rel.ro` record in `0x0135356c..0x013535cc` is 12 bytes: `{uint32_t name_va, uint32_t handler_thumb_va, uint32_t usage_va}`. Every handler is an unexported Thumb-2 internal function (listed in `.ARM.exidx` under `O9R`) that looks up the active `ObjConverter` instance from a 3-slot `.bss` pointer array (`GOT+0x8df0`, `0x01373110`) indexed by a `.bss` ID word (`GOT+0x5e88`, `0x013701a8`, updated by `IdChange` `0x009bcf58` for `0..2`).

| Subcommand | `.data.rel.ro` entry | Handler VA (Thumb) | Tags covered | `MWF::ObjMsg` (`obj`, `cmd`) | Dispatch |
| --- | --- | --- | --- | --- | --- |
| `ver` | `0x0135356c` | `0x009bcef8` (`+1`) | — | — | `Version::PrintVersion(0x10)` |
| `Info` | `0x01353578` | `0x009bcebc` (`+1`) | — | — | `0x009b8160` |
| `SndCnvInfo` | `0x01353584` | `0x009bcd4c` (`+1`) | `Rotate`, `RotateImageSize`, `GPS` (1/2) | `(0x200c, 0x1002)` | `0x009b8940` |
| `SndDel` | `0x01353590` | `0x009bcfd0` (`+1`) | `1-8` | `(0x200c, 0x1000)` | `SendPinCommand` (`0x009bf394`, `0x1002`) |
| `SndReqDel` | `0x0135359c` | `0x009bc94c` (`+1`) | `Rotate`, `RotateSize`, `GPS` (2/2) | `(0x200c, 0x1001)` + `(0x3a48, 0x10000002)` | `SendPinCommand` (`0x009bf394`, `0x2002`) / `0x009b8930` |
| `SndNotify` | `0x013535a8` | `0x009bc5b8` (`+1`) | `0-A` | `(0x200c, 0x2000..0x2008 / 0x1003..0x1004)` | `SendPinCommand` (`0x009bf394`, `0x1003`) |
| `IdChange` | `0x013535b4` | `0x009bcf58` (`+1`) | — | — | Updates `.bss` active ID (`0..2`) |
| `SndCmd` | `0x013535c0` | `0x009bc4bc` (`+1`) | `0-3` | `(0x3a48, cmd_id)` | `0x009b8930` |

### 2.1 Shared dispatch helpers

- **`0x009b8930`:** Reads `MWF::ObjIf*` at `[obj + 0x18]` and calls `vtable[3]` (`+0x0c`) with `(obj_if, msg)`.
- **`0x009b8940`:** Checks `uint8_t [obj + 0xcb]`. When zero, calls `0x009b3c6c`; when non-zero, enqueues the message onto `MWF::ObjMsgQueue` at `obj + 0x140` (`0x000fcf94` PLT), constructs `MWF::ObjMsg(0x3a48, 0x10000003)` (`0x000fff98` PLT), sends it through `[obj + 0x18]->vtable[3]`, logs via `MonCtrl::ConPrintfMessage` (`0x001036dc` PLT) on `[obj + 0x13c]`, and sets `byte [obj + 0xcb] = 1`.
- **`SendPinCommand` (`0x009bf394`):** Calls `MWF::ObjPin::SetStatus(pin, 2)` (`0x000ff670` PLT) and `MWF::ObjPin::Send(pin, msg_id, msg)` (`0x001005f4` PLT) for `msg_id` in `{0x1000, 0x1001, 0x1002, 0x1003, 0x2002}`.

## 3. Handler contracts

### 3.1 `SndCmd` (`0x009bc4bc`, `0-3`)

- Requires `argc == 2` and matches `argv[1]` with `StrUtil::StrICmp` (`0x0010135c` PLT):
  - `'0'` -> `0x20000002`
  - `'1'` -> `0x1000000d`
  - `'2'` -> `0x10000003` (also sets `byte [obj + 0xcb] = 1`)
  - `'3'` -> `0x10000009`
  - Any other value -> `0`.
- Constructs `MWF::ObjMsg(0x3a48, cmd_id)`, dispatches via `0x009b8930`, and returns `1`.

### 3.2 `SndNotify` (`0x009bc5b8`, `0-A`)

- Requires `argc == 2` and matches `argv[1]` via `StrUtil::StrICmp` against `'0'..'9'` and `'A'`, constructing `MWF::ObjMsg(0x200c, sub_id)`:
  - `'0'..'4'` -> `sub_id = 0x2000..0x2004` (no parameters)
  - `'5'` -> `0x2005`, `uint32` (`Type 8`, `0x0010338c` PLT) param `0x2001 = 1`
  - `'6'` -> `0x2006`, `uint32` (`Type 8`) param `0x2001 = 1`
  - `'7'` -> `0x2007`, `uint32` (`Type 8`) param `0x1000 = 0`, and `AddParam(0x2000, nullptr)` (`0x0010303c` PLT)
  - `'8'` -> `0x2008` (no parameters)
  - `'9'` -> `0x1003` (no parameters)
  - `'A'` -> `0x1004` (no parameters)
- Dispatches via `SendPinCommand(obj, [obj + 0x11c], 0x1003, &msg)` (`0x009bf394`) and returns `1`.

### 3.3 `SndCnvInfo` (`0x009bcd4c`, `Rotate`, `RotateImageSize`, `GPS`)

- Requires `argc == 6`: `argv[1]` = size (`'0'..'4' -> 0..4`, else `0xff`), and `argv[2..5]` parsed as single-character integers via `StrUtil::StrChar2Int` (`0x001041ac` PLT) and normalized to `0/1` for `Rotate`, `RotateImageSize`, `Exif`, and `GPS`.
- Constructs `MWF::ObjMsg(0x200c, 0x1002)`, adds `uint32` (`Type 8`) param `0x1084 = 0`, and packs an 8-byte `MWF::Struct` (`0x001023d8` PLT, `size=8, count=1`) as param `0x1008`:

| Offset | Size | Field |
| --- | --- | --- |
| `+0x00` | `4` | `size` (`0..4` or `0xff`) |
| `+0x04` | `1` | `rotate` (`0` or `1`) |
| `+0x05` | `1` | `rotate_image_size` (`0` or `1`) |
| `+0x06` | `1` | `exif` (`0` or `1`) |
| `+0x07` | `1` | `gps` (`0` or `1`) |

- Dispatches via `0x009b8940` and returns `1`.

### 3.4 `SndReqDel` (`0x009bc94c`, `Rotate`, `RotateSize`, `GPS`)

- Builds `MWF::ObjMsg(0x200c, 0x1001)` and dispatches via `SendPinCommand(obj, [obj + 0x10c], 0x2002, &msg)`:
  - **`argc == 4` (`[Handle] [Size] [Num]`):** Parses `argv[1]` (`Handle`, hex via `StrUtil::StrHexToUInt32` `0x000ff140` PLT), `argv[2]` (`Size`, `StrChar2Int`), `argv[3]` (`Num`, hex). Adds `uint32` `0x1081 = Num`, `uint32[]` (`Type 38`, `0x00101f34` PLT) `0x107e` (`Num` copies of `Handle`), `uint32[]` `0x1080` (`1..Num`), and `uint32` `0x1009 = Size`. After `SendPinCommand`, sets `byte [obj + 0xcb] = 1` and sends `MWF::ObjMsg(0x3a48, 0x10000002)` via `0x009b8930`.
  - **`argc == 8` (`[Handle] [Size] [Rotate] [RotateSize] [Exif] [GPS] [Num]`):** Loops `Num` times (`argv[7]`, hex), building per-item arrays (`uint32[]` `Type 38` and `bool[]` `Type 39` `0x00103164` PLT) with `uint32` `0x1081 = 1`: `0x107e` (`Handle`), `0x1080` (`1..Num`), `0x100a` (`Size`), `0x100b` (`Rotate`), `0x1082` (`RotateSize`), `0x100c` (`Exif`), and `0x100d` (`GPS`).

### 3.5 `SndDel` (`0x009bcfd0`, `1-8`)

- Requires `argc == 2`, parsing `argv[1]` as `count` via `StrUtil::StrChar2Int` (`0x001041ac` PLT).
- Builds `MWF::ObjMsg(0x200c, 0x1000)` with `uint32` `0x1081 = count`, 16 `ParamArray_Template` arrays (`uint32[]` `Type 38` on `0x1001`, `0x107e`, `0x1080`, `0x1003..0x1006`, `0x1083`, `0x1015..0x1017`, `0x101a..0x101c`; `uint16[]` `Type 43` `0x000ff0f0` PLT on `0x1014`, `0x1019`), two `MWF::Struct` parameters (`0x1008` of `0x90` bytes, `0x103c` of `0x0a` bytes), and a 44-byte `char[]` (`Type 35` `0x001002f4` PLT) `0x105c` filename constructed from a template stem plus `StrUtil::StrInt2Char(count)` (`0x00100c7c` PLT).
- Dispatches via `SendPinCommand(obj, [obj + 0x11c], 0x1002, &msg)` and returns `1`.

## 4. Assumptions, limits, and open questions

- **Static disassembly ceiling (`HOBJ03`):** All seven tags are marked `DECOMPILED`, not `SPEC_READY`. No Unicorn execution replay was run against `libObj.so` for these `MonCmd` handlers.
- **Unmapped internal functions:** The `ObjConverter` handler functions remain unexported internal functions in `O9R`; `O9R` `functions` counts are unchanged.
- **Open:** Receiver-side `ObjConverter` message and pin handlers for `0x200c/{0x1000..0x1004, 0x2000..0x2008}` and `0x3a48/{0x10000002, 0x10000003, 0x10000009, 0x1000000d, 0x20000002}` and their downstream `libmpr.so` / codec calls remain unmapped.
