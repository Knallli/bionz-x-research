# E9776 — F31-H21 progress: local QID 0x013A (built from 0x008F013A) is the busiest queue of the co-sim run — 35886 telemetry records from 84 producers — but Board_Event_Post never fires once (its board-word guard bit 1 is set by the LIF area only after the boot attempt, and its 80 callers are board ops that an empty stable mount never triggers); the board handlers are not osal-registered, delivery stays via the unnamed table 0xE82270; E9775's "no message is ever built" is corrected, its conclusion stands

- **Frontier ids:** F31 (row F31-H21 stays open, description refined; current stop). Continues E9775.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9773/notes.md` §15.4 (scripts
  `h21_sends_queues.py`, `h21_sends_by_lr.py`, `h19_stack_owners.py` reuse).
- **Date:** 2026-12-11. **Scope:** offline queries of the existing `e9773-h19` trace (sends.bin,
  lastw.bin) and static decoding of `cpapp-b.bin`. No new QEMU run; no camera/USB/SD access.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown.

## 1. The send path and the queue-id semantics ([O], static)

- `FUN_00558AC4` is **`osal_snd_msg`** (string at 0x558CA0; 636 callers including `Board_Event_Post`,
  `Dbg_IntVfxmixNotify`, `Dispatch`): the queue id is a 16-bit **local QID** (`param & 0xFFFF`) plus
  domain bits — `0x008F013A` means local **QID 0x013A**; ids with the `0x9xxxxxxx` pattern route
  through the hook at `[0x19CA468]` ("UIPC_ERROR"/"Dynamic QID" strings). [O]
- osal neighbours named by their own strings: `osal_reg_msg_queue_cb` = `0x5586A4` (76 callers),
  `osal_reg_sync_msg_queue_cb` = `0x558884` (106 callers — this is the function LIF init used for its
  `0x928708A9` notify-queue registration, E9773/E9774), `osal_rcv_msg_tmo` = `0x559334` (251 callers).
  [O]

## 2. QID 0x013A is alive — with telemetry, not board events ([O], run e9773-h19 whole-run)

- sends.bin: **35886 of 164306 records** go to QID 0x013A (the busiest queue of the run) from
  **84 distinct caller lrs**. Decoded families: `FUN_00670F6C` (17 typed siblings at
  `0x6708B4..0x67103C`, class 0xC0, 0x18-byte records) and `FUN_00B7ED80` (class 0x289, 12-byte
  status snapshot); the largest single producer is lr `0xBD1F02` (7864x). [O]
- **Zero sends with a return address inside `Board_Event_Post` (`0xBF2A46..0xBF2B90`) in the whole
  run** (`h21_sends_by_lr.py`, scope: e9773-h19 epochs 1..22500). [O-neg]

## 3. Why Board_Event_Post stays silent ([O + I])

- Its guards are armed in co-sim: `[0x19D7184] = 1` (store `0xBF2BCC`, ic 164599977, inside
  `FUN_00BF2BD2` called from `FUN_00BF17DE`) and the op mask `[0x11C6BD4] = 7`. The board word
  `[0x1ACDD88]` ends at **`0x00330003`** (bit 1 set, the poster's gate) — but its last store is by
  `0x6122A4` (LIF area) at ic **164613687**, i.e. after `FUN_00BF17DE`'s boot-time window
  (~164.6e6): the conditional post `(0,1,0,0,0,0)` at the end of `FUN_00BF17DE` runs only `if
  (bVar1)` (bVar1 true only when Backup item `0x28001A` is absent) and cannot have observed the bit. [O]
- From then on nobody calls `Board_Event_Post`: its 80 callers are board ops (power/mount sequences
  across the `0xBF`/`0x58`/`0x59` families) that an empty, stable mount never triggers. [I]
- The board handler family is **not** registered through osal: none of the callers of
  `osal_reg_msg_queue_cb` (0x5586A4), its sync variant (0x558884), or `osal_rcv_msg_tmo` (0x559334)
  lies in the `0xBF` region. Delivery to `FUN_00BF3C4A` runs internally via the table `0xE82270`
  whose only reference is the config-blob word `0x11C6BE0`; the receiver/dispatcher stays **[U]**. [O-neg]

## 4. Correction to E9775 and standing conclusion

- E9775 §4 said "in co-sim no message is ever built for queue `0x8F013A`". **Corrected:** records are
  built for that id constantly — they are telemetry (classes 0xC0/0x289/...), not board events. The
  accurate statement: no board-event record (class 0x28) is ever posted and the pin handler never
  runs, so the CA-notify flag `0x1A64467` never sets and the park after the 100-retry TIME OUT remains
  the correct behaviour of the modelled environment. E9775's conclusion stands; its wording is
  corrected in place with this record cited.

## 5. Addendum (same day): the CA-power receiver is named, and the poster's caller families split AP/board

Static follow-up (notes §16.1, tools `a6700_refs who`, `a6700_disasm disasm`, `a6700_binsearch consts`):

- `Board_Event_Post` has 153 call sites in ~50 functions in two families: the **0x58/0x59 command-server
  family** (12 functions, including `0x590498` = OptionInstall/request A from E9437 and its boot
  bootstrap `0x58CA84`) and the **0xBF board internals** (~38). The AP can therefore trigger the
  poster through OptionInstall commands. [O]
- Queue `0x92870849` (the CA power request of `FUN_004001B4`) has exactly three construction sites:
  the LIF sender `0x40020C`, the **board registration at `0xBF248C`** (r0 = 0x92870849, r1 = buffer
  `0x1ACEB0C`, r2 = `0xBF1E0B` — handler **`FUN_00BF1E0A`**, sync reg `0x558884`), and the matching
  unregistration at `0xBF270C`. E9772's chain is now fully wired: `FUN_004001B4` -> queue
  `0x92870849` -> `FUN_00BF1E0A` -> `FUN_00730C30` -> queue `0x901502C7`. [O]
- `FUN_00BF2288` is the **board-daemon registration** (~17 queues; pattern r0 = queue id, r1 = buffer
  `0x1ACExxx`, r2 = handler `0xBFxxxx|1`; e.g. `0x90280132`->`0x58B6E5`, `0x90000140`->`0xBF29CD`,
  `0x92870849`->`0xBF1E0A`); `FUN_00BF2596` is its unregistration twin (`bl 0x5589AC` =
  `osal_unreg_msg_queue_cb`). The pin family `0xBF3B9A/0xBF3C4A/0xBF2EF2` is NOT in this list — it
  belongs to the separate table-dispatch route (table `0xE82450-58`, base `0xE82270`), whose consumer
  stays **[U]**. [O]
- Consistency check (whole-run sends.bin): **zero** sends on `0x92870849`, `0x928708A9` and
  `0x901502C7` — exactly as expected while the flag never sets (`FUN_004001B4` returns 0 before its
  send). [O-neg]

## 6. Next boundary (row F31-H21, refined)

- One bounded cold run with a gate at `Board_Event_Post` entry (`0xBF2A46 regs=r0,r1,r2,r3,r14`) would
  confirm "never called" versus "called but guard-returned" — the sends evidence already implies the
  former, so the run is optional, not required for the next decision.
- The decision-relevant unknown is now narrower: the **pin-family dispatcher** (who calls the
  `0xE82450-58` table handlers with the board struct) and which board op calls `Board_Event_Post`
  with a pin payload on real hardware — the AP-side OptionInstall route is named, so the remaining
  question is whether a lens-mount CA pin event enters through an OptionInstall command or through an
  unmodelled CP GPIO interrupt. Static next step: the 0xBF-internal `Board_Event_Post` callers
  (`0xBF17DE..0xBFAEAE`) grouped by their own triggers. Then the single model contract for a
  lens-mount board event in the `emulators` checkout (default on, no value forced).
- Repeatability: `h21_sends_queues.py` / `h21_sends_by_lr.py` re-run offline against
  `~/a6700-runs/e9773-h19/cp/trace`; no new run was made.