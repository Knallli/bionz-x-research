# E9338 - the head-56 0x909A015A cmd 0x0127 row is send-only; an exact default-off ACK is added and the boot passes it, then stops at a reply-required 0x92840747 row

Date: 2026-12-01. Scope: frontier F12 after E9336 (boot stopped at head 56 on a `0x909A015A` cp-seq row, len 12, w0 0x01272500, w1 0x0001000c, src 0x81CF6195, refused and not decoded).
Changes: one opt-in in `emulators/qemu-a6700/hw/arm/sony-a6700.c` (`cp-adf-svc909a-0127`, default off), one new test file, one assertion count in `tests/test_a6700_cp_seq_reply.py`. Two observer-free `tools.research.a6700_run` runs (r31-on, r32-ctl), one at a time. Read-only Ghidra on `/appFw.so` (instance `a6700-appfw-full`, port 8090; no save, close, rename or write). No camera, USB, SD, `/dev/mem`, service mode or firmware write. Focused tests only; no full suite. Not pushed.

Labels: **[O]** observed (source line, Ghidra address, model.log line, hash); **[I]** inference from [O]; **[A]** assumption; **[U]** unknown.

## 1. Question

1. Who sends `0x909A015A` cmd `0x0127`, and does the sender wait for a reply, or is it send-only?
2. What does the guest do with a reply or a completion for that row, and what must the CP produce?
3. If the row is send-only, where does the boot go next, and is the next row decoded?

## 2. Decode of the sender (read-only Ghidra) [O]

Instance `a6700-appfw-full`, program `/appFw.so`.

* `FUN_035b45cc` (Ghidra; ELF 0x34b45cc, the `§6.2` table row `0127`; 22 instructions). It builds a 12-byte body on the stack: `u16 0x2500` at +0x00, `u16 0x0127` at +0x02, `u16 0x000c` at +0x04, `u16 0x0001` at +0x06, `u32 0x802a0116` at +0x08 (`mov w0,#0x116; movk w0,#0x802a,lsl#16; str w0,[x29,#0x28]`). It calls `FUN_035ac8e8` (`0x035b4610`), then stores 0 to its output (`str wzr,[x19]`) and returns. The output is not read by this function. The body equals the observed payload `00 25 27 01 0c 00 01 00 16 01 2a 80` **exactly** [O].
* `FUN_035ac8e8` (142 instructions). It calls `0x0186cb00` with qid `0x909A015A`, copies the body with `0x0186a1c0`, sets the message src from the global `[0x14264000+0xf4]` (`DAT_142640f4`, the thread-B qid) with `0x0186a390`, sends with `0x0186b660(qid)`, and takes the assert block only on a failed send. It never calls a receive or a wait, and it passes no reply buffer [O, disassembly]. The src assignment is read as `osal_set_msg_src` [I].
* `FUN_035acf20` (thread B, Ghidra 0x035acf20, the receive loop on `DAT_142640f4`). It accepts class `0x2500` only for cmd `0x8123` or `0x8124` (`add w0,w0,#0xffff7edd`, i.e. cmd - 0x8123 in {0,1}) and class `0x2003` with message 0x8201. Every other message is consumed and the loop re-enters [O]. Thread B holds no state that waits for a `0x0127` completion, and the `0x0127` row needs no CP-side answer [I].
* Caller chain (`a6700_strmap callers`, depth 3): `FUN_035b45cc` <- `FUN_03595c04` (site 0x3595c2c, d1); `FUN_03595c04` <- `FUN_0332933c` (site 0x33297e8, d2) and `FUN_0332dfa4` (site 0x332e46c, d2); then `FUN_03330fd8` (site 0x3330fec, d3). Indirect calls are not resolved (27077 sites), so the caller chain is partial [U]. The boot does reach this row, so this chain is on the boot path for this run [O].

**Answer:** the `0x0127` sender is send-only. It never waits for, reads, or stores a CP answer. The CP side is the transport ack only. An ACK-only act is the claim the guest needs, and no reply or CP state is modelled. The decode table in `artifacts/a6700-boot/analysis/cp-seq-rpc-family-decode.md` lists `0127` as send-only, src `DAT_142640f4`, and agrees with this decode [O].

