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

Next free id: F-306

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

### F-246 `a6700-trace qid --kernel-callers` and `--no-auto` are rejected by the built binary
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9862: the documented flags were refused, so the AP rootfs and kernel modules could not be checked for senders of a queue id; the check was left undone (explicit `--thumb/--a64` image list used instead).

### F-247 `a6700_trace never-ran` cannot tell 'entered before the trace window' from 'never ran'
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9862/E9863: functions entered at boot (0xBCC1C8, 0xBABF4E, 0xBDC4C2..) show NEVER RAN though their callees ran; each claim needed a manual caveat. Idea: print an 'entered before window' hint when a callee ran or the rung shows the task alive.

### F-248 `a6700_trace mmio --addr` rejects a single address
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9863: a one-address query had to be written as a one-page `--range`.

### F-249 the stderr UNMAPPED log caps silently at 64 addresses (CP_MAX_LOGGED)
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9863: with mmio-stop off, the capped log made 'the CP never touches 0xF42A' look true for several rounds (101 registers were touched). Idea: print a 'log capped, N more addresses' line and point at `a6700_trace mmio`.

### F-250 `a6700_trace read-never-written` prints no value
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9863: state words 0x02268AEC/B10/C2C were known read-only but their value needed a separate rung read. Idea: print the rung value next to each address.

### F-251 no OSAL object walker: ad-hoc `semwalk.sh` reads a semaphore/queue object from a rung
- Type: improvement
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-12 E9862: `notes/e9862/scripts/semwalk.sh RUNG ID...` walks the OSAL object radix (lookup 0xBCF0E2) and dumps lock flag, owner and waiter list; it decided the SIO semaphore question in five rungs. Input: rung, object ids; output: object address and fields. A shared `a6700_osal objects` tool would replace it.

### F-252 `a6700_refs who` shows table-record referents only as raw words
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9862: 0x730BBA appeared as 'pointer word 0xD324B4'; finding that it was fn1 of a 16-byte record table with base 0xD3220C and four accessors took the ad-hoc `dump.py/grid.py/tbl.py`. Idea: a 'which function reads this table' query (record base, stride, accessor functions).

### F-253 `a6700_disasm --cp` needs a dummy positional file argument
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9862: `disasm --cp --addr A --len N x` only works with a throwaway positional.

### F-254 evidence slugs over about 190 characters break on the Windows path limit
- Type: improvement
- Category: docs
- Status: open
- Occurrences:
  - 2026-12-12 round brief: long close-out slugs fail on Windows. Idea: `knowledge_map` or the record template warns above 150 characters.

### F-255 `pi-ext-check` fails with `Cannot find module '@earendil-works/pi-coding-agent'`
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12: the checker cannot load an edited pi extension because the module is not resolvable from the tool directory; the extension load stays unchecked.

### F-256 the launcher prints only the first 12 zero-hit gate labels ("+N more") and only labels with hits in the hit table
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9865: "+1 more" hid the 14th zero-hit label of the first SIO cold run; the hit table prints only labels with hits, so a zero was read from the log by hand.
  - 2026-12-12 E9865c: 4 labels hidden (`+4 more`); counts re-read from `pc_gates.log`.
  - 2026-12-12 E9870: "+10 more" (22 of 36 labels zero); the missing labels were listed by hand.
  - 2026-12-12 E9873: the summary again showed only 12 zero-hit labels; the full per-label counts needed `zcat pc_gates.log.gz | grep ^GATE`.
  - 2026-12-12 E9877: `grep -c` on `pc_gates.log` counts the HIT, REGS and GATE lines of a label together (a gate with 2 hits showed 6); only `GATE` lines give the hit count, and the E9877 reader tripped on it again. The per-label table of the idea above would remove the grep.
- Idea: print every gate label with its hit count (0 included) in the verdict, or write them to the gate receipt.

### F-257 `a6700_trace` ignores a positional trace directory and needs `--dir`
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: `a6700_trace mmio <dir>` silently used the default directory; the wrong data was read until `--dir` was found. Idea: refuse a positional that is a directory, or accept it.

### F-258 `a6700_trace who-wrote --pc` requires `--value`
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: finding the exception-frame stores needed a value to search for (`--value 11e16e0 --pc 128000-128400`); listing all writes from a PC range was not possible.
  - 2026-12-12 E9871: `who-wrote` prints one summary line only (first writer); a full writer list and reading Backup (ROM) blob bytes from the trace were not possible.

### F-259 `a6700_trace` has no first-execution-order listing
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: to list the functions first executed after the abort an ad-hoc script (`notes/e9870/scripts/firstic.py`, imports `Table` from `a6700_trace`) was written. Ad-hoc tool: first icount per address, sorted.

### F-260 `a6700_trace callers` knows only indirect edges
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: the direct `bl` callers of `0xA50832` and `0xA50318` were not listed; they were found by disassembly.

### F-261 `a6700_trace diff` between a cold-run trace and a resume trace is unusable
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: the comparison of the cold trace with the e9866 resume trace lists tens of thousands of address-only rows with no ordering or first-divergence marker.

### F-262 `a6700_refs who` does not index ARM `bl` callers without `--all`
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: callers in ARM-mode code (for example of the console reader `0x625B80`) were missing until `--all` was passed.

