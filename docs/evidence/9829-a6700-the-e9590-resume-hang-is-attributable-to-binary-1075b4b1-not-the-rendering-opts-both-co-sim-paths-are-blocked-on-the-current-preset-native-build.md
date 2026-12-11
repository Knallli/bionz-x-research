# E9829 - The e9590 resume hang is attributable to binary `1075b4b1`, not the rendering opts; on the current preset-native build both co-sim paths to the UI are blocked (cold: media stall, resume: binary hang)

Date: 2026-12-11. Round E9829 (continues the E9827 probe series; resolves its §13 `[U]` confounder; claim **C9435**).
Tools: one `tools.research.a6700_gate_run` resume run (`gate-e9829-resume-draw`, `--rung e9590 --cp-backup
6cB --epoch 50000`, no `--ap-opt`, exit 0), receipt reads under `~/a6700-runs` and `~/a6700-xfs/runs`
(uart0.log, runctl.jsonl, gate.json). No camera, USB, SD, or host `/dev/mem` access.

## Question

E9827 §13 left `[U]`: the probe gate-e9827-draw-c2 resumed the e9590 rung WITH the rendering opts
(`gpe-draw-spc`, `pl330-dmaend-flush`) on binary `1075b4b1` and the AP hung ~1 epoch after resume, while
e9644-m2 (resume, NO opts, binary `acf6d1a6`) reached `rep_shooting`. The probe ran `1075b4b1` and
e9644-m2 ran `acf6d1a6`, so the hang was "likely but not proven attributable to the rendering opts
alone." The disambiguation: resume e9590 on `1075b4b1` WITHOUT the rendering opts. If the AP executes,
the opts were the cause; if it hangs identically, the binary is the cause.

## Observations [O]

1. **Run gate-e9829-resume-draw** (`--preset e9590-head --rung e9590 --cp-backup 6cB --epoch 50000`, no
   `--ap-opt`; job-1797019700264, exit 0). Rung load ACCEPTED via layout-compare (binary
   `1075b4b1986546e4...`, verified by `db91caf7ecb0fbf5`; rung binary `3387daa2...`); no rebind, no
   rendering opts (`rebind.added_ap_opts = []`). The epoch ran 32900 -> 50000 in 98.9 s (healthy
   5.78 ms/epoch, lockstep skew 0).
2. **The AP never executed**: ap/uart0.log = **0 bytes at BOTH** `~/a6700-runs/gate-e9829-resume-draw/ap/`
   and `~/a6700-xfs/runs/gate-e9829-resume-draw/ap/`; `device_prefixes` = `{}` (empty - no `a6700-gpe0`,
   no device events at all); runctl.jsonl last AP entries are `link-rx` at guest_ns 32901000000 and
   `link-tx` at guest_ns 32901314536 (pc `0xffffff8008321f04`, kernel VA) = **+1.3 ms then silence**; the
   CP side advanced the epoch alone to 50000. (ap_icount 24.8 G is the icount-mode budget allocation, not
   AP execution - the cold run shows the same value at epoch 50000.)
3. This receipt is **identical to the probe** gate-e9827-draw-c2 (E9827 §13: uart 0 bytes, runctl +1.3 ms
   then silence, no `a6700-gpe0`) - except the probe ran WITH the rendering opts and this run ran WITHOUT
   them.
4. **Contrast receipts** (from E9827 §13/§14 and NEXT_SESSION): e9644-m2 (e9590 resume, NO opts, binary
   `acf6d1a6`) reached `rep_shooting` with `a6700-gpe0: 30`.

## Inference [I]

1. **The resume hang is attributable to binary `1075b4b1` (mb-03e91ef, the e9590-head preset-native
   build), NOT the rendering opts.** The three receipts pin it: `1075b4b1` + opts hangs (probe);
   `1075b4b1` + no opts hangs identically (this run); `acf6d1a6` + no opts works (e9644-m2). The
   rendering-opts hypothesis for the resume hang is refuted; E9827 §13's "[I] the evidence points at the
   rendering opts breaking the co-sim (real-CP) AP boot" is corrected in place - the current binary's
   snapshot-resume path is broken (the AP stalls ~1.3 ms after resume while the CP advances alone).
2. **On the current binary both co-sim paths to the UI are blocked**: cold boot stalls at media detection
   (E9828 §15: 4 `udtr_get_media_path` retries then a silent stall, no `rep_shooting` by epoch 50000) and
   resume hangs (this run). The only resume that reaches the UI is the e9644 binary `acf6d1a6`, and even
   there the draw count is boot-level only (`a6700-gpe0: 30`, no content draws - FINDINGS (c) M9 "Not
   reached with real CP replies"). No co-sim configuration currently produces content draws; the draw gap
   has two distinct faces (cold: the media-detection link exchange; resume on the working binary: the
   GPE/scan-out content-draw gap).

## Unknowns [U]

- Why binary `1075b4b1`'s snapshot-resume stalls the AP ~1.3 ms after resume (a regression in the current
  binary versus `acf6d1a6`, or a rung/binary incompatibility the layout-compare does not catch).
- Why the working resume path (`acf6d1a6`, e9644-m2) yields only ~30 GPE events and no content draws.

## Related next

Two candidate threads, neither a re-run of this one (the `1075b4b1` resume hang is deterministic):
(a) the content-draw gap on the WORKING resume path - rebind to `acf6d1a6` (e9644), resume e9590, and
investigate why `rep_shooting` yields only ~30 GPE events and no content draws (the nearest face to an
actual draw count); (b) the cold media-detection link exchange (E9828 §15 next step). F31 open rows
(H7/H25/H28/H31) are unchanged by this finding; it resolves an E9827 `[U]`, not a frontier row.

---

**Addendum (E9830, 2026-12-11).** The `acf6d1a6`+rendering-opts cell of the evidence table above is now
filled. Run `gate-e9830-resume-e9644-opts` (e9644-m2's exact rebind config plus
`gpe-draw-spc=on,pl330-dmaend-flush=on`, `--epoch 40000`) shows the rendering opts **break AP guest
execution on resume on `acf6d1a6`**: `ap/uart0.log` 0 bytes, 0 `a6700-gpe0` doorbells, no `rep_shooting`
- where resume without the opts works (e9644-m2: uart 892 bytes, GPE 30, `rep_shooting`). So "not the
rendering opts" holds for the `1075b4b1` binary hang specifically (it hangs with or without the opts),
but the rendering opts are **independently harmful to resume on any binary**, and the "co-sim +
rendering opts -> content draws" hypothesis (E9827 s13/s14) is refuted. See evidence 9830 and
notes/e9821 s17.

## Addendum (E9831, in-place correction - observations stand, attribution refuted)

E9831 (evidence 9831, claim C9437) refutes the attribution in this record's title and body: the
resume silence is a launch-configuration confound, not binary-specific. `gate-e9831-resume-e9644-long`
(`acf6d1a6`, no opts) and `gate-e9832-resume-e9644-barrier` (+ barrier) are silent at the identical
point (`dma_start`, pc 0xffffff8008321f04, vcpu 2, guest_ns 32901314536) as the `1075b4b1` runs, while
`e9833-m2-repro` (env-file path with the plugin set, same rung/binary/backup) executes the AP today
with byte-identical uart to e9644-m2. The "attributable to binary 1075b4b1, not the rendering opts"
conclusion is withdrawn; the observation facts (0-byte uart, runctl +1.3 ms, e9644-m2 contrast)
stand. The working resume path is the env-file recipe; gate_run resume runs are unusable for
AP-execution questions until the plugin/spec-path discriminator is isolated.
