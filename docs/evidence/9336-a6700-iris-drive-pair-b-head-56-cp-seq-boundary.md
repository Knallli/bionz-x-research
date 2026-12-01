# E9336 - the head-55 pid 0x4028 (iris drive) row is send-only: exact pair B is acked and the boot stops at head 56 on a cp-seq row

Date: 2026-12-01. Scope: frontier F12 after E9333 (head 55, pid 0x4028, w1 0x8000001b, refused).
One source change to `emulators/qemu-a6700/hw/arm/sony-a6700.c` (the 0x4028 row takes a second exact
sequence word `w1_alt`), one test file, one QEMU binary, one observer-free `tools.research.a6700_run`
run. Read-only Ghidra on `/appFw.so` (instance `a6700-appfw-full`, port 8090). No camera, USB, SD,
`/dev/mem`, service mode or firmware write. Focused tests only. Not pushed.

Labels: **[O]** observed (source line, Ghidra address, model.log line, hash); **[I]** inference from
[O]; **[A]** assumption; **[U]** unknown.

## 1. Question

1. Does the sender of the pid 0x4028 row (`FUN_035f5f78`, set_iris_drive) send and then wait for, or
   read, a CP answer? If it does, an ACK-only act would be a claim the guest does not need.
2. Does the head-55 row (w1 0x8000001b) match the shape that the existing `cp-adf-img4028` opt-in
   (w1 0x80000007) accepts, so that it is the same claim?
3. Where does the boot stop once the row is handled, and is the next row in the same sender family?

## 2. Counter-observation: what the img4028 opt-in matches [O]

* `cp-adf-img4028` is row 3 of `a6700_cp_img_queue_rows[]` (E9310). Its matcher pins dst 0x90030001,
  len 16, src 0x80020002, `05 00 28 40` (pid 0x4028), w1 (`+0x04`) = 0x80000007, w2 = 0, w3 = 0.
  The live body is `05 00 28 40 07 00 00 80 00 00 00 00 00 00 00 00`.
* The E9310 reasoning for ACK-only is the send-only test (section 2 of E9310, criteria table): the
  reply buffer and reply length passed to `execute_infra_cmd_i` are NULL/0, no future or pid key is
  registered, the sender never reads an answer, the caller ignores the output word, the CP publishes no
  reply, and the only effect on the AP boot path is the transport ack.
* Head 55 of r29-on: `05 00 28 40 1b 00 00 80 00 00 00 00 00 00 00 00`, i.e. the same encoder output
  with in[0] = 0x8000001b, in[1] = 0, in[2] = 1 (zero tail). Only the sequence word differs. The
  **shape and claim class are the existing img4028 claim**, so the question is only whether that
  sender reads anything back for this word (question 1).

## 3. Ghidra decode of the sender (read-only) [O]

Instance `a6700-appfw-full` (project `a6700-appfw-full`, pid 23210), program `/appFw.so`; no save,
close or rename was issued.

`FUN_035f5f78` (`disassemble_function 0x035f5f78`, 77 instructions):

| step | instructions | meaning [I] |
|---|---|---|
| 0x035f5f8c-0x035f5fa0 | `ldr w1,[x0]`; `ldp w1,w0,[x0,#4]` | `in[0]` (the sequence word) is stored at body `+0x04`; `in[1]` in w1, `in[2]` in w0 |
| 0x035f5f94-0x035f5fb0 | `strb 5 @+0x00`; `strh 0x4028 @+0x02`; `strb w1 @+0x08` | body header `05 00 28 40`, `+0x08 = in[1] & 0xff` |
| 0x035f5fb4-0x035f5fbc | `cbz w0`; `cmp w0,#1`; `b.eq 0x035f6060` | `in[2]` selects the layout: 0 sets `+0x09 = 2` and `+0x0c = u16 in[1]`; 1 keeps the bytes; above 1 runs an assert path (`usleep` and print) and then the layout-1 send |
| 0x035f6060-0x035f6070 | trace helper `0x0371766c(pid, body+8)` | a trace-frame write, not a body packer (as E9310 section 3) |
| 0x035f6078-0x035f608c | `w0 = 0x90030001`; `x1 = body`; `x2 = 0x10`; `w3 = 0`; `x4 = 0`; `x5 = 0` | the send: queue 0x90030001, 16 B, NULL reply buffer, reply length 0 |
| 0x035f6090 | `bl 0x035f2360` | `FUN_035f2360(qid, body, 16, 0, 0, 0)` |
| 0x035f609c | `str wzr,[x23]` | `*out = 0` unconditionally, after the send |
| 0x035f60a4-0x035f60a8 | epilogue, `ret` | nothing after the send reads CP state |

