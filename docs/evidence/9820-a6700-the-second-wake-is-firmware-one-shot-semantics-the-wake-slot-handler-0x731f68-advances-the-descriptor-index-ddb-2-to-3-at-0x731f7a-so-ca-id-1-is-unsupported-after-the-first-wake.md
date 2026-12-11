# E9820 — the second wake is firmware one-shot semantics: the wake-slot handler 0x731F68 advances the descriptor index DDB 2->3 at 0x731F7A, so CA id-1 is unsupported (default handler 0x730D80) after the first wake — E9819's R1/R2 are both superseded

Date: 2026-12-11. Round E9820, continuing the stand-in line of E9813/E9814/E9815/
E9816/E9817/E9818/E9819. Tools: `a6700_gate_run` (the completed run
`gate-standin-e9820-post-c1`: verdict reached, exit 0, epoch 60000, 0/10 checks failed,
rung save `e9820-post` at epoch 40000; gates `e9820_post_branch_gates.txt`, 20 `E9820_*`
gates; watches `3F82000+8:rw`, `3F83CE0+8:rw`, `019CA550+8:rw`, `01258C00+8:rw`),
`a6700_trace sends` / `a6700_trace watch` (offline trace queries), `a6700_ram --words`
(rung readback), `a6700_disasm` / `a6700_binsearch consts` (typed Thumb decode),
`a6700_refs who`. No camera, no USB, no host `/dev/mem`; a simulator fork from a snapshot
rung in QEMU only. The run carries the stand-in lineage (playbook §2c item 4): the guard
re-arm forces the state the missing B7 producer would produce (item-1 forcing inside the
item-4 lineage); fabricating the wake on B6 stays rejected (E9791).

## Question

E9819 left the second consumption's missing wake chain as R1 vs R2: R1 — RXPOST#2 (icount
143917) IS f(28)'s post but the CA-queue handler never routed it to dispatcher case 1;
R2 — RXPOST#2 is unrelated and the post branch (behind the state-word check 0x019CA550 at
0x55F888..96) was skipped while the ack + head-advance ran unconditionally. E9820's row
(NEXT_SESSION item 11): gate the post-branch entry 0x55F890 + the state-word stores, watch
0x019CA550 rw, gate the dispatcher 0x234768 + the case-1 entry, and settle which reading
holds; the rung-readback baseline is pinned (28/28/28, stamps 0/0).

## Findings [O] — the run discriminates; both R1 and R2 are superseded

### 1. R2 is refuted: the post branch ran (path P-A completed for both fires)

Gate counts from `gate-standin-e9820-post-c1`: `RXPOST 0x55F8BE hits=2` (ic 28749,
143917), `SLCHK hits=2`, `POSTRES hits=2` (30501, 145017); `R4PATH/STATERD/POSTPATH/POSTB/
R4ZERO` all 0. Both consumptions completed **path P-A** (`sl==0` -> `osal_snd_msg`); the
post was not skipped. `a6700_trace sends`: `osal_snd_msg(0x901502c7) x721` — from
`0x55f8c2 x2` (the P-A post return, fire1 + fire2) and `0x73036a x719` (the display service
periodic, section 5). **Message #2 was posted to the CA queue 0x901502C7.** R2's "the post
branch was skipped" is wrong.

### 2. R1 is half right: the message was dequeued as id-1 but routed to the DEFAULT handler

