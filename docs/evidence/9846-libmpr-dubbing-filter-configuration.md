# E9846 - Original MP4 dubbing filter configuration

2026-12-11. The ILCE-6400 v2.00 MP4 dubbing configuration export projects an original table row into a 36-byte output and applies group-specific rate and mode fields. The original wrapper and its original tail provider return on all 216 fixtures at each of two ELF load bases.

## Original code and output layout

The source is updater `libmpr.so`, 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. `DubPlayRecToMp4::GetFilterConfigParam` owns the 56-byte indexed extent at `0x386404`, SHA-256 `63822cd98ef7007e6b45dd8c3b6e2d9fca94de6e421696868080da6ab80b88f2`. Its 21 original instructions end at the tail transfer `0x386432 → 0x37602c`. The final six bytes contain alignment and a relocated table pointer. The replay covers all 21 instruction PCs, checks the original device-selector table and runs the original linked clear call at `0x193d7c`. The independent oracle reads the pinned numeric definition rows.

The receiver is unused inside the wrapper. Original `r1` is the definition, `r2` is the device selector and `r3` is the caller's primary rate value. The first stack byte enables a secondary rate supplied in the next stack word. A third stack word is the output pointer. The six selector slots from `0x9bd37c` map original device values 1–6 to groups `(0,1,2,4,2,3)`. Other values select group 2. At `0x37604e..0x376068`, original code selects `0xc1c84c + 120 × definition + 24 × group` and copies six words from this row. The verification covers the six adjacent definition records 0–5, which have a linked table SHA-256 of `ccab421ed1f7053d55dd62efd4a9bac9a1e731f222c5a2667110944459689f77`.

| Group | Changes to the copied words |
| --- | --- |
| 0 | Output `+0x08` becomes primary rate minus `0x500000` modulo 2³². All twelve tail bytes remain zero. |
| 1 | `+0x0c` receives primary rate. `+0x10` also receives primary rate, except definition 2 sets it to `0x400000`. The bytes at `+0x18`, `+0x20` and `+0x21` become 1. |
| 2, 3, 4 | `+0x0c` and `+0x14` receive secondary rate. A nonzero enable byte selects the supplied word shifted left by 10 modulo 2³². A zero enable byte selects `0x100000`. `+0x10` and the three mode bytes follow the group-1 rules. |

The returned raw `r0` is the table's fifth word for group 0 and zero for the other groups. It is recorded as a register observation. Output parameters and guard regions are checked directly. No external recorder, codec or media device is involved.

## Verification and coverage

```sh
python -m tools.research.knowledge_map query 0x386404
python -m tools.research.libmpr_dubbing_filter_config verify
python -m tools.research.libmpr_dubbing_filter_config verify --reverse
```

The two traversal orders use original linked `libmpr.so` and libc at target bases `0x02000000` and `0x06000000`, Capstone 5.0.7 and Unicorn 2.1.4. The 216 cases use six definition records, all six explicit device selectors and three fallback selectors, and four primary/secondary-rate profiles. The profiles cover zero, subtraction underflow, high bits, shift wraparound and the distinction between the enable byte and its enclosing stack word. Earlier E2749's generic untyped passes did not complete the wrapper. The complete guarded original projections here establish the scoped contract. Arbitrary definition words beyond the pinned records, invalid pointers and downstream filter behavior are outside the replay. The M2B export and its one exact indexed function row reach SPEC_READY. The [pinned replay ledger](../libmpr-map/dubbing-filter-config-contracts.jsonl) is SHA-256 `87100fd678472743f7347d7d45ea1137081438acba8e1a5a1c6d6cbbc7a08e42`.
