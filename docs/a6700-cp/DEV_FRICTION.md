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

**New tools are Rust by default (owner 2026-12-09).** Any new tool with a hot path (image scans,
index queries, gate-log or trace parsing, run-data mining) is written as a Rust component under
`tools/native/` with a thin Python CLI and a pure-Python fallback. Plain Python is only for
orchestration, QMP/harness code and small glue where the run time is negligible.

## How to add an entry

- Before adding a new entry, check whether an existing entry already covers it. If one does,
  add your occurrence under it (date, E-id, one line) instead of creating a duplicate.
- Keep each occurrence to one or two lines: what happened, and roughly what it cost
  (wall time, a refused run, a wrong lead).
- English only. No machine-local absolute paths, user names, or proprietary data.
- Agents append entries only. They do not edit or close other entries.
- The log tracks only current entries. Once an entry (or proposal) is implemented, the
  coordinator deletes it in the same commit that records the fix; the commit message names the
  entry ids, so `git log -S "F-NNN" -- docs/a6700-cp/DEV_FRICTION.md` finds its history.
- Numbering: ids are never reused. Take the number in the `Next free id` line below, write the
  entry, and increase that line by one in the same edit; re-check just before writing.

Next free id: F-124

Entry format:

```
### F-NNN <short title>
- Type: bug | improvement
- Category: tooling | turn-sink | ad-hoc-tool | slow-tool | runs/rungs | Ghidra | docs/map | briefs/handoff | build | other
- Status: open | in progress | partly done; open: <rest> | proposed (P-NNN)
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
  with hermetic tests, commits in the right repository, and the entry is deleted
  (the commit names it). Changes that would weaken a fidelity guard, touch firmware inputs, or need
  camera access are never auto-implemented; they stay proposals for the owner.
- A single occurrence that cost more than about an hour or a whole run counts as a proposal
  immediately.

## Entries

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
  - 2026-12-09 E9640: `WARN cp: 1 of 8 label(s) never hit` for `E9640_RXALLOC` (CP 0x55F702, the `bl 0x559190` allocation before the pull) while `E9640_PULL` (0x55F77A, same receive function) hit 41 times. The address is an instruction start, but it is not on the path that pulls these requests, or its branch is not taken. Not re-run. Also `WARN ap: 1 of 5 never hit` for `E9640_TRANSPORT`, which is a real zero (the branch to it is skipped for bit-15-clear qids, decoded).
  - 2026-12-09 E9632: `a6700_gate_run` printed `WARN cp: 8 of 8 label(s) never hit` for the first run (g1). Every gate address was checked as an instruction start before the run (BL-target entries and prologues by linear decode, function entries by Ghidra). The zeros were then validated with three positive controls in g2 (hits 1627, 1628, 813), so the warning did not hide a dead gate. Cost: one extra run of about 6 minutes.
  - 2026-12-09 E9628: a gate at the channel loop of the unit-2 dispatch ISR (0x7958EC) recorded
    channels 0 to 2 only, because the loop exits once the status word is clear. Channel 6, the
    point of the question, was never read. Cost: one run (about 6 min) and a second gate set.
- Idea: a brief or gate-writing note that states the loop exit condition, and gates that read
  each record at a fixed offset from the base on the first iteration.

### F-012 Ghidra cross-check needs five to eight tool turns before the first result
- Type: improvement
- Category: turn-sink
- Status: partly done; open: Ghidra start-up and writer/arg-setter search remain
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

### F-017 Ghidra listings over the reply limit land in a one-line JSON file
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9629: `disassemble_function` on appFw `run_i` returned 3085 instructions, over the reply limit; the reply was saved to a file as one JSON line. Counting its call instructions with a regex blew the time limit. Reading it with `json` in a short script took 2 calls.
- Idea: a `max_lines` or `calls_only` option on `disassemble_function`, or a plain text dump of the listing beside the JSON.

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

### F-034 Full suite output has stray stderr lines that look like failures
- Type: improvement
- Category: tooling
- Status: partly done (6c09fd692; 92d1e1b9a doc pins behind PRISM_DOC_TESTS=1)
- Occurrences:
  - 2026-12-09 F-031 fix: the 4-minute suite prints the a6700_disasm empty-fixture message and temp-dir run logs; agents cannot scan the output for real failures.
- Idea: silence or capture stderr in those tests.

### F-037 `vcalls` with a generic slot offset cannot narrow the invoker of a vtable method
- Type: improvement
- Category: tooling
- Status: partly done (c9953514b: grouping, object-source, --in-function/--obj/--narrow; static narrowing limited)
- Occurrences:
  - 2026-12-09 E9632: `vcalls --offset 0x14 --class DevCmdUpdateYuvPin` returned 483 sites (the offset is shared by many classes; no object type is known). `--local` returned 0 because the invoker is outside the functions that materialize the vtable. `vcalls --offset 0x2C` returned 704 sites. Neither gave a usable candidate list; the trigger had to be read from the gate instead.
  - 2026-12-09 E9641: `vcalls --offset 0x78` returned 132 sites with the object source but no tag argument (the tag is `movs r1,#imm` before the `blx`). The tag per site had to be extracted with an ad-hoc capstone helper in the session scratchpad (about 60 of 132 sites have a computed r1). About 4 turns, and the helper is not in the repository.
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