Full watch stream on `0x01258C00` (dispatcher context copy), fire2 skeleton:
`W4 0x1258c00 = 0x1` at pc `0x234782` ic 154407 (context write; word0=1 -> byte0=1 = id-1);
read `0x73099E` ic 154418 (the dispatcher's own context read via `0x73098E`); TBB byte0
load `0x23478C` ic 154573 (byte0=1); a **second** `0x73099E` read ic 154593 (the selected
handler calls `0x73098E`); `0x2348E2` ic 156568 (dispatcher epilogue: context copied back);
**no `WAKE_SLOT 0x731F68`** (`WAKE_SLOT`/`WAKE_ENTRY` hits stay 1 = fire1 only). So the
dispatcher DID dequeue message #2 and DID see byte0=1, but the case-1 handler it resolved
to was NOT the wake slot. R1's "never routed it to case 1" is right in effect but the
mechanism is routing, not a missing dequeue.

### 3. Root cause: the descriptor index byte [0x16EFDDB] changed 2 -> 3 between the fires

`Board_Cmd_Dispatch_Tbb 0x234768` routes
`handler = LE32[LE32[0xD324CC + [0x16EFDDA]*4] + [0x16EFDDB]*0x14 + byte0*4]` (`ldrb` of
both index bytes; level-1 table `0xD324CC = {0x10C77DC, 0x10C77F0, 0x10C7804, 0x10C7854,
0x10C7890}`). Rung readback (`a6700_ram --words`):

- rung `e9772c-e36004` (epoch 36004, pre-fire): word `0x16EFD8 = 0x02040000` -> **DDA=4,
  DDB=2** -> byte0=1 -> `LE32[0x10C78BC] = 0x00731F69` -> **`0x731F68` wake slot** (fire1
  works).
- rungs `e9819-head` and `e9820-post` (epoch 40000): word `0x16EFD8 = 0x03040000` ->
  **DDA=4, DDB=3** -> byte0=1 -> `LE32[0x10C78D0] = 0x00730D81` -> **`0x730D80`** (default).

`0x730D80` decodes as the **default/unsupported handler**: `bl 0x73098E` (context reader —
explains the second `0x73099E` read at 154593), then `mov.w r0,#0x15E; bl 0x72FCC8`
(report unsupported-command id 0x15E), `movs r0,#0xFF; pop {r7, pc}`. `0x730D81` appears
in ~10 descriptor slots (filler/default). **Message #2 was dequeued, dispatched, and
rejected as unsupported because the descriptor index byte [0x16EFDDB] changed 2 -> 3
between fire1 (ic 48035) and fire2 (ic 154573).**

### 4. The wake slot handler ITSELF writes DDB:=3 — the one-shot is firmware design

Typed decode of the wake-slot handler `0x731F68`:

```
0x731f68  push {r7, lr}; mov r7, sp
0x731f6c  bl  #0x73218c                 ; Display_Info_Msg_Send (wake entry)
0x731f70  movw r0,#0xfdcc; movt r0,#0x16e   ; r0 = 0x016EFdcc
0x731f74  movs r1,#3
0x731f7a  strb r1,[r0,#0xf]             ; [0x16EFDDB] := 3  (descriptor row 2 -> 3)
0x731f7c  movw r1,#0x7841; movt r1,#0x1a1   ; r1 = 0x01A17841
0x731f84  ldrb r0,[r1]                  ; r0 = [0x01A17841]
0x731f86  cmp r0,#1; bne #0x731f90
0x731f8a  movs r0,#0; strb r0,[r1]      ; if [0x01A17841]==1 -> clear
```

**Processing a CA id-1 wake in row 2 advances the display descriptor index to row 3** (and
conditionally clears gate byte 0x01A17841). The wake slot is one-shot per display state.
fire2 (id-1) is then routed via row 3 byte0=1 = default 0x730D80. **The "second wake chain
missing" recorded in E9816/E9817/E9819 is firmware design, not a model defect.**

The descriptor table is **static**: `0x10C7890+0xA0` is byte-identical between rungs
`e9772c-e36004` and `e9820-post`; the index change is a state transition, not a table write.
The only constant writer of the index pair found in cpapp-b.bin is `0x7308F8` (a display
service re-init that writes `(DDA=4, DDB=1)` at `0x730946/0x730954` and returns 0xFF); no
constant construction of `0x16EFDD8/DD9` or of DDA/DDA-with-2/3 exists (`a6700_binsearch
consts`), so the 2->3 transition is the wake handler's `strb` (found here) — not a template
copy or a wide store.

Full DDA=4 vtable (row stride 0x14, 5 slots for byte0=0..4; `default` = 0x730D80):

| DDB row | byte0=0 | byte0=1 | byte0=2 | byte0=3 | byte0=4 |
|---|---|---|---|---|---|
| 0 @0x10C7890 | default | default | default | default | default |
| 1 @0x10C78A4 | 0x731D13 | default | 0x730F17 | default | 0x731D53 |
| 2 @0x10C78B8 | 0x730D71 | **0x731F69 (wake)** | 0x730F17 | default | 0x730D9D |
| 3 @0x10C78CC | **0x731F95** | default | 0x730F17 | default | 0x731D53 |
| 4 @0x10C78E0 | 0x730D71 | **0x732137** | 0x730F17 | default | 0x730D9D |

Only `0x731F68` calls `Display_Info_Msg_Send 0x73218C` (E9801: the callers of 0x73218C are
0x730BBA, 0x731F68, boot 0x2343E8). `0x731F94` (row 3 byte0=0) and `0x732136` (row 4
byte0=1) are NOT wake handlers (`0x731F94` reads [0x16EF870]/[0x16EF86C] -> 0xBDB09A ->
report 0x15B; `0x732136` calls 0x73225C + checks 0x01258BE8 + 0x233E00). So after the state
advance, **no CA id in row 3/4 wakes the display info via this path** — the repeat protocol
(id-1 twice) cannot produce a second wake. The wake slot exists only in row 2 byte0=1.

### 5. Steady state: the display service periodically sends CA id-4 (dispatcher hits accounted)

Full watch stream (`a6700_trace watch --limit 20000`): after the two stand-in wakes, the
dispatcher runs a periodic cycle `W4 0x1258c00 = 0xbf0804` (byte0=4) -> `0x73099E` read ->
TBB byte0=4 -> handler for the DDB=3 row (0x731D53) -> `0x73099E` -> epilogue `0x2348E2`,
repeating ~every 11s of icount. word0 varies (0xbf0804, 0x04, 0xaad604 — tag<<16|payload);
byte0 stays 4. These are the display service's periodic CA id-4 messages
(`osal_snd_msg(0x901502c7)` from `0x73036a x719`). **719 periodic + 2 stand-in posts = 721
dispatcher hits — fully accounted.** No write to the 0x16EFDx region appears in the watch
(it was not watched; the DDB writer is the wake handler, found statically in section 4).

### 6. New fact: a CP-internal runtime producer of 0x902804B7 (corrects E9802)

`a6700_trace sends`: `osal_snd_msg(0x902804b7) x1` at ic 109121, caller context lr
`0x58fff6` — inside the Board daemon task region. Decode of `0x58FFA0..0x590040`: the
daemon event loop calls `bl 0x558AC4` at `0x58fff2` (r0=fp+1, a resolved queue handle;
r1=[sp+8]), and on success calls `Board_Event_Post(0, 1, 0x22, 0xAF, ...)` via `0xBF2A46`.
`0x558AC4` is the osal send helper E9802 already named ("post osal_snd_msg(dst, buf)
(0x558AC4, mode 0)"); the daemon passes a **resolved queue handle, not a qid literal** —
which is why E9802's constant/literal sweep missed it. This is event reporting (fired once
in the window, not per-frame); the per-frame display-update driver is still the vcom peer
(E9808/E9816). The F31-H24 frame-path boundary is NOT overturned, but E9802's "[O-neg,
static] no sender / the producer lies outside the scanned inputs" is corrected in place: a
CP-internal runtime producer exists in cpapp-b.bin (the Board daemon event loop).

