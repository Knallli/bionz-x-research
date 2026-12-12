# ILCE-6700 solver playbook: how to develop the simulator, one blockage at a time

This file is the working manual for an agent that develops the `sony-a6700` / `sony-a6700-cp` co-simulation
alone, with nobody watching. Follow it literally. It adds to [AGENTS.md](AGENTS.md) (the loop, the tool
table, the hard rules, the host shell rules); where they conflict, AGENTS.md wins. Exact command syntax is in
[A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md); this file tells you **which** step comes next and
**when to stop**.

How to use it:

1. Read "Fixed rules" and "The cycle" once per session.
2. Do section 0, then section A. Section A sends you to exactly one procedure.
3. Do that procedure to its end. Then do sections 4, 5 and 6 in that order.
4. Start the cycle again with the new blockage. Do not skip a step because it "looks obvious".
5. Section 13 lists every repository tool by task. Look there before you write a helper.

Section numbers 1 to 6, 2b, 2c, 2d and 3a are stable: other files cite them.

**Goal.** The target is the first co-sim frame: firmware-drawn OSD content in a run with both real
firmwares. The progress metric is the M0 gate list and the co-sim scanout draw count (FINDINGS section (c)),
not the number of rows closed. A round that ends with no model change, no finding run and no moved gate is
not progress, however many rows it closes. Pick the open row whose resolution is nearest to a draw. Do not
spend a round on closing side rows (`not-reached`, refuted) while the frame path has an open row.

## Fixed rules (never break these; no exception is yours to make)

| Rule | Reason |
|---|---|
| No camera, USB, SD or `/dev/mem` access | hardware safety; ask the owner with one justified question tied to a frontier row |
| No host-written replies, no fabricated data in the default path, no weakened guard, no memory mapped only to stop a fault, no Backup edit only to silence a fault | the firmware must produce the behaviour |
| Never change RAM or CPU settings of the machines | owner rule |
| Never change an existing saved struct in the machine source | every pinned rung would refuse (section 8) |
| Never edit or overwrite firmware, Backup files, pinned rungs or old receipts; make a new named file | inputs are evidence |
| Probes (`probe-*`, `--probe-poke`) are never evidence, never a model, never a rung | section 2 |
| Every statement carries [O], [O-neg], [I], [A] or [U] | [O] = seen in a run or in bytes, [I] = follows from disassembly, [A] = chosen, [U] = unknown |
| English only in the repository; no machine-local paths or user names in tracked files | public repository |
| Do not ask the owner a firmware-internal question (a layout, a register, a default) | derive it from code; if no code decides it, choose the best-supported option, label it [A], record it, continue |
| Implement before you run: a run is only for finding the next blockage | section 5 |

## The cycle

| Step | What | Section | Output that must exist before the next step |
|---|---|---|---|
| C1 | Orient: preflight, frontier row, three sentences | 0 | `notes/eNNNN/notes.md` with the three sentences |
| C2 | Classify the blockage | A | one class name from the table in A |
| C3 | Find the cause statically and in existing run data | the procedure A names | the cause as one line with addresses and labels |
| C4 | Missing-model check and sibling cross-check | 2d, 3a | the INVENTORY row and the sibling verdict, or "none applies" with reasons |
| C5 | Write the contract | 3 | the contract list: registers, bits, INTIDs, bytes, order, each labelled |
| C6 | Hand-trace the firmware against the planned change | 8 step 2 | a written prediction: what the firmware will do after the change, 2 to 3 conditions ahead |
| C7 | Implement (model, input or tool) | 4, 8, 9 | local commit in the emulators repository, option classified, layout check passed |
| C8 | One finding run | 5, 10 | a run note with the old gates' hit counts and the new first blockage |
| C9 | Persist and push | 6 | record, claims, frontier row, INVENTORY row, NEXT_SESSION, tests green, both repositories pushed |
| C10 | Go to C1 with the new blockage | | |

Rules for the cycle:

- C3 to C6 cost no run. Bundle every change that C3 to C6 produce into the one run of C8.
- If C8 shows a bug in your own model, do not run again at once. Go back to C6: hand-trace the firmware
  write sequence against the model source line by line, fix every difference you find, then run once.
- Write the prediction of C6 into the notes **before** the run. After the run, compare. A wrong prediction
  is a finding: record what was wrong.

## 0. Before anything else

1. Run `python -m tools.research.a6700_preflight`. Read the newest frontier file in [frontier/](frontier/)
   whose `status` is not `resolved`, the open row nearest to a draw, and the last record it cites. Read
   the top entry of [NEXT_SESSION.md](NEXT_SESSION.md).
2. Write down, in one sentence each: **what is stuck** (a function, a wait, a byte), **what would move
   it** (a message, an interrupt, a register value), and **who should produce that** (unknown is a valid
   answer).
3. Get the E-id with `knowledge_map next-ids`. It is a lane id (`E67NNNNN`, for example `E6700001`);
   never continue the four-digit numbers, `knowledge_map check` refuses a new one. The printed id is
   not a reservation: if a notes folder `notes/e67NNNNN/` with that number already exists (another
   agent took it), use the next number that has neither a record nor a notes folder. Open
   `artifacts/a6700-boot/analysis/notes/e67NNNNN/notes.md`
   and write the three sentences into it. Add to it after every finding. A session can be cut off at any
   time; a finding that is only in your context is lost.
4. Use the project tools first (table in [AGENTS.md](AGENTS.md)). When a tool is missing or fails, write
   the helper as a file under `notes/eNNNN/scripts/`, and add a friction entry in
   [DEV_FRICTION.md](DEV_FRICTION.md) the same hour, with a tool sketch. Do not build a private tool set.
5. Look up every address and name you are about to study: `knowledge_map query 0x... --short`. Never act
   on a claim marked retracted, refuted or superseded.

## A. Classify the blockage

Find the first row whose sign matches. Check the signs in this order: a CP that sits in the exception
monitor makes every later sign meaningless.

| # | Class | Sign (how to see it) | Procedure |
|---|---|---|---|
| A1 | The run did not finish for a tooling reason | harness failure, log cap, guard abort, "QEMU binary not found", rung refused | 7.1 |
| A2 | The CP is in the exception monitor | gates `0x625C00` (abort handler) or `0x5F4E74` (monitor loop) hit; millions of reads of the PL011 flag register `0xF1000018`; CP uart silent | 7.2 |
| A3 | A task waits for a message that never comes | `a6700_cp_waits` names a receive wait; gate on the dispatcher shows no traffic for the id | 1, 2, then 2d |
| A4 | A synchronous call returns by timeout | the return comes thousands of epochs after the call with a non-zero status or an error report | 2d |
| A5 | A value is wrong or never produced | a reader gets a constant, zero or all-ones word; no message is missing | 2b |
| A6 | A device is polled, or an enabled interrupt never fires | `a6700_trace mmio --unmodelled`, `a6700_trace irqs --enabled-never-raised`; a page served by `cp-reg-store` (plain storage) counts as modelled there but can hide a polled status bit (2d (a)) | 2d, 3, 3a, 4 |
| A7 | A model runs but its rate or order is wrong | the handler runs, but far too rarely or too often compared with the frame rate; a callback fires once where the firmware expects one per frame | 7.4 |
| A8 | An external chip (MCU, panel, lens, codec) does not answer | the firmware sends frames on SIO or I2C, gets idle bytes, restarts, gives up | 7.5 |
| A9 | A boot-time input is missing or inconsistent | all-ones config word, a window or range check on a Backup value fails, a file expected in RAM is absent | 7.3 |
| A10 | The AP stalls | AP uart line count below the baseline (411 lines for the current lineage), no `rep_shooting`, a command the CP expects is never sent | 7.6 |
| A11 | The other processor never sends what this one needs | the CP-internal state is set only by an AP command (or the reverse) and a run shows no such traffic, or the command arrives and is queued behind an older pending command | 7.6, then 2c item 3 |
| A12 | A count dropped after a change | draw census or gate count lower than the previous run with no explanation | 7.7 |
| A13 | The transport between the machines loses, reorders or refuses something | bells, pulls or frames differ between the two sides' counters; `link REFUSE` lines in the AP `model.log`; `PCIeDMAC transfer fail` in the AP uart; harness verdict `no-dma-fail` | 7.8 |
| A14 | None of the above fits | | 2 (let one gated run name the code), then classify again |
| A15 | The run is slow | ms per epoch rises at some epoch; the CP uses its whole budget per epoch; harness wall time is far above the earlier runs | 7.9 |

A blockage has exactly one class at a time. When a procedure ends in "new blocker row", classify the new
row from the top.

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

Data that is not code but decides behaviour: the Backup volume (two BK4 blocks, section 9), the files
that a loader places in CP RAM before `cpapp-b.bin` starts (`bonobo.bin`, `idt_cam`, `DmmCfg.bin`), and
the eMMC and SD images.

Rules for the search:

- A 32-bit constant can be built in several forms. Search all of them: a literal (any alignment), a
  `movz` + `movk` pair (AArch64), a `movw` + `movt` pair (Thumb), a base plus an offset. A negative
  result must say which images and which forms were searched. "Not found" without that list is not a
  finding.
- A queue id is `[31] public, [30:28] owner (8 = AP, 9 = CP), [27:16] module, [15:0] key`. If no image of
  one side builds the id, the id is still used by that side when a run shows traffic for it.
- Zero cross-references is not absence (vtables, handler tables, pointer tables, GOT slots). Search the
  pointer value itself in the data of the image (`a6700-binsearch ptr`), then search references to the
  slot that holds it. `a6700_disasm xrefs` sees only direct branches and ADRP+ADD pairs.
- A C++ class method is reached through its vtable: find the vtable (the tool prints the class name of a
  data-ref slot), then the constructor that stores the vtable pointer, then the constructor's callers.
- A name string next to a pointer in a data table is a registry (name to function). Dump the table
  (`a6700-binsearch table`) instead of searching each entry.

## 2. When the static search is empty: let one run name the code

One static pass over the full search set (section 1) is the budget, and it gets one record. A second
static record on the same negative is not allowed. The next step is a gated run; if the run shows no such
traffic either, run the missing-model check (section 2d) and then go to section 2c, in the same session. Ask the running system, with gates on the narrow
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

## 2d. Missing-model check: before any stand-in, boundary or "external peer" conclusion

A producer that "no image contains" is very often the firmware's own driver waiting for a device that the
emulator does not model. Run this check before section 2c and before writing "external peer", "external
producer", "one-shot" or "by design" into a record or a row. It is static plus offline trace queries; it
costs no run unless step (c) says so.

**(a) Classify the stuck wait.** Any one of these four signs means "suspect a missing model":

| Sign | How to see it |
|---|---|
| A synchronous send or wait returns by timeout, not by completion | gate the call and the instruction after it: the return comes thousands of epochs later with a non-zero status or an error report; `a6700_cp_waits --rung R --run RUN` names the wait |
| A driver or task entry never runs | `a6700_trace never-ran ADDR... --run RUN` on the driver start, its ISR and the completion callback |
| The firmware polls registers that have no model | `a6700_trace mmio --unmodelled --run RUN` (rows near the stuck window) |
| An interrupt is enabled and never raised | `a6700_trace irqs --enabled-never-raised --run RUN --rung R` |