**Caveat on src.** The decode table and the disassembly say the src is the global thread-B qid. The live row carries src `0x81CF6195`. Other `0x909A015A` rows in the same run carry different `0x81CF....` values (`61cc` for cmd 0x0102, `61cd` for cmd 0x0109; `r30-on` model.log lines 422, 591), so the src is allocated per boot in the `0x81CF` dynamic-qid range. The matcher therefore checks `src != 0` and `(src >> 16) == 0x81CF`, not one fixed value. This is a deliberate deviation from the exact-src style of the other img rows [A].

## 3. Change [O]

* `sony-a6700.c`: property `cp-adf-svc909a-0127` (machine field `cp_adf_svc909a_0127`, CP field `adf_svc909a_0127`, counter `svc909a_0127_acks`), new action `A6700_CP_ACT_SVC909A_0127` (consume + LOW ack only, not in `need_msg`), matcher `a6700_cp_svc909a_0127_is_request` (dst 0x909A015A, len 12, rawlen >= 12, src 0x81CF range and non-zero, `w0 == 0x01272500`, `w1 == 0x0001000c`, `w2 == 0x802a0116`), bound `A6700_CP_SVC909A_0127_BOUND` (8). The case block runs before the cp-seq shape and only with `stage >= 3` and `adf_status_reply`. A near miss (any cmd 0x0127 header that is not the exact row) is a named refusal. The property requires `cp-adf-status-reply=on` (machine check). Default off: with the flag off the block is skipped and the refusal text is unchanged.
* `tests/test_a6700_cp_adf_svc909a_0127.py` (new, 12 tests: live row, other cmds, neighbouring tail words, src range, length, dst, and source-level plumbing, need_msg and ordering).
* `tests/test_a6700_cp_seq_reply.py`: the flag-gated return count in the pre-016a prefix goes from 5 to 6, with a comment. The count test pins the flag-off refusal, and the new gate is skipped with the flag off.
* `git diff --stat` before the run: `emulators/qemu-a6700/hw/arm/sony-a6700.c | 98 +++++++++++++++++++++++++++++++++` (98 insertions, 0 deletions) [O].
* Build: `sh emulators/qemu-a6700/install_machine.sh ~/qemu-a6700-build/qemu-10.0.0` (rc 0, `cmp` with the repo file matched), `ninja -j8 qemu-system-aarch64` (rc 0, log `~/qemu-a6700-build/e56-build.log`). Binary copied to `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e10h-svc0127`, sha256 `269491e79f1053f74f711ba3c8f4e22ecebbe9b67c3d9d95febdea17ba3cee36`. `strings` shows the property description `E9337: ack the 0x909A015A cmd 0x0127 ...` [O].
* **Renaming after the run.** The E-ID in comments and the property description was first written as E9337, which is the ID of the F28 record `docs/evidence/9337-a6700-f28-boot-cpu-dw-pcie-config-spin.md`. The source and tests were then renamed to E9338 (text only, `Edit` replace-all in the three files). The build tree was re-synced and rebuilt (rc 0; the new binary contains the E9338 description). **The receipt binary `e10h` was not rebuilt and still contains the E9337 wording.** The logic is unchanged by the rename. The 132 focused tests were rerun after the rename: `OK` [O]. Test list: `tests.test_a6700_cp_adf_svc909a_0127 tests.test_a6700_cp_adf_imgqueue tests.test_a6700_cp_adf_img40fb tests.test_a6700_cp_adf_img4084 tests.test_a6700_cp_adf_img4023_pair_b tests.test_a6700_cp_seq_reply tests.test_a6700_cp_adf_status tests.test_a6700_cp_svc909c`.

## 4. Runs [O]

Script: `scratchpad/run_e10h.sh` (copy of `run_e10g.sh`, binary `e10h-svc0127`, the r30 flag set plus `cp-adf-svc909a-0127=on` for r31). Control: `scratchpad/run_e10h_ctl.sh` (same binary, the new flag removed). Emmc `artifacts/a6700-boot/emmc-full-live2.img` (the same base). Watcher `head_freeze_watch.py` (freeze 45 s, silence 60 s, min head 20). One guest at a time.

