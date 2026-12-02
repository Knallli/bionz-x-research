# E9501 - ILCE-6700 `loop_watch`: opt-in TCG plugin that finds a vCPU spinning in a small code footprint, reports what it polls and can end the run through runctl

Date: 2026-12-02. Scope: replace the profiler step of E9490 and E9492 (finding the busy-wait loop) by a plugin that names the loop, its blocks, its registers and the addresses it loads in the run's own log, and that can end a run deterministically. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. Answer

1. **[O] The plugin finds the E9490 eMMC wait loop without a spec.** On the AP reference cold run to `G7_open_screen_i` the default spec reported 9 spin episodes (231 of 261 windows of 50 M instructions), the first one at guest-instruction 438,062,937 on blocks `0xffffff8000558488` (the loop head of E9490), `0xffffff8000558490`, `0xffffff80005584a8`, `0xffffff800055e8f0/910` and `0xffffff80080fa188/1c8/288` (the time getter and `jiffies_to_timespec64`), cover 94.4 %. The loop is not a clean spin: it is interleaved with SD block reads, so a 50 M window holds 86 to 95 % of its instructions in the 8 busiest blocks, which is why the default `cover` is 80 and not 99.
2. **[O] Identity is kept.** On the final binary `lw-4c4009b7` (with the E9498 `patch_rr_rcu_det.py`) both runs with the plugin (default spec, report mode) and both plugin-less runs reached guest 26,920,034,784 ns, icount 13,149,742,544, vcpu 0, pc `0x7f532930c8`. On the first binary `lw-2a09c4b9`, built before E9498 was wired into `install_machine.sh`, four of five plugin runs and none of three plugin-less runs landed on the second trajectory of E9493 (26,918,698,888 / 13,116,356,579). E9498 names the host-timed RCU kick as the cause of that split; the plugin slows the vCPU thread, which shifts the host-time race on a binary without the fix [I]. With the fix the plugin does not change the trajectory in 2 of 2 runs [O].
3. **[O] Overhead in report mode: 134.8 s against 125.5 s wall (+7.4 %)** on `lw-4c4009b7` (138.2 s against 126.8 s, +9.0 %, on `lw-2a09c4b9`) for two concurrent runs each (host shared with other agents; single measurements, not a benchmark). A 2 M-instruction window costs more (`ref-on3` 260.5 s against `ref-on2` 201.3 s at 50 M in the same concurrent pair), so the window size is the cost knob.
4. **[O] The run can be ended through runctl.** `action=stop` produced `verdict=fault (event loop_watch (fault) at guest 15,995,994 ns, icount 7,997,997, vcpu 0, pc 0xffffff80082702ec)` in 0.3 s wall; the plugin never exits the process.
5. **[O] The polled addresses are visible.** `mem=16` flushes the TB cache once per new episode and then records the last 16 distinct load addresses of the loop's blocks. On the CP-only machine (`a6700_cp_run`, runs `cp1`, `cp2`) it reported the loops of vCPU 1 at `0x5dbdd8` (loads `0x1b15fe8`, `0x1b27fe8`, `0x1b03fe8`, `0x19dbac8`, 4 bytes each) and of vCPU 0 at `0x5fb430` (a stream of distinct addresses `0xe8aa0c...`, count 1 each). The loop of E9492/E9495 (`0xBD7C3C`, GPE C-FIFO wait) is not reached by a CP-only run, so its polled addresses are [U] here; it needs a co-sim run.
6. **[O] AArch32 vCPUs are labelled, not guessed.** The register API of the aarch64 target serves `x0..x30` that are stale while the CP runs AArch32 (E9495). The plugin reads `cpsr` first and prints `regset=aarch32-unavailable(xregs-stale) cpsr=0x...` for the CP and the registers (`regset=aarch64`) for the AP.

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host | WSL2 Debian, 16 CPUs, other agents' QEMU running concurrently [O] |
| Repository | HEAD `7359bc97` plus uncommitted work of other agents |
| Plugin source | `emulators/qemu-a6700/tools/loop_watch.c`, SHA-256 prefix `6b5b2efb` (built by `build_qemu.sh` with the other `tools/*.c`) |
| Plugin binary | `artifacts/a6700-boot/plugins/lw-2a09c4b9/libloop_watch.so`, SHA-256 `7ffa83675a9ee1dd3edaf8190dfc52fc9c7f071f05898e5fe86385b777d5b298` (the build in the QEMU tree still holds an earlier build without `cpsr`; the frozen file was rebuilt with the same command and the same headers) |
| QEMU | private tree `~/qemu-a6700-build/lw-e9501` (QEMU 11.1.4, `build_qemu.sh` with this working tree). Final: `~/qemu-a6700-build/bins/lw-4c4009b7/qemu-system-aarch64`, SHA-256 `4c4009b7f3bc81adb076388eceef05c62abef4dd4d391c2e0d1647772888afd6` (incremental rebuild with `patch_rr_rcu_det.py`, E9498). First: `bins/lw-2a09c4b9`, SHA-256 `2a09c4b9453e4e0a3b098228f4d4f675831d9d2963c257ca1d269095b88a3e09` (without that patch). Neither has the SD or `icount_ff` patch (not wired into `install_machine.sh`); `bins/current` not touched. Both carry the same `libloop_watch.so` in `artifacts/a6700-boot/plugins/lw-<sha8>/` |
| Runner changes | `tools/research/a6700_runctl_run.py` (spec parser, `-plugin` argument, summary block), `a6700_run.py` and `a6700_cp_run.py` (`--loop-watch [SPEC]`, `--loop-watch-plugin`), tests `tests/test_a6700_loop_watch.py` |
| Reference command | E9478 section 3 step 2 with `--loop-watch` appended; run directories `~/a6700-runs/e9501-*` |

