# E9438 - ILCE-6700 co-sim M6c (two runs): with the `mapAfix` map-A overlay ([A], Adam ids + `0x01250003`) the boot phase task and the LIF server start, but the CP takes an exception within 0.5 s after the LIF start (no lens model); with the Adam-only overlay the CP stays up, Adam passes G2..G8 in co-sim and the AP file service answers the CP, the run ends on an `adam-stub` contract refusal at 7.2 s; in both runs the boot phase task stops in its step `0x546168`, before the Front init that starts OptionInstall

Date: 2026-12-02. Scope: M6 cycle 3 (run `m6c-r1`) and its diagnostic rerun (`m6c-r2`, one variable changed). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follows E9437; uses E9428 (Adam stub, `make-adam`), the `make-mapb` overlay of the Adam-path agent, E9238 (`tsk_init`). Claims C1198-C1201.

## 0. Answer

| Question (task) | `m6c-r1` (`mapAfix`) | `m6c-r2` (Adam-only overlay) |
| --- | --- | --- |
| CP alive | **no**: from the first PC sample (guest 0.5 s) cores 0, 1, 3 are parked in `em_exception_hdl`'s "Exception detected from other core" loop (`0x62556C wfe; 0x625570 b`, string at `0x625574`), core 2 loops in `0x5FB430..0x5FB460` (called from `0x5F4EF4`) for the whole 40 s [O]. 0 peer pulls, 0 CP messages; the AP still reaches G1 (icount 12,166,480,325), G2 0 hits [O] | **yes**: all four cores sampled in the idle loop `0x5E94F8` (window 0-1 s and after) [O] |
| Boot phase task (`tsk_init` step `0xE0`) | `phase_act 0x1A1830` and `phase_task 0x670172` hit once; `tsk_step 0x1535BC` 27 hits; milestone logger `0x6700AC` 6 hits [O] | same: 27 / 1 / 1 / 6 [O] |
| Where the phase task stops | **[superseded by E9439: the milestone logger is also called twice by `0x1A1830` (`0x1A1844`, `0x1A1866`), so the 6th call is `0x66D8CA` and the task stops in `0x722EBE` -> `0x7231B4`, not in `0x546168`]** the 6th milestone call is `0x66D8E2` (logger calls in order: `0x1A1844`, `0x670184`, `0x66D89A`, `0x66D8B0`, `0x66D8CA`, `0x66D8E2`), so the task entered the step `0x546168` (`0x66D8E6`) and never reached `0x66D8F8`; `front_init 0x58CA84`, `opt_init 0xBFD6EE`, `opt_task_entry` 0 hits [O for the counts, I for the attribution: the logger has no other caller on this path] | identical [O] |
| LIF / cmd 4 | `lif_init 0x400CC0`, `lif_start 0x400D62`, `lif_task_entry 0x400AA4` hit (item `0x01250003` = 1 from the overlay); the exception follows the LIF task start (`lif_task_entry` icount 150,673,872; last `boot_ms` 147,897,910) [O]; cause attributed to the LIF start [I, the only changed variable to `m6c-r2`]; the faulting PC is not captured [U] | `lif_init` hit, `lif_start` 0 hits (item absent from map A) and no exception [O] |
| Request A / cmd 4 replies | none (CP dead) | none: OptionInstall never starts (phase task stopped), LIF not started [O-neg] |
| Adam in co-sim | Adam gates 0 hits (CP dead) | G2a, G2b, G3, G5, G6b, G7, G8 entry, LoadFile call/return and the G8 wait all hit [O]. The AP file service queue `0x80BD017A` is served over the link: the CP published 40 B x2 and 128 B x1 to `0x80BD017A`, the AP pulled them, and the AP sent three requests from `src 0x80BD017A` (`0x9061003C` len 0x28 twice, `0x92F0609B` len 0x20) that the CP pulled [O]. The run ended at epoch 7238 on `adam-stub: REFUSE write while write opcode != 0x12 pc=0x00bd9c1a adam=0x0101b000 val=0x00000008` (runctl verdict `refused`, event `adam-refuse`) [O]: a gap in the E9428 stub contract after LoadFile, owned by the Adam-path work |
| CP secondaries under the lockstep icount | released (cores 1..3 run cpapp code in both runs; not the E9432 loader pen) [O] | same [O] |

## 1. Inputs and runs [O]

