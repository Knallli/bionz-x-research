# E9808 - Original linked replay of 241 M9R function contracts

2026-12-11. The original ILCE-6400 2.00 `libmpr.so` and its linked providers complete 241 internal Thumb function contracts at two load addresses. Four entries advance from `LOCATED` and 237 from `DECOMPILED` to `SPEC_READY`. The M9R function count remains 34,848. Overall weighted maturity advances from 73.00% to 73.08%.

## Inputs and selection

| Input | Identity |
| --- | --- |
| Updater `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Function rows and starting grades | Hash-checked updater SQLite index, E0885 replay index and E9651/E9807 high-p-code overlays |
| Thumb entry witnesses | E2757 and E2758 original direct branches or relocated Thumb pointers, independently rechecked against the ELF |
| Closure at `0x02000000` | Linked-set SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Closure at `0x06000000` | Linked-set SHA-256 `84b5eb48b995c2f3e327e90a67ecb3f782b0097540d06d9431634036d0da474c` |
| Local tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

A survey starts with 15,503 E0885 M9R entries that have a pinned original Thumb entry witness. The first closed paths yield 269 candidates at the original survey layout. Another 28 are left at their previous grades when alternate layouts encounter mutable image dependencies outside the local oracle. The accepted entries have identical owned original halfword sets at both checked bases. The extent used for each row comes from the original index. A branch into an admitted linked provider uses the provider from the pinned closure. A constant indirect target is followed only when its relocated value establishes its address, instruction mode and executable mapping.

## Observation and limits

The symbolic model enumerates supported feasible paths with bounds of 64 paths, 4,096 steps and 960 instructions. Separately, Unicorn executes the mapped original instructions for the generated satisfiable path inputs, boundary inputs and seeded inputs. It compares register results, memory access order and values, code execution and terminal return. No import returns are synthesized, and any case requiring an ITSTATE repair is rejected. Fixed-location image reads require a read-only mapping or a verified original PLT slot. The first layout covers 1,532 paths and 37,233 test inputs with 1,047,771 compared memory accesses. The per-address ledger records the pre-upgrade grade, exact ELF VA, witness, contract, owned halfword count and proof digest for each layout.

For example, the original relocation at `0x95de28` establishes Thumb entry `0x1935dc`. The four original halfwords of the function write `r1` to the 32-bit field at `r0+0x74` and return `r0`, using an 8-byte stack frame. The verifier checks 65 inputs at each layout. Entry `0x200da6` has 64 witnessed feasible paths and 1,535 replay inputs at the first layout. These contracts describe the bounded original call and its input state. Upstream object construction and the role of the fields on a recording path remain open where the original caller is unknown.

## Reproduce

```sh
python -m tools.research.knowledge_map query E0885
python -m tools.research.libmpr_m9r_contracts verify --db artifacts/analysis/libmpr-map/libmpr_map.sqlite
python -m tools.research.libmpr_m9r_contracts verify --db artifacts/analysis/libmpr-map/libmpr_map.sqlite --reverse
python -m tools.research.libmpr_object_replay verify --db artifacts/analysis/libmpr-map/libmpr_map.sqlite
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

The [original function contract ledger](../libmpr-map/original-m9r-contracts.jsonl) is pinned at SHA-256 `f3fc65ed2b8ace0e98d5dcb560b050d016256c9f944043f3a6ba1c5d202de19f`. Reapplying its grade changes moves zero rows.
