# E9326 - the head-47 0x4037 row (w1 0x80000013, w2 0x0d) is a third exact send-only pair; the boot runs to head 49, where a pid 0x4084 row on the 0x90030001 queue is refused (sender not decoded)

Date: 2026-12-01. Scope: frontier F12 after E9323. One source change to `sony-a6700.c` (exact pair C
for the 0x4037 matcher), one new test file, one new QEMU binary, two observer-free
`tools.research.a6700_run` runs (gate control and flag-on). No Ghidra call, no camera, USB, SD,
`/dev/mem`, service mode, firmware write or Ghidra write call. Not pushed.

Labels: **[O]** observed (a model.log line, a hash, a build return); **[I]** inference from [O];
**[A]** assumption; **[U]** unknown.

## 1. Question

1. Does the head-47 row of E9323 (pid 0x4037, w1 0x80000013, w2 0x0d) take the same send-only
   ACK-only path as pairs A and B, with an exact pinned pair?
2. Where is the next honest boundary?
3. Is a bounded 'sequence-word' convenience supported by the data (section 6)?

## 2. Row and sender [O]/[I]

* Row (E9323 section 4, `r23b-on`, and E9326 `r24-on`): `dst=0x90040193 len=16 src=0x80020002`,
  body `05 00 37 40 13 00 00 80 0d 00 00 00 ff ff ff ff`, so w1 = 0x80000013, w2 = 0x0d, w3 = -1.
* Sender: FUN_035f6864 (E9323 section 2, [O] Ghidra read-only): selector table case 3 -> 0x0d,
  `FUN_035f2360(0x90040193, body, 0x10, 0, 0, 0)`, then `*out = 0`. NULL reply, so send-only [O].
  The record's selector table is the one in E9323 section 2; no new decode was made in this step.
* The CP side (`r24-on/model.log`): the row is consumed by the existing 0x90040193 ACK-only act with
  no reply builder ("send-only PID set consumed, nothing published (svc9004-4037 acks 3/8)").

## 3. Change (code, default off, exact pair C)

* `emulators/qemu-a6700/hw/arm/sony-a6700.c`: `A6700_CP_SVC9004_4037_W1C` = 0x80000013 and
  `_W2C` = 0x0d added; `a6700_cp_svc9004_4037_is_request` accepts pair A or B or C, with the same
  len, header, src, w3 and bound (8 acks total). Act, gate, reply and comments unchanged.
  The `cp-adf-svc9004-4037` opt-in is still default off.
* Tests: `tests/test_a6700_cp_adf_svc9004_4037_pair_c.py` (new, encoding, matcher, mixed and
  neighbour refusals, source checks). `tests/test_a6700_cp_adf_svc9004_4037_pair_b.py`: the one source
  assertion that pinned the two-pair expression was updated to the three-pair expression
  (`(pair_a || pair_b || pair_c) &&`), because the matcher text changed (a test was failing after
  the edit; the failure is the expected pin, not a behaviour change).
* Focused run after the edits: `./venv/bin/python -m unittest tests.test_a6700_cp_adf_svc9004_4037_pair_c
  tests.test_a6700_cp_adf_svc9004_4037_pair_b tests.test_a6700_cp_adf_svc9004_4037
  tests.test_a6700_cp_adf_img4023 tests.test_a6700_cp_adf_img4023_pair_b tests.test_a6700_cp_adf_img4022`
  -> 81 tests OK. The full suite was not run (per the instruction: focused tests only).
* Build: `sh emulators/qemu-a6700/install_machine.sh ~/qemu-a6700-build/qemu-10.0.0` then
  `ninja -C ~/qemu-a6700-build/qemu-10.0.0/build qemu-system-aarch64`, log
  `artifacts/a6700-boot/run-e9324-build.log`, `BUILD_RC=0`.
* Binary (new name): `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e9324-pairc`,
  sha256 `8b632b2e8846316626fa15724b26e8872bf6aeb91f8e2751727fe7506a83d397`.
  The E9323 binaries (`e9323-pairb`, `e9323-pairb2`) are unchanged.

## 4. Runs [O]

Script: `run_e9324.sh` (a copy of the E9323 `run_e9323b.sh` with the new `QBIN`, the control arm
and the flag-on arm). Emmc `artifacts/a6700-boot/emmc-full-live2.img`, `--keep-big-logs`,
head-freeze watcher `freeze 45 s`, `silence 60 s`, `min_head 20`. Base options as E9321-E9323, with
`cp-adf-status-reply=on,cp-adf-st5..st7,cp-adf-svc909c/909a/9284/9004=on` and
`cp-adf-img401c,img404e,img4043,img4070,img4028,img409c=on`. Both arms set
`cp-adf-img4022=on,cp-adf-img4023=on`.

| run (dir) | binary | the 4037 option | result |
|---|---|---|---|
| `r24-off` (gate control) | e9324-pairc | `cp-adf-svc9004-4037=off` (the ON set minus that flag) | head-38 row (w1 0x8000000a) refused by the 0x403d matcher; STOP head-freeze at **head 38** (wall 163.2 s) |
| `r24-on` | e9324-pairc | `cp-adf-svc9004-4037=on` | pair A (head 38->39, acks 1/8), pair A 0x4023 (41->42, acks 1/8), pair B 0x4037 (43->44, acks 2/8), pair B 0x4023 (45->46, acks 2/8), 0x403d 0x80000012 (46->47), **pair C 0x4037 w1 0x80000013 (47->48, acks 3/8)**, 0x403d 0x80000014 (48->49), then refusal at **head 49**: pid 0x4084 on 0x90030001; STOP head-freeze `head=49` (wall 141.1 s) |

