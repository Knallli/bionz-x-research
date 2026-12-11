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

Next free id: F-214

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

### F-086 LTO and batched-flush speedups not measurable with 4-6 other QEMU runs on the host; needs one interleaved quiet-host A/B
- Type: improvement
- Category: perf
- Status: deferred until the host is quiet (owner approved 2026-12-09: one interleaved A/B pair on a quiet host, as a single exception to the no-verification-run rule; document the result, then close). Also covers the batched flush in `pc_gate_trace` instead of the per-hit `fflush` (+11 % gated overhead; was P-003 item 5, moved here when P-003 closed).
- Occurrences:
  - 2026-12-09 P-004 package B: normal 98.5/71.0/83.9 s vs LTO 62.8/107.7/100.5 s, identical output.

### F-155 `symbol_index` is ARM32-only and defaults to a user-specific WSL path
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-09 reproducibility integrator: `build_index_from_root` on the a6700 usr partition fails with "expected 32-bit little-endian ELF" (AArch64); the a6700 bootstrap uses the Rust rootfs index instead. `symbol_index.DEFAULT_WSL_INDEX_DIR`, `avcam_ghidra.DEFAULT_REA_TOOLS`, `qemu_mods_uvc_e2e` and `tools/toolchain.json` still default to a fixed `/home/<user>/...` path (a6400 tools; cross-project, not changed here). Cost: 1 turn.
- Idea: a6400 maintainers move those defaults to host config keys with an exact missing-input message.

## Proposals

### F-173 Status-dashboard tests depend on the live `docs/map` state
- Type: bug
- Category: tooling
- Status: proposed (needs owner input: which snapshot the SVG should pin)
- Occurrences:
  - 2026-12-10 F-173 full suite: `test_research_status_dashboard` and `test_research_status_sync` failed because
    `docs/images/research-status.svg` is rendered from the live map counts, which every docs/map commit changes;
    the SVG was re-rendered once, but it goes stale at the next map commit.
