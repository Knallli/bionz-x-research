# E9822 - The `0x740017` SIO service handler is registered by a static cpapp init function and runs in co-sim (702 calls incl. the display request); the display request waits on an SIO consumer queue that has no receiver

Date: 2026-12-11. Round E9822 (continues E9821; row F31-H31, claim **C9432**).
Tools: `tools.research.a6700_disasm` (typed Thumb decode, `--cp --space ghidra`), `a6700_refs who/strings/find`,
`a6700_binsearch consts`, `a6700_ram` (rung `e9772c-e36004`), one `a6700_gate_run`
(`gate-e9822-xfer-cold`, `--cold`, epoch 12000, gates `artifacts/a6700-boot/gates/e9822_gates.txt`, EXIT=0).
No camera, USB, SD, or host `/dev/mem` access.

## Question

E9821 left `[U]`: which site registers the receiver of `0x740017`, and why does the id-4 send time out
while the periodic family returns quickly. This round decodes the registration and the service handler
statically, then runs one cold gate pass over the transfer path.

## Observations [O]

1. **Static registration of service `0x740017`.** Init function `0xBDC424` (no direct references;
   reached indirectly, `calls_failed_capstone 1`) builds `(0x740017, 0x19CC890, 0x5795C5, 0)` at
   `0xBDC46E..0xBDC486` and calls the service-register `0x558884`. The registration ran in co-sim
   (`gate-e9821-reg-cold`: `0x558884` with `r0=0x740017` hit=30 at icount 163149207, `r1=0x19CC890`,
   `r2=0x5795C5`, `r14=0xBDC48B`). `0x558884` writes: record alloc `0x55847C`; `[record+8] = 0xBCF7D5`
   (dispatcher), `+0x14` = handler, `+0x18` = arg3; record ptr stored to `[r1]` (`0x19CC890`); KEY `0x17`
   inserted into the radix `0xBCEF53A`; counter `[0x1A6A308] += 1`. Rung check (`a6700_ram`):
   `[0x19CC890] = 0x1D08C40`, `[0x1D08C40] = 0x1D08C78` (record+8 field), dispatcher `0xBCF7D5` present.
2. **Handler `0x5795C4` is the `[SIO]` service handler.** Strings in its range: `[SIO]osal_valloc_msg %08x`
   (`0x5796F4`), `[SIO] osal_snd_msg %x` (`0x579710`), `[SIO] osal_free_msg %x` (`0x579728`);
   function span `0x5795C4..0x579740`. Dispatch on `msg[0]` (type 0..5; `>= 6` -> status 4 into `msg[1]`);
   `msg[0x10] == 1` -> reply path (valloc/snd to `entry+0xC`); else copy `0x30` B from msg into context
   slot `0x19CC894 + type*0x40`, store `msg[0x38]` into `[0x19CCA14 + type*4]`, then `0xBDC556`
   (gates `0x579A8C`/`0x579C28`; post `entry+4` via `0x557294`; free msg; return 2).
3. **SIO type table `0xE7EF64`** (rung `e9772c-e36004`; entry size `0x14` B, 6 entries):
   type 0..4 -> `entry+4 = 0x74007F..0x740083` (outbound queue), `entry+8 = 0x740084..0x740088`,
   `entry+0xC = 0x74001A..0x74001E` (reply queues); type 5 -> `0x90740892/0x90740891/0x90740890`.
   `entry+0 = 0xDB..0xE0`. The reply queues `0x74001A..0x74001E` are exactly the ids E9821 addendum 2 saw
   received once each at `0x559334`.
4. **Run `gate-e9822-xfer-cold`** (cold, epoch 12000, EXIT=0; `~/a6700-runs/gate-e9822-xfer-cold/cp/pc_gates.log`):
   - Sync sends to `0x740017` at `0x558CEC`: **702** total - `r14=0x701FFB` (call site in fn `0x701EC6`)
     x699, `r14=0x3E2B93` x2, `r14=0x731EEF` (id-4 send) x1 - all with `r2=0`, `r3=0`.
   - Handler `0x5795C4`: **702 calls**, all `r14=0xBCF7F3` (radix dispatcher `0xBCF7D5+0x1E`). Exactly one
     call carries the id-4 message: `r0=0x1E1D358`.
   - id-4: send `0x731EE8` hits=1 at icount 357410883 (epoch ~5348, matching E9821); return status `0x731F36`
     hits=1 at icount 590340514 (~5000 epochs later, status `r0=3`); completion callback `0x731C3C` **hits=0**.
   - Transport frame send `0x55E924` (XFER): 358 hits, callers `0x347F2D` x200, `0x6A7F79` x106, few others;
     `0xBCFCBE` (FCOMMIT) 358 hits, all `r14=0x55E9F5`. None of these is the `0x740017` path.
