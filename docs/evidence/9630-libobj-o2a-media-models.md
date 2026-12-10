# E9630 - libObj.so O2A media models: `ModelMediaExtStorage`, `ModelMediaFinalize`, `ModelMediaIptc`, and `ModelMediaPmbp`

Date: 2026-12-09. Offline static analysis of the packaged ILCE-6400 2.00 updater (`libObj.so`).
No camera, USB, or network access; no firmware code was executed.

Image: `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so`
- Size: `20,860,436` B
- SHA-256: `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` (checked with `shasum -a 256`)
- Format: ELF32 ARM little-endian shared object, load base `0x00000000` (all addresses below are ELF virtual addresses).

## Scope

This record promotes 8 `LOCATED` items in shard O2A ([O2A_model_camera_media.json](../libobj-map/shards/O2A_model_camera_media.json)) to `DECOMPILED`:

- 4 exports (`LOCATED -> DECOMPILED`):
  - `ModelMediaExtStorageToInstance` (`0x005dbca4`, 34 B)
  - `ModelMediaFinalizeToInstance` (`0x00606d14`, 34 B)
  - `ModelMediaIptcToInstance` (`0x00607298`, 34 B)
  - `ModelMediaPmbpToInstance` (`0x00607bd0`, 34 B)
- 4 tags (`LOCATED -> DECOMPILED`):
  - `M_MEDIA_EXT_STORAGE` (7 `.rodata` occurrences, 9 verified code xrefs across 3 `.ARM.exidx` spans)
  - `M_MEDIA_FINALIZE` (9 `.rodata` occurrences, 9 verified code xrefs across 6 `.ARM.exidx` spans)
  - `M_MEDIA_IPTC` (9 `.rodata` occurrences, 10 verified code xrefs across 5 `.ARM.exidx` spans)
  - `M_MEDIA_PMBP` (9 `.rodata` occurrences, 9 verified code xrefs across 6 `.ARM.exidx` spans)

Nothing is promoted to `SPEC_READY` (no original-code Unicorn replay was executed), `docs/libobj-map/denominators.json` is unchanged, and O2A function counts are unchanged (none of the 20 consumer spans are listed as separate O2A function rows).

## Commands

```bash
venv/bin/python -m tools.research.libobj_indexer build \
    firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libObj.so \
    --out artifacts/analysis/libobj-map
venv/bin/python -m tools.research.knowledge_map query ModelMediaFinalizeToInstance
venv/bin/python artifacts/analysis/disasm_o2a_mmedia.py
```

## Observations: Exports, Constructors, and Vtable Layouts

All four `*ToInstance` exports follow the same 34-byte Thumb-2 factory pattern: allocate via `operator new` (`_Znwj` PLT `0x000fd974`), invoke the class constructor, store incoming `r1` at `obj+0x20`, and return `obj` (with `__cxa_end_cleanup` landing pad via `_ZdlPv` PLT `0x000fef74` and `__cxa_end_cleanup` PLT `0x000fee50`).

| Export | Vaddr (size) | Alloc size | Ctor | Base ctor | GOT slot | Vtable base | Primary vptr (`[this]`) | Secondary vptr (`[this+0x24]`) | RTTI (`typeinfo`) |
| --- | --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| `ModelMediaExtStorageToInstance` | `0x005dbca4` (34 B) | `0xa8` (168 B) | `0x005dbc78` | `0x005d13f0` | `0x0137164c` | `0x013485c0` | `0x013485c8` (`+0x08`) | `0x01348780` (`+0x1c0`) | `0x01348788` (`20ModelMediaExtStorage`) |
| `ModelMediaFinalizeToInstance` | `0x00606d14` (34 B) | `0x84` (132 B) | `0x00606cec` | `0x003fe58c` | `0x0136ff50` | `0x0134b8b8` | `0x0134b8c0` (`+0x08`) | `0x0134b914` (`+0x5c`) | `0x0134b8a8` (`18ModelMediaFinalize`) |
| `ModelMediaIptcToInstance` | `0x00607298` (34 B) | `0x84` (132 B) | `0x00607270` | `0x003fe58c` | `0x01370b40` | `0x0134b930` | `0x0134b938` (`+0x08`) | `0x0134b98c` (`+0x5c`) | `0x0134b920` (`14ModelMediaIptc`) |
| `ModelMediaPmbpToInstance` | `0x00607bd0` (34 B) | `0x84` (132 B) | `0x00607ba8` | `0x003fe58c` | `0x01372ccc` | `0x0134bb70` | `0x0134bb78` (`+0x08`) | `0x0134bbcc` (`+0x5c`) | `0x0134bbd8` (`14ModelMediaPmbp`) |

