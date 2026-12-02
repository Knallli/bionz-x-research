# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-02, consolidated through E9432)

**Read first:** [FINDINGS.md](FINDINGS.md) (the always-current hub: platform facts, opt-in table, milestone stop points,
corrections, tooling rules, ranked open questions, E-ID index) and [INVENTORY.md](INVENTORY.md) (hardware/module table with
emulator status). This file is only the handoff: where each track stops, what is pending, and the exact next steps.
Evidence labels: [O] observed, [I] inference, [A] assumption, [U] unknown. [README.md](README.md) indexes the older CP reports.

Strategy: two-process AP+CP co-sim with the critical path M0..M9 (FINDINGS section (c)). Progress metric: the M0 gate list and
the scanout draw count, not the ring head.

## Owner rules for the next session

- At most 2 swarm agents run QEMU at once; the orchestrator assigns slots. Subagents are Sonnet 5.5 at medium effort.
- Never run the full test suite; focused test modules only. No real camera access for now.
- RAM is not a blocker: never limit or skip QEMU runs over memory.
- Minimum QEMU runs: static first, one run per question, no routine flag-off controls or second seeds; a rerun needs a
  one-line reason in its record.
- Builds: incremental in an existing private tree, then an immutable copy in `~/qemu-a6700-build/bins/<id>-<sha8>/` with its
  plugins in `artifacts/a6700-boot/plugins/<id>-<sha8>/` (FINDINGS (e)).
- AP-only runs start from a snapshot ladder (auto start; `--cold REASON` otherwise). Co-sim runs auto-start from a pair rung
  (E9413) after one cold `--pair-save` run per QEMU build (about 2.3 min; saves about 102 s per later run). Use
  `--stop-at-epoch` for bounded co-sim runs; `--cold REASON` needs a reason.
- GIC debug prints are off by default; set `A6700_GICDBG=1` in the run environment to get them (E9427).
- Long runs start detached with a wall cap above the need (lockstep co-sim with traffic: about 60 s wall per guest second).
  Stop with SIGTERM (never SIGKILL on a runner), verify with `ps`.
- Each parallel agent gets a reserved E-ID/claim range; only the consolidation agent writes status, FINDINGS and this file.
  Every agent that changes a device contract updates its INVENTORY row in the same change.

## Where each track stops (details and sources in FINDINGS (c))

| Track | Stop point | Run of record |
| --- | --- | --- |
| M0 AP-only (cp-peer stand-ins, PROBE) | E9426 (`e9426-r1`, binary `bins/g13-095c1dd1`, ladder `ap-g13l`): `run_i` passes the HDMI block (`0x010a`, `0x0101`, `0x0117` x5), `0x0329`, `0x0327` with zero-status stand-ins, then stops at the dataflow row `0x905a0048` len 48 (acked, no reply); `process_power_on` still never returns; one clear draw; `ldec=on` saw 0 jobs | E9426 `e9426-r1` |
| M0 co-sim (real CP) | G1 only, G2 never, 0 draws. With `cp-link-peer-pull` + `cp-link-serve-pull` all 55 AP request bodies reach the CP (E9424 `m6a-r1`); the Adam event task answers, but OptionInstall (request A) and LIF cmd 4 send no reply. E9425 (static): only these two rows wait for a reply; both CP servers are decoded | E9424 `m6a-r1` |
| M5 link transport | Closed: pull + defer + bell-out + latch, head 35, 46 pulls, 0 Oops to 40 s | E9412 `m5e-r2` |
| M4/M8 CP ready (standalone) | **G2..G7 pass, stop at the G8 LoadFile wait** (`/system/adam_app.bin`, `0x62BE40`) with `--cp-dma330 --adam-stub` and the rebuilt Backup (map A, [A]); also under `-icount` with `--rr-slice-ns 1000000` | E9428 `adam-r8`, E9432 `icx-r1` |
| M1 time base | Lockstep skew 0, 13/15 identical; harness default still `host` | E9393 |

## Built but not yet run (pending receipts)

- **E9417 trio** `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` (binary `bins/pdfix-e565efb7`, plugins
  `plugins/pdfix-e565efb7/`). Its savevm layout differs from older binaries (older AP snapshots do not load).
- **E9421 `ldec`** device (`a6700-ldec`, binary `ldec-61e908e6`), unrun; R5 plan steps 8-10 open.
- **E9427** `A6700_GICDBG` opt-in (binary `bins/gicq-603a7935`, unrun; the first run records the off-state line count).
- **E9424 pull flags** `cp-link-peer-pull` (CP) and `cp-link-serve-pull` (AP): run in `m6a-r1` (55/55). **E9426 probes**
  `cp-hdmi-probe-zero`, `cp-adf-probe-0329-zero`, `cp-adf-probe-0327-zero`: run once (PROBE stand-ins).
  **E9428/E9432** `cp-dma330`, `adam-stub` (+ `-status`, `-rdy-ns`), `cp-rr-slice-ns`: run standalone (`adam-r8`, `icx-r1`).
