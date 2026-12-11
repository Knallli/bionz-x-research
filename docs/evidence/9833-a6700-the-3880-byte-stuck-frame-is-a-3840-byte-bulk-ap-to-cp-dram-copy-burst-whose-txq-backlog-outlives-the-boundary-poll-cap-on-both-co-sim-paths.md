# E9833 - the 3880-byte stuck frame is a 3840-byte bulk AP->CP DRAM-copy burst whose txq backlog outlives the boundary poll cap on both co-sim paths (cold 29024 + resume 46307)

Date: 2026-12-11. Round E9833 (continues the E9832 boundary-46307 finding). Tools: static analysis
of the link-bridge delivery code (`tools/research/a6700_timebase.py`, emulators
`hw/arm/sony-a6700-cp.c` link txq) plus the EXISTING E9832/E9828 receipts (no new run). No
camera/USB/SD/host `/dev/mem` access; no emulator code changed.

## Question

E9832 found the extended resume window blocks at boundary 46307 on a 3880-byte stuck outbound
AP->CP frame - the same signature as the cold media-detection crash at boundary 29024 (E9828). This
round identifies what the 3880-byte frame is and why it stalls, from the code and the existing
receipts, before any new run.

## Observations [O]

1. **Stall sequence at epoch 46306** (E9832 run `e9833-m2-long50k`, `ap/model.log` lines
   4345-4360): `a6700-pciedma: link route bank A q=0 cmd=0x300: A1 AP send -> CP ring LOW window
   page 0 slot 53 epoch=46306`, then a burst of `WRITE #1408/#1472/#1536/#1600/#1664 to peer: parts
   1 bytes 3840` (part PAs `0x3a79a800/0x3a7d6800/0x3a812800/0x3a84e800/0x3a88a800`, stride
   `0x3C000`), then `a6700-cp-link: peer is not taking bytes: frame buffered (3880 bytes pending,
   1 buffered so far)` -> `discarding 3880 backlog bytes the peer never took; the link is closed`.
2. **The CP side RECEIVED the transfer** (`cp/stderr.log` lines 13635-13640): `DRAM-WRITE
   #384/#448/#512/#576 [PA 0x3a7b9700/0x3a7f5700/0x3a831700/0x3a86d700 len 3840] (1472000/1717760/
   1963520/2209280 bytes in total)`, first 16 bytes zero - an AP-DRAM-source (stride `0x3C000`) ->
   CP-DRAM-dest (stride `0x3C000`, offset `0x1EF00`) bulk strided copy, 2.2 MB+ and still growing
   at the log end.
3. **The bridge was delivering** (`harness.log`): many `bridge ap->cp: WRITE (space CP_DRAM kept;
   one part, PA 0x1B800000..0x3FFFFFFF) epoch=46306`, then `boundary 46307: link delivery not
   acknowledged after 1000 polls: ap has 3880 outbound link bytes queued in the machine, ap sent
   3796 frames, bridge read 3795`; both machines exited 0 (clean shutdown after the verdict).
4. **The delivery code** (`tools/research/a6700_timebase.py`): `delivery_lag` treats bytes parked in
   the machine's own outbound queue (`txq_len`) as lag, not an error (F-142) - the machine drains
   that queue from a main-loop POLLOUT watch that runs while paused, "as the bridge reads", so the
   boundary waits for it; "a machine binary without the watch never drains it, and the poll bound
   then fails the boundary." `advance()` polls (drain -> flush -> delivery check) until delivered or
   `MAX_BARRIER_POLLS` (1000), with no timer wait.
5. **The txq code** (emulators `hw/arm/sony-a6700-cp.c`): `CP_LINK_TXQ_MAX = 8*1024` (holds ~2
   frames of 3840 B), `CP_LINK_MAX_PAYLOAD = 0x1000` (a 3840 B frame fits); `cp_link_txq_push`
   buffers a frame when the direct socket write is partial/full and logs "peer is not taking bytes";
   `cp_link_txq_drain` writes the txq to the chardev, and on EAGAIN re-arms a `QEMU_CLOCK_VIRTUAL`
   retry timer plus a `qemu_chr_fe_add_watch` POLLOUT watch (the F-142 main-loop source).