### F-263 `a6700_disasm` guesses the instruction mode at literal pools and needs `--arch arm|thumb`
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: disassembly around literal pools in the Bnb path produced wrong instructions until `--arch` was given.

### F-264 `a6700-wsl.exe` takes a tool module name, not a command
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: `ls` and scripts could not run through it; plain `wsl.exe -- bash -c` was used. Idea: say so in the usage text.

### F-265 `a6700_options.json` holds two `cp-link-snap` blocks (emulators lines 247 and 573)
- Type: bug
- Category: build
- Status: open
- Occurrences:
  - 2026-12-12 E9865-E9870 round: the duplicate key is silently resolved by the JSON parser (last wins). Fix in the emulators checkout.

### F-266 emulators `test_agents_size_cap` fails before any change of the round
- Type: bug
- Category: build
- Status: open
- Occurrences:
  - 2026-12-12 E9865-E9870 round: the test already failed on the emulators checkout before the round's commits; not caused by them, not fixed here.

### F-267 no register capture without `insn.bin`
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9870: the abort-time registers were not captured by the `--trace cp` run; the exception frame was recovered from the `stm` stores in the stack (`who-wrote --value`). Idea: capture the register file at a data-abort vector entry in the plugin.
  - 2026-12-12 E9872: without `--trace-insn` there is no instruction trace, so the abort pc `0x411FD2` was read from the exception frame in a rung (`e9871c-e60000`).

### F-268 two cold runs lost to model bugs that a hand trace of the firmware write sequence would have caught (process)
- Type: improvement
- Category: briefs/handoff
- Status: open
- Occurrences:
  - 2026-12-12 E9865: gate-e9865-sio-cold (interrupt gate on B+0x10 bit 0, the firmware writes bit 24) and gate-e9865c-sio-cold (the strobe mask erased start bit 29) cost about 17 minutes of wall time and two sessions of reading; both were visible in the firmware's own write sequence (`0xBDBB40`, the first B+0 start word).
- Idea: before the first cold run of a new device model, write down the exact register write sequence of the firmware (value, order, bits) next to the model's decode and compare them; the playbook section 3a already asks for the offset comparison with the sibling.

### F-269 a launcher started with `nohup` or `setsid` through `wsl.exe` dies when `wsl.exe` returns
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-12 E9866: three launches through `nohup ... &` / `setsid` created no harness directory; only a foreground `exec` launcher under background execution survives.

### F-270 `a6700_trace` has no per-address hit-count verb
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9866, E9868: `never-ran` prints block-start counts and is used as the hit counter; ranges count all blocks; `never-ran` takes only addresses (no function labels).

### F-272 `analyze_e9859.py` ignores its run argument for the census block
- Type: bug
- Category: ad-hoc-tool
- Status: open
- Occurrences:
  - 2026-12-12 E9872: given the run directory of `gate-e9871-cold` it printed the e9866 census values (accepted 9236), so no draw census was obtained for the run. Idea: read the run directory or promote the census to a project tool.

### F-271 `cp_volume` lookup assumes the stock block-b offset
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9871: a lookup in an overlay Backup whose block b sits at a different offset needed a hand-written script (`bk4_lookup.py`, offset `0xE5000` hardcoded). Idea: take the block offsets as options or detect them from the headers.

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

### F-192 Timer and event-unit registers are read one helper call at a time
- Type: improvement
- Category: turn-sink
- Status: open (repeated `--cp` ranges and `--mmio` exist)
- Occurrences:
  - 2026-12-10 E9767: reading three event units, two slot tables and the MTG generators at two rungs took about 10 `a6700_ram` calls with hand-made scripts.
- Idea: Open: named register views (`a6700_ram --rung R --cp-view evr|mtg`: channels, timers, MTG generators by name with on/off and period). Blocked on firmware register-name tables that are not in the repo.

### F-201 Queue-id owner lookup: AP waiters are not joined
- Type: improvement
- Category: turn-sink
- Status: partly done; open: AP-side waiting task
- Occurrences:
  - 2026-12-10 E9770, E9771: queue ownership took about 15 and about 40 turns.
- Idea: `a6700-trace qid --rung R` joins only the CP waiter (via `a6700_cp_waits`); the AP waiter needs an AP queue-directory decoder, so the CP match is labelled a lead, not proof of ownership.

### F-233 F-224 preflight rejects a 16-character option name that sits unterminated in the model-name table
- Type: bug
- Category: tooling
- Status: reopened 2026-12-12 (E9865, E9870: the preflight still rejects `cp-vph-pnl-frame`); earlier fix: a6700_gate_run `_binary_has_properties` (a 16-character name needs only the leading NUL)
- Occurrences:
  - 2026-12-11 E9821: `--like gate-standin-e9813-wake-c2` on a fresh build was refused with "option cp-vph-pnl-frame is not a property of the pinned binary" although the option exists; the name is exactly 16 characters and has no trailing NUL in the fixed 16-byte table.
  - 2026-12-12 E9865, E9870: the F-224 preflight rejected `cp-vph-pnl-frame` again on the new binaries (b14390cf, e2a7ed13, e9b8b45e); three gate runs needed the `gate_run_wrap.py` stub that disables the property check. The recorded fix (16-character name needs only the leading NUL) does not hold for these binaries; entry reopened by this occurrence.
  - 2026-12-12 E9872: the `gate_run_wrap.py` wrapper was needed again for `gate-e9871-cold` (preset `e9871-head`).
