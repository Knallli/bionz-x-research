# E9432 - A6700 CP: under -icount the loader pen release is lost to the first round-robin slice; opt-in `cp-rr-slice-ns`

Date: 2026-12-02. Area: `qemu-a6700` (CP machine `sony-a6700-cp`, standalone and co-sim). Closes the open item
"icount pen race (`adam-r1`)" of E9428 (C1181).

## Summary

- **Release mechanism [O static].** The loader `loader_spi.bin` (AArch64 EL3, base `0xFE049000`) releases cores 1..3
  through its own RAM mailbox at `0xFE005000` and `sev`. It uses no GIC SGI, power controller, SCU register or timer.
  Every core marks its ready byte `0xFE00501C+cpu = 0xFF` at `0xFE04947C`. Core 0 then releases twice:
  1. `0xFE049488..0xFE0494B4` writes byte 0 and entry `0xFE049000` for cpus 3..1, then `dsb sy; sev`. The
     secondaries re-enter the prologue and park again.
  2. The hand-off `0xFE04EA7C..0xFE04EAB8` writes entry `0xFE0494F8` x3, clears bytes `+0x1D..+0x1F`, then
     `dsb sy`, a call to `0xFE0497B0`, and `sev`.

  The pen `0xFE0494C0..0xFE0494DC` is `ldrb; ands #0xff; b.eq; wfe; b`. A secondary that marks its byte *after* a
  release has cleared it waits for a later release. After the hand-off, no later release exists.
- **QEMU behaviour [O source, QEMU 10.0.0].** `HELPER(wfe)` is `HELPER(yield)` (EXCP_YIELD): the CPU does not halt, so
  SEV/WFE wake-ups play no part. Under `-icount`, the single round-robin thread gives each vCPU
  `icount_percpu_budget(ncpu)` = (next QEMU_CLOCK_VIRTUAL/REALTIME deadline) / ncpu instructions
  (`accel/tcg/tcg-accel-ops-icount.c:93`, `tcg-accel-ops-rr.c`). Core 0 is `first_cpu`. With `--idle 0` there is no
  runctl poll timer, so the first virtual deadline is the 100 ms rr kick timer (`TCG_KICK_PERIOD`). At shift=1 that is
  50 M instructions, so core 0 gets a **12.5 M-instruction first slice** before cores 1..3 execute their first
  instruction.
- **Root cause [I, arithmetic from O].** In `icx-r1` (below), the hand-off `sev` runs at global icount 10,485,449,
  which includes the secondaries' share. So core 0 needs at most 10.49 M instructions from reset to the hand-off, less
  than its 12.5 M first slice. In `adam-r1`, core 0 therefore did both releases before cores 1..3 started. They then
  marked their bytes `0xFF` and waited forever at `0xFE0494CC`, and cpapp parked in its four-slot step barrier
  `0x6079F0` (E9244 one-core state). This matches the `adam-r1` receipt [O]. On the real SoC all cores start
  together and park within microseconds [A].
- **Why other icount runs were not hit [O, I].** Runs with an idle window arm the runctl poll timer (10 ms grid, 1.25 M
  per slice; for example the C1071 config-E idle runs). The lockstep co-sim arms `timebase-quantum-ns=1000000` (125 k per
  slice). In both cases the secondaries run long before the hand-off. `--no-icount` (MTTCG) runs all cores in
  parallel.
- **Fix (opt-in).** A new machine property `cp-rr-slice-ns=N` (default 0, off) arms a no-op QEMU_CLOCK_VIRTUAL timer
  on the absolute grid k*N. The timer changes no guest state, but each deadline caps the round-robin slice at
  N / (2 ns * ncpu). The runner option is `a6700_cp_run --rr-slice-ns N`. The runner prints a WARNING when it uses
  icount with `--loader-exec`, no idle window, no time-base quantum and no `--rr-slice-ns`. It needs no QEMU core
  patch, so it is version-independent (10.0 and 11.1, E9430).
- **Verification [O, one run `icx-r1`].** This was the E9428 `adam-r8` recipe without `--no-icount` (so
  `-icount shift=1,sleep=off`), with `--rr-slice-ns 1000000` and budget 60 s. Cores 1..3 left the pen at both
  releases, and cpapp reached the same G8 LoadFile wait `0x62BE40` as `adam-r8`.
- **Co-sim [O]: not affected.** In `m5e-r2`, `m6a-r1` and `m6b-r1` (cold CP, lockstep 1 ms quantum), 0 of 8,672 /
  8,672 / 15,876 CP PC samples are in the loader. CPUs 1..3 are in cpapp code from the first sample (0.5 s). The CP
  results about tasks on CPUs 1..3 stand.