### F-058 Background launch in the shell: `&` after an `&&` chain backgrounds the whole chain
- Type: improvement
- Category: process / shell
- Status: open
- Occurrences:
  - 2026-12-09 E9637: `cd && N=... && PY=... && nohup ... &` on one line, then `nohup ... "$N/..."` on the next lines: the first run started and the other two failed at once with `Permission denied` on an empty path. A `wsl ... ninja &` started in a short call was stopped ("interrupted by user", exit 2) when the call returned, and `nohup sh -c` with nested quotes wrote no log. What worked: a launch script file run with `bash`, under `run_in_background` for the whole call. `chmod +x` on a `/mnt/c` file in Git Bash did not give execute permission in WSL (exit 127); `bash script` works.
- Idea: write launch scripts to files, run them with `bash`, and never put `&` after `&&`.

### F-063 Vtable slot labels in E9631 and E9634 were wrong; `a6700_refs vtable` shows the real slot
- Type: bug
- Category: analysis
- Status: open
- Occurrences:
  - 2026-12-09 E9635: E9634 said the SysV handler `0x1F5910` is vt+0x40 of vtable `0xD047E0`. That vtable is `SystemCmdInit` (vt+0x14 is `0x1F57F8`). `a6700_refs vtable 0xD0480C` shows `SystemCmdSysv` with vt+0x14 = `0x1F5910`. E9631 also called `0x1F5910` the vt+8 handler; vt+8 of that vtable is `0x1F575C`.
  - Action: the corrected slots are recorded in the E9635 notes; the old labels are not re-edited here.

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

### F-072 Gate-run per-hit logs stop at `max=` while the summary counts every hit
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9635: the gate file set `max=50000` on each label. The run summary reported 54,198 hits for `E9635_OUTV`, but the per-hit REGS lines stop at 50,000. The first reading of the flag predicate (logged only) could not show whether it stayed nonzero after the cap. A rerun with `max=200000` (`e9635-g6`) gave the full set.
  - Idea: the summary prints "logged N of M hits" per label, and warns when the cap truncated the per-hit lines.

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

### F-079 Concurrent implementers with uncommitted edits in shared harness and .c files; staging own hunks needed update-index
- Type: improvement
- Category: process
- Status: open
- Occurrences:
  - 2026-12-09 P-003B and P-003 rungs (see F-069).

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
- Status: partly done (local header fix; open: optional `mod=` key on rel gates, checked by gate_run against the rootfs; plugin side same VMA lookup as F-092)
- Occurrences:
  - 2026-12-09 E9636: `artifacts/a6700-boot/gates/e9616_ap_gates.txt` is headed "appFw.so (SHA e65fd595...)", but `OSAL_SND_SYNC_6458 rel 6458` is `__osal_snd_sync_msg` in `libosal_uipc.so` at `+0x6458`; that is the only rootfs file with the 16-byte signature. The gate still matched (`sig_miss=0`) because the hit module was the OSAL library. The appFw.so bytes at `+0x6458` are a string, which is why the first decode attempts failed.
