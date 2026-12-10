# E9641 - three release-capable walk sites exist, and the one co-sim run without the input-15 stand-in never runs the DevPanel walk, so that run cannot test the release flag

- **Superseded in part by:** E9643 (section 0 item 7 is corrected there: without the stand-in the 0x0119 request still parks at 32931, and only the DevPanel Outv walks are absent; section 6 items 2 and 3 are settled there, the 815 count and r2 as the accessor). The rest stands. Corrections in section 6 also stand: the E9639 row of the existing-run table (the epoch range), the walk count that E9635 and this record report differently (55,013 raw, 27,099 DevPanel-only), the SysV subsystem (`r2 = 0x12059c0` here against `0x1201540` in E9634 and E9635), and the refinement of the status branch in E9636.
- **Date:** 2026-12-09. **Scope:** CP static decode of `cpapp-b.bin` (read-only `a6700_refs` and `a6700_disasm`, the decode helpers in the session scratchpad); mining of the existing gate logs (`e9635-g6`, `e9639-g2`, `e9639-g3`, `e9636-dp1`, `gate-e9640-a`, and the `e9616-a1` run cited for the SysV gate); one gate run `e9641-a`. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit.
- **Labels:** [O] observed (decoded bytes, gate counts, register values from the receipts); [I] inference; [A] assumption; [U] undetermined; [O-neg] zero hits in the stated window.
- **Stop claims:** none. The run is log-only (gate plugin, no `stop=`, no gdb), so it is observer-free under E9211.
- **Related:** E9637 (the park), E9635 (the tag and release walk), E9636 (the flag and its zero writers), E9639 (readiness writers, owner word, the AP id), E9640 (the AP route of the 54 sends, which the walk does not use).
- **Identities for `e9641-a`:** QEMU binary `bins/mb-03e91ef-1075b4b1/qemu-system-aarch64` (WSL build root, not tracked; sha256 `1075b4b1986546e474008a49002af8af58e065f8780bbbc4d2fccaf2be6cbdc1`), a different binary from the E9634-to-E9640 runs (which used `e9634-12005d8-on-e9607eq`). Gate plugin `artifacts/a6700-boot/plugins/mb-03e91ef/libpc_gate_trace.so`. Preset `e9590-head`. Machine barrier on (`--machine-barrier`). The layout rebind dropped the same AP and CP option set as the `e9590` preset runs (`layout_rebind` receipt). No `--cp-opt`, so **no diagnostic input-15 stand-in**.
- **Gate file:** `artifacts/a6700-boot/gates/e9641_cp_gates.txt` (9 CP gates including the control `ctl_cp_sys_ev_notify`; sha256 `5b8961e1...`). No AP gate file.
- **Command:** `python -m tools.research.a6700_gate_run --rung e9590 --preset e9590-head --machine-barrier --gates-cp artifacts/a6700-boot/gates/e9641_cp_gates.txt --epoch 60000 --name e9641-a --prefix e9641` (launched detached, with the system Python rather than the repository venv; wall 106 s, 3.92 ms per epoch, reached 60000).
- **Working notes (untracked):** `artifacts/a6700-boot/analysis/notes/e9641/e9641_release_paths.md`.

## 0. Answer in short

1. [O] **Three release-capable walk sites.** Every walk is the walker `0x6D138C` (factory vtable `0xD07598` slot 13), reached through `MsgAccessor vt+0x78` (forwarder `0x6CEF26`), which calls `[ref+0x10]->vt+0x34` with the tag in `r1`. A walk releases an entry only if its kind equals the tag, and only in the pool of the subsystem that `[ref+0x10]` names. Three sites use tag 2, which matches the kind-2 park of the 0x0119 record (C9258):
   - **P1** the DevPanel execute `0x1F8884`, tag-2 walk at `0x1F8A1E`, gated by `[[S+4]+0x30] == 0` (E9636).
   - **P2** the SystemCmdSysv execute `0x1F5910` (vt+0x14 of `0xD0480C`), tag-2 walk at `0x1F5980`, **ungated**. It releases the DevPanel entry only if a SysV ref sits in the DevPanel subsystem.
   - **P3** the SystemCmdPinRequestDisconnect execute `0x5A542C` (vt+0x14 of `0xE85B48`), tag-2 walk at `0x5A5512`, **ungated**. It matches a pin triple from the message and walks with tag 2 on the message's subsystem. Its constructor is `0xC1244E` (factory slot `0xFD15C4` + 1043 * 4, no RTTI).
   - About 60 of the 132 decoded `vt+0x78` sites take a computed tag (for example `ldrb [r6,#0x147]` at `0x4E60E2`, `ldrb.w [sb,#0x144]` at `0x6F130A`, `ldrb.w [r4,#0x146]` at `0x6F448A`). They were not analysed for a DevPanel ref [U]. This is an open gap in the enumeration.