## 3. Mechanism

### 3.1 Detection [O source]

Every translation block carries three inline counters per vCPU (instructions total, instructions in the current window, executions of the block), registered at translation time; nothing runs per block. A conditional callback (`QEMU_PLUGIN_COND_GE` on the window counter) fires once per `w` instructions of a vCPU (default 50 M) and resets the window counter. The callback walks the plugin's block table, takes the executions since the vCPU's previous window and ranks the blocks by instructions. A window is a spin window when the `k` (default 8) busiest blocks hold at least `cover` % (default 80) of its instructions; the percentage, not "all", is needed because interrupt handlers and, for the eMMC loop, SD block reads run inside it. Consecutive spin windows whose top blocks overlap by at least half form one episode; the first window that is not a spin window of the same blocks ends it. Start, end and duration therefore have the resolution of one window. Blocks are keyed by (start PC, instruction count), so a flushed and retranslated block keeps its counters.

### 3.2 Report [O]

`SPIN` (first spin window of an episode): vCPU, total icount (all vCPUs, TB-granular, the whole block is counted at its start, like `pc_gate_trace`), the vCPU's own instructions, the estimated start, the window size, cover, the PC of the block at which the window ended, host wall ns, the top blocks as `pc/length:executions`, and the registers read in that callback. `LEAVE`: reason (`exit` or `run-end`), windows, the loop's own instructions, the duration in total instructions, and (with `mem`) the loads. `SUMMARY` at exit. Guest nanoseconds are not available to a plugin; the runctl event of a stop carries them.

### 3.3 Polled addresses [O]

A plugin cannot add callbacks to blocks that are already translated. `mem=N` therefore marks the episode's blocks and calls `qemu_plugin_reset`, which unregisters the plugin's callbacks and flushes the TB cache; the reset callback registers the translation and exit callbacks again, and from then on only the marked blocks get a load callback. This happens at most `resets` (4) times, once per episode with new blocks. A `POLL` line is written at the end of the episode's second window; `LEAVE` repeats the list. The first window of an episode has no loads (the callbacks do not exist yet), and `loads=` count only loads after the flush.

### 3.4 Stop [O]

`action=stop` finds `qemu_plugin_runctl_event` with `dlsym` (as `pc_gate_trace`) and calls it once, kind `fault`, name `loop_watch`, with the total icount, the PC of the block and `n_insns - 1` as tail, after the episode has lasted `stop_after` windows (default 1). Without that call in QEMU the plugin refuses to load with `action=stop`.

