# E9880 - why the ILCE-6700 co-sim runs got slow: after epoch 30250 the CP uses its whole budget (a lock/unlock-heavy driver loop), `--trace cp` costs a third there, and the boundary poll is reduced to one QMP command

**Date:** 2026-12-12 · **Round:** E9880 · **Type:** run-table analysis plus short A/B runs (3000 epochs each, names `perf-e9880-*`); one harness/machine change (property `timebase-boundary`); no camera access, no probe.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown.

Id note: `knowledge_map next-ids` printed E9883 as next free (notes `e9880`, `e9881`, `e9882` exist; no record file existed for them). This record uses **E9880**, the id of its working notes.

## Inputs and tools

- Existing run data of the E9870..E9880 lineage (`harness.log`, `harness.json` `timebase.wall_s`, trace tables, coverage dumps) and A/B runs from the rungs `e9874c-e20000` (before saturation) and `e9874c-e40000` (saturated), preset `e9874-head`, `--like gate-e9874-cold`. Old binary `e9874-pull-slots-c27060da`; new binary `e9880-tb-boundary-94f05db3` (sha256 `94f05db3f87da6f0f28e94660b15752754abc1d05d65fbb637044ab4801b6cb8`, private tree `e9864-bell-line`; its `tree.json` says `8c4f62d-dirty` because it was built before the commit, the sources are those of emulators `d39046a`).
- Per-thread CPU time from `/proc` (`proc_sampler.py`), harness phase timers, trace tables, A/B runs. No `perf` and no `gdb` in WSL and `kernel.yama.ptrace_scope` is 1, so no host-side profile of QEMU exists.
- Working notes (git-ignored): `notes/e9880/run-speed.md` and `scripts/` beside it.

## 1 Result [O]

1. The runs are not uniformly slow. `gate-e9873-cold` and `gate-e9874-cold` run at 6 to 9 ms per epoch up to epoch 30250 and at 15 to 21 ms per epoch after it. The step lies next to the AP gate `app-first-screen`. `gate-e9871-cold` never reached it (link dead) and ran at 6.9 ms per epoch.
2. From that epoch on the CP executes its full budget (500000 instructions per 1 ms epoch) in every epoch; before, it used 18 % (`gate-e9874-cold`: 83 % at epoch 30299, 100 % from 30399).
3. Attribution of 20.4 ms per epoch (epochs 40000..43000, old path, `--trace cp`): 44 % (8.9 ms) guest work (the CP needs 7.5 ms CPU for its 500000 instructions, about 15 ns each), 32 % (6.5 ms) the trace plugin's callback on every CP memory access (about 185000 per epoch), 6 % (1.2 ms) CP gates, 18 % (3.7 ms) boundary polls over QMP (1.9 polls per boundary, four commands each, two machines).
4. Not causes: model timers (CP interrupt acknowledges about 18 per ms in total over 60000 epochs of `gate-e9874-cold`), rolling saves (about 23 s per 60000-epoch run), the filesystem, host load.
5. Run-table values (ms per epoch, loop only): `gate-e9870-cold` 6.65, `gate-e9871-cold` 6.88, `gate-e9873-cold` 12.41, `gate-e9874-cold` 12.74; 16000-epoch runs from `e9874c-e20000` 11.98 and 12.46; the 60000-epoch cold runs used 407.8 to 779.6 s of harness wall.

## 2 The CP load after epoch 30250: a retry-storm lead [O/I/U]

