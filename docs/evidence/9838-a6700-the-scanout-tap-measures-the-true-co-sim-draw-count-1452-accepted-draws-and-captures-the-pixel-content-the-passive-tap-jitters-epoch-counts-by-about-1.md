# E9838 — The scanout tap measures the true co-sim scanout draw count (1452 accepted draws, 1488 SPC draws) and captures the pixel content; the passive tap jitters epoch-level counts by ~±1% but preserves every guest-visible invariant

**Date:** 2026-12-11 · **Round:** E9838 · **Claim:** C9443 · **Frontier:** no new row (H25 continuity: the display chain stays dormant while content presents)
**Receipt:** `/home/simon/a6700-runs/e9838-m2-scanout-130k/` (+ `scanout/` moved into the run dir, `.out`, `e9838-scanout.env`, `e9838-m2-scanout-130k.cp_gates.txt`, launch log `e9838-launch.log`)
**Verdict:** reached (exit 0), `--stop-at-epoch 130000`, **0 of 10 checks failed**, `failures: []`, 739.3 s wall.

## 1. Question and round design

The objective's progress metric is the co-sim **scanout draw count** (FINDINGS section (c)). Until
E9837 it was measured only by CMF doorbell log lines (55, then 1637). The stage-1 display-scanout
tap (`display-scanout=on`, design E9253, implementation E9271, per-draw log E9392, frame cap
E9451) had NEVER been enabled on the co-sim path: the raw frames, per-surface sha256s and the
accepted-draw JSON log of the co-sim content frames did not exist, and M9's "same frame" pixel
identity was unverifiable.

Three sentences (playbook §0): **stuck** — the true scanout draw count and the pixel content of the
co-sim frames unmeasured; **moves it** — the passive tap latches the guest's own draw windows,
reads them back from guest DRAM at the draw-completion point and writes `draws.jsonl` (one line per
accepted draw, independent of max-frames) + raw/JSON/PNG-capturable captures; **producer** — the
host-side machine option through the E9579 waiver channel (the channel that carried
`gpe-draw-spc=on` in E9837); the tap is QEMU-side diagnostic code classified DEBUG in E9605.

**Pre-launch code check (notes/e9838/notes.md, sony-a6700.c read-only):** `vmstate_a6700_gpe`
(2466-2494) contains no scanout field and the tap is a host-side pointer from the machine state
(18785/18789) -> layout-neutral for rung e9590, same class as `gpe-draw-spc`. Fail-closed
validation (18295-18330): `display-scanout=on` requires an EXISTING `scanout-dir` (the machine
never creates it; path must not contain `, = " \ control`). The tap adds no MMIO, no interrupt, no
DMA and no guest RAM write; a refused descriptor logs one line and writes no file. Proven
configuration (`tools/research/a6700_run.py:705-715`): `display-scanout=on` + `scanout-dir` +
`scanout-console=off`. The cosim path has no `--scanout` flag -> the tokens went through
AP_STANDINS + A6700_REBIND_AP_OPTS exactly like E9837, directory pre-created fresh in WSL.

## 2. Launch identity (all [O])

- Run `e9838-m2-scanout-130k` = the proven E9837 recipe (rung e9590 resume @32900, QBIN
  `f142-2c928aee`, CP_BACKUP 6cB, ap-keys-m0.txt 26 events, `gpe-draw-spc=on`, window 130000)
  with ONE addition: the tap (`display-scanout=on`,
  `scanout-dir=/home/simon/a6700-runs/e9838-scanout`, `scanout-console=off`; max-frames default 64).
- Dry run: EXIT=0; all five tokens in `run_spec.rebind.added_ap_opts`; `validation: []`,
  `failures: []`, `dry_run: true`; cp_qemu carries NO tap tokens (AP-side only); plan preserved at
  `notes/e9838/e9838-dryrun-plan.json`; dry-run harness dir removed (F-235).
- Launch: `bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9838-scanout.env
  m2-scanout-130k 3000 --load-pair e9590 --stop-at-epoch 130000`, EXIT=0.

## 3. Findings

### 3.1 The true co-sim scanout draw count [O]

- **1452 accepted draws** into the two latched windows (`scanout/draws.jsonl`): blit16-spc 1068,
  fill16-blend 204, fill16 160, blit8to16-spc 20; all GPE0; ops 0x10 (blits) 1088, 0xe3 (blends)
  204, 0xe1 (fills) 160. Total executed SPC draws: **draw_count 1488**; CMF doorbells: **1648**.
- One out-of-window draw refused by design: `draw #299 op=0x01 dst=0x10a9e6c0 refused: no free
  surface (two windows latched), no snapshot` at epoch 48389 — one log line, no file. [I] The
  remaining 35-draw gap (1488 - 1452 - 1) is draws to dsts outside the two latched windows; the
  tap logs window draws and refusals only.
- Snapshot limit hit at epoch 35889 (`snapshot limit reached (64 frames): later draws are counted
  but not written`) — by design (E9392/E9451): the JSON log continues, raw captures stop.

### 3.2 Pixel content exists and evolves [O]