A timeout return is a failure path of the firmware. Do not read the code after it as the normal flow.

A page served by `cp-reg-store` (plain storage) counts as modelled in `a6700_trace mmio --unmodelled`, but plain storage can hide a polled status bit. When a wait returns by timeout, list the registers that the timed-out function polls from its disassembly and check each against the list of plain-storage pages (the `cp-reg-store` page list in `sony-a6700-cp.c` and `a6700_options.json`). A polled bit that lies in such a page is a missing model. Worked case E9882: the mode change `0x72494E` polled `0xF1250000 +0x0B0` bit 0, the page was plain storage, the list of unmodelled registers did not show it, and the whole display bring-up waited for the timeout. The same holds for the `cp.unmapped` catch-all: a page that no model and no `cp-reg-store` entry serves reads 0 and never stops the run, so a polled bit there is a missing model too. Check every polled register against both the plain-storage list and the catch-all (worked case E9883: the video output enable `0x724028` polled `0xF1246010` bit 0 on the catch-all and EVF channel 2 stayed at state 1).

**(b) Look the driver family up.** Take the family name from the strings and symbols of the stuck code
(`a6700_refs strings ADDR`, `a6700_refs find "REGEX"`). Then read every row marked **missing** or **stub**
in [INVENTORY.md](INVENTORY.md) for that side and match by name, base and INTID; run
`knowledge_map query <family>` and `knowledge_map query 0x<register or queue>`. A matching **missing** row
is the blocker from this moment on, whatever its "Needed for" and "Next action" columns say. In the same
pass, check whether a sibling machine already models that row (section 3a, candidate table).

**(c) Name the three facts a model needs,** each with its tool:

1. **What starts the driver or task:** `a6700_refs who ADDR` and `a6700_refs tree ADDR` on the start function
   and on the service queue's receiver; `a6700_trace never-ran` tells whether it started at all. When the
   start lies before every rung, one bounded log-only cold gate run is allowed
   (`a6700_gate_run --cold REASON` with gates on the start, the ISR and the callback).
2. **Which registers and INTIDs complete the transfer:** `a6700_refs mmio BASE` and `a6700_refs find "INT_NO_..."`
   for the static side, `a6700_trace mmio --unmodelled` and `irqs --enabled-never-raised` for the run side,
   `a6700_disasm` typed decode of the ISR for the status bits it tests and clears.
3. **What the firmware does with the result:** `a6700_disasm` typed decode of the completion callback and of
   the code after the synchronous call; `a6700_refs writes --offset OFF --base-from` for the state it stores.

**(c2) Cross-check the contract against the other simulators and the vendor kernel** (section 3a) before
the model is written. It is one read-only pass and it settles bit positions and [A] choices that the
disassembly alone leaves open.

**(d) Decide.**

- A hardware completion or status model whose contract is fully firmware-derived (registers, bits, INTID,
  order) is built now, default-on with an `=off` control (section 4; [AGENTS.md](AGENTS.md) loop item 7,
  low bar). It is a hardware model, not an opt-in stand-in.
- Data content that no firmware contract defines (for example the RX bytes of an unknown peer) is one
  explicit documented [A] assumption: the idle level of the bus. Never fabricate protocol traffic in the
  controller model. A peer that answers is a separate opt-in peer model (section 7.5).
- Then one run forward (section 5).

**(e) Only if the contract cannot be derived** (the registers or the INTID stay [U] after step (c)): record
the boundary, and in the same change set the matching INVENTORY row's "Next action" to the blocker with
the E-id and the frontier row. Then section 2c applies.

**Citation rule.** A boundary, an "external producer" or an "external peer" conclusion must cite the result
of this check: the four signs of (a) with their tool output, the **missing** rows that were considered,
and why each does not apply. A conclusion without that citation is not recorded.

**Re-arm rule.** Before a state machine is called "one-shot" or "by design", find every writer of its
guard or index with `a6700_refs writes --offset OFF --base-from` (the store usually goes through a base
register, so a search for the absolute address alone misses it), and check whether the firmware's own
re-arm path is blocked by a missing completion.

**Worked case (F31-H28 to F31-H31, E9808 to E9821, closed by E9862 and E9865).** E9808 named the
display-wake repeat producer an "external sub-micro vcom peer"; E9812 found no receiver; E9820 concluded
"firmware one-shot semantics" because the wake handler `0x731F68` writes the descriptor index DDB := 3 at
`0x731F7A`. The inventory listed CP SIO (row C13, `INT_NO_SIO0..5`, `pbl_sio_*`) as **missing** the whole
time, and nobody connected it. E9821 (claim C9431): the firmware's own id-4 handler `0x731D52` sends a
synchronous request to service queue `0x740017` and gets only a timeout about 5000 epochs later. E9862
found the real cause: the handler waits on semaphore `0x74007F`, which the boot task holds because its
first SIO transfer never completes (no INTID 444). E9865 built the SIO controller model (`cp-sio-xfer`);
in run `gate-e9871-cold` the chain `0x731D52` / `0x731C3C` / `0x731F62` runs once per frame. Three
stand-in rounds were spent on a loop that one controller model closes.

## 2c. When the producer is absent from every image

This is the case of queue `0x902804B7` (F31-H24, E9800 to E9802): the full search set is negative and no
run shows the traffic. Recording a boundary is not the next step. First run the missing-model check
(section 2d); if it matches, build the model and skip this list. Otherwise work down this list and stop
at the first item that applies:

1. **Test sufficiency with one fenced probe.** Force the state that the missing delivery would produce
   (section 2; poke file and fences in [A6700_SESSION_SETUP section 3.3](../A6700_SESSION_SETUP.md)), to
   learn whether the delivery is sufficient and what blocks next. Poke the bytes that the receiver sets
   on a successful receive when building the message itself is costly: "injection is hard" is a friction
   entry, not a boundary. Run the probe yourself: a simulator probe needs no per-probe owner yes (owner
   decision 2026-12-11). It is a fork from a snapshot rung in QEMU only and never touches the real camera.
   Then continue with the item below that fits what the probe showed.
2. **The producer is a device:** model it (section 4).
3. **The producer is software of the other processor that is idle in co-sim:** the blocker is that
   software. Open the row on that side ("what does the AP UI stack wait for") and work it now (section
   7.6); it is the frame path, not a different frontier to hand over.
4. **Only when item 3 is out of scope:** build an opt-in stand-in named `standin-*` (root `AGENTS.MD`
   section 4: contracts are added through explicit opt-in policies). Label its message format [O] from the
   receiver's decode and its trigger and timing [A]. It is never default-on, and it is not a hardware
   model. Rungs saved with it on belong to a stand-in lineage and are named so; a claim about firmware
   behaviour cannot rest on them alone. A stand-in has one purpose: to find the next real blocker behind
   the missing delivery. It is allowed only together with the missing-model check (section 2d), whose
   result the stand-in's record cites. A second stand-in on the same loop is not allowed before that
   check is repeated on the new stop.

   Counter-example (F31-H28): three stand-in rounds for a loop that the firmware closes itself.
   `standin-wake-cmd` (E9813 to E9815) delivered one wake; `standin-wake-cmd2` (E9817, analysed in E9818
   to E9820) re-armed the guard and delivered a second slot, with no second wake;
   `standin-wake-rewind` (E9821) rewound the descriptor index, with no second wake. The cause was the
   missing CP SIO completion (section 2d, worked case), which the check would have named after round one.

"Modelled boundary" is a valid end only after section 2d and item 1 were run.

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
   reaches one of six ends: a device register (model question), a Backup item (input question, section
   7.3), a message from the other processor (section 2), a state machine that waits (new blocker row,
   worked next and not handed over), a producer that no image contains (section 2d first, then
   section 2c), or an older pending record or request of the same class that never completed (walk
   that record instead: read the whole chain, older record first; see the pool-tag pattern in 7.6).

Steps 1 to 3 are automated by `a6700-trace chain <run>/cp/trace ADDR --rung R --symbols NM` (it follows copy
routines to their source and stops at MMIO, Backup reads and receives); it does not disassemble getters, decompile or
choose the next question, so steps 4 and 5 stay manual.

Rules for this walk:

- A getter that is three instructions (`movw`, `movt`, `bx lr`) is an object address: disassemble it, do
  not search for its callers first.
- When a mechanical search over many functions is needed (all callers of a getter, all stores at one
  offset), give it to the worker model with exact addresses and an exact table format (section 11), and
  keep reading yourself. Stop the search when a run could answer the same question in one step (step 3).
- A store whose pc is inside a block-copy routine (`memcpy`, an ARM `stm` loop) is not a flag write. The
  byte is data copied from somewhere: find the source block. If the source is the Backup volume, the
  value is a camera input, not a firmware decision (E9872: the 120-frame budget byte).
- An "all ones" word (`0xFFFFFFFF`) in configuration RAM is almost always a Backup item that map A lacks:
  section 7.3.
- A changed Backup or a changed reset level acts at boot. No rung of the old lineage applies: run cold
  (`--cold REASON`), save new rungs, add a preset and a named Backup for the new lineage (section 9).
- A model can be right and still not be enough. E9772's lens-detect line moved the lens state machine
  (0xF1 to 0x13) but not to the state the command needs. Record the model, record what moved, and open
  the next row; do not stack a second unrelated guess into the same run to "make it work".

## 3. Read the producer and write its condition as a contract

Once the code is named, read only that function and its direct callers:

1. `a6700_disasm disasm FILE --addr A --len N` (add `--calls` for long functions). For the CP use typed C
   from the derived Ghidra project. On the CP pass `--cp --arch thumb` (or `arm`); a wrong mode at a
   literal pool prints garbage, not an error.
2. Find how the function is reached: direct calls (`a6700_disasm xrefs`, `a6700_refs who --all`), then the
   pointer search. A handler table entry gives the interrupt number or the message id.
3. Write the condition in one line: "runs when interrupt N fires and register R bit B is set". List every
   register it reads and writes, with values.
4. Ask the knowledge map about each register and interrupt (`knowledge_map query 0x...`). Often half the
   contract is already recorded (E9212 had the SYSV block and even the arming of interrupt 0x20).
5. Check the emulator: is there a source for that interrupt, a model for that register? `rg` in
   `emulators/qemu-a6700/hw/arm/`. The gap between "firmware waits for it" and "nothing drives it" is the
   blocker.
6. For a register the firmware **writes**, list the exact write sequence with values in order (for example
   "writes `0x01000000` to B+0x10, then `0x20000000` to B+0"). The model must be checked against this
   list bit by bit (section 8 step 2). A mask in the model that clears a bit of one of these values is a
   bug (E9865: the strobe mask erased the start bit).

Label each line: [O] read from code or seen in a run, [I] follows from [O], [A] chosen without evidence,
[U] unknown. The source of a signal and its timing are usually [A]; say so.

## 3a. Cross-check with the other simulators and the vendor kernel

Sony reuses IP blocks across camera generations, so a register contract that was decoded from the
ILCE-6700 firmware often already exists as a model for another body. Before a new device model is written
(and whenever a contract has [A] or [U] items), run one read-only survey and compare offset by offset:

| Source | Where | What it gives |
|---|---|---|
| Sibling machines in the emulators checkout | `emulators/qemu-a6400/qemu-overlay/hw/misc/` (`cxd90014_sio.c`, `cxd90014_evsel.c`, `cxd90014_vph.c`, `cxd90014_gpio.c`), the `qemu-a7c` and `qemu-a7rm3a` overlays and their `docs/` (`A7C_BRINGUP.md`, `CHANGES.md`) | a working model of the same IP family: start, done, ack and enable bits, strobe versus stored bits, what a missing peer returns |
| The Unicorn machine of this repository | `src/a6400/devices/cxd90045_peripherals.py` and its evidence ids | the same contracts, checked against a live ILCE-6400 |
| The Sony GPL kernel | `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel` (`drivers/udif/mach-cxd900xx/`, `include/mach/`, `drivers/misc/`) | vendor code: block bases, strides, IRQ numbers, GPIO-to-IRQ mapping, timer semantics |
| Upstream projects | [RELATED_REPOSITORIES.md](../RELATED_REPOSITORIES.md) | leads, pinned to a commit |
| Upstream QEMU | `hw/ssi`, `hw/char`, `hw/timer` of the build tree | structure for a device of the same shape, as a pattern only |

Rules:

- Judge "same IP" by offsets and bit positions, not by name. A match on every decoded offset is the same
  family; say so in the record and cite the file.
- A sibling model is another project's reverse engineering, not vendor truth: it confirms or corrects an
  [I] or [A], and it is cited as an independent same-family reference. Only the GPL tree is vendor code.
- Where the sibling and the ILCE-6700 firmware disagree, the firmware decode wins and the disagreement is
  recorded.
