# E9651 - Bounded M9R decompilation with independent Thumb control-flow checks

2026-12-11. Ghidra translated 13,867 previously `LOCATED` M9R functions to high p-code under a bounded analysis policy. The admitted translations match an independently decoded original instruction body and retain its calls, tail transfers, conditional branches and returns. These per-row decompilations describe local operations and dataflow at original offsets. External functions remain explicit call boundaries, and reconstructed parameter types are hypotheses. No rows receive `SPEC_READY` from this experiment.

## Inputs and tools

| Input | Identity |
| --- | --- |
| ILCE-6400 2.00 updater `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Address and grade baseline | `b2f05303f8e47cf377480076286fa75de2b742a8`, fixed 37,576 functions; E0885 historical object-replay ledger and E2757/E2758 entry-witness ledgers |
| Independent Thumb decoder | `elf_linked_specs.decode_row`, Python 3.15.2, Capstone 5.0.9, pinned `tools.research.libmpr_indexer` SQLite |
| Ghidra | [12.2 release](https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build), archive SHA-256 `2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67`, Java 27.0.1.1+4 |
| Local ARM64 decompiler | Built from the release's `Ghidra/Features/Decompiler/src/decompile/cpp` using `make -j5 'CXX=clang++ -std=c++17' 'ARCH_TYPE=-arch arm64' 'ADDITIONAL_FLAGS=-mmacosx-version-min=11.0' ghidra_opt`. Installed within the local release tree as `Ghidra/Features/Decompiler/os/mac_arm_64/decompile`; SHA-256 `61fa790ff6c278e036023e343855dd9d33b672bda4f106acf7f9eef114c4ca1d`. |

## Admission rule

1. Select the historical `LOCATED` rows of E0885. For each, require a separately pinned E2757/E2758 Thumb entry witness and recheck its instruction or relocation. Decode only within the symbol-index row extent, following control flow from that entry. Reject unresolved computed branches, system instructions, overlapping instructions and transfers that disagree with the original code map.
2. Load the ELF at base zero without global auto-analysis or provider library imports. Decode the same instruction addresses under Thumb context and verify the byte length, digest and function body. Ghidra marks only the independently proved direct tail sites as `CALL_RETURN` so the target remains a separate calling boundary in the decompilation. This is a Ghidra listing annotation. The original guest bytes are preserved.
3. Keep the high-p-code SSA graph only when the two engines agree on the original raw direct transfers and returns. Require every high-p-code block and operation to be inside the decoded instructions, every referenced SSA definition to exist, every raw direct or indirect call site to retain a p-code call, every raw conditional branch site to retain a conditional operation, and each original return to retain a p-code return. Reject unresolved computed branches, unhandled user operations and decompiler diagnostics. The generic alias warning for overlapping global symbol names is allowed; its labels are excluded from the interpretation.

The result includes the operands of each local operation and the definitions that supply them, successors at conditional joins, memory access widths, return values, and explicit calls where local analysis ends. It does not interpret opaque callees, treat an inferred type as a firmware field ABI, or assert that every decompiled path is reachable on the camera. For example, the translation at `0x00193870` covers its original conditional path, two high-p-code stores and one load across three blocks; the separate receipt at `0x001a3df8` preserves seven explicit calls across eight blocks. The ledger records the instruction and SSA graph digests and operation counts without decompiler text or firmware strings. `LOAD`/`STORE` counts refer to those opcodes only; Ghidra can also represent recognized storage in a `COPY` varnode.

## Results

| Check | Rows |
| --- | ---: |
| E0885 `LOCATED` rows reviewed | 21,494 |
| No qualifying entry witness | 6,914 |
| Independent control-flow decode refused | 430 |
| Sent to bounded Ghidra decompilation | 14,150 |
| Admitted with concordant SSA | **13,867** |
| Original conditional branch lost in optimized form | 230 |
| Incomplete decompilation text or warning | 37 |
| Unsupported p-code operation or coordinate | 7 |
| No p-code return | 6 |
| Ghidra function body disagreed | 3 |

The 13,867 rows add an overlay to the immutable E0885 ledger. M9R changes from 21,494 to 7,627 `LOCATED` and from 12,425 to 26,292 `DECOMPILED`. The overall weighted dashboard advances from 54.66% to 58.54%. The denominator and `SPEC_READY` counts are preserved. The bounded replay fixtures from E0885 remain historical observations; a returned contract is not asserted from these static translations. The initial unbounded auto-analysis failed at the Java heap limit and produced no grades.

## Reproduce

```bash
TREE=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev
DB=artifacts/analysis/libmpr-map/libmpr_map.sqlite
RUN=artifacts/analysis/libmpr-goal60
python -m tools.research.knowledge_map query E0885
python -m tools.research.knowledge_map query E2757
python -m tools.research.knowledge_map query E2758
python -m tools.research.libmpr_m9r_pcode census --tree "$TREE" --db "$DB" --out "$RUN/m9r-located-own-cfg.jsonl"
"$GHIDRA_HOME/support/analyzeHeadless" "$RUN/ghidra-project" ILCE6400-libmpr-v200-bounded \
  -import "$TREE/nflasha15_unpacked/lib/libmpr.so" -loader ElfLoader -loader-imagebase 0x0 \
  -loader-loadLibraries false -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
  -postScript LibmprBoundedPcode.java "$RUN/m9r-located-own-cfg.jsonl" "$RUN/ghidra-m9r-full-results.jsonl"
python -m tools.research.libmpr_m9r_pcode verify --cfg "$RUN/m9r-located-own-cfg.jsonl" --receipts "$RUN/ghidra-m9r-full-results.jsonl"
python -m tools.research.libmpr_m9r_pcode apply
python -m tools.research.libmpr_object_replay verify --db "$DB"
```

Use a new receipt path and project name for each rerun. Create the project directory before invoking Ghidra. The `census` command refuses to overwrite a receipt and matches CFG SHA-256 `31a3b0dba6dc102e7ac5fe3985e2235351ca692aeef9b906431af15a2d302772`. The [overlay index](../libmpr-map/bounded-pcode-index.json) pins its own parts and the E0885 index. Each ordered row holds the VA, decoded-byte SHA-256, canonical SSA SHA-256, and the counts for blocks, operations, loads, stores, calls, conditional branches and returns.

A second independent census produced the same CFG digest. Two fresh bounded Ghidra imports produced identical raw receipt SHA-256 `dddfbb9f1aa16ab09c6e704ea36e64cb1e75044bf63ee272459f816595c7014a`. Both passed overlay comparison. Reapplying the overlay moved zero rows.
