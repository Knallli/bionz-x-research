# E9341 - the 0x92840747 cmd 0x0330 adf_set_volume receiver is the CP audio ADF output path (string-located, not decoded); no ACK, boot stays at second-lap head 27

Date: 2026-12-01. Scope: frontier F12 after E9339 (reply contract recorded; CP handler not located). This step looks for the real receiver of queue `0x92840747` cmd `0x0330` in `cpapp-b.bin` and decides whether a reply is allowed.

Decision: **no ACK, no emulator change, no run.** The receiver is now located by string, which corrects the E9339 claim that cpapp-b has no volume strings. The status path is not decoded (no function boundary at the handler), and the strings show the status is produced by audio hardware wrappers, so a fixed zero reply would be a fabricated hardware result.

Changes: this record, the `qemu-a6700` map source and the handoff documents only. No emulator, test, binary or run change. No camera, USB, SD, `/dev/mem`, service mode or firmware write.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Inputs and tools

* Sender contract: E9339 (`appFw.so` ELF `0x34b2604`, reply-required WAIT, 12-byte reply, status `u32[+0x08]`, `0` = success).
* Ghidra a6700-cp instance (`project a6700-cp`, port 8091, program `/cpapp-b.bin`, read-only string search and a function lookup; no rename, no save).
* Map queries: `python3 -m tools.research.knowledge_map query 0x92840747` (the system `python` is absent from PATH; the repo `venv/bin/python` exists but was not needed).
* Strmap check of E9339 was repeated only through Ghidra string search; the earlier strmap "no volume strings" result was not reproduced.

## 2. Receiver ownership [O]

Ghidra string search on `/cpapp-b.bin` (regex `(?i)volume|codec|audio|sound|adf|set_vol|vol_`, 2640 hits; and `(?i)volume|AdfCmdOutput|...`):

* `0x001762e8` `[ADF]SET_VOLUME Err msg->vol %x` (the SET_VOLUME message handler, logs the requested volume word `msg->vol` on error).
* `0x001996d4` `[ADF][SYSND][ERR]SET_DEFAULT_VOLUME Err vol %x`, `0x001997a4` `SET_DEFAULT_VOLUME SendComp Err`: the system-sound default-volume path sends a completion (`SendComp`), so the ADF command layer owns a SendComp reply path.
* `0x00197318` `[ADF][ADJ]ADJ_CMD_AVBB_ADF_VS_SET_OUTPUT_VOLUME`: an adjust command that carries the output volume.
* `0x00175084`/`0x00175674` `[ADF][OUT] SetOutputComp err %x replyId %x`, `0x0017019c` `[ADF]SendComp replyId=%x`: the output and completion machinery replies by `replyId`.
* `0x00175790`, `0x00175854`, `0x00175f34`: `SET_OUTPUT ... AVIO Err`, `AudioIp Err`, `SetOutputShoeComp ShoeErr`: the output path calls AVIO (audio I/O) and AudioIp wrappers that can fail with a hardware-side code.
* `0x00174bac` `ExecTemporaryMute SET_OUTPUT AVIO Mute`.

So the **real receiver of the `adf_set_volume` family is the CP-side ADF output/audio command layer in cpapp-b**, not the AP side and not a separate image. The E9339 claim "no volume or codec strings in cpapp-b" is **retracted**: the strmap query used earlier did not cover the `[ADF]` strings, and the Ghidra string index does. [O]

## 3. Why no reply is allowed yet [O]/[I]

* The status of `SET_VOLUME` is produced after the output path calls AVIO / AudioIp (`... AVIO Err`, `AudioIp Err`). Those are hardware-facing calls whose result depends on audio-device state. The reply status is therefore **not** demonstrated to be a constant independent of hardware state. [I]
* The handler's function boundary was not found: `get_functions` at `0x001762e8` returns "no function at or containing that address" in this raw CP program (no auto-created functions), so the status code path, the `SendComp` call and the value written to the reply were not decoded. [O]
* The `cp-seq-reply` family (E9216, `cp-seq-rpc-family-decode.md`) answers wait rows with a labelled [A] status 0; those were AP-side wait semantics without a decoded CP handler (E9292 C109 says the image dispatches on none of the three command words). That precedent is **not** strong enough to use here, because for the volume row the CP output path is known to reach audio hardware and the rule requires a hardware-state-independent status. [I]

Result: the rule "a reply is allowed only if the real handler is decoded and its status is deterministic and hardware-state independent" is **not met**. No opt-in is added.

## 4. Assumptions, failures, repeatability

* [A] The `[ADF]SET_VOLUME` string at `0x1762e8` belongs to the 0x0330 handler. It is an exact string match for the volume set path; the command word `0x0330` itself was not seen next to it. [U] until the dispatch is decoded.
* [U] Whether `SET_VOLUME` returns an AVIO result word directly, or the constant 0 on a fixed branch. The decode was not done.
* [O] Failures: no dispatch was found by byte/immediate search in E9339; this record's string search found the handler by name. Two earlier negative results (strmap, byte scan) are superseded.
* Repeatability: `search_strings` with the two regexes above on `/cpapp-b.bin` (program a6700-cp, 8091). The function lookup at `0x001762e8` is the reproducible failure.

## 5. Next boundary

1. Recover function boundaries in `cpapp-b.bin` around `0x001762e8` (manual disassembly from the raw image; the program has no auto-created functions at this address), decode the `SET_VOLUME` branch that writes the reply status, and show whether any AVIO/AudioIp result can reach `+0x08`.
2. Locate the dispatch of cmd `0x0330` (a `u16` compare or table entry) inside the ADF command switch.
3. Only if the status is a constant `0` on every branch (no AVIO/AudioIp result on the reply path), add a default-off exact opt-in (`cp-adf-svc92840747-0330`) per the existing pattern, with a 12-byte status-0 reply, a bound, tests and an observer-free run.

Until then the row stays refused and queued at head 27. Do not send a zero reply. Do not advance the boot on this row.
