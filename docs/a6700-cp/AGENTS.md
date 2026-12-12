# ILCE-6700 research: agent rules and workflow

These rules apply under `docs/a6700-cp/`, to the a6700 evidence records, and to every ILCE-6700
research, run or tooling task. They add to the repository root `AGENTS.md`; where the two
conflict, the root file wins. Tool rules (repo split, Rust first, reproducible setup) are in
[tools/AGENTS.md](../../tools/AGENTS.md). Full procedures are in
[A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md). A worked step-by-step pattern for taking one
blocker to the next (search set, gated run, contract, model, persist) is in
[SOLVER_PLAYBOOK.md](SOLVER_PLAYBOOK.md).

## The loop

1. **Orient.** Run `python -m tools.research.a6700_preflight`. Open the frontier table in
   [frontier/](frontier/): the newest `F<n>.toml` whose `status` is not `resolved` (F31 as of
   2026-12-09). Look up terms with `knowledge_map query <term> --short` before opening evidence.
2. **Pick the question.** Choose the open hypothesis with the cheapest discriminator.
3. **Ask the wide questions first.** Use the table below, starting with static tools and
   existing run data. The backward writer chase (`a6700_refs writes`) only confirms.
4. **Run only to find the next blockage.**
   - Make one finding run with all gates for the question and `--trace`, from the nearest
     pinned rung.
   - No verification runs and no cold boots.
   - A log-only plugin run without gdb counts as observer-free (E9211).
   - When forcing a value is the cheapest sufficiency test, use a fenced probe
     (`--probe-poke`, run names `probe-*`, QEMU only). The agent runs it without a per-probe owner yes
     (owner decision 2026-12-11). A probe is never evidence, a rung or a model, and never touches the real camera.
5. **Record.**
   - Confirmed names, structs and slots go in through `annotations add`.
   - Update the hypothesis row and keep `frontier_check` passing.
   - Write a full evidence record only when a claim changes the map or a hypothesis is decided
     or a new blocker is found.
   - A run that only narrows a question gets a run note in [RUN_NOTES.md](RUN_NOTES.md): one
     paragraph with run id, gate file sha256, verdict, receipt path and frontier row. A run note
     is not a material record and cannot back a claim.
   - Test code changes with `python -m tools.research.a6700_tests` (a6700 and CP behaviour
     tests; doc and source-text pins skipped). Add `--with-pins` before a doc commit.
   - Regenerate FINDINGS, AGENTS and CURRENT_STATE with `a6700_summaries --write`.
   - Persist every decoding a research agent makes (owner rule, 2026-12-10). Names, structs, slots,
     fields, message formats and refuted leads all count. They go into the ledger, a record, a run
     note or a frontier row. A note under `notes/eNNNN/` alone is not durable. The coordinator
     dispatches a persister after each research agent.
6. **Close the frontier.** When it is resolved, set `status = "resolved"` with `resolved_by`,
   and open `F<n+1>.toml` for the new blocker.
7. **Model missing hardware.** A missing hardware model becomes a `[model]` option in the
   emulators repo.
   - Every value comes from a contract with evidence.
   - Before a stand-in, a boundary or an "external peer" conclusion, run the missing-model check
     ([SOLVER_PLAYBOOK.md section 2d](SOLVER_PLAYBOOK.md)): a sync send that returns by timeout, a
     driver entry that never runs, unmodelled MMIO polls or a never-raised enabled IRQ, matched
     against the **missing** rows of [INVENTORY.md](INVENTORY.md), is a model to build.
   - **Low bar, integrated directly (owner decision 2026-12-10, early-development phase).** A
     hardware model may be implemented as soon as one firmware-derived contract names its
     registers and values. It does not need repeated proof or extra verification runs first.
     It is integrated directly as default-on, not parked as opt-in. Each model keeps an `=off`
     switch so that flag-off controls stay possible. Record what is decoded and what is still
     assumed in the record.
   - Stand-ins and host-written replies are not hardware models. They stay opt-in and out of
     the default path.
   - Restore the earlier rule (opt-in until verified) once the emulator matures.

## Which tool answers which question

All commands are `python -m tools.research.<tool>`.

