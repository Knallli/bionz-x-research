# E9411 - ILCE-6700 co-sim M5d: the AP stop at head 12 / tail 18 in `m5c-b1` is an AP kernel Oops in the PCIeDMA IRQ thread (6.312 s) followed by `exception.stop=1`, i.e. the missing `cp-link-pull-defer` of E9406, not the P17.4 hold/drop logic; the hold logic has a separate latent loss that the next combined run should fix first (opt-in `cp-link-bell-latch`)

Date: 2026-12-02. Scope: why the AP stops consuming at head 12 / tail 18 in `m5c-b1` (E9410). Static only: no QEMU, no build, no C edit; existing logs and the AP driver `pcie-if.ko` only. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9410, E9406 (landed during this work; its `cp-link-pull-defer` is the key input), E9395, E9376, E9241, E9215. Claims C1100-C1104.

## 0. Verdict

| Option | Verdict | Basis |
| --- | --- | --- |
| (a) P17.4 level/hold/drop mismatch | **Not the cause of this stop** (but a latent loss exists, section 6) | the INTID 92 handler clears the flags as its first act (section 2), so "flags still set for 200 ms" means the handler did not run, which section 3 explains by a halted AP |
| (b) CP ack row the AP waits for | **No** | before the stop the AP consumed entries 9, 10, 11 without any CP ack row; the handler never waits for a CP row |
| (c) channel-1 bell (P18.2 / INTID 91) | **No** | channel 1 has its own handler `pcie_ep_int_hi` on INTID 91 and its own pages; the channel-0 handler drained the channel-0 entries; no channel-1 page was written |
| (d) something else | **Yes: AP kernel Oops, then halt.** `irq/198-PCIeDMA` hit `BUG` at `pcie_dma.c:341` in `pcidma_intr+0x2e0` at guest 6.312 s with status `0x10001`; the command line has `exception.stop=1`; the AP printed nothing and sent nothing after 6.309 s | section 3 |

Attribution against E9406: the Oops is a **consequence of the missing `cp-link-pull-defer`** [I, mechanism of E9406 section 1; supported by `m5b-d1` having 0 Oops and an alive AP at 16 s, section 4]. Of the stop at head 12 / tail 18, everything is due to that model bug; none is due to the P17.4 hold/drop logic. The P17.4 contract problem is the *next* stop (E9406 section 4: head 11, flag set, no edge) and needs a fix of its own (section 6), which E9410's bell does not remove by itself.

## 1. Inputs [O]

| Item | Identity |
| --- | --- |
| AP driver | `artifacts/a6700-boot/analysis/usr_full/kmod/pcie-if.ko`, SHA-256 `26f376a9025f0b56b5ede7ebabdbf5dd8a5235d6627abe2abfd1430e2af578bc` (E9406 section 1), Ghidra `/pcie-if.ko` on the 8089 server (image base `0x100000`, Ghidra address = ELF offset + `0x28` in the `.text` listing `artifacts/a6700-boot/analysis/appfw-work/gates17/dis/kmod/pcie-if.ko.txt`) |
| Run A (the subject) | `artifacts/a6700-boot/m5c-b1` (E9410 section 2; QEMU `5e3ecc38...`; cp-link-bell + cp-link-bell-out, defer OFF) |
| Run B (E9395) | `artifacts/a6700-boot/m5-p1` (same, no CP bell, defer absent) |
| Run C (E9406) | `artifacts/a6700-boot/m5b-d1` (defer ON, no CP bell) |
| Model code read | `emulators/qemu-a6700/hw/arm/sony-a6700.c`: `a6700_cp_peer_ap_flags`, `a6700_cp_peer_bell_drop`, `a6700_cp_peer_bell_raise` (about 8305-8360), `a6700_cp_stub_tick` (about 9685), link BELL case (about 11970) |

Nothing was run. No file outside `docs/` was edited.

## 2. The AP interrupt path for P17.4 / INTID 92 [O, static]

Registration (`pcieif_initial_int`, `0x103d40`): two handlers via `pcieif_irq_request` -> `request_threaded_irq(irq, handler, NULL, flags, name, ...)`:

