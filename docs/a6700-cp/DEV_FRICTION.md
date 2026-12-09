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

Next free id: F-160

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

### F-079 Concurrent implementers with uncommitted edits in shared harness and .c files; staging own hunks needed update-index
- Type: improvement
- Category: process
- Status: open
- Occurrences:
  - 2026-12-09 P-003B and P-003 rungs (see F-069).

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

### F-148 The 8093 read-only guard refuses `/get_function_containing`, a pure query
- Type: bug
- Category: Ghidra
- Status: open
- Occurrences:
  - 2026-12-09 E9647: `curl :8093/get_function_containing?address=0xB46CB0` returned the F-118 refusal ("not a read-only tool"). Worked around with `force_decompile` on the address, which resolves the containing function. Cost: 1 turn.
- Idea: add `get_function_containing` (and any other lookup the schema marks non-read-only by mistake) to the guard's allow-list.

### F-149 Emulator doorbell log lines are throttled, so line counts are read as event counts
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9647: E9646 reported "52 bell pulse edges" from `grep -c` on model.log. The pulse line prints only for n <= 50 or n % 100 == 0 (counter per process), and `doorbell P17.4 raised` only for bells <= 32 or % 100 (counter in the snapshot). The real window count was 200..299 pulses plus >= 101 raises (385 CP BELLs). Cost: a wrong number in F30-H4 and about 4 turns to reconstruct. Ad-hoc helpers `notes/e9647/scripts/bells2.sh`, `bells3.sh` (doorbell counts on both sides of a run; input: run dir; output: counts and the pulse/raise n values).
- Idea: print exact stub and link counters (pulses, raises, latched, re-raised, drops, BELL in/out) at the end of each epoch window or at exit into `summary.json`, and let `a6700_trace` or `a6700_gate_run --summarize` show them.

### F-150 Ledger comments state an execution path without a coverage check
- Type: improvement
- Category: docs/map
- Status: open
- Occurrences:
  - 2026-12-09 E9647: the E9646 ledger comment on 0x50FD98 said a read of 0 "logs the error and returns 0", and F31-H3 (then called F30-H3) was built on it. `a6700_trace never-ran` shows the error branch never ran; 0 matches the identity range. Cost: one wrong hypothesis row, corrected by E9647.
- Idea: `annotations add --covered-by RUN --branch ADDR` (or a brief rule) so a comment that claims a branch is taken cites a never-ran/ran count.

### F-154 Python cannot open the hidden `.stignore` for writing on Windows
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 reproducibility integrator: `open('.stignore','w')` raised PermissionError (the file has the Hidden attribute; Windows refuses `CREATE_ALWAYS` on hidden files); `r+` plus `truncate()` works. Cost: 2 turns.
- Idea: one line in the host shell rules: edit hidden dotfiles with the Edit tool or `r+`.

### F-155 `symbol_index` is ARM32-only and defaults to a user-specific WSL path
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 reproducibility integrator: `build_index_from_root` on the a6700 usr partition fails with "expected 32-bit little-endian ELF" (AArch64); the a6700 bootstrap uses the Rust rootfs index instead. `symbol_index.DEFAULT_WSL_INDEX_DIR`, `avcam_ghidra.DEFAULT_REA_TOOLS`, `qemu_mods_uvc_e2e` and `tools/toolchain.json` still default to a fixed `/home/<user>/...` path (a6400 tools; cross-project, not changed here). Cost: 1 turn.
- Idea: a6400 maintainers move those defaults to host config keys with an exact missing-input message.

### F-151 Concurrent agents share one git index; commits pick up other agents' staged hunks
- Type: improvement
- Category: process
- Status: open
- Occurrences:
  - 2026-12-09 friction-closure implementer: a commit took another agent's staged rename (derived_inputs.toml -> a6700_inputs.toml) and left main inconsistent until a follow-up commit; another agent's commit took this agent's staged DEV_FRICTION deletions, and the index was reset between `git add` and `git commit` twice. Cost: about 6 turns of repair.
  - 2026-12-09 reproducibility integrator: the staged `git mv derived_inputs.toml a6700_inputs.toml` was committed by another agent (89d3a308d) before the matching derived_ghidra.py change; a third commit (7e1ea129d) repaired it. Cost: about 2 turns. Staging a rename early is the trigger.
