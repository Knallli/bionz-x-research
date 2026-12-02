# E9505 - ILCE-6700 emulator speed: `loop_watch action=ff`, a generic exact skip of time-only wait loops proven at run time, identity kept, 73.7 s to 68.5 s

Date: 2026-12-02. Scope: make the E9491 skip generic. E9491 needed a hand-written spec: a key, code hashes and an instruction count. This record adds an opt-in mode to the E9501 `loop_watch` plugin that finds the loop itself and proves at run time that skipping it is exact, then validates the mode against the E9463/E9478 identity. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. Answer

1. **[O] `--loop-watch action=ff,stores=fixpoint,ram=<ranges>` reaches the reference identity in 3 of 3 runs** (guest 26,920,034,784 ns, icount 13,149,742,544, vcpu 0, pc `0x7f532930c8`). The plugin logs of the three runs are byte-identical apart from wall-clock fields.
2. **[O] Wall time on the same binary:**

   | Mode | Wall time |
   | --- | --- |
   | plugin off | 73.7 / 74.0 s |
   | `action=report` | 81.6 / 84.3 s |
   | **`action=ff`** | **68.5 to 68.7 s** |
   | E9491 `spin_ff` | 58.7 / 58.8 s |

   The mode skipped 10,695,190,280 instructions (81.3 % of the run) in 701,778 skips. `spin_ff` skips 10,917,517,388.
3. **[O] The eMMC wait loop of E9490 is skipped generically, with no knowledge of the loop.** Its stores are allowed by the fixpoint rule (section 3.2). Under the strict rule `stores=none` the same loop is refused with `reason=store` at its stack slot `0xffffff8008eb3b90`. That refusal is correct, because the loop does store: it rewrites its time struct on the stack in every iteration.
4. **[O] Refusals seen:**

   | Reason | Where |
   | --- | --- |
   | `store` | eMMC loop under `stores=none` |
   | `outside-ram-ranges` | user-space loops whose stack lies outside `ram=` |
   | `regs-change` | the same user loops once `ram=` covers them: they make progress, so they are not time-only |
   | `insn-class` (system register) | a user loop, with plugin v1 |
   | `path` / `slice-crossed` / `fixpoint-pending` | per iteration, inside skipped loops |

   **[U]** No AArch64 MMIO poll loop occurs before G7, so the `mmio` refusal and the `mmio=` allowlist were not exercised at run time.
5. **[O] Everything is opt-in.** The default action stays `report`. `ff` needs `ram=`. The new QEMU call `qemu_plugin_icount_slice` is a read-only query and does nothing unless a plugin calls it.

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host, reference, inputs | as E9490/E9491, eMMC base `e9490-inputs/emmc-full.img` SHA-256 `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` (re-checked after the runs) |
| QEMU source | private tree `~/qemu-a6700-build/ff-e9505` (QEMU 11.1.4, `install_machine.sh` with `patch_sd_inserted_fast.py` and `patch_plugin_icount_ff.py`) |
| QEMU patch | `emulators/qemu-a6700/patch_plugin_icount_ff.py`, SHA-256 `54b12e7f0fad0ef51168a562f227bbc2ba1c9d098cb4a6ffd01ffbe123d02359` (E9491 call plus the slice query) |
| Plugin source | `emulators/qemu-a6700/tools/loop_watch.c`, SHA-256 `e30eb7997f4ec712abb85e749ab55b1182e6629f0862047001cd2e9aed40bcfb` |
| Binary | `qemu-system-aarch64` SHA-256 `f0e35a9ed4484843e349a47bea5b70ff08306e009a8e7819de7ed09ca6c653e8`, frozen four times with the same binary |
| Final freeze | `bins/ff4-e9505-f0e35a9e` + `artifacts/a6700-boot/plugins/ff4-e9505-f0e35a9e/libloop_watch.so` SHA-256 `08750ab6abeeb2043434e15e497d43220930ea78bcf032d4948a639441d3c784` |
| Superseded plugin freezes | `ff-e9505-f0e35a9e` v1 `8bf424f5...`, `ff2-e9505-f0e35a9e` v2 `f73f6aee...`, `ff3-e9505-f0e35a9e` v3 `e01eaf64...` (section 5) |
| Runner | `tools/research/a6700_runctl_run.py` (`parse_loop_watch_spec`, `loop_watch_summary`); `bins/current` not changed |

