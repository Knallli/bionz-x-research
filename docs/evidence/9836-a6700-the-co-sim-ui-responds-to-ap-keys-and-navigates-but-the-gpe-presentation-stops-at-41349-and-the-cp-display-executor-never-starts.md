# E9836 — The co-sim UI responds to hardware keys and navigates, but the GPE presentation stops at epoch 41349, the CP display-service executor never starts, and the content draw path is config-gated behind the gpe-draw-spc probe

**Date:** 2026-12-11 · **Round:** E9836 · **Claim:** C9441 · **Frontier:** F31-H25 (discriminator executed), F31-H28 unchanged
**Receipt:** `/home/simon/a6700-runs/e9836-m2-keys-130k/` (+ `.out`, `.runspec.json`, `e9836-keys.env`, `e9836-m2-keys-130k.cp_gates.txt`)
**Verdict:** reached (exit 0), event epoch 130000, **0 of 10 checks failed**, `failures: []`, 664.0 s wall.

## 1. Question and round design

E9835 unblocked the 50000 window and left the draw question: co-sim gpe0 = 55 (full-window high-water)
vs AP-only 110–1766 with the same firmware. The E9835 offline analysis of its own receipt showed the
55 draws all inside epochs 35637–41324 and the recipe carrying **no input source** (`machine_opts`
without `ap-keys`), so the UI settled on the shooting screen with only periodic link traffic.

Three sentences (playbook §0): **stuck** — the GPE presentation stops after the boot phase (55 draws,
35637–41324) while the AP↔CP link stays healthy to the end; **moves it** — key input reaching the app
(E9448 path: ap-keys ADC/GPIO levels -> `input.ko` 10 ms scan -> InfraInput -> `App::input_infra_callback`
-> UI interaction -> GPE draws; AP-only proof nav14-r1 = 1078 draws with exactly this schedule);
**producer** — the host-side hardware input schedule, the only untested input in the co-sim recipe.

Round design: the proven e9835 recipe (rung e9590 resume @ epoch 32900, binary `f142-2c928aee`,
CP_BACKUP 6cB) with ONE behavioural change — `ap-keys=ap-keys-m0.txt` (26 ADC/GPIO events,
40000..128300 guest ms) — and the window extended to `--stop-at-epoch 130000` so the whole schedule
fits. Plus log-only observation (E9211): the E9644 base gate set unchanged + the four E9804
display-chain gates (WAKE_POLL 0x731962, WAKE_PRODUCER 0x73218C, DAEMON_TASK 0x58fd94,
MONITOR_TASK 0xBFC908) as the F31-H25 discriminator.

Resume-compatibility was verified in code before launch: `a6700_ap_keys_load` runs at machine init;
the schedule is a `QEMU_CLOCK_VIRTUAL` timer armed at the first event; `A6700ApKeys` has **no snapshot
registration** (no `a6700_snap_register`, no VMSTATE) and only drives the already-snapshotted ADC/GPIO
device inputs — layout-neutral for rung e9590. The option was declared through the E9579 channel
(`AP_STANDINS` apply + `A6700_REBIND_AP_OPTS` waiver); the load accepted it
(`NOTICE: A6700_REBIND_AP_OPTS: added machine options ['ap-keys=...'] accepted for this load`).
GPIO 17.18 needs no explicit token: the E9619 default-on reset-high covers it in this binary.

Helpers (no project tool covers receipt inspection; DEV_FRICTION F-235, same hour):
`notes/e9836/scripts/e9836_inspect_receipt.py`, `e9836_draw_timeline.py`, `e9836_baseline_detail.py`,
`e9836_dryrun_plan.py`, `e9836_gate_counts.py`, `e9836_stop_context.py`, `e9836_analyze_result.py`.

## 2. Launch identity (all [O])

- Run spec: `pair:e9590` resume, stop 130000, budget 3000 guest s; rebind `3387daa2.. -> 2c928aee..`
  accepted; dropped-opts and dropped-CP-args notices identical to e9835.
