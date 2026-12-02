# E9490 - ILCE-6700 emulator speed, AP-only: where the wall time of a cold boot goes; eMMC base image off the 9P mount and one SD media check per block

Date: 2026-12-02. Scope: measure where the host time of the reference cold AP boot to `G7_open_screen_i` goes on the Windows/WSL host of E9478, rank speed-ups, and validate the cheap ones against the E9463/E9478 identity (guest 26,920,034,784 ns, icount 13,149,742,544, pc `0x7f532930c8`). The exact fast-forward of the hot guest loop is E9491, the co-sim profile is E9492, and a residual cold-boot divergence seen during these runs is E9493. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Answer

1. **[O] The guest is never idle, and 83 % of its instructions are one busy-wait loop.** Of 13,149,742,544 executed instructions, about 10.97 G (233.3 M iterations of 47 instructions) are the SD-clock wait of the camera's eMMC driver `emmc.ko`. The loop at `0xffffff8000558488` polls `jiffies` through `jiffies_to_timespec64` until 5e9 / clock-Hz ns have passed (12.5 us at 400 kHz). `jiffies` has 10 ms steps (HZ 100), so each call spins until the next tick: about 214 calls per guest second, about 5 ms each. Virtual time is 97.7 % executed instructions (13.15 G x 2 ns of 26.92 s).
2. **[I] "5 times slower than real time" is mostly this loop.** The boot is bound by guest time, not by work: with `-icount shift=2` (opt-in experiment, half the virtual CPU speed) G7 arrives at guest 29.88 s with 7.28 G instructions, 45 % fewer for 11 % more guest time. A linear fit over the two runs gives about 1.5 G instructions of work and about 24 s of timed waiting [I, two points].
3. **[O] On this host a third of the wall time was not CPU time at all.** The eMMC overlay's backing image sat on the `/mnt/c` 9P mount. The vCPU thread was on a CPU for only 58 to 64 % of the run; the rest it waited for 512-byte synchronous reads.
4. **[O] Two cheap wins keep the identity.** Backing image on ext4 (`A6700_EMMC`, no code change): 133.2 to 140.8 s becomes 91.6 to 92.9 s. One SD media check per block instead of per byte (`patch_sd_inserted_fast.py`): 91.7 s becomes 75.3 to 78.2 s. Both reach the reference identity.
5. **[O] After that, TB lookup is the largest user-time cost (41 % of the vCPU thread)**, because every iteration of the wait loop crosses nine translation blocks in three code pages. E9491 removes the loop's instructions exactly and brings the same run to 58 s.

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host | Windows 11 with WSL2 Debian 13, kernel 6.18.58.1-microsoft-standard-WSL2, AMD Ryzen 7 5800X3D, 16 CPUs in WSL (E9478 host) |
| Reference binary | `bins/wsl-det-5a2f33eb`, SHA-256 `5a2f33ebf7413c385ea6f7f000121bde480d5ba4dbf62f4ca62bdb9d96ea0a60` (E9478) |
| Private tree | `~/qemu-a6700-build/perf-e9490/qemu-11.1.4`, cloned from `~/qemu-a6700-build/src/qemu-11.1.4` by `build_qemu.sh`; repository HEAD `7359bc97` plus the working tree of 2026-12-02 (`sony-a6700.c` `15520bfd`, `sony-a6700-cp.c` `48c163a8`) |
| `e9490-base-3c316f94` | unmodified build of that tree, SHA-256 `3c316f946e904dddda97d979727d3e1316420f507f17531add8710734d085fa5` |
| `e9490-sd-b8d32cbc` | plus `patch_sd_inserted_fast.py` (SHA-256 prefix `3cb71878`), SHA-256 `b8d32cbc695f9732dab7b51ea7cffa785061e18db6ed5651e8c7b74647732582` |
| Gate plugin | `libpc_gate_trace.so` `8d64b391...` (same bytes as the E9478 plugin) |
| Build configuration | QEMU's default: `-O2 -g`, `CONFIG_DEBUG_TCG` off, plugins on, no `io_uring`, no LTO [O `config-host.h`, `compile_commands.json`] |
| eMMC base | `artifacts/a6700-boot/emmc-full.img`, 4 GiB, SHA-256 `a3552784...cdd36d`; ext4 copy at `~/a6700-runs/e9490-inputs/emmc-full.img` (same hash) |
| Machine options / gates | `artifacts/a6700-boot/h28-base-opts.txt`, `gates/e9401_appfw_gates.txt` (as E9463, E9478) |
| Kernel / initrd | `vmlinux.bin` `bf878384`, `initrd.img` `76e56da1` (holds `emmc.ko`, vermagic `4.9.337-scel+ SMP preempt mod_unload aarch64`) |
| Profilers | `perf` 6.12.118 and `strace` 6.13 unpacked from Debian packages into `~/tools/root` with `apt download` and `dpkg -x` (no root). `perf` samples user space only (`perf_event_paranoid` 2). Attaching `strace` or `gdb` to a running process is refused (ptrace scope), so `strace` ran as the launcher of QEMU |
| Run directories | `~/a6700-runs/e9490-*` (ext4); helper scripts and perf data in `~/a6700-runs/e9490-tools/` |

