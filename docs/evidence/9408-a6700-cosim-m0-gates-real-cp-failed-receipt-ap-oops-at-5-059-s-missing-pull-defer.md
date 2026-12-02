# E9408 - ILCE-6700 co-sim M5 x M0: failed receipt. The one run `e9408-r1` (real CP, build m5, display-scanout, M0 gates) hit the AP kernel Oops in the PCIeDMA IRQ thread at guest 5.059 s; the AP was halted, 0 of 27 gates were hit, and the M0 question is not answered

Date: 2026-12-02. Scope: AP with the real CP (`cpapp-b.bin`, config E) instead of the CP model, to ask whether the AP passes the E9404 stop (frame-loop iteration 4, event dispatch D2/D1 with CP row `0x033f` unanswered). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Observer-free runctl co-sim (no gdbstub, no `-S`, no HMP, no single-stepping). Slot 4. One run only: the second (determinism) run was cancelled by the owner's run-minimization order, and the first was stopped by the owner at the Oops. **This record is a failed receipt; it answers nothing about M0.**

## 1. Identities

| Item | Value |
| --- | --- |
| QEMU (both machines) | `~/qemu-a6700-build/m5/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `8bce50a92914db4dd9a04fe54ff3670c9a42a3718786c4a544f3324bc5adb2d5` (checked before the run and after it, equal; the build was not rebuilt or reinstalled) |
| Gate plugin | `artifacts/a6700-boot/plugins/m5/libpc_gate_trace.dylib`, SHA-256 `aa3a51ab4630f7f8ab2ed4f60afd56745862ddaa2becbf4cd426ce04f3086d50` (the existing per-build m5 plugin of 2026-12-02 01:24, same time as the binary; not rebuilt; the rc5 plugin was not touched) |
| Gate file | `artifacts/a6700-boot/gates/e9408_gates.txt`, SHA-256 `4328b3a8917293223448259f19530ce710d17d6b155ca1df91764a4bdbe94c76` = `m0_g8c_gates.txt` (`1ddf525d...`) without the invalid gate D4 `D4_type3_27d24ac` (E9404): 27 gates (G1..G7b, G8, G8a..G8e, L1..L6, D1..D3, D5..D7) |
| Driver | `artifacts/a6700-boot/e9408-run.sh`, SHA-256 prefix `8ec4eb38` (section 6) |
| AP eMMC | `emmc-full-live2.img` (as E9404; fresh qcow2 overlay `e9408-r1/ap/emmc.qcow2`). [A] E9395 used the runner default `emmc-full.img`; this run follows E9404 on purpose. |
| CP | `cp-fw/cpapp-b.bin` config E via `--cp-extra` exactly as E9395 (no change) |
| Run directory | `artifacts/a6700-boot/e9408-r1` (git-ignored) |

## 2. Method

E9395 co-sim recipe unchanged (lockstep, quantum 1000 us, `cp-link-bell=on`, `cp-link-pull=on`, `--peer protocol`, `--idle 0`), with AP additions `--scanout` (display-scanout tap), `--gates` (the file above) with the m5 plugin, `--log-level summary`; budget 40 s guest (cover E9404's clear draw at 27.45 s) and a host guard of 7200 s. Log compression stayed at the default. The machine options are the E9395 set (no CP-model options, so the AP-only `h28-base-opts` list was not used).

## 3. Result

- [O] The AP kernel reached an Oops in the PCIeDMA IRQ thread: `kernel BUG at drivers/misc/pciedma/pcie_dma.c:341!` at guest **5.059248 s** (`irq/198-PCIeDMA`, `PC is at pcidma_intr+0x2e0/0x530`, `pc ffffff8008322950`, Hardware name CXD90057), `Internal error: Oops - BUG: 0 [#1] PREEMPT SMP` at 5.059256 s. Lines 241..250 of `ap/uart0.log`; the DMA channel register dump `CH4..CH7` precedes it.
- [O-neg] After the Oops the AP is halted (the `exception.stop=1` path of E9411); the AP produced no further gate hit: all **27 gates have 0 hits** (`ap/pc_gates.log`: `EXIT total_icount=14599632963 gates=27 reached=0`; the icount is the budget-walk of the idle halted machine, not frame work). `ap/scanout/` has **0** draw lines (no `draws.jsonl`).
- [O] The co-sim kept running with a halted AP: at the stop the lockstep sample was epoch 28,870 (guest 28.87 s), `skew_ns` 0, 0 rounds; the CP kept sending `bridge cp->ap: WRITE (space AP ...)` frames into AP PA `0x403F80000..0x403FFFFFF`. These are CP-side observations only; no AP consumption exists after 5.059 s.
- The runctl stream (`ap/runctl.jsonl`) holds only the first two `link-tx` and `link-rx` progress events; the run has **no verdict of its own**: it was ended with SIGTERM by me on the owner's order (harness exit 143, `harness.json` `verdicts_read: true`).
- [I] Cause: the missing `cp-link-pull-defer` of E9406 (m5 has no such option): E9411 section "Attribution" ties this Oops to the early completion of the DMA model before the CP `READ_RESP`; E9411 saw the same Oops in `m5c-b1` at 6.312 s and an alive AP in `m5b-d1` (0 Oops). Here the Oops comes earlier (5.059 s) in a different run composition (scanout and gates on the AP), so the timing differs; the type is the same. [U] I did not re-derive the mechanism in this run, and no observer was attached.

## 4. Answer to the question

Not answered. With the m5 build the real-CP co-sim cannot reach the E9404 stop point (AP guest 27.45 s clear draw, iteration 4 about 27.7 s), because the AP is halted at 5.06 s. [O-neg] There is no gate table, no scanout draw count, no GPE doorbell/draw line, and no `0x033f` observation to compare with E9404. The question "does the real CP answer `0x033f` and let the frame loop continue" moves to the combined single run (pull-defer + CP bell-out + `cp-link-bell-latch` + display scanout + M0 gates) that the orchestrator starts next (E9406 / E9411, C1104).

## 5. Limits and repeatability

- One run; **not repeated (owner run-minimization order)**. The Oops is reproduced elsewhere: E9411 (`m5c-b1`, 6.312 s).
- No flag-off control: the E9395 recipe is the controlled baseline; no change of options was made.
- The 28.87 s co-sim tail with a halted AP carries no information about the AP side.
- Processes: the harness and its two QEMUs (pids 48994/48995/48996/48998/48999 of this slot) were ended with SIGTERM (`kill -TERM` on the harness, which stops its QEMU tree); `ps` afterwards shows no process with `e9408` in its command line and no `qemu-a6700-build/m5` process of mine. QEMU and runner pids of other agents were not touched.

## 6. Commands

```text
sh artifacts/a6700-boot/e9408-run.sh e9408-r1 40
# the driver (QBIN=m5 build, A6700_EMMC=emmc-full-live2.img):
venv/bin/python -m tools.research.a6700_link_harness $B/e9408-r1 --side both --peer protocol \
  --timebase lockstep --quantum-us 1000 \
  --machine-opts "gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,cp-stub=on,pcie-ep=on,pciedma=on,crypt-window-wait=on,cp-link-bell=on,cp-link-pull=on" \
  --qemu-timeout 7200 \
  --cp-extra "<E9395 CP set> --max-wall 7200 --log-level summary" \
  --ap-extra "--max-wall 7200 --log-level summary --scanout --gates $B/gates/e9408_gates.txt --pc-gate-plugin $B/plugins/m5/libpc_gate_trace.dylib" \
  --budget 40 --idle 0
grep -n 'kernel BUG' artifacts/a6700-boot/e9408-r1/ap/uart0.log
kill -TERM <harness pid>; ps -axo pid,command | grep e9408
```

## 7. Next boundary

Run the combined build (defer + bell-out + `cp-link-bell-latch`) once with the AP additions of this record (scanout, `e9408_gates.txt`, plugin of that build in its own per-build directory) and a budget of at least 32 s guest. Expected before the run (E9404 reference): G1 at guest about 23 s, one redraw and one clear draw, then L1..L3 in iteration 4. Questions to ask of that run: is `0x033f` sent over the link, does the CP READ or answer, does the AP consume the reply, and does iteration 4 reach L5/L6 (a second redraw).
