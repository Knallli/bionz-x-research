# E9869: Original returning functions in the libmpr.so residue

This evidence applies to the ILCE-6400 v2.00 updater `libmpr.so` (12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`). The original linked providers, loader, and root image identities are pinned by E9803. The census used the local Phase 0 SQLite index and the exact E9651 instruction-control inventory to find a bounded population of previously decompiled rows. Seventeen candidates inherit their previous grade from E0885 and two from E9807.

The verifier requires an indexed M9R start and exact extent, an original direct transfer or relocated entry witness, and no overlap with previously verified original instructions. An independent decoder enumerates each owned instruction. A guarded symbolic description predicts return values, required memory, and writes from the actual instruction sequence. Original Unicorn execution checks those predictions on two linked layouts, with independently guarded memory and a return sentinel. The verifier requires identical owned instruction coverage from decode and execution, no substituted required calls, and no host correction of Thumb condition state.

```sh
python -m tools.research.knowledge_map query libmpr.function-rows
python -m tools.research.libmpr_media_internal_contracts verify
python -m tools.research.libmpr_media_internal_contracts verify --reverse
```

Both orders produce the same [proof ledger](../libmpr-map/media-internal-contracts.jsonl), SHA-256 `66d7b5390ddde5a27983194897ebdd95ad6494d5ed5aac1b5778e45fd229827c`. Each layout verifies 19 complete assigned bodies, 353 owned instruction starts, 2,655 original executions, and 53,346 ordered memory access comparisons. The exact start, extent, body hash, original entry witness, guarded contract and linked layout receipt appear in each ledger row.

The original callback registration leaf at `0x51b0c2` is one of the 19. Its separate stock observation is E9866. This record grades the complete leaf and the other 18 exact function rows. Caller intent, asynchronous consumer behavior and device-level timing require independent evidence.
