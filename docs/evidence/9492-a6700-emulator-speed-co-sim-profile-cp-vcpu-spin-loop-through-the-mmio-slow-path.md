# E9492 - ILCE-6700 emulator speed, co-sim: the CP process is the cost; one CP vCPU spins in a two-instruction loop through the MMIO slow path

Date: 2026-12-02. Scope: measure where the wall time of the lockstep AP+CP co-simulation goes. Profile only; nothing was changed. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. Answer

1. **[O] A co-sim epoch (1 ms guest on both sides) costs 30 to 42 ms of wall time**, steady from the first seconds. That is 30 to 42 s per guest second, not 60 s on this host.
2. **[O] The CP QEMU's vCPU thread is 83 % of the wall time** (197.9 s user of 238 s). The AP vCPU thread is 9 %, the two QMP threads 6 % each, the Python harness about 21 % of one CPU. The lockstep transport is not the bottleneck: the harness spends 1.1 to 1.3 ms per epoch at the boundary.
3. **[O] 80 % of the CP's instructions are one two-block loop** at `0xBD7C3C` in the CP application: `ldr r1,[r2] ; cmp r1,r4 ; str r1,[r0] ; blo 0xBD7C3C`. vCPU 1 enters it at guest 0.34 s and never leaves it in the runs observed.
4. **[O] Each iteration is expensive on the host.** Only 4.5 % of the CP vCPU thread's time is translated code. The rest is the path for a device access in the middle of a block under `-icount` (unwind, retranslate, `longjmp`), MMIO dispatch, and 13.4 % in `cp_unmapped_read`, whose first-seen list of 64 entries is full and is scanned linearly on every unmapped read.
5. **[I] Whether the loop is correct firmware behaviour is the first question.** The registers hold loader-stage values (section 4.3). If the loop waits for a device value that the CP model never supplies, the fix is a contract, not a speed-up. If it is a legitimate poll, the exact fast-forward of E9491 applies to it.

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host, binaries | as E9490 section 2; runs used `bins/e9490-ff-5eaf870d` with no `spin_ff` plugin |
| Harness | `tools.research.a6700_link_harness` lockstep, 1 ms quanta, working tree of 2026-12-02 |
| CP options | the recorded co-sim set: caminit-overlay Backup, `--mmio-stop off`, camtdl 5 / tdlaif 3, OSPI model and flash, DRAM window, idt_cam preload, bell-out, peer-pull, peer-pull-split |
| Read-only reference | another agent's run `e9465-r2` (its `harness.log` and `ps` only) |

## 3. Results [O]

### 3.1 Epoch cost

| Run | Guest time | Wall | Per epoch |
| --- | --- | --- | --- |
| `e9465-r2` (other agent, read-only) | 39.999 s | 1673.6 s | 41.8 ms |
| `co2` (mine, perf on both processes) | 8 s | 238 s | 29.8 ms |

In `e9465-r2` both guests execute instructions for the whole time: AP icount 19.80 G and CP icount 20.00 G in 40 s at 2 ns per instruction.

### 3.2 CPU time by thread (`co2`)

| Thread | User | System |
| --- | --- | --- |
| CP vCPU (TCG) | 197.9 s | 1.7 s |
| AP vCPU (TCG) | 17.2 s | 3.4 s |
| AP QMP I/O thread | 6.3 s | 9.4 s |
| CP QMP I/O thread | 6.1 s | 8.9 s |
| AP and CP main threads | about 7 s each | |

### 3.3 CP vCPU thread profile (`co2`, user space)

Translated guest code 4.5 %; `cp_unmapped_read` 13.4 %; `tb_tc_cmp` (search of the translation-block tree by host PC) 10.3 %; the remainder is spread over `cpu_restore_state`, `cpu_unwind_state_data`, `cpu_io_recompile`, `siglongjmp`, `do_ld_mmio_beN`, memory-region dispatch and big-QEMU-lock acquire and release.

### 3.4 The loop (`co3`, hot-block plugin on the CP, 2 guest s)

Blocks `0xBD7C3C` and `0xBD7C3E` ran about 199.5 M times each, about 80 % of the 1 G CP instructions of the run. A dump gate at the loop head (`co5`) shows vCPU 1 there from icount 172,124,609 (guest 0.34 s) with `r0 = 0x00108000`, `r1 = 0xFF`, `r2 = 0xFE0494F8`, `r4 = 0xFE005000`, `r5 = 0x13`, `r6 = 0x73`. The plugin's memory read at `0xFE0494F8` returns `0xE11F8052`.

## 4. Interpretation

1. **[I] The loop as written is a copy or scan** that stores what it loads while the loaded value is below `r4`. With constant `r0` and `r2` it re-reads one address. Which of the two accesses is the device access, and what value would end the loop, is [U]; the gate did not capture the block that precedes the loop.
2. **[I] Fixing or fast-forwarding this loop is worth up to five times on co-sim**, because the loop is 80 % of the CP instructions and the CP is 83 % of the wall time, and each of its iterations is far more expensive than ordinary code.
3. **[I] Memoising the first-seen list** (a flag once the list is full, or a hash) would remove 13.4 % of the CP vCPU time without changing any output. The file is shared with other agents and was not edited.
4. **[I] The lockstep transport costs about 25 %** (two QMP threads, harness). It becomes the next limit once the CP loop is gone; larger quanta would change the interleaving and are guest-visible.

## 5. Failures and limits

- **[O] The harness did not exit after its verdict in two of four runs** (`co2`, `co5`): the CP QEMU kept running after the AP budget stop, and in `co5` the verdict line came about 200 s late. Both were stopped with SIGTERM to the harness. Cause [U].
- **[O] Run `co1` stopped at epoch 334 with `cp-unmapped`** because it lacked the recorded CP options; it is not used above.
- The profile covers the first 8 guest seconds from cold. `e9465-r2` shows the same epoch cost band over 40 s, so the state is steady [I].
- `perf` sampled user space only; the QMP threads' system time is from `/proc`.
- No identity is defined for co-sim runs here; none was compared.

## 6. Next boundary

1. Decode the loop: gate the caller of `0xBD7C3C` on vCPU 1 with a register dump, and log the MMIO address the loop touches. Decide contract or poll.
2. If it is a poll: a `spin_ff` spec for it (the loop reads one location; the key is that location's device state, which needs a device-side "unchanged" proof).
3. Propose the first-seen memoisation to the owner of `sony-a6700-cp.c`.
4. Find why the harness outlives its verdict.

## 7. Commands

```sh
# ~/a6700-runs/e9490-tools/cosim.sh NAME SECONDS  (wraps the harness with the option set of section 2)
$A6400_VENV/bin/python -m tools.research.a6700_link_harness ~/a6700-runs/e9490-<name> --lockstep ... --budget 8
perf record -F 999 -p <ap qemu pid> -o co2.ap.perf.data
perf record -F 999 -p <cp qemu pid> -o co2.cp.perf.data
```

After the runs `ps` showed no QEMU, harness or perf process of this record; the other agent's `e9465` processes were not touched.