| INTID | Pin | Name | Handler | Contents |
| --- | --- | --- | --- | --- |
| 92 (`0x5c`) | P17.4 | `pcie_ep_int_lo` | `FUN_00103d18` | `pcieif_snd_init_done(); pcieif_rcv_int(0); pcieif_snd_int(0); return 1;` |
| 91 (`0x5b`) | P17.3 | `pcie_ep_int_hi` | `FUN_00103cf0` | `pcieif_rcv_int(1); pcieif_snd_int(1); return 1;` |

* [O] Flags (`pcieif_irq_request` `0x104c80`): `param[6] == 0` here, so `flags = IRQF_TRIGGER_RISING (1) | IRQF_ONESHOT (0x10000)`. The kernel command line has `threadirqs`, so the handler runs in a kernel thread `irq/92-...`. The effective trigger comes from the GPIO controller, whose setup is `pcieif_initial_gpio` (two config calls) and is [U].
* [O] `pcieif_rcv_int(ch)` (`0x101e30`) calls `FUN_00100a40` on two contexts (`DAT_00106ce8 + ch*0x88` and `DAT_00106df8 + ch*0x88`, mode 0 then mode 1). `FUN_00100a40` reads the flag word `*(ctx+0x78)` (the page word `+0x3CE8`, E9215 section 3.3). If it is 0 it returns. Otherwise it **writes 0 to it first**, then (if the log queue `0x8f013a` is non-empty; `_pcieif_blog_ready`) posts one 4-byte message `{0, 1}` to the receive thread queue (`FUN_00100890`, code `mode*2 + ch`), then `pcieif_wait_done(ctx+0x40)` wakes the waiter.
* [O] `pcieif_snd_int(ch)` (`0x102df0`): the same for the page word `+0x1CE8` (the "LOW" flag, `A6700_CP_LOW_DONE`), mode 0 then mode 1, posting `{0, 0xd}` to the send thread queue.
* [O] The AP flags the stub tests (`a6700_cp_peer_ap_flags`: page+`A6700_CP_DONE` (`+0x3CE8`) or page+`A6700_CP_LOW_DONE`) are exactly these two words, and they are cleared **unconditionally, before any wait**, by the handler. They are the only acknowledgement of the doorbell; there is no write back to the CP and no GPIO register write in the handler [O-neg, from the decompile of all three functions].
* [O] How many entries are consumed is not decided here. The handler only wakes the receive thread; the thread (`FUN_00101ab0` -> `pcieif_rcv_sequence` `FUN_00100be0`) loops per entry (pull, deliver, ack) until `queue_get_direct` returns empty, logs "rcv cmpl" and parks until the next wake (E9406 section 1). [U]: the thread's exact comparison of the CP tail with its own head was not re-decoded here (no side research).

