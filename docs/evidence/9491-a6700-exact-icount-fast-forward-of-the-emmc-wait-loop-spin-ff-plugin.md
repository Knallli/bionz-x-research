# E9491 - ILCE-6700 emulator speed: exact icount fast-forward of the eMMC driver wait loop (opt-in `spin_ff` plugin), identity kept, 75 s to 58 s

Date: 2026-12-02. Scope: remove the host cost of the busy-wait loop that E9490 found (83 % of the instructions of a cold AP boot) without changing anything the guest can see, and validate it against the E9463/E9478 identity. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. Answer

1. **[O] The loop can be skipped exactly.** A plugin that has verified one whole iteration of the loop with unchanged inputs takes the instructions of further iterations from the vCPU's remaining `-icount` slice budget instead of executing them. The virtual clock, the instruction counter and the guest state then read as if they had been executed.
2. **[O] The reference run keeps its identity.** Three runs with the plugin reached guest 26,920,034,784 ns, icount 13,149,742,544, vcpu 0, pc `0x7f532930c8`. The plugin statistics of the three runs are identical to the last digit.
3. **[O] Wall time 75.3 to 78.2 s becomes 58.0 to 58.2 s** (same binary family, ext4 base image, SD patch). User time of the vCPU thread falls from 48.7 s to 31.0 s; its system time (15 s) does not change. Against the E9478 baseline of 133.2 s the three changes together give 2.3 times.
4. **[O] 10,917,517,388 of 13,149,742,544 instructions (83.0 %) were accounted without execution**, in 824,166 skips of 282 iterations on average, with no refusal.
5. Everything is opt-in. The plugin is not loaded by any runner and the new plugin API call does nothing unless a plugin calls it.

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host, reference, inputs | as E9490 section 2 |
| QEMU patch | `emulators/qemu-a6700/patch_plugin_icount_ff.py`, SHA-256 prefix `67a8eae5` (needs `patch_plugin_runctl.py`) |
| Plugin source | `emulators/qemu-a6700/tools/spin_ff.c`, SHA-256 prefix `5dbbc9b3` |
| Loop spec | `emulators/qemu-a6700/spin_ff_ilce6700_v200_emmc.txt`, SHA-256 prefix `e427ddeb` (hashes of guest code only, no code bytes) |
| Binary | `bins/e9490-ff-5eaf870d`, SHA-256 `5eaf870db588116561f73e4264dd935c50a822c1cfa418344f631966343daf2f` (E9490 private tree plus the SD patch and this patch) |
| Plugins in that directory | `libspin_ff.so` `1ed5b350...7da9`, `libpc_gate_trace.so` `8d64b391...` |

## 3. Mechanism

### 3.1 `qemu_plugin_icount_ff(unit, max_units)` [O source]

Under `-icount` a vCPU runs a slice with a budget of instructions, held as `icount_decr.u16.low + icount_extra`; the executed count is the budget minus what is left. The new call, made from an instruction callback in the vCPU thread, computes `n = min(max_units, left / unit)`, subtracts `n * unit` first from `icount_extra` and then from `icount_decr.u16.low`, and returns `n`. Instructions that do not fill a whole unit stay in the budget and are executed, so the slice ends at the same instruction as without the call. No interrupt or timer can be delivered inside a slice of the round-robin TCG thread, so no event is skipped [I from the icount design; O the identity result]. Without `-icount`, outside a vCPU thread or with `unit == 0` the call returns 0.

### 3.2 The plugin's proof obligation [O source]

`spin_ff` skips only when all of these hold at a hit of the loop head:

1. this hit and the previous hit of the head on the same vCPU were each the first instruction of their translation block;
2. exactly `INSNS` instructions were executed on that vCPU between the two hits (own inline counter per translation block);
3. the declared key is byte-identical at both hits: registers `x19` (limit), `x20` (1e9), `x29` (frame), the 16-byte start time at `[x29+0x20]` and the 8-byte `jiffies` at `0xffffff8008686980`;
4. the SHA-256 of every declared code range matches the spec, checked at every skip: the loop body, the driver's time getter, `jiffies_to_timespec64` and `set_normalized_timespec`.