- Idea: render and test against a pinned `STATUS_SNAPSHOT` (as the sync test's name suggests) instead of the live
  coverage, or drop the committed-equals-live assertions.

### F-174 Generated ILCE-6700 regions: no churn found
- Type: improvement
- Category: docs/map
- Status: proposed (observation, nothing to fix)
- Occurrences:
  - 2026-12-10 F-173 item 5: `a6700_summaries --write` twice is byte-stable (sorted inputs, no timestamps); the
    visible churn is the batch/frontier content itself. Only a CRLF checkout would be rewritten to LF.

### F-176 a6700_binsearch consts over the whole AP tree took 3 min 8 s
- Type: improvement
- Category: slow-tool
- Status: proposed (no code change: the native engine is fast, the slow path was the Python fallback)
- Occurrences:
  - 2026-12-10 E9745: `a6700_binsearch consts 0x00012002` over the AP rootfs took 3 min 8 s wall time for the coordinator and
    stalled a turn. Re-measured on a host with the built Rust engine: 4.8 s for the same query (`--only-hits`), same two
    `appFw.so` construction sites. So the slow run used the pure-Python engine (cargo missing or `--engine python`).
  - 2026-12-10 E9755 (E9749): `consts 0x149` over the whole tree hit the 300 s limit (exit 143) on the Python path; `--file` on one ELF was needed.
- Idea: on the Python fallback for a tree scan, print one stderr line with the expected cost ("about 3 min for the AP tree;
  build the native engine") and run tree scans in the background; consider a prebuilt binary in the bootstrap step.

### F-177 CP addresses are "not in the map" for `knowledge_map query` and `cpmap_query`
- Type: improvement
- Category: docs/map
- Status: proposed
- Occurrences:
  - 2026-12-10 E9750 (E9746, E9747 notes): `knowledge_map query 0x1C0EF0 / 0x1BE66C / 0x1CBD5C / 0x68EE1E / 0x1D3CF4` and `cpmap_query 0x1BE66C 0x1C0EF0` all print "No map entry"; the only CP names are in `docs/map/annotations/cp.toml`. Cost: two wasted calls per agent.
- Idea: when the address is a CP address, fall back to the ledger (`annotations export cp`) and print the ledger name, or say "no map entry; see the ledger".

### F-178 Tools need the venv Python (capstone) and `--cp`, and the error does not say so
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9750: bare `python -m tools.research.a6700_disasm` and `python -m tools.research.annotations add` fail with `ModuleNotFoundError: capstone` (both E9746 and the coordinator's persist step). `a6700_disasm disasm FILE` also needs `--cp` for CP addresses, otherwise `0x1BE59C` fails as "undecodable" (E9747).
- Idea: catch the ImportError in the tool entry points and print "use ./venv/Scripts/python.exe"; mention `--cp` in the disasm help text.

### F-179 `a6700_binsearch consts` floods for small or full-address constants
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9750 (E9746): `consts 0x01A1677C --cp` prints about 6400 "one half only" partial lines before the 4 full sites; (E9747) `consts 0xB1 --cp --only-hits` returns about 300 hits for a common byte constant and has no intersect with a function list.
  - 2026-12-10 E9755 (E9749): `consts 0x149` over appFw.so gives 83 sites with no filter for "the register stored at +2" and no `--within-fn` option, so a window scan needed an ad-hoc script (`find_149_store.out`).
- Idea: partial matches off by default (`--partial` to show); `--within-fn-of <vcalls json|function list>` for small immediates.

### F-180 `a6700_refs vcalls --class` does not narrow the site list
- Type: bug
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9750 (E9746, E9747): `vcalls --class ExecMode` lists 483 sites and the slot-7 query 941 sites (about 60 KB per call); the class only changes the header. `--narrow` returns 0 typed sites for the slot-7 enqueue wrapper. `--json` puts the useful part in `by_function`.
- Idea: make `--class` filter the sites (or fail with "class filter not applied"), print a one-line count by default and the list only with `--sites`.

### F-181 No discoverable switch-table decoder (hand-decoded three times)
- Type: improvement
- Category: turn-sink
- Status: partly done; open: a hint in the `who`/`chain` output
- Occurrences:
  - 2026-12-10 E9750: `tbh`/`tbb` tables of 0x1C0EF0, 0x1BBEAA and 0x1C22EE were decoded with ad-hoc `python -c` scripts (E9745 `find_case.py`, E9746, E9747); `a6700_refs switch ADDR` already exists but was not in the AGENTS tool table.
- Steps (turn-sink only): disasm the dispatcher, locate tbh, dump halfwords, compute `base + 2*hw`, about 3 turns each time
- Done: row added to the tool table in `docs/a6700-cp/AGENTS.md`.

### F-182 `a6700_refs who` on a vtable slot does not print the slot index
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9750 (E9747): `who 0x687958` says "function entry [vtable-slot]" but not the vtable and index; the `vtable 0xCF621C` listing was needed (3 calls). Also `a6700_refs strings` on a range without ADR/LDR literals returns nothing, so gate log strings need another source (E9746), and `who 0x1BE66C` reports "hidden ... calls 1" without a hint that `--all` shows it.
  - 2026-12-10 E9755 (E9749): `a6700_refs vtable 0xCF6AB8` says "no vtable candidate" for a pointer word that `who 0x691E8A` reports (the word was an entry of a handler table, not a vtable); `who` gives only the slot, so the table had to be found with the dispatcher.
- Idea: print "vtable 0xCF621C slot 7" in `who`; suggest `--all` when hidden calls exist.

### F-184 `a6700_disasm disasm`/`xrefs` default to the file space for AP addresses
- Type: bug
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9755 (E9749): disassembling Ghidra address 0x35AE6F0 of appFw.so without `--space ghidra` read other bytes and produced a wrong function description that had to be withdrawn; one pass lost. The header line ("file offset 0x35ae6f0") shows the mismatch but is easy to miss. The same note also wrote "file offset = VA - 0x1000000" (wrong; Ghidra - 0x100000).
  - 2026-12-10 E9755 (p9756): the Pi note states "Ghidra = ELF + 0x10000" once and 0x100000 in its own examples.
- Idea: for an ELF input with a known Ghidra base, refuse an address above the file size in file space, or print a one-line "space: file; Ghidra = file + 0x100000" warning; `a6700_strmap func` already prints all three columns and is the safe first call.

### F-185 `a6700_strmap`: `--program` name and silent empty results
- Type: bug
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9755 (E9749): `--program` accepts `appFw.so` but not `a6700-appfw-full`; `search` takes plain text and an alternation regex returned "no string hits" without saying it was not a regex.
- Idea: say "search is plain text, not a regex" in the empty-result line; accept the full label.

### F-186 `a6700_disasm disasm --cp` stops at real instructions unless `--resync` is given
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9755 (E9749): "undecodable bytes" at 0x1BBFBE and 0x691F48 (both real Thumb instructions after a `b`); a manual `--addr` restart worked. `--resync` (F-166) avoids it, but the stop message does not mention the flag.
- Idea: name `--resync` in the "undecodable bytes" stop message.

### F-187 Unique byte signatures for gates are built by an ad-hoc script
- Type: improvement
- Category: ad-hoc-tool
- Status: proposed
- Occurrences:
  - 2026-12-10 E9755 (E9749): the 24-byte entry window of AP functions is not unique (bl offsets repeat; counts 568 and 928), so `notes/e9749/scripts/signatures.py` walks forward to a unique window and prints a gate line (`rel`, hex, count).
- Idea: `a6700_gate_run` (or `a6700_gates`) gets `--signature ADDR` that prints a unique-window gate line for a function; AP gate files already use ELF VA (`rel`), so the tool should accept Ghidra addresses and convert.

### F-188 `a6700_disasm xrefs` finds no callers where the strmap `callers` has some
- Type: bug
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9755 (E9749): `xrefs` returned "no matches" for 0x35D2190 which `a6700_strmap callers` shows with 9 edges (also with `--engine capstone`); `callers` was needed.
- Idea: make `xrefs --space ghidra` agree with the strmap call graph or print "use a6700_strmap callers" when it finds nothing for an AArch64 `bl` target.

### F-189 `annotations add label` on a data table is rejected as "undecodable"
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9755: `add cp label --addr 0xCF6A98 --data` (a 12-byte-stride handler table) is rejected with "undecodable"; a comment at the same address is not an alternative. The table (`0xCF6A98`) stays unnamed in the ledger and is described in C9360 only.
  - 2026-12-10 E9767: three more data tables (`0xD4E3EC`, `0x10CA508`, `0xD7182C`) rejected as "undecodable" and six RAM objects (for example the deferred-reply records `0x15C0070` / `0x15C0080`) rejected as "outside-image"; they are named only in the record and in C9364 to C9366.
- Idea: let `--data` skip the code-decodability check, or state which check failed and which kind to use for data tables.

### F-190 `a6700_trace mmio --range` and `who-wrote` do not take an address range
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9767: `mmio --range` wants one integer and `who-wrote` rejects `LO-HI`; the whole MMIO list was dumped to a file and searched by hand for the three event units; about 4 turns.
  - 2026-12-10 E9770: same refusal for the MTG page; `--top 5000` to a notes file and a filter script; 2 turns.
- Idea: accept `LO-HI` (or `ADDR --len N`) in both subcommands.

### F-191 `a6700_trace never-ran` on an address inside a block reports the block count
- Type: bug
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9767: `never-ran 0x4CED98` printed "ran x609" although the call before it never ran (the address is also a branch target); `0x4CED66` right before it "never ran". One wrong lead, 3 turns.
- Idea: print whether the address is a block start in the trace and name the block that contained it; warn for a mid-block address.

### F-192 Timer and event-unit registers are read one helper call at a time
- Type: improvement
- Category: turn-sink
- Status: proposed
- Occurrences:
  - 2026-12-10 E9767: reading the three event units (0xF4830000/0xF4840000/0xF4850000), the slot tables 0x17059EC / 0x1705D4C and the MTG generators at two rungs took about 10 `a6700_ram` calls with hand-made scripts (`mtg4.py`, word dumps).
- Steps (turn-sink only): `a6700_ram --mmio` per unit, per rung; decode channel select / enable / input by hand; map MTG offsets to the firmware's generator names; about 10 turns.
- Tool sketch (turn-sink only): `a6700_ram --rung R --cp-view evr|mtg` -> per unit: channels (input, enabled, handler from the slot table), timers (mode, value, handler), MTG generators by name with on/off and period.

### F-193 Build command in `emulators/qemu-a6700/AGENTS.md` names a base tree path that this host does not have
- Type: bug
- Category: build
- Status: partly done (emulators 0724702: the rules file notes the `q11.1.4/` location); open: the script does not find the tree itself
- Occurrences:
  - 2026-12-10 E9767: the documented base tree is not present on the WSL host (the pristine tree sits one directory deeper, under `q11.1.4/`); the first build failed with exit 2; one turn plus a search.
  - 2026-12-10 E9770: two failed starts: the script is not under the research checkout's `emulators/` (frozen copy hidden by the sparse checkout), and the documented base path again; 3 turns. The notes script `notes/e9770/scripts/build.sh` holds the working call.
- Idea: let `build_qemu.sh` find the base tree itself (or print the candidates it sees) instead of a path in the rules file.

### F-194 `a6700_gate_run --rel-gate` needs a real library path and appends a comment that hides `regs=`
- Type: bug
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9767: `--rel-gate appFw.so ...` with a bare name ends in a traceback; with a path it writes `NAME rel ... # file offset`, so options appended to the line are read as comment and were ignored (fixed by hand with sed); 2 turns.
- Idea: resolve a bare module name through the run's module list; put the comment on its own line; accept `regs=`/`max=` as arguments.

### F-195 `a6700_refs who` / `strings` take one address per call; ghidra-cp has no function at several handler entries
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9767: about 15 single-address calls for the SyncTask handlers; the Ghidra MCP answered "Function not found" for `0x4CAB38`, `0x4CDF60`, `0x4D0458`, so decompilation was not available and the handlers were read as disassembly (an ad-hoc `callees.py` listed their call targets).
- Idea: accept several addresses; add a `callees` subcommand; create the missing functions in the derived Ghidra project from the ledger entries.

### F-196 A model's time base is only testable by a full co-sim run
- Type: improvement
- Category: runs/rungs
- Status: proposed
- Occurrences:
  - 2026-12-10 E9767: `cp-camv-sync` needed three runs (c1 to c3) because two contract errors (timer value is a compare value, not a delay; camera V period is 33,366 us, not 16,683 us) only showed in the firmware's reaction. Both were readable before the first run: the firmware arms `latch + k * interval` and keeps its V period in a RAM record. About 2 extra runs and 12 turns.
- Idea: a checklist line in the model rules: before the first run of a timer or sync model, read how the firmware computes the value it writes and which period it expects (timing records in rung RAM).

### F-198 Byte fields and register-offset stores are invisible to `a6700_trace who-wrote` and the refs index
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9768/E9769: `who-wrote` is word-granular and named the wrong writer for byte `0x169635F`; the real store
    is `strb r, [base, rOff]` with the offset from `movw`, which `a6700_refs writes` does not index. Ad-hoc `movw_scan.py`
    found it (about 6 turns). `a6700_refs who` also cannot answer RAM addresses, and `writes` / `reads` need `--offset`.
- Idea: index `movw #imm` + register-offset load/store pairs as field accesses; byte granularity in the last-writer table.

### F-199 No one-call table and string helpers for `cpapp-b.bin`; `a6700_trace` lacks an address range filter and a watch file
- Type: improvement
- Category: tooling
- Status: proposed
- Occurrences:
  - 2026-12-10 E9769: ad-hoc helpers `words.py` (u32 table dump), `findword.py` / `ptrrange.py` (rows that hold a
    pointer), `strs.py` (strings by substring) and `thumbdis.py` (linear listing where the shared Ghidra project has no
    function: `0x1E396C`, `0x1A19B0`) under `notes/f31h14/scripts`; `a6700_trace mmio` has no address filter (`--range`
    takes an int), and `watch` failed because the run had no `watch.bin` although `--trace cp` was on. About 10 turns.
- Idea: `a6700_disasm words/strings/ptrs` subcommands; `a6700_trace mmio --addr LO-HI`; say in the `watch` error which
  run option produces `watch.bin`.

### P-004 Architecture review (notes/perf/architecture_review.md)
- Status: closed 2026-12-10 (all owner-approved items done)
- Done: P2 (run notes), P5 (`@doc_pin`, `a6700_tests`), R2 (typed run spec and launcher), R3 (rebind recorded
  with the rung), E3 (machine identity), E1 (option groups, `models=`, effective-options line in
  `harness.json`) and E2 (subsection rule, `needed` in the layout descriptor, check against every pinned
  rung with a layout record). Details: setup section 3.2 ("Rung identity", "Option groups and `models=`",
  "Snapshot subsections").
- Out of a6700 scope or not approved, not done here: R1, T1 (retirement), T6, T7, P1, E5 and the safe
  cleanups (R4 to R8, T2 to T5, T8, P3, P4, P6, E4); they stay in the review for the owner of those areas.
- Follow-ups: drop the deprecated env input of `a6700_cosim.sh` after one release; the stand-in and
  diagnostic fields inside the whole-struct `A6700Pciedma` blob (cp-peer, ap-send-trace, cp-link-pull,
  E9417) and the two option mirrors in `A6700Regs` cannot move without breaking the pinned rungs; move them
  only together with the next intentional rung break.

### F-200 Typed C from the derived Ghidra project needs an ad-hoc HTTP helper
- Type: improvement
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-10 E9770: the shared ghidra-cp server has no function at several addresses (SYS_EVENT ISR, MTG accessors); a notes script (`notes/e9770/scripts/dc.py`) fetched `force_decompile` over HTTP from the derived project for about 60 functions; about 5 turns to find the working endpoint.
- Tool sketch: `a6700_disasm --c ADDR... --out DIR` that picks the server that has the function and saves one file per function.

### F-201 No lookup from a message-queue id to its owner across CP and AP
- Type: improvement
- Category: turn-sink
- Status: open
- Occurrences:
  - 2026-12-10 E9770: finding who owns queue index 0x19F / 0x786 and who sends to it took separate passes (`a6700_binsearch consts --cp`, `qid` on the AP tree, hand-written AArch64 movz/movk scans, a symbol-at-address script, the wait list of a rung); about 15 turns, and the remote / local rule of `osal_snd_msg` (ids with bit 31 and bits 30..28 not 1 go to the peer) had to be re-derived from the decompile.
  - 2026-12-10 E9771: the owner of 0x80C2019F is `av-cam.bin` (movz/movk pair at file offset 0x1b6398). No search set contained that image in pair mode: `a6700_binsearch qid`, and four notes scripts (`notes/e9771/scripts/pairscan.py`, `immscan_tree.py`, `addscan.py`, `kcalls.py`) all missed it; about 40 turns and a wrong "not on the AP" lead. It was found only by gating `osal_snd_msg` / `osal_rcv_msg_tmo` of `osal_uipc.ko` at run-time addresses and reading x30. The search set must be every code image the AP runs: rootfs, kernel modules, `vmlinux.bin`, `av-cam.bin`.
- Steps (turn-sink only): constant search on the CP, constant search on the AP, symbol lookup per hit, receive-wait list of a rung, send table of a trace; about 3 turns each.
- Tool sketch (turn-sink only): `a6700_qid 0x928C0786 [--rung R] [--run RUN]` -> local / remote form, CP and AP construction sites with their function names, the task that waits on it at the rung, senders seen in the trace.

### F-204 AP window trace: `lastw.bin` and `sends.bin` are not written on the AP side (plugin change open)
- Type: improvement
- Category: tool-gap
- Status: open (reader side done)
- Occurrences:
  - 2026-12-10 E9771: `a6700_trace diff RUN_A RUN_B --side ap` stopped with `lastw.bin missing`, `sends --side ap` with `sends.bin missing`; `modules --side ap` lists user-space libraries only. The AP comparison of two runs was done with notes scripts.
- Done (prism-research, Rust): `a6700-trace cov-modules` and `cov-diff` attribute `cov.bin` blocks to kernel modules and `av-cam.bin` (maps from `a6700-ap-tasks --modules --write-maps`) and need `cov.bin` only. [I]: not run on a real AP trace; if the plugin does not translate-record kernel code on the AP, the module rows stay empty and `(unmapped)` shows it.
- Open (emulators repo, `qemu-a6700/tools/window_trace.c`, not changed here): (1) side=ap writes no `lastw.bin` (its `lastw=` range is a CP DRAM range); it needs a physical-address keyed range for AP RAM (qemu_plugin_hwaddr) so kernel and `av-cam.bin` stores are recorded; (2) `sends.bin` needs `send=ADDR` set; the plugin already takes absolute kernel VAs, which `a6700-ap-tasks --modules --gate FILE.ko SYMBOL` now prints, so `a6700_gate_run` has to pass them as `send=` for side=ap (a6700_gate_run is Python, not changed here).

### F-205 Notes scripts written for E9771 that a shared Rust tool should replace
- Type: improvement
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-10 E9771 `notes/e9771/scripts/probe_cmp2.sh`, `p34k.sh`: link model log lines of a run for one queue id or one length, with epoch. Sketch: `a6700_link log RUN --queue ID [--len N] [--epoch A..B]` (the module `a6700_link` has no CLI today).
  - 2026-12-10 E9771 `notes/e9771/scripts/kcalls.py`: every OSAL send / receive / register call of each kernel module with its constant queue id. Sketch: part of `a6700_qid` (F-201): `--kernel-callers`.

### F-207 `a6700-trace chain` stops at getters, Backup ids and receive ids (rest of the chain tool)
- Type: improvement
- Category: missing-tool
- Status: open (core done in Rust: `a6700-trace chain`)
- Occurrences:
  - 2026-12-10 E9772: nine hops from the mode-sequencer response word to the Backup item were done by hand, each as three calls plus a script file per WSL call.
- Open: (1) a getter hop (`movw`/`movt`/`bx lr` returns the object address) is not followed; (2) the Backup item id and the receive queue id at the stop are not printed (they are the call arguments at the writer's call site); (3) the call record of a copy needs `insn.bin`, which is optional in the plugin; (4) a real-rung run of `chain` is still open (tested on constructed tables only).

### F-208 `lastw.bin` keeps only the first and the last pc per word
- Type: improvement
- Category: tool-gap
- Status: open (reader side done)
- Occurrences:
  - 2026-12-10 E9772: the response half (+6) of a word shared with the request half (+4) could not be told apart; a separate run with `--watch` was needed to see that a third pc wrote a new value between the copy and the write-back.
- Done (Rust): `a6700-trace writers DIR LO HI [BEFORE_IC]` groups every `watch.bin` store of the range by (pc, size, address) with counts and first/last value and prints the `lastw` row beside it; it says when `watch.bin` is missing.
- Open (emulators repo, not changed here): `window_trace.c` should keep per word a set of at most 8 distinct writers (pc, size, byte offset, count) in `lastw.bin` version 3 (record 56 bytes today: addr, last pc/val/ic, first pc/ic, count, last size/off), so no watch range is needed. The reader (`a6700-trace`, Rust) must then learn version 3; versions 1 and 2 stay readable. [A] per-word cap 8 from the original sketch.

### F-210 Tool rules still describe a Python wrapper and fallback; new tools are Rust-only
- Type: improvement
- Category: docs
- Status: open
- Occurrences:
  - 2026-12-10 F-202..F-209 implementer: `tools/AGENTS.md` and `tools/native/AGENTS.md` require a thin Python CLI and a pure-Python fallback for every Rust tool, while the owner said in this task "no Python" and "port everything Rust-only". `a6700-gatelog diff`, `a6700-binsearch ptr/table`, `a6700-wsl`, `a6700-layout-src`, `a6700-trace chain/writers/cov-*` and `a6700-ap-tasks --modules` have no Python wrapper. The two rule files need the owner's wording (a Rust-only tool: build line, in-crate tests, no fallback).

### F-211 `a6700_gate_run` cannot take kernel-module symbols or `send=` addresses
- Type: improvement
- Category: tool-gap
- Status: open
- Occurrences:
  - 2026-12-10 F-203/F-204 implementer: `a6700-ap-tasks --modules --gate FILE.ko SYMBOL` prints `LABEL abs 0xADDR` lines that still have to be pasted into the AP gate file by hand, and `a6700_gate_run` (Python) has no option that passes absolute AP addresses to the plugin's `send=ADDR` (needed for `sends.bin` on the AP side). Needs a Rust gate-file generator or a `--send ADDR` option in the launcher; not done here because the launcher is Python and the plugin side is in the emulators repo.

### F-212 `a6700_refs writes` drops the `val rX=` annotation in `--json`, and a whole-root `binsearch consts` scan exceeds the foreground limit
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-10 E9773: `writes --offset 8 --width 4 --value 8 --json` returns 18 sites but every site record has only
    `site/function/insn/rn/rt/family/form/conf` — no value field, so the constant-8 store had to be picked out by hand
    from the plain-text rendering (about 4 turns). Ad-hoc helper `notes/e9773/scripts/scan_stores_off8.py` (track
    `movw`/`movt` register values, flag `[reg,#off]` with a base in a window) was written first; v1 missed the split
    `movw #0xfd10`/`movt #0x194` form and returned 0 hits, and v2 ended superseded by `refs writes --value`.
    Also: `a6700_binsearch consts <c> --root usr_full` (the whole AP user space) runs past 300 s foreground and needs
    `bash_bg` (measured >300 s wall on ~1 GB of images).
  - 2026-12-10 E9773 (second occurrence, same hour): scanning a raw file costs `consts <value> --file <path> --arch
    arm+thumb` — a positional file argument fails with `unrecognized arguments`, and a raw file without `--arch` fails
    with `a raw file needs --arch a64|thumb|arm|arm+thumb`; both errors are only visible after the loop already ran
    (three wasted invocations recorded in the receipt).
- Idea: carry the decoded `val rX=...` string (or a structured `value` field) in the `writes` JSON site records; add a
  progress/`--jobs` note for whole-root scans or document the background-run expectation in the tool help; in the
  binsearch error text, suggest the `--file`/`--arch` spelling when a positional path or a missing arch is detected.

### F-213 `a6700_trace` has no value filter, no ic-window filter, and no edge coverage for the post helpers
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-10 E9773 H19: naming the producer of the LIF SYS_EVENT messages needed three offline queries the tool
    cannot do: (1) `lastw` rows by stored VALUE (which PC stored 0x3FD7BD 101x) — `who-wrote` filters by address only;
    (2) `sends` records inside an icount window (the retry window) — `sends` aggregates the whole run and `--queue`
    matches only constant ids; (3) call edges INTO a helper (`0x503f14`) — `edges`/`callers` reported no coverage for
    it. Ad-hoc helpers written instead: `notes/e9773/scripts/h19_value_scan.py`, `h19_sends_window.py`,
    `h19_stack_owners.py` (about 4 turns total; each was a 30-line struct.unpack over the documented record layouts).
- Idea: add `--value`/`--value-in` filters to `who-wrote`/`lastw`, an `--ic LO..HI` window to `sends`, and document
  which functions the `edges` stream actually covers (or extend the plugin's edge instrumentation to bl targets).

### F-214 A capstone linear sweep from the file start desynchronises, so movw/movt scans miss real hits silently; no tool covers data/PC-relative references to a data address
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-11 E9773 H20: scanning for movw/movt builders of the board-event queue ids `0x008F013A`/`0x008F0312`
    with a linear capstone sweep from file offset 0 returned zero hits; the direct disasm of `FUN_00BF2A46`
    then showed `movw r8,#0x13a; movt r8,#0x8f` at `0xBF2AEA` inside the very range swept. The sweep drifts
    through data/unaligned regions and skips code; the false negative looked identical to "no builder exists".
    Same session: `a6700_disasm xrefs` and raw-word scans find no reference to the data address `0x11C6BD0`
    (referenced only as a struct word at `0x11C6BE0`), and Ghidra data xrefs on `0x11C6BD0` return "no
    function at or containing that address" — there is no tool that answers "who reads this data word".
    Idea: per-function decode (function table `0xE9049C`) for constant scans, and a `refs data` mode that
    reports struct-word holders with the enclosing blob boundaries.

## 2026-12-11 (E9780, F31-H22 AP-side issuer)

- `tools.research.a6700_refs` indexes Thumb CP images only; for the AArch64 `av-cam.bin`
  (LIRO/ORIL) there is no project tool for bl/b xrefs or pc-relative adrp+add pointer
  construction. Helper `artifacts/a6700-boot/analysis/notes/e9773/scripts/h22_bl_xref.py`
  (bl-target scan; validated on the known five relay sites) plus inline adrp+add scans for
  the handler-pointer construction at 0x2F9274..0x2F92DC. Gap: a6700_refs (or a new
  a6700_disasm xrefs mode) should cover arm64 LIRO images.
- `a6700_binsearch consts` scans only ~9-32 tree files per query and reports "one half
  found" partials as separate noise; the real construction site (libInfraMediaDetect.so
  0x10608) was found but coverage of av-cam.bin/im.elf/ELFs is not stated. Whole-tree
  sweeps take >300 s per ID (ran in background).
- 2026-12-11 (E9783): the gate-run tool's `--cp-opt` hardcodes the `-machine` prefix
  (`cp_opt_tokens`), so a per-run SD drive token can only be passed through the deprecated
  `CP_MORE` environment variable (the tool merges and accepts it with a deprecation
  notice). A `--qemu-arg` passthrough for non-machine tokens (or an A6700_SD-style option
  like the plain runner has) would remove the friction. **Fixed for SD by E9783:** the
  gate-run tool gained `--sd-card PATH` (sets A6700_SD, adds the AP machine options);
  the general non-machine passthrough is still open.

## 2026-12-11 (E9786) — send-telemetry query helper (kept)

No project tool answers "which caller functions send on queue X" over a run's
`sends.bin` (h21_sends_queues.py filters hard-coded board ids). Ad-hoc helper
`artifacts/a6700-boot/analysis/notes/e9773/scripts/h23_transport_senders.py` written
(same-hour entry): records the LR-grouped send population for any queue id. Result
drove the E9786 correction (zero sends on 0x92A2482F). A generic
`--queue 0x...` flag on the h21 script (or a tools.research sender-stats tool) would
retire the helper.

## 2026-12-11 (E9789) — bg-guard pattern blocking replaced by auto-backgrounding (user-authorized)

The harness-side bg-guard blocked every bash command whose text merely *mentioned* the
gate-run tool (even `grep`), and killed long commands at the 300 s limit. User
authorization 2026-12-11: adapt the plugin. `~/.pi/agent/extensions/bg-guard.ts` now
wraps every bash call: the command runs in the foreground and, if still running after
~120 s (override `PI_BG_GRACE_S`), is **moved to the background - never killed** -
with the job id reported (a detached supervisor keeps the log and appends the exit
marker; `bash_bg_status` handles the pid-null jobs). No process-name filtering remains;
only true stdin-waiters are still blocked. Verified standalone (fast path mirrors the
exit code; slow path survives the tool call and the watcher reports the real code).
Needs `/reload` to take effect in a running session. Until then the interim workaround
for test runs stays `artifacts/a6700-boot/analysis/notes/e9773/scripts/e9789_check_gate_run_tests.py`.

## 2026-12-11 (E9792): trace-file mix-up rbw.bin vs watch.bin; watch LEN syntax

- E9789/E9790 read `rbw.bin` as the watch stream; it is the read-before-write
  table (RbwRec 32 B). The watch stream is `watch.bin` (WatchRec 48 B: range,
  flags, addr, pc, value, ic, proc — layouts in
  `emulators/qemu-a6700/tools/window_trace.c`). The E9789 record is corrected
  in place; E9792 carries the resolution.
- `--watch cp:ADDR+LEN:w` requires LEN as decimal or `0x`-hex (bare `1D0` is
  rejected). Gate-file addresses must be single lowercase hex tokens.
- bg-guard (pre-`/reload`) still blocks `python -` heredocs; the E9792 probes
  are files under `artifacts/a6700-boot/analysis/notes/e9773/scripts/`
  (`e9792_watch_probe.py`, `e9792_cov_window.py`, `e9792_edges_caller.py`,
  `e9792_rbw_sanity.py`, `e9792_rbw_dump.py`).

## 2026-12-11 (E9794, late entry for E9793): ad-hoc preset-line scanner

- bg-guard (pre-`/reload`) blocks shell `grep`/command text containing run-name
  or preset strings, so the E9793 preset scan was done with the file
  `artifacts/a6700-boot/analysis/notes/e9773/scripts/e9793_optscan.py` (a
  ~10-line scanner that prints lines matching `pnl` from the files passed as
  argv). It located the VPH_PNL / camv-sync `=on` preset lines in
  `tools/research/a6700_gate_run.py`. No project tool covers "find which
  preset passes a given cp option", hence the ad-hoc helper.

## 2026-12-11 (E9797): the option-manifest generator rejects the cp-front-media [contract] tag; cp-vph-line-frame waits for the next regeneration

- `emulators/qemu-a6700/options_manifest.py` allows only the group tags
  `model`, `stand-in`, `diagnostic`, `param`, `harness` (the first token of a
  property description). The `cp-front-media` description (introduced by
  `1aadf24`/E9789 without regenerating `a6700_options.json`) starts with
  `[contract]` - an invalid tag - so `python3 options_manifest.py` aborts with
  `unknown group tag(s) ['contract']` and the generator has been broken since
  E9789 (the committed manifest already lags the source). The E9797
  `cp-vph-line-frame` model (a valid `[model]` tag) therefore cannot enter the
  manifest this round. The `[contract]`->`[param]` fix touches another
  feature's property and needs a rebuild + re-run for source/binary/receipt
  consistency, so it is deferred to a dedicated round; `cp-vph-line-frame`
  enters the manifest at the next regeneration. The research-side consumers
  (`a6700_layout.option_groups`, `test_a6700_layout`) use synthetic fixtures,
  so the focused checks are unaffected.

## 2026-12-11 (E9799): the cp-front-media [contract] tag is fixed to [param]; the manifest regenerates

- Resolution of the E9797 entry: the single invalid tag `cp-front-media`
  (`[contract]`, the only bad tag in a scan of sony-a6700.c / sony-a6700-cp.c /
  a6700-layout.h: 105 + 61 + 1 tags) was changed to `[param]` in the emulators
  checkout; `options_manifest.py` then regenerates `a6700_options.json`
  (sony-a6700: 106 options, sony-a6700-cp: 62 options; `cp-front-media` -> param,
  `cp-vph-line-frame` -> model, entering the manifest as planned in E9797) and
  `--check` passes. The frozen rebuild `bins/tagfix-e9799-4066c806`
  (sha256 4066c806..., emulators d28b5af + the tag edit) carries `[param] E9789`
  in its strings; the consistency run e9799-c1 reproduces the e9797-c1 receipts.
- No new tool was needed; the recipe reused the saved `e9797_run.sh` with the
  QBIN swapped (`notes/e9799/scripts/e9799_c1_run.sh`).

## 2026-12-11 (E9800): no word-dump mode for a raw literal cluster; 20-line dumper written

- The E9800 CP-side check needed to read the literal cluster at cpapp-b.bin
  file offsets `0xCD1C30..0xCD2CB8` as 32-bit words to decide whether the
  `0x4B7` hits form a queue-registration table (they do not - a sorted ID data
  table). `a6700_disasm strings-at` reads NUL-terminated strings and words at
  one address but has no `--count`/range word-dump mode, and `a6700_binsearch`
  reports literal offsets without their contents. The gap was filled with
  `notes/e9800/scripts/e9800_literal_table.py` (struct.unpack over the range,
  path/base taken from `a6700_address_map`). A range word-dump subcommand
  would remove this friction class.
- Same-hour follow-up (E9800 addendum): the CP dispatcher probe needed a second
  range read (the words around the `0x10C77DC` pointer at `0xC2A4CC`); the same
  gap produced `notes/e9800/scripts/e9800_data_window.py` (center/span word
  dumper). Both helpers are the same missing project-tool capability.

## 2026-12-11 (E9801): no project tool validates an edited pi extension; jiti load-check script written

- The user asked for a round-boundary compaction hook in the pi-goal plugin
  (`~/.pi/agent/npm/node_modules/pi-goal/.pi/extensions/pi-goal/index.ts`). No
  repository tool covers validating an edited pi extension outside the host
  process, so `notes/e9801/scripts/check_pi_goal_extension.mjs` loads the edited
  file through the same jiti loader pi uses (with the renamed peer packages
  aliased) and checks the default factory still exports. Result: LOADED OK.

## 2026-12-12 (E9805)
- `a6700-ap-tasks`: the checked-in `target/release` binary predates the `--modules` option in
  `src/` (its `--help` lacks it); rebuild needed (`CARGO_TARGET_DIR=/tmp/... cargo build --release`
  to avoid drvfs-slow builds). Also `--store` must point at the store root (`~/a6700-store`), the
  tool appends `cosim/` itself. Documented in notes/e9805 §1; no repo change made.
- `a6700_gate_run --ap-opt` with a param-group machine option on a rung fork: refused by the
  pair-identity fence with a clear message (P-004 waives diagnostic-group only). Worked as intended;
  the cold route is the designed alternative. No friction beyond the discovery cost.
- Ghidra MCP on the shared instance: `get_functions` needs `program` when several programs are
  open; the osal_uipc.ko ioctl-dispatch blob has no created functions - decoded via
  `disassemble_bytes` instead. The gate-merge helper that built `e9805_ap_gates.txt` lives in
  `notes/e9805/scripts/` (a one-off shell pipeline, not committed tooling).

## 2026-12-12 (E9806)
- Machine-option combinations that are mutually exclusive (`cp-front-key` vs `cp-peer` vs `cp-link`)
  and properties missing from the pinned binary (`cp-front-media` vs `lensdet-1521a1ee`) surface only
  at QEMU startup (exit 40 refusal). A plan-time preflight in `a6700_gate_run` (check the requested
  option set against the pinned binary's property list and the known exclusion pairs before launch)
  would have saved two launches. Not implemented this round; noted here per the directive.
- `--sd-card` adds a CP machine contract (`cp-front-media`) silently; for lineages whose pinned
  binary predates the contract, the refusal arrives as a bare "Property ... not found" from QEMU.

## 2026-12-12 (E9807)
- `a6700_refs writes --built` (the register-built-offset boundary sweep) did not finish in 10+
  minutes on cpapp-b.bin (no output, CPU-bound); the plain direct-offset queries answer in ~0.04 s.
  A `--built` time guard or progress line would save the debugging round. Workaround used: caller
  scans via `a6700_refs who` + `a6700_binsearch consts` materialisation searches.
- `a6700_refs writes/reads` are blind to the getter pattern (`bl FUN_xxx` then `[r0,#off]`): base
  provenance is basic-block-local only. Fine as documented; the E9807 row needed the caller-side
  scan instead.
- `a6700_disasm disasm` needs `--space ghidra` for Ghidra VAs of cpapp-b.bin (default file space
  mis-decodes); `--cp` implies nothing about the space.
- Several CP functions (0xBF2EF2, 0xBF6808, 0xBF7268, 0xBF817C, 0xBF8252) have no Ghidra function
  entry (Ghidra analysis gaps) - `disassemble_function` 404s; `a6700_disasm --space ghidra` covers
  them.

## 2026-12-12 (E9808)
- `a6700_binsearch consts <val>` WITHOUT `--file`/`--cp` scans every ELF of the tree and exceeded
  the 120 s foreground limit (moved to background; the cpapp result never appeared in the log).
  With `--cp` the single-image scan answers in seconds. The default whole-tree mode is fine for
  qid hunts but slow for a single-constant probe; the help text should say which mode to use for
  cpapp-b.bin constants.
- `docs/map/sources/qemu-a6700.toml` claims are `[[claim]]` array-of-tables (`id`/`entities`/
  `status`/`text`/`evidence`), not a dict — an E9807-era patch note in the round summary called it
  "claim C9417 in the sources toml" without the shape; a dict-shaped patch broke the TOML and had
  to be reverted. Keep the ledger patch script next to the record.
- Ghidra `force_decompile` 404s on several cpapp entries with no function (0x131960, 0x55BEF4,
  0x55D218, 0x55BBA4 region): `a6700_disasm disasm --cp --space ghidra` covers them (already
  noted in the E9807 entry; recurring).

## 2026-12-12 (E9809)
- Gate file format: `a6700_gate_run` rejects a bare `ADDR name` line — the syntax is
  `NAME abs ADDR max=N` (the plugin error only says "kind must be 'abs' or 'rel'"). The format is
  visible in existing gate files (`e9804_probe_gates.txt`) but not in the tool help snippet.
- WSL runs: the repo venv `./venv/Scripts/python.exe` is a WINDOWS venv — invoking it from WSL
  interop makes path resolution Windows-side and the run fails with "QEMU binary not found" on a
  `C:\Users\...` path. WSL runs must use `/home/simon/venvs/bionz-x/bin/python` (see any
  `*.runspec.json` `python` field).
- `a6700_ram --store` on the symlinked Windows store path fails ("over \\wsl.localhost a symlinked
  store does not resolve"); pass the symlink TARGET root (`\\wsl.localhost\Debian\home\simon\
  a6700-xfs\store` — the tool appends `cosim` itself, so do not include it).
- Ghidra `list_data_items_by_xrefs` on RAM bytes in the 0x16EFxxx region returns 0 items (no data
  items); byte-level index bytes must be found via the decompiler's global names or
  `a6700_binsearch` construction sites. Address-digit transposition (0x16EFDBB vs 0x16EFDDB)
  wasted one binsearch round — copy addresses from the decompiler output, not from memory.

## 2026-12-12 (E9810)
- No project tool covers a **multi-image constant-construction scan over the AP rootfs**:
  `a6700_binsearch consts` is cpapp-scoped (`--cp`), so the AP-side negatives (av-cam.bin Thumb
  movw/movt, AP kmods aarch64 adrp+add, 254 AP userland files) needed ad-hoc capstone scripts
  (`notes/e9810/scripts/e9810_ap_const_scan.py` + inline lib/bin variant). A
  `a6700_binsearch consts --file <rootfs-glob> --arch thumb|arm64` mode would close this.
- `frontier_check` requires `evidence_against` non-empty on a `refuted` row AND an existing
  `docs/evidence/<id>-*.md` for every cited record - patch order matters: write the evidence
  record before flipping the status.
- TOML basic strings again: a patch addition containing raw `"` inside an `owner_note` broke the
  file (twice this round - second time because the offending text was split across source lines in
  the patch script and the one-line replacement missed). Keep patch-script literals quote-free or
  escape them; `git checkout --` + rerun is the recovery.

## 2026-12-12 (E9811)
- **BSS pointer words defeat image scans**: `0x16EFxxxx` globals live past cpapp-b.bin EOF
  (0x11102B8), so data-word scans and refs reads find nothing for `[0x16EF8D0]` etc. Use the
  decompiler's global names + `a6700_ram` rung reads instead; `a6700_refs reads/writes --offset`
  only matches immediate-offset accesses with proven bases (0 sites for BSS globals).
- The radix-tree walk in `FUN_00BCF53A` indexes `(qid & 0x7FFF) >> 9` / `(qid & 0x1FF) >> 6` /
  `qid & 7` — first-pass arithmetic grabbed the wrong level (read 0x01CF7AD0 as level-2 instead
  of `level1[4]`). Re-derive from the decompiler expression each time; the entry found this way
  still needs the decompiler's field map for semantics.
- Ghidra `force_decompile` returns `{content:[{type:text,text:json}]}` through the MCP wrapper —
  parse `JSON.parse(r.content[0].text).decompiled`; a bare string slice shows `[object Object]`.
