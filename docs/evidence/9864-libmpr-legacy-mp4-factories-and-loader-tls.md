# E9864 — Original loader TLS and legacy MP4 sequence factories

2026-12-11. The original ILCE-6400 v2.00 legacy MP4 sequence factories completed at both E9809 linked userspace layouts with their stock loader TLS values, original allocator, and real original Backup IPC. The two factories produce different original class layouts. Their occupied-output controls both return `0xb0100004` and preserve the original receiver slot and guards, with zero allocations or Backup requests.

## Original TLS prerequisites

The E2752 lookup order and E9803 scoped original loader fixture preserve the exact ILCE-6400 ARM loader and its userspace input images. Original loader `0xcf4c` uses the real ELF `PT_TLS` memory sizes and alignments to assign static offsets `8` for `libstdc++.so.6` and `28` for `libc.so.6`. An independent alignment calculation over the original program headers agrees. The original loader returns after 178 instructions. Original relocation body `0x8628` uses the two real file-backed ELF REL initializer records and all ten real libc local `R_ARM_TLS_TPOFF32` records. The scoped table supplies the records' original in-place addends. It runs the original `_res` lookup and stores all 12 exact results in 2,077 instructions. Among these, the allocator's TLS offset changes from 24 to 52, and `__errno_location`'s changes from 8 to 36. Original `_dl_allocate_tls_init` takes 252 instructions to install both DTV entries, copy the relocated initializers and zero the remaining bytes inside both original TLS extents. Both sides of the supplied TLS area are checked against the declared fill and exact original initialized bytes. Reversing relocation traversal reproduces the normalized original results.

The legacy replays rebase the two verified TLS initializer pointers to the linked libc mapping, publish the original static TLS records and set `TPIDRURO` before entering the caller. The original kuser template and libc arena initializer follow E9826. A prior 128 KiB backed arena reaches a 9,424-byte allocation with only 5,248 or 5,208 bytes remaining. The resulting original libc `sYSMALLOc` diagnostic and signal-mask boundary are recorded. The accepted replay supplies a 512 KiB backed arena. The original allocator handles all allocations inside it without an arena-growth response. The two optional original diagnostic context objects are constructed with text emission disabled.

## Complete scoped factory and constructor calls

| Original path | Factory | Constructor | Receiver extent | Primary and secondary vtables |
| --- | --- | --- | --- | --- |
| AVI sequence | `0x0084cfd0` | `0x0083f540` | 624 bytes | `0x00b21b30`, `0x00b21d94` |
| Default sequence | `0x0084d024` | `0x00850598` | 584 bytes | `0x00b256d8`, `0x00b2593c` |

Each returning success runs the original base constructor `0x843ba0`, produces the expected guarded factory receiver, and creates the five original child records in the declared heap. The derived constructors have complete byte comparisons over their receiver extents. The independent field model starts at the boundary immediately after the original base constructor. It applies the two vtable stores, and, for AVI, the original lower provider reference, exact flag clears and supplied configuration word. Every other receiver byte is compared against the observed base-constructed state. The original AVI GPS vtable entry resolves to `0x83d6bd` and the default entry to `0x84fa01`.

Original factory success executes 97,033 user instructions for AVI and 97,011 for the default sequence. Each path issues nine `Backup_read` requests and 27 original UIPC ioctls, with the original callback and original package-preset lookup from E9858. The request keys are `0x003c038c`, `0x003c03e1`, `0x003c036f`, `0x003c0370`, `0x003c0371`, `0x003c0389`, `0x003c03e1`, `0x003c04ca`, and `0x003c04c9`. Every original reply has the independently parsed package size and content, with its surrounding caller-frame bytes preserved. The occupied-output calls execute 13 instructions for AVI and 10 for the default and return the original status without modifying the already-published receiver.

Exact original return-flow instructions execute at all independently decoded sites in the four indexed bodies. The evidence scope includes the two demonstrated successful factories, their returning occupied-output controls and the derived constructors' complete local receiver projections. C++ allocation exceptions, unknown or invalid caller pointers, additional provider setup and the legacy file-facing IFO lifecycle are outside this result. The original base constructor is executed as a provider and has no separate grade here.

## Verification and grade candidates

The updater `libmpr.so` identity remains SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Both provider layouts are checked against E9809 and use the exact E9858 preset and Backup kernel and user binaries. The [pinned compact receipt](../libmpr-map/legacy-mp4-factory-contracts.jsonl) SHA-256 is `3798bca752b756ef76f9f8d30557dd1cd2b7ba01a640f0513c73835de16ed128`.

```sh
python -m tools.research.libmpr_legacy_mp4_factories verify
python -m tools.research.libmpr_legacy_mp4_factories verify --reverse
python -m tools.research.libmpr_legacy_mp4_factories plan
```

The plan validates the four exact M9R addresses, function extents and index body hashes. Each is a historical E0885 LOCATED row with a current E9651 DECOMPILED overlay. None belongs to a later E9844 ownership amendment. The verified candidate set proposes four DECOMPILED to SPEC_READY function promotions for the two factories and two derived constructors. Native file ownership and the M2E ABI remain independent. Ignored originals and exploratory stops are under `artifacts/analysis/libmpr-goal80/e9858/tls/`.