- Idea: name the module on each `rel` gate (`mod=libosal_uipc.so`) and check its signature in that module at gate load; `--find` could print the module for an address.

### F-092 AP `pc_gates.log` hit lines carry no module name or base, so return addresses (`x30`) cannot be assigned to a file
- Type: improvement
- Category: tooling
- Status: partly done (09fc57e67 a6700_gate_hits maps pc; x30 unmapped: AP runs record no module list; needs plugin VMA logging, and the AP rung pins the plugin build)
- Occurrences:
  - 2026-12-09 E9636: the 56 `OSAL_SND_SYNC_6458` hits return to `x30=0x7FAAD22AE4`. The log gives the base of the callee's module (`pc - offset`) but nothing for the caller's module, and the caller's module was not identified. The address is outside `libosal_uipc.so`.
- Idea: the AP plugin logs the module path and base for both `pc` and `x30` at each hit, or the gate tool maps them through the run's module list.

### F-116 Gate summary reports a refused run as clean (launcher_rc 0, no refusal, "13 of 13 never hit")
- Type: bug
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 E9639 (`e9639-g1`): `--machine-barrier` with the e9634 binary was refused at pair resume (harness verdict `error (exit 2)`, epoch 32900). The run's `gate.json` still says `launcher_rc: 0`, `refusal: []` and warns "13 of 13 label(s) never hit", which reads as a clean run with no hits. The verdict is only in the console and `harness.json`. Cost: one run, and a wrong "not reached" reading until the harness receipt was opened.
- Idea: copy the harness verdict and exit code into `gate.json` and exit nonzero from `a6700_gate_run`; have `--machine-barrier` check the binary's barrier properties before launch (the dry run did not catch it, E9639).

### F-118 Headless Ghidra server: no open program, no `get_xrefs_to`, and `open_program` opens read-write
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9642: the brief named "ghidra or ghidra-appfw"; the module `osal_uipc.ko` was not open on the headless server (no open program), so it had to be opened (`open_program` reported `read_only: false`), and that server's tool list has no `get_xrefs_to`, so callers came from `get_functions fields=callers`. Cost: about 6 turns and one unsafe-looking open.
- Idea: `ghidra_mcp status --all` names which server holds each module and whether it is open; `open_program` on a shared server defaults to read-only.

### F-119 Disassembly export is partial and offset from Ghidra; jump-table targets have no Ghidra function
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9642: `appfw-work/gates17/dis/kmod/osal_uipc.ko.txt` has no lines around 0x0FD0 to 0x0FFF and its function headers sit 0x28 above Ghidra's `.text` addresses. The ioctl jump table at 0x1075F8 points at 0x100FF8, 0x1013E8, 0x100C98 and 0x1007A0, where Ghidra has no function. Cost: the receive route for table index 7 stays undetermined.
- Idea: export the full listing per module with its `.text` offset stated, and create functions at jump-table targets during import.

### F-120 Grep tool does not find the import name in a binary that a file-scoped search does find; whole-tree scans pass the 120 s foreground limit
- Type: improvement
- Category: turn-sink
- Status: open
- Occurrences:
  - 2026-12-09 E9642: a directory-scoped Grep over `usr_full/` returned "No files found" for `u_osal_reg_sync_msg_queue_cb`, while the same pattern on `lib/libosal_uipc.so` alone matched; a `grep -a` loop found the importers. The literal scan over 50,549 files ran into the 120 s limit and went to the background. Cost: about 4 turns and a background wait.
- Idea: `a6700_refs` (or a small `binsearch` subcommand) that indexes import names and byte patterns of the module tree once, and reports importers per symbol.

### F-121 A 32-bit qid literal is not a complete receiver search; split movz/movk immediates and table-built qids are missed
- Type: improvement
- Category: workflow
- Status: open
- Occurrences:
  - 2026-12-09 E9642: a literal scan for 0x003E014D over `usr_full/` found 0 files, so the AP-local receiver could not be located statically. The brief could not say whether the qid is built from halves (0x014D, 0x003E) or a dynamic id. Cost: one scan and an open [U] row.
- Idea: a brief for an AP receiver question names the registration request codes (0x80000008 and its sub-flag) and the object key, and asks the call-site search for both halves of the qid.

## Proposals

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

