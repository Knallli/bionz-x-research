# ILCE-6700 research: agent rules

These rules apply under `docs/a6700-cp/`, to the a6700 evidence records, and to every ILCE-6700
research or run task. They add to the repository root `AGENTS.md`; where the two conflict, the
root file wins. For the full procedures, read
[A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md), sections 3.2 and 5.

## Before starting

- Start from the frontier table [frontier/F29.toml](frontier/F29.toml), not from older step lists.
  Choose the open hypothesis with the cheapest discriminator.
- Ask the wide questions before any backward writer or caller chase:
  1. What is each CP task waiting for (`a6700_cp_waits`)?
  2. What never ran (`a6700_trace never-ran`)?
  3. Which enabled interrupt never fired (`a6700_trace irqs --enabled-never-raised`)?
  4. Who wrote the value (`a6700_trace who-wrote` or `slice`)?

  Use static writer searches (`a6700_refs writes`) only to confirm.
- Look up a term with `knowledge_map query <term> --short` before opening any evidence.

## Runs

- **No verification runs.** Start a simulator run only to find the next blockage. Put all gates
  for a question into one run, and start from the nearest pinned rung; never cold boot.
- A log-only plugin run without gdb counts as observer-free (E9211).
- Probe runs (`--probe-poke`, names `probe-*`) test hypotheses only. They are never evidence,
  never a rung, and never a model.
- `a6700_symreach` output is a lead, labelled [I], and never evidence.
- No camera, USB, SD or `/dev/mem` access. A real-camera observation is put to the owner as one
  justified question, tied to a hypothesis row.

## Writing results

- Label every claim [O], [O-neg], [I], [A] or [U].
- Research agents write notes under `artifacts/a6700-boot/analysis/notes/eNNNN/` and do not
  commit. The coordinator commits records, map claims and table updates.
- Confirmed names, structs and vtable slots go into the annotation ledger
  (`docs/map/annotations/`), each with its evidence id. Prose alone is not enough.
  The loop (setup section 2.12): confirm, then
  `python -m tools.research.annotations add cp function --addr 0x... --name NS::Cls::m --evidence E####`
  (also `label`, `comment`, `slot`, `field`; `ap:<program>` for the AP ledger). It validates
  the entry, writes the ledger and applies it live to the derived Ghidra on port 8093, so the
  next agent reads the name in typed C at once. Read Ghidra on 8093; it refuses edits, and
  `add` is the only way in. Agents do not commit; the coordinator commits the ledger.
- E-ids: the coordinator allocates the next one, as highest + 1 across `docs/evidence`, the
  gates, the notes and `~/a6700-runs`.
- A full evidence record is written when a hypothesis is decided (confirmed or refuted) or a new
  blocker is found, not for every run. Runs in between go to the run notes.
- The frontier work belongs to a strong model from the start: owning the hypothesis table,
  choosing the next question and reading the C++ object model. Haiku takes the mechanical,
  tool-checked steps, such as gate runs, counts and single decodes with a verifier.
- When a hypothesis is confirmed or refuted, update its row in `frontier/F29.toml` and keep
  `frontier_check` passing.

## Friction log

Log every inefficiency, turn sink, slow tool and ad-hoc helper in [DEV_FRICTION.md](DEV_FRICTION.md),
following the rules at the top of that file:

- Each entry has a Type (bug or improvement) and a Category.
- Take the id from the `Next free id` line, then bump that line. Ids are never reused.
- Delete an entry when it is implemented.

Bugs and minimal fixes are fixed right away. Major changes need 3 occurrences before a proposal
and 5 before an implementer.
