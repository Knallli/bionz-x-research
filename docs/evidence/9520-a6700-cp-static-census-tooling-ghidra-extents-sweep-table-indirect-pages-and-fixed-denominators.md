# E9520 - ILCE-6700 CP static census tooling (`cpmap_*`): Ghidra function extents, off-function sweep, table-indirect pages and fixed denominators replace the noisy E9510 MMIO leads

Date: 2026-12-02. Scope: static only. No QEMU run, no camera, no USB. Two Sonnet 5.5 builder children (Phase A, Phase A2). Labels: **[O]** observed, **[I]** inference, **[U]** unknown.

## 1. Inputs and identities

| Item | Identity |
| --- | --- |
| Image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, 17,892,024 B, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; CP VA = file offset + `0x108000` |
| Function source | `ghidra-cp` (port 8091) read-only export, 48,721 functions (1,233 ARM, 47,484 Thumb, 4 ambiguous stubs skipped); equals the strmap function list |
| Tools | `tools/research/cpmap_{ghidra,scan,sweep,domains,shards,indexer,dashboard,query}.py`, `render_cpmap_status.py`; tests `tests/test_cpmap_{scan,sweep,domains,indexer}.py` (87 focused tests pass) |
| Outputs | tracked `docs/a6700-cp/cp-map/` (13 domain shards, `denominators.json`, `README.md`), generated `artifacts/analysis/cpmap/` (git-ignored) |

## 2. Results

1. **[O] Scan.** Ghidra-extent scan: 6,186 sites on 92 pages, 1,661 register addresses, 1,864 accessor functions. Two builds are byte-identical.
2. **[O] Gap.** 28 % of the superseded E9510 "strong" sites lie in code Ghidra never made a function. Phase A2 added a deterministic off-function sweep (22,557 synthetic functions with confidence high/medium/low) and a declared, evidence-cited table-indirect page list (49 pages: JPEG unit table, AIC port tables, VFXMIX, GPE, per-ISP block). Recall against the 128 legacy strong pages: 92 (65 Ghidra, 22 sweep, 5 table); 36 missing: 33 computed bases, 3 data. Sweep sample: 19 of 20 real code [I, wide interval].
3. **[O] Fixed denominators:** 22 contracts, 163 pages (92/28/43 by source), 2,765 registers, 3,746 functions, 194 INTIDs, 280 tasks. Weights 20/15/30/15/10/10. States UNMAPPED 0, LOCATED 0.25, DECODED 0.6, CONTRACT 1.0 (needs-runtime 0.8), RESIDUE 1.0 only with reason and evidence.
4. **[O-neg] Correction.** The task record table base is `0x00E8E0D4` (`record(id) = base + id*0x28`); `0x00E9049C` is the record of task `0xE5`; `[0x01A7A458 + id*4]` (E9507) is the runtime TCB pointer array.
5. Query: `python -m tools.research.cpmap_query <addr|page:|intid:|task:|fn:|domain>` prints the state label and verifier mark of every item it names.

## 3. Limits and next boundary

Every site is a static candidate. 32 computed-base legacy pages are not constant-visible. Sweep entries with `low` confidence can start mid-function. Next: research rounds (E9521 and later).
