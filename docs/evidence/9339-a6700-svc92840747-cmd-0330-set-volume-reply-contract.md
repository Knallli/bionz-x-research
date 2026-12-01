# E9339 - the 0x92840747 cmd 0x0330 adf_set_volume row is a verified blocking RPC (WAIT, infinite timeout, 12-byte reply, status u32[+0x08] mapped with 0 = success); the CP handler is not decoded, so no ACK is added and the boot is not advanced

Date: 2026-12-01. Scope: frontier F12 after E9338 (second-lap head 27 on `0x92840747` cmd `0x0330`, len 10, src `0x81cf61d0`, refused and queued). This record decodes the appFw sender read-only and decides whether an ACK can be made from original code. Decision: **no ACK**; the reply contract is recorded and the boot is not advanced.
Changes: this documentation record, the `qemu-a6700` map source and the handoff documents only. No emulator, test or binary change, no run. Read-only Ghidra-derived disassembly of `appFw.so` (`tools.research.a6700_disasm`, static file) and `tools.research.a6700_strmap` queries; no write to the Ghidra instance. No camera, USB, SD, `/dev/mem`, service mode or firmware write.

Labels: **[O]** observed (address, disassembly, file); **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Question

1. Is the sender of `0x0330` (ELF `0x34b2604`) really a reply-required call, with a reply buffer, a wait and a timeout?
2. What status does the guest read, and what does the guest do with it?
3. Can the CP-side reply be produced from original code, deterministically and without hardware state? If yes, may an opt-in ACK be added?

## 2. Sender `adf_set_volume` at ELF 0x34b2604 [O]

Disassembly of `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` (the same file the decode table uses; sha256 as in `docs/a6700-cp/F12_STATIC_SEQUENCE.md`):

* Arguments: `x0` = pointer to a 32-bit enum (`ldr w1,[x0]`, bounded `cmp w1,#0xf`, jump table at `0x40a5ed8`), `x1` = caller output pointer (`str w0,[x23]` at `0x34b26b8`).
* Request body on the stack at `x29+0x40` (10 bytes): `u16 0x200d` (+0x00), `u16 0x0330` (+0x02), `u16 0x000a` (+0x04), `u16 0x8001` (+0x06), `u8` volume code at +0x08 (written from the jump-table result, default `0x10`, byte at +0x09 zeroed by `strh wzr,[x29,#0x48]`). Header and length match the observed payload `0d 20 30 03 0a 00 01 80 08 00` [O, model.log of E9338 r31-on].
* Qid `0x92840747` (`mov w0,#0x747; movk w0,#0x9284,lsl#16`), `w2 = 0xa`, `w4 = 0xc` (reply length), `x3 = x29+0x50` (a non-NULL stack reply buffer, `add x3,x29,#0x50` at `0x34b2688`), `str wzr,[x29+0x58]` (status slot pre-zeroed, `0x34b26a0`).
* Call `0x34ad058` (the shared send-and-wait wrapper, same as `FUN_035ad058` in E9336/`cp-seq-rpc-family-decode.md` §5).
* After the call: `ldr w0,[x29+0x58]` (= reply `u32[+0x08]`, i.e. `out+0x08` of the 12-byte buffer), `bl 0x34aada8` (the status mapper), then `str w0,[x23]`.

**WAIT verified [O]:** `0x34ad058` (1) allocates a scoped reply qid into `x29+0x70` (`bl 0x2d1aed0`, kind `2`); (2) calls the send `0x176cb00` (qid, body, len, `w3=1`), which allocates the message object into `x29+0x78`; (3) copies the body (`0x176a1c0`, `w26` = 10 bytes), sets the message src from the reply qid (`0x176a390`, `w1=[x29+0x70]`) and sends with `0x176b660(qid)` (`0x34ad20c`); (4) **waits**: `0x176b500(reply qid, &slot, timeout = -1)` at `0x34ad2b0`, `mov w2,#-1`, i.e. an unbounded wait (the OSAL import is named in `artifacts/a6700-boot/analysis/appfw-uxengine-init.md` §12 as OSAL; the stub is an indirect `br` through the GOT, so the exact symbol is [I]); (5) copies `w24` = 12 bytes of the reply body into the caller buffer (`0x176a1c0`, `0x34ad2c4`), frees the message (`0x176cde0`) and returns. If the send fails, the wrapper takes an assert block (`0x34ad0b4` path, line 0x384) and does not wait; if the message object is NULL it takes an assert block (line 0x386). These failure paths are not a success and are not used here [O].

So the row is **reply-required and blocking**: the boot thread parks in the wait until a reply arrives on the scoped qid. The table's `WAIT (scoped qid)`, 12-byte reply and `mapA(out+0x8)` are **confirmed** for this sender [O]. The reply is addressed to the request src (`0x81cf61d0` in the live row), because the reply qid is the one the wrapper set as the message src and the wait is on that qid; the reply's source field is not checked by this wrapper [I].

