# E9862 — Static re-check of the F31-H28/H31 "every firmware route is dead, the peer is external" conclusion: the SIO channel semaphore 0x74007F is held by the unfinished boot transfer of task 0x9A, so the missing piece is the CP SIO controller's transfer completion (INTID 444), not an external vcom peer

**Date:** 2026-12-12 · **Round:** E9862 · **Type:** static re-check plus existing rung/run data (no run, no machine code) · **Repo:** research only

## Question

E9809–E9849 concluded that the display wake chain (F31-H28) and the CP SIO request path (F31-H31) are dead
in every firmware route and that the peer (vcom / sub-micro, SIO completion) is external. Does that
conclusion survive an independent static re-check of each claim (receiver 0x730BBA dead, id-1 wake
one-shot, no SIO consumer, no sender to 0x902804B7, peer external), and what exactly keeps the
id-4 SIO request from completing in co-sim?

## Inputs and tools (identity)

- Image: `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (Ghidra address = file offset + 0x108000).
- Tools: `a6700_refs who/writes`, `a6700_disasm disasm --cp`, `a6700_trace never-ran|who-wrote|mmio --dir <run>/cp/trace`
  (via `a6700-wsl.exe`), `a6700_cp_waits --rung R --all --no-signals`, `a6700-trace qid ... --thumb cpapp-b.bin@0x108000`,
  and three note-local helpers (`dump.py`, `grid.py`, `tbl.py`, plus `semwalk.sh`, an ad-hoc OSAL object walker; see friction F-251).
- Run data (existing, none new): `~/a6700-runs/e9860-m2-keys700-floor-400k/cp/trace` (complete CP trace, total icount 14.41e9, trace starts at icount ~3.87M after boot);
  rungs `e9718-e5000`, `e9718-e10000`, `e9718-e20000`, `e9772c-e36004`, `e9581-e38000`; cold gate logs `gate-e9821-*`, `gate-e9822-xfer-cold`.
- Notes: `artifacts/a6700-boot/analysis/notes/e9862/{verify-f31-routes.md, sio-sem.md, sio-followup.md, scripts/}` (git-ignored).
- Not re-checked: AP rootfs / kernel modules for senders of 0x902804B7 (the documented `qid` automatic image set and `--kernel-callers` were rejected by the built binary).

## Observations

### 1. Which of the five earlier claims hold

| Claim | Verdict | Basis |
|---|---|---|
| 1. receiver 0x730BBA dead, no constructor | negative reproduces; the INFERENCE is refuted | below, obs 2 |
| 2. id-1 wake is one-shot | holds as a store count, but the firmware re-arms DDB itself | obs 6 |
| 3. no SIO consumer | cited negatives reproduce; the conclusion is refuted | obs 3, 4 |
| 4. no constant construction of 0x902804B7 outside the receiver | holds | obs 7 |
| 5. peer is external | partly refuted | obs 8 |

### 2. 0x730BBA is a table-record method, not a dead vcom receiver

- [O-neg] `a6700_refs who 0x730BBA --all`: 0 direct, 0 b.w, 0 movw/movt, 0 ldr-literal, one pointer word `0xD324B4 = 0x730BBB`. `dump.py find 0xD324B0 0xD324B4 0x730BBA`: 0 hits. Reproduced.
- [O] The "vtable farm" 0xD32210..0xD324C0 is not a vtable array. It is a record table with 16-byte records `{fn0, fn1, fn2, u32 count}` and **base 0xD3220C** (record i = 0xD3220C + 16*i; word 0 is the previous record's count). E9812/E9844 searched 0xD32210 / 0xD324B0 and never the base 0xD3220C.
- [O] Four accessors index it through byte table 0xF3209C (row = (arg>>8)&0xFF, stride 14; col = (arg>>16)&0xFF; value = record index): 0x7304F4 (fn0; caller 0x731590 in 0x731466), 0x73051E (fn1; blx at 0x730584; only caller 0x7318CC in 0x731898), 0x73058A (fn2; caller 0x7313A4 in 0x731370), 0x7305F6 (count byte; callers 0x730416, 0x7314A6).
- [O] Record 42 = 0xD324AC `{count 2, 0x73061F, 0x730BBB, 0x73069B}`; byte table 0xF3209C holds 42 at row 26 cols 3..10 and row 5 col 4.
- [O] 0x731898, 0x731466, 0x731370 are display command handlers (vtable 0x10C77DC slots 41, 35, 26). Handler grid (level-1 table 0xD324CC, row stride 20): (DDA=3,DDB=2) id1 -> 0x731898; (3,1) id0 -> 0x731466; (2,3) id1 -> 0x731370; (4,2) id1 -> 0x731F68 (the wake slot). 0x731898 loads ctx [0x16EF8C8]/[0x16EF8C4] and calls 0x73051E, which dispatches to 0x730BBA = Display_Info_Msg_Send + 0x73225C.
- [I] 0x730BBA is a statically initialised attribute-record method reached from a display CA command handler in state (3,2), not a per-received-vcom-frame slot. "No constructor" does not imply dead.
- [O] In e9860 the state (DDA=3,DDB=2) is never reached: no DDA store in the window (DDA stays 4); 0x730DB8, 0x731466, 0x731898 never ran (`a6700_trace never-ran`).
- [I] Path to (3,2): (4,1)/(4,3) id 4 -> 0x731D52 -> GPIO check at 0x731D70 (0xBDB09A(port,bit) == 1) -> (1,0); (1,0) id 0 -> 0x730DB8 (SIO request) -> (3,1); (3,1) id 0 -> 0x731466 writes DDB:=2 (0x731808) -> (3,2); (3,2) id 1 -> 0x731898. It needs the GPIO input to read 1 and CA ids 0/1. [U] who calls 0x730A4E at run time and the GPIO input levels.
- [O] DDA writers (`a6700_refs writes --offset 0xE --width 1 --base-from`, range 0x72F..0x73F): 0x7308F8 (:=4, DDB:=1), 0x730F22 (:=4), 0x730DB8 (:=3, DDB:=1 at 0x730E3A/E), 0x731370 (:=1), 0x731816 (:=2), 0x731898 (:=1), 0x731D12 (:=1), 0x731D52 (:=1 at 0x731D82, DDB:=0).

### 3. A live SIO channel task family exists

- [O] Task records at 0xE9030C, 0xE90334, 0xE9035C, 0xE90384, 0xE903AC, 0xE903D4 (stride 0x28: entry|1, prio 5, stack 0x2000) point to entries 0xBDC4C2/D4/E6/FC/50E/520, each of which sets type 0..5 and calls 0x57996C (string `SYS_EVENT_START`). They are pointer-word-only referents of the same class as the daemon task table 0xE9049C (E9839 pattern), which is why `who` shows no direct callers. Tasks 0x0DB..0x0DE are blocked in `osal_rcv_msg` at the rung (`a6700_cp_waits --rung e9772c-e36004 --all --no-signals`).
- [O] 0x57996C loops on `osal_rcv_msg_tmo` (0x559334) over type-table entry +0xC, copies the 0x40-byte message to ctx 0x19CC894 + type*0x40, calls 0xBDC556 (-> 0x579A8C, which registers the ISR wrappers 0xBDC590.. at 0x579B66.., and 0x579C28 = transfer start), waits on entry +0x8 (0x740084..88) with the default 5000-tick timeout via 0xBDC496, then calls the callback (ctx+0x3C) with status 0 (ok), 3 (0xFFFFFC02 timeout) or 2.
- [O-neg] Constructions of 0x74007F..83: only the type-table words 0xE7EF68.. (plus an unaligned byte match). The table is read data-driven by 0x5795F0/0x57962C, the 0x57996C family, 0xBDC436, 0xBDC56C, 0xBDC68A/0xBDC6B0, so "0 construction sites" does not mean "no consumer".
- [O] 0x579740 `boot_exit_sio` is called from `exit_av_boot` 0x19B128 (pointer word 0xE8E37C): a shutdown path, not a start path. The driver start is job-driven (0xBDC556), not the debug command table, so "pbl_sio_start has no boot caller" is true but irrelevant.

### 4. Type-table layout; +4 and +8 are semaphores

- [O] Type table 0xE7EF64 (stride 0x14, 6 entries 0xDB..0xE0 plus a tail): +0 task id, +4 = 0x74007F..83, +8 = 0x740084..88, +0xC = 0x74001A..1E (message queue), +0x10 = 1. Type 0 = `{0xDB, 0x74007F, 0x740084, 0x74001A, 1}`.
- [I] +4 and +8 are used only with 0xBDC496 -> 0x557028 (wait) and 0x557294 (string `osal_sig_sem`): they are binary semaphores. +4 = channel-available semaphore (waited in the handler 0x5795FC..0x579602 and task 0x579A48..0x579A54; signalled at completion 0xBDC6C4/0x579A54 and on start error 0xBDC57E); +8 = completion semaphore for queued jobs (flag-1 jobs only). A third semaphore 0x7401E1 is a global driver lock.
- **Correction to E9822:** the "outbound queue 0x74007F..83 with no consumer" reading is a mislabel; they are semaphores.

### 5. Semaphore 0x74007F is held from boot by the unfinished first transfer of task 0x9A

- [O] OSAL object layout (0x557028 wait, 0x557294 signal, lookup 0xBCF0E2 with 4-level radix at 0x11DF380, objects allocated lazily and zero-filled): +0x08 u16 = locked flag, +0x0C waiter list, +0x10 owner task id. Semaphores start FREE; there is no create call with an initial count (no init/open site signals +4: 0xBDC424's loop 1 signals only the +8 semaphores, loop 2 acquires them).
- [O] `semwalk.sh` on rungs e9718-e5000, e9718-e10000, e9718-e20000, e9772c-e36004, e9581-e38000: 0x74007F -> object 0x01D15D40 `{+8 = 1, +0x10 = 0x9A}`; 0x740084 -> 0x01D08940 `{+8 = 1, owner 0x10D}`; 0x7401E1 -> 0x01D15E00 all zero. Same values in all five rungs: held since before epoch 5000, never released. Owner 0x9A = entry 0x004AAF3C = `Liro_Start`, the boot task (slp at e5000, dormant at e36004).
- [O] Cold gate log `gate-e9822-xfer-cold` (`pc_gates.log`): two sync sends to 0x740017 from r14 = 0x3E2B93 (fn 0x3E2A40) at icount 169761293 and 169776880, before the id-4 (357410883); messages 0x1E1F518 and 0x1E1F718.
- [O] Rung e9718-e5000, +4 object: held by task 0x9A with a pending waiter `{... task 0x9A, msg 0x01E1F718, qid 0x0074007F}`: Liro_Start itself is blocked waiting for the semaphore it already holds (its second send). At e9718-e10000 the waiter is gone (5000-tick timeout), owner still 0x9A.
- [O] Channel-0 context 0x19CC894 at e5000/e10000 is a copy of the first message (0x1E1F518): +0x20 = 4, +0x28 = 3, +0x2C = 3, +0x34 = 0x00B71B00 (12 MHz), +0x38 = 0x01943B44, **+0x3C = 0x00A47BB9 (callback)**; channel-open flag [0x1A68CF5] = 1. The copy is made at 0x579656..0x57968A just before 0xBDC556.
- [I] The first boot send (type 0, flag 0) acquired +4, was copied and started via 0xBDC556 (the semaphore stays held only when 0xBDC556 takes its success path; its error path releases at 0xBDC57E). The transfer never completed because nothing delivers the completion interrupt (INT_NO_SIO0 = GIC INTID 444 -> ISR 0xBDC364 -> 0xBDC5E6 -> completion signal 0xBDC6C4), so +4 was never released. On hardware that ISR (or `boot_exit_sio` at `exit_av_boot`) releases it.
- [O] e9860, id-4 request: the handler 0x5795C4 was called 13737 times; 13736 take the status-4 exit 0x57961E (other users of service 0x740017). Exactly one call (ic 3983333/37) reaches 0x5795F0; it enters 0xBDC496 at ic 3983343 and returns at ic 358567129 (0x579606/0x579608 x1 each) with 0xFFFFFC02 (timeout, status 3), 354.6M icount later. 0x579656, 0x57962C, 0x579694, 0x57996C, 0xBDC556, 0x579A8C, 0x579C28 never ran in the e9860 window. `a6700_trace mmio --range F1005000-F100A004`: 0 registers.
- **Correction to E9821:** the boot send that times out at epoch ~5348..10326 is the second boot send of task 0x9A (message 0x1E1F718), not the id-4. The id-4 (ic 3.98M in e9860) is a third attempt by another task and waits on a semaphore owned by a task that is already dormant.
- Decision (ii) of `sio-sem.md`: the semaphore starts free and was consumed by the first boot transfer, which never completed.
- [U] Whether 0x579C28 touched MMIO for the first start (no gate on it in any run; the register window was unmodelled when E9821 looked). Deciding observation if challenged: a log-only cold-boot gate on 0x557294 (r0 = 0x74007F, r14), the 0xBDC556 return and the 0x579C28 return.

### 6. Re-arm of DDB and the completion callback

- [O] The id-4 handler 0x731D52 builds a 0x40-byte request at [0x16EF8BC]: +0 type (byte [0x1A177FA], rung 0 = channel 0), +2/+3 = [0x1A177F8]/[0x1A177F9] (4, 2), +4 = 2, +8 u16 = 6, **+0x10 = 0 (flag 0)**, +0x20 = 4, +0x28 = 1, +0x2C = 3, +0x34 = 0x7DE290 (8.25 MHz), +0x38 = 0x16EFCC8 (two descriptors, sizes 0x100/0x80), +0x3C = 0x731C3D (callback), sent by `bl 0xBCFBBC` at 0x731EEA.
- [O] `strb.w r0,[sl,#0xf]` at **0x731F62** in 0x731D52 sets DDB := 2 whenever the sync call returns 0 (also with handler status 3). In e9860 `a6700_trace who-wrote 0x16EFDD8` shows one store, pc 0x731F62, value 2, size 1, at ic 358570445. The failure branch 0x731EEE returns 0xFF without writing DDB. So the firmware re-arms (4,2) itself; **this corrects the F31-H28 prose "cannot produce a second wake"**, and ties the re-arm to H31 (SIO send returning 0).
- [O] Callback 0x731C3C: if status != 0 it logs report 0x21B via 0x72FCC8; in both cases it allocates 20 bytes on queue 0x901502C7 (0x559190), writes byte0 = 1 (CA id 1) and sends (0x558AC4). It never reads the transfer buffer; no consumer branches on RX bytes for this request. The same callback shape (0x730A96, sends CA id 1, logs 0x16 if status != 0) is used by the other display SIO requests built by 0x730DB8 (0x730EB6), 0x731008 (0x7310F8), 0x731466 (0x731754).
- [O] Internal CA-id producers (corrects E9810 "no producer sends CA 0..4"): 0x730304 is the CP-internal CA sender (queue 0x901502C7, byte0 = r0); callers: 0x72FB7C (id 0x10), 0x730718 (id 4, from SyncTask_HS_Main 0x4CDF60), 0x7308A8 (0xF8), 0x730A4E (id 0), 0x730A96 (id 1), 0x732736 (0x31). 0x730A4E is the tail target of record fn 0x730C14 (record 0xD32230 fn1). Liveness of 0x730A96/0x730A4E in co-sim is [U] (not run).

### 7. Constants and senders

- [O-neg] `a6700-trace qid 0x902804B7 --thumb cpapp-b.bin@0x108000 --a64 av-cam.bin@0xffffffc001000000`: one construction site 0x731968 (the receiver 0x731962), none in av-cam.bin.
- [O] 0x73218C has exactly 3 callers: 0x23456A (set_vcom_ptr 0x2343E8, boot one-shot), 0x730BBE (inside 0x730BBA), 0x731F6C (0x731F68); B6 gate byte 0x1A17847 == 1 required.
- [I] Handle-resolved sends (daemon 0x58FFF2) are outside static constant search by construction.

### 8. The vcom region is CP-local; 0xCD09E0 is an address-window table

- [O] E9812 receipt: set_vcom_ptr ran once, all 8 region lookups succeeded, `[0x16EF8D0] = 0x051CC5A0` in CP DRAM. Only the content writer is external; a model needs to write bytes into cp.dram, not a protocol endpoint for the region.
- [O] 0xCD09E0 is a 4-entry table, stride 0x20, u64 start at +0 and u64 size at +0x18: `{0x80000000, 0x7E000000}`, `{0x0, 0x80000000}`, `{0xFE000000, 0x500000}`, `{0xFE800000, 0x500000}`. It is an address-window check on the returned base (set_vcom_ptr 0x234452..0x23446C). **Corrects E9808's "region-id pattern 0x800000xx".**
- [O] 0x2343E8 also checks size >= 0x1A8 (cmp.w r0,#0x1a8 at 0x23443C) and stores `[0x16EF8D0] = size + mapped_base - 0x180` (0x234490..0x234498); a second region (id 0x80000002, +1) goes to [0x16EF8C0]. E9811 states frame = base - 0x180; the code adds size: discrepancy [U] (the E9812 receipt value 0x051CC5A0 stands as observation).
- The vcom frame content stays [U].

### 9. Register-level contract of the SIO controller (static)

Channel base B = 0xF1005000 + ch*0x1000 (ch = type 0..5), INTID = 0x1BC + ch (444..449, 0x579C28 enables via 0x5D8C0C; ISR 0xBDC364 PERI sio).
- [O] Window: control registers B+0x00..0x4C; shared data RAM B+0x100.. (up to 0x100 bytes; size limit table 0xE7EF34 = 0x100 per channel). TX 0xBDBDFA copies len/4 little-endian words into B+0x100+4*i and the 1..3 tail bytes as one word; RX 0xBDBEB2 reads the same window back (full-duplex shift buffer). No FIFO register, no DMA on this path.
- [O] B+0x08 := 0 (0xBDBF32); B+0x10 := value (1 = interrupt enable, 0xBDC0B0). Config 0xBDBB62: B+0x4C = cfg[0x28]; B+0x00 = cfg bits; B+0x04 mode bits (0xBDBCB4: bits [29:28] = cfg[0], ctx+0x2C = 3 for the id-4); B+0x08 = length byte << 24; B+0x0C = 0xFF000000 + (count << 24); B+0x14 = div << 24, B+0x18 = div << 16; B+0x1C..B+0x38 timing words.
- [O] Clock master: 0xBDBFFA computes divisor = ceil(47,000,000 / (2*Hz)) (movw/movt 0x2DC6C00 at 0xBDC058, udiv 0xBDC064), stored as u16 (minus 1) into B+0x14/+0x18. The CP generates the clock; chip-select/latch is a CP GPIO output (0xBDB082/0xBDB08E, port ctx+2 = 4, bit ctx+3 = 2 in the rung). (`sio-followup.md` §2 called clock mastering [U]; `sio-sem.md` §5 decodes it from 0xBDBFFA. The later, more specific note wins.)
- [O] Bits: start = B+0x00 bit 29 (0xBDBD6C; cleared by 0xBDBD8C), acks bit 31 (0xBDBF4E) and bit 30 (0xBDBF6E), bit 27 toggle (0xBDBF8E); busy = bit 29, error = bit 25 (0xBDBDAC/0xBDBDC8).
- [O] Block loop: ctx+4 = block count, ctx+5 = current block; ISR 0xBDC5E6 increments ctx+5 (0xBDC63E), runs RX (0xBDC2D6) when ctx+0x2C is 1, 3 or 5, and at ctx+5 >= ctx+4 finishes (0xBDC66A): CS deassert via GPIO, cleanup 0xBDC532, signal +4, callback(ctx+0x3C, status = [ctx+1]); else next block via 0x579C28. Status path 0xBDBDC8: bit 25 -> error -> ack bit 30; bit 29 -> read B+0x04 (bit 31 plus a two-bit result); else no event.
- [U] Which status bit means "block done" for the ISR (0xBDBDC8), the remaining bit meanings of B+0x00/B+0x04, the clock source of the 47 MHz constant (taken as given), and the idle levels of the GPIO inputs read at the head of 0x731D52. RX idle value is [A]: nothing branches on RX for the id-4.

## Assumptions

- [A] Address-to-name equivalences follow the pinned `cpapp-b.bin` (Ghidra offset 0x108000).
- [A] "Rung" states stand for the co-sim boot window; the rungs carry state, not call history, so negative claims about calls before the trace window use the cold gate logs only.
- [A] The e9860 trace window starts after boot (ic ~3.87M); functions entered earlier (0xBDC424, 0xBDC4C2.. task entries) show "never ran" in it without being dead.

## Failures and gaps

- `a6700-trace qid --kernel-callers` and `--no-auto` were rejected by the built binary; the AP rootfs and kernel modules were not re-checked for senders of 0x902804B7.
- No gate on 0x557294, 0xBDC556 or 0x579C28 exists in any run (grep of every `cp/gates.effective.txt`): the first-transfer account in obs 5 is [I] from rung state, not a call trace.
- `a6700_trace never-ran` cannot tell "entered before the trace window" from "never ran"; the claims above that rely on it name the window.

## Repeatability

Each [O] line names its command or address; the semaphore walk is `notes/e9862/scripts/semwalk.sh RUNG ID...` against the five named rungs; run data is the unchanged e9860 receipt. No run was made for this record.

## Next boundary

The missing piece is the **CP SIO controller's transfer completion**: a firmware-derived model of the SIO window at 0xF1005000 + ch*0x1000 that, once a transfer is started (B+0x00 bit 29), raises INTID 444+ch with the "block done" status the ISR 0xBDBDC8 decodes, so the boot transfer of task 0x9A completes, semaphore 0x74007F is released and the id-4 request can acquire it. The model is being specified separately (its record will be E9865). The open [U] it must settle: the block-done status bit, the remaining B+0x00/B+0x04 bits, and the first-start MMIO access. The vcom peer is not the next step. This record decides no frontier row; F31-H28, H31 stay open.
