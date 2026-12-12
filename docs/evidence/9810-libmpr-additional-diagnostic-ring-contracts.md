# E9810 - Additional original libmpr diagnostic ring output contracts

2026-12-11. This offline replay extends the E9802 diagnostic contract to
57 previously unproved tag outputs in the ILCE-6400 2.00 updater libmpr.so.
The original linked code transfers each tag's relocated pointer and writes
the expected record to the declared diagnostic ring. The contract is scoped
to each recorded tag use and the prepared ring state.

## Inputs and proof

| Input | Identity |
| --- | --- |
| Updater libmpr.so | 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 original address ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked layout | Base `0x02000000`, SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Prototype receipts | SHA-256 `76973b15abc74f24912cd7e2d089f1359c07f09f5de60f30bab5e20ed43f60cb` |
| Toolchain | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

The verifier matches the candidate against the pinned cross-reference, checks
that the selected C-string suffix still contains the original tag, and
re-derives the relocated Thumb literal-load handoff with the original
function boundary. It executes from the original literal load through the
handoff. It checks the exact pointer both before the final transfer and
on entry to the original consumer, verifies Thumb state, and compares LR
with the return instruction after each of 54 BLs or the unchanged value
across each of three tail branches. Six source cases have explicit
callee-saved live-ins for bounded caller frames. The remaining cases use
the existing object or zero-register fixture profiles. The selected
tag pointer is the only value carried into the separately configured
consumer output cases. Prior work established this scoped output method.
[E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9650](9650-libmpr-m9r-diagnostic-tag-consumers.md), [E9652](9652-libmpr-m9r-linked-diagnostic-tag-consumers.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

Each original consumer runs to an AAPCS-preserving return from an empty
guest ring initialized by the existing original constructors. The verifier
uses the relocated literals and decoded control inputs as its byte oracle.
It compares the entire output ring, its neighboring ring and both read/write
index pairs. The enabled, wrapped and negative controls are distinct runs.
The wrapped run starts two bytes before the end of the ring. It verifies
that the write position advances across the boundary. All 57 positive
lengths and output digests match the independent prototype.

| Additional consumer | Original instructions and exercised conditions |
| --- | --- |
| `0x4b5dc8` | `r1` is saved in r5, and the original code calls `0x7cb218` for the fixed text and the tag. r3 enables the context prefix and r2 selects the line ending. The two positive runs exercise both conditions. |
| `0x5b1462` | r1 is forced to 1 at `0x5b1464`. The branch at `0x5b1472` goes to the line-ending routine. Four empty-input controls still emit the required two terminal bytes. |
| `0x8f8fc0`, `0x8f8d74` | Each places the tag in r1 and reads the declared context pointer through its original relocated slot. The original tails select `0x7cb218` and `0x7cb230` respectively. The second emits a line ending. |
| `0x5c9bb8` | The original wrapper emits the fixed leading text, the saved pointer, and the fixed trailing text. The context/literals come from `0x5c9bdc`, `0x5c9be0` and `0x5c9be4`. |
| `0x70b624`, `0x42a248` | Original gates are loaded through `0x70b648` and `0x42a26c`. Both plain text and the prefix/string-field/suffix/line-ending path through the original inner formatter are exercised. |
| `0x39c404` | The original tail goes to `0x39b3e8` and its gate comes from `0x39b404`. |

Ten further consumers reuse the closed E9802 output rules. The 47 disabled
controls and 6 other empty-input controls emit no bytes. The exact normal
output totals 2,127 bytes, and the wrapped cases total 2,339 bytes.
No firmware string bodies or bytes are included in the output ledger.

The same 57 selected transfers and 171 output cases reproduced from an
independent invocation in both forward and reverse order. A successful
return and ring delivery concern the declared configured diagnostic path.
Application-level reachability, subsystem behavior, stdio delivery and
buffer-full paths remain open.

## Shard changes

| Shard | LOCATED to SPEC_READY | DECOMPILED to SPEC_READY |
| --- | ---: | ---: |
| M1A | 1 | 0 |
| M1B | 1 | 0 |
| M1C | 1 | 0 |
| M2A | 1 | 0 |
| M2B | 0 | 6 |
| M2C | 3 | 0 |
| M2D | 13 | 0 |
| M9R | 31 | 0 |
| Total | 51 | 6 |

The gain is 0.61097 weighted percentage points at the unchanged 998-tag
denominator. Every function, export, import and ABI grade is outside this
tag-output change.

## Reproduce

```sh
python -m tools.research.libmpr_additional_diagnostic_contracts verify
python -m tools.research.libmpr_additional_diagnostic_contracts verify --reverse
python -m tools.research.libmpr_additional_diagnostic_contracts plan
```

The [pinned digest and address ledger](../libmpr-map/additional-diagnostic-output-contracts.jsonl)
has SHA-256 `81f25735cb41c6fc586b0415fac50394ab1448c851fdd184df172f1def735fe1`.
The plan writes proposed shard copies only when given `--preview-dir`
with a new directory. Running the plan on the proposed copies moves
zero rows.