## 3. Method

- Every run is the E9478 command (section 8), observer-free (runctl, no gdb, no HMP). `perf record -F 999 -p <qemu>` was attached to some runs; it samples and does not stop the guest. Runs with perf are marked.
- Per-thread CPU time comes from `/proc/<pid>/task/*/stat` (user and system ticks) read once per second until the process ends.
- The hot guest code was found with QEMU's own `contrib/plugins/libhotblocks.so` (inline counters) as a second plugin, and identified with dump gates of `pc_gate_trace` (`regs=`, `deref=`). Both are instrumentation only; run `hot1` with the hot-block plugin reached the reference identity [O].
- Experiments that change guest-visible behaviour (`shift=2`) went through a launcher script that rewrites the `-icount` argument. No runner or machine source was changed.

## 4. Results

### 4.1 Wall time and identity [O]

| Run | Binary | Change | Wall | vCPU thread user / sys | Identity |
| --- | --- | --- | --- | --- | --- |
| `winsmoke-c1` (E9478) | `5a2f33eb` | none (base image on `/mnt/c`) | 133.2 s | not recorded | reference |
| `b1` (perf for 60 s) | `5a2f33eb` | none | 140.8 s | not recorded | reference |
| `b2` (perf) | `5a2f33eb` | none | 149.1 s | 67 s CPU at 115 s (`ps`) | reference |
| `e1` | `5a2f33eb` | base image on ext4 | 92.9 s | not split | reference |
| `p0`, `p0s` (concurrent) | `3c316f94` | base image on ext4 | 91.6 s, 91.8 s | 64.3 s / 16.3 s | reference |
| `p1b` | `b8d32cbc` | plus SD patch | 78.2 s | 50.6 s / 16.3 s | reference |
| `f0` | `5eaf870d` (E9491 binary, plugin off) | plus SD patch | 75.3 s | 48.7 s / 15.4 s | reference |
| `p1` (perf) | `b8d32cbc` | plus SD patch | 89.0 s | 55.0 s / 19.6 s | **other** (E9493) |
| `sh2` | `b8d32cbc` | `-icount shift=2` (experiment) | 67.9 s | 39.6 s / 16.8 s | 29,881,915,060 ns / 7,278,626,654 (not comparable by design) |

"Reference" is guest 26,920,034,784 ns, icount 13,149,742,544, vcpu 0, pc `0x7f532930c8`.

### 4.2 Where the time went before any change (`b2`, `5a2f33eb`, 9P base image) [O]

- Thread CPU share of wall time near the end of the run: vCPU thread 57.7 %, two thread-pool workers 8.3 % and 8.4 %, `IO mon_iothread` 5.3 %, main thread 1.4 %. The vCPU thread made 229,208 voluntary context switches and the workers about 400,000.
- System calls of the process: 5.17 M writes for 50.9 MB (about 10 bytes each: eventfd notifications) and 0.70 M reads for 136 MB.
- User-time profile of the vCPU thread (258 k samples, user space only):

