# E9821 - the display-wake repeat loop is a CP-initiated SIO transfer (id-4 handler 0x731D52, sync send 0xBCFBBC, completion callback 0x731C3C) whose completion never arrives in co-sim; the opt-in standin-wake-rewind fired before the pending window ended

Date: 2026-12-11. Round E9821 (continues E9820; row F31-H28 redirected, row F31-H31 opened).
Tools: `a6700_disasm` (typed Thumb decode, `--cp --space ghidra`, `cpapp-b.bin`),
`a6700_refs who/writes`, `a6700_binsearch consts --cp`, `a6700_trace` offline queries on the
E9820 run receipts, one `a6700_gate_run` (`gate-standin-e9821-rewind-c1`, warm fork from rung
`e9772c-e36004`, new binary `14ddc431...`, rebind to `1521a1ee...` declared), a read-only research
pass by a delegated model agent (its claims below are marked "agent" unless re-checked here).
No camera, no USB, no SD, no host `/dev/mem`. Stand-in lineage: the run is a probe, not evidence of
firmware behaviour.

## Question

Is a fabricated wake (stand-in) the only way to repeat the display-service wake, or does the
firmware have its own repeat producer that the emulator fails to feed?

## Observations [O]

1. Daemon loop (this round, typed decode of `0x58FD94`): each B6 wake is answered by one 0x100-byte
   post on B7 (`0x559190` alloc, `0x558AC4` send at `0x58FFF2`) when `[0x1ACDD88+0x14]&3` is 1 or 3.
   The B7 post is a per-wake acknowledgement, not once-per-window event reporting (E9820 wording
   corrected). Its receiver `0x731962` re-arms the gate pair `0x1A17846/47`.
2. Display-table handler `0x731D52` (agent decode, tail re-checked here): it ends in a synchronous
   send `bl 0xBCFBBC` at `0x731EEA`; after the return it reports a non-zero request status byte
   (`0x20F`, `0x731F36`), frees the message (`0x55928C`) and writes the display descriptor index
   `[0x016EFDDB] = 2` at `0x731F62` (`strb r0,[sl,#0xf]`, r0 = 2). So DDB 3 -> 2 is restored by the
   firmware itself once that send returns.
3. Agent, from the E9820 receipt (not re-queried here): the send entered at epoch ~36010 and
   returned at ~41007; the completion callback `0x731C3C` never ran; `0x730BBA`, `0x731898` and
   `0x730A96` never ran; id 4 is periodic (`0x730304`/`0x730718`, 719 hits) and afterwards routes to
   `0x730D9C`.
4. Run `gate-standin-e9821-rewind-c1` (verdict reached, epoch 60000, exit 0): with the new opt-in
   `standin-wake-rewind=on` the machine log shows the rewind written at fire 2 (`[0x016EFDDB]` -> 2),
   yet the gates show wake slot `0x731F68` hits=1, default handler `0x730D80` hits=1, daemon receive
   hits=1, B7 send hits=1, monitor hits=0: no second wake. Both ring messages are consumed after
   both fires (E9819), so the rewind at fire time is overwritten by the first wake handler's
   `0x731F7A` write before message 2 is dispatched.
5. Machine: `emulators` commit with `standin-wake-rewind` (default off, requires `standin-wake-cmd2`
   to act). Tool fix F-233 (`a6700_gate_run` preflight false positive for the 16-character name
   `cp-vph-pnl-frame`).

## Inference [I]

- E9820's "second wake impossible, firmware one-shot" is only half right: DDB 2 -> 3 is a pending
  window that the firmware closes itself (`0x731F62`) after the SIO-style sync send returns. The
  intended cycle is id 4 -> `0x731D52` -> sync send -> completion callback `0x731C3C` -> CA id 1 ->
  wake slot -> B6 -> daemon -> B7 -> next id 4. In co-sim the send only times out (no completion),
  so the cycle never closes. [agent] The send path is the CP SIO driver (`[SIO_DEBUG]` strings,
  queue `0x740017`); the emulator has no CP SIO model.
- The vcom "peer frame" of E9808 is therefore (probably) the RX half of a CP-initiated SIO
  transfer, not an external push; this would reduce F31-H28's model gap to an SIO controller
  completion contract (RX content stays an assumption: idle level, no repository input defines it).

## Assumptions, failures, limits

- [U] SIO controller register base and INTID, channel/chip-select fields of the request, TX/RX segment
  roles, the peer on that channel, daemon reaction to idle-bus RX content, and who issues the
  category-5 item-4 request that reaches `0x730BBA`.
- The agent's trace figures (epochs, hit counts) are carried as [agent]; re-query before relying on them.
- The stand-in run (4) is a probe: it shows the rewind alone is insufficient; it does not show what
  the firmware would do with a completed transfer.

## Addendum (cold run `gate-e9821-sio-cold`, preset e9772-head, epoch 42000, gates `e9821_sio_gates.txt`) [O]

- `0x731EE8` (id-4 send) hits=1 at epoch ~5348; `0x731F36` (status path after the send returns)
  hits=1 at ~10326: the boot-time send returns after ~5000 epochs with a non-zero status byte, i.e. a
  TIMEOUT, in a cold boot too (not an artefact of the E9820 fork).
- `pbl_sio_start 0x578C14` hits=0 over all 42000 epochs; completion callback `0x731C3C` hits=0.
- Correction [O]: `0x578C14` is not a task entry. Its only reference is the code-pointer table
  `0x11A7E2C` (`{name, fn, text}` triples: `pbl_sio_close` 0x578B58, `pbl_sio_start` 0x578C14,
  `pbl_sio_write_buffer` 0x578EB4, ...), an API/debug table. "SIO task start never runs" is therefore
  NOT established; what is established is that no client invoked the start API and the request on
  service `0x740017` got no answer. [agent]'s "SIO driver task" wording is corrected accordingly.