## Inputs and identities

| Input | SHA-256 / identity |
| --- | --- |
| QEMU binary `bins/icx-c85134ca/qemu-system-aarch64` (private tree `rc1`, 10.0.0, incremental) | `c85134ca2b60549bc6a09fd195f27a201b776258ed08de17b2228e9b005db43f` |
| `sony-a6700-cp.c` at build time (working tree, includes other agents' uncommitted edits) | `a3ef5508a0e6d31dee53e16efbd879010751a884f890b36d595a091ffcbc6ecb` |
| `cpapp-b.bin` | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| Backup `Backup-caminit-overlay-6c7b-mapB-adam.bin` (E9428) | `fe17d65bfb4c8dfe0ea9b926b1a11d30dad5543c9e2a449880766093aaa62051` |
| Gate file `gates/e9432_icx_gates.txt` (E9428 v4 + 6 loader gates) | `99decb639178ca2ba0055cb13d9657d8c0b499e87cc777517a854fdc274c9a0f` |
| Gate plugin | `plugins/icx-c85134ca/libpc_gate_trace.dylib` (built with the binary, `4a1c1f0c...`) |

Build note: the `rc1` and `m1fix` trees both refused the build (they carry the old 4-argument
`qemu_plugin_runctl_event` patch). For `rc1`, `include/qemu/qemu-plugin.h` and `plugins/api.c` were restored from
the pristine 10.0.0 source, as the script asks, and then rebuilt incrementally (`rc1-build4.log`). `strings` shows
`cp-rr-slice-ns` in the binary.

## Method and observer status

- Static: `a6700_disasm` (arm64, raw blob, base `0xFE049000`) at `0xFE049000`, `0xFE049470..0xFE049514` and
  `0xFE04EA50..0xFE04EAEC`, plus literal words `0xFE049518 = 0xFE005000`, `0xFE049520 = 0xFE049000` and
  `0xFE049528 = 0x00108000`. QEMU 10.0.0 sources: `target/arm/tcg/op_helper.c:471`, `accel/tcg/tcg-accel-ops-rr.c`
  (`rr_cpu_thread_fn`) and `accel/tcg/tcg-accel-ops-icount.c:37,93`.
- Run `icx-r1` used the log-only gate plugin and the 0.5 s `cp-pc-sample` timer, the same observers as `adam-r8`. These
  are observers that can shift the schedule (E9358). No gdb, `-S`, single-stepping, `--trace-int` or HMP was used.
- The release order and the "both releases in one slice" step are [I]. They follow from the gate icounts and the
  QEMU budget formula, not from a per-vCPU instruction count.

## Run `icx-r1` (observations)

The verdict was `budget` at guest 60,000,000,000 ns (icount 575,959,584) after 15.6 s wall. The runner wrote
`summary.json` and exited by itself.

| Gate | Site | Hits | First vcpu | First icount |
| --- | --- | --- | --- | --- |
| `ld_pen_wfe` | `0xFE0494D8` | 1,875 | 1 | 125,072 (the first slice boundary: 1 ms / 2 ns / 4) |
| `ld_rel1_sev` (release 1) | `0xFE0494B4` | 1 | 0 | 135,862 |
| `ld_pen_exit` | `0xFE0494E0` | **6** (3 cores x 2 releases) | 1 | 218,921 |
| `ld_sec_handoff` | `0xFE0494F8` | **3** | 1 | 10,411,375 |
| `cpapp_entry` | `0x00108000` | **4** | 1 | 10,411,392 |
| `ld_handoff_sev` | `0xFE04EAB8` | 1 | 0 | 10,485,449 |
| G2a .. G8 entry, **G8 wait** `0x62BE40` | E9428 v4 | 1 each (G8 wait at icount 183,687,346, vcpu 1) | 1 | - |
| `adam_ready` `0x1548EC`, all `aerr_*`, `cp_6c_null` | - | 0 | - | - |

- A secondary leaves the pen (`ld_sec_handoff`) before core 0's hand-off `sev`. This is consistent with WFE = yield:
  the secondary sees the cleared byte by polling.
- PC samples: 0 of 480 samples are in the loader. From 0.5 s to 60 s all four vcpus are at `0x5E94F8`
  (LR `0x5E94F4`), and cpapp is in the idle loop.
- Probes at 60 s are the `adam-r8` end state: `0x010BC9EC = 1`, `0x011E31AC = 1`, `0x01A12488 = 0x00010000`,
  `0x016C08E4 = 0`. Raw words: `0x019E9614 = 5`, `0x019E9618 = 0`, `0x019E961C = 0`, `0x019E9620 = 5`. `adam-r1`
  had `[0x019E9614] = 1`, the one-core barrier state.
- Comparison with `adam-r8` (`--no-icount`): the first-hit gate sequence (16 lines: names, hit thresholds, vcpu) is
  identical, and the 50 `adam-stub:` log lines are identical apart from PCs (security x4, entry `0x0FEC0000`,
  region loader `6652725601dc...`, region param `403def98...`). The same unmapped write `0xF3410158` at PC
  `0x0076CA86` appears in both. `adam-r8` has no plugin exit summary (its runner hung), so final hit totals cannot be
  compared. `icx-r1` counts `g5w_send_ret`, `g5w_cb`, `g5w_twai_ret` and `dma330_job` = 3 each; `adam-r8` totals [U].

## Co-sim check (existing receipts, no new run)

| Run dir | CP start | Time base | CP PC samples | In loader `0xFE04xxxx` | CPU 1..3 samples in cpapp |
| --- | --- | --- | --- | --- | --- |
| `m5e-r2` | cold | lockstep `timebase-quantum-ns=1000000` | 8,672 | 0 | 6,504 / 6,504 |
| `m6a-r1` | cold | same | 8,672 | 0 | 6,504 / 6,504 |
| `m6b-r1` (running when read, 35 s) | cold | same | 15,876 | 0 | 11,907 / 11,907 |

At the first sample (0.5 s) all four CPUs are already in cpapp (idle loop `0x5E94F8`; CPU 1 also at `0x161DC6`,
`0x591774`, `0x5D7010`). The lockstep quantum timer bounds the round-robin slices (125 k per vCPU), as
`cp-rr-slice-ns` does.

## Limits

- The real-SoC start order (all cores at once, secondaries parked before release 1) is [A]. The model now parks them
  before release 1 (`ld_pen_wfe` at 125,072 < `ld_rel1_sev` at 135,862), but that order comes from the slice grid
  and is not a timing model.
- `cp-rr-slice-ns` changes the round-robin interleaving of any icount run that had no deadline on that grid. That is
  why it is opt-in. Runs with a 10 ms idle poll and a 1 ms slice differ from their earlier receipts, which were
  recorded without it.
- QEMU's icount budget also takes QEMU_CLOCK_REALTIME deadlines (`icount_get_limit`), so slice boundaries can depend
  on host-time timers [O source]. This is a lead for the C1045 co-sim divergence [I]; it was not checked.
- Two and three cores are still untested (E9244).

## Repeatability and next boundary

- One run, no rerun. Only 1 ms (the co-sim quantum) is verified. A larger slice is safe only if it stays below core
  0's own instruction count to the hand-off, and only an upper bound for that count (10.49 M) is known. Other values
  are untested [U].
- Next: standalone icount CP runs with `--idle 0` pass `--rr-slice-ns 1000000`. The M4/M8 frontier is unchanged
  (G8 LoadFile reply wait, E9428).

## Commands

```text
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/loader_spi.bin --base 0xFE049000 --space vaddr --addr 0xFE049480 --count 40
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/loader_spi.bin --base 0xFE049000 --space vaddr --addr 0xFE04EA50 --count 40
cp ~/qemu-a6700-build/qemu-10.0.0/{include/qemu/qemu-plugin.h,plugins/api.c} -> ~/qemu-a6700-build/rc1/qemu-10.0.0/ (same paths)
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc1   # rc1-build4.log; copied to bins/icx-c85134ca
venv/bin/python -m unittest tests.test_a6700_cp_run -q    # 37 tests OK (4 skipped)
QBIN=~/qemu-a6700-build/bins/icx-c85134ca/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_cp_run artifacts/a6700-boot/icx-r1 \
  <adam-r8 options of E9428 Commands> --cp-pc-sample-probe "<r8 probes>;0x019E9614;0x019E9618;0x019E961C;0x019E9620" \
  --gates artifacts/a6700-boot/gates/e9432_icx_gates.txt --pc-gate-plugin artifacts/a6700-boot/plugins/icx-c85134ca/libpc_gate_trace.dylib \
  --rr-slice-ns 1000000 --until adam_ready --idle 0 --budget 60 --max-wall 1500   # no --no-icount
```

Processes: runner pid 74110 and QEMU pid 74112 (slot 3) ended by themselves at the budget verdict. `ps` afterwards shows
no `icx` process. Other agents' QEMUs (g14, m6b, the ap-var ladder) were not touched.

Claims C1189-C1191 in `docs/map/sources/qemu-a6700.toml`.