| Share of vCPU thread | Cost |
| --- | --- |
| 31.0 % | TB lookup for indirect and cross-page jumps (`helper_lookup_tb_ptr`, `arm_get_tb_cpu_state`, `qht_lookup_custom`) |
| 22.7 % | SD card model, block layer and coroutines (`qemu_aio_coroutine_enter`, `bdrv_co_is_inserted`, `blk_is_inserted`, `coroutine_trampoline`, `sd_read_data`) |
| 15.0 % | translated guest code |
| 5.7 % | translation (TCG code generation) |
| 5.2 % | GIC, interrupts, timers, exception entry |
| 3.8 % | softmmu TLB and page walks |
| 3.0 % | PL330 DMA model |
| 2.8 % | MMIO dispatch |
| 0.2 % | a6700 machine models; the gate plugin is 0.04 % of all samples |

### 4.3 After both cheap wins (`p1`, `b8d32cbc`) [O]

TB lookup 41.0 %, translated guest code 20 to 25 %, translation 7.7 %, interrupts and timers 5.9 %, softmmu 5.3 %, PL330 4.2 %, SD and block layer 3.7 %, MMIO dispatch 3.6 %. Inside `helper_lookup_tb_ptr`, 10,605 of about 25,000 samples sit on the instruction after a 16-byte load of the just-written state block (`movdqa (%rsp),%xmm0`), a store-forwarding stall of this GCC 14 build on Zen 3 [I].

### 4.4 System calls of one full boot (`s1`, `3c316f94` under `strace -f -c`, identity reference, 1054 s wall under strace) [O]

6,506,537 `write`, 2,415,096 `read`, 2,415,072 `ppoll`, 1,069,060 `futex`, 247,952 `pread64`. That is about 26 eventfd writes and 10 `ppoll` calls per 512-byte block read: each synchronous `blk_pread` of the SD model goes through the thread pool.

### 4.5 The hot loop [O]

Hot-block counts of `hot1` (`b8d32cbc`, reference identity), nine blocks with 233.1 to 233.4 M executions each:

| Block | Instructions | Code |
| --- | --- | --- |
| `0xffffff8000558488` | 2 | `emmc.ko`: `add x0,x29,#0x30 ; bl 0xffffff800055e8f0` (loop head) |
| `0xffffff800055e8f0` | 8 | `emmc.ko`: load `*(u64 *)0xffffff8008686980` (`jiffies`), `bl jiffies_to_timespec64` |
| `0xffffff80080fa288` | 15 | kernel `jiffies_to_timespec64` (10,000,000 ns per jiffy) |
| `0xffffff800055e910` | 5 | `emmc.ko`: store the time, return |
| `0xffffff8000558490` | 6 | `emmc.ko`: subtract the start time, `bl set_normalized_timespec` |
| `0xffffff80080fa188`, `...1b0`, `...1c8` | 4, 1, 2 | kernel `set_normalized_timespec` |
| `0xffffff80005584a8` | 4 | `emmc.ko`: `madd x0,sec,x20,nsec ; cmp x0,x19 ; b.lt 0xffffff8000558488` |

- The caller computes `x19 = 5,000,000,000 / clock` just before the loop (`0xffffff8000558474..84`); the first call has clock 400,000 and `x19 = 12,500`.
- The function is in the module file found in `initrd.img` at offset `0x2f0400` (strings `emmc_blk_*`, `cryptEmmc_*`, "eMMC clock is in off status, enable it before sending command!").
- In run `hot2` (3 s budget) the time getter was called 1,049 times more than the loop head ran (18,370,027 against 18,368,978) between guest 0.55 s and 3.0 s. With two getter calls outside the loop per wait that is about 525 waits in 2.45 s [I].

## 5. Ranked speed-ups

