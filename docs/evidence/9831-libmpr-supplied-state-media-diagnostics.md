# E9831 - Original libmpr supplied-state multimedia diagnostics

2026-12-11. The original ILCE-6400 2.00 `libmpr.so` emits 14 previously LOCATED or DECOMPILED diagnostic tags across original mask, AVI mode, slot, print list, MP4 cache and MP4 timing paths. The verified scopes cover complete diagnostic outputs from whole reporter entry points or bounded caller ranges.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

E9802 supplies the original context and ring initialization, a configured guest ring and the fail-closed kernel-helper boundary. E9825 supplies the original literal and tag witness reader. The verifier derives expected bytes from pinned source literals, explicit case fields and the original format layout. It compares all ring bytes, both indices, the untouched secondary ring and the arguments at the original writers. It observes scoped stores where the caller updates its supplied record. Each replay has a 50,000-instruction bound. Wrong stop addresses, fault and limit exits fail verification. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md), [E9825](9825-libmpr-request-and-storage-diagnostic-output.md).

## XAVC mask edit and enumeration

The edit range `0x7a1cc6..0x7a1f04` uses the real five-row scan in owner `0x7a1cb8`. Its literal at `0x7a1cca` points to the original table at relative `0xceab14`. The fixture supplies five 12-byte rows and guards, with the key at row `+0` and the mask at `+8`. The original `STRH` at `0x7a1dee` changes only the matching row's mask. The source loads at `0x7a1cf2`, `0x7a1d98` and `0x7a1dae` report the old `UNLOAD`, `XAVC_PROXY` and `XAVC_PXSTYLE` states. Corresponding loads at `0x7a1e02`, `0x7a1ea8` and `0x7a1ebe` report the new state. Original `0x786bd4` formats every entry. The 42-, 44-, 48- and 60-byte positive outputs cover zero and both individual bits, plus both bits together. Clearing the original edit gate retains the mask update and suppresses output. A missing key produces neither a store nor output.

The enumeration owner's table load at `0x7a20f2` resolves to the same table. Its range `0x7a20fc..0x7a21c4` starts with one supplied selected row and index. The original body emits the index and two hexadecimal fields, then reads the mask and selects the matched `XAVC_PROXY` and `XAVC_PXSTYLE` loads at `0x7a2196` and `0x7a21a6`. Cases for zero, `0x200`, `0x400` and `0x600` emit 117, 120, 122 and 134 bytes with the input row intact. The observation ends before index advancement and the next count call. Complete lock acquisition, original thread state and loop traversal are separate contracts. A whole-entry probe stopped in the stock locking path before the bounded edit range.

## AVI mode, storage slot and print list

| Original scope | Exact observation |
| --- | --- |
| AVI `0x3c1bdc..0x3c1bfc` | The original branch reads input word `+0x10`, writes the predicate to its caller frame and selects `ONLY_I` at `0x3c1bee` for 1 or `Full_Frame` at `0x3c1bf2` for 0 and 2. The real `0x3c1984` wrapper emits the common literal and the chosen mode. The outputs are 46 and 50 bytes. The original gate suppresses ring writes while the wrapper still receives the chosen pointer. The verifier stops at the original call continuation before later decoder configuration. |
| Storage reporter `0x423634` | A guarded original object layout supplies the slot selector at `+0x4084`, one matching record and the original mode fields. The original reporter loads `SINGLE` at `0x423678` and `0x4236c8`, or `MULTI` from the alternate input controls at `0x423724` and `0x42377a`. Both paths reach original `0x41c2d4` and then `0x41c1b0`. The table at `0x9e90c4` leads to `MS1` at `0x41c1f6`, `MS2` at `0x41c1fe` or an alternate slot identifier. The byte counts range from 50 to 52, and the whole reporter returns 2. A third slot, an out-of-range ordinal, alternate mode and a disabled gate provide controls. `MULTI` was already SPEC_READY. |
| Print reporter `0x4c49c0` | A guarded root supplies two count-zero list objects. Original count accessors choose the empty-list routes. The returning reporter emits the heading, `AUTPRINT` at `0x4c49f4` and `AUTXFER` at `0x4c4ab2` through `0x4c50d8`. The exact 57-byte result is verified both at ring position zero and across the end. Clearing the root pointer selects the original error wrapper `0x4c51a4` and emits 21 bytes. Both disabled controls emit zero bytes with the original returns. |

## MP4 cache and timing ranges

Cache owners `0x7e5bf0` and `0x7e5ca0` each contain an existing-cache branch and a failed-allocation diagnostic branch. The replay starts at the field reads `0x7e5c04` and `0x7e5cba` for the first pair and `0x7e5c40` and `0x7e5d30` for the second pair. It supplies the existing post-operation cache word at guarded object `+0x24`. Enabled cases execute the real `0x7cd9e4` handoff and original formatter, with the exact source pointer and source line `0x81`, `0xa5`, `0x8e` or `0xd5`. The first pair emits 69 bytes with `INFO` and `mp4FileLib_LocalCache`. The second pair emits 65 bytes with `mp4FileLib_LocalCache`. Opposite predicates stop at the respective original skip destinations before other cache work. The original context gate suppresses complete records. The verifier bounds these diagnostics after the supplied field exists and before further allocation or cleanup.

| Owner | Presentation source and bounded start | Specified source and bounded start | Original writer join |
| --- | --- | --- | --- |
| `0x7cfd04` | `0x7cfef4`, starts at `0x7cfef2` | `0x7cff56`, starts at `0x7cff3e` | `0x7d00e4` |
| `0x7d011c` | `0x7d0368`, starts at `0x7d0366` | `0x7d03cc`, starts at `0x7d03ae` | `0x7d0584` |
| `0x7d44d4` | `0x7d4778`, starts at `0x7d4776` | `0x7d4810`, starts at `0x7d47fa` | `0x7d4952` |

All timed paths run the original label write to `0x7cd788`, the original decimal write to `0x7cd8ac` and the final CRLF before resuming the caller. The two labels are `presentationEndPTM` and `specifiedEndPTM`. Supplied inputs 271 and 934 produce 52/49 bytes in the first two owners and 63/60 in the third. The original specified ranges reject zero and a value equal to the threshold 1000, and the context-disabled control crosses both original calls without writing the ring. The guarded flag word begins at `0xa0`. Original paths produce `0xa1` for presentation, `0xaa` or `0xab` for an admitted specified value, and `0xa2` or `0xa3` for the original skip paths. Time calculation before the declared input range is outside scope.

## Verification and grade preview

Both traversal orders reproduce 66 exact cases. The scope covers ten mask cases, five AVI cases, nine storage slot cases, five print list cases, sixteen cache cases and twenty-one timing cases. The preview advances 11 M9R tags from LOCATED and three M2B tags from DECOMPILED to SPEC_READY. The three M2B tags are `XAVC_PROXY`, `XAVC_PXSTYLE` and `mp4FileLib_LocalCache`. The unchanged 998-tag denominator yields 0.14203 additional weighted percentage points. The plan reads shards and prints moves.

```sh
python -m tools.research.libmpr_media_state_output_contracts verify
python -m tools.research.libmpr_media_state_output_contracts verify --reverse
python -m tools.research.libmpr_media_state_output_contracts plan
```

[The pinned output ledger](../libmpr-map/media-state-output-contracts.json) has SHA-256 `08375739cd94da44cd65d56295b1c3d66f513d63df9d491be2155cb035ce0848`. The ledger records fixture values and output digests without firmware string bodies. The experiments used a declared local guest namespace and performed no hardware or device I/O.
