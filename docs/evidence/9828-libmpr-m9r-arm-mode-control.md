# E9828 - M9R Thumb entry witnesses with A32 controls

2026-12-11. The stock ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. This tranche verifies 134 additional original Thumb function bodies for M9R. All 134 rows were LOCATED after E9827. The function denominator stays 37,576.


E9833 finds distinct original interior entrypoints in fourteen of these original 134 extents, including the example at `0x276998` below. The instruction-mode and Ghidra receipts remain available. The current dashboard keeps 120 DECOMPILED rows and returns the fourteen ambiguous extents to LOCATED. [E9833](9833-libmpr-m9r-guarded-table-entries.md)
## Inputs and selection

The starting population is the pinned E9823-disjoint M9R census. E9827 supplies its own accepted rows and a separate 167-row inventory of original indexed ranges containing a verified interior entry. The ownership refusal inventory is SHA-256 `8a2ee808986ba5f1860172f41d9972e79a02dd36262c0b6d7713b81082a37bf0`. Each refused range in that inventory includes its start, end, extra entry and the original source PC, transfer instruction and kind. [E9823](9823-libmpr-m9r-unwind-entry-decompilation.md), [E9827](9827-libmpr-m9r-direct-entry-chains.md).

The original little-endian `.ARM.exidx` words give the indexed start and a compact frame program, inline or in `.ARM.extab`. As in E9823, the restricted Thumb prologue walk reconstructs exact saved slots and tests the inverse frame program through restored SP, LR and at least one callee-saved register. This tranche tests word-aligned starts. The frame match alone cannot determine instruction mode. The original EHABI defines the meaning of the index and frame programs. [Arm EHABI32](https://github.com/ARM-software/abi-aa/blob/main/ehabi32/ehabi32.rst#exception-handling-tables)

For each matching Thumb frame, the A32 alternate decode tests all 16 incoming NZCV combinations within the first twelve original words, bounded by the indexed body. The walk follows only conditionally skipped words and a restricted list of flag-preserving integer fallthroughs without PC, CPSR or SPSR operands. An unknown instruction is accepted as an A32 refusal only if Capstone fails to decode that word and Unicorn Cortex-A9, in user A32 state at the same PC and flags, reports `UC_ERR_INSN_INVALID` for that single original word. A possible branch, memory access, status change, register list, or unresolved word stops the control. This yields a positive original Thumb unwind match and a negative A32 control that reaches an invalid original word for every tested flag state. It assumes the indexed range is an ordinary unwindable body and verifies locality and ownership independently. A passing result supplies instruction-mode evidence for the body. It does not execute the full Thumb function. [Arm procedure-call standard](https://github.com/ARM-software/abi-aa/blob/main/aapcs32/aapcs32.rst#the-cpsr)

## Observations

| Check | Rows |
| --- | ---: |
| Word-aligned indexed starts with exact original Thumb frames | 4,341 |
| Alternate A32 prefix refused under all 16 incoming flag states | 195 |
| Already in E9827 | 24 |
| Excluded by the independent original ownership inventory | 6 |
| Refused by bounded decode for an indirect branch | 15 |
| Admitted to fresh Ghidra imports | 150 |
| Ghidra incomplete C or omitted original conditional transfer | 16 |
| Complete concordant original bodies advanced to DECOMPILED | 134 |

For example, `0x276998` is an indexed 176-byte body with the EHABI entry at `0xbbf5bc`. The Thumb prefix saves `r4`, `r5`, `r7` and LR, with SP reduced by 16 bytes at the matching point. The A32 control reaches its first invalid original word at either `0x276998` or `0x27699c` over the flag combinations. The complete bounded Thumb CFG and high-p-code rows agree after each Ghidra import.

Two fresh Ghidra 12.2 imports reproduce high p-code SHA-256 `b45639b44f69cb16aa72ddae44208ff78c389e9b65ea17fac6ef6b30bdfb0680`. The [pinned compact ledger](../libmpr-map/bounded-pcode-arm-mode-control.jsonl) is SHA-256 `d883853faab48bdee990a1c9d69f416cf84b3eeb526a6e60f925907adee829ec`. Its original CFG census is SHA-256 `a51bdd877eb2b354755c1d2ccf7caaae7846d36250df1ec00493be8c42d205a5`. Local tools include Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4. The CFG and high-p-code agree on the function body, original transfer targets and conditional branches. Effects of called code and native execution of each Thumb body remain separate proof stages.

## Reproduction

```sh
RUN=artifacts/analysis/libmpr-goal80/exidx
TREE=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.knowledge_map query E9827
python -m tools.research.libmpr_m9r_entry_chains census --cfg "$RUN/chains-fresh.jsonl" \
  --chain "$RUN/ancestry-fresh.json" --ownership "$RUN/ownership-fresh.jsonl"
python -m tools.research.libmpr_m9r_arm_mode census --ownership "$RUN/ownership-fresh.jsonl" \
  --out "$RUN/arm-cfg-fresh.jsonl"
"$GHIDRA_HOME/support/analyzeHeadless" "$RUN/ghidra-a32" M9R-A32-Fresh \
  -import "$TREE/nflasha15_unpacked/lib/libmpr.so" -loader ElfLoader -loader-imagebase 0x0 \
  -loader-loadLibraries false -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
  -postScript LibmprBoundedPcode.java "$RUN/arm-cfg-fresh.jsonl" "$RUN/arm-pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_arm_mode verify --cfg "$RUN/arm-cfg-fresh.jsonl" \
  --pcode "$RUN/arm-pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_arm_mode apply
```

Use a new Ghidra project name for each import. Reapplying moves zero function rows.
