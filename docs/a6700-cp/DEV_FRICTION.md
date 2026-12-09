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

**New tools are Rust first (owner 2026-12-09).** Every new tool, and every rewrite of a slow tool, is a Rust component under `tools/native/`, with a thin Python CLI and a pure-Python fallback. Python is the alternative only where Rust does not fit: orchestration or QMP glue, Python-only libraries such as angr, Ghidra scripting, or small extensions of existing CLIs. The full rule is in `tools/AGENTS.md`.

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

Next free id: F-148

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

### F-068 Rung identity digest changes with the saving checkout and with default-on options, so `select_rung` cannot pick the new rungs
- Type: bug
- Category: runs/rungs
- Status: open (major: identity digest over repo-relative paths and normalized default-on options changes rung identity semantics, so per the promotion rule it needs a proposal; 1 occurrence; loads work today through the recorded rebind)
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

### F-083 Bare `python3` in Git Bash resolves to the Microsoft Store alias on this host; the venv interpreter must be used
- Type: improvement
- Category: tooling
- Status: open (docs say `.\venv\Scripts\python.exe`; a Bash snippet with `python3` fails with exit 49)
- Occurrences:
  - 2026-12-09 E9634/E9635 documentation brief.

### F-085 Canonical WSL base tree predates the E9613 core patches (plugin-gen.c, tcg-accel-ops-rr.c); build-tree guard warns on every HEAD build
- Type: bug
- Category: build
- Status: in progress (owner approved 2026-12-09: refresh the canonical WSL base tree to the E9613 patch set, build, save and pin a new rung from a deterministic boot; old rungs stay pinned with their old binaries). Scheduled after the closure round, on a quiet host.
- Occurrences:
  - 2026-12-09 P-004 package B.

### F-086 LTO and batched-flush speedups not measurable with 4-6 other QEMU runs on the host; needs one interleaved quiet-host A/B
- Type: improvement
- Category: perf
- Status: in progress (owner approved 2026-12-09: one interleaved A/B pair on a quiet host, as a single exception to the no-verification-run rule; document the result, then close)
- Occurrences:
  - 2026-12-09 P-004 package B: normal 98.5/71.0/83.9 s vs LTO 62.8/107.7/100.5 s, identical output.

### F-087 a6700_gate_run requires --preset; layout-identity (no rebind env) runs had to use a6700_cosim.sh directly; layout_rebind only in stderr
- Type: improvement
- Category: tooling
- Status: in progress (routed to the barrier implementer)
- Occurrences:
  - 2026-12-09 P-004 package B.

### F-128 Trace queries one address at a time; no value search and no raw instruction-record dump
- Type: improvement
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-09 E9643: `who-wrote` takes one target, so a loop script (`ww.sh`) wrote 20+ calls; finding "who stored value 0x36 anywhere" needed `lastw_find.py` over the lastw table; reading register values at given PCs from the instruction trace needed `insn_dump.py`. All three under notes/e9643/scripts/. Cost about 5 turns.
- Idea: `a6700_trace who-wrote ADDR...` (several targets, ranges), `a6700_trace lastw --value V [--pc LO..HI]`, `a6700_trace insn --pc PC [--limit N]`.

### F-129 No static scan for movw/movt or AArch64 constants of a RAM address, and no .ko relocation-aware disassembly
- Type: improvement
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-09 E9643: `a6700_refs who` found no reference to the singleton 0x19DA1B8 (built with movw/movt); ad-hoc `movwt_scan.py` (Thumb), `a64_const_scan.py` (movz/movk), and for backup.ko / osal_uipc.ko `ko_dis.py` (disassembly with resolved relocations) and `ko_reltable.py` (function-pointer tables from relocations). `a6700_disasm` also needs `--base 0x108000 --arch thumb --space ghidra` for cpapp-b.bin on every call. Cost about 6 turns.
- Idea: `a6700_refs who` covers movw/movt and movz/movk pairs; `a6700_disasm` takes a `cp` alias and an ELF .ko with relocations.

### F-131 Probe fence is per file: a record that carries the probe stamp blocks every static claim that cites it
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9643: knowledge_map requires "forcing X is / is not sufficient for Y" for every claim citing a record that contains the probe stamp. The E9643 static settlements (SysV, 815 walks, RXALLOC, receiver) could not cite a record that also described the probe runs, so the probes moved to their own record (E9645).
- Idea: stamp only the probe section, and let claims cite a section id; or check the sufficiency form per claim against the section the claim cites.

### F-132 frontier_check has four statuses: "not reached" and "implausible" verdicts have no place
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9643 F29 update: H1, H4 and H7 are not reached in any run (zero hits), and H9 is a time-scale refutation marked [I]. STATUSES is open, supported, refuted, superseded, so the not-reached rows stay open and the verdict lives in owner_note.
- Idea: add a not-reached status that needs a reason and an evidence id, or a separate verdict field the checker reads.

### F-133 annotations add applies live to a Ghidra project, which the brief forbids; the ledger was edited directly
- Type: improvement
- Category: Ghidra
- Status: open
- Occurrences:
  - 2026-12-09 E9643 ledger: the brief says Ghidra read-only; the a6700-cp AGENTS.md says add is the only way in and applies on port 8093. cp.toml and ap.toml were edited directly and `annotations check` run (0 errors). The derived projects are not updated; a later `annotations apply` by the coordinator is needed.
