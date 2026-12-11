# E9791 — the wake plumbing is named, the input record is complete, and the daemon wake is recorded as the modelled boundary of the front-media chain

- Date: 2026-12-11
- Round: E9791 (F31-H23: how the daemon gets woken; contract v2 feasibility)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference, [U] unknown
- Inputs: `cpapp-b.bin` statics (`a6700_refs` who 0x902804B7/0x731466/0x731D52/
  0x1A11E08/0x16B2570/0xBFCADE/0x58C2B0/0xE82270; `a6700_disasm` 0xBFCAC8..
  0xBFCBA6, 0xBFCAA4, 0x2347B0, 0x55CF00; `a6700_binsearch consts`; Ghidra MCP
  read-only v7 on 0x731962, 0x169BBC, 0x16C160, 0x5062D8, 0x558AC4, 0xBCF53A).
  No new run (the E9790 coverage receipts stand).

## 1. [O] The wake plumbing

- Queue `0x902804B7` is the display update-request queue. Its receiver
  `0x731962` (poll, timeout 0; called from display vtable `0x10C77DC` slots
  35/54/64 — `0x731466`, `0x731D52`) sets gates `0x1A17846 = 1` and
  `0x1A17847 = 1`, copies the payload to `*_DAT_016EFC0`, releases.
  **No static sender exists** (binsearch: the only construction site of the qid
  is the receiver itself) — the sender side comes from the IPC/UI layer.
- The UI command resolver at `0x2347CE` (same 0x234xxx family as vcom init)
  builds a 2-D table index from `0xD324CC` with two byte indices from
  `0x16EFDEA/DEB`.
- The `0x8F013A` construction sites checked (0x169BBC, 0x16C160, 0x5062D8,
  0x55CF2A) are all producers or osal internals — the consumer question stays
  with E9776/E9777.

## 2. [O] osal queue internals — injection verdict

`osal_snd_msg 0x558AC4` + registry `FUN_00BCF53A`:

- local qid = `qid & 0xFFFF`; registry: static table `0x11DF7C8 + qid*4` for
  qid <= 0x3F, else a 3-level radix tree at `0x11DF8D0` (bits 14-9 / 8-6 /
  5-3 / 2-0).
- Queue objects are **dynamic heap allocations** (`FUN_0055847C`, 0x20 bytes
  zeroed); list pointers at +8/+0xC, priority byte at node[9], lock object at
  +0x1C, receiver wake via `FUN_00BCF832`.
- **Verdict: message injection from the machine model would require
  replicating the osal heap, radix registry, priority list and locks — deep OS
  emulation, rejected as unfaithful and fragile.** No contract v2 injection.

## 3. [O] Input record completion (array 0x16B2570, stride 8)

The full accessor family `0xBFCAC8..0xBFCB90` (all 10 binsearch construction
sites of the base belong to it):

| byte | role | accessors |
|------|------|-----------|
| +0 | state (hardware-written) | reader `0xBFCAC8`; clear `0xBFCAA4` **gated by +1** (E9788 correct) |
| +1 | clear gate for +0 | read by `0xBFCAA4` |
| +2 | enable | reader `0xBFCB1C`; **setter `0xBFCADE` / clear `0xBFCAFC`, both gated by +3** |
| +3 | operating gate | read by the enable and +4 setters |
| +4 | flag word | **set `0xBFCB34` / clear `0xBFCB52`, gated by +3**; active search `0xBFCB6C` |

The enable setter has 8+ callers in the board handler family
(0xBF2C8C, 0xBF377C, 0xBF3B52, 0xBF3E82, 0xBF4DCC, 0xBF5A06, 0xBF5AF4 ...).
The **+0 state writer remains [U]** (no constant writers in the family; the
earlier E9788 conclusion holds, now sharply scoped to the single byte).

## 4. [O] Dispatch is monitor-only — confirmed

- Pair table `0xE82270` is referenced only through the blob pointer
  `0x11C6BE0` (blob `0x11C6BD0` + 0x10).
- `Board_Input_Scan 0x58C2B0` has the single caller `Board_Monitor_Task`
  (0xBFC944); routes A/B single-caller (E9790). There is no second dispatch
  path into the pair table.

## 5. Verdict: the wake is the modelled boundary (no value forced)

The daemon state machine advances only on messages arriving on `0x902804B6`.
On real hardware, UI operations (AP-issued display commands) generate those
wakes; the co-sim AP UI stack is idle at the `/ #` prompt (the L3 producers —
"DefRootView awaits external av-cam.bin/sub-micro ObjPower producers" — are
not connected), so the CP display service never receives an operation and the
daemon blocks unboundedly. Contract v2 options, in order:

1. a real hardware wake trigger (the input writer [U] / an input ISR — not
   named yet);
2. AP-side UI activity (L3 frontier; real firmware behaviour, allowed);
3. OS-level message injection (rejected in section 2).

Until one lands, the chain stays anchored at the wake boundary. Every
hardware-side byte is armed by the E9789 contract (slot 6 pending/guard/state,
media fields); the missing ingredient is the firmware-internal stimulus, not
a hardware write.

## 6. Repeatability

- Statics only; the E9790 coverage receipts (run `e9789-c1`) stand.
- Tools: `a6700_refs who`, `a6700_disasm disasm --cp`, `a6700_binsearch consts`,
  Ghidra MCP read-only v7.
## 7. Correction (E9801, in place): the resolver index bytes

Section 1 recorded the two resolver index bytes as `0x16EFDEA/DEB`. The E9801
typed decode (`movw r1,#0xfdcc` + `movt r1,#0x16e` -> base `0x016EFDCC`, then
`ldrb [r1,#0xe]` / `ldrb [r1,#0xf]`) gives **`0x16EFDDE` and `0x16EFDFB`**.
The corrected reading is used from E9801 onward; the rest of this record
stands. See E9801 section 3.