6. **Cold/resume convergence confirmed by receipts:** the cold crash `gate-e9827-draw-noopt`
   (boundary 29024, E9828/C9434) shows the identical pattern - `WRITE #704 to peer: parts 1 bytes
   3840` (line 1956), `peer is not taking bytes: frame buffered (3880 bytes pending, 1 buffered so
   far)` (line 1958), `discarding 3880 backlog bytes` (line 1959). Same 3840-byte frame, same
   3880-byte backlog, same mechanism on both paths.

## Inference [I]

- The 3880-byte "stuck frame" is a **3840-byte AP->CP DRAM-copy frame** (+ 40-byte link header).
  Mechanism: the AP initiates a bulk strided DRAM-copy burst (3840-byte blocks); the AP link
  device's txq (8 KiB, ~2 frames) fills faster than the bridge/peer consumes; the last frame is
  buffered in txq ("peer is not taking bytes"); at the lockstep boundary the AP is paused and the
  boundary delivery check (1000 polls, no timer wait) cannot drain the txq backlog to the
  socket/bridge -> the watchdog fails the boundary.
- This is the SINGLE mechanism behind both the cold blocker (E9828 "media-detection link exchange"
  at 29024) and the resume blocker (E9832 boundary 46307): the link bridge's boundary delivery
  cannot keep up with the AP's bulk AP->CP transfer bursts. The 3840-byte transfer occurs at cold
  media detection AND at resume UI-settled (epoch 46306); the identical frame size suggests the
  same message type, but the AP-side sender is not identified.
- This refines E9828/C9434: the cold blocker is not specifically "media detection" - it is a bulk
  AP->CP DRAM-copy burst that the boundary cannot deliver, which happens to fire during media
  detection on cold and at UI-settled on resume.

## Assumptions, failures, limits

- [U] Why the txq backlog does not drain within 1000 polls while paused: socket send buffer full?
  the POLLOUT watch (F-142) not firing on the paused machine's main loop? bridge delivery to the
  CP blocked? This needs a machine-side/runtime investigation (emulators `cp_link_txq_drain` /
  `qemu_chr_fe_add_watch` path while paused); static analysis + the existing receipts are exhausted.
- [U] What the 3840-byte strided AP->CP DRAM copy is (AP-side sender; media/image/data block? first
  16 bytes zero), and whether it is legitimate firmware behaviour (a large bulk copy the machine
  must deliver) or a config/model artifact.
- [U] Whether the boundary-46307 crash is deterministic on resume (single observation; the cold
  29024 crash was 2/2 deterministic - E9828). Not re-run for confirmation (playbook s5).
- No new run this round; no emulator code added; the draw metric is unchanged (the 50000 window is
  still blocked at 46307; M9 "content draws with real CP replies" still Not reached).

## Next boundary

1. Machine-side investigation of the txq POLLOUT drain while paused (emulators `cp_link_txq_drain`,
   F-142): does the watch fire on the paused machine's main loop, and does the socket ever become
   writable for the bridge to read the last frame?
2. Identify the AP sender of the 3840-byte strided AP->CP DRAM copy (AP-side link-send trace around
   the stall epoch, or AP vmlinux analysis of the pciedma "A1 AP send" / "link route bank A" path).
3. Only after the mechanism is understood: consider harness-side options (MAX_BARRIER_POLLS for
   bulk transfers, or boundary-delivery tuning) - a widened poll cap that masks a real delivery
   deadlock would be a weakened guard, not a fix.

## Repeatability

- Receipts (existing): `~/a6700-runs/e9833-m2-long50k/{ap/model.log,cp/stderr.log,harness.log}`;
  cold cross-reference `~/a6700-runs/gate-e9827-draw-noopt/ap/model.log`.
- Static: `tools/research/a6700_timebase.py` (`delivery_lag` ~L456-484, `advance` ~L879-944);
  emulators `hw/arm/sony-a6700-cp.c` (txq struct ~L4432, `cp_link_txq_push` ~L4488,
   `cp_link_txq_drain`/`cp_link_txq_writable` ~L4510-4530, `CP_LINK_TXQ_MAX`/`CP_LINK_MAX_PAYLOAD`
   ~L4364-4398).

## E9834 addendum (2026-12-11) - the drain path while paused narrows to the F-142 POLLOUT watch

