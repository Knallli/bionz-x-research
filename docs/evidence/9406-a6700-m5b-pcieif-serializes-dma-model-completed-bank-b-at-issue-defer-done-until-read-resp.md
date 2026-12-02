# E9406 - ILCE-6700 co-sim M5b: the pcie-if driver never has two DMAs in flight (global mutex, one done per DMA), so no queue is needed; the "paired" pull was the model raising the bank-B done bit at issue. Opt-in `cp-link-pull-defer` withholds it until READ_RESP: 11 pulls, 0 refusals, 0 DMA fails, head 0 -> 11

Date: 2026-12-02. Scope: milestone M5 step 2 (AP consumes CP replies over the link), host-only (two QEMU processes, no camera, no USB). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9395 (cp-link-pull, paired refusal), E9376 (bell), E9393 (lockstep), E9226 (READ_REQ/READ_RESP). Claims C1096-C1099.

## 1. Question and driver verdict (static, `pcie-if.ko`) [O]

Question (E9395 5): does the AP driver issue a second bank-B DMA on the same queue before the first completes, and in which completion order does it expect them?

Input: `pcie-if.ko` SHA-256 `26f376a9025f0b56b5ede7ebabdbf5dd8a5235d6627abe2abfd1430e2af578bc`, Ghidra program `/pcie-if.ko` (8089, image base `0x100000`, addresses below are Ghidra addresses). `pcieif_dma_cb` is the anonymous `FUN_00103fd0`; the printk with the `"pcieif_dma_cb"` string and line 0x41 (65) is its failure branch.

| Function | Address | Decoded [O] |
| --- | --- | --- |
| `pcieif_dma_execute` | `0x00104250` | `pcieif_sem_lock(0x1071d8)`, build one entry, `pcieif_start_dma_multi(.., 1, dir)`, `pcieif_wait_exec(0x1071c0)`, `pcieif_sem_unlock(0x1071d8)` |
| `pcieif_dma_execute_multi` | `0x001042d0` | same lock / start / wait / unlock for a 3-entry list (the receive ack, the send ring write) |
| `pcieif_sem_init` | `0x00104c18` | the "semaphore" is a plain `__mutex_init` (binary) |
| `pcieif_start_dma_multi` | `0x00104078` | fills ONE global command list (`0x107200`, entries kind 1, last data kind 9, terminator kind 6) and ONE global request block (`0x107260`, callback `FUN_00103fd0`), then `pcidma_transfer_async(0x107260)`; a negative return only logs and calls `pcieif_wait_done` |
| `pcieif_dma_cb` (`FUN_00103fd0`) | `0x00103fd0` | `if (status != 0) printk("transfer fail")`; `pcieif_wait_done(0x1071c0)`: a wake in both cases |
| `pcieif_wait_exec` | `0x00104ba0` -> `0x00104a00` (timeout 0) | `schedule_timeout(MAX)` until the done word `+0x10` is set; there is no timeout path |
| `FUN_00100be0` (`pcieif_rcv_sequence`) | `0x00100be0` | per entry: pull payload `pcieif_dma_execute(...,0)` then deliver then ack `pcieif_dma_execute_multi(...,3,1)`; loops until `queue_get_direct` returns NULL (empty), logs "rcv cmpl" and returns |
| `FUN_00101ab0` (rcv thread) | `0x00101ab0` | after a return of the sequence it blocks in `pcieif_wait_done(ctx+0x58)` / `schedule()` until `ctx+0x70 == 1`, which is set by the IRQ path `pcieif_rcv_int` (`FUN_00100a40`) |

**Verdict [O]:** every pcie-if DMA (send ring write, receive payload pull, receive ack) takes the global mutex `0x1071d8`, uses the single shared list and request block, and holds the mutex until the callback has woken it. The driver therefore **never has a second bank-B DMA in flight**, and it needs **exactly one done event per DMA, in issue order trivially (there is only one)**. A FIFO of outstanding pulls (the E9395 next-boundary option 1) has no driver support and is **not implemented**.

