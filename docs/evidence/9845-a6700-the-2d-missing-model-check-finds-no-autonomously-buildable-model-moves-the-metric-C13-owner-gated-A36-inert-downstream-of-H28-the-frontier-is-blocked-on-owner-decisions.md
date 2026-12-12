# 9845 — The §2d missing-model check finds no autonomously-buildable model moves the metric: C13 owner-gated, A36 scan-out inert downstream of H28; the frontier is blocked on owner decisions

- **Date / round:** 2026-12-11, E9845 (after E9844 `a4cf1f44b`).
- **Claim:** C9451. **Scope:** the §2d missing-model check (playbook §2d / §2c) over the INVENTORY
  `missing` rows — the check the between-iterations rule requires before a handoff ("a stop with a
  matching INVENTORY missing row is not a boundary: the next step is the model"). No run: this is a
  static documentary check over the tracked INVENTORY + the E9841/E9842/E9844 receipts.
- **Decision rule (notes/e9845 §0):** if a `missing` row carries a fully firmware-derived,
  non-inert, non-owner-gated contract that moves the M0 gate list or the scanout draw count, build
  the model now (outcome a); if every matching row's model is owner-gated or inert, record the
  blocked/handoff state naming the rows considered and why they do not apply (outcome c).

## 1. §2d check over the INVENTORY `missing` rows (buildable autonomously AND moves the metric?)

- **A36 (display output panel/EVF/HDMI + video-plane mix)** — the row whose scan-out would most
  directly add draws. Its own text is decisive: "Scan-out (`ddl_VfxmixTransferStart` `0xB93850`
  writes `+0xA4/+0xA8`) stays downstream of the vcom-peer per-frame trigger (F31-H28): **a scan-out
  model now is inert**, status/timing [U]." The VPH sync side is already modelled (`cp-vph-sync`,
  E9598/E9604/E9607); the prescribed INTID `0xC6/0xC5` IRQ core "is a dead path"; the model is
  deferred "only after M6 co-sim stops UNMAPPED on `0xF42A`" (no run ever faulted there — the VPH
  path is never exercised because the wake chain is blocked). => NOT buildable usefully now (inert
  downstream of blocked H28).
- **C13 (CP SIO, INT_NO_SIO0..4)** — H31's matching row. Owner-gated per E9841 (§2d(e): "no
  grounded injection point in this image — the firmware never initializes the driver; fabricating
  drain/completion would fabricate protocol traffic") and E9842 (HARD boundary). Row text: "OWNER
  decision gate — (a) start the SIO driver at boot ... (b) absent peer ... (c) data-path/ISR
  decode; a register model alone is inert." => NOT autonomously buildable (owner gate).
- **A12 (AP SIO ch0..2):** "AP user not identified", "none until a wait names it." => no contract.
- **C14 (CP view of the AP file service):** "needed at G8 only after G2/G3 pass" — not the
  current blocker.
- **A3, A5, A10, A14, A20, A22, A24, A26, A27, A32, A33, AD4, X1..X5:** "never [for M0]", "perf
  only", "never as a model [I]", or "[U]" with no contract. => not M0-relevant.
- **A15 (SD/MMC), A37 (AP key input):** already `probe opt-in` (modelled), not `missing`.

## 2. Finding: blocked on owner decisions (handoff state)

Every INVENTORY `missing` row that could move the M0 gate list or the scanout draw count is either
**owner-gated** (C13: no grounded injection point, "a register model alone is inert") or **inert
without a blocked producer** (A36: scan-out downstream of the dead vcom-peer trigger F31-H28; its
sync side is already modelled, its IRQ core a dead path). The remaining rows are never-for-M0 or
have no identified user/contract. **The "next step is the model" rule cannot be satisfied
autonomously: the models for the matching rows (C13, A36) require owner decisions.** This is the
playbook's blocked condition ("a static pass leaves the trigger ambiguous after all caller families
are grouped AND the model contract needs an owner decision").

**Handoff state:**
- Evidence gathered: E9842 (H31 timeout-handler HARD, C9448), E9844 (H28 vcom receiver no
  constructor under the E9839 pattern, C9450), E9843 (M9 AP-only identity reference structurally
  unavailable, C9449), this §2d INVENTORY check (C9451).
- Attempted paths: every static discriminator on the frame path (H31: E9841 §2d + E9842
  timeout-handler; H28: E9808-E9812 contract + E9844 E9839-pattern constructor search; H25:
  E9791/E9800/E9805/E9806 sender search + playback). All exhausted.
- Exact blocker: the frame-path and display models require owner decisions.
- Next input needed (owner decisions): (a) SIO peer modeling (H31/C13) — start path / absent-peer
  handling / data-path-ISR decode; a register model alone is inert. (b) vcom peer modeling (H28) —
  a default-off level/frame contract that writes the region and raises the wake (never a fabricated
  message on B6), or accept the boundary. (c) `gpe-draw-spc` default-on promotion (E9605 PROBE
  classification 2026-12-08 vs playbook §4 + the 2026-12-10 owner decisions), classified in
  `test_a6700_default_on.py`.
- Documented AUTONOMOUS alternative (not a clean (a)/(b)/(c) round outcome — input authorship, but
  it moves the scanout draw count): a richer `ap-keys` schedule on the proven env-file recipe
  (more key events -> more UI navigation -> more GPE draws); requires user go-ahead.

## 3. Reproducibility

Windows, repo root: read `docs/a6700-cp/INVENTORY.md` (`missing` rows A36, C13, A12, C14, and the
never-for-M0 set); the E9841/E9842/E9844 receipts cited. Notes: `notes/e9845/notes.md` (§0 frame,
§1 the §2d check, §2 finding + handoff state).