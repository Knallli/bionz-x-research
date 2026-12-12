# E9833 - M9R decompilation through original guarded branch tables

2026-12-11. The original ILCE-6400 v2.00 libmpr.so supplies 600 more independently witnessed Thumb bodies with complete bounded Ghidra high p-code. Each accepted path from a verified original Thumb source contains at least one positively bounded TBB or TBH dispatch. The 600 terminal indexed M9R rows advance from LOCATED to DECOMPILED. The stronger ownership census also returns 15 earlier rows to LOCATED. The net increase is 585 DECOMPILED rows.

## Original mode and table evidence

The updater library is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The linked image and function index must carry that identity. The starting cohort is 4,105 post-E9827 LOCATED rows after excluding the preliminary A32 control population and all earlier identified ownership refusals. The compact ledger pins 356 distinct reserved starts from those two inventories, including all 134 final E9828 graded rows. No final E9833 address overlaps any of the 1,005 original E9827 CFG attempts.

A bounded Thumb flow walk starts from E9827's trusted source inventory. In addition to original immediate B and BL edges, the verifier accepts a PC-relative TBB or TBH only after a same-register immediate CMP and a BHI default branch with contiguous fall-through and unique recorded predecessor edges at the guard and table instructions. Raw bitfield decoding independently matches the compare, unsigned HI condition, index register, entry width and jump movement. The untaken BHI bounds the unsigned index from zero through its exact immediate. The original inline table starts after the four-byte branch instruction. Each unsigned byte or halfword selects twice its value as a forward Thumb offset from that table base. All destinations lie inside the admitted original source extent and have a decoded instruction start. Other accepted table ranges and decoded instruction bytes do not overlap this table, and no dynamic relocation touches its offsets. The installed Ghidra ARM/Thumb data specification independently uses the next instruction address for both the PC-relative table read and the destination base.

The census rebuilds the branch closure with all intermediate entry starts fixed before admitting any final row. An indexed row with a distinct witnessed interior entry is excluded. For example, original source `0x007672e8` enters CMP `0x00767602`, BHI `0x00767604` and TBB `0x00767606`. The guard bounds the index to 0 through 7, with default `0x00767628`. The table occupies `[0x0076760a,0x00767612)`, and the verified switch route reaches BL `0x0076768e` to indexed function `0x00194830`.

The exploration also checked original relocated PC-relative literal loads into same-path BLX or BX registers. The unique-definition rule found zero additional eligible addresses. The pinned cohort is entirely table-derived.

## Ownership audit

The full fixed closure has 8,073 verified entries absent from the original function index. Auditing the 964 archived E9827 extents and 134 archived E9828 extents finds 21 distinct interior entrypoints across 15 indexed owners. One owner is from E9827 and fourteen are from E9828. The earlier Ghidra and mode receipts are preserved. The dashboard withdraws credit for those full indexed rows until their distinct entries and body boundaries can be accounted for. The [pinned ownership audit](../libmpr-map/guarded-table-earlier-ownership.json) lists the original typed ancestry for all 21 conflicts, SHA-256 `fff313e291495b5d5fbeae858a15624353c09b3958cf9d8123102419caa0ed3f`.

## Coverage and grade

| Check | Rows |
| --- | ---: |
| New held-out mode witnesses through proven tables | 761 |
| Refused because the index extent contains a distinct entry | 95 |
| Refused because the body has an indirect branch | 38 |
| Refused because the body exceeds the instruction cap | 6 |
| Complete bounded CFG sent to Ghidra | 622 |
| Ghidra conditional transfer cut | 20 |
| Unsupported p-code coordinate or operation | 2 |
| Accepted complete high-p-code rows | 600 |

The accepted rows depend on 113 distinct original tables, 81 TBB and 32 TBH. An independent Cortex-A9 Unicorn control executes the original compare, guard and table instructions for every in-range selector, plus `bound+1` and `0xffffffff` for each default branch. The 1,071 in-range and 226 default cases stop before the selected target instruction, with exact original PC traces and target addresses. The control digest is `70dd6630b993ad978d2cf885e90cdde3baed45f5464a0f8cd50a3ce8c423e6bd`. The E9651 verifier matches every accepted body against its original Thumb bytes, transfer targets, conditionals, returns and local SSA definitions. Original-code returning execution and external effects stay outside this grade.

Both strict fixed-boundary censuses, including the table-only control with four workers, reproduce CFG SHA-256 `a34a92cee58671b33d0672f1ff9e10439e6bab44040ba94577427b8dee4073b0`. The canonical table-only ancestry SHA-256 is `fc005d5861a6a4cc5d74bfa731dd521421b199743fad6b13e919a757fd6b4afb`. Two fresh Ghidra 12.2 imports reproduce high-p-code SHA-256 `0bd8843b876f27e8d3e75ea093989ec47aa971996ea1c8652dc6ba4b1c5d52de`. The host toolchain is Python 3.15.2, Capstone 5.0.7 and Java 27.0.1.1+4.

The compact `docs/libmpr-map/bounded-pcode-guarded-tables.jsonl` contains original ELF addresses, counts and hashes. Its SHA-256 is `4ae9e04a570675d272538864dd4d6aa947051da5b3c986cca2b721192f0735f4`. The combined dashboard update adds 600 distinct M9R decompilations and removes 15 earlier full-body credits, a net weighted maturity increase of 0.16346870 percentage points.

## Reproduce

From repository root with the pre-existing firmware tree, ignored SQLite index and pinned compact ledger, use distinct Ghidra project names for each run.

```bash
RUN=artifacts/analysis/libmpr-goal80/indirect-entries
TREE=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.knowledge_map query E9827
python -m tools.research.libmpr_m9r_guarded_tables census --cfg "$RUN/cfg-fresh.jsonl" --paths "$RUN/paths-fresh.json" --ownership "$RUN/ownership-fresh.jsonl" \
  --earlier-ownership "$RUN/earlier-ownership-fresh.json"
"$GHIDRA_HOME/support/analyzeHeadless" "$RUN/ghidra" M9R-Guarded-Table-Fresh \
  -import "$TREE/nflasha15_unpacked/lib/libmpr.so" -loader ElfLoader -loader-imagebase 0x0 \
  -loader-loadLibraries false -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
  -postScript LibmprBoundedPcode.java "$RUN/cfg-fresh.jsonl" "$RUN/pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_guarded_tables verify --cfg "$RUN/cfg-fresh.jsonl" --paths "$RUN/paths-fresh.json" --pcode "$RUN/pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_guarded_tables control --paths "$RUN/paths-fresh.json"
python -m tools.research.libmpr_m9r_guarded_tables apply
python -m unittest tests.test_elf_linked_specs tests.test_libmpr_object_replay tests.test_libmpr_phase0 -q
```
