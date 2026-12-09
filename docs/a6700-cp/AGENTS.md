# ILCE-6700 research: agent rules and workflow

These rules apply under `docs/a6700-cp/`, to the a6700 evidence records, and to every ILCE-6700
research, run or tooling task. They add to the repository root `AGENTS.md`; where the two
conflict, the root file wins. Tool rules (repo split, Rust first, reproducible setup) are in
[tools/AGENTS.md](../../tools/AGENTS.md). Full procedures are in
[A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md).

## Roles

- **Coordinator** (the main session). It works through the loop below and:
  - allocates E-ids;
  - briefs agents;
  - commits records, map claims, frontier tables and ledger changes;
  - sweeps every report for open items, so nothing stays open after a round.
- **Frontier agent** (a strong model, e.g. Opus). It owns the open frontier table, picks the next
  question, reads the C++ object model, and makes the finding runs and probes.
- **Mechanical agent** (Haiku, high effort). It does tool-checked steps: gate runs, counts,
  single decodes with a verifier, and evidence records from finished notes.
- **Tool implementer** (Opus, low effort). It fixes friction and builds tools under the rules
  in `tools/AGENTS.md`.
  - Every new tool is Rust first.
  - No benchmark campaigns: at most one before/after number, plus a check that the Rust and
    fallback outputs are equal.
- **Research agents do not commit.** They write notes under
  `artifacts/a6700-boot/analysis/notes/eNNNN/`. Implementers commit their own files on main,
  staging only their own hunks, after `git pull --rebase --autostash`.

## The loop

1. **Orient.** Run `python -m tools.research.a6700_preflight`. Open the frontier table in
   [frontier/](frontier/): the newest `F<n>.toml` whose `status` is not `resolved` (F30 as of
   2026-12-09). Look up terms with `knowledge_map query <term> --short` before opening evidence.
2. **Pick the question.** Choose the open hypothesis with the cheapest discriminator.
3. **Ask the wide questions first.** Use the table below, starting with static tools and
   existing run data. The backward writer chase (`a6700_refs writes`) only confirms.
4. **Run only to find the next blockage.**
   - Make one finding run with all gates for the question and `--trace`, from the nearest
     pinned rung.
   - No verification runs and no cold boots.
   - A log-only plugin run without gdb counts as observer-free (E9211).
   - When forcing a value is the cheapest sufficiency test, use a fenced probe
     (`--probe-poke`, run names `probe-*`). A probe is never evidence, a rung or a model.
5. **Record.**
   - Confirmed names, structs and slots go in through `annotations add`.
   - Update the hypothesis row and keep `frontier_check` passing.
   - Write a full evidence record only when a hypothesis is decided or a new blocker is found,
     not for every run.
   - Regenerate FINDINGS, AGENTS and CURRENT_STATE with `a6700_summaries --write`.
6. **Close the frontier.** When it is resolved, set `status = "resolved"` with `resolved_by`,
   and open `F<n+1>.toml` for the new blocker.
7. **Model missing hardware.** A missing hardware model becomes a `[model]` option in the
   emulators repo.
   - Every value comes from a contract with evidence.
   - The option is opt-in until it is verified. Verified models are default-on; stand-ins stay
     opt-in.

## Which tool answers which question

All commands are `python -m tools.research.<tool>`.

| Question | Tool |
|---|---|
| What is each CP task waiting for, and who signals it? | `a6700_cp_waits --rung R [--run RUN]` |
| What never ran in a window? | `a6700_trace never-ran ...` |
| Which enabled IRQ never fired? | `a6700_trace irqs --enabled-never-raised` (uses the rung GIC state) |
| Who wrote a value, and where did it come from? | `a6700_trace who-wrote ADDR` (one hop), `a6700_trace slice` (full chain) |
| Which device registers have no model? | `a6700_trace mmio --unmodelled` |
| Which OSAL sends, flags or wake-ups happened? | `a6700_trace sends [--queue ID]` |
| What differs between two runs? | `a6700_trace diff RUN_A RUN_B` |
| Which AP module ran this code? | `a6700_trace modules` (rootfs index, built on first use) |
| Which inputs reach a branch? | `a6700_symreach` (leads only, labelled [I]) |
| Typed C, classes, vtables | derived Ghidra on port 8093 (`ghidra_mcp start`), read-only |
| Name or type something | `annotations add`; `annotations drift` checks the ledger against Ghidra |
| Callers and vtable slots of an address | `a6700_refs who/tree/chain/check` (pre-filter) |
| Importer, qid or constant search across binaries | `a6700_binsearch importers/qid/consts` |
| Similar functions in another binary | `derived_ghidra bsim query` |
| Gates, traces, watches, probes | `a6700_gate_run` (setup sections 3.2 and 3.3) |

Example of the ledger write path (setup section 2.12):
`python -m tools.research.annotations add cp function --addr 0x... --name NS::Cls::m --evidence E####`.
Other kinds are `label`, `comment`, `slot` and `field`; use `ap:<program>` for the AP ledger. The
command validates the entry, writes the ledger and applies it live to the derived Ghidra, so the
next agent sees the name in typed C right away. Port 8093 refuses edits, so `add` is the only
way in.

## Hard rules

- Label every claim [O], [O-neg], [I], [A] or [U].
- No camera, USB, SD or `/dev/mem` access. A real-camera observation goes to the owner as one
  justified question, tied to a hypothesis row with `needs_go_ahead = true`.
- No host-written replies, no fabricated stand-ins in the default path, no weakened guards, and
  no changes to the machines' RAM or CPU settings.
- The shared Ghidra projects (ports 8089–8092) are read-only. Close anything you open there with
  `save=false`.
- E-ids are allocated by the coordinator: the next number after the highest one used in
  `docs/evidence`, the gates, the notes and `~/a6700-runs`.

## Friction log

Log every inefficiency, turn sink, slow tool and ad-hoc helper in [DEV_FRICTION.md](DEV_FRICTION.md),
following the rules at the top of that file:

- Each entry has a Type (bug or improvement) and a Category.
- Take the id from the `Next free id` line, then increase that line by one. Ids are never reused.
- Delete an entry once it is implemented.

Bugs and minimal fixes are fixed right away. A major change needs 3 occurrences before it
becomes a proposal and 5 before it gets an implementer.