- `a6700-keys: ap-keys /mnt/c/.../ap-keys-m0.txt: 26 hardware input events (E9448)` — schedule loaded.
- All 26 events fired at their scheduled guest times, e.g.
  `#1 guest 40.000 s ... 40000 enter press -> ADC unit 0 port 0 level 0x02d epoch=39999`,
  `#3 ... 48000 left press -> ... level 0x164 epoch=47999`, `#26 ... 128300 enter release ... epoch=128299`.
  The ADC levels are the name-table band midpoints ((0x000+0x05B)/2 = 0x02d for enter,
  (0x112+0x1B7)/2 = 0x164 for left) — the mechanism behaves exactly as designed.
- Dry-run first (plan preserved at `notes/e9836/e9836-dryrun-plan.json`): the harness refuses to reuse
  a harness directory (`a6700_link_harness.py:542`), so the dry-run directory was removed before the
  real launch; the `.runspec.json` is reused by identical content (F-235).

## 3. Findings

### 3.1 The UI responds and navigates [O]

uart (`ap/uart0.log`, 935 bytes): `open screen: scr0039_boot -> rep_boot`, `rep_boot -> rep_shooting`,
`rep_boot -> dlg_etc019`, `rep_shooting -> scr0132_0001`, and NEW versus e9835:
**`open screen: scr0132_0001 -> scr7036_0009`** — the drive-mode menu, opened by LEFT@48000, exactly
the nav14-r1 behaviour. The F31-H25 premise "the co-sim AP UI stack is idle at the / # prompt" is
therefore **corrected**: with an input schedule the co-sim UI is active and navigates. No ENTER event
produced a uart line (the NTSC-notice dismissal is not logged as a screen transition; the AP-only
nav14 semantics apply [I]).

### 3.2 The presentation stops at 41349 regardless of input [O]

- 52 `a6700-gpe0: CMF doorbell <- 0x1` draws, ALL within epochs **35637 -> 41349** (buckets: 30 in the
  30k decade, 22 in the 40k decade). The menu open at 47999 and every later key event produced
  **zero** doorbells. Draw start epoch identical to e9835 (35637 — deterministic boot); e9835 had 55
  draws to 41324 without keys; the 3-draw delta with ENTER@40000 matches the NTSC-notice dismissal [I].
- **Not LDEC:** 34 atlas jobs, every one `done` with sha256, the last at t = 52.58 s — during the menu
  navigation. The E9441 PL330 DMAEND lockup does not occur in co-sim (without pl330-dmaend-flush).
  Menu content decodes; it is simply never presented.
- **Not osdTrans:** zero `osdTrans`/`0x2001`/`0x6003` lines in AP run.out and CP stderr.log — the
  E9449 bounded-reply stall mechanism is not in play.
- **Not the link:** doorbells 1562+ at epoch 92351, periodic AP requests (0x92a208fc len 0x60 every
  ~5–6 epochs, 0x9088076b len 0x1e8) served to the end, bridge parity, 0 refusals, 0 link ERROR lines.

### 3.3 The H25 discriminator: the display-service executor never starts [O]

Gate counts from `cp/pc_gates.log.gz` (the harness gzips the gate log at exit):

| gate | address | HIT |
|---|---|---|
| E9804_WAKE_POLL (Display_Update_Req_Poll) | 0x731962 | **0** |
| E9804_WAKE_PRODUCER (Display_Info_Msg_Send) | 0x73218C | **0** |
| E9804_DAEMON_TASK (Board_Daemon_Task) | 0x58fd94 | **0** |
| E9804_MONITOR_TASK (Board_Monitor_Task, periodic) | 0xBFC908 | **0** |
| E9644 base set (context) | — | FWD/WALK 14557, OUTV/PRED/T2/ZERO/W0STORE 5820 each, STUB0 2910, SYSV 2910, ALLOC0/PULL 1068, control 4 |

The executor-liveness reading is the point: a **periodic** task with zero entries never started. The
CP display-service chain is dormant CP-side too — and with the UI actively navigating, nothing posts
to 0x902804B7 either. E9804's conclusion "the dormancy is AP-side inactivity, not a broken link" is
**superseded** (in-place addendum in the 9804 record): the link was healthy then as now, but the
dormancy has a second, CP-side half — the executor tasks never run, so even a post would find no
consumer. E9805's "keys drive navigation, no wake" is confirmed in co-sim with an active UI.

