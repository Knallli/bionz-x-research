# E9333 - exact pair E for the pid 0x40fb row at head 54 (w1 0x8000001a); the boot acks it and stops at head 55 on a pid 0x4028 (iris drive) row

Date: 2026-12-01. Scope: frontier F12 after E9332. One source change to
`emulators/qemu-a6700/hw/arm/sony-a6700.c` (new exact pair E for pid 0x40fb, default-off
`cp-adf-img40fb`), one test file, one QEMU binary, one observer-free `tools.research.a6700_run` run.
No Ghidra write, no camera, USB, SD, `/dev/mem`, service mode or firmware write. No full test suite
(focused tests only). Not pushed.

Labels: **[O]** observed (model.log line, hash, source line); **[I]** inference from [O]; **[A]**
assumption; **[U]** unknown.

## 1. Question

1. Is the head-54 row (pid 0x40fb, len 12, dst 0x90030001, w1 0x8000001a, w2 0) the same send-only
   row as the head-51 row, so that it can be pinned as an exact pair under the E9332 rules?
2. Where does the boot stop after the ack, and is the next row a row the same sender family produces?

## 2. Change [O]

* `A6700_CP_IMG40FB_W1B = 0x8000001aU` (pair E), `a6700_cp_img40fb_is_request` accepts pair A (0x17) or
  pair E (0x1a) with the unchanged rest of the matcher: dst 0x90030001, len 12, rawlen >= 12, src
  0x80020002, header `05 00 fb 40`, w2 exactly 0. Action: the shared LOW ack only; bound 8 per flag.
  The 0x40fb counter is separate from the 0x4084 counter.
* The property description (`cp-adf-img40fb`) now names both w1 values.
* Test: `tests/test_a6700_cp_adf_img40fb.py` adds `LIVE_B` (`05 00 fb 40 1a 00 00 80 00 00 00 00`),
  pair E in the constants check, and 0x8000001B to the never-match neighbours.
* Focused run `./venv/bin/python -m unittest tests.test_a6700_cp_adf_img4084 tests.test_a6700_cp_adf_img40fb
  tests.test_a6700_cp_adf_svc9004_4037_pair_c tests.test_a6700_cp_adf_img4023_pair_b` -> **42 tests OK**
  (was 40 in E9332; +2 new checks). Full suite not run.

Process (E9332 section 8 lesson): after each source edit `git diff --stat` and grep for the new symbol
were checked before the build (`rg -c "IMG40FB_W1B"` -> 2 in the installed copy, and
`rg -c "w1 0x80000017 or 0x8000001a"` -> 1 after the description edit). The first build (sha256
`0120a2cf...`) was copied to the run name, then the description edit forced a rebuild; the binary was
overwritten under the same name **before any run**, so the run used only the final binary.

## 3. Binary [O]