Consequence [I]: a flag word still set 200 ms after P17.4 went high means **the INTID 92 thread did not run in that interval** (or the CP re-set the word after the handler cleared it; the stub's own flag test cannot tell these apart, section 5).

## 3. What happened in `m5c-b1` [O]

### 3.1 Timeline (model log line numbers, guest times from uart0 and the stub constants)

The stub drives P17.4 itself in fixed windows before `handshake_pulsed` (`a6700_cp_stub_tick`): high from 5.05 s to 5.25 s, low to 6.0 s, high from 6.0 s to 6.2 s, then low and `handshake_pulsed = true`, logged "handshake windows done" [O source; absolute offset from guest zero is [I], `rel = now - start_ns`].

| Item | Evidence |
| --- | --- |
| Bells 1-26 (AP inbound `BELL ch 0`) | `ap/model.log` lines 10-369, all **before** line 387 "handshake windows done"; `a6700_cp_peer_bell_raise` returns at `!s->handshake_pulsed` with no log line, so they were **discarded, not coalesced** (no "doorbell P17.4 raised" line exists before line 390) |
| Head 0 -> 9 and 9 -> 11 | lines 64-386 (changes 1-11), no stub raise in between: driven by the 5.05 s and 6.0 s **window levels**, not by CP bells |
| Bell 27 (first one after the windows) | line 389, raise "bell 1" at line 390; READ_REQ id 7 (entry 11) at line 391, DONE #7 and `head=12 tail=12 flag=0` at line 399: **the first and only bell that reached a live AP; it consumed entry 11 and the flag was cleared** [O correlation, I causation] |
| `PCIeDMAC transfer fail` | uart0: 5.051, 5.053, 5.054, 5.055, 6.001 s; refusals #1-#5 at model.log lines 120, 195, 229, 254, 379 |
| **AP Oops** | uart0 line 250: `[6.311991] kernel BUG at drivers/misc/pciedma/pcie_dma.c:341!`, `Oops - BUG: 0 [#1] PREEMPT SMP`, task `irq/198-PCIeDMA` (pid 123), `pc = pcidma_intr+0x2e0`, **x26 = `0x10001`** (done bit 0 and error bit 16 together), the stack holds the string `ERR:PCI0:DMA#0:cur=NULL`; before it a "PCIe log" of 20 CH0 events ending at `6309011:06 ...`; then Sony's exception dump ("calling callbacks", register dump, `WDT:new_timeout=2097`) |
| Bells 28-33 | after the Oops: each raise (stub "bell 2".."bell 7") is followed by `flag=1 head=12 tail=13..18` and, 200 ms later, "held 200 ms with AP flags still set; dropped" (lines 401-429) |
| AP silence | `uart0.log` has 464 lines and ends with the dump (last guest time 6.319 s); `summary.json` `last_uart_line` is the dump footer. The AP sent **no** WRITE, READ_REQ or doorbell after "AP doorbell sent 27" (about 6.309 s): `harness.log` lines 141-143 are the last `ap->cp` events, after that only `cp->ap` DOORBELLs (lines 147-170) |

* [O] The command line (`uart0.log` line 27) contains `exception.stop=1` and `threadirqs`. [A] `exception.stop=1` makes Sony's exception handler stop the system after the dump (it is the only parameter matching the observed total silence for 6 guest seconds, and the camera notes in the root `AGENTS.md` describe Sony's exception monitor turning aborts into a stop/reboot). The AP-wide halt was not confirmed by a vCPU observation (observer-free run) [U].
* [I] An AP that is halted (or at least has its PCIeDMA thread dead) cannot run `FUN_00103d18`, so the flag words stay set, the stub's raises produce no handler run, and the 200 ms hold ends with "dropped". The stub message is a **correct report** of a dead consumer, not a symptom of a wrong hold contract.
* [O-neg] No `BUG`/`Oops` in `m5b-d1` (the only `grep BUG` hit is `DEBUG MODE` in a wlan line); its uart continues to 15.13 s and past, with the AP still printing and sending 40 doorbells (E9406 section 3.1).

### 3.2 Why the Oops comes from the missing defer [I]

E9406 section 1: without `cp-link-pull-defer` the model raises the bank-B done bit and INTID 198 **at the issue write** of a pull that is still waiting for its `READ_RESP`; the driver proceeds, issues its next DMA, hits "already outstanding" (error bit 16) and logs "transfer fail"; the `READ_RESP` then raises a second done. The Oops state is the same class: `pcidma_intr` reads status `0x10001` (done bit 0 and error bit 16 in one pass) for a queue with no current request (`cur=NULL`). In E9395 `m5-p1` the Oops happened early (uart0 `5.061281`, same `pcie_dma.c:341`, right after the 4 refusals), and that is why E9395 stopped at head 9 with tail rising to 21 and flag 1 and no bell: **E9395's stop at head 9 was not a missing-bell stop either.** In `m5c-b1` the 4 refusals at 5.05 s did not Oops, the fifth refusal (6.001 s) and the DONE of pull 7 did, 1.25 s later: the stop moved from head 9 to head 12 by timing, not by the CP bell (head 9 -> 11 preceded any raise; only entry 11 followed a bell).
[U] which exact event set bit 16 at 6.309 s: `model.log` shows no refusal or "error bit" line near the DONE of pull 7, and the model `status[1]` is a sticky OR of done and error bits until the guest W1Cs them (`a6700_pciedma_complete`); the two candidates are a stale error bit from refusal #5 at 6.001 s and a coincident bank-A completion. The defer fix removes the early completion that precedes both.

## 4. Separation of causes (E9406 input)

