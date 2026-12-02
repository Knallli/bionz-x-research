# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-02, consolidated through E9452)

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
| M0 AP-only (zero-sync stand-ins, **PROBE**) | **E9444 (`zs11-r1`, binary `bins/g24-05768c7b`, ladder `ap-g24`, opts `g24-opts.txt`): first firmware-rendered OSD content frame, draw #46 = shooting-screen OSD, 86 draws, 81 non-zero snapshots, 25 LDEC jobs.** PNG (git-ignored): `artifacts/a6700-boot/zs11-r1/scanout/surf0-c0045-draw0000000000000046-640x480-rgba4444.png`. Stand-in CP replies, blend byte order [A]: not a fidelity claim. Refused: texture format `0x21`, CME blend fills `0xB01` 1/3; async completion not modelled | E9444 `zs11-r1` |
| M0 AP-only input and UI (**PROBE**, stand-in CP replies) | **E9445 (`zs12-r1`):** OSD complete: 110 draws, 0 refused, decoded blend/glyphs, double-buffered OSD A/B (0x40F/0x40E), presented frame = NTSC dialog. **E9448-E9450:** AP hardware keys via opt-in `ap-keys` (ADC/GPIO levels, `input.ko`'s own scan); NTSC dialog dismissed, drive-mode menu navigated; opt-ins `cp-osd-bound`, GPE zoom sprite. **E9451/E9452 (`menu3-r1`, binary `g32-77d623be`, ladder `ap-g32`):** front-key service `0x90280132` (AP->CP sync query) with the `cp-front-key` stand-in, hash-pinned key-table overlay (`tools/research/a6700_backup_keys_overlay.py`), GPE texture wrap: main MENU opens, 7 pages navigated, MENU back, PLAY no-card screen; 1,766 draws, 0 refused | E9445, E9448-E9452 |
| CP key/dial scan (static, E9447) | The CP does not scan UI keys; it pulls only mode dial and drive mode (own PBL ADC) and the EV dial pair via AP queue `0x00410025`; UI keys are AP-side. Producer behind `0x90280132` still [U] | E9447 |
| M0 co-sim (real CP) | G1 only, G2 never, 0 draws. All 55 AP request bodies reach the CP (E9424); **E9446 (M6f-M6i): the real CP answers request A (`+4 = 3`), request B and cmd 4 (`{4, 0}` x2)** after the [A] map-A overlay carries the touch-panel ids, blob `0x01250005` and the LENS_DATA area (`make-mapb --grow-block0`); the LIF server fault was fixed by those Backup items; no CP exception for 40 s; the AP still stops at G1 (G2 0 hits). Earlier: E9437-E9439 (OptionInstall/LIF never started; group-`0x29A` ids; adam-stub REFUSE at epoch 7238 in the Adam-only overlay) | E9437-E9439, E9446 `m6i-r1` |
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
- **In flight (the shared C files and the harness are still being edited):** G14 memory card + playback and M6a co-sim to G2 with real CP replies (further Backup items, adam-stub post-LoadFile contract). Landed since E9444 (each run once): `ap-keys`, `cp-osd-bound`, `cp-front-key`, GPE zoom sprite and texture wrap (E9448-E9452); key overlay file `a6700_backup_keys_overlay.py`. A co-sim pair rung must be rebuilt with the final binary (one cold save run).
- **Landed since E9432 (opt-ins, all run once):** `cp-seq-probe-zero-sync` (E9429-E9440), `pl330-dmaend-flush` (E9441-E9443), `gpe-draw-spc` (E9444), `ldec` (E9443).
- **QEMU 11.1.4 (E9430, E9431):** verified: AP ladder (after one rebuild; a ladder build can be non-canonical, so confirm each with one cold run), plugin `--until`, CP config E; co-sim pair identical at epoch 6000 with a bounded CP icount +4 at epochs 5052/5053. **11.1.4 is the default `QBIN` since 2026-12-02 (E9460):** `bins/current` -> `bins/det-b69f3fc7` since the E9463 cut-over (was `bins/q11-a-990609c7`); trees `q11.1.4` (G14) and `q11.1.4b` (M6a), incremental only; 10.0.0 trees frozen. The `ap-boot` ladder is rebuilt on it; every co-sim pair rung must be rebuilt (one cold `--pair-save` per binary). Cold runs to G7 vary under host load on this binary, so prefer loaded runs and repeat before a stop claim. **E9463:** fixed by `patch_icount_det.py` (rr-thread warp; `bins/det-b69f3fc7` is now the default: cold == cold == loaded at G7 = 26,920,034,784 ns / 13,149,742,544, re-confirmed by one loaded run on the rebuilt `ap-boot` ladder); the next incremental builds of `q11.1.4`/`q11.1.4b` carry it; snapshot and pair identities now include the `-rtc` base, so rebuild ladders and pair rungs on a patched binary. `ap-boot` rungs `boot-uart` and `appfw-G1` are rebuilt on it; `first-screen-G7b` still needs building on it (`a6700_snapshot_ladder build`; blocked by the 6 GiB free-disk guard, 3.2 GiB free on 2026-12-02; owner order: no further runs for now).
- **E9413 landed** (co-sim pair snapshots, M7 done): rung `cosnap1` (epoch 5052) exists but belongs to binary `cosnap-b034b1a4`.

## Exact next steps (ranked)

**Current tracks:** (A) **G14: memory card + playback** on the AP-only probe (the no-card playback screen is reached, E9452; next the card/SD path and a real playback frame; panel blend byte order [A]); (B) **M6a: co-sim up to G2 with real CP replies** (the real CP now answers request A/B and cmd 4, E9446; next the unanswered reply-queue rows `0x9101085C`, `0x916C0738`, `0x928708F7`, `0x92F00962`, the `0x90280964` set row, and the `adam-stub` post-LoadFile contract); (C) the QEMU 11.1.4 default switch is **deferred** until A and B settle.

1. **Make the CP servers start and reply** (E9437-E9439): the 55 bodies arrive but OptionInstall `0x590498` (reply 12 B to
   `0x8277096F`, `u32[+4]` must be 1) and lens-BL `0x400AA4` (reply `{4,0}` to `0x811D619D`) never run. Carry the Backup items the boot phase reads (group `0x29A`, `0x01250003`, touch panel `0x01010002`; [A] from map B), find the next CP exception, and add the `adam-stub` post-LoadFile contract (E9438). Then one combined co-sim (E9412 recipe + both pull flags +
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
5. QEMU 11.1.4 cut-over (E9430, E9431, E9460): **done** (default `QBIN` is `det-b69f3fc7` since E9463; `ap-boot` rebuilt except `first-screen-G7b`, blocked on free disk). Left: rebuild the co-sim pair rung with tree b's binary (one cold save run) and one co-sim smoke.
5b. **G14 (E9445-E9452):** the OSD is complete (0 refused); next the memory-card path and playback frames, and the CP key-state producer behind `0x90280132` (E9451/E9447; M6 contract table). Keys stay AP-side; `ap-keys` + `cp-front-key` + the key overlay are probe inputs, not fidelity claims.
6. M1: find the host-time input of the 2/15 lockstep divergences (E9393 section 7), then flip the harness default.

## Other open frontiers (unchanged, one line each)

- F12 per-row opt-ins are frozen; `a6700_cosim_rowcheck` identities need `ap-send-trace` (cp-peer only) (E9364, E9365).
- F28: the last UART line follows `uipc_oom` (message-pool exhaustion [I]); revisit after the co-sim drains messages.
- F27 paused (SD-slot plan not applied). F26 (DWC3 M2) needs the owner's explicit go-ahead.
- Map claim C25 / frontier F07 ("pciedma.ko missing") are stale for `pciedma` (built in, R5); marked in the map.

## Repository state at consolidation

| Item | Value |
| --- | --- |
| Branch | `feat/a6700-tooling-crossplatform` (not pushed); records E9393-E9452 and the research files are committed locally in logical commits (not pushed); shared C files and the harness still being edited by M6a/G14 may be left uncommitted (see the ship report) |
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
