# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-02, consolidated through E9513)

**Read first:** [FINDINGS.md](FINDINGS.md) (the always-current hub: platform facts, opt-in table, milestone stop points,
corrections, tooling rules, ranked open questions, E-ID index) and [INVENTORY.md](INVENTORY.md) (hardware/module table with
emulator status). This file is only the handoff: where each track stops, what is pending, and the exact next steps.
Evidence labels: [O] observed, [I] inference, [A] assumption, [U] unknown. [README.md](README.md) indexes the older CP reports.

Strategy: two-process AP+CP co-sim with the critical path M0..M9 (FINDINGS section (c)). Progress metric: the M0 gate list and
the scanout draw count, not the ring head.

## Owner rules for the next session

- Swarm agents: the orchestrator assigns slots (no QEMU concurrency limit on the Windows/WSL PC; keep to the assigned slots). Subagents are Sonnet 5.5 at medium effort (Haiku small, Opus hard).
- Never run the full test suite; focused test modules only. No real camera access for now.
- Make as few emulator runs as possible (owner, 2026-12-02): they cost the most wall time. Answer
  from existing data first (earlier rundirs: `uart0.log`, runctl and gate logs, CP/AP logs;
  `artifacts/a6700-boot/analysis/notes/<E-ID>/`; evidence records; Ghidra; `cpmap_query`). When a
  run is unavoidable, put all gates and plugins into one run, load a snapshot or ladder rung instead
  of a cold boot, and reuse an existing observer-free control when it already covers the claim.
  Every record lists the runs it made and why each was needed.