- Shared guesses count once: if both models rest on the same constant, that is one inference, not two.
- Record what no source has (the survey's negative list), so the next session does not repeat it. Known
  negatives (E9867): the PCIe doorbell stage, the MTG block at `0x9A0` with its 54 MHz clock, the VPH
  scan-out ports, any AP-to-CP shared window, any Bonobo MCU model.

### Sibling models are candidates for every other missing peripheral, not only the one at hand

The survey is not limited to the block that is stuck today. Every row marked **missing** or **stub** in
[INVENTORY.md](INVENTORY.md) may already have a model in a sibling machine. So:

- In step (b) of the missing-model check (section 2d), look for a sibling model of the matched row in the
  same pass as the INVENTORY lookup.
- When a row becomes the blocker, or when a model is about to be written for any reason, list the device
  files of the sibling machines (`ls emulators/qemu-*/qemu-overlay/hw/*/` in the emulators checkout, and
  the device classes in `src/a6400/devices/`) and compare the candidate by offsets and bits before any
  disassembly-only specification is written.
- A sibling model that matches is ported, not rewritten: keep its contract, replace only what the
  ILCE-6700 firmware decodes differently, and name the source file in the model header and in the record.
- Write the result into the INVENTORY row ("sibling model: file, verdict same family / similar / unrelated,
  E-id"), including a negative result, so the comparison is done once per row.
- When the firmware touches several unmodelled blocks in the same window, port all matching sibling models
  in one change and test them in one run (E9870: ADC, TPU, event router unit 1 and twelve register pages
  in one build).

Starting list of candidates (file names in `emulators/qemu-a6400/qemu-overlay/`; the a7c and a7rm3a
overlays carry copies and `hw/display/sony_fbview.c`). Each pairing is a lead [I] until the offsets are
compared. "done" names the ILCE-6700 option that already exists.

| Sibling model | INVENTORY rows it may serve | State |
|---|---|---|
| `hw/misc/cxd90014_sio.c` | C13 (CP SIO; same family, E9867), A12 (AP SIO ch0..2, same base and stride in the GPL platform table) | CP done: `cp-sio-xfer` (E9865); AP open |
| `hw/misc/cxd90014_evsel.c` | the CP event-router units behind `cp-vph-sync` and `cp-camv-sync` (same register map, E9867) | done: `cp-vph-u2-compare`, `cp-vph-sync-frame` (E9866), `cp-evsel-u1` (E9870) |
| `hw/misc/cxd90014_gpio.c` | CP GPIO C11 and the AP GPIO block (same IP as the GPL `gpio-sn.h`, E9867) | compared |
| `hw/misc/cxd90014_adc.c` | C16 (CP PBL ADC, key and mode-dial ladder), the AP ADC behind A37 | CP done: `cp-adc` (E9870) |
| `hw/misc/cxd90045_tpu.c`, `cxd90045_touch.c` | CP TPU, touch panel input | TPU done: `cp-tpu` (E9870); touch open |
| `hw/misc/cxd90014_vph.c`, `hw/display/sony_fbview.c` | A36 (display output and scan-out; similar family only, E9867) | open |
| `hw/misc/cxd90045_jpeg.c` | C19 (CP hardware JPEG codec) | open |
| `hw/misc/cxd90045_lens.c` | X2 ("Bonobo" lens MCU behind CP SIO), the LIF path | no Bonobo protocol in it (E9872); see section 7.5 |
| `hw/misc/cxd90045_audio.c` | X3 (audio behind CP SIO) | open |
| `hw/misc/cxd90045_i2c.c` | A6 (I2C) and X5 (I/O expander) | open |
| `hw/misc/cxd90045_bcm4339.c` | X4 (Wi-Fi/BT module) | open |
| `hw/misc/cxd90045_cam.c`, `cxd90045_camcore.c`, `cxd90045_dfe.c`, `cxd90045_fe.c`, `cxd90045_imola.c` | A32 and C9 (camera front-end and media blocks) | open |
| `hw/timer/cxd4115_timer.c` | hardware timers, A10 (WDT on timer channel 16) | open |
| `hw/misc/cxd90014_p2s.c`, `cxd90014_sa.c`, `cxd90014_regfile.c` | `cp-idt-sa` (opt-in) and `cp-reg-store` came from these (E9870); check the rest when a block with no model is touched | partly done |

Worked case (E9865 to E9867): the CP SIO controller was specified from disassembly with the interrupt
enable at `B+0x10` bit 0 and stored ack bits. The first cold run completed the block and raised nothing.
The a6400 model `cxd90014_sio.c` already had `+0x10 = 0x01000000` and write-only ack strobes for the same
block, and the a7c notes already recorded that echoing the TX data as the reply of an absent peer ends in
an error. `cxd90014_evsel.c` had the unit-2 compare-against-counter timer contract offset for offset, and
the kernel `hwtimer.c` confirmed the compare semantics. The survey would have saved the first run.

## 4. Model only the gap

- The model does what the contract names and nothing more: no reply, no memory write, no status bit that
  the firmware did not test.
- Keep it layout-neutral when the output is derived from saved state (no new struct field, no new qdev
  property); new saved state goes into a new struct with its own vmstate blob that is registered only when
  the option is on. Otherwise every pinned rung refuses.
- A hardware model is default on with an `=off` switch (owner decision 2026-12-10). A stand-in, a peer
  model built from the firmware's parser, or a host-written reply is not a hardware model and stays
  opt-in.
- The step-by-step build procedure is section 8.

Which kind of thing you are building decides the default:

| Kind | Example | Default | Named |
|---|---|---|---|
| Controller or SoC block, contract from firmware, sibling or GPL kernel | `cp-adc`, `cp-vph-u2-compare` | on, with `=off` | `cp-<block>` / `<block>` |
| Plain register storage for pages the firmware reads back | `cp-reg-store` | on, with `=off` | `cp-reg-store` (add the page to the list) |
| Correction of a fence or limit inside an existing model, proven by an offline replay | `cp-link-pull-slots` | on, with `=off` | `<model>-<what>` |
| Controller whose data path returns the idle level for an absent peer | `cp-sio-xfer` | opt-in until a healthy rung of the new lineage is pinned, then on | `cp-<block>` |
| Peer chip protocol derived from the CP's own parser | `cp-sio-peer-bonobo` | opt-in | `cp-<bus>-peer-<chip>` |
| Stand-in for software of the other processor | `standin-wake-cmd` | opt-in, own rung lineage | `standin-*` |
| Boot-time input (Backup variant, preload) | `ms-lg-ring`, `bonobo.bin` at `0x09108000` | chosen by the preset | section 9 |

## 5. One run forward, then stop reading

- Start from the nearest pinned rung with the gates of the old blocker still in the gate file. The run
  answers two questions at once: did the old blocker move (its "zero hits" gates now hit), and what fails
  next (the gates that keep repeating to the end of the window).
- Save rolling rungs (`--save-tag`, `--save-every`) and pin the one the next step continues from. Pin only
  a rung that was saved while both processors were healthy (section 10).
- Do not run again to confirm. The next run is for the next blocker.
- This does not conflict with the observer-free rule (root `AGENTS.MD` section 4, E9211). A log-only gate
  run (gate plugin, no gdbstub, no single-stepping) is observer-free, so the finding run itself is the
  control for a "stops here" claim. A second run is needed only when the stop was seen under gdb or
  single-stepping, or in a probe.
- A control run with an option off is allowed only when a count dropped and static reading cannot say why
  (section 7.7). It is one run, named `ctl-*`.

## 6. Persist before continuing

In this order, so an interruption loses little:

1. Notes file `notes/eNNNN/*.md` (always first, after every finding).
2. Evidence record `docs/evidence/<id>-<slug>.md` (slug under 120 characters; static claims and finding
   runs; probes only as run notes or their own record). Use the newest record as the template. A record
   has: inputs and tool identities (binary tag and sha256, preset, Backup name and sha256, gate file),
   the exact command, what was observed with labels, what was assumed, failures and failed receipts,
   what it supersedes, the next boundary.
3. When a record is wrong: add a dated correction note to the old record (mark the sentence superseded,
   never delete it) and fix every claim that repeats it.
4. Frontier rows in `frontier/F<n>.toml`, then `frontier_check`. A decided row is `supported` or
   `refuted`; a new blocker is a new open row that states the stuck thing, the address, its content in a
   rung and the next tool call.
5. Map claims in `docs/map/sources/qemu-a6700.toml` (the C id that `knowledge_map next-ids` prints,
   `C67NNNNN`; count up from it for further claims), then `knowledge_map build` and
   `check`.
6. Ledger names with `annotations add ... --evidence E#### [--no-apply]` for every function, field and
   slot you decoded with confidence. Uncertain names are not added.
7. [INVENTORY.md](INVENTORY.md): the row's state, option name, "sibling model: file / none", E-id.
8. [NEXT_SESSION.md](NEXT_SESSION.md): a new top entry with the state, the default changes, the local and
   pushed commits, and the one next step.
9. [DEV_FRICTION.md](DEV_FRICTION.md): one entry per tool problem (take the id from `Next free id`; if
   that id already exists, use the next unused one and fix the line). Count an existing entry up instead
   of duplicating it.
10. `a6700_summaries --write`; `a6700_tests --with-pins`; `claim_coverage --check`. Read only the final
    `Ran N tests` / `OK` / `FAILED` lines.
11. Commit per repository, emulators first. `git pull --rebase --autostash`; `git add -N <new files>`;
    `git commit -o <your own files> -m "..."`; `git push origin main`. Never add untracked folders you
    did not create (`notes/`, `tools/experimental/`). Git-ignored data (rungs, Backup files, binaries) is
    never force-added.

What is not durable: a note under `notes/eNNNN/` alone, a number in your reply, a name you used in a
script. A run that only narrows a question gets a run note in [RUN_NOTES.md](RUN_NOTES.md) instead of a
record.

When to push the emulators repository: push when the default path is known to boot at least as far as
before the change (a finding run of the default preset reached the previous blocker or passed it). Until
then keep the commits local and list them in NEXT_SESSION.

## 7. Procedures for the other blockage classes

### 7.1 The run did not finish for a tooling reason (A1)

1. Read the launcher log and the last lines of `stderr.log` of both sides. A tooling stop is not a guest
   finding; do not write a guest claim from it.
2. Known causes and their fixes:

| Message or sign | Cause | Fix |
|---|---|---|
| guard abort on `stderr.log` size | host log cap (256 MiB default) | set `A6700_LOG_CAP_BYTES`, or remove a noisy `--qemu-arg` log option |
| "QEMU binary not found" from WSL | the Windows venv python was used through WSL interop | use the WSL venv python (`a6700_env` prints it) |
| rung refused: layout | the binary's saved-state layout differs from the rung's | use the preset that names the rung's binary, or the rung's `layout-rebind.json` through `A6700_REBIND_QEMU`; never edit the rung |
| rung refused: option or eMMC identity | the run lacks an option or image the rung recorded | pass the `--cp-opt` / `A6700_EMMC` the message prints |
| launch dies at once when started with `nohup`/`setsid` through `wsl.exe` | process group is killed with the shell | put the launch in a script file and run the whole call with `run_in_background` |
| `a6700_gate_run` false alarm on an option (F-233) | launcher check | use the wrapper `notes/e9865/scripts/gate_run_wrap.py` and count the friction entry up |
| a tool needs `capstone` in WSL (`a6700_cp_waits`) | missing module in the WSL repository interpreter (`a6700_env` "repo interpreter") | `pip install capstone` into that interpreter (done 2026-12-12) and pass `--store` with the store root (`a6700_cp_waits --store ROOT --rung R --run RUN --all`); the Windows venv cannot read the symlinked store |
| host or store runs out of space (`df` low, "No space left", the launcher prints `store retention ... removed`) | rungs, run overlays or build trees piled up; C: is the drive under the WSL disk | dry run `venv/bin/python -m tools.research.a6700_store_gc` (apparent sizes), then `--apply` (prints the real free-space delta), add `--trees` for old build trees; if `df /mnt/c` stays low, stop all runs and run `scripts/compact_wsl_disk.ps1` from an elevated PowerShell on Windows (section 3.2.1 of A6700_SESSION_SETUP.md) |
| hung: no epoch progress for `--hung-after` seconds | one side spins without yielding | this **is** a guest finding: classify again (usually A2) |

3. Relaunch once the cause is fixed. A relaunch for a tooling failure does not count as a second run.

### 7.2 The CP is in the exception monitor (A2)

Sony's exception handler turns every abort into an endless console poll. The poll is the symptom, not the
cause. The PL011 model is correct when the flag register reads `0x90` (TX empty, RX empty).

1. Confirm: gates `0x625C00` (abort handler) and `0x5F4E74` (monitor loop) hit once each; note the epoch
   and icount of the first.
2. Get the faulting pc and registers from the exception frame, not from the poll loop. Either
   `a6700_trace who-wrote` on the frame area written by the vector stubs (`0x128190..0x128400`), or read
   the frame in a rung saved after the fault (`a6700_ram --rung R --cp ADDR --words`). With
   `--trace-insn cp:LO-HI` in the run the pc is in the trace directly.
3. Disassemble the faulting instruction and decide which of two kinds it is:

| Kind | Sign | Next |
|---|---|---|
| Deliberate assert | `movs r0,#0; str r0,[r0]` or a store to a constant invalid address, reached from a counter or a status test | 7.2a |
| Accidental fault | a load or store through a register that holds a small or garbage value | 7.2b |

**7.2a Deliberate assert (watchdog).** The firmware gave up on something earlier. Find what:

1. Find the condition that guards the assert: the counter that ran out and the status it tested. Read the
   counter's initial value from the image bytes and from the rung; find what decrements it (per frame, per
   retry, per tick) by counting the hits of the function in the run.
2. Find what would have made the status "good": list every static writer of the status
   (`a6700_refs writes --offset OFF --base-from`, a `movw`/`movt` constant scan) and read the state values.
   The assert is usually tied to an earlier failure state of a driver (E9872: Bonobo download state 6).
3. Do not be misled by a coincidence of counts: two things that both run once per frame have equal hit
   counts without being related. Relate them by the data they share, not by the count.
4. The blockage is the earlier failure. Classify **that** from the top of section A (often A8).
5. Never silence the assert through its budget byte, a Backup edit or a patched branch.

**7.2b Accidental fault.** Walk the bad pointer back (section 2b): which register, loaded from where,
computed from what. The chain ends in one of: a failed range or window check that left a base at zero
(input problem, 7.3); a device register that returned zero (model problem, 2d); memory the real loader
would have filled (preload problem, 7.3). Never map memory at the faulting address.

Worked case (E9870 to E9872): the poll looked like a UART fault. The frame gave pc `0xA5089A`, a byte load
from `0x29070`; the base was zero because the window check on Backup key `0xFA0009` failed; the key was
the all-ones sentinel in Backup block a. Fix: an input (section 7.3), not a model. The next stop was a
deliberate assert at `0x411FD2`, 120 frames after the Bonobo download had failed.

### 7.3 A boot-time input is missing or inconsistent (A9)

Inputs are the Backup volume and the files a loader places in CP RAM. The emulator loads them through the
preset; nothing in the firmware "produces" them.

1. Identify the store the lookup reads. Config lookups such as `0xBCCEDA` read Backup **map A**: the BK4
   block at CP PA `0x04000000`. Map B is the block after it. The maps are positional: the firmware has no
   sequence, checksum or generation rule (E9872). `DmmCfg.bin` is a different stream; do not confuse them.
2. Read the raw item in every available Backup file with `tools.research.cp_volume lookup` (stock
   `Backup.bin`, the current overlay, the other block). Record the bytes.
3. Decide by this table:

| Finding | Action |
|---|---|
| The item is the unset sentinel in map A and has a real value in the other block | make map A the block that passes the firmware's own checks: a new named Backup variant (`cp_volume slot <file> ring`), label [A], section 9 |
| The item is absent from map A, present in map B | add it with the overlay builder (`a6700_cp_backup_overlay`, `make-mapb`): the camera's own value, label [A] for the placement |
| The item is absent from every block | it is not an input: go to 2b and find who writes it at run time |
| The value points at a file the loader places (window table, placement manifest) | preload that file at the manifest address through the preset's `cp_preloads` (size and sha256 checked, overlap refused) |
| The value is a real camera setting that leads to a failure path | keep it; the failure is real, classify what the firmware waits for |

4. Before the run, check the path after the fix by hand: the window or range check with the new value, the
   page-table lookup for the resulting address (is it mapped in a rung?), and the next consumer of the
   data.
5. An input change acts at boot: run cold, new lineage (section 9).
6. Never guess a value, and never invent a file. If the file is in no image, say so in the INVENTORY row
   and stop at the boundary (2c).

### 7.4 A model runs but its rate or order is wrong (A7)

1. Count hits per second of guest time for the handler, its interrupt and its consumer
   (`a6700_gate_run --summarize`, `a6700_trace irqs`). Compare with the firmware's expectation: one per
   frame (33.366 ms for VPH_PNL at every second tick), one per transfer, one per timer period.
2. Read how the firmware programs the block: is a timer register a period, or a compare value against a
   free-running counter? Is an event level or edge? Is a bit a stored value or a write-only strobe? Check
   the sibling model and the GPL driver for the same register (section 3a); these three questions are the
   usual errors.
3. Fix the model, hand-trace one full period, run once. Worked case E9866: unit-2 timers were modelled as
   periods; they are compare values on a 1 µs counter. Frame apply went from 2 hits to 2756.

### 7.5 An external chip does not answer (A8)

The controller (SIO, I2C) is hardware of the SoC and gets a default-on model. The chip behind it is a
separate thing.

1. Make sure the controller model is right first: the transfer completes, the interrupt fires, RX holds
   the idle level. An absent chip returning idle bytes is correct hardware behaviour.
2. Read what the firmware does with idle replies: retry count, restart count, give-up state, and whether
   boot continues. Write the state values down (E9872: state 5 = 30 timeouts, 6 = more than 5 restarts,
   3 = OK).
3. If boot continues and nothing later asserts, leave the chip unmodelled and move on.
4. If something later depends on the chip (an assert, a state that never becomes "good"), build an opt-in
   **peer model** from the CP's own parser:
   - Decode the reply handler: which RX bytes it reads, what it compares them with, what it ignores.
   - Decode the TX frame builder: header bytes, lengths, checksums, which bytes enter the CP's own sums.
   - Write the peer rule so that the model writes only the bytes the firmware reads; everything else stays
     idle. Label every byte: [I] from the parser, [A] where the parser does not constrain it.
   - **Offline replay before building:** take the TX frames of an existing run trace, apply the peer rule
     in a script, step the CP's parser arithmetic in the same script, and show that the accept branch
     would be taken. If it cannot be made to match, stop and record; do not build.
   - Check whether the chip's own firmware is available (for example `bonobo.bin`) and whether true
     replies can be derived from it; say so. Do not emulate the chip's CPU.
   - The option is `cp-<bus>-peer-<chip>`, default off, bound to one channel, with a log of the first 64
     frames and exit counters.
5. Hand-trace what the firmware does after the peer accepts (the next 2 to 3 requests). If their accepted
   replies are fully determined by the parser, add them to the same model; if not, they are the predicted
   next blockage.

### 7.6 The AP stalls, or the other processor never sends what is needed (A10, A11)

1. Find where the AP stops: the last uart line and the line count against the baseline; `rep_shooting`
   present or not; `a6700-ap-tasks --rung R` for what each task waits on; `a6700-trace cov-modules` for
   which module ran last.
2. Find what the stuck side expects from the other side, as a named command: on the CP the receiver's
   decode gives the command id; on the AP `a6700_strmap search` gives the function-name strings
   (`infra_wrapper_bb::detail::vdf_*`), `a6700_strmap callers FUN --depth 3` gives the callers, and the
   vtable class name of a data-ref slot names the sequence class (`model::sequence_display_setup`).
3. Decide which side is the cause. If the sender's sequence class never runs because the AP stalled
   earlier, the earlier AP stall is the blockage: the missing command is a consequence, not a second
   problem. Record it as such and work the stall.
4. Work the AP stall with the same classes of section A on the AP side (a wait on a CP reply is A3 on the
   AP; a device poll is A6).
5. If the existing run has no gates on the side in question, you cannot tell "never ran" from "ran and
   returned early". Do not guess. Do all static work first, then write the gate list for the one next
   run so that it separates the cases, and say in the notes what each count pattern means:
   - the sequence's `run()` method: 0 hits = nobody requested the sequence;
   - the command wrapper it calls: `run()` above 0 and wrapper 0 = `run()` returned early (read its early
     returns before the run and gate the tested values);
   - the OSAL send set (`gates/e9771_ap_gates.txt`): wrapper above 0 and no arrival at the receiver = lost
     on the way;
   - the receiver's entry, its accept test with the tested register, and the first instruction after the
     accept: arrival above 0 and the accept path 0 = the receiver rejects (read the tested word).
   AP user-space gates need signatures that are unique in the library (`--signature LIB GHIDRA_ADDR
   NAME`); drop an entry whose signature occurs more than once.
   An AP osal-send gate must log registers for the hits of interest. The per-hit REGS cap (`max=6000`,
   F-072) ends before the late sends, so the two panel-out sends were not in the log (E9879). Start the
   window at a named gate with the gate-file suffix `after=GATE`, for example
   `E9767_AP_OSAL_SND rel 5e60 <signature> regs=x0,x1,x2,x30 deref=x1:48 after=E9874_AP_SET_PANEL_OUT max=60`
   (syntax: [A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md) section 3.2; example gate files under
   `notes/e9879/scripts/`).
   To read the payload of an AP command, put the CP-side `deref=` gates at the receiver and the forwarder
   (the bytes arrive there, for example `deref=r1+0x0:0x14` on the forwarder case and on the function that
   builds the forwarded message); no tool prints the AP payload from the AP side.
6. A C++ sequence class that has no direct callers: its methods are reached through the vtable, and the
   object is created by a factory keyed by a sequence id. Find the request side, not the constructor:
   search for the function-name strings of the class (`'void model::sequence_x::run()'`), read `run()`
   for the conditions it tests, and gate `run()` in the next run. Tables of `sequence_*` name strings are
   logging tables, not factories.
7. A receiver that rejects a command usually tests a mode word that an earlier command or the boot
   sequence set (E9874: `SetOsdLayout` arrives, and `IsOutSel` rejects it because the boot sequence
   selected output 5). Walk that word back with section 2b.
8. A command record waits in a pool for an event tag (E9879). When the receiver accepts the command, the
   Activate stage queues a record and a later stage (phase 2, Execute) runs only when a pool walk finds
   the record's tag. Find the pool walk function (here `VDF::SubsystemFactory::walkPoolByTag`
   `0x6D138C`), gate it with the tag register (`regs=r0,r1,r2`, plus `r14`, `after=` the receive gate),
   list the tags that occur, and compare them with the record's tag field (`+8`). A record whose tag never
   occurs names the missing event: its emitter is the next blocker. Records queue behind an older pending
   record of the same class (the Activate counts them and may emit a deferred type), so read the whole
   chain with a gate on the counting loop, older record first, and walk the oldest pending record, not
   the one you sent.