Every class uses a `-0x24` (`0xffffffdc`) `this`-adjustment in its secondary vtable (for the `+0x24` interface subobject). `ModelMediaFinalize`, `ModelMediaIptc`, and `ModelMediaPmbp` inherit directly from `ModelBase` (`0x003fe58c`, typeinfo `0x0133e4d8`) and share a `0x84`-byte layout with a state byte at `this+0x82`. `ModelMediaExtStorage` inherits from `0x005d13f0` (`0xa8` bytes) with a 32-bit state field at `this+0xa4`.

## Observations: Tag Consumers and `MWF::ObjMsg` / `PrmObjMsg` Contracts

### 1. `M_MEDIA_EXT_STORAGE` (3 `.ARM.exidx` spans, 9 code xrefs)

- `0x005db908..0x005db950` (72 B): Reads `[this+0xa4]` and logs via `testmode_debugPrint` (PLT `0x000fe3c4` / tail `0x000fe3c0`), loading `.rodata` addresses `0x00fa4803` (at `0x005db912`) and `0x00fa483f` (at `0x005db92e`).
- `0x005db950..0x005db970` (32 B): Logs via `testmode_debugPrint` (`0x00fa4868` at `0x005db95c`) and sets `[this+0xa4] = 2`.
- `0x005db9bc..0x005dbb44` (392 B, containing two adjacent functions at `0x005db9bc` and `0x005dba80`):
  - Both call `0x003fe07a(this)`, query `PrmObjMsg::GET(paramList, 0x16060001)` (PLT `0x000fd290`) and `PrmObjMsg::getParamTypeObjMsg()` (PLT `0x000ff8dc`).
  - `0x005db9bc` dispatches `0x005db970(this, objMsg, 0x3800, 0x1004)` and `0x0037b3fa` (request `0x3fc`, then `0x415`), updating `[this+0xa4]` (`1` on non-zero result, `2` on zero) and loading `0x00fa489c`, `0x00fa48e9`, `0x00fa492c`.
  - `0x005dba80` dispatches `0x005db970(this, objMsg, 0x3800, 0x1003)` and `0x0037b3fa` (request `0x3be`), updating `[this+0xa4]` (`1` on non-zero result, `0` on zero) and loading `0x00fa496b`, `0x00fa48e9`, `0x00fa492c`.

### 2. `M_MEDIA_FINALIZE` (6 `.ARM.exidx` spans, 9 code xrefs)

- `0x00606d64..0x00606da8` (68 B): Logs (`0x00fa6ff0` at `0x00606d74`), calls `0x003fdd88(this)` and `0x00606d3e`.
- `0x00606da8..0x00606de4` (60 B): Logs (`0x00fa701a` at `0x00606db8`) and calls `0x00606d3e`.
- `0x00606de4..0x00606e9c` (184 B): Queries `0x0038a2a0(0xb, &val)`, logs (`0x00fa7040` at `0x00606e0c`, `0x00fa708d` at `0x00606e44`) via `0x00356fd8`/`0x0037c54a`, calls `0x00606d3e`, clears `byte ptr [this+0x82] = 0`, and calls `0x003fe098(this)`.
- `0x00606e9c..0x00606ee8` (76 B): Logs (`0x00fa70cc` at `0x00606eac`), calls `0x003fe244(this, 1)`, sets `byte ptr [this+0x82] = 1`, and calls `0x00606d3e` (line/code `0x18e`).
- `0x00606ee8..0x00606f24` (60 B): Logs (`0x00fa70f8` at `0x00606ef8`) and calls `0x00606d3e` (line/code `0x177`).
- `0x00606f8c..0x006070ec` (352 B): Logs (`0x00fa7120`, `0x00fa7152`, `0x00fa71a0`), queries `0x0038a2a0(0xb, &val)`, constructs `MWF::ObjMsg(0x3800, 1)` (`_ZN3MWF6ObjMsgC1Ejj` PLT `0x000fff98`), wraps `val` in `MWF::ParamStd_Template<unsigned int, 8>` (PLT `0x0010338c`), attaches it via `MWF::ObjMsg::AddParam(0x1001, &param)` (PLT `0x0010303c`), and dispatches request ID `0x23` via `0x0035b720`/`0x0035b72e`/`0x0035bf4c`.

