# E9832 - the co-sim resume GPE draws are window-limited (30 -> 55 by epoch 46306) and the extended window blocks at boundary 46307 on the SAME 3880-byte stuck outbound frame as the cold media-detection crash

Date: 2026-12-11. Round E9832 (continues the E9831 working-resume recipe). Tools: one env-path
co-sim run (`e9833-m2-long50k`), receipts under `/home/simon/a6700-runs`. No camera/USB/SD/host
`/dev/mem` access; no emulator code changed.

## Question

E9831 established the working resume recipe (env-file path + plugin set + `CP_BACKUP=<6cB>`). The
documented open question ([U], E9829/E9830) was whether the co-sim resume `a6700-gpe0` draws (30 at
epoch 40000 in e9644-m2/repro) are **window-limited** (accumulate with a longer window) or
**activity-limited** (stay ~30). This round runs the 50000-window draw test on the proven recipe.

## Observations [O]

1. `e9833-m2-long50k` = `e9833-repro.env` with the run-name references rewritten (trace out= paths,
   CP_GATES); the ONE change vs the E9831 repro is `--stop-at-epoch 50000` (was 40000). Launch:
   `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9833-long50k.env
   m2-long50k 3000 --load-pair e9590 --stop-at-epoch 50000` (bg job-1797023381584). No run artifacts
   pre-created (the E9831 s18.2 friction (1) avoided).
2. Result: **verdict error (exit 2) from the harness at boundary 46307, epochs 46306** - but the AP
   guest EXECUTED from 32900 to 46306 (not silent like the gate_run resume runs).
3. **The draw answer:** `a6700-gpe0: 55` in device_prefixes at the crash point (cp 58, cp-link 1407,
   gpe0 55, gpio18 24, ldec 87, pcie-ep 1, pcie-phy 3, pciedma 776, pull 803, serve-pull 1146). The
   GPE draws accumulated **30 -> 55 (+25) between epoch 40000 and 46306**. The co-sim resume draws
   are WINDOW-LIMITED, not activity-limited. The co-sim resume draw count moved past the e9644-m2
   baseline (30).
4. uart0.log = 892 bytes (saturated, same size as the repro/e9644-m2): the UI settled by ~epoch
   35000 - the tail shows `BSA_trace 1/2/3 @ 01/01 00h:00m:35s ... BTM_SetTraceLevel` and a
   `Login Failures` table; no uart output after ~35 s guest time. runctl last AP entry `link-tx @
   guest_ns 41163607238, vcpu 2, pc 0xffffff80082f6778` (inside `gpio_set_data_bit`).
5. **Crash signature:** `timebase: boundary 46307: link delivery not acknowledged after 1000 polls:
   ['ap has 3880 outbound link bytes queued in the machine', 'ap sent 3796 frames, bridge read
   3795']`. This is the IDENTICAL 3880-byte stuck outbound frame as the cold media-detection crash
   (E9828/C9434: boundary 29024, "3880 outbound link bytes queued", ap sent 1007 (noopt) / 1237
   (noopt2), bridge read 1006/1236; deterministic 2/2).

## Inference [I]

- The 3880-byte AP->CP outbound link frame is a RECURRING message the bridge/CP never acks in this
  config (6cB + acf6d1a6); it blocks BOTH co-sim paths - cold at ~29024 (media detection) and resume
  at ~46307 (UI settled, ~11 s guest time after the last uart output). This connects the two "faces"
  of the draw gap (E9829: cold media-detection link exchange vs resume GPE/scan-out gap) to a SINGLE
  root-cause candidate.
- The full window to 50000 is blocked by the 46307 crash. Extrapolating the +25/6306-epoch rate
  would put ~70 at 50000, but that is inference - the observed high-water is 55 at 46306.

## Assumptions, failures, limits

- [U] What the 3880-byte frame is (media/card query? board-state notification? periodic poll?), and
  why the CP never acks it (is the CP media/link reply peer alive in this config? connects to
  F31-H28 vcom-peer-dead). This run was launched WITHOUT `--trace cp`, so no offline CP link trace
  exists for this receipt.
- [U] Whether the 46307 crash is deterministic on resume (single observation; the cold 29024 crash
  was 2/2 deterministic - E9828). Not re-run for confirmation (playbook s5).
- No emulator code added; M9 "content draws with real CP replies" is still Not reached (the gpe0
  doorbells are boot/UI-level draws; the co-sim high-water is 55 vs AP-only 110-1766).

## Next boundary

1. Identify the 3880-byte AP->CP outbound frame: gate the AP-side link send around the stall epoch,
   or relaunch the repro window WITH `--trace cp` for an offline link query, or diff the cold-29024
   frame's payload/origin.
2. Determine CP-side ack liveness: is the CP media/link reply peer alive under 6cB + acf6d1a6
   (connects to the F31-H28 owner decision)?
3. The plugin isolation (`m2-noplugin`, E9831 s18.2 next-run (2)) stays pending as the mechanism
   question for the resume silence.

## Repeatability

- Run: `~/a6700-runs/e9833-m2-long50k{,.out,/harness.json,/ap/summary.txt,/ap/uart0.log,/ap/runctl.jsonl}`;
  env `/home/simon/a6700-runs/e9833-long50k.env`; gate file `e9833-m2-long50k.cp_gates.txt`; launch
  command above (WSL repo root).
- Static cross-reference: the E9828/C9434 cold-29024 crash text ("3880 outbound link bytes", ap sent
  1007/1237, bridge read 1006/1236) - the byte count matches this run's 3880.
