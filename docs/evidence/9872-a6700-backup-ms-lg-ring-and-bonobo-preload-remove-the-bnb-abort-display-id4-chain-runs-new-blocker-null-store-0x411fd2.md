# E9872 — Backup `ms-lg-ring` (default) plus a `bonobo.bin` preload remove the `Bnb_DwnldReq` abort; the display id-4 chain runs for the first time; a deliberate NULL store at `0x411FD2` (epoch 4418) is the new cold-path blocker

**Date:** 2026-12-12 · **Round:** E9872 (follow-up of E9871; the parallel static notes under `notes/e9872/` belong to the same step) · **Type:** one cold QEMU run (`gate-e9871-cold`, no camera access, no machine-code change) plus the tool changes it needed.

Labels: [O] observed (bytes, trace, rung), [I] inferred from disassembly, [A] assumed input, [U] unknown.

## Inputs and tools

- Binary `e9870-cp-ports-e9b8b45e` (unchanged from E9870; no C change). Preset `e9871-head` (= `e9772-head` + `cp_backup ms-lg-ring` + `cp_preloads` bonobo). CP options as E9870 (`cp-sio-window`, `cp-sio-xfer`) plus the preset's `cp-vph-pnl-frame`, `cp-camv-sync`, `cp-mtg-ref-tick`; `--trace cp`; `--save-tag e9871c --save-from 10000 --save-every 10000 --save-keep 6`; stop epoch 60000. Exactly one run, no relaunch.
- Backup `ms-lg-ring`: `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms-lg-ring.bin` under `artifacts/a6700-boot/analysis/caminit-overlay/` (git-ignored data), 2355200 bytes, sha256 `fa09b0141e09b4399dada2226ab75955119230a34c302e0235c62126e960a337`, built by `python -m tools.research.cp_volume slot <ms-lg overlay> ring --out ...`. Source overlay `ms-lg` sha256 `942a3723...` unchanged; no existing Backup file edited.
- `bonobo.bin`: `artifacts/a6700-boot/analysis/cp-sa-block-9313/extract/bonobo.bin`, 172144 B (`0x2A070`), sha256 `7d4e82856c57fef760e2254b194d0330a38180bdd397b4d3a19442243623d9e9`, passed as `--preload 0x9108000=<path>` (range `0x09108000..0x09132070`, clear of idt_cam at `0x09139000`).
- Working notes (untracked): `artifacts/a6700-boot/analysis/notes/e9871/backup-block-rule.md`, `run-gate-e9871-cold.md` and their scripts.

## 1 Which Backup block is map A: no firmware rule [O]

- `0x551C50` mounts map A = the BK4 block at CP PA `0x04000000` (literal at `0x551F48`) and map B = the block after it (base + round4k(+0x18 + +0x1C)) if it has the BK4 magic. The two maps are positional. No code reads header `+0x08`, `+0x14`, `+0x20` (checksum), `+0x24` or `+0x2C` (write counter) as a selector; no sequence, checksum or generation check exists anywhere (E9233 section 4 re-read).
- The loader that places the volume at `0x04000000` is in no available image (loader_spi, mini_ldr and DGU contain no BK4 and no `0x04000000`) [U].
- Stock block 0 is the written block (write counter `0x10F4`) but fails the firmware's own window check (`0x3E8748` loop over `0xCD0960`) for `0xFA0009`: it holds the all-ones sentinel there and `0xFA0182`/`0xFA0191` in segment 4 (no window, never in the manifest). Block 1 is unwritten (`+0x2C` 0) and consistent with the placement manifest (`0xFA0009` = `0x8_09108000` = `\bonobo.bin`, `0xFA0182` = `0x09A08E00` = `\DmmCfg.bin`, `0x8_09179000` = `\cpImg.dat`). The firmware's own window check can pass only with block 1 as map A [I]. Which block a real camera places is undecidable offline [U].
- The ms-lg overlay carries the sentinel in block a because the overlay builder rebuilds block 0 = stock block 0 plus an explicit id list copied from map B and `0xFA0009` was never in that list (37639 ids in the overlay block a, 37269 identical to stock block 0, 370 changed). No value was invented.

## 2 Decision [A] (coordinator, 2026-12-12, delegated by the owner)

Decided by the coordinator on 2026-12-12 after the owner delegated the choice: it is an assumed input, not a claim about the real loader.

- Backup `ms-lg-ring` (the slot-ring layout of `ms-lg`: map A = block b, map B = block a; every ms-lg item stays) is the new default Backup; `ms-lg` stays selectable (`--cp-backup ms-lg`). `a6700_runspec.py` `BACKUPS["ms-lg-ring"]` (pinned, `ring_of` ms-lg), `DEFAULT_BACKUP = "ms-lg-ring"`; `a6700_setup.py` step `cp-backup` rebuilds it.
- Preset `e9871-head` in `a6700_gate_run.py` (= `e9772-head` with `cp_backup ms-lg-ring` and `cp_preloads`); `bonobo.bin` is preloaded at CP PA `0x09108000` through the new run-spec field `cp_preloads` (`preload_env`: size and sha256 checked fail-closed, overlap with idt_cam refused). `tests/test_a6700_cp_backup_default.py` updated.
- Check [O]: `cp_volume mount` on the ring file: map A `0x04000000`, map B `0x0415A000`; `0xFA0182` -> `0x09A08E00`; `0xFA0009` map a = `0x8_09108000` (window -> `0x9108000`), map b = all-ones.
- Side effect [I]: values only stock block 0 held are no longer in map A; the cold lineage prefix is `e9871c-*`; rungs `e9770r`, `e9771r` and `e9772c-*` belong to the `ms`/`ms-lg` lineages and need `--cp-backup ms-lg` or their preset.