**What the "pair" was [O model log, I mechanism].** In `m5-p1` the refused second pull appears after the first pull's `link bank B pull id 1 ... awaiting READ_RESP` and before its `READ_RESP`. In `a6700_pciedma_issue` the model sets `status[bank] |= BIT(q)` and raises the bank pending bit and INTID 198 at the issue write for every `ok` result, including a pull that is still awaiting its `READ_RESP` (the E9395 log shows `INTID 198 asserted (pending A 0x0 B 0x1 ...)` right after `issue bank B (count 15)`). The guest's `pcieif_dma_cb` runs, the mutex is released, the driver proceeds to its next DMA (the ack list, then the next entry's pull), and that DMA hits "a bank-B pull is already outstanding" -> error bit -> `PCIeDMAC transfer fail`. The later `READ_RESP` then raised a second done for a DMA that had already completed. So the 4 failures were produced by the model completing bank B early, not by the guest queueing two DMAs [I, from the driver's serialisation plus the log order; the early completion is directly visible in the E9395 log]. The existing pull-valid dst reuse is consistent: pulls 1 and 2 of this run both land in `0x4081FD140` (section 3.1), a buffer reused only because the guest believes each DMA is finished.

## 2. Contract change (AP machine `sony-a6700.c`, default off)

New machine property **`cp-link-pull-defer`** (bool, default off; **valid only with `cp-link-pull`**: with `cp-link` bound and `cp-link-pull` off it exits with "cp-link-pull-defer=on requires cp-link-pull=on"). It replaces the task's proposed `cp-link-pull-queue`: a queue was refuted by the driver (section 1).

- When on, a bank-B pull that was validated by the cp-link-pull descriptor rule (`s->pull_valid`) leaves the issue write **without** setting `status[1]`, the pending bit or INTID 198. The log line is `a6700-pull: QUEUED id N: bank B done bit Q withheld until READ_RESP`.
- The existing `a6700_pciedma_link_read_resp` already copies the bytes into AP DRAM first and then calls `a6700_pciedma_complete(s, 1, BIT(q))`, and on a refused `READ_RESP` sets `BIT(16+q)`. That is now the only done/error event of the pull. `a6700-pull: REQUEST` (issued) and `a6700-pull: DONE ... sha256 ...` (completed) are the existing lines, so each pull logs queued, issued (REQUEST) and DONE with the SHA-256.
- Issue-time refusals and READ_REQ failures still set the error bit at the issue write. CP pool / CP ring page pulls (E9226) and bank A are untouched.
- Flag off: `pull_defer` is false, `pull_defer_issue` is never set, and the added branch in `a6700_pciedma_issue` is skipped, so the code path is the E9395 path [I, by construction; no flag-off run was made in this session, see section 5].

Diff summary (`emulators/qemu-a6700/hw/arm/sony-a6700.c`, six local hunks, nothing else touched): machine field `cp_link_pull_defer`; `A6700Pciedma` fields `pull_defer`, `pull_defer_issue`; one `if (s->pull_defer) s->pull_defer_issue = true;` at the end of the validated-pull branch of `a6700_pciedma_link_issue`; the early-return block in `a6700_pciedma_issue` before the status/pending write; getter/setter and `object_class_property_add_bool` + description; the realize wiring with the `cp-link-pull` requirement. Another agent edits the same file (vmstate); the working tree diff stat includes their hunks.

Python side unchanged. Focused tests `tests.test_a6700_link_harness`, `tests.test_a6700_cp_link_transport`, `tests.test_a6700_link_backend`: OK. No new unit test (C-only rule; a Python twin is excluded by `emulators/qemu-a6700/AGENTS.md` section 6); the receipt below is the test.

## 3. Inputs, build, run [O]

| Item | Identity |
| --- | --- |
| Build | `~/qemu-a6700-build/m5b` (new dir, `m5` and `rc5` untouched), `build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/m5b`, working tree of 2026-12-02. `strings` shows `cp-link-pull-defer` (3) and `withheld until READ_RESP` (1). |
| Binary | `~/qemu-a6700-build/bins/m5b-9fab9752/qemu-system-aarch64`, SHA-256 `9fab97526fea551fd06691fc75271e5b75bbb2dbeeaf28f199533bd6f9d0bf65` (immutable copy; the run used it) |
| Recipe | the E9395 `m5-p1` recipe (config E via `--cp-extra`, lockstep 1000 us, `cp-link-bell=on`, `cp-link-pull=on`, runctl `--budget 16 --idle 0`, AP `--log-level summary`, logs compressed) plus `cp-link-pull-defer=on` |
| Receipts (git-ignored) | `artifacts/a6700-boot/m5b-d1` (the run in this record), `m5b-q1` (failed receipt, below) |

