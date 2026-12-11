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

Next free id: F-235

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

### F-177 CP addresses are "not in the map" for `knowledge_map query` and `cpmap_query`
- Type: improvement
- Category: docs/map
- Status: proposed
- Occurrences:
  - 2026-12-10 E9750 (E9746, E9747 notes): `knowledge_map query 0x1C0EF0 / 0x1BE66C / 0x1CBD5C / 0x68EE1E / 0x1D3CF4` and `cpmap_query 0x1BE66C 0x1C0EF0` all print "No map entry"; the only CP names are in `docs/map/annotations/cp.toml`. Cost: two wasted calls per agent.
- Idea: when the address is a CP address, fall back to the ledger (`annotations export cp`) and print the ledger name, or say "no map entry; see the ledger".

### F-187 Unique byte signatures for gates are built by an ad-hoc script
- Type: improvement
- Category: ad-hoc-tool
- Status: partly done; open: AP ELF addresses and `a6700_gate_run --signature`
- Occurrences:
  - 2026-12-10 E9755 (E9749): the 24-byte entry window of AP functions is not unique, so a notes script walked forward to a unique window.
- Idea: Open: `a6700-cpdump sig` exists, but for AP ELF files the Ghidra-to-ELF `--delta` is passed by hand (no address-map table), and `a6700_gate_run` has no `--signature` flag.

### F-192 Timer and event-unit registers are read one helper call at a time
- Type: improvement
- Category: turn-sink
- Status: open (repeated `--cp` ranges and `--mmio` exist)
- Occurrences:
  - 2026-12-10 E9767: reading three event units, two slot tables and the MTG generators at two rungs took about 10 `a6700_ram` calls with hand-made scripts.
- Idea: Open: named register views (`a6700_ram --rung R --cp-view evr|mtg`: channels, timers, MTG generators by name with on/off and period). Blocked on firmware register-name tables that are not in the repo.

### F-198 Byte fields and register-offset stores are invisible to the refs index
- Type: improvement
- Category: tooling
- Status: partly done; open: refs index for `movw` + register-offset stores
- Occurrences:
  - 2026-12-10 E9768/E9769: the real store was `strb r, [base, rOff]` with the offset from `movw`, which `a6700_refs writes` does not index; found with an ad-hoc scan (about 6 turns).
- Idea: Open: index `movw #imm` + register-offset load/store pairs as field accesses in `a6700_refs`. Done: byte-exact writers via `writers.bin` and a `who-wrote` warning when the last store does not cover the asked byte.

### F-201 Message-queue id to owner lookup: remaining parts
- Type: improvement
- Category: turn-sink
- Status: partly done; open: automatic image set and join to the waiting task
- Occurrences:
  - 2026-12-10 E9770, E9771: queue ownership took about 15 and about 40 turns; the owner was an image no search set contained.
- Idea: Open: `a6700-trace qid` decodes the id and scans only the images passed by hand (`--thumb`/`--a64`); it needs an automatic set of every code image the AP runs (rootfs, kernel modules, `vmlinux.bin`, `av-cam.bin`) and a join to the task that waits on the queue (`a6700_cp_waits` does the join today).

### F-205 Notes script kcalls.py (E9771) should become a shared tool
- Type: improvement
- Category: ad-hoc-tool
- Status: partly done; open: kernel-module callers with constant queue ids
- Occurrences:
  - 2026-12-10 E9771 `notes/e9771/scripts/kcalls.py`: every OSAL send / receive / register call of each kernel module with its constant queue id.
- Idea: Open: `a6700-trace qid --kernel-callers` (part of F-201). Done: `a6700-linklog` replaces the `probe_cmp2.sh` / `p34k.sh` half.

### F-207 `a6700-trace chain` stops at getters (rest of the chain tool)
- Type: improvement
- Category: missing-tool
- Status: partly done; open: getter hop and a real-rung run
- Occurrences:
  - 2026-12-10 E9772: nine hops from the mode-sequencer response word to the Backup item were done by hand.
- Idea: Open: (1) a getter hop (`movw`/`movt`/`bx lr` returns the object address) is not followed; (2) a real-rung run of `chain` (tested on constructed tables only). Done: r0..r3 at Backup/receive stops (needs `insn.bin`).

### F-212 `a6700_binsearch consts` whole-root scan exceeds the foreground limit; `--file`/`--arch` error text
- Type: improvement
- Category: tooling
- Status: partly done; open: binsearch whole-root speed and error text
- Occurrences:
  - 2026-12-10 E9773: `consts <c> --root usr_full` runs past 300 s foreground; a positional file argument or a raw file without `--arch` fails only after the loop ran (three wasted invocations).
- Idea: Open: progress/`--jobs` note or background expectation in the tool help for whole-root scans; in the error text suggest the `--file`/`--arch` spelling. Done: `a6700_refs writes --json` records now carry value fields.

### F-216 `a6700_binsearch consts` whole-tree scan takes minutes
- Type: improvement
- Category: tooling
- Status: partly done; open: whole-tree engine speed
- Occurrences:
  - 2026-12-11 E9780, 2026-12-12 E9808: whole-tree sweeps take more than 300 s per id; single-image `--cp` answers in seconds.
- Idea: Open: make the whole-tree engine faster (default `--engine auto` already uses Rust). Done: per-mode cost in the help, partial rows behind `--partial`.

### F-232 Stand-in ring-slot injection: no per-scan ring-index dump
- Type: improvement
- Category: tooling
- Status: partly done; open: per-scan index dump (needs a PC hook in the machine)
- Occurrences:
  - 2026-12-11 E9813: root-causing a negative stand-in result took a disasm, a rung read and a scatter inversion; no log shows the ring index pair or the computed slot address at each scan.
- Idea: Open: a gated (default-off) CP machine log of the ring index pair and computed slot address at each ring scan, which needs a PC hook. Until then use an `a6700_gate_run` gate at `0xBD25AE` with `regs`/`deref`. Done: the fire-time state is in the E9815 stand-in log.

