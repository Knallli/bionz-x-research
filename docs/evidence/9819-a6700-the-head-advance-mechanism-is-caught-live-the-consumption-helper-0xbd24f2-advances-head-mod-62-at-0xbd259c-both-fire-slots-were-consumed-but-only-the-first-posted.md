# E9819 — the head-advance mechanism is caught live: the consumption helper 0xBD24F2 advances head mod-62 at 0xBD259C (called from the receive-thread post-success path at 0x55FAD8); both fire slots WERE consumed (stamps 0); only the first produced a wake chain — the second's post is R1/R2 [U] (the filename's 'only the first posted' is the R2 reading; E9820 settles it)

Date: 2026-12-11. Round E9819, continuing the stand-in line of E9813/E9814/E9815/
E9816/E9817/E9818. Tools: `a6700_disasm` (typed Thumb decode), `a6700_refs who`,
`a6700_gate_run` (warm fork from rung `e9772c-e36004`, binary
`standin-e9817-cc1e9159`, gates `e9819_head_writer_gates.txt`, ring-word watch,
rung save `e9819-head` at epoch 40000) and `a6700_trace watch` (offline trace query).
No camera, no USB, no host `/dev/mem`; a simulator fork from a snapshot rung in QEMU
only. The run carries the stand-in lineage (playbook §2c item 4): the guard re-arm
forces the state the missing B7 producer would produce (item-1 forcing inside the
item-4 lineage); fabricating the wake on B6 stays rejected (E9791).

## Question

E9818 [I]: "there is NO head-advance on the CP side" — no decoded path writes the
scan's first index [0x03F82000]; E9817's repeat fire was "never consumed" because the
scan stays pinned at n = head+1. E9819's row (NEXT_SESSION item 10): name the
rung-26 head writer (candidates: ring registration, doorbell ISR INTID 290, DMAC-done
ISR INTID 403 / pc-0x560D74 family) and settle the repeat protocol with a rung-save
watched run.

## Findings [O] — static pass: the candidates resolve

1. **Candidate (c) DMAC-done ISR — negative.** The ISR at `0x560D10` (Thumb) reads the
   DMAC bank status (ctx `0x011A729C` -> `[r6,#0x190]` base), computes the clear value
   `0x00010001`, picks the clear word by bank (`+0x58` bank A / `+0xac` bank B) and
   stores at `0x560D74` (`str.w sl,[r2,r1]` — the access the receipts log as
   `pc=0x00560d74`), then does timer/jiffies bookkeeping (descriptor `0x016AE0C0`,
   jiffies `[0x010B98B0]`) and osal queue ops + dispatch via `0x61B660`. **No ring-word
   store anywhere in the ISR.**
2. **Candidate (a) ring registration — writes recv-index and const, NOT head.** The
   registration init `0xBD26C8` walks tables `0x016ADE20` (mode 0) / `0x016ADED0`
   (mode 1), record stride 0x58, calling `0xBD2706(table, idx, mode)`: ring idx =
   `idx*2+mode`, page = `0x03F80000 + (idx<<17)`, writes **recv-index `page+0x3CE4` =
   0** and **HIGH const `page+0x3CE0` = 1**, record+0x30 = `page+0x2000` (the scan
   base pointer, via `0xBD2498`), record+0x4C = 1, record+0x50 = `page+0x3CE8` (flag
   pointer), plus list inits `0xBD2CAA`. The head word `page+0x2000` is **not**
   written. Receive-thread spawns: `0xBD27A6`/`0xBD27BC` -> `bl 0x55F42C` (one thread
   per mode record); `0xBD27D2` pairs to `0x560008`. One unresolved side effect at
   registration: `blx 0x612934(page+0x2000, 0x1CE0)` — a veneer-island thunk
   (`0x612934 -> 0x612C7A -> 0x612D7E`), result discarded; moot once finding 4 lands
   (the mechanism needs no registration write).
3. **Candidate (b) doorbell ISR — empirically negative.** Both stand-in fires raised
   the same GIC input as a real BELL (INTID 290/289) and the head word never moved at
   fire time (E9817 warning: head 26 != tail 27); the emulator's ring-off helper
   (`cp_link_cp_ring_off`, `sony-a6700-cp.c:4626`) only refuses protected words and
   performs no mirroring.