2. [O] **P1 is the only site whose gate is a self-maintained flag.** The flag is zeroed only at `0x1F8922`, reached from the readiness-zero branch and the owner-mismatch branch of the same execute (E9636, C9248).
3. [O] **Trigger status of P1, from existing runs.** Readiness zero happens only at epoch 32901, before the park at 32931. The owner mismatch never happens (`E+0` is 0 in all 54,196 compares, and the subsystem owner is 0, E9639). So after the park the flag is nonzero and P1 cannot release (C9248, C9249).
4. [O] **P2 runs on one subsystem only.** In `e9641-a`, the SysV gate `E9641_SYSV` fires 813 times with `r2 = 0x12059c0` in every hit (receipt, `--values`). In `e9616-a1` (cited from its notes, not re-read here) the same gate fired 18 times with `r2 = 0x12059c0`, up to epoch 33471. The DevPanel subsystem `0x1239438` never appears as the SysV executor (C9259). The walked subsystem of those 813 walks is named `0x1201540` (VdfDisplay) in E9634 and E9635; see section 6, item 3.
5. [O] **P3 never runs in the co-sim window.** In `e9641-a`, `E9641_DISC` (`0x5A542C` entry), `E9641_DISC_T2` (`0x5A5512`) and `E9641_CTOR` (`0xC1244E`) all have 0 hits over epochs 32900 to 60000. The sys-event control fired 813 times, so the CP was live (C9259).
6. [O] **The DevPanel path does not run in `e9641-a`.** `E9641_CTL_T25` (`0x1F8A06`), which is the gate the note labels the positive control for the DevPanel walk, has 0 hits, and so do `E9641_T2_DP` (`0x1F8A1E`), `E9641_ZERO` and `E9641_OWNR`. The run had no `cp-evr-diag-pulse` option. The control in this run fired 813 times. The runs with the stand-in (`e9636-dp1`, `e9639-g2`) fired the control 27,912 times, and `e9635-g6` shows 27,099 DevPanel walks. So the zero counts for P1 in `e9641-a` are a missing input, not evidence about the flag (C9261).
7. **Verdict (co-sim, E9641).**
   - Without the unit-2 input-15 stand-in, the DevPanel notify never runs in the co-sim, and the 0x0119 request is not a DevPanel record there [O]. **Corrected by E9643 (section 4 item 1):** the 0x0119 request is a DevPanel record and parks at 32931 without the stand-in; what does not run is the DevPanel Outv execute and its walks. Classification: **missing hardware model** (the source of unit-2 router input 15, which sys-event 0 maps to DevPanel row 0; no co-sim source, C9236).
   - With the stand-in (E9635 and E9639 runs), the DevPanel walk runs and the release is blocked by the flag. Classification: **firmware path not reached** (the zero path is not reached after epoch 32931; E9636, E9639).
   - **Real-camera release path: not determined.** The static candidates are P1 with a readiness reset or an owner mismatch (both CP-internal, trigger unknown [U]), and P3 (ungated, sender unknown [U]). P2 needs a SysV ref on the DevPanel subsystem, and no sender for that is known [U] (C9260).
8. **Next blockage (concrete).**
   - (a) Identify the sender of the PinRequestDisconnect message. Decode the create function of factory slot `0xFD15C4` + 1043 (`0xFD2610`) to its class and command id, then find that command in the AP ADF tables. If an AP command exists and the co-sim AP never sends it, the missing input is on the AP for P3. Static only.
   - (b) Find the writers of the subsystem owner word (`S.vt+0xA0` backing field) and the callers of the readiness stores (E9639 section 5, items 1 and 4). Static only.
   - (c) The unit-2 input-15 source (C9236). It needs a hardware-side source, not a run.

## 1. Walk-site inventory (static)

