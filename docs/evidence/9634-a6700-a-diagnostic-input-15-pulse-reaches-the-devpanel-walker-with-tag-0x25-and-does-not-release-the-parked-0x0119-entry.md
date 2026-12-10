# E9634 - a diagnostic input-15 pulse reaches the DevPanel walker with tag 0x25 and does not release the parked ADF 0x0119 entry; the pulse is a stand-in, not a hardware model

- **Superseded in part by:** E9635 section 0, items 1 and 2, and section 6 (the walk tag 0x25 is a literal of DevPanelCmdOutv execute `0x1F8884`, not the notify message, so the statement in section 5 and section 6 item 1 that the row-0 feed carries "the notify message" tag is withdrawn; claims C9237 and C9238). E9635 section 6 also corrects the SysV handler address named in section 7 of this record. The release verdict of section 5 stands for the diagnostic runs.
- **Date:** 2026-12-09. **Scope:** CP and AP co-sim on rung `e9590` (epoch 32900 to 60000) with an opt-in diagnostic input, log-only gate runs and one observer-free pair. No camera, USB, SD, `/dev/mem`, firmware write, storage write, Ghidra save, tracked-file edit or commit. The runs carry the gate prefix `e9637`; this record is E9634. Diagnostic experiment: not a fidelity result, and nothing here becomes a default.
- **Labels:** [O] observed (gate line, gate-run summary, log line, sha256); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in the stated window.
- **Related:** E9626 (sys-event 0 is unit-2 input 15 with a boot-time table entry), E9627 (the unit-2 status bit has no firmware store), E9637 (the DevPanel park and routes R1 and R2), E9638 (the per-tick class-3 accessor), E9633 (cmd 0x014F route), E9620 and E9622 (the parked entry and the AWAIT<1> wait), E9211 (observer-free control rule).
- **Notes (working notes, not tracked):** `artifacts/a6700-boot/analysis/notes/e9634/e9634_evr_diag_chain.md`; scripts `artifacts/a6700-boot/analysis/notes/e9634/scripts/` (`run_e9637.py`, `launch_e9637_b.sh`, `launch_e9637_c.sh`); gate-run receipts `artifacts/a6700-boot/analysis/notes/e9634/e9637_*.gate_run.txt`.

## 0. Answer in short

1. [O] The diagnostic pulse works as a hardware-like edge on the firmware side. Channel 6 of unit 2 (select = input 15, enable bit 6) takes the status bit on every pulse, and the INTID 0x29 path runs (THUNK29, DISP, STATUS, CLR, CHAN r6 = 6, CBK, DELEG, stub `0x6A7894`). Sys-event 0 fires once per pulse.
2. [O] The DevPanel row-0 path runs once per pulse: the notify ISR receives event 0, row 0 (`0x90590819`) is processed, and the head walker and the sweep both run on DevPanel `0x1239438` (27,099 times at 1 ms).
3. [O] The walker runs with **tag r1 = 0x25**, not tag 2, and the DevPanel accessor is always built with **class 1** (no class-2 constructor for DevPanel in the window). The parked 0x0119 entry is not released: DPEXEC (`0x6C746A`) has 0 hits, the DevPanel dispatch runs once (as in the control), and the reply sink parks once.
4. [O] The AP does not leave AWAIT<1> in any run. Its last ADF send is at icount 12.87 M; `E9574_RET_AWAIT1` has 0 hits in all runs. The observer-free pair (1 ms diagnostic and option-off control) shows identical AP link traffic (36 pulls, last serve id 283).
5. **Verdict [O-neg for the release].** The input-15 pulse reaches DevPanel row 0 and the walker, but does not release the parked entry. The hypothesis as written, that a pulse on input 15 is enough to release the entry, is **refuted** in its sufficiency claim (claim C9235). The release needs a DevPanel record with walker tag 2 and a non-class-1 accessor (or a K = 3 record); the row-0 feed produces neither in these runs. [I] The missing item is the tag and class of the row-0 feed, not the source of input 15.
   - **Withdrawn (E9635):** the working note's statement that tag 0x25 "is the notify message" is withdrawn. The notify ISR `0x1E396C` maps the event id to a row only; the 0x25 is a constant of the DevPanel Outv execute (E9635, C9238).