This addendum refines the [U] above ("why the txq backlog does not drain within 1000 polls while
paused") to one testable sub-question, and corrects the AP-side txq code location.

- [O] **Location/bound correction:** the AP-side link txq - the code that logged "peer is not taking
  bytes" in `ap/model.log` - lives in `hw/arm/sony-a6700.c`: backlog `a6700_link_txq_buf`
  (GByteArray; `a6700_link_txq_push` L14079, `a6700_link_txq_drain` L14111,
  `a6700_link_txq_writable` L14133), bound `A6700_LINK_TXQ_BOUND = 8 MiB` (L5173). The Repeatability
  section above cited the CP-side twin in `sony-a6700-cp.c` (`CP_LINK_TXQ_MAX` 8192); the AP-side
  `txq[A6700_LINK_TXQ_MAX]` struct field is "unused struct field size (snapshot layout)" (L5163).
  Correction of detail only; this record's mechanism and conclusions are unchanged.
- [O] **The drain path while paused is single:** `a6700_link_txq_drain` has three call sites -
  (1) the send path after a push (only while the vCPUs run and send), (2) `tx_timer` on
  `QEMU_CLOCK_VIRTUAL` (L14909, 1 ms retry L5174), which is **frozen while paused**, and (3) the
  F-142 POLLOUT watch `a6700_link_txq_writable` (armed in drain's re-arm, L14126, via
  `qemu_chr_fe_add_watch(&l->chr, G_IO_OUT|G_IO_HUP, ...)`). During the lockstep-boundary pause (the
  barrier polls before `cont_all`), (1) and (2) are inert, so **the POLLOUT watch is the only path
  that can drain the backlog while paused** - by F-142 design.
- [O] **The watch is armed correctly on paper:** the send path buffers frame 3796 (EAGAIN n=0 ->
  whole frame, txq_frames=1), then calls drain -> EAGAIN -> re-arms `timer_mod(tx_timer)` and adds
  the watch. The callback zeroes `a6700_link_tx_watch`, drains, and re-adds if a backlog remains.
  The static read is sound.
- [O] **Empirically it does not drain:** `txq_len` stays 3880 and `bridge read` stays 3795 across all
  1000 polls (resume 46307; cold 29024 identical, 2/2). The AP socket at the boundary is empty (the
  bridge read all 3795 frames; frame 3796 is wholly in txq) -> it should be writable -> a fired
  watch's write should succeed.
- [I] Therefore the watch either (a) never fires while the VM is paused, or (b) fires but its
  `qemu_chr_fe_write` returns <= 0. Static reading cannot separate (a) from (b); the receipts carry
  no watch/drain instrumentation. **Resolution needs an instrumented run** - this upgrades the [U]
  above to one testable sub-question.
- [A] Experiment plan (next round): add opt-in env-gated diagnostic logging to the AP-side txq
  watch/drain path; build incrementally (`build_qemu.sh`, PRIVATE_DIR); run the proven resume recipe
  with QBIN=instrumented binary. Rebind feasibility checked: `layout-rebind.json` declares fed95516
  but the recipe runs acf6d1a6, so QBIN is free (the rebind waives the rung's original binary); a
  logging-only instrumentation does not change the snapshot layout. Reproduce at 46307; read the
  watch behaviour. Fallback: cold gate_run at 29024.
- Neither playbook s2c (missing producer) nor s2d (missing model) applies: the link device and txq
  are modelled; this is a machine-mechanism/runtime-behaviour question.
- [SUPERSEDED by E9835/C9440 (2026-12-11): no instrumented run was needed. The answer was in the binary
  lineage: both stalled binaries (acf6d1a6 from the e9644 tree frozen 2026-12-09 20:01; 1075b4b1 from tree
  03e91ef) PREDATE the F-142 watch (b879ffa, 2026-12-09 20:36) - the stalled binary had no main-loop drain
  path at all (virtual timer frozen while paused, send path inert, no watch existed). The existing
  layout-verified binary f142-2c928aee (tree sources byte-identical to b879ffa; rung e9590 layout identity
  PASSED, same verifier db91caf7ecb0fbf5) on the proven recipe COMPLETES the whole 50000 window: verdict
  reached (exit 0), 0/10 checks failed, a 100-frame/147440-byte backlog at epoch 40703 drains at the
  boundary, exact bridge parity, gpe0 55 full-window high-water. The mechanism reading above is correct for
  HEAD code; the lineage mismatch (analysis on 5a2b564, receipts from da2db32-era binaries) created the [U].
  Details: evidence 9835, notes/e9821 s22.]
