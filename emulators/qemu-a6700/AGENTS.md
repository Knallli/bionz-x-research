# ILCE-6700 (sony-a6700) agent instructions

Applies to work on `emulators/qemu-a6700/`, `tools/research/a6700_*.py`, `docs/a6700-cp/`,
`docs/A6700_*.md`, `docs/map/qemu-a6700.md` and the a6700 evidence records. The root
file `AGENTS.MD` (uppercase) applies too. Where a rule here conflicts with it, the root file
wins and this file needs fixing.

Start with [docs/A6700_SESSION_SETUP.md](../../docs/A6700_SESSION_SETUP.md) (checklist,
Ghidra ports, strmap, probe conventions, parallel agents) and
[docs/a6700-cp/NEXT_SESSION.md](../../docs/a6700-cp/NEXT_SESSION.md) (current frontier). Run
`python -m tools.research.a6700_preflight` first.

Labels in every claim: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown,
**[O-neg]** negative observation. Keep them apart in records.

## 1. Scope and safety

- Full tool index with every invocation: [docs/A6700_TOOLS.md](../../docs/A6700_TOOLS.md).
  Core tools (`venv/bin/python -m tools.research.<name>`):
  - `a6700_run`: QEMU runner; the observer-free run for stop claims.
  - `a6700_gates`: gate-progress watchdog for the boot chain.
  - `a6700_cp_run`: co-processor runner (same early-exit gates as `a6700_run`, on `cp-uart.log`).
  - `a6700_preflight`: read-only start-of-session checks.
  - `a6700_strmap`: string maps (callers, vtables).
  - `a6700_calls`: call-graph sidecars for the strmaps.
  - `a6700_disasm`: Capstone disassembly and direct-reference scan.
  - `a6700_address_map`: THE tool for address conversion.
  - `knowledge_map`: subject lookup of evidence (`query <term>`).
  - `gdb_rsp`: GDB client; an observer, never a stop-claim run.
- Simulator work is host-only. No camera, USB, SD, service mode, `/dev/mem`, or firmware
  write. The root standing authorizations cover the camera, not the simulator.
- Firmware captures and `artifacts/` are inputs. Never edit them. Each run gets a fresh qcow2
  overlay; never boot the base image or reuse an overlay.
- A claim that execution stops, blocks or idles needs one observer-free run before it is
  recorded (E9211, E9342): `tools.research.a6700_run` (or `a6700_cp_run`) with no gdbstub, no
  `-S`, no single-stepping, no `--trace-int`, no HMP sampling. Label every other probe as an
  observer: gdb (`tools/research/gdb_rsp.py`), HMP `stop`/`xp`, TCG trace, and
  `artifacts/a6700-boot/analysis/hwtimer_probe.py` (untrusted for stop claims).
- Silence after a marker is not an idle or looping CP. Say [U] unless a PC or queue
  observation shows it.
- Never sample the early window (guest about 4.5 s) with the HMP `stop` + `xp`; the run ends.
- Guest reads that are unsafe: `cat /proc/osal/minfo` (oopses the kernel),
  `/proc/udm/dmm_global_que` (dequeues on read), any write to `/proc/udm/dmm_log`. Full list in
  setup section 3.

## 2. Run discipline

- End runs at gates, not at long timeouts. `tools/research/a6700_run.py` has
  `--stop-on-uart REGEX`, `--fail-on-uart REGEX` (repeatable), `--stall-after S`, and
  `--max-wall S` as the backstop. Confirm the flags exist in the file before relying on them
  (`rg -n 'stop-on-uart|stall-after' tools/research/a6700_run.py`). `a6700_cp_run.py` takes the
  same gates (E9353), but the CP prints nothing on `cp-uart.log` yet, so `--stall-after` is a wall gate.
- Use event-driven stops (a UART marker, a breakpoint hit, or process quiescence), never a
  guessed sleep.
- One QEMU-owning agent per run directory and per gdb port. Free ports come from
  `free_gdb_port()`, never a hardcoded `-s` or 1234.
- Kill only your own QEMU: `start_new_session=True`, then `os.killpg(...SIGKILL)` and
  `proc.wait()` in `finally`. Never kill by name or pattern.
