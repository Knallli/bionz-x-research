# E9857 - Stock WFS accessor handoff, request projection, and a complete descriptor initializer

2026-12-11. The ILCE-6400 v2.00 updater `libmpr.so` identity is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, 12,740,352 bytes. Addresses are updater ELF virtual addresses. E9852 proves the stock SD sidecar route through DFS and independent WFS guards. E2747 maps the WFS front end and stops at the two internal accessor entries. This evidence executes the original callers further, establishing the exact provider lookup and argument projection. The M1C `wfs-fsys-io-contract` remains `DECOMPILED`. An original callable sync or delete provider, a resulting status, and a completed WFS storage operation are still open.

## Complete stock descriptor initializer at `0x49e080`

This separate M9R function covers `[0x49e080,0x49e0b8)` and has a witnessed direct call at `0x49e0c6`. The current E0885 linked-internal ledger indexes it as 56 bytes, 24 owned Thumb instructions and `DECOMPILED`. Its complete 56-byte body SHA-256 is `fc2646021e3067c72c0d8a706a8cf298294337b835626ede39c5777fc1f1f03f`. The local index domain is M9R. All 24 decoded original instruction sites run in each of six replays, including both calls and the final `pop {r4,r5,r7,pc}` at `0x49e0b6`.

The input comprises an unused source word in `r0` and a writable output record in `r1`. The function overwrites the source register before any source access, and returns `r0=0`. It zeroes offsets `0x00–0x1a` and `0x1c–0x2b`, a total of 43 bytes, preserving offset `0x1b` and the adjacent sentinels. Source cases are null, mapped synthetic data and a declared unmapped pointer. The output spans 44 bytes. Real linked libc executes the `memset` via `0x192e10` and the `memcpy` via `0x193d88` and its original branch to `0x19240c`. Both calls complete. The reproducible observation admits the single exact M9R body for `SPEC_READY`, independent of the still-unresolved M1C callback layer. The ABI purpose of the preserved byte is open.

## AviMMgr selects its controller and projects the owner slot

The complete constructor at `0x766b64` returns the original AviMMgr receiver through instruction `0x766d58`, installs original vtable RVA `0xaf3708`, and initializes the prepoisoned slots `+0xb54`, `+0xbd8` and `+0xbe0` to zero through `0x766bcc`, `0x766c44` and `0x766c7a`. The same single-thread TLS fixture as E9852 supplies the pthread owner word. This is a constructor return. A separate bounded continuation starts at `0x767f5e` with that receiver in `r4`, a selected device argument in `sb`, the same original tag literal used by `0x767ee8` in `r6`, and original initialized logging context placed in the receiver. The continuation ends before the instruction at `0x767fda`.

The original controller factory call `0x767f64→0x7c68f4` and owner store `0x767f6a` run for both routes. The WFS selector is read from the pinned image by the original literal at `0x7c6984`. Its controller vtable `0xb14c88` reaches the type-1 branch at `0x767fce`. Instruction `0x767fd2` reads `AviMMgr+0xbd8` and invokes original slot `+8`, whose `0x7ca002` setter writes the value to WFS controller `+0x14`. In this constructor-derived fixture the value is zero. A synthetic SD selector uses DFS vtable `0xb12708`, takes the type-0 branch and reads `AviMMgr+0xb54` at `0x767fc6`, with setter `0x7c38c8`. E9852 independently captures a nonnull DFS receiver in a real stock SD movie lifetime. The bounded setup fixture tests controller selection and ABI, without supplying a live manager or filesystem.

## Original accessor initializer and caller boundary

The original initializer at `0x7c728c` consumes an eight-byte supplied value and other declared data arguments, attaches the original heap queue through `0x7214a8` with 32 records and 2,048-byte payload capacity, and completes both original pthread initializers. It calls `0x704b6a` with `this` and `0x704b7a` with `this+4`. Those two exact four-instruction bodies return zero and preserve both preloaded interface words in separate controls. Consequently, the fresh zero interface fixture remains zero. The initial caller reaches original `0x7c72e0` and attempts a four-byte read from address `0x80`. The planned callback arguments are original Thumb pointer `0x7c9abd` and the accessor receiver. The call at `0x7c72e4` is never reached. Neither the fault nor the callback absence is a returned status. The inverse lifecycle starts by acquiring slot `+0x84` at `0x7c7304` from the same first pointer. That observation is static.

