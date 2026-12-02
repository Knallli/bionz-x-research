# E9412 - ILCE-6700 co-sim M5e + M0: opt-in `cp-link-bell-latch` implemented; one combined real-CP co-sim (defer + bell-out + latch + M0 gates) passes every E9411 signature to guest 40 s (0 Oops, 0 transfer fail, 0 link REFUSE, 0 "dropped", AP head 12 -> 35 with 46 pulls), but the M0 frame loop does not progress: G1 hit once (12.15 G insns), G2 never, 0 draws, 0 GPE doorbells, cmd 0x033f never sent

Date: 2026-12-02. Scope: milestones M5 and M0 combined, host-only (two QEMU processes). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9411 (spec and pass signatures), E9406 (`cp-link-pull-defer`), E9410 (`cp-link-bell-out`), E9404 (M0 frame-loop gates), E9407 (0x033f handler). Claims C1131-C1134.

## 0. Verdict

| Question | Answer |
| --- | --- |
| M5: do the E9411 signatures pass with defer + bell-out + latch? | **Yes, all seven [O]** to the 40 s guest budget (section 3). The AP consumed 35 CP ring entries (head 12 -> 35 after the windows) with 46 pulls and 0 Oops. |
| Did the latch do anything? | It latched 31 BELLs (26+ during the handshake windows, the rest while the line was high). Four latch consumptions found both AP flag words already clear; **0 re-raises**. So in this run the latch never had to re-raise an edge [O]; whether it is needed at all is [U] (no run without it on this build). |
| M0: does the frame loop pass iteration 4 / L5 / L6, second redraw `FUN_01a0bb94`? | **No.** Only G1 `FUN_01a0ca5c` was hit (once, icount 12,151,770,309); G2 and every later gate have 0 hits up to icount 19.98 G (section 4). |
| Scanout / GPE | 0 draws, 0 non-clear; the GPE ring was configured (base `0x373d6000`, 128 entries, enable 1) but **0 CMF doorbells and 0 `draw #N`** (E9404: 2 doorbells, 1 clear draw at 27.45 s). |
| cmd 0x033f over the link / real CP | **Not sent** (AP->CP link route lines: 101 x `cmd=0x300`, nothing else); CP gates `0x19952c` and `0x66a68a` 0 hits [O-neg]. |

## 1. Change (opt-in `cp-link-bell-latch`, AP machine, `sony-a6700.c`) [O, source]

Spec: E9411 section 6, implemented as written; the file also carries other agents' hunks, untouched.

| Hunk | Content |
| --- | --- |
| `SonyA6700MachineState` | `bool cp_link_bell_latch` |
| `A6700CpStub` | `bell_latch`, `bell_pending`, `bells_latched`, `bells_reraised`, `bells_latch_clear` |
| link BELL case | with the flag on and (`bell_high` or `!handshake_pulsed`): `bell_pending = true`, `bells_latched++`, log `a6700-cp: BELL latched (line high\|handshake open) (n N)` (first 32, then every 100th), return; otherwise unchanged `a6700_cp_peer_bell_raise` |
| `a6700_cp_stub_tick`, link branch, after `a6700_cp_peer_bell_drop` | flag on, `bell_pending`, `handshake_pulsed`, `!bell_high`, `now - bell_drop_t >= 1 ms`: clear `bell_pending`; if `a6700_cp_peer_ap_flags()` (+0x3CE8 / +0x1CE8) is non-zero: log `doorbell P17.4 re-raised from latch (n N)` and raise once; else log `latched bell consumed (AP flags clear) (n N)` |
| property | `cp-link-bell-latch` (bool, default off); `cp-link-bell-latch` without `cp-link` exits with "cp-link-bell-latch requires cp-link" |

