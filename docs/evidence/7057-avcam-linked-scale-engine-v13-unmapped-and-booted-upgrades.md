# E7057: Linked Unicorn Scale Engine v13 — Subsystem-Booted Cold+Booted Accumulation, `callee_reads` Frontier, & 390 Cold-Verified Contracts (`96.28% -> 96.38%`)

- **Date:** 2026-12-07
- **Status:** Verified offline (10-binary `LinkedHarnessV13` Cold+Booted Unicorn execution + cold reverse-order verification across 12 workers with `0` diffs, `stub_hits == []`)
- **Shard:** `docs/avcam-map/shards/S9R_residue.json` (`140` `UNMAPPED` closures: `62` `UNMAPPED -> SPEC_READY`, `78` `UNMAPPED -> DECOMPILED`; plus `250` `DECOMPILED -> SPEC_READY` upgrades across `S1..S5`: `S1: 12, S2: 63, S3: 15, S4: 1, S5: 159`)
- **Maturity Advancement:** `96.28% -> 96.38%` (`+0.10%` overall; `S9R` `functions`: `unmapped: 860 -> 720`, `located: 391`, `decompiled: 12,195 -> 12,023`, `spec_ready: 43,336 -> 43,648`, `total == 56,782`)

## 1. Architectural Unlocks in `LinkedHarnessV13`

1. **Subsystem-Booted RW Snapshot (`rw_snap_boot`) + Unified Cold+Booted Coverage Accumulation:** Executes genuine `av-cam.bin` constructors (`ScalarInfra` `0x63A81CB4`, `AudioIp` `0x639E8480`, `AedDrv` `0x6376A67C`, `DfeMgr` `0x6378D490` with unmodified `.data` vtable `0x644FB4A0`, `gs_s2`/`gs_s3` `0x63921CC0`/`0x638FA358`) and accumulates coverage across both cold (uninitialized error paths) and booted (initialized live paths) states in the same `clean_vis`/`clean_edg` accumulator with 4-KiB COW rollback.
2. **1-Hop `callee_reads` Concolic Sweeping & 3-Deep Greedy Frontier Hill-Climber:** Records memory reads inside both the target function and its 1-hop callees (excluding loggers), sweeps them with `cmp_imms` and leaf callbacks, and climbs multi-field frontiers for multi-guard C++ methods.
3. **`UNMAPPED` Closure (`max_insns=4096`, `prologue-cfg` decoding, exact-VA citation checks):** Decodes and replays `140` previously unmapped `S9R` candidates (`62` to `SPEC_READY`, `78` to `DECOMPILED`).

## 2. Tracked Ledgers & Verification Results

> **2026-12-11 ledger reconciliation.** The checked-in v13 ledgers contain 370
> distinct addresses across [functions](../avcam-map/linked-v13-functions-1.jsonl)
> (49 UNMAPPED → SPEC_READY), [decompiled](../avcam-map/linked-v13-decompiled-1.jsonl)
> (72 UNMAPPED → DECOMPILED), and [upgrades](../avcam-map/linked-v13-upgrades-1.jsonl)
> (249 DECOMPILED → SPEC_READY). The 390 contracts and maturity figures in
> the original narrative describe the reported run.

- `docs/avcam-map/linked-v13-functions-1.jsonl` (`62` `UNMAPPED -> SPEC_READY`) + `docs/avcam-map/linked-v13-decompiled-1.jsonl` (`78` `UNMAPPED -> DECOMPILED`): `verified 140 v13 contracts (0 diffs)`
- `docs/avcam-map/linked-v13-upgrades-1.jsonl` (`250` `DECOMPILED -> SPEC_READY`): `verified 250 v13 contracts (0 diffs)`

## 3. Verification Commands

```powershell
$env:PYTHONPATH="venv\Lib\site-packages;."
C:\Python314\python.exe -m tools.research.avcam_linked_v13_specs verify --tar-root firmware\extracted_a6400\firmware.tar_unpacked --database artifacts\analysis\avcam-map-v12\avcam_map.sqlite --shard 9R --jobs 12 --exclude-prefix linked-v13- docs\avcam-map\linked-v13-functions-1.jsonl docs\avcam-map\linked-v13-decompiled-1.jsonl
C:\Python314\python.exe -m tools.research.avcam_linked_v13_specs verify --tar-root firmware\extracted_a6400\firmware.tar_unpacked --database artifacts\analysis\avcam-map-v12\avcam_map.sqlite --shard 9R --jobs 12 --exclude-prefix linked-v13-upgrades- docs\avcam-map\linked-v13-upgrades-1.jsonl
```
