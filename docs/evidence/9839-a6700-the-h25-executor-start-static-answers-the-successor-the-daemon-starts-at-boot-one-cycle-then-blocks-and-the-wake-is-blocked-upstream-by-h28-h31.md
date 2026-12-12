# E9839 — The H25 executor-start static answers the successor (the daemon starts at boot, one cycle, then blocks; the wake is blocked upstream by H28+H31), and the scan512 run extends raw capture coverage to epoch 62408 while its 314 MB of tap writes perturb draw counts by -13.5%

**Date:** 2026-12-11 · **Round:** E9839 · **Claims:** C9444 (scan512 run), C9445 (H25 static) · **Frontier:** F31-H25 decided (corrected; stays open on its original question)
**Receipt:** `/home/simon/a6700-runs/e9839-m2-scan512-130k/` (+ `e9839-scan512/` tap dir, `.out`, `e9839-scan512.env`, `e9839-m2-scan512-130k.cp_gates.txt`, launch log `e9839-launch.log`)
**Verdict:** reached (exit 0), `--stop-at-epoch 130000`, **0 of 10 checks failed**, `failures: []`, 857.6 s wall.

## 1. Question and round design

Two deliverables, both rule-compliant:

1. **The documented next run (E9838's NEXT_SESSION entry):** the E9838 recipe + ONE token —
   `scanout-max-frames=512` (cap 4096 per E9451; E9838's default 64 was exhausted at epoch 35889).
   Stuck: the raw-capture coverage stopped at 64 frames, so the menu and exclusion states had no
   pixel evidence. Moves it: more raw frames over the window. Producer: the host-side tap through
   the same waiver channel (AP_STANDINS + A6700_REBIND_AP_OPTS), DEBUG class per E9605.
2. **The between-iterations static discriminator for F31-H25** (playbook §2d(c)(1)): the row's
   discriminator block names the next step — "the successor is the executor-start static (refs
   who/tree on the task entries 0x58fd94/0xBFC908)". Stuck: the four E9804 gates read HIT=0 in
   every resume window and the records read "the executor never starts". Moves it: naming the
   task-creation chain and the executor's true lifecycle. Producer: `a6700_refs who/tree/vtable`
   + the ledger contract + `a6700_disasm --cp` — no run needed.

Pre-launch code check: `scanout-max-frames` is a plain machine-state int read at the capture
decision (cap 4096, default 64), no snapshotted state, no new qdev property — layout-neutral for
rung e9590 exactly like E9838.

## 2. Launch identity (all [O])

- Run `e9839-m2-scan512-130k` = the proven E9838 recipe (rung e9590 resume @32900, QBIN
  `f142-2c928aee`, CP_BACKUP 6cB, ap-keys-m0.txt 26 events, `gpe-draw-spc=on`, tap on, window
  130000) with ONE addition: `scanout-max-frames=512`.
- Dry run EXIT=0: all six tokens in `run_spec.rebind.added_ap_opts` and `.machine_opts`;
  `validation: []`, `failures: []`, `dry_run: true`; cp_qemu carries no tap tokens; plan preserved
  at `notes/e9839/e9839-dryrun-plan.json`; dry-run harness dir removed (F-235).
- Launch: `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9839-scan512.env
  m2-scan512-130k 3000 --load-pair e9590 --stop-at-epoch 130000`, EXIT=0.

## 3. The scan512 run (claim C9444)

### 3.1 Census and coverage [O]

- **512 raw + 512 json captures (cap 512 hit), surf0 266 + surf1 246, 187 distinct raw_sha256,
  314572800 raw bytes (= 512 x 614400 exactly).** First capture c0000 = draw #2 (clear,
  is_content False); last capture = draw #524 (is_content True).
