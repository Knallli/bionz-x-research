# E9348 - the opt-in cp-adf-svc0330 acks and replies to the 0x92840747 cmd 0x0330 row: the boot passes head 27 and stops at head 28 on an undecoded 0x9059000E row (one observer-free run pair)

Date: 2026-12-01. Scope: frontier F12 after E9347 (CP reply to cmd 0x0330 decoded as the constant 12-byte body, dispatch link inferred). This record adds the default-off opt-in, builds the binary, and runs a flag-on arm and a flag-off control.

Decision: the opt-in is added and tested by one run pair. The flag-on arm acks the 0x0330 row at head 27 and publishes the 12-byte reply. The boot then stops at head 28, a row whose reply contract is not decoded. The next step is a static decode of that row, not a change to the 0x0330 contract.

Labels: **[O]** observed (run receipts, model log, disassembly, Ghidra query); **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and identities

* CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, 17,892,024 bytes, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` [O].
* Base image `artifacts/a6700-boot/emmc-full-live2.img` (same base as E9338). Its SHA-256 was not recomputed in this record; the runner's `gates.json` and `summary.json` in each run directory carry the run identity [U].
* QEMU tree `~/qemu-a6700-build/qemu-10.0.0`, with `emulators/qemu-a6700/install_machine.sh` (rc 0). `cmp` of the installed `sony-a6700.c` against the repository file matched [O].
* Binary `artifacts/a6700-boot/qemu-snapshots/qemu-system-aarch64-e57-svc0330`, SHA-256 `23f274e88cccdb0213185746fe66e013a0118961ea906e1cd051213ea139d3a4` (copied from `build/qemu-system-aarch64`, ninja rc 0, log `~/qemu-a6700-build/e57-build.log`). `strings` finds `cp-adf-svc0330` (the property and its prerequisite error text) [O].
* Source: `emulators/qemu-a6700/hw/arm/sony-a6700.c`, `git diff --stat` 135 insertions, 0 deletions [O].

## 2. Change (opt-in, default off)

* Machine property `cp-adf-svc0330` (field `cp_adf_svc0330`), copied to the CP stub as `adf_svc0330`. It needs `cp-adf-status-reply=on` (error exit otherwise) and applies at stage 3 only.
* Matcher `a6700_cp_svc0330_is_request`: `dst == 0x92840747` (A6700_CP_ADF_QID), `len == 10`, `w[0] == 0x0330200D`, `w[1] == 0x8001000A`, `raw[8] <= 0x10` [A], `raw[9] == 0`. A matched request with `src == 0` is refused. A near miss on the header (`w[0] >> 16 == 0x0330`) is refused with a named reason.
* Bound: `A6700_CP_SVC0330_BOUND` 8 acks [A]. The ninth match is refused.
* Action `A6700_CP_ACT_SVC0330`: consume, LOW ack, and a 12-byte reply through the shared publisher. The reply body is constant `04 20 11 83 0c 00 01 00 00 00 00 00` (E9347 section 4, FUN_006539A0). The reply source is `A6700_CP_ADF_QID`; `m->dst` stays the request's `src` (the scoped qid, E9339 section 2). The action is in the `need_msg` list, as the 0x0161 row is.
* The `raw[8]` range follows the owner's handoff. The volume function does not feed the reply (E9347 section 3), so the range is not needed for the reply. It is kept as an [A] refusal boundary, and the run does not test it.

The matcher and action mirror `cp-adf-svc9284` (E9304). No Python twin and no source-pin test were added, as the AGENTS rules require after the pruning in commit 5ee022df. Focused tests for the cp-adf rows no longer exist in this checkout.

## 3. Dispatch link: bounded Ghidra effort, not closed [O-neg] [A]

Bounded check, read-only, on the `a6700-cp` instance (port 8091, `/cpapp-b.bin`). No save, close, rename or retype.

* `get_functions` at `0x653988` (signature `FUN_00653988`, size 24): `caller_count 0`, callees `FUN_00176240` and `FUN_006539a0` [O]. The direct call graph has no caller, which is consistent with a table-indirect dispatch [O-neg].
* Raw scan of the image: the only word equal to `0x00653989` is at `0xcf0908` [O]. The words around it form 7-word descriptors (0x1c bytes) whose entries point at handlers in the `0x6536xx..0x653fxx` cluster, for example `0x653979`, `0x65397b`, `0x653989` at `0xcf0900..0xcf0908` [O].
* Pointer words into the descriptor area `0xcf0800..0xcf0a00`: 24 hits, with a 4-byte-spaced pointer array at Ghidra `0x10a9bb8..0x10a9bf8` (values `0xcf0864`, `0xcf089c`, `0xcf08b4`, `0xcf08d0`, `0xcf0900`, `0xcf0950`) [O]. No literal-pool word in the image equals a value in `0x10a9b00..0x10a9d00`, so that array's base is loaded by computed address [O-neg].
* No halfword `0x0330` in the descriptor area [O-neg].

The key that maps cmd `0x0330` to a descriptor index is not decoded [U]. The link from the row to `FUN_00653988` is therefore an assumption [A]. The run below is the only test of it: the 0x0330 row is acked and replied (section 4), and the handler's effect on the boot is observed.

## 4. Runs [O]

Both runs use the E9338 r31 flag set (the head-27 run) with the same base, one binary, and the same stall gate. The only difference is `cp-adf-svc0330`.

Command shape (run from the repository root, both in parallel, `venv/bin/python -m tools.research.a6700_run <rundir> --machine-opts "<set>,cp-adf-svc0330=on|off" --stall-after 60 --max-wall 200 --keep-big-logs`, with `A6700_EMMC=artifacts/a6700-boot/emmc-full-live2.img` and `QBIN` set to the binary above). The script is `/private/tmp/claude-501/-Users-simon-Fastdev-bionz-x-research/178e3312-e93a-44cf-8f61-b30f782f49cf/scratchpad/run_e57.sh`. No `--stop-on-uart` was used: the CP model log, not the UART, carries the head markers, and the UART has no head marker. No gdbstub, no HMP, no `-S`, no single-stepping, no trace.

| run dir | flag | verdict (summary.json) | last head | 0x0330 result |
| --- | --- | --- | --- | --- |
| `artifacts/a6700-boot/r40-on` | `cp-adf-svc0330=on` | `stall` at 160.3 s wall: no UART bytes for 60.1 s; QEMU terminated | 27 -> 28 | acked (acks 1/8), replied once (replies 1), `status +8=0`, to qid `0x81cf61d0` |
| `artifacts/a6700-boot/r40-ctl` | `cp-adf-svc0330=off` | `stall` at 159.8 s wall: no UART bytes for 60.1 s; QEMU terminated | 27 | refused (16 `cp-seq TRIPWIRE` lines on head 27, no ack, no reply) |

Both runs end by the observer-free stall gate, not by a success marker. The stall verdict is a gate, not proof of a hang (E9343). Both runs have the same UART end line, `[UDTR_MEDIA] end` (E9344's boundary), and the same `/nondev/rm2` line.

Flag-off control [O]: the same binary without the property stops at head 27 with the 0x0330 row refused on every retry (trips 1, 2, 4, 8, 16). That reproduces the E9338 head-27 refusal.

Flag-on arm, head sequence after the ack [O] (`artifacts/a6700-boot/r40-on/model.log` lines 274-285):

* line 274: `peer ack ... dst=0x92840747 len=10 src=0x81cf61d0 w0=0x0330200d w1=0x8001000a status 0 (acks 152, head 27->28)`
* line 275: `svc 0x92840747 ack (cmd 0x0330, len 10): adf_set_volume status row, 12-byte reply follows the shared publisher (acks 1/8)`
* line 276: `replied svc 0x92840747 cmd 0x0330 (reply qid 0x81cf61d0): message 12 bytes {status +8=0} to qid 0x81cf61d0 published ... (ring tail 33, msgs 33, ... acks 1 replies 1)`
* line 277 onward: the head stays at 28. A peer refusal repeats on `dst=0x9059000e len=52 src=0x81cf61cd`, the same refusal on every heartbeat (refused 1, 2, 4, 8, 16, 17, 22), with no ack.
* The absorbed AP receive-ack (line 278) retires the one published buffer (`msg buffer 0 dst=0x81cf61d0 delivery status 0, payload pulled=1; retired`).

The ring tail moves 30 -> 51 across the run (the 62-slot ring has not wrapped in this run) [O]. The run continues in the heartbeat log until the stall gate ends it at 160.3 s.

Arrival at head 28, from `model.log` line 780: `arrival ch 0 mode 0 idx 28: dst=0x9059000e len=52 src=0x81cf61cd pay16: cd 61 cf 81 a0 a0 a0 a0 01 00 34 00 18 00 00 00` [O].

## 5. Findings

1. [O] The opt-in acks exactly the decoded 0x0330 row at head 27 and publishes the decoded 12-byte reply. The head advances 27 -> 28 in the flag-on arm. The control stays at 27.
2. [O] Head 28 is not answered. Its row is `dst=0x9059000e`, `len 52`, `src=0x81cf61cd`. The first word repeats the src (`0x81cf61cd`), the second is the poison-like pattern `0xa0a0a0a0`, then `type 1`, `len 0x34` and `0x18`. This header looks like a 52-byte message. It is refused by the model's peer allow-list ("destination not in the allow-list"). It is not a row the emulator has a contract for.
3. [U] Whether row 28 is reply-required is unknown. Its sender is not decoded. Per the rule in E9339 and E9341, it is not acked and no reply is fabricated.
4. [A] The dispatch link from cmd 0x0330 to `FUN_00653988` (section 3) is consistent with the run: the row reaches the handler and the reply is accepted (the AP side retires the buffer). That is an observation of a reply, not proof of the dispatch key. The record keeps it at [A].
5. [U] Whether the reply body is what the AP sender needs beyond status `+8` is not observed. The AP retires the buffer with delivery status 0, which is the only AP-side confirmation in this run.
6. [I] The head-28 stall is a stop in the CP boot, not a finished boot. The verdict is a gate. Nothing about frames, OSD or the display is claimed.

## 6. Failures, limits, repeatability

* [O] Failed or partial checks, kept: the Ghidra caller check (`caller_count 0`), the `0x10a9bb8` array with no literal reference, and the absence of a `0x0330` halfword in the descriptor area.
* [A] `raw[8] <= 0x10` for the volume code, and `A6700_CP_SVC0330_BOUND` 8.
* [U] The key table and the meaning of the `0x10a9bb8` array.
* [U] The row-28 sender, its reply contract and its payload meaning.
* [U] The state of the 0x9059000E peer; the allow-list refusal is the harness's behaviour, not evidence about the AP.
* Repeatability: one flag-on and one flag-off run, the same binary, both by the stall gate. Reruns with the same command should reproduce the head-27 control and the head-28 stop. Not repeated in this record.
* Process: both runs were started by a wrapper script that ran them in parallel. Each run was ended by its own runner gate. No process was killed by name.

## 7. Next boundary

1. Decode the sender of `dst=0x9059000e len 52` (row 28) statically, with the Ghidra `a6700-cp` read-only tools and `tools.research.a6700_strmap`. Record its queue, length, reply buffer, blocking mode and the send primitive, as E9339 did for 0x0330.
2. Do not ack row 28 until the sender is decoded. If it is reply-required and the reply is not statically provable, stop there and document, as the owner's rule requires.
3. If the next wait is on hardware, plan a register-level device model from the decoded driver (AGENTS section 9). No canned replies.
4. Optional: decode the key table that maps cmd `0x0330` to the descriptor, to turn the section 3 assumption into an observation.