Full hashes (`shasum -a 256`):
* `r24-off/model.log` `8d62ac7542929e03992a1812339fcb32b1fba2c1e327c5d3e8f139062ccce6cb`;
  `r24-off/watch.log` `afbc253ca88ced14ca733cc251059fcecc8010077662f5cdbbf358e7262f3043`
* `r24-on/model.log` `a5a2471d03ec2f67fe37810d51b15be10b07c81fbc55a52228ba25646472b035`;
  `r24-on/watch.log` `f8cff58ae95b9234e0ec096a8a2d1748e2c36b69e90c51a86e6863d9a4c8aedd`
* binary `qemu-system-aarch64-e9324-pairc` `8b632b2e8846316626fa15724b26e8872bf6aeb91f8e2751727fe7506a83d397`

Boundary at head 49 [O] (`r24-on/model.log`, the `cp-img-set TRIPWIRE` line, repeated 16 times as the
request stays queued and the CP re-polls):
`dst=0x90030001 len=12 src=0x80020002 w0=0x40840005 w1=0x80000015 w2=0x00000000`,
"not one of the four decoded TYPE_PARAM_SET rows (IMG-0..IMG-3)", "no ack, nothing published,
request stays queued", payload PA `0x4081fe940` first 12 bytes `05 00 84 40 15 00 00 80 00 00 00 00`.
The decoded IMG rows in the source are 0x40b8 (IMG-0), 0x40af (IMG-3) and two others; 0x4084 is not
among them.

Failures and kept receipts: none in the QEMU arms (no crash, no unexpected trip). The head-38 and
head-49 stops are the boundary, not errors. The control arm reproduces the E9323 `r23-off` result
(head 38) with the new binary.

## 5. Observations and inference

* **[O]** The gate control stops at head 38 when the 4037 opt-in is off, so pair C (like A and B) is
  reached only through its own flag.
* **[O]** The 0x4037 pairs A, B and C each consume exactly one row (acks 1/8, 2/8, 3/8) in the same
  run, with the 0x4023 pairs A and B and the 0x403d completions in between.
* **[I]** The pid 0x4037 row at head 47 is consumed by the send-only path because the sender is the
  same FUN_035f6864 as pairs A and B (E9323 section 2, selector 3 -> 0x0d). The sender decode was
  not repeated in this step.
* **[O]** The head-49 row has a different pid (0x4084) on the 0x90030001 queue. Its sender has not
  been decoded in any record on disk; no reply or ACK for it is claimed.

## 6. Sequence-word evaluation (step 2): not implemented

The observed w1 values of the accepted and refused rows, in head order (run `r24-on`, [O]):
0x8000000a (4037, head 38), 0x8000000d (4023, head 41), 0x8000000f (4037, head 43), 0x80000011 (4023,
head 45), 0x80000012 (403d, head 46), 0x80000013 (4037, head 47), 0x80000014 (403d, head 48),
0x80000015 (4084, head 49, refused). They are strictly increasing and come from one global
counter (E9323 section 2: `DAT_05481558`, `FUN_035ed634`), shared by both queues.

Decision: **no sequence-word opt-in is implemented in this step.** The data supports the pattern as
an inference ([I]), but:
1. It has been observed in one flag-on run only. The required check, a run where the sequence rule
   replaces the exact pairs and reproduces the same ack and stop sequence, has not been run.
2. The next boundary (head 49) is a different pid whose sender is undecoded, so a sequence rule
   would not advance the boot past this point.
3. A rule that accepts any pid-0x4037 or 0x4023 row with an in-range, increasing w1 could accept a
   word that no decoded sender produces. The exact pairs remain the evidence-backed default.

How such a rule could be wrong, if it were built later: a counter reset (a new boot or a wrapped
counter) would make the strict-increase check refuse rows, which fails closed; a sender that
produced a w1 in range but not from this counter would be acked without being decoded, which is
the real risk and why it is not built here.

## 7. Limits

* Ghidra was not queried in this step; the 0x4037 sender facts are from E9323 section 2 [O].
* The 0x4084 sender (head 49) is [U]: its PC, its caller and whether it is send-only are not decoded.
* The `-machine sony-a6700,help` text of the new binary was not updated (as E9323 section 6).
* Only one run per arm; repeatability is shown only by the control arm matching E9323 (head 38).

## 8. Next boundary

Head 49: pid `0x4084` len 12 on `0x90030001`, src `0x80020002`, body
`05 00 84 40 15 00 00 80 00 00 00 00` (w1 0x80000015, w2 0). The next step is to decode its AP
sender in `appFw.so` (read-only; the on-disk immediate `0x40840005` little-endian, `05 00 84 40`, as
E9323 section 2 did for the other pids), decide whether it is send-only (NULL reply, no wait),
and only then add a third exact pair for the queue. No reply is invented for it. Until then the
boot is held at head 49 by the tripwire.

## 9. Repeatability

Control arm `r24-off` reproduces the head-38 stop of E9323 `r23-off` under the new binary. Flag-on
arm `r24-on` reproduces E9323 `r23b-on` up to head 47 (the same pair-B and 0x4023 pair-B acks, with
the head-47 row now accepted). Single run per arm; no repeat run was made.
