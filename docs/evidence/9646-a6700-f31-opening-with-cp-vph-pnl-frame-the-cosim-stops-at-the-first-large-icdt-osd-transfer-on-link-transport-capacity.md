# E9646 - F31 opening: with cp-vph-pnl-frame the co-sim stops at the first large Icdt OSD transfer on link transport capacity (harness errors at epochs 40703 and 40715)

- **Superseded in part by:** none. Opens frontier F31 from F29 (F29 is resolved by E9644 for its own blocker only). Companion of E9647 (static pass on the same run, which corrects the H3 reading of section 3 below) and E9644 (the opt-in model used here).
- **Frontier id:** F31 (`docs/a6700-cp/frontier/F31.toml`). The notes, commits and gate file call it F30. F30 is the older map frontier of E9618 and E9622 (panel-reverse mode) and is not touched here.
- **Date:** 2026-12-09. **Scope:** two finding runs of the co-sim from rung e9590 with the opt-in model `cp-vph-pnl-frame=on`, both log-only gate runs with no probe, plus offline reads of their receipts and the F31 table. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra write or tracked-file edit beyond this record, the claim map, the annotation ledger and the frontier table. This record reads the receipts of the two runs; it does not start a run.
- **Labels:** [O] observed (a log line, a receipt, a gate count or a decode); [O-neg] gate with 0 hits in a stated window; [I] inference; [A] assumption; [U] undetermined.
- **Identities:** CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (the image of E9644; its hash is not restated in the source notes). Model: emulators `29f2326` (`cp-vph-pnl-frame`, default off). Binary `bins/e9644-acf6d1a6` (WSL `/home/simon/qemu-a6700-build/bins/e9644-acf6d1a6/qemu-system-aarch64`), loaded with a recorded rebind: `A6700_REBIND_QEMU` 3387daa2... to acf6d1a6..., plus `A6700_REBIND_DROPPED_OPTS` and `A6700_REBIND_DROPPED_CP_ARGS` (the same rebind as E9644 `e9644-m2`). Rung `e9590` (preset `e9590-head`). Gate file `artifacts/a6700-boot/gates/e9644_cp_gates.txt`.
- **Receipts (WSL home, not tracked):** `~/a6700-runs/e9646-l1/` and `~/a6700-runs/e9646-l2/` (`harness.json`, `harness.log`, `runner.out`, `cp-runner.out`, `timebase-samples.jsonl`); gate state `~/a6700-runs/e9646-l1.gate.json` and `e9646-l2.gate.json`.
- **Notes (git-ignored working notes):** `artifacts/a6700-boot/analysis/notes/e9646/e9646_f30_open.md` (the note this record summarises), `cp_waits_l2.txt`, `irqs_l2.txt`, `mmio_unmodelled_l2.txt`, `mmio_all_l2.txt`, and the launcher `scripts/run_l1.sh`.
- **Commits:** `3b1f4ac5e` (table opened as F30; now F31, see `12522b93b`), `f6f7543f4` (ledger entries with `note:E9646`, friction F-142).
- **Related:** E9644 (the model and the E9644 `e9644-m2` run that F31 starts from), E9647 (static pass on the H2, H3, H4 and H7 rows), E9211 (observer-free rule; both runs are log-only, so no stop claim here relies on gdb).

## 0. Answers in short

1. [O] With the model on, the co-sim from rung e9590 gets past epoch 40000 (E9644 stopped there). At epoch 40706 the AP sends the av-cam osdTrans request `0x2001`, the real CP answers, and at epoch 40715 the AP starts the Icdt q=5 list into CP DRAM (section 2).
2. [O] Both runs end with the harness error "3880 outbound link bytes are queued in the machine at a boundary". The run l1 (no machine barrier) stopped at epoch 40703 and run l2 (machine barrier) at epoch 40715. The stop is the same transfer in both runs.
3. [I] The cause is the AP link backlog: the endpoint retries queued bytes only from a `QEMU_CLOCK_VIRTUAL` timer, and that clock is stopped at the boundary pause, so the backlog cannot drain before the delivery check. It is a transport gap in the emulator and harness, not a firmware or hardware-contract gap. It is logged as friction F-142 (bug) (section 2).
4. [O] Up to the stop, the DevPanel path, the CP doorbell path and the SINK pool releases ran without a failure. The next firmware question is the osdTrans hand-off (F31-H2), which E9647 prepares statically (section 3).

