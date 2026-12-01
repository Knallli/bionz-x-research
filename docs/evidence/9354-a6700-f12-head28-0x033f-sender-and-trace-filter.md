# E9354 - F12 head 28 row `0x92840747 len 8 cmd 0x033f`: sender not identified, reply not provable (no opt-in); log-only `ap-send-trace-dst-w0` added, flag-off and flag-on controls unchanged

Date: 2026-12-01. Scope: frontier F12 after E9352. The row after the answered `0x9059000e` set_timecode row is `dst=0x92840747 len=8 src=0x81cf61cd`, payload `0d 20 3f 03 08 00 01 80` (ADF cmd 0x033f). This record tries to name its AP sender and to decode its CP reply. It registers one log-only tool change and runs the regression controls on it.

Decision: no reply opt-in. The sender is not identified by the thread dump at the send. The CP handler is not decoded, and the repo already classes cmd 0x033f as data-returning (sony-a6700.c section 9.1), so a constant reply is not provable. The row stays refused, and the boot stops at head 28 as in E9352.

Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Inputs and identities

* Base `artifacts/a6700-boot/emmc-full-live2.img` (E9349 identity) [O, not recomputed].
* Kernel `artifacts/a6700-boot/vmlinux.bin`; AP `appFw.so` and `libosal_uipc.so`, `libosal_utm.so`, `dataflowInfraFramework.so` from `artifacts/a6700-boot/analysis/usr_full/lib/` [O].
* CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` [O].
* Machine options: the E9352 `vt-on` set (saved in `artifacts/a6700-boot/h28-base-opts.txt`), which includes `cp-vdf-timecode=on` [O].
* Binaries (`artifacts/a6700-boot/qemu-snapshots/`):
  * `qemu-system-aarch64-f12-vdftc`, SHA-256 `d4ebcff7...` (E9352), used by `h28-st1`.
  * `qemu-system-aarch64-h28-w0`, SHA-256 `5643a179...`. Built in the private F12 tree from the working-tree `sony-a6700.c` (this record's change) and the HEAD `sony-a6700-cp.c` (`git show HEAD:...`). The tree's CP file was not the HEAD copy before this build; it was replaced, so the F25 working-tree CP changes are not in this binary [O].

## 2. Change: `ap-send-trace-dst-w0` (log-only, default 0)

* Needs `ap-send-trace-dst=<qid>`. A thread dump is taken only for a send whose dst matches and whose payload word 0 (first four payload bytes, little endian) equals the value. Default 0 means any payload, so the default is the E9352 behaviour.
* Reason [O]: the 4-dump bound of `ap-send-trace-dst` was spent on the earlier `0x92840747` sends (#65, #66, #68 and one more) before the `0x033f` row at #153. `h28-st1` therefore had no dump for the row.
* Code: `sony-a6700.c` (machine state `ap_send_trace_dst_w0`, pciedma `send_trace_w0`, property, a check that it needs `ap-send-trace-dst`, and the dump condition in `a6700_st_log`). `pay[64]` is zeroed so the check never reads stale bytes. No write to guest memory [O, code].

## 3. Runs [O]

Observer-free `tools.research.a6700_run` in every run: no gdbstub, no HMP, no `-S`, no single-stepping. Gates `--stall-after 60 --max-wall 200 --keep-big-logs`.

| run dir | binary | extra flags | verdict | head | row `0x92840747 len 8` | last UART line |
| --- | --- | --- | --- | --- | --- | --- |
| `h28-st1` | `f12-vdftc` | `ap-send-trace=on,ap-send-trace-dst=0x92840747` | stall at 146.0 s wall | 28 | refused by the SEQ tripwire | `uipc_stat_kernel.txt Created.` 168.440656 |
| `h28-st2` | `h28-w0` | `ap-send-trace=on,ap-send-trace-dst=0x92840747,ap-send-trace-dst-w0=0x033f200d` | stall at 153.8 s wall | 28 | refused | same |
| `h28-ctlA` | `h28-w0` | E9352 set with `cp-vdf-timecode=off` | stall at 151.6 s wall (parallel) | 27 | refused ("destination not in the allow-list") | `uipc_stat_kernel.txt Created.` 168.440647 |
| `h28-onB` | `h28-w0` | E9352 set (cp-vdf-timecode=on), no trace | stall at 151.7 s wall (parallel) | 28 | refused, the next row after one ack | same as `h28-st2` |

Notes: `h28-ctlA` and `h28-onB` ran in parallel. The `0x9059000e` ack count is 0 in `h28-ctlA` and 1 in `h28-onB`, which matches E9352 (`vt-ctl` 27, `vt-on` 28). The trace run `h28-st2` has one dump (for #153); `h28-st1` and `h28-st2` both stop at head 28. The flag-off control is therefore the regression control for the new binary: the default boot head is unchanged.

Expected row written before the run (AGENTS section 3): the next refused row is `0x92840747 len 8 cmd 0x033f`, src = the sequence_boot reply qid of the set_timecode row. Confirmed in all four runs [O].

## 4. Sender trace of the `0x033f` row [O, partial]

* Send order [O]: #152 is the `0x9059000e len 52` set_timecode row, `src=0x81cf61cd` (E9352 sender). #153 is the `0x033f` row with the same src, so the qid is reused right after the set_timecode reply is retired.
* The dump at #153 shows no thread with `0x81cf61cd` or the `a0a0a0a0` marker in its syscall registers. In E9352 that header identified the waiting sender; here no thread is shown waiting on the qid at send time [O-neg].
* The thread `SeqQueueCommon` (state 0) has an EL0 chain through appFw `0x3230468` (sequence_boot::run_i), `0x3494a30` (wrapper), `0x34b1474`, libosal_uipc `0x38d8` and libosal_utm `0x1184`. The frame `0x34b1474` lies in the function at `0x34b1420`, which sends a `0x9059000e` cmd `0x020b` row (16 bytes) after `bl 0x2d1aed0`. No `0x020b` send appears up to #153, so this is a different row in flight; the chain does not name the `0x033f` sender [I].
* Static (offline, Capstone, read-only): the header word `0x033f200d` is not a literal, and the `mov w,#0x33f` immediates at `0x3400ab0/aec/af4` and `0x34b3bac` are assert/log arguments, not sends. The AP image has the symbol `model::sequence_boot::adf_get_func_i()`, which fits a parameterless query. This is [I].
* Frame resolution used a scratch script (not committed) that matches each frame's 32 code bytes against the AP ELFs; every appFw frame above has a unique hit [O].