### 3.4 The content presentation path is config-gated [O]

The SPC/CME draw execution — `cslSetCmSprite` (64-byte sprite slots, 0xDECAFACE), `cslMakeSPCRegSetSprite`
(0xB000 | (n-1)), `cslMakeFillRect` (0x9000 | flags), `cslMakeSimpleSprite` (0x1000 | flags), the CME
start `PE[0xB00] <- 1`, the E9445 decoded blend fills — is modelled **only** under the `gpe-draw-spc`
probe (E9444, opt-in; E9605 owner decision: probes keep their off defaults). The co-sim recipe never
carried it; every AP-only content-draw ladder (g22+ -> zs11-r1 110, zs12-r1 110, nav14-r1 1078,
menu3-r1 1766) ran with `gpe-draw-spc=on`. Without it the model never evaluates SPC commands (zero
"SPC command refused" lines because zero evaluations) and CME never starts. The 52 boot-phase draws
ring the CMF doorbell, a path that does not need the probe.

### 3.5 Window stability [O]

The full 130000-epoch window completes with the key schedule on: verdict reached, 0/10 checks,
`failures: []`, all bridge/link checks ok. The key schedule costs nothing and the recipe is robust —
`e9836-keys.env` joins `e9835-f142.env` as a documented working recipe.

## 4. What stays open

1. **The decisive draw experiment (E9837):** same recipe + `gpe-draw-spc=on` (one token, same waiver
   channel) -> do the draws track the key events? If yes, the presentation gap is the SPC config gate
   and the model decision (default-on hardware model vs probe-only lookahead) follows from the
   E9444/E9445 decode. If no, the AP trace this receipt finally carries (`ap/trace`: cov.bin 12.7M,
   edges.bin, irq.bin, dumps/ — the H25 prescout note "no stored run carries an AP trace" is outdated)
   answers what the frame loop waits for after 41349.
2. **Who starts the display-service executor:** the task-creation chain behind 0x58fd94/0xBFC908
   (playbook §1: refs who/tree on the entries, the task-create callers, the condition that starts
   them in co-sim). This is the H25 successor question — the row stays open until it is answered.
3. F31-H28 (vcom peer) unchanged: owner decision still pending.

## 5. Repeatability

```
bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9836-keys.env \
     m2-keys-130k 3000 --load-pair e9590 --stop-at-epoch 130000
```
from the repository root in WSL (`/home/simon/venvs/bionz-x/bin/python`). The env file, the gate file
and the key schedule are pinned paths; the run name is used once (the harness refuses to reuse a
harness directory; delete the dry-run directory first, F-235). Determinism within this receipt: one
observation (the 130k window with keys); the e9835/e9836 draw-start agreement (35637) is the
determinism evidence for the boot phase.
---

**Addendum (E9839, claim C9445, 2026-12-11):** the "executor never starts" reading of section 3.3
(and of the title) is corrected by the static discriminator this record's successor question named.
The ledger (cp.toml:2182/2188/2192, E9789/E9790) already carried the resolving observation: run
e9789-c1 shows Board_Daemon_Task "executed once, one cycle (boot info message -> service #0 panel
update), then blocked again" — the task is a boot-cycle-then-block loop (`osal_rcv_msg_tmo
0x559334(0x902804B6, buf, -1)` INSIDE the function), so the entry gate at 0x58FD94 can hit only at
task creation, and HIT=0 in a resume window (rung e9590 @32900; boot before the rung) is the
expected signature of a LIVING blocked task, not of a never-started one. Board_Monitor_Task is not
periodic either: E9790 corrected it to "service #1 of the daemon state machine" (vtable 0xE82790
slot 1, dispatched on a wake message while state word 0x19D7244 == 1). The wake never arrives
because the sole producer 0x73218C has only two non-boot callers, both blocked by existing rows
(0x730BBA = the dead vcom receiver, H28; 0x731F68 = the id-1 wake needing the SIO request 0x740017
completion that times out, H31/E9821). Details: the E9839 evidence record and notes/e9839/notes.md
section 2.2. The dormancy FACTS of this record stand (all four gates HIT=0; no post to 0x902804B7);
only the "never started"/"periodic" interpretation is superseded.