Then the iteration just executed was a pure function of the key, wrote only its own stack temporaries, and the next iterations repeat it until an interrupt changes `jiffies`, which cannot happen before the slice ends. A mismatch is counted as a refusal and the loop is executed. `dry=on` evaluates everything and skips nothing.

### 3.3 What the spec does not cover [A]

- The 47-instruction path is the one with elapsed time 0. Any other path through the loop has a different instruction count and fails condition 2.
- The key lists what the loop reads according to the disassembly of E9490 section 4.5. A read that the disassembly missed would make a skip unsound; the identity result of section 4 is the check against that.
- Addresses are those of firmware 2.00 with this kernel and module load order. On another firmware the hashes fail and nothing is skipped.

## 4. Results [O]

| Run | Configuration | Wall | vCPU thread user / sys | Identity |
| --- | --- | --- | --- | --- |
| `f0` | `5eaf870d`, plugin not loaded | 75.3 s | 48.7 s / 15.4 s | reference |
| `ff3`, `ff4` (concurrent) | `5eaf870d` + `spin_ff` | 58.2 s, 58.0 s | 31.0 s / 15.6 s | reference |
| `ff2` (perf attached) | `5eaf870d` + `spin_ff` | 64.2 s | 31.9 s / 18.5 s | reference |
| `ff1` | `5eaf870d` + `spin_ff` | 58.6 s | not recorded | **other**: 26,918,698,888 ns / 13,116,356,579 (E9493) |

Plugin report, identical in `ff2`, `ff3` and `ff4`: head hits 1,124,346; candidates 977,430; skips 824,166; units 232,287,604; skipped instructions 10,917,517,388; refusals 0.

User-time profile of the vCPU thread with the plugin (`ff2`): translation 14.7 %, TB lookup 12.8 %, softmmu 10.7 %, translated guest code 10.5 %, GIC and interrupts 9.4 %, PL330 7.1 %. No single cost dominates any more; the largest remaining block is the 15 s of system time for SD block reads (E9490 section 4.4).

A skip covers about 13,250 instructions on average although a wait lasts about 2.5 M instructions. The slices are that short because the round-robin scheduler gives each of the four vCPUs a share of the time to the next timer deadline, and a slice that ends early is followed by a smaller one [I from `icount` source and the skip count].

## 5. Failures and limits

- **[O] Run `ff1` reached the other identity of E9493.** That trajectory diverges in the first 66 us of guest time, before the loop is first entered at guest 0.55 s, and one run without the plugin (`p1`, E9490) reached the same values. The plugin is therefore not its cause [I]. On that trajectory the plugin result was not compared against a plugin-off run with the same trajectory [U].
- The exactness argument rests on section 3.3 [A] and on four runs. It was not tested from a snapshot, in co-sim, or with other option sets.
- `savevm` inside a slice in which a skip happened was not tested. Snapshots are taken at runctl stops between slices [I], so the budget fields are not live there.
- The runners have no option for the plugin; the runs appended `-plugin` through a launcher script.

## 6. Next boundary

1. Add an opt-in `--spin-ff SPEC` to `a6700_run` (second `-plugin` argument, spec hash in the run identity) and copy `libspin_ff.so` beside the gate plugin.
2. Wire `patch_plugin_icount_ff.py` into `install_machine.sh` after `patch_plugin_runctl.py`; the call is inert without a plugin.
3. A dry-run mode that reports any vCPU spinning in a small block set without a spec would find the next such loop (for example the CP loop of E9492) without a profiler.

## 7. Commands

```sh
python3 emulators/qemu-a6700/patch_plugin_icount_ff.py ~/qemu-a6700-build/perf-e9490/qemu-11.1.4
ninja -C ~/qemu-a6700-build/perf-e9490/qemu-11.1.4/build qemu-system-aarch64
# the reference cold run of E9490 section 8, with this argument appended to the QEMU command line:
-plugin <bins dir>/libspin_ff.so,spec=emulators/qemu-a6700/spin_ff_ilce6700_v200_emmc.txt,out=<run dir>/spin.log
```

Focused tests: `python -m unittest tests.test_a6700_speed_patches -q` (5 tests, OK).
