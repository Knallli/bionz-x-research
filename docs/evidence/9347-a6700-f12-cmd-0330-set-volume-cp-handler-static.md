# E9347 - the CP handler of the 0x92840747 cmd 0x0330 SET_VOLUME row is decoded: its reply status is the constant 0 on every path and does not depend on the audio hardware call; decision (a), opt-in ACK with the decoded 12-byte reply is the next step (no emulator change, no run in this record)

Date: 2026-12-01. Scope: frontier F12 after E9341 (receiver located by string in `cpapp-b.bin`, status path not decoded) and E9339 (reply contract on the AP side). This record decodes the CP side, `cpapp-b.bin`, and applies the F12 decision rule.

Decision: **(a)**. The status is a constant on every path and independent of hardware. An opt-in ACK that emits the decoded 12-byte reply is justified. This record adds no code, no build and no run. The opt-in, its build, the single observer-free run and the evidence of that run are the next step (section 7).

Changes: this record, `docs/map/sources/qemu-a6700.toml` (claim C981), the handoff documents. No emulator, test, binary, or run change. No camera, USB, SD, `/dev/mem`, service mode, or firmware write. No Ghidra rename, save, or close.

Labels: **[O]** observed (disassembly, byte scan, Ghidra query result); **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Inputs and tools

* `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, 17,892,024 bytes, base `0x108000` (the Ghidra address of file offset 0 is `0x108000`; the raw image is ARM Thumb-2, [O] from `tools.research.a6700_disasm` header lines).
* Ghidra MCP `a6700-cp` (pid 23211, port 8091, program `/cpapp-b.bin`), read-only: `search_strings`, `get_functions` (callers, callees, signature, disassembly), no write.
* Ghidra MCP `a6700-headless` (port 8089, same `/cp/cpapp-b.bin`), read-only through `strmap refs`.
* `venv/bin/python -m tools.research.a6700_strmap refs 0x1762e8` and `... search "SET_VOLUME"`, `venv/bin/python -m tools.research.a6700_disasm disasm ... --space ghidra --arch thumb --addr <A> --count N`.
* Python byte scans of the raw image (pointer words, Thumb-2 `movw`, halfword `0x0330`) run from the repository root with `venv/bin/python`. The system `python` is not on PATH in this shell.

## 2. The SET_VOLUME string and its function [O]

* Ghidra `search_strings` `SET_VOLUME|SET_OUTPUT|SendComp` returns `0x001762e8` `[ADF]SET_VOLUME Err msg->vol %x`, next to the SET_OUTPUT and SendComp strings (0x175084 .. 0x175f34) and `[ADF]SendComp replyId=%x` (0x17019c), which confirms the ADF output and completion layer that E9341 located.
* Two `ADR` instructions reference the string: `0x17626e` (`adr r0,#0x78`) and `0x176286` (`adr r0,#0x60`). Both resolve to `0x1762e8` (Align(PC,4)+imm, computed by hand from the Thumb encodings). [O]
* The owner function is `FUN_00176240` (Ghidra address `0x176240`, size 168, Thumb push `{r4-r7,lr}`). The `get_functions` lookup at `0x1762e8` fails (no function covers the string), which is why E9341 saw no boundary there. [O]

## 3. FUN_00176240: the volume function, not the reply writer [O]

Disassembly (`a6700_disasm`, `--addr 0x176240`), with `r0` = output struct `r8`, `r1` = `r4` = struct `+0x10`:

1. `ldrb r1,[r4]`: the volume byte is `struct+0x10` of the caller's struct. `cbz r1` goes to the zero path (`r5 = 0`, log string at `0x1762e8`). `cmp r1,#0x11; blo` goes to `r5 = r1 - 1` (volume 1..0x10 maps to 0..0xf). Any value `>= 0x11` sets `r5 = 0xf` and logs the same string. The result is stored as `strb r5,[sp,#0xc]`.
2. Calls `0x66aa92`, then `0x66b9f8` (reads a global byte-state word at `0x16e597c`), and when that is nonzero calls `0x66ba10` (reads `0x10beb54 + 0x1c`, compares with 3). Equal to 3 skips the next block; otherwise it takes a virtual call: `0x6f6942` (thunk to `FUN_007022a0`, getter) then `blx [vtbl+0x1c]` with `r1 = sp+8` as the out pointer. The vtable target is an audio/ADF object, not decoded [U].
3. `strb r5,[r8,#4]` (the output byte at `out+4`), `0x668dfc`, `0x669bfa(r1 = r4)`, then `return 0`. Its return value is always `0`. [O]

Consequence [O]: the only value FUN_00176240 leaves for its caller is the volume code at `out+4`, derived from the input volume. The hardware-facing call in step 2 does not feed any return value back to the caller. Its result is not read (the `ldrb`/`strb` of `[sp+0xc]` writes the code, not the vtable output).

## 4. The caller FUN_00653988 and the reply writer FUN_006539A0 [O]

