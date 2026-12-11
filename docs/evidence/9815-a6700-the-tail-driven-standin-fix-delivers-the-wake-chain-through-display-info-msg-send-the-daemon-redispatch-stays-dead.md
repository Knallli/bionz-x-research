# E9815 — the tail-driven stand-in fix delivers the wake chain through Display_Info_Msg_Send: the CP ring scan consumes the fabricated slot and WAKESLOT/WAKESEND fire once, but the daemon re-dispatch (0x58FD94/0xBFC908) stays dead in this firmware generation

Date: 2026-12-11. Round E9815, continuing the stand-in line of E9813 (negative first
attempt) and E9814 (ring trace). Tools: `a6700_disasm`, `a6700_refs`, `a6700_ram` (rung
reads), the emulators machine change (commit `71ae877`), and one gated co-sim run
`gate-standin-e9815-wake-c1` from rung `e9772c-e36004`. No camera, no host `/dev/mem`.

## Question

E9814 left `[U]`: the ring scan `0xBD25AE` base is the runtime pointer `[r4+0x30]`, and its
relation to the E9240 HIGH-window protocol was unresolved; the E9813 stand-in wrote a
fixed-PA slot the scan could never see. Resolve `[U]`, then fix the stand-in to the real
discovery mechanism and run it.

## Findings [O] — static

1. **The scan decoded exactly.** Mask `movw #0xffe0` + `movt #0x7ff` = `0x7FFFE0` (earlier
   notes said `0x7FFE0`). With `A = LE32[base+0..3]` (head), `B = LE32[base+4..7]` (tail),
   `n = A+1`: `A==B` -> empty; else `slot = base + ((((n<<2) & 0x7FFFE0) | (n&7)) << 5)`
   and the scan RETURNS `A`. Two-level slot layout `f(n) = 1024*(n>>3) + 32*(n&7)`: 8 slots
   per 1 KiB group, stride 32.
2. **The formula matches the live AP traffic.** The E9572/E9813 log slots
   `0x3f83860/880/8a0` = `0x03F82000 + f(51/52/53)` — consecutive ring indices 51/52/53
   (mod 62). E9813's "index 115/116/117 with base 0x3F80000" had two offsetting errors
   (+64 index, −0x2000 base) that cancelled to the same PA.
3. **The scan base resolved — spawn chain.** Record tables `0x016adE20` (mode-0 pages) and
   `0x016adED0` (mode-1 pages), record size `0x58`, `ring_state = record+0x2c`, base =
   `[record+0x30]` = the record's HIGH-head pointer. `0xBD2E22` returns the service id;
   `0xBD2426` spawns table1 threads for ids 0xC2/0xC7 and `0xBD244C` table0 threads for
   0xC3/0xC8 (`r0 = idx*0x58 + table`, `bl 0x55F42C`). So the receive thread's `r4` IS the
   static record: **service 0xC3 <-> ring idx 0** (page `0x03F80000`, HIGH head
   `0x03F82000` — the ring the E9572 receipts show the live AP writing), 0xC2 <-> idx 1,
   0xC8 <-> idx 2, 0xC7 <-> idx 3. E9814's `[U]` is resolved.
4. **Consumer side.** After the scan the thread computes `(A+1) mod 62` (magic sequence
   `0x55F57C..0x55F598`) and stores it LE32 to `[record+0x28] (= page base) + 0x3CE4`
   (`0x55F5A0..0x55F5B6`, the E9240 ack range), then reads the message header from the slot.
   Between scans the thread blocks on the osal wait keyed `0x8F00013A` (`bl 0x5597A8` at
   `0x55F4EC`/`0x55FCDC`) — consumption is event-driven.
5. **Live ring state** (rung `e9772c-e36004`): idx 0 head/tail/recv-idx = 26/26/26, flag 0;
   idx 2 = 2/2/2; idx 1/3 = 0. Lockstep head==tail==recv is consistent with E9240 §5.4's
   cycle (AP produces -> CP consumes+acks -> AP advances the head; the head words are
   AP-owned per rule 1).
6. **The fix** (emulators `71ae877`): `cp_standin_wake_fire` now reads the live head/tail,
   refuses `tail >= 62` and the wrap edge (E9240 rule 5), computes `n = tail+1`, writes the
   descriptor (unchanged [O] format) at `0x03F82000 + f(n)`, advances the tail word,
   publishes flag `+0x3CE8 = 1`, then raises the BELL. `standin-wake-cmd-slot-pa` default
   0 = compute mode; non-zero keeps the legacy E9813 fixed-PA diagnostic placement.

## Findings [O] — run gate-standin-e9815-wake-c1

Binary `bins/standin-e9815-f56e0322/qemu-system-aarch64` (sha256 `f56e0322…`), `--like
gate-standin-e9813-wake-c2`, gate file `e9815_standin_gates.txt` (8 gates, positive
control `E9815_CONTROL`), epoch 60000, 583.2 s wall, verdict **reached**.

