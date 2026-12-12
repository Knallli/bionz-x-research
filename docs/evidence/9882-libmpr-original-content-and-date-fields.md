# E9882 - Original content condition and media date fields

2026-12-11. The ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Two distinct original M9R exports returned in 153 guarded cases at each linked layout. Each case checks every declared destination byte, preserved input buffers, adjacent guards and exact original diagnostic-ring output. The original routines and their required providers execute with zero substituted calls.

| Original ELF entry | Guarded contract |
|---|---|
| `MprCnv::ConvertPubToMprCondition` at `0x873c28` (416 bytes) | Projects an 84-byte source into a distinct 84-byte destination. Words at `+0x00` and `+0x1c` independently retain the flags in `0x000fffbf`. The whole group `0x004ffc00` also survives when all its bits are present. Word `+0x28` retains the low six bits. Word `+0x50` retains the low two bits only when source `+0x00` has bit `0x100`. The selectors at `+0x04, +0x08, +0x14, +0x18, +0x2c, +0x38, +0x3c, +0x48, +0x4c` admit values through `3, 1, 1, 2, 1, 1, 11, 1, 3`, respectively. An out-of-range value emits the original diagnostic and writes zero, with fallback 11 at `+0x3c`. The other words copy unchanged. |
| `MMgrMbpAcsr::CnvMbpScTimeInfo` at `0x7c79a4` (124 bytes) | With both data pointers present, projects the halfwords at source `+0, +4` to output `+0, +2`, and the bytes at source `+8, +0xc, +0x14, +0x18, +0x1c` to output `+4` through `+8`. Source bytes in between and target `+9` onward keep their fixture values. Either null pointer suppresses the projection. The original diagnostic gate selects the rendering through `0x7870dc`, including a separate null-input diagnostic and sign extension of both halfwords before decimal presentation. The checked renderer presents the promoted words as unsigned decimal. |

The replay checks 159 owned instruction starts in the condition routine across 105 cases. Inputs cover every single flag bit, the complete group and each single-bit omission, all selector branches, rejection at `max+1` and high unsigned values, and the original diagnostic order for simultaneous invalid selectors. The date routine checks 39 owned starts in 48 cases. Its original `MMgr_Mcmd` constructor selects the log context as in E9859. Fixtures supply that context pointer at accessor `+0x68`. They vary both pointers, the original one-byte diagnostic gate, signed-halfword boundaries and both extremes of the unsigned byte range.

An initial sequential replay with an inherited Unicorn translation cache skipped the unconditional original load at `0x873cbe` on one input following the native flag helper. The same input on a fresh instance executed the load. The verifier flushes Unicorn translation blocks before each condition case. The forward and reverse runs agree without changes to the guest bytes or processor condition state. The original helper at `0x8736a8` executes as a dependency inside an earlier indexed extent. This evidence grades only the two exact exported bodies.

```sh
python -m tools.research.knowledge_map query MprCnv
python -m tools.research.knowledge_map query 0x7c79a4
python -m tools.research.libmpr_metadata_field_projections verify
python -m tools.research.libmpr_metadata_field_projections verify --reverse
```

The [pinned result ledger](../libmpr-map/metadata-field-projections.jsonl) is SHA-256 `fe939bc6a79b80ed01b1fb134a8eff761f427f28bb8c36aa34dd8dd56c0e8b54`. It pins both original linked images, body hashes and normalized result digests. The proof uses distinct typed source and destination fixtures and covers the conversion and diagnostic paths. Media discovery, file timestamps, reverse condition conversion and the external Backup provider remain outside this evidence.
