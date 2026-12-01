# E9328 - the pid 0x4084 AE-lock row is send-only and accepted as two exact pairs (w1 0x80000015, 0x80000016, w2 0); the boot runs to head 51, where a pid 0x40fb row (w1 0x80000017) is refused

Date: 2026-12-01. Scope: frontier F12 after E9326. One source change to `sony-a6700.c` (new default-off
opt-in `cp-adf-img4084`, pairs A and B), one new test file, two new QEMU binaries, four observer-free
`tools.research.a6700_run` runs (two arms per binary). Read-only Ghidra calls (`force_decompile`,
`get_xrefs_to`) on `a6700-appfw-full` port 8090. No camera, USB, SD, `/dev/mem`, service mode, firmware
write or Ghidra write call. Not pushed. The static sequence analysis of the same senders is E9327
(another agent, commit 53e71f8f); this record links it and does not repeat it.

Labels: **[O]** observed (a decompile line, a model.log line, a hash); **[I]** inference from [O];
**[A]** assumption; **[U]** unknown.

## 1. Question

1. Who sends the head-49 row (pid 0x4084, w1 0x80000015, w2 0) and is it send-only?
2. Is the wire shape exact enough to pin under the default-off, ACK-only, bounded rule?
3. Where is the next honest boundary after the head-50 row (w1 0x80000016)?

## 2. Sender [O]

Ghidra `force_decompile` on the 0x4084 `movz w,#0x4084` sites (the on-disk scan of
`artifacts/a6700-boot/analysis/usr_full/lib/appFw.so`, 5 hits; the header word `0x40840005` is not stored
as a literal, so the scan keys on the `movz` immediate; file offset + 0x100000 = VA). The site at VA
0x36015d4 is inside `FUN_036015a4` (356 bytes):

```
_local_10 = CONCAT44(*param_1, 0x40840005);
FUN_035e0e3c(param_1[1], local_8);        // local_8[0] = AE-lock mode
FUN_0371766c(local_10._2_2_, local_8, 4); // = FUN_037175d4(0x2a, 0x4084, buf, 4): local trace record
FUN_035f2360(0x90030001, &local_10, 0xc, 0, 0, 0);   // NULL reply -> send-only
*param_2 = 0;
```

* Body (12 bytes) [O]: `+0x00 0x40840005`, `+0x04 *param_1` (the global sequence word), `+0x08 local_8[0]`.
* `FUN_035e0e3c(sel, out)` [O]: sel 0 -> out 0; sel 1 -> out 1; sel 2 -> out 2; any other value asserts
  (`set_aelock_mode_i`, then `usleep(100000)` and `FUN_0366ecd4`). So w2 is the AE-lock mode and is 0 for
  mode 0 (the observed value in both rows).
* `FUN_037175d4` [O] is a local trace writer (`FUN_03714f68(0, buf, len)`), not a queue send. [I] it does
  not reach the 0x90030001 wire; not confirmed past the call.
* Single caller `FUN_03599144` [O] (157 bytes), which E9327 records as reached from `FUN_03548814`. The
  w2 judge in E9327 M3 is unresolved, so w2 = 0 is pinned by observation only.
* Third body word: the decompile does not show the 12-byte send's third word separately; observed 0.

## 3. Change (default off, exact pairs A and B)

* `emulators/qemu-a6700/hw/arm/sony-a6700.c`: `cp-adf-img4084` property (default off, needs
  `cp-adf-status-reply=on` and `cp-img-set-ack=on`, stage 3 warning), state `adf_img4084`/`img4084_acks`,
  act `A6700_CP_ACT_IMG_4084` (ACK-only, shared LOW ack, no reply). Matcher: dst 0x90030001, len 12,
  rawlen >= 12, src 0x80020002, header `05 00 84 40`, w2 = 0, and w1 in {0x80000015 (pair A, head 49),
  0x80000016 (pair B, head 50)}. Bound 8 acks; a 9th match or a non-matching 0x4084 row is a named
  tripwire with no ack. With the property off the row falls through to the queue refusal.
* Tests: `tests/test_a6700_cp_adf_img4084.py` (new, 16 source and matcher checks; neighbours 0x80000013,
  0x80000014, 0x80000017, 0x80000005 and 0 refuse; non-zero w2, other pids, wrong dst/src/len refuse).
* Focused run: `./venv/bin/python -m unittest tests.test_a6700_cp_adf_img4084
  tests.test_a6700_cp_adf_svc9004_4037_pair_c tests.test_a6700_cp_adf_img4023_pair_b` -> 30 tests OK
  (after pair B). Earlier 90-test run (pair A only, with the neighbour pairs) also OK. Full suite not run.
* Builds (`install_machine.sh` then `ninja -C ~/qemu-a6700-build/qemu-10.0.0/build qemu-system-aarch64`,
  BUILD_RC=0, logs `artifacts/a6700-boot/run-e9327-build.log` and `run-e9327b-build.log`):
  * `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9327-img4084` (pair A only),
    sha256 `dae28bae52aafe7d27621a30f13fdefcb1d2ac82c303645fe886fbf247bbf3f9`;
  * `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9327-img4084b` (pairs A and B),
    sha256 `d4d900a5004bbe77ed81e6974c51753542e440cadb5d286002020c8526e3bda2`.

## 4. Runs [O]

