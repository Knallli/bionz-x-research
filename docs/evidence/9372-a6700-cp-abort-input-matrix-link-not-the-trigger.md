# E9372 - ILCE-6700 CP: the CPU 2 NULL abort is tied to missing CP inputs (overlay backup, idt_cam.bin preload), not to the link attachment

Date: 2026-12-03. Scope: milestone M2 (audit the HELLO) after E9368 claimed that the link attachment triggers the abort. Labels: **[O]** observed; **[I]** inference; **[U]** unknown. Handoff source: `artifacts/a6700-boot/analysis/notes/f25/2026-12-03_handoff_m2_m4.md`.

Outcome: E9368 section 4 and claim C1004 compared runs with different CP inputs and are refuted (see the superseded note at the top of E9368). An eight-run factorial matrix shows the abort (`Taking exception 4 [Data Abort] on CPU 2`, ESR 0x25, DFAR 0) whenever the caminit overlay backup or the `idt_cam.bin` preload is missing, with or without the link.

## 1. Confound [O]
- E9368 link runs (`e9364-*`, `e9369-*`): backup `cp-preload-smoke/Backup-mapB.bin`, ports `tdlaif=1 camtdl=1`, no preload at `0x9139000`.
- E9363 no-link controls: backup `caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin`, ports 3/5, preload `0x9139000=analysis/idt-cam-preload-9315/idt_cam.bin`.

## 2. Matrix (`artifacts/a6700-boot/f25b-A` .. `f25b-H`, 60-70 s wall, `--trace-int`, count of `Data Abort` in `qemu.log`, host-time clock) [O]
| run | link | backup | idt_cam preload | abort |
| --- | --- | --- | --- | --- |
| A | HELLO | mapB | no | yes |
| B | no | mapB | no | yes |
| C | HELLO, no mmio-trace | mapB | no | yes |
| D | no, no mmio-trace | mapB | no | yes |
| E | no | overlay | yes | no |
| F | HELLO | overlay | yes | no |
| G | no | mapB | yes | yes |
| H | no | overlay | no | yes |

## 3. Audit of CP-visible link effects (code read, `sony-a6700-cp.c`) [O]
Chardev open resets host state and sends a HELLO frame; accepting the peer HELLO sets `hello_sent=ready=true`. Both are host-side; neither changes CP memory, registers or interrupt lines. Only publish, WRITE, READ_REQ and BELL traffic is guest-visible. Attach alone is therefore not a trigger [O]; host chardev timing is the only difference [I].

## 4. Interpretation and limits
[I] The NULL source comes from a table read that is zero when CAM_INIT/idt_cam or Backup content is absent (consistent with E9315). [U] The faulting PC and the caller. An earlier fixed-window sampler (E9369 run) put CPU 2 in a table lookup at `0x5FB430..0x5FB460`, not in the memcpy `FUN_00612240`, so the memcpy attribution in E9368 is also unproven. No flag-off or lockstep control (E9368's timing claims stay [U]).

## 5. Next
Run config D (missing inputs, no link) with `--cp-pc-sample-window 15000000000:18000000000 --cp-pc-sample` to read the abort PC and r1; then test which of the two inputs the table read uses; rerun under `--timebase lockstep` (M1) for timing dependence.
