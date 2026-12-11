# E9801 — the CP-side dispatch from the AP command queue to the display service is fully wired; the wake delivery to 0x902804B7 stays the single open link; E9791's index bytes corrected

- Date: 2026-12-11
- Round: E9801 (F31-H24 discriminator: name the CP-side dispatch behind the display entries)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H24 (progressed, open)
- Labels: [O] observed, [I] inference, [U] unknown
- Inputs: `a6700_disasm disasm/xrefs` on cpapp-b.bin (`0x2341EC`, `0x234768`,
  the `0x2347CE` resolver region, `0x731962`, `0x2343E8`); `a6700_binsearch
  consts 0x16EFDCC --cp`; `a6700_refs who` on the index bytes (outside the
  flat image - RAM globals); ledger names from E9777/E9790/E9791. Ad-hoc
  helpers: none. No new run.

## 1. [O] The consumer, the dispatcher and the resolver table are one wired chain

- `0x2341EC` (ledger `Board_Command_Loop`, E9777) builds the qid
  `0x901502C7` (`movw sb,#0x2c7; movt sb,#0x9015` at `0x2341FA/0x234210`),
  loops on the osal queue functions (`0x559334` blocking recv, timeout -1, at
  `0x234250`; `0x55928C` per message at `0x23422A`), copies six words of each
  received message into the work buffer and calls the dispatcher at
  `0x23423C`.
- Dispatcher `0x234768`: `ldm.w r0,{r2..r6}` copies five words from the
  message into the global buffer **`0x01258C00`** (`movw sb,#0x8c00; movt
  sb,#0x125`), guards via `0x73098E`/`0x73001C`, then `tbb`-switches on byte
  `[0x1258C00]` (50 cases, 0..0x31); values `>0x31` fall to the `0xF8` exit
  comparison at `0x234812`.
- One case body is the resolver at `0x2347CE`: builds `r3 = 0x00D324CC`
  (`movw r3,#0x24cc; movt r3,#0xd3`) and `r1 = 0x016EFDCC` (`movw
  r1,#0xfdcc; movt r1,#0x16e`), reads the two index bytes **`[0x16EFDDE]`
  and `[0x16EFDFB]`** (correction of E9791, section 3), then
  `r2 = word[0xD324CC + idx1*4]`; `r1 = r2 + idx2*20`; `handler = word[r1 +
  cmdidx*4]`; `blx handler` - a multi-level command-handler table.
- The handler-table region `0xD3247C..0xD32518` is a `(count, handler
  pointers...)` descriptor list carrying the display entries: interface entry
  `0x730BBB` at `0xD324B4` (slot 1 of table `0xD324B0`, E9790) and the display
  vtable pointers `0x10C77DC / 0x10C77F0 / 0x10C7804 / 0x10C7854 / 0x10C7890`
  at `0xD324CC..0xD324DC` - `0xD324CC` is the resolver's level-1 base.
- [I] The chain AP CA command (0x46/0x49 family, senders `0x72FAB8`/`0x72FBDC`)
  -> queue `0x901502C7` -> `Board_Command_Loop 0x2341EC` -> dispatcher
  `0x234768` -> resolver `0x2347CE` -> display vtable operation -> wake path
  is structurally complete on the CP side: this is the router F31-H24 asked
  for.

## 2. [O] 0x731962 gate-setting is conditional on a real queue delivery

Decoded this round (ledger `Display_Update_Req_Poll`): builds `0x902804B7`
(`movw r4,#0x4b7; movt r4,#0x9028`), polls via `0x559334(qid, out, 0)`
(timeout 0); on failure (`r0 != 0`) reports status `0x148` via `0x72FCC8` and
returns; only on success does it set `[0x1A17846] = 1` and `[0x1A17847] = 1`
(`strb` pair at `0x731998/0x7319A2`), memcpy the received payload word through
`blx 0x612240` into the `0x16EFCxx` buffer, and release via `0x55928C`.
**The wake gates are set only when a message actually arrives on
`0x902804B7`** - an empty poll takes the error path. The delivery of that
message remains the single open link of the row.

## 3. Correction to E9791 (in place): the resolver index bytes

E9791 section 1 recorded the two index bytes as `0x16EFDEA/DEB`. The typed
decode this round gives **`0x16EFDDE` and `0x16EFDFB`** (base `0x016EFDCC`,
offsets `+0xe`/`+0xf`). The E9791 record is corrected in place with a section
7; the rest of E9791 stands. The base `0x16EFDCC` has 27 movz/movk
construction sites in cpapp-b.bin (a wide display-state region); the exact
writers of the two index bytes are not identified this round ([U],
non-gating for the wiring).

## 4. Verdict and next boundary

- [O] The CP-side dispatch is named end to end (section 1) and the gate
  condition is exact (section 2).
- [I] Ranked delivery mechanisms for `0x902804B7`: (1) the CP osal/UIPC
  transport posts received AP link frames to the local queue keyed by the
  frame destination (run-time-built qid - consistent with E9800's negative
  sweep of every AP image and with the absence of any CP sender constant);
  (2) a CP-internal service posts via a runtime-computed qid; (3) the
  sub-micro. The E9800 verdict stands: no scanned AP image builds the qid.
- Next boundary: decode the CP uipc/link receive dispatch (how a received
  frame selects its target queue - the osal_qid hook `[0x19CA468]` noted in
  the `osal_snd_msg` ledger entry is the CP-side lead) and the AP-side
  display command family whose frames carry destination key `0x04B7`
  (module `0x028`); then either the wake delivery is modelled as real
  transport behaviour (no value forced) or the boundary is recorded.

## 5. Repeatability

- Statics only; every address read this round via `a6700_disasm`/
  `a6700_binsearch`/`a6700_refs` (project tools). No ad-hoc helper needed.