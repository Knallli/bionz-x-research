# E9844 original alternate-mode and direct-entry closure

2026-12-11. The exact pre-E9844 M9R roster contains 3,618 LOCATED addresses. This static census admits 336 previously LOCATED complete Thumb bodies after two matching independent Ghidra imports. The direct closure also proves 62 interior entry addresses across 45 indexed extents. Forty of those extents previously had DECOMPILED grades and five were LOCATED. The conservative full-extent accounting yields a net gain of 296 DECOMPILED rows. The E9651 Ghidra admission rule and historical proof ledgers retain their original scope and contents.

## Original inputs and proofs

The 12,740,352-byte stock ILCE-6400 v2.00 `libmpr.so` identity is `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The read-only SQLite index must carry that same hash. The sorted holdout address roster has SHA-256 `4f82ef4868e92922891f75ab3cb64a7150a0124dcfc1c4845cba637b08595043`. The verifier derives it from the exact E0885 membership and the applied E9651, E9807, E9808, E9823, E9827, E9828, E9833, and E9835 receipts, excluding only grades still active after the E9833 and E9835 extent supersessions. Prior off-index entries come from the E9833 `fixed-offindex-witnesses.jsonl` and E9835 `offindex-strict.jsonl` receipts.

The mode verifier tests four-byte-aligned indexed entries. The Thumb interpretation must exactly match the original `.ARM.exidx` compact restoration program through `thumb_frames`. The alternative starts in A32 with all 16 incoming NZCV states. The bounded interpreter follows only raw direct successors and conditional skips. The whitelist includes ordinary arithmetic and memory instructions with independently guarded PC effects. Memory instructions are permitted to complete with arbitrary data. No chosen data result, access success, or register value can force rejection because the walker discards all value-dependent state and rejects every opaque control transfer. Explicit or potentially setting instructions introduce every NZCV combination. A32 words overlapping relocated bytes, system and coprocessor effects, possible state changes, computed control, cycles, function extent exits, and bound exhaustion reject the proof. A final hole is accepted only when Capstone cannot decode the word and a Cortex-A9 Unicorn one-instruction A32 control reports `UC_ERR_INSN_INVALID` at the same address for that flag state. The original guest executable bytes are read-only and no A32 system or memory effect is executed in this control. Each admitted receipt has no raw A32 branch path and is reproduced from the immutable original instruction words.

| Alternate-mode stage | Rows |
| --- | ---: |
| Exact aligned original Thumb frame | 2,833 |
| Refused because of a previously witnessed interior entry | 446 |
| Complete A32 exclusion across all NZCV states | 384 |
| Thumb indirect branch / size cap / leaves indexed extent | 47 / 4 / 1 |
| Complete original CFG imported into Ghidra | 332 |
| Original conditional cut / incomplete high p-code | 41 / 9 |
| Accepted by unchanged E9651 | 282 |

The largest still-unproved mode boundary is a reachable A32 `SVC`. The stock kernel dispatch reads the syscall number from `r7` at `0x6010dffc`–`0x6010e018` without using the instruction's immediate. That fact was verified statically on the stock kernel with SHA-256 `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707`. It provides no basis to discard nonzero-immediate `SVC` paths. The artifact leaves these paths outside the mode proof.

The 282 complete roots also establish exact Thumb callees and tail destinations through E9827's independent original halfword decoder. Every source starts at a verified root, earlier accepted ancestry is preserved, relocated transfer instructions are refused, and the same closure is recomputed under a fixed partition containing both newly discovered and previously proved off-index entries. The closure reaches 3,515 entries including its roots. Among the original holdouts, 90 new complete indexed CFGs enter Ghidra, 28 conditional cuts and eight incomplete high p-code rows are refused, and 54 pass unchanged E9651. No alternate-mode root or new admitted row has an interior split in the resulting ledger.

## Ownership and grade accounting

The 62 interior entry proofs split 45 distinct M9R indexed extents. The 40 previously DECOMPILED owners comprise five E9651 rows, five E9823 rows, 24 E0885 D rows, and six E2751 D rows. The other five were already LOCATED. The census has no SPEC_READY owner, no off-shard owner and no overlap with E9827–E9835 grade owners. [The ownership audit](../libmpr-map/alternate-flow-earlier-ownership.json) enumerates each exact owner, extent, previous grade evidence, interior entry and original ancestry. It withdraws the whole-extent DECOMPILED grade while preserving the original scoped evidence. The object-replay verifier accounts for all withdrawals centrally and rejects any later overlapping DECOMPILED promotion. Earlier overlay apply commands return without changing an already verified amended shard.

The net contribution is 0.08271237 weighted percentage points from the fixed function denominator of 37,576. E9844 changes the M9R count pair from 3,618 LOCATED and 30,014 DECOMPILED to 3,322 and 30,310. Existing SPEC_READY membership is unchanged by E9844.

## Reproduce

Use the pinned original input and index, Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 with the Cortex-A9 model, and Ghidra 12.2 PUBLIC with Java 27.0.1.1+4. The commands below run from the repository root with the project's Python environment active and a fresh ignored output directory. Set `GHIDRA_HOME` to the local Ghidra root and put the configured Java on `PATH`. CFG, ancestry and clean Ghidra receipts matched byte for byte between both runs.

```sh
work=artifacts/analysis/libmpr-e9844-reproduction
previous=artifacts/analysis/libmpr-goal80
prior_tables="$previous/indirect-entries/fixed-offindex-witnesses.jsonl"
prior_vtables="$previous/vtable-entries/offindex-strict.jsonl"
original=firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so
mkdir -p "$work/ghidra"