- Idea: each agent commits from its own worktree (`git worktree add`), or stages with a private index (`GIT_INDEX_FILE=... git add/commit`) built from HEAD plus its own hunks in one command.

### F-152 `--machine-barrier` gives different timebase samples than a run without it
- Type: bug
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-09 F-142 fix: e9646-l1 (no barrier) and e9646-l2 (`--machine-barrier`) from the same rung differ on 7403 epochs from 33301 on; the help text says the barrier does not change samples. `a6700_gate_run` also refuses the barrier together with saves; cost: an A/B that is not an A/B.
- Idea: make the barrier sample-neutral or correct the help text, and state in the run summary which mode ran.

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


### F-153 Host shell traps: python3 is absent on this Windows host, and `wsl.exe -e ls ~/...` does not expand the tilde
- Type: improvement
- Category: tooling/host
- Status: open
- Occurrences:
  - 2026-12-09 E9646/E9647: a `python3 - <<EOF` text edit printed nothing useful (no python3 on the host), so the edit had to be redone with the Edit tool. `wsl.exe -e ls ~/a6700-runs` (no shell) returned empty output, which looked like no runs existed; `wsl.exe -e bash -c` with the same path worked. Cost: about 2 turns.
- Idea: document in A6700_SESSION_SETUP that text edits on this host use Edit or the venv Python, and that WSL home paths need `wsl.exe -e bash -c`.

### F-156 `a6700_disasm disasm` on a raw CP blob decodes Ghidra VAs as file offsets unless `--space ghidra`/`--cp` is given
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9650: `a6700_disasm disasm cpapp-b.bin --base 0x108000 --arch thumb --addr 0x16DBBC` treated the VA as a file offset ("file offset 0x16dbbc") and produced a misdecoded tail (implausible `bl #0x68e19a`); the correct call is `--cp` (or `--space ghidra --addr <VA>`). E9649's note documents the `--base` + file-offset convention, which reads as if `--addr` takes the VA. Cost: 1 wasted dump + 1 redo.
- Idea: when `--base` is given for a raw blob, either reject a `--addr` that maps outside the file under the file-space reading, or print the resolved file offset prominently (it does print it, but only after decoding garbage).

### F-157 `wsl.exe` from a Git-Bash agent shell rewrites `/mnt/c/...` paths
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9650: `wsl.exe bash /mnt/c/.../q_e9650.sh` from the agent bash became `C:/Program Files/Git/mnt/c/...` (MSYS path conversion) and failed; `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*' wsl.exe bash /mnt/c/...` worked. The host rule says to run from PowerShell, which an agent shell here cannot always do.
- Idea: document the `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'` prefix as the agent-shell equivalent of the PowerShell rule.

### F-158 ad-hoc CP offset/accessor scanners (E9650)
- Type: ad-hoc-tool
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-09 E9650: `artifacts/a6700-boot/analysis/notes/e9650/scripts/scan_0x11c.py` (linear Thumb sweep of cpapp-b.bin collecting every memory access with a given immediate, e.g. a struct offset — 1497 hits for 0x11c), `peek_data.py` (words at a VA), `peek_strings.py` (NUL-terminated string at a CP VA). Inputs: binary path + offset/VA list; outputs: hit list / decoded words / strings. A shared `a6700_disasm scan-offset --imm 0x11c` or `a6700_refs strings-at` would replace them.

### F-159 `a6700_binsearch consts` partial matches cross different bases (E9651)
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 E9651: searching the hub address 0x019C1BC0 reported "0 construction sites, 10 partial (one half only)"; disassembling the partials showed they were `movw #0xc1bc` paired with `movt #0x1a6`/`#0x195`, i.e. 0x01A61BC0/0x01951BC0 — different addresses sharing the low half. Chasing them cost 2 disasm detours before the real registration sites (0xBD5CBE..0xBD5CE4) were found by disassembling the caller instead. Cost: ~5 min.
- Idea: when reporting partials, print the full address the half implies under each plausible companion (e.g. "0xC1BC + movt 0x1a6 -> 0x01A61BC0") or mark partials whose companion would not reproduce the queried constant.
