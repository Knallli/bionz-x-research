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
  explicit documented [A] assumption: the idle level of the bus. Never fabricate protocol traffic.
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

**Worked case (F31-H28 to F31-H31, E9808 to E9821).** E9808 named the display-wake repeat producer an
"external sub-micro vcom peer"; E9812 found no receiver; E9820 concluded "firmware one-shot semantics"
because the wake handler `0x731F68` writes the descriptor index DDB := 3 at `0x731F7A`. The inventory
listed CP SIO (row C13, `INT_NO_SIO0..5`, `pbl_sio_*`) as **missing** the whole time, and nobody connected
it. E9821 (claim C9431): the firmware's own id-4 handler `0x731D52` sends a synchronous request
(`0xBCFBBC` -> `osal_snd_sync_msg 0x558CEC`) to service queue `0x740017` and gets only a timeout about
5000 epochs later (non-zero status byte, report `0x20F`). The API entry `pbl_sio_start 0x578C14` (a code-pointer table entry, not a task) is never invoked, even
in a 42000-epoch cold boot (run `gate-e9821-sio-cold`), and the completion callback `0x731C3C` never
runs; the receiver of queue `0x740017` is still [U]. The re-arm exists: `0x731D52` writes DDB := 2 at `0x731F62`. The timeout return and the never-running
callback were already in the E9820 receipt; the SIO registers and INTID are still [U] (F31-H31).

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
   software. Open the row on that side ("what does the AP UI stack wait for") and work it now; it is the
   frame path, not a different frontier to hand over.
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
   reaches one of five ends: a device register (model question), a Backup item (input question), a message
   from the other processor (section 2), a state machine that waits (new blocker row, worked next and not
   handed over), or a producer that no image contains (section 2d first, then section 2c).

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
- Record what no source has (the survey's negative list), so the next session does not repeat it.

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

Starting list of candidates (file names in `emulators/qemu-a6400/qemu-overlay/`; the a7c and a7rm3a
overlays carry copies and `hw/display/sony_fbview.c`). Each pairing is a lead [I] until the offsets are
compared; the SIO, event-router and GPIO pairings were compared in E9867.

| Sibling model | INVENTORY rows it may serve |
|---|---|
| `hw/misc/cxd90014_sio.c` | C13 (CP SIO; same family, E9867), A12 (AP SIO ch0..2, same base and stride in the GPL platform table) |
| `hw/misc/cxd90014_evsel.c` | the CP event-router units behind `cp-vph-sync` and `cp-camv-sync` (same register map, E9867) |
| `hw/misc/cxd90014_gpio.c` | CP GPIO C11 and the AP GPIO block (same IP as the GPL `gpio-sn.h`, E9867) |
| `hw/misc/cxd90014_adc.c` | C16 (CP PBL ADC, key and mode-dial ladder), the AP ADC behind A37 |
| `hw/misc/cxd90014_vph.c`, `hw/display/sony_fbview.c` | A36 (display output and scan-out; similar family only, E9867) |
| `hw/misc/cxd90045_jpeg.c` | C19 (CP hardware JPEG codec) |
| `hw/misc/cxd90045_lens.c` | X2 ("Bonobo" lens MCU behind CP SIO), the LIF path |
| `hw/misc/cxd90045_audio.c` | X3 (audio behind CP SIO) |
| `hw/misc/cxd90045_i2c.c` | A6 (I2C) and X5 (I/O expander) |
| `hw/misc/cxd90045_bcm4339.c` | X4 (Wi-Fi/BT module) |
| `hw/misc/cxd90045_cam.c`, `cxd90045_camcore.c`, `cxd90045_dfe.c`, `cxd90045_fe.c`, `cxd90045_imola.c` | A32 and C9 (camera front-end and media blocks) |
| `hw/misc/cxd90045_touch.c`, `cxd90045_tpu.c` | touch panel input |
| `hw/timer/cxd4115_timer.c` | hardware timers, A10 (WDT on timer channel 16) |
| `hw/misc/cxd90014_p2s.c`, `cxd90014_sa.c`, `cxd90014_regfile.c` | not yet matched to a row: check when a block with no model is touched |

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
- Treating a timeout return of a synchronous send as a normal return.
- Concluding "external peer" without checking the INVENTORY **missing** rows (section 2d).
- Building stand-ins for a loop that the firmware closes itself.
- Writing a device model from disassembly alone when a sibling machine or the GPL kernel already models
  the same IP block (section 3a).
- Reading a state-machine guard as one-shot without finding its re-arm writers (use
  `a6700_refs writes --offset .. --base-from`, not only a search for the absolute address).

## When to stop and hand over

Stop at a clean boundary, not in the middle of a hop: the last finding is in a record or a run note, the
frontier has one open row that states the stuck thing, the address, its content in a pinned rung and the
next tool call, and both repositories are committed and pushed. The next agent must be able to start from
the frontier row alone.

Do not stop on a boundary row while the missing-model check (section 2d) or section 2c item 1 is untried.
A boundary row names the result of the check (the **missing** INVENTORY rows considered and why they do
not apply), the probe run and the row on the other side that is worked next. A stop with a matching
**missing** row is not a boundary: the next step is the model.