9. Only if the sender is out of reach: 2c item 4 (stand-in).

### 7.7 A count dropped after a change (A12)

1. Compare like with like: same rung, same window, same analyzer. Check that the analyzer reads the run
   you gave it (`analyze_e9859.py` ignores its run argument, F-272); prefer the run's own exit counters.
2. `a6700-gatelog diff RUN_A RUN_B` gives the first differing gate hit; `a6700_trace diff` works only for
   two runs from the same rung.
3. If the first difference is explained by the change (a new interrupt source shifts timing), record the
   drop with its cause. If not, one control run `ctl-*` with the newest option off is allowed.
4. An unexplained drop is recorded as open in the frontier row; it does not block the frame path.

### 7.8 The transport between the machines (A13)

The two machines are the right base (E9869): the real AP and CP have separate RAM, interrupt controllers
and timers and share only a PCIe link. Problems caused by the split are transport problems.

1. Search the AP `model.log` of the run for `link REFUSE`. Each line names the fence that refused and
   why. A refusal is the AP machine's own validator speaking, not the guest: the guest only sees the
   failed transfer afterwards (`PCIeDMAC transfer fail` from `pcie-if.ko`).
2. Compare the two sides' counters at exit (bells sent and received, pulls, ring heads, `bell_line_edges`).
   `a6700-linklog` reads the link log (build it first: `cargo build --release` in
   `tools/native/a6700-linklog`).
3. Decide:

| Finding | Meaning | Action |
|---|---|---|
| Counters differ between the sides | the harness or `cp-link` lost something | fix the transport, not a device model |
| Counters match, refusals exist | a fence in the link model is stricter than the real link (a table too small, a lifetime rule too short) | 4 |
| Counters match, no refusal | the transport is not the cause | classify again |

4. For a refusing fence: collect the refused requests and the announcements from the log, write the
   lifetime or size rule the real link has (from the firmware of the announcing side), and **replay the
   log offline** under the new rule in a script: every refused request must be accepted and nothing that
   was never announced may pass. Only then change the model. The fence stays a real check; it is
   corrected, never removed. New state goes into a new struct with its own blob (section 8). Worked case
   E9874: the 64-entry pull-descriptor ring evicted announcements before the AP drained its backlog;
   61 legitimate pulls were refused.
5. Do not merge the machines or add shared memory to fix one symptom.

### 7.9 The run is slow (A15)

Method of E9880:

1. Read the per-phase timers in the harness log (`harness.json` `timebase.wall_s`: run, sample, sync) and the ms per epoch in 1000-epoch blocks of `harness.log`. Find the epoch where the rate steps.
2. Read the CP budget use per epoch (coverage dumps, `busy.py` style): a CP that uses its whole instruction budget (500000 per 1 ms epoch) is the long pole of every epoch.
3. Measure short A/B windows (3000 epochs) from a rung before and after the step, with and without gates and `--trace cp`, one change at a time; the run-to-run spread is 1 to 1.5 ms per epoch.
4. Query the hot blocks of the saturated window (coverage dump differences, call counts per ms of the hot functions and their callers).

Findings of E9880: after the AP's first screen (epoch ~30250) the CP saturates; `--trace cp` costs about a third of the epoch there (a callback per CP memory access); the boundary poll cost four QMP commands per machine and is one command with the machine property `timebase-boundary`. A CP that burns its whole budget in lock and unlock calls of one driver is a sign of a retry storm. Treat it as a blockage lead (class A6 or A4: which status does the driver poll, and does a model hold it), not only as a speed problem. Worked case: the driver `0xBE2AE8..0xBEF61A` polling the plain-storage page `0xF4810000` (F31-H37). Gate logs of the saturated phase are not repeatable between runs; do not compare them.

## 8. Implementing a model: fixed steps

Machine code is in the `emulators` checkout (`emulators/qemu-a6700/hw/arm/sony-a6700.c` for the AP,
`sony-a6700-cp.c` for the CP, `a6700_options.json`). Read `emulators/qemu-a6700/AGENTS.md` once.

1. **Contract list.** From sections 3 and 3a: every register offset, bit, INTID and timing value with its
   source address and label. No line without a source.
2. **Hand trace (mandatory, before any build).** Take the firmware's write and read sequence from section
   3 item 6 and walk it through your planned model code line by line, writing the model state after each
   access. Check in particular:
   - which bit position the firmware tests or sets (count the hex digits: `0x01000000` is bit 24);
   - every mask in the model against every value the firmware writes;
   - strobe bits (write-only, read as zero) against stored bits;
   - the order: is the interrupt enabled before the start bit is written, and does the model raise an
     interrupt that was enabled later;
   - what the ISR reads to find the cause and what it writes to acknowledge, and that the model lowers the
     line on that write.
   Then walk forward: what does the firmware do after completion, for 2 to 3 conditions. Write this as the
   prediction.
   **Replay before building.** When an existing run log or trace holds the inputs your model will see
   (TX frames, announcements, register write sequences), apply the planned rule to them offline in a
   script and check the outcome the firmware needs (the accept branch, zero refusals). Use the real
   firmware code in Unicorn when the arithmetic is not trivial. A rule that cannot be made to pass
   offline is not built.
3. **Write the model.** New state lives in a new struct. Its vmstate blob is registered only when the
   option is on. The option is a bool in `SonyA6700MachineState` / `SonyA6700CpState`. Derive outputs from
   state that is already saved where possible. Add an exit line with counters (`a6700-cp-counters: ...`)
   and log the first N events; counters are how the run is judged.
4. **Declare the option** in `a6700_options.json` in the format of its neighbours (one block per option; do
   not duplicate a block).
5. **Layout check before the build:**
   `tools/native/a6700-layout-src/target/release/a6700-layout-src check-source --tree <emulators>/emulators/qemu-a6700`.
   Exit 1 means the change alters the saved layout: fix the change, never the check.