| Observation at `head 12 / tail 18` | Cause | Fixed by |
| --- | --- | --- |
| AP kernel Oops 6.312 s, AP silent, 6 bells later raised and dropped, flag stuck | early bank-B done at issue (no defer) | `cp-link-pull-defer=on` (E9406: 0 refusals, 0 fails, 0 Oops, head 11 at 16 s) |
| Bells 1-26 never reached P17.4 | stub gate `!handshake_pulsed` (silent return) | section 6 contract item L1 |
| 33 bells, 7 raises | 26 gated + 7 raised, 0 coalesced in this run (E9410's "coalesced" reading is corrected) | n/a; coalescing is a separate latent issue (L2) |
| "held 200 ms ... dropped" x6 | consumer dead (section 3) | removing the Oops removes this symptom; it is not a contract bug in itself |

The next stop after the Oops is removed is already measured: E9406 `m5b-d1`, head 11 / tail 22, flag 1, no edge, because there were no CP bells and the windows had ended at 6.2 s (model.log line 404 "handshake windows done" precedes the CP WRITEs #26-#49 of lines 405-476). With E9410's bell-out the first bell after that point reaches a live AP (the `m5c-b1` bell 27 case [O]). Whether a stream of bells drains the queue depends on L2.

## 5. Model contract versus driver [O source, I behaviour]

The stub (link mode): `a6700_cp_peer_bell_raise(stub, now, true)` on every inbound BELL; returns if the line is already high or `handshake_pulsed` is false; raises P17.4 (`qemu_set_irq(p17_4, 1)`), logs the first 32; the tick calls `a6700_cp_peer_bell_drop`, which lowers the line when both AP flag words are 0 and at least 1 ms has passed, or after 200 ms with a log line. No retry exists in link mode (the `work=false` retry branch of `raise` is called only from the cp-peer tick `a6700_cp_peer_tick`).

Driver contract [O, section 2]: rising-edge, oneshot; handler clears the two flag words and posts a wake; the receive thread loops until its queue is empty and then parks. A new CP entry published after the thread's last empty check needs a **new** rising edge.

Latent losses of the model against this contract (not exercised by the stop at head 12; they decide the next one):

* **L1 [O source]**: a BELL received before `handshake_pulsed` (guest about 6.2 s) is dropped without trace. 26 of 33 in `m5c-b1`. Entries published between the fixed windows (5.25-6.0 s) and still unread at 6.2 s, or published after the AP's last empty check at 6.2 s with the last bell discarded, are stranded until a later bell.
* **L2 [O source, I effect]**: a BELL received while the line is high is dropped (`bell_high`). The line stays high while a flag word is set, which a later CP WRITE sets again after the handler cleared it. If the AP receive thread already went to its wait, the rising edge it needs for that entry never comes until the 200 ms drop and the next bell. In a steady stream of bells the delay is bounded; the last stranded entry before a quiet period is not delivered. A real GPIO controller latches an edge that arrives while the oneshot thread runs and re-fires it after unmask [A, standard GPIO edge-latch behaviour; the exact controller was not decoded, section 2].

## 6. Precise next change: opt-in `cp-link-bell-latch` (AP machine), and the single combined run

Specification (do not implement here; the file is being edited by other agents):

* **Property**: AP machine `cp-link-bell-latch` (bool, default off; valid only with `cp-link`; with `cp-link-bell-latch` and without `cp-link` exit with "cp-link-bell-latch requires cp-link"). State in `A6700CpStub`: `bool bell_pending`, `uint32_t bells_latched, bells_reraised`.
* **On an inbound BELL** (link BELL case, before `a6700_cp_peer_bell_raise`): if the flag is on and (`s->bell_high || !s->handshake_pulsed`): set `bell_pending = true`, `bells_latched++`, log `a6700-cp: BELL latched (line high | handshake open) (n)` for the first 32, return. Otherwise unchanged (immediate raise).
* **In `a6700_cp_stub_tick`, link mode**, after `a6700_cp_peer_bell_drop(s, now)`: if the flag is on and `bell_pending` and `handshake_pulsed` and `!bell_high` and `now - bell_drop_t >= 1000000` (a distinct low gap of 1 ms): clear `bell_pending`; if `a6700_cp_peer_ap_flags(s)` is non-zero, call `a6700_cp_peer_bell_raise(s, now, true)` and `bells_reraised++` with the log line `a6700-cp: doorbell P17.4 re-raised from latch (n)`; if both flag words are 0 the entry was consumed already and nothing is raised (log counter `bells_latch_clear`). (When `!handshake_pulsed`, the latch is only consumed after the windows end; the windows themselves are unchanged.)
* **Not included**: no timeout retry without a BELL (that would be an invented interrupt; the strict rule is "one latched edge per received BELL, none merged"); no change to the window constants, the 200 ms drop, the drop condition or the cp-peer path; no use of channel 1.
* **Flag off**: byte-identical (the new branch is skipped).
* **Summary line**: `bells_latched`, `bells_reraised`, `bells_latch_clear` appended to the stub's final stats.

Combined run (one run, recipe of E9395 `m5-p1` / E9406 `m5b-d1`): AP machine options `...,cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on,cp-link-bell-latch=on`; CP `--cp-link-bell-out` (via `--cp-extra`); lockstep 1000 us; `--max-wall` above 900 s because the flag-on run needs more wall per guest second than E9395 (E9410 ended by the 900 s guard at 12.66 s; `m5b-d1` completed 16.0 s; use at least 1800 s and start it detached, the tooling's 10 minute limit killed `m5b-q1`).
Check list, all [O] from existing log kinds: (1) uart0 has no `BUG`/`Oops`/`PCIeDMAC transfer fail`; (2) `link REFUSE` count 0; (3) AP doorbells keep increasing after 6.309 s (E9410 stopped at 27); (4) after "handshake windows done" every "doorbell P17.4 raised" is followed within a few ms by `flag=0` (handler ran), and "held 200 ms ... dropped" count is 0; (5) `bells_latched`/`bells_reraised` explain every CP WRITE whose bell was not an immediate raise; (6) AP head passes 11 and the tracker shows `head == tail` after each burst. A fail of (4) with (1)-(3) passing would be a new finding about the handler/thread, with the stub flags and the head/tail sequence as the evidence.
This is one run for both changes because the Oops (defer) and the lost edge (latch) have distinct signatures: an Oops shows in uart0 independent of the bell; a lost edge shows as `flag=1 head<tail` with a "dropped" line while the AP is alive (uart0 still advancing). If only the defer is needed the latch counters stay 0 and the run is still valid.

Why not defer alone plus E9410's bell-out: it would likely pass the first bursts (the `m5c-b1` bell 27 consumed entry 11 on a live AP [O]) but L1 and L2 are not removed, so a stranded last entry is probable [I].

## 7. Limits

* No gdb, sampling or vCPU observation; the AP-halted state is inferred from the total silence and the Oops/`exception.stop=1` pair [I/A].
* The source of error bit 16 at 6.309 s is [U] (section 3.2).
* The rcv thread's per-entry bounds were not re-decoded; the driver verdict rests on the handler's flag-first behaviour.
* GPIO controller trigger configuration of P17.4 is [U]; the model's event-edge raise is E9241 section 3.4.
* Reads only: `pcie-if.ko` Ghidra decompile (`pcieif_initial_int`, `pcieif_irq_request`, `pcieif_rcv_int`, `FUN_00100a40`, `FUN_00103d18`, `FUN_00103cf0`, `pcieif_snd_int`, `pcieif_snd_init_done`), the `.text` listing, `m5c-b1`, `m5-p1`, `m5b-d1` logs, `sony-a6700.c` read-only.

## 8. Commands

```text
venv/bin/python -m tools.research.a6700_preflight            # WARN only (no QEMU started)
venv/bin/python -m tools.research.knowledge_map query P17.4 | pcieif | 92
ghidra (8089): get_functions /pcie-if.ko pcieif_initial_int, pcieif_irq_request, pcieif_rcv_int, FUN_00103d18, FUN_00103cf0, FUN_00100a40, pcieif_snd_int, pcieif_snd_init_done
rg -n "BUG|Oops|exception.stop|cur=NULL" artifacts/a6700-boot/{m5c-b1,m5-p1,m5b-d1}/ap/uart0.log
rg -n "doorbell P17.4|BELL ch 0 kind|handshake windows|a6700-cp: ch 0 mode 0" artifacts/a6700-boot/m5c-b1/ap/model.log
```