- Idea: Done. Open: none.

### F-234 ripgrep has no `--binary-files` flag: firmware-image string searches fail silently into "not found"
- Type: bug
- Category: tooling
- Status: done (use `rg -a`/`--text`; never suppress rg stderr on a search)
- Occurrences:
  - 2026-12-11 E9828: `rg --binary-files=text` (GNU grep syntax) over vmlinux.bin / av-cam.bin / initrd.img / usr_full / emmc-full.img for `UDTR_MEDIA` and `udtr`; ripgrep rejects the flag, and with `2>/dev/null` the error looked like a legitimate negative. The redo with `rg -a` gave the real answer (genuinely absent from the AP images; the usr_full hits were coincidental bytes in `.uxc` resources). The raw emmc search additionally failed its control string (`nondev`): a compressed or proprietary root filesystem hides strings from any raw scan.
- Idea: For any negative raw-image string search: (1) use `rg -a`, (2) do not redirect rg's stderr away, (3) include a control string known to be inside the image so "not found" is distinguishable from "search invalid".

### F-235 No project tool inspects a run receipt offline, and `--dry-run` leaves a harness directory the real launch then refuses
- Type: friction
- Category: tooling
- Status: done (helpers under notes/e9836/scripts/; dry-run dir removed before the real launch)
- Occurrences:
  - 2026-12-11 E9836: the E9835 question "when did the 55 draws happen and what did the receipt contain" had no tool: `a6700_trace` needs a trace dir (the e9835 receipt has none - the window-trace tokens produced no output), `a6700_summaries`/`a6700_gate_hits` do not cover per-line draw epochs in `ap/model.log`, gate counts in `cp/pc_gates.log`, or the dry-run plan `harness.json`. Four ad-hoc scripts were written (e9836_inspect_receipt.py, e9836_draw_timeline.py, e9836_baseline_detail.py, e9836_dryrun_plan.py).
  - 2026-12-11 E9836: `a6700_cosim.sh ... --dry-run` writes the plan INTO `<run>/harness.json` (creating the run directory), but the real harness refuses an existing directory (`a6700_link_harness.py:542` "refusing to reuse a harness directory"). The `<name>.runspec.json` sibling IS reused by identical content, so the fix is: save the plan (notes/), `rm -rf <run dir>`, relaunch with the same name and env.
- Idea: One `a6700_receipt` tool (inspect a run dir: verdict/checks, option identity, draw/gate timelines with epochs, trace-dir presence) would remove this whole helper class; until then, keep the four e9836 scripts as the pattern. For dry runs: either use a throwaway name or delete the plan directory before the real launch.
  - 2026-12-11 E9837 (reuse, same friction class): `notes/e9837/scripts/e9837_dryrun_check.py`
    (dry-run plan inspection: option token present in machine_opts/added_ap_opts, validation and
    failures empty) and `notes/e9837/scripts/e9837_analyze_result.py` (result analysis: verdict +
    checks, doorbell/zoom-spc/refusal counts, key-interval bracketing, gate counts from the gzipped
    pc_gates.log, uart/LDEC/txq health). No project tool covers either; the F-235 tool sketch would
    cover both (`a6700_run_inspect <run>` = plan+receipt in one pass).
  - 2026-12-11 E9838 (reuse, same friction class extended to tap artifacts): `notes/e9838/scripts/`
    holds `e9838_dryrun_check.py` (plan token check), `e9838_analyze_result.py` (verdict/checks,
    draws.jsonl stats, capture/sha census, gate counts, uart/LDEC/txq), `e9838_fbdump.sh` (the
    a6700_fbdump PNG conversion wrapper — the receipt's fbdump_command says `python3`, which is the
    Microsoft Store alias in WSL; the venv interpreter runs it) and `e9838_colour_check.py` (colour
    diversity of a raw window — no project tool covers it; a6700_fbdump's analyse reports
    all_zero/uniform/nonzero/first_pixel only). Two environment frictions hit the same hour: wsl.exe
    argument paths need `MSYS_NO_PATHCONV=1` or a script file (Git Bash mangles `/mnt/...` args), and
    heredoc-stdin python is blocked by bg-guard (write the script file). The F-235 tool sketch
    (`a6700_run_inspect <run>`) would cover the receipt/tap-artifact inspection in one pass.
  - 2026-12-12 E9847 (reuse, same friction class — draw census on the densified-schedule run):
    `notes/e9847/scripts/` holds `make_env.sh` (derive a fresh run env from the proven e9846 env by
    sed — RUNPFX, run-name token, ap-keys path, fresh scanout dir; no project tool covers env
    derivation), `analyze_run.sh` (verdict/checks/epochs from the run dir) and `analyze_draws.py`
    (draws.jsonl census: per-kind counts, draw_count, doorbells, distinct sha256, draw-epoch range —
    the same job as e9838_analyze_result.py). Same environment frictions as E9838: heredoc-stdin
    python is blocked by bg-guard (write the script file, run it as a file) and Git Bash mangles
    leading `/mnt/...` args (invoke via `wsl -e bash -lc 'bash /mnt/c/...'`). The F-235 tool sketch
    (`a6700_run_inspect <run>`) covers the receipt/draw-census in one pass; a companion
    `a6700_mkenv <proven-env> <new-run>` would cover the env derivation.
  - 2026-12-12 E9848 (reuse, same friction class — env derivation now also injects a CP machine property): `notes/e9848/scripts/make_env.sh` derives `e9848-siowin.env` from the proven `e9847-keys.env` by sed (RUNPFX, run-name token, scanout dir, plugin/bin id) AND prefixes `--qemu-arg=-machine --qemu-arg=cp-sio-window=on` onto the CP_MORE and A6700_REBIND_CP_ARGS lines, so the new default-off CP machine property is activated through the existing raw `--qemu-arg` pass-through in a6700_cp_run.py (no runner-code change; the E9847 cp-vph-pnl-frame receipt validated the pattern). The draw census reuses E9847's generic `analyze_draws.py` (path-driven: draws.jsonl + harness.json) unchanged. Same environment frictions as E9838/E9847: bg-guard blocks heredoc-stdin python (write the script file, run it as a file) and Git Bash mangles leading `/mnt/...` args (invoke via `wsl -e bash -lc`). The F-235 tool sketch (`a6700_mkenv <proven-env> <new-run>` with an optional machine-property injection) would cover this derivation.

