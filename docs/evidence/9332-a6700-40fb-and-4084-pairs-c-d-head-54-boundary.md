# E9332 - exact pairs for the pid 0x40fb row (head 51) and the 0x4084 rows at heads 52 and 53; the boot now stops at head 54 on a second 0x40fb row (w1 0x8000001a)

Date: 2026-12-01. Scope: frontier F12 after E9328. Source changes to `emulators/qemu-a6700/hw/arm/sony-a6700.c`
(new default-off opt-in `cp-adf-img40fb`, exact pair C and D added to the existing default-off
`cp-adf-img4084`), two test files, three QEMU binaries, four observer-free `tools.research.a6700_run`
runs. Read-only Ghidra decompiles on `/appFw.so` (program name in this session: `/appFw.so`, not
`a6700-appfw-full`), a read-only scan of the on-disk `appFw.so`, and one `a6700_strmap` and one
`a6700_disasm xrefs` query. No camera, USB, SD, `/dev/mem`, service mode, firmware write or Ghidra write
call. Not pushed.

Labels: **[O]** observed (decompile line, model.log line, hash); **[I]** inference from [O]; **[A]**
assumption; **[U]** unknown.

## 1. Question

1. Who sends the head-51 row (pid 0x40fb, w1 0x80000017, w2 0), and is it send-only and exact?
2. Are the head-52 and head-53 rows (0x4084, w1 0x80000018 and 0x80000019) exactly the rows E9327 predicted?
3. Where is the next honest boundary?

## 2. The 0x40fb sender and its w2 source [O]

Ghidra `force_decompile` (program `/appFw.so`, language AARCH64:LE:64:v8A, variant guessed as v8A; Ghidra
reports `variant_ambiguous`, so the decode is also tied to that guess):

* `FUN_0360151c` (VA 0x360151c): `_local_10 = CONCAT44(*param_1, 0x40fb0005)`; `local_8[0]` is 0 for
  `param_1[1] == 0`, 1 for `param_1[1] == 1`, otherwise `FUN_035e0f08()`; `FUN_0371766c(0x40fb, local_8, 4)`
  (local trace); `FUN_035f2360(0x90030001, &local_10, 0xc, 0, 0, 0)` (NULL reply, send-only); `*param_2 = 0`.
* `FUN_03599184` (VA 0x3599184): `FUN_03718384(10,0x25); FUN_0360151c(param_1,param_2); FUN_03718444(10,0x25)`.
  The bracket is a blocking pair; it does not change the body.
* `FUN_0354d984` (VA 0x354d984): `local_8 = {*(this+0x1bc), *(this+0x1c0)}`; calls `FUN_03599184(&local_8, ...)`.

So w1 is `*(this+0x1bc)` (the global sequence word, E9327 M2) and **w2 is `*(this+0x1c0)`**. The writer of
`+0x1c0` is **not decoded [U]**. Observed value 0 (mode 0), so w2 is pinned by observation only.

Callers, found two ways (they agree):
* Full-file scan of `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` for AArch64 `B`/`BL` to VA
  0x3599184: one caller, 0x354d9a0 (inside FUN_0354d984). For VA 0x360151c: one caller, 0x35991ac (inside
  FUN_03599184).
