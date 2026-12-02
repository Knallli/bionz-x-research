# E9493 - ILCE-6700 cold-boot identity is still bimodal on the WSL host: a second trajectory in 2 of about 17 cold runs, diverging within the first 66 us of guest time

Date: 2026-12-02. Scope: a side observation of the speed measurements of E9490 and E9491. It limits the E9463 statement that cold boots are deterministic. Not root-caused. Labels: **[O]** observed, **[I]** inference, **[U]** unknown.

## 1. Answer

1. **[O] Two of about 17 cold AP runs to `G7_open_screen_i` reached a second identity**: guest 26,918,698,888 ns, icount 13,116,356,579, pc `0x7f3eae80c8`, instead of the reference 26,920,034,784 ns / 13,149,742,544 / `0x7f532930c8`.
2. **[O] The second identity is the same in both runs**, although the two runs used different binaries and options (one with the SD patch and perf attached, one with the `spin_ff` plugin). The outcome is one of two fixed trajectories, not noise.
3. **[O] The same pair of values is the unpatched cold value of E9460.** The fix of E9463 (`patch_icount_det.py`) makes the second trajectory rare on this host; it does not exclude it.
4. **[O] The trajectories differ from the third UART line on**: the kernel timestamp of the "Boot CPU" line is `[0.000065]` on the reference and `[0.000066]` on the other. The decision is taken in the first 66 us of guest time.
5. **[U] The cause.** A candidate [I]: an event near machine start that is still ordered by host time, such as the first PL011 transmit and its tap, or the start of the round-robin thread relative to the main loop's first timer run.

## 2. Observations

| Run (E9490/E9491 names) | Binary | Extras | Identity |
| --- | --- | --- | --- |
| `b1`, `b2`, `e1`, `p0`, `p0s`, `p1b`, `f0`, `hot1`, `s1`, `ff2`, `ff3`, `ff4` and the other full cold runs of the session (about 15 in total; the count was not kept exactly) | `5a2f33eb`, `3c316f94`, `b8d32cbc`, `5eaf870d` | various | reference |
| `p1` | `b8d32cbc` | perf attached | second |
| `ff1` | `5eaf870d` | `spin_ff` plugin | second |

- Other QEMU processes (of this record and of another agent) ran on the host during most runs of both kinds. No host condition was isolated [U].
- The trajectories have different pcs at the gate (`0x7f3eae80c8` against `0x7f532930c8`): user-space address-space layout differs, which follows from different early entropy or timing in the guest [I].

## 3. Consequences

- A single run that misses the reference identity is not evidence against a change. E9490 and E9491 repeated the affected configurations and reached the reference.
- A snapshot-ladder rung saved from a cold run fixes whichever trajectory that run took. Rung identities already record the stop values, so a mismatch is detected and not silent [I from E9463].
- Claims of cold-boot determinism on this host should read "about 15 of about 17 runs".

## 4. Limits

- The count is from runs made for other purposes, with different binaries. No series of identical runs was made to measure the rate.
- Only UART text was compared; no instruction-level first divergence was located.
- macOS was not tested.

## 5. Next boundary

1. A series of 20 identical cold runs with a budget of 1 ms guest time, comparing the UART text and the icount at a gate on the "Boot CPU" print; it costs seconds per run.
2. On the first divergent pair, a `qemu_tcg_trace` of the first 70 us to find the first differing interrupt or timer delivery.
