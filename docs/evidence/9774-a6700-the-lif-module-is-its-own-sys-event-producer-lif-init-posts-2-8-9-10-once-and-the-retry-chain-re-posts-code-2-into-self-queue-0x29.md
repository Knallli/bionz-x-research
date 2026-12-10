# E9774 — The producer of the LIF SYS_EVENT codes is the LIF module itself: `LIF_Init 0x400CC0` and the stubs `0xA7AF22/2A` post codes 2/8/9/10 once, the retry chain `0x3F9F48 -> 0x3FC20C -> 0x3FD404 -> FUN_00A7AC44(2, 0xff)` re-posts code 2 through the post helper `FUN_00503F14` into the self queue id 0x29, and after the retry cap the chain stops — the park is firmware behaviour awaiting an external re-drive; next stop: the pin/CA-state producer behind queue `0x928708A9`

- **Frontier ids:** F31 (row F31-H19 decided; new row F31-H20, the current stop). Continues E9773.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9773/notes.md` §14/§14a (scripts
  `h19_sends_window.py`, `h19_value_scan.py`, `h19_stack_owners.py`, `e9773_h19_run.sh`,
  `e9773_h19b_run.sh`).
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin` (Ghidra VA = file
  offset + 0x108000, Thumb), offline queries of the `e9773-h19`/`e9773-h19b` traces
  (`a6700_trace sends/who-wrote/callers`, lastw value scan), and two bounded QEMU co-sim cold runs
  without gdbstub. No camera, USB, SD or `/dev/mem` access.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown.

## 1. Runs and identities

| Run | Binary | Inputs and options | Epochs | Rungs |
|---|---|---|---|---|
| `e9773-h19` (bounded cold, gates `e9773_h19_gates.txt`, `--watch cp:0x194FD10+0x10:w`) | `bins/lensdet-1521a1ee` (preset `e9772-head`) | CP Backup `ms-lg` (sha256 `942a3723...`), machine opts `cp-vph-pnl-frame=on`, `cp-camv-sync=on`, `cp-mtg-ref-tick=on` (default on) | 1..22500, reached, 237.7 s | none (cold; the retry window precedes all pinned rungs) |
| `e9773-h19b` (bounded cold, gates `e9773_h19b_gates.txt`) | same binary and inputs | same | 1..22500, reached, 249.3 s | none (same reason) |

Cold-reason strings are recorded in the run specs (`~/a6700-runs/e9773-h19.runspec.json`,
`e9773-h19b.runspec.json`). Positive control `ctl_cp_sys_ev_notify` (`0x1E396C`) fired in both runs
(3987). Determinism: `E9773_SM_ENTRY` hit 618 in `e9773-c1`, `e9773-h19` and `e9773-h19b` alike.

## 2. The dispatcher message form and the queue ([O], run h19 + static)

- `FUN_00504018` (SYS_EVENT dispatcher task, named in E9773): blocking recv
  `FUN_005E15D0([r4+0x18], sp+4, -1)`; `ldrd r3,r6,[sp,#4]` reads message words 0/1; if bit0 of
  word1 is set the handler is `table[word0]` with `table = *(u32*)(buf + word1>>1)`, else **word0 is
  the handler itself**; `blx r3` at `0x50408C`. Log strings `SYS_EVENT_START` (0x504090) and
  `Task tid:%d, func:%08x, arg:%x, %x` (0x5040A2) sit inside the function.
- Gate `0x504046` (the recv `bl`) with `regs=r0`: the queue is a **small id, not a pointer** —
  0x29/0x2a per dispatcher instance [O]. Gate `0x50408C` hit 1: handler `0xa7acb3` (wrapper near
  `FUN_00A7A990`), task block `r4=0x194febc` (the LIF data region, adjacent to the state words
  `0x194FD10..4B`), `r6=0` (untagged form), `r1=0x8`, `r2=0xff` (message words 5/6), recv buffer
  `0x2bd9fb4` = the dispatcher task stack [O].
- No literal or `movw`/`movt` construction of `0x3FD7BC/BD`, of the dispatcher entry, or of the
  handler wrappers exists anywhere in the file (raw 4-byte scans plus movw/movt pair scans over the
  whole image: zero hits) — the handler pointers travel in runtime-built messages [O-neg, scope:
  `cpapp-b.bin` code+data as loaded].
- Correction to the H19 discriminator: `0x1E396C` is `VDF_SysEventNotifyIsr` (annotated; the control
  gate), VFC channel id space 0..9 — it is not the LIF post path.

## 3. The producer post path ([O], run h19 lastw value scan + run h19b gates)

- A lastw value scan for the handler words (helper `h19_value_scan.py`; the repo `who-wrote`
  filters by address only) found, among others: `0x1b06ec0 <- 0x3fd7bd`, PC `0x503f32`,
  **count 101, ic 1172851175..1179533721** — exactly the retry window of `e9773-c1`/`h19`; and the
  boot-time descriptor writes `0x2c49e84/ec0/eb8 <- 0x3fd7bd/0xa7acb3` by the `0x6129xx` init
  burst (ic ~163.8e6) [O].
- `0x503f32` is the `stm.w ip,{r0,r3,r4,r5,r6}` inside the post helper `FUN_00503F14`: it copies
  five message words from the caller's buffer and sends them via `[task+0x18]` with `blx 0x5e07bc`
  (queue id send) [O, static].