## 3. Mechanism

### 3.1 `qemu_plugin_icount_slice(&executed, &left, &guest_ns, &exit_pending)` [O source]

The call is added to `plugins/api.c` by `patch_plugin_icount_ff.py`. It is valid in a vCPU thread under `-icount` and returns false otherwise. It reports the following:

- **`executed`**: the instructions executed in the current round-robin slice, `icount_budget - (u16.low + icount_extra)`.
- **`left`**: what is left of the slice.
- **`guest_ns`**: the virtual clock at this instruction, `bias + ((qemu_icount + executed) << shift)`, read under the `vm_clock` seqlock. `icount_get()` cannot be used because it aborts with "Bad icount read" outside an I/O instruction.
- **`exit_pending`**: true when `u16.high != 0`, that is, when an exit or interrupt is pending.

The patch is idempotent. It refuses a partially patched tree, and on a tree that already has the E9491 call it adds only the slice query.

### 3.2 Conditions checked at run time [O source]

The plugin arms an episode when the E9501 detector reports a spin.

- **Head:** the block with the largest instruction share of the window.
- **Set:** the head, plus the most executed blocks that have at least a quarter of the head's executions, at most `ffset` (32). Blocks beyond `ffset` are dropped.
- **Arming:** one TB-cache flush. The retranslated blocks of the set get an inline instruction counter and a load/store callback that receives the value. The head also gets an instruction callback with register access.
- **Iteration:** the code between two hits of the head on one vCPU.

A skip at a head hit needs all of the following.

| Task condition | Check in the plugin | Refusal |
| --- | --- | --- |
| C1 side-effect free | `stores=none`: no store at all. `stores=fixpoint`: stores are allowed only inside a proven fixpoint. Iterations k and k+1 have the identical ordered access list A = (load or store, va, size, value), so every store rewrites the value it already held, and the registers at both ends of iteration k+1 are equal. Each iteration also runs only armed blocks with no refused instruction class (system class other than NOP/CSDB/DSB/DMB/ISB, exception generation, exclusive/ordered, CAS, LSE atomics, SVE/SME, MTE), the code hash is unchanged, and at most 256 accesses are logged. | `store`, `fixpoint-pending`, `path`, `insn-class`, `acclog-full`, `regs-change` |
| C2 RAM or time-stable MMIO only | `qemu_plugin_get_hwaddr` for every access. An I/O access is refused unless its page is in `mmio=` and it is a load. A RAM access must lie inside `ram=` (VA ranges). Before arming, a stack pointer outside `ram=` refuses the loop. | `mmio`, `outside-ram-ranges` |
| C3 nobody else changes the polled RAM | Iterations k, k+1 and the hit h_{k+2} all lie in the same `-icount` slice of one vCPU (round-robin TCG: no other vCPU runs inside a slice). DMA is not excluded by the plugin: `ram=` restricts the accepted addresses, and DMA-free ranges are an [A] of the spec author. | `slice-crossed` |
| C4 exit depends only on time; never past an interrupt | The skip takes only whole iterations out of the rest of the slice (`qemu_plugin_icount_ff(iteration_insns, UINT64_MAX)`). The slice ends at the next virtual-clock deadline, so no timer or interrupt falls inside the skipped part. It is refused when `exit_pending`. An AArch32 vCPU (cpsr nRW) is refused because its x registers are stale (E9495). | `exit-pending`, `aarch32` |

Proof sketch [I]:

- If iteration k+1 starts in the same register state as iteration k+2 and performs the same accesses as iteration k, then every location it stores already held the stored value. Memory at the start of iteration k+2 therefore equals memory at the start of k+1.
- Nothing else ran inside the slice (C3), so iteration k+2 repeats k+1 exactly, and by induction so does every later iteration until the slice ends.
- With `stores=none` the access list is not needed: equal registers at both ends of one iteration suffice.