- Static, in the E9820 receipt window: no access at all to `0xF1005000..0xF1008000` (`a6700_trace mmio
  --range`), so the transfer never reached an SIO register block.
- `a6700_binsearch consts --cp --only-hits 0x740017` lists 12 sites (0x1E20E4, 0x3E2B80, 0x4184A4,
  0x5117FE, 0x579754, 0x579E62, 0x57A396, 0x57A3F8, 0x57A470, 0x6A1ACE, 0x6A6092, 0x6A61A8). The
  0x579xxx/0x57Axxx ones are SIO debug-command handlers that allocate 0x40-byte messages on `0x740017`.
  [U] which site registers the RECEIVER of `0x740017` (the sync-service consumer).

Typed-decode pass over the 12 sites [O]: `0x3E2B80` and `0x4184A4` are senders through `0xBCFBBC`; `0x1E20E4`,
`0x6A6092`, `0x6A61A8` are clients of a request library (`0x6A642C`, `0x6A65C6`, `0x6A6398`); `0x5117FE` and `0x6A1ACE`
only build the id in a register; the 0x579xxx/0x57Axxx sites are SIO debug commands. None registers a receiver for
`0x740017`. [I] The id `0x74xxxxxx` is not a CP-local queue: the responder is on the far side of the SIO bus (an aux
MCU, INVENTORY X1 Darwin / X2 Bonobo candidates), so the loop closes only with a peer RESPONSE over a CP SIO controller
model. The request side (fields filled by `0x731D52`, callback `0x731C3D`) is firmware-derived; the response content is
the open contract. [U] which MCU and what it returns. A stand-in answer would again be fabricated content, so the next
step is decoding the request/response pair from the callback `0x731C3C` (what it reads from the reply buffer), not
another wake stand-in.

Next static step (partly done above): decode the reply the callback `0x731C3C` consumes; the consumer search among the other sites (0x1E20E4, 0x3E2B80,
0x4184A4, 0x5117FE, 0x6A1ACE, 0x6A6092, 0x6A61A8) with typed decode, then one gate on its entry.

## Addendum 2 (cold run `gate-e9821-recv-cold`, preset e9772-head, epoch 20000, gates `e9821_recv_gates.txt`) [O]

- Receive entry `0x559334` (58871 hits, `regs=r0,r14`): the only `0x7400xx` receives are `0x74001a..0x74001e`,
  one hit each. **No receive on `0x740017`** in 20000 cold epochs [O-neg, this window].
- Message pool alloc `0x559190`: 1190 allocations on `0x740017`. Sync send `0x558CEC`: 1181 sync sends to
  `0x740017`, from call sites `0x701FFA` x1178 (function `0x701EC6`), `0x3E2B92` x2, `0x731EEE` x1 (the id-4 send).
- The code-pointer reference scan (`notes/e9821/scripts/e9821_740017_responder_scan.py`): the ten functions that
  build `0x740017` (0x5117BC, 0x6A1AC4, 0x701EC6, 0x7080C6, 0x70DA1C, 0x730DB8, 0x731008, 0x731162, 0x731466,
  0x731D52) are all clients (alloc + send); none calls the sync-service register `0x558884`.
- [I] The receiver of `0x740017` is not a CP task. The id-4 request is a sync request to a remote service (AP side
  or aux MCU), and the 1178 periodic sends from `0x701EC6` are a second client family to the same service.
  The callback `0x731C3C` takes only a status (0 = success -> alloc 0x14 B on `0x901502C7`, byte0 = 1, send; non-zero
  -> report 0x1B/0x1C/0x1D), so the wake needs a SUCCESS COMPLETION, not reply content.
- [U] Why 1178 sends complete quickly while the id-4 send waits ~5000 epochs; whether the AP QEMU receives any frame
  for `0x740017` (needs an AP-side gate on the link receive); which AP/aux service registers it.

Next step: one bounded cold run with an AP-side gate on the link receive path for sync frames (destination
`0x740017`) plus the CP gate on `0x701FFA`, to decide AP service vs aux MCU; then the completion model.

## Next boundary

Static first: `a6700_refs find "INT_NO_SIO"` / MMIO refs on the driver behind queue `0x740017`; then one
log-only gate run from `e9772c-e36004` (gates `0x731EE8`, `0x731F36`, `0x731C3C`, SIO start `0x578C14`)
with `a6700_trace mmio --unmodelled` and `irqs --enabled-never-raised` over epochs 36010..41007. Model
decision after that: CP SIO completion model (default-on, `=off` control, firmware-derived contract).

## Repeatability

```
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x58FD94 --count 62 artifacts/a6700-boot/cp-fw/cpapp-b.bin
python -m tools.research.a6700_disasm disasm --cp --space ghidra --addr 0x731EE0 --count 48 artifacts/a6700-boot/cp-fw/cpapp-b.bin
a6700_gate_run --like gate-standin-e9813-wake-c2 --rung e9772c-e36004 --qbin <standin-e9813 build> \
  --gates-cp artifacts/a6700-boot/gates/e9821_rewind_gates.txt --cp-opt standin-wake-cmd2=17000 \
  --cp-opt standin-wake-rewind=on --name standin-e9821-rewind-c1   # A6700_REBIND_QEMU=1521a1ee...
```

Claim C9431. Frontier: F31-H28 stays open (redirected), F31-H31 opened.
