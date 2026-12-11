# E9817 — the second stand-in fire was injected exactly (tail 27 -> 28, slot 0x3f82c80, flag + doorbell) but the guest never consumed it: consumption left the HIGH head word +0x2000 at 26 and the scan stays pinned to n = head+1; new facts: the B7 receiver is called once in the window and the receive thread posts one unidentified second message

Date: 2026-12-11. Round E9817, continuing the stand-in line of E9813/E9814/E9815/E9816.
Tools: `a6700_gate_run` (one log-only gated co-sim run), the E9816 static decodes (carry-over,
no new static pass this round — one static pass = one record). No camera, no host `/dev/mem`.

## Question

E9816 delivered the FIRST daemon wake through the stand-in and decoded the state machine:
`table[0] 0xBFC8E0` returns state 1 by default, so Board_Monitor_Task (`table[1]`) needs a
SECOND wake. The one-shot guard `0x01A17847` is cleared by every successful post and
re-armed only by the B7 receiver `0x731962` (whose vcom producer is absent in co-sim,
E9811/E9812). E9816 left two [U]s: the daemon state after the first dispatch was not
observed, and the B7 poll cadence was not gated. This round builds the second-fire
stand-in extension (owner-pre-authorized model decision, 2026-12-12 standing
authorization) and asks: does a second, guard-re-armed wake reach the daemon's
`table[1]`?

## Model change (emulators checkout, stand-in lineage)

New machine option `standin-wake-cmd2` (uint32, default 0 = off, never set by a preset).
At guest ms N2 (validated > N1, compute mode only) `cp_standin_wake_fire2`
(a) re-arms the wake-guard byte pair `0x01A17846`/`0x01A17847` to 1 with BYTE writes —
exactly the B7 receiver `0x731962`'s success shape (E9816 decode [O]); the vcom peer that
would post B7 is absent in co-sim, so this forces the state the missing producer would
produce (§2c item 1's forcing, inside the item 4 stand-in lineage) — and (b) re-enters the
proven E9815 tail-driven producer for ONE more slot (one-shot latch cleared, log tagged
E9817). Minimal re-entry; the E9815 fire path itself is unchanged. Build: `ninja
qemu-system-aarch64` rc 0 (only the pre-existing `cp-preload` %llx warning); binary
`bins/standin-e9817-cc1e9159/qemu-system-aarch64` sha256
`cc1e91598e39e8be21dbf3941795247fbe6f01d776afb2890978dd06addaebe2`.

## Findings [O] — run gate-standin-e9817-wake-c1

`--like gate-standin-e9813-wake-c2`, rung `e9772c-e36004` (binary sha 1521a1ee…, rebind
ACCEPTED), `--cp-opt standin-wake-cmd2=17000`, 19 log-only gates
(`artifacts/a6700-boot/gates/e9817_second_wake_gates.txt`: the E9816 set plus B7_POLL
`0x731962`). Verdict **reached** (--stop-at-epoch 60000), total icount 7,555,905,399;
CONTROL 5752 (36018..59993) — identical to E9815/E9816 (deterministic). Receipt:
/home/simon/a6700-runs/gate-standin-e9817-wake-c1/ (+ .runspec.json, .gate.json).

1. **Fire 1 (guest ms 16000, epoch 36004) is identical to E9815/E9816:** RXPOST#1
   (icount 28749) -> WAKE_SLOT -> WAKE_ENTRY -> GUARD_PASS -> ALLOC_OK -> POST_TRY ->
   POST_OK -> RCV_RET -> RCV_OK -> DISPATCH -> DISP_T0 (icount 48049..52773). Fire log:
   "live tail 26 -> n 27, slot at CP PA 0x3f82c60".
2. **RXPOST hit 2** (E9815/E9816 had 1): the second hit is seq 11 at icount 143917 — the
   receive thread posted one more message between the first dispatch and the run end. It
   is NOT the wake path (WAKE_SLOT and WAKE_ENTRY stayed at 1). Destination/ring index
   not gated — identity unresolved.
3. **B7_POLL `0x731962` hit 1** (icount 294314, epoch 36010): the B7 receiver IS called
   once in the window, after fire 1's chain. The poll result (success = guard re-arm vs
   failure) was not gated. This partially answers E9816's [U]: a poll cadence exists.
4. **Fire 2 (guest ms 17000): producer side exact, guest consumption absent.** stderr:
   "ring idx 0 is not idle at fire time (**head 26 != tail 27**); injecting at the
   producer position anyway" — consumption of f(27) NEVER ADVANCED the HIGH head word
   +0x2000 (still the rung value 26, one second after consumption). Then "live tail 27 ->
   n 28, slot at CP PA 0x3f82c80" (= 0x03F82000 + f(28), exactly as predicted in §2),
   tail advanced to 28, flag +0x3CE8 published, doorbell raised. The guard re-arm (two
   byte writes) completed without fault; the run reached epoch 60000.
