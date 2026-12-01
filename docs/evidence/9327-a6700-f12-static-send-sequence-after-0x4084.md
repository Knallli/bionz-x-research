# E9327 - static prediction of the AP-to-CP send sequence after the F12 hold: the head-49 0x4084 row is sent by FUN_03548814 (aelock routine), which sends nothing after it; the observed continuation is 4084, 40fb, 4084, 4084

Date: 2026-12-01. Scope: frontier F12, static only. Read-only Ghidra calls on instance `a6700-appfw-full`
(project `/Users/simon/ghidra-projects/a6700-appfw-full.gpr`, port 8090, program `/appFw.so`, the only
program in that project). No write, save, close, rename or import call. No QEMU run, no camera, USB, SD,
`/dev/mem`, service mode or firmware write. Byte scans of the on-disk file. Not validated by a run; the
prediction is checked against the existing `r24-on` log only.

Labels: **[O]** observed (a Ghidra return, a file byte, a log line, a hash); **[I]** inference from [O];
**[A]** assumption; **[U]** unknown. The F12 owner is asked to link this record from `qemu-a6700.toml`;
this step did not edit that file.

## 1. Question

1. Who sends pid 0x4084 (head 49), with which send primitive, reply buffer and body?
2. Which routine issues the sequence, and what are the next sends after 0x4084 (send-only or waiting,
   CP-answer or device-status dependencies)?
3. Does the static order match the observed order of heads 38..49 (E9323, E9326) and the rows logged after
   head 49 in `artifacts/a6700-boot/r24-on/model.log`?

## 2. Identity

* `shasum -a 256 artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` =
  `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3` [O]; size 89,027,992 B.
  ELF VA = file offset + 0x100000 (user note; consistent with the 0x4037 sender hit at VA 0x35f6884 inside
  FUN_035f6864 [O]).
* Ghidra: `a6700-appfw-full`, program `/appFw.so`, decompiles show `AARCH64:LE:64:v8A` with
  `variant_ambiguous: true` (candidates AppleSilicon, v8A). Every decompile below is therefore a v8A guess [O];
  the AppleSilicon decode was not compared [U].

## 3. Byte scans (no Ghidra needed) [O]

* The header `0x40840005` is not built by any single 32-bit immediate: no `movz`/`movk`/`movn` with 0x4084 in
  the 16-bit slot, and no little-endian word `05 00 84 40` in the file. The header is built in the caller
  decompile (`CONCAT44`), so the byte scan could not find it. The scan for `movz wN,#0x4084` (unshifted) found
  two hits in the send area: VA 0x35f2a34 (inside FUN_035f2680) and VA 0x36015d4 (inside FUN_036015a4, which
  sends 0x4084 below). That is how the sender was located.
* Other pid immediates in the same scan (for the table): 0x40fb at VA 0x360153c (FUN_0360151c), 0x4048 at
  VA 0x35ff7c0 (FUN_035ff79c), 0x402e at VA 0x35ffe10 (FUN_035ffde8), 0x4168 at VA 0x35f2608 (FUN_035f2604).

## 4. The 0x4084 sender and its caller chain [O] (Ghidra, decompiles)

**Sender FUN_036015a4** (size 136, caller FUN_03599144 only):
`_local_10 = CONCAT44(*param_1, 0x40840005)`; `local_8[0] = 0`; `FUN_035e0e3c(param_1[1], local_8)`;
`FUN_0371766c(local_10._2_2_ = 0x4084, local_8, 4)`; `FUN_035f2360(0x90030001, &local_10, 0xc, 0, 0, 0)`;
`*param_2 = 0`. Reply buffer NULL, so **send-only** [O]. Queue 0x90030001 (img) [O]. Length 12 [O].

* Body: +0 `0x40840005`, +4 `*param_1` (the per-call word; observed 0x80000015), +8 undefined in the decompile
  (observed 0) [U, see section 7].
* `FUN_035e0e3c(sel, out)` [O]: sel 0 -> out 0; sel 1 or 2 -> out = sel; any other value takes an assert
  branch (`set_aelock_mode_i`, `infra_wrapper_imaging_ipsx_sa_dz_sp_pp_branch.cpp:0x250e`), calls `usleep(100000)`
  and returns **without writing** `out`, so out stays 0. So w2 = 0 is produced by sel 0 **or** by the assert
  branch [O]/[I].
* `FUN_0371766c(0x4084, buf, 4)` tail-calls `FUN_037175d4(0x2a, ...)`, which copies at most 0xa00 bytes and
  calls `FUN_03714f68(0, msg, n+6)` [O]. This is an AP-internal subsystem message (sub-id 0x2a) sent before each
  CP queue row. It is not a CP queue row and does not change CP-side order [I].

**Caller FUN_03599144** (size 64): `FUN_03718384(10,0x24)`; `FUN_036015a4(param_1, param_2)`;
`FUN_03718444(10,0x24)` [O]. The bracket is the same lock/trace wrapper used by every sender in the family
(1404 callers of FUN_03718384 in total). Whether `FUN_03718384` blocks is **unknown** [U].