| Question | Tool |
|---|---|
| What is each CP task waiting for, and who signals it? | `a6700_cp_waits --rung R [--run RUN]` |
| What never ran in a window? | `a6700_trace never-ran ...` |
| Which enabled IRQ never fired? | `a6700_trace irqs --enabled-never-raised` (uses the rung GIC state) |
| Who wrote a value, and where did it come from? | `a6700_trace who-wrote ADDR` (one hop), `a6700_trace slice` (full chain) |
| Which device registers have no model? | `a6700_trace mmio --unmodelled` |
| Which OSAL sends, flags or wake-ups happened? | `a6700_trace sends [--queue ID]` |
| What differs between two runs? | `a6700_trace diff RUN_A RUN_B` |
| Which AP module ran this code? | `a6700_trace modules` (rootfs index, built on first use) |
| Which inputs reach a branch? | `a6700_symreach` (leads only, labelled [I]) |
| Typed C, classes, vtables | derived Ghidra on port 8093 (`ghidra_mcp start`), read-only |
| Name or type something | `annotations add`; `annotations drift` checks the ledger against Ghidra |
| Callers and vtable slots of an address | `a6700_refs who/tree/chain/check` (pre-filter) |
| CP function name from its strings | `a6700_refs strings ADDR` |
| Switch (TBB/TBH) case-to-target map in a function | `a6700_refs switch ADDR` (do not decode tables by hand; F-181) |
| Calls in a long function (any binary) | `a6700_disasm disasm FILE --addr A --len N --calls` |
| appFw.so or kernel callers | `a6700_strmap callers --depth N`, `a6700_disasm xrefs` |
| Anything known about an address | `knowledge_map query 0x...` (map, cp-map shards, ledger names) |
| Importer, qid or constant search across binaries | `a6700_binsearch importers/qid/consts` |
| Similar functions in another binary | `derived_ghidra bsim query` |
| Does a machine source change alter the snapshot layout (every pinned rung would refuse)? Before the build | `a6700-layout-src check-source [--base REV]` (Rust; exit 1 = layout-changing) |
| Walk a value backwards: rung content, writers, copy source, next hop, until MMIO / Backup / receive | `a6700-trace chain DIR ADDR --rung R --symbols NM [--depth N]` (Rust) |
| Gates, traces, watches, probes | `a6700_gate_run` (setup sections 3.2 and 3.3) |
| Does an edited pi extension still load (outside the host process)? | `pi-ext-check EXT_FILE` (Rust, `tools/native/pi-ext-check`; F-222) |
| Which kernel module / `av-cam.bin` ran in a window; what differs between two AP runs by module (needs `cov.bin` only) | `a6700-trace cov-modules DIR MAPS`, `a6700-trace cov-diff DIR_A DIR_B MAPS` (Rust; MAPS from `a6700-ap-tasks --modules --write-maps`) |
| Every distinct writer (pc, size, byte) of a word range, not only first and last | `a6700-trace writers DIR LO HI` (Rust; reads `writers.bin` (record with `A6700_TRACE_WRITERS=1`) and `watch.bin`) |
| Which caller functions send on queue X; who owns a queue id (decode, construction sites in every code image, senders) | `a6700-trace senders DIR --queue ID --symbols NM`, `a6700-trace qid ID [--rung R] [--kernel-callers] [--cp DIR] [--ap DIR]` (Rust; automatic image set, waiting CP task, kernel-module callers; F-218, F-201, F-205) |
| Loaded kernel modules of a rung (base, size); `abs` gate line for a kernel-module symbol; `maps.txt` that names kernel `x30` | `a6700-ap-tasks --rung R --modules [--gate FILE.ko SYMBOL[+OFF]] [--write-maps RUN/ap/maps.txt --avcam av-cam.bin]` (Rust) |
| Run any `tools.research` CLI that needs WSL (rung RAM, trace) from the Windows shell, no script file | `a6700-wsl a6700_ram --rung R ...` (Rust; paths are converted) |
| First difference between two runs' gate hit sequences | `a6700-gatelog diff RUN_A RUN_B --side ap --regs x0,x30` (Rust) |
| Which gate hit has VALUE in a logged register | `a6700-gatelog any-reg RUN VALUE --side ap` (Rust) |
| 64-bit pointer search / table of records in a raw image | `a6700-binsearch ptr FILE VALUE... --base B`, `a6700-binsearch table FILE --off O --size S --count N` (Rust) |

