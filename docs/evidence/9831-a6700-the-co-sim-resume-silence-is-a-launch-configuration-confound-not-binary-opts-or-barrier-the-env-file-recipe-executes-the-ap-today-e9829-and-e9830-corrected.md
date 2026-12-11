# E9831 - the co-sim resume silence is a launch-configuration confound, not binary, opts or barrier: all four gate_run resume runs stop identically inside `dma_start`, while the env-file recipe executes the AP on the same day; E9829 and E9830 are corrected

Date: 2026-12-11. Round E9831 (continues E9827 s13/s14, E9828 s15, E9829, E9830 s17). Tools:
three gate runs (`gate-e9831-resume-e9644-long`, `gate-e9832-resume-e9644-barrier`,
`e9833-m2-repro` via the deprecated env path), receipts under `/home/simon/a6700-runs`, PC
resolution via `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt`, git archaeology over the
harness commits between the run eras. No camera/USB/SD/host `/dev/mem` access; no emulator code
changed.

## Question

E9829 attributed the e9590 resume silence (AP guest never executes after the snapshot resume at
epoch 32900) to binary `1075b4b1`; E9830 filled the missing 2x2 cell (`acf6d1a6` + rendering opts)
and concluded the opts break AP guest execution on the resume path. Both conclusions compare
Dec-11 gate_run resume runs (silent) against the Dec-9 `e9644-m2` run (working) as if exactly one
variable differed. This round tests the remaining configuration axes (barrier, launch path, plugin
set) and re-verifies the attributions before the draw question is pursued further.

## Observations [O]