- **In flight (not recorded yet; the shared C files `sony-a6700.c`, `sony-a6700-cp.c` and the harness are still being edited):**
  M6a cycle 2 (reply path of request A / cmd 4), G14 (`0x905a0048` contract, further stand-in rows) and the QEMU 11.1.4
  cut-over verification. A co-sim pair rung must be rebuilt with the final binary (one cold save run).
- **QEMU 11.1.4 (E9430):** both machines build, AP cold run verified (G1..G7b, one clear draw); CP machine, co-sim,
  savevm/loadvm and plugin `--until` unverified; 10.0.0 stays the default `QBIN` until the orchestrator cuts over (then rebuild
  every ladder and pair rung).
- **E9413 landed** (co-sim pair snapshots, M7 done): rung `cosnap1` (epoch 5052) exists but belongs to binary `cosnap-b034b1a4`.

## Exact next steps (ranked)

1. **Why do the CP servers not reply** (E9424 section 6, E9425): the 55 bodies arrive; OptionInstall `0x590498` (reply 12 B to
   `0x8277096F`, `u32[+4]` must be 1) and lens-BL `0x400AA4` (reply `{4,0}` to `0x811D619D`) send nothing. Gate both servers,
   `osal_snd_msg` and the alloc slow path; M6a cycle 2 is in flight. Then one combined co-sim (E9412 recipe + both pull flags +
   the E9417 trio) to see whether the first CP reply moves G2.
2. **`0x905a0048` len 48** (E9426): decode `FUN_0366dfd0` (sender chain `FUN_035a7224` -> `FUN_0366e680`), its cmd and reply length,
   then `0x032c` and `0x020b`; gate `FUN_0366dfd0`, `FUN_035a7224`, `FUN_03595444` with `tkey` to find the waiting thread. Pass
   criteria: `AWAIT4`, `RUN_I_ret`, `SETVAL_call`, `PPO_ret`, a second redraw. Stand-in replies stay labelled PROBE; real HDMI,
   `0x0329`, `0x0327` CP values are [U]. A `Lz77Decoder::decodeImpl` gate in the same run answers whether the boot screen decodes atlases.
3. **Adam G8 onward** (E9428): the AP file service must answer LoadFile `/system/adam_app.bin` on `0x80BD017A` (needs item 1 working),
   then G9/G10 (NB LoadFile), G11 (declared [A] status script), G12..G17, `ADAM_READY` (not on the M6 path, E9423). Static: which of
   the 5,405 map-B items absent from map A (`a6700_cp_backup_overlay list-missing`) a decoded CP reader needs.
4. **Combined co-sim run rules (for step 1):** the binary must carry `cp-link-defer-all`, `pciedma-irq-mask`,
   `pciedma-strict` and the new pull flag (check with `strings`); detached, `--max-wall` at least 3000 s, budget at least
   32 s guest.
5. QEMU 11.1.4 cut-over (orchestrator decision, E9430): rebuild ladders and pair rungs, one co-sim smoke, then switch `QBIN`.
6. M1: find the host-time input of the 2/15 lockstep divergences (E9393 section 7), then flip the harness default.

## Other open frontiers (unchanged, one line each)

- F12 per-row opt-ins are frozen; `a6700_cosim_rowcheck` identities need `ap-send-trace` (cp-peer only) (E9364, E9365).
- F28: the last UART line follows `uipc_oom` (message-pool exhaustion [I]); revisit after the co-sim drains messages.
- F27 paused (SD-slot plan not applied). F26 (DWC3 M2) needs the owner's explicit go-ahead.
- Map claim C25 / frontier F07 ("pciedma.ko missing") are stale for `pciedma` (built in, R5); marked in the map.

## Repository state at consolidation

| Item | Value |
| --- | --- |
| Branch | `feat/a6700-tooling-crossplatform` (not pushed); records E9393-E9432 and the research files are committed locally in logical commits (not pushed); shared C files and the harness still being edited by M6a/G14 may be left uncommitted (see the ship report) |
| Map | `docs/map/sources/qemu-a6700.toml` claims through the E9425/E9428 batch; superseded claims marked in place (FINDINGS (d)) |
| Full suite | not run this session (owner rule); focused modules per record |
| Device-local | `.mcp.json.bak-2026-12-01` (untracked backup, leave untracked) |

## Session hygiene

- Run `venv/bin/python -m tools.research.a6700_preflight` first; read `docs/A6700_SESSION_SETUP.md` sections 2.7 and 3 before
  Ghidra or QEMU work, and `docs/A6700_ADDRESS_MAP.md` for conversions (appFw Ghidra = ELF VA + `0x100000`; CP Ghidra = file
  offset + `0x108000`).
- Ghidra (`ghidra_mcp status --all`): 8089 `a6700-headless` (incl. `/cp/cpapp-b.bin`, `/pcie-if.ko`), 8090 `a6700-appfw-full`,
  8091 `a6700-cp`, 8092 loaders on demand; MCP servers `ghidra`, `ghidra-appfw`, `ghidra-cp`; read-only queries only.
- Preserve failed receipts. No camera, USB, SD or host `/dev/mem` access in simulator work.
- Older handoffs (E9336-E9362) were removed from this file; they are in the records and in git history.
