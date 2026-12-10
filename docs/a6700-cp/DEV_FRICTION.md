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

Next free id: F-176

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

### F-175 Rung load refused with only an AP identity digest; the cause (eMMC base path) is not named
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-10 E9732: `a6700_gate_run --rung f085-e81501` (with `--like e9676-g1`, then `--preset f085-head`) was refused with `ap_identity_sha256: '13d0..' -> '111d..'` only. A hand diff of the rung's `ap/<tag>.manifest.json` identity against `a6700_run.ap_snapshot_identity` showed the cause: the rung was saved with the eMMC base under the WSL inputs folder, the run used the checkout copy (`backing/path`, `backing/mtime_ns`). `A6700_EMMC=<rung path>` fixed it. A third attempt failed with `--budget ends at or before the rung epoch` because `--budget` is guest seconds, absolute. Cost: 5 turns.
- Idea: on an `ap_identity_sha256` mismatch, diff the rung's AP manifest identity against the current one and print the differing keys, plus the `A6700_EMMC` hint when `backing/*` differs (the preflight already has this hint for the size-mtime policy); `--budget` help says "absolute guest seconds; must exceed the rung epoch / 1000".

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

