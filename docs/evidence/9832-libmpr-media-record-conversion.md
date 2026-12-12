# E9832 - Original media record and enum conversion

2026-12-11. The original ILCE-6400 v2.00 `libmpr.so` completes eleven `MprCnv` export bodies and their unique indexed functions at linked load addresses `0x02000000` and `0x06000000`. The updater library is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Eight M9R and three M2E export and function rows advance from `DECOMPILED` to `SPEC_READY`. The function and export denominators stay unchanged.

## Observed contracts

| Original ELF VA | Contract |
| --- | --- |
| `0x873470`, `0x8734cc` | `EntryId` in both directions. The original 16-byte and 24-byte shapes share a two-word payload. The expanding direction clears the two intermediate words. The forward category map is `0, 1, 2, 4`; the reverse maps back to `0, 1, 2, 3` and defaults to zero on other values. Primary selector values above 1 default to zero. Reverse variant 1 contributes its original diagnostic without skipping the rest of the conversion. |
| `0x8737f8`, `0x87385c` | Resume records. The original forward path copies `0x3c` bytes and preserves the following word. The reverse path clears `0x40` bytes and copies the original `0x3c` payload, so the final word remains zero. Both emit the same original diagnostic sequence, including the decimal figures `64` and `60`. |
| `0x8738f0`, `0x873b90` | Essence-mark enums. Original selectors 0 through 11 preserve the value. Larger values project to 11 and reach the original diagnostic writer. |
| `0x873950`, `0x873bf0` | Clip-status enums. Original selectors 0 through 3 preserve the value. Larger values write zero and reach the original diagnostic writer. |
| `0x873b70`, `0x873dc8` | Edit-metadata enums. Original selectors 0 and 1 copy through. Other values preserve the destination and run the original logger to return. E2897 previously stopped on those paths at the logging entry. |
| `0x873de8` | Playback metadata. An absent destination returns without reading its source. For separate nonnull records the original `memset` clears eight bytes and the original source presence byte is copied. If that byte is nonzero, flags pass through `0x000fffbf` and add the entire `0x004ffc00` group only when all bits in the group are present. |

## Replay results and limits

Each provider layout completes 426 exact cases. The guard oracle compares source, destination and neighboring bytes, the original output ring and its indices, and the unused companion ring. All output-producing cases exercise both an ordinary offset and an offset three bytes before the end of the ring. The reference uses original locally relocated literal addresses and independent enum, bit, copy and decimal-output rules. It executes original branches, Thumb table entries, `memset`, `memcpy`, integer division helpers and the original diagnostic ring writer. Every reachable start in each indexed export body is observed. No calls are stubbed. Both layouts reproduce byte-identical normalized receipts even when layout order is reversed. The verifier retains only identity, outcomes, instruction counts and digests.

The fixture gives nonoverlapping typed source and destination memory, plus the original diagnostic-ring configuration established in E9802. File storage, playback, decoder services, and codec selection from runtime mode state remain open in this proof. The first resume oracle missed a second literal at `0x873858` / `0x8738c8`; the exact ring comparison rejected it. The corrected original relocation and call sequence now reproduce the returning original behavior at both layouts. [E2897](2897-playback-metadata-flags.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

The [pinned converter ledger](../libmpr-map/conversion-output-contracts.jsonl) is SHA-256 `f2626f761e6ce704a7b78556114fc8fc4e73568c0052e47bfcb1b20c25682711`. The local tools are Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4.

```sh
python -m tools.research.knowledge_map query MprCnv
python -m tools.research.libmpr_conversion_contracts verify
python -m tools.research.libmpr_conversion_contracts verify --reverse
python -m tools.research.libmpr_conversion_contracts apply
```
