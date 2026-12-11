# E9804 — the F31-H24 wake probe ran: the poke anchor is unreachable and the whole display-service chain is dormant end to end (receiver poll 0x731962, wake producer 0x73218C, Board_Daemon_Task 0x58FD94, Board_Monitor_Task 0xBFC908 all hits=0 over 36004->60000; control gate 4314 hits)

Record: E9804 (2026-12-12). Round E9804 of the a6700 frontier chain, row F31-H24
(`docs/a6700-cp/frontier/F31.toml`). Basis: the 2026-12-11 playbook redirect
(`docs/a6700-cp/SOLVER_PLAYBOOK.md` section 2c) and the owner decision of 2026-12-11 recorded in
`docs/A6700_SESSION_SETUP.md` and NEXT_SESSION ("Current frame-path blocker"): the agent runs a
fenced simulator probe itself; a probe never touches the real camera.

A6700-PROBE-RUN: [A] probe diagnostic. The run forced guest state with the probe_poke plugin; it
shows only whether the forcing is sufficient and what blocks next. It is not a hardware model, not
a fidelity result and not evidence of firmware behaviour.

## 1. Inputs and identities

- Rung: `e9772c-e36004` (store `~/a6700-store/cosim`, WSL Debian), preset `e9772-head`, binary
  `bins/lensdet-1521a1ee/qemu-system-aarch64` sha256 `1521a1ee59a08f22aac378ebdd17d2f5bd295c8f37b6f06cba84a1b57e0ccb74`;
  rung load decision ACCEPTED via exact-binary (the binary is the one that saved the rung).
- Gate file `artifacts/a6700-boot/gates/e9804_probe_gates.txt`: anchor `E9804_WAKE_POLL abs 0x731962
  max=5` plus the F31-H23 chain gates `0x73218C` (wake producer), `0x58FD94` (Board_Daemon_Task),
  `0xBFC908` (Board_Monitor_Task), all log-only.
- Poke file `artifacts/a6700-boot/gates/e9804_wake_pokes.txt`: one poke
  `side=cp at=E9804_WAKE_POLL hit=1 mem=0x1A17846:2=0101` — the two gate bytes
  `Display_Update_Req_Poll 0x731962` stores on a successful receive from `0x902804B7`
  (`strb #1` at `0x731998`/`0x7319A2`, typed-decoded E9804), forced once at the first poll entry.
- Command (WSL, repo root `/mnt/c/Users/rahns/Dev/AlphaPrism/prism-research`):
  `python3 -m tools.research.a6700_gate_run --preset e9772-head --rung e9772c-e36004
  --gates-cp artifacts/a6700-boot/gates/e9804_probe_gates.txt
  --probe-poke artifacts/a6700-boot/gates/e9804_wake_pokes.txt --name probe-f31h24-wake`
- Run dir `/home/simon/a6700-runs/gate-probe-f31h24-wake` with the `.PROBE` receipts beside it;
  probe fences enforced in code (name `probe-*`, no saves, plugin only via `--probe-poke`).
- Window: rung epoch 36004 -> 60000; `total_icount=7676479576`.

## 2. Observations

[O] Gate summary (`cp/pc_gates.log` GATE lines):

| gate | abs VA | hits |
|---|---|---|
| E9804_WAKE_POLL | `0x731962` | 0 |
| E9804_WAKE_PRODUCER | `0x73218C` | 0 |
| E9804_DAEMON_TASK | `0x58FD94` | 0 |
| E9804_MONITOR_TASK | `0xBFC908` | 0 |
| ctl_cp_sys_ev_notify (control) | `0x1E396C` | 4314 |

[O] Poke log (`gate-probe-f31h24-wake.cp.pokes.log`): `PROBE run=gate-probe-f31h24-wake pokes=1`
and `POKEEXIT applied=0 pokes=1 total_icount=7676479576` — the poke never fired because its
anchor gate never hit.

[O] AP side: no AP gates configured; `stall_verdict: running`; cp-link counters at epoch 60000
(pulses 592, raises 2279, bell_in/out 6403/6403, `bell_out_dropped 0`) — the AP<->CP transport is
healthy. Verdict `peer-stop` at 265.1 s wall = the harness QMP shutdown at the window end (normal
for a gated run, not a crash).

[O] Static context folded into this round (one compact note, not a new boundary record — the
playbook forbids a further static sender record for `0x902804B7`): the whole `0x902804B6/B7` pair
is CP-side (`a6700_binsearch consts` over `cpapp-b.bin` and 9 sibling CP images, plus a tree-wide
`qid` scan of `artifacts/a6700-boot/analysis/usr_full` and byte scans of `av-cam.bin`,
`vmlinux.bin` and all 11 `cp-fw/` images): B7 is built exactly once — by the receiver itself at
`0x731968` — and B6 twice, by `0x7321B2` inside `Display_Info_Msg_Send 0x73218C` and `0x58FDF2`
inside `Board_Daemon_Task 0x58FD94`. No AP image builds either qid as data or movw/movt. The wake
producer decode: gate `[0x1A17847]==1` -> alloc 0x100 B on B6 (`osal` alloc `0x559190`) -> header
bytes `{+8: 0x1E, +9: 2}` -> post to B6. This is the message-format anchor for a future
`standin-*` delivery (playbook section 2c item 4).