## 1. Identities

| item | identity | label |
| --- | --- | --- |
| emulators commit (CP option) | `12005d85fb902e5361aca11b505c191f47a1c0f0` (origin main); test trim `0ce4a283092d47ff24cbc8d2569b8166a5bea206` | [O] |
| binary A, built from HEAD sources | sha256 `bb937f66014d704c...` (not used for any gate run) | [O] |
| binary B, used for all gate runs | `bins/e9634-12005d8-on-e9607eq/qemu-system-aarch64`, sha256 `1e89fd6984a959dd...`: the `mtgst-e9607eq` base sources plus the 12005d8 `sony-a6700-cp.c` diff (`patch -p3`, offsets only) | [O] |
| rung e9590 recorded binary | `3387daa2135eb4ff...` (manifest `identity.qemu_sha256`); preset `LEGACY_RUNG_QEMU` waives it | [O] |
| rung e9590 validated binary | `mtgst-e9607eq-fed95516` (preset `e9590`) | [O] |
| CP gates | `artifacts/a6700-boot/gates/e9637_cp_gates.txt`, sha256 `f1214dc0...` | [O] |
| AP gates | `artifacts/a6700-boot/gates/e9637_ap_gates.txt` (copy of `e9616_ap_gates.txt`, 229 labels, sha256 `90ce2284...`) | [O] |
| gate plugin | `artifacts/a6700-boot/plugins/mtgst-e9607/libpc_gate_trace.so` (the preset's) | [O] |

Why binary B and not HEAD: the AP `A6700CpStub` struct (`sony-a6700.c`) grew from 76376 to 76400 bytes through three opt-in ADF/IMG commits after the e9607eq base. The snapshot loader refuses a blob whose size differs (`a6700-snap blob: struct size 76376 in the stream, 76400 here`). The rebind waiver covers only the binary hash, not the blob size, so every build from HEAD refuses rung e9590 [O for binary A]. Binary B is the rung's validated base plus only the CP diff of this study.

## 2. Option interface (commit 12005d8)

- `cp-evr-diag-pulse=<N>`: unit-2 event input 0..31; `-1` (default) is off. Other values are refused.
- `cp-evr-diag-period-ns=<ns>`: 100000..1000000000; `0` (default) is off. Required with the input. The machine refuses an input without `cp-vph-sync=on` or without a period.
- Code path: `cp_vphs_set_status(m, in)`, a shared helper split out of `cp_vphs_event`. The pulse code is the same; the cp-vph-sync behaviour is unchanged.
- Snapshot: the blob `cp-evr-diag` exists only with the option on. The default vmstate is unchanged, so the controls load rung e9590 with the option off. [O]
- Banner on stderr: `DIAGNOSTIC STAND-IN (E9634, not a hardware model)`. Not in any preset or default.

## 3. Runs

Command shape (gated): `QBIN=<binary B> python artifacts/a6700-boot/analysis/notes/e9634/scripts/run_e9637.py --period-ns <ns> --input 15 -- --rung e9590 --preset e9637-diag --gates-cp ... --gates-ap ... --epoch 60000 --name <n> --prefix e9637`. The helper adds one preset row (the e9590 preset plus the rebind arguments and two `CP_MORE` tokens). Control: `a6700_gate_run --rung e9590 --preset e9590 --name bctl --prefix e9637`. Observer-free runs use no gate plugin and no gdbstub.

| run | binary | option | gates | verdict | wall | receipt |
| --- | --- | --- | --- | --- | --- | --- |
| `e9637-a1ms` | A | 1 ms | CP+AP | unreached: AP refused the rung (struct size); harness error, 0 epochs | 4 s | failed receipt, kept |
| `e9637-a16ms` | A | 16.7 ms | CP+AP | same | 4 s | failed receipt, kept |
| `e9637-ctl` | A | off | CP+AP | same | 4 s | failed receipt, kept |
| `e9637-b1ms` | B | 1 ms | CP+AP | reached 60000 | 443 s | WSL run root (not tracked) |
| `e9637-b16ms` | B | 16.7 ms | CP+AP | reached 60000 | 511 s | same |
| `e9637-bctl` | B | off | CP+AP | reached 60000 | 503 s | same (control) |
| `e9637-c1ms` | B | 1 ms | none (observer-free) | reached 60000 | 380 s | same |
| `e9637-cctl` | B | off | none (observer-free) | reached 60000 | 370 s | same (control) |

The failed receipts are kept and were not overwritten. The b-runs were launched three in parallel and the c-runs two in parallel. Pulse counts: 1 ms gives 27,099 pulses in epochs 32901 to 60000; 16.7 ms gives 1,622 pulses.

## 4. Chain step table (gated runs b1ms, b16ms; control bctl)

Counts are gate hits in the window; `r0/r1/r6` come from the REGS lines of each hit.

| step | gate | b1ms (1 ms) | b16ms (16.7 ms) | bctl (off) | verdict |
| --- | --- | --- | --- | --- | --- |
| 1 input 15 pulse, channel 6 status | pulse log; CHAN r6 = 6 | 27,072 (+27) | 1,621 (+1) | 0 | fired [O] |
| 2 INTID 0x29 dispatch | THUNK29 / DISP / STATUS / CLR | 27,884 | 2,433 | 812 (VPH ch 2 only) | fired [O] |
| 3 callback, delegate | CBK / CBKCALL / DELEG | 27,911 / 27,911 / 30,339 | 2,434 / 2,434 / 4,862 | 812 / 812 / 3,240 | fired [O] |
| 4 stub `0x6A7894` (sys-event 0) | STUB0 r0 = 0 | **27,099** | 1,622 | **0** | fired [O] |
| 5 notify(0), row 0 | NOTIFY r0 = 0; ROW0 (`0x90590819`) | 27,099; 27,912 | 1,622; 2,435 | 0; 813 (r0 = 5) | fired [O] |
| 6 DevPanel `0x1239438` walker | WALK r0 = `0x1239438` | **27,099, tag r1 = 0x25** | 1,622, tag 0x25 | 0 on DevPanel (813 on VdfDisplay `0x1201540`, tag 2) | ran, **tag 0x25, not 2** [O] |
| 6b DevPanel sweep | SWEEP r0 = `0x1239438` | 27,099 | 1,622 | 0 on DevPanel | ran, releases nothing [O] |
| 6c DevPanel accessor class | CTOR r3 = `0x1239438` | 27,100, all r2 = 1 | 1,623, all r2 = 1 | (all CTOR hits have r2 = 1) | no class-2 accessor [O] |
| 7 release: DevPanel execute | DPEXEC `0x6C746A` | **0** | 0 | 0 | not released [O-neg] |
| 7b DevPanel dispatch | DISP_DP `0x6C7280` | 1 (epoch 32931) | 1 | 1 | the 0x0119 record is dispatched once [O] |
| 7c reply sink (park) | REPLY_SINK `0x6D2416` | 1 (epoch 32931) | 1 | 1 | parked, as in control [O] |
| 7d validate execute arm | VBR_EXEC `0x1F86A6` | 54,198 (r6 = `0x16E7D7C` / `0x16E7D08`, other command objects) | 3,244 | 0 | other objects, not DevPanel [O] |
| 8 reply to AP for 0x0119 | no execute, no release | no | no | no | [O-neg] |
| 9 AP leaves AWAIT<1> | `E9574_RET_AWAIT1` `0x3230E60` | **0** | 0 | 0 | AP stays [O] |

AP side, identical in all gated runs: `E9574_AWAIT1_ENTRY` 1 hit (icount 17,817,929), `E9582_CHILD_AWAIT1` 1 (icount 12,860,121), `E9582_SENDWAIT_ENTRY` 6 (last at icount 12,869,379), `E9574_RET_AWAIT4` 1, `E9574_RET_AWAIT1` 0. No ADF send after AWAIT<1> entry.

Positive controls (F-041): the ch-2 VPH chain (THUNK29, DISP, NOTIFY) and the VdfDisplay walker (813 hits, tag 2) fire in every gated run. The option-off control shows CHAN r6 = 6 and STUB0 at zero.

Observer-free pair (c1ms and cctl; no gate plugin, no gdbstub): identical AP link traffic (36 `a6700-pull: DONE`, last `SERVE READ_REQ id 283`, 41 serve lines). The CP-side data that the AP pulls differs in content (the sha256 of two pulled DRAM blocks differs), so the diagnostic pulses change CP state, but no extra AP request follows. This pair is the E9211 control for the AP-stop wording; the AP UART logs are empty in this build, so the claim rests on the link traffic.

## 5. Conclusion on the hypothesis

- Links 1 to 6 are reachable with a pulse on input 15. The sys-event 0 path runs 27,099 times at 1 ms (1,622 at 16.7 ms). So the input-15 source is not what stops the chain at the firmware level [O] (C9233).
- Links 7 to 9 do not follow. The walker reaches DevPanel only with tag 0x25 and an accessor of class 1. No DPEXEC, no reply, no AP progress [O] (C9234).
- So the chain as written, "pulse input 15, walker, reply", fails at the walker's tag and class [I] (C9235). The row-0 feed carries walker tag 0x25 and class 1; E9637 had assumed tag 2. The release route R1 needs a tag-2 SysV record and a non-class-1 accessor on DevPanel, and neither appears. Route R2 (K = 3) is not produced by the AP either (E9637).
- The pulse is a diagnostic stand-in. Nothing here says what the real input 15 is, or whether a real pulse would carry a different tag (C9236).

## 6. Open questions and next boundary

1. [U] Where the walk tag 0x25 comes from. **Answered in E9635:** it is a literal of DevPanelCmdOutv execute `0x1F8884` (`movs r1,#0x25` at `0x1F89FE`), not a field of the notify message. The earlier question of whether a real source would send tag 2 remains open.
2. [U] Who builds a class-2 DevPanel accessor. None is reached in the window; the E9638 class-2 constructors are not reached for DevPanel. Next: static caller check of `0x6D1458` for the DevPanel `this`.
3. [U] The 54,198 execute-arm validates on other command objects (`0x16E7D7C`, `0x16E7D08`) in the diagnostic runs and not in the control. Not needed for the verdict.
4. The gate summary text omits the CP table for the diagnostic runs; the data are in the gate logs and the gate JSON.

## 7. Failed receipts and corrections

- `e9637-a1ms`, `e9637-a16ms`, `e9637-ctl`: built from HEAD (binary A). Refused at the AP snapshot load (struct size 76376 against 76400). This is not an option result. Kept.
- Earlier E9626 and E9627 notes did not record the struct-size dependency: rung e9590 loads only in builds whose AP `A6700CpStub` matches the e9607eq base.
- Superseded (E9635): "the walker tag 0x25 is the notify message" (sections 0 and 5, and the words "the row-0 feed (sys-event 0) carries tag 0x25 (the notify message)"). The 0x25 is a constant of DevPanelCmdOutv execute `0x1F8884`; the notify ISR `0x1E396C` maps the event id to a row only (E9635 section 0, items 1 and 2; C9237, C9238).
- Superseded (E9635 section 6): "SysV handler is vt+0x40 of `0xD047E0`" (the working note's wording). `0xD047E0` is `SystemCmdInit`; the SysV execute is vt+0x14 of `0xD0480C`, which is `0x1F5910` (C9245).
- Refined (E9635 section 6, item 5): "the DevPanel accessor is always class 1 and no promotion happens for DevPanel". The accessor is class 1 at construction and class 3 after the Outv class-1 arm and promotion, on each notify-generated record (C9240).
- Unchanged: the "no class-2 accessor" and the AP AWAIT<1> statements of this record remain valid for the diagnostic runs.