The witness iteration k needs no register snapshot, so the first hit of a slice reads no registers. The registers compared are x0..x30, sp and cpsr; the pc is the head pc by construction. v0..v31, fpsr and fpcr are compared only when the set uses FP/SIMD.

### 3.3 Report [O]

Per skip, `loop_watch.log` gets a positional line `FF <id> <vcpu> <ns0> <ns1> <units> <unit> <rs> <n|f>`:

- `ns0` and `ns1`: guest ns before and after the skip.
- `units × unit`: the skipped instructions.
- `rs`: the read-set index.
- `n|f`: the rule, nostore or fixpoint.

The other lines:

| Line | Content |
| --- | --- |
| `FFSET` | armed set with `dropped=` |
| `FFREAD` | each new read set with its loads and stores (VA/size) |
| `FFREFUSE` | first refusal per reason, with icount and detail |
| `FFSUM` | per episode: skips, skipped insns, first and last ns, short skips, refusal counts per reason |

`SUMMARY` adds `ff_skips`, `ff_skipped_insns`, `ff_episodes_skipped`, `ff_episodes_refused` and `ff_lines`. In `summary.json`, the `loop_watch` block counts FF lines in `ff_skip_lines`, keeps up to 80 `FFSET`/`FFREFUSE`/`FFSUM` lines in `ff` and keeps up to 20 `FFREAD` lines in `ff_reads`. The runner compresses the log to `loop_watch.log.gz`, which is about 2 MB for 700k FF lines.

## 4. Results [O]

Command (WSL, ext4 run directories `~/a6700-runs/e9505-*`, at most 3 concurrent QEMUs):

```
QBIN=~/qemu-a6700-build/bins/ff4-e9505-f0e35a9e/qemu-system-aarch64 A6700_EMMC=~/a6700-runs/e9490-inputs/emmc-full.img \
python -m tools.research.a6700_run ~/a6700-runs/e9505-<name> --runctl --cold "E9505 ..." \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --until G7_open_screen_i --budget 60 --max-wall 1800 \
  --loop-watch action=ff,stores=fixpoint,ram=ffffff8000000000-ffffff8009000000
```

The `ram=` range covers the module area, the kernel image and the start of vmalloc, including the vmapped kernel stacks.

| Run | Binary / plugin | Spec | Wall | Identity |
| --- | --- | --- | --- | --- |
| `e-ff1..3` (3 concurrent) | ff4 / v4 `08750ab6` | `action=ff,stores=fixpoint,ram=ffffff8000000000-ffffff8009000000` | 68.5, 68.6, 68.7 s | reference ×3 |
| `f-wide` | ff4 / v4 | `action=ff,stores=fixpoint,ram=0-ffffffffffffffff` | 72.4 s | reference |
| `f-strict` | ff4 / v4 | `action=ff,ram=ffffff8000000000-ffffff8009000000` (`stores=none`) | 407.0 s | reference |
| `f-rep` | ff4 / v4 | default `report` | 84.3 s | reference |
| `b-off` | ff-e9505 binary, no plugin | - | 74.0 s | reference |
| `b-rep` | ff-e9505 / v1 | default `report` | 81.6 s | reference |
| `b-sff` | ff-e9505 + E9491 `spin_ff` | E9491 spec | 58.8 s | reference |
| `a-ff1..3`, `c-ff1..3`, `d-ff1..3` | v1, v2, v3 | as `e-ff` | 71.7-72.6, ~69.6, ~78.8 s | reference ×9 |

The `f-*` runs were concurrent with each other. The `b-*` runs ran in one batch.

Batch `e` episodes (identical in all three runs):

| Episode | vCPU | Head / set | Result |
| --- | --- | --- | --- |
| 1 | 0 | eMMC loop, head `0xffffff80080fa288`, 9 blocks | armed; the wait moved to vCPU 3 before a hit, 0 skips |
| 2 | 3 | eMMC loop, same 9 blocks | **skipped**: 102,737 skips, 1,370,740,430 insns, guest 1.442-4.433 s |
| 3 | 3 | eMMC loop mixed with user blocks (18 dropped) | **skipped**: 3,912 skips, 48,857,487 insns |
| 4 | 3 | eMMC loop | **skipped**: 595,129 skips, 9,275,592,363 insns, guest 4.550-26.862 s |
| 5 | 0 | user loop head `0x7f8b3b5400` (62 insns) | **refused** `outside-ram-ranges` (`sp=0x7fc4acf650`, at arm) |
| 6 | 0 | user loop head `0x7f70902400` | **refused** `outside-ram-ranges` (`sp=0x7f84a57bb0`, at arm) |

