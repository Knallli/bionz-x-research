# ILCE-6700 development friction log

A shared list of inefficiencies in the ILCE-6700 development workflow: tooling, run setup,
briefs, Ghidra access, docs, and handoffs. Every agent adds an entry when something costs
time that better tooling or a better process would have saved. The goal is a workflow that
learns from its own friction.

## Turn sinks: tool consolidation

Besides friction, agents record **turn sinks**: sequences of tool calls they repeat (within one
task or across tasks) that a single tool could do in one call. The aim is to save agent turns
and context, not just wall time. Typical signs:

- the same 3+ steps every time (copy a launcher, write a gate file, launch, poll, grep the log,
  count hits);
- reading large outputs only to extract a few numbers;
- hand-written one-off scripts that recur in other notes;
- looking up the same facts (addresses, paths, rung identities) in several files.

A turn-sink entry uses category `turn-sink` and adds two lines: **Steps** (the repeated
sequence, with a rough turn count) and **Tool sketch** (what one command would take as input
and print as output). Agents also review the existing tools they used (`tools/research/*`)
and note where a tool's output or interface forces extra turns (too verbose, missing a
summary mode, no machine-readable output, no single entry point).

## Ad-hoc tools: harvest what agents build for themselves

When an agent writes its own helper to reach its goal (a one-off decoder, log parser, byte
scanner, gate generator, Ghidra script, inline `python -c` longer than a few lines), that is a
sign a shared tool is missing. Agents must:

1. **Check first** whether a shared tool already does it (`tools/research/`, the "Tools"
   lines in docs/A6700_SESSION_SETUP.md, `python -m tools.research.<tool> --help`). Using an
   existing tool beats writing a new one, even when it needs one more flag.
2. **Keep the helper** as a file under `artifacts/a6700-boot/analysis/notes/<E-id>/scripts/`
   (git-ignored), never only inline in a shell call, so it can be harvested.
3. **Record it** as category `ad-hoc-tool` with: the script path, what it does in one line,
   inputs and outputs. If an existing `ad-hoc-tool` entry covers the same job, add an
   occurrence there instead (same job = same kind of input and output, even if the code
   differs).

At 5 occurrences the implementer turns the best of the collected scripts into a shared,
tested tool in `tools/research/`, documents it in docs/A6700_SESSION_SETUP.md, and the
coordinator points future briefs at it.

## Slow tools: native rewrites

Agents note tools whose run time costs real waiting (category `slow-tool`, with the measured
wall time and the input size). Typical case: a scanner that re-reads and re-decodes the whole
18 MB CP image on every call. The implementer then moves the hot path to a native component
(Rust under `tools/native/`, with a Python CLI wrapper and a pure-Python fallback so tests stay
hermetic), and prefers a build-once index plus millisecond queries over a faster full rescan.
Measured 2026-12-09: ad-hoc image scanners 1-7 s per call, `a6700_disasm xrefs` 0.3 s.

## How to add an entry

- Before adding a new entry, check whether an existing entry already covers it. If one does,
  add your occurrence under it (date, E-id, one line) instead of creating a duplicate.
- Keep each occurrence to one or two lines: what happened, and roughly what it cost
  (wall time, a refused run, a wrong lead).
- English only. No machine-local absolute paths, user names, or proprietary data.
- Agents append entries only. They do not edit or close other entries.
- Numbering (F-023): just before writing, take the next number after the highest `### F-NNN` in the
  file (`grep -o "^### F-[0-9]*" DEV_FRICTION.md | sort -V | tail -1`), and re-check after writing
  that no other entry has the same number.

Entry format:

```
### F-NNN <short title>
- Type: bug | improvement
- Category: tooling | turn-sink | ad-hoc-tool | slow-tool | runs/rungs | Ghidra | docs/map | briefs/handoff | build | other
- Status: open | proposed (P-NNN) | done (commit) | rejected (reason)
- Occurrences:
  - 2026-12-09 E9626: <what happened>; cost <...>
- Steps (turn-sink only): <repeated sequence>, about N turns each time
- Tool sketch (turn-sink only): <one command: inputs -> printed summary>
- Idea (optional): <what would have avoided it>
```

## Promotion rule

Count occurrences per entry (a bullet that names several runs or tasks counts each of them).

- **Type.** Every entry is a `bug` (something is wrong: a wrong result, a crash, a misleading
  message, a wrong path or doc statement, a broken test) or an `improvement` (it works but costs
  time: missing tool, turn sink, slow tool, missing doc). The category says where it is.
- **Wasted runs and big time sinks are fixed right away**, whatever the type: anything that
  silently wasted a run (wrong options, wrong binary, a control that was not a control) or
  cost more than about 15 minutes. Prefer a fix in the tool (fail fast, verify the effective
  configuration, refuse ambiguous input) over a doc line; add the doc line only as a
  supplement.
- **Bugs are fixed right away**, at any occurrence count, by the coordinator or an implementer.
  The only exception is a fix that would touch fidelity guards, firmware inputs or the camera;
  that goes to the owner.
- **Tests only where they pay off.** Add a test only when real logic could regress and a wrong
  result would be costly (a tool computing addresses, a cache, run classification, naming that
  other tools parse). Message wording, labels, doc lines and small flags get a one-time manual
  check instead, described in the report. Do not add a test per friction entry.
  Run only the focused test modules of the touched files; never the full suite unless
  absolutely necessary.
- **Minimal changes are fixed right away**, at any occurrence count: a doc line, a brief or
  checklist note, a clearer message, a small flag or option, a test that silences noise. The
  coordinator does them or sends an implementer without waiting.
- **Major improvements** (a new tool, a redesign, a new native component, anything that changes
  run, gate or snapshot semantics) follow the counts below.
- At **3 occurrences** the coordinator writes a proposal under "Proposals" below (the change,
  its scope: research vs. emulators repo, and how to verify it).
- At **5 occurrences** of a major change the coordinator sends an implementer agent right away, without waiting
  for an owner decision. The implementer fixes the behaviour (tool, process or doc change)
  with hermetic tests, commits in the right repository, and the entry is marked
  `done (commit)`. Changes that would weaken a fidelity guard, touch firmware inputs, or need
  camera access are never auto-implemented; they stay proposals for the owner.
- A single occurrence that cost more than about an hour or a whole run counts as a proposal
  immediately.

## Entries