## 1. Runs

| Run | Setup | Result | Wall time (runner) |
|---|---|---|---|
| `e9646-l1` | rung e9590, preset `e9590-head`, `--qbin` the binary above, `--cp-opt cp-vph-pnl-frame=on`, gates `e9644_cp_gates.txt`, `--trace both`, saves from epoch 45000 every 5000, target epoch 80000, no machine barrier. Launcher `scripts/run_l1.sh` (`EPOCH` default 80000, `E9646_RUN=l1`) | Harness verdict error at epoch 40703 ("3880 outbound link bytes are queued in the machine at a boundary"). No save taken; the first save was due at 45000 | 61.6 s |
| `e9646-l2` | the same setup with `--machine-barrier` and `--trace-dump-every 1000`, no saves | Harness verdict error at epoch 40715, same message. Gate state `last_epoch_seen` 40716 | 77.6 s |

- [O] `harness.json` of l2 has `machine_barrier.enabled = true`; l1 has no barrier key.
- [O] `runner.out` of both runs says `verdict=peer-stop` ("QEMU quit on the harness's QMP request before this machine reached a verdict"). That is the stop after the harness error. This record uses the harness verdict, which is the error.
- [O] No probe was used. No `cp-evr-diag-pulse` and no `cp-evr-diag-input`.
- [U] The note gives the wall times as about 2 min (l1) and about 80 s (l2). The runner values above are the receipts.

## 2. The stop: the Icdt q=5 OSD transfer