## 3. What the guest does with the status [O]

`0x34aada8` (the status mapper, call site `0x34b26ac`) returns `0` for status `0` (`cbz w0,#0x34aaed4` at `0x34aadf0` leads to `mov w19,#0` and return `0`) and returns a non-zero error code for the other values it recognizes (`0x6c`, `0x6d`, `0x70`, `0x74`, `0x7d`, `0x7e` ... per the branch table at `0x34aadf8`-`0x34aaff0`). The mapper's `w0 == 0x00590001` branch (`0x34aafdc`, `0x6c`) is the first non-zero arm. Only status `0` is success [O]. The caller of `0x34b2604` receives this value through `*x23`. **What the callers do with a non-zero value is [U]**: the three callers (`sequence_change_volume` `0x3237784`, `sequence_set_voicememo_volume` `0x34699a8`, `sequence_start_voicememo_play` `0x347956c`) were not traced past the output word in this record.

## 4. Can the CP reply be produced from original code? [U] — not decided, so no ACK

The reply status is decided by the CP side (`cpapp-b.bin`, `artifacts/a6700-boot/cp-fw/cpapp-b.bin`). Read-only attempts in this record:

* `tools.research.a6700_strmap search` on the `a6700-cp` strmap for `volume`, `audio`, `glee`, `codec`, `adf` and `0x0330`: **no matches** (the CP strmap has no volume or codec strings). The only `volume` hits are AP-side (`appFw.so`) and the `bsa_server` legacy map.
* Byte scan of `cpapp-b.bin` (17,892,024 bytes): the request header `0d 20 30 03 0a 00 01 80` occurs **0 times**; `30 03 0a 00` occurs 0 times; `0d 20 30 03` occurs 0 times. A movz `#0x330` (A64) and a movw `#0x330` (ARM32) scan found 0 hits. The CP dispatch for cmd `0x0330` is therefore **not** a literal table entry or an immediate load in this blob, so its handler was not located [O, negative scan; not a proof of absence].
* The AV-side glee audio driver (`glee_drv_set_volume` `0x63620e74`, E0784) is a different image and is not the CP handler for the `0x92840747` queue [I].

The CP status for set_volume is most plausibly the result of programming an audio codec or DSP volume register (hardware-facing), which would make a zero reply a fabricated hardware result. The contract says a zero reply to an undecoded reply-required row is not allowed (E9338 §5, `docs/a6700-cp/NEXT_SESSION.md`). The condition for an ACK ("the real CP handler is statically decoded and its reply is deterministic and independent of hardware state") is **not met**.

## 5. Decision and contract [O]

* **No ACK. No emulator change.** The `0x0330` row stays refused and queued at head 27 (second lap). No new binary, no run, no test change. The E9338 receipt binary `e10h-svc0127` is unchanged.
* **Recorded reply contract** for a future opt-in (not implemented): reply to the request src (live `0x81cf61d0`), length 12 (the wrapper copies 12 bytes; reply length is `>= 12`), status word `u32[+0x08]`, and success requires status `0` (mapper A, §3). Header words `+0x00..+0x07` are copied to the caller buffer but not validated by the sender. The wait is unbounded (`-1`), so a missing reply parks the boot thread rather than failing.
* **Open boundary (for a future step):** the CP handler for `0x0330`, and whether its status is a constant `0` or depends on a codec or DSP state. Candidate next steps: (a) a Ghidra `a6700-cp` (8091) query for the cmd dispatch of the ADF request family (the same family as the `0x032f` and `0x0327` rows of `cp-seq-rpc-family-decode.md`), (b) a byte scan of `cpapp-b.bin` for a `u16 0x0330` inside a dispatch table with a different header layout, (c) the three callers' use of the output word, to learn whether a non-zero status is fatal in the boot path.

## 6. Assumptions, failures, repeatability

* [A] The reply body copied to the caller buffer is the status source; the wrapper reads `+0x08` of the same 12-byte buffer (`ldr w0,[x29+0x58]`, `x29+0x58 = x29+0x50 + 8`). Verified by address arithmetic on the disassembly [O].
* [A] `0x176b500` is the OSAL wait on a message queue. Its name comes from the uxengine note (§12) and the call shape (qid, slot, timeout), not from a symbol table [I].
* [U] The status word values beyond `0` (the mapper arms) are not tied to CP causes.
* [U] The effect of a non-zero status on the three callers.
* [O] Failures: none in this record; no run was made.
* Repeatability: static reading only. The disassembly commands are in §2 (`tools.research.a6700_disasm disasm <appFw.so> --addr 0x34b2604 --count 60`; `--addr 0x34ad058`, `0x34ad14c`, `0x34ad1e8`, `0x34ad2a4`, `0x34aada8`, `0x176b500`).

## 7. Next boundary

Decode the CP-side `0x0330` handler (§5 candidates). Until then the row stays refused, and the F12 boot stops at second-lap head 27. Do not send a zero reply.