* `FUN_00653988` (Ghidra `0x653988`, size 24) has one direct caller set [O]: its only direct reference is a pointer word at `0xcf0908` (`0x00653989`, the only word in the image equal to that address; scan of all 4-byte aligned words). Its body, linear, no branch:
  `push {r4,r6,r7,lr}; mov r4,r1; add r1,r4,#0x10; bl 0x176240; ldr r2,[r4]; bl 0x6539a0; movs r0,#0; pop`.
  So it always runs the volume function, then always runs the reply writer with `r2 = *(struct+0)` (the request's reply id), then returns 0.
* `FUN_006539A0` (`0x6539a0`, size 124) builds a 12-byte body on its stack at `sp+0x19c` [O]:
  - `strh 0x2004` at `+0x00`, `strh 0x8311` at `+0x02`, `strh 0x000c` at `+0x04`, `strh 0x0001` at `+0x06`, `str r5` at `+0x08` where `r5 = 0` set at entry and never reassigned. So the status word `u32[+0x08] = 0` on every path.
  - Sends the body: `0x67788a` (init), `0x678f78`, `0x6778b4(msg, body, 12)` (copy), `0x677ada(msg, 0x9058003f)` (a send to the qid `0x9058003F`, a CP-to-AP notification, not modelled here [U]).
  - `if (r4 != 0)`: `0x678f98(r0 = &tmp, r1 = r4 = reply id, r2 = msg)` sends the same body to the reply id. If that returns nonzero it skips the cleanup at `0x669f2e`. [O]
  - The reply id `r4` is the request's `src` in the wait semantics of E9339 (the AP wrapper sets the message src to its scoped qid). The field that carries it is `struct+0`, not checked here [I].
* The reply is therefore the 12-byte body `04 20 11 83 0c 00 01 00 00 00 00 00` (u16 `0x2004`, `0x8311`, `0x000c`, `0x0001`, u32 `0`), sent to the request src. This matches the AP sender of E9339 (12 bytes, status `u32[+0x08]`, mapper A maps `0` to success) [I, from E9339 §2 and §3].

## 5. Decision rule applied [O]/[I]

* Status: constant `0` at `+0x08`. There is no branch in FUN_006539A0 that changes `r5`, and no value from FUN_00176240 reaches the body. The volume code is written only to `out+4` of the caller's struct, which the reply body does not copy. [O]
* Hardware: the AVIO/AudioIp strings of E9341 (`SetOutputAvioWrapper AudioIp Err`, etc.) belong to other functions. FUN_00176240 references only the SET_VOLUME string, so those errors do not reach this reply. E9341's concern is refuted for this path. [O]
* The hardware call in FUN_00176240 (step 2) can block on silicon. Its result is ignored. An emulator that emits the reply without running the vtable call makes no claim about the audio hardware state. That is an assumption, not a verified contract [A]. Record it as such.
* Dispatch link [I]: the function that dispatches cmd `0x0330` to `FUN_00653988` is not decoded. The evidence for the link is: (i) `FUN_00176240` is the only owner of the SET_VOLUME string, (ii) `FUN_00653988` is its only caller, (iii) its reply writer is the 12-byte ADF-style completion, (iv) the AP row is an `adf_set_volume` message on the same qid. The pointer `0xcf0908` sits in a 0x1c-byte record table at `0xcf08b0..`, whose key is not decoded [U]. The link is inferred, not proven. A run that acks exact `0x0330` rows and then passes the head is the test of it.
* Refuted earlier claim: E9341 wrote that the status path was undecoded and might depend on AVIO. This record decodes the reply writer and shows it is constant. E9341 stays correct on what it located; its "no ACK" conclusion is superseded for this row by this record.

## 6. Failures, assumptions, repeatability

* [O] Failed lookups, kept: `get_functions` at `0x1762e8` (no function); `get_functions` at `0x653979`, `0x65397b`, `0x653a77` (no function at those table pointers; they are data-table entries, not entry points); a scan for `0x00653988` as a 4-byte word found nothing (the table holds the thumb-bit form `0x00653989`); a `movw #0x330` scan found hits at `0x69e590..0x69e74e` only, which are `movw r0,#0x30; movt r0,#0x120` log-id loads, not a cmd compare. The compare-chain or table search for `0x0330` is therefore not located [U].
* [A] The reply id is `struct+0`, equal to the AP request's src. Not verified by a run.
* [A] The volume byte range for the matcher (`raw[8]`) is not decoded from the AP side (default `0x10`, observed `0x08` in E9341). The reply does not depend on it.
* [U] The 0x1c-byte record table at `0xcf08b0` and its cmd key.
* [U] The effect of the CP-to-AP message to `0x9058003F` (FUN_006539A0's `0x677ada`) on the AP. The emulator does not deliver it in the opt-in unless the implementation chooses to.
* Repeatability: static only. Commands: the `a6700_disasm` lines in section 3 and 4, the Ghidra `get_functions` calls listed in section 1, and the byte scans (Python, `venv/bin/python`). No run.

## 7. Next boundary (precise)

1. **Opt-in, default off, exact ACK (one change in `emulators/qemu-a6700/hw/arm/sony-a6700.c`).** Mirror the E9304 `cp-adf-svc9284` pattern: property `cp-adf-svc0330` (requires `cp-adf-status-reply=on`), matcher on `dst == 0x92840747`, `len == 10`, `w[0] == 0x0330200D`, `w[1] == 0x8001000A`, `raw[8] <= 0x10` [A], `raw[9] == 0`; stage >= 3; bound 8 [A]; src 0 refused. Reply builder writes the 12-byte body of section 4 (`w0 = 0x83112004`, `w1 = 0x0001000C`, `w2 = 0`), with the reply-to-src path of `A6700_CP_ACT_SVC9284`. Keep the ACK out of `need_msg` unless the existing reply path needs it (follow E9304).
2. Rebuild per `emulators/qemu-a6700/install_machine.sh` and `ninja`, record the binary hash, and check the string with `strings`.
3. One observer-free `tools.research.a6700_run` with `--stop-on-uart`, `--stall-after 60`, `--max-wall 200`, flag on, plus the regression control with the flag off (same binary). The control must stop at head 27 (the E9338 r32-ctl pattern: head 56 with the flag off is the earlier tripwire; compare the arrival list).
4. Record the head reached past 27 and the next refused row. A flat window is a gate, not proof (E9343, E9344).
5. Focused tests only where meaningful (a matcher refusal on a neighbouring word, the reply bytes). No Python twin of the C reply.

Do not send a zero reply to any other row on `0x92840747`. The `0x92840747 cmd 0x032f` row (E9215/E9327, `init_hdmi`) is a different row and stays refused.
