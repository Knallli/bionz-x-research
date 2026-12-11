# E9837 — The one-token control gpe-draw-spc=on moves the co-sim draw lever (52 -> 1637 doorbells, >=1280 real SPC draws): the presentation gap WAS the SPC config gate, and the display-service chain is not its precondition

**Date:** 2026-12-11 · **Round:** E9837 · **Claim:** C9442 · **Frontier:** F31-H25 (strengthened), F31-H28 (framing changed)
**Receipt:** `/home/simon/a6700-runs/e9837-m2-keys-spc-130k/` (+ `.out`, `e9837-spc.env`, `e9837-m2-keys-spc-130k.cp_gates.txt`, launch log `e9837-launch.log`)
**Verdict:** reached (exit 0), `--stop-at-epoch 130000`, **0 of 10 checks failed**, `failures: []`, 751.8 s wall (peer-stop at 751.8/753.3 s).

## 1. Question and round design

E9836 established that the GPE presentation stops at epoch 41349 regardless of input (52 doorbells,
all 35637->41349) while the UI navigates and LDEC decodes, and that the SPC/CME content draw path is
modelled only under the `gpe-draw-spc` probe (E9444/E9445, opt-in, default off per E9605) which no
co-sim recipe ever carried while every AP-only content-draw ladder (110-1766 draws) had it on.

Three sentences (playbook §0): **stuck** — the presentation stops at 41349 with the SPC path
unevaluated (zero SPC refusals because zero evaluations); **moves it** — `gpe-draw-spc=on` makes the
model parse SPC commands (0xB000 register sprites, 0x9000 fills, 0x1000 texture sprites), start the
CME on PE[0xB00] and apply the E9445 blend fills; **producer** — the host-side machine option through
the E9579 waiver channel; the libgpe.so decode (E9444/E9445) is the firmware-derived contract, and
the probe label makes the resulting draws lookahead-lineage like the AP-only ladders.

**Pre-launch code check (layout neutrality, notes/e9837/notes.md §pre-launch):** `gpe_draw_spc` is a
machine-state bool (sony-a6700.c:4601) set via property (19198), validated at init (18778: requires
gpe-draw=on — DEFAULT-ON, 17726), passed to `a6700_create_gpe` at machine init (18782-18787) and
stored per device as `spc_draw` (2507); the `spc[16]`/`spc_set`/`spc_dumps`/`spc_async` fields exist
unconditionally, and `vmstate_a6700_gpe` (2466-2494) does not contain the option or the spc state ->
layout-invariant for rung e9590, the option survives the resume load, the CMF ring state (version 3)
is snapshotted, and the SPC path is a superset of the legacy type-0xE parser (dispatch switch:
cases 0xE/0xB/0x9/0x1/0x2/0x0) so boot-phase commands are preserved. The experiment was safe to
launch on the resume path.

## 2. Launch identity (all [O])

- Run `e9837-m2-keys-spc-130k` = the proven e9836 recipe (rung e9590 resume @32900, QBIN
  `f142-2c928aee`, CP_BACKUP 6cB, ap-keys-m0.txt 26 events) with ONE behavioural change:
  `gpe-draw-spc=on` in `AP_STANDINS` and `A6700_REBIND_AP_OPTS` (RUNPFX=e9837).
- Dry run first: `gpe-draw-spc=on` present in `.machine_opts`, `.commands.qemu`, `.commands.runner`,
  `run_spec.rebind.added_ap_opts[1]`; `validation: []`, `failures: []`; plan preserved at
  `notes/e9837/e9837-dryrun-plan.json`; the dry-run harness dir was removed before the real launch
  (F-235). The runtime command line in `ap/summary.txt` confirms the token in `-M`.