### 3. `M_MEDIA_IPTC` (5 `.ARM.exidx` spans, 10 code xrefs)

- `0x006072c4..0x0060732c` (104 B): Logs (`0x00fa7231`, `0x00fa7255`) and calls `0x003fe244(this, 1)`.
- `0x0060732c..0x006073d8` (172 B): Queries `0x0038a2a0(0x13, &val)`, logs (`0x00fa727d`, `0x00fa72bd`), and calls `0x003fe464` and `0x003fe098`.
- `0x006073d8..0x00607440` (104 B): Logs (`0x00fa72ef`, `0x00fa7311`) and calls `0x003fdd88(this)`.
- `0x00607440..0x00607580` (320 B): Logs (`0x00fa7337`, `0x00fa7365`, `0x00fa73a6`), queries `0x0038a2a0(0x13, &val)`, constructs `MWF::ObjMsg(0x3800, 1)` with `ParamStd_Template<uint32>(val)` at param ID `0x1001`, and dispatches request ID `0x46` via `0x0035b720`/`0x0035b72e`/`0x0035bf4c`.
- `0x00651070..0x006510d8` (104 B, two methods `0x00651070` and `0x006510a0` adjacent to `ModelNetInfoToInstance` `0x00651044`): Loads `0x00fa7255` at `0x006510ae` before tail-calling `0x003fe464`.

### 4. `M_MEDIA_PMBP` (6 `.ARM.exidx` spans, 9 code xrefs)

- `0x00607c20..0x00607c64` (68 B): Logs (`0x00fa7424`), calls `0x003fdd88(this)` and `0x00607bfa`.
- `0x00607c64..0x00607ca0` (60 B): Logs (`0x00fa744a`) and calls `0x00607bfa`.
- `0x00607ca0..0x00607d58` (184 B): Queries `0x0038a2a0(0xc, &val)`, logs (`0x00fa746c`, `0x00fa74b0`), calls `0x00607bfa` and `0x003fe098(this)`.
- `0x00607d58..0x00607da4` (76 B): Logs (`0x00fa74e2`), calls `0x003fe244(this, 1)` and `0x00607bfa`.
- `0x00607da4..0x00607de0` (60 B): Logs (`0x00fa750a`) and calls `0x00607bfa`.
- `0x00607e28..0x00607f70` (328 B): Logs (`0x00fa752e`, `0x00fa755c`, `0x00fa75a1`), queries `0x0038a2a0(0xc, &val)`, constructs `MWF::ObjMsg(0x3800, 1)` with `ParamStd_Template<uint32>(val)` at param ID `0x1001`, and dispatches request ID `0x24` via `0x0035b720`/`0x0035b72e`/`0x0035bf4c`.

## Assumptions and Open Questions

- Assumptions: Static Thumb-2 disassembly of the `libObj.so` ELF file at load base `0x00000000` with GOT/PLT resolution from `.rel.plt` and `.rel.dyn`. Helper functions (`0x0038a2a0`, `0x0035b720`, `0x0035bf4c`, `0x0037b3fa`) are identified by their call signatures and constants; their internal bodies are outside this slice.
- Open: Original-code Unicorn replay of the four `*ToInstance` factories and their `MWF::ObjMsg(0x3800, 1)` dispatchers is required before any item in this slice can advance to `SPEC_READY`.