- Parallel QEMU runs are fine. Do not cap or check host RAM for QEMU.
- macOS limits AF_UNIX socket paths to about 104 bytes. Use short run-directory names
  (for example `artifacts/a6700-boot/r35-x`). `a6700_run` puts `hmp.sock` inside the run
  directory when HMP is enabled.
- If you open a console socket, drain it from the moment of `connect()`. A client that only
  sends wedges the guest after 8,192 bytes of output (setup section 3). Prefer `-serial file:`.
- Logs stay bounded. `a6700_run` deletes logs above 50 MB unless `--keep-big-logs`. Check
  `df -h` before a long run; keep roughly 6 GiB free.
- Gdb single-stepping over hot breakpoints starves eMMC interrupts. Prefer one stop with memory
  reads.
- Before every run after a source edit: confirm the option or property string in the built
  binary (`strings <qemu-binary> | rg '<name>'`), run `git diff --stat` on the touched files,
  and grep for the new flag. A run against an old binary is not a receipt for the new code.
- Record the exact command, the QEMU SHA-256, the machine options and `summary.json` for every
  run. Preserve failed runs; do not overwrite a run directory.

## 3. Emulator contract rules (`sony-a6700.c`)

- Every new contract is an opt-in property, default off. With the flag off, the boot must still
  stop at the same head as before (the regression control, for example `r32-ctl` in E9338).
- ACK-only and fail-closed. Match exact words: pid, length, dst, src, type, `w1`, `w2`. A
  neighbouring or mixed word refuses. Refusal is a stop, not a guess.
- Only a sender that is decoded as send-only (NULL reply, no wait) may be acked. Decode the
  sender first and cite its address.
- Never fabricate a reply for a reply-required row or a hardware-dependent status. E9339 and
  E9341 record the rule: no zero reply until the handler's status is decided. Record the reply
  contract and stop.
- Sequence rows: accept exactly the expected sequence word. Do not accept a range or
  an increasing family (E9326).
- Order inside a row handler: match, then act. The action stays out of `need_msg`. Keep an ack
  bound and a default-off property check.
- The CP ring has 62 slots and wraps. Count heads across the wrap; the second-lap head is
  not the first-lap head (E9320 found a head-index offset).
- Write the expected next row (pid, length, w1, sender) into the record before the run, then
  compare it with the receipt.

## 4. Reverse-engineering workflow

- Strmap first: `python -m tools.research.a6700_strmap` (query CLI, setup section 2.10), with
  callers and vtable resolution. Then `a6700_calls` side-cars for call edges and `a6700_disasm`
  for bytes.
- Coverage gaps exist. The strmap did not surface the `[ADF]` log strings used in E9341. When a
  string search comes back empty, grep the raw binary too.
- Ghidra MCP is shared. Use read-only queries. Never call `close_program` with `save:false`,
  and never `save_all_programs` on a shared program (H22: E9301 lost unsaved analysis). No
  project-wide re-analysis, and no renames or retypes without owner agreement.
- Ports: 8089 `cpapp-b.bin` (`ARM:LE:32:v7`, base `0x108000`), 8090 appFw bridge, 8091 `a6700-cp`,
  8092 AArch64 loaders. Setup section 2 is authoritative.
- Addresses: appFw ELF VA + `0x100000` for `.so`/`.ko` programs. Convert with
  [docs/A6700_ADDRESS_MAP.md](../../docs/A6700_ADDRESS_MAP.md), not by hand.
- Zero xrefs, zero callers or zero strmap references is not absence (H24). Register-indirect
  stores and indirect calls are invisible to the reference table. Say so in the record.
- Sender decodes cite: function address, queue, pid, length, reply buffer, blocking, and the
  call chain to the send primitive.

## 5. Evidence and map discipline

- Next E-ID: `ls docs/evidence | tail -3` immediately before writing. Parallel agents collide.
  File names are `NNNN-a6700-<slug>.md` with the title `# EXXXX - ...`.
- Next C-ID: `rg '^id = "C' docs/map/sources/qemu-a6700.toml | tail -3` immediately before
  adding one.
- Map: edit `docs/map/sources/qemu-a6700.toml`, then run
  `python -m tools.research.knowledge_map build` and `... check`. Never hand-edit the generated
  `docs/map/*.md` or `docs/map/index.json`. The toml is shared; merge carefully.