`FUN_035f2360` (`disassemble_function 0x035f2360`, 169 instructions) with x4 (reply buffer) = 0:

* `0x035f2418 cbz x22, 0x035f24d8`: with a NULL reply buffer the whole pending-reply block
  (`0x035f241c..0x035f24d4`, the map insert of a node keyed by `w3`, the reply pointer and the lock)
  is **skipped**. So no pending entry, no future and no key is created [O].
* `0x035f24d8-0x035f24ec`: `0x03660190(body, len, qid, 0x80020002)` builds the message with src
  0x80020002 [I] (the `movk w3,#0x8002` source constant).
* `0x035f2508-0x035f2510`: `0x0186b660(qid)`, then `cbz w0` skips the assert block at `0x035f2514`
  (line 0xbce). No reply path follows (`0x035f25a0 cbz x22` skips `0x0186cde0`) [O].

Caller: `FUN_0359b244` (`disassemble_function 0x0359b244`, 16 instructions) takes the lock
(`0x03718384`, `0x03718444`), calls `FUN_035f5f78(x0, x1)` and returns **void**; it passes its own
`x0` through as the output pointer. Nothing in the wrapper reads the output word [O]. I did **not**
re-trace the callers above `FUN_0359b244` in this step (E9310 recorded that the lock wrapper is the
only caller it found). **[U]** whether an upstream caller reads the zeroed output word; the output is
a constant 0 either way, so it carries no CP state.

**Answer to question 1 [O]:** the sender is send-only. It never waits for, reads, or stores a CP
answer. No code after the send reads lens or iris state from the CP. The CP side of the row is the
transport ack only. So an ACK-only act is the claim the guest needs, and no reply or state has to be
modelled. The body words mean: sequence word (`in[0]`), `in[1]` (a byte, 0 here), and the in[2] = 1
layout with a zero tail.

## 4. Change [O]

* `emulators/qemu-a6700/hw/arm/sony-a6700.c` (sha256 `1a775e487b799de6ddc5f0ce7bad7b60986aecf7734c239422ba18ced9be7e07`):
  - `A6700CpImgQueueRow` gains `uint32_t w1_alt` (0 = none).
  - Row 3 (PID_SET_IRIS_DRIVE) sets `.w1_alt = 0x8000001bU`; every other row keeps 0.
  - `a6700_cp_img_queue_is_request` accepts `w1 == q->w1 || (q->w1_alt != 0 && w1 == q->w1_alt)`;
    the rest of the matcher (dst, len, src, header, pid, w2, w3 exact) is unchanged.
  - Action and bound are unchanged: LOW ack only, `A6700_CP_IMG_QUEUE_BOUND` (8) per flag, the
    existing named tripwires for a wrong body.
  - The `cp-adf-img4028` property description now names both w1 values.