## 5. CP reply and hardware dependence [O/U]

* The CP handler for cmd 0x033f is not decoded. The reply contract, the status word and any hardware dependence are [U].
* `sony-a6700.c` section 9.1 (existing record) classes 0x033f with 0x0326, 0x0327, 0x033e, 0x0346 as data-returning: a zero reply "would fabricate peak level / directivity / face-recognition state". No constant-reply proof exists, so no opt-in is added (AGENTS section 3 and 9).

## 6. Findings

1. [O] The new `ap-send-trace-dst-w0` filter lets the bounded dump reach a chosen row. It does not change the boot: heads and UART lines match the controls.
2. [O] The `0x033f` row is refused by the SEQ tripwire in all runs; the head stops at 28 (E9352 boundary).
3. [O-neg] The dump at the send does not identify the `0x033f` sender. Its waiting thread is not captured at send time.
4. [I] The sender is on the sequence_boot path after the set_timecode reply, with the same qid; the query is probably `adf_get_func_i`. Not confirmed. **Superseded by E9356:** the row is `MSG_ID_INFRABB_ADF_SYS_GET_SYSTEM_SOUND_ADDRESS` (wire 0x033f), not `adf_get_func` (PRC_GET_FUNC is 0x0328).
5. [U] The CP reply for 0x033f; the qid of the wait; whether the reply is hardware-dependent.

## 7. Limits and repeatability

* One trace run (`h28-st2`) and the regression control pair (`h28-ctlA`, `h28-onB`) on the new binary. Not repeated further.
* The thread dump is taken at the send by design. A dump at the wait (for example on a later row, or a reply-side filter) is not implemented.
* [A] Dump bound 4 and THREAD_SIZE 16 KiB, as in E9352.

## 8. Next boundary

1. Trace the `0x033f` waiter with a dump taken when the thread is blocked: `ap-send-trace-dst` on the reply dst or on the next row, with `ap-send-trace-dst-w0`. Or trace the `adf_get_func_i` callers statically.
2. Decode the CP ADF handler for cmd `0x033f` (dispatch from ring qid `0x92840747`, what it returns and from which state). Only a constant, hardware-independent reply can become an opt-in. If it reads device state, the next step is a register-level model (AGENTS section 9).
3. The ring stays full (62 slots) in both arms, as in E9352.

## 9. Commands

* Build: copy only `emulators/qemu-a6700/hw/arm/sony-a6700.c` into `~/qemu-a6700-build/f12/qemu-10.0.0/hw/arm/`, `git show HEAD:emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` into the same tree, then `ninja qemu-system-aarch64` in its `build` dir. (`install_machine.sh` was not used: it copies the working-tree CP file.)
* Trace: `A6700_EMMC=<abs>/emmc-full-live2.img QBIN=<abs>/qemu-system-aarch64-h28-w0 venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/h28-st2 --machine-opts "<h28-base-opts.txt>,ap-send-trace=on,ap-send-trace-dst=0x92840747,ap-send-trace-dst-w0=0x033f200d" --stall-after 60 --max-wall 200 --keep-big-logs`.
* Controls: the same with `cp-vdf-timecode=off` (`h28-ctlA`) and without the trace flags (`h28-onB`).
