# E9631 - libmpr.so M2B remaining 7 tag decompile (DSCMP4MMGR, MPF_CLIPPROFILE_MP4, PlayMovieFtCtrlMp4/Xavc, XAVC, XAVC_PROXY, XAVC_PXSTYLE)

2026-12-10. Offline static analysis of the packaged ILCE-6400 2.00 updater `libmpr.so`. No camera, USB, service mode, or network access. No proprietary firmware string text is reproduced below; only `[TAG]` identifiers, ELF virtual addresses, instruction decodes, struct offsets, and symbol names are recorded.

This record advances the remaining 7 `LOCATED` tags of shard `M2B` (`M2B_xavcs_mp4_muxer.json`) to `DECOMPILED`: `DSCMP4MMGR`, `MPF_CLIPPROFILE_MP4`, `PlayMovieFtCtrlMp4`, `PlayMovieFtCtrlXavc`, `XAVC`, `XAVC_PROXY`, and `XAVC_PXSTYLE` (bringing `M2B` tags to `13/13` `DECOMPILED`).

## Inputs

| Input | Identity |
| --- | --- |
| Updater installer | `Update_ILCE6400V200.exe` (unpacked via `tools.research.unpack_firmware` / `ma1co/fwtool.py`) |
| `libmpr.so` | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so`, `12,740,352` B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `.text` | ELF VA `0x00193560`, size `0x007ca814` |
| SQLite index | `artifacts/analysis/libmpr-map/libmpr_map.sqlite` built via `python -m tools.research.libmpr_indexer build ... --out artifacts/analysis/libmpr-map` |
| Disassembler / ELF | Capstone (`CS_ARCH_ARM` + `CS_MODE_THUMB`), pyelftools, Python 3.15.2 |

## Commands

```bash
python -m tools.research.libmpr_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so \
  --out artifacts/analysis/libmpr-map