Read set of the eMMC loop as the plugin logged it, with no prior knowledge:

- Loads: the stack time struct at `0xffffff8008eb3b70..0xbe0`, the module literal `0xffffff800055e928` and `jiffies` at `0xffffff8008686980`. This matches the E9491 key by hand.
- Stores: five stack slots, all rewritten with unchanged values.

Inside the skipped episodes the per-iteration refusals are:

- `fixpoint-pending`: the second hit of a slice, when the proof is not yet complete.
- `slice-crossed`.
- `path` and `regs-change`: the first ones are at the exit iteration, which is 36 instructions with 28 in the armed set.

These are why the mode skips 2 % fewer instructions than `spin_ff`, which starts at the second hit of a slice.

Other spec cases:

- **`f-wide` (all of memory as `ram=`):** the user loops are armed and refused with `regs-change`. They make progress (episode 5: 962,302 refusals), so they are not time-only. The eMMC loop is skipped in five episodes (10,582,296,562 insns).
- **`f-strict`:** each eMMC episode is refused with `reason=store va=0xffffff8008eb3b90`, 225 M refusals in all, and nothing is skipped. The wall time is 407 s because the refused loop stays armed (section 6).
- **v1 (`a-ff*`):** a user loop at `0x7fad959480` was refused with `insn-class` (system register).

## 5. Versions [O]

All four plugin versions reached the reference identity. Only v4 is the result of this record; v1-v3 are superseded.

| Version | Change | Wall time |
| --- | --- | --- |
| v1 | head = the set block with the fewest executions; register snapshot at every head hit | 71.7-72.6 s |
| v2 | counters chunked per scoreboard; head callback only on the head; registers only at a hit that closes an in-slice iteration; no pc in the snapshot | about 69.6 s |
| v3 | refusal before arming (instruction class, stack pointer). With `max=16`, 5 of 21 episodes were suppressed and not skipped (4.09 G insns) | 78.8 s |
| v4 | `max` defaults to 256 under `ff`; head = top instruction share; oversized sets are truncated instead of refused | 68.5-68.7 s |

perf on v1 put the remaining cost in the window scan (7.5 %), register reads (about 6.5 %) and memory callbacks (about 3 %).

## 6. Limits

- **[A] DMA.** The plugin cannot see DMA into the polled RAM. `ram=` must name ranges that no device writes while the loop spins. For the range used here (kernel image, modules, vmapped stacks) no DMA is expected. The identity result checks this assumption for this run only.
- **[U] MMIO.** The `mmio` refusal and `mmio=` loads were not exercised at run time (section 1.4).
- **[O] AArch32 is refused.** No CP loop can be skipped (E9495 stale x registers).
- **[O] Cost of a refused but armed loop.** A loop that is refused at every iteration but stays armed keeps its memory callbacks: `f-strict` takes 407 s against 74 s. Use `stores=fixpoint`. Disarming after a permanent refusal is a possible follow-up.
- **[O] Overhead against `spin_ff`.** 68.5 s against 58.8 s, from register reads, the logging of loads with their values, the 3-hit proof and the one-window detection latency per episode (episode 1).
- **[I] Episode/max interplay.** Only reported episodes are skipped, so `max` must not suppress the episode that holds the loop.
- **[A] Code changes.** Self-modifying code inside the set is caught by the TB hash check (`bad=7`), but it is not proven to cover every path.
- **[I] Identity on this run only.** A different boot trajectory can arm other loops. Every skip is still proven as in section 3.2, but a missed effect (DMA, an unmodelled device write into `ram=`) would only show as an identity change.

## 7. Next boundary

Disarm a loop after a permanent refusal (`store` under `stores=none`, `insn-class`, `aarch32`). Then find an MMIO poll loop to exercise `mmio=`; the CP is AArch32 and is refused before that.
