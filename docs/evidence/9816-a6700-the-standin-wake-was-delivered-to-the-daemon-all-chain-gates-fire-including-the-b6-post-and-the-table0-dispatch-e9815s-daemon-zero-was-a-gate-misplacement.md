# E9816 — the stand-in wake WAS delivered to the daemon: all chain gates fire including the B6 post and the table[0] dispatch; E9815's "daemon zero" was a gate misplacement (entry gate + state-dependent monitor), and the daemon state machine makes monitor a second-wake event

Date: 2026-12-11. Round E9816, continuing the stand-in line of E9813/E9814/E9815. Tools:
`a6700_disasm` (typed decode per F-214), `a6700_refs who`, and one log-only gated co-sim run
`gate-standin-e9816-wake-c1` from rung `e9772c-e36004` (same binary, options, and stand-in as
E9815; only the gates changed). No camera, no host `/dev/mem`.

## Question

E9815 delivered the wake chain to `Display_Info_Msg_Send` (WAKESEND 1) but reported
DAEMON 0 / MONITOR 0 and concluded the daemon re-dispatch "still needs the unnamed vcom
peer / owner decision". E9815's own [U] flagged that the WAKESEND gate counts the function
ENTRY, not the actual B6 post. Where did the wake go — was it delivered to the daemon, and
are the DAEMON/MONITOR gates capable of seeing a delivery at all?

## Findings [O] — static (cpapp-b.bin, Ghidra VA space)

1. **`Display_Info_Msg_Send 0x73218C` decoded in full.** Guard: `LE8[0x01A17847] != 1` ->
   return (no-op). Queue `0x902804B6`. Alloc `0x559190(B6, &buf, 0x100, 0)` returns
   **0 = success** (pinned by the emitter `0x72FD3E`, which allocs from the osal pool key
   `0x8F00013A` and continues on the zero path). **Path B (alloc success) is the normal
   path:** copy 0x100 bytes from the template `[[0x016EF8D0]]`, then `osal_snd_msg(B6, buf)`
   (`0x558AC4` at `0x73220C`) — the real B6 post. snd==0 (success) -> `strb #0` to
   `0x01A17847`: **one-shot wake semantics — the guard is cleared after every successful
   post.** snd!=0 -> header {0x1F,2,...} diagnostic via `0x72FCC8` + msg free. **Path A
   (alloc failure) is diagnostic only:** header {0x1E,2,...,LE32(err)} via `0x72FCC8`;
   NO B6 post. `0x72FCC8(0x10, buf)` = table-driven framed-record emitter (table base
   `0x00D3F4C0`, entry 12*type; type 0x10 -> `0x00D3F580`, len 8, channel 0) ->
   `0x72FD3E(0x15, channel, framed, len)` — the diagnostics ride the osal pool, not B6.
2. **`Board_Daemon_Task 0x58FD94` loop structure.** Entry guard `[0x019D7244] > 2` -> exit
   (`0x590022`: log + `blx 0x5E33C0` + return — the task EXITS). Loop head: blocking
   `osal_rcv_msg_tmo(0x902804B6, &msg, timeout = -1)`. rcv==0 -> mode word
   `[0x01ACDD9C] & 3` picks the copy dest (1 -> `0x016B29D0`, 3 -> `0x016B28D0`), copy
   0x100, free, `LE8[0x01A69810] != 0` forces state 2 else keep, **dispatch
   `blx r0` at `0x58FEA6` with `r0 = [0x00E82790 + state*4]`** (table {`0xBFC8E0`,
   `0xBFC908` Board_Monitor_Task, `0xBFC996`}), handler return -> new state; rcv!=0 ->
   `0x590018`: state<3 re-block, else exit. **The loop is internal: the entry gate `0x58FD94`
   counts SPAWN entries only and can never count a re-wake.**
3. **Guard-byte census closes E9809's [U].** The B7 receiver `0x731962` polls queue
   `0x902804B7` with **timeout 0** and on success stores **[0x01A17846]=1 AND
   [0x01A17847]=1**, copies 0x100 bytes to `[[0x016EF8C0]]`, frees. Boot sequence:
   `set_vcom_ptr` (0x234540..0x234578) sets 46=0/47=1 -> boot `Display_Info_Msg_Send`
   succeeds -> 47 cleared -> a successful B7 poll re-arms 46=47=1. The rung state 46=1/47=1
   (E9809) is consistent WITHOUT "the boot post failed": the receiver re-arms the guard.
4. **Daemon state machine (`table[0]` readiness check).** `0xBFC8E0` (pointer-word reference
   only): `bl 0xBFBE50` — zero -> `bl 0xBFBE2E` (the `0x01A11DF4` key-state RAM family,
   E9807) + r4=1; non-zero -> r4=0; then `bl 0xBFC416(0x011C6BD8, 0, 0)`; **returns r4 =
   next state**. `0xBFBE50` reads the SAME mode word `[0x01ACDD9C] & 3`: mode 1 -> 0;
   mode 0/3 -> `0xBFBE82: movs r0,#0; bx lr` (0); mode 2 -> `0xBFC0A4(0) | 0xBFC1B0(0)`
   busy check. **State -> 1 is the DEFAULT (any mode except mode==2-with-busy): the NEXT
   wake dispatches `table[1]` = Board_Monitor_Task.** Monitor cannot be hit by the first
   wake; F31-H28's criterion "monitor hits > 1" mis-states the state machine and is
   unreachable with a single one-shot fire.