python -m tools.research.knowledge_map query DSCMP4MMGR
python -m tools.research.knowledge_map query XAVC
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
python -m tools.research.libmpr_dashboard --out docs/libmpr-map
python -m tools.research.render_libmpr_status --write
python -m unittest tests.test_libmpr_phase0 -q
python -m tools.research.ci_check --summary
```

## Results

### 1. `DSCMP4MMGR` (`0x00af6897`) — `_ZN9MMgr_McmdC1EN4MMgr8MMgrTypeEN3MPR10DeviceTypeEm` (`0x00786a14..0x00786afc`, 232 B)

- **Literal-pool reference:** `0x00786a8e` (`ldr r3, [pc, #0x5c]`) loads `[0x00786aec] = 0x00af6897`.
- **Behavior:**
  - Writes vtable pointer `0x00af6628` to `[r0]`, initializes callback tables at `0x00cea7a4` (5 words), `0x00cea764` (5 words), and `0x00cea058` (1 word) to `0x0078696d`, and sets `[r0, #4]` to a manager-tag string pointer based on `r1` (`MMgr::MMgrType`), `r2` (`MPR::DeviceType`), and `r3`:
    - `r1 == 1`: `ExtDVD` (`0x00af680e`) when `r2 == 1 || r2 == 7`, else `DISCMMGR` (`0x00af6803`).
    - `r1 == 2`: `tbb [pc, r2 - 2]` over `0..7` selecting `HDD` (`0x00af6821`), `MS1`/`MS2` (`0x00af6830`/`0x00af683f` on `r3 == 1`), `SSD` (`0x00af684e`), `FLASH` (`0x00af685d`), `NAND` (`0x00af686e`), `USB` (`0x00af687e`), or fallback `0x00af688d`.
    - `r1 == 5`: `DSCMP4MMGR` (`0x00af6897`).
    - `r1 == 6`: `BGMMMGR` (`0x00af68a4`).
    - `r1 == 3`: `MMGRCTRL` (`0x00af68ae`).
    - default: `UNKOWN` (`0x00af68b9`).
- **Direct `BL` callers (3):** `0x0076734c` (in `0x007672e8`), `0x0079c144` (in `0x0079c0f4`), and `0x007a031e` (in `0x007a02d8`).

### 2. `MPF_CLIPPROFILE_MP4` (`0x00a6e2f0`) — Clip profile dumpers (`0x00614d64` & `0x00614f2c`)

- **Literal-pool references:**
  - `0x00614e36` (`[0x00614f20] = 0x00a6e2f0`) inside `0x00614d64..0x00614efa` (406 B).
  - `0x00614fc8` (`[0x006150a0] = 0x00a6e2f0`) inside `0x00614f2c..0x0061507e` (338 B).
- **Direct `BL` callers:** `0x00615186` (`0x00614d64`) and `0x0061517c` (`0x00614f2c`), both inside `0x006150ac`.
- **Behavior:** Both functions emit structured clip-profile diagnostic blocks via `0x0061260c` and `0x00612130` (formatting fields `0x00a6e264..0x00a6e2e4`), then conditionally dump the `MPF_CLIPPROFILE_MP4` section (`0x00a6e2f0`) through helpers `0x006149c8`, `0x00613c00`, `0x00614be0`, and `0x00614c6c` when `r3 == 1`.

### 3. `PlayMovieFtCtrlMp4` (`0x009d0119`) & `PlayMovieFtCtrlXavc` (`0x009d1c68`) — Playback filter-control trace wrappers

Both tags appear in symmetric pairs of small Thumb-2 trace/dispatch wrappers:
- **`PlayMovieFtCtrlMp4` (`0x009d0119`):**
  - `0x003c28b4..0x003c28ce` (`[0x003c28d0] = 0x009d0119`): saves `r0` (`this`), calls `0x0039b408(0x009d0119, 0)`, and tail-calls `0x0039b408(this, 0)`. Called via 14 direct `BL` sites in `0x003c28d4..0x003c309c` (including `0x003c28d4`, which calls `[[r0]+0x40]`, `[[r4+0x80]+8](0x1001)`, and tail-calls `0x003c4634([r4+0x40], r0)`).
  - `0x003c2978..0x003c2992` (`[0x003c2994] = 0x009d0119`): calls `0x0039b428(0x009d0119, 0)` and tail-calls `0x0039b428(this, 0)`. Called by 5 `BL` sites (`0x003c29fc`, `0x003c2a6e`, `0x003c2b84`, `0x003c2c4a` in `0x003c2998..0x003c2bb8`).
- **`PlayMovieFtCtrlXavc` (`0x009d1c68`):**
  - `0x003c717c..0x003c7196` (`[0x003c7198] = 0x009d1c68`): calls `0x0039b408(0x009d1c68, 0)` and tail-calls `0x0039b408(this, 0)`. Called via 14 direct `BL` sites in `0x003c719c..0x003c7992` (mirroring the `PlayMovieFtCtrlMp4` layout).
  - `0x003c7240..0x003c725a` (`[0x003c725c] = 0x009d1c68`): calls `0x0039b428(0x009d1c68, 0)` and tail-calls `0x0039b428(this, 0)`. Called by 5 `BL` sites (`0x003c72c4`, `0x003c7336`, `0x003c747c`, `0x003c7540` in `0x003c7260..0x003c74b0`).

### 4. `XAVC` (`0x00a5d2a1`, `0x00a5d2c4`) — XAVC stream/buffer diagnostic helpers (`0x005e61b4`, `0x005e7838`)

- **`0x005e61b4..0x005e643e` (`0x005e6464` -> `0x00a5d2a1`):** Checks `r5 == 1`, queries `0x005e5e10` and helper accessors `0x005e5d6c..0x005e5e06`, emits structured stream parameters via `0x005dc41c` / `0x005dc4b0` (including the `XAVC` literal at `0x005e6326`), and dispatches via `0x005e5f08` / `0x005e6118`.
- **`0x005e7838..0x005e7a5a` (`0x005e7a5c` -> `0x00a5d2c4`, caller `0x005dc8ca` in `0x005dc878`):** Sibling of the `MP4` buffer-utilization dumper (`0x005e2c54` in `E9572`). Copies 15-byte prefix `0x00a5d2c4` via PLT `0x00192410` (`memcpy`) at `0x005e7848`, then queries virtual buffer objects at `[r5 + 0xd4]` (and sibling slots) via `vtable + 0x10` (total) and `vtable + 0x24` (free), computing `((total - free) * 100) / total` via PLT `0x00191cc0` (`__aeabi_uldivmod`) and logging via `0x005dc274` / `0x005dc2da` / `0x005dc2bc`.

### 5. `XAVC_PROXY` (`0x00b07185`, `0x00b07b2b`) & `XAVC_PXSTYLE` (`0x00b07b38`) — `MMgrCtrl` content-type bitmask decoders

- **`0x0079e8cc..0x0079eafc` (caller `0x007a0d80` in `0x007a0c30`):** Compacts 8-byte `(uint32_t id, uint16_t flags, ...)` records and logs active content-type bits when `[0x00c2b9fa] != 0`, including `DVD` (`0x009e90af`), `AVCHD` (`0x00a5f349`), `XAVC_PROXY` (`0x00b07185` via `[0x0079eb30]`), and `PXSTYLE` (`0x00ada58b`).
- **`0x007a1cb8..0x007a1f0a` (19 direct `BL` callers across `0x007b0ae8..0x007c2f0c`, including `_ZN14MMgrDcfIfoAcsr7LoadSubEN4MMgr8LoadTypeEbN3MPR9NumberingEm` at `0x007b4f6e` and `_ZN15MMgrXavcIfoAcsr7LoadSubEN4MMgr8LoadTypeEbmN3MPR14FileSystemTypeE` at `0x007c3048`):** Decodes `uint16_t` flags at `[entry + 8]` in a 12-byte (`0xc`) table at `0x00ceab14` via `0x00786bd4`:
  - bit `0x200` (`tst.w r3, #0x200` at `0x007a1d90`, `0x007a1ea0`): `XAVC_PROXY` (`0x00b07b2b`)
  - bit `0x400` (`tst.w r3, #0x400` at `0x007a1da6`, `0x007a1eb6`): `XAVC_PXSTYLE` (`0x00b07b38`)
  - bit `0x100` (`tst.w r3, #0x100` at `0x007a1dd2`, `0x007a1ee2`): `MXF` (`0x00b07b47`)
- **`0x007a20e8..0x007a21d6` (caller `0x007a17ca` in `0x007a178c`):** Iterates over 12-byte entries (`r4 += 0xc` up to `0x007a1ca0()`), decoding `[r4 + 8]` bit `0x200` (`XAVC_PROXY`, `0x00b07b2b`), bit `0x400` (`XAVC_PXSTYLE`, `0x00b07b38`), and bit `0x100` (`MXF`, `0x00b07b47`) via `0x00786bd4`.

## Assumptions and open questions

- **Assumptions:** Thumb-2 disassembly assumes `.ARM.exidx` row starts are valid function entry points and that 32-bit literal-pool words in `.text` are unshifted link-time VAs in `libmpr.so` (`40a86215...`).
- **Open:** None of the seven tags above are promoted to `SPEC_READY` because no Unicorn original-code replay was executed for them. All 13 tags in `M2B` are now `DECOMPILED`; the remaining Open Gate MP4 muxer questions remain runtime store-watching for `[r5 + 0x5c]` / `[r5 + 0x60]` at clip close (`F02`) and Unicorn replay of the `mp4lib` / `XavcMRecFltMgr_bni` paths.
