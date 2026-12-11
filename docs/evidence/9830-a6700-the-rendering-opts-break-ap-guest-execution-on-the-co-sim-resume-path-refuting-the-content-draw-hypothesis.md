# E9830: the rendering opts break AP guest execution on the co-sim resume path - the "co-sim + rendering opts -> content draws" hypothesis is refuted

**Question.** E9827 s13/s14 hypothesised that the rendering opts (`gpe-draw-spc`, `pl330-dmaend-flush`)
would lift the co-sim draw count to content draws. E9829 corrected the resume-hang attribution to the
binary `1075b4b1` and left E9829 s16 thread (a): on the WORKING resume path (`acf6d1a6`), does adding
the rendering opts lift the GPE draws above the 30 boot-level ones? This round answers with one
single-variable run on the working resume path.

**Run.** `gate-e9830-resume-e9644-opts` - rebind to `acf6d1a6` (`A6700_REBIND_QEMU=3387daa2...` naming the
rung's binary + `QBIN=bins/e9644-acf6d1a6/qemu-system-aarch64`), e9644-m2's exact CP rebind config
(`A6700_REBIND_CP_ARGS=cp-vph-pnl-frame=on`, dropped CP args, dropped link opts) plus
`A6700_REBIND_AP_OPTS=gpe-draw-spc=on,pl330-dmaend-flush=on`; `--preset e9590-head --rung e9590
--cp-backup 6cB --epoch 40000`. Launch validated with `--dry-run` first (rung load ACCEPTED via
declared-in-spec; `added_ap_opts` applied). exit 0, verdict `reached`, epoch 32900..40000 in 40.1 s
(5.64 ms/epoch, skew 0). Receipts: `/home/simon/a6700-runs/gate-e9830-resume-e9644-opts{,.gate.json}`.

## Observations [O]

- [O1] **The AP guest did not execute.** `ap/uart0.log` = **0 bytes** at both run paths
  (`~/a6700-runs/...` and `~/a6700-xfs/runs/...`). The working baseline e9644-m2 produced 892 bytes:
  Linux resume timestamps (`[32.951225]`, matching the resume start epoch) and screen transitions
  `open screen: scr0039_boot -> rep_boot`, `rep_boot -> rep_shooting`, `rep_shooting -> scr0132_0001`.
- [O2] **Zero GPE draws.** `a6700-gpe0` doorbell count = **0** (`ap/run.out`). e9644-m2: `gpe0: CMF
  doorbell` x30.
- [O3] **No UI activity.** No `rep_shooting`, no `open screen:` transition anywhere in the run output.
- [O4] The machine still ran: link/pciedma activity continued to epoch 39349 (`ap/run.out` 37.5 KB vs
  e9644-m2's 304 KB), then `chardev closed; the peer is no longer ready` (the same normal end-of-run as
  e9644-m2). The epoch rate stayed normal throughout (5.64 ms/epoch) - the CP advanced the epoch alone,
  the same signature as the `1075b4b1` resume hang (E9829 s16).
- [O5] **Single variable.** The only difference from e9644-m2 is `A6700_REBIND_AP_OPTS`
  (`gpe-draw-spc=on,pl330-dmaend-flush=on`); the dry-run confirmed the rebind was accepted and the
  opts applied (`added_ap_opts = [gpe-draw-spc=on, pl330-dmaend-flush=on]`).
- [O6] **The full 2x2 (single variable: AP rendering opts).**
  `1075b4b1`+opts -> AP hangs, uart 0 [E9827 probe `gate-e9827-draw-c2`; its `added_ap_opts` are
  confirmed applied in that gate.json]; `1075b4b1`+no-opts -> AP hangs, uart 0 [E9829
  `gate-e9829-resume-draw`]; `acf6d1a6`+opts -> **AP guest does not run** (uart 0, GPE 0, no
  rep_shooting) [this run]; `acf6d1a6`+no-opts -> **AP guest runs** (uart 892, GPE 30, rep_shooting)
  [e9644-m2]. The only configuration whose AP guest executes is `acf6d1a6` + no opts.

## Inference [I]

- [I1] The rendering opts **independently break AP guest execution on resume** - demonstrated on
  `acf6d1a6`, where resume works without them. The opts are not merely irrelevant; they are harmful.
- [I2] The "co-sim + rendering opts -> content draws" hypothesis (E9827 s13/s14) is **refuted**: the
  opts do not enable content draws, they stop the AP before it can draw anything.
- [I3] This refines E9829: "the `1075b4b1` hang is binary-caused" stays true (it hangs with or without
  the opts), but E9829's evidence table lacked the `acf6d1a6`+opts cell. Filling it shows the opts are
  independently harmful to resume on any binary; E9829's "not the rendering opts" holds only for the
  `1075b4b1` binary hang specifically.
- [I4] The co-sim draw gap (30 boot-level vs AP-only 110-1766) is **not closable via rendering opts on
  the resume path**. e9644-m2's uart shows the UI WAS transitioning screens inside the resume window,
  so the gap is not a wholly idle UI but a content-draw scarcity within that window/configuration.

## Unknowns [U]

- [U1] The mechanism by which the opts break resume: `gpe-draw-spc` vs `pl330-dmaend-flush` singly or
  together, and whether the AP guest crashes, stalls, or never starts after resume.
- [U2] Whether the AP-only content-draw runs (nav14-r1 1078, menu3-r1 1766) were cold or resume. This
  finding is scoped strictly to the co-sim resume path and does not contradict them.
- [U3] Whether the 30 GPE draws on the working resume are window-limited (short resume window) or
  activity-limited (no rich navigation inside it).

## Related next

- E9827 s13/s14 (rendering-opts hypothesis - now refuted for the resume path), E9828 s15 (cold
  media-detection stall), E9829 s16 (binary attribution; this round fills its `acf6d1a6`+opts cell).
- Next concrete draw test: extend the working resume (`acf6d1a6`+no-opts) to a longer window
  (`--epoch 50000`) and count `a6700-gpe0` - window-limited (accumulates past 40000) vs activity-
  limited (stays ~30). Alternatives: the cold media-detection link exchange (E9828 s15); the F31-H28
  owner decision (frame path). F31 open rows (H7/H25/H28/H31) are unchanged by this finding.

## Addendum (E9831, in-place correction - the 2x2 collapses; the confound is the launch configuration)

E9831 (evidence 9831, claim C9437) refutes this record's conclusion: the no-opts cell (`e9644-m2`)
differs from the silent gate_run cells by launch configuration (env-file path + plugin set), not only
by the opts. `gate-e9831`/`gate-e9832` (acf6d1a6, no opts) are silent identically to the `1075b4b1`
runs, and `e9833-m2-repro` (env path, plugins, same binary/rung) executes the AP today. The 2x2
table's attribution (binary / opts) collapses; the rendering opts are neither proven nor exonerated
for the resume path, and this record's refutation of "co-sim + rendering opts -> content draws"
loses its support (the gate-e9830 silent cell is configuration-driven). The barrier is exonerated in
both directions (repro works with it off; gate-e9832 was silent with it on). See evidence 9831 and
notes/e9821 s18.2 for the full picture and the corrected next runs.

## Addendum (E9837, 2026-12-11): positive confirmation of the E9831 correction

E9837 (run `e9837-m2-keys-spc-130k`, claim C9442, evidence 9837) ran `gpe-draw-spc=on` on the
corrected env-file recipe (f142-2c928aee, rung e9590 resume, ap-keys schedule, 130000-epoch window;
f142 also has `pl330_dmaend_flush` DEFAULT-ON) with **exit 0, 0 of 10 checks failed, `failures: []`**
and the draw lever moved (1637 doorbells, >=1280 real SPC draws). The rendering options do NOT break
AP guest execution on the resume path; this record's original attribution stays corrected (E9831) and
is now positively confirmed from the working side.
