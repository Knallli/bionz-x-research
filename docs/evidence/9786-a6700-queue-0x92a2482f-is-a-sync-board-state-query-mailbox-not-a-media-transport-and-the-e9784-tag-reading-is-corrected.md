# E9786 — queue 0x92A2482F is a sync board-state query mailbox, not a media transport; the E9784 tag reading is corrected

- Date: 2026-12-11
- Round: E9786 (F31-H23: correction of the E9784 transport reading + sender telemetry)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, corrected + progressed)
- Labels: [O] observed, [O-neg] observed negative, [I] inference
- Inputs: run receipt `e9783-c2` CP send telemetry (`sends.bin`, 277761 records),
  `cpapp-b.bin` (Ghidra MCP read-only v7; functions 0x3FD7BC, 0x64CE3A, 0xACE990,
  0xBF12CA raw disasm), ad-hoc helper
  `artifacts/a6700-boot/analysis/notes/e9773/scripts/h23_transport_senders.py`
  (DEV_FRICTION entry same hour).

## 1. Findings

### 1.1 [O-neg] No osal_snd_msg sends on 0x92A2482F over the whole run

Helper `h23_transport_senders.py` over the c2 CP telemetry: 277761 send records,
246 distinct queue ids, **zero** sends with queue id 0x92A2482F. Top queues:
0x8F013A (63604, the board-event queue), local qids 0xB9/0xBA/0x106/0x107,
0x910041/0x910040, 0x33/0x4C/0x48.

### 1.2 [O] The mailbox pattern is alloc-call-release, not a message send

The three zero-caller construction-site functions (0x3FD7BC, 0x64CE3A, 0xACE990) and
the service itself share one pattern:

```
FUN_00559190(0x92A2482F, &buf, 0x28, 1)   ; alloc 0x28 from the mailbox
*buf = &DAT_00920111                       ; descriptor POINTER (data label)
FUN_00BCFBBC(0x92A2482F)                   ; service call
result = buf[1] / buf[2] / buf[8]          ; result word
FUN_0055928C(0x92A2482F)                   ; release
```

No `osal_snd_msg 0x558AC4` is involved - which is why the send telemetry is empty.

### 1.3 [O] Correction of the E9784 tag arithmetic

`movw r1, #0x125` + `movt r1, #0x92` at 0xBF12D4 builds **0x920125**, not 0x9200125
(same for 0x114 -> 0x920114 and 0x111 -> 0x920111). The E9784 statement "queue-tag
words 0x9200111/0x9200114/0x9200125" is corrected in place: the compared words are
**0x920111/0x920114/0x920125**, descriptor pointers into cpapp data, not queue ids.

### 1.4 [O] FUN_00BF12CA is the board-state query SERVICE (direction corrected)

The copier copies **from** the board state 0x1ACDD3C.. **into** the caller's response
buffer: 0x920111 = full 40-byte state, 0x920114 = partial fields plus a
`FUN_005DA9C4(0x2D)` side effect, 0x920125 = a single word. E9784's "copies payload
into board state" had the direction reversed. Renamed in the ledger:
`Board_Front_Transport_Copier` -> `Board_State_Query_Service`.

### 1.5 [O] The querier at 0x3FD7BC is the LIF sub-state machine

`FUN_003FD7BC` operates on `_DAT_0194FD10` (the LIF sub-state of E9773/E9774; strings
"LIF BL MOUNT CA REQ CLOSED", "DETACH RETRY count", "FORCE LENS DETACH") and queries
the board state through the mailbox (result words feed its transitions). The mailbox
is thus the LIF <-> board-daemon state bridge.

## 2. Conclusion

- [O] E9784 [U1] ("which hardware source posts the tagged media messages") is
  dissolved: the tags were board-state query commands, and the mailbox was never a
  media transport. The E9784 claim C9394 text is corrected in place with this citation.
- [U] the real open question for F31-H23 is unchanged and now single: what delivers
  the media-state message (fields at msg[0x10..0x13]) to `Front_Media_Event_Handler
  0xBFABAA` - i.e. the caller of the 0xE82270 table entries (E9784 [U2], the
  0x8F013A consumer / dispatcher).
- Ledger: 0xBF12CA renamed to `Board_State_Query_Service` (replace, E9786).