- [O] Epoch 40706: AP request #573 to queue `0x9281074E`, len 8, cmd `0x2001` (av-cam osdTrans; reply-wait per `analysis/cp-9281074e-decode.md`). The CP receives it on queue `0x074E` (one `osal_snd_msg` from the link receiver).
- [O] The real CP answers: CP ring descriptors #810 and #812, and AP pulls of CP `0x1E1E4C0` with len 0x20 and 0x28.
- [O] Epoch 40711: request #574 to `0x9061003C` (DMM/icdt), len 0x28.
- [O] Epoch 40715: the AP starts the Icdt q=5 list (`cp-link-icdt-dma`). The data goes as `CP_DRAM` WRITE frames of 3840 bytes to CP PA `0x3A64xxxx` to `0x3A6Dxxxx`.
- [O] Count: `harness.log` has 206 `bridge ap->cp: WRITE (space CP_DRAM ...)` lines tagged `epoch=40715` in l2. 206 x 3840 = 791,040 bytes (about 0.8 MB). The F31 statement says "about 207"; the exact count is 206. In l1 the same kind of line stops at epoch 40703 with 140 lines.
- [O] The note reports the socket refusing bytes ("peer is not taking bytes: frame buffered (3880 bytes pending)"). A grep of `harness.log` for that wording found no match, so this line rests on the note; the harness error line below is checked in the log.
- [O] At the boundary the harness reports `bridge ended ... error=timebase: ap: 3880 outbound link bytes are queued in the machine at a boundary (the socket refused them during the epoch); their delivery epoch would depend on host timing`, then `harness verdict: error`.
- [I] Cause (from the note's code reading of `sony-a6700.c` `a6700_link_txq_drain` and `a6700_timebase.py` `delivery_lag`, not re-read for this record): the endpoint retries the backlog only from a `QEMU_CLOCK_VIRTUAL` timer. While both machines are paused that clock does not advance, so the 3880 bytes cannot leave the machine queue, and `delivery_lag` fails closed. The per-epoch link throughput is exceeded by one large transfer.
- [I] Classification: not firmware, not an AP input and not a hardware device contract. It is a transport gap in the AP PCIe eDMA path (`cp-link-icdt-dma`) to the CP DRAM link frames. Every co-sim from rung e9590 with the model that reaches this transfer ends here. Friction F-142 (bug) is logged in `docs/a6700-cp/DEV_FRICTION.md`.
- [A] The stop does not depend on host timing: the two runs differ in barrier setting and stop at different epochs (40703, 40715) with the same message and the same transfer. The note calls the stop deterministic. This record has two runs only.
- [O] AP UART (note): `scr0039_boot -> rep_boot -> rep_shooting`, `dlg_etc019` (NTSC notice), `scr0132_0001`, the login table and the `BSA_trace ... BTM_SetTraceLevel` line. The last line is at 35.1 s. This is the screen sequence of E9644 `e9644-m2` with real CP replies.

## 3. Wide questions (window 32900 to 40715 on `e9646-l2`)

- [O] Waits (`a6700_cp_waits --rung e9590 --run`, `cp_waits_l2.txt`): 39 OSAL queues were signalled in the window; no queue has pending > 0 without a signal. The per-frame queues (0x0E, 0x3F, 0x48, 0x464, 0x74C, 0x818 to 0x81A, 0x786 x469) run at the VPH_PNL rate. The task states are the rung's (e9590), not the end state, because the tool reads the rung.
- [O-neg] CP gates with 0 hits up to 40715: `E9644_DISC`, `DISC_T2`, `DCTOR` (F29 P3), `K3` (R2), `RDY754`, `RDY6D2`, `RDY75D`, `RDY9DC` (F29-H1 stores), `UPDYPIN`, `RXALLOC` and `DP_DEFER`.
- [O] IRQs enabled but never raised (`irqs_l2.txt`): 140 INTIDs, including all SGIs and most SPIs, so the list does not single out a blocker. VPH INTIDs 0xC5, 0xC6 and 0x29 are acknowledged.
- [O] Unmodelled MMIO (`mmio_unmodelled_l2.txt`): `0xF4810180` R780 W28 (pc 0xBEF618); `0xF100F014` and `0xF1010014` R391 each (pc 0xBDE9FC); `0xF48A1014` R235 (pc 0x50FDAC); `0xF48ABE14` R235 (pc 0xB46CB0); `0xF12500C0` R232. [I] None of them blocks in the window. The `0xF48A1014` entry is F31-H3; E9647 refutes it as a blocker and corrects the note's error-path reading.
- [O] Stand-ins on the AP path (M6 line): the only AP stand-in option is `cp-stub=on` ("read-only observer, handshake pulses only"). There is no `cp-peer`, `cp-seq-probe` or `cp-osd-reply` option. The CP payloads the AP gets are from firmware: 334 serve-pull READ_RESP with status 0, and CP ring WRITEs and descriptors from the real CP, including the osdTrans `0x2001` reply. The remaining CP-side inputs are the map-A Backup overlays (E9446, E9513) and the idt_cam preload [A]. This is F31-H4.
- [O] DevPanel path: DISP_DP 3; DPEXEC 3 (pc 0x6C746A, owner gate passed); DP_REPLY 3 with r2 = 0 (status 0); DP_DEFER 0. SINK 7: two objects, 0x12016E0 (4 hits) and 0x12395D8 (3 hits), the last at about epoch 35396.
- [O] Pool words of base 0x12016E8 (VdfDisplay 0x1201540 + 0x1A8): the used-list tail +0x3D40 was last written by `CpMsgPool_Free` 0x6D257A at about 35396, and the ring index +0x3D44 by the same free (0x6D25BC). [I] Four allocations and four frees, so all four SINK entries were returned by about 35396. This is F31-H5.
- [U] The AP `never-ran` query on the AWAIT return addresses was not run for this record (friction F-140 from E9644: more than 300 s).

## 4. Model contract of `cp-vph-pnl-frame` (F31-H6): static argument, still open

The note gives a static argument for default-on. It is recorded here as [I], with the open items it lists. E9647 section 1.4 raises a rate conflict (section 6 below).

- [I] Clock: the stored VPH_PNL period 0x800DBF23 gives 900,900 clocks, which is 27 MHz x 1001 / 30000 (one NTSC frame, 33.367 ms). The AP NTSC notice `dlg_etc019` (E9445) agrees with that. The 27 MHz is an assumption [A].
- [I] VFC2 has no per-counter source select. VFC_CONTROL bit 4 is `mtg_vfc_set_sync_sel_inputv` (handler 0xB7A2BE, setter 0xB84726), bits 10:8 are `..._refv` (0xB7A350, setter 0xB8476A), and bit 0 is `..._camv` (handler 0xB7A22D, not a function in the shared Ghidra). Bits 16+k are the per-VFC reset timing. VFC_EN bit k starts a counter and VFC_RESET bit k resets it.
- [I] Counter semantics: VTM 0x6717A4 uses MAIN_L[23:0] as a 24-bit frame number of sync k, relative to VFC9 in modes 0, 2 and 1. The model implements MAIN_L[23:0] += 1 per frame with bits 31:24 kept.
- [O] The test pairing: MTG test 0x1A25E0 case 0x24B reads VFC index 8 and 1, configures and enables VPH_PNL (0xB7D3FA, 0xB817FC, 0xB8179C(1)), waits 1 s, re-reads, and measures with sync 1 (0x673B06, 0x670D12, 0x6717A4). Case 0x24C does the same with index 2 and VPH_LINE.
- [I] Open items: the VFC2 to VPH_PNL pairing rests on that test command; input 15 = VPH_PNL frame sync [I]; counter-before-pulse order [A]; the increment edge and the phase against input 24 [U]; SUB, VFC_RESET and reset-timing semantics [U] (not used from the rung).
- [U] The camera read in the frontier table (`kind = camera`, needs the owner's go-ahead) was not done. Nothing in these two runs needs the open items.

## 5. Ledger (`annotations add cp function --no-apply`, evidence `note:E9646`)

Committed in `f6f7543f4`, `docs/map/annotations/cp.toml`: `CpMsgPool_Alloc` 0x6D24B2, `CpMsgPool_Free` 0x6D2540, `CpMsgPool_ParkReply` 0x6D2416, `Abb_DrvHbrwGetAccessPointerAddress` 0x50FD98 (renamed to `...Now` by E9647), `MTG_DbgVfcSetSyncSelInputv` 0xB7A2BE and `MTG_DbgVfcSetSyncSelRefv` 0xB7A350. The note reports `annotations check` with 0 errors. The VFC control setters 0xB846E2, 0xB84726 and 0xB8476A were not renamed (left to the coordinator).

## 6. Frontier status and next boundary

- [I] F31 is open. Table `docs/a6700-cp/frontier/F31.toml`, states at the time of writing:
  - F31-H1 (transport) open, evidence `note:E9646` (here as E9646). Cause [I]; the fix must not drop or reorder frames. Direction from the note: flush or drain the machine outbound queue while paused before the boundary sample, or pace the eDMA list by link credit. No fidelity guard should be relaxed for it.
  - F31-H2 (osdTrans hand-off) open; the static preparation is in E9647.
  - F31-H3 refuted (benign), F31-H4 supported, F31-H5 supported, F31-H7 open: see E9647.
  - F31-H6 open (section 4 above, and the conflict in section 6 of this record's text below).
- Next boundary: the transport fix in emulator and harness (a separate change), then one finding run past 40715 on the E9647 gates. No run of that kind is recorded here.

**Conflict on H6 (recorded, not resolved here):** the frontier table's H6 owner note says "closed statically by E9646 [I-strong]". E9647 section 1.4 keeps a cross-check open: the Abb five-sequence (800, 801 x4 per five ticks) implies a 48 kHz sample count per 59.94 Hz tick, but the co-sim tick runs at the 29.97 Hz VPH_PNL rate, which would see 1601/1602 deltas. E9647 says this bears on the 27 MHz / 29.97 Hz reading of section 4 (an exact 59.94 Hz count would need 54 MHz). H6 stays open in the table.

## 7. Failures and limits

- Both runs ended in the harness error. No rung past 40000 was saved: l1 was due to save at 45000 and stopped at 40703, and l2 had no saves.
- The runs are finding runs only. Each one stops at the transfer and says nothing about the firmware after it.
- The `never-ran` check of AP return addresses was not run for this record (F-140).
- `wsl.exe` launches from PowerShell and from Git Bash broke on quoting, and `$NAME` in WSL is preset to the host name, so the first launcher named a run `Desktop`. The F-139 recipe (a script in the notes `scripts/` folder, run with `wsl.exe bash /mnt/c/...`) worked. This is logged in `DEV_FRICTION.md`.

## 8. Repeatability and next boundary

- [A] Two runs with different barrier settings give the same transfer and the same message, which is the basis of "deterministic" in the note. Repeatability beyond two runs is not tested.
- [O] Open items: whether the drain rate per epoch, once fixed, lets the transfer finish within an epoch [U]; who reads the transferred OSD buffer (the reader behind `this+0x11C` was not located, E9647 section 3) [U]; the whole firmware behaviour after the q=5 transfer (F31-H2) [U].
- Next boundary: transport flow control (emulator and harness), then the E9647 gate run past 40715 (F31-H2 discriminators D1 to D4 in E9647 section 3.3).