**Two callers of FUN_03599144** [O]:

1. **FUN_0358f2e8** (size 36, caller FUN_0358f30c): passes `&{*(this+0x1bc), 0}`; reached only in the
   state-1 branch of FUN_0358f30c (section 5).
2. **FUN_03548814** (size 44, **caller_count 0**; reached only through a virtual `run()`): `local_8 = *(this+0x1bc)`;
   `local_4 = FUN_03548700(this)`; `FUN_03599144(&local_8, ...)`. `FUN_03548700` is the judge routine
   `model::sequence_set_aelock_mode::judge_setting_aelock_mode()` (`sequence/sequence_set_aelock_mode.cpp:0x38`):
   it returns 0, 1 or 2 from `this+0x1c0` and `this+0x1c8`, and returns 3 through an assert path with a
   `usleep`. So FUN_03548814 is the **sequence_set_aelock_mode run**, and it reaches 0x4084 **without** the
   0x4048 or 0x402e sends of the touch-AE chain.

## 5. The touch-AE sequence that calls the same wrapper: FUN_0358f30c (size 336, caller_count 0, virtual `run()`) [O]

`state = *(this+0x1d8)` (assert `sequence/sequence_touch_ae_state.cpp:0x24` on any other value):

* **state 0**: (when `this+0x1dc != 1`, `this+0x1cc = 0`, `this+0x1c8 = 2`); `FUN_0358f238` -> `FUN_0359dc84`
  -> **FUN_035f2604**: pid **0x4168**, len 12, queue 0x90030001, send-only, w1 `*param_1`; then
  `FUN_0358f268` -> `FUN_03599a44` -> **FUN_035ffde8**: pid **0x402e**, len 12, queue 0x90030001, send-only
  (`FUN_035d9020` builds 6 fields; not decoded). No 0x4084 in this state.
* **state 1**: `FUN_03237990`/`FUN_03094a88`/`FUN_0323759c` read a status word (`*(FUN_03094a88()) == 1` decides
  whether `this+0x1e0 = *FUN_0307b8fc()` is loaded) [O; the status object is not decoded]; then
  `FUN_0358f2b8` -> `FUN_03599c04` -> **FUN_035ff79c**: pid **0x4048**, len 12, queue 0x90030001, send-only
  (w2 from `FUN_035d9540(p[2], p[1], ...)`, not decoded); `FUN_0358f268` -> `FUN_03599a44` -> 0x402e; then, if
  `this+0x1e8 == 0`, `FUN_0358f2e8` -> `FUN_03599144` -> **0x4084**.
  So the touch-AE state-1 chain sends **0x4048, 0x402e, then 0x4084** in that order [O from the decompiles].

Other senders on the same queue in this family [O]: **FUN_0360151c** (pid 0x40fb, len 12, queue 0x90030001,
send-only; w2 = `param_1[1]` when 0 or 1, otherwise the `FUN_035e0f08` assert branch with out 0; caller
FUN_03599184, not decoded further).

## 6. Static prediction table (STATIC, not validated by a run)

Rows are the sends that the decompiles say follow the F12 hold. "Observed" is the `r24-on/model.log` row at that
index. Risk class: ACK-only plausible = send-only with NULL reply, no CP answer read; needs real reply; needs
device status; unknown.

| order | pid | queue | len | sender (chain) | reply buffer | blocks? | expected w1 | w2 | risk class | evidence class | observed in r24-on |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 (head 49) | 0x4084 | 0x90030001 | 12 | FUN_036015a4 <- FUN_03599144 <- FUN_03548814 (aelock run) | NULL | unknown (send-only; wrapper not decoded) | 0x80000015 (observed) | 0 | ACK-only plausible | observed in decompile + observed | yes, refused (no decoder) |
| 2 | 0x4084 | 0x90030001 | 12 | same as row 1, run again | NULL | unknown | +1 (0x80000016) | 0 | ACK-only plausible | inferred from the decompile and the log | yes, idx 50, w1 0x80000016 |
| 3 | 0x40fb | 0x90030001 | 12 | FUN_0360151c <- FUN_03599184 (not decoded) | NULL | unknown | 0x80000017 | 0 or 1 (param) | ACK-only plausible | observed in decompile + observed | yes, idx 51 |
| 4 | 0x4084 | 0x90030001 | 12 | row 1 sender | NULL | unknown | 0x80000018 | 0 | ACK-only plausible | inferred | yes, idx 52 |
| 5 | 0x4084 | 0x90030001 | 12 | row 1 sender | NULL | unknown | 0x80000019 | 0 | ACK-only plausible | inferred | yes, idx 53 |
| 6+ | unknown | - | - | FUN_03548814 returns after row 1; the caller of FUN_03548814 is not found (virtual run()) | - | - | - | - | unknown | unknown | no further rows decoded |

