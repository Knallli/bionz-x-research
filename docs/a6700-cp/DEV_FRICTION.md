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
  - 2026-12-09 E9627: e9627-g3 refused at pair load for the same reason (launched 14:28 local); cost
    one refused run and a stop until the coordinator's identity fix (a9aba8d48).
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

### F-004 Gate-file register or deref errors surface only as an opaque runner exit
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9628: a 9-register gate (`regs=`) made the gate plugin reject the file at load
    (`bad regs=/deref=/deref2= on gate ...`, MAX_REGS 8). The run exited at 0.0 s as "CP runner
    exited (rc 2)" with a legacy-monitor notice. Cost: one relaunch under a new run name.
- Idea: validate gate files (register count <= 8, deref length <= 64, register names) before
  launch, and print the plugin error in the harness verdict.

### F-005 A gate on a loop top only sees the iterations that run
- Category: briefs/handoff
- Status: open
- Occurrences:
  - 2026-12-09 E9628: a gate at the channel loop of the unit-2 dispatch ISR (0x7958EC) recorded
    channels 0 to 2 only, because the loop exits once the status word is clear. Channel 6, the
    point of the question, was never read. Cost: one run (about 6 min) and a second gate set.
- Idea: a brief or gate-writing note that states the loop exit condition, and gates that read
  each record at a fixed offset from the base on the first iteration.

### F-006 Xrefs show "no matches" for table-dispatched and tail-called functions
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9627: `a6700_disasm xrefs` reported "no matches" for the MTG group handler 0xB73530
    and for the group-wrapper entry 0x6BB230; both are reached through pointer tables or as `b.w`
    tails (the wrapper 0x6CC5F8 showed only a `b.w`). "No matches" reads as "no caller". Cost: a
    wrong lead of about 10 min.
- Idea: label each xref result as direct BL, B/tail, or indirect-only (table search), and print
  "no direct caller; table or indirect references not scanned" instead of "no matches".

### F-007 Brief paths for the emulators checkout are one folder off
- Category: briefs/handoff
- Status: open
- Occurrences:
  - 2026-12-09 E9626: the brief named `emulators/qemu-a6700/AGENTS.md` under the emulators
    checkout. The machine tree is `emulators/emulators/qemu-a6700/` (the repo keeps the
    `emulators/<machine>` prefix). Cost: a missed file on the first try and a search.
- Idea: state the real path in the brief, or add a path note to docs/A6700_SESSION_SETUP.md
  section 0 next to the layout table.

## Proposals

(none yet)