| site | function | tag | ref subsystem | gated | note |
| --- | --- | --- | --- | --- | --- |
| `0x1F8A06` | DevPanelCmdOutv execute `0x1F8884` | 0x25 (`movs r1,#0x25` at `0x1F89FE`) | DevPanel (`fb`) | no | kind 0x25 matches no DevPanel entry [O] |
| `0x1F8A1E` | same | 2 (`movs r1,#2` at `0x1F8A16`) | DevPanel | flag `[[fb+4]+0x30] == 0` (`cbnz` at `0x1F8A12`) | P1 |
| `0x1F5980` | SystemCmdSysv execute `0x1F5910` | 2 (`movs r1,#2` at `0x1F5976`) | the SysV ref's subsystem | no | P2 |
| `0x1F5D1C` | same | 0xB | - | - | not a release tag for kind 2 [O] |
| `0x5A5512` | SystemCmdPinRequestDisconnect execute `0x5A542C` | 2 (constant) | the message's subsystem `[msg+0x10]` | no | P3 |

- The execute `0x1F8884` is vt+0x14 of five DevCmdOutv vtables (`0xD04F5C`, `0xD058E0`, `0xD05D48`, `0xD05D90`, `0xD06060`). Its only walk sites are the two above.
- The other DevPanelCmdOutv slots of `0xD06060` (slot 2 `0x1F8680`; slot 4 `0x6BD50C`, the class-1 arm that writes kind 1; slots 8 to 12 `0x6C70F0`, `0x6BD794`, `0x6BD7B6`, `0x6BD92E`, `0x6BDBD6`) were not decoded for list or counter writes [U].
- The walker has no direct call. It is reached only through the vt+0x34 of the factory and subsystem objects. The 645-line vt+0x34 site list was not narrowed to DevPanel [U].

## 2. P1 flag, from the decode (`0x1F8884`, Thumb)

- `0x1F88B4` to `0x1F88BE`: readiness getter `vt+0x3E8` of S; `cbz` to `0x1F8916`.
- `0x1F8916` to `0x1F8920`: `movs r1,#1; blx vt+0x3EC` (readiness := 1); falls to `0x1F8922`.
- `0x1F8922` to `0x1F892C`: `movs r1,#0; blx vt+0xB0` (flag := 0) on S.
- `0x1F88C0` to `0x1F88E4`: owner compare, `r0 = S.vt+0xA0()` masked to 24 bits and `r2 = [E]` masked the same way; `bne 0x1F8922` on mismatch.
- `0x1F88E6` to `0x1F88F2`: `r1 = vt+0xC4(S)`; `cmp r0,#4`, `bne 0x1F8930`.
- `0x1F8930` to `0x1F893E`: `r1 = vt+0xAC(S) + 1` (or `+2` on the `0x12` status path); `blx sb` (the `vt+0xB0` setter). The per-execute increment.
- `0x1F8A0A` to `0x1F8A12`: `r0 = vt+0xAC(S)`; `cbnz r0 -> 0x1F8A6E` (skip the tag-2 walk).

So the flag is `[[S+4]+0x30]`, read through `vt+0xAC`, written only through `vt+0xB0`. The zero write is `0x1F8922` [O]. E9636 gives the full decode.

## 3. Existing run data (mined from receipts; no run)

| label | run | hits | epochs | reading |
| --- | --- | ---: | --- | --- |
| `E9635_T2` (`0x1F8A1E`) | `e9635-g6` | 2 | 32901 | the two init executes only [O] |
| `E9635_WALK` (`0x1F8A06`) | `e9635-g6` | 55,013 raw | 32901 to 59999 | raw label count over all DevPanelCmdOutv executes; E9635 reports the DevPanel-only subset as 27,099 (section 6, item 2) |
| `E9635_PRED` (`vt+0xAC` read) | `e9635-g6` | 54,198 | 32901 to 59999 | 2 zero (init) [O] |
| `E9635_OUTV` (`0x1F8884` execute) | `e9635-g6` | 54,198 | 32901 to 59999 | both DevPanel subsystems [O] |
| `E9639_RDY` (`0x1F88BE`) | `e9639-g2` | 54,198 | 32901 to 59999 | readiness checked every execute [O] (section 6, item 1) |
| `E9636_CMP` (`0x1F88E4`) | `e9636-dp1` | 54,196 | 32902 to 59999 | `E+0` = 0 in all compares [O] (E9639 section 2) |
| `E9604_CP_DISPX_1F5910` (SysV) | `e9616-a1` (cited) | 18 | 32904 to 33471 | `r2 = 0x12059c0` only [O, per the note] |
| `E9640_TRANSPORT` | `gate-e9640-a` | 0 | | the AP transport branch is never taken for the 54 sends [O] (E9640) |

## 4. Run `e9641-a` (the one run of this study)