5. **No chain hit after seq 12** through epoch 60000: the second slot f(28) was never
   consumed. Final counts: RXPOST 2, B7_POLL 1, every wake/daemon gate 1 (fire 1 only);
   MONITOR, DISP_T2, DAEMON_ENTRY, DAEMON_EXIT, ALLOC_FAIL, POST_FAIL all 0.

## Inference [I]

1. The stand-in producer side works for repeats (tail-driven injection exact, guard re-arm
   safe), but a second wake via ring injection is INVISIBLE to the guest unless the
   head-advance mechanism is replicated: consumption does not advance the HIGH head, so
   the consumer's scan position (n = head+1 = 27, already consumed, flag cleared) never
   looks at f(28).
2. E9816's [U] "daemon state after the first dispatch" stays open — the second wake was
   never delivered, so `table[1]`/MONITOR was never reached and the state table[0]
   returned is still unobserved.
3. The repeat protocol of E9240 section 5.4 needs its head-advance (or receive-index
   (+0x3CE4)-driven) consumption mechanism named before a repeat stand-in can deliver.
   F31-H28 stays open; the first-hop result of E9816 stands unchanged.

## Limits

- [U] RXPOST#2 identity (destination queue / ring index not gated); the B7 poll result
  (entry gated only); the end-of-run ring state (this run saved no rung — head/tail/
  receive-index/flag words not read back); whether the scan `0xBD25AE` ran at fire 2's
  doorbell (SCAN was not in this run's gate file; E9815 had it at 2 hits).
- This run belongs to the **stand-in lineage** (playbook §2c item 4): message format [O]
  from the receiver decodes, trigger/timing [A]; the guard re-arm forces the state the
  missing B7 producer would produce. A rung saved with `standin-wake-cmd`/`cmd2` on must
  be named as stand-in lineage. Fabricating the wake on B6 stays rejected (E9791).
- The guard re-arm wrote CP bus PAs verified by the E9809 rung read
  (`[0x1A17846]=1, [0x1A17847]=1` at those PAs); the writes themselves are not
  observable in this run (no rung save).

## Repeatability

- Run: `A6700_REBIND_QEMU=1521a1ee… a6700_gate_run --like gate-standin-e9813-wake-c2
  --rung e9772c-e36004 --qbin …/bins/standin-e9817-cc1e9159/qemu-system-aarch64 --gates-cp
  artifacts/a6700-boot/gates/e9817_second_wake_gates.txt --cp-opt standin-wake-cmd2=17000
  --name standin-e9817-wake-c1`.
- Machine change: `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` (`standin-wake-cmd2`,
  `cp_standin_wake_fire2`, property registration, init validation) — emulators checkout,
  committed with this round.
- Notes: `artifacts/a6700-boot/analysis/notes/e9817/notes.md`; E9816 record (state machine,
  guard, receiver decodes); E9240 §5.4: `docs/evidence/9240-a6700-cp-ap-link.md`.

## Next (E9818)

Name the head-advance mechanism. (a) Static: construction sites of the HIGH head word
(0x03F82000 pattern) via `a6700_binsearch consts --cp`; typed decode of the receive-thread
consumption/ack path (0x55F42C loop, scan call sites 0x55F558/0x55FC6C, acks
0x55F5AA..0x55F5B6, empty path 0x55FC86) for the guest store that advances head — or
proof that consumption is receive-index-driven and the scan's pending test differs from
head+1. (b) Run: gates on SCAN 0xBD25AE + RXPOST + the B7 receiver internals, and a rung
save (or mid-run RAM read) to capture head/tail/receive-index/flag after both fires.
> **CORRECTION (E9819, in place; this record is not rewritten).** The headline claim
> "the guest never consumed it" is REFUTED by watch evidence from run
> `gate-standin-e9819-wake-c1`: slot f(28) WAS consumed — the recv-index was acked to
> 28 (`W1 0x3f83ce4 = 0x1c pc 0x55f5ac`) and the head word advanced 27 -> 28
> (`W1 0x3f82000 = 0x1c pc 0xbd259c`, consumption helper `0xBD24F2`). The
> "head 26 != tail 27" warning in this record's receipt was read at injection time,
> before the consumption bookkeeping ran; the bookkeeping (ack + head advance) runs
> after both fires. What is genuinely missing for the second fire is the **POST**: the
> RXPOST branch (`0x55F8BE`, `osal_snd_msg`) did not execute in the fire2 era (RXPOST#2
> at icount 143917 precedes fire2), so no wake chain ran on f(28). The RXPOST#2
> identity stays [U]; the post-branch condition (state word `0x019CA550` check at
> `0x55F888..0x55F896` inside the post state machine) is the named candidate, deferred
> to the next row. E9817's injection-exactness result (tail-driven slot, guard re-arm,
> echo frame #3245 via DMAC bank A) stands.
