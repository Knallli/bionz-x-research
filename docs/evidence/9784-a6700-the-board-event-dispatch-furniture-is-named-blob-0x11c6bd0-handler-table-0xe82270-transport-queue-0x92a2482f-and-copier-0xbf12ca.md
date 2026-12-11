# E9784 — the board-event dispatch furniture is named: blob 0x11C6BD0, handler table 0xE82270, transport queue 0x92A2482F with copier 0xBF12CA, slot-state reader 0xBFCC66

- Date: 2026-12-11
- Round: E9784 (F31-H23 static follow-up: what hardware path could drive the media event)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed (static decode), [I] inference, [U] unknown
- Inputs: `cpapp-b.bin` (Ghidra MCP read-only v7; `a6700_refs who`, `a6700_binsearch
  consts`, `a6700_disasm` raw Thumb for Ghidra analysis gaps). No run this round.

## 1. Question

E9783 decoded the consumer side (Front_Media_Event_Handler 0xBFABAA, notify 0xBFACAC) but
left the CP-side event source open. This round names the dispatch furniture around the
handler: who calls the table entry, what the slot "event state" is, and which transport
queue feeds the family.

## 2. Findings (all static, [O])

### 2.1 Slot event-state reader

`FUN_00BFCC66(n)` returns `slot[n*0x10 + 0x16B215D]`, i.e. byte **+0x0D of entry n** of the
`0x16B2150` slot array (stride 0x10, 0x42 entries - E9781). Its 9 callers are exactly the
pin/media family (incl. `Board_PinState_Handler 0xBF3C4A` and `Front_Media_Event_Handler
0xBFABAA`). So "event state 1/2/3" is the per-slot state byte at +0x0D; no code
constructs the constant 0x16B215D (all access is base-relative).

### 2.2 Handler table 0xE82270 and config blob 0x11C6BD0

- `a6700_refs who 0xBFABAB`: one pointer word **0xE822A4 = 0xBFABAB** - the media event
  handler is an entry of the board/media event handler table at **0xE82270** (~18+
  Thumb-pointer entries).
- The table base 0xE82270 has no movw/movt or literal construction; its only pointer
  word is **0x11C6BE0** inside config blob **0x11C6BD0** (E9775). Blob layout:
  `{+0x00: op-mask A = 7, +0x04: op-mask B = 7, +0x08: 0xE820A0, +0x0C: 0x1A69417,
  +0x10: 0xE82270 (handler table), +0x14: 0x1A69417, +0x18..: 7 records of
  {type, flag, 0xBB, 0x200003E, value, ..}}`.
- Sibling handlers decode cleanly (raw Thumb, Ghidra has no function boundary there):
  `0xBFA9C0`/`0xBFA9E8` read `msg[0x14]` bit 0/bit 1, merge into context bytes
  `[ctx+0x16E]`/`[ctx+0x16F]`, then notify event slots 7/8/9 via `0xBFCA0E`/`0xBFCA82` -
  the table entries are per-event-type state setters with the same 7/8/9 slot indices as
  `Front_Event_Slot_Set`.

### 2.3 Second board poster and daemon init

- `FUN_00BF1120` (blob site 0xBF1184) is a second poster beside `Board_Event_Post
  0xBF2A46`: gate `(1 << op & [0x11C6BD0] & 0x1F)` (mask word +0x00, not +0x04), queue
  label word 0x2A2, same queue `0x8F013A` via `osal_snd_msg 0x558AC4`.
- `0xBF125A` (blob site 0xBF1264; Ghidra gap, raw Thumb): board daemon init reads config
  key **0x2A20003** (`FUN_00BCCD8A`), defaults the op mask word to 7 on failure, and
  loads 16 state bytes to **0x10B9E60** (just below the `0x10B9E88` state block) from
  0xCCE70-family data.
- `Board_Config_Load 0xBF17DE` (re-read this round): config keys 0x280003..0x28001A and
  0x51000B/0x510010/0x51003C/0x51003D populate board config words 0x1ACDD88..0x1ACEAA7;
  **key 0x28001F == 3 sets `DAT_01ACDE30 = 1`** - the RM-hold guard bit that E9781 found
  gating `Front_SubCmd1_Handler` mode-1 cases 1/2.

### 2.4 Transport queue 0x92A2482F and the front copier

> **Corrected by E9786:** the compared words are **0x920111/0x920114/0x920125**
> (movw #0x0111 + movt #0x0092 builds 0x920111, not 0x9200111 - arithmetic error in
> this record), they are **descriptor pointers** into cpapp data, and 0x92A2482F is a
> **sync service mailbox** (alloc 0x28 via FUN_00559190 -> service call FUN_00BCFBBC
> -> result word -> release FUN_0055928C; no osal_snd_msg, so the c2 send telemetry
> shows zero sends on it). FUN_00BF12CA is the **board-state query service** copying
> FROM board state 0x1ACDD3C.. INTO the response buffer (direction reversed here).
> Renamed in the ledger to `Board_State_Query_Service`. The E9786 record supersedes
> this section's interpretation.

- `a6700_refs who 0xBF12CB`: the copier `FUN_00BF12CA` is referenced at **0x58B47A**
  (movw r2) inside the registration helper; `0x58B48C` calls
  **`osal_reg_sync_msg_queue_cb 0x558884`** with r0 = **0x92A2482F** (transport queue),
  r1 = 0x19D7168 (context word family used by both posters), r2 = 0xBF12CB, r3 = 0.
- `FUN_00BF12CA` (copier): compares the received message's queue-tag word against
  **0x9200111 / 0x9200114 / 0x9200125**; on match copies payload into board state
  0x1ACDD3C.. (0x1ACDD48/0x1ACDD54/0x1ACDD5C variants per tag, with `FUN_005DA9C4(0x2D)`
  side effects) and re-posts to 0x8F013A. So the CP-side front/media events ride the
  shared transport queue 0x92A2482F, tagged per event source.
- `a6700_binsearch consts 0x92A2482F`: 22 construction sites image-wide (transport queue
  shared by many modules). The literal hit at 0x3BBF6C for 0x9200111 is a halfword
  artifact (Thumb code `0x20011139`), not a construction - discarded.

## 3. Conclusion

- [O] The dispatch furniture around the media handler is now named end to end except two
  links: blob 0x11C6BD0 (op masks + records) -> handler table 0xE82270 -> per-type state
  setters; transport queue 0x92A2482F -> copier 0xBF12CA (tags 0x9200111/114/125) ->
  board state 0x1ACDD3C.. -> re-post 0x8F013A; posters gate on blob op masks; the RM-hold
  guard bit 0x1ACDE30 comes from config key 0x28001F.
- [U1] which CP hardware source (card-detect ISR/GPIO) posts the tagged messages
  0x9200111/0x9200114/0x9200125 into 0x92A2482F (22 candidate sites, families not yet
  grouped) - the missing link a CP-machine sensor model would drive.
  **Dissolved by E9786:** the tags were board-state query commands on a sync mailbox,
  not media-event messages; no hardware source posts them.
- [U2] the consumer of 0x8F013A that dispatches ops through the 0xE82270 table
  (218 construction sites of the queue handle; registration site not yet located).
- Ledger names added: `Front_Slot_State_Reader` (0xBFCC66), `Board_Event_Poster_B`
  (0xBF1120), `Board_Front_Transport_Copier` (0xBF12CA).