### F-112 Brief named a build script that does not exist (`lnk-5b5f827/build.sh`)
- Type: improvement
- Category: briefs/handoff
- Status: open
- Occurrences:
  - 2026-12-09 Rec 4 implementer: the private build dir holds only `build.log`, `plugins/`, `src/`, `tree/`; the plugin compile line had to be read out of `build_qemu.sh`; cost about 3 turns
- Idea: `emulators/qemu-a6700/build_plugin.sh TREE NAME OUT` (added with Rec 4) builds one plugin without QEMU; briefs should cite it.

### F-113 Bins under `bins/` do not record the QEMU source tree they came from
- Type: improvement
- Category: build
- Status: open
- Occurrences:
  - 2026-12-09 Rec 4 implementer: building a plugin for the `e9590-head` binary needs the matching plugin API tree, but `bins/mb-03e91ef-*` does not name it; `A6700_QEMU_TREE` must be set by hand
- Idea: `install` step writes `<bin dir>/tree.txt` (tree path and `qemu-plugin.h` SHA-256); `a6700_probe_poke.find_tree` reads it.

### F-114 E9636..E9641 exist only as untracked notes, so the ledger cannot cite a record
- Type: improvement
- Category: records
- Status: open
- Occurrences:
  - 2026-12-09 Rec 3 implementer: the frontier facts the ledger seeds from (fb, readiness, owner, P1..P3) are in `notes/e9636..e9641` only; ledger entries cite `note:E####` (warning in `annotations check`) until full records land
- Idea: write the E9636..E9641 records, then replace `note:` citations (the checker says when a record exists).

### F-115 Research note named the AP send `__osal_snd_sync_msg` at libosal_uipc +0x6458; the dynsym says `osal_snd_sync_msg`
- Type: bug
- Category: records
- Status: open
- Occurrences:
  - 2026-12-09 Rec 3 implementer: `.dynsym` of `rootfs15/lib/libosal_uipc.so` gives `osal_snd_sync_msg` = 0x6458 and `__osal_snd_sync_msg` = 0x61E8; E9636 section 0 item 7 and E9639 use the wrong name for the gate `OSAL_SND_SYNC_6458`
- Idea: correct the name when E9636 is written as a record; an AP ledger (`ap.toml`) entry once the AP side has one.

### F-117 CP waits: OSAL queue senders have no constant id, and WSL tool runs need the WSL venv
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 Rec 2 implementer: `a6700_cp_waits` names the OSAL queue of 124 of 144 sleeping CP tasks at rung e9590, but none of the 1222 `osal_snd_msg`/`osal_snd_sync_direct` call sites passes a constant queue id, so "who signals this queue" stays empty statically; system `python3` on WSL had no capstone (the repo venv on WSL has it); cost about 3 turns
- Idea: join the a6700_trace send log (queue id at the `osal_snd_msg` entry) into `--run`; document the WSL venv in host setup.

### F-122 angr 10 API drift breaks code written from older angr examples
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 Gap 8 implementer: with `angr==10.0.8` (Python 3.14) `import claripy` fails (it is `angr.claripy`), AST objects have no `leaf_asts()`, and `state.inspect.<var>` is deprecated for `state.inspect.attrs.<var>`; `a6700_symreach` carries shims (`_claripy`, `_attrs`); cost about 3 turns
- Idea: keep the angr pin in `requirements-tools.txt`; upgrade only together with the symreach fixture tests.

### F-123 Symbolic runs need concrete message objects the rung does not name
- Type: improvement
- Category: turn-sink
- Status: open
- Occurrences:
  - 2026-12-09 Gap 8 validation: for 0x1F8884 the message argument r1 is not known at a rung, so it was made symbolic and the `MsgAccessor vt+8` call was replaced with `--skip-call 0x1F889A=0x1234E18` (E from the E9636 gate samples); symbolic-pointer loads then error 5 states and add `reg_r0 + 4 == 4` artefacts; cost about 2 turns
- Steps (turn-sink only): look up a live argument value in a gate log, pass it as `--reg` or `--skip-call`, about 2 turns each time
- Tool sketch (turn-sink only): `a6700_symreach --args-from RUN LABEL` -> take r0..r3 of the first hit of a gate label as `--reg` values