Static-only candidates if the touch-AE state-1 routine (FUN_0358f30c) runs in this boot (not seen in the run):
0x4048 (w2 from FUN_035d9540), then 0x402e (w2 from FUN_035d9020), then 0x4084 via FUN_0358f2e8. Each send-only,
queue 0x90030001, risk ACK-only plausible, evidence observed in decompile, not observed in the run.
The state-0 path would send 0x4168 then 0x402e, also not observed.

## 7. Cross-check against the observed order (E9323, E9326, r24-on log)

Observed heads and senders (static identity from E9323 section 2 and this record):

| head | pid | queue | observed | static sender (E9323/E9327) |
|---|---|---|---|---|
| 38 | 0x4037 | 0x90040193 | w1 0x8000000a | FUN_035f6864 via FUN_0359d6c4 |
| 41 | 0x4023 | 0x90030001 | w1 0x8000000d | FUN_03600608 via FUN_035995c4 |
| 43 | 0x4037 | 0x90040193 | w1 0x8000000f | FUN_035f6864 |
| 44 | 0x403d | 0x90040193 | w1 0x80000010 | not decoded here |
| 45 | 0x4023 | 0x90030001 | w1 0x80000011 | FUN_03600608 |
| 47 | 0x4037 | 0x90040193 | w1 0x80000013 | FUN_035f6864 |
| 48 | 0x403d | 0x90040193 | w1 0x80000014 | not decoded here |
| 49 | 0x4084 | 0x90030001 | w1 0x80000015 | FUN_036015a4 (section 4) |
| 50-53 | 0x4084, 0x40fb, 0x4084, 0x4084 | 0x90030001 | w1 0x80000016..0x80000019 | rows 2-5 above |

**Mismatches (reported, not resolved):**

* **M1.** The touch-AE state-1 chain predicts 0x4048 and 0x402e before any 0x4084 from that chain. The run has no
  0x4048, 0x402e or 0x4168 row at all (grepped `r24-on/model.log` arrivals). The 0x4084 at head 49 therefore
  comes from **FUN_03548814** (section 4, caller 2), which has no 0x4048 or 0x402e. Whether the touch-AE routine
  runs in this boot at all is **unknown** [U].
* **M2.** The w1 counter is one sequence across both queues: observed 0x80000015 (head 49), 16, 17 (0x40fb), 18, 19
  are contiguous, matching `FUN_035ed634` / `DAT_05481558` [O for the series, I for the source].
* **M3.** w2 = 0 for 0x4084 is ambiguous: selector 0 and the assert branch of `FUN_035e0e3c` both give 0 [O].
  The run does not say which judge value `FUN_03548700` returned.
* **M4.** The third body word of the 12-byte rows is undefined in the decompiles (the `uStack_c` variable is
  unused). The observed value is 0 for 0x4084 (heads 49-53) [O]; its source is [U].
* **M5.** 0x403d senders (heads 44, 46, 48) were not decoded in this record; their ordering relative to the
  aelock routine is not predicted [U].

## 8. Observation vs inference (summary)

* [O] 0x4084 sender FUN_036015a4, send-only, queue 0x90030001, len 12, caller FUN_03599144, which is called by
  FUN_03548814 (aelock run) and FUN_0358f2e8 (touch-AE state 1).
* [O] The touch-AE state-1 chain order: 0x4048, 0x402e, then 0x4084 (decompiles). Not seen in the run.
* [I] The head-49 0x4084 came from FUN_03548814 because it is the only caller with no 0x4048/0x402e.
* [I] After the head-49 hold the AP keeps sending (rows 2-5 in the log). These are the same sender family.
* [A] The FUN_0371766c message is AP-internal and does not change CP order.

## 9. Limits

* v8A variant guess (section 2). AppleSilicon not compared.
* FUN_03548814 has no caller in the index, so the scheduler that runs it, and the rows that could follow, are
  not decoded [U]. The next sends after 0x4084 are therefore not predictable from control flow alone; the table
  gives the observed continuation and the candidate senders.
* Ghidra reference lists are not proof of absence (H22/H24). The "caller_count 0" results are from the tool's
  index and were not cross-checked with byte scans.
* FUN_03718384/FUN_03718444 (the bracket) were not decoded; blocking behaviour unknown.
* One run only (r24-on). No repeat.

## 10. Next boundary

* Decode the caller of FUN_03548814 (a virtual-table entry; search the vtable of the aelock sequence class for
  the `run` slot, read-only) and the scheduler that calls it, to get the order after 0x4084 without the log.
* Decode FUN_03599184 (caller of the 0x40fb sender) and FUN_03718384 (blocking).
* A run that checks M1 (does the touch-AE state-1 routine run?) needs one observer-free `a6700_run` after the
  F12 owner decides the 0x4084 row. No run was made here.
* Per F12, the 0x4084 row must not be accepted by a rule without the sender (section 4) and the w2 judge (M3).

## 11. Hashes

* `appFw.so` `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`.
* `artifacts/a6700-boot/r24-on/model.log` `a5a2471d03ec2f67fe37810d51b15be10b07c81fbc55a52228ba25646472b035` (E9326 identity, re-checked in this step).

Companion table: `docs/a6700-cp/F12_STATIC_SEQUENCE.md`.