### F-001 Pair rungs refused after the checkout relocation
- Type: bug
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
- Type: improvement
- Category: runs/rungs
- Status: done (13125705c: --status/--wait)
- Occurrences:
  - 2026-12-09 E9625: agent waited on the e9625-g2 monitor; the coordinator had to check the
    run state and tell it to continue.
  - 2026-12-09 E9626: same with e9626-g2 (stopped by the harness at 68.7 s wall).
  - 2026-12-09 E9630-g6: a foreground `sleep 240` was blocked by the shell tool ("use Monitor
    or run_in_background"); waiting needed a Monitor until-loop, about 3 extra turns.
- Idea: a run-status helper that reports ended/hung/progressing (epoch progress over time)
  so agents do not wait on a silent monitor.

### F-003 Long record paths exceed the Windows path limit
- Type: bug
- Category: docs/map
- Status: done (e13a62294: project_paths.long_path, 240-char guard)
- Occurrences:
  - 2026-12-09 E9625 records: `test_repository_render_links_all_resolve` fails on the E9553
    record, whose full path is exactly 260 characters.
- Idea: cap evidence record file names (length check in the record tooling or a test).

### F-004 Gate-file register or deref errors surface only as an opaque runner exit
- Type: improvement
- Category: tooling
- Status: partly done (5acc74d8d: a6700_gate_run covers gated runs)
- Occurrences:
  - 2026-12-09 E9630 e9633-g1: the K gate copied the E9620 deref (`r5+0:4`) but in the dispatch `r5` is `fb`, not the payload. The run was "reached" with no error and the gate logged the fb vptr instead of K. Nothing flagged it; only the raw log showed the wrong value.
  - 2026-12-09 E9628: a 9-register gate (`regs=`) made the gate plugin reject the file at load
    (`bad regs=/deref=/deref2= on gate ...`, MAX_REGS 8). The run exited at 0.0 s as "CP runner
    exited (rc 2)" with a legacy-monitor notice. Cost: one relaunch under a new run name.
- Idea: validate gate files (register count <= 8, deref length <= 64, register names) before
  launch, and print the plugin error in the harness verdict.

### F-005 A gate on a loop top only sees the iterations that run
- Type: improvement
- Category: briefs/handoff
- Status: partly done (5acc74d8d: a6700_gate_run covers gated runs)
- Occurrences:
  - 2026-12-09 E9632: `a6700_gate_run` printed `WARN cp: 8 of 8 label(s) never hit` for the first run (g1). Every gate address was checked as an instruction start before the run (BL-target entries and prologues by linear decode, function entries by Ghidra). The zeros were then validated with three positive controls in g2 (hits 1627, 1628, 813), so the warning did not hide a dead gate. Cost: one extra run of about 6 minutes.
  - 2026-12-09 E9628: a gate at the channel loop of the unit-2 dispatch ISR (0x7958EC) recorded
    channels 0 to 2 only, because the loop exits once the status word is clear. Channel 6, the
    point of the question, was never read. Cost: one run (about 6 min) and a second gate set.
- Idea: a brief or gate-writing note that states the loop exit condition, and gates that read
  each record at a fixed offset from the base on the first iteration.

### F-006 Xrefs show "no matches" for table-dispatched and tail-called functions
- Type: improvement
- Category: tooling
- Status: done (c6c5ad30f, a6700_refs)
- Occurrences:
  - 2026-12-09 E9630: the walker caller `0x1F5910` and the accessor slot `vt+0x78` have no direct xref (reached through vtable slots); the chain from the constructor to the classifier (validate, accessor `vt+0xC`, accessor `vt+0x90`, a small table) was followed by hand over six `disasm` calls. About 15 min.
  - 2026-12-09 E9627: `a6700_disasm xrefs` reported "no matches" for the MTG group handler 0xB73530
    and for the group-wrapper entry 0x6BB230; both are reached through pointer tables or as `b.w`
    tails (the wrapper 0x6CC5F8 showed only a `b.w`). "No matches" reads as "no caller". Cost: a
    wrong lead of about 10 min.
  - 2026-12-09 E9630: the same wrong entry `0x6BB230` gave "no matches"; the real function `0x6BB1FC`
    has three direct BL callers (found by Ghidra `get_xrefs_to` only after the address was fixed).
    The notes had recorded "no direct caller" from the offline scan. Cost: about 20 min and a
    superseded note.
  - 2026-12-09 E9629: `xrefs` of the AWAIT<1> child `0x3228b60` returned no matches (it is reached by dispatch); the caller stayed unknown until a manual read of its body. About 2 calls wasted.
- Idea: label each xref result as direct BL, B/tail, or indirect-only (table search), and print
  "no direct caller; table or indirect references not scanned" instead of "no matches".

### F-007 Brief paths for the emulators checkout are one folder off
- Type: bug
- Category: briefs/handoff
- Status: done (6c09fd692: setup 2.8 shell/paths box)
- Occurrences:
  - 2026-12-09 E9626: the brief named `emulators/qemu-a6700/AGENTS.md` under the emulators
    checkout. The machine tree is `emulators/emulators/qemu-a6700/` (the repo keeps the
    `emulators/<machine>` prefix). Cost: a missed file on the first try and a search.
- Idea: state the real path in the brief, or add a path note to docs/A6700_SESSION_SETUP.md
  section 0 next to the layout table.
  - 2026-12-09 P-001 implementer: brief named the plugin source under `emulators/qemu-a6700/tools/`; it is under the nested `emulators/emulators/qemu-a6700/tools/`. Cost one search turn.

### F-008 Addresses in notes and briefs are not checked against instruction boundaries
- Type: improvement
- Category: briefs/handoff
- Status: done (d9971842c: a6700_refs check)
- Occurrences:
  - 2026-12-09 E9630: vtable slots carry the Thumb bit (raw `0x006cef27` is code `0x6CEF26`). A gate or note written from the raw slot value is one byte off. `notes/e9630/scripts/vt_slots.py` strips the bit. No run was lost.
  - 2026-12-09 E9627: the note and brief named the group routine `0x6BB230`, which lies inside the
    4-byte `movt` at `0x6BB22E`; the real entry is `0x6BB1FC`. Every "entry" gate or xref built on
    the wrong address would have recorded nothing. Cost: one wrong chain (about 20 min) and a
    corrected note (E9627 static note section 0).
- Idea: when an address is cited as a function entry, have the note tooling decode it and check
  that it starts a `push` or is a known boundary; print a warning otherwise.

### F-009 Ghidra CP instance not running when the session started
- Type: improvement
- Category: Ghidra
- Status: done (6c09fd692: checklist step 4)
- Occurrences:
  - 2026-12-09 E9627: `ghidra-cp` `list_instances` returned no instances at the start; the
    static work fell back to the offline disassembler. The CP server (port 8091) came up later
    after a coordinator message. Cost: the Ghidra cross-check was delayed and started late.
- Idea: a session preflight line (`ghidra_mcp status --all`) in the brief, with the expected
  instance names, so a missing server is known before the static work starts.

### F-010 Git Bash shell here: WSL paths and `$VAR` inside `wsl bash -lc` fail silently
- Type: improvement
- Category: tooling
- Status: done (6c09fd692: setup 2.8)
- Occurrences:
  - 2026-12-09 E9627: the Bash tool runs Git Bash, so `cd /mnt/c/...` failed; the launcher and
  - 2026-12-09 E9628: the first Bash call used `cd /mnt/c/...` and failed (Git Bash); the path had to be `/c/...`. About one wasted call.
    checks had to run through `wsl -d Debian`. A `$L` variable inside `wsl bash -lc '...'` expanded
    to empty, and `ls -la $L` silently listed the repository root, so the first gate-count check
    read zero hits from a wrong path. Cost: about 4 wasted calls and one wrong "0 hits" reading.
- Idea: state in the brief that WSL commands use `wsl -d Debian bash -c '<cmd>'` with absolute
  `/home/...` or `/mnt/c/...` paths and no shell variables; add the same note to
  docs/A6700_SESSION_SETUP.md section 0.

### F-011 Gated run from a rung takes many manual steps
- Type: improvement
- Category: turn-sink
- Status: done (5acc74d8d, a6700_gate_run)
- Occurrences:
  - 2026-12-09 E9630 e9633-g1: one `--dry-run`, then one run with `--gates-cp` and `--gates-ap`. The runner refuses either file alone, so the 229-gate AP set was loaded for a CP-only question. No launcher copy and no hand count; the tool did what P-001 intended.
  - 2026-12-09 E9626 g1-g3, E9627 g4-g5, E9627 g6: each gated run copied a launcher, wrote a
    gate file, launched, waited on a monitor, then grepped and counted gate hits by hand.
  - 2026-12-09 E9630-g6 (E9627 follow-up): about 12 turns: launcher copy with sed, gate file,
    launch (background), one count attempt that read zero from a wrong path (F-010), a second
    count, a blocked `sleep` (F-002), then a Monitor until-loop; counts were typed by hand.
- Steps: copy launch_gN.sh, edit gate file (8-register limit checked by hand), launch in WSL,
  monitor, tail log, grep gate labels, count hits per label; about 8-12 turns per run.
- Tool sketch: `a6700_gate_run --rung e9590 --gates <file> --epoch 60000 --name <run>`:
  validates the gate file before launch, runs, waits, and prints one table of hit counts and
  first/last epoch per gate label plus the run verdict (reached, refused, crashed, hung).

### F-012 Ghidra cross-check needs five to eight tool turns before the first result
- Type: improvement
- Category: turn-sink
- Status: done (c6c5ad30f, a6700_refs); partly: Ghidra start-up and writer/arg-setter search remain
- Occurrences:
  - 2026-12-09 E9630-g6 (E9627): `ghidra-cp` tools are deferred. Steps: `list_instances` (empty,
  - 2026-12-09 E9628: `ghidra-cp` tools deferred again; ToolSearch load, `list_open_programs` and `list_class_members` (0 members: no class namespaces in the project) before the first answer; about 3 turns.
    then populated later), `search_tools` x2, `load_tool_group` x2 (xref, analysis), `ToolSearch`
    to fetch the schemas, then `get_xrefs_to` x2 to get the first answer. About 8 turns.
  - 2026-12-09 E9629: the appFw listing of run_i (3085 instructions) exceeded the reply limit and was saved as a 168 KB one-line JSON file; a first regex over it hit the 120 s timeout and went to background. About 4 extra turns.
- Steps: list instances, search the catalogue, load two groups, fetch schemas, call; then one
  call per address batch.
- Tool sketch: `ghidra_mcp query --program a6700-cp --xrefs 0x6bb1fc,0x6cc5f8 --data-refs
  0x6bef0b` (read-only; loads the groups itself) printing per address: callers with kind (BL,
  B/tail, DATA slot with the holder), and a single line when there are none. Interface note:
  batch addresses are supported (`addresses=`), but the group and schema loading is not, so
  each new session repeats it.

### F-013 Caller chain and entry check need one call per question (offline disassembler)
- Type: improvement
- Category: turn-sink
- Status: done (c6c5ad30f, a6700_refs)
- Occurrences:
  - 2026-12-09 E9630: "what is r2 at each call site of the accessor constructor" needed 12 `disasm` windows, one per site. `notes/e9630/scripts/callsite_args.py` prints every site with its setup in one call. Its setter filter is noisy (it also lists `mov r0`) and should keep only the argument registers.
  - 2026-12-09 E9630-g6 (E9627): to check one routine I ran `disasm` at the candidate entry, a
  - 2026-12-09 E9628: to find the callers of vtable slot 25 I first ran a whole-image search for `ldr rX,[rY,#0x64]` (about 300 hits, mostly stack loads), then one `disasm` per candidate movw site (11 sites); no caller narrowed. About 8 turns.
    byte scan for its pointer word, `xrefs` (one target per call), a context disassembly at each
    caller, a vtable neighbourhood dump, and a backward scan for `push`. About 10 turns, and the
    first candidate address was wrong (F-008).
  - 2026-12-09 E9629: the caller chain from the 0x0119 builder to the AWAIT child took 5 `xrefs`/`disasm` calls (builder, category wrapper, child, the child's callers, the second caller); one `chain` call would print it.
- Steps: disasm candidate; check it starts a `push`; scan the image for pointer words; xrefs per
  target; disasm each caller; dump vtable neighbours; repeat for the callee's callees.
- Tool sketch: `a6700_disasm chain cpapp-b.bin --base 0x108000 --entry 0x6bb1fc --depth 1`
  printing: entry boundary check (warns on mid-instruction), direct callers with the caller's
  function start, pointer-table and vtable-slot refs with the slot holder, and a 6-line summary
  of the callee body (calls, tail jumps, offsets used).

### F-014 Unit register map needs a hand-written decoder over the table sites
- Type: improvement
- Category: turn-sink
- Status: done (d9971842c: a6700_refs mmio)
- Occurrences:
  - 2026-12-09 E9630-g6 (E9627): to list every MMIO offset of the unit-2 base I wrote three
    throwaway scripts (find the table load sites, decode the offset of each accessor arm, linear
    sweep for stores) and read the accessor family by hand. About 6 turns, one wrong window size.
- Steps: find the sites that load the base table; decode each accessor's offset and direction;
  sweep the family for stores; compare with the notes.
- Tool sketch: `a6700_disasm mmio-map cpapp-b.bin --base 0x108000 --table 0xd4e3ec --units 3`
  printing one row per offset (read or write, site VA, function start) and flagging offsets with
  no decoded access.

### F-015 No shared tool finds vtable bases, their RTTI names, or the code that installs a vptr
- Type: improvement
- Category: ad-hoc-tool
- Status: done (c6c5ad30f, a6700_refs)
- Occurrences:
  - 2026-12-09 E9630: the DevPanel and accessor vtables were read by hand arithmetic (the constructor stores base+8; slots carry the Thumb bit). `notes/e9630/scripts/vt_slots.py` (ad hoc) prints raw and code address per slot. About 8 turns.
  - 2026-12-09 E9628: to locate the vtable runs around three E9627 slots and the code that installs them, I
    wrote six one-off scanners over `cpapp-b.bin`: vtable run extent and index (`scripts/vt_scan.py`),
    RTTI typeinfo name read (`scripts/vt_scan2.py`), movw/movt and ADR materialisation (`scripts/vt_ctor_scan.py`,
    `scripts/vt_movw_loose.py`, `scripts/vt_a32_scan.py`), and literal-word search near each base
    (`scripts/vt_lit_scan.py`); all under `artifacts/a6700-boot/analysis/notes/e9628/`. Inputs: image path,
    slot or base addresses. Outputs: run extent, slot index, class name from RTTI, and site lists (none found
    for the four vtables, so the constructor question stayed open). Cost: about 10 turns and a dead end on
    Thumb-only search. Shared tools checked first: `a6700_disasm xrefs` (BL/B and ADRP+ADD only), Ghidra
    `get_xrefs_to` (data refs only; E9627 found none).
- Steps (turn-sink, same job): scan the image for a vtable run around a code-pointer slot, read the RTTI
  record before the address point, search for code that builds the address point. About 10 turns each time.
- Tool sketch: `python -m tools.research.a6700_vtable cpapp-b.bin --slot 0xd05110 --base 0x108000` printing
  the run extent, slot index, typeinfo name and base class name, and every movw/movt, A32 movw/movt, ADR and
  literal site that materialises the address point (or "none found; literal pools and ADR scanned").
- Idea: a `vtable` mode in `a6700_disasm` (Thumb and A32 movw/movt, ADR, literal pools) with its RTTI name
  read; the E9630 `mmio-map` idea (F-014) fits the same tool family.

### F-016 Ghidra instruction search returns hundreds of stack-slot matches for an offset pattern
- Type: improvement
- Category: tooling
- Status: done (c6c5ad30f, a6700_refs)
- Occurrences:
  - 2026-12-09 E9628: `search_instructions` with mnemonic `ldr` and operand `#0x64]` over `cpapp-b.bin` returned 300 matches (capped) out of about 831,000 scanned instructions, most of them `ldr r, [sp,#0x64]` stack loads. About 40 KB of output that did not narrow the virtual-call sites. Cost: one large turn; the route was dropped.
- Steps (turn-sink, same job): find the call sites of vtable slot N by searching `ldr rX,[rY,#N*4]` followed by `blx`, then keep only sites whose base register holds an object of one class. About 3 to 5 turns each time, usually still unnarrowed.
- Tool sketch: `a6700_disasm vcalls cpapp-b.bin --base 0x108000 --slot-offset 0x64` printing the `ldr rY,[rX,#off]; blx rY` sites (sp-based loads excluded) with the enclosing function and a count per function.
- Idea: exclude `sp`-based loads and print a count line by default; add `--class-vtable` to tie a site to a known vtable.

### F-017 Ghidra listings over the reply limit land in a one-line JSON file
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9629: `disassemble_function` on appFw `run_i` returned 3085 instructions, over the reply limit; the reply was saved to a file as one JSON line. Counting its call instructions with a regex blew the time limit. Reading it with `json` in a short script took 2 calls.
- Idea: a `max_lines` or `calls_only` option on `disassemble_function`, or a plain text dump of the listing beside the JSON.

### F-018 Owner dump inventory is not self-describing (boot type, user space, windows)
- Type: improvement
- Category: turn-sink
- Status: done (fc3036eb9: a6700_dump_summary)
- Occurrences:
  - 2026-12-09 E9629: the brief treated `state-2` and `state-3` as two live user-space captures. `state-2` holds 192 kernel-only process files; `state-3` starts with a WARMBOOT line. Found only by reading `info.txt`, dmesg markers and pid files, about 12 turns.
- Steps: read the `info.txt` head; grep dmesg for WARMBOOT, UDIF and LIRO counts; count threads per pid file; parse task ticks; diff the two `interrupts_*` snapshots and divide by the uptime window; diff `udm_gpio` RDATA. About 12 turns per dump pair.
- Tool sketch: `python -m tools.research.a6700_dump_summary <dump-dir> [<other-dump>]` printing boot type (WARMBOOT or cold), uptime window, user-process count, thread groups with ran and total ticks, IRQ rates per window, and GPIO RDATA bit changes between two dumps (labels only, no raw content).
- Helpers already written: `artifacts/a6700-boot/analysis/notes/e9629/scripts/thr_ticks.py` and `irq_delta.py` (see F-019).

### F-019 Ad-hoc helpers for dump thread ticks and IRQ deltas
- Type: improvement
- Category: ad-hoc-tool
- Status: done (fc3036eb9: a6700_dump_summary)
- Occurrences:
  - 2026-12-09 E9629: wrote `notes/e9629/scripts/thr_ticks.py` (task file to thread counts, nonzero-tick threads, named groups) and `irq_delta.py` (two interrupt snapshots to per-IRQ delta and rate). Same job as F-018, so F-018 is the entry to implement.
- Idea: fold both into the `a6700_dump_summary` tool proposed in F-018.

### F-020 Ghidra program executable_path points to another host's checkout
- Type: bug
- Category: Ghidra
- Status: done (e13a62294: compare by Executable SHA256 program option)
- Occurrences:
  - 2026-12-09 E9629: `list_open_programs` for appFw.so reported an `executable_path` under another host's home directory. The image base (00100000) matched the brief, but the path cannot confirm that the open program is this host's file. One extra check call.
- Idea: `list_open_programs` reports a SHA-256 of the executable; compare it with `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` before trusting the instance.

### F-021 Epoch unit not documented
- Type: improvement
- Category: docs/map
- Status: done (6c09fd692)
- Occurrences:
  - 2026-12-09 P-001: the draft tool divided guest_ns by 1e9; an epoch is 1 ms of guest time and is not stated in the harness or timebase docs. Cost a wrong mapping and a test that passed by accident.
- Idea: one line in the harness docstring and docs/A6700_SESSION_SETUP.md section 3.

### F-022 No a6700 QEMU build key in the host config
- Type: improvement
- Category: tooling
- Status: done (6c09fd692: a6700_qemu_build host key; preflight/address_map/runctl_run not yet switched)
- Occurrences:
  - 2026-12-09 P-001: `project_paths.host_config["qemu_build"]` defaults to the a6400 build on WSL, so every a6700 tool hardcodes `~/qemu-a6700-build`.
- Idea: add an `a6700_qemu_build` host key and use it in all a6700 tools.

### F-023 Concurrent agents pick the same entry number
- Type: improvement
- Category: docs/map
- Status: done (rule in 'How to add an entry')
- Occurrences:
  - 2026-12-09 E9629: my F-017 and F-018 were already in HEAD when the implementer committed F-017 and F-018 (epoch unit, QEMU build key); HEAD then had two entries per number. The implementer renumbered theirs to F-021 and F-022 in an uncommitted working-tree edit; the commit that carries it was still pending at the time of this note. Cost: one check and a note to the coordinator.
- Idea: take the next free number from `grep -o "^### F-[0-9]*" DEV_FRICTION.md | sort -V | tail -1` just before the append, and re-check after the commit.

### F-024 `a6700_disasm` prints "stop: read budget exhausted" at the end of a normal --len range
- Type: bug
- Category: tooling
- Status: done (6c09fd692)
- Occurrences:
  - 2026-12-09 E9630: the message appears at exactly start + `--len` (0x6D1090 + 0x60 printed `stop ... at 0x6d10f0`; 0x1FE8E0 + 0x90 printed `0x1fe970`), with no read limit reached. It reads as truncation, so about three decodes were repeated over other ranges. A pipe to `head` does not cause it (checked).
- Idea: print "end of --len range at X (next instruction X)" and keep the budget wording for a real limit only.
  - 2026-12-09 E9631: `a6700_disasm disasm --len 0x70` at 0x1F5930 ended at 0x1F59A0 with the "read budget exhausted" line again (exactly start + len). A start address inside a data run gave "no instruction decodes" with no hint about the next decodable address.

### F-025 No wait primitive for a background gated run (the harness blocks `sleep`)
- Type: improvement
- Category: turn-sink
- Status: done (13125705c: --wait)
- Occurrences:
  - 2026-12-09 E9630 e9633-g1: a `sleep 60` poll was blocked by the harness ("use Monitor or run_in_background"). The run was still going after several minutes; it was checked by hand with `tail` on the harness log, about five polls.
- Steps (turn-sink only): tail the launcher log and the harness log; check for `<run>.gate.json`; repeat.
- Tool sketch (turn-sink only): the foreground `a6700_gate_run` already waits and prints the verdict; the cost came from starting it in the background. Run it in the foreground with a Bash timeout of 600000 ms when the run is expected to finish within 10 minutes.
  - 2026-12-09 E9636: a `wsl ... a6700_gate_run ... &` launched from the Git Bash tool returned at once (`exit 0`) while the run went on in WSL. The verdict is only in `<runs>/<prefix>-<name>.out` and `.gate.json`; the launcher log was empty.

### F-026 `a6700_gate_run --summarize` shows only the last deref; the value distribution needs the raw log
- Type: improvement
- Category: tooling
- Status: done (6c09fd692: --summarize --values)
- Occurrences:
  - 2026-12-09 E9630 e9633-g1: the summary's `last deref` column is the last hit only. To learn that the class word was 1 for all 1628 constructor hits and that the walker ran only on one subsystem, I grepped `/home/simon/a6700-xfs/runs/<run>/cp/pc_gates.log` (`REGS`/`DEREF` lines) by hand. About 3 turns.
- Idea: `--summarize --values <label>` printing counts of each register or deref value per gate.
  - 2026-12-09 E9631 e9634-g1: the `last deref` column again showed one value per gate. The distribution of `r0`, `r1`, `r14` and the deref values came from grepping `pc_gates.log` (`REGS name=...`) with `sort | uniq -c`, about 4 turns. The summary needs `--values <label>` (see the proposal under F-026).

### F-027 No shared tool to find who writes a field, passes an argument, or holds a function pointer
- Type: improvement
- Category: ad-hoc-tool
- Status: done (c6c5ad30f, a6700_refs); partly: Ghidra start-up and writer/arg-setter search remain
- Occurrences:
  - 2026-12-09 E9631: to find the origin of the class word at `ref+0xC` I needed four searches that no shared tool does: (a) MOVW/MOVT pairs and literal words for a vtable address (inline constructors), (b) pointer words and ARM BLX sites for a Thumb function, (c) Thumb `ldr.w [rN,#off]` sites followed by `blx` through the same register (virtual calls, with the argument register set before the call), (d) the decoded setter argument. `a6700_disasm xrefs` sees only Thumb BL/B and ADRP+ADD, so the class setter (vtable slot `+0x8C`, called as `vt+0x8C(ref, 3)`) and the promotion were invisible to it. About 12 turns; the class-3 source was found only after the setter route.
  - Helpers written this session (saved under `notes/e9631/scripts/`): `find_imm_pairs.py`, `find_ctor_inline.py`, `find_ptr_and_blx.py`, `find_vslot_loads.py` (superseded by `find_vcall_setter.py`), `find_vcall_setter.py`.
  - 2026-12-09 E9636: the question "who writes `+0x30`, `+0x3C`, `+0x5C` on the accessor object" had no shared answer. `a6700_refs vcalls --offset` lists writers through the vtable slot only (65 sites for slot `+0xB0`), not direct `str` stores into the object. A small decoder (`notes/e9636/scripts/vt_slots.py`) read the slot targets; direct stores were left unknown.
- Steps (turn-sink only): decode the candidate; search its vtable slot; search the slot's virtual calls; read the setter argument; repeat for the caller.
- Tool sketch (promotion candidate, count 1 of the 3 needed): one `a6700_callers` command with `--field-writes OFF`, `--slot OFF`, `--ptr ADDR`, `--const VALUE`, each printing address, LR and the argument register setup. Promotion needs the second occurrence (proposal).

### F-028 "Standing" was used for a per-tick stack slot in E9633 and E9630, so a DevPanel "standing accessor" was sought that does not exist
- Type: bug
- Category: docs
- Status: open
- Occurrences:
  - 2026-12-09 E9631: E9633 section 6 called the VdfDisplay accessor 0x2B73D74 "standing", and E9630 asked for a DevPanel "standing accessor" analogous to it. The gate log shows the accessor address is rebuilt by the executor (`0x6D102C`, LR `0x6D1031`) on each of 814 ticks at the same stack slot, so there is no standing object to find. The label cost one wrong search (the DevPanel analogue) and one static chase of the wrong structure. Fix: E9631 section 5 records the correction; E9630 and E9633 need a pointer to it.
- Idea: a gate-log rule that a fixed address reused by a constructor counts as a per-call slot, not a standing object (check the constructor's LR against the hit count, one line in the gate summary).

### F-029 Vtable constructor search must use the group start (base - 8)
- Type: improvement
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 P-002: CP constructors load the vtable group start (base - 8), not the slot-0 address; searches for the vtable address itself report "no constructor" (vt_ctor_scan.py had this blind spot). a6700_refs `vtable` handles it.
- Idea: one line in docs/A6700_SESSION_SETUP.md 2.11 and in briefs.

### F-030 Overlapping image tools (cp_image_index vs a6700_refs)
- Type: improvement
- Category: tooling
- Status: done (d9971842c, f564147df: a6700_refs is the front door; cp_image_index raw scanner)
- Occurrences:
  - 2026-12-09 P-002: `cp_image_index.py` (section 2.7) already does part of a6700_refs; two overlapping entry points.
- Idea: point section 2.7 at a6700_refs and retire or wrap the overlap.

### F-031 Full suite red for reasons unrelated to the change under test
- Type: bug
- Category: tooling
- Status: done (3bc47a3ce, 461173f09: dashboard regenerated, cp-prc-ports window, long-path link check); status snapshot refreshed in 461173f09 (suite green except unrelated new failures)
- Occurrences:
  - 2026-12-09 P-002: 10 failures in the full suite: stale generated research-status dashboard (test_research_status_*), the F-003 path-length link, and cpmap_domains `cp-prc-ports 0xf35a1000 missing from MODEL_WINDOWS`. Agents cannot tell their own regressions apart.
- Idea: regenerate the dashboard in the same change that edits the map, and fix the model-window table after the emulators split.

### F-032 Reading a range of evidence records overflows the output
- Type: improvement
- Category: turn-sink
- Status: done (6f883e729: evidence_digest)
- Occurrences:
  - 2026-12-09 status refresh: bulk-reading E9572-E9625 (about 500 KB) overflowed and had to be re-read section by section; the largest cost of the task.
- Steps: list records, read each header, corrections, result and next-boundary sections; about 10+ turns.
- Tool sketch: `python -m tools.research.evidence_digest E9572..E9625 [--sections title,result,corrections,next]` printing one compact block per record.

### F-033 Shell pitfalls on the Windows host (python3 stub, PowerShell commit -F -)
- Type: improvement
- Category: other
- Status: done (6c09fd692: setup 2.8)
- Occurrences:
  - 2026-12-09 status refresh: `python3` is the Windows Store stub; every call needed `venv\Scripts\python.exe`.
  - 2026-12-09 F-031 fix: in PowerShell, `git commit -F -` with a piped here-string is read as a file name; a temp file was needed.
- Idea: a short "Windows host shell" box in docs/A6700_SESSION_SETUP.md 2.8 (also covers F-010).

### F-034 Full suite output has stray stderr lines that look like failures
- Type: improvement
- Category: tooling
- Status: partly done (6c09fd692; 92d1e1b9a doc pins behind PRISM_DOC_TESTS=1)
- Occurrences:
  - 2026-12-09 F-031 fix: the 4-minute suite prints the a6700_disasm empty-fixture message and temp-dir run logs; agents cannot scan the output for real failures.
- Idea: silence or capture stderr in those tests.

### F-035 a6700_refs reports misaligned BL sites and mis-snapped function entries, which built a false caller chain
- Type: bug
- Category: tooling
- Status: done (c9953514b: instruction-boundary pass, Capstone re-check per caller)
- Occurrences:
  - 2026-12-09 E9632: `a6700_refs tree 0x6C3F56 --depth 8` gave a 4-level chain (`0x78F10A <- 0x78F73E <- 0x417C26 <- 0x6C3DE0`) and `0x569DD0 <- 0x6C3FF4`. Linear decode (`a6700_disasm`) and Ghidra refute the links: `bl 0x417CBC` is `ldrb.w` (the real BL is at `0x417CBA`); `bl 0x78F13A` and `bl 0x78F800` are not BLs; the real BL at `0x569EB8` targets `0xBD8170`, not `0x6C3FF4` (interior to Ghidra's FUN_006c3f56). Pointer words that the index calls "vtable-slot" (for `0x78F10A`, 21 words) were Thumb instruction bytes.
  - Cost: about 10 turns to decode and refute the chain link by link, before the real caller (the `0x6C3D98` method) was found.
- Idea: a `who`/`tree` mode that only counts BL sites whose halfword pair decodes as a BL on a 2-aligned boundary, marks each caller with its linear-decode verification, and does not snap a `bl-target` into a function body that Ghidra defines.
  - 2026-12-09 E9636 (before commit c9953514b was in this checkout's history): `a6700_refs who 0x1BC46A` snapped the DISP block to fn `0x1BBEAC`; the entry of the enclosing DISP receiver is `0x1BBDD8` (matches E9584). Caller `0x1CB7AC` was snapped to the wrong function too, until re-run on the fixed tool (`0x1C1550` in `0x1C0EF0`). Cross-checked by linear disassembly.

### F-036 a6700_refs cannot resolve CP RAM addresses; wait objects and task state need a RAM-aware read
- Type: improvement
- Category: tooling
- Status: done (2710c8930: a6700_ram offline rung RAM reader)
- Occurrences:
  - 2026-12-09 E9632: `who 0x1A79BE0` and `who 0x1A79C08` (task wait objects of tasks 0xCE and 0xCF, RAM addresses) returned a false far entry `0x1217F8C +0x861C54` with "no references". The index scans the image only, so RAM references (movw/movt to RAM, object tables) cannot be answered. The wait-object identity (mailbox id, sender) stayed undetermined.
- Idea: `who` should refuse RAM addresses with an explicit "not in image" message, and a RAM-aware query (for example, the CP mailbox table, or gate deref of the wait object) should be a documented path.

### F-037 `vcalls` with a generic slot offset cannot narrow the invoker of a vtable method
- Type: improvement
- Category: tooling
- Status: partly done (c9953514b: grouping, object-source, --in-function/--obj/--narrow; static narrowing limited)
- Occurrences:
  - 2026-12-09 E9632: `vcalls --offset 0x14 --class DevCmdUpdateYuvPin` returned 483 sites (the offset is shared by many classes; no object type is known). `--local` returned 0 because the invoker is outside the functions that materialize the vtable. `vcalls --offset 0x2C` returned 704 sites. Neither gave a usable candidate list; the trigger had to be read from the gate instead.
- Idea: a gate-plan helper that takes a vtable method and returns the materialization sites plus a gate on the method entry (one hit per call, whatever the object), and reports "entry never hit" as the zero-invoker check.

### F-038 Ghidra has no function for a vtable-only method, so "no callers" is misleading
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9632: Ghidra `get_functions` for `0x6C3D98` returned "Function not found" and `get_xrefs_to 0x6C3D98` returned 0 references, although the vtable word `0xD057F4` points there. Ghidra therefore reported `caller_count 0` for FUN_006c3f56, which is the claim E9631 and the brief relied on. The real caller is a direct `bl` at `0x6C3DE6` inside the undefined method.
  - The same gap hid `0x1FB2DC` (vt+0x2C handler, Ghidra caller count 0).
  - 2026-12-09 E9636: `get_functions` on `0x1F8884` (DevPanelCmdOutv execute, vt+0x14 of `0xD06060`) returned "Function not found" in `ghidra-cp` (8091) and `ghidra` (8089); the bytes are a valid Thumb prologue and `0x1F5910` in the same image is defined. Creating the function would change the shared program, so the decode used Capstone (`a6700_disasm --space ghidra`). Same gap as E9632 and F-044.
- Idea: before writing "no static callers", check the vtable table of the callee's neighbour (`a6700_refs who` for the containing function) and whether the BL is in an undefined range (`disassemble_function` on the raw address).

### F-039 Ghidra MCP program name must be the file name, and an unlisted name fails only at call time
- Type: improvement
- Category: tooling
- Status: done (use `cpapp-b.bin`)
- Occurrences:
  - 2026-12-09 E9632: the first `get_functions` used `program=ghidra-cp` (the MCP server name) and failed with "Program not found: ghidra-cp Available programs: cpapp-b.bin". Costs one turn.
- Idea: name the program in the setup doc section 2.4 as the file name, not the server name.

### F-040 Gate runs from rung e9590 to epoch 60000 took about 6 minutes of wall time, not about 60 seconds
- Type: improvement
- Category: slow tool
- Status: partly done (54a36de67 harness fix, 13125705c --until-hit early stop; emulator barrier pending)
- Occurrences:
  - 2026-12-09 E9632: `a6700_gate_run ... --epoch 60000` took `real 6m0.758s` (g1) and `real 5m56.749s` (g2). The memory note "sim runs are cheap, about 60 s from a rung" applies to shorter windows. Each zero-hit verdict costs one full window. The dry run returned at once.
  - 2026-12-09 E9637: `wall_s` of the gated runs to epoch 60000 from rung e9590: 443 s, 511 s, 503 s (three in parallel); observer-free pair 380 s and 370 s (two in parallel). A rung-identity failure refuses in 4 s.
- Idea: state the expected wall time for each window in the setup doc, and show the epoch-progress rate in the run output.
  - 2026-12-09 E9636: two gated runs from `e9590` to 60000 (`e9636-g1` and `e9636-g2`, launched 16:23 and 16:25 in parallel, receipts 16:30): about 7 minutes wall each, both `reached` with `0 of 10 checks failed`.

### F-041 Zero-hit CP gate runs need a positive control in the same run
- Type: improvement
- Category: process
- Status: done (13125705c: automatic positive control gate)
- Occurrences:
  - 2026-12-09 E9632: g1 had 8 CP gates and all were zero, and the raw `pc_gates.log` showed `first_vcpu=-1` for every gate. Without a control, a zero could be a dead gate path. g2 added three E9634 control gates (`6d1154`, `6cede8`, `1f5910`), which hit 1627, 1628 and 813 times, so the zeros in g2 are valid. That cost one extra 6-minute run.
- Idea: `a6700_gate_run` appends a control set (a known-hit address per preset) to every gate file and fails the verdict when the controls stay at zero.

### F-042 `a6700_refs --json` is a global flag; placed after the subcommand it is rejected
- Type: bug
- Category: tooling
- Status: done (c9953514b)
- Occurrences:
  - 2026-12-09 E9632: `a6700_refs who 0x6C3DE0 --json` failed with "unrecognized arguments: --json". The setup doc writes `who|tree|vtable|vcalls <addr> [--json]`, which suggests the flag follows the address.
- Idea: write `a6700_refs --json who <addr>` in section 2.11, or accept the flag after the subcommand.

### F-043 knowledge_map query takes terms, not addresses; the address was found only in the cp-map shard and the task listing
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9632: `knowledge_map query 0xE90104`, `0x6C3F56` and `0xBD74E6` returned "No map entry" (the area list only). The same address was in `docs/a6700-cp/cp-map/shards/RES.json` (`task:0xce`, entry `0x00bd74e6`) and in the E9507 task listing. The task table at `0xE90000` was found only through that shard and a `grep` on the listing.
- Idea: `knowledge_map query` should also search the cp-map shard keys and the entry fields (`entry`, `record`, `stack_addr`) when the term is an address.

### F-044 Ghidra CP has no function at the dispatch and factory addresses that the byte scan finds; the function name came from a string
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9636: `mcp__ghidra-cp__force_decompile` on `0x1CB7AC` (SendVDF_UpdateYuv) and on `0x1C0EF0` / `0x1C1518` (the fid switch) returned "Function not found" (Ghidra function list lacks them). The name `InfraBB::Function::SendVDF_UpdateYuv` was read from the string that the code references with `adr` at `0x1CBA78`, by a byte read of the image (no Ghidra call). The image has 48,721 functions, so the list is incomplete for this region.
- Idea: `a6700_refs` (or a new read-only tool) lists the strings a function references (`adr`/`ldr pc`), so the name is one call; the Ghidra "not found" error should say that the function is undefined and offer the byte-level listing.

### F-045 No TBH table resolver; the table base is the TBH instruction plus 4, and the first attempt used the instruction address
- Type: improvement
- Category: tooling
- Status: done (d9971842c: a6700_refs switch, TBB/TBH edges in index v3)
- Occurrences:
  - 2026-12-09 E9636: the note of E9584 gives "tbh at 0x1BC13A" and "tbh at 0x1C22EA". Using the instruction address as the base gave targets off by 0x6E (`0x1BC4D8` instead of `0x1BC46A` for cmd 0x0119). Using base + 4 (`0x1BC13E`, `0x1C22EE`) reproduced the E9584 targets (`0x1BC46A`, `0x1C26AA`). About 4 extra tool calls.
- Idea: one call `tbh_lookup IMAGE INSTR_ADDR INDEX` that adds the 4-byte offset and checks against a known target, and writes the table base into the cp-map shard.

### F-046 `a6700_disasm xrefs --space vaddr` prints ELF addresses for AP while Ghidra and strmap print Ghidra addresses
- Type: bug
- Category: tooling
- Status: done (e13a62294: space header, --print-space ghidra)
- Occurrences:
  - 2026-12-09 E9636: `xrefs appFw.so 0x34bca4c --space vaddr` returned `bl` at `0x03493dec` (ELF). The strmap caller graph shows the same site as `0x3593dec` (Ghidra). Each conversion was done by hand (`+/- 0x100000`), and the first attempt used the Ghidra address for `--space vaddr`, which returned nothing.
- Idea: print both `elf` and `ghidra` columns in `xrefs` for an appFw target; name the space in the output header.
  - 2026-12-09 E9636 (same session, own error): the ADRP+ADD scan found no references for a string because I converted Ghidra `0x418c140` to ELF `0x318c140` (wrong digit; the correct ELF VA is `0x408c140`). About 3 extra calls. Helper `adrp_add_scan.py` takes ELF VAs; `gen_gates.py` converts in code.

### F-047 `a6700_strmap --program appFw.so` is refused as ambiguous; the full label is needed
- Type: improvement
- Category: tooling
- Status: open (minor)
- Occurrences:
  - 2026-12-09 E9636: two strmaps match `appFw.so` (`a6700-appfw-full:/appFw.so` and `legacy:lib/appFw.so`); the first call was refused and repeated with the full label.
- Idea: prefer the `ghidra`/`a6700-appfw-full` strmap when the bare name matches two, or list the labels in the refusal (the refusal already does) and make the doc example use the full label.

### F-048 `ghidra-appfw` call-graph and xref tools are not loaded by ToolSearch; the query returns only `list_open_programs`
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9636: `ToolSearch select:mcp__ghidra-appfw__get_xrefs_to,mcp__ghidra-appfw__get_function_call_graph,...` returned only `mcp__ghidra-appfw__list_open_programs`. A direct call to `mcp__ghidra-appfw__get_function_call_graph` then failed with "No such tool available". The strmap caller walk (`a6700_strmap callers --depth 3`) gave the same answer, so the Ghidra call was not needed.
- Idea: the deferred tool list for the appFw server should match the advertised names; until then, use `a6700_strmap callers` and `a6700_disasm xrefs`.

### F-049 Some entry signatures are not unique in appFw.so, so the 16-byte gate format cannot gate them
- Type: improvement
- Category: tooling
- Status: open (helper written: `notes/e9633/scripts/gen_gates.py`, refuses non-unique signatures)
- Occurrences:
  - 2026-12-09 E9636: 6 of 16 candidate entries (g1 and g2 specs) gave a 16-byte signature with count 2, 6, 950, 2892 or 7999 (zoom update_yuv, face-memory draw, face review end, auto-review trace entry, auto-review display_yc_proc). Those gates were dropped, and the entries are reached only through their callers.
- Idea: `gen_gates` picks the signature from the first unique window within the first 64 bytes, or accepts a `call-site` gate (the `bl` into the function) when the entry is not unique.

### F-050 `a6700_refs build` wrote a v2 cache with the old magic; every later query failed with "bad magic"
- Type: bug
- Category: tooling (bug)
- Status: done (e13a62294: self-healing cache)
- Occurrences:
  - 2026-12-09 E9636: `a6700_refs build` (default engine on Windows, no native binary) produced `artifacts/.cache/a6700_refs/...-v2.idx` whose header is `A6IDX001`, while the reader expects `A6IDX002`. All queries then failed with "not an a6700 refs index (bad magic)", including `--engine python`. Deleting that one v2 file and running `--engine python build` gave `A6IDX002` and working queries.
- Idea: the writer must write the reader's magic; the reader should name the file and the expected magic.

### F-051 `a6700_gate_run --dry-run` prints "hung after 300 s without epoch progress" although nothing was launched
- Type: bug
- Category: tooling (output)
- Status: done (e13a62294)
- Occurrences:
  - 2026-12-09 E9636: the dry run printed the gate counts, the command and the environment, then the line "hung after 300 s without epoch progress; wall limit 3600 s". The run was not started. A reader can take that line for a failure.
  - 2026-12-09 E9637: the dry run of `e9637-a1ms` and of the control printed the same "hung after 300 s" line after "dry run: nothing launched" was already printed. Seen again, 2 more times.
- Idea: the dry run should print "dry run: nothing launched" as the last line and omit the hang rule.

### F-052 `a6700_gate_run --prefix P --name N` gives the run directory `P-P-N`
- Type: bug
- Category: doc
- Status: done (e13a62294)
- Occurrences:
  - 2026-12-09 E9636: `--prefix e9636 --name e9636-g1` gave the dry-run directory `/home/simon/a6700-runs/e9636-e9636-g1`. The doc example (`--name my-run --prefix e9630` gives `e9630-my-run`) implies the prefix is added once. The launch used `--name g1 --prefix e9636` (directory `e9636-g1`).
- Idea: state in section 3.2 that the run directory is `<prefix>-<name>`, and that the name should not repeat the prefix.

### F-053 Gate-set, run and record numbers diverge
- Type: improvement
- Category: briefs/handoff
- Status: done (naming rule in docs/A6700_SESSION_SETUP.md 3.2)
- Occurrences:
  - 2026-12-09 records E9626-E9633: run `e9633-g1` is the E9630 gate set, while record E9633 is the 0x014F route; runs e9630-g6 and e9634..e9636 sit under other notes.

### F-054 A HEAD build cannot load rung e9590: the AP `A6700CpStub` size changed through default-off opt-ins
- Type: improvement
- Category: rung identity (snapshot)
- Status: done (emulators 00051f4: opt-in stub fields moved to option-gated blob a6700-cp-stub-opt; HEAD loads rung e9590, run e9638-f054-load)
- Occurrences:
  - 2026-12-09 E9637: `a6700-snap blob: struct size 76376 in the stream, 76400 here (different QEMU binary); refusing the load` for `a6700-cp-stub` on the AP, with emulators commit `12005d8` (HEAD). The binary waiver (`A6700_REBIND_QEMU`) passed and the identity check passed, so the refusal is at the snapshot layer only. Cause: opt-in ADF/IMG fields added to `sony-a6700.c` after the rung's base (`68477fb`, `34bf542`, `a9b6025`) grew `A6700CpStub` by 24 bytes. Three failed receipts (`e9637-a1ms`, `e9637-a16ms`, `e9637-ctl`) kept.
- Idea: record the saved blob sizes in the rung identity, or pin the base commit of each rung in its manifest. Keep default-off state in its own blob (E9634 does this with `cp-evr-diag`), not in an existing blob.

### F-055 `build_qemu.sh` cannot build an older rung base
- Type: improvement
- Category: build
- Status: done (emulators 00051f4: A6700_NO_INSTALL=1 build_qemu.sh)
- Occurrences:
  - 2026-12-09 E9637: a rung's base (the `mtgst-e9607eq` sources) plus one CP diff needs a tree that `build_qemu.sh` does not build: its `install_machine.sh` copies the checkout's machine sources (HEAD) over the tree. Configure was run by hand from line 39 of the script. Timings from log timestamps [O]: HEAD build about 3 min (16:39 to 16:42, 16 cores); base rebuild about 6 min including configure (16:46 to 16:53).
- Idea: a `--no-install` mode in `build_qemu.sh`, and a documented base-tree recipe.

### F-056 `a6700_gate_run` drops `A6700_REBIND_*` from the caller environment; an added option needs a preset row
- Type: improvement
- Category: tooling
- Status: done (43caab5f6: caller rebind env passthrough, --qbin)
- Occurrences:
  - 2026-12-09 E9637: the rebind for the added CP tokens (`A6700_REBIND_CP_ARGS`) must reach `identity_diff`, but `build_plan` filters every caller `A6700_REBIND_*`, and only preset env survives. A helper added one preset row. `CP_MORE` is not filtered and passes through.
- Idea: `--rebind-cp-args` (or a preset file the caller names) on `a6700_gate_run`.

### F-057 Gate-run text summary omitted the CP table for the diagnostic runs
- Type: improvement
- Category: tooling (output)
- Status: done (43caab5f6: gz logs via log_store)
- Occurrences:
  - 2026-12-09 E9637: the `.gate_run.txt` of `e9637-b1ms` and `e9637-b16ms` ended after the AP table and the summary line; the CP counts were in `cp/pc_gates.log.gz` and `<run>.gate.json`. The control `e9637-bctl`, run in the same batch, printed its CP table.
- Idea: always print the CP table, or print "CP table: see <file>" when it is left out.

### F-058 Background launch in the shell: `&` after an `&&` chain backgrounds the whole chain
- Type: improvement
- Category: process / shell
- Status: open
- Occurrences:
  - 2026-12-09 E9637: `cd && N=... && PY=... && nohup ... &` on one line, then `nohup ... "$N/..."` on the next lines: the first run started and the other two failed at once with `Permission denied` on an empty path. A `wsl ... ninja &` started in a short call was stopped ("interrupted by user", exit 2) when the call returned, and `nohup sh -c` with nested quotes wrote no log. What worked: a launch script file run with `bash`, under `run_in_background` for the whole call. `chmod +x` on a `/mnt/c` file in Git Bash did not give execute permission in WSL (exit 127); `bash script` works.
- Idea: write launch scripts to files, run them with `bash`, and never put `&` after `&&`.

### F-059 Turn sink: locating gate labels and addresses across gate files and notes
- Type: improvement
- Category: turn sink
- Status: done (43caab5f6: --find)
- Occurrences:
  - 2026-12-09 E9637: the AP await addresses (`E9574_AWAIT1_ENTRY`, `E9582_CHILD_AWAIT1`, `E9574_RET_AWAIT1`) and the CP chain addresses (from `e9626_cp_gates.txt`) took about 12 grep calls across `gates/` and the notes.
- Idea: a label table per experiment (label, address, meaning) next to its gate file.

### F-060 Two QEMU source trees in WSL with different core files
- Type: bug
- Category: build
- Status: done (emulators ee2c117: build-tree guard in build_qemu.sh; warns today because the canonical tree predates the E9613 core patches)
- Occurrences:
  - 2026-12-09 F-054 fix: `~/qemu-a6700-build/src/qemu-11.1.4` differs from the rung binary's tree `~/qemu-a6700-build/q11.1.4/qemu-11.1.4` in `accel/tcg/plugin-gen.c` and `tcg-accel-ops-rr.c`; a build from the wrong tree cannot be trusted to match the rung. Cost one rebuild.
- Idea: name the canonical tree in docs/A6700_SESSION_SETUP.md and have build_qemu.sh check the core-file hashes against the rung binary's tree.

### F-061 Gate-run dry-run does not show `CP_MORE`; a shell expansion error set it empty and a diagnostic run silently ran as a control
- Type: bug
- Category: tooling
- Status: done (b4644d6cc: --cp-opt/--ap-opt build CP_MORE/AP_STANDINS and rebind env, env listing flags empty keys, post-launch cmdline check exits 60; verified f061-pos1/f061-neg1)
- Occurrences:
  - 2026-12-09 E9635: `export A6700_REBIND_CP_ARGS="$T" CP_MORE="$A6700_REBIND_CP_ARGS"` expanded the second value before the first assignment, so `CP_MORE` was empty. `a6700_gate_run` launched run `e9635-g3` with no pulse (no DIAGNOSTIC banner in any CP log) and only the notice "accepted for this load" from the rebind identity check. The `--dry-run` env listing does not print `CP_MORE` either, so the mistake was not visible before the run.
  - Idea: print every inherited env key that reaches `a6700_cosim.sh` (including `CP_MORE`, `AP_MORE`) in the dry run, and fail when a caller-set rebind token has no matching banner in the first CP log lines.

### F-062 Gate file overwritten: nothing protects an existing gate file name
- Type: improvement
- Category: process
- Status: done (b4644d6cc: --new-gates refuses overwrite; noclobber rule in setup 3.2)
- Occurrences:
  - 2026-12-09 E9635: `artifacts/a6700-boot/gates/e9635_cp_gates.txt` already existed (an earlier E9635 pass, runs `e9635-g1`/`g2`). A `cat >` for a new gate set overwrote it before the check. The gitignore covers `artifacts/`, so git could not restore it. It was rebuilt from the `gates.effective.txt` saved in run `e9635-g1` (same content, byte identity not proven).
  - Idea: `a6700_gate_run` (or a helper) refuses to write a gate file whose name exists; the gate file copy used by a run is kept under the run directory (it already is, as `gates.effective.txt`).

### F-063 Vtable slot labels in E9631 and E9634 were wrong; `a6700_refs vtable` shows the real slot
- Type: bug
- Category: analysis
- Status: open
- Occurrences:
  - 2026-12-09 E9635: E9634 said the SysV handler `0x1F5910` is vt+0x40 of vtable `0xD047E0`. That vtable is `SystemCmdInit` (vt+0x14 is `0x1F57F8`). `a6700_refs vtable 0xD0480C` shows `SystemCmdSysv` with vt+0x14 = `0x1F5910`. E9631 also called `0x1F5910` the vt+8 handler; vt+8 of that vtable is `0x1F575C`.
  - Action: the corrected slots are recorded in the E9635 notes; the old labels are not re-edited here.

### F-064 Lockstep harness time grew quadratically with run length
- Type: bug
- Category: slow-tool
- Status: done (54a36de67: RESUME counted, not queued; 13100 epochs 122 s -> 70 s, timebase samples byte-identical)
- Occurrences:
  - 2026-12-09 runtime analysis: QmpClient kept one RESUME per cont and rescanned the queue every epoch; 5.6 ms/epoch rose to 23 ms/epoch, a 27100-epoch window took 330-510 s.

### F-065 Co-sim not byte-identical under host load (experimental fold patch; synchronous path under test)
- Type: bug
- Category: runs/rungs
- Status: done (a12f451c0: explicit link delivery barrier; 16/16 parallel stress runs byte-identical, gated and ungated)
- Occurrences:
  - 2026-12-09 P-003A: run p003a-fold3 (uncommitted fold-sample patch) diverged by 4-8 CP instructions from epoch 33430 while a second run started next to it; suspected thin ordering margin for link frames released at a boundary.

### F-066 Concurrent run starts: CP QEMU ENOMEM reading inputs over /mnt/c, run marked hung only after 300 s
- Type: bug
- Category: runs/rungs
- Status: done (a12f451c0: early death -> crashed within ~15 s; ENOMEM = 9p p9_tag_alloc fragmentation on /mnt/c reads, one retry after 10 s recorded as start_attempts)
- Occurrences:
  - 2026-12-09 P-003A: two runs started at the same moment; CP exited after 1 s with "Cannot allocate memory", gate_run waited for its 300 s watchdog.

### F-067 Rolling pair saves are not reachable from `a6700_gate_run`; a wrapper had to append the harness flags
- Type: improvement
- Category: runs/rungs (turn-sink)
- Status: done (a12f451c0: --save-tag/--save-from/--save-every/--save-keep)
- Occurrences:
  - 2026-12-09 P-003 item 2: one ungated run from rung e9590 saved `p003-e35000` to `p003-e60000` with `--pair-save p003 --snapshot-at-epoch 35000 --pair-save-every 5000 --pair-keep 6`. `a6700_gate_run` builds the cosim argv itself (`--load-pair`, `--stop-at-epoch` only), so the run went through its `build_plan` and `run_plan` in a short wrapper (`artifacts/a6700-boot/analysis/notes/p003-rungs/launch_rolling.py`). `--pair-keep` defaults to 2 and silently drops older rungs, so the save flags must be passed together.
  - Idea: `a6700_gate_run --save-every N --save-tag TAG --save-from EPOCH --save-keep K`, printing the rung names written at the end.

### F-068 Rung identity digest changes with the saving checkout and with default-on options, so `select_rung` cannot pick the new rungs
- Type: bug
- Category: runs/rungs
- Status: open (inferred from the manifests; a run from the main checkout not yet tested)
- Occurrences:
  - 2026-12-09: `identity_sha256` of e9590 is `5e569190...`; of the six p003 rungs `6673af85...`. Two causes in the manifest diff: the CP file paths of e9590 sit under `C:\Users\rahns\Dev\bionz-x-research\...`, those of p003 under the snapshot tree; and the AP `ap_args` of e9590 carry the explicit legacy option list (`cp-link-bell=on,...`), while p003 records the rebuilt binary's defaults. Loads still work through the recorded rebind (verified with preset e9590), but `select_rung` compares the digest only, so a run from another checkout reports "other identity" for every rung.
  - Idea: digest over repo-relative paths and file hashes; normalize default-on options in the identity; then `gate_run --rung auto --epoch E` can call `select_rung`.

### F-069 Edits in the shared checkout broke the gate tool during a rung run; the run used a `git archive HEAD` tree
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 17:40: `tools/research/a6700_gate_run.py`, `a6700_link_harness.py` and `a6700_cosim.sh` had uncommitted edits by another implementer (P-003 items 1 and 4). `build_plan` called an undefined `add_control` (NameError on `--dry-run`). The rung run and verification used `git archive HEAD` extracted to `/home/simon/a6700-work/p003/tree` with `artifacts/` symlinked; the uncommitted fold-sample change (default on in the working tree) would otherwise have run.
  - Idea: a run or verification pins a git revision (`--tree <rev>`), so in-flight edits in the checkout cannot change it.

### F-070 Harness verdict `error` hides the QEMU load failure behind it (same class as F-066)
- Type: improvement
- Category: runs/rungs
- Status: done (a12f451c0: qemu_cause in the verdict reason)
- Occurrences:
  - 2026-12-09: in a batch of six parallel verification loads, five reached and the sixth plus the e9590 reference ended with `harness verdict: error (unexpected harness error ... ConnectionResetError)`. The cause is in `ap/run.out`: `rom: ... av-cam.bin: Cannot allocate memory` (15 GB host, other runs active). The harness receipt shows only the QMP traceback. Both passed when rerun one after the other.
  - Idea: on a QMP reset the harness appends the last error line of the QEMU runner output to the verdict reason; batch runners cap concurrency by free RAM.

### F-071 Store GC dry run would delete the new rungs (not in PINNED; newest-per-family keep)
- Type: improvement
- Category: runs/rungs (storage)
- Status: done (coordinator pinned p003-e35000..e60000 in the store PINNED file, 2026-12-09)
- Occurrences:
  - 2026-12-09: `a6700_store_gc --pair-root ~/a6700-store/cosim` (dry run, nothing applied) keeps e9590 as PINNED and "would delete" `p003-e35000`..`p003-e55000` (67.5 GB); `p003-e60000` survives only as the newest of family `p003`. PINNED was left unchanged, as the brief asked.
  - Idea: a family pin in `PINNED` (for example `p003-e*`), or a rung-family option, plus a note in the runs doc that a rung family is pinned when it is created.

### F-072 Gate-run per-hit logs stop at `max=` while the summary counts every hit
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9635: the gate file set `max=50000` on each label. The run summary reported 54,198 hits for `E9635_OUTV`, but the per-hit REGS lines stop at 50,000. The first reading of the flag predicate (logged only) could not show whether it stayed nonzero after the cap. A rerun with `max=200000` (`e9635-g6`) gave the full set.
  - Idea: the summary prints "logged N of M hits" per label, and warns when the cap truncated the per-hit lines.

### F-073 Gate-run launched from a WSL shell without a wait exits silently; the run directory and log were never created
- Type: bug
- Category: tooling
- Status: done (a12f451c0: --detach)
- Occurrences:
  - 2026-12-09 E9635: `wsl -d Debian -e bash -lc '... nohup a6700_gate_run ... > log 2>&1 & echo launched'` printed "launched", but no log file and no run directory were created. The monitor armed on the expected verdict expired with no event. The same command with `sleep 30` after the `&` started the run and printed the option check.
  - Idea: `a6700_gate_run` (or the launcher) writes its first line to the log and creates the run directory before it detaches, and reports the child pid to the caller; the caller waits for that line before returning.

### F-074 Gated co-sim runs not repeatable under parallel host load (CP diverges at epochs 38046/44351, unmodified binary too)
- Type: bug
- Category: runs/rungs
- Status: done (a12f451c0: same root cause as F-065; gated runs 8/8 identical with the delivery barrier)
- Occurrences:
  - 2026-12-09 P-003B: gm1-gm4 parallel, 2/4 diverged; barrier on 4/6 diverged; AP always identical.

### F-075 Pair identity rejects --loop-watch, so profiling from a rung needs a shim
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 P-003B: scripts/p003b_observer shim.

### F-076 Emulators HEAD cannot serve as an A/B base (extra changes over the e9607eq tree); implementer built from a copy
- Type: improvement
- Category: build
- Status: open
- Occurrences:
  - 2026-12-09 P-003B: binary p003b-9e8f0a43 from mtgst-e9607eq plus change.

### F-077 `wsl -e ... &` launches die when the call returns; needs setsid nohup
- Type: bug
- Category: tooling
- Status: done (a12f451c0: --detach starts its own session)
- Occurrences:
  - 2026-12-09 P-003B.

### F-078 Windows Python text-mode writes changed line endings of shared machine sources
- Type: bug
- Category: tooling
- Status: done (emulators 26116de: .gitattributes eol=lf)
- Occurrences:
  - 2026-12-09 P-003B.

### F-079 Concurrent implementers with uncommitted edits in shared harness and .c files; staging own hunks needed update-index
- Type: improvement
- Category: process
- Status: open
- Occurrences:
  - 2026-12-09 P-003B and P-003 rungs (see F-069).

### F-080 Brief paths for E9634/E9635 notes did not match disk: the E9635 note is at `notes/e9635/` (repository root, untracked), not under `artifacts/a6700-boot/analysis/notes/`
- Type: misleading doc
- Category: process
- Status: done (coordinator moved notes/e9635 to artifacts/a6700-boot/analysis/notes/e9635 and fixed the record path, 0f4e36c5b)
- Occurrences:
  - 2026-12-09 E9634/E9635 documentation brief.

### F-081 Notes folder of E9634 holds E9637-prefixed gate receipts; run names do not match the record number
- Type: improvement
- Category: tooling
- Status: open (the record explains the e9637 prefix; a note-folder index would avoid the lookup)
- Occurrences:
  - 2026-12-09 E9634/E9635 documentation brief.

### F-082 `a6700_summaries --write` renders the AGENTS checkpoint by plain template join: a frontier title without a final period runs into the next sentence
- Type: bug
- Category: tooling
- Status: open (fixed in this change by a period on the F29 title; the template should end the title sentence itself or validate the title)
- Occurrences:
  - 2026-12-09 E9634/E9635 documentation brief (AGENTS line read "...AWAIT<1> F26 needs go-ahead").

### F-083 Bare `python3` in Git Bash resolves to the Microsoft Store alias on this host; the venv interpreter must be used
- Type: improvement
- Category: tooling
- Status: open (docs say `.\venv\Scripts\python.exe`; a Bash snippet with `python3` fails with exit 49)
- Occurrences:
  - 2026-12-09 E9634/E9635 documentation brief.

### F-084 Concurrent implementers on the same machine sources: a commit built from an older tree dropped two tbbarrier calls (fixed 27346d2); new header missing from install_machine.sh
- Type: bug
- Category: build
- Status: done (27346d2; 03e91ef copies a6700-tbbarrier.h)
- Occurrences:
  - 2026-12-09 P-004 package B.

### F-085 Canonical WSL base tree predates the E9613 core patches (plugin-gen.c, tcg-accel-ops-rr.c); build-tree guard warns on every HEAD build
- Type: bug
- Category: build
- Status: open (refresh the canonical tree from the E9613 patch set; owner check)
- Occurrences:
  - 2026-12-09 P-004 package B.

### F-086 LTO and batched-flush speedups not measurable with 4-6 other QEMU runs on the host; needs one interleaved quiet-host A/B
- Type: improvement
- Category: perf
- Status: open
- Occurrences:
  - 2026-12-09 P-004 package B: normal 98.5/71.0/83.9 s vs LTO 62.8/107.7/100.5 s, identical output.

### F-087 a6700_gate_run requires --preset; layout-identity (no rebind env) runs had to use a6700_cosim.sh directly; layout_rebind only in stderr
- Type: improvement
- Category: tooling
- Status: in progress (routed to the barrier implementer)
- Occurrences:
  - 2026-12-09 P-004 package B.

### F-088 Gate file header names appFw.so for a label whose signature is in libosal_uipc.so; the module behind an AP gate hit had to be found by a rootfs search
- Type: bug
- Category: gates
- Status: open
- Occurrences:
  - 2026-12-09 E9636: `artifacts/a6700-boot/gates/e9616_ap_gates.txt` is headed "appFw.so (SHA e65fd595...)", but `OSAL_SND_SYNC_6458 rel 6458` is `__osal_snd_sync_msg` in `libosal_uipc.so` at `+0x6458`; that is the only rootfs file with the 16-byte signature. The gate still matched (`sig_miss=0`) because the hit module was the OSAL library. The appFw.so bytes at `+0x6458` are a string, which is why the first decode attempts failed.
- Idea: name the module on each `rel` gate (`mod=libosal_uipc.so`) and check its signature in that module at gate load; `--find` could print the module for an address.

### F-089 `--new-gates` refused a name another agent had already used for a different question; one E-id served two tasks
- Type: improvement
- Category: process
- Status: done (section 3.2 naming rule: coordinator allocates the E-id from all four places; implementer runs use their own prefixes)
- Occurrences:
  - 2026-12-09 E9636: `artifacts/a6700-boot/gates/e9636_cp_gates.txt` and `e9636_cp_g2_gates.txt` (16:23 and 16:24) were written by another agent for the UpdYuv / 0x014F question. This session's sets are `e9636_dp_*` and the run is `e9636-dp1`; no run directory collided. The refusal was clear, but the id is shared and the two records cannot be told apart by name alone.
- Idea: `--new-gates` lists the existing files with the same E-id before refusing, and the coordinator checks the E-id at task start (section 5 naming rule).

### F-090 The `e9590` preset names `mtgst-e9607eq`, but the E9635 g6 runs used `e9634-12005d8-on-e9607eq` through QBIN; a run without `--qbin` silently uses the other binary
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9636: `--list-presets` describes `e9590` as the `mtgst-e9607eq-fed95516` binary "(the launch_g3/g5/g6 set)". The g6 env file sets `QBIN=/home/simon/qemu-a6700-build/bins/e9634-12005d8-on-e9607eq/qemu-system-aarch64`. The mismatch was visible only by comparing `e9635-g6.env` with the dry-run. This session passed `--qbin` explicitly to match g6.
- Idea: show the binary in the preset row and warn when it differs from the `QBIN` of the run the record cites (for example `--like e9635-g6` to copy its binary and options).

### F-091 `a6700_gate_run --wait` outlived the shell's default 120 s timeout; the wait moved to the background and `sleep` in a chained command was blocked
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9636: `a6700_gate_run --wait e9636-dp1 --timeout 540` in Bash ran past 120 s and was backgrounded. A chained `sleep 45` was refused. Waiting then needed a Monitor loop on `<run>.gate.json`.
- Idea: section 3.2 should give the Bash `timeout` next to the `--wait` example, and `--wait` should print a progress line each minute so an agent sees it is alive.

### F-092 AP `pc_gates.log` hit lines carry no module name or base, so return addresses (`x30`) cannot be assigned to a file
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9636: the 56 `OSAL_SND_SYNC_6458` hits return to `x30=0x7FAAD22AE4`. The log gives the base of the callee's module (`pc - offset`) but nothing for the caller's module, and the caller's module was not identified. The address is outside `libosal_uipc.so`.
- Idea: the AP plugin logs the module path and base for both `pc` and `x30` at each hit, or the gate tool maps them through the run's module list.

### F-093 Ad-hoc helpers for E9636: vtable-slot decoder and per-label hit tabulator (ad-hoc-tool)
- Type: improvement
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-09 E9636: `notes/e9636/scripts/vt_slots.py` (reads vtable slot pointers from `cpapp-b.bin` and disassembles each target through `a6700_disasm`) and `notes/e9636/scripts/osal_hits.py` (tabulates `HIT`/`REGS` pairs of one label in a `pc_gates.log` with caller offsets). Both are candidates for shared tools: `a6700_refs slot <vtable> <offset>` and `a6700_gate_run --hits LABEL`.

## Proposals

### P-001 One command for a gated run from a rung (F-011, F-004, F-002, F-005)
- Status: done (5acc74d8d); verified: e9630-p001-verify reproduces the e9630-g6 gate counts
- Change: a research tool `python -m tools.research.a6700_gate_run` (research repo, WSL side)
  that wraps `tools/research/a6700_cosim.sh --load-pair`:
  1. validates the gate files before launch (register count per line, address syntax, known
     labels) and fails with a readable message instead of the runner's opaque rc 2 (F-004);
  2. takes rung, binary/rebind preset, gate files, stop epoch and run name as arguments, so no
     launcher copy per run;
  3. waits itself and classifies the run as reached, refused (with the identity diff), crashed
     or hung (no epoch progress for N wall seconds) (F-002);
  4. prints one compact table: per gate label hit count, first and last epoch, and the last
     dereferenced values; plus a warning for labels with zero hits whose gate sits on a loop
     head or a function that did run (F-005);
  5. writes the same summary as JSON next to the run for later notes.
- Verification: hermetic unit tests for gate validation, run classification and the summary
  parser on constructed logs; one real run from rung e9590 that reproduces the E9627 g6 counts.
- Expected saving: about 8-12 agent turns per gated run down to 1-2.

### P-002 One-call static caller/entry query (native index) for CP and appFw (F-006, F-012, F-013; also F-008, F-015, F-016)
- Status: done (c6c5ad30f, a6700_refs + tools/native/a6700-index); index build 0.12-0.2 s native, queries ~0.13 s incl. interpreter start, vs 0.7-7.5 s per old ad-hoc scan
- Change: extend `tools.research.a6700_disasm` (or a new `a6700_callers`) with a single
  command that, for an address in cpapp-b.bin or appFw.so:
  1. snaps the address to the containing function entry and warns when it is mid-instruction
     (F-008);
  2. lists direct callers, tail-call (`b.w`) sources, and data words holding the Thumb/ARM
     pointer, then groups those data words into vtable candidates with slot index and nearby
     RTTI typeinfo names (F-006, F-015);
  3. walks N levels up the same way and prints one compact tree;
  4. offers `--vcall-offset 0x64 --class <vtable>` to narrow virtual-call sites by the
     object-load pattern instead of raw `ldr [rX,#off]` hits (F-016);
  5. works offline from the image (no Ghidra start-up, F-012), with optional Ghidra MCP
     cross-check.
- Verification: hermetic tests on a constructed Thumb blob; reproduce the E9627/E9628 chain
  (`0xB818B2` <- `0x6CC5F8` <- `0x6BB1FC` <- three vtable methods with their RTTI names) in one call.
- Expected saving: about 8-10 turns per caller-chain question down to 1.

### P-003 Faster answers per question (runtime analysis 2026-12-09, notes/perf/runtime_analysis.md)
- Status: approved by the owner 2026-12-09; item 1 done (13125705c), item 4 not committed (no gain on a quiet host, one non-identical run), items 2/3 in progress
- 1. Early stop: `a6700_gate_run --until-hit <labels>` stops once the gates of interest and a
  positive control have hit (the run is a prefix of the same run, no fidelity impact). Small to
  medium effort; e.g. 38 s instead of 145 s when the answer is in by epoch 40000.
- 2. Denser rolling rungs (e.g. every 5000 epochs, about 11 GiB each): owner decides the storage
  budget.
- 3. Parallel width: 6-8 independent pairs fit the host (one pair = 1.65 cores, 0.7 GiB); this is
  already allowed by the no-resource-tuning rule, only the default width is the owner's call.
- 4. Fold the boundary sample into the cont round trip (estimated 10-20 %, medium effort).
- 5. Batched flush in pc_gate_trace instead of per-hit fflush (+11 % gated overhead today).

### P-004 Architecture review (notes/perf/architecture_review.md)
- Status: proposed; owner decisions marked in the review
- Typed run spec instead of env vars through a6700_cosim.sh, rebind recorded once in the rung
  manifest; a6700_refs as the single static-query entry point (fold in cp_image_index, F-030);
  add TBH resolver, rung RAM reader, evidence digest; generate FINDINGS/AGENTS checkpoint from
  records and the map; tag doc/source-text pin tests out of the default loop; group the ~115
  machine options into verified models, stand-ins and diagnostics.
