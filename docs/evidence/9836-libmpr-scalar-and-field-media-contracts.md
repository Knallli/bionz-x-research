# E9836 - Original scalar media and record-field helpers

2026-12-11. The original ILCE-6400 v2.00 `libmpr.so` completes fourteen original media conversion exports and their unique indexed function rows at `0x02000000` and `0x06000000`. The updater library is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Eight M1A, four M2F and two M9R exports already carry E9805 credit. This complementary replay verifies typed fields, guards and complete original return paths.

## Exact operation classes

| Original ELF VA | Original effect |
| --- | --- |
| `0x4b2ed0`, `0x4b2f00` | Highlight theme table conversions for input selectors 0 through 3. Forward results are `0, 2, 3, 1` and reverse results are `0, 3, 1, 2`. Higher values preserve the destination and return `0x88000009`. |
| `0x4b2f30`, `0x4b2f60` | Highlight movie status conversions for selectors 0 through 3. The direction at `0x4b2f30` writes `1, 2, 3, 0`, and `0x4b2f60` writes `3, 0, 1, 2`. Both use the same out-of-range behavior as the theme helpers. |
| `0x4cd578`, `0x4cd5c2` | Original dubbing support and selection helpers. The shared `0x4b588e` extracts bit 5. The support helper returns either zero or 5. The selection helper uses mode-specific masks `0x10d`, `0x8` and `0x18`, or the exact subset intersection given the destination and mode. |
| `0x72334e`, `0x7233ac` | Original GPS shape converters copy identical declared byte and halfword fields. Words at `+0`, `+0x08` and `+0x1c` copy only for selectors 0 and 1. Guarded unused bytes and the original source are preserved in both directions. |
| `0x72345c` | Panorama flags at destination `+0`, `+0x08` and `+0x1c` control the relevant fields. Geometry, when supplied, projects four source words at `+0x10..+0x1c` into destination `+0x0c..+0x18`. The loaded selector at source `+0x0c` becomes `0xff` for input beyond 1. The source pointer can be absent on the original no-geometry paths. |
| `0x723cce` | Original aspect selector outputs `1, 0, 2, 2, 2, 2, 3` for values 0 through 6, with a default of 2. |
| `0x723d10`, `0x723d80`, `0x723e8c`, `0x723ecc` | Gamma and color-primary validation and copy. Both directions share identical respective sets of twenty and eight accepted values. All unsupported values preserve the destination and return 1. |

## Verification

The independent oracle enumerates each discrete table and set, supported and unsupported codes, source and destination bit-mask combinations, nontrivial source records and distinct caller guards. Both load layouts complete 1,599 exact original cases. Every reachable start in each indexed export body is observed. Original input memory, output bytes, guards, status and normalized execution receipts match. No external call substitutions were needed. The input state consists of typed source and destination records, selector values, and the original linked closure. The proofs apply to the listed helper bodies and leave acquisition and the meaning of the translated values in running camera workflows open.

The [pinned ledger](../libmpr-map/scalar-media-contracts.jsonl) is SHA-256 `995b2f20b7c57a5a4af4b4bf4acb7525c0544132c0ae70052651e0b90b687320`. It names the exact symbols and body sizes and records instruction and output digests at both layouts. The local tools are Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4.

```sh
python -m tools.research.knowledge_map query PubUtil
python -m tools.research.libmpr_scalar_media_contracts verify
python -m tools.research.libmpr_scalar_media_contracts verify --reverse
```