## 3. Inference

[I] The display-service chain is DORMANT in co-sim, not merely un-woken: the receiver poll
`0x731962` is not on any periodic schedule and never executes without an AP-side trigger; the
daemon is blocked in `osal_rcv_msg_tmo(0x902804B6, -1)` and nothing posts to B6; the producer
`0x73218C` and its callers (`0x730BBA`/`0x731F68` display paths) are equally dormant. Forcing the
gate bytes at the poll anchor is UNREACHABLE — the anchor PC itself never runs. A gate-byte poke
anchored anywhere else could not wake the daemon either: the daemon waits for a MESSAGE on B6, and
only the dormant producer posts one.

[I] Playbook section 2c status: item 1 RUN and recorded (anchor unreachable; chain dormant end to
end). Item 2 (device producer) does not apply. Item 3 APPLIES: the producer is AP software idle in
co-sim — the row "what does the co-sim AP UI stack wait for" is opened and worked next (NEXT_SESSION
step 2). Item 4 (opt-in `standin-*` with the format decoded above) stays the fallback.

## 4. Assumptions, failures, limits

- The probe is a lead only; nothing here is a model, a rung, or evidence of firmware behaviour.
- No value was forced; the negative gate result is recorded as an observation of the co-sim boot,
  not as proof about real hardware.
- Prescout fact for the next step: no stored run carries an AP trace (`ap/trace`, `ap/cov.bin`
  empty across `~/a6700-runs`), so the AP-side comparison needs a new gated run with AP coverage
  recording or the AP-only run that draws (E9444/E9445 lineage).
- Run log kept at `artifacts/a6700-boot/analysis/notes/e9804/probe-run.log`; working notes
  `artifacts/a6700-boot/analysis/notes/e9804/notes.md` (§1-§7).

## 5. Repeatability

The command above is exact and deterministic from the pinned rung and binary; the gate and poke
files are committed paths. Re-running reproduces the window 36004->60000 and the five GATE lines.
## 6. Addendum (E9836, 2026-12-11): the AP-side-inactivity attribution is superseded - the executor is dormant CP-side too, and an ACTIVE UI still never posts

E9836 (run `e9836-m2-keys-130k`, claim C9441, evidence 9836) re-ran this discriminator with the
premise corrected: the co-sim UI is NOT idle. With the E9448 `ap-keys` schedule on the proven f142
recipe (26 events, 40000..128300 guest ms) the UI navigates - uart `open screen: scr0132_0001 ->
scr7036_0009` (drive-mode menu, LEFT@48000), the nav14-r1 behaviour - and the 130000-epoch window
completes (verdict reached, 0/10 checks).

Result over the whole window (gate counts from `cp/pc_gates.log.gz`, E9644 base set healthy):
**WAKE_POLL 0x731962 = 0, WAKE_PRODUCER 0x73218C = 0, DAEMON_TASK 0x58fd94 = 0, and the PERIODIC
MONITOR_TASK 0xBFC908 = 0.** Two readings, both new relative to this record:

1. The periodic monitor task never entered = the display-service EXECUTOR never started. The
   dormancy therefore has a CP-side half that this record's "AP-side inactivity" attribution did
   not capture: even a post would find no consumer. (The WAKE_POLL reading of section 3 - the poll
   is event-driven, not periodic - stands; the executor-liveness measurement is the monitor gate.)
2. The ACTIVE UI never posts to 0x902804B7 either: navigation (menu open, selection keys) produces
   zero display-update deliveries. E9805's "keys drive navigation, no wake" is confirmed in co-sim
   with an active, navigating UI - the no-post half is not a consequence of the idle-UI era.

Also outdated: the section 4 prescout fact "no stored run carries an AP trace" - `e9836-m2-keys-130k`
carries `ap/trace` (cov.bin 12.7M, edges.bin, irq.bin, dumps/) and `cp/trace` (107M).

The successor question (F31-H25 stays open): who STARTS the executor - the task-creation chain
behind 0x58fd94/0xBFC908 (playbook section 1: refs who/tree on the entries and their create
callers) - and which UI state would post to 0x902804B7 if the executor ran. The presentation-side
finding of E9836 (the GPE draws stop at epoch 41349 regardless of input; the SPC/CME content path
is config-gated behind the `gpe-draw-spc` probe, which no co-sim recipe ever carried) is recorded
in evidence 9836 and is a separate thread from this chain.