## Verdict

- **R2 refuted** (the post ran, path P-A). **R1 refined** (dequeued as id-1, routed to the
  default handler, not to case 1). **True mechanism:** the one-shot wake slot + descriptor-
  index advance (`0x731F7A` writes DDB:=3 inside the wake handler).
- The second wake via id-1 is **impossible after the state advance** — firmware semantics,
  not a model defect. Monitor dispatch (table[1]) via the AP-command wake path is
  unreachable without a state rewind or a different trigger.
- The path to daemon re-dispatch is **unchanged**: the vcom peer model (default-off
  contract, owner decision) — the vcom frame cadence is the repeat source on real hardware
  (E9808/E9810/E9816). The stand-in lineage has exhausted what it can prove on the
  AP-command wake path.
- E9802 corrected in place (B7 producer: the daemon event loop via a resolved handle).

## [I] Inference and [U] unknowns

- [I] The descriptor index DDB is a display-state selector; the wake slot is one-shot per
  state and the handler advances the state. Well-supported by the static decode (the `strb`
  is straight-line after the wake call) and the rung readback (2 -> 3, deterministic across
  both stand-in runs).
- [U] The exact intermediate DDB value at fire2 dispatch time (the rung is a single time
  point at epoch 40000; DDB could have been 0/1/3 at dispatch — all route byte0=1 to the
  default 0x730D80, so the routing verdict is robust regardless). The 2->3 writer is the
  wake handler's `strb` (section 4); no other constant writer exists.
- [U] Whether the daemon's B7 send (section 6) is a frame driver or pure event reporting —
  it fired once, not per-frame; a future static pass (xrefs of the daemon's B7 handle / the
  0x559190 receive source) can settle it.

## Provenance

Run `gate-standin-e9820-post-c1` (stand-in lineage, binary as E9817/E9819, rung
`e9772c-e36004`, gates `e9820_post_branch_gates.txt`, rung save `e9820-post`). Rung
readbacks `e9772c-e36004` / `e9819-head` / `e9820-post` via `a6700_ram`. Static decode via
`a6700_disasm` (Ghidra cp space) and `a6700_binsearch consts`. Trace queries via
`a6700_trace sends` / `a6700_trace watch`. Claim C9430. F31-H28 stays open (the vcom peer
model decision is the path); E9819's R1/R2 are superseded by sections 1-4.