# E9422 - ILCE-6700 M6 (static, from the m5e-r2 receipts): `cmd=0x300` is the DesignWare eDMA linked-list start word, not an IPC command; the 101 AP sends are 46 receive-acks + 55 AP request rows; the real CP takes every AP request through ISR -> ring scan -> payload pull, but the CP DMAC model aborts all 55 payload pulls (AP DRAM source is outside the peer ring pages), the firmware ignores the pull status and the link has no CP->AP read path, so no AP request body ever reaches a CP service

Date: 2026-12-02. Scope: static analysis of the E9412 receipts (`artifacts/a6700-boot/m5e-r2`, run of record; `m5e-r1` truncated receipt, not used for any count), the AP and CP model sources, the GPL `pciedma` driver and `cpapp-b.bin` (Capstone through `tools.research.a6700_disasm`, VA = file offset + `0x108000`). No QEMU, no build, no C edit, no commit. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Builds on E9412, E9239 (CP DMAC contract), E9395 (AP pull), E9406, E9404, E9414-E9419. Claims C1136-C1140. Corrects the reading "the AP traffic is one cycle (208-byte descriptor pull + cmd 0x300 send), no other command" of E9412 section 3 / C1132.

## 0. Answer

| Q | Answer |
| --- | --- |
| Q1 What is `cmd=0x300`? | **[O]** The value the GPL eDMA driver writes to `DMA_CTRL1` to start a linked-list transfer: `DMA_CTRL1_LLE (0x200) | DMA_CTRL1_CCS (0x100)` in `dma_start()` (`drivers/misc/pciedma/pcie_dma.c:116`, `regs.h:76-77`, built into vmlinux). The model log prints it for every bank-A transfer (`sony-a6700.c:13011`), so it is the same for every send. It is not an IPC message id, and the AP is not retrying one command 101 times. **[O]** The 101 bank-A sends are two kinds of rows, written by the AP `pcie-if` send path (closed `pcie-if.ko` over the GPL `pciedma` driver; the requests start in appFw `osal_snd_msg`, E9416): **46 receive-acks** (the AP writes the CP's own descriptor back into the CP LOW window with byte +20 = 0 after it pulled the payload; one per pull, 46 pulls) and **55 AP request rows** (new descriptors with an AP DRAM payload address and flag +20 = 1). The AP expects a CP reply row for each request whose `src` is a reply queue (section 2). |
| Q2 What does the AP-only stub do? | **[O]** In AP-only runs (E9404, `h28-base-opts.txt`) the `cp-peer` stub (stage 3) reads each AP request body **directly from AP DRAM** and answers it under about 45 opt-in reply contracts (`cp-opt-reply`, `cp-capid*-reply`, `cp-seq-reply`, `cp-dmm-reply`, `cp-osd-reply`, `cp-icdt-reply`, `cp-adf-*`, `cp-vdf-timecode`, ...). It also retires the AP's receive-acks ("absorbed AP receive-ack", E9414). **[I]** These replies are labelled stand-ins: each is matched fail-closed on decoded words, but its payload is model-produced, not a CP reply. That is a fidelity limit of the AP-only path, accepted as a probe. It does not model a real CP behaviour. What the stub does do faithfully is consume the row, and the co-sim cannot do that (Q3). In co-sim the stub is a read-only observer (`stub enabled (read-only observer, handshake pulses only)`), and its "unmodelled request" lines in `m5e-r2` are CP-written descriptors misread as AP requests, so they are not evidence. |
| Q3 What does the real CP do? | **[O]** The CP **does** run its inbound path for every AP request: AP BELL -> INTID 290 (102 bells) -> ring scan -> receive path `0x55F702` (`0x559190` allocates the destination message buffer) -> payload pull `0x55F77A bl 0xBD2288` (mode 0 = bank B, src = the 64-bit `desc+0x00` packed at `0x55F738..0x55F772`) -> receive-ack write-back (bank A into the AP page-0 LOW window) -> CP doorbell P18.3. **[O] All 55 bank-B pulls are aborted by the CP DMAC model**: `abort bank B q 0: entry 0 src 0x4081ff5c0 is not the peer page set 0x8_03f80000..0x8_03ffffff; no copy performed` (55 lines = 55 AP requests; the sources are the AP DRAM payload addresses of the requests, high word 4). **[O]** The firmware does not check the pull: `0xBD2288` returns the unlock result of `0xBD2E64` after the wait `0xBD2CFA` on `0x019CA558`, and the caller overwrites `r0` at `0x55F780` without testing it. The CP then acks and posts the message as if the payload were there. **[O-neg]** The CP never sends a `READ_REQ` (0 in `cp/stderr.log`), and the link cannot carry one: the harness refuses any CP `READ_REQ` ("the CP endpoint sends no READ_REQ (E9254 section 2)", `a6700_link_harness.py:1281`), and the AP endpoint serves no read of AP DRAM. **Exact failure point: the missing CP -> AP payload read path** (CP DMAC bank B with a peer source outside the four ring pages, plus the link and AP-side server for it). It is a model/transport gap, found before any CP precondition (`ADAM_READY`, E9409/E9398 gate G2 code 5) or init-stage question can be tested. Every AP request reaches a CP service, if it reaches one at all, with an unfilled buffer [I], so no service can answer. The 0 hits on `0x19952c`/`0x66a68a` follow: `0x033f` is never sent because the AP stops earlier [I]. |
| Q4 Minimal next step | An opt-in **CP->AP payload pull** on both machines (section 4): the CP DMAC model defers a bank-B list whose source equals the payload address of a descriptor the AP itself published into the CP ring, sends one `READ_REQ` (new space `AP_DRAM`, or `AP` with an AP DRAM PA) over the link, and completes the list (copy, then status bit and INTID 403) on `READ_RESP`. The bridge forwards CP `READ_REQ` to the AP. The AP endpoint answers only exact `(addr, len)` matches of its own published request descriptors, from AP DRAM. **One co-sim run can verify it** (pass signatures in section 4). The CP reply contents after that are the first real test of the CP preconditions (`ADAM_BOOT` vs `ADAM_READY`). |

## 1. Inputs [O]

| Item | Identity |
| --- | --- |
| Run receipts | `artifacts/a6700-boot/m5e-r2/ap/model.log` (1,109 lines), `cp/stderr.log` (2,050,455 bytes), `harness.json`; QEMU `bins/m5e-b5456b02` SHA-256 `b5456b02...588d` (E9412) |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` `61b7fe5c...`, base `0x108000` (Ghidra `cpapp-b.bin`, ARM:LE:32:v7; its disassembler decodes this range as ARM, so the Thumb decode below is from `a6700_disasm --arch thumb`) |
| AP kernel source | `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/misc/pciedma/pcie_dma.c`, `regs.h` |
| Model sources (working tree) | `emulators/qemu-a6700/hw/arm/sony-a6700.c` (bank-A link route, line 12960-13020), `sony-a6700-cp.c` (`cp_dmac_peer_off` 1574-1587, `cp_dmac_plan` 1599-1700, link header 1962-1990) |
| Map query | `knowledge_map query 0x300`: no a6700 claim names `0x300` as a message id. The hits are L3/other areas. |

## 2. The 101 AP->CP rows decoded [O]

Every inbound CP `WRITE` (space CP_RING) carries a 32-byte slot `{u64 addr +0, u32 len +8, u32 dst +12, u32 src +16, u8 flag +20}` (layout as E9395 [A], consistent for all 101). Split by `addr`:

| Kind | Count | CP ring target | addr | flag +20 | Meaning |
| --- | ---: | --- | --- | --- | --- |
| receive-ack | 46 | page 0, `0x03F80020..` | CP DRAM (`0x01E1xxxx`, `0x01C7xxxx`), equal to the CP descriptor the AP pulled | 0 | the AP returns a CP->AP descriptor after its pull (46 pulls = 46 acks) |
| AP request | 55 | page 1, `0x03F82020..0x03F83040` | AP DRAM `0x4_081Fxxxx` | 1 | an AP->CP message whose body the CP must pull |

The 55 AP requests by `(dst, len, src)`:

| n | dst | len | src | note |
| ---: | --- | ---: | --- | --- |
| 24 | `0x92b4086f` | 1504 | `0x00a1e057` (1 x `0x92b4086f`) | periodic 1504-byte stream (as E9414) |
| 17 | `0x9092083f` | 8, 16, 20, 36, 40, 44 | `0x80920021` | reply qid in `src` [I: reply expected] |
| 3 | `0x92a208fc` | 96 | `0xa5a5a5a5` | no reply qid (send-only) [I] |
| 2 | `0x928708f7` | 16 | `0x80920021`, `0x82c408ae` | reply qids |
| 2 | `0x9101085c` | 8, 16 | `0x807b002b` | reply qid |
| 1 each | `0x902808ad` (36), `0x90280964` (16), `0x92a007ec` (56), `0x916c0738` (16, src `0x807c0038`), `0x92f00962` (4, src `0x830a097d`), `0x912503d0` (8, src `0x811d619d`) | | | |

**[O]** The first AP request is CP inbound `WRITE #10` (`0x3f82020`, addr `0x4081ff5c0`, len `0x60`, dst `0x92a208fc`). The first bank-B abort follows it at CP guest time ~5.08 s (`cp/stderr.log` line 2986, last PC sample before it `t_ns=5083000000`). The CP's receive-ack for it is CP `WRITE #10` to AP page 0 (`0x403f80020`). The AP pull model logs it as "announces addr 0x4081ff5c0 len 0x60: not a pullable descriptor, not recorded" (55 such lines = 55 CP acks of AP requests).

## 3. CP inbound path, static [O unless marked]

Per AP request, in this order in `cp/stderr.log`: `BELL ch 0 -> INTID 290` -> `kick/control 0x300/issue bank B q 0 pc=0x00bd2f5e` -> `abort bank B ... status 0x00010000, INTID 403 line 1` -> ISR clear at `pc=0x00560d74` -> `issue bank A` with three copies (`0x03f82020 -> shadow 0x00020`, `0x03f83ce4 -> 0x00004`, `0x03f83ce0 -> 0x01ce8`) -> `WRITE #n to the peer` -> `CP doorbell P18.3`.

| Address | Instruction(s) | Reading |
| --- | --- | --- |
| `0x55F702` | `bl 0x559190` (qid `[sp+0x64]`, `&buf`, len `r8`, 1); `bne.w 0x55FCEA` on failure | allocate the destination message buffer (the CP send core, `len <= 0x1000` at `0x5591AE`, E9239) [I for the name] |
| `0x55F738..0x55F772` | byte loads from `fp`, packed into `r2:r3` | the 64-bit payload address `desc+0x00` (E9239 5.3) |
| `0x55F77A` | `movs r1,#0; bl 0xBD2288` | mode 0 = bank B pull, peer `src` = that address, local `dst` = the buffer |
| `0x55F77E..0x55F780` | `ldr r4,[sp,#0x60]; mov.w r0,#0xf000` | **`r0` (the pull result) is overwritten without a test** |
| `0xBD2288` | lock `0x019CA564` (`0xBD2E5E`), list build `0xBD21A8`, wait `0xBD2CFA(0x019CA558)`, unlock `0xBD2E64`, return | the wrapper returns no DMA status: the wait object is signalled by the ISR on done **or** abort (E9239 2.2) |
| `0x55F84A..0x55F8C8` | cache op `0x5FA17C(sb, r8)`, `0xBD2E6C`/`0xBD2E8C`, `0x558AC4(qid)` | post-pull cache handling and delivery to the queue named by `dst` [I; not decoded further] |

**[I]** On hardware a pull abort does not happen in normal operation, so the firmware has no error branch. In the model, every AP request is delivered with an unfilled buffer (whatever `0x559190` returned), and the receive-ack makes the AP free its slot. The AP's ring therefore keeps moving (E9412 head 12 -> 35), but no request content ever arrives. **[U]** What each CP service does with a garbage body (ignore, error reply, or wrong action). There is no CP reply row with an AP reply qid among the 46 CP->AP descriptors: their dsts are `0x811006e9`, `0x807a0020`, `0x82cd08e0`, `0x80920871` (208 bytes, repeated), `0x809208fd` [O]. Whether `0x80920871` is a DMM-family reply is [U].

**Address note [O/A].** The CP firmware uses the AP's descriptor address verbatim as the DMA source (`0x4_081Fxxxx`, high word 4). The ring pages it addresses as `0x8_03F8xxxx` (high word 8, E9239 C15). The real outbound translation of a high-word-4 operand is not decoded [U]. E9239 only assumed `0x8_03F8xxxx -> 0x4_03F8xxxx` [A]. The contract below avoids any translation guess: it accepts the operand only when it equals, byte for byte, a payload address the AP itself published.

**Not the blocker here.** The AP doorbell, CP ISR, ring scan and CP receive-ack all ran (102 bells, 55 bank-B issues, 101 CP acks/announcements) [O]. So "CP init stage not reached" and "ISR not running" are refuted for the receive path. `ADAM_BOOT` vs `ADAM_READY` (E9409) cannot be judged until a service sees a real body.

## 4. Minimal next step (spec, not implemented)

Opt-in on both machines, default off, flag-off byte-identical, ACK-only/fail-closed in the sense of `emulators/qemu-a6700/AGENTS.md` section 3. Name proposal: CP `cp-link-peer-pull`, AP `cp-link-serve-pull`.

1. **CP DMAC (`sony-a6700-cp.c`, `cp_dmac_plan` bank B):** when `cp_dmac_peer_off(src)` fails and the flag is on, accept a 1-entry kind-9 list only if `src` and `len` equal `{u64 +0, u32 +8}` of an AP request slot that the link applied into CP ring page 1..3 (`0x03F82020..`, flag `+20 == 1`). Record the slots from inbound CP_RING WRITEs (mirror of the AP's E9395 descriptor record, 64 entries). Then send `READ_REQ {space AP_DRAM (new value 3), PA = src, len}` and **withhold** the bank-B done bit and INTID 403 until `READ_RESP`. On `READ_RESP` status 0, copy into `dst` (CP DRAM, the existing protected-range check applies), then set bit `q` of `+0xA0` and raise INTID 403. On refusal, set abort bit `16+q` as today. One outstanding pull. The guest waits on `0x019CA558` (signalled by the ISR), so a deferred completion matches the firmware's synchronous wrapper [I].
2. **Bridge (`a6700_link_harness.py`):** forward a CP `READ_REQ` with space `AP_DRAM` to the AP and the AP `READ_RESP` back (today: refuse). Add `AP_DRAM` to `a6700_link.py`'s `Space`.
3. **AP endpoint (`sony-a6700.c`):** serve `READ_REQ AP_DRAM` from AP DRAM only for an exact `(addr, len)` of a slot that the AP itself sent through the bank-A link route into a CP page-1 slot (record it in the A4 branch, which already reads the slot). Anything else gets `READ_RESP` with a non-zero status and a log line. The AP produces no bytes beyond its own DRAM.
4. **Pass signatures (one co-sim run, same E9412 recipe plus the two flags):** 0 `abort bank B` lines; CP `READ_REQ` count = AP request count, all status 0; the CP dispatcher gates fire (add `0x55F77E`, `0x19952c`; `0x66a68a` only if `0x033f` is sent); CP->AP descriptors whose `dst` is an AP reply qid (`0x80920021`, `0x807b002b`, ...); then AP G2 or the first CP error reply. A remaining stop after that is the CP precondition question (E9409).

**Snapshots (E9413 pair rungs).** A rung "past the handshake" from the existing recipe cannot serve this run [I]. (a) The rung identity binds the machine options, and both new flags change them (E9414 section 2: options are compared strictly and live in the saved device state). (b) Any rung after CP guest ~5.08 s already holds CP state that consumed AP requests with unfilled buffers (first abort at line 2986), so it would carry the defect. The usable rung is one built **with the new flags**, at a quiescent boundary after the HELLO/handshake windows and **before the first AP request** (AP `WRITE #10`, guest ~5.05 s). The quiescence rule of `a6700_cosim_snapshot.py` (no outstanding READ_REQ) must then also cover a deferred CP pull [A: the module checks only the AP pull today]. Building that rung costs one cold co-sim to ~5 s. The verification run itself must run past 5.08 s anyway, so for a single verifying run a cold start is no worse [I].

## 5. Limits

- Static only, from one run's logs. No new run, no gdb, no PC sampling beyond what `m5e-r2` holds.
- The slot layout `{addr, len, dst, src, flag}` is the E9395 assumption [A], consistent for all 101 rows here.
- The delivery path after the pull (`0x55F84A..`) and the services behind dsts `0x9092083f`, `0x92a208fc`, `0x928708f7`, `0x9101085c` are not decoded [U]. Which of the 55 requests gates the AP's G2 is [U]. The fix delivers all of them, so the choice does not change the next step.
- `docs/a6700-cp/FINDINGS.md` does not exist at the time of writing, so only `INVENTORY.md` rows C6 and C10 were updated.

## 6. Commands

```text
grep "WRITE #.* space CP_RING" artifacts/a6700-boot/m5e-r2/cp/stderr.log   # 101 inbound rows, decoded with a short python3 one-liner (section 2)
grep -c "abort bank B" artifacts/a6700-boot/m5e-r2/cp/stderr.log            # 55
grep -c "not a pullable descriptor" artifacts/a6700-boot/m5e-r2/ap/model.log # 55
grep -c "READ_REQ id .* -> READ_RESP" artifacts/a6700-boot/m5e-r2/cp/stderr.log ; # AP->CP reads only; 0 CP-originated READ_REQ
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr 0x55F6D0 --count 26
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr 0x55F72C --count 70
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch thumb --space vaddr --addr 0xBD2288 --count 80
grep -n "DMA_CTRL1" artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/misc/pciedma/{pcie_dma.c,regs.h}
```