5. **Sync send dispatches locally, not over the link.** `0x558CEC` with a positive qid resolves the local
   radix and calls the registered handler; the transport-object branch (object `[0x19CA468] = 0x11A726C`,
   fn ptrs `0xBD1D14/0xBD1D1A` -> `0x55E924`, `0x558D22..0x558D40`) applies to the other qid range.
   `0xBCFBBC` is a wrapper (`movs r2,#0; movs r3,#0; b.w 0x558CEC`).
6. **No consumer on the outbound queues.** `0x74007F..0x740083` have no receiver in any window
   (E9821 recv-cold: only `0x74001A..1E` received, once each; this run: the id-4 request waits and times
   out). `pbl_sio_start 0x578C14` never runs (E9821: 0 hits over 42000 epochs).
7. **Static register window and interrupts.** The SIO driver family `0x578900..0x57A620` constructs CP SIO
   register addresses (movw+movt pairs): `0xF1005000` (`0x578B78`, `0x578C74` - inside `pbl_sio_start` -
   `0x57908E`, `0x579144` builds `0xF1005008`), `0xF1005100` (`0x578EF6`, `0x578FD6`), `0xF1006004`
   (`0x578CD8`), `0xF1007000` (`0x578D26`), `0xF1008004` (`0x578D86`), `0xF1009000` (`0x578DD4`),
   `0xF100A004` (`0x578E2C`). Interrupts `INT_NO_SIO0..4`: `ena_int`/`dis_int` debug strings at
   `0x5792CC`, `0x5798EC`, `0x579934`, `0x579D68`, `0x579DA8` (functions near `0x579194`, `0x5798xx`,
   `0x579Dxx`). Transfer function `0x57A42C` carries `[SIO_DEBUG]: send sio packet` (`0x57A444`),
   `callback wait` (`0x57A47A`), `ch%d timeout` (`0x57A4F6`/`0x57A560`), `ret (%d) response %llu[us]`
   (`0x57A512`) and contains **no MMIO** (RAM structures/queues only).

## Inference [I]

- `0x740017` is a **CP-local service queue with a registered handler**, dispatched through the radix
  (`KEY 0x17` -> dispatcher `0xBCF7D5` -> handler `0x5795C4`), not through the async receive entry
  `0x559334`. That is why E9821's recv-cold saw no receive on it while the service does run.
- The id-4 request path: `0x731D52` builds the 0x40 B message (display fields; `msg[0x38]` = callback
  `0x731C3D`; `msg[0x10] = 0`) -> `0xBCFBBC` -> `osal_snd_sync_msg 0x558CEC(0x740017, msg, 0, 0)` ->
  local radix dispatch -> handler copies the request into the context slot and posts it to the outbound
  queue `0x74007F..83` -> the sync caller waits for transfer completion -> **no SIO consumer exists in
  co-sim** -> timeout (~5000 epochs, return 3). The wake never fires because the transfer never leaves
  the CP.
- The periodic family (`0x701EC6`, 699 sends) returns quickly: `[I]` its messages take a handler path
  that completes immediately (status or reply path), while the id-4 message takes the async
  copy+notify path. `[U]` the exact type/flag of the periodic message.
- Transfer completion requires the SIO consumer (transfer fn `0x57A42C` family: send packet, wait for
  callback, per-channel timeout) started via `pbl_sio_start`, transmitting on the CP SIO bus
  (`0xF1005000..0xF100A004` window) to a peer (INVENTORY X2 Bonobo / X1 Darwin candidates). The peer is
  absent from every repository input; reply content is not defined by any firmware contract.

## Corrections to E9821 (recorded here, E9821 kept verbatim)

- E9821 addendum 2's "the receiver of `0x740017` is not a CP task" and "[I] the id `0x74xxxxxx` is not a
  CP-local queue: the responder is on the far side of the SIO bus" are **corrected**: dispatch is
  CP-local (registered radix service); the far side is involved in transfer *completion* (the SIO bus
  peer), not in dispatch. The recv-cold negative is about the async receive entry only.
- E9821's `[U] which site registers the RECEIVER of 0x740017` is **answered**: static init `0xBDC424`
  via `0x558884` (observation 1).
