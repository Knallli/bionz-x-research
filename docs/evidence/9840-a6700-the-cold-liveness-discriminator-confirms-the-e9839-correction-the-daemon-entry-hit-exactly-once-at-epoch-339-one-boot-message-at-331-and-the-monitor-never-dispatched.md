# E9840 — The cold liveness discriminator confirms the E9839 correction on the current lineage: the daemon task entry hits exactly once (epoch 339), one boot message at 331, the monitor never dispatches, and no UI wake request is ever posted

**Date:** 2026-12-11 · **Round:** E9840 · **Claim:** C9446 · **Frontier:** F31-H25 mechanism correction confirmed [O]; the row stays open on its original question (the IPC/UI sender)
**Receipt:** `/home/simon/a6700-runs/gate-e9840-cold-daemon/` (+ `.out`, `.runspec.json`, `.gate.json`, `.cp_gates.txt`, `harness.log`, `ap/`, `cp/`, `cp-runner.out`, `timebase-samples.jsonl`)
**Verdict:** reached (exit 0), `--cold`, `--stop-at-epoch 42000`, **0 of 12 checks failed**, 42000 epochs in 305.2 s (7.27 ms/epoch).

## 1. Question and round design

E9839 corrected the F31-H25 reading from "the display-service executor never starts" to
"starts at boot, runs one cycle, then blocks in `osal_rcv_msg_tmo 0x559334(0x902804B6, buf,
-1)`" — but the liveness claim for the CURRENT lineage (f142-2c928aee + CP Backup 6cB +
`cp-vph-pnl-frame=on`) was [I] (same firmware + boot completed + static task table + the
e9789-c1 precedent). The entry gate at `0x58FD94` can only hit at task creation, and task
creation precedes rung e9590 (@32900), so only a COLD run can observe it. This round ran
exactly the documented discriminator (NEXT_SESSION E9839 entry): a cold gate run with the
E9804 four-gate file on the current lineage, E9821 precedent `gate-e9821-sio-cold`
(cold, 42000 epochs, exit 0). Stuck: the [I] liveness claim. Moves it: one receipt-backed
hit table. Producer: `tools.research.a6700_gate_run` (preset e9590-head, `--qbin` f142,
`--cold`, E9804 gates) + `--summarize` — no ad-hoc tooling.

Lineage decision (documented in notes/e9840 §0.1): the daemon address `0x58FD94` and the
task table `0xE9049C` are firmware identities of the 6cB family; the E9821 cold ran the
sibling lineage (lensdet-1521a1ee + `6cB-ms-lg` + three era opts). Running the CURRENT
lineage makes the correction [O] for the lineage the milestone rows cite. Risk accepted:
cold f142 was untested [U]; the known cold crash mechanisms (29024 media detection, 46307
stuck frame, E9828/E9832) were pre-F-142 txq/stuck-frame issues fixed in this binary.

## 2. Launch identity (all [O])

- Command (WSL, repo root, `MSYS_NO_PATHCONV=1`): `~/venvs/bionz-x/bin/python -m
  tools.research.a6700_gate_run --preset e9590-head --qbin
  /home/simon/qemu-a6700-build/bins/f142-2c928aee/qemu-system-aarch64 --cp-backup
  <6cB: artifacts/a6700-boot/analysis/caminit-overlay/Backup-…-ld-6cB.bin, sha256
  a8736fb2bf47d847371db95742e47d877b78179a9e01583374e71eb92d301056> --cp-opt
  cp-vph-pnl-frame=on --gates-cp <notes/e9840/e9840-cold-daemon.cp_gates.txt> --cold
  'boot-time task creation precedes rung e9590: …' --epoch 42000 --name
  e9840-cold-daemon` (dry-run first, EXIT=0, no leftovers; F-235 clean).
- Env: `A6700_EMMC=/home/simon/a6700-inputs/emmc-full.img`, `A6700_PAIR_ROOT=
  /home/simon/a6700-store/cosim`, `A6700_RUNS=/home/simon/a6700-runs`, `A6700_PY=
  /home/simon/venvs/bionz-x/bin/python`, `A6700_GATE_PLUGIN=…/mb-03e91ef/
  libpc_gate_trace.so` (pin 942dc397…, the plugin the e9839 cosim proved with f142),
  `IDT_PRELOAD=…/idt-cam-preload-9315/idt_cam.bin` (DEPRECATED-notice: still read into
  the run spec for one release).
- Gate file: the E9804 four (WAKE_POLL `abs 731962`, WAKE_PRODUCER `abs 73218C`,
  DAEMON_TASK `abs 58fd94`, MONITOR_TASK `abs bfc908`, observation maxima) + auto control
  `ctl_cp_sys_ev_notify abs 1e396c` (F-041); gates sha256 `5d9da07f28767051…`.
- AP: bare cold boot, no stand-ins, no trace plugin (E9821 cold precedent: empty ap_more).
- Dry-run notices: F-090 qbin override (expected), control added, cold start without rung,
  `rebind.qemu_sha256 = None` (no rung rebind on cold).

## 3. Result (claim C9446)

`gate_run --summarize` final gate table:

| gate | hits | ~first ep | ~last ep |
|---|---|---|---|
| E9804_WAKE_PRODUCER (0x73218C) | 1 | 331 | 331 |
| E9804_DAEMON_TASK (0x58fd94) | **1** | **339** | 339 |
| ctl_cp_sys_ev_notify (control) | 2498 | 343 | 41992 |
| E9804_WAKE_POLL (0x731962) | 0 | - | - |
| E9804_MONITOR_TASK (0xbfc908) | 0 | - | - |

Reading:

1. **[O] DAEMON_TASK hit=1 over 42000 epochs = the task function was entered exactly
   once**: created at boot (epoch 339), ran one cycle, then blocked forever. The E9839
   correction "starts at boot, one cycle, blocks" is confirmed on the current lineage —
   the [I] is now [O]. An entry-gate hit count of exactly 1 is also the direct refutation
   of any "periodic executor" reading (a periodic task re-enters).
2. **[O] WAKE_PRODUCER hit=1 @331, eight epochs BEFORE the daemon entry**: the boot init
   posts the single boot info message to 0x902804B6 before the daemon's first entry; the
   daemon consumes it in its one cycle. Sequence matches the e9789-c1 ledger [O]
   ("executed once, one cycle (boot info message -> service #0 panel update), then
   blocked again"; producer "executed once (the boot message)") exactly.
3. **[O] MONITOR_TASK zero**: the monitor service (vtable 0xE82790 slot 1, "service #1
   of the daemon state machine", E9790 ledger) never dispatched after the single boot
   message — e9789-c1: "never executed - no wake arrived after the single boot message".
   F-005 caveat recorded: 0xBFC908 is a vtable slot pointer (possibly the odd Thumb
   form); the same address is zero in ALL resume runs (E9836–E9839) and the E9839 static
   independently shows dispatch requires a wake that never arrives, so the zero is
   consistent, but the address-form check was not re-run this round.
4. **[O] WAKE_POLL zero**: the UI never posted a wake request (0x902804B7 receive side)
   in the bare cold boot. The H25 ORIGINAL question — who posts to 0x902804B7 from the
   IPC/UI layer — stays open (E9791 boundary: "no static sender exists"; candidates
   sub-micro ObjPower class [not wired in this stack] / runtime-config qid [U]).
5. **[O] Control 2498 hits (343..41992)**: the gate machinery is alive across the whole
   window (F-041 satisfied); the zeros above are real observations, not plugin failure.
6. **[O] Cold f142 boot viability**: exit 0, 0/12 checks, normal bridge traffic through
   epoch 24346+ (READ_REQ/WRITE/DOORBELL), no 29024/46307-class crash — the [U] "cold
   f142 untested" is resolved; the pre-F-142 cold crash mechanisms stay fixed.

Assumptions and failures: none observed. The run is bounded (42000 epochs, 305.2 s), the
cold reason is recorded in the harness receipt, and no probe tokens were used (the E9804
gates are log-only observation maxima per E9211, not stand-ins).

## 4. Row decisions and record corrections

- **F31-H25**: stays **open** on its original question (the IPC/UI sender to 0x902804B7);
  the MECHANISM correction (boot-cycle-then-block; wake blocked upstream by H28+H31) is
  now receipt-backed [O] on the current lineage. `evidence_for` += E9840; owner_note and
  discriminator updated (E9840 done).
- **E9839 record** (9839-…): in-place addendum — its [I] liveness claim is confirmed [O]
  by this run (claim C9446); no rewrite.
- **F31-H28 / F31-H31**: unchanged — the wake producers (vcom receiver 0x730BBA, id-1
  wake 0x731F68 / SIO request 0x740017 timeout) remain the upstream blockers, exactly as
  the E9839 static predicted. No new blocker exists between H25 and H28/H31.
- No new ledger names (every gate address is E9804-ledgered; all callees ledger-named).

## 5. Repeatability

Receipts: `/home/simon/a6700-runs/gate-e9840-cold-daemon/` + `.runspec.json` + `.gate.json`
+ `.cp_gates.txt` (gates sha256 5d9da07f…) + `.out` + `harness.log` (bridge trace).
Reproduce: the exact command in §2 from the repo root in WSL with the env list in §2; the
dry-run plan is `notes/e9840/` (notes.md §0/§0.1/§1 + the gate file). Gate table via
`gate_run --summarize /home/simon/a6700-runs/gate-e9840-cold-daemon`. Notes:
`notes/e9840/notes.md` (§2.1 result). Next boundary: the H25 original question (IPC/UI
sender) or the H31 §2d model question (indirect-materialization search for the SIO init
caller, the E9839 task-table pattern) — both documented in NEXT_SESSION.