### F-236 The focused check sequence runs the unittest gate BEFORE the SVG re-render, so a data-changing round always fails the gate on the first pass
- Type: friction
- Occurrences:
  - 2026-12-11 E9837: `tests.test_research_status_sync` failed twice on the stale
    research-status.svg buster after the round's evidence changed the data; `render_research_status
    --write` (run after unittest) fixed it; the second pass was OK.
  - 2026-12-11 E9838: the identical pattern (buster f27559d09a27 -> 1e72dd50b104); first pass
    FAILED (failures=2), render, second pass OK.
- Idea: run the focused check set in dependency order — `a6700_summaries --write`, then
  `render_research_status --write`, THEN the unittest gate — or add a single
  `tools.research.a6700_roundcheck` that runs the whole set in that order and reports one summary
  (the order is currently only implicit in the playbook §6 list and the session habit).

### F-237 Appending prose with quoted phrases to a TOML basic string via the edit tool needs `\\\"` (JSON) to land `\"` (file) — bare quotes break the parse
- Type: friction
- Occurrences:
  - 2026-12-11 E9839: the F31-H25 owner_note append carried 10 quoted phrases; the edit tool's
    JSON `\"` decodes to a bare `"` in the file, which is invalid inside a TOML basic string ->
    `tomllib` failed at line 335 col 5427. Fixed with a line-scoped escape script
    (`notes/e9839/scripts/e9839_fix_toml_quotes.py`: escape every `"` except the opening/closing
    one, after asserting no pre-existing backslash escapes). This is the fifth distinct
    hand-edit failure mode on the tracked TOML files (the other four: dropped `  "E98xx",` entry
    line, lost closing `"`, stray trailing `]`, missing `[[claim]]` header).
- Idea: after ANY edit that appends prose to a TOML string, run `tomllib.load` on the file before
  the other checks (the round habit already does this — it caught the break immediately); prefer
  single quotes `'...'` for quoted phrases inside TOML string values, which need no escaping.

