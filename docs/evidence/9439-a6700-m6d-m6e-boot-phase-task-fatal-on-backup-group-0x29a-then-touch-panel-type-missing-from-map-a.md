# E9439 - ILCE-6700 co-sim M6d/M6e: the CP boot phase task stops in `0x7231B4`, a fatal-report loop entered when a Backup item of group `0x29A` cannot be read from map A; with those 20 map-B items carried over ([A], decoded reader) the phase task runs on, starts the OptionInstall server task, and the CP then takes an exception in the touch-panel init `0x1EA78C`, whose panel-type item `0x01010002` is also map-B-only (missing type -> type 1 -> null ops-table entry -> `blx 0`)

Date: 2026-12-02. Scope: M6 cycles 4 and 5 (runs `m6d-r1` stopped early, `m6d-r2`, `m6e-r1`). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follows E9437, E9438 (corrects its step attribution). Claims C1202-C1205.

## 0. Answer

| Item | Result |
| --- | --- |
| Correction of E9438 | The milestone logger `0x6700AC` is called twice by `0x1A1830` (`0x1A1844`, `0x1A1866`). The 6th call is therefore `0x66D8CA`, and the phase task stops in the step `0x722EBE` (milestone code `0xD1`), not in `0x546168`. `m6d-r1` (sweep of `0x546168`, 253 gates) shows 0 hits on every level-1 call site of `0x546168` [O]; it was stopped by its owner after the boot window (gate-plan error, the one allowed rerun). |
| Where the phase task stops (`m6d-r2`, config-E Backup) | `0x722EBE` drains the queues `0x929A07B6`, `+1`, `+0x11` without waiting, creates an object (`0x558884(0x016EF404, ...)`), then calls `0x7231B4` (`d1_722FFC` hit) and never returns (`d1_723000` 0 hits). Inside `0x7231B4` the calls at `0x72324E`/`0x723262` repeat every few million instructions [O]. |
| `0x7231B4` [O static] | For two groups of up to 11 items (ids at `0x00D2B950 + 0x2C*g`, destinations at `0x00D2B8F8 + 0x2C*g`) it calls `0xBCCD8A(id, &v, 4)`. On the first result `<= -1` it logs (`0x723C6E(0xFF, 3, 0x6C, id)`) and enters an endless loop: clear a 40-byte message (`0x612934`), fill `{0x28, ..., 0x2710, 0}` and call `0x558F38(0x91000041, msg)` - a fatal report every 10000 units. The 20 ids are group `0x29A`: `0x029A0000..0x029A0003`, `0x029A0010..0x029A001F`. **All 20 are absent from map A and present in map B** (4-byte values, `0x029A0002` and `0x029A0003` = 1, the rest 0) [O, BK4 lookup]. The firmware treats their absence as fatal, so a retail map A must carry them [I]. |
| Fix input ([A], decoded reader) | `make-mapb --base <config E> --ids <the 20 ids>` -> `Backup-caminit-overlay-6c7b-mapB-g29a.bin` `b9eec6687ab9d8431713e8e30636b3666790fa172ca40fa1a8dbc328ba554771` (32 records added, module `0x29A` relocated, shift `0xC0`, span `0xE4000` kept; base unchanged `3b6c1c4d...`). Read back: the 20 ids carry their map-B values, the unread indices `4..15` stay sentinels, `0x01250003` stays absent (no LIF start, E9438). No Adam stub (its contract gap ends co-sim runs at 7.2 s, E9438). |
| `m6e-r1` with the fix | `d1_723000` and `d1_723004` hit: `0x7231B4` returns (20 hits on its read site `0x7231EE`), the phase task runs on through `front_init 0x58CA84`, `opt_init 0xBFD6EE` and **`opt_task_entry 0x590498` (the OptionInstall server starts)** [O]. The milestone count rises from 6 to 28. Then, before guest 0.5 s, cores 0, 2, 3 are parked in `em_exception_hdl` and core 1 loops in `0x5FB430` (as in E9438); 0 peer pulls, 0 CP messages to 40 s; the AP reaches G1, G2 0 hits [O]. |
| Exception site [O static, I] | Milestone 28 is `0x66DAA8`, followed by `bl 0x1EA78C` (touch-panel init, E9425 row 6). It reads seven Backup items (`0x01010038`, `0x0101003A`, `0x01010039`, `0x0101003B`, `0x01010002`, `0x0101004C`, `0x0101000E`; all absent from map A, present in map B). For the panel type `0x01010002` a failed read logs and stores type 1 into `[0x016E758C]` (`0x1EA836..0x1EA85A`); `0x1EAA5C..0x1EAA66` then calls `[0x010C2534 + type*0x2C]`. Rows 0..2 of that table are zero, rows 3..7 hold driver ops (type 6: `0x6AC3BD`, `0x6AC669`, `0x6AC81D`, `0x6AC849`); map B's type is 6. So the missing item turns into `blx 0` [I: the faulting PC itself was not captured]. Cycle 6 (E9446) carries these seven ids over. |

