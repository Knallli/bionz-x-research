# E9373 - ILCE-6700 CP: cp_log_trace plugin reported 0 events because only the AArch64 register view is offered; ADAM_BOOT is reached, ADAM_READY is not in 60 s

Date: 2026-12-03. Scope: milestone M4 (CP ready) and the log channel `0x8F013A`. Labels: **[O]** observed; **[I]** inference; **[U]** unknown. Sources: `artifacts/a6700-boot/analysis/notes/f25/2026-12-03_handoff_m2_m4.md` and `2026-12-03_log_channel_8f013a_decode.md`. Plugin commit `46e2c2b4`, fix `dab432b3`.

## 1. Plugin fix [O]
The plugin API of this QEMU build offers the CP vCPUs only the AArch64 register view (x0..x30, 280 registers), so `reg_ok` was false and every callback returned silently (the earlier `EXIT events=0` of E9372-era run `f25-e9372-log2` was not a negative). Fix (log-only): the hit is reported with `regs=unavailable` and a stderr diagnostic. r0..r3 and lr stay unreadable through the plugin; `cp-pc-sample` provides registers. Validation: `at=612240` fires (40 events in 40 s, cpu 0); `at=558cec` fires (flood). `nullrange=lo-hi` was added; untested for hits.

## 2. Milestones (run `f25b-P3`, config D, no link, 60 s wall) [O]
`0x153E84` (ADAM_BOOT) hit on cpu 1, `0x153F90` (printer) hit, `0x153FF2` (send site) hit; `0x1548EC` (ADAM_READY) NOT hit in 60 s. The return value `0xFFFFFC04` cannot be read.

## 3. Static decode of the log channel (Ghidra read-only, `cpapp-b.bin`) [O]/[I]
The printer `0x153F90` sends synchronously through `osal_snd_sync_msg` (`0x558CEC`) to qid `0x8F013A`; with no registered callback the call returns `0xFFFFFC04` and drops the message. No registrant with low half-word `0x013A` exists among the 48 `0x558884` and 55 `0x5586A4` callers (run-time-built ids not excluded [U]). [I] The milestone text has no static consumer (this supersedes the E9359 reading "queued and not drained"). ADAM_READY is the NB transfer completion callback on success; it signals nothing to the AP. [U] NB archive source (`adam_na.bin` absent in all images); ADAM_READY plausibly needs flash content.

## 4. Next
Rerun the plugin without the `558cec` flood and with full inputs (config E) for 150 s; read `0x153FF2` return via `cp-pc-sample`; settle the NB source.