## 3 Run `gate-e9871-cold`: Bonobo download [O]

- Verdict at epoch 60000, 415.8 s wall, no harness failure. `0x3E8728` 1 hit (epoch 338); window match `0x3E885A` 1 (r0 = `0x09108000`); error call site `0x3E8774` 0. The E9870 abort at `0xA5089A` (address `0x29070`) is gone: `0xA50832` now reads real `bonobo.bin` bytes at `0x09131070`.
- `0xA50318` (packet build) 132 hits, `0xA50832` (frame builder) 102 data frames, SIO send `0x3E2A40` 133, completion callback `0xA502DA` 132, reply handler `0xA50490` 132; epochs 338..377.
- The SIO model returns 8 x `0x00` per block (absent peer). Retry restart `0xA50692` 6 hits, then retry-exhausted `0xA50718` 1 hit: `[0x1944100]` = 6 (rung `e9871c-e60000`) and the firmware stops sending; the download restarts from packet 0 six times and gives up with error code 6, no unbounded wait. The pre-run prediction (b) held (6 restarts, `0xA50718`).
- SIO model totals: ch1 244 blocks, ch4 133, ch5 242, all completed, 0 cancelled; ch4 = the Bonobo link is [I] (the 133 equals the `0x3E2A40` sends); the ch1/ch5 traffic is new in this run and not attributed [U].
- The boot continues past the failed download: `BOOT_CB 0xA47BB8` 1 hit (epoch 338), daemon `0x58FD94` 1 (epoch 354).

## 4 Display chain (F31-H31) [O]

`0x731D52`, `0x731C3C`, `0x731F62` 121 hits each (epochs 408..4418), wake slot `0x731F68` 121, wake poll `0x731962` 121, producer `0x73218C` 122; VPH dispatch `0xBCC544` 118, frame apply `0xBCC2C2` 120. In E9870 all three of `0x731D52`/`0x731C3C`/`0x731F62` had 0 hits: this is the first time the id-4 chain ran. OSD post `0xBA525A` 0 hits and GO `0xB44A36` 0 hits. The AP (374 uart lines) stops at `[UDTR_MEDIA] end` after `Media DevicePath=[/nondev/rm2]`.

## 5 New first blocker: deliberate NULL store at `0x411FD2` [O]/[I]

- The abort handler `0x625C00` has 1 hit at epoch 4418 (icount 507233420); the exception monitor `0x5F4E74` 1 hit at epoch 4483. The abort is deliberate [I]: pc `0x411FD2` (read from the exception frame at `0x01B12FF0` in rung `e9871c-e60000`) is `movs r0,#0; str r0,[r0]` in a large state-machine function around `0x411BEA..0x411FDA`, not yet named.
- Condition: at `0x411FA8..0x411FB0` the countdown `[0x010D81A4]` is decremented once per execution (121 stores, all from pc `0x411FAE`; the last stores `0xFFFFFFFF` after reading 0); at old value 0 the function falls through, increments a byte in the task struct and tests byte `[0x01955C1C+0x15]` (= `0x01955C31`, `0x00` in the rung): `cmp #0xFF; beq 0x411FD4` (continue), else the NULL store. The 121 decrements coincide with the 121 hits of the id-4 chain, so the budget is about 120 frames of that chain [I].
- Cause [U]: what writes `0xFF` to `0x01955C31`, and whether that is tied to the failed Bonobo download (error code 6), is unknown. For the tie: both occur in the same boot; against: the byte's only observed store (word 0 at `0x01955C30`, pc `0x61227C`, epoch ~337) precedes `Bnb_DwnldReq`.
- Next boundary: static analysis of that function (name it, find its caller and event source, the writers of `[0x1955C1C+0x15]` and of `[0x10D81A4]`, the producer of `0xFF`).

## 6 Rungs and draw census

- Rungs `e9871c-e10000` .. `e9871c-e60000` were all saved after the abort (epoch 4418) with the CP in the exception monitor loop: not pinned, and they must not be used as a base. No rung before the fault exists (first save at 10000).
- Draw census NOT obtained: `analyze_e9859.py` ignores its run argument for the census block and printed the e9866 values for this run directory.

## 7 Relation to E9871 and E9870

- Not contradicted: key `0xFA0009` is Backup map A and block b holds the `bonobo.bin` placement (confirmed by the ring lookup and the window match).
- E9871 said call 3 of `0xA50832` faults; now 102 calls and none faults. E9870's assumption that the next failure is the Bnb data path is superseded: the download itself no longer aborts.
- INVENTORY X2 "`bonobo.bin` in no available image" is stale; the file is extracted and preloaded. The peer MCU itself is not modelled.
- `Backup ms-lg` as the documented default (owner decision 2026-12-10) is superseded by `ms-lg-ring` as the default (decision above); historical records stay unchanged.

## Failures and repeatability

One run, no relaunch; no failed receipts. The run needed the F-224-style `gate_run` wrapper again (F-233) and a polling loop for waiting (foreground `sleep` is blocked). Repeatable with `python -m tools.research.a6700_gate_run --cold ... --preset e9871-head ...`.
