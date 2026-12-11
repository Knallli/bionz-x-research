# ILCE-6700 solver playbook: how to take one blocker from "stuck" to "next blocker"

This is the working pattern that solved F31-H16 (E9771, a missing message) and F31-H17 (E9772, a value
that was never produced), written so that any agent can follow it step by step. It adds to [AGENTS.md](AGENTS.md) (the loop, the tool table, the hard rules); it does not replace
them. Each step names the tool, what to look for, and when to stop.

**Goal.** The target is the first co-sim frame. The progress metric is the M0 gate list and the co-sim
scanout draw count (FINDINGS section (c)), not the number of rows closed. A round that ends with no model
change, no finding run and no moved gate is not progress, however many rows it closes. Pick the open row
whose resolution is nearest to a draw. Do not spend a round on closing side rows (`not-reached`, refuted)
while the frame path has an open row.

## 0. Before anything else

1. Read the frontier row (`frontier/F<n>.toml`) and the last record it cites. Write down, in one sentence
   each: **what is stuck** (a function, a wait, a byte), **what would move it** (a message, an interrupt, a
   register value), and **who should produce that** (unknown is a valid answer).
2. Open a notes file `artifacts/a6700-boot/analysis/notes/eNNNN/notes.md` and write those three sentences
   into it. Add to it after every finding. A long session can be cut off at any time.
3. Use the project tools first (table in [AGENTS.md](AGENTS.md)). When a tool is missing or fails, write the
   helper as a file under `notes/eNNNN/scripts/`, and add a friction entry in
   [DEV_FRICTION.md](DEV_FRICTION.md) the same hour, with a tool sketch. Do not build a private tool set.

## 1. Find the producer: the search set must be every image that runs

The question "who sends X" or "who writes Y" is a search. The mistake that cost the most turns in E9770
and E9771 was a search set that was too small: the sender was in `av-cam.bin`, which no scan covered.

Code that runs on the AP, all of it:

| Image | Where | How it is addressed |
|---|---|---|
| user space | `artifacts/a6700-boot/analysis/usr_full/{bin,lib}` | ELF VA; Ghidra = ELF VA + 0x100000 |
| kernel modules | `usr_full/kmod/*.ko` | `.text` offset; run-time = module base + offset |
| kernel | `vmlinux.bin`, `vmlinux-kallsyms.elf` | kernel VA |
| `av-cam.bin` (the RTOS half of the AP) | `artifacts/a6700-boot/av-cam.bin` | linear VA `0xffffffc001000000` + file offset |