| binary | sha256 | contents |
|---|---|---|
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10f-img40fb54` | `195d7e069695e3f5b3f8456ec3654d0eea2ea123b149c2669c98f401f894c1fc` | E9332 binary + 40fb pair E + the new description; `strings` contains `0x8000001a` |

Built from `~/qemu-a6700-build/qemu-10.0.0` after `install_machine.sh` (copied into the tree),
`ninja qemu-system-aarch64` (rc 0). Build logs: `~/qemu-a6700-build/e54-build.log`, `e54b-build.log`.

## 4. Run [O]

Script: `scratchpad/run_e10f.sh` (the E9332 `run_e10e.sh` pattern: same flag set as r28-on,
`cp-adf-img4022=on,cp-adf-img4023=on,cp-adf-img4084=on,cp-adf-img40fb=on`, emmc
`artifacts/a6700-boot/emmc-full-live2.img`, watcher `head_freeze_watch.py` with freeze 45 s, silence 60 s,
min head 20). One guest of this session at a time.

| run | binary | result |
|---|---|---|
| `r29-on` | e10f-img40fb54 | 40fb pair A acked 51 -> 52 (acks 1/8); 4084 pair C acked 52 -> 53; 4084 pair D acked 53 -> 54; **40fb pair E acked 54 -> 55 (acks 2/8)**; head-55 row pid 0x4028 w1 0x8000001b refused (tripwire, no ack); STOP **head 55** (wall 165.2 s, runner `exit -9` = the watcher's head-freeze stop, as in r28-on) |

Log lines (`artifacts/a6700-boot/r29-on/model.log`, sha256 `80c318007c18c9f393059a0d6d2f6c767615b5faa506ef498f2618cdb104eb48`):
* 701 `img-40fb ack ... w1=0x80000017 ... (img-40fb acks 1/8)`
* 702-705 peer acks and `img-4084 ack` for w1 0x80000018 and 0x80000019 (same as r28)
* 706-707 `peer ack ch 0 mode 0: dst=0x90030001 len=12 src=0x80020002 w0=0x40fb0005 w1=0x8000001a status 0
  (acks 117, head 54->55)` and `img-40fb ack ... w1=0x8000001a w2=0x00000000 ... (img-40fb acks 2/8)`
* 708 onward `cp-img-set TRIPWIRE ch 0 mode 0 head=55 tail=56 dst=0x90030001 len=16 src=0x80020002
  w0=0x40280005 w1=0x8000001b w2=0x00000000: 0x90030001 pid 0x4028 (iris drive): not the decoded len 16 row
  05 00 28 40 07 00 00 80 ... (trips N)`; the same row is re-presented to the tripwire 16 times in the log
  (last `trips 16`), each with no ack and the request still queued. Payload bytes [O]: `05 00 28 40 1b 00 00 80
  00 00 00 00 00 00 00 00`.
* Shadow line 437: `shadow ch 0 ... HIGH flag=1 head=55 tail=56 LOW flag=1 head=11 tail=11 (change 44)`.

Watcher [O] (`artifacts/a6700-boot/r29-on.watch.out`): `head -> 54`, `head -> 55`, `refusal at head=55`,
`STOP head-freeze head=55 unchanged 45.2s (wall 165.2s)`.

Control [O]: `r28-on` (E9332, binary e10e-img4084e, sha `4db19dbe...`) stops at head 54 with the same 40fb
and 4084 ack lines 701-705 (log sha256 `37238fafaac49648ff7a5f7f95e016de7436e903f9144eb4f4705968ef57c8f6`).
The only difference between r28-on and r29-on is pair E, so the stop moved 54 -> 55 by that change alone.

## 5. Observations and inference

* **[O]** The head-54 row is the same wire shape as the head-51 row: dst 0x90030001, len 12, src
  0x80020002, header `05 00 fb 40`, w1 0x8000001a, w2 0. It was acked with the same LOW ack path.
* **[I]** Same sender as head 51 (FUN_0360151c, send-only, NULL reply, E9332 section 2), inferred from the
  identical header and length. The sender chain was **not re-decoded** in this step. Pair E is therefore
  pinned as an exact pair by observation, not as a rule.
* **[O]** The next row (head 55) is **not** in the 0x40fb or 0x4084 family. It is pid **0x4028**
  (`PID_SET_IRIS_DRIVE`, Ghidra 0x1995d18 per the E9310 pid table), len **16**, w1 **0x8000001b**, w2 0.
  The 0x4028 row is in the E9310 queue-row set (IMG-3, w1 0x80000007) and is refused as a w1 mismatch.
* **[I]** The 0x4028 encoder FUN_035f5f78 (E9310 decode, source comment near `A6700_CP_IMG_*` 0x4028) takes
  an `in[2]` layout selector and an iris-drive body. Accepting that row would decide the behaviour of a
  device-facing command (iris drive). That is a modelled-device decision, which this frontier does not
  make, so it is stopped here, not acked.

## 6. Sequence-word evaluation (E9332 section 9 plan, step 2) [O]

Not implemented. The plan requires at least two further rows of the same send-only sender after the
exact pairs. Only one further row (head 54) was observed, and the next row is a different pid and sender.
A rule over w1 would therefore be unsupported by the data and would have to accept the 0x4028 row, which
the plan excludes. Nothing is added to the source for it.

## 7. Limits

* One run; the control is the E9332 run r28-on (same flags, same binary family minus pair E).
* w2 of the 0x40fb rows is `*(this+0x1c0)`; its writer is still not decoded (value 0 observed in every row).
* Not claimed: any CP reply to the 0x40fb or 0x4084 rows, any CP-side store, the iris drive state, or
  any framebuffer or display content. The boot does not reach the framebuffer tap (step 3).
* The 0x4084 tripwire text still names only pair A (cosmetic, as in E9332).

## 8. Failures and cleanup

* One install step in this session redirected its output to a file under `/tmp` (empty, unused). No
  effect on the build or the run; noted for completeness.
* A wait loop exceeded the 120 s foreground limit and was moved to the background; it only polled the
  run output and was not a second guest.

## 9. Next boundary

Head 55: pid 0x4028 (iris drive) len 16 on 0x90030001, src 0x80020002, w1 0x8000001b, w2 0, body
`05 00 28 40 1b 00 00 80 00 00 00 00 00 00 00 00`, refused and queued (tail 56). The sender chain for
this w1 was not decoded in this step, and the row is a device-facing iris command. A real decision
(decode the 0x4028 sender and its reply semantics, and decide whether an iris-drive ack is a modelled
device claim) is required before any further pin. Frames and framebuffer are not reached.

## 10. Repeatability

Pair E stop and ack reproduce the head-51..54 ack lines of r28-on (701-705), and the head-55 tripwire
reproduces the same refusal path. Single run per arm.