## 4. Results

### 4.1 AP reference cold runs (E9478 command, `--until G7_open_screen_i`)

| Run | Plugin | Wall | Result |
| --- | --- | --- | --- |
| `val-off1`, `val-off2` (concurrent) | none | 126.7 s, 126.9 s | reference: 26,920,034,784 ns / 13,149,742,544 / `0x7f532930c8` |
| `val-on1`, `val-on2` (concurrent) | `loop_watch` default | 138.2 s, 138.2 s | `on2` reference; `on1` second trajectory 26,918,698,888 ns / 13,116,356,579 / `0x7f3eae80c8` (E9493) |
| `v2-on1`, `v2-on2` (concurrent, final binary `lw-4c4009b7`) | `loop_watch` default | 135.1 s, 134.4 s | both reference; 9 episodes each |
| `v2-off1`, `v2-off2` (concurrent, final binary) | none | 125.5 s, 125.4 s | both reference |
| `ref-off` (first pair, other plugin build) | none | 155.9 s | reference |
| `ref-on`, `ref-on2`, `ref-on3` | `loop_watch` (default cover 99; cover 80; `w=2M,cover=95,k=4`) | 162.3 s, 201.3 s, 260.5 s | all three: second trajectory |

Detections in `val-on2` (the same 9 episodes in `v2-on1`/`v2-on2`): 9 episodes, 231 spin windows of 261 (`SUMMARY windows=261 spin_windows=231 episodes=9 reported=9`, 370,796 blocks in the table). The first SPIN line (registers shortened):

```
SPIN id=1 vcpu=0 icount=438062937 vcpu_insns=350000022 start_icount=388062931 win_insns=50000006 cover=94.41 pc=0xffffff80080fa288 wall_ns=3415815345 tbs=0xffffff80080fa288/15:1025395,0xffffff800055e8f0/8:1026188,0xffffff8000558490/6:1026417,0xffffff800055e910/5:1026528,0xffffff80080fa188/4:1026692,0xffffff80005584a8/4:1026663,0xffffff80080fa1c8/2:1026987,0xffffff8000558488/2:1026922 regs=regset=aarch64 cpsr=0x80000145,x0=0xffff8b32,x1=0xffffff8008eb3b90,x2=0xffffff8008686980,x3=0x3b9ac9ff,...
LEAVE id=1 vcpu=0 icount=1972018224 reason=exit windows=30 loop_insns=1474288031 duration_insns=1583955293 loads=off
```

`x2 = 0xffffff8008686980` is the address of `jiffies` that E9490 found as the polled item; `x3 = 0x3b9ac9ff` is 999,999,999 (one below the 1e9 constant of the loop). The plugin shows the loop and its inputs in registers without any prior knowledge [O]. `loop_insns` is 77 to 93 % of `duration_insns` in the five episodes read.

An allowlist run (`allow=0xffffff80082702ec:0xffffff8008642688:0xffffff800810ffb4`, `w=2M`, 0.1 s guest): `SUMMARY episodes=1 reported=0 allowlisted=1`.

### 4.2 Stop and polled addresses (AP, 20 s guest budget, cold)

`w=2M,cover=95,k=4,action=stop`: `SPIN` at total icount 8,000,079 on `0xffffff80082702ec/4`, `0xffffff8008641288/5`, `0xffffff800864127c/3` and `0xffffff8008175f8c/22`, then `EVENT name=loop_watch kind=fault ... via=runctl`; `summary.json` verdict `fault`, event `loop_watch`, guest 15,995,994 ns. With `mem=16,stop_after=3`: `POLL ... loads=0xffffff8008683ca8/16:404` (a 16-byte stack load) and the stop at window 3 (verdict `fault`, guest 23,996,004 ns, one TB-cache flush).

### 4.3 Trajectory probe (3 ms guest, `--budget 0.003`, no gates, two concurrent runs per round)

