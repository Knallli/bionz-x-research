# E9851 — Original MP4 and XAVC IFO accessor construction and parameter updates

2026-12-11. The original ILCE-6400 v2.00 `MMgrMp4IfoAcsr` and `MMgrXavcIfoAcsr` constructors install distinct verified vtables. Each class publishes its own `UpdateParams` method at slot `+0x10`. Both methods copy up to 12 input bytes into the parameter text at owner `+0x18`, write the terminator, and store whether the supplied TV system word equals `1` at `+0x25`. The original linked libc implementation performs the copy, with no supplied response or external I/O. Both also completed two successive updates on the same freshly constructed receiver.

| Original class | Constructor | Indexed extent and executed own instructions | Vtable | Export / owned instructions |
| --- | --- | --- | --- | --- |
| `MMgrMp4IfoAcsr` | `0x007bba64` | 64 bytes / 23 | `0x00b10918` | `0x007bba3c` / 14 |
| `MMgrXavcIfoAcsr` | `0x007c1458` | 72 bytes / 27 | `0x00b11d20` | `0x007c1430` / 14 |

The constructor oracle checks the original base-class initializer `0x007af838` and copy dispatch `0x00193d88`. The MP4 constructor copies 48 bytes and the XAVC constructor copies 40 bytes at owner `+0x18`, using the separate original configuration and pointer fields in their bodies. Both clear the interface association at `+0x48`. The XAVC constructor separately clears `+0x40` and `+0x4c` and stores its extra supplied pointer at `+0x44`. Tests verify the exact guarded records against independent layout expectations, including both null and supplied opaque context links. The indexed constructor extents include relative vtable literals and post-return bytes. Own coverage ends at the original return, and each relocated vtable literal is checked against the separate raw-ELF value and selected load base.

The two export bodies call original `0x0033f554` and Thumb PLT `0x00192274`, with `R_ARM_JUMP_SLOT` at `0x00c08a28` resolving `strncat` to original `libc.so.6+0x5e380`. The oracle derives the output from the first source NUL or 12 bytes, followed by one NUL. Empty, embedded terminator, short, exact and longer inputs check the limits. A high-byte input confirms byte copying. Six TV-system words exercise equality, other small values and both high bits. A shorter second update preserves the earlier tail beyond the new NUL, while a longer second update uses the same original receiver and slot. The indexed C++ methods use void return types. The observed R0 value is the original libc destination returned through the wrapper. The semantic results are memory effects in the original receiver.

## Separate legacy sequence provider

The original MP4 accessor's creation call `0x007bcd0a` constructs `mp4Ifo_If` at `0x0084838c`. Its two original paths call `0x0084cfd0` for an `mp4Ifo_AVISequence` receiver and `0x0084d024` for the `mp4Ifo_Sequence` fallback. The original constructors install vtables `0x00b21b30` and `0x00b256d8`. The linked image verifies both original RTTI pointers and GPS method slot `+0x64`. The AVI sequence entry is `0x0083d6bc`. For entry kind 1 it supplies selector 8 to the lower legacy `0x0026de3e` dispatch. The fallback entry `0x0084fa00` clears the availability byte and returns zero. This static separation places the proven E9847 XML writers under their observed `xavcIfo_*` classes. No tested connection from this distinct legacy MP4 path to the standard XAVC XML files is established.

Both direct legacy sequence factories in bounded replay entered original `Backup_read` from `0x00192554`. The original `libbackup.so+0xdbc` then reached the unresolved `osal_valloc_msg_wait` import at GOT slot `libbackup.so+0x9f44`, requesting queue `0x003e014d` and 64 bytes. The two factories reached the same unserviced boundary in both layouts. The independently qualified E9809 diagnostic path uses a different original queue and supplies no response to this Backup request. The guarded constructor and parameter update replays complete under the existing E2749 linked userspace environment. A VFS, QEMU, guest kernel, timer or hardware input is unnecessary for those completed cases. Legacy factory creation, real file-facing GPS operations, sidecar reads and native file failures remain open. No `ifo-metadata-abi` grade change is proposed.

## Verification and map grade

The original image SHA-256 is `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The replay admits the E2749 linked provider set, executes original ARM/Thumb with Unicorn 2.1.4 and Capstone 5.0.7 across ELF base layouts `0x02000000` and `0x06000000`. Each layout verifies 8 constructor cases, 72 individual update cases, and 4 two-update lifecycles. The reverse verifier repeats with independent layout instances and inverse accessor and fixture traversal. The compact [pinned receipt](../libmpr-map/ifo-accessor-contracts.jsonl) SHA-256 is `20804aea00974dc01740766dce3df37e33d3d9f762f9bdc3715158d643f0f048`.

```sh
python -m tools.research.libmpr_ifo_accessor_contracts verify
python -m tools.research.libmpr_ifo_accessor_contracts verify --reverse
python -m tools.research.libmpr_ifo_accessor_contracts plan
python -m tools.research.libmpr_ifo_accessor_contracts apply-grade
```

The two exact M2E UpdateParams exports and their indexed function rows moved from DECOMPILED to SPEC_READY. The two exact M9R constructor function rows moved to SPEC_READY from their original E2749 DECOMPILED grades. M2E functions moved from 120 DECOMPILED and 50 SPEC_READY to 118 and 52. M9R functions moved from 30,309 DECOMPILED and 1,217 SPEC_READY to 30,307 and 1,219. The apply command stores per-address ownership and updates each affected shard atomically. The command can finish a partial application by advancing the remaining shard, and repeated execution reports zero promotions. The earlier E9843 callback apply guard verifies the two E9851 M9R constructor markers before accepting the advanced counts. The original factory boundary logs, decoded original paths and prior receipts are retained under `artifacts/analysis/libmpr-goal80/e9851/`.
