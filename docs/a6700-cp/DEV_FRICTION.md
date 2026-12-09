# ILCE-6700 development friction log

A shared list of inefficiencies in the ILCE-6700 development workflow: tooling, run setup,
briefs, Ghidra access, docs, and handoffs. Every agent adds an entry when something costs
time that better tooling or a better process would have saved. The goal is a workflow that
learns from its own friction.

## How to add an entry

- Before adding a new entry, check whether an existing entry already covers it. If one does,
  add your occurrence under it (date, E-id, one line) instead of creating a duplicate.
- Keep each occurrence to one or two lines: what happened, and roughly what it cost
  (wall time, a refused run, a wrong lead).
- English only. No machine-local absolute paths, user names, or proprietary data.
- Agents append entries only. They do not edit or close other entries.

Entry format:

```
### F-NNN <short title>
- Category: tooling | runs/rungs | Ghidra | docs/map | briefs/handoff | build | other
- Status: open | proposed (P-NNN) | done (commit) | rejected (reason)
- Occurrences:
  - 2026-12-09 E9626: <what happened>; cost <...>
- Idea (optional): <what would have avoided it>
```

## Promotion rule

When an entry reaches **3 occurrences**, or a single occurrence cost more than about an hour
or a whole run, the coordinator writes a proposal under "Proposals" below. A proposal states
the change to tooling, process or docs, its scope (research vs. emulators repo), and how to
verify it. The owner decides; accepted proposals are implemented as a normal commit and the
entry is marked done.

## Entries

### F-001 Pair rungs refused after the checkout relocation
- Category: runs/rungs
- Status: done (a9aba8d48)
- Occurrences:
  - 2026-12-09 E9626: rung e9590 was refused at pair load because it recorded paths under the
    old checkout path (now a junction); file hashes were identical. Cost: one refused run and
    an agent stop that waited for an owner decision.
- Idea: identity compares paths by real path, hashes stay strict (implemented).

### F-002 Agents wait on run monitors for runs that already ended or hung
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 E9625: agent waited on the e9625-g2 monitor; the coordinator had to check the
    run state and tell it to continue.
  - 2026-12-09 E9626: same with e9626-g2 (stopped by the harness at 68.7 s wall).
- Idea: a run-status helper that reports ended/hung/progressing (epoch progress over time)
  so agents do not wait on a silent monitor.

### F-003 Long record paths exceed the Windows path limit
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 E9625 records: `test_repository_render_links_all_resolve` fails on the E9553
    record, whose full path is exactly 260 characters.
- Idea: cap evidence record file names (length check in the record tooling or a test).

## Proposals

(none yet)