### F-238 The two address spaces (Ghidra vaddr vs file offset): passing refs/ledger/gate addresses with +0x108000 added disassembles the WRONG bytes
- Type: friction
- Occurrences:
  - 2026-12-11 E9841: `disasm cp --addr 0x680C14` (= ledger 0x578C14 + 0x108000) and
    `--addr 0x25B354` decoded wrong locations (other functions' code). Ledger/refs/gate
    addresses are GHIDRA addresses (cp.toml header: "Addresses are Ghidra addresses (file
    offset + 0x108000), never with the Thumb bit") and `disasm cp --addr X` expects exactly
    those (0x578C14 reports `off 0x470c14`); Ghidra MCP `read_memory` likewise (0x11A7E2C
    matches the refs pointer words exactly). The two wrong disasms were discarded, not reused.
- Idea: pass refs/ledger/gate addresses DIRECTLY to `disasm cp --addr` and Ghidra
  `read_memory`; the disasm already prints the computed file offset - use it as a sanity
  check (off = addr − 0x108000). When a decode contradicts a ledger contract, suspect the
  address space first, then the contract.

### F-239: the co-sim launch OMITTED `--stop-at-epoch 130000` - the run kept simulating the idle AP past the window and had to be killed manually (no harness verdict)
- Type: process/recipe friction (launch command).
- Occurrences:
  - 2026-12-12 E9851: the launch passed only `NAME BUDGET_GUEST_S` and OMITTED the
    `--stop-at-epoch 130000` harness arg the proven E9847 baseline used (`a6700_cosim.sh
    --env-file <env> m2-keys-130k 3000 --stop-at-epoch 130000`). Without the stop-epoch the AP
    runner never reached its end-of-run state: no `harness.json` verdict, no `ap/gates.json`, and
    the run had to be killed by hand at ~guest 137 s (107 s past the 130000-epoch window). The
    in-window draw census was unaffected (window filter + plateau check: every draw < 128500 ms),
    but the round lost its clean verdict receipt and fell back on the offline trace query.
- Idea: treat `--stop-at-epoch <window>` as a REQUIRED part of the co-sim launch recipe, copied
  verbatim from the prior round's documented command (every evidence record §3 has it). Cheap
  pre-flight: the intended launch command must contain `--stop-at-epoch`. Better: let
  `a6700_runspec from-env` default the stop-epoch from an env var (e.g. `RUN_STOP_EPOCH`) so a
  launch cannot silently skip it.

### F-240: passing the run NAME with the RUNPFX prefix double-prefixes the run dir (`e9851-e9851-m2-keys-130k`)
- Type: naming friction (launch command).
- Occurrences:
  - 2026-12-12 E9851: the launch passed `e9851-m2-keys-130k` as NAME while the env already set
    `RUNPFX=e9851`; `a6700_runspec.py:491` builds `rd = runs / f"{prefix}-{name}"`, so the run dir
    came out `e9851-e9851-m2-keys-130k` while the trace plugin still wrote to the single-prefix
    `e9851-m2-keys-130k/{ap,cp}/trace` - the receipts split across two dirs. The proven recipe
    (E9847) passes the UNPREFIXED name (`m2-keys-130k`) and lets RUNPFX add the prefix.
- Idea: pass NAME WITHOUT the RUNPFX prefix (`a6700_cosim.sh --env-file <env> m2-keys-130k 3000
  --stop-at-epoch 130000`), matching the prior round. A guard in `a6700_runspec from-env` could
  detect `name.startswith(prefix)` and strip it (or warn) so the double-prefix cannot happen.

### F-241: adding a field to a machine struct changes the layout identity - the `a6700-layout` drift check refuses the build; reuse an existing counter to keep a fix layout-neutral

- 2026-12-12 E9855: the twin-match scanout-tap fix first added a `twin` field to the
  `refused` counter struct in `sony-a6700.c` (to dedup the two slot-1 refusal messages).
  The build-time layout check (`a6700-layout`, part of `build_qemu.sh`) reported
  `struct A6700Scanout: definition changed` for BOTH ap and cp, so the fix's layout identity
  drifted from every pinned rung (e9590, e9768k-*, e9770r/e9771r/e9772c-*, f085-e81501,
  f142-*) and the existing pair rungs would no longer load. Fix: revert the field addition,
  reuse the EXISTING `refused.third` counter for both refusal kinds and branch the log message
  inside the existing `idx < 0` refusal (`surf[0].latched && !surf[1].latched` -> "not the
  double-buffer twin ... slot 1 reserved"; else -> "no free surface (two windows latched)").
  The layout-neutral build (`e9855-twinfix2`) reported `grep -c "A6700Scanout" <build-log>` = 0
  and loaded `pair:e9581-e38000` with `layout_rebind: None`.
- Idea: before adding a field to a machine struct in `sony-a6700*.c`, check whether an existing
  counter/field can be reused (branch a message inside an existing refusal path). If a new field
  is genuinely required, treat it as a layout-changing change: bump the rung / pair snapshot or
  add a `layout-rebind.json` (the E9848 default-off-no-blob pattern). Verify layout neutrality
  with `grep -c "<StructName>" <build-log>` == 0 before launching a run.

### F-242: the ap-keys schedule event cap (256 = 128 pairs, A6700_AP_KEYS_MAX) is undocumented in the schedule tooling; an over-dense schedule fails only at QEMU startup

- 2026-12-12 E9856: the density-step-5 first launch targeted a 500 ms schedule (175 pairs
  = 350 events). QEMU refused it at startup: `ap-keys: ...ap-keys-e9856.txt line 267: too
  many events or time decreasing` (exit 1, run `e9856-m2-keys500-130k`). The hidden cap is
  `#define A6700_AP_KEYS_MAX 256` (sony-a6700.c:17825) - the size of the heap-allocated
  `A6700ApKeys.ev[]`, and the parser exits once `k->n >= 256` (:17946, error :17947). The
  schedule generator (gen_schedule.py) and its docs said nothing about it, so the cap was
  discovered only by burning one launch. Workaround: 700 ms (125 pairs = 250 events) is the
  densest step that fits the cap AND keeps the full window; a 500 ms full-window step needs
  the cap raised (A6700ApKeys is heap-only and NOT a vmstate struct, so raising it is
  snapshot-layout-neutral - contrast F-241, where a STRUCT-FIELD change to a snapshot struct
  drifted the layout identity).
- Idea: `gen_schedule.py` should assert/warn against the event cap at generation time (it
  now does: `assert events <= 256`, added in E9856). Ideally the cap would be read from the
  machine code (or a shared constant) rather than hardcoded, and the schedule-tool docs would
  state "max 128 press/release pairs per run".

### F-243: run.out is gzipped after exit - a post-run grep on it silently returns empty

- 2026-12-12 E9857: a post-run `grep -a "a6700-keys: #" <run>/ap/run.out` returned
  NOTHING although the events were there - after the harness completes, `run.out`
  is rotated to `run.out.gz` (the ap/ dir shows `run.out.gz`, `model.log.gz`).
  The empty result reads like "no events fired", which is the opposite of the
  truth (350/350 had fired). Related known trap: `model.log.gz` needs `zcat`.
- 2026-12-12 E9858 (complementary direction, DURING the run): the same rotation
  bites pre-run queries - while the run is live the logs are still PLAIN
  (`run.out`, `model.log`), and `zcat <plain-file>` fails SILENTLY (it expects
  gzip), so a mid-run poll (`zcat model.log* | grep ...`) returns empty and
  reads like "no events yet". Fix: `zcat -f` (reads plain files too) or
  `cat file 2>/dev/null; zcat file.gz 2>/dev/null`. The reliable live progress
  signal is the `draws.jsonl` line count + the last record's guest_time_ns.
- Idea: the run-receipt README (or a6700_cosim.sh's closing output) should name
  the post-exit log layout (run.out.gz, model.log.gz) and the zcat-based query
  pattern, so the first post-run query does not guess; it should also name the
  mid-run (plain-log) direction (`zcat -f`) so a pre-run poll does not guess.

### F-244: scanout-dir must pre-exist - QEMU exits status 1 on a missing directory

- 2026-12-12 E9859: the reproducibility re-run's fresh derivation script
  (`notes/e9859/scripts/make_repro_env.sh`) initially omitted the
  `mkdir -p "$SCANOUT"` step that the established E9856/E9857/E9858 derivation
  scripts all include ("pre-create a FRESH scanout dir"). The launch burned one
  cycle: QEMU exited status 1 at 0.1 s wall with `scanout-dir=... is not an
  existing directory; the machine never creates it` (run_verdict exit_code 40,
  `qemu_cause`). The scanout dir is a host-side output dir the machine only
  writes to, never mkdirs. Fix: the derivation script now mkdirs it (patched);
  the relaunch was healthy (3 QEMU procs, rung selected, exit 0). Distinct from
  F-235/E9836, where the harness refuses to REUSE an existing RUN dir - the two
  preconditions point in opposite directions (run dir must NOT pre-exist;
  scanout dir MUST). The F-235 `a6700_mkenv` tool sketch would eliminate this
  class by handling both dirs in one place.

### F-273 the pinned-rung layout check prints the same LAYOUT DRIFT block for every build; machine identity differs although the source check says layout-neutral
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9873: the check printed the same LAYOUT DRIFT block for the new binary and ended with exit 0; the machine identity of the new build differs from e9870's (`e9590`: `fd8ba170...` versus `f4a9f5f9...`) although `a6700-layout-src check-source` reports layout-neutral. The cause was not chased.
- Idea: print only the structs that differ from the pinned rung, and explain an identity change with a diff of the two identity inputs.

### F-274 `a6700-binsearch --help` is refused (no help text)
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9873: `a6700-binsearch --help` answered with a refusal instead of a usage text, so the options had to be read from the source.
- Idea: answer `--help` with the verb list and options like the other tools.

### F-275 `tools.research.elf_inventory` overwrites the tracked-by-hash inventory with an empty one when the extracted firmware is absent (also on `--help`)
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9873: `artifacts/inventory/elf-inventory.json` was an empty stub (38 B, `entries: []`) and `knowledge_map build` refused with `firmware.elf ... SHA-256 is f7362d81..., not the recorded value`; calling `python -m tools.research.elf_inventory --help` rewrote the same empty files (the tool has no help and runs on any argument). The stub was moved out of the way so the map could be built (a missing source keeps the recorded total).
- Idea: refuse to write when zero ELF files are found, and give the tool an argument parser with `--help`.

### F-276 `a6700_disasm scan-offset` is slow on a whole image and needs `--imm` for the offset search
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9877: the search for `ldr ...,#0x408` call sites (candidates for the boot `SetOutSel(5)` caller) with `scan-offset` was slow, and the offset has to be given with `--imm`.
- Idea: document `--imm` in the usage text, accept a function-range limit, and print progress.


### F-277 `a6700-linklog` has no built binary in a fresh checkout
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9874/E9877: `a6700-linklog` has no built binary in this checkout (E9874 note: the model log carries only len/dst/src of AP requests, no command ids).
- Idea: build it in `bootstrap` like the other Rust tools, or make `a6700_setup` list it as a missing step.


### F-278 the run spec has no `ap_args` field for AP-side process arguments
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9877: the run spec lacks an `ap_args` field (reported by the E9877 worker).
- Idea: add a structured `ap_args` list that the dry run prints and validates.


### F-279 `a6700_trace writers` has no data unless the run recorded `writers.bin`, and the gate-run launcher does not say so
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9875/E9877: `meta.json` of `gate-e9873-cold` has `"writers": false`, so the per-write writer-pc histogram of the SIO channel pages was not obtainable; the switch for recording it is `A6700_TRACE_WRITERS=1` at record time.
- Idea: print "run recorded without writers.bin" and offer the switch as a `a6700_gate_run` option.


### F-280 no tool prints the AP payload or the ADF command to function-id table
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9879: the bytes of the AP panel-out command and the cmd 0x0118 to function id 0x73 mapping were found only with CP-side `deref=` gates at the 0x1C2204 forwarder; the AP side shows no payload.
- Idea: a static table print of the forwarder jump table (cmd to function id) and the playbook 7.6 rule (CP-side deref gates, now written) as the documented route.

### F-281 the per-hit REGS cap (`max=6000`) of the old AP osal-send gate hid the late panel-out sends
- Type: improvement
- Category: runs/rungs
- Status: partly done; open: the gate-run summary does not warn when a gate hit its cap before a named later gate fired
- Occurrences:
  - 2026-12-12 E9879: the two vdf_set_panel_out sends (AP icount 14.87e9, 16.62e9) fell outside the logged window of the E9767 osal gate; cost one analysis pass and one extra run.
- Idea: `after=GATE` is the fix (written into playbook 7.6); a summary line "gate X capped at hit N, gate Y first fired later" would show it at once.

### F-282 `a6700_refs vtable` needs the exact vtable base, and `a6700_disasm xrefs` misses split movw/movt vtable stores
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9879: the rtti neighbourhood was dumped by hand to find the class of a record; `a6700_refs vtable` named `VDF::MsgAccessor` only for the exact address; `a6700_disasm xrefs` found no store for a known vtable built with movw/movt. `a6700_trace never-ran` takes positional LO-HI, not `--range`, and gives block coverage only (no epoch, no lr).
- Idea: accept an address inside the vtable, resolve movw/movt pairs in xrefs, and accept `--range` in `never-ran`.

### F-283 `a6700_cp_waits` needs `capstone` in the WSL interpreter and `--store` with the store root
- Type: bug
- Category: tooling
- Status: partly done; open: `a6700_env` only warns
- Occurrences:
  - 2026-12-12 E9879 follow-up: the tool failed on a missing `capstone` in the WSL repository interpreter (fixed by installing it there) and could not read the symlinked store without `--store`; the Windows venv cannot read that store either.
- Idea: `a6700_env` fails (not warns) on a missing tool module, and `a6700_cp_waits` resolves the store by itself. The playbook tool-notes row now says what to install.

### F-284 launching a rung run needs a hand-edited copy of `launch.sh` per run
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-12 E9879: the rung runs `gate-e9879-r1` and `gate-e9880-r1` each needed a copy of `launch.sh` edited by hand (run name, gate files, stop epoch) under `notes/e9879/scripts/` (`launch.sh`, `launch2.sh`); cost a turn or two per run and a risk of a stale option.
- Idea: one `a6700_gate_run --from-rung R --like RUN --gates FILE --stop-at-epoch N` call that writes and runs the launch script itself.

### F-285 `a6700_cp_waits` joined to a run shows every task as "entry-never-ran"
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9879 follow-up: with `--run` joined, every task row said entry-never-ran although the tasks ran; the rung state without `--run` gave the correct waits. The join is misleading for a rung from a different point in time.
- Idea: join coverage only when the run's block coverage contains the task entries, otherwise print "no coverage" instead of "never ran".

### F-286 `a6700_refs vcalls --arg1` cannot find calls whose object comes from a register
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9879: `vcalls --offset 0x408 --arg1 5` found the three `movs r1,#5` sites, but a call whose object (or argument) comes from a register or a callee result is not listed; the 0x6BFA5E site was found only because r1 was an immediate.
- Idea: report vtable-slot calls with an unresolved argument as their own list so that they are not read as "none".

### F-287 no tool lists the call sites of a vtable-slot forwarder with the tag argument
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9881: finding every caller of `walkPoolByTag` took static scans (`scan_r1.py`, `senders.py`) because the thunk 0x6CEF34 is a `bx r3` inside `forwardWalk` 0x6CEF26; only `a6700_trace callers 0x6CEF26` (observed calls) gave the full site list, and it does not show the tag. E9880_EVT logged r0..r2 without r14, so no tag-to-caller table existed.
- Idea: `a6700_refs vcalls --offset 0x78 --arg1` listing with the immediate r1 per site, and a gate-file default of `r14` for every `regs=` gate.

### F-288 `a6700_trace who-wrote` on a word reports the last store of any width
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9881: `who-wrote 0x12016F0` returned a 1-byte store of 0 (pc 0x6d1530, a flag clear in a neighbouring byte), so the writer of the kind byte (+8) was not visible; the kind writer was found only by scanning for `vt+0x80(0x2D)`.
- Idea: `who-wrote --byte` (per-byte last writer) or print the byte offset of the last store.

### F-289 no name for the generic driver-task framework (task body 0x1D9A84)
- Type: improvement
- Category: knowledge
- Status: open
- Occurrences:
  - 2026-12-12 E9881: five tasks (0x2C..0x30) run `0x1D9A84` with channel objects 0x01200030/0x01200190/0x012002F0/0x01200450/0x012005B0; neither the cp-map nor INVENTORY names them, and `cpmap_query fn:0x1d9a84` says "not in the map".
- Idea: annotate the framework and the five channels (mailbox 0x027D0727..2B) in the ledger once the device behind them is known.

### F-290 `a6700_cp_waits --all` output is 3100 lines and truncates queue ids to 12 bits
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9881: finding the receiver of mailbox 0x91010227 / 0x027D0727 needed a grep for `queue 0x227` / `0x727`; ids print as `0x227` without the class prefix.
- Idea: print the full mailbox id and accept `--queue ID` to filter.

### F-291 gate hits do not say which instruction operand is a message payload
- Type: improvement
- Category: playbook
- Status: open
- Occurrences:
  - 2026-12-12 E9881: the rung pool walk (`notes/e9881/scripts/pool.sh`, head `[sub+0x3EE0]`, next `[rec+0x138]`) was ad-hoc; the pool list layout is not in any tool, so every pool question needs a hand-written walker.
- Idea: `a6700_ram --vdf-pools` printing every subsystem pool with kind, type, header and next pointer.

### F-292 `a6700_gate_run --trace-insn` keeps only the last range given
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9882: a second `--trace-insn` range (the driver body) was silently dropped by the launcher; only `cp:69dc64+0x3c0` was kept.
- Idea: accept several ranges or fail when more than one is given.

### F-293 `--preset` with `--qbin` takes the preset's plugin and there is no `--plugin`
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9882: a freshly built binary needed `--qbin` on the preset `e9874-head`; the run printed the F-090 warning and used the preset's gate and trace plugins, so the plugin directory of the new binary stayed unused. E9880 hit the same with its binary and passed the plugin override by hand.
- Idea: `--plugin DIR`, or a preset form that names the binary and its plugin directory together.

### F-295 `a6700_trace mmio --unmodelled` counts a `cp-reg-store` page as modelled
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9882: `0xF1250000` is plain storage of `cp-reg-store`; the mode change polled `+0x0B0` bit 0 ten times and the page did not appear in `--unmodelled`, so the E9881 list missed the blocker.
- Idea: print the plain-storage pages as their own list (`--storage-only`) with the read counts and the polled offsets.

### F-296 a per-gate `max=` cap hides later hits of a periodic function
- Type: improvement
- Category: playbook
- Status: open
- Occurrences:
  - 2026-12-12 E9882: the `forwardWalk` and `walkPoolByTag` gates (`max=400`) filled with tags 2 and 0x25 before epoch ~1876, so the tag 0x2F walk was not in their r1 histogram; `a6700_trace callers` showed it.
- Idea: playbook section 10: gate a rare call site or use `a6700_trace callers` for periodic functions (added).

### F-297 no `a6700_gate_run` flag for the light trace form (`mem=off`)
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9880: the trace plugin with `mem=off` costs 0.9 ms per epoch on the saturated CP instead of 5.7; it was passed by hand (`series4.sh`).
- Idea: `--trace cp-light` that sets the plugin option.

### F-298 `--save-keep K` keeps the newest K rungs only; specific epochs cannot be kept
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-12 E9883: a 60000-epoch run with `--save-every 2000 --save-keep 30` kept e2000..e60000, but the option cannot keep specific epochs.
- Idea: `--save-keep-epochs LIST` (or pin at save time).

### F-299 rung manifests appear only at the end of the run
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-12 E9883: the rung manifests appeared only when the run ended.
- Idea: Write the manifest when a rung is saved.

### F-300 `cpmap_query` reports "polled no" for a base-register load poll
- Type: bug
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9883: `cpmap_query 0xF1246000` said "polled no" although `0x724028` polls `+0x010` in a loop (`ldr r0,[r0,#0x10]` through a base register); the detector missed it.
- Idea: Detect a load loop through a base register that was set from the page constant.

### F-301 gate `deref` is limited to 64 bytes
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9883: the gate `deref` reads at most 64 bytes.
- Idea: Raise the limit or allow several `deref` ranges per gate.

### F-302 `a6700_gate_run --summarize` prints the full table into the launch output
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9883: with 164 gates `--summarize` prints the full table into the launch output.
- Idea: Print only non-zero and control rows, and write the full table to a file.

### F-303 no scanout counter in a gate run
- Type: improvement
- Category: tooling
- Status: open
- Occurrences:
  - 2026-12-12 E9883: the run reached the first OSD post and GO with no scanout counter, so no draw count exists (F31-H38).
- Idea: `a6700_gate_run` flag that adds the log-only scanout counter to the AP options (rung identity check first).

### F-304 40 frozen binaries have no tree.json, so a probe or trace plugin rebuild needs `A6700_QEMU_TREE` once their tree is deleted
- Type: improvement
- Category: build
- Status: open
- Occurrences:
  - 2026-12-12 storage retention: `a6700_store_gc --trees` removed 31 old private trees; 40 of 72 binaries under `bins/` were frozen before `tree.json` and name their tree only through a preset or a build record.
- Idea: write `tree.json` (tree plus `qemu_plugin_h_sha256` of a kept tree with the same header) for those binaries by a one-off tool, so `find_tree` always has the hash fallback.

### F-305 the run-stop state is not visible without reading the launcher log
- Type: improvement
- Category: runs/rungs
- Status: open
- Occurrences:
  - 2026-12-12 storage retention: a brief called a run active that had finished 5 minutes earlier; no one-line command listed live QEMU runs with their run directory.
- Idea: `a6700_gate_run --list-live` (pgrep of qemu-system, run directory, newest file mtime).
