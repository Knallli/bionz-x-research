# ILCE-6700 solver playbook: how to take one blocker from "stuck" to "next blocker"

This is the working pattern that solved F31-H16 (E9771), written so that any agent can follow it step by
step. It adds to [AGENTS.md](AGENTS.md) (the loop, the tool table, the hard rules); it does not replace
them. Each step names the tool, what to look for, and when to stop.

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

Do not keep scanning. Ask the running system instead, with gates on the narrow waist that every candidate
must pass. For messages the waist is the OSAL send / receive layer:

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
- Treating what a probe showed as firmware behaviour.
- Changing a device struct for a derived output and losing every rung.
- Re-running to verify instead of moving to the next blocker.