Example of the ledger write path (setup section 2.12):
`python -m tools.research.annotations add cp function --addr 0x... --name NS::Cls::m --evidence E####`.
Other kinds are `label`, `comment`, `slot` and `field`; use `ap:<program>` for the AP ledger. The
command validates the entry, writes the ledger and applies it live to the derived Ghidra, so the
next agent sees the name in typed C right away. Port 8093 refuses edits, so `add` is the only
way in. `ap:libosal_uipc` and `ap:osal_uipc` apply headless onto the derived appfw and kmods
projects. A brief that says "Ghidra read-only" still allows the ledger: use
`annotations add ... --no-apply` (validates and writes the ledger only); the coordinator runs
`annotations apply cp` or `apply ap` afterwards. `add` prints the names already at that address
(other kind, vtable slot impl); C types `uint`, `int`, `undefined4` map to `u32`/`i32`.

## Hard rules

- Label every claim [O], [O-neg], [I], [A] or [U].
- No camera, USB, SD or `/dev/mem` access. A real-camera observation goes to the owner as one
  justified question, tied to a hypothesis row with `needs_go_ahead = true`.
- No host-written replies, no fabricated stand-ins in the default path, no weakened guards, and
  no changes to the machines' RAM or CPU settings.
- The shared Ghidra projects (ports 8089–8092) are read-only. Close anything you open there with
  `save=false`.
- Static lookups start with the command-line tools in the table above (one call, batch
  addresses), not with Ghidra MCP: the Ghidra tools are deferred and cost several turns to load,
  and `ghidra` and `ghidra-appfw` expose no xref or call-graph tools at all (only `ghidra-cp`
  does). Use Ghidra for typed C (8093) and for decompiling. Load the tools with one
  `ToolSearch select:` of the exact names. For listings over the reply limit, use
  `a6700_disasm --calls` or `--count`, not `disassemble_function`.
- Ghidra "Function not found" or `caller_count 0` is not a negative result: the shared projects
  lack many vtable-only methods. Check with `a6700_refs who`/`check`/`strings` (prologue sweep
  and vtable slots) or on the derived project 8093, which is seeded with those entries.
