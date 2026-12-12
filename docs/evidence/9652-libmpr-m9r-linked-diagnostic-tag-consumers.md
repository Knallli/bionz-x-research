# E9652 - Linked M9R diagnostic tag and format arguments

2026-12-11. On ILCE-6400 2.00 updater `libmpr.so` (12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`), 204 additional M9R tag pointers reach decoded diagnostic string or format consumers. This extends [E9650](9650-libmpr-m9r-diagnostic-tag-consumers.md) with 21 entries whose bounded original-code replay reaches the first read of the tagged input. It leaves caller reachability and production diagnostic context configuration open.

## Argument contracts

| Entries | Tag argument | Original code handoff |
| --- | --- | --- |
| `0x39b3c8`, `0x39b3e8`, `0x39b408`, `0x39b428`, `0x8e0e08` | `r0` | Load an enable byte into `r1` and call `0x7cce48`; the original `r1` controls whether a later line ending is attempted. |
| `0x3d8e58`, `0x4b5d94`, `0x4cebec`, `0x874968` | `r1` | Preserve the text pointer in `r5` or `r6` across `0x7cb270` and any fixed prefix output. Restore it into `r1` for `0x7cb218` at `0x3d8e74`, `0x4b5db0`, `0x4cec06`, or `0x87497c`. |
| `0x4e7700` | `r0` | Preserves text in `r4`, reads the context enable byte via `0x7cb0c0`, conditionally emits a prefix, then moves `r4` into `r1` for `0x7cb218` at `0x4e7722`. |
| `0x611f34`, `0x61236c`, `0x61260c` | `r0` | Preserve text in `r4`; emit fixed fields and numeric values with the context held in `r6`; move the saved text to `r1` and tail-call `0x7cb230`. |
| `0x6383e0`, `0x6cdd4c`, `0x8f8cb8` | `r0` | Move text to `r1`. The first and last read a context through a pointer slot and transfer to `0x7cb230` and `0x7cb218`. The middle entry loads a fixed context address and transfers to `0x7cb230`. |
| `0x6f248c` | `r0` | Saves variadic arguments, checks `0x6e220c`, and passes the saved format argument as `r1` to `0x6f2384`; the first format-byte load is `0x6f241e`. |
| `0x714564` | `r2` | Checks `r0`, loads the saved format pointer into `r1` at `0x714576`, and calls `0x7142e8`. In the enabled byte-walk mode `0x714532` reads the format byte. |
| `0x7870bc`, `0x7871f2`, `0x8cbfa6` | `r0`, `r1`, `r0` respectively | Pass text to `0x7cce48` directly or via `0x7871cc`, with the decoded enable check. |

The E9650 pointer-flow checker now also has an explicit mode that follows up to 96 bytes of fallthrough, across returning calls that obey the AAPCS. The propagation forgets the caller-saved registers at each call and carries an unchanged pointer only through preserved registers or exact copies. It stops on a non-fallthrough edge or a predicated instruction. This locates the actual pointer input, including in wrappers where a separate prefix call precedes its consumption.

## Replay and result

`elf_linked_specs.LinkedImage` supplies the original, hash-pinned ELF providers at the concrete E2749 layout. The logger record and both ring descriptors are produced by executing the original `0x7cb0a4` and `0x7ccf68` initializers. The test publishes those objects in explicitly constructed guest state and enables the relevant diagnostic paths. It checks the input address and byte just after `0x7cbf4e`, `0x6f241e` or `0x714532`. On prefix paths, the observer allows the earlier prefix reads to run and stops only at the tested input. The original linked code supplies arithmetic operations such as `__aeabi_uidivmod`; an earlier unlinked probe had stopped there. Two runs each match all 42 boundary cases. No synthesized returns, command handlers or device activity are involved.

```bash
python -m tools.research.knowledge_map query E9650
python -m tools.research.libmpr_tag_consumers build --extended --out artifacts/analysis/libmpr-goal60/diagnostic-tag-consumers-linked.jsonl
python -m tools.research.libmpr_tag_consumers verify --extended
python -m tools.research.libmpr_tag_consumers replay --extended
```

The [address ledger](../libmpr-map/diagnostic-tag-consumers-linked.jsonl), SHA-256 `042fec157bd4d5f80e03087b2328a45e16de500c3efdbae1e78dca151d4cb665`, excludes all 371 E9650 tags and contains one checked handoff per added tag. The new grades are `DECOMPILED`, bringing the weighted dashboard from 58.54% after E9651 to 59.61%.