- Gate `0x503f14` with `regs=r0,r1,r2,r3,r14` (h19b, 20697 calls logged — under the max, complete):
  **106 posts to the LIF task block `0x194febc`, all from the LIF module** — 104x with
  `r14=0xa7ac79` (return into `FUN_00A7AC44`) and 2x with `r14=0xa7ab99` [O].

## 4. The LIF-side producer functions ([O], static)

- `FUN_00A7AC44(code, arg)` = LIF "post sys-event": builds the message
  `{0xa7acb3 (wrapper), 0, 0x3fd7bd (StateMachine|1), code, arg}` and calls
  `FUN_00503F14(&DAT_0194febc, msg, code, arg)` [O].
- One-shot init posts: `FUN_00400CC0` = `LIF_Init` (string `LIF_Init`) calls the stub `0xA7967E`
  (`bl` at `0x400CD8`; posts `(2, 0xff)` via `b.w 0xA7AC44`) and ends with
  `FUN_00A7AC44(6|8, 0xff)`; the code-9/10 stubs are `0xA7AF22`/`0xA7AF2A`
  (`movs r0,#9|#0xa; movs r1,#0xff; b.w 0xa7ac44`) [O]. These explain the single event-2/8/9/10
  dispatches seen in E9773 before the retry storm.
- Retry re-post chain: `FUN_003F9F48` (already known as a direct `LIF::StateMachine` caller,
  E9772/E9773) -> `FUN_003FC20C` -> `FUN_003FD404` ("LIF: [BL] MOUNT ERR CHECK RECEIVE" /
  iris-reset family; five siblings at `0x3FCF84..0x3FD404`) -> `FUN_00A7AC44(2, param)` ->
  queue 0x29 -> dispatcher -> `LIF::StateMachine(2, 0xff)` [O, static; the run shows the 101 posts
  on the worker stack `0x1b06efc`, a third stack distinct from the dispatcher's `0x2bd9fb0` and the
  init task's `0x2c49exx`].
- The trampolines `0xA7AEE2..0xA7AF20` (`ldr r0,[0x194FF20..28]; bx r0`) are the framework's
  pointer-entry stubs reading the LIF data region [I].
- LIF init also registers the notify queue: `bl 0x558884(0x928708A9, 0x194FD74)` and a tail call
  `b.w 0x5586A4(0x90924551, 0x194FD78, 0xA78AD3, 0)`; `FUN_005586A4` = `osal_reg_msg_queue_cb`
  (descriptor `[5]=handler`, `[6]=arg`, error strings `osal_reg_msg_queue_cb`,
  `check_double_register_cb`) [O].

## 5. Why the machine parks after the TIME OUT ([I])

The retry chain is self-sustaining inside the LIF module: each dispatched event-2 runs the sub-state
machine, and the mount-error-check family re-posts event 2. When the retry counter (`0x194FDA4`)
reaches its cap (0x64) in the sub-state machine, the sub-state stays 0xB and the re-post chain is
not reached again — after the `TIME OUT` log nothing posts, so the park in state 0x13/sub 0xB is
firmware behaviour awaiting an external re-drive: event 1 via the lens GPIO path (`FUN_00A7A990`,
guarded by `0x10D6AE4 == 1`), or the CA-notify flag (`0x1A64467`) from queue `0x928708A9` whose
only CP sender `FUN_00BF3C4A` (static handler table `0xE82450`, pin/CA-state monitor) never runs in
the co-sim lineage (E9773 §4-5). In co-sim the lens is modelled empty and stable
(`cp-lens-detect-open`), so neither re-drive exists — the stop is a modelled-environment property,
not a machine bug.

## 6. Conclusions and next boundary

- F31-H19 **decided**: the producer of the LIF SYS_EVENT codes is the LIF module itself
  (`LIF_Init` + stubs for the one-shots; `0x3F9F48 -> 0x3FC20C -> 0x3FD404` for the code-2
  retries), transported by `FUN_00A7AC44` -> `FUN_00503F14` -> queue id 0x29 -> dispatcher
  `FUN_00504018`. No AP-side or external producer is involved in the co-sim window.
- Remaining unknowns: the producer of the pin/CA-state message on queue `0x928708A9` (what feeds
  `FUN_00BF3C4A`'s 12-byte pin-state block) and the real-hardware re-drive after a TIME OUT
  (lens mount/unmount action). Neither blocks the co-sim boundary that is documented next.
- Next boundary (row F31-H20): with the lens modelled empty, decide whether the empty-mount LIF is
  supposed to reach the "idle" report that module 3 (command 0x23) waits for without the CA-notify
  flag — i.e. the semantics of `0x194FD49/4A/4B` and the pin-state monitor `0xBF3*` family — then
  model the missing device/board event or correct the lens model, one contract at a time.
- Repeatability: `bash artifacts/a6700-boot/analysis/notes/e9773/scripts/e9773_h19_run.sh` and
  `e9773_h19b_run.sh` from the repository root under WSL reproduce both runs; gate files
  `e9773_h19_gates.txt`, `e9773_h19b_gates.txt` and the scripts live under `artifacts/` (git-ignored,
  carried by Syncthing). Receipts:
  `~/a6700-runs/e9773-h19.gate.json`, `~/a6700-runs/e9773-h19b.gate.json`.