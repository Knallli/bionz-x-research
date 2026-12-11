# E9809 - ILCE-6700 AP+CP co-sim (static + one gated run): the display wake path is armed end to end - one CA command id 1 on 0x901502C7 (dispatcher cases 0..4, rung index state 4/2) calls the wake slot 0x731F68; the run shows 240 dispatcher hits in window 36004..44000 and zero byte0=1 messages, so the single missing stimulus is the AP-side CA id 1

Date: 2026-12-12. Round E9809. Owner standing authorization 2026-12-12 (recorded in
NEXT_SESSION "Owner rules"): simulator-side actions pre-authorized; real camera excluded.
One static pass + one gated run (playbook budget). No camera, no USB, no SD, no host
`/dev/mem`. Ghidra MCP read-only (port 8091). Machine code untouched.

## 1. Inputs and identities

- Image: `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra VA = file offset + `0x108000`).
- Rung: `e9772c-e36004` (store `\\wsl.localhost\Debian\home\simon\a6700-xfs\store`, cosim).
- Run: `gate-e9809-dispatch-c1` (preset `e9772-head`, warm fork, gates
  `artifacts/a6700-boot/gates/e9809_dispatch_gates.txt`, log-only, epoch 44000; verdict reached,
  exit 0, 0/10 checks failed; receipts `/home/simon/a6700-runs/gate-e9809-dispatch-c1`).
- Tools: `knowledge_map query`, `a6700_refs who`, `a6700_binsearch consts --cp`, `a6700_disasm
  --cp --space ghidra`, `a6700_ram`, Ghidra cp MCP (`force_decompile`, `read_memory`),
  `a6700_gate_run` via WSL (`/home/simon/venvs/bionz-x/bin/python`).

## 2. Observations [O]

1. **Dispatcher decoded** (`force_decompile` 0x2347CE -> containing `Board_Cmd_Dispatch_Tbb`
   0x234768): five message words copied to `0x01258C00`; byte0 tbb-switch. **Cases 0..4:
   `handler = word[0xD324CC + [0x16EFDDA]*4] + [0x16EFDDB]*0x14 + byte0*4`.** The index bytes are
   `0x16EFDDA`/`0x16EFDDB` (base `0x16EFDCC` + 0xE/0xF). Correction in place: E9801's "index bytes
   `0x16EFDDE`/`0x16EFDFB`" named different addresses. Level-1 table `0xD324CC` =
   `{0x10C77DC, 0x10C77F0, 0x10C7804, 0x10C7854, 0x10C7890}`. Cases 0x25..0x29 -> `0x233F4C`;
   case 0x11 -> guarded CAIF copy + vcom 0x152; 0x23/0x24 -> gate bytes 0x1A17856/57.
2. **Rung RAM** (`a6700_ram`): `[0x16EFDDA] = 4`, `[0x16EFDDB] = 2` -> descriptor base
   `0x10C7890 + 40 = 0x10C78B8`; byte0=0 -> 0x730D71, **byte0=1 -> 0x731F68 (display vtable
   slot 56, the wake slot)**, 2 -> 0x730F17, 3 -> 0x730D81, 4 -> 0x730D9D. Wake gates in the
   same rung: `[0x1A17846] = 1`, `[0x1A17847] = 1`.
3. **The gate/index bytes are runtime values**: the cpapp-b.bin file ends before the corresponding
   file offsets (empty reads). Gate-setter census (`a6700_binsearch consts 0x1A17846 --cp`): three
   movw/movt pairs - `set_vcom_ptr` stores `[0x1A17846]=0, [0x1A17847]=1` at boot (typed decode
   0x234540..0x234578) then `bl 0x73218C` (boot post, clears only 0x1A17847 on success); the B7
   receiver `0x731962` sets both on a successful receive; `0x731D52` only reads 46 after the poll.
   **Therefore a successful B7 poll/receive happened before epoch 36004 in co-sim**, and 0x1A17847
   was set again after the boot post - the delivery machinery exists (CP receive thread 0x55F42C
   translates AP service ids into CP queue posts, E9802). [U] which message; a boot-window run
   with gates on 0x731962/0x55F42C would name it.
4. **`CA_Command_Send_A` 0x72FAB8 decoded:** allocates 0x14 bytes on queue 0x901502C7, **byte0 =
   its param (the CA command id)**, posts via `osal_snd_msg`. Caller tree (`a6700_refs who`):
   Send_A <- 0x72FAA0/0x72FB56 <- `CA_Command_Dispatch` 0x465978 (E9777); Send_B 0x72FBDC <-
   tail calls from 0x233F4C (dispatcher cases 0x25..0x29) and 0x72FC7A (callers 0x7328D6).
5. **Run `gate-e9809-dispatch-c1`** (window 36004..44000): DISPATCH 0x234768 **hits=240**;
   WAKE_SLOT 0x731F68 **hits=0**; CA_DISPATCH 0x465978 hits=0; WAKE_SEND/DAEMON/MONITOR hits=0;
   CONTROL 0x1E396C 1437 hits (machine alive).

## 3. Inference [I]

The wake path is **armed and fully routed** in co-sim: one message with byte0 = 1 on
0x901502C7 would call `Display_Info_Msg_Send` (gate 0x1A17847 = 1 in the rung) -> post B6 ->
daemon re-dispatch -> monitor -> key-state refresh. The 240 dispatcher hits prove messages do
arrive on the queue in this window; none carried byte0 = 1, and the CP-internal CA dispatch never
ran. The single missing stimulus is therefore **a CA command id 1 from the AP side** (or any
CP-internal sender with id 0..4). Combined with E9808 (the repeat source is the vcom frame on real
hardware): on the real machine the peer/UI activity sends these CA ids; in co-sim the AP command
path exists and delivers to the queue but has never issued id 1 in the observed windows.

## 4. Assumptions, failures, limits

- The rung index state (4/2) is the state at epoch 36004; the index bytes are runtime-mutable.
  The routing fact "byte0=1 -> 0x731F68" is tied to that state; a different state routes to a
  different descriptor of the selected vtable.
- The gate census covers direct movw/movt constructions only; an indirect writer of 0x1A17846
  cannot be excluded (the B7-receiver reading is the strongest candidate, not proven).
- Which byte0 cases the 240 messages carried was not captured (log-only gates; no per-message
  regs). A regs/watch rerun would name them; not needed for this round's verdict.
- No poke, no probe, no forced value; the run is a plain log-only gate run on a warm fork.

## 5. Repeatability

```
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x234540 --count 16 artifacts/a6700-boot/cp-fw/cpapp-b.bin
python -m tools.research.a6700_binsearch consts 0x1A17846 --cp
python -m tools.research.a6700_refs --image artifacts/a6700-boot/cp-fw/cpapp-b.bin who 0x72FAB8
python -m tools.research.a6700_ram --store '\\wsl.localhost\Debian\home\simon\a6700-xfs\store' --rung e9772c-e36004 --cp 0x16EFDB0 --len 48 --words
# WSL: /home/simon/venvs/bionz-x/bin/python -m tools.research.a6700_gate_run --preset e9772-head \
#   --rung e9772c-e36004 --gates-cp artifacts/a6700-boot/gates/e9809_dispatch_gates.txt \
#   --name gate-e9809-dispatch-c1 --epoch 44000
```

Claim C9419. Frontier: F31-H28 owner_note updated (alternative space narrowed); row F31-H29
opened (name the AP-side op that issues CA command id 1 and its real-hardware trigger).