* `python -m tools.research.a6700_disasm xrefs <file> <addr>` stopped at its default 8 MiB cap ("scan
  stopped at --max-bytes"), so its "no matches" is **not** a complete result and is not used here.
* `python -m tools.research.a6700_strmap --program a6700-appfw-full:/appFw.so refs|func` returned "no string
  hits" and `strings=0`; it resolves string references only, not call sites (coordinator correction).

## 3. Change (default off, exact pair for 0x40fb; exact pairs C and D for 0x4084)

* `cp-adf-img40fb` (new default-off property; needs `cp-adf-status-reply=on` and `cp-img-set-ack=on`, stage 3
  warning, same plumbing as `cp-adf-img4084`). Matcher: dst 0x90030001, len 12, rawlen >= 12, src 0x80020002,
  header `05 00 fb 40`, w1 **exactly** 0x80000017, w2 exactly 0. Action: shared LOW ack only. Bound 8 acks.
  Other w1 on this pid, any other length or w2: named tripwire, no ack. Property off: byte-identical refusal.
* `cp-adf-img4084` (existing): pair C (w1 0x80000018, head 52) and pair D (w1 0x80000019, head 53) added to
  the exact-pair set A/B. Same sender FUN_036015a4 (E9327 rows 4 and 5), same w2.
* Known wording issue, not changed here: the 0x4084 tripwire text still names only pair A.
* Tests: `tests/test_a6700_cp_adf_img40fb.py` (new, 13 checks); `tests/test_a6700_cp_adf_img4084.py` (pairs C
  and D, neighbours 0x80000017 and 0x8000001a refuse). Focused run:
  `./venv/bin/python -m unittest tests.test_a6700_cp_adf_img4084 tests.test_a6700_cp_adf_img40fb
  tests.test_a6700_cp_adf_svc9004_4037_pair_c tests.test_a6700_cp_adf_img4023_pair_b` -> 40 tests OK. Full
  suite not run.

Binaries (`install_machine.sh` via `sh` with the QEMU tree argument, then `ninja`, each copied to a new name):

| binary | sha256 | contents |
|---|---|---|
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10-img40fb` | `bf0ea9977b6003e73654637fe3abf759dfb1e072d5c3b151de7a245fb2ce4c6e` | 4084 pairs A, B; 40fb pair |
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10c-img4084c` | `93a3bc7b30fa99f6d9667cd628fc2bd2bb2bd82d6a09000168d0b09cc8e8e8fc` | + 4084 pair C |
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10e-img4084e` | `4db19dbe9b8cc69efb1c3a419c9405664f3dfdbc840f187a2f955889e4d11871` | + 4084 pair D (used for r28-on) |
| `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10d-img4084d` | `e1567b865f744ba426489f670e24c71067c14d069ace5c0efef2c41a0d7412e3` | **not used**: built from source where the pair-D edit had not applied (see section 8) |

## 4. Runs [O]

Script: the E9327b `run_e9327b.sh` pattern (scratchpad `run_e10.sh`, `run_e10c.sh`, `run_e10e.sh`), `ON` set
as E9327, plus `cp-adf-img4022=on,cp-adf-img4023=on`; `cp-adf-img4084=on` in every arm; `cp-adf-img40fb=on`
in flag-on arms. Watcher: `head_freeze_watch.py` (head freeze 45 s, silence 60 s, min head 20). Emmc
`artifacts/a6700-boot/emmc-full-live2.img`. One guest of this session at a time.

| run | binary | 40fb flag | result |
|---|---|---|---|
| `r26-off` | e10-img40fb | off | refusal at head 51 (0x40fb w1 0x80000017), STOP head-freeze **head 51** (wall 171.3 s) |
| `r26-on` | e10-img40fb | on | 40fb acked 51 -> 52 (acks 1/8); head-52 row pid 0x4084 w1 0x80000018 refused; STOP **head 52** (wall 170.2 s) |
| `r27-on` | e10c-img4084c | on | 4084 pair C acked 52 -> 53 (acks 3/8); head-53 row pid 0x4084 w1 0x80000019 refused; STOP **head 53** (wall 258.6 s) |
| `r28-on` | e10e-img4084e | on | 4084 pair D acked 53 -> 54 (acks 5/8); head-54 row pid 0x40fb w1 0x8000001a w2 0 refused; STOP **head 54** (wall 164.2 s) |

Log lines [O] (`artifacts/a6700-boot/r28-on/model.log`): line 701
`img-40fb ack (PID 0x40fb send-only set, len 12, w1=0x80000017 w2=0x00000000)`, lines 703 and 705 the 0x4084
acks for w1 0x80000018 and 0x80000019, line 797 `cp-img-set TRIPWIRE ... head=54 ... dst=0x90030001 len=12
src=0x80020002 w0=0x40fb0005 w1=0x8000001a w2=0x00000000 ... (trips 16); no ack`.
Control: `r26-off` (flag off) stops at head 51 with the same tripwire family (`r26-off/model.log` line 712 et
seq.), so the 40fb pair is the only change. `r26-on` is the control for pair C (same flags on the previous
binary: refused at head 52); `r27-on` is the control for pair D.

Hashes (`shasum -a 256`, full): `r28-on/model.log`, `r27-on/model.log` and `r26-on/model.log` were not hashed
in this step; the log lines above are the record.

## 5. Observations and inference

* **[O]** The 0x40fb row is send-only (NULL reply), exact (w1 0x80000017, w2 0), and its acks changed the head
  51 -> 52 walk in the same way as the 0x4084 pairs.
* **[O]** Heads 52 and 53 are the 0x4084 rows E9327 predicted (w1 0x80000018, 0x80000019), with the same
  body family and w2 = 0. Pinned as exact pairs C and D, not as a sequence rule.
* **[O]** The next row (head 54) is **not** the E9327 prediction: it is 0x40fb again, with w1 0x8000001a (w2 0).
  E9327 had not predicted a second 0x40fb row in this window.
* **[I]** The 0x40fb sender (FUN_0360151c) has the same caller and the same w2 field as the row at head 51, so
  pinning w1 0x8000001a would be the same kind of exact pair as 0x40fb w1 0x80000017. It is **not** pinned in
  this step (the run that would show it has not been made).

## 6. Limits

* One run per arm; the controls repeat the previous stop.
* w2 for 0x40fb is `*(this+0x1c0)`; its writer is not decoded. Value 0 is observed in every row so far.
* Ghidra variant is a guess (`v8A` vs `AppleSilicon` both listed); the decompile of the send-only chain is
  consistent with the E9327 decodes but is not re-checked against the other variant.
* The 0x4084 tripwire text names only pair A (cosmetic; the matcher itself covers A-D).
* Not claimed: any CP reply, the CP-side AE-lock or AF store, or the framebuffer. No CP-side store is modelled.

## 7. Next boundary

Head 54: pid `0x40fb`, len 12 on `0x90030001`, src `0x80020002`, body `05 00 fb 40 1a 00 00 80 00 00 00 00`
(w1 0x8000001a, w2 0). Sender FUN_0360151c (same as head 51). The next step is one run with a 40fb pair
for w1 0x8000001a added exactly (same rules as pair E for 0x40fb, bound unchanged), then the row after it.
Frames and framebuffer are not reached.

## 8. Mistake recorded

A first attempt to add pair D used a scripted replace whose anchor text was not unique (the svc9004 pair C
matcher has the same line). The script asserted and wrote nothing, but the build and a run had already been
started from the unchanged source. That run (`r28-on` from binary `e10d-img4084d`) was stopped before any
result was read; its output directory was removed. The binary is kept (hash above) and not used. The
reused `r28-on` directory name is the later, valid run from `e10e-img4084e`.

## 9. Repeatability

Control arms reproduce the head-51 stop (`r26-off`). Flag-on arms reproduce the acks for pair A and B (line
697 and 699 in `r26-on`/`r27-on`; the run log of E9328 is unchanged). Single run per arm.
