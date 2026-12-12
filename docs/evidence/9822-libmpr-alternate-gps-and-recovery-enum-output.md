# E9822 - Original libmpr alternate GPS and recovery enum output

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` emits five previously LOCATED alternate GPS tags and six recovery tags in original diagnostics. The GPS route uses original `0x3ac89c`. The four main recovery labels are emitted by each of two original implementations, entries `0x789440` and `0x7a2a88`. A separate event at `0x789440` emits the two restore-summary labels.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

Every case starts at an original function entry with declared records in guest memory. E9802 supplies the original context and ring constructors. The byte oracle is derived from the exact selected literals, record values and the original format rules. The verifier compares selected literal handoffs, the full output ring, its neighboring ring, both index pairs and guarded record inputs. Every run returns through the original code with the AAPCS-preserved frame. Each case permits at most 500,000 instructions. Unsupported imports, kernel helpers, invalid memory and instruction limits stop the run. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

## Alternate GPS enum output

The formatter at `0x3ac89c` takes a constructed 0xb0-byte record in `r1`. The top-level presence byte is at `+0`. The four field presence bytes are at `+9`, `+0x1c`, `+0x66` and `+0x7c`. The respective selector words are at `+0xc`, `+0x20`, `+0x68` and `+0x80`. Four numeric groups start at `+0x10`, `+0x24`, `+0x6c` and `+0x84`, with six, six, two and two unsigned halfwords. Within each group, the fixture writes the starting offset plus three times the zero-based field index. Remaining record bytes start at zero. Eight guard bytes bound the record on either side.

| Tag | Selected value | Original literal load / emission join |
| --- | --- | --- |
| `1.LATITUDE_REF_N` | `+0xc=0` | `0x3ac8ec` / `0x3ac8f6` |
| `1.LONGITUDE_REF_E` | `+0x20=0` | `0x3ac964` / `0x3ac96e` |
| `1.SPEED_REF_K` | `+0x68=0` | `0x3acbca` / `0x3acbdc` |
| `2.SPEED_REF_M` | `+0x68=1` | `0x3acbd2` / `0x3acbdc` |
| `1.IMG_DIRECTION_REF_T` | `+0x80=0` | `0x3acc60` / `0x3acc6a` |

The original selection reaches `0x39c404` through each join. The number path through `0x39c42e` and the line-ending path through `0x3a0dac` are also original. The four positive normal or wrapped cases emit 468 bytes each. A distinct enum choice `(1, 1, 2, 1)` emits 468 bytes with none of the five selected tags. Missing field presence emits 325 bytes. Missing record presence emits 64 bytes. Clearing both original stream gate bytes at `0xc9f1ac` and `0xc9f1b8` preserves the primary selection handoffs and produces zero ring bytes. The separately indexed writer at `0x4f07fc` shares the strings and is outside this replay. [E9810](9810-libmpr-additional-diagnostic-ring-contracts.md), [E9821](9821-libmpr-gps-field-diagnostic-output.md).

## Recovery and restore summary enums

| Original entry and event | Observation |
| --- | --- |
| `0x789440`, `0x20000001` | The inline eight-record loop reads each enum word at record-header-relative `+0x14` in successive 12-byte strides. The original table branch at `0x78f89a` selects the exact string in `r0`. The join at `0x78f8be` calls the original string writer `0x7870bc`. The normal and wrapped rings each contain 731 bytes. |
| `0x7a2a88`, `0x29000002` | The original event jump at `0x7a2ad2` reaches a separate eight-item loop using a supplied row pointer. The enum word starts at row-relative `+0x10` with 12-byte stride. The original table branch at `0x7a2baa` selects the exact string in `r1`. The join at `0x7a2bd6` calls original formatter `0x786bd4`. The normal and wrapped rings each contain 764 bytes. |
| `0x789440`, `0x2000000a` | The restore summary visits the supplied count of eight-byte records, loading enum at record-relative `+4`. The original `0x789f0a` join passes the selected pointer to `0x7870bc`. The normal and wrapped records each emit 431 bytes. |

For both main recovery routes, enum words `(0, 1, 2, 3, 4, 5, 0xffffffff, 0)` exercise all branches in the bounded fixture. Values 0 through 3 select `NO_NEED`, `NEED_SALVAGE`, `NEED_RESTORE` and `NEED_RESTART_FINALIZE` respectively. The alternate-only fixture uses `(5, 0xffffffff, 6, 7, 8, 9, 10, 11)` and still executes all eight original handoffs. It emits 687 or 708 bytes without the four selected tags. Clearing the original byte at `0xc2b9f9` skips the joins and emits zero bytes in both routes. The two restore summary positives use `(0, 1, 2, 7)` and select `RESTORE_NO_NEED` and `RESTORE_NEED` for 0 and 1. The opposing `(2, 7)` case emits 326 bytes without those tags.

The fixture gives the original classifier `0x78855c` lookup key `1` and verifies the name pointer at `0xb04569` as part of the full output. The original count-one container for `0x7a2a88` owns one 0x68-byte row. Its header values are `0x2211` and `0x31`; each subsequent item supplies media enum 1, flag value `0x7e`, and the tested recovery enum. The inline first-route record supplies the same per-item values directly. The summary records supply media enum 1 and the tested restore enum. This contract covers diagnostics for supplied status data. Media reconstruction and production validity of the supplied status combinations remain open.

## Verification and grade preview

Both traversal orders reproduced all 19 exact ring cases, including eight GPS cases and eleven recovery or restore-summary cases. All outputs match the independently retained prototype receipts. The tracked ledger records addresses, tag names, inputs and digests without firmware string bodies. The eleven M9R tag uses advance from LOCATED to SPEC_READY, adding 0.12400 weighted percentage points with the 998-tag denominator. The plan reads shards and prints candidate moves.

```sh
python -m tools.research.libmpr_enum_output_contracts verify
python -m tools.research.libmpr_enum_output_contracts verify --reverse
python -m tools.research.libmpr_enum_output_contracts plan
```

[The pinned output ledger](../libmpr-map/enum-output-contracts.json) has SHA-256 `0412cd2402502076da0eb6701899a6357a1a41dc073a4630552e30dd9c0ed5f9`.
