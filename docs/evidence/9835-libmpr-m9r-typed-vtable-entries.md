# E9835 - M9R decompilation from typed original vtable entries

2026-12-11. The original ILCE-6400 v2.00 libmpr.so supplies 101 more complete, independently witnessed M9R Thumb bodies. Their entry chains start at original typed virtual function pointer slots. The same census establishes an interior Thumb entry in one earlier E9827 indexed extent. That prior whole-extent grade returns to LOCATED while the original proof receipt remains available.

## Witness construction

The updater library is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The index and original loader inputs are pinned to that image. The ELF independently defines three sized vtable symbols, none with off-index slot starts. The larger local class inventory is recovered through original `R_ARM_ABS32` vptr references to the three pinned libstdc++ class type-info variants. The verifier checks the original addend, real libstdc++.so.6 binding, original immutable name-pointer and type-info layout, then follows original type pointers to the class address points. A table extent needs a sized ELF object or an adjacent validated RTTI object or typed table header. Function-pointer runs without a validated upper boundary stay outside the proof.

Original reachable constructor code provides 87 exact `STR` witnesses. Raw literal-load and store encodings, unique reaching definitions and the original incoming `this` value agree. They anchor 62 typed original address points. Sixty of these also have a same-object call witness. This comprises 64 raw B/BL transfers between methods belonging to the same exact table with unchanged original `this`, and one typed in-body dispatch. Source modes are re-derived from the E9827 original entry roots and the pinned E9833 off-index proof.

The 60 qualified tables yield 732 previously unadmitted off-index Thumb slot starts. Each is an original `R_ARM_RELATIVE` Thumb function pointer inside the proved table extent. Direct successors use independently decoded raw B/BL transfers inside an indexed and then fixed complete partition. Only terminal indexed rows contribute grades. For one retained ownership correction, a slot at `0x00b23d30` in original address point `0x00b23c48` contains the exact Thumb value `0x0084348f`. Its validated direct chain ends at `0x007d5a18`, interior to the older E9827 extent `[0x007d5920,0x007d5c00)`. The original entry and p-code evidence remains preserved, and whole-extent single-entry ownership is superseded.

## Coverage and grade

| Check | Rows |
| --- | ---: |
| Previously held-out indexed rows reached through typed slots | 194 |
| Refused because of a distinct entry within the original extent | 26 |
| Refused because of an indirect branch | 15 |
| Refused by the instruction cap | 18 |
| Complete bounded CFG sent to Ghidra | 135 |
| Incomplete high-p-code rows | 8 |
| Conditional transfer cuts | 26 |
| Accepted complete high-p-code rows | 101 |

These 101 rows depend on 58 off-index slots from eight original class tables. Two static root and partition proofs agree on all final CFG bytes. Two fresh Ghidra 12.2 imports reproduce the original high-p-code bytes. E9651 checks the exact body, transfer targets, conditionals, returns and local SSA definitions. Supported external behavior and execution remain separate proof stages.

The compact ledger SHA-256 is `5b10ceb29a2e2dc8142848941912bd1017b7d8c15cdf153b0f12b1653cd5de0a`. It pins strict roots `899c87455d1f9ccf49a5c97d1747acff142350560910e3056b55132098a25506`, ancestry `2099a4d7f0b226265c4fba616cd8522007b54191490ba74cae7a82864ea76dfc`, CFG `ad390cb6e44bf328c0ae674ad05ce7f618c5a241a6114296dcfa0dcc8e63160a`, original high p-code `01deae1628209dc773bd8772c64535e1785d6246f3e2bca9e9b47bb186fa304d` and the complete 836-row non-indexed ownership inventory `a769ef249696749c1d789f245d02923e0cba06c60130ad793d358accc696f11e`. Original profiles were statically analyzed with Python 3.15.2, Capstone 5.0.7 and Java 27.0.1.1+4.

The 101 new LOCATED-to-DECOMPILED promotions add 0.02822280 weighted percentage points. Returning one E9827 row to LOCATED leaves a net increase of 0.02794337 percentage points. The pinned denominator remains 37,576.

## Reproduce

From repository root, use the existing pinned image, ignored SQLite and earlier exact E9833 off-index ancestry receipt. Preserve original inputs and use distinct output paths or review projects.

```bash
RUN=artifacts/analysis/libmpr-goal80/vtable-entries
PYTHONPATH=. python "$RUN/metadata.py"
PYTHONPATH=. python "$RUN/stores.py"
PYTHONPATH=. python "$RUN/peer_calls.py"
PYTHONPATH=. python "$RUN/recheck.py"
PYTHONPATH=. python "$RUN/closure_scout.py" --root-file strict-vtable-roots.json --label fresh
zsh "$RUN/run_ghidra.zsh" cfg-fresh.jsonl verifyfresh
python -m tools.research.libmpr_m9r_vtable_entries verify \
  --cfg "$RUN/cfg-fresh.jsonl" --roots "$RUN/strict-vtable-roots.json" \
  --closure "$RUN/closure-fresh.json" --offindex "$RUN/offindex-fresh.jsonl" \
  --pcode "$RUN/pcode-verifyfresh.jsonl"
python -m tools.research.libmpr_m9r_vtable_entries apply
```