## Findings [O] — run gate-standin-e9816-wake-c1

Binary `bins/standin-e9815-f56e0322/qemu-system-aarch64` (unchanged machine), `--like
gate-standin-e9813-wake-c2`, rung `e9772c-e36004`, `standin-wake-cmd=16000`, 18 log-only
gates (`artifacts/a6700-boot/gates/e9816_wake_gates.txt`). Verdict **reached** (epoch
60000), total icount 7,547,091,446, CONTROL 5752 (36018..59993) — IDENTICAL to E9815's
5752: same binary/rung/options reproduce deterministically.

- Stand-in fire log: "live tail 26 -> n 27, slot at CP PA 0x3f82c60 ... doorbell line
  raised; expected guest path: scan f(27) -> receive thread -> dispatcher case 1 -> wake
  slot 0x731F68 -> B6 -> daemon 0x58FD94" — every hop gate-confirmed.
- Counts (all chain hits at epoch 36004): RXPOST 1, WAKE_SLOT 1, WAKE_ENTRY 1,
  GUARD_PASS 1, ALLOC_OK 1, POST_TRY 1, **POST_OK 1** (snd==0: B6 post succeeded, guard
  cleared), **RCV_RET 1, RCV_OK 1, DISPATCH 1, DISP_T0 1** (`table[0]` = `0xBFC8E0`, state
  was 0). ALLOC_FAIL 0, POST_FAIL 0 (no failure path ran). DAEMON_ENTRY 0, DAEMON_EXIT 0,
  MONITOR 0, DISP_T2 0 in the window.

## Inference [I]

1. **E9815's "the daemon re-dispatch still needs the unnamed vcom peer / owner decision" is
   REFUTED.** The daemon woke on the stand-in's B6 post and re-dispatched. E9815's
   DAEMON/MONITOR gates were misplaced (entry gate vs internal loop; state-dependent
   `table[1]` at state 0). The first daemon re-dispatch hop is delivered end-to-end via the
   AP command path (CA id 1) + the ring protocol + the stand-in.
2. The one-shot guard semantics are confirmed at runtime: after POST_OK cleared
   `[0x01A17847]`, no second `Display_Info_Msg_Send` call ran in the window. Re-arm requires
   a successful B7 poll — the display-interface vcom frame cadence on real hardware
   (E9808/E9810: the vcom peer stays the REPEAT source; that part is unchanged).
3. The F31 chain's original goal (key-state refresh behind front-key service `0x90280132`,
   E9807) now has a named, gate-confirmed path: wake -> B6 -> daemon -> `table[0]` ->
   state 1 -> next wake -> Board_Monitor_Task -> per-key handlers -> key-event RAM table
   `0x016B2150`. The second hop is armed statically but not yet observed at runtime.

## Limits and stand-in lineage

- This run belongs to the **stand-in lineage** (playbook §2c item 4): message format [O]
  from the receiver decodes (E9801/E9802/E9809, E9572 receipts); trigger/timing [A]. A rung
  saved with `standin-wake-cmd` on must be named as stand-in lineage. Fabricating the wake
  on B6 stays rejected (E9791); the stand-in fabricates the AP-side ring producer shape only.
- [U] The daemon state AFTER the first dispatch (was the readiness check's return 1?) was
  not observed — no second wake ran in the window, and the state word `0x019D7244` was not
  read back. The B7 poll cadence in the window was not gated (`0x731962` absent from the
  gate file). What `0xBF68AE`/`0xBFAE6C` on `0x01A11DF4` do to the key-state RAM is not
  decoded.
- The mode word value at dispatch (`[0x01ACDD9C] & 3`) was not gated; state 0 at dispatch
  is inferred from `table[0]` firing.

## Repeatability

- `a6700_disasm disasm --cp --space ghidra --addr 0x73218C --count 90` / `0x58FD94
  --count 110` / `0x58FEC8 --count 120` / `0x72FCC8 --count 40` / `0x72FD3E --count 30` /
  `0xBFC8E0 --count 20` / `0xBFBE50 --count 12` / `0xBFBE2E --count 10` / `0x731962
  --count 36` on `artifacts/a6700-boot/cp-fw/cpapp-b.bin`.
- `a6700_refs who 0x00BFC8E0` (pointer-word reference only).
- Run: `a6700_gate_run --like gate-standin-e9813-wake-c2 --rung e9772c-e36004 --qbin
  …/bins/standin-e9815-f56e0322/qemu-system-aarch64 --gates-cp
  artifacts/a6700-boot/gates/e9816_wake_gates.txt --name standin-e9816-wake-c1` with
  `A6700_REBIND_QEMU=1521a1ee…`; receipts `/home/simon/a6700-runs/gate-standin-e9816-wake-c1/`
  (+ `.runspec.json`, `.gate.json`).
- Notes: `artifacts/a6700-boot/analysis/notes/e9816/notes.md`; E9240 §5.4:
  `docs/evidence/9240-a6700-cp-ap-link.md`; E9807 daemon/monitor chain:
  `docs/evidence/9807-a6700-f31-h26-…md`.