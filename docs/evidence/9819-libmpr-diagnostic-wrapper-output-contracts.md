# E9819 - Original configured diagnostic wrapper output

2026-12-11. The pinned ILCE-6400 v2.00 updater supplies 25 additional original tagged diagnostic outputs. All 25 entries advance from `LOCATED` to `SPEC_READY` in the M9R shard.

## Inputs and observed behavior

- `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`.
- E2742 xrefs have SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5`. Every source verifies the literal relocation, Thumb register flow and actual transfer, with the original indexed tag at that pointer.
- The E2749 linked layout at `0x02000000` has SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71`. Local runs use Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4.

| Original consumer | Tagged output contract | Tags |
| --- | --- | ---: |
| `0x1cbe0c` | Original global and source-mask gates select the configured context. The wrapper prints its original prefix and tag through `0x2599b4`, formats the actual 32-bit input as eight uppercase hexadecimal digits through stock `snprintf`, and delivers it to the ring. | 6 |
| `0x4e7738` | The explicit caller gate and original context gate select the tail to `0x4e7700`. Cases exercise plain output and the original prefix and line-ending behavior. | 4 |
| `0x41c300` | The original classifier at `0x41c194` and class gates select the helper at `0x41c1b0`. Two classes exercise plain output and the original quoted string field plus line ending. | 5 |
| `0x259a74` | The original source window sets category 13, format pointer and variadic tagged label. The original writer runs stock `vsnprintf` through ARM entry `0x192210` with capacity `0x400`. The configured context gate also prevents formatting on the disabled path. | 5 |
| `0x1a223c` | The original source window branches to the join, which calls `0x2599b4`. The stock formatter and writer return to the original instruction after the call. With a disabled stream gate, the formatter still runs and zero ring bytes are written. | 5 |

The first three rows verify the source handoff and a separate returning wrapper run using declared register and stack inputs. The last two execute the recorded original source setup through the consumer and the original return site. The oracle independently evaluates supported 32-bit integer and string format conversions from the observed format pointer and actual original arguments. Unknown conversions reject the replay.

The cases compare the entire data ring, its neighboring ring and both pairs of indices. Normal runs emit 1,434 bytes in total. Alternate inputs start two bytes before the end of the ring and emit 1,514 bytes. All 25 disabled runs emit zero ring bytes. No guest call response is synthesized. The two traversal orders reproduce all 75 output cases. Full enclosing functions and runtime reachability remain open where only bounded caller windows were exercised.

## Reproduce

```sh
python -m tools.research.knowledge_map query 0x1cbe0c
python -m tools.research.libmpr_diagnostic_wrappers
python -m tools.research.libmpr_diagnostic_wrappers --reverse
```

The [address and output digest ledger](../libmpr-map/diagnostic-wrapper-contracts.jsonl) is pinned at SHA-256 `9cdd5fde748d73d40f9deacb1418485ca0eef5e83ad4fd0288ab0dfb1324b490`.