1. `gate-e9831-resume-e9644-long` (`acf6d1a6` binary, NO AP opts, barrier off, rung `e9590`,
   preset `e9590-head`, cp-backup 6cB, `--epoch 50000`; dry-run rung load ACCEPTED via
   declared-in-spec; exit 0, verdict reached, 32900..50000 in 102.4 s): AP `uart0.log` = **0
   bytes** at both run paths (`/home/simon/a6700-runs` is a symlink to `/home/simon/a6700-xfs/runs`,
   so both paths are the same file); runctl's last AP entry `link-tx @ guest_ns 32901314536, vcpu
   2, pc 0xffffff8008321f04`; device_prefixes carry no `a6700-gpe0` (cp 17, cp-link 177, gpio18 24,
   pcie-ep 1, pcie-phy 1, pciedma 115, pull 138, serve-pull 64).
2. `gate-e9832-resume-e9644-barrier` (same config + `--machine-barrier`; barrier verified ACTIVE:
   holds=149, skipped=16951, row_mismatch=0, `a6700-timebase-barrier: 1`): identical silence -
   same 0-byte uart, same last runctl point, same device prefixes plus the barrier device; epoch
   rate 3.014 ms/epoch.
3. Silence-point resolution (`vmlinux-kallsyms.txt`, 41265 symbols): `0xffffff8008321f04` lies
   inside `dma_start` (`dma_start @ 0xffffff8008321e80`, next symbol `chanlog @
   0xffffff8008321f80`; the pc is +0x84 into `dma_start`). The `e9644-m2` continuation pc
   `0xffffff80082f6734` lies inside `gpio_set_data_bit` (`@ 0xffffff80082f66d0`).
4. All four Dec-11 resume runs share the identical silence signature (`guest_ns 32901314536`,
   `vcpu 2`, `pc 0xffffff8008321f04`): `gate-e9827-draw-c2` (`1075b4b1` + opts),
   `gate-e9829-resume-draw` (`1075b4b1` no-opts), `gate-e9831` (`acf6d1a6` no-opts),
   `gate-e9832` (`acf6d1a6` no-opts + barrier). The silence is deterministic and
   snapshot-derived; binary, opts and barrier do not discriminate it.
5. Same-day Dec-11 cold runs through the same gate_run harness DID execute the AP:
   `gate-e9827-draw-cold` uart 31211 B (full Linux boot), `gate-e9827-draw-noopt`/`noopt2` 30287 B
   each. The harness/host/date alone do not stop the AP; the silence is resume-specific.
6. `e9644-m2` (Dec 9) vs the Dec-11 receipts: identical rung load (epoch 32900, guest_ns
   32900000000, icount ap 16248132201 / cp 536301526, rung `e9590`); identical AP `-M` option
   strings and CP machine options including the same 6cB backup (`a8736fb2...`) and cp-preload set;
   AP/CP command lines identical apart from paths and the passive plugins. The link bridge is
   symmetric in both eras (Dec-11: bells 486/486, frames 1457/1457) - the bridge is healthy and the
   AP simply stops generating work after the resume burst.
7. The rung store is untouched since Dec 8 21:50 (`emmc.qcow2` 9168881527 B, `cp-snap.qcow2`,
   `pair.manifest.json`); all AP inputs (av-cam.bin, Backup.bin, initrd.img, cxd90057.dtb,
   vmlinux.bin) date from Nov 28. Harness-era commits between the two runs (`d36d927bf` Dec 10
   13:30 identity-refusal messages; `9738b4d3e` Dec 10 16:56 CP-backup default + receipt recording;
   `26a114ab6` Dec 10 21:14 ms-lg default + refusals) - the `a6700_link_harness` hunks are
   semantically neutral for resume/bridge/timebase (identity passthrough, receipt backup paths).
8. `e9833-m2-repro` (Dec 11, CURRENT code, env-file path: `e9644-m2.env` copied with the run names
   rewritten and `CP_BACKUP=<6cB>` appended; launched via `a6700_cosim.sh --env-file
   /home/simon/a6700-runs/e9833-repro.env m2-repro 3000 --load-pair e9590 --stop-at-epoch 40000`):
   **exit 0, verdict reached, epoch 40000**. The AP guest EXECUTED: uart0.log **892 bytes -
   byte-identical to `e9644-m2`** (same `FAT-fs @32.951225`, `scr0039_boot -> rep_boot`,
   pcie_set_link ERROR, `rep_boot -> rep_shooting`); runctl continues past the silent point to
   `link-tx @ guest_ns 35614524028, vcpu 2, pc 0xffffff80082f6734` (inside `gpio_set_data_bit`,
   the same continuation pc as `e9644-m2`), icount +1.357B after the handoff; device_prefixes
   identical to `e9644-m2` minus the barrier device (`a6700-gpe0: 30`, cp-link 861, ldec 87,
   pciedma 492, pull 522, serve-pull 664); bridge identical (bells 807/807, frames 2420/2420).
   The repro ran with `machine_barrier: null` (harness.json) - no barrier - while `e9644-m2` had it
   on and `gate-e9832` had it explicitly on: the barrier is exonerated in BOTH directions.
9. Repro launch frictions (all correct tool behavior, cleaned and retried): (1) a pre-created run
   dir is refused ("refusing to reuse a harness directory"); (2) without `CP_BACKUP` the env path
   resolves the NEW default backup `6cB-ms-lg.bin` (`942a3723...`) and the strict pair-identity
   check refuses the load against the rung's recorded `6cB.bin` (`a8736fb2...`) - the Dec-10
   default-change commits made the explicit backup mandatory for this rung; (3) a refused launch
   leaves the runspec file behind, and "run names are used once" forces removing it before a
   same-name retry.

## Inference [I]

- The confound is the **launch configuration**, not the date, the binary, the opts or the barrier:
  the working configuration is the env-file path WITH the plugin set (CP gate-trace mb-03e91ef +
  27 gates; AP/CP window-trace 256629013295); every gate_run resume (no plugins, no gates, either
  barrier state, both binaries, both opts states) is silent at the identical `dma_start` point.
- Prime suspect: the passive TCG plugin set changes host-side execution speed and thereby the
  AP/CP interleaving of the resume link handshake at +1.3 ms (vcpu 2 in `dma_start` issuing the
  link-tx); the race resolves differently with and without it. [U] unproven - the isolation run
  (repro env minus plugins, fresh name) decides: silent -> plugin/timing is the discriminator;
  runs -> the gates or the spec-path difference is.
- The **env-file recipe (with `CP_BACKUP=<6cB>`) is the working resume path**; gate_run resume runs
  are not usable for AP-execution questions until the discriminator is isolated.
- e9644-m2's uart shows the UI did change screens inside the window (`rep_boot -> rep_shooting`),
  so the draw gap (30 boot-level GPE draws vs AP-only baselines 110-1766) is content-draw scarcity,
  not an idle UI - unchanged from E9830, but now reachable for measurement again via the env recipe.

## Corrections (this record supersedes; the E9829/E9830 evidence files are kept verbatim with
## in-place addenda)

- E9829's "attributable to binary `1075b4b1`, not the rendering opts": **refuted** - `acf6d1a6`
  goes silent identically (observations 1-4) and the repro runs the same rung/binary fine
  (observation 8); `1075b4b1` was never isolated. The observation facts (0-byte uart, runctl
  +1.3 ms, e9644-m2 contrast) stand.
- E9830's 2x2 conclusion ("the rendering opts break AP guest execution on the co-sim resume
  path"): **refuted** - the no-opts cell (`e9644-m2`) differs from the silent cells by launch
  configuration (plugins/env path), not only by opts; observation 8 executes the same binary/rung
  with no opts and no plugins question (the repro carried the plugin set). E9830's refutation of
  "co-sim + rendering opts -> content draws" loses its support (the `gate-e9830` silent cell is
  configuration-driven); the opts question for the resume path reopens (neither proven nor
  exonerated).
- E9827 s13/s14: the probe/cold attributions stand only as far as their receipts; the
  resume-silence interpretation is superseded by this record.

## Assumptions, failures, limits

- [U] The exact mechanism of the resume silence (why vcpu 2 stops progressing inside `dma_start`
  in the no-plugin configuration; what it waits for); whether the plugin effect is timing /
  interleaving (prime suspect) or the gates or the spec path.
- [U] Why `e9644-m2` had the barrier on (its env file carries no barrier variable; the launcher
  invocation is not recorded) - moot after observation 8 (the repro works without the barrier).
- No emulator code was added; no frame/content-draw progress is claimed. The draw metric is
  unchanged: 30 boot-level GPE draws at epoch 40000 (the repro reproduces `e9644-m2` exactly);
  the 50000-window test is pending.

## Next boundary

1. The nearest draw test, on the proven recipe: repro env + `--stop-at-epoch 50000`, fresh name
   `m2-long50k` (one change vs the repro) - does `a6700-gpe0` accumulate past 40000 (window-
   limited) or stay 30 (activity-limited)?
2. The plugin isolation: repro env with `GATES=0`, `AP_MORE` emptied and the CP plugin tokens
   removed, fresh name `m2-noplugin` - silent -> plugin/timing is the discriminator; runs -> the
   gates or spec path.
3. The parked threads are unchanged: the F31-H28 owner decision (frame path) and the cold
   media-detection link exchange (E9828 s15).

## Repeatability

- Runs: `~/a6700-runs/gate-e9831-resume-e9644-long{,.gate.json}`,
  `gate-e9832-resume-e9644-barrier{,.gate.json}`, `e9833-m2-repro{,.out,/harness.json}`; gate
  commands recorded in the runspec.json files (gate-e9831/832: QBIN=e9644-acf6d1a6 +
  `A6700_REBIND_*` copied from e9644-m2, `--preset e9590-head --rung e9590 --cp-backup 6cB`;
  gate-e9832 adds `--machine-barrier`; gate-e9831/832 differ only in the barrier flag).
- Repro: `/home/simon/a6700-runs/e9833-repro.env` (e9644-m2.env with the run names rewritten and
  `CP_BACKUP=<6cB>` appended); launch
  `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9833-repro.env m2-repro
  3000 --load-pair e9590 --stop-at-epoch 40000` from the repo root in WSL.
- Static: `vmlinux-kallsyms.txt` awk resolution of both PCs; `git log`/`git show` over
  `d36d927bf`/`9738b4d3e`/`26a114ab6`; `harness.json` pair_snapshot/bridge comparison; rung-store
  and input mtimes.