Third UART line `[0.000065]` (reference) or `[0.000066]` (second trajectory): plugin-less 4 of 6 and 2 of 6; `loop_watch` 3 of 6 and 3 of 6. The split exists without the plugin; the numbers do not show an effect of it [O]; six runs per arm cannot exclude a small one [U].

### 4.4 CP-only runs (`a6700_cp_run --icount --loop-watch w=5M|20M,k=4,mem=16`, 2 s and 12 s guest)

`cp1`: `SPIN id=1 vcpu=1 ... pc=0x5dbdd8 tbs=0x5dbdd8/6,0x5dbdc8/4,0x5dbdf0/3,0x5dc430/10 regs=regset=aarch32-unavailable(xregs-stale) cpsr=0x8000009f`, `POLL loads=0x1b15fe8/4:720185,0x1b27fe8/4:529872,0x1b03fe8/4:405618,0x19dbac8/4:8237`. `cp2` (12 s): the same loop of vCPU 1 until the end (42 episode windows of 20 M, 0.84 G own instructions) and a second episode on vCPU 0 at `0x5fb430` with 249 windows. The CP runs end at guest 2 s and 12 s with verdict `budget`.

## 5. Failures and limits

- **Not zero-overhead.** +9 % wall at 50 M windows; the cost grows as the window shrinks (`w=2M`: 260.5 s against 201.3 s at 50 M in one concurrent pair) [O, noisy]. Memory: about 16 bytes plus a scoreboard per distinct block (371 k blocks in the AP boot).
- **Resolution** is one window. A loop shorter than a window and interleaved with other code stays below `cover`; a legitimate hot loop (memcpy, decompression) is reported as a spin; `allow=` is the remedy.
- **`mem=N` is not free of side effects on the host side**: a TB-cache flush per new episode (at most 4). Guest-visible determinism with `mem` was not compared on a G7 run [U]; the stop runs of 4.2 are the only `mem` runs on the AP.
- **First loads are missed** (callbacks exist only after the flush), and only loads are observed, not stores. Addresses are virtual.
- **AArch32 registers** are not available through the plugin API (section 1.6); the polled addresses are the substitute.
- **The CP loop of E9492/E9495 (`0xBD7C3C`) was not reached** by the CP-only runs; a co-sim run was not made (the harness is being changed by other agents). The runner flags work through the harness via `--ap-extra/--cp-extra` [I, not run].
- Total icount is the sum over all vCPUs; `duration_insns` of a CP episode therefore counts the other cores' instructions too.
- On the first binary (no E9498 patch) 4 of 5 plugin runs and 0 of 3 plugin-less runs at G7 hit the E9493 second trajectory; the 3 ms probe shows the split without the plugin as well. On the final binary 4 of 4 runs are the reference. Whether the plugin changes the guest on a binary without the E9498 fix is therefore only an inference from E9498 [I].

## 6. Next boundary

1. A co-sim run with `--cp-extra "--loop-watch w=20M,mem=16"` to record the polled addresses of the `0xBD7C3C` loop (expected `0xF5500000`/`0xF5510000` per E9495).
2. A guest-visible determinism comparison of `mem=N` runs against plugin-less runs on a ladder-based AP run (fast).
3. Feed `SPIN` PCs into `spin_ff` specs (E9491) and into the model backlog (E9495).

## 7. Commands

```sh
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/lw-e9501
export QBIN=~/qemu-a6700-build/bins/lw-2a09c4b9/qemu-system-aarch64
$A6400_VENV/bin/python -m tools.research.a6700_run ~/a6700-runs/e9501-val-on2 --runctl --cold "E9501 validation" \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --until G7_open_screen_i --budget 60 --max-wall 1800 --loop-watch
$A6400_VENV/bin/python -m tools.research.a6700_cp_run ~/a6700-runs/e9501-cp2 --budget 12 --max-wall 240 --icount \
  --loop-watch w=20M,k=4,mem=16
```

Focused tests: `python -m unittest tests.test_a6700_loop_watch tests.test_a6700_run tests.test_a6700_cp_run tests.test_a6700_runctl_run -q` (Windows 116 tests OK with `test_a6700_speed_patches`, WSL 111 OK).