Script: the E9324 `run_e9324.sh` (scratchpad) with the new `QBIN`. Options as E9326 (`ON` set incl.
`cp-adf-svc9004-4037=on`, plus `cp-adf-img4022=on,cp-adf-img4023=on`); flag-on arms add
`cp-adf-img4084=on`. Watcher: head freeze 45 s, silence 60 s, min head 20. Emmc
`artifacts/a6700-boot/emmc-full-live2.img`.

| run | binary | 4084 flag | result |
|---|---|---|---|
| `r25-off` | e9327-img4084 | off | refusal at head 49 (pid 0x4084 w1 0x80000015), STOP head-freeze **head 49** (wall 136.1 s) |
| `r25-on` | e9327-img4084 | on | 4084 pair A acked at head 49 -> 50 (acks 1/8); head-50 row 0x4084 w1 0x80000016 refused (not pinned yet); STOP **head 50** (wall 129.0 s) |
| `r25b-off` | e9327-img4084b | off | refusal at head 49, STOP **head 49** (wall 160.2 s) |
| `r25b-on` | e9327-img4084b | on | pair A acked 49 -> 50 (acks 1/8), pair B acked 50 -> 51 (acks 2/8); head-51 row pid 0x40fb w1 0x80000017 w2 0 refused; STOP **head 51** (wall 146.1 s) |

Hashes (`shasum -a 256`):
* `r25-off/model.log` `831741763f1dc49668e03c2da06f5ccb7e3578266938a1504a399302a983b9ec`
* `r25-on/model.log` `d9f2bd8331abbf4f05ed04b7a2a5b55a2574fc0c25ae44715a85004ceb5628db`
* `r25b-off/model.log` `a37ea8a486099d6cf40b88499f2bd53ff98c993da2e668f2097d1eef123a59d2`
* `r25b-on/model.log` `bb6f1385b76638fc204a3219941204ef302248665aafe0a07aed7817b63100c2`
* `r25b-on/watch.log` `1604bbc1be16f236aa71bf494293143440439f152c537d75005bd2652e1b75ab`

Log lines [O]: `img-4084 ack (... w1=0x80000015 ...) (img-4084 acks 1/8)` and the same with
`w1=0x80000016 ... (img-4084 acks 2/8)` (`r25b-on/model.log` lines 697, 699); the head-51 tripwire
`cp-img-set TRIPWIRE ... head=51 ... dst=0x90030001 len=12 w0=0x40fb0005 w1=0x80000017 w2=0x00000000:
... not one of the four decoded TYPE_PARAM_SET rows (IMG-0..IMG-3)`, repeated while the request stays
queued.

## 5. Observations and inference

* **[O]** The 0x4084 sender is send-only (NULL reply) and its body fields are exact; the two rows
  differ only in w1, so the exact-pair style applies. Same family as the 0x4023 and 0x4037 pairs.
* **[O]** Mode 0 gives w2 = 0. The control arm (flag off) stops at head 49 with the byte-identical
  refusal; the flag-on arm passes it. Repeatability: the control arm of each binary matches.
* **[I]** The head-50 row is the same sender one call later (w1 +1), so it is pinned as pair B rather than
  as a sequence rule. The sequence rule remains unimplemented (E9326 section 6).
* **Reconciliation with E9326 (requested by the coordinator).** E9326 wrote head 49 as a hold with 16
  repeats. The repeats are the CP re-polling the same refused head row (`trips` count). The AP ring tail
  keeps advancing behind the head: in `r25b-on` the tail reaches 56 while the head is 51, so later
  rows (0x4084 w1 +1, 0x40fb, 0x4084) are queued and sent by the AP, not refused by the AP. E9326's
  "hold at head 49" is correct for the CP head pointer; it did not mean the AP stopped sending. The
  idx 50-53 sequence in E9327 is consistent with this, and the flag-on arm here confirms idx 50 and 51.
  Idx 52 and 53 were not reached in this run (the head stops at 51).
* **[I]** The 0x40fb row (head 51) has the same queue and body family and is decoded in E9327 as
  FUN_0360151c (send-only, NULL reply). Its w2 comes from its caller's `param_1[1]` (0 or 1), and that
  caller is not decoded, so it is not pinned here.

## 6. Limits

* Only one run per arm per binary; the control arms repeat the head-49 stop.
* The w2 judge FUN_03548700 (E9327 M3) is not decoded; w2 = 0 is a pin by observation.
* The AP-internal trace call before each row (`FUN_0371766c`) is local [I].
* Not claimed: any CP reply, store, or the AE-lock effect; no CP-side store is modelled.

## 7. Next boundary

Head 51: pid `0x40fb` len 12 on `0x90030001`, src `0x80020002`, body
`05 00 fb 40 17 00 00 80 00 00 00 00` (w1 0x80000017, w2 0). Sender FUN_0360151c (send-only per E9327),
caller not decoded. The next step is to decode the w2 source (caller of FUN_0360151c, via FUN_03599184)
and, if it is a send-only mode 0 row, add pair (0x40fb, w1 0x80000017, w2 0) under a new opt-in. The
head-52/53 rows (0x4084 w1 0x80000018/19) are predicted by E9327 and need their own runs. No reply is
invented; the boot is held at head 51 by the tripwire.

## 8. Repeatability

Control arms `r25-off` and `r25b-off` both stop at head 49 with the same refusal. Flag-on arms
`r25-on` and `r25b-on` both ack the pair A row at head 49 (`r25-on` stops at 50 because pair B is not
in that binary). Single run per arm.
