# E9881 - Original MXF essence-mark actions and packed timecode

The original ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Three distinct M2E exports complete 196 guarded cases per linked layout. Independent control-flow decode and original execution agree across all 222 owned instruction starts.

| Original ELF VA | Contract |
| --- | --- |
| `0x8b7324`, `CnvActionTypeMPRtoMB` | Selectors 0–11 map to 8, 5, 6, 13, 14, 15, 16, 17, 18, 19, 20 and 9. Valid cases write one word and return zero. Out-of-range inputs preserve that word and return `0xb0510002`. |
| `0x8b739c`, `CnvActionTypeMBtoMPR` | The twelve action values map back to their matching selectors. Invalid cases include the sparse-table holes and values outside the inclusive bounds 5–20. They preserve the output and return `0xb0510002`. |
| `0x8b795c`, `CnvTCInfoMBtoMPR` | Fourteen unsigned source words at offsets `0x00..0x34` supply successive widths 4, 2, 1, 1, 4, 3, 1, 4, 3, 1, 4, 2, 1 and 1 in the 32-bit packed timecode. The wrapper writes true to the validity byte. The original drop-frame output is 1 only when the entire source word at `+0x08` is zero, independently of its projected bit. Null source, null timecode destination, and both null leave supplied outputs intact and issue error `0xb0810001`. |

The fixture constructs both original MXF diagnostic objects through `0x8add98`, using the corresponding normal and error tag pointers selected by the native initializer at `0x8ae148`. It checks the original formats using those read-only literals and independent numeric formatting. Each invalid case generates one original binary error record via `0x8bda18 → 0x6cec64`. Both recorder modes exercise the E9809/E9824 original allocation, stock UIPC and clock, listener and release. Separate normal diagnostic modes verify exact enabled and suppressed text. Full record images and surrounding guard bytes match across two load bases and both replay orders, with zero substituted calls.

```sh
python -m tools.research.knowledge_map query libmpr.function-rows
python -m tools.research.libmpr_mxf_action_timecode verify
python -m tools.research.libmpr_mxf_action_timecode verify --reverse
```

The [pinned result ledger](../libmpr-map/mxf-action-timecode-contracts.jsonl) is SHA-256 `1c00bd6581d69939571654551848850356ef4e44fe7c7e33db39a628da849963`. Earlier invalid-case attempts in E9870 reached the unbound logging provider. The subsequent original-provider proof covers the three conversion contracts with the declared caller storage. File-facing MXF metadata behavior remains open.