- Look up a subject first: `python -m tools.research.knowledge_map query <term>`. Do not act on a
  claim the map marks retracted or refuted.
- A record has: inputs and identities (SHA-256), method with observer labels, run and observation,
  findings, limits, repeatability and next boundary, and commands (see E9340 or E9342 for the
  shape).
- Workers write their own records; never copy another agent's numbers.
- E-record only for a new build/run, a contract change, or a retraction. Partial, negative or intermediate static notes go to `artifacts/a6700-boot/analysis/notes/<finding-id>/` with a line in its `README.md` index, never the session scratchpad or `docs/evidence`. NEXT_SESSION gets one-line pointers only.
- Preserve failed receipts. Mark superseded conclusions in place.
- `artifacts/` is git-ignored: summarize artifact-based conclusions in tracked records.
- No references to git-ignored artifacts in user-facing docs.

## 6. Testing

- Test only what is meaningful: a parser, a row predicate, a contract refusal. Do not add a test
  per change.
- No Python twins of C logic, and no pins of constants or description strings. Commit 729bccbd
  removed those for the cp-adf rows.
- Focused run: `venv/bin/python -m unittest discover -s tests -p 'test_a6700_*.py' -q`. One module:
  `venv/bin/python -m unittest tests.test_a6700_<name> -q`.
- Run the focused tests you touched while you work. The root file requires the full suite after
  substantive code changes, so run it once per batch, not once per change.
- Generated fixtures go under `artifacts/tests/`.

## 7. Cross-platform

- Linux, macOS and Windows are equal. Windows interpreter: `.\venv\Scripts\python.exe`;
  macOS/Linux: `venv/bin/python`. Run modules from the repository root with `python -m`.
- No `sed -i` in Bash edits (BSD sed on macOS). Use the Edit tool, or Write for whole files.
- POSIX-only calls (`killpg`, `start_new_session`, AF_UNIX) need a Windows fallback or an explicit
  skip reason. Check the touched code for these before committing.
- Case: the root file is `AGENTS.MD`. A case-sensitive checkout (Linux) that looks for exact
  `AGENTS.md` does not find it. `tests/test_agents_md_archive_integrity.py` accepts both
  spellings. Do not add a second root file.

## 8. Work division and commits

- The orchestrator owns scope and risk, and owns the shared files: `sony-a6700.c`,
  `tools/research/a6700_run.py`, `tools/research/gdb_rsp.py`, `emulators/qemu-a6700/`, the
  shared toml and the Ghidra servers. Workers propose diffs for those files.
- Hand a worker a whole goal, end to end, with its files named. A worker reports the run
  directories it used, the pids it started and stopped, and the reports it wrote.
- Keep worker output bounded: `rg` with `| head`, `tail`, `cut -c1-240`, and offset/limit reads
  for records. Do not `cat` a whole evidence record.
- Commit with explicit paths only: `git commit -m "..." -- <paths>`. Never stage another agent's
  files, artifacts, or `docs/map/index.json` unless you regenerated it yourself. Check
  `git diff --stat` before committing.
- Size cap: keep this file under 12,288 bytes (`wc -c`). Move history to `docs/archives/`.
- Instruction-file edits need no evidence record (precedent: f43ae030).

## 9. Hardware waits: emulate the device

- When the guest blocks on a hardware device (a register poll, an interrupt that never arrives, a
  status bit that stays clear), the goal is a device model, not a documented stall. Decode the driver
  that polls or waits, then model the register behaviour that driver expects.
- Model as a register-level QEMU device, driven by the decoded driver code. Start from the register
  offsets, reset values and status transitions the driver reads and writes. Cite the driver address.
- Sensor and lens cannot exist in the emulator. Back them with a host-side source (for example a host
  webcam or a test-image feed). Displays use the standard QEMU display output.
- Every device model is opt-in, default off, fail-closed, and labelled [O], [I] or [A]. The default
  boot keeps its earlier head as the regression control.
- No canned replies for reply-required rows, and no fabricated status. The model derives each reply
  from the decoded driver contract; if it cannot, it refuses and stops.
- A software wait (a mutex, a user-process reply, a timed sleep) is not a device wait. Record it as such
  and keep it out of the device-model scope unless a device is named.