- **Why needed.** The static inventory left one dynamic question open: whether P2 (SysV on the DevPanel subsystem) or P3 (PinRequestDisconnect) occurs in the co-sim window. No existing run had gates on P3 (`0x5A542C`, `0x5A5512`, `0xC1244E` appear in no earlier gate file), and the P2 gate in `e9616-a1` covered only epochs to 33471 with a single subsystem.
- **Options.** Preset `e9590-head` only. No `cp-evr-diag-pulse` and no `cp-evr-diag-period-ns`. This is the main limitation: the run cannot say anything about P1's flag under a real input (item 6 of section 0).
- **Receipts** (WSL run root, not tracked): `e9641-a.gate.json`, `e9641-a.console`, `e9641-a.env`, and the CP log. `layout_rebind` lists the dropped options. `machine_barrier_stats`: 209 holds, 26,891 skipped, 0 row mismatches. The AP log is absent (no AP gates).

| gate | hits | epochs | role |
| --- | ---: | --- | --- |
| `E9641_CTL_T25` (`0x1F8A06`) | 0 | | the DevPanel walk; the note's positive control for P1 |
| `E9641_T2_DP` (`0x1F8A1E`) | 0 | | P1 release walk |
| `E9641_ZERO` (`0x1F8922`) | 0 | | P1 zero write (deref `[S+4]`) |
| `E9641_OWNR` (`0x1F88E4`) | 0 | | P1 owner compare |
| `E9641_SYSV` (`0x1F5910`) | 813 | 32904 to 59998 | P2 SysV executor; `r2 = 0x12059c0` in all 813 hits; deref `r2+0` = `046cd000` in all 813 |
| `E9641_DISC` (`0x5A542C`) | 0 | | P3 execute entry |
| `E9641_DISC_T2` (`0x5A5512`) | 0 | | P3 tag-2 walk |
| `E9641_CTOR` (`0xC1244E`) | 0 | | P3 message constructor |
| `ctl_cp_sys_ev_notify` (control) | 813 | 32904 to 59998 | the sys-event control; with the stand-in it is 27,912 |

- **Verdict.** Reached epoch 60000 (the harness reached). The DevPanel gates are 0 and the control is 813. The result is consistent with E9635 control `g4`, which had 0 for the DevPanel labels, and with the note that the run has no stand-in.
- **Repeatability.** Not repeated (owner rule: no verification runs).

## 5. Open questions and next boundary

1. [U] The sender of the PinRequestDisconnect message (P3): factory slot `0xFD15C4` + 1043 and constructor `0xC1244E`. Next: decode the create dispatch to a class and command id, then find the AP command. Static.
2. [U] The writers of the owner word (`S.vt+0xA0` backing field) and of the readiness stores (E9639 section 5). Static, then a gate only if a writer is found on a live path.
3. [U] The unit-2 input-15 source (C9236). The hardware identity is still missing.
4. [U] About 60 computed-tag `vt+0x78` sites and the DevPanel vtable bodies at slots 8 to 12 are not checked for list or counter writes.
5. [U] One P1 run with the input-15 stand-in and the P1 and P3 gates in one set would show P3's state with a live DevPanel. It was not made, because no decision depends on it yet.

## 6. Corrections and discrepancies

1. [O] The working note's existing-run table gives the epoch range of `E9639_RDY` as 32901 to 42902. The receipt of `e9639-g2` gives 32901 to 59999 for the 54,198 hits, which is what E9639 states. This record uses the receipt.
2. [O] E9635 reports `E9635_WALK` as 27,099 (the DevPanel subset, by the subsystem register). The raw label count of `e9635-g6` is 55,013, which the working note quotes. This record reports both. The difference from the 54,198 Outv executes (815) is not resolved [U].
3. [U] **SysV subsystem.** `E9641_SYSV` shows `r2 = 0x12059c0` on all 813 hits. E9634 and E9635 name the walked subsystem of the same 813 tag-2 walks as `VdfDisplay 0x1201540`. The gate comment calls `r2` the executing subsystem; the two addresses differ, so either `r2` is the SysV ref and `0x1201540` is the subsystem it names, or one of the two readings is wrong. Not settled here. Either way, the DevPanel subsystem `0x1239438` is not the SysV executor in this run, so P2 does not release the DevPanel entry.
4. [O] The working note says the status branch "only increments". E9636 shows that a status of 4 adds 1 or 2, and any other status adds 1. E9636 section 0 item 3 carries the refinement.
5. [O] The working note's section 5 asks for the writers of the owner word and of the readiness stores. E9636 (C9248) decodes the zero write of the flag. The readiness stores are E9639 section 1, which leaves their real-camera triggers open. The owner-word producer is E9639 section 2 (C9252).
