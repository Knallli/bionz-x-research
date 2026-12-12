# E9827 - M9R decompilation through original direct entry chains

2026-12-11. The original ILCE-6400 v2.00 libmpr.so supplies 964 new Thumb function decompilations through direct call and tail branch chains. Each accepted chain includes at least one independently reached intermediate address that has no function index row. The terminal addresses are distinct M9R function entries that remained LOCATED after E9823. This advances those rows to DECOMPILED.


E9833 identifies an original guarded-table tail to `0x00528764` within the indexed body `0x005286e0..0x005287a4`. The recorded exact initial Ghidra results retain all 964 addresses. E9835 independently witnesses `0x007d5a18` within the indexed body `0x007d5920..0x007d5c00`. The current dashboard keeps credit for 962 rows and returns both overlapping rows to LOCATED. [E9833](9833-libmpr-m9r-guarded-table-entries.md), [E9835](9835-libmpr-m9r-typed-vtable-entries.md).
## Original instruction witnesses

The updater library is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The original linked image and the SQLite function index are verified against that identity. The pinned earlier M9R evidence and its immutable ledger derive a starting population of 5,401 LOCATED rows.

The verifier starts from 22,599 trusted original Thumb entries. It independently regenerates E2745/E2751/E2753 branch and pointer roots, and includes defined Thumb exports, previously proved internal leaves, E9823 entries, and original relocated initialization and finalization words. At each bounded root it visits only reachable Capstone instructions, stopping inference through register branches and unverified table successors. The original B and BL instruction halfwords independently confirm the exact Capstone transfer site and destination. Each accepted transfer stays in Thumb mode by its instruction encoding. Halfword conflicts within a source discard that source.

The first closure admits exact destinations outside the function index as intermediate entry witnesses. These intermediate addresses carry no grade. The second closure fixes all discovered entry and indexed boundary addresses before repeating every source transfer check. Both passes discover the same numbers at each depth. Candidate rows containing another witnessed entry within the original indexed extent are excluded. For example, export `0x0089b9bc` reaches `0x008744c4` through BL at `0x0089ba16`, then intermediate `0x0019af38` through BL at `0x0087466e`, and finally indexed function `0x0019aef2` through BL at `0x0019af44`.

ELF metadata inquiry found no remaining dynsym function identity, mapping symbol or frame-debug entry. The 711 relocated initialization words include 3 exact remaining M9R entries and 5 non-indexed Thumb addresses. Their 3 exact entries enter the static candidate screen alongside the 1,238 new B/BL-witnessed rows. The preliminary guarded-table and sequential hypotheses remain outside the final fixture. The second closure witnesses 2,137 of 5,401 remaining rows, which includes 899 prior roots already independently identified, and reaches 1,238 newly witnessed addresses via B/BL.

## Bounded row and decompiler checks

| Screen | Rows |
| --- | ---: |
| B/BL discoveries and 3 exact array anchors | 1,241 |
| Another independently witnessed entry within the indexed extent | 167 |
| Indirect branch | 39 |
| Exceeds instruction cap | 28 |
| Decode leaves row or reaches an undecodable instruction | 2 |
| Admitted exact original CFGs | 1,005 |
| Ghidra body mismatch | 3 |
| Ghidra incomplete decompilation | 14 |
| Conditional transfer missing in high p-code | 24 |
| Accepted complete high-p-code rows | 964 |

The accepted rows meet E9651's body-byte, transfer-target, conditional, return and local SSA concordance. All 964 have at least one non-indexed ancestor with an independently verified entry path. This is a static decompilation grade. External function semantics, indirect branch targets and original-code return replays remain open.

Two independent source censuses, using 6 and 4 workers, reproduce CFG digest `8af91f96007d81a60012f3f779ab226919071a16fbc9cdbcae85059ed820fcb2` and entry-chain digest `69416c5f1ed33cbf1821e52118dc6320a2d7d9b3be77036e7ae850f5565e80b4`. Two independent Ghidra 12.2 imports reproduce high-p-code digest `1df393258bf1ac25de1506411f76be5db8320d513888b00152857f07f7364fec`. Toolchain identity is Python 3.15.2, Capstone 5.0.7 and Java 27.0.1.1+4.

The compact `docs/libmpr-map/bounded-pcode-entry-chains.jsonl` contains only original ELF addresses, counts and hashes. Its SHA-256 is `043705bdf28a9bc3dec7c61d39cef0ed792160be4df9fe6c186076573ec252da`. M9R advances 964 LOCATED items to DECOMPILED, a weighted maturity delta of 0.26937407 percentage points. The pinned function denominator stays 37,576.

## Reproduce

From repository root with the pre-existing input tree and ignored SQLite index, use distinct Ghidra project names for each run.

```bash
RUN=artifacts/analysis/libmpr-goal80/mode-census
TREE=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev
python -m tools.research.knowledge_map query E9823
python -m tools.research.libmpr_m9r_entry_chains census --cfg "$RUN/cfg-fresh.jsonl" --chain "$RUN/chain-fresh.json" --jobs 6
"$GHIDRA_HOME/support/analyzeHeadless" "$RUN/ghidra" M9R-Direct-Chain-Fresh \
  -import "$TREE/nflasha15_unpacked/lib/libmpr.so" -loader ElfLoader -loader-imagebase 0x0 \
  -loader-loadLibraries false -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
  -postScript LibmprBoundedPcode.java "$RUN/cfg-fresh.jsonl" "$RUN/pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_entry_chains verify --cfg "$RUN/cfg-fresh.jsonl" --chain "$RUN/chain-fresh.json" --pcode "$RUN/pcode-fresh.jsonl"
python -m tools.research.libmpr_m9r_entry_chains apply
python -m unittest tests.test_elf_linked_specs tests.test_libmpr_object_replay tests.test_libmpr_phase0 -q
```