| # | Candidate | Gain on the G7 cold boot | Risk | Status |
| --- | --- | --- | --- | --- |
| 1 | Snapshot ladder (E9396, E9463): start from a rung | E9463: 51.9 s cold against 8.9 s loaded from `appfw-G1` on macOS | none; exists | not measured here [O E9463] |
| 2 | Exact fast-forward of the `emmc.ko` wait loop (E9491) | 75 to 78 s becomes 58 s; removes 10.9 G of 13.15 G instructions | none found: identity holds in 3 of 3 runs on the reference trajectory | opt-in plugin, validated |
| 3 | eMMC base image on the Linux file system, not `/mnt/c` | 133 to 141 s becomes 92 s (WSL only; macOS is unaffected) | none: same bytes; rung identities name the backing file | validated; `A6700_EMMC` exists |
| 4 | One SD media check per block (`patch_sd_inserted_fast.py`) | 92 s becomes 75 to 78 s | none while no card is ejected inside a block transfer | validated; default-safe |
| 5 | SD read cache or `aio=io_uring`: fewer thread-pool round trips | up to the 15 s system time and about 11 s blocked time of the 58 s run [I] | cache: must be dropped on every write and on `loadvm`; `io_uring` needs `liburing-dev` (root) | not built [U] |
| 6 | Model the hardware fact that makes the driver wait a tick per command | removes the 24 s of timed waiting from guest time [I] | contract work; whether the real camera waits the same way is [U] | not started |
| 7 | Larger `-icount` shift | `shift=2`: 78 s becomes 68 s | guest-visible: halves the CPU speed the guest sees; identity cannot hold | experiment only |
| 8 | MTTCG (`A6700_MTTCG=1`) | not measured | no deterministic clock; C02/H01: SMP without icount corrupts guest pages | rejected |
| 9 | Fix the store-forwarding stall in `helper_lookup_tb_ptr`; `-O3`, `-march=native`, LTO | at most part of the 41 % lookup share; that share falls to 12.8 % once #2 is on | none for the guest | not built [U] |
| 10 | Gate plugin off, less model logging | none: 0.04 % of samples; `model.log` is 65 kB per run | - | measured, no gain [O-neg] |

## 6. Failures and limits

- **[O] One run with the SD patch (`p1`, perf attached) reached another identity** (26,918,698,888 ns / 13,116,356,579). The repeat without perf (`p1b`) and the control `f0` reached the reference. The divergence starts before the first eMMC access; see E9493. It is not an effect of the patch [I].
- **[O] `perf` could not sample kernel time** (`perf_event_paranoid` 2). System time is from `/proc` only; its split by system call is from one `strace` run that was 11 times slower.
- **[U] Whether the real camera spends the same time in the wait loop.** The loop and its `jiffies` time source are firmware facts [O]; what makes the driver enter it about 214 times per second (clock gating per command, a status bit the SDHCI model never sets) was not decoded.
- **[A] The profile shares are for one trajectory** (cold boot to G7 with the h28 options). Later phases and other option sets were not profiled.
- The compiler-flag candidates (#9) and the SD read cache (#5) were not built.
- Wall times on this host vary with other agents' QEMU runs; pairs that are compared ran under the same conditions (`p0`/`p0s` concurrent, `f0` concurrent with a second run).

## 7. Next boundary

1. Adopt #3 and #4 as defaults (section 5); rebuild the WSL-local ladder on the new binary.
2. Decode why `emmc.ko` enters the clock wait per command (#6): the caller of `0xffffff8000558470` and the SDHCI clock-control bits it reads.
3. Build #5 only if the remaining 26 s of system and blocked time matter after E9491.

## 8. Commands

```sh
# reference cold run (helper ~/a6700-runs/e9490-tools/cold.sh NAME; QBIN and A6700_EMMC from the environment)
$A6400_VENV/bin/python -m tools.research.a6700_run ~/a6700-runs/e9490-<name> --runctl \
  --cold "E9490 emulator speed profile (<name>)" \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" \
  --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --until G7_open_screen_i --budget 60 --max-wall 1800 [--pc-gate-plugin <bins dir>/libpc_gate_trace.so]

# base image on ext4
cp --sparse=always artifacts/a6700-boot/emmc-full.img ~/a6700-runs/e9490-inputs/emmc-full.img
export A6700_EMMC=$HOME/a6700-runs/e9490-inputs/emmc-full.img

# private tree and SD patch
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/perf-e9490
python3 emulators/qemu-a6700/patch_sd_inserted_fast.py ~/qemu-a6700-build/perf-e9490/qemu-11.1.4
ninja -C ~/qemu-a6700-build/perf-e9490/qemu-11.1.4/build qemu-system-aarch64

# profile and hot blocks
perf record -F 999 -p <qemu pid> -o <name>.perf.data
... -plugin libhotblocks.so,inline=on,limit=40 -d plugin -D hot1.log     # appended by the launcher script
```

Focused tests: `python -m unittest tests.test_a6700_speed_patches -q` (5 tests, OK). After the runs `ps` showed no QEMU, runner, perf or strace process of this record.
