# E9835 — the shared blocker IS F-142: both stalled binaries predated the fix, and the layout-verified `f142-2c928aee` completes the whole 50000 window

**Date:** 2026-12-11. **Round:** E9835 (continues E9832 §19 / E9833 §20 / E9834 §21 in `notes/e9821/NOTES.md` §22).
**Question this round answers:** the E9833/E9834 [U] — why does the AP link txq backlog (3880 bytes, "peer is not
taking bytes") never drain while the machine is paused at a lockstep boundary, failing the delivery barrier at
cold boundary 29024 (E9828) and resume boundary 46307 (E9832)?

## Result (one paragraph)

The stalled binaries **predate the fix**. The F-142 POLLOUT-watch drain (`b879ffa`, "ILCE-6700 link: drain the
outbound backlog while paused", Dec 9 20:36, commit message names this exact failure: 3880 backlog bytes, virtual
timer frozen while paused, barrier fails closed) landed 35 minutes after the recipe's QBIN `acf6d1a6` was frozen
(e9644 tree, `da2db32`-dirty, Dec 9 20:01) and ~2.3 h after the cold-run binary `1075b4b1` (tree `03e91ef`,
Dec 9 18:18). Both co-sim runs of E9828/E9832 therefore had **no main-loop drain path while paused at all**: the
only re-arm was a `QEMU_CLOCK_VIRTUAL` timer (frozen while stopped) and the send-path drain (inert while the
vCPUs are stopped). The pre-existing frozen binary `f142-2c928aee` — whose tree sources are byte-identical to
`b879ffa` and which passed the rung-e9590 layout identity check — run on the proven env recipe with QBIN as the
ONE semantic change **completes the whole 50000 window**: verdict reached (exit 0), 0 of 10 checks failed, a
100-frame / 147 440-byte backlog buffered at epoch 40703 drains at the boundary (zero discards, zero overflows,
`partial_frame_bytes_at_boundary_max: 0`), exact bridge parity, uart 892 B with `rep_shooting`, and gpe0 = 55
confirmed as the true full-window high-water. **No instrumented run is needed**; the E9834 experiment plan is
obsolete. Draw metric MOVED: the window is unblocked.

## [O] Lineage facts (emulators git + build trees + logs)

- e9644 tree `/home/simon/qemu-a6700-build/e9644/qemu-11.1.4/hw/arm/sony-a6700.c` (915 733 B, hash `b3f8db0f…`,
  built 2026-12-09 20:01 from `da2db32…`-dirty): has `a6700_link_txq_push`/`_drain`/`_tick` but **no
  `a6700_link_txq_writable` and no `qemu_chr_fe_add_watch`** — the drain re-arms only
  `timer_mod(l->tx_timer, … QEMU_CLOCK_VIRTUAL …)`; its push bound is the in-struct `A6700_LINK_TXQ_MAX` (8192).
- `b879ffa` (2026-12-09 20:36) adds the watch (file-static `a6700_link_txq_buf` GByteArray + `A6700_LINK_TXQ_BOUND`
  8 MiB + `a6700_link_txq_writable` + `a6700_link_txq_clear`), keeps `txq[A6700_LINK_TXQ_MAX]` as
  "unused struct field size (snapshot layout)" (layout-neutral), and touches `sony-a6700.c`, `sony-a6700-cp.c`,
  `tests/test_a6700_icdt_dma.py`. Its message quotes the failure verbatim: "…so 3880 backlog bytes could never
  drain and the delivery barrier failed closed." (E9646 / F30-H1). Harness-side counterpart: prism-research
  commit "F-142: machine backlog is delivery lag" (already in the current harness: `delivery_lag` counts txq
  bytes as lag, drained from the main-loop POLLOUT watch while paused).
- `da2db32` (19:47) → `94e60b7` (epoch stamp, F-130) → `29f2326` (20:12, **cp-vph-pnl-frame model, E9644** —
  the option the recipe uses) → `b879ffa` (20:36, F-142). The e9644 build (20:01) sits between `da2db32` and
  `29f2326`: its "-dirty" working tree carried the cp-vph-pnl-frame WIP the recipe relies on, but not F-142.
- `03e91ef` (Dec 9 18:18, tree of `1075b4b1`, the preset-native/cold binary): `git merge-base --is-ancestor
  b879ffa 03e91ef` → NO. The cold-run binary also lacks F-142.
- HEAD `5a2b564` is 26 commits ahead of `b879ffa` (includes the F-142 watch, the epoch stamp, cp-vph-pnl-frame,
  and the later default-on models).

## [O] The experiment binary `f142-2c928aee`

- `bins/f142-2c928aee/qemu-system-aarch64`, sha256 prefix `2c928aeeb65c5387…`, frozen 2026-12-09 20:35 from
  tree `29f2326…`-dirty (the F-142 WIP, committed one minute later as `b879ffa`).
- **Provenance check:** `/home/simon/qemu-a6700-build/f142/qemu-11.1.4/hw/arm/sony-a6700.c` and
  `sony-a6700-cp.c` are **byte-identical** to the committed `b879ffa` versions (diff empty).
- **Layout check (build-f142b.log):** "a6700-layout: … can load rung e9590: layout identity: binary
  2c928aeeb65c5387 has the snapshot layout, struct definitions, core tree and option values recorded for this
  rung (verified by db91caf7ecb0fbf5)" — the same verifier record as the e9644 build. The FIRST attempt
  `f142-a34c9f2d` (build-f142.log) failed with "LAYOUT DRIFT: struct A6700LinkChardev: definition changed"
  (ap+cp) and was refused; the frozen binary is the layout-neutral second attempt.
- **Plugin compatibility:** tree.json `plugin_api_version: 7`, `qemu_plugin_h_sha256 067002b3…` (identical to
  e9644); build-f142b.log gate-trace plugin sha `22b50fd8…` identical to the e9644 build's.

## [O] Confirmation run `e9835-m2-f142-50k`

- Recipe: `/home/simon/a6700-runs/e9835-f142.env` = the proven `e9833-long50k.env` with **ONE semantic change**
  (`QBIN` → `bins/f142-2c928aee/qemu-system-aarch64`) plus run-name renames (`RUNPFX=e9835`, name `m2-f142-50k`,
  gates file copied). `CP_BACKUP=<6cB>` explicit; plugins, rebind keys, window unchanged.
- Launch: `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9835-f142.env m2-f142-50k 3000
  --load-pair e9590 --stop-at-epoch 50000` (from the repo root in WSL).
- Launch accepted: "A6700_REBIND_QEMU: qemu 3387daa2135eb4ff.. -> 2c928aeeb65c5387.. and CP runner tokens
  ['--qemu-arg=-machine', '--qemu-arg=cp-vph-pnl-frame=on'] … accepted for this load (recorded rebind; all
  other pair identity keys stay strict)".
- **Verdict: `reached (exit 0)` from bridge, event epoch 50000, epochs 50000; `pass: 0 of 10 checks failed`;
  `failures: []`.** The whole window completes — the 46307-class barrier failure is gone.
- **Drain at scale:** epoch 40703 buffered **100 frames / 147 440 bytes** into the txq (9 "peer is not taking
  bytes" lines, 3880 → … → 147 440 pending) — 38× the single frame that stalled e9644 — and the boundary
  drained it: **0** "discarding", **0** "backlog is full", **0** "not acknowledged" anywhere in the run.
- Bridge: `partial_frame_bytes_at_boundary_max: 0`; frames_tx {ap 3920, cp 4604} = frames_rx {ap 4604, cp 3920};
  bells 1307/1307; peer_pulls 1059/1059; ignored 0.
- AP guest: uart0.log 892 B (same byte size as e9644-m2), `rep_shooting` ×2, BSA_trace progression
  (`BTM_SetTraceLevel` last). device_prefixes: `a6700-gpe0: 55`, cp 60, cp-link 1922, gpio18 24, ldec 87,
  pcie-ep 1, pcie-phy 5, pciedma 1045, pull 1064, serve-pull (truncated in receipt).
- CP received the bulk burst: 26 `DRAM-WRITE … len 3840` events (first PAs `0x3a653000`/`0x3a653f00`,
  contiguous stride 0xF00 — a different phase/pattern than the E9833 strided 0x3C000 burst, see below).

## [I] What this settles

- The E9832/E9833/E9834 "shared blocker" (cold 29024 + resume 46307, one 3880-byte stuck frame) is **F-142
  resurfacing in pre-fix binaries** — a known, fixed, layout-neutral machine bug from Dec 9 (E9646/F30-H1), not
  a new mechanism. The E9834 "resolution needs an instrumented run" conclusion is **superseded**: the answer was
  in the binary lineage all along (the stalled binary had no watch to fire).
- The E9833/E9834 mechanism reading was correct **for HEAD code** (the watch is the only drain path while
  paused); the lineage mismatch (analysis on `5a2b564`, receipts from `da2db32`-era binaries) created the [U].
- gpe0 = 55 is now the **full-window** high-water for this configuration (e9644's 55 at 46306 was
  crash-limited; f142 ran to 50000 and gained no further draws — the settled UI has no content activity in
  this window). The remaining gap to AP-only runs (110–1766) is not the link blocker: it is the static/settled
  UI plus the frame-path/vcom-peer question (F31-H28 owner-decision territory).
- The burst epoch moved 46306 → 40703 and the CP-side burst pattern changed (contiguous 0xF00 vs strided
  0x3C000): `29f2326` committed the cp-vph-pnl-frame model (e9644 carried it as WIP) and `94e60b7` added epoch
  stamps, so the f142 run is **not epoch-comparable** to the e9644 run. The mechanism question is unaffected
  (a buffered backlog drains at the boundary either way). The E9833 burst-identity [U] (what the 3840-byte
  strided copy is) is now background curiosity, not a blocker.

## [U] / open after this round

- Cold-path confirmation with an F-142 binary (the 29024 crash should also vanish, but cold runs have their own
  history — E9827's media-detection stall with opts; a cold f142 run is the follow-up).
- Whether any co-sim configuration produces **content** draws (M9) — now unobstructed by the link blocker; the
  question moves to UI activity/content and the frame path (F31-H28).
- The f142 binary has no `a6700_gate_run.py` preset yet (the env-file recipe path is the documented working
  route); adding one is optional housekeeping.

## Corrections (in place, per the correct-in-place rule)

- Evidence 9833 addendum (E9834): the [I] "resolution needs an instrumented run" and the [A] experiment plan
  are **superseded by this record** — noted inline in that file.
- Claim C9439 (map): inline `[RESOLVED by E9835/C9440 …]` note appended; the claim's mechanism description for
  HEAD code stands, its "needs machine-side/runtime investigation" [U] is answered by lineage + this run.
- No frontier row changes (F31-H7/H25/H28/H31 unchanged); the shared blocker was never a row (E9833 decision).

## Repeatability

- Run: `/home/simon/a6700-runs/e9835-m2-f142-50k/` (+ `.out`, `e9835-f142.env`, `e9835-m2-f142-50k.cp_gates.txt`);
  verdict/draws from `harness.json` (`ap/summary/device_prefixes`, `bridge`, `failures`) and the `.out` tail.
- Binary identity: `bins/f142-2c928aee/tree.json` (`29f2326…`-dirty, plugin API 7); tree sources vs `b879ffa`:
  `diff <(git show b879ffa:emulators/qemu-a6700/hw/arm/sony-a6700.c) <tree>/hw/arm/sony-a6700.c` → empty (same
  for `sony-a6700-cp.c`).
- Lineage checks: `git merge-base --is-ancestor b879ffa 03e91ef` → NO; `git log da2db32..29f2326` → `94e60b7`,
  `29f2326`; `git show b879ffa --stat`.
- One-line next-run command: see NEXT_SESSION (cold confirmation on f142, or the F31-H28 owner decision).
