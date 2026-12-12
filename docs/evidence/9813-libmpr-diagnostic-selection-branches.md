# E9813 - Original diagnostic selection branches and ring output

2026-12-11. The ILCE-6400 v2.00 updater selects and emits 46 additional tagged diagnostic values. One original family reports container and codec values through a configured context. The other emits frame-rate, codec, profile or interlace values through a shared diagnostic writer. These contracts cover the selected branch and writer boundary.

## Inputs and proof

- Updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`.
- E2742 xrefs have SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5`. Each entry is rechecked against its original Thumb instruction and relative relocation. The verifier follows the uninterrupted register flow from that original literal load to the exact direct branch.
- The E9802 linked layout at `0x02000000` has SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71`. Local runs use Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4.

| Original branch destination | Original `BL` immediately at destination | Argument | Tags |
| --- | --- | --- | --- |
| `0x3e93b4` | `0x7cb218` | r1 points to the exact tag literal and r0 points to the constructed E9802 context | 16 |
| `0x25bb24` | `0x1938ba` | r0 points to the exact frame-rate tag literal | 12 |
| `0x25b9ba` | `0x1938ba` | r0 points to the video codec tag literal | 6 |
| `0x25bc80` | `0x1938ba` | r0 points to the audio codec tag literal | 5 |
| `0x25ba9c` | `0x1938ba` | r0 points to the profile tag literal | 4 |
| `0x25bbac` | `0x1938ba` | r0 points to the interlace tag literal | 3 |

The joined cases start at an original literal load and run until the original ring writer returns to the instruction immediately after the call. They require the expected Thumb states, register pointer at the source branch and writer, and exact writer return address. The `0x3e93b4` family starts with the original context as the declared r0 and r4 live-in. The other cases use the zero-register caller fixture. The remaining fields in the context come from the original E9802 constructors.

Each original case writes to an empty ring at cursor zero and at two bytes before the end of the ring. Both sets of 46 positive cases produce 793 bytes total. The 16 disabled-context cases repeat the original selection and write zero bytes. The 30 unconditional tag writers use a separate empty-length control at the original consumer and write zero bytes. The comparison covers every byte in the two rings and both pairs of indices. No guest return is synthesized.

The exact same 46 transfers and 138 ring cases reproduced in forward and reverse order. The configured output proofs advance 32 M9R and 12 M2D tags from `LOCATED`, and two M2B tags from `DECOMPILED`, to `SPEC_READY`. The complete surrounding function and the recording call paths remain open where a caller only has a bounded source-window proof.

## Reproduce

```sh
python -m tools.research.knowledge_map query 0x3e93b4
python -m tools.research.libmpr_diagnostic_joins verify
python -m tools.research.libmpr_diagnostic_joins verify --reverse
python -m tools.research.libmpr_diagnostic_joins apply
```

The [join receipt ledger](../libmpr-map/diagnostic-join-contracts.jsonl) is pinned at SHA-256 `bad160a6eeeb9571c3eeb8f1d83d5ec73f2acbcc5dc7c0f7fec65038f7e6f66e`. It contains tag identifiers, exact addresses, cursor state and byte digests. Reapplying the grades moves zero entries.