- All 26 key events fired (#1 epoch=39999 .. #26 epoch=128299).
- Launch: `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9837-spc.env
  m2-keys-spc-130k 3000 --load-pair e9590 --stop-at-epoch 130000`, EXIT=0.

## 3. Findings

### 3.1 The draw lever moved [O]

- **1637 `a6700-gpe0: CMF doorbell` lines** (vs 52 in E9836), distributed across every key interval
  from 39999 to 128299 (17-163 per interval) plus 19 after the last key. The presentation no longer
  stops at 41349.
- **Real SPC pixel draws executed: draw_count reached >= 1280** (the bounded log `draw_count <= 64 ||
  % 256 == 0` shows #1..#64 then #256/#512/#768/#1024/#1280; vs 0 draw lines in E9836). Types seen:
  `fill16` op 0xe1 **640x480 full-screen** (dst=0x37216100), `fill16-blend` op 0xe3 (640x2 / 2x480
  strips), `blit16-spc` flags 0x1010 (76x48 tiles at 120,374 / 196,374 ...), `blit8to16-spc`.
  `device_prefixes` (summary.txt): a6700-gpe0 1696 lines.
- **Zero SPC refusals**: no "SPC command refused" line. The six "refused" matches are CP-side
  `a6700-cp: unmodelled request dst=0x828.../0x809... refused NNN` lines — the pre-existing link
  request-modelling category (bounded counters 100/128/200/256/300, each followed by `pending slot`
  and `READ_RESP status 0`), not SPC.

### 3.2 The UI navigated a full cycle [O]

uart 1362 B, **11 screen lines**: boot sequence (rep_boot -> rep_shooting, rep_boot -> dlg_etc019,
rep_shooting -> scr0132_0001), the menu open (scr0132_0001 -> scr7036_0009, LEFT@48000), a menu
exit (scr7036_0009 -> rep_shooting), and NEW screens `exclusionreason_2line` (x2) with returns.
LDEC: 177 lines / 73 jobs done (vs 34 in E9836) — the new screens' atlases decoded too.

### 3.3 The display-service chain is not the presentation's precondition [O]

All four E9804 gates stay **HIT=0** over the whole window (WAKE_POLL 0x731962, WAKE_PRODUCER
0x73218C, DAEMON_TASK 0x58fd94, MONITOR_TASK 0xBFC908) while the UI actively presents content. The
GPE/CMF presentation path runs independently of the CP board-daemon chain. E9836's executor-dormancy
finding stands and is strengthened; H28's frame-path framing changes: content draws no longer wait on
the vcom peer / 0x902804B7 chain.

### 3.4 Link and window health under content load [O]

Base gates: FWD/WALK 14557, OUTV/PRED/T2/ZERO/W0STORE 5820, STUB0/SYSV 2910, **ALLOC0/PULL 4825
(vs 1068 in E9836 — content traffic quadrupled the CP alloc/pull activity)**, DISP_DP/DPEXEC/
DP_REPLY 3, SINK 7, control 4. Checks: 222111 AP->CP WRITE frames forwarded (cumulative), bridge
refusals [], unserved reads [], no link ERROR lines, no PCIeDMAC fails, link endpoints quiescent.
**txq backpressure: 1396 "peer is not taking bytes" lines** (log rule: first 8 frames then every
100th) — sustained pressure that the F-142 drain absorbed: the window completed 0/10 with bridge
parity (E9835's mechanism works at ~4x traffic). Timebase: 97100 samples, skew 0.

### 3.5 E9830 is definitively dead [O]

E9830's "the rendering opts (gpe-draw-spc, pl330-dmaend-flush) BREAK AP guest execution on the
co-sim resume path" was corrected by E9831 to a launch-configuration confound. E9837 runs
`gpe-draw-spc=on` on the corrected recipe (and f142 has `pl330_dmaend_flush` DEFAULT-ON, 17735) with
exit 0 and 0/10 — the confound correction is now positively confirmed. (Addendum into the 9830
record.)

## 4. Milestone impact (FINDINGS section (c))

[I] **M9 "Same frame with real CP replies (co-sim)" is reached WITH THE PROBE TOKEN**: the co-sim
run presents content frames (>=1280 SPC draws incl. a 640x480 full-screen fill, the same command
types as the AP-only M9 frame) with the real CP process replying over the link; E9836 (spc off) and
E9837 (spc on) are the flag-off/on control pair the M9 row asked for ("no flag-off control run for
gpe-draw-spc"). Caveats recorded, not hidden: (1) probe lineage — `gpe-draw-spc` is a probe per
E9605, the draws are lookahead quality like the AP-only ladders; (2) the recipe inherits
`cp-stub=on` from the rung's saved machine opts (every co-sim run since e9590; a cp-stub-off config
is untested [U]); (3) pixel-identity vs the AP-only frame is NOT verified — the scanout tap is
debug-off, so the next run (E9838) adds `display-scanout=on` for the raw+JSON frame capture.
Remaining M9 boundary unchanged: av-cam OSD/video composition (VFX/AIF) for the panel image.

**Draw metric (the objective's progress metric):** co-sim scanout draw count moved 55 -> **1637
doorbells / >=1280 real SPC draws** (130000-epoch window, probe token). The AP-only comparison
points (nav14-r1 1078, menu3-r1 1766) are different windows; the co-sim number now exceeds nav14.

## 5. Frontier rows and the model decision

- **F31-H25** (executor never starts): stays open; E9837 adds the stronger fact — the executor is
  dormant while the UI actively presents content, so the chain is not a precondition for GPE content
  frames. The successor question (who starts the executor, and what the chain is FOR if not the draw
  path) stands.
- **F31-H28** (vcom peer, owner decision): framing changed — the content-draw path no longer waits on
  the vcom peer. The owner decision it carried (model the per-frame receiver vs accept the boundary)
  is no longer a frame-path blocker; what the display-service chain does remains open (H25 successor).
- **Model decision point (owner input needed):** E9605 (owner decision 2026-12-08) classified
  `gpe-draw-spc` as a PROBE (keep off). The contract is firmware-derived (libgpe.so decode E9444/
  E9445, 0-refusal validated, and now a 0/10 co-sim run); playbook §4 and the 2026-12-10 owner
  decision say pure hardware models go default-on with an `=off` control. Promoting the probe would
  override an explicit owner classification -> owner input. Until then the documented recipe carries
  the opt-in token (E9837 is the proof it works end to end).

## 6. Repeatability

```
bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9837-spc.env \
     m2-keys-spc-130k 3000 --load-pair e9590 --stop-at-epoch 130000
```
from the repository root in WSL (`/home/simon/venvs/bionz-x/bin/python`); env, gate file and key
schedule are pinned paths; dry-run first and delete the dry-run harness dir (F-235). Helpers:
`notes/e9837/scripts/e9837_dryrun_check.py`, `e9837_analyze_result.py` (the F-235 friction class:
no project tool inspects a run receipt or dry-run plan offline).
---

**Addendum (E9839, claim C9445, 2026-12-11):** the section-5 F31-H25 bullet's parenthetical
"(executor never starts)" is corrected: the static discriminator (refs who/tree + vtable + ledger
contract + disasm, no run) shows Board_Daemon_Task starts from the static task table 0xE9049C
(record 0xE906CC; creator [U]) and runs one boot cycle before blocking in `osal_rcv_msg_tmo
0x559334(0x902804B6, buf, -1)` — ledger e9789-c1 [O]: "executed once, one cycle ... then blocked
again"; the entry-gate HIT=0 of the resume runs is the expected signature of a living blocked task.
Board_Monitor_Task is vtable 0xE82790 slot 1 (service #1 of the daemon state machine, not a task;
E9790), dispatched on a wake message; the chain drives panel updates (A36-supported). The successor
question "who starts the executor / what the chain is FOR" is ANSWERED; "the executor is dormant
while the UI actively presents content" stands as an observation (no wake ever arrives: the sole
producer 0x73218C's non-boot callers are the dead vcom receiver 0x730BBA (H28) and the id-1 wake
0x731F68 whose SIO request 0x740017 times out (H31/E9821)). Details: the E9839 evidence record,
notes/e9839/notes.md section 2.2, and the in-place addendum in the e9836 record.