- Forward from the last working snapshot (owner, 2026-12-02): no separate verify or control runs;
  every run is also the run for the next question. Load the latest frontier rung, run forward with
  all gates needed, and take rolling snapshots during the run (at milestone gate hits or every N G
  instructions); the last one before the new stall becomes the next rung. Plugin gates
  (`pc_gate_trace`, `loop_watch` report) are observer-free under E9211 (only gdbstub and
  single-stepping are not; E9516 measured gated and ungated runs byte-identical), so a gated run is
  the control. A rung is checked by the next run that loads it (its log up to the blocker must match
  the run that made it), never by an extra run. Pin each rung's identity (binary, overlays, opt-ins,
  icount); a change that acts before it invalidates it, and the next needed run rebuilds it.
  Definition and reuse: docs/A6700_SESSION_SETUP.md, `artifacts/a6700-boot/ladders/`.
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
| M0 AP-only (zero-sync stand-ins, **PROBE**) | **E9444 (`zs11-r1`, binary `bins/g24-05768c7b`, ladder `ap-g24`, opts `g24-opts.txt`): first firmware-rendered OSD content frame, draw #46 = shooting-screen OSD, 86 draws, 81 non-zero snapshots, 25 LDEC jobs.** PNG (git-ignored): `artifacts/a6700-boot/zs11-r1/scanout/surf0-c0045-draw0000000000000046-640x480-rgba4444.png`. Stand-in CP replies, blend byte order [A]: not a fidelity claim. Refused: texture format `0x21`, CME blend fills `0xB01` 1/3; async completion not modelled | E9444 `zs11-r1` |
| M0 AP-only input and UI (**PROBE**, stand-in CP replies) | **E9445 (`zs12-r1`):** OSD complete: 110 draws, 0 refused, decoded blend/glyphs, double-buffered OSD A/B (0x40F/0x40E), presented frame = NTSC dialog. **E9448-E9450:** AP hardware keys via opt-in `ap-keys` (ADC/GPIO levels, `input.ko`'s own scan); NTSC dialog dismissed, drive-mode menu navigated; opt-ins `cp-osd-bound`, GPE zoom sprite. **E9451/E9452 (`menu3-r1`, binary `g32-77d623be`, ladder `ap-g32`):** front-key service `0x90280132` (AP->CP sync query) with the `cp-front-key` stand-in, hash-pinned key-table overlay (`tools/research/a6700_backup_keys_overlay.py`), GPE texture wrap: main MENU opens, 7 pages navigated, MENU back, PLAY no-card screen; 1,766 draws, 0 refused | E9445, E9448-E9452 |
| CP key/dial scan (static, E9447) | The CP does not scan UI keys; it pulls only mode dial and drive mode (own PBL ADC) and the EV dial pair via AP queue `0x00410025`; UI keys are AP-side. Producer behind `0x90280132` still [U] | E9447 |
| **M0 co-sim past the capidtbl (E9507, E9513, [A] overlay)** | **E9513:** with map-B value `0x8_09000000` as map-A item `0x00FA006C`, capsrv `0xE5` passes `0x5816d2`, the op-1 reply reaches the AP, `mpr::Init` completes (capidtbl/memory/dbg), no CP exception in 60 s; **G2 not reached: AP in cold-boot step `0x323A450` (E9516 open)**. E9507 (stop with the old [A] value): NULL store at `0x5816d2`; `tsk_final` is the shutdown finalizer | E9465, E9507, E9513 |
| M0 co-sim (real CP, earlier) | G1 only, G2 never, 0 draws. All 55 AP request bodies reach the CP (E9424); **E9446 (M6f-M6i): the real CP answers request A (`+4 = 3`), request B and cmd 4 (`{4, 0}` x2)** after the [A] map-A overlay carries the touch-panel ids, blob `0x01250005` and the LENS_DATA area (`make-mapb --grow-block0`); the LIF server fault was fixed by those Backup items; no CP exception for 40 s; the AP still stops at G1 (G2 0 hits). Earlier: E9437-E9439 (OptionInstall/LIF never started; group-`0x29A` ids; adam-stub REFUSE at epoch 7238 in the Adam-only overlay) | E9437-E9439, E9446 `m6i-r1` |
| M5 link transport | Closed: pull + defer + bell-out + latch, head 35, 46 pulls, 0 Oops to 40 s | E9412 `m5e-r2` |
| M4/M8 CP ready (standalone) | **G2..G7 pass, stop at the G8 LoadFile wait** (`/system/adam_app.bin`, `0x62BE40`) with `--cp-dma330 --adam-stub` and the rebuilt Backup (map A, [A]); also under `-icount` with `--rr-slice-ns 1000000` | E9428 `adam-r8`, E9432 `icx-r1` |
| M1 time base | Lockstep skew 0, 13/15 identical; harness default still `host` | E9393 |

## Built but not yet run (pending receipts)

- **E9470 `cp-jpeg`** (binary `bins/jpeg-5d559c92`): built and qtest-verified, never run by firmware. **E9502/E9503 `cp-gpe=fifo|sync`** and the **E9465 pull split** are run (see FINDINGS (b)).
- **E9417 trio** `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict` (binary `bins/pdfix-e565efb7`, plugins
  `plugins/pdfix-e565efb7/`). Its savevm layout differs from older binaries (older AP snapshots do not load).
- **E9421 `ldec`** device (`a6700-ldec`, binary `ldec-61e908e6`), unrun; R5 plan steps 8-10 open.
- **E9427** `A6700_GICDBG` opt-in (binary `bins/gicq-603a7935`, unrun; the first run records the off-state line count).
- **E9424 pull flags** `cp-link-peer-pull` (CP) and `cp-link-serve-pull` (AP): run in `m6a-r1` (55/55). **E9426 probes**
  `cp-hdmi-probe-zero`, `cp-adf-probe-0329-zero`, `cp-adf-probe-0327-zero`: run once (PROBE stand-ins).
  **E9428/E9432** `cp-dma330`, `adam-stub` (+ `-status`, `-rdy-ns`), `cp-rr-slice-ns`: run standalone (`adam-r8`, `icx-r1`).
- **In flight (the shared C files and the harness are still being edited):** G14 memory card + playback and M6a co-sim to G2 with real CP replies (further Backup items, adam-stub post-LoadFile contract). Landed since E9444 (each run once): `ap-keys`, `cp-osd-bound`, `cp-front-key`, GPE zoom sprite and texture wrap (E9448-E9452); key overlay file `a6700_backup_keys_overlay.py`. A co-sim pair rung must be rebuilt with the final binary (one cold save run).
- **Landed since E9432 (opt-ins, all run once):** `cp-seq-probe-zero-sync` (E9429-E9440), `pl330-dmaend-flush` (E9441-E9443), `gpe-draw-spc` (E9444), `ldec` (E9443).
- **QEMU 11.1.4 (E9430, E9431):** verified: AP ladder (after one rebuild; a ladder build can be non-canonical, so confirm each with one cold run), plugin `--until`, CP config E; co-sim pair identical at epoch 6000 with a bounded CP icount +4 at epochs 5052/5053. **11.1.4 is the default `QBIN` since 2026-12-02 (E9460):** `bins/current` -> `bins/det-b69f3fc7` since the E9463 cut-over (was `bins/q11-a-990609c7`); trees `q11.1.4` (G14) and `q11.1.4b` (M6a), incremental only; 10.0.0 trees frozen. The `ap-boot` ladder is rebuilt on it; every co-sim pair rung must be rebuilt (one cold `--pair-save` per binary). Cold runs to G7 vary under host load on this binary, so prefer loaded runs and repeat before a stop claim. **E9463:** fixed by `patch_icount_det.py` (rr-thread warp; `bins/det-b69f3fc7` is now the default: cold == cold == loaded at G7 = 26,920,034,784 ns / 13,149,742,544, re-confirmed by one loaded run on the rebuilt `ap-boot` ladder); the next incremental builds of `q11.1.4`/`q11.1.4b` carry it; snapshot and pair identities now include the `-rtc` base, so rebuild ladders and pair rungs on a patched binary. The `ap-boot` ladder is rebuilt on it; all three rungs are fresh on it (`first-screen-G7b` 27,184,244,574 ns / 13,281,847,439, built once disk space returned).
- **E9413 landed** (co-sim pair snapshots, M7 done): rung `cosnap1` (epoch 5052) exists but belongs to binary `cosnap-b034b1a4`.

## Exact next steps (ranked, set 2026-12-02 after E9513)

State: with the E9513 [A] map-A value `0x8_09000000` for Backup item `0x00FA006C` the real CP capidtbl server passes, the op-1 reply reaches the AP and `mpr::Init` completes; the AP then spends about 15.7 G instructions in cold-boot step `0x323A450` (appFw) and G2 is not reached in 60 s (E9513). The E9465 -> E9507 -> E9513 chain is reconciled (FINDINGS (d)): `tsk_final` is the shutdown finalizer, not a boot gate.

1. **E9516 blocker (another agent is on it; read its record first, do not duplicate):** why `0x323A450` does not return (callees `0x3494504`, `0x3495AC4`, `usleep(100000)`, `0x356ECD4`; gate them, observer-free confirmation per E9211). Pass: the AP reaches `CB_r_done`, then G2. Run configuration: `artifacts/a6700-boot/analysis/notes/e9513/cosim.sh` (E9465 r4 options + `cp-gpe=sync` + the `-6cB` Backup).
2. **VPH/VFXMIX model (E9480/E9481, E9510):** only after a co-sim run stops `UNMAPPED` on `0xF42A....`. Opt-in, fail closed: first the IRQ/frame core (`+0x00A0/A4/A8`, `+0x38` [I], INTIDs `0xC5/0xC6` at the guest-programmed MTG period), then AIC plane ports `0xE9..0xF0` (GO clears only after the described read); VFXMIX is a memory-to-memory producer upstream of VPH (XSYNC `0xEF..0xF1`). Decode the panel reader type `0x019CA308` writer first. Use the 128 strong pages of E9510, not the raw lead scan.
3. **cp-jpeg into playback (E9464/E9470):** run one co-sim playback decode with `cp-jpeg=on` (needs step 1); expected `tsk_jpeg` code 2 + AIF bit 4. Open: rate 2/4/8, trim, `+0x18`/`+0x90`/`+0x870`, output byte order. Pixels reach the panel only through step 2.
4. **Adam G8+ in co-sim:** AP file service answers LoadFile `/system/adam_app.bin` (`0x80BD017A`), then G9..G17 (E9428; needs step 1).
5. **Replace the AP-only stand-ins with real CP replies** (`cp-seq-probe-zero-sync`, `cp-front-key`, `cp-front-media`, `cp-udate`, `ap-keys` stay PROBE until then). Per E9485 the five E9446 rows need no CP reply; the front-key producer is a sub-micro "vcom" frame; `0x92F00962` needs Adam event `0x13`. Retail value of item `0x00FA006C` stays [A] (E9513).
6. M1: host-time input of the remaining lockstep divergences (E9393 section 7), then flip the harness default.

Speed tooling (WSL, all identity-checked against the reference cold G7 = 26,920,034,784 ns / icount 13,149,742,544): keep the eMMC base image on ext4 (`A6700_EMMC`); `loop_watch` (`--loop-watch action=report` to find a spin and its polled addresses, `action=ff,stores=fixpoint,ram=<ranges>` to skip time-only loops, `action=stop` to end a run) and `spin_ff` for the eMMC wait loop (E9491, E9501, E9505); `cp-gpe=sync` removes the CP spin in co-sim (E9502/E9503). Check every new stop with `loop_watch report` before assuming an idle loop is real.

Host notes: **Windows + WSL (current):** Ghidra 12.2 + MCP on Windows; QEMU 11.1.4, plugins and all runners in WSL Debian with runs on ext4; default `bins/current` -> `wsl-def-63f23667` (cold G7 identity in 84.5 s, loaded 11.9 s; ladder `artifacts/a6700-boot/ladders/ap-boot-wsl.toml`, all rungs canonical). `install_machine.sh` applies `patch_rr_rcu_det.py`, `patch_sd_inserted_fast.py`, `patch_plugin_icount_ff.py` by default. **Mac host: rebuild the 11.1 trees and the ladders before switching** (a binary without `patch_rr_rcu_det` can land on the second cold trajectory, E9493/E9498; snapshot and pair identities are per binary).

Co-sim run rules: detached, `--max-wall` at least 3000 s (about 30-42 s wall per guest second on the WSL host, E9492), `--stop-at-epoch` for bounded runs; the binary must carry `cp-link-defer-all`, `pciedma-irq-mask`, `pciedma-strict`, the pull flags and the pull split (check with `strings`); the CP machine adds `cp-gpe=sync`.

## Other open frontiers (unchanged, one line each)

- F12 per-row opt-ins are frozen; `a6700_cosim_rowcheck` identities need `ap-send-trace` (cp-peer only) (E9364, E9365).
- F28: the last UART line follows `uipc_oom` (message-pool exhaustion [I]); revisit after the co-sim drains messages.
- F27 paused (SD-slot plan not applied). F26 (DWC3 M2) needs the owner's explicit go-ahead.
- Map claim C25 / frontier F07 ("pciedma.ko missing") are stale for `pciedma` (built in, R5); marked in the map.

## Repository state at consolidation

| Item | Value |
| --- | --- |
| Branch | `feat/a6700-tooling-crossplatform` (pushed to the `origin` fork only, never `upstream`); records E9393-E9513 and the research files are committed locally in logical commits (not pushed); shared C files and the harness still being edited by M6a/G14 may be left uncommitted (see the ship report) |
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