- Idea: a ledger-only mode for coordinator edits (add --no-apply documented next to the live path), so a read-only brief does not need a workaround.

### F-134 Ledger name collision by address shows only at check time
- Type: improvement
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 E9643: 0x52CE54 was already a function entry (MTG_VfcGetValue) and a new entry with another name failed `annotations check`. Merged into the existing entry by hand.
- Idea: before adding a function, print the existing entries at that address (a grep of docs/map/annotations/*.toml for the addr), or make `add` print the current name.

### F-135 Next-E-id scan missed the e-prefixed note folders; E9644 was already reserved
- Type: bug
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 E9643: `ls artifacts/a6700-boot/analysis/notes | sort -V | tail` printed only the non-e folders, so the scan missed notes/e9644 (VFC2 contract note, cited as note:E9644 by 16 ledger entries). The probe record took E9644 first and was renumbered to E9645 (about 6 files edited, one check cycle).
- Idea: one script that prints the highest E-id across docs/evidence, the gate files, every notes/eNNNN folder and ~/a6700-runs; the id rule should name it.

### F-136 Turn sink: a stalled `cat` and a `python -` heredoc with `< /dev/null` on the Windows shell
- Type: bug
- Category: turn-sink
- Status: open
- Occurrences:
  - 2026-12-09 E9643: `cat > file` with no heredoc waited on stdin until the 120 s timeout (the task then had to be stopped). A `python -` heredoc with `< /dev/null` opened the interactive REPL and printed a 64 MB traceback into the tool output.
  - 2026-12-09 E9646: the same `python -` heredoc plus a bare `cat > file` hung for 120 s and had to be stopped. Scripts written with Write and run as files worked every time. Cost: about 2 min and 2 turns.
- Steps (turn-sink only): launching an inline script on this host, about 2 turns each time.
- Tool sketch (turn-sink only): write the script with the Write tool into the scratchpad, then `python <file> < /dev/null`.
- Idea: brief the agents to write scripts to files; never use `python -` with a heredoc on the Windows shell.

### F-137 A new opt-in model option cannot load a rung through layout identity; the rebind lists had to be copied by hand
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 E9644: run e9644-m1 was refused on pair identity (CP args with `cp-vph-pnl-frame=on` are not waived). For e9644-m2 the agent copied `A6700_REBIND_QEMU`, 12 dropped AP options and the dropped CP args from layout-rebind.json into the environment by hand. Cost: 1 refused run and about 4 turns.
- Idea: `a6700_gate_run --rung X --add-cp-opt NAME=on` checks that the option is inert by default and that struct hashes are unchanged, then writes the rebind environment itself.

### F-138 `annotations add` rejects C prototypes with `uint`/`int`
- Type: bug
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 E9644: two function entries were refused for `uint`/`int` in the prototype and were re-added with `u32`/`s32`. Cost: 2 turns.
- Idea: map `uint`, `int` and `undefined4` to the ledger types, or name the accepted types in the error.

### F-139 Git Bash breaks `wsl.exe bash -lc` calls: variables come out empty and /mnt paths are rewritten
- Type: bug
- Category: turn-sink
- Status: open
- Occurrences:
  - 2026-12-09 E9644: `$PY`, `$L` and `$r` inside `wsl.exe bash -lc '...'` came out empty ("-m: command not found"), both from Git Bash and from PowerShell. `wsl.exe bash /mnt/c/...script.sh` from Git Bash turned into `C:/Program Files/Git/mnt/c/...`. `a6700_gate_hits <run name>` resolved the name against the Windows checkout. Cost: about 5 turns.
  - 2026-12-09 E9646: inline `wsl.exe bash -lc "..."` from PowerShell broke on quotes, and `head` does not exist there. Also, `$NAME` is preset in WSL (it holds the host name), so a launcher script that used `${NAME:-l1}` named the run `Desktop` (this was caught in the dry run). The F-139 recipe (scripts in the notes `scripts/` folder, run with `wsl.exe bash /mnt/c/...`) worked. Cost: about 3 turns.
- Steps (turn-sink only): run a research tool in WSL on a run directory, about 2 to 3 turns each time.
- Tool sketch (turn-sink only): write the script with Write into the scratchpad, run it with PowerShell `wsl.exe bash /mnt/c/.../script.sh`, and pass run directories as absolute WSL paths.
- Idea: add this recipe to A6700_SESSION_SETUP, or provide a `tools/research/wsl_run` wrapper.

### F-140 `a6700_trace never-ran --side ap --module appFw.so` takes more than 300 s on a 7000-epoch window
- Type: improvement
- Category: slow-tool
- Status: open
- Occurrences:
  - 2026-12-09 E9644: eight appFw addresses on run e9644-m2 (both sides traced, dump_every=100) ran for more than 300 s in the foreground and then for several minutes in the background. It was stopped; the AP UART answered the question instead.
- Idea: native (Rust) address-set scan over the AP trace, the same way `a6700_gate_hits` is native.

### F-141 No tool reads CP MMIO register words at a rung
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9644: VFC_EN, VPH_PNL/LINE and the unit-2 enable at rung e9590 were needed. `a6700_ram --rung` reads RAM only and does not run from Windows (the store is in WSL). The values were taken from a run-start log that the new model prints. Cost: one model log hook, about 3 turns.
- Idea: an info-mtree/xp QMP read at rung load (`a6700_rung mmio --rung X --cp 0xF5411404`), allow-listed to registers that have no read side effects.

### F-142 A large Icdt transfer ends every co-sim run: the AP link backlog cannot drain across a boundary
- Type: bug
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 E9646: e9646-l1 (rolling saves, no barrier) stopped at epoch 40703, and the retry e9646-l2 (`--machine-barrier`) stopped at 40715. Both ended with harness error "ap: 3880 outbound link bytes are queued in the machine at a boundary". The stop is deterministic, not host-timed. It comes at the first Icdt q=5 OSD transfer (`cp-link-icdt-dma`, about 207 x 3840-byte CP_DRAM WRITE frames in one epoch), after osdTrans 0x2001. The AP endpoint retries its backlog only from a QEMU_CLOCK_VIRTUAL timer (`a6700_link_txq_drain`), and that clock is stopped at the pause, so the backlog can never drain; `delivery_lag` then fails closed. It blocks the co-sim past epoch ~40715 for every run from e9590. Cost: two runs, and no rung was saved (the first save was due at 45000).
- Idea: flush the machine outbound queue while paused before the boundary sample (a QMP/link-status hook that writes txq until empty while the bridge reads), or pace the eDMA list by link credit. Never drop or reorder frames. gate_run should report the verdict as `transport` with the epoch, not `crashed`.

### F-143 Map frontier states have no "resolved" value, so a frontier resolved for one blocker can only be marked "done"
- Type: improvement
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 E9644: F29 is resolved for its named blocker (the counter model), but `knowledge_map` FRONTIER_STATES (open, in-progress, not-started, done, blocked-on-user-go) allows only `done`. The generated FINDINGS then reads "F29 (done)" while F29-H5 and F29-H10 stay open. Cost: one decision, and the title carries the qualifier.
- Idea: add a `resolved` state, rendered with its `resolution` sentence, to the map and to `a6700_summaries`, so a part-closed frontier reads as such.

### F-144 The AGENTS checkpoint is rendered from the map frontier item, not from the frontier table: one status change touches three files
- Type: improvement
- Category: docs/handoff
- Status: open
- Occurrences:
  - 2026-12-09 E9644: a frontier change needed edits in `frontier/F29.toml` (status), the map frontier item (title, state, evidence) and `summary.toml` (the template, which hard-codes "F26 needs go-ahead"). The checkpoint line came within 2 bytes of the 12,288-byte cap; the title was shortened to fit. Cost: about 6 turns.
- Idea: `a6700_summaries` reads the frontier title and state from the frontier table and fails when the map copy differs; move the F26 sentence into `summary.toml` as data.

### F-145 Receipt lookup by id: `grep -rIl` over `artifacts/` runs past the 120 s tool limit and moves to the background
- Type: improvement
- Category: turn-sink
- Status: open
- Occurrences:
  - 2026-12-09 E9644: looking for the refused run `e9644-m1` and the id note's `docs/evidence/9644-*` took three searches; two ran past 120 s and went to the background. The receipt was not found, and the record says so. Cost: about 4 turns.
- Steps (turn-sink only): search `artifacts/` and `docs/` for an E-id or run name, read the background output file, repeat with a second name, about 4 turns.
- Tool sketch (turn-sink only): `a6700_find <id>` searches an index of run roots, receipts, gate files and notes by E-id or run name, one line per hit, and prints "not found" when nothing matches.
- Idea: see the turn-sink note above; an index written by `a6700_summaries` would make it one call.

### F-146 The E9644 id note says `docs/evidence/9644-*` already existed, and its m1 receipt is not under `artifacts/`
- Type: bug
- Category: handoff
- Status: open
- Occurrences:
  - 2026-12-09 E9644: the contract note (its id note) names an existing evidence file for E9644, but `docs/evidence/` had no 9644 file, and the record was written as the first. The note also says the refused `e9644-m1` receipt is kept, but no file with that id is under `artifacts/`. Cost: about 3 turns of checking; the record states the gap.
- Idea: a note names the path of each receipt it cites, and the coordinator checks that the path exists before a record cites the note.

### F-147 An emulator commit message names a stand-in option the code does not accept (`cp-evr-diag-input` for `cp-evr-diag-pulse`)
- Type: bug
- Category: docs/handoff
- Status: open
- Occurrences:
  - 2026-12-09 E9644: the commit message of emulators `29f2326` says the new option is refused together with `cp-evr-diag-input=15`. The code (`sony-a6700-cp.c`, the prerequisite check) and the note say `cp-evr-diag-pulse`. The record uses the code name. The commit message cannot be changed without rewriting shared history.
- Idea: check that option names cited in records and commit messages exist in `a6700_options.json`.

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

