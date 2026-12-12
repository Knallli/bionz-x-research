# E9807 - Additional bounded M9R decompilation from original entry witnesses

2026-12-11. The second libmpr.so high-p-code pass advances 1,066 remaining M9R function rows from `LOCATED` to `DECOMPILED`. It reproduces E2745 and E2753's Thumb entry-witness search directly against the updater image and applies the same local control-flow and dataflow checks as E9651.

## Inputs and selection

| Input | Identity |
| --- | --- |
| ILCE-6400 2.00 `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Historical E0885 replay | Index SHA-256 `c03e758ff83c0adbb552e6ca77d5b4dcc3d8d76125fc06cec8dfa33760034421` |
| Prior E9651 grades | Index SHA-256 `a6dfed917bac000e318ede158b5415fe4ea18baca50d36cc0d59b326fbcd9d30`; all 13,867 addresses excluded from the new cohort |
| Local tools | Python 3.15.2, Capstone 5.0.9 and Ghidra 12.2 with the E9651 arm64 decompiler and Java 27.0.1.1+4 |

The original function rows use the verified SQLite index. The witness scan starts from original exports and the pinned image's relocated Thumb pointers, follows direct original Thumb `BL` and tail branch edges, and rechecks every chosen entry site. It finds original entry witnesses for 1,969 of the 7,627 remaining M9R `LOCATED` rows. The census uses original branch and relocation identity as its admission gate, including 1,969 entries absent from the earlier successful E9651 overlay.

The independent decoder refuses 587 bodies and sends 1,382 exact row extents to Ghidra. For each admitted body, the tool checks the original instruction addresses and complete byte digest, control-flow edges, original calls and returns, and SSA operand definitions. Ghidra's analysis output is bounded to the verified row, with the direct-tail listing annotations used for E9651. Decompiler types and calls into external code remain separate research questions.

| Outcome | Rows |
| --- | ---: |
| Admitted with concordant SSA | 1,066 |
| Original conditional branch lost in optimized form | 258 |
| Incomplete decompilation | 42 |
| Unsupported p-code coordinate or operation | 7 |
| No p-code return | 6 |
| Ghidra body mismatch | 3 |

Two independent witness and CFG censuses produced identical bytes, SHA-256 `a822e229c625b7955b89cc4711afca9bf39b4facfd4712e3432a36fd0101712e`. Two fresh Ghidra projects reproduced raw p-code SHA-256 `cb2677e7c3aa978513f2279aa44ac96b4c4aa0b3473691442aa910ee92a23f18`. The admitted address and digest ledger is distinct from the original E9651 index, changes only the documented M9R function counts and leaves the original function denominator intact. The overall dashboard rounds to 73.00%.

## Reproduce

```bash
RUN=artifacts/analysis/libmpr-goal80
TREE=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.knowledge_map query E9651
python -m tools.research.libmpr_m9r_pcode_continuation census --db artifacts/analysis/libmpr-map/libmpr_map.sqlite --out "$RUN/extended-cfg.jsonl"
"$GHIDRA_HOME/support/analyzeHeadless" "$RUN/ghidra-project" ILCE6400-libmpr-v200-extended \
  -import "$TREE/nflasha15_unpacked/lib/libmpr.so" -loader ElfLoader -loader-imagebase 0x0 \
  -loader-loadLibraries false -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
  -postScript LibmprBoundedPcode.java "$RUN/extended-cfg.jsonl" "$RUN/extended-pcode.jsonl"
python -m tools.research.libmpr_m9r_pcode_continuation verify --cfg "$RUN/extended-cfg.jsonl" --receipts "$RUN/extended-pcode.jsonl"
python -m tools.research.libmpr_m9r_pcode_continuation apply
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

Use fresh paths and project names for repeats. The [address and hash ledger](../libmpr-map/bounded-pcode-continuation.jsonl) is pinned at SHA-256 `86137567617a5c59cab5e41b8e2b397c0e0a092534112842ea6729fc2c089f21`. Reapplying moves zero rows.
