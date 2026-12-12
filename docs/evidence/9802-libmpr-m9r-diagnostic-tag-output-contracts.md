# E9802 - Complete M9R diagnostic tag delivery into a guest ring

2026-12-11. This experiment builds a scoped diagnostic argument-to-output contract for 574 ILCE-6400 updater `libmpr.so` tags. It uses the original call sites, wrapper and ring instructions, linked provider code, and explicit guest state. Credit is for the verified diagnostic use of the tag through its recorded handoff. Runtime reachability and the behavior of the surrounding tagged subsystem require separate evidence.

## Inputs and bounds

| Input | Identity |
| --- | --- |
| ILCE-6400 2.00 updater `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Linked E2749 layout | Target base `0x02000000`, linked-set SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| E9650 and E9652 handoff ledgers | SHA-256 `b481bb657dfdc134f0027e0bcc63293ff1f35733fca8234a413885e8cddfdd37` and `042fec157bd4d5f80e03087b2328a45e16de500c3efdbae1e78dca151d4cb665` |
| Baseline | `83bb92fda37d588953c8e85c828e207e73b555c9` |
| Toolchain | Python 3.15.2, Capstone 5.0.9, Unicorn 2.1.4 |

The original constructor at `0x7cb0a4` creates a diagnostic context. Its byte at `+8` enables output. The original constructor at `0x7ccf68` writes each ring descriptor as four ARM words at `+0/+4/+8/+0xc`, containing read-index pointer, write-index pointer, byte-buffer pointer and capacity, and clears both pointed-to indices. The replay publishes two original descriptors and a test context in bounded writable guest memory. It selects the in-memory output route and sets the original default limit value at `0xcec910` to `0xffffffff`. These are constructed entry conditions for an empty ring with room for the complete text. The replay stops at any Linux helper or unmapped boundary and supplies no callee responses.

## Contract and observations

| Stage | Original instruction evidence and independently checked result |
| --- | --- |
| Source handoff | Execute from the original E9650 or E9652 literal load up to its original `BL`. Confirm the exact original relocated string VA in the decoded argument register. There are 498 cases using ordinary argument profiles and 76 with explicit callee-saved memory bases. The latter use a re-decoded relocated pointer when available, or bounded guest object memory for the surrounding frame. |
| Wrapper | Run the linked original consumer from entry to return with the same original pointer in its decoded argument. Prefixes and separators come from the original relocated literals and decoded calls. The bounded formatting subset uses explicit strings and positive decimal arguments on two distinct inputs. |
| Ring delivery | For the direct string route, `0x7cbf4e` reads bytes until NUL and `0x7cbf42` sends nonzero bytes to `0x7cbe90`. `0x7ccff8` writes each byte to the buffer and `0x7cd006` updates the write position modulo the descriptor capacity. The oracle checks every byte of both rings, both read indices and both write indices. A complete run begins at index zero and a second begins two bytes before the end of the ring. |
| Control | The disabled wrapper path leaves both ring buffers and all four indices intact. `0x1938ba` sets its gate unconditionally, so its control passes an empty string and checks the same unchanged ring state. |

For example, the original instruction at `0x64ab54` loads the word at `0x64abc4`, and the instruction at `0x64ab56` passes the original string VA `0xa945b5` in `r0`. In the admitted ring state consumer `0x638324` writes precisely 19 bytes and updates the write position from `0` to `19`, or from `0x7bee` to `17`. Its disabled control leaves both rings intact. The ledger records the byte lengths and SHA-256 receipts without including firmware string bodies.

The result is 574 verified source handoffs and 1,722 complete original-code ring calls across the two output runs and the control for each tag. The unsupported format case at consumer `0x714564` keeps its previous grade. Buffer-full handling, the stdio route, and command-handler behavior remain outside this contract. The 574 tags reach `SPEC_READY` for their recorded diagnostic output use. Weighted maturity advances from 60.07% to 63.52%.

## Reproduce

```bash
python -m tools.research.knowledge_map query E9650
python -m tools.research.knowledge_map query E9652
python -m tools.research.libmpr_diagnostic_contracts build --out artifacts/analysis/libmpr-goal70/tag-output-final.jsonl
python -m tools.research.libmpr_diagnostic_contracts verify
python -m tools.research.libmpr_diagnostic_contracts apply
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

The [address and output receipt ledger](../libmpr-map/diagnostic-tag-output-contracts.jsonl) is pinned at SHA-256 `7fc5a6ff79ec6c4278e07669a732be736e5e3d4a446587ebcaa4e694485ecdfc`. A second application moves zero rows.