* `tests/test_a6700_cp_adf_imgqueue.py` (sha256 `5f0c615dca9058897c2960dce1ed8697238fd74be6b6f5ae626c7e6c19cd2f03`):
  `ROWS[3]` gets `w1_alt` and `live_alt` (`050028401b0000800000000000000000`), the Python predicate
  accepts `w1_alt`, and a new test
  `test_iris_pair_b_w1_0x8000001b_is_exact_and_nothing_else` checks the encoder output, the exact
  match, and the refusals for w1 0x8000001a/0x8000001c/0x80000008/0x80000000, a non-zero in[1], and
  an in[2] = 0 marker layout.
* Process (E9332 section 8): `git diff --stat` and `rg -c w1_alt` (3 hits) were checked after the
  edits; `install_machine.sh` was run into `~/qemu-a6700-build/qemu-10.0.0`; `cmp` of the copied file
  with the repo file matched; `strings` of the built binary contains the new description text
  ("E9310/E9334 ... or w1 0x8000001b"), so the run used the final binary.
* Focused tests: `./venv/bin/python -m unittest tests.test_a6700_cp_adf_imgqueue
  tests.test_a6700_cp_adf_img40fb tests.test_a6700_cp_adf_img4084
  tests.test_a6700_cp_adf_svc9004_4037_pair_c tests.test_a6700_cp_adf_img4023_pair_b` -> **68 tests OK**.
  Full suite not run.

## 5. Binary [O]