6. **Small harness.** If the logic has arithmetic or a state machine, test it outside QEMU (a C or Python
   file under `notes/eNNNN/scripts/` that feeds the firmware's write sequence). This catches what a cold
   run would otherwise cost.
7. **Build** in the private tree: `build_qemu.sh` with `A6700_BIN_ID=<eNNNN-short-name>`; the binary lands
   under `~/qemu-a6700-build/bins/<tag>-<sha8>` in WSL and the plugins under
   `artifacts/a6700-boot/plugins/<tag>`. Record the sha256.
   Reuse **one** long-lived incremental working tree for every experiment (`~/qemu-a6700-build/<working-tree>`:
   the same second argument each time, `ninja` rebuilds only what changed, each result is frozen under `bins/`);
   a frozen binary does not depend on its tree. A new private tree is a 1.4 GB copy and needs a reason in the run
   note (a parallel build by another agent, an older machine base). `a6700_store_gc --trees` deletes old trees and keeps
   `bins/`, the base trees, the newest tree and the trees of the newest preset (A6700_SESSION_SETUP.md 3.2.1).
8. **Classify the option** in `tests/test_a6700_default_on.py` (hardware on, or opt-in). An unclassified
   option fails `a6700_tests --with-pins`.
9. **Preset.** If the binary or an input is new for the lineage, add a preset in
   `tools/research/a6700_gate_run.py` (`--list-presets` shows the format). Old rungs load under a new
   default-on option through `A6700_REBIND_QEMU`.
10. **Commit locally** in the emulators repository; one commit per model; the message names the option
    with the exact name the code accepts. Push per section 6.

Mistakes that cost a run each: enable bit read as bit 0 instead of bit 24; a strobe mask that erased the
start bit; a timer modelled as a period instead of a compare value; a model built from disassembly while a
sibling model had the answer.

## 9. Inputs, presets and lineages

- A **lineage** is: one binary identity (or a rebind chain), one Backup variant, one set of preloads, one
  set of boot-time options. Rungs belong to exactly one lineage. A preset names a lineage.
- Current head of the cold path (2026-12-12): preset `e9883-head` (binary `e9883-vout-ready-c5911a99`,
  emulators `3e53b79`), healthy rung `e9883c-e32000` (pinned), CP Backup `ms-lg-ring` (default; slot-ring
  layout of `ms-lg`, [A], E9872), `bonobo.bin` preloaded at CP PA `0x09108000`, CP options
  `cp-vph-pnl-frame cp-camv-sync cp-mtg-ref-tick cp-sio-window cp-sio-xfer cp-sio-peer-bonobo` (the preset
  carries them); `cp-disp-latch` and `cp-vout-ready` are default on. Read the top of
  NEXT_SESSION for the head of the day; this line goes stale.
- Anything that acts before the first rung (Backup, preload, reset level, an option the boot code reads)
  needs a **cold** run (`a6700_gate_run --cold REASON`) and new rungs. Loading an old rung after such a
  change tests nothing.
- A new Backup variant is a new file with a new pinned name in `a6700_runspec.py` (`BACKUPS[...]`), built
  by a tool (`cp_volume slot`, `a6700_cp_backup_overlay`), with its sha256. The previous default stays
  selectable. `a6700_setup` must be able to rebuild it.
- A preload is declared in the preset (`cp_preloads`: address, file, size, sha256). The file is real
  firmware data at the address the firmware's own tables name.
- When no firmware code decides an input question (which block is map A), choose the variant under which
  the firmware's own checks pass, label it [A] with the reason, and record what stays [U].

## 10. Runs: the fixed recipe

A run is launched only when sections 3 to 9 left nothing that could be decided without it.

1. **Choose the start.** The nearest pinned healthy rung of the current lineage; cold only when section 9
   requires it or no healthy rung exists.
2. **Write the gate file** (`notes/eNNNN/scripts/<name>.cp_gates.txt`, AP likewise). It always contains:
   - the old blocker's gates (the ones that had zero hits);
   - the gates of what your change should make happen (start, ISR, completion callback, accept branch);
   - both outcomes of every decision you predicted (match and mismatch, retry and give-up);
   - the health gates: abort handler `0x625C00`, exception monitor `0x5F4E74`;
   - the frame-path gates: display chain `0x731D52` / `0x731C3C` / `0x731F62`, VPH frame apply
     `0xBCC2C2`, OSD post `0xBA525A`, GO `0xB44A36`;
   - the control gates of the previous run of the lineage (copy them).
   Check each address is an instruction start (`a6700_refs check`).
3. **Launch** with `a6700_gate_run`: `--preset`, `--cp-opt` for opt-in options, `--gates-cp/--gates-ap`,
   `--epoch 60000` (shorter when the blockage is early), `--trace cp` (or `both`), `--save-tag <tag>`
   `--save-every 10000`, `--name <eNNNN-what>`. Add `--trace-insn cp:LO-HI` around code where you may need
   the exact pc, `--watch` for a value walk. Validate with `--dry-run` first. Launch from a script file in
   the background and wait with a polling script; never a foreground `sleep`.
   - Use `--trace cp` on short finding runs or windows, not on full 60000-epoch runs unless the tables are needed (7.9).
   - Pass `--like RUN` so that the rolling rungs go to the store and not into the repository's `artifacts/a6700-boot/snapshots/cosim`.
   - `--trace-insn` keeps only the last range given.
   - `--trace cp` has no window: `--window` applies only to `--trace-insn`.
   - `--save-keep K` keeps the newest K rungs only; it cannot keep specific epochs (pin the rung you need after the run).
   - A per-gate `max=` cap hides later hits of periodic functions: gate a rare call site instead, or use `a6700_trace callers`.
   - `set_flg` has two entry points: task context `0x5DD46C` and ISR context `iset_flg` `0x5DD6B4`; gate both.
   - A freshly built binary needs a preset (or `--qbin` plus the plugin override). When a default-on option is not inert for the pinned rungs, the old rungs do not load as a lineage: make a cold run and a new lineage.
4. **One run.** Relaunch only for a tooling failure (7.1).
5. **Read the result in this order:** verdict and harness failures; health gates (if the monitor loop hit,
   everything after that epoch is void); the old blocker's gates; your predicted gates against the
   prediction; the exit counters of the models; AP uart line count and last line; the frame-path gates;
   the first gate that stops hitting or repeats to the end (the new blockage).
6. **Rungs.** A rung is healthy when it was saved before any abort and both sides make progress after it.
   Pin the healthy rung nearest before the new blockage: append one line `<rung>  # <epoch, run, binary,
   options, why>` to the file `PINNED` in the pair root (`~/a6700-store/cosim/PINNED`, written from WSL with a
   script file, for example `printf '<rung>  # ...\n' >> ~/a6700-store/cosim/PINNED`). `a6700_store_gc` keeps
   every tag in that file (`--pin TAG` only protects for one call). Used for `e9874c-e20000` (E9877). Rungs saved after an abort are named in the run
   note as not pinnable and are never used as a start.
   Rungs always go to the store: a run resolves `A6700_PAIR_ROOT`, else `~/a6700-store/cosim` (cold runs without `--like`
   included) and refuses to save rungs under the repository on a Windows drive. Retention runs by itself: before every
   launch `a6700_gate_run` applies `a6700_store_gc` (newest 10 runs keep their overlays and trace binaries, newest 3 rungs
   per family, whole family of the newest run, pinned rungs and the runs and rungs a preset names) when the store or `/mnt/c`
   has less than 100 GB free, and prints one line. By hand: `venv/bin/python -m tools.research.a6700_store_gc [--trees]`
   (dry run), then `--apply`; pin a rung you need in `PINNED` first.
7. **Write the run note** (`notes/eNNNN/run-<name>.md`): run directory, binary tag and sha256, preset,
   options, gate file, the numbers of step 5, prediction against outcome, rungs, friction.

Parallel runs are allowed on this host; do not change RAM or CPU settings to fit more.

## 11. Working with helper agents

One agent can do the whole cycle alone. When helpers are available:

| Work | Who | Brief must contain |
|---|---|---|
| Mechanical lookups: caller lists, string searches, table dumps, one function per round | the local worker model (Pi, Qwen4) | exact commands, exact addresses and files, the output table format, "copy addresses from outputs, invent none", "mark anything missing as not obtained", one small question only |
| Static analysis of one blockage, model implementation, a run, persisting | a mid model (Sonnet, low effort) | the notes and records to read first, the numbered questions, the labels rule, what not to touch, where to write notes, what to report |
| Thinking: classification, the decision between procedures, the prediction | the coordinator | |

Rules:

- A helper has no history. The brief names every file and address it needs and every rule it must keep (no
  camera, no commits unless it is the persister, English only, scripts as files).
- One worker model at a time. It draws no conclusions; spot-check its addresses before using them.
- A helper's report is a lead until its note is checked against the tool output it cites. Where two notes
  disagree, the one with the trace or byte evidence wins and the record says which was superseded.
- After every research helper, a persister runs section 6. Research helpers do not commit.
- Do not start a helper for something that is three tool calls.

## 12. Tools that produce leads only

`a6700_symreach`, the derived-Ghidra BSim query, and the experimental `tpb` type-recovery bridge
(`tools/experimental/typepatch_bridge`, evaluation of 2026-12-12: it restates the decompiler's accesses,
merges unrelated structs, has uncalibrated confidence, and handles only ordinary ELFs) produce
PREDICTION leads. A lead tells where to read. It enters the ledger only after it was checked against the
disassembly and has an evidence record.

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
- Launching observation runs where a model could have been implemented or ported.
- Running again after a model bug without a hand trace of the write sequence.
- Searching statically for the writer of a value that a copy carries; one write watch names it.
- Reading a pointer or an object address from memory of an earlier session instead of from the rung.
- Treating `0xFFFFFFFF` configuration words as a missing device instead of a missing Backup item.
- Loading an old rung after a boot-time input changed.
- Treating a timeout return of a synchronous send as a normal return.
- Concluding "external peer" without checking the INVENTORY **missing** rows (section 2d).
- Building stand-ins for a loop that the firmware closes itself.
- Writing a device model from disassembly alone when a sibling machine or the GPL kernel already models
  the same IP block (section 3a).
- Reading a state-machine guard as one-shot without finding its re-arm writers (use
  `a6700_refs writes --offset .. --base-from`, not only a search for the absolute address).
- Diagnosing the console poll of the exception monitor as a UART problem instead of reading the exception
  frame.
- Relating two events because their hit counts are equal (both are per frame).
- Reading a store inside a block copy as a flag write.
- Attributing a config value to the wrong store (`DmmCfg.bin` instead of Backup map A) without reading the
  lookup function.
- Silencing an assert through its budget byte instead of fixing the failure it reports.
- Putting peer reply data into a default-on controller model.
- Pinning a rung that was saved after an abort.
- Reading a `transfer fail` line of the guest as a guest problem without searching the model log for
  the refusing fence.
- Guessing between "never sent" and "sent and rejected" when the run had no gates on the sender.
- Trusting an analyzer that ignores its run argument.
- Taking a deferred-type marker (type `0x90`) for the cause instead of asking why the execute phase never runs.
- Trusting `mmio --unmodelled` when the polled register lies in a plain-storage page.
- Gating only one of two entry points of an OSAL service.
- Asking the owner a firmware-internal question instead of deriving or choosing with an [A] label.

## When to stop and hand over

Stop at a clean boundary, not in the middle of a hop: the last finding is in a record or a run note, the
frontier has one open row that states the stuck thing, the address, its content in a pinned rung and the
next tool call, and both repositories are committed (and pushed per section 6). The next agent must be
able to start from the frontier row alone.

Do not stop on a boundary row while the missing-model check (section 2d) or section 2c item 1 is untried.
A boundary row names the result of the check (the **missing** INVENTORY rows considered and why they do
not apply), the probe run and the row on the other side that is worked next. A stop with a matching
**missing** row is not a boundary: the next step is the model.

Stop and ask the owner only for: access to the real camera, a change of scope, a go-ahead the root
`AGENTS.MD` requires, or a physical fact about the owner's device. For everything else, decide, label the
decision [A], record it and continue.

## 13. Tool reference: every tool, by task

This is the complete list of repository tools for a6700 work. The table in [AGENTS.md](AGENTS.md) stays the
quick index; this section is the full list. Read it when you need a tool the quick index does not name.

- Python tools: `python -m tools.research.<tool>` from the repository root, with the repository venv
  (`./venv/Scripts/python.exe` on the Windows host). Subcommands below are the real ones from `--help`.
- Rust tools: `tools/native/<crate>/target/release/<crate>` (`.exe` on Windows). Build with
  `cargo build --release` in the crate folder. All crates are built except `a6700-linklog`.
- QEMU runs, rung RAM and traces need WSL. From the Windows shell use
  `a6700-wsl <tool> <args>` (it runs `python -m tools.research.<tool>` in the WSL venv and converts paths).
- Scripts go into files in the scratch folder. Never a heredoc into python.
- A tool that is missing here, or lacks a flag you need, is a friction entry in `DEV_FRICTION.md`
  (and a minimal fix), not a reason to write a private helper.
- Cited sections "S2.x", "S3.x" are in [A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md).

### 13.1 Session and environment

| Tool | Answers or does | Subcommands and flags | Notes |
|---|---|---|---|
| `a6700_preflight` | start-of-session checks: QEMU binary and age, inputs, running QEMU, gdb ports, Ghidra servers, disk | `--json` | read only; run first (section 0) |
| `a6700_env` | interpreter, shell kind, run-store root, toolchain checklist | `--json`, `--write-config` | use its interpreter per shell (F-228) |
| `host_check` | how per-host paths resolve; heavy processes that make a hand-off unsafe | `--json`, `--write-config` | read only except `--write-config` |
| `a6700_setup` | runs every a6700 tool's `ensure_ready()` in order | `--list`, `--only`, `--skip`, `--verify` | called by bootstrap |
| `a6700_inputs` | input identities from `a6700_inputs.toml`; checks local copies | `--verify` (SHA-256), `--json`, names | never refresh a hash silently |
| `scripts/bootstrap.sh`, `scripts/bootstrap.ps1` | creates `venv/`, host config, builds maps | none needed | once per device (S0, S2.8) |
| `scripts/compact_wsl_disk.ps1` | compacts the WSL disk image | | being added by the storage agent; check `ls scripts` |
| `ghidra_mcp` | starts, stops and probes the shared headless Ghidra servers | `env`, `command`, `start [--all]`, `stop`, `status [--all]`, `headless-import` | S2; ports in 13.9 |
| `a6700_ghidra_manifest` | read-only manifest of the programs in the shared projects | `--port`, `--offline`, `--stdout` | S2.9; never opens programs |
| `mcp_config` | per-host MCP client config for the three Ghidra bridges | `show`, `write` | |
| `mcp_workspace` | isolated, pinned analysis MCP launchers | `pyghidra`, `ghidra`, `reverify` | not needed for normal a6700 work |

### 13.2 Knowledge and bookkeeping

| Tool | Answers or does | Subcommands and flags | Notes |
|---|---|---|---|
| `knowledge_map` | what is known about a term, address, entity or E-id | `query`, `find`, `next-ids`, `renumber`, `lanes`, `build`, `check` (`--base <ref>`), `todo`, `debt`; `--short` | `next-ids` prints lane ids (`E67NNNNN`, `C67NNNNN`) and is not a reservation inside the area; `renumber` converts a new four-digit id; run `build` and `check` after a source edit |
| `frontier_check` | fail-closed check of `frontier/F*.toml` | `--dir` | run after every frontier edit |
| `claim_coverage` | delivery verdict per backlog row (`docs/map/coverage.toml`) | `--check`, `--self-test` | "mapped" is not "delivered" |
| `a6700_summaries` | renders the generated regions of FINDINGS, AGENTS, CURRENT_STATE | `--check`, `--write`, `--stdout` | run `--write` after record changes |
| `annotations` | names, structs, vtable slots, fields: the ledger and its Ghidra projects | `add`, `apply`, `drift`, `check`, `export`, `build`, `status` | `add` is the only write path to 8093; `--no-apply` writes the ledger only |
| `evidence_digest` | short digest of a range of evidence records | ids (`E9572..E9625`), `--sections`, `--full`, `--json` | saves reading 500 KB |
| `cpmap_query` | CP static census: address, page, INTID, task, function, contract, domain | `what` words (`page:A`, `intid:N`, `task:N`, `fn:A`), `--json` | read only; first stop for CP device questions |
| `cpmap_reach` | static call-graph reachability of the census | `build`, `ranking`, `sim-priority`, `path`, `callers` | `sim-priority` ranks what the simulator needs |
| `cpmap_audit` | brute-force recall audit of the census | `find`, `census`, `compare`, `functions`, `preserved` | |
| `cpmap_dashboard` | validates and summarises the census shards | `--check`, `--json`, `--markdown` | |
| `cpmap_indexer` | builds, slices and merges the census map | `build`, `declare`, `compare-legacy`, `slice`, `promote`, `merge` | map builders: not part of the solver loop |
| `cpmap_scan`, `cpmap_ghidra` | device-register site scan; Ghidra function listing export | `cpmap_scan --functions F IMAGE`; `cpmap_ghidra export` | feed `cpmap_indexer` |
| `cpmap_fieldscan`, `cpmap_fieldscan_verify` | classifies CP accessor functions; Unicorn check of exact records | `run`, `rewrite`; `--records --image --only --out` | |
| `render_cpmap_status` | renders the census dashboard to SVG | | status artwork |
| `a6700_tests` | the a6700 and CP behaviour test subset | `--with-pins`, `--list` | read only the final `Ran` / `OK` / `FAILED` lines |
| `log_store` | verified gzip of large run logs with transparent readers | `compress`, `verify` | |

### 13.3 Static analysis of the CP image (`cpapp-b.bin`, Thumb-2, base 0x108000)

| Tool | Answers or does | Subcommands and flags | Notes |
|---|---|---|---|
| `a6700_refs` | who calls or references an address; vtables; field stores and loads; strings; MMIO sites | `who`, `tree`, `vtable [--disasm N]`, `writes OFF`, `reads OFF`, `vcalls`, `switch`, `strings`, `chain`, `check`, `mmio [--census]`, `find`, `build`; `--engine auto/native/python`, `--json` | S2.11. `vtable` names a class only for the exact address. Do not decode switch tables by hand |
| `a6700_disasm` | Capstone disassembly and direct references in any a6700 binary | `disasm [--calls] [--count]`, `xrefs`, `scan-offset`, `strings-at` | `xrefs` sees only direct BL/B and ADRP+ADD pairs, not movw/movt-built vtables or indirect calls |
| `a6700_disasm_equiv` | checks the fast xrefs engine against the Capstone sweep | `--arch`, `--base`, `--space`, `file targets` | tool test, not a research tool |
| `a6700-decomp` (Rust) | decompiled C of addresses from the derived and shared Ghidra servers | `ADDR... [--out DIR] [--ports 8093,8091,8089,8090] [--program P] [--print]` | needs the servers up; saves a file per address |
| `a6700-xref` (Rust) | xrefs in a flat image | `thumb\|a64 --image F --base A --addr A [--span N]`; `field --image F --base A --offset N [--window N]` | |
| `a6700-index` (Rust) | one-pass reference index writer | `<image> <base> <out>` | behind `a6700_refs build`; same bytes as the Python fallback |
| `a6700-cpdump` (Rust) | read-only word, row, pointer and string dumps of raw images and ELFs | `words`, `rows`, `find`, `ptrs`, `strings [--refs]`, `sig`; `--file`, `--base` | `sig` prints a gate line |
| `cp_image_index` | raw string, xref and MMIO-literal scanner (also A32) | `--base B image query strings\|xref\|mmio` | prefer `a6700_refs`; this is the raw scanner behind it |
| `a6700_symreach` | symbolic reachability of one function (angr) | `--check`, `--setup`, `--entry`, `--target`, `--rung`, `--sym` | leads only (13.9); S2.14 |
| `a6700_calls` | direct call-graph sidecars for the strmaps | `build`, `build-ghidra`, `summary`, `sample`, `sample-data` | S2.10 |
| `derived_ghidra` | derived Ghidra projects, strmaps, CP reference index | `ensure`, `status`, `bsim` | port 8093; S2.12 |
| `a6700_dump_index` | address to decompile-dump (`.c`) index | `build`, `lookup` | |
| `elf_inventory` | inventory of ELF files | none | has no `--help`: any call runs the whole inventory and writes `artifacts/inventory` |

### 13.4 Static analysis of the AP images and `av-cam.bin`

| Tool | Answers or does | Subcommands and flags | Notes |
|---|---|---|---|
| `a6700_strmap` | string to function maps of every AP program | `search`, `func`, `refs`, `programs`, `callers`, `callees`, `export`; `--depth` | S2.10; first stop for appFw and kernel |
| `a6700_string_index` | builds a strmap from a live Ghidra server | `build`, `summary` | S2.10 |
| `string_xref_index` | per-module string xref index of AArch64 ELFs | `build`, `query`, `summary` | |
| `a6700_binsearch` and `a6700-binsearch` (Rust) | importers of a symbol, queue-id and constant searches over the module tree; pointer and table search in a raw file | `importers`, `qid`, `consts`; Rust only: `ptr`, `table`, `rootfs-index`, `rootfs-modules` | S2.15; `--cp` searches the CP image |
| `a6700_rootfs_index` | cached code index of the AP rootfs for `a6700_trace modules` | `build`, `status` | built on first use; minutes |
| `a6700_address_map` | ELF VA, file offset and Ghidra address translation | `list`, `convert`, `check` | |
| `a6700-ap-tasks` (Rust) | AP tasks and kernel modules of a rung; gate lines for module symbols | `--rung R --threads`, `--modules [--write-maps F] [--avcam F] [--gate F.ko SYM]` | reads rung RAM |
| `symbol_index` | SQLite symbol index and a WSL2 Ghidra decompile daemon | `build`, `lookup`, `callers`, `callees`, `symbolize`, `daemon`, `decompile` | needs WSL; built for the a6400 lineage, check identity |
| `elf_symbols` | ELF symbol tables to a name map | library | used by the tools above |
| `avcam_indexer` | SQLite map of the flat `ORIL` `av-cam.bin` (RTOS half of the AP; AVCAM_RESEARCH_MAP) | `index`, `build`, `report`, `query` | Phase 0; dashboard 0 % mapped |
| `avcam_shards`, `avcam_dashboard` | per-domain shards; progress dashboard | `--out --db`; `--check`, `--export-denominators` | |
| `avcam_ghidra` | imports the image into Ghidra at its runtime base | `stage`, `import`, `verify` | |
| `avcam_services` | names service thunks and recovered roots | `scan`, `apply`; `--db --image --liro` | |
| `avcam_batch_map` | batch-maps a directory of `av-cam.bin` images | `--input-dir --out-dir --workers --dry-run` | |
| `avcam_image`, `avcam_xrefs`, `avcam_domains`, `avcam_camera_xrefs`, `avcam_indirect`, `avcam_table_writers`, `avcam_mode_activity`, `avcam_xbuild` | image primitives, pointer-flow xrefs, domain catalogue and analysis passes | `avcam_image --report` | libraries and one-shot passes of the same map |
| `avcam_dag_specs`, `avcam_leaf_specs`, `avcam_linked_specs` (`avcam_linked_v2_specs` to `avcam_linked_v15_specs`), `avcam_s9r_tag_specs`, `avcam_s9r_tag_v2_specs`, `avcam_s9r_tag_v3_specs` | per-round function spec tables | data modules | not tools; do not run |
| `avcam_arm64_image`, `avcam_arm64_indexer` | the same for AArch64 images | | |

### 13.5 Inputs and data volumes

| Tool | Answers or does | Subcommands and flags | Notes |
|---|---|---|---|
| `cp_volume` | read-only parser of the BK4 Backup volume | `summary`, `header`, `placement`, `lookup`, `mount`, `slot` | |
| `a6700_cp_backup_overlay` | CAM_INIT Backup overlays (new files only) | `make`, `make-adam`, `make-mapb`, `list-missing`, `repin-mapb`, `check` | section 9 |
| `a6700_backup_keys_overlay` | AP Backup key-table overlay [A] | `--out` | opt-in input |
| `cp_unit_config` | CP unit-config record builder, parser, validator | `build`, `dump`, `check` | |
| `cp_loader` | read-only parsers of the CP loader stage | `cpir`, `mis`, `dmm`, `seq`, `summary` | |
| `a6700_nor_image` | constructed NOR image for the OctalSPI model | `build`, `check` | |
| `a6700_sd_fixture` | synthetic SD card fixture | `--out` | |
| `a6700_dump_summary` | summary of an owner state dump | `dumps...`, `--top`, `--json` | offline |
| `a6700_state_compare` | live `--state` snapshot against emulator text | `--live-state`, `--sim-*`, `--out` | offline; output below `artifacts/` |
| `a6700_jiritsu_dump` | live camera partition acquisition | | camera tool: do not run (13.10) |
| `build_emmc_image.py` | eMMC user-area image from partition images (emulators checkout) | | 13.6 |

### 13.6 Building the machines

The emulators checkout is `emulators/qemu-a6700/`. Rules: its `AGENTS.md`. Build in WSL.

| Tool | Does | Notes |
|---|---|---|
| `build_qemu.sh TREE [PRIVATE_DIR]` | builds `qemu-system-aarch64` with the `sony-a6700` machines | supported trees 10.0.0 and 11.1.x |
| `install_machine.sh TREE` | copies the machine into a QEMU tree and registers it | idempotent |
| `build_plugin.sh TREE NAME OUT_DIR` | builds one TCG plugin without rebuilding QEMU | |
| `build_info.py` | build identity of a QEMU tree | |
| `options_manifest.py`, `a6700_options.json` | machine option manifest: groups model, stand-in, diagnostic, param, harness | option names in records come from here |
| `qemu_tree.py` | QEMU tree version for the patch scripts | |
| `patch_*.py` (`patch_gdb_aa32_view`, `patch_gic_dbg`, `patch_icount_det`, `patch_pl330_dmaend`, `patch_pl330_log`, `patch_plugin_icount_ff`, `patch_plugin_runctl`, `patch_plugin_vcpu_index`, `patch_rr_cursor`, `patch_rr_rcu_det`, `patch_rr_resume`, `patch_sd_emmc`, `patch_sd_inserted_fast`, `patch_sdhci_adma_log`, `patch_sdhci_crypt_wait`, `patch_sdhci_v4_blkcnt`) | idempotent patches of the stock QEMU tree: determinism and lockstep (icount, round-robin cursor), plugin API gaps, DMA and SDHCI/eMMC fixes, debug prints | applied by the build; do not run by hand |
| `build_emmc_image.py`, `scrub_dump.sh`, `run_first_boot.sh` | local eMMC image; privacy-scrubbed copies of a dump (root, WSL); first boot of the kernel on the machine | `run_first_boot.sh` is a boot, so it is a run (section 10) |
| `tools/pc_gate_trace.c`, `window_trace.c`, `cp_log_trace.c`, `probe_poke.c`, `spin_ff.c`, `loop_watch.c` | plugins: PC gates; window trace (cov, edges, last writer, MMIO, IRQ, insn); CP log trace; fenced pokes (probe only); busy-loop fast-forward; spin finder | loaded by `a6700_gate_run`; `spin_ff` and `loop_watch` are opt-in |
| `tools/a6700_panel.py` | browser panel: screen, run control, log tails | |
| `a6700-layout-src` (Rust) | `check-source [--tree DIR] [--base REV]`: does a machine source change alter the snapshot layout | run before every build; exit 1 = layout-changing |
| `a6700_layout` | layout identity of rungs | `dump`, `bind`, `declare`, `identity`, `check`, `check-build`, `record-bin` |
| `qemu_snapshot`, `qemu_tcg_trace` | a6400-lineage snapshot and TCG trace workflow | `create`, `resume`, `save-live`, `load-live`; `build`, `run`, `symbolize` | method reference only (TCG_TRACE_WORKFLOW) |

### 13.7 Running

| Tool | Does | Key flags | Notes |
|---|---|---|---|
| `a6700_gate_run` | the one finding-run launcher (S3.2) | start: `--rung`, `--cold REASON`, `--preset`, `--like RUN`, `--spec`, `--cp-backup`, `--detach`; gates: `--gates-cp`, `--gates-ap`, `--find`, `--new-gates`, `--rel-gate`, `--signature`, `--module-gate`, `--until-hit`, `--until-control`; trace: `--trace`, `--watch`, `--trace-insn`, `--window`, `--send`; options: `--cp-opt`, `--ap-opt`, `--find-option`, `--list-presets`; saves: `--save-tag`, `--save-from`, `--save-every`, `--save-keep`; probes: `--probe-poke`; status: `--status`, `--wait`, `--summarize`, `--values`, `--dry-run`, `--hung-after`, `--max-wall`, `--strict-identity` | section 10 is the recipe |
| `a6700_run`, `a6700_cp_run` | single-machine runners (AP; CP) with run controller | `--until`, `--budget`, `--fault-on`, `--legacy` | not for pair runs |
| `a6700_runspec` | typed run spec launcher | `launch`, `from-env`, `show` | `a6700_cosim.sh` is a deprecated wrapper |
| `a6700_link_harness` | two-machine harness | `--side`, `--peer`, `--timebase`, `--pair-save`, `--load-pair`, `--run-spec` | normally called by `a6700_gate_run` |
| `a6700_cosim_snapshot` | pair rungs | `list`, `compare` | S3.2 |
| `a6700_snapshot_ladder` | AP snapshot ladder | `list`, `status`, `build`, `run`, `drop`, `reset` | |
| `a6700_store_gc` | retention of runs and rungs | `--apply`, `--pin`, `--keep-rungs`, `--ensure-free` | dry run without `--apply` |
| `a6700_cosim_rowcheck` | per-row check of a two-machine run (offline) | `run_dir`, `--json` | |
| `gdb_rsp` | GDB RSP client library | library | observer runs are untrusted for stop claims (E9211) |

### 13.8 Reading a run

| Tool | Answers | Subcommands and flags | Notes |
|---|---|---|---|
| `a6700_gate_hits` | one gate label of `pc_gates.log` | `run label`, `--comp ap/cp`, `--deref`, `--group-by REG` | |
| `a6700-gatelog` (Rust) | gate table; first difference of two runs; hit with a register value | `LABEL [LOG]`, `diff`, `any-reg` | |
| `a6700_gate_threads` | gate hits per gate and thread | `log`, `--gates`, `--enqueue` | |
| `a6700_trace` | the offline queries on a `--trace` window | `who-wrote`, `callers`, `never-ran`, `read-never-written`, `irqs`, `watch`, `mmio`, `slice`, `diff`, `modules`, `sends`, `meta`, `setup`, `insn` | see limits below |
| `a6700-trace` (Rust) | the same queries plus more | `who-wrote`, `callers`, `ran`, `rnw`, `irqs`, `watch`, `mmio`, `slice`, `diff`, `sends`, `chain`, `writers`, `senders`, `qid`, `cov-modules`, `cov-diff` | `chain` walks a value backwards; `writers` lists every writer |
| `a6700_cp_waits` | what each CP task waits for | `--rung`, `--run`, `--all`, `--json` | S2.13; the `--run` join shows "entry-never-ran" for a rung from another time (F-285) |
| `a6700_ram` | guest RAM of a saved rung, offline | `--rung`, `--cp`/`--ap ADDR`, `--len`, `--words`, `--ptrs`, `--mmio`, `--blocks` | needs WSL; `--store` is the target root |
| `a6700-linklog` (Rust, not built) | scans link logs for a queue, length or epoch | `PATH... [--queue ID] [--len N] [--epoch A..B]` | build first |
| `cp_dump_on_fault` | pmemsave of candidate regions on a known CP fault | `rundir`, `--signature`, `--window` | |
| `a6700_scanout`, `a6700_fbdump` | display scanout summary; framebuffer to PNG | `--png`; `convert`, `capture`, `list-presets` | the frame is the goal (Goal) |
| `a6700_state_compare` | see 13.5 | | |
| `evidence_digest`, `log_store` | see 13.2 | | |

Known limits of the trace queries: `who-wrote` gives the first and the last store only, and for a word it reports the last store of
any width (F-288); `never-ran` is block coverage, takes addresses not labels or ranges, and cannot tell "before the window" from
"never" (F-247); `mmio --unmodelled` counts a `cp-reg-store` page (plain storage) as modelled (F-295); `analyze_e9859.py`
is an ad-hoc script that ignores its run argument (F-272): prefer the run's own counters.

### 13.9 Services and lead-only tools

| Service or tool | What | Notes |
|---|---|---|
| Ghidra 8089 `ghidra`, 8090 `ghidra-appfw`, 8091 `ghidra-cp` | shared programs (kernel and modules, appFw and rootfs, CP image) | 8089 to 8092 read only; only `ghidra-cp` has xref tools; close what you open with `save=false` |
| Ghidra 8093 (derived) | typed C, classes, vtables built from the ledger | read only; edits only through `annotations add`; start with `ghidra_mcp start` |
| local worker model (Pi) | mechanical lookups, one small question at a time | section 11; `pi-ext-check EXT_FILE` (Rust) checks an extension loads |
| `tools/experimental/typepatch_bridge` (`tpb`) | type recovery bridge, untracked | leads only (section 12) |
| `a6700_symreach`, `derived_ghidra bsim` | symbolic reachability; similar functions | leads only (section 12) |
| `a6700_probe_poke`, `probe_fence` | fence for probe runs | probes are never evidence |

Libraries used by the tools above (no CLI): `a6700_cp_dmac`, `a6700_gates`, `a6700_link`, `a6700_probe_poke`,
`a6700_runctl_run`, `a6700_snapshot`, `a6700_timebase`, `a6700_verdict`, `cpmap_domains`, `cpmap_shards`, `cpmap_sweep`,
`ghidra_guard`, `qemu_hmp_regs`, `elf_symbols`, `avcam_domains`, `avcam_xrefs`. Data: `a6700_inputs.toml`,
`a6700_cp_rtos.toml`, `a6700_snapshot_ladder.toml`. Other: `rea_wsl_batch` (WSL batch for the reverse-engineering
procedures), `signature_scanner` (13-body signature scan), `a6700_cosim.sh` (deprecated).

### 13.10 Out of scope for a6700 work

Do not use: the camera-access tools at the top level of `tools/` (`camera_debugger.py`, `usb_*`, `deploy_*`, `setup_*`,
`devmem_policy.py`, `native_camera/`), `a6700_jiritsu_dump`, `avcam_live_oracle`, `avcam_a7m3_*`, and the a6400, a6100 and a7*
research tools. They touch a real camera or other bodies. The fixed rules forbid camera access for a6700 work.

### 13.11 Which tool first

| Question | Tool |
|---|---|
| What is known about this address or word? | `knowledge_map query` |
| Who calls this CP function? | `a6700_refs who` |
| Which string or name belongs to this function? | `a6700_strmap search` or `a6700_refs strings` |
| What does this function do (typed C)? | port 8093, or `a6700-decomp ADDR` |
| What is each CP task waiting for? | `a6700_cp_waits --rung R` |
| Which polled register has no model? | `a6700_trace mmio --unmodelled` (check plain-storage pages by hand) |
| Which enabled IRQ never fires? | `a6700_trace irqs --enabled-never-raised` |
| Who wrote this value? | `a6700_trace who-wrote`, then `a6700-trace chain` |
| Did this code ever run? | `a6700_trace never-ran` |
| Which CP device block is this page? | `cpmap_query page:ADDR` |
| What differs between two runs? | `a6700_trace diff`, `a6700-gatelog diff` |
| Where do I record a name or finding? | `annotations add`, then section 6 |