- [O] About 53 % of the CP instructions in epochs 40000..50000 are the OSAL critical-section pair `0xBCF37C` / `0xBCF3D8` and the kernel code behind it (`0x5DC6C0..`, `0x5E5E68..`, GIC priority-mask MMIO at `0x602F48`), about 510 calls per ms. Its callers are the OSAL mutex lock `0x557028` and unlock `0x557294`, about 189 calls per ms each (2.2 per ms before the step).
- [O] About 82 % of the lock calls come from one driver, code `0xBE2AE8..0xBEF61A`, whose worker loop `0xBE6714` runs about 10 times per ms after the step and 0.07 times per ms before (worker tasks `0xEC..0xEF`, entries `0xBEB8C0` / `0xBEB8CE` / `0xBEB8DC`, priority 155, object `0x01ACDB88`, trace helper `0xBE72B8`). It accesses the page `0xF4810000` (`cp-store-f481`, plain storage of `cp-reg-store`): the status word `0xF4810094` reads 0, about 0.72 polls per ms; the page has no accesses in the window 20000..23000.
- [O] Smaller parts: `vsnprintf` `0x61909C` about 105 calls per ms, among them the hex dump `0x223038` in the error path of `UIPCSender::send_sync` (`0x222ED0`), about 480 calls per s.
- [I] A driver that polls a page which only stores is a lead for a missing model. [U] Whether the load is a retry storm on `0xF4810094` or work the real camera also does was not decided. If it is a retry storm, removing it takes away most of the 44 % and the 32 %.
- The SLVS-EC M-PHY poll (`0xF1248008` / `0xF1248108`, 10003 reads, once) is finite and not part of the steady load.

## 3 The fix [O]

- emulators commit `d39046a` (local, not pushed): read-only machine property `timebase-boundary` on `sony-a6700` and `sony-a6700-cp` (one JSON object: `status`, `vclock_ns`, `icount`, `link`). `a6700-layout-src check-source`: layout-neutral; the rung loads `ACCEPTED via machine-identity`.
- prism-research: `tools/research/a6700_timebase.py` (one QMP command per poll; at the first boundary the property and the four commands are compared by value and the harness fails on a difference; a binary without the property keeps the four commands; `A6700_TB_BOUNDARY_PROP=0` forces them), `tests/test_a6700_timebase.py` (class `BoundaryPropTest`, three tests), `docs/A6700_SESSION_SETUP.md` (one-command boundary poll).
- Measured (ms per epoch, 3000-epoch windows, gates on): 20000 window 9.37 (old) -> 7.04 (new, one command); 40000 window 13.87 (old) -> 10.46; the clean comparison n20-ctl against n20-prop (same binary) is 8.57 -> 7.04. With `--trace cp`: 10.14 -> 8.18 and 20.39 -> 16.12. Trace plugin option `mem=off` costs 0.9 ms per epoch on the saturated CP instead of 5.7 but loses `who-wrote`, `mmio`, `irqs`, `slice`.
- Equality checks [O]: `timebase-samples.jsonl` identical across variants in both windows; CP and AP gate logs of the 20000..23000 window (without the host field `wall_ns`) identical across variants. The 40000..43000 window gate logs differ between all runs, including two unchanged-path runs, so no equality statement is possible there.
- Projections [I] (not measured): 60000-epoch cold run about 620 s with `--trace cp`, about 450 s without trace (measured today 771 to 780 s).

## 4 Nondeterminism of the saturated phase [O]

`t40-gates` and `t40-gates2` (same binary, harness path and gates) differ in the AP gate log (35342 against 35402 lines, first difference at AP sequence 1599) and in the contents of the CP gate logs (49612 lines in each). `timebase-samples.jsonl` is identical because both machines use their full budget. This is nondeterminism of the saturated phase [O]; its cause is [U]. Gate logs from that phase must not be compared between runs.

## Assumptions, failures, limits

- [A] The A/B windows represent the whole saturated phase. Run-to-run spread is 1 to 1.5 ms per epoch, so single differences carry that error.
- Not done: no host profile of QEMU, no full 60000-epoch cold run and no 16000-epoch rung run with the fix, no runs with single models off (interrupt and timer counts already exclude them), no agent-side wall time. Tests run: `tests.test_a6700_timebase` and `tests.test_a6700_link_harness` (75 OK, 14 skipped), emulators `test_a6700_options_manifest.py` (2 OK).

## Next boundary

1. Decide the CP load (section 2): a gate on a rare call site of the driver loop `0xBE6714` and on `0xF4810094` readers; frontier F31-H37.
2. Trace only where its tables are used (short finding runs), and give the new binary a preset and a pinned rung.