| binary | sha256 | contents |
|---|---|---|
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10g-img4028b` | `7f1cb042ab92e9e2463da1f7f3088d4fa669dade3f22f9c6a91ae78267dd2d4d` | E9333 binary + the 0x4028 pair B (`w1_alt`) + the new description |

Build: `ninja -j8 qemu-system-aarch64` in `~/qemu-a6700-build/qemu-10.0.0/build` (rc 0, log
`~/qemu-a6700-build/e55-build.log`). The previous binary is
`qemu-system-aarch64-e10f-img40fb54` (sha256 `195d7e06...c1fc`), unchanged.

## 6. Run [O]

Script: `scratchpad/run_e10g.sh`, the r29 flag set (`cp-adf-img4022=on,cp-adf-img4023=on,
cp-adf-img4084=on,cp-adf-img40fb=on` on the E9332 base), emmc `artifacts/a6700-boot/emmc-full-live2.img`,
watcher `head_freeze_watch.py` (freeze 45 s, silence 60 s, min head 20). One guest at a time; the
watcher stopped the run.

| run | binary | result |
|---|---|---|
| `r30-on` | e10g-img4028b | 40fb pair A acked (w1 0x80000017, acks 1/8); 4084 pairs C and D acked; 40fb pair E acked (w1 0x8000001a, acks 2/8, head 54 -> 55); **4028 pair B acked (w1 0x8000001b, row acks 2/8, head 55 -> 56)**; head 56 refused: cp-seq tripwire on queue 0x909A015A; STOP **head 56** (wall 144.1 s, `exit -9` = watcher head-freeze stop, runner rc 0) |

Log lines (`artifacts/a6700-boot/r30-on/model.log`, sha256 `01b8eb8e7bd52538d4e049bb3eac66838af7450c60d8438936ede20c6bd236c7`):

* 707 `img-40fb ack ... w1=0x8000001a ... (img-40fb acks 2/8)` (pair E, as r29).
* 708 `peer ack ch 0 mode 0: dst=0x90030001 len=16 src=0x80020002 w0=0x40280005 w1=0x8000001b status 0
  (acks 118, head 55->56)` and 709 `img-queue ack (PID 0x4028 PID_SET_IRIS_DRIVE, w1=0x8000001b
  w2=0x00000000): send-only PID set consumed, nothing published (row acks 2/8)`.
* 628-629 (same run): the first 4028 row, w1 0x80000007, acked at head 35 -> 36 (row acks 1/8).
* 806 `cp-seq TRIPWIRE ch 0 mode 0 head=56 tail=42 dst=0x909a015a len=12 src=0x81cf6195
  w0=0x01272500 w1=0x0001000c: SEQ 0x909A015A: not the hdmi_set_premium_photo 0x0102 row (0x0203/0x0225
  and every other cmd are not modelled) (trips 16); no ack, no reply, request stays queued; payload PA
  0x4081fe940 first 12 bytes: 00 25 27 01 0c 00 01 00 16 01 2a 80`. The trip count grows to 20 at the
  last heartbeat (line 827); the row is re-presented each time and never acked.

Watcher [O] (`artifacts/a6700-boot/r30-on.watch.out`, sha256 `25bcc1c68b65002fd005871f5c53bdba52a3121fe5fe8e74e272bdcc15125949`):
`head -> 54`, `head -> 55`, `head -> 56`, `refusal at head=56`, `STOP head-freeze head=56 unchanged 45.2s (wall 144.1s)`.

Control [O]: r29-on (E9333, binary e10f-img40fb54, log sha `80c31800...eb48`) stops at head 55 with the
same 40fb ack lines. The only differences in r30-on are the binary (pair B in the 0x4028 matcher) and the
run name, so the move from 55 to 56 is caused by pair B alone (one run per arm; no repeat yet).

## 7. Sequence-word evaluation (E9332 section 9 plan, step 2) [O]

Not implemented. The rule needs at least two further rows of the same send-only sender in a row, and
the 0x40fb family produced no new row after pair E. The only new row is the same 0x4028 sender with
a second exact word, which is pinned by its exact value (pair B), not a rule over w1. Exact pairs
stay the default.

## 8. Framebuffer (E9336 plan, step 3)

Not reached. The boot stops at head 56, before any new draw. The framebuffer tap (E9253) is not run.

## 9. Limits

* **[I]** The ACK-only act is a transport-level consumption. The emulator does not model the iris or
  lens state; the row gets no status, no reply, and no CP-side store. A later guest read of iris state
  would find nothing modelled, and that is not observed (the boot does not get past head 56).
* **[U]** The upstream callers of `FUN_0359b244` above the lock wrapper were not re-traced here (section 3).
* **[U]** The 0x909A015A row (w0 0x01272500, w1 0x0001000c, 12 bytes shown) was **not decoded** in this
  step: no sender, no command decode, no reply contract. The tripwire text names only the 0x0102
  hdmi row as modelled for that queue.
* w2 of the 0x40fb rows is `*(this+0x1c0)`; the vtable/strmap evidence of E9335 (coordinator note: the
  w2 judge FUN_03548700 is called only from FUN_03548814) applies to the 0x40fb/0x4084 family, not to
  0x4028, whose row has a fixed w2 = 0 (the sender writes no w2 word).
* Not claimed: any CP reply to the 0x4028 or 0x40fb rows, any CP-side store, iris state, or
  framebuffer content.

## 10. Failures and cleanup

* The first `shasum`/`ls` check of the build tree returned exit 1 because a top-level `build.ninja` is
  absent (the file is in `build/`); the copy itself was verified with `cmp`. No effect on the build.
* No guest of this session is left running (`pgrep -f e10g` returned no process). No camera helper,
  `/tmp_bt` path, or device was touched.

## 11. Repeatability

Single run for pair B. Pairs A-E reproduce the r28/r29 ack lines. A second run with the same binary is
the next repeatability step if this record is relied on.

## 12. Next boundary

Head 56: a `0x909A015A` cp-seq row (payload `00 25 27 01 0c 00 01 00 16 01 2a 80`, src 0x81CF6195,
len 12, w0 0x01272500, w1 0x0001000c), refused and queued (tail 42 at that heartbeat). It is a different
sender family from the imaging rows, so pair-by-pair ACKs do not apply. Next: decode the appFw sender of
this word (Ghidra read-only; the callers of `0x909A015A` via the vtable/strmap evidence of E9335, which
is read-only and not to be edited here), state its reply contract, and decide whether a reply is needed
before any further pin. Frames and framebuffer are not reached.