- `m5b-q1` (same recipe) was **killed by the tooling's 10 minute background limit at epoch about 15059 of 16000** (harness verdict `error: the link ended without a runctl verdict`). It is a failed receipt, not a model result, and is preserved unread for claims. The run took about 633 s wall.
- `m5b-d1` was started with a long limit and ended at its guest budget on both machines: verdict **budget** (AP icount 7,951,339,432 at guest 16.000 s, pc `0xffffff80082c755c`), harness verdict **pass** (all checks, `failures []`, no `no-dma-fail` failure), 15,999 epochs, skew 0 at every boundary, timebase `errors []`.

### 3.1 Results [O]

| Metric | E9395 `m5-p1` (flag-off, defer absent) | `m5b-d1` (`cp-link-pull-defer=on`) |
| --- | --- | --- |
| Pulls completed (`a6700-pull: DONE`) | 5 | **11** |
| QUEUED lines | n/a | 11 |
| `link REFUSE` lines | 4 (paired pulls) | **0** |
| Guest `PCIeDMAC transfer fail` (uart0) | 4 | **0** |
| CP READ_REQ frames (CP log) / READ_RESP | 5 / 5 | **11 / 11** (bridge `reads` 11 each way) |
| AP receive head (page 0 tracker) | 0 -> 9, tail 21 | **0 -> 11**, tail 22 |
| CP -> AP doorbells | 0 | **0** (bridge `bells cp->ap` 0) |
| AP -> CP doorbells | 24 | 40 |
| `trace_sha256` | `41211d878dfc0aa7...` | `a7ba6ffec951ff24b5c5632a2a0eac19591849e7a7652724018abdd869b8785f` |
| `timebase-samples.jsonl` sha256 | equal to its twin | `a7ba6ffec951ff24b5c5632a2a0eac19591849e7a7652724018abdd869b8785f` (15,999 rows) |
| AP `uart0.log` sha256 | equal to its twin | `c63d226a053c411af06f2214a0bac65be681e1083b49464484267247d05d3d15` |

Cross events: `link-first-cp-read-req` and `link-first-cp-reply-in-ap-bank` at epoch 5053 (as E9395). Pulls (CP address, length, AP dst, SHA-256 of the CP bytes), all `exact` matches of recorded descriptors #0..#10:

| # | CP addr | Len | AP dst | SHA-256 (first 16 hex) |
| --- | --- | --- | --- | --- |
| 1 | `0x01E1FEC0` | 0x28 | `0x4081FD140` | `87af7dc90d520ab9` (full: `87af7dc9...0c57`, equals E9395 pull 1) |
| 2 | `0x01E1FE40` | 0x14 | `0x4081FD140` | `3622f04686ec806d` |
| 3 | `0x01C72800` | 0x14 | `0x408052780` | `85ef44bdad2dae63` (equals E9395 pull 2) |
| 4 | `0x01C72780` | 0x14 | `0x408052700` | `e48644a40c7c828e` |
| 5 | `0x01E1FDC0` | 0x14 | `0x4081FD0C0` | `4c4a299460a758de` (equals E9395 pull 3) |
| 6 | `0x01E1FD40` | 0x14 | `0x4081FD040` | `4c4a299460a758de` |
| 7 | `0x01E1FCC0` | 0x14 | `0x4081FCFC0` | `440effaab21ccd61` (equals E9395 pull 4) |
| 8 | `0x01E1FC40` | 0x14 | `0x4081FCF40` | `d453b1ee33878890` |
| 9 | `0x01C72700` | 0x14 | `0x408052680` | `4b6c1125b8881ffe` (equals E9395 pull 5) |
| 10 | `0x01E1F340` | 0x28 | `0x4081FCEC0` | `af42d60b4d1674304` |
| 11 | `0x01E1F1C0` | 0x24 | `0x4081FCEC0` | `7bc8ab7f13e5027d` |

