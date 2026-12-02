# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-02, consolidated through E9422, plus E9413, E9420, E9427)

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
| M0 AP-only (cp-peer stand-ins, PROBE) | Frame-loop thread blocked in `scr0039_boot_controller::process_power_on` (condvar wait, never returns); one clear draw; first blocking sync row `0x0329` (acked without reply), `0x0327` second candidate [U] | E9419 `e9419-r1` (ladder `ap-g12`, binary `bins/g12-c4c915cd`) |
| M0 co-sim (real CP) | G1 only, G2 never, 0 draws; the real CP runs its inbound path for all 55 AP requests, but the CP DMAC model aborts every payload pull (AP DRAM source, no CP->AP read path), so no request body reaches a CP service (E9422 [O/I]) | E9412 `m5e-r2` (binary `bins/m5e-b5456b02`), decoded in E9422 |
| M5 link transport | Closed: pull + defer + bell-out + latch, head 35, 46 pulls, 0 Oops to 40 s | E9412 `m5e-r2` |
| M4 CP ready | `0x010BC9EC = 5` (G2 BOOT_ERR); G3 flag `0x01A12471 = 1` behind it; no Adam model | E9398, E9394 |
| M1 time base | Lockstep skew 0, 13/15 identical; harness default still `host` | E9393 |

## Built but not yet run (pending receipts)

- **E9417 trio** `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` (binary `bins/pdfix-e565efb7`, plugins
  `plugins/pdfix-e565efb7/`). Its savevm layout differs from older binaries (older AP snapshots do not load).
- **E9421 `ldec`** device (`a6700-ldec`, binary `ldec-61e908e6`), unrun; R5 plan steps 8-10 open.
- **E9427** `A6700_GICDBG` opt-in (binary `bins/gicq-603a7935`, unrun; the first run records the off-state line count).
- **In flight (not recorded yet):** M6a (E9424, CP->AP read path, edits in `sony-a6700.c`, `sony-a6700-cp.c`,
  `a6700_link_harness.py`) and G13 (E9426, cp-seq probe replies in `sony-a6700.c`). Their records land in the next
  consolidation; a co-sim pair rung must be rebuilt with their binary (one cold save run).
- **E9413 landed** (co-sim pair snapshots, M7 done): rung `cosnap1` (epoch 5052) exists but belongs to binary `cosnap-b034b1a4`.

## Exact next steps (ranked)

1. **Implement the opt-in CP->AP payload pull** (E9422 section 4; M6a E9424 is in flight; both machines, default off): the CP DMAC defers a bank-B
   list whose source is the payload of a descriptor the AP published, sends one `READ_REQ` (space `AP_DRAM`), completes on
   `READ_RESP`; the AP serves only exact matches of its own published descriptors. Then one co-sim run (E9412 recipe plus the
   new flag and the E9417 trio) with the E9422 pass signatures; the CP replies it produces are the first real test of the
   CP preconditions (which reply gates G2, whether `ADAM_BOOT` suffices).
2. **`run_i` stops first at the HDMI sync row `0x010a`** (E9420: `process_power_on` waits for `sequence_boot` to finish; rows
   `0x010a`, `0x0101`, `0x0117` x5, then `0x0329`, `0x0327`). Next: the G13 probe replies (E9426, in flight), then the
   **static `0x0329` and `0x0327` reply contracts** (E9416 section 2: `AdfSystemSoundTable`, dispatch case `0x207`, body
   candidate `0x66d402` [A]; `0x0327` sender not decoded). Then one AP-only run from ladder `ap-g12` with `tkey` gates on
   `FUN_035b3a38` and the `run_i` return, plus a gate on `Lz77Decoder::decodeImpl` (libObj `0x173ccc`, R5 section 3) to learn
   in the same run whether the boot screen decodes atlases (gate only; `ldec=on` would need a new ladder).
3. **Static: Adam G2** (E9398 section 7): the pin reads behind code 5 (`0x628D10`, G0 pin ids) and the writer of
   `0x01A12471`; then an opt-in Adam GPIO contract with every value [A] (INVENTORY AD2).
4. **Combined co-sim run rules (for step 1):** the binary must carry `cp-link-defer-all`, `pciedma-irq-mask`,
   `pciedma-strict` and the new pull flag (check with `strings`); detached, `--max-wall` at least 3000 s, budget at least
   32 s guest.
5. M1: find the host-time input of the 2/15 lockstep divergences (E9393 section 7), then flip the harness default.

## Other open frontiers (unchanged, one line each)

- F12 per-row opt-ins are frozen; `a6700_cosim_rowcheck` identities need `ap-send-trace` (cp-peer only) (E9364, E9365).
- F28: the last UART line follows `uipc_oom` (message-pool exhaustion [I]); revisit after the co-sim drains messages.
- F27 paused (SD-slot plan not applied). F26 (DWC3 M2) needs the owner's explicit go-ahead.
- Map claim C25 / frontier F07 ("pciedma.ko missing") are stale for `pciedma` (built in, R5); marked in the map.

## Repository state at consolidation

| Item | Value |
| --- | --- |
| Branch | `feat/a6700-tooling-crossplatform` (not pushed); records E9393-E9422 and the research files are uncommitted in the working tree |
| Map | `docs/map/sources/qemu-a6700.toml` claims to C1140; superseded claims marked in place (FINDINGS (d)) |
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