A static census of the entire 8,169,492-byte updater `.text` finds no halfword-aligned Thumb BL or B.W, word-aligned A32 immediate BLX, aligned file-backed load word, or applied relocation referencing the initializer. Known direct targets are independently found, including `0x7ca040→0x7c7cd4` and `0x7ca0da→0x7c7d54`. An immediate Thumb `STR.W` scan for `+0xbd8` finds the constructor zero store at `0x766c44` and unrelated candidate `0x55b9be`. Computed pointer initialization, indirect execution, and a separate process or firmware image remain outside that census. The linked device identity checks and original function bodies establish the pinned scope. They leave the source of a valid accessor or callback table open.

## Pending sync and permitted utility-file delete

Every sync or delete fixture uses the original factory and original accessor setter. The synthetic accessor data has two zero interface pointers and an original diagnostic context. No provider is installed. Each case starts on its own machine.

| Request | Original result or terminal instruction | Observed state |
| --- | --- | --- |
| Pending sync with no accessor | Returns `0x31000003` through `0x7ca046` | Pending byte remains one. |
| Nonpending sync with accessor | Returns zero through `0x7ca046` | Pending byte stays zero. No backend dispatch. |
| Pending sync with accessor | `0x7c7cfe`, unmapped four-byte read at `0x28` | `0x7ca03e` clears the pending byte. Two original calls to `0x49e080` yield selector zero. The interface receiver and selector in `r0/r1` are zero. No call at `0x7c7d00`. |
| Delete with trigger zero, two slash forms | `0x7c7ddc`, unmapped four-byte read at `0x20` | Pending is cleared. |
| Delete with trigger one, two slash forms | `0x7c7dd8`, unmapped four-byte read at `0x24` | Pending is cleared. |
| Delete with trigger two, two slash forms | `0x7c7ddc`, unmapped four-byte read at `0x20` | Pending is set. |
| Delete with trigger three, two slash forms | `0x7c7ddc`, unmapped four-byte read at `0x20` | Pending is cleared. |

Original delete permission checking at `0x7ca118` reads the pinned allow-prefix data. Inside `0x7c7d54`, the original helper `0x7c7928` constructs the original device prefix and synthetic directory. One slash is added only when absent, and the original code appends the synthetic name. The complete 512-byte in-memory buffer matches an independent byte oracle based on original literals and the declared synthetic input. All eight final path digests match. The source selector comes from `0x49e080`, so the original default prefix load uses literal pointer address `0x7c77e4`. Stack fixtures pass convenience space for the request only. No guest filesystem, host file write, callback return, or physical storage update is serviced. The later normalization of provider failures at `0x7c7a20` is statically visible and has no returned provider input in this evidence.

Separate original entry calls to `0x7c7928` check a writable buffer at exact capacity, one byte below capacity, two null pointer guards, and a second selector input. The short-capacity case and both null guards return `0x31000001`. The short-capacity case clears exactly the advertised buffer, while the null guards preserve its sentinel bytes. Both successful cases return zero with the independently predicted completed bytes and untouched trailing guard. The two early null cases concern the path and output pointer separately. These are scoped path controls, with no demonstrated filesystem mutation or grade change for the helper.

## Reproduction

The linked set, loader receipts and kernel user helper template are those pinned by the original E9838 replay machine. Each of the 23 fixtures uses a fresh machine at each of two libmpr bases `0x02000000` and `0x06000000`. Original trace digests and case outcomes match across layout bases and reverse-order execution. The only invocation termination actions are the expected mapped instruction boundary or a native return, together with the original attempted reads observed as terminal emulator faults. No import, function, instruction or syscall receives a substituted result.

```sh
python -m tools.research.libmpr_wfs_accessor_boundary verify --reverse
```

The [WFS accessor boundary ledger](../libmpr-map/wfs-accessor-boundary.json) SHA-256 is `aa409df05c27163b0ae727e2f08652c01c31809ea09cff90a2445e2e29711610`. The original linked-set and kernel helper identities are recorded in the ledger. The local companion `inspect_wfs_refs.py` generates `wfs-census.json` with SHA-256 `5c057b52f4986c43186465946d87c498811d209edfa3604d94a554096fdfdf9a`. Original image strings are read locally and the receipts retain addresses, lengths, and hashes.