- Research agents do not commit; they write notes under
  `artifacts/a6700-boot/analysis/notes/eNNNN/`. Whoever commits stages only their own hunks,
  after `git pull --rebase --autostash`. Commit with `git commit -o <your own files> -m ...` (new files first: `git add -N <file>`, else `-o` refuses them) (the
  index is shared: a plain `git add` + `git commit` picks up other agents' staged hunks), and never
  stage a rename (`git mv`) before the commit that completes it.
- A ledger comment or note that says a branch is taken ("logs the error and returns 0") cites a
  `a6700_trace never-ran` or run count for that branch; without one, write it as [I] and say the
  branch was not checked (F-150).
- New E-ids and C-ids are lane ids: `knowledge_map next-ids` prints them (`E67NNNNN`, file
  `docs/evidence/67NNNNN-a6700-<slug>.md`, claim `C67NNNNN`; lane 67 is the `qemu-a6700` map area,
  [docs/map/README.md](../map/README.md#ids)). Never continue the old four-digit numbers
  (`E9884`, `C9508`): `knowledge_map check` refuses them and `knowledge_map renumber` converts
  them. Records up to E9883 and claims up to C9507 keep their ids. Inside this area ids are still
  allocated centrally (one session per round): the printed number is one past the highest lane
  number used in `docs/evidence`, the gates, the `eNNNNNNN` notes and the runs
  (`A6700_RUNS`, default `~/a6700-runs`; run it in WSL or set it). `knowledge_map find <E-id|run>`
  lists every receipt, gate file, note and run whose name holds the id (names only, seconds).
- A note that cites a receipt names its path; check it with `knowledge_map find` before a record
  cites the note. Option names in records and commit messages are the names the code accepts
  (`a6700_options.json`); a wrong name in a pushed commit is corrected by a follow-up note, never
  by rewriting history.
- Probe runs get their own record (E9645 pattern): the probe stamp fences the whole file, so a
  record with static claims must not also describe probes.
- Ledger TOML patches (`docs/map/sources/qemu-a6700.toml`, `frontier/F*.toml`): claims are
  `[[claim]]` array-of-tables with `entities`/`status`/`text`/`evidence`; keep raw `"` out of
  basic strings (use single-quoted literal strings or rephrase); re-run `knowledge_map check` and
  `frontier_check` right after the patch (F-227).
- `frontier_check` forms (F-230, F-231): a row status is one of `open`, `supported`, `refuted`, `superseded`,
  `not-reached`, `implausible` (a decided, answered row is `supported`; `resolved` is a frontier status only).
  A `refuted` row needs `evidence_against` whose every `E` id already has `docs/evidence/<id>-*.md`: write the
  evidence record first, then cite it. A map claim in `docs/map/sources/*.toml` has the fields `entities`,
  `status`, `text`, `evidence` (not `records`).
- Interpreter and store per shell (F-228): `python -m tools.research.a6700_env` prints the interpreter, the shell
  kind (Windows or WSL) and the run-store root to use. The Windows venv python run from WSL interop resolves
  paths Windows-side and fails with "QEMU binary not found"; in WSL use the WSL venv python (the `python` field of
  any `*.runspec.json`). `a6700_ram --store` takes the TARGET root of a symlinked store (the tool appends
  `cosim` itself).
- Hypothesis rows use `not-reached` (zero hits in every run) or `implausible` (an [I] argument
  against) with a `reason` and `evidence_against`; a frontier's status and title come from its
  table, so a status change edits only `frontier/F<n>.toml` (then `a6700_summaries --write`).

## Host shell rules (Windows host)

- Write every script with the Write tool into the scratchpad or the notes `scripts/` folder and
  run it as a file. Never `python -` with a heredoc, never a bare `cat > file` (both hang or open
  the REPL on this shell).
- Use `.\venv\Scripts\python.exe` (Git Bash: `./venv/Scripts/python.exe`); bare `python3` is the
  Microsoft Store alias (exit 49), so text edits use the Edit tool or the venv Python. Hidden
  dotfiles (`.stignore`) cannot be opened with `'w'` on Windows (PermissionError): use the Edit tool
  or `open(..., 'r+')` plus `truncate()` (F-154).
- WSL, one tool call: `tools/native/a6700-wsl/target/release/a6700-wsl.exe <tool> <args>` runs
  `python -m tools.research.<tool>` in the WSL venv from the repository root, converts Windows path
  arguments and needs no script file (F-209). For anything else: run `wsl.exe bash /mnt/c/.../script.sh` from PowerShell, not `wsl.exe bash -lc "..."`
  (variables come out empty; Git Bash rewrites `/mnt` paths). Pass run directories as absolute
  WSL paths; do not use `$NAME` in scripts (WSL presets it to the host name).
- From a Git-Bash agent shell (which cannot switch to PowerShell) prefix the call with
  `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`, e.g. `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'
  wsl.exe bash /mnt/c/.../script.sh`; without it `/mnt/c/...` becomes `C:/Program Files/Git/mnt/...`
  (F-157). `wsl.exe -e ls ~/a6700-runs` (no shell) prints nothing because `~` is not expanded: use
  `wsl.exe -e bash -c '...'` or a script (F-153).
- Background launches: put the launch in a script file, run it with `bash script`, and use
  `run_in_background` for the whole call; never `&` after an `&&` chain, and `chmod +x` on
  `/mnt/c` does not work.
- Full-suite stderr noise (empty-fixture messages, temp run logs) is not a failure: read only the
  final `Ran N tests` / `OK` / `FAILED` lines (`... 2>&1 | grep -E "^(Ran|OK|FAIL|ERROR)"`).
- A notes folder may hold receipts of a later run name (E9634 holds `e9637-*`); find them with
  `knowledge_map find`.

## Friction log

Log every inefficiency, turn sink, slow tool and ad-hoc helper in [DEV_FRICTION.md](DEV_FRICTION.md),
following the rules at the top of that file:

- Each entry has a Type (bug or improvement) and a Category.
- Take the id from the `Next free id` line, then increase that line by one. Ids are never reused.
- Delete an entry once it is implemented.

Bugs and minimal fixes are fixed right away. A major change needs 3 occurrences before it
becomes a proposal and 5 before it gets an implementer.