Not changed: handshake windows, the 200 ms drop, the drop condition, the cp-peer path; no timeout retry. Flag off: the new branches are skipped (byte-identical behaviour by construction; no control run, see section 7). Not implemented: the "appended to the stub's final stats" line (the stub's final stats exist only in the cp-peer tick); the three counters appear as the numbered log lines instead.

Behaviour note [O]: `bell_pending` is one bool, as specified, so several latched BELLs collapse into one latch decision (31 latched BELLs, 4 consumption lines).

## 2. Inputs and identities [O]

| Item | Identity |
| --- | --- |
| Build | incremental, existing tree `~/qemu-a6700-build/m5b` (no new build dir): `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/m5b`, 18 s, 4 objects recompiled; `strings` shows `cp-link-bell-latch` in the binary |
| QEMU (immutable copy) | `~/qemu-a6700-build/bins/m5e-b5456b02/qemu-system-aarch64`, SHA-256 `b5456b02b71d6681a59d01e0ac972f0ff2171276c2f89feab67bb760ad3a588d` (both AP and CP machines) |
| Plugins (per-build dir, copied from the build's plugin output) | `artifacts/a6700-boot/plugins/m5e-b5456b02/libpc_gate_trace.dylib` `49dfe110...3abc2d`, `libcp_log_trace.dylib` `ddfb9d0d...cdbac`; built by the same build_qemu.sh run against this tree's `qemu-plugin.h` |
| `sony-a6700.c` at the end of the session | SHA-256 prefix `da4fb718dd53c8a9` (working tree incl. other agents' hunks; the binary was built from the tree as of the build time) |
| AP gates | `artifacts/a6700-boot/gates/m5e_ap_gates.txt` `4328b3a8917293223448259f19530ce710d17d6b155ca1df91764a4bdbe94c76`: `m0_g8c_gates.txt` (G1..G7b, G8..G8e, L1..L6, D1..D7) minus the invalid `D4` (E9404), 27 gates |
| CP gates | `m5e_cp_gates.txt` `7b83e173e7e2238cd829b68de064606dc47f5029db0124531c992b7ef653972a`: `cp_033f_dispatch abs 19952c`, `cp_033f_handler abs 66a68a` (guest VA = Ghidra VA, E9407) [A: abs VA equals the Ghidra address; the gates have 0 hits so this was not exercised] |
| Firmware | `vmlinux.bin` `bf878384f09ac2fc...`, `av-cam.bin` `d31bdf03e736da47...`, `cpapp-b.bin` `61b7fe5c0ce227ea...` (full hashes in the run's `summary.json`/`harness.json` inputs) |
| Tests (focused only) | `tests.test_a6700_link_harness`, `tests.test_a6700_cp_link_transport`, `tests.test_a6700_link_backend`, `tests.test_a6700_cp_run`: 96 tests OK (4 skipped) |

## 3. Run and the E9411 pass signatures [O]

Runs: `artifacts/a6700-boot/m5e-r1` (**truncated receipt, preserved**: ended at guest 24.56 s after 1,087 s wall because the owner killed a QEMU in Activity Monitor on a low-CPU reading; the epoch counter was advancing steadily, about 50 s wall per guest second, so it was the slow lockstep pace, not a stall; no guest result is drawn from it other than "same G1 icount `12,151,770,309`, same 0 Oops, 0 REFUSE, doorbells 70") and `m5e-r2` (**the run of record**; identical command, fresh directory; one-line reason for the rerun: the first run was killed externally before guest 27.45 s, so it could not answer the M0 question). Co-sim cannot snapshot until M7: cold boot is the accepted exception (summary `start: cold (co-sim, M7 pending)`).

`m5e-r2`: runctl verdict `budget` at guest 40.000 s (icount 19,892,400,329 AP, 436,862,256 CP), wall 2,430 s, harness `verdict: fail` only because of the content check `ap-first-publish` (see 5); all other checks ok (101 AP->CP WRITE frames forwarded and applied, no link ERROR, `no-dma-fail` ok, bridge routes: 0 refusals, 0 unserved reads).

| E9411 signature | Result in `m5e-r2` | Verdict |
| --- | --- | --- |
| No `BUG` / Oops / `PCIeDMAC transfer fail` in AP uart0 | 0 (the only `BUG` string is `DEBUG MODE enabled` in a wlan line) | PASS |
| 0 link REFUSE | bridge `refusals: []`, 0 `REFUSE` in the AP model log. The CP stub's own `unmodelled request ... no reply` lines (5 powers of two up to `refused 32`, same as the 5 in E9406 `m5b-d1`) are not link refusals | PASS |
| AP doorbells keep rising after 6.3 s | AP doorbell count 26 at the end of the windows, 102 at the end (last `sent 102` in the final burst at guest ~40 s); inbound CP BELLs 102 | PASS |
| Every raise followed by `flag=0` | all 32 logged raises (bells 1-32) are followed by a tracker line with `flag=0`; after "handshake windows done" no tracker line has `flag=1` (3 `flag=1` lines, all inside the windows). 71 raises in total [I: 102 BELLs - 31 latched; only the first 32 raise lines are logged by the model] | PASS (logged part) |
| 0 "dropped" lines | 0 `held 200 ms ... dropped` (the one `dropped` in the log is a `pcie-phy undecoded write` line) | PASS |
| Head passes 11, head == tail after bursts | head 12 right after the windows, then 35 at the end; after head 11 the tail-head lag is at most 1 (49 tracker lines, 25 with head == tail); last lines `32/33, 33/33, 33/34, 34/34, 34/35, 35/35, 35/36` (head/tail), the last CP WRITE (BELL 102) arrived at the budget boundary | PASS |
| Pulls done / READ_REQ | 46 `DONE #N` (ids 1..46), 46 `READ_REQ id` frames AP -> CP, 0 READ_RESP with non-zero status | informative |
| Latch counters | 31 latched (26 before the windows ended, 5 with the line high), 4 "consumed (AP flags clear)", 0 re-raised, 0 "dropped" | informative |

The AP's CP traffic is one repeating cycle: every cycle a CP WRITE announces a 208-byte descriptor (`CP addr 0x1e1f100` ... `0x1e15780`), the AP pulls it by READ_REQ (identical payload hash `5649e745...` on every pull) and sends `cmd=0x300` (A1 AP send, LOW then HIGH window); no other command appears in 101 AP->CP routes [O].

## 4. M0 side against E9404 [O]

| Gate / item | E9404 (cp-peer stub, E9404 run 4) | `m5e-r2` (real CP) |
| --- | --- | --- |
| G1 frame loop `FUN_01a0ca5c` | 1 hit, icount 11,589,964,093 | 1 hit, icount 12,151,770,309 (`m5e-r1` the same value, so the co-sim AP is deterministic at this point) |
| G2 msg poll, G3 first screen req, G4..G7b | G2 first 13,392,392,752; G3 13,392,581,303; G6 13,469,495,096 | **0 hits** (G2 `sig_miss=1`, G3 11, G6 148,686: signature-miss counts only) |
| G8 redraw `FUN_01a0bb94` and callees (G8a..G8e) | 1 / 1 / 10 / 10 / 1 / 1 hits at icount 13.54 G | **0 hits** |
| L1..L6 loop internals (iterations 4, L5, L6) | L1 4 hits, L5 3, L6 3 | **0 hits** |
| D1..D7 dispatchers | D1 3, D2 2, D3 1, D7 1 | **0 hits** |
| Scanout (`--scanout`) | 1 draw: op `0xe1` `fill16` 640x480 clear at PA `0x38fb4100`, guest 27.451 s | `scanout/draws.jsonl` absent: `draws_logged 0`, `non_clear_draws 0`, `content_frame_reached false` |
| GPE lines | 2 `CMF doorbell <- 0x1`, `draw #1 fill16 op=0xe1 640x480` | 6 `CMF ring base/entries/enable` configuration lines (ring `0x373d6000`, 128 entries, enabled), **0 doorbells, 0 draws** |
| cmd 0x033f over the link, CP gates (E9407) | n/a (stub) | not sent; `cp_033f_dispatch` and `cp_033f_handler` 0 hits [O-neg] |
| Final stop point | gates silent after 13.565 G | run ended by the 40 s budget at AP pc `0xffffff80082c5ca0` (kernel, vCPU 0) after 7.8 G instructions past G1 with no further gate; the AP uart prints nothing after 15.46 s (`[UDTR_MEDIA] end`) |

Reading [I]: with the real CP the AP enters the frame-loop function (G1) but never reaches the message poll (G2) within 7.8 G instructions, where the cp-peer run needed 1.8 G. The cp-peer run of E9404 had the stub answering the ADF / DMM / opt / capid / seq / osd rows; the real CP (state `ADAM_BOOT`, not `ADAM_READY`, E9372/E9409) sends none of them and the AP is still in the 0x300 / pull cycle at 40 s. The AP is therefore blocked **upstream of G2 on a CP reply the real CP does not yet produce** (consistent with E9414-E9419, which find the AP blocked in `process_power_on` / `run_i` on CP rows). Which exact reply is [U]; the observer-free gates give no PC of the wait (no gdb, per the run discipline).

## 5. Limits and failed items

* The harness check `ap-first-publish` fails ("(CP, LOW) is not an AP-produced descriptor ring", the first bank-A publish goes to the CP LOW window) in `m5e-r1` and `m5e-r2`, and also in `m5c-b1`; it passed in `m5b-d1`. It is a harness content expectation, not a guest result and unrelated to the latch; its cause was not investigated (not a pass signature of E9411) [U].
* `m5e-r1` was cut at guest 24.56 s by an external kill (above); it is preserved, not a verdict.
* No flag-off control run on this binary (owner run-minimization order). The flag-off behaviour is by construction only [A].
* The latch is not shown necessary: 0 re-raises. A pass of the pass signatures with the latch on does not isolate the latch's contribution from defer + bell-out [I].
* The raise total (71) is derived, not logged (the model logs the first 32 raises) [I].

## 6. Not repeated (owner run-minimization order)

No flag-off control; no second run for the M0 gates; no gdb or HMP observer run; no repeat of `m5e-r2`; no CP PC sampling beyond the two CP gates. The `ap-first-publish` check was not investigated with an extra run.

## 7. Next boundary

M5 is closed for the link transport: bell-out + pull + defer + latch carry the CP ring to head 35 on a live AP at 40 s. The M0 blocker is a missing CP reply upstream of G2; the next step is static: take the sequence the AP is waiting for (E9414-E9419 rows `0x0142`, `0x0165`, `0x020b`) and decide which of them the real CP must produce before `ADAM_READY` (E9409 gate list), not a further transport change. A run with the same recipe is only needed after a CP-side change that adds a reply.

## 8. Commands

```text
# R=repo root, B=$R/artifacts/a6700-boot ; runs started detached (python Popen start_new_session; macOS has no setsid)
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/m5b
mkdir -p ~/qemu-a6700-build/bins/m5e-b5456b02 && cp ~/qemu-a6700-build/m5b/qemu-10.0.0/build/qemu-system-aarch64 ~/qemu-a6700-build/bins/m5e-b5456b02/
mkdir -p $B/plugins/m5e-b5456b02 && cp $B/plugins/m5b/lib*.dylib $B/plugins/m5e-b5456b02/
grep -v '^D4_' $B/gates/m0_g8c_gates.txt > $B/gates/m5e_ap_gates.txt
QBIN=$HOME/qemu-a6700-build/bins/m5e-b5456b02/qemu-system-aarch64 \
venv/bin/python -m tools.research.a6700_link_harness $B/m5e-r2 --side both --peer protocol --timebase lockstep --quantum-us 1000 \
  --machine-opts "gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,cp-stub=on,pcie-ep=on,pciedma=on,crypt-window-wait=on,cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on,cp-link-bell-latch=on" \
  --qemu-timeout 6000 \
  --cp-extra "<the E9395 --cp-extra string> --max-wall 6000 --cp-link-bell-out --gates $B/gates/m5e_cp_gates.txt --pc-gate-plugin $B/plugins/m5e-b5456b02/libpc_gate_trace.dylib" \
  --ap-extra "--max-wall 6000 --log-level summary --scanout --gates $B/gates/m5e_ap_gates.txt --pc-gate-plugin $B/plugins/m5e-b5456b02/libpc_gate_trace.dylib" --budget 40 --idle 0
venv/bin/python -m unittest tests.test_a6700_link_harness tests.test_a6700_cp_link_transport tests.test_a6700_link_backend tests.test_a6700_cp_run -q
rg -n "BUG|Oops|transfer fail" $B/m5e-r2/ap/uart0.log ; rg -c "BELL latched|latched bell consumed|re-raised from latch|held 200" $B/m5e-r2/ap/model.log
```

Processes: `m5e-r1` runner tree ended when the owner killed a QEMU; `m5e-r2` ended at its budget through the harness; afterwards `ps` showed none of this run's QEMU, runner or harness processes (pids 66xxx and 73xxx gone).