- Two surfaces latched: surf0 base=0x37216100, surf1 base=0x38fb4100, both 640x480 rgba4444
  stride 640 (614400 B). surf0 base matches E9837's full-screen fill dst.
- 64 raw captures (34 surf0 + 30 surf1), 36 distinct raw_sha256; **286 distinct window hashes**
  over the 1452 draws, 1410 `changed`; first non-uniform draw = seq 1 (draw #3, fill16-blend
  640x2 — the E9445 blend strip, matching E9837's draws #3/#4); last draw seq 1451 (draw_count
  1488, surf1, fill16 100x32, nonzero 5724).
- Visual verification (this model cannot view images; programmatic checks): `a6700_fbdump
  convert` (the receipt's own fbdump_command; venv python — WSL has no python3) produced PNGs of
  both last captures (surf0-c0063 draw #65, surf1-c0058 draw #60; copies in `notes/e9838/`).
  Colour diversity (`notes/e9838/scripts/e9838_colour_check.py`): surf0 87 distinct 16-bit
  colours (dominant 0x000f 86.5%, structured minority), surf1 14 colours (dominant 0x000f 98.8% +
  0x444f/0xdddf minority). [I] Consistent with a mostly light UI frame carrying dialog elements
  (the uart shows exclusionreason_2line dialogs); NOT a uniform fill or single-pattern garbage.
- Capture JSON receipts self-declare: "diagnostic draw-destination tap, not a panel or scanout
  model; pixels are guest DRAM bytes written by the model's execution of the guest GPE command"
  (the E9605 debug classification, in every receipt).
- **No AP-only pixel reference exists** (no earlier run ever carried the tap) -> pixel identity vs
  the AP-only frame stays [U]; the co-sim side is now captured (raw + sha + per-draw hashes).

### 3.3 Consistency vs E9837 and the jitter mechanism [O]/[I]

- Preserved: keys 26/26 identical epochs (39999..128299); uart 11 screen lines, same navigation
  sequence (incl. exclusionreason_2line x2); base gates IDENTICAL (WALK/FWD 14557,
  OUTV/PRED/T2/ZERO/W0STORE 5820, STUB0/SYSV 2910, SINK 7, DISP 3, ctl 4); ALLOC0/PULL 4829 vs
  4825 (+4); **zero E9804 HIT lines at all** — the display chain stays dormant while content
  presents (H25 continuity).
- Deltas: doorbells 1648 vs 1637 (+11, +0.67%; NOT a regex artifact — E9837 strict=loose=1637)
  and ONE guest `PCIe:STALL:dw_pcie_read:1247` warning at guest 56.83 s (E9837/E9836: 0;
  pcie_pme_work_fn/kworker stack; the guest continued — navigation completed, checks 0/10).
- [I] Mechanism: the tap's per-draw host readback + sha256 + file I/O runs at the draw-completion
  point BEFORE the status bit the guest waits on is raised; with sysv-clock (virtual time ~ host
  time) that host latency stretches the guest-observable completion latency in virtual time ->
  epoch-level counts jitter ~±1%. The tap is state-passive but not latency-free. Consequence:
  with the tap on, epoch-level counters (doorbells, ALLOC0/PULL) can shift ~±1%; the pixel-level
  metric (accepted draws, window hashes) is the stable one.

## 4. Milestone impact (FINDINGS section (c))

[I] The co-sim scanout draw count moved 55 (E9835 window) -> 1637 doorbells (E9837) ->
**1452 accepted draws / 1488 SPC draws with pixel captures (E9838)**. The M9 row's status cell
("Not reached with real CP replies; no flag-off control run for `gpe-draw-spc`") is superseded by
E9837/E9838 and gets the in-place update in this change set. Remaining M9 boundary: pixel-identity
reference (an AP-only run with the same schedule + tap) and full-window capture coverage
(scanout-max-frames; the default 64 was exhausted at epoch 35889), then av-cam OSD/video
composition (VFX/AIF) for a panel image.

## 5. Frontier rows and model notes

- **F31-H25** (executor never starts): continuity — E9838 re-confirms all four E9804 gates at
  zero while content presents with pixel captures; the row's E9837 facts stand, `evidence_for`
  gains E9838.
- The tap changes no model: E9605 classifies `display-scanout` as DEBUG; the receipts self-declare
  the diagnostic nature. The `gpe-draw-spc` default-on promotion decision (owner input, E9837 §5)
  is unaffected.

## 6. Repeatability

```
bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9838-scanout.env \
     m2-scanout-130k 3000 --load-pair e9590 --stop-at-epoch 130000
```
from the repository root in WSL (`/home/simon/venvs/bionz-x/bin/python`); the scanout dir must be
pre-created fresh (the machine never creates it; `draws.jsonl` is an exclusive create); dry-run
first and delete the dry-run harness dir (F-235). Helpers: `notes/e9838/scripts/`
(`e9838_dryrun_check.py`, `e9838_analyze_result.py`, `e9838_fbdump.sh`, `e9838_colour_check.py` —
the F-235 friction class extended to tap artifacts: colour diversity and the fbdump conversion
wrapper; wsl.exe needs `MSYS_NO_PATHCONV=1` or a script file for argument paths).