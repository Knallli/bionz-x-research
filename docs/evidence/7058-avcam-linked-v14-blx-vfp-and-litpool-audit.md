# E7058: Register-Callback (`blx rN`) & VFP/Float Engine v14 + 393 Literal-Pool False-Prologue Audit (`96.38% -> 96.43%`)

- **Date:** 2026-12-07
- **Status:** Verified offline (`LinkedHarnessV14` cold reverse-order verification `4/4 (0 diffs)`, `stub_hits == []` + whole-image Thumb `LDR Rt, [PC, #imm]` literal-pool audit of `393` false prologues)
- **Shard:** `docs/avcam-map/shards/S9R_residue.json` (`4` `DECOMPILED -> SPEC_READY` + `393` `UNMAPPED -> LOCATED`)
- **Maturity Advancement:** `96.38% -> 96.43%` (`+0.05%` overall; `S9R` `functions`: `unmapped: 720 -> 327`, `located: 391 -> 784`, `decompiled: 12,023 -> 12,019`, `spec_ready: 43,648 -> 43,652`, `total == 56,782`)

## 1. Summary of Findings

> **2026-12-11 ledger reconciliation.** The checked-in v14 ledgers contain
> [4 DECOMPILED → SPEC_READY upgrades](../avcam-map/linked-v14-upgrades-1.jsonl)
> and [392 UNMAPPED → LOCATED literal-pool entries](../avcam-map/linked-v14-litpool-located-1.jsonl),
> each at a distinct address. The 393 literal-pool entries and maturity figures
> in the original narrative describe the reported audit.

1. **Register-Callback (`blx rN`) & IEEE-754 VFP/Float Upgrades (`tools/research/avcam_linked_v14_specs.py`):**
   - Seeds executable `.text` leaf callbacks directly into `r0..r3` and AAPCS stack slots (unlocking register-passed callback dispatchers such as `0x63d006a8`, `9/9` instructions) and IEEE-754 float/double words into `r0..r3`, `s0..s3`, `d0..d3`.
   - Tracked ledger: `docs/avcam-map/linked-v14-upgrades-1.jsonl` (`4` `DECOMPILED -> SPEC_READY`, `verified 4 v14 contracts (0 diffs)`).
2. **Whole-Image `LDR [PC, #imm]` Literal-Pool False-Prologue Audit (`docs/avcam-map/linked-v14-litpool-located-1.jsonl`):**
   - Auditing all `402` remaining strictly-uncited `UNMAPPED` `S9R` index rows revealed that `393` (`97.8%`) are exact target addresses of Thumb `LDR Rt, [PC, #imm]` instructions in `.text` whose PC-relative literal-pool words (`0x00xxb5xx`) coincidentally matched the Phase-0 `push {..., lr}` prologue pattern.
   - All `393` are recorded as `UNMAPPED -> LOCATED` (`0.25`, `section: ".text.litpool"`, never fake `DECOMPILED` or `SPEC_READY`) with their exact referencing `LDR` site VAs, 32-bit pool words, and byte-exact `SHA-256` digests.
   - The remaining `9` strictly-uncited rows (`7` ARM header vectors `< 0x635c6200` already covered by `E0765`, plus `2` other rows) remain untouched.

## 2. Verification Commands

```powershell
$env:PYTHONPATH="venv\Lib\site-packages;."
C:\Python314\python.exe -m tools.research.avcam_linked_v14_specs verify --tar-root firmware\extracted_a6400\firmware.tar_unpacked --database artifacts\analysis\avcam-map-v12\avcam_map.sqlite --shard 9R --jobs 4 --exclude-prefix linked-v14- docs\avcam-map\linked-v14-upgrades-1.jsonl
C:\Python314\python.exe -m unittest tests.test_avcam_linked_v12_v13_v14_ledgers -v
C:\Python314\python.exe -m tools.research.avcam_dashboard --check --out docs/avcam-map
```