- Coverage epochs **35663..62408**: latch window 0 (0x37216100) at draw #2 epoch 35663, window 1
  (0x38fb4100) at draw #31 epoch 35725 (same bases as E9838); limit line "snapshot limit reached
  (512 frames): later draws are counted but not written" at **epoch 62408**. The raw coverage
  EXTENDED (E9838: 64 frames to epoch 35889) but did NOT reach the full window: the later states
  (epoch 62408..130000, draws ~#525..#1223) have per-draw JSON hashes only. Full-window RAW
  coverage would need ~1300 frames at proportionally more I/O perturbation; a targeted short-window
  run ending at a state of interest is the cheaper tool for viewing one screen. The full-window
  pixel CENSUS is unaffected: `draws.jsonl` logs every accepted draw.
- **draws.jsonl: 1223 accepted draws** (blit16-spc 917, fill16-blend 163, fill16 127,
  blit8to16-spc 16; all GPE0; ops 0x10 933 / 0xe3 163 / 0xe1 127), 280 distinct window hashes,
  changed=1189, all_zero=43, uniform=50, clear=50; first non-uniform = seq 1 (draw #3, fill16-blend
  640x2 — as E9838); last seq 1222 (draw_count 1299, fill16 100x32). One refusal (draw #321
  op=0x01 dst=0x10a9e6c0 "no free surface" epoch 48385; E9838: #299 @48389). draw_count 1299,
  doorbells **1426**.

### 3.2 Consistency vs E9838: invariants preserved, counts perturbed [O]/[I]

- Preserved: keys 26/26 IDENTICAL epochs (39999..128299); uart 1362 B / 11 screens, same navigation
  sequence (no PCIe STALL this run — E9838 had one; consistent with its [I] tap-I/O artifact,
  random); base gates IDENTICAL (FWD/WALK 14557, OUTV/PRED/T2/ZERO/W0STORE 5820, STUB0/SYSV 2910,
  SINK 7, DISP 3, ctl 4); LDEC 181/75 (vs 177/73); txq peer-not-taking 1453 (vs 1396, absorbed);
  timebase 97100 samples, boundary skew 0; E9804 four gates hits=0 (exit-summary lines — the
  dormancy facts stand).
- Deltas beyond the jitter band: doorbells 1426 vs 1648 (**-13.5%**), accepted 1223 vs 1452
  (-15.8%), draw_count 1299 vs 1488 (-12.7%), ALLOC0/PULL 4635 vs 4829 (-4%), wall 857.6 vs 739.3
  (+16%).
- [I] Mechanism (correlation; base-gate identity rules out a guest behaviour change): the 448 extra
  raw captures add +275 MB of host writes at the draw-completion point BEFORE the status bit; under
  sysv-clock lockstep that host I/O contention steals guest execution from the virtual-time budget,
  so draw-side counts scale inversely with tap I/O volume. E9838's "~±1%" band holds AT 64-frame
  volume (E9837 no-tap 1637 -> E9838 1648 = +0.67%); at 512-frame volume it is -13.5%.
  **Correction to E9838's stability claim:** the pixel census is stable at EQUAL capture volume,
  not across different max-frames settings; cross-run count comparisons require equal tap
  configuration. The tap remains state-passive; the perturbation is host-side timing only.

## 4. The H25 executor-start static (claim C9445)

Tools: `a6700_refs who/tree/vtable` (+`--data`), ledger `docs/map/annotations/cp.toml`
(E9789/E9790 entries), `a6700_disasm --cp`, od dump of the table region. No run.

1. [O] `refs who 0x58FD94 <Board_Daemon_Task>`: no callers in any indexed form; the single
   reference is the pointer word `0xE906CC = 0x58FD95` — a task-table record. The ledger names the
   table: **static task table `0xE9049C`**; the record carries id `0x20`, stack size `0x2000`,
   stack `0x02cfb000` (od-verified; siblings `0x5814f5`/0x9b capsrv family, `0x58209d`/0x22,
   `0x58b0b1`/0x9d, `0x590051`/0x9e, `0x5903d5`/0x9e, `0xbe00d5`/0x9a, `0xbe3f37`/0x9b, stacks
   0x02CE1000..0x02CFF000, all size 0x2000). The table base itself has zero indexed references
   (pointer words, movw/movt, ldr literal, direct/tail calls all zero) -> the creator function is
   **[U]** (searched forms listed; register-indirect consumption is not indexed). The creator's
   identity blocks nothing: the table is static firmware data and the task demonstrably runs at
   boot (item 3).
2. [O] `refs who 0xBFC908 <Board_Monitor_Task>`: single reference = **vtable `0xE82790` slot 1**;
   `refs vtable 0xE82790`: 13 slots, **materialized by `movw/movt 0x58FE8C r1 = 0xE82790` inside
   Board_Daemon_Task itself**. The ledger (E9790) is explicit: "Board monitor service #1 of the
   daemon state machine (NOT an independently scheduled task - E9790 corrects the E9787 reading;
   entry 0xBFC909 = slot 1 of the 16-entry state-to-handler table 0xE82790, dispatched by
   Board_Daemon_Task 0x58FD94 when a wake message arrives on queue 0x902804B6 while state word
   0x19D7244 == 1)"; it drives panel updates 0xBFC416/0xBFC4CE over buffer 0x19D71E4 + input scan
   0x58C2B0 -> **the A36 panel-scanout hypothesis is contract-supported**.
3. [O] **The liveness correction (the round's key finding).** The entry gate at 0x58FD94 can hit
   only at task creation. The task is a boot-cycle-then-block loop: ledger "Run e9789-c1: executed
   once, one cycle (boot info message -> service #0 panel update), then blocked again"; 0x73218C
   "executed once (the boot message)"; the monitor service "never executed - no wake arrived after
   the single boot message". The loop is `osal_rcv_msg_tmo 0x559334(0x902804B6, buf, -1)` (ledger
   -named, 251 callers) INSIDE the function, so a living blocked task never re-enters 0x58FD94.
   The resume runs (e9836/e9837/e9838/e9839, rung e9590 @32900) cannot distinguish "alive+blocked"
   from "never started" with the entry gate — **"the executor never starts" is underdetermined and
   is corrected to "starts at boot, one cycle, blocks; no wake ever arrives"**. The gate file's own
   comment flagged the ambiguity ("a 0 here stays ambiguous between 'no post' and 'executor never
   started' - the liveness reading is the point"); the ledger resolves it. [I] For the current
   lineage the daemon is alive+blocked: same firmware, boot completed (UI/keys/GPE all run),
   static table, e9789-c1 precedent. The decisive cheap discriminator: a **CP-only cold gate run**
   (E9821 precedent `gate-e9821-sio-cold`, 42000 epochs) with the E9804 gate file — the entry gate
   alone answers the creation question; documented as the next-run candidate.
4. [O] **Why no wake — the chain collapses into two existing rows.** The sole producer to
   0x902804B6 is `Display_Info_Msg_Send 0x73218C` (ledger), callers: vcom init `0x2343E8` (boot —
   fired once), `0x730BBA` (interface slot 1 of table 0xD324B0 — the dead vcom per-frame receiver,
   **H28**/E9812b/c), `0x731F68` (id-1 wake callback slot 56 of table 0x10C77DC — needs the
   completion callback 0x731C3C, which needs the SIO service request 0x740017 to complete; it
   times out, **H31**/E9821/E9822, INVENTORY C13). Both non-boot wake callers are blocked by
   existing rows: **H25's dormancy collapses into H28 + H31; no independent blocker remains.** The
   0x902804B7 sender side keeps the ledger's E9791 boundary ("No static sender of 0x902804B7 exists
   - the sender side comes from the IPC/UI layer"); the row's original question (which IPC/UI
   producer would deliver) stays open per E9805/E9806 (candidates: sub-micro ObjPower class L3,
   run-time-config qid; playback structurally unreachable).
5. [O] This round's disasm of `0x58FD94..0x58FEF6` matches the ledger contract start-for-start:
   stack struct (byte 0x14), clears `[0x016b28bc]`/`[0x016b28c4]`, `bl 0xbf2a46` (Board_Event_Post)
   r0=2, state gate `[0x019d7244] > 2` -> 0x590022, `movw/movt 0x902804B6` -> `bl 0x559334`, then
   the dispatch `ldr.w r0, [0xE82790, state, lsl #2]` + `blx r0` with `(0x01ACDD88, buf)`, result
   <= 1 becomes the next state word, else `bl 0xbfd7b4` (snapshot copy); then `bl 0x52ce54` (7,
   0x019d7258) (VFC counter reader, E9643), `bl 0xbfd7ee`, compare vs `[0x019d725c]`, `strd` into
   `[0x016b28b8]`.
6. [O] No new ledger names: every decoded callee is ledger-named. `annotations add` NOT needed.

## 5. Row decisions and record corrections

- **F31-H25 stays open** (its original question — the IPC/UI producer to 0x902804B7 — remains [U]
  with named candidates), but its mechanism reading is corrected as in §4 item 3; the successor
  question is ANSWERED (§4 items 1-2, 4). `evidence_for` += E9839; the discriminator's tool field
  records the static as done.
- **In-place addenda:** the e9836 record (title + section 3.3 "never starts", "periodic monitor")
  and the e9837 record (section-5 bullet) each carry a short addendum pointing here; the dormancy
  FACTS stand, only the interpretation is superseded.
- **F31-H28 / F31-H31:** no edits — H31's statement already carries the SIO/wake connection
  (E9821); E9839 corroborates it from the producer side.
- The `gpe-draw-spc` default-on promotion decision (owner input; E9605 classification) is
  unaffected.

## 6. Repeatability

```
bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9839-scan512.env \
     m2-scan512-130k 3000 --load-pair e9590 --stop-at-epoch 130000
```
from the repository root in WSL (`/home/simon/venvs/bionz-x/bin/python`); the scanout dir must be
pre-created fresh (exclusive create); dry-run first and delete the dry-run harness dir (F-235).
Helpers: `notes/e9839/scripts/` (`e9839_dryrun_check.py`, `e9839_analyze_result.py` — F-235 class).
Note the tap-I/O perturbation (section 3.2): cross-run count comparisons require equal
`scanout-max-frames`.

## Addendum (E9840, 2026-12-11): the [I] liveness claim is confirmed [O]

The documented cold discriminator ran as `gate-e9840-cold-daemon` (current lineage
f142-2c928aee + 6cB + cp-vph-pnl-frame=on, cold, 42000 epochs, exit 0, 0/12 checks,
305.2 s): E9804_DAEMON_TASK hit=1 at epoch 339 (entered exactly once = created at boot,
one cycle, then blocked), E9804_WAKE_PRODUCER hit=1 at epoch 331 (the single boot info
message, before the daemon entry), MONITOR_TASK and WAKE_POLL zero, control 2498 hits.
The correction "starts at boot, one cycle, blocks; no wake ever arrives" is receipt-backed
[O] on the current lineage (claim C9446, evidence 9840). No rewrite of the above.