| Item | Identity |
| --- | --- |
| Build | incremental `rc2` (picks up the E9428 Adam sources), frozen `bins/m6c-4dac96a5` SHA-256 `4dac96a57ab1e75c4fd8d9ca2900fe099f36baf01f562d86eaa4498f47b8287c`; plugins `plugins/m6c-4dac96a5/` |
| CP gates | `gates/m6c_cp_gates.txt` `4657b2b3...` (E9437 set, `tsk_init` step logger `0x1535BC`, milestone logger `0x6700AC`, phase task `0x1A1830`/`0x670172`, Front init `0x58CA84`, OptionInstall init `0xBFD6EE`, LIF `0x400CC0`/`0x400D62`, the E9428 Adam gates log-only) |
| Backup inputs [A] | `m6c-r1`: `Backup-caminit-overlay-6c7b-mapB-mapAfix.bin` `69e7eea2308ddb8e9d055b177ed449226f986dabe1d25f4bd70a43c9da4cecc3` (`make-mapb`: 13 Adam ids + `0x01250003`); `m6c-r2`: `Backup-caminit-overlay-6c7b-mapB-adam.bin` `fe17d65b...` (E9428 `make-adam`) |
| CP opt-ins added | `--cp-dma330 --adam-stub --adam-stub-status analysis/adam-stub/adam-status-g11-g17.txt` (`ae816d93...`, [A] script) |
| `m6c-r1` | E9437 recipe + the above, `--pair-save m6c` (rung at epoch 5076); harness 75204; verdict `budget` at 40 s, harness `pass` (12/12; `ap-first-publish` passes because the dead CP never publishes); `harness.json` `f2d01654...`, `cp/stderr.log` `c4283a85...` |
| `m6c-r2` | one variable changed (Backup) plus the CP PC-sample window `0:1000000000`; `--pair-save m6c2`; harness 93599; verdict `refused` (exit 30, `adam-refuse`) at epoch 7238; `harness.json` `a34adc75...`, `cp/stderr.log` `7f80f602...` |
| Processes | both runs ended by their runners; `ps` shows none of their QEMU, runner or harness processes afterwards |

## 2. Findings

1. **[O/I] The LIF tasks cannot run without a lens.** Starting them (map-B value of `0x01250003`) kills the CP within 0.5 s. The cmd-4 reply of E9425 row 11 therefore needs a lens interface model or a decided lens-absent value of the item. Per `emulators/qemu-a6700/AGENTS.md` section 9 a lens is backed by a host source, so this is a device-model boundary, not a reply contract. The faulting instruction is not yet identified [U].
2. **[O] The OptionInstall server is gated by the boot phase task**, which stops in `0x546168` in both Backup variants. **[Superseded by E9439: the stop is in `0x7231B4` (Backup group `0x29A` absent from map A).]** So request A is blocked upstream of the Backup choice for LIF.
3. **[O] The co-sim serves the Adam LoadFile path** (AP file service `0x80BD017A` <-> CP) up to the next `adam-stub` contract gap.

## 3. Limits

- The PC sampler's register columns and the plugin's `regs=` dumps are not usable on the CP (E9437 section 1), so step ids and the faulting PC were inferred from hit counts and icounts, not read.
- `m6c-r2` changed the Backup and the sample window together; the window is log-only.
- Both overlays are [A] inputs (E9233: no CP code selects a block).

## 4. Next boundary

Cycle 4 (`m6d-r1`, stopped early; `m6d-r2` re-targeted, E9439): the E9437 configuration (config-E Backup, no Adam stub) with a call-site sweep of `0x546168` (27 level-1 and 226 level-2 call sites; plugin `MAX_GATES` raised to 1024) to find the callee in which the phase task blocks.

## 5. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc2     # m6c-4dac96a5
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/m6c-r1 ... (E9437 recipe) --pair-save m6c --snapshot-on link-first-ap-publish \
  --cp-extra "--backup .../Backup-caminit-overlay-6c7b-mapB-mapAfix.bin ... --cp-link-peer-pull --cp-dma330 --adam-stub --adam-stub-status .../adam-status-g11-g17.txt --gates gates/m6c_cp_gates.txt ..."
# m6c-r2: same with --backup .../Backup-caminit-overlay-6c7b-mapB-adam.bin, --cp-pc-sample-window 0:1000000000, --pair-save m6c2
grep PC-SAMPLE m6c-r1/cp/stderr.log | (per-cpu pc histogram) ; grep "^HIT" m6c-r*/cp/pc_gates.log
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch arm --space vaddr --addr 0x625500 --count 30   # em_exception_hdl park loop; also 0x5FB420, 0x546168 (thumb)
```
