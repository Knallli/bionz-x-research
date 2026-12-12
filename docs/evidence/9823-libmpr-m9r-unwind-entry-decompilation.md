# E9823 - M9R decompilation from original unwind and branch entries

2026-12-11. The updater `libmpr.so` yields 1,156 more independently witnessed M9R Thumb functions whose bounded Ghidra high p-code agrees with the original code. All move from `LOCATED` to `DECOMPILED`.

## Entry witnesses

The updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Start and end addresses use the verified E2749-linked image and updater SQLite index. The starting cohort is the 6,557 M9R `LOCATED` rows after the E9651, E9807 and E9808 proofs. The verifier rechecks the historical ledger and excludes its prior promoted addresses.

The original `.ARM.exidx` PREL31 entry anchors a function at an exact executable address. For halfword-aligned entries that cannot be ARM instruction starts, the verifier compares compact inline or `.ARM.extab` unwind operations to the original Thumb prologue. It recognizes the supported integer saves, stack adjustments and frame register definitions. The unwind must recover the original SP and LR from matching saved stack positions. It also must recover at least one callee-saved integer register. No generic exception table or unsupported operation establishes a seed. [Arm EHABI32](https://github.com/ARM-software/abi-aa/blob/main/ehabi32/ehabi32.rst#frame-unwinding-instructions), [Arm ELF ABI](https://github.com/ARM-software/abi-aa/blob/main/aaelf32/aaelf32.rst#elf-header).

The source pass recomputes prior verified relocation and branch witnesses. It follows exact original `BL` and tail branch edges from bounded Thumb prefixes of independently known entries. It excludes overlapping instruction decodes, stops through instructions with unsupported transfer semantics, and excludes inferred jump-table successors. A separate wave starts at 749 matched halfword-aligned unwind entries. It finds original Thumb source branches for 272 additional `LOCATED` rows. The earlier witness wave provides another 231 candidate rows, with overlap across sources removed before checking the CFG.

## Decompilation checks

The independent decoder reviews 1,219 distinct candidates and admits 1,181 exact CFGs to Ghidra. The remaining 38 have an indirect branch, exceed the instruction limit, have an undecodable instruction, or leave the indexed extent. Ghidra then meets the original-byte, control-flow and local SSA requirements for 1,156. Thirteen have incomplete decompilation and twelve lose a conditional transfer in p-code and keep their original grade.

| Accepted source | Rows |
| --- | ---: |
| Halfword-aligned entry with matching original unwind frame | 711 |
| Direct branch from the unwind-entry wave | 258 |
| Direct branch from the earlier verified source wave | 187 |
| Total | 1,156 |

Both census invocations reproduce SHA-256 `7e538c7942b47f8d4362cb6fcc4a5343b51227416e9ee4722da0de3fb97d0d61`. Two fresh Ghidra 12.2 imports reproduce the original high-p-code output bytes, SHA-256 `ccfb580b2c236636c19efab7dc2afea7fc5064a6c202382a79d31a05efe916be`. The toolchain also uses Python 3.15.2, Capstone 5.0.7 and Java 27.0.1.1+4. The [compact decompilation ledger](../libmpr-map/bounded-pcode-unwind-entries.jsonl) is pinned at SHA-256 `b2ec1ebc287af395fbe8a8cec26c0fc43f2a61c8f280a72bb6bd772f63d754bd`. Full original execution and external call behavior remain separate proof requirements.

## Reproduction

```sh
RUN=artifacts/analysis/libmpr-goal80/exidx
TREE=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.knowledge_map query E9807
python -m tools.research.libmpr_m9r_unwind_entries census --db artifacts/analysis/libmpr-map/libmpr_map.sqlite --out "$RUN/cfg-fresh.jsonl"
"$GHIDRA_HOME/support/analyzeHeadless" "$RUN/ghidra" M9R-EHABI-Control \
  -import "$TREE/nflasha15_unpacked/lib/libmpr.so" -loader ElfLoader -loader-imagebase 0x0 \
  -loader-loadLibraries false -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
  -postScript LibmprBoundedPcode.java "$RUN/cfg-fresh.jsonl" "$RUN/pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_unwind_entries verify --cfg "$RUN/cfg-fresh.jsonl" --pcode "$RUN/pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_unwind_entries apply
```

Use a new Ghidra project name for each import. Reapplying moves zero function rows.
