# E9402 - ILCE-6700 M0 runtime: all E9401 gates G1..G7b are hit (2/2 runs), yet only one clear draw happens

Date: 2026-12-02. Scope: measurement of the E9401 gate list (static, `/appFw.so` boot-screen open path) with the log-only AP PC-gate plugin and the E9392 per-draw scanout tap. No static decoding beyond mapping hit/miss to the gate list. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Identities

| Item | Value |
| --- | --- |
| QEMU binary | `/Users/simon/qemu-a6700-build/m1/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `fe5095437c411a6c5e2c46ae566b23bf81a19b462aad7527da4f4d1fb25597b4` (read-only) |
| Plugin | `artifacts/a6700-boot/plugins/libpc_gate_trace.dylib`, SHA-256 `f79c5aa0f7262d1a48be282ddd134e107db6999fc72c58aa2f458646d07c87bd` (source `emulators/qemu-a6700/tools/pc_gate_trace.c`) |
| Gate file | `artifacts/a6700-boot/gates/e9401_appfw_gates.txt`, SHA-256 `63261a57d61276cd4777118bcc19845867d6400ae8278142543f02e377bb4687` (appFw.so `e65fd595...0b9ef`) |
| Machine options | `artifacts/a6700-boot/h28-base-opts.txt` (SHA-256 `43c26a95ee377f02c05fe6e477387e880d54367b440341ae73b0b588e39bc8cd`): the latest full AP opt-in set (`gpe-execute`, `gpe-draw`, ..., `cp-adf-svc0330`, `pcie-link-gen3`, `cp-vdf-timecode`). E9392 gives only `<OPTS>`, so this file is the closest recorded baseline [A] |
| eMMC base | `artifacts/a6700-boot/emmc-full-live2.img`, SHA-256 `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8`, fresh qcow2 overlay per run |
| Guest | `-smp 4 -m 4G -icount shift=1,sleep=off`, stock `Backup.bin`, `av-cam.bin` (the standard `a6700_run` command) |

## 2. Commands and plugin failure

1. `a6700_run <rundir> --machine-opts "$(cat h28-base-opts.txt)" --scanout --pc-gates <gates> --stall-after 120 --max-wall 900 --keep-big-logs` (the prepared command plus the opts and `--keep-big-logs`), `QBIN`=binary above, `A6700_EMMC` must be an **absolute** path (a relative path made `qemu-img create` fail, no QEMU started).
2. [O-neg] With the plugin's default `icount=on` QEMU aborts at guest 0.315 s: `ERROR:../target/arm/helper.c:11409:arm_mmu_idx_el: code should not be reached` (rc -6). Receipts: `run/m0g-icount-abort` (runner) and `run/m0g-t2` (direct, 6 s). Same machine without `-plugin` runs normally (`run/m0g-ctl`, 100 s, guest 14.5 s, no abort); with `icount=off` the plugin runs (`run/m0g-t1`, 60 s). [I] The plugin's inline per-vCPU counter (`qemu_plugin_register_vcpu_tb_exec_inline_per_vcpu`, scoreboard of one `uint64_t`) corrupts vCPU state on this 4-vCPU machine; root cause not analysed [U]. The plugin was not modified.
3. Consequence: the runs below use plugin arg `icount=off`, so **no first-hit instruction counts** exist (`icount=-`). `a6700_run --pc-gates` cannot pass plugin args, so the QEMU command from the failed run's `summary.json` was re-launched by a scratch script (adds `,icount=off`, 120 s no-UART stall rule, 900 s wall cap, SIGTERM). The command is stored per run as `run/m0g-N/command.json`.
4. Failed receipts kept: `run/m0g-1-clobbered` and `run/m0g-2-misrouted` (a scratch-script path bug let the second launch write into the first run's directory; the first run's table was read before that and agrees with the clean reruns), `m0g-icount-abort`, `m0g-t1`, `m0g-t2`, `m0g-ctl`. Clean runs: `run/m0g-1`, `run/m0g-2`.

## 3. Results

### Q1 Gate hits [O]

Identical in `m0g-1` and `m0g-2`: `reached=9`, `base=0x7f380e3000` (one base, `base_changes=0`), hit order by `seq`:

| seq | Gate | Hits | vCPU | sig_miss | wall_ns m0g-1 | wall_ns m0g-2 |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | G1 frame loop `FUN_01a0ca5c` | 1 | 0 | 0 | 374.62 s | 111.10 s |
| 1 | G2 msg poll `FUN_01a0c904` | 1 (4 in total at exit; later hits seq 9..11) | 0 | 5 | 399.23 s | 132.87 s |
| 2 | G3 first screen request `FUN_027d152c` | 1 | 0 | 19 | 399.23 s | 132.88 s |
| 3 | G7 open_screen_i `FUN_027d10c8` | 1 | 0 | 0 | 399.23 s | 132.88 s |
| 4 | G4 open_screen_ii `FUN_027cfaa4` | 1 | 0 | 0 | 399.23 s | 132.88 s |
| 5 | G5 controller ctor `FUN_027ad73c` | 1 | 0 | 0 | 399.23 s | 132.88 s |
| 6 | G6 boot presenter `FUN_027744a8` | 1 | **1** | 639,746 (m0g-1) / 186,672 (m0g-2) | 400.09 s | 134.04 s |
| 7 | G6b view create_screen `FUN_01a453d4` | 1 | 1 | 0 | 400.48 s | 134.62 s |
| 8 | G7b post open `FUN_027ae894` | 1 | 0 | 0 | 400.56 s | 134.76 s |

Notes. [O] Every gate was hit with a verified 16-byte signature at base `0x7f380e3000`; G7 is entered before G4 (G7 `open_screen_i` is the outer call, G4 `open_screen_ii` follows from it), G7b last. The **last gate reached is G7b** (post-open call), hit in both runs. [O] `sig_miss` is non-zero for G2 (5, both runs), G3 (19, both runs) and G6 (m0g-1 639,746; m0g-2 186,672; the clobbered first run 287,730). The misses are translation-time candidates whose low 12 bits and first 4 bytes match but whose remaining signature bytes differ (the G6 prologue `fd7bbca9` is a common function entry, and the count grows with run length). They are not hits. Because the true G6/G2/G3 addresses were verified by signature in the same runs, [I] the misses are other code with the same page offset (kernel and other modules) and not evidence that the gate addresses are wrong; the plugin cannot say which module they came from [U]. `wall_ns` is host wall time since plugin load (host load differs between the runs: G1 at 374 s vs 111 s); guest time of the hits is [U] (no icount). G3 to G7b span 1.9 s wall in m0g-2 and 1.3 s in m0g-1.

### Q2 Scanout [O]

`scanout/draws.jsonl` has **one** line in both runs: seq 0, `draw_count` 1, op `0xe1`, kind `fill16`, 640x480 at base PA `0x38fb4100`, `clear=true`, `uniform=true`, `all_zero=true`, `nonzero_pixels=0`, window SHA-256 `34c69899504b36f13e8b22120cf0fd894e61fcd6b046fb8535b79cc491fa3b3f` (the E9271 all-zero hash), `guest_time_ns` 27,451,371,072 (27.45 s guest, identical in both runs). The two snapshot `.raw` files are byte-identical. There is **no draw after G7/G7b**: the only draw is the clear, so the boot screen's widget content is not drawn (`content_frame_reached` is false by the E9392 rule). The ordering of that clear relative to G1/G7 is [U] (the plugin has no guest time); that G1 is the frame loop that issues it is [I].

### Q3 Reproducibility [O]

Two clean runs agree on gate set, first-hit order (G1, G2, G3, G7, G4, G5, G6, G6b, G7b), hit counts (1 for all gates; G2 4 at exit), base, vCPU of each first hit, G2/G3 `sig_miss`, draw count (1), draw hash and guest time. Differences: wall times and the G6 `sig_miss` total (run-length dependent). The first (clobbered) run, read before it was overwritten, showed the same order and 9/9. Observer-free: no gdbstub, no stepping, no HMP; the plugin is log-only, but `icount=off` plugin plus the added plugin is an observer in the E9211 sense for **timing** claims only [I].

Run endings [O]/[U]: both runs ended by the 120 s no-UART stall rule or an external stop (m0g-1: runner rc 0 after 567 s wall, last UART guest 168.44 s `uipc_stat_kernel.txt Created.`, which equals the E9349 `l3-on` stall position; m0g-2: the process had exited when checked, `EXIT` line present, so the stop was graceful, who sent the signal [U]). The gate table was already complete (EXIT `reached=9`) before either end.

## 4. Interpretation

- [I] The boot screen's open path (frame loop -> first-screen request -> open_screen -> boot presenter -> create_screen -> post-open) **runs to the end** in the emulator. The E9401 conclusion "first screen opened by the frame loop with no model-id condition" is supported at runtime for the gates, and the open path is therefore **not** the stop point of M0.
- [I] The missing content is downstream of G7b: the widgets created by `create_screen` (G6b) are not drawn into the 640x480 window, or the redraw `FUN_01a0bb94` never issues a non-clear draw. Neither is observed here [U].
- [U] Whether the single clear is issued before G1 returns or by a later iteration; whether G2 hits 5..11 (poll loop) continue to cycle without drawing.

## 5. Next boundary

1. Extend the gate file (no code change) with the redraw path: `FUN_01a0bb94` (redraw) and the draw submit that reaches the GPE (`gpe-draw`), to see whether redraw is called after G7b and whether it submits a draw the tap ignores.
2. Get guest time per hit: fix or avoid the plugin's `icount=on` abort (scoreboard on a 4-vCPU machine) outside this record's scope, or correlate wall time with the UART.
3. Optionally gate the `scr0039_boot_presenter` widget draw callbacks from E9401 section 5.

## 6. Limits

No instruction counts, no guest time per hit; `a6700_run` could not drive the plugin with `icount=off`, so the scratch launcher (not committed) was used; the tap, plugin and gate list are log-only. Machine options are the h28 base set, not an E9392-exact command (E9392 records `<OPTS>` only) [A].