| run | binary | flag | result |
|---|---|---|---|
| r30-on (E9336) | e10g-img4028b | off | 40fb pair E acked, 4028 pair B acked, head 56 refused (cp-seq tripwire on 0x909A015A cmd 0x0127), STOP head 56, wall 144.1 s |
| r31-on | e10h-svc0127 | on | 0x909A015A cmd 0x0127 **acked** at head 56 -> 57 (`model.log` 710-712: `svc 0x909A015A cmd 0x0127 ack ... (acks 1/8)`). The ring has 62 slots (`A6700_CP_RING_N` 62), so the run continues through heads 57-61 and then wraps. STOP at head 27 on the second lap (wall 141.0 s, watcher `head-freeze head=27 unchanged 45.1 s`, runner exit -9 from the watcher). The stop row is `0x92840747` cmd 0x0330 (see section 5). |
| r32-ctl | e10h-svc0127 | off | Same binary, flag removed. Stops at head 56, `cp-seq TRIPWIRE` on 0x909A015A cmd 0x0127 (wall 154.1 s). Arrival sequence matches r30-on except for 3 lines. |

Comparison [O]: the arrival list of r32-ctl and r30-on differs in 3 lines. The arrival list of r31-on first differs from r32-ctl at arrival idx 58 (after the idx 56 0x0127 row, line 121 of the arrival extract: an AP-side `0x9092083f` message with len 36 in r31 and len 8 in r32). So the flag changes the trace only after the 0x0127 row. The new branch runs only for dst 0x909A015A with cmd 0x0127, and r32-ctl shows that the binary without the flag is the same as r30 [O]. The divergence after head 56 is the consequence of the ack, not of a change in another row.

Heads 57-61 in r31-on were consumed by rows that were already modelled before this record (the OSD 0x9281074E `0x2001` request, replied at head 57 -> 58; an ICDT resolve request on 0x9061003C at head 58; and the usual AP-local ring traffic). These are not new decodes in this record [O].

## 5. The next boundary [O]

Head 27 on the second lap, `model.log` 782, 790, 798, 810, 831: `cp-seq TRIPWIRE ch 0 mode 0 head=27 ... dst=0x92840747 len=10 src=0x81cf61d0 w0=0x0330200d w1=0x8001000a`. Payload `0d 20 30 03 0a 00 01 80 08 00`. The refusal names "SEQ 0x92840747: not the adf_set_hdmi_format 0x032f row" (trips 1 to 17). The request stays queued and is never acked.

The cmd is `0x0330`. The decode table `artifacts/a6700-boot/analysis/cp-seq-rpc-family-decode.md` lists it as `adf_set_volume` (§4 or §5 row `0330`, sender `0x34b2604`, len `0xa`, outlen `0xc`, **WAIT** (scoped qid), mapper A on `out+0x8`). Its callers include `sequence_change_volume` (`0x3237784`), `sequence_set_voicememo_volume` (`0x34699a8`) and `sequence_start_voicememo_play` (`0x347956c`). This is a **reply-required** row. [I] from the table; this record did not re-decode the 0x0330 sender in Ghidra.

Under the stop rule of this frontier, a reply-required row is not acked. Sending a zero reply would fabricate the volume state the guest reads, and the table's status word is at `out+0x08`. Required contract for the next step: the reply is a 12-byte message to the request src (`0x81cf61d0`), status word at `+0x08`, and the CP-side volume state must be decided before any reply. **No reply and no state were produced in this record.**

## 6. Assumptions, failures, repeatability

* [A] The `0x81CF` src range is the dynamic-qid contract (section 2). The live src is the only observed value for cmd 0x0127 (one arrival), so the range has n = 1 of evidence.
* [A] The LOW ack is the transport ack the existing img-queue rows use. No CP-side state is modelled.
* [U] The full caller chain of `FUN_035b45cc` above depth 3, and whether any caller reads the output word, are not traced (the output is a constant 0).
* [U] Whether the 0x0330 `adf_set_volume` row is needed for the boot to reach head 62 is not decided. The run stops before it.
* [O] Failures: the first r31 run stopped at head 27 and was not a failure of the new code (the flag path ran and acked). The rename after the run left the receipt binary with the E9337 wording (section 3).
* Repeatability: one run per arm (r31-on, r32-ctl). The r32 control matches r30 except for 3 lines. No repeat run for timing.

## 7. Next boundary

1. Decode the `0x92840747` cmd `0x0330` sender `adf_set_volume` (ELF 0x34b2604; Ghidra 0x35b2604): confirm the WAIT and mapper A, the reply size and status word, and the callers `sequence_change_volume`, `sequence_set_voicememo_volume` and `sequence_start_voicememo_play`. Only if its shape is send-only may an ACK be added. Otherwise record the reply contract and stop, as in section 5.
2. The map area `qemu-a6700` gains E9338 (`docs/map/sources/qemu-a6700.toml`). The HANDOFF is in `docs/a6700-cp/NEXT_SESSION.md`.