## 1. Inputs and runs [O]

| Item | Identity |
| --- | --- |
| Build | incremental `rc2`, plugin `MAX_GATES` 64 -> 1024 (`pc_gate_trace.c`, translation-time linear scan only); frozen `bins/m6d-6fb66407` SHA-256 `6fb664071c9130181ef824e796d53f3e0d0f4992f7be03c233836adebf3efb88`, plugin `plugins/m6d-6fb66407/libpc_gate_trace.dylib` `bd6a523d...` |
| Gates | `m6d_cp_gates.txt` `22d4bffe...` (sweep of `0x546168`); `m6d_cp_gates_v2.txt` `1541e67d...` (sweep of `0x722EBE`: 19 level-1, 30 level-2 sites, queue helpers skipped) |
| `m6d-r1` | E9437 recipe, pair rung `m6d` (epoch 5052); stopped with SIGTERM to its harness after the boot window (gate-plan error); `cp/stderr.log` `00506dc6...` |
| `m6d-r2` | same with gates v2, rung `m6d2`; stopped with SIGTERM after the phase-task observation; `cp/stderr.log` `65c444f9...` |
| `m6e-r1` | same with the `g29a` Backup, rung `m6e` (epoch 5076); verdict `budget` at 40 s, harness `pass` 12/12; `harness.json` `61b0f6f3...`, `cp/stderr.log` `d974912b...` |
| Processes | each harness tree ended (SIGTERM by its owner or budget); `ps` shows none of them afterwards |

## 2. Limits

- The two early stops are runs ended by their owner, not stop claims. The `0x7231B4` loop is shown by gate hits in an observer run (plugin) [O] plus static decode.
- `0xBCCD8A` (4-byte read) is treated like `0xBCCC92` (E9219) by its return convention; not decoded further.
- The faulting PC of the exception is inferred from the code path, not read (CP register dumps are unusable, E9437).
- Every overlay is an [A] input. Here each carried id has a decoded reader that the boot cannot pass without it.

## 3. Commands

```text
python3 scratchpad/callsites.py 546168 ; python3 scratchpad/callsites2.py 722ebe    # Thumb call-site gate generators (capstone)
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr 0x722EBE --count 60   # also 0x722F36, 0x722FBE, 0x7231B4, 0x66DA90, 0x1EA78C, 0x1EAA1C
python3 (inline): ids from 0x00D2B950 (+0x2C), BK4 lookups in map A / map B; ops table at 0x010C2534 (+0x2C)
venv/bin/python -m tools.research.a6700_cp_backup_overlay make-mapb --base .../Backup-caminit-overlay-6c7b-mapB.bin --ids 0x29a0000,...,0x29a001f --out .../Backup-caminit-overlay-6c7b-mapB-g29a.bin
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/m6e-r1 ... (E9437 recipe, --backup ...-g29a.bin, gates v2) --pair-save m6e --snapshot-on link-first-ap-publish
```
