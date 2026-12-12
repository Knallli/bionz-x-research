# E9814 - Original diagnostic output of relocated libmpr table tags

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` emits 15 previously LOCATED tags that have relocated data references and lack direct string code references in the pinned E2742 index. Four original code paths exercised the table lookup, literal projection, or enumeration and emitted exact bytes into the configured diagnostic ring. The four paths returned through the original ARM or Thumb instructions. No camera, device calls, or substituted responses were used.

## Inputs and bounds

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2756 table ledger | SHA-256 `5cbaa32fc9f80935b60a175221d24a494ca9cab6e126ac836b805574139f9065` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

The replay uses the E9802 original ring and context constructors, AAPCS frame, guest output buffers and instruction observer. The linked image, table ledger and cross-references are pinned before use. For every admitted tag, the verifier checks its original relocation slot, the original target string suffix, and an original instruction path that reads and emits the pointed-to value. The ring compares every data byte, the neighboring ring, and both read/write index pairs. Positive outputs start at zero and two bytes before the end of the ring. Source and stream gates, option inputs, label string and activation fixture are declared guest state. Category and static-pointer runs are bounded to 50,000 instructions. The two enumeration paths are bounded to 2,000,000 instructions. Unsupported imports, kernel helpers, invalid memory and instruction limits stop the run. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2756](2756-libmpr-libobj-tag-strings-in-code-loaded-tables.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

## Observed paths

| Path | Original handoff and output | Controls |
| --- | --- | --- |
| Category lookup, entry `0x259b3c` | `BL` at `0x259b50` invokes `0x259718`. In-range indices read the original table at `0x967b04` through `0x259724`, followed by the exact category pointer in `r1` at `0x259b58`. The writer emits the constructed context prefix, original category, caller label, original trailer and CRLF. Ten admitted indices yield 329 bytes in total per positive traversal. | All 14 valid indices and five out-of-range unsigned values ran at both offsets and with output disabled. Out-of-range values 14, 15, `0x7fffffff`, `0x80000000`, `0xffffffff` skip the table and select the fallback literal `0x259730`. The 19 disabled cases emit zero bytes. |
| Static location pointer, entry `0x2e5d08` | The original mask read at `0x19be9c` gates load `0x2e5d18`. `0x2e5d1c` reads `0xc1b9f8 → 0x98742b` and `BL` at `0x2e5d1e` supplies the exact pointer and category 13 to `0x259a74`. The original formatter and ring produce 33 bytes including both `AVI` and `LOCATION`. | Mask `1` suppresses the call and pointer read. Mask `2` with stream output off still reads the object and emits zero bytes. The timestamp branch is disabled in this fixture. |
| Chapter enumeration, entry `0x62bb58` | The original wrapper loads command descriptors `0xa75ae4` at `0x62bb62` and tail-branches at `0x62bb68` to `0x7ccd18`. The enumeration path at `0x7ca3cc` reads all 119 name/help pairs and emits 6,360 bytes. The exact observed print pointers include 16 `CHP` and four `chp` help slots. | The original single-item option with an absent name emits two CRLFs and reaches no enumeration print site. The replay guards handler dispatch `0x7ca43e`, which stays unvisited in all three cases. This adds full enumeration from the original wrapper to the single-item path already studied in E9804. [E9804](9804-libmpr-single-item-diagnostic-help-output.md) |
| Option usage, entry `0x4a5608` | The one-element input vector takes the usage branch. `0x4a5ab8` sets up the original 0x98-byte copy from `0xa14f14`. The loop at `0x4a5ae8` emits the 18 name/description pairs, including the exact `FlushSize` pointer from slot `0xa14f3c`. The full returning path prints 763 bytes including the status suffix. | The presence check reads the fixture at the original relocated word reached through `0x49d9e0`. An opaque nonnull guest token admits usage and is never dereferenced. The null control bypasses the table and emits 36 bytes. |

Both traversal orders reproduced all 67 output cases, including exact byte counts and SHA-256 digests. The same 67 results match the independently implemented prototypes. The evidence ledger records addresses, control inputs and digest metadata without firmware string bodies. The evidence concerns the configured diagnostic output, option usage and gates. Physical log delivery, command handlers, unrelated callers and full rings remain outside the scope of these runs.

## Remaining table tag

The post-E9810 census found 279 residual tags, including 34 with no direct `code_refs` and 16 of those with relocated words. `LIBMPR_INFO` remains LOCATED. The exact-target rescan found no verified direct loads of its four pointer slots `0xad4474`, `0xad4478`, `0xad45e8` and `0xad461c`. Three nearby targets lead to a three-byte table lookup at `0x7276c0`, a fixed 0x1a-byte copy from `0xad4624` at `0x727858`, and consumers of adjacent slot `0xad4620`. The original version output at `0x89397c` reads only `0xad4620` from this neighborhood at `0x89398e`. The observed target is `0xad4480`, which does not carry the indexed tag. The enabled and disabled version controls leave all four candidate slots unread. No offline contract is admitted for this tag.

## Grade preview

| Shard | LOCATED to SPEC_READY |
| --- | ---: |
| M2A | 1 |
| M2E | 2 |
| M2F | 1 |
| M9R | 11 |
| Total | 15 |

These exact tag uses add 0.16909 weighted percentage points with the 998-tag denominator. The plan reads shards and prints candidate moves.

```sh
python -m tools.research.libmpr_residual_table_contracts verify
python -m tools.research.libmpr_residual_table_contracts verify --reverse
python -m tools.research.libmpr_residual_table_contracts plan
```

[The pinned output ledger](../libmpr-map/residual-table-output-contracts.json) has SHA-256 `57321321462b16d2edf7ef37e07fa6ff7e9bc8a01fcf452227c9dd723c821977`.