Code that runs on the CP: `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, Thumb).

Rules for the search:

- A 32-bit constant can be built in several forms. Search all of them: a literal (any alignment), a
  `movz` + `movk` pair (AArch64), a `movw` + `movt` pair (Thumb), a base plus an offset. A negative
  result must say which images and which forms were searched. "Not found" without that list is not a
  finding.
- A queue id is `[31] public, [30:28] owner (8 = AP, 9 = CP), [27:16] module, [15:0] key`. If no image of
  one side builds the id, the id is still used by that side when a run shows traffic for it.
- Zero cross-references is not absence (vtables, handler tables, pointer tables). Search the pointer value
  itself in the data of the image.

## 2. When the static search is empty: let one run name the code

One static pass over the full search set (section 1) is the budget, and it gets one record. A second
static record on the same negative is not allowed. The next step is a gated run; if the run shows no such
traffic either, go to section 2c in the same session. Ask the running system, with gates on the narrow
waist that every candidate must pass. For messages the waist is the OSAL send / receive layer:

- CP: `osal_snd_msg 0x558AC4` and the dispatcher of the receiving task.
- AP user space: `libosal_uipc.so` entry points (`gates/e9771_ap_gates.txt`).
- AP kernel and `av-cam.bin`: `osal_uipc.ko` entry points at run-time addresses
  (`gates/e9771_apk_gates.txt`; module base from the module list, symbol offset from `nm`).

Log `x0`, `x1`, `x30` (CP: `r0`, `r1`, `lr`). Then `a6700_gate_hits RUN <label> --group-by x0` gives the ids
and `x30` gives the caller. The address range of `x30` tells which image it is (table above). This step
found the owner of queue `0x80C2019F` in one run after about forty turns of scans had not.

If the traffic does not exist in a normal run, a **fenced probe** may force the state once
(`--probe-poke`, run name `probe-*`) so that the other side shows its reaction. A probe is a lead: it tells
where to read code. It is never evidence, never a model, never a rung. Write it as a run note, and expect
side effects that are not firmware behaviour (in E9771 the forced state made an interrupt storm).

## 2c. When the producer is absent from every image

This is the case of queue `0x902804B7` (F31-H24, E9800 to E9802): the full search set is negative and no
run shows the traffic. Recording a boundary is not the next step. Work down this list and stop at the
first item that applies:

1. **Test sufficiency with one fenced probe.** Force the state that the missing delivery would produce
   (section 2; poke file and fences in [A6700_SESSION_SETUP section 3.3](../A6700_SESSION_SETUP.md)), to
   learn whether the delivery is sufficient and what blocks next. Poke the bytes that the receiver sets
   on a successful receive when building the message itself is costly: "injection is hard" is a friction
   entry, not a boundary. The setup document asks for the owner's yes per probe; when the owner is not
   reachable, write the poke file and the one-line command into the frontier row and NEXT_SESSION, and
   continue with item 3.
2. **The producer is a device:** model it (section 4).
3. **The producer is software of the other processor that is idle in co-sim:** the blocker is that
   software. Open the row on that side ("what does the AP UI stack wait for") and work it now; it is the
   frame path, not a different frontier to hand over.
4. **Only when item 3 is out of scope:** build an opt-in stand-in named `standin-*` (root `AGENTS.MD`
   section 4: contracts are added through explicit opt-in policies). Label its message format [O] from the
   receiver's decode and its trigger and timing [A]. It is never default-on, and it is not a hardware
   model. Rungs saved with it on belong to a stand-in lineage and are named so; a claim about firmware
   behaviour cannot rest on them alone.

"Modelled boundary" is a valid end only after item 1 was run or was written down as a ready command for
the owner.

## 2b. When the stuck thing is a value: walk the chain backwards with the rung and the trace

F31-H17 (E9772) was "a response word stays 0x320". No message was missing; a value was never produced. The
pattern that solved it, one hop at a time:

1. **Read the value's address from code, its content from the rung.** `a6700_disasm` on the reader gives
   the address expression; `a6700_ram --rung R --cp ADDR --words` resolves pointers and shows the content.
   Never guess a pointer.
2. **Ask the trace who wrote it:** `a6700_trace who-wrote ADDR --run RUN`. It gives the first and the last
   storing pc and the store count. A count of one or two per frame from a copy routine means the value is
   carried, not computed: the source is one hop further back.
3. **If only copies write it in the window, watch the moment it last changed.** Start one short run from a
   rung before that moment with `--watch cp:ADDR+LEN:w` (`a6700_trace watch` lists every store with pc and
   value). The store that carries a new value names the code between the copy and the write-back. In E9772
   this found the answer function after a static search for "a store at offset +6" had found nothing:
   the word was written through a result struct on the stack, so no store to the object existed.
4. **Decompile only the function that the watch named** (typed C, derived Ghidra). A long `switch` on the
   command word is the answer table: read the one case of the stuck command and note the byte it tests.
5. **Repeat from step 1 for that byte.** Each hop is: address, rung content, writer. Stop when the chain
   reaches one of five ends: a device register (model question), a Backup item (input question), a message
   from the other processor (section 2), a state machine that waits (new blocker row, worked next and not
   handed over), or a producer that no image contains (section 2c).

Steps 1 to 3 are automated by `a6700-trace chain <run>/cp/trace ADDR --rung R --symbols NM` (it follows copy
routines to their source and stops at MMIO, Backup reads and receives); it does not disassemble getters, decompile or
choose the next question, so steps 4 and 5 stay manual.

Rules for this walk:

- A getter that is three instructions (`movw`, `movt`, `bx lr`) is an object address: disassemble it, do
  not search for its callers first.
- When a mechanical search over many functions is needed (all callers of a getter, all stores at one
  offset), give it to the worker model with exact addresses and an exact table format, and keep reading
  yourself. Stop the search when a run could answer the same question in one step (step 3).
- An "all ones" word (`0xFFFFFFFF`) in configuration RAM is almost always a Backup item that map A lacks.
  Find the loader (`a6700_binsearch consts ADDR`), read the Backup id it passes to `0xBCCE8C`, and check
  `notes/f31h14/missing-6cB.txt` or `a6700_cp_backup_overlay list-missing`. The camera's own value is in
  map B; adding it to map A is an [A] input (overlay built with `make-mapb`), never a guessed value.
- A changed Backup or a changed reset level acts at boot. No rung of the old lineage applies: run cold
  (`--cold REASON`), save new rungs, add a preset and a named Backup for the new lineage.
- A model can be right and still not be enough. E9772's lens-detect line moved the lens state machine
  (0xF1 to 0x13) but not to the state the command needs. Record the model, record what moved, and open
  the next row; do not stack a second change into the same run to "make it work".

## 3. Read the producer and write its condition as a contract

Once the code is named, read only that function and its direct callers:

1. `a6700_disasm disasm FILE --addr A --len N` (add `--calls` for long functions). For the CP use typed C
   from the derived Ghidra project.
2. Find how the function is reached: direct calls (`a6700_disasm xrefs`), then the pointer search. A
   handler table entry gives the interrupt number or the message id.
3. Write the condition in one line: "runs when interrupt N fires and register R bit B is set". List every
   register it reads and writes, with values.
4. Ask the knowledge map about each register and interrupt (`knowledge_map query 0x...`). Often half the
   contract is already recorded (E9212 had the SYSV block and even the arming of interrupt 0x20).
5. Check the emulator: is there a source for that interrupt, a model for that register? `rg` in
   `emulators/qemu-a6700/hw/arm/`. The gap between "firmware waits for it" and "nothing drives it" is the
   blocker.

Label each line: [O] read from code or seen in a run, [I] follows from [O], [A] chosen without evidence,
[U] unknown. The source of a signal and its timing are usually [A]; say so.

## 4. Model only the gap

- The model does what the contract names and nothing more: no reply, no memory write, no status bit that
  the firmware did not test.
- Keep it layout-neutral when the output is derived from saved state (no new struct field, no new qdev
  property); new saved state goes into a subsection with `needed`. Otherwise every pinned rung refuses.
- A hardware model is default on with an `=off` switch (owner decision 2026-12-10). A stand-in or a
  host-written reply is not a model and stays opt-in.
- Build in the private tree (`build_qemu.sh`, `A6700_BIN_ID=<name>`), add a preset for the new binary in
  `a6700_gate_run.py`, and classify the option in `tests/test_a6700_default_on.py`.

## 5. One run forward, then stop reading

- Start from the nearest pinned rung with the gates of the old blocker still in the gate file. The run
  answers two questions at once: did the old blocker move (its "zero hits" gates now hit), and what fails
  next (the gates that keep repeating to the end of the window).
- Save rolling rungs (`--save-tag`, `--save-every`) and pin the one the next step continues from.
- Do not run again to confirm. The next run is for the next blocker.
- This does not conflict with the observer-free rule (root `AGENTS.MD` section 4, E9211). A log-only gate
  run (gate plugin, no gdbstub, no single-stepping) is observer-free, so the finding run itself is the
  control for a "stops here" claim. A second run is needed only when the stop was seen under gdb or
  single-stepping, or in a probe.

## 6. Persist before continuing

In this order, so an interruption loses little: notes file; evidence record (static claims and finding
runs; probes only as run notes); frontier rows (`frontier_check`); map claims and `knowledge_map build`;
ledger names (`annotations add`); NEXT_SESSION with the one-line command for the next run;
`a6700_summaries --write`; `a6700_tests --with-pins`; commit per repository (emulators first).

## Checklist of the mistakes this pattern avoids

- Searching a subset of the images and recording "no sender exists".
- Searching one encoding of a constant.
- Reading "zero xrefs" or "function not found" as "not called".
- Scanning for hours when one gated run would name the code.
- Writing a second and a third static record on the same negative, then a boundary, with no probe tried.
- Counting closed rows as progress while the gate list and the draw count did not move.
- Treating what a probe showed as firmware behaviour.
- Changing a device struct for a derived output and losing every rung.
- Re-running to verify instead of moving to the next blocker.
- Searching statically for the writer of a value that a copy carries; one write watch names it.
- Reading a pointer or an object address from memory of an earlier session instead of from the rung.
- Treating `0xFFFFFFFF` configuration words as a missing device instead of a missing Backup item.
- Loading an old rung after a boot-time input changed.

## When to stop and hand over

Stop at a clean boundary, not in the middle of a hop: the last finding is in a record or a run note, the
frontier has one open row that states the stuck thing, the address, its content in a pinned rung and the
next tool call, and both repositories are committed and pushed. The next agent must be able to start from
the frontier row alone.

Do not stop on a boundary row while section 2c item 1 is untried and unwritten. A boundary row names the
probe command or the row on the other side that is worked next.
