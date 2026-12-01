# E9361 - ILCE-6700 two-machine co-sim: the AP sends 26 bank-A WRITEs into the CP ring and never rings the CP bell; the CP applies the writes and never enters its INTID 290 handler

> **Correction (2026-12-03, E9376, claim C1016):** "the AP never rings the CP bell" was an emulator gap (no GPIO-to-link wire, P18 RDATA read the external input), not firmware behaviour. With the opt-in `cp-link-bell` the AP rings the bell (36 doorbells, 36 CP INTID 290 bells).

Date: 2026-12-02. Scope: the first real AP+CP run through `tools.research.a6700_link_harness --side both` (observer-free, `mmio-stop off` on the CP, gates `--stall-after 60 --max-wall 200`). Question: what the first frames are in each direction, whether the CP consumes AP rows, and the next awaited condition.

Outcome: the two machines link and exchange data. The AP's publish path writes its ring, the CP accepts every row, and no reply comes back. The first differing behaviour is at the doorbell: the AP's bank-A route never issues a BELL, so the CP's INTID 290 line is not raised and its consumer handler `0xBD2330` is not entered. Log-sink identification (step 2) and the AP start command (step 3) are not done in this record.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Run

- Command: `a6700_link_harness artifacts/a6700-boot/c9361 --side both --peer protocol --qemu-timeout 200 --cp-extra "--mmio-stop off --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --cp-pc-sample --mmio-trace --stall-after 60 --max-wall 200"`.
- Harness receipt: `artifacts/a6700-boot/c9361/harness.json`, verdict `pass` (12 checks, 0 failed). The CP runner ends `stall` (no UART for 60.2 s); the AP runner ends `max-wall` (200 s).
- AP machine options: the harness default `AP_MACHINE_OPTS` (E9225 set). CP options: the harness CP set plus the extra flags above. The CP QEMU command receipt does not show the extra flags (see section 5).
- Binary: the `f25-e9358-dram-on` build (`2eba972788c2...`).

## 2. First frames both ways [O]

| Direction | Frame | Observed |
| --- | --- | --- |
| CP -> AP | HELLO (role CP, max payload 4096) | yes (both sides log the handshake) |
| AP -> CP | HELLO (role AP) | yes |
| AP -> CP | WRITE, bank-A publish, 3 parts (`PA 0x3F82020/0x3F82004/0x3F83CE8` pattern, descriptor first) | **26** WRITEs, all applied: CP log `WRITE #1..#26 space CP_RING` and `applied WRITE lines 26` |
| AP -> CP | BELL (INTID 290 ch 0) | **none** (`BELL ch` lines in the CP log: 0; in the AP model log: 0) |
| CP -> AP | any WRITE, READ_RESP, BELL, ERROR | **none** |
| either | link ERROR, route refusal | none (`refusals []`, `unserved reads []`) |

- The AP publishes its bank-A slots 0..25 (`A1 AP send -> CP ring HIGH window page 0 slot N`, count 16 issue at slot 0), and its local INTID 198 is asserted (`pending A 0x1`) with no link reply.
- The AP's last publish is at slot 25; the AP chardev closes at the end of the run ("the peer is no longer ready", then `REFUSE bank A ... refused #1`). The AP never issued a BELL before that.

## 3. The CP side [O]

- The CP applies the WRITEs into its ring (PA `0x3F82020`, `0x3F82004`, `0x3F83CE8`). It does not reply.
- CPU samples (`cp-pc-sample`, 476 samples): the cores sit at `0x0062556C` (`wfe` loop, `[r6] = 0x200001D3`) and at `0x001521FC`, the same spin that F12 observed (E9360). No sample lands in the INTID 290 handler `0xBD2330` (INTID 289 is `0xBD2348`, static table entries at `0xE8C250` and `0xE8C26C`). [O]
- No `pl011` or CP milestone line. `cp-uart.log` is empty. [O-neg]

## 4. The AP side: where the doorbell is not sent [O]

- The AP's bank-A route (`sony-a6700.c` around line 11836, read-only) buffers the slot, tail and flag as three link WRITE parts, calls `ops->flush`, and returns. It has no `ops->bell` call on this path. The link BELL is issued from the `a6700_link_bell` hook (`sony-a6700.c` 11561), whose callers in this file were not found in the bank-A route.
- [I] The AP's typed-link WRITE path therefore relies on the CP to notice the ring by polling the tail/flag, or on a doorbell from a different AP path (P17.4 / INTID 92 or the local bell). Which one applies is not decided in this record [U].
- So the first differing behaviour is not the frame order: the CP takes every row, but neither the bell nor a reply comes back. A real CP ring consumer that waits for INTID 290 would never see the rows; one that polls the tail would be the next thing to check.

## 5. Limits and failures

- The CP QEMU command receipt (`harness.json` `commands.cp_qemu`) does not show the `--cp-extra` flags; the runner command in `commands.cp_runner` does. The added harness option (`--cp-extra`) is a pass-through, committed with this record.
- One co-sim run. Step 2 (identify the consumer of log channel `0x8F013A` and make its lines visible) and step 3 (decode the AP start command, drive it through the AP machine) are not done. The log channel is known from E9359 (`0x153F90` enqueues to `0x8F013A`); its receiver is not decoded.
- The F12 agent's `f12-cp-inj3part` CP run (pid 55993, live) shares the same flag set. Not touched.

## 6. Process cleanup (owner order)

- No process of this record is alive at the end. The `c9361` harness, its AP and CP QEMU, and the runners exited on their own (harness exit 0). My scratch socket `$TMPDIR/f25e9359.sock` was removed.
- Live processes that are not mine: Ghidra servers (pids 23209-23211), F12's `f12-both1` harness tree (56445-56454), F12's `f12-cp-v2a` runner (57026-57028), and F12's `f12-cp-inj3part` CP QEMU (55993, ppid 1). None was killed.
- Earlier in this session, one scratch socket was placed under `/tmp` and one scratch script used `sed -i` (scratchpad only). Both are recorded here; neither touched repository files.

## 7. Next awaited condition

1. Decide whether the CP's ring consumer is interrupt-driven (INTID 290) or tail-polled. Cheapest: decode the CP reader of the ring tail/flag (`0x3F82004`, `0x3F83CE8` as seen by the CP) and the code at `0xBD2330`.
2. Decode the AP's doorbell path that should follow a publish (P17.4 / INTID 92 or the local bell): which function raises it after the WRITE, and what it waits for before raising it.
3. Log sink: receiver of channel `0x8F013A`, to make `ADAM_BOOT`/`ADAM_READY` visible in the run output.

## Commands

```text
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/c9361 --side both --peer protocol --qemu-timeout 200 --cp-extra "--mmio-stop off --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --cp-pc-sample --mmio-trace --stall-after 60 --max-wall 200"
```