4. **The head-advance mechanism, found and decoded.** Disassembly of
   `0xBD24F2..0xBD25AC` (Thumb):
   - entry wrapper `0xBD24EC`: `movs r2, #1; b.w 0xBD24EE` — forces the advance
     argument to 1;
   - `0xBD24F2`: `mov r6, r2`; `r5 = [r0+4]` = `[ring_state+4]` = the **head word
     pointer** (`page+0x2000`); byte-wise empty check (head vs tail; equal ->
     `mvn r0,#2` = -3); slot-copy path (`blx 0x612240`, 0x20 bytes) when r1 != 0;
   - the advance (`0xBD257E..0xBD25A6`, gated by `cbz r6`): `n = head+1`, **mod-62
     reduction via magic `0x84210843`** (`umull`/`lsrs`/`sub` chain — the same mod-62
     family as the E9815 ack reduction), stored **byte-wise** at `0xBD259C..0xBD25A6`
     (`strb r1,[r5]` / `[r5,#3]` / `[r5,#2]` / `[r5,#1]`);
   - `0xBD25AE` (E9814's "FUN_00BD25AE") is a **separate function** — the getter:
     byte reads of head/tail at `0xBD25C4..0xBD25EE`, `*out = -1/0`, slot math.
     E9818's sweep started at `0xBD25AE` and therefore never entered the advance
     helper — the root cause of the wrong "no head-advance" conclusion.
5. **Callers (`a6700_refs who 0xBD24EC`):** `0x55FAD8` in the receive thread fn
   `0x55F42C` — immediately after the per-slot result stamp `slot+0x14` (LE32 at
   `0x55FAC2..0x55FAD2`, success writes 0) on the post-success path (the `cmp r0,#2`
   release branches at `0x55FAB0..0x55FABE`) — and `0x560848` in fn `0x5607E8`, a
   second consumer of the `0x560008` spawn family. `0xBD24F2` itself has no other
   caller (only the wrapper's `b.w`).
6. **The osal wait path stays clean.** The receive-thread empty-path wait `bl
   0x5597A8` (key `0x8F00013A`) tail-branches to `0xBCFCDE`, a generic osal object
   walker with no ring constants and no head writes — the tail->head mirror
   hypothesis stays dead.

## Findings [O] — the watched run `gate-standin-e9819-wake-c1`

Warm fork from rung `e9772c-e36004`, binary `standin-e9817-cc1e9159`
(sha256 `cc1e9159...`, rebind `1521a1ee...` ACCEPTED), stand-in options
`standin-wake-cmd=16000, standin-wake-cmd2=17000`, epoch target 60000, gates
`e9819_head_writer_gates.txt` (24: the E9817 nineteen relabeled plus `E9819_SCAN abs
BD25AE`, `E9819_DMAC_ECHO abs BD2F44`, `E9819_DMAC_FETCH abs BD2F5E`,
`E9819_CONSUMER2 abs 55EF6C`, `E9819_DMAC_CLR abs 560D74`), watch
`cp:0x3F82000+8:rw` and `cp:0x3F83CE0+8:rw`, rung save `e9819-head` at epoch 40000.

Both fires reproduced (tail 26->27 slot `0x3f82c60`; fire 2 tail 27->28 slot
`0x3f82c80`, not-idle warning head 26 != tail 27 at injection). **stderr ordering:
fire 2 (line 31) precedes ALL consumption DMAC activity (from line 32)** — both fires
land back-to-back at resume (the virtual clock is already past both stand-in
deadlines), and the consumption bookkeeping runs after both. The watch trace
(`a6700_trace watch`, newest complete dump e039900, epoch 39900, 64 records) catches
the consumption bookkeeping for **both** slots:

```
R head=0x1a(26) @0xbd25c4..ce + tail=0x1c(28) @0xbd25da/e2   ; getter fn B, post-fire2
W head=0x1b(27) @0xbd259c/a4/a6 (+byte 0)                     ; advance helper: 26 -> 27
W recv=0x1b(27) @0x55f5a2/ac/b0/b6                            ; recv-index ack LE32 bytes
R head=0x1b(27) + tail=0x1c(28) @0xbd25c4..                   ; getter: n=28 pending
W recv=0x1c(28) @0x55f5a2..b6                                 ; ack f(28)
R head/tail @0xbd2502..1a                                     ; 0xBD24F2 empty check
W head=0x1c(28) @0xbd259c..                                   ; advance helper: 27 -> 28
R recv=0x1c(28) @0x55fb0c..16                                 ; recv-index READ at 0x55FB0C
R head=0x1c(28) == tail=0x1c @0xbd25c4..                      ; getter: empty -> wait
```

Final gate counts (`pc_gates.log` GATE lines, verdict reached, epoch 60000,
wall 879.6 s, CONTROL **5752 identical** to E9815/E9816/E9817 = deterministic):

| gate | va | hits | first/last icount | note |
| --- | --- | --- | --- | --- |
| SCAN | 0xBD25AE | **3** | 13521 / 166312 | getter called per loop pass |
| RXPOST | 0x55F8BE | **2** | 28749 / 143917 | #1 = f(27) post; #2 after fire2 AND after fetch#2 — see readings |
| DMAC_FETCH | 0xBD2F5E | **2** | 14883 / 129154 | body fetch for f(27) and f(28) |
| DMAC_ECHO | 0xBD2F44 | 149 | 32420 / 172633156 | echo path runs continuously |
| DMAC_CLR | 0x560D74 | 151 | 22391 / 172647385 | ISR clear store (candidate c pc) |
| B7_POLL | 0x731962 | 1 | 294314 | one poll cadence |
| WAKE_SLOT | 0x731F68 | **1** | 48049 | fire1 chain only |
| WAKE_ENTRY / GUARD_PASS / ALLOC_OK / POST_TRY / POST_OK | 0x73218C..0x732250 | 1 each | 48058..49746 | fire1 chain only |
| RCV_RET / RCV_OK / DISPATCH / DISP_T0 | 0x58FE06..0xBFC8E0 | 1 each | 51830..52773 | daemon woke, dispatched table[0] |
| MONITOR / DISP_T2 / DAEMON_ENTRY / DAEMON_EXIT / ALLOC_FAIL / POST_FAIL | — | 0 | — | as E9816/E9817 |
| CONSUMER2 | 0x55EF6C | **0** | — | the second consumer family never ran in this window |
| CONTROL | 0x1E396C | 5752 | — | identical to the E9815-E9817 runs |

Rung readback (`e9819-head`, saved at epoch 40000 — after both consumptions;
`a6700_ram`, stand-in lineage):

- CP HIGH: head `0x3F82000` = **28**, tail `+0x4` = **28** (watch: 26->27->28);
  const `0x3F83CE0` = 1, **recv-index `0x3F83CE4` = 28**, **flag `0x3F83CE8` = 0**
  (cleared after consumption — the E9817 flag-cleared reading confirmed).
- CP LOW `0x3F80000/04` = 54/54 (quiescent in this window, unchanged from the rung).
- **Slot f(27) `0x3F82C60` and f(28) `0x3F82C80` are identical:**
  `{0x03F9E000, 8, 0x14, 0x901502C7, 0, 0}` — len 0x14, dst 0x901502C7 as injected;
  **the result stamp `slot+0x14` = 0 (success) on BOTH slots** — consumption #2 ran
  the success path (stamp 0 at 0x55FAC2..D2) and the consume helper (head advance).
- ring_state `0x016ADE4C` (table+0x2C): `[+4] = 0x016ADE50 = 0x03F82000` (the scan
  base IS the HIGH head word pointer — the consume helper's `r5 = [r0+4]` lands on
  the watched word), `[+8] = 2`, `[+0xC] = 0x4C` (stride), `[+0x24] = 0x03F83CE8`
  (flag pointer), `[+0x28] = 0xC3` (the E9815 service id).
- State words: `[0x019CA550] = 1`, `[0x019CA554] = 0` (scan#2 path active, E9818),
  `[0x019CA558] = 1`, `[0x019CA55C] = 0x4C`, `[0x019CA564] = 0x49` (lock word).
- AP page: `0x403F80004` = **28** — the echoed recv-index final value (echo frame
  part 1 lands on AP-page +0x4, E9818) ✓; `0x403F80000` = 27 [U] (not written by
  the echo parts; identity open).

## Findings [I] — interpretation

1. **The rung-26 head writer is the receive thread itself, through the consumption
   helper.** Head starts 0 (DRAM zero; registration demonstrably never writes it);
   the AP sent 26 HIGH commands during boot (tail -> 26 via the A4 link route, whose
   shape writes slot+tail+flag but never the protected head word); the CP consumed
   each one, advancing head 1..26 mod 62. The rung value head=26=tail means "all
   consumed". No mirror, no unnamed writer, no boot residue.
2. **E9817 is corrected: f(28) WAS consumed.** The ack-28 and the head advance 27->28
   ran after fire 2; the "head 26 != tail 27" warning was read at injection time,
   before the bookkeeping. What is genuinely missing for the second fire is the
   **post**: the RXPOST branch (`0x55F8BE`, `osal_snd_msg`) did not execute in the
   fire2 era, so no wake chain ran on f(28).
3. **E9818 is corrected: the head advance exists.** Its receive-thread-internal
   negative (no ring-word store inside fn `0x55F42C`) remains true — the store is in
   the callee `0xBD24F2` — but the record's headline ("NO head-advance on the CP
   side") is refuted by the watch. The static sweep's function-start label
   (`0xBD25AE`, the getter) left the advance helper outside the swept range.
4. **The post asymmetry is the new boundary — with two readings.** The stamp
   evidence (slot+0x14 = 0 success on BOTH slots) and the stderr ordering (fire2
   precedes all consumption; RXPOST#2 icount 143917 sits after fire2 and after
   fetch#2 129154, before scan#3 166312) leave two consistent readings:
   - **R1:** RXPOST#2 IS f(28)'s post (the success stamp is the post result): the
     message reached the CA queue but the wake chain never ran on it (WAKE_SLOT
     stayed 1) — the blocker moves to the CA-queue handler / dispatcher case-1
     routing side (what changed there after dispatch #1?).
   - **R2:** RXPOST#2 is an unrelated post and consumption #2 skipped the RXPOST
     branch: the post state machine (`0x55F7B0..0x55F8C8`: wait key `0x8F00013A`,
     dispatch `0x61B660` with `0x00FBD793`, cleanups `0xBD2E8C`/`0xBD2E6C`/
     `0xBCFBBC`, releases) reaches the RXPOST branch behind the state-word check
     **`0x019CA550` read + `cmp #0` at `0x55F888..0x55F896`**, while the ack +
     head-advance bookkeeping is unconditional; the stamp would then be the
     DISPATCH result, not the post result. [I] candidate: the state word was
     cleared between the two consumptions and the post branch was skipped. The
     rung shows `[0x019CA550] = 1` at epoch 40000 — it could have been 0 during
     consumption #2 and been set back by a later wake write (0x55F7F6/0x55F948/
     0x55FA42/0x55FA68/0x55FC00); the watch did not cover the word.
   E9818's "RXPOST#2 precedes fire2" is wrong (its epoch attribution used a
   misconstruction — runctl `guest_ns` confirms epoch = guest virtual clock ms;
   the stderr line order is authoritative: fire2 at line 31, consumption DMAC
   from line 32). Whether RXPOST#2 is f(28)'s post is the E9820 discriminator.

## Boundaries and safety

A simulator probe/run is a fork from a snapshot rung in QEMU only and never touches
the real camera. The stand-in options are default-off model decisions in the
emulators checkout (`standin-wake-cmd`, `standin-wake-cmd2`); a rung saved with them
on belongs to the stand-in line and is named as such. No value on the guest was
forced except the guard re-arm (the B7-receiver success shape) inside the item-4
lineage.

## Verdict

The head-advance mechanism is **named**: consumption helper `0xBD24F2` (wrapper
`0xBD24EC`), `head := (head+1) mod 62`, byte-wise store at `0xBD259C..0xBD25A6`,
called from the receive-thread post-success path `0x55FAD8` and from fn `0x5607E8`
at `0x560848`. Both stand-in fire slots were consumed (watch receipts; rung 28/28/
recv 28, stamps 0 on both slots). E9818's "no head-advance" and E9817's "never
consumed" are corrected in place. The repeat wake is still **not delivered**: the
second consumption produced no wake chain (WAKE_SLOT 1) — either its post never ran
(R2, state-word gate) or its post ran but the CA-queue handler never routed it to
case 1 (R1). F31-H28 stays open; its discriminator is rewritten (the old "monitor
hits > 1" criterion mis-states the state machine — monitor is a second-wake event
by construction, E9816).

## Next row (E9820)

The R1/R2 discriminator: gate the post-branch entry `0x55F890` and the state-word
stores (`0x55F7F6`/`0x55F948`/`0x55FA42`/`0x55FA68`/`0x55FC00`), watch
`0x019CA550` (rw), and gate the CA-queue handler side (dispatcher `0x234768` plus
the case-1 entry toward `0x731F68`). R1 predicts RXPOST#2's message is dequeued by
the dispatcher without reaching case 1; R2 predicts no third RXPOST-era post-branch
entry after fetch#2. The rung-readback baseline is now pinned (28/28/28, flag 0,
stamps 0/0, AP-page +0x4 = 28), so one gated warm fork settles it.