The five pulls that exist in E9395 return the same bytes (same hashes) as there, so deferring the done bit changed when the guest learns of completion, not the CP payloads [O]. The four formerly refused pulls (#2, #4, #6, #8) now return their descriptors' bytes. Full hashes are in `a6700-pull: DONE` lines of `ap/model.log` (sha256 of this log `c1f52d181ac78c9f8ac8e2b7171ff463c8c78b77754e77ad999e93ed4c3fa23e`).

## 4. The new stall point and the condition it waits on [O, I]

- After pull 11 (CP WRITE #25, slot `0x403F82460`), the AP tracker shows `head=11 tail=11` (model log line 403, change 16): the AP's `pcieif_rcv_sequence` found the queue empty, logged "rcv cmpl" and returned [I from the driver, section 1, plus the tracker].
- The CP then publishes descriptors #11..#21 (CP WRITEs #26-#29, #37, #42, #44-#46, #48-#49, lengths `0xD0`, `0x38`) with the AP-side flag word `+0x3CE8` set: `flag=1 head=11 tail=12 ... tail=22` [O]. Nothing consumes them. By 16.000 s: 11 CP entries unconsumed, 0 further bank-B issues, 0 pull-related refusals [O, O-neg for later issues].
- **Condition [I, driver static + tracker]:** the receive thread (`FUN_00101ab0`) is parked in `pcieif_wait_done` / `schedule()` until `pcieif_rcv_int` (`FUN_00100a40`, reached only from IRQ 92 `pcie_ep_int_lo`, GPIO P17.4) sees `page+0x3CE8 != 0` and wakes it. The CP -> AP BELL count is **0** in the bridge counters, so INTID 92 is never raised after the AP drained its queue. The first 11 entries were consumed in one wake because new entries arrived while the loop was still running; later entries arrive after the empty exit. The flag is set (`flag=1`) but the rising edge that would raise the IRQ never comes [I]. [U]: the receive thread's actual state was not observed (no gdb or sampling; observer-free run).
- This is the E9407 Q2 observation (the CP model has no outbound CP -> AP bell); it is being handled by another agent (E9410 reports the CP BELL and a further stop). Not implemented here.

## 5. Limits and repeatability

- **Not repeated** (owner run-minimization order): one flag-on run; no second flag-on run and no flag-off control were made in this session. The flag-off behaviour is E9395 `m5-c1` (head 0, one refusal, pass) and `m5-p1/p2` (5 pulls, 4 refusals), and byte-identity with the flag off is by code construction [I], not measured on m5b.
- The task asked for 2 queue-on runs plus 1 control and the property `cp-link-pull-queue`; the driver evidence refuted the queue, and the run count was reduced by the owner.
- [A] descriptor slot layout `u64 addr @+0, u32 len @+8` (unchanged from E9395, 11/11 exact matches now).
- The mechanism "guest moved on because the done bit rose at issue" is [I]: it fits the driver serialisation and the log order but was not isolated by a flag-only comparison of the same recipe under the old binary (E9395 differs in binary and flags).
- The head count is read from the AP-stub ring tracker (`a6700-cp: ch 0 mode 0 ... head=`), as in E9395.

## 6. Next boundary
The AP receive thread needs a CP -> AP doorbell (INTID 92 via P17.4) for each batch that arrives after its queue empties; the CP model has no outbound BELL (E9407 Q2; E9410 adds an opt-in CP BELL and stops at the AP doorbell hold). Only that boundary is stated; nothing further was fixed.

## 7. Commands
```text
# R=repo root, B=$R/artifacts/a6700-boot ; wrapper = the E9395 recipe with the extra option
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/m5b
mkdir -p ~/qemu-a6700-build/bins/m5b-9fab9752 && cp ~/qemu-a6700-build/m5b/qemu-10.0.0/build/qemu-system-aarch64 ~/qemu-a6700-build/bins/m5b-9fab9752/
QBIN=$HOME/qemu-a6700-build/bins/m5b-9fab9752/qemu-system-aarch64 \
venv/bin/python -m tools.research.a6700_link_harness $B/m5b-d1 --side both --peer protocol \
  --timebase lockstep --quantum-us 1000 \
  --machine-opts "gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,cp-stub=on,pcie-ep=on,pciedma=on,crypt-window-wait=on,cp-link-bell=on,cp-link-pull=on,cp-link-pull-defer=on" \
  --qemu-timeout 900 --cp-extra "<the E9395 --cp-extra string>" --ap-extra "--max-wall 900 --log-level summary" --budget 16 --idle 0
venv/bin/python -m unittest tests.test_a6700_link_harness tests.test_a6700_cp_link_transport tests.test_a6700_link_backend -q
```
Processes: `m5b-q1` was ended by the tool limit (its runner trees were gone afterwards); `m5b-d1` ended at its budget through the harness. After both, `ps` showed no QEMU, runner or harness process of mine.
