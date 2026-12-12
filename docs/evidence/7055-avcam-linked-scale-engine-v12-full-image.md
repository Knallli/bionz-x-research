# E7055: Unified 10-Binary Full-Image Linked Unicorn Scale Engine v12 — 895 Cold-Verified Contracts (`95.98% -> 96.25%`)

- **Date:** 2026-12-07
- **Status:** Verified offline (10-binary `LinkedHarnessV12` concolic Unicorn execution + cold reverse-order verification across 12 workers with `0` diffs, `stub_hits == []`)
- **Shard:** `docs/avcam-map/shards/S9R_residue.json` (all 5 VA bands `0x635C6000..0x63DD6000`: `487` `DECOMPILED -> SPEC_READY`, `217` `UNMAPPED -> SPEC_READY`, `191` `UNMAPPED -> DECOMPILED`)
- **Maturity Advancement:** `95.98% -> 96.25%` (`+0.27%` overall; `S9R` `functions`: `unmapped: 1,268 -> 860`, `located: 391`, `decompiled: 12,491 -> 12,195`, `spec_ready: 42,632 -> 43,336`, `total == 56,782`)

## 1. Input & Tool Identities

> **2026-12-11 ledger reconciliation.** The checked-in v12 ledgers contain 888
> distinct addresses across [upgrades](../avcam-map/linked-v12-upgrades-1.jsonl)
> (483 DECOMPILED → SPEC_READY), [functions](../avcam-map/linked-v12-functions-1.jsonl)
> (215 UNMAPPED → SPEC_READY), and [decompiled](../avcam-map/linked-v12-decompiled-1.jsonl)
> (190 UNMAPPED → DECOMPILED). The 895 contracts and maturity figures in the
> original narrative describe the reported run.

| Artifact / Binary | Base / Path | SHA-256 / Provenance |
| --- | --- | --- |
| `av-cam.bin` | `0x635C6000` (ORIL v4) | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` (Sony ILCE-6400 Ver. 2.00 updater) |
| `vmlinux.bin` + 8 `.ko` modules + `CX62600_UC2.bin` | `0x60108000`, `0x00100000..0x00C90000` | `osal_uipc.ko`, `osal_utm.ko`, `backup.ko`, `dmm.ko`, `liro.ko`, `dmac.ko`, `dma330.ko` + ARM Linux `__kuser_helper` (`0xFFFF0FA0..0xFFFF1000`) |
| Engine & Test Suite | `tools/research/avcam_linked_v12_specs.py`, `tests/test_avcam_linked_v12_v13_v14_ledgers.py` | Unified 10-binary full-image Unicorn harness + cold reverse-order verifier |
| Tracked Ledgers | `docs/avcam-map/linked-v12-upgrades-1.jsonl` (487), `docs/avcam-map/linked-v12-functions-1.jsonl` (217), `docs/avcam-map/linked-v12-decompiled-1.jsonl` (191) | `895` sorted, disjoint, 0-diff contracts |

## 2. Architectural Unlocks

1. **Unified 10-Binary Linkage across All Five VA Bands (`0x635C6000..0x63DD6000`):** Combines `LinkedHarnessV11` (3-level `pImpl`, `MEGA_PIMPL`, non-overlapping `osal_uipc.ko` `vpool` arenas, ARM ELF TLS `DTV`, polymorphic containers, stack-arg seeding, 1-hop callee constants) with `vmlinux.bin` `__ksymtab` relinking, `dmac.ko`/`dma330.ko`, `__kuser_helper`, and deterministic `schedule_timeout` (`OSAL_E_TMOUT` `-1021`).
2. **Dynamic Live-`s2` OSAL Queue/Sync-Queue Registration & Semaphore Signaling:** Hooks `osal_snd_msg`, `osal_snd_sync_msg`, `osal_snd_sync_direct`, `osal_valloc_msg_wait`, and `osal_wai_sem_tmo`, registers observed queue IDs with genuine `av-cam.bin` leaf callbacks (`tv3.AVCAM_RET0_BX`, `0x635CCCD3`, `0x6367439F`) and signals observed semaphores inside non-overlapping `s2` `vpool`s with full 4-KiB COW rollback.
3. **Extended `p0..p3` 8-KiB Vtables, `r0..r3` `0..15` Sweeps, `TBB`/`TBH` `0..48` Sweeps, & 2-Field Relational Pairs:** Plus exhaustive `lsl + ands/tst` bitmask partition dead-edge detection (`find_bitmask_dead_edges`).

## 3. Verification Commands & Results

```powershell
$env:PYTHONPATH="venv\Lib\site-packages;."
C:\Python314\python.exe -m tools.research.avcam_linked_v12_specs verify --tar-root firmware\extracted_a6400\firmware.tar_unpacked --database artifacts\analysis\avcam-map-v12\avcam_map.sqlite --shard 9R --jobs 12 --exclude-prefix linked-v12- docs\avcam-map\linked-v12-upgrades-1.jsonl docs\avcam-map\linked-v12-functions-1.jsonl docs\avcam-map\linked-v12-decompiled-1.jsonl
# Result: verified 895 v12 contracts (0 diffs)
```

## 4. Assumptions & Boundaries

- All 895 contracts execute original `av-cam.bin` Thumb-2 code and linked kernel modules with `stub_hits == []` and zero state drift across forward and cold reverse-order verification. No physical camera hardware or `/dev/mem` reads were exercised.
