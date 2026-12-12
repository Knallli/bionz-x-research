# E9860 - Four original descriptor and drive-number function contracts

2026-12-11. The ILCE-6400 v2.00 updater `libmpr.so` identity is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, 12,740,352 bytes. All addresses are updater ELF virtual addresses. Four separately indexed, original Thumb functions complete at both layouts with zero substituted calls. E9857 independently establishes the complete descriptor initializer `0x49e080`. All four are M9R `DECOMPILED → SPEC_READY` candidates. The original WFS sync/delete provider question remains open under E9857. The fixtures use only in-memory inputs and no filesystem operation is serviced.

| Entry | Indexed extent and own instructions | Earlier grade evidence and exact entry witness | Complete observed contract |
| --- | --- | --- | --- |
| `0x492a14` | 60 indexed bytes, 18 reachable code bytes, 8 owned instructions | E2751, original BL at `0x493676` | Reads the unsigned word at `r0+0x144`. A nonzero word is returned unchanged. Zero selects the original relocated literal at `0x492a28`, whose value is image base plus `0xb1565d`. Both predicates run through `0x492a24`. |
| `0x49e0b8` | 22 bytes, 9 owned instructions | E9651, original BL at `0x37dd1c` | Calls `0x492a14` on the pointer word at receiver `+4`, forwards the exact selection and original output pointer to `0x49e080`, and returns zero through `0x49e0cc`. Both getter branches reach the original descriptor initializer. Exactly 43 bytes in the 44-byte descriptor clear and byte `+0x1b` persists. |
| `0x7c76c8` | 48 indexed bytes, 18 reachable code bytes, 8 owned instructions | E2751, original BL at `0x7c956e` | Reads a five-entry original table at `0xb13174` via literal `0x7c76dc`. For unsigned `r1≤4`, returns the input unchanged. Greater codes return zero. Every original table element and both predicates reach the original return at `0x7c76d8`. |
| `0x7c76f8` | 44 indexed bytes, 38 decoded code bytes, 16 owned instructions | E0885, original BL at `0x7c7786` | Calls `0x49e080` with its original supplied source to build a stack descriptor. Its exact word at `r7+0x20` is zero. The unsigned subtract/cmp at `0x7c7708/0x7c770a` therefore sees `0xffffffff > 3`; original instruction `0x7c7714` returns the fallback zero through `0x7c771c`. |

For the last row, the source word is discarded before any source access by the fully replayed original E9857 descriptor initializer. It unconditionally zeroes descriptor offset `+0x1c`, which is the load at `r7+0x20` in the wrapper. Therefore the conditional pointer and table loads at `0x7c770e` and `0x7c7710` cannot be taken with the pinned provider. Exactly 14 reachable own sites execute on both bases under the full five-source fixture set. This reachability argument is specific to the pinned updater, and the two predicated instructions are explicitly absent from the replay receipts. The 60-byte and 48-byte indexed extents include further bytes after the proven epilogues. The exact executed bodies exclude those bytes. The verifier checks the original bounded decode, body digest and direct BL ownership witness for every row, and validates the cited prior D grades via their pinned ledgers.

Two independent layouts use libmpr bases `0x02000000` and `0x06000000`, with the original linked closure. Five declared source cases cover zero, a mapped pointer, an unmapped pointer word, one and `0xffffffff`. The two pointer functions validate the read-only object fields and the wrapper records the original exact source forwarding. The table function covers all five admitted indexes and five rejected values, including both unsigned boundaries. The selector records the exact stack descriptor word after the original call. All 25 cases per layout complete normally and the same per-case digest is obtained in reverse-order replay.

## Reproduction

```sh
python -m tools.research.libmpr_wfs_returning_neighbors verify --reverse
python -m tools.research.libmpr_wfs_returning_neighbors plan
```

The [returning function ledger](../libmpr-map/wfs-returning-neighbors.json) SHA-256 is `412f6a3ea3e9e36d533d152bf0d72f2be888571b1f12cb40e0134ce3d366cf21`. Input bytes and literal contents remain local. The ledger contains numeric values, decoded addresses, counts and hashes.