import_original() {
  "$GHIDRA_HOME/support/analyzeHeadless" "$work/ghidra" "e9844-$1" \
    -import "$original" -loader ElfLoader -loader-imagebase 0x0 -loader-loadLibraries false \
    -noanalysis -max-cpu 4 -scriptPath "$PWD/tools/research/ghidra" \
    -postScript LibmprBoundedPcode.java "$work/cfg-$1.jsonl" "$work/pcode-$1.jsonl"
}
for run in final repeat; do
  python -m tools.research.libmpr_m9r_alternate_flow census \
    --e9833-offindex "$prior_tables" --e9835-offindex "$prior_vtables" \
    --cfg-out "$work/cfg-$run.jsonl"
  import_original "$run"
done
for run in closure closure-repeat; do
  python -m tools.research.libmpr_m9r_alternate_flow direct-census \
    --e9833-offindex "$prior_tables" --e9835-offindex "$prior_vtables" \
    --alternate-cfg "$work/cfg-final.jsonl" --alternate-pcode "$work/pcode-final.jsonl" \
    --cfg-out "$work/cfg-$run.jsonl" --ancestry-out "$work/ancestry-$run.json"
  import_original "$run"
done
python -m tools.research.libmpr_m9r_alternate_flow verify --receipts "$work"
python -m tools.research.libmpr_m9r_alternate_flow apply
python -m tools.research.libmpr_object_replay verify --db artifacts/analysis/libmpr-map/libmpr_map.sqlite
python -m unittest tests.test_elf_linked_specs tests.test_libmpr_object_replay tests.test_libmpr_phase0 -q
```

| Local receipt | SHA-256 |
| --- | --- |
| `cfg-final.jsonl` | `4fb4325a8e04bfc80603e01b78f3d0b607594346672670436e130f98f75f3f0f` |
| `pcode-final.jsonl` | `9fbbfea0eb41eab97107ca9150cdc825964698dbfeb7a9d8ef96816cd95a903a` |
| `cfg-closure.jsonl` | `ca21fcd315dec818bb7521baab4b88724828c81559fdf8df262cf92e5e4035c0` |
| `pcode-closure.jsonl` | `b699d8eb68ced22a5127ab333d51262235ebd930aac633155bc0ad5e25ba8d86` |
| `ancestry-closure.json` | `e6177a7bb034e330c92c6fad58b3d9800f166fa975d191b3f0b8518624f320be` |
| `alternate-flow-earlier-ownership.json` | `65695c01a40fb44ea7951ce1078071dd6daa61b14369b943eec46deba0b8b5a2` |
| `bounded-pcode-alternate-flow.jsonl` | `4cb4b11782ec0b9999485308ae11f6fb7408571006fa16a606c6fcf23ecc37f6` |

The compact ledger `bounded-pcode-alternate-flow.jsonl` contains recovered addresses and receipts limited to hashes, local CFG counts and ancestry type. The full Ghidra outputs are ignored local research inputs.