- E9821's `[U] SIO controller register base and INTID` is **partly answered**: the register window
  `0xF1005000..0xF100A004` and `INT_NO_SIO0..4` are named statically (observation 7); per-register
  semantics and the GIC mapping remain `[U]`.

## Assumptions, failures, limits

- `[U]` per-register semantics of the `0xF1005000` window, the `INT_NO_SIO0..4` -> GIC INTID mapping,
  the start order (who calls `pbl_sio_start 0x578C14` - it is an API-table entry at `0x11A7E2C` with no
  direct reference), the peer on the channel, and the periodic family's message type/flag.
- The handler's early-out check (thunk `0x5E62E8`: `mrs apsr; ubfx #7, #1`) is a reserved-bit read; the
  registration ran in co-sim, so it evaluated to 0 there.
- This round adds no emulator code and makes no frame-progress claim.

## Next boundary

Static (one pass, per playbook budget): decode the SIO channel/ISR functions for per-register semantics
of the `0xF1005000` window, the `INT_NO_SIO0..4` -> GIC mapping, and the start order (`pbl_sio_open
0x5789xx`, the `ena_int` family, `0xBDC212`). Then the model decision (playbook 2d(d)): CP SIO
completion model - default-on with `=off` control if the contract is fully firmware-derived; the peer
reply stays an `[A]` (idle level) or an opt-in stand-in completion (owner decision). Only then a
forward run. The wake chain cannot complete from a pure hardware model while the SIO peer (X1/X2) is
absent from every input - record that as the open peer question, do not fabricate protocol traffic.

## Repeatability

- Gates: `artifacts/a6700-boot/gates/e9822_gates.txt` (XFER `0x55E924`, HANDLER `0x5795C4`, SYNCSND
  `0x558CEC`, ID4_SEND `0x731EE8`, ID4_RET_STATUS `0x731F36`, ID4_CALLBACK `0x731C3C`, FCOMMIT
  `0xBCFCBE`).
- Run: `~/venvs/bionz-x/bin/python -m tools.research.a6700_gate_run --preset e9772-head --cold
  "E9822 SIO service transfer path" --epoch 12000 --gates-cp artifacts/a6700-boot/gates/e9822_gates.txt
  --name gate-e9822-xfer-cold` (receipt `gate-e9822-xfer-cold.gate.json`; run dir
  `~/a6700-runs/gate-e9822-xfer-cold`).
- Static: `a6700_disasm disasm --cp --space ghidra` at `0xBDC424`, `0x558884`, `0x5795C4`, `0x558CEC`,
  `0x578C14`, `0x57A42C`, `0x579A8C`, `0x579C28`, `0x557028`, `0x557294`; `a6700_ram --rung
  e9772c-e36004 --cp` at `0x19CC890`, `0x1D08C40`, `0xE7EF64`, `0x11A726C`, `0x19CCA14`;
  `a6700_refs strings/find` for the `[SIO_DEBUG]`/`INT_NO_SIO` strings; register-window scan over
  `0x578900..0x57A620` for movw+movt `#0xF100` pairs.

## Addendum (E9831, 2026-12-11, receipt re-verification - observations unchanged)

The `gate-e9821-reg-cold` receipt was re-verified against the carried round item: the `E9821_REG` gate
(`abs 558884 regs=r0,r1,r2,r14 max=3000`, source `artifacts/a6700-boot/gates/e9821_reg_gates.txt`)
logged **123 total hits** (`gate-e9821-reg-cold.gate.json` row: hits=123, epochs 309..5342; `cp/pc_gates.log`:
123 HIT + 123 REGS lines). The `0x740017` registration is **hit #30 of 123** (REGS line 60:
`hit=30 r0=0x740017 r1=0x19cc890 r2=0x5795c5 r14=0xbdc48b`; HIT line: seq=29, icount=163149207,
wall_ns=2186394201) - the register set matches observation 1 verbatim, and `0x740017` appears exactly
once. `0x558884` is therefore the **general** OSAL service-register entry: 123 cold-boot calls across
distinct qids (hit #1: `r0=0x910042 r1=0x19ca50c r2=0xbd1905 r14=0xbd18a3`; hit #123:
`r0=0x80a20249 r1=0x1803ef8 r2=0x976bcf r14=0x131a7f`). "hit=30" in observation 1 is the cumulative
hit number, not 30 registrations. No observation or inference changes.