- Stand-in fire log: "live tail 26 -> n 27, slot at CP PA 0x3f82c60 …, tail advanced to
  27, flag +0x3CE8 published, doorbell line raised" — the computed slot
  `0x03F82000 + f(27) = 0x03F82C60` exactly as predicted.
- Final gate counts: SCAN 2, RXPOST **1**, DISPATCH 720, WAKESLOT **1**, WAKESEND **1**,
  CONTROL 5752, **DAEMON 0, MONITOR 0** (whole window).
- The chain fired in order at epoch 36004: SCAN (`0xbd25ae`) -> RXPOST (`0x55f8be`) ->
  DISPATCH (`0x234768`, case 1) -> WAKESLOT (`0x731f68`) -> WAKESEND (`0x73218c`). Single
  consumption — RXPOST never repeats to epoch 60000, as the event-driven wait predicts.

## Inference [I]

- The E9813 blocker (a fixed-PA slot invisible to the index-driven scan) is RESOLVED: the
  tail-driven producer shape is consumed by the CP receive path. E9809's armed path is
  confirmed end-to-end: the single missing stimulus (a CA command id 1 from the AP side)
  was supplied and the whole armed chain fired through `Display_Info_Msg_Send`.
- The boundary moved from "wake not delivered" (E9813) to "wake delivered through
  `Display_Info_Msg_Send`; the daemon re-dispatch (`0x58FD94`/`0xBFC908`) still needs the
  unnamed vcom peer (E9811) / an owner model decision (E9812: the repeat entry paths are
  unfed in this generation). F31-H28's pass criterion (monitor hits > 1) is NOT met.

> **Correction (E9816, 2026-12-11, in place; record not rewritten):** the second bullet
> above is REFUTED in its daemon half. E9816 re-ran the same stand-in with corrected gates
> (the DAEMON gate at the entry `0x58FD94` cannot count internal-loop wakes — the task
> blocks and loops INSIDE the function — and MONITOR `0xBFC908` is `table[1]`, reached only
> at daemon state 1). Run `gate-standin-e9816-wake-c1` shows the wake WAS delivered to the
> daemon: POST_OK (B6 post succeeded, guard `0x01A17847` cleared — one-shot semantics),
> RCV_RET/RCV_OK/DISPATCH 1 each, and `table[0]` = `0xBFC8E0` dispatched at state 0. The
> daemon re-dispatch needs no vcom peer for its first hop; monitor is a SECOND-wake event
> (state machine: state 0 -> readiness check -> state 1 by default -> `table[1]` next wake).
> The first bullet (the stand-in delivers through `Display_Info_Msg_Send`) and all [O]
> findings stand; see [E9816](9816-a6700-the-standin-wake-was-delivered-to-the-daemon-all-chain-gates-fire-including-the-b6-post-and-the-table0-dispatch-e9815s-daemon-zero-was-a-gate-misplacement.md),
> claim C9426.

## Limits and stand-in lineage

- This run belongs to the **stand-in lineage** (playbook §2c item 4): the message format is
  [O] from the receiver decodes (E9801/E9802/E9809, E9572 receipts); the trigger and timing
  are [A]. A rung saved with `standin-wake-cmd` on must be named as stand-in lineage; no
  claim about firmware behaviour rests on it alone. Fabricating the wake on B6 stays
  rejected (E9791); the stand-in fabricates the AP-side ring producer shape only.
- [U] Whether `Display_Info_Msg_Send`'s send to `0x902804B6` succeeded at the guest level
  was not separately gated (the WAKESEND gate counts the function entry); the daemon's
  silence is consistent with E9811/E9812 but the exact dead link inside the send path is
  not pinpointed.
- The ring wrap edge (tail 61 -> n 62) is refused by the stand-in and untested on hardware;
  the f(0)/f(62+) position collisions are a model gap, not an observed firmware behaviour.

## Repeatability

- `a6700_disasm disasm --cp --space ghidra --addr 0xBD25AE --count 60` / `0x55F55C --count
  40` / `0xBD2426` / `0xBD244C` / `0xBD27A6` on `artifacts/a6700-boot/cp-fw/cpapp-b.bin`.
- `a6700_refs who 0x55F42C` / `0xBD2620` / `0xBD265C` / `0xBD27A6` / `0xBD27BC`.
- `a6700_ram --rung e9772c-e36004` reads of `0x016adE20/0x016adED0` (record tables) and
  the four ring pages (`+0x2000`, `+0x3CE4`).
- Run: `a6700_gate_run --like gate-standin-e9813-wake-c2 --rung e9772c-e36004 --qbin
  …/bins/standin-e9815-f56e0322/qemu-system-aarch64 --gates-cp
  artifacts/a6700-boot/gates/e9815_standin_gates.txt --name standin-e9815-wake-c1`;
  receipts `/home/simon/a6700-runs/gate-standin-e9815-wake-c1/` (+ `.runspec.json`,
  `.gate.json`).
- Notes: `artifacts/a6700-boot/analysis/notes/e9815/notes.md`; E9240 §5.4:
  `docs/evidence/9240-a6700-cp-ap-link.md`.