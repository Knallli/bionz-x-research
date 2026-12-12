# 9843 — The M9 AP-only pixel-identity reference is structurally unavailable: stale AP ladder (def binary) + reply stand-ins + a different snapshot mechanism than the co-sim pair

- **Date / round:** 2026-12-11, E9843 (after E9842 `6fcc1d31a`).
- **Claim:** C9449. **Scope:** the M9 milestone caveat (FINDINGS (c)) "pixel identity vs the
  AP-only frame NOT verified (no reference exists [U])" and its documented next step "an
  AP-only run with the same schedule + tap". No run this round: the investigation shows the
  documented reference cannot be made valid, so the run is replaced by a receipt-backed
  boundary decision. Tools: file reads of the ladder manifests + the established run recipes.
- **Decision rule (notes/e9843 §0):** if the AP-only configuration differs from the co-sim
  configuration on every axis that determines pixel output (binary lineage, CP replies, AP start
  state), a strict hash-identity check is not testable and the caveat is reclassified as a
  boundary; the genuine-OSD question is then answered by the pixel census + precedent.

## 1. Findings (every item [O] unless marked [I])

1. **The AP-only launch path** is `a6700_run.py` WITHOUT `--cp-link` (no CP chardev), loading an
   AP ladder snapshot (`--load-snapshot <rung>`) with machine opts from a file. Precedent
   zs11/zs12 (E9444/E9445): binary `bins/g24-05768c7b`, ladder `ap-g24`/`ap-g25`,
   `--load-snapshot first-screen-G7b`, zero-sync CP stand-ins.
2. **The current AP ladder is a STALE lineage.** `artifacts/a6700-boot/snapshots/ap-boot/` and
   `ap-boot-wsl/` both hold `first-screen-G7b.manifest.json` with `def_sha256 =
   73c528d7387e...` — the **def** binary, NOT f142 (`2c928aee...`); created 2026-12-02 on
   **macOS** (`/Users/simon/...`). `grep -rl 2c928aee artifacts/a6700-boot/snapshots/` = **0**
   — **no f142-based AP ladder exists anywhere.** An f142 AP-only reference would need a fresh
   ladder build (`a6700_snapshot_ladder build`).
3. **AP-only uses fabricated CP replies (probe quality).** The ap-boot machine-opts carry
   `cp-stub=on` + ~30 `cp-*-reply=on` stand-ins (cp-seq-reply, cp-osd-reply, cp-adf-*, ...); the
   zero-sync/reply stand-ins (E9429) are explicitly "lookahead probes, not a fidelity claim for
   the CP contract" (E9444). The co-sim run instead uses the **real CP** backup 6cB
   (`a8736fb2...`).
4. **Different AP start state -> divergent UI timeline ([I], strongly supported).** The co-sim
   run loads the **co-sim pair** snapshot `e9590` (`--load-pair e9590`) and runs to epoch 130000
   (frames over epochs 35663..130000). An AP-only run loads the **AP ladder** rung
   `first-screen-G7b` (early boot, guest_ns 27.18e9 in the manifest). The AP states at start are
   different by construction (different rung, different snapshot mechanism), so the two runs
   traverse the UI timeline differently even under the same ap-keys schedule — per-draw window
   hashes would not align.

## 2. Decision: structurally unavailable; reclassify the M9 caveat

A strict "co-sim frame == AP-only frame" hash-identity check is **not testable on this harness**,
because the AP-only configuration differs from the co-sim configuration on every axis that
determines pixel output: (1) **binary lineage** — the only AP ladders are the stale def binary
(73c528d7), not f142, and a run on a different lineage is not comparable (standing rule);
(2) **CP configuration** — AP-only relies on reply/zero-sync stand-ins (fabricated CP replies,
probe quality, never a firmware claim) while co-sim uses the real CP 6cB, and the CP's replies
feed the AP UI state; (3) **AP start state / snapshot mechanism** — AP ladder `first-screen-G7b`
vs co-sim pair `e9590` are different AP states -> divergent UI timelines -> per-draw hashes do
not align.

The M9 caveat is therefore **reclassified** from "[U] no AP-only reference exists" to
**"[boundary] a strict AP-only hash-identity reference is structurally unavailable; the
genuine-OSD question is answered by the E9838 pixel census (is_content, 88%/100% nonzero) plus
the E9445 AP-only precedent (the NTSC-notice dialog over the shooting OSD identified)."** The
documented E9843 run is closed as a boundary (it cannot produce a valid reference). No §2d
missing-model applies: the blocker is a harness/snapshot-mechanism property, not a missing
hardware model, and no INVENTORY missing row corresponds to an AP-only reference.

## 3. Reproducibility

Windows, repo root: read `artifacts/a6700-boot/snapshots/ap-boot{,-wsl}/first-screen-G7b.manifest.json`
(`def_sha256`, `created_utc`, ladder argv, machine-opts); `grep -rl 2c928aee
artifacts/a6700-boot/snapshots/` (= 0); the co-sim recipe `--load-pair e9590` + `CP_BACKUP=<6cB>`
(notes/e9839). Notes: `notes/e9843/notes.md` (§0 frame, §1 items 1-4, §2 decision, §3 next step).