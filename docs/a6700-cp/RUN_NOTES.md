# ILCE-6700 run notes

Run notes are the light record tier for runs that only narrow an open question (architecture
review P2). A run that changes the map (a new or changed claim, a frontier state, a contract or
an opt-in) still needs a full evidence record under [`docs/evidence/`](../evidence/).

Rules (see also [CLAIM_DISCIPLINE.md](../map/CLAIM_DISCIPLINE.md#run-notes)):

- A run note **cannot back a claim**. It has no `E` number, lives outside `docs/evidence/`, and
  `knowledge_map` does not resolve it, so no map claim, frontier item or coverage row can cite
  it. When a run note turns out to matter, write a full record that cites the note's receipt.
- Cite a note by its `RN-...` id from a hypothesis row's prose, NEXT_SESSION or a full record;
  no tool validates this file (`frontier_check` reads only `frontier/*.toml`, `knowledge_map`
  only the map sources), so keep it to this template.
- One entry per run, newest at the top, never edited after the fact except to add a
  `Superseded by:` line.
- The receipts (gate log, `summary.json`, rung manifest) already hold the identities; the note
  names them, it does not copy them.

Template (one paragraph, five fields):

```markdown
### RN-YYYY-MM-DD-<run id>
Question: <the open question and the frontier row, e.g. F29-H3>. Gate file: `<path>`
(sha256 `<first 16 hex>`), rung `<rung>`, binary `<binary id>`. Verdict: <hit / zero hits
[O-neg] in <window> / stopped at ...>; positive control: <fired / not run>. Receipt:
`<artifacts/... path>`. Next: <one sentence, or "none">.
```

## Notes

### RN-2026-12-10-e9771-probe-34k2
Question: which AP code owns queue `0x80C2019F` and answers the CP time stamp (F31-H16). Gate file:
`artifacts/a6700-boot/gates/e9771_apk_gates.txt` (sha256 `26067635f8d9e292`), rung `e9768k-e34002`, binary
`mtgref-d9570cc1`. Fenced probe (state byte forced to 2, `notes/e9771/probe/probe-e9771-st2.pokes`): a lead only,
never evidence. Verdict: the kernel gates name `x30 = 0xffffffc0011b65e0` (`av-cam.bin` offset `0x1b65e0`) as the
sender to `0x928C0786` and the liro wrapper `0xffffff8000beac58` as the receiver on `0x80C2019F`; positive control:
fired. Receipt: `~/a6700-runs/e9771-probe-34k2.gate.json`. Next: none (the static decode is in E9771).

### RN-2026-12-10-e9771-probe-34k
Question: does the AP answer through libosal_uipc user space (F31-H16). Gate file:
`artifacts/a6700-boot/gates/e9771_ap_gates.txt` (sha256 `e5953881de3e40c8`), rung `e9768k-e34002`, binary
`mtgref-d9570cc1`. Fenced probe (same poke file), lead only. Verdict: zero hits [O-neg] of any user-space send,
source set or register call with either queue id in 34002..34400 while the AP request to `0x928C0786` appears in
the link log; positive control: fired. Receipt: `~/a6700-runs/e9771-probe-34k.gate.json`. Next: gate the kernel side.

### RN-2026-12-10-e9773-f1
Question: does the CA-notify path (queue `0x928708A9` handler `0x3FD4C8`, flag `0x1A64467`, gate `0x4001B4`,
sub-state store `0x3FEA96`, pin handlers `0xBF3C4A`/`0xBF3B9A`) run in the ms-lg lineage (F31-H18). Gate file:
`artifacts/a6700-boot/gates/e9773_cp_gates.txt` (sha256 `69fbf55404be56e8`), rung `e9772c-e34002`, binary
`lensdet-1521a1ee`. Verdict: zero hits [O-neg] of all 11 gates in 34002..34800 (9.2 s, control `ctl_cp_sys_ev_notify`
141 hits — fired); the LIF machine is fully parked by 34002 and the decisive window is earlier (e9772-c1 lastw:
state/sub-state parked ~22007, retry cap exhausted ~22116). Positive control: fired. Receipt:
`~/a6700-runs/e9773-f1.gate.json`. Next: bounded cold run e9773-c1 over the 21900..22500 window.

### RN-2026-12-10-e9773-c1
Question: how the LIF detach retries ran and who drives the LIF state machine (F31-H18). Gate file:
`artifacts/a6700-boot/gates/e9773_cold_gates.txt` (sha256 per run spec), cold (reason: the decisive
window precedes all pinned rungs; e9773-f1 showed the park), binary `lensdet-1521a1ee`, CP Backup
`ms-lg`, epochs 1..22500, `--trace cp`. Verdict: hit — detach at 22038 (event 1), then **event 2 ×101**
(r14 `0x50408F`, the SYS_EVENT dispatcher `FUN_00504018`, a third caller Ghidra missed) drove `0x3FE3C0`
102 times; 100 retries to the cap by 22138, timeout, no re-post; notify path (`0x928708A9` handler,
`0xBF3C4A`/`0xBF3B9A`) zero hits in the whole run; mailbox `0x11E1300` never written. Positive control:
fired (3987). Receipt: `~/a6700-runs/e9773-c1.gate.json`. Next: name the SYS_EVENT producer of code 2
for the LIF handler (gate the post path `0x1E396C` with registers).

### RN-2026-12-10-e9773-h19
Question: the dispatcher queue and the message form behind the LIF SYS_EVENT codes (F31-H19). Gate file:
`artifacts/a6700-boot/gates/e9773_h19_gates.txt`, cold (same reason as c1), binary `lensdet-1521a1ee`,
CP Backup `ms-lg`, epochs 1..22500. Verdict: reached (237.7 s; SM_ENTRY 618 = deterministic vs c1).
`0x1E396C` is the VDF notify ISR, not the LIF post path (frontier discriminator corrected). RECV r0 =
small queue ids 0x29/0x2a per dispatcher instance; DISPATCH hit 1: handler `0xa7acb3`, task block
`0x194febc` (LIF data region), untagged form (word0 = handler), dispatcher stack `0x2bd9fb0`. A
lastw value scan (helper `notes/e9773/scripts/h19_value_scan.py`) found 101 stores of `0x3fd7bd` by
`0x503f32` (post helper `FUN_00503F14`) exactly in the retry window, and the boot-time descriptor
table writes at `0x2c49e84/ec0`. Receipt: `~/a6700-runs/e9773-h19.gate.json`.

### RN-2026-12-10-e9773-h19b
Question: the call site that posts the code-2 retries (F31-H19). Gate file:
`artifacts/a6700-boot/gates/e9773_h19b_gates.txt` (gate 0x503f14 regs=r0,r1,r2,r3,r14 max=400000),
cold (same reason), binary `lensdet-1521a1ee`, CP Backup `ms-lg`, epochs 1..22500. Verdict: reached
(249.3 s). 20697 helper calls logged; **106 posts to the LIF task block `0x194febc`, all from the
LIF module** (r14 `0xa7ac79` x104 into `FUN_00A7AC44` = LIF post-sys-event, r14 `0xa7ab99` x2):
init posts codes 8/9/10 from `LIF_Init 0x400CC0` and the stubs `0xA7AF22/2A`; the 101 code-2 retries
re-post from the worker stack `0x1b06efc` via `FUN_003F9F48 -> FUN_003FC20C -> FUN_003FD404 ->
FUN_00A7AC44(2, 0xff)`. After the retry cap the chain stops: the park is firmware behaviour awaiting
an external re-drive. Receipt: `~/a6700-runs/e9773-h19b.gate.json`. F31-H19 decided.

### RN-2026-12-10-e9771-probe-ap
Question: AP coverage difference with the state byte forced (F31-H16). Gate file:
`artifacts/a6700-boot/gates/e9771_ap_gates.txt` (sha256 `e5953881de3e40c8`), rung `e9770r-e35000`, binary
`mtgref-d9570cc1`. Fenced probe, lead only. Verdict: no op 4 came back; the AP pulled one time stamp, then stopped
acknowledging both link channels and wrote `uipc_stat_kernel.txt` at guest time 35.04 s. [I] A side effect of the forcing, not firmware
behaviour: with the byte forced, `+0x008` bit 8 stays set and the INTID 69 level model storms once task 2
re-enables the interrupt (see the INTID 69 open point in E9771 section 7); positive control: fired. Receipt: `~/a6700-runs/e9771-probe-ap.gate.json`. Next: none.

(none yet)
